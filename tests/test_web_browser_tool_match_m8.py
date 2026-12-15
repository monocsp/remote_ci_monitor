"""M8 PR2 — 기계 절의 「코디네이터와 맞는가」 태그(docs/m8-workplan.md §4.4 · IN96 · IN97).

앞쪽은 node 로 app.js 의 순수 함수를 부른다(`tests/web/tool_match_m8.test.js` 가 같은 함수를 더
넓게 잠그고, 여기서는 행마다 명세의 「확인할 결과」 하나씩을 파이썬 쪽에서 다시 단언한다 —
scenario_trace 는 파이썬 시험만 읽는다). node 가 없으면 그 시험만 skip 이다.

뒤쪽은 진짜 Chrome(CDP)이 그린 DOM 이다. 서버는 `fake_rcm_http.FakeRcm` 이 **패키지의 web/ 파일**과
손으로 쓴 `/api/status` · `/api/machines` 를 내준다(`test_web_layout_m5n` 과 같은 방법). 운영 8787
에는 붙지 않는다. Chrome 이 없으면 skip, `RCM_CHROME` 이 있는데 못 찾으면 실패다(`test_web_browser`
의 규칙).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from fake_rcm_http import FakeRcm
from test_web_browser import CHROME, CHROME_REQUIRED, Chrome
from test_web_layout_m5n import (
    FIXTURE_NOW,
    FIXTURES,
    OPEN_JS,
    WEB,
    ready,
    shifted,
    status_doc,
    url,
)

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "src" / "remote_ci_monitor" / "web" / "app.js"
REF = "Flutter 3.47.8 • channel stable"
OLD = "Flutter 3.41.9 • channel stable"

needs_chrome = pytest.mark.skipif(
    CHROME is None and not CHROME_REQUIRED, reason="no Chrome binary found (set RCM_CHROME)"
)

# ── node 로 순수 함수 부르기 ──────────────────────────────────────────────────

_NODE_DRIVER = r"""
globalThis.window = globalThis;
const rcm = require(process.argv[1]);
const doc = JSON.parse(process.argv[2]);
const lang = process.argv[3];
const out = {};
for (const r of rcm.machineRows(doc, false, lang)) {
  out[r.id] = { fingerprint: r.fingerprint, parts: r.fingerprintParts };
}
process.stdout.write(JSON.stringify(out));
"""


def node_rows(doc: dict[str, Any], lang: str = "ko") -> dict[str, Any]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed — the web half runs in tests/web (node --test)")
    done = subprocess.run(
        [node, "-e", _NODE_DRIVER, str(APP), json.dumps(doc), lang],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    return json.loads(done.stdout)


def probe(state: str, value: str | None, match: str | None = None) -> dict[str, Any]:
    p: dict[str, Any] = {"state": state, "value": value, "previous": None}
    if match is not None:
        p["coordinator_match"] = match
    return p


def machine(id_: str, kind: str, probes: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": id_,
        "display_name": id_,
        "kind": kind,
        "pool": "default",
        "alive": True,
        "lanes": 1,
        "host_label": id_,
        "fingerprint": {"hash": "x", "probes": probes},
        "presets": {},
        "checks": [],
    }


def doc_of(keyed: bool) -> dict[str, Any]:
    """IN95 의 문서: `@local` + A 같음 · B 다름 · C 오류 · D 없음 · E 해당 없음."""

    def k(word: str) -> str | None:
        return word if keyed else None

    return {
        "generation": "1:0",
        "machines": [
            machine("@local", "local", {"xc": probe("ok", REF)}),
            machine("a-same", "remote", {"xc": probe("ok", REF, k("same"))}),
            machine("b-differs", "remote", {"xc": probe("ok", OLD, k("differs"))}),
            machine("c-error", "remote", {"xc": probe("error", "exit 1", k("uncompared"))}),
            machine("d-missing", "remote", {"xc": probe("missing", None, k("missing"))}),
            machine("e-notneeded", "remote", {"xc": probe("ok", "Flutter 3.0.0", k("not_needed"))}),
        ],
    }


def tag(rows: dict[str, Any], id_: str) -> dict[str, Any] | None:
    return rows[id_]["parts"][0]["tag"]


def test_in96_the_tag_words_and_the_two_values_in_the_title():
    # IN96 — A 「일치」, B 「불일치」(두 값이 제목에), C 「견주지 못함」
    ko = node_rows(doc_of(True), "ko")
    assert ko["a-same"]["fingerprint"] == "xc 3.47.8 (일치)"
    assert ko["b-differs"]["fingerprint"] == "xc 3.41.9 (불일치)"
    assert ko["c-error"]["fingerprint"] == "xc exit 1 (견주지 못함)"
    assert tag(ko, "b-differs")["title"] == f"이 컴퓨터 {OLD}, 메인 {REF}"
    en = node_rows(doc_of(True), "en")
    assert en["a-same"]["fingerprint"] == "xc 3.47.8 (same as coordinator)"
    assert en["b-differs"]["fingerprint"] == "xc 3.41.9 (differs from coordinator)"
    assert tag(en, "b-differs")["title"] == f"here {OLD}, coordinator {REF}"


def test_in96_a_missing_probe_keeps_the_old_word_and_not_needed_has_no_tag():
    # IN96 — D 는 기존 「없음」 상태 글만, E 는 태그 없음
    ko = node_rows(doc_of(True))
    assert ko["d-missing"]["fingerprint"] == "xc 없음" and tag(ko, "d-missing") is None
    assert ko["e-notneeded"]["fingerprint"] == "xc 3.0.0" and tag(ko, "e-notneeded") is None
    assert ko["@local"]["fingerprint"] == "xc 3.47.8" and tag(ko, "@local") is None


def test_in96_nothing_but_same_is_drawn_as_a_match_in_either_language():
    # IN96 — `same` 이 아닌 값이 「일치」 로 그려지는 곳이 0
    for lang, word in (("ko", "일치"), ("en", "same as coordinator")):
        rows = node_rows(doc_of(True), lang)
        drawn = {
            name
            for name, r in rows.items()
            if word in r["fingerprint"] and "불일치" not in r["fingerprint"]
        }
        assert drawn == {"a-same"}, (lang, drawn)


def test_in97_a_document_without_coordinator_match_draws_no_tag():
    # IN97 — 옛 서버의 문서: 태그가 없고 글은 예전 그대로다
    rows = node_rows(doc_of(False))
    for name, r in rows.items():
        assert all(part["tag"] is None for part in r["parts"]), name
        assert "일치" not in r["fingerprint"] and "견주지" not in r["fingerprint"], r
    assert rows["a-same"]["fingerprint"] == "xc 3.47.8"
    assert rows["b-differs"]["fingerprint"] == "xc 3.41.9"


# ── 진짜 Chrome ──────────────────────────────────────────────────────────────


def machines_with_tags(keyed: bool) -> dict[str, Any]:
    """`machines-m5n.json` 에 `coordinator_match` 를 얹는다(레인 있는 서버가 줄 모양).

    mac2-worker: xcode 같음 · flutter 다름(3.41.9). mbp: xcode 이 컴퓨터에서 오류(견주지 못함) ·
    flutter 없음 · java 는 이 풀에 필요 없음."""
    doc = json.loads((FIXTURES / "machines-m5n.json").read_text())
    by = {m["id"]: m for m in doc["machines"]}
    mac2, mbp = by["mac2-worker"]["fingerprint"]["probes"], by["mbp"]["fingerprint"]["probes"]
    mac2["xcode"]["coordinator_match"] = "same"
    mac2["flutter"] = {"state": "ok", "value": OLD, "coordinator_match": "differs"}
    mbp["xcode"] = {"state": "error", "value": "exit 1", "coordinator_match": "uncompared"}
    mbp["flutter"]["coordinator_match"] = "missing"
    mbp["java"] = {"state": "ok", "value": "openjdk 17", "coordinator_match": "not_needed"}
    if not keyed:
        for m in by.values():
            for p in m["fingerprint"]["probes"].values():
                p.pop("coordinator_match", None)
    return doc


@pytest.fixture
def make_page() -> Iterator[Any]:
    servers: list[FakeRcm] = []

    def make(keyed: bool) -> FakeRcm:
        srv = FakeRcm(static_dir=WEB)
        servers.append(srv)
        delta = datetime.now(UTC).replace(microsecond=0) - FIXTURE_NOW
        srv.route("GET", "/api/status", shifted(status_doc(), delta))
        srv.route("GET", "/api/machines", shifted(machines_with_tags(keyed), delta))
        srv.route("GET", "/api/whoami", {"error": "no token"}, status=401)
        return srv

    yield make
    for srv in servers:
        srv.close()


TAGS_JS = """
(() => {
  const out = {};
  for (const tr of document.querySelectorAll('#machines tr[data-machine]')) {
    out[tr.getAttribute('data-machine')] = {
      tags: [...tr.querySelectorAll('.mfp .ptag')].map((t) => ({
        text: t.textContent, match: t.getAttribute('data-match'), title: t.getAttribute('title'),
      })),
      cell: tr.querySelector('.mfp').textContent,
    };
  }
  return out;
})()
"""


@needs_chrome
def test_in96_the_tags_are_drawn_in_the_machine_table_with_the_two_values_in_the_title(
    make_page, tmp_path
):
    page = make_page(True)
    with Chrome(tmp_path / "chrome-m8-tags", window="1240,900") as c:
        c.open(url(page, "ko"), ready_js=ready("ko"))
        assert c.eval(OPEN_JS) is True
        got = c.eval(TAGS_JS)
    mac2 = got["mac2-worker"]
    assert [(t["text"], t["match"]) for t in mac2["tags"]] == [
        ("일치", "same"),
        ("불일치", "differs"),
    ]
    assert mac2["tags"][1]["title"] == f"이 컴퓨터 {OLD}, 메인 {REF}"
    mbp = got["mbp"]
    # xcode 는 이 컴퓨터에서 오류라 견주지 못함, flutter 는 없음이라 태그 없이 「없음」 만,
    # java 는 이 풀에 필요 없어 태그 없음
    assert [(t["text"], t["match"]) for t in mbp["tags"]] == [("견주지 못함", "uncompared")]
    assert "이 컴퓨터에서 재지 못했습니다" in mbp["tags"][0]["title"]
    assert "flutter 없음" in mbp["cell"] and "java openjdk" in mbp["cell"], mbp["cell"]
    assert got["@local"]["tags"] == []


@needs_chrome
def test_in97_an_older_servers_document_draws_no_tag_on_the_page(make_page, tmp_path):
    page = make_page(False)
    with Chrome(tmp_path / "chrome-m8-old", window="1240,900") as c:
        c.open(url(page, "ko"), ready_js=ready("ko"))
        assert c.eval(OPEN_JS) is True
        got = c.eval(TAGS_JS)
    assert {name: row["tags"] for name, row in got.items()} == {
        "@local": [],
        "mac2-worker": [],
        "mbp": [],
    }
    assert "일치" not in "".join(row["cell"] for row in got.values())
