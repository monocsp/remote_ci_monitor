# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 3라운드 — 확인(`confirm`)의 경계: 같은 교체를 두 번 확인해도 은퇴를 되돌리지 않고(C1),
확정 전의 거절은 짝지은 인증이 있을 때만 믿고(C2), 확인을 보냈다는 사실은 보내기 전에 남긴다(C3).

옛 메인 A 는 진짜 HTTP 서버 + 주입 시계, B 의 러너는 진짜 `WorkerClient` 다. 시간은 손으로 민다.
"""

from __future__ import annotations

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become
from remote_ci_monitor import pairing as core_pairing
from remote_ci_monitor.client import WorkerClient
from remote_ci_monitor.handover import _api_error
from test_e2e_handover import NAME, Bed, Flaky, srv  # noqa: F401


def pair_the_client(bed: Bed, srv) -> None:
    """B 의 클라이언트가 짝지은 신원 관문을 쓴다 — 그래야 A 의 거절에 MAC 이 실려 검증된다."""
    raw = WorkerClient(
        f"http://127.0.0.1:{srv.port}",
        srv.tokens[bed.name],
        pair_secret=f"{srv.pair_ids[bed.name]}:{srv.k_of(bed.name).hex()}",
    )
    raw.session_id = srv.session(bed.name)
    bed.client = Flaky(raw)


# ── C1: 같은 교체의 확인이 겹쳐도 이미 은퇴했으면 같은 증명을 돌려준다 ─────────────────────────


def test_c1_a_second_confirm_that_finds_the_handover_already_retired_gets_the_same_proof(
    srv, tmp_path
):
    bed = Bed(tmp_path, srv)
    fired: list[str] = []

    def other_confirm_wins() -> (
        None
    ):  # 첫 확인이 hello 를 기다리는 사이 두 번째 확인이 은퇴를 끝냈다
        if not fired:
            fired.append("x")
            srv.app._retire(bed.hid, via="confirm")

    srv.hello.before = other_confirm_wins
    assert bed.run() == "committed"  # 같은 증명을 받았다 — 되돌리지 않는다
    assert srv.marker() is not None
    assert (bed.server_data / "rcm.sqlite3").exists()
    assert (bed.infile() or {}).get("retired_proof")


def test_c1_the_unreachable_branch_of_a_confirm_that_lost_the_race_returns_the_proof_too(
    srv, tmp_path
):
    bed = Bed(tmp_path, srv)
    fired: list[str] = []
    real_hello = srv.app._hello

    def retire_then_unreachable(row):
        if not fired:
            fired.append("x")
            srv.app._retire(str(row["id"]), via="confirm")
        return None  # 이 확인의 hello 는 닿지 못했다 — 그러나 다른 확인이 이미 은퇴시켰다

    srv.app._hello = retire_then_unreachable
    try:
        assert bed.run() == "committed"
    finally:
        srv.app._hello = real_hello
    assert srv.marker() is not None


# ── C2: 확정 전의 거절은 짝지은 거절 인증이 있을 때만 믿는다 ───────────────────────────────────


def test_c2_the_late_refusal_is_one_of_the_rejections_the_server_signs():
    assert core_pairing.reject_target(409, {"code": "handover_not_prepared"}) is not None
    assert core_pairing.reject_target(409, {"code": "handover_something_else"}) is None


def test_c2_an_unverified_late_refusal_never_rolls_the_target_back(srv, tmp_path):
    bed = Bed(tmp_path, srv)  # 짝지은 관문이 없다 — 거절을 증명할 수 없다
    real = srv.app.handover_confirm

    def spoof(token, body):
        raise _api_error(409, "not prepared", code="handover_not_prepared")

    srv.app.handover_confirm = spoof
    try:
        assert bed.run() != "rolled_back"
    finally:
        srv.app.handover_confirm = real
    assert srv.marker() is None  # 거절은 가짜였고 A 는 은퇴하지 않았다 — 되돌리지도 않았다
    assert (bed.server_data / "rcm.sqlite3").exists()  # 가져온 것은 그대로 있다
    assert bed.run_file() is not None


def test_c2_a_verified_late_refusal_still_rolls_back(srv, tmp_path):
    bed = Bed(tmp_path, srv)
    pair_the_client(bed, srv)
    srv.app.handover_windows_problem = lambda: None
    bed.hooks["confirm_marked"] = lambda: setattr(
        srv.app, "handover_windows_problem", lambda: "no task com.remote-ci-monitor.worker"
    )
    assert bed.run() == "rolled_back"
    assert srv.marker() is None and srv.row() is None
    assert not (bed.server_data / "rcm.sqlite3").exists()


# ── C3: 확인을 보냈다는 사실은 보내기 전에 남고, 못 남기면 보내지 않는다 ─────────────────────────


def count_confirms(srv) -> list[int]:
    sent: list[int] = []
    real = srv.app.handover_confirm

    def counting(token, body):
        sent.append(1)
        return real(token, body)

    srv.app.handover_confirm = counting
    return sent


def test_c3_a_failed_record_of_the_boundary_means_nothing_is_sent(srv, tmp_path, monkeypatch):
    sent = count_confirms(srv)
    real = become.update_in_file

    def unreadable(data, **changes):
        if "confirm_sent" in changes:
            return None  # 읽지 못해 아무것도 쓰지 못했다
        return real(data, **changes)

    monkeypatch.setattr(become, "update_in_file", unreadable)
    bed = Bed(tmp_path, srv)
    assert bed.run() != "committed"
    assert sent == []  # 경계를 남기지 못했으니 확인을 보내지 않았다
    assert srv.marker() is None


def test_c3_the_boundary_is_also_kept_in_memory_when_the_disk_later_says_not_sent(
    srv, tmp_path, monkeypatch
):
    bed = Bed(tmp_path, srv)

    def boom() -> None:
        # 확인에 답을 받은 뒤 파일 읽기가 흔들린다 — 읽으면 `confirm_sent` 가 아직 거짓으로 보인다
        monkeypatch.setattr(become, "read_json_file", lambda path: {"confirm_sent": False})
        raise OSError("disk hiccup")

    bed.hooks["confirm_answered"] = boom
    assert bed.run() != "rolled_back"  # 이미 보냈다 — 되돌리면 어느 쪽도 못 선다
    assert srv.marker() is not None


def test_c3_a_proof_update_that_returns_nothing_is_a_recovery_not_a_commit(
    srv, tmp_path, monkeypatch
):
    real = become.update_in_file

    def lost(data, **changes):
        if "retired_proof" in changes:
            return None  # 쓰지 못했는데 예외도 없다
        return real(data, **changes)

    monkeypatch.setattr(become, "update_in_file", lost)
    bed = Bed(tmp_path, srv)
    assert bed.run() == "stopped"  # 증명을 못 남겼다 — 확정됐다고 하지도, 되돌리지도 않는다
    assert srv.marker() is not None
    assert (bed.server_data / "rcm.sqlite3").exists()
    assert bed.run_file() is not None
    monkeypatch.undo()
    assert bed.resume() == "committed"
    assert (bed.infile() or {}).get("retired_proof")
