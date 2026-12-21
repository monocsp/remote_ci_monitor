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
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from .core import install as ci

#: 새 판이 이 시간 안에 답하지 않으면 실패로 본다(1.0.0 과 같다)
HEALTH_SECONDS = 60.0
POLL_SECONDS = 2.0
BUSY_JOB_STATES = ("running", "cancelling", "uploading")


class ApiProblem(Exception):
    """코디네이터가 답하지 않았거나 요청을 받지 않았다."""


class World(Protocol):
    interactive: bool

    def read_journal(self) -> ci.Journal | None: ...
    def write_journal(self, journal: ci.Journal) -> None: ...
    def drop_journal(self) -> None: ...
    def mint(self, build: str, name: str) -> str | None: ...
    def revoke(self, build: str, name: str) -> None: ...
    def status(self, secret: str) -> Mapping[str, Any]: ...
    def pause(self, secret: str) -> None: ...
    def resume(self, secret: str) -> None: ...
    def place_binaries(self) -> None: ...
    def service_running(self) -> bool | None: ...
    def stop_task(self) -> None: ...
    def start_version(self, version: str) -> bool: ...
    def switch(self, version: str) -> None: ...
    def wait_healthy(self, version: str) -> bool: ...
    def db_header(self) -> int | None: ...
    def backup_header(self, version: int) -> int | None: ...
    def restore_db(self, kept_name: str) -> bool: ...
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
    if not isinstance(pools, list):
        return None
    busy = scheduled = 0
    for pool in pools:
        if not isinstance(pool, dict):
            return None
        queue = pool.get("queue")
        if not isinstance(queue, list) or pool.get("queue_error"):
            return None
        for row in queue:
            if not isinstance(row, dict) or not isinstance(row.get("state"), str):
                return None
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

    def say(self, line: str) -> None:
        self.res.lines.append(line)

    def save(self, stage: str | None = None) -> None:
        if stage is not None:
            self.j.stage = stage
        self.w.write_journal(self.j)

    def revoke_all(self, build: str) -> None:
        for name in self.j.upgrade_tokens:
            self.w.revoke(build, name)  # 이미 없는 이름은 끝난 일이다
        self.secret = None

    def mint(self, build: str) -> bool:
        """새 이름을 **일지에 먼저** 적고 관리자 토큰을 만든다(IN103)."""
        name = ci.upgrade_token_name(_secrets.token_hex(4))
        self.j.upgrade_tokens.append(name)
        self.save()
        secret = self.w.mint(build, name)
        if not secret:
            return False
        self.secret = secret
        return True

    def give_up_token(self, build: str, *, late: bool) -> Result:
        self.revoke_all(build)
        if late:
            self.save()
            self.say(ci.NOT_ADMIN_LATE)
        else:
            self.w.drop_journal()
            self.say(ci.NOT_ADMIN_FIRST)
        self.res.code = ci.EXIT_FAILED
        return self.res

    def give_queue_back(self, build: str) -> None:
        """자기가 멈춘 큐면 풀고 토큰을 폐기하고 일지를 지운다."""
        if self.secret is not None:
            try:
                by = _paused_by(self.w.status(self.secret))
                if by is not None and by in self.j.upgrade_tokens:
                    self.w.resume(self.secret)
            except (ApiProblem, OSError):
                pass  # 풀지 못해도 토큰과 일지는 정리한다
        self.revoke_all(build)
        self.w.drop_journal()


def run(world: World, *, from_: str, to: str) -> Result:
    """새 판 `to` 로 올린다. `from_` 는 지금 도는 판. 일지가 있으면 이어 간다."""
    res = Result()
    journal = world.read_journal()
    if journal is not None and journal.to != to:  # IN79
        res.lines.append(ci.interrupted_upgrade_line(journal.to))
        res.code = ci.EXIT_USAGE
        return res
    first = journal is None
    up = _Up(world, journal or ci.Journal(from_, to, "token"), res)
    if up.j.stage == "rolling-back":
        return _back_to_old(up)
    if up.j.stage == "stopping":
        return _resume_stopping(up)
    if up.j.stage in ci.LATE_STAGES:
        return _late(up)
    return _early(up, first=first)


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
        up.give_queue_back(build)
        up.say("rcm-install: stopped — the queue was given back and nothing was changed")
        up.res.code = 130
        return up.res
    except ApiProblem as e:
        up.give_queue_back(build)
        up.say(
            f"rcm-install: could not talk to the coordinator ({ci.one_line(str(e), 120)}) — "
            "the queue was given back and nothing was changed"
        )
        up.res.code = ci.EXIT_FAILED
        return up.res
    except OSError as e:
        up.give_queue_back(build)
        up.say(
            f"rcm-install: stopped by a local error ({ci.one_line(str(e), 120)}) — "
            "the queue was given back and nothing was changed"
        )
        up.res.code = ci.EXIT_FAILED
        return up.res
    return _late(up)


def _resume_stopping(up: _Up) -> Result:
    """`stopping` 에서 죽은 뒤 — 옛 서비스가 **멈췄다고 확인되면** 이어 가고, 아직 돈다면(큐를 누가
    풀었거나 새 잡이 들어왔을 수 있다) 처음부터 다시 멈추고 기다린다. 모르면 하지 않는다(H11)."""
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
    return _early(up, first=False)


def _pause(up: _Up) -> None:
    secret = up.secret or ""
    if _paused_by(up.w.status(secret)) is None:  # 멈춰 있지 않다 — 이 이름으로 멈춘다
        up.w.pause(secret)
    # 이 일지의 이름이 멈춰 둔 것이거나 운영자가 멈춘 것(건드리지 않는다)이면 그대로 간다


def _wait_for_jobs(up: _Up) -> None:
    """도는 잡이 모두 끝나기를 기다린다. `irreversible` 잡도 도는 잡이다 — 끝나기 전에는 작업을
    `/End` 하지 않는다(WM132 · WM187)."""
    said = False
    while True:
        seen = _busy_and_scheduled(up.w.status(up.secret or ""))
        if seen is None:
            raise ApiProblem("the status does not show the whole queue")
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
        w.stop_task()
        if up.j.db_user_version is None:
            up.j.db_user_version = w.db_header()
            up.save()
        w.switch(up.j.to)
        up.save("switched")
    started = _start_new(up)
    if not started:
        return _start_failed(up)
    return _finish_ok(up, previous)


def _start_new(up: _Up) -> bool:
    if up.j.stage == "started" and up.w.wait_healthy(up.j.to):
        return True  # 이미 떠서 답한다 — 다시 띄우지 않는다
    if not up.w.start_version(up.j.to):
        return False
    up.save("started")
    return up.w.wait_healthy(up.j.to)


def _finish_ok(up: _Up, previous: str) -> Result:
    """새 판이 답했다 — 큐를 풀고(자기가 멈춘 것만) 토큰을 폐기하고 일지를 지운다."""
    build = up.j.to
    if up.secret is None and not up.mint(build):  # 늦은 다시 실행(IN65) — 서비스가 답한 뒤에야
        return up.give_up_token(build, late=True)
    try:
        by = _paused_by(up.w.status(up.secret or ""))
        if by is not None and by in up.j.upgrade_tokens:
            up.w.resume(up.secret or "")
    except (ApiProblem, OSError) as e:  # 큐를 못 풀었다 — 토큰은 폐기하고 일지는 남긴다
        up.revoke_all(build)
        up.save()
        up.say(
            f"rcm-install: could not give the queue back ({ci.one_line(str(e), 120)}) — "
            "the queue stays paused; run this line again"
        )
        up.res.code = ci.EXIT_FAILED
        return up.res
    up.revoke_all(build)
    up.w.drop_journal()
    up.say(f"rcm {build} is running (was {previous})")
    return up.res


def _start_failed(up: _Up) -> Result:
    """새 판이 60 초 안에 답하지 않았다 — DB 머리글이 말해 준다(§4.8)."""
    w = up.w
    w.stop_task()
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
    up.save("rolling-back")  # 멈추기 전에 — 여기서 죽어도 다시 실행이 새 판을 또 띄우지 않는다
    if not w.restore_db(kept):
        up.save("started")  # 반쯤 옮겼을 수 있다 — 다시 실행이 머리글부터 다시 본다
        return _going_back(up, header_changed=True)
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
    """옛 판으로 돌리고 띄운다 — 옛 판이 답하면 큐를 풀고 정리한다. 종료 1."""
    old = up.j.from_
    up.w.switch(old)
    up.save("rolling-back")
    answered = up.w.start_version(old) and up.w.wait_healthy(old)
    if not answered:
        up.say(f"rcm-install: the old version {old} did not answer either — see the service log")
        changed = up.w.db_header() != up.j.db_user_version
        return _going_back(up, header_changed=changed)
    if up.secret is None and not up.mint(old):
        return up.give_up_token(old, late=True)
    up.give_queue_back(old)
    up.say(f"rcm-install: {up.j.to} did not start — went back to {old}")
    tail = ci.one_line(up.w.log_tail()[-400:], 200)
    if tail:
        up.say(f"the end of the server log: {tail}")
    up.res.code = ci.EXIT_FAILED
    return up.res
