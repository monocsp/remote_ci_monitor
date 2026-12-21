"""M17 PR9b — 검증 2라운드 고침(P2-5): 옮기기가 멈추는 순서(R7). 파일은 진짜 폴더, 바깥만 가짜다."""

# ruff: noqa: F811, F401

from __future__ import annotations

from m17_pr9_support import MoveWorld, W
from remote_ci_monitor import win_move
from test_m17_pr9_move import everything, marker, pc


class Unsure(MoveWorld):
    """`after` 라는 보이는 일이 일어난 뒤로는 작업 스케줄러가 `Unknown` 이라고 답한다."""

    def __init__(self, after: str, *, end_answers: bool = True) -> None:
        super().__init__()
        self.after, self.end_answers = after, end_answers

    def task_state(self, label):
        if (self.after,) in self.calls:
            return "Unknown"
        return super().task_state(label)

    def task_end(self, label):
        super().task_end(label)
        return self.end_answers


def test_r3_r7_a_task_that_reads_unknown_after_the_disable_stops_the_move_wm101(pc):
    world = Unsure(f"disable:{W}")
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames, out.lines
    assert f"end:{W}" not in world.names()
    assert any("cannot tell" in line or "did not report" in line for line in out.lines)


def test_r3_r7_an_end_that_is_refused_and_a_state_that_reads_unknown_stops_the_move_wm101(pc):
    world = Unsure(f"end:{W}", end_answers=False)
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames, out.lines
    assert any("did not report" in line or "did not accept" in line for line in out.lines)


def test_r3_r7_a_task_that_reads_unknown_from_the_start_is_not_moved_wm101(pc):
    class Odd(MoveWorld):
        def task_state(self, label):
            return "Queued"

    world = Odd()
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames and f"disable:{W}" not in world.names()


def test_r3_r7_an_end_that_is_accepted_but_never_reads_stopped_stops_the_move_wm101(pc):
    world = Unsure(f"end:{W}", end_answers=True)
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames, out.lines
    assert any("did not report" in line for line in out.lines)
