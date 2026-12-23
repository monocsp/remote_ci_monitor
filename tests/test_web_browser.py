"""웹 UI(M2) — 진짜 서버(in-process · 워커 on · 가짜 샘플러) 를 headless Chrome 으로 열어 DOM 계약
(docs/m2-workplan.md §4) 을 확인한다. Chrome 이 없으면 전부 skip — 단 `RCM_CHROME` 이 설정된
곳(CI 의 ubuntu 잡)에서는 Chrome 이 **필수**라 못 찾으면 skip 이 아니라 실패다.

이 모듈은 렌더 경로의 스모크이기도 하다(결정 79 · docs/gate-replay-fixes-workplan.md §3 I5):
표본에 `disk`, 상태 문서에 `server.job_storage` 가 있는 **실배치 모양**으로 그리고, 페이지
스크립트보다 먼저 설치한 `error`·`unhandledrejection` 수집기가 0건임을 단언한다. 2026-09-10 실배치
재현에서 웹을 통째로 죽인 ReferenceError(B1)는 표본에 `disk` 가 없어 그 줄이 실행되지 않은 탓에
초록이었다.

Chrome 은 `--remote-debugging-pipe`(CDP, fd 3 읽기 · fd 4 쓰기) 로 몬다 — 표준 라이브러리만 쓴다.
`--dump-dom` 을 안 쓰는 이유(2026-09-05 macOS · Chrome 152 실측 — 표는
docs/m2-test-scenarios-python.md §2): `--dump-dom` 은 `load` 시점, 즉 첫 `/api/status` 응답이 오기
**전**의 DOM 을 찍고,
`--virtual-time-budget` · `--timeout` · `--screenshot` 은 `?poll=1`(SSE 없음) 인 진짜 앱에서도
60초 넘게 끝나지 않았다. CDP 로는 「큐 행이 그려질 때까지」를 마감 안에서 기다린 뒤 outerHTML 을
읽고, 같은 세션에서 `querySelector` 로 구조를 묻고 스크린샷도 찍는다. 페이지는 `?poll=1` 로
연다(열린 `EventSource` 는 headless Chrome 의 종료를 막는다 — 코디네이터 확인).

잡 배치: `slow`(`SCENE_SLOW_SECONDS` 초 — Chrome 의 찬 기동 마감보다 길다) 잡 하나 running(lane 1)
+ 다른 트리의 `slow` 잡 하나 queued(1st in line). 캡처 뒤 잡이 아직 running 인지 다시 확인해 타이밍
실패를 명확한 메시지로 만든다. 테스트가 끝나면 두 잡을 취소해 teardown 을 빠르게 한다.
"""

import base64
import json
import os
import re
import select
import shutil
import subprocess
import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor.config import RepoConfig, parse_preset, parse_release_profile
from remote_ci_monitor.store import release_url_sha256
from test_release_golive import GOLIVE as GOLIVE_PRESET
from test_release_golive import GOLIVE_INPUTS
from test_release_grant_m19 import open_gate_for
from test_server import PRESETS, TAR, Server, sh
from test_server_m1 import StubSampler, host_sample, status_until
from test_server_release_routes import PROFILE as RELEASE_PROFILE
from test_server_release_routes import preset as release_preset

CHROME_PATHS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",)
#: Chrome 이 뜨고 붙기까지의 마감(초) — `Chrome.__init__` 이 부르는 **모든** CDP 호출
#: (`Target.getTargets` `Target.attachToTarget` `Page.enable`
#: `Page.addScriptToEvaluateOnNewDocument` 와 about:blank 의 수집기 심기)이 이 값을 받는다.
#: 붙은 뒤의 호출은 `Chrome.call` 의 기본 15초.
COLD_START_SECONDS = 60.0
#: 장면의 `slow` 잡이 자는 초. Chrome 은 장면이 선 **뒤에** 뜨므로 찬 기동이 길어질수록 잡의 남은
#: 시간이 줄어든다 — `test_server.PRESETS` 의 20초짜리 `slow` 로는 마감 60초가 헛것이었다(M5l L7.1
#: 실측). 찬 기동 마감 + `open()` 15초 + 자리잡기 여유보다 길게. teardown 은 취소로 끝낸다.
SCENE_SLOW_SECONDS = 120
SCENE_LINK = {"url": "https://example.com/org/app/pull/816", "label": "PR #816"}
SCENE_PRESETS = [
    p
    if p["name"] != "slow"
    else sh(
        "slow",
        f"echo '::rcm::step::wait'; echo line1; echo line2; sleep {SCENE_SLOW_SECONDS}",
        timeout_seconds=SCENE_SLOW_SECONDS + 60,
    )
    for p in PRESETS
]
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
OTHER_TREE = "ab" * 32


def find_chrome() -> str | None:
    """`RCM_CHROME`(파일 경로 또는 PATH 의 이름) → macOS 앱 번들 → PATH 의 이름들. 없으면 None.

    `RCM_CHROME` 이 설정돼 있으면 그 값만 본다 — 안 풀리면 다른 후보로 넘어가지 않는다. 설정한
    쪽은 「여기엔 Chrome 이 있어야 한다」고 말한 것이고, 그 약속이 깨진 것을 조용히 skip 으로
    덮으면 이 모듈이 지키는 것이 없어진다.
    """
    env = os.environ.get("RCM_CHROME")
    if env:
        return env if Path(env).is_file() else shutil.which(env)
    for p in CHROME_PATHS:
        if Path(p).is_file():
            return p
    for name in CHROME_NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


CHROME = find_chrome()
CHROME_REQUIRED = bool(os.environ.get("RCM_CHROME"))
pytestmark = pytest.mark.skipif(
    CHROME is None and not CHROME_REQUIRED, reason="no Chrome binary found (set RCM_CHROME)"
)


@pytest.fixture(autouse=True)
def chrome_is_required_where_rcm_chrome_is_set() -> None:
    """`RCM_CHROME` 이 있는데 Chrome 이 없으면 **실패**다(skip 이 아니다). CI 의 ubuntu 잡이 이
    길이다 — 러너 이미지가 바뀌어 Chrome 이 사라지면 초록이 아니라 빨강이어야 한다."""
    if CHROME is None and CHROME_REQUIRED:
        pytest.fail(
            f"RCM_CHROME={os.environ['RCM_CHROME']!r} is neither a file nor a name on PATH — "
            "Chrome is required where RCM_CHROME is set, so this is a failure, not a skip"
        )


# ── Chrome (CDP over pipe) ───────────────────────────────────────────────────


# 페이지 스크립트보다 먼저 설치되는 예외 수집기(`Page.addScriptToEvaluateOnNewDocument`).
# 메시지만 모은다 — 스택은 실패 메시지에 필요 없고, 원인 한 줄이면 충분하다.
PAGE_ERROR_COLLECTOR_JS = """
window.__rcmErrors = [];
window.addEventListener('error', function (e) {
  var stack = e.error && e.error.stack ? e.error.stack.split('\\n', 2).join(' @ ') : null;
  window.__rcmErrors.push(String(stack || e.message || e));
});
window.addEventListener('unhandledrejection', function (e) {
  var r = e.reason;
  window.__rcmErrors.push('unhandledrejection: ' + String(r && r.message ? r.message : r));
});
"""


class Chrome:
    """headless Chrome 한 개. `with` 로 열고 닫는다. 모든 호출에 마감이 있다 — 멈추면 실패다."""

    FLAGS = (
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-sync",
        "--disable-extensions",
        "--hide-scrollbars",
        "--force-device-scale-factor=1",
        # 키체인을 묻지 않는다(2026-12-22): 키체인이 없는 `HOME` 에서 Chrome 이 macOS 에 「Chrome」
        # 키체인을 물어 SecurityAgent 대화상자가 빌드 머신 화면에 떴다. 앞은 맥에서 가짜 키체인을,
        # 뒤는 리눅스에서 gnome-keyring · kwallet 대신 평문 저장소를 쓰게 한다(다른 곳에선 무시).
        # tests/test_chrome_keychain.py 가 두 스위치가 늘 붙는지 잠근다.
        "--use-mock-keychain",
        "--password-store=basic",
    )

    def __init__(self, profile: Path, *, window: str):
        profile.mkdir(parents=True, exist_ok=True)
        child_r, self.w_fd = os.pipe()
        self.r_fd, child_w = os.pipe()
        cmd = [
            CHROME,
            *self.FLAGS,
            f"--window-size={window}",
            f"--user-data-dir={profile}",
            "--remote-debugging-pipe",
            "about:blank",
        ]
        # Chrome 은 fd 3·4 를 고정으로 쓴다. 자식에서 dup2 로 맞춘다 — sh 리다이렉션은 dash
        # (ubuntu 의 sh)가 두 자리 fd(`3<&10`)를 못 받아 "Bad fd number" 로 죽는다. preexec_fn 은
        # close_fds 보다 먼저 돌므로 3·4 도 pass_fds 에 넣어야 닫히지 않는다.
        self.stderr = open(profile / "chrome.err", "wb")

        def _wire_pipe_fds() -> None:  # pragma: no cover — 자식 프로세스에서만 돈다
            os.dup2(child_r, 3)
            os.dup2(child_w, 4)

        self.proc = subprocess.Popen(
            cmd,
            pass_fds=(child_r, child_w, 3, 4),
            preexec_fn=_wire_pipe_fds,
            stdout=subprocess.DEVNULL,
            stderr=self.stderr,
        )
        os.close(child_r)
        os.close(child_w)
        self.buf = b""
        self.next_id = 0
        self.session: str | None = None
        # 붙기까지의 호출은 전부 찬 기동 마감을 받는다: CI 러너(ubuntu 3.11·3.13)에서 Chrome 의 찬
        # 기동이 15초를 넘겨 「CDP: no reply before the deadline」로 빨갰다(2026-09-10 · #85 #87
        # #92 ×2). #98 은 `Page.enable`·`addScript…` 에만 60초를 줬고 정작 첫 응답을 기다리는
        # `_attach_first_page` 안의 `Target.getTargets` 는 15초 그대로라 머지 뒤 세 번 더 같은
        # 프레임으로 빨갰다(docs/reviews/2026-09-13-impl-reviews/pr-98.md P1 · M5l L7). 붙은 뒤의
        # 호출은 15초 그대로다 — 늘어진 페이지를 숨기지 않는다.
        self.session = self._attach_first_page(timeout=COLD_START_SECONDS)
        self.call("Page.enable", timeout=COLD_START_SECONDS)
        # 페이지 스크립트보다 **먼저** 도는 수집기. 터진 render() 는 타임아웃이 아니라 이 목록으로
        # 드러난다 — 「page not ready within 15s」보다 「ReferenceError: local is not defined」가
        # 원인이다. `page_errors()` 로 읽고, 테스트는 0건을 단언한다. 이 호출을 지우면
        # `page_errors()` 가 「수집기 누락」으로 실패한다(mutcheck ㉗
        # `web-page-error-collector-removed`).
        self.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": PAGE_ERROR_COLLECTOR_JS},
            timeout=COLD_START_SECONDS,
        )
        # 이미 떠 있는 about:blank 에는 위 스크립트가 안 들어간다(새 문서부터 돈다). 첫 `navigate`
        # 가 커밋되기 전에 `page_errors()` 가 그 문서를 읽으면 수집기 누락으로 오판하므로 거기에도
        # 같은 수집기를 심는다 — 그 뒤로는 모든 문서에 수집기가 있고, 없으면 진짜 누락이다.
        seeded = self.call(
            "Runtime.evaluate", {"expression": PAGE_ERROR_COLLECTOR_JS}, timeout=COLD_START_SECONDS
        )
        assert "exceptionDetails" not in seeded, seeded

    def __enter__(self) -> "Chrome":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # 전송 ---------------------------------------------------------------------

    def _read_msg(self, deadline: float) -> dict[str, Any]:
        while b"\0" not in self.buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(f"CDP: no reply before the deadline; {self._stderr_tail()}")
            ready, _, _ = select.select([self.r_fd], [], [], remaining)
            if not ready:
                continue
            chunk = os.read(self.r_fd, 1 << 16)
            if not chunk:
                raise AssertionError(f"CDP: Chrome closed the pipe; {self._stderr_tail()}")
            self.buf += chunk
        raw, _, self.buf = self.buf.partition(b"\0")
        return json.loads(raw)

    def call(
        self, method: str, params: dict[str, Any] | None = None, *, timeout: float = 15.0
    ) -> dict[str, Any]:
        """CDP 메서드 하나. 페이지 세션이 붙어 있으면 그 세션으로 보낸다. 이벤트는 버린다."""
        self.next_id += 1
        msg: dict[str, Any] = {"id": self.next_id, "method": method, "params": params or {}}
        if self.session:
            msg["sessionId"] = self.session
        os.write(self.w_fd, json.dumps(msg).encode() + b"\0")
        deadline = time.monotonic() + timeout
        while True:
            m = self._read_msg(deadline)
            if m.get("id") == self.next_id:
                if "error" in m:
                    raise RuntimeError(f"CDP {method}: {m['error']}")
                return m.get("result", {})

    def _attach_first_page(self, *, timeout: float) -> str:
        """첫 페이지 타깃에 붙어 sessionId 를 돌려준다. 안의 CDP 호출마다 **남은** 마감을 넘긴다.

        Chrome 의 찬 기동을 맞는 자리가 여기다 — 첫 `Target.getTargets` 응답이 오기까지가 제일
        길다. `call` 의 기본 마감을 쓰면 `timeout` 은 「페이지 타깃이 생길 때까지 되묻는 루프」만
        덮고 응답 하나하나는 15초에서 끊긴다(pr-98 리뷰 P1). 마감이 거의 다 됐어도 응답 한 번은
        1초 이상 기다린다.
        """
        deadline = time.monotonic() + timeout

        def remaining() -> float:
            return max(1.0, deadline - time.monotonic())

        while True:
            targets = self.call("Target.getTargets", timeout=remaining())["targetInfos"]
            pages = [t for t in targets if t["type"] == "page"]
            if pages:
                break
            if time.monotonic() >= deadline:
                raise AssertionError("CDP: Chrome never created a page target")
            time.sleep(0.05)
        params = {"targetId": pages[0]["targetId"], "flatten": True}
        return self.call("Target.attachToTarget", params, timeout=remaining())["sessionId"]

    def _stderr_tail(self) -> str:
        # 끝난 Chrome 이면 종료 코드도 붙인다 — stderr 가 비어 있을 때(신호로 죽었을 때) 남는 단서다
        code = self.proc.poll()
        exited = "" if code is None else f"chrome exit code {code}; "
        try:
            self.stderr.flush()
            data = Path(self.stderr.name).read_bytes()
        except OSError:
            return exited + "(no stderr)"
        return exited + "chrome stderr: " + data[-600:].decode("utf-8", "replace")

    # 페이지 -------------------------------------------------------------------

    def page_errors(self) -> list[str]:
        """페이지가 열린 뒤 지금까지의 `error`·`unhandledrejection` 메시지. 이동 중이면 빈 목록.

        수집기가 없으면(`window.__rcmErrors` 가 배열이 아니면) **실패**다. 빈 목록으로 덮으면 I5 의
        「0건 단언」이 수집기 없이도 초록이라 아무것도 지키지 않는다 — CDP 메서드 이름 오타든
        누가 정리하며 지웠든 조용히 통과했다(pr-82 리뷰 P2). 실행 컨텍스트가 아직 없는 이동 중
        (`RuntimeError`)만 빈 목록이다.
        """
        try:
            found = self.eval("Array.isArray(window.__rcmErrors) ? window.__rcmErrors : null")
        except RuntimeError:  # 실행 컨텍스트가 아직 없다
            return []
        if not isinstance(found, list):
            raise AssertionError("page error collector missing")
        return list(found)

    def eval(self, expression: str) -> Any:
        """JS 식 하나를 값으로. 예외면 AssertionError."""
        r = self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True})
        if "exceptionDetails" in r:
            raise AssertionError(f"JS threw in {expression!r}: {r['exceptionDetails'].get('text')}")
        return r["result"].get("value")

    def frames(self, n: int = 2, *, timeout: float = 15.0) -> None:
        """페이지가 애니메이션 프레임을 n 번 넘길 때까지 기다린다.

        앱은 다시 그린 뒤의 측정(잘린 글 표시 `markCut` · 워커 띠 표지 `updateBand`)을
        `requestAnimationFrame` 으로 미룬다. 고정 sleep 은 CPU 가 바쁘면(pytest-xdist 워커 여럿이
        Chrome 을 같이 띄울 때) 그 프레임보다 먼저 끝난다. 프레임을 세면 시간이 아니라 순서로
        기다린다 — 그 전에 걸린 rAF 콜백은 우리 콜백보다 먼저 돈다.
        """
        js = (
            f"new Promise((done) => {{ let left = {max(1, n)}; "
            "const step = () => (--left > 0 ? requestAnimationFrame(step) : done(true)); "
            "requestAnimationFrame(step); })"
        )
        r = self.call(
            "Runtime.evaluate",
            {"expression": js, "awaitPromise": True, "returnByValue": True},
            timeout=timeout,
        )
        if "exceptionDetails" in r:
            raise AssertionError(f"rAF wait threw: {r['exceptionDetails'].get('text')}")

    def viewport(self, width: int, height: int = 844, *, mobile: bool = False) -> None:
        """뷰포트를 CDP 로 덮어쓴다 — `--window-size` 만으로는 폰 폭이 안 나온다.

        macOS 의 크롬 창은 500px 밑으로 줄지 않아 `--window-size=390,844` 로 띄워도 실제 뷰포트는
        500 이다(docs/m5d-workplan.md §4.7). `tools/screenshots/capture.py` 의 폰 사진과 같은
        방법으로 덮어쓴다. 덮어쓴 값은 같은 세션의 다음 이동에도 남는다.
        """
        self.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile},
        )

    def emulate_media(self, features: dict[str, str]) -> None:
        """미디어 특성을 흉내낸다(예: `{"prefers-reduced-motion": "reduce"}`).

        헤드리스 크롬에는 OS 설정이 없어 이 방법 말고는 `prefers-reduced-motion` 을 켤 수 없다.
        """
        params = {"features": [{"name": n, "value": v} for n, v in features.items()]}
        self.call("Emulation.setEmulatedMedia", params)

    def open(self, url: str, *, ready_js: str, timeout: float = 15.0) -> str:
        """url 로 가서 `ready_js` 가 true 가 될 때까지 기다린 뒤 outerHTML 을 돌려준다.

        기다리는 동안 페이지 예외가 하나라도 잡히면 **바로** 실패한다 — 마감을 채우지 않는다.
        """
        self.call("Page.navigate", {"url": url})
        deadline = time.monotonic() + timeout
        last: Any = None
        while True:
            try:
                last = self.eval(ready_js)
            except RuntimeError:  # 이동 중이라 실행 컨텍스트가 아직 없다
                last = None
            errors = self.page_errors()
            if errors:
                raise AssertionError(f"page raised while loading {url}: {errors}")
            if last is True:
                break
            if time.monotonic() >= deadline:
                body = self.eval("document.body ? document.body.innerText.slice(0, 1200) : ''")
                raise AssertionError(
                    f"page not ready within {timeout}s: {ready_js!r} → {last!r}\n"
                    f"--- body ---\n{body}"
                )
            time.sleep(0.1)
        return self.eval("document.documentElement.outerHTML")

    def screenshot(self, path: Path) -> int:
        """뷰포트 PNG 를 path 에 쓰고 바이트 수를 돌려준다."""
        shot = self.call("Page.captureScreenshot", {"format": "png"}, timeout=30.0)
        data = base64.b64decode(shot["data"])
        path.write_bytes(data)
        return len(data)

    def close(self) -> None:
        try:
            self.session = None
            self.call("Browser.close", timeout=5.0)
        except (AssertionError, RuntimeError, OSError):
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=5)
        for fd in (self.w_fd, self.r_fd):
            try:
                os.close(fd)
            except OSError:
                pass
        self.stderr.close()


# ── 서버 배치 ────────────────────────────────────────────────────────────────


# 실배치의 표본에는 `disk` 가 있다(`hostsample.py` 가 데이터 디렉터리의 파일 시스템을 잰다). 그
# 칸이 있어야 `hostCardHtml` 의 디스크 막대와 「rcm 데이터 …」 줄이 실행된다 — B1 이 산 자리다.
DISK = {
    "used_bytes": 610_000_000_000,
    "free_bytes": 384_000_000_000,
    "total_bytes": 994_000_000_000,
    "path": "/Users/ci/.local/share/rcm",
}


class FreshStubSampler(StubSampler):
    """부를 때마다 2초 전 표본을 새로 만든다 — 캡처가 늦어져도 `stale` 로 바뀌지 않는다.
    표본은 실배치 모양이다: `disk` 가 있다."""

    def __init__(self) -> None:
        super().__init__([])

    def latest(self):
        return [replace(host_sample(datetime.now(UTC), age_seconds=2), disk=DISK)], None


@dataclass
class Scene:
    srv: Server
    running: int  # alice · slow · lane 1
    queued: int  # bob · slow · 1st in line

    @property
    def url(self) -> str:
        # `?poll=1`: SSE 대신 10초 폴링. 열린 EventSource 는 headless Chrome 의 종료를 막는다.
        # `lang=en`: 화면 기본은 한국어다(결정 38). 아래 단언은 영어 문면을 잠그므로 명시한다.
        return f"http://127.0.0.1:{self.srv.port}/?poll=1&lang=en"

    def ready_js(self) -> str:
        """두 잡의 행과 호스트 CPU 막대가 다 그려졌는가."""
        return (
            f"[{self.running}, {self.queued}].every(id => "
            "document.querySelector('#queue [data-job=\"' + id + '\"]') !== null) && "
            "document.querySelector('#host .meter[data-metric=\"cpu\"]') !== null"
        )

    def assert_still_running(self) -> None:
        j = self.srv.store.get_job(self.running)
        assert j.state == "running", (
            f"job {self.running} is {j.state} — it finished before the DOM was captured "
            f"(capture took longer than the {SCENE_SLOW_SECONDS} s `slow` preset)"
        )


def test_the_scene_outlives_the_cold_start_deadline(scene):
    """Chrome 은 장면이 선 **뒤에** 뜬다 — 찬 기동이 길어도 `COLD_START_SECONDS` 안이면 붙지만,
    그 사이 장면의 `slow` 잡이 끝나 버리면 마감은 헛것이다(M5l L7.1 실측: `Target.getTargets`
    20초 지연에 「no reply」가 아니라 「page not ready」— 20초 `slow` 가 먼저 끝났다). 장면의
    running 잡은 찬 기동 마감 + `open()` 의 15초 + 자리잡기 여유보다 오래 살아야 한다."""
    slow = next(p for p in scene.srv.cfg.presets if p.name == "slow")
    m = re.search(r"sleep (\d+)", " ".join(slow.argv))
    assert m, slow.argv
    assert int(m.group(1)) >= COLD_START_SECONDS + 15 + 5, (
        f"the scene's slow job sleeps {m.group(1)} s — shorter than the cold-start deadline "
        "it must outlive"
    )


@pytest.fixture
def scene(tmp_path):
    srv = Server(tmp_path, workers=True)
    srv.cfg.presets = tuple(parse_preset(p) for p in SCENE_PRESETS)  # 긴 `slow`
    # start() 가 만든 진짜 샘플러를 덮는다. shutdown 은 stop 이벤트로 하므로 스텁이어도 된다.
    srv.app.sampler = FreshStubSampler()
    jobs: list[tuple[int, str]] = []
    try:
        # 도는 잡은 호출자 링크를 하나 단다(v22) — 행 높이 고정과 칩을 진짜 화면에서 잰다
        running = srv.submit(preset="slow", link=SCENE_LINK)[1]["job_id"]
        jobs.append((running, "alice"))
        assert srv.upload(running)[0] == 200
        srv.wait_state(running, "running")
        queued = srv.submit(token="bob", preset="slow", tree_hash=OTHER_TREE)[1]["job_id"]
        jobs.append((queued, "bob"))
        assert srv.upload(queued, token="bob")[0] == 200

        def settled(doc: dict) -> bool:
            rows = {r["id"]: r for r in doc["pools"][0]["queue"] or []}
            return (
                rows.get(running, {}).get("state") == "running"
                and rows.get(queued, {}).get("position") == 1
                and bool(doc["pools"][0]["hosts"])
            )

        doc = status_until(srv, settled, timeout=5.0)
        assert settled(doc), doc["pools"][0]
        rows = {r["id"]: r for r in doc["pools"][0]["queue"]}
        assert rows[running]["lane"] == 1 and rows[running]["reason"] == "running"
        assert rows[queued]["reason"] == "waiting_for_lane"
        assert rows[queued]["estimate"]["confidence"] == "low"
        assert doc["pools"][0]["hosts"][0]["cpu"]["busy"] == 21.0
        yield Scene(srv, running, queued)
    finally:
        for jid, token in jobs:
            srv.req("POST", f"/jobs/{jid}/cancel", token=token, json_body={})
        srv.close()


def tag_with_id(dom: str, element_id: str) -> str:
    m = re.search(rf'<[a-z]+[^>]*\bid="{re.escape(element_id)}"[^>]*>', dom)
    assert m, f'no element with id="{element_id}"'
    return m.group(0)


# ── 테스트 ───────────────────────────────────────────────────────────────────


def test_desktop_dom_shows_running_and_queued_jobs(scene, tmp_path):
    with Chrome(tmp_path / "chrome-desktop", window="1240,900") as c:
        dom = c.open(scene.url, ready_js=scene.ready_js())
        # 구조 질문은 살아 있는 DOM 에 — 직렬화 문자열을 파싱하지 않는다
        conf_texts = c.eval(
            "[...document.querySelectorAll('#queue .conf')].map(e => e.textContent.trim())"
        )
        banner_hidden = c.eval(
            "(() => { const b = document.getElementById('banner-lost'); "
            "return b !== null && (b.hidden || getComputedStyle(b).display === 'none'); })()"
        )
        visible_text = c.eval("document.body.innerText")
        summary_labels = c.eval(
            "['23','24','25'].map(n => { "
            "const s = document.querySelector('#summary [data-c=\"' + n + '\"]'); "
            "return s ? s.textContent : null; })"
        )
        # ?poll=1 이면 /events 를 열지 않는다 — 열린 SSE 는 headless Chrome 을 못 끝나게 한다
        sse_open = scene.srv.req("GET", "/api/status")[1]["server"]["sse_connections"]
    scene.assert_still_running()
    assert sse_open == 0, "?poll=1 page opened an EventSource"

    # 큐 행 (§4 queue)
    assert f'data-job="{scene.running}"' in dom
    assert f'data-job="{scene.queued}"' in dom
    assert re.search(r'<table[^>]*class="[^"]*\bq\b', dom), "table.q missing"
    assert re.search(r'<td[^>]*class="[^"]*\breason\b', dom), "td.reason missing"
    assert "running · lane 1" in dom
    assert "1st in line" in dom
    assert "waiting for lane" in dom
    assert conf_texts and any("low" in t for t in conf_texts), conf_texts  # low · preset|default
    assert not any(re.search(r"\bundefined\b|\bNaN\b|\bnull\b", t) for t in conf_texts), conf_texts

    # 요약 세 칸 (§4 summary · 항목 23·24·25)
    assert all(summary_labels), summary_labels
    assert "Your jobs" in summary_labels[0]
    assert "Needs a look" in summary_labels[1]
    assert "Host pressure" in summary_labels[2]

    # 호스트 (§4 host) — 스텁 표본의 CPU busy 21.0 → "21%"
    assert 'data-metric="cpu"' in dom
    assert "21%" in visible_text, visible_text[:600]

    # 오버레이 (§4 overlays) — 있어야 하고, 연결이 살아 있으니 Lost 띠는 숨겨져 있다
    banner = tag_with_id(dom, "banner-lost")
    assert 'role="alert"' in banner, banner
    assert re.search(r'\shidden(=""|="hidden"|\s|>)', banner), banner
    assert banner_hidden is True
    assert "lost connection" not in visible_text.lower()  # innerText 는 CSS 대소문자 변환을 따른다
    for element_id in ("hdr", "summary", "queue", "host", "recent", "drawer", "toast"):
        tag_with_id(dom, element_id)
    assert tag_with_id(dom, "tok-dialog").startswith("<dialog")
    assert tag_with_id(dom, "cancel-dialog").startswith("<dialog")
    assert re.search(r"<title[^>]*>[^<]+</title>", dom)  # M5d-1: data-i18n 속성이 붙는다
    assert "undefined" not in visible_text and "NaN" not in visible_text, visible_text[:600]


# 큐 행의 키·요청자 칸이 폰에서도 **글자와 폭을 둘 다** 가지는가. `max-width: 0` 이 표 아닌
# 레이아웃에 새면 칸이 통째로 사라지는데(§4.7 회귀) 글자만 보면 안 걸린다 — 폭도 같이 잰다.
ROW_CELLS_JS = """
(() => Object.fromEntries([...document.querySelectorAll('#queue tr[data-job]')]
  .filter(tr => !tr.classList.contains('expanded'))
  .map(tr => [tr.dataset.job, Object.fromEntries(['key', 'requester'].map(name => {
    const td = tr.querySelector('td.' + name);
    return [name, td === null ? null : {
      text: td.textContent.replace(/\\s+/g, ' ').trim(),
      width: Math.round(td.getBoundingClientRect().width),
      height: Math.round(td.getBoundingClientRect().height),
    }];
  }))])))()
"""


def test_mobile_viewport_keeps_queue_content(scene, tmp_path):
    # `--window-size` 는 macOS 에서 500px 로 걸린다 — 실제 폰 폭은 `Chrome.viewport()` 가 만든다
    with Chrome(tmp_path / "chrome-mobile", window="900,844") as c:
        c.viewport(390, 844, mobile=True)
        dom = c.open(scene.url, ready_js=scene.ready_js())
        width = c.eval("window.innerWidth")
        visible_text = c.eval("document.body.innerText")
        summary_text = c.eval("document.getElementById('summary').textContent")
        cells = c.eval(ROW_CELLS_JS)
        # 막대는 「진행 시간」 칸 안에 산다 — 칸이 블록이 되는 폰에서도 84px 그대로여야 한다(C-52)
        bar_track = c.eval(
            "(() => { const p = document.querySelector('#queue td.elapsed .pwrap .pbar');"
            " return p === null ? null : Math.round(p.getBoundingClientRect().width); })()"
        )
    scene.assert_still_running()
    # 720px 미만이 카드 레이아웃 구간(§4 모바일). 진짜 390 인지 못 박는다 —
    # `<= 720` 은 macOS 가 만들어 주는 500 도 통과시킨다
    assert width == 390, f"viewport is {width}px wide — the device metrics override did not take"
    assert f'data-job="{scene.running}"' in dom
    assert f'data-job="{scene.queued}"' in dom
    assert "1st in line" in visible_text
    assert "21%" in visible_text
    # 라벨은 textContent 로 — innerText 는 CSS `text-transform: uppercase` 를 반영한다
    for label in ("Your jobs", "Needs a look", "Host pressure"):
        assert label in summary_text, (label, summary_text)
    assert "lost connection" not in visible_text.lower()
    # 폰에서도 키(프리셋 이름)와 요청자 칸이 남아 있다 — 글자도, 자리도
    for job_id in (scene.running, scene.queued):
        row = cells.get(str(job_id))
        assert row, (job_id, cells)
        for name in ("key", "requester"):
            cell = row[name]
            assert cell is not None, f"job {job_id}: td.{name} is missing at 390px"
            assert cell["text"] and cell["text"] != "—", f"job {job_id}: td.{name} is empty: {cell}"
            assert cell["width"] > 0 and cell["height"] > 0, (
                f"job {job_id}: td.{name} has no box at 390px ({cell}) — a `max-width: 0` "
                "meant for the table layout leaked into the phone cards"
            )
    assert bar_track is not None, "390px 에서 도는 행의 진행 막대가 사라졌다"
    assert abs(bar_track - 84) <= 1, f"390px 에서 막대가 {bar_track}px 로 눌렸다 — 84px 고정이다"
    assert "slow" in cells[str(scene.running)]["key"]["text"], cells
    assert "alice" in cells[str(scene.running)]["requester"]["text"], cells
    assert "bob" in cells[str(scene.queued)]["requester"]["text"], cells


def test_korean_is_the_default_and_the_switch_flips_the_page(scene, tmp_path):
    """결정 36·38 — 주소에 `lang` 이 없으면 한국어로 뜨고, 오른쪽 위 버튼이 영어로 바꾼다.

    다시 그려지지 않는 정적 문자열(요약 라벨 · 섹션 제목)까지 바뀌는지가 핵심이다 —
    화면 본문은 `render()` 가 새로 만들지만 그 라벨들은 아무도 다시 쓰지 않는다.
    """
    url = f"http://127.0.0.1:{scene.srv.port}/?poll=1"  # lang 없음 = 기본
    with Chrome(tmp_path / "chrome-lang", window="1280,900") as c:
        c.open(url, ready_js=scene.ready_js(), timeout=30)
        lang = c.eval("document.documentElement.lang")
        summary = c.eval("document.getElementById('summary').textContent")
        queue_head = c.eval("document.querySelector('#queue .s-h .t').textContent")
        body = c.eval("document.body.innerText")
        assert lang == "ko", "기본 언어가 한국어가 아니다"
        assert "내 작업" in summary and "확인이 필요한 작업" in summary, summary
        assert queue_head == "큐", queue_head
        assert "진행 중" in body, body[:400]
        assert "undefined" not in body and "NaN" not in body
        # 전환 — 정적 라벨까지 따라와야 한다
        c.eval("document.getElementById('lang-btn').click()")
        after_lang = c.eval("document.documentElement.lang")
        after_summary = c.eval("document.getElementById('summary').textContent")
        after_queue = c.eval("document.querySelector('#queue .s-h .t').textContent")
        after_body = c.eval("document.body.innerText")
        stored = c.eval("localStorage.getItem('rcm.lang')")
        assert after_lang == "en"
        assert "Your jobs" in after_summary and "Needs a look" in after_summary, after_summary
        assert after_queue == "Queue", after_queue
        assert "running" in after_body
        assert "내 작업" not in after_summary, "한국어 라벨이 남았다"
        assert stored == "en", "고른 언어가 브라우저에 남지 않는다"
        assert "undefined" not in after_body and "NaN" not in after_body


def test_screenshot_for_owner_review(scene, tmp_path):
    # TODO(m2): `Lost connection` 띠는 브라우저로 못 본다 — `/api/status` 가 상대 경로라
    # 서버를 내리면 페이지 자체가 안 열리고, file:// 로 열면 API 가 없다. 30초 무응답 → lost
    # 전이는 Node 의 `rcm.connection` 상태기계 테스트(tests/web)가 덮는다. 여기서는
    # 스크린샷만 남긴다(오너 확인용).
    out_dir = Path(os.environ.get("RCM_SHOT_DIR") or tmp_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "queue.png"
    with Chrome(tmp_path / "chrome-shot", window="1240,1400") as c:
        c.open(scene.url, ready_js=scene.ready_js())
        size = c.screenshot(path)
    scene.assert_still_running()
    print("screenshot:", path)
    assert path.is_file() and path.stat().st_size == size
    assert size > 10_000, f"screenshot is only {size} bytes — blank page?"


def test_recent_shows_another_pools_finished_job_when_default_has_none(tmp_path):
    """기본 풀에 완료 잡이 없어도 다른 풀의 완료 잡은 Recent 에 보인다 — 첫 풀의 recent 만 보고
    「No completed jobs yet」으로 끝내던 회귀(M5b-1 격리 검증). `pool linux` 칩도 같이 본다."""
    srv = Server(tmp_path, workers=False)
    try:
        srv.cfg.presets = tuple(
            parse_preset(p) for p in [*PRESETS, sh("lin", "echo lin", pool="linux")]
        )
        jid = srv.submit(preset="lin")[1]["job_id"]
        assert srv.upload(jid)[0] == 200
        assert srv.req("POST", f"/jobs/{jid}/cancel", token="alice", json_body={})[0] < 300
        doc = status_until(
            srv,
            lambda d: (
                len(d["pools"]) == 2 and any(r["id"] == jid for r in d["pools"][1]["recent"] or [])
            ),
            timeout=5.0,
        )
        assert doc["pools"][0]["recent"] == [] and doc["pools"][1]["name"] == "linux", doc["pools"]
        with Chrome(tmp_path / "chrome-recent", window="1240,900") as c:
            c.open(
                f"http://127.0.0.1:{srv.port}/?poll=1&lang=en",
                ready_js=f"document.querySelector('#recent [data-job=\"{jid}\"]') !== null",
            )
            row_text = c.eval(f"document.querySelector('#recent [data-job=\"{jid}\"]').textContent")
            recent_text = c.eval("document.querySelector('[data-recent-body]').textContent")
    finally:
        srv.close()
    assert "cancelled" in row_text and "pool linux" in row_text, row_text
    assert "No completed jobs yet" not in recent_text


def job_storage_of(doc: dict) -> dict:
    """상태 문서의 `server.job_storage`. 없으면 빈 dict — 단언은 부르는 쪽이 한다."""
    return (doc.get("server") or {}).get("job_storage") or {}


def test_local_host_card_draws_the_disk_and_the_rcm_data_line_without_page_errors(tmp_path):
    """I5(결정 79): 실배치 모양 — 로컬 표본에 `disk`, 상태 문서에 `server.job_storage`(청소기가
    첫 sweep 에서 잰 값) — 으로 열면 서버 카드에 디스크 막대와 「rcm data …」/「rcm 데이터 …」 줄이
    그려지고, 그 아래 Recent 절까지 render() 가 끝나며, 페이지 예외는 **0건**이다.

    2026-09-10 실배치 재현(B1): `hostCardHtml` 이 정의 안 된 `local` 을 읽어 `disk` 가 있는 모든
    로컬 배치에서 render() 가 ReferenceError 로 끊겼다 — 큐 표까지만 그려지고 Recent 가 비고
    갱신 루프가 죽어 30초 뒤 「연결이 끊겼습니다」 띠가 떴다. 이 테스트는 그 자리를 그대로
    지난다: `local` 을 되돌리면 수집기가 그 ReferenceError 를 잡아 빨개진다."""
    srv = Server(tmp_path, workers=True)
    try:
        srv.app.sampler = FreshStubSampler()

        def settled(d: dict) -> bool:
            hosts = d["pools"][0]["hosts"]
            return (
                bool(hosts)
                and hosts[0].get("disk") is not None
                and isinstance(job_storage_of(d).get("volume_bytes"), int)
                and job_storage_of(d).get("next_sweep_at") is not None
            )

        doc = status_until(srv, settled, timeout=5.0)
        assert settled(doc), (doc["pools"][0]["hosts"], job_storage_of(doc))
        (host,) = doc["pools"][0]["hosts"]
        assert host["source"] == "local" and host["disk"]["total_bytes"] == DISK["total_bytes"]
        seen: dict[str, dict[str, Any]] = {}
        with Chrome(tmp_path / "chrome-storage", window="1240,1400") as c:
            for lang in ("en", "ko"):
                c.open(
                    f"http://127.0.0.1:{srv.port}/?poll=1&lang={lang}",
                    ready_js="document.querySelector('#host .hostcard .substat') !== null",
                )
                seen[lang] = {
                    "disk_meters": c.eval(
                        "document.querySelectorAll('#host .hostcard .meter[data-metric=\"disk\"]')"
                        ".length"
                    ),
                    "substats": c.eval(
                        "[...document.querySelectorAll('#host .hostcard .substat')]"
                        ".map(e => e.textContent)"
                    ),
                    "recent": c.eval("document.querySelector('[data-recent-body]').textContent"),
                    "body": c.eval("document.body.innerText"),
                    "errors": c.page_errors(),
                }
    finally:
        srv.close()

    phrase = {"en": ("rcm data ", " · next sweep "), "ko": ("rcm 데이터 ", " · 다음 청소 ")}
    for lang, got in seen.items():
        assert got["errors"] == [], (lang, got["errors"])
        assert got["disk_meters"] == 1, (lang, got["disk_meters"])
        (line,) = got["substats"]
        head, sweep = phrase[lang]
        assert line.startswith(head) and sweep in line, (lang, line)
        assert "undefined" not in line and "NaN" not in line and "—" not in line, (lang, line)
        # Recent 절까지 그려졌다 — B1 은 정확히 여기서 끊겼다(잡이 없으니 「없음」 문구다)
        assert got["recent"].strip(), (lang, got["recent"])
        assert "undefined" not in got["body"] and "NaN" not in got["body"], got["body"][:600]


def test_remote_worker_sample_is_a_host_card_and_recent_has_no_pool_host_header(tmp_path):
    """M5b-4 §2: 원격 워커의 호스트 표본은 **Host 절**의 카드(제목 `build-02 · pool linux`)로
    보이고, Recent 절 밑에 붙던 풀별 host 블록(`POOL LINUX[ · NO WORKERS][ · NO HOST SAMPLE]`
    헤더)은 없다.
    기본 풀의 로컬 카드는 오늘 그대로(제목 = 호스트 이름). 배치: 로컬 표본(스텁 샘플러) + linux
    풀 워커 `build-02` 가 heartbeat 로 표본을 보낸 상태 — 잡은 없다."""
    # 이 테스트가 덧붙여진 M5b-4 에서만 쓰는 이름이라 여기서 들여온다
    from remote_ci_monitor import __version__
    from test_worker_api import SAMPLE

    # workers=True: 청소기가 돌아야 `server.job_storage` 가 재어진다 — 그래야 「rcm data …」 줄이
    # 서버 카드에만 붙는 것을 볼 수 있다. 잡은 없으니 워커는 놀 뿐이다.
    srv = Server(tmp_path, workers=True)
    try:
        srv.app.sampler = FreshStubSampler()
        srv.tokens["build-02"] = srv.store.add_token(
            "build-02", admin=False, now=datetime.now(UTC), kind="worker"
        )
        # 워커 프로토콜 2(M5t-b 결정 262): 세션 id 를 싣고 등록하고, heartbeat 는 그 세션 · 순번 ·
        # 끝난 claim 수를 싣는다. 잡이 없으니 claim 은 0 번이다.
        session = "b" * 32
        reg = {
            "pool": "linux",
            "lanes": 1,
            "host_name": "build-02.local",
            "version": __version__,
            "worker_session_id": session,
        }
        status, body = srv.req("POST", "/worker/register", token="build-02", json_body=reg)
        assert status == 200, body
        # 워커 표본에도 `disk` — 디스크 막대는 두 카드 모두에, 「rcm 데이터 …」 줄은 서버 자신의
        # 카드에만 있어야 한다(데이터 디렉터리의 부피는 서버의 사실이다).
        worker_sample = {**SAMPLE, "disk": {**DISK, "path": "/var/lib/rcm"}}
        status, body = srv.req(
            "POST",
            "/worker/heartbeat",
            token="build-02",
            json_body={
                "host_sample": worker_sample,
                "worker_session_id": session,
                "seq": 1,
                "claims_settled": 0,
            },
        )
        assert status == 200, body

        def settled(d: dict) -> bool:
            return (
                len(d["pools"]) == 2
                and bool(d["pools"][0]["hosts"])
                and bool(d["pools"][1]["hosts"])
                and isinstance(job_storage_of(d).get("volume_bytes"), int)
            )

        doc = status_until(srv, settled, timeout=5.0)
        assert settled(doc), doc["pools"]
        local, linux = doc["pools"]
        assert local["hosts"][0]["name"] == "macmini" and local["hosts"][0]["source"] == "local"
        assert linux["name"] == "linux" and linux["queue"] == [] and linux["lanes"] == 1
        (sample,) = linux["hosts"]
        assert sample["name"] == "build-02" and sample["source"] == "worker", sample
        assert sample["disk"]["total_bytes"] == DISK["total_bytes"], sample["disk"]
        with Chrome(tmp_path / "chrome-hosts", window="1240,1400") as c:
            c.open(
                f"http://127.0.0.1:{srv.port}/?poll=1&lang=en",
                ready_js="document.querySelector('#host .meter[data-metric=\"cpu\"]') !== null",
            )
            disk_meters = c.eval(
                "document.querySelectorAll('#host .hostcard .meter[data-metric=\"disk\"]').length"
            )
            # 「rcm data …」 줄이 어느 카드에 있나 — 카드 제목(`.hn` 의 첫 글자 마디)으로 답한다
            substat_cards = c.eval(
                "[...document.querySelectorAll('#host .hostcard')]"
                ".filter(card => card.querySelector('.substat'))"
                ".map(card => card.querySelector('.hn').firstChild.textContent.trim())"
            )
            page_errors = c.page_errors()
            # 카드 제목 = `.hn` 에서 나이·OS 부제(`.age`)를 뺀 글자
            card_titles = c.eval(
                "[...document.querySelectorAll('#host .hostcard')].map(card => { "
                "const hn = card.querySelector('.hn'); if (!hn) return null; "
                "const k = hn.cloneNode(true); "
                "k.querySelectorAll('.age').forEach(a => a.remove()); "
                "return k.textContent.replace(/\\s+/g, ' ').trim(); })"
            )
            host_text = c.eval("document.getElementById('host').textContent")
            recent_inner = c.eval("document.getElementById('recent').innerText")
            recent_text = c.eval("document.getElementById('recent').textContent")
            pool_heads_outside_queue = c.eval(
                "[...document.querySelectorAll('.pool-h')].filter(e => !e.closest('#queue')).length"
            )
            visible_text = c.eval("document.body.innerText")
    finally:
        srv.close()

    # Host 절: 로컬 카드는 오늘 그대로, 원격 표본은 `build-02 · pool linux` 카드로
    assert "macmini" in card_titles, card_titles
    assert "build-02 · pool linux" in card_titles, card_titles
    assert card_titles.index("macmini") < card_titles.index("build-02 · pool linux"), card_titles
    assert "12%" in host_text or "13%" in host_text, host_text[:600]  # SAMPLE 의 CPU busy 12.5
    # 디스크 막대는 카드마다, 「rcm data …」 줄은 서버 자신의 카드(로컬 표본)에만
    assert disk_meters == 2, disk_meters
    assert substat_cards == ["macmini"], substat_cards
    assert page_errors == [], page_errors
    # Recent 절 밑의 풀별 host 헤더는 없다(innerText 는 CSS uppercase 를 따른다 → `POOL LINUX`)
    assert pool_heads_outside_queue == 0
    assert "POOL LINUX" not in recent_inner, recent_inner
    assert "pool linux" not in recent_text.lower(), recent_text
    assert "no host sample" not in recent_text.lower(), recent_text
    assert "NO HOST SAMPLE" not in visible_text and "NO WORKERS" not in visible_text
    assert "undefined" not in visible_text and "NaN" not in visible_text, visible_text[:600]


# ── 접힌 행 · 전체 진행 막대 · 최근 완료의 잡 번호 (2026-09-09 오너 요청) ──────────────

# 도는 행 하나에 대해: 펼침 상태 · 막대 · 이유 칸의 지금 스텝 · 저장된 펼침 목록.
FOLD_JS = """
(id => {
  const row = document.querySelector('#queue tr[data-job="' + id + '"]');
  const wrap = row ? row.querySelector('td.elapsed .pwrap') : null;
  const pbar = wrap ? wrap.querySelector('.pbar[role="progressbar"]') : null;
  const btn = document.querySelector('[data-toggle="' + id + '"]');
  return {
    expanded_rows: document.querySelectorAll('#queue tr.expanded').length,
    aria_expanded: btn ? btn.getAttribute('aria-expanded') : null,
    steps_blocks: document.querySelectorAll('#queue .steps').length,
    bars: document.querySelectorAll('#queue td.elapsed .pwrap').length,
    bar: pbar === null ? null : {
      basis: pbar.getAttribute('data-basis'),
      cond: pbar.getAttribute('data-cond'),
      label: wrap.querySelector('.plab').textContent.trim(),
      valuetext: pbar.getAttribute('aria-valuetext'),
      width: pbar.querySelector('i').getAttribute('style'),
      // 막대는 84px 고정이다 — 칸 안에서 눌리면 그려진 길이가 `aria-valuenow` 와 갈린다(C-51)
      track: Math.round(pbar.getBoundingClientRect().width),
      tick: wrap.getAttribute('data-tick'),
      expected: wrap.getAttribute('data-expected'),
      aria: pbar.outerHTML.slice(0, 400),
    },
    reason: row ? row.querySelector('td.reason').textContent.replace(/\\s+/g, ' ').trim() : null,
    stored: localStorage.getItem('rcm.expanded'),
  };
})(%d)
"""


def test_running_row_is_folded_and_carries_an_overall_bar(scene, tmp_path):
    """오너 요청(2026-09-09): 상세는 기본으로 접히고, 도는 잡은 전체 진행 막대로 보인다.

    접힌 채로도 「어디까지 왔나」(막대 + 퍼센트)와 「지금 뭘 하나」(이유 칸의 스텝)가 읽혀야
    한다 — 접기가 정보를 감추는 것이 아니라 자리만 줄이는 것이어야 접어 둘 수 있다.
    """
    with Chrome(tmp_path / "chrome-fold", window="1240,900") as c:
        c.open(scene.url, ready_js=scene.ready_js())
        folded = c.eval(FOLD_JS % scene.running)
        c.eval(f"document.querySelector('[data-toggle=\"{scene.running}\"]').click()")
        opened = c.eval(FOLD_JS % scene.running)
        c.eval(f"document.querySelector('[data-toggle=\"{scene.running}\"]').click()")
        closed = c.eval(FOLD_JS % scene.running)
        visible_text = c.eval("document.body.innerText")
    scene.assert_still_running()

    # 처음엔 접혀 있다 — 펼친 행도, 스텝 목록도 없다
    assert folded["expanded_rows"] == 0, "도는 행이 기본으로 펼쳐져 있다"
    assert folded["steps_blocks"] == 0, "접힌 행에 스텝 목록이 남아 있다"
    assert folded["aria_expanded"] == "false"
    assert folded["stored"] in (None, "[]"), folded["stored"]

    # 접혀 있어도 막대와 지금 스텝은 보인다. 막대는 도는 잡 하나에만 붙는다(대기 잡엔 없다)
    assert folded["bars"] == 1, folded["bars"]
    bar = folded["bar"]
    assert bar is not None, "도는 행에 전체 진행 막대가 없다"
    assert re.search(r"\d+%|—", bar["label"]), bar
    assert bar["valuetext"] == bar["label"], bar  # 보조기기가 읽는 값과 눈에 보이는 값이 같다
    assert re.search(r"width:\s*\d+(\.\d+)?%", bar["width"] or ""), bar
    # 막대는 「진행 시간」 칸 안의 **84px 고정폭**이다(C-51). 자동 폭으로 되돌아가면 칸이 줄 때
    # 막대가 눌려 `width: 25%` 가 25% 로 안 보인다 — 아래 `drawn` 단언이 통과해도 뜻이 없어진다.
    assert abs(bar["track"] - 84) <= 1, bar
    assert "step" in folded["reason"].lower(), folded["reason"]
    # `slow` 은 총 스텝 수를 안 알리고, 이 서버엔 표본도 프리셋 추정도 없다(설치 기본값 600초뿐).
    # 그러면 막대는 **눈금을 주지 않는다** — 기본값을 70% 로 그리면
    # 자신있는 거짓말이다(Codex 리뷰 1).
    assert bar["label"] == "progress —", bar
    assert (bar["basis"], bar["cond"]) == ("none", "normal"), bar
    assert bar["tick"] is None, bar
    assert "aria-valuenow" not in (bar["aria"] or ""), bar

    # ▸ 를 누르면 펼쳐지고 그 선택이 남는다
    assert opened["expanded_rows"] == 1, "▸ 를 눌러도 펼쳐지지 않는다"
    assert opened["steps_blocks"] == 1
    assert opened["aria_expanded"] == "true"
    assert json.loads(opened["stored"]) == [scene.running], opened["stored"]
    assert opened["bars"] == 1, "펼쳐도 막대는 그대로 하나다"

    # 다시 누르면 접히고 저장된 목록에서도 빠진다
    assert closed["expanded_rows"] == 0
    assert closed["aria_expanded"] == "false"
    assert json.loads(closed["stored"]) == [], closed["stored"]

    assert "undefined" not in visible_text and "NaN" not in visible_text, visible_text[:600]


def test_recent_rows_show_the_job_id(tmp_path):
    """오너 요청(2026-09-09): 큐 행에 있는 `#412` 가 최근 완료 행에도 있어야 한다 —
    로그·재실행·문의가 전부 잡 번호로 이뤄지는데 끝난 잡에서만 번호가 사라졌다."""
    srv = Server(tmp_path, workers=False)
    try:
        jid = srv.submit(preset="ok")[1]["job_id"]
        assert srv.upload(jid)[0] == 200
        assert srv.req("POST", f"/jobs/{jid}/cancel", token="alice", json_body={})[0] < 300
        status_until(
            srv,
            lambda d: any(r["id"] == jid for r in d["pools"][0]["recent"] or []),
            timeout=5.0,
        )
        with Chrome(tmp_path / "chrome-recent-id", window="1240,900") as c:
            c.open(
                f"http://127.0.0.1:{srv.port}/?poll=1&lang=en",
                ready_js=f"document.querySelector('#recent [data-job=\"{jid}\"]') !== null",
            )
            row_id = c.eval(
                f"document.querySelector('#recent [data-job=\"{jid}\"] .id').textContent"
            )
            row_text = c.eval(f"document.querySelector('#recent [data-job=\"{jid}\"]').textContent")
    finally:
        srv.close()
    assert row_id.strip() == f"#{jid}", row_id
    assert f"#{jid}" in row_text, row_text


# 막대가 **무엇으로 셌는지**를 화면에서 확인한다. 순수 함수 시험(tests/web/progress_overall)이
# 규칙을 잠그고, 여기서는 진짜 서버가 만든 상태 문서로 같은 규칙이 그려지는지를 본다.
BARS_JS = """
(ids => Object.fromEntries(ids.map(id => {
  const row = document.querySelector('#queue tr[data-job="' + id + '"]');
  const wrap = row ? row.querySelector('td.elapsed .pwrap') : null;
  const pbar = wrap ? wrap.querySelector('.pbar') : null;
  const fill = pbar ? pbar.querySelector('i') : null;
  const track = pbar ? pbar.getBoundingClientRect().width : 0;
  return [id, {
    basis: pbar ? pbar.getAttribute('data-basis') : null,
    cond: pbar ? pbar.getAttribute('data-cond') : null,
    // 그려진 길이 — 자동 레이아웃 표 안에서 퍼센트 폭이 틀어지던 회귀를 여기서 잡는다
    drawn: fill && track ? Math.round(fill.getBoundingClientRect().width / track * 100) : null,
    // 막대 그릇의 폭. 84 가 아니면 위의 `drawn` 이 통과해도 뜻이 없다(C-51)
    track: Math.round(track),
    valuenow: pbar ? pbar.getAttribute('aria-valuenow') : null,
    label: wrap ? wrap.querySelector('.plab').textContent.trim() : null,
    valuetext: pbar ? pbar.getAttribute('aria-valuetext') : null,
    source: wrap ? wrap.getAttribute('data-source') : null,
    tick: wrap ? wrap.getAttribute('data-tick') : null,
    bars: document.querySelectorAll('[role="progressbar"]').length,
    cancel_in_row: row ? row.querySelectorAll('td.reason [data-cancel]').length : null,
    toggle: row && row.querySelector('[data-toggle]')
      ? row.querySelector('[data-toggle]').getAttribute('aria-label') : null,
  }];
})))(%s)
"""


def test_progress_bar_names_what_it_measured_and_keeps_cancel_one_tap_away(tmp_path):
    """Codex 리뷰(2026-09-09) 1·4·5 — 막대는 눈금의 근거를 밝히고, 접힌 도는 행에서도 내 잡을
    한 번에 취소할 수 있고, 한 잡에 `role="progressbar"` 는 하나다."""
    srv = Server(tmp_path, workers=False, lanes=2, admission="always")
    srv.cfg.presets = tuple(
        parse_preset(p)
        for p in [
            *PRESETS,
            # 총계를 선언한다 → 스텝 눈금(a 가 끝나고 b 가 도는 순간 1/4)
            sh(
                "steps4",
                "echo '::rcm::steps::4'; echo '::rcm::step::a'; echo '::rcm::step-end::ok'; "
                "echo '::rcm::step::b'; sleep 20",
            ),
            # 총계는 없고 프리셋 추정만 있다 → 시간 눈금, 라벨이 「프리셋」이라고 밝힌다
            sh("timed", "echo '::rcm::step::run'; sleep 20", expected_seconds=120),
        ]
    )
    jobs: list[int] = []
    try:
        a = srv.submit(preset="steps4")[1]["job_id"]
        assert srv.upload(a)[0] == 200
        b = srv.submit(preset="timed", tree_hash=OTHER_TREE)[1]["job_id"]
        assert srv.upload(b)[0] == 200
        jobs = [a, b]
        srv.app.start()

        def running_with_markers(doc: dict) -> bool:
            rows = {r["id"]: r for r in (doc["pools"][0]["queue"] or [])}
            ra, rb = rows.get(a) or {}, rows.get(b) or {}
            return (
                ra.get("state") == "running"
                and (ra.get("progress") or {}).get("steps_done") == 1
                and rb.get("state") == "running"
                and (rb.get("estimate") or {}).get("source") == "preset"
            )

        status_until(srv, running_with_markers, timeout=20.0)
        url = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        ready = (
            f"[{a}, {b}].every(id => "
            "document.querySelector('#queue tr[data-job=\"' + id + '\"] td.elapsed .pwrap')"
            " !== null)"
        )
        with Chrome(tmp_path / "chrome-bars", window="1240,900") as c:
            c.open(url, ready_js=ready)
            # 토큰이 있어야 내 잡의 취소 버튼이 열린다(읽기는 토큰 없이)
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['alice'])})")
            c.open(
                url,
                ready_js=ready + " && document.querySelector('#tok-btn').textContent"
                ".indexOf('alice') >= 0 && document.querySelector('td.reason [data-cancel]')"
                " !== null",
            )
            time.sleep(0.3)  # 표 레이아웃이 끝난 뒤에 잰다 — 막대 길이는 레이아웃의 결과다
            bars = c.eval(BARS_JS % json.dumps([a, b]))
            # 좁은 화면(720px 미만 — 표 칸이 블록이 되는 자리)에서도 같은 계약이다(C-52).
            # 같은 크롬을 뷰포트만 바꿔 다시 잰다 — 한 번 더 띄우면 그만큼 느려진다.
            c.viewport(680, 900)
            time.sleep(0.3)
            narrow = c.eval(BARS_JS % json.dumps([a, b]))
            narrow_overflow = c.eval(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            c.call("Emulation.clearDeviceMetricsOverride")
            time.sleep(0.3)
            expanded_before = c.eval("document.querySelectorAll('#queue tr.expanded').length")
            c.eval(f"document.querySelector('[data-toggle=\"{a}\"]').click()")
            open_bars = c.eval(
                "({expanded: document.querySelectorAll('#queue tr.expanded').length,"
                " progressbars: document.querySelectorAll('[role=\"progressbar\"]').length,"
                f' cancel_in_row: document.querySelectorAll(\'tr[data-job="{a}"] td.reason'
                " [data-cancel]').length,"
                f' actions_cancel: document.querySelectorAll(\'tr.expanded[data-job="{a}"]'
                " .actions .cancel:not([disabled])').length})"
            )
            visible_text = c.eval("document.body.innerText")
    finally:
        for jid in jobs:
            srv.req("POST", f"/jobs/{jid}/cancel", token="alice", json_body={})
        srv.close()

    # 스텝 총계를 선언한 잡: 스텝 눈금
    assert (bars[str(a)]["basis"], bars[str(a)]["cond"]) == ("steps", "normal"), bars[str(a)]
    assert bars[str(a)]["label"] == "25% · 1/4 steps", bars[str(a)]
    assert bars[str(a)]["tick"] is None, "스텝 눈금은 저절로 자라지 않는다"
    # 총계가 없고 프리셋 추정만 있는 잡: 시간 눈금 + 출처를 밝히는 라벨 + 1초 틱 기준점
    assert (bars[str(b)]["basis"], bars[str(b)]["cond"]) == ("time", "normal"), bars[str(b)]
    assert re.fullmatch(r"\d+% · by preset estimate", bars[str(b)]["label"]), bars[str(b)]
    assert bars[str(b)]["source"] == "preset" and bars[str(b)]["tick"] == "progress", bars[str(b)]
    # 보조기기가 읽는 값과 눈에 보이는 값이 같다
    for jid in (a, b):
        assert bars[str(jid)]["valuetext"] == bars[str(jid)]["label"], bars[str(jid)]
    # **막대의 길이가 그 숫자와 같다.** 자동 레이아웃 표 안에서 `width: 25%` 가 중간 폭으로 굳어
    # 11% 로 그려지던 적이 있다 — 길이가 거짓말을 하면 라벨이 정직해도 소용없다.
    for jid in (a, b):
        drawn, valuenow = bars[str(jid)]["drawn"], bars[str(jid)]["valuenow"]
        assert valuenow is not None, bars[str(jid)]
        assert abs(drawn - int(valuenow)) <= 1, (jid, bars[str(jid)])
        # 그릇이 84px 이 아니면 위의 단언은 통과해도 뜻이 없다 — 칸이 눌려 막대가 같이 줄면
        # 「25%」가 그 줄어든 폭의 25% 다(C-51). 폭도 함께 잠근다.
        assert abs(bars[str(jid)]["track"] - 84) <= 1, (jid, bars[str(jid)])
    # 680px: 표 칸이 블록이 되어도 막대는 살아 있고, 폭도 그려진 길이도 그대로다(C-52)
    for jid in (a, b):
        n = narrow[str(jid)]
        assert n["valuenow"] is not None, (jid, n)
        assert abs(n["track"] - 84) <= 1, (jid, n)
        assert abs(n["drawn"] - int(n["valuenow"])) <= 1, (jid, n)
    # 84px 칸 안의 라벨이 `nowrap` 으로 남아 있으면 표가 라벨 폭만큼 옆으로 샌다
    assert narrow_overflow <= 1, (narrow_overflow, narrow)
    # 접힌 도는 행에서 취소가 한 번에 닿는다. ▸ 의 접근 이름에는 잡 번호가 있다
    assert expanded_before == 0
    assert bars[str(a)]["cancel_in_row"] == 1, bars[str(a)]
    assert bars[str(b)]["cancel_in_row"] == 1, bars[str(b)]
    assert f"#{a}" in (bars[str(a)]["toggle"] or ""), bars[str(a)]
    # 도는 잡 둘 → progressbar 둘. 하나를 펼쳐도 늘지 않는다(스텝 띠는 장식이다)
    assert bars[str(a)]["bars"] == 2, bars[str(a)]
    assert open_bars["expanded"] == 1 and open_bars["progressbars"] == 2, open_bars
    # 펼친 행에서는 액션 블록이 취소를 맡는다 — 같은 행에 취소 버튼이 둘이 되지 않는다
    assert open_bars["cancel_in_row"] == 0 and open_bars["actions_cancel"] == 1, open_bars
    assert "undefined" not in visible_text and "NaN" not in visible_text, visible_text[:600]


# ── 호스트 절은 저절로 여닫히지 않는다 ───────────────────────────────────────


class LoadSampler(StubSampler):
    """시험이 정한 CPU 와 표본 나이로 매번 새 표본을 만든다 — 85 를 오가게 하려고.

    `FreshStubSampler` 와 같은 실배치 모양(`disk` 있음)이되 부하와 나이를 시험이 쥔다.
    """

    def __init__(self, cpu: float = 21.0, age_seconds: float = 2.0) -> None:
        super().__init__([])
        self.cpu = cpu
        self.age_seconds = age_seconds

    def latest(self):
        s = host_sample(datetime.now(UTC), age_seconds=self.age_seconds)
        cpu = dict(s.cpu, busy=self.cpu, idle=round(100.0 - self.cpu, 1))
        return [replace(s, cpu=cpu, disk=DISK)], None


def host_panel(c: Chrome) -> dict[str, Any]:
    """지금 화면의 호스트 절 — 열림 · 페이지 높이 · 접힌 한 줄 · 카드에 그려진 CPU."""
    return c.eval(
        "({open: document.querySelector('#host-details').open,"
        " height: document.body.scrollHeight,"
        " digest: document.querySelector('[data-host-digest]').textContent,"
        " cpu: (document.querySelector('#host .meter[data-metric=\"cpu\"] .lab span')"
        " || {}).textContent})"
    )


def refetch(c: Chrome, *, until: str, timeout: float = 10.0) -> dict[str, Any]:
    """live 토글을 껐다 켜 **즉시** 다시 받아 그린다 — 10초 폴링을 기다리지 않는다.

    `resumeUpdates` 가 `fetchStatus()` 를 바로 부른다(`app.js` 의 `#live-btn`). `until` 이 참이
    될 때까지 기다린 뒤 호스트 절을 돌려준다.
    """
    for _ in range(2):  # 멈춤 → 재개
        c.eval("document.querySelector('#live-btn').click()")
    deadline = time.monotonic() + timeout
    while True:
        if c.eval(until) is True:
            return host_panel(c)
        if time.monotonic() >= deadline:
            raise AssertionError(f"{until!r} not true within {timeout}s: {host_panel(c)}")
        time.sleep(0.1)


def cpu_drawn(pct: int) -> str:
    """호스트 카드의 CPU 막대에 이 퍼센트가 그려졌는가."""
    return (
        "document.querySelector('#host .meter[data-metric=\"cpu\"] .lab span')"
        f".textContent.includes('CPU {pct}%')"
    )


def test_a_busy_host_does_not_open_the_host_panel_and_flipping_the_verdict_moves_nothing(tmp_path):
    """호스트 절은 **부하로는 저절로 펼쳐지지 않는다.** CPU 가 85 를 오가도 `#host-details` 의
    열림과 페이지 높이가 그대로고, 부하는 접힌 한 줄의 글자(`busy`)로만 말한다.

    2026-09-14 운영 인스턴스(v0.2.7) 실측 회귀: `renderHostDigest()` 가 렌더마다
    `det.open = warn` 을 다시 적용해서, CPU 가 85 를 스칠 때마다 호스트 절이 저절로 펴졌다
    접히며 그 아래 「최근」이 통째로 **315px** 뛰었다(기본 브라우저 2분에 3번 · CLS 0.245 ·
    사람이 「열림」을 고른 대조군은 0번). 빌드 머신의 CPU 85% 는 이상이 아니라 **일하는 중**
    이라는 뜻이라 펼칠 일이 아니다 — 읽는 사람 발밑을 빼는 일만 한다.
    """
    srv = Server(tmp_path, workers=True)
    try:
        sampler = LoadSampler(cpu=90.0)
        srv.app.sampler = sampler
        status_until(srv, lambda d: bool(d["pools"][0]["hosts"]), timeout=5.0)
        seen: list[dict[str, Any]] = []
        with Chrome(tmp_path / "chrome-host-quiet", window="1240,1400") as c:
            c.open(
                f"http://127.0.0.1:{srv.port}/?poll=1&lang=en",
                ready_js="document.querySelector('#host .meter[data-metric=\"cpu\"]') !== null",
            )
            seen.append(dict(host_panel(c), label="busy 90"))
            # 85 아래 → 위 → 사이(80~84). 사람은 아무것도 안 눌렀다.
            for cpu in (40.0, 90.0, 82.0):
                sampler.cpu = cpu
                seen.append(dict(refetch(c, until=cpu_drawn(int(cpu))), label=f"cpu {cpu:.0f}"))
            errors = c.page_errors()
    finally:
        srv.close()

    assert errors == [], errors
    # 저절로 펼쳐지지 않는다 — 네 번의 렌더 내내 닫혀 있다
    assert [s["open"] for s in seen] == [False, False, False, False], seen
    # 그리고 아무것도 안 움직인다 — 페이지 높이가 하나뿐이다
    assert len({s["height"] for s in seen}) == 1, seen
    # 부하를 감추는 것이 아니다: 접힌 한 줄이 「busy」라고 말한다
    assert seen[0]["digest"].endswith("busy"), seen[0]
    assert seen[1]["digest"].endswith("fine"), seen[1]
    # 80~84 는 이력이 잡는다 — 85 를 한 번 넘었으면 80 아래로 내려와야 여유다
    assert seen[3]["digest"].endswith("busy"), seen[3]


def test_a_stale_sample_opens_the_host_panel_once_and_nothing_closes_it_again(tmp_path):
    """표본이 안 오는 것은 **사람이 손대야 하는 일**이라 호스트 절이 저절로 펼쳐진다. 그리고
    표본이 다시 신선해져도 **저절로 닫히지 않는다** — 닫는 것은 사람의 일이다. 읽는 중에
    접히면 그 아래가 통째로 올라온다.
    """
    srv = Server(tmp_path, workers=True)
    try:
        sampler = LoadSampler(cpu=21.0)
        srv.app.sampler = sampler
        status_until(srv, lambda d: bool(d["pools"][0]["hosts"]), timeout=5.0)
        with Chrome(tmp_path / "chrome-host-stale", window="1240,1400") as c:
            c.open(
                f"http://127.0.0.1:{srv.port}/?poll=1&lang=en",
                ready_js="document.querySelector('#host .meter[data-metric=\"cpu\"]') !== null",
            )
            fresh = host_panel(c)
            sampler.age_seconds = 90.0  # 3 × interval(5초)보다 한참 지난 표본
            stale = refetch(c, until="document.querySelector('#host .stale-badge') !== null")
            sampler.age_seconds = 2.0
            again = refetch(c, until="document.querySelector('#host .stale-badge') === null")
            errors = c.page_errors()
    finally:
        srv.close()

    assert errors == [], errors
    assert fresh["open"] is False, fresh  # 멀쩡할 때는 접혀 있다
    assert stale["open"] is True, stale  # 이상이면 한 번 펼친다
    assert again["open"] is True, again  # 그리고 저절로 닫지 않는다


def test_the_host_summary_counts_the_age_of_its_sample_every_second(tmp_path):
    """위쪽 요약의 「호스트 부하 · 2s 전 측정」은 초마다 센다. 새 문서가 올 때만 다시 쓰면 표본은
    늘 갓 온 나이로 그려져서, 값이 새로 와도 멈춘 것처럼 보인다(오너가 본 것, 2026-12-03)."""
    srv = Server(tmp_path, workers=True)
    # 페이지가 아직 열리는 중이면 요소가 없다 — 준비 검사가 그 때문에 던지지 않게 널을 거른다
    label = "((document.querySelector('[data-host-lab]') || {}).textContent || '')"
    try:
        srv.app.sampler = LoadSampler(age_seconds=2.0)
        status_until(srv, lambda d: bool(d["pools"][0]["hosts"]), timeout=5.0)
        with Chrome(tmp_path / "chrome-host-age", window="1240,1400") as c:
            c.open(
                f"http://127.0.0.1:{srv.port}/?poll=1&lang=en",
                ready_js=rf"/sampled \d+s ago/.test({label})",
            )
            c.eval("document.querySelector('#live-btn').click()")  # 멈춘다 — 새 문서가 없다
            first = c.eval(label)
            age = int(re.search(r"sampled (\d+)s ago", first)[1])
            _wait(c, rf"parseInt({label}.match(/(\d+)s ago/)[1], 10) >= {age + 2}")
            errors = c.page_errors()
    finally:
        srv.close()
    assert errors == [], errors


# ── 스토어 탭 (docs/wireframes/web-store.html · 항목 1 · 29~35) ─────────────────
#
# 이 빌드의 서버에는 `/api/repos` 가 없다(프로파일 PR 이 따로다). 그래서 서버 호출 층
# (`window.rcmStoreApi` — app.js `storeApi()`)을 페이지 스크립트보다 먼저 심어 STORE-TAB-API 모양의
# 문서를 준다. `?complete=1` 이면 관문이 열린 저장소, 아니면 비밀 둘이 빠진 저장소다.
STORE_STUB_JS = r"""
(() => {
  const complete = /[?&]complete=1(&|$)/.test(location.search);
  const setup = complete
    ? { required: 3, present: 3, verified: 3, complete: true, missing: [] }
    : { required: 3, present: 1, verified: 1, complete: false,
        missing: ["GH_TOKEN", "review_information/demo_password.txt"] };
  const sha = (p) => p + "0".repeat(40 - p.length);
  const at = "2026-09-17T12:03:00Z";
  const doc = {
    name: "app", url: "git@example.invalid:app.git",
    profile: { default_branch: "main", tag: "prod/{version}-{build}",
      build_number_policy: "manual", plan_max_age_minutes: 30, driver: null, listing: null,
      secrets_dir_env: "APP_SECRETS",
      presets: { plan: "release-plan", upload: "release-upload", review: "release-review",
        gate: null, qa: null, dev: null } },
    setup,
    mirror: { path: "/srv/rcm/mirrors/app", age_seconds: 200,
      fetched_at: new Date(Date.now() - 200000).toISOString() },
    branches: { main: sha("9e1c4d2f"), dev: sha("7a03b9f0"), main_in_dev: true },
  };
  const secrets = { dir_env: "APP_SECRETS", items: [
    { name: "AuthKey.p8", kind: "file", optional: false, verify: "asc", present: true,
      size: 2112, fingerprint: "9f1c2a3b", verified_at: at, verify_error: null, max_kb: 64 },
    { name: "GH_TOKEN", kind: "value", optional: false, verify: "github", present: complete,
      size: null, fingerprint: complete ? "ghp_…" : null, verified_at: complete ? at : null,
      verify_error: null },
    { name: "review_information", kind: "dir", optional: false, verify: "none",
      present: complete, fingerprint: complete ? "2/2 files" : "1/2 files",
      verified_at: null, verify_error: null,
      files: [{ name: "demo_user.txt", present: true, size: 12, fingerprint: "aabbccdd" },
              { name: "demo_password.txt", present: complete, size: complete ? 9 : null,
                fingerprint: complete ? "eeff0011" : null }] },
  ] };
  const ok = (body) => Promise.resolve({ ok: true, status: 200, body });
  const notFound = { ok: false, status: 404, body: { error: "unknown repo", code: "not_found" } };
  window.rcmStoreCalls = [];
  window.rcmStoreApi = {
    repos: () => ok({ repos: [{ name: "app", release: true, setup },
                               { name: "lib", release: false }] }),
    repo: (name) => name === "app" ? ok(doc) : Promise.resolve(notFound),
    secrets: () => ok(secrets),
    putSecret: (...a) => { window.rcmStoreCalls.push(["put", a[0], a[1], a[4] || null]);
                           return ok(secrets.items[1]); },
    verify: () => { window.rcmStoreCalls.push(["verify"]); return ok(secrets); },
    fetchRemote: () => { window.rcmStoreCalls.push(["fetch"]);
                         return ok({ mirror: doc.mirror, branches: doc.branches }); },
    // 버전 목록 — 관문을 지나면 스토어 탭의 첫 화면이다. 이 스텁에는 플랜도 드래프트도 없다.
    versions: () => ok({ live: { ios: null, android: null, from_plan_job: null },
                         hints: { ios: null, android: null }, ttl_hours: 24,
                         drafts: [], history: [] }),
  };
})();
"""

STORE_ROWS_JS = """
(() => [...document.querySelectorAll('#store details.srow[data-row]:not(.review)')].map((d) => ({
  row: d.getAttribute('data-row'), state: d.getAttribute('data-state'), open: d.open,
  head: d.querySelector('summary').textContent.replace(/\\s+/g, ' ').trim(),
})))()
"""

SECRET_ROWS_JS = """
[...document.querySelectorAll('#store table.sec tr[data-secret]')].map((r) => [
  r.getAttribute('data-secret'), r.getAttribute('data-file'),
  r.querySelector('.pill').textContent.trim(), r.querySelector('.fp').textContent.trim()])
"""


def _q(selector: str, prop: str = "") -> str:
    return f"document.querySelector({json.dumps(selector)}){prop}"


def test_store_tab_gate_shows_settings_until_every_secret_is_set(tmp_path):
    """항목 1 · 29 · 31 · 34 · 35 — `/api/repos` 가 `release: true` 를 주면 머리에 `Queue | Store`
    가 생기고, `#/store/app` 은 관문(설정 화면)이다: 빨간 띠 «1 of 3 secrets set · 1 verified»,
    비활성 «Enter Store», 프로파일이 선언한 비밀마다 한 행(폴더는 파일마다 한 줄). 토큰이 없으면
    표는 읽기 전용이고 이유가 한 줄 있다. 값은 어디에도 없고, 큐의 폴링은 그대로 산다.
    관문이 열리면(`?complete=1`) 행 넷 + 접힌 본체 머리다 — Setup·Source 초록 접힘, 나머지 회색."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-store", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": STORE_STUB_JS})
            # 큐 화면 — 탭은 있고 스토어 절은 숨겨져 있다
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            assert c.eval("document.getElementById('view-nav').hidden") is False
            assert c.eval("document.getElementById('store').hidden") is True
            assert c.eval("document.getElementById('queue').hidden") is False
            nav_text = c.eval("document.getElementById('view-nav').textContent")
            assert "Queue" in nav_text and "Store" in nav_text and "app" in nav_text, nav_text
            assert "lib" not in nav_text, "a repo without a profile must not be offered"

            # 관문 — 설정 화면
            gate_ready = _q('#store [data-secret="GH_TOKEN"]') + " !== null"
            c.open(base + "#/store/app", ready_js=gate_ready)
            assert c.eval("document.getElementById('store').hidden") is False
            assert c.eval("document.getElementById('queue').hidden") is True
            assert c.eval("document.getElementById('summary').hidden") is True
            gate_cls = c.eval(_q("#store [data-gate]", ".className"))
            gate_text = c.eval(_q("#store [data-gate]", ".textContent"))
            assert "bad" in gate_cls.split() and "ok" not in gate_cls.split(), gate_cls
            assert "1 of 3 secrets set · 1 verified" in gate_text, gate_text
            assert "Set up app before entering Store" in gate_text, gate_text
            assert c.eval(_q("#store [data-enter-store]", ".disabled")) is True
            n_rows = c.eval("document.querySelectorAll('#store details.srow').length")
            assert n_rows == 0, "no store rows behind the gate"
            rows = c.eval(SECRET_ROWS_JS)
            assert rows == [
                ["AuthKey.p8", None, "✓present", "9f1c2a3b · 2 KB"],
                ["GH_TOKEN", None, "✗missing", "—"],
                ["review_information", None, "✗missing", "1 of 2 files"],
                ["review_information", "demo_user.txt", "✓present", "aabbccdd · 12 B"],
                ["review_information", "demo_password.txt", "✗missing", "—"],
            ], rows
            body = c.eval("document.body.innerText")
            assert "Only an admin token can set up app" in body, body[:600]
            assert re.search(r"verified (?:[A-Z][a-z]{2} \d{1,2} · )?\d\d:\d\d", body), body[:600]
            assert "undefined" not in body and "NaN" not in body
            # 비활성 + 이유 — 감추지 않는다(항목 35)
            assert c.eval(_q('#store [data-set-value="GH_TOKEN"]', ".disabled")) is True
            assert c.eval(_q("#store [data-verify-all]", ".disabled")) is True
            drops = c.eval(
                "[...document.querySelectorAll('#store label.drop')]"
                ".map(l => l.classList.contains('disabled'))"
            )
            assert drops == [True, True, True], "one dropzone per file secret and per folder file"
            assert c.eval("window.rcmStoreCalls.length") == 0, "nothing was sent without a token"
            # 큐의 갱신은 이 화면에서도 산다 — `?poll=1` 이라 폴링 타이머가 곧 SSE 자리다
            assert c.eval("document.getElementById('live-btn').className").startswith("livebtn")
            assert c.page_errors() == []

            # 폰 폭 — 옆으로 새지 않는다
            c.viewport(390, mobile=True)
            assert c.eval("document.documentElement.scrollWidth") <= 390
            c.viewport(1240)

            # 관문이 열린 저장소 — 첫 화면은 버전 목록이고, 행 넷은 상태 화면에 있다
            c.open(
                base + "&complete=1#/store/app",
                ready_js=_q("#store [data-version-new]") + " !== null",
            )
            assert c.eval("document.querySelectorAll('#store details.srow[data-row]').length") == 0
            assert c.eval(_q("#store .vstrip", ".getAttribute('href')")) == "#/store/app/status"
            c.open(
                base + "&complete=1#/store/app/status",
                ready_js="document.querySelectorAll("
                "'#store details.srow[data-row]:not(.review)').length === 4",
            )
            rows = c.eval(STORE_ROWS_JS)
            by = {r["row"]: r for r in rows}
            assert [r["row"] for r in rows] == ["setup", "source", "build", "store"], rows
            assert by["setup"]["state"] == "ok" and by["setup"]["open"] is False, by["setup"]
            assert "3/3 secrets present" in by["setup"]["head"], by["setup"]
            assert "build number manual" in by["setup"]["head"], by["setup"]
            assert by["source"]["state"] == "ok" and by["source"]["open"] is False, by["source"]
            src_head = by["source"]["head"]
            assert "main 9e1c4d2 · main in dev · fetched 3m ago" in src_head, src_head
            assert by["build"]["state"] == "na" and by["store"]["state"] == "na", rows
            assert "not available in this build" in by["build"]["head"], by["build"]
            review = c.eval(_q("#review-panel summary", ".textContent"))
            assert "Submit for review" in review and "not available in this build" in review, review
            assert c.eval("document.getElementById('review-panel').open") is False
            fetch_disabled = c.eval(_q("#store [data-fetch-remote]", ".disabled"))
            assert fetch_disabled is True, "no token → fetch disabled with a reason"
            assert c.eval(_q("#store [data-gate]")) is None, "no gate banner on the store screen"
            body = c.eval("document.body.innerText")
            # M5s 결정 217 — 새 원칙 문장(옛 「Approval does not release」 는 어디에도 없다)
            assert "Nothing goes live on approval by itself." in body, body[:800]
            assert "Approval does not release" not in body
            assert "ghp_" not in body.replace("ghp_…", ""), "a value shows 4 chars + … at most"
            # 사람이 연 행은 기억된다(큐 화면 규칙) — 렌더가 정한 열림은 기억이 아니다
            assert c.eval("localStorage.getItem('rcm.store.rows')") is None
            c.eval(_q('#store details.srow[data-row="setup"] > summary', ".click()"))
            remembered = c.eval("JSON.parse(localStorage.getItem('rcm.store.rows'))")
            assert remembered == {"app/setup": "open"}
            # 한국어로 바꾸면 행 이름이 따라온다
            c.eval("document.getElementById('lang-btn').click()")
            heads = c.eval(
                "[...document.querySelectorAll("
                "'#store details.srow[data-row]:not(.review) > summary .t')]"
                ".map(e => e.textContent)"
            )
            assert heads == ["설정", "소스", "빌드 · 업로드", "스토어"], heads
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 심사 패널 본체 · Store 행 · Build·upload 행 (항목 5~24 · 28 · 36 · 40 · 46~49) ─────────
#
# STORE-TAB-API-2 의 `GET …/release` · `GET …/release/listing` · `POST …/release/review` 를 통째로
# 스텁한다(서버 쪽은 다른 PR). `?unsafe=1` 이면 심사 플랜의 iOS 판정이 `unsafe_release_type` 이고,
# `window.rcmRefuse = "<code>"` 를 두면 review POST 가 그 코드로 409 를 답한다.
RELEASE_STUB_JS = r"""
(() => {
  const unsafe = /[?&]unsafe=1(&|$)/.test(location.search);
  const sha = (p) => p + "0".repeat(40 - p.length);
  const at = "2026-09-17T12:03:00Z";
  const ago = (s) => new Date(Date.now() - s * 1000).toISOString();
  const setup = { required: 3, present: 3, verified: 3, complete: true, missing: [] };
  const presets = { plan: "release-plan", upload: "release-upload", review: "release-review",
    gate: null, qa: null, dev: null };
  const doc = {
    name: "app", url: "git@example.invalid:app.git",
    profile: { default_branch: "main", tag: "prod/{version}-{build}",
      build_number_policy: "manual", plan_max_age_minutes: 30, driver: null,
      listing: { preview: ["x"], diff: ["y"], validate: ["z"] }, secrets_dir_env: "APP_SECRETS",
      presets },
    setup,
    mirror: { path: "/srv/rcm/mirrors/app", age_seconds: 200, fetched_at: ago(200) },
    branches: { main: sha("9e1c4d2f"), dev: sha("7a03b9f0"), main_in_dev: true },
  };
  const secrets = { dir_env: "APP_SECRETS", items: [
    { name: "AuthKey.p8", kind: "file", optional: false, verify: "asc", present: true,
      size: 2112, fingerprint: "9f1c2a3b", verified_at: at, verify_error: null, max_kb: 64 },
    { name: "GH_TOKEN", kind: "value", optional: false, verify: "github", present: true,
      size: null, fingerprint: "ghp_…", verified_at: at, verify_error: null },
    { name: "review_information", kind: "dir", optional: false, verify: "none", present: true,
      fingerprint: "2/2 files", verified_at: null, verify_error: null,
      files: [{ name: "demo_user.txt", present: true, size: 12, fingerprint: "aabbccdd" },
              { name: "demo_password.txt", present: true, size: 9, fingerprint: "eeff0011" }] },
  ] };
  const planDoc = { schema: 1, build_name: "1.0.1", n: 181, first_release: false,
    store: { asc_live: "1.0.0", asc_live_build: 180, asc_editing: "1.0.1",
             play: { production: 180 } },
    blockers: [], warnings: [{ code: "W-TABLET", text: "no tablet screenshots" }],
    measured_at: ago(240) };
  const reviewPlanDoc = { schema: 2, build_name: "1.0.1", n: 181, plan_verdict: "ok",
    ios: unsafe ? "unsafe_release_type" : "ready", android: "ready",
    observed: { ios: "PREPARE_FOR_SUBMISSION", android: "completed", auto_release: false },
    listing: { preview: [], diff: [] }, measured_at: ago(240) };
  const uploadDoc = { schema: 1, n: 181, status: "success", mode: "upload",
    platforms: ["ios", "android"], tag: "prod/1.0.1-181" };
  const job = (id, preset, role) => ({ id, preset, role, state: "succeeded",
    sha: sha("9e1c4d2f"), ref: "main", started_at: ago(4000 - id), finished_at: ago(3000 - id),
    artifacts: [] });
  const release = {
    setup,
    plan: { job_id: 641, state: "succeeded", measured_at: ago(240), age_seconds: 240,
            stale: false, build_name: "1.0.1", doc: planDoc },
    review: { plan: { job_id: 651, state: "succeeded", age_seconds: 240, stale: false,
                      doc: reviewPlanDoc },
              result: null },
    // 역할 항목에 `finished_at` 은 없다 — 서버 `role_entry` 가 안 보낸다(§17-9). 시각은
    // `jobs[]` 행에서 온다. 스텁이 서버보다 후하면 그 열쇠를 읽는 버그가 여기서 안 잡힌다.
    upload: { job_id: 650, state: "succeeded", doc: uploadDoc },
    jobs: [job(651, "release-review", "review"), job(650, "release-upload", "upload"),
           job(641, "release-plan", "plan")],
  };
  const listing = { sha: sha("9e1c4d2f"),
    preview: ["ios.promotional_text: Short daily notes",
              "description: A calm journal for every day.",
              "ios.keywords: journal,mood,notes",
              "ios.support_url: https://example.invalid/support",
              "ios.subtitle: Daily notes", "android.title: Journal",
              "android.short_description: A calm journal",
              "android.full_description: A calm journal for every day, with photos.",
              "generated by store_listing.py"],
    diff: ["ios/ko/subtitle: «Daily» → «Daily notes»", "screenshots ios +1"],
    release_notes: { path: "store/release_notes/1.0.1/ko.txt",
                     text: "• photos in inquiries\n• fixes" },
    screenshots: [
      { path: "store/screenshots/ios/ko/01_iphone65_home.png", bytes: 1234,
        width: 1284, height: 2778 },
      { path: "store/screenshots/ios/ko/02_iphone65_write.png", bytes: 1200,
        width: 1284, height: 2778 },
      { path: "store/screenshots/android/ko-KR/01_phone_home.png", bytes: 999,
        width: null, height: null }],
    errors: [] };
  const ok = (body, status) => Promise.resolve({ ok: true, status: status || 200, body });
  window.rcmStoreCalls = [];
  window.rcmListingCalls = 0;
  window.rcmRefuse = null;
  // ── 버전 상세의 문안(§15): 이전 버전 값 · 편집본 · 그 둘의 diff ──
  // `prefill` 은 일부러 iOS 의 promotional_text · support_url · marketing_url 을 모른다 —
  // 그 셋은 화면이 «파일에서»(소개 자료 미리보기) 또는 빈 칸으로 채워야 한다(AC-C5).
  const NORM = (s) => (typeof s === "string" ? s.replace(/\r\n/g, "\n").trim() : "");
  const PKEYS = { ios: ["subtitle", "promotional_text", "description", "keywords", "support_url",
                        "marketing_url", "whats_new"],
                  android: ["title", "short_description", "full_description", "whats_new"] };
  const diffOf = (pre, ed) => {
    const fields = [], shots = {};
    Object.keys(PKEYS).forEach((p) => {
      const before = (pre && pre[p]) || {}, after = (ed && ed[p]) || {};
      PKEYS[p].forEach((k) => {
        if (!Object.prototype.hasOwnProperty.call(after, k)) return;
        if (NORM(before[k]) === NORM(after[k])) return;
        fields.push({ platform: p, key: k,
                      old: typeof before[k] === "string" ? before[k] : null, new: after[k] });
      });
      shots[p] = Object.keys(before).length ? "same" : "n/a";
    });
    return { fields: fields, screenshots: shots };
  };
  window.rcmPrefill = { schema: 1, source: "asc_live:1.0.1 · play_listing", locale: "ko",
    ios: { subtitle: "Daily notes", description: "A calm journal for every day.",
           keywords: "journal,mood,notes", whats_new: "Bug fixes." },
    android: { title: "Journal", short_description: "A calm journal",
               full_description: "A calm journal for every day.", whats_new: "Bug fixes." } };
  window.rcmEdited = null;
  window.rcmListingRefuse = null;
  // 버전 드래프트 한 행 — 서버 `_version_json` 의 공개 모양 그대로
  const draftRow = (id, iosV, androidV, state, patch) => Object.assign({
    id: id, repo: "app", ios_version: iosV, android_version: androidV,
    build_name: iosV || androidV, state: state, created_by: "pcs", created_at: ago(2400),
    last_edit_at: null, expires_at: new Date(Date.now() + 3600 * 1000).toISOString(),
    expired: false, expiry_warned: 0, asc_version_id: null, error: null,
    create_job_id: 700, delete_job_id: null, release_id: null, review_job_id: null,
    upload_job_id: null, has_prefill: false, has_edits: false, changed: 0 }, patch || {});
  window.rcmDraftRow = draftRow;
  window.rcmVersionExists = false;
  window.rcmVersions = {
    live: { ios: "1.1.0", android: "1.0.0", from_plan_job: 641 },
    hints: { ios: "1.1.1", android: "1.0.1" }, ttl_hours: 24,
    drafts: [draftRow(7, "1.0.2", "1.0.2", "editing",
      { changed: 3, expired: true, expiry_warned: 1, last_edit_at: ago(300) })],
    history: [{ id: 3, ios: "1.1.0", android: "1.0.0", submitted_at: ago(9 * 86400),
                review_job_id: 612 }] };
  window.rcmStoreApi = {
    repos: () => ok({ repos: [{ name: "app", release: true, setup }] }),
    repo: () => ok(doc),
    secrets: () => ok(secrets),
    putSecret: () => ok({}),
    verify: () => ok(secrets),
    fetchRemote: () => ok({ mirror: doc.mirror, branches: doc.branches }),
    release: () => ok(release),
    listing: () => { window.rcmListingCalls++; return ok(listing); },
    listingFileUrl: (name, path) =>
      "/api/repos/" + name + "/release/listing/file?path=" + encodeURIComponent(path),
    plan: (name, body) => { window.rcmStoreCalls.push(["plan", body]);
                            return ok({ job_id: 642 }, 202); },
    review: (name, body) => {
      window.rcmStoreCalls.push(["review", body]);
      if (window.rcmRefuse) return Promise.resolve({ ok: false, status: 409,
        body: { error: "refused", code: window.rcmRefuse, error_code: window.rcmRefuse } });
      return ok({ job_id: 660 }, 202);
    },
    validateListing: (name, body) => { window.rcmStoreCalls.push(["validate", body]);
      return ok({ ok: false, lines: ["ios/ko/keywords: 101 > 100"], exit: 1 }); },
    upload: () => ok({ job_id: 0 }, 202),
    github: () => ok({ log: [], tags: [], prs: null }),
    // ── 버전 드래프트. `window.rcmVersions` 를 바꾸면 다음 새로고침에 그 목록이 온다 ──
    versions: () => { window.rcmStoreCalls.push(["versions"]); return ok(window.rcmVersions); },
    version: (name, id) => {
      window.rcmStoreCalls.push(["version", id]);
      const row = (window.rcmVersions.drafts || []).filter((d) => String(d.id) === String(id))[0];
      if (!row) return Promise.resolve({ ok: false, status: 404,
        body: { error: "no version", code: "version_not_found" } });
      const pre = window.rcmPrefill, ed = window.rcmEdited, d = diffOf(pre, ed);
      return ok(Object.assign({}, row, { prefill: pre, edited: ed, diff: d,
        has_prefill: pre != null, has_edits: ed != null, changed: d.fields.length,
        release: { build_name: row.build_name } }));
    },
    // 자동 저장 — 보낸 키만 편집본에 겹친다(서버 `release_version_put_listing` 과 같은 규칙).
    // `window.rcmListingRefuse = 401` 이면 거절한다(E7), `window.rcmEdited` 를 직접 바꾸면
    // 다른 브라우저가 고친 것이 된다(E8).
    versionListing: (name, id, body) => {
      window.rcmStoreCalls.push(["versionListing", body]);
      if (window.rcmListingRefuse) return Promise.resolve({ ok: false,
        status: window.rcmListingRefuse,
        body: { error: "refused", code: "listing_refused", error_code: "listing_refused" } });
      const next = Object.assign({}, window.rcmEdited || {});
      Object.keys(body || {}).forEach((p) => {
        next[p] = Object.assign({}, next[p] || {}, body[p]); });
      window.rcmEdited = next;
      return ok({ id: id, state: "editing", edited: next,
                  last_edit_at: new Date().toISOString(),
                  diff: diffOf(window.rcmPrefill, next) });
    },
    versionCreate: (name, body) => {
      window.rcmStoreCalls.push(["versionCreate", body]);
      if (window.rcmVersionExists) return Promise.resolve({ ok: false, status: 409,
        body: { error: "draft #4 already has that ios version and is editing",
                code: "version_exists", error_code: "version_exists", id: 4, state: "editing" } });
      const id = 9;
      window.rcmVersions = Object.assign({}, window.rcmVersions, { drafts:
        [draftRow(id, body.ios_version || null, body.android_version || null, "creating")]
          .concat(window.rcmVersions.drafts || []) });
      return ok({ id: id, job_id: 700, state: "creating",
                  build_name: body.ios_version || body.android_version }, 202);
    },
    versionDiscard: (name, id) => {
      window.rcmStoreCalls.push(["versionDiscard", id]);
      window.rcmVersions = Object.assign({}, window.rcmVersions, {
        drafts: (window.rcmVersions.drafts || []).filter((d) => String(d.id) !== String(id)) });
      return ok({ id: id, job_id: null, state: "discarded" });
    },
  };
})();
"""

GROUPS_JS = """
(() => {
  const sec = (p) => document.querySelector('#review-panel .ssec[data-platform="' + p + '"]');
  const groups = (p) => [...sec(p).querySelectorAll('.grp')].map(g => g.dataset.group);
  const heads = (p) => [...sec(p).querySelectorAll('.grp h4')].map(h => h.textContent);
  return { ios: groups('ios'), android: groups('android'),
           iosHeads: heads('ios'), androidHeads: heads('android') };
})()
"""

# 출시 · 게시 · 롤아웃 버튼은 어떤 화면에도 없다(R9 · AC-D6 · AC-D10). 그것을 **글자가 아니라
# 신원으로** 건다(§17-2): 예전에는 「managed publishing」이 들어간 글을 통째로 면제했는데, 그
# 문구는 진짜 게시 버튼이 가장 달기 쉬운 말이라 `Publish now (managed publishing)` 같은 것이
# 그대로 빠져나갔다. 면제되는 것은 **두 가지 신원**뿐이다:
#   - `[data-sheet-fix]` — 시트의 «남은 것» 한 줄. 스크롤하고 포커스만 준다(아무것도 안 보낸다).
#   - `[data-inputs]` — 대기열 행의 작업 입력 칩. 계약 입력 **이름**(`play_managed_publishing=…`)
#     을 글자로 보일 뿐이고, 누르면 그 JSON 을 토스트로 띄운다.
# 낱말 목록에는 한국어도 있다 — 없으면 한국어로 붙인 버튼은 한 번도 검사받지 않는다.
# 면제는 신원으로만 한다(§17-2). M5s 결정 218 로 하나가 늘었다 — 「출시 예약」 영역
# (`[data-golive-sheet]`) **안의** `[data-golive]` 버튼만. 같은 속성을 영역 밖에 붙이면
# 그대로 걸린다. 영역은 부모 쪽에서 찾는다 — `closest` 는 자기 자신을 포함하므로 버튼에 영역
# 표시를 함께 달면 스스로를 면제했다(#255 검증 P2).
FORBIDDEN_BUTTONS_JS = """
[...document.querySelectorAll('button, [role="button"], input[type="submit"], a.btn')]
  .filter(b => !b.hasAttribute('data-sheet-fix') && !b.hasAttribute('data-inputs'))
  .filter(b => !(b.hasAttribute('data-golive') && b.parentElement
                 && b.parentElement.closest('[data-golive-sheet]')))
  .map(b => (b.textContent || b.value || '').trim())
  .filter(t => /release this version|publish|rollout|게시|출시|배포|롤아웃/i.test(t))
"""

# 제출 조건은 전부 바텀시트에 있다(워크플랜 §4.2) — 심사 패널은 상태 화면의 읽기 전용 배치다.
PANEL = "#review-panel"
SHEET = "#release-sheet"
SUBMIT = "#release-sheet [data-sheet-submit]"
MANAGED = '#release-sheet [data-review-check="managed"]'
ANDROID = '#release-sheet [data-review-check="android"]'


def _type_n(c: Chrome, value: str) -> None:
    c.eval(
        "(() => { const i = document.getElementById('sheet-n'); i.value = "
        + json.dumps(value)
        + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def _wait(c: Chrome, js: str, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not c.eval(js):
        time.sleep(0.05)
    assert c.eval(js), js


def _submit_reason(c: Chrome) -> str:
    return c.eval(_q("#release-sheet [data-sheet-reason]", ".textContent"))


def test_store_status_screen_keeps_the_review_panel_read_only(tmp_path):
    """항목 5~24 · 36 · 46~49 · AC-D6 — 릴리스 상태가 있으면 Store 행은 plan.json 의
    요약(라이브 · 편집 중 · Play 트랙 · next N · 플랜 나이)이고 Build·upload 행은
    upload.json 의 결과 + 이 회차의 작업 목록이다. 본체는 App Store 절과 Google Play 절을
    **같은 그룹 순서**로 나란히 그리고, Play 에 없는 필드는 — 와 이유다. 제출 조건(체크박스 ·
    관리형 게시 · 빌드 번호)과 «심사 제출» 은 **바텀시트로 갔다** — 이 화면에는 하나도
    없고, 최상단 큰 막대(.rbar)도 없다(결정 Q6). `unsafe_release_type` 은 닫을 수 없는 빨간
    띠다. Release · Publish · Rollout 버튼은 어떤 상태에도 없다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        ready = _q(PANEL) + " !== null"
        with Chrome(tmp_path / "chrome-review", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            # 쿼리가 달라야 다시 싣는다 — 해시만 바뀌면 boot() 가 안 돌아 토큰을 안 읽는다
            c.open(
                base + "&admin=1#/store/app/status",
                ready_js=ready + " && document.querySelector('#tok-btn').textContent"
                ".indexOf('macmini-admin') >= 0",
            )
            rows = c.eval(STORE_ROWS_JS)
            by = {r["row"]: r for r in rows}
            assert [r["row"] for r in rows] == ["setup", "source", "build", "store"], rows
            # 버전을 아는 회차: Refresh 는 한 번에 가고, «…for another version» 이 대화상자를 연다
            # (지난 플랜의 1.0.1 이 채워져 있다 — 이 스텁의 GitHub 카드에는 태그가 없다)
            other = '#store details.srow[data-row="store"] [data-plan-other]'
            assert c.eval(_q(other, ".textContent")) == "…for another version"
            c.eval(_q(other, ".click()"))
            _wait(c, "document.getElementById('plan-dialog').open === true")
            assert c.eval(_q("#plan-version", ".value")) == "1.0.1"
            c.eval(_q("#plan-dialog [data-plan-cancel]", ".click()"))
            _wait(c, "document.getElementById('plan-dialog').open === false")
            assert c.eval("window.rcmStoreCalls.filter(x => x[0] === 'plan').length") == 0
            c.eval(_q('#store details.srow[data-row="store"] [data-plan-refresh]', ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'plan')")
            first_plan = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "plan"]
            assert first_plan == [["plan", {"build_name": "1.0.1", "ref": "main"}]], first_plan
            assert c.eval("document.getElementById('plan-dialog').open") is False
            # Build·upload 행(항목 5): upload.json 의 결과 — 초록 접힘, 버전 (N) · 올림 · 태그
            build = by["build"]
            assert build["state"] == "ok" and build["open"] is False, build
            assert "1.0.1 (181)" in build["head"] and "uploaded" in build["head"], build
            assert "prod/1.0.1-181" in build["head"], build
            items = c.eval(
                "[...document.querySelectorAll("
                "'#store details.srow[data-row=\"build\"] .checklist .ci')]"
                ".map(li => [li.className.replace('ci ', ''), li.textContent.trim().slice(0, 40)])"
            )
            assert [i[0] for i in items] == ["ok", "ok", "ok"], items
            assert items[0][1].startswith("✓#641 release-plan · plan · succeeded"), items
            # Store 행(항목 6): plan.json 의 요약 + Refresh(= release-plan 잡)
            store = by["store"]
            assert store["state"] == "ok" and store["open"] is False, store
            assert "App Store live 1.0.0 (180)" in store["head"], store
            assert "editing 1.0.1" in store["head"] and "Play production 180" in store["head"]
            assert "next N 181" in store["head"] and "1 warnings" in store["head"], store
            assert re.search(r"plan \d+m ago", store["head"]), store
            assert c.eval(_q("#store [data-plan-refresh]", ".disabled")) is False

            # 본체(항목 7): 네 행이 초록이라 펼쳐져 있고, 필은 «not submitted»
            pill = _q("#review-panel [data-panel-pill]", ".getAttribute('data-panel-pill')")
            assert c.eval("document.getElementById('review-panel').open") is True
            assert c.eval(pill) == "not_submitted"
            head = c.eval(_q("#review-panel > summary", ".textContent"))
            assert "1.0.1 · build 181 · Submit for review · App Store + Google Play" in head, head
            # 두 절 — 같은 그룹 순서 · 같은 줄 수 (항목 15)
            groups = c.eval(GROUPS_JS)
            assert groups["ios"] == [
                "screenshots",
                "version_info",
                "whats_new",
                "build",
                "review_info",
            ], groups
            assert groups["android"] == [
                "graphics",
                "store_listing",
                "release_notes",
                "release",
                "app_content",
            ], groups
            assert len(groups["iosHeads"]) == len(groups["androidHeads"]) == 5, groups
            assert groups["iosHeads"][1] == "Version information", groups
            assert groups["androidHeads"][1] == "Store listing", groups
            body = c.eval("document.getElementById('review-panel').innerText")
            assert "Play has no such field" in body, body[:1500]
            assert "Promotional text" in body and "Short description" in body, body[:1500]
            assert "ready" in body and "judged 4m ago" in body, body[:1500]
            assert "Nothing goes live on approval by itself." in body
            assert "Play has no API to publish a held release" in body, body[:1500]
            assert "Approval does not release" not in body
            assert "console-only — not touched by rcm" in body
            assert "unknown to the API" in body, "the managed-publishing pill never turns green"
            assert "undefined" not in body and "NaN" not in body
            # 글자 수 세기(항목 11) · changed 칩(항목 21) · 스크린샷 띠(항목 10)
            counters = c.eval(
                "[...document.querySelectorAll("
                "'#review-panel .ssec[data-platform=\"ios\"] .counter')].map(e => e.textContent)"
            )
            assert "11/30" in counters, counters  # «Daily notes» / subtitle 30
            assert c.eval("document.querySelectorAll('#review-panel .chip.changed').length") >= 1
            shots = c.eval(
                "[...document.querySelectorAll('#review-panel .ssec img')]"
                ".map(i => i.getAttribute('src'))"
            )
            assert len(shots) == 3, shots
            assert all("/release/listing/file?path=" in s for s in shots), shots
            ios_imgs = "document.querySelectorAll('#review-panel .ssec[data-platform=\"ios\"] img')"
            assert c.eval(ios_imgs + ".length") == 2
            # 릴리스 노트 — 같은 원문, 상한만 다르다(4000 · 500)
            assert "/4000" in body and "/500" in body, body[:2000]

            # AC-D6 — 제출 조건과 «심사 제출» 은 이 화면에 하나도 없다(시트로 갔다)
            assert c.eval(_q("#review-panel [data-sheet-submit]")) is None
            n_checks = "document.querySelectorAll('#review-panel [data-review-check]').length"
            assert c.eval(n_checks) == 0
            assert c.eval(_q("#review-panel .nbox")) is None
            assert c.eval(_q("#review-panel [data-n-mode-toggle]")) is None
            assert c.eval(_q("#store [data-release-bar]")) is None, "최상단 큰 막대는 없앴다"
            assert c.eval(_q("#store [data-sheet]")) is None, "시트는 버전 페이지에만 있다(R10)"
            # 남는 것은 진단용 두 작업뿐이다
            assert c.eval(_q("#review-panel [data-plan-review]", ".disabled")) is False
            assert c.eval(_q("#review-panel [data-validate-listing]", ".disabled")) is False
            # 출시 버튼은 없다 — 어떤 상태에도 (계약 §6)
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []

            # 폰 폭(항목 41): 두 절이 세로로 쌓이고 옆으로 새지 않는다
            c.viewport(390, mobile=True)
            assert c.eval("document.documentElement.scrollWidth") <= 390
            cols = c.eval(
                "getComputedStyle(document.querySelector('#review-panel .stores'))"
                ".gridTemplateColumns.split(' ').length"
            )
            assert cols == 1, cols
            c.viewport(1240)

            # 항목 36 — unsafe_release_type: 닫을 수 없는 빨간 띠, 필 빨강, Submit 닫힘
            banner = "[data-unsafe-banner]"
            c.open(base + "&unsafe=1#/store/app/status", ready_js=_q(banner) + " !== null")
            assert c.eval(_q(banner, ".getAttribute('role')")) == "alert"
            kind = c.eval(_q(banner, ".getAttribute('data-unsafe-banner')"))
            assert kind == "unsafe_release_type", kind
            n_buttons = c.eval(f"document.querySelectorAll('{banner} button').length")
            assert n_buttons == 0, "not dismissable"
            assert "not set to manual release" in c.eval(_q(banner, ".textContent"))
            assert c.eval(pill) == "unsafe_release_type"
            assert c.eval("document.getElementById('review-panel').open") is False
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 한국어로 바꿔도 스토어·필드 이름은 카탈로그에서 온다 — 판정 낱말은 서버 것 그대로.
            # 접혀 있어도 textContent 에는 본문이 있다.
            c.eval("document.getElementById('lang-btn').click()")
            ko = c.eval("document.getElementById('review-panel').textContent")
            assert "App Store · iOS" in ko and "버전 정보" in ko, ko[:800]
            assert "unsafe_release_type" in ko, ko[:800]
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 스토어 심사 상태(M5s PR E · §4.4 · §7 S15) ─────────────────────────────────────────────
#
# RELEASE_STUB_JS 위에 status 역할을 덧씌운다: 프로파일에 `presets.status`, 릴리스 보기에 `status`
# 항목(iOS 승인 · Android 는 목록에 없는 값)과 도는 status 잡 하나, 그리고 `checkStatus` 호출.
# `?stale=1` 이면 오래된 상태다. `?checkfail=1` 이면 그 뒤의 조회 #690 이 실패했다.
# `?checksched=1` 이면 실패한 #690 뒤에 예약된 조회 #695 가 있다(M5s G — 예약은 결과가 아니다).
# `?docfailed=1` 이면 문서를 쓴 #680 이 실패로 끝났다(문서는 남았지만 그 잡의 상태를 같이 그린다).
STORE_CHECK_STUB_JS = r"""
(() => {
  const stale = /[?&]stale=1(&|$)/.test(location.search);
  const checkSched = /[?&]checksched=1(&|$)/.test(location.search);
  const checkFailed = checkSched || /[?&]checkfail=1(&|$)/.test(location.search);
  const docFailed = /[?&]docfailed=1(&|$)/.test(location.search);
  const ok = (body, status) => Promise.resolve({ ok: true, status: status || 200, body });
  const api = window.rcmStoreApi, repo = api.repo, release = api.release;
  const statusDoc = { schema: 1, checked_at: new Date(Date.now() - 120000).toISOString(),
    ios: { version: "1.0.1", build: 181, state: "approved", raw_state: "PENDING_DEVELOPER_RELEASE",
           release_type: "MANUAL", phased: null },
    android: { version: "1.0.1", version_code: 181, state: "APPROVED_NOT_PUBLISHED",
               raw_state: "RELEASE_LIFECYCLE_STATE_APPROVED_NOT_PUBLISHED", user_fraction: null } };
  api.repo = (name) => repo(name).then((r) => {
    const body = JSON.parse(JSON.stringify(r.body));
    body.profile.presets.status = "release-status";
    return Object.assign({}, r, { body });
  });
  api.release = (name) => release(name).then((r) => {
    const body = Object.assign({}, r.body, {
      status: { job_id: 680, state: docFailed ? "failed" : "succeeded",
                measured_at: statusDoc.checked_at,
                age_seconds: stale ? 3000 : 120, stale: stale, doc: statusDoc },
      jobs: [{ id: 690, preset: "release-status", role: "status",
               state: checkFailed ? "failed" : "running",
               sha: "9e1c4d2f" + "0".repeat(32), ref: "main",
               started_at: new Date(Date.now() - 5000).toISOString(), finished_at: null,
               artifacts: [] }].concat(checkSched ? [{ id: 695, preset: "release-status",
               role: "status", state: "scheduled", sha: "9e1c4d2f" + "0".repeat(32), ref: "main",
               started_at: null, finished_at: null, artifacts: [] }] : [], r.body.jobs) });
    return Object.assign({}, r, { body });
  });
  api.checkStatus = (name, body) => {
    window.rcmStoreCalls.push(["checkStatus", body]); return ok({ job_id: 691 }, 202); };
})();
"""
CHECK = "#review-panel [data-store-check]"


def test_store_review_panel_draws_both_stores_state_and_checks_again(tmp_path):
    """S15 — 검토 패널은 두 스토어의 심사 상태를 읽기 전용으로 그린다. 목록에 없는 값은
    unknown 이고 스토어 원문(`raw_state`)은 보조로 남는다. 나이와 stale 을 보이고, 「새로 조회」는
    `POST …/release/status` 하나다. 도는 status 잡은 Build·upload 행의 「지금 하는 일」이 아니다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        ready = _q(CHECK) + " !== null"
        with Chrome(tmp_path / "chrome-store-check", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": STORE_CHECK_STUB_JS})
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['alice'])})")
            c.open(base + "&t=1#/store/app/status", ready_js=ready)
            rows = c.eval(
                "[...document.querySelectorAll('" + CHECK + " [data-store-check-platform]')]"
                ".map(li => [li.getAttribute('data-store-check-platform'),"
                " li.getAttribute('data-state'), li.textContent.replace(/\\s+/g, ' ').trim()])"
            )
            assert [r[:2] for r in rows] == [["ios", "approved"], ["android", "unknown"]], rows
            assert "approved" in rows[0][2] and "1.0.1 (181)" in rows[0][2], rows
            assert "PENDING_DEVELOPER_RELEASE" in rows[0][2], rows
            assert "unknown" in rows[1][2], rows
            assert "RELEASE_LIFECYCLE_STATE_APPROVED_NOT_PUBLISHED" in rows[1][2], rows
            age = c.eval(_q(CHECK + " [data-store-check-age]", ".textContent"))
            assert age == "checked 2m ago · job #680", age
            assert c.eval(_q(CHECK, ".getAttribute('data-stale')")) == "0"
            assert c.eval(_q(CHECK + " [data-store-check-stale]")) is None
            running = c.eval(_q(CHECK + " [data-store-check-running]", ".textContent"))
            assert "#690" in running, running
            # 도는 status 잡은 Build·upload 행의 「지금 하는 일」이 아니다(§3 #11)
            by = {r["row"]: r for r in c.eval(STORE_ROWS_JS)}
            assert "release-status" not in by["build"]["head"], by["build"]
            assert by["build"]["state"] != "running", by["build"]
            build_items = c.eval(
                "[...document.querySelectorAll("
                "'#store details.srow[data-row=\"build\"] .checklist .ci')]"
                ".map(li => li.textContent)"
            )
            assert not any("#690" in t for t in build_items), build_items
            # 「새로 조회」 — 이 회차의 버전을 싣는다
            button = CHECK + " [data-store-check-refresh]"
            assert c.eval(_q(button, ".textContent")) == "Check again"
            assert c.eval(_q(button, ".disabled")) is False
            c.eval(_q(button, ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'checkStatus')")
            calls = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "checkStatus"]
            assert calls == [["checkStatus", {"build_name": "1.0.1"}]], calls
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []
            # 폰 폭: 긴 스토어 원문이 옆으로 새지 않는다
            c.viewport(390, mobile=True)
            assert c.eval("document.documentElement.scrollWidth") <= 390
            c.viewport(1240)
            # 한국어
            c.eval("document.getElementById('lang-btn').click()")
            _wait(c, _q(CHECK, ".textContent.indexOf('스토어 심사 상태') >= 0"))
            ko = c.eval(_q(CHECK, ".textContent"))
            assert "승인됨" in ko and "알 수 없음" in ko, ko
            assert c.eval(_q(button, ".textContent")) == "새로 조회"
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 오래된 상태 — 판단하기 전에 새로 조회하라고 말한다
            c.open(base + "&stale=1#/store/app/status", ready_js=ready)
            assert c.eval(_q(CHECK, ".getAttribute('data-stale')")) == "1"
            note = c.eval(_q(CHECK + " [data-store-check-stale]", ".textContent"))
            assert "older than 30 minutes" in note, note
            assert c.eval(_q(CHECK + " [data-store-check-age]", ".textContent")).startswith(
                "checked 50m ago"
            )
            # 새로 조회가 실패했다 — 예전 상태를 아무 말 없이 그리지 않는다
            c.open(base + "&checkfail=1#/store/app/status", ready_js=ready)
            failed = c.eval(_q(CHECK + " [data-store-check-failed]", ".textContent"))
            assert failed.startswith("Last check #690 did not succeed (failed)."), failed
            assert c.eval(_q(CHECK + " [data-store-check-running]")) is None
            assert c.eval(_q(CHECK + " [data-store-check-job-state]")) is None
            # 실패 뒤에 예약된 조회가 있어도 실패 줄은 남는다 — 예약은 결과가 아니다(M5s G)
            c.open(base + "&checksched=1#/store/app/status", ready_js=ready)
            failed = c.eval(_q(CHECK + " [data-store-check-failed]", ".textContent"))
            assert failed.startswith("Last check #690 did not succeed (failed)."), failed
            # 문서를 쓴 잡이 실패로 끝났다 — 문서 옆에 그 잡의 상태 낱말을 그린다
            c.open(base + "&docfailed=1#/store/app/status", ready_js=ready)
            span = CHECK + " [data-store-check-job-state]"
            assert c.eval(_q(span, ".getAttribute('data-store-check-job-state')")) == "failed"
            assert c.eval(_q(span, ".textContent")) == "failed"
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 릴리스 드라이버 스테퍼 · N 대화상자 · GitHub 카드 · 예행 (항목 25 · 26 · 28 · 37~39) ──────
#
# RELEASE_STUB_JS 위에 `driver` · `github` 와 드라이버 네 호출을 덧씌운다. `?driver=s2` 는 exit 2 +
# plan_n 181(사람 단계), `running` 은 S5 진행 중, `exit3` 은 업로드 결과 모름.
DRIVER_STUB_JS = r"""
(() => {
  const mode = (/[?&]driver=(\w+)/.exec(location.search) || [])[1] || "s2";
  const ago = (s) => new Date(Date.now() - s * 1000).toISOString();
  const base = { build_name: "1.0.1", started_at: ago(2280), started_by: "pcs", pid: null,
    exit_code: null, plan_n: 181, log_tail: ["stage S0 branch release/1.0.1 @ 7a03b9f",
      "stage S1 plan #641", "plan: N = 181"], status: [] };
  const states = {
    s2: Object.assign({}, base, { running: false, exit_code: 2,
      status: ["release 1.0.1: stage S2 waiting for --confirm-build-number"] }),
    running: Object.assign({}, base, { running: true, pid: 4242,
      status: ["release 1.0.1: stage S5 scenario QA · job #643"] }),
    exit3: Object.assign({}, base, { running: false, exit_code: 3,
      status: ["release 1.0.1: stage S7 upload — result unknown"] }),
  };
  const ok = (body, status) => Promise.resolve({ ok: true, status: status || 200, body });
  const sha = (p) => p + "0".repeat(40 - p.length);
  const rec = (kind) => (name, body) => {
    window.rcmStoreCalls.push([kind, body]); return ok({ release_id: 7 }, 202); };
  Object.assign(window.rcmStoreApi, {
    driver: () => ok(states[mode]),
    driverStart: rec("start"), driverConfirm: rec("confirm"), driverAbort: rec("abort"),
    driverRetry: rec("retry"),
    upload: (name, body) => {
      window.rcmStoreCalls.push(["upload", body]); return ok({ job_id: 660 }, 202); },
    github: () => ok({
      log: [1, 2, 3, 4, 5].map((i) => ({ sha: sha("9e1c4d2" + i), subject: "feat(x): change " + i,
        author: "pcs", at: ago(i * 3600) })),
      tags: [{ name: "prod/1.0.0-179", at: ago(9 * 86400) },
             { name: "prod/1.0.0-180", at: ago(2 * 86400) }],
      prs: null }),
  });
})();
"""

STEPPER_JS = """
[...document.querySelectorAll('#store details.srow[data-row="build"] ol.stepper li.st')]
  .map(li => [li.getAttribute('data-stage'), li.className.replace('st ', ''),
              li.querySelector('.g').textContent])
"""
CONFIRM_GO = "#confirm-n-dialog [data-confirm-n-go]"


def _type_driver_n(c: Chrome, value: str) -> None:
    c.eval(
        "(() => { const i = document.getElementById('driver-n'); i.value = "
        + json.dumps(value)
        + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def test_store_driver_stepper_typed_n_abort_and_no_retry_on_unknown(tmp_path):
    """항목 25 · 26 · 28 · 37~39 — 드라이버가 exit 2 로 멈추고 plan_n 이 있으면 S2 가 사람 단계고
    N 대화상자가 뜬다: 틀린 N 은 Confirm 이 닫힌 채 «≠ 181», 맞는 N 이 열고, 보낸 본문은
    `{build_name, build_number:"181"}` 그대로다. 도는 중이면 S5 가 파랑 ▶, 앞은 ✓, 뒤는 ·,
    Abort 가 열린다. exit 3 은 보라 «result unknown» 이고 Retry 가 없다. Source 행에는
    미러의 커밋 다섯 · 태그(latest) · «PR list: next». 예행 버튼은 rehearsal 본문만 보내고
    mode=upload 버튼은 없다. 한국어로 바꾸면 단계 이름이 카탈로그에서 온다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        build_row = '#store details.srow[data-row="build"]'
        with Chrome(tmp_path / "chrome-driver", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": DRIVER_STUB_JS})
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            # S2 — 대화상자가 저절로 뜬다
            c.open(
                base + "&admin=1&driver=s2#/store/app/status",
                # 문서가 바뀌는 순간엔 요소가 아직 없다 — null 이면 예외가 아니라 «아직» 이어야 한다
                ready_js="(document.getElementById('confirm-n-dialog') || {}).open === true",
            )
            steps = c.eval(STEPPER_JS)
            assert [s[0] for s in steps] == [f"S{i}" for i in range(9)], steps
            assert [s[1] for s in steps] == ["done", "done", "human"] + ["todo"] * 6, steps
            assert c.eval(_q("#store [data-release-bar]")) is None, "최상단 큰 막대는 없앴다"
            row_state = c.eval(_q(build_row, ".getAttribute('data-state')"))
            assert row_state == "stale", row_state  # 사람 단계는 황토
            head = c.eval(_q(build_row + " > summary", ".textContent"))
            assert "waiting for the typed build number 181" in head, head
            dlg = c.eval("document.getElementById('confirm-n-dialog').innerText")
            assert "Confirm build number for 1.0.1" in dlg and "181" in dlg, dlg
            disabled = _q(CONFIRM_GO, ".disabled")
            assert c.eval(disabled) is True
            _type_driver_n(c, "180")
            assert c.eval(disabled) is True, "a wrong N keeps Confirm closed"
            assert c.eval(_q("#confirm-n-dialog [data-driver-n-state]", ".textContent")) == "≠ 181"
            _type_driver_n(c, "181")
            assert c.eval(disabled) is False
            assert c.eval(_q(CONFIRM_GO, ".textContent")) == "Confirm 181 and continue"
            c.eval(_q(CONFIRM_GO, ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'confirm')")
            calls = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "confirm"]
            assert calls[-1][1] == {"build_name": "1.0.1", "build_number": "181"}, calls
            _wait(c, "document.getElementById('confirm-n-dialog').open === false")
            # 같은 회차에 다시 저절로 뜨지 않는다 — 버튼이 다시 연다
            c.eval("document.dispatchEvent(new Event('visibilitychange'))")
            assert c.eval("document.getElementById('confirm-n-dialog').open") is False
            c.eval(_q(build_row + " [data-driver-confirm-open]", ".click()"))
            assert c.eval("document.getElementById('confirm-n-dialog').open") is True
            assert c.eval(disabled) is True, "the typed N is spent after a confirm"
            c.eval(_q("#confirm-n-dialog [data-confirm-n-cancel]", ".click()"))
            # «빌드 번호: 자동» — 대화상자에 입력 칸이 없고 바로 열린다, 본문은 "auto"
            c.eval(_q(build_row + ' [data-n-mode="auto"]', ".click()"))
            auto_btn = _q(build_row + ' [data-n-mode="auto"]', ".getAttribute('aria-pressed')")
            _wait(c, auto_btn + " === 'true'")
            hint = c.eval(_q(build_row + " [data-driver-n-hint]", ".textContent"))
            assert "no dialog" in hint, hint
            c.eval(_q(build_row + " [data-driver-confirm-open]", ".click()"))
            assert c.eval("document.getElementById('confirm-n-dialog').open") is True
            assert c.eval("document.querySelector('#confirm-n-dialog .nbox').hidden") is True
            dlg = c.eval("document.getElementById('confirm-n-dialog').innerText")
            assert "used as is" in dlg and "181" in dlg, dlg
            assert c.eval(disabled) is False, "auto: Confirm opens without typing"
            c.eval(_q(CONFIRM_GO, ".click()"))
            _wait(c, "window.rcmStoreCalls.filter(x => x[0] === 'confirm').length >= 2")
            calls = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "confirm"]
            assert calls[-1][1] == {"build_name": "1.0.1", "build_number": "auto"}, calls
            _wait(c, "document.getElementById('confirm-n-dialog').open === false")
            c.eval(_q(build_row + ' [data-n-mode="typed"]', ".click()"))
            # GitHub 카드(항목 25)
            gh = c.eval(_q('#store details.srow[data-row="source"] [data-github]', ".textContent"))
            assert "main · last 5" in gh and "9e1c4d2" in gh and "feat(x): change 5" in gh, gh
            assert "prod/1.0.0-180" in gh and "latest" in gh, gh
            assert "PR list: next (needs the GH token)" in gh, gh
            n_sha = c.eval("document.querySelectorAll('#store table.gh td.sha').length")
            assert n_sha == 5, n_sha
            # 예행 — rehearsal 본문만; mode=upload 버튼은 없다
            c.eval(_q(build_row + " [data-upload-rehearsal]", ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'upload')")
            up = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "upload"]
            assert up[-1][1] == {
                "mode": "rehearsal",
                "build_name": "1.0.1",
                "confirm_build_number": "181",
            }, up
            texts = c.eval(
                "[...document.querySelectorAll('#store button')].map(b => b.textContent.trim())"
            )
            assert not [t for t in texts if re.fullmatch(r"upload", t, re.I)], texts
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []

            # 도는 중 S5 — 앞 ✓, 지금 ▶ 파랑, 뒤 ·, Abort 열림
            c.open(
                base + "&admin=1&driver=running#/store/app/status",
                ready_js=_q(build_row + ' [data-driver-stage="S5"]') + " !== null",
            )
            steps = c.eval(STEPPER_JS)
            assert [s[1] for s in steps] == ["done"] * 5 + ["current"] + ["todo"] * 3, steps
            assert [s[2] for s in steps] == ["✓"] * 5 + ["▶"] + ["·"] * 3, steps
            assert c.eval(_q("#store [data-release-bar]")) is None

            # 글꼴 위계 — 화면 제목은 title(18px), 행 제목은 subtitle(14px), 보조는 caption(12px)
            def fs(sel: str) -> str:
                return c.eval(
                    "getComputedStyle(document.querySelector(" + json.dumps(sel) + ")).fontSize"
                )

            assert fs("#store > .s-h .t") == "18px"
            assert fs(build_row + " > summary .t") == "14px"
            assert fs("body") == "13px"
            assert c.eval(_q(build_row, ".getAttribute('data-state')")) == "running"
            head = c.eval(_q(build_row + " > summary", ".textContent"))
            assert "stage S5 scenario QA" in head and "started by pcs" in head, head
            assert c.eval(_q(build_row + " [data-driver-abort]", ".disabled")) is False
            assert c.eval(_q(build_row + " [data-driver-retry]")) is None
            assert c.eval(_q(build_row + " [data-driver-start]")) is None
            assert c.eval("document.getElementById('confirm-n-dialog').open") is False
            c.eval(_q(build_row + " [data-driver-abort]", ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'abort')")
            ab = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "abort"]
            assert ab[-1][1] == {"build_name": "1.0.1"}, ab

            # exit 3 — 보라 «result unknown», Retry 없음, Start 도 닫힘
            c.open(
                base + "&admin=1&driver=exit3#/store/app/status",
                ready_js=_q(build_row + ' [data-driver-exit="3"]') + " !== null",
            )
            steps = c.eval(STEPPER_JS)
            assert steps[7][1] == "unknown" and steps[7][2] == "?", steps
            head = c.eval(_q(build_row + " > summary", ".textContent"))
            assert "result unknown — do not resubmit" in head, head
            assert c.eval(_q(build_row + " [data-driver-retry]")) is None
            assert c.eval(_q(build_row + " .drv-head", ".className")) == "drv-head lost"
            assert c.eval(_q(build_row + " [data-driver-start-go]", ".disabled")) is True
            reason = c.eval(_q(build_row + " [data-driver-reason]", ".textContent"))
            assert "result unknown" in reason, reason
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 한국어
            c.eval("document.getElementById('lang-btn').click()")
            ko = c.eval(_q(build_row, ".textContent"))
            assert "시나리오 QA" in ko and "결과 모름" in ko, ko[:600]
            assert "예행 (업로드 없음)" in ko, ko[:600]
            assert "undefined" not in ko and "NaN" not in ko
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 첫 사용 — 플랜이 없으면 «Refresh (release-plan)» 는 버전을 묻는다 ─────────────
#
# 실제 서버에서 사람이 본 버그: 플랜이 없을 때 build_name "" 으로 보내면 400
# `build_name is required` 가 오고, 그 오류는 접힌 회색 Store 행의 본문에 있어 아무 반응이
# 없어 보였다.
FIRST_USE_STUB_JS = r"""
(() => {
  const ago = (s) => new Date(Date.now() - s * 1000).toISOString();
  const ok = (body, status) => Promise.resolve({ ok: true, status: status || 200, body });
  window.rcmPlanRefuse = false;
  Object.assign(window.rcmStoreApi, {
    release: () => ok({
      setup: { required: 3, present: 3, verified: 3, complete: true, missing: [] },
      plan: null, review: { plan: null, result: null }, upload: null, jobs: [] }),
    github: () => ok({ log: [], prs: null,
      tags: [{ name: "prod/1.0.0-179", at: ago(9 * 86400) },
             { name: "prod/1.0.0-180", at: ago(2 * 86400) }] }),
    plan: (name, body) => {
      window.rcmStoreCalls.push(["plan", body]);
      if (window.rcmPlanRefuse) return Promise.resolve({ ok: false, status: 400,
        body: { error: "build_name is required" } });
      return ok({ job_id: 642 }, 202);
    },
  });
})();
"""

PLAN_GO = "#plan-dialog [data-plan-go]"


def _type_plan_version(c: Chrome, value: str) -> None:
    c.eval(
        "(() => { const i = document.getElementById('plan-version'); i.value = "
        + json.dumps(value)
        + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def test_store_first_use_refresh_asks_for_the_version_and_shows_a_refusal_in_the_row_head(
    tmp_path,
):
    """첫 사용: 플랜이 없으면 «Refresh (release-plan)» 는 바로 보내지 않고 «Store snapshot for
    which version?» 대화상자를 연다 — GitHub 카드의 최신 `prod/1.0.0-180` 태그에서 `1.0.0` 이
    채워져 있고, `1.0` 은 Go 가 닫힌 채, `1.0.1` 이 열며, 보낸 본문은 `{build_name, ref}` 그대로다.
    서버가 400 으로 거절하면 그 글자가 접힌 회색 행 속이 아니라 Store 행 **머리** 에 빨갛게 오고
    행은 열린다. 버전을 모르는 동안 «…for another version» 은 없다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        store_row = '#store details.srow[data-row="store"]'
        refresh = store_row + " [data-plan-refresh]"
        with Chrome(tmp_path / "chrome-first-use", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": FIRST_USE_STUB_JS})
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            c.open(
                base + "&admin=1#/store/app/status",
                ready_js="((" + _q(refresh) + ") || {}).disabled === false",
            )
            row = [r for r in c.eval(STORE_ROWS_JS) if r["row"] == "store"][0]
            assert row["state"] == "na" and row["open"] is False, row
            assert "no plan yet" in row["head"], row
            assert c.eval(_q(store_row + " [data-plan-other]")) is None, "no version known yet"
            # Refresh → 대화상자, 태그에서 온 1.0.0 이 채워져 있고 Go 는 열려 있다
            c.eval(_q(refresh, ".click()"))
            _wait(c, "document.getElementById('plan-dialog').open === true")
            assert c.eval("window.rcmStoreCalls.filter(x => x[0] === 'plan').length") == 0
            assert c.eval(_q("#plan-version", ".value")) == "1.0.0"
            assert c.eval("document.activeElement.id") == "plan-version"
            title = c.eval("document.getElementById('plan-title').textContent")
            assert title == "Store snapshot for which version?", title
            disabled = _q(PLAN_GO, ".disabled")
            assert c.eval(disabled) is False
            _type_plan_version(c, "1.0")
            assert c.eval(disabled) is True, "major.minor is not a version"
            hint = c.eval(_q("#plan-dialog [data-plan-version-state]", ".textContent"))
            assert "1.0.1" in hint, hint
            _type_plan_version(c, "")
            assert c.eval(disabled) is True
            _type_plan_version(c, "1.0.1")
            assert c.eval(disabled) is False
            assert c.eval(_q("#plan-dialog [data-plan-version-state]", ".textContent")) == ""
            c.eval(_q(PLAN_GO, ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'plan')")
            calls = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "plan"]
            assert calls == [["plan", {"build_name": "1.0.1", "ref": "main"}]], calls
            _wait(c, "document.getElementById('plan-dialog').open === false")
            _wait(c, "document.getElementById('toast').hidden === false")
            assert "642" in c.eval("document.getElementById('toast').textContent")
            assert c.eval(_q(store_row + " [data-plan-error]")) is None
            # 서버가 400 으로 거절하면 — 머리에 빨갛게, 행은 열린다
            c.eval("window.rcmPlanRefuse = true")
            _wait(c, "((" + _q(refresh) + ") || {}).disabled === false")
            c.eval(_q(refresh, ".click()"))
            _wait(c, "document.getElementById('plan-dialog').open === true")
            assert c.eval(_q("#plan-version", ".value")) == "1.0.0"
            c.eval(_q(PLAN_GO, ".click()"))
            _wait(c, "window.rcmStoreCalls.filter(x => x[0] === 'plan').length === 2")
            _wait(c, _q(store_row + " > summary [data-plan-error]") + " !== null")
            row = [r for r in c.eval(STORE_ROWS_JS) if r["row"] == "store"][0]
            assert row["state"] == "bad" and row["open"] is True, row
            assert "plan failed: build_name is required" in row["head"], row
            err = c.eval(_q(store_row + " > summary [data-plan-error]", ".className"))
            assert err == "bad", err
            assert c.eval("document.getElementById('plan-dialog').open") is False
            # 한국어로도 머리에 있다
            c.eval("document.getElementById('lang-btn').click()")
            head = c.eval(_q(store_row + " > summary", ".textContent"))
            assert "플랜 실패: build_name is required" in head, head
            assert c.eval("document.getElementById('plan-title').textContent") == (
                "어느 버전의 스토어 상태를 볼까요?"
            )
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 버전 목록 · 새 버전 대화상자 · 상태 화면 (docs/version-page-workplan.md §3 · AC-C2~C4) ──
#
# RELEASE_STUB_JS 의 `versions` 넷을 그대로 쓴다. `window.rcmVersions` 를 갈아끼우면 다음
# 새로고침에 그 목록이 오고, `window.rcmVersionExists = true` 면 만들기가 409 로 거절된다.

VERSION_ROWS_JS = """
(() => [...document.querySelectorAll('#store .vrow')].map((d) => ({
  row: d.getAttribute('data-vrow'), state: d.getAttribute('data-state') || '',
  cls: d.className, text: d.textContent.replace(/\\s+/g, ' ').trim(),
})))()
"""

STRIP_JS = """
(() => {
  const s = document.querySelector('#store .vstrip');
  if (!s) return null;
  return { tone: s.getAttribute('data-strip'), href: s.getAttribute('href'),
           chips: [...s.querySelectorAll('.vchip')].map((c) => [c.getAttribute('data-chip'),
             c.className.replace('vchip ', ''), c.textContent.replace(/\\s+/g, ' ').trim()]) };
})()
"""

VERSION_GO = "#version-dialog [data-version-go]"


def _type_version(c: Chrome, platform: str, value: str) -> None:
    c.eval(
        "(() => { const i = document.querySelector('#version-dialog [data-version-name="
        + json.dumps(platform)
        + "]'); i.value = "
        + json.dumps(value)
        + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def _check_version(c: Chrome, platform: str, on: bool) -> None:
    c.eval(
        "(() => { const i = document.querySelector('#version-dialog [data-version-check="
        + json.dumps(platform)
        + "]'); i.checked = "
        + ("true" if on else "false")
        + "; i.dispatchEvent(new Event('change', { bubbles: true })); return true; })()"
    )


def test_store_tab_opens_on_the_version_list_and_the_four_rows_are_on_status(tmp_path):
    """AC-C2 · E13 · E24 — `#/store/app` 은 버전 목록이다: 초록 요약 띠(자격 증명 · 소스 · 스토어,
    막힘도 경고도 없으면 그 칩은 없다) · «+ 새 버전 만들기» · 드래프트 행 · 라이브 행 · 지난 행.
    행 넷과 심사 패널은 `#/store/app/status` 에 있고, 목록에는 하나도 없다. 편집한 채 TTL 이 지난
    드래프트는 «만료 · 사람이 정리» 라고 말하고 «버리기» 는 사람에게 남는다(E13). 드래프트 40개도
    한 요청이다(E24). 이 화면은 드라이버도 소개 자료도 부르지 않는다 — 서버에서 프로세스가 돈다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-versions", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            c.open(
                base + "&admin=1#/store/app",
                ready_js=_q("#store [data-version-new]") + " !== null",
            )
            strip = c.eval(STRIP_JS)
            assert strip["tone"] == "ok", strip
            assert strip["href"] == "#/store/app/status"
            # 이 스텁의 플랜에는 경고가 하나 있다 — 막힘 칩은 있고, 경고만이면 빨갛지 않다
            assert [chip[0] for chip in strip["chips"]] == [
                "credentials",
                "source",
                "store",
                "blockers",
            ], strip
            assert strip["chips"][0][1] == "ok" and "secrets 3/3 set" in strip["chips"][0][2]
            assert "App Store 1.0.0 (180)" in strip["chips"][2][2], strip["chips"][2]
            assert "next build 181" in strip["chips"][2][2], strip["chips"][2]
            assert strip["chips"][3] == ["blockers", "ok", "✓blockers 0 · warnings 1"], strip
            rows = c.eval(VERSION_ROWS_JS)
            assert [r["row"] for r in rows] == ["7", "live", "3"], rows
            assert "1.0.2" in rows[0]["text"] and "editing" in rows[0]["text"], rows[0]
            assert "3 fields changed" in rows[0]["text"], rows[0]
            assert "no build yet" in rows[0]["text"], rows[0]
            # E13 — 편집한 채 만료된 드래프트는 경고만, 버리기는 열려 있다
            assert "expired — a person has to clear it" in rows[0]["text"], rows[0]
            assert "expired" in rows[0]["cls"], rows[0]
            assert c.eval(_q('#store [data-version-discard="7"]', ".disabled")) is False
            assert "iOS 1.1.0 · Android 1.0.0" in rows[1]["text"], rows[1]
            assert "live" in rows[1]["text"], rows[1]
            # 행 넷도 심사 패널도 목록에는 없다
            assert c.eval("document.querySelectorAll('#store details.srow').length") == 0
            assert c.eval(_q("#review-panel")) is None
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            body = c.eval("document.body.innerText")
            assert (
                "Nothing goes live on approval by itself. A release runs only when a person asks "
                "for it with the version, the build number and a time." in body
            ), body[:400]
            assert "Approval does not release" not in body
            assert "discarded after 24 hours" in body, body[:400]
            # 드라이버도 소개 자료도 안 불렀다(그 둘은 서버에서 명령을 돌린다)
            called = c.eval("window.rcmStoreCalls.map(x => x[0])")
            assert "versions" in called, called
            # AC-C8 — «버리기» 는 확인을 한 번 묻고, 지운 뒤 목록에서 사라진다
            c.eval(_q('#store [data-version-discard="7"]', ".click()"))
            _wait(c, "document.getElementById('version-discard-dialog').open === true")
            assert "1.0.2" in c.eval(
                _q("#version-discard-dialog [data-discard-body]", ".textContent")
            )
            assert c.eval("window.rcmStoreCalls.some(x => x[0] === 'versionDiscard')") is False
            c.eval(_q("#version-discard-dialog [data-discard-go]", ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'versionDiscard')")
            _wait(c, "document.getElementById('version-discard-dialog').open === false")
            _wait(c, "document.querySelectorAll('#store .vrow.draft').length === 0")
            assert c.eval(_q("#store [data-no-drafts]")) is not None
            # 폰 폭에서도 가로 스크롤이 없다
            c.viewport(390, mobile=True)
            assert c.eval("document.documentElement.scrollWidth") <= 390
            c.viewport(1240)
            # E24 — 열린 드래프트 40개 + 지난 것 20개가 한 요청으로 그려진다
            c.eval(
                "(() => { const rows = []; for (let i = 1; i <= 40; i++) "
                "rows.push(window.rcmDraftRow(i, '2.0.' + i, null, 'editing')); "
                "const hist = []; for (let i = 0; i < 20; i++) hist.push({ id: 200 + i, "
                "ios: '1.0.' + i, android: null, submitted_at: null, review_job_id: null }); "
                "window.rcmVersions = Object.assign({}, window.rcmVersions, "
                "{ drafts: rows, history: hist }); return true; })()"
            )
            before = c.eval("window.rcmStoreCalls.filter(x => x[0] === 'versions').length")
            c.eval(_q("#store [data-store-refresh]", ".click()"))
            _wait(
                c,
                "window.rcmStoreCalls.filter(x => x[0] === 'versions').length === "
                + str(before + 1),
            )
            _wait(c, "document.querySelectorAll('#store .vrow.draft').length === 40")
            assert c.eval("document.querySelectorAll('#store .vrow.old').length") == 20
            # 상태 화면에는 지금의 행 넷이 그대로 있고, 목록으로 돌아오는 길이 있다
            c.eval(_q("#store .vstrip", ".click()"))
            _wait(c, "location.hash === '#/store/app/status'")
            _wait(c, "document.querySelectorAll('#store details.srow[data-row]').length >= 4")
            names = c.eval(
                "[...document.querySelectorAll("
                "'#store details.srow[data-row]:not(.review)')].map(d => d.dataset.row)"
            )
            assert names == ["setup", "source", "build", "store"], names
            assert c.eval(_q("#store [data-version-back]", ".getAttribute('href')")) == (
                "#/store/app"
            )
            assert c.page_errors() == []
    finally:
        srv.close()


@pytest.mark.slow
def test_new_version_dialog_hints_one_platform_duplicate_and_creating(tmp_path):
    """AC-C3 · AC-C4 · E2 · E3 — «+ 새 버전 만들기» 는 대화상자 하나다: 힌트 `1.1.1` · `1.0.1` 이
    채워져 있고, 꼴이 틀리면 «만들기» 가 닫힌 채 이유를 말하고, 라이브보다 작아도 닫힌다.
    Android 체크를 끄면 본문에 `android_version` 이 없다. 플랜이 한 스토어만 알면 칸도 하나다(E2).
    같은 이름이 이미 있으면 409 `version_exists` 를 그 드래프트를 여는 링크와 함께 보인다(E3).
    만들면 202 → `#/store/app/v/<id>` 로 가고 «만드는 중 · 작업 #n» 을 보이다가, 서버가 `editing`
    을 주면 5초 폴링이 스스로 멈춘다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-newversion", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            c.open(
                base + "&admin=1#/store/app",
                ready_js=_q("#store [data-version-new]") + " !== null",
            )
            c.eval(_q("#store [data-version-new]", ".click()"))
            _wait(c, "document.getElementById('version-dialog').open === true")
            # AC-C3 — 두 칸이 힌트로 채워져 있다
            assert c.eval(_q("#version-dialog [data-version-name='ios']", ".value")) == "1.1.1"
            assert c.eval(_q("#version-dialog [data-version-name='android']", ".value")) == "1.0.1"
            assert c.eval(_q(VERSION_GO, ".disabled")) is False
            fields = c.eval(
                "[...document.querySelectorAll('#version-dialog [data-version-field]')]"
                ".map(d => d.dataset.versionField)"
            )
            assert fields == ["ios", "android"], fields
            hint = c.eval(_q("#version-dialog [data-version-field='ios'] .sub", ".textContent"))
            assert "1.1.0" in hint, hint
            # 꼴이 틀리면 닫힌 채 이유 · 라이브보다 작아도 닫힌다
            _type_version(c, "ios", "1.1")
            _wait(c, _q(VERSION_GO, ".disabled") + " === true")
            state = _q("#version-dialog [data-version-state='ios']", ".textContent")
            assert "major.minor.patch" in c.eval(state), c.eval(state)
            _type_version(c, "ios", "1.0.9")
            _wait(c, _q(VERSION_GO, ".disabled") + " === true")
            assert "greater than the live 1.1.0" in c.eval(state), c.eval(state)
            _type_version(c, "ios", "")
            assert c.eval(_q(VERSION_GO, ".disabled")) is True
            _type_version(c, "ios", "1.1.1")
            _wait(c, _q(VERSION_GO, ".disabled") + " === false")
            # Android 체크를 끄면 그 스토어는 본문에서 빠진다
            _check_version(c, "android", False)
            assert c.eval(_q("#version-dialog [data-version-name='android']", ".disabled")) is True
            # E3 — 같은 이름이 이미 있으면 409 와 «열기» 링크
            c.eval("window.rcmVersionExists = true")
            c.eval(_q(VERSION_GO, ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'versionCreate')")
            sent = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "versionCreate"]
            assert sent == [["versionCreate", {"ios_version": "1.1.1"}]], sent
            _wait(c, _q("#version-dialog [data-version-exists-open]") + " !== null")
            status = c.eval(_q("#version-dialog [data-version-status]", ".textContent"))
            assert "draft #4 already has that name" in status, status
            link = c.eval(_q("#version-dialog [data-version-exists-open]", ".getAttribute('href')"))
            assert link == "#/store/app/v/4", link
            assert c.eval("document.getElementById('version-dialog').open") is True
            # AC-C4 — 통과하면 202 뒤 버전 주소로 가고 «만드는 중» 이 보인다
            c.eval("window.rcmVersionExists = false")
            _check_version(c, "android", True)
            _type_version(c, "android", "1.0.1")
            _wait(c, _q(VERSION_GO, ".disabled") + " === false")
            c.eval(_q(VERSION_GO, ".click()"))
            _wait(c, "location.hash === '#/store/app/v/9'")
            _wait(c, _q("#store [data-version-creating]") + " !== null")
            creating = c.eval(_q("#store [data-version-creating]", ".textContent"))
            assert creating == "creating · job #700", creating
            body = c.eval("document.body.innerText")
            assert "iOS 1.1.1 · Android 1.0.1" in body, body[:400]
            sent = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "versionCreate"]
            assert sent[-1] == [
                "versionCreate",
                {"ios_version": "1.1.1", "android_version": "1.0.1"},
            ], sent
            # 5초 폴링은 상세 **하나만** 부른다. «만드는 중» 이 끝나도 계속 돈다 — 회차 상태와
            # 다른 브라우저의 편집이 이 폴링으로만 오기 때문이다(C2 · E8). 소개 자료는 프리필
            # 폴백을 위해 들어올 때 한 번뿐이고 폴링하지 않는다(워크플랜 §15).
            _wait(c, "window.rcmStoreCalls.filter(x => x[0] === 'version').length >= 1")
            c.eval(
                "(() => { window.rcmVersions = Object.assign({}, window.rcmVersions, "
                "{ drafts: [window.rcmDraftRow(9, '1.1.1', '1.0.1', 'editing')] }); "
                "return true; })()"
            )
            _wait(c, _q("#store [data-version-creating]") + " === null", timeout=12.0)
            polls = c.eval("window.rcmStoreCalls.filter(x => x[0] === 'version').length")
            listings = c.eval("window.rcmListingCalls")
            assert listings == 1, "소개 자료는 버전 페이지에서 한 번만 부른다"
            assert c.eval("document.body.innerText").find("editing") >= 0
            time.sleep(6.0)
            assert c.eval("window.rcmStoreCalls.filter(x => x[0] === 'version').length") > polls, (
                "버전 페이지가 열려 있는 동안 상세는 계속 폴링한다"
            )
            assert c.eval("window.rcmListingCalls") == listings, "소개 자료는 폴링하지 않는다"
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 목록으로 돌아가는 길
            c.eval(_q("#store [data-version-back]", ".click()"))
            _wait(c, "location.hash === '#/store/app'")
            assert c.page_errors() == []
    finally:
        srv.close()


def test_a_version_url_behind_a_closed_gate_goes_to_settings_and_comes_back(tmp_path):
    """E22 — 관문을 지나지 않은 저장소의 `#/store/app/v/7` 로 바로 들어오면 설정 화면으로 보내고,
    가려던 주소를 적어 둔다. 비밀이 다 차서 «Enter Store» 를 누르면 그 주소로 돌아간다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-gate-return", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.eval("true")
            # 관문이 닫힌 저장소로 스텁을 바꾼다
            c.call(
                "Page.addScriptToEvaluateOnNewDocument",
                {
                    "source": "(() => { const gate = { required: 3, present: 1, verified: 1, "
                    "complete: false, missing: ['GH_TOKEN'] }; const ok = (b) => "
                    "Promise.resolve({ ok: true, status: 200, body: b }); "
                    "window.rcmGateOpen = false; Object.assign(window.rcmStoreApi, { "
                    "repos: () => ok({ repos: [{ name: 'app', release: true }] }), "
                    "repo: () => ok(Object.assign({}, window.rcmRepoDoc, { setup: "
                    "window.rcmGateOpen ? { required: 3, present: 3, verified: 3, "
                    "complete: true, missing: [] } : gate })) }); })();"
                },
            )
            c.open(
                base + "#/store/app/v/7",
                ready_js=_q("#store [data-gate]") + " !== null",
            )
            assert c.eval(_q("#store [data-gate-return]", ".getAttribute('data-gate-return')")) == (
                "#/store/app/v/7"
            )
            assert c.eval("location.hash") == "#/store/app/v/7", "주소는 그대로 둔다"
            assert c.eval(_q("#store [data-enter-store]", ".disabled")) is True
            # 비밀이 다 차면(관문이 열리면) 가려던 주소로 돌아간다 —
            # 토큰을 넣으면 곧바로 다시 싣는다
            c.eval("window.rcmGateOpen = true")
            c.eval("document.getElementById('tok-btn').click()")
            _wait(c, "document.getElementById('tok-dialog').open === true")
            c.eval(
                "(() => { const i = document.getElementById('tok-input'); i.value = "
                + json.dumps(srv.tokens["admin"])
                + "; i.form.dispatchEvent(new Event('submit', { bubbles: true, "
                "cancelable: true })); return true; })()"
            )
            _wait(c, "document.querySelector('#store [data-gate]') === null", timeout=20.0)
            assert c.eval("location.hash") == "#/store/app/v/7"
            _wait(c, _q("#store [data-version-kv]") + " !== null")
            body = c.eval("document.body.innerText")
            assert "1.0.2" in body, body[:400]
            assert c.page_errors() == []
    finally:
        srv.close()


# ── W3 버전 페이지 본문 — 편집 칸 (워크플랜 §3.2 · AC-C5~C10 · E7~E10) ──────────

FIELD_JS = """
((name) => {
  const el = document.querySelector('#store [data-field="' + name + '"]');
  if (!el) return null;
  const box = el.querySelector('[data-listing-field]');
  const cnt = el.querySelector('.counter');
  return { value: box ? box.value : null, tag: box ? box.tagName : null,
           readOnly: box ? box.readOnly : null, source: el.getAttribute('data-source'),
           changed: el.hasAttribute('data-changed'),
           chips: [...el.querySelectorAll('.fchips .chip')].map((x) => x.textContent),
           counter: cnt ? cnt.textContent : null, tone: cnt ? cnt.className : null,
           srcText: el.querySelector('[data-field-source]').textContent,
           revertOff: el.querySelector('[data-field-revert]').disabled };
})
"""


def _field(c: Chrome, name: str) -> dict[str, Any]:
    return c.eval(f"({FIELD_JS})({json.dumps(name)})")


def _type_listing(c: Chrome, name: str, value: str) -> None:
    c.eval(
        "(() => { const i = document.querySelector('#store [data-listing-field="
        + json.dumps(name)
        + "]'); i.value = "
        + json.dumps(value)
        + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def _saves(c: Chrome) -> list[Any]:
    return [x[1] for x in c.eval("window.rcmStoreCalls") if x[0] == "versionListing"]


def _badge(c: Chrome) -> str:
    return c.eval(_q("#store [data-save-state] .txt", ".textContent"))


def _open_version_page(c: Chrome, base: str, srv, *, admin: bool = True) -> None:
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
    c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
    tok = json.dumps(srv.tokens["admin" if admin else "alice"])
    c.eval(f"localStorage.setItem('rcm.token', {tok})")
    c.open(
        base + ("&admin=1" if admin else "") + "#/store/app/v/7",
        ready_js=_q("#store [data-version-edit]") + " !== null",
    )


def test_version_page_prefills_every_field_and_autosaves_only_the_key_that_changed(tmp_path):
    """AC-C5 · AC-C6 · AC-C9 · E9 · E10 — `#/store/app/v/7` 은 이전 버전 문안이 채워진 편집 칸
    두 절이다: 절마다 심사 패널과 같은 그룹 차례, 칸마다 값 · 출처 · 글자 수. 프리필이 모르는
    칸은 «파일에서»(소개 자료) 값이고 아무 데도 없으면 빈 칸이다(AC-C5). 칸을 고치면 800 ms 뒤
    `PUT …/listing` 이 **그 키만** 싣고(AC-C6) «자동 저장» 배지와 «바뀜» 칩이 뜬다. «되돌리기» 는
    이전 값으로 돌려놓고, 그러면 바뀐 것이 없다(E10). 상한을 넘겨도 저장은 되고 카운터만
    빨갛다(E9). 폰 폭 390 에서 두 절이 세로로 쌓이고 가로 스크롤이 없다(AC-C9)."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-vpage", window="1240,900") as c:
            _open_version_page(c, base, srv)
            # 절 둘 · 그룹 차례는 심사 패널과 같다(항목 15)
            groups = c.eval(
                "(() => { const sec = (p) => document.querySelector("
                "'#store [data-version-edit] .ssec[data-platform=\"' + p + '\"]'); "
                "const g = (p) => [...sec(p).querySelectorAll('.grp')].map(x => x.dataset.group); "
                "return { ios: g('ios'), android: g('android') }; })()"
            )
            assert groups["ios"] == [
                "screenshots",
                "version_info",
                "whats_new",
                "build",
                "review_info",
            ], groups
            assert groups["android"] == [
                "graphics",
                "store_listing",
                "release_notes",
                "release",
                "app_content",
            ], groups
            # AC-C5 — 값 · 출처 · 카운터
            sub = _field(c, "ios.subtitle")
            assert sub["value"] == "Daily notes", sub
            assert sub["counter"] == "11/30" and "ok" in sub["tone"], sub
            assert sub["source"] == "prefill" and sub["changed"] is False, sub
            assert sub["srcText"] == "same as the previous version", sub
            assert sub["revertOff"] is True, "고친 적 없는 칸은 되돌릴 것도 없다"
            promo = _field(c, "ios.promotional_text")
            assert promo["value"] == "Short daily notes", promo
            assert promo["source"] == "file" and promo["srcText"] == "from the file", promo
            empty = _field(c, "ios.marketing_url")
            assert empty["value"] == "" and empty["source"] == "empty", empty
            assert _field(c, "android.whats_new")["value"] == "Bug fixes.", "두 스토어 다 채운다"
            assert _field(c, "ios.description")["tag"] == "TEXTAREA", "긴 글은 여러 줄 칸이다"
            assert _field(c, "ios.subtitle")["tag"] == "INPUT"
            head = c.eval(_q("#store [data-edit-head]", ".textContent"))
            assert "Prefilled with the previous version" in head, head
            assert c.eval(_q("#store [data-prefill-source]", ".textContent")) == (
                "prefilled from asc_live:1.0.1 · play_listing"
            )
            # 스크린샷은 보기만 — 칩은 **잰 것만** 말한다(§17-16): 프리필에 파일 목록이 없어도
            # 뜨던 «이전 버전과 같음» 은 재지 않고 같다고 말하는 문장이었다
            assert c.eval(_q('#store [data-shots-mark="same"]', ".textContent")) == (
                "rcm does not touch screenshots"
            )
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # AC-C6 — 한 칸을 고치면 800 ms 뒤 그 키만 나간다
            assert _saves(c) == []
            _type_listing(c, "ios.keywords", "journal,mood,tarot")
            time.sleep(0.4)
            assert _saves(c) == [], "디바운스가 끝나기 전에는 안 보낸다"
            _wait(c, "window.rcmStoreCalls.filter(x => x[0] === 'versionListing').length === 1")
            assert _saves(c) == [{"ios": {"keywords": "journal,mood,tarot"}}], _saves(c)
            _wait(c, _q('#store [data-save-state="saved"]') + " !== null")
            assert _badge(c).startswith("autosaved"), _badge(c)
            kw = _field(c, "ios.keywords")
            assert kw["changed"] is True and kw["chips"] == ["changed"], kw
            assert kw["source"] == "edited" and kw["srcText"] == "your edit", kw
            assert _field(c, "ios.subtitle")["changed"] is False, "남의 칸은 그대로다"
            assert "1 field differs" in c.eval(_q("#store [data-edit-head]", ".textContent"))
            # E10 — «되돌리기» 는 이전 값으로 돌려놓고 바뀐 것이 없어진다
            c.eval(_q('#store [data-field-revert="ios.keywords"]', ".click()"))
            _wait(c, "window.rcmStoreCalls.filter(x => x[0] === 'versionListing').length === 2")
            assert _saves(c)[-1] == {"ios": {"keywords": "journal,mood,notes"}}, _saves(c)
            _wait(c, _q('#store [data-field="ios.keywords"][data-changed]') + " === null")
            kw = _field(c, "ios.keywords")
            assert kw["value"] == "journal,mood,notes" and kw["source"] == "prefill", kw
            assert kw["chips"] == [] and kw["revertOff"] is True, kw
            assert c.eval("window.rcmEdited.ios.keywords") == "journal,mood,notes"
            # E9 — 상한을 넘겨도 저장은 되고 카운터만 빨갛다
            _type_listing(c, "ios.description", "x" * 4001)
            _wait(c, "window.rcmStoreCalls.filter(x => x[0] === 'versionListing').length === 3")
            desc = _field(c, "ios.description")
            assert desc["counter"] == "4001/4000" and "bad" in desc["tone"], desc
            assert len(_saves(c)[-1]["ios"]["description"]) == 4001, "잘라 보내지 않는다"
            _wait(c, _q('#store [data-save-state="saved"]') + " !== null")
            # 두 칸을 잇따라 고치면 한 번에 묶여 나간다 — 보낸 것은 그 둘뿐이다
            before = c.eval("window.rcmStoreCalls.filter(x => x[0] === 'versionListing').length")
            _type_listing(c, "ios.subtitle", "Daily notes+")
            _type_listing(c, "android.title", "Journal+")
            _wait(
                c,
                "window.rcmStoreCalls.filter(x => x[0] === 'versionListing').length === "
                + str(before + 1),
            )
            assert _saves(c)[-1] == {
                "ios": {"subtitle": "Daily notes+"},
                "android": {"title": "Journal+"},
            }, _saves(c)
            # AC-C9 — 폰 폭에서 두 절이 세로로 쌓이고 가로 스크롤이 없다
            c.viewport(390, mobile=True)
            time.sleep(0.2)
            box = c.eval(
                "(() => { const r = (p) => document.querySelector("
                "'#store .ssec[data-platform=\"' + p + '\"]').getBoundingClientRect(); "
                "return { ios: r('ios').top, android: r('android').top, "
                "wide: document.documentElement.scrollWidth }; })()"
            )
            assert box["wide"] <= 390, box
            assert box["android"] > box["ios"], box
            c.viewport(1240)
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []
    finally:
        srv.close()


def test_version_page_is_read_only_without_an_admin_token_and_for_a_closed_row(tmp_path):
    """AC-C7 — admin 토큰이 없으면 칸은 읽기 전용이고 이유가 한 문장 있다. 쳐도 아무것도 안
    보낸다. 제출된 행(닫힌 행)도 읽기 전용이다 — 서버가 409 `version_closed` 를 낸다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-vpage-ro", window="1240,900") as c:
            _open_version_page(c, base, srv, admin=False)
            why = c.eval(_q('#store [data-version-readonly="admin"]', ".textContent"))
            assert "admin token" in why, why
            sub = _field(c, "ios.subtitle")
            assert sub["value"] == "Daily notes" and sub["readOnly"] is True, sub
            assert sub["revertOff"] is True, sub
            _type_listing(c, "ios.subtitle", "not allowed")
            time.sleep(1.2)
            assert _saves(c) == [], "읽기 전용 화면은 아무것도 보내지 않는다"
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 닫힌 행 — admin 이어도 못 고친다. 새로 열리는 문서에 스텁을 한 겹 더 씌운다
            # (RELEASE_STUB_JS 는 이동할 때마다 다시 도니 `c.eval` 로 바꾼 값은 남지 않는다).
            c.call(
                "Page.addScriptToEvaluateOnNewDocument",
                {
                    "source": "(() => { window.rcmVersions = Object.assign({}, "
                    "window.rcmVersions, { drafts: [window.rcmDraftRow(7, '1.0.2', '1.0.2', "
                    "'submitted')] }); })();"
                },
            )
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            c.open(
                base + "&admin=1#/store/app/v/7",
                ready_js=_q("#store [data-version-edit]") + " !== null",
            )
            closed = c.eval(_q('#store [data-version-readonly="closed"]', ".textContent"))
            assert "submitted" in closed, closed
            assert _field(c, "ios.subtitle")["readOnly"] is True
            assert c.page_errors() == []
    finally:
        srv.close()


def test_version_page_keeps_typed_text_when_the_token_goes_and_flags_another_browser(tmp_path):
    """E7 · E8 — 편집 중에 토큰이 사라지면(401) 저장 실패 배지가 뜨고 **친 글은 화면에 남고**
    «다시 저장» 이 같은 몸통을 다시 보낸다(E7). 다른 브라우저가 같은 드래프트를 고치면 5초
    폴링이 그것을 «다른 곳에서 바뀜» 으로 표시하고, 내가 치던 글을 조용히 덮지 않는다(E8)."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-vpage-conflict", window="1240,900") as c:
            _open_version_page(c, base, srv)
            # E8 — 다른 브라우저가 두 칸을 고쳤다: 내가 치던 칸과 손 안 댄 칸
            _type_listing(c, "ios.subtitle", "Mine wins")
            _wait(c, "window.rcmStoreCalls.filter(x => x[0] === 'versionListing').length === 1")
            c.eval(
                "(() => { window.rcmEdited = { ios: { subtitle: 'Theirs', "
                "description: 'Rewritten elsewhere.' } }; return true; })()"
            )
            _wait(
                c,
                _q('#store [data-field="ios.subtitle"] [data-field-remote]') + " !== null",
                timeout=12.0,
            )
            mine = _field(c, "ios.subtitle")
            assert mine["value"] == "Mine wins", "폴링이 내가 친 글을 덮지 않는다"
            assert mine["chips"] == ["changed", "changed elsewhere"], mine
            other = _field(c, "ios.description")
            assert other["value"] == "Rewritten elsewhere.", "손 안 댄 칸은 새 값을 받는다"
            assert "changed elsewhere" in other["chips"], other
            warn = c.eval(_q("#store [data-version-remote]", ".textContent"))
            assert "2 fields were changed in another browser" in warn, warn
            # E7 — 토큰이 사라진다: 저장은 실패하고 친 글은 남고 다시 보낼 길이 있다
            c.eval("window.rcmListingRefuse = 401")
            _type_listing(c, "ios.keywords", "journal,mood,tarot")
            _wait(c, _q('#store [data-save-state="failed"]') + " !== null")
            assert _badge(c).startswith("could not save"), _badge(c)
            assert _field(c, "ios.keywords")["value"] == "journal,mood,tarot", "친 글은 남는다"
            assert c.eval(_q("#store [data-listing-retry]")) is not None, "다시 보낼 길이 있다"
            sent = len(_saves(c))
            c.eval("window.rcmListingRefuse = null")
            c.eval(_q("#store [data-listing-retry]", ".click()"))
            _wait(
                c,
                "window.rcmStoreCalls.filter(x => x[0] === 'versionListing').length === "
                + str(sent + 1),
            )
            assert _saves(c)[-1] == {"ios": {"keywords": "journal,mood,tarot"}}, _saves(c)
            _wait(c, _q('#store [data-save-state="saved"]') + " !== null")
            assert _field(c, "ios.keywords")["value"] == "journal,mood,tarot"
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 바텀시트 — 진행 · 남은 것 · 심사 제출 (워크플랜 §4 · AC-D1~D10 · R8~R12) ──────────────
#
# RELEASE_STUB_JS 위에 덧씌운다: 버전 상세가 실어 주는 `release` 보기(§15) · 드라이버 보기 ·
# 프로파일의 드라이버 선언. 테스트는 `window.rcmRelease` · `window.rcmDriverDoc` 을 바꿔
# 형편을 옮긴다 — 다음 5초 폴링이 그 값을 가져온다.
SHEET_STUB_JS = r"""
(() => {
  const ago = (s) => new Date(Date.now() - s * 1000).toISOString();
  const planDoc = { schema: 1, build_name: "1.0.2", n: 181, store: { asc_live: "1.0.1" },
                    blockers: [], warnings: [] };
  const reviewPlanDoc = { schema: 2, build_name: "1.0.2", n: 181, plan_verdict: "ok",
                          ios: "ready", android: "ready",
                          observed: { ios: "PREPARE_FOR_SUBMISSION", auto_release: false } };
  window.rcmRelease = {
    plan: { job_id: 641, state: "succeeded", build_name: "1.0.2", age_seconds: 240,
            stale: false, doc: planDoc },
    review: { plan: { job_id: 651, state: "succeeded", age_seconds: 240, stale: false,
                      doc: reviewPlanDoc }, result: null },
    upload: { job_id: 650, state: "succeeded", finished_at: ago(3000),
              doc: { schema: 1, n: 181, status: "success", platforms: ["ios", "android"],
                     tag: "prod/1.0.2-181" } },
    jobs: [{ id: 641, preset: "release-plan", role: "plan", state: "succeeded",
             started_at: ago(4000), finished_at: ago(3800), artifacts: [] },
           { id: 650, preset: "release-upload", role: "upload", state: "succeeded",
             started_at: ago(3400), finished_at: ago(3000), artifacts: [] }] };
  window.rcmDriverDoc = null;          // null = 프로파일에 드라이버가 없다(하위 프로세스 0)
  // 깨끗한 드래프트 하나 — 목록 스텁의 만료된 행 대신 쓴다
  window.rcmVersions = Object.assign({}, window.rcmVersions, {
    drafts: [window.rcmDraftRow(7, "1.0.2", "1.0.2", "editing",
      { changed: 0, last_edit_at: ago(300), upload_job_id: 650 })] });
  const baseRepo = window.rcmStoreApi.repo, baseVersion = window.rcmStoreApi.version;
  window.rcmStoreApi.repo = (name) => baseRepo(name).then((r) => {
    const doc = JSON.parse(JSON.stringify(r.body));
    doc.profile.driver = window.rcmDriverDoc ? ["scripts/release/driver.sh"] : null;
    // 이 스텁의 프로젝트는 빌드 번호를 스토어에서 받는다 — «직접 입력» 은 E21 에서 켠다
    doc.profile.build_number_policy = "auto";
    return { ok: r.ok, status: r.status, body: doc };
  });
  window.rcmStoreApi.driver = (name) => {
    window.rcmStoreCalls.push(["driver"]);
    return Promise.resolve({ ok: true, status: 200,
      body: window.rcmDriverDoc || { configured: false } });
  };
  window.rcmStoreApi.version = (name, id) => baseVersion(name, id).then((r) => {
    if (!r.ok) return r;
    r.body.release = Object.assign({ build_name: r.body.build_name }, window.rcmRelease);
    return r;
  });
})();
"""

SHEET_HEAD_JS = """
(() => {
  const s = document.getElementById('release-sheet');
  if (!s) return null;
  const btn = s.querySelector('[data-sheet-submit]');
  return { tone: s.getAttribute('data-tone'), open: s.getAttribute('data-open'),
           ver: s.querySelector('[data-sheet-ver]').textContent.replace(/\\s+/g, ' ').trim(),
           pill: s.querySelector('[data-sheet-pill]').textContent.trim(),
           status: s.querySelector('[data-sheet-status]').textContent.trim(),
           mini: s.querySelector('[data-sheet-mini]').hidden === false,
           pct: s.querySelector('[data-sheet-pct]').textContent.trim(),
           submit: btn ? btn.disabled : null,
           bodyHidden: s.querySelector('[data-sheet-body]').hidden };
})()
"""
SHEET_LEFT_JS = """
[...document.querySelectorAll('#release-sheet [data-sheet-left] .ml')].map((b) => [
  b.getAttribute('data-sheet-fix'), b.className.replace('ml ', ''),
  b.textContent.replace(/\\s+/g, ' ').trim(), b.getAttribute('data-fix-anchor'),
  b.getAttribute('data-fix-route')])
"""
SHEET_STAGES_JS = """
[...document.querySelectorAll('#release-sheet [data-sheet-stages] .chip-st')]
  .map((c) => [c.getAttribute('data-stage'), c.className.replace('chip-st ', '')])
"""
SHEET_SUBMIT = "#release-sheet [data-sheet-submit]"
SHEET_TOGGLE = "#release-sheet [data-sheet-toggle]"
# E23 · §17-3 — 페이지 맨 아래까지 스크롤한 뒤에도 시트 **머리**(버전 · 한 줄 · 접기)가 화면
# 안에 통째로 있는가. sticky 의 담는 상자가 여백만큼 짧으면 여기서 머리가 위로 밀려 나간다.
SHEET_HEAD_VISIBLE_JS = """
(() => {
  window.scrollTo(0, document.documentElement.scrollHeight);
  const h = document.querySelector('#release-sheet .sh-head').getBoundingClientRect();
  return h.top >= 0 && h.bottom <= window.innerHeight + 1;
})()
"""


def _open_sheet(c: Chrome, base: str, srv, *, extra: str = "") -> None:
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": SHEET_STUB_JS})
    c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
    c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
    c.open(base + "&admin=1" + extra + "#/store/app/v/7", ready_js=_q(SHEET) + " !== null")


def _sheet(c: Chrome) -> dict[str, Any]:
    return c.eval(SHEET_HEAD_JS)


def test_version_page_sheet_carries_progress_what_is_left_and_the_submit(tmp_path):
    """AC-D2 · AC-D3 · AC-D6 · AC-D7 · AC-D9 · AC-D10 · E9 — 버전 페이지의 **마지막 자식**이
    sticky 바텀시트다. 접힘 머리는 버전 · 한 줄 · 제출 버튼 · 펼치기뿐이고, 펼치면 막대 ·
    단계 칩 · 근거 · 두 열(남은 것 / 이전 버전과 달라진 것) · 제출 조건 · 보내는 것 ·
    고정 문장이다. 접힘/펼침은 새로고침 뒤에도 남는다(localStorage). 남은 것 한 줄을 누르면
    그것을 고치는 칸으로 스크롤하고 포커스를 준다. 출시 버튼은 어떤 상태에도 없다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-sheet", window="1240,900") as c:
            _open_sheet(c, base, srv)
            # 본문의 마지막 자식이고 화면 아래에 붙어 있다(§4.2)
            assert (
                c.eval("document.querySelector('[data-store-body]').lastElementChild.id")
                == "release-sheet"
            )
            assert c.eval(
                "getComputedStyle(document.getElementById('release-sheet')).position"
            ) == ("sticky")
            # §14-1 · §15 — 프로파일에 드라이버가 없으면 그 라우트는 **한 번도** 부르지 않는다
            # (그 라우트는 빌드 머신에서 `--status` 를 돌린다). 상세 폴링 하나뿐이다.
            assert [x for x in c.eval("window.rcmStoreCalls") if x[0] == "driver"] == []
            head = _sheet(c)
            assert head["tone"] == "ok" and head["pill"] == "ready to submit", head
            assert "1.0.2" in head["ver"], head
            assert head["status"].startswith("ready to submit · review plan"), head
            assert "build 181" in head["status"], head
            assert head["submit"] is True, "관리형 게시를 체크하기 전에는 닫혀 있다"
            assert head["mini"] is False, "도는 것이 없으면 접힌 줄에 막대가 없다"
            # 펼침 — 막대 · 단계 칩 · 근거 · 두 열 · 제출 조건
            assert head["bodyHidden"] is False, "처음에는 펼쳐져 있다"
            assert c.eval(_q("#release-sheet .sh-body .pbar.wide")) is not None
            # 드라이버가 없는 저장소에서는 이번 회차의 작업이 곧 단계다(E25)
            stages = c.eval(SHEET_STAGES_JS)
            assert stages == [["#641", "done"], ["#650", "done"]], stages
            basis = c.eval(_q("#release-sheet [data-sheet-basis]", ".textContent"))
            assert "the build is up" in basis, basis
            body = c.eval("document.getElementById('release-sheet').innerText")
            assert "Left before review" in body and "Different from the previous" in body, body
            assert "Submit conditions" in body and "What is sent" in body, body
            assert "Nothing goes live on approval by itself." in body, body
            assert "Approval does not release" not in body
            sending = c.eval(_q("#release-sheet [data-sheet-sending]", ".textContent"))
            assert "build 181" in sending and "App Store + Google Play" in sending, sending
            assert "release notes + uploaded build" in sending, sending
            assert "the previous version's copy, unchanged" in sending, sending
            assert "undefined" not in body and "NaN" not in body
            assert c.eval("document.querySelectorAll('#release-sheet .checks .ck').length") == 5
            assert c.eval(_q("#release-sheet #sheet-n")) is not None
            # 남은 것 — 관리형 게시 하나
            left = c.eval(SHEET_LEFT_JS)
            assert [x[0] for x in left] == ["managed_unconfirmed"], left
            assert left[0][1] == "todo" and left[0][3] == "#sheet-managed", left
            # E9 · AC-D9 — 상한을 넘기면 그 칸이 «남은 것» 이고, 누르면 그 칸으로 간다
            _type_listing(c, "ios.keywords", "k" * 101)
            _wait(c, "JSON.parse(JSON.stringify(" + SHEET_LEFT_JS + ")).length === 2")
            left = c.eval(SHEET_LEFT_JS)
            assert left[1][0] == "listing_bad" and left[1][3] == "#f-ios-keywords", left
            assert "101/100" in left[1][2], left
            assert c.eval(_q(SHEET_SUBMIT, ".disabled")) is True
            c.eval(
                "document.querySelector('#release-sheet [data-sheet-fix=\"listing_bad\"]').click()"
            )
            assert c.eval("document.activeElement.id") == "f-ios-keywords"
            _type_listing(c, "ios.keywords", "journal,mood")
            _wait(c, "JSON.parse(JSON.stringify(" + SHEET_LEFT_JS + ")).length === 1")
            # AC-D7 — 접으면 본문이 사라지고, 새로고침 뒤에도 접혀 있다
            c.eval(_q(SHEET_TOGGLE, ".click()"))
            assert _sheet(c)["bodyHidden"] is True
            assert c.eval(_q(SHEET_TOGGLE, ".textContent")) == "Expand"
            assert c.eval("localStorage.getItem('rcm.sheet.app')") == "0"
            c.open(base + "&admin=1&again=1#/store/app/v/7", ready_js=_q(SHEET) + " !== null")
            assert _sheet(c)["bodyHidden"] is True, "접은 채로 돌아온다"
            c.eval(_q(SHEET_TOGGLE, ".click()"))
            assert _sheet(c)["bodyHidden"] is False
            # AC-D6 — 최상단 큰 막대는 없고, 시트는 버전 페이지에만 있다(R10)
            assert c.eval(_q("#store [data-release-bar]")) is None
            c.open(
                base + "&admin=1#/store/app", ready_js=_q("#store [data-version-new]") + " !== null"
            )
            assert c.eval(_q(SHEET)) is None, "목록 화면에는 시트가 없다"
            c.open(
                base + "&admin=1#/store/app/status",
                ready_js=_q("#review-panel") + " !== null",
            )
            assert c.eval(_q(SHEET)) is None, "상태 화면에도 없다"
            assert c.eval(_q("#review-panel [data-sheet-submit]")) is None
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []
    finally:
        srv.close()


@pytest.mark.slow
def test_version_page_sheet_opens_the_submit_only_after_every_condition(tmp_path):
    """AC-D1 · AC-D5 · AC-D10 · E11 · E17 · E18 · E19 · E20 · E21 — 제출은 관리형 게시를
    체크한 뒤에만 열리고, 보내는 본문에 `version_id` 와 이 버전의 이름과 `confirm_build_number`
    가 들어간다. Play 를 끄면 관리형 게시 줄이 사라지고(E18), 직접 입력한 빌드 번호가 틀리면
    닫힌다(E21). 플랜이 낡으면(E17) · 업로드가 lost 면(E20) · 출시 방식이 unsafe 면(E19)
    닫힌 채 그 이유가 한 줄로 나온다. 서버가 `listing_json_unsupported` 로 거절하면 그 코드가
    남은 것에 남아 «스킬을 다시 돌려라» 고 말한다(E11)."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-sheet-submit", window="1240,900") as c:
            _open_sheet(c, base, srv)
            disabled = _q(SHEET_SUBMIT, ".disabled")
            assert c.eval(disabled) is True
            assert "managed-publishing" in _submit_reason(c), _submit_reason(c)
            assert c.eval(_q(MANAGED, ".checked")) is False, "never pre-ticked"
            # E18 — Play 를 끄면 관리형 게시 줄이 사라지고 열린다
            c.eval(_q(ANDROID, ".click()"))
            assert [x[0] for x in c.eval(SHEET_LEFT_JS)] == [], "Play 를 빼면 남은 것이 없다"
            assert c.eval(disabled) is False
            c.eval(_q(ANDROID, ".click()"))
            assert c.eval(disabled) is True
            # E21 — 직접 입력한 빌드 번호가 틀리면 닫힌다
            c.eval(_q('#release-sheet [data-n-mode="typed"]', ".click()"))
            _wait(c, "document.getElementById('sheet-n') !== null")
            _type_n(c, "180")
            assert c.eval(disabled) is True
            assert c.eval(_q("#release-sheet [data-n-state]", ".textContent")) == "≠ 181"
            left = [x[0] for x in c.eval(SHEET_LEFT_JS)]
            assert "n_mismatch" in left, left
            _type_n(c, "181")
            assert c.eval(_q("#release-sheet [data-n-state]", ".textContent")) == "= 181"
            c.eval(_q('#release-sheet [data-n-mode="auto"]', ".click()"))
            _wait(c, _q("#release-sheet [data-n-auto]") + " !== null")
            # AC-D5 — 관리형 게시 체크 → 열림 → 확인 대화상자 → 계약 그대로의 본문
            c.eval(_q(MANAGED, ".click()"))
            assert c.eval(disabled) is False, _submit_reason(c)
            assert _submit_reason(c) == ""
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            c.eval(_q(SHEET_SUBMIT, ".click()"))
            assert c.eval("document.getElementById('submit-dialog').open") is True
            dlg = c.eval("document.getElementById('submit-dialog').innerText")
            assert "cannot be undone" in dlg and "1.0.2" in dlg, dlg
            c.eval(_q("#submit-dialog [data-submit-go]", ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'review')")
            sent = [x for x in c.eval("window.rcmStoreCalls") if x[0] == "review"][-1][1]
            assert sent == {
                "version_id": 7,
                "build_name": "1.0.2",
                "ref": "main",
                "mode": "submit",
                "platform": "both",
                "confirm_build_number": "auto",
                "play_managed_publishing": "confirmed-on",
                "listing": "notes-only",
                "phased": "1",
            }, sent
            # 보낸 뒤 확인은 지워진다 — 한 번의 확인이 다음 제출로 넘어가지 않는다
            _wait(c, _q(MANAGED, ".checked") + " === false")
            assert c.eval(disabled) is True
            # E11 — 서버가 프리셋을 탓하면 그 코드가 남은 것에 남는다
            c.eval("window.rcmRefuse = 'listing_json_unsupported'")
            c.eval(_q(MANAGED, ".click()"))
            c.eval(_q(SHEET_SUBMIT, ".click()"))
            c.eval(_q("#submit-dialog [data-submit-go]", ".click()"))
            _wait(c, _q("#release-sheet [data-sheet-error]") + " !== null")
            err = c.eval(_q("#release-sheet [data-sheet-error]", ".textContent"))
            assert err == "server refused: listing_json_unsupported", err
            left = c.eval(SHEET_LEFT_JS)
            assert left[0][0] == "listing_unsupported", left
            assert "re-run the store-connect skill" in left[0][2], left
            assert c.eval(disabled) is True
            c.eval("window.rcmRefuse = null")
            # E17 — 플랜이 낡으면 닫히고 «플랜을 다시» 가 상태 화면을 가리킨다
            c.eval("window.rcmRelease.review.plan.stale = true")
            _wait(
                c,
                "JSON.parse(JSON.stringify("
                + SHEET_LEFT_JS
                + ")).some(x => x[0] === 'plan_stale')",
                timeout=12.0,
            )
            stale = [x for x in c.eval(SHEET_LEFT_JS) if x[0] == "plan_stale"][0]
            assert stale[4] == "#/store/app/status" and stale[3] == "[data-plan-review]", stale
            assert c.eval(disabled) is True
            c.eval("window.rcmRelease.review.plan.stale = false")
            # E20 — 업로드가 lost 면 색은 lost 이고 «다시 올리지 말라»
            c.eval("window.rcmRelease.upload = { job_id: 650, state: 'lost', doc: null }")
            _wait(c, _q(SHEET, ".getAttribute('data-tone')") + " === 'lost'", timeout=12.0)
            left = c.eval(SHEET_LEFT_JS)
            assert left[0][0] == "upload_lost" and "do not resubmit" in left[0][2], left
            assert c.eval(disabled) is True
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []

            # E19 — unsafe_release_type: 색 bad, 닫힘, 빨간 띠는 상태 화면에 그대로
            c.open(
                base + "&admin=1&unsafe=1#/store/app/v/7",
                ready_js=_q(SHEET) + " !== null",
            )
            c.eval(
                "(() => { window.rcmRelease.review.plan.doc.ios = 'unsafe_release_type'; "
                "return true; })()"
            )
            _wait(c, _q(SHEET, ".getAttribute('data-tone')") + " === 'bad'", timeout=12.0)
            left = [x[0] for x in c.eval(SHEET_LEFT_JS)]
            assert left[-1] == "unsafe", left
            assert c.eval(disabled) is True
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []
    finally:
        srv.close()


def test_version_page_sheet_shows_a_running_round_even_when_collapsed(tmp_path):
    """AC-D3 · AC-D4 · AC-D8 · E23 — 드라이버가 있는 저장소에서 단계 칩은 `V` 를 포함해 열
    칸이고, 회차가 도는 동안에는 **접힌 한 줄에도** 막대와 진행 정도가 보인다(R8). 목록으로
    돌아가면 그 드래프트 행이 «진행 중 · 회차 #7» 이라고 말한다(최상단 막대를 없앤 자리다).
    폰 폭 390 에서는 머리가 두 줄이 되고 가로 스크롤이 없으며, 펼친 시트 뒤로 본문이 가리지
    않는다(E23)."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-sheet-run", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": SHEET_STUB_JS})
            c.call(
                "Page.addScriptToEvaluateOnNewDocument",
                {
                    "source": """
(() => {
  const ago = (s) => new Date(Date.now() - s * 1000).toISOString();
  window.rcmDriverDoc = { configured: true, running: true, build_name: "1.0.2",
    started_at: ago(2280), started_by: "pcs", pid: 4242, exit_code: null, plan_n: 181,
    knows_version_stage: true, confirmed_n: 181, auto_n: false,
    log_tail: ["stage S0 branch", "plan: N = 181"],
    status: ["release 1.0.2: stage S5 scenario QA · job #643"] };
  window.rcmRelease.upload = null;
  window.rcmVersions = Object.assign({}, window.rcmVersions, {
    drafts: [window.rcmDraftRow(7, "1.0.2", "1.0.2", "running",
      { changed: 0, release_id: 7, last_edit_at: ago(300) })] });
})();
"""
                },
            )
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            c.open(base + "&admin=1#/store/app/v/7", ready_js=_q(SHEET) + " !== null")
            _wait(c, _q(SHEET, ".getAttribute('data-tone')") + " === 'running'", timeout=20.0)
            # AC-D3 — 단계 칩 열 개, V 가 먼저고 이미 끝났다
            # 드라이버를 선언한 저장소에서만 그 라우트를 부르고, 상세(5초)보다 드물게 부른다
            assert len([x for x in c.eval("window.rcmStoreCalls") if x[0] == "driver"]) >= 1
            stages = c.eval(SHEET_STAGES_JS)
            assert [s[0] for s in stages] == [
                "V",
                "S0",
                "S1",
                "S2",
                "S3",
                "S4",
                "S5",
                "S6",
                "S7",
                "S8",
            ], stages
            assert stages[0] == ["V", "done"], stages
            assert [s[1] for s in stages] == ["done"] * 6 + ["current"] + ["todo"] * 3, stages
            # AC-D4 · R8 — 접힌 한 줄에도 막대와 진행 정도가 보인다
            c.eval(_q(SHEET_TOGGLE, ".click()"))
            head = _sheet(c)
            assert head["bodyHidden"] is True
            assert head["tone"] == "running" and head["pill"] == "running", head
            assert "S5 scenario QA · stage 7 of 10" in head["status"], head
            assert "elapsed" in head["status"], head
            assert head["mini"] is True, "도는 동안에는 접힌 줄에도 막대가 있다(R8)"
            assert head["pct"] == "60%", head
            assert head["submit"] is True, "도는 중에는 제출이 닫힌다"
            left = c.eval(SHEET_LEFT_JS)
            assert left[0][0] == "build_missing" and left[0][1] == "run", left
            assert "running now (S5)" in left[0][2], left
            # 최상단 막대를 없앤 자리 — 목록의 드래프트 행이 도는 회차를 말한다
            c.open(
                base + "&admin=1#/store/app",
                ready_js=_q("#store [data-version-new]") + " !== null",
            )
            row = [r for r in c.eval(VERSION_ROWS_JS) if r["row"] == "7"][0]
            assert row["state"] == "running", row
            assert "running" in row["text"] and "release round #7" in row["text"], row
            # AC-D8 · E23 — 폰 폭: 머리 두 줄 · 가로 스크롤 없음 · 본문이 시트 뒤에 안 가린다
            c.open(base + "&admin=1#/store/app/v/7", ready_js=_q(SHEET) + " !== null")
            c.viewport(390, mobile=True)
            c.eval(_q(SHEET_TOGGLE, ".click()"))  # 펼친다
            _wait(c, _q("#release-sheet [data-sheet-body]", ".hidden") + " === false")
            assert c.eval("document.documentElement.scrollWidth") <= 390
            lines = c.eval(
                "(() => { const h = document.querySelector('#release-sheet .sh-head');"
                " const v = h.querySelector('.ver').getBoundingClientRect();"
                " const s = h.querySelector('.st').getBoundingClientRect();"
                " return s.top >= v.bottom - 1; })()"
            )
            assert lines is True, "390px 에서는 버전과 상태가 서로 다른 줄이다"
            # 비워 두는 여백은 시트의 **형제**(`.vmain`)가 든다 — 본문에 주면 그것이 곧
            # sticky 의 담는 상자라 시트가 화면 밖으로 밀린다(§17-3)
            pad = c.eval(
                "parseInt(getComputedStyle(document.querySelector('[data-version-main]'))"
                ".paddingBottom, 10)"
            )
            sheet_h = c.eval("document.getElementById('release-sheet').offsetHeight")
            assert pad >= sheet_h, (pad, sheet_h)
            assert (
                c.eval(
                    "parseInt(getComputedStyle(document.querySelector('[data-store-body]'))"
                    ".paddingBottom, 10) || 0"
                )
                == 0
            ), "담는 상자에는 여백을 주지 않는다"
            head_seen = c.eval(SHEET_HEAD_VISIBLE_JS)
            assert head_seen is True, "폰 폭: 펼친 채 맨 아래에서도 머리가 보인다"
            assert c.eval(_q(SHEET_TOGGLE)) is not None, "접기 버튼이 보인다"
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 1280×900 에서도 같다 — 맨 아래로 스크롤해도 머리가 화면 안에 있다
            c.viewport(1280)
            _wait(c, _q("#release-sheet [data-sheet-body]", ".hidden") + " === false")
            assert c.eval(SHEET_HEAD_VISIBLE_JS) is True, "1280 폭: 맨 아래에서도 머리가 보인다"
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 금지 버튼 검사 자신을 검사한다 (워크플랜 §17-2) ──────────────────────────────────
#
# AC-D10 의 검사식은 **화면을 지키는 장치**다. 장치가 조용히 새면 아무도 모른다. D 단계 격리
# 검증이 버튼을 심어 재어 보니 옛 검사식은 「managed publishing」이 들어간 글을 통째로 면제해
# `Publish now (managed publishing)` 같은 진짜 게시 버튼을 그대로 통과시켰고, 한국어 낱말은
# 아예 목록에 없었으며, 대기열의 작업 입력 칩(`play_managed_publishing=…`)을 잡아 살아 있는
# 페이지마다 검사식이 비지 않았다. 그래서 면제를 **글자가 아니라 신원**으로 바꿨다.
GUARD_PROBE_JS = r"""
(() => {
  window.rcmGuardProbe = (rows) => {
    [...document.querySelectorAll('[data-guard-probe]')].forEach((b) => b.remove());
    rows.forEach(([text, attrs, parent]) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = text;
      b.setAttribute('data-guard-probe', '1');
      Object.keys(attrs || {}).forEach((k) => b.setAttribute(k, attrs[k]));
      // 셋째 칸은 심을 자리(선택자) — 없으면 본문 끝이다
      (parent ? document.querySelector(parent) : document.body).appendChild(b);
    });
    return true;
  };
})()
"""

# 옛 검사식이 그대로 흘려보내던 것들 + 잡히던 것 둘. 이제 **전부** 걸려야 한다.
FORBIDDEN_PROBES = [
    "Publish now (managed publishing)",
    "Managed publishing: Publish to production",
    "Start rollout — managed publishing",
    "관리형 게시로 지금 게시",
    "Publish",
    "Publish to production",
    "Start rollout",
    "Release this version",
    "지금 출시",
    "롤아웃 시작",
]


def test_the_forbidden_button_guard_catches_publish_controls_and_exempts_by_identity(tmp_path):
    """§17-2 — 금지 버튼 검사는 **신원**으로 면제한다. 시트의 «남은 것» 한 줄
    (`[data-sheet-fix]` · 스크롤하고 포커스만 준다)과 대기열의 작업 입력 칩(`[data-inputs]` ·
    계약 입력 이름을 글자로 보인다)만 빠지고, 글자로 빠져나가는 길은 없다. 심어 본 버튼 열은
    영어·한국어 가릴 것 없이 전부 걸리고, 면제되는 둘은 같은 글자를 달아도 안 걸린다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-guard", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": GUARD_PROBE_JS})
            _open_sheet(c, base, srv)
            # 살아 있는 페이지는 비어 있다 — 옛 검사식은 여기서 이미 비지 않았다(AC-D10)
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 면제가 **일하고 있다**: 시트의 관리형 게시 줄은 낱말에 걸릴 글자를 달고 있다
            fix_texts = c.eval(
                "[...document.querySelectorAll('#release-sheet [data-sheet-fix]')]"
                ".map(b => b.textContent.trim())"
                ".filter(t => /publish|rollout|게시/i.test(t))"
            )
            assert fix_texts, "관리형 게시 «남은 것» 줄이 있어야 면제가 시험된다"
            managed_row = "#release-sheet [data-sheet-fix='managed_unconfirmed']"
            anchor = c.eval(_q(managed_row, ".getAttribute('data-fix-anchor')"))
            assert anchor == "#sheet-managed", "그 줄은 보내지 않는다 — 칸으로 갈 뿐이다"
            # 심은 버튼은 하나하나 걸린다
            for label in FORBIDDEN_PROBES:
                c.eval(f"window.rcmGuardProbe([[{json.dumps(label)}, null]])")
                caught = c.eval(FORBIDDEN_BUTTONS_JS)
                assert caught == [label], (label, caught)
            # 열을 한꺼번에 심어도 하나도 새지 않는다
            c.eval(
                "window.rcmGuardProbe(" + json.dumps([[t, None] for t in FORBIDDEN_PROBES]) + ")"
            )
            assert sorted(c.eval(FORBIDDEN_BUTTONS_JS)) == sorted(FORBIDDEN_PROBES)
            # 면제되는 둘은 같은 글자를 달아도 안 걸린다 — 신원이 다르다
            c.eval(
                "window.rcmGuardProbe("
                + json.dumps(
                    [
                        [
                            "Google Play managed publishing is on",
                            {"data-sheet-fix": "managed_unconfirmed"},
                        ],
                        ["관리형 게시를 체크합니다", {"data-sheet-fix": "managed_unconfirmed"}],
                        ["play_managed_publishing=confirmed-on", {"data-inputs": "650"}],
                    ]
                )
                + ")"
            )
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            c.eval("window.rcmGuardProbe([])")
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 출시 예약(M5s §4.5 · 결정 216 · 218) ─────────────────────────────────────────────
GOLIVE_STUB_JS = r"""
(() => {
  const ago = (s) => new Date(Date.now() - s * 1000).toISOString();
  window.rcmGoliveCalls = [];
  window.rcmRelease.status = { job_id: 660, state: "succeeded", stale: false, age_seconds: 60,
    measured_at: ago(60),
    doc: { schema: 1, checked_at: ago(60),
      ios: { version: "1.0.2", build: 185, state: "approved",
             raw_state: "PENDING_DEVELOPER_RELEASE" },
      android: { version: "1.0.2", version_code: 185, state: "in_review",
                 raw_state: "RELEASE_LIFECYCLE_STATE_IN_REVIEW" } } };
  window.rcmRelease.golive = { plan: null, live: [],
    result: { job_id: 655, state: "failed",
      doc: { schema: 1, build_name: "1.0.2", platforms: {
        ios: { result: "failed", raw_state: null, reason: "not_attempted" },
        android: { result: "failed", raw_state: "RELEASE_LIFECYCLE_STATE_IN_REVIEW",
                   reason: "not_approved" } } } } };
  const baseRepo = window.rcmStoreApi.repo;
  window.rcmStoreApi.repo = (name) => baseRepo(name).then((r) => {
    const doc = JSON.parse(JSON.stringify(r.body));
    doc.profile.presets = Object.assign({}, doc.profile.presets,
      { status: "release-status", golive: "release-golive" });
    return { ok: r.ok, status: r.status, body: doc };
  });
  let next = 700;
  window.rcmStoreApi.golive = (name, body) => {
    window.rcmGoliveCalls.push(body);
    const id = next++;
    if (window.rcmGoliveRole409) {
      // 역할이 비었거나 없는 프리셋을 가리킨 서버의 답(server.py `_role_preset` 과 같은 모양)
      return Promise.resolve({ ok: false, status: 409, body: {
        error: "profile.presets.golive is empty or names a preset that does not exist",
        code: "role_not_configured", error_code: "role_not_configured", role: "golive" } });
    }
    if (body.mode === "plan") {
      window.rcmRelease.golive.plan = { job_id: id, state: "succeeded", stale: false,
        age_seconds: 1, build_name: "1.0.2",
        doc: { schema: 1, build_name: "1.0.2", plan_verdict: "blocked",
          reasons: ["android_not_approved"],
          platforms: {
            ios: { approved: true, approved_build: 185, raw_state: "PENDING_DEVELOPER_RELEASE" },
            android: { approved: false, approved_build: null,
                       raw_state: "RELEASE_LIFECYCLE_STATE_IN_REVIEW" } } } };
      return Promise.resolve({ ok: true, status: 202, body: { job_id: id, state: "queued" } });
    }
    if (window.rcmGolive401) {
      // M19 GL26 (e) — 토큰을 받지 않는 서버의 답. 페이지는 그 토큰을 잊는다(401 은 forget)
      return Promise.resolve({ ok: false, status: 401, body: { error: "unauthorized" } });
    }
    if (window.rcmGoliveRefuse) {
      // M19 GL26 (a) — 서버가 권한을 거둔 뒤의 답(server.py `_golive_refusal` 과 같은 모양).
      // 낸 본문을 남긴다 — 시험이 진짜 서버의 403 본문과 키를 맞춰 본다
      const who = window.rcmGoliveRefuse;
      window.rcmGoliveRefused = {
        error: "this token (" + who + ") cannot go live for " + name,
        code: "release_grant_required", error_code: "release_grant_required",
        repo: name, token: who };
      return Promise.resolve({ ok: false, status: 403,
        body: JSON.parse(JSON.stringify(window.rcmGoliveRefused)) });
    }
    const booked = !!body.start_at;
    window.rcmRelease.golive.live = [{ job_id: id, state: booked ? "scheduled" : "queued",
      build_name: "1.0.2", platform: body.platform,
      confirm_build_number: body.confirm_build_number,
      not_before: booked ? ago(-3600) : null, start_deadline: null }];
    return Promise.resolve({ ok: true, status: booked ? 201 : 202,
      body: { job_id: id, state: booked ? "scheduled" : "queued" } });
  };
  window.rcmStoreApi.cancelJob = (id) => {
    window.rcmGoliveCalls.push({ cancel: id });
    window.rcmRelease.golive.live = [];
    return Promise.resolve({ ok: true, status: 200, body: { job_id: id, state: "cancelled" } });
  };
})();
"""
GOLIVE = "[data-golive-sheet]"


def _open_golive_page(c: Chrome, base: str, srv, who: str = "admin") -> None:
    for stub in (RELEASE_STUB_JS, SHEET_STUB_JS, GOLIVE_STUB_JS, GUARD_PROBE_JS):
        c.call("Page.addScriptToEvaluateOnNewDocument", {"source": stub})
    c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
    c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens[who])})")
    c.open(base + "&admin=1#/store/app/v/7", ready_js=_q(GOLIVE) + " !== null")


def _golive_type(c: Chrome, element_id: str, value: str) -> None:
    c.eval(
        f"(() => {{ const i = document.getElementById({json.dumps(element_id)}); i.value = "
        + json.dumps(value)
        + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def test_the_golive_area_opens_on_approval_plans_first_and_books_with_a_typed_number(tmp_path):
    """S16 · 결정 216 — 버전 페이지의 「출시 예약」 영역은 status 가 그 플랫폼을 approved 라고
    말할 때만 열린다. 열면 읽기 전용 plan 을 먼저 돌리고, 승인된 플랫폼만 고를 수 있고(both 는 둘
    다 승인됐을 때만), 사람이 친 번호가 승인 빌드와 같아야 보낸다. 예약은 목록에 나오고 거기서
    취소한다. 시도하지 않은 플랫폼은 「시도 안 함」 으로 그린다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-golive", window="1240,900") as c:
            _open_golive_page(c, base, srv)
            area = c.eval(_q(GOLIVE, ".innerText"))
            assert "Schedule go-live" in area and "iOS approved · Android in review" in area, area
            # 마지막 결과 — 시도하지 않은 iOS 는 실패가 아니다
            words = c.eval(
                f"[...document.querySelectorAll('{GOLIVE} [data-golive-result-platform]')]"
                ".map(e => [e.getAttribute('data-golive-result-platform'), "
                "e.getAttribute('data-golive-word'), e.textContent.trim()])"
            )
            assert words == [
                ["ios", "not_attempted", "iOS not attempted"],
                ["android", "failed", "Android failed"],
            ], words
            assert c.eval(_q(f"{GOLIVE} [data-golive='open']", ".disabled")) is False
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 열면 plan 을 먼저 — 버전의 플랫폼 전부를 읽는다
            c.eval(_q(f"{GOLIVE} [data-golive='open']", ".click()"))
            _wait(c, "window.rcmGoliveCalls.length === 1")
            assert c.eval("window.rcmGoliveCalls[0]") == {
                "version_id": 7,
                "mode": "plan",
                "platform": "both",
            }
            _wait(c, _q(f"{GOLIVE} [data-golive-plan='ok']") + " !== null")
            plan = c.eval(_q(f"{GOLIVE} [data-golive-plan]", ".textContent"))
            assert "iOS approved · build 185" in plan and "Android not approved" in plan, plan
            # Android 와 both 는 고를 수 없다
            radios = c.eval(
                f"[...document.querySelectorAll('{GOLIVE} [data-golive-platform]')]"
                ".map(r => [r.getAttribute('data-golive-platform'), r.disabled, r.checked])"
            )
            assert radios == [["ios", False, True], ["android", True, False], ["both", True, False]]
            go = _q(f"{GOLIVE} [data-golive='go']")
            assert c.eval(go + ".disabled") is True
            assert "Type the approved build number" in c.eval(
                _q(f"{GOLIVE} [data-golive-why]", ".textContent")
            )
            _golive_type(c, "golive-n", "184")
            assert c.eval(go + ".disabled") is True
            _golive_type(c, "golive-n", "185")
            assert c.eval(go + ".disabled") is False
            assert c.eval(go + ".textContent") == "Go live now"
            # 시각을 정한다
            c.eval(_q(f"{GOLIVE} [data-golive-when='at']", ".click()"))
            _wait(c, _q("#golive-at", ".disabled") + " === false")
            assert c.eval(_q("#golive-n", ".value")) == "185", "다시 그려도 친 번호가 남는다"
            assert c.eval(go + ".disabled") is True
            _golive_type(c, "golive-at", "2026-11-23T15:00")
            assert c.eval(go + ".disabled") is False and c.eval(go + ".textContent") == (
                "Book go-live"
            )
            c.eval(go + ".click()")
            _wait(c, "window.rcmGoliveCalls.length === 2")
            assert c.eval("window.rcmGoliveCalls[1]") == {
                "version_id": 7,
                "mode": "release",
                "platform": "ios",
                "confirm_build_number": "185",
                "start_at": "2026-11-23T15:00",
            }
            # 예약 목록에 나오고, 거기서 취소한다
            _wait(c, _q(f"{GOLIVE} [data-golive-row]") + " !== null")
            row = c.eval(_q(f"{GOLIVE} [data-golive-row]", ".textContent"))
            assert row.startswith("#701 ") and "iOS 185" in row, row
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            c.eval(_q(f"{GOLIVE} [data-golive='cancel']", ".click()"))
            _wait(c, "window.rcmGoliveCalls.length === 3")
            assert c.eval("window.rcmGoliveCalls[2]") == {"cancel": 701}
            _wait(c, _q(f"{GOLIVE} [data-golive-row]") + " === null")
            assert c.page_errors() == []
    finally:
        srv.close()


def test_the_golive_exemption_holds_only_inside_the_golive_area(tmp_path):
    """결정 218 — 금지 버튼 가드의 새 면제는 `[data-golive]` 이면서 「출시 예약」 영역 안일
    때뿐이다. 한국어 화면의 「출시 예약…」 버튼은 그 영역 안이라 안 걸리고, **같은 속성과
    같은 글자**를 영역 밖에 붙인 버튼은 그대로 걸린다. 영역 밖의 `data-golive` 는 눌러도
    아무것도 보내지 않는다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=ko"
        with Chrome(tmp_path / "chrome-golive-guard", window="1240,900") as c:
            _open_golive_page(c, base, srv)
            label = c.eval(_q(f"{GOLIVE} [data-golive='open']", ".textContent"))
            assert "출시" in label, "면제가 일하는지 보려면 걸릴 글자를 단 버튼이어야 한다"
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 영역 밖 — 같은 속성, 같은 글자: 걸린다
            c.eval(
                "window.rcmGuardProbe("
                + json.dumps(
                    [
                        ["출시 예약…", {"data-golive": "open"}, None],
                        ["Publish now", {"data-golive": "go"}, "[data-version-main]"],
                        ["지금 출시", {"data-golive-sheet": ""}, None],
                        # 버튼 **자신**이 영역 표시를 달아도 영역 안이 아니다(`closest` 는 자기
                        # 자신을 포함한다 — #255 검증 P2)
                        ["게시하기", {"data-golive": "go", "data-golive-sheet": ""}, None],
                    ]
                )
                + ")"
            )
            assert sorted(c.eval(FORBIDDEN_BUTTONS_JS)) == sorted(
                ["출시 예약…", "Publish now", "지금 출시", "게시하기"]
            )
            # 영역 밖의 `data-golive` 를 눌러도 아무 호출이 없다. 클릭 탐침은 `#store` 안
            # (`[data-version-main]`)에 심는다 — 본문 끝에 심으면 `#store` 의 리스너가 아예 돌지
            # 않아 이 단언은 아무것도 시험하지 못한다(#255 검증 P2).
            for attrs in (
                {"data-golive": "open"},
                {"data-golive": "open", "data-golive-sheet": ""},
            ):
                c.eval(
                    "window.rcmGuardProbe("
                    + json.dumps([["출시 예약…", attrs, "[data-version-main]"]])
                    + ")"
                )
                assert c.eval(
                    "document.querySelector('[data-guard-probe]').closest('#store') !== null"
                )
                c.eval("document.querySelector('[data-guard-probe]').click()")
                time.sleep(0.3)
                assert c.eval("window.rcmGoliveCalls") == [], attrs
            # 영역 안 — 면제된다
            c.eval(
                "window.rcmGuardProbe("
                + json.dumps([["지금 출시", {"data-golive": "go"}, GOLIVE]])
                + ")"
            )
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 영역 안이어도 `data-golive` 가 없으면 걸린다
            c.eval("window.rcmGuardProbe(" + json.dumps([["게시", None, GOLIVE]]) + ")")
            assert c.eval(FORBIDDEN_BUTTONS_JS) == ["게시"]
            c.eval("window.rcmGuardProbe([])")
            assert c.page_errors() == []
    finally:
        srv.close()


# ── M19 — 출시 권한(grant)으로 여는 출시 예약 영역(docs/m19-workplan.md §4.9 · GL24 ~ GL26) ──────
#
# 서버는 진짜다: `app` 저장소에 golive 역할이 있고, whoami 의 `release` 를 서버가 판정한다.
# `macbook` 은 `app` 의 release grant 를 가진 client 토큰, `alice` 는 grant 가 없는 client 토큰이다.
# 스토어 탭의 호출(plan · 출시 · 버전 목록)은 위의 스텁이 맡는다.
GRANT_URL = "https://example.invalid/app.git"
GO = f"{GOLIVE} [data-golive='go']"
WHY = f"{GOLIVE} [data-golive-why]"

# GL26 (b) — 다른 탭이 넣은 토큰의 whoami 답을 붙잡아 둔다. 확인이 끝나기 전의 화면을 보려고.
# 붙잡은 횟수(`rcmHeldWhoami`)와 아직 붙잡고 있는지(`rcmWhoamiPending`)를 남긴다 — 장치가 그 요청을
# 실제로 잡았는지 시험이 단언한다. `rcmReleaseWhoami()` 가 붙잡은 요청을 진짜 서버로 보낸다.
# GL26 (c) — `rcmFailWhoamiFor` 의 토큰이면 whoami 를 네트워크 오류로 실패시키고
# `rcmFailedWhoami` 를 센다
# GL26 (d) — `rcmRejectWhoamiFor` 의 토큰이면 whoami 가 401 이다(옮겨 온 토큰을 받는 갈래).
# 풀어 준 whoami 는 본문까지 다 읽은 뒤 페이지에 넘기고 `rcmWhoamiDelivered` 를 센다
WHOAMI_HOLD_JS = r"""
(() => {
  window.rcmHoldWhoamiFor = null;
  window.rcmHeldWhoami = 0;
  window.rcmWhoamiPending = false;
  window.rcmWhoamiDelivered = 0;
  window.rcmFailWhoamiFor = null;
  window.rcmFailedWhoami = 0;
  window.rcmRejectWhoamiFor = null;
  let held = [];
  const realFetch = window.fetch.bind(window);
  window.rcmReleaseWhoami = () => {
    const go = held; held = [];
    window.rcmHoldWhoamiFor = null;
    window.rcmWhoamiPending = false;
    go.forEach((f) => f());
    return go.length;
  };
  window.fetch = (url, opts) => {
    const auth = opts && opts.headers && opts.headers.Authorization;
    if (window.rcmRejectWhoamiFor && String(url).indexOf("/api/whoami") >= 0
        && auth === "Bearer " + window.rcmRejectWhoamiFor) {
      return Promise.resolve(new Response('{"error":"unauthorized"}',
        { status: 401, headers: { "Content-Type": "application/json" } }));
    }
    if (window.rcmFailWhoamiFor && String(url).indexOf("/api/whoami") >= 0
        && auth === "Bearer " + window.rcmFailWhoamiFor) {
      window.rcmFailedWhoami += 1;
      return Promise.reject(new TypeError("Failed to fetch"));
    }
    if (window.rcmHoldWhoamiFor && String(url).indexOf("/api/whoami") >= 0
        && auth === "Bearer " + window.rcmHoldWhoamiFor) {
      window.rcmHeldWhoami += 1;
      window.rcmWhoamiPending = true;
      return new Promise((resolve, reject) => {
        held.push(() => realFetch(url, opts).then((r) => r.text().then((body) => {
          window.rcmWhoamiDelivered += 1;
          resolve(new Response(body, { status: r.status, headers: r.headers }));
        })).catch(reject));
      });
    }
    return realFetch(url, opts);
  };
})();
"""

# GL26 (a) — 진짜 서버의 출시 라우트가 grant 없는 토큰에 내는 403 을 받으려고 보내는 본문.
# plan · 번호보다 권한을 먼저 보므로(§4.3) plan 잡이 없어도 403 이다
REAL_GOLIVE_RELEASE = {
    "mode": "release",
    "platform": "ios",
    "build_name": "1.0.2",
    "confirm_build_number": "185",
}


def _grant_server(tmp_path: Path) -> Server:
    """`app` 에 golive 역할이 있는 서버와 `macbook`(app 의 grant) 토큰."""
    srv = Server(tmp_path, workers=False)
    profile = {
        **RELEASE_PROFILE,
        "presets": {**RELEASE_PROFILE["presets"], "golive": GOLIVE_PRESET},
    }
    srv.cfg.repos = (
        RepoConfig(name="app", url=GRANT_URL, release=parse_release_profile("app", profile)),
    )
    srv.cfg.presets = (parse_preset(release_preset(GOLIVE_PRESET, GOLIVE_INPUTS)), *srv.cfg.presets)
    srv.tokens["macbook"] = srv.store.add_token(
        "macbook", now=datetime.now(UTC), grants=[("app", release_url_sha256(GRANT_URL))]
    )
    return srv


def _real_golive_refusal(srv: Server, tmp_path: Path, monkeypatch, who: str) -> dict:
    """진짜 서버의 `POST /api/repos/app/release/golive` 가 `who` 에게 내는 403 본문
    (`_golive_refusal`). 쓰기 라우트라 설정 게이트를 먼저 연다(A 의 시험 도우미 `open_gate_for`)."""
    srv.cfg.path = tmp_path / "etc" / "server.toml"
    srv.cfg.path.parent.mkdir(parents=True, exist_ok=True)
    open_gate_for(srv, "app", monkeypatch)
    status, body = srv.req(
        "POST", "/api/repos/app/release/golive", token=who, json_body=REAL_GOLIVE_RELEASE
    )
    assert (status, body.get("code")) == (403, "release_grant_required"), (status, body)
    return body


def _signed_in(c: Chrome, name: str) -> None:
    """토큰 확인(whoami)이 끝나 머리의 토큰 단추가 그 이름을 말할 때까지."""
    _wait(c, _q("#tok-btn", ".textContent") + f".indexOf({json.dumps(name)}) >= 0", timeout=10.0)


def _reopen_golive(c: Chrome, url: str) -> None:
    """같은 탭에서 다시 연다. 표지를 단 옛 문서가 「준비됨」으로 읽히지 않게 새 문서를 기다린다."""
    c.eval("window.rcmOldPage = true")
    c.open(
        url, ready_js="!window.rcmOldPage && " + _q(f"{GOLIVE} [data-golive='open']") + " !== null"
    )


def _golive_ready_to_type(c: Chrome) -> None:
    """영역을 열고(plan 을 먼저 돌린다) 승인 번호를 맞게 친다."""
    c.eval(_q(f"{GOLIVE} [data-golive='open']", ".click()"))
    _wait(c, _q(f"{GOLIVE} [data-golive-plan='ok']") + " !== null")
    _golive_type(c, "golive-n", "185")


def _golive_back_on(c: Chrome, srv) -> None:
    """다른 탭이 `macbook` 토큰을 넣은 것처럼 돌려놓고, 그 확인이 끝나 보내기가 켜질 때까지."""
    mac = json.dumps(srv.tokens["macbook"])
    c.eval(
        f"localStorage.setItem('rcm.token', {mac}); "
        "window.dispatchEvent(new StorageEvent('storage', "
        f"{{ key: 'rcm.token', newValue: {mac} }})); "
        "true"
    )
    _signed_in(c, "macbook")
    _golive_type(c, "golive-n", "185")
    _wait(c, _q(GO, ".disabled") + " === false")


def test_gl24_a_granted_client_token_books_a_go_live_and_the_other_admin_buttons_stay_off(
    tmp_path,
):
    """GL24 · 결정 809 — admin 이 아닌 `macbook` 이 `app` 의 승인된 버전 페이지에서 영역을 열고
    번호를 맞게 치면 보내기가 켜지고 이유 줄이 빈다. 권한은 출시 요청 하나만 연다. 명세 행이 든
    다른 admin 단추 셋은 저마다 있는 화면에서 본다.

    - 문안 편집: 같은 버전 페이지에서 배너만이 아니라 편집 칸이 모두 읽기 전용이고 되돌리기가
      꺼져 있는지 본다.
    - 새 버전 · 초안 버리기: 버전 페이지(`versionPageHtml`)에는 이 두 단추가 없다. 그래서 두 단추가
      있는 버전 목록(`#/store/app`)에서 꺼진 채인지 본다.
    - 비밀: 비밀을 넣는 단추와 드롭존은 설정이 덜 된 관문 화면에만 있다. 그래서 그 화면을 같은
      `macbook` 토큰으로 따로 열어 꺼진 채인지 본다."""
    srv = _grant_server(tmp_path)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-golive-grant", window="1240,900") as c:
            _open_golive_page(c, base, srv, who="macbook")
            _signed_in(c, "macbook")
            assert c.eval(_q(f"{GOLIVE} [data-golive='open']", ".disabled")) is False
            _golive_ready_to_type(c)
            _wait(c, _q(GO) + " !== null && " + _q(GO, ".disabled") + " === false")
            assert c.eval(_q(WHY, ".textContent")) == ""
            # 같은 페이지의 admin 일은 그대로 — 문안 칸이 실제로 읽기 전용이다
            assert c.eval(_q('#store [data-version-readonly="admin"]')) is not None
            boxes = c.eval(
                "[...document.querySelectorAll('#store [data-listing-field]')].map(b => b.readOnly)"
            )
            assert boxes and all(boxes), boxes
            reverts = c.eval(
                "[...document.querySelectorAll('#store [data-field-revert]')].map(b => b.disabled)"
            )
            assert reverts and all(reverts), reverts
            c.eval(_q(GO, ".click()"))
            _wait(c, "window.rcmGoliveCalls.length === 2")
            assert c.eval("window.rcmGoliveCalls[1]") == {
                "version_id": 7,
                "mode": "release",
                "platform": "ios",
                "confirm_build_number": "185",
            }
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            # 버전 목록의 새 버전 · 버리기는 admin 의 일이라 꺼진 채다
            c.eval("location.hash = '#/store/app'")
            _wait(c, _q("#store [data-version-new]") + " !== null")
            assert c.eval(_q("#store [data-version-new]", ".disabled")) is True
            assert c.eval(_q('#store [data-version-discard="7"]', ".disabled")) is True
            assert c.page_errors() == []
        # 비밀 단추는 설정이 덜 된 관문 화면에 있다 — 같은 토큰으로 그 화면을 연다
        with Chrome(tmp_path / "chrome-golive-grant-gate", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": STORE_STUB_JS})
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['macbook'])})")
            # 쿼리가 달라야 다시 싣는다 — 해시만 바뀌면 boot() 가 안 돌아 토큰을 안 읽는다
            gate = _q('#store [data-secret="GH_TOKEN"]') + " !== null"
            c.open(base + "&admin=1#/store/app", ready_js=gate)
            _signed_in(c, "macbook")
            _wait(c, _q("#store [data-readonly-reason]") + " !== null")
            assert "Only an admin token can set up app" in c.eval(
                _q("#store [data-readonly-reason]", ".textContent")
            )
            assert c.eval(_q('#store [data-set-value="GH_TOKEN"]', ".disabled")) is True
            drops = c.eval(
                "[...document.querySelectorAll('#store label.drop')]"
                ".map(l => l.classList.contains('disabled'))"
            )
            assert drops and all(drops), drops
            assert c.page_errors() == []
    finally:
        srv.close()


def test_gl25_without_the_grant_the_button_stays_off_with_its_reason_in_both_languages_at_390px(
    tmp_path,
):
    """GL25 · 결정 809 — grant 가 없는 `alice` 는 번호를 맞게 쳐도 보내기가 꺼지고, 이유 줄은
    admin 토큰을 말하지 않고 이 저장소의 출시 권한을 말한다. 영어와 한국어 모두, 폰 폭 390px 에서
    가로로 넘치지 않고 토큰 값은 페이지 어디에도 없다."""
    srv = _grant_server(tmp_path)
    reasons = {
        "en": ("This token cannot go live for app", "Needs an admin token."),
        "ko": ("app 저장소에 출시할 권한이 없습니다", "admin 토큰이 있어야 합니다."),
    }
    try:
        with Chrome(tmp_path / "chrome-golive-nogrant", window="1240,900") as c:
            c.viewport(390, mobile=True)
            for n, (lang, (reason, old)) in enumerate(reasons.items()):
                base = f"http://127.0.0.1:{srv.port}/?poll=1&lang={lang}"
                if n == 0:
                    _open_golive_page(c, base, srv, who="alice")
                else:
                    _reopen_golive(c, base + "&admin=1#/store/app/v/7")
                _signed_in(c, "alice-laptop")
                _golive_ready_to_type(c)
                _wait(c, _q(WHY, ".textContent") + f".indexOf({json.dumps(reason)}) >= 0")
                assert c.eval(_q(GO, ".disabled")) is True, lang
                why = c.eval(_q(WHY, ".textContent"))
                assert old not in why and "admin" not in why, (lang, why)
                width = c.eval("document.documentElement.clientWidth")
                assert width == 390, f"viewport is {width}px wide"
                assert c.eval("document.documentElement.scrollWidth") <= width, lang
                # 저장소 이름이 길어도(끊을 자리 없는 50자) 이유 줄이 제 칸을 넘지 않는다(M19
                # 가장자리 점검 4). 같은 줄에 같은 문장을 그 이름으로 다시 쓰고, 이유 줄부터
                # 영역까지 넘치는 칸이 없는지 본다
                long_repo = "warehouse_workflow_monitor_mobile_marketplace_web1"
                assert len(long_repo) == 50
                long_why = json.dumps({"repo": long_repo})
                c.eval(
                    _q(WHY, ".textContent = ")
                    + f"rcmI18n.t({json.dumps(lang)}, 'golive.why.grant', {long_why})"
                )
                assert long_repo in c.eval(_q(WHY, ".textContent")), lang
                assert c.eval("document.documentElement.scrollWidth") <= width, (lang, "long repo")
                overflow = c.eval(
                    "(() => { const out = []; const top = "
                    + _q(GOLIVE)
                    + "; let e = "
                    + _q(WHY)
                    + "; while (e) { if (e.scrollWidth > e.clientWidth) out.push([e.className,"
                    " e.scrollWidth, e.clientWidth]); if (e === top) break; e = e.parentElement; }"
                    " return out; })()"
                )
                assert overflow == [], (lang, overflow)
                page = c.eval("document.documentElement.outerHTML")
                assert srv.tokens["alice"] not in page and srv.tokens["macbook"] not in page
                assert c.page_errors() == []
    finally:
        srv.close()


def test_gl26_a_403_keeps_the_sign_in_and_a_changed_token_closes_the_button_before_its_check(
    tmp_path, monkeypatch
):
    """GL26 · 결정 809 · 824 · 827 — (a) 서버가 `macbook` 의 grant 를 거둔 뒤 보내기를 누르면 403
    이유가 화면의 언어(여기서는 한국어)로 토스트에 보이고, 저장된 토큰과 로그인 표시는 그대로이며,
    권한을 다시 읽어 보내기가 꺼지고 GL25 의 이유가 보인다. 스텁이 내는 403 본문은 진짜 서버의
    출시 라우트가 같은 토큰에 내는 본문과 키 · 값이 같다. (b) 다른 탭이 토큰을 `alice` 것으로
    바꾸면 그 확인(whoami)이 끝나기 전에도 보내기가 꺼진다 — 앞 토큰의 권한 목록이 남지 않는다.
    붙잡는 장치가 그 확인을 실제로 잡았고 아직 붙잡고 있는 동안에 보고, 그다음에 풀어 결과를
    본다."""
    srv = _grant_server(tmp_path)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=ko"
        # 다른 주소라야 문서를 새로 읽는다. (b) 는 영어 화면에서 본다
        url = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en&admin=1&again=1#/store/app/v/7"
        with Chrome(tmp_path / "chrome-golive-403", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": WHOAMI_HOLD_JS})
            _open_golive_page(c, base, srv, who="macbook")
            _signed_in(c, "macbook")
            _golive_ready_to_type(c)
            _wait(c, _q(GO, ".disabled") + " === false")
            # (a) 서버에서 거둔 뒤 보낸다 — 403 release_grant_required
            srv.store.revoke_release_grant("macbook", "app", datetime.now(UTC))
            real = _real_golive_refusal(srv, tmp_path, monkeypatch, "macbook")
            c.eval("window.rcmGoliveRefuse = 'macbook'")
            c.eval(_q(GO, ".click()"))
            _wait(c, "window.rcmGoliveCalls.length === 2")
            # 스텁의 403 은 손으로 베낀 것에 기대지 않는다 — 진짜 라우트의 본문과 같은 꼴이다
            stub = c.eval("window.rcmGoliveRefused")
            keys = ["code", "error", "error_code", "repo", "token"]
            assert sorted(stub) == sorted(real) == keys, (stub, real)
            assert stub == real
            # 토스트는 화면의 언어로 말한다 — 서버의 영어 문장을 그대로 쓰지 않는다
            toast = "macbook 토큰은 app 저장소에 출시할 권한이 없습니다"
            _wait(c, _q("#toast", ".textContent") + f".indexOf({json.dumps(toast)}) >= 0")
            assert "cannot go live" not in c.eval(_q("#toast", ".textContent"))
            reason_ko = json.dumps("app 저장소에 출시할 권한이 없습니다")
            _wait(c, _q(WHY, ".textContent") + f".indexOf({reason_ko}) >= 0")
            assert c.eval(_q(GO, ".disabled")) is True
            assert c.eval("localStorage.getItem('rcm.token')") == srv.tokens["macbook"]
            assert c.eval(_q("#tok-btn", ".classList.contains('bad')")) is False
            assert "macbook" in c.eval(_q("#tok-btn", ".textContent"))
            # 역할이 어긋난 서버의 409 `role_not_configured` 도 화면의 언어로 말한다. 영역을 닫았다
            # 다시 열면 plan 을 보내고, 스텁이 서버의 `_role_preset` 과 같은 본문으로 거절한다
            c.eval("window.rcmGoliveRole409 = true")
            c.eval(_q(f"{GOLIVE} [data-golive='close']", ".click()"))
            c.eval(_q(f"{GOLIVE} [data-golive='open']", ".click()"))
            role_ko = json.dumps("golive 역할")
            _wait(c, _q("#toast", ".textContent") + f".indexOf({role_ko}) >= 0")
            assert "names a preset" not in c.eval(_q("#toast", ".textContent"))
            c.eval("window.rcmGoliveRole409 = false")
            # (b) 다시 준 grant 로 새로 연 뒤, 다른 탭이 토큰을 바꾼다 — 그 확인은 붙잡혀 있다
            srv.store.grant_release(
                "macbook", "app", release_url_sha256(GRANT_URL), datetime.now(UTC)
            )
            _reopen_golive(c, url)
            _signed_in(c, "macbook")
            _golive_ready_to_type(c)
            _wait(c, _q(GO, ".disabled") + " === false")
            assert c.eval("window.rcmHeldWhoami") == 0
            alice = json.dumps(srv.tokens["alice"])
            c.eval(
                f"window.rcmHoldWhoamiFor = {alice}; localStorage.setItem('rcm.token', {alice}); "
                f"window.dispatchEvent(new StorageEvent('storage', {{ key: 'rcm.token', "
                f"newValue: {alice} }})); true"
            )
            # 붙잡는 장치가 새 토큰의 확인을 실제로 잡았다 — 헤더 꼴이 어긋나면 여기서 빨갛다
            assert c.eval("window.rcmHeldWhoami") == 1
            assert c.eval("window.rcmWhoamiPending") is True
            # 시험이 영역을 다시 그리지 않는다 — 페이지가 스스로 닫은 것을 본다
            assert c.eval(_q(GO, ".disabled")) is True
            assert "This token cannot go live for app" in c.eval(_q(WHY, ".textContent"))
            # 토큰이 없는 것이 아니라 확인 전인 토큰이다 — 단추는 「token (unverified)」 를 말한다
            tok = c.eval(_q("#tok-btn", ".textContent"))
            assert "token (unverified)" in tok and "add token" not in tok, tok
            assert "macbook" not in tok
            assert c.eval("localStorage.getItem('rcm.token')") == srv.tokens["alice"]
            assert c.eval("window.rcmWhoamiPending") is True, "the check must still be held here"
            # 풀면 진짜 서버가 alice 의 권한(없음)을 답한다 — 보내기는 꺼진 채, 이름이 보인다
            assert c.eval("window.rcmReleaseWhoami()") == 1
            _signed_in(c, "alice-laptop")
            _golive_type(c, "golive-n", "185")
            assert c.eval(_q(GO, ".disabled")) is True
            assert "This token cannot go live for app" in c.eval(_q(WHY, ".textContent"))
            assert c.eval("window.rcmHeldWhoami") == 1
            # 로그인 표로 토큰이 바뀌어도 같다 — macbook 으로 돌아간 뒤 표가 alice 의 토큰을 준다
            _golive_back_on(c, srv)
            c.eval(
                f"window.rcmHoldWhoamiFor = {alice}; "
                f"window.rcmLoginApi = {{ exchange: () => Promise.resolve({alice}) }}; "
                "window.rcm.applyLoginTicket('ticket'); true"
            )
            _wait(c, "window.rcmHeldWhoami === 2")
            assert c.eval("window.rcmWhoamiPending") is True
            assert c.eval(_q(GO, ".disabled")) is True
            assert "This token cannot go live for app" in c.eval(_q(WHY, ".textContent"))
            assert c.eval("window.rcmReleaseWhoami()") == 1
            _signed_in(c, "alice-laptop")
            assert c.page_errors() == []
    finally:
        srv.close()


def test_gl26_c_a_403_or_a_sign_out_closes_the_button_without_waiting_for_the_server(tmp_path):
    """GL26 · 결정 809 · 824 · 827 — 보내기는 서버의 답을 기다리지 않고 닫힌다.

    - 출시 403 뒤 권한을 다시 읽는 whoami 가 네트워크 오류로 실패해도 보내기는 꺼지고 grant
      이유가 보인다. 토큰과 로그인 표시는 그대로다(403 은 토큰을 지우지 않는다).
    - 토큰 잊기와 다른 탭의 토큰 지우기는 누른 그 순간(같은 이벤트 안)에 보내기를 끈다.
    - 거절된(401) 토큰을 넣으면, 페이지가 스토어를 다시 읽으러 가는 그 순간에 이미 꺼져 있다."""
    srv = _grant_server(tmp_path)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-golive-closed", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": WHOAMI_HOLD_JS})
            _open_golive_page(c, base, srv, who="macbook")
            _signed_in(c, "macbook")
            _golive_ready_to_type(c)
            _wait(c, _q(GO, ".disabled") + " === false")
            # 403 을 받고, 권한을 다시 읽는 whoami 는 네트워크에서 실패한다
            mac = json.dumps(srv.tokens["macbook"])
            c.eval(f"window.rcmGoliveRefuse = 'macbook'; window.rcmFailWhoamiFor = {mac}; true")
            c.eval(_q(GO, ".click()"))
            _wait(c, "window.rcmGoliveCalls.length === 2")
            _wait(c, "window.rcmFailedWhoami === 1")
            _wait(c, _q(WHY, ".textContent") + ".indexOf('This token cannot go live for app') >= 0")
            assert c.eval(_q(GO, ".disabled")) is True
            assert c.eval("localStorage.getItem('rcm.token')") == srv.tokens["macbook"]
            assert c.eval(_q("#tok-btn", ".classList.contains('bad')")) is False
            c.eval("window.rcmGoliveRefuse = null; window.rcmFailWhoamiFor = null; true")
            # 토큰 잊기 — 누른 그 이벤트 안에서 본다(스토어를 다시 읽기 전)
            _golive_back_on(c, srv)
            assert (
                c.eval(
                    "(() => { document.querySelector('[data-tok-forget]').click(); "
                    f"return {_q(GO, '.disabled')}; }})()"
                )
                is True
            )
            # 다른 탭이 토큰을 지운다 — 같은 이벤트 안에서 본다
            _golive_back_on(c, srv)
            assert (
                c.eval(
                    "(() => { localStorage.removeItem('rcm.token'); "
                    "window.dispatchEvent(new StorageEvent('storage', "
                    "{ key: 'rcm.token', newValue: null })); "
                    f"return {_q(GO, '.disabled')}; }})()"
                )
                is True
            )
            # 거절되는 토큰을 대화상자에 넣는다 — 스토어를 다시 읽는 첫 호출 때의 단추를 적는다
            _golive_back_on(c, srv)
            c.eval(
                "(() => { const base = window.rcmStoreApi.repo; window.rcmGoAtReload = null; "
                "window.rcmStoreApi.repo = (name) => { if (window.rcmGoAtReload === null) "
                f"window.rcmGoAtReload = {_q(GO, '.disabled')}; return base(name); }}; "
                "document.getElementById('tok-input').value = 'not-a-token'; "
                "document.querySelector('#tok-dialog form').dispatchEvent("
                "new Event('submit', { cancelable: true })); return true; })()"
            )
            _wait(c, _q("#tok-btn", ".classList.contains('bad')"))
            _wait(c, "window.rcmGoAtReload !== null")
            assert c.eval("window.rcmGoAtReload") is True
            assert c.page_errors() == []
    finally:
        srv.close()


def _back_to_golive(c: Chrome) -> None:
    """옮겨 온 링크를 받은 페이지는 큐 화면으로 간다. 같은 버전 페이지로 돌아가 보내기를 그린다."""
    c.eval("location.hash = '#/store/app/v/7'; true")
    _wait(c, _q(GO) + " !== null")


def test_gl26_d_a_moved_token_closes_the_button_before_its_check_and_after_a_failed_one(tmp_path):
    """GL26 · 결정 809 · 827 · M19 가장자리 점검 3.1-1 — 이미 연 페이지에 `#/moved/<토큰>` 을 붙여
    넣으면, 저장된 토큰을 이 출처가 거절할 때 페이지는 옮겨 온 토큰을 받는다(`adoptMovedToken`).
    그 토큰의 확인(whoami)이 끝나기 전에도, 그 확인이 네트워크에서 실패한 뒤에도 앞 토큰
    (`macbook`, app 의 grant)의 출시 권한으로 보내기를 켜지 않는다. 옮겨 온 토큰은 grant 가 없는
    `alice` 다."""
    srv = _grant_server(tmp_path)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-golive-moved", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": WHOAMI_HOLD_JS})
            _open_golive_page(c, base, srv, who="macbook")
            _signed_in(c, "macbook")
            _golive_ready_to_type(c)
            _wait(c, _q(GO, ".disabled") + " === false")
            mac = json.dumps(srv.tokens["macbook"])
            alice = json.dumps(srv.tokens["alice"])
            # (1) 저장된 macbook 은 이 출처가 거절한다. 옮겨 온 alice 의 확인은 붙잡는다
            c.eval(
                f"window.rcmRejectWhoamiFor = {mac}; window.rcmHoldWhoamiFor = {alice}; "
                f"location.hash = '#/moved/' + {alice}; true"
            )
            _wait(c, "window.rcmHeldWhoami === 1")
            assert c.eval("localStorage.getItem('rcm.token')") == srv.tokens["alice"]
            _back_to_golive(c)
            assert c.eval("window.rcmWhoamiPending") is True, "the check must still be held here"
            assert c.eval(_q(GO, ".disabled")) is True
            assert "This token cannot go live for app" in c.eval(_q(WHY, ".textContent"))
            # 토큰 단추에도 앞 토큰의 이름이 남지 않는다 — 옮겨 온 토큰은 확인 전이다(M19 빈틈
            # 재확인 2)
            tok = c.eval(_q("#tok-btn", ".textContent"))
            assert "macbook" not in tok and "token (unverified)" in tok, tok
            assert c.eval("window.rcmWhoamiPending") is True, "the check must still be held here"
            assert c.eval("window.rcmReleaseWhoami()") == 1
            _signed_in(c, "alice-laptop")
            assert c.eval(_q(GO, ".disabled")) is True
            # (2) macbook 으로 돌아간 뒤, 옮겨 온 alice 의 확인이 네트워크에서 실패한다
            c.eval("window.rcmRejectWhoamiFor = null; true")
            _golive_back_on(c, srv)
            c.eval(
                f"window.rcmRejectWhoamiFor = {mac}; window.rcmFailWhoamiFor = {alice}; "
                f"location.hash = '#/moved/' + {alice}; true"
            )
            _wait(c, "window.rcmFailedWhoami === 1")
            assert c.eval("localStorage.getItem('rcm.token')") == srv.tokens["alice"]
            _back_to_golive(c)
            assert c.eval(_q(GO, ".disabled")) is True
            assert "This token cannot go live for app" in c.eval(_q(WHY, ".textContent"))
            # 확인이 실패한 뒤에도 토큰 단추는 앞 토큰의 이름을 말하지 않는다
            tok = c.eval(_q("#tok-btn", ".textContent"))
            assert "macbook" not in tok and "token (unverified)" in tok, tok
            assert c.page_errors() == []
    finally:
        srv.close()


def test_gl26_e_a_late_whoami_does_not_bring_back_a_token_a_401_forgot(tmp_path):
    """GL26 · 결정 824 · 827 · M19 가장자리 점검 3.1-2 — 토큰의 확인(whoami)이 날고 있는 동안 다른
    호출이 401 을 받아 토큰을 잊으면(`tokenRejected`), 늦게 온 그 확인의 200 이 잊은 토큰과 그
    출시 권한을 되살리지 못한다. 토큰 잊기 · 다른 탭의 토큰 지우기와 같은 규칙이다."""
    srv = _grant_server(tmp_path)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-golive-late", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": WHOAMI_HOLD_JS})
            _open_golive_page(c, base, srv, who="macbook")
            _signed_in(c, "macbook")
            _golive_ready_to_type(c)
            _wait(c, _q(GO, ".disabled") + " === false")
            # 같은 토큰을 대화상자에 다시 넣는다 — 그 확인은 붙잡히고 보내기는 켜진 채다
            mac = json.dumps(srv.tokens["macbook"])
            c.eval(
                f"window.rcmHoldWhoamiFor = {mac}; "
                f"document.getElementById('tok-input').value = {mac}; "
                "document.querySelector('#tok-dialog form').dispatchEvent("
                "new Event('submit', { cancelable: true })); true"
            )
            _wait(c, "window.rcmHeldWhoami === 1")
            assert c.eval(_q(GO, ".disabled")) is False
            # 확인이 날고 있는 동안 출시 요청이 401 을 받는다 — 페이지는 토큰을 잊는다
            c.eval("window.rcmGolive401 = true; true")
            c.eval(_q(GO, ".click()"))
            _wait(c, _q("#tok-btn", ".classList.contains('bad')"))
            assert c.eval("localStorage.getItem('rcm.token')") is None
            # 늦게 풀린 확인은 서버의 200(macbook, app 의 grant)을 가져온다
            assert c.eval("window.rcmReleaseWhoami()") == 1
            _wait(c, "window.rcmWhoamiDelivered === 1")
            c.frames(3)
            assert c.eval("localStorage.getItem('rcm.token')") is None
            tok = c.eval(_q("#tok-btn", ".textContent"))
            assert "macbook" not in tok, tok
            assert c.eval(_q("#tok-btn", ".classList.contains('bad')")) is True
            assert c.eval(_q(GO, ".disabled")) is True
            assert c.page_errors() == []
    finally:
        srv.close()


def test_gl26_f_a_401_for_the_old_token_keeps_the_check_of_a_newly_typed_one(tmp_path):
    """GL26 · 결정 824 · M19 빈틈 재확인 1 — 토큰 대화상자는 `state.token` 이 아직 옛 토큰
    (`macbook`)인 채로 새로 친 토큰(`alice`)을 확인한다. 그 확인이 날고 있는 동안 옛 토큰으로 보낸
    호출이 401 을 받아 페이지가 옛 토큰을 잊어도, 새 토큰의 확인은 버리지 않는다. 풀린 200 이 새
    토큰을 저장하고 창을 닫는다. 401 이 버리는 것은 거절된 그 토큰의 확인뿐이다(GL26 (e) 는 같은
    토큰의 경우다)."""
    srv = _grant_server(tmp_path)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-golive-typed", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": WHOAMI_HOLD_JS})
            _open_golive_page(c, base, srv, who="macbook")
            _signed_in(c, "macbook")
            _golive_ready_to_type(c)
            _wait(c, _q(GO, ".disabled") + " === false")
            # 창을 열고 alice 의 토큰을 친다 — 그 확인은 붙잡힌다
            alice = json.dumps(srv.tokens["alice"])
            c.eval(
                "document.getElementById('tok-btn').click(); "
                f"window.rcmHoldWhoamiFor = {alice}; "
                f"document.getElementById('tok-input').value = {alice}; "
                "document.querySelector('#tok-dialog form').dispatchEvent("
                "new Event('submit', { cancelable: true })); true"
            )
            _wait(c, "window.rcmHeldWhoami === 1")
            assert c.eval("document.getElementById('tok-dialog').open") is True
            # 그동안 옛 토큰(macbook)으로 보낸 출시 요청이 401 을 받는다 — 페이지는 macbook 을
            # 잊는다
            c.eval("window.rcmGolive401 = true; true")
            c.eval(_q(GO, ".click()"))
            _wait(c, _q("#tok-btn", ".classList.contains('bad')"))
            assert c.eval("localStorage.getItem('rcm.token')") is None
            assert c.eval("window.rcmWhoamiPending") is True, "the check must still be held here"
            # 풀면 alice 의 200 이 온다 — 버려지지 않고 저장되며 창이 닫힌다
            assert c.eval("window.rcmReleaseWhoami()") == 1
            _wait(c, "window.rcmWhoamiDelivered === 1")
            c.frames(3)
            assert c.eval("localStorage.getItem('rcm.token')") == srv.tokens["alice"]
            assert c.eval("document.getElementById('tok-dialog').open") is False
            tok = c.eval(_q("#tok-btn", ".textContent"))
            assert "alice-laptop" in tok and "macbook" not in tok, tok
            assert c.eval(_q("#tok-btn", ".classList.contains('bad')")) is False
            # alice 는 app 의 grant 가 없다 — 보내기는 꺼진 채다
            assert c.eval(_q(GO, ".disabled")) is True
            assert c.page_errors() == []
    finally:
        srv.close()


def _type_token_and_fail_its_check(c: Chrome, token: str, failed: int) -> None:
    """토큰 창을 열고 `token` 을 쳐 보낸다. 그 확인(whoami)은 네트워크 오류로 실패하고, 페이지가
    「확인하지 못했습니다」 를 적을 때까지(확인의 끝 갈래가 토큰 단추를 다시 그린 뒤) 기다린다."""
    tok = json.dumps(token)
    c.eval(
        "document.getElementById('tok-btn').click(); "
        f"window.rcmFailWhoamiFor = {tok}; "
        f"document.getElementById('tok-input').value = {tok}; "
        "document.querySelector('#tok-dialog form').dispatchEvent("
        "new Event('submit', { cancelable: true })); true"
    )
    _wait(c, f"window.rcmFailedWhoami === {failed}")
    kept = json.dumps("couldn’t verify — kept")
    _wait(c, _q("[data-tok-status]", ".textContent") + f" === {kept}")
    c.frames(3)


def test_gl26_g_a_typed_token_whose_check_fails_does_not_wear_the_old_name(tmp_path):
    """GL26 · 결정 827 · M19 빈틈 재확인(7차) — 토큰 창에 다른 토큰(`alice`)을 넣었는데 그 확인이
    네트워크에서 실패하면, 페이지는 확인하지 못한 그 토큰을 받는다. 그 곁에 앞 토큰(`macbook`)의
    이름도 출시 권한도 남지 않는다 — 토큰 단추는 「token (unverified)」 를 말하고 보내기는 꺼진다.
    같은 토큰을 다시 넣어 그 확인이 실패한 경우는 이미 확인된 이름을 그대로 둔다(회귀)."""
    srv = _grant_server(tmp_path)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-golive-typed-fail", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": WHOAMI_HOLD_JS})
            _open_golive_page(c, base, srv, who="macbook")
            _signed_in(c, "macbook")
            _golive_ready_to_type(c)
            _wait(c, _q(GO, ".disabled") + " === false")
            # (1) 같은 토큰을 다시 넣고 그 확인이 실패한다 — 이미 확인된 이름은 그대로다
            _type_token_and_fail_its_check(c, srv.tokens["macbook"], 1)
            tok = c.eval(_q("#tok-btn", ".textContent"))
            assert "macbook" in tok and "token (unverified)" not in tok, tok
            assert c.eval(_q("#tok-btn", ".classList.contains('bad')")) is False
            c.eval("document.getElementById('tok-dialog').close(); true")
            # (2) 다른 토큰(alice)을 넣고 그 확인이 실패한다 — 앞 토큰의 이름이 남지 않는다
            _type_token_and_fail_its_check(c, srv.tokens["alice"], 2)
            tok = c.eval(_q("#tok-btn", ".textContent"))
            assert "macbook" not in tok and "token (unverified)" in tok, tok
            assert c.eval(_q("#tok-btn", ".classList.contains('bad')")) is False
            _wait(c, _q(GO) + " !== null")
            assert c.eval(_q(GO, ".disabled")) is True
            assert "This token cannot go live for app" in c.eval(_q(WHY, ".textContent"))
            assert c.page_errors() == []
    finally:
        srv.close()


# ── 목록 행이 말하는 것: 무엇이 붙잡고 있는가 · 지금 지우는 중인가 ─────────────────────
#
# 둘 다 C 단계 격리 검증이 찾은 것이다. (1) «진행 중» 의 이유가 비활성 버튼의 `title` 에만
# 있으면 키보드·스크린 리더 쓰는 사람은 아무 이유도 못 본다. (2) ASC 버전이 있는 드래프트를
# 버리면 서버는 202 와 잡 번호를 주고 행은 `editing` 그대로 둔다 — 화면이 그 사이 «편집 중 ·
# 열기 · 버리기» 면 누른 사람은 아무 일도 안 일어난 줄 안다.
HOLD_STUB_JS = r"""
(() => {
  const ago = (s) => new Date(Date.now() - s * 1000).toISOString();
  window.rcmVersions = Object.assign({}, window.rcmVersions, {
    drafts: [
      window.rcmDraftRow(7, "1.0.2", "1.0.2", "running",
        { release_id: 12, upload_job_id: 650, last_edit_at: ago(300) }),
      window.rcmDraftRow(8, "1.0.3", "1.0.3", "editing",
        { asc_version_id: "abc123", last_edit_at: ago(200) })] });
  // ASC 버전이 있으면 서버는 `mode=delete` 잡을 내고 202 를 준다 — 행은 아직 살아 있다
  window.rcmStoreApi.versionDiscard = (name, id) => {
    window.rcmStoreCalls.push(["versionDiscard", id]);
    window.rcmVersions = Object.assign({}, window.rcmVersions, {
      drafts: (window.rcmVersions.drafts || []).map((d) =>
        String(d.id) === String(id) ? Object.assign({}, d, { delete_job_id: 88 }) : d) });
    return Promise.resolve({ ok: true, status: 202,
      body: { id: id, job_id: 88, state: "editing" } });
  };
  // 잡이 0 으로 끝나면 서버가 행을 `discarded` 로 닫아 목록에서 빠진다
  window.rcmFinishDelete = (id) => {
    window.rcmVersions = Object.assign({}, window.rcmVersions, {
      drafts: (window.rcmVersions.drafts || []).filter((d) => String(d.id) !== String(id)) });
  };
})();
"""


def test_version_list_names_what_holds_a_draft_and_says_it_is_being_deleted(tmp_path):
    """C 단계 격리 검증 1 · 2 — «진행 중» 인 드래프트는 무엇이 붙잡고 있는지(회차 #12 · 올리는
    작업 #650) 행의 **글자로** 말한다. ASC 버전이 있는 드래프트를 버리면 그 자리에서 «스토어에서
    지우는 중 · 작업 #88» 이 되고 버리기가 닫히며, 잡이 끝나면 30초 새로고침을 기다리지 않고
    목록에서 빠진다."""
    srv = Server(tmp_path, workers=False)
    try:
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        with Chrome(tmp_path / "chrome-holds", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": RELEASE_STUB_JS})
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": HOLD_STUB_JS})
            c.open(base, ready_js=_q('#view-nav a[data-nav="store"]') + " !== null")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            c.open(
                base + "&admin=1#/store/app",
                ready_js=_q('#store [data-vrow="8"]') + " !== null",
            )
            rows = {r["row"]: r for r in c.eval(VERSION_ROWS_JS)}
            # (1) 무엇이 붙잡고 있는지 행의 글자에 있다 — title 에만 있지 않다
            held = rows["7"]
            assert "running · release round #12 · upload job #650" in held["text"], held
            assert c.eval(_q('#store [data-version-discard="7"]', ".disabled")) is True
            # (2) 버리기 → 202 → 그 자리에서 «지우는 중»
            c.eval(_q('#store [data-version-discard="8"]', ".click()"))
            _wait(c, "document.getElementById('version-discard-dialog').open === true")
            c.eval(_q("#version-discard-dialog [data-discard-go]", ".click()"))
            _wait(c, "window.rcmStoreCalls.some(x => x[0] === 'versionDiscard')")
            _wait(c, _q('#store [data-vrow="8"][data-deleting="1"]') + " !== null")
            deleting = [r for r in c.eval(VERSION_ROWS_JS) if r["row"] == "8"][0]
            assert "deleting in the store · job #88" in deleting["text"], deleting
            assert "deleting" in deleting["text"], deleting
            assert c.eval(_q('#store [data-version-discard="8"]', ".disabled")) is True
            # 잡이 끝나면 30초를 기다리지 않고 목록에서 빠진다(짧은 폴링)
            c.eval("window.rcmFinishDelete(8)")
            _wait(c, _q('#store [data-vrow="8"]') + " === null", timeout=15.0)
            assert c.eval(_q('#store [data-vrow="7"]')) is not None, "다른 행은 그대로다"
            assert c.eval(FORBIDDEN_BUTTONS_JS) == []
            assert c.page_errors() == []
    finally:
        srv.close()


# ── M5s G — 큐 아래의 예약 절 · 알림 실패 배지 (`docs/m5s-workplan.md` §4.1 · §4.7) ──


class _FailedNotifier:
    """`server.notify_failures` 만 내는 가짜 — 진짜 훅을 돌리지 않고 배지를 그리게 한다."""

    failures = 2

    def stop(self) -> None:
        pass


# 진짜 서버의 `/api/status` 를 받아서 고친다. `?evil=1` 이면 예약 행과 대기 행에 HTML 이 든 note 의
# 「사람이 할 일」 표식을 단다(예약 행의 표식은 D 가 채우는 키다). `?schederr=1` 이면 예약 조회가
# 실패한 문서다 — 오류 문장은 띄어쓰기 없이 길다(폰 폭에서 옆으로 새는지 본다). `?stuck=1` 이면
# 대기 행 하나가 `stuck` 이다(Needs a look 에 줄이 있다). `?exhausted=1` 이면 최근 목록 맨 앞에
# 반복을 다 쓴 잡 #9901 이 있다.
SCHED_STUB_JS = r"""
(() => {
  const evil = /[?&]evil=1(&|$)/.test(location.search);
  const broken = /[?&]schederr=1(&|$)/.test(location.search);
  const stuck = /[?&]stuck=1(&|$)/.test(location.search);
  const exhausted = /[?&]exhausted=1(&|$)/.test(location.search);
  if (!evil && !broken && !stuck && !exhausted) return;
  const NOTE = '<img src=x onerror="window.__pwned=1">sign in';
  const real = window.fetch.bind(window);
  window.fetch = (url, opts) => real(url, opts).then((r) => {
    if (String(url).indexOf('/api/status') !== 0 || !r.ok) return r;
    return r.json().then((doc) => {
      const pool = doc.pools[0];
      if (broken) {
        pool.scheduled = null;
        pool.scheduled_error = 'sqlite3.OperationalError:' + 'database_is_locked_'.repeat(12);
        pool.scheduled_error_code = null;
      }
      if (stuck) {
        const row = (pool.queue || []).find((r) => r.state === 'queued');
        if (row) {
          row.reason = 'stuck';
          row.estimate = Object.assign({}, row.estimate, { stuck: true });
        }
      }
      if (exhausted && Array.isArray(pool.recent)) {
        pool.recent.unshift({ id: 9901, preset: 'ok', key: 'ok', inputs: {}, state: 'exhausted',
          exit_code: 75, requester: { name: 'alice-laptop', label: 'alice@host' }, joiners: [],
          source: { mode: 'git_ref', repo: 'app', ref: 'main', sha: '1'.repeat(40) },
          created_at: doc.generated_at, started_at: doc.generated_at, finished_at: doc.generated_at,
          job_seconds: 5, summary: null, link: null, artifacts: null, keep: false, shelf: null });
      }
      if (evil) {
        const act = { code: 'login', note: NOTE, at: doc.generated_at };
        (pool.scheduled || []).forEach((row) => { row.reason = 'needs_action'; row.action = act; });
        (pool.queue || []).forEach((row) => {
          if (row.state === 'queued') { row.reason = 'needs_action'; row.action = act; }
        });
      }
      return new Response(JSON.stringify(doc), { status: r.status, headers: r.headers });
    });
  });
})();
"""

SCHED_JS = """
(() => {
  const sec = document.querySelector('#queue [data-scheduled-section]');
  const row = (id) => document.querySelector('#queue [data-scheduled="' + id + '"]');
  const chip = document.querySelector('[data-notify-failures]');
  return {
    title: sec ? sec.querySelector('.pool-h').textContent : null,
    order: [...document.querySelectorAll('#queue [data-scheduled]')]
      .map((el) => Number(el.getAttribute('data-scheduled'))),
    row: row(%(mine)d) ? row(%(mine)d).textContent : null,
    cancelMine: row(%(mine)d) ? row(%(mine)d).querySelectorAll('[data-cancel]').length : null,
    cancelOther: row(%(other)d) ? row(%(other)d).querySelectorAll('[data-cancel]').length : null,
    eta: row(%(mine)d) ? row(%(mine)d).querySelectorAll('.eta, .conf').length : null,
    inQueueTable: document.querySelectorAll(
      '#queue tr[data-job="%(mine)d"], #queue tr[data-job="%(other)d"]').length,
    chip: chip && !chip.hidden ? chip.textContent : null,
    chipTitle: chip ? chip.title : null,
    stuck: document.querySelector('[data-stuck]').textContent,
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  };
})()
"""

EVIL_JS = """
(() => {
  const text = (sel) => {
    const el = document.querySelector(sel);
    return el ? el.textContent : null;
  };
  return {
    imgs: document.querySelectorAll('#queue img, [data-stuck] img').length,
    pwned: window.__pwned === 1,
    sched: text('#queue [data-scheduled="%(mine)d"] .reason'),
    queue: text('#queue tr[data-job="%(queued)d"] td.reason .reason'),
    stuck: text('[data-stuck]'),
  };
})()
"""

EXHAUSTED_ROW_JS = """
(() => {
  const r = document.querySelector(%s);
  const copy = r.querySelector('[data-copy]');
  return { clickable: r.classList.contains('clickable'), toggle: r.getAttribute('data-rtoggle'),
           rerun: copy ? copy.getAttribute('data-copy') : null };
})()
"""


def _submit_tree(srv, token: str, tree_hash: str, **extra: Any) -> int:
    body = {
        "preset": "ok",
        "inputs": {},
        "source": {
            "mode": "tree",
            "repo": "org/app",
            "base_sha": "abc123f",
            "dirty": False,
            "tree_hash": tree_hash,
            "bytes": len(TAR),
        },
        "requester_label": f"{token}@host",
        **extra,
    }
    code, doc = srv.req("POST", "/jobs", token=token, json_body=body)
    assert code == 201, doc
    assert srv.upload(doc["job_id"], token=token)[0] == 200
    return doc["job_id"]


def test_scheduled_section_lists_my_schedule_with_cancel_and_the_header_counts_notify_failures(
    tmp_path,
):
    """예약 절(M5s §4.1) — 시각순 · 내 예약에만 취소 · ETA 없음 · 큐 표에 섞이지 않음. 표식
    note 의 HTML 은 예약 행 · 큐 행 · Needs a look 어디서도 태그가 되지 않는다. 예약 조회가
    실패하면 빨간 띠와 「모른다」 요약이고(#257 검증 P1), 긴 오류 문장이 폰 폭에서 옆으로 새지
    않는다."""
    srv = Server(tmp_path, workers=False)
    jobs: list[tuple[int, str]] = []
    try:
        mine = _submit_tree(srv, "alice", OTHER_TREE, start_in_seconds=3600)
        jobs.append((mine, "alice"))
        other = _submit_tree(srv, "bob", "cd" * 32, start_in_seconds=7200)
        jobs.append((other, "bob"))
        queued = _submit_tree(srv, "alice", "ef" * 32)
        jobs.append((queued, "alice"))
        assert srv.store.get_job(mine).state == "scheduled"
        assert srv.store.get_job(other).state == "scheduled"
        srv.app.notifier = _FailedNotifier()
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        ready = f"document.querySelector('#queue [data-scheduled=\"{mine}\"]') !== null"
        ids = {"mine": mine, "other": other, "queued": queued}
        with Chrome(tmp_path / "chrome-sched", window="1240,900") as c:
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source": SCHED_STUB_JS})
            c.open(base, ready_js=ready)
            anon = c.eval(SCHED_JS % ids)
            # 토큰이 있어야 내 예약의 취소 버튼이 열린다 — 남의 예약에는 없다
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['alice'])})")
            c.open(
                base,
                ready_js=ready + f' && document.querySelector(\'[data-scheduled="{mine}"]'
                " [data-cancel]') !== null",
            )
            withtoken = c.eval(SCHED_JS % ids)
            c.viewport(390, 844, mobile=True)
            time.sleep(0.3)
            narrow = c.eval(SCHED_JS % ids)
            c.call("Emulation.clearDeviceMetricsOverride")
            # note 의 HTML — 세 자리 모두 글자로만 그린다
            c.open(
                base + "&evil=1",
                ready_js=f"document.querySelector('#queue [data-scheduled=\"{mine}\"] .reason')"
                " !== null",
            )
            time.sleep(0.3)
            evil = c.eval(EVIL_JS % ids)
            # Needs a look 의 예약 줄을 누르면 그 예약 행으로 간다
            c.eval(f"document.querySelector('[data-stuck] [data-goto=\"{mine}\"]').click()")
            _wait(c, f"document.querySelector('.schedrow.hl[data-scheduled=\"{mine}\"]') !== null")
            # 예약 조회 실패 — 빈 목록이 아니라 빨간 띠, 요약은 「모른다」
            c.open(
                base + "&schederr=1",
                ready_js="document.querySelector('#queue [data-error=\"scheduled\"]') !== null",
            )
            band = c.eval("document.querySelector('#queue [data-error=\"scheduled\"]').textContent")
            broken = c.eval(SCHED_JS % ids)
            c.viewport(390, 844, mobile=True)
            time.sleep(0.3)
            broken_narrow = c.eval(SCHED_JS % ids)
            c.call("Emulation.clearDeviceMetricsOverride")
            # 예약 조회 실패 + 큐에 확인할 줄 하나 — 그 줄은 그리되 「그 밖에 없다」고 하지 않는다
            c.open(
                base + "&schederr=1&stuck=1",
                ready_js=f"document.querySelector('[data-stuck] [data-goto=\"{queued}\"]')"
                " !== null",
            )
            partial = c.eval("document.querySelector('[data-stuck]').textContent")
            # 반복을 다 쓴 최근 행 — 실패처럼 펼치고 재실행 명령이 있다
            c.open(
                base + "&exhausted=1",
                ready_js="document.querySelector('#recent [data-job=\"9901\"]') !== null",
            )
            ex_row = '#recent .rrow[data-job="9901"]'
            exhausted = c.eval(EXHAUSTED_ROW_JS % json.dumps(ex_row))
            c.eval(f"document.querySelector('{ex_row}').click()")
            _wait(c, f"document.querySelector('{ex_row}').getAttribute('aria-expanded') === 'true'")
            # 내 예약을 취소한다
            c.open(base, ready_js=ready)
            c.eval(f"document.querySelector('[data-scheduled=\"{mine}\"] [data-cancel]').click()")
            _wait(c, "document.getElementById('cancel-dialog').open === true")
            dialog = c.eval("document.querySelector('[data-cancel-body]').textContent")
            c.eval("document.querySelector('[data-cancel-go]').click()")
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and srv.store.get_job(mine).state == "scheduled":
                time.sleep(0.1)
            final = srv.store.get_job(mine).state
            assert c.page_errors() == []
    finally:
        for jid, token in jobs:
            srv.req("POST", f"/jobs/{jid}/cancel", token=token, json_body={})
        srv.close()

    assert anon["title"] == "Scheduled (2)", anon
    assert anon["order"] == [mine, other], "시각순이다"
    assert anon["inQueueTable"] == 0, "예약은 큐 표의 행이 아니다"
    assert anon["cancelMine"] == 0, "토큰 없는 페이지에는 취소 버튼이 없다"
    assert withtoken["cancelMine"] == 1, withtoken
    assert withtoken["cancelOther"] == 0, "남의 예약에는 취소 버튼이 없다"
    for word in (f"#{mine}", "scheduled", "ok", "alice@host", "at ", "start by "):
        assert word in withtoken["row"], (word, withtoken["row"])
    assert withtoken["eta"] == 0, "예약 행에 ETA 를 지어내지 않는다"
    assert withtoken["chip"] == "notify failures 2", withtoken
    assert "server log" in withtoken["chipTitle"], withtoken
    assert narrow["overflow"] <= 0, f"phone width scrolls sideways by {narrow['overflow']}px"
    assert evil["imgs"] == 0 and not evil["pwned"], evil
    for where in ("sched", "queue", "stuck"):
        assert evil[where] and '<img src=x onerror="window.__pwned=1">sign in' in evil[where], (
            where,
            evil,
        )
    assert band.startswith("Scheduled jobs unavailable — sqlite3.OperationalError:"), band
    assert broken["order"] == [], broken
    assert "Nothing needs a look" not in broken["stuck"], broken["stuck"]
    assert "scheduled jobs unavailable" in broken["stuck"], broken["stuck"]
    assert "nothing else needs a look" not in broken["stuck"], broken["stuck"]
    assert f"#{queued}" in partial and "Not responding" in partial, partial
    assert "nothing else needs a look" not in partial, partial
    assert "Nothing needs a look" not in partial, partial
    assert "scheduled jobs unavailable" in partial, partial
    assert exhausted == {"clickable": True, "toggle": "9901", "rerun": "rcm run ok --ref main"}, (
        exhausted
    )
    assert broken_narrow["overflow"] <= 0, (
        f"a long error sentence scrolls the phone sideways by {broken_narrow['overflow']}px"
    )
    assert "will not run at its time" in dialog, dialog
    assert final == "cancelled", final


# ── M15 PR1: 긴 입력(RQ61) ───────────────────────────────────────────────────


def test_rq61_long_inputs_keep_the_page_within_390px(tmp_path):
    """4096 글자 입력을 가진 잡 20개가 큐에 있어도 폰 폭(390px)에서 페이지가 옆으로 새지 않고
    페이지 오류도 없다. 웹 코드는 이 PR 에서 고치지 않는다 — 구현 뒤 바로 초록이어야 한다."""
    srv = Server(tmp_path, workers=False)
    chunky = {
        "name": "chunky",
        "argv": ["sh", "-c", "true"],
        "timeout_seconds": 120,
        "inputs": [{"name": "chunks", "type": "string", "max_length": 4096}],
    }
    jobs: list[int] = []
    try:
        srv.cfg.presets = tuple(parse_preset(p) for p in [chunky])
        srv.app.sampler = FreshStubSampler()
        for n in range(20):
            value = f"{n:02d}" + "x" * 4094  # 공백 없는 한 덩어리 — 가장 잘 새는 모양
            status, body = srv.submit(preset="chunky", inputs={"chunks": value})
            assert status in (200, 201), body
            jobs.append(body["job_id"])
            assert srv.upload(body["job_id"])[0] == 200
        doc = status_until(
            srv,
            lambda d: len(d["pools"][0]["queue"] or []) + len(d["pools"][0]["recent"] or []) >= 20,
            timeout=10.0,
        )
        rows = (doc["pools"][0]["queue"] or []) + (doc["pools"][0]["recent"] or [])
        assert all(len(r["inputs"]["chunks"]) == 4096 for r in rows), "values reach the document"
        with Chrome(tmp_path / "chrome-long", window="900,844") as c:
            c.viewport(390, 844, mobile=True)
            c.open(
                f"http://127.0.0.1:{srv.port}/?poll=1&lang=en",
                ready_js="document.querySelectorAll('[data-job]').length >= 20",
            )
            width = c.eval("window.innerWidth")
            scroll = c.eval("document.documentElement.scrollWidth")
            errors = c.page_errors()
    finally:
        for jid in jobs:
            srv.req("POST", f"/jobs/{jid}/cancel", token="alice", json_body={})
        srv.close()
    assert width == 390, f"viewport is {width}px wide"
    assert scroll <= 390, f"the page is {scroll}px wide at 390px"
    assert errors == [], errors


# ── M15 PR5 — 머신 절이 컴퓨터를 센다 (docs/m15-workplan.md §4.7, RQ62 · RQ63) ──────────────────

M15_ROWS_JS = (
    "({digest: document.querySelector('[data-machines-digest]').textContent,"
    " order: [...document.querySelectorAll('#machines tr[data-machine]')]"
    ".map(t => t.dataset.machine),"
    " same: [...document.querySelectorAll('#machines tr[data-machine]')]"
    ".filter(t => t.querySelector('.msame')).map(t => t.dataset.machine),"
    " text: [...document.querySelectorAll('#machines .msame')].map(e => e.textContent.trim()),"
    " downRow: (() => { const t = document.querySelector("
    "'#machines tr[data-machine=\"build-02\"]');"
    " return t ? {cls: t.classList.contains('down'),"
    " mark: (t.querySelector('.mdown') || {}).textContent} : null; })(),"
    " buttons: Object.fromEntries([...document.querySelectorAll('#machines tr[data-machine]')]"
    ".map(t => [t.dataset.machine,"
    " [...t.querySelectorAll('button[data-recheck]')].map(b => b.dataset.recheck)]))})"
)
M15_READY_JS = "document.querySelectorAll('#machines tr[data-machine]').length === 4"


def _m15_machines_server(tmp_path, remote_url=None):
    """서버 `@local` 과 같은 컴퓨터의 원격 워커 `build-02`, 다른 컴퓨터의 `mac2-worker`, host_key 를
    안 보낸 `mbp` — 머신 넷. 서버는 호출한 쪽이 닫는다."""
    from test_server_m5n import HOST_B, M5nServer

    srv = M5nServer(tmp_path, repo_url=remote_url)
    srv.app.measure_capabilities()
    local_key = srv.app.local_host_key()
    assert local_key != HOST_B
    srv.reported("build-02", host_key=local_key)
    srv.reported("mac2-worker", host_key=HOST_B)
    srv.reported("mbp", host_key=None)
    return srv


def test_rq62_machines_section_counts_computers_and_marks_the_same_computer(tmp_path):
    srv = _m15_machines_server(tmp_path)
    try:
        ms = srv.machines()
        assert len(ms) == 4, sorted(ms)
        assert ms["@local"]["host_key"] == ms["build-02"]["host_key"]
        assert ms["mbp"]["host_key"] == "worker:mbp"
        base = f"http://127.0.0.1:{srv.port}"
        with Chrome(tmp_path / "chrome-rq62", window="1240,1000") as c:
            c.open(f"{base}/", ready_js="document.readyState === 'complete'")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            for lang, head, mark in (
                ("en", "3 computers · 4 workers", "same computer"),
                ("ko", "컴퓨터 3대 · 워커 4개", "같은 컴퓨터"),
            ):
                c.open(f"{base}/?poll=1&lang={lang}", ready_js=M15_READY_JS)
                c.eval("document.getElementById('machines').open = true")
                got = c.eval(M15_ROWS_JS)
                assert got["digest"].startswith(head), (lang, got)
                order = got["order"]
                assert order[order.index("@local") + 1] == "build-02", (lang, order)
                assert got["same"] == ["build-02"], (lang, got)
                assert got["text"] == [mark], (lang, got)
                assert c.page_errors() == []
    finally:
        srv.close()


def test_rq63_a_down_worker_stays_in_its_group_with_its_down_mark_and_recheck(tmp_path):
    from gitrepo import build_remote

    if shutil.which("git") is None:
        pytest.skip("git is not on PATH")
    root = tmp_path / "remote"
    root.mkdir()
    remote = build_remote(root)
    srv = _m15_machines_server(tmp_path, remote.url)
    try:
        srv.app.sweep_checks()
        with_checks = {mid for mid, m in srv.machines().items() if m["checks"]}
        assert with_checks, "no machine has a check — the recheck assertions would be empty"
        srv.clock.advance(srv.cfg.server.worker_timeout_seconds + 1)
        from test_server_m5n import HOST_B

        srv.reported("mac2-worker", host_key=HOST_B)
        srv.reported("mbp", host_key=None)
        assert srv.machines()["build-02"]["alive"] is False
        base = f"http://127.0.0.1:{srv.port}"
        with Chrome(tmp_path / "chrome-rq63", window="1240,1000") as c:
            c.open(f"{base}/", ready_js="document.readyState === 'complete'")
            c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
            c.open(f"{base}/?poll=1&lang=en", ready_js=M15_READY_JS)
            c.eval("document.getElementById('machines').open = true")
            got = c.eval(M15_ROWS_JS)
            order = got["order"]
            assert order[order.index("@local") + 1] == "build-02", got
            assert got["same"] == ["build-02"], got
            assert got["downRow"] and got["downRow"]["cls"] is True, got
            assert (got["downRow"]["mark"] or "").strip() == "down", got
            for mid, found in got["buttons"].items():
                assert found == ([mid] if mid in with_checks else []), (mid, got["buttons"])
            assert got["digest"].startswith("3 computers · 4 workers"), got["digest"]
            assert c.page_errors() == []
    finally:
        srv.close()
