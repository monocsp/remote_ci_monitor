"""M8 PR5 — 줄을 다시 실행해 코디네이터 올리기(docs/m8-workplan.md §4.8).

바깥 세계는 `Server` 하나가 맡는다: 가짜 서비스 관리자(`install.SYSTEM`), 가짜 코디네이터 HTTP
(`Env.api`), 가짜 `rcm token`(`Env.spawn`), 가짜 health(`Env.health_version`). 모두 같은 상태를 보고
부른 일을 차례대로 `events` 에 적는다. 죽음(`kill -9`)은 `crash_at` 이 그 지점에서 `Crash` 를 올려
흉내 낸다. 진짜 서비스 · 방화벽 · 망에 닿지 않고 진짜 기다림도 없다(시계는 `Rig.sleep` 이 민다).
"""

from __future__ import annotations

import os
import re
import signal
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from m8_release_fixture import RCMW_ASSET, SUMS_ASSET, TARGET
from remote_ci_monitor import install
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.client import ClientError
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import setup as core
from test_install_coordinator_m8 import SERVER_LABEL, CoordRig
from test_install_m8 import Crash
from test_setup import make_db

OLD, NEW = "1.0.0", "2.0.0"
HEADER = 5


class Api:
    """코디네이터의 HTTP — 서비스가 멈춰 있으면 모든 요청이 연결 거절이다(whoami 도)."""

    def __init__(self, server: Server) -> None:
        self.s = server

    def _live(self) -> None:
        if not self.s.up:
            raise ConnectionRefusedError("connection refused")

    def _token(self, secret: str) -> tuple[str, dict[str, Any]] | None:
        for name, row in self.s.tokens.items():
            if row["secret"] == secret and not row["revoked"]:
                return name, row
        return None

    def whoami(self, secret: str) -> dict[str, Any] | None:
        self._live()
        found = self._token(secret)
        self.s.note(f"whoami:{found[0] if found else '?'}")
        return None if found is None else {"name": found[0], "admin": found[1]["admin"]}

    def status(self, secret: str) -> dict[str, Any]:
        self._live()
        self.s.status_calls += 1
        if self.s.status_calls in self.s.fail_status_at:
            raise ClientError(500, "the server had an error")
        self.s.note("status")
        busy = self.s.busy[0] if len(self.s.busy) == 1 else self.s.busy.pop(0)
        if busy and self.s.paused_by is not None:
            self.s.hit("status-busy")
        paused = None if self.s.paused_by is None else {"by": self.s.paused_by}
        queue = [{"state": "running"} for _ in range(busy)]
        scheduled = [{"id": i} for i in range(self.s.scheduled)]
        return {
            "server": {"paused": paused},
            "pools": [{"name": "default", "queue": queue, "scheduled": scheduled}],
            "irreversible_holds": list(self.s.holds),
        }

    def pause(self, secret: str) -> None:
        self._live()
        self.s.hit("before-pause")
        found = self._token(secret)
        assert found is not None, "pause with a token the server does not know"
        self.s.requests["pause"] += 1
        self.s.paused_by = found[0]
        self.s.note(f"pause:{found[0]}")
        self.s.hit("after-pause")

    def resume(self, secret: str) -> None:
        self._live()
        if self.s.fail_resume:
            raise ClientError(503, "the server is busy")
        found = self._token(secret)
        self.s.requests["resume"] += 1
        self.s.paused_by = None
        self.s.note(f"resume:{found[0] if found else '?'}")


class Server:
    """가짜 코디네이터 한 대 — 서비스 · HTTP · 토큰 · DB 헤더가 한 상태다."""

    def __init__(self, rig: UpRig) -> None:
        self.rig = rig
        self.up = False
        self.serving = True
        self.version: str | None = None
        self.tokens: dict[str, dict[str, Any]] = {}
        self.paused_by: str | None = None
        self.busy = [0]
        self.scheduled = 0
        self.admin_ok = True
        self.mint_fails = False
        self.fail_start: set[str] = set()
        self.bump_db: dict[str, int] = {}
        self.dirty_wal: set[str] = set()
        self.crash_at: str | None = None
        self.fail_status_at: set[int] = set()
        self.status_calls = 0
        self.fail_resume = False
        self.sigint_at: str | None = None
        self.events: list[str] = []
        self.journal_texts: list[str] = []
        self.stages: list[str] = []
        self.holds: list[dict[str, Any]] = [{"id": 1, "group": "store"}]
        self.requests: dict[str, int] = {"pause": 0, "resume": 0}
        self.mint_journal: dict[str, tuple[str, list[str]]] = {}
        self.header_at_mint: list[int | None] = []
        self.secrets: list[str] = []
        self._n = 0

    # ── 기록 ──
    def hit(self, name: str) -> None:
        if self.sigint_at == name:
            self.sigint_at = None
            os.kill(os.getpid(), signal.SIGINT)
        if self.crash_at == name:
            self.crash_at = None
            raise Crash(name)

    def journal(self) -> ci.Journal | None:
        path = self.rig.root / "upgrade.json"
        return ci.parse_journal(path.read_text()) if path.exists() else None

    def note(self, event: str) -> None:
        self.events.append(event)
        path = self.rig.root / "upgrade.json"
        if path.exists():
            text = path.read_text()
            self.journal_texts.append(text)
            journal = ci.parse_journal(text)
            if journal is not None and (not self.stages or self.stages[-1] != journal.stage):
                self.stages.append(journal.stage)

    def first(self, prefix: str, start: int = 0) -> int:
        return next(i for i, e in enumerate(self.events) if i >= start and e.startswith(prefix))

    def all(self, prefix: str) -> list[str]:
        return [e for e in self.events if e.startswith(prefix)]

    # ── 서비스 관리자(`install.SYSTEM.run`) ──
    def system_run(self, argv: Any) -> tuple[int, str]:
        words = list(argv)
        self.rig.manager.calls.append(words)
        if words[:2] == ["launchctl", "bootout"]:
            self.up = False
            self.note("stop")
            journal = self.journal()
            if journal is not None and journal.stage == "rolling-back":
                self.hit("restore-stop")
            self.hit("after-stop")
        elif words[:2] == ["launchctl", "print"]:
            journal = self.journal()
            if journal is not None and journal.stage == "switched":
                self.hit("before-start")
            if journal is not None and journal.stage == "rolling-back":
                self.hit("rollback-start")
            return 113, "Could not find service"
        elif words[:2] == ["launchctl", "bootstrap"]:
            version = os.path.basename(os.readlink(self.rig.root / "current"))
            self.up, self.version = True, version
            self.serving = version not in self.fail_start
            self.note(f"start:{version}")
            self.on_start(version)
            self.hit("after-start")
        return 0, ""

    def on_start(self, version: str) -> None:
        db = self.rig.data_dir / "rcm.sqlite3"
        if version in self.bump_db:
            con = sqlite3.connect(db)
            con.execute(f"PRAGMA user_version = {self.bump_db[version]}")
            con.commit()
            con.close()
        if version in self.dirty_wal:
            Path(str(db) + "-wal").write_bytes(b"not empty")

    def health(self, config: Path) -> str | None:
        self.hit("in-health")
        return self.version if self.up and self.serving else None

    # ── 프로세스(`Env.spawn`): `<build>/venv/bin/rcm token …` ──
    def spawn(self, sp: Any, on_line: Any = None) -> tuple[int, str]:
        argv = list(sp.argv)
        prog = argv[0]
        if "/versions/" in prog and prog.endswith("/venv/bin/rcm") and argv[1:2] == ["token"]:
            return self.token_command(prog.split("/versions/")[1].split("/")[0], argv)
        if argv[:2] == ["xattr", "-l"]:
            self.note("place")
            self.hit("after-place")
        return self.rig.spawn(sp, on_line)

    def token_command(self, build: str, argv: list[str]) -> tuple[int, str]:
        # 진짜 CLI 는 `--config` 를 `token` 바로 뒤에서만 받는다 — `add X --config` 는 거절한다
        assert argv[2] == "--config", argv
        sub, name = argv[4], argv[5]
        if sub == "add":
            assert "--admin" in argv
            self.hit("before-mint")
            journal = self.journal()
            self.mint_journal[name] = (
                (journal.stage, list(journal.upgrade_tokens)) if journal else ("", [])
            )
            self.header_at_mint.append(
                rcm_setup.db_header_version(self.rig.data_dir / "rcm.sqlite3")
            )
            self.note(f"mint:{build}:{name}")
            if self.mint_fails:
                return 1, "token add failed"
            self._n += 1
            secret = f"SECRET{self._n}" + "k" * 36
            self.secrets.append(secret)
            self.tokens[name] = {"secret": secret, "admin": self.admin_ok, "revoked": False}
            self.hit("after-mint")
            return 0, f"{secret}\ntoken '{name}' created — shown once, store it as RCM_TOKEN\n"
        assert sub == "revoke"
        self.note(f"revoke:{build}:{name}")
        row = self.tokens.get(name)
        if row is None or row["revoked"]:
            return 1, f"no active token named '{name}'"
        row["revoked"] = True
        return 0, f"token '{name}' revoked"


class UpRig(CoordRig):
    """옛 판(OLD)의 코디네이터가 이미 깔려 있고 새 판(NEW)의 줄을 실행하는 컴퓨터."""

    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        super().__init__(tmp_path, monkeypatch)
        self.server = Server(self)
        monkeypatch.setattr(
            install,
            "SYSTEM",
            install.System(
                run=self.server.system_run,
                home=lambda: self.home,
                uid=lambda: 501,
                scan=lambda: rcm_setup.scan_services([self.home], {}),
            ),
        )
        self.env.api = lambda config: Api(self.server)
        self.env.spawn = self.server.spawn
        self.env.health_version = self.server.health
        self.env.version = OLD
        self.asked_questions: list[str] = []
        self.answer: str | None = None
        self.env.ask = self._answer
        self.handed_over: list[tuple[Path, str | None]] = []
        make_db(self.data_dir / "rcm.sqlite3", HEADER)

    def fake_build(self, root: Path, version: str, wheel: Path | None, python: str) -> None:
        super().fake_build(root, version, wheel, python)
        (root / "versions" / version / "venv" / "pyvenv.cfg").write_text("home = /usr/bin\n")

    def _answer(self, prompt: str) -> str | None:
        self.asked_questions.append(prompt)
        return self.answer

    def install_old(self) -> UpRig:
        self.release.publish(OLD)
        assert self.run() == 0, self.text()
        self.env.version = NEW
        self.release.publish(NEW, b"the new rcmw")
        self.release.requests.clear()
        self.server.events.clear()
        self.server.journal_texts.clear()
        self.server.stages.clear()
        for stream in (self.out, self.err):
            stream.seek(0)
            stream.truncate()
        handover = self.env.handover

        def seen(env: Any, venv: Path, argv: Any) -> int:
            link = env.root / "current"
            self.handed_over.append((venv, os.readlink(link) if link.is_symlink() else None))
            return handover(env, venv, argv)

        self.env.handover = seen
        return self

    @property
    def journal_path(self) -> Path:
        return self.root / "upgrade.json"

    def current(self) -> str:
        return os.path.basename(os.readlink(self.root / "current"))

    def write_backup(self, version: int = HEADER) -> Path:
        path = self.data_dir / "backup" / f"rcm.sqlite3.v{version}.bak"
        make_db(path, version)
        return path


@pytest.fixture
def up(tmp_path, monkeypatch) -> UpRig:
    return UpRig(tmp_path, monkeypatch).install_old()


def revoked(rig: UpRig) -> list[str]:
    return sorted(n for n, row in rig.server.tokens.items() if row["revoked"])


def upgrade_names(rig: UpRig) -> list[str]:
    return sorted(rig.server.tokens)


def assert_no_secret(rig: UpRig) -> None:
    blob = rig.text() + rig.log_file() + "".join(rig.server.journal_texts)
    for secret in rig.server.secrets:
        assert secret not in blob


def assert_untouched(rig: UpRig) -> None:
    assert rig.server.events == [], rig.server.events
    assert rig.current() == OLD


# ── 첫 실행이 끝까지 가는 길 ──────────────────────────────────────────────────


def test_in56_in102_in77_a_rerun_with_a_new_version_upgrades_with_its_own_admin_token(up):
    # IN56 · IN102 · IN77 · IN123 — 스스로 만든 토큰, 옛 빌드, 새 모듈, 단계 차례
    s = up.server
    assert up.run() == 0, up.text()
    names = [e.split(":", 2)[2] for e in s.events if e.startswith("mint:")]
    assert len(names) == 1 and names[0].startswith("rcm-install-upgrade-")
    assert s.all("mint:") == [f"mint:{OLD}:{names[0]}"]  # IN102 — 토큰은 옛 빌드로
    assert s.header_at_mint == [HEADER]
    assert rcm_setup.db_header_version(up.data_dir / "rcm.sqlite3") == HEADER
    order = [
        s.first("mint:"),
        s.first("whoami:"),
        s.first("pause:"),
        s.first("stop"),
        s.first(f"start:{NEW}"),
        s.first("resume:"),
        s.first("revoke:"),
    ]
    assert order == sorted(order), s.events
    assert up.current() == NEW and s.version == NEW
    assert s.paused_by is None and not up.journal_path.exists()
    assert revoked(up) == names  # 끝나면 토큰이 모두 폐기됐다
    assert s.all("revoke:") == [f"revoke:{NEW}:{names[0]}"]  # 폐기는 지금 도는 빌드로
    assert s.stages == ["token", "binaries", "paused", "waiting", "stopping", "switched", "started"]
    assert_no_secret(up)
    (venv, current_then) = up.handed_over[-1]  # IN77
    assert (
        venv == up.root / "versions" / NEW / "venv" and os.path.basename(current_then or "") == OLD
    )
    served = up.root / "worker-binaries" / NEW / TARGET / "rcmw"
    assert served.read_bytes() == b"the new rcmw"  # IN123


def test_in55_an_operators_pause_stays_after_the_upgrade(up):
    # IN55 — 올리기 전부터 멈춰 있던 큐는 올린 뒤에도 멈춰 있다
    up.server.paused_by = "operator"
    assert up.run() == 0, up.text()
    assert up.server.requests == {"pause": 0, "resume": 0}
    assert up.server.paused_by == "operator"
    assert up.current() == NEW and not up.journal_path.exists()


def test_in53_a_running_job_is_waited_for_before_the_service_is_stopped(up):
    # IN53 — 도는 잡이 끝나기 전에는 서비스를 멈추지 않는다
    s = up.server
    s.busy = [2, 1, 0]
    assert up.run() == 0, up.text()
    statuses = [i for i, e in enumerate(s.events) if e == "status"]
    assert len(statuses) >= 3
    assert s.first("stop") > statuses[2]
    assert s.first("pause:") < statuses[1]  # 멈추고 나서 기다린다
    assert up.t > 0


def test_in54_a_held_group_and_a_running_irreversible_job_are_never_touched(up):
    # IN54 — 홀드를 풀지 않고 도는 잡이 끝나기 전에는 재시작하지 않는다
    s = up.server
    s.busy = [1, 1, 0]
    before = list(s.holds)
    assert up.run() == 0, up.text()
    assert s.holds == before
    assert not [e for e in s.events if "hold" in e]
    assert s.first("stop") > [i for i, e in enumerate(s.events) if e == "status"][2]


def test_in152_a_token_that_is_not_admin_stops_before_anything_is_paused(up):
    # IN152 — pause 0, 그 토큰 revoke 1, 일지 없음, 서비스는 그대로
    s = up.server
    s.admin_ok = False
    assert up.run() == 1
    assert s.requests["pause"] == 0
    assert len(s.all("revoke:")) == 1 and len(revoked(up)) == 1
    assert not up.journal_path.exists()
    assert "the upgrade could not get an admin token" in up.text()
    assert "stop" not in s.events and s.version == OLD
    assert up.current() == OLD


def test_in59_a_new_version_that_was_not_built_right_never_reaches_the_queue(up):
    # IN59 — 받은 wheel 의 지문이 다르면 만들지 못한다: pause 0, 토큰 0, 서비스 그대로, 종료 1
    def fail(root: Path, version: str, wheel: Path | None, python: str) -> None:
        raise install.ServiceError("the downloaded wheel does not match its checksum")

    up.env.build_venv = fail
    assert up.run() == 1
    assert_untouched(up)
    assert up.server.requests == {"pause": 0, "resume": 0}


def test_in59_a_build_that_is_not_marked_complete_is_checked_before_the_pause(up):
    # IN59 — 새 모듈은 자기 판이 다 지어졌는지 먼저 본다
    handover = up.env.handover

    def broken(env: Any, venv: Path, argv: Any) -> int:
        (env.root / "versions" / NEW / ci.OK_NAME).unlink()
        return handover(env, venv, argv)

    up.env.handover = broken
    assert up.run() == 1
    assert up.server.all("mint:") == [] and up.server.requests["pause"] == 0
    assert up.current() == OLD


@pytest.mark.parametrize("venv_inside", [False, True])
def test_in124_a_coordinator_that_runs_from_a_checkout_is_not_upgraded(up, venv_inside):
    # IN124 — 표지는 코디네이터인데 서비스가 editable 체크아웃을 가리킨다: 종료 2, 아무것도 안 한다
    venv = up.root / "versions" / OLD / "venv" if venv_inside else up.home / "checkout" / ".venv"
    editable = core.RcmService(
        SERVER_LABEL,
        up.home / "Library" / "LaunchAgents" / f"{SERVER_LABEL}.plist",
        names=(SERVER_LABEL,),
        venv=venv,
        checkout=up.home / "checkout",
    )
    up.env.scan = lambda: [editable]
    assert up.run() == 2
    assert "this coordinator was not installed by rcm-install" in up.text()
    assert_untouched(up)
    assert up.server.requests == {"pause": 0, "resume": 0}


def test_in79_a_journal_for_another_version_is_not_touched(up):
    # IN79 — `to` 가 이 줄의 판과 다르면 종료 2 와 그 판의 줄을 다시 실행하라는 줄이다
    other = ci.Journal(OLD, "3.0.0", "waiting", ["rcm-install-upgrade-aaaaaaaa"])
    up.journal_path.write_text(other.text())
    assert up.run() == 2
    assert "an upgrade to 3.0.0 was interrupted here — run the v3.0.0 line again" in up.text()
    assert_untouched(up)
    assert ci.parse_journal(up.journal_path.read_text()) == other


def test_a_rerun_of_the_version_that_is_already_running_changes_nothing(up):
    # (명세에 없음) 같은 판의 줄을 다시 실행하면 올릴 것이 없다
    up.env.version = OLD
    assert up.run() == 0, up.text()
    assert "stop" not in up.server.events and up.server.requests["pause"] == 0
    assert not up.journal_path.exists()


# ── 죽었다 다시 실행하는 길 ──────────────────────────────────────────────────


def test_in103_a_run_that_dies_between_the_journal_and_the_token_revokes_the_name_first(up):
    # IN103 (a) — 일지에 이름을 쓴 뒤 `token add` 전에 죽는다
    s = up.server
    s.crash_at = "before-mint"
    with pytest.raises(Crash):
        up.run()
    journal = s.journal()
    assert journal is not None and journal.stage == "token" and len(journal.upgrade_tokens) == 1
    first = journal.upgrade_tokens[0]
    assert s.tokens == {}
    s.events.clear()
    assert up.run() == 0, up.text()
    assert s.events[0] == f"revoke:{OLD}:{first}"  # 맨 먼저 옛 이름을 폐기한다(없는 토큰은 끝난 것)
    assert not up.journal_path.exists() and up.current() == NEW
    assert_no_secret(up)


def test_in103_a_run_that_dies_after_the_token_revokes_it_first(up):
    # IN103 (b) — `token add` 뒤에 죽는다: 일지가 token add 보다 먼저 있었고 다시 실행이 폐기한다
    s = up.server
    s.crash_at = "after-mint"
    with pytest.raises(Crash):
        up.run()
    (first,) = list(s.tokens)
    assert s.mint_journal[first] == ("token", [first])  # 일지가 먼저다
    assert not s.tokens[first]["revoked"]
    s.events.clear()
    assert up.run() == 0, up.text()
    assert s.events[0] == f"revoke:{OLD}:{first}" and s.tokens[first]["revoked"]
    assert all(row["revoked"] for row in s.tokens.values())
    assert_no_secret(up)


def test_in160_a_run_that_dies_before_the_token_goes_on_without_a_second_pause(up):
    # IN160 (a) — stage token: 옛 이름을 폐기하고 새 이름을 일지에 먼저 더한 뒤 만든다
    s = up.server
    s.crash_at = "before-mint"
    with pytest.raises(Crash):
        up.run()
    first = s.journal().upgrade_tokens[0]
    assert up.run() == 0, up.text()
    (second,) = [n for n in s.tokens if n != first]
    assert s.mint_journal[second] == ("token", [first, second])
    assert s.requests["pause"] == 1


def test_in160_a_run_that_dies_after_the_binaries_places_nothing_again(up):
    # IN160 (b) — stage binaries: 이미 둔 rcmw 의 받기 요청이 0 이고 pause 는 한 번이다
    s = up.server
    s.crash_at = "after-place"
    with pytest.raises(Crash):
        up.run()
    assert s.journal().stage == "binaries"
    placed = up.root / "worker-binaries" / NEW / TARGET / "rcmw"
    assert placed.read_bytes() == b"the new rcmw"
    up.release.requests.clear()
    assert up.run() == 0, up.text()
    assert up.release.asked_for(NEW) == []
    assert s.requests["pause"] == 1 and up.current() == NEW


def test_in123_the_binaries_stage_is_between_the_token_and_the_pause(up):
    # IN123 — `binaries` 는 `paused` 보다 앞이고 `switched` 보다 앞이다
    assert up.run() == 0, up.text()
    assert up.server.stages.index("binaries") < up.server.stages.index("paused")
    assert up.server.stages.index("binaries") < up.server.stages.index("switched")
    asked = up.release.asked_for(NEW)
    assert SUMS_ASSET in asked and RCMW_ASSET in asked


def test_in159_a_pause_that_reached_the_server_is_not_sent_again(up):
    # IN159 (a) — 서버가 그 일지의 이름으로 멈춰 있다: 다시 멈추지 않고 끝에 resume 한다
    s = up.server
    s.crash_at = "after-pause"
    with pytest.raises(Crash):
        up.run()
    assert s.journal().stage == "paused" and s.paused_by == s.journal().upgrade_tokens[0]
    assert up.run() == 0, up.text()
    assert s.requests == {"pause": 1, "resume": 1} and s.paused_by is None
    assert not up.journal_path.exists()


def test_in159_a_pause_that_never_arrived_is_sent_with_the_new_name(up):
    # IN159 (b) — 멈춰 있지 않다: 새 이름으로 멈추고 끝에 resume 한다
    s = up.server
    s.crash_at = "before-pause"
    with pytest.raises(Crash):
        up.run()
    first = s.journal().upgrade_tokens[0]
    assert s.journal().stage == "paused" and s.paused_by is None
    assert up.run() == 0, up.text()
    assert s.requests == {"pause": 1, "resume": 1}
    (pauser,) = [e.split(":", 1)[1] for e in s.all("pause:")]
    assert pauser != first and pauser.startswith("rcm-install-upgrade-")
    assert s.paused_by is None and not up.journal_path.exists()


def test_in159_a_pause_by_the_operator_is_never_lifted(up):
    # IN159 (c) — 운영자 이름으로 멈춰 있다: 끝난 뒤에도 paused 이고 by 가 운영자다
    s = up.server
    s.crash_at = "after-pause"
    with pytest.raises(Crash):
        up.run()
    s.paused_by = "operator"
    assert up.run() == 0, up.text()
    assert s.paused_by == "operator" and s.requests["resume"] == 0
    assert not up.journal_path.exists() and up.current() == NEW


def test_in64_a_run_killed_while_waiting_for_a_job_finishes_with_a_new_token_name(up):
    # IN64 — 멈춤의 주인은 첫 실행의 이름이고 다시 실행은 새 이름을 더해 끝낸다
    s = up.server
    s.busy = [1]
    s.crash_at = "status-busy"
    with pytest.raises(Crash):
        up.run()
    first = s.journal().upgrade_tokens[0]
    assert s.journal().stage == "waiting" and s.paused_by == first
    s.busy = [0]
    assert up.run() == 0, up.text()
    assert len(s.tokens) == 2 and all(row["revoked"] for row in s.tokens.values())
    assert s.paused_by is None and not up.journal_path.exists() and up.current() == NEW
    assert s.requests == {"pause": 1, "resume": 1}


@pytest.mark.parametrize(
    ("crash", "stage"),
    [
        ("after-stop", "stopping"),
        ("before-start", "switched"),
        ("after-start", "switched"),
        ("in-health", "started"),
    ],
)
def test_in65_a_run_that_dies_after_the_stop_mints_its_token_only_after_the_service_is_up(
    up, crash, stage
):
    # IN65 — 늦은 stage: 서비스가 답하기 전에는 token add 0, 답한 뒤 `versions/<to>` 로 한 번
    s = up.server
    s.crash_at = crash
    with pytest.raises(Crash):
        up.run()
    first = s.journal().upgrade_tokens[0]
    assert s.journal().stage == stage and s.paused_by == first
    if crash in ("after-stop", "before-start"):
        assert not s.up
    s.events.clear()
    assert up.run() == 0, up.text()
    if crash == "in-health":  # 이미 새 판이 떠서 답한다 — 다시 띄우지 않고 토큰만 만든다
        assert s.all("stop") == [] and s.all("start:") == []
        started = -1
    else:
        started = s.first(f"start:{NEW}")
    assert s.first("mint:") > started and s.first("whoami:") > started
    assert not [e for e in s.events[: max(started, 0)] if e.startswith("mint")]
    (second,) = [n for n in s.tokens if n != first]
    assert s.all("mint:") == [f"mint:{NEW}:{second}"]
    assert s.mint_journal[second][1] == [first, second]
    assert s.requests == {"pause": 1, "resume": 1} and s.paused_by is None
    assert all(row["revoked"] for row in s.tokens.values() if row is not None)
    assert not up.journal_path.exists() and up.current() == NEW
    assert_no_secret(up)


def test_in169_a_late_rerun_whose_token_is_not_admin_leaves_the_queue_paused(up):
    # IN169 — resume 0, 두 이름 모두 폐기, 일지가 남고, 줄과 함께 종료 1
    s = up.server
    s.crash_at = "after-start"
    with pytest.raises(Crash):
        up.run()
    first = s.journal().upgrade_tokens[0]
    s.admin_ok = False
    s.events.clear()
    assert up.run() == 1
    assert s.requests["resume"] == 0 and s.paused_by == first
    (second,) = [n for n in s.tokens if n != first]
    assert s.mint_journal[second][1] == [first, second]
    assert sorted(s.all("revoke:")) == sorted([f"revoke:{NEW}:{first}", f"revoke:{NEW}:{second}"])
    journal = s.journal()
    assert journal is not None and journal.stage == "started"
    assert journal.upgrade_tokens == [first, second]
    assert "the upgrade could not get an admin token — the queue stays paused" in up.text()


# ── 새 판이 못 뜰 때 ─────────────────────────────────────────────────────────


def start_fails(rig: UpRig) -> None:
    rig.server.fail_start.add(NEW)


def test_in58_a_new_version_that_did_not_start_with_the_same_header_goes_back(up):
    # IN58 — current 가 옛 판으로 돌아가고 옛 판이 답하며 멈춘 큐가 resume 되고 종료 1
    s = up.server
    start_fails(up)
    assert up.run() == 1
    assert up.current() == OLD and s.version == OLD and s.up
    assert s.requests == {"pause": 1, "resume": 1} and s.paused_by is None
    assert not up.journal_path.exists() and all(r["revoked"] for r in s.tokens.values())
    assert "Going back" not in up.text()
    assert up.t >= 60


def test_in57_a_header_nobody_can_read_is_never_guessed_to_be_unchanged(up):
    # IN57 — `-wal` 이 비어 있지 않으면 되돌리지 않는다: current 는 새 판에 남고 묻지 않는다
    s = up.server
    start_fails(up)
    s.dirty_wal.add(NEW)
    up.env.interactive = lambda: True
    assert up.run() == 1
    assert up.current() == NEW
    assert "Going back" in up.text()
    assert up.journal_path.exists() and up.asked_questions == []
    assert s.requests["resume"] == 0


def test_in76_a_changed_database_goes_back_with_the_servers_own_backup_when_you_say_yes(up):
    # IN76 — 바뀐 DB 는 옮겨 두고 백업이 들어가며 옛 판이 답하고 resume 되고 종료 1
    s = up.server
    start_fails(up)
    s.bump_db[NEW] = HEADER + 1
    up.write_backup()
    up.env.interactive = lambda: True
    up.answer = "y"
    changed = None
    assert up.run() == 1, up.text()
    assert len(up.asked_questions) == 1 and f"go back to {OLD}" in up.asked_questions[0]
    kept = sorted((up.data_dir / "backup").glob(f"rcm.sqlite3.failed-{NEW}-*"))
    assert len(kept) == 1
    changed = sqlite3.connect(kept[0]).execute("PRAGMA user_version").fetchone()[0]
    assert changed == HEADER + 1
    assert rcm_setup.db_header_version(up.data_dir / "rcm.sqlite3") == HEADER
    assert up.current() == OLD and s.version == OLD
    assert s.requests == {"pause": 1, "resume": 1} and s.paused_by is None
    assert not up.journal_path.exists() and all(r["revoked"] for r in s.tokens.values())


@pytest.mark.parametrize("how", ["no", "eof", "no-terminal"])
def test_in106_a_refused_restore_leaves_everything_and_the_journal(up, how):
    # IN106 — 답이 N 이거나 없거나 터미널이 없으면 current 는 새 판에 남고 DB 는 옮겨지지 않는다
    s = up.server
    start_fails(up)
    s.bump_db[NEW] = HEADER + 1
    up.write_backup()
    up.env.interactive = lambda: how != "no-terminal"
    up.answer = {"no": "N", "eof": None, "no-terminal": "y"}[how]
    assert up.run() == 1
    assert up.current() == NEW
    assert list((up.data_dir / "backup").glob("rcm.sqlite3.failed-*")) == []
    assert rcm_setup.db_header_version(up.data_dir / "rcm.sqlite3") == HEADER + 1
    assert "Going back" in up.text() and up.journal_path.exists()
    assert s.requests["resume"] == 0


def test_a_ctrl_c_while_waiting_gives_the_queue_back_and_removes_the_traces(up):
    # (명세 4.8 의 7) — 자기가 멈춘 큐면 resume 하고 토큰을 폐기하고 일지를 지운 뒤 종료 130
    s = up.server
    s.busy = [1]

    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    up.env.sleep = interrupt
    assert up.run() == 130
    assert s.requests == {"pause": 1, "resume": 1} and s.paused_by is None
    assert not up.journal_path.exists() and all(r["revoked"] for r in s.tokens.values())
    assert up.current() == OLD and "stop" not in s.events


def test_in55_a_ctrl_c_leaves_an_operators_pause_alone(up):
    # IN55 — 운영자가 멈춘 큐는 중단해도 풀지 않는다
    s = up.server
    s.busy = [1]
    s.paused_by = "operator"

    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    up.env.sleep = interrupt
    assert up.run() == 130
    assert s.requests == {"pause": 0, "resume": 0} and s.paused_by == "operator"
    assert not up.journal_path.exists() and all(r["revoked"] for r in s.tokens.values())


def test_scheduled_jobs_are_named_before_the_queue_is_paused(up):
    # (명세 4.8 의 4) — 예약 잡이 있으면 올리는 창의 위험을 말한다
    up.server.scheduled = 2
    assert up.run() == 0, up.text()
    assert "2 scheduled job(s)" in up.text()


def test_the_config_the_installer_wrote_gets_the_binaries_key_when_it_is_upgraded(up):
    # IN52 의 올리기 길 — 옛 설치가 쓴 server.toml 에 키가 없으면 올리기가 그 한 줄을 더한다
    text = up.config.read_text()
    assert "\nworker_binaries_dir = " in text
    stripped = text.replace(
        f'worker_binaries_dir = "{up.binaries_folder()}"', '# worker_binaries_dir = "x"'
    )
    up.config.write_text(stripped)
    assert up.run() == 0, up.text()
    assert core.toml_str(str(up.binaries_folder())) in up.config.read_text()


# ── 2라운드: 리뷰 1 ──────────────────────────────────────────────────────────


def test_review1_high1_a_server_error_while_waiting_gives_the_queue_back_with_exit_one(up):
    # 상태를 못 읽어도 트레이스백이 아니다 — 큐를 풀고 토큰을 폐기하고 일지를 지우고 종료 1
    s = up.server
    s.fail_status_at = {2}  # 멈춘 뒤 기다림의 첫 읽기
    assert up.run() == 1
    assert s.requests == {"pause": 1, "resume": 1} and s.paused_by is None
    assert not up.journal_path.exists() and all(r["revoked"] for r in s.tokens.values())
    assert "could not talk to the coordinator" in up.text()
    assert up.current() == OLD and "stop" not in s.events


def test_review1_high1_a_resume_that_fails_at_the_end_keeps_the_journal_and_says_so(up):
    # 끝에서 풀지 못하면 일지를 남기고 종료 1 — 토큰은 폐기한다
    s = up.server
    s.fail_resume = True
    assert up.run() == 1
    assert "the queue stays paused" in up.text() and "run this line again" in up.text()
    journal = s.journal()
    assert journal is not None and journal.stage == "started"
    assert all(r["revoked"] for r in s.tokens.values()) and s.paused_by is not None
    s.fail_resume = False
    assert up.run() == 0, up.text()
    assert s.paused_by is None and not up.journal_path.exists()


def test_review1_high2_a_sigint_between_the_stop_and_the_start_is_held_until_the_start(up):
    # SIGINT 는 멈춤부터 시작이 돌아올 때까지 기록만 한다(§4.8 의 8) — 서버가 내려간 채로 안 끝난다
    s = up.server
    s.sigint_at = "after-stop"
    try:
        code = up.run()
    except KeyboardInterrupt:
        pytest.fail("SIGINT escaped between the stop and the start")
    assert code == 130
    assert s.up and s.version == NEW and up.current() == NEW
    assert s.journal() is not None and "run this line again" in up.text()
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    assert up.run() == 0, up.text()
    assert s.paused_by is None and not up.journal_path.exists()


def test_review1_med3_a_rerun_at_waiting_pauses_again_when_the_queue_is_not_paused(up):
    # IN64 — 죽은 동안 큐가 풀렸으면 `waiting` 의 다시 실행도 다시 멈춘다
    s = up.server
    s.busy = [1]
    s.crash_at = "status-busy"
    with pytest.raises(Crash):
        up.run()
    assert s.journal().stage == "waiting"
    s.paused_by = None
    s.busy = [0]
    assert up.run() == 0, up.text()
    assert s.requests == {"pause": 2, "resume": 1} and s.paused_by is None


def test_review1_low4_going_back_with_an_unchanged_header_revokes_the_tokens(up):
    # 머리글이 그대로면 옛 빌드로 토큰을 폐기한다 — 옛 판도 못 떴어도 일지는 남는다
    s = up.server
    s.fail_start.update({NEW, OLD})
    assert up.run() == 1
    assert "Going back" in up.text() and up.journal_path.exists()
    assert all(r["revoked"] for r in s.tokens.values()) and s.tokens
    assert any(e.startswith(f"revoke:{OLD}:") for e in s.events)


def test_review1_low4_going_back_with_a_raised_header_keeps_the_tokens_and_says_so(up):
    s = up.server
    start_fails(up)
    s.bump_db[NEW] = HEADER + 1
    up.write_backup()
    up.env.interactive = lambda: True
    up.answer = "N"
    assert up.run() == 1
    assert s.tokens and not any(r["revoked"] for r in s.tokens.values())
    assert "stay active" in up.text()


def test_review1_low5_the_restore_question_names_the_real_file(up):
    s = up.server
    start_fails(up)
    s.bump_db[NEW] = HEADER + 1
    up.write_backup()
    up.env.interactive = lambda: True
    up.answer = "y"
    assert up.run() == 1, up.text()
    named = re.search(r"backup/(rcm\.sqlite3\.failed-2\.0\.0-\d{8}T\d{6}Z)", up.asked_questions[0])
    assert named is not None, up.asked_questions
    assert (up.data_dir / "backup" / named.group(1)).exists()


def test_review1_low6_the_automatic_rollback_prints_the_end_of_the_server_log(up):
    start_fails(up)
    up.log_text = "boom: the new version could not open its port"
    assert up.run() == 1
    assert "boom: the new version could not open its port" in up.text()


def test_review1_low7_a_kill_inside_the_rollback_does_not_start_the_failed_build_again(up):
    s = up.server
    start_fails(up)
    s.crash_at = "rollback-start"
    with pytest.raises(Crash):
        up.run()
    assert s.journal().stage == "rolling-back" and up.current() == OLD
    s.events.clear()
    assert up.run() == 1
    assert s.all("start:") == [f"start:{OLD}"] and up.current() == OLD
    assert s.paused_by is None and not up.journal_path.exists()
    assert all(r["revoked"] for r in s.tokens.values())


# ── 3라운드: 리뷰 2 ──────────────────────────────────────────────────────────


def test_review2_med1_a_sigint_during_the_health_wait_ends_with_130_and_the_journal(up):
    s = up.server
    s.sigint_at = "in-health"
    try:
        code = up.run()
    except KeyboardInterrupt:
        pytest.fail("SIGINT escaped during the health wait")
    assert code == 130, up.text()
    assert s.journal() is not None and s.journal().stage == "started"
    assert "run this line again" in up.text() and "Traceback" not in up.text()
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    assert up.run() == 0, up.text()
    assert s.paused_by is None and not up.journal_path.exists()


def _raised_header_restore(up):
    s = up.server
    start_fails(up)
    s.bump_db[NEW] = HEADER + 1
    up.write_backup()
    up.env.interactive = lambda: True
    up.answer = "y"


def test_review2_med2_a_sigint_inside_the_restore_is_held_until_the_old_build_runs(up):
    s = up.server
    _raised_header_restore(up)
    s.sigint_at = "restore-stop"
    try:
        code = up.run()
    except KeyboardInterrupt:
        pytest.fail("SIGINT escaped inside the restore")
    assert code == 130, up.text()
    assert s.up and s.version == OLD and up.current() == OLD
    assert s.journal() is not None and s.journal().stage == "rolling-back"
    assert s.all(f"start:{NEW}") == [f"start:{NEW}"]
    assert up.run() == 1 and s.all(f"start:{NEW}") == [f"start:{NEW}"]


def test_review2_med2_a_kill_at_the_restore_stop_never_starts_the_new_build_again(up):
    s = up.server
    _raised_header_restore(up)
    s.crash_at = "restore-stop"
    with pytest.raises(Crash):
        up.run()
    assert s.journal().stage == "rolling-back"
    up.run()
    assert s.all(f"start:{NEW}") == [f"start:{NEW}"]


def test_review2_low3_a_held_sigint_with_a_failed_registration_goes_through_start_failed(
    up, monkeypatch
):
    s = up.server
    s.sigint_at = "after-stop"

    def refuse(*args, **kwargs):
        raise install.ServiceError("the service manager said no")

    monkeypatch.setattr(install, "register_service", refuse)
    assert up.run() == 1, up.text()
    assert "Going back" in up.text()


def test_review2_low4_a_local_file_error_is_not_called_a_coordinator_error(up, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(install, "_refresh_and_place", broken)
    assert up.run() == 1, up.text()
    assert "local error" in up.text() and "could not talk to the coordinator" not in up.text()
    assert not up.journal_path.exists()


def test_review2_a_rerun_at_rolling_back_without_a_database_is_left_to_the_person(up):
    s = up.server
    start_fails(up)
    s.crash_at = "rollback-start"
    with pytest.raises(Crash):
        up.run()
    (up.data_dir / "rcm.sqlite3").unlink()
    s.events.clear()
    assert up.run() == 1
    assert "Going back" in up.text() and s.all("start:") == []
