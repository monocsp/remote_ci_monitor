"""M17 PR9b 1라운드 — 승격된 쪽의 키 받기와 쉼 확인이 사용자가 쓸 수 있는 것을 믿지 않는다
(A1 A2 A8 A13, Codex H1 H2 H7 · Sonnet F9). 진짜 `win_real` · 진짜 `SshOffer` 가 돌고 바깥
(HTTP · 프로그램 실행 · Windows 질의)만 가짜다."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import ssh_offer, win_real, winapi
from remote_ci_monitor.core import sshfiles as sf

PAIR = "ab12cd34ef56ab12cd34ef56ab12cd34"
SECRET = PAIR + ":" + "c" * 64


@pytest.fixture
def system(tmp_path, monkeypatch):
    """가짜 System32 · ProgramData. PATH 에는 사용자가 심은 폴더가 앞선다."""
    root = tmp_path / "System32"
    (root / "OpenSSH").mkdir(parents=True)
    for name in ("ssh", "ssh-keygen", "ssh-keyscan", "sshd"):
        (root / "OpenSSH" / f"{name}.exe").write_bytes(b"MZ")
    evil = tmp_path / "evil"
    evil.mkdir()
    for name in ("ssh", "ssh-keygen", "ssh-keyscan"):
        (evil / f"{name}.exe").write_bytes(b"MZ")
        (evil / name).write_bytes(b"#!")
    data = tmp_path / "ProgramData"
    (data / "ssh").mkdir(parents=True)
    (data / "ssh" / "ssh_host_ed25519_key.pub").write_text(
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHostKeyFromTheRealFolder0000000000000000 root\n"
    )
    monkeypatch.setenv("PATH", str(evil))
    monkeypatch.setenv("ProgramData", str(tmp_path / "fake-from-env"))
    monkeypatch.setenv("USERNAME", "fromenv")
    monkeypatch.setattr(winapi, "system_folder", lambda: str(root))
    monkeypatch.setattr(winapi, "program_data_folder", lambda: str(data))
    monkeypatch.setattr(winapi, "user_name", lambda: "FromTheToken", raising=False)
    return SimpleNamespace(root=root, evil=evil, data=data)


def test_r2_h1_ssh_programs_resolve_only_under_the_system_openssh_folder_wm159(system):
    env = win_real.offer_env()
    found = env.which("ssh-keygen")
    assert found is not None and Path(found).parent == system.root / "OpenSSH"
    assert env.which("ssh") is not None and env.which("python") is None


def test_r2_h1_the_scan_runs_the_system_program_with_a_clean_environment_wm159(system, monkeypatch):
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"], seen["env"] = list(argv), kw.get("env")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    env = win_real.offer_env()
    env.run(["ssh-keyscan", "-T", "5", "-p", "22", "127.0.0.1"])
    assert Path(seen["argv"][0]).parent == system.root / "OpenSSH"
    assert seen["env"] == winapi.clean_environment()


def test_r2_h1_a_program_that_is_not_an_openssh_tool_is_not_run_wm159(system, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("ran something"))
    assert win_real.offer_env().run(["whoami"]) == (127, "")


def test_r2_h1_host_keys_and_the_account_come_from_windows_not_the_environment_wm159(system):
    env = win_real.offer_env()
    assert env.host_keys() and "HostKeyFromTheRealFolder" in env.host_keys()[0]
    assert env.user() == "FromTheToken"


# ── A2 · A8 · A13: 받기 ───────────────────────────────────────────────────────


class Boom(Exception):
    def __init__(self, status, code=None):
        self.status, self.body = status, ({"code": code} if code else {})


class FakeClient:
    def __init__(self, post):
        self.post = post
        self._inner = SimpleNamespace(whoami=lambda: {"name": "verified-name", "admin": False})

    def _post(self, path, body):
        return self.post(body)


def worker_toml(tmp_path, monkeypatch, *, data=None):
    """계정 프로필 하나와 그 안의 worker.toml. 데이터 폴더를 주지 않으면 기본 자리다."""
    from remote_ci_monitor import setup as account_setup

    profile = tmp_path / "profile"
    profile.mkdir(exist_ok=True)
    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(profile))
    for key in ("LOCALAPPDATA", "APPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(account_setup, "account_home", lambda: profile)
    cfg = profile / ".config" / "rcm" / "worker.toml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        'server = "http://main:8787"',
        'token = "tok"',
        f'pair_secret = "{SECRET}"',
        'pool = "windows"',
    ]
    if data is not None:
        lines.append(f'data_dir = "{data}"')
    cfg.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cfg.chmod(0o600)  # 토큰이 든 설정은 다른 사람이 읽을 수 없어야 읽힌다(POSIX)
    return profile, cfg


def make_env(system):
    env = win_real.offer_env()
    env.platform = "win32"
    env.is_admin = lambda: True
    env.banner = lambda port: True
    env.run = lambda argv, timeout=20.0, stderr=False: (1, "")
    return env


def test_r2_h2_a_refusing_coordinator_never_makes_the_elevated_side_edit_user_files_wm167(
    system, tmp_path, monkeypatch
):
    profile, cfg = worker_toml(tmp_path, monkeypatch)
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me\nrcm line\n")
    state = profile / ".local" / "share" / "rcm-worker" / "ssh" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(
        json.dumps({"v": 1, "path": str(victim), "line": "rcm line", "state": "prepared"})
    )
    asked = []

    def refuse(body):
        asked.append(body)
        raise Boom(409, "device_ssh_off")

    client = FakeClient(refuse)
    got = win_real.fetch_main_key(
        str(cfg), make_client=lambda cfg_: client, env=make_env(system), profile=str(profile)
    )
    assert got is None and len(asked) == 1, "the offer must reach the coordinator"
    assert victim.read_text() == "keep me\nrcm line\n"
    assert json.loads(state.read_text())["state"] == "prepared"


def test_r2_h7_the_offer_carries_the_name_the_verified_whoami_gave_wm167(
    system, tmp_path, monkeypatch
):
    profile, cfg = worker_toml(tmp_path, monkeypatch)
    sent = []
    client = FakeClient(lambda body: sent.append(body) or {})
    win_real.fetch_main_key(
        str(cfg), make_client=lambda cfg_: client, env=make_env(system), profile=str(profile)
    )
    assert len(sent) == 1
    from remote_ci_monitor.core import pairing as pair_core

    parsed = pair_core.parse_pair_secret(SECRET)
    body = sent[0]
    for who, want in (("verified-name", True), ("fromenv", False), ("fm_", False)):
        fields = sf.offer_mac_fields(who, {k: v for k, v in body.items() if k != "mac"})
        mac = pair_core.pair_mac(parsed[1], ssh_offer.LABEL_OFFER, *fields)
        assert pair_core.same_mac(body["mac"], mac) is want, who


def test_r2_f9_a_config_outside_the_account_profile_is_refused_wm167(system, tmp_path, monkeypatch):
    profile, cfg = worker_toml(tmp_path, monkeypatch)
    client = FakeClient(lambda body: pytest.fail("the coordinator was asked"))
    other = tmp_path / "other-profile"
    got = win_real.fetch_main_key(
        str(cfg), make_client=lambda cfg_: client, env=make_env(system), profile=str(other)
    )
    assert got is None


def test_r2_f9_a_data_folder_outside_the_account_profile_is_refused_wm167(
    system, tmp_path, monkeypatch
):
    profile, cfg = worker_toml(tmp_path, monkeypatch, data=(tmp_path / "elsewhere").as_posix())
    client = FakeClient(lambda body: pytest.fail("the coordinator was asked"))
    got = win_real.fetch_main_key(
        str(cfg), make_client=lambda cfg_: client, env=make_env(system), profile=str(profile)
    )
    assert got is None


# ── A8 · C2: 쉼 확인은 모르면 쉬지 않는다 ─────────────────────────────────────


class Idle:
    """`main_idle` 이 부르는 짝지은 클라이언트의 대역 — 이름과 상태 문서를 준다."""

    def __init__(self, who, status):
        self.who, self.doc = who, status
        self.asked = []

    def whoami(self):
        self.asked.append("whoami")
        if isinstance(self.who, BaseException):
            raise self.who
        return self.who

    def status(self):
        self.asked.append("status")
        return self.doc


def lanes(*rows):
    return {"server": {"workers": [dict(r) for r in rows]}}


def idle_of(tmp_path, monkeypatch, client):
    profile, _ = worker_toml(tmp_path, monkeypatch)
    return win_real.main_idle(profile, make_client=lambda cfg: client)


def test_r2_h13_a_missing_name_does_not_match_the_coordinators_own_null_lanes_wm172(
    tmp_path, monkeypatch
):
    doc = lanes({"worker": None, "state": "idle"})
    for who in ({}, {"name": ""}, {"name": None}, {"name": 3}):
        assert idle_of(tmp_path, monkeypatch, Idle(who, doc)) == "unknown", who


def test_r2_h13_only_this_workers_own_lanes_count_and_all_must_be_idle_wm172(tmp_path, monkeypatch):
    doc = lanes(
        {"worker": "me", "state": "idle"},
        {"worker": "me", "state": "running"},
        {"worker": "other", "state": "idle"},
    )
    assert idle_of(tmp_path, monkeypatch, Idle({"name": "me"}, doc)) == "busy"
    ok = lanes({"worker": "me", "state": "idle"}, {"worker": "other", "state": "running"})
    assert idle_of(tmp_path, monkeypatch, Idle({"name": "me"}, ok)) == "idle"


@pytest.mark.parametrize(
    "doc",
    [{}, {"server": None}, {"server": {}}, {"server": {"workers": None}}, lanes()],
    ids=["empty", "server null", "no workers", "workers null", "no lanes of mine"],
)
def test_r2_h13_a_status_without_my_lanes_is_unknown_wm172(tmp_path, monkeypatch, doc):
    assert idle_of(tmp_path, monkeypatch, Idle({"name": "me"}, doc)) == "unknown"


def test_r2_h7_an_error_from_the_paired_client_is_unknown_wm172(tmp_path, monkeypatch):
    client = Idle(OSError("identity changed"), lanes({"worker": "me", "state": "idle"}))
    assert idle_of(tmp_path, monkeypatch, client) == "unknown" and client.asked == ["whoami"]


def test_r2_h7_the_default_client_is_the_paired_one_and_follows_no_redirects_wm172(
    tmp_path, monkeypatch
):
    profile, _ = worker_toml(tmp_path, monkeypatch)
    from remote_ci_monitor import client as client_mod
    from remote_ci_monitor.config import load_worker_config

    cfg = load_worker_config(profile / ".config" / "rcm" / "worker.toml", environ={})
    made = win_real._idle_client(cfg)
    assert isinstance(made.pair, client_mod.PairGate) and made.follow_redirects is False
    assert made.token == "tok" and made.pair.pair_id == PAIR


def test_r2_h13_an_engine_without_a_worker_process_is_not_idle_wm172(monkeypatch):
    world = SimpleNamespace(_ps=lambda script: "4242\n")
    monkeypatch.setattr(winapi, "process_parents", lambda: {4242: 4, 77: 1})
    assert win_real.tree_idle(world, "label") == "unknown"
    monkeypatch.setattr(winapi, "process_parents", lambda: {77: 1})  # 엔진 자신도 표에 없다
    assert win_real.tree_idle(world, "label") == "unknown"


def test_r2_h13_a_worker_with_a_child_is_busy_and_without_one_is_idle_wm172(monkeypatch):
    world = SimpleNamespace(_ps=lambda script: "4242\n")
    monkeypatch.setattr(winapi, "process_parents", lambda: {4242: 4, 500: 4242, 900: 500})
    assert win_real.tree_idle(world, "label") == "busy"
    monkeypatch.setattr(winapi, "process_parents", lambda: {4242: 4, 500: 4242})
    assert win_real.tree_idle(world, "label") == "idle"
