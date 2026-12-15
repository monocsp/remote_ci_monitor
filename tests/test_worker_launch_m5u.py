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
