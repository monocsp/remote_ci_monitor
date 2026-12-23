"""도구의 출력이 이 파이썬의 문자 인코딩이 아니어도 그 출력을 읽는 곳이 죽지 않는다.

`test_m17_install_tool_output_encoding.py`(2026-12-23 실기의 `schtasks`)와 같은 꼴이 패키지에 더
있었다: `text=True` 뿐인 `subprocess` 호출이다. 못 읽는 바이트를 만나면 POSIX 에서는 호출이
`UnicodeDecodeError` 를 던지고, Windows 에서는 읽는 스레드가 죽어 출력이 None 이 된다.

여기서는 읽는 쪽을 UTF-8 로 두고 자식이 cp949 바이트를 찍는다. 자식은 늘 이 파이썬이다. 명령이
코드에 박힌 곳은 `subprocess.run` 의 argv 만 바꾸고 나머지 인자(디코딩 방식)는 그대로 넘긴다.
"""

import importlib.util
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from ci_fakes import load_templates
from remote_ci_monitor import (
    cli,
    client,
    doctor,
    gitops,
    hostsample,
    install,
    release_verify,
    remote_worker,
    ssh_offer,
    win_real,
    win_tools,
    winapi,
    worker_binaries,
)
from remote_ci_monitor.config import ReleaseSecret

#: cp949 의 「성공」 — UTF-8 로는 읽히지 않는 바이트다
CP949 = b"\xbc\xba\xb0\xf8"
#: 못 읽는 바이트를 바꿔 적으면 이 글자가 남는다
REPLACED = "\ufffd"


@pytest.fixture(autouse=True)
def utf8_reader(monkeypatch):
    """읽는 쪽이 UTF-8 일 때(맥 · 리눅스 · PYTHONUTF8=1 인 Windows)의 일이다."""
    monkeypatch.setattr("locale.getpreferredencoding", lambda *a, **k: "utf-8", raising=False)
    monkeypatch.setattr("locale.getencoding", lambda: "utf-8", raising=False)


def _child(out: bytes = b"", err: bytes = b"") -> list[str]:
    """stdout 과 stderr 에 정해 둔 바이트를 그대로 찍는 자식의 argv."""
    code = f"import sys; sys.stdout.buffer.write({out!r}); sys.stderr.buffer.write({err!r})"
    return [sys.executable, "-c", code]


def _swap_argv(monkeypatch, pick) -> None:
    """진짜 `subprocess.run` 을 쓰되 argv 만 `pick(argv)` 로 바꾼다 — 디코딩 인자는 그대로다."""
    real = subprocess.run

    def run(argv, **kwargs):
        return real(pick(argv), **kwargs)

    monkeypatch.setattr(subprocess, "run", run)


def _posix_branch(monkeypatch) -> None:
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)


# ── client · doctor · gitops ────────────────────────────────────────────────


def test_enc_client_git_output(monkeypatch, tmp_path):
    _posix_branch(monkeypatch)
    _swap_argv(monkeypatch, lambda _argv: _child(CP949 + b": ok"))
    out = client._git(tmp_path, "status", "--porcelain")
    assert out is not None and out.startswith(REPLACED) and out.endswith(": ok"), out


def test_enc_doctor_probe_output(monkeypatch):
    _posix_branch(monkeypatch)
    done = doctor._run_probe(_child(CP949 + b": ok", CP949), env=dict(os.environ), timeout=15)
    assert done.stdout.endswith(": ok") and REPLACED in done.stderr, done


def test_enc_gitops_run_git_output(monkeypatch):
    _posix_branch(monkeypatch)
    monkeypatch.setattr(gitops, "git_blocked", lambda env: False)

    def run(_argv, **kwargs):
        return gitops._run_process(_child(CP949 + b": ok", b"remote: " + CP949), **kwargs)

    lines: list[str] = []
    done = gitops._run_git(["fetch"], what="git fetch", timeout=15, run=run, log=lines.append)
    assert done.stdout.endswith(": ok"), done.stdout
    assert lines and lines[0].startswith("[git] remote: " + REPLACED), lines


def test_enc_gitops_query_output(monkeypatch, tmp_path):
    (tmp_path / "HEAD").write_text("ref: refs/heads/main\n", encoding="ascii")
    monkeypatch.setattr(gitops, "git_blocked", lambda env: False)
    real = subprocess.run

    def run(_argv, **kwargs):
        kwargs.pop("env")  # git 의 환경은 이 시험의 일이 아니다
        return real(_child(CP949 + b": ok"), **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    out = gitops._git_query(tmp_path, ["log"])
    assert out is not None and out.endswith(": ok"), out


# ── hostsample ──────────────────────────────────────────────────────────────


def test_enc_hostsample_command_output(monkeypatch):
    _posix_branch(monkeypatch)
    out = hostsample._run_command(_child(CP949 + b": ok"))
    assert out is not None and out.endswith(": ok"), out


def test_enc_hostsample_fact_output():
    out = hostsample._fact_command(_child(CP949 + b": ok"), dict(os.environ))
    assert out is not None and out.endswith(": ok"), out


# ── install ─────────────────────────────────────────────────────────────────


def _spawn(argv: list[str], stdin: str = "devnull") -> install.Spawn:
    return install.Spawn(tuple(argv), dict(os.environ), stdin, False, 15.0)


def test_enc_install_terminal_step_output():
    code, out = install._exec_real(_spawn(_child(CP949 + b": ok"), stdin="tty"))
    assert code == 0
    assert out.endswith(": ok"), out


def test_enc_install_captured_step_output():
    code, out = install._exec_real(_spawn(_child(CP949 + b": ok", CP949 + b": err")))
    assert code == 0
    assert ": ok" in out and out.endswith(": err"), out


def test_enc_install_streamed_step_output():
    seen: list[str] = []
    code, out = install._exec_real(_spawn(_child(CP949 + b": ok\n")), seen.append)
    assert code == 0
    assert seen == [out.rstrip("\n")] and seen[0].endswith(": ok"), (seen, out)


# ── release_verify · remote_worker · ssh_offer ──────────────────────────────


def test_enc_release_verify_keytool_output(tmp_path):
    real = subprocess.run

    def run(_argv, **kwargs):
        # 한국어 Windows 의 keytool 은 머리말을 cp949 로 찍는다
        return real(_child(CP949 + b"\nkey, PrivateKeyEntry,\n"), **kwargs)

    result = release_verify.run_verify(
        ReleaseSecret(name="keystore", kind="file", verify="keystore"),
        tmp_path / "release.jks",
        sibling_value=lambda _name: "pw",
        which=lambda _name: "keytool",
        run=run,
    )
    assert result == release_verify.VerifyResult(None, "1 key entry")


def test_enc_remote_worker_ps_start_output(monkeypatch):
    _swap_argv(monkeypatch, lambda _argv: _child(CP949))
    # 읽을 수 없는 답은 「모름」이다
    assert remote_worker.ps_start(os.getpid()) is None


def test_enc_ssh_offer_run_output():
    assert ssh_offer.default_run(_child(CP949 + b": ok"), 15) == (0, REPLACED * 4 + ": ok")
    code, err = ssh_offer.default_run(_child(err=CP949 + b": err"), 15, stderr=True)
    assert code == 0 and err.endswith(": err"), err


# ── win_real · win_tools · worker_binaries ──────────────────────────────────


def test_enc_win_real_offer_run_output(monkeypatch, tmp_path):
    (tmp_path / "OpenSSH").mkdir()
    (tmp_path / "OpenSSH" / "ssh.exe").write_bytes(b"")
    monkeypatch.setattr(winapi, "system_folder", lambda: str(tmp_path))
    monkeypatch.setattr(winapi, "clean_environment", lambda: dict(os.environ))
    monkeypatch.setattr(winapi, "CREATE_NO_WINDOW", 0)
    _swap_argv(monkeypatch, lambda _argv: _child(err=CP949 + b": err"))
    code, err = win_real.offer_env().run(["ssh"], 15, stderr=True)
    assert code == 0 and err.endswith(": err"), (code, err)


def test_enc_win_tools_vswhere_output(monkeypatch, tmp_path):
    monkeypatch.setattr(win_tools.wintools, "_absolute", lambda _path: True)
    monkeypatch.setattr(os.path, "isfile", lambda _path: True)
    _swap_argv(monkeypatch, lambda _argv: _child(b"C:\\" + CP949 + b"\n"))
    environ = {"ProgramFiles(x86)": str(tmp_path), "SystemRoot": str(tmp_path)}
    assert win_tools._has_vs_build_tools(environ) is True


def test_enc_worker_binaries_translated_output(monkeypatch):
    _swap_argv(monkeypatch, lambda _argv: _child(CP949))
    assert worker_binaries._translated() is None


# ── 스킬이 레포에 복사해 주는 스크립트 ──────────────────────────────────────


def test_enc_ci_watch_hello_output(monkeypatch):
    watch = load_templates()[2]
    _swap_argv(monkeypatch, lambda _argv: _child(CP949 + b'\n{"verdict": "ok"}\n'))
    doc = watch.hello_via_client(sys.executable, "http://127.0.0.1:9", "s", "t", timeout=15)
    assert doc == {"verdict": "ok"}


def test_enc_ci_watch_rcm_output(monkeypatch):
    watch = load_templates()[2]
    _swap_argv(monkeypatch, lambda _argv: _child(b"job 7\n", CP949))
    round_ = SimpleNamespace(
        gate=None,
        cfg=SimpleNamespace(server="http://127.0.0.1:9", rcm="rcm"),
        rcm_token="t",
        left=lambda: 15.0,
    )
    done = watch.Round.rcm(round_, "wait")
    assert done is not None and done.stdout == "job 7\n" and done.stderr == REPLACED * 4, done


def _candidate():
    path = cli.skills_root() / "rcm-store-connect" / "templates" / "rcm_candidate.py"
    spec = importlib.util.spec_from_file_location("rcm_candidate_encoding", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_enc_rcm_candidate_version_output(monkeypatch, capsys):
    def pick(argv):
        return _child(CP949 + b" rcm 9.9.9\n") if argv[1] == "--version" else _child(b"")

    candidate = _candidate()
    _swap_argv(monkeypatch, pick)
    candidate.run_check("candidate.toml", "repo")
    out = capsys.readouterr().out
    assert "rcm 9.9.9" in out and "rcm check exit 0" in out, out


def test_enc_rcm_candidate_check_output(monkeypatch, capsys):
    def pick(argv):
        return _child(b"rcm 9.9.9\n") if argv[1] == "--version" else _child(CP949 + b"\n", CP949)

    candidate = _candidate()
    _swap_argv(monkeypatch, pick)
    candidate.run_check("candidate.toml", "repo")
    out = capsys.readouterr().out
    assert "rcm check exit 0" in out, out
