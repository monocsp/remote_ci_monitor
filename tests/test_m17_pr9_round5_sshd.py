"""M17 PR9b — 검증 2라운드 고침(P2-5): sshd 는 키 전용 정책이 놓인 뒤에야 처음 뜬다(R6,
HIGH-17). 진짜 `win_sshd.run` 위에서 PR9 의 sshd 가짜 세계가 부른 일을 차례로 적는다."""

# ruff: noqa: F811

from __future__ import annotations

from m17_pr9_support import SshdWorld
from remote_ci_monitor import win_sshd


class Rec:
    def __init__(self) -> None:
        self.doc: dict | None = None

    def get(self):
        return self.doc

    def put(self, doc) -> None:
        self.doc = doc


def run(world: SshdWorld) -> win_sshd.Result:
    rec = Rec()
    return win_sshd.run(world, win_sshd.Record(rec.get, rec.put), "fm_")


def test_r3_high_17_sshd_is_not_started_before_the_key_only_policy_is_verified_wm179():
    world = SshdWorld()
    res = run(world)
    assert res.ok, res.lines
    starts = [i for i, c in enumerate(world.calls) if c in ("service_start", "service_restart")]
    assert starts and min(starts) > world.calls.index("effective")  # 정책 확인이 첫 시작보다 앞이다
    assert world.calls.index("write:rcm.conf") < min(starts)


def test_r3_high_17_the_host_keys_are_made_before_sshd_t_needs_them_wm179():
    world = SshdWorld()
    assert run(world).ok
    assert world.calls.index("host_keys") < world.calls.index("effective")


def test_r3_high_17_the_default_settings_file_is_put_in_place_without_starting_sshd_wm179():
    world = SshdWorld()
    world.start_makes_config = False  # 서비스를 띄워도 설정이 생기지 않는다 — 우리가 복사해야 한다
    res = run(world)
    assert res.ok, res.lines
    assert world.files["sshd_config"].startswith(b"Include rcm.conf")


def test_r3_high_17_a_missing_firewall_rule_is_a_failure_and_sshd_stays_stopped_wm179():
    world = SshdWorld()
    world.rule = False
    res = run(world)
    assert not res.ok
    assert "service_start" not in world.calls and "service_restart" not in world.calls
    assert "service_auto" not in world.calls
    assert any("OpenSSH-Server-In-TCP" in line for line in res.lines)


def test_r3_high_17_a_failed_policy_check_never_started_sshd_wm179():
    world = SshdWorld()
    world.effective_map["passwordauthentication"] = "yes"
    res = run(world)
    assert not res.ok
    assert "service_start" not in world.calls and "service_restart" not in world.calls


# ── 진짜 어댑터: 호스트 키는 시스템 OpenSSH 의 `ssh-keygen -A` 로, 서비스 없이 ────────

from test_m17_pr9_round4_sshd import Records, pc  # noqa: E402, F401


def test_r3_high_17_the_real_adapter_makes_host_keys_with_the_system_program_wm179(pc):
    win_sshd.run(pc.sshd, Records().record, "me")
    call = next(c for c in pc.ran if c["argv"][1:2] == ["-A"])
    assert call["argv"][0] == str(pc.system / "OpenSSH" / "ssh-keygen.exe")
    assert call["env"] == {"PATH": str(pc.system)}
    kinds = pc.boundary.kinds()
    assert "Start-Service" not in kinds  # 서비스는 정책이 확인된 뒤에야 처음 뜬다
