"""e2e(M16 PR1 · LC12) — 감시기 쪽의 GitHub 토큰은 Linux 쪽 어디에도 없다.

오너의 Linux 기기에서 도는 `rcm-ci` 잡은 GitHub 토큰을 갖지 않는다(그래서 자기 상태를 못
올리고 감시기가 중계한다). 이 시험은 그 약속을 진짜 프로세스로 본다: 진짜 `rcm serve` 하나와
풀 `linux` 의 진짜 `rcm worker` 하나를 띄우고, 가짜 토큰 문자열을 감시기가 가진 자리 — 잡을
내는 `rcm run … --no-wait` 프로세스의 환경(`GH_TOKEN` · `GITHUB_TOKEN`) — 에만 둔다. 잡이 끝난
뒤 그 바이트가 서버 data 폴더 · 워커 data 폴더 · `GET /jobs/N` · `rcm jobs --json` · 이벤트 ·
서버와 워커 로그 어디에도 없어야 한다.

보존 시험이다: 서버와 워커는 제출자의 환경을 받은 적이 없으므로 PR1 이전에도 초록이다. 그래도
「없다」를 말하는 시험은 비어 있어서 초록일 수 있으니, 같은 검색이 잡의 표지(`m16-marker`)는
찾는지를 먼저 본다. 시험 틀(서버 · 워커 · 잡 조회)은 `tests/test_e2e_worker.py` 의 것을 그대로
쓴다.
"""

from __future__ import annotations

import json
from pathlib import Path

from test_e2e_worker import (
    CLIENT,
    POOL,
    WORKER,
    E2EServer,
    WorkerProc,
    last_json,
    rcm,
    wait_until,
)

#: 가짜 토큰 — 조각을 이어 만든다(소스에 토큰 꼴 글자가 통째로 남지 않게). 진짜 값이 아니다
SECRET = "".join(["ghp", "_", "m16WatcherOnly", "FakeToken", "0" * 10])
MARKER = "m16-marker"

SERVER_TOML = """\
[server]
bind = "127.0.0.1"
port = {port}
data_dir = "{data_dir}"
grace_seconds = 2
lanes = 1
worker_timeout_seconds = 10
worker_heartbeat_seconds = 1
worker_claim_wait_seconds = 2
disconnect_grace_seconds = 90

[[presets]]
name = "m16ci"
pool = "linux"
argv = ["sh", "-c", "env; echo ::rcm::summary::{marker}"]
timeout_seconds = 60
"""


class M16Server(E2EServer):
    """`E2EServer` 의 수명 · HTTP 도우미는 그대로, 설정만 이 파일의 것(프리셋 하나)."""

    def __init__(self, tmp_path: Path):
        super().__init__(tmp_path, marks=tmp_path)
        self.config.write_text(
            SERVER_TOML.format(port=self.port, data_dir=self.data_dir, marker=MARKER)
        )


def files_with(secret: str, *folders: Path) -> list[Path]:
    found = []
    for folder in folders:
        for path in folder.rglob("*"):
            if path.is_file() and secret.encode() in path.read_bytes():
                found.append(path)
    return found


def test_lc12_the_watchers_token_is_nowhere_on_the_linux_side(tmp_path: Path):
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "README.md").write_text("m16\n")
    server = M16Server(tmp_path)
    client_token = server.token(CLIENT)
    worker_token = server.token(WORKER, worker=True)
    worker_data = tmp_path / "worker-data"
    worker = WorkerProc(server, worker_token, worker_data, tmp_path / "worker.log")
    try:
        server.start()
        worker.start(client_token)
        # 감시기가 잡을 낼 때의 환경: 그 프로세스에만 토큰이 있다
        submit_env = {
            **server.client_env(client_token),
            "GH_TOKEN": SECRET,
            "GITHUB_TOKEN": SECRET,
        }
        out = rcm("run", "m16ci", "--no-wait", "--no-join", env=submit_env, cwd=tree)
        assert out.returncode == 0, out.stderr
        assert SECRET not in out.stdout + out.stderr
        job_id = int(last_json(out.stdout)["job_id"])

        def done() -> bool:
            status, doc = server.get(f"/jobs/{job_id}", client_token)
            return status == 200 and doc["state"] in ("succeeded", "failed", "lost", "cancelled")

        wait_until(done, 60, f"job #{job_id} to end")
        status, doc = server.get(f"/jobs/{job_id}", client_token)
        assert status == 200 and doc["state"] == "succeeded" and doc["pool"] == POOL, doc
        view = json.dumps(doc)
        listing = rcm("jobs", "--json", env=server.client_env(client_token))
        assert listing.returncode == 0, listing.stderr
        logs = rcm("logs", str(job_id), env=server.client_env(client_token))
        assert logs.returncode == 0, logs.stderr
        # 비어 있는 검색이 아니다 — 같은 길로 표지는 보인다
        assert MARKER in view and MARKER in logs.stdout
        assert MARKER in listing.stdout
    finally:
        worker.kill()
        server.stop()
    # 서버 · 워커의 data 폴더(DB 의 이벤트 · 잡 로그 포함)와 두 로그
    assert files_with(MARKER, server.data_dir), "the marker search found nothing — empty search"
    assert files_with(SECRET, server.data_dir, worker_data) == []
    for text in (view, listing.stdout, logs.stdout, server.log_text(), worker.log_text()):
        assert SECRET not in text
    # 잡 자신의 환경(`env` 가 찍은 것)에도 두 이름이 없다
    names = {line.split("=", 1)[0] for line in logs.stdout.splitlines() if "=" in line}
    assert "GH_TOKEN" not in names and "GITHUB_TOKEN" not in names
