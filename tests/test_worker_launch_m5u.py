"""Python 앞단이 Rust 워커를 고르고 넘기는 길(M5u PR4 · 결정 362 · 363 · 388 · 390 · 393).

`implementation = "rust"` 인 `rcm worker` 는 설정을 지금처럼 풀고 검사한 뒤, 서버를 찾기 전에
Rust 가 모르는 설정 · `server = "auto"` · `https://` 를 거절하고(관문, RW32), 따라가기 ① 뒤에
같은 PID 로 `rcmw run --handoff-fd <n> -- <원래 argv>` 를 exec 한다(RW23). 이 파일은 cargo 가
필요 없다 — 바이너리의 `--version` 은 가짜로 바꾸고 exec 은 가짜 `execve` 가 받는다.

시험은 손으로 만든 `WorkerConfig` 가 아니라 실제 `cli._main` 흐름을 돈다(§4.4). 그 전에
`sys.argv` 를 `_main` 에 준 argv 와 같게 고정한다 — `follow_enabled=True` 면 `_follow_first`
가 argparse 전에 `sys.argv[1:]` 를 읽는다(`cli.py` `_main`).
"""

from __future__ import annotations

import dataclasses
import json
import os
import platform
import socket
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

from remote_ci_monitor import __version__, cli, config, follow, worker_launch
from remote_ci_monitor.config import ConfigError, WorkerConfig, load_worker_config

ROOT = Path(__file__).resolve().parents[1]
VECTOR = ROOT / "tests" / "vectors" / "worker" / "handoff_keys.json"
PAIR = "a" * 32 + ":" + "b" * 64  # 꼴만 맞는 값 — 비밀이 아니다
REFUSED_LINE = 'is not supported by the Rust worker yet — use implementation = "python"'


class Listener:
    """연결을 세고 곧바로 닫는 TCP 자리 — 「서버로 간 요청 0건」을 재는 쪽."""

    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.connections = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            self.connections += 1
            conn.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(2)
        self.sock.close()


@pytest.fixture
def listener():
    lst = Listener()
    yield lst
    lst.close()


class FakeExec:
    """가짜 `execve` — 받은 것을 적고 넘기기 fd 를 그 자리에서 읽는다(진짜 exec 은 돌아오지 않지만
    가짜는 돌아온다. 앞단은 그때 넘긴 fd 를 닫는다)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str], dict[str, str]]] = []
        self.handoff: dict | None = None
        self.fd_stat: os.stat_result | None = None
        self.inheritable: bool | None = None

    def __call__(self, path, argv, env):
        self.calls.append((path, list(argv), dict(env)))
        if "--handoff-fd" in argv:
            fd = int(argv[argv.index("--handoff-fd") + 1])
            self.fd_stat = os.fstat(fd)
            self.inheritable = os.get_inheritable(fd)
            os.lseek(fd, 0, os.SEEK_SET)
            chunks = []
            while True:
                piece = os.read(fd, 65536)
                if not piece:
                    break
                chunks.append(piece)
            self.handoff = json.loads(b"".join(chunks))


class Discover:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, *a, **k):
        self.calls += 1
        return []


@pytest.fixture
def flow(monkeypatch, tmp_path):
    """`cli._main` 흐름의 준비 — 따라가기 변수 · 토큰 · 구현 env 를 지우고 `discover` 를 센다."""
    for name in (*follow.BOOT_ENV, "RCM_SERVER", "RCM_CLIENT_VERSION", follow.ENV_MODE):
        monkeypatch.delenv(name, raising=False)
    for name in ("RCM_WORKER_IMPLEMENTATION", "RCM_WORKER_RUST_BINARY", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    disc = Discover()
    monkeypatch.setattr(cli, "discover", disc)
    return disc


def fake_binary(tmp_path: Path, *, arch: str | None = None, mode: int = 0o755) -> Path:
    """이 머신 아키텍처의 실행 파일 머리만 가진 파일. `--version` 은 시험이 가짜로 바꾼다."""
    path = tmp_path / "bin" / "rcmw"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(worker_launch.header_for(arch or platform.machine()) + b"\0" * 64)
    path.chmod(mode)
    return path


def write_toml(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "worker.toml"
    path.write_text(body)
    path.chmod(0o600)
    return path


def run_main(monkeypatch, argv: list[str], execve) -> int:
    monkeypatch.setattr(sys, "argv", ["rcm", *argv])
    return cli._main(list(argv), follow_enabled=True, execve=execve)


@pytest.fixture
def version_ok(monkeypatch):
    """바이너리의 `--version` 을 이 설치의 버전으로 — 진짜 바이너리 없이 관문 뒤를 돈다."""
    seen: list[str] = []

    def fake(path):
        seen.append(str(path))
        return __version__

    monkeypatch.setattr(worker_launch, "binary_version", fake)
    return seen


@pytest.fixture
def python_worker(monkeypatch):
    """Python 워커가 돌았는지 — `RemoteWorker.run` 을 센다(물러남 0 을 보이려고)."""
    from remote_ci_monitor import remote_worker

    ran: list[int] = []

    def fake_run(self):
        ran.append(1)
        return 0

    monkeypatch.setattr(remote_worker.RemoteWorker, "run", fake_run)
    return ran


# ── RW32 관문 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "body, flags, key",
    [
        ('server = "auto"\n', [], 'server = "auto"'),
        ("", [], 'server = ""'),
        ('server = "http://127.0.0.1:1"\n', ["--server", "auto"], 'server = "auto"'),
        ('server = "AUTO"\n', [], 'server = "AUTO"'),
    ],
)
@pytest.mark.parametrize("check", [False, True])
def test_rw32_b_auto_or_empty_server_is_refused_before_discovery(
    monkeypatch, tmp_path, flow, listener, python_worker, body, flags, key, check
):
    # RW32 (b) — 파일 · `--server auto` 플래그, `--check` 와 함께여도. mDNS 0 · exec 0 · 요청 0
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw32")
    cfg = write_toml(tmp_path, f'implementation = "rust"\n{body}')
    fake = FakeExec()
    argv = ["worker", "--config", str(cfg), *flags, *(["--check"] if check else [])]
    code = run_main(monkeypatch, argv, fake)
    err = capsys_text(monkeypatch)
    assert code == 2
    assert f"rcm: {key} {REFUSED_LINE}" in err
    assert "paired worker" not in err  # M5t-c A1 보다 먼저(F72)
    assert flow.calls == 0
    assert fake.calls == []
    assert python_worker == []
    assert listener.connections == 0


def test_rw32_b_python_auto_still_gets_the_a1_line(monkeypatch, tmp_path, flow, listener):
    # RW32 (b) 대조 — 같은 설정에 `implementation = "python"` 이면 관문은 아무것도 안 하고 A1 줄
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw32")
    cfg = write_toml(tmp_path, 'implementation = "python"\nserver = "auto"\n')
    fake = FakeExec()
    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    err = capsys_text(monkeypatch)
    assert code == 2
    assert cli.A1_UNPAIRED_AUTO_WORKER in err
    assert REFUSED_LINE not in err
    assert flow.calls == 0
    assert fake.calls == []


@pytest.mark.parametrize("check", [False, True])
def test_rw32_a_a_field_rust_does_not_know_is_refused(
    monkeypatch, tmp_path, flow, listener, python_worker, check
):
    # RW32 (a) — M13 PR2: `pair_secret` 은 더 이유가 못 된다(넘기기 키다). 그래도 `https://` 는
    # 거절이고 그 줄은 서버만 말한다 — 비밀은 어디에도 찍히지 않는다
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw32")
    cfg = write_toml(
        tmp_path,
        f'implementation = "rust"\nserver = "https://{listener.url[7:]}"\npair_secret = "{PAIR}"\n',
    )
    fake = FakeExec()
    argv = ["worker", "--config", str(cfg), *(["--check"] if check else [])]
    code = run_main(monkeypatch, argv, fake)
    err = capsys_text(monkeypatch)
    assert code == 2
    assert "rcm: server = " in err and REFUSED_LINE in err
    assert "pair_secret" not in err
    assert PAIR not in err
    assert fake.calls == []
    assert python_worker == []
    assert listener.connections == 0
    assert flow.calls == 0


@pytest.mark.parametrize("scheme", ["https://", "HTTPS://", "HttpS://"])
@pytest.mark.parametrize("by_flag", [False, True])
def test_rw32_e_https_server_is_refused(
    monkeypatch, tmp_path, flow, listener, python_worker, scheme, by_flag
):
    # RW32 (e) — Rust 워커에는 TLS 가 없다(Q11 (a), 결정 377). 파일 · `--server` 플래그 둘 다
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw32")
    url = f"{scheme}127.0.0.1:{listener.port}"
    if by_flag:
        cfg = write_toml(tmp_path, f'implementation = "rust"\nserver = "{listener.url}"\n')
        argv = ["worker", "--config", str(cfg), "--server", url + "/"]
    else:
        cfg = write_toml(tmp_path, f'implementation = "rust"\nserver = "{url}/"\n')
        argv = ["worker", "--config", str(cfg)]
    fake = FakeExec()
    code = run_main(monkeypatch, argv, fake)
    err = capsys_text(monkeypatch)
    assert code == 2
    assert f'rcm: server = "{url}" {REFUSED_LINE}' in err
    assert fake.calls == []
    assert python_worker == []
    assert listener.connections == 0


def test_rw32_e_python_accepts_https(tmp_path):
    # RW32 (e) 대조 — Python 워커는 `https://` 를 받는다(F55): 관문은 아무것도 하지 않는다
    cfg_path = write_toml(
        tmp_path, 'implementation = "python"\nserver = "https://ci.example:8787"\n'
    )
    cfg = load_worker_config(cfg_path, environ={})
    assert worker_launch.refuse_unsupported(cfg) is None


def test_rw32_the_first_failing_condition_is_the_one_named(tmp_path):
    # RW32 — 순서: 빈 값 · auto, RUST_REFUSED_KEYS, https://. 처음 걸린 하나만 말한다
    # M13 PR3 — 짝지은 `auto` 는 관문을 지난다(앞단이 서버를 찾는다). 짝짓지 않은 것만 거절한다
    cfg = WorkerConfig(server="auto", implementation="rust")
    with pytest.raises(ConfigError) as e:
        worker_launch.refuse_unsupported(cfg)
    assert str(e.value).startswith('server = "auto" ')
    paired = WorkerConfig(server="auto", pair_secret=PAIR, implementation="rust")
    worker_launch.refuse_unsupported(paired)
    cfg = WorkerConfig(server="https://x", pair_secret=PAIR, implementation="rust")
    with pytest.raises(ConfigError) as e:
        worker_launch.refuse_unsupported(cfg)
    assert str(e.value).startswith('server = "https://x" ')  # M13 PR2 — 비밀은 이유가 아니다


def test_rw32_c_the_three_key_sets_cover_worker_config_exactly():
    # RW32 (c) — 필드 = HANDOFF ∪ FRONT ∪ REFUSED, 셋은 서로 겹치지 않음
    names = {f.name for f in dataclasses.fields(WorkerConfig)}
    sets = (worker_launch.HANDOFF_KEYS, worker_launch.FRONT_KEYS, worker_launch.RUST_REFUSED_KEYS)
    assert names == set().union(*sets)
    assert sum(len(s) for s in sets) == len(names)
    assert worker_launch.key_set_problems(WorkerConfig) == []
    # M13 PR4 (L1) — SSH 두 키는 앞단의 도우미가 쓴다: 다섯이 앞단 몫이고 거절하는 키는 없다
    assert {
        "implementation",
        "rust_binary",
        "path",
        "ssh_port",
        "ssh_authorized_keys",
    } == set(worker_launch.FRONT_KEYS)
    assert "pair_secret" in worker_launch.HANDOFF_KEYS  # M13 PR2 — Rust 가 관문을 연다
    assert worker_launch.RUST_REFUSED_KEYS == frozenset()


def test_rw32_c_a_new_field_outside_the_sets_is_named():
    # RW32 (c) — 누가 필드를 더하고 세 목록에 안 넣으면 잠금이 그 이름을 말한다
    @dataclasses.dataclass
    class Grown(WorkerConfig):
        brand_new: str = ""

    assert worker_launch.key_set_problems(Grown) == ["brand_new"]


def test_rw32_http_rust_config_passes_the_gate_and_execs_once(
    monkeypatch, tmp_path, flow, listener, version_ok, python_worker
):
    # RW32 대조 — `http://` 인 같은 rust 설정은 관문을 지나 가짜 execve 1회
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw32")
    binary = fake_binary(tmp_path)
    cfg = write_toml(
        tmp_path,
        f'implementation = "rust"\nrust_binary = "{binary}"\nserver = "{listener.url}"\n',
    )
    fake = FakeExec()
    argv = ["worker", "--config", str(cfg)]
    run_main(monkeypatch, argv, fake)
    assert len(fake.calls) == 1
    assert python_worker == []
    assert flow.calls == 0


# ── RW23 넘기기 ──────────────────────────────────────────────────────────────


def test_rw23_exec_argv_tail_is_the_original_argv_and_the_token_is_only_in_the_fd(
    monkeypatch, tmp_path, flow, listener, version_ok
):
    # RW23 — exec argv = [rcmw, run, --handoff-fd, n, --, *args.follow_argv]. 토큰은 argv 0건,
    # 이름 없는 0600 임시 파일의 상속 fd 로만
    token = "tok-handoff-secret"
    monkeypatch.setenv("RCM_WORKER_TOKEN", token)
    binary = fake_binary(tmp_path)
    cfg = write_toml(
        tmp_path,
        f'implementation = "rust"\nrust_binary = "{binary}"\nserver = "{listener.url}"\n'
        'pool = "mac"\nlanes = 3\n[host]\ninterval_seconds = 7\n'
        '[[repos]]\nname = "app"\nurl = "https://git.example/app.git"\ntoken_file = "~/t"\n',
    )
    fake = FakeExec()
    argv = ["worker", "--config", str(cfg), "--name", "build-02", "--once"]
    run_main(monkeypatch, argv, fake)
    assert len(fake.calls) == 1
    path, exec_argv, env = fake.calls[0]
    assert path == str(binary)
    assert exec_argv[:3] == [str(binary), "run", "--handoff-fd"]
    assert exec_argv[4] == "--"
    assert exec_argv[5:] == argv
    assert not any(token in a for a in exec_argv)
    assert env.get("RCM_WORKER_TOKEN") == token  # 앞단이 다시 뜰 때 읽는다(§4.4)
    st = fake.fd_stat
    assert st is not None and st.st_nlink == 0  # 이름 없음
    assert stat.S_IMODE(st.st_mode) == 0o600
    assert fake.inheritable is True
    doc = fake.handoff
    assert doc["token"] == token
    assert doc["server"] == listener.url
    assert doc["pool"] == "mac" and doc["lanes"] == 3 and doc["name"] == "build-02"
    assert doc["once"] is True
    assert doc["python"] == platform.python_version()
    assert doc["host"]["interval_seconds"] == 7
    assert doc["repos"] == [
        {"name": "app", "url": "https://git.example/app.git", "token_file": "~/t"}
    ]
    assert doc["data_dir"] == str(Path("~/.local/share/rcm-worker").expanduser())
    assert set(doc) == set(json.loads(VECTOR.read_text())["keys"])
    restart = doc["restart"]
    assert restart == {
        "argv": [sys.executable, "-P", "-c", follow.RESTART, *argv],
        "drop_env": list(follow.BOOT_ENV),
        "stamp_env": follow.ENV_WORKER_RESTARTED_AT,
    }
    # 가짜 execve 가 돌아오면 앞단은 넘긴 fd 를 닫는다(새는 fd 0)
    fd = int(exec_argv[3])
    with pytest.raises(OSError):
        os.fstat(fd)


def test_rw23_handoff_keys_vector_is_handoff_keys_plus_the_front_state():
    # RW23 · RW32 (d) — 벡터는 HANDOFF_KEYS 와 설정 밖 키(python · once · 따라가기 상태 · restart)
    doc = json.loads(VECTOR.read_text())
    assert doc["keys"] == sorted(doc["keys"])
    assert set(doc["keys"]) == set(worker_launch.HANDOFF_KEYS) | set(worker_launch.FRONT_STATE_KEYS)
    assert doc["host_keys"] == [f.name for f in dataclasses.fields(config.HostSection)]
    assert doc["repo_keys"] == list(worker_launch.REPO_KEYS)
    assert doc["restart_keys"] == list(worker_launch.RESTART_KEYS)


@pytest.mark.parametrize(
    "problem, line",
    [
        ("missing", "does not exist"),
        ("not_executable", "is not executable"),
        ("wrong_arch", "is built for"),
        ("wrong_version", "reports version"),
        ("unset", "needs rust_binary"),
    ],
)
def test_rw23_a_bad_binary_stops_before_start_and_never_falls_back_to_python(
    monkeypatch, tmp_path, flow, listener, python_worker, problem, line
):
    # RW23 · 결정 362 — 없음 · 실행 비트 없음 · 아키텍처 틀림 · 버전 다름 · 경로 없음은 종료 2 와
    # 한 줄. Python 으로 물러나지 않는다(변이 m5u-impl-falls-back-to-python)
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw23")
    other = "x86_64" if platform.machine() in ("arm64", "aarch64") else "arm64"
    make = {
        "missing": lambda: tmp_path / "nope" / "rcmw",
        "not_executable": lambda: fake_binary(tmp_path, mode=0o644),
        "wrong_arch": lambda: fake_binary(tmp_path, arch=other),
        "wrong_version": lambda: fake_binary(tmp_path),
        "unset": lambda: None,
    }
    binary = make[problem]()
    monkeypatch.setattr(worker_launch, "binary_version", lambda p: "0.0.1")
    line_binary = f'rust_binary = "{binary}"\n' if binary else ""
    cfg = write_toml(tmp_path, f'implementation = "rust"\n{line_binary}server = "{listener.url}"\n')
    fake = FakeExec()
    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    err = capsys_text(monkeypatch)
    assert code == 2
    assert line in err
    assert fake.calls == []
    assert python_worker == []


@pytest.mark.parametrize("argv", [["--version"], ["worker", "--help"]], ids=["version", "help"])
def test_rw23_version_and_worker_help_work_without_the_binary(monkeypatch, tmp_path, flow, argv):
    # RW23 — `rcm --version` · `rcm worker --help` 는 바이너리가 없어도 뜬다. env 와 기본 자리의
    # worker.toml 이 둘 다 Rust 와 없는 바이너리를 가리켜도 같다
    missing = tmp_path / "nope" / "rcmw"
    monkeypatch.setenv("RCM_WORKER_IMPLEMENTATION", "rust")
    monkeypatch.setenv("RCM_WORKER_RUST_BINARY", str(missing))
    default = tmp_path / "xdg" / "rcm" / "worker.toml"
    default.parent.mkdir(parents=True)
    default.write_text(f'implementation = "rust"\nrust_binary = "{missing}"\n')
    fake = FakeExec()
    with pytest.raises(SystemExit) as done:
        run_main(monkeypatch, argv, fake)
    out = _CAPTURED["capsys"].readouterr()  # type: ignore[union-attr]
    assert done.value.code == 0, out.err
    assert (__version__ in out.out) if argv == ["--version"] else ("usage:" in out.out), out
    assert fake.calls == []


def _usage_of(monkeypatch, argv: list[str]) -> tuple[int, str, list]:
    fake = FakeExec()
    code = run_main(monkeypatch, argv, fake)
    return code, capsys_text(monkeypatch), fake.calls


@pytest.mark.parametrize("case", ["no_token", "no_config"])
def test_rw23_no_token_or_no_config_says_the_same_usage_line_as_python(
    monkeypatch, tmp_path, flow, listener, python_worker, case
):
    # RW23 — 설정 파일이 없거나 토큰이 없을 때 Rust 설정도 Python 과 같은 사용법 문장 · 종료 2 다.
    # 바이너리를 찾기 전에 멈춘다(없는 바이너리여도 그 줄이 아니다). 서버로 간 연결 0
    missing = tmp_path / "nope" / "rcmw"
    seen = {}
    for impl in ("python", "rust"):
        if case == "no_token":
            body = f'implementation = "{impl}"\nrust_binary = "{missing}"\n'
            path = write_toml(tmp_path, body + f'server = "{listener.url}"\n')
        else:
            path = tmp_path / "absent" / "worker.toml"
            monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw23")
            monkeypatch.setenv("RCM_WORKER_IMPLEMENTATION", impl)
            monkeypatch.setenv("RCM_WORKER_RUST_BINARY", str(missing))
        seen[impl] = _usage_of(monkeypatch, ["worker", "--config", str(path)])
    assert seen["rust"] == seen["python"]
    code, err, calls = seen["rust"]
    assert code == 2 and calls == [], seen
    want = "no worker token: set RCM_WORKER_TOKEN" if case == "no_token" else str(path)
    assert want in err, err
    assert "rust_binary" not in err, err
    assert listener.connections == 0
    assert python_worker == []


def test_rw23_env_beats_the_file_for_both_keys(monkeypatch, tmp_path):
    # RW23 · §4.3 — env 가 파일보다 먼저(토큰과 같은 우선순위)
    cfg_path = write_toml(
        tmp_path, 'implementation = "python"\nrust_binary = "/a"\nserver = "http://x"\n'
    )
    cfg = load_worker_config(
        cfg_path, environ={"RCM_WORKER_IMPLEMENTATION": "rust", "RCM_WORKER_RUST_BINARY": "/b"}
    )
    assert cfg.implementation == "rust"
    assert cfg.rust_binary == "/b"
    assert load_worker_config(cfg_path, environ={}).implementation == "python"
    assert WorkerConfig().implementation == "python"


@pytest.mark.parametrize("where", ["file", "env"])
def test_rw23_an_unknown_implementation_is_a_config_error(tmp_path, where):
    body = 'server = "http://x"\n' + ('implementation = "go"\n' if where == "file" else "")
    cfg_path = write_toml(tmp_path, body)
    env = {"RCM_WORKER_IMPLEMENTATION": "go"} if where == "env" else {}
    with pytest.raises(ConfigError, match="implementation must be"):
        load_worker_config(cfg_path, environ=env)


def test_rw23_python_default_runs_the_python_worker(
    monkeypatch, tmp_path, flow, listener, python_worker
):
    # RW23 — 기본은 python: 관문 · exec 없이 오늘 그대로
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw23")
    cfg = write_toml(tmp_path, f'server = "{listener.url}"\n')
    fake = FakeExec()
    code = run_main(monkeypatch, ["worker", "--config", str(cfg), "--no-follow"], fake)
    assert code == 0
    assert python_worker == [1]
    assert fake.calls == []


def test_rw23_handoff_follow_state_without_following(
    monkeypatch, tmp_path, flow, listener, version_ok
):
    # RW23 · 결정 393 — 인자 목록으로 부른 `_main(argv, follow_enabled=False)` 는 따라가지 않는다:
    # 넘기기 문서의 following 은 거짓이고 Rust 는 기동 409 에서 종료 2 로 끝난다
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rw23")
    binary = fake_binary(tmp_path)
    cfg = write_toml(
        tmp_path, f'implementation = "rust"\nrust_binary = "{binary}"\nserver = "{listener.url}"\n'
    )
    fake = FakeExec()
    argv = ["worker", "--config", str(cfg)]
    monkeypatch.setattr(sys, "argv", ["rcm", *argv])
    cli._main(list(argv), follow_enabled=False, execve=fake)
    assert len(fake.calls) == 1
    assert fake.handoff["following"] is False


# ── RW23 · `--check` 의 바이너리 ──────────────────────────────────────────────


@pytest.fixture
def check_server(monkeypatch, tmp_path, flow):
    """진짜 `/worker/*` 서버와 그 워커 토큰 — 바이너리 행 말고는 `--check` 가 모두 ok 다. HOME 을
    tmp 로 옮겨 기본 data_dir 의 부모가 쓰기 가능하다(`test_cli_worker` 의 `home` 과 같은 요령)."""
    from test_cli_worker import TOKEN_ENV, WORKER, make_server

    home = tmp_path / "home"
    (home / ".local" / "share").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    srv = make_server(tmp_path / "srv")
    monkeypatch.setenv(TOKEN_ENV, srv.tokens[WORKER])
    yield srv
    srv.close()


def check_rows(out: str) -> dict[str, tuple[str, str]]:
    """`--check` 표 → {행 이름: (표, 내용)}. 줄은 `f"{mark}  {name:<13} {detail}"` 이다."""
    rows = {}
    for line in out.splitlines():
        mark = line[:4].strip()
        if mark in ("ok", "warn", "FAIL"):
            name, _, detail = line[4:].lstrip().partition("   ")
            rows[name.strip()] = (mark, detail.strip())
    return rows


@pytest.mark.parametrize(
    "problem, line",
    [
        ("missing", "does not exist"),
        ("wrong_arch", "is built for"),
        ("wrong_version", "reports version"),
        ("unset", "needs rust_binary"),
    ],
)
def test_rw23_p3r1_2_worker_check_fails_on_the_binary_the_start_would_refuse(
    monkeypatch, tmp_path, check_server, capsys, problem, line
):
    # P3 1라운드 #2 — `rcm worker --check` 도 `implementation = "rust"` 면 시작과 같은 바이너리
    # 검사를 돈다. 시작이 종료 2 로 거절할 바이너리가 점검을 지나지 않는다: 그 행이 FAIL 이고
    # `--check` 의 실패 규칙대로 종료 1. 다른 행은 모두 ok 다
    other = "x86_64" if platform.machine() in ("arm64", "aarch64") else "arm64"
    binary = {
        "missing": lambda: tmp_path / "nope" / "rcmw",
        "wrong_arch": lambda: fake_binary(tmp_path, arch=other),
        "wrong_version": lambda: fake_binary(tmp_path),
        "unset": lambda: None,
    }[problem]()
    monkeypatch.setattr(worker_launch, "binary_version", lambda p: "0.0.1")
    line_binary = f'rust_binary = "{binary}"\n' if binary else ""
    url = f"http://127.0.0.1:{check_server.port}"
    cfg = write_toml(
        tmp_path, f'implementation = "rust"\n{line_binary}server = "{url}"\npool = "linux"\n'
    )
    code = cli.main(["worker", "--config", str(cfg), "--check"])
    out = capsys.readouterr().out
    rows = check_rows(out)
    assert rows.get("rust binary", ("", ""))[0] == "FAIL", out
    assert line in rows["rust binary"][1], out
    assert [n for n, (m, _) in rows.items() if m == "FAIL"] == ["rust binary"], out
    assert code == 1, out


def test_rw23_p3r1_2_worker_check_shows_a_good_binary_as_ok(
    monkeypatch, tmp_path, check_server, capsys, version_ok
):
    # P3 1라운드 #2 대조 — 쓸 수 있는 바이너리면 그 행은 ok(경로 · 버전)이고 종료 0. Python
    # 구현의 `--check` 에는 그 행이 없다
    binary = fake_binary(tmp_path)
    url = f"http://127.0.0.1:{check_server.port}"
    body = f'rust_binary = "{binary}"\nserver = "{url}"\npool = "linux"\n'
    cfg = write_toml(tmp_path, 'implementation = "rust"\n' + body)
    code = cli.main(["worker", "--config", str(cfg), "--check"])
    out = capsys.readouterr().out
    assert check_rows(out).get("rust binary") == ("ok", f"{binary} · v{__version__}"), out
    assert code == 0, out
    cfg.write_text(body)
    assert cli.main(["worker", "--config", str(cfg), "--check"]) == 0
    assert "rust binary" not in check_rows(capsys.readouterr().out)


def test_rw23_p6_g4_an_exec_that_fails_closes_the_fd_and_exits_one(
    monkeypatch, tmp_path, flow, listener, version_ok, python_worker
):
    # P6 G4 — 진짜 execve 가 OSError 를 내면(권한 · 형식) 앞단은 넘긴 fd 를 닫고 「cannot start
    # <binary>: <이유>」 와 종료 1 이다. Python 워커로 물러나지 않는다(결정 362)
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-g4")
    binary = fake_binary(tmp_path)
    cfg = write_toml(
        tmp_path,
        f'implementation = "rust"\nrust_binary = "{binary}"\nserver = "{listener.url}"\n',
    )
    fds: list[int] = []

    def failing(path, argv, env):
        fds.append(int(argv[argv.index("--handoff-fd") + 1]))
        raise PermissionError(13, "Permission denied")

    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], failing)
    err = capsys_text(monkeypatch)
    assert code == 1, err
    assert f"rcm: cannot start {binary}: Permission denied" in err
    assert len(fds) == 1
    with pytest.raises(OSError):
        os.fstat(fds[0])
    assert python_worker == []


def test_rw23_p6_l4_the_early_check_return_keeps_the_rust_binary_row(
    monkeypatch, tmp_path, flow, version_ok, capsys
):
    # P6 L4 — 짝지은 `auto` 의 `--check` 가 서버를 고르지 못해 일찍 돌아가는 길에도 바이너리 행이
    # 있다. 지금은 관문이 Rust 의 `pair_secret` · `auto` 를 먼저 거절해 이 길에 닿지 않는다 — 관문을
    # 비운 빌드(Rust 가 짝짓기를 옮긴 뒤)를 흉내 낸다
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-l4")
    monkeypatch.setattr(worker_launch, "refuse_unsupported", lambda cfg: None)
    monkeypatch.setattr(cli, "_paired_candidates", lambda timeout=1.5: [])
    binary = fake_binary(tmp_path)
    cfg = write_toml(
        tmp_path,
        f'implementation = "rust"\nrust_binary = "{binary}"\nserver = "auto"\n'
        f'pair_secret = "{PAIR}"\n',
    )
    code = cli.main(["worker", "--config", str(cfg), "--check"])
    out = capsys.readouterr().out
    rows = check_rows(out)
    assert "FAIL  server identity no server" in out, out  # 일찍 돌아가는 길이다
    assert rows.get("rust binary") == ("ok", f"{binary} · v{__version__}"), out
    assert code == 1, out


# ── 도우미 ────────────────────────────────────────────────────────────────────

_CAPTURED: dict[str, object] = {}


@pytest.fixture(autouse=True)
def _capture_stderr(capsys):
    _CAPTURED["capsys"] = capsys
    yield


def capsys_text(_monkeypatch) -> str:
    return _CAPTURED["capsys"].readouterr().err  # type: ignore[union-attr]


# ── M14 R2 — Windows: 관문 · PE · rcmw.exe · 앞단(Job · 인계 핸들 · 세션 잠금) ─────────────────

import subprocess as _subprocess  # noqa: E402
import types as _types  # noqa: E402

from remote_ci_monitor import winapi, winproc, worker_binaries  # noqa: E402

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
WIN_TARGET = "x86_64-pc-windows-msvc"


@pytest.fixture
def on_windows(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)


def test_wm63_the_gate_lets_a_windows_rust_worker_through(on_windows):
    # WM63 — 관문이 Windows 를 거절하지 않는다(변이 win-rust-worker-refused-again)
    cfg = WorkerConfig(server="http://192.0.2.10:8787", implementation="rust")
    worker_launch.refuse_unsupported(cfg)
    # 그 밖의 거절은 그대로다: https, 짝짓지 않은 auto
    with pytest.raises(ConfigError):
        worker_launch.refuse_unsupported(
            WorkerConfig(server="https://192.0.2.10:8787", implementation="rust")
        )
    with pytest.raises(ConfigError):
        worker_launch.refuse_unsupported(WorkerConfig(server="auto", implementation="rust"))


def test_wm63_a_windows_machine_has_a_served_target_and_an_exe_name():
    assert worker_binaries.target_for("win32", "AMD64") == WIN_TARGET
    assert WIN_TARGET in worker_binaries.SERVED_TARGETS
    assert worker_binaries.binary_name(WIN_TARGET) == "rcmw.exe"
    assert worker_binaries.binary_name("aarch64-apple-darwin") == "rcmw"
    assert worker_binaries.target_for("win32", "ARM64") is None


def test_wm63_the_server_serves_rcmw_exe_for_the_windows_target(tmp_path):
    version = __version__
    folder = tmp_path / "served"
    where = folder / version / WIN_TARGET
    where.mkdir(parents=True)
    (where / "rcmw.exe").write_bytes(b"MZ" + b"\0" * 64)
    sha = "ab" * 32
    (folder / version / "SHA256SUMS").write_text(f"{sha}  {WIN_TARGET}/rcmw.exe\n")
    served = worker_binaries.served_binary(folder, version, WIN_TARGET)
    assert served is not None and served.path.name == "rcmw.exe" and served.sha256 == sha
    # 옛 이름 하나만 있는 폴더는 내주지 않는다
    (where / "rcmw.exe").unlink()
    (where / "rcmw").write_bytes(b"MZ")
    assert worker_binaries.served_binary(folder, version, WIN_TARGET) is None


def test_wm63_the_front_caches_rcmw_exe_on_windows(monkeypatch, tmp_path):
    body = b"MZ" + b"\0" * 62
    import hashlib

    sha = hashlib.sha256(body).hexdigest()
    headers = {
        worker_binaries.VERSION_HEADER: __version__,
        worker_binaries.SHA_HEADER: sha,
        "Content-Length": str(len(body)),
    }

    class Resp:
        def __init__(self):
            self.headers = headers
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, n=-1):
            out, self._body = self._body[:n], self._body[n:]
            return out

    monkeypatch.setattr(worker_binaries, "_open", lambda *a: Resp())
    monkeypatch.setattr(worker_binaries, "_cache_folder", lambda root: tmp_path / "workers")
    monkeypatch.setattr(worker_binaries, "_strict_dir", lambda p: p.mkdir(exist_ok=True))
    (tmp_path / "workers").mkdir()
    got = worker_binaries._fetch("http://x", None, WIN_TARGET, tmp_path, __version__)
    assert got.name == "rcmw.exe" and got.parent.name == sha[:16]


def test_wm63_an_unserved_windows_machine_runs_the_python_worker(on_windows, monkeypatch, tmp_path):
    # 메인에 맞는 바이너리가 없으면(404 no_worker_binary) 1.0.0 규칙대로 Python 워커로 돈다
    monkeypatch.setattr(worker_binaries, "host_target", lambda: WIN_TARGET)

    def none(*a, **k):
        raise worker_binaries.NoServedBinary(__version__, WIN_TARGET)

    monkeypatch.setattr(worker_binaries, "fetch", none)
    cfg = WorkerConfig(server="http://192.0.2.10:8787", implementation="rust")
    assert worker_launch.served_target() == WIN_TARGET
    with pytest.raises(worker_binaries.NoServedBinary):
        worker_launch.find_binary(cfg)


def test_wm63_the_cache_folder_on_windows_is_judged_by_the_acl(on_windows, monkeypatch, tmp_path):
    from remote_ci_monitor import winfiles

    made: list[Path] = []

    def make(folder):
        folder.mkdir()
        made.append(folder)

    monkeypatch.setattr(winfiles, "make_private_folder", make, raising=False)
    monkeypatch.setattr(winfiles, "owned_by_me", lambda p: True, raising=False)
    monkeypatch.setattr(winfiles, "private_problem", lambda p: None, raising=False)
    folder = tmp_path / "workers"
    worker_binaries._strict_dir(folder)
    assert made == [folder]
    monkeypatch.setattr(winfiles, "owned_by_me", lambda p: False, raising=False)
    with pytest.raises(worker_binaries.FetchError, match="another user"):
        worker_binaries._strict_dir(folder)
    monkeypatch.setattr(winfiles, "owned_by_me", lambda p: True, raising=False)
    monkeypatch.setattr(
        winfiles, "private_problem", lambda p: "other accounts can open it or own it: S-1-1-0"
    )
    with pytest.raises(worker_binaries.FetchError, match="other accounts can open it"):
        worker_binaries._strict_dir(folder)


def _write(path: Path, head: bytes) -> Path:
    path.write_bytes(head + b"\0" * 64)
    path.chmod(0o755)
    return path


def test_wm82_a_windows_binary_must_be_a_pe_file(on_windows, monkeypatch, tmp_path):
    # WM82 — ELF · Mach-O 는 Windows 에서 「다른 플랫폼」(변이 rcmw-win-pe-header-unchecked)
    monkeypatch.setattr(worker_launch, "binary_version", lambda p: __version__)
    elf = _write(tmp_path / "elf.exe", worker_launch.elf_header_for("x86_64"))
    macho = _write(tmp_path / "macho.exe", worker_launch.macho_header_for("arm64"))
    pe = _write(tmp_path / "ok.exe", worker_launch.pe_header_for("x86_64"))
    for bad in (elf, macho):
        with pytest.raises(worker_launch.LaunchError, match="another platform"):
            worker_launch.check_file(bad, "rcmw", machine="AMD64")
    assert worker_launch.check_file(pe, "rcmw", machine="AMD64") == pe
    assert worker_launch.binary_archs(pe) == {"x86_64"}
    arm = _write(tmp_path / "arm.exe", worker_launch.pe_header_for("arm64"))
    with pytest.raises(worker_launch.LaunchError, match="built for arm64"):
        worker_launch.check_file(arm, "rcmw", machine="AMD64")


def test_wm82_a_pe_file_is_not_a_posix_binary(monkeypatch, tmp_path):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(worker_launch, "binary_version", lambda p: __version__)
    pe = _write(tmp_path / "ok", worker_launch.pe_header_for("x86_64"))
    pe.chmod(0o755)
    with pytest.raises(worker_launch.LaunchError, match="unknown platform"):
        worker_launch.check_file(pe, "rcmw", machine="x86_64")


def test_wm165_a_cache_rcmw_exe_of_another_version_stops_without_python(
    on_windows, monkeypatch, tmp_path
):
    # WM165 — 판이 다르면 LaunchError 한 줄, 물러서지 않는다(F68)
    pe = _write(tmp_path / "rcmw.exe", worker_launch.pe_header_for("x86_64"))
    monkeypatch.setattr(worker_binaries, "host_target", lambda: WIN_TARGET)
    monkeypatch.setattr(worker_binaries, "host_arch", lambda: "x86_64")
    monkeypatch.setattr(worker_binaries, "fetch", lambda *a, **k: pe)
    monkeypatch.setattr(worker_launch, "binary_version", lambda p: "0.0.1")
    cfg = WorkerConfig(server="http://192.0.2.10:8787", implementation="rust")
    with pytest.raises(worker_launch.LaunchError, match="reports version 0.0.1"):
        worker_launch.find_binary(cfg)


# ── 인계 문서의 Windows 키 · 종료 코드 표 ───────────────────────────────────────


def test_wm125_a_windows_handoff_has_the_lock_key_and_a_posix_one_does_not(tmp_path):
    vector = json.loads(VECTOR.read_text())
    cfg = WorkerConfig(server="http://192.0.2.10:8787", token="t", data_dir=str(tmp_path / "d"))
    kwargs = {"once": False, "following": False, "follow_tail": None, "follow_argv": ["worker"]}
    posix = worker_launch.handoff(cfg, windows=False, **kwargs)
    win = worker_launch.handoff(cfg, windows=True, **kwargs)
    assert sorted(posix) == vector["keys"]
    assert "session_lock_by_front" not in posix
    assert sorted(win) == sorted(vector["keys"] + vector["windows_keys"])
    assert win["session_lock_by_front"] is True


def test_wm125_the_vector_lists_the_windows_keys_and_the_front_codes():
    vector = json.loads(VECTOR.read_text())
    assert vector["windows_keys"] == list(worker_launch.WINDOWS_KEYS)
    codes = vector["windows_exit_codes"]
    assert codes == {
        "restart": worker_launch.FRONT_EXIT_RESTART,
        "leaving": worker_launch.FRONT_EXIT_LEAVING,
        "left": worker_launch.FRONT_EXIT_LEFT,
    }
    # 겹치지 않는다: 0 · 1 · 2 · 3(프로토콜) · 125(감독자) 와도, 서로도
    assert len(set(codes.values())) == 3
    assert not set(codes.values()) & {0, 1, 2, 3, 125}
    # POSIX 의 `keys` 는 그대로다
    assert "session_lock_by_front" not in vector["keys"]


def test_wm79_the_child_argv_names_a_handle_and_never_the_document():
    argv = worker_launch.rcmw_argv(Path("C:/x/rcmw.exe"), 1234, ["worker", "--once"])
    assert argv == [
        str(Path("C:/x/rcmw.exe")),
        "run",
        "--handoff-handle",
        "1234",
        "--",
        "worker",
        "--once",
    ]


def test_wm148_restart_env_drops_the_follow_variables_and_stamps_now():
    restart = {"argv": ["py"], "drop_env": ["RCM_FOLLOWED"], "stamp_env": "RCM_WORKER_RESTARTED_AT"}
    got = worker_launch.restart_env(
        {"PATH": "p", "RCM_FOLLOWED": "1", "A": "b"}, restart, 1700000000.9
    )
    assert got == {"PATH": "p", "A": "b", "RCM_WORKER_RESTARTED_AT": "1700000000"}


# ── 앞단: 가짜 OS 위에서 ────────────────────────────────────────────────────────


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.slept = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept += seconds
        self.now += seconds


class FakeSignals:
    def __init__(self):
        self.count = 0
        self.installed = 0

    def install(self):
        self.installed += 1

    def restore(self):
        self.installed -= 1


class FakeTree:
    """`winproc.Tree` 의 가짜 — `steps` 는 `proc.wait` 가 차례로 하는 일(정수는 종료, `"t"` 는
    시간 초과, 튜플 `("sig", n)` 은 신호 수를 올리고 시간 초과). `empties` 는 `wait_empty` 의 답."""

    def __init__(self, log, signals, steps, empties=(True,)):
        self.log = log
        self.signals = signals
        self.steps = list(steps)
        self.empties = list(empties)
        self.proc = _types.SimpleNamespace(pid=4242, wait=self._wait)

    def _wait(self, timeout=None):
        step = self.steps.pop(0)
        if isinstance(step, int):
            self.log.append(("exit", step))
            return step
        if isinstance(step, tuple):
            self.signals.count = step[1]
        raise _subprocess.TimeoutExpired("rcmw", timeout or 0)

    def ask_to_stop(self):
        self.log.append(("ask_to_stop",))
        return True

    def terminate(self, code=1):
        self.log.append(("terminate",))
        return True

    def wait_empty(self, seconds, **kw):
        self.log.append(("wait_empty", seconds))
        return self.empties.pop(0) if self.empties else True

    def close(self):
        self.log.append(("close",))


class Rig:
    """앞단 한 번을 가짜 OS 위에서 돌리는 자리 — 일어난 일은 모두 `log` 에 순서대로 쌓인다."""

    def __init__(
        self, steps, *, empties=(True,), state=None, lookups=(), lock_error=None, marker=None
    ):
        self.log: list[tuple] = []
        self.clock = FakeClock()
        self.signals = FakeSignals()
        self.said: list[str] = []
        self.tree = FakeTree(self.log, self.signals, steps, empties)
        self.state = state
        self.lookups = list(lookups)
        self.lock_error = lock_error
        self.execs: list[tuple] = []
        self.marker = marker  # `restarting` 파일의 내용(None 이면 없다)
        self.marker_reads = 0
        self.clear_marker_after: int | None = None
        self.wall_now = 5000.0
        #: 표식을 쓴 앞단이 살아 있나(`look_up` 이 그 pid 를 보면 산 것으로 답한다)
        self.marker_alive = True
        self.exec_error: OSError | None = None
        self.write_error: OSError | None = None

    def lock(self, path, seconds):
        self.log.append(("lock", Path(path).name, seconds))
        if self.lock_error:
            raise self.lock_error
        return "fd"

    def unlock(self, handle):
        self.log.append(("unlock",))

    def look_up(self, pid):
        self.log.append(("look_up", pid))
        if self.marker is not None and self.marker_alive and pid == self.marker.get("pid"):
            return winproc.Process(winproc.ALIVE, "win:1")
        step = self.lookups.pop(0) if self.lookups else winproc.Process(winproc.GONE, None)
        return step

    def spawn(self, binary, follow_argv, doc, env):
        self.log.append(("spawn", doc.get("session_lock_by_front")))
        return self.tree

    def read_state(self, path):
        if Path(path).name == worker_launch.RESTARTING_FILE:
            self.marker_reads += 1
            if self.clear_marker_after is not None and self.marker_reads > self.clear_marker_after:
                self.marker = None
            return self.marker
        return self.state

    def write_state(self, path, data):
        self.log.append(("write_state", Path(path).name, data["pid"]))
        if Path(path).name == worker_launch.RESTARTING_FILE:
            if self.write_error:
                raise self.write_error
            self.marker = dict(data)

    def remove_state(self, path):
        self.log.append(("remove_state", Path(path).name))
        if Path(path).name == worker_launch.RESTARTING_FILE:
            self.marker = None

    def execve(self, exe, argv, env):
        self.log.append(("execve",))
        self.execs.append((exe, list(argv), dict(env)))
        if self.exec_error:
            raise self.exec_error
        return None

    def ops(self):
        return worker_launch.FrontOps(
            mkdir=lambda p: self.log.append(("mkdir",)),
            lock=self.lock,
            unlock=self.unlock,
            look_up=self.look_up,
            spawn=self.spawn,
            read_state=self.read_state,
            write_state=self.write_state,
            remove_folder=lambda p: self.log.append(("remove_folder",)),
            signals=self.signals,
            say=self.said.append,
            clock=self.clock,
            sleep=self.clock.sleep,
            start_of=lambda pid: "win:555",
            remove_state=self.remove_state,
            wall=lambda: self.wall_now,
        )

    def run(self, tmp_path, *, environ=None):
        doc = {
            "data_dir": str(tmp_path / "data"),
            "session_lock_by_front": True,
            "restart": {
                "argv": ["py", "-P", "-c", "x", "worker"],
                "drop_env": ["RCM_FOLLOWED"],
                "stamp_env": "RCM_WORKER_RESTARTED_AT",
            },
        }
        return worker_launch.run_front(
            Path("rcmw.exe"),
            doc,
            ["worker"],
            environ=environ or {"PATH": "p", "RCM_FOLLOWED": "1"},
            execve=self.execve,
            ops=self.ops(),
        )

    def names(self):
        return [e[0] for e in self.log]


@pytest.mark.parametrize(
    "code,name",
    [
        (worker_launch.FRONT_EXIT_LEAVING, "leaving"),
        (worker_launch.FRONT_EXIT_LEFT, "left"),
        (worker_launch.FRONT_EXIT_RESTART, "restart"),
    ],
)
def test_wm148_leaving_left_and_restart_codes_release_the_lock_then_restart(tmp_path, code, name):
    # WM148 — leaving → 알리미, left → 치우기(둘 다 설치본을 다시 띄우면 표식을 보고 그 일을 한다),
    # 잠금은 Job 이 빈 뒤에 놓는다
    rig = Rig([code])
    assert rig.run(tmp_path) == 0
    names = rig.names()
    assert names.index("lock") < names.index("spawn") < names.index("wait_empty")
    assert names.index("wait_empty") < names.index("unlock") < names.index("execve")
    exe, argv, env = rig.execs[0]
    assert (exe, argv) == ("py", ["py", "-P", "-c", "x", "worker"])
    assert "RCM_FOLLOWED" not in env and env["RCM_WORKER_RESTARTED_AT"].isdigit()


@pytest.mark.parametrize("code", [0, 1, 2, 3, 125, 3221225477, 69, 73])
def test_wm148_every_other_code_keeps_the_lock_and_ends_with_the_same_code(tmp_path, code):
    # 변이 rcmw-win-front-releases-on-crash-code
    rig = Rig([code])
    assert rig.run(tmp_path) == code
    assert "unlock" not in rig.names() and "execve" not in rig.names()


def test_wm146_a_job_that_will_not_empty_keeps_the_lock_and_starts_nothing(tmp_path):
    # WM146 — 10초 · TerminateJobObject · 5초 뒤에도 남으면 잠금을 놓지 않고 치우기를 띄우지 않는다
    rig = Rig([worker_launch.FRONT_EXIT_LEFT], empties=(False, False))
    assert rig.run(tmp_path) == 1
    waits = [e for e in rig.log if e[0] == "wait_empty"]
    assert waits == [("wait_empty", 10.0), ("wait_empty", 5.0)]
    first, second = [i for i, n in enumerate(rig.names()) if n == "wait_empty"]
    assert first < rig.names().index("terminate") < second
    assert "unlock" not in rig.names() and "execve" not in rig.names()
    assert any("still" in line and "lock" in line for line in rig.said), rig.said


def test_wm146_a_job_that_empties_after_the_terminate_still_restarts(tmp_path):
    rig = Rig([worker_launch.FRONT_EXIT_LEAVING], empties=(False, True))
    assert rig.run(tmp_path) == 0
    assert "terminate" in rig.names() and "execve" in rig.names()


def test_wm169_a_signal_asks_rcmw_to_stop_and_the_front_waits_for_the_job(tmp_path):
    # WM169 — Ctrl-Break 로 앞단이 끝날 때도 Job 이 빈 뒤에 끝난다. 남으면 이유가 로그에 있다
    # WM77 — Ctrl-Break 한 번: 앞단은 rcmw 에 멈추라고 묻고(rcmw 가 도는 잡을 lost 로 보고) 종료 0
    rig = Rig([("sig", 1), "t", 0], empties=(False, False))
    assert rig.run(tmp_path) == 0
    assert "ask_to_stop" in rig.names() and "execve" not in rig.names()
    assert [e for e in rig.log if e[0] == "wait_empty"] == [
        ("wait_empty", 10.0),
        ("wait_empty", 5.0),
    ]
    assert any("still" in line for line in rig.said), rig.said
    assert "unlock" not in rig.names()  # 프로세스가 끝나면 OS 가 푼다


def test_wm169_a_second_signal_ends_the_tree_at_once(tmp_path):
    # WM77 — 두 번째 Ctrl-Break 는 기다리지 않고 트리를 끝낸다
    rig = Rig([("sig", 1), ("sig", 2), 0], empties=(True,))
    assert rig.run(tmp_path) == 0
    names = rig.names()
    assert names.index("ask_to_stop") < names.index("terminate") < names.index("exit")


def test_wm96_the_front_holds_the_lock_from_before_the_spawn_through_the_restart(tmp_path):
    # WM96 — 따라가기 재시작 사이에 치우기 · 알리미가 세션 잠금을 보면 앞단이 쥐고 있다. 잠금은
    # 첫 spawn 앞에 잡히고 Job 이 빈 뒤에야 놓인다. 놓기 직전에 `restarting` 표식을 남기고 폴더는
    # 그대로 둔다 — 잠금이 풀린 틈에도 치우기와 둘째 앞단이 「살아 있음」으로 본다(아래 시험들)
    rig = Rig([worker_launch.FRONT_EXIT_RESTART])
    assert rig.run(tmp_path) == 0
    names = rig.names()
    assert names.index("lock") < names.index("spawn") < names.index("wait_empty")
    between = names[names.index("lock") : names.index("unlock")]
    assert "unlock" not in between and "execve" not in between
    mark = [i for i, e in enumerate(rig.log) if e[:2] == ("write_state", "restarting")]
    assert mark and mark[0] < names.index("unlock"), (
        "the marker is written before the lock is released"
    )
    assert "remove_folder" not in names, "the folder (and its marker) stays for the next front"
    # 놓은 뒤 곧 다시 띄운다 — 그 사이에 표식에 `exec` 를 적는다(쓴 앞단이 사라져도 틈이다)
    assert names[names.index("unlock") + 1 :] == ["write_state", "execve"]
    assert rig.marker is not None and rig.marker["at"] == rig.wall_now


@pytest.mark.parametrize("code", [worker_launch.FRONT_EXIT_LEAVING, worker_launch.FRONT_EXIT_LEFT])
def test_wm96_a_leaving_or_left_code_leaves_no_marker_so_the_cleanup_can_run(tmp_path, code):
    # 치우기를 띄우는 코드에서 표식을 남기면 그 치우기가 스스로를 「살아 있는 워커」로 보고 멈춘다
    rig = Rig([code])
    assert rig.run(tmp_path) == 0
    assert "restarting" not in [e[1] for e in rig.log if e[0] == "write_state"]
    assert "remove_folder" in rig.names() and rig.marker is None


def test_wm96_the_restarted_front_removes_the_marker_once_it_holds_the_lock(tmp_path):
    rig = Rig([0], marker={"pid": 1, "at": rig_now()})
    env = {"PATH": "p", "RCM_WORKER_RESTARTED_AT": "1000"}
    assert rig.run(tmp_path, environ=env) == 0
    names = rig.names()
    assert names.index("lock") < names.index("remove_state") < names.index("spawn")
    assert rig.marker is None


def rig_now():
    return 5000.0 - 5  # 다섯 초 전에 남긴 표식(Rig 의 벽시계는 5000)


def test_wm96_a_second_front_waits_for_a_fresh_marker_and_then_gives_up(tmp_path):
    # 따라가기로 다시 뜬 앞단이 아니면(env 에 재시작 도장이 없다) 틈에 끼어들지 않는다 —
    # 잠금을 기다릴 때와 같다
    rig = Rig([0], marker={"pid": 1, "at": rig_now()})
    assert rig.run(tmp_path) == 1
    names = rig.names()
    assert "lock" not in names and "spawn" not in names and "remove_state" not in names
    assert rig.clock.slept >= worker_launch.FRONT_LOCK_SECONDS
    assert any("restarting" in line for line in rig.said), rig.said


def test_wm96_a_second_front_goes_on_once_the_marker_is_gone(tmp_path):
    rig = Rig([0], marker={"pid": 1, "at": rig_now()})
    rig.clear_marker_after = 3
    assert rig.run(tmp_path) == 0
    assert "spawn" in rig.names() and 0 < rig.clock.slept < worker_launch.FRONT_LOCK_SECONDS


def test_wm96_a_marker_older_than_sixty_seconds_is_ignored_and_removed(tmp_path):
    rig = Rig([0], marker={"pid": 1, "at": 5000.0 - worker_launch.RESTART_MARKER_SECONDS - 1})
    assert rig.run(tmp_path) == 0
    names = rig.names()
    assert rig.clock.slept == 0, "a stale marker is not waited for"
    assert names.index("lock") < names.index("remove_state") < names.index("spawn")
    assert rig.marker is None


def test_wm123_leaving_releases_the_lock_only_after_the_job_is_empty_then_cleanup_runs(tmp_path):
    # WM123 — `rcm leave`: rcmw 가 떠나기 코드로 끝나면 앞단이 Job 이 빈 뒤 잠금을 놓고 설치본을
    # 다시 띄워 치우기가 돈다(그 설치본이 표식을 보고 치운다)
    rig = Rig([worker_launch.FRONT_EXIT_LEAVING])
    assert rig.run(tmp_path) == 0
    names = rig.names()
    assert names.index("wait_empty") < names.index("unlock") < names.index("execve")


def test_wm124_the_lock_comes_first_and_the_new_rcmw_waits_for_the_old_pid(tmp_path):
    # WM124 — 두 rcmw 가 동시에 산 순간 0
    state = {"pid": 777, "start": "win:100"}
    alive = winproc.Process(winproc.ALIVE, "win:100")
    rig = Rig([0], state=state, lookups=[alive, alive, alive])
    assert rig.run(tmp_path) == 0
    names = rig.names()
    assert names[0] == "mkdir" and names.index("lock") < names.index("look_up")
    last_look = max(i for i, n in enumerate(names) if n == "look_up")
    assert last_look < names.index("spawn")
    assert [e for e in rig.log if e[0] == "look_up"] == [("look_up", 777)] * 4
    assert rig.clock.slept > 0
    assert ("write_state", "rcmw.json", 4242) in rig.log


def test_wm124_an_old_rcmw_that_stays_alive_stops_the_front_with_exit_one(tmp_path):
    state = {"pid": 777, "start": "win:100"}
    alive = winproc.Process(winproc.ALIVE, "win:100")
    rig = Rig([0], state=state, lookups=[alive] * 5000)
    assert rig.run(tmp_path) == 1
    assert "spawn" not in rig.names()
    assert 10.0 <= rig.clock.slept < 11.0
    assert any("777" in line for line in rig.said), rig.said


def test_wm147_a_reused_pid_is_not_waited_for(tmp_path):
    # WM147 — 생성 시각이 다르면(pid 재사용 · 재부팅) 기다리지 않고 바로 새 rcmw 를 띄운다
    # (변이 rcmw-win-front-waits-on-reused-pid)
    state = {"pid": 777, "start": "win:100"}
    other = winproc.Process(winproc.ALIVE, "win:200")
    rig = Rig([0], state=state, lookups=[other] * 5000)
    assert rig.run(tmp_path) == 0
    assert rig.clock.slept == 0.0 and "spawn" in rig.names()


@pytest.mark.parametrize("seen", [winproc.Process(winproc.GONE, None)])
def test_wm147_a_gone_pid_is_not_waited_for(tmp_path, seen):
    state = {"pid": 777, "start": "win:100"}
    rig = Rig([0], state=state, lookups=[seen])
    assert rig.run(tmp_path) == 0
    assert rig.clock.slept == 0.0 and "spawn" in rig.names()


def test_wm147_a_pid_whose_start_cannot_be_read_is_waited_for(tmp_path):
    state = {"pid": 777, "start": "win:100"}
    unreadable = winproc.Process(winproc.ALIVE, None)
    rig = Rig([0], state=state, lookups=[unreadable, winproc.Process(winproc.GONE, None)])
    assert rig.run(tmp_path) == 0
    assert rig.clock.slept > 0


def test_wm147_no_state_file_means_nothing_to_wait_for(tmp_path):
    rig = Rig([0], state=None)
    assert rig.run(tmp_path) == 0
    assert "look_up" not in rig.names() and rig.clock.slept == 0.0


def test_wm124_a_lock_that_is_held_stops_the_front_before_anything_starts(tmp_path):
    rig = Rig([0], lock_error=TimeoutError("held"))
    assert rig.run(tmp_path) == 1
    assert "spawn" not in rig.names() and "unlock" not in rig.names()
    assert any("another" in line for line in rig.said), rig.said


def test_wm125_the_front_spawns_rcmw_with_the_lock_key_in_the_document(tmp_path):
    rig = Rig([0])
    rig.run(tmp_path)
    assert ("spawn", True) in rig.log


def test_wm63_exec_rust_on_windows_runs_the_front_and_returns_its_code(
    on_windows, monkeypatch, tmp_path
):
    seen = {}

    def front(binary, doc, follow_argv, *, environ, execve, ops=None):
        seen["doc"] = doc
        return 70

    monkeypatch.setattr(worker_launch, "run_front", front)
    got = worker_launch.exec_rust(Path("rcmw.exe"), {"k": 1}, ["worker"], environ={}, execve=None)
    assert got == 70 and seen["doc"] == {"k": 1}


def _cmd_binary(tmp_path: Path, code: int) -> Path:
    path = tmp_path / "rcmw.cmd"
    path.write_text(f"@echo off\r\nexit /b {code}\r\n")
    return path


@windows_only
def test_wm148_real_front_runs_a_child_in_a_job_and_reads_the_left_code(tmp_path):
    # 진짜 Windows: 상속 핸들 인계로 띄운 자식이 left 코드로 끝나면 앞단이 잠금을 놓고 다시 띄운다
    data = tmp_path / "data"
    data.mkdir()
    execs = []
    doc = {
        "data_dir": str(data),
        "session_lock_by_front": True,
        "restart": {"argv": ["py"], "drop_env": [], "stamp_env": "S"},
    }
    code = worker_launch.run_front(
        _cmd_binary(tmp_path, worker_launch.FRONT_EXIT_LEFT),
        doc,
        ["worker"],
        environ=dict(os.environ),
        execve=lambda e, a, env: execs.append((e, a)),
    )
    assert code == 0 and execs and execs[0][0] == "py"
    folder = worker_launch.front_folder(data)
    assert not folder.exists() or not (folder / "rcmw.json").exists()


@windows_only
def test_wm76_a_front_killed_hard_takes_its_job_with_it(tmp_path):
    # WM76 — 앞단(Job 의 주인)이 강제로 죽으면 커널이 Job 을 닫아 트리를 끝낸다(`KILL_ON_JOB_CLOSE`)
    import subprocess

    owner = "; ".join(
        [
            "import subprocess, sys, time",
            "from remote_ci_monitor import winproc",
            "tree = winproc.spawn([sys.executable, '-c', 'import time; time.sleep(120)'],"
            " stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)",
            "print(tree.pid, flush=True)",
            "time.sleep(120)",
        ]
    )
    front = subprocess.Popen(
        [sys.executable, "-c", owner], stdout=subprocess.PIPE, text=True, cwd=str(tmp_path)
    )
    try:
        pid = int(front.stdout.readline())
        assert winproc.look_up(pid).state == winproc.ALIVE
        front.kill()
        front.wait(timeout=30)
        deadline = time.monotonic() + 30
        while winproc.look_up(pid).state != winproc.GONE and time.monotonic() < deadline:
            time.sleep(0.05)
        assert winproc.look_up(pid).state == winproc.GONE
    finally:
        front.kill()
        front.stdout.close()


@windows_only
def test_wm79_the_handoff_file_is_private_in_the_front_folder_and_goes_with_its_last_handle(
    tmp_path, monkeypatch
):
    # WM79 — 인계 문서(토큰이 든다)는 %TEMP% 의 이름 없는 파일이 아니라 앞단 폴더(비공개)의
    # 파일이다. 자식이 상속받는 핸들 하나로 읽히고, 마지막 핸들이 닫히면 파일이 사라진다
    import _winapi
    import msvcrt

    from remote_ci_monitor import winfiles, winproc

    data = tmp_path / "data"
    data.mkdir()
    folder = worker_launch.front_folder(data)
    worker_launch._real_mkdir(folder)
    doc = {"data_dir": str(data), "token": "t" * 8, "restart": {"stamp_env": "S"}}
    seen: dict = {}

    def fake_spawn(argv, **kwargs):
        handle = int(argv[argv.index("--handoff-handle") + 1])
        here = _winapi.GetCurrentProcess()
        copy = _winapi.DuplicateHandle(here, handle, here, 0, False, 2)  # DUPLICATE_SAME_ACCESS
        with os.fdopen(msvcrt.open_osfhandle(copy, os.O_RDONLY), "rb") as fh:
            seen["text"] = fh.read()
        seen["files"] = sorted(p for p in folder.iterdir() if p.name.startswith("handoff-"))
        seen["inheritable"] = os.get_handle_inheritable(handle)
        seen["problem"] = [winfiles.private_problem(p) for p in seen["files"]]
        return object()

    monkeypatch.setattr(winproc, "spawn", fake_spawn)
    worker_launch._real_spawn(Path("rcmw.exe"), ["worker"], doc, {})
    assert json.loads(seen["text"]) == doc
    assert len(seen["files"]) == 1, "the document is a file in the front folder"
    assert seen["problem"] == [None]
    assert seen["inheritable"] is True
    assert sorted(folder.iterdir()) == [], "nothing is left once the last handle is closed"


def _link_to(target: Path, link: Path) -> None:
    """`link` 가 `target` 폴더를 가리키게 한다(Windows 는 정션 — 권한이 필요 없다)."""
    if sys.platform == "win32":
        import subprocess

        done = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=False
        )
        if done.returncode != 0:
            pytest.skip("cannot make a junction here")
    else:
        link.symlink_to(target, target_is_directory=True)


def test_wm96_the_front_folder_is_the_same_whatever_link_names_the_data_dir(tmp_path):
    # WM96 — 앞단 폴더 이름은 `data_dir` 의 진짜 경로에서 정해진다. 같은 폴더를 다른 이름(링크)으로
    # 가리키는 두 앞단이 서로 다른 잠금을 쥐고 같은 데이터를 쓰는 일이 없다
    real = tmp_path / "data"
    real.mkdir()
    link = tmp_path / "alias"
    _link_to(real, link)
    assert worker_launch.front_folder(link).name == worker_launch.front_folder(real).name


@windows_only
def test_wm96_a_front_folder_that_is_a_link_or_not_mine_is_refused(tmp_path):
    # WM96 — 이미 있는 앞단 폴더가 정션이면 따라가지 않고 거절한다(내 것이 아닌 폴더에 잠금 · 문서를
    # 두지 않는다). 내가 만든 비공개 폴더는 다시 열어도 된다
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    folder = tmp_path / "data" / "worker-sessions" / ("f" * 32)
    folder.parent.mkdir(parents=True)
    _link_to(elsewhere, folder)
    with pytest.raises(FileExistsError):
        worker_launch._real_mkdir(folder)
    mine = tmp_path / "data" / "worker-sessions" / ("e" * 32)
    worker_launch._real_mkdir(mine)
    worker_launch._real_mkdir(mine)  # 두 번째는 이미 있는 내 폴더


@pytest.mark.parametrize("state", [{"pid": 777}, {"pid": 777, "start": None}])
def test_wm147_a_live_pid_whose_recorded_start_is_missing_is_waited_for(tmp_path, state):
    # 세션 파일에 생성 시각이 없으면 같은 프로세스인지 알 수 없다 — 시각을 못 읽은 산 프로세스와
    # 같게 기다린다(두 rcmw 가 함께 사는 것보다 기다리는 쪽이 안전하다)
    other = winproc.Process(winproc.ALIVE, "win:200")
    rig = Rig([0], state=state, lookups=[other] * 5000)
    assert rig.run(tmp_path) == 1
    assert "spawn" not in rig.names() and rig.clock.slept >= 10.0


def test_wm96_a_marker_from_a_front_that_is_gone_is_dead_and_removed(tmp_path):
    # 표식을 쓴 앞단이 다시 띄우러 가지도 못하고 사라졌으면 60초를 기다릴 까닭이 없다
    rig = Rig([0], marker={"pid": 9, "at": rig_now()})
    rig.marker_alive = False
    assert rig.run(tmp_path) == 0
    names = rig.names()
    assert rig.clock.slept == 0, "a dead marker is not waited for"
    assert names.index("lock") < names.index("remove_state") < names.index("spawn")
    assert ("look_up", 9) in rig.log


def test_wm96_a_marker_marked_exec_outlives_its_writer(tmp_path):
    # Windows 의 exec 은 새 프로세스를 띄우고 옛 프로세스가 끝난다 — pid 가 사라져도 틈이다
    rig = Rig([0], marker={"pid": 9, "at": rig_now(), "exec": True})
    rig.marker_alive = False
    assert rig.run(tmp_path) == 1
    assert rig.clock.slept >= worker_launch.FRONT_LOCK_SECONDS and "spawn" not in rig.names()


def test_wm96_restart_in_progress_ignores_and_removes_a_marker_of_a_gone_pid(tmp_path):
    import json
    import time

    folder = tmp_path / "front"
    folder.mkdir()
    mark = folder / worker_launch.RESTARTING_FILE
    now = time.time()

    def gone(pid):
        return winproc.Process(winproc.GONE, None)

    def alive(pid):
        return winproc.Process(winproc.ALIVE, "win:1")

    mark.write_text(json.dumps({"pid": 9, "at": now - 5}))
    assert worker_launch.restart_in_progress(folder, now, look_up=alive) is True
    assert worker_launch.restart_in_progress(folder, now, look_up=gone) is False
    assert not mark.exists()
    mark.write_text(json.dumps({"pid": 9, "at": now - 5, "exec": True}))
    assert worker_launch.restart_in_progress(folder, now, look_up=gone) is True


def test_wm96_a_marker_more_than_sixty_seconds_in_the_future_is_ignored_and_removed(tmp_path):
    rig = Rig([0], marker={"pid": 1, "at": 5000.0 + worker_launch.RESTART_MARKER_SECONDS + 1})
    assert rig.run(tmp_path) == 0
    names = rig.names()
    assert rig.clock.slept == 0, "a marker from the future is not waited for"
    assert names.index("lock") < names.index("remove_state") < names.index("spawn")
    assert rig.marker is None


def test_wm96_a_failed_reexec_does_not_leave_a_marker_behind(tmp_path):
    rig = Rig([worker_launch.FRONT_EXIT_RESTART])
    rig.exec_error = OSError(13, "denied")
    assert rig.run(tmp_path) == 1
    assert any("restart failed" in line for line in rig.said), rig.said
    assert rig.marker is None, "nobody is coming to take over: the marker goes"
    names = rig.names()
    assert names.index("execve") < len(names) - 1 and names[-1] == "remove_state"


def test_wm96_a_marker_that_cannot_be_written_is_said(tmp_path):
    rig = Rig([worker_launch.FRONT_EXIT_RESTART])
    rig.write_error = OSError(5, "disk")
    assert rig.run(tmp_path) == 0
    assert any("restart mark" in line for line in rig.said), rig.said
    assert "execve" in rig.names(), "the restart goes on without it"


def test_wm96_the_marker_says_exec_just_before_the_front_goes(tmp_path):
    rig = Rig([worker_launch.FRONT_EXIT_RESTART])
    assert rig.run(tmp_path) == 0
    assert rig.marker is not None and rig.marker.get("exec") is True
    names = rig.names()
    assert names.index("unlock") < len(names) - 1 and names[-1] == "execve"


@windows_only
def test_wm79_a_stale_handoff_file_and_its_temp_name_are_swept(tmp_path, monkeypatch):
    from remote_ci_monitor import winproc as wp

    data = tmp_path / "data"
    data.mkdir()
    folder = worker_launch.front_folder(data)
    worker_launch._real_mkdir(folder)
    (folder / "handoff-old.json").write_text("{}")
    (folder / ".handoff-old.json.ab12cd34").write_text("{}")  # write_private 의 임시 이름
    (folder / "rcmw.json").write_text("{}")
    monkeypatch.setattr(wp, "spawn", lambda argv, **kw: object())
    worker_launch._real_spawn(Path("rcmw.exe"), ["worker"], {"data_dir": str(data)}, {})
    assert sorted(p.name for p in folder.iterdir()) == ["rcmw.json"]


@windows_only
def test_wm79_a_real_child_reads_the_document_after_the_parent_closed_its_copy(tmp_path):
    # 부모가 쥔 핸들을 닫은 뒤에야 자식이 읽는다 — 자식이 닫으면 파일이 사라진다
    import subprocess

    folder = tmp_path / "front"
    folder.mkdir()
    code = (
        "import msvcrt, os, sys\n"
        "sys.stdin.readline()\n"
        "fd = msvcrt.open_osfhandle(int(sys.argv[1]), os.O_RDONLY)\n"
        "sys.stdout.write(os.read(fd, 100).decode() + '!')\n"
        "sys.stdout.flush()\n"
        "os.close(fd)\n"
    )
    with worker_launch._handoff_handle(folder, b"the-document") as handle:
        child = subprocess.Popen(
            [sys.executable, "-c", code, str(handle)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            startupinfo=subprocess.STARTUPINFO(lpAttributeList={"handle_list": [handle]}),
            close_fds=True,
        )
    # 여기서 부모의 복사본은 닫혔다
    try:
        out, _ = child.communicate(b"go\n", timeout=30)
    finally:
        child.kill()
    assert out.decode() == "the-document!"
    assert child.returncode == 0
    assert sorted(folder.iterdir()) == [], "the file went with the last handle"
