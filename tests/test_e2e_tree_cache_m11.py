"""M11 PR2 e2e — 진짜 `rcm serve` + 진짜 `rcm worker`, 한 머신의 두 프로세스(명세 §7.3).

워커와 서버 사이에 세어 주는 중계(`CountingProxy`)를 둔다. 서버가 그 잡에 보낸 본문 바이트와 요청이
어떤 경로로 갔는지를 그 기록으로 본다. 잡의 스크립트(`scripts/hashes.py`)는 워크스페이스의 모든
파일의 sha256 · 실행 비트 · 링크를 로그 한 줄로 찍는다 — 시험이 작업 폴더에서 같은 값을 다시 만들어
견준다. 워커 설정은 기본값(캐시 켜짐, 4 GiB)이다. 캐시를 끈 워커는 SH27 뿐이다.

- SH24 · SH25: 같은 트리의 둘째 잡은 manifest 만, 파일 하나만 바뀐 잡은 그 파일만 받는다.
  캐시 blob 의 비트 하나를 바꿔 두면 다시 받는다
- SH27: 캐시를 모르는 워커(끈 워커)는 오늘처럼 `GET …/tree` 로 서버가 조립한 tar 를 받는다
- SH48: 캐시 자리를 쓸 수 없으면(폴더 자리에 파일) 잡이 `GET …/tree` 로 끝난다
- SH49: `tree_blobs` 를 말하지 않는 서버에는 `…/manifest` 를 부르지 않는다
- SH52: `tree_cache_max_bytes` 가 든 넘기기 문서로 Rust 워커가 뜬다(cargo 있을 때)
- SH65: 파일 1,500개는 `…/blobs` 3번 이상, 한 번에 512개 이하
- SH79: token 범위 서버에서는 캐시 길을 쓰지 않는다
"""

from __future__ import annotations

import json
import os
import re
import socket
import stat
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

from test_e2e_worker import Stack, WorkerProc, last_json, rcm

JOB_TIMEOUT = "90"

HASHES_PY = """\
import hashlib
import json
import os

for root, dirs, files in os.walk("."):
    names = list(files) + [d for d in dirs if os.path.islink(os.path.join(root, d))]
    for name in names:
        path = os.path.join(root, name)
        rel = os.path.relpath(path)
        if os.path.islink(path):
            value = "-> " + os.readlink(path)
        else:
            with open(path, "rb") as fh:
                value = [hashlib.sha256(fh.read()).hexdigest(), os.access(path, os.X_OK)]
        print("RCMENT " + json.dumps([rel, value]), flush=True)
"""

HASHES_TOML = """
[[presets]]
name = "hashes"
pool = "linux"
argv = ["{python}", "scripts/hashes.py"]
timeout_seconds = 60
"""


# ── 세어 주는 중계 ───────────────────────────────────────────────────────────


class Rec:
    def __init__(self) -> None:
        self.method = ""
        self.path = ""
        self.req_body = b""
        self.resp_bytes = 0
        self.resp_body = b""
        self.status = 0


class CountingProxy:
    """워커 → 중계 → 서버. 요청마다 (메서드, 경로, 64 KiB 까지의 요청 본문, 응답 본문 바이트).
    `strip` 이 있으면 등록 응답에서 그 키를 뺀다 — 그 키를 모르는 서버(옛 판 대역)다."""

    def __init__(self, upstream_port: int, *, strip: str | None = None):
        self.upstream = ("127.0.0.1", upstream_port)
        self.strip = strip
        self.records: list[Rec] = []
        self._lock = threading.Lock()
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(64)
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        try:
            self._listener.close()
        except OSError:
            pass

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client: socket.socket) -> None:
        rec = Rec()
        try:
            up = socket.create_connection(self.upstream, timeout=30)
        except OSError:
            client.close()
            return
        up.settimeout(None)
        back = threading.Thread(target=self._back, args=(up, client, rec), daemon=True)
        back.start()
        self._forward(client, up, rec)
        back.join(60)
        for s in (up, client):
            try:
                s.close()
            except OSError:
                pass

    def _forward(self, client: socket.socket, up: socket.socket, rec: Rec) -> None:
        head = b""
        got_head = False
        while True:
            try:
                data = client.recv(65536)
            except OSError:
                break
            if not data:
                break
            if not got_head:
                head += data
                end = head.find(b"\r\n\r\n")
                if end >= 0:
                    got_head = True
                    line = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
                    rec.method, rec.path = line[0], line[1]
                    rec.req_body = head[end + 4 :][:65536]
                    with self._lock:
                        self.records.append(rec)
            elif len(rec.req_body) < 65536:
                rec.req_body += data[: 65536 - len(rec.req_body)]
            try:
                up.sendall(data)
            except OSError:
                break
        try:
            up.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def _back(self, up: socket.socket, client: socket.socket, rec: Rec) -> None:
        buf = b""
        head_len = -1
        want = 0
        rewrite = False
        while True:
            try:
                data = up.recv(65536)
            except OSError:
                break
            if not data:
                break
            if head_len < 0:
                buf += data
                end = buf.find(b"\r\n\r\n")
                if end < 0:
                    continue
                head_len = end + 4
                head = buf[:end].decode("latin-1")
                rec.status = int(head.split(" ", 2)[1])
                m = re.search(r"(?im)^content-length:\s*(\d+)", head)
                want = int(m.group(1)) if m else 0
                rewrite = self.strip is not None and rec.path == "/worker/register"
                data = buf[head_len:]
                if rewrite:
                    buf = buf[:head_len]
                    body = data
                    while len(body) < want:
                        more = up.recv(65536)
                        if not more:
                            break
                        body += more
                    doc = json.loads(body)
                    doc.pop(self.strip, None)
                    new = json.dumps(doc).encode()
                    fixed = re.sub(
                        rb"(?im)^content-length:\s*\d+", b"Content-Length: %d" % len(new), buf[:-4]
                    )
                    rec.resp_bytes, rec.resp_body = len(new), new
                    try:
                        client.sendall(fixed + b"\r\n\r\n" + new)
                    except OSError:
                        pass
                    break
                try:
                    client.sendall(buf[:head_len])
                except OSError:
                    break
            rec.resp_bytes += len(data)
            if len(rec.resp_body) < 65536:
                rec.resp_body += data[: 65536 - len(rec.resp_body)]
            try:
                client.sendall(data)
            except OSError:
                break
        try:
            client.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def for_job(self, job_id: int) -> list[Rec]:
        prefix = f"/worker/jobs/{job_id}/"
        with self._lock:
            return [r for r in self.records if r.path.startswith(prefix)]

    def paths(self, job_id: int) -> list[str]:
        return [f"{r.method} {r.path.rsplit('/', 1)[1]}" for r in self.for_job(job_id)]

    def body_bytes(self, job_id: int) -> int:
        return sum(r.resp_bytes for r in self.for_job(job_id))


# ── 하네스 ───────────────────────────────────────────────────────────────────


class Lab:
    def __init__(
        self,
        tmp_path: Path,
        *,
        scope: str | None = None,
        strip: str | None = None,
        worker_toml: str | None = None,
        in_the_way: bool = False,
    ):
        self.tmp = tmp_path
        self.stack = Stack(tmp_path)
        cfg = self.stack.server.config
        text = cfg.read_text()
        if scope is not None:
            assert text.count("snapshot_cache = true\n") == 1
            text = text.replace(
                "snapshot_cache = true\n",
                f'snapshot_cache = true\nsnapshot_cache_scope = "{scope}"\n',
            )
        cfg.write_text(text + HASHES_TOML.format(python=sys.executable))
        self.tree = tmp_path / "tree"
        (self.tree / "scripts").mkdir(parents=True)
        (self.tree / "scripts" / "hashes.py").write_text(HASHES_PY)
        self.worker_config: Path | None = None
        if worker_toml is not None:
            self.worker_config = tmp_path / "worker.toml"
            self.worker_config.write_text(worker_toml)
        self.stack.server.start()
        self.proxy = CountingProxy(self.stack.server.port, strip=strip)
        if in_the_way:
            self.stack.worker_data.mkdir(parents=True)
            (self.stack.worker_data / "tree-cache").write_bytes(
                b"a file where the cache folder goes"
            )
        self.worker = WorkerProc(
            self.stack.server,
            self.stack.worker_token,
            self.stack.worker_data,
            tmp_path / "worker-1.log",
            config=self.worker_config,
        )
        self.worker.argv[self.worker.argv.index("--server") + 1] = self.proxy.url
        self.stack.workers.append(self.worker)
        self.worker.start(self.stack.client_token)

    @property
    def cache_dir(self) -> Path:
        return self.stack.worker_data / "tree-cache"

    def run(self) -> int:
        """작업 폴더를 `hashes` 로 낸다. 잡 번호. 잡은 `succeeded` 여야 한다."""
        out = rcm(
            "run", "hashes", "--no-join", "--timeout", JOB_TIMEOUT,
            env=self.stack.env, cwd=self.tree, timeout=120,
        )  # fmt: skip
        assert out.returncode == 0, out.stderr + out.stdout
        body = last_json(out.stdout)
        assert body["state"] == "succeeded", body
        return int(body["id"])

    def listed(self, job_id: int) -> dict[str, Any]:
        """잡이 로그에 찍은 워크스페이스의 모든 파일(sha256 · 실행 비트 · 링크)."""
        log = (self.stack.server.data_dir / "jobs" / str(job_id) / "log.txt").read_text()
        lines = [ln for ln in log.splitlines() if ln.startswith("RCMENT ")]
        assert lines, log[-2000:]
        return {rel: value for rel, value in (json.loads(ln[len("RCMENT ") :]) for ln in lines)}

    def expected(self) -> dict[str, Any]:
        """작업 폴더에서 같은 값을 다시 만든다(`HASHES_PY` 와 같은 규칙)."""
        import hashlib

        out: dict[str, Any] = {}
        for root, dirs, files in os.walk(self.tree):
            names = list(files) + [d for d in dirs if os.path.islink(os.path.join(root, d))]
            for name in names:
                path = os.path.join(root, name)
                rel = os.path.relpath(path, self.tree)
                if os.path.islink(path):
                    out[rel] = "-> " + os.readlink(path)
                else:
                    data = Path(path).read_bytes()
                    out[rel] = [hashlib.sha256(data).hexdigest(), os.access(path, os.X_OK)]
        return out

    def teardown(self) -> None:
        self.proxy.close()
        self.stack.teardown()


@pytest.fixture
def lab_factory(tmp_path):
    made: list[Lab] = []

    def make(**kw: Any) -> Lab:
        lab = Lab(tmp_path, **kw)
        made.append(lab)
        return lab

    yield make
    for lab in made:
        lab.teardown()


def populate(lab: Lab) -> bytes:
    """실행 파일 · 링크 · 1 MB 짜리 압축 안 되는 파일 · 작은 파일을 둔다. 큰 파일의 내용을 준다."""
    t = lab.tree
    (t / "assets").mkdir()
    big = os.urandom(1_000_000)
    (t / "assets" / "blob.bin").write_bytes(big)
    (t / "data").mkdir()
    (t / "data" / "notes.txt").write_bytes(os.urandom(300))
    (t / "README.md").write_text("tree cache e2e\n")
    (t / "bin").mkdir()
    tool = t / "bin" / "tool.sh"
    tool.write_text("#!/bin/sh\necho tool\n")
    tool.chmod(0o755)
    (t / "latest").symlink_to("README.md")
    return big


def blob_files(cache: Path) -> list[Path]:
    return sorted(p for p in cache.rglob("*") if p.is_file() and not p.name.endswith(".part"))


# ── SH24 · SH25 ─────────────────────────────────────────────────────────────


def test_sh24_sh25_the_second_job_downloads_a_manifest_and_a_flipped_blob_is_fetched_again(
    lab_factory,
):
    # SH24 — 같은 트리의 둘째 잡은 manifest + 1 KiB 이하, 파일 하나만 바뀐 잡은 그 파일 크기를
    # 더한 값 이하이고 워크스페이스의 모든 파일의 sha256 이 같다. 한계: 이 상한(+1 KiB)은 여기 쓰는
    # 300 바이트 파일에서 지킨다. 압축 안 되는 큰 파일을 바꾸면 그 파일에 약 0.03% 의 gzip · tar
    # 머리가 더 붙는다(300 MB 에서 95 KB, 검토 1라운드 F5). 수정 시각은 비교하지 않는다
    lab = lab_factory()
    big = populate(lab)
    first = lab.run()
    assert lab.listed(first) == lab.expected()
    assert lab.proxy.body_bytes(first) >= len(big)  # 빈 캐시는 모자란 것을 다 받는다
    assert stat.S_IMODE(lab.cache_dir.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in blob_files(lab.cache_dir))

    second = lab.run()
    assert lab.listed(second) == lab.expected()
    manifest = next(r for r in lab.proxy.for_job(second) if r.path.endswith("/manifest"))
    assert lab.proxy.body_bytes(second) <= manifest.resp_bytes + 1024, lab.proxy.paths(second)
    assert not any(p.endswith("/tree") or p.endswith("/blobs") for p in lab.proxy.paths(second))

    changed = os.urandom(300)
    (lab.tree / "data" / "notes.txt").write_bytes(changed)
    third = lab.run()
    assert lab.listed(third) == lab.expected()
    manifest = next(r for r in lab.proxy.for_job(third) if r.path.endswith("/manifest"))
    assert lab.proxy.body_bytes(third) <= manifest.resp_bytes + len(changed) + 1024, (
        lab.proxy.paths(third)
    )

    # SH25 — 캐시의 큰 blob 의 비트 하나를 바꿔 두면 그 blob 을 다시 받고 워크스페이스는 맞다
    import hashlib

    victim = hashlib.sha256(big).hexdigest()
    path = next(p for p in blob_files(lab.cache_dir) if p.name == victim)
    raw = bytearray(path.read_bytes())
    raw[len(raw) // 2] ^= 0x01
    path.write_bytes(bytes(raw))
    fourth = lab.run()
    assert lab.listed(fourth) == lab.expected()
    asked = [json.loads(r.req_body)["sha256"] for r in lab.proxy.for_job(fourth)
             if r.path.endswith("/blobs")]  # fmt: skip
    assert asked == [[victim]]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == victim  # 캐시도 고쳐졌다


# ── SH27 ────────────────────────────────────────────────────────────────────


def test_sh27_a_worker_that_does_not_know_the_cache_gets_the_servers_tar(lab_factory):
    # SH27 — 캐시를 모르는 워커(끈 워커)는 오늘처럼 `GET …/tree` 로 서버가 조립한 tar 를 받는다
    lab = lab_factory(worker_toml="tree_cache_max_bytes = 0\n")
    populate(lab)
    job = lab.run()
    assert lab.listed(job) == lab.expected()
    assert lab.proxy.paths(job).count("GET tree") == 1
    assert not any(p.endswith("/manifest") or p.endswith("/blobs") for p in lab.proxy.paths(job))
    tar = lab.stack.server.data_dir / "jobs" / str(job) / "tree.tar.gz"
    tree = next(r for r in lab.proxy.for_job(job) if r.path.endswith("/tree"))
    assert tar.is_file() and tree.resp_bytes == tar.stat().st_size  # 오늘과 같은 tar
    assert not lab.cache_dir.exists()


# ── SH48 ────────────────────────────────────────────────────────────────────


def test_sh48_a_cache_folder_that_cannot_be_made_falls_back_to_the_whole_tar(lab_factory):
    # SH48 — 캐시 자리에 파일이 있다(어떤 OSError 든 되돌아가기다). 워커는 죽지 않고 잡은 끝난다
    lab = lab_factory(in_the_way=True)
    populate(lab)
    job = lab.run()
    assert lab.listed(job) == lab.expected()
    assert "GET tree" in lab.proxy.paths(job)
    assert not any(p.endswith("/blobs") for p in lab.proxy.paths(job))
    assert lab.worker.proc is not None and lab.worker.proc.poll() is None


# ── SH49 ────────────────────────────────────────────────────────────────────


def test_sh49_a_server_that_does_not_offer_blobs_is_never_asked_for_a_manifest(lab_factory):
    # SH49 — 등록 응답에서 `tree_blobs` 를 뺀 중계(옛 판 대역)
    lab = lab_factory(strip="tree_blobs")
    populate(lab)
    job = lab.run()
    assert lab.listed(job) == lab.expected()
    register = next(r for r in lab.proxy.records if r.path == "/worker/register")
    assert "tree_blobs" not in json.loads(register.resp_body)
    assert lab.proxy.paths(job).count("GET tree") == 1
    assert not any(p.endswith("/manifest") or p.endswith("/blobs") for p in lab.proxy.paths(job))


# ── SH65 ────────────────────────────────────────────────────────────────────


def test_sh65_fifteen_hundred_files_are_asked_for_512_at_a_time(lab_factory):
    # SH65 — 서로 다른 내용의 파일 1,500개: `…/blobs` 3번 이상, 각 요청의 해시가 512개 이하
    lab = lab_factory()
    many = lab.tree / "many"
    many.mkdir()
    for i in range(1500):
        (many / f"f{i:04d}.txt").write_text(f"file number {i}\n" * 3)
    job = lab.run()
    assert lab.listed(job) == lab.expected()
    asks = [json.loads(r.req_body)["sha256"] for r in lab.proxy.for_job(job)
            if r.path.endswith("/blobs")]  # fmt: skip
    assert len(asks) >= 3, lab.proxy.paths(job)
    assert all(len(a) <= 512 for a in asks)
    assert sum(len(a) for a in asks) >= 1500


# ── SH79 ────────────────────────────────────────────────────────────────────


def test_sh79_a_token_scope_server_is_not_asked_for_a_manifest(lab_factory):
    # SH79 — 등록 응답의 `tree_blobs` 가 false 이고 워커는 `GET …/tree` 로 받는다
    lab = lab_factory(scope="token")
    populate(lab)
    job = lab.run()
    assert lab.listed(job) == lab.expected()
    register = next(r for r in lab.proxy.records if r.path == "/worker/register")
    assert json.loads(register.resp_body)["tree_blobs"] is False
    assert lab.proxy.paths(job).count("GET tree") == 1
    assert not any(p.endswith("/manifest") or p.endswith("/blobs") for p in lab.proxy.paths(job))
    assert blob_files(lab.cache_dir) == []


# ── SH52 ────────────────────────────────────────────────────────────────────


@pytest.mark.slow
def test_sh52_the_rust_worker_starts_on_a_handoff_document_with_the_cache_key(tmp_path, request):
    # SH52 — 넘기기 문서에 `tree_cache_max_bytes` 가 든다. Rust 워커는 모르는 키라며 종료 2 로
    # 끝나지 않고 등록 요청을 보낸다(가짜 서버가 401 로 답하므로 끝은 종료 2 · 토큰 안내다)
    import rust_tool

    if not rust_tool.AVAILABLE:
        pytest.skip(rust_tool.SKIP_REASON)
    from test_rust_worker_m5u import _clean_env, _Recorder

    binary = rust_tool.release_binary(request)
    srv = _Recorder(
        401,
        {"error": "unauthorized"},
        {
            "/worker/spec?pool=mac": (200, {"worker_protocol": 2}),
            "/api/whoami": (200, {"name": "build-02"}),
        },
    )
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        cfg = tmp_path / "worker.toml"
        cfg.write_text(
            f'implementation = "rust"\nrust_binary = "{binary}"\n'
            f'server = "http://127.0.0.1:{srv.server_port}"\npool = "mac"\n'
            f'data_dir = "{tmp_path / "data"}"\ntree_cache_max_bytes = 134217728\n'
        )
        env = _clean_env(tmp_path)
        env["RCM_WORKER_TOKEN"] = "tok-for-sh52"
        done = subprocess.run(
            [sys.executable, "-m", "remote_ci_monitor.cli", "worker", "--config", str(cfg),
             "--no-follow"],
            env=env, capture_output=True, text=True, timeout=60, check=False,
        )  # fmt: skip
    finally:
        srv.shutdown()
        srv.server_close()
    assert "unknown key" not in done.stderr and "tree_cache_max_bytes" not in done.stderr, (
        done.stderr
    )
    assert "set RCM_WORKER_TOKEN" in done.stderr, done.stderr
    assert [s for s in srv.seen if s[1] == "/worker/register"], srv.seen
