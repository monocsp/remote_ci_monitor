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

FAKE_GH = "#!/bin/sh\nexit 0\n"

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

    def abort(mode: str) -> tuple[int, str, str, list[str]]:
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
            ["bash", str(scripts / "release_driver.sh"), "--build-name", "1.0.1", "--abort"],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        calls = log.read_text().splitlines() if log.exists() else []
        return res.returncode, res.stdout, res.stderr, [c for c in calls if c.startswith("cancel")]

    abort.cache = cache  # type: ignore[attr-defined]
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
