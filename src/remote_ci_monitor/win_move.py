"""Windows 의 파일 옮기기(M17 §4.9 의 0~8, 결정 770 · 782).

옛 배치(`%USERPROFILE%` 아래 `.config` · `.local` · `.cache`)를 새 배치(`%LOCALAPPDATA%\\rcm`)로
옮긴다. **런타임은 옮기지 않는다** — 설치기의 승격된 단계만 한다. 이 모듈은 바깥 세계(작업
스케줄러 · 잠금 · 서버 · 이름 바꾸기)를 `world` 로 받아서 어느 OS 에서나 시험한다.

세계가 해야 하는 것(`remote_ci_monitor.elevated.RealWorld` 가 진짜를 한다):
`same_volume(a, b)`, `task_state(label)`(`Running` · `Ready` · `Disabled` · None),
`task_check(label, configs)`(그 작업이 rcm 이 등록한 그대로인가 — `ok` · `standby` · `problem`),
`task_set_enabled(label, on)`, `task_end(label)`, `task_run(label)`, `task_retarget(label, config)`
(꺼진 채로 새 `--config` 로 등록), `idle()`(메인이 본 쪽 · 프로세스 트리 쪽: `idle` · `busy` ·
`unknown`), `take_locks()`(설정 잠금 · 워커 세션 잠금 · 넘김 잠금 — 못 쥐면 None, 쥐면 놓는 함수),
`rename(src, dst)`, `now()`, `sleep(s)`.

표지 `.moving.json`(새 뿌리) 은 `{"v":1,"phase":…,"tasks":{라벨:켜져 있었나},"names":[남은 이름],
"planned":[계획한 이름]}` 이고 임시 파일에 쓴 뒤 바꾼다. **표지는 복구의 입력이지 권한이 아니다**
(P-c): 읽을 수 없거나 믿을 수 없는 표지가 있으면 옮기지 않고, 믿는 표지도 작업을 건드리기 전에
작업의 XML 이 rcm 이 등록한 그대로인지(허락한 바뀜만 빼고) 본다. 이어 하는 실행은 쉼 · 넘김 ·
잠금을 다시 본다 — 단계가 지났다는 글을 믿고 건너뛰지 않는다.
"""

from __future__ import annotations

import contextlib
import json
import os
import secrets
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
#: 끝낸 작업이 멈춘 것을 읽는 데 기다리는 시간(초)과 켠 작업이 도는 것을 읽는 횟수
END_SECONDS = 30.0
START_LOOKS = 6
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
    deferred: list[str] = field(default_factory=list)
    """파일은 옮겼고 작업은 꺼 둔 채다 — 작업 단계가 최종 등록으로 켜고 `finish` 가 표지를 지운다"""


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
    if not isinstance(doc, dict) or doc.get("v") != 1:
        return None, "is not a version rcm knows"
    if doc.get("phase") not in paths._PHASES:
        return None, "does not say a phase rcm knows"
    if not isinstance(doc.get("names"), list) or not isinstance(doc.get("tasks"), dict):
        return None, "does not list names and tasks"
    if not paths._trusted(doc):  # mutcheck: win-move-trusts-marker-names
        return None, "names something rcm does not move"
    if doc["phase"] == paths.PHASE_ENABLING and doc["names"]:
        return None, "says the move is done but still lists names to move"
    return doc, None


def _link_in(base: Path, parts: tuple[str, ...] = ()) -> Path | None:
    """`base` 와 그 아래 `parts` 를 따라가며 처음 만나는 링크 · 정션(있는 것만). 따라가지 않는다
    (A3)."""
    here = base
    for step in (None, *parts):
        if step is not None:
            here = here / step
        if os.path.lexists(here) and winfiles.is_reparse(here):
            return here
    return None


def _roots_problem(spec: Spec) -> str | None:
    home, local = spec.home.parts, spec.local.parts
    inside = len(local) > len(home) and [os.path.normcase(p) for p in local[: len(home)]] == [
        os.path.normcase(p) for p in home
    ]
    if inside:  # 프로필 아래의 `AppData` 같은 가운데 마디도 본다(HIGH-3)
        links = (_link_in(spec.home, (*local[len(home) :], paths.ROOT_NAME)),)
    else:
        links = (_link_in(spec.home), _link_in(spec.local, (paths.ROOT_NAME,)))
    for found in links:
        if found is not None:
            return f"{found} is a link, not a folder; rcm does not move anything through it"
    return None


def _write_marker(root: Path, doc: dict[str, Any]) -> None:
    if os.path.lexists(root) and winfiles.is_reparse(root):
        raise OSError(f"{root} is a link")
    root.mkdir(parents=True, exist_ok=True)
    path = root / paths.MOVING_FILE
    tmp = _exclusive_temp(root, paths.MOVING_FILE)
    try:
        with os.fdopen(tmp[0], "wb") as f:
            f.write(json.dumps(doc, indent=2).encode("utf-8"))
        winfiles.replace(tmp[1], path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp[1].unlink()
        raise


def _exclusive_temp(folder: Path, stem: str) -> tuple[int, Path]:
    """무작위 이름의 새 임시 파일을 **새로** 만든다 — 있던 파일이나 링크 위에 쓰지 않는다(A3)."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    path = folder / f".{stem}.{secrets.token_hex(8)}.tmp"
    return os.open(path, flags, 0o600), path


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


#: 넘김이 두는 기록 — 워커 데이터 쪽(받는 쪽의 러너)과 서버 데이터 쪽(내보내는 쪽 · 받는 쪽).
#: 이름은 `become.RUN_FILE` · `handover.IN_FILE` · `handover.MARKER_FILE` 과 같은 글자다
#: (시험이 맞춘다)
_WORKER_RECORDS = ("handover-run.json",)
_SERVER_RECORDS = ("handover-in.json", "handed-over.json")


def _handover_busy(spec: Spec) -> str | None:
    """넘김이 끝나지 않았다는 흔적 — 있으면 까닭. 새 자리와 옛 자리 둘 다 본다(이어 하는 실행도
    같다). `<폴더>.before-<id>` 는 넘김이 되돌릴 자리를 잃지 않게 두는 옛 데이터이고, 러너의 기록
    (`handover-run.json`)은 받는 쪽이 도는 중이라는 뜻이며, `handover-in.json` · `handed-over.json`
    은 서버 쪽의 넘김이 아직 안 끝났거나 은퇴한 서버라는 뜻이다. `.failed-<id>` 는 사람이 보라고
    남긴 것이라 그 자리에 둔다."""
    share = spec.home / ".local" / "share"
    for folder, records in (
        (share / "rcm-worker", _WORKER_RECORDS),
        (spec.root / "worker", _WORKER_RECORDS),
        (share / "rcm", _SERVER_RECORDS),
        (spec.root / "data", _SERVER_RECORDS),
    ):
        for name in records:
            if os.path.lexists(folder / name):
                return (
                    f"{folder / name} says a handover has not finished; rcm moves nothing until "
                    "it is finished or cancelled, then run the Windows installer again"
                )
    for base, names in ((share, ("rcm", "rcm-worker")), (spec.root, ("data", "worker"))):
        for name in names:
            for found in sorted(base.glob(f"{name}.before-*")):
                return (
                    f"{found} is left by a handover that is not finished; rcm moves nothing "
                    "until it is finished or you delete that folder, then run the Windows "
                    "installer again"
                )
    return None


def _plan(spec: Spec) -> tuple[list[str], list[str], str | None]:
    """옮길 이름과 안내 줄. 둘 다 있는 이름은 건드리지 않고 말한다(WM68). 링크인 이름 · 링크 폴더
    아래의 이름은 옮기지 않고 멈춘다(A3)."""
    kept, why = _kept_by_config(spec)
    if why is not None:
        return [], [why], why
    if (busy := _handover_busy(spec)) is not None:
        return [], [busy], busy
    lines: list[str] = []
    names: list[str] = []
    for item in ITEMS:
        old = spec.home.joinpath(*item.old)
        new = spec.root.joinpath(*item.new)
        if not os.path.lexists(old):
            continue
        if (found := _item_link(spec, item)) is not None:
            why = f"{found} is a link; rcm does not move it or what is behind it"
            return [], [why], why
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


def _item_link(spec: Spec, item: Item) -> Path | None:
    """옮길 이름의 옛 자리(집부터 그 이름까지 모든 마디)와 새 자리의 위(새 뿌리부터 부모까지)에
    링크가 있으면 그 경로(A3)."""
    return _link_in(spec.home, item.old) or _link_in(spec.root, item.new[:-1])


def final_path(
    spec: Spec, name: str, *, same_volume: bool = True, scheduled: bool | None = None
) -> Path:
    """이 이름이 옮기기가 끝난 뒤에 있을 자리. 설치기가 작업 · 키 받기 요청에 **끝난 뒤의 경로**를
    싣는다(C1). `scheduled` 는 요청이 옮기기를 싣는가 — 거짓이면 아무것도 옮기지 않으니 런타임이
    읽을 자리(`paths` 의 고르기와 같다: 새 자리에 있으면 새 자리, 아니면 옛 자리)다. 두 자리에 다
    있으면 런타임이 새 자리를 읽으므로 새 자리다. 표지가 있으면 표지의 `planned` 가 계획이다."""
    item = _BY_NAME[name]
    old = spec.home.joinpath(*item.old)
    new = spec.root.joinpath(*item.new)
    if not os.path.lexists(old) or os.path.lexists(new):
        return new  # 옛 것이 없거나 둘 다 있으면 런타임은 새 자리를 읽는다
    if scheduled is False:
        return old
    doc, why = read_marker(spec.root)
    if why is not None:
        return old
    if doc is not None:
        planned = doc.get("planned", doc["names"])
        return new if name in planned else old
    if not same_volume:
        return old
    names, _lines, bad = _plan(spec)
    return new if bad is None and name in names else old


# ── 일 ───────────────────────────────────────────────────────────────────────


class _Stop(Exception):
    def __init__(self, *lines: str, keep: bool = True) -> None:
        super().__init__(lines[0] if lines else "")
        self.lines = lines
        self.keep = keep


def _old_config(spec: Spec, label: str) -> Path:
    return spec.home / ".config" / "rcm" / TASK_CONFIG[label]


def _new_config(spec: Spec, label: str) -> Path:
    return spec.root / "config" / TASK_CONFIG[label]


def _expect(spec: Spec, label: str, phase: str) -> tuple[Path, ...]:
    """이 단계에서 작업이 읽어도 되는 설정 경로. 기다리는 중에는 옛 자리뿐이고, 옮기는 중에는 다시
    등록한 뒤 죽었을 수 있어 새 자리도 되며, 켜는 단계에는 새 자리뿐이다(A4)."""
    old, new = _old_config(spec, label), _new_config(spec, label)
    if phase == paths.PHASE_WAITING:
        return (old,)
    return (new,) if phase == paths.PHASE_ENABLING else (old, new)


def _check_tasks(spec: Spec, world: Any, labels: Any, phase: str) -> None:
    """작업을 만지기 전에 — 이름이 같아도 rcm 이 등록한 그 작업이 아니면 아무것도 건드리지 않고
    멈춘다. 표지의 이름은 입력일 뿐이다(A4 · P-c)."""
    for label in labels:
        if world.task_state(label) is None:
            continue
        kind, why = world.task_check(label, _expect(spec, label, phase))
        if kind != "ok":
            raise _Stop(
                f"the task {label} is not what rcm registered ({why}); rcm did not change it or "
                "move anything more. Look at the task, then run the Windows installer again"
            )


def _tasks_now(world: Any, labels: list[str]) -> dict[str, str | None]:
    return {label: world.task_state(label) for label in labels}


def _start(spec: Spec, world: Any, res: Result, started: dict[str, str | None]) -> dict | None:
    """새 옮기기의 계획 — 표지를 쓰기 **전에** 링크 · 넘김 · 작업을 본다. 옮길 것이 없으면 None."""
    names, notes, why = _plan(spec)
    res.lines += notes
    if why is not None:
        res.code = 1
        res.lines.append("nothing was moved")
        return None
    if not names:
        return None
    if not world.same_volume(spec.home, spec.local):
        res.skipped = True
        res.lines.append(
            f"{spec.home} and {spec.local} are on different volumes, so rcm's files stay "
            "where they are and rcm keeps using the old places"
        )
        return None
    tasks: dict[str, bool] = {}
    for label in paths.TASK_NAMES:
        state = world.task_state(label)
        if state is None:
            continue
        if state not in ("Running", "Ready", "Disabled"):
            raise _Stop(
                f"the task {label} is {state}, so rcm cannot tell whether it is safe to move; "
                "nothing was moved. Try again in a minute",
                keep=False,
            )
        kind, why = world.task_check(label, _expect(spec, label, paths.PHASE_WAITING))
        if kind == "standby":
            res.lines.append(f"the task {label} is a stand-by task; rcm leaves it as it is")
            continue
        if kind != "ok":
            raise _Stop(
                f"the task {label} is not what rcm registered ({why}); nothing was moved. "
                "Look at the task, then run the Windows installer again",
                keep=False,
            )
        tasks[label] = state != "Disabled"
        started[label] = state
    return {
        "v": 1,
        "phase": paths.PHASE_WAITING,
        "tasks": tasks,
        "names": list(names),
        "planned": list(names),
    }


def run(spec: Spec, world: Any, defer: tuple[str, ...] = ()) -> Result:
    """옮기기 한 번. 표지가 있으면 이어 하고, 없으면 새로 시작한다. `defer` 의 작업은 작업 단계가
    최종 등록으로 켜고 시작한다 — 파일을 옮긴 뒤 꺼 둔 채 두고 표지를 남긴다(`finish` 가 지운다)."""
    res = Result()
    root = spec.root
    if (bad := _roots_problem(spec)) is not None:
        res.code = 1
        res.lines += [bad, "nothing was moved"]
        return res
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
    release = None
    try:
        if doc is None:
            doc = _start(spec, world, res, started)
            if doc is None:
                return res
            _write_marker(root, doc)
            created = True
            res.changed.append("wrote the moving marker")
        else:
            started = _tasks_now(world, list(doc["tasks"]))
        phase = doc["phase"]
        # 이어 하는 실행은 표지가 말하는 단계를 믿지 않고 지금을 다시 본다 — 작업 · 쉼 · 넘김 · 잠금
        _check_tasks(spec, world, doc["tasks"], phase)
        if phase in (paths.PHASE_WAITING, paths.PHASE_MOVING):
            if (busy := _handover_busy(spec)) is not None:
                raise _Stop(busy, keep=not created)
            _wait_and_stop(world, doc, res)
            if phase == paths.PHASE_WAITING:
                doc["phase"] = paths.PHASE_MOVING
                _write_marker(root, doc)  # mutcheck: win-paths-move-before-marker
            release = world.take_locks()
            if release is None:
                raise _Stop(
                    f"cannot take {_LOCK_WHAT}: another rcm process is changing the files; "
                    "nothing was moved, run the Windows installer again",
                    keep=not created,
                )
            if (busy := _handover_busy(spec)) is not None:  # 잠금 아래에서 다시
                raise _Stop(busy, keep=not created)
            _move_names(spec, world, doc, res, release)
            _retarget(spec, world, doc, res)
            _note_and_enable(spec, doc)
            _write_marker(root, doc)
            release()
            release = None
        else:
            _check_planned_moved(spec, doc)
        res.deferred = [label for label in doc["tasks"] if label in defer]
        problems = _enable_again(world, doc, res, skip=res.deferred)
        if problems:
            raise _Stop(*problems)
        if not res.deferred:
            _drop_marker(root)
    except _Stop as stop:
        if release is not None:
            release()
        res.code = 1
        res.lines += stop.lines
        if created and not stop.keep:
            problems = _give_back(world, started)  # mutcheck: win-move-leaves-tasks-disabled
            if problems:  # 되돌리지 못했다 — 표지를 남겨 다시 실행이 이어 가게 한다(C6)
                res.lines += problems
                res.unfinished = True
            else:
                _drop_marker(root)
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


def finish(spec: Spec, world: Any) -> Result:
    """작업 단계가 끝난 뒤 — 켜는 단계의 표지를 읽고 켜 있어야 할 작업이 켜져 돌고 있는지 **상태를
    읽어** 확인한 뒤에야 표지를 지운다(C6). 표지가 없으면 할 일이 없다."""
    res = Result()
    doc, why = read_marker(spec.root)
    if why is not None:
        res.code = 1
        res.lines.append(f"{spec.root / paths.MOVING_FILE} {why}; it was not cleared")
        return res
    if doc is None:
        return res
    try:
        if doc["phase"] != paths.PHASE_ENABLING:
            raise _Stop("rcm did not finish moving its files; run the Windows installer again")
        _check_tasks(spec, world, doc["tasks"], paths.PHASE_ENABLING)
        problems = _enable_again(world, doc, res, skip=[])
        if problems:
            raise _Stop(*problems)
        _drop_marker(spec.root)
    except _Stop as stop:
        res.code = 1
        res.unfinished = True
        res.lines += stop.lines
    except OSError as e:
        res.code = 1
        res.unfinished = True
        res.lines.append(f"cannot finish moving rcm's files ({e.strerror or e}); run it again")
    return res


def _check_planned_moved(spec: Spec, doc: dict[str, Any]) -> None:
    """켜는 단계의 표지는 옮기기가 끝났다는 뜻일 뿐 — 계획한 이름이 옛 자리에 남아 있으면 끝난 것이
    아니다(A4)."""
    for name in doc.get("planned", ()):
        old = spec.home.joinpath(*_BY_NAME[name].old)
        if os.path.lexists(old):
            raise _Stop(
                f"{old} is still in the old place although the marker says the move is done; "
                "rcm changed no task. Look at it, then run the Windows installer again"
            )


def _idle_now(world: Any) -> bool:
    main, tree = world.idle()
    return main == "idle" and tree == "idle"  # mutcheck: win-worker-move-without-idle


_KNOWN_STATES = ("Running", "Ready", "Disabled")


def _unknown_state(world: Any, labels: list[str]) -> str | None:
    """있는 작업 가운데 상태를 읽지 못했거나 낯선 것이 있으면 그 줄(P-b: 모르면 멈춘다)."""
    for label in labels:
        state = world.task_state(label)
        if state not in _KNOWN_STATES:
            return (
                f"the task {label} is {state or 'unreadable'}, so rcm cannot tell whether it is "
                "stopped; nothing was changed. Try again in a minute"
            )
    return None


def _wait_and_stop(world: Any, doc: dict[str, Any], res: Result) -> None:
    """작업을 끝내기 **전에** 넘김 잠금만 먼저 쥔다 — 워커의 데이터 폴더가 어디든 넘김 러너가 쥐고
    있으면 물러난다(작업을 끝내면 그 잠금이 풀려 뒤의 잠금이 성공해 버린다, HIGH-14). 쥐는 쪽이 없는
    세계(`take_handover_lock` 이 없는)에서는 아무것도 하지 않는다."""
    take = getattr(world, "take_handover_lock", None)
    early = take() if take is not None else True
    if early is None:
        raise _Stop(
            "a handover runner holds the handover lock; nothing was changed. Run the Windows "
            "installer again when the handover has finished",
            keep=False,
        )
    try:
        _stop_tasks(world, doc, res)
    finally:
        if callable(early):
            early()


def _stop_tasks(world: Any, doc: dict[str, Any], res: Result) -> None:
    """돌고 있는 작업이 있으면 **쉬기를 기다리고 → 끄고 → 다시 쉬는지 보고 → 끝낸다**. 끈 뒤에 쉬지
    않으면 다시 켜고 기다린다(끄는 사이에 일이 들어올 수 있다). 끝낸 뒤 멈춘 것을 상태로 읽는다(C2).
    돌고 있는 것이 없으면 아무것도 하지 않는다 — 켜져 있는 채 놓인 작업만 끈다. 끄거나 끝낸 뒤
    상태가 낯설거나 읽히지 않으면 멈춘다(R7)."""
    deadline = world.now() + WAIT_SECONDS
    while True:
        states = _tasks_now(world, list(doc["tasks"]))
        present = [label for label, state in states.items() if state is not None]
        if (why := _unknown_state(world, present)) is not None:
            raise _Stop(why, keep=False)
        running = [
            label
            for label, state in states.items()
            if state == "Running" or (state == "Disabled" and _alive(world, label) is not False)
        ]
        if running and not _idle_now(world):
            _wait_or_give_up(world, deadline)
            continue
        turned = []
        for label, state in states.items():
            if state is not None and state != "Disabled":
                world.task_set_enabled(label, False)
                res.changed.append(f"turned the task {label} off")
                turned.append(label)
        after = _tasks_now(world, list(doc["tasks"]))
        if any(after[label] not in _KNOWN_STATES for label in present):
            _turn_back_on(world, doc, res, turned)
            raise _Stop(
                "a task did not report its state after it was turned off, so rcm cannot tell "
                "whether it is safe; nothing was changed. Try again in a minute",
                keep=False,
            )
        still = [label for label, state in after.items() if state == "Running"]
        # 끄는 사이 일이 들어왔다 — 켜 두었던 것은 다시 켠다
        if (running or still) and not _idle_now(world):
            _turn_back_on(world, doc, res, turned)
            _wait_or_give_up(world, deadline)
            continue
        # 끈 작업은 상태가 `Disabled` 로만 읽힐 수 있다 — 끄기 전에 돌던 작업은 모두 끝낸다
        for label in dict.fromkeys([*running, *still]):
            ended = world.task_end(label)
            res.changed.append(f"ended the task {label}")
            if ended is False and _alive(world, label) is not False:
                raise _Stop(
                    f"the task {label} did not accept the end request and still runs; "
                    "nothing was moved",
                    keep=False,
                )
        _wait_ended(world, list(dict.fromkeys([*running, *still])))
        return


def alive(world: Any, label: str) -> bool | None:
    return _alive(world, label)


def _alive(world: Any, label: str) -> bool | None:
    """작업의 돌고 있는 인스턴스가 있나. 세계가 `task_alive` 를 주면 그것(끈 작업도 본다), 아니면
    상태가 `Running` 인가. 모르면 None."""
    look = getattr(world, "task_alive", None)
    if look is not None:
        return look(label)
    state = world.task_state(label)
    return None if state not in _KNOWN_STATES else state == "Running"


def _turn_back_on(world: Any, doc: dict[str, Any], res: Result, turned: list[str]) -> None:
    for label in turned:
        if doc["tasks"].get(label):
            world.task_set_enabled(label, True)
            res.changed.append(f"turned the task {label} on again (a job came in)")


def _wait_or_give_up(world: Any, deadline: float) -> None:
    if world.now() >= deadline:
        raise _Stop("this worker is running a job; run the installer again later", keep=False)
    world.sleep(POLL_SECONDS)


def _wait_ended(world: Any, labels: list[str]) -> None:
    end = world.now() + END_SECONDS
    for label in labels:
        while (alive := _alive(world, label)) is True:
            if world.now() >= end:
                raise _Stop(
                    f"the task {label} still runs after it was ended; nothing was moved",
                    keep=False,
                )
            world.sleep(1.0)
        if alive is None:
            raise _Stop(
                f"the task {label} did not report that it stopped; nothing was moved",
                keep=False,
            )


def quiesce(world: Any, label: str, state: str) -> Result:
    """옮기지 않는 교체(R1): 도는 워커 작업 하나를 옮기기와 같은 규칙 — 쉬기를 기다림 → 끔 → 다시
    쉬는지 봄 → 끝냄 → 멈춘 것을 읽음 — 으로 멈춘다. 멈추지 못하면 켜 두었던 작업을 다시 켜고
    `code` 1 이다. 도는 작업이 아니면 아무것도 하지 않는다."""
    res = Result()
    if state != "Running":
        return res
    try:
        _wait_and_stop(world, {"tasks": {label: True}}, res)
    except _Stop as stop:
        res.code = 1
        res.lines += stop.lines
        if problems := _give_back(world, {label: state}):
            res.lines += problems[:-1]  # 「표지가 남는다」는 옮기기의 말이다
    return res


def _make_parent(spec: Spec, item: Item) -> None:
    new = spec.root.joinpath(*item.new)
    if (found := _link_in(spec.root, item.new[:-1])) is not None:
        raise _Stop(f"{found} is a link; rcm does not move into it. The task stays off")
    new.parent.mkdir(parents=True, exist_ok=True)
    if (found := _link_in(spec.root, item.new[:-1])) is not None:  # 만드는 사이에 바뀌었다
        raise _Stop(f"{found} is a link; rcm does not move into it. The task stays off")


def _move_names(
    spec: Spec, world: Any, doc: dict[str, Any], res: Result, release: Any = None
) -> None:
    dropped = False
    for name in list(doc["names"]):
        item = _BY_NAME[name]
        old = spec.home.joinpath(*item.old)
        new = spec.root.joinpath(*item.new)
        if name in ("rcm", "rcm-worker") and not dropped:
            # Windows 는 안에 열린 파일(우리가 쥔 세션 잠금)이 있는 폴더를 옮기지 못한다 — 잠금으로
            # 아무도 없음을 확인한 뒤이므로 폴더를 옮기기 직전에 데이터 쪽 잠금만 놓는다
            drop = getattr(release, "release_data", None)
            if drop is not None:
                drop()
            dropped = True
        has_old, has_new = os.path.lexists(old), os.path.lexists(new)
        if has_old and has_new:
            raise _Stop(
                f"{name} is in both {old} and {new}; rcm moves nothing more. Look at both, "
                "remove or move the one you do not want, then run the Windows installer again"
            )
        if has_old:
            if (found := _item_link(spec, item)) is not None:
                raise _Stop(f"{found} is a link; rcm does not move it. The task stays off")
            _make_parent(spec, item)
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


def _note_and_enable(spec: Spec, doc: dict[str, Any]) -> None:
    folder = spec.home / ".config" / "rcm"
    if (found := _link_in(spec.home, (".config", "rcm"))) is not None:
        raise _Stop(f"{found} is a link; rcm writes no note there. The task stays off")
    folder.mkdir(parents=True, exist_ok=True)
    fd, temp = _exclusive_temp(folder, MOVED_NOTE)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(
                b"rcm moved its files to %LOCALAPPDATA%\\rcm. Nothing here is read any more; "
                b"this folder can be deleted.\n"
            )
        winfiles.replace(temp, folder / MOVED_NOTE)
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink()
        raise
    doc["phase"] = paths.PHASE_ENABLING


def _look_running(world: Any, label: str) -> str | None:
    state = None
    for look in range(START_LOOKS):
        state = world.task_state(label)
        if state == "Running":
            break
        if look + 1 < START_LOOKS:
            world.sleep(1.0)
    return state


def _enable_again(
    world: Any, doc: dict[str, Any], res: Result, skip: list[str] | tuple[str, ...] = ()
) -> list[str]:
    """7: 켜져 있던 작업만 켜고 도는 것을 **읽어** 확인한다. 못 한 것은 줄로 돌려준다(그동안 표지는
    남는다, C6)."""
    problems: list[str] = []
    for label, was_on in doc["tasks"].items():
        if not was_on or label in skip:
            continue
        state = world.task_state(label)
        if state is None:
            res.lines.append(f"the task {label} is gone; there is nothing to turn on")
            continue
        if state == "Disabled":
            world.task_set_enabled(label, True)
            res.changed.append(f"turned the task {label} on")
            state = world.task_state(label)
            if state in (None, "Disabled"):
                problems.append(f"the task {label} was asked to turn on but is still off")
                continue
        if state != "Running":
            started = world.task_run(label)
            res.changed.append(f"asked the task {label} to start")
            if _look_running(world, label) != "Running":
                why = "was asked to start" if started else "could not be started"
                problems.append(f"the task {label} {why} but is not running")
    if problems:
        problems.append("the marker stays; run the Windows installer again, it continues from here")
    return problems


def _give_back(world: Any, started: dict[str, str | None]) -> list[str]:
    """이번 실행이 만든 표지를 지우기 **전에** 작업을 이번 실행의 시작 때 상태로 돌리고 상태를 읽어
    확인한다. 못 하면 줄들을 돌려준다(그동안 표지는 남는다, C6)."""
    problems: list[str] = []
    for label, was in started.items():
        if was is None or was == "Disabled":
            continue
        try:
            state = world.task_state(label)
            if state == "Disabled":
                world.task_set_enabled(label, True)
                state = world.task_state(label)
            if state in (None, "Disabled"):
                problems.append(f"the task {label} could not be turned back on")
                continue
            if was == "Running" and state != "Running":
                world.task_run(label)
                if _look_running(world, label) != "Running":
                    problems.append(f"the task {label} could not be started again")
        except OSError as e:
            problems.append(f"the task {label} could not be put back ({e.strerror or e})")
    if problems:
        problems.append("the marker stays; run the Windows installer again, it continues from here")
    return problems
