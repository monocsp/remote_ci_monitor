"""M5w 문서 잠금 — 같은 망 기기 찾기와 웹에서 연결(docs/m5w-workplan.md §5 · §7 LF60).

PR1 이 놓은 뼈대다. 뒤 PR(PR2 기기 · PR3 서버 · PR4 웹 · PR5 문서)이 이 파일에 시험을 더한다.
문서가 코드와 같은 이름을 쓰고 같은 약속을 하는지 본다. 이름은 코드에서 읽는다. 문서의 글자를
시험에 다시 적어 두면 코드가 바뀌어도 둘이 함께 맞는 것처럼 보이기 때문이다.
"""

from __future__ import annotations

import re
from pathlib import Path

from remote_ci_monitor.core.mdns import KNOCK_SERVICE, SERVICE

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = (ROOT / "CHANGELOG.md").read_text()


def section(text: str, heading: str) -> str:
    """`heading` 제목(##~####) 아래부터 다음 제목 앞까지."""
    m = re.search(rf"^#{{2,4}} {re.escape(heading)}\s*$", text, re.M)
    assert m, f"no heading {heading!r}"
    rest = text[m.end() :]
    nxt = re.search(r"^#{2,4} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def flat(text: str) -> str:
    return " ".join(text.split())


def short(service: str) -> str:
    """`_rcm-knock._tcp.local.` → 문서가 쓰는 꼴 `_rcm-knock._tcp`."""
    return service.removesuffix(".local.")


# ── PR1 와이어 ─────────────────────────────────────────────────────────────


def test_changelog_names_the_knock_service_apart_from_the_server_service():
    """CHANGELOG 는 대기 기기의 mDNS 서비스 이름을 코드와 같게 적고, 서버 광고가 그대로라고
    말한다(§4.7 「서버 mDNS 광고」 · 「새 mDNS 서비스」)."""
    body = flat(CHANGELOG)
    assert f"`{short(KNOCK_SERVICE)}`" in body
    assert short(KNOCK_SERVICE) != short(SERVICE)
    assert f"The server's own `{short(SERVICE)}` advertisement keeps the same bytes." in body
