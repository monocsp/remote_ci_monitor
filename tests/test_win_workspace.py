"""Windows 워커의 워크스페이스 — 풀기 · 산출물 수집 · git 체크아웃 (docs/m5y-workplan.md §4.5).

Windows 가 그 이름 그대로 담을 수 없는 스냅샷은 첫 바이트를 쓰기 전에 거절한다. 위쪽 시험은 어느
OS 에서나 돈다: `windows` 픽스처가 `winapi.IS_WINDOWS` 를 켜고, Windows 가 아니면 진짜 API 를 부르는
자리만 바꿔 끼운다. `windows_only` 는 진짜 정션 · Job Object · git 을 쓴다.
"""

from __future__ import annotations

import _thread
import contextlib
import gzip
import hashlib
import io
import json
import os
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import threading
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from gitrepo import git
from remote_ci_monitor import collect, gitops, materialize, winapi, winfiles, winproc
from remote_ci_monitor.core.artifacts import ArtifactError, ArtifactPolicy
from remote_ci_monitor.core.model import Source
from remote_ci_monitor.materialize import MaterializeError, assemble_from_manifest, extract_tree

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
GIT_TIMEOUT = 60.0


class PlainTree:
    """Job Object 없이 띄운 `winproc.Tree` 자리 — Windows 가 아닌 곳에서 진짜 git 을 돌린다."""

    def __init__(self, argv, **popen) -> None:
        self.proc = subprocess.Popen(argv, **popen)

    def terminate(self, code: int = 1) -> bool:
        self.proc.kill()
        return True

    def close(self) -> None:
        pass


@pytest.fixture
def windows(monkeypatch, tmp_path):
    """Windows 가지를 탄다. 긴 경로는 꺼진 것으로 둔다(Windows 의 기본값)."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "long_paths_enabled", lambda: False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if sys.platform != "win32":
        monkeypatch.setattr(winfiles, "opened_inside", lambda fd, root: True)
        monkeypatch.setattr(winproc, "spawn", PlainTree)
        monkeypatch.setattr(gitops, "git_command", lambda env: "git", raising=False)
    return home


def entry(name: str, data: bytes = b"x", *, link: str | None = None, folder: bool = False):
    info = tarfile.TarInfo(name)
    if folder:
        info.type = tarfile.DIRTYPE
    elif link is not None:
        info.type, info.linkname = tarfile.SYMTYPE, link
    else:
        info.size = len(data)
    return info, data


def snapshot(tmp_path: Path, *entries) -> Path:
    path = tmp_path / "tree.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        for info, data in entries:
            tar.addfile(info, io.BytesIO(data) if info.isreg() else None)
    return path


def files_under(root: Path) -> set[str]:
    return {os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(root) for f in fs}


@pytest.fixture
def untouched(tmp_path, monkeypatch):
    """거절이 아무것도 쓰지 않는가. `a:b` 는 현재 폴더에 쓰이므로 그것도 `tmp_path` 안에 둔다."""
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    extracted: list[str] = []
    real = tarfile.TarFile.extract

    def extract(self, member, *args, **kwargs):
        extracted.append(member.name)
        return real(self, member, *args, **kwargs)

    monkeypatch.setattr(tarfile.TarFile, "extract", extract)

    def refuse(run, workspace: Path) -> MaterializeError:
        before = files_under(tmp_path)
        with pytest.raises(MaterializeError) as caught:
            run()
        assert caught.value.code == "snapshot_rejected"
        assert extracted == []  # 풀고 지운 것이 아니다
        assert files_under(tmp_path) == before
        assert not workspace.exists()
        return caught.value

    return refuse


# ── 풀기: 이름 ──────────────────────────────────────────────────────────────

BAD_NAMES = {
    "C:evil.txt": "character not allowed",
    "..\\..\\outside.txt": "character not allowed",
    "CON": "reserved",
    "NUL.txt": "reserved",
    "a.txt:stream": "character not allowed",
    "trail.": "dot or a space",
    "trail ": "dot or a space",
}


@pytest.mark.parametrize("name", BAD_NAMES)
def test_nw15_a_name_windows_cannot_hold_rejects_the_whole_snapshot(
    windows, untouched, tmp_path, name
):
    tar = snapshot(tmp_path, entry("good.txt"), entry(f"deep/{name}/f"), entry(name))
    ws = tmp_path / "ws"
    error = untouched(lambda: extract_tree(tar, ws), ws)
    assert error.args_public["kind"] == "unreadable"
    assert BAD_NAMES[name] in error.log  # 까닭은 토큰이 필요한 잡 로그에만


@pytest.mark.parametrize("name", [n for n in BAD_NAMES if "\\" not in n])
def test_nw15_a_manifest_with_such_a_name_is_rejected_too(windows, untouched, tmp_path, name):
    """역슬래시는 `validate_manifest` 가 모든 OS 에서 먼저 거절한다."""
    ws = tmp_path / "ws"
    manifest = blob_store(tmp_path, {"good.txt": b"g", name: b"x"})
    untouched(lambda: assemble_from_manifest(manifest, tmp_path / "blobs", ws), ws)


def blob_store(tmp_path: Path, files: dict[str, bytes]) -> Path:
    rows = []
    for path, data in files.items():
        sha = hashlib.sha256(data).hexdigest()
        blob = tmp_path / "blobs" / sha[:2] / sha
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.write_bytes(data)
        rows.append({"path": path, "mode": 0o100644, "size": len(data), "sha256": sha})
    out = tmp_path / "manifest.json"
    out.write_text(json.dumps({"files": rows, "links": []}), encoding="utf-8")
    return out


def test_a_link_to_a_name_windows_reads_differently_is_rejected(windows, untouched, tmp_path):
    ws = tmp_path / "ws"
    for target in ("D:secret", "..\\..\\secret", "sub/NUL"):
        tar = snapshot(tmp_path, entry("good.txt"), entry("link", link=target))
        untouched(lambda tar=tar: extract_tree(tar, ws), ws)


@pytest.mark.parametrize(
    "bad, kind",
    [
        (entry("../../out.txt"), "escapes_workspace"),
        (entry("l", link="/etc/passwd"), "absolute_link"),
        (entry("l", link="//192.0.2.10/share"), "absolute_link"),
    ],
)
def test_what_leaves_the_workspace_keeps_its_own_reason(windows, untouched, tmp_path, bad, kind):
    ws = tmp_path / "ws"
    tar = snapshot(tmp_path, entry("good.txt"), bad)
    error = untouched(lambda: extract_tree(tar, ws), ws)
    assert error.args_public["kind"] == kind


@pytest.mark.parametrize(
    "pair",
    [
        (entry("Readme.md"), entry("readme.md")),
        (entry("docs"), entry("Docs/a.md")),
        (entry("docs"), entry("Docs", folder=True)),  # 빈 폴더도 그 이름을 쓴다
    ],
)
def test_nw16_two_names_that_are_one_on_windows_reject_the_snapshot(
    windows, untouched, tmp_path, pair
):
    ws = tmp_path / "ws"
    tar = snapshot(tmp_path, entry("good.txt"), *pair)
    error = untouched(lambda: extract_tree(tar, ws), ws)
    assert error.args_public["kind"] == "unreadable"


def test_nw16_a_manifest_with_such_a_pair_is_rejected_too(windows, untouched, tmp_path):
    ws = tmp_path / "ws"
    manifest = blob_store(tmp_path, {"Readme.md": b"1", "readme.md": b"2"})
    untouched(lambda: assemble_from_manifest(manifest, tmp_path / "blobs", ws), ws)


def path_of_length(workspace: Path, length: int, *, name: str) -> str:
    """워크스페이스까지 더한 전체가 `length` 자인 `<폴더들>/<name>`."""
    room = length - len(str(workspace)) - 1 - len(name)
    parts = []
    while room > 101:
        parts.append("d" * 49)
        room -= 50
    parts.append("e" * (room - 1))
    return "/".join([*parts, name])


def test_nw48_a_path_of_260_characters_is_rejected_where_long_paths_are_off(
    windows, untouched, tmp_path, monkeypatch
):
    ws = tmp_path / "ws"
    rel = path_of_length(ws, 260, name="f" * 20)
    assert len(str(ws / rel)) == 260
    tar = snapshot(tmp_path, entry("good.txt"), entry(rel))
    error = untouched(lambda: extract_tree(tar, ws), ws)
    assert "too long" in error.log
    # 폴더의 한계는 더 짧다(248)
    rel = path_of_length(ws, 250, name="f")
    tar = snapshot(tmp_path, entry("good.txt"), entry(rel))
    untouched(lambda: extract_tree(tar, ws), ws)


def test_the_longest_path_windows_takes_is_unpacked(windows, tmp_path):
    ws = tmp_path / "ws"
    rel = path_of_length(ws, 259, name="f" * 20)
    assert extract_tree(snapshot(tmp_path, entry(rel)), ws) == 1
    assert (ws / rel).read_bytes() == b"x"


@pytest.mark.skipif(sys.platform == "win32", reason="needs long paths on")
def test_a_long_path_is_not_refused_where_long_paths_are_on(windows, tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "long_paths_enabled", lambda: True)
    ws = tmp_path / "ws"
    rel = path_of_length(ws, 400, name="f")
    assert extract_tree(snapshot(tmp_path, entry(rel)), ws) == 1


def test_an_ordinary_snapshot_is_unpacked(windows, tmp_path):
    ws = tmp_path / "ws"
    stale = ws / "objects" / "old"  # 앞 잡이 남긴 읽기 전용 파일(git 의 객체가 그렇다)
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    stale.chmod(stat.S_IREAD)
    tar = snapshot(
        tmp_path,
        entry("./", folder=True),
        entry("./src", folder=True),
        entry("./src/aux_.c", b"one"),
        entry("./Src2/한글 이름.txt", b"two"),
    )
    assert extract_tree(tar, ws) == 4
    assert (ws / "src" / "aux_.c").read_bytes() == b"one"
    assert (ws / "Src2" / "한글 이름.txt").read_bytes() == b"two"
    assert not stale.exists()


def test_a_workspace_that_cannot_be_cleared_is_not_reused(windows, tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(winfiles, "remove_tree", lambda path: False)
    with pytest.raises(MaterializeError) as caught:
        extract_tree(snapshot(tmp_path, entry("a")), ws)
    assert caught.value.code == "workspace_failed"
    assert list(ws.iterdir()) == []


def test_a_python_without_the_data_filter_is_named_on_windows_too(windows, tmp_path, monkeypatch):
    monkeypatch.delattr(tarfile, "data_filter")
    with pytest.raises(MaterializeError) as caught:
        extract_tree(snapshot(tmp_path, entry("a")), tmp_path / "ws")
    assert caught.value.code == "workspace_failed"
    assert caught.value.args_public == {"error": "NoTarfileDataFilter"}


def test_a_python_without_tar_filters_can_still_import_the_module():
    """3.11.4 보다 앞선 파이썬에는 `tarfile.FilterError` 가 없다. `rcm check` 와 `rcm doctor` 가
    그 파이썬을 말해 주려면 import 에서 죽으면 안 된다."""
    probe = "import tarfile; del tarfile.FilterError; import remote_ci_monitor.materialize"
    src = Path(materialize.__file__).resolve().parents[1]
    done = subprocess.run(
        [sys.executable, "-c", probe],
        env={**os.environ, "PYTHONPATH": str(src)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr


def test_a_damaged_archive_is_rejected(windows, tmp_path):
    tar = snapshot(tmp_path, entry("a", os.urandom(200_000)))
    whole = tar.read_bytes()
    packer = zlib.compressobj(wbits=31)
    head = packer.compress(gzip.decompress(whole)[:9_000]) + packer.flush(zlib.Z_FULL_FLUSH)
    no_such_block = head + b"\x07\xff" * 99
    ws = tmp_path / "ws"
    for damaged in (whole[: len(whole) // 2], no_such_block):
        tar.write_bytes(damaged)
        with pytest.raises(MaterializeError) as caught:
            extract_tree(tar, ws)
        assert caught.value.code == "snapshot_rejected"
        assert not ws.exists()


# ── 풀기: 심링크 ─────────────────────────────────────────────────────────────


def test_nw47_a_snapshot_with_links_is_rejected_where_links_cannot_be_made(
    windows, tmp_path, monkeypatch
):
    """`tarfile` 은 이때 오류 없이 복사본을 만든다(M5a)."""

    def refused(*args, **kwargs):
        raise OSError(22, "A required privilege is not held by the client")

    monkeypatch.setattr(os, "symlink", refused)
    ws = tmp_path / "ws"
    for links in ([entry("link.txt", link="real.txt")], [entry("folder", link="sub")]):
        tar = snapshot(tmp_path, entry("real.txt"), entry("sub/f"), *links)
        with pytest.raises(MaterializeError) as caught:
            extract_tree(tar, ws)
        assert caught.value.code == "snapshot_rejected"
        assert caught.value.args_public == {"kind": "unreadable", "member": links[0][0].name}
        assert "symbolic link" in caught.value.log
        assert not ws.exists()


def can_link(tmp_path: Path) -> bool:
    try:
        os.symlink("x", tmp_path / "probe")
    except OSError:
        return False
    return True


def test_links_are_made_after_what_they_point_at(windows, tmp_path):
    """Windows 의 심링크는 파일용과 폴더용이 따로다. 대상이 없을 때 만들면 파일용이 되어 폴더로
    들어갈 수 없다."""
    if not can_link(tmp_path):
        pytest.skip("this account cannot create symbolic links")
    ws = tmp_path / "ws"
    tar = snapshot(
        tmp_path,
        entry("a", link="b"),
        entry("b", link="real/sub"),
        entry("dangling", link="nowhere"),
        entry("real/sub/f.txt", b"deep"),
        entry("z/up", link="../real/sub/f.txt"),
    )
    assert extract_tree(tar, ws) == 5
    assert os.path.islink(ws / "a") and os.path.islink(ws / "dangling")
    assert (ws / "a" / "f.txt").read_bytes() == b"deep"
    assert (ws / "z" / "up").read_bytes() == b"deep"


# ── 산출물 모으기 ─────────────────────────────────────────────────────────────


def policy(*globs: str) -> ArtifactPolicy:
    return ArtifactPolicy(globs=globs)


def workspace_with_outside(tmp_path: Path) -> tuple[Path, Path, Path]:
    ws, outside, staging = tmp_path / "ws", tmp_path / "outside", tmp_path / "staging"
    for folder in (ws / "out", outside, staging):
        folder.mkdir(parents=True)
    (ws / "out" / "ok.bin").write_bytes(b"line\r\nline\n\x1a end")
    (outside / "secret.txt").write_bytes(b"secret")
    return ws, outside, staging


def bundled(result) -> dict[str, bytes]:
    with tarfile.open(result.bundle_path) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar}


def test_nw49_files_below_a_junction_are_not_collected(windows, tmp_path, monkeypatch):
    ws, _, staging = workspace_with_outside(tmp_path)
    (ws / "out" / "jump").mkdir()
    (ws / "out" / "jump" / "secret.txt").write_bytes(b"secret")
    real = winfiles.is_reparse
    monkeypatch.setattr(
        winfiles, "is_reparse", lambda p: Path(p).name == "jump" or real(p), raising=True
    )
    result = collect.collect(ws, policy("out/**"), staging)
    assert result.state == collect.READY
    assert bundled(result) == {"out/ok.bin": b"line\r\nline\n\x1a end"}


def make_junction(link: Path, target: Path) -> None:
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True
    )


@windows_only
def test_nw49_a_real_junction_is_not_entered(tmp_path):
    ws, outside, staging = workspace_with_outside(tmp_path)
    make_junction(ws / "out" / "jump", outside)
    assert (ws / "out" / "jump" / "secret.txt").read_bytes() == b"secret"
    result = collect.collect(ws, policy("out/**"), staging)
    assert bundled(result) == {"out/ok.bin": b"line\r\nline\n\x1a end"}
    with pytest.raises(ArtifactError):
        collect.open_anchored(ws, "out/jump/secret.txt")


@windows_only
def test_a_folder_swapped_for_a_junction_after_the_check_is_refused(tmp_path, monkeypatch):
    """Windows 에는 `dir_fd` 가 없다. 검사와 열기 사이의 바꿔치기는 연 파일의 진짜 경로로 안다."""
    ws, outside, _ = workspace_with_outside(tmp_path)
    (outside / "ok.bin").write_bytes(b"secret")
    real = os.open

    def swap_then_open(path, *args, **kwargs):
        if str(path).endswith("ok.bin") and not (ws / "moved").exists():
            os.rename(ws / "out", ws / "moved")
            make_junction(ws / "out", outside)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "open", swap_then_open)
    with pytest.raises(ArtifactError):
        collect.open_anchored(ws, "out/ok.bin")
    assert (ws / "moved").exists()


@pytest.mark.parametrize("rel", ["out", "out/ok.bin:stream", "out/ok.bin.", "out /ok.bin"])
def test_what_is_not_that_very_file_is_not_opened(windows, tmp_path, rel):
    ws, _, _ = workspace_with_outside(tmp_path)
    with pytest.raises(ArtifactError):
        collect.open_anchored(ws, rel)


def test_a_missing_artifact_says_missing(windows, tmp_path):
    ws, _, _ = workspace_with_outside(tmp_path)
    with pytest.raises(FileNotFoundError):
        collect.open_anchored(ws, "out/none.bin")


# ── git 체크아웃 ─────────────────────────────────────────────────────────────


def repository(tmp_path: Path) -> tuple[Path, str, bytes]:
    """LF 스크립트와 심링크가 든 레포. 줄 끝과 링크는 커밋에 바로 적어 이 기기의 설정과 무관하다."""
    repo = tmp_path / "origin"
    repo.mkdir()
    git("init", "-q", cwd=repo)
    script = b"#!/bin/sh\necho one\necho two\n"
    for mode, name, data in (("100755", "run.sh", script), ("120000", "link.sh", b"run.sh")):
        done = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=repo,
            input=data,
            capture_output=True,
            check=True,
        )
        blob = done.stdout.decode().strip()
        git("update-index", "--add", "--cacheinfo", f"{mode},{blob},{name}", cwd=repo)
    git("commit", "-q", "-m", "first", cwd=repo)
    return repo, git("rev-parse", "HEAD", cwd=repo), script


def check_out(tmp_path: Path, repo: Path, sha: str) -> Path:
    job = SimpleNamespace(source=Source(mode="git_ref", ref=sha, sha=sha))
    ws = tmp_path / "ws"
    materialize.prepare_git_ref(
        job,
        ws,
        repo_name="app",
        repo_url=str(repo),
        mirror=tmp_path / "mirror.git",
        timeout=GIT_TIMEOUT,
        log=lambda line: None,
    )
    return ws


@needs_git
def test_nw18_a_script_keeps_its_line_endings_under_a_global_autocrlf(windows, tmp_path):
    (windows / ".gitconfig").write_text("[core]\n\tautocrlf = true\n", encoding="utf-8")
    repo, sha, script = repository(tmp_path)
    ws = check_out(tmp_path, repo, sha)
    got = hashlib.sha256((ws / "run.sh").read_bytes()).hexdigest()
    assert got == hashlib.sha256(script).hexdigest()


@needs_git
def test_a_link_in_the_repository_is_a_link_in_the_checkout(windows, tmp_path):
    """Git for Windows 는 설치할 때 `core.symlinks=false` 로 두고, 그러면 링크가 글 파일이 된다."""
    if not can_link(tmp_path):
        pytest.skip("this account cannot create symbolic links")
    (windows / ".gitconfig").write_text("[core]\n\tsymlinks = false\n", encoding="utf-8")
    repo, sha, script = repository(tmp_path)
    ws = check_out(tmp_path, repo, sha)
    assert os.path.islink(ws / "link.sh")
    assert (ws / "link.sh").read_bytes() == script


@windows_only
@needs_git
def test_a_checkout_replaces_the_previous_one(windows, tmp_path):
    """git 의 객체 파일은 읽기 전용이라 `shutil.rmtree` 로는 안 지워진다."""
    repo, sha, _ = repository(tmp_path)
    ws = check_out(tmp_path, repo, sha)
    (ws / "left.txt").write_text("left")
    assert check_out(tmp_path, repo, sha) == ws
    assert (ws / "run.sh").exists() and not (ws / "left.txt").exists()


def commit_of(tmp_path: Path, *paths: str) -> tuple[Path, str]:
    """그 이름들만 든 커밋. `git add` 는 나쁜 이름을 거절하므로 트리를 바로 적는다. 파일의 내용은
    자기 경로다."""
    repo = tmp_path / "origin"
    repo.mkdir()
    git("init", "-q", cwd=repo)

    def ask(*args: str, data: bytes) -> bytes:
        done = subprocess.run(["git", *args], cwd=repo, input=data, capture_output=True, check=True)
        return done.stdout.strip()

    def tree(files: dict[bytes, bytes]) -> bytes:
        folders: dict[bytes, dict[bytes, bytes]] = {}
        lines = []
        for path, blob in files.items():
            head, slash, rest = path.partition(b"/")
            if slash:
                folders.setdefault(head, {})[rest] = blob
            else:
                lines.append(b"100644 blob " + blob + b"\t" + head)
        lines += [b"040000 tree " + tree(sub) + b"\t" + name for name, sub in folders.items()]
        return ask("mktree", "-z", data=b"".join(line + b"\0" for line in lines))

    names = [path.encode("utf-8") for path in paths]
    blobs = {name: ask("hash-object", "-w", "--stdin", data=name) for name in names}
    sha = git("commit-tree", tree(blobs).decode(), "-m", "first", cwd=repo)
    git("update-ref", "refs/heads/main", sha, cwd=repo)
    return repo, sha


@needs_git
@pytest.mark.parametrize(
    "bad, named",
    [
        (["Readme.md", "readme.md"], "Readme.md"),
        (["Docs/a.md", "docs/a.md"], "a.md"),
        (["Docs/a.md", "docs"], "a.md"),
        (["trail."], "trail."),
        (["sub/trail /f"], "f"),
        (["a:b"], "a:b"),
        (["aux.c"], "aux.c"),
        (["sub/nul"], "nul"),
        (["q?", "zz."], "q?"),  # 첫 이름을 말한다
    ],
)
def test_nw16_a_commit_windows_cannot_hold_fails_before_the_checkout(
    windows, tmp_path, monkeypatch, bad, named
):
    """git 은 `Readme.md` 와 `readme.md` 를 한 파일로 두고 0 으로 끝난다. `core.protectNTFS` 가 꺼진
    기기에서는 `trail.` 도 `trail` 로 둔다(Windows 11, git 2.53 에서 잼)."""
    (windows / ".gitconfig").write_text("[core]\n\tprotectNTFS = false\n", encoding="utf-8")
    repo, sha = commit_of(tmp_path, "good.txt", *bad)
    checked_out = []
    monkeypatch.setattr(materialize, "checkout", lambda *a, **kw: checked_out.append(a))
    with pytest.raises(MaterializeError) as caught:
        check_out(tmp_path, repo, sha)
    assert caught.value.code == "snapshot_rejected"
    assert caught.value.args_public["kind"] == "unreadable"
    assert caught.value.args_public["member"].endswith(named)
    assert checked_out == [] and not (tmp_path / "ws").exists()


@needs_git
def test_a_committed_name_that_is_not_utf8_is_rejected(windows, tmp_path, monkeypatch):
    """git 은 Latin-1 의 `\\xe9.txt` 를 `é.txt` 로 두고 0 으로 끝난다."""
    monkeypatch.setattr(materialize, "checkout", lambda *a, **kw: None)
    repo = tmp_path / "origin"
    repo.mkdir()
    git("init", "-q", cwd=repo)
    blob = git("hash-object", "-w", "--stdin", cwd=repo)
    made = subprocess.run(
        ["git", "mktree", "-z"],
        cwd=repo,
        input=b"100644 blob " + blob.encode() + b"\t\xe9.txt\0",
        capture_output=True,
        check=True,
    )
    sha = git("commit-tree", made.stdout.decode().strip(), "-m", "first", cwd=repo)
    git("update-ref", "refs/heads/main", sha, cwd=repo)
    with pytest.raises(MaterializeError) as caught:
        check_out(tmp_path, repo, sha)
    assert caught.value.code == "snapshot_rejected" and "UTF-8" in caught.value.log


@needs_git
def test_ordinary_names_are_checked_out(windows, tmp_path):
    """`Docs` 와 `docs` 는 안의 이름이 다르면 한 폴더에 모이고 잃는 파일이 없다."""
    names = ["Docs/a.md", "docs/b.md", "src/aux_.c", "한글 이름.txt", ".github/x.yml"]
    repo, sha = commit_of(tmp_path, *names)
    ws = check_out(tmp_path, repo, sha)
    assert {n: (ws / n).read_bytes().decode() for n in names} == {n: n for n in names}


@needs_git
def test_a_commit_with_a_submodule_and_attributes_is_checked_out(windows, tmp_path):
    """서브모듈은 빈 폴더로 남고 설정이 없는 필터(LFS)는 저장된 그대로다. 잃은 것이 아니다."""
    repo, first = commit_of(tmp_path, "app.bin", "a.txt")
    git("reset", "-q", "--hard", first, cwd=repo)
    (repo / ".gitattributes").write_bytes(b"*.bin filter=lfs -text\n*.txt text eol=crlf\n")
    git("add", ".gitattributes", cwd=repo)
    git("update-index", "--add", "--cacheinfo", f"160000,{first},vendor/lib", cwd=repo)
    git("commit", "-q", "-m", "second", cwd=repo)
    ws = check_out(tmp_path, repo, git("rev-parse", "HEAD", cwd=repo))
    assert (ws / "app.bin").read_bytes() == b"app.bin"
    assert (ws / "a.txt").exists()
    assert (ws / "vendor" / "lib").is_dir()


@needs_git
def test_a_commit_without_files_is_checked_out(windows, tmp_path):
    repo, first = commit_of(tmp_path, "a.txt")
    git("reset", "-q", "--hard", first, cwd=repo)
    git("rm", "-q", "a.txt", cwd=repo)
    git("commit", "-q", "-m", "empty", cwd=repo)
    ws = check_out(tmp_path, repo, git("rev-parse", "HEAD", cwd=repo))
    assert [p.name for p in ws.iterdir()] == [".git"]


@needs_git
def test_a_file_git_did_not_write_fails_the_checkout(windows, tmp_path, monkeypatch):
    """git 은 만들지 못한 파일이나 링크를 stderr 로만 말하고 0 으로 끝난다."""
    repo, sha = commit_of(tmp_path, "good.txt", "sub/lost.txt")
    real = materialize.checkout

    def checkout(mirror, workspace, *args, **kwargs):
        real(mirror, workspace, *args, **kwargs)
        (workspace / "sub" / "lost.txt").unlink()

    monkeypatch.setattr(materialize, "checkout", checkout)
    with pytest.raises(MaterializeError) as caught:
        check_out(tmp_path, repo, sha)
    assert caught.value.code == "snapshot_rejected"
    assert caught.value.args_public == {"kind": "unreadable", "member": "sub/lost.txt"}
    assert not (tmp_path / "ws").exists()


@windows_only
@needs_git
def test_a_committed_path_too_long_for_git_fails_the_checkout(windows, tmp_path):
    (windows / ".gitconfig").write_text("[core]\n\tlongpaths = false\n", encoding="utf-8")
    name = path_of_length(tmp_path / "ws", 280, name="f" * 60)
    repo, sha = commit_of(tmp_path, "good.txt", name)
    with pytest.raises(MaterializeError) as caught:
        check_out(tmp_path, repo, sha)
    assert caught.value.code == "snapshot_rejected"
    assert caught.value.args_public["member"] == name


@needs_git
def test_a_checkout_does_not_reuse_a_workspace_that_cannot_be_cleared(
    windows, tmp_path, monkeypatch
):
    """맨 `PermissionError` 는 로컬 워커의 레인을 멈춘다."""
    repo, sha, _ = repository(tmp_path)
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "held").write_bytes(b"held")
    monkeypatch.setattr(winfiles, "remove_tree", lambda path: False)
    with pytest.raises(MaterializeError) as caught:
        check_out(tmp_path, repo, sha)
    assert caught.value.code == "workspace_failed"
    assert files_under(tmp_path / "ws") == {"held"}


@windows_only
@needs_git
def test_a_file_someone_holds_open_fails_the_checkout_and_not_the_worker(windows, tmp_path):
    repo, sha, _ = repository(tmp_path)
    (tmp_path / "ws").mkdir()
    with open(tmp_path / "ws" / "held", "wb"), pytest.raises(MaterializeError) as caught:
        check_out(tmp_path, repo, sha)
    assert caught.value.code == "workspace_failed"


def test_git_gets_the_names_windows_programs_need(windows):
    base = {"Path": "C:\\git", "SystemRoot": "C:\\Windows", "USERPROFILE": "C:\\u", "X_TOKEN": "t"}
    env = gitops.git_env(base)
    assert {k: env.get(k) for k in ("PATH", "SYSTEMROOT", "USERPROFILE", "X_TOKEN")} == {
        "PATH": "C:\\git",
        "SYSTEMROOT": "C:\\Windows",
        "USERPROFILE": "C:\\u",
        "X_TOKEN": None,
    }


def test_the_output_of_git_is_read_as_utf8(windows):
    """Windows 의 기본 인코딩은 UTF-8 이 아니다(M1)."""
    seen = {}

    def run(argv, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, "", "")

    gitops._run_git(["version"], what="git version", timeout=5, run=run)
    assert (seen.get("encoding"), seen.get("errors")) == ("utf-8", "replace")


@windows_only
@needs_git
def test_a_git_in_the_current_folder_is_not_run(tmp_path, monkeypatch):
    """Windows 는 이름만 주면 현재 폴더를 PATH 보다 먼저 본다."""
    planted = tmp_path / "git.exe"
    shutil.copy(os.path.join(os.environ["SYSTEMROOT"], "System32", "whoami.exe"), planted)
    monkeypatch.chdir(tmp_path)
    done = gitops._run_git(["version"], what="git version", timeout=GIT_TIMEOUT)
    assert done.stdout.startswith("git version")
    monkeypatch.setenv("PATH", "")
    with pytest.raises(gitops.GitError) as caught:
        gitops._run_git(["version"], what="git version", timeout=GIT_TIMEOUT)
    assert caught.value.kind == "no_git"


# ── git 의 트리 끝내기 ────────────────────────────────────────────────────────


class FakeTree:
    """끝나지 않는 git. `communicate` 가 `error` 를 던진다."""

    def __init__(self, error: type[BaseException], calls: list[str]) -> None:
        self.error, self.calls = error, calls
        self.proc = self
        self.returncode = None

    def communicate(self, timeout=None):
        if "terminate" in self.calls:
            return "", ""
        if self.error is subprocess.TimeoutExpired:
            raise subprocess.TimeoutExpired("git", timeout)
        raise self.error

    def kill(self):
        self.calls.append("kill")

    def wait(self, timeout=None):
        return 1

    def terminate(self, code=1):
        self.calls.append("terminate")
        return True

    def close(self):
        self.calls.append("close")


@pytest.fixture
def endless(windows, monkeypatch):
    """가짜 `winproc` 이 주는 트리와 부른 순서. 진짜 프로세스는 하나도 뜨지 않는다."""

    def install(error: type[BaseException]) -> list[str]:
        calls: list[str] = []
        monkeypatch.setattr(winproc, "spawn", lambda argv, **kw: FakeTree(error, calls))
        return calls

    def popen(*args, **kwargs):
        raise AssertionError("git was started outside a tree")

    monkeypatch.setattr(gitops.subprocess, "Popen", popen)
    monkeypatch.setattr(gitops, "git_command", lambda env: "git", raising=False)
    return install


def test_nw74_a_git_past_its_time_limit_has_its_tree_ended_once(endless):
    calls = endless(subprocess.TimeoutExpired)
    with pytest.raises(gitops.GitTimeout) as caught:
        gitops._run_git(["fetch"], what="git fetch", timeout=0)
    assert caught.value.kind == "timeout"
    assert calls == ["terminate", "close"]


def test_nw80_ctrl_c_ends_the_tree_once_and_goes_on(endless):
    calls = endless(KeyboardInterrupt)
    with pytest.raises(KeyboardInterrupt):
        gitops._run_git(["fetch"], what="git fetch", timeout=60)
    assert calls == ["terminate", "close"]


HANG = """
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
with open(sys.argv[1] + ".new", "w") as fh:
    fh.write(f"{os.getpid()} {child.pid}")
os.replace(sys.argv[1] + ".new", sys.argv[1])
time.sleep(300)
"""


class HangingGit:
    """진짜 git 이 셸을 거쳐 파이썬을, 그 파이썬이 또 하나를 띄우고 모두 멈춰 있다."""

    def __init__(self, tmp_path: Path) -> None:
        self.pids = tmp_path / "pids"
        script = tmp_path / "hang.py"
        script.write_text(HANG, encoding="utf-8")
        words = [Path(p).as_posix() for p in (sys.executable, script, self.pids)]
        self.argv = ["-c", "alias.hang=!" + shlex.join(words), "hang"]

    def look(self) -> list[winproc.Process]:
        return [winproc.look_up(int(pid)) for pid in self.pids.read_text().split()]

    def left_after(self, seconds: float, before: list[winproc.Process]) -> list:
        deadline = time.monotonic() + seconds
        while True:
            left = [a for a, b in zip(self.look(), before, strict=True) if a == b]
            if not left or time.monotonic() >= deadline:
                return left
            time.sleep(0.02)


@pytest.fixture
def hanging(tmp_path):
    """시험이 빨갛게 끝나도 띄운 프로세스를 남기지 않는다. 모두 이 시험이 띄운 것이다."""
    made = HangingGit(tmp_path)
    yield made
    if made.pids.exists():
        for pid in made.pids.read_text().split():
            with contextlib.suppress(OSError):
                os.kill(int(pid), signal.SIGTERM)


@windows_only
@needs_git
def test_nw74_a_real_git_tree_is_gone_after_the_time_limit(hanging, monkeypatch):
    before: list[winproc.Process] = []

    def clock() -> float:  # 손자가 뜬 것을 본 순간 시한이 지난다
        if not before and hanging.pids.exists():
            before.extend(hanging.look())
        return 1e9 if before else 0.0

    real = gitops._run_in_tree
    monkeypatch.setattr(gitops, "_run_in_tree", lambda a, t, **kw: real(a, t, clock=clock, **kw))
    with pytest.raises(gitops.GitTimeout):
        gitops._run_git(hanging.argv, what="git hang", timeout=GIT_TIMEOUT)
    assert [p.state for p in before] == [winproc.ALIVE] * 2
    assert hanging.left_after(5, before) == []


@windows_only
@needs_git
def test_nw80_a_real_interrupt_ends_the_tree_without_waiting_for_git(hanging):
    """Windows 에서 `communicate` 는 기다리는 동안 Ctrl-C 를 받지 못하므로 짧게 나눠 기다린다."""
    before: list[winproc.Process] = []

    def interrupt() -> None:
        deadline = time.monotonic() + GIT_TIMEOUT
        while not hanging.pids.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        before.extend(hanging.look())
        _thread.interrupt_main()

    thread = threading.Thread(target=interrupt)
    thread.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            gitops._run_git(hanging.argv, what="git hang", timeout=GIT_TIMEOUT)
    finally:
        thread.join()
    assert [p.state for p in before] == [winproc.ALIVE] * 2
    assert hanging.left_after(5, before) == []


@windows_only
@needs_git
def test_nw124_the_token_file_of_a_windows_path_is_read_by_git(tmp_path):
    folder = tmp_path / "한글 folder's"
    folder.mkdir()
    token = folder / "token file.txt"
    value = "-".join(["token", "for", "this", "test"])
    token.write_text(value + "\n", encoding="utf-8")
    env = gitops.git_env(credential=token)
    done = subprocess.run(
        [gitops.git_command(env), "credential", "fill"],
        input="protocol=https\nhost=example.invalid\n\n",
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=GIT_TIMEOUT,
    )
    assert done.returncode == 0, done.stderr
    assert f"password={value}" in done.stdout.splitlines()
