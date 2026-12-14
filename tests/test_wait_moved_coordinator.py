"""M9 PR2: `rcm wait` 가 메인이 옮겨 간 것을 따라간다(docs/m9-workplan.md §4.2 의 5 · 7, 결정
597).

기다리는 명령은 503 `handed_over` 의 `to_url` 로 바로 옮기고(짝지은 기기는 증명받은 뒤), 알림이
없으면 60초 창 안에서 실패한 폴링마다 다시 찾는다. 옮긴 서버에서 같은 번호의 잡을 읽어 마지막으로
본 잡과 `preset` · `created_at` 이 같을 때만 기다리기를 잇는다 — 다르면 종료 3 이다. 서버는 루프백
기록 서버이고 시계 · 잠은 손으로 민다(진짜 잠은 없다 — rcm-ci 가 병렬로 돌린다, 2026-11-20)."""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

import pytest

import remote_ci_monitor.client as rc
from remote_ci_monitor import cli
from test_pairing_client import Coordinator, FakeClock, Recorder, Seen, jbody

CREATED = "2026-12-04T00:00:00Z"
OTHER_CREATED = "2026-12-04T09:09:09Z"


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def coord():
    return Coordinator()


@pytest.fixture
def others():
    made: list[Recorder] = []

    def make() -> Recorder:
        r = Recorder()
        made.append(r)
        return r

    yield make
    for r in made:
        r.close()


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.chdir(tmp_path)
    for var in ("XDG_CONFIG_HOME", "RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


class Time(FakeClock):
    """손으로 미는 시계 — 잠이 시계를 민다."""

    def __init__(self) -> None:
        super().__init__(1000.0)
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.advance(seconds)


@pytest.fixture
def clock(monkeypatch):
    t = Time()
    # `wait_for_chain` 가 자기 시계를 `wait_for_job` 에 넘기므로 그 시계도 이 시계여야 한다
    monkeypatch.setattr(cli, "wait_for_chain", functools.partial(rc.wait_for_chain, clock=t))
    monkeypatch.setattr(cli, "wait_for_job", functools.partial(rc.wait_for_job, sleep=t.sleep))
    return t


def job_doc(state: str = "running", created: str = CREATED, preset: str = "gate") -> dict[str, Any]:
    return {"id": 5, "state": state, "preset": preset, "created_at": created, "exit_code": 0}


def client_cfg(home: Path, server: str, coord: Coordinator, *, paired: bool = True) -> Path:
    extra = f'pair_secret = "{coord.pair_secret}"\n' if paired else ""
    path = home / "client.toml"
    path.write_text(f'server = "{server}"\ntoken = "{coord.token}"\n{extra}')
    path.chmod(0o600)
    return path


def cli_run(capsys, argv: list[str]) -> tuple[int, str, str]:
    try:
        code = cli.main(argv)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 2
    cap = capsys.readouterr()
    return code, cap.out, cap.err


WAIT = ["wait", "--job", "5", "--poll"]


class DyingA:
    """첫 폴링에는 진행 중인 잡을 주고 그 뒤로는 알림 없이 닫힌다(hello 도 답하지 않는다)."""

    def __init__(self, rec: Recorder, coord: Coordinator) -> None:
        self.polls = 0
        self.down = False
        hello = coord.hello_route()
        rec.routes[("POST", "/pair/hello")] = lambda r, s: "drop" if self.down else hello(r, s)
        rec.routes[("GET", "/jobs/5")] = self.poll

    def poll(self, r: Recorder, s: Seen):
        if self.down:
            return "drop"
        self.polls += 1
        self.down = True
        return jbody(200, job_doc("running"))


def test_ho7_a_wait_follows_the_same_job_to_the_server_that_proves_itself(
    home, rec, coord, others, clock, capsys, monkeypatch
):
    """HO7: 짝지은 클라이언트가 A 에서 `rcm wait --job N` 중 A 가 멈추고 N 을 가진 같은 신원 B 가
    뜬다(같은 `preset` · `created_at`). 종료 코드는 B 에서 끝난 N 의 실제 코드다."""
    b = others()
    b.routes[("POST", "/pair/hello")] = coord.hello_route()
    b.routes[("GET", "/jobs/5")] = lambda r, s: jbody(200, job_doc("failed"))
    DyingA(rec, coord)
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: [b.url])
    code, out, err = cli_run(
        capsys, [*WAIT, "--client-config", str(client_cfg(home, rec.url, coord))]
    )
    assert code == rc.exit_code_for(job_doc("failed")) == 1, err
    assert f"server moved: {rec.url} → {b.url}" in err


def test_ho91_a_503_handed_over_sends_the_next_poll_to_b_without_the_sixty_second_wait(
    home, rec, coord, others, clock, capsys
):
    """HO91: `rcm wait --job N` 중 A 가 503 `handed_over`(`to_url` B)를 주면 그 응답 다음 폴링이 B
    로 가고 첫 실패에서 60초를 기다리지 않는다."""
    b = others()
    b.routes[("POST", "/pair/hello")] = coord.hello_route()
    b.routes[("GET", "/jobs/5")] = lambda r, s: jbody(200, job_doc("succeeded"))
    polls: list[int] = []

    def a_poll(r: Recorder, s: Seen):
        polls.append(1)
        if len(polls) == 1:
            return jbody(200, job_doc("running"))
        return jbody(503, {"error": "moved", "code": "handed_over", "to_url": b.url})

    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/jobs/5")] = a_poll
    code, out, err = cli_run(
        capsys, [*WAIT, "--client-config", str(client_cfg(home, rec.url, coord))]
    )
    assert code == 0, err
    assert b.paths().count("GET /jobs/5") == 1
    assert clock.slept == [rc.POLL_SECONDS]  # 첫 폴링 뒤 한 번 — 503 뒤에는 자지 않았다
    assert "lost contact" not in err


def test_ho65_a_wait_keeps_asking_inside_its_window_and_finds_b_forty_seconds_in(
    home, rec, coord, others, clock, capsys, monkeypatch
):
    """HO65: `rcm wait` 중 A 가 알림 없이 닫히고 B 는 첫 실패 40초 뒤에야 찾기에 보인다. 종료
    코드는 B 에서 끝난 N 의 실제 코드이고 3 이 아니다(60초 창 안의 실패한 폴링마다 다시
    찾는다)."""
    b = others()
    b.routes[("POST", "/pair/hello")] = coord.hello_route()
    b.routes[("GET", "/jobs/5")] = lambda r, s: jbody(200, job_doc("failed"))
    DyingA(rec, coord)
    asked: list[float] = []
    first_failure: list[float] = []

    def candidates(*a: Any, **k: Any) -> list[str]:
        if not first_failure:
            first_failure.append(clock.t)
        asked.append(clock.t)
        return [b.url] if clock.t - first_failure[0] >= 40 else []

    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", candidates)
    code, out, err = cli_run(
        capsys, [*WAIT, "--client-config", str(client_cfg(home, rec.url, coord))]
    )
    assert code == 1, err
    assert len(asked) > 5 and asked[-1] - first_failure[0] >= 40


def test_ho37_a_job_with_the_same_number_but_another_creation_time_is_not_the_one_we_waited_for(
    home, rec, coord, others, clock, capsys, monkeypatch
):
    """HO37: HO7 과 같지만 B 의 N 은 `created_at` 이 다른 잡이다. 종료 3 이고 stderr 에 `is not
    the job this command was waiting for` 가 있다."""
    b = others()
    b.routes[("POST", "/pair/hello")] = coord.hello_route()
    b.routes[("GET", "/jobs/5")] = lambda r, s: jbody(
        200, job_doc("succeeded", created=OTHER_CREATED)
    )
    DyingA(rec, coord)
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: [b.url])
    code, out, err = cli_run(
        capsys, [*WAIT, "--client-config", str(client_cfg(home, rec.url, coord))]
    )
    assert code == 3, err
    assert f"job 5 on {b.url} is not the job this command was waiting for" in err


def test_ho37_b_another_preset_is_not_the_job_either(
    home, rec, coord, others, clock, capsys, monkeypatch
):
    b = others()
    b.routes[("POST", "/pair/hello")] = coord.hello_route()
    b.routes[("GET", "/jobs/5")] = lambda r, s: jbody(200, job_doc("succeeded", preset="deploy"))
    DyingA(rec, coord)
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: [b.url])
    code, out, err = cli_run(
        capsys, [*WAIT, "--client-config", str(client_cfg(home, rec.url, coord))]
    )
    assert code == 3, err
    assert "is not the job this command was waiting for" in err


def test_ho37_c_with_no_job_seen_yet_the_wait_does_not_move(
    home, rec, coord, others, clock, capsys, monkeypatch
):
    """마지막으로 본 잡이 없으면 옮기지 않는다 — 같은 잡인지 비교할 것이 없다."""
    b = others()
    b.routes[("POST", "/pair/hello")] = coord.hello_route()
    b.routes[("GET", "/jobs/5")] = lambda r, s: jbody(200, job_doc("succeeded"))
    rec.routes[("POST", "/pair/hello")] = lambda r, s: "drop"
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: [b.url])
    code, out, err = cli_run(
        capsys, [*WAIT, "--client-config", str(client_cfg(home, rec.url, coord))]
    )
    assert code == 3, err
    assert "GET /jobs/5" not in b.paths()


def test_ho38_a_wait_that_nobody_answers_ends_with_3_after_sixty_seconds(
    home, rec, coord, clock, capsys, monkeypatch
):
    """HO38: `rcm wait` 중 A 가 멈추고 60초 동안 아무도 증명하지 않으면 60초 뒤 종료 3 이다."""
    DyingA(rec, coord)
    asked: list[int] = []
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: asked.append(1) or [])
    code, out, err = cli_run(
        capsys, [*WAIT, "--client-config", str(client_cfg(home, rec.url, coord))]
    )
    assert code == 3, err
    assert "lost contact with the server" in err
    assert clock.t - 1000.0 >= rc.CONNECTION_GRACE_SECONDS
    assert asked, "the wait never looked for B inside its window"


def test_ho37_d_a_failed_retry_on_b_does_not_hide_that_the_server_changed(
    home, rec, coord, others, clock, capsys
):
    """Opus 2: 옮긴 직후 B 에서의 다시 읽기가 실패해도 그다음 폴링은 마지막으로 읽은 서버(A)와
    다른 서버에서 읽은 잡이므로 `preset` · `created_at` 을 견준다 — 다른 잡의 결과를 내지
    않는다."""
    b = others()
    polls_a: list[int] = []
    polls_b: list[int] = []

    def a_poll(r: Recorder, s: Seen):
        polls_a.append(1)
        if len(polls_a) == 1:
            return jbody(200, job_doc("running"))
        return jbody(503, {"error": "moved", "code": "handed_over", "to_url": b.url})

    def b_poll(r: Recorder, s: Seen):
        polls_b.append(1)
        if len(polls_b) == 1:
            return "drop"
        return jbody(200, job_doc("succeeded", created=OTHER_CREATED))

    rec.routes[("GET", "/jobs/5")] = a_poll
    b.routes[("GET", "/jobs/5")] = b_poll
    cfg = client_cfg(home, rec.url, coord, paired=False)
    code, out, err = cli_run(capsys, [*WAIT, "--client-config", str(cfg)])
    assert code == 3, err
    assert "is not the job this command was waiting for" in err
