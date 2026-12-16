"""M17 PR6 — Windows 에서 SSH 양쪽(docs/m17-workplan.md §4.4, 결정 760 · 777).

Windows 를 흉내 내는 시험이다. 가짜 `Env`(플랫폼 · 관리자 판정 · ACL 판정 · 표시)와 가짜 Windows
파일 함수만 쓰므로 Linux 와 macOS 에서도 돈다. 진짜 Windows 에서만 도는 시험은 `skipif` 로 표시한다.
시계는 손으로 미는 가짜다.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from remote_ci_monitor import doctor, paths, ssh_offer, winapi, winfiles
from remote_ci_monitor import setup as account_setup
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core import sshfiles as sf

PUB = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "A" * 48
HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "B" * 48
T0 = datetime(2026, 12, 16, 3, 0, 0, tzinfo=UTC)
OTHER_CRLF = (
    b'from="10.0.0.1" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5' + b"C" * 48 + b" me@laptop\r\n"
    b"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + b"D" * 48 + b" other@desk\r\n"
)
ADMINS = "S-1-5-32-544"


class Box:
    """Windows 워커 하나: 홈, 데이터 폴더, 주입한 `Env`, 보낸 제안."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **env_over: Any):
        self.home = tmp_path / "home"
        self.home.mkdir()
        monkeypatch.setenv("HOME", str(self.home))
        monkeypatch.setenv("USERPROFILE", str(self.home))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
        monkeypatch.setattr(account_setup, "account_home", lambda: self.home)
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: self.home))
        self.data = paths.worker_data_dir(home=self.home)
        self.data.mkdir(parents=True)
        self.ak = self.home / ".ssh" / "authorized_keys"
        self.pair_id = secrets.token_hex(16)
        self.k = secrets.token_bytes(32)
        self.now = T0
        self.posts: list[dict[str, Any]] = []
        self.runs: list[list[str]] = []
        self.wanted: list[int] = []
        self.acl_asked: list[Path] = []
        self.acl_answer: str | None = None
        self.self_tests: list[Path] = []
        self.banner_ok = True
        self.keyscan = ""
        self.tamper = False
        self.installed: dict[str, Any] = {}
        self.installed_bad: str | None = None
        self.admin = False
        self.logs: list[str] = []
        self.env = ssh_offer.Env(
            platform="win32",
            is_wsl=lambda: False,
            run=self._run,
            banner=lambda port: self.banner_ok,
            which=lambda n: f"C:/Windows/System32/OpenSSH/{n}.exe",
            host_keys=lambda: [HOST_KEY],
            user=lambda: "Builder",
            now=lambda: self.now,
        )
        self.env.is_admin = lambda: self.admin
        self.env.installed = lambda: self.installed
        self.env.installed_problem = lambda: self.installed_bad
        self.env.acl_problem = self._acl
        self.env.mark_admin_wanted = lambda: self.wanted.append(1)
        for key, value in env_over.items():
            setattr(self.env, key, value)

        def passes(offer: Any, path: Path, port: int, user: str) -> bool:
            self.self_tests.append(path)
            return True

        monkeypatch.setattr(ssh_offer.SshOffer, "_self_test", passes)
        self.offer = ssh_offer.SshOffer(
            data_path=self.data,
            name="build-01",
            pair_secret=cp.format_pair_secret(self.pair_id, self.k),
            ssh_port=22,
            ssh_authorized_keys="",
            post=self._post,
            contact=lambda: self.now,
            heartbeat_seconds=30.0,
            log=self.logs.append,
            env=self.env,
            server="http://main.local:8787",
        )

    def _run(self, argv: list[str], timeout: float = 20.0, stderr: bool = False):
        self.runs.append(list(argv))
        if argv[0] == "ssh-keyscan":
            return (0, self.keyscan) if self.keyscan else (1, "")
        return 127, ""

    def _acl(self, path: Path) -> str | None:
        self.acl_asked.append(Path(path))
        return self.acl_answer

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        self.posts.append(body)
        if body["state"] == "not_prepared":
            return {"v": 1}
        doc = {"v": 1, "public_key": PUB, "options": "restrict,pty", "aliases": ["rcm-build-01"]}
        doc["ssh_mac"] = cp.pair_mac(
            self.k, "rcm-ssh-accept-v1", body["nonce"], doc["public_key"], doc["options"]
        )
        if self.tamper:
            doc["ssh_mac"] = "0" * 64
        return doc

    def put_ak(self, data: bytes) -> None:
        self.ak.parent.mkdir(exist_ok=True)
        self.ak.write_bytes(data)

    def verdicts(self) -> list[tuple[str, Any]]:
        return [(p["state"], p.get("why")) for p in self.posts]


@pytest.fixture
def box(tmp_path, monkeypatch):
    return Box(tmp_path, monkeypatch)


# ── WM152 관리자 판정 ─────────────────────────────────────────────────────────


def test_wm152_a_deny_only_administrators_entry_makes_the_account_an_administrator(monkeypatch):
    # 승격 없이 도는 관리자 계정: 걸러진 토큰에는 Administrators 가 거부 전용으로 든다(F73)
    monkeypatch.setattr(winapi, "_token_group_sids", lambda: {"S-1-5-32-545", ADMINS})
    monkeypatch.setattr(winapi, "is_elevated", lambda: False)
    assert winapi.is_admin_member() is True


def test_wm152_an_account_outside_the_group_is_not_one(monkeypatch):
    monkeypatch.setattr(winapi, "_token_group_sids", lambda: {"S-1-5-32-545", "S-1-1-0"})
    monkeypatch.setattr(winapi, "is_elevated", lambda: True)
    assert winapi.is_admin_member() is False


def test_wm152_a_failed_check_counts_as_an_administrator(monkeypatch):
    def broken() -> set[str]:
        raise OSError(0, "token", None, 5)

    monkeypatch.setattr(winapi, "_token_group_sids", broken)
    assert winapi.is_admin_member() is True


@pytest.mark.skipif(sys.platform != "win32", reason="reads this process's real token")
def test_wm152_the_real_token_agrees_with_whoami_groups():
    whoami = os.path.join(os.environ["SystemRoot"], "System32", "whoami.exe")
    out = subprocess.run(
        [whoami, "/groups", "/fo", "csv", "/nh"], capture_output=True, check=True
    ).stdout
    assert winapi.is_admin_member() is (ADMINS.encode() in out)


# ── WM35 · WM36 · WM91 · WM37 · WM38 사용자 파일 쪽 ───────────────────────────


def test_wm35_without_sshd_the_word_is_sshd_off_and_not_windows(box):
    box.banner_ok = False
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "sshd_off")]
    assert not any(argv[0] == "sshd" for argv in box.runs)
    assert box.offer.data_path.exists() and not box.ak.exists()
    assert ssh_offer.read_state(box.data)["why"] == "sshd_off"


def test_wm36_a_human_sshd_and_a_standard_account_get_one_line_and_no_sshd_change(box):
    box.put_ak(OTHER_CRLF)
    box.offer.prepare()
    assert box.verdicts() == [("prepared", None)]
    assert box.posts[0]["user"] == "builder"  # Windows 의 이름은 대소문자를 가리지 않는다
    assert box.self_tests == [box.ak]
    data = box.ak.read_bytes()
    assert data.startswith(OTHER_CRLF) and data.count(b"rcm-managed") == 1
    assert not any(argv[0] == "sshd" for argv in box.runs)  # 읽기 · 쓰기 모두 없다
    assert box.wanted == []


KEYSCAN = (
    "# 127.0.0.1:22 SSH-2.0-OpenSSH_for_Windows_9.5\n"
    "127.0.0.1 ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAAB" + "r" * 20 + "\n"
    "# 127.0.0.1:22 SSH-2.0-OpenSSH_for_Windows_9.5\n"
    f"127.0.0.1 {HOST_KEY}\n"
    "127.0.0.1 not-a-key !!\n"
)


def test_wm91_a_standard_account_cannot_read_the_host_keys_so_ssh_keyscan_gives_them(box):
    # C:/ProgramData/ssh 의 .pub 는 승격 없는 계정이 못 읽는다(이 PC 에서 잼). 그때는 keyscan 이다
    box.env.host_keys = lambda: []
    box.keyscan = KEYSCAN
    box.offer.prepare()
    assert box.verdicts() == [("prepared", None)]
    assert box.posts[0]["host_keys"] == [
        "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAAB" + "r" * 20,
        HOST_KEY,
    ]
    scan = next(argv for argv in box.runs if argv[0] == "ssh-keyscan")
    assert scan[-1] == "127.0.0.1" and "-p" in scan and scan[scan.index("-p") + 1] == "22"


def test_wm91_a_readable_host_key_folder_is_what_is_sent_and_none_at_all_is_not_prepared(box):
    box.offer.prepare()
    assert box.posts[0]["host_keys"] == [HOST_KEY]  # 읽을 수 있는 파일이 먼저다(F9)
    box.env.host_keys = lambda: []
    box.keyscan = ""
    (box.data / "ssh" / "state.json").unlink()
    box.posts.clear()
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "self_test_failed")]


def test_wm91_the_key_goes_in_and_out_of_the_users_own_file(box):
    box.offer.prepare()
    assert box.ak == Path(ssh_offer.read_state(box.data)["path"])
    assert sf.find_line(box.ak.read_text(), box.pair_id) is not None
    assert ssh_offer.remove_line(box.data) is True
    assert box.ak.read_bytes() == b""


def test_wm37_removing_the_line_gives_back_every_other_byte(box):
    for before in (OTHER_CRLF, OTHER_CRLF.rstrip(b"\r\n"), b""):
        box.put_ak(before)
        for name in ("state.json",):
            (box.data / "ssh" / name).unlink(missing_ok=True)
        box.offer.prepare()
        assert box.ak.read_bytes() != before
        assert ssh_offer.remove_line(box.data) is True
        assert box.ak.read_bytes() == before


def test_wm38_a_file_others_can_write_is_not_written_and_says_keys_file_shared(box):
    box.put_ak(OTHER_CRLF)
    box.acl_answer = "other accounts can replace it: S-1-5-11"
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "keys_file_shared")]
    assert box.acl_asked == [box.ak]
    assert box.ak.read_bytes() == OTHER_CRLF and box.self_tests == []


def test_wm38_f13_an_existing_file_in_a_folder_others_can_replace_is_not_written(box):
    box.put_ak(OTHER_CRLF)
    box.env.acl_problem = lambda p: (
        "other accounts can replace it: S-1-5-11" if p == box.ak.parent else None
    )
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "keys_file_shared")]
    assert box.ak.read_bytes() == OTHER_CRLF and box.self_tests == []


def test_wm91_f9_host_keys_that_the_files_and_the_scan_disagree_on_are_not_offered(box):
    box.keyscan = "127.0.0.1 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "Z" * 48 + "\n"
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "self_test_failed")]
    assert any("host key" in line for line in box.logs)


def test_wm91_f9_files_win_and_a_scan_that_shows_some_of_them_is_fine(box):
    other = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAAB" + "r" * 20
    box.env.host_keys = lambda: [HOST_KEY, other]
    box.keyscan = f"127.0.0.1 {HOST_KEY}\n"
    box.offer.prepare()
    assert box.verdicts() == [("prepared", None)]
    assert box.posts[0]["host_keys"] == [HOST_KEY, other]


def test_wm38_a_missing_file_checks_its_folder_and_a_clean_one_goes_on(box):
    box.ak.parent.mkdir()
    box.offer.prepare()
    assert box.acl_asked == [box.ak.parent]
    assert box.verdicts() == [("prepared", None)]


def test_wm38_the_default_check_is_the_replace_check_of_winfiles(box, monkeypatch, tmp_path):
    seen: list[Any] = []
    monkeypatch.setattr(winfiles, "replace_problem", lambda p: seen.append(p) or "shared")
    assert ssh_offer.default_acl_problem(tmp_path) == "shared" and seen == [tmp_path]


# ── WM103 · WM114 관리자 계정 ─────────────────────────────────────────────────


def test_wm103_an_administrator_account_gets_no_key_and_the_word_says_elevation(box):
    box.admin = True
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "admin_keys_need_elevation")]
    assert not box.ak.exists() and box.self_tests == []
    assert not any(argv[0] == "sshd" for argv in box.runs)  # sshd 설정은 읽지도 바꾸지도 않는다
    assert box.wanted == [1]


def test_wm114_after_the_install_a_key_refresh_leaves_every_key_file_alone(box, tmp_path):
    admin_file = tmp_path / "ProgramData" / "ssh" / "administrators_authorized_keys"
    admin_file.parent.mkdir(parents=True)
    admin_file.write_bytes(b"the one line the installer put in\n")
    box.admin = True
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "admin_keys_need_elevation")]
    assert admin_file.read_bytes() == b"the one line the installer put in\n"
    assert not box.ak.exists()  # 사용자 authorized_keys 에 0줄
    assert box.wanted == [1]
    st = ssh_offer.read_state(box.data)
    assert (st["state"], st["why"], st["line"]) == (
        "not_prepared",
        "admin_keys_need_elevation",
        None,
    )


PUB_FP = "SHA256:" + base64.b64encode(
    hashlib.sha256(base64.b64decode(PUB.split()[1])).digest()
).decode().rstrip("=")


GRACE = timedelta(days=1)


def installed_with(
    pair_id: str | None, fingerprint: str, expires: datetime, **over: Any
) -> dict[str, Any]:
    """설치기가 적는 `ssh.admin_key`: 지문 · 짝 id · 넣은 때 · 만료(UTC, Z)."""
    key = {
        "fingerprint": fingerprint,
        "pair_id": pair_id,
        "inserted_at": (expires - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    key.update(over)
    return {"v": 1, "ssh": {"admin_key": key}}


def fetched(box: Box) -> None:
    """관리자 계정이 메인의 키를 받았다(상태 `admin_pending`, 지금 시각)."""
    box.admin = True
    assert box.offer.fetch_main_key() is not None
    box.posts.clear()


def past_grace(box: Box) -> None:
    box.now += GRACE + timedelta(minutes=1)


def second_offer(box: Box) -> ssh_offer.SshOffer:
    """같은 컴퓨터 · 같은 데이터 폴더에서 다시 짝지은 워커 — 짝 id 가 새것이다."""
    return ssh_offer.SshOffer(
        data_path=box.data,
        name="build-01",
        pair_secret=cp.format_pair_secret(secrets.token_hex(16), secrets.token_bytes(32)),
        ssh_port=22,
        ssh_authorized_keys="",
        post=box._post,
        contact=lambda: box.now,
        heartbeat_seconds=30.0,
        log=box.logs.append,
        env=box.env,
        server="http://main.local:8787",
    )


def test_wm114_fetch_main_key_gets_the_key_and_writes_no_key_file(box, tmp_path):
    # 결정(메인 세션): 관리자 계정의 키는 `prepared` 교환으로 받고, 파일은 승격된 쪽이 쓴다
    admin_file = tmp_path / "ProgramData" / "ssh" / "administrators_authorized_keys"
    admin_file.parent.mkdir(parents=True)
    admin_file.write_bytes(b"as it was\n")
    box.admin = True
    box.offer.server = "http://main.local:8787"
    key = box.offer.fetch_main_key()
    assert key is not None
    assert (key.public_key, key.fingerprint) == (PUB, PUB_FP)
    assert (key.user, key.port, key.server) == ("builder", 22, "http://main.local:8787")
    assert box.verdicts() == [("prepared", None)] and box.posts[0]["host_keys"] == [HOST_KEY]
    assert not box.ak.exists() and not box.ak.parent.exists()
    assert admin_file.read_bytes() == b"as it was\n" and box.self_tests == []
    st = ssh_offer.read_state(box.data)
    assert (st["state"], st["fingerprint"], st["line"], st["path"]) == (
        "admin_pending",
        PUB_FP,
        None,
        None,
    )
    assert box.wanted == []


def test_wm114_fetch_main_key_with_a_bad_mac_returns_nothing_and_writes_nothing(box):
    box.admin, box.tamper = True, True
    assert box.offer.fetch_main_key() is None
    assert not box.ak.parent.exists()
    st = ssh_offer.read_state(box.data)
    assert (st["state"], st["why"]) == ("not_prepared", "bad_answer")
    assert "fingerprint" not in st


def test_wm114_fetch_main_key_is_for_administrator_accounts_only(box):
    assert box.offer.fetch_main_key() is None
    assert box.posts == [] and not box.ak.exists()


def test_wm114_a_valid_installed_key_means_no_offer_at_all(box):
    fetched(box)
    box.installed = installed_with(box.pair_id, PUB_FP, T0 + timedelta(days=29))
    box.offer.prepare()
    assert (
        box.posts == [] and box.wanted == []
    )  # 메인의 키를 돌리지도 not_prepared 를 보내지도 않는다
    st = ssh_offer.read_state(box.data)
    assert (st["state"], st["fingerprint"]) == ("admin_installed", PUB_FP)
    box.now += timedelta(hours=2)
    box.offer.periodic()
    assert box.posts == [] and not box.ak.parent.exists()


def record_for(box: Box, case: str) -> dict[str, Any]:
    soon = box.now + timedelta(days=29)
    stamp = soon.strftime("%Y-%m-%dT%H:%M:%S")
    return {
        "expired": installed_with(box.pair_id, PUB_FP, box.now - timedelta(minutes=1)),
        "other_key": installed_with(box.pair_id, "SHA256:other", soon),
        "no_record": {"v": 1},
        "no_fetch": installed_with(box.pair_id, PUB_FP, soon),
        # F1 — 다른 짝(메인을 다시 짝지었다)의 줄 · 짝 id 가 없는 줄
        "other_pair_id": installed_with("f" * 32, PUB_FP, soon),
        "no_pair_id": installed_with(None, PUB_FP, soon),
        # F5 — 믿을 수 없는 만료
        "naive": installed_with(box.pair_id, PUB_FP, soon, expires_at=stamp),
        "number": installed_with(box.pair_id, PUB_FP, soon, expires_at=1893456000),
        "garbled": installed_with(box.pair_id, PUB_FP, soon, expires_at="tomorrow"),
        "over_the_cap": installed_with(box.pair_id, PUB_FP, box.now + timedelta(days=32)),
    }[case]


CASES = [
    "expired",
    "other_key",
    "no_record",
    "no_fetch",
    "other_pair_id",
    "no_pair_id",
    "naive",
    "number",
    "garbled",
    "over_the_cap",
]


@pytest.mark.parametrize("case", CASES)
def test_wm114_otherwise_it_offers_not_prepared_and_leaves_the_mark(box, case):
    if case == "no_fetch":
        box.admin = True
    else:
        fetched(box)
        past_grace(box)  # 받고 하루 안에는 아무것도 보내지 않는다(F3)
    box.installed = record_for(box, case)
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "admin_keys_need_elevation")]
    assert box.wanted == [1] and not box.ak.parent.exists()


def test_wm114_f5_an_installed_file_others_can_replace_is_not_trusted(box):
    fetched(box)
    past_grace(box)
    box.installed = installed_with(box.pair_id, PUB_FP, box.now + timedelta(days=29))
    box.installed_bad = "other accounts can replace it: S-1-5-32-545"
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "admin_keys_need_elevation")]
    assert any("S-1-5-32-545" in line for line in box.logs)


def test_wm114_f5_the_default_installed_problem_looks_at_the_folder_and_the_file(
    tmp_path, monkeypatch
):
    folder = tmp_path / "PD" / "rcm"
    folder.mkdir(parents=True)
    file = folder / "installed.json"
    file.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("ProgramData", str(tmp_path / "PD"))
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    asked: list[Path] = []
    monkeypatch.setattr(winfiles, "replace_problem", lambda p: asked.append(Path(p)))
    monkeypatch.setattr(winfiles, "is_reparse", lambda p: False)
    assert ssh_offer.default_installed_problem() is None
    assert asked == [folder, file]
    monkeypatch.setattr(
        winfiles, "replace_problem", lambda p: "shared" if Path(p) == folder else None
    )
    assert "shared" in (ssh_offer.default_installed_problem() or "")
    monkeypatch.setattr(
        winfiles, "replace_problem", lambda p: "shared" if Path(p) == file else None
    )
    assert "shared" in (ssh_offer.default_installed_problem() or "")
    monkeypatch.setattr(winfiles, "replace_problem", lambda p: None)
    monkeypatch.setattr(winfiles, "is_reparse", lambda p: Path(p) == file)
    assert "link" in (ssh_offer.default_installed_problem() or "")
    file.unlink()  # 파일이 없으면 읽을 것도 없다
    assert ssh_offer.default_installed_problem() is None
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert ssh_offer.default_installed_problem() is None


@pytest.mark.parametrize("record_pair", ["other", "mine"])
def test_wm114_f1_a_re_paired_main_gets_its_own_offer_not_the_old_silence(box, record_pair):
    fetched(box)  # 옛 짝 A 가 키를 받았다
    again = second_offer(box)  # 같은 컴퓨터를 다시 짝지었다 — 짝 B
    box.installed = installed_with(
        again.pair_id if record_pair == "mine" else box.pair_id,
        PUB_FP,
        T0 + timedelta(days=29),
    )
    box.now += timedelta(minutes=5)
    again.prepare()
    assert box.verdicts() == [("not_prepared", "admin_keys_need_elevation")]
    assert box.wanted == [1]
    assert ssh_offer.read_state(box.data)["pair_id"] == again.pair_id


def test_wm114_f1_the_installer_gets_the_pair_id_with_the_key(box):
    box.admin = True
    key = box.offer.fetch_main_key()
    assert key is not None and getattr(key, "pair_id", None) == box.pair_id


def test_wm114_f2_a_local_reason_with_a_valid_record_tells_the_main_nothing(box):
    fetched(box)
    box.installed = installed_with(box.pair_id, PUB_FP, T0 + timedelta(days=29))
    box.offer.prepare()
    assert ssh_offer.read_state(box.data)["state"] == "admin_installed"
    box.banner_ok = False
    box.now += timedelta(hours=2)
    box.offer.periodic()
    assert box.posts == [] and box.wanted == []
    st = ssh_offer.read_state(box.data)
    assert (st["state"], st["why"], st["fingerprint"]) == ("admin_installed", "sshd_off", PUB_FP)
    row = doctor.ssh_worker_requirement(
        paired_cfg(box), windows=True, installed=box.installed, now=box.now
    )
    assert "sshd_off" in row["detail"] and not row["detail"].startswith("ok")
    assert row["detail"].startswith("info — ")
    box.banner_ok = True
    box.now += timedelta(hours=2)
    box.offer.periodic()
    assert box.posts == [] and box.wanted == []
    st = ssh_offer.read_state(box.data)
    assert (st["state"], st["why"], st["fingerprint"]) == ("admin_installed", None, PUB_FP)


def test_wm114_f3_between_the_fetch_and_the_install_nothing_is_sent_for_a_day(box):
    fetched(box)
    first = ssh_offer.read_state(box.data)
    assert first["state"] == "admin_pending"
    box.now += timedelta(hours=2)
    box.offer.periodic()
    assert box.posts == [] and box.wanted == []
    assert ssh_offer.read_state(box.data) == first  # 기다리는 동안 상태 파일은 그대로다
    box.now = T0 + GRACE - timedelta(minutes=1)
    box.offer.prepare()
    assert box.posts == [] and box.wanted == []


def test_wm114_f3_after_a_day_the_old_behaviour_comes_back_and_the_key_is_remembered(box):
    fetched(box)
    box.now = T0 + GRACE
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "admin_keys_need_elevation")]
    assert box.wanted == [1]
    st = ssh_offer.read_state(box.data)
    assert st["state"] == "not_prepared" and "fingerprint" not in st
    assert st["last_fingerprint"] == PUB_FP  # doctor 가 같은 키인지 가리는 데만 쓴다


def test_wm114_f3_a_record_that_arrives_in_the_grace_makes_it_installed(box):
    fetched(box)
    box.now += timedelta(hours=3)
    box.installed = installed_with(box.pair_id, PUB_FP, box.now + timedelta(days=29))
    box.offer.prepare()
    assert box.posts == []
    assert ssh_offer.read_state(box.data)["state"] == "admin_installed"


def test_wm114_f6_the_elevated_fetch_makes_every_file_and_folder_with_the_users_own_sid(
    box, tmp_path, monkeypatch
):
    user = "S-1-5-21-1111-2222-3333-1001"
    made: list[tuple[Path, str]] = []

    def make_folder(path, sddl):
        made.append((Path(path), sddl))
        Path(path).mkdir()

    def create_file(path, sddl):
        made.append((Path(path), sddl))
        return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "user_sid", lambda: user)
    monkeypatch.setattr(winapi, "make_folder", make_folder)
    monkeypatch.setattr(winapi, "create_file", create_file)
    monkeypatch.setattr(winfiles, "replace", lambda src, dst, **kw: os.replace(src, dst))
    # 승격된 프로세스는 새로 만드는 것의 소유자가 Administrators 가 될 수 있다 — 폴더가 아직
    # 없으면 부모까지 직접 만들지 않고 모두 사용자 SID 를 소유자로 적어 만든다
    box.offer.data_path = tmp_path / "fresh" / "rcm" / "data"
    box.offer.ssh_authorized_keys = str(box.ak)
    box.admin = True
    assert box.offer.fetch_main_key() is not None
    names = [p.name for p, _ in made]
    assert names[:4] == ["fresh", "rcm", "data", "ssh"]
    assert any(n.startswith(".state.json.") for n in names)
    assert all(s.startswith(f"O:{user}D:P") for _, s in made), made
    assert (box.offer.data_path / "ssh" / "state.json").is_file()


@pytest.mark.skipif(sys.platform != "win32", reason="reads the real owner of real files")
def test_wm114_f6_a_state_file_written_here_is_owned_by_this_account(tmp_path):
    data = tmp_path / "fresh" / "rcm"
    ssh_offer.write_state(data, {"v": 1, "pair_id": "x"})
    state = ssh_offer.state_path(data)
    # 승격된 터미널에서 돌리면 부모 폴더가 Administrators 소유가 되어 여기서 어긋난다(F6)
    for path in (state, state.parent, data, data.parent):
        assert winfiles.owned_by_me(path), path
    assert winfiles.private_problem(state) is None


def test_wm114_n1_the_address_given_to_the_installer_has_no_user_info(box):
    box.admin = True
    box.offer.server = "http://alice:secret@main.local:8787"
    key = box.offer.fetch_main_key()
    assert key is not None
    assert key.server == "http://***@main.local:8787"
    assert "secret" not in repr(key) and "alice" not in repr(key)


def test_wm114_n4_a_root_that_does_not_exist_stops_with_file_not_found(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)

    class Nowhere(type(Path())):  # 어느 드라이브도 없다
        def exists(self) -> bool:
            return False

    monkeypatch.setattr(sf, "Path", Nowhere)
    with pytest.raises(FileNotFoundError):
        sf.make_folder(tmp_path / "a" / "b")


def test_wm114_f8_without_the_main_address_there_is_no_key_to_show(box):
    box.admin = True
    box.offer.server = ""
    assert box.offer.fetch_main_key() is None
    assert box.posts == [] and ssh_offer.read_state(box.data) is None


class Recorder:
    made: list[dict[str, Any]] = []

    def __init__(self, **kw: Any):
        Recorder.made.append(kw)

    def start(self) -> None:
        pass

    def periodic(self) -> None:
        pass


def test_wm114_f8_the_worker_passes_the_main_address_to_the_offer(box, monkeypatch):
    from remote_ci_monitor import remote_worker

    Recorder.made = []
    monkeypatch.setattr(ssh_offer, "SshOffer", Recorder)
    cfg = SimpleNamespace(
        pair_secret=cp.format_pair_secret(box.pair_id, box.k),
        pair_id=box.pair_id,
        data_path=box.data,
        ssh_port=22,
        ssh_authorized_keys="",
        server="http://configured.example",
    )
    me = SimpleNamespace(
        ssh=None,
        config=cfg,
        name="build-01",
        client=SimpleNamespace(server="http://main.local:8787", _post=lambda *a: {}),
        _last_contact=None,
        heartbeat_seconds=30,
        log=lambda line: None,
        ssh_env=None,
    )
    remote_worker.RemoteWorker.ssh_start(me)  # type: ignore[arg-type]
    assert Recorder.made[0].get("server") == "http://main.local:8787"


def test_wm114_f8_the_helper_passes_the_main_address_to_the_offer(box, monkeypatch):
    from remote_ci_monitor import worker_helper

    Recorder.made = []
    monkeypatch.setattr(ssh_offer, "SshOffer", Recorder)
    cfg = SimpleNamespace(
        pair_secret=cp.format_pair_secret(box.pair_id, box.k),
        pair_id=box.pair_id,
        data_path=box.data,
        ssh_port=22,
        ssh_authorized_keys="",
        server="http://configured.example",
        name="build-01",
    )
    out: list[dict[str, Any]] = []
    start = {"v": 1, "kind": "ssh", "server": "http://main.local:8787", "name": "build-01"}
    worker_helper._ssh(out.append, cfg, start, env=box.env, post=lambda body: {})
    assert Recorder.made[0].get("server") == "http://main.local:8787"


def test_wm114_the_default_installed_record_is_read_from_programdata(tmp_path, monkeypatch):
    folder = tmp_path / "PD" / "rcm"
    folder.mkdir(parents=True)
    (folder / "installed.json").write_text(json.dumps({"v": 1, "ssh": {}}), encoding="utf-8")
    monkeypatch.setenv("ProgramData", str(tmp_path / "PD"))
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    assert ssh_offer.default_installed() == {"v": 1, "ssh": {}}
    (folder / "installed.json").write_text("not json", encoding="utf-8")
    assert ssh_offer.default_installed() == {}


def test_wm168_the_doctor_row_knows_the_two_administrator_states(box):
    fetched(box)
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed={}, now=T0)
    assert row["detail"].startswith("waiting")
    assert "run the Windows installer again" in row["detail"]
    box.installed = installed_with(box.pair_id, PUB_FP, T0 + timedelta(days=29))
    box.offer.prepare()
    row = doctor.ssh_worker_requirement(
        paired_cfg(box), windows=True, installed=box.installed, now=T0
    )
    # 설치기의 기록이 말하는 것이지 이 워커가 확인한 것이 아니다 — `ok` 로 시작하지 않는다(N2)
    assert row["detail"].startswith("info — per the installer's record (installed.json)")
    assert "the administrator key file holds rcm's key" in row["detail"]
    assert "2027-01-14" in row["detail"]


def test_wm114_without_sshd_an_administrator_is_told_sshd_off_first(box):
    box.admin, box.banner_ok = True, False
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "sshd_off")]
    assert box.wanted == []


def test_wm114_the_default_mark_is_an_empty_file_in_the_state_folder(tmp_path, monkeypatch):
    state = tmp_path / "state"
    monkeypatch.setattr(paths, "state_dir", lambda **kw: state)
    ssh_offer.default_mark_admin_wanted()
    ssh_offer.default_mark_admin_wanted()
    assert (state / ssh_offer.ADMIN_WANTED).read_bytes() == b""
    assert ssh_offer.ADMIN_WANTED == "ssh-admin-wanted"


def test_wm35_the_install_output_word_for_a_windows_without_sshd_is_sshd_off():
    from remote_ci_monitor import sshd_setup

    facts = sshd_setup.SshdFacts(platform="win32", user="b", main_name="m", main_addr="")
    assert sshd_setup.plan(facts) == []  # 이 순수 계획은 Windows 단계를 내지 않는다(PR9 의 몫)
    assert sshd_setup.reason(facts) == "sshd_off"
    assert (
        sshd_setup.reason(
            sshd_setup.SshdFacts(platform="plan9", user="b", main_name="m", main_addr="")
        )
        is None
    )


# ── 어휘 · 유선 ───────────────────────────────────────────────────────────────


def test_wm114_the_two_new_words_are_in_the_closed_set_and_windows_is_still_taken():
    for why in ("admin_keys_need_elevation", "keys_file_shared", "windows", "sshd_off"):
        assert why in sf.WHY_FROM_SUB
    body = {"v": 1, "state": "not_prepared", "nonce": "a" * 64, "mac": "b" * 64}
    assert sf.check_offer({**body, "why": "keys_file_shared"}) is None
    assert sf.check_offer({**body, "why": "admin_keys_need_elevation"}) is None
    assert sf.check_offer({**body, "why": "made_up"}) == "why is not a known word"


# ── Windows 에서 파일을 쓰는 길(F30) ──────────────────────────────────────────


def fake_windows_files(monkeypatch) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []

    def write_private(path, data, **kw):
        calls.append(("write", str(path)))
        Path(path).write_bytes(data)

    def make_private_folder(path):
        calls.append(("folder", str(path)))
        Path(path).mkdir()

    def no_fchmod(*a):
        raise AssertionError("os.fchmod does not exist on Windows")

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winfiles, "write_private", write_private)
    monkeypatch.setattr(winfiles, "make_private_folder", make_private_folder)
    monkeypatch.setattr(os, "fchmod", no_fchmod, raising=False)
    return calls


def test_wm91_on_windows_a_key_file_is_written_by_write_private_not_fchmod(tmp_path, monkeypatch):
    calls = fake_windows_files(monkeypatch)
    target = tmp_path / "home" / ".ssh" / "authorized_keys"
    target.parent.parent.mkdir()
    sf.atomic_write(target, b"line\r\n")
    assert target.read_bytes() == b"line\r\n"
    assert calls == [("folder", str(target.parent)), ("write", str(target))]
    sf.atomic_write(target, b"two\n")  # 있는 파일 · 있는 폴더는 폴더를 다시 만들지 않는다
    assert calls[2:] == [("write", str(target))]


def test_wm91_on_posix_the_folder_helper_is_the_old_mkdir(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    sf.make_folder(tmp_path / "a" / "b")
    assert (tmp_path / "a" / "b").is_dir()
    if sys.platform != "win32":
        assert (tmp_path / "a" / "b").stat().st_mode & 0o777 == 0o700


def test_wm32_the_main_makes_its_key_pair_through_private_files_on_windows(tmp_path, monkeypatch):
    # WM32 의 단위 짝: 메인 쪽 키 쌍은 `ssh-keygen` 이 만들고 rcm 이 비공개 파일로 다시 쓴다
    from remote_ci_monitor import device_ssh

    calls = fake_windows_files(monkeypatch)
    private = "-----BEGIN OPENSSH PRIVATE KEY-----\r\nxx\r\n-----END OPENSSH PRIVATE KEY-----\r\n"

    def keygen(path: Path) -> None:
        Path(path).write_text(private, newline="")
        Path(f"{path}.pub").write_text(PUB + "\n")

    monkeypatch.setattr(device_ssh, "run_keygen", keygen)
    root = tmp_path / "ssh"
    dev = device_ssh.DeviceSsh(
        data_dir=lambda: tmp_path,
        enabled=lambda: True,
        pair_key=lambda: b"k" * 32,
        tokens=lambda: [],
        now=lambda: T0,
        log=lambda m: None,
    )
    (root / "keys").mkdir(parents=True)
    assert dev._make_key("build-01") == PUB
    keys = root / "keys"
    assert (keys / "build-01").read_bytes() == private.encode()
    assert (keys / "build-01.pub").read_text() == PUB + "\n"
    assert ("write", str(keys / "build-01")) in calls
    assert sorted(p.name for p in keys.iterdir()) == ["build-01", "build-01.pub"]


# ── WM33 Include 묶음의 경로 ──────────────────────────────────────────────────

SPACED = "C:\\Users\\First Last\\AppData\\Local\\rcm\\data"


def test_wm33_on_windows_the_include_path_is_quoted_with_forward_slashes(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    text = sf.bundle_add("Host other\n", SPACED)
    assert 'Include "C:/Users/First Last/AppData/Local/rcm/data/ssh/config"' in text
    assert "\\" not in text.split("Host other")[0]
    assert sf.bundle_has(text, SPACED)
    assert sf.bundle_remove(text, SPACED) == "Host other\n"


def test_wm33_on_windows_the_managed_block_names_files_with_forward_slashes(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    entry = sf.Entry(
        "w1", "2026-12-16T00:00:00Z", "10.0.0.5", "builder", 22, ["rcm-w1"], [HOST_KEY],
        SPACED + "\\ssh\\keys\\w1",
    )  # fmt: skip
    text = sf.managed_config([entry], SPACED)
    assert 'IdentityFile "C:/Users/First Last/AppData/Local/rcm/data/ssh/keys/w1"' in text
    assert 'UserKnownHostsFile "C:/Users/First Last/AppData/Local/rcm/data/ssh/known_hosts"' in text
    assert "\\" not in text


def test_wm33_on_posix_the_paths_stay_as_they_were(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert sf.bundle_add("", "/home/a/.local/share/rcm") == (
        "# >>> rcm /home/a/.local/share/rcm >>>\n"
        'Include "/home/a/.local/share/rcm/ssh/config"\n'
        "# <<< rcm /home/a/.local/share/rcm <<<\n"
    )
    assert sf.fwd("a\\b") == "a\\b"


WINDOWS_SSH = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "OpenSSH" / "ssh.exe"


@pytest.mark.skipif(
    sys.platform != "win32" or not WINDOWS_SSH.exists(), reason="needs Windows OpenSSH's ssh.exe"
)
def test_wm33_ssh_g_reads_the_managed_file_through_a_path_with_a_space(tmp_path):
    data = tmp_path / "First Last" / "data"
    (data / "ssh").mkdir(parents=True)
    entry = sf.Entry(
        "w1", "2026-12-16T00:00:00Z", "10.0.0.5", "builder", 2222, ["rcm-w1"], [HOST_KEY],
        str(data / "ssh" / "keys" / "w1"),
    )  # fmt: skip
    # ssh.exe 는 설정 파일의 접근 목록도 본다 — 진짜 비공개 파일 길로 쓴다
    sf.atomic_write(data / "ssh" / "config", sf.managed_config([entry], data).encode())
    user_config = tmp_path / "config"
    sf.atomic_write(user_config, sf.bundle_add("", data).encode())
    out = subprocess.run(
        [str(WINDOWS_SSH), "-F", str(user_config), "-G", "rcm-w1"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.lower()
    assert "hostname 10.0.0.5" in out and "port 2222" in out and "user builder" in out


# ── doctor 의 ssh 줄 ──────────────────────────────────────────────────────────


def paired_cfg(box: Box) -> Any:
    return SimpleNamespace(
        data_path=box.data,
        pair_secret=cp.format_pair_secret(box.pair_id, box.k),
        server="http://main.local:8787",
    )


def installed_doc(expires: datetime, fingerprint: str = PUB_FP) -> dict[str, Any]:
    return installed_with("a" * 32, fingerprint, expires)


def test_wm35_the_doctor_row_says_the_same_word_and_the_windows_way_to_fix_it(box):
    box.banner_ok = False
    box.offer.prepare()
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed={}, now=T0)
    assert row["detail"].startswith("not prepared (sshd_off)")
    assert "Windows installer" in row["detail"] and "install line" not in row["detail"]
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=False)
    assert row["detail"].endswith("(asks for the administrator password once)")


def test_wm35_an_old_windows_word_in_the_state_reads_as_sshd_off(box):
    ssh_offer.write_state(
        box.data,
        {"v": 1, "pair_id": box.pair_id, "state": "not_prepared", "why": "windows", "at": "x"},
    )
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed={}, now=T0)
    assert row["detail"].startswith("not prepared (sshd_off)")


def test_wm114_the_doctor_row_shows_the_command_to_run_again(box):
    box.admin = True
    box.offer.prepare()
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed={}, now=T0)
    assert row["detail"].startswith("not prepared (admin_keys_need_elevation)")
    assert "rcm setup --apply-ssh-key" in row["detail"] and "installer" in row["detail"]


def test_wm38_the_doctor_row_says_which_file_others_can_write(box):
    box.put_ak(OTHER_CRLF)
    box.acl_answer = "x"
    box.offer.prepare()
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed={}, now=T0)
    assert row["detail"].startswith("not prepared (keys_file_shared)")
    assert "authorized_keys" in row["detail"]


def test_wm168_seven_days_before_the_expiry_the_row_says_run_the_installer_again(box):
    fetched(box)
    soon = installed_doc(T0 + timedelta(days=6, hours=23))
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=soon, now=T0)
    assert "the administrator key expires" in row["detail"]
    assert "run the Windows installer again to put in a new one" in row["detail"]
    far = installed_doc(T0 + timedelta(days=8))
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=far, now=T0)
    assert "expires" not in row["detail"]


def test_wm168_after_the_expiry_the_row_says_it_closed(box):
    fetched(box)
    past_grace(box)
    box.installed = installed_with(box.pair_id, PUB_FP, box.now - timedelta(minutes=1))
    box.offer.prepare()  # 하루가 지났다 — not_prepared 를 보내고 지문은 last_fingerprint 로 남는다
    assert box.verdicts() == [("not_prepared", "admin_keys_need_elevation")]
    row = doctor.ssh_worker_requirement(
        paired_cfg(box), windows=True, installed=box.installed, now=box.now
    )
    assert "the administrator key has expired, so SSH is closed" in row["detail"]
    assert "run the Windows installer again" in row["detail"]


def test_wm168_f4_a_standard_account_gets_no_administrator_key_note(box):
    box.offer.prepare()
    assert ssh_offer.read_state(box.data)["state"] == "prepared"
    soon = installed_doc(T0 + timedelta(days=3))
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=soon, now=T0)
    assert "administrator key" not in row["detail"]
    gone = installed_doc(T0 - timedelta(days=3))
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=gone, now=T0)
    assert "administrator key" not in row["detail"]


def test_wm168_f4_the_note_is_for_the_key_this_worker_holds_only(box):
    fetched(box)
    other = installed_doc(T0 + timedelta(days=3), fingerprint="SHA256:another")
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=other, now=T0)
    assert "administrator key" not in row["detail"]
    same = installed_doc(T0 + timedelta(days=3))
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=same, now=T0)
    assert "the administrator key expires" in row["detail"]


def test_wm168_f4_a_not_prepared_row_for_another_reason_has_no_note(box):
    fetched(box)
    past_grace(box)
    box.installed = installed_with(box.pair_id, PUB_FP, box.now - timedelta(minutes=1))
    box.offer.prepare()
    box.banner_ok = False
    box.now += timedelta(hours=2)
    box.offer.prepare()
    st = ssh_offer.read_state(box.data)
    assert (st["state"], st["why"]) == ("not_prepared", "sshd_off")
    row = doctor.ssh_worker_requirement(
        paired_cfg(box), windows=True, installed=box.installed, now=box.now
    )
    assert row["detail"].startswith("not prepared (sshd_off)")
    assert "administrator key" not in row["detail"]


def test_wm157_after_leaving_the_row_says_the_admin_line_goes_at_the_next_elevated_run(tmp_path):
    cfg = SimpleNamespace(data_path=tmp_path, pair_secret="", server="")
    doc = installed_doc(T0 + timedelta(days=20))
    row = doctor.ssh_worker_requirement(cfg, windows=True, installed=doc, now=T0, admin_wanted=True)
    assert "removed the next time the installer runs elevated" in row["detail"]
    assert "closes by itself" in row["detail"]
    row = doctor.ssh_worker_requirement(
        cfg, windows=True, installed=doc, now=T0, admin_wanted=False
    )
    assert row["detail"] == "—"


def test_wm168_a_garbled_installed_file_adds_nothing(box):
    fetched(box)
    for junk in (
        {"ssh": "x"},
        {"ssh": {"admin_key": []}},
        {"ssh": {"admin_key": {"expires_at": 5}}},
    ):
        row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=junk, now=T0)
        assert "expire" not in row["detail"]


def test_wm168_the_installed_file_is_read_from_programdata(tmp_path, monkeypatch):
    folder = tmp_path / "PD" / "rcm"
    folder.mkdir(parents=True)
    (folder / "installed.json").write_text(json.dumps({"v": 1}), encoding="utf-8")
    monkeypatch.setenv("ProgramData", str(tmp_path / "PD"))
    assert doctor.read_installed(windows=True) == {"v": 1}
    assert doctor.read_installed(windows=False) == {}
