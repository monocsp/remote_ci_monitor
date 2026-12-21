"""Windows 메인의 제자리 업그레이드(M17 §4.7, WM56 57 58 59 132 187).

새 판의 설치기를 다시 실행하는 것이 업그레이드다. 순서와 일지 이름은 1.0.0 그대로다(`core.install`
의 `Journal` · `STAGES`): 토큰 → 바이너리 → 큐 멈춤 → 잡 기다림 → 작업 멈춤 → 새 판으로 바꿈 →
시작 → 새 판 확인 → 큐 풀기 → 토큰 폐기. Windows 는 심링크를 쓰지 않으므로 「바꿈」은 작업 XML 을
새 판의 `pythonw.exe` 로 등록하는 일이고 판 폴더는 `world.switch` 가 가리킨다.

`run` 은 바깥 세계(`world`)만 부른다 — 작업 스케줄러 · HTTP · 토큰 · DB 는 모두 `world` 의
메서드라 어느 OS 에서나 시험한다. 일지가 매 걸음의 자리를 적으므로 어디서 죽어도 같은 줄을 다시
실행하면 이어 간다(WM57). 토큰 값은 일지에 쓰지 않는다.
"""

from __future__ import annotations

import secrets as _secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from .core import install as ci
from .core import model as core_model

#: 새 판이 이 시간 안에 답하지 않으면 실패로 본다(1.0.0 과 같다)
HEALTH_SECONDS = 60.0
POLL_SECONDS = 2.0
BUSY_JOB_STATES = ("running", "cancelling", "uploading")


class ApiProblem(Exception):
    """코디네이터가 답하지 않았거나 요청을 받지 않았다."""


class JournalProblem(Exception):
    """일지가 있는데 읽을 수 없거나 믿을 수 없다 — 없는 것(None)과 다르다(B6)."""


class World(Protocol):
    interactive: bool

    def read_journal(self) -> ci.Journal | None: ...
    def write_journal(self, journal: ci.Journal) -> None: ...
    def drop_journal(self) -> None: ...
    def mint(self, build: str, name: str) -> str | None: ...
    def revoke(self, build: str, name: str) -> bool: ...
    def status(self, secret: str) -> Mapping[str, Any]: ...
    def pause(self, secret: str) -> None: ...
    def resume(self, secret: str) -> None: ...
    def place_binaries(self) -> None: ...
    def service_running(self) -> bool | None: ...
    def registered_version(self) -> str | None: ...
    def hold_task(self) -> bool: ...
    def release_task(self) -> bool: ...
    def stop_task(self) -> bool: ...
    def start_version(self, version: str) -> bool: ...
    def switch(self, version: str) -> None: ...
    def wait_healthy(self, version: str) -> bool: ...
    def db_header(self) -> int | None: ...
    def backup_header(self, version: int) -> int | None: ...
    def schema_version(self) -> int: ...
    def restore_db(self, restore: ci.Restore, mark: Callable[[str], None]) -> bool: ...
    def start_refused(self) -> bool: ...
    def restart_old(self) -> bool: ...
    def ask(self, prompt: str) -> str | None: ...
    def sleep(self, seconds: float) -> None: ...
    def now_stamp(self) -> str: ...
    def log_tail(self) -> str: ...


@dataclass
class Result:
    code: int = 0
    lines: list[str] = field(default_factory=list)


def _paused_by(status: Mapping[str, Any]) -> str | None:
    server = status.get("server")
    paused = server.get("paused") if isinstance(server, dict) else None
    by = paused.get("by") if isinstance(paused, dict) else None
    return by if isinstance(by, str) else ("" if paused else None)


def _busy_and_scheduled(status: Mapping[str, Any]) -> tuple[int, int] | None:
    """도는 잡 수와 예약 수. **완전한** 풀·큐 문서가 아니면 None(모름) — 널 큐 · 큐 조회 오류 · 빠진
    칸 · 꼴이 틀린 줄은 0 이 아니다(P-b, H10). 모르면 작업을 끝내지 않는다."""
    pools = status.get("pools")
    if not isinstance(pools, list) or not pools:  # 풀이 하나도 없는 문서는 비운 큐가 아니다
        return None
    busy = scheduled = 0
    for pool in pools:
        if not isinstance(pool, dict):
            return None
        queue = pool.get("queue")
        if not isinstance(queue, list) or pool.get("queue_error"):
            return None
        for row in queue:
            if not isinstance(row, dict) or row.get("state") not in core_model.ALL_STATES:
                return None  # 모르는 상태는 끝난 잡이 아니다
            if row["state"] in BUSY_JOB_STATES:
                busy += 1
        planned = pool.get("scheduled")
        if isinstance(planned, list):
            scheduled += len(planned)
    return busy, scheduled


class _Up:
    def __init__(self, world: World, journal: ci.Journal, res: Result) -> None:
        self.w, self.j, self.res = world, journal, res
        self.secret: str | None = None
        # 폐기한 이름이 멈춘 큐도 우리 것이다 — 폐기를 기다리는 이름과 큐를 멈춘 이름은 따로 적힌다
        self.ours: set[str] = set(journal.upgrade_tokens) | set(journal.pause_owners)

    def say(self, line: str) -> None:
        self.res.lines.append(line)

    def save(self, stage: str | None = None) -> None:
        if stage is not None:
            self.j.stage = stage
        self.w.write_journal(self.j)

    def revoke_all(self, build: str) -> bool:
        """일지의 토큰을 폐기한다. 폐기를 확인한 이름만 일지에서 빼고, 못 한 것은 일지에 남긴다 —
        다음 실행이 다시 폐기한다(B7)."""
        left = [name for name in self.j.upgrade_tokens if not self.w.revoke(build, name)]
        self.j.upgrade_tokens[:] = left
        self.secret = None
        return not left

    def mint(self, build: str) -> bool:
        """새 이름을 **일지에 먼저** 적고 관리자 토큰을 만든다(IN103)."""
        name = ci.upgrade_token_name(_secrets.token_hex(4))
        self.j.upgrade_tokens.append(name)
        self.j.pause_owners.append(name)  # 큐가 풀린 것을 읽을 때까지 남는다(MED-R2-4)
        self.ours.add(name)
        self.save()
        secret = self.w.mint(build, name)
        if not secret:
            return False
        self.secret = secret
        return True

    def give_up_token(self, build: str, *, late: bool) -> Result:
        revoked = self.revoke_all(build)
        if late or not revoked:  # 못 폐기한 이름은 일지에 남아야 다음 실행이 폐기한다(B7)
            self.save()
            self.say(ci.NOT_ADMIN_LATE if late else ci.NOT_ADMIN_FIRST)
        else:
            self.w.drop_journal()
            self.say(ci.NOT_ADMIN_FIRST)
        self.res.code = ci.EXIT_FAILED
        return self.res

    def queue_resumed(self) -> bool | None:
        """이 일지의 이름이 멈춘 큐가 풀렸나 — 상태를 **다시 읽어** 확인한다. 읽지 못하면 None."""
        try:
            by = _paused_by(self.w.status(self.secret or ""))
        except (ApiProblem, OSError):
            return None
        resumed = by is None or by not in self.ours
        if resumed:  # 우리 이름이 멈춘 큐가 아니다 — 소유 기록을 거둔다
            self.j.pause_owners.clear()
        return resumed

    def give_queue_back(self, build: str) -> bool:
        """자기가 멈춘 큐면 풀고 풀린 것을 읽어 확인한 뒤 토큰을 폐기하고 일지를 지운다. 풀림 ·
        폐기를 확인하지 못하면 일지(와 못 폐기한 토큰 이름)를 남기고 False — 정리가 끝났다고
        말하지 않는다(B7)."""
        if self.secret is not None:
            try:
                by = _paused_by(self.w.status(self.secret))
                if by is not None and by in self.ours:
                    self.w.resume(self.secret)
                    if not self.queue_resumed():  # 풀었다고 믿지 않고 읽는다
                        self.save()
                        return False
            except (ApiProblem, OSError):
                self.save()  # 풀렸는지 모른다 — 토큰도 일지도 남긴다
                return False
        if not self.revoke_all(build):
            self.save()
            return False
        self.w.drop_journal()
        return True

    def left_line(self) -> str:
        return (
            "rcm-install: the queue may still be paused and the upgrade tokens "
            "(rcm-install-upgrade-*) stay active — run this line again to finish"
        )


def run(world: World, *, from_: str, to: str) -> Result:
    """새 판 `to` 로 올린다. `from_` 는 지금 도는 판. 일지가 있으면 이어 간다. 일지를 **먼저** 읽고
    믿는다 — 읽을 수 없는 일지는 없는 일지가 아니다(B6)."""
    res = Result()
    try:
        journal = world.read_journal()
    except JournalProblem as e:
        res.lines.append(
            f"rcm-install: the upgrade journal cannot be used ({ci.one_line(str(e), 120)}) — "
            "nothing was changed. Look at upgrade.json in the rcm program folder; delete it only "
            "if no upgrade is under way, then run this line again"
        )
        res.code = ci.EXIT_FAILED
        return res
    if journal is not None and journal.to != to:  # IN79
        res.lines.append(ci.interrupted_upgrade_line(journal.to))
        res.code = ci.EXIT_USAGE
        return res
    first = journal is None
    if first and _db_is_newer(world, res):  # 거꾸로 올리지 않는다 — 아무것도 하기 전에(B8)
        return res
    up = _Up(world, journal or ci.Journal(from_, to, "token"), res)
    if up.j.stage == "rolling-back":
        return _back_to_old(up)
    if up.j.stage in ("stopping", "switched"):
        return _resume_stopping(up)
    if up.j.stage in ci.LATE_STAGES:
        return _late(up)
    return _early(up, first=first)


def _db_is_newer(world: World, res: Result) -> bool:
    """쓰던 DB 가 이 설치기의 판이 아는 것보다 새 판이면 올리지 않는다 — DB 를 거꾸로 옮기지 않는다
    (B8, MED-20). 머리글을 못 읽으면(도는 서버의 `-wal`) 알 수 없다 — 새 판이 스스로 거절하고
    올리기가 DB 머리글로 되돌린다."""
    header = world.db_header()
    known = world.schema_version()
    if header is None or header <= known:
        return False
    res.lines.append(
        f"rcm-install: the database is version {header} and this installer's rcm knows up to "
        f"{known} — the database is newer than this rcm; nothing was changed. Use the installer "
        "of the newer rcm"
    )
    res.code = ci.EXIT_FAILED
    return True


def _early(up: _Up, *, first: bool) -> Result:
    """멈추기 전의 길 — 토큰, 바이너리, 큐 멈춤, 잡 기다림. 다시 실행이면 옛 이름은 폐기한다."""
    w, build = up.w, up.j.from_
    if not first:
        up.revoke_all(build)
    if not up.mint(build):
        return up.give_up_token(build, late=up.j.stage not in ("token", "binaries"))
    index = ci.STAGES.index(up.j.stage)
    try:
        if index <= ci.STAGES.index("binaries"):
            up.save("binaries")
            w.place_binaries()  # 못 두어도 올리기는 간다 — `world` 가 삼킨다
        if index <= ci.STAGES.index("paused"):
            up.save("paused")
        _pause(up)  # 큐가 풀렸으면 `waiting` 의 다시 실행도 다시 멈춘다
        up.save("waiting")
        _wait_for_jobs(up)
    except KeyboardInterrupt:
        clean = up.give_queue_back(build)
        up.say(
            "rcm-install: stopped — the queue was given back and nothing was changed"
            if clean
            else up.left_line()
        )
        up.res.code = 130
        return up.res
    except HandoverBusy as e:
        clean = up.give_queue_back(build)
        up.say(f"rcm-install: {e}; the old version keeps running, nothing was changed")
        if not clean:
            up.say(up.left_line())
        up.res.code = ci.EXIT_FAILED
        return up.res
    except ApiProblem as e:
        clean = up.give_queue_back(build)
        up.say(
            f"rcm-install: could not talk to the coordinator ({ci.one_line(str(e), 120)}) — "
            + (
                "the queue was given back and nothing was changed"
                if clean
                else "the queue may still be paused; nothing else was changed"
            )
        )
        if not clean:
            up.say(up.left_line())
        up.res.code = ci.EXIT_FAILED
        return up.res
    except OSError as e:
        clean = up.give_queue_back(build)
        up.say(
            f"rcm-install: stopped by a local error ({ci.one_line(str(e), 120)}) — "
            + (
                "the queue was given back and nothing was changed"
                if clean
                else "the queue may still be paused; nothing else was changed"
            )
        )
        if not clean:
            up.say(up.left_line())
        up.res.code = ci.EXIT_FAILED
        return up.res
    return _late(up)


def _resume_stopping(up: _Up) -> Result:
    """`stopping` · `switched` 에서 죽은 뒤 — 옛 서비스가 **멈췄다고 확인되면** 이어 가고, 아직
    돈다면(큐를 누가 풀었거나 새 잡이 들어왔을 수 있다) 처음부터 다시 멈추고 기다린다. 작업이 이미
    새 판을 가리키고 돌면 이어 간다. 모르면 하지 않는다(H11, R2). 저널의 걸음은 믿지 않는다 —
    지금의 작업 상태를 본다."""
    running = up.w.service_running()
    if running is None:
        up.say(
            "rcm-install: cannot tell whether the old rcm service is still running — nothing was "
            "changed; run this line again"
        )
        up.res.code = ci.EXIT_FAILED
        return up.res
    if not running:
        return _late(up)
    if up.w.registered_version() == up.j.to:  # 새 판이 등록돼 도는 중이다
        if up.j.stage == "stopping" and up.w.wait_healthy(up.j.to):
            up.save("switched")  # 새 판이 답한다 — 더 멈추지 않고 뒷정리로 간다(HIGH-R3-2)
            return _late(up)
        if up.j.stage == "stopping":  # 등록만으로는 도는 판을 모른다 — 비우고 멈추는 길로
            return _early(up, first=False)
        return _late(up)
    return _early(up, first=False)


def _pause(up: _Up) -> None:
    secret = up.secret or ""
    if _paused_by(up.w.status(secret)) is None:  # 멈춰 있지 않다 — 이 이름으로 멈춘다
        up.w.pause(secret)
    # 이 일지의 이름이 멈춰 둔 것이거나 운영자가 멈춘 것(건드리지 않는다)이면 그대로 간다


class HandoverBusy(Exception):
    """메인 교체(넘김)가 도는 중이라 서버를 멈추지 않는다(C4)."""


def _handover_state(status: Mapping[str, Any]) -> str:
    """`none`(없다고 말한다 — 옛 판은 칸이 없다) · `busy`(진행 중이거나 못 읽는다고 한다). 칸이
    있는데 비어 있지 않으면 진행 중이다 — 오래된 판의 칸 없음만 「없음」이다."""
    if "handover" not in status:
        return "none"
    value = status["handover"]
    return "none" if value is None else "busy"


def _wait_for_jobs(up: _Up) -> None:
    """도는 잡이 모두 끝나기를 기다린다. `irreversible` 잡도 도는 잡이다 — 끝나기 전에는 작업을
    `/End` 하지 않는다(WM132 · WM187). 서버 쪽 넘김이 도는 중이면 멈추지 않고 물러난다(C4)."""
    said = False
    repaused = False
    while True:
        status = up.w.status(up.secret or "")
        seen = _busy_and_scheduled(status)
        if seen is None:
            raise ApiProblem("the status does not show the whole queue")
        if _handover_state(status) == "busy":
            raise HandoverBusy("a handover to or from this coordinator is not finished")
        if _paused_by(status) is None:  # 기다리는 사이 누가 큐를 풀었다 — 새 잡이 들어온다
            if repaused:
                raise ApiProblem("the queue cannot be kept paused")
            up.w.pause(up.secret or "")
            repaused = True
            continue
        repaused = False
        busy, scheduled = seen
        if not said and scheduled:
            up.say(ci.scheduled_line(scheduled))
        if busy == 0:  # mutcheck: win-upgrade-skips-job-wait
            return
        if not said:
            up.say(f"waiting for {busy} running job(s) to finish — Ctrl-C gives the queue back")
        said = True
        up.w.sleep(POLL_SECONDS)


def _late(up: _Up) -> Result:
    """멈춘 뒤의 길 — 처음 실행도 늦은 다시 실행도 같은 길을 지난다. 모든 걸음이 되풀이해도 된다."""
    w, previous = up.w, up.j.from_
    if up.j.stage not in ("switched", "started"):
        up.save("stopping")
        seen_stopped = w.stop_task()
        if not seen_stopped:  # 멈춘 것을 보지 못했다 — 끝내기는 승격 한 번의 작업 바꾸기가 한다(B9)
            up.say(
                "rcm-install: the old rcm service was not seen stopped without the administrator "
                "step; the step that follows ends it and starts the new version"
            )
        if up.j.db_user_version is None:
            up.j.db_user_version = w.db_header()
            up.save()
        w.switch(up.j.to)
        # 멈춘 것을 읽은 뒤에만 「바꿨다」 를 적는다 — 아니면 `stopping` 이 남는다(R2)
        if seen_stopped:
            up.save("switched")
    started = _start_new(up)
    if not started:
        if w.start_refused():
            return _declined(up)
        return _start_failed(up)
    return _finish_ok(up, previous)


def _declined(up: _Up) -> Result:
    """승격 요청이 받아들여지지 않았다(UAC 아니요 따위) — 새 판은 시작하지 않았다. 멈춰 둔 옛
    서비스를 다시 띄우고 큐를 풀어 설치기가 한 일을 되돌린다. 못 하면 남은 것을 말한다(B9)."""
    old = up.j.from_
    up.w.switch(old)
    if up.w.restart_old() and up.w.wait_healthy(old):
        up.say(
            f"rcm-install: the administrator step was not allowed — rcm {old} keeps running and "
            "nothing was changed; run this line again to upgrade"
        )
        if up.secret is None:
            up.mint(old)
        clean = up.give_queue_back(old)
        if not clean:
            up.say(up.left_line())
        up.res.code = ci.EXIT_FAILED
        return up.res
    up.say(
        f"rcm-install: the administrator step was not allowed and rcm {old} did not come back — "
        "start it with: schtasks /Run /TN com.remote-ci-monitor.server (the queue stays paused "
        "and the upgrade tokens stay active until you run this line again)"
    )
    up.save()
    up.res.code = ci.EXIT_FAILED
    return up.res


def _start_new(up: _Up) -> bool:
    if up.j.stage == "started" and up.w.wait_healthy(up.j.to):
        return True  # 이미 떠서 답한다 — 다시 띄우지 않는다
    if not up.w.start_version(up.j.to):
        return False
    up.save("started")
    return up.w.wait_healthy(up.j.to)


def _finish_ok(up: _Up, previous: str) -> Result:
    """새 판이 답했다 — 큐를 풀고(자기가 멈춘 것만) 푼 것을 읽어 확인하고 토큰을 폐기하고 일지를
    지운다. 풀림 · 폐기를 확인하지 못하면 일지를 남긴다."""
    build = up.j.to
    if up.secret is None and not up.mint(build):  # 늦은 다시 실행(IN65) — 서비스가 답한 뒤에야
        return up.give_up_token(build, late=True)
    try:
        by = _paused_by(up.w.status(up.secret or ""))
        if by is not None and by in up.ours:
            up.w.resume(up.secret or "")
            if not up.queue_resumed():
                raise ApiProblem("the queue is still paused after it was resumed")
    except (ApiProblem, OSError) as e:  # 큐를 못 풀었다 — 토큰은 폐기하고 일지는 남긴다
        up.revoke_all(build)
        up.save()
        up.say(
            f"rcm-install: could not give the queue back ({ci.one_line(str(e), 120)}) — "
            "the queue stays paused; run this line again"
        )
        up.res.code = ci.EXIT_FAILED
        return up.res
    if not up.revoke_all(build):
        up.save()
        up.say(
            "rcm-install: the new version runs but an upgrade token could not be revoked — "
            "run this line again to finish"
        )
        up.res.code = ci.EXIT_FAILED
        return up.res
    up.w.drop_journal()
    up.say(f"rcm {build} is running (was {previous})")
    return up.res


def _start_failed(up: _Up) -> Result:
    """새 판이 60 초 안에 답하지 않았다 — DB 머리글이 말해 준다(§4.8)."""
    w = up.w
    if not w.stop_task():  # 못 멈추면 DB 를 만지지 않는다 — 사람이 끝내고 다시 실행한다(B9)
        up.say(
            "rcm-install: the new version did not answer and its service could not be stopped "
            "from here — end it with: schtasks /End /TN com.remote-ci-monitor.server, then run "
            "this line again"
        )
        return _going_back(up, header_changed=True)
    header, old = w.db_header(), up.j.db_user_version
    if old is None or header is None:  # 모르면 되돌리지 않는다
        return _going_back(up, header_changed=True)
    if header == old:
        return _back_to_old(up)
    if w.backup_header(old) != old:
        return _going_back(up, header_changed=True)
    kept = f"rcm.sqlite3.failed-{up.j.to}-{w.now_stamp()}"
    if not w.interactive:
        return _going_back(up, header_changed=True)
    answer = w.ask(ci.restore_question(up.j.from_, f"backup/{kept}"))
    said_yes = (answer or "").strip().lower() in ("y", "yes")
    if not said_yes:  # mutcheck: win-upgrade-restores-without-asking
        return _going_back(up, header_changed=True)
    # 이름을 일지에 **먼저** 적는다 — 여기서 죽어도 다시 실행이 이 이름으로 이어 가고 새 판을 또
    # 띄우지 않는다(B5)
    up.j.restore = ci.Restore(kept, "begin")
    up.save("rolling-back")
    return _back_to_old(up)


def _going_back(up: _Up, *, header_changed: bool) -> Result:
    """사람이 손봐야 한다 — 일지는 남긴다. 머리글이 그대로면 옛 빌드로 토큰을 폐기하고, 바뀌었거나
    모르면 그 빌드를 돌리지 않으므로 토큰은 두고 그렇다고 말한다."""
    up.say(ci.going_back_line(up.j.from_, up.j.to))
    if header_changed:
        up.say(
            "the upgrade tokens (rcm-install-upgrade-*) stay active until you run this line again"
        )
    else:
        up.revoke_all(up.j.from_)
    up.save()
    up.res.code = ci.EXIT_FAILED
    return up.res


def _back_to_old(up: _Up) -> Result:
    """옛 판으로 돌리고 띄운다 — 옛 판이 답하면 큐를 풀고 정리한다. 종료 1.

    DB 를 되돌리던 일(`up.j.restore`)은 일지의 이름과 걸음으로 이어서 끝내고, 옛 빌드를 띄우기
    **전에** DB 머리글이 옛 판 그대로인지 읽는다 — 아니면 옛 빌드를 띄우지 않는다(B5)."""
    old, w = up.j.from_, up.w
    restore = up.j.restore
    if restore is not None and restore.stage != "restored":
        if not w.hold_task():  # 되돌리는 동안 서버 작업이 부팅으로 다시 뜨지 않게 꺼 둔다(R3)
            up.say(
                "the server task could not be turned off and seen stopped, so the database was "
                "not touched; run this line again"
            )
            return _going_back(up, header_changed=True)
        restore.held = True  # 우리가 껐다 — 되돌린 뒤 다시 켠다(GAP-ROLLBACK-TASK)
        up.save("rolling-back")

        def mark(stage: str) -> None:  # 보이는 일이 하나 일어난 **바로 뒤** 적는다
            restore.stage = stage
            up.save()

        if not w.restore_db(restore, mark):
            up.save("rolling-back")  # 반쯤 옮겼을 수 있다 — 다시 실행이 이어서 끝낸다
            up.say(
                "rcm-install: the server task stays turned off until you run this line again; "
                "it continues restoring the database"
            )
            return _going_back(up, header_changed=True)
    if up.j.db_user_version is None or w.db_header() != up.j.db_user_version:
        up.say("the database is not known to be the old version's; the old build is not started")
        return _going_back(up, header_changed=True)
    if restore is not None and restore.held:  # mutcheck: win-upgrade-rollback-task-left-disabled
        if not w.release_task():
            up.say(
                "rcm-install: the server task is still turned off; turn it on with: "
                "schtasks /Change /TN com.remote-ci-monitor.server /ENABLE, then run again"
            )
            return _going_back(up, header_changed=False)
        restore.held = False
        up.save("rolling-back")
    w.switch(old)
    up.save("rolling-back")
    answered = w.start_version(old) and w.wait_healthy(old)
    if not answered:
        up.say(f"rcm-install: the old version {old} did not answer either — see the service log")
        changed = w.db_header() != up.j.db_user_version
        return _going_back(up, header_changed=changed)
    if up.secret is None and not up.mint(old):
        return up.give_up_token(old, late=True)
    clean = up.give_queue_back(old)
    up.say(f"rcm-install: {up.j.to} did not start — went back to {old}")
    if not clean:
        up.say(up.left_line())
    tail = ci.one_line(w.log_tail()[-400:], 200)
    if tail:
        up.say(f"the end of the server log: {tail}")
    up.res.code = ci.EXIT_FAILED
    return up.res
