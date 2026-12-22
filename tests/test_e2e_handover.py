"""새 메인 B 쪽 — 워커 안의 러너 · 정리 · 뒷길 CLI (M9 PR4, `docs/m9-workplan.md` §4.5 · §7.1).

옛 메인 A 는 PR3 의 `HandoverServer`(진짜 HTTP 서버 + 주입 시계)이고 B 의 러너는 진짜
`WorkerClient` 로 그 서버에 말한다. 시간은 `srv.clock.advance()` 로만 민다 — 러너의 「기다림」
이음매(`RunnerDeps.wait`)가 시계를 밀고 heartbeat 를 한 번 친다. 실제 서비스 관리자 · 홈 · 8787
에는 닿지 않는다(`fake_services`).
"""

from __future__ import annotations

import base64
import errno
import io
import json
import os
import socket
import sqlite3
import stat
import sys
import threading
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from handover_support import HandoverServer, fake_services  # noqa: F401
from remote_ci_monitor import become, install
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.client import ClientError, WorkerClient
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core import setup as core_setup
from remote_ci_monitor.handover import Crash

NAME = "build-02"


def only_me(path: Path) -> bool:
    """이 계정만 여는 파일인가 — POSIX 는 0600, Windows 는 접근 목록이다(`chmod` 는 Windows 에서
    아무것도 지키지 않는다, M17 F22)."""
    if sys.platform == "win32":
        from remote_ci_monitor import winfiles

        return winfiles.private_problem(path) is None
    return stat.S_IMODE(path.stat().st_mode) == 0o600


#: 키 교환 비밀 지수의 알려진 값 — HO13 이 어디에도 새지 않았는지 본다
DH_SENTINEL = 0x5E17E1AB5E17E1AB5E17E1AB5E17E1AB5E17E1AB5E17E1AB5E17E1AB5E17E1AB


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    a = tmp_path / "a"
    a.mkdir()
    s = HandoverServer(a)
    s.paired(NAME)
    yield s
    s.close()


class Flaky:
    """`WorkerClient` 를 감싼다 — `down` 이면 A 에 닿지 않는 것처럼 모든 호출이 상태 0 오류다."""

    def __init__(self, inner: WorkerClient):
        self.inner = inner
        self.down = False

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self.inner, name)
        if not callable(attr):
            return attr

        def call(*a: Any, **k: Any) -> Any:
            if self.down:
                raise ClientError(0, f"cannot reach {self.inner.server}: refused")
            return attr(*a, **k)

        return call


class Bed:
    """대상 기기 B 한 대 — 러너 · 진짜 `WorkerClient` · 가짜 시계 · 기다림 이음매.

    `wait` 이음매는 A 의 시계를 밀고 heartbeat 를 한 번 친다(러너의 진행을 싣고 A 의 답을
    러너에 들려준다). 관리자의 「바꾸기 시작」은 점검 답이 `ready` 이면 `autostart` 가 누른다."""

    MAX_WAITS = 4000

    def __init__(self, tmp_path: Path, srv: HandoverServer, name: str = NAME):
        self.srv, self.name = srv, name
        self.root = tmp_path / "b"
        self.worker_data = self.root / "worker"
        self.config_dir = self.root / "config"
        self.server_data = self.root / "data"
        self.worker_data.mkdir(parents=True)
        self.config_dir.mkdir()
        raw = WorkerClient(f"http://127.0.0.1:{srv.port}", srv.tokens[name])
        raw.session_id = srv.session(name)
        self.client: Any = Flaky(raw)
        self.logs: list[str] = []
        self.stages: list[str] = []
        self.finishing: list[str] = []
        self.restarts = 0
        self.waits = 0
        self.beats: list[dict[str, Any] | None] = []
        self.autostart = True
        self.crash_at: str | None = None
        self.stop_after: int | None = None
        self.stop_when: Any = None
        self.hooks: dict[str, Any] = {}
        self.on_wait: Any = None
        self.health_answer: Any = "pending"
        self.runner: become.HandoverRunner | None = None
        self.hid_after = ""
        self.progress_at_fetch: list[dict[str, Any] | None] = []
        self.deps = become.RunnerDeps(
            version=srv.app.version,
            platform="linux",
            now_fn=lambda: srv.clock.now.timestamp(),
            mono_fn=srv.clock.mono,
            wait=self.pump,
            log=self.logs.append,
            stage=self._stage,
            begin_finishing=self.finishing.append,
            restart=self._restart,
            port_free=lambda port: True,
            disk_free=lambda path: 10**13,
            scan_services=lambda: [],
            health=self._health,
            manager=lambda: core_setup.manager_of(os.sys.platform),
            rand_dh=lambda: DH_SENTINEL,
        )

    # ── 이음매 ──

    def _restart(self) -> None:
        self.restarts += 1

    def _stage(self, name: str) -> None:
        self.stages.append(name)
        hook = self.hooks.get(name)
        if hook is not None:
            hook()
        if self.crash_at == name:
            self.crash_at = None
            raise Crash(name)

    def _health(self, url: str) -> dict[str, Any] | None:
        if self.health_answer == "pending":
            return {"ok": True, "handover": {"state": "pending", "id": self.hid}}
        return self.health_answer

    @property
    def hid(self) -> str:
        row = self.srv.row()
        return str(row["id"]) if row else ""

    def beat(self) -> dict[str, Any] | None:
        """heartbeat 한 번 — 러너의 진행을 싣고 A 의 `handover` 를 러너에 들려준다."""
        runner = self.runner
        try:
            out = self.client.heartbeat(
                [], handover=runner.progress() if runner is not None else None
            )
        except ClientError:
            return None
        section = out.get("handover")
        self.beats.append(section)
        if runner is not None:
            runner.heard(section)
        return section

    def pump(self, seconds: float) -> bool:
        self.waits += 1
        assert self.waits < self.MAX_WAITS, "the runner never finished"
        self.srv.clock.advance(seconds)
        self.beat()
        row = self.srv.row()
        if (
            self.autostart
            and row is not None
            and row["state"] == ch.OFFERED
            and (row.get("preflight") or {}).get("ready")
        ):
            self.srv.start(str(row["id"]))
        if self.on_wait is not None:
            self.on_wait(self)
        if self.stop_when is not None and self.stop_when():
            return True
        return self.stop_after is not None and self.waits >= self.stop_after

    # ── 러너 ──

    def make_runner(self, *, offer: bool = True, **kw: Any) -> become.HandoverRunner:
        first: dict[str, Any] | None = None
        if offer:
            self.hid_after = self.srv.offer(self.name)
            first = self.beat()
        self.runner = become.HandoverRunner(
            kw.pop("client", self.client),
            pair_secret=f"{self.srv.pair_ids[self.name]}:{self.srv.k_of(self.name).hex()}",
            worker_data=self.worker_data,
            config_dir=self.config_dir,
            server_data_dir=self.server_data,
            lanes=1,
            handover=first,
            deps=self.deps,
            **kw,
        )
        return self.runner

    def run(self, **kw: Any) -> str:
        return self.make_runner(**kw).run()

    def resume(self) -> str:
        """워커가 다시 떴다 — 같은 폴더의 새 러너가 `handover-run.json` 에서 이어 간다."""
        self.runner = None
        first = self.beat()
        self.runner = become.HandoverRunner(
            self.client,
            pair_secret=f"{self.srv.pair_ids[self.name]}:{self.srv.k_of(self.name).hex()}",
            worker_data=self.worker_data,
            config_dir=self.config_dir,
            server_data_dir=self.server_data,
            lanes=1,
            handover=first,
            deps=self.deps,
        )
        return self.runner.run()

    # ── 읽기 ──

    def run_file(self) -> dict[str, Any] | None:
        p = self.worker_data / become.RUN_FILE
        return json.loads(p.read_text()) if p.exists() else None

    def infile(self) -> dict[str, Any] | None:
        p = self.server_data / "handover-in.json"
        return json.loads(p.read_text()) if p.exists() else None

    def failed_dir(self, hid: str) -> Path:
        return self.server_data.with_name(self.server_data.name + f".failed-{hid}")

    def last(self) -> dict[str, Any]:
        return self.srv.store.handover_last() or {}


# ── 점검(`offered`) ──────────────────────────────────────────────────────────


def test_ho16_a_target_with_another_version_is_refused(srv, tmp_path):  # HO16
    bed = Bed(tmp_path, srv)
    bed.deps.version = "0.0.1-other"
    assert bed.run() == "refused"
    assert srv.row() is None
    assert bed.last()["code"] == "target_version_differs"


def test_ho55_a_clock_3601_seconds_off_is_refused(srv, tmp_path):  # HO55
    bed = Bed(tmp_path, srv)
    bed.deps.now_fn = lambda: srv.clock.now.timestamp() + 3601
    assert bed.run() == "refused"
    assert bed.last()["code"] == "target_clock_skew"


def test_ho55_a_clock_3600_seconds_off_is_still_fine(srv, tmp_path):  # HO55
    bed = Bed(tmp_path, srv)
    bed.deps.now_fn = lambda: srv.clock.now.timestamp() + 3600
    bed.stop_after = 1
    bed.autostart = False
    assert bed.run() == "stopped"
    assert srv.row()["preflight"]["ready"] is True


def test_ho56_a_preset_script_the_target_lacks_is_listed_and_the_check_still_passes(
    srv, tmp_path, monkeypatch
):  # HO56
    gone = str(tmp_path / "only-on-a" / "deploy.sh")
    monkeypatch.setattr(
        srv.app, "_paths", lambda: [{"kind": "preset", "name": "deploy", "path": gone}]
    )
    bed = Bed(tmp_path, srv)
    bed.stop_after = 1
    bed.autostart = False
    bed.run()
    pre = srv.row()["preflight"]
    assert pre["ready"] is True
    assert {"kind": "preset", "name": "deploy", "path": gone} in pre["missing"]


def test_ho111_a_busy_port_is_not_reused_and_the_chosen_one_can_be_bound(srv, tmp_path):  # HO111
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    busy = holder.getsockname()[1]
    try:
        srv.cfg.server.port = busy
        bed = Bed(tmp_path, srv)
        bed.deps.port_free = become.port_is_free
        bed.stop_after = 1
        bed.autostart = False
        bed.run()
        to_url = srv.row()["to_url"]
        port = int(to_url.rsplit(":", 1)[1])
        assert port != busy
        probe = socket.socket()
        try:
            probe.bind(("0.0.0.0", port))
        finally:
            probe.close()
    finally:
        holder.close()


def test_ho62_a_windows_target_is_no_longer_refused(srv, tmp_path):  # HO62
    """M17 §4.6(F4): 결정 585 의 `target_windows` 거절은 뺐다 — Windows 대상도 점검을 통과한다.
    Windows 대상의 서비스 · 파일 갈래는 `test_m17_pr8_become.py` 가 본다."""
    bed = Bed(tmp_path, srv)
    bed.deps.platform = "win32"
    # 준비한 Windows 대상만 통과한다(M17 PR8 D1) — 준비 점검은 `test_m17_pr8_round1_become.py`
    bed.deps.prepared_ports = lambda: [8787]
    bed.deps.task_problem = lambda label, role, config: None
    bed.stop_after = 1
    bed.autostart = False
    bed.run()
    assert bed.last().get("code") != "target_windows"
    assert srv.row() is not None  # 점검을 통과해 교체가 제안됐다


# ── 복사 · 차이 · 상자 · 놓기 ─────────────────────────────────────────────────


def seed_files(srv: HandoverServer, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        p = srv.cfg.data_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


LOGS = {
    "jobs/1/log.txt": b"first log\n" * 50,
    "jobs/2/log.txt": b"second log\n" * 70,
    "blobs/aa/bb": b"\x00\x01blob" * 99,
}


def spy_fetch(bed: Bed) -> list[tuple[str, str | None, str | None]]:
    """`handover_fetch` 의 부름을 적는다 — `(무엇, 경로, 그때 단계)`."""
    seen: list[tuple[str, str | None, str | None]] = []
    real = bed.client.inner.handover_fetch

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        seen.append((what, path, bed.stages[-1] if bed.stages else None))
        runner = bed.runner
        bed.progress_at_fetch.append(runner.progress() if runner is not None else None)
        return real(what, hid, dest, path=path, on_bytes=on_bytes)

    bed.client.handover_fetch = fetch
    return seen


def test_ho112_after_the_first_copy_only_the_new_and_the_changed_files_are_fetched_again(
    srv, tmp_path
):  # HO112
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.progress_at_fetch = []
    seen = spy_fetch(bed)

    def after_copy() -> None:  # draining 동안 새 로그 하나와 바뀐 파일 하나
        seed_files(srv, {"jobs/3/log.txt": b"new log\n", "jobs/1/log.txt": b"changed\n" * 9})
        os.utime(srv.cfg.data_dir / "jobs/1/log.txt", ns=(1, 1))
        seen.append(("mark", None, "copy_done"))

    bed.hooks["copy_done"] = after_copy
    assert bed.run() == "committed"
    mark = seen.index(("mark", None, "copy_done"))
    after = [s for s in seen[mark:] if s[0] == "file"]
    assert sorted(p for _, p, _ in after) == ["jobs/1/log.txt", "jobs/3/log.txt"]
    for rel, data in {**LOGS, "jobs/3/log.txt": b"new log\n"}.items():
        want = b"changed\n" * 9 if rel == "jobs/1/log.txt" else data
        assert (srv.cfg.data_dir / rel).read_bytes() == want
        assert (bed.server_data / rel).read_bytes() == want


def test_ho113_a_received_file_whose_sum_differs_rolls_the_runner_back(srv, tmp_path):  # HO113
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_sum
    bed.client.handover_sum = lambda hid, path: {**real(hid, path), "sha256": "0" * 64}
    assert bed.run() == "rolled_back"
    assert srv.row() is None
    assert bed.last()["code"] == "runner_sum_mismatch"


def test_ho114_the_reported_bytes_never_go_down_and_end_at_the_total(srv, tmp_path):  # HO114
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.progress_at_fetch = []
    spy_fetch(bed)
    assert bed.run() == "committed"
    done = [p["done_bytes"] for p in bed.progress_at_fetch if p and p["phase"] == "copying"]
    assert done and done == sorted(done)
    total = sum(len(v) for v in LOGS.values())
    assert {p["total_bytes"] for p in bed.progress_at_fetch if p and p["phase"] == "copying"} == {
        total
    }
    copied = [b for b in bed.beats if b and b.get("state") in ("draining", "sealed")]
    assert copied
    assert srv.app._handover_progress["done_bytes"] == total


def test_ho115_an_existing_server_is_set_aside_with_the_same_bytes_not_deleted(
    srv, tmp_path
):  # HO115
    bed = Bed(tmp_path, srv)
    bed.config_dir.joinpath("server.toml").write_bytes(b"[server]\nport = 9999\n")
    bed.server_data.mkdir(parents=True)
    (bed.server_data / "rcm.sqlite3").write_bytes(b"old database bytes")
    (bed.server_data / "keep.txt").write_bytes(b"old file")
    assert bed.run() == "committed"
    hid = bed.hid_after
    replaced = bed.config_dir / f"handover-replaced-{hid}" / "server.toml"
    before = bed.server_data.with_name(bed.server_data.name + f".before-{hid}")
    assert replaced.read_bytes() == b"[server]\nport = 9999\n"
    assert (before / "rcm.sqlite3").read_bytes() == b"old database bytes"
    assert (before / "keep.txt").read_bytes() == b"old file"
    assert (bed.server_data / "rcm.sqlite3").read_bytes() != b"old database bytes"


def test_ho72_a_runner_killed_after_the_database_is_placed_picks_up_and_finishes(
    srv, tmp_path
):  # HO72
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.crash_at = "place:3"
    with pytest.raises(Crash):
        bed.run()
    marker = bed.infile()  # S-1 이 읽는 표식은 DB 를 놓기 전에 이미 있다
    assert marker is not None and marker["live"] is False and marker["confirm_sent"] is False
    assert (bed.server_data / "rcm.sqlite3").exists()
    assert not (bed.server_data / "pair.key").exists()
    assert bed.resume() == "committed"
    assert (bed.server_data / "pair.key").read_bytes() == srv.pair_key
    assert srv.marker() is not None
    # 이어 받은 러너는 끝낸 단계를 다시 하지 않는다. ② 를 다시 하면 ③ 에서 놓은 DB 를 옛 서버의
    # 흔적으로 보고 `.before-<id>` 로 옮긴다. 처음부터 흔적이 없었으니 그 폴더는 없어야 한다
    hid = bed.hid_after
    assert not bed.server_data.with_name(bed.server_data.name + f".before-{hid}").exists()


def test_ho67_a_box_with_a_changed_tag_leaves_no_pair_key_and_a_stays_the_coordinator(
    srv, tmp_path
):  # HO67
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_boxes

    def tampered(hid):
        out = real(hid)
        tag = out["boxes"]["key_box"]["tag"]
        out["boxes"]["key_box"]["tag"] = ("0" if tag[0] != "0" else "1") + tag[1:]
        return out

    bed.client.handover_boxes = tampered
    assert bed.run() == "rolled_back"
    assert not (bed.server_data / "pair.key").exists()
    assert srv.row() is None and bed.last()["code"] == "runner_box_tag"
    assert srv.marker() is None


def test_ho58_a_full_disk_while_receiving_a_file_rolls_back_before_any_key_is_written(
    srv, tmp_path
):  # HO58
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)

    def full(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")

    bed.client.handover_fetch = full
    assert bed.run() == "rolled_back"
    assert not (bed.server_data / "pair.key").exists()
    assert srv.row() is None


def test_ho11_a_failing_link_while_writing_pair_key_leaves_a_without_a_marker(
    srv, tmp_path
):  # HO11
    bed = Bed(tmp_path, srv)

    def no_link(src, dst):
        raise OSError(errno.EPERM, "hard links are not allowed here")

    bed.deps.link = no_link
    assert bed.run() == "rolled_back"
    assert srv.marker() is None
    assert srv.row() is None
    assert not (bed.server_data / "pair.key").exists()


def test_ho13_no_secret_value_leaks_into_logs_state_or_temp_files(srv, tmp_path):  # HO13
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    server_logs: list[str] = []
    real_log = srv.app.log
    srv.app.log = lambda msg: (server_logs.append(str(msg)), real_log(msg))[1]
    assert bed.run() == "committed"
    hid = bed.hid_after
    retire = (
        (srv.cfg.data_dir / "handover" / hid / "retire.secret").read_bytes()
        if (srv.cfg.data_dir / "handover" / hid / "retire.secret").exists()
        else b""
    )
    sentinels: dict[str, list[bytes]] = {}
    for label, raw in {
        "pair.key": srv.pair_key,
        "token": srv.tokens[NAME].encode(),
        "pair_secret": srv.k_of(NAME),
        "dh_b_secret": DH_SENTINEL.to_bytes(32, "big"),
    }.items():
        sentinels[label] = [
            raw,
            raw.hex().encode(),
            base64.b64encode(raw),
            base64.urlsafe_b64encode(raw),
        ]
    sentinels["dh_b_secret"].append(format(DH_SENTINEL, "x").encode())
    sentinels["dh_b_secret"].append(str(DH_SENTINEL).encode())
    haystacks: dict[str, bytes] = {
        "worker logs": "\n".join(bed.logs).encode(),
        "server logs": "\n".join(server_logs).encode(),
    }
    run_file = bed.worker_data / become.RUN_FILE
    if run_file.exists():
        haystacks["handover-run.json"] = run_file.read_bytes()
    for base in (bed.worker_data, bed.config_dir):
        for p in base.rglob("*"):
            if p.is_file() and p.name != "server.toml":
                haystacks[str(p)] = p.read_bytes()
    for p in bed.root.rglob("*"):
        if p.is_file() and p.suffix in (".tmp", ".part"):
            haystacks[str(p)] = p.read_bytes()
    for label, forms in sentinels.items():
        for where, blob in haystacks.items():
            for form in forms:
                assert form not in blob, f"{label} leaked into {where}"
    assert retire == b"" or retire.hex().encode() not in haystacks["worker logs"]


# ── 서비스 · 대기 · 확인 · 되돌림 ─────────────────────────────────────────────


def test_ho50_a_server_that_never_turns_pending_rolls_everything_back(srv, tmp_path):  # HO50
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.health_answer = None  # 포트를 다른 프로세스가 잡아 서버가 뜨지 못했다
    assert bed.run() == "rolled_back"
    hid = bed.last()["id"]
    assert bed.failed_dir(hid).is_dir()
    assert not bed.server_data.exists()
    assert srv.row() is None and srv.marker() is None
    status, _ = srv.submit()
    assert status == 201
    assert bed.last()["code"] == "runner_server_not_pending"
    assert bed.run_file() is None
    assert bed.restarts == 1  # 워커는 평소 워커로 다시 선다


def test_ho74_a_confirm_that_answers_no_handover_rolls_the_runner_back(srv, tmp_path):  # HO74
    bed = Bed(tmp_path, srv)
    bed.hooks["confirm_marked"] = lambda: srv.api("DELETE", "/api/handover")
    assert bed.run() == "rolled_back"
    hid = bed.last()["id"]
    assert bed.failed_dir(hid).is_dir()
    assert srv.marker() is None


STAGES = [
    "step:copy",
    "step:wait_seal",
    "step:fetch_sealed",
    "step:place",
    "place:1",
    "place:2",
    "place:3",
    "place:4",
    "place:5",
    "step:services",
    "step:wait_pending",
    "step:commit",
    "confirm_marked",
]


@pytest.mark.parametrize("stage", STAGES)
def test_ho8_a_runner_killed_at_any_boundary_ends_with_exactly_one_coordinator(
    srv, tmp_path, stage
):  # HO8
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.crash_at = stage
    with pytest.raises(Crash):
        bed.run()
    assert bed.run_file() is not None  # 러너를 띄울 때부터 있다
    bed.resume()
    a_main = srv.marker() is None
    b_main = srv.marker() is not None and (bed.infile() or {}).get("retired_proof") is not None
    b_files = (bed.server_data / "rcm.sqlite3").exists()
    assert a_main != b_main
    assert a_main != b_files


def test_ho63_a_killed_runner_after_confirm_leaves_a_pending_b_that_loses_sight_of_a(
    srv, tmp_path
):  # HO63
    bed = Bed(tmp_path, srv)
    bed.crash_at = "confirm_answered"
    with pytest.raises(Crash):
        bed.run()
    infile = bed.infile()
    assert infile["confirm_sent"] is True and infile["retired_proof"] is None
    assert srv.marker() is not None  # A 는 이미 은퇴했다
    seen = infile["old_main_last_seen"]
    assert seen is not None
    assert srv.clock.now.timestamp() - seen <= 60  # 방금 A 의 답을 받았다


def test_ho157_a_runner_that_saw_the_seal_never_rolls_back_for_a_silent_a(srv, tmp_path):  # HO157
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    t0: dict[str, float] = {}

    def down() -> None:
        bed.client.down = True
        t0["at"] = srv.clock.mono()

    bed.hooks["step:fetch_sealed"] = down
    bed.stop_when = lambda: "at" in t0 and srv.clock.mono() - t0["at"] >= 300
    assert bed.run() == "stopped"
    hid = bed.hid
    assert not bed.failed_dir(hid).exists()
    assert (bed.run_file() or {}).get("step") == "fetch_sealed"


def test_ho158_a_runner_before_the_seal_rolls_back_after_121_silent_seconds(srv, tmp_path):  # HO158
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    t0: dict[str, float] = {}

    def down() -> None:
        bed.client.down = True
        t0["at"] = srv.clock.mono()

    bed.hooks["step:copy"] = down
    bed.stop_when = lambda: "at" in t0 and srv.clock.mono() - t0["at"] >= 400
    assert bed.run() == "rolled_back"
    assert srv.clock.mono() - t0["at"] <= 130
    assert not (bed.config_dir / "server.toml").exists()
    assert bed.run_file() is None


def install_retired_main(bed: Bed, fake_services, port: int) -> Path:  # noqa: F811
    """은퇴 모드로 도는 옛 메인의 흔적 — `server.toml` · `handed-over.json` · 서버 서비스 파일."""
    server_toml = bed.config_dir / "server.toml"
    # 경로는 슬래시로 — Windows 의 역슬래시는 TOML 문자열에서 이스케이프다
    server_toml.write_text(
        f'[server]\nport = {port}\ndata_dir = "{bed.server_data.as_posix()}"\n', encoding="utf-8"
    )
    bed.server_data.mkdir(parents=True)
    (bed.server_data / "handed-over.json").write_text(
        json.dumps({"v": 1, "kind": "handover", "id": "old1", "to_url": "http://x:1", "at": "t"})
    )
    manager = core_setup.manager_of(os.sys.platform)
    label = core_setup.default_label("coordinator")
    data = rcm_setup._render_service(
        SimpleNamespace(role="coordinator", config=server_toml),
        manager,
        rcm=Path("/opt/rcm/bin/rcm"),
        home=fake_services.home,
        label=label,
        log=fake_services.home / "rcm.log",
    )
    place = core_setup.install_path(label, manager, fake_services.home)
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_bytes(data)
    bed.deps.scan_services = lambda: install.SYSTEM.scan()
    return server_toml


@pytest.mark.skipif(sys.platform != "darwin", reason="FakeServices fakes only launchctl")
def test_ho159_a_retired_old_main_as_the_target_loses_its_service_and_keeps_its_port(
    srv,
    tmp_path,
    fake_services,  # noqa: F811
    monkeypatch,
):  # HO159
    bed = Bed(tmp_path, srv)
    install_retired_main(bed, fake_services, 9411)
    bed.deps.port_free = lambda port: port != 9411  # 은퇴 모드의 서버가 그 포트를 쥐고 있다
    removed: list[tuple[str, str, bool]] = []
    real = install.remove_service

    def spy(label, *, manager, from_inside=False):
        removed.append((label, manager, from_inside))
        return real(label, manager=manager, from_inside=from_inside)

    monkeypatch.setattr(install, "remove_service", spy)
    assert bed.run() == "committed"
    assert srv.row()["to_url"].endswith(":9411")
    label = core_setup.default_label("coordinator")
    assert (label, core_setup.manager_of(os.sys.platform), False) in removed


def test_ho173_a_target_with_only_a_server_toml_and_a_marker_still_gets_them_moved(
    srv,
    tmp_path,
    fake_services,  # noqa: F811
):  # HO173
    bed = Bed(tmp_path, srv)
    old = install_retired_main(bed, fake_services, 9412)
    old_text = old.read_text()
    bed.deps.port_free = lambda port: port != 9412
    assert bed.run() == "committed"
    hid = bed.hid_after
    before = bed.server_data.with_name(bed.server_data.name + f".before-{hid}")
    assert (before / "handed-over.json").is_file()
    assert (bed.config_dir / f"handover-replaced-{hid}" / "server.toml").read_text() == old_text
    assert not (bed.server_data / "handed-over.json").exists()
    from remote_ci_monitor.config import load_server_config
    from remote_ci_monitor.handover import pre_serve

    cfg = load_server_config(bed.config_dir / "server.toml", check_tools=False)
    pre = pre_serve(cfg, lambda: srv.pair_key, lambda msg: None)
    assert pre.exit is None and pre.retired is None  # 은퇴 모드로 뜨지 않는다


def test_ho178_a_confirm_refused_as_unreachable_twice_is_retried_not_rolled_back(
    srv, tmp_path
):  # HO178
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_confirm
    calls: list[int] = []

    def confirm(body):
        calls.append(1)
        if len(calls) <= 2:
            raise ClientError(
                409,
                "the old coordinator cannot reach the new one",
                {"code": "handover_target_unreachable", "to_url": "http://x"},
            )
        return real(body)

    bed.client.handover_confirm = confirm
    assert bed.run() == "committed"
    assert len(calls) == 3
    assert not bed.failed_dir(bed.hid_after).exists()
    assert bed.infile()["retired_proof"]
    assert any("cannot reach this machine" in line for line in bed.logs)


# ── 끝에서 끝: 러너가 놓은 자리에서 진짜로 뜬 B ─────────────────────────────────
#
# 러너가 `committed` 로 끝나면 B 의 설정 · data_dir 이 놓여 있다. 같은 파일들로 진짜 `App` 을 띄워
# (`serve()` 와 같은 순서: 판정 S-1~S-5 → 앱) 사용자가 보는 것을 B 에서 읽는다.


class StartedB:
    def __init__(self, bed: Bed, srv: HandoverServer, monkeypatch):
        from remote_ci_monitor import server as server_mod
        from remote_ci_monitor.config import load_server_config
        from remote_ci_monitor.handover import startup_check
        from remote_ci_monitor.server import App, make_server
        from remote_ci_monitor.store import Store

        monkeypatch.setattr(server_mod, "advertise_enabled", lambda s: False)
        cfg = load_server_config(bed.config_dir / "server.toml", check_tools=False)
        cfg.server.bind, cfg.server.port, cfg.server.admission = "127.0.0.1", 0, "always"
        cfg.presets, cfg.repos = srv.cfg.presets, srv.cfg.repos
        self.cfg, self.srv = cfg, srv
        self.store = Store(cfg.data_dir / "rcm.sqlite3")
        startup = startup_check(self.store, cfg, lambda msg: None)
        # B 는 A 와 같은 시계로 산다 — 벽시계면 A 의 가짜 시각(T0)에 끝난 잡이 보존 기간을 넘겨
        # B 의 청소기가 기동하자마자 로그를 지운다(ho4 가 -n 6 에서 가끔 빨강이던 원인)
        self.app = App(
            cfg,
            self.store,
            pair_key=(cfg.data_dir / "pair.key").read_bytes(),
            now_fn=lambda: srv.clock.now,
        )
        self.app.handover_startup = startup
        self.app.handover_autoretire = False
        self.httpd = make_server(self.app, bind="127.0.0.1", port=0)
        self.port = self.httpd.server_address[1]
        threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
        ).start()
        self.app.start()

    def req(self, method: str, path: str, *, token: str | None = None, json_body: Any = None):
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        hdrs: dict[str, str] = {}
        if token:
            hdrs["Authorization"] = f"Bearer {self.srv.tokens.get(token, token)}"
        data = None
        if json_body is not None:
            data = json.dumps(json_body).encode()
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=hdrs)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        try:
            return resp.status, json.loads(payload) if payload else None
        except json.JSONDecodeError:
            return resp.status, payload

    def go_live(self) -> None:
        """러너가 적어 둔 `retired_proof` 를 대기 B 가 1초마다 보는 것을 한 번 부른다."""
        self.app.tick_pending()
        assert self.store.handover_row() is None, "B did not go live"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.app.shutdown()
        self.store.close()


@pytest.fixture
def started(srv, tmp_path, monkeypatch):
    made: list[StartedB] = []

    def make(bed: Bed) -> StartedB:
        assert bed.run() == "committed"
        b = StartedB(bed, srv, monkeypatch)
        made.append(b)
        return b

    yield make
    for b in made:
        b.close()


def job_rows(store) -> list[dict[str, Any]]:
    cols = "id, state, preset, inputs_json, priority, requester_name, requester_label"
    rows = store._conn().execute(f"SELECT {cols} FROM jobs ORDER BY id").fetchall()
    return [dict(r) for r in rows]


TREE_BODY = {
    "preset": "ok",
    "inputs": {},
    "source": {
        "mode": "tree",
        "repo": "org/app",
        "base_sha": "abc123f",
        "dirty": True,
        "tree_hash": "f" * 64,
        "bytes": 10,
    },
    "requester_label": "alice@host",
    "join": False,
}


def test_ho61_the_placed_pair_key_is_a_32_byte_0600_regular_file_with_a_s_bytes(
    srv, tmp_path
):  # HO61
    bed = Bed(tmp_path, srv)
    assert bed.run() == "committed"
    key = bed.server_data / "pair.key"
    assert key.is_file() and not key.is_symlink()
    assert only_me(key)
    assert key.read_bytes() == srv.pair_key and len(srv.pair_key) == 32


def test_ho116_a_s_own_token_reaching_a_pending_b_makes_it_live(srv, tmp_path, started):  # HO116
    bed = Bed(tmp_path, srv)
    b = started(bed)
    hid = bed.hid_after
    assert b.store.handover_row()["state"] == ch.PENDING
    sealed = json.loads((srv.cfg.data_dir / "handover" / hid / "self-worker.json").read_text())
    status, _ = b.req("POST", "/worker/register", token=sealed["token"], json_body={})
    assert status == 503  # 그 요청은 받지 않는다 — 그러나 B 의 `handover` 는 null 이 된다
    assert b.store.handover_row() is None


@pytest.mark.parametrize("paused_before", [True, False])
def test_ho57_the_pause_before_the_move_is_kept_and_a_pause_made_for_it_is_lifted(
    srv, tmp_path, started, paused_before
):  # HO57
    if paused_before:
        srv.store.set_paused("macmini-admin", srv.clock.now, reason="maintenance")
    bed = Bed(tmp_path, srv)
    b = started(bed)
    assert b.store.get_paused() is not None  # 대기 B 는 정지 상태다
    b.go_live()
    paused = b.store.get_paused()
    if paused_before:
        assert paused is not None and paused.by == "macmini-admin"
    else:
        assert paused is None


def test_ho3_the_queue_is_the_same_on_b_as_it_was_on_a(srv, tmp_path, started):  # HO3
    jobs = [
        srv.queued_job(priority="low"),
        srv.queued_job(token="admin", priority="high"),
        srv.queued_job(priority="normal"),
    ]
    gone = srv.queued_job()
    srv.cancel(gone)
    before = job_rows(srv.store)
    assert len(before) == 4 and {r["id"] for r in before} >= set(jobs)
    bed = Bed(tmp_path, srv)
    b = started(bed)
    assert job_rows(b.store) == before  # 대기 B 는 아직 아무 잡도 시작하지 않는다
    b.go_live()


def test_ho78_queued_tree_jobs_keep_their_uploaded_trees_on_b(srv, tmp_path, started):  # HO78
    whole = srv.queued_job()
    cached = srv.queued_job()
    names = [f"jobs/{whole}/tree.tar.gz", f"jobs/{cached}/tree.tar.gz"]
    sent = {
        n: (srv.cfg.data_dir / n).read_bytes() for n in names if (srv.cfg.data_dir / n).exists()
    }
    assert sent, "the uploads should be on disk on A"
    bed = Bed(tmp_path, srv)
    b = started(bed)
    states = {r["id"]: r["state"] for r in job_rows(b.store)}
    assert states[whole] == states[cached] == "queued"
    for name, raw in sent.items():
        assert (b.cfg.data_dir / name).read_bytes() == raw


def test_ho4_job_numbers_continue_and_a_finished_jobs_log_is_the_same_bytes(
    srv, tmp_path, started
):  # HO4
    srv.registered("build-03")
    done = srv.queued_job()
    assert srv.claimed("build-03") == done
    srv.log("build-03", done, b"line one\nline two\n")
    srv.finish("build-03", done, "succeeded", exit_code=0)
    last = srv.queued_job()
    log_a = (srv.cfg.data_dir / "jobs" / str(done) / "log.txt").read_bytes()
    assert log_a
    bed = Bed(tmp_path, srv)
    b = started(bed)
    # B 의 청소기가 한 회차 돈 뒤에도 로그가 그대로다 — 회차를 직접 불러 순서를 고정한다
    b.app.retention.sweep_once()
    assert (b.cfg.data_dir / "jobs" / str(done) / "log.txt").read_bytes() == log_a
    b.go_live()
    status, new = b.req("POST", "/jobs", token="alice", json_body=TREE_BODY)
    assert status == 201 and new["job_id"] > last


def test_ho79_ho70_ho121_the_outside_folders_arrive_with_the_same_bytes(
    srv, tmp_path, started
):  # HO79 HO70 HO121
    shelf, binaries = tmp_path / "outside-shelf", tmp_path / "outside-bin"
    for folder in (shelf, binaries):
        folder.mkdir()
    items = {"first.zip": b"shelf item one" * 40, "second.zip": b"shelf item two" * 55}
    for name, raw in items.items():
        (shelf / name).write_bytes(raw)
    bins = {"rcmw": b"\x7fELF-ish" * 90, "SHA256SUMS": b"sums\n" * 5}
    for name, raw in bins.items():
        (binaries / name).write_bytes(raw)
    srv.cfg.server.shelf_dir, srv.cfg.server.worker_binaries_dir = str(shelf), str(binaries)
    conf = tmp_path / "a-conf"
    conf.mkdir()
    (conf / "server.toml").write_text(
        f'[server]\nport = 8787\nshelf_dir = "{shelf}"\nworker_binaries_dir = "{binaries}"\n'
    )
    srv.cfg.path = conf / "server.toml"
    bundle = srv.cfg.data_dir / "artifacts" / "7" / "bundle.tar"
    bundle.parent.mkdir(parents=True)
    bundle.write_bytes(b"bundle bytes" * 33)
    bed = Bed(tmp_path, srv)
    b = started(bed)
    data = b.cfg.data_dir
    assert (data / "artifacts" / "7" / "bundle.tar").read_bytes() == bundle.read_bytes()  # HO79
    for name, raw in items.items():  # HO70
        assert (data / "shelf" / name).read_bytes() == raw
    for name, raw in bins.items():  # HO121
        assert (data / "worker-binaries" / name).read_bytes() == raw
    assert b.cfg.server.worker_binaries_dir == str(data / "worker-binaries")


def test_ho5_a_job_running_on_a_remote_worker_finishes_and_its_result_is_on_b(
    srv, tmp_path, started
):  # HO5
    srv.registered("build-03")
    jid = srv.queued_job()
    assert srv.claimed("build-03") == jid
    bed = Bed(tmp_path, srv)
    finished: list[int] = []

    def worker_finishes(_bed: Bed) -> None:
        if bed.waits >= 3 and not finished:
            finished.append(jid)
            srv.finish("build-03", jid, "succeeded", exit_code=0)
            srv.app.tick_handover()

    bed.on_wait = worker_finishes
    b = started(bed)
    assert finished
    row = b.store._conn().execute("SELECT state, exit_code FROM jobs WHERE id=?", (jid,)).fetchone()
    assert (row["state"], row["exit_code"]) == ("succeeded", 0)


def test_ho6_an_open_irreversible_hold_is_still_open_on_b(srv, tmp_path, started):  # HO6
    jid = srv.queued_job()
    conn = srv.store._conn()
    conn.execute(
        "INSERT INTO irreversible_holds (job_id, concurrency_group, concurrency_scope, pool, "
        "cause, created_at) VALUES (?, 'irreversible:deploy', 'global', 'default', "
        "'worker_lost', 1.0)",
        (jid,),
    )
    before = srv.store.open_holds()
    assert len(before) == 1
    bed = Bed(tmp_path, srv)
    b = started(bed)
    b.go_live()
    assert b.store.open_holds() == before
    done = b.store.release_hold(jid, kind="manual", by="admin", reason=None, now=srv.clock.now)
    assert done is not None and done["released_by"] == "admin"


def test_ho12_every_token_answers_whoami_on_b_as_it_did_on_a(srv, tmp_path, started):  # HO12
    def table(ask) -> dict[str, tuple[int, Any]]:
        out = {}
        for name, secret in sorted(srv.tokens.items()):
            status, doc = ask("GET", "/api/whoami", secret)
            out[name] = (status, doc.get("kind") if isinstance(doc, dict) else None)
        return out

    mine = table(lambda m, p, t: srv.req(m, p, token=t))
    assert mine["admin"][0] == 200
    bed = Bed(tmp_path, srv)
    b = started(bed)
    b.go_live()
    assert table(lambda m, p, t: b.req(m, p, token=t)) == mine


def test_ho27_a_client_that_never_paired_sends_its_next_job_to_b_not_to_a(
    srv, tmp_path, started
):  # HO27
    bed = Bed(tmp_path, srv)
    b = started(bed)
    b.go_live()
    jobs_on_a = srv.jobs_count()
    status, _ = b.req("POST", "/jobs", token="alice", json_body=TREE_BODY)
    assert status == 201
    assert srv.jobs_count() == jobs_on_a  # A 의 DB 에는 생기지 않는다


def test_ho28_the_target_machines_remote_worker_row_is_gone_on_b(srv, tmp_path, started):  # HO28
    bed = Bed(tmp_path, srv)
    b = started(bed)
    q = "SELECT name FROM workers WHERE name=?"
    # 지울 행이 정말 옮겨져 있어야 「지웠다」가 뜻을 가진다
    assert [r[0] for r in b.store._conn().execute(q, (NAME,)).fetchall()] == [NAME]
    b.go_live()
    assert b.store._conn().execute(q, (NAME,)).fetchall() == []
    sessions = (
        b.store._conn()
        .execute("SELECT 1 FROM worker_sessions WHERE worker_name=?", (NAME,))
        .fetchall()
    )
    assert sessions == []


def test_ho173_the_new_coordinator_takes_jobs_once_live_and_not_before(
    srv, tmp_path, started
):  # HO173
    bed = Bed(tmp_path, srv)
    b = started(bed)
    status, doc = b.req("POST", "/jobs", token="alice", json_body=TREE_BODY)
    assert status == 409 and doc["code"] == "handing_over"
    b.go_live()
    assert b.req("POST", "/jobs", token="alice", json_body=TREE_BODY)[0] == 201


def test_ho119_ho120_the_release_secrets_and_the_outside_token_file_are_placed_0600(
    srv, tmp_path
):  # HO119 HO120
    from remote_ci_monitor.config import RepoConfig

    conf = tmp_path / "a-conf"
    (conf / "secrets" / "app").mkdir(parents=True)
    keys = {
        "release.key": os.urandom(12).hex().encode(),
        "extra.pem": os.urandom(12).hex().encode(),
    }
    for name, raw in keys.items():
        (conf / "secrets" / "app" / name).write_bytes(raw)
    outside = tmp_path / "somewhere" / "app.token"
    outside.parent.mkdir()
    cred = os.urandom(12).hex().encode()
    outside.write_bytes(cred)
    (conf / "server.toml").write_text(
        f'[server]\nport = 8787\n\n[[repos]]\nname = "app"\nurl = "u"\ntoken_file = "{outside}"\n'
    )
    srv.cfg.path = conf / "server.toml"
    srv.cfg.repos = (RepoConfig(name="app", url="u", token_file=str(outside)),)
    bed = Bed(tmp_path, srv)
    assert bed.run() == "committed"
    for name, raw in keys.items():  # HO119
        placed = bed.config_dir / "secrets" / "app" / name
        assert placed.read_bytes() == raw and only_me(placed)
    token_file = bed.config_dir / "repo-tokens" / "app.token"  # HO120
    assert token_file.read_bytes() == cred
    text = (bed.config_dir / "server.toml").read_text()
    assert str(token_file) in text and str(outside) not in text


# ── 옛 메인의 정리(§4.6 ⑦) ───────────────────────────────────────────────────────


def retired_a(tmp_path: Path, *, became_sub: bool = False) -> dict[str, Path]:
    """은퇴한 옛 메인 A 의 디스크 — 비밀과 옮긴 파일이 아직 남아 있다."""
    data = tmp_path / "old" / "data"
    conf = tmp_path / "old" / "conf"
    worker = tmp_path / "old" / "worker"
    shelf = tmp_path / "old" / "outside-shelf"
    for folder in (data, conf / "secrets" / "app", worker, shelf):
        folder.mkdir(parents=True)
    (shelf / ".rcm-shelf").write_bytes(b"")
    (shelf / "kept.zip").write_bytes(b"shelf")
    files = {
        "pair.key": b"k" * 32,
        "ssh/id_ed25519": b"ssh secret",
        "rcm.sqlite3": b"SQLite format 3\x00",
        "rcm.sqlite3-wal": b"wal",
        "handover/h1/retire.secret": b"retire",
        "jobs/1/log.txt": b"log",
        "blobs/aa/bb": b"blob",
        "artifacts/1/bundle.tar": b"tar",
        "worker-binaries/rcmw": b"bin",
    }
    for rel, raw in files.items():
        p = data / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
    marker = {"id": "h1", "to_url": "http://b.example:8787"}
    if became_sub:
        marker["became_sub_at"] = "2026-12-01T00:00:00Z"
    (data / "handed-over.json").write_text(json.dumps(marker))
    (conf / "server.toml").write_text(f'[server]\ndata_dir = "{data}"\nshelf_dir = "{shelf}"\n')
    (conf / "secrets" / "app" / "release.key").write_bytes(b"release")
    path = worker / "retired-server.json"
    path.write_text(
        json.dumps(
            {
                "v": 1,
                "id": "h1",
                "to_url": "http://b.example:8787",
                "pair_id": "p",
                "server_config": str(conf / "server.toml"),
                "server_data_dir": str(data),
                "secrets_dir": str(conf / "secrets"),
                "done": False,
            }
        )
    )
    return {"data": data, "conf": conf, "path": path, "shelf": shelf}


def test_ho155_the_old_coordinators_secrets_and_moved_files_are_removed_after_b_accepts_it(
    tmp_path,
):  # HO155
    a = retired_a(tmp_path, became_sub=True)
    assert become.clean_retired_server(a["path"]) is True
    data = a["data"]
    for gone in ("pair.key", "ssh", "handover", "jobs", "blobs", "artifacts", "worker-binaries"):
        assert not (data / gone).exists(), gone
    assert not list(data.glob("rcm.sqlite3*"))
    assert (data / "handed-over.json").is_file()  # 은퇴 모드가 읽는다
    assert (a["conf"] / "server.toml").is_file()  # 비밀이 없다
    assert not (a["conf"] / "secrets").exists()
    assert not a["shelf"].exists()  # `.rcm-shelf` 표식이 있는 data_dir 밖 폴더
    assert json.loads(a["path"].read_text())["done"] is True
    assert become.clean_retired_server(a["path"]) is False  # 두 번째는 할 일이 없다


def test_ho155_a_folder_without_the_shelf_mark_is_not_removed(tmp_path):  # HO155
    a = retired_a(tmp_path, became_sub=True)
    (a["shelf"] / ".rcm-shelf").unlink()
    become.clean_retired_server(a["path"])
    assert (a["shelf"] / "kept.zip").is_file()


def test_ho188_a_missing_sub_mark_is_added_before_anything_is_removed(tmp_path):  # HO188
    a = retired_a(tmp_path, became_sub=False)
    assert become.clean_retired_server(a["path"]) is True
    marker = json.loads((a["data"] / "handed-over.json").read_text())
    assert marker["became_sub_at"]
    assert not list(a["data"].glob("rcm.sqlite3*"))


def test_ho188_when_the_mark_cannot_be_written_nothing_is_removed(tmp_path, monkeypatch):  # HO188
    a = retired_a(tmp_path, became_sub=False)

    def refuse(*args, **kw):
        raise OSError(errno.EROFS, "read-only")

    monkeypatch.setattr(become, "update_marker", refuse)
    logs: list[str] = []
    assert become.clean_retired_server(a["path"], logs.append) is False
    assert (a["data"] / "pair.key").read_bytes() == b"k" * 32
    assert (a["data"] / "rcm.sqlite3").is_file() and (a["conf"] / "secrets").is_dir()
    assert json.loads(a["path"].read_text())["done"] is False
    assert logs


def test_ho156_a_proof_that_fails_leaves_the_old_pair_key_byte_for_byte(tmp_path):  # HO156
    """워커 쪽 — 등록 직전의 증명이 틀리면 정리는 불리지 않는다(`_pair_registered` 앞이다)."""
    from test_pairing_client import Coordinator, Recorder, jbody
    from test_pairing_worker_e2e import Harness, ok_register, spec_ok

    rec, coord = Recorder(), Coordinator()
    try:
        a = retired_a(tmp_path, became_sub=True)
        good = coord.hello_route()
        armed: list[bool] = []

        def hello(r, s):
            if armed:  # 시작 확인까지는 맞고 등록 직전의 hello 만 틀린 MAC 이다
                return jbody(200, {"v": 1, "challenge": "0" * 64, "mac": "0" * 64})
            return good(r, s)

        rec.routes[("POST", "/pair/hello")] = hello
        rec.routes[("GET", "/worker/spec")] = spec_ok
        rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w1"})
        rec.routes[("POST", "/worker/register")] = ok_register
        h = Harness(tmp_path, rec, coord, max_waits=3)
        doc = json.loads(a["path"].read_text())
        doc["to_url"] = rec.url
        h.cfg.data_path.mkdir(parents=True, exist_ok=True)
        (h.cfg.data_path / "retired-server.json").write_text(json.dumps(doc))
        h.w.check_protocol()
        h.w.prepare_sessions()
        armed.append(True)
        with pytest.raises(BaseException):  # noqa: B017, PT011 — 종료 사유는 이 시험의 주제가 아니다
            h.w.register()
        assert not any(p.endswith("/worker/register") for p in rec.paths()), rec.paths()
        assert (a["data"] / "pair.key").read_bytes() == b"k" * 32
        assert json.loads((h.cfg.data_path / "retired-server.json").read_text())["done"] is False
    finally:
        rec.close()


def test_ho155_the_workers_registration_at_the_new_address_runs_the_cleanup(tmp_path):  # HO155
    from test_pairing_client import Coordinator, Recorder
    from test_pairing_worker_e2e import Harness, ok_register, spec_ok

    rec, coord = Recorder(), Coordinator()
    try:
        a = retired_a(tmp_path, became_sub=False)
        rec.routes[("POST", "/pair/hello")] = coord.hello_route()
        rec.routes[("GET", "/worker/spec")] = spec_ok
        rec.routes[("GET", "/api/whoami")] = lambda r, s: __import__("test_pairing_client").jbody(
            200, {"name": "w1"}
        )
        rec.routes[("POST", "/worker/register")] = ok_register
        h = Harness(tmp_path, rec, coord, max_waits=3)
        doc = json.loads(a["path"].read_text())
        doc["to_url"] = rec.url
        (h.cfg.data_path).mkdir(parents=True, exist_ok=True)
        (h.cfg.data_path / "retired-server.json").write_text(json.dumps(doc))
        h.w.check_protocol()
        h.w.prepare_sessions()
        h.w.register()
        assert not (a["data"] / "pair.key").exists()
        assert (a["data"] / "handed-over.json").is_file()
        assert json.loads((h.cfg.data_path / "retired-server.json").read_text())["done"] is True
    finally:
        rec.close()


# ── 뒷길 CLI `rcm become-coordinator`(§4.5 12) ────────────────────────────────────


class FakeAdmin:
    """CLI 가 부르는 모양만 가진 대역 — A 의 admin 쪽과 이 기기 워커 토큰의 whoami."""

    def __init__(self, *, preflight: Any = None, states: list[dict[str, Any]] | None = None):
        self.calls: list[tuple[str, Any]] = []
        self.preflight = preflight
        self.states = list(states or [])
        self.last: dict[str, Any] | None = None
        self.unreachable = False

    def _gate(self) -> None:
        if self.unreachable:
            raise ClientError(0, "cannot reach the server: refused")

    def whoami(self) -> dict[str, Any]:
        self.calls.append(("whoami", None))
        self._gate()
        return {"name": NAME, "kind": "worker", "admin": False}

    def handover_offer(self, target: str) -> dict[str, Any]:
        self.calls.append(("offer", target))
        self._gate()
        return {"handover": {"id": "h1", "state": "offered", "preflight": None}}

    def handover_get(self) -> dict[str, Any]:
        self.calls.append(("get", None))
        self._gate()
        if self.states:
            cur = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            return {"handover": cur, "last": self.last}
        return {
            "handover": {"id": "h1", "state": "offered", "preflight": self.preflight},
            "last": self.last,
        }

    def handover_start(self, hid: str) -> dict[str, Any]:
        self.calls.append(("start", hid))
        return {}

    def handover_cancel(self, hid: str | None = None) -> dict[str, Any]:
        self.calls.append(("cancel", hid))
        return {}

    def handover_live(self, hid: str) -> dict[str, Any]:
        self.calls.append(("live", hid))
        return {}

    def did(self, name: str) -> bool:
        return any(c[0] == name for c in self.calls)


class Console:
    def __init__(self, **kw: Any):
        self.out: list[str] = []
        self.err: list[str] = []
        self.sleeps: list[float] = []
        self.answers = list(kw.pop("answers", []))
        self.kw = kw

    def run(self, admin: FakeAdmin, **flags: Any) -> int:
        args = SimpleNamespace(**{"yes": False, "cancel": False, "old_main_gone": False, **flags})
        return become.run_cli(
            args,
            server="http://old-main:8787",
            worker_token="worker-token-value",
            out=self.out.append,
            err=self.err.append,
            environ=self.kw.get("environ", {"RCM_TOKEN": "admin-token-value"}),
            is_tty=self.kw.get("tty", True),
            getpass_fn=lambda prompt: "typed-admin-token",
            ask=lambda prompt: self.answers.pop(0) if self.answers else "n",
            sleep=self.sleeps.append,
            make_client=lambda url, token: admin,
        )


READY = {"ready": True, "to_url": "http://b-host:8787", "missing": []}


def test_ho14_an_old_main_that_is_off_ends_1_and_this_machine_gets_no_server(srv, tmp_path):  # HO14
    bed = Bed(tmp_path, srv)
    admin = FakeAdmin()
    admin.unreachable = True
    con = Console()
    args = SimpleNamespace(yes=True, cancel=False, old_main_gone=False)
    assert (
        become.run_cli(
            args,
            server="http://old-main:8787",
            worker_token="w",
            out=con.out.append,
            err=con.err.append,
            environ={"RCM_TOKEN": "t"},
            is_tty=False,
            sleep=con.sleeps.append,
            make_client=lambda url, token: admin,
        )
        == 1
    )
    assert any("cannot reach" in line for line in con.err)
    assert not (bed.config_dir / "server.toml").exists() and not bed.server_data.exists()


def test_ho14_a_real_closed_port_ends_1_too(srv, tmp_path):  # HO14
    from remote_ci_monitor.client import Client

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    bed = Bed(tmp_path, srv)
    con = Console()
    args = SimpleNamespace(yes=True, cancel=False, old_main_gone=False)
    code = become.run_cli(
        args,
        server=f"http://127.0.0.1:{port}",
        worker_token="w",
        out=con.out.append,
        err=con.err.append,
        environ={"RCM_TOKEN": "t"},
        is_tty=False,
        sleep=con.sleeps.append,
        make_client=lambda url, token: Client(url, token),
    )
    assert code == 1
    assert not (bed.config_dir / "server.toml").exists() and not bed.server_data.exists()


def test_ho54_without_a_terminal_and_without_yes_old_main_gone_ends_2_and_changes_nothing():  # HO54
    admin = FakeAdmin(states=[{"id": "h1", "state": "pending"}])
    con = Console(tty=False)
    assert con.run(admin, old_main_gone=True) == 2
    assert not admin.did("live") and not admin.calls  # 한 번도 부르지 않았다
    assert con.err


def test_ho54_a_typed_n_leaves_a_pending_b_pending_and_y_goes_live():  # HO54
    admin = FakeAdmin(states=[{"id": "h1", "state": "pending"}])
    con = Console(answers=["n"])
    assert con.run(admin, old_main_gone=True) == 1 and not admin.did("live")
    con = Console(answers=["y"])
    assert con.run(admin, old_main_gone=True) == 0 and ("live", "h1") in admin.calls


def test_ho118_without_a_running_worker_the_preflight_never_comes_and_the_command_ends_1():  # HO118
    admin = FakeAdmin(preflight=None)
    con = Console(tty=False)
    assert con.run(admin, yes=True) == 1
    assert any("the worker on this machine is not running" in line for line in con.err)
    assert ("cancel", "h1") in admin.calls  # 걸어 둔 제안을 거두었다
    assert sum(con.sleeps) >= 60 and set(con.sleeps) == {2.0}  # 진짜 잠 없이 이음매로 센다


def test_the_command_asks_then_starts_and_follows_to_the_retirement():
    admin = FakeAdmin(
        preflight=READY,
        states=[
            {"id": "h1", "state": "offered", "preflight": READY},
            {"id": "h1", "state": "copying", "phase": "copying", "done_bytes": 1, "total_bytes": 4},
            {"id": "h1", "state": "retired"},
        ],
    )
    con = Console(answers=["y"])
    assert con.run(admin) == 0
    assert ("start", "h1") in admin.calls
    assert any("copying" in line for line in con.out)


def test_a_refused_preflight_is_shown_and_ends_1_without_starting():
    pre = {"ready": False, "code": "target_disk_short", "missing": []}
    admin = FakeAdmin(preflight=pre)
    con = Console(answers=["y"])
    assert con.run(admin) == 1
    assert not admin.did("start") and any("target_disk_short" in line for line in con.out)


def test_cancel_sends_one_delete_and_a_vanished_handover_is_unknown_3():
    admin = FakeAdmin()
    assert Console(tty=False).run(admin, cancel=True) == 0 and admin.did("cancel")
    admin = FakeAdmin(
        preflight=READY, states=[{"id": "h1", "state": "offered", "preflight": READY}]
    )
    admin.states = []
    admin.last = None

    def gone():
        admin.calls.append(("get", None))
        return {"handover": None, "last": None}

    admin.handover_get = gone  # type: ignore[method-assign]
    offered = {"handover": {"id": "h1", "state": "offered", "preflight": READY}}
    admin.handover_offer = lambda target: offered  # type: ignore[method-assign]
    assert Console(answers=["y"]).run(admin) == 3


def test_ho59_ctrl_c_while_the_old_main_drains_cancels_once_and_ends_130(srv, tmp_path):  # HO59
    from remote_ci_monitor.client import Client

    srv.registered("build-03")
    jid = srv.queued_job()
    assert srv.claimed("build-03") == jid  # 도는 잡이 있어 드레인이 끝나지 않는다
    con = Console(tty=False)
    answered = []

    def seam(seconds: float) -> None:
        con.sleeps.append(seconds)
        row = srv.row()
        assert row is not None
        if row["state"] == ch.OFFERED and not answered:
            answered.append(1)
            assert srv.answer(NAME, row["id"])[0] == 200
        elif row["state"] == ch.COPYING:
            srv.progress(NAME, row["id"], "copied")
        elif row["state"] == ch.DRAINING:
            raise KeyboardInterrupt

    args = SimpleNamespace(yes=True, cancel=False, old_main_gone=False)
    code = become.run_cli(
        args,
        server=f"http://127.0.0.1:{srv.port}",
        worker_token=srv.tokens[NAME],
        out=con.out.append,
        err=con.err.append,
        environ={"RCM_TOKEN": srv.tokens["admin"]},
        is_tty=False,
        sleep=seam,
        make_client=lambda url, token: Client(url, token),
    )
    assert code == 130
    assert srv.row() is None  # A 의 상태가 null 이다
    assert (srv.store.handover_last() or {}).get("code") == ch.CODE_ADMIN_CANCELLED


def test_ho10_a_paired_auto_worker_finds_the_new_coordinator_and_registers(
    srv, tmp_path, started
):  # HO10
    import remote_ci_monitor.remote_worker as rw
    from remote_ci_monitor.config import WorkerConfig

    srv.paired("w-auto", register=False)
    bed = Bed(tmp_path, srv)
    b = started(bed)
    b.go_live()
    cfg = WorkerConfig(
        server="auto",
        token=srv.tokens["w-auto"],
        pair_secret=f"{srv.pair_ids['w-auto']}:{srv.k_of('w-auto').hex()}",
        data_dir=str(tmp_path / "w-auto-data"),
        name="w-auto",
    )
    logs: list[str] = []
    w = rw.RemoteWorker(
        cfg,
        log=logs.append,
        wait_fn=lambda seconds: True,
        discover=lambda: [f"http://127.0.0.1:{b.port}"],
    )
    cfg.data_path.mkdir(parents=True, exist_ok=True)
    w.find_paired_server()
    w.check_protocol()
    w.prepare_sessions()
    w.register()
    state = w.pair_state.snapshot()
    assert (state["server_identity"], state["registration"]) == ("verified", "registered")


def test_the_worker_hears_a_target_role_once_and_carries_the_runners_progress(tmp_path):
    """워커 쪽 이음매 — `role: target` 이면 러너를 하나 띄우고, 이후 heartbeat 가 진행을 싣는다."""
    import remote_ci_monitor.remote_worker as rw
    from remote_ci_monitor.config import WorkerConfig

    started: list[dict[str, Any]] = []
    cfg = WorkerConfig(
        server="http://127.0.0.1:1",
        token="t",
        pair_secret="a" * 32 + ":" + "ab" * 32,
        data_dir=str(tmp_path / "wd"),
    )
    w = rw.RemoteWorker(cfg, log=lambda m: None, wait_fn=lambda s: True)
    w._start_handover_runner = lambda section: started.append(section)  # type: ignore[method-assign]
    section = {"id": "h1", "state": "offered", "role": "target", "seen_addr": "10.0.0.5"}
    w._handover_heard(section)
    assert started == [section]
    assert w._handover_progress() == {}  # 러너가 아직 없으면 아무것도 싣지 않는다
    w._handover_ended.add("h1")
    started.clear()
    w._handover_heard(section)
    assert started == []  # 끝난 제안은 다시 띄우지 않는다


def test_a_rolled_back_runner_restarts_the_worker_with_a_non_zero_exit(tmp_path):
    import remote_ci_monitor.remote_worker as rw
    from remote_ci_monitor.config import WorkerConfig

    cfg = WorkerConfig(server="http://127.0.0.1:1", token="t", data_dir=str(tmp_path / "wd"))
    w = rw.RemoteWorker(cfg, log=lambda m: None, wait_fn=lambda s: True)
    w._handover_restart()
    assert w.exit_code == 1 and w.stopping.is_set()


# ── 2라운드: 리뷰 1 의 되돌림 · 놓기 빈틈 ────────────────────────────────────────


def outcome(call: Any) -> str:
    """러너가 예외를 밖으로 흘리면 `escaped:<이름>` — 단언이 읽을 수 있게 문자열로 바꾼다."""
    try:
        return str(call())
    except Exception as e:  # noqa: BLE001
        return f"escaped:{type(e).__name__}"


def rollback_leaves_a_alone(srv: HandoverServer, bed: Bed) -> None:
    """되돌림 뒤 — A 는 여전히 메인이고 러너의 상태 파일은 없다."""
    assert srv.row() is None and srv.marker() is None
    assert bed.run_file() is None


@pytest.mark.parametrize("where", ["place_config", "services", "bad_box", "sqlite"])
def test_review1_h1_an_unexpected_error_in_place_or_services_rolls_back(
    srv, tmp_path, monkeypatch, where
):  # HO11 HO58
    """디스크가 차거나 폴더가 읽기 전용이거나 DB 가 아프면 A 는 이미 봉인돼 있다 — 되돌려야 한다."""
    bed = Bed(tmp_path, srv)
    if where == "place_config":
        real = become.write_private

        def write(path, data, *a, **k):
            if Path(path).name == "server.toml":
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(path, data, *a, **k)

        monkeypatch.setattr(become, "write_private", write)
    elif where == "services":

        def no_log(*a, **k):
            raise OSError(errno.EROFS, "Read-only file system")

        monkeypatch.setattr(become.core_setup, "log_dir", no_log)
    elif where == "bad_box":

        def bad(raw):
            raise ValueError("the box is not a file bundle")

        monkeypatch.setattr(become.ch, "unpack_files", bad)
    else:
        from remote_ci_monitor.store import Store

        real_row = Store.handover_row

        def sick(self):
            if ".handover-" in str(self.path):  # B 의 놓는 자리가 연 DB 만 아프다
                raise sqlite3.OperationalError("disk I/O error")
            return real_row(self)

        monkeypatch.setattr(Store, "handover_row", sick)
    assert outcome(bed.run) == "rolled_back"
    rollback_leaves_a_alone(srv, bed)
    assert bed.last()["code"] == "runner_place_failed"


@pytest.mark.parametrize("trigger", ["silent", "sum"])
def test_review1_h2_a_rollback_before_place_keeps_a_retired_old_mains_data_folder(
    srv,
    tmp_path,
    fake_services,  # noqa: F811
    trigger,
):  # HO158 HO159
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    old = install_retired_main(bed, fake_services, 9413)
    old_text = old.read_text()
    bed.deps.port_free = lambda port: port != 9413
    if trigger == "silent":
        t0: dict[str, float] = {}

        def down() -> None:
            bed.client.down = True
            t0["at"] = srv.clock.mono()

        bed.hooks["step:copy"] = down
        bed.stop_when = lambda: "at" in t0 and srv.clock.mono() - t0["at"] >= 400
    else:
        real = bed.client.inner.handover_sum
        bed.client.handover_sum = lambda hid, path: {**real(hid, path), "sha256": "0" * 64}
    assert bed.run() == "rolled_back"
    hid = bed.hid_after
    assert (bed.server_data / "handed-over.json").is_file()
    assert old.read_text() == old_text
    assert not bed.failed_dir(hid).exists()
    assert not list(bed.server_data.glob(".handover-*"))
    assert not (bed.server_data / "handover-in.json").exists()
    assert bed.run_file() is None


def test_review1_m3_a_5xx_answer_to_the_confirm_is_retried_not_rolled_back(srv, tmp_path):  # HO178
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_confirm
    calls: list[int] = []

    def confirm(body):
        calls.append(1)
        if len(calls) <= 2:
            raise ClientError(500 + len(calls), "the old coordinator is busy", {})
        return real(body)

    bed.client.handover_confirm = confirm
    assert bed.run() == "committed"
    assert len(calls) == 3
    assert not bed.failed_dir(bed.hid_after).exists()
    assert bed.infile()["retired_proof"]


def test_review1_m4_a_crash_in_the_middle_of_setting_aside_resumes_the_whole_folder(
    srv,
    tmp_path,
    fake_services,  # noqa: F811
    monkeypatch,
):  # HO8 HO173
    bed = Bed(tmp_path, srv)
    install_retired_main(bed, fake_services, 9414)
    bed.deps.port_free = lambda port: port != 9414
    (bed.server_data / "ssh").mkdir()
    (bed.server_data / "ssh" / "old.key").write_bytes(b"old-key-bytes")
    real = os.replace
    seen: list[int] = []

    def replace(src, dst, *a, **k):
        if ".before-" in f"{src} {dst}":
            seen.append(1)
            if len(seen) == 2:
                raise Crash("in the middle of place 2")
        return real(src, dst, *a, **k)

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(Crash):
        bed.run()
    monkeypatch.setattr(os, "replace", real)
    assert bed.resume() == "committed"
    before = bed.server_data.with_name(bed.server_data.name + f".before-{bed.hid_after}")
    assert (before / "ssh" / "old.key").read_bytes() == b"old-key-bytes"
    assert (before / "handed-over.json").is_file()
    assert not (bed.server_data / "ssh" / "old.key").exists()
    assert not (bed.server_data / "handed-over.json").exists()
    assert (bed.server_data / "rcm.sqlite3").is_file()  # 받은 DB 가 놓였다
    assert bed.infile()["retired_proof"]


def test_review1_m5_two_includes_with_the_same_file_name_both_arrive(srv, tmp_path):  # HO119
    conf = tmp_path / "a-conf"
    conf.mkdir()
    one, two = tmp_path / "p1" / "presets.toml", tmp_path / "p2" / "presets.toml"
    for path, raw in ((one, b"# first\n"), (two, b"# second\n")):
        path.parent.mkdir()
        path.write_bytes(raw)
        path.chmod(0o600)
    (conf / "server.toml").write_text(f'include = ["{one}", "{two}"]\n\n[server]\nport = 8787\n')
    srv.cfg.path = conf / "server.toml"
    srv.cfg.includes = (one, two)
    bed = Bed(tmp_path, srv)
    assert bed.run() == "committed"
    placed = tomllib.loads((bed.config_dir / "server.toml").read_text())["include"]
    assert len(set(placed)) == 2
    assert [Path(p).read_bytes() for p in placed] == [b"# first\n", b"# second\n"]


def test_review1_l6_no_terminal_and_no_yes_ends_2_before_any_config_or_network_work(
    monkeypatch, capsys
):  # HO54
    from remote_ci_monitor import cli
    from remote_ci_monitor.config import ConfigError

    touched: list[str] = []

    def config(args):
        touched.append("worker config")  # 찾기 · 이전 표식 증명이 여기서 일어난다
        raise ConfigError("stop here")

    monkeypatch.setattr(cli, "_worker_config", config)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    args = SimpleNamespace(
        config=None, server=None, yes=False, cancel=False, old_main_gone=False, data=None
    )
    assert cli.cmd_become_coordinator(args) == 2
    assert touched == []
    assert "terminal" in capsys.readouterr().err


def test_review1_l7_a_rollback_after_services_puts_the_retired_service_back(
    srv,
    tmp_path,
    fake_services,  # noqa: F811
    monkeypatch,
):  # HO50 HO159
    bed = Bed(tmp_path, srv)
    old = install_retired_main(bed, fake_services, 9415)
    bed.deps.port_free = lambda port: port != 9415
    label = core_setup.default_label("coordinator")
    place = core_setup.install_path(
        label, core_setup.manager_of(os.sys.platform), fake_services.home
    )
    assert place.is_file()
    # 파일이 그대로 있었다는 것만으로는 되돌렸다는 증거가 못 된다 — 내리고 다시 올린 순서를 본다
    events: list[tuple[str, str]] = []
    real_remove, real_register = install.remove_service, install.register_service

    def remove(label, *, manager, from_inside=False):
        events.append(("remove", label))
        return real_remove(label, manager=manager, from_inside=from_inside)

    def register(service_file, *, label, manager):
        events.append(("register", label))
        return real_register(service_file, label=label, manager=manager)

    monkeypatch.setattr(install, "remove_service", remove)
    monkeypatch.setattr(install, "register_service", register)
    bed.health_answer = None
    assert bed.run() == "rolled_back"
    mine = [kind for kind, name in events if name == label]
    # 새 서버 서비스를 올리려고 옛 서비스를 한 번 내리고, 되돌리며 새 것을 한 번 더 내린다. 되돌린
    # 증거는 **그 마지막 내림 뒤의** 등록이다 — 앞의 등록은 새 서비스를 올린 것이다
    removals = [i for i, kind in enumerate(mine) if kind == "remove"]
    assert len(removals) >= 2, events
    assert "register" in mine[removals[-1] + 1 :], events
    assert place.is_file() and str(old) in place.read_text()
    assert (bed.server_data / "handed-over.json").is_file()
    assert old.read_text().startswith("[server]")


def test_review1_the_received_database_is_0600(srv, tmp_path):  # HO61
    bed = Bed(tmp_path, srv)
    assert bed.run() == "committed"
    assert only_me(bed.server_data / "rcm.sqlite3")


def test_review1_a_link_in_the_data_folder_is_not_followed_when_placing(srv, tmp_path):  # HO58
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    bed.server_data.mkdir(parents=True)
    (bed.server_data / "jobs").symlink_to(outside, target_is_directory=True)
    assert outcome(bed.run) == "rolled_back"
    assert list(outside.iterdir()) == []
    rollback_leaves_a_alone(srv, bed)


def test_review1_l8_a_crash_after_setting_aside_then_a_failed_link_restores_the_old_main(
    srv,
    tmp_path,
    fake_services,  # noqa: F811
):  # HO8 HO173
    bed = Bed(tmp_path, srv)
    old = install_retired_main(bed, fake_services, 9416)
    old_text = old.read_text()
    bed.deps.port_free = lambda port: port != 9416
    bed.crash_at = "place:2"
    with pytest.raises(Crash):
        bed.run()

    def no_link(src, dst):
        raise OSError(errno.EPERM, "hard links are not allowed here")

    bed.deps.link = no_link
    assert bed.resume() == "rolled_back"
    hid = bed.hid_after
    assert (bed.server_data / "handed-over.json").is_file()
    assert old.read_text() == old_text
    assert (bed.failed_dir(hid) / "rcm.sqlite3").is_file()
    assert not bed.server_data.with_name(bed.server_data.name + f".before-{hid}").exists()
    assert not (bed.server_data / "handover-in.json").exists()
    rollback_leaves_a_alone(srv, bed)


def test_review1_l8_a_crash_before_setting_aside_then_a_failed_move_leaves_the_old_main_whole(
    srv,
    tmp_path,
    fake_services,  # noqa: F811
    monkeypatch,
):  # HO8 HO173
    bed = Bed(tmp_path, srv)
    old = install_retired_main(bed, fake_services, 9417)
    old_text = old.read_text()
    bed.deps.port_free = lambda port: port != 9417
    bed.crash_at = "place:1"
    with pytest.raises(Crash):
        bed.run()
    real = become._move

    def move(src, dst):
        if "handover-replaced-" in str(dst):
            raise OSError(errno.EACCES, "Permission denied")
        return real(src, dst)

    monkeypatch.setattr(become, "_move", move)
    assert outcome(bed.resume) == "rolled_back"
    hid = bed.hid_after
    assert (bed.server_data / "handed-over.json").is_file()
    assert old.read_text() == old_text
    assert not bed.failed_dir(hid).exists()
    assert not list(bed.server_data.glob(".handover-*"))
    assert not (bed.server_data / "handover-in.json").exists()
    rollback_leaves_a_alone(srv, bed)


# ── 3라운드: 확인 뒤의 끝없는 재시도 · 반쯤 된 복구 ──────────────────────────────


@pytest.mark.parametrize("status", [0, 503])
def test_review2_m1_a_confirm_that_never_gets_an_answer_gives_up_after_the_grace(
    srv, tmp_path, status
):  # HO63 HO178
    """A 가 은퇴했고 ⑦ 이 증명할 것을 지웠으면 끝내 답이 없다 — 러너가 영원히 돌면 안 된다."""
    bed = Bed(tmp_path, srv)

    def confirm(body):
        raise ClientError(status, "no answer", {})

    bed.client.handover_confirm = confirm
    t0 = srv.clock.mono()
    assert outcome(bed.run) == "committed"
    assert srv.clock.mono() - t0 <= 120  # 말미(30초) 뒤에 멈춘다
    infile = bed.infile()
    assert infile["confirm_sent"] is True and infile["retired_proof"] is None
    assert bed.run_file() is not None  # 서버가 `old_main_last_seen` 으로 정하도록 남긴다
    assert not bed.failed_dir(bed.hid_after).exists()
    assert any("keeps the run file" in line for line in bed.logs)


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (410, "handover_retired_done"),  # 은퇴했고 증명할 비밀은 지워졌다
        (403, "handover_bad_proof"),
        (400, "bad_request"),
    ],
)
def test_review2_m1_l3_after_the_confirm_was_sent_these_answers_do_not_roll_back(
    srv, tmp_path, status, code
):  # HO74 HO178
    bed = Bed(tmp_path, srv)

    def confirm(body):
        raise ClientError(status, "refused", {"code": code})

    bed.client.handover_confirm = confirm
    assert outcome(bed.run) == "committed"
    assert bed.infile()["confirm_sent"] is True
    assert bed.run_file() is not None
    assert not bed.failed_dir(bed.hid_after).exists()
    assert any(str(status) in line for line in bed.logs)


def test_review2_m1_a_503_between_unreachable_answers_does_not_start_the_clock_early(
    srv, tmp_path
):  # HO178
    """A 가 `handover_target_unreachable` 로 답하는 동안은 A 가 살아 있다 — 말미를 세지 않는다."""
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_confirm
    calls: list[int] = []

    def confirm(body):
        calls.append(1)
        if len(calls) <= 20:  # 100초 — 말미(30초)보다 길다
            raise ClientError(
                409, "unreachable", {"code": "handover_target_unreachable", "to_url": "http://x"}
            )
        return real(body)

    bed.client.handover_confirm = confirm
    assert bed.run() == "committed"
    assert bed.infile()["retired_proof"]


@pytest.mark.skipif(sys.platform != "darwin", reason="FakeServices fakes only launchctl")
@pytest.mark.parametrize("how", ["raises", "raises_late", "marker_gone"])
def test_review2_l2_a_restore_that_fails_does_not_put_the_retired_service_back(
    srv,
    tmp_path,
    fake_services,  # noqa: F811
    monkeypatch,
    how,
):  # HO50 HO159
    bed = Bed(tmp_path, srv)
    install_retired_main(bed, fake_services, 9418)
    bed.deps.port_free = lambda port: port != 9418
    label = core_setup.default_label("coordinator")
    place = core_setup.install_path(
        label, core_setup.manager_of(os.sys.platform), fake_services.home
    )
    bed.health_answer = None

    real = become.HandoverRunner._restore_local

    def broken(self, stopped):  # `_restore_local(stopped)` 는 끝났는지를 돌려준다(M17 PR8)
        if how == "raises":
            raise OSError(errno.EIO, "Input/output error")
        done = real(self, stopped)  # 표식은 돌아왔지만 끝에서 실패한다 · 또는 표식이 없다
        if how == "raises_late":
            raise OSError(errno.EIO, "Input/output error")
        assert done is True  # 표식이 없어진 것은 이 대역이 지웠기 때문이다 — 진짜 복구는 끝났다
        (self.server_data_dir / "handed-over.json").unlink()
        return done

    monkeypatch.setattr(become.HandoverRunner, "_restore_local", broken)
    assert bed.run() == "rolled_back"
    assert not place.exists()  # 새 서비스는 내렸고 은퇴 모드 서비스는 올리지 않았다
    if how != "marker_gone":
        assert any("could not restore everything" in line for line in bed.logs)
