"""심볼릭 링크를 거친 링크가 대상 밖을 가리키는 아카이브를 거절한다(HL).

`filter="data"` 는 링크의 대상을 원래 글자(`a/../../../x`)로 realpath 해서 보고, 만들 때는
`normpath` 한 글자(`../../x`)를 쓴다. 둘 사이에 심볼릭 링크가 끼면 거르기는 안이라 하고 만들기는
밖에 닿는다 — Python 3.11 은 그렇게 풀고, 3.14 는 거절한다. 두 판에서 같은 단언이 지나야 한다.

배포판은 새 거르기를 옛 판에도 넣는다(Ubuntu 24.04 의 3.12.3). 거기서는 표준 라이브러리가 먼저
거절해 우리 검사가 없어도 초록이다. 그래서 모든 시험을 이 파이썬의 거르기와 3.11 의 거르기 위에서
한 번씩 돈다.
"""

from __future__ import annotations

import io
import os
import tarfile
from pathlib import Path

import pytest

from remote_ci_monitor import cli
from remote_ci_monitor.materialize import MaterializeError, extract_tree

OUTSIDE = b"OUTSIDE\n"

_STDLIB_DATA_FILTER = tarfile.data_filter


def _data_filter_of_3_11(member: tarfile.TarInfo, dest_path: str) -> tarfile.TarInfo:
    """3.11 의 `tarfile.data_filter` 가 링크에 하는 일 — 원래 글자로 안인지 보고 줄인 글자를 준다.
    자기 경로가 대상 폴더인 링크는 보지 않는다. 링크가 아닌 멤버는 이 파이썬의 것 그대로다."""
    if not (member.islnk() or member.issym()):
        return _STDLIB_DATA_FILTER(member, dest_path)
    dest = os.path.realpath(dest_path)
    own = os.path.realpath(os.path.join(dest, member.name))
    if os.path.commonpath([own, dest]) != dest:
        raise tarfile.OutsideDestinationError(member, own)
    if os.path.isabs(member.linkname):
        raise tarfile.AbsoluteLinkError(member)
    base = os.path.dirname(member.name) if member.issym() else ""
    target = os.path.realpath(os.path.join(dest, base, member.linkname))
    if os.path.commonpath([target, dest]) != dest:
        raise tarfile.LinkOutsideDestinationError(member, target)
    return member.replace(linkname=os.path.normpath(member.linkname), deep=False)


@pytest.fixture(params=["this-python", "3.11"], autouse=True)
def stdlib_filter(request, monkeypatch):
    if request.param == "3.11":
        monkeypatch.setattr(tarfile, "data_filter", _data_filter_of_3_11)


def _dir(tf: tarfile.TarFile, name: str) -> None:
    info = tarfile.TarInfo(name)
    info.type = tarfile.DIRTYPE
    info.mode = 0o755
    tf.addfile(info)


def _file(tf: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tf.addfile(info, io.BytesIO(data))


def _link(tf: tarfile.TarFile, name: str, kind: bytes, target: str) -> None:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = target
    tf.addfile(info)


def _escape_archive(path: Path, kind: bytes, mode: str = "w:gz") -> None:
    """`a` 는 세 단계 아래 폴더를 가리키고, 링크 `h` 의 대상은 `a` 를 지나 `..` 셋으로 올라간다.
    심링크를 따르면 대상 안의 `x`, 글자만 줄이면 대상 두 단계 위의 `x` 다. 하드 링크 뒤의 일반
    파일 `h` 는 링크가 남았다면 그 너머를 덮어쓴다(심볼릭 링크 너머 쓰기는 이미 거절된다)."""
    with tarfile.open(path, mode) as tf:
        for d in ("d1", "d1/d2", "d1/d2/d3"):
            _dir(tf, d)
        _file(tf, "x", b"inside\n")
        _link(tf, "a", tarfile.SYMTYPE, "d1/d2/d3")
        _link(tf, "h", kind, "a/../../../x")
        if kind == tarfile.LNKTYPE:
            _file(tf, "h", b"changed\n")


def _layout(tmp_path: Path) -> tuple[Path, Path]:
    """(대상 폴더, 대상 두 단계 위의 바깥 파일)."""
    outside = tmp_path / "x"
    outside.write_bytes(OUTSIDE)
    dest = tmp_path / "w" / "dest"
    dest.parent.mkdir()
    return dest, outside


@pytest.mark.parametrize("kind", [tarfile.LNKTYPE, tarfile.SYMTYPE], ids=["hardlink", "symlink"])
def test_hl1_a_link_through_a_symlink_that_leaves_the_workspace_is_rejected(tmp_path, kind):
    # HL1: 거절은 다른 바깥 링크와 같은 꼴(snapshot_rejected · link_outside · 멤버 이름)이다
    dest, outside = _layout(tmp_path)
    tar_path = tmp_path / "t.tar.gz"
    _escape_archive(tar_path, kind)
    with pytest.raises(MaterializeError) as e:
        extract_tree(tar_path, dest)
    assert e.value.code == "snapshot_rejected"
    assert e.value.args_public == {"kind": "link_outside", "member": "h"}
    # 바깥 파일은 내용도 링크 수도 그대로다
    assert outside.read_bytes() == OUTSIDE
    assert outside.stat().st_nlink == 1
    # 거절한 워크스페이스는 남기지 않는다
    assert not dest.exists()


@pytest.mark.parametrize("kind", [tarfile.LNKTYPE, tarfile.SYMTYPE], ids=["hardlink", "symlink"])
def test_hl2_the_artifact_bundle_rejects_the_same_link(tmp_path, kind):
    # HL2: `rcm artifacts --fetch` 가 묶음을 스테이징에 풀 때도 같은 링크를 거절한다
    dest, outside = _layout(tmp_path)
    dest.mkdir()
    bundle = tmp_path / "bundle.tar"
    _escape_archive(bundle, kind, mode="w")
    with pytest.raises(tarfile.LinkOutsideDestinationError):
        cli._extract_bundle(bundle, dest)
    assert outside.read_bytes() == OUTSIDE
    assert outside.stat().st_nlink == 1
    assert not (dest / "h").exists() and not (dest / "h").is_symlink()


def test_hl3_links_whose_short_form_stays_inside_still_extract(tmp_path):
    # HL3: 줄인 글자가 대상 안에 머무는 링크는 예전처럼 풀린다(심링크를 지나도)
    dest = tmp_path / "w" / "dest"
    tar_path = tmp_path / "ok.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        for d in ("d1", "d1/d2", "d1/d2/d3"):
            _dir(tf, d)
        _file(tf, "x", b"inside\n")
        _link(tf, "a", tarfile.SYMTYPE, "d1/d2/d3")
        _link(tf, "h1", tarfile.LNKTYPE, "d1/../x")
        _link(tf, "h2", tarfile.LNKTYPE, "a/../x")
        _link(tf, "s1", tarfile.SYMTYPE, "d1/../x")
        _link(tf, "d1/s2", tarfile.SYMTYPE, "../x")
    assert extract_tree(tar_path, dest) == 9
    for name in ("h1", "h2", "s1", "d1/s2"):
        assert (dest / name).read_bytes() == b"inside\n", name
    assert (dest / "x").stat().st_nlink == 3


def _archive(path: Path, members: list[tuple[str, bytes, str]], mode: str = "w:gz") -> None:
    """`(이름, 종류, 링크 대상 또는 내용)` 목록으로 아카이브를 만든다."""
    with tarfile.open(path, mode) as tf:
        for name, kind, value in members:
            if kind == tarfile.DIRTYPE:
                _dir(tf, name)
            elif kind == tarfile.REGTYPE:
                _file(tf, name, value.encode())
            else:
                _link(tf, name, kind, value)


#: 대상이 앞 멤버에도 디스크에도 없는 하드 링크 — `tarfile` 은 판을 가리지 않고
#: 맨 `KeyError` 를 낸다.
MISSING_TARGET = {
    "missing": [("h", tarfile.LNKTYPE, "missing")],
    "later_member": [("h", tarfile.LNKTYPE, "x"), ("x", tarfile.REGTYPE, "x")],
}


@pytest.mark.parametrize("members", MISSING_TARGET.values(), ids=MISSING_TARGET.keys())
def test_hl4_a_hard_link_without_its_target_is_rejected_like_any_other_archive(tmp_path, members):
    # HL4: 맨 KeyError 가 아니라 snapshot_rejected · unreadable · 멤버 이름이고,
    # 워크스페이스는 지운다
    dest = tmp_path / "w" / "dest"
    tar_path = tmp_path / "t.tar.gz"
    _archive(tar_path, members)
    with pytest.raises(Exception) as e:
        extract_tree(tar_path, dest)
    assert isinstance(e.value, MaterializeError), repr(e.value)
    assert e.value.code == "snapshot_rejected"
    assert e.value.args_public == {"kind": "unreadable", "member": "h"}
    assert not dest.exists()


@pytest.mark.parametrize("members", MISSING_TARGET.values(), ids=MISSING_TARGET.keys())
def test_hl5_the_artifact_bundle_reports_a_missing_link_target_as_a_tar_error(tmp_path, members):
    # HL5: `rcm artifacts --fetch` 는 TarError 를 받아 «download failed» 로 닫는다 — KeyError 는
    # 그 그물을 지나 명령 밖으로 샌다
    dest = tmp_path / "staging"
    dest.mkdir()
    bundle = tmp_path / "bundle.tar"
    _archive(bundle, members, mode="w")
    with pytest.raises(Exception) as e:
        cli._extract_bundle(bundle, dest)
    assert isinstance(e.value, tarfile.TarError), repr(e.value)


#: 멤버 자신의 경로가 대상 폴더 그 자체인 링크 — 3.14 는 `OutsideDestinationError` 로 거절한다
#: (그 링크가 대상 폴더를 바꿔치면 뒤 멤버가 모두 다른 곳으로 간다).
AT_DESTINATION = {
    "symlink_dot": ([("d1", tarfile.DIRTYPE, ""), (".", tarfile.SYMTYPE, "d1")], "."),
    "symlink_dot_slash": ([("d1", tarfile.DIRTYPE, ""), ("./", tarfile.SYMTYPE, "d1")], "./"),
    "symlink_dir_up": ([("d1", tarfile.DIRTYPE, ""), ("d1/..", tarfile.SYMTYPE, "d1")], "d1/.."),
    "hardlink_dot": ([("x", tarfile.REGTYPE, "x"), (".", tarfile.LNKTYPE, "x")], "."),
    "through_a_symlink": ([("a", tarfile.SYMTYPE, "."), ("a/", tarfile.SYMTYPE, "x")], "a/"),
}


@pytest.mark.parametrize(("members", "member"), AT_DESTINATION.values(), ids=AT_DESTINATION.keys())
def test_hl6_a_link_whose_own_path_is_the_workspace_is_rejected(tmp_path, members, member):
    # HL6: 3.11 과 3.14 가 같은 답 — snapshot_rejected · escapes_workspace · 멤버 이름
    dest = tmp_path / "w" / "dest"
    tar_path = tmp_path / "t.tar.gz"
    _archive(tar_path, members)
    with pytest.raises(MaterializeError) as e:
        extract_tree(tar_path, dest)
    assert e.value.code == "snapshot_rejected"
    assert e.value.args_public == {"kind": "escapes_workspace", "member": member}
    assert not dest.exists()


@pytest.mark.parametrize(("members", "member"), AT_DESTINATION.values(), ids=AT_DESTINATION.keys())
def test_hl7_the_artifact_bundle_rejects_a_link_at_the_staging_folder(tmp_path, members, member):
    # HL7: 스테이징을 푸는 길도 같은 거르기다
    dest = tmp_path / "staging"
    dest.mkdir()
    bundle = tmp_path / "bundle.tar"
    _archive(bundle, members, mode="w")
    with pytest.raises(Exception) as e:
        cli._extract_bundle(bundle, dest)
    assert isinstance(e.value, tarfile.OutsideDestinationError), repr(e.value)
    assert e.value.tarinfo.name == member
    assert dest.is_dir() and not dest.is_symlink()
