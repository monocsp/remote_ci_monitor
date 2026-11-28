"""M5t-c 문서 잠금 — 짝짓기 · 서버 신원(docs/m5tc-workplan.md §4.7 · §7 PI20 · PI29 · PI30).

문서가 코드 · 시험과 같은 집합 · 같은 문장을 말하는지 본다. 뒤 PR(PR2~PR5)이 이 파일에 더한다.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLAN = (ROOT / "PLAN.md").read_text()
WORKPLAN = (ROOT / "docs" / "m5tc-workplan.md").read_text()
CONFIGURATION = (ROOT / "docs" / "configuration.md").read_text()
CHANGELOG = (ROOT / "CHANGELOG.md").read_text()
PAIRING_SRC = (ROOT / "src" / "remote_ci_monitor" / "pairing.py").read_text()
PAIRING_TESTS = [ROOT / "tests" / "test_pairing_server.py", ROOT / "tests" / "test_pairing_wire.py"]


def section(text: str, heading: str) -> str:
    m = re.search(rf"^#{{2,4}} {re.escape(heading)}\s*$", text, re.M)
    assert m, f"no heading {heading!r}"
    rest = text[m.end() :]
    nxt = re.search(r"^#{2,4} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def flat(text: str) -> str:
    return " ".join(text.split())


# ── PI20 익명 쓰기 ──────────────────────────────────────────────────────────


def test_pi20_plan_security_names_the_two_anonymous_pair_writes_and_points_at_the_table():
    body = flat(section(PLAN, "보안 (원격에서 명령을 실행시키는 서버다)"))
    assert "M5t-c 가 더한 익명 쓰기는 둘이다" in body
    assert "`POST /pair/hello`" in body and "`POST /pair/exchange`" in body
    assert "`docs/m5tc-workplan.md` §4.7 「익명 쓰기」 표" in body


def anonymous_writes_table() -> dict[str, set[tuple[str, str]]]:
    """§4.7 「익명 쓰기」 표 — `read_auth` 마다 (메서드, 라우트). 경로 변수는 `1` 로 채운다."""
    out: dict[str, set[tuple[str, str]]] = {}
    for line in section(WORKPLAN, "4.7 얼리는 계약").splitlines():
        m = re.match(r"^\| `(none|basic)` \| (.+?) \| [^|]+ \|$", line)
        if not m:
            continue
        routes = re.findall(r"`(POST|PUT|DELETE) ([^`]+)`", m.group(2))
        out[m.group(1)] = {(meth, path.replace("<n>", "1")) for meth, path in routes}
    return out


def test_pi20_the_workplan_table_is_the_set_the_server_test_probes():
    sys.path.insert(0, str(ROOT / "tests"))
    try:
        import test_pairing_server as probe
    finally:
        sys.path.remove(str(ROOT / "tests"))
    assert anonymous_writes_table() == probe.ANON_ACCEPTED


# ── PI29 문서 · 공개 레포 ───────────────────────────────────────────────────


def test_pi29_plan_server_api_lists_the_pair_routes_and_the_reject_mac():
    body = section(PLAN, "서버 API (`server.py`)")
    for route in ("`POST /pair/hello`", "`POST /pair/exchange`"):
        assert re.search(rf"^\| {re.escape(route)} \| 없음", body, re.M), route
    assert "| `POST /pair` · `GET /pair` · `POST /pair/cancel` | admin |" in body
    flat_body = flat(body)
    for code in (
        "host_not_this_server",
        "bad_hello",
        "bad_pair_request",
        "no_pairing_window",
        "name_taken",
        "pair_failed",
        "bad_pair_admin_request",
        "replace_needs_same_kind",
        "pair_window_open",
        "pair_unreachable",
        "no_open_window",
        "pair_unsupported",
    ):
        assert f"`{code}`" in flat_body, code
    assert "**거절 MAC**" in flat_body and "`X-RCM-Pair-Nonce`" in flat_body
    assert "`pair_reject_mac" in flat_body and "`_send_error` 한 곳" in flat_body


def test_pi29_plan_storage_has_the_v27_token_columns_and_pair_key():
    body = flat(section(PLAN, "저장소 (`store.py` · SQLite WAL · 표준 `sqlite3`)"))
    assert (
        "`tokens(name, sha256, admin, created_at, revoked_at, kind, pool, pair_id, paired_host, "
        "paired_addr)`" in body
    )
    assert "pair.key # 서버 신원 키(32바이트 · 0600 · DB 밖" in body


def test_pi29_configuration_explains_pair_key_with_the_words_the_server_prints():
    body = flat(section(CONFIGURATION, "The server's identity key: `pair.key`"))
    for words in (
        "pair.key is missing but N paired tokens are still active",
        "restore pair.key from the backup taken with this data_dir, or reset pairing",
        "does not support hard links",
        "(umask 077; head -c 32 /dev/urandom > <data_dir>/pair.key)",
        "chmod 600",
        "421 host_not_this_server",
    ):
        assert words in body, words
    # 서버가 실제로 찍는 문장 — 이어 붙인 문자열 조각을 합쳐 읽는다
    joined = re.sub(r'"\s*\n\s*f?"', "", PAIRING_SRC)
    for words in (
        "is missing but {active} paired tokens are still active — restore pair.key from the "
        "backup taken with this data_dir, or reset pairing",
        "does not support hard links",
        "(umask 077; head -c 32 /dev/urandom > {final})",
        "chmod 600",
    ):
        assert words in joined, words


def test_pi29_changelog_announces_v27_and_the_pairing_routes():
    unreleased = CHANGELOG.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    body = flat(unreleased)
    assert "**Database v27 and the server's identity key.**" in body
    assert "**The server side of pairing.**" in body
    assert "docs/configuration.md#the-servers-identity-key-pairkey" in body
    # P3 r1: 기동 거절의 셋째 원인 — docs/configuration.md 와 같은 말로
    assert "the filesystem of `data_dir` cannot make hard links" in body
    for heading in (
        "**Database v27 and the server's identity key.**",
        "**The server side of pairing.**",
    ):
        entry = body.split(heading, 1)[1].split(" - **", 1)[0]  # 다음 항목 앞까지(flat 본문)
        assert "([#293](https://github.com/monocsp/remote_ci_monitor/pull/293))" in entry, heading


def test_pi29_pairing_tests_hold_no_secret_shaped_literals_and_only_test_addresses():
    """§8: 시험 값은 실행 중에 만든다. 커밋하는 리터럴은 §4.2.1 의 낮은 엔트로피 바이트뿐이다."""
    for path in PAIRING_TESTS:
        text = path.read_text()
        assert not re.search(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text), path.name
        hex32 = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", text))
        assert hex32 <= {"00112233445566778899aabbccddeeff"}, (path.name, hex32)
        for ip in re.findall(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text):
            assert ip == "0.0.0.0" or ip.startswith(("127.0.0.", "192.0.2.")), (path.name, ip)


# ── PI30 변이 ───────────────────────────────────────────────────────────────


def pr1_mutants_in_workplan() -> set[str]:
    body = section(WORKPLAN, "변이")
    names = set()
    for line in body.splitlines():
        m = re.match(r"^\| `([a-z0-9-]+)` \|.*\| (PR[0-9 ·]+) \|$", line)
        if m and "PR1" in m.group(2).split(" · "):
            names.add(m.group(1))
    return names


def test_pi30_every_pr1_mutant_of_the_workplan_is_in_mutcheck():
    spec = importlib.util.spec_from_file_location("mutcheck_m5tc", ROOT / "scripts" / "mutcheck.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mutcheck_m5tc"] = mod
    spec.loader.exec_module(mod)
    names = {m.name for m in mod.MUTANTS}
    wanted = pr1_mutants_in_workplan()
    assert len(wanted) == 27, sorted(wanted)
    assert wanted <= names, sorted(wanted - names)


# ── PR2 묶인 풀 · 등록 증명 ────────────────────────────────────────────────

REMOTE_WORKERS_SRC = (ROOT / "src" / "remote_ci_monitor" / "remote_workers.py").read_text()
POOL_TESTS = ROOT / "tests" / "test_pairing_pool.py"


def pr_mutants_in_workplan(pr: str) -> set[str]:
    body = section(WORKPLAN, "변이")
    names = set()
    for line in body.splitlines():
        m = re.match(r"^\| `([a-z0-9-]+)` \|.*\| (PR[0-9 ·]+) \|$", line)
        if m and pr in m.group(2).split(" · "):
            names.add(m.group(1))
    return names


def test_pi30_every_pr2_mutant_of_the_workplan_is_in_mutcheck():
    spec = importlib.util.spec_from_file_location(
        "mutcheck_m5tc2", ROOT / "scripts" / "mutcheck.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mutcheck_m5tc2"] = mod
    spec.loader.exec_module(mod)
    by_name = {m.name: m for m in mod.MUTANTS}
    wanted = pr_mutants_in_workplan("PR2")
    assert len(wanted) == 7, sorted(wanted)
    assert wanted <= set(by_name), sorted(wanted - set(by_name))
    for name in wanted:  # 그 PR 의 시험(V1-7)
        assert all(t.startswith("tests/test_pairing_pool.py::") for t in by_name[name].tests), name


def test_pi13_pi23_configuration_quotes_the_refusals_the_server_sends():
    body = flat(section(CONFIGURATION, "A worker token's pool and the registration proof"))
    joined = re.sub(r'"\s*\n\s*f?[\'"]', "", REMOTE_WORKERS_SRC)
    for doc_words, src_words in (
        (
            "this worker token is bound to pool '<P>' — set pool = \"<P>\" in worker.toml or "
            "pair again",
            "this worker token is bound to pool '{bound}' — set pool = \"{bound}\" in "
            "worker.toml or pair again",
        ),
        (
            "this worker token was paired — its pairing proof is missing: upgrade rcm on this "
            "worker and pair it",
            "this worker token was paired — its pairing proof is missing: upgrade rcm on this "
            "worker and pair it",
        ),
        (
            "registered from <address> — its previous registration came from <address>",
            "registered from {addr} — its previous registration came from {before}",
        ),
    ):
        assert doc_words in body, doc_words
        assert src_words in joined, src_words
    for code in ("409 pool_mismatch", "403 pair_proof_required", "403 pair_proof_invalid"):
        assert code in body, code
    for reason in ("`bad_mac`", "`expired`", "`reused`"):
        assert reason in body, reason


def test_pi14_pi16_configuration_names_the_pool_order_of_worker_spec():
    body = flat(section(CONFIGURATION, "A worker token's pool and the registration proof"))
    assert "GET /worker/spec?pool=<name>" in body
    assert "No token reads the presets of every pool at once." in body
    assert '`placement = "any-capable"`' in body and "`local_only`" in body


def test_pi16_b_configuration_says_which_commands_send_the_pool_query():
    """§13 「PR2」 4번: 그 질의를 싣는 명령(PR3)을 설정 문서가 말한다."""
    body = flat(section(CONFIGURATION, "A worker token's pool and the registration proof"))
    sentence = (
        "`rcm worker`, `rcm worker --check` and `rcm doctor --role worker` send the `pool` of"
        " `worker.toml` as that query"
    )
    assert sentence in body


def test_pi14_changelog_announces_the_pool_filter_and_the_proof():
    unreleased = CHANGELOG.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    body = flat(unreleased)
    heading = "**A worker token reads only its own pool's presets.**"
    assert heading in body
    entry = body.split(heading, 1)[1].split(" - **", 1)[0]
    for words in ("409 pool_mismatch", "403 pair_proof_required", "local_only"):
        assert words in entry, words
    assert "docs/configuration.md#a-worker-tokens-pool-and-the-registration-proof" in entry
    # P3 r1: 그 PR 의 링크(PR1 의 test_pi29 처럼)
    assert "([#295](https://github.com/monocsp/remote_ci_monitor/pull/295))" in entry


def test_pi30_pool_tests_hold_no_secret_shaped_literals_and_only_test_addresses():
    """§8: 시험 값은 실행 중에 만든다(PR1 의 같은 시험을 이 PR 의 시험 파일에)."""
    text = POOL_TESTS.read_text()
    assert not re.search(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text)
    assert not re.search(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", text)
    for ip in re.findall(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text):
        assert ip.startswith(("127.0.0.", "192.0.2.")), ip


def test_pi23_c_g3_configuration_says_the_address_memory_ends_at_a_restart():
    """P6 G3: 다른 주소 재등록 줄은 감지 보조일 뿐이고 그 기억은 메모리에만 있다 — 재시작 뒤 첫
    등록은 비교하지 않는다는 한계를 문서가 말한다."""
    body = flat(section(CONFIGURATION, "A worker token's pool and the registration proof"))
    assert (
        "The server keeps these addresses in memory only, so the first registration after a "
        "restart is not compared." in body
    )


# ── PR3: 짝지은 머신은 토큰을 보내기 전에 서버를 확인한다 ─────────────────────

PR3_SECTION = "A paired machine checks the server before it sends its token"


def test_pi24_configuration_explains_the_check_with_the_words_the_machine_prints():
    """PR3 의 새 절 — 설정 문서가 워커 · 클라이언트가 실제로 찍는 문장과 같은 말을 한다."""
    body = flat(section(CONFIGURATION, PR3_SECTION))
    for words in (
        "`POST /pair/hello`",
        "10 minutes after the last check or when the address behind a name URL changes",
        "It never follows a redirect.",
        "5, 10, 20, 40 and then every 60 seconds",
        "`<data_dir>/pair-state/<pair_id>.json`",
        "the job (or window) stays on the server; the result is unknown here",
        "the coordinator rejected this token (revoked or replaced) — pair again",
        "the server answered 401 without proof from the coordinator",
        # P3 1라운드 MED 3: 빈 server 의 짝지은 워커는 auto 와 같다
        'A paired machine with `server = "auto"` (or an empty `server`)',
        # P3 1라운드 HIGH 2: 코디네이터 doctor 도 짝지은 client.toml 의 토큰 앞에 hello
        "The coordinator's doctor checks the server the same way before it sends the token of a"
        " paired `client.toml`",
    ):
        assert words in body, words
    src = (ROOT / "src" / "remote_ci_monitor" / "client.py").read_text()
    joined = re.sub(r'"\s*\n\s*f?"', "", src)
    for words in (
        "the job (or window) stays on the server; the result is unknown here",
        "the coordinator rejected this token (revoked or replaced) — pair again",
        "the server answered 401 without proof from the coordinator",
    ):
        assert words in joined, words


def test_pi24_changelog_announces_the_check_and_links_pr3():
    unreleased = CHANGELOG.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    body = flat(unreleased)
    heading = (
        '**`server = "auto"` needs a paired machine, and a paired machine checks the server'
        " before it sends its token.**"
    )
    assert heading in body
    entry = body.split(heading, 1)[1].split(" - **", 1)[0]
    assert "docs/configuration.md#a-paired-machine-checks-the-server-before-it-sends-its-token" in (
        entry
    )
    # P3 1라운드 MED 5: 그 PR 의 링크(PR1 · PR2 의 항목처럼)
    assert "([#296](https://github.com/monocsp/remote_ci_monitor/pull/296))" in entry


# ── PR4: rcm pair · rcm setup --pair · 처음 설정 문서(R21 · R23, PI42 d) ─────────

README = (ROOT / "README.md").read_text()
README_KO = (ROOT / "README.ko.md").read_text()
SECOND_MACHINE = "Second build machine (remote worker)"


def sh_blocks(text: str) -> list[str]:
    return re.findall(r"```sh\n(.*?)```", text, re.S)


def test_pi30_every_pr4_mutant_of_the_workplan_is_in_mutcheck():
    spec = importlib.util.spec_from_file_location(
        "mutcheck_m5tc4", ROOT / "scripts" / "mutcheck.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["mutcheck_m5tc4"] = mod
    spec.loader.exec_module(mod)
    by_name = {m.name: m for m in mod.MUTANTS}
    wanted = pr_mutants_in_workplan("PR4")
    assert len(wanted) == 10, sorted(wanted)
    assert wanted <= set(by_name), sorted(wanted - set(by_name))
    own = ("tests/test_cli_pair.py::", "tests/test_setup_pair.py::")
    for name in wanted:  # 그 PR 의 시험(V1-7)
        assert all(t.startswith(own) for t in by_name[name].tests), name


def test_pi42_d_configuration_second_machine_pairs_first():
    """PI42 (d): 「Second build machine」 의 첫 블록은 `rcm pair --worker` → `rcm setup --role
    worker --pair` 순서이고, `rcm init worker` 는 미완성 틀로 소개한다."""
    sec = section(CONFIGURATION, SECOND_MACHINE)
    first = sh_blocks(sec)[0]
    assert "rcm pair --worker" in first and "rcm setup --role worker --pair" in first, first
    assert first.index("rcm pair --worker") < first.index("rcm setup --role worker --pair")
    commands = [ln for ln in first.splitlines() if ln.startswith("rcm ")]
    assert not any(ln.startswith(("rcm init worker", "rcm token add")) for ln in commands), first
    body = flat(sec)
    assert "the file is an unfinished template" in body
    assert "comes in a later release" not in body  # 「Finding the server」 가 그 약속을 지웠다
    assert "pair it with `rcm pair --worker` and `rcm setup --role worker --pair`" in body


@pytest.mark.parametrize(
    ("text", "unfinished"),
    [(README, "unfinished template"), (README_KO, "미완성 틀")],
    ids=["README", "README.ko"],
)
def test_pi42_d_readme_first_setup_pairs_another_machine_first(text, unfinished):
    """README 의 「First run」 은 sh 블록 하나 · 40줄로 잠겨 있다(tests/test_docs_m5t.py). 두 번째
    머신을 붙이는 처음 설정 블록은 「Build machine」 의 끝, 「A second machine」 단락에 있다."""
    sec = section(text, "Build machine (3 commands)")
    blocks = [b for b in sh_blocks(sec) if "rcm pair --worker" in b]
    assert len(blocks) == 1, sec
    assert blocks[0].index("rcm pair --worker") < blocks[0].index("rcm setup --role worker --pair")
    assert "rcm init worker" in sec and unfinished in sec


def test_r21_readme_session_machine_has_both_ways_and_no_never_api():
    """R21: 토큰을 내주는 API(짝짓기 교환)가 생겼다 — 「there will not be one」 을 지우고 수동
    토큰과 짝짓기 두 길을 적는다. 토큰을 든 짝짓지 않은 클라이언트는 URL 이 있어야 한다(A7)."""
    for text in (README, README_KO):
        sec = section(text, "Session machine (3 commands)")
        assert "rcm pair --client" in sec and "rcm setup --role client --pair" in sec
        assert "rcm token add" in sec
    en = flat(section(README, "Session machine (3 commands)"))
    assert "there will not be one" not in en and "no API that hands a token out" not in en
    assert "A client that holds a token without pairing needs the server's URL" in en
    ko = flat(section(README_KO, "Session machine (3 commands)"))
    assert "앞으로도 두지 않는다" not in ko and "토큰을 내주는 API 는 없고" not in ko
    assert "짝짓지 않은 채 토큰을 든 클라이언트는 `client.toml` 에 서버 URL 이 있어야 한다" in ko


def test_r23_configuration_client_example_says_auto_needs_pairing():
    want = (
        'server = "http://macmini.local:8787"   # or "auto" with a paired client '
        "(rcm setup --role client --pair) — a token without pairing needs the URL"
    )
    assert want in CONFIGURATION
    assert 'leave empty (or "auto") to find the server on this network' not in CONFIGURATION


def test_pi43_configuration_quotes_the_sentences_setup_prints():
    from remote_ci_monitor import setup

    body = flat(section(CONFIGURATION, SECOND_MACHINE))
    for words in (
        setup.PAIR_CODE_SHAPE,
        setup.PAIR_WRONG_OR_USED,
        setup.PAIR_RESTART,
        "answered but does not know this code — it is not the coordinator that showed it; "
        "nothing was saved",
        "does not support pairing — upgrade rcm on the coordinator (or check the URL)",
        "no answer after the request was sent — a token may have been issued:",
        "cannot reach <URL> — nothing was sent",
        "set `public_url` on the coordinator, then run `rcm worker --check`",
    ):
        assert words in body, words
    assert setup.PAIR_NO_ANSWER.startswith("no answer after the request was sent — a token may")


def test_pr4_changelog_announces_setup_pair_and_the_token_list_columns():
    unreleased = flat(CHANGELOG.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0])
    assert "**`rcm setup --role worker --pair` and `rcm setup --role client --pair`.**" in (
        unreleased
    )
    assert "**`rcm token list` shows `pool` and `paired from`**" in unreleased
    assert "docs/configuration.md#second-build-machine-remote-worker" in unreleased
