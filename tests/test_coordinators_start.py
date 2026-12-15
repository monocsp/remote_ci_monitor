"""같은 신원 시작 검사(M9 PR6, `serve()` 의 ⑤) — 명세는 docs/m9-workplan.md §4.8 4 와 §5 의 PR6 행.

`serve(search=…)` 에 찾기 대역을 주고 hello 는 `client.pair_hello` 를 바꿔 끼운다(실제 망 · mDNS ·
8787 에 닿지 않는다). 서버는 임의 포트에 뜨고 신호 처리기는 스레드라 걸리지 않는다.
"""

from __future__ import annotations

import json
import shutil
import socket
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from coordinators_support import OTHER, Net, found
from handover_support import HandoverServer, fake_services  # noqa: F401
from remote_ci_monitor import cli, client
from remote_ci_monitor.config import ServerConfig, parse_preset
from remote_ci_monitor.pairing import load_or_create_pair_key
from remote_ci_monitor.server import STARTUP_STEPS, serve
from remote_ci_monitor.store import Store
from test_server import PRESETS


def config_for(tmp_path: Path, *, advertise: bool | None, name: str = "x") -> ServerConfig:
    cfg = ServerConfig()
    cfg.server.data_dir = str(tmp_path / name / "data")
    cfg.server.port = 0
    cfg.server.admission = "always"
    cfg.server.advertise = advertise
    cfg.presets = tuple(parse_preset(p) for p in PRESETS)
    cfg.data_dir.mkdir(parents=True)
    return cfg


def paired_data(cfg: ServerConfig, *, tokens: int = 1) -> None:
    """`pair.key` 와 짝 토큰이 있는 data_dir — 이 서버는 짝짓기를 한 적이 있다."""
    store = Store(cfg.data_dir / "rcm.sqlite3")
    try:
        load_or_create_pair_key(cfg.data_dir, store)
        from test_worker_api import T0

        for i in range(tokens):
            store.add_paired_token(
                f"build-{i}",
                kind="worker",
                pool="default",
                pair_id=f"{i:032x}",
                paired_host=None,
                paired_addr=None,
                now=T0,
            )
    finally:
        store.close()


def proves(monkeypatch, verdict: str = "ok") -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []

    def hello(url: str, pair_id: str, k: bytes, **kw: Any) -> Any:
        calls.append((url, pair_id))
        return SimpleNamespace(verdict=verdict)

    monkeypatch.setattr(client, "pair_hello", hello)
    return calls


def serve_once(cfg: ServerConfig, probe=None, **kw: Any) -> dict[str, Any]:
    """`serve(cfg)` 를 스레드에서 돌린다 — 떴으면 `probe(port)` 를 부르고 멈춘다."""
    stop = threading.Event()
    ready = threading.Event()
    box: dict[str, Any] = {}

    def on_ready(port: int) -> None:
        box["port"] = port
        ready.set()

    def go() -> None:
        try:
            box["rc"] = serve(cfg, ready=on_ready, stop=stop, **kw)
        except BaseException as e:  # noqa: BLE001
            box["error"] = e
        ready.set()

    t = threading.Thread(target=go, daemon=True)
    t.start()
    assert ready.wait(60), box
    try:
        if probe is not None and "port" in box:
            probe(box["port"])
    finally:
        stop.set()
        t.join(60)
    assert not t.is_alive(), "serve did not finish"
    return box


def status_of(port: int) -> dict[str, Any]:
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request("GET", "/api/status")
        return json.loads(conn.getresponse().read())
    finally:
        conn.close()


def test_ho48_a_server_that_another_server_proves_to_be_itself_refuses_to_start(
    tmp_path, monkeypatch, capsys
):
    cfg = config_for(tmp_path, advertise=True)
    paired_data(cfg)
    net = Net()
    net.found = [found("copy")]
    calls = proves(monkeypatch)
    box = serve_once(cfg, search=net.search)
    err = box["error"]
    assert "proves this server's identity" in str(err) and OTHER in str(err)
    assert "decision 289" in str(err) and "stop one of them" in str(err)
    assert calls and calls[0][1] == f"{0:032x}"
    assert "rc" not in box  # 떠서 ready 에 이른 일이 없다


def test_ho48_rcm_serve_ends_with_two_and_says_why(tmp_path, monkeypatch, capsys):
    cfg = config_for(tmp_path, advertise=True)
    paired_data(cfg)
    path = tmp_path / "server.toml"
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    path.write_text(
        f'[server]\nbind = "127.0.0.1"\nport = {port}\nadvertise = true\n'
        f'data_dir = "{cfg.data_dir}"\n'
        '[[presets]]\nname = "ok"\nargv = ["true"]\n'
    )
    net = Net()
    net.found = [found("copy")]
    from remote_ci_monitor import mdns

    monkeypatch.setattr(mdns, "search_servers", net.search)
    proves(monkeypatch)
    rc = cli.main(["serve", "--config", str(path)])
    assert rc == 2
    assert "cannot start server: the server at " in capsys.readouterr().err


def test_a_server_that_only_sees_a_different_identity_starts_and_says_checked(
    tmp_path, monkeypatch, capsys
):
    cfg = config_for(tmp_path, advertise=True)
    paired_data(cfg)
    net = Net()
    net.found = [found("other")]
    proves(monkeypatch, "mismatch")
    box = serve_once(cfg, search=net.search)
    assert box.get("rc") == 0, box
    err = capsys.readouterr().err
    assert f"start 3/{STARTUP_STEPS} identity · checked" in err


def test_ho77_a_server_that_does_not_advertise_never_searches(tmp_path, monkeypatch, capsys):
    cfg = config_for(tmp_path, advertise=None)  # 루프백 bind 라 기본으로 광고하지 않는다
    paired_data(cfg)
    net = Net()
    box = serve_once(cfg, search=net.search)
    assert box.get("rc") == 0, box
    assert net.searches == 0
    assert "identity · skipped: advertise off" in capsys.readouterr().err


def test_a_server_without_paired_tokens_does_not_search(tmp_path, capsys):
    cfg = config_for(tmp_path, advertise=True)
    net = Net()
    box = serve_once(cfg, search=net.search)
    assert box.get("rc") == 0, box
    assert net.searches == 0
    assert "identity · skipped: no paired tokens" in capsys.readouterr().err


def test_a_blocked_search_starts_the_server_with_one_log_line(tmp_path, monkeypatch, capsys):
    cfg = config_for(tmp_path, advertise=True)
    paired_data(cfg)
    net = Net()
    net.error = "EHOSTUNREACH"
    box = serve_once(cfg, search=net.search)
    assert box.get("rc") == 0, box
    err = capsys.readouterr().err
    assert "could not check for another copy of this server on the network: EHOSTUNREACH" in err
    assert "identity · blocked: EHOSTUNREACH" in err


def test_a_search_that_raises_starts_the_server_too(tmp_path, capsys):
    cfg = config_for(tmp_path, advertise=True)
    paired_data(cfg)

    def boom():
        raise RuntimeError("no network")

    box = serve_once(cfg, search=boom)
    assert box.get("rc") == 0, box
    assert "identity · blocked: RuntimeError" in capsys.readouterr().err


# ── 대기 B · 옛 메인(나) 예외 ────────────────────────────────────────────────


def b_config(tmp_path, a: HandoverServer, hid: str, *, live: bool = False) -> ServerConfig:
    """A 의 봉인 사본으로 뜨는 B 의 data_dir(`BServer` 와 같다, 서버는 `serve()` 가 띄운다)."""
    data = tmp_path / "b" / "data"
    data.mkdir(parents=True)
    shutil.copy(a.cfg.data_dir / "handover" / hid / "rcm.sqlite3", data / "rcm.sqlite3")
    shutil.copy(a.cfg.data_dir / "pair.key", data / "pair.key")
    (data / "pair.key").chmod(0o600)
    (data / "handover-in.json").write_text(
        json.dumps(
            {"id": hid, "live": live, "from_url": OTHER, "worker_service": "test.rcm.b-worker"}
        )
    )
    cfg = ServerConfig()
    cfg.server.data_dir = str(data)
    cfg.server.port = 0
    cfg.server.admission = "always"
    cfg.server.advertise = True
    cfg.presets = a.cfg.presets
    cfg.repos = a.cfg.repos
    return cfg


def test_ho171_a_pending_b_is_not_stopped_by_the_old_coordinator_it_copies(
    tmp_path,
    monkeypatch,
    fake_services,  # noqa: F811
):
    a = HandoverServer(tmp_path, lanes=1)
    try:
        a.paired("build-02")
        hid = a.sealed_and_served()
        cfg = b_config(tmp_path, a, hid)
    finally:
        a.close()
    net = Net()
    net.found = [found("old")]
    proves(monkeypatch)
    seen: dict[str, Any] = {}
    box = serve_once(cfg, probe=lambda port: seen.update(status_of(port)), search=net.search)
    assert "error" not in box, box
    assert box.get("rc") == 0
    assert seen["handover"]["state"] == "pending"
    assert net.searches == 0  # 대기 B 는 찾지 않는다


def test_a_server_that_the_old_coordinator_proves_after_going_live_still_starts(
    tmp_path,
    monkeypatch,
    capsys,
    fake_services,  # noqa: F811
):
    a = HandoverServer(tmp_path, lanes=1)
    try:
        a.paired("build-02")
        hid = a.sealed_and_served()
        cfg = b_config(tmp_path, a, hid)
    finally:
        a.close()
    store = Store(cfg.data_dir / "rcm.sqlite3")
    with store.handover_tx() as tx:
        tx.clear()  # 이미 live 가 된 B — 행은 없고 `handover_done` 만 있다
        tx.put_done({"id": hid, "from_url": OTHER, "at": "2026-12-08T00:00:00Z"})
    store.close()
    (cfg.data_dir / "handover-in.json").unlink()
    net = Net()
    net.found = [found("old")]
    proves(monkeypatch)
    monkeypatch.setattr(
        "remote_ci_monitor.coordinators.http_health",
        lambda url: {"handover": {"state": "retired", "id": hid}},
    )
    box = serve_once(cfg, search=net.search)
    assert "error" not in box and box.get("rc") == 0, box
    err = capsys.readouterr().err
    assert "is still handing over to this server (state retired) — not treated as a copy" in err


def test_a_sealed_old_coordinator_that_sees_its_target_alive_retires_instead_of_refusing(
    tmp_path,
    monkeypatch,
    fake_services,  # noqa: F811
):
    """예외 (가) — A 가 봉인한 채 다시 켜졌는데 `to_url` 의 새 메인이 같은 신원을 증명한다."""
    from handover_support import TO_URL
    from remote_ci_monitor.handover import read_marker, worker_config_path

    a = HandoverServer(tmp_path, lanes=1)
    a.paired("build-02")
    hid = a.sealed_and_served()
    cfg = a.cfg
    a.close()
    cfg.server.port = 0
    cfg.server.advertise = True
    net = Net()
    net.found = [found("new-main", ip="127.0.0.1", port=59999)]
    calls = proves(monkeypatch)
    box = serve_once(cfg, search=net.search)
    assert "error" not in box and box.get("rc") == 0, box
    assert calls and calls[0][0] == TO_URL
    marker = read_marker(cfg.data_dir)
    assert marker["id"] == hid and marker["via"] == "seen_target" and marker["became_sub_at"]
    assert worker_config_path(cfg).exists()
    store = Store(cfg.data_dir / "rcm.sqlite3")
    try:
        assert store.handover_row()["state"] == "retired"
    finally:
        store.close()


def test_a_sealed_old_coordinator_still_refuses_when_another_address_proves_the_identity(
    tmp_path,
    monkeypatch,
    fake_services,  # noqa: F811
):
    a = HandoverServer(tmp_path, lanes=1)
    a.paired("build-02")
    a.sealed_and_served()
    cfg = a.cfg
    a.close()
    cfg.server.port = 0
    cfg.server.advertise = True
    net = Net()
    net.found = [found("elsewhere", ip="192.0.2.77")]  # `to_url` 이 아닌 주소
    proves(monkeypatch)
    box = serve_once(cfg, search=net.search)
    assert "proves this server's identity" in str(box["error"])
