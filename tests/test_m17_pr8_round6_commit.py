# ruff: noqa: F811  # 픽스처(`srv`)를 가져와 인자로 받는다
"""M17 PR8 6라운드 — 증명을 받았다는 기록을 못 남겼어도, 새 서버가 끝냈다는 기록이 있으면 끝난
교체로 마친다(G4). 없으면 지금처럼 되돌리지 않고 멈춘다."""

from __future__ import annotations

import json

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become
from remote_ci_monitor.store import Store
from test_e2e_handover import Bed, srv  # noqa: F401
from test_m17_pr8_round4_commit import finished_but_not_cleaned


def lose_the_proof_record(bed) -> str:
    """`proof_written` 을 못 저장하고 죽었다 — 러너 기록에 끝났다는 표가 없다."""
    run = bed.run_file()
    hid = run["id"] if "id" in run else bed.runner.hid
    run.pop("proof_written", None)
    (bed.worker_data / become.RUN_FILE).write_text(json.dumps(run), encoding="utf-8")
    return str(hid)


def new_server_says_done(bed, hid: str, *, id_: str | None = None) -> None:
    """새 서버의 DB 에 live 가 쓰는 `handover_done` 이 있다."""
    store = Store(bed.server_data / "rcm.sqlite3")
    try:
        with store.handover_tx() as tx:
            tx.put_done({"id": id_ or hid, "from_url": "http://old", "at": "2026-12-21T00:00:00Z"})
    finally:
        store.close()


def test_g4_a_resumed_commit_finishes_when_the_new_server_recorded_this_handover(srv, tmp_path):
    bed = finished_but_not_cleaned(srv, tmp_path)
    hid = lose_the_proof_record(bed)
    new_server_says_done(bed, hid)
    aborts: list[object] = []
    real_abort = bed.client.handover_abort
    bed.client.handover_abort = lambda body: (aborts.append(body), real_abort(body))[1]
    assert bed.resume() == "committed"
    assert aborts == []
    assert (bed.server_data / "rcm.sqlite3").exists()  # 데이터를 옮기지 않았다


def test_g4_a_done_record_of_another_handover_is_no_evidence(srv, tmp_path):
    bed = finished_but_not_cleaned(srv, tmp_path)
    hid = lose_the_proof_record(bed)
    new_server_says_done(bed, hid, id_="someone-elses-handover")
    assert bed.resume() == "stopped"
    assert bed.run_file() is not None  # 기록을 남긴다
    assert (bed.server_data / "rcm.sqlite3").exists()
