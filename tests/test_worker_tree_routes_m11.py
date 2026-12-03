"""M11 PR2 — 워커가 manifest 와 blob 을 받는 서버 쪽 라우트(`docs/m11-workplan.md` §4.6).

서버는 실제 in-process HTTP 서버이고 워커 역할은 이 파일의 HTTP 호출이 전부다. 해시를 주면 파일
내용을 내주는 길이라서 해시 · 개수 · 세션 · 잡 번호는 모두 믿지 않는 입력으로 다룬다.

- SH26: 자기 잡 manifest 에 없는 해시는 서버에 있든 없든 같은 400(존재 오라클 없음), 남의 세션 ·
  남의 잡은 403
- SH44: tar 로 올린 잡 · git_ref 잡은 404 `no_manifest`, 그래도 `GET …/tree` 는 오늘 그대로
- SH45: 등록 응답의 `tree_blobs` · SH79: token 범위 서버는 알리지 않고 두 라우트도 404
- SH46: 서버 blob 파일이 사라지면 409 `blob_missing` 과 로그 한 줄
- SH64: 한 요청 512개까지, 513개는 400 `too_many_blobs`, 64 KiB 넘는 본문은 413
- SH89: 틀린 메서드는 405 이고 `finish` 로 가지 않는다 · 응답은 `Content-Length` 가 있고 임시 파일이
  남지 않는다
"""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import tarfile
from typing import Any

import pytest

from remote_ci_monitor.core.model import RUNNING
from remote_ci_monitor.materialize import blob_path
from test_worker_api import WorkerServer, tar_members

OTHER_WORKER = "build-03"
WORKER = "build-02"

FILES: dict[str, bytes] = {
    "README.md": b"hello from the tree\n",
    "src/main.py": b"print('main')\n",
    "src/util.py": b"print('util')\n",
    "bin/run.sh": b"#!/bin/sh\necho run\n",
}
LINKS = {"latest": "src/main.py"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def srv(tmp_path):
    s = WorkerServer(tmp_path)
    yield s
    s.close()


def started(srv: WorkerServer, files: dict[str, bytes] = FILES, links=LINKS, worker=WORKER) -> int:
    """캐시 업로드로 queued 가 된 tree 잡 하나를 `worker` 가 claim 한 상태."""
    jid = srv.cache_job(files, links)
    srv.registered(worker)
    assert srv.claimed(worker) == jid
    return jid


def get_manifest(srv: WorkerServer, worker: str, jid: int):
    return srv.req("GET", f"/worker/jobs/{jid}/manifest", token=worker, raw=True)


def post_blobs(srv: WorkerServer, worker: str, jid: int, hashes: Any, *, body: bytes | None = None):
    """세션은 요청 도우미가 헤더로 싣는다(본문이 JSON 이 아니라 bytes 라서)."""
    data = body if body is not None else json.dumps({"sha256": hashes}).encode()
    return srv.req(
        "POST",
        f"/worker/jobs/{jid}/blobs",
        token=worker,
        body=data,
        headers={"Content-Type": "application/json"},
        raw=True,
    )


def tar_names(data: bytes) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        for m in tf.getmembers():
            fh = tf.extractfile(m)
            assert fh is not None
            out[m.name] = fh.read()
    return out


def event_count(srv: WorkerServer) -> int:
    conn = sqlite3.connect(str(srv.cfg.data_dir / "rcm.sqlite3"))
    try:
        return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        conn.close()


def test_sh45_a_global_scope_server_tells_the_worker_it_serves_blobs(srv):
    # SH45
    body = srv.registered(WORKER)
    assert body["tree_blobs"] is True
    assert body["worker_protocol"] == 2


def test_sh79_a_token_scope_server_does_not_offer_the_blob_routes(tmp_path):
    # SH79 — token 범위는 워커 디스크에 여러 토큰의 내용이 오래 남지 않게 알리지 않는다
    s = WorkerServer(tmp_path, snapshot_cache_scope="token")
    try:
        assert s.registered(WORKER)["tree_blobs"] is False
        jid = started(s)
        status, _headers, raw = get_manifest(s, WORKER, jid)
        assert (status, json.loads(raw)["code"]) == (404, "no_manifest")
        status, _headers, raw = post_blobs(s, WORKER, jid, [sha(FILES["README.md"])])
        assert (status, json.loads(raw)["code"]) == (404, "no_manifest")
        assert s.tree(WORKER, jid)[0] == 200  # 되돌아가는 길은 그대로다
    finally:
        s.close()


def test_sh79_a_server_without_the_snapshot_cache_does_not_offer_the_blob_routes(tmp_path):
    # SH79 — 스냅샷 캐시를 끈 서버도 같다(캐시 잡이 없으니 manifest 도 없다)
    s = WorkerServer(tmp_path, snapshot_cache=False)
    try:
        assert s.registered(WORKER)["tree_blobs"] is False
    finally:
        s.close()


def test_sh44_manifest_route_gives_files_and_links_and_nothing_internal(srv):
    # SH44
    jid = started(srv)
    status, headers, raw = get_manifest(srv, WORKER, jid)
    assert status == 200, raw
    doc = json.loads(raw)
    assert set(doc) == {"files", "links"}  # `missing` · `blob_prefix` 는 서버 안의 값이다
    assert doc["links"] == [{"path": "latest", "target": "src/main.py"}]
    assert {f["path"]: f["sha256"] for f in doc["files"]} == {p: sha(d) for p, d in FILES.items()}
    assert all(set(f) == {"path", "mode", "size", "sha256"} for f in doc["files"])
    assert {f["path"]: f["size"] for f in doc["files"]} == {p: len(d) for p, d in FILES.items()}
    assert headers.get("Content-Type", "").startswith("application/json")


def test_sh44_a_tar_job_has_no_manifest_but_its_tree_is_still_served(srv):
    # SH44 — tar 로 올린 잡에는 manifest 가 없다
    jid = srv.queued_job()
    srv.registered(WORKER)
    assert srv.claimed(WORKER) == jid
    status, _headers, raw = get_manifest(srv, WORKER, jid)
    assert (status, json.loads(raw)["code"]) == (404, "no_manifest")
    status, _headers, data = srv.tree(WORKER, jid)
    assert status == 200 and tar_members(data)  # 오늘과 같은 tar


def test_sh44_a_git_ref_job_answers_like_the_tree_route(srv):
    # SH44 — git_ref 잡은 `GET …/tree` 와 같은 문장의 404
    jid = srv.git_ref_job()
    srv.registered(WORKER)
    assert srv.claimed(WORKER) == jid
    status, _headers, raw = get_manifest(srv, WORKER, jid)
    assert status == 404
    assert json.loads(raw)["error"] == "git_ref jobs are fetched by the worker"
    status, _headers, raw = post_blobs(srv, WORKER, jid, [sha(b"x")])
    assert status == 404


def test_sh44_manifest_route_refuses_other_workers_and_closed_jobs(srv):
    # SH44 — 세션이 있고 자기 활성 잡일 때만 답한다
    jid = started(srv)
    srv.registered(OTHER_WORKER)
    assert get_manifest(srv, OTHER_WORKER, jid)[0] == 403
    assert srv.finish(WORKER, jid, "succeeded", exit_code=0)[0] == 200
    status, _headers, raw = get_manifest(srv, WORKER, jid)
    assert (status, json.loads(raw)["code"]) == (409, "job_closed")
    status, _headers, raw = post_blobs(srv, WORKER, jid, [sha(FILES["README.md"])])
    assert (status, json.loads(raw)["code"]) == (409, "job_closed")


def test_sh26_a_hash_outside_the_jobs_manifest_is_the_same_400_whether_the_server_has_it(srv):
    # SH26 — 서버에 있는 해시(남의 잡 blob)와 없는 해시가 같은 답이다. 존재 오라클이 없다
    jid = started(srv)
    secret = b"someone else's file\n"
    srv.cache_job({"secret.txt": secret}, token="bob")
    assert blob_path(srv.cfg.data_dir / "blobs", sha(secret)).is_file()
    have = post_blobs(srv, WORKER, jid, [sha(secret)])
    lack = post_blobs(srv, WORKER, jid, [sha(b"nobody has this\n")])
    assert have[0] == lack[0] == 400
    assert json.loads(have[2]) == json.loads(lack[2])
    assert json.loads(have[2])["code"] == "blob_not_in_manifest"
    assert secret not in have[2] and secret not in lack[2]
    # 하나라도 밖이면 나머지가 안에 있어도 거절한다 — 아무 바이트도 내지 않는다
    mixed = post_blobs(srv, WORKER, jid, [sha(FILES["README.md"]), sha(secret)])
    assert mixed[0] == 400 and FILES["README.md"] not in mixed[2]


def test_sh26_another_session_or_another_job_is_403_with_no_bytes(srv):
    # SH26 — 남의 세션(다른 워커의 유효한 세션) · 남의 잡 번호
    mine = started(srv)
    srv.registered(OTHER_WORKER)
    theirs = srv.cache_job({"o.txt": b"other worker's tree\n"})
    assert srv.claimed(OTHER_WORKER) == theirs
    asks = [
        (OTHER_WORKER, mine, sha(FILES["README.md"])),
        (WORKER, theirs, sha(b"other worker's tree\n")),
    ]
    for who, jid, h in asks:
        status, _headers, raw = post_blobs(srv, who, jid, [h])
        assert status == 403, raw
        assert b"hello from the tree" not in raw and b"other worker's tree" not in raw
        assert get_manifest(srv, who, jid)[0] == 403


def test_sh26_the_blob_route_serves_exactly_the_asked_blobs(srv):
    # SH26 — 정상: manifest 안의 해시는 그 내용을 멤버 이름 = 해시인 tar.gz 로 받는다
    jid = started(srv)
    want = [sha(FILES["README.md"]), sha(FILES["src/util.py"])]
    status, headers, raw = post_blobs(srv, WORKER, jid, want)
    assert status == 200 and headers["Content-Type"] == "application/gzip"
    assert tar_names(raw) == {
        sha(FILES["README.md"]): FILES["README.md"],
        sha(FILES["src/util.py"]): FILES["src/util.py"],
    }


def test_sh46_a_blob_file_missing_on_the_server_is_409_and_the_job_is_logged(srv):
    # SH46
    lines: list[str] = []
    srv.app.log = lines.append  # type: ignore[method-assign]
    jid = started(srv)
    h = sha(FILES["README.md"])
    blob_path(srv.cfg.data_dir / "blobs", h).unlink()
    status, _headers, raw = post_blobs(srv, WORKER, jid, [h])
    assert status == 409 and json.loads(raw)["code"] == "blob_missing"
    assert any(f"#{jid}" in line and "blob" in line for line in lines), lines
    assert FILES["README.md"] not in raw


def test_sh64_a_request_may_ask_for_512_blobs_and_not_513(tmp_path):
    # SH64 — 512 는 200, 513 은 400 `too_many_blobs`(중복은 한 번으로 센다)
    srv = WorkerServer(tmp_path, max_snapshot_bytes=10_000_000)  # 513 멤버 tar 는 10 KB 를 넘는다
    files = {f"f{i:03d}.txt": f"{i:04d}".encode() for i in range(513)}
    try:
        _sh64_512_and_513(srv, files)
    finally:
        srv.close()


def _sh64_512_and_513(srv: WorkerServer, files: dict[str, bytes]) -> None:
    jid = started(srv, files, {})
    hashes = sorted({sha(d) for d in files.values()})
    assert len(hashes) == 513
    ok = post_blobs(srv, WORKER, jid, hashes[:512])
    assert ok[0] == 200 and len(tar_names(ok[2])) == 512
    dup = post_blobs(srv, WORKER, jid, hashes[:512] + hashes[:100])
    assert dup[0] == 200 and len(tar_names(dup[2])) == 512
    too = post_blobs(srv, WORKER, jid, hashes)
    assert too[0] == 400 and json.loads(too[2])["code"] == "too_many_blobs"
    assert b'"error"' in too[2] and not too[2].startswith(b"\x1f\x8b")  # 본문에 tar 가 없다


def test_sh64_a_body_over_64_kib_is_413_and_a_malformed_body_is_400(srv):
    # SH64
    jid = started(srv)
    huge = json.dumps({"sha256": [sha(b"x")] * 2000}).encode()
    assert len(huge) > 64 * 1024
    status, _headers, raw = post_blobs(srv, WORKER, jid, None, body=huge)
    assert status == 413 and FILES["README.md"] not in raw
    h = sha(FILES["README.md"])
    for bad in (
        [h.upper()],
        ["not-a-hash"],
        [h[:-1]],
        [1],
        h,
        {"sha256": [h]},
        [],
    ):
        status, _headers, raw = post_blobs(srv, WORKER, jid, bad)
        assert status == 400, (bad, raw)
        assert FILES["README.md"] not in raw
    status, _headers, raw = post_blobs(srv, WORKER, jid, None, body=b'{"sha256": ')
    assert status == 400
    status, _headers, raw = post_blobs(srv, WORKER, jid, None, body=b'["a"]')
    assert status == 400


def test_sh89_a_wrong_method_is_405_and_never_reaches_finish(srv):
    # SH89 — `manifest` · `blobs` 가 `worker_finish` 로 흘러가지 않는다
    jid = started(srv)
    before_view = srv.view(jid)
    before_events = event_count(srv)
    for method, path in (
        ("GET", f"/worker/jobs/{jid}/blobs"),
        ("POST", f"/worker/jobs/{jid}/manifest"),
        ("PUT", f"/worker/jobs/{jid}/blobs"),
        ("PUT", f"/worker/jobs/{jid}/manifest"),
    ):
        status, _headers, raw = srv.req(method, path, token=WORKER, json_body=None, raw=True)
        assert status == 405, (method, path, raw)
    assert srv.store.get_job(jid).state == RUNNING
    assert srv.view(jid) == before_view
    assert event_count(srv) == before_events


def test_sh89_the_blob_answer_has_a_content_length_and_leaves_no_temp_file(srv):
    # SH89 — 응답은 임시 파일에 쓴 뒤 `Content-Length` 와 함께 흘리고, 끝나면 지운다
    jid = started(srv)
    want = [sha(FILES["README.md"]), sha(FILES["bin/run.sh"])]
    status, headers, raw = post_blobs(srv, WORKER, jid, want)
    assert status == 200
    assert int(headers["Content-Length"]) == len(raw)
    assert len(tar_names(raw)) == 2
    leftovers = [
        p.name for p in srv.app.job_dir(jid).iterdir() if p.name.startswith(".worker-blobs.")
    ]
    assert leftovers == []
    # 오류로 끝난 요청도 임시 파일을 남기지 않는다
    blob_path(srv.cfg.data_dir / "blobs", want[0]).unlink()
    assert post_blobs(srv, WORKER, jid, want)[0] == 409
    leftovers = [
        p.name for p in srv.app.job_dir(jid).iterdir() if p.name.startswith(".worker-blobs.")
    ]
    assert leftovers == []


def test_sh26_a_blob_prefix_that_leaves_the_blob_store_serves_nothing(srv):
    # SH26 — manifest.json 의 `blob_prefix` 도 믿지 않는다: 저장소 밖이면 아무것도 읽지 않는다
    jid = started(srv)
    path = srv.app.job_dir(jid) / "manifest.json"
    doc = json.loads(path.read_text())
    doc["blob_prefix"] = "../../escape/"
    path.write_text(json.dumps(doc))
    h = sha(FILES["README.md"])
    planted = srv.cfg.data_dir.parent / "escape" / h[:2]  # `blobs/../../escape` 가 가리키는 곳
    planted.mkdir(parents=True)
    (planted / h).write_bytes(b"planted\n")
    status, _headers, raw = post_blobs(srv, WORKER, jid, [h])
    assert status in (404, 409), raw
    assert b"planted" not in raw


# ── 진짜 `WorkerClient` 로 같은 라우트를 부른다 ──────────────────────────────


def real_client(srv: WorkerServer, who: str = WORKER):
    """세션까지 맞춘 진짜 클라이언트 — 요청 도우미가 아니라 워커가 쓰는 코드로 부른다."""
    from remote_ci_monitor import client as client_mod

    wc = client_mod.WorkerClient(f"http://127.0.0.1:{srv.port}", srv.tokens[who])
    wc.session_id = srv.session(who)
    return wc


def test_sh44_the_worker_client_reads_the_manifest_and_streams_the_blobs(srv):
    # SH44 · SH89 — 클라이언트 쪽: 세션은 헤더로 가고(본문에 없다), 스트림은 끝까지 읽혀야 끝난다
    jid = started(srv)
    wc = real_client(srv)
    doc = wc.manifest(jid)
    assert {f["path"] for f in doc["files"]} == set(FILES) and set(doc) == {"files", "links"}
    want = [sha(FILES["README.md"]), sha(FILES["bin/run.sh"])]
    with wc.blobs(jid, want) as stream:
        data = stream.read()
    assert tar_names(data) == {sha(FILES[p]): FILES[p] for p in ("README.md", "bin/run.sh")}


def test_sh26_the_worker_client_refuses_an_answer_bigger_than_the_bound(srv):
    # SH26 — 서버가 말한 `Content-Length` 도 믿지 않는다: 상한을 넘게 보내면 502 `ClientError`
    from remote_ci_monitor.client import ClientError

    jid = started(srv)
    wc = real_client(srv)
    with pytest.raises(ClientError) as e:
        with wc.blobs(jid, [sha(FILES["README.md"])], max_bytes=10) as stream:
            while stream.read(4):
                pass
    assert e.value.status == 502


def test_sh26_the_worker_client_turns_a_refusal_into_a_client_error_with_the_status(srv):
    # SH26 — 4xx 는 상태 그대로 `ClientError`(워커가 되돌아가기로 읽는다), 본문 코드도 실린다
    from remote_ci_monitor.client import ClientError

    jid = started(srv)
    wc = real_client(srv)
    with pytest.raises(ClientError) as e:
        with wc.blobs(jid, [sha(b"not in the manifest")]):
            pass
    assert e.value.status == 400 and e.value.body.get("code") == "blob_not_in_manifest"
    srv.registered(OTHER_WORKER)
    with pytest.raises(ClientError) as e2:
        real_client(srv, OTHER_WORKER).manifest(jid)
    assert e2.value.status == 403
