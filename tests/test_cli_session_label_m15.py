"""M15 PR2(§4.2 · 결정 731 · 733): 세션 이름표 `RCM_LABEL` — `rcm jobs --mine` 은 세션의 잡만
보이고, `rcm cancel N` 은 다른 세션의 잡을 막고(`--any-requester` 로만 연다), `rcm jobs` 는
ref 를 자르지 않는다.

행: RQ7 · RQ8 · RQ9 · RQ10 · RQ11 · RQ37 (a~e) · RQ42 · RQ43 · RQ44 · RQ48 · RQ50~RQ56.
(RQ37 f 는 `test_pairing_worker_e2e.py`, RQ39 는 `test_docs_session_label_m15.py`.)

e2e 행은 진짜 서버(`test_server.Server`)에 붙고, 클라이언트가 실제로 보낸 HTTP 는
`Client._request` 를 감싸 기록한다. 대역 행(RQ8 · RQ11 · RQ37 · RQ52 · RQ53 · RQ56)은
`FakeRcm` 이다.

기준 커밋에서 이미 초록인 행(비회귀·설계상 초록): RQ8 · RQ10 · RQ37 (c) · RQ48 · RQ52 · RQ54 ·
RQ56 의 `RCM_LABEL` 없음 칸. 이 행들을 지키는 것은 mutcheck 변이다. 구현보다 먼저 썼다(test-first).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from fake_rcm_http import FakeRcm, free_port
from remote_ci_monitor import __version__
from remote_ci_monitor.cli import main
from remote_ci_monitor.client import Client
from test_server import Server

STATE_FILE = "submissions.json"
NEEDS_TOKEN = "not your submission"
GONE_OR_GOING = ("cancelling", "cancelled")


# ── 도우미 ───────────────────────────────────────────────────────────────────


def run(capsys, argv: list[str]) -> tuple[int, str, str]:
    try:
        code = main(argv)
    except SystemExit as e:  # argparse 오류(알 수 없는 플래그)도 종료 코드로 본다
        code = e.code if isinstance(e.code, int) else 2
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def last_json(out: str) -> dict:
    return json.loads(out.strip().splitlines()[-1])


def entries_of(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text()) if path.exists() else []


def write_state(path: Path, entries: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=1) + "\n")
    path.chmod(0o600)


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:16]


@pytest.fixture
def sent(monkeypatch) -> list[tuple[str, str, Any]]:
    """클라이언트가 실제로 보낸 요청 `(method, 쿼리 뗀 경로, json 본문)`. 원래 함수를 부른다."""
    log: list[tuple[str, str, Any]] = []
    orig = Client._request

    def spy(self, method, path, **kw):
        log.append((method, path.split("?")[0], kw.get("json_body")))
        return orig(self, method, path, **kw)

    monkeypatch.setattr(Client, "_request", spy)
    return log


def job_calls(sent: list[tuple[str, str, Any]]) -> list[tuple[str, str]]:
    return [(m, p) for m, p, _ in sent if p.startswith("/jobs/")]


def posts_to_cancel(sent: list[tuple[str, str, Any]], n: int) -> list[Any]:
    return [b for m, p, b in sent if (m, p) == ("POST", f"/jobs/{n}/cancel")]


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for var in ("XDG_CONFIG_HOME", "RCM_LABEL", "RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    return h


@pytest.fixture
def state_file(tmp_path) -> Path:
    return tmp_path / "state" / "rcm" / STATE_FILE


# ── e2e 장치 — 진짜 서버 한 대, 한 토큰, 한 상태 파일 ────────────────────────


@pytest.fixture
def srv(tmp_path, home):
    s = Server(tmp_path, workers=False)
    yield s
    s.close()


@pytest.fixture
def use(monkeypatch, srv):
    """`use(label, token="alice")` — 같은 서버 · 같은 토큰 · 같은 상태 파일로 이름표만 바꾼다."""

    def switch(label: str | None, token: str = "alice") -> None:
        monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{srv.port}")
        monkeypatch.setenv("RCM_TOKEN", srv.tokens[token])
        if label is None:
            monkeypatch.delenv("RCM_LABEL", raising=False)
        else:
            monkeypatch.setenv("RCM_LABEL", label)

    return switch


def make_tree(tmp_path: Path, name: str) -> Path:
    root = tmp_path / f"tree-{name}"
    root.mkdir(exist_ok=True)
    (root / "hello.txt").write_text(f"hello {name}\n")
    return root


def submit(capsys, use, label: str | None, tree: Path, *extra: str, token: str = "alice") -> dict:
    use(label, token)
    code, out, err = run(capsys, ["run", "ok", "--no-wait", "--dir", str(tree), *extra])
    assert code == 0, err
    return last_json(out)


def mine_rows(capsys, use, label: str | None) -> list[dict[str, Any]]:
    use(label)
    code, out, err = run(capsys, ["jobs", "--mine", "--json"])
    assert code == 0, err
    return json.loads(out)


def mine_ids(capsys, use, label: str | None) -> set[int]:
    return {r["id"] for r in mine_rows(capsys, use, label)}


# ── RQ7 ──────────────────────────────────────────────────────────────────────


def test_rq7_two_sessions_with_one_token_see_only_their_own_jobs(capsys, use, tmp_path):
    a = submit(capsys, use, "a", make_tree(tmp_path, "A"))["job_id"]
    b = submit(capsys, use, "b", make_tree(tmp_path, "B"))["job_id"]
    assert a != b
    assert mine_ids(capsys, use, "a") == {a}
    assert mine_ids(capsys, use, "b") == {b}


# ── RQ42 · RQ43 ──────────────────────────────────────────────────────────────


def test_rq42_a_job_sent_with_by_stays_the_sessions_job(capsys, use, tmp_path, state_file):
    n = submit(capsys, use, "a", make_tree(tmp_path, "A"), "--by", "x")["job_id"]
    rows_a = mine_rows(capsys, use, "a")
    assert [r["requester"]["label"] for r in rows_a if r["id"] == n] == ["x"]
    assert mine_ids(capsys, use, "b") == set()
    kept = [e for e in entries_of(state_file) if e["job_id"] == n]
    assert [e.get("session_label") for e in kept] == ["a"]


def test_rq43_the_session_cancels_its_by_job_once_and_the_second_is_refused(
    capsys, use, srv, tmp_path, sent
):
    n = submit(capsys, use, "a", make_tree(tmp_path, "A"), "--by", "x")["job_id"]
    sent.clear()
    code, out, err = run(capsys, ["cancel", str(n)])
    assert code == 0, err
    assert "is not this session's" not in err
    assert srv.store.get_job(n).state in GONE_OR_GOING
    assert len(posts_to_cancel(sent, n)) == 1
    sent.clear()
    code, out, err = run(capsys, ["cancel", str(n)])
    assert code == 2, err
    assert "this machine has no record" in err and "--any-requester" in err, err
    assert posts_to_cancel(sent, n) == []


# ── RQ44 · RQ48 · RQ55 ───────────────────────────────────────────────────────


def joined_job(capsys, use, tmp_path) -> tuple[int, dict, dict]:
    """A(`a`)가 낸 큐의 잡 하나에 같은 토큰의 B(`b`)가 같은 트리로 합류한다."""
    tree = make_tree(tmp_path, "T")
    first = submit(capsys, use, "a", tree)
    second = submit(capsys, use, "b", tree)
    assert first["job_id"] == second["job_id"]
    return first["job_id"], first, second


def test_rq44_a_same_token_join_is_in_the_joiners_mine(capsys, use, srv, tmp_path, state_file):
    n, first, second = joined_job(capsys, use, tmp_path)
    assert second["joined"] is True
    assert srv.store.get_job(n).joiners == ()  # 같은 토큰은 합류자 행을 남기지 않는다
    assert n in mine_ids(capsys, use, "b")
    b_entries = [
        e for e in entries_of(state_file) if e["job_id"] == n and e["role"] != "cancel_job"
    ]
    assert [e.get("session_label") for e in b_entries] == ["b"]  # 세션 기록이 근거다


def test_rq48_the_joined_session_cancel_only_leaves(capsys, use, srv, tmp_path, state_file):
    n, first, second = joined_job(capsys, use, tmp_path)
    use("b")
    code, out, err = run(capsys, ["cancel", str(n)])
    assert code == 0, err
    assert last_json(out)["left"] is True
    assert srv.store.get_job(n).state == "queued"
    left = [e["submission_id"] for e in entries_of(state_file) if e["job_id"] == n]
    assert second["submission"]["id"] not in left
    assert first["submission"]["id"] in left


def test_rq55_after_leaving_the_job_is_no_longer_the_sessions(
    capsys, use, srv, tmp_path, state_file, sent
):
    n, first, second = joined_job(capsys, use, tmp_path)
    use("b")
    code, out, err = run(capsys, ["cancel", str(n)])
    assert code == 0 and last_json(out)["left"] is True, err
    assert n not in mine_ids(capsys, use, "b")
    sent.clear()
    code, out, err = run(capsys, ["cancel", str(n)])
    assert code == 2, err
    assert "this machine has no record" in err, err
    assert posts_to_cancel(sent, n) == []


# ── RQ9 ──────────────────────────────────────────────────────────────────────


def test_rq9_a_session_cannot_cancel_another_sessions_job_by_number(
    capsys, use, srv, tmp_path, sent
):
    n = submit(capsys, use, "b", make_tree(tmp_path, "B"))["job_id"]
    use("a")
    sent.clear()
    code, out, err = run(capsys, ["cancel", str(n)])
    assert code == 2, err
    assert f"#{n}" in err and "RCM_LABEL=a" in err and "submitted by b" in err, err
    assert posts_to_cancel(sent, n) == []
    job = srv.store.get_job(n)
    assert job.state == "queued" and job.cancel is None
    sent.clear()
    code, out, err = run(capsys, ["cancel", str(n), "--any-requester"])
    assert code == 0, err
    assert len(posts_to_cancel(sent, n)) == 1
    assert srv.store.get_job(n).state in GONE_OR_GOING


# ── RQ50 ─────────────────────────────────────────────────────────────────────


def test_rq50_the_requester_session_sends_its_own_secret_after_a_later_join(
    capsys, use, srv, tmp_path, state_file, sent
):
    n, first, second = joined_job(capsys, use, tmp_path)
    use("a")
    sent.clear()
    code, out, err = run(capsys, ["cancel", str(n)])
    assert code == 0, err
    assert [b["cancel_token"] for b in posts_to_cancel(sent, n)] == [
        first["submission"]["cancel_token"]
    ]
    assert last_json(out).get("left") is not True
    assert srv.store.get_job(n).state in GONE_OR_GOING
    left = [e["submission_id"] for e in entries_of(state_file) if e["job_id"] == n]
    assert first["submission"]["id"] not in left
    assert second["submission"]["id"] in left


# ── RQ51 ─────────────────────────────────────────────────────────────────────


def test_rq51_the_label_is_taken_as_is_with_its_spaces(capsys, use, tmp_path):
    n = submit(capsys, use, " a", make_tree(tmp_path, "A"))["job_id"]
    rows = mine_rows(capsys, use, " a")
    assert [r["requester"]["label"] for r in rows if r["id"] == n] == [" a"]
    assert n not in mine_ids(capsys, use, "a")


# ── RQ54 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("how", ["cancel-token", "submission-id"])
def test_rq54_naming_the_secret_skips_the_guard(capsys, use, srv, tmp_path, sent, how):
    body = submit(capsys, use, "b", make_tree(tmp_path, "B"))
    n = body["job_id"]
    flag = (
        ["--cancel-token", body["submission"]["cancel_token"]]
        if how == "cancel-token"
        else ["--submission-id", body["submission"]["id"]]
    )
    use("a")
    sent.clear()
    code, out, err = run(capsys, ["cancel", str(n), *flag])
    assert code == 0, err
    assert "is not this session's" not in err
    assert job_calls(sent) == [("POST", f"/jobs/{n}/cancel")]
    assert srv.store.get_job(n).state in GONE_OR_GOING


# ── RQ10 — `RCM_LABEL` 없이 다섯 길의 요청 목록 ──────────────────────────────


@pytest.mark.parametrize(
    "case", ["own", "submission-id", "cancel-token", "admin-other", "strict-no-secret"]
)
def test_rq10_without_rcm_label_the_five_cancel_paths_send_what_they_sent(
    case, capsys, monkeypatch, home, tmp_path, state_file, sent
):
    kw = {"cancel_requires_submission_token": True} if case == "strict-no-secret" else {}
    s = Server(tmp_path, workers=False, **kw)
    try:

        def use(label, token="alice"):
            monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{s.port}")
            monkeypatch.setenv("RCM_TOKEN", s.tokens[token])
            monkeypatch.delenv("RCM_LABEL", raising=False)

        owner = "bob" if case == "admin-other" else "alice"
        body = submit(capsys, use, None, make_tree(tmp_path, "X"), token=owner)
        n, sub = body["job_id"], body["submission"]
        argv = ["cancel", str(n)]
        if case == "submission-id":
            argv += ["--submission-id", sub["id"]]
        if case == "cancel-token":
            argv += ["--cancel-token", sub["cancel_token"]]
        if case in ("admin-other", "strict-no-secret"):
            state_file.unlink()  # 이 토큰의 비밀이 없다
        if case == "admin-other":
            use(None, "admin")
        sent.clear()
        code, out, err = run(capsys, argv)
        post = ("POST", f"/jobs/{n}/cancel")
        if case in ("own", "submission-id", "cancel-token"):
            assert (code, job_calls(sent)) == (0, [post]), err
            assert last_json(out) == {"job_id": n, "state": "cancelled"}
            still = [e["submission_id"] for e in entries_of(state_file)]
            assert (sub["id"] in still) == (case == "cancel-token")  # 쓴 비밀은 지운다
        elif case == "admin-other":
            assert (code, job_calls(sent)) == (0, [("GET", f"/jobs/{n}"), post]), err
            assert last_json(out)["state"] == "cancelled"
        else:
            assert (code, job_calls(sent)) == (2, [("GET", f"/jobs/{n}"), post]), err
            assert NEEDS_TOKEN in err
    finally:
        s.close()


# ── 대역 서버(FakeRcm) 행 ─────────────────────────────────────────────────────

TOKEN = "tok-m15"
LONG_REF = "feature/아주-긴-브랜치-이름-" + "x" * 40
SHA = "a" * 40


def stub_row(jid: int, name: str, label: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": jid,
        "state": "succeeded",
        "key": "ok",
        "requester": {"name": name, "label": label},
        "joiners": [],
        "source": {"mode": "git_ref", "ref": LONG_REF if jid == 4 else "main", "sha": SHA},
        "job_seconds": 90,
        **extra,
    }


def stub_status() -> dict[str, Any]:
    recent = [
        stub_row(1, "alice", "a@h"),
        stub_row(2, "bob", "b@h", joiners=[{"name": "alice", "label": "a2@h"}]),
        stub_row(3, "bob", "b@h"),
        stub_row(4, "alice", "a@h"),
    ]
    return {"pools": [{"pool": "default", "queue": [], "recent": recent}]}


@pytest.fixture
def fake(home, monkeypatch):
    f = FakeRcm()
    monkeypatch.setenv("RCM_SERVER", f.url)
    monkeypatch.setenv("RCM_TOKEN", TOKEN)
    f.route("GET", "/api/health", {"ok": True, "version": __version__})
    f.route("GET", "/api/whoami", {"name": "alice"})
    f.route("GET", "/api/status", stub_status())
    yield f
    f.close()


def stub_jobs_requests(f: FakeRcm) -> list[tuple[str, str]]:
    return [(r.method, r.path) for r in f.requests if r.path.startswith("/jobs/")]


# 기준 커밋 987732c 에서 같은 입력으로 한 번 얻은 값이다(`--mine` · 라벨 없음)
MINE_TEXT = (
    "#1     succeeded  ok               a@h                  main @aaaaaaa"
    "                    took 1m 30s      —\n"
    "#2     succeeded  ok               b@h                  main @aaaaaaa"
    "                    took 1m 30s      —\n"
    "#4     succeeded  ok               a@h                  "
    "feature/아주-긴-브랜치-이름-xx… @aaaaaaa took 1m 30s      —\n"
)
MINE_JSON_IDS = [1, 2, 4]


def test_rq8_without_rcm_label_mine_is_unchanged(fake, capsys, tmp_path):
    """비회귀 행 — 기준 커밋에서 초록이다. `RCM_LABEL` 이 없으면 토큰 이름(요청자 · 합류자)만 본다.
    client.toml 의 `label` 이 있어도 세션 이름표가 되지 않는다."""
    cfg = tmp_path / "client.toml"
    cfg.write_text(f'server = "{fake.url}"\ntoken = "{TOKEN}"\nlabel = "x@y"\n')
    cfg.chmod(0o600)
    for extra in ([], ["--client-config", str(cfg)]):
        code, out, err = run(capsys, ["jobs", "--mine", *extra])
        assert code == 0, err
        assert [ln.split()[0] for ln in out.splitlines()] == ["#1", "#2", "#4"]
        assert out.splitlines()[0] + "\n" + out.splitlines()[1] + "\n" == MINE_TEXT.split("#4")[0]
        code, out, err = run(capsys, ["jobs", "--mine", "--json", *extra])
        assert code == 0, err
        assert [r["id"] for r in json.loads(out)] == MINE_JSON_IDS


def test_rq11_jobs_prints_the_whole_ref_and_top_still_cuts(fake, capsys):
    code, out, err = run(capsys, ["jobs"])
    assert code == 0, err
    assert out.count(f"{LONG_REF} @aaaaaaa") == 1
    long_line = next(ln for ln in out.splitlines() if ln.startswith("#4"))
    assert "…" not in long_line
    short = [ln for ln in out.splitlines() if ln.startswith(("#1", "#2", "#3"))]
    assert short[0] + "\n" + short[1] + "\n" == MINE_TEXT.split("#4")[0]  # 짧은 줄은 바이트 같다
    code, out, err = run(capsys, ["top"])
    assert code == 0, err
    assert LONG_REF not in out
    assert "feature/아주-긴-브랜치-이름-xx… @aaaaaaa" in out  # top 은 32자에서 자른다


def test_rq52_an_empty_label_is_no_label(fake, capsys, monkeypatch, state_file):
    """비회귀 행 — 기준에서 초록. 변이 `m15-session-label-blank-set` 이 빨갛게 한다."""
    code, plain, err = run(capsys, ["jobs", "--mine"])
    assert code == 0, err
    monkeypatch.setenv("RCM_LABEL", "")
    code, blank, err = run(capsys, ["jobs", "--mine"])
    assert code == 0, err
    assert blank == plain
    fake.route(
        "GET",
        "/jobs/5",
        {"id": 5, "state": "queued", "requester": {"name": "alice", "label": "z"}, "joiners": []},
    )
    fake.route("POST", "/jobs/5/cancel", {"job_id": 5, "state": "cancelled"})
    write_state(
        state_file,
        [
            {
                "server": fake.url,
                "job_id": 5,
                "submission_id": "sid-1",
                "cancel_token": "T1",
                "role": "cancel_job",
                "token_fingerprint": fingerprint(TOKEN),
            }
        ],
    )
    fake.requests.clear()
    code, out, err = run(capsys, ["cancel", "5"])
    assert code == 0, err
    assert stub_jobs_requests(fake) == [("POST", "/jobs/5/cancel")]


def write_one_state(state_file: Path, url: str, entries: list[tuple[str, dict]]) -> None:
    """`(비밀, 덧붙일 칸)` 차례로 같은 잡 #5 · 같은 지문의 항목을 쓴다."""
    write_state(
        state_file,
        [
            {
                "server": url,
                "job_id": job,
                "submission_id": f"sid-{i}",
                "cancel_token": tok,
                "role": "cancel_job" if i == 0 else "leave_submission",
                "token_fingerprint": fingerprint(TOKEN),
                **extra,
            }
            for i, (tok, extra) in enumerate(entries)
            for job in [extra.pop("job_id", 5)]
        ],
    )


@pytest.mark.parametrize("label", ["a", None])
def test_rq56_the_session_picks_the_unlabelled_old_entry_over_another_sessions(
    fake, capsys, monkeypatch, state_file, label
):
    fake.route(
        "GET",
        "/jobs/5",
        {"id": 5, "state": "queued", "requester": {"name": "alice", "label": "a"}, "joiners": []},
    )
    fake.route("POST", "/jobs/5/cancel", {"job_id": 5, "state": "cancelled"})
    write_one_state(state_file, fake.url, [("T1", {}), ("T2", {"session_label": "b"})])
    if label is None:
        monkeypatch.delenv("RCM_LABEL", raising=False)
    else:
        monkeypatch.setenv("RCM_LABEL", label)
    code, out, err = run(capsys, ["cancel", "5"])
    assert code == 0, err
    posts = [r.body for r in fake.requests if (r.method, r.path) == ("POST", "/jobs/5/cancel")]
    # `a`: 1.0.0 이 쓴 키 없는 항목이 다른 세션의 것을 이긴다. 라벨 없음: 오늘처럼 마지막 항목
    assert posts == [{"cancel_token": "T1" if label == "a" else "T2"}]


def test_rq53_a_retry_attempt_belongs_to_the_session_by_its_chain(
    fake, capsys, monkeypatch, state_file
):
    """재시도 #8(`chain_id = 7`)은 뿌리 #7 의 세션 기록으로 세션의 잡이다. 대역 서버가 사슬을 손으로
    쓴다 — 반복 프리셋의 진짜 사슬은 `test_e2e_retry_m5s.py` 의 몫이다."""
    attempt = stub_row(8, "alice", "x", state="queued", chain_id=7)
    fake.route(
        "GET",
        "/api/status",
        {"pools": [{"pool": "default", "queue": [attempt], "recent": []}]},
    )
    fake.route("GET", "/jobs/8", attempt)
    fake.route("POST", "/jobs/8/cancel", {"job_id": 8, "state": "cancelled"})
    write_one_state(state_file, fake.url, [("TROOT", {"session_label": "a", "job_id": 7})])
    monkeypatch.setenv("RCM_LABEL", "b")
    code, out, err = run(capsys, ["jobs", "--mine", "--json"])
    assert code == 0, err
    assert json.loads(out) == []  # 다른 세션의 사슬이다
    monkeypatch.setenv("RCM_LABEL", "a")
    code, out, err = run(capsys, ["jobs", "--mine", "--json"])
    assert code == 0, err
    assert [r["id"] for r in json.loads(out)] == [8]
    fake.requests.clear()
    code, out, err = run(capsys, ["cancel", "8"])
    assert code == 0, err
    assert "is not this session's" not in err
    posts = [r.body for r in fake.requests if (r.method, r.path) == ("POST", "/jobs/8/cancel")]
    assert posts == [{"cancel_token": "TROOT"}]


# ── RQ37 (a~e) — 주인 확인이 실패하면 아무것도 보내지 않는다 ────────────────


@pytest.mark.parametrize(
    ("case", "get_reply", "code_want"),
    [
        ("a", None, 3),
        ("b", (500, {"error": "boom"}), 3),
        ("c", (404, {"error": "not found"}), 2),
        ("d", (401, {"error": "bad token"}), 2),
        ("e", (403, {"error": "forbidden"}), 2),
    ],
)
def test_rq37_an_owner_check_that_fails_sends_nothing(
    fake, capsys, monkeypatch, case, get_reply, code_want
):
    monkeypatch.setenv("RCM_LABEL", "a")
    if get_reply is None:  # (a) 닫힌 포트
        monkeypatch.setenv("RCM_SERVER", f"http://127.0.0.1:{free_port()}")
    else:
        fake.route("GET", "/jobs/5", get_reply[1], status=get_reply[0])
    posted = (404, {"error": "not found"}) if case == "c" else (200, {"job_id": 5})
    fake.route("POST", "/jobs/5/cancel", posted[1], status=posted[0])
    code, out, err = run(capsys, ["cancel", "5"])
    assert code == code_want, err
    posts = fake.calls("POST", "/jobs/5/cancel")
    if case == "c":
        # 404 는 「잡이 없다」 — 오늘처럼 보낸다(기준 커밋에서도 초록인 칸)
        assert len(posts) >= 1
        assert "could not check who owns" not in err
    else:
        assert "could not check who owns job #5" in err, err
        assert "nothing was sent" in err, err
        assert posts == []
