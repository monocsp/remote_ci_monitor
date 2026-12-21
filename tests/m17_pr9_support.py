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


def make_link(link: Path, target: Path) -> None:
    """`link` 를 `target` 폴더로 가는 링크(POSIX 는 심링크, Windows 는 권한이 없어도 되는 정션)로
    만든다. 둘 다 안 되면 시험을 건너뛴다."""
    import subprocess

    import pytest

    target.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        done = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=False
        )
        if done.returncode == 0:
            return
    pytest.skip("cannot make a link or a junction here")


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
        #: 작업 이름 → `task_check` 의 답(`ok` · `standby` · `problem`, 까닭). 없으면 `ok`
        self.checks: dict[str, tuple[str, str]] = {}
        self.check_configs: dict[str, tuple] = {}
        #: `/End` 가 받아들여졌다고 답하지만 작업이 그대로 돈다
        self.end_ignored = False
        #: `/Run` 이 받아들여지지 않는다
        self.run_refused = False
        #: 작업을 켜는 호출이 실패한다
        self.enable_fails = False
        #: 잠금을 쥔 직후에 부르는 것(잠금 아래의 일을 흉내 낸다)
        self.at_locks: list[Callable[[], None]] = []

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

    def task_check(self, label: str, configs) -> tuple[str, str]:
        self.calls.append((f"check:{label}",))
        self.check_configs[label] = tuple(configs)
        return self.checks.get(label, ("ok", ""))

    def task_set_enabled(self, label: str, enabled: bool) -> None:
        self._step(f"enable:{label}" if enabled else f"disable:{label}")
        if enabled and self.enable_fails:
            raise PermissionError(5, "denied")
        self.on[label] = enabled

    def task_end(self, label: str) -> bool:
        self._step(f"end:{label}")
        if not self.end_ignored:
            self.live.discard(label)
        return True

    def task_run(self, label: str) -> bool:
        self._step(f"run:{label}")
        if self.run_refused:
            return False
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
        for hook in self.at_locks:
            hook()

        def release() -> None:
            self.holding = False
            self.calls.append(("release",))

        def release_data() -> None:
            self.calls.append(("release_data",))

        release.release_data = release_data  # type: ignore[attr-defined]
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


# ── sshd 와 관리자 키 ────────────────────────────────────────────────────────

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIO9C5gQ0Yl1d3mW0m6Qp0m3p8q2fGZk1hQ1cV3x6yTzA"
PAIR = "ab12cd34ef56ab12cd34ef56ab12cd34"


class SshdWorld:
    """`win_sshd.run` 이 부르는 모든 바깥 일. 파일은 사전이다."""

    def __init__(self, *, feature: str | None = "absent", config: bytes | None = None) -> None:
        self.calls: list[str] = []
        self.state = feature
        self.files: dict[str, bytes] = {}
        if config is not None:
            self.files["sshd_config"] = config
        self.default = b"# default\nPort 22\nMatch Group x\n  X11Forwarding no\n"
        self.effective_map = {
            "passwordauthentication": "no",
            "kbdinteractiveauthentication": "no",
            "pubkeyauthentication": "yes",
        }
        self.rule = True
        self.start_makes_config = True
        self.profile = "Private, Domain"  # `narrow_firewall` 뒤에 규칙이 읽히는 범주
        self.effective_error: OSError | None = None

    def feature(self):
        self.calls.append("feature")
        return self.state

    def install_feature(self) -> None:
        self.calls.append("install_feature")
        self.state = "present"
        self.files.setdefault("sshd_config_default", self.default)

    def service_start(self) -> None:
        self.calls.append("service_start")
        if self.start_makes_config:
            self.files.setdefault("sshd_config", self.files["sshd_config_default"])

    def service_stop(self) -> None:
        self.calls.append("service_stop")

    def service_restart(self) -> None:
        self.calls.append("service_restart")

    def generate_host_keys(self) -> None:
        self.calls.append("host_keys")

    def service_auto(self) -> None:
        self.calls.append("service_auto")

    def read(self, name: str):
        return self.files.get(name)

    def write(self, name: str, data: bytes) -> None:
        self.calls.append(f"write:{name}")
        self.files[name] = data

    def delete(self, name: str) -> None:
        self.calls.append(f"delete:{name}")
        self.files.pop(name, None)

    def effective(self, user: str) -> dict[str, str]:
        self.calls.append("effective")
        if self.effective_error is not None:
            raise self.effective_error
        return dict(self.effective_map)

    def firewall_profile(self):
        self.calls.append("firewall_profile")
        return self.profile if self.rule else None

    def narrow_firewall(self) -> bool:
        self.calls.append("narrow_firewall")
        return self.rule


class KeyWorld:
    """`admin_key.apply` 가 부르는 모든 바깥 일."""

    def __init__(self, text: str | None = None) -> None:
        from datetime import UTC, datetime

        self.text = text
        self.calls: list[str] = []
        self.guarded: bool | None = True
        self.keeps_acl_open = False
        self.answer = True
        self.drop_line = False
        self.when = datetime(2026, 12, 21, 3, 0, 0, tzinfo=UTC)
        self.shown: list[str] = []

    def read(self):
        return self.text

    def write(self, text: str) -> None:
        self.calls.append("write")
        self.text = text

    def protect(self) -> None:
        self.calls.append("protect")

    def protected(self):
        return self.guarded

    def now(self):
        return self.when

    def confirm(self, text: str) -> bool:
        self.shown.append(text)
        return self.answer


def _remove_feature(self) -> None:
    self.calls.append("remove_feature")
    self.state = "absent"


SshdWorld.remove_feature = _remove_feature
