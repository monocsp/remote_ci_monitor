"""감시기의 중계는 풀이 `linux` 인 잡에서도 그대로다 (M16 PR1 · LC1 LC2 LC3 LC5 LC8 LC10 LC35).

오너의 Linux 기기에서 도는 `rcm-ci` 잡은 GitHub 토큰이 없어 자기 상태를 못 올린다. 그 잡의
상태는 빌드 머신이 아니라 감시기(`rcm_ci_watch.py`)가 서버의 잡 문서를 읽어 올린다. 이 파일의
시험은 감시기가 풀 이름을 보지 않고 잡의 끝 상태만으로 일한다는 것을 잠근다. 그래서 PR1 은
감시기를 한 줄도 고치지 않고, 이 시험은 처음부터 초록이다(보존 시험). 감시기 시험대(가짜
GitHub · 가짜 rcm · 주입한 시계)는 `tests/test_ci_connect_watch.py` 의 것을 그대로 쓴다. 잡
문서는 Linux 워커가 낸 모양이다.

손으로 바꿔 빨갛게 되는지 본 자리(이 시험들이 아무것도 안 잡는 것이 아니라는 증거, 시험
틀에서 모듈 값만 바꿔 돌렸다):
- `rcm_ci_config.EX_TEMPFAIL` 를 76 으로 바꾸면 LC3 의 종료 75 칸이 빨개진다.
- `rcm_ci_watch.HOOK_GRACE_SECONDS` 를 150 으로 바꾸면 LC1 · LC3(여섯 칸 모두) · LC35 가
  빨개진다.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from ci_fakes import iso, submitted
from test_ci_connect_watch import (
    GH_TOKEN,
    S1,
    S2,
    S3,
    Rig,
    cfgmod,
    ours,
    repo_ci_toml,
    watchmod,
)
from test_ci_connect_watch import rig as rig  # noqa: F401 — 픽스처

ROOT = Path(__file__).resolve().parent.parent

#: Linux 워커가 낸 잡 문서에 붙는 칸 — 감시기는 이 칸들을 보지 않는다
LINUX = {"pool": "linux", "worker": "linux-01", "ran_on": {"worker": "linux-01", "lane": 1}}


def queue_one(rig: Rig, *, sha: str = S1, job: int = 12) -> None:
    """같은 저장소 PR 하나를 풀 `linux` 잡으로 낸다(레포 자신의 `.rcm/ci.toml` 로)."""
    rig.add_pr(7, sha, "feat/x", toml=repo_ci_toml())
    rig.exe.set(run={"stdout": submitted(job, sha)})
    rig.job(job, **ours(state="queued", reason=None, **LINUX))
    rig.run()


def end_job(rig: Rig, *, age: int = 121, job: int = 12, **doc) -> None:
    """잡이 `age` 초 전에 끝난 것으로 서버가 답하게 한다."""
    base = {
        "state": "succeeded", "exit_code": 0, "failed_step": None, "last_step": "secrets",
        "summary": "", "cancelled_by": None, "superseded_by": None, "reason": None,
    }  # fmt: skip
    rig.job(job, **ours(**{**base, **doc}, finished_at=iso(rig.clock.now - age), **LINUX))


def test_lc1_a_green_linux_job_is_relayed_as_success(rig: Rig):
    queue_one(rig)
    rig.clock.advance(60)
    rig.job(12, **ours(state="running", reason=None, **LINUX))
    rig.run()
    rig.clock.advance(600)
    end_job(
        rig, summary="ALL GREEN abc1234"
    )  # 잡 스크립트는 자기 상태를 올리지 못했다(토큰이 없다)
    rig.run()
    last = rig.posts(S1)[-1]
    assert last["state"] == "success" and last["context"] == "rcm/ci"
    assert last["description"] == "passed · #12 · ALL GREEN abc1234"
    assert len(last["description"]) <= 140
    # 올린 것은 감시기의 GitHub 토큰이고 그 계정(monocsp)이 만든 상태로 남는다
    assert rig.gh.statuses[S1][-1].creator == "monocsp"
    posts = rig.gh.calls("POST", f"/statuses/{S1}")
    assert posts[-1].headers["authorization"].endswith(GH_TOKEN)


def test_lc2_before_the_end_only_queued_and_running_are_posted(rig: Rig):
    queue_one(rig)
    rig.clock.advance(60)
    rig.job(12, **ours(state="running", reason=None, **LINUX))
    rig.run()
    rig.clock.advance(60)
    rig.run()
    posts = rig.posts(S1)
    assert [p["state"] for p in posts] == ["pending", "pending"]  # `success` 는 하나도 없다
    assert posts[0]["description"].startswith("queued · #12")
    assert posts[1]["description"] == "running · #12"


@pytest.mark.parametrize(
    ("case", "doc", "expected"),
    [
        (
            "succeeded",
            {"summary": "ALL GREEN abc1234"},
            ("success", "passed · #12 · ALL GREEN abc1234"),
        ),
        (
            "failed-1",
            {"state": "failed", "exit_code": 1, "failed_step": "pytest"},
            ("failure", "failed · #12 · pytest"),
        ),
        (
            "failed-75",
            {"state": "failed", "exit_code": 75, "failed_step": "tools"},
            ("error", "unavailable · #12 · infra at tools"),
        ),
        (
            "timed-out",
            {"state": "timed_out", "exit_code": None},
            ("error", "unavailable · #12 · timed out"),
        ),
        ("lost", {"state": "lost", "exit_code": None}, ("error", "unavailable · #12 · lost")),
        (
            "superseded",
            {
                "state": "cancelled",
                "exit_code": None,
                "cancelled_by": "superseded",
                "superseded_by": 13,
            },
            ("error", "superseded · #12 · by #13"),
        ),
    ],
)
def test_lc3_each_end_state_maps_to_one_status(rig: Rig, case, doc, expected):
    queue_one(rig)
    rig.clock.advance(600)
    end_job(rig, **doc)
    rig.run()
    last = rig.posts(S1)[-1]
    assert (last["state"], last["description"]) == expected
    # `success` 는 잡이 `succeeded` 로 끝났을 때만 나온다
    assert (last["state"] == "success") == (case == "succeeded")


def test_lc35_the_relay_waits_120_seconds_and_posts_once(rig: Rig):
    assert watchmod.HOOK_GRACE_SECONDS == 120
    queue_one(rig)
    rig.clock.advance(60)
    rig.job(12, **ours(state="running", reason=None, **LINUX))
    rig.run()
    rig.clock.advance(60)
    end_job(rig, age=0, summary="ALL GREEN abc1234")
    rig.run()
    rig.clock.advance(120)  # 끝난 지 120 초
    rig.run()
    assert [p["description"] for p in rig.posts(S1)][-1] == "running · #12"
    assert all(p["state"] == "pending" for p in rig.posts(S1))
    rig.clock.advance(1)  # 121 초 — 이 바퀴에 한 번
    rig.run()
    done = [p for p in rig.posts(S1) if p["state"] == "success"]
    assert [p["description"] for p in done] == ["passed · #12 · ALL GREEN abc1234"]
    count = len(rig.posts(S1))
    rig.clock.advance(60)
    rig.run()
    assert len(rig.posts(S1)) == count  # 그다음 바퀴는 더 올리지 않는다


def test_lc8_a_job_the_watcher_did_not_submit_is_never_relayed(rig: Rig):
    queue_one(rig)
    # 사람이 `rcm run rcm-ci --pool linux` 로 같은 sha 를 따로 냈고 이미 끝났다(감시기는 모르는 잡)
    rig.job(99, **ours(state="succeeded", exit_code=0, summary="ALL GREEN abc1234", **LINUX),
            finished_at=iso(rig.clock.now - 3600))  # fmt: skip
    for _ in range(4):
        rig.clock.advance(60)
        rig.run()
    assert not [p for p in rig.posts(S1) if "#99" in p["description"]]
    assert rig.rcm_http.calls("GET", "/jobs/99") == []


def test_lc10_foreign_heads_are_submitted_to_no_pool(rig: Rig):
    base = "monocsp/remote_ci_monitor"
    rig.add_pr(1, S1, "evil", head_repo="mallory/remote_ci_monitor", author="mallory",
               toml=repo_ci_toml())  # fmt: skip
    rig.add_pr(2, S2, "gone", head_repo=None, author="someone", toml=repo_ci_toml())
    rig.add_pr(3, S3, "dependabot/pip/x", author="dependabot[bot]", toml=repo_ci_toml())
    rig.exe.set(run={"stdout": submitted(1, S1)})
    rig.run()
    rig.clock.advance(60)
    rig.run()
    assert rig.exe.argvs("run") == []
    assert rig.gh.posted() == []
    # 가드의 진리표 — 같은 저장소의 사람이 연 PR 만 남의 것이 아니다
    assert cfgmod.is_fork(base, "mallory/remote_ci_monitor", "mallory")
    assert cfgmod.is_fork(base, None, "someone")
    assert cfgmod.is_fork(base, base, "dependabot[bot]")
    assert not cfgmod.is_fork(base, base, "monocsp")


#: 기준 커밋(`9f22958b`)의 `.rcm/ci.toml` 의 sha-256 — 이 마일스톤이 그 파일을 한 글자도 안 바꾼다.
#: 바뀌면 옛 설치본(`rcm_ci_config.py` 의 알려진 키 목록을 가진)이 `unknown key(s) in [rcm]` 로
#: 모든 PR 의 상태를 막는다
CI_TOML_SHA256 = "f963ee29dc0be28a04619979b534eda17a274ae92f1b92861028243c97d1f26b"
TOP_KEYS = ("version", "mode", "fallback", "rcm", "platforms")
RCM_KEYS = (
    "preset", "context", "priority", "push", "creators",
    "pickup_seconds", "queue_seconds", "run_seconds", "poll_seconds",
)  # fmt: skip


def test_lc5_the_repository_file_and_its_keys_are_the_base_commits(rig: Rig):
    raw = (ROOT / ".rcm" / "ci.toml").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == CI_TOML_SHA256
    cfg = cfgmod.parse(raw.decode("utf-8"), legs=None)  # 오류 없이 읽힌다
    assert (cfg.mode, cfg.fallback) == ("rcm", "none")
    assert cfgmod.TOP_KEYS == TOP_KEYS and cfgmod.RCM_KEYS == RCM_KEYS
    # 감시기는 풀을 정하지 않는다 — `rcm run` 에 `--pool` 이 없다(서버의 프리셋이 정한다)
    queue_one(rig)
    (argv,) = rig.exe.argvs("run")
    assert "--pool" not in argv and argv[:2] == ["run", "rcm-ci"]
