"""M11 PR1 — 올리기 길마다 「돌 내용 = 사건의 해시」가 지켜지는가(§4.1 의 표).

한 잡에 올린 내용은 하나다(`manifest_sent` · `tar_sent`), 사건 `source_verified` 는 업로드가 끝나
`queued` 가 되는 트랜잭션에서 그 잡이 돌 manifest 로 쓴다, 마감은 잠금 하나 안에서 한다.

서버는 `test_reuse_submit_m11` 과 같은 `M5nServer`(주입 시계 · TOML)다. 두 업로드가 겹치는 경우는
스레드 대신 **잠금 앞의 훅**으로 순서를 정한다 — 실제로 겹친 두 요청을 흉내 내되 벽시계를 쓰지
않는다.
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from typing import Any

import pytest

import test_reuse_submit_m11 as base
from remote_ci_monitor.core.manifest import manifest_tree_hash, validate_manifest
from remote_ci_monitor.server import ApiError
from test_reuse_submit_m11 import (
    WORKER,
    events,
    mktree,
    other_tree,
    passed_job,
    post_job,
    reused_of,
    runs,
    send_blobs,
    send_manifest,
    snap_of,
    started,
    tree_job,
)
from test_server import TAR

srv = base.srv  # 같은 서버 픽스처


def job_dir_files(srv: Any, jid: int) -> set[str]:
    d = srv.app.job_dir(jid)
    return {p.name for p in d.iterdir()} if d.exists() else set()


def fresh_tree(tmp_path: Any, name: str, files: dict[str, str]) -> Any:
    """서버에 blob 이 하나도 없는 새 내용의 트리."""
    root = tmp_path / name
    root.mkdir()
    for rel, body in files.items():
        (root / rel).write_text(body)
    return snap_of(root)


@pytest.mark.parametrize("case", ["wrong_manifest", "tar"])
def test_sh59_a_job_that_never_proved_its_hash_is_never_the_source_of_a_reuse(srv, tmp_path, case):
    """#B 가 H 를 주장하고 다른 내용의 manifest 로(또는 tar 로) 돌아 통과해도, 그다음 정직한
    제출은 재사용되지 않는다 — #B 에는 `source_verified` 가 없다."""
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    if case == "wrong_manifest":
        other = other_tree(tmp_path)
        status, resp = post_job(srv, other, token="bob", claimed=snap.tree_hash)
        jid = int(resp["job_id"])
        status, up = send_manifest(srv, jid, other, "bob")
    else:
        status, resp = post_job(srv, snap, token="bob")
        jid = int(resp["job_id"])
        status, up = srv.req("PUT", f"/jobs/{jid}/tree", token="bob", body=TAR)
    assert status == 200 and up["state"] == "queued", up
    assert srv.claimed(WORKER) == jid
    assert srv.finish(WORKER, jid, "succeeded", exit_code=0)[0] == 200
    srv.clock.advance(5)
    assert events(srv, jid, "source_verified") == []
    honest, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, honest)


@pytest.mark.parametrize("extra", [{}, {"reuse": True}], ids=["old_client", "new_client"])
def test_sh62_a_pass_whose_blob_is_gone_makes_the_job_upload_and_run_with_either_request(
    srv, tmp_path, extra
):
    from remote_ci_monitor.materialize import blob_path

    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    shas = sorted({e.sha256 for e in snap.entries if e.kind != "link"})
    blob_path(srv.app.blobs_dir(), shas[0]).unlink()
    status, resp = post_job(srv, snap, token="bob", **extra)
    jid = int(resp["job_id"])
    status, up = send_manifest(srv, jid, snap, "bob")
    assert status == 200 and up["missing"] == [shas[0]] and reused_of(up) is None
    done = send_blobs(srv, jid, snap, up["missing"], "bob")  # `upload failed` 없이 올라간다
    assert done["state"] == "queued"
    assert runs(srv, jid)
    assert srv.finish(WORKER, jid, "failed", exit_code=3)[0] == 200
    got = srv.store.get_job(jid)
    assert got.state == "failed" and got.exit_code == 3  # 그 잡의 결과다


def test_sh80_a_tar_after_a_manifest_is_refused_and_leaves_the_job_alone(srv, tmp_path):
    snap = fresh_tree(tmp_path, "h", {"a.txt": "alpha\n", "b.txt": "beta\n"})
    status, resp = post_job(srv, snap)
    jid = int(resp["job_id"])
    status, up = send_manifest(srv, jid, snap)
    assert status == 200 and up["missing"], up  # blob 이 빠졌다 — 아직 uploading
    limit = srv.cfg.server.max_snapshot_bytes
    for body in (TAR, b"x" * (limit + 1)):  # 다른 내용의 tar · 상한을 넘는 tar
        status, err = srv.req("PUT", f"/jobs/{jid}/tree", token="alice", body=body)
        assert status == 409 and err["code"] == "manifest_sent", err
        job = srv.store.get_job(jid)
        assert job.state == "uploading"  # 크기 검사의 413 이 잡을 취소하지 않았다
        assert "tree.tar.gz" not in job_dir_files(srv, jid)
        assert events(srv, jid, "source_verified") == []
    done = send_blobs(srv, jid, snap, up["missing"])  # 정직한 클라이언트는 blob 을 이어 올린다
    assert done["state"] == "queued"
    assert events(srv, jid, "source_verified") == [{"tree_hash": snap.tree_hash}]


def test_sh81_the_last_manifest_is_the_content_and_the_event_follows_it(srv, tmp_path):
    big = fresh_tree(tmp_path, "x", {"a.txt": "x1\n", "b.txt": "x2\n"})
    claimed = fresh_tree(tmp_path, "h", {"a.txt": "x1\n"})  # 정직하다면 blob 은 X 의 것에 든다
    status, resp = post_job(srv, claimed, token="bob")
    jid = int(resp["job_id"])
    status, first = send_manifest(srv, jid, claimed, "bob")
    assert first["missing"], first  # H 의 blob 이 서버에 없다 — uploading
    # H 를 주장한 채 다른 내용 X 의 manifest 를 다시 보내고 X 의 blob 을 올린다
    status, again = send_manifest(srv, jid, big, "bob")
    assert status == 200 and again["missing"], again
    done = send_blobs(srv, jid, big, again["missing"], "bob")
    assert done["state"] == "queued"
    assert events(srv, jid, "source_verified") == []  # 마감 때의 manifest 는 H 가 아니다
    assert srv.claimed(WORKER) == jid
    assert srv.finish(WORKER, jid, "succeeded", exit_code=0)[0] == 200
    srv.clock.advance(5)
    honest, up = tree_job(srv, claimed)  # 이제 H 의 blob 이 서버에 있다(X 의 것에 들었다)
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, honest)


class HookLock:
    """업로드 마감 잠금을 감싼다 — 잠금에 **들어가기 직전** 한 번 `before` 를 부른다."""

    def __init__(self, real: Any, before: Any):
        self.real, self.before = real, before

    def __enter__(self) -> None:
        cb, self.before = self.before, None
        if cb is not None:
            cb()
        self.real.acquire()

    def __exit__(self, *exc: Any) -> None:
        self.real.release()

    def locked(self) -> bool:
        return bool(self.real.locked())


def test_sh82_the_finish_steps_of_each_path_run_inside_the_lock(srv, tmp_path):
    """잠금이 실제로 마감의 쓰기를 감싼다 — 잡 행을 쓰는 두 메서드가 불릴 때 잠금이 잡혀 있다."""
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    seen: list[tuple[str, bool]] = []
    real = srv.app._upload_finish_lock
    srv.app._upload_finish_lock = HookLock(real, None)
    originals = {
        name: getattr(srv.store, name) for name in ("update_source_fields", "mark_uploaded")
    }

    def watch(name: str):
        def inner(*a: Any, **kw: Any):
            seen.append((name, srv.app._upload_finish_lock.locked()))
            return originals[name](*a, **kw)

        return inner

    try:
        for name in originals:
            setattr(srv.store, name, watch(name))
        status, resp = post_job(srv, snap, token="alice", reuse=False)
        jid = int(resp["job_id"])
        manifest_through_app(srv, jid, snap)  # manifest 길의 마감
        status, resp = post_job(srv, snap, reuse=False, inputs={"scope": "fast"})
        tar_through_app(srv, int(resp["job_id"]))  # tar 길의 마감 (헤더 없는 tar)
    finally:
        for name, fn in originals.items():
            setattr(srv.store, name, fn)
        srv.app._upload_finish_lock = real
    assert {n for n, _ in seen} == set(originals), seen
    assert all(held for _, held in seen), seen


def tar_through_app(srv: Any, jid: int) -> dict[str, Any]:
    """`PUT …/tree`(헤더 없음)의 본문 받기와 마감을 앱 메서드로 직접 부른다."""
    token = srv.store.verify_token(srv.tokens["alice"])
    job = srv.app.begin_upload(jid, token, len(TAR))
    return srv.app.receive_upload(job, io.BytesIO(TAR), len(TAR))


def manifest_through_app(srv: Any, jid: int, snap: Any) -> dict[str, Any]:
    token = srv.store.verify_token(srv.tokens["alice"])
    return srv.app.receive_manifest(jid, token, snap.manifest())


def test_sh82_a_tar_that_meets_a_manifest_with_missing_blobs_is_refused_in_the_lock(srv, tmp_path):
    """manifest 가 `missing` 을 남긴 채(잡은 uploading) 먼저 마감하면 tar 는 잠금 안에서 409
    `manifest_sent` 를 받는다 — 디스패치의 검사가 아니라 마감 잠금 안의 검사다."""
    snap = fresh_tree(tmp_path, "m", {"a.txt": "alpha\n", "b.txt": "beta\n"})
    status, resp = post_job(srv, snap, reuse=False)
    jid = int(resp["job_id"])
    real = srv.app._upload_finish_lock
    srv.app._upload_finish_lock = HookLock(real, lambda: manifest_through_app(srv, jid, snap))
    try:
        with pytest.raises(ApiError) as err:
            tar_through_app(srv, jid)
        assert err.value.status == 409 and err.value.extra["code"] == "manifest_sent"
    finally:
        srv.app._upload_finish_lock = real
    files = job_dir_files(srv, jid)
    assert "manifest.json" in files and "tree.tar.gz" not in files
    assert "tree.tar.gz.part" not in files
    assert srv.store.get_job(jid).state == "uploading"


@pytest.mark.parametrize("first", ["manifest_wins", "tar_wins"])
def test_sh82_a_manifest_and_a_tar_that_overlap_leave_exactly_one_content(srv, tmp_path, first):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)  # blob 이 다 있으니 manifest 하나로 끝난다(`missing` 이 빈다)
    status, resp = post_job(srv, snap, token="alice", reuse=False)
    jid = int(resp["job_id"])
    real = srv.app._upload_finish_lock
    outcome: dict[str, Any] = {}
    try:
        if first == "manifest_wins":
            # tar 의 본문 받기가 끝난 뒤 마감에 들어가기 전에 manifest 가 먼저 마감한다
            srv.app._upload_finish_lock = HookLock(
                real, lambda: outcome.setdefault("m", manifest_through_app(srv, jid, snap))
            )
            with pytest.raises(ApiError) as err:
                tar_through_app(srv, jid)
            assert err.value.status == 409  # manifest 가 이미 잡을 queued 로 보냈다
            assert outcome["m"]["state"] == "queued"
            assert "tree.tar.gz.part" not in job_dir_files(srv, jid)
            files = job_dir_files(srv, jid)
            assert "manifest.json" in files and "tree.tar.gz" not in files
            assert events(srv, jid, "source_verified") == [{"tree_hash": snap.tree_hash}]
            # 원격 워커가 받는 tar 의 파일 sha256 이 사건의 해시가 말하는 manifest 와 같다
            assert srv.claimed(WORKER) == jid
            status, _h, raw = srv.tree(WORKER, jid)
            assert status == 200
            got: dict[str, str] = {}
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
                for m in tf:
                    if m.isfile():
                        got[m.name] = hashlib.sha256(tf.extractfile(m).read()).hexdigest()
            want = {e.path: e.sha256 for e in snap.entries if e.kind != "link"}
            assert got == want
            parsed = validate_manifest(snap.manifest(), max_bytes=10**7)
            assert manifest_tree_hash(parsed) == snap.tree_hash
        else:
            # manifest 의 임시 파일을 쓴 뒤 마감에 들어가기 전에 tar 가 먼저 마감한다
            srv.app._upload_finish_lock = HookLock(
                real, lambda: outcome.setdefault("t", tar_through_app(srv, jid))
            )
            with pytest.raises(ApiError) as err:
                manifest_through_app(srv, jid, snap)
            assert err.value.status == 409
            assert outcome["t"]["state"] == "queued"
            files = job_dir_files(srv, jid)
            assert "tree.tar.gz" in files and "manifest.json" not in files
            assert events(srv, jid, "source_verified") == []
            assert not [f for f in files if f.startswith(".manifest.")]
    finally:
        srv.app._upload_finish_lock = real


def test_sh90_a_manifest_on_a_job_that_holds_a_dead_tar_is_refused_without_a_trace(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    status, resp = post_job(srv, snap, token="alice")
    jid = int(resp["job_id"])
    real = srv.store.mark_uploaded

    def crash(*a: Any, **kw: Any) -> bool:
        raise RuntimeError("the server died here")

    srv.store.mark_uploaded = crash  # type: ignore[method-assign]
    try:
        status, _ = srv.req("PUT", f"/jobs/{jid}/tree", token="alice", body=TAR)
        assert status >= 500
    finally:
        srv.store.mark_uploaded = real  # type: ignore[method-assign]
    assert "tree.tar.gz" in job_dir_files(srv, jid)
    assert srv.store.get_job(jid).state == "uploading"
    before = (
        srv.store._conn()
        .execute(
            "SELECT last_received_at, source_json, received_bytes FROM jobs WHERE id=?", (jid,)
        )
        .fetchone()
    )
    before = tuple(before)
    srv.clock.advance(2)
    status, err = send_manifest(srv, jid, snap)
    assert status == 409 and err["code"] == "tar_sent", err
    assert reused_of(err) is None
    assert srv.store.get_job(jid).state == "uploading"
    files = job_dir_files(srv, jid)
    assert "manifest.json" not in files and not [f for f in files if f.startswith(".manifest.")]
    assert events(srv, jid, "source_verified") == []
    after = (
        srv.store._conn()
        .execute(
            "SELECT last_received_at, source_json, received_bytes FROM jobs WHERE id=?", (jid,)
        )
        .fetchone()
    )
    assert tuple(after) == before
    assert not started(srv, jid)


def blob_body(srv: Any, jid: int, files: dict[str, bytes]) -> tuple[Any, bytes]:
    """`receive_blobs` 에 줄 본문 — 그 잡의 manifest 가 말하는 `missing` 의 blob 만."""
    from test_server_m5 import blobs_for

    doc = json.loads((srv.app.job_dir(jid) / "manifest.json").read_text())
    token = srv.store.verify_token(srv.tokens["alice"])
    body = blobs_for(files, doc["missing"])
    return srv.app.begin_upload(jid, token, len(body), blobs=True), body


def test_the_blob_finish_refuses_when_the_manifest_changed_during_the_upload(srv, tmp_path):
    """MED #3 — H 를 주장하고 H 의 manifest 를 올린 뒤 blob 을 올리는 사이 manifest X 가 오면
    마감은 409 이고 잡은 `uploading` 그대로다. `source_verified = H` 가 X 위에 남지 않는다."""
    snap = fresh_tree(tmp_path, "h", {"a.txt": "alpha\n", "b.txt": "beta\n"})
    other = fresh_tree(tmp_path, "x", {"a.txt": "alpha\n", "c.txt": "gamma\n"})
    status, resp = post_job(srv, snap)
    jid = int(resp["job_id"])
    assert send_manifest(srv, jid, snap)[0] == 200
    job, body = blob_body(srv, jid, {"a.txt": b"alpha\n", "b.txt": b"beta\n"})
    before = srv.store.get_job(jid).source.uploaded_bytes
    real = srv.app._upload_finish_lock
    srv.app._upload_finish_lock = HookLock(real, lambda: manifest_through_app(srv, jid, other))
    try:
        with pytest.raises(ApiError) as err:
            srv.app.receive_blobs(job, io.BytesIO(body), len(body))
    finally:
        srv.app._upload_finish_lock = real
    assert err.value.status == 409 and "manifest changed" in err.value.message
    got = srv.store.get_job(jid)
    assert got.state == "uploading" and got.source.uploaded_bytes == before
    assert events(srv, jid, "source_verified") == []


def test_a_lowered_snapshot_limit_does_not_break_a_blob_upload_already_under_way(srv, tmp_path):
    """LOW #4 — manifest 뒤 reload 가 `max_snapshot_bytes` 를 줄여도 blob 마감은 500 이 아니다. 받은
    manifest 는 이미 검증됐고 그 크기가 한도다."""
    snap = fresh_tree(tmp_path, "h", {"a.txt": "alpha\n", "b.txt": "beta\n"})
    status, resp = post_job(srv, snap)
    jid = int(resp["job_id"])
    assert send_manifest(srv, jid, snap)[0] == 200
    job, body = blob_body(srv, jid, {"a.txt": b"alpha\n", "b.txt": b"beta\n"})
    srv.cfg.server.max_snapshot_bytes = 1
    out = srv.app.receive_blobs(job, io.BytesIO(body), len(body))
    assert out["state"] == "queued"
