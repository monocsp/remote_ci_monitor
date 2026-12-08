"""메인 교체의 받기 라우트와 상자(M9 PR3) — 평문 목록 · 파일 · DB · 상자 · 비밀이 새지 않음.

명세는 docs/m9-workplan.md §4.3 · §4.4 · §5 의 PR3 행. 시간은 주입한 시계다.
"""

from __future__ import annotations

import base64
import secrets
import tomllib
from pathlib import Path

import pytest

from handover_support import HandoverServer, fake_services  # noqa: F401
from remote_ci_monitor.config import RepoConfig
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core.model import SUCCEEDED  # noqa: F401
from test_worker_api import GIT_SHA  # noqa: F401


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path)
    s.paired("build-02")
    yield s
    s.close()


def files(srv: HandoverServer, hid: str, phase: str = "copy") -> list[str]:
    status, body = srv.req(
        "GET", f"/worker/handover/files?id={hid}&phase={phase}", token="build-02"
    )
    assert status == 200, body
    return [f["path"] for f in body]


def get_file(srv: HandoverServer, hid: str, path: str, token: str = "build-02"):
    return srv.req("GET", f"/worker/handover/file?id={hid}&path={path}", token=token, raw=True)


def test_ho97_the_copy_list_has_the_outside_folders_but_not_workspaces(srv, tmp_path):
    shelf = tmp_path / "outside-shelf"
    binaries = tmp_path / "outside-bin"
    for folder, name in ((shelf, "a.zip"), (binaries, "rcmw")):
        folder.mkdir()
        (folder / name).write_bytes(b"x")
    srv.cfg.server.shelf_dir = str(shelf)
    srv.cfg.server.worker_binaries_dir = str(binaries)
    data = srv.cfg.data_dir
    (data / "workspaces" / "w").mkdir(parents=True)
    (data / "workspaces" / "w" / "f").write_bytes(b"x")
    (data / "mirrors").mkdir()
    (data / "mirrors" / "m").write_bytes(b"x")
    hid = srv.to_copying()
    paths = files(srv, hid)
    assert "shelf/a.zip" in paths
    assert "worker-binaries/rcmw" in paths
    assert not any(p.startswith(("workspaces/", "mirrors/")) for p in paths)


def test_ho98_a_worker_that_is_not_the_target_cannot_read_a_file(srv):
    srv.registered("build-03")
    hid = srv.to_copying()
    (srv.cfg.data_dir / "note.txt").write_bytes(b"hello")
    status, _h, payload = get_file(srv, hid, "note.txt", token="build-03")
    assert status == 403
    assert b"handover_not_target" in payload


def test_ho99_the_file_route_serves_only_listed_paths(srv):
    hid = srv.to_copying()
    secret = secrets.token_hex(8)
    (srv.cfg.data_dir.parent / "server.toml").write_text(secret)
    for path in ("../server.toml", "not-listed.txt", "jobs/../../server.toml"):
        status, _h, payload = get_file(srv, hid, path)
        assert status == 404, (path, status)
        assert secret.encode() not in payload


def test_ho143_the_pair_key_and_ssh_never_travel_in_plain(srv):
    data = srv.cfg.data_dir
    (data / "ssh").mkdir()
    (data / "ssh" / "id_x").write_bytes(b"k")
    hid = srv.to_copying()
    for path in ("pair.key", "ssh/id_x"):
        status, _h, _p = get_file(srv, hid, path)
        assert status == 404
    for phase in ("copy", "final"):
        paths = files(srv, hid, phase)
        assert "pair.key" not in paths
        assert not any(p.startswith("ssh/") for p in paths)


def test_ho68_the_final_list_has_the_pending_jobs_uploads(srv):
    tree_job = srv.queued_job()
    cache_job = srv.cache_job({"a.txt": b"abc"})
    hid = srv.to_sealed()
    paths = files(srv, hid, "final")
    assert f"jobs/{tree_job}/tree.tar.gz" in paths
    assert f"jobs/{cache_job}/manifest.json" in paths
    assert any(p.startswith("blobs/") for p in paths)


def test_ho69_a_ready_artifact_bundle_is_in_the_list(srv):
    bundle = srv.cfg.data_dir / "artifacts" / "7" / "bundle.tar"
    bundle.parent.mkdir(parents=True)
    bundle.write_bytes(b"tar")
    hid = srv.to_sealed()
    assert "artifacts/7/bundle.tar" in files(srv, hid, "final")


def test_ho109_the_database_is_not_served_before_the_seal(srv):
    srv.registered("build-03")
    jid = srv.queued_job()
    assert srv.claimed("build-03") == jid
    hid = srv.to_draining()
    assert srv.state() == ch.DRAINING
    status, _h, payload = srv.req(
        "GET", f"/worker/handover/db?id={hid}", token="build-02", raw=True
    )
    assert status == 409
    assert b"handover_not_sealed" in payload
    assert not payload.startswith(b"SQLite format 3")


def sentinels(srv: HandoverServer, tmp_path: Path) -> dict[str, bytes]:
    """센티널 — 실행 중에 만든 값(리터럴 금지, gitleaks)."""
    conf = tmp_path / "conf"
    (conf / "secrets" / "app").mkdir(parents=True)
    release = secrets.token_hex(12).encode()
    cred = secrets.token_hex(12).encode()
    (conf / "secrets" / "app" / "release.key").write_bytes(release)
    token_file = conf / "app.token"
    token_file.write_bytes(cred)
    (conf / "server.toml").write_text("[server]\nport = 1\n")
    srv.cfg.path = conf / "server.toml"
    srv.cfg.repos = (RepoConfig(name="app", url="u", token_file=str(token_file)),)
    return {
        "pair_key": srv.pair_key,
        "admin_token": srv.tokens["admin"].encode(),
        "pair_secret": srv.k_of("build-02").hex().encode(),
        "release": release,
        "token_file": cred,
    }


def variants(raw: bytes) -> list[bytes]:
    return [raw, raw.hex().encode(), base64.b64encode(raw), base64.urlsafe_b64encode(raw)]


def test_ho66_no_secret_leaves_the_coordinator_outside_a_box(srv, tmp_path, capsys):
    known = sentinels(srv, tmp_path)
    hid = srv.to_sealed()
    payloads = []
    for path in ("plan", "files?phase=copy", "files?phase=final", "db", "boxes"):
        sep = "&" if "?" in path else "?"
        status, _h, body = srv.req(
            "GET", f"/worker/handover/{path}{sep}id={hid}", token="build-02", raw=True
        )
        assert status == 200, (path, status, body[:200])
        payloads.append(body)
    log = capsys.readouterr().err.encode()
    for name, raw in known.items():
        for v in variants(raw):
            assert all(v not in p for p in payloads), name
            assert v not in log, name


def test_ho108_the_target_opens_the_boxes_with_its_key(srv, tmp_path):
    known = sentinels(srv, tmp_path)
    hid = srv.to_sealed()
    boxes = srv.open_boxes("build-02", hid)
    assert boxes[ch.BOX_KEY] == srv.pair_key
    assert ch.unpack_files(boxes[ch.BOX_SECRETS])["app/release.key"] == known["release"]
    assert ch.unpack_files(boxes[ch.BOX_CREDS])["app"] == known["token_file"]
    assert "server.toml" in ch.unpack_files(boxes[ch.BOX_CONFIG])


def test_ho154_a_pairing_eavesdropper_with_only_k_cannot_open_a_box(srv):
    hid = srv.to_sealed()
    status, body = srv.req("GET", f"/worker/handover/boxes?id={hid}", token="build-02")
    assert status == 200
    with pytest.raises(ch.BoxError):
        ch.open_box(srv.k_of("build-02"), ch.BOX_KEY, hid, body["boxes"][ch.BOX_KEY])


def test_ho45_a_changed_tag_byte_opens_nothing():
    key = secrets.token_bytes(32)
    box = ch.seal_box(key, ch.BOX_KEY, "h1", secrets.token_bytes(16), b"plain")
    assert ch.open_box(key, ch.BOX_KEY, "h1", box) == b"plain"
    tag = box["tag"]
    flipped = dict(box, tag=("0" if tag[0] != "0" else "1") + tag[1:])
    with pytest.raises(ch.BoxError):
        ch.open_box(key, ch.BOX_KEY, "h1", flipped)


SERVER_TOML = """\
include = ["extra.toml"]

[server]
bind = "127.0.0.1"
port = 8787
public_url = "http://old-main:8787"
shelf_dir = "/elsewhere/shelf"

[[presets]]
name = "ship"
command = "echo ship"
local_only = true
irreversible = true
concurrency_group = "release"
placement = "pool"

[[repos]]
name = "app"
url = "u"
token_file = "/old/app.token"
"""


def test_ho29_the_rewritten_config_keeps_the_presets_and_moves_the_address():
    out = ch.rewrite_server_toml(
        SERVER_TOML,
        to_url="http://new-main:9000",
        port=9000,
        data_dir="/new/data",
        lanes=2,
        a_hosts=["old-main"],
        includes={"extra.toml": "/new/conf/extra.toml"},
        token_files={"app": "/new/app.token"},
    )
    old, new = tomllib.loads(SERVER_TOML), tomllib.loads(out.text)
    assert new["presets"] == old["presets"]
    assert new["server"]["public_url"] == "http://new-main:9000"
    assert new["server"]["port"] == 9000
    assert new["repos"][0]["token_file"] == "/new/app.token"
    assert new["include"] == ["/new/conf/extra.toml"]
    assert "shelf_dir" not in new["server"]
