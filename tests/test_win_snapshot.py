"""Windows 클라이언트의 스냅샷과 받은 산출물 (docs/m5y-workplan.md §4.5).

보낼 때: 경로는 `/`, 실행 비트와 링크는 git 목록에서, 정션 안의 파일은 보내지 않는다. 받을 때:
Windows 가 담을 수 없는 이름이 하나라도 있으면 아무것도 쓰지 않는다. 위쪽 시험은 어느 OS 에서나
돈다(`test_win_workspace.py` 와 같은 방식).
"""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from gitrepo import git
from remote_ci_monitor import apply, gitops, winapi, winfiles
from remote_ci_monitor import client as client_mod
from remote_ci_monitor.client import make_snapshot
from remote_ci_monitor.core import snapshot as rules
from remote_ci_monitor.core.artifacts import BundleFile
from remote_ci_monitor.core.manifest import validate_manifest
from remote_ci_monitor.materialize import data_filter

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")


@pytest.fixture
def windows(monkeypatch, tmp_path):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "long_paths_enabled", lambda: False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    if sys.platform != "win32":
        monkeypatch.setattr(gitops, "git_command", lambda env: "git", raising=False)


def write(root: Path, files: dict[str, bytes]) -> Path:
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    return root


def repository(tmp_path: Path, files: dict[str, bytes]) -> Path:
    root = write(tmp_path / "repo", files)
    git("init", "-q", cwd=root)
    git("config", "core.filemode", "false", cwd=root)
    git("add", "-A", cwd=root)
    return root


class Taken:
    """찍은 스냅샷과 그 tar 의 멤버, 사람에게 한 말."""

    def __init__(self, root: Path, tmp_path: Path, **kwargs) -> None:
        self.said: list[str] = []
        self.snap = make_snapshot(root, tar_dir=tmp_path, progress=self.said.append, **kwargs)
        with tarfile.open(self.snap.tar_path) as tar:
            self.members = {m.name: m for m in tar}
            self.data = {m.name: tar.extractfile(m).read() for m in tar if m.isreg()}
        self.entries = {e.path: e for e in self.snap.entries}
        validate_manifest(self.snap.manifest(), max_bytes=1 << 30)  # 서버가 받는 꼴이다
        assert sorted(self.members) == sorted(self.entries) == sorted(self.snap.files)


# ── 보낼 때 ──────────────────────────────────────────────────────────────────


@needs_git
def test_nw51_the_executable_bit_comes_from_git(windows, tmp_path):
    """Windows 의 `st_mode` 에는 실행 비트가 없다(M5c). 디스크의 비트를 거꾸로 두어 가른다."""
    root = repository(tmp_path, {"run.sh": b"#!/bin/sh\n", "data.txt": b"d"})
    git("update-index", "--chmod=+x", "run.sh", cwd=root)
    git("update-index", "--chmod=-x", "data.txt", cwd=root)
    (root / "run.sh").chmod(0o644)
    (root / "data.txt").chmod(0o755)
    (root / "new.sh").write_bytes(b"unknown to git")
    (root / "new.sh").chmod(0o755)
    taken = Taken(root, tmp_path)
    assert {p: e.mode for p, e in taken.entries.items()} == {
        "run.sh": 0o100755,
        "data.txt": 0o100644,
        "new.sh": 0o100644,
    }
    assert {p: m.mode for p, m in taken.members.items()} == {
        "run.sh": 0o755,
        "data.txt": 0o644,
        "new.sh": 0o644,
    }


@needs_git
def test_a_snapshot_below_the_top_of_the_repository_keeps_its_modes(windows, tmp_path):
    root = repository(tmp_path, {"app/한글.sh": b"#!/bin/sh\n", "other.txt": b"o"})
    git("update-index", "--chmod=+x", "app/한글.sh", cwd=root)
    taken = Taken(root / "app", tmp_path)
    assert {p: e.mode for p, e in taken.entries.items()} == {"한글.sh": 0o100755}


@needs_git
def test_a_mode_list_that_cannot_be_read_is_not_a_tree_without_modes(
    windows, tmp_path, monkeypatch
):
    root = repository(tmp_path, {"run.sh": b"#!/bin/sh\n"})
    real = client_mod.subprocess.run

    def run(argv, **kwargs):
        if "-s" in argv:
            return subprocess.CompletedProcess(argv, 128, b"", b"fatal")
        return real(argv, **kwargs)

    monkeypatch.setattr(client_mod.subprocess, "run", run)
    with pytest.raises(OSError):
        make_snapshot(root, tar_dir=tmp_path)


@needs_git
@pytest.mark.parametrize("folder", ["", "app"])
@pytest.mark.parametrize("why", ["owner", "timeout", "no git", "broken worktree"])
def test_a_git_folder_git_cannot_read_is_not_sent_as_a_plain_folder(
    windows, tmp_path, monkeypatch, why, folder
):
    """보통 폴더로 치면 `.gitignore` 가 막던 `.env` 까지 보낸다."""
    root = repository(tmp_path, {".gitignore": b".env\n", "app/a": b"a", "app/.env": b"secret"})
    (root / ".env").write_bytes(b"secret")
    if why == "owner":
        monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")  # git 자신의 시험이 쓰는 이름
        probe = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--git-dir"], capture_output=True, check=False
        )
        if probe.returncode == 0:  # 이 이름은 git 의 시험용이라 빌드에 따라 듣지 않는다
            pytest.skip("this git does not honour GIT_TEST_ASSUME_DIFFERENT_OWNER")
    elif why == "timeout":

        def run(argv, **kwargs):
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

        monkeypatch.setattr(client_mod.subprocess, "run", run)
    elif why == "no git":

        def missing(env):
            raise FileNotFoundError(2, "git is not on PATH")

        monkeypatch.setattr(gitops, "git_command", missing)
    else:
        shutil.move(root / ".git", tmp_path / "moved")
        (root / ".git").write_text("gitdir: ../nowhere\n", encoding="utf-8")
    tars = tmp_path / "tars"
    tars.mkdir()
    with pytest.raises(OSError) as caught:
        make_snapshot(root / folder, tar_dir=tars)
    line = str(caught.value)
    assert str(root / ".git") in line and "\n" not in line
    said = {
        "owner": "dubious ownership",
        "timeout": "did not answer",
        "no git": "git is not on PATH",
        # git 2.56 은 「gitfile …」로 답한다
        "broken worktree": ("not a git repository", "gitfile"),
    }
    expected = said[why] if isinstance(said[why], tuple) else (said[why],)
    assert any(word in line for word in expected), line
    assert list(tars.iterdir()) == []


@pytest.mark.parametrize("installed", [True, False])
def test_a_folder_that_is_no_repository_is_sent_with_or_without_git(
    windows, tmp_path, monkeypatch, installed
):
    if not installed:
        monkeypatch.setattr(gitops, "git_command", lambda env: str(tmp_path / "no-such-git"))
    root = write(tmp_path / "tree", {"a": b"a", ".env": b"e"})
    assert Taken(root, tmp_path).snap.files == (".env", "a")


def test_nw52_a_plain_folder_gives_the_same_slash_paths_twice(windows, tmp_path):
    root = write(tmp_path / "tree", {"a.txt": b"a", "sub/deep/b.txt": b"b\r\n\x1a", "sub/c": b""})
    first, second = Taken(root, tmp_path), Taken(root, tmp_path)
    assert first.snap.files == ("a.txt", "sub/c", "sub/deep/b.txt")
    assert first.snap.tree_hash == second.snap.tree_hash
    assert first.data["sub/deep/b.txt"] == b"b\r\n\x1a"
    assert {e.mode for e in first.entries.values()} == {0o100644}


def test_nw75_files_below_a_junction_are_not_sent_and_it_is_named(windows, tmp_path, monkeypatch):
    root = write(
        tmp_path / "tree", {"a.txt": b"a", "sub/jump/secret.txt": b"s", "skipped/x/y": b"y"}
    )
    real = winfiles.is_reparse
    monkeypatch.setattr(
        winfiles, "is_reparse", lambda p: Path(p).name in ("jump", "skipped") or real(p)
    )
    taken = Taken(root, tmp_path, excludes=["skipped/"])
    assert taken.snap.files == ("a.txt",)
    lines = [line for line in taken.said if "jump" in line]
    assert len(lines) == 1 and "sub/jump" in lines[0] and "skipping" in lines[0]
    assert not any("skipped" in line for line in taken.said)  # 어차피 안 보내는 폴더다


def test_many_junctions_are_named_in_one_line(windows, tmp_path, monkeypatch):
    """pnpm 의 `node_modules` 에는 정션이 수천 개 있다."""
    root = write(tmp_path / "tree", {f"n/j{i}/f": b"" for i in range(9)} | {"a": b"a"})
    real = winfiles.is_reparse
    monkeypatch.setattr(winfiles, "is_reparse", lambda p: Path(p).name[0] == "j" or real(p))
    lines = [line for line in Taken(root, tmp_path).said if "n/j" in line]
    assert len(lines) == 1 and "9 " in lines[0] and "n/j0" in lines[0] and "n/j8" not in lines[0]


def make_junction(link: Path, target: Path) -> None:
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True
    )


@windows_only
def test_nw75_a_real_junction_is_not_entered(tmp_path):
    outside = write(tmp_path / "outside", {"secret.txt": b"s"})
    root = write(tmp_path / "tree", {"a.txt": b"a"})
    make_junction(root / "jump", outside)
    make_junction(root / "loop", root)  # 자기를 가리키면 훑기가 끝나지 않는다
    taken = Taken(root, tmp_path)
    assert taken.snap.files == ("a.txt",)
    assert any("jump" in line and "loop" in line for line in taken.said)


@needs_git
def test_a_junction_in_a_git_folder_is_not_entered_either(windows, tmp_path, monkeypatch):
    """`git ls-files` 는 정션 안의 파일도 준다(Windows 11, git 2.53 에서 잼)."""
    root = repository(tmp_path, {"a.txt": b"a", "kept/b.txt": b"b", "jump/in/secret.txt": b"s"})
    if sys.platform == "win32":
        shutil.move(root / "jump", tmp_path / "outside")
        make_junction(root / "jump", tmp_path / "outside")
    else:
        real = winfiles.is_reparse
        monkeypatch.setattr(winfiles, "is_reparse", lambda p: Path(p).name == "jump" or real(p))
    taken = Taken(root, tmp_path)
    assert taken.snap.files == ("a.txt", "kept/b.txt")
    assert len([line for line in taken.said if "jump" in line]) == 1


@needs_git
def test_a_link_git_keeps_as_text_is_sent_as_a_link(windows, tmp_path):
    """`core.symlinks=false` 인 체크아웃에서 링크는 대상이 적힌 글 파일이다."""
    root = repository(tmp_path, {"sub/real.txt": b"r", "sub/link": b"real.txt"})
    git("config", "core.symlinks", "false", cwd=root)
    blob = git("hash-object", "-w", "sub/link", cwd=root)
    git("update-index", "--cacheinfo", f"120000,{blob},sub/link", cwd=root)
    taken = Taken(root, tmp_path)
    link = taken.entries["sub/link"]
    assert (link.kind, link.mode, link.target, link.size) == ("link", 0o120000, "real.txt", 0)
    assert link.sha256 == hashlib.sha256(b"real.txt").hexdigest()
    assert taken.members["sub/link"].issym()
    assert taken.members["sub/link"].linkname == "real.txt"

    # 링크를 만들 수 있는 저장소에서 글 파일이면 사람이 링크를 파일로 바꾼 것이다
    git("config", "core.symlinks", "true", cwd=root)
    taken = Taken(root, tmp_path)
    assert taken.entries["sub/link"].kind == "file"
    assert taken.data["sub/link"] == b"real.txt"


def test_real_links_are_sent_with_slashes_and_those_that_leave_are_named(
    windows, tmp_path, monkeypatch
):
    root = write(tmp_path / "tree", {"sub/real.txt": b"r", "z/keep": b"k"})
    try:
        os.symlink(os.path.join("..", "sub", "real.txt"), root / "z" / "in")
        os.symlink(os.path.join("..", "..", "out"), root / "z" / "up")
        os.symlink(tmp_path / "abs", root / "z" / "abs")
    except OSError:
        pytest.skip("this account cannot create symbolic links")
    real = os.readlink
    monkeypatch.setattr(os, "readlink", lambda p: real(p).replace("/", "\\"))  # Windows 의 답
    taken = Taken(root, tmp_path)
    assert taken.snap.files == ("sub/real.txt", "z/in", "z/keep")
    assert taken.entries["z/in"].target == taken.members["z/in"].linkname == "../sub/real.txt"
    for name in ("z/up", "z/abs"):
        assert len([line for line in taken.said if f"skipping symlink {name} " in line]) == 1


def test_a_link_whose_target_begins_with_two_dots_is_in_the_list_and_the_tar(windows, tmp_path):
    root = write(tmp_path / "tree", {"..b": b"b"})
    try:
        os.symlink("..b", root / "link")
    except OSError:
        pytest.skip("this account cannot create symbolic links")
    taken = Taken(root, tmp_path)  # 둘이 같은 트리인지는 `Taken` 이 본다
    assert taken.entries["link"].target == taken.members["link"].linkname == "..b"


@pytest.mark.parametrize(
    "target, reason",
    [
        ("b.txt", None),
        ("../b.txt", None),
        ("..b", None),
        ("../../b.txt", "points outside the tree"),
        ("../..", "points outside the tree"),
        ("/b", "absolute target"),
        ("C:/b", "absolute target"),
        ("D:b", "absolute target"),
        ("//192.0.2.10/share/b", "absolute target"),
        ("//?/C:/b", "absolute target"),
    ],
)
def test_where_a_link_leads(target, reason):
    assert rules.link_problem("sub/link", target) == reason


def test_the_index_list_is_read_by_path():
    raw = b"100755 " + b"0" * 40 + b" 0\ta b.sh\x00120000 " + b"1" * 40 + b" 0\td/\xed\x95\x9c\x00"
    assert rules.index_modes(raw) == {"a b.sh": 0o100755, "d/한": 0o120000}
    assert rules.index_modes(b"") == {}


@needs_git
def test_the_names_git_prints_are_read_as_utf8(windows, tmp_path):
    root = repository(tmp_path, {"a": b"a"})
    git("commit", "-q", "-m", "first", cwd=root)
    git("checkout", "-q", "-b", "한글-브랜치", cwd=root)
    snap = make_snapshot(root, tar_dir=tmp_path)
    assert (snap.branch, snap.dirty) == ("한글-브랜치", False)
    assert snap.base_sha == git("rev-parse", "HEAD", cwd=root)


@windows_only
@needs_git
def test_a_git_in_the_folder_being_sent_is_not_run(tmp_path, monkeypatch):
    root = repository(tmp_path, {"a": b"a"})
    shutil.copy(os.path.join(os.environ["SYSTEMROOT"], "System32", "whoami.exe"), root / "git.exe")
    monkeypatch.chdir(root)
    snap = make_snapshot(root, tar_dir=tmp_path)
    assert snap.dirty is True and snap.files == ("a", "git.exe")


# ── 받을 때 ──────────────────────────────────────────────────────────────────


def received(tmp_path: Path, *names: str) -> tuple[list[BundleFile], Path, Path]:
    """받은 묶음과 스테이징, 작업 트리. 나쁜 이름은 스테이징에 만들 수 없으므로 목록에만 있다."""
    staging = write(tmp_path / "staging", {"good.txt": b"new"})
    root = write(tmp_path / "root", {"mine.txt": b"mine"})
    sha = hashlib.sha256(b"new").hexdigest()
    return [BundleFile(n, 3, sha, 0o644) for n in ("good.txt", *names)], staging, root


@pytest.mark.parametrize(
    "name", ["C:evil.txt", "a.txt:stream", "out/CON", "out/nul.txt", "trail.", "x/y /z", "q?"]
)
def test_nw50_a_bundle_with_a_name_windows_cannot_hold_writes_nothing(
    windows, tmp_path, monkeypatch, name
):
    monkeypatch.chdir(tmp_path)
    files, staging, root = received(tmp_path, name)
    plan = apply.plan(files, {}, root)
    assert not plan.safe()
    reasons = {e.path: e.reason for e in plan.entries if e.verdict == apply.UNSAFE}
    assert list(reasons) == [name] and "Windows" in reasons[name]
    result = apply.apply(plan, staging, root)
    assert (result.wrote, result.complete) == (0, False)
    assert sorted(p.name for p in tmp_path.rglob("*")) == [
        "good.txt",
        "mine.txt",
        "root",
        "staging",
    ]


def test_a_path_too_long_for_this_computer_writes_nothing(windows, tmp_path, monkeypatch):
    """한계는 그 파일 곁에 먼저 만드는 임시 파일의 이름으로 본다."""
    root = tmp_path / "root"
    spare = len("." + "." + "12345678" + ".part")
    longest = 259 - spare - len(str(root)) - 1
    name = "/".join(["d" * 40] * 2 + ["f" * (longest - 82)])
    files, staging, root = received(tmp_path, name)
    write(staging, {name: b"new"})
    assert apply.apply(apply.plan(files, {}, root), staging, root).complete
    files, staging, root = received(tmp_path, name + "f")
    plan = apply.plan(files, {}, root)
    assert [e.path for e in plan.entries if e.verdict == apply.UNSAFE] == [name + "f"]
    monkeypatch.setattr(winapi, "long_paths_enabled", lambda: True)
    assert apply.plan(files, {}, root).safe()


def test_a_folder_that_is_a_junction_is_not_written_through(windows, tmp_path, monkeypatch):
    files, staging, root = received(tmp_path, "out/a.txt")
    write(staging, {"out/a.txt": b"new"})
    assert apply.plan(files, {}, root).safe()  # 아직 없는 폴더는 괜찮다
    (root / "out").mkdir()
    assert apply.plan(files, {}, root).safe()
    real = winfiles.is_reparse
    monkeypatch.setattr(winfiles, "is_reparse", lambda p: Path(p).name == "out" or real(p))
    assert not apply.plan(files, {}, root).safe()


def test_a_file_someone_is_reading_is_replaced_when_they_finish(windows, tmp_path, monkeypatch):
    """백신이나 편집기가 잠깐 쥔 파일은 다시 해 본다(§4.3)."""
    files, staging, root = received(tmp_path)
    real, refused = os.replace, []

    def replace(src, dst):
        if not refused:
            refused.append(dst)
            error = PermissionError(13, "fake")
            error.winerror = 5
            raise error
        return real(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    result = apply.apply(apply.plan(files, {}, root), staging, root)
    assert refused and (result.wrote, result.complete) == (1, True)


@pytest.mark.parametrize("name", ["C:evil.txt", "Z:evil.txt", "a:b", "NUL"])
def test_a_bundle_is_not_unpacked_under_a_name_windows_cannot_hold(windows, tmp_path, name):
    """`rcm` 은 받은 묶음을 먼저 임시 폴더에 푼다. 그때도 같은 필터를 쓰고 `TarError` 를 실패로
    받는다 — 다른 드라이브의 이름에 나던 맨 `ValueError` 는 아무도 안 잡았다(F16)."""
    bundle = tmp_path / "bundle.tar"
    with tarfile.open(bundle, "w") as tar:
        info = tarfile.TarInfo(name)
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    staging = tmp_path / "staging"
    staging.mkdir()
    with tarfile.open(bundle) as tar, pytest.raises(tarfile.TarError):
        tar.extractall(path=staging, filter=data_filter)
    assert list(staging.iterdir()) == []


def test_the_other_systems_still_take_those_names(tmp_path, monkeypatch):
    """공용 규칙은 안 바뀐다: macOS 와 Linux 에서는 지금처럼 쓴다."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    files, _, root = received(tmp_path, "out/nul.txt", "q?", "aux.c")
    assert apply.plan(files, {}, root).safe()
