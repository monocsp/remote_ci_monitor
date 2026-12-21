"""M17 PR9b 4라운드 G1 — 올리기가 진짜 서버의 상태 문서 꼴을 읽는다.

`test_m17_pr9_upgrade.Fake` 의 상태는 `{"state": "running"}` 한 줄뿐이었다. 여기서는
`/api/status` 가 실제로 싣는 칸(`schema_version` · `server` · `pools[].queue` 의 행과
`queue_error` · `scheduled` · `irreversible_holds` · `handover` · `coordinators_seen`)을 가진
문서를 만들어 같은 `win_upgrade.run` 에 먹인다. 되돌릴 수 없는 잡의 메타데이터, `queue: null`,
넘김이 도는 중, `stopping` 에서 다시 시작한 올리기에 새 잡이 들어온 경우가 그 문서들이다.
"""

from __future__ import annotations

from typing import Any

from remote_ci_monitor import win_upgrade
from remote_ci_monitor.core import install as ci
from test_m17_pr9_upgrade import NEW, OLD, Fake


def job_row(job_id: int, state: str = "running", *, irreversible: bool = False) -> dict[str, Any]:
    """`/api/status` 큐 행 하나 — 잡의 메타데이터와 서버가 계산한 순번 · 이유 · 추정."""
    return {
        "id": job_id,
        "state": state,
        "preset": "release-ios",
        "pool": "default",
        "irreversible": irreversible,
        "group": "irreversible:release-ios" if irreversible else None,
        "position": None if state != "queued" else 1,
        "reason": "running" if state == "running" else "waiting",
        "lane": 0 if state == "running" else None,
        "ran_on": "mac-mini",
        "progress": {"step": 3, "of": 9, "marker": "upload"} if state != "queued" else None,
        "estimate": {"seconds": 840, "wait_seconds": None, "sample_count": 4},
        "action": None,
    }


def status_doc(
    *,
    queue: list[dict[str, Any]] | None,
    queue_error: str | None = None,
    paused_by: str | None = None,
    handover: Any = None,
    scheduled: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """서버가 싣는 최상위 칸 그대로. `queue` 가 None 이면 큐를 못 읽은 것이다(`queue_error`)."""
    return {
        "schema_version": 1,
        "generated_at": "2026-12-21T03:00:00Z",
        "display_timezone": None,
        "server": {
            "version": OLD,
            "uptime_seconds": 86400.0,
            "lanes": 2,
            "paused": (
                None if paused_by is None else {"by": paused_by, "at": "2026-12-21T02:59:00Z"}
            ),
            "last_error": None,
        },
        "presets": [{"name": "release-ios", "irreversible": True}],
        "pools": [
            {
                "name": "default",
                "lanes": [{"lane": 0, "state": "busy" if queue else "idle"}],
                "queue": queue,
                "queue_error": queue_error,
                "recent": [],
                "recent_error": None,
                "scheduled": [] if scheduled is None else scheduled,
                "scheduled_error": None,
            }
        ],
        "irreversible_holds": [],
        "handover": handover,
        "coordinators_seen": None,
    }


class Server(Fake):
    """`Fake` 의 상태 대신 진짜 꼴의 문서를 낸다. `script` 는 `status` 를 부를 때마다 한 칸씩 쓴다 —
    다 쓰면 마지막 칸이 계속된다."""

    def __init__(self, script: list[dict[str, Any]]) -> None:
        super().__init__()
        self.script = script

    def status(self, secret: str) -> dict[str, Any]:
        self.hit("status")
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        self.note("status")
        return status_doc(paused_by=self.paused_by, **step)


def go(world: Fake):
    return win_upgrade.run(world, from_=OLD, to=NEW)


def test_r4_g1_a_running_irreversible_job_holds_the_end_until_it_has_finished_wm187():
    world = Server(
        [
            {"queue": [job_row(41, "running", irreversible=True), job_row(42, "queued")]},  # 멈춤
            {"queue": [job_row(41, "running", irreversible=True), job_row(42, "queued")]},
            {"queue": [job_row(41, "uploading", irreversible=True), job_row(42, "queued")]},
            {"queue": [job_row(42, "queued")]},  # 되돌릴 수 없는 잡이 끝났다 — 대기 잡은 기다림이다
        ]
    )
    res = go(world)
    assert res.code == 0, res.lines
    assert world.events.count("sleep") == 2  # 두 번 보고 두 번 기다렸다
    assert world.index("end") > world.index("sleep") and world.count("end") == 1
    assert any("waiting for 1 running job" in line for line in res.lines)


def test_r4_g1_a_queue_that_the_server_could_not_read_is_never_empty_wm132():
    world = Server([{"queue": None, "queue_error": "database is locked"}])
    res = go(world)
    assert res.code == 1, res.lines
    assert world.count("end") == 0 and not any(e.startswith("switch") for e in world.events)
    assert world.paused_by is None and world.journal is None  # 큐는 돌려줬고 아무것도 안 바뀌었다
    assert any("whole queue" in line or "coordinator" in line for line in res.lines)


def test_r4_g1_a_queue_error_beside_a_list_is_not_an_empty_queue_either_wm132():
    world = Server([{"queue": [], "queue_error": "plan failed"}])  # 일부만 읽고 오류가 있다
    assert go(world).code == 1 and world.count("end") == 0


def test_r4_g1_a_handover_in_flight_leaves_the_server_running_and_the_queue_given_back_wm69():
    in_flight = {
        "state": "sealed",
        "target": "mac-studio",
        "to_url": "http://192.0.2.20:8787",
        "phase": "db",
        "done_bytes": 1048576,
        "total_bytes": 52428800,
        "target_silent": False,
        "target_unreachable": False,
    }
    world = Server([{"queue": [], "handover": in_flight}])
    res = go(world)
    assert res.code == 1 and world.count("end") == 0
    assert world.paused_by is None and world.tokens == set()
    assert any("handover" in line for line in res.lines)


def test_r4_g1_an_unreadable_handover_summary_counts_as_in_flight_wm69():
    world = Server([{"queue": [], "handover": {"state": None, "error": "unreadable"}}])
    assert go(world).code == 1 and world.count("end") == 0


def test_r4_g1_a_resumed_stopping_with_new_work_pauses_and_drains_again_wm57():
    world = Server(
        [
            {"queue": [job_row(50, "running")]},  # 죽은 사이 큐가 풀려 새 잡이 들어왔다(멈춤)
            {"queue": [job_row(50, "running")]},
            {"queue": []},
        ]
    )
    world.journal = ci.Journal(OLD, NEW, "stopping", [], 5)
    world.up = True  # 옛 서비스는 아직 돈다
    res = go(world)
    assert res.code == 0, res.lines
    assert world.index("sleep") < world.index("end")  # 새 잡이 끝난 뒤에야 끝낸다
    assert "pause" in world.events and world.count("end") == 1


def test_r4_g1_a_resumed_stopping_whose_service_is_down_goes_straight_on_wm57():
    world = Server(
        [{"queue": [job_row(50, "running")]}]
    )  # 서비스가 내려가 있으니 이 문서는 보지 않는다
    world.journal = ci.Journal(OLD, NEW, "stopping", [], 5)
    world.up = False
    res = go(world)
    assert res.code == 0, res.lines
    assert "sleep" not in world.events


def test_r4_g1_a_pool_list_that_is_not_a_list_is_unknown_wm132():
    world = Server([{"queue": []}])
    real = world.status

    def broken(secret):
        doc = real(secret)
        doc["pools"] = {"default": {}}  # 꼴이 바뀐 서버
        return doc

    world.status = broken
    assert go(world).code == 1 and world.count("end") == 0


def test_r4_g1_scheduled_jobs_are_counted_in_a_line_but_do_not_hold_the_end_wm132():
    world = Server([{"queue": [], "scheduled": [{"id": 70, "state": "scheduled"}]}])
    res = go(world)
    assert res.code == 0 and any("scheduled job" in line for line in res.lines)
