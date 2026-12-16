"""M10 PR2 — 서브 쪽 SSH 준비(`ssh_offer.py`)와 그 훅.

서버 · sshd · `ssh` 는 모두 대역이다(주입한 `Env`). 홈은 `refuse_real_system` 의 tmp 홈이다.
시간은 손으로 미는 가짜 시계다 — 실제 잠 · 마감 시각은 없다.
"""

from __future__ import annotations

import builtins
import hashlib
import secrets
import subprocess
import sys
import tempfile
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import leave_cleanup, ssh_offer
from remote_ci_monitor.client import ClientError
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core import sshfiles as sf
from remote_ci_monitor.remote_worker import RemoteWorker

HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "B" * 48
PUB = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "A" * 48
T0 = datetime(2026, 12, 8, 3, 0, 0, tzinfo=UTC)
OTHER = 'from="10.0.0.1" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5' + "C" * 48 + " me@laptop\n"


@pytest.fixture
def home(refuse_real_system, monkeypatch, tmp_path):  # noqa: F811
    # 임시 폴더도 이 시험 것만 — 병렬로 도는 다른 시험의 자체 시험 폴더를 세지 않는다
    own = tmp_path / "_tmp"
    own.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(own))
    return refuse_real_system


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


class Sub:
    """워커 하나의 SSH 준비 + 그 대역들."""

    def __init__(self, home: Path, **over: Any):
        self.home = home
        self.data = over.pop("data", home / ".local/share/rcm-worker")
        self.data.mkdir(parents=True, exist_ok=True)
        self.ak = home / ".ssh" / "authorized_keys"
        self.pair_id = secrets.token_hex(16)
        self.k = secrets.token_bytes(32)
        self.clock = Clock()
        self.posts: list[dict[str, Any]] = []
        self.runs: list[list[str]] = []
        self.banners: list[int] = []
        self.sshd = (0, "port 22\nauthorizedkeysfile .ssh/authorized_keys .ssh/authorized_keys2\n")
        self.ssh_rc = 0
        self.ssh_err = ""
        self.ssh_raises: BaseException | None = None
        self.ssh_asked_stderr = False
        self.timeouts: dict[str, float] = {}
        self.seen_at_ssh: list[str] = []
        self.keys = [HOST_KEY]
        self.banner_ok = True
        self.respond = self.good
        self.contact: datetime | None = self.clock.t
        self.logs: list[str] = []
        self.env = ssh_offer.Env(
            platform="linux",
            is_wsl=lambda: False,
            run=self._run,
            banner=self._banner,
            which=lambda n: f"/usr/bin/{n}",
            host_keys=lambda: list(self.keys),
            user=lambda: "builder",
            now=self.clock,
        )
        for key, value in over.pop("env", {}).items():
            setattr(self.env, key, value)
        self.cfg = {"ssh_port": 22, "ssh_authorized_keys": "", **over}
        self.make()

    def make(self):
        self.offer = ssh_offer.SshOffer(
            data_path=self.data,
            name="build-01",
            pair_secret=cp.format_pair_secret(self.pair_id, self.k),
            ssh_port=self.cfg["ssh_port"],
            ssh_authorized_keys=self.cfg["ssh_authorized_keys"],
            post=self._post,
            contact=lambda: self.contact,
            heartbeat_seconds=30.0,
            log=self.logs.append,
            env=self.env,
        )

    # 대역
    def _run(self, argv, timeout=20.0, stderr=False):
        self.runs.append(list(argv))
        self.timeouts[argv[0]] = timeout
        exe = argv[0]
        assert exe in ("sshd", "ssh-keygen", "ssh"), argv
        if exe == "sshd":
            return self.sshd
        if exe == "ssh-keygen":
            done = subprocess.run(argv, capture_output=True, text=True, check=False)
            return done.returncode, done.stdout
        self.seen_at_ssh.append(self.ak.read_text() if self.ak.exists() else "")
        self.ssh_asked_stderr = stderr
        if self.ssh_raises:
            raise self.ssh_raises
        return self.ssh_rc, (self.ssh_err if stderr else "")

    def _banner(self, port):
        self.banners.append(port)
        return self.banner_ok

    def _post(self, body):
        self.posts.append(body)
        return self.respond(body)

    def good(self, body, **over):
        doc = {"v": 1, "public_key": PUB, "options": "restrict,pty", "aliases": ["rcm-build-01"]}
        if body["state"] == "not_prepared":
            return {"v": 1}
        doc.update(over)
        doc["ssh_mac"] = cp.pair_mac(
            self.k, "rcm-ssh-accept-v1", body["nonce"], doc["public_key"], doc["options"]
        )
        return doc

    def state(self):
        return ssh_offer.read_state(self.data)

    def ak_bytes(self) -> bytes | None:
        return self.ak.read_bytes() if self.ak.exists() else None

    def ak_hash(self) -> str | None:
        data = self.ak_bytes()
        return None if data is None else hashlib.sha256(data).hexdigest()

    def put_ak(self, text: str):
        self.ak.parent.mkdir(mode=0o700, exist_ok=True)
        self.ak.write_text(text)


@pytest.fixture
def sub(home):
    return Sub(home)


def our_line(sub: Sub, text: str | None = None) -> str | None:
    return sf.find_line(sub.ak.read_text() if text is None else text, sub.pair_id)


# ── LV56 · LV57 · LV58 · LV59 ─────────────────────────────────────────────────


def test_lv56_a_paired_worker_offers_once_and_writes_one_line_leaving_the_rest(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    assert [p["state"] for p in sub.posts] == ["prepared"]
    body = sub.posts[0]
    assert body["user"] == "builder" and body["port"] == 22 and body["host_keys"] == [HOST_KEY]
    text = sub.ak.read_text()
    assert text.startswith(OTHER)
    want = (
        f'restrict,pty,expiry-time="{(T0 + timedelta(days=7)).strftime("%Y%m%d%H%M%SZ")}" '
        f"{PUB} rcm-managed pair:{sub.pair_id}"
    )
    assert text == OTHER + want + "\n"
    assert sub.state()["state"] == "prepared" and sub.state()["line"] == want
    mac = cp.pair_mac(sub.k, "rcm-ssh-offer-v1", *sf.offer_mac_fields("build-01", body))
    assert body["mac"] == mac


def test_lv56_the_selftest_line_is_gone_and_a_second_prepare_posts_nothing(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    assert any("rcm-selftest" in seen for seen in sub.seen_at_ssh)
    assert "rcm-selftest" not in sub.ak.read_text()
    sub.offer.prepare()
    assert len(sub.posts) == 1


@pytest.mark.parametrize("tty", [True, False])
def test_lv57_no_prompt_and_no_read_of_stdin_whether_or_not_it_is_a_tty(sub, monkeypatch, tty):
    class Stdin:
        reads = 0

        def isatty(self):
            return tty

        def read(self, *a):
            Stdin.reads += 1
            raise AssertionError("stdin was read")

        readline = read

    monkeypatch.setattr(sys, "stdin", Stdin())
    monkeypatch.setattr(
        builtins, "input", lambda *a: (_ for _ in ()).throw(AssertionError("input"))
    )
    sub.put_ak(OTHER)
    sub.offer.prepare()
    assert our_line(sub) is not None and Stdin.reads == 0


def test_lv58_a_closed_sshd_port_is_offered_as_not_prepared_and_the_file_is_untouched(sub):
    sub.put_ak(OTHER)
    before = sub.ak_hash()
    sub.banner_ok = False
    sub.offer.prepare()
    assert [(p["state"], p.get("why")) for p in sub.posts] == [("not_prepared", "sshd_off")]
    assert sub.ak_hash() == before
    assert sub.state()["state"] == "not_prepared" and sub.state()["why"] == "sshd_off"


@pytest.mark.parametrize("readable", [True, False])
def test_n3_the_linux_path_never_runs_ssh_keyscan(sub, readable):
    # ssh-keyscan 은 Windows 의 호스트 키 길이다 — 이 길은 키 파일이 없어도 스캔으로 메우지 않는다
    sub.keys = [HOST_KEY] if readable else []
    sub.offer.prepare()
    assert sub.posts
    assert not any(argv[0] == "ssh-keyscan" for argv in sub.runs)


@pytest.mark.parametrize("platform,wsl,why", [("linux", True, "wsl")])
def test_lv59_wsl_says_so_and_writes_nothing(sub, platform, wsl, why):
    # 원래 이 시험은 맨 Windows 의 `windows` 도 함께 보았다. M14 PR6 부터 Windows 워커는 SSH 를
    # 준비한다(`sshd_off` · `admin_keys_need_elevation` …) — 그쪽은 tests/test_m14_pr6_ssh.py 다
    sub.put_ak(OTHER)
    before = sub.ak_hash()
    sub.env.platform, sub.env.is_wsl = platform, lambda: wsl
    sub.offer.prepare()
    assert [(p["state"], p.get("why")) for p in sub.posts] == [("not_prepared", why)]
    assert sub.ak_hash() == before and sub.banners == []


# ── LV60 · LV89 받기 검사 ─────────────────────────────────────────────────────


@pytest.mark.parametrize("how", ["missing", "wrong"])
def test_lv60_a_missing_or_wrong_ssh_mac_writes_nothing_and_the_worker_goes_on(sub, how):
    sub.put_ak(OTHER)
    before = sub.ak_hash()

    def respond(body):
        doc = sub.good(body)
        if how == "missing":
            del doc["ssh_mac"]
        else:
            doc["ssh_mac"] = "0" * 64
        return doc

    sub.respond = respond
    sub.offer.prepare()  # 예외 없이 돌아온다 = 워커는 계속 돈다
    assert sub.ak_hash() == before
    assert sub.state()["state"] == "not_prepared"
    assert not any("rcm-selftest" in line for line in sub.ak.read_text().splitlines())


@pytest.mark.parametrize(
    "over",
    [
        {"options": 'restrict,pty,command="x"'},
        {"public_key": PUB + "\nssh-ed25519 AAAA"},
        {"public_key": PUB + " comment"},
        {"public_key": "ssh-rsa AAAAB3NzaC1yc2E" + "A" * 40},
    ],
)
def test_lv89_a_signed_answer_with_a_bad_options_or_key_is_not_written(sub, over):
    sub.put_ak(OTHER)
    before = sub.ak_hash()
    sub.respond = lambda body: sub.good(body, **over)
    sub.offer.prepare()
    assert sub.ak_hash() == before
    assert sub.state()["state"] == "not_prepared"


def test_lv89_the_worker_builds_the_options_itself_not_from_the_answer(sub):
    sub.respond = lambda body: sub.good(body, aliases=['command="x"'])
    sub.offer.prepare()
    assert our_line(sub).startswith('restrict,pty,expiry-time="')


# ── LV61 ──────────────────────────────────────────────────────────────────────


def test_lv61_a_file_without_a_final_newline_keeps_its_bytes_and_the_line_has_its_own_line(sub):
    sub.put_ak("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "D" * 48 + " nonl")
    old = sub.ak_bytes()
    sub.offer.prepare()
    text = sub.ak.read_text()
    assert text.startswith(old.decode() + "\n") and our_line(sub) is not None
    ssh_offer.remove_line(sub.data)
    assert sub.ak_bytes() == old


def test_lv61_a_symlinked_authorized_keys_stays_a_link(sub, home):
    target = home / "dotfiles" / "ak"
    target.parent.mkdir()
    target.write_text(OTHER)
    (home / ".ssh").mkdir(mode=0o700)
    sub.ak.symlink_to(target)
    sub.offer.prepare()
    assert sub.ak.is_symlink() and our_line(sub, target.read_text()) is not None


def test_lv61_without_a_file_or_a_folder_they_are_made_private(sub, home):
    assert not (home / ".ssh").exists()
    sub.offer.prepare()
    assert (sub.ak.stat().st_mode & 0o777) == 0o600
    assert ((home / ".ssh").stat().st_mode & 0o777) == 0o700
    assert our_line(sub) is not None


# ── LV62 · LV63 · LV90 치우기 · J6 ────────────────────────────────────────────


def test_lv62_the_cleanup_takes_the_line_and_the_bytes_return_to_before(sub):
    sub.put_ak(OTHER)
    before = sub.ak_bytes()
    sub.offer.prepare()
    assert sub.ak_bytes() != before
    leave_cleanup._take(sub.data, lambda: False, lambda msg: None)
    assert sub.ak_bytes() == before
    assert not (sub.data / "ssh").exists(), "the state folder is moved aside as before"


def test_lv62_a_cleanup_without_any_ssh_state_is_quiet(sub):
    sub.put_ak(OTHER)
    before = sub.ak_bytes()
    leave_cleanup._take(sub.data, lambda: False, lambda msg: None)
    assert sub.ak_bytes() == before


def stub_worker(sub: Sub) -> Any:
    w = object.__new__(RemoteWorker)
    w.ssh = sub.offer
    w.config = SimpleNamespace(data_path=sub.data)
    w.pair_state = None
    w.terminal_reason = None
    w.logs = []
    w.log = w.logs.append
    return w


def test_lv63_a_proved_401_removes_the_line_before_the_worker_ends(sub):
    sub.put_ak(OTHER)
    before = sub.ak_bytes()
    sub.offer.prepare()
    w = stub_worker(sub)
    w._pair_terminal("token_rejected", "the token was rejected")
    assert sub.ak_bytes() == before and w.terminal_reason == "token_rejected"


def test_lv63_the_running_path_also_removes_it_before_finishing(sub):
    import threading as th

    sub.put_ak(OTHER)
    before = sub.ak_bytes()
    sub.offer.prepare()
    w = stub_worker(sub)
    w._registered = True
    w.finishing = None
    w._pair_lock = th.RLock()
    w.pair = None
    with pytest.raises(Exception) as e:
        w._pair_end("token_rejected", "x")
    assert type(e.value).__name__ == "PairFinishing"
    assert sub.ak_bytes() == before


@pytest.mark.parametrize("reason", ["pool_mismatch", "unregistered_three_times", "fenced"])
def test_lv90_other_terminals_keep_the_line_the_settings_and_the_files(sub, reason):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    (sub.data.parent / "worker.toml").write_text("name = 'x'\n")
    line = our_line(sub)
    stub_worker(sub)._pair_terminal(reason, "x")
    assert our_line(sub) == line and (sub.data.parent / "worker.toml").exists()
    assert sub.state()["line"] == line


# ── LV64 · LV65 ───────────────────────────────────────────────────────────────


def test_lv64_replacing_the_connection_twice_leaves_exactly_one_line(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    for _ in range(2):
        sub.pair_id = secrets.token_hex(16)
        sub.k = secrets.token_bytes(32)
        sub.make()
        sub.offer.prepare()
    text = sub.ak.read_text()
    assert text.count("rcm-managed") == 1 and our_line(sub) is not None
    assert text.startswith(OTHER)


def test_lv65_changed_host_keys_make_the_next_run_offer_again(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    assert len(sub.posts) == 1
    sub.offer.prepare()
    assert len(sub.posts) == 1
    new = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "Z" * 48
    sub.keys = [new]
    sub.offer.periodic()
    assert len(sub.posts) == 2 and sub.posts[1]["host_keys"] == [new]
    assert sub.state()["host_keys"] == [new]
    assert sub.ak.read_text().count("rcm-managed") == 1


def test_a_not_prepared_state_is_offered_again_after_an_hour_and_a_switch_off_after_a_day(sub):
    sub.banner_ok = False
    sub.offer.prepare()
    sub.offer.periodic()
    assert len(sub.posts) == 1
    sub.clock.t += timedelta(minutes=61)
    sub.offer.periodic()
    assert len(sub.posts) == 2

    def off(body):
        raise ClientError(409, "off", {"code": "device_ssh_off"})

    sub.respond = off
    sub.clock.t += timedelta(hours=2)
    sub.offer.periodic()
    assert sub.state()["why"] == "device_ssh_off" and len(sub.posts) == 3
    sub.clock.t += timedelta(hours=2)
    sub.offer.periodic()
    assert len(sub.posts) == 3, "not asked again within a day"
    sub.clock.t += timedelta(days=1)
    sub.offer.periodic()
    assert len(sub.posts) == 4


# ── LV91 ──────────────────────────────────────────────────────────────────────


def test_lv91_a_custom_data_dir_without_an_explicit_file_is_not_prepared(home):
    s = Sub(home, data=home / "elsewhere" / "worker")
    s.put_ak(OTHER)
    before = s.ak_hash()
    s.offer.prepare()
    assert [(p["state"], p.get("why")) for p in s.posts] == [("not_prepared", "custom_data_dir")]
    assert s.ak_hash() == before


def test_lv91_an_explicit_authorized_keys_works_with_any_data_dir(home):
    target = home / "keys" / "ak"
    s = Sub(home, data=home / "elsewhere" / "worker", ssh_authorized_keys=str(target))
    s.ak = target
    s.offer.prepare()
    assert [p["state"] for p in s.posts] == ["prepared"] and our_line(s) is not None


def test_a_home_that_is_not_the_account_home_is_not_prepared(sub, monkeypatch):
    from remote_ci_monitor import setup as account_setup

    monkeypatch.setattr(account_setup, "account_home", lambda: None)
    sub.offer.prepare()
    assert sub.posts[0]["why"] == "home_mismatch" and sub.banners == []


def test_a_path_with_a_quote_is_unsafe(home):
    bad = home / 'ke"ys' / "ak"
    s = Sub(home, ssh_authorized_keys=str(bad))
    s.offer.prepare()
    assert s.posts[0]["why"] == "unsafe_ssh_path"


def test_missing_ssh_tools_say_no_ssh_keygen(sub):
    sub.env.which = lambda n: None if n == "ssh-keygen" else f"/usr/bin/{n}"
    sub.offer.prepare()
    assert sub.posts[0]["why"] == "no_ssh_keygen"


# ── LV108 기한 늘리기 ─────────────────────────────────────────────────────────


def renewed(sub: Sub) -> bool:
    return sub.offer.renew()


def test_lv108_a_line_with_under_six_days_left_is_renewed_after_a_recent_contact(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    old = sub.ak.read_text()
    sub.clock.t += timedelta(days=2)
    sub.contact = sub.clock.t - timedelta(seconds=10)
    assert renewed(sub) is True
    new = sub.ak.read_text()
    want = (T0 + timedelta(days=9)).strftime("%Y%m%d%H%M%SZ")
    assert f'expiry-time="{want}"' in new
    assert new.replace(want, "X") == old.replace(
        (T0 + timedelta(days=7)).strftime("%Y%m%d%H%M%SZ"), "X"
    )
    assert sub.state()["line"] == our_line(sub)


def test_lv108_without_a_contact_in_the_last_two_heartbeat_periods_the_line_stays(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    before = sub.ak_bytes()
    sub.clock.t += timedelta(days=2)
    sub.contact = sub.clock.t - timedelta(seconds=61)
    assert renewed(sub) is False and sub.ak_bytes() == before
    sub.contact = None
    assert renewed(sub) is False and sub.ak_bytes() == before


def test_lv108_a_line_with_more_than_six_days_left_is_not_rewritten(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    before = sub.ak_bytes()
    sub.clock.t += timedelta(hours=5)
    assert renewed(sub) is False and sub.ak_bytes() == before


def test_lv108_the_hourly_tick_runs_the_renewal_once_an_hour_on_the_fake_clock(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    sub.clock.t += timedelta(days=2)
    sub.contact = sub.clock.t
    sub.offer.tick()
    sub.offer._thread.join()  # 닫지 않고 일이 끝나기를 기다린다(닫기와 경쟁하지 않게)
    assert (
        f'expiry-time="{(T0 + timedelta(days=9)).strftime("%Y%m%d%H%M%SZ")}"' in sub.ak.read_text()
    )


# ── LV109 자체 시험 ───────────────────────────────────────────────────────────


def selftest_leftovers(sub: Sub) -> list[str]:
    left = [
        line
        for line in (sub.ak.read_text().splitlines() if sub.ak.exists() else [])
        if "rcm-selftest" in line
    ]
    tmp = Path(tempfile.gettempdir())
    return left + [p.name for p in tmp.glob("rcm-selftest-*")]


@pytest.mark.parametrize("rc", [255, 0])
def test_lv109_the_selftest_line_and_key_are_gone_after_either_result(sub, rc):
    sub.put_ak(OTHER)
    sub.ssh_rc = rc
    sub.offer.prepare()
    assert selftest_leftovers(sub) == []
    ssh_calls = [r for r in sub.runs if r[0] == "ssh"]
    assert len(ssh_calls) == 1 and "-F" in ssh_calls[0] and "BatchMode=yes" in ssh_calls[0]
    if rc:
        assert [(p["state"], p.get("why")) for p in sub.posts] == [
            ("not_prepared", "self_test_failed")
        ]
        assert sub.ak.read_text() == OTHER
    else:
        assert sub.posts[0]["state"] == "prepared"
    assert any("rcm-selftest" in seen for seen in sub.seen_at_ssh)


def test_lv109_a_failed_test_on_a_missing_file_leaves_no_file_behind(sub):
    sub.ssh_rc = 255
    sub.offer.prepare()
    assert not sub.ak.exists()


# ── LV144 sshd -G ─────────────────────────────────────────────────────────────


def test_lv144_a_the_port_and_the_file_come_from_sshd(sub):
    sub.sshd = (0, "port 2222\nauthorizedkeysfile .ssh/authorized_keys .ssh/authorized_keys2\n")
    sub.put_ak(OTHER)
    cfg_file = sub.data.parent / "worker.toml"
    cfg_file.write_text("server = 'x'\n")
    before = cfg_file.read_bytes()
    sub.offer.prepare()
    assert sub.banners == [2222] and sub.posts[0]["port"] == 2222
    ssh_call = next(r for r in sub.runs if r[0] == "ssh")
    assert ssh_call[ssh_call.index("-p") + 1] == "2222"
    assert our_line(sub) is not None and cfg_file.read_bytes() == before


def test_lv144_b_a_failing_sshd_g_means_port_22_and_the_default_file(sub):
    sub.sshd = (1, "")
    sub.offer.prepare()
    assert sub.banners == [22] and our_line(sub) is not None


def test_lv144_c_a_key_file_outside_the_home_is_never_written(sub):
    sub.sshd = (0, "port 22\nauthorizedkeysfile /etc/ssh/keys/%u\n")
    sub.put_ak(OTHER)
    before = sub.ak_hash()
    sub.offer.prepare()
    assert [(p["state"], p.get("why")) for p in sub.posts] == [("not_prepared", "self_test_failed")]
    assert sub.ak_hash() == before


def test_lv144_percent_forms_expand_inside_the_home(sub, home):
    sub.sshd = (0, "port 22\nauthorizedkeysfile %h/.ssh/keys-%u %%x\n")
    sub.offer.prepare()
    assert (home / ".ssh" / "keys-builder").exists() and our_line(
        sub, (home / ".ssh" / "keys-builder").read_text()
    )


def test_lv144_the_config_keys_override_the_sshd_values(home):
    target = home / "alt" / "ak"
    s = Sub(home, ssh_port=2200, ssh_authorized_keys=str(target))
    s.ak = target
    s.sshd = (0, "port 2222\nauthorizedkeysfile .ssh/authorized_keys\n")
    s.offer.prepare()
    assert s.banners == [2200] and our_line(s) is not None


# ── LV168 ─────────────────────────────────────────────────────────────────────


def test_lv168_j6_while_a_write_is_stalled_waits_for_it_and_then_no_line_is_left(home):
    entered, release = threading.Event(), threading.Event()

    def stall():
        entered.set()
        assert release.wait(30)

    s = Sub(home, env={"before_write": stall})
    s.put_ak(OTHER)
    before = s.ak_bytes()
    s.offer.start()
    assert entered.wait(30), "the write is stalled just before it"
    w = stub_worker(s)
    done = threading.Event()

    def terminal():
        w._pair_terminal("token_rejected", "x")
        done.set()

    t = threading.Thread(target=terminal)
    t.start()
    assert s.offer.closing.wait(30)
    assert not done.is_set(), "the terminal step waits for the write"
    release.set()
    t.join(30)
    s.offer._thread.join(30)  # 막지 않고 보낸 쓰기도 끝난 뒤에 본다
    assert done.is_set() and s.ak_bytes() == before


def test_lv168_run_waits_for_the_ssh_thread_before_it_closes_the_pair_state(sub):
    order: list[str] = []
    w = stub_worker(sub)
    w.ssh = SimpleNamespace(close=lambda: order.append("ssh"))
    w.pair_state = SimpleNamespace(close=lambda code, why: order.append("state"))
    w._pair_state_open, w._pair_state_closed = True, False
    w._exit_reason = lambda code: "x"
    w.open_pair_state = lambda: None
    w._run = lambda: 0
    assert w.run() == 0
    assert order == ["ssh", "state"]


def test_a_closed_offer_starts_nothing(sub):
    sub.offer.close()
    sub.offer.start()
    sub.offer.tick()
    assert sub.posts == []


# ── LV70 · LV71 서브 doctor 행 ────────────────────────────────────────────────


def doctor_row(sub: Sub, **cfg: Any) -> dict[str, Any]:
    from remote_ci_monitor import doctor

    paired = SimpleNamespace(
        data_path=sub.data,
        pair_secret=cp.format_pair_secret(sub.pair_id, sub.k),
        server="http://main.local:8787",
        **cfg,
    )
    return doctor.ssh_worker_requirement(paired)


def test_lv70_the_worker_row_says_only_what_was_checked_on_this_computer(sub):
    sub.offer.prepare()
    row = doctor_row(sub)
    assert row["name"] == "ssh" and row["state"] == "info"
    assert row["detail"].startswith(
        "ok — this computer's sshd accepts http://main.local:8787's key"
    )
    assert (
        "127.0.0.1:22 as builder" in row["detail"] and "key valid until 2026-12-15" in row["detail"]
    )
    assert "is not checked" in row["detail"] and "can open a session" not in row["detail"]


def test_lv70_not_prepared_rows_name_the_reason_and_sshd_off_says_to_rerun_the_install_line(sub):
    sub.banner_ok = False
    sub.offer.prepare()
    row = doctor_row(sub)
    assert row["detail"].startswith("not prepared (sshd_off)")
    assert "run the install line again" in row["detail"]
    sub.banner_ok, sub.ssh_rc = True, 255
    sub.clock.t += timedelta(hours=2)
    sub.offer.periodic()
    row = doctor_row(sub)
    assert row["detail"] == "not prepared (self_test_failed)"


def test_lv70_an_unpaired_worker_has_a_dash_row(sub):
    from remote_ci_monitor import doctor

    row = doctor.ssh_worker_requirement(SimpleNamespace(data_path=sub.data, pair_secret=""))
    assert (row["state"], row["detail"]) == ("info", "—")


def test_lv71_no_log_line_or_row_holds_the_token_the_pair_secret_or_a_private_key(sub):
    sub.respond = lambda body: sub.good(body, options="restrict,pty,command=x")
    sub.offer.prepare()
    sub.respond = sub.good
    sub.clock.t += timedelta(hours=2)
    sub.offer.periodic()
    secret = cp.format_pair_secret(sub.pair_id, sub.k)
    blob = (
        "\n".join(sub.logs) + str(doctor_row(sub)) + (sub.data / "ssh" / "state.json").read_text()
    )
    for needle in (secret, sub.k.hex(), "PRIVATE KEY", "OPENSSH"):
        assert needle not in blob


# ── 라운드 2 (review-1) ───────────────────────────────────────────────────────


def test_r2_med1_a_selftest_line_left_by_a_crash_expires_in_ten_minutes(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    seen = next(s for s in sub.seen_at_ssh if "rcm-selftest" in s)
    line = next(ln for ln in seen.splitlines() if "rcm-selftest" in ln)
    want = (T0 + timedelta(minutes=10)).strftime("%Y%m%d%H%M%SZ")
    assert f'expiry-time="{want}"' in line


def test_r2_med1_a_crash_during_the_selftest_still_removes_the_line(sub):
    sub.put_ak(OTHER)
    sub.ssh_raises = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        sub.offer.prepare()
    assert sub.ak.read_text() == OTHER


@pytest.mark.parametrize(
    "files,want",
    [
        ("/etc/ssh/keys/%u .ssh/authorized_keys", ".ssh/authorized_keys"),
        ("", ".ssh/authorized_keys"),
        (".ssh/other_keys .ssh/more", ".ssh/other_keys"),
    ],
)
def test_r2_med2_the_default_file_wins_when_it_is_anywhere_in_the_list(sub, home, files, want):
    sub.sshd = (0, f"port 22\nauthorizedkeysfile {files}\n".replace("authorizedkeysfile \n", ""))
    sub.offer.prepare()
    assert (home / want).exists() and "rcm-managed" in (home / want).read_text()
    assert sub.posts[0]["state"] == "prepared"


def test_r2_low3_sshd_is_read_only_when_neither_key_is_set(home):
    s = Sub(home)
    s.offer.prepare()
    assert [r for r in s.runs if r[0] == "sshd"] == [["sshd", "-G"]]
    for cfg in ({"ssh_port": 2200}, {"ssh_authorized_keys": str(home / "k" / "ak")}):
        other = Sub(home, **cfg)
        other.offer.prepare()
        assert [r for r in other.runs if r[0] == "sshd"] == [], cfg
    s2 = Sub(home, ssh_port=2200)
    s2.sshd = (0, "port 2222\nauthorizedkeysfile .ssh/x\n")
    s2.offer.prepare()
    assert s2.banners == [2200] and (home / ".ssh" / "authorized_keys").exists()


def test_r2_low4_the_steps_have_the_specified_time_limits(sub):
    sub.offer.prepare()
    assert sub.timeouts["sshd"] == 2.0 and sub.timeouts["ssh"] == 10.0


def test_r2_low4_the_banner_check_takes_only_ssh_2_greetings_within_two_seconds():
    import socket

    def serve(greeting: bytes):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)

        def once():
            conn, _ = srv.accept()
            conn.sendall(greeting)
            conn.close()
            srv.close()

        threading.Thread(target=once, daemon=True).start()
        return srv.getsockname()[1]

    assert ssh_offer.default_banner(serve(b"SSH-2.0-OpenSSH_9\r\n")) is True
    assert ssh_offer.default_banner(serve(b"SSH-1.99-x\r\n")) is False
    assert ssh_offer.default_banner(serve(b"SSH-\r\n")) is False
    import inspect

    assert inspect.signature(ssh_offer.default_banner).parameters["timeout"].default == 2.0


def test_r2_low5_the_last_line_of_sshs_error_output_is_logged_on_a_failed_selftest(sub):
    sub.ssh_rc = 255
    sub.ssh_err = "Warning: x\nbuilder@127.0.0.1: Permission denied (publickey).\n"
    sub.offer.prepare()
    assert sub.ssh_asked_stderr is True
    assert any("Permission denied (publickey)" in line for line in sub.logs)
    assert not any("Warning: x" in line for line in sub.logs)


def test_r2_low6_the_line_is_in_the_state_before_authorized_keys_is_written(sub):
    seen: dict[str, Any] = {}

    def at_write():
        seen["state"] = sub.state()
        seen["has_line"] = our_line(sub) if sub.ak.exists() else None

    sub.env.before_write = at_write
    sub.put_ak(OTHER)
    sub.offer.prepare()
    st = seen["state"]
    assert st["line"] and st["path"] == str(sub.ak) and seen["has_line"] is None
    assert st["line"] == our_line(sub)


def test_r2_low6_a_crash_between_the_record_and_the_write_leaves_nothing_to_find(sub):
    def boom():
        raise RuntimeError("stopped")

    sub.env.before_write = boom
    sub.put_ak(OTHER)
    with pytest.raises(RuntimeError):
        sub.offer.prepare()  # 스레드 길(_guarded)이 삼킨다
    assert sub.ak.read_text() == OTHER
    assert ssh_offer.remove_line(sub.data) is False


def test_r2_low6_a_renewal_that_stops_after_the_record_still_finds_both_lines(sub):
    sub.put_ak(OTHER)
    sub.offer.prepare()
    old = our_line(sub)
    sub.clock.t += timedelta(days=2)
    sub.contact = sub.clock.t
    real_write = ssh_offer._write_text

    def crash(path, text):
        raise OSError("disk")

    import remote_ci_monitor.ssh_offer as mod

    mod._write_text = crash
    try:
        with pytest.raises(OSError):
            sub.offer.renew()
    finally:
        mod._write_text = real_write
    assert ssh_offer.remove_line(sub.data) is True
    assert sub.ak.read_text() == OTHER and old


def test_r2_low7_a_changed_keys_file_loses_its_line_in_the_old_file(home):
    old = home / "old" / "ak"
    new = home / "new" / "ak"
    s = Sub(home, ssh_authorized_keys=str(old))
    s.ak = old
    s.offer.prepare()
    assert "rcm-managed" in old.read_text()
    s.cfg["ssh_authorized_keys"] = str(new)
    s.make()
    s.env.host_keys = lambda: [HOST_KEY.replace("B", "C")]
    s.offer.periodic()
    assert "rcm-managed" in new.read_text()
    assert "rcm-managed" not in old.read_text()
    assert s.state()["path"] == str(new)
