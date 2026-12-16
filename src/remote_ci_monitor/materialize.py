"""워크스페이스 자재화 — tree(tar 안전 추출) · git_ref(미러 fetch · 체크아웃).

`tarfile.extractall(filter="data")`(3.11.4+)로 절대 경로 · `..` · 바깥을 가리키는 링크 · 장치 파일을
거부한다. 링크는 이 모듈의 `data_filter` 가 만들 글자로 한 번 더 본다(심볼릭 링크를 거친 링크).
실패는 **문구가 아니라 코드**로 돌려준다(`MaterializeError`) — 공개 요약으로 가는 값은
닫힌 코드와 경계가 정해진 인자뿐이고, 원문은 보호된 잡 로그로만 간다.
"""

from __future__ import annotations

import os
import posixpath
import shutil
import tarfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from remote_ci_monitor import fsops, winapi, winfiles
from remote_ci_monitor.core import outcome, winrules
from remote_ci_monitor.core.artifacts import collision_key
from remote_ci_monitor.core.gitref import is_full_sha, short_sha
from remote_ci_monitor.core.manifest import (
    Manifest,
    ManifestError,
    assemble_plan,
    validate_manifest,
)
from remote_ci_monitor.core.model import Job
from remote_ci_monitor.gitops import (
    GitError,
    checkout,
    committed_names,
    ensure_mirror,
    fetch_ref,
    has_commit,
    missing_names,
)


class MaterializeError(Exception):
    """워크스페이스를 만들 수 없다.

    **문구가 아니라 코드**를 든다(`outcome.PREFLIGHT_CODES`). 자유 문구를 들고 다니면 그 문구가
    잡 요약으로, 요약은 토큰 없이 읽히는 `/api/status` 로 간다 — 목적지 절대 경로도 git stderr 도
    그 길로 샜다. 인자는 `outcome.PREFLIGHT_ARGS` 가 정한 모양만 지난다.

    `log` 는 **보호된 잡 로그** 전용 원문이다. 진단에 필요한 경로·stderr 는 버리지 않고 토큰
    뒤로 옮긴다 — 너무 씻어서 고칠 수 없게 만드는 것도 실패다.
    """

    def __init__(self, code: str, /, *, log: str = "", key: str = "", **args: Any) -> None:
        self.code = code
        self.args_public = args
        self.log = log
        #: `blob_missing` 의 전체 blob 키 — 공개 요약엔 안 실리고(짧은 sha 만) 워커가 그 행을 지우는
        #: 데 쓴다.
        self.key = key
        super().__init__(outcome.render(code, args) or code)


def _reject_kind(e: BaseException) -> str:
    """tarfile 예외 → `outcome.REJECT_KINDS` 의 닫힌 키. 예외 **문구**는 절대 옮기지 않는다 —
    거기엔 추출 목적지의 절대 경로가 들어간다."""
    return {
        "AbsolutePathError": "absolute_path",
        "OutsideDestinationError": "escapes_workspace",
        "LinkOutsideDestinationError": "link_outside",
        "AbsoluteLinkError": "absolute_link",
        "SpecialFileError": "special_file",
        "ReadError": "not_a_tarball",
        "CompressionError": "unsupported_compression",
        "EOFError": "truncated",
        "LinkTargetMissingError": "unreadable",
    }.get(type(e).__name__, "unreadable")


class LinkTargetMissingError(tarfile.ExtractError):
    """하드 링크의 대상이 앞 멤버에도 디스크에도 없다.

    `tarfile` 은 이때 판을 가리지 않고 맨 `KeyError` 를 낸다(`_find_link_target`). 그대로 두면
    아카이브 거절을 받는 `except` 를 지나 워커 밖으로 나가고, 만들다 만 워크스페이스가 남는다.
    링크를 못 만드는 플랫폼에서 `tarfile` 이 같은 경우에 내는 `ExtractError`("unable to resolve
    link inside archive")와 같은 갈래(`unreadable`)로 둔다.
    """

    def __init__(self, tarinfo: tarfile.TarInfo) -> None:
        self.tarinfo = tarinfo
        super().__init__(f"{tarinfo.name!r}: link target is not in the archive")


def _rejected(e: BaseException) -> MaterializeError:
    """거절된 아카이브 → 코드 · 까닭 · 문제의 멤버 이름. 멤버는 클라이언트가 보낸 이름이라
    `clean_args` 가 이름만 남긴다(경로도 보이지 않는 문자도 지운다)."""
    member = getattr(getattr(e, "tarinfo", None), "name", None)
    args: dict[str, Any] = {"kind": _reject_kind(e)}
    if isinstance(member, str) and member:
        args["member"] = member
    return MaterializeError("snapshot_rejected", log=f"{type(e).__name__}: {e}", **args)


#: `os.path.realpath(strict=ALLOW_MISSING)` 는 3.11.13 부터다. 그보다 앞선 판에서는 `False` 가
#: 가까운 뜻(없는 부분은 글자 그대로 잇는다)이다.
_ALLOW_MISSING: Any = getattr(os.path, "ALLOW_MISSING", False)


def _inside(path: str, root: str) -> bool:
    return os.path.commonpath([path, root]) == root


def _reject_link_at_destination(member: tarfile.TarInfo, dest: str) -> None:
    """링크 멤버 자신의 경로가 대상 폴더 그 자체로 풀리면 거절한다(3.14 의 `data_filter`).

    그런 링크가 대상 폴더를 링크로 바꿔치면 뒤 멤버가 모두 다른 곳으로 간다. 3.14 는
    `OutsideDestinationError` 로 거절하고 3.11 은 이 검사가 없다. 3.14 는 절대 경로 이름과 절대
    링크 대상을 먼저 거절하므로 그 둘은 `tarfile.data_filter` 에 맡긴다 — 두 판에서 같은 예외가
    나도록 이 검사는 `tarfile.data_filter` 보다 앞에서 돈다.
    """
    name = member.name.lstrip("/" + os.sep)
    if os.path.isabs(name) or os.path.isabs(member.linkname):
        return
    own = os.path.realpath(os.path.join(dest, name), strict=_ALLOW_MISSING)
    if own == dest:
        raise tarfile.OutsideDestinationError(member, own)


def data_filter(member: tarfile.TarInfo, dest_path: str | os.PathLike[str]) -> tarfile.TarInfo:
    """`tarfile.data_filter` 에 더해, 링크를 **실제로 만들 글자**로 대상 안인지 한 번 더 본다.

    `data_filter` 는 링크 대상을 원래 글자(`a/../../../x`)로 realpath 해서 검사하고, 링크는
    `normpath` 로 줄인 글자(`../../x`)로 만든다. 3.11 의 `tarfile` 은 하드 링크를
    `os.link(join(dest, 줄인 글자), …)` 로, 심볼릭 링크를 `os.symlink(줄인 글자, …)` 로 만든다
    (`_get_extract_tarinfo` · `makelink_with_filter`). 앞 글자에 심볼릭 링크가 끼면 검사는 안,
    만든 링크는 밖이다. 3.14 는 줄인 글자로 검사해 거절한다 — 판에 기대지 않고 여기서 같은
    거절을 한다. 하드 링크는 그 경로의 글자와 realpath 둘 다, 심볼릭 링크는 링크가 놓일
    폴더에서 푼 realpath 가 대상 안이어야 한다.
    자기 경로가 대상 폴더 그 자체인 링크도 3.14 처럼 거절한다(`_reject_link_at_destination`).
    """
    if winapi.IS_WINDOWS:
        _check_windows_name(member)
        if member.issym():  # `/` 로 적힌 대상은 Windows 가 따라가지 못한다
            member = member.replace(linkname=os.path.normpath(member.linkname), deep=False)
    dest = os.path.realpath(dest_path, strict=_ALLOW_MISSING)
    if member.islnk() or member.issym():
        _reject_link_at_destination(member, dest)
    filtered = tarfile.data_filter(member, os.fspath(dest_path))
    if not (filtered.islnk() or filtered.issym()):
        return filtered
    if filtered.issym():
        link_dir = os.path.dirname(filtered.name.rstrip("/" + os.sep))
        used = os.path.join(dest, link_dir, filtered.linkname)
        lexical_ok = True  # 심볼릭 링크의 글자는 링크가 놓인 **실제** 폴더에서 풀린다
    else:
        used = os.path.join(dest, filtered.linkname)
        lexical_ok = _inside(os.path.normpath(used), dest)
    resolved = os.path.realpath(used, strict=_ALLOW_MISSING)
    if not (lexical_ok and _inside(resolved, dest)):
        raise tarfile.LinkOutsideDestinationError(member, resolved)
    return filtered


# ── Windows 의 풀기 (docs/m5y-workplan.md §4.5) ─────────────────────────────
#
# Windows 는 담을 수 없는 이름을 오류 없이 다른 것으로 바꾸기도 한다: `a:b` 는 `a` 안의 스트림,
# `trail.` 은 `trail`, `Readme.md` 와 `readme.md` 는 한 파일, 권한이 없는 심링크는 복사본이 된다.
# 낸 트리와 다른 트리에서 명령이 돌지 않게, 첫 바이트를 쓰기 전에 모든 이름을 보고 거절한다.


class WindowsPathError(tarfile.TarError):
    """Windows 가 그대로 만들 수 없는 항목. 요약의 갈래는 `unreadable`, 까닭은 잡 로그에만."""

    def __init__(self, tarinfo: tarfile.TarInfo, problem: str) -> None:
        self.tarinfo = tarinfo
        super().__init__(f"{tarinfo.name!r}: {problem}")


def _parts(name: str) -> list[str]:
    """`tarfile` 이 만드는 경로의 조각. 앞의 `/` 와 `./` 는 거기서도 사라진다."""
    return [part for part in name.split("/") if part not in ("", ".")]


def _check_windows_name(member: tarfile.TarInfo) -> None:
    """이름과 링크 대상을 Windows 가 글자 그대로 읽는가. 밖으로 나가는 것은 다른 OS 와 같은 예외로
    거절한다. 대상을 여는 일은 없다 — `//host/share` 를 열면 그 컴퓨터에 접속한다."""
    parts = _parts(member.name)
    if posixpath.normpath("/".join(parts)).split("/")[0] == "..":
        raise tarfile.OutsideDestinationError(member, member.name)
    problem = winrules.path_problem("/".join(parts)) if parts else None
    if member.islnk() or member.issym():
        if member.linkname.startswith("/"):
            raise tarfile.AbsoluteLinkError(member)
        target = [part for part in _parts(member.linkname) if part != ".."]
        if problem is None and target:
            problem = winrules.path_problem("/".join(target))
    if problem is not None:
        raise WindowsPathError(member, problem)


def _check_windows_tree(members: Iterable[tarfile.TarInfo], workspace: Path) -> None:
    """모든 항목의 이름과, 접으면 같아지는 짝과, 풀었을 때의 길이. 아무것도 쓰지 않는다."""
    files: list[str] = []
    folders: dict[str, str] = {}
    for member in members:
        _check_windows_name(member)
        path = "/".join(_parts(member.name))
        if path and member.isdir():
            # 끝의 `/` 때문에 안의 파일과는 겹치지 않고 같은 이름의 파일과만 겹친다
            folders[collision_key(path)] = path + "/"
        elif path:
            files.append(path)
    _check_windows_pairs([*files, *folders.values()])
    if winapi.long_paths_enabled():
        return
    root = os.path.abspath(workspace)
    for path in files:
        _check_windows_length(root, path, folder=False)
    parents = {posixpath.dirname(path) for path in files} - {""}
    for path in sorted(parents | {path.rstrip("/") for path in folders.values()}):
        _check_windows_length(root, path, folder=True)


def _check_windows_pairs(paths: Iterable[str]) -> None:
    pair = winrules.first_collision(paths)
    if pair is not None:
        name, other = (path.rstrip("/") for path in pair)
        raise WindowsPathError(tarfile.TarInfo(name), f"the same name as {other!r} on Windows")


def _check_windows_commit(names: list[str]) -> None:
    """커밋의 이름을 `extract_tree` 와 같은 규칙으로 본다. git 은 접으면 같은 두 이름을 한 파일로
    두고 0 으로 끝난다. 큰 저장소에서도 싸게, 같은 조각은 한 번만 본다."""
    parts = {part for name in names for part in name.split("/")}
    bad = {part for part in parts if winrules.name_problem(part) or "\ufffd" in part}
    for name in names if bad else ():
        if not bad.isdisjoint(name.split("/")):
            problem = winrules.path_problem(name) or "the name is not UTF-8"
            raise WindowsPathError(tarfile.TarInfo(name), problem)
    _check_windows_pairs(names)


def _check_windows_length(root: str, path: str, *, folder: bool) -> None:
    full = os.path.join(root, *path.split("/"))
    if winrules.too_long(full, folder=folder):
        raise WindowsPathError(
            tarfile.TarInfo(path),
            f"the path is too long ({len(full)} characters); this computer has long paths off",
        )


def _clear_on_windows(workspace: Path) -> None:
    """앞 잡의 워크스페이스를 지운다. git 의 객체 파일은 읽기 전용이라 `rmtree` 로는 안 지워진다."""
    if not winfiles.remove_tree(workspace):
        raise MaterializeError(
            "workspace_failed", error="PermissionError", log="the old workspace cannot be removed"
        )


def _extract_on_windows(tar_path: Path, workspace: Path) -> int:
    """`extract_tree` 의 Windows 가지. 목록을 먼저 끝까지 읽어 검사하고, 심링크는 맨 뒤에 만든다."""
    if not hasattr(tarfile, "data_filter"):  # 3.11.4 미만
        raise MaterializeError("workspace_failed", error="NoTarfileDataFilter")
    _clear_on_windows(workspace)
    workspace.mkdir(parents=True)
    try:
        with tarfile.open(tar_path, "r:gz") as tf:
            members = tf.getmembers()
            _check_windows_tree(members, workspace)
            for member in members:
                if not member.issym():
                    _extract_one_on_windows(tf, member, workspace)
            for member in _targets_first([m for m in members if m.issym()], workspace):
                _extract_one_on_windows(tf, member, workspace)
    except (tarfile.TarError, zlib.error, EOFError, OSError, ValueError) as e:
        winfiles.remove_tree(workspace)
        raise _rejected(e) from e
    return len(members)


def _extract_one_on_windows(tf: tarfile.TarFile, member: tarfile.TarInfo, workspace: Path) -> None:
    """하나를 풀고 그 종류로 생겼는지 본다. 링크를 못 만들면 `tarfile` 은 오류 없이 복사본을
    만들거나 아무것도 만들지 않는다(M5a)."""
    try:
        tf.extract(member, path=workspace, filter=data_filter)
    except KeyError as e:
        raise LinkTargetMissingError(member) from e
    made = os.path.join(workspace, *_parts(member.name))
    if member.issym() and not os.path.islink(made):
        raise WindowsPathError(member, "this account cannot create symbolic links on Windows")
    if not os.path.lexists(made):
        raise WindowsPathError(member, "it was not created")


def _targets_first(links: list[tarfile.TarInfo], workspace: Path) -> Iterator[tarfile.TarInfo]:
    """대상이 이미 있는 링크부터. 파일용과 폴더용 심링크가 따로라서 대상이 없을 때 만든 링크로는
    폴더에 들어갈 수 없다. 대상이 끝내 없는 링크는 남은 순서대로 준다."""
    while links:
        ready = [
            link
            for link in links
            if os.path.exists(os.path.join(workspace, posixpath.dirname(link.name), link.linkname))
        ]
        yield from ready or links
        given = {id(link) for link in ready or links}
        links = [link for link in links if id(link) not in given]


def extract_tree(tar_path: Path, workspace: Path) -> int:
    """tar.gz 를 워크스페이스에 안전하게 푼다. 멤버 수를 돌려준다."""
    if winapi.IS_WINDOWS:
        return _extract_on_windows(tar_path, workspace)
    if workspace.exists():
        fsops.rmtree(workspace)
    workspace.mkdir(parents=True)
    if not hasattr(tarfile, "data_filter"):  # pragma: no cover — 3.11.4 미만
        raise MaterializeError("workspace_failed", error="NoTarfileDataFilter")
    count = 0
    try:
        with tarfile.open(tar_path, "r:gz") as tf:
            for member in tf:
                count += 1
                try:
                    tf.extract(member, path=workspace, filter=data_filter)
                except KeyError as e:
                    raise LinkTargetMissingError(member) from e
    except MaterializeError:
        raise
    except (tarfile.FilterError, tarfile.TarError, EOFError, OSError) as e:
        fsops.rmtree(workspace, ignore_errors=True)
        raise _rejected(e) from e
    return count


def blob_path(blobs_dir: Path, key: str) -> Path:
    """blob 키 → 파일 경로. 키는 `<sha>` 또는 `<token>/<sha>`(token 범위) — 둘 다 `aa/` 로 분산."""
    prefix, _, sha = key.rpartition("/")
    base = blobs_dir / prefix if prefix else blobs_dir
    return base / sha[:2] / sha


def stale_blob_keys(blobs_dir: Path, keys: Iterable[str]) -> list[str]:
    """표에는 있는데 **파일이 없는** blob 키. 입력 순서를 지킨다.

    표와 디스크는 갈라질 수 있다 — 2026-09-13~14 사이 blob 파일이 통째로 사라졌는데 `blobs` 행
    6,579개가 남아, 협상(`have_blobs`)이 «있다» 고 답하는 바람에 세션이 그 파일을 안 올렸고
    자재화가 `blob_missing` 으로 죽었다(gate-fast 7회 연속). 그래서 «있다» 는 표가 아니라 파일로
    확인한다.
    """
    return [k for k in keys if not blob_path(blobs_dir, k).is_file()]


def _copy_blob(src: Path, dst: Path) -> None:
    """blob → 워크스페이스 파일. 복사다(하드링크 금지 — 잡이 파일을 고치면 blob 이 깨진다)."""
    shutil.copyfile(src, dst)


def _check_manifest_on_windows(manifest: Manifest, workspace: Path) -> None:
    """`extract_tree` 와 같은 검사를 목록에."""
    members = [tarfile.TarInfo(f.path) for f in manifest.files]
    for link in manifest.links:
        member = tarfile.TarInfo(link.path)
        member.type, member.linkname = tarfile.SYMTYPE, link.target
        members.append(member)
    try:
        _check_windows_tree(members, workspace)
    except tarfile.TarError as e:
        winfiles.remove_tree(workspace)
        raise _rejected(e) from e


def assemble_from_manifest(manifest_path: Path, blobs_dir: Path, workspace: Path) -> int:
    """`jobs/<id>/manifest.json` 과 blob 저장소로 워크스페이스를 만든다. 만든 항목 수.

    manifest 는 받을 때 검증했지만 여기서 한 번 더 한다(파일이 바뀌었을 수 있다). blob 이 없으면
    `blob_missing` — 보존 정리가 지웠거나 손상(--no-cache 재제출).
    """
    if workspace.exists():
        fsops.rmtree(workspace)
    workspace.mkdir(parents=True)
    try:
        import json

        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = validate_manifest(doc, max_bytes=1 << 62)
    except (OSError, ValueError, ManifestError) as e:
        fsops.rmtree(workspace, ignore_errors=True)
        raise MaterializeError(
            "workspace_failed", error=type(e).__name__, log=f"manifest unreadable: {e}"
        ) from e
    if winapi.IS_WINDOWS:
        _check_manifest_on_windows(manifest, workspace)
    prefix = doc.get("blob_prefix") or ""
    count = 0
    try:
        for op in assemble_plan(manifest):
            target = workspace / op.path
            if op.kind == "mkdir":
                target.mkdir(exist_ok=True)
            elif op.kind == "copy":
                key = prefix + (op.sha256 or "")
                src = blob_path(blobs_dir, key)
                if not src.is_file():
                    raise MaterializeError("blob_missing", sha=short_sha(op.sha256), key=key)
                _copy_blob(src, target)
                target.chmod(op.mode or 0o644)
            elif op.kind == "symlink":
                target.symlink_to(op.target or "")
            count += 1
    except MaterializeError:
        fsops.rmtree(workspace, ignore_errors=True)
        raise
    except OSError as e:
        fsops.rmtree(workspace, ignore_errors=True)
        raise MaterializeError(
            "workspace_failed", error=type(e).__name__, log=f"cannot assemble workspace: {e}"
        ) from e
    return count


def assemble_tar_from_manifest(manifest_path: Path, blobs_dir: Path, out_path: Path) -> int:
    """캐시 잡의 manifest + blob 으로 원격 워커에게 줄 tar.gz 를 만든다(M5b-2). 항목 수.

    `.part` 에 쓰고 마지막에 바꿔 넣는다 — 반쯤 만든 파일을 다른 요청이 읽지 않게. 디렉터리는
    파일 경로에서 자연히 생기므로 넣지 않는다(`extract_tree` 가 만든다).
    """
    import json

    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest = validate_manifest(doc, max_bytes=1 << 62)
    except (OSError, ValueError, ManifestError) as e:
        raise MaterializeError(
            "workspace_failed", error=type(e).__name__, log=f"manifest unreadable: {e}"
        ) from e
    prefix = doc.get("blob_prefix") or ""
    part = out_path.with_name(out_path.name + ".part")
    count = 0
    try:
        with tarfile.open(part, "w:gz") as tar:
            for op in assemble_plan(manifest):
                if op.kind == "copy":
                    key = prefix + (op.sha256 or "")
                    src = blob_path(blobs_dir, key)
                    if not src.is_file():
                        raise MaterializeError("blob_missing", sha=short_sha(op.sha256), key=key)
                    info = tar.gettarinfo(str(src), arcname=op.path)
                    info.mode = op.mode or 0o644
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    with src.open("rb") as fh:
                        tar.addfile(info, fh)
                elif op.kind == "symlink":
                    info = tarfile.TarInfo(op.path)
                    info.type = tarfile.SYMTYPE
                    info.linkname = op.target or ""
                    tar.addfile(info)
                else:
                    continue
                count += 1
        fsops.replace(part, out_path)
    except MaterializeError:
        fsops.unlink(part, missing_ok=True)
        raise
    except (OSError, tarfile.TarError) as e:
        fsops.unlink(part, missing_ok=True)
        raise MaterializeError(
            "workspace_failed", error=type(e).__name__, log=f"cannot assemble snapshot: {e}"
        ) from e
    return count


def prepare_git_ref(
    job: Job,
    workspace: Path,
    *,
    repo_name: str,
    repo_url: str,
    mirror: Path,
    timeout: float,
    log: Callable[[str], None],
    credential: Path | None = None,
) -> None:
    """미러를 원격과 맞추고 제출 때 확정한 sha 를 워크스페이스에 체크아웃한다.

    ref 가 그 사이 옮겨갔어도 **제출 시점의 sha** 를 돈다(재현성). 미러에 그 커밋이 없으면
    강제 push 로 사라진 것이니 실패로 남긴다. 오류 문구에는 URL·경로가 없다.
    """
    sha = job.source.sha
    ref = job.source.ref or ""
    if not sha or not is_full_sha(sha):
        raise MaterializeError("workspace_failed", error="NoCommitSha")
    if winapi.IS_WINDOWS:
        _clear_on_windows(workspace)
    elif workspace.exists():
        fsops.rmtree(workspace)
    log(f"[rcm] fetching {ref or short_sha(sha)} from {repo_name}")
    try:
        ensure_mirror(mirror, repo_url, timeout=timeout, log=log)
        if not (is_full_sha(ref) and has_commit(mirror, sha)):
            fetch_ref(
                mirror,
                repo_url,
                ref,
                timeout=timeout,
                log=log,
                want_sha=sha,
                credential=credential,
            )
        if not has_commit(mirror, sha):
            raise MaterializeError("commit_missing", sha=short_sha(sha))
        if winapi.IS_WINDOWS:
            _check_windows_commit(committed_names(mirror, sha, timeout=timeout, log=log))
        checkout(mirror, workspace, sha, timeout=timeout, log=log)
        # 만들지 못한 파일이 있어도(너무 긴 경로 · 권한이 없는 링크) git 은 0 으로 끝난다
        missing = missing_names(workspace, timeout=timeout) if winapi.IS_WINDOWS else []
        if missing:
            raise WindowsPathError(tarfile.TarInfo(missing[0]), "git could not create it")
    except WindowsPathError as e:
        winfiles.remove_tree(workspace)
        raise _rejected(e) from e
    except GitError as e:
        if winapi.IS_WINDOWS:
            winfiles.remove_tree(workspace)
        fsops.rmtree(workspace, ignore_errors=True)
        # git 의 stderr 에는 URL·자격 증명·경로가 들어간다 — 구조만 요약으로, 원문은 잡 로그로.
        raise MaterializeError(
            "git_failed", log=f"{e}\n{e.stderr}".strip(), **e.outcome_args()
        ) from e
    log(f"[rcm] checked out {short_sha(sha)}")
