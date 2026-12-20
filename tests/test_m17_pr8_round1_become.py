# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 1라운드 — D1(대상 쪽): 준비하지 않은 Windows 컴퓨터는 승인 없이 메인이 될 수 없다고
미리 거절하고, 준비한 컴퓨터는 승인 없이 준비된 작업을 띄운다(B1 · B2).

옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient` 다(`test_m17_pr8_become`
와 같은 뼈대). 시간은 `srv.clock` 을 손으로 밀 뿐이고 진짜 기다림이 없다. 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import threading

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, install
from remote_ci_monitor.core import setup as core
from test_e2e_handover import Bed, install_retired_main, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401

LABEL = core.default_label("coordinator")


def refused_reason(bed) -> tuple[str, str]:
    last = bed.last()
    missing = last.get("missing") or []
    return last.get("code", ""), " ".join(f"{m.get('name')} {m.get('path')}" for m in missing)


# ── 대상 점검: 준비하지 않았으면 승인 없이는 못 하므로 먼저 거절한다 ──────────────────────


def test_d1_a_windows_target_with_no_prepared_port_is_refused_and_told_what_to_run(
    win_target, srv, tmp_path
):
    win_target.ports = []
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "refused"
    code, text = refused_reason(bed)
    assert code == become.CODE_NOT_PREPARED == "target_windows_not_prepared"
    assert "no firewall rule" in text and core.PREPARE_MAIN_COMMAND in text
    assert win_target.started == [] and not (bed.server_data / "rcm.sqlite3").exists()


def test_d1_a_record_that_cannot_be_read_is_not_read_as_prepared(win_target, srv, tmp_path):
    win_target.record_error = OSError("installed.json cannot be trusted")
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "refused"
    code, text = refused_reason(bed)
    assert code == become.CODE_NOT_PREPARED and "cannot be read" in text


def test_d1_a_prepared_task_that_is_missing_or_wrong_refuses_with_its_reason(
    win_target, srv, tmp_path
):
    win_target.problem = "no task com.remote-ci-monitor.server is registered"
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "refused"
    code, text = refused_reason(bed)
    assert code == become.CODE_NOT_PREPARED and "no task" in text and "--prepare main" in text
    assert win_target.started == []


def test_d1_the_port_is_chosen_among_the_prepared_ones_only(win_target, srv, tmp_path):
    win_target.ports = [9100, 9101]
    bed = windows_bed(tmp_path, srv, win_target)
    bed.deps.port_free = lambda port: port != 9100
    assert bed.run() == "committed"
    assert srv.row()["to_url"].endswith(":9101")  # 8787 은 비었어도 규칙이 없다 — 쓰지 않는다


def test_d1_when_every_prepared_port_is_in_use_it_is_refused_as_not_prepared(
    win_target, srv, tmp_path
):
    win_target.ports = [9100]
    bed = windows_bed(tmp_path, srv, win_target)
    bed.deps.port_free = lambda port: False
    assert bed.run() == "refused"
    assert refused_reason(bed)[0] == become.CODE_NOT_PREPARED


def test_d1_a_retired_main_whose_old_port_has_no_prepared_rule_is_refused(
    win_target, srv, tmp_path, fake_services
):
    bed = windows_bed(tmp_path, srv, win_target)
    install_retired_main(bed, fake_services, 9411)
    win_target.ports = [8787]  # 9411 의 규칙이 없다 — 옛 포트로만 다시 뜰 수 있다
    assert bed.run() == "refused"
    code, text = refused_reason(bed)
    assert code == become.CODE_NOT_PREPARED and "9411" in text


def test_d1_a_posix_target_is_not_asked_about_any_preparation(srv, tmp_path):
    bed = Bed(tmp_path, srv)
    bed.deps.prepared_ports = lambda: pytest.fail("a POSIX target read the Windows record")
    assert bed.run() == "committed"


# ── 서비스 단계: 승인 없이 준비된 작업만 띄운다(B1 · B2) ──────────────────────────────


def test_d1_the_services_step_starts_the_prepared_task_and_never_registers_removes_or_elevates(
    win_target, srv, tmp_path
):
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "committed"
    assert win_target.started == [(LABEL, "serve", bed.config_dir / "server.toml")]
    assert win_target.registered == [] and win_target.removed == [] and win_target.ended == []


def test_b1_a_rolled_back_windows_handover_stops_the_prepared_task_and_never_deletes_it(
    win_target, srv, tmp_path
):
    win_target.fail_start = True
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "rolled_back"
    assert win_target.ended == [LABEL]  # 이 교체가 시작을 시도했으니 멈춘다 — 지우지는 않는다
    assert win_target.removed == [] and win_target.registered == []


def test_b1_a_retired_main_is_started_again_after_the_rollback_and_its_task_survives(
    win_target, srv, tmp_path, fake_services
):
    bed = windows_bed(tmp_path, srv, win_target)
    install_retired_main(bed, fake_services, 9411)
    win_target.ports.append(9411)
    bed.deps.port_free = lambda port: port != 9411
    original = win_target.deps["start_task"]
    calls = []

    def fails_first(label, role, config):
        calls.append(label)
        if len(calls) == 1:
            raise install.ServiceError("the first start failed")
        original(label, role, config)

    bed.deps.start_task = fails_first
    assert bed.run() == "rolled_back"
    assert win_target.removed == []  # 있던 작업을 지우지 않는다(B1)
    assert calls == [LABEL, LABEL]  # 은퇴 모드의 옛 서버를 같은 작업으로 다시 올렸다
    assert win_target.started == [(LABEL, "serve", bed.config_dir / "server.toml")]


class Stall:
    """`start_task` 를 멈춰 세운다 — 풀어 줄 때까지 돌아오지 않는다. 시험이 끝나면 풀어 준다."""

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.entered = threading.Event()

    def __call__(self, label, role, config) -> None:
        self.entered.set()
        self.gate.wait(30)


@pytest.fixture
def stall():
    box = Stall()
    yield box
    box.gate.set()


def release_when_rolling_back(stall):
    """되돌림이 시작되면 막힌 호출을 풀어 준다 — 되돌림은 끝날 때까지 기다리므로 안 풀면 안 끝난다."""
    return lambda b: stall.gate.set() if any("rolling back" in m for m in b.logs) else None


def test_b2_a_stalled_service_step_is_rolled_back_when_the_bound_passes(
    win_target, srv, tmp_path, stall, monkeypatch
):
    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    bed = windows_bed(tmp_path, srv, win_target)
    bed.deps.start_task = stall
    bed.on_wait = release_when_rolling_back(stall)  # 되돌림이 막힌 호출을 기다린다(3라운드 X1)
    assert bed.run() == "rolled_back"  # 하트비트는 내내 살아 있었다 — 시간이 끊었다
    assert stall.entered.is_set() and win_target.ended == [LABEL]
    assert bed.last()["code"] == become.CODE_NOT_PENDING
    assert srv.marker() is None  # 옛 메인이 그대로 메인이다


def test_b2_a_stalled_service_step_can_be_stopped_and_resumes_at_the_same_step(
    win_target, srv, tmp_path, stall
):
    bed = windows_bed(tmp_path, srv, win_target)
    bed.deps.start_task = stall
    bed.stop_when = lambda: stall.entered.is_set()
    assert bed.run() == "stopped"
    assert bed.run_file()["step"] == "services"


def test_b2_a_stalled_posix_service_step_is_bounded_too(srv, tmp_path, stall, monkeypatch):
    from remote_ci_monitor import install

    monkeypatch.setattr(become, "SERVICES_SECONDS", 5.0)
    monkeypatch.setattr(
        install, "register_service", lambda staged, *, label, manager: stall(label, "", staged)
    )
    bed = Bed(tmp_path, srv)
    bed.on_wait = release_when_rolling_back(stall)
    assert bed.run() == "rolled_back"
    assert bed.last()["code"] == become.CODE_NOT_PENDING


# ── B3: 받는 중인 평문 폴더는 처음부터 비공개다 ───────────────────────────────────────


def test_b3_the_staging_folder_is_made_private_before_anything_is_downloaded(
    win_target, srv, tmp_path, monkeypatch
):
    from remote_ci_monitor import winfiles

    made: list[tuple[str, list[str]]] = []
    real = winfiles.make_private_folder

    def spy(path):
        made.append((str(path), sorted(p.name for p in path.parent.glob("*"))))
        real(path)

    # 이 호스트가 Windows 가 아니면 `win_target` 이 비공개 쓰기를 가짜로 바꿔 두었다
    monkeypatch.setattr(winfiles, "make_private_folder", spy)
    bed = windows_bed(tmp_path, srv, win_target)
    assert bed.run() == "committed"
    staging = [item for item in made if become.STAGING_PREFIX in item[0]]
    assert staging, "the staging folder was never made private"
    assert staging[0][0].startswith(str(bed.server_data))
