"""M17 PR7 시험이 같이 쓰는 가짜 접근 목록 · 뮤텍스 · 시계. 어느 OS 에서나 돈다."""

from __future__ import annotations

import io
import os
from pathlib import Path
from types import SimpleNamespace

from remote_ci_monitor import installed, winapi, winfiles

ME = "S-1-5-21-1-2-3-1001"
ALIASES = {"BA": "S-1-5-32-544", "SY": "S-1-5-18", "BU": "S-1-5-32-545", "WD": "S-1-1-0"}


class Clock:
    """손으로 미는 시계 — 진짜 기다림이 없다."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


# ── 어느 OS 에서나 도는 가짜 접근 목록과 뮤텍스 ────────────────────────────────


class Sec:
    """`winapi` 의 접근 목록 · 뮤텍스를 대신한다. 경로마다 만든 SDDL 을 기억한다."""

    def __init__(self) -> None:
        self.sddls: dict[str, str] = {}
        self.mutex_calls: list[tuple] = []
        self.wait_result = "ok"
        self.open_error: OSError | None = None
        self.moved: list[tuple[str, str]] = []


def make_sec(monkeypatch) -> Sec:
    """`winapi` · `winfiles` 의 접근 목록 · 뮤텍스를 가짜로 바꾼다. 시험의 `sec` 픽스처가 부른다."""
    state = Sec()

    def make_folder(path, sddl):
        Path(path).mkdir()
        state.sddls[str(path)] = sddl

    def create_file(path, sddl):
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0)
        fd = os.open(path, flags)
        state.sddls[str(path)] = sddl
        return fd

    def read_sddl(target):
        try:
            return state.sddls[str(target)]
        except KeyError:
            raise OSError(0, "no access list", None, 2) from None

    def replace(src, dst, **kw):
        os.replace(src, dst)
        if str(src) in state.sddls:
            state.sddls[str(dst)] = state.sddls.pop(str(src))

    def rename(src, dst, **kw):
        os.rename(src, dst)
        state.moved.append((str(src), str(dst)))
        if str(src) in state.sddls:
            state.sddls[str(dst)] = state.sddls.pop(str(src))

    def full_sid(text):
        if text.startswith("S-1-"):
            return text
        try:
            return ALIASES[text]
        except KeyError:
            raise OSError(0, "unknown", None, 1332) from None

    def open_mutex(name, sddl):
        state.mutex_calls.append(("open", name, sddl))
        if state.open_error is not None:
            raise state.open_error
        return 77

    def wait_mutex(handle, seconds):
        state.mutex_calls.append(("wait", seconds))
        return state.wait_result

    monkeypatch.setattr(winapi, "make_folder", make_folder)
    monkeypatch.setattr(winapi, "create_file", create_file)
    monkeypatch.setattr(winapi, "read_sddl", read_sddl)
    monkeypatch.setattr(winapi, "user_sid", lambda: ME)
    monkeypatch.setattr(winapi, "full_sid", full_sid)
    monkeypatch.setattr(winapi, "open_mutex", open_mutex)
    monkeypatch.setattr(winapi, "wait_mutex", wait_mutex)
    monkeypatch.setattr(winapi, "release_mutex", lambda h: state.mutex_calls.append(("release",)))
    monkeypatch.setattr(winapi, "close_handle", lambda h: state.mutex_calls.append(("close",)))
    monkeypatch.setattr(winfiles, "replace", replace)
    monkeypatch.setattr(winfiles, "rename", rename)
    return state


def make_pd(tmp_path):
    """가짜 `%ProgramData%`. `env` 를 `Store` 와 `read` 에 준다."""
    root = tmp_path / "ProgramData"
    root.mkdir()
    env = {"ProgramData": str(root)}
    return SimpleNamespace(
        env=env, root=root, folder=root / "rcm", file=root / "rcm" / "installed.json"
    )


def store(pd, **kw) -> installed.Store:
    clock = Clock()
    kw.setdefault("clock", clock)
    kw.setdefault("sleep", clock.sleep)
    kw.setdefault("stamp", lambda: "20261216T010203")
    return installed.Store(pd.env, **kw)


class Spawner:
    """워커 · 서버를 띄우는 척한다. `runs` 는 (돈 시간, 종료 코드 또는 예외)이고 다 쓰면
    종료 0 이다."""

    def __init__(self, clock: Clock, runs, output: bytes = b"") -> None:
        self.clock, self.runs, self.output = clock, list(runs), output
        self.started: list[float] = []
        self.ended: list[float] = []
        self.argv: list[list[str]] = []
        self.kwargs: list[dict] = []
        self.closed = 0

    def __call__(self, argv, **kwargs):
        assert len(self.started) < 20, "the keeper does not stop"
        self.started.append(self.clock.now)
        self.argv.append(list(argv))
        self.kwargs.append(kwargs)
        seconds, code = self.runs.pop(0) if self.runs else (0.0, 0)
        if isinstance(code, BaseException):
            self.ended.append(self.clock.now)
            raise code

        def wait():
            self.clock.now += seconds
            self.ended.append(self.clock.now)
            return code

        def close():
            self.closed += 1

        proc = SimpleNamespace(wait=wait, stdout=io.BytesIO(self.output), pid=4242)
        return SimpleNamespace(proc=proc, terminate=lambda: True, close=close)

    def waits(self) -> list[float]:
        return [b - a for a, b in zip(self.ended, self.started[1:], strict=False)]
