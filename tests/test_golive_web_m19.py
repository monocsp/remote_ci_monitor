"""M19 PR C — 웹의 출시 예약 영역이 403 에 토큰을 지우지 않는다(docs/m19-workplan.md §4.9 · GL40).

`goliveGo` 가 거절의 상태 코드로 무엇을 할지는 순수 함수 `goliveRefusalAction` 이 정한다(결정
824). 401 은 토큰이 죽었다는 답이라 잊고, 403 은 이 토큰에 출시 권한이 없다는 답이라 토큰을 두고
권한을 다시 읽는다. 이 파일은 그 함수를 진짜 `app.js` 로 부르고, 변이 `m19-web-403-drops-token`
항목이 그 함수의 403 갈래를 가리키며 `tests/web/golive.test.js` 를 빨갛게 하는지 본다. node 가
없으면 건너뛴다(선례 tests/test_hold_display_m5tb.py). 문서는 읽지 않는다.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "src" / "remote_ci_monitor" / "web"
NODE_TEST = "tests/web/golive.test.js"
MUTANT = "m19-web-403-drops-token"

_ACTIONS = """
globalThis.window = globalThis;
const rcm = require(process.argv[1]);
const f = rcm.store && rcm.store.goliveRefusalAction;
const out = typeof f !== "function" ? null
  : [401, 403, 409, 500, 0, null].map((s) => [s, f(s)]);
process.stdout.write(JSON.stringify(out));
"""


def node() -> str:
    found = shutil.which("node")
    if found is None:
        pytest.skip("node is not installed — the web half runs in tests/web (node --test)")
    return found


def refusal_actions(app: Path) -> object:
    out = subprocess.run(
        [node(), "-e", _ACTIONS, str(app)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert out.returncode == 0, out.stderr[-800:]
    return json.loads(out.stdout)


def mutants() -> dict:
    spec = importlib.util.spec_from_file_location(
        "mutcheck_m19_web", ROOT / "scripts" / "mutcheck.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return {m.name: m for m in module.MUTANTS}


def copy_web_tree(dst: Path) -> Path:
    """`tests/web/golive.test.js` 가 상대 경로로 읽는 것만 옮긴 나무 — 시험과 도우미, 웹 폴더."""
    (dst / "tests" / "web").mkdir(parents=True)
    for name in ("golive.test.js", "helpers.js"):
        shutil.copy(ROOT / "tests" / "web" / name, dst / "tests" / "web" / name)
    shutil.copytree(WEB, dst / "src" / "remote_ci_monitor" / "web")
    return dst / "src" / "remote_ci_monitor" / "web" / "app.js"


def run_node_test(tree: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [node(), "--test", str(tree / NODE_TEST)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
        cwd=tree,
    )


def test_gl40_a_403_keeps_the_token_and_a_401_forgets_it():
    """GL40 · 결정 809 · 824 — 진짜 `app.js` 의 `goliveRefusalAction` 이 401 은 `forget`, 403 은
    `reread`, 그 밖은 `none` 이다. 403 에 `forget` 이면 권한이 없다는 답 하나에 브라우저가
    로그아웃된다."""
    assert refusal_actions(WEB / "app.js") == [
        [401, "forget"],
        [403, "reread"],
        [409, "none"],
        [500, "none"],
        [0, "none"],
        [None, "none"],
    ]


def test_gl40_the_mutant_turns_403_into_forget_and_the_node_test_kills_it(tmp_path):
    """GL40 — 변이 항목은 `app.js` 의 403 갈래 한 줄(파일에 한 번)을 바꾸고 node 로 도는
    `tests/web/golive.test.js` 를 가리킨다. 그 줄을 바꾼 사본에서 403 은 `forget` 이 되고 node
    시험이 빨개진다. 바꾸지 않은 사본에서는 같은 node 시험이 초록이다."""
    by_name = mutants()
    assert MUTANT in by_name, sorted(n for n in by_name if n.startswith("m19-"))
    mutant = by_name[MUTANT]
    assert mutant.path == "src/remote_ci_monitor/web/app.js"
    assert mutant.runner == "node"
    assert tuple(mutant.tests) == (NODE_TEST,)
    source = (WEB / "app.js").read_text(encoding="utf-8")
    assert source.count(mutant.old) == 1
    assert "goliveRefusalAction" in source[: source.index(mutant.old)].rsplit("function ", 1)[1]

    control = tmp_path / "control"
    copy_web_tree(control)
    green = run_node_test(control)
    assert green.returncode == 0, green.stdout[-1500:]

    bitten = tmp_path / "mutant"
    app = copy_web_tree(bitten)
    app.write_text(source.replace(mutant.old, mutant.new, 1), encoding="utf-8")
    assert dict(map(tuple, refusal_actions(app)))[403] == "forget"
    red = run_node_test(bitten)
    assert red.returncode != 0, red.stdout[-1500:]
    assert "GL40" in red.stdout
