"""M17 PR9 시험이 같이 쓰는 가짜 바깥 세계. 어느 OS 에서나 돈다 — 진짜 작업 스케줄러 · 서버 ·
잠금은 건드리지 않고 `tmp_path` 안의 파일만 만진다."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

W = "com.remote-ci-monitor.worker"
S = "com.remote-ci-monitor.server"


class Crash(BaseException):
    """설치기가 죽는 것(강제 종료)을 흉내 낸다 — `Exception` 이 아니라서 아무도 삼키지 못한다."""


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


def old_layout(home: Path, *, worker_toml: str | None = None) -> None:
    """1.0.x Windows 워커의 옛 배치."""
    cfg = home / ".config" / "rcm"
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_bytes(
        (worker_toml or 'server = "http://m:8787"\npool = "windows"\n').encode()
    )
    data = home / ".local" / "share" / "rcm-worker"
    (data / "jobs").mkdir(parents=True)
    (data / "jobs" / "a.txt").write_text("a")
    (data / "token").write_text("secret")
    (data / "worker.log").write_text("log")
    state = home / ".local" / "state" / "rcm"
    state.mkdir(parents=True)
    (state / "submissions.json").write_text("{}")
    cache = home / ".cache" / "rcm"
    cache.mkdir(parents=True)
    (cache / "follow.json").write_text("{}")


def tree(root: Path) -> dict[str, bytes]:
    """폴더 아래 모든 파일 — 상대 경로와 바이트."""
    if not root.exists():
        return {}
    return {
        str(p.relative_to(root)).replace(os.sep, "/"): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


class _States:
    """`world.tasks[label]` 로 읽고 `= 상태` 로 놓는 모양 — 시험이 상태를 쉽게 정한다."""

    def __init__(self, world: MoveWorld) -> None:
        self.world = world

    def __getitem__(self, label: str) -> str | None:
        return self.world.task_state(label)

    def __setitem__(self, label: str, state: str) -> None:
        self.world.on[label] = state != "Disabled"
        (self.world.live.add if state == "Running" else self.world.live.discard)(label)


class MoveWorld:
    """`win_move.run` 이 부르는 모든 바깥 일을 기록한다. 파일 옮기기만 진짜(`tmp_path`)다."""

    def __init__(self, clock: Clock | None = None) -> None:
        self.clock = clock or Clock()
        self.calls: list[tuple] = []
        #: 작업 이름 → 켜져 있나 · 돌고 있나. `tasks` 가 읽어 주는 상태는 여기서 나온다
        self.on: dict[str, bool] = {W: True}
        self.live: set[str] = {W}
        self.volumes_same = True
        #: 쉼을 묻는 답의 차례 — 다 쓰면 마지막 답이 계속된다
        self.idles: list[tuple[str, str]] = [("idle", "idle")]
        self.lock_ok = True
        self.crash_at: str | None = None
        self.fail_rename: str | None = None
        self.renames: list[tuple[str, str]] = []
        self.retargeted: dict[str, str] = {}
        self.at_rename: list[Callable[[], None]] = []
        self.holding = False

    def _step(self, name: str) -> None:
        self.calls.append((name,))
        if self.crash_at == name:
            self.crash_at = None
            raise Crash(name)

    def same_volume(self, a, b) -> bool:
        self.calls.append(("same_volume",))
        return self.volumes_same

    @property
    def tasks(self) -> _States:
        return _States(self)

    def task_state(self, label: str) -> str | None:
        if label not in self.on:
            return None
        if label in self.live:
            return "Running"
        return "Ready" if self.on[label] else "Disabled"

    def task_set_enabled(self, label: str, enabled: bool) -> None:
        self._step(f"enable:{label}" if enabled else f"disable:{label}")
        self.on[label] = enabled

    def task_end(self, label: str) -> bool:
        self._step(f"end:{label}")
        self.live.discard(label)
        return True

    def task_run(self, label: str) -> bool:
        self._step(f"run:{label}")
        self.live.add(label)
        return True

    def task_retarget(self, label: str, config) -> None:
        self._step(f"retarget:{label}")
        self.retargeted[label] = str(config)
        self.on[label] = False

    def idle(self) -> tuple[str, str]:
        self.calls.append(("idle",))
        return self.idles.pop(0) if len(self.idles) > 1 else self.idles[0]

    def take_locks(self):
        self._step("locks")
        if not self.lock_ok:
            return None
        self.holding = True

        def release() -> None:
            self.holding = False
            self.calls.append(("release",))

        return release

    def rename(self, src, dst) -> None:
        for hook in self.at_rename:
            hook()
        self.renames.append((str(src), str(dst)))
        if self.fail_rename and Path(src).name == self.fail_rename:
            raise PermissionError(13, "in use", str(src))
        self._step(f"rename:{Path(src).name}")
        os.rename(src, dst)

    def now(self) -> float:
        return self.clock()

    def sleep(self, seconds: float) -> None:
        self.calls.append(("sleep", seconds))
        self.clock.sleep(seconds)

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]
