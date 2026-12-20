# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 되돌림 이어 하기의 남은 틈: 옛 폴더가 돌아오기 전의 `before` 걸음(H2)과 등록이
사라진 작업을 멈춘 것으로 읽는 일(H3).

옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient`, 작업 스케줄러는 가짜다.
"""

from __future__ import annotations

import json
from pathlib import Path

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, install
from test_e2e_handover import srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target  # noqa: F401
from test_m17_pr8_round2_become import SERVER_LABEL
from test_m17_pr8_round3_rollback import retired_bed

# ── H2: 옛 폴더가 제자리로 돌아오기 전에는 `before` 걸음을 마치지도 설정을 돌리지도 않는다 ────────


def test_h2_a_recreated_destination_keeps_the_rollback_pending_and_the_config_unrestored(
    win_target, srv, tmp_path, fake_services, monkeypatch
):
    bed, config, original = retired_bed(
        win_target, srv, tmp_path, fake_services, first_start_fails=True
    )
    real_unlink = become.fsops.unlink

    def die_at_the_record(path, **kw):
        if Path(path).name == become.RUN_FILE:
            raise OSError("the worker died before it removed the run file")
        return real_unlink(path, **kw)

    monkeypatch.setattr(become.fsops, "unlink", die_at_the_record)
    try:
        bed.run()
    except OSError:
        pass
    monkeypatch.setattr(become.fsops, "unlink", real_unlink)
    run = bed.run_file()
    assert run is not None
    hid = run["id"]
    # 복원 도중에 죽었다 — 옛 폴더는 아직 `.before-<id>` 에 있고 `data` 걸음까지만 적혀 있다
    data = bed.server_data
    before = data.with_name(data.name + f".before-{hid}")
    data.rename(before)
    data.mkdir()  # 복구 중에 누군가 빈 폴더를 만들었다
    run["rb_done"] = [s for s in run.get("rb_done", []) if s in ("placed", "down", "data")]
    (bed.worker_data / become.RUN_FILE).write_text(json.dumps(run), encoding="utf-8")
    config.write_text("# the incoming config\n", encoding="utf-8")
    replaced = bed.config_dir / f"handover-replaced-{hid}" / "server.toml"
    replaced.parent.mkdir(parents=True, exist_ok=True)
    replaced.write_text(original, encoding="utf-8")
    bed.resume()
    assert (before / "handed-over.json").is_file()  # 옛 폴더는 그대로 옮겨진 곳에 있다
    assert "before" not in (bed.run_file() or {}).get("rb_done", [])
    assert bed.run_file() is not None  # 복구가 남았다 — 기록을 지우지 않는다
    assert config.read_text(encoding="utf-8") == "# the incoming config\n"  # 설정은 돌리지 않았다
    assert any("already exists" in m or "is back" in m or "not seen" in m for m in bed.logs)


# ── H3: 등록이 사라진 작업은 멈췄다고 읽은 것이 아니다 ──────────────────────────────────────────


def test_h3_a_task_registration_that_vanished_is_an_unconfirmed_stop(
    win_target, srv, tmp_path, fake_services
):
    bed, config, original = retired_bed(win_target, srv, tmp_path, fake_services)
    real_run = win_target.sched.run

    def run_then_vanish(argv):
        code = real_run(argv)
        if argv[1] == "/Run":  # 시작이 거절됐고 등록은 지워졌다 — 프로그램은 떠 있을 수 있다
            win_target.sched.tasks.pop(SERVER_LABEL, None)
            return 1
        return code

    install.SYSTEM.run = run_then_vanish
    try:
        assert bed.run() == "rolled_back"
    finally:
        install.SYSTEM.run = real_run
    run = bed.run_file()
    assert run is not None and run.get("rolling_back")  # 기록을 지우지 않았다
    assert (bed.server_data / "rcm.sqlite3").exists()  # 데이터를 옮기지 않았다
    assert any("not seen stopped" in m or "could not confirm" in m for m in bed.logs)


# ── L-b: 이어 하기의 두 보호(끝난 걸음 건너뜀 · 이 교체의 증거)는 각자 지켜진다 ────────────


def finished_restore_whose_record_survived(win_target, srv, tmp_path, fake_services, monkeypatch):
    """되돌림은 끝났고(옛 설정 · 옛 폴더가 제자리) 러너가 기록을 지우기 전에 죽었다."""
    bed, config, original = retired_bed(
        win_target, srv, tmp_path, fake_services, first_start_fails=True
    )
    real_unlink = become.fsops.unlink

    def die_at_the_record(path, **kw):
        if Path(path).name == become.RUN_FILE:
            raise OSError("the worker died before it removed the run file")
        return real_unlink(path, **kw)

    monkeypatch.setattr(become.fsops, "unlink", die_at_the_record)
    try:
        bed.run()
    except OSError:
        pass
    monkeypatch.setattr(become.fsops, "unlink", real_unlink)
    assert (bed.server_data / "handed-over.json").is_file()
    return bed, config, original


def test_lb_a_replay_without_the_saved_progress_does_not_move_a_restored_folder(
    win_target, srv, tmp_path, fake_services, monkeypatch
):
    """진행을 적지 못해(`rb_done` 에 `data` 가 없다) 걸음을 다시 해도, 이 교체의 것이라는 증거가
    없는 폴더는 옮기지 않는다."""
    bed, config, original = finished_restore_whose_record_survived(
        win_target, srv, tmp_path, fake_services, monkeypatch
    )
    run = bed.run_file()
    run["rb_done"] = [s for s in run.get("rb_done", []) if s in ("placed", "down")]
    (bed.worker_data / become.RUN_FILE).write_text(json.dumps(run), encoding="utf-8")
    assert bed.resume() == "rolled_back"
    assert (bed.server_data / "handed-over.json").is_file()  # 복원된 옛 폴더를 다시 치우지 않았다
    assert config.read_text(encoding="utf-8") == original
    failed = list(bed.server_data.parent.glob(bed.server_data.name + ".failed-*"))
    assert len(failed) == 1  # 새 폴더를 옮겨 둔 것이 한 번뿐이다


def test_lb_a_finished_data_step_is_not_repeated_even_when_the_evidence_is_there(
    win_target, srv, tmp_path, fake_services, monkeypatch
):
    """`data` 걸음은 끝났다고 적혔다 — 되돌린 옛 폴더에 이 교체의 흔적(받는 폴더)이 남아 있어도
    그 걸음을 다시 해서 옛 폴더를 또 옮기지 않는다. 남은 흔적은 `before` 걸음이 치운다."""
    bed, config, original = finished_restore_whose_record_survived(
        win_target, srv, tmp_path, fake_services, monkeypatch
    )
    run = bed.run_file()
    hid = run["id"]
    run["rb_done"] = [s for s in run.get("rb_done", []) if s in ("placed", "down", "data")]
    (bed.worker_data / become.RUN_FILE).write_text(json.dumps(run), encoding="utf-8")
    leftover = bed.server_data / f"{become.STAGING_PREFIX}{hid}"
    leftover.mkdir()  # 치우다 만 받는 폴더
    assert bed.resume() == "rolled_back"
    assert (bed.server_data / "handed-over.json").is_file()  # 옛 폴더가 제자리에 그대로다
    assert not leftover.exists()  # 흔적은 `before` 걸음이 치웠다
    failed = list(bed.server_data.parent.glob(bed.server_data.name + ".failed-*"))
    assert len(failed) == 1
