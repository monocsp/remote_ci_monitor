"""M17 PR9 — Windows 메인의 제자리 업그레이드(`docs/m17-workplan.md` §4.7, WM56 57 58 59 132 187).

바깥 세계는 `Fake` 하나다 — 작업 스케줄러 · 코디네이터 HTTP · 토큰 · DB 머리글이 한 상태이고, 부른
일을 차례대로 `events` 에 적는다. 죽음은 `crash_at` 이 그 지점에서 `Crash` 를 올려 흉내 낸다. 진짜
서비스에 닿지 않고 진짜 기다림도 없다.
"""

from __future__ import annotations

from typing import Any

import pytest

from m17_pr9_support import Crash
from remote_ci_monitor import win_upgrade
from remote_ci_monitor.core import install as ci

OLD, NEW = "1.1.0", "1.2.0"
HEADER = 5


class Fake:
    interactive = True

    def __init__(self) -> None:
        self.journal: ci.Journal | None = None
        self.events: list[str] = []
        self.up = True
        self.version = OLD
        self.serving = True
        self.paused_by: str | None = None
        self.busy = [0]
        self.scheduled = 0
        self.tokens: set[str] = set()
        self.mint_fails = False
        self.fail_start: set[str] = set()
        self.header = HEADER
        self.bump: dict[str, int] = {}
        self.backup = HEADER
        self.answer = "n"
        self.crash_at: str | None = None
        self.asked: list[str] = []
        self.restored: list[str] = []
        self.revoke_fails: set[str] = set()
        self.refused = False
        self.old_back = True
        self.schema = 99  # 이 설치기의 판이 아는 DB 판 — 높아서 막지 않는다
        self.stop_ok = True
        self.stuck_pause = False
        self.handover: Any = "absent"
        self.journal_problem: str | None = None

    def hit(self, name: str) -> None:
        if self.crash_at == name:
            self.crash_at = None
            raise Crash(name)

    def note(self, event: str) -> None:
        self.events.append(event)

    # 일지
    def read_journal(self):
        if self.journal_problem:
            raise win_upgrade.JournalProblem(self.journal_problem)
        return self.journal

    def write_journal(self, journal) -> None:
        self.journal = ci.Journal(
            journal.from_,
            journal.to,
            journal.stage,
            list(journal.upgrade_tokens),
            journal.db_user_version,
            pause_owners=list(journal.pause_owners),
            restore=(
                None
                if journal.restore is None
                else ci.Restore(
                    journal.restore.kept,
                    journal.restore.stage,
                    getattr(journal.restore, "held", False),
                )
            ),
        )
        self.note(f"journal:{journal.stage}")

    def drop_journal(self) -> None:
        self.journal = None
        self.note("journal-dropped")

    # 토큰 · HTTP
    def mint(self, build: str, name: str):
        self.hit("mint")
        if self.mint_fails:
            return None
        self.tokens.add(name)
        self.note(f"mint:{name}")
        return "secret-" + name

    def revoke(self, build: str, name: str) -> bool:
        if name in self.revoke_fails:
            self.note(f"revoke-failed:{name}")
            return False
        self.tokens.discard(name)
        self.note(f"revoke:{name}")
        return True

    def status(self, secret: str) -> dict[str, Any]:
        self.hit("status")
        busy = self.busy[0] if len(self.busy) == 1 else self.busy.pop(0)
        queue = [{"state": "running"} for _ in range(busy)]
        self.note(f"status:busy={busy}")
        doc: dict[str, Any] = {
            "server": {"paused": None if self.paused_by is None else {"by": self.paused_by}},
            "pools": [{"queue": queue, "scheduled": [{}] * self.scheduled}],
        }
        if self.handover != "absent":  # 1.0.x 의 서버는 칸이 없다
            doc["handover"] = self.handover
        return doc

    def pause(self, secret: str) -> None:
        self.paused_by = secret.removeprefix("secret-")
        self.note("pause")
        self.hit("after-pause")

    def resume(self, secret: str) -> None:
        if not self.stuck_pause:  # 풀었다고 답하고 실제로는 안 풀리는 서버
            self.paused_by = None
        self.note("resume")

    # 작업 · 판
    def place_binaries(self) -> None:
        self.note("binaries")

    def service_running(self):
        """옛 서비스가 도는가 — 모르면 None(P2-2 B4)"""
        return None if getattr(self, "service_unknown", False) else self.up

    def registered_version(self):
        """작업 XML 이 가리키는 판 — 모르면 None(P2-5 R2)"""
        return None if getattr(self, "registered_unknown", False) else self.version

    def hold_task(self) -> bool:
        """서버 작업을 꺼 두고 멈춘 것을 읽었다(P2-5 R3)"""
        self.note("hold")
        if getattr(self, "hold_refused", False):
            return False
        self.up = False
        return True

    def release_task(self) -> bool:  # 우리가 꺼 둔 서버 작업을 다시 켠다 — GAP-ROLLBACK-TASK
        self.note("release")
        return not getattr(self, "release_refused", False)

    def stop_task(self) -> bool:
        self.hit("before-end")
        if not self.stop_ok:  # 멈춘 것을 보지 못했다 — 끝내기는 승격 한 번이 한다
            self.note("end-not-seen")
            return False
        self.up = False
        self.note("end")
        self.hit("after-end")
        return True

    def switch(self, version: str) -> None:
        self.target = version
        self.note(f"switch:{version}")

    def start_version(self, version: str) -> bool:
        self.hit("before-start")
        self.up, self.version = True, version
        self.serving = version not in self.fail_start
        self.note(f"start:{version}")
        if version in self.bump:
            self.header = self.bump[version]
        return True

    def wait_healthy(self, version: str) -> bool:
        return self.up and self.serving and self.version == version

    # DB
    def db_header(self):
        return self.header

    def backup_header(self, version: int):
        return self.backup

    def schema_version(self) -> int:
        return self.schema

    def start_refused(self) -> bool:
        return self.refused

    def restart_old(self) -> bool:
        self.note("restart-old")
        self.up, self.version, self.serving = True, OLD, True
        return self.old_back

    def restore_db(self, restore, mark) -> bool:
        self.restored.append(restore.kept)
        for stage in ("staged", "displaced", "restored"):  # 어댑터가 걸음마다 일지에 적는다
            mark(stage)
        self.header = self.backup
        self.note("restore-db")
        return True

    def ask(self, prompt: str):
        self.asked.append(prompt)
        return self.answer

    def sleep(self, seconds: float) -> None:
        self.note("sleep")

    def now_stamp(self) -> str:
        return "20261221T030000Z"

    def log_tail(self) -> str:
        return "boom"

    def index(self, prefix: str) -> int:
        return next(i for i, e in enumerate(self.events) if e.startswith(prefix))

    def count(self, prefix: str) -> int:
        return sum(1 for e in self.events if e.startswith(prefix))


def go(world: Fake):
    return win_upgrade.run(world, from_=OLD, to=NEW)


def test_wm56_the_upgrade_pauses_waits_for_the_job_switches_and_gives_the_queue_back():
    world = Fake()
    world.busy = [1, 1, 0]
    res = go(world)
    assert res.code == 0, res.lines
    order = ["mint", "binaries", "pause", "end", "switch:1.2.0", "start:1.2.0", "resume"]
    positions = [world.index(e) for e in order]
    assert positions == sorted(positions)
    assert world.paused_by is None and world.version == NEW
    assert world.tokens == set() and world.journal is None  # 토큰 폐기 · 일지 지움


def test_wm132_the_task_is_not_ended_before_the_running_job_is_reported_finished():
    world = Fake()
    world.busy = [2, 1, 1, 0]
    go(world)
    waits = [i for i, e in enumerate(world.events) if e in ("status:busy=2", "status:busy=1")]
    assert waits and world.index("end") > max(waits)
    assert world.index("pause") < world.index("end")
    assert world.count("sleep") == 2  # 도는 동안 기다렸다


def test_wm187_an_irreversible_job_in_the_queue_holds_the_end_of_the_task():
    world = Fake()
    world.busy = [1] * 5 + [0]
    go(world)
    assert world.count("end") == 1
    held = [i for i, e in enumerate(world.events) if e == "status:busy=1"]
    assert world.index("end") > max(held)
    assert world.index("pause") < held[-1]  # 큐를 멈춘 뒤에도 기다렸다


def test_wm57_a_run_that_was_killed_after_the_pause_goes_on_from_the_journal():
    world = Fake()
    world.crash_at = "after-pause"
    with pytest.raises(Crash):
        go(world)
    assert world.journal is not None and world.journal.stage in ("paused", "binaries")
    stale = set(world.tokens)
    res = go(world)
    assert res.code == 0, res.lines
    assert world.version == NEW and world.journal is None
    assert world.tokens == set() and stale  # 옛 일지의 이름은 폐기했다
    assert world.paused_by is None


def test_wm57_a_run_that_was_killed_after_the_task_was_ended_starts_the_new_version():
    world = Fake()
    world.crash_at = "after-end"
    with pytest.raises(Crash):
        go(world)
    assert world.journal.stage == "stopping" and not world.up
    res = go(world)
    assert res.code == 0, res.lines
    assert (
        world.count("pause") == 1 and world.count("mint") == 2
    )  # 멈춘 뒤의 길 — 다시 멈추지 않는다
    assert world.version == NEW and world.paused_by is None


def test_wm58_a_new_version_that_does_not_start_goes_back_when_the_header_is_the_same():
    world = Fake()
    world.fail_start = {NEW}
    res = go(world)
    assert res.code == ci.EXIT_FAILED
    assert world.version == OLD and world.up and world.serving
    assert world.paused_by is None  # 큐는 재개
    assert world.tokens == set() and world.journal is None
    assert any("went back to 1.1.0" in line for line in res.lines)
    assert world.restored == []


def test_wm59_a_changed_header_is_not_put_back_before_the_person_says_yes():
    world = Fake()
    world.fail_start = {NEW}
    world.bump = {NEW: HEADER + 1}
    world.interactive = False
    res = go(world)
    assert res.code == ci.EXIT_FAILED and world.restored == []
    assert world.journal is not None  # 일지는 남는다 — 다시 실행하면 이어 간다
    assert any("stay active" in line for line in res.lines)


def test_wm59_a_no_answer_leaves_the_database_alone_and_a_yes_puts_the_backup_back():
    no = Fake()
    no.fail_start, no.bump, no.answer = {NEW}, {NEW: HEADER + 1}, "n"
    go(no)
    assert no.asked and no.restored == []
    yes = Fake()
    yes.fail_start, yes.bump, yes.answer = {NEW}, {NEW: HEADER + 1}, "y"
    res = go(yes)
    assert yes.restored and yes.header == HEADER and yes.version == OLD
    assert res.code == ci.EXIT_FAILED and yes.paused_by is None


def test_a_journal_for_another_target_is_not_taken_over():
    world = Fake()
    world.journal = ci.Journal(OLD, "9.9.9", "waiting", ["rcm-install-upgrade-aaaa0000"])
    res = go(world)
    assert res.code == ci.EXIT_USAGE and world.events == []


def test_a_token_that_cannot_be_made_stops_before_anything_is_paused():
    world = Fake()
    world.mint_fails = True
    res = go(world)
    assert res.code == ci.EXIT_FAILED
    assert world.count("pause") == 0 and world.count("end") == 0 and world.journal is None
