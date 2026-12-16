"""메인 교체(M9 PR3) 시험의 공용 도구 — 옛 메인 A(`HandoverServer`) · 대기 B(`BServer`).

A 는 `test_worker_api.WorkerServer` 위에 짝지은 워커 토큰 · 대상 흉내(러너) · 단계 이음매를 얹는다.
시간은 `srv.clock.advance()` 로만 민다. 실제 `launchctl` · `systemctl` · 홈 폴더 · 8787 포트에는
닿지 않는다(`fake_services` 가 `install.SYSTEM` 을 바꿔 끼운다).
"""

from __future__ import annotations

import http.client
import json
import secrets
import shutil
import threading
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from remote_ci_monitor import install
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.config import ServerConfig
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core import setup as core_setup
from remote_ci_monitor.core.model import DEFAULT_POOL
from remote_ci_monitor.core.pairing import derive_pair_secret
from remote_ci_monitor.server import App, make_server
from remote_ci_monitor.store import Store
from test_worker_api import T0, Clock, WorkerServer

UID = 501
#: B 가 A 에게 알리는 자기 주소 — 시험이 그 주소로 실제 연결하지는 않는다(hello 대역)
TO_URL = "http://127.0.0.1:59999"


class FakeServices:
    """`launchctl` 대역 — 부른 줄을 기록한다. 올라간 라벨을 따로 흉내 내지는 않는다."""

    def __init__(self, home: Path):
        self.home = home
        self.calls: list[list[str]] = []
        self.fail_bootstrap = False

    def run(self, argv):
        argv = list(argv)
        self.calls.append(argv)
        if argv[:2] == ["launchctl", "print"]:
            return 113, "Could not find service"
        if argv[:2] == ["launchctl", "bootstrap"] and self.fail_bootstrap:
            return 5, "Bootstrap failed: 5: Input/output error"
        return 0, ""

    def system(self) -> install.System:
        return install.System(
            run=self.run,
            home=lambda: self.home,
            uid=lambda: UID,
            scan=lambda: rcm_setup.scan_services([self.home], {}),
        )

    def words(self, *needles: str) -> list[list[str]]:
        return [c for c in self.calls if all(n in c or any(n in w for w in c) for n in needles)]


@pytest.fixture
def fake_services(tmp_path, monkeypatch) -> FakeServices:
    """실제 서비스 관리자 대신 기록하는 대역 — 이 파일을 쓰는 모든 시험이 받는다."""
    home = tmp_path / "home"
    home.mkdir()
    f = FakeServices(home)
    # 이 대역은 launchd · systemd 를 흉내 낸다. Windows 에서 시험이 돌아도 서비스 관리자는 POSIX 의
    # 것이어야 한다 — `manager_of(sys.platform)` 이 작업 스케줄러를 주면 PR7 의 TASK 갈래가
    # POSIX 서비스 파일을 작업 XML 이 아니라고 거절한다
    posix = core_setup.manager_of
    monkeypatch.setattr(
        core_setup,
        "manager_of",
        lambda platform: posix("linux" if platform == "win32" else platform),
    )
    monkeypatch.setattr(install, "SYSTEM", f.system())
    monkeypatch.setattr(rcm_setup, "SYSTEM_SERVICE_PLACES", (tmp_path / "system" / "agents",))
    monkeypatch.setattr(rcm_setup, "account_home", lambda: None)
    return f


class Hello:
    """`to_url` 로 가는 hello 대역 — 기본은 같은 신원을 증명한다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.verdict = "ok"
        self.before: Any = None  # 증명을 돌려주기 전에 부르는 함수(경합 시험)

    def __call__(self, to_url: str, pair_id: str, k: bytes, **kw: Any) -> Any:
        self.calls.append((to_url, pair_id))
        if self.before is not None:
            self.before()
        return SimpleNamespace(verdict=self.verdict)


class HandoverServer(WorkerServer):
    """옛 메인 A — 짝지은 대상 워커 토큰과 러너 흉내가 있는 `WorkerServer`."""

    def __init__(self, tmp_path: Path, **kw: Any):
        kw.setdefault("lanes", 1)
        super().__init__(tmp_path, **kw)
        self.tmp = tmp_path
        self.hello = Hello()
        self.app.hello_fn = self.hello
        self.app.handover_autoretire = False  # 유예 · ⑥ 은 시험이 손으로 부른다
        self.b_secret: dict[str, int] = {}
        self.pair_ids: dict[str, str] = {}
        self.stages: list[str] = []
        self.app.handover_stage_hook = self.stages.append
        self.pair_key = self.app.pair_key  # `pair.key` 가 먼저 있어야 짝 토큰을 만든다

    # ── 토큰 · 대상 ──

    def paired(self, name: str, *, register: bool = True) -> str:
        """짝지은 워커 토큰(`pair_id` 있음) 하나. 등록까지 해 두어 대상 자격을 갖춘다."""
        pair_id = secrets.token_hex(16)
        secret = self.store.add_paired_token(
            name,
            kind="worker",
            pool=DEFAULT_POOL,
            pair_id=pair_id,
            paired_host=None,
            paired_addr=None,
            now=T0,
            replace=self.store.token_row(name) is not None,  # 기본 워커 토큰은 짝으로 바꾼다
        )
        self.tokens[name] = secret
        self.worker_names.add(name)
        self.pair_ids[name] = pair_id
        if register:
            self.registered(name)
        return secret

    def register(self, worker: str, **kw: Any):
        """짝지은 토큰은 등록 증명(챌린지 + MAC)을 싣는다(`check_register_proof` 가 본다)."""
        pid = self.pair_ids.get(worker)
        if pid is not None and "pair_proof" not in kw:
            challenge = cp.make_challenge(
                self.pair_key, pid, int(self.clock.now.timestamp()), secrets.token_bytes(8)
            )
            mac = cp.register_proof_mac(self.k_of(worker), pid, challenge, self.session(worker))
            kw["pair_proof"] = {"challenge": challenge, "mac": mac}
        return super().register(worker, **kw)

    def api(self, method: str, path: str, body: Any = None, *, token: str = "admin"):
        return self.req(method, path, token=token, json_body=body)

    def row(self) -> dict[str, Any] | None:
        return self.store.handover_row()

    def state(self) -> str | None:
        row = self.row()
        return row["state"] if row else None

    # ── 제안 → 봉인 ──

    def offer(self, name: str) -> str:
        status, body = self.api("POST", "/api/handover", {"target": name})
        assert status == 200, (status, body)
        return str(body["handover"]["id"])

    def answer(self, name: str, hid: str, *, ready: bool = True, **extra: Any):
        secret = ch.new_dh_secret(secrets.randbits(255) + 2)
        self.b_secret[hid] = secret
        body = {
            "id": hid,
            "ready": ready,
            "dh_b": format(ch.dh_public(secret), "x"),
            "dh_b_mac": ch.dh_mac(self.k_of(name), "b", hid, ch.dh_public(secret)),
            "to_url": TO_URL,
            "free_bytes": 10**12,
            "need_bytes": 10**6,
            "missing": [],
            **extra,
        }
        return self.req("POST", "/worker/handover/answer", token=name, json_body=body)

    def start(self, hid: str):
        return self.api("POST", "/api/handover/start", {"id": hid})

    def progress(self, name: str, hid: str, phase: str = "copying", **extra: Any):
        return self.heartbeat(
            name,
            handover={"id": hid, "phase": phase, "done_bytes": 1, "total_bytes": 2, **extra},
        )

    def to_copying(self, name: str = "build-02") -> str:
        if name not in self.pair_ids:
            self.paired(name)
        hid = self.offer(name)
        status, body = self.answer(name, hid)
        assert status == 200, (status, body)
        status, body = self.start(hid)
        assert status == 200, (status, body)
        return hid

    def to_draining(self, name: str = "build-02") -> str:
        hid = self.to_copying(name)
        self.progress(name, hid, "copied")
        return hid

    def to_sealed(self, name: str = "build-02") -> str:
        hid = self.to_draining(name)
        assert self.state() == ch.SEALED, self.row()
        return hid

    def serve_db(self, name: str, hid: str) -> bytes:
        status, _h, payload = self.req("GET", f"/worker/handover/db?id={hid}", token=name, raw=True)
        assert status == 200, (status, payload[:200])
        return payload

    def sealed_and_served(self, name: str = "build-02") -> str:
        hid = self.to_sealed(name)
        self.serve_db(name, hid)
        assert self.row()["db_served_at"]
        return hid

    def confirm_body(self, hid: str, *, to_url: str = TO_URL, proof: str | None = None):
        return {"id": hid, "proof": proof or ch.confirm_proof(self.pair_key, hid, to_url)}

    def confirm(self, name: str, hid: str, **kw: Any):
        return self.req(
            "POST", "/worker/handover/confirm", token=name, json_body=self.confirm_body(hid, **kw)
        )

    # ── 상자 ──

    def k_of(self, name: str) -> bytes:
        return derive_pair_secret(self.pair_key, self.pair_ids[name])

    def open_boxes(self, name: str, hid: str) -> dict[str, bytes]:
        status, plan = self.req("GET", f"/worker/handover/plan?id={hid}", token=name)
        assert status == 200, plan
        z = ch.dh_shared(plan["dh_a"], self.b_secret[hid])
        key = ch.box_key(self.k_of(name), hid, z)
        status, body = self.req("GET", f"/worker/handover/boxes?id={hid}", token=name)
        assert status == 200, body
        return {n: ch.open_box(key, n, hid, body["boxes"][n]) for n in ch.BOX_NAMES}

    # ── 작은 도구 ──

    def marker(self) -> dict[str, Any] | None:
        p = self.cfg.data_dir / "handed-over.json"
        return json.loads(p.read_text()) if p.exists() else None

    def jobs_count(self) -> int:
        return self.store._conn().execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

    def submit(self, token: str = "alice"):
        """`POST /jobs`(tree 잡 제출) — 상태 코드만 본다."""
        from test_server import TREE_HASH

        body = {
            "preset": "ok",
            "inputs": {},
            "source": {
                "mode": "tree",
                "repo": "org/app",
                "base_sha": "abc123f",
                "dirty": True,
                "tree_hash": TREE_HASH,
                "bytes": 10,
            },
            "requester_label": f"{token}@host",
            "join": False,
        }
        return self.req("POST", "/jobs", token=token, json_body=body)


class BServer:
    """대기 B — A 의 봉인 사본으로 뜬 서버. `live: false` 의 `handover-in.json` 이 있다."""

    def __init__(
        self,
        tmp_path: Path,
        a: HandoverServer,
        hid: str,
        *,
        live: bool = False,
        start: bool = False,
        name: str = "b",
        row_state: str | None = "keep",
    ):
        self.tmp = tmp_path / name
        data = self.tmp / "data"
        data.mkdir(parents=True)
        src = a.cfg.data_dir / "handover" / hid / "rcm.sqlite3"
        shutil.copy(src, data / "rcm.sqlite3")
        if row_state != "keep":  # 다시 시작한 B 의 DB — 행의 상태를 손으로 맞춘다
            prep = Store(data / "rcm.sqlite3")
            with prep.handover_tx() as tx:
                if row_state is None:
                    tx.clear()
                else:
                    cur = tx.row
                    cur["state"] = row_state
                    tx.put(cur)
            prep.close()
        shutil.copy(a.cfg.data_dir / "pair.key", data / "pair.key")
        (data / "pair.key").chmod(0o600)
        self.cfg = ServerConfig()
        self.cfg.server.data_dir = str(data)
        self.cfg.server.admission = "always"
        self.cfg.server.lanes = 1
        self.cfg.presets = a.cfg.presets
        self.cfg.repos = a.cfg.repos
        self.tokens = dict(a.tokens)
        self.infile = {
            "id": hid,
            "live": live,
            "from_url": "http://old-main:8787",
            "worker_service": "test.rcm.b-worker",
        }
        (data / "handover-in.json").write_text(json.dumps(self.infile))
        self.clock = Clock(a.clock.now)
        self.store = Store(data / "rcm.sqlite3")
        self.app = App(
            self.cfg,
            self.store,
            now_fn=self.clock,
            mono_fn=self.clock.mono,
            pair_key=(data / "pair.key").read_bytes(),
        )
        self.app.handover_autoretire = False
        self.httpd = make_server(self.app, bind="127.0.0.1", port=0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
        )
        self.thread.start()
        if start:
            self.app.start()

    def infile_path(self) -> Path:
        return self.cfg.data_dir / "handover-in.json"

    def req(self, method: str, path: str, *, token: str | None = None, json_body: Any = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        hdrs: dict[str, str] = {}
        if token:
            hdrs["Authorization"] = f"Bearer {self.tokens.get(token, token)}"
        data = None
        if json_body is not None:
            data = json.dumps(json_body).encode()
            hdrs["Content-Type"] = "application/json"
            hdrs["Content-Length"] = str(len(data))
        conn.request(method, path, body=data, headers=hdrs)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        try:
            return resp.status, json.loads(payload) if payload else None
        except json.JSONDecodeError:
            return resp.status, payload

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.app.shutdown()
        self.store.close()


def now_utc() -> datetime:
    return datetime.now(UTC)
