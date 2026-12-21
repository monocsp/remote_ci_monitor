"""M17 PR9b 검증 2라운드(P2-5): `--apply-ssh-key` 의 키 요청은 `user_sid` 가 비어 있다.
승격된 쪽은 프로필을 확인된 토큰 · 기록한 SID 로 풀어야 한다(MED-R2-1). 진짜 setup 요청이 진짜
승격된 단계로 들어간다."""

# ruff: noqa: F811, F401

from __future__ import annotations

import pytest

from m17_pr7_support import ME
from remote_ci_monitor import elevated, setup
from test_m17_pr7_elevated import go, seed
from test_m17_pr7_setup import Win, home
from test_m17_pr9_elevated import KEY, World, pd, sec  # noqa: F401


class Strict(World):
    """진짜 `ProfileList` 처럼 SID 꼴이 아니면 읽지 못한다."""

    def __init__(self, base, **kw) -> None:
        super().__init__(**kw)
        self.base = base
        self.asked: list[str] = []

    def profile_dir(self, sid):
        self.asked.append(sid)
        if not sid.startswith("S-1-"):
            raise OSError("not a SID")
        return str(self.base)

    def fetch_main_key(self, spec, profile=None):
        self.order.append("fetch")
        return None  # 받지는 못해도 — 프로필을 푸는 길이 시험이다


def test_r3_med_r2_1_the_apply_ssh_key_request_resolves_the_profile_from_the_verified_token_wm167(
    home, tmp_path, pd, sec
):
    win = Win(tmp_path)
    cfg = tmp_path / "Users" / "me" / ".config" / "rcm" / "worker.toml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("x", encoding="utf-8")
    win.world.worker_config = lambda: cfg
    win.world.clear_admin_wanted = lambda: None
    args = setup.build_parser().parse_args(["--apply-ssh-key"])
    setup.run(args, win.world)
    (req,) = win.requests
    assert req.user_sid == ""  # 설치기가 아닌 setup 의 요청 — 계정은 승격된 쪽이 확인한다
    seed(pd, sec, {"worker_sid": ME})
    world = Strict(tmp_path / "Users" / "me")
    out = go(pd, world, req)
    assert world.asked and all(s.startswith("S-1-") for s in world.asked), world.asked
    assert not any("cannot find" in line for line in out.lines), out.lines
    assert "fetch" in world.order  # 설정이 요청한 계정의 프로필 안이라 키를 받으러 갔다
