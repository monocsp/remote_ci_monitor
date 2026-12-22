"""모든 시험의 공통 격리 (M5q §6 · 시나리오 A101).

따라가기는 `$XDG_CACHE_HOME/rcm` 에 받고 `$XDG_CONFIG_HOME/rcm/client-version` 을 읽는다. 시험이
사용자의 진짜 캐시와 한 줄 파일을 건드리지 않게 두 변수를 `tmp_path` 아래로 돌린다. 제출 비밀을
두는 `$XDG_STATE_HOME/rcm/submissions.json` 도 같다. 개발자 셸에
남은 `RCM_CLIENT_VERSION` 과 따라가기 변수, 워커 재실행 시각을 지운다. 따라간 자식의
표지(`_follow_boot`)와 이 프로세스의 따라가기 결과도 시험마다 비운다.

시험 위생 둘(2026-11-20 사건 4 — macOS 의 역방향 DNS 가 변이마다 36초, 진짜 시간 제한을 기다린
M5q 시험이 CI 를 25분 늘렸다):

- 역방향 DNS 를 막는다. `socket.getfqdn(name)` 은 묻지 않고 `name`(빈 값이면 `gethostname()`)을,
  `socket.gethostbyaddr` 는 `socket.herror` 를 돌려준다. 진짜 조회가 필요한 시험은
  `@pytest.mark.allow_reverse_dns`. 세션 범위 픽스처가 서버를 띄우기 전에 걸려야 해서 픽스처가
  아니라 `pytest_configure` 에서 바꾼다.
- `@pytest.mark.slow` 없이 setup · call · teardown 합이 예산을 넘는 시험이 있으면 세션 끝에
  실패(exit 1)로 만든다. 예산은 직렬 20초, xdist 워커가 둘 이상이면 60초다 — rcm-ci 잡 #3849
  (`-n auto`, 워커 10)에서 직렬 5초짜리 Chrome 시험이 29.6초가 됐다. `RCM_TEST_SLOW_SECONDS` 가
  있으면 그 값이 이긴다. 판정은 `pytest_runtest_logreport` 로 모으므로 xdist
  (`-n`)에서도 워커가 아니라 컨트롤러가 한 번 한다.

Chrome 을 띄우는 시험(`test_web_browser.py` 와 그 `Chrome` 하네스를 들여오는 모듈 전부)은 `-n`
에서 한 워커로 모은다. 워커 여럿이 동시에 Chrome 을 띄우면 CDP 가 마감을 넘겨 실패했다 — rcm-ci 잡
#3861(`-n 6`)의 `test_web_layout_queue_edges.py`. `-n` 이 켜져 있고 `--dist` 가 xdist 의 기본값
(`load`)이면 `pytest_configure` 가 그것을 `loadgroup` 으로 바꾼다. `--dist loadgroup` 을
`pyproject.toml` 의 addopts 에 두면 xdist 가 없는 환경에서 pytest 가 그 옵션을 몰라 시작하지
못했다(#245 격리 검증). 그때 `pytest_xdist_make_scheduler` 가 xdist 의 loadgroup 스케줄러를
고쳐 그 파일들의 시험을 그룹 `chrome` 으로 묶는다. 시험에도 `xdist_group("chrome")` 을 달지만
그것만으로는 안 묶인다: xdist 3.8.0 은 그룹 이름을 `item._nodeid` 에 붙이는데 pytest 9 의
nodeid 는 `_id` 를 읽는다. 모듈마다 표시를 다는 대신 파일을 보고 정하므로 새 Chrome 시험 모듈이
표시를 잊어도 같은 워커로 간다.

운영 보호(2026-11-25 — `rcm doctor` 시험 하나가 이 Mac 의 운영 서버 127.0.0.1:8787 에 읽기 요청을
보냈다): 시험이 도는 동안 8787 로의 연결(주소와 상관없이)과, 실제 홈의 `~/.config/rcm` ·
`~/.local/share/rcm` 아래 파일 열기(`open` · `os.open` · `sqlite3.connect`)를 막고 그 시험을
실패로 만든다. 감사 훅(`sys.addaudithook`)이라 `socket.create_connection` · `http.client` · `Path`
읽기가 모두 걸린다. 실제 홈은 이 파일을 들여올 때 한 번 읽는다(시험이 HOME 을 바꾸기 전).
rcm-ci 잡은 그 데이터 폴더 안(`workspaces/<id>`)에서 돌 수 있으므로 이 레포 · 파이썬 설치
(`sys.prefix`) · 임시 폴더 · 시작 폴더 아래는 막지 않는다. 그 가운데 운영 폴더의 조상인 것(홈에서
시작한 pytest 의 cwd)은 버린다. 자식 프로세스는 이 훅 밖이다. 가드 자신의 시험은
`tests/test_doctor_cli.py` 의 `test_the_production_guard_*` 다.

문서를 읽는 시험의 목록(2026-12-03 — 문서만 바뀐 PR 은 짧은 검사만 받는다): 레포의 문서를 읽는
시험이 `tests/test_docs_*.py` 도 아니고 `tests/doc_readers.txt` 에도 없으면 실패한다. 아래 「문서를
읽는 시험의 목록」 절에 있고, 가드 자신의 시험은 `tests/test_doc_readers_guard.py` 다.
"""

from __future__ import annotations

import contextlib
import errno
import functools
import os
import re
import shutil
import socket
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

import remote_ci_monitor

#: 표시 없이 넘으면 안 되는 한 시험의 시간(초) — 직렬과 병렬(xdist 워커 둘 이상).
SERIAL_SLOW_SECONDS = 20.0
PARALLEL_SLOW_SECONDS = 60.0


def worker_count(config, environ=os.environ) -> int:
    """xdist 워커 수. 컨트롤러는 `-n` 값(`auto` · `logical` 은 CPU 수)을, 워커 프로세스는
    `PYTEST_XDIST_WORKER_COUNT` 를 본다. xdist 가 없거나 `-n` 이 없으면 0."""
    env = environ.get("PYTEST_XDIST_WORKER_COUNT")
    if env and env.isdigit():
        return int(env)
    value = getattr(getattr(config, "option", None), "numprocesses", None)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        if value.isdigit():
            return int(value)
        if value in ("auto", "logical"):
            return os.cpu_count() or 1
    return 0


def slow_budget(workers: int, environ=os.environ) -> float:
    """한 시험의 예산(초). `RCM_TEST_SLOW_SECONDS` 가 있으면 그 값, 아니면 워커 수로 정한다."""
    explicit = environ.get("RCM_TEST_SLOW_SECONDS")
    if explicit:
        return float(explicit)
    return PARALLEL_SLOW_SECONDS if workers > 1 else SERIAL_SLOW_SECONDS


#: 이번 세션의 예산 — `pytest_configure` 가 정한다.
SLOW_SECONDS = SERIAL_SLOW_SECONDS

_REAL_GETFQDN = socket.getfqdn
_REAL_GETHOSTBYADDR = socket.gethostbyaddr
#: 지금 도는 시험이 `allow_reverse_dns` 인가 — 함수 범위 픽스처가 켜고 끈다.
_DNS_ALLOWED = [False]
_DURATIONS: dict[str, float] = {}
_MARKED_SLOW: set[str] = set()


def _getfqdn(name: str = "") -> str:
    if _DNS_ALLOWED[0]:
        return _REAL_GETFQDN(name)
    return name or socket.gethostname()


def _gethostbyaddr(address: str):
    if _DNS_ALLOWED[0]:
        return _REAL_GETHOSTBYADDR(address)
    raise socket.herror(
        1, f"reverse DNS for {address!r} is stubbed in tests — mark the test allow_reverse_dns"
    )


def pytest_configure(config):
    global SLOW_SECONDS
    _take_guard_file(config)
    SLOW_SECONDS = slow_budget(worker_count(config))
    config.addinivalue_line(
        "markers", f"slow: this test may take more than {SLOW_SECONDS:g}s (tests/conftest.py)"
    )
    config.addinivalue_line(
        "markers", "allow_reverse_dns: real socket.getfqdn / gethostbyaddr (tests/conftest.py)"
    )
    config.addinivalue_line(
        "markers",
        "allow_lan_query: the real mdns._querier_socket — a real mDNS query on this "
        "machine's network (tests/conftest.py)",
    )
    socket.getfqdn = _getfqdn
    socket.gethostbyaddr = _gethostbyaddr
    _default_dist_to_loadgroup(config)


def _default_dist_to_loadgroup(config) -> None:
    """`-n` 인데 `--dist` 가 xdist 의 기본값(`load`)이면 `loadgroup` 으로 — Chrome 시험을 한 워커로
    모은다. 묶음 없는 시험에서 loadgroup 은 load 와 같으므로 `--dist load` 를 직접 줘도 같은 일이다.
    xdist 가 없으면 `xdist_group` 표시만 알린다(모르는 표시 경고가 나지 않게)."""
    if not config.pluginmanager.hasplugin("xdist"):
        config.addinivalue_line("markers", "xdist_group(name): ignored without pytest-xdist")
        return
    if hasattr(config, "workerinput"):  # 워커는 컨트롤러가 정한 대로 받는다
        return
    if config.getoption("numprocesses", None) and config.getoption("dist", None) == "load":
        config.option.dist = "loadgroup"


#: Chrome 하네스를 들여오는 줄 — `from test_web_browser import Chrome, …` 이나 괄호로 여러 줄.
CHROME_IMPORT_RE = re.compile(r"^from test_web_browser import (?:\([^)]*\)|[^\n]*)", re.M)


@functools.cache
def uses_chrome(path: str) -> bool:
    """그 시험 파일이 Chrome 을 띄우나 — 하네스 자신이거나 하네스의 `Chrome` 을 들여온다."""
    file = Path(path)
    if file.name == "test_web_browser.py":
        return True
    try:
        text = file.read_text(encoding="utf-8")
    except OSError:
        return False
    return any(re.search(r"\bChrome\b", m.group(0)) for m in CHROME_IMPORT_RE.finditer(text))


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    """Chrome 시험에 `xdist_group("chrome")` 을 단다(`-m xdist_group` 으로 고를 수 있다)."""
    for item in items:
        if uses_chrome(str(item.path)):
            item.add_marker(pytest.mark.xdist_group("chrome"))


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_make_scheduler(config, log):
    """`--dist loadgroup` 의 스케줄러 — Chrome 파일의 시험은 그룹 `chrome`, 나머지는 시험 하나가
    한 그룹(loadgroup 과 같다). 다른 `--dist` 는 xdist 에 맡긴다."""
    if config.getvalue("dist") != "loadgroup":
        return None
    from xdist.scheduler import LoadGroupScheduling

    root = config.rootpath

    class ChromeOnOneWorker(LoadGroupScheduling):
        def _split_scope(self, nodeid: str) -> str:
            if "@" in nodeid:  # xdist 가 그룹 이름을 붙여 보냈다(pytest 9 밖)
                return super()._split_scope(nodeid)
            return "chrome" if uses_chrome(str(root / nodeid.split("::", 1)[0])) else nodeid

    return ChromeOnOneWorker(config, log)


def pytest_unconfigure(config):
    socket.getfqdn = _REAL_GETFQDN
    socket.gethostbyaddr = _REAL_GETHOSTBYADDR


@pytest.fixture(autouse=True)
def _reverse_dns_marker(request):
    _DNS_ALLOWED[0] = request.node.get_closest_marker("allow_reverse_dns") is not None
    yield
    _DNS_ALLOWED[0] = False


@pytest.fixture(autouse=True)
def _no_lan_query(request, monkeypatch):
    """시험은 실제 망에 mDNS 질의를 보내지 않는다(M8 §4.3 · IN148). `mdns._querier_socket` 은 질의
    소켓을 만드는 하나뿐인 곳이라, 거기서 `ENETUNREACH` 를 내면 대역(`sock_factory`) 없이 부른
    `search_servers` · `search_knocks` · `discover` 가 「막힘」 을 받는다. 진짜 질의가 필요한
    시험은 `@pytest.mark.allow_lan_query`."""
    if request.node.get_closest_marker("allow_lan_query") is not None:
        return
    from remote_ci_monitor import mdns

    def no_lan_query() -> socket.socket:
        raise OSError(errno.ENETUNREACH, "tests do not query the LAN (mark allow_lan_query)")

    no_lan_query._rcm_test_stub = True  # type: ignore[attr-defined]
    stub = no_lan_query
    monkeypatch.setattr(mdns, "_querier_socket", stub)  # mutcheck: m8-search-asks-the-real-lan


def _real_ifaddrs_rows():
    from remote_ci_monitor import mdns

    return mdns._ifaddrs_rows


#: 대역을 끼우기 전의 진짜 `getifaddrs` 읽기 — 진짜 목록을 읽는 시험은 `real_ifaddrs_rows` 를 쓴다
_REAL_IFADDRS_ROWS = _real_ifaddrs_rows()


@pytest.fixture
def real_ifaddrs_rows():
    """진짜 `mdns._ifaddrs_rows`(`getifaddrs`) — 아래 자동 대역이 가리기 전의 함수."""
    return _REAL_IFADDRS_ROWS


@pytest.fixture(autouse=True)
def _no_host_interfaces(monkeypatch):
    """찾기는 모든 OS 에서 IPv4 인터페이스마다 질의를 보낸다(WM20). 시험은 이 컴퓨터의 인터페이스를
    보지 않는다 — `mdns._ifaddrs_rows`(`getifaddrs`)가 읽을 수 없다고 답해 목록이 비고, 찾기는
    기본 경로 한 번이다. 목록이 필요한 시험은 `mdns.posix_interface_ips` 나 `_ifaddrs_rows` 를
    바꾼다. 진짜 목록을 읽는 시험은 `real_ifaddrs_rows` 를 `_ifaddrs_rows` 자리에 끼운다."""
    from remote_ci_monitor import mdns

    def unreadable() -> list:
        raise OSError("tests do not read this computer's interfaces")

    monkeypatch.setattr(mdns, "_ifaddrs_rows", unreadable)


def pytest_runtest_logreport(report):
    if report.when not in ("setup", "call", "teardown"):
        return
    _DURATIONS[report.nodeid] = _DURATIONS.get(report.nodeid, 0.0) + report.duration
    if "slow" in report.keywords:
        _MARKED_SLOW.add(report.nodeid)


def _too_slow() -> list[tuple[float, str]]:
    return sorted(
        ((took, nodeid) for nodeid, took in _DURATIONS.items() if took > SLOW_SECONDS),
        reverse=True,
    )


#: 세션 가드가 어긴 것을 적어 두는 파일의 환경 변수. 맥미니 검사 스크립트가 정하고, 첫 실행이
#: 시험 실패로 끝나 가드가 종료 코드를 못 바꿀 때도 위반을 거기 남긴다. 스크립트는 위반이 있거나
#: 끝 표식이 없으면 실패한 시험을 다시 돌려 초록으로 만들지 않는다(다시 돌린 실행은 그 시험만 봐서
#: 가드를 못 본다).
GUARD_FILE_ENV = "RCM_GUARD_FILE"
#: 컨트롤러가 가드를 다 판정하고 위반을 빠짐없이 적었을 때만 파일 끝에 남기는 줄. 이 줄이 없으면
#: (이 기록을 모르는 옛 conftest · 쓰기 실패 · 가드가 중간에 죽음) 스크립트는 가드를 믿지 않는다.
GUARD_DONE_LINE = "rcm-guard-done"
_GUARD_WRITE_FAILED = [False]
#: 컨트롤러가 시작할 때 읽어 둔 위반 파일 경로. 환경 변수는 그때 지운다 — 시험이 띄우는 자식 pytest
#: (`test_conftest_hygiene` 따위)와 xdist 워커가 물려받아 바깥 파일에 제 위반 · 끝 표식을 덧붙이면
#: 바깥 실행의 기록을 어지럽히기 때문이다.
_GUARD_PATH: list[str | None] = [None]


def _take_guard_file(config) -> None:
    """`pytest_configure` 에서 부른다. 컨트롤러는 경로를 기억하고, 워커는 쓰지 않으니 지우기만 한다
    (워커는 컨트롤러가 이 일을 한 뒤에 뜨므로 보통 이미 없다)."""
    path = os.environ.pop(GUARD_FILE_ENV, None) or None
    if not hasattr(config, "workerinput"):
        _GUARD_PATH[0] = path


def _write_guard_file(lines: list[str]) -> None:
    path = _GUARD_PATH[0]
    if not path or not lines:
        return
    try:
        with open(path, "a", encoding="utf-8") as out:
            for line in lines:
                out.write(f"{line}\n")
    except OSError:
        _GUARD_WRITE_FAILED[0] = True


def _record_guard_violations(kind: str, lines: list[str]) -> None:
    """위반 줄을 `RCM_GUARD_FILE` 에 덧붙인다. 환경 변수가 없으면 아무것도 안 한다. 못 쓰면 시험을
    실패시키지는 않고 끝 표식을 남기지 않는다 — 그러면 스크립트가 다시 돌지 않는다."""
    _write_guard_file([f"{kind}: {' '.join(line.split())}" for line in lines])


@pytest.hookimpl(trylast=True, specname="pytest_sessionfinish")
def pytest_sessionfinish_guard_done(session, exitstatus):
    """다른 가드의 sessionfinish 가 모두 끝난 뒤, 위반을 빠짐없이 적었으면 끝 표식을 남긴다."""
    if hasattr(session.config, "workerinput") or _GUARD_WRITE_FAILED[0]:
        return
    _write_guard_file([GUARD_DONE_LINE])


def pytest_sessionfinish(session, exitstatus):
    if hasattr(session.config, "workerinput"):  # xdist 워커 — 컨트롤러가 판정한다
        return
    unmarked = [(took, nodeid) for took, nodeid in _too_slow() if nodeid not in _MARKED_SLOW]
    session.config.stash[_UNMARKED] = unmarked  # 요약은 시험이 실패한 실행에서도 보인다
    # 종료 코드는 시험이 다 초록일 때만 바꾸지만, 위반은 실패한 실행에서도 적어 둔다
    _record_guard_violations("slow-unmarked", [nodeid for _, nodeid in unmarked])
    if unmarked and session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


_UNMARKED = pytest.StashKey[list]()


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    unmarked = config.stash.get(_UNMARKED, [])
    if not unmarked:
        return
    terminalreporter.section(
        f"tests over {SLOW_SECONDS:g}s without @pytest.mark.slow", sep="=", red=True, bold=True
    )
    for took, nodeid in unmarked:
        terminalreporter.write_line(f"{took:7.1f}s  {nodeid}")
    terminalreporter.write_line(
        "Make the test quicker (fake the clock, stub the network) or mark it @pytest.mark.slow."
    )


FOLLOW_ENV = (
    "RCM_CLIENT_VERSION",
    "RCM_FOLLOWED",
    "RCM_FOLLOWED_PATH",
    "RCM_FOLLOWED_FROM",
    "RCM_FOLLOW_FROM",
    "RCM_FOLLOW_FOUND",
    "RCM_WORKER_RESTARTED_AT",  # 드레인 재실행의 고리 막기(PR B2)
)


@pytest.fixture(autouse=True)
def _follow_isolation(monkeypatch, tmp_path_factory):
    base = tmp_path_factory.mktemp("xdg")
    monkeypatch.setenv("XDG_CACHE_HOME", str(base / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(base / "config"))
    # 제출 비밀 파일(`rcm run` 의 `submissions.json`). 시험끼리 나눠 쓰면 항목이 상한(200)을 넘은
    # 뒤부터 모든 `rcm run` 이 끝난 잡을 가리려고 서버에 조회를 더 보낸다
    monkeypatch.setenv("XDG_STATE_HOME", str(base / "state"))
    if sys.platform == "win32":
        # Windows 의 홈은 `HOME` 이 아니라 `USERPROFILE` 이다. `HOME` 만 바꾸는 시험이 진짜 홈에
        # `worker.toml` 을 남겼다(2026-12-03). 비공개 파일은 ctypes 로 열어 아래 감사 훅에 안 걸린다
        # PowerShell 은 홈에 `AppData\\Local` 이 없으면 모듈 캐시를 현재 폴더에 쓴다. 그 캐시를
        # 시험마다 새로 만들면 느려서 한 번 만든 것을 나눠 쓴다
        (base / "home" / "AppData" / "Local").mkdir(parents=True)
        (base / "home" / "AppData" / "Roaming").mkdir()
        monkeypatch.setenv("USERPROFILE", str(base / "home"))
        # 서버 · 워커 데이터와 로그의 기본 자리는 `%LOCALAPPDATA%\rcm` 아래다(M17 4.9). 진짜 계정의
        # 폴더에 시험이 파일을 만들지 못하게 임시 홈 아래로 돌린다
        monkeypatch.setenv("LOCALAPPDATA", str(base / "home" / "AppData" / "Local"))
        monkeypatch.setenv("PSModuleAnalysisCachePath", str(base.parent / "ps-module-cache"))
    for name in FOLLOW_ENV:
        monkeypatch.delenv(name, raising=False)
    # 세션 이름표(M15 결정 731): 개발자 셸의 RCM_LABEL 이 `--mine` · `cancel` 을 좁히지 않게 한다
    monkeypatch.delenv("RCM_LABEL", raising=False)
    if hasattr(remote_ci_monitor, "_follow_boot"):
        monkeypatch.delattr(remote_ci_monitor, "_follow_boot")
    try:
        from remote_ci_monitor import follow
    except ImportError:  # 따라가기 모듈이 없는 판(뮤테이션 사본의 옛 코드)
        follow = None
    if follow is not None and hasattr(follow, "_STATE"):
        monkeypatch.setattr(follow, "_STATE", None)
    # 짝지은 앞단·워커 시험이 `cli._main` 안에서 전역 관문을 세우고 치우지 않으면 뒤따르는 시험의
    # 토큰 실은 요청이 「서버를 확인하지 못함」으로 막힌다(rcm-ci 4878 의 RP191 404).
    # 그래서 시험마다 비운다
    if follow is not None and hasattr(follow, "_PAIR_GATE"):
        monkeypatch.setattr(follow, "_PAIR_GATE", None)
    # 워커가 exec 직전에 프로브를 닫는다(M5q B2). 한 시험이 닫은 것이 다른 시험의 프로브를 막지
    # 않게 시험마다 되돌린다
    from remote_ci_monitor import hostsample

    if hasattr(hostsample, "_PROBES_CLOSED"):
        monkeypatch.setattr(hostsample, "_PROBES_CLOSED", False)
    yield


# ── 운영 보호: 시험이 운영 서버 · 운영 설정 · 운영 데이터에 닿지 않는다 ───────────────────

#: 운영 서버의 포트. 운영 서버는 0.0.0.0 에 묶이므로 LAN 주소 · `.local` 이름 · IPv4 대응 IPv6
#: 로도 닿는다 — 주소와 상관없이 이 포트로 가는 연결을 막는다(P6 GAP E7). 시험이 8787 에 실제로
#: 연결할 정당한 경우는 없다(URL 글자로만 쓴다)
PRODUCTION_PORT = 8787
#: 실제 홈 — 시험이 HOME 을 바꾸기 전에 한 번 읽는다
_REAL_HOME = os.path.expanduser("~")
PRODUCTION_DIRS = tuple(
    os.path.join(_REAL_HOME, *part.split("/")) for part in (".config/rcm", ".local/share/rcm")
)


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def allowed_roots(candidates: tuple[str, ...]) -> tuple[str, ...]:
    """운영 데이터 폴더 안에서 돌아도 막지 않는 자리 — rcm-ci 잡의 체크아웃 · venv · 임시 폴더 ·
    시작 폴더. 운영 폴더를 덮는 자리(그 조상, 예: 홈에서 pytest 를 시작한 cwd)는 버린다 — 그 뿌리
    하나로 가드가 아무것도 막지 않게 된다(P3 사이클 2 r2 두 명)."""
    roots = {os.path.abspath(p) for p in candidates}
    return tuple(sorted(r for r in roots if not any(_under(d, r) for d in PRODUCTION_DIRS)))


_ALLOWED_ROOTS = allowed_roots(
    (
        str(Path(__file__).resolve().parent.parent),
        sys.prefix,
        sys.base_prefix,
        sys.exec_prefix,
        tempfile.gettempdir(),
        os.path.realpath(tempfile.gettempdir()),
        os.getcwd(),
    )
)
#: 가드가 처음 돈 날(2026-11-26) 실제 `~/.config/rcm/client.toml` 을 읽던 시험 — 이 가드를 더한
#: PR(#268) 밖의 파일이라 고치지 않고 이름만 둔다. 그 시험의 HOME 을 임시 폴더로 돌리면 여기서
#: 뺀다. 이 목록은 설정 폴더 읽기만 봐준다 — 8787 연결과 데이터 폴더는 그대로 막는다
KNOWN_CONFIG_READERS = frozenset(
    {
        "tests/test_ci_connect_watch.py::test_h6_an_unreachable_server_is_retried_for_three_rounds"
        "_then_error",
        "tests/test_ci_connect_watch.py::test_h7_h23_a_failed_submit_posts_unavailable_with_a_code",
        "tests/test_cli_m5g.py::test_a_timeout_exits_three_and_says_the_server_may_still_be_deleting",
        "tests/test_client_wheel.py::test_version_json_stays_server_free",
    }
)
_GUARD_ON = [False]
_CONFIG_READ_OK = [False]
_GUARD_HITS: list[str] = []


def production_path(raw: object, config_ok: bool = False) -> bool:
    """운영 설정 · 데이터 폴더 아래이고 허용된 자리 밖인 경로인가. `config_ok` 면 설정 폴더는
    본다(`KNOWN_CONFIG_READERS`)."""
    if isinstance(raw, int) or not isinstance(raw, (str, bytes, os.PathLike)):
        return False
    path = os.path.abspath(os.fsdecode(os.fspath(raw)))
    dirs = PRODUCTION_DIRS[1:] if config_ok else PRODUCTION_DIRS
    if not any(_under(path, d) for d in dirs):
        return False
    return not any(_under(path, root) for root in _ALLOWED_ROOTS)


def production_address(address: object) -> bool:
    """운영 포트로 가는 연결인가 — 주소는 보지 않는다(IPv6 의 4칸 주소도 같다)."""
    return isinstance(address, tuple) and len(address) >= 2 and address[1] == PRODUCTION_PORT


def _production_audit(event: str, args: tuple) -> None:
    if not _GUARD_ON[0]:
        return
    if event == "socket.connect":
        if production_address(args[1]):
            _GUARD_HITS.append(f"connect {args[1][0]}:{args[1][1]}")
            raise ConnectionRefusedError(111, "tests must not reach the production server")
    elif event in ("open", "sqlite3.connect"):
        if args and production_path(args[0], _CONFIG_READ_OK[0]):
            shown = os.fsdecode(os.fspath(args[0])).replace(_REAL_HOME, "~", 1)
            _GUARD_HITS.append(f"{event} {shown}")
            raise PermissionError(13, "tests must not open production config or data", shown)


sys.addaudithook(_production_audit)


@pytest.fixture(autouse=True)
def _production_guard(request):
    del _GUARD_HITS[:]
    _CONFIG_READ_OK[0] = request.node.nodeid.split("[", 1)[0] in KNOWN_CONFIG_READERS
    _GUARD_ON[0] = True
    try:
        yield
    finally:
        _GUARD_ON[0] = False
    if _GUARD_HITS:
        hits = list(_GUARD_HITS)
        del _GUARD_HITS[:]
        pytest.fail(f"the test reached production: {', '.join(hits)} (tests/conftest.py)")


# ── 문서를 읽는 시험의 목록 (`tests/doc_readers.txt`, CQ13 ~ CQ15) ───────────────────────────
#
# 문서만 바뀐 PR 에서 `rcm/ci` 는 `tests/test_docs_*.py` 와 목록의 파일만 돌린다. 목록에 없는 시험이
# 레포의 문서를 읽으면 그 시험을 깨는 문서 변경이 초록으로 지나간다. 그래서 어느 실행에서든 그런
# 시험을 실패로 만들고, 목록에 적을 줄을 말한다. 거꾸로 목록의 줄이 문서를 하나도 안 읽었으면
# 세션 끝에 실패(exit 1)로 만든다.
#
# 이 프로세스의 읽기는 감사 훅이 본다. 자식 프로세스의 읽기는 훅에 안 보이므로 명령의 말로 정한다
# (`document_in_command`). 안 보이는 것: 인자에 문서가 없는 자식이 제 코드로 여는 문서
# (`DOC_READING_SCRIPTS` 에 적은 스크립트는 빼고), 여는 일 없이 있는지만 보는 것
# (`Path.exists` — 감사 사건이 없다), 레포 밖의 심볼릭 링크를 거친 읽기.

#: 이 레포의 뿌리 — 그대로인 경로와 심볼릭 링크를 푼 경로
_DOC_ROOTS = tuple(
    {os.path.dirname(os.path.dirname(f(__file__))) for f in (os.path.abspath, os.path.realpath)}
)
_DOC_LIST = Path(__file__).with_name("doc_readers.txt")
#: 문서가 든 폴더. 이 아래를 훑는 것도 읽기로 친다 — 무엇이 있는지가 판정에 들어간다
_DOC_FOLDERS = ("docs", ".claude")
#: 인자 없이도 뿌리의 문서를 읽는 스크립트(README 의 명령을 뽑아 맞춰 본다)
DOC_READING_SCRIPTS = ("scripts/smoke_install.sh",)
#: 뿌리 폴더를 인자로 주면 그 안을 통째로 읽는 명령의 말. wheel 은 README.md 와 LICENSE 를 싣는다
_TREE_WORDS = frozenset("build clone cp ditto grep install rsync tar bsdtar gtar wheel".split())
#: 뿌리에서 돌면 문서까지 훑는 git 명령
_GIT_READS = frozenset("archive diff grep ls-files ls-tree show".split())
#: 보고서에 실어 보내는 키 — xdist 에서는 워커가 읽고 컨트롤러가 판정한다
_DOC_PROPERTY = "rcm_document_read"


def doc_readers(path: Path = _DOC_LIST) -> frozenset[str]:
    """목록의 줄들 — `#` 뒤는 까닭이다(`scripts/ci/rcm-ci.sh` 의 `read_doc_readers` 와 같다). 시험
    파일(`tests/test_x.py`)이거나 느린 파일의 시험 하나(`tests/test_x.py::test_y`, 클래스 안이면
    `tests/test_x.py::TestC::test_y`)다. 목록이 없으면 빈 목록이다 — 문서를 읽는 시험이 모두
    실패한다."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return frozenset()
    lines = (raw.partition("#")[0].strip() for raw in text.splitlines())
    return frozenset(line for line in lines if line)


DOC_READERS = doc_readers()


def runs_with_documents(rel: str) -> bool:
    """문서만 바뀌어도 늘 도는 시험 파일인가 — `tests/test_docs_*.py`."""
    return rel.startswith("tests/test_docs_") and rel.endswith(".py") and rel.count("/") == 1


def is_document(rel: str) -> bool:
    """레포 뿌리에서 본 경로가 문서인가 — `tools/ci_plan.py` 의 문서 정의를 덮는다."""
    head, _, rest = rel.partition("/")
    if not rest:
        return head.endswith(".md") or head == "LICENSE"
    if head == "docs":
        return True
    if head == ".claude":
        return rest.endswith(".md")
    return runs_with_documents(rel)


def _in_checkout(raw: object, cwd: str | None = None) -> str | None:
    """레포 뿌리에서 본 경로(뿌리 자신은 `.`). 뿌리 밖이거나 경로가 아니면 None."""
    if isinstance(raw, int) or not isinstance(raw, (str, bytes, os.PathLike)):
        return None
    path = os.fsdecode(os.fspath(raw))
    if os.name == "nt" or not os.path.isabs(path):  # Windows 의 `\x` 에는 드라이브가 없다
        try:
            path = os.path.join(cwd or os.getcwd(), path)
        except FileNotFoundError:  # 시험이 지운 폴더에 서 있다 — 레포가 아니다
            return None
    path = os.path.normpath(path)
    # 목록과 문서의 정의는 `/` 로 적는다. Windows 는 `\` 로 잇고 대소문자를 가리지 않는다.
    # macOS 와 Linux 에서는 `normcase` 도 `replace` 도 글자를 바꾸지 않는다
    folded = os.path.normcase(path)
    for root in map(os.path.normcase, _DOC_ROOTS):
        if folded == root:
            return "."
        if folded.startswith(root + os.sep):
            return path[len(root) + 1 :].replace(os.sep, "/")
    return None


def _words(argv: object) -> list[str]:
    if os.name == "nt" and isinstance(argv, str):
        # Windows 의 `subprocess` 는 말들을 한 줄로 이어 알려 준다
        return [word.strip('"') for word in re.findall(r'"[^"]*"|\S+', argv)]
    if isinstance(argv, (str, bytes, os.PathLike)):
        argv = [argv]
    return [os.fsdecode(os.fspath(a)) for a in argv]  # type: ignore[attr-defined]


#: 값을 받는 tar 의 짧은 옵션 — 묶음(`-czf`)에서 어느 글자가 다음 말을 가져가는지 안다
_TAR_VALUES = frozenset("bCfFgIKNsTVX")


def _is_directory_option(word: str) -> bool:
    """`--directory` · 그 줄임(`--dir`) · bsdtar 의 `--cd`."""
    return word == "--cd" or (len(word) >= 5 and "--directory".startswith(word))


def _tar_words(words: list[str], here: str) -> list[tuple[str, str]]:
    """tar 의 말과 그 말을 보는 폴더. `-C` 는 뒤에 오는 이름에만 걸리고 여럿이면 앞의 것에서
    이어진다. 옵션의 값(`-f`)은 처음 폴더에서 본다. `--` 뒤의 `-C` 는 이름으로 본다."""
    out: list[tuple[str, str]] = []
    base, rest = here, words[1:]

    def change(folder: str) -> None:
        nonlocal base
        out.append((folder, base))
        base = os.path.join(base, folder)

    # 줄표 없는 옛 꼴(`tar cCf <폴더> <파일> .`) — 글자들이 뒤의 말을 차례로 가져간다
    bundle = bool(rest) and not rest[0].startswith("-")
    while rest:
        word = rest.pop(0)
        name, eq, value = word.partition("=")
        if word == "--":
            out += [(w, base) for w in rest]
            break
        if word.startswith("--"):
            if _is_directory_option(name) and (eq or rest):
                change(value if eq else rest.pop(0))
            else:
                out.append((word, here))
        elif bundle or (word.startswith("-") and word != "-"):
            letters = word if bundle else word[1:]
            for at, letter in enumerate(letters, 1):
                if letter not in _TAR_VALUES:
                    continue
                attached = "" if bundle else letters[at:]
                if not attached and not rest:
                    break
                value = attached or rest.pop(0)
                if letter == "C":
                    change(value)
                else:
                    out.append((value, here))
                if not bundle:
                    break
            bundle = False
        else:
            out.append((word, base))
    return out


def _words_and_folders(words: list[str], here: str) -> tuple[list[tuple[str, str]], str]:
    """명령의 말과 그 말을 보는 폴더, 그리고 명령이 서는 폴더. 스스로 폴더를 바꾸는 명령(tar · git ·
    make · ninja)의 상대 경로는 cwd 가 아니라 그 `-C` 에서 본다."""
    tool = os.path.basename(words[0]) if words else ""
    if tool in ("tar", "bsdtar", "gtar"):
        return _tar_words(words, here), here
    folders: list[str] = []
    if tool == "git":  # 하위 명령 앞의 것만 — `git grep -C 3` 의 `-C` 는 문맥 줄 수다
        at = 1
        while at + 1 < len(words) and words[at].startswith("-"):
            if words[at] == "-C":
                folders.append(words[at + 1])
            at += 2 if words[at] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    elif tool in ("make", "ninja"):
        for at, word in enumerate(words[1:], 1):
            name, eq, value = word.partition("=")
            if word == "-C" or (_is_directory_option(name) and not eq):
                folders += words[at + 1 : at + 2]
            elif _is_directory_option(name):
                folders.append(value)
            elif word.startswith("-C"):
                folders.append(word[2:])
    for folder in folders:
        here = os.path.join(here, folder)
    return [(word, here) for word in words], here


def document_in_command(argv: object, cwd: object = None) -> str | None:
    """명령이 레포의 문서를 읽을 것으로 보이면 그 문서(통째로 읽으면 `.`), 아니면 None. 명령의 말만
    본다: 문서의 경로, 문서 폴더, 문서를 읽는 스크립트, 뿌리를 통째로 받는 명령."""
    words = _words(argv)
    try:
        here = os.path.abspath(os.fsdecode(os.fspath(cwd or os.getcwd())))  # type: ignore[arg-type]
    except FileNotFoundError:
        here = os.sep
    git = bool(words) and os.path.basename(words[0]) == "git"
    pairs, here = _words_and_folders(words, here)
    whole = False
    for word, base in pairs:
        rel = _in_checkout(re.sub(r"\[[\w,-]+\]$", "", word), base) if word else None
        if rel in _DOC_FOLDERS:
            return rel
        whole = whole or rel in (".", "tests")  # tests/ 에는 `test_docs_*.py` 가 있다
        for piece in {word, *re.split(r"[\s'\"`=;|&<>(){}:,]+", word)} - {""}:
            rel = _in_checkout(piece, base)
            if rel is None:
                continue
            if rel in DOC_READING_SCRIPTS or (
                is_document(rel) and os.path.lexists(os.path.join(_DOC_ROOTS[0], rel))
            ):
                return rel
    said = {os.path.basename(w) for w in words}
    if whole and said & _TREE_WORDS:
        return "."
    place = _in_checkout(here)
    if git and place in (".", *_DOC_FOLDERS) and said & _GIT_READS:
        return place
    if place == ".":
        # `python -m build` 는 폴더를 안 주면 지금 폴더를 짓는다
        if words[1:3] == ["-m", "build"] and not any(
            os.path.isfile(os.path.join(here, w, "pyproject.toml")) for w in words[3:]
        ):
            return "."
    return None


#: 지금 도는 시험 파일(뿌리에서 본 경로) — None 이면 훅이 쉰다. pytest 와 xdist 의 읽기는 시험의
#: 세 단계와 모듈 수집 밖에서 일어나므로 여기에 안 걸린다
_DOC_TEST: list[str | None] = [None]
#: 이번 시험의 첫 읽기 하나 — (문서, 읽은 자리). 첫 것이면 판정과 안내에 넉넉하다
_DOC_HIT: list[tuple[str, str]] = []
#: 모듈을 들여올 때 읽은 파일들 — 그 파일의 시험 모두가 읽은 것으로 친다
_DOC_AT_IMPORT: dict[str, tuple[str, str]] = {}
#: 문서를 읽어 만든 픽스처. 모듈 · 세션 범위의 값은 한 번만 만들어지므로 쓰는 시험 모두가 읽은
#: 것으로 친다
_DOC_FIXTURES: dict[object, tuple[str, str]] = {}


def _read_at() -> str:
    """문서를 읽은 시험 쪽 자리 — `tests/` 아래에서 가장 안쪽 줄."""
    here = os.path.dirname(os.path.abspath(__file__)) + os.sep
    frame = sys._getframe(2)
    while frame is not None:
        name = frame.f_code.co_filename
        if name.startswith(here) and not name.endswith("conftest.py"):
            return f"tests/{name[len(here) :]}:{frame.f_lineno}"
        frame = frame.f_back  # type: ignore[assignment]
    return "a thread or a library"


def _document_audit(event: str, args: tuple) -> None:
    if _DOC_TEST[0] is None or _DOC_HIT:
        return
    if event == "open":
        found = _in_checkout(args[0])
        if found is None or not is_document(found):
            return
    elif event in ("os.listdir", "os.scandir"):
        found = _in_checkout("." if args[0] is None else args[0])
        if found is None or found.split("/", 1)[0] not in _DOC_FOLDERS:
            return
    elif event == "subprocess.Popen":
        found = document_in_command(args[1], args[2])
    elif event == "os.system":
        found = document_in_command(args[0])
    elif event == "os.posix_spawn":
        found = document_in_command(args[1])
    else:
        return
    if found is not None:
        _DOC_HIT.append((found, _read_at()))


sys.addaudithook(_document_audit)

_DOC_JUDGED = pytest.StashKey[bool]()


def _doc_file(path: Path) -> str:
    return _in_checkout(path) or str(path)


def _doc_node(nodeid: str) -> str:
    """목록에 적는 꼴의 노드 — `파일::시험` 이나 `파일::클래스::시험`. 매개변수와, xdist 가 `@` 뒤에
    붙이기도 하는 그룹 이름을 뗀다."""
    rel, _, name = nodeid.partition("::")
    return f"{rel}::{name.split('[', 1)[0].split('@', 1)[0]}"


def _doc_line(node: str) -> str | None:
    """이 시험을 덮는 목록의 줄 — 파일, 클래스, 시험 가운데 먼저 있는 것."""
    parts = node.split("::")
    lines = ("::".join(parts[:n]) for n in range(1, len(parts) + 1))
    return next((line for line in lines if line in DOC_READERS), None)


def _document_read_by(item, rel: str) -> tuple[str, str] | None:
    if _DOC_HIT:
        return _DOC_HIT[0]
    if rel in _DOC_AT_IMPORT:
        return _DOC_AT_IMPORT[rel]
    if not _DOC_FIXTURES:
        return None
    # 시험이 실제로 쓴 픽스처 — `request.getfixturevalue` 로 얻은 것도 여기에 있다. 인자로 받은 것은
    # 시험의 픽스처 정보에도 있다(앞의 것은 pytest 의 안쪽 이름이라 없어질 수 있다)
    used = set(getattr(getattr(item, "_request", None), "_fixture_defs", {}).values())
    info = getattr(item, "_fixtureinfo", None)
    used.update(d for defs in getattr(info, "name2fixturedefs", {}).values() for d in defs)
    return next((hit for d, hit in _DOC_FIXTURES.items() if d in used), None)


def _judge_documents(item) -> None:
    """이 시험(또는 그 모듈의 들여오기, 쓰는 픽스처)이 문서를 읽었으면 보고서에 싣고, 목록에 없으면
    실패로 만든다. 한 시험에 한 번만 말한다."""
    if item.stash.get(_DOC_JUDGED, False):
        return
    rel = _doc_file(item.path)
    hit = _document_read_by(item, rel)
    if hit is None:
        return
    item.stash[_DOC_JUDGED] = True
    item.user_properties.append((_DOC_PROPERTY, hit[0]))
    node = _doc_node(f"{rel}::{item.nodeid.partition('::')[2]}")
    if runs_with_documents(rel) or _doc_line(node):
        return
    what = "the whole checkout, documents included," if hit[0] == "." else hit[0]
    pytest.fail(
        f"{rel} read {what} at {hit[1]}, but it is not in tests/doc_readers.txt. A pull request "
        "that changes only documents runs only tests/test_docs_*.py and what that list names, so "
        f"this test would not run: add the line `{rel}` to tests/doc_readers.txt, or "
        f"`{node}` when the rest of the file is slow.",
        pytrace=False,
    )


@pytest.hookimpl(wrapper=True, tryfirst=True, specname="pytest_make_collect_report")
def pytest_make_collect_report_documents(collector):
    """모듈을 들여오는 동안의 읽기(`TEXT = (ROOT / "README.md").read_text()`)."""
    if not isinstance(collector, pytest.Module):
        return (yield)
    rel = _doc_file(collector.path)
    _DOC_HIT.clear()
    _DOC_TEST[0] = rel
    try:
        return (yield)
    finally:
        _DOC_TEST[0] = None
        if _DOC_HIT:
            _DOC_AT_IMPORT[rel] = _DOC_HIT[0]


@pytest.hookimpl(wrapper=True, tryfirst=True, specname="pytest_runtest_setup")
def pytest_runtest_setup_documents(item):
    _DOC_HIT.clear()
    _DOC_TEST[0] = _doc_file(item.path)
    try:
        return (yield)
    finally:
        _DOC_TEST[0] = None


@pytest.hookimpl(wrapper=True, tryfirst=True, specname="pytest_fixture_setup")
def pytest_fixture_setup_documents(fixturedef, request):
    """픽스처 하나를 만드는 동안의 읽기. 시험의 첫 읽기는 그대로 둔다."""
    before = list(_DOC_HIT)
    _DOC_HIT.clear()
    try:
        return (yield)
    finally:
        if _DOC_HIT:
            _DOC_FIXTURES[fixturedef] = _DOC_HIT[0]
        if before:
            _DOC_HIT[:] = before


@pytest.hookimpl(wrapper=True, tryfirst=True, specname="pytest_runtest_call")
def pytest_runtest_call_documents(item):
    _DOC_TEST[0] = _doc_file(item.path)
    try:
        result = yield
    finally:
        _DOC_TEST[0] = None
    _judge_documents(item)
    return result


@pytest.hookimpl(wrapper=True, tryfirst=True, specname="pytest_runtest_teardown")
def pytest_runtest_teardown_documents(item):
    """시험이 스스로 실패했거나 setup 에서 건너뛰었거나 정리하며 읽었으면 여기서 판정한다."""
    _DOC_TEST[0] = _doc_file(item.path)
    try:
        result = yield
    finally:
        _DOC_TEST[0] = None
    _judge_documents(item)
    return result


#: 목록의 줄 가운데 돈 것 · 건너뛴 시험이 있는 것 · 문서를 읽은 것(컨트롤러가 모은다)
_DOC_RAN: set[str] = set()
_DOC_SKIPPED: set[str] = set()
_DOC_READ: set[str] = set()
_STALE_READERS = pytest.StashKey[list]()


@pytest.hookimpl(specname="pytest_runtest_logreport")
def pytest_runtest_logreport_documents(report):
    line = _doc_line(_doc_node(report.nodeid))
    if line is None:
        return
    _DOC_RAN.add(line)
    if report.skipped:
        _DOC_SKIPPED.add(line)
    if any(key == _DOC_PROPERTY for key, _ in report.user_properties):
        _DOC_READ.add(line)


def _stale_readers(config) -> list[str]:
    """목록에 있지만 문서를 하나도 안 읽은 줄. 그 줄의 시험이 다 돈 실행만 안다 — `-k` · `-m` ·
    `--deselect` · `--lf` · `--sw` 로 고른 실행과 시험을 빼는 Rust 판은 판정하지 않고, 목록에 없는
    노드로 고른 파일의 줄은 뺀다. 건너뛴 시험이 있는 줄도 뺀다(오프라인의 wheel 빌드). 문서가 없는
    변이 사본(`scripts/mutcheck.py`)에서는 판정하지 않는다."""
    chosen = ("keyword", "markexpr", "deselect", "lf", "stepwise")
    if any(config.getoption(name, None) for name in chosen):
        return []
    if worker_impl() != "python" or not (_DOC_LIST.parents[1] / "README.md").is_file():
        return []
    here = str(config.invocation_params.dir)
    nodes = [str(a).partition("::") for a in config.args if "::" in str(a)]
    picked = {(_in_checkout(path, here), name) for path, _, name in nodes}
    partial = {rel for rel, name in picked if f"{rel}::{name}" not in DOC_READERS}
    stale = _DOC_RAN - _DOC_READ - _DOC_SKIPPED
    return sorted(line for line in stale if line.split("::", 1)[0] not in partial)


@pytest.hookimpl(specname="pytest_sessionfinish")
def pytest_sessionfinish_documents(session, exitstatus):
    if hasattr(session.config, "workerinput"):  # xdist 워커 — 컨트롤러가 판정한다
        return
    stale = _stale_readers(session.config)
    # 시험이 실패한 실행은 종료 코드 · 요약을 건드리지 않고 위반만 적어 둔다(`RCM_GUARD_FILE`)
    _record_guard_violations("stale-doc-reader", stale)
    if session.exitstatus == pytest.ExitCode.OK:
        session.config.stash[_STALE_READERS] = stale
        if stale:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.hookimpl(specname="pytest_terminal_summary")
def pytest_terminal_summary_documents(terminalreporter, exitstatus, config):
    stale = config.stash.get(_STALE_READERS, [])
    if not stale:
        return
    terminalreporter.section("stale lines in tests/doc_readers.txt", sep="=", red=True, bold=True)
    for rel in stale:
        terminalreporter.write_line(f"{rel} read no document of the repository — remove the line")


# ── /tmp 밖의 시험 폴더 (`tools/live_proc.py` 시험) ───────────────────────────────────


@contextlib.contextmanager
def outside_tmp_folder() -> Iterator[Path]:
    """`/tmp` 밖의 시험 폴더 하나. 맥미니 CI 는 TMPDIR 을 /private/tmp 아래에 두어 tmp_path 도
    거기 있고, `tools/live_proc.py` 는 /tmp 아래의 `--dir` 를 거부한다(잡 4380). 그래서 계정의
    진짜 홈(`HOME` 이 아니라 — 도구와 같다)에 `~/.local/share/rcm-devtest-livep-<무작위>` 를
    만들고 끝나면 그 폴더만 지운다. 운영 자리 `~/.local/share/rcm` 의 형제일 뿐 안이 아니다.

    못 지우면 시험이 실패한다(2026-11-27 batch-8 — 예전에는 `ignore_errors` 로 조용히 남았다).
    강제 종료로 남은 `rcm-devtest-livep-*` 는 다음 실행이 지우지 않는다. 같은 이름의 폴더는
    다른 실행 · 다른 세션의 것일 수 있다 — 손으로 확인하고 지운다."""
    import pwd  # 유닉스에만 있다 — 이 함수를 부르는 시험만 들여온다

    base = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local" / "share"
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="rcm-devtest-livep-", dir=base))
    try:
        yield folder
    finally:
        shutil.rmtree(folder)  # mutcheck: conftest-outside-tmp-ignores-cleanup


@pytest.fixture
def outside_tmp() -> Iterator[Path]:
    """`outside_tmp_folder` 의 픽스처 꼴. `tests/test_live_proc.py` 와 `tests/test_skill_links.py`
    가 쓴다."""
    with outside_tmp_folder() as folder:
        yield folder


# ── 워커 구현 선택기 (M5u §4.1 · RW26) ─────────────────────────────────────────────────────

#: 시험이 고를 워커 구현의 env. 없거나 비면 `python` — 오늘과 같다
WORKER_IMPL_ENV = "RCM_TEST_WORKER_IMPL"
#: 이 체크아웃이 돌릴 수 있는 구현
WORKER_IMPLS = ("python", "rust")
#: 고른 구현을 `rcm worker` 에 넘기는 제품 env(`config.py` 가 읽는다). `clean_env` 가
#: `os.environ` 을 복사하므로 선택기가 여기 넣은 값이 서버 · 워커 하위 프로세스까지 간다
PRODUCT_IMPL_ENV = "RCM_WORKER_IMPLEMENTATION"
PRODUCT_BINARY_ENV = "RCM_WORKER_RUST_BINARY"
#: Rust 판에서 `test-knobs` 빌드로 도는 시험(§4.1 — 지금은 RL18 하나). 나머지는 릴리스 프로필이다
RUST_KNOB_TESTS = frozenset(
    {
        "tests/test_e2e_worker_outbox_m5tb.py::"
        "test_rl18_a_b_c_a_release_secret_never_reaches_the_server_log",
    }
)
#: Rust 워커가 아직 통과하지 못하는 기존 e2e — Rust 판에서 빠진다(한 줄에 노드 하나, `#` 뒤 까닭).
#: PR6 부터 비어 있고 `tests/test_e2e_worker_impl_m5u.py` 가 빈 것을 잠근다
RUST_PENDING_FILE = Path(__file__).resolve().parent / "rust_pending.txt"
_E2E_FOLLOW = "tests/test_e2e_rust_follow_m5u.py::"
#: python 판에서만 도는 기존 e2e → 그것을 대신하는 Rust 시험(RW26 (e) · §4.1 · §7.3). 설치본 wheel
#: 따라가기를 쓰는 일곱(m5q 여섯 · RL12 (b))이라 선택기로는 Rust 가 못 돈다(F53). Rust 판에서 빠지고
#: 요약에 「replaced N」 이 찍힌다. 키와 값이 실제 시험인지는 `rust_replaced_problems` 가 본다
RUST_REPLACED = {
    "tests/test_e2e_worker_m5q.py::test_worker_follows_on_start_in_the_same_process": (
        _E2E_FOLLOW + "test_rw21_rust_follows_on_start_in_the_same_process"
    ),
    "tests/test_e2e_worker_m5q.py::test_worker_follows_a_409_in_the_same_process": (
        _E2E_FOLLOW + "test_rw21_rl32_rust_follows_a_409_in_the_same_process"
    ),
    "tests/test_e2e_worker_m5q.py::"
    "test_followed_child_restarts_through_the_installed_rcm_on_a_409": (
        _E2E_FOLLOW + "test_rw21_rl32_followed_rust_restarts_through_the_installed_rcm_on_a_409"
    ),
    "tests/test_e2e_worker_m5q.py::test_broken_cache_is_not_entered_again": (
        _E2E_FOLLOW + "test_rw21_rust_front_does_not_enter_a_broken_cache_again"
    ),
    "tests/test_e2e_worker_m5q.py::"
    "test_drain_restarts_in_the_same_process_without_losing_the_job": (
        _E2E_FOLLOW + "test_rw21_a_rust_drain_restarts_in_the_same_process_without_losing_the_job"
    ),
    "tests/test_e2e_worker_m5q.py::test_worker_follows_the_server_back_down": (
        _E2E_FOLLOW + "test_rw21_d_rust_follows_the_server_back_down"
    ),
    "tests/test_e2e_worker_outbox_m5tb.py::"
    "test_rl12_b_a_report_left_by_the_drain_exec_is_sent_before_the_new_image_registers": (
        _E2E_FOLLOW
        + "test_rl12_b_rw21_b_rust_drain_exec_report_is_sent_before_the_new_image_registers"
    ),
}


def worker_impl(environ=os.environ) -> str:
    """`RCM_TEST_WORKER_IMPL` 의 구현. 고를 수 없는 값이면 `pytest.UsageError` — skip 하지 않고
    세션을 오류로 끝낸다(조용히 Python 으로 물러나 통과하는 길을 막는다)."""
    value = (environ.get(WORKER_IMPL_ENV) or "python").strip().lower()
    if value in WORKER_IMPLS:
        return value
    raise pytest.UsageError(
        f"{WORKER_IMPL_ENV}={value!r}: expected one of {', '.join(WORKER_IMPLS)}"
    )


def rust_pending(text: str | None = None) -> dict[str, str]:
    """`rust_pending.txt` 의 (노드, 까닭). 빈 줄과 `#` 로 시작하는 줄은 건너뛴다."""
    if text is None:
        text = RUST_PENDING_FILE.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        node, _, why = line.partition("#")
        out[node.strip()] = why.strip()
    return out


def _top_tests(path: Path) -> set[str]:
    """파일 맨 위의 `def test_…` 이름들 — 수집하지 않고 소스를 읽는다."""
    import ast

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return set()
    return {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}


def _marks(node, names: set[str]) -> bool:
    """`node` 안에 `pytest.mark.<names>` 나 `pytest.<names>(…)` 가 있나."""
    import ast

    for sub in ast.walk(node):
        if not isinstance(sub, ast.Attribute) or sub.attr not in names:
            continue
        base = sub.value
        if isinstance(base, ast.Attribute) and base.attr == "mark":
            return True
        if isinstance(base, ast.Name) and base.id == "pytest":
            return True
    return False


def _skipped_tests(path: Path) -> set[str]:
    """파일 맨 위의 시험 가운데 skip · xfail 인 것 — 함수의 표식(`skip` · `skipif` · `xfail`),
    본문의 `pytest.skip` · `pytest.xfail`, 모듈 `pytestmark` 의 `skip` · `xfail`. 모듈의 `skipif`
    는 받는다(cargo 가 없는 머신의 건너뛰기 — `RCM_REQUIRE_RUST=1` 이면 세션 오류다)."""
    import ast

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return set()
    tests = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    module = any(
        isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "pytestmark" for t in n.targets)
        and _marks(n.value, {"skip", "xfail"})
        for n in tree.body
    )
    if module:
        return {n.name for n in tests}
    return {
        n.name
        for n in tests
        if any(_marks(d, {"skip", "skipif", "xfail"}) for d in n.decorator_list)
        or any(_marks(s, {"skip", "xfail"}) for s in n.body)
    }


def rust_replaced_problems(
    replaced: dict[str, str] | None = None, root: Path | None = None
) -> list[str]:
    """`RUST_REPLACED` 의 키 · 값 가운데 실제 시험이 아닌 노드(정렬). 빈 목록이 맞는 상태다 —
    이름이 틀리면 python 전용 시험이 Rust 판에서 조용히 빠진 채 대신하는 시험이 없다. 대신하는
    시험(값)이 skip · xfail 이면 `<노드> (skipped or xfailed)` 다 — 이름은 맞아도 아무것도 대신하지
    않는다."""
    replaced = RUST_REPLACED if replaced is None else replaced
    root = Path(__file__).resolve().parents[1] if root is None else root
    twins = set(replaced.values())
    out = []
    for node in sorted({*replaced, *replaced.values()}):
        path, _, name = node.partition("::")
        if not name or name not in _top_tests(root / path):
            out.append(node)
        elif node in twins and name in _skipped_tests(root / path):  # mutcheck: m5u-twin-skip-ok
            out.append(f"{node} (skipped or xfailed)")
    return out


def rust_binary_problem(path: Path, machine: str | None = None) -> str | None:
    """선택기가 쓸 `rcmw` 의 문제(한 줄) — 없음 · 실행 비트 없음 · 아키텍처 틀림 · 버전 다름.
    쓸 수 있으면 None. 앞단의 `worker_launch.check_binary` 와 같은 판정이다."""
    import platform

    from remote_ci_monitor import __version__
    from remote_ci_monitor.worker_launch import binary_archs, binary_version, normalize_arch

    if not path.exists():
        return f"{path} does not exist"
    if not path.is_file() or not os.access(path, os.X_OK):
        return f"{path} is not executable"
    here = normalize_arch(machine or platform.machine())
    archs = binary_archs(path)
    if here not in archs:
        built = ", ".join(sorted(archs)) or "an unknown platform"
        return f"{path} is built for {built}, not {here}"
    got = binary_version(path)
    if got != __version__:
        return f"{path} reports version {got or '(none)'}, this checkout is {__version__}"
    return None


def rust_worker_binary(environ=os.environ) -> Path:
    """Rust 판이 쓸 릴리스 바이너리. `RCM_WORKER_RUST_BINARY` 가 있으면 그 파일(매트릭스의 자식
    pytest 는 부모가 빌드한 것을 받는다), 없으면 `cargo build --release` 의 이 프로세스 몫이다.
    못 구하거나 쓸 수 없으면 `pytest.UsageError` — skip 이 아니라 세션 오류다(RW26 (b))."""
    explicit = environ.get(PRODUCT_BINARY_ENV)
    if explicit:
        path = Path(explicit).expanduser().absolute()
    else:
        try:
            import rust_tool
        except RuntimeError as e:  # RCM_REQUIRE_RUST=1 에 cargo 없음
            raise pytest.UsageError(f"{WORKER_IMPL_ENV}=rust: {e}") from None
        if not rust_tool.AVAILABLE:
            raise pytest.UsageError(
                f"{WORKER_IMPL_ENV}=rust needs the Rust worker binary, but cargo is not on PATH"
            )
        try:
            path = rust_tool.release_binary()
        except AssertionError as e:
            raise pytest.UsageError(f"{WORKER_IMPL_ENV}=rust: the build failed: {e}") from None
    problem = rust_binary_problem(path)
    if problem is not None:  # mutcheck: m5u-selector-skips-missing-binary
        raise pytest.UsageError(f"{WORKER_IMPL_ENV}=rust: the Rust worker binary {problem}")
    return path


def worker_binary_for(nodeid: str, release: Path, knob: Callable[[], Path]) -> Path:
    """시험 하나가 쓸 바이너리 — `RUST_KNOB_TESTS` 면 `test-knobs` 빌드, 아니면 릴리스(§4.1)."""
    if nodeid.split("[", 1)[0] in RUST_KNOB_TESTS:  # mutcheck: m5u-knob-binary-everywhere
        return knob()
    return release


@functools.cache
def rust_knob_binary() -> Path:
    """`cargo build --release --features test-knobs` 의 이 프로세스 몫(따로 둔 대상 폴더 — 릴리스
    바이너리의 inode 를 건드리지 않는다). 처음 부른 시험이 빌드 시간을 낸다."""
    import rust_tool

    target = rust_tool.target_dir()
    with rust_tool.build_lock():
        rust_tool._checked(
            (
                "build",
                "--release",
                "--locked",
                "--features",
                "test-knobs",
                "--target-dir",
                str(target / "rcm-knobs"),
            )
        )
        built = target / "rcm-knobs" / "release" / "rcmw"
        mine = target / "rcm-pytest-held-knobs" / str(os.getpid())
        mine.mkdir(parents=True, exist_ok=True)
        held = mine / "rcmw"
        held.unlink(missing_ok=True)
        try:
            os.link(built, held)
        except OSError:
            shutil.copy2(built, held)
    return held


#: 이 세션이 고른 구현 — `pytest_sessionstart` 가 정한다
_SELECTED = ["python"]
_IMPL_COUNTS = {"passed": 0, "pending": 0, "replaced": 0}


@pytest.hookimpl(trylast=True)
def pytest_sessionstart(session):
    _SELECTED[0] = worker_impl()
    if _SELECTED[0] == "rust":
        problems = rust_replaced_problems()
        if problems:
            raise pytest.UsageError(
                f"{WORKER_IMPL_ENV}=rust: RUST_REPLACED names tests that do not exist: {problems}"
            )
        os.environ[PRODUCT_BINARY_ENV] = str(rust_worker_binary())
        os.environ[PRODUCT_IMPL_ENV] = "rust"
    else:  # 개발자 셸에 남은 값이 Python 판 워커를 몰래 Rust 로 바꾸지 않게
        os.environ.pop(PRODUCT_IMPL_ENV, None)
        os.environ.pop(PRODUCT_BINARY_ENV, None)


@pytest.hookimpl(specname="pytest_collection_modifyitems")
def pytest_collection_modifyitems_rust_pending(config, items):
    """Rust 판에서 `rust_pending.txt` 의 시험과 `RUST_REPLACED` 의 python 전용 시험을 뺀다
    (deselect — skip 이 아니다). 둘의 수를 따로 센다."""
    if worker_impl() != "rust":
        return
    pending = rust_pending()
    base = [i.nodeid.split("[", 1)[0] for i in items]
    dropped = [i for i, n in zip(items, base, strict=True) if n in pending]
    replaced = [i for i, n in zip(items, base, strict=True) if n in RUST_REPLACED]
    gone = dropped + replaced
    if gone:
        config.hook.pytest_deselected(items=gone)
        items[:] = [i for i in items if i not in gone]
    _IMPL_COUNTS["pending"] = len(dropped)
    _IMPL_COUNTS["replaced"] = len(replaced)
    if hasattr(config, "workerinput"):  # xdist 워커 — 컨트롤러는 모으지 않으므로 수를 실어 보낸다
        config.workeroutput["rust_pending"] = len(dropped)
        config.workeroutput["rust_replaced"] = len(replaced)


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error):
    """xdist 컨트롤러 — 워커마다 같은 목록을 모았으니 빠진 수는 가장 큰 값이다."""
    out = getattr(node, "workeroutput", {})
    _IMPL_COUNTS["pending"] = max(_IMPL_COUNTS["pending"], out.get("rust_pending", 0))
    _IMPL_COUNTS["replaced"] = max(_IMPL_COUNTS["replaced"], out.get("rust_replaced", 0))


@pytest.fixture(autouse=True)
def _rust_knob_selector(request, monkeypatch):
    """Rust 판에서 `RUST_KNOB_TESTS` 의 시험만 `test-knobs` 빌드를 쓴다(그 시험의 env 만 바꾼다)."""
    if _SELECTED[0] == "rust" and os.environ.get(PRODUCT_BINARY_ENV):
        release = Path(os.environ[PRODUCT_BINARY_ENV])
        chosen = worker_binary_for(request.node.nodeid, release, rust_knob_binary)
        if chosen != release:
            monkeypatch.setenv(PRODUCT_BINARY_ENV, str(chosen))
    yield


@pytest.hookimpl(specname="pytest_runtest_logreport")
def pytest_runtest_logreport_impl(report):
    if report.when == "call" and report.passed:
        _IMPL_COUNTS["passed"] += 1


@pytest.hookimpl(specname="pytest_terminal_summary")
def pytest_terminal_summary_impl(terminalreporter, exitstatus, config):
    """Rust 판의 요약 줄 — 통과 수 · 빠진 수(`rust_pending.txt`) · 대체 수(RW26). 다른 시험이
    자식 출력에서 읽는 「N passed」 꼴과 겹치지 않게 수를 뒤에 둔다."""
    if _SELECTED[0] != "rust":
        return
    terminalreporter.write_line(
        f"worker implementation rust: passed {_IMPL_COUNTS['passed']} · "
        f"pending {_IMPL_COUNTS['pending']} · replaced {_IMPL_COUNTS['replaced']}"
    )


@pytest.fixture(scope="session", name="worker_impl")
def _worker_impl_fixture() -> str:
    """선택한 워커 구현(`python`) — 골든 대조가 `rust_only_keys` 를 뺄지 정한다."""
    return worker_impl()


# ── cargo 가 없어 건너뛴 Rust 시험의 빨간 요약 줄 (M5u §4.6 · 결정 369) ─────────────────────

#: `tests/rust_tool.py` 의 `SKIP_REASON` 첫머리. 여기서 `rust_tool` 을 들여오지 않는다 —
#: `RCM_REQUIRE_RUST=1` 에 cargo 가 없으면 그 모듈은 들여오는 순간 예외를 내고, 그것은 Rust
#: 모듈만의 수집 오류여야 한다(세션 전체가 아니라). 같은 글자인지는
#: `tests/test_rust_build_m5u.py` 가 잠근다
RUST_SKIP_MARK = "cargo is not on PATH"
#: `RCM_SKIP_RUST=1` 로 건너뛴 시험의 이유 첫머리(`rust_tool.KNOB_SKIP_REASON`).
#: rcm-ci 가 Rust 와 상관없는 변경에서 켠다 — 빨간 요약 구역이 아니라 한 줄로 알린다
RUST_KNOB_MARK = "Rust tests skipped by RCM_SKIP_RUST"
_RUST_SKIPPED: set[str] = set()
_RUST_KNOB_SKIPPED: set[str] = set()


def _skip_reason(report) -> str | None:
    """skip 보고의 이유(`Skipped: ` 를 뗀 것). skip 보고가 아니면 None."""
    if not report.skipped or not isinstance(report.longrepr, tuple):
        return None
    return str(report.longrepr[2]).removeprefix("Skipped: ")


def rust_skip(report) -> bool:
    """cargo 가 없어 건너뛴 시험의 보고인가 — skip 보고의 이유가 `RUST_SKIP_MARK` 로 시작한다."""
    reason = _skip_reason(report)
    return reason is not None and reason.startswith(RUST_SKIP_MARK)


def rust_knob_skip(report) -> bool:
    """`RCM_SKIP_RUST=1` 로 건너뛴 시험의 보고인가 — 이유가 `RUST_KNOB_MARK` 로 시작한다."""
    reason = _skip_reason(report)
    return reason is not None and reason.startswith(RUST_KNOB_MARK)


# 위의 `pytest_runtest_logreport` · `pytest_terminal_summary` 와 다른 함수다 — 같은 훅을
# `specname` 으로 한 번 더 단다. xdist 에서는 워커의 보고가 컨트롤러에 모이므로 컨트롤러가 센다
@pytest.hookimpl(specname="pytest_runtest_logreport")
def pytest_runtest_logreport_rust_skips(report):
    if rust_skip(report):
        _RUST_SKIPPED.add(report.nodeid)
    elif rust_knob_skip(report):
        _RUST_KNOB_SKIPPED.add(report.nodeid)


@pytest.hookimpl(specname="pytest_terminal_summary")
def pytest_terminal_summary_rust_knob_skips(terminalreporter, exitstatus, config):
    """손잡이로 건너뛴 시험 수를 한 줄로 — 잡 로그에서 Rust 가 빠진 판인 것이 보이게."""
    if not _RUST_KNOB_SKIPPED:
        return
    count = len(_RUST_KNOB_SKIPPED)
    terminalreporter.write_line(
        f"{count} Rust test{'s' if count != 1 else ''} skipped by RCM_SKIP_RUST=1 — rcm-ci found "
        "no change the Rust tests depend on"
    )


@pytest.hookimpl(specname="pytest_terminal_summary")
def pytest_terminal_summary_rust_skips(terminalreporter, exitstatus, config):
    if not _RUST_SKIPPED:
        return
    count = len(_RUST_SKIPPED)
    terminalreporter.section(
        "Rust tests skipped: cargo is not on PATH", sep="=", red=True, bold=True
    )
    terminalreporter.write_line(
        f"{count} Rust test{'s' if count != 1 else ''} skipped — put cargo on PATH, or set "
        "RCM_REQUIRE_RUST=1 to make a missing cargo a failure (rcm-ci does)",
        red=True,
    )


# ── Rust 빌드 보고를 요약에 (M5u §3.6 · P6-1) ────────────────────────────────────────────

#: `tests/test_rust_build_m5u.py` 가 `record_property` 로 싣는 빌드 보고(세 cargo 명령의 시간 ·
#: 릴리스 바이너리 크기 · cargo 시험 수)의 키. 통과한 시험의 `print` 는 `-s` 없이 안 보이므로
#: 요약 구역으로 rcm-ci 잡 로그에 남긴다. xdist 에서는 컨트롤러가 워커의 보고에서 모은다
RUST_BUILD_PROPERTY = "rcmw_build"
_RUST_BUILD_LINES: list[str] = []


@pytest.hookimpl(specname="pytest_runtest_logreport")
def pytest_runtest_logreport_rust_build(report):
    if report.when != "call":
        return
    _RUST_BUILD_LINES.extend(str(v) for k, v in report.user_properties if k == RUST_BUILD_PROPERTY)


@pytest.hookimpl(specname="pytest_terminal_summary")
def pytest_terminal_summary_rust_build(terminalreporter, exitstatus, config):
    if not _RUST_BUILD_LINES:
        return
    terminalreporter.section("Rust build", sep="-")
    for line in _RUST_BUILD_LINES:
        terminalreporter.write_line(line)
