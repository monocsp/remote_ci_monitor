"""git_ref 소스 모드의 I/O — ls-remote 로 sha 확정 · 로컬 미러 fetch · 워크스페이스 체크아웃.

- 모든 호출은 argv 배열, 셸 없음, 인자 앞에 `--`(sha 는 40 hex 로 검증돼 예외).
- `GIT_TERMINAL_PROMPT=0` 으로 자격 프롬프트에 걸려 멈추지 않는다. 자격은 빌드 머신의
  ssh 키·credential helper 가 준다(서버 프로세스의 HOME · SSH_AUTH_SOCK 을 넘긴다).
- 저장소에 `token_file` 이 있으면 그 저장소의 호출만 **그 파일**로 자격을 받는다. 앞선 헬퍼
  (전역 `gh auth git-credential` · osxkeychain)를 비우고 파일을 읽는 헬퍼 하나만 남긴다 — 머신
  전체에 하나뿐인 gh 활성 계정이 바뀌어도 이 저장소는 끊기지 않는다(2026-10-14 사고). 토큰 값은
  rcm 이 읽지 않는다: env·argv 에는 경로만 실리고 값은 git 이 헬퍼를 부를 때 파일에서 나온다.
- `GitError` 메시지는 잡 summary 에 실리므로 URL·경로·stderr 를 담지 않는다. 전체 stderr 는
  `log` 콜백(잡 로그 — 토큰이 있어야 본다)으로만 나간다.
- 같은 미러를 두 레인이 동시에 fetch 하면 ref 락 충돌이 나므로 프로세스 안에서 미러별로 직렬화한다.
"""

from __future__ import annotations

import contextlib
import errno
import os
import shlex
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from remote_ci_monitor import runner, winapi, winproc
from remote_ci_monitor.core import winrules
from remote_ci_monitor.core.gitref import is_full_sha, pick_sha, short_sha

LogFn = Callable[[str], None]
RunFn = Callable[..., "subprocess.CompletedProcess[str]"]
STDERR_TAIL_LINES = 20
_PASSTHROUGH_ENV = ("PATH", "HOME", "SSH_AUTH_SOCK", "GIT_SSH_COMMAND", "XDG_CONFIG_HOME", "TMPDIR")
#: Windows 의 clone 에만 주는 설정(결정 460 · 462). Git for Windows 는 설치할 때 전역으로 줄 끝을
#: CRLF 로 바꾸고 심링크를 글 파일로 두게 한다 — 그대로면 커밋과 다른 트리에서 명령이 돈다. 새 clone
#: 의 설정 파일에 적히므로 뒤의 checkout 과 잡이 부르는 git 도 따른다.
_WINDOWS_CLONE = ("-c", "core.autocrlf=false", "-c", "core.symlinks=true")
#: Windows 에서 한 번에 기다리는 시간(초). 기다리는 동안은 Ctrl-C 를 받지 못해 나눠 기다린다
_WINDOWS_WAIT_SECONDS = 0.2
_mirror_locks: dict[str, threading.Lock] = {}
_mirror_locks_guard = threading.Lock()


class GitError(Exception):
    """git 호출 실패.

    `kind`·`op`·`code`·`seconds` 는 잡 요약(`outcome.git_failed`)이 쓰는 **구조**다. 문구를
    파싱해서 다시 만들지 않는 이유: 요약은 토큰 없이 읽히는 문서에 실리는데 메시지에 URL·경로가
    섞이는 날 아무도 그 자리를 다시 안 본다. 원문(`stderr` 포함)은 잡 로그에만 간다.
    """

    def __init__(
        self,
        message: str,
        stderr: str = "",
        *,
        kind: str = "exit",
        op: str = "",
        code: int | None = None,
        seconds: int | None = None,
        error: str = "",
    ):
        super().__init__(message)
        self.stderr = stderr
        self.kind = kind
        self.op = op
        self.code = code
        self.seconds = seconds
        self.error = error

    def outcome_args(self) -> dict[str, Any]:
        """`outcome.summary("git_failed", **…)` 에 그대로 넣을 인자."""
        args: dict[str, Any] = {"kind": self.kind}
        if self.op:
            args["op"] = self.op
        if self.code is not None:
            args["code"] = self.code
        if self.seconds is not None:
            args["seconds"] = self.seconds
        if self.error:
            args["error"] = self.error
        return args


class GitTimeout(GitError):
    """상한을 넘겼다. 서버는 이걸로 504 를, fetch 루프는 재시도 중단을 판단한다."""


def _fmt_seconds(seconds: float) -> str:
    s = int(seconds)
    if s >= 3600 and s % 3600 == 0:
        return f"{s // 3600}h"
    if s >= 60 and s % 60 == 0:
        return f"{s // 60}m"
    return f"{s}s"


def _credential_helper(token_file: Path) -> str:
    """토큰 파일을 읽어 git 자격 프로토콜로 내주는 헬퍼. `get` 외(store·erase)엔 아무것도 안 한다.

    `$(cat …)` 이 끝 줄바꿈을 지워 파일이 줄바꿈으로 끝나든 아니든 같다. 경로는 셸 인용한다.
    """
    path = shlex.quote(str(token_file))
    return (
        '!f() { test "$1" = get || exit 0; echo username=x-access-token; '
        f'printf "password=%s\\n" "$(cat {path})"; }}; f'
    )


def git_env(
    base: Mapping[str, str] | None = None, *, credential: Path | None = None
) -> dict[str, str]:
    """git 자식 프로세스 env. 프롬프트 금지 · 영어 메시지 · 자격 관련 변수만 통과.

    `credential`(저장소 토큰 파일)이 있으면 명령줄 수준 설정(`GIT_CONFIG_*`, git 2.31+)으로
    헬퍼 목록을 **비운 뒤** 그 파일을 읽는 헬퍼 하나만 둔다. 명령줄 수준은 시스템·전역 설정보다
    뒤에 읽혀서, 빈 값이 전역의 `credential.https://github.com.helper` 까지 지운다.
    """
    src = os.environ if base is None else base
    env = {k: src[k] for k in _PASSTHROUGH_ENV if k in src}
    if winapi.IS_WINDOWS:  # 이름의 대소문자가 다를 수 있고, 없으면 소켓을 못 여는 이름이 있다(M4)
        passed = ((k, winrules.env_get(src, k)) for k in _PASSTHROUGH_ENV)
        env = {**winrules.base_env(src), **{k: v for k, v in passed if v is not None}}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    if credential is not None:
        env["GIT_CONFIG_COUNT"] = "2"
        env["GIT_CONFIG_KEY_0"] = "credential.helper"
        env["GIT_CONFIG_VALUE_0"] = ""
        env["GIT_CONFIG_KEY_1"] = "credential.helper"
        env["GIT_CONFIG_VALUE_1"] = _credential_helper(credential)
    return env


def git_command(env: Mapping[str, str]) -> str:
    """Windows 에서 띄울 git 의 절대 경로 — `env` 의 PATH 폴더에서만 찾는다(결정 458).

    이름만 주면 Windows 는 현재 폴더를 PATH 보다 먼저 본다. 거기 든 `git.exe` 가 돌면 안 된다.
    `.cmd` 는 인자를 셸이 다시 읽으므로 찾지 않는다."""
    path = winrules.env_get(env, "PATH") or ""
    for candidate in winrules.tool_candidates("git", path, ".com;.exe"):
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError(errno.ENOENT, "git is not on PATH")


def git_blocked(env: Mapping[str, str]) -> bool:
    """`env` 의 PATH 가 부를 git 이 CLT 없는 Mac 의 `/usr/bin/git` shim 인가 — 실행하면 설치
    대화상자가 뜬다. 헤드리스 서비스에서는 git_ref 잡마다 그 창이 다시 뜬다. 판별은
    `runner.find_tool` 의 shim 규칙 하나다(M5t-a 결정 246, P6 GAP R2). PATH 에 git 이 아예 없는
    것은 여기서 보지 않는다 — 실행이 FileNotFoundError 로 알려 준다."""
    if winapi.IS_WINDOWS:
        return False  # CLT shim 은 Mac 에만 있다
    path = env.get("PATH", "")
    return shutil.which("git", path=path) is not None and runner.find_tool("git", path) is None


def _mirror_lock(mirror: Path) -> threading.Lock:
    # 키는 미러가 생기기 전후로 같아야 한다 — `resolve()` 는 생긴 뒤에만 심볼릭 링크
    # (/var → /private/var)를 풀어 다른 키를 주므로 존재 여부와 무관한 절대 경로를 쓴다
    key = os.path.abspath(mirror)
    with _mirror_locks_guard:
        lock = _mirror_locks.get(key)
        if lock is None:
            lock = _mirror_locks[key] = threading.Lock()
        return lock


def _run_process(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    """`subprocess.run` 과 같되, 타임아웃이면 프로세스 **그룹**을 죽인다.

    `subprocess.run` 은 직접 자식(git)만 죽여서 ssh · credential helper · fetch-pack 같은
    손자가 멈춘 원격을 붙들고 남는다. `start_new_session` 으로 git 이 세션 리더이므로 그
    pid 의 그룹을 SIGKILL 한다(세션을 안 만든 호출은 우리 그룹일 수 있어 자식만 죽인다).

    Ctrl-C(KeyboardInterrupt)와 다른 BaseException 도 같다. 자기 세션의 git 은 터미널의 SIGINT
    를 받지 않고, `Popen.__exit__` 는 KeyboardInterrupt 면 0.25초만 기다리고 두고 간다 — 그룹을
    거둔 뒤 다시 던진다(batch 10 재확인 Ctrl-C 자식).
    """
    timeout = kwargs.pop("timeout", None)
    if kwargs.pop("capture_output", False):
        kwargs["stdout"] = kwargs["stderr"] = subprocess.PIPE
    if winapi.IS_WINDOWS:
        return _run_in_tree(argv, timeout, **kwargs)
    own_group = bool(kwargs.get("start_new_session")) and hasattr(os, "killpg")
    with subprocess.Popen(argv, **kwargs) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except BaseException:
            try:
                if own_group:
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except (ProcessLookupError, PermissionError):
                proc.kill()
            proc.wait()
            raise
    return subprocess.CompletedProcess(argv, proc.returncode, out, err)


def _run_in_tree(
    argv: list[str],
    timeout: float | None,
    *,
    clock: Callable[[], float] = time.monotonic,
    **kwargs: Any,
) -> subprocess.CompletedProcess[str]:
    """`_run_process` 의 Windows 가지. git 을 Job Object 안에서 띄우고, 시한 · Ctrl-C · 그 밖의
    예외면 ssh 와 자격 헬퍼까지 트리째 끝낸 뒤 같은 예외를 다시 던진다(§4.5, F33)."""
    if argv[0] == "git":
        argv = [git_command(kwargs.get("env") or os.environ), *argv[1:]]
    tree = winproc.spawn(argv, **kwargs)
    try:
        deadline = None if timeout is None else clock() + timeout
        while True:
            try:
                out, err = tree.proc.communicate(timeout=_WINDOWS_WAIT_SECONDS)
                break
            except subprocess.TimeoutExpired:
                if deadline is not None and clock() >= deadline:
                    raise subprocess.TimeoutExpired(argv, timeout or 0) from None
    except BaseException:  # mutcheck: win-git-interrupt-leaves-tree
        if not tree.terminate():  # mutcheck: win-git-timeout-kills-git-only
            tree.close()  # 커널이 끝낸다
        with contextlib.suppress(subprocess.TimeoutExpired, OSError, ValueError):
            tree.proc.communicate(timeout=winproc.DISCARD_SECONDS)  # 파이프를 비우고 거둔다
        raise
    finally:
        tree.close()
    return subprocess.CompletedProcess(argv, tree.proc.returncode, out, err)


def _run_git(
    argv: list[str],
    *,
    what: str,
    timeout: float,
    run: RunFn = _run_process,
    cwd: Path | None = None,
    log: LogFn | None = None,
    credential: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    if credential is not None and not os.access(credential, os.R_OK):
        # 못 읽는 파일로 git 을 부르면 「could not read Username」 만 남는다 — 무엇이 빠졌는지
        # 먼저 말한다. 문구에 경로는 안 싣는다(잡 요약은 토큰 없이 읽힌다). 경로는 로그로만.
        if log is not None:
            log(f"[git] credential file is not readable: {credential}")
        raise GitError(
            "the credential file for this repository is not readable",
            kind="no_credential",
            op=what,
        )
    env = git_env(credential=credential)
    if git_blocked(env):
        raise GitError(
            "git is not installed on the build machine (needs Command Line Tools)",
            kind="no_git",
            op=what,
        )
    kwargs: dict[str, Any] = {
        "cwd": str(cwd) if cwd is not None else None,
        "env": env,
        "stdin": subprocess.DEVNULL,
        "capture_output": True,
        "text": True,
        "errors": "replace",  # mutcheck: gitops-run-git-decode-strict
        "timeout": timeout,
        "start_new_session": True,
    }
    if winapi.IS_WINDOWS:  # 기본 인코딩이 UTF-8 이 아니다(M1)
        kwargs.update(encoding="utf-8", errors="replace")
    try:
        proc = run(["git", *argv], **kwargs)
    except subprocess.TimeoutExpired as e:
        raise GitTimeout(
            f"{what} timed out after {_fmt_seconds(timeout)}",
            kind="timeout",
            op=what,
            seconds=int(timeout),
        ) from e
    except FileNotFoundError as e:
        raise GitError("git is not installed on the build machine", kind="no_git", op=what) from e
    except OSError as e:
        raise GitError(
            f"{what} could not start git: {type(e).__name__}",
            kind="spawn",
            op=what,
            error=type(e).__name__,
        ) from e
    stderr = getattr(proc, "stderr", "") or ""
    if log is not None and stderr.strip():
        for line in stderr.strip().splitlines()[-STDERR_TAIL_LINES:]:
            log(f"[git] {line}")
    if proc.returncode != 0:
        # 「잡 로그를 보라」는 stderr 가 실제로 그리로 갔을 때만 — 제출 시점(ls-remote)엔 잡이 없다
        where = " — see the job log" if log is not None else ""
        raise GitError(
            f"{what} failed (exit {proc.returncode}){where}",
            stderr,
            kind="exit",
            op=what,
            code=proc.returncode,
        )
    return proc


def resolve_ref(
    url: str,
    ref: str,
    *,
    timeout: float,
    run: RunFn = subprocess.run,
    credential: Path | None = None,
) -> str:
    """원격에서 ref 가 가리키는 커밋 sha. 40 hex 는 원격을 부르지 않고 그대로."""
    if is_full_sha(ref):
        return ref.lower()
    # 패턴을 주면 ls-remote 가 annotated 태그의 peeled 줄(`^{}`)을 안 찍는다 — 두 번째 패턴으로 요청
    proc = _run_git(
        ["ls-remote", "--", url, ref, f"{ref}^{{}}"],
        what="git ls-remote",
        timeout=timeout,
        run=run,
        credential=credential,
    )
    sha = pick_sha(proc.stdout or "", ref)
    if sha is None:
        raise GitError(f"ref '{ref}' not found in the remote")
    return sha


def ensure_mirror(mirror: Path, url: str, *, timeout: float, log: LogFn | None = None) -> None:
    """미러(bare)가 없으면 만든다. 있으면 그대로. 자동 gc 는 끈다(공유 객체를 지우지 않게).

    두 레인이 같은 레포의 첫 잡을 동시에 받으면 `git init` 이 겹치므로 fetch 와 같은 락 아래서 한다.
    """
    with _mirror_lock(mirror):
        if (mirror / "HEAD").is_file():
            return
        mirror.parent.mkdir(parents=True, exist_ok=True)
        _run_git(
            ["init", "--bare", "-q", "--", str(mirror)],
            what="git init",
            timeout=timeout,
            log=log,
        )
        _run_git(
            ["--git-dir", str(mirror), "config", "gc.auto", "0"],
            what="git config",
            timeout=timeout,
            log=log,
        )


_FULL_REFSPECS = ("+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*")


def _fetch(
    mirror: Path,
    url: str,
    refspecs: tuple[str, ...],
    *,
    prune: bool,
    timeout,
    log,
    credential: Path | None = None,
):
    # `-q` 없이: 어떤 ref 가 어떻게 움직였는지(forced update 포함)가 잡 로그에 남아야 한다
    argv = ["--git-dir", str(mirror), "fetch", "--no-recurse-submodules"]
    if prune:
        argv.append("--prune")
    else:
        argv.append("--no-tags")
    _run_git(
        [*argv, "--", url, *refspecs],
        what="git fetch",
        timeout=timeout,
        log=log,
        credential=credential,
    )


def _targeted_refspecs(ref: str) -> list[tuple[str, ...]]:
    """ref 하나만 받는 refspec 후보. 완전한 refname 이면 그것, 아니면 heads → tags 순."""
    if ref.startswith("refs/"):
        return [(f"+{ref}:{ref}",)]
    return [(f"+refs/heads/{ref}:refs/heads/{ref}",), (f"+refs/tags/{ref}:refs/tags/{ref}",)]


def fetch_ref(
    mirror: Path,
    url: str,
    ref: str,
    *,
    timeout: float,
    log: LogFn | None = None,
    want_sha: str | None = None,
    credential: Path | None = None,
) -> None:
    """ref 하나만 먼저 받고, 그것으로 `want_sha` 가 안 오면 미러 전체(heads · tags)를 맞춘다.

    대형 레포에서 매 잡 전체 fetch 를 피하려는 것. 40 hex ref 나 후보 refspec 이 전부 실패한
    경우는 전체 fetch 로 떨어진다. 같은 미러는 프로세스 안에서 직렬화한다.
    """
    with _mirror_lock(mirror):
        if not is_full_sha(ref):
            for refspecs in _targeted_refspecs(ref):
                try:
                    # 후보가 원격에 없을 때의 「couldn't find remote ref」 는 정상 — 로그 생략
                    _fetch(
                        mirror,
                        url,
                        refspecs,
                        prune=False,
                        timeout=timeout,
                        log=None,
                        credential=credential,
                    )
                except GitTimeout:
                    raise  # 멈춘 원격을 후보마다 다시 기다리지 않는다
                except GitError:
                    continue
                if log is not None:
                    log(f"[rcm] fetched {refspecs[0].split(':')[0].lstrip('+')}")
                if want_sha is None or has_commit(mirror, want_sha):
                    return
        _fetch(
            mirror, url, _FULL_REFSPECS, prune=True, timeout=timeout, log=log, credential=credential
        )


def fetch_all(
    mirror: Path,
    url: str,
    *,
    timeout: float,
    log: LogFn | None = None,
    credential: Path | None = None,
) -> None:
    """미러 전체(heads · tags)를 원격에 맞춘다(`--prune`). 스토어 탭의 「fetch」 버튼이 쓴다 —
    잡의 `fetch_ref` 와 같은 락 아래라 레인과 겹쳐도 ref 락 충돌이 없다."""
    with _mirror_lock(mirror):
        _fetch(
            mirror, url, _FULL_REFSPECS, prune=True, timeout=timeout, log=log, credential=credential
        )


def _git_query(mirror: Path, argv: list[str], *, timeout: float = 30) -> str | None:
    """미러 안 읽기 전용 질의. 실패(없는 ref · 미러 없음 · git 없음)는 None — 문구는 안 만든다."""
    if not (mirror / "HEAD").is_file() or git_blocked(git_env()):
        return None
    try:
        proc = subprocess.run(
            ["git", "--git-dir", str(mirror), *argv],
            env=git_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",  # mutcheck: gitops-query-decode-strict
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def ref_sha(mirror: Path, branch: str) -> str | None:
    """미러의 `refs/heads/<branch>` 가 가리키는 커밋. 없으면 None. 원격을 부르지 않는다."""
    if not branch or branch.startswith("-"):
        return None
    out = _git_query(mirror, ["rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}"])
    return out.lower() if out and is_full_sha(out) else None


def is_ancestor(mirror: Path, ancestor: str, descendant: str) -> bool | None:
    """`git merge-base --is-ancestor <a> <b>` — 둘 다 40 hex 여야 한다. 답을 못 내면 None."""
    if not (is_full_sha(ancestor) and is_full_sha(descendant)):
        return None
    if not (mirror / "HEAD").is_file() or git_blocked(git_env()):
        return None
    try:
        proc = subprocess.run(
            ["git", "--git-dir", str(mirror), "merge-base", "--is-ancestor", ancestor, descendant],
            env=git_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode == 0:
        return True
    return False if proc.returncode == 1 else None


def branch_log(mirror: Path, branch: str, limit: int = 5) -> list[dict[str, Any]]:
    """미러의 `refs/heads/<branch>` 최근 커밋 `limit` 개 — `{sha, subject, author, at}`. 미러가
    없거나 브랜치가 없으면 빈 목록. 원격을 부르지 않는다."""
    if not branch or branch.startswith("-") or limit <= 0:
        return []
    out = _git_query(
        mirror,
        ["log", f"-{int(limit)}", "--format=%H%x1f%s%x1f%an%x1f%cI", f"refs/heads/{branch}", "--"],
    )
    rows: list[dict[str, Any]] = []
    for line in (out or "").splitlines():
        parts = line.split("\x1f")
        if len(parts) == 4 and is_full_sha(parts[0]):
            rows.append(
                {"sha": parts[0].lower(), "subject": parts[1], "author": parts[2], "at": parts[3]}
            )
    return rows


def tags_matching(mirror: Path, prefix: str, limit: int = 5) -> list[dict[str, Any]]:
    """미러의 태그 중 이름이 `prefix` 로 시작하는 것, 새것부터 `limit` 개 — `{name, at}`."""
    if limit <= 0 or prefix.startswith("-"):
        return []
    out = _git_query(
        mirror,
        [
            "for-each-ref",
            "--sort=-creatordate",
            f"--count={int(limit)}",
            "--format=%(refname:short)%1f%(creatordate:iso-strict)",
            f"refs/tags/{prefix}*" if prefix else "refs/tags/",
        ],
    )
    rows: list[dict[str, Any]] = []
    for line in (out or "").splitlines():
        name, _, at = line.partition("\x1f")
        if name:
            rows.append({"name": name, "at": at or None})
    return rows


def has_commit(mirror: Path, sha: str) -> bool:
    """미러에 그 커밋이 있는가. sha 는 40 hex 여야 한다."""
    if not is_full_sha(sha) or not (mirror / "HEAD").is_file() or git_blocked(git_env()):
        return False
    if winapi.IS_WINDOWS:
        ask = ["--git-dir", str(mirror), "cat-file", "-e", f"{sha.lower()}^{{commit}}"]
        try:
            _run_git(ask, what="git cat-file", timeout=30)
        except GitError:
            return False
        return True
    try:
        subprocess.run(
            ["git", "--git-dir", str(mirror), "cat-file", "-e", f"{sha.lower()}^{{commit}}"],
            env=git_env(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
            check=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return False
    return True


def committed_names(
    mirror: Path, sha: str, *, timeout: float, log: LogFn | None = None
) -> list[str]:
    """그 커밋의 파일 · 링크 · 서브모듈의 경로 모두. UTF-8 이 아닌 글자는 U+FFFD 가 된다."""
    argv = ["--git-dir", ".", "ls-tree", "-r", "-z", "--name-only", sha.lower()]
    return _names(_run_git(argv, what="git ls-tree", timeout=timeout, cwd=mirror, log=log))


def missing_names(workspace: Path, *, timeout: float, log: LogFn | None = None) -> list[str]:
    """체크아웃이 만들었어야 하는데 폴더에 없는 경로."""
    argv = ["ls-files", "--deleted", "-z"]
    return _names(_run_git(argv, what="git ls-files", timeout=timeout, cwd=workspace, log=log))


def _names(done: subprocess.CompletedProcess[str]) -> list[str]:
    return [name for name in done.stdout.split("\0") if name]


def checkout(
    mirror: Path, workspace: Path, sha: str, *, timeout: float, log: LogFn | None = None
) -> None:
    """미러에서 로컬 clone(객체는 하드링크 — 미러가 gc 해도 워크스페이스는 안 깨진다)을
    만들고 sha 를 detached 로 체크아웃한다. `.git` 이 남아 `git describe` 가 된다."""
    if not is_full_sha(sha):
        raise GitError("checkout needs a full commit sha")
    if not has_commit(mirror, sha):
        raise GitError(f"commit {short_sha(sha)} is not in the mirror")
    workspace.parent.mkdir(parents=True, exist_ok=True)
    config = _WINDOWS_CLONE if winapi.IS_WINDOWS else ()
    _run_git(
        ["clone", "-q", "--no-checkout", *config, "--", str(mirror), str(workspace)],
        what="git clone",
        timeout=timeout,
        log=log,
    )
    _run_git(
        ["checkout", "-q", "--detach", sha.lower()],
        what="git checkout",
        timeout=timeout,
        cwd=workspace,
        log=log,
    )
