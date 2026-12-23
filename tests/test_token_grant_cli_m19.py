"""M19 PR B — CLI 가 golive 출시 권한(grant)을 다룬다: `rcm token` · `rcm release golive` ·
`rcm check` · `rcm doctor`.

명세: docs/m19-workplan.md §4.5 · §4.7 · §4.8 · §7(PR 칸이 B 인 GL 행) · 결정 795 · 801 · 802 ·
803 · 806 · 811 · 814 · 829.

이름은 명세 §7 머리의 일반 낱말이다. `macbook` 은 `app` 의 grant 를 가진 client 토큰, `alice` 는
grant 가 없는 client 토큰, `boss` 는 admin 토큰이다. `app` 과 `other` 는 설정에 있는 저장소이고
`ghost` 는 설정에 없는 저장소다. 서버는 in-process 의 진짜 HTTP 서버(`GrantServer`)이고 `rcm token`
은 그 서버가 쓰는 DB 를 자기 연결(또는 자기 프로세스)로 연다 — 서버는 그 쓰기를 모른다(F20).
이 파일은 문서를 읽지 않는다(문서 잠금은 tests/test_docs_m19.py 의 PR B 절).
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
from datetime import timedelta
from pathlib import Path

import pytest

import remote_ci_monitor.cli as cli
from fake_rcm_http import FakeRcm
from home_isolation import isolated_home_env
from remote_ci_monitor.client import Client, ClientError
from remote_ci_monitor.config import parse_notify, parse_preset
from remote_ci_monitor.core.model import Requester, RetryPolicy, Source
from remote_ci_monitor.notify import Notifier
from test_cli_check_m14 import health, preset, row, status
from test_cli_m4 import run
from test_cli_release import cli_home, use  # noqa: F401 — 픽스처
from test_cli_release_golive import finish_on_wait, plan_files
from test_release_golive import BOTH_APPROVED, GOLIVE, GOLIVE_PLAN
from test_release_grant_m19 import (
    WITHDRAWN,
    GrantServer,
    golive_preset,
    repo_with_golive,
    url_hash,
)
from test_server_release_routes import NOW
from test_server_release_routes import remote as _remote
from test_server_release_versions import VersionServer

remote = _remote  # 픽스처를 이 모듈의 이름공간에

RCM = [sys.executable, "-m", "remote_ci_monitor.cli"]
SRC = Path(__file__).resolve().parents[1] / "src"
OTHER_URL = "https://git.example.invalid/team/other.git"
PLAIN_URL = "https://git.example.invalid/team/plain.git"
PRE_START = ("uploading", "queued", "scheduled")


# ── 서버 · 설정 · CLI ─────────────────────────────────────────────────────────


def write_server_toml(
    path: Path, data_dir: Path, app_url: str, *, app_golive: str = GOLIVE
) -> Path:
    """`rcm token --config` 가 읽을 server.toml — 서버의 설정과 같은 저장소 · golive 역할.

    `app` 은 `app_golive` 프리셋을 golive 역할로 둔다. `other` 는 자기 프리셋(`other-golive`),
    `plain` 은 릴리스 프로파일이 없다. 프리셋은 `rcm token` 이 보는 칸(이름 · 저장소)만 적는다."""
    path.write_text(
        f"""[server]
data_dir = "{data_dir}"

[[presets]]
name = "{GOLIVE}"
argv = ["true"]
source_modes = ["git_ref"]
repo = "app"

[[presets]]
name = "other-golive"
argv = ["true"]
source_modes = ["git_ref"]
repo = "other"

[[repos]]
name = "app"
url = "{app_url}"
[repos.release]
presets = {{ golive = "{app_golive}" }}

[[repos]]
name = "other"
url = "{OTHER_URL}"
[repos.release]
presets = {{ golive = "other-golive" }}

[[repos]]
name = "plain"
url = "{PLAIN_URL}"
""",
        encoding="utf-8",
    )
    return path


class CliGrantServer(GrantServer):
    """`GrantServer` 에 `alice`(grant 없는 client) · `other` 저장소와 server.toml 을 더한다."""

    finish_job = VersionServer.finish_job  # `finish_on_wait` 가 plan 잡을 워커처럼 끝낸다

    def __init__(self, tmp_path, remote, **overrides):
        super().__init__(tmp_path, remote, **overrides)
        self.tokens["alice"] = self.store.add_token("alice", now=NOW, kind="client")
        self.cfg.presets = (
            parse_preset(golive_preset("other-golive", "other")),
            *self.cfg.presets,
        )
        self.cfg.repos = (*self.cfg.repos, repo_with_golive("other", OTHER_URL, "other-golive"))
        self.toml = write_server_toml(tmp_path / "server.toml", self.cfg.data_dir, remote.url)

    def grants(self) -> list[tuple[str, str]]:
        rows = self.store._conn().execute(
            "SELECT token_name, repo FROM token_grants ORDER BY token_name, repo"
        )
        return [(r[0], r[1]) for r in rows]

    def tokens_table(self) -> list[tuple]:
        return [tuple(r) for r in self.store._conn().execute("SELECT * FROM tokens ORDER BY name")]

    def job(self, job_id: int) -> sqlite3.Row:
        return self.store._conn().execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()

    def golive_count(self) -> int:
        return len(self.store.list_jobs_by_preset([GOLIVE], 200))


@pytest.fixture
def cg(tmp_path: Path, remote, monkeypatch, cli_home):  # noqa: F811
    s = CliGrantServer(tmp_path / "srv", remote)
    try:
        s.open_gate(monkeypatch)
        use(monkeypatch, s)
        yield s
    finally:
        s.close()


def token(capsys, srv: CliGrantServer, *args: str) -> tuple[int, str, str]:
    """`rcm token --config <server.toml> …` — in-process, 자기 Store 연결로 DB 를 연다."""
    return run(capsys, ["token", "--config", str(srv.toml), *args])


def token_proc(srv: CliGrantServer, tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    """`rcm token --config <server.toml> …` — 다른 프로세스(GL6 · GL34)."""
    env = {**isolated_home_env(tmp_path), "PYTHONPATH": str(SRC), "PYTHONUNBUFFERED": "1"}
    return subprocess.run(
        [*RCM, "token", "--config", str(srv.toml), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def list_rows(capsys, srv: CliGrantServer) -> tuple[list[str], dict[str, str]]:
    """`rcm token list` → (머리 단어들, 이름 → 행 글자)."""
    code, out, err = token(capsys, srv, "list")
    assert code == 0, err
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return lines[0].split(), {ln.split()[0]: ln for ln in lines[1:]}


def grants_cell(row: str) -> str:
    """행의 마지막 칸 `grants` — `paired from` 은 「—」 한 단어이거나 `host @ addr` 다."""
    words = row.split()
    i = 5
    if words[i] != "—":  # `<host> @ <addr>` 이거나 `@ <addr>`
        i = words.index("@", i) + 2
    else:
        i += 1
    return " ".join(words[i:])


#: `rcm token list` 앞 네 열의 머리 — M19 이전(1c6278d6 의 cli.py)과 같은 자리 · 글자다
FIRST_FOUR_HEADER = f"{'name':<24} {'kind':<7} {'created':<11} {'revoked':<11} "


def assert_first_four_columns(capsys, srv: CliGrantServer, names: list[str]) -> None:
    """GL21 — 머리와 각 행의 앞 네 열(name · kind · created · revoked)이 지금의 자리와 글자
    그대로다. 칸 값은 DB 행에서 만든다(created 는 날짜, 폐기 안 된 토큰의 revoked 는 「—」)."""
    code, out, err = token(capsys, srv, "list")
    assert code == 0, err
    lines = out.splitlines()
    assert lines[0].startswith(FIRST_FOUR_HEADER), lines[0]
    by_name = {ln.split()[0]: ln for ln in lines[1:] if ln.strip()}
    for name in names:
        t = srv.store.token_row(name)
        assert t is not None and t.revoked_at is None, name
        want = f"{t.name:<24} {t.kind:<7} {t.created_at:%Y-%m-%d}  {'—':<11} "
        assert by_name[name].startswith(want), (by_name[name], want)


def assert_one_reason(code: int, out: str, err: str) -> None:
    assert code == 2, (code, out, err)
    assert "Traceback" not in err, err
    lines = [ln for ln in err.splitlines() if ln.strip()]
    assert len(lines) == 1 and lines[0].startswith("rcm: "), err


def booking(srv: CliGrantServer, who: str, build: str, *, at: dict | None = None) -> int:
    """`who` 가 `app` 의 `build` 출시를 건다(기본은 10분 뒤 예약)."""
    srv.plan_for(build, BOTH_APPROVED)
    status, body = srv.release(who, build_name=build, **(at or {"start_in_seconds": 600}))
    assert status in (201, 202), body
    return int(body["job_id"])


def auth(holder: str, repo: str, url: str, via: str = "grant") -> dict:
    return {"repo": repo, "url_sha256": url_hash(url), "via": via, "holder": holder}


def put_release(
    srv: CliGrantServer,
    requester: str,
    release_auth: dict | None,
    *,
    state: str = "scheduled",
    mode: str = "release",
    repo: str = "app",
    retry: RetryPolicy | None = None,
) -> int:
    """store 만으로 golive 잡 하나(GL11 · GL12) — 권한 출처를 적고 상태를 맞춘다."""
    src = Source(mode="git_ref", repo=repo, ref="main", sha="ab" * 20, base_sha="ab" * 20)
    inputs = {
        "build_name": f"1.0.{srv.golive_count() + 10}",
        "build_name_android": "",
        "confirm_build_number": "185" if mode == "release" else "",
        "mode": mode,
        "platform": "ios",
    }
    job = srv.store.create_job(
        preset=GOLIVE,
        inputs=inputs,
        key=GOLIVE,
        concurrency_group=None,
        source=src,
        requester=Requester(name=requester, label=f"store:{requester}"),
        timeout_seconds=600,
        join_key=None,
        now=NOW,
        state="scheduled" if state == "scheduled" else "queued",
        not_before=NOW + timedelta(hours=1) if state == "scheduled" else None,
        retry=retry,
    )
    conn = srv.store._conn()
    if release_auth is not None:
        conn.execute(
            "UPDATE jobs SET release_auth=? WHERE id=?", (json.dumps(release_auth), job.id)
        )
    if state == "running":
        conn.execute(
            "UPDATE jobs SET state='running', started_at=?, lane=1 WHERE id=?",
            (NOW.timestamp(), job.id),
        )
    elif state == "succeeded":
        conn.execute(
            "UPDATE jobs SET state='succeeded', started_at=?, finished_at=?, exit_code=0 "
            "WHERE id=?",
            (NOW.timestamp(), NOW.timestamp(), job.id),
        )
    return job.id


def states(srv: CliGrantServer, ids) -> dict[int, tuple[str, str | None]]:
    return {i: (srv.job(i)["state"], srv.job(i)["cancelled_by"]) for i in ids}


# ── rcm token add --release · list(GL21 · GL44) ──────────────────────────────


def test_gl21_add_with_release_makes_a_client_token_that_can_go_live_for_app(cg, capsys):
    code, out, err = token(capsys, cg, "add", "macbook3", "--release", "app")
    assert code == 0, err
    lines = out.splitlines()
    assert len(lines) == 1 and lines[0].strip(), out  # 비밀은 stdout 에 한 번
    secret = lines[0].strip()
    assert "created — shown once" in err and secret not in err
    assert ("macbook3", "app") in cg.grants()
    header, rows = list_rows(capsys, cg)
    assert header[:4] == ["name", "kind", "created", "revoked"]
    assert header[-1] == "grants", header
    row = rows["macbook3"]
    assert row.split()[1] == "client"
    assert grants_cell(row) == "release:app", row
    assert_first_four_columns(capsys, cg, ["macbook3", "boss"])
    status, me = cg.req("GET", "/api/whoami", token=secret)
    assert status == 200 and me["release"] == ["app"], me


def test_gl21_add_takes_release_more_than_once(cg, capsys):
    code, out, err = token(capsys, cg, "add", "macbook3", "--release", "app", "--release", "other")
    assert code == 0, err
    assert ("macbook3", "app") in cg.grants() and ("macbook3", "other") in cg.grants()
    _, rows = list_rows(capsys, cg)
    assert grants_cell(rows["macbook3"]) == "release:app, release:other", rows["macbook3"]


def test_gl21_add_says_what_it_can_go_live_for_and_counts_a_repeated_release_once(cg, capsys):
    """P3 3라운드 -b #2 — `add --release` 가 stderr 끝에 `it can go live for: <repos>` 를 찍고,
    되풀이한 `--release REPO` 는 한 번으로 친다(`dict.fromkeys`). 그 규칙을 빼면 줄이
    `app, app` 이 된다. 서로 다른 둘은 준 순서대로 쉼표로 잇는다."""
    code, out, err = token(capsys, cg, "add", "x6", "--release", "app", "--release", "app")
    assert code == 0, err
    said = [ln for ln in err.splitlines() if ln.startswith("it can go live for:")]
    assert said == ["it can go live for: app"], err
    assert cg.grants().count(("x6", "app")) == 1
    code, out, err = token(
        capsys, cg, "add", "x7", "--release", "other", "--release", "app", "--release", "other"
    )
    assert code == 0, err
    assert err.splitlines()[-1] == "it can go live for: other, app", err
    code, out, err = token(capsys, cg, "add", "x8")
    assert code == 0, err
    assert "it can go live for" not in err, err  # `--release` 없이는 그 줄이 없다


def test_gl21_list_marks_a_grant_whose_repo_is_gone_or_whose_url_changed(cg, capsys):
    cg.store.grant_release("macbook", "ghost", url_hash(PLAIN_URL), NOW)
    cg.store.grant_release("alice", "other", url_hash("https://old.example.invalid/o.git"), NOW)
    header, rows = list_rows(capsys, cg)
    assert grants_cell(rows["macbook"]) == "release:app, release:ghost (not configured)"
    assert grants_cell(rows["alice"]) == "release:other (url changed)"
    assert grants_cell(rows["boss"]) == "—"
    # 앞 네 열의 자리와 글자는 그대로(PI27)
    assert rows["boss"].split()[1] == "admin" and rows["boss"].split()[3] == "—"
    assert_first_four_columns(capsys, cg, ["macbook", "alice", "boss"])


def test_gl21_list_without_a_config_file_puts_no_mark_on_a_grant(cg, capsys):
    """P3 2라운드 -a #1 — `--data-dir` 만 주고 설정 파일을 찾지 못한 `list` 는 읽지 않은
    서버 설정에 대해 단정하지 않는다. `(not configured)` 도 `(url changed)` 도 없이
    `release:<repo>` 만 보인다."""
    cg.store.grant_release("macbook", "ghost", url_hash(PLAIN_URL), NOW)
    cg.store.grant_release("alice", "other", url_hash("https://old.example.invalid/o.git"), NOW)
    code, out, err = run(capsys, ["token", "--data-dir", str(cg.cfg.data_dir), "list"])
    assert code == 0, err
    lines = [ln for ln in out.splitlines() if ln.strip()]
    assert lines[0].split()[-1] == "grants", lines[0]
    rows = {ln.split()[0]: ln for ln in lines[1:]}
    assert grants_cell(rows["macbook"]) == "release:app, release:ghost", rows["macbook"]
    assert grants_cell(rows["alice"]) == "release:other", rows["alice"]
    assert grants_cell(rows["boss"]) == "—", rows["boss"]


def test_gl44_list_on_a_v28_database_writes_nothing(cg, capsys):
    db = cg.cfg.data_dir / "rcm.sqlite3"

    def dump() -> list[str]:
        con = sqlite3.connect(db)
        try:
            return list(con.iterdump())
        finally:
            con.close()

    before = dump()
    header, _rows = list_rows(capsys, cg)
    assert header[-1] == "grants"
    assert dump() == before


# ── rcm token grant · revoke-grant: 거절과 가장자리(GL22 · GL23) ──────────────


def test_gl22_refusals_are_one_line_and_exit_2_and_change_nothing(cg, capsys):
    parent_sha = cg.store.token_row("macbook").sha256
    cg.store.add_browser_token("macbook-web", "client", None, "macbook", NOW, parent_sha=parent_sha)
    token(capsys, cg, "add", "gone")
    assert token(capsys, cg, "revoke", "gone")[0] == 0
    tokens, grants = cg.tokens_table(), cg.grants()
    cases = {
        "no such token": (["grant", "nobody", "release", "--repo", "app"], "nobody"),
        "revoked": (["grant", "gone", "release", "--repo", "app"], "gone"),
        "browser": (["grant", "macbook-web", "release", "--repo", "app"], "macbook"),
        "add admin": (["add", "x1", "--release", "app", "--admin"], "--release"),
        "add worker": (["add", "x2", "--release", "app", "--worker"], "--release"),
        "no grant": (["revoke-grant", "alice", "release", "--repo", "app"], "alice"),
    }
    for what, (argv, word) in cases.items():
        code, out, err = token(capsys, cg, *argv)
        assert_one_reason(code, out, err)
        assert word in err, (what, err)
        assert out == "", (what, out)
    assert cg.tokens_table() == tokens
    assert cg.grants() == grants


def test_gl22_a_browser_token_refusal_names_its_parent(cg, capsys):
    parent_sha = cg.store.token_row("macbook").sha256
    cg.store.add_browser_token("macbook-web", "client", None, "macbook", NOW, parent_sha=parent_sha)
    code, out, err = token(capsys, cg, "grant", "macbook-web", "release", "--repo", "app")
    assert_one_reason(code, out, err)
    assert "'macbook'" in err and "browser" in err, err


def test_gl22_refusals_say_what_to_do_next(cg, capsys):
    """GL22 — 거절은 한 줄 · 종료 2 그대로이고, 다음에 할 일을 말한다. 브라우저 토큰의 명령 예에는
    자리표시가 아니라 진짜 부모 이름이 들어가고, 없는 토큰 · 폐기된 토큰은 `rcm token list` 를
    가리킨다."""
    parent_sha = cg.store.token_row("macbook").sha256
    cg.store.add_browser_token("macbook-web", "client", None, "macbook", NOW, parent_sha=parent_sha)
    token(capsys, cg, "add", "gone")
    assert token(capsys, cg, "revoke", "gone")[0] == 0
    code, out, err = token(capsys, cg, "grant", "macbook-web", "release", "--repo", "app")
    assert_one_reason(code, out, err)
    assert "(rcm token grant macbook release --repo app)" in err, err
    assert "<parent>" not in err, err
    for name in ("nobody", "gone"):
        code, out, err = token(capsys, cg, "grant", name, "release", "--repo", "app")
        assert_one_reason(code, out, err)
        assert f"'{name}'" in err and "see rcm token list" in err, (name, err)


def test_grant_without_repo_or_with_another_right_is_an_argparse_error(cg, capsys):
    """argparse 의 두 갈래 — `--repo` 가 없을 때와 권리 낱말이 `release` 가 아닐 때. 지금 동작
    그대로(종료 2, usage 와 이유, Traceback 없음)를 잠근다. 아무것도 쓰지 않는다."""
    grants = cg.grants()
    for argv, word in (
        (["grant", "alice", "release"], "--repo"),
        (["grant", "alice", "deploy", "--repo", "app"], "invalid choice"),
        (["revoke-grant", "macbook", "release"], "--repo"),
        (["revoke-grant", "macbook", "deploy", "--repo", "app"], "invalid choice"),
    ):
        code, out, err = token(capsys, cg, *argv)
        assert code == 2, (argv, code, out, err)
        assert "Traceback" not in err and out == "", (argv, err)
        assert word in err, (argv, err)
    assert cg.grants() == grants


def test_the_release_option_help_names_no_milestone(capsys):
    code, out, err = run(capsys, ["token", "add", "--help"])
    assert code == 0, err
    assert "--release REPO" in out, out
    assert "client token that may also go live for REPO (repeatable)" in " ".join(out.split())
    assert "M19" not in out, out


def test_the_revoke_grant_help_says_which_jobs_it_cancels(capsys):
    """P3 2라운드 -a #2 · -b #1 · -b #7 — `revoke-grant` 의 help 가 혼자 읽혀도 뜻이 통하고,
    그 저장소에서 그 grant 로 건 시작 전 출시 잡만 취소한다고 말한다(GL11 이 그 범위를 잠근다).
    「그 토큰의 시작 전 출시 잡 모두」는 `revoke` 의 help 에만 남는다."""
    code, out, err = run(capsys, ["token", "--help"])
    assert code == 0, err
    text = " ".join(out.split())
    assert (
        "revoke-grant take back a token's release grant for one repository and cancel the "
        "go-live jobs booked with that grant there that have not started"
    ) in text, text
    assert "withdraw that right" not in text, text
    assert "revoke revoke a token and cancel its go-live jobs that have not started" in text


def test_gl22_add_with_release_that_fails_leaves_no_token(cg, capsys):
    for argv in (["add", "x3", "--release", "ghost"], ["add", "x4", "--release", "plain"]):
        code, out, err = token(capsys, cg, *argv)
        assert_one_reason(code, out, err)
        assert out == ""
    names = {r[0] for r in cg.tokens_table()}
    assert "x3" not in names and "x4" not in names


def test_grant_and_add_release_without_a_config_file_say_no_config_was_read(cg, capsys):
    """P3 3라운드 -b #3 — `--data-dir` 만 주고 설정 파일을 찾지 못한 `grant` · `add --release` 는
    읽지 않은 설정에 대해 「그 저장소가 없다」고 말하지 않는다. 서버 설정 파일을 찾지 못했다는
    것과 `--config` 를 말하는 한 줄, 종료 2 다. `list` 의 같은 경우(`_grant_cells`)와 맞춘다."""
    tokens, grants = cg.tokens_table(), cg.grants()
    data_dir = str(cg.cfg.data_dir)
    for argv in (
        ["grant", "alice", "release", "--repo", "app"],
        ["add", "x5", "--release", "app"],
    ):
        code, out, err = run(capsys, ["token", "--data-dir", data_dir, *argv])
        assert_one_reason(code, out, err)
        assert out == "", (argv, out)
        assert err.strip() == "rcm: " + NO_CONFIG_LINE.format(repo="app"), (argv, err)
    assert cg.tokens_table() == tokens and cg.grants() == grants


#: 설정 파일 없이 돈 `grant` · `add --release` 의 거절 줄(`rcm: ` 뒤)
NO_CONFIG_LINE = (
    "no server config file found, so repository '{repo}' cannot be checked — "
    "give it with rcm token --config PATH"
)


def test_gl23_c_a_repository_missing_from_a_read_config_keeps_its_refusal_word_for_word(cg, capsys):
    """P6 6차 3 — 설정 파일을 읽었고 그 저장소가 없을 때의 거절은 옛 글자 그대로다. 위의 설정
    없음 갈래(`NO_CONFIG_LINE`)가 이쪽으로 번지면 이 시험이 빨개진다."""
    tokens, grants = cg.tokens_table(), cg.grants()
    for argv in (
        ["grant", "alice", "release", "--repo", "ghost"],
        ["add", "x6", "--release", "ghost"],
    ):
        code, out, err = token(capsys, cg, *argv)
        assert_one_reason(code, out, err)
        assert out == "", (argv, out)
        assert err.strip() == "rcm: no repository named 'ghost' in the server config", (argv, err)
    assert cg.tokens_table() == tokens and cg.grants() == grants


def test_gl22_grant_is_refused_during_a_handover(cg, capsys):
    from remote_ci_monitor.handover import marker_path

    tokens, grants = cg.tokens_table(), cg.grants()
    marker = marker_path(cg.cfg.data_dir)
    marker.write_text("{}")
    try:
        for argv in (
            ["grant", "alice", "release", "--repo", "app"],
            ["revoke-grant", "macbook", "release", "--repo", "app"],
        ):
            code, out, err = token(capsys, cg, *argv)
            assert_one_reason(code, out, err)
            assert "handed the coordinator over" in err
    finally:
        marker.unlink()
    assert cg.tokens_table() == tokens and cg.grants() == grants


@pytest.mark.slow  # Store 의 SQLite busy timeout(5초, store.py `_conn`)을 실제로 기다린다
def test_gl22_grant_while_another_process_holds_the_write_lock(cg, capsys):
    db = cg.cfg.data_dir / "rcm.sqlite3"
    tokens, grants = cg.tokens_table(), cg.grants()
    other = sqlite3.connect(db, timeout=0, isolation_level=None)
    try:
        other.execute("BEGIN IMMEDIATE")
        code, out, err = token(capsys, cg, "grant", "alice", "release", "--repo", "app")
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert_one_reason(code, out, err)
    assert "database is locked" in err
    assert ("alice", "app") not in cg.grants()
    assert cg.tokens_table() == tokens and cg.grants() == grants  # 토큰 표도 grant 표도 그대로


def test_gl23_a_b_c_admin_worker_and_unusable_repositories_are_refused(cg, capsys):
    # `app` 의 golive 역할이 `other` 의 프리셋을 가리키는 설정(결정 808)
    crossed = write_server_toml(
        cg.toml.with_name("crossed.toml"), cg.cfg.data_dir, cg.url, app_golive="other-golive"
    )
    tokens, grants = cg.tokens_table(), cg.grants()
    cases = [
        (cg.toml, ["grant", "boss", "release", "--repo", "app"], "can already go live"),
        (cg.toml, ["grant", "build-01", "release", "--repo", "app"], "worker"),
        (cg.toml, ["grant", "alice", "release", "--repo", "ghost"], "ghost"),
        (cg.toml, ["grant", "alice", "release", "--repo", "plain"], "golive"),
        (crossed, ["grant", "alice", "release", "--repo", "app"], "another repository"),
    ]
    for config, argv, word in cases:
        code, out, err = run(capsys, ["token", "--config", str(config), *argv])
        assert_one_reason(code, out, err)
        assert word in err, (argv, err)
    assert cg.tokens_table() == tokens and cg.grants() == grants


def test_gl23_d_the_same_grant_twice_is_0_and_listed_once(cg, capsys):
    code, out, err = token(capsys, cg, "grant", "alice", "release", "--repo", "app")
    assert code == 0, err
    assert "granted" in err and "alice" in err
    code, out, err = token(capsys, cg, "grant", "alice", "release", "--repo", "app")
    assert code == 0, err
    assert "already granted" in err
    _, rows = list_rows(capsys, cg)
    assert grants_cell(rows["alice"]) == "release:app"
    assert cg.grants().count(("alice", "app")) == 1


#: 서버가 아직 읽지 않은, 디스크의 설정에만 적힌 `app` 의 새 url(GAP 1)
DRIFTED_URL = "https://git.example.invalid/team/app-moved.git"
#: `already granted` · `granted … again` 뒤에 붙는 한 줄 — 설정을 바꿨는데 서버가 여전히
#: 거절하면 서버가 다시 읽지 않은 것이다. 원인을 단정하지 않고 조건 둘을 문장에 둔다(P6 6차 2)
RELOAD_LINE = (
    "if you changed the config and the server still refuses a release for this token, "
    "the server has not re-read it: run rcm reload on the server"
)


def test_gap1_already_granted_after_an_unreloaded_url_change_says_to_reload(cg, capsys):
    """GAP 1 (P5, config drift between CLI and server) — 디스크의 `[[repos]].url` 만 바꾸고
    `rcm reload` 를 하지 않았다. CLI 는 새 url 로 grant 를 넣지만 서버는 읽어 둔 옛 url 로 견줘
    403 을 준다. 다시 돌리면 `already granted` 인데 그 줄만으로는 안내가 제자리를 돈다. 그래서
    `already granted` 로 끝날 때 reload 를 말하는 한 줄을 덧붙인다(`renewed` 도 같다, 아래 GL23
    (d) 시험). 처음 주는 `granted` 줄은 그대로 한 줄이다."""
    drifted = write_server_toml(cg.toml.with_name("drifted.toml"), cg.cfg.data_dir, DRIFTED_URL)
    argv = ["token", "--config", str(drifted), "grant", "alice", "release", "--repo", "app"]
    code, out, err = run(capsys, argv)
    assert code == 0, err
    assert [ln for ln in err.splitlines() if ln.strip()] == [
        "token 'alice' granted release for app"
    ], err
    cg.plan_for("1.0.1", BOTH_APPROVED)
    status, body = cg.release("alice")
    assert (status, body.get("code")) == (403, "release_grant_required"), body
    code, out, err = run(capsys, argv)
    assert code == 0, err
    assert out == "", out
    assert [ln for ln in err.splitlines() if ln.strip()] == [
        "token 'alice' already granted release for app",
        RELOAD_LINE,
    ], err


def test_gl23_d_a_grant_for_an_old_url_is_renewed(cg, capsys):
    cg.store.grant_release("alice", "app", url_hash("https://old.example.invalid/a.git"), NOW)
    assert cg.release("alice")[0] == 403
    code, out, err = token(capsys, cg, "grant", "alice", "release", "--repo", "app")
    assert code == 0, err
    _, rows = list_rows(capsys, cg)
    assert grants_cell(rows["alice"]) == "release:app"


def test_gl23_d_a_renewed_grant_also_says_to_reload(cg, capsys):
    """P6 6차 2 — 같은 저장소의 권한이 다른 url 해시로 이미 있었다(`renewed`). 설정의 url 이
    바뀐 뒤이므로 서버가 그 설정을 다시 읽지 않았으면 새 grant 도 거절된다. `already` 처럼
    `granted … again` 줄 뒤에 reload 줄을 하나 더 찍고 종료 0 이다. stdout 은 비어 있다."""
    cg.store.grant_release("alice", "app", url_hash("https://old.example.invalid/a.git"), NOW)
    code, out, err = token(capsys, cg, "grant", "alice", "release", "--repo", "app")
    assert code == 0, err
    assert out == "", out
    assert [ln for ln in err.splitlines() if ln.strip()] == [
        "token 'alice' granted release for app again (its url changed since the last grant)",
        RELOAD_LINE,
    ], err


def pair_client(srv: CliGrantServer, name: str, *, replace: bool = False) -> str:
    secret = srv.store.add_paired_token(
        name,
        kind="client",
        pool=None,
        pair_id=os.urandom(8).hex(),
        paired_host=name,
        paired_addr="192.0.2.5",
        now=NOW,
        replace=replace,
    )
    srv.tokens[name] = secret
    return secret


def test_gl23_e_a_token_revived_by_replace_has_no_grant(cg, capsys):
    """GL23 (e) — 사람이 밟는 순서(grant → `rcm token revoke` → 교체로 되살림)다. 폐기가 이미
    grant 를 지우므로(GL12) 이 시험은 「되살린 토큰에 grant 가 다시 생기지 않는다」만 본다. 교체
    자체가 grant 를 지우는 것은 (f) 와 아래의 짝짓기 라우트 시험들이 본다."""
    pair_client(cg, "laptop")
    assert token(capsys, cg, "grant", "laptop", "release", "--repo", "app")[0] == 0
    assert token(capsys, cg, "revoke", "laptop")[0] == 0
    pair_client(cg, "laptop", replace=True)
    assert [g for g in cg.grants() if g[0] == "laptop"] == []
    _, rows = list_rows(capsys, cg)
    assert grants_cell(rows["laptop"]) == "—"
    cg.plan_for("1.0.1")
    assert (cg.release("laptop")[0], cg.release("laptop")[1].get("code")) == (
        403,
        "release_grant_required",
    )


def test_gl23_f_replacing_a_live_paired_token_drops_its_grant_and_cancels_its_booking(cg, capsys):
    pair_client(cg, "laptop")
    assert token(capsys, cg, "grant", "laptop", "release", "--repo", "app")[0] == 0
    booked = booking(cg, "laptop", "1.0.1")
    pair_client(cg, "laptop", replace=True)
    assert [g for g in cg.grants() if g[0] == "laptop"] == []
    assert states(cg, [booked])[booked] == ("cancelled", WITHDRAWN)
    cg.plan_for("1.0.2", BOTH_APPROVED)
    status, body = cg.release("laptop", build_name="1.0.2")
    assert (status, body.get("code")) == (403, "release_grant_required")


#: 짝짓기 창을 열 수 있게 하는 자리 표시 주소(루프백 bind 는 `public_url` 이 있어야 창을 연다)
PAIR_PUBLIC = "http://pair.example.invalid:8790"


def pair_by_route(srv: CliGrantServer, name: str, *, replace: bool = False) -> str:
    """`rcm pair [--replace]` 가 지나는 서버 라우트 그대로 — admin 이 `POST /pair` 로 client 창을
    열고, 기기 쪽이 코드 키 증명으로 `POST /pair/exchange` 를 보낸다. 받은 토큰 값을 돌려준다."""
    from remote_ci_monitor.core import pairing as cp

    srv.cfg.server.public_url = PAIR_PUBLIC
    status, doc = srv.req(
        "POST",
        "/pair",
        token="admin",
        json_body={"kind": "client", "name": name, "replace": replace},
    )
    assert status == 201, (status, doc)
    code_key = cp.pair_code_key(cp.normalize_pair_code(doc["code"]))
    nonce = os.urandom(32).hex()
    body = {
        "v": 1,
        "kind": "client",
        "host_name": name,
        "worker_nonce": nonce,
        "proof": cp.exchange_proof(code_key, "client", name, nonce),
    }
    status, out = srv.req("POST", "/pair/exchange", json_body=body)
    assert status == 200, (status, out)
    assert out["name"] == name and out["kind"] == "client"
    srv.tokens[name] = out["token"]
    return out["token"]


def test_gl23_e_replace_through_the_pair_route_clears_a_grant_a_revoked_row_still_held(cg, capsys):
    """GL23 (e) — 짝짓기 라우트로 폐기된 토큰을 되살린다. 폐기를 `rcm token revoke` 가 아니라
    행의 `revoked_at` 만으로 해서 grant 행이 남은 채로 둔다(폐기의 grant 지우기를 건너뛴다).
    그래서 교체가 grant 를 지우지 않으면 이 시험이 빨개진다."""
    pair_by_route(cg, "laptop")
    assert token(capsys, cg, "grant", "laptop", "release", "--repo", "app")[0] == 0
    cg.store._conn().execute(
        "UPDATE tokens SET revoked_at=? WHERE name='laptop'", (NOW.timestamp(),)
    )
    assert ("laptop", "app") in cg.grants()  # 폐기된 행이 아직 grant 를 가진다
    pair_by_route(cg, "laptop", replace=True)
    assert [g for g in cg.grants() if g[0] == "laptop"] == []
    _, rows = list_rows(capsys, cg)
    assert grants_cell(rows["laptop"]) == "—"
    cg.plan_for("1.0.1", BOTH_APPROVED)
    status, body = cg.release("laptop", build_name="1.0.1")
    assert (status, body.get("code")) == (403, "release_grant_required"), body


def test_gl23_f_replace_through_the_pair_route_drops_the_grant_and_cancels_the_booking(cg, capsys):
    """GL23 (f) — 폐기를 거치지 않는다. grant 와 `app` 출시 예약을 가진 채 살아 있는 짝 토큰을
    `rcm pair --replace` 의 라우트로 교체한다."""
    pair_by_route(cg, "laptop")
    assert token(capsys, cg, "grant", "laptop", "release", "--repo", "app")[0] == 0
    booked = booking(cg, "laptop", "1.0.1")
    assert states(cg, [booked])[booked] == ("scheduled", None)
    pair_by_route(cg, "laptop", replace=True)
    assert [g for g in cg.grants() if g[0] == "laptop"] == []
    assert states(cg, [booked])[booked] == ("cancelled", WITHDRAWN)
    cg.plan_for("1.0.2", BOTH_APPROVED)
    status, body = cg.release("laptop", build_name="1.0.2")
    assert (status, body.get("code")) == (403, "release_grant_required"), body


# ── 거두기 · 폐기의 훑기와 그 출력(GL6 · GL10 · GL11 · GL12) ──────────────────


def test_gl6_another_process_grants_and_withdraws_while_the_server_runs(cg, tmp_path):
    secret = cg.tokens["alice"]
    cg.plan_for("1.0.1", BOTH_APPROVED)
    assert (cg.release("alice")[0], cg.release("alice")[1].get("code")) == (
        403,
        "release_grant_required",
    )
    done = token_proc(cg, tmp_path, "grant", "alice", "release", "--repo", "app")
    assert done.returncode == 0, done.stderr
    status, body = cg.release("alice")
    assert status == 202, body
    done = token_proc(cg, tmp_path, "revoke-grant", "alice", "release", "--repo", "app")
    assert done.returncode == 0, done.stderr
    assert f"#{body['job_id']}" in done.stderr  # 걸린 출시가 시작 전이라 취소됐다
    before = cg.golive_count()
    status, body = cg.release("alice")
    assert (status, body.get("code")) == (403, "release_grant_required")
    assert cg.golive_count() == before
    assert cg.tokens["alice"] == secret  # 같은 토큰 값 — 재시작 · reload 없이


def test_gl10_withdrawing_cancels_every_go_live_job_that_has_not_started(cg, capsys, monkeypatch):
    later = booking(cg, "macbook", "1.0.1")
    now_job = booking(cg, "macbook", "1.0.2", at={})
    # 75 뒤에 기다리는 다음 시도 — 반복 정책이 있는 출시가 75 로 끝났다
    first = put_release(
        cg,
        "macbook",
        auth("macbook", "app", cg.url),
        state="running",
        retry=RetryPolicy(on_exit=75, interval_seconds=600, max_attempts=3),
    )
    assert cg.store.finish(first, "retried", now=NOW + timedelta(minutes=2), exit_code=75)
    waiting = cg.store.get_job(first).retried_as
    assert waiting is not None and cg.job(waiting)["state"] == "scheduled"
    code, out, err = token(capsys, cg, "revoke-grant", "macbook", "release", "--repo", "app")
    assert code == 0, err
    for job_id in (later, now_job, waiting):
        assert states(cg, [job_id])[job_id] == ("cancelled", WITHDRAWN), job_id
    assert f"cancelled go-live job(s) #{later} #{now_job} #{waiting} (not started)" in err, err
    expired, promoted = cg.app.tick_schedule(NOW + timedelta(hours=2))
    assert not {later, now_job, waiting} & set(promoted)
    for job_id in (later, now_job, waiting):
        assert cg.job(job_id)["state"] == "cancelled"
    use(monkeypatch, cg, "macbook")
    for job_id in (later, now_job, waiting):  # 셋 모두(예약 · 대기 · 75 뒤의 다음 시도)
        code, out, err = run(capsys, ["wait", "--job", str(job_id), "--timeout", "0"])
        assert code == 2, (job_id, out, err)


def test_gl11_withdrawing_leaves_running_plan_other_repo_and_other_holders_alone(cg, capsys):
    cg.store.grant_release("macbook", "other", url_hash(OTHER_URL), NOW)
    cg.tokens["macbook2"] = cg.store.add_token("macbook2", now=NOW, kind="client")
    cg.store.grant_release("macbook2", "app", url_hash(cg.url), NOW)
    running = put_release(cg, "macbook", auth("macbook", "app", cg.url), state="running")
    plan = put_release(cg, "macbook", None, mode="plan")
    other = put_release(cg, "macbook", auth("macbook", "other", OTHER_URL), repo="other")
    by_boss = put_release(cg, "boss", auth("boss", "app", cg.url, via="admin"))
    by_mac2 = put_release(cg, "macbook2", auth("macbook2", "app", cg.url))
    done = put_release(cg, "macbook", auth("macbook", "app", cg.url), state="succeeded")
    ids = [running, plan, other, by_boss, by_mac2, done]
    before = states(cg, ids)
    code, out, err = token(capsys, cg, "revoke-grant", "macbook", "release", "--repo", "app")
    assert code == 0, err
    assert states(cg, ids) == before
    assert cg.job(running)["state"] == "running"  # cancelling 도 되지 않는다
    assert f"still running: #{running} — rcm cancel {running} stops it" in err, err
    assert "cancelled go-live job(s)" not in err


def test_gl12_revoking_a_granted_client_cancels_its_bookings_and_drops_its_grants(cg, capsys):
    mine = booking(cg, "macbook", "1.0.1")
    plan = put_release(cg, "macbook", None, mode="plan")
    by_boss = put_release(cg, "boss", auth("boss", "app", cg.url, via="admin"))
    code, out, err = token(capsys, cg, "revoke", "macbook")
    assert code == 0, err
    assert "token 'macbook' revoked" in err
    assert f"cancelled go-live job(s) #{mine} (not started)" in err, err
    assert states(cg, [mine])[mine] == ("cancelled", WITHDRAWN)
    assert [g for g in cg.grants() if g[0] == "macbook"] == []
    assert states(cg, [plan, by_boss]) == {
        plan: ("scheduled", None),
        by_boss: ("scheduled", None),
    }


def test_gl12_revoking_an_admin_cancels_its_bookings_and_its_browsers(cg, capsys):
    parent_sha = cg.store.token_row("boss").sha256
    secret, _ = cg.store.add_browser_token(
        "boss-web", "admin", None, "boss", NOW, parent_sha=parent_sha
    )
    cg.tokens["boss-web"] = secret
    own = booking(cg, "boss", "1.0.1")
    from_browser = booking(cg, "boss-web", "1.0.2")
    mine = booking(cg, "macbook", "1.0.3")
    code, out, err = token(capsys, cg, "revoke", "boss")
    assert code == 0, err
    assert f"cancelled go-live job(s) #{own} #{from_browser} (not started)" in err, err
    assert states(cg, [own, from_browser]) == {
        own: ("cancelled", WITHDRAWN),
        from_browser: ("cancelled", WITHDRAWN),
    }
    assert states(cg, [mine])[mine] == ("scheduled", None)


def test_gap3_revoke_grant_takes_back_a_grant_for_a_repository_gone_from_the_config(cg, capsys):
    """GAP 3 (P5, 결정 795) — 권한 행은 있고 설정에는 없는 저장소(`ghost`)의 grant 도 거둘 수
    있다. `revoke-grant` 는 설정을 보지 않고 행을 지우며, 그 grant 로 건 시작 전 출시 잡을
    취소한다. `revoke-grant` 에 설정 검사를 넣으면 이 시험이 빨개진다."""
    cg.store.grant_release("macbook", "ghost", url_hash(PLAIN_URL), NOW)
    booked = put_release(cg, "macbook", auth("macbook", "ghost", PLAIN_URL), repo="ghost")
    _, rows = list_rows(capsys, cg)
    assert grants_cell(rows["macbook"]) == "release:app, release:ghost (not configured)"
    code, out, err = token(capsys, cg, "revoke-grant", "macbook", "release", "--repo", "ghost")
    assert code == 0, err
    assert out == "", out
    assert [ln for ln in err.splitlines() if ln.strip()] == [
        "release grant for ghost withdrawn from token 'macbook'",
        f"cancelled go-live job(s) #{booked} (not started)",
    ], err
    assert states(cg, [booked])[booked] == ("cancelled", WITHDRAWN)
    assert [g for g in cg.grants() if g[0] == "macbook"] == [("macbook", "app")]
    _, rows = list_rows(capsys, cg)
    assert grants_cell(rows["macbook"]) == "release:app", rows["macbook"]


def test_revoking_a_token_without_go_live_jobs_prints_only_the_revoked_line(cg, capsys):
    code, out, err = token(capsys, cg, "revoke", "alice")
    assert code == 0, err
    assert [ln for ln in err.splitlines() if ln.strip()] == ["token 'alice' revoked"]


# ── rcm release golive: 미리 알기와 거절 힌트(GL16 · GL17 · GL19 · GL37) ─────────────

PLAN_ARGV = ["release", "golive", "app", "--build-name", "1.0.1", "--platform", "ios", "--plan"]
RELEASE_ARGV = [
    "release",
    "golive",
    "app",
    "--build-name",
    "1.0.1",
    "--confirm-build-number",
    "185",
]
GRANT_LINE = (
    "this token cannot go live: {name} has no release grant for app — "
    "on the server: rcm token grant {name} release --repo app"
)
ROLE_LINE = (
    "this server cannot go live for app: its golive role names a preset of another repository "
    "— fix the release profile on the server"
)
FRESH = {**BOTH_APPROVED, "measured_at": NOW.isoformat().replace("+00:00", "Z")}


def plan_run(capsys, monkeypatch, srv, *extra: str) -> tuple[int, str, str]:
    finish_on_wait(monkeypatch, srv, plan_files(FRESH))
    return run(capsys, [*PLAN_ARGV, *extra])


def said(out: str, start: str) -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith(start)]


def test_gl16_the_plan_says_whether_this_token_can_go_live(cg, monkeypatch, capsys):
    want = {
        "macbook": (True, None),
        "alice": (False, "release_grant_required"),
        "boss": (True, None),
    }
    for who, (can, why) in want.items():
        use(monkeypatch, cg, who)
        code, out, err = plan_run(capsys, monkeypatch, cg, "--json")
        assert code == 0, (who, err)
        doc = json.loads(out)
        assert {"job_id", "state", "plan"} <= set(doc), doc
        assert doc["state"] == "succeeded" and doc["plan"]["doc"]["plan_verdict"] == "ok"
        assert (doc.get("can_release", "absent"), doc.get("can_release_why", "absent")) == (
            can,
            why,
        ), who
        code, out, err = plan_run(capsys, monkeypatch, cg)
        assert code == 0, (who, err)
        assert "cannot go live" not in err, (who, err)  # 그 줄은 stdout 에만 있다
        if who == "alice":
            assert said(out, "this token cannot go live") == [GRANT_LINE.format(name="alice")]
            assert said(out, "next:") == []
        else:
            assert said(out, "this token cannot go live") == [], out
            assert len(said(out, "next:")) == 1, out


def test_gl16_a_failed_plan_job_gives_its_own_exit_code_to_every_token(cg, monkeypatch, capsys):
    """GL16 — 「종료 코드는 셋 모두 plan 잡의 코드다」를 실패한 plan 잡(종료 3)으로 본다. 권한
    없는 `alice` 의 줄이 붙어도 코드는 plan 잡의 것 그대로이고, `can_release` 는 `--json` 에
    그대로 실린다."""
    want = {"macbook": True, "alice": False, "boss": True}
    for who, can in want.items():
        use(monkeypatch, cg, who)
        finish_on_wait(monkeypatch, cg, plan_files(FRESH), code=3)
        code, out, err = run(capsys, [*PLAN_ARGV, "--json"])
        assert code == 3, (who, out, err)
        doc = json.loads(out)
        assert doc["state"] == "failed" and doc.get("can_release") is can, (who, doc)
        finish_on_wait(monkeypatch, cg, plan_files(FRESH), code=3)
        code, out, err = run(capsys, PLAN_ARGV)
        assert code == 3, (who, out, err)
        assert "cannot go live" not in err, (who, err)
        lines = said(out, "this token cannot go live")
        assert lines == ([GRANT_LINE.format(name="alice")] if who == "alice" else []), (who, out)


def test_gl16_a_golive_role_of_another_repository_is_said_without_a_grant_hint(
    cg, monkeypatch, capsys
):
    cg.cfg.repos = (
        repo_with_golive("app", cg.url, "other-golive"),
        repo_with_golive("other", cg.url, "other-golive"),
    )
    for who in ("boss", "macbook"):
        use(monkeypatch, cg, who)
        code, out, err = plan_run(capsys, monkeypatch, cg, "--json")
        assert code == 0, err
        doc = json.loads(out)
        assert (doc.get("can_release"), doc.get("can_release_why")) == (
            False,
            "role_not_configured",
        )
        code, out, err = plan_run(capsys, monkeypatch, cg)
        assert code == 0, err
        assert said(out, "this server cannot go live") == [ROLE_LINE], out
        assert "cannot go live" not in err, err  # 그 줄은 stdout 에만 있다
        assert "rcm token grant" not in out and said(out, "next:") == []


def test_gl16_the_token_name_falls_back_when_whoami_fails(cg, monkeypatch, capsys):
    use(monkeypatch, cg, "alice")

    def refused(self):
        raise ClientError(503, "whoami is down")

    monkeypatch.setattr(Client, "whoami", refused)
    code, out, err = plan_run(capsys, monkeypatch, cg)
    assert code == 0, err
    # 주어는 `this token` 이고, 명령 예의 이름 자리는 복사해 고칠 자리표시 `<token>` 이다 —
    # `rcm token grant this token release …` 는 그대로 쳐서 쓸 수 없는 명령이다
    assert said(out, "this token cannot go live") == [
        "this token cannot go live: this token has no release grant for app — "
        "on the server: rcm token grant <token> release --repo app"
    ]


@pytest.fixture
def old(monkeypatch, tmp_path):
    """옛 서버 — whoami 에 `release` 가 없고 plan 답에 `can_release` 가 없다(GL17 · GL37)."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path)
    for var in ("XDG_CONFIG_HOME", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG", "RCM_LABEL"):
        monkeypatch.delenv(var, raising=False)
    f = FakeRcm()
    monkeypatch.setenv("RCM_SERVER", f.url)
    monkeypatch.setenv("RCM_TOKEN", "m19-marker-token")
    f.route("GET", "/api/whoami", {"name": "alice", "admin": False, "kind": "client"})
    f.route("GET", "/api/health", health())
    f.route("GET", "/api/status", status([preset("app")]))
    f.route("POST", "/api/repos/app/release/golive", {"job_id": 7, "state": "queued"}, 202)
    entry = {"job_id": 7, "state": "succeeded", "build_name": "1.0.1", "doc": GOLIVE_PLAN}
    f.route("GET", "/api/repos/app/release", {"golive": {"plan": entry}})
    done = {"state": "succeeded"}
    monkeypatch.setattr(cli, "wait_for_job", lambda client, job_id, **kw: (0, done, None))
    yield f
    f.close()


def test_gl17_an_old_server_gives_null_and_the_plan_reads_as_before(old, capsys):
    code, out, err = run(capsys, [*PLAN_ARGV, "--json"])
    assert code == 0, err
    doc = json.loads(out)
    assert "can_release" in doc and "can_release_why" in doc, doc
    assert doc["can_release"] is None and doc["can_release_why"] is None, doc
    assert doc["job_id"] == 7 and doc["plan"]["job_id"] == 7
    code, out, err = run(capsys, PLAN_ARGV)
    assert code == 0, err
    assert "cannot go live" not in out
    assert said(out, "next:") == [
        "next: rcm release golive app --build-name 1.0.1 --platform ios "
        "--confirm-build-number 185 [--at HH:MM | --in 30m]"
    ]
    assert not old.calls("GET", "/api/whoami")  # 모를 때는 이름을 읽지 않는다


def test_gl17_a_server_that_could_not_read_the_right_gives_null_and_the_plan_reads_as_before(
    old, capsys
):
    """P6 6차 1 — 지금 서버도 권한을 읽지 못하면 두 키를 `null` 로 준다(A 의 plan 갈래). 키가
    있고 값이 `null` 인 답도 옛 서버(키 없음)와 같이 모름이다: `--json` 은 `null` 그대로, 사람
    출력에 `cannot go live` 줄이 없고 `next:` 줄은 지금처럼 있으며 whoami 를 읽지 않는다."""
    old.route(
        "POST",
        "/api/repos/app/release/golive",
        {"job_id": 7, "state": "queued", "can_release": None, "can_release_why": None},
        202,
    )
    code, out, err = run(capsys, [*PLAN_ARGV, "--json"])
    assert code == 0, err
    doc = json.loads(out)
    assert (doc["can_release"], doc["can_release_why"]) == (None, None), doc
    code, out, err = run(capsys, PLAN_ARGV)
    assert code == 0, err
    assert "cannot go live" not in out + err
    assert said(out, "next:") == [
        "next: rcm release golive app --build-name 1.0.1 --platform ios "
        "--confirm-build-number 185 [--at HH:MM | --in 30m]"
    ]
    assert not old.calls("GET", "/api/whoami")


def test_gl17_an_old_server_keeps_the_check_token_row(old, capsys):
    code, out, err = run(capsys, ["check"])
    assert row(out, "token") == ("ok", "alice"), out
    old.route("GET", "/api/whoami", {"name": "boss", "admin": True, "kind": "admin"})
    code2, out, err = run(capsys, ["check"])
    assert row(out, "token") == ("ok", "boss (admin)"), out
    assert code2 == code


def test_a_false_can_release_with_an_unknown_reason_invents_no_next_step(old, capsys):
    old.route(
        "POST",
        "/api/repos/app/release/golive",
        {"job_id": 7, "state": "queued", "can_release": False, "can_release_why": "new_reason"},
        202,
    )
    code, out, err = run(capsys, PLAN_ARGV)
    assert code == 0, err
    assert said(out, "this token cannot go live") == ["this token cannot go live for app"]
    assert said(out, "next:") == [] and "rcm token grant" not in out


def test_gl19_a_refused_release_names_the_token_and_the_grant_command(cg, monkeypatch, capsys):
    cg.plan_for("1.0.1", BOTH_APPROVED)
    use(monkeypatch, cg, "alice")
    code, out, err = run(capsys, RELEASE_ARGV)
    assert code == 2, (out, err)
    lines = [ln for ln in err.splitlines() if ln.strip()]
    hint = (
        "rcm: hint: on the server, rcm token grant alice release --repo app — "
        "or go live from the version page with an admin sign-in"
    )
    assert hint in lines, lines
    fail = next(ln for ln in lines if "this token (alice) cannot go live for app" in ln)
    assert lines.index(hint) < lines.index(fail)  # 집안 모양: 힌트가 실패 줄보다 먼저(결정 801)
    assert cg.tokens["alice"] not in out + err
    assert "admin token" not in err


def test_gl37_an_old_servers_admin_required_gets_no_grant_hint(old, capsys):
    old.route(
        "POST",
        "/api/repos/app/release/golive",
        {"error": "going live needs an admin token", "code": "admin_required"},
        403,
    )
    code, out, err = run(capsys, RELEASE_ARGV)
    assert code == 2, (out, err)
    assert "rcm token grant" not in err and "hint:" not in err, err


def refused_plan(f: FakeRcm) -> None:
    """plan 답이 `can_release: false` · `release_grant_required` 인 서버."""
    f.route(
        "POST",
        "/api/repos/app/release/golive",
        {
            "job_id": 7,
            "state": "queued",
            "can_release": False,
            "can_release_why": "release_grant_required",
        },
        202,
    )


def test_gl16_a_worker_token_is_not_told_to_run_a_grant_it_cannot_get(old, capsys):
    """GL16 — whoami 의 `kind` 가 `client` 가 아니면 grant 명령을 권하지 않는다. worker 토큰에는
    grant 가 거절되므로(GL23 b) 중립 줄 하나만 찍는다. client 는 그대로 명령 예를 받는다."""
    refused_plan(old)
    old.route("GET", "/api/whoami", {"name": "build-01", "admin": False, "kind": "worker"})
    code, out, err = run(capsys, PLAN_ARGV)
    assert code == 0, err
    assert said(out, "this token cannot go live") == ["this token cannot go live for app"], out
    assert "rcm token grant" not in out + err, (out, err)
    assert said(out, "next:") == []
    old.route("GET", "/api/whoami", {"name": "alice", "admin": False, "kind": "client"})
    code, out, err = run(capsys, PLAN_ARGV)
    assert code == 0, err
    assert said(out, "this token cannot go live") == [GRANT_LINE.format(name="alice")], out


def test_gl16_a_plan_that_left_no_file_still_says_this_token_cannot_go_live(old, capsys):
    """GL16 — plan 잡이 `golive-plan.json` 을 남기지 않은 갈래에도 `can_release` 가 거짓이면 그
    줄을 stderr 에 한 번 찍는다(그 갈래의 stdout 에는 plan 줄이 없다). 종료 코드는 그대로다."""
    old.route("GET", "/api/repos/app/release", {"golive": {}})
    code, out, err = run(capsys, PLAN_ARGV)
    assert code == 1, (out, err)
    assert "cannot go live" not in err, err  # 알 때만 말한다
    refused_plan(old)
    code, out, err = run(capsys, PLAN_ARGV)
    assert code == 1, (out, err)
    assert "left no golive-plan.json" in err, err
    assert out == "", out
    lines = [ln for ln in err.splitlines() if "cannot go live" in ln]
    assert lines == [f"rcm: {GRANT_LINE.format(name='alice')}"], err


def test_gl19_the_hint_takes_the_name_and_repo_from_the_body(old, capsys):
    """§4.7 「본문의 token 과 repo 로 만든다」 — 저장소는 본문의 `repo` 를 먼저 쓰고, 쓸 수 있는
    이름이 없으면 plan 줄과 같은 자리표시 `<token>` 이다."""
    hints = {}
    for case, body in {
        "no name": {"code": "release_grant_required", "repo": "app"},
        "bad name": {"code": "release_grant_required", "repo": "app", "token": "a b"},
        "body repo": {"code": "release_grant_required", "repo": "other", "token": "alice"},
        "no repo": {"code": "release_grant_required", "token": "alice"},
    }.items():
        old.route("POST", "/api/repos/app/release/golive", {"error": "refused", **body}, 403)
        code, out, err = run(capsys, RELEASE_ARGV)
        assert code == 2, (case, out, err)
        hints[case] = [ln for ln in err.splitlines() if "hint:" in ln]
    head = "rcm: hint: on the server, rcm token grant"
    tail = " — or go live from the version page with an admin sign-in"
    assert hints == {
        "no name": [f"{head} <token> release --repo app{tail}"],
        "bad name": [f"{head} <token> release --repo app{tail}"],
        "body repo": [f"{head} alice release --repo other{tail}"],
        "no repo": [f"{head} alice release --repo app{tail}"],
    }


# ── rcm check 의 token 행(GL36) ──────────────────────────────────────────────


def test_gl36_check_shows_what_each_token_can_go_live_for(cg, monkeypatch, capsys):
    want = {"macbook": "macbook · release: app", "boss": "boss (admin)", "alice": "alice"}
    codes = set()
    for who, detail in want.items():
        use(monkeypatch, cg, who)
        code, out, err = run(capsys, ["check"])
        codes.add(code)
        assert row(out, "token") == ("ok", detail), out
    assert len(codes) == 1, codes


# ── [[notify]] 로 출시를 알리기(GL27) · 다른 프로세스의 취소가 알림에 닿기(GL34) ─────────────

#: configuration.md 의 notify 예와 같은 값이다 — tests/test_docs_m19.py 의 GL42 가 문서와 견준다
NOTIFY_EXAMPLE_PRESETS = ["release-golive"]
#: 훅이 출시 잡만 고르는 글자. `RCM_INPUTS` 는 `json.dumps(inputs, sort_keys=True)` 라 콜론 뒤에
#: 빈칸이 하나 있다
RELEASE_MATCH = '"mode": "release"'


def notifier_for(srv: CliGrantServer, rule: dict, run) -> Notifier:
    srv.cfg.notify = (parse_notify(rule),)
    return Notifier(srv.store, srv.cfg, srv.app.bus, now_fn=lambda: NOW, run=run)


def test_gl27_a_notify_rule_on_the_golive_preset_tells_a_release_from_a_plan(cg):
    calls: list[dict[str, str]] = []

    def hook(argv, **kw):
        calls.append(dict(kw["env"]))
        return subprocess.CompletedProcess(argv, 0)

    rule = {"name": "go-live", "presets": NOTIFY_EXAMPLE_PRESETS, "argv": ["/bin/true"]}
    notifier = notifier_for(cg, rule, hook)
    # plan 도 출시도 `macbook` 이 서버 라우트로 낸다 — 잡의 입력은 서버가 만든 그대로다
    status, body = cg.golive(
        {"mode": "plan", "build_name": "1.0.1", "platform": "both"}, token="macbook"
    )
    assert status == 202, body
    plan_id = int(body["job_id"])
    cg.finish_job(plan_id, plan_files(FRESH))
    status, body = cg.release("macbook", build_name="1.0.1")
    assert status == 202, body
    release_id = int(body["job_id"])
    cg.finish_job(release_id, None)
    for job_id in (release_id, plan_id):
        assert notifier.deliver(cg.store.get_job(job_id)) == 1
        assert notifier.deliver(cg.store.get_job(job_id)) == 0  # 잡마다 한 번
    release, plan = calls
    assert release["RCM_JOB_ID"] == str(release_id) and plan["RCM_JOB_ID"] == str(plan_id)
    assert release["RCM_REQUESTER"] == "store:macbook"
    assert (release["RCM_STATE"], release["RCM_EVENT"]) == ("succeeded", "job_finished")
    assert json.loads(release["RCM_INPUTS"])["mode"] == "release"
    assert json.loads(plan["RCM_INPUTS"])["mode"] == "plan"
    assert RELEASE_MATCH in release["RCM_INPUTS"] and RELEASE_MATCH not in plan["RCM_INPUTS"]


def sse_job_stream(srv: CliGrantServer, job_id: int, *, timeout: float = 60):
    """`/jobs/N/events` 를 열고 `hello` 프레임까지 읽는다 — 그 뒤에 나는 사건은 이 연결이 받는다."""
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=timeout)
    conn.request(
        "GET",
        f"/jobs/{job_id}/events",
        headers={"Accept": "text/event-stream", "Authorization": f"Bearer {srv.tokens['alice']}"},
    )
    resp = conn.getresponse()
    assert resp.status == 200
    assert next_event(resp)[0] == "hello"
    return conn, resp


def next_event(resp) -> tuple[str, dict]:
    kind, data = "", {}
    while True:
        line = resp.readline()
        assert line, "the event stream closed"
        text = line.decode("utf-8").rstrip("\r\n")
        if text.startswith("event:"):
            kind = text.partition(":")[2].strip()
        elif text.startswith("data:"):
            data = json.loads(text.partition(":")[2])
        elif text == "" and kind:
            return kind, data


@pytest.mark.slow
def test_gl34_a_cancel_by_another_process_reaches_the_hook_and_the_stream_within_two_rounds(
    cg, tmp_path
):
    # GL34 — 결정 806. CLI 는 서버 버스에 닿지 않는다. 우편함 행을 janitor 가 읽어 알린다.
    hooked: list[dict[str, str]] = []
    called = threading.Event()

    def hook(argv, **kw):
        hooked.append(dict(kw["env"]))
        called.set()
        return subprocess.CompletedProcess(argv, 0)

    job_id = booking(cg, "macbook", "1.0.1")
    rule = {"name": "cancelled", "on": ["cancelled"], "argv": ["/bin/true"]}
    notifier = notifier_for(cg, rule, hook)
    notifier.start()
    conn, stream = sse_job_stream(cg, job_id)
    try:
        proc = token_proc(cg, tmp_path, "revoke-grant", "macbook", "release", "--repo", "app")
        assert proc.returncode == 0, proc.stderr
        assert f"#{job_id}" in proc.stderr
        assert cg.store.get_job(job_id).state == "cancelled"
        assert hooked == []  # CLI 프로세스는 알리지 못한다 — 서버의 바퀴가 알린다
        # janitor 한 바퀴가 부르는 것을 그대로 두 번까지 — 시계 대신 바퀴를 센다
        rounds = [cg.app._drain_closed_by_cli() for _ in range(2)]
        assert rounds == [[job_id], []], rounds
        assert called.wait(60), "the cancelled hook was never called"
        assert next_event(stream) == (
            "job_finished",
            {"job_id": job_id, "state": "cancelled", "exit_code": None},
        )
    finally:
        conn.close()
        notifier.stop()
    assert [h["RCM_JOB_ID"] for h in hooked] == [str(job_id)]
    assert hooked[0]["RCM_STATE"] == "cancelled"
    assert notifier.deliver(cg.store.get_job(job_id)) == 0  # 정확히 한 번


class RoundCounter(threading.Event):
    """janitor 루프의 `stop` — `wait()` 를 부를 때마다 바퀴 수를 하나 올린다. 루프의 n번째 몸통은
    n번째 `wait()` 가 돌아온 뒤에 돈다."""

    def __init__(self) -> None:
        super().__init__()
        self.rounds = 0

    def wait(self, timeout: float | None = None) -> bool:
        self.rounds += 1
        return super().wait(timeout)


#: 기다리는 상한(초). 바퀴는 0.05초라 보통은 1초 안에 닿는다. 상한은 붐비는 CI 의 여유다
GL34_DEADLINE = 15.0


@pytest.mark.slow
def test_gl34_the_real_janitor_loop_delivers_a_cancel_made_by_another_process(
    cg, tmp_path, monkeypatch
):
    """GL34 — 결정 806, 명세 §7 「시간에 기대는 행의 주입 지점」. `JANITOR_SECONDS` 를 줄이고 서버의
    janitor 루프(`App.start` 가 띄우는 `_janitor_loop`)를 그대로 돌린다. 시험은 우편함 비우기를
    부르지 않는다. 루프에서 그 호출을 빼면 훅도 SSE 도 오지 않아 이 시험이 빨개진다.

    바퀴는 루프의 `stop.wait()` 횟수로 센다. 명령이 끝났을 때의 바퀴가 r 이면 알림은 그 바퀴나
    다음 바퀴에서 나야 한다(janitor 두 바퀴 안). 벽시계 상한은 실패를 빨리 보이려는 것뿐이다."""
    import remote_ci_monitor.server as server_mod

    monkeypatch.setattr(server_mod, "JANITOR_SECONDS", 0.05)
    hooked: list[dict[str, str]] = []
    called = threading.Event()

    def hook(argv, **kw):
        hooked.append(dict(kw["env"]))
        called.set()
        return subprocess.CompletedProcess(argv, 0)

    job_id = booking(cg, "macbook", "1.0.1")
    notifier = notifier_for(
        cg, {"name": "cancelled", "on": ["cancelled"], "argv": ["/bin/true"]}, hook
    )
    notifier.start()
    counter = RoundCounter()
    monkeypatch.setattr(cg.app, "stop", counter)
    published: list[tuple[int, int]] = []  # (바퀴, 잡) — 루프 스레드 안에서 적는다
    real_publish = cg.app._publish_job

    def publish(*args, **kwargs):  # `_publish_job(job, job_id)` — 부르는 꼴을 가리지 않는다
        jid = kwargs.get("job_id", args[1] if len(args) > 1 else None)
        published.append((counter.rounds, jid))
        return real_publish(*args, **kwargs)

    monkeypatch.setattr(cg.app, "_publish_job", publish)
    loop = threading.Thread(target=cg.app._janitor_loop, name="gl34-janitor", daemon=True)
    conn, stream = sse_job_stream(cg, job_id, timeout=GL34_DEADLINE)
    loop.start()
    try:
        proc = token_proc(cg, tmp_path, "revoke-grant", "macbook", "release", "--repo", "app")
        ended_at = counter.rounds
        assert proc.returncode == 0, proc.stderr
        assert f"#{job_id}" in proc.stderr
        assert cg.store.get_job(job_id).state == "cancelled"
        assert called.wait(GL34_DEADLINE), "the cancelled hook was never called by the janitor"
        assert next_event(stream) == (
            "job_finished",
            {"job_id": job_id, "state": "cancelled", "exit_code": None},
        )
    finally:
        counter.set()
        loop.join(GL34_DEADLINE)
        conn.close()
        notifier.stop()
    assert not loop.is_alive()
    rounds = [r for r, jid in published if jid == job_id]
    assert len(rounds) == 1, published  # 한 번만 알렸다 — 다음 바퀴들은 우편함이 비었다
    assert rounds[0] <= ended_at + 1, (rounds, ended_at)  # 두 바퀴 안
    assert [h["RCM_JOB_ID"] for h in hooked] == [str(job_id)]
    assert hooked[0]["RCM_STATE"] == "cancelled"


def test_gap2_a_cancel_made_while_the_server_was_down_is_announced_once_after_it_starts(
    cg, capsys, monkeypatch
):
    """GAP 2 (P5, restart recovery) — 서버의 알림과 janitor 가 돌지 않는 동안 CLI 가 출시 예약을
    거둔다. 그 뒤 서버가 뜨면 두 길이 같은 잡을 본다. Notifier 의 시작 훑기
    (`list_unnotified_finished`)가 훅을 부르고, janitor 의 우편함 비우기가 같은 잡을 발행한다.
    `claim_notification` 이 둘째를 막아 훅은 정확히 한 번이고 우편함 행은 비워진다.

    순서는 실제 서버와 같게 둔다. 시작 훑기가 끝난 뒤에 janitor 의 첫 바퀴가 돈다(실제로는 5초
    뒤). janitor 의 `stop` 은 GL34 처럼 `RoundCounter` 로 바꿔 끼운다. `JANITOR_SECONDS` 를
    0.05 로 줄였으므로 루프는 바퀴마다 0.05초씩 실제로 기다린다. 판정은 `deliver` 의 답과 훅
    기록으로 하고 시각으로 하지 않는다. 벽시계 상한은 실패를 빨리 보이려는 것뿐이다."""
    import remote_ci_monitor.server as server_mod

    monkeypatch.setattr(server_mod, "JANITOR_SECONDS", 0.05)
    hooked: list[dict[str, str]] = []

    def hook(argv, **kw):
        hooked.append(dict(kw["env"]))
        return subprocess.CompletedProcess(argv, 0)

    job_id = booking(cg, "macbook", "1.0.1")
    # 서버가 꺼진 동안: 알림 스레드도 janitor 도 없다
    code, out, err = token(capsys, cg, "revoke-grant", "macbook", "release", "--repo", "app")
    assert code == 0, err
    assert cg.store.get_job(job_id).state == "cancelled"
    assert cg.store.closed_by_cli_pending() == [job_id]

    notifier = notifier_for(
        cg, {"name": "cancelled", "on": ["cancelled"], "argv": ["/bin/true"]}, hook
    )
    scanned = threading.Event()
    real_scan = notifier.scan

    def scan() -> int:
        try:
            return real_scan()
        finally:
            scanned.set()

    sent: list[int] = []  # 그 잡에 대해 `deliver` 가 돌려준 수 — 실행한 규칙 수
    twice = threading.Event()
    real_deliver = notifier.deliver

    def deliver(job) -> int:
        n = real_deliver(job)
        if job.id == job_id:
            sent.append(n)
            if len(sent) >= 2:
                twice.set()
        return n

    monkeypatch.setattr(notifier, "scan", scan)
    monkeypatch.setattr(notifier, "deliver", deliver)
    counter = RoundCounter()
    monkeypatch.setattr(cg.app, "stop", counter)
    loop = threading.Thread(target=cg.app._janitor_loop, name="gap2-janitor", daemon=True)
    notifier.start()
    try:
        assert scanned.wait(GL34_DEADLINE), "the start scan never ran"
        assert [h["RCM_JOB_ID"] for h in hooked] == [str(job_id)]  # 시작 훑기가 보냈다
        loop.start()
        # 우편함 비우기가 발행한 job_finished 를 알림 스레드가 받아 `deliver` 를 다시 부른다
        assert twice.wait(GL34_DEADLINE), (sent, cg.store.closed_by_cli_pending())
    finally:
        counter.set()
        if loop.is_alive():
            loop.join(GL34_DEADLINE)
        notifier.stop()
    assert not loop.is_alive()
    assert sent == [1, 0], sent  # 둘째는 claim 이 막았다
    assert [h["RCM_JOB_ID"] for h in hooked] == [str(job_id)], hooked
    assert hooked[0]["RCM_STATE"] == "cancelled"
    assert cg.store.closed_by_cli_pending() == []


# ── 변이(GL39 · docs/m19-workplan.md §7 「더할 변이」의 B 행) ────────────────────────────


def test_gl39_the_pr_b_mutant_has_one_anchor_and_a_killing_test_that_exists():
    """GL39 — 변이가 `scripts/mutcheck.py` 에 있고, 앵커가 `cli.py` 에 한 번 있으며, 죽이는 시험이
    GL17 의 함수다. 변이가 정말 빨강을 내는지는 `scripts/mutcheck.py --only <이름>` 이 본다."""
    import ast
    import importlib.util

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("mutcheck_m19b", root / "scripts" / "mutcheck.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    by_name = {m.name: m for m in module.MUTANTS}
    mutant = by_name.get("m19-cli-missing-can-release-is-true")
    assert mutant is not None, sorted(n for n in by_name if n.startswith("m19-"))
    assert mutant.path == "src/remote_ci_monitor/cli.py"
    assert (root / mutant.path).read_text().count(mutant.old) == 1
    assert mutant.tests == (
        "tests/test_token_grant_cli_m19.py::"
        "test_gl17_an_old_server_gives_null_and_the_plan_reads_as_before",
    )
    tree = ast.parse(Path(__file__).read_text())
    names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert "test_gl17_an_old_server_gives_null_and_the_plan_reads_as_before" in names
