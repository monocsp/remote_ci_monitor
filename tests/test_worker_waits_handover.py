"""M9 PR2: 교체 중에 다시 뜬 Python 워커는 죽지 않고 기다린다(docs/m9-workplan.md §4.2 의 9 · F51
· 결정 588).

교체 관문은 봉인과 대기에서 `/worker/*` 에 503 `{"code": "handing_over"}` 를 준다. 지금 기동
요청(프로토콜 확인 · whoami · 등록)은 연결 실패(상태 0)만 5초마다 다시 하고 HTTP 상태가 있으면
종료 2 다 — 503 도. 서비스 밖에서 띄운 워커는 그대로 죽는다. 그래서 그 503 만 연결 실패처럼
다룬다. 401 · 403 · 버전 409 · 그 밖의 5xx 는 그대로 종료 2 이고 멈춤 신호는 종료 0 이다. 기다림은
주입한 시계가 민다(진짜 잠 없음)."""

from __future__ import annotations

import json

import pytest

import remote_ci_monitor.remote_worker as rw
from remote_ci_monitor import worker_launch
from remote_ci_monitor.config import WorkerConfig
from test_pairing_client import Coordinator, Recorder, Seen, jbody
from test_pairing_worker_e2e import Harness, ok_register, spec_ok

LINE = "the coordinator is being handed over — waiting"


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def coord():
    return Coordinator()


def handing_over():
    return jbody(503, {"error": "the coordinator is handing over", "code": "handing_over"})


def busy_then(good, times: int, bad=handing_over):
    """처음 `times` 번은 `bad()` 를, 그 뒤는 `good(r, s)` 를 준다."""
    seen: list[int] = []

    def route(r: Recorder, s: Seen):
        seen.append(1)
        return bad() if len(seen) <= times else good(r, s)

    return route


def start_routes(rec: Recorder, coord: Coordinator, times: int = 3, bad=handing_over) -> None:
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/worker/spec")] = busy_then(spec_ok, times, bad)
    rec.routes[("GET", "/api/whoami")] = busy_then(
        lambda r, s: jbody(200, {"name": "w1"}), times, bad
    )
    rec.routes[("POST", "/worker/register")] = busy_then(ok_register, times, bad)


def start(h: Harness) -> None:
    h.w.check_protocol()
    h.w.prepare_sessions()
    h.w.register()


def test_ho138_a_restarted_worker_waits_through_three_503_handing_over_on_each_start_request(
    tmp_path, rec, coord
):
    """HO138: 짝지은 Python 워커를 다시 띄우는데 서버가 `GET /worker/spec` · `GET /api/whoami` ·
    `POST /worker/register` 에 503 `handing_over` 를 세 번씩 준 뒤 받아들인다. 워커는 끝나지 않고
    네 번째 요청 뒤 등록된다(종료 2 가 없다). 5초마다 다시 보내고 줄은 처음 한 번만 남는다."""
    start_routes(rec, coord)
    h = Harness(tmp_path, rec, coord)
    start(h)
    paths = rec.paths()
    for path in ("GET /worker/spec", "GET /api/whoami", "POST /worker/register"):
        assert paths.count(path) == 4, (path, paths)
    assert h.waits[-9:] == [rw.REGISTER_RETRY_SECONDS] * 9, h.waits
    assert h.count(LINE) == 1, h.logs  # 45초 — 1분마다 한 줄이라 처음 한 번뿐이다


def test_ho138_b_the_line_comes_again_every_minute(tmp_path, rec, coord):
    """줄은 처음 한 번과 그 뒤 1분마다다 — 기다림이 두 분을 넘으면 세 번 나온다."""
    start_routes(rec, coord, times=30)
    h = Harness(tmp_path, rec, coord, max_waits=200)
    h.w.check_protocol()
    assert h.count(LINE) >= 2  # 150초 동안 30번


def test_ho138_c_other_refusals_still_end_the_start_with_2(tmp_path, rec):
    """짝짓지 않은 워커의 401 · 403 · 코드 없는 5xx 는 그대로 종료 2 다 — 503 `handing_over` 만
    기다린다."""
    cases = ((401, {"error": "bad token"}), (403, {"error": "forbidden"}), (503, {"error": "busy"}))
    for status, doc in cases:
        rec.routes[("GET", "/worker/spec")] = lambda r, s, st=status, d=doc: jbody(st, d)
        cfg = WorkerConfig(server=rec.url, token="tok", data_dir=str(tmp_path / str(status)))
        w = rw.RemoteWorker(cfg, log=lambda m: None, wait_fn=lambda s: False)
        with pytest.raises(rw.WorkerExit) as ei:
            w.check_protocol()
        assert ei.value.code == 2, (status, ei.value.message)


def test_ho138_d_a_stop_signal_while_waiting_ends_with_0(tmp_path, rec, coord):
    """멈춤 신호를 받으면 지금처럼 종료 0 이다 — 기다림이 영영 붙잡지 않는다."""
    start_routes(rec, coord, times=1000)
    h = Harness(tmp_path, rec, coord, max_waits=4)
    with pytest.raises(rw.WorkerExit) as ei:
        h.w.register()
    assert ei.value.code == 0
    assert len(h.waits) == 4


# ── 2라운드: 기본 Rust 워커의 앞단(Opus 4) ──


class _Args:
    follow_enabled = False
    once = False
    follow_argv = ["worker"]

    def __init__(self, execs: list, envs: list | None = None):
        def fake_execve(path, argv, env):
            execs.append(path)
            if envs is not None:
                envs.append(dict(env))

        self.follow_execve = fake_execve


def _launch(
    monkeypatch, tmp_path, answers, server="http://127.0.0.1:1", *, one_time=False, now=None
):
    """`run_rust` 를 서버가 내주는 바이너리 길의 답 순서(`answers`)로 돌린다. 답이 `Exception`
    이면 던지고 아니면 바이너리 경로로 쓴다."""
    from remote_ci_monitor import worker_binaries

    cfg = WorkerConfig(
        server=server, token="tok", data_dir=str(tmp_path / "wd"), implementation="rust"
    )
    seen: list[str] = []
    sleeps: list[float] = []
    errs: list[str] = []
    execs: list = []
    envs: list = []
    if one_time:  # `--server` · 환경 변수로 한 번 준 주소 — `cmd_worker` 가 이미 그렇게 적었다
        cfg.moved_applied, cfg.moved_skipped, cfg.configured_server = True, True, server
        cfg.server_moved = None
    binary = tmp_path / "rcmw"
    binary.write_text("x")

    def fetch(srv, token, target, *, root, version):
        seen.append(srv)
        nxt = answers.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return binary

    monkeypatch.setattr(worker_binaries, "fetch", fetch)
    monkeypatch.setattr(worker_launch, "served_target", lambda: "t")
    monkeypatch.setattr(worker_launch, "check_file", lambda path, name, machine=None: binary)
    monkeypatch.setattr(worker_launch, "_launch_sleep", sleeps.append, raising=False)
    code = worker_launch.run_rust(
        _Args(execs, envs),
        cfg,
        follow_start=lambda a, c: None,
        follow_policy=lambda s: (False, None),
        err=errs.append,
        **({"clock": lambda: now} if now is not None else {}),
    )
    _launch.envs = envs
    return code, cfg, seen, sleeps, errs, execs


def test_ho139_c_the_front_end_waits_while_the_binary_route_says_handing_over(
    monkeypatch, tmp_path
):
    """Opus 4: 서버가 바이너리 길에서 503 `handing_over` 면 앞단이 종료 2 가 아니라 기다렸다가
    다시 받는다 — rcmw 가 뜨지도 못하고 죽지 않게."""
    from remote_ci_monitor import worker_binaries as wb

    busy = wb.FetchError("busy", status=503, body={"code": "handing_over"})
    code, cfg, seen, sleeps, errs, execs = _launch(monkeypatch, tmp_path, [busy, busy, None])
    assert code == 0, errs
    assert len(seen) == 3 and sleeps == [worker_launch.HANDOVER_WAIT_SECONDS] * 2
    assert len(execs) == 1


def test_ho139_d_the_front_end_follows_a_retired_server_for_the_binary(monkeypatch, tmp_path):
    """Opus 4: 503 `handed_over` 면 옮긴 곳을 적고(server-moved.json) 새 주소에서 다시 받는다."""
    from remote_ci_monitor import worker_binaries as wb

    new = "http://127.0.0.1:2"
    moved = wb.FetchError("moved", status=503, body={"code": "handed_over", "to_url": new})
    code, cfg, seen, sleeps, errs, execs = _launch(monkeypatch, tmp_path, [moved, None])
    assert code == 0, errs
    assert seen == ["http://127.0.0.1:1", new] and cfg.server == new
    doc = json.loads((tmp_path / "wd" / "server-moved.json").read_text())
    assert (doc["from"], doc["to"]) == ("http://127.0.0.1:1", new)


def test_ho139_e_the_front_end_does_not_chase_itself_or_loop_forever(monkeypatch, tmp_path):
    """Opus 4 · 5: 자기 자신을 가리키는 알림은 따르지 않고(기다린다), 끝없이 옮겨 다니면 사슬에서
    끝낸다."""
    from remote_ci_monitor import worker_binaries as wb

    me = "http://127.0.0.1:1"
    selfie = wb.FetchError("moved", status=503, body={"code": "handed_over", "to_url": me})
    code, cfg, seen, sleeps, errs, execs = _launch(monkeypatch, tmp_path, [selfie, None])
    assert code == 0 and cfg.server == me and sleeps == [worker_launch.HANDOVER_WAIT_SECONDS]
    hops = [
        wb.FetchError(
            "m", status=503, body={"code": "handed_over", "to_url": f"http://127.0.0.1:{n}"}
        )
        for n in range(2, 6)
    ]
    (tmp_path / "again").mkdir()
    # M13 PR3(메모 LOW 3): 네 번째 알림은 따르지 않지만 종료 2 가 아니라 기다린다 — 서버가 다른
    # 답(바이너리)을 주면 그대로 이어 간다. 줄은 한 번이다
    code, cfg, seen, sleeps, errs, execs = _launch(monkeypatch, tmp_path / "again", [*hops, None])
    assert code == 0 and len(execs) == 1, errs
    assert cfg.server == "http://127.0.0.1:4"  # 셋을 따랐고 넷째 알림(5)은 따르지 않았다
    assert sleeps == [worker_launch.HANDOVER_WAIT_SECONDS]
    assert len([e for e in errs if "not following" in e and "waiting" in e]) == 1, errs


# ── 3라운드: 앞단의 한 번 준 주소 · 사슬 · 자기 가리킴 줄(검토 2 MED 1 · LOW 2 · 3 · 4) ──

ONE_TIME_ENV = "RCM_WORKER_SERVER_ONE_TIME"
#: 시험의 「지금」 — 2026-12-04T00:10:00Z
NOW = 1796343000.0


def _moved_doc(tmp_path, *, frm, to, chain, at):
    d = tmp_path / "wd"
    d.mkdir(exist_ok=True)
    path = d / "server-moved.json"
    path.write_text(
        json.dumps({"v": 1, "from": frm, "to": to, "pair_id": None, "at": at, "chain": chain})
    )
    return path


def test_ho139_f_a_one_time_server_neither_writes_the_move_nor_hides_the_rule_from_the_binary(
    monkeypatch, tmp_path
):
    """검토 2 MED 1: `--server` · 환경 변수로 한 번 준 주소의 앞단은 `server-moved.json` 을 쓰지
    않는다(있던 파일은 그대로) — 기억해 둔 A→B 가 X→C 로 덮이지 않게. 바이너리에게도 같은 말을
    한다: 넘기는 env 에 `RCM_WORKER_SERVER_ONE_TIME=1` 이 있다. 설정의 주소면 그 env 가 없다
    (부모에게 남은 값도 지운다)."""
    from remote_ci_monitor import worker_binaries as wb

    new = "http://127.0.0.1:2"
    moved = wb.FetchError("moved", status=503, body={"code": "handed_over", "to_url": new})
    path = _moved_doc(
        tmp_path,
        frm="http://127.0.0.1:7",
        to="http://127.0.0.1:8",
        chain=1,
        at="2026-12-04T00:09:00Z",
    )
    before = path.read_bytes()
    code, cfg, seen, sleeps, errs, execs = _launch(
        monkeypatch, tmp_path, [moved, None], one_time=True, now=NOW
    )
    assert code == 0, errs
    assert cfg.server == new and seen == ["http://127.0.0.1:1", new]
    assert path.read_bytes() == before
    assert _launch.envs[-1].get(ONE_TIME_ENV) == "1"

    # 설정의 주소로 시작한 앞단은 그 env 를 싣지 않는다 — 부모가 남긴 값도 지운다
    monkeypatch.setenv(ONE_TIME_ENV, "1")
    (tmp_path / "plain").mkdir()
    code, cfg, seen, sleeps, errs, execs = _launch(monkeypatch, tmp_path / "plain", [None])
    assert code == 0, errs
    assert ONE_TIME_ENV not in _launch.envs[-1]


def test_ho139_g_the_front_end_counts_the_chain_in_the_file_across_restarts(monkeypatch, tmp_path):
    """검토 2 LOW 2 · 4: 앞단은 exec 마다 `hops` 를 잊는다 — 사슬은 파일의 `chain` 이 건넨다. 600초
    안에 세 번 옮긴 파일이 있으면 네 번째 알림은 따르지 않고(종료 2), 오래된 파일이면 따른다.
    따라갈 때 쓰는 `chain` 은 앞의 것에 하나를 더한 값이다."""
    from remote_ci_monitor import worker_binaries as wb

    a, b, c = "http://127.0.0.1:1", "http://127.0.0.1:2", "http://127.0.0.1:3"
    moved = wb.FetchError("moved", status=503, body={"code": "handed_over", "to_url": c})

    # (1) 방금 세 번 옮겼다 — B 에서 또 알림이 와도 따르지 않는다
    (tmp_path / "full").mkdir()
    _moved_doc(tmp_path / "full", frm=a, to=b, chain=3, at="2026-12-04T00:08:00Z")
    code, cfg, seen, sleeps, errs, execs = _launch(
        monkeypatch, tmp_path / "full", [moved, None], server=a, now=NOW
    )
    # M13 PR3(메모 LOW 3): 종료 2 가 아니라 기다린다 — 같은 서버에 다시 물어 바이너리를 받는다
    assert code == 0 and len(execs) == 1 and seen == [b, b], errs
    assert sleeps == [worker_launch.HANDOVER_WAIT_SECONDS]
    assert any("not following" in e and "waiting" in e for e in errs)
    doc = json.loads((tmp_path / "full" / "wd" / "server-moved.json").read_text())
    assert (doc["to"], doc["chain"]) == (b, 3)  # 파일은 그대로다

    # (2) 같은 파일이 10분이 넘은 것이면 사슬은 잊혔다 — 따르고, 새 사슬은 1 이다
    (tmp_path / "old").mkdir()
    _moved_doc(tmp_path / "old", frm=a, to=b, chain=3, at="2026-12-03T23:59:00Z")
    code, cfg, seen, sleeps, errs, execs = _launch(
        monkeypatch, tmp_path / "old", [moved, None], server=a, now=NOW
    )
    assert code == 0 and seen == [b, c], errs
    doc = json.loads((tmp_path / "old" / "wd" / "server-moved.json").read_text())
    assert (doc["from"], doc["to"], doc["chain"]) == (a, c, 1)

    # (3) 두 번 옮긴 파일이 방금 것이면 따르고 세 번째로 센다
    (tmp_path / "two").mkdir()
    _moved_doc(tmp_path / "two", frm=a, to=b, chain=2, at="2026-12-04T00:08:00Z")
    code, cfg, seen, sleeps, errs, execs = _launch(
        monkeypatch, tmp_path / "two", [moved, None], server=a, now=NOW
    )
    assert code == 0 and seen == [b, c], errs
    doc = json.loads((tmp_path / "two" / "wd" / "server-moved.json").read_text())
    assert (doc["from"], doc["to"], doc["chain"]) == (a, c, 3)


def test_ho139_h_waiting_on_an_announcement_that_points_at_itself_says_so_once(
    monkeypatch, tmp_path
):
    """검토 2 LOW 3: 자기 자신을 가리키는 알림을 기다릴 때 줄을 한 번 남긴다 — 멈춘 A 가 조용한
    기다림이 되지 않게. 여러 번 기다려도 줄은 한 번이다."""
    from remote_ci_monitor import worker_binaries as wb

    me = "http://127.0.0.1:1"
    selfie = wb.FetchError("moved", status=503, body={"code": "handed_over", "to_url": me})
    code, cfg, seen, sleeps, errs, execs = _launch(
        monkeypatch, tmp_path, [selfie, selfie, selfie, None]
    )
    assert code == 0 and len(sleeps) == 3
    said = [e for e in errs if "its own address" in e]
    assert len(said) == 1, errs
