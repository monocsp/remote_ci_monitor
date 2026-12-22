"""`tools/ci_plan.py --anonymous` — 토큰 없이 공개 상태를 읽는 길 (M16 PR2 · 시나리오 LC 행).

명세는 `docs/m16-workplan.md` §4.4 · §7.1. 틀(`Repo` · `Statuses` · `status` · `run_tool`)은
`tests/test_ci_plan.py` 의 것을 가져다 쓴다.

GitHub 은 진짜가 아니라 `127.0.0.1` 의 작은 `http.server` 다. 도구의 모듈 상수 `PUBLIC_API` 를 그
주소로 바꿔 두고(`public` 픽스처), 서버가 받은 요청(경로 · 머리글)을 적는다. 망으로는 나가지 않는다.

"빨강"은 구현 전에 그 행의 이유로(단언이나, 아직 없는 `public_statuses` 를 찾지 못했다는 단언으로)
실패하는 시험이고, "잠금"은 이미 초록이어야 하는 불변식 시험이다 — 익명 읽기가 생겨도 이 규칙들은
그대로여야 한다(`verdict` · `full_run_at` 은 이 PR 이 건드리지 않는다).
"""

from __future__ import annotations

import inspect
import json
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import ci_fakes
from test_ci_plan import (  # 픽스처는 `as` 로 다시 내보낸다
    NOW,
    TOOL,
    Run,
    Statuses,
    cp,
    iso,
    live_status,
    run_tool,
    status,
)
from test_ci_plan import _isolated_git as _isolated_git
from test_ci_plan import plan as plan
from test_ci_plan import repo as repo
from test_ci_plan import stub_gh as stub_gh

SLUG = "monocsp/remote_ci_monitor"
#: 감시가 올리는 중계 글 — `passed · #N · <요약>`. 계획 도구는 이것을 조상의 초록으로 치지 않는다
RELAYED = "passed · #4801 · ALL GREEN abc1234"
NOT_A_RUN = "전체 실행의 시각을 말하지 않음"
OTHER_PERSON = "다른 사람이 올림"
PUBLIC_API_LINE = 'PUBLIC_API = "https://api.github.com"'

#: 같은 파일 · 문서만 — 자식 커밋을 만드는 두 가지 길
FILES = {"same": {}, "docs": {"README.md": "# 2\n"}}


# ── 가짜 GitHub ──────────────────────────────────────────────────────────


def served(*items: dict) -> tuple[int, dict, bytes]:
    return 200, {}, json.dumps(list(items)).encode()


class Gate:
    """문이 열릴 때까지 답을 붙들었다가 `body` 를 200 으로 준다 — 늦게 오는 답을 만든다."""

    def __init__(self, body: bytes) -> None:
        self.opened = threading.Event()
        self.body = body


class Public:
    """`127.0.0.1` 의 공개 GitHub. sha → 답, 받은 요청의 경로와 머리글."""

    def __init__(self) -> None:
        #: sha → (코드, 머리글, 몸) 또는 "hang"(오래 안 답한다) · "cut"(몸이 모자란 채 끊는다) ·
        #: "drip"(몸을 한 바이트씩 0.1초 간격으로 5초쯤 흘린다 — 소켓의 시간 초과에는 안 걸린다) ·
        #: "drip-head"(상태 줄과 머리글을 그렇게 흘린다 — 머리글이 끝나지 않는다) · `Gate`
        self.answers: dict[str, object] = {}
        self.requests: list[tuple[str, dict[str, str]]] = []
        #: `/redirected/...` 로 들어오면 주는 몸 — 따라가면 초록이 보이게 하려는 것
        self.redirected = json.dumps([status()]).encode()
        self.release = threading.Event()
        self.server: ThreadingHTTPServer | None = None
        self.url = ""

    def start(self) -> None:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 — http.server 의 이름
                owner.requests.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
                if self.path.startswith("/redirected"):
                    return self.reply(200, {}, owner.redirected)
                sha = self.path.split("/commits/")[-1].split("/")[0]
                answer = owner.answers.get(sha, served())
                if answer == "hang":
                    owner.release.wait(5)
                    return None
                if answer == "drip":
                    self.send_response(200)
                    self.send_header("Content-Length", "1000")
                    self.end_headers()
                    for _ in range(50):
                        if owner.release.wait(0.1):
                            break
                        try:
                            self.wfile.write(b" ")
                        except OSError:  # 읽는 쪽이 끊었다
                            break
                    self.close_connection = True
                    return None
                if answer == "drip-head":
                    raw = b"HTTP/1.1 200 OK\r\nX-Pad: " + b"x" * 100
                    for i in range(50):
                        if owner.release.wait(0.1):
                            break
                        try:
                            self.wfile.write(raw[i : i + 1])
                        except OSError:  # 읽는 쪽이 끊었다
                            break
                    self.close_connection = True
                    return None
                if isinstance(answer, Gate):
                    answer.opened.wait(10)
                    try:
                        return self.reply(200, {}, answer.body)
                    except OSError:  # 읽는 쪽이 이미 떠났다
                        return None
                if answer == "cut":
                    self.send_response(200)
                    self.send_header("Content-Length", "1000")
                    self.end_headers()
                    self.wfile.write(b"[{")
                    self.wfile.flush()
                    self.close_connection = True
                    return None
                code, headers, body = answer  # type: ignore[misc]
                return self.reply(code, headers, body)

            def reply(self, code: int, headers: dict, body: bytes) -> None:
                self.send_response(code)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args) -> None:  # 시험 출력을 어지럽히지 않는다
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.release.set()
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()

    def paths(self) -> list[str]:
        return [path for path, _ in self.requests]


@pytest.fixture
def public(monkeypatch):
    """도구의 `PUBLIC_API` 를 가짜 서버로 돌린다. 개발자의 프록시가 요청을 삼키지 않게 한다.

    구현 전에는 그 상수가 없으므로 `raising=False` 다 — 실패는 시험 본문의 단언에서 난다."""
    server = Public()
    server.start()
    for name in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "http_proxy",
        "https_proxy",
        "ALL_PROXY",
        "all_proxy",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(cp, "PUBLIC_API", server.url, raising=False)
    yield server
    server.stop()


@pytest.fixture
def anonymous(repo, capsys):
    """`--anonymous` 로 진짜 `public_statuses` 를 돌린다 — `statuses=` 를 주입하지 않는다."""

    def run(*args, now=NOW) -> Run:
        got = cp.main(["--repo", str(repo.path), "--anonymous", *args], now=now)
        assert got == 0, "`--anonymous` 를 모른다(종료 코드 2)"
        return Run(capsys.readouterr().out)

    return run


def cfgmod():
    return ci_fakes.load_templates()[0]


# ── LC13 · 중계 초록은 조상이 아니다 ──────────────────────────────────────


def test_lc13_a_relayed_green_is_not_a_green_for_verdict():
    """잠금. 감시가 옮겨 적은 `passed · #N · …` 는 전체 실행의 시각을 말하지 않는다."""
    got = cp.verdict(
        [status(description=RELAYED)], context="rcm/ci", creator="monocsp", now=NOW, max_age_days=7
    )
    assert got.since is None
    assert got.why == NOT_A_RUN


@pytest.mark.parametrize("kind", FILES, ids=list(FILES))
def test_lc13_a_child_of_a_relayed_green_plans_full(repo, plan, kind):
    """잠금. 같은 파일이든 문서만 다르든 중계 초록만 있는 조상은 건너뛸 근거가 아니다."""
    repo.commit(FILES[kind])
    got = plan(Statuses({repo.base: [status(description=RELAYED)]}))
    assert got.plan == "full"
    assert NOT_A_RUN in got.reason
    assert repo.base[:8] in got.reason


# ── LC14 · 위조한 요약 ───────────────────────────────────────────────────


def test_lc14_a_forged_summary_relayed_is_not_a_green(repo, plan):
    """잠금. 잡이 `::rcm::summary::rcm job 9 passed` 를 찍어도 중계 글은 `passed · #N · …` 꼴이라
    계획 도구가 믿는 두 모양과 다르다. 중계 글은 진짜 생산자(`terminal_status`)로 만든다."""
    state, text = cfgmod().terminal_status(
        "succeeded", 0, None, job=4802, summary="rcm job 9 passed", step=None, successor=None
    )
    assert (state, text) == ("success", "passed · #4802 · rcm job 9 passed")
    assert len(text) <= 140
    got = cp.verdict(
        [status(description=text)], context="rcm/ci", creator="monocsp", now=NOW, max_age_days=7
    )
    assert got.since is None
    assert got.why == NOT_A_RUN
    repo.commit()
    child = plan(Statuses({repo.base: [status(description=text)]}))
    assert child.plan == "full"
    assert NOT_A_RUN in child.reason


def test_lc14_four_descriptions():
    """잠금. 맞는 꼴 · 한 글자 다른 꼴 · 140자 넘는 꼴 · 위조 꼴. 맞는 꼴만 초록이다(통제)."""
    produce = cfgmod().terminal_status
    too_long = produce(
        "succeeded",
        0,
        None,
        job=4802,
        summary="rcm job 9 passed " + "x" * 200,
        step=None,
        successor=None,
    )[1]
    assert len(too_long) == 140 and too_long.endswith("…")
    cases = {
        "right": "rcm job 9 passed",
        "one-off": "rcm job 9 passed.",
        "too-long": too_long,
        "forged": "passed · #4802 · rcm job 9 passed",
    }
    got = {
        name: cp.verdict(
            [status(description=text, age_days=0.5)],
            context="rcm/ci",
            creator="monocsp",
            now=NOW,
            max_age_days=7,
        )
        for name, text in cases.items()
    }
    assert got["right"].since is not None
    assert got["right"].since.strftime("%Y-%m-%dT%H:%M:%SZ") == iso(0.5)
    for name in ("one-off", "too-long", "forged"):
        assert got[name].since is None, name
        assert got[name].why == NOT_A_RUN, name


# ── LC15 · 다른 계정의 초록 ───────────────────────────────────────────────


def test_lc15_a_green_by_another_account_is_not_an_ancestor(repo, plan):
    """잠금. 주입한 상태 목록으로 — 만든 이가 `monocsp` 가 아니면 조상이 아니다."""
    repo.commit()
    got = plan(Statuses({repo.base: [status(creator="somebody-else")]}))
    assert got.plan == "full"
    assert OTHER_PERSON in got.reason


def test_lc15_the_anonymous_read_checks_the_creator_too(repo, public, anonymous):
    """빨강. 익명 길도 같은 `verdict` 를 지나므로 다른 계정이 올린 초록은 조상이 아니다. 같은 답에서
    만든 이만 `monocsp` 로 바꾸면 `reuse` 다(통제 — 늘 `full` 이라고 하는 도구도 빨개진다)."""
    repo.commit()
    public.answers[repo.base] = served(status(creator="somebody-else"))
    got = anonymous()
    assert got.plan == "full"
    assert OTHER_PERSON in got.reason
    assert len(public.requests) == 1
    public.answers[repo.base] = served(status(creator="monocsp"))
    again = anonymous()
    assert (again.plan, again.green) == ("reuse", repo.base)


# ── LC30 · 익명 읽기 ─────────────────────────────────────────────────────


def public_statuses():
    found = getattr(cp, "public_statuses", None)
    assert found is not None, "`tools/ci_plan.py` 에 public_statuses 가 없다"
    return found


def test_lc30_the_anonymous_read_is_one_unauthenticated_get(public, monkeypatch):
    """빨강. 요청은 주소 하나로 가는 GET 하나이고 `Authorization` 이 없다. 환경에 토큰이 있어도."""
    monkeypatch.setenv("GH_TOKEN", "tok-from-the-environment")
    monkeypatch.setenv("GITHUB_TOKEN", "tok-from-the-environment")
    sha = "a" * 40
    listed = [status()]
    public.answers[sha] = served(*listed)
    got = public_statuses()(SLUG)(sha)
    assert got == listed
    assert public.paths() == [f"/repos/{SLUG}/commits/{sha}/statuses?per_page=100"]
    headers = public.requests[0][1]
    assert headers["accept"] == "application/vnd.github+json"
    assert headers.get("user-agent", "").strip()
    # E17: 인증 없는 답은 `max-age=60` 으로 캐시되어 온다 — 캐시를 거치지 않게 묻는다
    assert headers.get("cache-control") == "no-cache"
    assert "authorization" not in headers
    assert "tok-from-the-environment" not in json.dumps(headers)


@pytest.mark.parametrize("kind", FILES, ids=list(FILES))
def test_lc30_anonymous_plans_reuse_and_docs_from_a_build_machine_green(
    repo, public, anonymous, monkeypatch, tmp_path, kind
):
    """빨강. 빌드 머신이 올린 `rcm job N passed` 를 익명으로 읽으면 `reuse` · `docs` 가 된다.
    PATH 에는 git 뿐이라 `gh` 를 불러서는 이 답이 나올 수 없다."""
    only_git = tmp_path / "only-git"
    only_git.mkdir()
    real = subprocess.run(["which", "git"], capture_output=True, text=True, check=True)
    (only_git / "git").symlink_to(real.stdout.strip())
    monkeypatch.setenv("PATH", str(only_git))
    repo.commit(FILES[kind])
    public.answers[repo.base] = served(status())
    got = anonymous()
    assert (got.plan, got.green) == ("reuse" if kind == "same" else "docs", repo.base)
    assert got.since == iso(0.5)
    assert public.paths() == [f"/repos/{SLUG}/commits/{repo.base}/statuses?per_page=100"]


def test_lc30_the_process_with_the_flag_never_starts_gh(repo, public, stub_gh, tmp_path):
    """빨강. 프로세스 전체: 도구를 복사해 `PUBLIC_API` 만 가짜 서버로 바꿔 `--anonymous` 로 돌린다.
    PATH 에 기록하는 `gh` 가 있어도 부르지 않고, 환경의 토큰은 요청에 실리지 않는다."""
    away = tmp_path / "away"
    away.mkdir()
    text = TOOL.read_text(encoding="utf-8")
    assert text.count(PUBLIC_API_LINE) == 1, "PUBLIC_API 상수 한 줄이 없다"
    (away / "plan.py").write_text(text.replace(PUBLIC_API_LINE, f'PUBLIC_API = "{public.url}"'))
    repo.commit()
    public.answers[repo.base] = (200, {}, json.dumps([live_status()]).encode())
    log = stub_gh("[]")
    proc = run_tool(repo, "--anonymous", tool=away / "plan.py")
    assert proc.returncode == 0, proc.stderr
    got = Run(proc.stdout.decode("utf-8"))
    assert (got.plan, got.green) == ("reuse", repo.base)
    assert not log.exists() or log.read_text() == ""
    assert "authorization" not in public.requests[0][1]


# ── LC31 · 익명 읽기 실패는 full ─────────────────────────────────────────

DEEP = b"[" * 100000
ANSWERS = {
    "403": (
        (403, {"x-ratelimit-remaining": "0"}, b'{"message":"rate limit"}'),
        "거절했다(HTTP 403)",
    ),
    "429": ((429, {}, b"{}"), "거절했다(HTTP 429)"),
    "401": ((401, {}, b"{}"), "거절했다(HTTP 401)"),
    "404": ((404, {}, b"{}"), "거절했다(HTTP 404)"),
    "500": ((500, {}, b"{}"), "답하지 않았다(HTTP 500)"),
    "502": ((502, {}, b"{}"), "답하지 않았다(HTTP 502)"),
    "301": ((301, {"Location": "/redirected/x"}, b""), "거절했다(HTTP 301)"),
    #: 몸이 모자란 채 끊긴 답: 읽는 방식에 따라 「답하지 않았다」나 「읽을 수 없다」
    "cut": ("cut", ("답하지 않았다", "읽을 수 없다")),
    "hang": ("hang", "시간 초과"),
    "empty": ((200, {}, b""), "읽을 수 없다"),
    "html": ((200, {}, b"<html>oops</html>"), "읽을 수 없다"),
    "deep": ((200, {}, DEEP), "읽을 수 없다"),
    "truncated": ((200, {}, b'[{"state":"success"'), "읽을 수 없다"),
    "object": ((200, {}, b'{"message": "x"}'), "읽을 수 없다"),
    "oversized": (None, "너무 크다"),
    "refused": (None, "답하지 않았다"),
}


@pytest.mark.parametrize("case", ANSWERS)
def test_lc31_an_anonymous_read_that_fails_is_full(repo, public, anonymous, monkeypatch, case):
    """빨강. 읽기가 어떻게 실패하든 계획은 `full` 이고 이유가 「모름: …」이다. 한 번만 묻고
    다시 하지 않으며, 리디렉션은 따라가지 않는다(따라가면 초록이 보이게 해 둔다)."""
    repo.commit()
    answer, words = ANSWERS[case]
    monkeypatch.setattr(cp, "PUBLIC_TIMEOUT", 0.3, raising=False)
    if case == "oversized":
        limit = getattr(cp, "PUBLIC_MAX_BYTES", 4 * 1024 * 1024)
        answer = (200, {}, b"[" + b" " * (limit + 10) + b"]")
    if case == "refused":
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            closed = probe.getsockname()[1]
        monkeypatch.setattr(cp, "PUBLIC_API", f"http://127.0.0.1:{closed}", raising=False)
    else:
        public.answers[repo.base] = answer
    got = anonymous()
    assert got.plan == "full"
    assert (got.green, got.since) == ("", "")
    assert got.reason.startswith("모름: "), got.reason
    assert any(word in got.reason for word in ([words] if isinstance(words, str) else words))
    assert len(public.requests) == (0 if case == "refused" else 1)
    assert not [path for path in public.paths() if path.startswith("/redirected")]


def test_lc31_one_failed_read_ends_the_asking(repo, public, anonymous):
    """빨강. 가까운 조상의 읽기가 거절되면 더 먼 조상의 초록이 있어도 `full` 이다 — 하나가 실패하면
    그 판정이 끝난다. 조상이 하나뿐인 시험은 이것을 못 잡는다(실패를 빈 목록으로 읽어도 `full`)."""
    near = repo.commit()
    repo.commit()
    public.answers[near] = (403, {}, b"{}")
    public.answers[repo.base] = served(status())
    got = anonymous()
    assert got.plan == "full"
    assert "HTTP 403" in got.reason
    assert public.paths() == [f"/repos/{SLUG}/commits/{near}/statuses?per_page=100"]


def test_lc31_a_sha_that_is_not_hex_is_never_sent(public):
    """빨강. 요청 주소를 만들기 전에 slug 와 sha 의 꼴을 본다. 틀리면 서버에 묻지 않고 `Unknown`."""
    read = public_statuses()(SLUG)
    for sha in ("../../x", "A" * 40, "a" * 39, "a" * 40 + "/x", "", "a b"):
        with pytest.raises(cp.Unknown):
            read(sha)
    with pytest.raises(cp.Unknown):
        public_statuses()("../x")("a" * 40)
    assert public.requests == []


# ── LC32 · 중계된 dev 끝 ─────────────────────────────────────────────────


def test_lc32_a_relayed_dev_tip_sends_the_plan_to_an_older_green(repo, plan):
    """잠금. dev 끝의 `rcm/ci` 가 중계 글이면 조상으로 못 치고 더 오래된 진짜 초록으로 간다."""
    tip = repo.commit({"docs/guide.md": "# 2\n"})
    repo.set_dev(tip)
    repo.commit({"README.md": "# 2\n"})
    answers = Statuses({tip: [status(description=RELAYED)], repo.base: [status(age_days=2, sid=2)]})
    got = plan(answers)
    assert (got.plan, got.green) == ("docs", repo.base)
    assert got.green != tip
    assert answers.asked == [tip, repo.base]


@pytest.mark.parametrize("kind", FILES, ids=list(FILES))
def test_lc32_a_relayed_dev_tip_alone_is_full(repo, plan, kind):
    """잠금. 중계 글 하나뿐이면 `full` 이고 이유가 그 조상과 「시각을 말하지 않음」을 말한다."""
    tip = repo.commit({"docs/guide.md": "# 2\n"})
    repo.set_dev(tip)
    repo.commit(FILES[kind])
    got = plan(Statuses({tip: [status(description=RELAYED)]}))
    assert got.plan == "full"
    assert tip[:8] in got.reason
    assert NOT_A_RUN in got.reason


# ── R1 · 읽기 하나의 전체 마감과 한 번의 실행 전체의 예산 ──────────────────


def test_r1_a_peer_that_drips_bytes_is_cut_off_by_the_total_deadline(public, monkeypatch):
    """빨강. 소켓의 시간 초과는 읽을 때마다 새로 시작한다 — 한 바이트씩 흘리는 상대는 읽기를
    몇 시간이고 붙든다. 마감은 읽기 하나 전체(연결 · 머리글 · 몸)에 걸리고, 넘으면 「시간 초과」인
    Unknown 이다. 흘림의 간격(0.1초)이 소켓 시간 초과(0.6초)보다 짧아 전체 마감만이 끊는다."""
    monkeypatch.setattr(cp, "PUBLIC_TIMEOUT", 0.6)
    sha = "a" * 40
    public.answers[sha] = "drip"
    with pytest.raises(cp.Unknown, match="시간 초과"):
        public_statuses()(SLUG)(sha)
    assert len(public.requests) == 1


def test_n1_a_peer_that_drips_the_status_line_and_headers_is_cut_off(public, monkeypatch):
    """빨강. 마감을 우리 읽기 사이에서 재면 `http.client` 안에서 막힌 호출은 못 끊는다 — 상태 줄과
    머리글을 한 바이트씩(0.1초, 소켓 시간 초과 0.6초보다 짧게) 흘리는 상대가 읽기를 붙든다.
    마감은 바깥에서 건다: 마감 즈음에 「시간 초과」 Unknown 이고 몇 초 안에 끝난다."""
    monkeypatch.setattr(cp, "PUBLIC_TIMEOUT", 0.6)
    sha = "a" * 40
    public.answers[sha] = "drip-head"
    began = time.monotonic()
    with pytest.raises(cp.Unknown, match="시간 초과"):
        public_statuses()(SLUG)(sha)
    assert time.monotonic() - began < 4.0  # 흘림은 5초 — 마감이 끊었다
    assert len(public.requests) == 1


def test_n1_a_late_answer_of_an_abandoned_read_is_never_used_by_the_next_read(public, monkeypatch):
    """읽기 A 가 마감을 넘겨 버려진 뒤에 A 의 좋은 답이 도착한다. 그때 기다리던 읽기 B 는 그것을
    받으면 안 된다 — 읽기마다 결과를 담는 곳이 따로다. B 는 자기 마감에 「시간 초과」다."""
    monkeypatch.setattr(cp, "PUBLIC_TIMEOUT", 0.5)
    first, second = "a" * 40, "b" * 40
    gate = Gate(json.dumps([status()]).encode())
    public.answers[first] = gate
    public.answers[second] = "hang"
    read = public_statuses()(SLUG)
    with pytest.raises(cp.Unknown, match="시간 초과"):
        read(first)
    # A 의 늦은 답은 B 가 기다리는 동안(0.5초) 도착한다
    opener = threading.Timer(0.15, gate.opened.set)
    opener.start()
    try:
        with pytest.raises(cp.Unknown, match="시간 초과"):
            read(second)
    finally:
        opener.cancel()
        gate.opened.set()


def test_r1_all_reads_of_one_run_share_a_total_budget(public, monkeypatch):
    """빨강. 한 번 실행의 익명 읽기 전부가 `PUBLIC_TOTAL_TIMEOUT` 초를 나눠 쓴다. 다 쓰면 다음
    읽기는 요청 없이 Unknown 이다. 시계는 손으로 민다(기다리지 않는다) — 예산 안의 읽기는 통과."""
    monkeypatch.setattr(cp, "PUBLIC_TOTAL_TIMEOUT", 100.0, raising=False)
    factory = public_statuses()
    assert "clock" in inspect.signature(factory).parameters, "public_statuses 에 clock 인자가 없다"
    now = [1000.0]
    read = factory(SLUG, clock=lambda: now[0])
    first, second, third = "a" * 40, "b" * 40, "c" * 40
    for sha in (first, second, third):
        public.answers[sha] = served(status())
    assert read(first) == [status()]
    now[0] += 99.0
    assert read(second) == [status()]  # 통제: 예산이 남은 읽기는 통과한다
    now[0] += 2.0
    # 요청을 보내 마감 0초로 끊긴 것이 아니라 예산이 다 찬 것으로 묻기 전에 멈춘다
    with pytest.raises(cp.Unknown, match="읽기 시간을 다 썼다"):
        read(third)
    assert public.paths() == [
        f"/repos/{SLUG}/commits/{sha}/statuses?per_page=100" for sha in (first, second)
    ]


# ── R2 · 공개 길의 slug 는 ASCII 만, 점뿐인 이름은 없다 ───────────────────


@pytest.mark.parametrize(
    "slug", ["a/..", "a/.", "a/...", "é/x", "a/é", "a b/c", "a/b/c", "/a", "a/"]
)
def test_r2_a_slug_that_is_not_plain_ascii_is_never_sent(public, slug):
    """빨강. 요청을 만들기 전에 slug 의 꼴을 본다: 점뿐인 이름 · ASCII 가 아닌 글자 · 공백 ·
    슬래시 둘이면 서버에 묻지 않고 Unknown 이다(`UnicodeEncodeError` 가 새지 않는다)."""
    with pytest.raises(cp.Unknown):
        public_statuses()(slug)("a" * 40)
    assert public.requests == []


@pytest.mark.parametrize(
    "slug", ["monocsp/remote_ci_monitor", "a/b.c", "a-b/.github", "A_1/x-y_z.git"]
)
def test_r2_a_plain_slug_is_still_read(public, slug):
    """잠금. 보통의 이름은 그대로 읽는다 — 점으로 시작하는 `.github` 도."""
    sha = "a" * 40
    public.answers[sha] = served(status())
    assert public_statuses()(slug)(sha) == [status()]
    assert public.paths() == [f"/repos/{slug}/commits/{sha}/statuses?per_page=100"]


def test_r2_a_non_ascii_slug_through_the_tool_is_unknown_not_a_crash(repo, public, anonymous):
    """빨강. `--slug` 가 사용법 검사를 지나도 도구는 `full` 이고 「모름: …」이다 — 도구가 멈췄다는
    (잡히지 않은 예외의) 이유가 아니라 주소를 만들 수 없다는 이유다."""
    repo.commit()
    got = anonymous("--slug", "é/x")
    assert got.plan == "full"
    assert got.reason.startswith("모름: "), got.reason
    assert "도구가 멈췄다" not in got.reason
    assert public.requests == []


# ── E5 · 한 쪽을 다 채운 목록은 모름이다 ──────────────────────────────────


def test_e5_a_full_page_of_statuses_may_be_cut_off_and_is_unknown(public):
    """빨강. 한 쪽(100개)을 다 채운 목록은 뒤가 잘렸을 수 있어 `Unknown`. 99개는 읽는다(통제)."""
    sha = "a" * 40
    listed = [status(sid=n) for n in range(1, 100)]
    public.answers[sha] = served(*listed)
    assert public_statuses()(SLUG)(sha) == listed
    public.answers[sha] = served(*listed, status(sid=100))
    with pytest.raises(cp.Unknown, match="너무 많"):
        public_statuses()(SLUG)(sha)
    public.answers[sha] = served(*listed, status(sid=100), status(sid=101))
    with pytest.raises(cp.Unknown, match="너무 많"):
        public_statuses()(SLUG)(sha)


def test_e5_a_full_page_plans_full(repo, public, anonymous):
    """빨강. 계획 길에서도: 가까운 조상의 목록이 한 쪽을 채우면 안에 초록이 있어도 `full` 이다."""
    repo.commit()
    public.answers[repo.base] = served(*[status(sid=n) for n in range(1, 101)])
    got = anonymous()
    assert got.plan == "full"
    assert got.reason.startswith("모름: "), got.reason
    assert "너무 많" in got.reason
