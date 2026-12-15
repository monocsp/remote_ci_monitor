"""같은 망의 다른 메인 시험(M9 PR6)의 공용 도구 — 찾기 · hello · health · 노크 대역.

명세는 docs/m9-workplan.md §4.8. 실제 망 · mDNS · 8787 에는 닿지 않는다(대역만 쓴다). 시간은
`srv.clock.advance()` 로만 민다.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from remote_ci_monitor.core.mdns import Found
from remote_ci_monitor.mdns import ServerSearch

OTHER = "http://192.0.2.9:8787"
OWN_NAME = "me"


def found(name: str, *, ip: str = "192.0.2.9", port: int = 8787) -> Found:
    return Found(name=name, host=f"{name}.local.", port=port, ips=(ip,), version="0.17.0")


class Net:
    """찾기 · hello · health 대역 — 부른 횟수와 인자를 기록한다."""

    def __init__(self) -> None:
        self.found: list[Found] = []
        self.error: str | None = None
        self.searches = 0
        self.hellos: list[tuple[str, str]] = []
        self.verdicts: dict[str, str] = {}
        self.healths: dict[str, Any] = {}
        self.health_calls: list[str] = []

    def search(self) -> ServerSearch:
        self.searches += 1
        return ServerSearch(found=tuple(self.found), error=self.error)

    def hello(self, url: str, pair_id: str, k: bytes, **kw: Any) -> Any:
        self.hellos.append((url, pair_id))
        return SimpleNamespace(verdict=self.verdicts.get(url, "mismatch"))

    def health(self, url: str) -> Any:
        self.health_calls.append(url)
        return self.healths.get(url)

    def plug(self, app: Any) -> None:
        app.coord_search_fn = self.search
        app.coord_hello_fn = self.hello
        app.coord_health_fn = self.health


class Knock:
    """노크 대역 — `(to_url, show, cancelled)` 로 불려 코드를 보인 뒤 받은 설정을 돌려준다."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.doc: dict[str, Any] = {
            "name": "me-worker",
            "pool": "default",
            "presets_count": 3,
            "token": "T" * 43,
            "pair_secret": "a" * 32 + ":" + "b" * 64,
        }
        self.code = "ABCD-EFGH"
        #: 코드를 보인 직후에 부르는 함수(그 순간의 서버 상태를 시험이 읽는다)
        self.on_show: Any = None
        #: 있으면 노크가 이 예외로 끝난다
        self.fail: BaseException | None = None

    def __call__(self, to_url: str, show: Any, cancelled: Any) -> dict[str, Any]:
        self.calls.append(to_url)
        show(self.code)
        if self.on_show is not None:
            self.on_show()
        if self.fail is not None:
            raise self.fail
        return dict(self.doc)
