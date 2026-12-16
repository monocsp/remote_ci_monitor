"""M15 PR2 RQ71: 릴리스 드라이버 템플릿(`release_driver.sh`)의 `--abort` 가 캐시의 두 잡을
`rcm cancel N --any-requester` 로 취소하고, 취소하지 못하면 캐시를 남기고 그 잡을 말하며 종료 3 으로
끝난다. 셸 템플릿을 `bash` 로 실제로 돌린다 — 문서를 읽지 않는다.

장치: 로컬 bare 저장소를 `origin` 으로 둔 git 폴더에 템플릿을 `scripts/rcm/` 으로 복사하고,
PATH 앞의 가짜 `gh`, `RELEASE_RCM` 의 가짜 rcm(받은 argv 를 적는다), 프로파일 · 프리셋
조각 파일로 돈다.
구현보다 먼저 썼다(test-first).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import remote_ci_monitor

TEMPLATES = (
    Path(remote_ci_monitor.__file__).resolve().parent
    / "skills"
    / "rcm-release-driver"
    / "templates"
)

FAKE_GH = "#!/bin/sh\necho '[]'\nexit 0\n"

# 가짜 rcm — `FAKE_MODE` 가 `cancel` 의 대답을 정한다(a~d, 명세 RQ71)
FAKE_RCM = r"""#!/usr/bin/env bash
echo "$*" >> "${FAKE_LOG}"
case "$1" in
  check) exit 0 ;;
  presets)
    echo '[{"name":"release-plan"},{"name":"release-upload"},{"name":"release-review"}]'
    exit 0 ;;
  cancel)
    jid="$2"; flagged=no
    case " $* " in *" --any-requester "*) flagged=yes ;; esac
    case "${FAKE_MODE}" in
      a) exit 0 ;;
      b) if [ "${jid}" = 21 ]; then
           echo "rcm: cancel: job #21 is not this session's (RCM_LABEL=a; submitted by b)" >&2
           exit 2
         fi
         exit 0 ;;
      c) if [ "${flagged}" = yes ]; then
           echo "rcm: error: unrecognized arguments: --any-requester" >&2
           exit 2
         fi
         exit 0 ;;
      d) if [ "${jid}" = 21 ]; then
           echo "rcm: cancel failed: job already finished (succeeded)" >&2
           exit 2
         fi
         exit 0 ;;
      e) if [ "${jid}" = 22 ]; then
           echo "noise before the last line" >&2
           echo "rcm: cancel: job #22 is not this session's (RCM_LABEL=a; submitted by b)" >&2
           exit 2
         fi
         exit 0 ;;
    esac ;;
esac
exit 0
"""


def git(cwd: Path, *argv: str) -> None:
    subprocess.run(["git", *argv], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def rig(tmp_path: Path):
    repo = tmp_path / "work"
    repo.mkdir()
    git(repo, "init", "-q")
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    scripts = repo / "scripts" / "rcm"
    scripts.mkdir(parents=True)
    for name in ("release_driver.sh", "release_check.py"):
        shutil.copy(TEMPLATES / name, scripts / name)
    profile = tmp_path / "profile.toml"
    profile.write_text(
        '[repos.app.release]\ndefault_branch = "main"\ntag = "prod/{version}-{build}"\n'
        '[repos.app.release.presets]\nplan = "release-plan"\nupload = "release-upload"\n'
        'review = "release-review"\n'
    )
    presets = tmp_path / "presets.toml"
    presets.write_text(
        "".join(
            f'[[presets]]\nname = "{n}"\nargv = ["bash", "x.sh"]\nrepo = "app"\n'
            for n in ("release-plan", "release-upload", "release-review")
        )
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("gh", FAKE_GH), ("rcm", FAKE_RCM)):
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod(0o755)
    cache = repo / ".git" / "release-driver" / "1.0.1.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps({"gate_job": "21", "qa_job": "22"}))
    log = tmp_path / "rcm-calls.log"

    def run(mode: str, argv: list[str]) -> tuple[int, str, str, list[str]]:
        env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "RELEASE_RCM": str(bin_dir / "rcm"),
            "RELEASE_PROFILE_FILE": str(profile),
            "RELEASE_PRESETS_FILE": str(presets),
            "RELEASE_GH_REPO": "org/app",
            "FAKE_LOG": str(log),
            "FAKE_MODE": mode,
        }
        env.pop("PYTHONPATH", None)
        res = subprocess.run(
            argv,
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        calls = log.read_text().splitlines() if log.exists() else []
        return res.returncode, res.stdout, res.stderr, [c for c in calls if c.startswith("cancel")]

    def abort(mode: str) -> tuple[int, str, str, list[str]]:
        argv = ["bash", str(scripts / "release_driver.sh"), "--build-name", "1.0.1", "--abort"]
        return run(mode, argv)

    def fail_red(mode: str) -> tuple[int, str, str, list[str]]:
        # 템플릿 끝의 `main` 호출 줄만 뺀 사본을 읽어 와서 실제 `fail_red` 를 S4 로 부른다
        text = (scripts / "release_driver.sh").read_text().splitlines()[:-1]
        (scripts / "driver_nomain.sh").write_text("\n".join(text) + "\n")
        script = (
            "source scripts/rcm/driver_nomain.sh --build-name 1.0.1; init; bind_build_name; "
            'HEAD_SHA=abc123; QA_JID=22; fail_red S4 21 "gate red"'
        )
        return run(mode, ["bash", "-c", script])

    abort.cache = cache  # type: ignore[attr-defined]
    abort.fail_red = fail_red  # type: ignore[attr-defined]
    return abort


@pytest.mark.parametrize("case", ["a", "b", "c", "d"])
def test_rq71_abort_cancels_both_cached_jobs_and_keeps_the_cache_when_one_fails(rig, case):
    """(a) 둘 다 0 · (b) #21 은 2(주인 아님) · (c) 옛 rcm(플래그를 모름) · (d) #21 은 이미 끝남."""
    cache: Path = rig.cache
    rc, out, err, calls = rig(case)
    if case == "a":
        assert rc == 0, out + err
        assert calls == ["cancel 21 --any-requester", "cancel 22 --any-requester"], calls
        assert "aborted" in out and not cache.exists()
    if case == "b":
        assert rc == 3, out + err
        assert "could not cancel" in err and "#21" in err, err
        # 명세 §4.2: `cancel #<N> failed (exit <code>): <rcm 의 stderr 마지막 줄>`
        want = "cancel #21 failed (exit 2): rcm: cancel: job #21 is not this session's"
        assert want in err, err
        assert "aborted" not in out
        assert "cancel 21 --any-requester" in calls and "cancel 22 --any-requester" in calls, calls
        assert cache.exists() and str(json.loads(cache.read_text())["gate_job"]) == "21"
    if case == "c":
        assert rc == 0, out + err
        assert calls == [
            "cancel 21 --any-requester",
            "cancel 21",
            "cancel 22 --any-requester",
            "cancel 22",
        ], calls
        assert "aborted" in out and not cache.exists()
    if case == "d":
        # 이미 끝난 잡(#21)은 취소된 것으로 친다 — 플래그 있는 호출 하나로 끝나고 다시 부르지 않는다
        assert calls == ["cancel 21 --any-requester", "cancel 22 --any-requester"], calls
        assert rc == 0, out + err
        assert "aborted" in out and not cache.exists()


def test_rq71_fail_red_says_to_cancel_the_qa_job_by_hand_when_the_cancel_fails(rig):
    """gate(S4)가 빨강이고 qa 잡 #22 의 취소가 실패하면: 두 줄을 남기고 종료 1(§4.2)."""
    rc, out, err, calls = rig.fail_red("e")
    assert rc == 1, out + err
    assert calls == ["cancel 22 --any-requester"], calls
    assert "unbound" not in err and "red — gate red" in out, (
        out + err
    )  # fail_red 자기 끝(exit 1)까지 갔다
    # 취소 실패 줄은 stderr 에 — 마지막 줄만 싣는다
    assert "cancel #22 failed (exit 2): rcm: cancel: job #22 is not this session's" in err, err
    assert "noise before the last line" not in err, err
    assert "could not cancel qa job #22 — cancel it by hand: rcm cancel 22 --any-requester" in out
    assert "cancelled qa job" not in out, out


def test_rq71_fail_red_reports_cancelled_when_the_cancel_works(rig):
    rc, out, err, calls = rig.fail_red("a")
    assert rc == 1, out + err
    assert "cancelled qa job #22" in out and "could not cancel" not in out + err, out + err
