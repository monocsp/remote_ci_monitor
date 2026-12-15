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


def anonymous_writes_table(text: str = WORKPLAN) -> dict[str, set[tuple[str, str]]]:
    """§4.7 「익명 쓰기」 표 — `read_auth` 마다 (메서드, 라우트). 경로 변수는 `1` 로 채운다."""
    out: dict[str, set[tuple[str, str]]] = {}
    for line in section(text, "4.7 얼리는 계약").splitlines():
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
    # M5w 가 익명 쓰기 둘을 더했다 — 받는 집합은 m5tc 표 ∪ M5w 표다(docs/m5w-workplan.md §4.7)
    want = anonymous_writes_table()
    m5w = anonymous_writes_table((ROOT / "docs" / "m5w-workplan.md").read_text())
    assert set(m5w) == {"none", "basic"}
    for read_auth, routes in m5w.items():
        want[read_auth] = want.get(read_auth, set()) | routes
    assert want == probe.ANON_ACCEPTED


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
    unreleased = _m5tc_section()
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
    unreleased = _m5tc_section()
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
    unreleased = _m5tc_section()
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


#: README 두 판의 팀 설정 절 제목
TEAM_SETUP = {"README": "Set it up for your team", "README.ko": "팀에서 쓰도록 설정하기"}


@pytest.mark.parametrize(
    ("name", "text"), [("README", README), ("README.ko", README_KO)], ids=["README", "README.ko"]
)
def test_pi42_d_readme_team_setup_pairs_another_machine_first(name, text):
    """README 가 두 번째 머신을 붙이는 길은 짝짓기뿐이다. 「Set it up for your team」 의 3단계
    블록이 `rcm pair --worker` → `rcm setup --role worker --pair` 순서이고, `rcm init worker` 는
    없다."""
    blocks = [b for b in sh_blocks(section(text, TEAM_SETUP[name])) if "rcm pair --worker" in b]
    assert len(blocks) == 1, name
    assert blocks[0].index("rcm pair --worker") < blocks[0].index("rcm setup --role worker --pair")
    assert "rcm init worker" not in text, name


@pytest.mark.parametrize(
    ("rel", "unfinished"),
    [("docs/usage.md", "unfinished template"), ("docs/usage.ko.md", "미완성 틀")],
    ids=["usage", "usage.ko"],
)
def test_pi42_d_usage_section_11_calls_init_worker_an_unfinished_template(rel, unfinished):
    """PI42 (d): 사용 안내 11절도 짝짓기를 먼저 보이고 `rcm init worker` 는 미완성 틀로 소개한다."""
    sec = numbered_section((ROOT / rel).read_text(), 11)
    first = sh_blocks(sec)[0]
    assert first.index("rcm pair --worker") < first.index("rcm setup --role worker --pair"), first
    body = flat(sec)
    assert "`rcm init worker`" in body and unfinished in body, rel
    assert body.index("rcm setup --role worker --pair") < body.index("`rcm init worker`"), rel


@pytest.mark.parametrize(
    ("name", "text"), [("README", README), ("README.ko", README_KO)], ids=["README", "README.ko"]
)
def test_r21_readme_has_both_ways_and_no_never_api(name, text):
    """R21: 토큰을 내주는 API(짝짓기 교환)가 생겼다. README 는 혼자 써 볼 때의 수동 토큰과 팀에서
    쓰는 짝짓기 두 길을 다 보이고 「there will not be one」 은 없다. 두 길의 설명과 「토큰을 든
    짝짓지 않은 클라이언트는 URL 이 있어야 한다」(A7)는 사용 안내 3절에 있다
    (`test_pi51_usage_guides_have_both_ways_and_no_never_api`)."""
    team = section(text, TEAM_SETUP[name])
    assert "rcm pair --client" in team and "rcm setup --role client --pair" in team, name
    quick = section(text, {"README": "Quick start", "README.ko": "5분 만에 써 보기"}[name])
    assert "rcm token add" in quick and "RCM_TOKEN" in quick, name
    for never in (
        "there will not be one",
        "no API that hands a token out",
        "앞으로도 두지 않는다",
        "토큰을 내주는 API 는 없고",
    ):
        assert never not in flat(text), (name, never)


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
    unreleased = flat(_m5tc_section())
    assert "**`rcm setup --role worker --pair` and `rcm setup --role client --pair`.**" in (
        unreleased
    )
    assert "**`rcm token list` shows `pool` and `paired from`**" in unreleased
    assert "docs/configuration.md#second-build-machine-remote-worker" in unreleased


# ── PR5: 짝짓기 · 서버 신원 운영 문서(PI29 · PI51, R10 · R11 · R21~R23, §9 「운영 문서(PR5)」) ──

OPERATING = (ROOT / "docs" / "operating.md").read_text()
USAGE = (ROOT / "docs" / "usage.md").read_text()
USAGE_KO = (ROOT / "docs" / "usage.ko.md").read_text()
PAIR_OPS = "Pairing and the server's identity"
PAIR_STATE_SRC = (ROOT / "src" / "remote_ci_monitor" / "pair_state.py").read_text()
REMOTE_WORKER_SRC = (ROOT / "src" / "remote_ci_monitor" / "remote_worker.py").read_text()
DOCTOR_SRC = (ROOT / "src" / "remote_ci_monitor" / "doctor.py").read_text()


def joined_src(text: str) -> str:
    """이어 붙인 문자열 조각을 하나로 읽는다(줄을 넘는 문장을 grep 하려고)."""
    return re.sub(r'"\s*\n\s*f?"', "", text)


def h2_section(text: str, heading: str) -> str:
    """`## heading` 부터 다음 `## ` 앞까지(아래 `###` 는 포함)."""
    m = re.search(rf"^## {re.escape(heading)}\s*$", text, re.M)
    assert m, f"no heading {heading!r}"
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def numbered_section(text: str, n: int) -> str:
    m = re.search(rf"^## {n}\. .*$", text, re.M)
    assert m, n
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def _m5tc_section() -> str:
    """릴리스 뒤에는 M5t-c 항목이 `[Unreleased]` 가 아니라 그 버전의 절(0.13.0)에 있다 —
    `[Unreleased]` 부터 M5t-c 앞의 마지막 판 `[0.12.0]` 절 앞까지를 본다(test_docs_m5tb 와
    같은 꼴)."""
    start = CHANGELOG.index("## [Unreleased]")
    return CHANGELOG[start : CHANGELOG.index("\n## [0.12.0]", start + 1)]


def unreleased() -> str:
    return _m5tc_section()


def test_pi29_operating_pairing_section_has_the_key_reset_and_restart_rules():
    """PI29: `docs/operating.md` 에 `pair.key` · 키가 없을 때의 기동 거절 · 신원 재설정(폐기 → 키
    삭제 → 시작 → 다시 짝짓기) · `data_dir` 초기화 뒤 다시 짝짓기 · Docker 와 프록시의
    `public_url` · 확실한 거절 뒤 서비스가 되살리지 않는다는 것이 있다."""
    body = flat(h2_section(OPERATING, PAIR_OPS))
    for words in (
        "`<data_dir>/pair.key`",
        "Back `pair.key` up together with the database",
        "pair.key is missing but N paired tokens are still active",
        "A fresh `data_dir`",
        "rcm setup --role worker --pair --force",
        "`public_url`",
        "421 host_not_this_server",
        "port 443",
        "the service will not restart it",
        "Copying a `data_dir` with its `pair.key` to a second running server is not supported",
    ):
        assert words in body, words
    # 재설정 순서: 멈춤 → 폐기(paired from 으로 찾는다) → 키 지움 → 시작 → 다시 짝짓기
    reset = flat(section(OPERATING, "Resetting the server's identity"))
    order = [
        "Stop the server's service",
        "`paired from`",
        "`rcm token revoke <name>`",
        "Remove `<data_dir>/pair.key`",
        "Start the service",
        "`rcm pair --worker`",
    ]
    at = [reset.index(w) for w in order]
    assert at == sorted(at), list(zip(order, at, strict=True))
    # 문서가 인용하는 문장을 워커가 실제로 찍는다
    assert '_NOT_RESTARTED = "(stopping after running jobs; the service will not restart it)"' in (
        REMOTE_WORKER_SRC
    )


def test_pi29_operating_warns_before_a_restore_or_a_revoke_and_after_replace():
    """§9 남는 위험(운영 문서 PR5): DB 복원 · 실수한 `rcm token revoke` 는 진짜 거절(J6)이고,
    `--replace` 뒤 옛 워커는 다시 시도하며 서비스를 다시 띄워야 하고, 경로 접두를 떼는 프록시
    뒤에서는 폐기한 워커를 손으로 멈춘다."""
    body = flat(h2_section(OPERATING, PAIR_OPS))
    for words in (
        "Before you restore the database or revoke a paired token, find the worker that uses it",
        "is a real refusal",
        "pair it again",
        "restart the worker service — a running worker still holds the old token",
        "if this worker was paired again (--replace), restart the service",
        "a proxy that strips a path prefix",
        "stop that worker by hand",
        "(not proved by the coordinator)",
    ):
        assert words in body, words
    rw = joined_src(REMOTE_WORKER_SRC)
    assert "if this worker was paired again (--replace), restart the service; retrying" in rw
    from remote_ci_monitor import setup

    assert setup.PAIR_RESTART == (
        "restart the worker service — a running worker still holds the old token"
    )


def test_pi29_operating_explains_the_state_file_last_terminal_exited_and_sudo():
    """상태 파일의 `last_terminal` · `exited` 읽는 법과, `sudo` 로 남의 워커를 보면 「cannot read」
    (모름)인 까닭(§4.3 읽는 표 2번 행, 문서 PR5)."""
    body = flat(section(OPERATING, "Reading a paired worker's state file"))
    for words in (
        "`<data_dir>/pair-state/<pair_id>.json`",
        "`last_terminal`",
        "`exited`",
        "only a successful registration clears it",
        "`sudo`",
        "owned by the user who reads it",
        "sudo -u <user> rcm worker --check",
    ):
        assert words in body, words
    src = joined_src(PAIR_STATE_SRC)
    for words in (
        "no paired worker has run with this config yet",
        "cannot read the worker's state file",
        "the worker stopped at",
        "the worker is not running (stopped at",
        "(not proved by the coordinator)",
        "is not running",
        "not updated for",
    ):
        assert words in body, words
        assert words in src, words


def test_pi29_operating_doctor_has_the_pairing_key_and_no_question_for_auto():
    """§13 PR3 30: `docs/operating.md:531` 과 doctor 키 표(짝짓기 상태 키)는 PR5 가 고친다."""
    doctor = section(OPERATING, "Check a machine before you use it: `rcm doctor`")
    row = next((ln for ln in doctor.splitlines() if ln.startswith("| `pairing` |")), None)
    assert row, "the doctor --json key table has no `pairing` row"
    keys = re.search(r"self\.pairing: dict\[str, Any\] = \{(.*?)\}", DOCTOR_SRC, re.S)
    assert keys
    for key in re.findall(r'"([a-z_]+)":', keys.group(1)):
        assert f"`{key}`" in row, key
    server_row = next(ln for ln in doctor.splitlines() if ln.startswith("| `server` |"))
    for state in ("not verified", "not checked"):
        assert f"`{state}`" in server_row, state
        assert f'"{state}"' in DOCTOR_SRC, state
    body = flat(doctor)
    assert "now asks before it talks to the server it found" not in body
    assert "A server found by mDNS gets no request before you confirm it in a terminal;" not in body
    assert "a paired machine asks nobody" in body


def test_r10_operating_says_a_followed_paired_worker_checks_the_server_again():
    """R10: 짝지은 `auto` 워커가 찾은 주소를 따라간 자식에 넘기면 자식도 첫 토큰 요청 전에 hello
    한다. 짝짓지 않은 `auto` 는 찾기 전에 거절되므로 넘길 것이 없다."""
    body = flat(section(OPERATING, "Remote workers"))
    assert "the address found over mDNS is handed to the restarted process" in body
    assert "which checks the server again before its first token request" in body
    assert "An unpaired `auto` worker is refused before it looks" in body


def test_pi29_security_notes_name_the_two_anonymous_pair_writes():
    """R1 · PI20: 익명 쓰기 둘. 운영 문서의 「Every write … needs a bearer token」 문장 옆에 예외를
    적는다."""
    body = flat(h2_section(OPERATING, "Security notes"))
    assert "`POST /pair/hello`" in body and "`POST /pair/exchange`" in body
    # 익명 쓰기는 로그인 표 교환 · knock 이 더해져 둘이 아니다 — 수를 적지 않는다(batch-1 항목 6)
    assert "A few writes take no token." in body
    assert "Two writes take no token." not in body


def test_pi29_a_korean_document_names_the_two_anonymous_pair_writes():
    """R1 · PI20 의 한국어 판 — 토큰 없이 받는 쓰기 둘을 한국어 문서 어딘가가 말한다."""
    from test_docs_m5 import korean_docs

    ko = korean_docs()
    for route in ("`POST /pair/hello`", "`POST /pair/exchange`"):
        assert route in ko, f"no Korean document names {route}"


@pytest.mark.parametrize(
    ("text", "gone", "both", "url_needed"),
    [
        (
            USAGE,
            ("no API hands one out", "never will be", "leave this line out on the same network"),
            ("rcm pair --client", "rcm setup --role client --pair", "rcm token add"),
            "A client that holds a token without pairing needs the server's URL",
        ),
        (
            USAGE_KO,
            ("토큰을 내주는 API 는 없다", "앞으로도 그렇다", "같은 네트워크면 이 줄은 빼도 된다"),
            ("rcm pair --client", "rcm setup --role client --pair", "rcm token add"),
            "짝짓지 않은 채 토큰을 든 클라이언트는 `client.toml` 에 서버 URL 이 있어야 한다",
        ),
    ],
    ids=["usage", "usage.ko"],
)
def test_pi51_usage_guides_have_both_ways_and_no_never_api(text, gone, both, url_needed):
    """PI51 · R22: 토큰을 든 클라이언트에게 `server` 를 비우라는 문장마다 짝짓기나 명시 URL 을 함께
    말하고, 「토큰을 내주는 API 는 없다」 문장이 없으며, 수동 토큰과 짝짓기 두 길이 함께 있다."""
    sec = numbered_section(text, 3)
    body = flat(sec)
    for words in gone:
        assert words not in flat(text), words
    for words in both:
        assert words in body, words
    assert url_needed in body
    leave_out = re.compile(r"leave `server` (out|empty)|`server` 를 (아예 빼|비우)")
    for para in re.split(r"\n\s*\n", sec):
        if leave_out.search(para):
            assert re.search(r"pair|짝", para), flat(para)


@pytest.mark.parametrize(
    ("text", "more"),
    [(USAGE, "More machines"), (USAGE_KO, "머신 더 붙이기")],
    ids=["usage", "usage.ko"],
)
def test_r11_usage_adds_a_worker_by_pairing_first(text, more):
    """R11 · 결정 316: 처음 설정의 정본은 `rcm pair --worker`(코디네이터) + `rcm setup --role worker
    --pair --server URL`(워커). `rcm init worker` 는 미완성 틀이다. 짝짓지 않는 길도 남긴다."""
    sec = numbered_section(text, 11)
    first = sh_blocks(sec)[0]
    assert "rcm pair --worker" in first and "rcm setup --role worker --pair" in first, first
    assert first.index("rcm pair --worker") < first.index("rcm setup --role worker --pair")
    assert not re.search(r'^rcm init worker\s+#.*server = "auto"', sec, re.M), sec
    assert "rcm token add mbp --worker" in sec  # 짝짓지 않는 길
    getting = section(text, more)
    assert "rcm pair --worker" in getting and "rcm setup --role worker --pair" in getting
    assert "rcm pair --client" in getting and "rcm setup --role client --pair" in getting


@pytest.mark.parametrize(
    ("text", "gone"),
    [
        (USAGE, "A worker picks by name instead"),
        (USAGE_KO, "워커는 이름으로 고른다"),
        (CONFIGURATION, "A worker chooses among several by name"),
        (CONFIGURATION, "Several: the one whose advertised name equals `server_name`"),
    ],
    ids=["usage", "usage.ko", "configuration-client", "configuration-finding"],
)
def test_a2_docs_do_not_say_server_name_picks_the_server(text, gone):
    """A2 · §13 PR3 9: 짝지은 `auto` 워커는 찾은 후보마다 hello 하고 `server_name` 을 보지 않는다.
    짝짓지 않은 `auto` 워커는 찾기 전에 거절된다(A1) — `server_name` 이 서버를 고르는 길은 없다."""
    assert gone not in flat(text)


def test_pr5_configuration_drops_the_later_release_promise_and_links_the_ops_section():
    body = flat(section(CONFIGURATION, "The server's identity key: `pair.key`"))
    assert "the commands that use them come in a later release" not in body
    assert "operating.md#pairing-and-the-servers-identity" in body


def test_pr5_changelog_links_pr4_and_says_what_replaced_the_0_11_0_question():
    """§6 16: `[Unreleased]` 정리 — F49 의 #268 항목(0.11.0 의 `rcm worker --check` 확인 질문)과
    결정 315 를 맞추고, PR4 항목에 PR 링크를 단다. 나오지 않을 약속(「come later」)을 지운다."""
    body = flat(unreleased())
    assert "The `rcm pair` and `rcm setup --pair` commands come later." not in body
    for heading in (
        "**`rcm pair --worker` and `rcm pair --client`.**",
        "**`rcm setup --role worker --pair` and `rcm setup --role client --pair`.**",
        "**`rcm token list` shows `pool` and `paired from`**",
    ):
        entry = body.split(heading, 1)[1].split(" - **", 1)[0]
        assert "([#299](https://github.com/monocsp/remote_ci_monitor/pull/299))" in entry, heading
    heading = (
        '**`server = "auto"` needs a paired machine, and a paired machine checks the server'
        " before it sends its token.**"
    )
    entry = body.split(heading, 1)[1].split(" - **", 1)[0]
    assert "0.11.0" in entry
    assert "[#268](https://github.com/monocsp/remote_ci_monitor/pull/268)" in entry
    assert "asks nobody" in entry


# ── PR5 P3 1라운드: 검증자 둘의 지적(MED 1 · LOW 4) ──────────────────────────────

CLI_SRC = (ROOT / "src" / "remote_ci_monitor" / "cli.py").read_text()
STORE_SRC = (ROOT / "src" / "remote_ci_monitor" / "store.py").read_text()
SETUP_SRC = (ROOT / "src" / "remote_ci_monitor" / "setup.py").read_text()


@pytest.mark.parametrize(
    "heading",
    [
        "Resetting the server's identity",
        "Before you restore the database or revoke a token",
        "A paired worker that stopped for good",
    ],
)
def test_pr5_p3r1_1_pairing_again_names_the_taken_name_and_replace(heading):
    """P3 1라운드 MED 1: 폐기한 토큰도 이름을 쥔다(`store.token_row` 는 폐기된 행도 찾는다). 같은
    호스트를 기본 이름으로 다시 짝지으면 `409 name_taken` 이다. 문서는 `--name <새 이름>` 이나
    `--name <옛 이름> --replace` 를 말한다 — `--replace` 의 UPDATE 는 `revoked_at` 을 지운다."""
    body = flat(section(OPERATING, heading))
    assert "409 name_taken" in body, heading
    assert "--replace" in body, heading
    assert "--name" in body, heading
    # 문서가 기대는 코드: 이름은 폐기 뒤에도 행이 쥐고, --replace 는 폐기된 행도 되살려 바꾼다
    assert "이름은 폐기된 뒤에도 행이 점유한다" in STORE_SRC
    assert "created_at=?, revoked_at=NULL WHERE name=? AND kind=?" in STORE_SRC
    assert "pick another --name, " in CLI_SRC and "or add --replace to give that name" in CLI_SRC


def test_pr5_p3r1_1_reset_step_6_pairs_with_the_old_name_replaced():
    """6단계의 명령 자체가 이름 충돌을 피한다(`--name <name> --replace`)."""
    reset = flat(section(OPERATING, "Resetting the server's identity"))
    assert "rcm pair --worker --name <name> --replace" in reset
    assert "the coordinator already has a token named" in reset
    assert "the coordinator already has a token named '{name}' — on the coordinator" in (
        joined_src(SETUP_SRC)
    )


def test_pr5_p3r1_2_configuration_says_a_token_client_needs_pairing_for_auto():
    """P3 1라운드 LOW 2: 「remove the line or set `server = "auto"` by hand」 옆에 짝짓기 단서 —
    토큰을 든 짝짓지 않은 클라이언트는 그 설정에서 종료 2(A7, `cli.py` 의 `_resolve_server`)."""
    body = flat(CONFIGURATION)
    at = body.index('remove the line or set `server = "auto"` by hand to use discovery')
    near = body[at : at + 400]
    assert "rcm setup --role client --pair" in near, near
    assert "exit 2" in near, near
    assert 'server = "auto" with a token needs a paired client' in near, near
    assert 'server = "auto" with a token needs a paired client' in joined_src(CLI_SRC)


def test_pr5_p3r1_3_server_name_change_rule_says_it_does_not_choose():
    """P3 1라운드 LOW 3: 짝지은 `auto` 워커는 `server_name` 으로 서버를 고르지 않는다. 그래도
    세션 폴더의 주인 키에는 들어 있어(`remote_worker.owner_of`) 바꾸는 규칙은 그대로다."""
    body = flat(OPERATING)
    at = body.index("Change a worker's `server` or `server_name` only while it runs no job")
    near = body[at : at + 600]
    assert "does not use `server_name` to choose" in near, near
    assert "{config.server_name}" in REMOTE_WORKER_SRC.split("def owner_of", 1)[1][:600]


def test_pr5_p3r1_4_state_file_table_has_the_not_registered_and_proof_retry_rows():
    """P3 1라운드 LOW 4: 읽는 표에 코드의 두 행 — `verified` + 등록 `none`(warn · undecided),
    `retrying` + `proof_expired` · `proof_reused`(warn · undecided)."""
    table = flat(section(OPERATING, "Reading a paired worker's state file"))
    assert "warn `verified — not registered yet`" in table
    assert "`proof_expired` or `proof_reused`" in table
    assert "the coordinator rejected the pairing proof (expired) — registering again" in table
    src = joined_src(PAIR_STATE_SRC)
    assert '"verified — not registered yet"' in src
    assert 'registration == "retrying" and reason in ("proof_expired", "proof_reused")' in src
    # 표의 순서는 코드의 판정 순서다: 확인 · 등록 → 거절 → 이 두 행 → failing
    order = [
        "`verified` and `registered`",
        "retrying after a refusal",
        "`verified`, registration `none`",
        "| `failing` |",
    ]
    at = [table.index(w) for w in order]
    assert at == sorted(at), list(zip(order, at, strict=True))


def test_pr5_p3r1_5_tokenless_discovery_client_says_not_following_only_on_another_version():
    """P3 1라운드 LOW 5: 토큰 없는 `auto` 클라이언트는 따라가지 않는다. `not following v…` 줄은
    찾은 서버의 버전이 설치된 것과 다를 때만 찍는다(`cli.py` 의 `seen != __version__`)."""
    body = flat(section(OPERATING, "Security: the session runs the server's code"))
    assert "does not run that server's client at all" not in body
    assert "only when that server's version differs from the installed one" in body
    assert "if seen and seen != __version__:" in CLI_SRC
