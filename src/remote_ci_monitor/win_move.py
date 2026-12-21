"""Windows 의 파일 옮기기(M17 §4.9 의 0~8, 결정 770 · 782).

옛 배치(`%USERPROFILE%` 아래 `.config` · `.local` · `.cache`)를 새 배치(`%LOCALAPPDATA%\\rcm`)로
옮긴다. **런타임은 옮기지 않는다** — 설치기의 승격된 단계만 한다. 이 모듈은 바깥 세계(작업
스케줄러 · 잠금 · 서버 · 이름 바꾸기)를 `world` 로 받아서 어느 OS 에서나 시험한다.

세계가 해야 하는 것(`remote_ci_monitor.elevated.RealWorld` 가 진짜를 한다):
`same_volume(a, b)`, `task_state(label)`(`Running` · `Ready` · `Disabled` · None),
`task_set_enabled(label, on)`, `task_end(label)`, `task_run(label)`, `task_retarget(label, config)`
(꺼진 채로 새 `--config` 로 등록), `idle()`(메인이 본 쪽 · 프로세스 트리 쪽: `idle` · `busy` ·
`unknown`), `take_locks()`(설정 잠금과 워커 세션 잠금 — 못 쥐면 None, 쥐면 놓는 함수),
`rename(src, dst)`, `now()`, `sleep(s)`.

표지 `.moving.json`(새 뿌리) 은 `{"v":1,"phase":…,"tasks":{라벨:켜져 있었나},"names":[남은 이름]}`
이고 임시 파일에 쓴 뒤 바꾼다. 읽을 수 없거나 믿을 수 없는 표지가 있으면 옮기지 않는다.
"""

from __future__ import annotations

import contextlib
import json
import os
import stat
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import paths, winfiles

MOVED_NOTE = "MOVED-TO-LOCALAPPDATA.txt"
FINISH_LINE = (
    "rcm did not finish moving its files to %LOCALAPPDATA%\\rcm; "
    "run the Windows installer again to finish"
)
#: 쉼을 다시 묻는 간격과 기다리는 시간(초)
POLL_SECONDS = 5.0
WAIT_SECONDS = 1800.0
TASK_CONFIG = {
    "com.remote-ci-monitor.worker": "worker.toml",
    "com.remote-ci-monitor.server": "server.toml",
}
_MARKER_MAX = 1 << 20
_LOCK_WHAT = "the configuration lock and the worker session lock"


@dataclass(frozen=True)
class Item:
    """옮길 이름 하나 — `old` 는 `%USERPROFILE%` 아래, `new` 는 새 뿌리 아래 상대 경로다."""

    name: str
    old: tuple[str, ...]
    new: tuple[str, ...]


def _items() -> tuple[Item, ...]:
    config = (".config", "rcm")
    worker = (".local", "share", "rcm-worker")
    found: list[Item] = []
    # 로그는 워커 데이터 폴더 안에 있었다 — 폴더째 옮기기 전에 로그 자리로 먼저 꺼낸다
    for log in (paths.KEEPER_LOG, paths.KEEPER_LOG + ".1"):
        found.append(Item(log, (*worker, log), ("logs", log)))
    for name in (
        "server.toml",
        "worker.toml",
        "client.toml",
        "client-version",
        "server-moved.json",
        "service",
    ):
        found.append(Item(name, (*config, name), ("config", name)))
    found.append(
        Item(
            "submissions.json",
            (".local", "state", "rcm", "submissions.json"),
            ("state", "submissions.json"),
        )
    )
    for name in ("clients", "follow.json", "workers"):
        found.append(Item(name, (".cache", "rcm", name), ("cache", name)))
    found.append(Item("rcm", (".local", "share", "rcm"), ("data",)))
    found.append(Item("rcm-worker", worker, ("worker",)))
    return tuple(found)


ITEMS = _items()
_BY_NAME = {i.name: i for i in ITEMS}


@dataclass(frozen=True)
class Spec:
    home: Path
    """`%USERPROFILE%` — 설치기가 승격 전에 푼 절대 경로"""
    local: Path
    """`%LOCALAPPDATA%`"""

    @property
    def root(self) -> Path:
        return self.local / paths.ROOT_NAME


@dataclass
class Result:
    code: int = 0
    lines: list[str] = field(default_factory=list)
    moved: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    skipped: bool = False
    """옮기지 않고 옛 배치를 쓴다(다른 볼륨)"""
    unfinished: bool = False
    """멈췄고 표지가 남아 있다 — 다시 실행하면 이어 간다"""


# ── 표지 ─────────────────────────────────────────────────────────────────────


def read_marker(root: Path) -> tuple[dict[str, Any] | None, str | None]:
    """`(문서, None)` · `(None, None)`(없음) · `(None, 까닭)`(읽을 수 없거나 믿을 수 없음)."""
    path = root / paths.MOVING_FILE
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None, None
    except OSError as e:
        return None, f"cannot be looked at ({e.strerror or e})"
    if not stat.S_ISREG(info.st_mode) or info.st_size > _MARKER_MAX:
        return None, "is not a plain small file"
    try:
        doc = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return None, "cannot be read"
    if not isinstance(doc, dict) or doc.get("phase") not in paths._PHASES:
        return None, "does not say a phase rcm knows"
    if not isinstance(doc.get("names"), list) or not isinstance(doc.get("tasks"), dict):
        return None, "does not list names and tasks"
    if not paths._trusted(doc):  # mutcheck: win-move-trusts-marker-names
        return None, "names something rcm does not move"
    return doc, None


def _write_marker(root: Path, doc: dict[str, Any]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    path = root / paths.MOVING_FILE
    tmp = root / (paths.MOVING_FILE + ".tmp")
    tmp.write_bytes(json.dumps(doc, indent=2).encode("utf-8"))
    winfiles.replace(tmp, path)


def _drop_marker(root: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        (root / paths.MOVING_FILE).unlink()


def unfinished_line(local: Path | str, states: dict[str, str | None]) -> str | None:
    """`enabling` 에서 멈췄고 켜져 있던 작업이 지금 꺼져 있으면 「다시 실행해 끝내라」(WM174)."""
    doc, why = read_marker(Path(local) / paths.ROOT_NAME)
    if doc is None or why is not None or doc["phase"] != paths.PHASE_ENABLING:
        return None
    for label, was_on in doc["tasks"].items():
        off = states.get(label) == "Disabled"  # mutcheck: win-unfinished-move-on-task
        if was_on and off:
            return FINISH_LINE
    return None


def unfinished_now(local: Path | str, state_of: Any) -> str | None:
    """`unfinished_line` 에 작업의 지금 상태를 읽어 넣는다. 표지가 `enabling` 이 아니면 작업을 읽지
    않는다. 읽지 못한 작업은 모르는 것이라 말하지 않는다."""
    doc, why = read_marker(Path(local) / paths.ROOT_NAME)
    if doc is None or why is not None or doc["phase"] != paths.PHASE_ENABLING:
        return None
    states: dict[str, str | None] = {}
    for label in doc["tasks"]:
        try:
            states[label] = state_of(label)
        except (OSError, ValueError):
            states[label] = None
    return unfinished_line(local, states)


# ── 미리 보기 ────────────────────────────────────────────────────────────────


def _strings(value: Any, prefix: str = "") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(value, str):
        found.append((prefix, value))
    elif isinstance(value, dict):
        for key, item in value.items():
            found += _strings(item, f"{prefix}.{key}" if prefix else str(key))
    elif isinstance(value, list):
        for item in value:
            found += _strings(item, prefix)
    return found


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _inside(path: str, folder: Path) -> bool:
    base = _norm(folder)
    here = _norm(path)
    return here == base or here.startswith(base + os.sep)


def _expand(value: str, home: Path) -> str | None:
    if value == "~" or value.startswith(("~/", "~\\")):
        return str(home / value[2:])
    if os.path.isabs(value) or (len(value) > 2 and value[1] == ":" and value[2] in "/\\"):
        return value
    return None


def _kept_by_config(spec: Spec) -> tuple[dict[str, str], str | None]:
    """설정에 사람이 적은 경로가 가리키는 이름 → 그 파일과 키. 못 읽으면 까닭(옮기지 않는다)."""
    kept: dict[str, str] = {}
    config = spec.home / ".config" / "rcm"
    for file in ("worker.toml", "server.toml", "client.toml"):
        path = config / file
        try:
            doc = tomllib.loads(path.read_bytes().decode("utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as e:
            return kept, f"{path} cannot be read ({getattr(e, 'strerror', None) or e})"
        for key, value in _strings(doc):
            target = _expand(value, spec.home)
            if target is None:
                continue
            for item in ITEMS:
                if _inside(target, spec.home.joinpath(*item.old)):
                    kept.setdefault(item.name, f"{file} {key}")
    return kept, None


def _handover_leftover(spec: Spec) -> str | None:
    """넘김이 데이터 폴더 곁에 둔 `<폴더>.before-<id>` 는 넘김이 안 끝났다는 뜻이다 — 폴더를 옮기면
    넘김이 되돌릴 자리를 잃는다. `.failed-<id>` 는 사람이 보라고 남긴 것이라 그 자리에 둔다."""
    share = spec.home / ".local" / "share"
    for name in ("rcm", "rcm-worker"):
        for found in sorted(share.glob(f"{name}.before-*")):
            return (
                f"{found} is left by a handover that is not finished; rcm moves nothing until it "
                "is finished or you delete that folder, then run the Windows installer again"
            )
    return None


def _plan(spec: Spec) -> tuple[list[str], list[str], str | None]:
    """옮길 이름과 안내 줄. 둘 다 있는 이름은 건드리지 않고 말한다(WM68)."""
    kept, why = _kept_by_config(spec)
    if why is not None:
        return [], [why], why
    if (busy := _handover_leftover(spec)) is not None:
        return [], [busy], busy
    lines: list[str] = []
    names: list[str] = []
    for item in ITEMS:
        old = spec.home.joinpath(*item.old)
        new = spec.root.joinpath(*item.new)
        if not os.path.lexists(old):
            continue
        if item.name in kept:
            lines.append(
                f"{item.name} stays where it is: {kept[item.name]} points into it "
                "(the settings file was not changed)"
            )
        elif os.path.lexists(new):
            lines.append(
                f"{item.name} is in both {old} and {new}; the old one was not moved "
                "(delete or move it yourself)"
            )
        else:
            names.append(item.name)
    return names, lines, None


# ── 일 ───────────────────────────────────────────────────────────────────────


class _Stop(Exception):
    def __init__(self, *lines: str, keep: bool = True) -> None:
        super().__init__(lines[0] if lines else "")
        self.lines = lines
        self.keep = keep


def _tasks_now(world: Any, labels: list[str]) -> dict[str, str | None]:
    return {label: world.task_state(label) for label in labels}


def run(spec: Spec, world: Any) -> Result:
    """옮기기 한 번. 표지가 있으면 이어 하고, 없으면 새로 시작한다."""
    res = Result()
    root = spec.root
    doc, why = read_marker(root)
    if why is not None:
        res.code = 1
        res.lines.append(
            f"{root / paths.MOVING_FILE} {why}; rcm does not move anything. "
            "To go on, delete that file and run the Windows installer again"
        )
        return res
    created = False
    started: dict[str, str | None] = {}
    if doc is None:
        names, notes, why = _plan(spec)
        res.lines += notes
        if why is not None:
            res.code = 1
            res.lines.append("nothing was moved")
            return res
        if not names:
            return res
        if not world.same_volume(spec.home, spec.local):
            res.skipped = True
            res.lines.append(
                f"{spec.home} and {spec.local} are on different volumes, so rcm's files stay "
                "where they are and rcm keeps using the old places"
            )
            return res
        tasks = {}
        for label in paths.TASK_NAMES:
            state = world.task_state(label)
            if state is not None:
                tasks[label] = state != "Disabled"
                started[label] = state
        doc = {"v": 1, "phase": paths.PHASE_WAITING, "tasks": tasks, "names": names}
        _write_marker(root, doc)
        created = True
        res.changed.append("wrote the moving marker")
    else:
        started = _tasks_now(world, list(doc["tasks"]))
    release = None
    try:
        if doc["phase"] == paths.PHASE_WAITING:
            _wait_and_stop(world, doc, started, res)
            doc["phase"] = paths.PHASE_MOVING
            _write_marker(root, doc)  # mutcheck: win-paths-move-before-marker
        elif doc["phase"] == paths.PHASE_MOVING:
            _make_sure_off(world, doc, res)
        if doc["phase"] == paths.PHASE_MOVING:
            release = world.take_locks()
            if release is None:
                raise _Stop(
                    f"cannot take {_LOCK_WHAT}: another rcm process is changing the files; "
                    "nothing was moved, run the Windows installer again",
                    keep=not created,
                )
            _move_names(spec, world, doc, res)
            _retarget(spec, world, doc, res)
            _note_and_enable(spec, doc, res)
            _write_marker(root, doc)
            release()
            release = None
        _enable_again(world, doc, res)
        _drop_marker(root)
    except _Stop as stop:
        if release is not None:
            release()
        res.code = 1
        res.lines += stop.lines
        if created and not stop.keep:
            _drop_marker(root)
            _give_back(world, doc, started, res)  # mutcheck: win-move-leaves-tasks-disabled
        else:
            res.unfinished = True
        return res
    except OSError as e:
        if release is not None:
            release()
        res.code = 1
        res.unfinished = True
        res.lines.append(
            f"cannot go on moving rcm's files ({e.strerror or e}); the worker task stays off — "
            "run the installer again, it continues from here"
        )
        return res
    return res


def _make_sure_off(world: Any, doc: dict[str, Any], res: Result) -> None:
    for label in doc["tasks"]:
        state = world.task_state(label)
        if state is not None and state != "Disabled":
            world.task_set_enabled(label, False)
            res.changed.append(f"turned the task {label} off")
        if world.task_state(label) == "Running":
            world.task_end(label)
            res.changed.append(f"ended the task {label}")


def _wait_and_stop(
    world: Any, doc: dict[str, Any], started: dict[str, str | None], res: Result
) -> None:
    running = [label for label, state in started.items() if state == "Running"]
    if running:
        deadline = world.now() + WAIT_SECONDS
        while True:
            main, tree = world.idle()
            if main == "idle" and tree == "idle":  # mutcheck: win-worker-move-without-idle
                break
            if world.now() >= deadline:
                raise _Stop(
                    "this worker is running a job; run the installer again later",
                    keep=False,
                )
            world.sleep(POLL_SECONDS)
    for label in doc["tasks"]:
        state = world.task_state(label)
        if state is not None and state != "Disabled":
            world.task_set_enabled(label, False)
            res.changed.append(f"turned the task {label} off")
        if state == "Running" or world.task_state(label) == "Running":
            world.task_end(label)
            res.changed.append(f"ended the task {label}")
        if world.task_state(label) == "Running":
            raise _Stop(
                f"the task {label} still runs after it was ended; nothing was moved",
                keep=False,
            )


def _move_names(spec: Spec, world: Any, doc: dict[str, Any], res: Result) -> None:
    for name in list(doc["names"]):
        item = _BY_NAME[name]
        old = spec.home.joinpath(*item.old)
        new = spec.root.joinpath(*item.new)
        has_old, has_new = os.path.lexists(old), os.path.lexists(new)
        if has_old and has_new:
            raise _Stop(
                f"{name} is in both {old} and {new}; rcm moves nothing more. Look at both, "
                "remove or move the one you do not want, then run the Windows installer again"
            )
        if has_old:
            new.parent.mkdir(parents=True, exist_ok=True)
            try:
                world.rename(old, new)
            except OSError as e:
                raise _Stop(
                    f"cannot move {old} ({e.strerror or e}); the worker task stays off. "
                    "Run the installer again, it continues from here"
                ) from None
            res.moved.append(name)
            res.changed.append(f"moved {name}")
        elif not has_new:
            res.lines.append(f"{name} is in neither place; nothing to move")
        doc["names"].remove(name)
        _write_marker(spec.root, doc)


def _retarget(spec: Spec, world: Any, doc: dict[str, Any], res: Result) -> None:
    for label in doc["tasks"]:
        file = TASK_CONFIG.get(label)
        if file is None or world.task_state(label) is None:
            continue
        try:
            world.task_retarget(label, spec.root / "config" / file)
        except OSError as e:
            raise _Stop(
                f"cannot register the task {label} with the new place ({e.strerror or e}); "
                "it stays off. Run the installer again, it continues from here"
            ) from None
        res.changed.append(f"registered the task {label} off, with the new place")


def _note_and_enable(spec: Spec, doc: dict[str, Any], res: Result) -> None:
    note = spec.home / ".config" / "rcm" / MOVED_NOTE
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(
        "rcm moved its files to %LOCALAPPDATA%\\rcm. Nothing here is read any more; this "
        "folder can be deleted.\n",
        encoding="utf-8",
    )
    doc["phase"] = paths.PHASE_ENABLING


def _enable_again(world: Any, doc: dict[str, Any], res: Result) -> None:
    """7: 켜져 있던 작업만 켜고, 이미 돌고 있지 않을 때만 시작한다."""
    for label, was_on in doc["tasks"].items():
        if not was_on or world.task_state(label) is None:
            continue
        if world.task_state(label) == "Disabled":
            world.task_set_enabled(label, True)
            res.changed.append(f"turned the task {label} on")
        if world.task_state(label) != "Running":
            world.task_run(label)
            res.changed.append(f"started the task {label}")


def _give_back(
    world: Any, doc: dict[str, Any], started: dict[str, str | None], res: Result
) -> None:
    """이번 실행이 만든 표지를 지웠다 — 작업을 이번 실행의 시작 때 상태로 돌린다."""
    for label, was in started.items():
        if was is None or was == "Disabled":
            continue
        if world.task_state(label) == "Disabled":
            world.task_set_enabled(label, True)
        if was == "Running" and world.task_state(label) != "Running":
            world.task_run(label)
