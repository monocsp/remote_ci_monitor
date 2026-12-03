"""M11 PR1 — `rcm` 명령으로 본 재사용: 한 줄 · JSON 키 · 종료 코드 · 읽기 명령이 깨지지 않는다.

서버는 `test_reuse_submit_m11` 의 `M5nServer`(주입 시계)이고 클라이언트는 `main(argv)` 를 같은
프로세스에서 부른다. 원본 잡 #A 는 `rcm run --no-wait` 로 올리고 원격 워커(HTTP)가 끝낸다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from test_cli_m1 import last_json, run
from test_reuse_submit_m11 import (
    HOST_C,
    PRESETS,
    WORKER,
    M5nServer,
    mktree,
)


@pytest.fixture
def srv(tmp_path):
    s = M5nServer(tmp_path, presets=PRESETS)
    s.reported(WORKER, pool="default", host_key=HOST_C)
    yield s
    s.close()


@pytest.fixture
def use(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "RCM_LABEL", "RCM_CONFIG"):
        monkeypatch.delenv(var, raising=False)

    def switch(server: M5nServer, token: str = "alice") -> None:
        monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{server.port}")
        monkeypatch.setenv("RCM_TOKEN", server.tokens[token])

    return switch


@pytest.fixture
def tree(tmp_path) -> Path:
    return mktree(tmp_path, "work")


def submit(capsys, tree: Path, *flags: str, preset: str = "gate", by: str = "alice@laptop"):
    return run(capsys, ["run", preset, "--dir", str(tree), "--no-wait", "--by", by, *flags])


def finish_a(srv: M5nServer, capsys, use, tree: Path) -> int:
    """#A — `rcm run --no-wait` 로 올리고 워커가 집어 통과시킨다."""
    use(srv, "alice")
    code, out, err = submit(capsys, tree)
    assert code == 0, err
    jid = int(last_json(out)["job_id"])
    assert srv.claimed(WORKER) == jid
    srv.clock.advance(5)
    assert srv.finish(WORKER, jid, "succeeded", exit_code=0)[0] == 200
    srv.clock.advance(5)
    return jid


def reuse_lines(err: str) -> list[str]:
    return [ln for ln in err.splitlines() if ln.startswith("reused job #")]


def test_sh12_no_reuse_runs_the_job_again_and_leaves_the_pass_alone(srv, use, tree, capsys):
    a = finish_a(srv, capsys, use, tree)
    code, out, err = submit(capsys, tree, "--no-reuse")
    assert code == 0, err
    doc = last_json(out)
    assert doc["state"] == "queued" and "reused_from" not in doc and reuse_lines(err) == []
    b = int(doc["job_id"])
    assert srv.claimed(WORKER) == b
    assert srv.finish(WORKER, b, "failed", exit_code=1)[0] == 200
    code, out, _ = run(capsys, ["wait", "--job", str(b), "--poll", "--timeout", "5"])
    assert code == 1 and last_json(out)["state"] == "failed"  # 새 잡의 결과가 종료 코드다
    assert srv.store.get_job(a).state == "succeeded"


def test_sh16_a_reused_no_wait_submission_says_it_once_and_carries_the_origin(
    srv, use, tree, capsys
):
    a = finish_a(srv, capsys, use, tree)
    use(srv, "bob")
    code, out, err = submit(capsys, tree, by="bob@desk")
    assert code == 0, err
    lines = reuse_lines(err)
    assert len(lines) == 1, err
    line = lines[0]
    assert line.isascii() and line.startswith(f"reused job #{a}: passed on {WORKER} at ")
    assert re.search(r" at \d\d:\d\d, requested by alice@laptop, ", line)
    assert line.endswith("not run again (--no-reuse runs it)")
    assert "submitted job" not in err and "fetch its artifacts" not in err
    doc = last_json(out)
    b = int(doc["job_id"])
    want = {"job_id": a, "requester": "alice@laptop", "ran_on": WORKER}
    assert {k: doc["reused_from"][k] for k in want} == want
    assert doc["reused_from"]["finished_at"]
    # 서버 문서도 같은 값이고, 원본 행이 지워져도 그대로다(요약 인자에서 복사해 둔다)
    token = srv.tokens["bob"]
    got = srv.req("GET", f"/jobs/{b}", token="bob")[1]["reused_from"]
    assert got == doc["reused_from"]
    srv.store._conn().execute("DELETE FROM jobs WHERE id=?", (a,))
    assert srv.req("GET", f"/jobs/{b}", token="bob")[1]["reused_from"] == got
    assert token


def test_sh18_a_reused_job_waits_to_a_zero_on_the_first_look(srv, use, tree, capsys):
    finish_a(srv, capsys, use, tree)
    use(srv, "bob")
    code, out, err = submit(capsys, tree, by="bob@desk")
    b = int(last_json(out)["job_id"])
    code, out, err = run(capsys, ["wait", "--job", str(b), "--poll", "--timeout", "5"])
    assert code == 0, err
    assert last_json(out)["state"] == "succeeded"


def test_sh23_the_read_commands_and_the_end_commands_do_not_break_on_a_reused_job(
    srv, use, tree, capsys
):
    a = finish_a(srv, capsys, use, tree)
    use(srv, "bob")
    _, out, _ = submit(capsys, tree, by="bob@desk")
    b = int(last_json(out)["job_id"])
    for argv in (["jobs"], ["top"], ["jobs", "--json"], ["top", "--json"]):
        code, out, err = run(capsys, argv)
        assert code == 0 and "Traceback" not in err + out, argv
    status = srv.req("GET", "/api/status")[1]
    recent = [r for p in status["pools"] for r in p["recent"] if r["id"] == b]
    assert recent and recent[0]["reused_from"]["job_id"] == a
    code, out, err = run(capsys, ["logs", str(b)])
    assert f"#{a}" in err and "Traceback" not in err
    assert err.strip().endswith(f"job #{b} reused #{a}'s result; its log is job #{a}'s")
    # 끝난 잡에 하는 일은 오늘의 끝난 잡(원본 #A)과 같은 답이다
    use(srv, "admin")
    for tail in (["cancel"], ["bump"], ["keep"], ["artifacts"]):
        got = []
        for job in (a, b):
            code, out, err = run(capsys, [*tail[:1], str(job), *tail[1:]])
            got.append((code, (out + err).replace(f"#{job}", "#N").replace(f" {job}", " N")))
        assert got[0][0] == got[1][0], (tail, got)
        assert "Traceback" not in got[1][1], tail


def test_sh38_a_full_tarball_upload_is_never_reused(srv, use, tree, capsys):
    finish_a(srv, capsys, use, tree)
    use(srv, "bob")
    code, out, err = submit(capsys, tree, "--no-cache", by="bob@desk")
    assert code == 0, err
    doc = last_json(out)
    assert doc["state"] == "queued" and "reused_from" not in doc and reuse_lines(err) == []
    assert srv.claimed(WORKER) == int(doc["job_id"])


def test_sh72_waiting_for_a_reused_job_says_it_once_on_stderr_and_carries_it_in_json(
    srv, use, tree, capsys
):
    a = finish_a(srv, capsys, use, tree)
    use(srv, "bob")
    _, out, _ = submit(capsys, tree, by="bob@desk")
    b = int(last_json(out)["job_id"])
    code, out, err = run(capsys, ["wait", "--job", str(b), "--poll", "--timeout", "5"])
    assert code == 0
    assert len(reuse_lines(err)) == 1 and reuse_lines(err)[0].startswith(f"reused job #{a}:")
    doc = last_json(out)
    assert doc["reused_from"]["job_id"] == a
    # 기다리는 `rcm run` 도 같은 줄 하나를 낸다(재사용 잡은 곧바로 끝나 있다)
    code, out, err = run(
        capsys,
        ["run", "gate", "--dir", str(tree), "--poll", "--timeout", "5", "--by", "bob@desk"],
    )
    assert code == 0, err
    assert len(reuse_lines(err)) == 1 and last_json(out)["reused_from"]["job_id"] == a
