# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 6라운드 — Windows 대상의 이름 점검은 도착 자리가 되는 모든 이름 공간을 본다(G1).

파일(`files/`)만이 아니라 `ssh/` · 릴리스 비밀 · 자격 · 포함 파일 · 풀린 상자의 이름도 같은 대상
폴더에 놓인다. 점검 단계(받기 전)와 놓기 직전에 둘 다 보고, 마지막 동기화는 옛 이름을 Windows
도착 자리로 견줘 지운다. 옛 메인은 진짜 HTTP 서버, 대상의 러너는 진짜 `WorkerClient` 다.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, handover
from remote_ci_monitor.core import handover as ch
from test_e2e_handover import LOGS, Bed, seed_files, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401
from test_m17_pr8_round4_files import entry, listing_of


def with_plan_names(bed, **names) -> None:
    """A 가 점검 단계에서 이 상자 이름들을 알린다."""
    real = bed.client.handover_plan

    def plan(hid):
        out = dict(real(hid))
        out["names"] = {**dict(out.get("names") or {}), **names}
        return out

    bed.client.handover_plan = plan


# ── 점검 단계(받기 전)가 모든 이름 공간을 본다 ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "names",
    [
        {"ssh": ["Key", "key"]},
        {"ssh": ["id_ed25519", "id_ed25519."]},
        {"secrets": ["app/Sign.key", "app/sign.key"]},
        {"creds": ["Org/Repo", "org/repo"]},
        {"includes": ["0/Extra.toml", "0/extra.toml"]},
        {"ssh": ["a:stream"]},
        {"secrets": ["app/C:evil"]},
        {"includes": ["0/b:c.toml"]},
    ],
)
def test_g1_the_check_step_refuses_colliding_or_unplaceable_box_names(
    win_target, srv, tmp_path, names
):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    asked = listing_of(bed, "shelf/ok.txt")
    with_plan_names(bed, **names)
    assert bed.run() == "refused"
    assert asked == []  # 받기 전에, 봉인 전에 거절했다
    assert bed.last()["code"] == become.CODE_FILE_NAMES
    assert bed.last().get("missing")
    assert bed.run_file() is None


def test_g1_a_box_name_that_lands_on_a_file_of_the_copied_tree_is_a_collision(
    win_target, srv, tmp_path
):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    asked = listing_of(bed, "ssh/key")  # 복사되는 파일 하나가 `ssh/` 상자의 자리에 떨어진다
    with_plan_names(bed, ssh=["key"])
    assert bed.run() == "refused"
    assert asked == []
    assert bed.last()["code"] == become.CODE_FILE_NAMES


def test_g1_distinct_box_names_pass_the_check(win_target, srv, tmp_path):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    listing_of(bed, "shelf/ok.txt")
    with_plan_names(bed, ssh=["id_a", "id_b"], secrets=["app/a.key"], creds=["org/repo"])
    bed.run()
    assert bed.last().get("code") != become.CODE_FILE_NAMES


def test_g1_the_old_main_tells_the_names_of_its_boxes_in_the_plan(srv):
    ssh = srv.cfg.data_dir / "ssh"
    ssh.mkdir(parents=True, exist_ok=True)
    (ssh / "id_x").write_bytes(b"k")
    (ssh / "sub").mkdir(exist_ok=True)
    (ssh / "sub" / "id_y").write_bytes(b"k")
    names = handover.box_names(srv.cfg)
    assert sorted(names["ssh"]) == ["id_x", "sub/id_y"]
    assert names["secrets"] == [] and names["creds"] == [] and names["includes"] == []


# ── 놓기 직전에 풀린 이름을 다시 본다 ─────────────────────────────────────────────────────────


def box_swapped(bed, **plain) -> None:
    """A 가 점검 때 알리지 않은 이름이 상자에 들어 있다 — 풀린 상자를 바꿔 끼운다."""
    real = bed.runner._fetch_boxes
    bed.runner._fetch_boxes = lambda: {**real(), **plain}


@pytest.mark.parametrize(
    ("box", "plain"),
    [
        (ch.BOX_SSH, {"Key": b"1", "key": b"2"}),
        (ch.BOX_SSH, {"a:stream": b"1"}),
        (ch.BOX_SECRETS, {"app/Sign.key": b"1", "app/sign.key": b"2"}),
        (ch.BOX_CREDS, {"Org/Repo": b"1", "org/repo": b"2"}),
    ],
)
def test_g1_unpacked_box_names_are_checked_again_before_anything_is_placed(
    win_target, srv, tmp_path, box, plain
):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    bed.make_runner()
    box_swapped(bed, **{box: ch.pack_files(plain)})
    assert bed.runner.run() == "rolled_back"
    assert not (bed.server_data / "ssh").exists()  # 아무것도 놓기 전에 되돌렸다
    assert bed.run_file() is None or bed.run_file().get("place_done") in ([], None)


def test_g1_include_names_are_checked_like_every_other_name(win_target, srv, tmp_path):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    bed.make_runner()
    manifest = {"includes": [{"index": 0, "path": "/x/b:c.toml", "name": "b:c.toml"}]}
    conf = {
        "manifest.json": json.dumps(manifest).encode(),
        "include/0/b:c.toml": b"x = 1\n",
        "server.toml": b"[server]\n",
    }
    box_swapped(bed, **{ch.BOX_CONFIG: ch.pack_files(conf)})
    assert bed.runner.run() == "rolled_back"
    assert not (bed.config_dir / "included").exists()


# ── 마지막 동기화: 옛 이름을 Windows 도착 자리로 견줘 지운다 ──────────────────────────────────────


def test_g1_a_rename_that_only_changes_case_does_not_delete_the_new_file(
    win_target, srv, tmp_path, monkeypatch
):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    runner = bed.make_runner()
    body = b"abc"
    sha = hashlib.sha256(body).hexdigest()
    (tmp_path / "Probe").write_bytes(b"")
    if (tmp_path / "probe").exists() is False:
        # 대소문자를 구분하는 폴더(Linux)에서는 Windows 폴더를 흉내 낸다 — 이름만 대소문자로 다르면
        # 한 파일이다. 마지막 동기화는 같은 파일일 때만 옛 이름 삭제를 미룬다(K5)
        same = lambda a, b: str(a).lower() == str(b).lower()  # noqa: E731
        monkeypatch.setattr(become.os.path, "samefile", same)
    phase_list = {"copy": ["shelf/Report.zip"], "final": ["shelf/report.zip"]}
    runner.client.handover_files = lambda hid, phase: [
        entry(n, len(body)) for n in phase_list[phase]
    ]
    runner.client.handover_sum = lambda hid, rel: {"sha256": sha}

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(body)
        return len(body), sha, None

    runner.client.handover_fetch = fetch
    runner._sync_files("copy")
    unlinked: list[str] = []
    real = become.fsops.unlink

    def spy(path, *a, **k):
        unlinked.append(str(path))
        return real(path, *a, **k)

    monkeypatch.setattr(become.fsops, "unlink", spy)
    runner._sync_files("final")
    files = runner._staging() / "files"
    assert (files / "shelf" / "report.zip").is_file()  # 새 이름의 파일이 남았다
    assert (files / "shelf" / "report.zip").read_bytes() == body
    assert [
        p for p in unlinked if str(files) in p
    ] == []  # 같은 도착 자리를 옛 이름으로 지우지 않았다
    assert set(runner._read_manifest()) == {"shelf/report.zip"}


def test_g1_a_stale_name_that_is_really_gone_is_still_deleted(win_target, srv, tmp_path):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    runner = bed.make_runner()
    body = b"abc"
    sha = hashlib.sha256(body).hexdigest()
    phase_list = {"copy": ["shelf/old.zip", "shelf/keep.zip"], "final": ["shelf/keep.zip"]}
    runner.client.handover_files = lambda hid, phase: [
        entry(n, len(body)) for n in phase_list[phase]
    ]
    runner.client.handover_sum = lambda hid, rel: {"sha256": sha}

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(body)
        return len(body), sha, None

    runner.client.handover_fetch = fetch
    runner._sync_files("copy")
    runner._sync_files("final")
    files = runner._staging() / "files"
    assert not (files / "shelf" / "old.zip").exists()
    assert (files / "shelf" / "keep.zip").exists()
