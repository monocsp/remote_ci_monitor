"""M5u 문서 잠금 — Rust 워커의 전환 · 되돌리기 · 거절 · 서명 · Local Network(docs/m5u-workplan.md
§5 PR7 · RW25 · F45 · F70 · 결정 366 · 374 · 377 · 383 · 390).

문서가 코드와 같은 이름 · 같은 문장을 말하는지 본다. 문장은 코드나 벡터에서 읽어 와 대조한다 —
코드가 바뀌면 문서도 바뀌어야 초록이다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from remote_ci_monitor import cli, doctor, worker_launch
from remote_ci_monitor.capabilities import WORKER_IMPLS

ROOT = Path(__file__).resolve().parents[1]
OPERATING = (ROOT / "docs" / "operating.md").read_text()
CONFIGURATION = (ROOT / "docs" / "configuration.md").read_text()
CHANGELOG = (ROOT / "CHANGELOG.md").read_text()
REFUSED_VECTOR = ROOT / "tests" / "vectors" / "worker" / "refused.json"
WORKER_RS = (ROOT / "rust" / "rcmw" / "src" / "worker.rs").read_text()
CLIENT_RS = (ROOT / "rust" / "rcmw" / "src" / "client.rs").read_text()
ANCHOR = "the-rust-worker-experimental"


def section(text: str, heading: str) -> str:
    """`## heading` 또는 `### heading` 의 몸 — 같은 깊이 이하의 다음 머리까지."""
    m = re.search(rf"^(#{{2,4}}) {re.escape(heading)}\s*$", text, re.M)
    assert m, f"no heading {heading!r}"
    depth = len(m.group(1))
    rest = text[m.end() :]
    nxt = re.search(rf"^#{{2,{depth}}} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def flat(text: str) -> str:
    return " ".join(text.split())


def slug(heading: str) -> str:
    """GitHub 의 머리 앵커 — 소문자, 글자 · 숫자 · 공백 · `-` 만 두고 공백은 `-`."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


RUST = section(OPERATING, "The Rust worker (experimental)")


def test_the_operating_section_has_the_anchor_configuration_points_at():
    assert slug("The Rust worker (experimental)") == ANCHOR
    assert f"(operating.md#{ANCHOR})" in CONFIGURATION


def test_f70_the_worker_chapter_names_the_rust_worker():
    # 설정 문서의 워커 절(두 번째 머신)이 Rust 워커를 말하고 운영 절로 보낸다(F70)
    body = section(CONFIGURATION, "Second build machine (remote worker)")
    start = body.index("**The Rust worker (experimental).**")
    para = body[start : body.index("\n\n", start)]
    assert 'implementation = "rust"' in para and "`rcmw`" in para, para
    assert f"](operating.md#{ANCHOR})" in para


def test_f70_a_korean_document_names_the_rust_worker():
    # 한국어 문서 어딘가가 Rust 워커를 켜는 키와 이름을 말하고 운영 절로 보낸다(F70)
    from test_docs_m5 import korean_docs

    ko = korean_docs()
    for word in ('implementation = "rust"', "rcmw", f"operating.md#{ANCHOR}"):
        assert word in ko, f"no Korean document has {word!r} (the Rust worker)"


def test_rw24_the_switch_steps_name_the_rows_and_lines_the_code_prints():
    raw = section(OPERATING, "Switching a worker to Rust")
    body = flat(raw)
    assert 'implementation = "rust"' in body and "rust_binary" in body
    assert "RCM_WORKER_IMPLEMENTATION" in body and "RCM_WORKER_RUST_BINARY" in body
    assert "`PATH` is never searched" in body
    assert f"`{doctor.IMPL_ROW}`" in body and f"`{worker_launch.CHECK_ROW}`" in body
    assert "rust · <path> · v<version> · <target> · sha256 <hash>" in body
    assert "rcm doctor --role worker" in body
    # `rcm machines --machine` 의 줄은 코드가 찍는 그 꼴이다
    shown = cli._machine_detail({"id": "w", "worker_impl": "rust"})
    assert "impl     rust" in shown and "`impl     rust`" in raw
    assert '`"worker_impl": "rust"`' in body
    assert "worker_impl" in CONFIGURATION and "`impl     rust`" in CONFIGURATION
    assert WORKER_IMPLS == ("rust", "python")


def test_rw25_going_back_is_one_key_and_a_restart_with_no_automatic_fallback():
    body = flat(section(OPERATING, "Going back to the Python worker"))
    assert 'implementation = "python"' in body and "restart the service" in body
    assert "`python (RCM_WORKER_IMPLEMENTATION)`" in body
    assert "same `data_dir`" in body
    assert "no automatic fallback" in body
    assert "The server needs no change" in body


def test_the_refused_configurations_quote_the_gate_line():
    body = section(OPERATING, "What the Rust worker refuses")
    line = f'rcm: server = "auto" {worker_launch.REFUSED_TAIL}'
    assert line in body
    assert line.removeprefix("rcm: ") in flat(CONFIGURATION)
    for name in sorted(worker_launch.RUST_REFUSED_KEYS):
        assert f"`{name}`" in body, name
    assert "`https://`" in body and 'server = ""' in body


def test_the_redirect_line_is_the_one_rcmw_logs():
    rows = json.loads(REFUSED_VECTOR.read_text())
    lines = [r["log_once_a_minute"] for r in _rows(rows) if "log_once_a_minute" in r]
    line = next(x for x in lines if x.startswith("server answered 301 "))
    assert line in section(OPERATING, "What the Rust worker refuses")
    assert line in flat(CONFIGURATION)


def _rows(doc):
    if isinstance(doc, list):
        for item in doc:
            yield from _rows(item)
    elif isinstance(doc, dict):
        yield doc
        for value in doc.values():
            if isinstance(value, (list, dict)):
                yield from _rows(value)


def test_signing_and_the_quarantine_fix_match_the_check_row():
    body = flat(section(OPERATING, "Signing and the quarantine attribute"))
    assert "ad-hoc" in body and "not notarized" in body
    assert doctor.QUARANTINE == "com.apple.quarantine"
    assert f"xattr -d {doctor.QUARANTINE} <path to rcmw>" in body
    # 점검 행이 내는 고치는 법도 같은 명령이다
    assert f"xattr -d {doctor.QUARANTINE} /x/rcmw" in doctor._quarantine_fix(Path("/x/rcmw"))


def test_f45_rw29_local_network_names_rcmw_as_measured():
    # F45 의 「—」 를 PR8 실기가 채웠다(RW29-a-probe · RW29-a-entry,
    # docs/acceptance/reports/2026-11-30-m5u-acceptance.md) — 「아직 못 잼」 문장은 사라진다
    body = flat(section(OPERATING, "Local Network permission"))
    assert "EHOSTUNREACH" in body and "No route to host" in body
    assert "has not been measured yet" not in body
    assert "LocalNetwork: found bundle id rcmw by PID" in body
    assert "No route to host (os error 65)" in body
    # 같은 Mac 의 서버는 LAN 주소여도 lo0 로 가서 권한과 상관없다
    assert "`lo0`" in body
    assert "allow `rcmw` in System Settings ▸ Privacy & Security ▸ Local Network" in body
    assert "restart the worker" in body
    # 허용한 뒤의 등록은 사람 손이 필요해 재지 못했다(RW29-a-allow SKIP) — 문서가 그렇다고 말한다
    assert "not been checked" in body
    # 문서에 적은 로그 줄은 rcmw 가 쓰는 꼴 그대로다
    line = "register: cannot reach <server>: No route to host (os error 65) — retrying in 5s"
    assert line in body
    assert 'format!("register: {} — retrying in {}s"' in WORKER_RS
    assert 'format!("cannot reach {}: {e}", self.server)' in CLIENT_RS
    # 서비스 절의 일반 문장(「서비스 파일에 적힌 인터프리터」)도 Rust 워커의 항목을 말한다
    service = flat(section(OPERATING, "Run as a service"))
    assert "a Rust worker's entry is `rcmw`" in service


def test_rw29_a_docs_claim_only_what_the_run_measured():
    # P3 1라운드(A1 · A2 · B8): 실기는 허용하기 전의 실패만 쟀다. 허용한 Python 의
    # 권한이 넘어가는지와 다른 머신의 서버로 가는 등록은 재지 않았다 — 게이트웨이로 간
    # 연결 한 번에서 미룬 것이다
    body = flat(section(OPERATING, "Local Network permission"))
    assert "does not carry the permission over" not in body
    assert "inferred from that one connection to the LAN's gateway" in body
    assert "a worker with its server on another machine was not run" in body
    bullet = next(b for b in CHANGELOG.split("\n- ") if "Local Network entry a Rust worker" in b)
    bullet = flat(bullet)
    assert "until it was allowed" not in bullet
    assert "which had not been allowed" in bullet
    assert "the run did not allow it" in bullet


def test_rw29_a_entry_docs_rest_on_the_kernel_line_not_the_unbound_lookup():
    # 다시 돈 실기(live-0b89cfaa)의 RW29-a-entry 는 UNKNOWN 이다: LocalNetwork 줄에는 PID 가 없고
    # 탐침 동안 다른 rcmw 프로세스가 떠 있었다. 권한 주체의 근거는 이 서비스의 PID 가 적힌
    # NECP 줄이다 — 문서는 LocalNetwork 줄을 이 서비스의 것이라고 말하지 않는다
    body = flat(section(OPERATING, "Local Network permission"))
    assert "the system log said `LocalNetwork: found bundle id rcmw by PID`, and" not in body
    assert "the kernel log named the service's process `rcmw`" in body
    assert "was not tied to the service" in body
    bullets = CHANGELOG.split("\n- ")
    bullet = flat(next(b for b in bullets if "Local Network entry a Rust worker" in b))
    assert "a test service on macOS 27 logged `LocalNetwork" not in bullet
    assert "the kernel named the test service's process `rcmw`" in bullet


def test_pr4_77_the_lane_death_line_and_exit_one_are_documented_as_they_are():
    # 레인이 죽을 때의 종료 1 은 오너 확인 전이다(§13 PR4 77) — 문서는 지금 코드 그대로를 적는다
    assert '"lane {lane}: panic outside a job — stopping the worker (exit {EXIT_LANE_PANIC})"' in (
        WORKER_RS
    )
    assert re.search(r"const EXIT_LANE_PANIC: i32 = 1;", WORKER_RS)
    assert "lane N: panic outside a job — stopping the worker\n(exit 1)" in CONFIGURATION or (
        "lane N: panic outside a job — stopping the worker (exit 1)" in flat(CONFIGURATION)
    )


def test_rw25_p6_g3_going_back_drains_first_and_rereads_a_changed_service_file():
    # P6 G3 — 되돌리기도 전환 1단계처럼 잡이 없을 때까지 기다린다. 바이너리가 죽어 돌아가는 경우는
    # 드레인할 워커가 없다. 서비스 파일의 env 를 바꿨으면 재시작만으로는 다시 읽지 않는다
    body = flat(section(OPERATING, "Going back to the Python worker"))
    assert "Wait until the worker runs no job (`rcm top`)" in body
    assert "reports its running jobs as `lost`" in body
    assert "there is nothing to drain" in body
    for words in ("launchctl bootout gui/<uid>/<label>", "launchctl bootstrap gui/<uid>"):
        assert words in body, words
    assert "systemctl --user daemon-reload" in body
    assert "`kickstart -k`" in body and "does not read the service file again" in body
    _the_installed_copy_is_the_one_to_edit(body)  # triage-1 1


def _the_installed_copy_is_the_one_to_edit(body: str) -> None:
    """고치고 다시 읽힐 파일은 설치된 사본이다 — `<config dir>/service` 의 준비 파일이
    아니다. 서비스 절(「To remove it」)과 같은 경로로 적는다(triage-1 1)."""
    assert "launchctl bootstrap gui/<uid> ~/Library/LaunchAgents/<label>.plist" in body
    assert "`~/.config/systemd/user/<unit>`" in body
    assert "not the file setup wrote under `<config dir>/service`" in body
    assert "launchctl bootstrap gui/<uid> <file>" not in body
    # 같은 말: 서비스 절도 그 두 경로를 쓴다
    assert "`rm -f ~/Library/LaunchAgents/<label>.plist`" in OPERATING
    assert "`rm -f ~/.config/systemd/user/<unit>`" in OPERATING


def test_rw24_p6_g3_switching_rereads_a_changed_service_file_too():
    body = flat(section(OPERATING, "Switching a worker to Rust"))
    assert "launchctl bootout gui/<uid>/<label>" in body
    assert "systemctl --user daemon-reload" in body
    _the_installed_copy_is_the_one_to_edit(body)  # triage-1 1


def test_rw25_p6_g3_the_fallback_sentence_names_the_one_404_that_runs_python():
    import inspect

    body = flat(section(OPERATING, "Going back to the Python worker"))
    line = "no rcmw <version> for <target> on the server — running the Python worker"
    assert f"`rcm: {line}`" in body
    # 문서의 줄은 시작이 찍는 그 꼴이다
    assert '"no rcmw {e.version} for {e.target} on the server — running the Python worker"' in (
        inspect.getsource(worker_launch._run_rust)
    )
    assert "`404 no_worker_binary`" in body
    assert "no automatic fallback" in body


def test_rw24_p6_g1_g4_the_switch_steps_say_the_served_row_and_the_absolute_path():
    from remote_ci_monitor.config import ConfigError, check_rust_binary

    body = flat(section(OPERATING, "Switching a worker to Rust"))
    assert doctor.SERVED_NOT_CHECKED in body
    try:
        check_rust_binary("bin/rcmw")
    except ConfigError as e:
        assert str(e) == 'worker rust_binary must be an absolute path, not "bin/rcmw"'
    else:
        raise AssertionError("a relative rust_binary was accepted")
    assert "a relative path is a config error (exit 2)" in body
    assert "a relative path is a config error (exit 2)" in flat(CONFIGURATION)
    assert "cannot be read" in body


def test_triage1_3_the_config_page_says_a_home_that_cannot_be_found_is_a_config_error():
    # triage-1 3 — 펼칠 수 없는 `~` 도 상대 경로와 같은 설정 오류(종료 2)다
    from remote_ci_monitor.config import ConfigError, check_rust_binary

    try:
        check_rust_binary("~rcm-no-such-user-docs/rcmw")
    except ConfigError as e:
        assert "home directory cannot be found" in str(e)
    else:
        raise AssertionError("a ~ of no such user was accepted")
    words = (
        "A `~` whose home directory cannot be found (`~name` of no such user, or no `HOME`)"
        " is a config error (exit 2)"
    )
    assert words in flat(CONFIGURATION)


def _m5u_changelog() -> str:
    """릴리스 뒤에는 M5u 항목이 `[Unreleased]` 가 아니라 그 버전의 절(0.14.0)에 있다 —
    `[Unreleased]` 부터 M5u 앞의 마지막 판 `[0.13.0]` 절 앞까지를 본다(test_docs_m5tc 와
    같은 꼴)."""
    start = CHANGELOG.index("## [Unreleased]")
    return CHANGELOG[start : CHANGELOG.index("\n## [0.13.0]", start + 1)]


def test_the_changelog_names_what_a_user_sees():
    body = flat(_m5u_changelog())
    assert "`worker impl`" in body and "`worker_impl`" in body
    assert "`rcmw`" in body and "tools/guard_production.py" in body
