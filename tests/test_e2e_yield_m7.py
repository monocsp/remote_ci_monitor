"""M7 PR4 — claim 의 동시성(명세 `docs/m7-workplan.md` §4.4 · §7.1 의 PK74).

같은 순간에 두 컴퓨터의 레인이 같은 `fastest` 잡을 묻는다. 두 번 도는 일은 `store.claim` 의
`BEGIN IMMEDIATE` 와 `UPDATE … WHERE state=?` 가 막는다(F5). 스레드는 `Barrier` 로 같은 순간에
출발시킨다 — 짧은 지연에 기대지 않는다.
"""

from __future__ import annotations

import threading
from typing import Any

from remote_ci_monitor.core import model
from remote_ci_monitor.core.model import QUEUED, Requester, Source
from remote_ci_monitor.store import Claimant, Store
from test_server_m5n import PRESETS, M5nServer
from test_yield_m7 import (
    FAST,
    FASTANY,
    NAME,
    NOW_S,
    SLOW,
    history,
    samples,
)

ROUNDS = 20


def abreast(*calls: Any) -> list[Any]:
    """호출들을 같은 순간에 시작해 결과를 차례대로 돌려준다."""
    barrier = threading.Barrier(len(calls))
    out: list[Any] = [None] * len(calls)
    errors: list[BaseException] = []

    def run(i: int, call: Any) -> None:
        try:
            barrier.wait(10)
            out[i] = call()
        except BaseException as e:  # noqa: BLE001 — 스레드의 예외를 시험이 본다
            errors.append(e)

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not errors, errors
    return out


def test_pk74_two_lanes_asking_at_the_same_instant_take_each_job_exactly_once(tmp_path):
    """PK74 — 두 컴퓨터의 레인이 같은 순간에 같은 `fastest` 잡을 묻는다(20번): 잡은 매번 정확히 한
    번 집힌다. 두 쪽 모두 그 잡이 열려 있다고 판단한 최악의 경우다."""
    store = Store(tmp_path / "rcm.sqlite3")
    try:
        for i in range(ROUNDS):
            job = store.create_job(
                preset="fast", inputs={}, key="fast", concurrency_group=None,
                source=Source(mode="tree", tree_hash=f"race-{i}"),
                requester=Requester(name="alice-laptop", label="alice@host"),
                timeout_seconds=600, join_key=None, now=NOW_S, state=QUEUED,
                placement=model.PLACEMENT_CAPABLE,
            )  # fmt: skip

            def asker(name: str, host: str, lane: int, job_id: int = job.id) -> Any:
                c = Claimant(
                    worker=name, pool="default", host_key=host, fingerprint_hash=None,
                    capable=("fast",), accept_any=True, known=("fast",),
                    choosy=("fast",), open_ids=(job_id,),
                )  # fmt: skip
                return lambda: store.claim(lane, NOW_S, claimant=c)

            got = abreast(asker("w-a", "h-a", 1), asker("w-b", "h-b", 2))
            taken = [g for g in got if g is not None]
            assert [g.id for g in taken] == [job.id], f"round {i}: {got}"
            assert store.get_job(job.id).state == "running"
            store._conn().execute("UPDATE jobs SET state='succeeded' WHERE id=?", (job.id,))
    finally:
        store.close()


def test_pk74_the_same_race_through_the_server_takes_each_job_exactly_once(tmp_path):
    """같은 경주를 서버의 claim 경로(계획 · 문 · `admit`)로 한다 — 두 워커가 같은 잡에 덤빈다."""
    srv = M5nServer(tmp_path, presets=PRESETS + FASTANY)
    try:
        srv.reported(SLOW, host_key="7c20aa11bb22cc33", presets={NAME: _FACT})
        srv.reported(FAST, host_key="5e5e000011112222", presets={NAME: _FACT})
        history(srv, 300, host_key="7c20aa11bb22cc33", who=SLOW, preset=NAME)
        history(srv, 300, host_key="5e5e000011112222", who=FAST, preset=NAME)
        for i in range(ROUNDS):
            samples(srv)
            jid = srv.queued(NAME)
            got = abreast(lambda: srv.claim(SLOW), lambda: srv.claim(FAST))
            statuses = sorted(g[0] for g in got)
            assert statuses == [200, 204], f"round {i}: {got}"
            winner = next(g for g in got if g[0] == 200)
            assert int(winner[1]["job"]["id"]) == jid
            who = SLOW if got[0][0] == 200 else FAST
            assert srv.finish(who, jid, "succeeded", exit_code=0)[0] == 200
            srv.clock.advance(1)
    finally:
        srv.close()


_FACT = {"missing_tools": [], "workspace_tools": [], "missing_passthrough": []}
