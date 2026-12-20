# ruff: noqa: F811  # 픽스처(`srv`)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 이어 하는 확인 단계는 받은 표식이 없으면 되돌리지 않는다(M-a).

옛 메인 A 는 진짜 HTTP 서버 + 주입 시계, B 의 러너는 진짜 `WorkerClient` 다. 시간은 손으로 민다.
"""

from __future__ import annotations

import json

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become
from test_e2e_handover import Bed, srv  # noqa: F401


def finished_but_not_cleaned(srv, tmp_path):
    """B 가 확인을 마쳤고 서버가 떠서 표식을 거뒀다 — 그러나 러너가 기록을 지우기 전에 죽었다."""
    bed = Bed(tmp_path, srv)
    assert bed.run() == "committed"
    assert bed.run_file() is not None
    infile = bed.server_data / become.IN_FILE
    infile.unlink()  # 서버가 live 가 되며 거두었다
    return bed


def test_ma_a_resumed_commit_with_the_marker_gone_is_not_rolled_back(srv, tmp_path):
    bed = finished_but_not_cleaned(srv, tmp_path)
    aborts: list[object] = []
    real_abort = bed.client.handover_abort
    bed.client.handover_abort = lambda body: (aborts.append(body), real_abort(body))[1]
    result = bed.resume()
    assert result == "committed"  # 끝난 교체다 — 되돌리지 않고 그대로 마친다
    assert aborts == []  # A 에게 되돌림을 알리지 않았다
    assert (bed.server_data / "rcm.sqlite3").exists()  # 데이터를 옮기지 않았다
    assert srv.marker() is not None  # A 는 은퇴한 채다


def test_ma_with_the_marker_gone_and_no_evidence_it_stops_and_keeps_the_record(srv, tmp_path):
    bed = finished_but_not_cleaned(srv, tmp_path)
    run = bed.run_file()
    run.pop("proof_written", None)  # 끝났다는 증거가 이 기록에 없다 — 모른다
    (bed.worker_data / become.RUN_FILE).write_text(json.dumps(run), encoding="utf-8")
    result = bed.resume()
    assert result == "stopped"
    assert bed.run_file() is not None  # 기록을 지우지 않는다
    assert (bed.server_data / "rcm.sqlite3").exists()
    assert not bed.run_file().get("rolling_back")
    assert srv.marker() is not None
