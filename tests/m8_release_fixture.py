"""M8 PR5 — 가짜 릴리스와 시험 서버의 대역(docs/m8-workplan.md §4.7 · §4.8 · §7.3).

진짜 GitHub 에 닿지 않는다. 설치 프로그램은 자산을 `Env.release_asset(version, name)` 로 받으므로
시험은 그 자리에 `Release.fetch` 를 끼운다.
"""

from __future__ import annotations

import hashlib

TARGET = "aarch64-apple-darwin"
RCMW_ASSET = f"rcmw-{TARGET}"
#: M17 R3 — 릴리스는 Windows 판(`rcmw.exe`)도 싣는다. 설치기는 둘 다 둔다
WIN_TARGET = "x86_64-pc-windows-msvc"
WIN_ASSET = f"rcmw-{WIN_TARGET}.exe"
SUMS_ASSET = "SHA256SUMS"


class Release:
    """가짜 릴리스들 — `(판, 자산 이름)` → 바이트. 받은 요청을 순서대로 기억한다."""

    def __init__(self) -> None:
        self.assets: dict[tuple[str, str], bytes] = {}
        self.requests: list[tuple[str, str]] = []

    def publish(
        self,
        version: str,
        rcmw: bytes = b"fake rcmw binary",
        *,
        bad_sum: bool = False,
        windows: bool = True,
    ) -> bytes:
        """한 판의 `rcmw` 와 `SHA256SUMS` 를 올린다. `bad_sum` 이면 합이 바이트와 다르다. `windows`
        면 Windows 판(`rcmw.exe`)과 그 줄도 올린다 — 끄면 Windows 판을 싣기 전의 릴리스다."""
        sha = hashlib.sha256(rcmw).hexdigest()
        line = "0" * 64 if bad_sum else sha
        self.assets[(version, RCMW_ASSET)] = rcmw
        sums = f"{line}  {TARGET}/rcmw\n"
        if windows:
            win_body = rcmw + b"-windows"
            self.assets[(version, WIN_ASSET)] = win_body
            win = "0" * 64 if bad_sum else hashlib.sha256(win_body).hexdigest()
            sums += f"{win}  {WIN_TARGET}/rcmw.exe\n"
        self.assets[(version, SUMS_ASSET)] = sums.encode()
        return rcmw

    def fetch(self, version: str, name: str) -> bytes | None:
        self.requests.append((version, name))
        return self.assets.get((version, name))

    def asked_for(self, version: str) -> list[str]:
        return [name for v, name in self.requests if v == version]
