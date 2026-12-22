"""M5y 실기 — docs/m5y-workplan.md §7.1 의 PR7 (live) 행을 이 Windows 에서 진짜로 돌린다(§7.4).

시험 서버는 이 컴퓨터의 WSL 에, 워커와 클라이언트는 Windows 에 뜬다. pytest 는 부르지 않는다.

    .venv/Scripts/python.exe scripts/acceptance/m5y_live.py              # 전부(10 분쯤)
    … --only NW5,NW60                                                    # 그 행이 든 시나리오만
    … --list                                                             # 행의 표
    … --distro NAME --wsl-python PATH --port N --old-port N --dir DIR

`--wsl-python` 은 pytest 가 있는 파이썬이다(NW64 가 `tests/test_web_browser.py` 의 CDP Chrome 을
쓴다). 서버는 HEAD 의 git archive 를 WSL 의 새 폴더에 풀어 돌리므로 `src/` 에 커밋하지 않은 것이
있으면 멈춘다. 새 head 에서는 같은 한 줄을 다시 치면 된다.

지키는 것:
  - 포트는 8790 ~ 8899 의 빈 것이다. 8787 은 거절한다. 서버는 127.0.0.1 에만 열고 알리지 않는다.
  - 시험 폴더는 Windows 쪽과 WSL 쪽 모두 새로 만든다(`rcm-devtest-m5y-…`). 지우지 않고 끝에 이름을
    찍는다. 토큰은 환경 변수로만 가고 `out/` 에는 없다(OUT-CLEAN 이 본다).
  - 프로세스는 이 스크립트가 띄운 핸들로만 끝낸다. 이름으로 찾지 않는다. Windows 쪽은 모두 이
    프로세스의 Job Object 안에 있고 서버는 이 프로세스의 파이프에 묶여 있어, 어떻게 멈춰도 같이
    끝난다. 워커는 venv 의 중간 실행 파일 없이 띄워 핸들이 곧 워커다(M1b).
  - 등록 · 레지스트리 · 방화벽 · 관리자 승인이 필요한 일은 하지 않는다. 오너가 곁에 있어야 하는 행은
    할 일만 찍는다.
  - 증거 글에서 계정 · 컴퓨터 이름 · 폴더 · SID · 주소를 자리표시자로 바꾼다.

판정은 결과가 닿는 자리에서 한다: 잡 문서의 마지막 상태, 이벤트, 종료 코드, 로그의 sha256, 페이지.
시간이 모자라 실패한 시나리오만 한 번 더 돌고, 그랬다고 적는다.
종료 코드: FAIL 이 있으면 1, 시작 전 검사에서 멈추면 2, 판정하지 못한 행(—)이 있으면 3, 아니면 0.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NoReturn

ROOT = Path(__file__).resolve().parents[2]
UNKNOWN = "—"
PORTS = range(8790, 8900)
OLD_TAG = "v0.15.1"
NAME = "rcm-devtest-m5y-"
POOL = "m5y"  # 시나리오는 하나씩 돌고 워커도 한 번에 하나다
GRACE = 90  # disconnect_grace_seconds — 하한 max(10, 2 + 50) + 35 = 87 위
TERMINAL = ("succeeded", "failed", "timed_out", "cancelled", "lost")

ROWS = {
    "NW4": "일반 잡이 도는 중에 워커만 강제로 끝내고 유예 안에 다시 띄운다",
    "NW5": "워커가 돌아오지 않는다",
    "NW7": "표식 잡이 도는 중에 워커를 강제로 끝내고 다시 띄운다",
    "NW11": "콘솔의 rcm run 에 Ctrl-C",
    "NW13": "짝짓기 코드를 프롬프트에 친다",
    "NW20": "한글과 빈칸이 있는 데이터 폴더, 입력 k=값",
    "NW25": "클라이언트 명령과 --help, rcm worker --check 를 하나씩",
    "NW28": f"이 빌드의 클라이언트와 {OLD_TAG} 서버",
    "NW60": "표식 잡의 워커를 강제로 끝낸 뒤 같은 그룹의 다음 잡",
    "NW61": "서버가 꺼진 동안 잡이 끝난다",
    "NW62": "50 MB 와 UTF-8 이 아닌 바이트를 찍는 잡",
    "NW64": "웹의 Windows 워커(390 px · 데스크톱)",
    "NW65": "터미널의 워커에 Ctrl-Break",
}
OWNER = {
    "NW63": "관리자 창에서 시험용 이름의 부팅 작업을 등록하고, 작업이 띄운 워커를 강제로 끝낸다. "
    "10 초 이상 30 초 안에 `rcm machines` 에 레인이 다시 보이면 통과다",
    "NW87": "그 작업이 있는 PC 를 다시 시작하고 로그인하지 않는다. 다른 컴퓨터의 `rcm machines` 에 "
    "5 분 안에 레인이 보이면 통과다",
    "NW88": "그 워커가 잡을 도는 중에 로그오프한다. 잡이 succeeded, `rcm wait` 가 0 이면 통과다",
    "NW89": "그 워커가 도는 잡을 `rcm cancel` 한다. 잡이 Ctrl-Break 를 받고 적은 파일이 있고 "
    "`grace_seconds` + 5 초 안에 잡의 프로세스가 0 이면 통과다",
    "NW90": "빠른 시작이 켜진 PC 를 「종료」하고 켠 뒤 로그인하지 않는다. 다른 컴퓨터의 "
    "`rcm machines` 에 5 분 안에 레인이 보이면 통과다",
}
LATER = {
    "NW104": "PR8",
    "NW105": "PR8",
    "NW106": "PR8",
    "NW117": "PR9",
    "NW120": "PR9",
    "NW123": "PR8",
}

#: 잡이 돌리는 파일. 찍은 바이트 전부의 sha256 을 `M5Y_OUT` 에 남긴다 — 로그와 견줄 원본이다.
JOB_PY = r"""
import hashlib, os, pathlib, sys, time

out, job = pathlib.Path(os.environ["M5Y_OUT"]), os.environ["RCM_JOB_ID"]
mode, arg = sys.argv[1], (sys.argv[2:] or [""])[0]
seen = hashlib.sha256()


def say(data):
    data = data if isinstance(data, bytes) else data.encode("utf-8")
    seen.update(data + b"\n")
    sys.stdout.buffer.write(data + b"\n")


def flush():
    sys.stdout.buffer.flush()


with open(out / f"{job}.ran", "a") as f:
    f.write("ran\n")
(out / f"{job}.pid.part").write_text(str(os.getpid()))
(out / f"{job}.pid.part").replace(out / f"{job}.pid")
if mode == "tick":
    for i in range(int(arg)):
        say(f"tick {i}")
        flush()
        time.sleep(1)
elif mode == "where":
    say("cwd=" + os.getcwd())
    say("k=" + os.environ["RCM_INPUT_K"])
    pathlib.Path("결과 파일.txt").write_text("결과\n", encoding="utf-8")
elif mode == "fail":
    say("boom")
    flush()
    sys.exit(7)
elif mode == "act":
    say("::rcm::action::login::sign in")
    flush()
    time.sleep(20)
elif mode == "late":
    for i in range(2000):
        say(b"%04d \xff\xfe\xb0\xa1 " % i + "가".encode())
        if i % 200 == 199:
            flush()
            time.sleep(1)
elif mode == "big":
    line = b"\x80\xff\xb0\xa1" + b"x" * 1012
    for i in range(int(arg) * 1024):
        say(b"%07d" % i + line)
    say(b"last line")
flush()
(out / f"{job}.sha").write_text(seen.hexdigest())
"""


#: 그래픽 카드를 바쁘게 하는 페이지(NW64). 쉬는 카드는 0% 에 머물러 값이 변하는지 볼 수 없다
GPU_PAGE = """<canvas id=c width=1600 height=1200></canvas><script>
const g = c.getContext('webgl', {powerPreference: 'high-performance'}), p = g.createProgram();
for (const [type, text] of [
  [g.VERTEX_SHADER, 'attribute vec2 a; void main() { gl_Position = vec4(a, 0., 1.); }'],
  [g.FRAGMENT_SHADER, `precision highp float; uniform float t; void main() { float v = t;
    for (int i = 0; i < 400; i++) {
      v = sin(v + gl_FragCoord.x * .01) + cos(v * 1.1 + gl_FragCoord.y * .01);
    }
    gl_FragColor = vec4(v); }`],
]) {
  const s = g.createShader(type);
  g.shaderSource(s, text); g.compileShader(s); g.attachShader(p, s);
}
g.linkProgram(p); g.useProgram(p); g.bindBuffer(g.ARRAY_BUFFER, g.createBuffer());
g.bufferData(g.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), g.STATIC_DRAW);
g.enableVertexAttribArray(0); g.vertexAttribPointer(0, 2, g.FLOAT, false, 0, 0);
const u = g.getUniformLocation(p, 't');
const draw = n => {
  g.uniform1f(u, n); g.drawArrays(g.TRIANGLES, 0, 3); requestAnimationFrame(draw);
};
draw(0);
</script>"""


class OutOfTime(Exception):
    """기다리던 것이 시간 안에 오지 않았다 — 한 번 더 돈다."""


class CannotJudge(Exception):
    """하네스나 이 컴퓨터의 사정으로 판정하지 못했다."""


# ── 순수한 것 ────────────────────────────────────────────────────────────────


def server_problem(url: str) -> str | None:
    """시험 서버 주소로 쓸 수 없는 이유. 이 컴퓨터의 시험 포트만 받는다."""
    try:
        parts = urllib.parse.urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return "not a URL"
    if parts.scheme != "http" or host != "127.0.0.1" or parts.username or parts.password:
        return "the test server is http://127.0.0.1:<port> on this computer"
    if port not in PORTS:
        return f"port {port} is not a test port ({PORTS.start}-{PORTS.stop - 1}, never 8787)"
    return None


def exit_code(verdicts: Iterable[str]) -> int:
    found = list(verdicts)
    if "FAIL" in found:
        return 1
    return 0 if found and set(found) == {"PASS"} else 3


def clean(text: str, words: Mapping[str, str]) -> str:
    """`words` 의 낱말(경로는 빗금의 세 꼴, 대소문자 무시), SID, 다른 컴퓨터의 주소를 지운다."""
    for word, label in sorted(words.items(), key=lambda kv: -len(kv[0])):
        for form in {word, word.replace("\\", "/"), word.replace("\\", "\\\\")}:
            text = re.sub(re.escape(form), lambda _m, label=label: label, text, flags=re.I)
    text = re.sub(r"\bS-1-5-21(?:-\d+)+", "<SID>", text)
    return re.sub(r"\b(?!127\.)(?:\d{1,3}\.){3}\d{1,3}\b", "<주소>", text)


class Report:
    """행 → (판정, 증거). 한 번 적은 FAIL 은 덮이지 않는다."""

    def __init__(self, words: Mapping[str, str] | None = None) -> None:
        self.rows: dict[str, tuple[str, str]] = {}
        self.words = dict(words or {})
        self.note = ""

    def row(self, name: str, ok: bool | None, evidence: str) -> None:
        verdict = UNKNOWN if ok is None else "PASS" if ok else "FAIL"
        if self.rows.get(name, ("", ""))[0] == "FAIL":
            return
        said = clean(self.note + " ".join(evidence.split()), self.words)
        self.rows[name] = (verdict, said)
        print(f"{verdict:5}{name:6}{said}", flush=True)


def drive(names: Sequence[str], scenario: Callable[[Report], None], report: Report) -> None:
    """시나리오 하나를 돈다. 시간이 모자랐으면 한 번 더 돈다."""
    first = ""
    for _ in range(2):
        report.note = f"두 번째 시도다(첫 번째: {first}). " if first else ""
        try:
            scenario(report)
            why, ok = "the scenario wrote no verdict", None
        except OutOfTime as e:
            if not first:
                first = str(e)
                print(f"      {'·'.join(names)}: {first} — 한 번 더 돈다", flush=True)
                continue
            why, ok, report.note = f"두 번 모두 시간이 모자랐다: {first} / {e}", False, ""
        except CannotJudge as e:
            why, ok, report.note = str(e), None, ""
        except Exception as e:  # noqa: BLE001 — 하네스의 잘못이다. 제품의 실패로 적지 않는다
            why, ok, report.note = f"harness: {type(e).__name__}: {e}", None, ""
        break
    for name in names:
        if name not in report.rows:
            report.row(name, ok, why)
    report.note = ""


def preset(name: str, *argv: str, out: str, **more: Any) -> str:
    """`[[presets]]` 하나. JSON 문자열은 TOML 의 기본 문자열이기도 하다."""
    keys = {"argv": ["python", "job.py", *argv], "pool": POOL, "timeout_seconds": 900, **more}
    inputs = keys.pop("inputs", [])
    lines = ["", "[[presets]]", f"name = {json.dumps(name)}"]
    lines += [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in keys.items()]
    lines += ["[presets.env]", f"M5Y_OUT = {json.dumps(out, ensure_ascii=False)}"]
    lines += ['PYTHONUTF8 = "1"']
    for key in inputs:
        lines += ["[[presets.inputs]]", f"name = {json.dumps(key)}", 'type = "string"']
    return "\n".join(lines) + "\n"


def server_toml(port: int, base: str, out: str, repo: str) -> str:
    """시험 서버의 설정 전부. `lanes = 0` 이라 잡은 Windows 워커만 돈다."""
    head = f"""[server]
bind = "127.0.0.1"
port = {port}
public_url = "http://127.0.0.1:{port}"
data_dir = {json.dumps(base + "/data")}
advertise = false
lanes = 0
worker_timeout_seconds = 10
worker_heartbeat_seconds = 1
worker_claim_wait_seconds = 2
artifact_cancel_timeout_seconds = 1
disconnect_grace_seconds = {GRACE}

[display]
timezone = "Asia/Seoul"

[[repos]]
name = "demo"
url = {json.dumps("file://" + repo)}

[repos.demo.release.presets]
plan = "fail"
upload = "fail"
review = "fail"
"""
    files = {"artifacts": ["*.txt"]}
    return head + "".join(
        [
            preset("tick", "tick", "600", out=out),
            preset("short", "tick", "12", out=out),
            preset(
                "where", "where", out=out, inputs=["k"], description="한글 설명 — 안녕", **files
            ),
            preset("fail", "fail", out=out),
            preset("act", "act", out=out),
            preset("late", "late", out=out),
            preset("big", "big", "50", out=out),
            preset("ref", "where", out=out, source_modes=["git_ref"], repo="demo", inputs=["k"]),
            preset("once", "tick", "600", out=out, irreversible=True, concurrency_group="once"),
            preset("line", "tick", "600", out=out, irreversible=True, concurrency_group="line"),
            preset("after", "tick", "1", out=out, concurrency_group="line"),
        ]
    )


OLD_PRESETS = """
[[presets]]
name = "ok"
argv = ["sh", "-c", "sleep 3; echo done"]
timeout_seconds = 60

[[presets]]
name = "bad"
argv = ["sh", "-c", "echo no; exit 5"]
timeout_seconds = 60
"""


def old_server_toml(port: int, base: str) -> str:
    """옛 서버. 잡은 그 서버의 레인이 돈다 — 이 행은 클라이언트와 서버 사이만 본다."""
    return (
        f'[server]\nbind = "127.0.0.1"\nport = {port}\nadvertise = false\nlanes = 1\n'
        f'public_url = "http://127.0.0.1:{port}"\ndata_dir = {json.dumps(base + "/data")}\n'
        + OLD_PRESETS
    )


# ── WSL 안에서 도는 쪽 (`--linux <동사>`) ─────────────────────────────────────


def linux_make(name: str) -> int:
    """시험 폴더를 새로 만들고 그 경로를 찍는다. 있으면 실패다."""
    base = Path.home() / ".local" / "share" / name
    base.parent.mkdir(parents=True, exist_ok=True)
    base.mkdir(mode=0o700)
    (base / "home").mkdir()
    print(base)
    return 0


def linux_port_free(port: str) -> int:
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", int(port)))
    return 0


def linux_untar(folder: str) -> int:
    Path(folder).mkdir(parents=True)
    return subprocess.run(["tar", "-x", "-C", folder], stdin=sys.stdin.buffer).returncode


def linux_put(path: str) -> int:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(fd, "wb") as f:
        shutil.copyfileobj(sys.stdin.buffer, f)
    return 0


def linux_clone(bundle: str, repo: str) -> int:
    return subprocess.run(["git", "clone", "-q", "--bare", bundle, repo]).returncode


def _linux_rcm(base: str, tree: str, *args: str) -> tuple[list[str], dict[str, str]]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RCM_", "XDG_"))}
    env |= {"HOME": f"{base}/home", "PYTHONPATH": f"{tree}/src", "PYTHONUNBUFFERED": "1"}
    return [sys.executable, "-m", "remote_ci_monitor.cli", *args], env


def linux_token(base: str, tree: str, config: str, *args: str) -> int:
    argv, env = _linux_rcm(base, tree, "token", "--config", config, "add", *args)
    return subprocess.run(argv, env=env, cwd=base).returncode


def linux_serve(base: str, tree: str, config: str, log: str) -> int:
    """서버를 자식으로 띄우고 표준 입력이 닫힐 때까지 지킨다. 닫히면 SIGTERM 이다 — 하네스가 어떻게
    죽어도 서버가 남지 않는다."""
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    argv, env = _linux_rcm(base, tree, "serve", "--config", config)
    with open(log, "ab") as out:
        server = subprocess.Popen(
            argv, env=env, cwd=base, stdin=subprocess.DEVNULL, stdout=out, stderr=out
        )
    sys.stdin.buffer.read()
    server.terminate()
    try:
        return server.wait(20)
    except subprocess.TimeoutExpired:
        server.kill()
        return server.wait()


def linux_events(db: str, job: str) -> int:
    """잡의 이벤트를 읽기 전용으로 읽는다."""
    import sqlite3

    with contextlib.closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as conn:
        rows = conn.execute(
            "SELECT kind, payload FROM events WHERE job_id = ? AND kind != 'marker' ORDER BY id",
            (int(job),),
        ).fetchall()
    print(json.dumps([[kind, json.loads(payload or "{}")] for kind, payload in rows]))
    return 0


CARD_JS = """
(name => {
  const card = [...document.querySelectorAll('#host .hostcard')]
    .find(c => c.querySelector('.hname').textContent.includes(name));
  if (!card || card.offsetParent === null) return null;
  const text = m => { const e = card.querySelector('.meter[data-metric="' + m + '"] .lab');
    return e ? [...e.children].map(x => x.textContent.trim()).join(' | ') : null; };
  return {facts: card.querySelector('.age').title, cpu: text('cpu'), mem: text('mem'),
          gpu: text('gpu'), disk: text('disk'),
          bar: card.querySelector('.meter[data-metric="mem"] .bar i').getBoundingClientRect().width,
          stale: card.querySelector('.stale-badge') !== null};
})(%s)
"""


def linux_web(url: str, tree: str, folder: str, machine: str, seconds: str) -> int:
    """CDP Chrome 으로 본 것을 JSON 한 줄로. 판정은 Windows 쪽이 한다."""
    sys.path[:0] = [f"{tree}/tests", f"{tree}/src"]
    try:
        import test_web_browser as wb
    except ImportError as e:
        print(json.dumps({"cannot": f"import {e.name}: give --wsl-python a python with pytest"}))
        return 0
    if wb.CHROME is None:
        print(json.dumps({"cannot": "no Chrome in WSL"}))
        return 0
    Path(folder).mkdir(parents=True)
    views = []
    row = f'#machines tr[data-machine="{machine}"]'
    card = CARD_JS % json.dumps(machine)
    for width, height, mobile in ((390, 844, True), (1280, 900, False)):
        for lang in ("ko", "en"):
            with wb.Chrome(Path(folder) / f"chrome-{width}-{lang}", window="1280,900") as c:
                c.viewport(width, height, mobile=mobile)
                ready = f"document.querySelector('{row}') !== null"
                c.open(f"{url}/?lang={lang}", ready_js=ready, timeout=40)
                c.eval(
                    "window.refused = {}, addEventListener('securitypolicyviolation', e => "
                    "{ const d = e.effectiveDirective; refused[d] = (refused[d] || 0) + 1; }), true"
                )
                # 두 칸은 접혀 있다. 사람처럼 눌러서 편다
                for box in ("#host-details", "#machines"):
                    c.eval(
                        f"document.querySelector('{box}').open || "
                        f"document.querySelector('{box} > summary').click(), true"
                    )
                c.frames()
                seen: list[Any] = []
                deadline = time.monotonic() + float(seconds)
                while time.monotonic() < deadline:
                    now = c.eval(card)
                    if now and (not seen or now != seen[-1]):
                        seen.append(now)
                    time.sleep(1)
                c.eval(f"document.querySelector('{row}').scrollIntoView(), true")
                c.frames()
                c.screenshot(Path(folder) / f"machines-{width}-{lang}.png")
                c.eval("document.querySelector('#host').scrollIntoView(), true")
                c.frames()
                c.screenshot(Path(folder) / f"host-{width}-{lang}.png")
                views.append(
                    {
                        "width": c.eval("window.innerWidth"),
                        "lang": lang,
                        "overflow": c.eval("document.documentElement.scrollWidth"),
                        "row": c.eval(f"document.querySelector('{row}').innerText"),
                        "errors": c.page_errors(),
                        "refused": c.eval("window.refused"),
                        "cards": seen,
                    }
                )
    print(json.dumps({"views": views}, ensure_ascii=False))
    return 0


LINUX = {
    "make": linux_make,
    "port-free": linux_port_free,
    "untar": linux_untar,
    "put": linux_put,
    "clone": linux_clone,
    "token": linux_token,
    "serve": linux_serve,
    "events": linux_events,
    "web": linux_web,
}


# ── 콘솔 안에서 도는 쪽 (`--keys` · `--typed`) ────────────────────────────────


def send_key(pid: int, event: int) -> int:
    """`pid` 의 콘솔 전체에 Ctrl-C(0)나 Ctrl-Break(1)를 보낸다. 사람이 그 창에서 누른 것과 같다."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    handler = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)(lambda _e: 1)  # type: ignore[attr-defined]
    k.FreeConsole()
    if not k.AttachConsole(pid) or not k.SetConsoleCtrlHandler(handler, 1):
        return 1
    ok = k.GenerateConsoleCtrlEvent(event, 0)
    time.sleep(1)  # 처리기가 사라지기 전에 이 프로세스의 몫을 받는다
    return 0 if ok else 1


class _Key(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint16),
        ("down", ctypes.c_int32),
        ("repeat", ctypes.c_uint16),
        ("vk", ctypes.c_uint16),
        ("scan", ctypes.c_uint16),
        ("char", ctypes.c_wchar),
        ("control", ctypes.c_uint32),
    ]


def typed(prompt: str, screen: str, argv: Sequence[str]) -> int:
    """새 콘솔에서 `argv` 를 돌리고, 화면에 `prompt` 가 보이면 표준 입력으로 받은 글을 키보드로
    친다.    명령이 끝나면 화면 전체를 `screen` 에 적는다."""
    import msvcrt

    text = sys.stdin.readline().strip()
    k = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    k.CreateFileW.restype = ctypes.c_void_p
    # 파이썬의 open 은 콘솔 화면을 쓰기로만 연다. 화면을 읽으려면 읽기 권한도 있어야 한다
    raw = [k.CreateFileW(n, 0xC0000000, 3, None, 3, 0, None) for n in ("CONIN$", "CONOUT$")]
    h_in, h_out = (ctypes.c_void_p(h) for h in raw)
    con_in, con_out = (msvcrt.open_osfhandle(h, 0) for h in raw)  # type: ignore[attr-defined]
    wide, high = 240, 400
    k.SetConsoleScreenBufferSize(h_out, ctypes.c_uint32(wide | high << 16))

    def shown() -> str:
        lines, buffer, got = [], ctypes.create_unicode_buffer(wide + 1), ctypes.c_uint32()
        for y in range(high):
            at = ctypes.c_uint32(y << 16)
            k.ReadConsoleOutputCharacterW(h_out, buffer, wide, at, ctypes.byref(got))
            lines.append(buffer[: got.value].rstrip())
        return "\n".join(lines).rstrip()

    child = subprocess.Popen(argv, stdin=con_in, stdout=con_out, stderr=con_out)
    deadline = time.monotonic() + 60
    while prompt not in shown() and child.poll() is None and time.monotonic() < deadline:
        time.sleep(0.1)
    if prompt in shown() and child.poll() is None:
        time.sleep(0.5)
        for char in text + "\r":
            for down in (1, 0):
                key, wrote = _Key(1, down, 1, 0, 0, char, 0), ctypes.c_uint32()
                k.WriteConsoleInputW(h_in, ctypes.byref(key), 1, ctypes.byref(wrote))
    try:
        code = child.wait(120)
    except subprocess.TimeoutExpired:
        child.kill()
        code = 99
    Path(screen).write_text(shown(), encoding="utf-8")
    return code


# ── Windows 쪽의 손 ───────────────────────────────────────────────────────────


def until(what: str, seconds: float, look: Callable[[], Any], every: float = 0.2) -> Any:
    """`look` 이 참인 값을 줄 때까지 기다린다. 서버가 잠깐 답하지 않는 것은 아직 아닌 것이다."""
    deadline = time.monotonic() + seconds
    while True:
        with contextlib.suppress(OSError, ValueError):
            got = look()
            if got:
                return got
        if time.monotonic() >= deadline:
            raise OutOfTime(f"{what}: {seconds:g} 초 안에 오지 않았다")
        time.sleep(every)


class Server:
    """WSL 안의 시험 서버 하나. 표준 입력을 닫으면 끝난다."""

    def __init__(self, live: Live, name: str, port: int, tree: str) -> None:
        self.live, self.port, self.tree = live, port, tree
        self.base = f"{live.wsl_base}/{name}"
        self.config, self.log = f"{self.base}/server.toml", f"{self.base}/serve.log"
        self.url = f"http://127.0.0.1:{port}"
        problem = server_problem(self.url)
        if problem:
            raise CannotJudge(problem)
        self.proc: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        argv = self.live.wsl_argv("serve", self.live.wsl_base, self.tree, self.config, self.log)
        self.proc = self.live.spawn(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        until("the server's answer", 40, lambda: self.get("/api/health"))

    def stop(self) -> int | None:
        proc, self.proc = self.proc, None
        if proc is None:
            return None
        assert proc.stdin
        proc.stdin.close()
        try:
            return proc.wait(40)
        except subprocess.TimeoutExpired:
            raise OutOfTime("the test server did not stop in 40 s") from None

    def token(self, name: str, *flags: str) -> str:
        out = self.live.wsl(
            "token", self.live.wsl_base, self.tree, self.config, name, *flags
        ).decode()
        token = out.strip().splitlines()[-1].strip()
        self.live.secrets.add(token)
        return token

    def get(self, path: str, token: str = "") -> Any:
        request = urllib.request.Request(self.url + path)
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=10) as answer:
            return json.loads(answer.read())


class Worker:
    """Windows 워커 하나: 자기 토큰 · 풀 · 데이터 폴더 · 숨긴 자기 콘솔."""

    def __init__(self, live: Live, server: Server, name: str, *, lanes: int = 1) -> None:
        live.count += 1
        self.live, self.server, self.name = live, server, f"m5y-{name}-{live.count}"
        self.data = live.base / f"워커 자료 {live.count}"
        self.token = server.token(self.name, "--worker")
        self.config = live.base / f"{self.name}.toml"
        self.log = live.base / f"{self.name}.log"
        self.config.write_text(
            f"server = {json.dumps(server.url)}\npool = {json.dumps(POOL)}\nlanes = {lanes}\n"
            f"name = {json.dumps(self.name)}\ngrace_seconds = 5\n"
            f"data_dir = {json.dumps(str(self.data), ensure_ascii=False)}\n\n"
            f'[[repos]]\nname = "demo"\nurl = {json.dumps(live.repo.as_uri())}\n',
            encoding="utf-8",
            newline="\n",
        )
        self.proc: subprocess.Popen[bytes] | None = None

    def start(self) -> Worker:
        env = {
            **self.live.env,
            "RCM_WORKER_TOKEN": self.token,
            # venv 의 중간 실행 파일을 거치지 않는다 — 핸들이 곧 워커여야 「워커만」 끝낼 수 있다
            "__PYVENV_LAUNCHER__": sys.executable,
        }
        base_python = getattr(sys, "_base_executable", sys.executable)
        argv = [base_python, "-m", "remote_ci_monitor.cli", "worker", "--config", str(self.config)]
        with open(self.log, "ab") as out:
            self.proc = self.live.spawn(
                argv, env=env, console=True, stdin=subprocess.DEVNULL, stdout=out, stderr=out
            )

        def online() -> bool:
            assert self.proc
            if self.proc.poll() is not None:
                raise CannotJudge(f"the worker ended with {self.proc.returncode}: {self.tail()}")
            return any(m["alive"] for m in self.lanes())

        until(f"worker {self.name}", 60, online)
        return self

    def lanes(self) -> list[dict[str, Any]]:
        doc = self.server.get("/api/machines", self.live.client)
        return [m for m in doc["machines"] if m["id"] == self.name]

    def tail(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")[-400:]

    def kill(self) -> float:
        """워커만 강제로 끝낸다. 끝낸 시각(monotonic)."""
        assert self.proc
        self.proc.kill()
        at = time.monotonic()
        self.proc.wait(20)
        self.proc = None
        return at

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.live.key(self.proc.pid, 1)
            try:
                self.proc.wait(40)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(20)
        self.proc = None


class Live:
    """한 번의 실행: 시험 폴더 둘, 서버, 클라이언트, 띄운 프로세스 전부."""

    def __init__(self, args: argparse.Namespace) -> None:
        from remote_ci_monitor import winapi

        self.winapi = winapi
        self.args = args
        self.name = NAME + secrets.token_hex(4)
        self.base = Path(args.dir or Path.home() / ".local" / "share").absolute() / self.name
        self.out = self.base / "out"
        self.marks = self.base / "잡 기록"
        self.project = self.base / "내 프로젝트"
        self.repo = self.base / "demo.git"
        self.home = self.base / "홈 폴더"
        self.secrets: set[str] = set()
        self.count = 0
        self.procs: list[subprocess.Popen[bytes]] = []
        self.job = winapi.create_job()
        winapi.set_kill_on_close(self.job)
        # bash 가 배경에서 띄운 프로세스는 Ctrl-C 를 무시하고 자식이 그것을 물려받는다
        ctypes.WinDLL("kernel32").SetConsoleCtrlHandler(None, 0)  # type: ignore[attr-defined]
        # MSYS_NO_PATHCONV 가 남으면 git 이 `file:///C:/…` 를 열지 못한다(Git Bash 에서 부른 실행)
        drop = ("RCM_", "XDG_", "PYTHON", "GIT_", "MSYS", "VIRTUAL_ENV", "CLAUDE")
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(drop) and k.upper() not in ("HOME", "HOMEPATH", "HOMEDRIVE")
        }
        self.env["USERPROFILE"] = str(self.home)
        self.env["APPDATA"] = str(self.home / "AppData" / "Roaming")
        self.env["LOCALAPPDATA"] = str(self.home / "AppData" / "Local")
        # 잡의 `python` 이 스토어 별칭이 아니라 진짜 파이썬이다
        real = str(Path(getattr(sys, "_base_executable", sys.executable)).parent)
        self.env["PATH"] = real + os.pathsep + os.environ.get("PATH", "")
        self.rcm_exe = str(Path(sys.executable).with_name("rcm.exe"))
        self.linux_script = ""
        self.wsl_base = ""
        self.client = self.admin = ""

    # 프로세스

    def spawn(
        self, argv: Sequence[str], *, console: bool = False, **popen: Any
    ) -> subprocess.Popen[bytes]:
        """멈춘 채 만들어 이 실행의 Job Object 에 넣고 재개한다. `console` 이면 숨긴 새 콘솔이다."""
        flags = self.winapi.CREATE_SUSPENDED | (0x10 if console else 0x08000000)
        info = subprocess.STARTUPINFO()  # type: ignore[attr-defined]
        info.dwFlags, info.wShowWindow = 1, 0  # STARTF_USESHOWWINDOW · SW_HIDE
        popen.setdefault("env", self.env)
        proc = subprocess.Popen(argv, creationflags=flags, startupinfo=info, **popen)
        try:
            self.winapi.assign_process(self.job, proc.pid)
            self.winapi.resume_process(proc.pid)
        except BaseException:
            proc.kill()
            raise
        self.procs.append(proc)
        return proc

    def key(self, pid: int, event: int) -> None:
        """그 프로세스의 콘솔에 Ctrl-C(0)나 Ctrl-Break(1)."""
        argv = [sys.executable, str(Path(__file__).resolve()), "--keys", str(pid), str(event)]
        if self.spawn(argv).wait(30) != 0:
            raise CannotJudge("the key press could not be sent to that console")

    def wsl_argv(self, verb: str, *args: str) -> list[str]:
        distro = ["-d", self.args.distro] if self.args.distro else []
        python = self.args.wsl_python
        return ["wsl.exe", *distro, "--exec", python, self.linux_script, "--linux", verb, *args]

    def wsl(self, verb: str, *args: str, data: bytes = b"", seconds: float = 120) -> bytes:
        done = subprocess.run(
            self.wsl_argv(verb, *args), input=data, capture_output=True, timeout=seconds
        )
        if done.returncode != 0:
            said = done.stderr.decode("utf-8", "replace")[-300:]
            raise CannotJudge(f"WSL {verb} ended with {done.returncode}: {said}")
        return done.stdout

    def rcm(
        self,
        *args: str,
        token: str | None = None,
        url: str = "",
        seconds: float = 120,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        """진짜 `rcm.exe` 한 번. 시간이 모자라면 그 프로세스만 끝낸다."""
        proc = self.client_proc(*args, token=token, url=url, cwd=cwd)
        try:
            out, err = proc.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise OutOfTime(f"rcm {' '.join(args)}: {seconds:g} 초 안에 끝나지 않았다") from None
        return subprocess.CompletedProcess(args, proc.returncode, out, err)

    def client_proc(
        self, *args: str, token: str | None = None, url: str = "", cwd: Path | None = None
    ) -> subprocess.Popen[bytes]:
        env = {**self.env, "RCM_SERVER": url or self.server.url}
        env["RCM_TOKEN"] = self.client if token is None else token
        return self.spawn(
            [self.rcm_exe, *args],
            env=env,
            cwd=cwd or self.project,
            console=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    # 잡

    def submit(self, preset: str, *args: str) -> int:
        done = self.rcm("run", preset, "--pool", POOL, "--by", "acceptance", "--no-wait", *args)
        job = job_of(done.stdout)
        if job is None:
            raise CannotJudge(f"rcm run {preset} ended with {done.returncode}: {said(done)}")
        return job

    def doc(self, job: int) -> dict[str, Any]:
        return self.server.get(f"/jobs/{job}", self.client)

    def state(self, job: int) -> str:
        return self.doc(job)["state"]

    def running(self, job: int) -> int:
        """잡의 명령이 정말 돌 때까지 기다리고 그 프로세스의 핸들을 준다."""
        mark = self.marks / f"{job}.pid"
        until(f"job #{job} running", 90, lambda: self.state(job) == "running" and mark.exists())
        return self.winapi.open_process(int(mark.read_text()))

    def ended(self, job: int, seconds: float) -> dict[str, Any]:
        def look() -> dict[str, Any] | None:
            doc = self.doc(job)
            return doc if doc["state"] in TERMINAL else None

        return until(f"job #{job} ended", seconds, look)

    def events(self, job: int) -> list[str]:
        """잡의 상태 전이와 그 밖의 이벤트, 서버의 DB 에서."""
        rows = json.loads(self.wsl("events", f"{self.server.base}/data/rcm.sqlite3", str(job)))
        return [p.get("state") if kind == "state" else f"{kind}:{p}" for kind, p in rows]

    def ran(self, job: int) -> int:
        mark = self.marks / f"{job}.ran"
        return len(mark.read_text().splitlines()) if mark.exists() else 0

    # 준비와 정리

    def git(self, *args: str, cwd: Path = ROOT) -> bytes:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True).stdout

    def prepare(self) -> None:
        if self.git("status", "--porcelain", "--", "src", "tests/test_web_browser.py").strip():
            raise CannotJudge("src/ has uncommitted changes — the server runs HEAD")
        self.head = self.git("rev-parse", "HEAD").decode().strip()
        for folder in (self.out, self.marks, self.project, self.home):
            folder.mkdir(parents=True)
        path = subprocess.run(
            [
                "wsl.exe",
                *(["-d", self.args.distro] if self.args.distro else []),
                "--exec",
                "wslpath",
                "-a",
                str(Path(__file__).resolve()).replace("\\", "/"),
            ],
            capture_output=True,
        )
        self.linux_script = path.stdout.decode("utf-8", "replace").strip()
        if path.returncode != 0 or not self.linux_script.startswith("/"):
            raise CannotJudge("WSL did not answer — give --distro")
        self.wsl_base = self.wsl("make", self.name).decode().strip()
        for name, commit in (("tree-new", self.head), ("tree-old", OLD_TAG)):
            self.wsl("untar", f"{self.wsl_base}/{name}", data=self.git("archive", commit))
        (self.project / "job.py").write_text(JOB_PY, encoding="utf-8", newline="\n")
        (self.project / "한글 이름.md").write_text("안녕\n", encoding="utf-8", newline="\n")
        self.git("init", "-q", "-b", "main", cwd=self.project)
        self.git("add", "-A", cwd=self.project)
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        self.git(*who, "commit", "-qm", "첫 커밋", cwd=self.project)
        self.git("clone", "-q", "--bare", str(self.project), str(self.repo))
        bundle = self.base / "demo.bundle"
        self.git("bundle", "create", "-q", str(bundle), "main", cwd=self.project)
        self.wsl("put", f"{self.wsl_base}/demo.bundle", data=bundle.read_bytes())
        self.wsl("clone", f"{self.wsl_base}/demo.bundle", f"{self.wsl_base}/demo.git")
        self.server = Server(self, "new", self.port(self.args.port), f"{self.wsl_base}/tree-new")
        text = server_toml(
            self.server.port, self.server.base, str(self.marks), f"{self.wsl_base}/demo.git"
        )
        self.wsl("put", self.server.config, data=text.encode())
        self.client = self.server.token("m5y-client")
        self.admin = self.server.token("m5y-admin", "--admin")
        self.server.start()

    def port(self, wanted: int | None) -> int:
        """Windows 와 WSL 양쪽에서 빈 시험 포트."""
        taken = getattr(self, "server", None)
        for port in [wanted] if wanted else PORTS:
            if taken is not None and port == taken.port:
                continue
            try:
                with socket.socket() as s:
                    s.bind(("127.0.0.1", port))
                self.wsl("port-free", str(port))
            except (OSError, CannotJudge):
                continue
            return port
        raise CannotJudge("no free test port")

    def close(self) -> str:
        """띄운 것을 모두 끝낸다. 남은 프로세스 수를 말한다."""
        for server in [getattr(self, "server", None), getattr(self, "old", None)]:
            if server is not None:
                with contextlib.suppress(OutOfTime):
                    server.stop()
        self.winapi.terminate_job(self.job, 1)
        deadline = time.monotonic() + 10
        while self.winapi.job_active(self.job) and time.monotonic() < deadline:
            time.sleep(0.1)
        return str(self.winapi.job_active(self.job))


def job_of(out: bytes) -> int | None:
    """`rcm run` 이 표준 출력에 찍은 JSON 의 잡 번호."""
    for line in reversed(out.decode("utf-8", "replace").splitlines()):
        if line.startswith("{"):
            with contextlib.suppress(ValueError):
                doc = json.loads(line)
                return doc.get("id") or doc.get("job_id") or (doc.get("job") or {}).get("id")
    return None


def said(done: subprocess.CompletedProcess[bytes]) -> str:
    return (done.stderr + done.stdout).decode("utf-8", "replace").strip()[-300:]


# ── 시나리오 ──────────────────────────────────────────────────────────────────


def restart_inside_the_grace(live: Live, report: Report, row: str, preset: str) -> None:
    """NW4 · NW7: 도는 잡의 워커만 강제로 끝내고 바로 다시 띄운다."""
    worker = Worker(live, live.server, row.lower()).start()
    try:
        job = live.submit(preset)
        command = live.running(job)
        waiting = live.client_proc("wait", "--job", str(job))
        time.sleep(2)
        at = worker.kill()
        until("the job's process to end", 10, lambda: live.winapi.process_ended(command), 0.01)
        gone = time.monotonic() - at
        worker.start()
        doc = live.ended(job, GRACE)
        took = time.monotonic() - at
        code = waiting.wait(60)
        time.sleep(10)  # 다시 뜬 워커가 그 명령을 한 번 더 돌 틈
        events, ran = live.events(job), live.ran(job)
        machine = worker.lanes()[0]
        evidence = (
            f"잡 #{job} `{doc['state']}` / `{doc.get('summary_code')}`, "
            f"워커를 끝낸 뒤 {took:.1f} 초. "
            f"`rcm wait` 종료 {code}. 잡의 프로세스는 {gone:.2f} 초 안에 사라졌다. "
            f"명령이 돈 횟수 {ran}. 이벤트 {' → '.join(events)}. 워커는 다시 "
            f"{'붙어 있다' if machine['alive'] else '붙지 않았다'}"
        )
        ok = doc["state"] == "lost" and code == 3 and ran == 1 and took < GRACE
        if row == "NW4":
            ok = ok and doc.get("summary_code") == "worker_restarted_without_job"
        report.row(row, ok, evidence)
    finally:
        worker.stop()


def away_past_the_grace(live: Live, report: Report) -> None:
    """NW5 · NW60: 워커가 유예를 넘겨도 돌아오지 않는다. 다음 잡은 다른 워커가 맡는다.

    떠난 워커가 돌아오면 트리가 끝난 것을 확인하고 홀드를 스스로 푼다(docs/operating.md 「When a
    group is held」). 그래서 NW60 에는 다른 `data_dir` 의 워커가 있어야 한다."""
    worker = Worker(live, live.server, "away", lanes=2).start()
    other = None
    try:
        plain, marked = live.submit("tick"), live.submit("line")
        for job in (plain, marked):
            live.running(job)
        waiting = live.client_proc("wait", "--job", str(plain))
        time.sleep(2)
        at = worker.kill()
        early, lost_at = set(), 0.0
        while not lost_at:
            state, age = live.state(plain), time.monotonic() - at
            if state == "lost":
                lost_at = age
            elif age > GRACE + 60:
                raise OutOfTime(f"job #{plain} is still {state} {age:.0f} s after the kill")
            else:
                early.add(state)
                time.sleep(0.5)
        code = waiting.wait(60)
        doc = live.doc(plain)
        # 유예는 서버가 마지막으로 들은 때부터 센다. 강제로 끝내기 전의 heartbeat 다(1 초 간격)
        report.row(
            "NW5",
            early == {"running"} and GRACE - 3 <= lost_at <= GRACE + 30 and code == 3,
            f"유예 {GRACE} 초. 잡 #{plain} 은 그동안 {sorted(early)} 만 보였고 워커를 끝낸 뒤 "
            f"{lost_at:.1f} 초에 `lost` / `{doc.get('summary_code')}`. `rcm wait` 종료 {code}",
        )
        held = live.ended(marked, 30)
        other = Worker(live, live.server, "other", lanes=2).start()
        after, control = live.submit("after"), live.submit("short")
        free = live.ended(control, 60)["state"]  # 워커가 잡을 받는다는 대조
        states = set()
        for _ in range(30):
            states.add(live.state(after))
            time.sleep(0.5)
        released = live.rcm("release-hold", str(marked), "--reason", "확인했다", token=live.admin)
        end = live.ended(after, 60)
        report.row(
            "NW60",
            held["state"] == "lost"
            and bool(held.get("hold"))
            and free == "succeeded"
            and states == {"queued"}
            and released.returncode == 0
            and end["state"] == "succeeded"
            and live.ran(marked) == 1,
            f"표식 잡 #{marked} `{held['state']}`, 홀드 {'있음' if held.get('hold') else '없음'}. "
            f"다른 워커가 그룹이 없는 잡 #{control} 을 `{free}` 로 끝낸 뒤에도 같은 그룹의 잡 "
            f"#{after} 은 15 초 동안 {sorted(states)} 였다. "
            f"`rcm release-hold` 종료 {released.returncode}, 그 뒤 `{end['state']}`. "
            f"표식 명령이 돈 횟수 {live.ran(marked)}",
        )
    finally:
        worker.stop()
        if other is not None:
            other.stop()


def ctrl_c_detaches(live: Live, report: Report) -> None:
    worker = Worker(live, live.server, "detach").start()
    try:
        proc = live.client_proc("run", "short", "--pool", POOL, "--by", "acceptance")
        until("the job to run", 60, lambda: busy(live))
        time.sleep(2)
        live.key(proc.pid, 0)
        at = time.monotonic()
        try:
            out, err = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            raise OutOfTime("rcm run did not end 30 s after Ctrl-C") from None
        took = time.monotonic() - at
        text = (err + out).decode("utf-8", "replace")
        found = re.search(r"detached from job #(\d+)", text)
        if not found:
            report.row("NW11", False, f"종료 {proc.returncode}, 찍은 글: {text[-300:]}")
            return
        job = int(found[1])
        then = live.state(job)
        doc = live.ended(job, 60)
        report.row(
            "NW11",
            proc.returncode == 3 and doc["state"] == "succeeded" and "Traceback" not in text,
            f"Ctrl-C 뒤 {took:.1f} 초에 종료 {proc.returncode}, `{found[0]}`. "
            f"그때 잡은 `{then}` 이고 마지막에 `{doc['state']}`",
        )
    finally:
        worker.stop()


def busy(live: Live) -> bool:
    doc = live.server.get("/api/status", live.client)
    return any(
        job["state"] == "running"
        for pool in doc["pools"]
        if pool["name"] == POOL
        for job in pool["queue"]
    )


def ctrl_break_on_the_terminal(live: Live, report: Report) -> None:
    worker = Worker(live, live.server, "break").start()
    try:
        job = live.submit("tick")
        command = live.running(job)
        time.sleep(2)
        assert worker.proc
        live.key(worker.proc.pid, 1)
        doc = live.ended(job, 60)
        try:
            code = worker.proc.wait(60)
        except subprocess.TimeoutExpired:
            raise OutOfTime("the worker did not end 60 s after Ctrl-Break") from None
        report.row(
            "NW65",
            doc["state"] == "lost" and live.winapi.process_ended(command),
            f"잡 #{job} `{doc['state']}`(「{doc.get('summary')}」), 이벤트 "
            f"{' → '.join(live.events(job))}. 워커 종료 {code}, 잡의 프로세스는 남지 않았다",
        )
    finally:
        worker.stop()


def korean_paths(live: Live, report: Report) -> None:
    worker = Worker(live, live.server, "path").start()
    value = "값 하나, 「둘」=셋"
    try:
        done = live.rcm("run", "where", "-f", f"k={value}", "--pool", POOL, "--by", "acceptance")
        job = job_of(done.stdout)
        if job is None:
            raise CannotJudge(f"rcm run ended with {done.returncode}: {said(done)}")
        log = live.rcm("logs", str(job)).stdout.decode("utf-8", "strict").replace("\r\n", "\n")
        lines = log.splitlines()
        cwd = next((x[4:] for x in lines if x.startswith("cwd=")), "")
        inside = cwd.startswith(str(worker.data) + os.sep)
        report.row(
            "NW20",
            done.returncode == 0 and inside and f"k={value}" in lines,
            f"잡 #{job} 종료 {done.returncode}. 로그의 현재 폴더가 「{worker.data.name}」 안"
            f"{'이다' if inside else '이 아니다'}: {cwd}. 로그의 입력 줄: "
            f"{[x for x in lines if x.startswith('k=')]}",
        )
    finally:
        worker.stop()


def log_check(live: Live, job: int, *flags: str) -> tuple[bool, str, bytes]:
    """`rcm logs` 의 sha256 이 잡이 쓴 것과 같은가."""
    wrote = (live.marks / f"{job}.sha").read_text()
    log = live.rcm("logs", str(job), *flags, seconds=300)
    got = hashlib.sha256(log.stdout).hexdigest()
    text = (
        f"`rcm {' '.join(['logs', 'N', *flags])}` 종료 {log.returncode}, "
        f"{len(log.stdout):,} 바이트, sha256 {got[:16]}…"
    )
    same = got == wrote and log.returncode == 0
    return same, text + (" = 잡이 쓴 것" if same else f" ≠ 잡이 쓴 {wrote[:16]}…"), log.stdout


def server_away_at_the_end(live: Live, report: Report) -> None:
    worker = Worker(live, live.server, "offline").start()
    try:
        job = live.submit("late")
        live.running(job)
        time.sleep(2)
        live.server.stop()
        stopped = time.monotonic()
        until("the job to end", 60, lambda: (live.marks / f"{job}.sha").exists())
        time.sleep(3)
        away = time.monotonic() - stopped
        live.server.start()
        doc = live.ended(job, 60)
        time.sleep(5)  # 한 번 더 보내는 보고가 있으면 닿을 틈
        events = live.events(job)
        same, text, _ = log_check(live, job)
        ends = sum(e in TERMINAL for e in events)
        report.row(
            "NW61",
            doc["state"] == "succeeded" and same and ends == 1,
            f"잡 #{job} 이 도는 중에 서버를 껐고 잡이 끝난 뒤 켰다(꺼진 시간 {away:.1f} 초). "
            f"`{doc['state']}`, 이벤트 {' → '.join(events)}. {text}",
        )
    finally:
        if live.server.proc is None:
            live.server.start()
        worker.stop()


def big_log(live: Live, report: Report) -> None:
    worker = Worker(live, live.server, "big").start()
    try:
        started = time.monotonic()
        job = live.submit("big")
        doc = live.ended(job, 300)
        took = time.monotonic() - started
        # 서버가 가진 로그 전부(`--follow`)와 사람이 치는 명령(`rcm logs N`)을 따로 본다
        kept, whole, log = log_check(live, job, "--follow")
        same, text, _ = log_check(live, job)
        last = log.rstrip(b"\n").rsplit(b"\n", 1)[-1]
        report.row(
            "NW62",
            doc["state"] == "succeeded" and kept and same and last == b"last line",
            f"잡 #{job} `{doc['state']}`, {took:.1f} 초. 서버의 로그 전부: {whole}. 사람이 치는 "
            f"명령: {text}. 로그의 마지막 줄 "
            f"{last[:24]!r}. UTF-8 이 아닌 바이트 {log.count(bytes([0xFF])):,} 개",
        )
    finally:
        worker.stop()


def pairing(live: Live, report: Report) -> None:
    name = f"m5y-paired-{secrets.token_hex(2)}"
    window = live.client_proc("pair", "--worker", "--pool", POOL, "--name", name, token=live.admin)
    heard: list[bytes] = []
    worker = None
    try:
        assert window.stdout
        code = ""
        while not code:  # 창이 열리지 않으면 출력이 끝난다
            line = window.stdout.readline()
            if not line:
                raise CannotJudge(f"rcm pair: {(window.stderr.read() if window.stderr else b'')!r}")
            heard.append(line)
            found = re.search(rb"pairing code: *(\S+)", line)
            code = found[1].decode() if found else ""
        live.secrets.add(code)
        config, screen = live.base / f"{name}.toml", live.base / f"{name}.screen"
        argv = [live.rcm_exe, "setup", "--role", "worker", "--pair", "--server", live.server.url]
        argv += ["--lanes", "1", "--config", str(config), "--label", name, "--yes"]
        argv += ["--service-file", str(live.base / f"{name}.xml")]
        typist = live.spawn(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--typed",
                "pairing code (from rcm pair)",
                str(screen),
                *argv,
            ],
            console=True,
            cwd=live.project,
            stdin=subprocess.PIPE,
        )
        typist.communicate(code.encode() + b"\n", timeout=200)
        seen = screen.read_text(encoding="utf-8") if screen.exists() else ""
        if not config.exists():
            report.row("NW13", False, f"`rcm setup` 종료 {typist.returncode}, 화면: {seen[-400:]}")
            return
        import tomllib

        doc = tomllib.loads(config.read_text(encoding="utf-8"))
        live.secrets |= {doc["token"], doc["pair_secret"]}
        # 짝지은 워커가 정말 붙는지, 그 로그에 비밀이 없는지
        log = live.base / f"{name}.log"
        with open(log, "ab") as out:
            worker = live.spawn(
                [live.rcm_exe, "worker", "--config", str(config)],
                console=True,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=out,
            )

        def online() -> bool:
            machines = live.server.get("/api/machines", live.client)["machines"]
            return any(m["id"] == name and m["alive"] for m in machines)

        until("the paired worker", 60, online)
        window.wait(30)
        # 도는 워커는 자기 세션 파일을 잠그고 있다. 공손히 끝낸 뒤에 모두 읽는다
        live.key(worker.pid, 1)
        ended = worker.wait(40)
        flat = code.replace("-", "")
        words = {code, flat, code.lower(), flat.lower(), doc["token"], doc["pair_secret"]}
        words |= {w.split(":", 1)[1] for w in (doc["token"], doc["pair_secret"]) if ":" in w}
        files, hits = [], []
        for path in [screen, log, *live.home.rglob("*"), *live.base.glob(f"{name}.*")]:
            if path.is_file() and path != config and path not in files:
                files.append(path)
                data = path.read_bytes()
                if any(w.encode() in data or w.encode("utf-16-le") in data for w in words):
                    hits.append(path.name)
        prompt = "pairing code (from rcm pair)" in seen
        report.row(
            "NW13",
            typist.returncode == 0 and ended == 0 and prompt and not hits,
            f"프롬프트에 키보드로 쳤다. `rcm setup` 종료 {typist.returncode}, "
            f"짝지은 워커가 붙었다. "
            f"화면 · 워커 로그 · 홈 폴더의 파일 {len(files)} 개에서 코드 · 토큰 · pair_secret "
            f"{len(hits)} 건"
            f"{' (' + ', '.join(hits) + ')' if hits else ''}. 토큰과 pair_secret 은 "
            f"설정 파일에만 있다",
        )
    finally:
        if worker is not None and worker.poll() is None:
            live.key(worker.pid, 1)
            worker.wait(40)
        if window.poll() is None:
            window.kill()


def old_server(live: Live, report: Report) -> None:
    live.old = Server(live, "old", live.port(live.args.old_port), f"{live.wsl_base}/tree-old")
    server = live.old
    live.wsl("put", server.config, data=old_server_toml(server.port, server.base).encode())
    token = server.token("m5y-client")
    server.start()
    try:
        version = server.get("/api/health").get("version")
        good = live.rcm("run", "ok", "--by", "acceptance", token=token, url=server.url)
        bad = live.rcm("run", "bad", "--by", "acceptance", token=token, url=server.url)
        job = job_of(good.stdout)
        state = server.get(f"/jobs/{job}", token)["state"] if job else UNKNOWN
        report.row(
            "NW28",
            good.returncode == 0 and state == "succeeded" and bad.returncode == 1,
            f"태그 {OLD_TAG} 의 소스로 띄운 서버(버전 {version}). 잡 #{job} `{state}`, "
            f"`rcm run` 종료 {good.returncode}. 실패하는 잡은 종료 {bad.returncode}"
            + ("" if good.returncode == 0 else f". {said(good)}"),
        )
    finally:
        server.stop()


def memory_bytes() -> int:
    """이 컴퓨터의 메모리 전체. rcm 을 거치지 않고 잰다."""
    status = (ctypes.c_uint64 * 8)()
    ctypes.cast(status, ctypes.POINTER(ctypes.c_uint32))[0] = 64
    ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(status)  # type: ignore[attr-defined]
    return int(status[1])


def browser() -> str | None:
    """이 Windows 의 Chrome 이나 Edge."""
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        for tail in (
            "Google/Chrome/Application/chrome.exe",
            "Microsoft/Edge/Application/msedge.exe",
        ):
            found = Path(os.environ.get(base, ""), tail)
            if os.environ.get(base) and found.is_file():
                return str(found)
    return None


def gpu_now() -> int | None:
    """그래픽 카드의 사용률. rcm 을 거치지 않고 잰다. 못 재면 None."""
    try:
        done = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            timeout=20,
        )
        return int(done.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def web_page(live: Live, report: Report) -> None:
    worker = Worker(live, live.server, "web").start()
    try:

        def sample() -> dict[str, Any] | None:
            doc = live.server.get("/api/status", live.client)
            hosts = [h for pool in doc["pools"] for h in pool.get("hosts") or []]
            return next((h for h in hosts if h["name"] == worker.name and h.get("cpu")), None)

        host = until("the worker's host sample", 60, sample)
        folder = f"{live.wsl_base}/web"
        looking = live.spawn(
            live.wsl_argv("web", live.server.url, live.server.tree, folder, worker.name, "25"),
            env=None,
            stdin=subprocess.DEVNULL,
            stdout=open(live.base / "web.out", "wb"),  # 파이프는 차면 브라우저를 멈춘다
            stderr=open(live.base / "web.err", "wb"),
        )
        # 앞의 절반은 쉬는 카드로, 뒤의 절반은 이 스크립트가 바쁘게 한 카드로 본다
        heard, loads, drawing = gpu_now(), [], None
        with contextlib.suppress(subprocess.TimeoutExpired):
            looking.wait(50)
        chrome = browser()
        if chrome and heard is not None and looking.poll() is None:
            page = live.base / "gpu.html"
            page.write_text(GPU_PAGE, encoding="utf-8")
            drawing = live.spawn(
                [chrome, "--headless=new", "--no-first-run", "--force_high_performance_gpu"]
                # 키체인 · 지갑을 묻지 않는다(tests/test_chrome_keychain.py 가 이 줄을 잠근다)
                + ["--use-mock-keychain", "--password-store=basic"]
                + [f"--user-data-dir={live.base / 'chrome'}", page.as_uri()],
                env=None,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        try:
            deadline = time.monotonic() + 300
            while looking.poll() is None and time.monotonic() < deadline:
                loads.append(gpu_now() or 0)
                time.sleep(2)
            if looking.poll() is None:
                looking.kill()
                raise OutOfTime("the browser in WSL did not finish")
        finally:
            if drawing is not None:
                drawing.kill()
        out = (live.base / "web.out").read_bytes()
        if looking.returncode != 0:
            said = (live.base / "web.err").read_text(encoding="utf-8", errors="replace")[-300:]
            raise CannotJudge(f"the browser in WSL ended with {looking.returncode}: {said}")
        seen = json.loads(out.decode().strip().splitlines()[-1])
        if "cannot" in seen:
            raise CannotJudge(seen["cannot"])
        (live.out / "web.json").write_text(
            clean(json.dumps(seen, ensure_ascii=False, indent=1), report.words), encoding="utf-8"
        )
        faults = []
        for view in seen["views"]:
            at = f"{view['width']}px {view['lang']}"
            if view["errors"]:
                faults.append(f"{at} 페이지 오류 {view['errors']}")
            if view["overflow"] > view["width"]:
                faults.append(f"{at} 가로로 {view['overflow']} 까지 넘친다")
            if not view["cards"]:
                faults.append(f"{at} 카드가 보이지 않는다")
            if worker.name not in view["row"]:
                faults.append(f"{at} 머신 표에 워커의 줄이 보이지 않는다")
            for card in view["cards"]:
                if not re.search(r"(load —|시스템 부하 —)", card["facts"]):
                    faults.append(f"{at} 부하가 — 가 아니다: {card['facts']}")
                    break
        widths = sorted({v["width"] for v in seen["views"]})
        if widths != [390, 1280]:
            faults.append(f"페이지 안에서 잰 폭이 {widths} 다")
        # 글은 언어마다 다르므로 한 언어 안에서만 센다
        cards = [c for v in seen["views"] if v["lang"] == "en" for c in v["cards"]]
        kinds = {m: len({c[m] for c in cards}) for m in ("cpu", "mem", "gpu")}
        shown = [int(x[1]) for c in cards if (x := re.match(r"GPU (\d+)% busy", c["gpu"] or ""))]
        total, cores = host["memory"]["total_bytes"], host.get("cores")
        mine = total == memory_bytes() and cores == os.cpu_count()
        if not mine:
            faults.append(
                f"메모리 {total} · 코어 {cores} 가 이 컴퓨터의 값"
                f"({memory_bytes()} · {os.cpu_count()})이 아니다"
            )
        faults += [f"{m} 값이 변하지 않는다" for m in ("cpu", "mem") if kinds[m] < 2]
        worked = drawing is not None and max(loads, default=0) > 0
        if worked and max(shown, default=0) == 0:
            faults.append(f"카드가 {max(loads)}% 까지 바빴는데 화면은 0% 였다")
        last = cards[-1] if cards else {}
        report.row(
            "NW64",
            not faults,
            f"폭 {widths} · 한국어와 영어에서 페이지 오류 "
            f"{sum(len(v['errors']) for v in seen['views'])}. "
            f"카드: {' / '.join(str(last.get(k)) for k in ('facts', 'cpu', 'mem', 'gpu'))}. "
            f"메모리 전체와 코어 수는 이 컴퓨터에서 따로 잰 값과 {'같다' if mine else '다르다'}. "
            f"영어 화면 둘에서 본 서로 다른 값: CPU {kinds['cpu']} · 메모리 {kinds['mem']} · "
            f"GPU {kinds['gpu']}. 화면의 GPU 는 {min(shown, default=UNKNOWN)} ~ "
            f"{max(shown, default=UNKNOWN)}%, "
            + (
                f"이 스크립트가 WebGL 로 카드를 바쁘게 한 동안 nvidia-smi 는 최대 {max(loads)}%"
                if worked
                else "카드를 바쁘게 하지 못해 GPU 값이 변하는지는 보지 못했다"
            )
            + f". 판정에 넣지 않은 것: 메모리 막대의 폭 {last.get('bar', UNKNOWN)} px, 브라우저가 "
            f"보안 정책으로 거절한 것 {[v['refused'] for v in seen['views']]}"
            + (f". 어긋난 것: {'; '.join(faults)}" if faults else ""),
        )
    finally:
        worker.stop()


def parser_words() -> list[list[str]]:
    """파서의 명령과 하위 명령 전부."""
    from remote_ci_monitor import cli

    found: list[list[str]] = []

    def walk(parser: argparse.ArgumentParser, words: list[str]) -> None:
        found.append(words)
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, child in action.choices.items():
                    walk(child, [*words, name])

    walk(cli.build_parser(), [])
    return found


def every_command(live: Live, report: Report) -> None:
    """NW25: 명령마다 문서의 종료 코드(docs/commands.md 「Exit codes」)이고 traceback 이 없다."""
    worker = Worker(live, live.server, "commands").start()
    pool = ["--pool", POOL, "--by", "acceptance"]
    faults: list[str] = []
    lines: list[str] = []

    def call(*args: str, want: int | tuple[int, ...] = 0, has: str = "", **kw: Any) -> Any:
        done = live.rcm(*args, **kw)
        text = (done.stdout + done.stderr).decode("utf-8", "replace")
        wanted = (want,) if isinstance(want, int) else want
        wrong = []
        if done.returncode not in wanted:
            wrong.append(f"종료 {done.returncode}(문서 {'/'.join(map(str, wanted))})")
        if "Traceback (most recent call last)" in text:
            wrong.append("traceback")
        if "�" in text:
            wrong.append("UTF-8 이 아닌 출력")
        if has and has not in text:
            wrong.append(f"{has!r} 가 없다")
        if "--json" in args and done.returncode == 0:
            try:
                json.loads(done.stdout)
            except ValueError:
                wrong.append("JSON 이 아니다")
        shown = " ".join(args)
        lines.append(
            f"{done.returncode}  rcm {shown}" + (f"  ← {', '.join(wrong)}" if wrong else "")
        )
        if wrong:
            lines.append("       " + " / ".join(text.strip().splitlines())[-1500:])
            faults.append(f"`rcm {shown}`: {', '.join(wrong)}: {text.strip()[-200:]}")
        return done

    def job(*args: str, **kw: Any) -> str:
        number = job_of(call("run", *args, *pool, **kw).stdout)
        if number is None:
            raise CannotJudge(f"rcm run {args[0]} printed no job number")
        return str(number)

    out = live.base / "받은 파일"
    admin = {"token": live.admin}
    try:
        for words in parser_words():
            call(*words, "--help", has="usage: rcm")
        call("version")
        call("version", "--json")
        call("presets", has="한글 설명 — 안녕")
        call("presets", "--json")
        call("check")
        call("machines", has=worker.name)
        call("machines", "--json")
        call("machines", "--machine", worker.name)
        call("eta", "short")
        call("eta", "short", "--json")
        # 잡 하나의 한살이
        good = job(
            "where", "-f", "k=값", "--link", "https://example.invalid/1", "--link-label", "쪽"
        )
        fetched = job("where", "-f", "k=둘", "--fetch-artifacts", "--output", str(out / "a"))
        if (out / "a" / "결과 파일.txt").read_text(encoding="utf-8") != "결과\n":
            faults.append("받은 산출물의 내용이 다르다")
        bad = job("fail", want=1)
        call("run", "no-such-preset", *pool, want=2)
        call("run", "where", "-f", "nope=1", *pool, want=2)
        call("wait", "--job", good)
        call("wait", "--job", bad, "--poll", want=1)
        call("logs", good, has="k=값")
        call("logs", good, "--follow", has="k=값")
        call("logs", good, token="", want=2)
        call("artifacts", good)
        call("artifacts", good, "--fetch", "--dry-run", "--output", str(out / "b"))
        call("artifacts", good, "--fetch", "--output", str(out / "b"))
        # 묶음은 `--fetch-artifacts` 가 받고 나서 지웠다(docs/configuration.md 「What goes on it」)
        call("artifacts", fetched, "--fetch", "--output", str(out / "c"), want=5)
        kept = job("where", "-f", "k=셋")
        call("keep", kept)
        call("shelf")
        call("shelf", "--json")
        call("shelf", "get", kept, "--output", str(out / "d"), token="")
        call("shelf", "rm", kept, want=2)
        call("shelf", "rm", kept, **admin)
        call("jobs", has=f"#{good}")
        call("jobs", "--mine")
        call("jobs", "--state", "failed", "--pool", POOL, has=f"#{bad}")
        call("jobs", "--json")
        call("top")
        call("top", "--json")
        # git 의 커밋
        at_ref = job("ref", "-f", "k=ref", "--ref", "main")
        call("jobs", "--ref", "main", has=f"#{at_ref}")
        call("run", "ref", "-f", "k=x", "--ref", "no-such-branch", *pool, want=2)
        # 기다림과 취소
        slow = job("tick", "--timeout", "8", want=3)
        call("wait", "--job", slow, "--timeout", "2", want=3)
        call("eta", "--job", slow)
        queued = job("short", "--no-wait", "--priority", "low", "--no-cache")
        call("eta", "--job", queued, "--json")
        call("bump", queued, want=2)
        call("bump", queued, "--priority", "high", **admin)
        call("cancel", queued)
        call("cancel", slow)
        call("wait", "--job", slow, want=2)
        later = job("short", "--in", "90m", "--no-wait")
        call("cancel", later)
        asked = job("act", "--no-wait")
        call("wait", "--job", asked, "--return-on-action", want=4)
        call("cancel", asked)
        # 서버를 다루는 것
        call("pause", want=2)
        call("pause", **admin)
        call("resume", **admin)
        call("reload", "--dry-run", "--json", **admin)
        call("reload", **admin)
        call("gc", "--dry-run", "--json", **admin)
        call("gc", "--timeout", "60", **admin)
        call("release-hold", good, want=1, **admin)
        call("recheck", worker.name, **admin)
        call("recheck", "no-such-machine", want=2, **admin)
        call("release", "list", "--json", **admin)
        call("release", "delete", "99", want=2, **admin)
        call("release", "open", "99", has="/store/demo/v/99", **admin)  # 주소만 찍는다
        call("release", "status", want=2)
        call("release", "golive", "--build-name", "1.0.0", "--platform", "ios", "--plan", want=2)
        call("skills", "list")
        (out / "skills").mkdir()
        call("skills", "install", "--into", str(out / "skills"))
        call("init", "client", "--server", live.server.url, "--path", str(out / "client.toml"))
        call("init", "worker", "--path", str(out / "worker.toml"))
        # Windows 에 없는 역할과 닿지 않는 서버
        windows = "Windows"
        call("serve", "--config", str(out / "s.toml"), want=2, has=windows)
        call("token", "--config", str(out / "s.toml"), "list", want=2, has=windows)
        call("init", "server", "--path", str(out / "s.toml"), want=2, has=windows)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            nowhere = f"http://127.0.0.1:{s.getsockname()[1]}"
            call("jobs", url=nowhere, want=3, has="cannot reach")
            call("run", "short", url=nowhere, want=2)
        live.env["RCM_WORKER_TOKEN"] = worker.token
        try:
            call("worker", "--config", str(worker.config), "--check")
        finally:
            del live.env["RCM_WORKER_TOKEN"]
    finally:
        worker.stop()
        (live.out / "commands.txt").write_text(
            clean("\n".join(lines) + "\n", report.words), encoding="utf-8"
        )
    report.row(
        "NW25",
        not faults,
        f"명령 {sum(not x.startswith(' ') for x in lines)} 번(`out/commands.txt`), "
        f"문서와 다른 것 {len(faults)}. "
        "`rcm discover` 는 `--help` 만 돌렸다: 망에 묻는 명령이라 오너의 코디네이터에 기록이 남는다"
        + ("".join(f". {n}) {f}" for n, f in enumerate(faults, 1))),
    )


Scenario = Callable[[Live, Report], None]
SCENARIOS: list[tuple[tuple[str, ...], Scenario]] = [
    (("NW20",), korean_paths),
    (("NW4",), lambda live, report: restart_inside_the_grace(live, report, "NW4", "tick")),
    (("NW7",), lambda live, report: restart_inside_the_grace(live, report, "NW7", "once")),
    (("NW11",), ctrl_c_detaches),
    (("NW65",), ctrl_break_on_the_terminal),
    (("NW61",), server_away_at_the_end),
    (("NW62",), big_log),
    (("NW13",), pairing),
    (("NW28",), old_server),
    (("NW25",), every_command),
    (("NW64",), web_page),
    (("NW5", "NW60"), away_past_the_grace),
]


# ── 실행 ─────────────────────────────────────────────────────────────────────


def private_words(live: Live) -> dict[str, str]:
    words = {str(live.base): "<시험 폴더>", str(Path.home()): "<HOME>", str(ROOT): "<워크트리>"}
    words |= {live.wsl_base: "<WSL 시험 폴더>"} if live.wsl_base else {}
    for value, label in (
        (os.environ.get("COMPUTERNAME"), "<PC>"),
        (socket.gethostname(), "<PC>"),
        (os.environ.get("USERNAME"), "<계정>"),
    ):
        if value:
            words[value] = label
    return words


def table(report: Report) -> str:
    lines = ["| ID | 한 일 | 판정 | 증거 |", "|---|---|---|---|"]
    for name, what in ROWS.items():
        verdict, evidence = report.rows.get(name, (UNKNOWN, "이번 실행에서 돌리지 않았다"))
        lines.append(f"| {name} | {what} | {verdict} | {evidence.replace('|', '/')} |")
    lines += [f"| {n} | 오너가 곁에 있을 때 | {UNKNOWN} | {todo} |" for n, todo in OWNER.items()]
    lines += [f"| {n} | {pr} 이 만든다 | {UNKNOWN} | 아직 없다 |" for n, pr in LATER.items()]
    return "\n".join(lines) + "\n"


def run(args: argparse.Namespace) -> int:
    only = {x.strip().upper() for x in args.only.split(",") if x.strip()}
    if only - set(ROWS):
        print(f"m5y_live: no such row: {', '.join(sorted(only - set(ROWS)))}", file=sys.stderr)
        return 2
    live = Live(args)
    report = Report(private_words(live))
    chosen = [(names, go) for names, go in SCENARIOS if not only or only & set(names)]
    started = time.monotonic()
    try:
        try:
            live.prepare()
        except (CannotJudge, OutOfTime, OSError, subprocess.SubprocessError) as e:
            print(f"m5y_live: {clean(str(e), private_words(live))}", file=sys.stderr)
            return 2
        report.words = private_words(live)
        print(f"head {live.head}, 시험 폴더 {live.name}, 포트 {live.server.port}", flush=True)
        for names, scenario in chosen:
            drive(names, lambda r, go=scenario: go(live, r), report)
    finally:
        left = live.close()
    text = table(report)
    (live.out / "summary.md").write_text(text, encoding="utf-8")
    leaks = [
        path.name
        for path in live.out.rglob("*")
        if path.is_file() and any(s.encode() in path.read_bytes() for s in live.secrets)
    ]
    print("\n" + text)
    print(f"CLEANUP 남은 Windows 프로세스 {left}")
    print(f"OUT-CLEAN out/ 에 비밀이 든 파일 {len(leaks)}")
    print(f"{time.monotonic() - started:.0f} 초. 증거: {live.base} 와 WSL 의 {live.wsl_base}")
    names = [name for rows, _ in chosen for name in rows]
    verdicts = [report.rows[name][0] for name in names]
    return 1 if leaks or left != "0" else exit_code(verdicts)


def main(argv: Sequence[str] | None = None) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    if words[:1] == ["--linux"]:
        return LINUX[words[1]](*words[2:])
    if words[:1] == ["--keys"]:
        return send_key(int(words[1]), int(words[2]))
    if words[:1] == ["--typed"]:
        return typed(words[1], words[2], words[3:])
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="M5y PR7 의 Windows 실기")
    parser.add_argument("--list", action="store_true", help="행의 표만 찍는다")
    parser.add_argument("--only", default="", metavar="NW4,NW5", help="이 행이 든 시나리오만")
    parser.add_argument("--distro", default="", help="WSL 배포판(기본: WSL 의 기본값)")
    parser.add_argument("--wsl-python", default="python3", help="WSL 의 파이썬(NW64 는 pytest)")
    parser.add_argument("--port", type=int, help="시험 서버의 포트(기본: 빈 것)")
    parser.add_argument("--old-port", type=int, help=f"{OLD_TAG} 서버의 포트(기본: 빈 것)")
    parser.add_argument("--dir", help="시험 폴더를 만들 자리(기본: ~/.local/share)")
    args = parser.parse_args(words)
    if args.list:
        print(table(Report()))
        return 0
    for port in (args.port, args.old_port):
        problem = server_problem(f"http://127.0.0.1:{port}") if port is not None else None
        if problem:
            print(f"m5y_live: {problem}", file=sys.stderr)
            return 2
    if sys.platform != "win32":
        print("m5y_live: this run needs native Windows", file=sys.stderr)
        return 2
    return run(args)


def _entry() -> NoReturn:
    sys.exit(main())


if __name__ == "__main__":
    _entry()
