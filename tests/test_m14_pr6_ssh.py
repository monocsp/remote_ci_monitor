"""M14 PR6 — Windows 에서 SSH 양쪽(docs/m14-workplan.md §4.4, 결정 722 · 739).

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


def test_wm91_a_readable_host_key_folder_needs_no_keyscan_and_none_at_all_is_not_prepared(box):
    box.offer.prepare()
    assert not any(argv[0] == "ssh-keyscan" for argv in box.runs)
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


def installed_with(fingerprint: str, expires: datetime) -> dict[str, Any]:
    return {
        "v": 1,
        "ssh": {
            "admin_key": {
                "fingerprint": fingerprint,
                "inserted_at": (expires - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "expires_at": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        },
    }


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
    box.admin = True
    assert box.offer.fetch_main_key() is not None
    box.posts.clear()
    box.installed = installed_with(PUB_FP, T0 + timedelta(days=29))
    box.offer.prepare()
    assert (
        box.posts == [] and box.wanted == []
    )  # 메인의 키를 돌리지도 not_prepared 를 보내지도 않는다
    st = ssh_offer.read_state(box.data)
    assert (st["state"], st["fingerprint"]) == ("admin_installed", PUB_FP)
    box.now += timedelta(hours=2)
    box.offer.periodic()
    assert box.posts == [] and not box.ak.parent.exists()


@pytest.mark.parametrize("case", ["expired", "other_key", "no_record", "no_fetch"])
def test_wm114_otherwise_it_offers_not_prepared_and_leaves_the_mark(box, case):
    box.admin = True
    if case != "no_fetch":
        assert box.offer.fetch_main_key() is not None
        box.posts.clear()
    box.installed = {
        "expired": installed_with(PUB_FP, T0 - timedelta(minutes=1)),
        "other_key": installed_with("SHA256:other", T0 + timedelta(days=29)),
        "no_record": {"v": 1},
        "no_fetch": installed_with(PUB_FP, T0 + timedelta(days=29)),
    }[case]
    box.offer.prepare()
    assert box.verdicts() == [("not_prepared", "admin_keys_need_elevation")]
    assert box.wanted == [1] and not box.ak.parent.exists()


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
    box.admin = True
    assert box.offer.fetch_main_key() is not None
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed={}, now=T0)
    assert row["detail"].startswith("waiting")
    assert "run the Windows installer again" in row["detail"]
    box.installed = installed_with(PUB_FP, T0 + timedelta(days=29))
    box.offer.prepare()
    row = doctor.ssh_worker_requirement(
        paired_cfg(box), windows=True, installed=box.installed, now=T0
    )
    assert row["detail"].startswith("ok — the administrator key file holds rcm's key")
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


def installed_doc(expires: datetime) -> dict[str, Any]:
    return {
        "v": 1,
        "ssh": {
            "admin_key": {
                "fingerprint": "SHA256:abc",
                "added_at": (expires - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "expires_at": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        },
    }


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
    box.admin = True
    box.offer.prepare()
    soon = installed_doc(T0 + timedelta(days=6, hours=23))
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=soon, now=T0)
    assert "the administrator key expires" in row["detail"]
    assert "run the Windows installer again to put in a new one" in row["detail"]
    far = installed_doc(T0 + timedelta(days=8))
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=far, now=T0)
    assert "expires" not in row["detail"]


def test_wm168_after_the_expiry_the_row_says_it_closed(box):
    box.admin = True
    box.offer.prepare()
    gone = installed_doc(T0 - timedelta(minutes=1))
    row = doctor.ssh_worker_requirement(paired_cfg(box), windows=True, installed=gone, now=T0)
    assert "the administrator key has expired, so SSH is closed" in row["detail"]
    assert "run the Windows installer again" in row["detail"]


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
    box.admin = True
    box.offer.prepare()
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
