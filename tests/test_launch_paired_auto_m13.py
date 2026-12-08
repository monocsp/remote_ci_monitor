"""M13 PR3 — 짝지은 Rust 워커의 `server = "auto"` 앞단(RP92 · RP93).

앞단이 hello 를 통과한 서버를 찾고 그 주소와 설정의 글(`auto`)을 `rcmw` 에 넘긴다. 진짜 `rcmw`
와 붙인 e2e 는 `tests/test_e2e_pair_move_rust_m13.py` 다.
"""
# ruff: noqa: F811 — 다른 시험 모듈의 픽스처를 들여와 인자로 받는다

from __future__ import annotations

import json
import time
from pathlib import Path

from remote_ci_monitor import cli, remote_worker, worker_launch
from remote_ci_monitor.pair_state import read_pair_state
from test_launch_paired_m13 import (  # noqa: F401 — 픽스처를 이 모듈에서 쓴다
    coord,
    front,
    rec,
    serve,
)
from test_pairing_client import Recorder, impostor_hello
from test_worker_launch_m5u import (  # noqa: F401
    FakeExec,
    flow,
    python_worker,
    run_main,
    version_ok,
)


def auto_toml(tmp_path: Path, coord, extra: str = "") -> Path:
    path = tmp_path / "worker.toml"
    path.write_text(
        'implementation = "rust"\nserver = "auto"\n'
        f'token = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
        f'data_dir = "{tmp_path / "wd"}"\n{extra}'
    )
    path.chmod(0o600)
    return path


def test_rp92_a_paired_auto_config_finds_the_proving_server_and_execs_with_it(
    front, monkeypatch, tmp_path, rec, coord
):
    # RP92 — 망에 증명하는 서버 하나와 위장 서버 하나. 증명하는 쪽의 주소와 `auto` 가 넘어간다
    fake_impostor = Recorder()
    try:
        fake_impostor.routes[("POST", "/pair/hello")] = impostor_hello
        serve(rec, coord)
        monkeypatch.setattr(
            cli, "_paired_candidates", lambda timeout=1.5: [fake_impostor.url, rec.url]
        )
        fake = FakeExec()
        cfg = auto_toml(tmp_path, coord)
        run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
        assert len(fake.calls) == 1, rec.paths()
        assert fake.handoff["server"] == rec.url
        assert fake.handoff["configured_server"] == "auto"
        assert fake.handoff["helper"]["tail"][:1] == ["worker"]
        assert fake_impostor.with_authorization() == []  # 위장 서버에는 토큰이 가지 않았다
        assert fake.handoff["pair_secret"] == coord.pair_secret
    finally:
        fake_impostor.close()


def test_rp93_a_paired_auto_config_with_only_an_impostor_does_not_exec_and_says_why(
    front, monkeypatch, tmp_path, rec, coord, capsys
):
    # RP93 — 위장 서버만 있다: exec 없음 · 토큰 0건 · 상태 파일의 `reason` 이 `discovery_none`
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    monkeypatch.setattr(cli, "_paired_candidates", lambda timeout=1.5: [rec.url])
    # 다시 찾기의 물러섬은 인스턴스의 `_wait` 다 — 만들어진 뒤 「멈춤」을 돌려주는 것으로 바꾼다
    # (진짜 5초를 자지 않는다)
    opened = remote_worker.RemoteWorker.open_pair_state

    def open_and_stop(self):
        self._wait = lambda seconds: True
        return opened(self)

    monkeypatch.setattr(remote_worker.RemoteWorker, "open_pair_state", open_and_stop)
    fake = FakeExec()
    cfg = auto_toml(tmp_path, coord)
    run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert fake.calls == []
    assert rec.with_authorization() == []
    # 멈춤이 오면 앞단은 `exited` 를 쓴다 — 까닭은 그 앞의 `discovery_none` 이 남긴 줄에 있다
    how, doc = read_pair_state(tmp_path / "wd", coord.pair_id)
    assert how == "ok" and doc is not None and doc["server_identity"] == "unknown", (how, doc)
    assert "no server on this network proves" in capsys.readouterr().err


def test_pr3_an_unpaired_auto_config_is_still_refused_before_any_search(
    front, monkeypatch, tmp_path, flow, python_worker
):
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-unpaired")
    path = tmp_path / "worker.toml"
    path.write_text('implementation = "rust"\nserver = "auto"\n')
    path.chmod(0o600)
    fake = FakeExec()
    code = run_main(monkeypatch, ["worker", "--config", str(path)], fake)
    assert code == 2 and fake.calls == [] and flow.calls == 0
    assert worker_launch.HANDOFF_KEYS  # 키 목록은 그대로 있다
    assert json.dumps(sorted(worker_launch.FRONT_STATE_KEYS))


def test_rp106_a_moved_file_to_b_with_a_down_makes_the_first_request_a_hello_at_b(
    front, monkeypatch, tmp_path, rec, coord
):
    # RP106 — `server-moved.json` 이 B 를 가리킨다. A(`127.0.0.1:1`)는 꺼져 있다: 첫 요청이 B 의
    # `POST /pair/hello` 이고 그 서버로 넘어간다
    serve(rec, coord)
    wd = tmp_path / "wd"
    wd.mkdir()
    a = "http://127.0.0.1:1"
    (wd / "server-moved.json").write_text(
        json.dumps(
            {
                "v": 1,
                "from": a,
                "to": rec.url,
                "pair_id": coord.pair_id,
                "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "chain": 1,
            },
            sort_keys=True,
        )
    )
    (wd / "server-moved.json").chmod(0o600)
    cfg = tmp_path / "worker.toml"
    cfg.write_text(
        'implementation = "rust"\n'
        f'server = "{a}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
        f'data_dir = "{wd}"\n'
    )
    cfg.chmod(0o600)
    fake = FakeExec()
    run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert rec.seen[0].method == "POST" and rec.seen[0].path == "/pair/hello", rec.paths()
    assert len(fake.calls) == 1
    assert fake.handoff["server"] == rec.url
    assert fake.handoff["configured_server"] == a  # 설정의 글은 옮긴 뒤에도 그대로다


def test_rp106_b_a_moved_file_to_an_impostor_is_not_followed_at_start(
    front, monkeypatch, tmp_path, rec, coord
):
    # RP106 — 같은 파일인데 B 가 위장 서버다: 증명하지 못한 주소로는 시작하지 않는다
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    wd = tmp_path / "wd"
    wd.mkdir()
    a = "http://127.0.0.1:1"
    (wd / "server-moved.json").write_text(
        json.dumps(
            {
                "v": 1,
                "from": a,
                "to": rec.url,
                "pair_id": coord.pair_id,
                "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "chain": 1,
            },
            sort_keys=True,
        )
    )
    (wd / "server-moved.json").chmod(0o600)
    cfg = tmp_path / "worker.toml"
    cfg.write_text(
        'implementation = "rust"\n'
        f'server = "{a}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
        f'data_dir = "{wd}"\n'
    )
    cfg.chmod(0o600)
    fake = FakeExec()
    reached: list[str] = []

    class Stop(Exception):
        pass

    def first_contact(self):
        # 앞단이 다 정한 뒤 처음 서버를 만나는 자리 — 거기서 붙을 주소를 적고 곧바로 끝낸다
        reached.append(self.config.server)
        raise Stop

    monkeypatch.setattr(remote_worker.RemoteWorker, "check_protocol", first_contact)
    try:
        run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    except Stop:
        pass
    assert reached in ([], [a]), reached  # 위장 서버 B 로는 시작하지 않는다
    assert rec.with_authorization() == []
