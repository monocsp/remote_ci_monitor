"""서버와 진단이 말하는 워커 구현(M5u PR7 · 결정 374 · Q9 (a) · RW35 · RW24 · RW25).

서버 쪽(RW35): Rust 워커만 등록 본문 최상위에 `"worker_impl": "rust"` 를 싣는다(PR4). 서버는
`_register_session` 의 두 갈래(같은 세션의 재등록 · 새 세션)에서 그 값을 읽어 호스트 사실과 따로
메모리에 둔다. `"rust"` · `"python"` 만 받고 그 밖은 없음이다. 토큰 있는 머신 문서에는
`worker_impl` 로, `rcm machines --machine` 에는 `impl` 줄의 「rust」나 「—」로 보인다. 키를 안
보내는 Python 워커를 서버가 python 으로 지어내지 않는다. `_check_pairing` 이 거절한 등록은 표식을
바꾸지 않는다.

진단 쪽(RW24 · RW25): `rcm worker --check` 와 `rcm doctor --role worker` 가 `worker impl` 행으로
지금 고른 구현과 바이너리(경로 · 버전 · target · sha256)를 한 줄로 말하고, 바이너리를 못 쓰면
고치는 법을 말한다. 바이너리의 `--version` 은 가짜로 바꾼다 — cargo 가 필요 없다.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import hashlib
import json
import os
import platform
import sys
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import __version__, cli, doctor, follow, worker_launch
from remote_ci_monitor.capabilities import HOST_FACT_KEYS
from remote_ci_monitor.remote_worker import HOST_KEYS
from test_doctor_cli import plist, preset, run_json, spec_doc
from test_server_m5n import MACHINE_KEYS
from test_worker_api import WorkerServer
from test_worker_launch_m5u import check_rows, fake_binary, write_toml

ROW = "worker impl"
UNSET_FIX = (
    'set rust_binary (or RCM_WORKER_RUST_BINARY) to the rcmw path, or use implementation = "python"'
)
QUARANTINE = "com.apple.quarantine"


@pytest.fixture
def srv(tmp_path):
    s = WorkerServer(tmp_path)
    yield s
    s.close()


def machine(srv: WorkerServer, worker: str, *, token: str | None = "alice") -> dict[str, Any]:
    status, doc = srv.req("GET", "/api/machines", token=token)
    assert status == 200, doc
    return {m["id"]: m for m in doc["machines"]}[worker]


# ── RW35 서버가 아는 구현 ─────────────────────────────────────────────────────


def test_rw35_a_rust_worker_shows_rust_and_a_python_worker_has_no_key(srv):
    # Rust 워커(build-02)와 Python 워커(build-03)가 같은 서버에 붙는다
    srv.registered("build-02", worker_impl="rust")
    srv.registered("build-03")
    assert machine(srv, "build-02").get("worker_impl") == "rust"
    # 키를 안 보낸 Python 워커는 키가 없다 — 서버가 python 으로 지어내지 않는다
    assert "worker_impl" not in machine(srv, "build-03")


def test_rw35_b_every_registration_replaces_the_marker(srv):
    # 같은 이름으로 Rust 프로세스 뒤에 Python 프로세스가 등록하고 다시 Rust 가 등록한다
    srv.registered("build-02", worker_impl="rust")
    srv.new_process("build-02")
    srv.registered("build-02")
    assert "worker_impl" not in machine(srv, "build-02"), "앞 프로세스의 값을 물려받았다"
    srv.new_process("build-02")
    srv.registered("build-02", worker_impl="rust")
    assert machine(srv, "build-02").get("worker_impl") == "rust"
    # 같은 세션의 재등록(레인의 `not_registered`)도 그 등록의 값으로 바꾼다
    srv.registered("build-02", worker_impl="python")
    assert machine(srv, "build-02").get("worker_impl") == "python"
    srv.registered("build-02")
    assert "worker_impl" not in machine(srv, "build-02")


@pytest.mark.parametrize(
    "value",
    ["RUST", "Rust", "rust ", "go", "", 1, 0, True, None, ["rust"], {"rust": 1}, "r" * 65],
    ids=lambda v: repr(v)[:20],
)
def test_rw35_c_a_value_outside_rust_and_python_is_no_marker(srv, value):
    # 틀린 값(다른 문자열 · 숫자 · 64자 넘음 · 다른 타입)은 없음이다. 등록 자체는 된다
    srv.registered("build-02", worker_impl="rust")
    srv.new_process("build-02")
    srv.registered("build-02", worker_impl=value)
    assert "worker_impl" not in machine(srv, "build-02"), value


def test_rw35_c_python_is_kept_as_python(srv):
    srv.registered("build-02", worker_impl="python")
    assert machine(srv, "build-02").get("worker_impl") == "python"


def test_rw35_d_a_registration_refused_by_pairing_leaves_no_marker(tmp_path):
    # 짝지은 토큰 — 증명 없는 등록(403)과 묶인 풀이 아닌 등록(409)은 `_check_pairing` 에서 거절된다
    from test_pairing_pool import PoolServer

    pp = PoolServer(tmp_path)
    try:
        w = pp.pair_worker()
        name = w["name"]
        pp.proof_registered(w)  # Python 워커 — 키 없음
        assert "worker_impl" not in machine(pp, name)
        status, doc = pp.register(name, pool="default", worker_impl="rust")
        assert (status, doc.get("code")) == (403, "pair_proof_required"), doc
        assert "worker_impl" not in machine(pp, name), "거절된 등록이 표식을 남겼다"
        pp.new_process(name)
        proof = pp.proof(w, pp.session(name))
        status, doc = pp.register(name, pool="x", worker_impl="rust", pair_proof=proof)
        assert (status, doc.get("code")) == (409, "pool_mismatch"), doc
        assert "worker_impl" not in machine(pp, name), "거절된 등록이 표식을 남겼다"
        # 대조: 받아들인 등록의 표식은 그 뒤에 거절된 등록이 지우지도 않는다
        pp.proof_registered(w, worker_impl="rust")
        assert machine(pp, name).get("worker_impl") == "rust"
        pp.new_process(name)
        status, doc = pp.register(name, pool="default")
        assert status == 403, doc
        assert machine(pp, name).get("worker_impl") == "rust"
    finally:
        pp.close()


def test_rw35_e_the_token_less_machine_document_keeps_its_key_set(srv):
    # 토큰 없는 머신 문서의 키 집합(`MACHINE_KEYS`)과 호스트 사실 아홉 키는 그대로다
    srv.registered("build-02", worker_impl="rust")
    anonymous = machine(srv, "build-02", token=None)
    assert set(anonymous) == MACHINE_KEYS, set(anonymous) ^ MACHINE_KEYS
    assert "worker_impl" not in anonymous
    assert HOST_KEYS == HOST_FACT_KEYS and len(HOST_FACT_KEYS) == 9
    assert "worker_impl" not in HOST_FACT_KEYS
    assert "worker_impl" not in (machine(srv, "build-02").get("host") or {})


def test_rw35_f_an_older_server_drops_the_key_and_still_registers(srv, monkeypatch):
    # 옛 서버(키를 모름) — 등록의 모르는 최상위 키는 버린다. 이 서버가 그 키를 읽지 않던 때와 같게
    # 읽기를 빼도 등록은 200 이고 문서에는 키가 없다
    monkeypatch.setattr(srv.app, "remember_worker_impl", lambda worker, raw: None, raising=False)
    body = srv.registered("build-02", worker_impl="rust", some_future_key={"x": 1})
    assert body.get("worker_session_id") or body, body
    assert "worker_impl" not in machine(srv, "build-02")


def test_rw35_g_rcm_machines_shows_rust_or_a_dash(srv, tmp_path, monkeypatch, capsys):
    # e2e: 진짜 서버 → `rcm machines --machine <id>`(텍스트 · --json)
    srv.registered("build-02", worker_impl="rust")
    srv.registered("build-03")
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    for var in ("XDG_CONFIG_HOME", "RCM_CONFIG", "RCM_LABEL", follow.ENV_MODE):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{srv.port}")
    monkeypatch.setenv("RCM_TOKEN", srv.tokens["alice"])

    def run(*argv: str) -> str:
        code = cli.main(["machines", *argv])
        cap = capsys.readouterr()
        assert code == 0, cap.err
        return cap.out

    doc = json.loads(run("--machine", "build-02", "--json"))
    assert doc.get("worker_impl") == "rust"
    assert "worker_impl" not in json.loads(run("--machine", "build-03", "--json"))
    lines = run("--machine", "build-02").splitlines()
    assert "impl     rust" in lines, lines
    assert lines.index("impl     rust") == 2, lines  # 머리 · host 다음
    assert "impl     —" in run("--machine", "build-03").splitlines()


def test_rw35_g_machine_detail_cleans_what_the_server_sent():
    # 서버가 보낸 문자열은 rust · python 만 그대로 보인다 — 다른 값(제어 문자 포함)은 —
    base = {"id": "w", "kind": "remote", "pool": "p"}
    for value, shown in [("rust", "rust"), ("python", "python"), ("\x1b[2Jx", "—"), (7, "—")]:
        lines = cli._machine_detail({**base, "worker_impl": value})
        assert f"impl     {shown}" in lines, (value, lines)
    assert "impl     —" in cli._machine_detail(base)


def test_rw35_b_a_server_restart_forgets_the_marker_until_the_worker_registers(tmp_path):
    # 표식은 메모리에만 있다(결정 374). 서버가 다시 떠도 워커의 세션은 DB 에 남아 heartbeat 가
    # 그대로 받아들여진다 — 재등록이 없으니 표식은 워커가 다시 등록할 때까지 —(operating.md)
    from test_server_m5n import M5nServer

    first = M5nServer(tmp_path)
    tokens = first.tokens
    try:
        first.registered("build-02", worker_impl="rust", pool="mac2")
        assert machine(first, "build-02").get("worker_impl") == "rust"
    finally:
        first.close()
    again = M5nServer(tmp_path, tokens=tokens)
    try:
        status, body = again.heartbeat("build-02")
        assert status == 200, body  # 같은 세션 — `not_registered` 가 아니다
        assert "worker_impl" not in machine(again, "build-02")
        again.registered("build-02", worker_impl="rust", pool="mac2")
        assert machine(again, "build-02").get("worker_impl") == "rust"
    finally:
        again.close()


# ── RW24 · RW25 `rcm worker --check` 의 구현 행 ────────────────────────────────


@pytest.fixture
def check_server(monkeypatch, tmp_path):
    """진짜 `/worker/*` 서버와 그 워커 토큰(test_worker_launch_m5u 의 같은 이름 픽스처와 같다)."""
    from test_cli_worker import TOKEN_ENV, WORKER, make_server

    for name in (*follow.BOOT_ENV, "RCM_SERVER", "RCM_CLIENT_VERSION", follow.ENV_MODE):
        monkeypatch.delenv(name, raising=False)
    for name in ("RCM_WORKER_IMPLEMENTATION", "RCM_WORKER_RUST_BINARY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    home = tmp_path / "home"
    (home / ".local" / "share").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    s = make_server(tmp_path / "srv")
    monkeypatch.setenv(TOKEN_ENV, s.tokens[WORKER])
    s.secret = s.tokens[WORKER]
    yield s
    s.close()


@pytest.fixture
def version_ok(monkeypatch):
    monkeypatch.setattr(worker_launch, "binary_version", lambda path: __version__)


def target() -> str:
    """이 머신의 Rust target 이름(배포 target 과 같은 꼴)."""
    arch = {"arm64": "aarch64", "aarch64": "aarch64", "x86_64": "x86_64", "amd64": "x86_64"}[
        platform.machine().lower()
    ]
    return f"{arch}-apple-darwin" if sys.platform == "darwin" else f"{arch}-unknown-linux-gnu"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(capsys, cfg: Path) -> tuple[int, str, dict[str, tuple[str, str]]]:
    code = cli.main(["worker", "--config", str(cfg), "--check"])
    out = capsys.readouterr().out
    return code, out, check_rows(out)


def names(out: str) -> list[str]:
    return list(check_rows(out))


def rust_toml(tmp_path: Path, srv, binary: Path | None) -> Path:
    line = f'rust_binary = "{binary}"\n' if binary else ""
    url = f"http://127.0.0.1:{srv.port}"
    body = f'implementation = "rust"\n{line}server = "{url}"\npool = "linux"\n'
    return write_toml(tmp_path, body)


def test_rw24_rw25_check_names_the_python_implementation(tmp_path, check_server, capsys):
    url = f"http://127.0.0.1:{check_server.port}"
    code, out, rows = check(capsys, write_toml(tmp_path, f'server = "{url}"\npool = "linux"\n'))
    assert rows.get(ROW) == ("ok", "python"), out
    assert code == 0, out
    assert check_server.secret not in out


def test_rw24_rw25_check_says_which_variable_chose_the_implementation(
    tmp_path, check_server, capsys, monkeypatch
):
    # 되돌리기(RW25): env 가 파일을 이긴다 — 행이 그 변수를 말해야 파일만 고친 사람이 안다
    monkeypatch.setenv("RCM_WORKER_IMPLEMENTATION", "python")
    url = f"http://127.0.0.1:{check_server.port}"
    cfg = write_toml(tmp_path, f'implementation = "rust"\nserver = "{url}"\npool = "linux"\n')
    code, out, rows = check(capsys, cfg)
    assert rows.get(ROW) == ("ok", "python (RCM_WORKER_IMPLEMENTATION)"), out
    assert code == 0, out


def test_rw24_check_shows_rust_with_path_version_target_and_sha256(
    tmp_path, check_server, capsys, version_ok
):
    binary = fake_binary(tmp_path)
    code, out, rows = check(capsys, rust_toml(tmp_path, check_server, binary))
    want = f"rust · {binary} · v{__version__} · {target()} · sha256 {sha(binary)}"
    assert rows.get(ROW) == ("ok", want), out
    assert rows.get("rust binary") == ("ok", f"{binary} · v{__version__}"), out
    assert code == 0, out
    assert check_server.secret not in out


@pytest.mark.parametrize("reported", [__version__, "0.0.1"])
def test_rw24_p3r1_l2_check_runs_rcmw_version_once_for_both_rows(
    tmp_path, check_server, capsys, monkeypatch, reported
):
    # P3 1라운드 L2 — `rust binary` 행과 `worker impl` 행은 한 번의 검사(`rcmw --version`)를 함께
    # 쓴다. 행 내용 · 종료 코드는 그대로다
    calls: list[Path] = []

    def version(path: Path) -> str:
        calls.append(path)
        return reported

    monkeypatch.setattr(worker_launch, "binary_version", version)
    binary = fake_binary(tmp_path)
    code, out, rows = check(capsys, rust_toml(tmp_path, check_server, binary))
    assert calls == [binary], out
    if reported == __version__:
        assert rows.get("rust binary") == ("ok", f"{binary} · v{__version__}"), out
        assert rows.get(ROW, ("", ""))[0] == "ok" and code == 0, out
    else:
        assert rows.get("rust binary", ("", ""))[0] == "FAIL", out
        assert rows.get(ROW, ("", ""))[0] == "warn" and code == 1, out


def test_rw24_the_existing_check_rows_keep_their_names_and_order(
    tmp_path, check_server, capsys, version_ok
):
    # 구현 행 하나가 `data dir` 행 다음에 더해질 뿐이다(Rust 면 PR4 의 `rust binary` 행이 python
    # 행 다음에 있다). 다른 행의 이름과 차례는 Python 설정 · Rust 설정 어느 쪽이든 같다
    url = f"http://127.0.0.1:{check_server.port}"
    _, py_out, _ = check(capsys, write_toml(tmp_path, f'server = "{url}"\npool = "linux"\n'))
    _, rs_out, _ = check(capsys, rust_toml(tmp_path, check_server, fake_binary(tmp_path)))
    py, rs = names(py_out), names(rs_out)
    assert py[0] == "python" and py.count(ROW) == 1, py_out
    assert py[py.index(ROW) - 1] == "data dir", py_out
    assert rs[:2] == ["python", "rust binary"], rs_out
    assert rs[rs.index(ROW) - 1] == "data dir", rs_out
    assert [n for n in py if n != ROW] == [n for n in rs if n not in (ROW, "rust binary")]


def _setxattr(path: Path, name: str, value: bytes) -> None:
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    fn = libc.setxattr
    fn.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_uint32,
        ctypes.c_int,
    ]
    fn.restype = ctypes.c_int
    if fn(os.fsencode(path), name.encode(), value, len(value), 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "setxattr")


def quarantined_binary(tmp_path: Path) -> Path:
    binary = fake_binary(tmp_path)
    _setxattr(binary, QUARANTINE, b"0081;00000000;Safari;")
    return binary


@pytest.mark.parametrize(
    "problem, fix",
    [
        ("unset", UNSET_FIX),
        ("missing", "put rcmw at {binary} or point rust_binary at it"),
        ("not_executable", "chmod +x {binary}"),
        ("wrong_arch", "use an rcmw built for {target}"),
        ("wrong_version", f"use the rcmw of v{__version__}"),
    ],
)
def test_rw24_check_says_how_to_fix_a_binary_the_start_would_refuse(
    tmp_path, check_server, capsys, monkeypatch, problem, fix
):
    # 바이너리 없음 · 실행 권한 없음 · 아키텍처 불일치 · 다른 판 — `rust binary` 행이 시작의 한
    # 줄(FAIL)이고 구현 행이 고치는 법이다. FAIL 은 여전히 `rust binary` 하나다(PR4 의 계약)
    other = "x86_64" if platform.machine() in ("arm64", "aarch64") else "arm64"
    reported = "0.0.1" if problem == "wrong_version" else __version__
    monkeypatch.setattr(worker_launch, "binary_version", lambda p: reported)
    binary = {
        "unset": lambda: None,
        "missing": lambda: tmp_path / "nope" / "rcmw",
        "not_executable": lambda: fake_binary(tmp_path, mode=0o644),
        "wrong_arch": lambda: fake_binary(tmp_path, arch=other),
        "wrong_version": lambda: fake_binary(tmp_path),
    }[problem]()
    code, out, rows = check(capsys, rust_toml(tmp_path, check_server, binary))
    mark, detail = rows.get(ROW, ("", ""))
    assert mark == "warn", out
    assert detail.startswith("rust · "), out
    assert fix.format(binary=binary, target=target()) in detail, out
    assert [n for n, (m, _) in rows.items() if m == "FAIL"] == ["rust binary"], out
    assert code == 1, out


@pytest.mark.skipif(sys.platform != "darwin", reason="com.apple.quarantine is macOS only")
def test_rw24_check_names_the_quarantine_attribute_and_how_to_clear_it(
    tmp_path, check_server, capsys, version_ok
):
    # 브라우저로 받은 바이너리(격리 속성) — `--version` 이 돌아도 구현 행이 warn 과 지우는 법이다
    binary = quarantined_binary(tmp_path)
    code, out, rows = check(capsys, rust_toml(tmp_path, check_server, binary))
    mark, detail = rows.get(ROW, ("", ""))
    assert mark == "warn", out
    assert f"xattr -d {QUARANTINE} {binary}" in detail, out
    assert f"sha256 {sha(binary)}" in detail, out
    assert code == 0, out  # warn 은 종료 코드를 바꾸지 않는다


def test_rw24_check_warns_when_the_reader_finds_the_quarantine_attribute(
    tmp_path, check_server, capsys, monkeypatch, version_ok
):
    # 위 시험은 진짜 확장 속성을 붙여 macOS 에서만 돈다. 행이 그 사실을 읽는지는 OS 와 상관없다
    binary = fake_binary(tmp_path)
    monkeypatch.setattr(doctor, "quarantined", lambda path: True)
    code, out, rows = check(capsys, rust_toml(tmp_path, check_server, binary))
    mark, detail = rows.get(ROW, ("", ""))
    assert mark == "warn", out
    assert f"xattr -d {QUARANTINE} {binary}" in detail, out
    assert code == 0, out


@pytest.mark.skipif(sys.platform != "darwin", reason="com.apple.quarantine is macOS only")
def test_rw24_a_quarantined_binary_that_will_not_run_is_explained_by_the_attribute(
    tmp_path, check_server, capsys, monkeypatch
):
    # 격리 속성 때문에 `--version` 이 돌지 않으면 시작은 「reports version (none)」 — 고치는 법은
    # 다른 판을 받으라는 말이 아니라 격리 속성을 지우라는 말이다
    monkeypatch.setattr(worker_launch, "binary_version", lambda p: None)
    binary = quarantined_binary(tmp_path)
    code, out, rows = check(capsys, rust_toml(tmp_path, check_server, binary))
    assert rows["rust binary"][0] == "FAIL", out
    mark, detail = rows.get(ROW, ("", ""))
    assert mark == "warn" and f"xattr -d {QUARANTINE} {binary}" in detail, out
    assert "use the rcmw of" not in detail, out
    assert code == 1, out


def test_rw24_the_quarantine_reader_sees_only_that_attribute(tmp_path):
    binary = fake_binary(tmp_path)
    assert doctor.quarantined(binary) is False
    if sys.platform == "darwin":
        _setxattr(binary, "com.example.other", b"x")
        assert doctor.quarantined(binary) is False
        _setxattr(binary, QUARANTINE, b"0081;00000000;Safari;")
        assert doctor.quarantined(binary) is True
    assert doctor.quarantined(tmp_path / "nope") is False


# ── RW24 · RW25 `rcm doctor --role worker` 의 구현 행 ──────────────────────────


@pytest.fixture
def doctor_env(tmp_path, monkeypatch):
    """test_doctor_cli 의 `env` · `srv` · `svcbin` 과 같은 준비(그 파일의 픽스처를 그대로 쓴다)."""
    from fake_rcm_http import FakeRcm

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    for var in (
        "XDG_CONFIG_HOME",
        "RCM_CONFIG",
        "RCM_SERVER",
        "RCM_TOKEN",
        "JAVA_HOME",
        "XDG_RUNTIME_DIR",
        "RCM_WORKER_IMPLEMENTATION",
        "RCM_WORKER_RUST_BINARY",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("USER", "tester")
    monkeypatch.setenv("LOGNAME", "tester")
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("RCM_WORKER_TOKEN", "rcm-td-worker-token")
    monkeypatch.setattr(doctor, "is_tty", lambda: False)
    svcbin = home / "svcbin"
    svcbin.mkdir()
    s = FakeRcm()
    s.route("GET", "/api/health", {"ok": True, "version": __version__})
    s.route("GET", "/api/whoami", {"name": "mbp", "admin": False, "kind": "worker"})
    s.route("GET", "/worker/spec", spec_doc(preset("build", requires=())))
    s.svcbin = svcbin
    yield s
    s.close()


def run_doctor(capsys, tmp_path: Path, srv, body: str, svc_env=None) -> tuple[int, dict]:
    cfg = write_toml(tmp_path, f'server = "{srv.url}"\npool = "mbp"\n{body}')
    # 서비스 파일은 형태 A 그대로 — `rcm worker --config …`
    sf = plist(tmp_path / "svc", f"{srv.svcbin}:/usr/bin:/bin", extra=svc_env)
    return run_json(capsys, "--role", "worker", "--config", str(cfg), "--service-file", str(sf))


def requirement(doc: dict, name: str) -> dict | None:
    return next((r for r in doc["rcm_requirements"] if r["name"] == name), None)


def same_but_the_row(a: dict, b: dict) -> None:
    """두 doctor 문서가 구현 행 말고는 같은 사실을 말한다 — 서비스 · 역할 · 설정 · 서버."""
    for key in ("role", "measured_in", "service", "server", "presets", "summary", "pairing"):
        assert a[key] == b[key], key
    strip = [{k: v for k, v in r.items()} for r in a["rcm_requirements"] if r["name"] != ROW]
    other = [{k: v for k, v in r.items()} for r in b["rcm_requirements"] if r["name"] != ROW]
    assert strip == other


def test_rw24_doctor_reads_a_rust_service_as_before_and_adds_the_implementation_row(
    tmp_path, doctor_env, capsys, version_ok
):
    # 서비스 파일은 `rcm worker` 그대로이고 설정만 `implementation = "rust"` — doctor 가 서비스를
    # 찾고 인자를 풀며 역할 · 설정 · 서버 행이 Python 설정과 같다. 새 구현 행만 더해진다
    py_code, py = run_doctor(capsys, tmp_path, doctor_env, "")
    binary = fake_binary(tmp_path)
    rs_code, rs = run_doctor(
        capsys, tmp_path, doctor_env, f'implementation = "rust"\nrust_binary = "{binary}"\n'
    )
    assert (py_code, rs_code) == (0, 0), (py, rs)
    assert rs["service"]["file"] is not None and rs["service"]["manager"] == "launchd", rs
    same_but_the_row(py, rs)
    assert requirement(py, ROW) == {
        "name": ROW,
        "state": "ok",
        "detail": "python",
        "needed_for": "rcm worker",
        "install": "",
    }
    row = requirement(rs, ROW)
    assert row is not None and row["state"] == "ok", rs
    want = f"rust · {binary} · v{__version__} · {target()} · sha256 {sha(binary)}"
    assert row["detail"] == want
    assert "rcm-td-worker-token" not in json.dumps(rs)


def test_rw24_doctor_fails_on_a_binary_rcm_worker_would_refuse(
    tmp_path, doctor_env, capsys, version_ok
):
    binary = tmp_path / "nope" / "rcmw"
    code, doc = run_doctor(
        capsys, tmp_path, doctor_env, f'implementation = "rust"\nrust_binary = "{binary}"\n'
    )
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "fail", doc
    assert row["detail"] == f"rust_binary {binary} does not exist"  # 시작이 내는 그 줄
    assert row["install"].startswith(f"put rcmw at {binary}"), row
    assert any(p.startswith(f"{ROW}: ") for p in doc["problems"]), doc
    assert code == 1, doc


def test_rw24_doctor_names_a_config_the_rust_gate_refuses(tmp_path, doctor_env, capsys):
    # 관문이 거절할 설정(여기서는 `https://`)은 구현 행 FAIL 과 `rcm worker` 가 낼 그 줄이다
    cfg = write_toml(
        tmp_path, 'server = "https://127.0.0.1:9"\npool = "mbp"\nimplementation = "rust"\n'
    )
    sf = plist(tmp_path / "svc", f"{doctor_env.svcbin}:/usr/bin:/bin")
    code, doc = run_json(
        capsys, "--role", "worker", "--config", str(cfg), "--service-file", str(sf), "--offline"
    )
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "fail", doc
    assert row["detail"] == (
        'rcm worker refuses this config: server = "https://127.0.0.1:9" '
        + worker_launch.REFUSED_TAIL
    )
    assert code == 1, doc


def test_rw24_doctor_reads_the_implementation_from_the_service_environment(
    tmp_path, doctor_env, capsys, version_ok
):
    # 서비스 파일의 환경 변수가 설정 파일을 이긴다 — 서비스가 그 env 로 돈다
    binary = fake_binary(tmp_path)
    svc_env = {"RCM_WORKER_IMPLEMENTATION": "rust", "RCM_WORKER_RUST_BINARY": str(binary)}
    code, doc = run_doctor(capsys, tmp_path, doctor_env, "", svc_env=svc_env)
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "ok", doc
    assert row["detail"].startswith(f"rust (RCM_WORKER_IMPLEMENTATION) · {binary} · v"), row
    assert code == 0, doc


# ── P6 G1: 서버가 내주는 rcmw(`rust_binary` 빈 값) ──────────────────────────────
#
# `rust_binary` 가 없으면 시작은 서버의 `rcmw` 를 캐시에 받아 돈다(PR6). 점검의 구현 행은 그
# 캐시 파일의 경로 · sha256 을 말해야 하고(빈 경로를 현재 폴더로 읽지 않는다), doctor 는 서버에
# 묻지 않으니 그 바이너리를 「확인 안 함」 warn 으로 말한다 — fail 도 ok 도 아니다.


@pytest.fixture
def serving(monkeypatch, tmp_path):
    """`worker_binaries_dir` 를 가진 진짜 서버와 그 워커 토큰. target 은 배포 target 으로 고정한다
    (`test_worker_binaries_m5u.served` 와 같다)."""
    from remote_ci_monitor import worker_binaries as wb
    from test_cli_worker import TOKEN_ENV, WORKER, make_server

    for name in (*follow.BOOT_ENV, "RCM_SERVER", "RCM_CLIENT_VERSION", follow.ENV_MODE):
        monkeypatch.delenv(name, raising=False)
    for name in ("RCM_WORKER_IMPLEMENTATION", "RCM_WORKER_RUST_BINARY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    home = tmp_path / "home"
    (home / ".local" / "share").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    folder = tmp_path / "binaries"
    folder.mkdir()
    s = make_server(tmp_path / "srv", worker_binaries_dir=str(folder))
    s.folder = folder
    monkeypatch.setenv(TOKEN_ENV, s.tokens[WORKER])
    s.secret = s.tokens[WORKER]
    monkeypatch.setattr(wb, "host_target", lambda: wb.SERVED_TARGETS[0])
    yield s
    s.close()


def test_rw24_p6_g1_check_shows_the_served_rcmw_it_fetched(tmp_path, serving, capsys, version_ok):
    from test_worker_binaries_m5u import fake_bytes, stage

    digest = stage(serving.folder, fake_bytes())
    code, out, rows = check(capsys, rust_toml(tmp_path, serving, None))
    cached = follow.cache_root() / "workers" / digest[:16] / "rcmw"
    assert rows.get("rust binary") == ("ok", f"{cached} · v{__version__}"), out
    want = f"rust · {cached} · v{__version__} · {target()} · sha256 {digest}"
    assert rows.get(ROW) == ("ok", want), out
    assert code == 0, out
    assert serving.secret not in out


def test_rw24_p6_g1_doctor_says_the_served_rcmw_is_not_checked_rather_than_fail(
    tmp_path, doctor_env, capsys, monkeypatch
):
    # doctor 는 서버에서 바이너리를 받지 않는다 — 받으면 캐시를 쓰고 큰 파일을 내려받는다
    from remote_ci_monitor import worker_binaries as wb

    def no_fetch(*_a, **_kw):
        raise AssertionError("doctor fetched the served rcmw")

    monkeypatch.setattr(wb, "fetch", no_fetch)
    monkeypatch.setattr(wb, "host_target", lambda: wb.SERVED_TARGETS[0])
    code, doc = run_doctor(capsys, tmp_path, doctor_env, 'implementation = "rust"\n')
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "warn", doc
    assert row["detail"] == "rust · the rcmw the server hands out (not checked here)", row
    assert "rcm worker --check" in row["install"], row
    assert "set rust_binary" not in row["install"], row
    assert not any(p.startswith(f"{ROW}: ") for p in doc["problems"]), doc
    assert code == 0, doc


def test_rw24_p6_g1_doctor_fails_where_no_rcmw_is_published_with_the_start_s_line(
    tmp_path, doctor_env, capsys, monkeypatch
):
    # 배포 target 이 아닌 머신은 서버에 묻지 않고도 시작이 종료 2 로 멈춘다 — doctor 도 fail 이다
    from remote_ci_monitor import worker_binaries as wb

    monkeypatch.setattr(wb, "host_target", lambda: "x86_64-unknown-linux-gnu")
    code, doc = run_doctor(capsys, tmp_path, doctor_env, 'implementation = "rust"\n')
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "fail", doc
    assert "no rcmw is published for x86_64-unknown-linux-gnu" in row["detail"], row
    assert code == 1, doc


# ── P6 G2: 읽을 수 없는 바이너리 경로 ───────────────────────────────────────────
#
# 접근할 수 없는 폴더 아래의 `rust_binary` 는 `stat` 이 EACCES 다. 3.11 의 `Path.exists()` 는 그
# 오류를 올린다 — 점검 · doctor · 시작이 트레이스백이 아니라 「읽을 수 없음」의 한 줄이어야 한다.


@pytest.fixture
def locked(tmp_path):
    """권한 0 폴더 안의 rcmw. 끝나면 권한을 돌려놓는다(tmp_path 를 지울 수 있게)."""
    if os.geteuid() == 0:
        pytest.skip("root reads a folder of mode 0")
    (tmp_path / "locked").mkdir()
    binary = fake_binary(tmp_path / "locked")
    binary.parent.chmod(0)
    yield binary
    binary.parent.chmod(0o755)


def no_traceback(call):
    """`call()` 의 답 — 예외가 새면 단언 실패로(트레이스백이 사용자에게 가는 길이다)."""
    try:
        return call()
    except Exception as e:  # noqa: BLE001
        raise AssertionError(f"a traceback instead of a line: {e!r}") from None


def test_rw24_p6_g2_check_says_an_unreadable_binary_cannot_be_read(
    tmp_path, check_server, capsys, version_ok, locked
):
    cfg = rust_toml(tmp_path, check_server, locked)
    code, out, rows = no_traceback(lambda: check(capsys, cfg))
    assert rows.get("rust binary") == (
        "FAIL",
        f"rust_binary {locked} cannot be read: Permission denied",
    ), out
    mark, detail = rows.get(ROW, ("", ""))
    assert mark == "warn" and f"let this user read {locked}" in detail, out
    assert code == 1, out


def test_rw24_p6_g2_doctor_fails_on_an_unreadable_binary_with_a_line(
    tmp_path, doctor_env, capsys, version_ok, locked
):
    body = f'implementation = "rust"\nrust_binary = "{locked}"\n'
    code, doc = no_traceback(lambda: run_doctor(capsys, tmp_path, doctor_env, body))
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "fail", doc
    assert row["detail"] == f"rust_binary {locked} cannot be read: Permission denied", row
    assert row["install"].startswith(f"let this user read {locked}"), row
    assert code == 1, doc


def test_rw24_p6_g2_the_start_stops_with_exit_2_on_an_unreadable_binary(
    tmp_path, check_server, capsys, monkeypatch, version_ok, locked
):
    from test_worker_launch_m5u import FakeExec, run_main

    cfg = rust_toml(tmp_path, check_server, locked)
    fake = FakeExec()
    code = no_traceback(lambda: run_main(monkeypatch, ["worker", "--config", str(cfg)], fake))
    err = capsys.readouterr().err
    assert code == 2, err
    assert f"rcm: rust_binary {locked} cannot be read: Permission denied" in err, err
    assert fake.calls == []


# ── P6 G4: 상대 경로 `rust_binary` ──────────────────────────────────────────────
#
# 상대 경로는 부른 폴더에 따라 다른 파일이다 — `--check` 를 돈 셸과 서비스의 작업 폴더가 다르면
# 점검이 본 파일과 시작이 띄울 파일이 갈린다. 설정 단계에서 거절한다(문서는 이미 절대 경로를
# 요구한다). `~` 로 시작하는 경로는 홈을 풀면 절대 경로다.

RELATIVE_LINE = 'worker rust_binary must be an absolute path, not "bin/rcmw"'


@pytest.mark.parametrize("where", ["file", "env"])
def test_rw24_p6_g4_a_relative_rust_binary_is_a_config_error(tmp_path, where):
    from remote_ci_monitor.config import ConfigError, load_worker_config

    body = 'server = "http://x"\n' + ('rust_binary = "bin/rcmw"\n' if where == "file" else "")
    env = {"RCM_WORKER_RUST_BINARY": "bin/rcmw"} if where == "env" else {}
    with pytest.raises(ConfigError) as caught:
        load_worker_config(write_toml(tmp_path, body), environ=env)
    assert str(caught.value) == RELATIVE_LINE


@pytest.mark.parametrize("value", ["", "/opt/rcm/rcmw", "~/bin/rcmw"])
def test_rw24_p6_g4_an_absolute_or_home_rust_binary_is_kept(tmp_path, value):
    from remote_ci_monitor.config import load_worker_config

    body = f'server = "http://x"\nrust_binary = "{value}"\n'
    assert load_worker_config(write_toml(tmp_path, body), environ={}).rust_binary == value


def test_rw24_p6_g4_check_stops_with_exit_2_on_a_relative_rust_binary(
    tmp_path, check_server, capsys
):
    url = f"http://127.0.0.1:{check_server.port}"
    body = f'implementation = "rust"\nrust_binary = "bin/rcmw"\nserver = "{url}"\npool = "linux"\n'
    code = cli.main(["worker", "--config", str(write_toml(tmp_path, body)), "--check"])
    err = capsys.readouterr().err
    assert code == 2, err
    assert f"rcm: {RELATIVE_LINE}" in err, err


def test_rw24_p6_g4_doctor_fails_on_a_relative_rust_binary_in_the_service_env(
    tmp_path, doctor_env, capsys, version_ok
):
    svc_env = {"RCM_WORKER_IMPLEMENTATION": "rust", "RCM_WORKER_RUST_BINARY": "bin/rcmw"}
    code, doc = run_doctor(capsys, tmp_path, doctor_env, "", svc_env=svc_env)
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "fail", doc
    assert row["detail"] == RELATIVE_LINE, row
    assert code == 1, doc


# ── triage-1 3: `~` 를 펼칠 수 없는 rust_binary ──────────────────────────────────
#
# `Path.expanduser()` 는 집 폴더를 정할 수 없으면(없는 사용자의 `~이름`, HOME 이 없고 pwd 조회도
# 실패) `RuntimeError` 를 올린다. 상대 경로처럼 설정 오류의 한 줄(종료 2)이어야 한다.

NO_USER = "~rcm-no-such-user-triage1/rcmw"


def home_line(value: str) -> str:
    return (
        f'worker rust_binary "{value}" starts with ~ but that home directory cannot be found'
        " — write the absolute path"
    )


def _refusal(call) -> str:
    """`call` 이 낸 `ConfigError` 의 줄. 다른 예외는 그 이름으로 — 빨강이 단언에서 나도록."""
    from remote_ci_monitor.config import ConfigError

    try:
        call()
    except ConfigError as e:
        return str(e)
    except RuntimeError as e:
        return f"RuntimeError: {e}"
    return "accepted"


@pytest.mark.parametrize("where", ["file", "env", "no_home"])
def test_triage1_3_a_home_that_cannot_be_found_is_a_config_error(tmp_path, monkeypatch, where):
    # triage-1 3
    import pwd

    from remote_ci_monitor.config import load_worker_config

    value = NO_USER
    if where == "no_home":
        # HOME 이 없고 pwd 도 이 사용자를 모른다 — `~/…` 도 펼칠 수 없다
        value = "~/bin/rcmw"
        monkeypatch.delenv("HOME", raising=False)

        def unknown(_uid):
            raise KeyError(_uid)

        monkeypatch.setattr(pwd, "getpwuid", unknown)
    body = 'server = "http://x"\n' + (f'rust_binary = "{value}"\n' if where != "env" else "")
    env = {"RCM_WORKER_RUST_BINARY": value} if where == "env" else {}
    toml = write_toml(tmp_path, body)
    assert _refusal(lambda: load_worker_config(toml, environ=env)) == home_line(value)


def test_triage1_3_check_stops_with_exit_2_on_a_home_that_cannot_be_found(
    tmp_path, check_server, capsys
):
    # triage-1 3
    url = f"http://127.0.0.1:{check_server.port}"
    body = f'implementation = "rust"\nrust_binary = "{NO_USER}"\nserver = "{url}"\npool = "linux"\n'
    argv = ["worker", "--config", str(write_toml(tmp_path, body)), "--check"]
    try:
        code: Any = cli.main(argv)
    except RuntimeError as e:
        code = f"RuntimeError: {e}"
    err = capsys.readouterr().err
    assert code == 2, err
    assert f"rcm: {home_line(NO_USER)}" in err, err


def test_triage1_3_doctor_fails_on_a_home_that_cannot_be_found_in_the_service_env(
    tmp_path, doctor_env, capsys, version_ok
):
    # triage-1 3
    svc_env = {"RCM_WORKER_IMPLEMENTATION": "rust", "RCM_WORKER_RUST_BINARY": NO_USER}
    try:
        code, doc = run_doctor(capsys, tmp_path, doctor_env, "", svc_env=svc_env)
    except RuntimeError as e:
        raise AssertionError(f"doctor raised RuntimeError: {e}") from None
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "fail", doc
    assert row["detail"] == home_line(NO_USER), row
    assert code == 1, doc


# ── P6 G5: 모르는 것을 깨끗함으로 읽지 않는다 ───────────────────────────────────
#
# sha256 을 읽지 못했거나 격리 속성을 읽지 못했으면(ENOATTR 아닌 실패 · libc 를 못 부름) 그
# 사실은 모르는 것이다 — 행은 ok 가 아니라 warn 이고 무엇을 모르는지 말한다. macOS 밖에서 격리
# 속성은 해당이 없다(False).


def _fake_libc(monkeypatch, err: int) -> None:
    """`getxattr` 가 -1 과 `err` 를 내는 libc."""
    import types

    def getxattr(*_a):
        ctypes.set_errno(err)
        return -1

    libc = types.SimpleNamespace(getxattr=getxattr)
    monkeypatch.setattr(ctypes, "CDLL", lambda *_a, **_kw: libc)


@pytest.fixture
def macos_branch(monkeypatch):
    """`doctor.quarantined` 의 macOS 갈래. libc 는 시험이 가짜로 주므로 macOS 밖에서도 돈다.
    거기서는 OS 이름과 `errno.ENOATTR`(macOS 값 93, Linux 에는 없다)만 채운다. macOS 에서는
    아무것도 바꾸지 않는다."""
    import errno

    if sys.platform != "darwin":
        monkeypatch.setattr(sys, "platform", "darwin")
        monkeypatch.setattr(errno, "ENOATTR", 93, raising=False)


@pytest.mark.parametrize("err", ["no_libc", "EPERM", "ENOTSUP", "EACCES"])
def test_rw24_p6_g5_an_attribute_that_cannot_be_read_is_unknown(
    tmp_path, monkeypatch, macos_branch, err
):
    import errno

    binary = fake_binary(tmp_path)
    if err == "no_libc":

        def no_libc(*_a, **_kw):
            raise OSError("no libc")

        monkeypatch.setattr(ctypes, "CDLL", no_libc)
    else:
        _fake_libc(monkeypatch, getattr(errno, err))
    assert doctor.quarantined(binary) is None


def test_rw24_p6_g5_no_attribute_is_still_not_quarantined(tmp_path, monkeypatch, macos_branch):
    import errno

    _fake_libc(monkeypatch, errno.ENOATTR)
    assert doctor.quarantined(fake_binary(tmp_path)) is False


def test_rw24_p6_g5_check_warns_when_the_sha256_cannot_be_read(
    tmp_path, check_server, capsys, monkeypatch, version_ok
):
    binary = fake_binary(tmp_path)
    monkeypatch.setattr(doctor, "file_sha256", lambda path: None)
    code, out, rows = check(capsys, rust_toml(tmp_path, check_server, binary))
    mark, detail = rows.get(ROW, ("", ""))
    assert mark == "warn", out
    assert "sha256 unreadable" in detail and f"cannot read {binary} to hash it" in detail, out
    assert code == 0, out  # warn 은 종료 코드를 바꾸지 않는다


def test_rw24_p6_g5_check_warns_when_the_quarantine_attribute_cannot_be_read(
    tmp_path, check_server, capsys, monkeypatch, version_ok
):
    binary = fake_binary(tmp_path)
    monkeypatch.setattr(doctor, "quarantined", lambda path: None)
    code, out, rows = check(capsys, rust_toml(tmp_path, check_server, binary))
    mark, detail = rows.get(ROW, ("", ""))
    assert mark == "warn", out
    assert f"cannot read the {QUARANTINE} attribute of {binary}" in detail, out
    assert code == 0, out


def test_rw24_p6_g5_doctor_warns_when_the_sha256_cannot_be_read(
    tmp_path, doctor_env, capsys, monkeypatch, version_ok
):
    binary = fake_binary(tmp_path)
    monkeypatch.setattr(doctor, "file_sha256", lambda path: None)
    body = f'implementation = "rust"\nrust_binary = "{binary}"\n'
    code, doc = run_doctor(capsys, tmp_path, doctor_env, body)
    row = requirement(doc, ROW)
    assert row is not None and row["state"] == "warn", doc
    assert row["install"].startswith(f"cannot read {binary} to hash it"), row
    assert code == 0, doc
