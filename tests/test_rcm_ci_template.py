"""`rcm-ci.sh` 시험의 틀 레포(`template`)는 만든 뒤 바뀌지 않고 복사본은 그 폴더를 다시 안 읽는다.

2026-12-22: 빌드 머신의 `rcm/ci` 에서 `test_lc21_a_missing_tool_ends_75_and_names_it` 의
준비 단계(`ci`)가 `shutil.Error ... .git/objects/7d ... No such file or directory` 로 죽었다.
모듈 하나가 나눠 쓰는 틀의 `.git` 안 폴더 하나가 `copytree` 가 훑는 사이 없어졌다.

쓴 쪽은 찾지 못했다: `git maintenance run --auto --detach` 는 4ms 에 아무 일 없이 끝나고, 틀은
만든 뒤 8초 동안 한 번도 안 바뀌었고, 스크립트는 복사본에서만 git 을 읽는다. 그래서 쓴 쪽이
누구든 틀 폴더를 시험마다 다시 읽지 않게 했다 — 틀은 만든 직후 한 번 메모리로 담고, `ci` 는 그
바이트를 풀어 쓴다. 틀 폴더가 시험 사이에 바뀌어도 복사본은 온전하다.

아래 첫 시험은 고치기 전에 빨갛다(복사본에 `.git/objects` 가 없다). 둘째는 틀 폴더가 스크립트를 돌린
뒤에도 만든 그대로임을 잠그는 시험이다.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from test_rcm_ci_script import Checkout
from test_rcm_ci_script import ci as ci  # noqa: F401 — 픽스처
from test_rcm_ci_script import template as template  # noqa: F401 — 픽스처

pytestmark = pytest.mark.skipif(
    not Path("/bin/bash").exists() or shutil.which("git") is None, reason="needs /bin/bash and git"
)


def git_ok(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """`git()` 는 실패를 예외로 던진다 — 여기서는 실패한 글을 어서션 메시지로 본다."""
    env = {"PATH": os.environ["PATH"], "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(
        ["git", "-C", str(repo), *args], env=env, capture_output=True, text=True, check=False
    )


def walk(root: Path) -> list[str]:
    """폴더 아래 모든 것의 상대 경로(정렬) — `.git/objects` 의 느슨한 객체 폴더도 든다."""
    return sorted(str(p.relative_to(root)) for p in root.rglob("*"))


@pytest.fixture
def objects_moved_away(template):
    """틀을 만든 뒤 누가 `.git/objects` 를 치웠다. 끝나면 되돌린다(틀은 모듈이 나눠 쓴다)."""
    objects = template[0] / "repo/.git/objects"
    aside = template[0] / "repo/.git/objects.moved-away"
    objects.rename(aside)
    try:
        yield
    finally:
        aside.rename(objects)


def test_a_copy_is_whole_even_when_the_template_folder_changes_after_it_was_built(
    objects_moved_away, ci: Checkout
):
    # 틀 폴더가 바뀌어도 복사본은 틀을 만든 그대로여야 한다 — 복사 도중 바뀜이 시험을 못 죽인다
    proc = git_ok(ci.repo, "fsck", "--strict", "--no-dangling")
    assert proc.returncode == 0, proc.stderr
    assert git_ok(ci.repo, "cat-file", "-t", ci.sha).stdout.strip() == "commit"
    assert not (ci.repo / ".git/objects.moved-away").exists()


def test_the_template_folder_is_the_same_after_scripts_ran_against_copies(template, ci: Checkout):
    root = template[0]
    with tarfile.open(fileobj=io.BytesIO(template[3])) as tar:
        built = sorted(m.name.removeprefix("./") for m in tar.getmembers())
    built = [name for name in built if name not in ("", ".")]
    before = walk(root)
    assert before == built, "the template folder differs from what was packed when it was built"
    ci.say("docs")
    ci.run()
    ci.say("reuse")
    ci.run()
    assert walk(root) == before
