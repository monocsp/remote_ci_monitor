"""M17 PR9b 4라운드 G1 — sshd 설치 길의 어댑터 시험(P-e).

`win_sshd.run` · `win_sshd.remove` 가 진짜 `win_real.Sshd` 어댑터 — 진짜 파일 읽기 · 쓰기, 진짜
PowerShell 글, 진짜 `sshd -T` 명령 줄 — 위에서 돈다. 가짜인 것은 운영체제 가장자리뿐이다:
PowerShell 을 부르는 `_ps`(받은 글을 읽고 서비스 · 방화벽 · 기능의 상태를 흉내 낸다),
`subprocess.run`(sshd.exe), 파일을 처음부터 최종 접근 목록으로 만드는 `winapi.create_file`.
"""

from __future__ import annotations

import os
import re
from types import SimpleNamespace

import pytest

from remote_ci_monitor import win_real, win_sshd

KEY_ONLY = "passwordauthentication no\nkbdinteractiveauthentication no\npubkeyauthentication yes\n"
PASSWORDS = (
    "passwordauthentication yes\nkbdinteractiveauthentication no\npubkeyauthentication yes\n"
)


class Boundary:
    """PowerShell 이 하는 일 — 글을 읽고 상태를 바꾼다. 부른 글은 차례대로 `scripts` 에 남는다."""

    def __init__(self, folder, system, *, feature="NotPresent", rule="Any") -> None:
        self.folder, self.system = folder, system
        self.state = feature
        self.rule_profile: str | None = rule  # None: 규칙이 없다
        self.scripts: list[str] = []
        self.started_makes_config = True
        self.narrow_works = True
        self.service_fails_on: str | None = None

    def kinds(self) -> list[str]:
        """부른 일의 이름만 — 순서를 견주는 시험이 읽는다."""
        names = []
        for text in self.scripts:
            for key in (
                "Get-WindowsCapability",
                "Add-WindowsCapability",
                "Remove-WindowsCapability",
                "Set-NetFirewallRule",
                "Start-Service",
                "Stop-Service",
                "Restart-Service",
                "Set-Service",
            ):
                if key in text:
                    names.append(key)
                    break
            else:
                if "[string]$r.Profile" in text:
                    names.append("firewall-read")
        return names

    def _ps(self, script: str) -> str:
        self.scripts.append(script)
        if self.service_fails_on and self.service_fails_on in script:
            raise OSError(f"{self.service_fails_on} failed")
        if "Get-WindowsCapability" in script:
            return self.state
        if "Add-WindowsCapability" in script:
            self.state = "Installed"
            default = self.system / "OpenSSH" / "sshd_config_default"
            default.parent.mkdir(parents=True, exist_ok=True)
            default.write_bytes(b"# default\r\nPort 22\r\nMatch Group x\r\n  X11Forwarding no\r\n")
            return ""
        if "Remove-WindowsCapability" in script:
            self.state = "NotPresent"
            return ""
        if "Set-NetFirewallRule" in script:
            if self.rule_profile is None:
                return ""
            if self.narrow_works:
                self.rule_profile = "Private, Domain"
            return "yes\n"
        if "[string]$r.Profile" in script:
            return "" if self.rule_profile is None else self.rule_profile
        if "Start-Service" in script and self.started_makes_config:
            config = self.folder / "sshd_config"
            if not config.exists():
                config.write_bytes((self.system / "OpenSSH" / "sshd_config_default").read_bytes())
        return ""


class Records:
    def __init__(self, value=None) -> None:
        self.value = value
        self.record = win_sshd.Record(self.get, self.put)

    def get(self):
        return self.value

    def put(self, value) -> None:
        self.value = value


@pytest.fixture
def pc(tmp_path, monkeypatch):
    folder = tmp_path / "ProgramData" / "ssh"
    folder.mkdir(parents=True)
    system = tmp_path / "Windows" / "System32"
    system.mkdir(parents=True)
    monkeypatch.setattr(win_real, "ssh_folder", lambda: folder)
    # 폴더는 믿을 만한 소유자 · 접근 목록이다(P2-6: 쓰기 전에 폴더를 본다)
    trusted = "O:BAD:PAI(A;;FA;;;SY)(A;;FA;;;BA)"
    monkeypatch.setattr(win_real.winapi, "read_sddl", lambda path: trusted, raising=False)
    monkeypatch.setattr(win_real.winapi, "system_folder", lambda: str(system))
    monkeypatch.setattr(win_real.winapi, "clean_environment", lambda: {"PATH": str(system)})
    made: list[str] = []

    def create_file(path, sddl):  # 처음부터 최종 접근 목록으로 만든다 — 어느 목록이었는지 남긴다
        made.append(sddl)
        return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)

    monkeypatch.setattr(win_real.winapi, "create_file", create_file, raising=False)
    ran: list[dict] = []
    answers = {"out": KEY_ONLY, "code": 0}

    def run(argv, **kw):
        ran.append({"argv": argv, **kw})
        return SimpleNamespace(returncode=answers["code"], stdout=answers["out"].encode())

    monkeypatch.setattr(win_real.subprocess, "run", run)
    boundary = Boundary(folder, system)
    sshd = win_real.Sshd(boundary)
    return SimpleNamespace(
        folder=folder,
        system=system,
        boundary=boundary,
        sshd=sshd,
        made=made,
        ran=ran,
        answers=answers,
    )


def test_r4_g1_a_new_sshd_is_narrowed_then_started_then_key_only_then_automatic_wm179(pc):
    records = Records()
    res = win_sshd.run(pc.sshd, records.record, "me")
    assert res.ok and res.wrote, res.lines
    kinds = pc.boundary.kinds()
    # 규칙을 좁히는 것이 어떤 시작보다 먼저이고 설정을 놓은 뒤에야 처음 뜬다(R6, P2-5)
    assert "Start-Service" not in kinds and "Stop-Service" not in kinds
    assert kinds.index("Set-NetFirewallRule") < kinds.index("Restart-Service")
    assert kinds.index("Restart-Service") < kinds.index("Set-Service")
    assert records.value == {"state": "installed", "before": "absent"}
    # 진짜 파일: Include 는 전역 구역(첫 Match 앞)에 있고 줄바꿈은 파일의 것(CRLF)이다
    config = (pc.folder / "sshd_config").read_bytes().decode()
    assert config.startswith("Include rcm.conf\r\n")
    assert config.index("Include rcm.conf") < config.index("Match Group")
    assert (pc.folder / "rcm.conf").read_text() == win_sshd.CONF_TEXT
    assert pc.made and pc.made[0].startswith("O:BA")  # rcm.conf 는 처음부터 최종 접근 목록이다


def test_r4_g1_sshd_t_runs_the_system_program_with_a_clean_environment_wm179(pc):
    win_sshd.run(pc.sshd, Records().record, "me")
    call = next(c for c in pc.ran if c["argv"][1:2] == ["-T"])
    assert call["argv"][0] == str(pc.system / "OpenSSH" / "sshd.exe")
    assert call["argv"][1:3] == ["-T", "-C"] and "user=me" in call["argv"][3]
    assert call["env"] == {"PATH": str(pc.system)}  # 이 창의 환경을 물려주지 않는다


def test_r4_g1_a_policy_that_still_takes_passwords_is_put_back_and_never_automatic_wm179(pc):
    pc.answers["out"] = PASSWORDS
    records = Records()
    res = win_sshd.run(pc.sshd, records.record, "me")
    assert res.ok is False and not res.wrote
    kinds = pc.boundary.kinds()
    assert "Set-Service" not in kinds and "Restart-Service" not in kinds
    assert kinds[-1] == "Stop-Service"
    assert not (pc.folder / "rcm.conf").exists()
    assert b"Include rcm.conf" not in (pc.folder / "sshd_config").read_bytes()  # 처음 모습 그대로
    assert records.value != {"state": "installed", "before": "absent"}


def test_r4_g1_an_sshd_that_cannot_be_asked_what_it_takes_is_not_started_for_good_wm179(pc):
    pc.answers["code"] = 255  # `sshd -T` 가 실패한다 — 오류 길이다(OSError)
    res = win_sshd.run(pc.sshd, Records().record, "me")
    assert res.ok is False
    kinds = pc.boundary.kinds()
    assert "Set-Service" not in kinds and kinds[-1] == "Stop-Service"
    assert not (pc.folder / "rcm.conf").exists()


def test_r4_g1_a_rule_that_stays_open_to_every_network_stops_before_sshd_starts_wm179(pc):
    pc.boundary.narrow_works = False
    res = win_sshd.run(pc.sshd, Records().record, "me")
    assert res.ok is False
    kinds = pc.boundary.kinds()
    assert "Start-Service" not in kinds
    assert not (pc.folder / "sshd_config").exists() and not (pc.folder / "rcm.conf").exists()
    assert any("not limited to Private and Domain" in line for line in res.lines)


def test_r4_g1_an_sshd_a_person_installed_gets_no_file_and_no_service_command_wm156(pc):
    pc.boundary.state = "Installed"
    (pc.folder / "sshd_config").write_bytes(b"Port 2222\r\n")
    res = win_sshd.run(pc.sshd, Records().record, "me")
    assert res.foreign and not res.wrote
    assert (pc.folder / "sshd_config").read_bytes() == b"Port 2222\r\n"
    assert not (pc.folder / "rcm.conf").exists()
    assert pc.boundary.kinds() == ["Get-WindowsCapability"]


def test_r4_g1_an_error_while_starting_stops_the_service_and_restores_the_files_wm179(pc):
    pc.boundary.service_fails_on = "Restart-Service"
    res = win_sshd.run(pc.sshd, Records().record, "me")
    assert res.ok is False
    assert not (pc.folder / "rcm.conf").exists()
    assert b"Include rcm.conf" not in (pc.folder / "sshd_config").read_bytes()
    assert pc.boundary.kinds()[-1] == "Stop-Service"


def test_r4_g1_uninstall_stops_sshd_before_it_takes_the_policy_out_wm100(pc):
    records = Records()
    assert win_sshd.run(pc.sshd, records.record, "me").ok
    pc.boundary.scripts.clear()
    res = win_sshd.remove(pc.sshd, records.record)
    assert res.removed, res.lines
    kinds = pc.boundary.kinds()
    assert kinds == ["Stop-Service", "Remove-WindowsCapability"]
    assert not (pc.folder / "rcm.conf").exists()
    assert not re.search(rb"(?m)^Include rcm\.conf", (pc.folder / "sshd_config").read_bytes())


def test_r4_g1_a_conf_that_a_person_changed_survives_the_uninstall_wm100(pc):
    records = Records()
    assert win_sshd.run(pc.sshd, records.record, "me").ok
    (pc.folder / "rcm.conf").write_text("PasswordAuthentication yes\n")
    res = win_sshd.remove(pc.sshd, records.record)
    assert (pc.folder / "rcm.conf").read_text() == "PasswordAuthentication yes\n"
    assert any("changed since rcm wrote it" in line for line in res.lines)
