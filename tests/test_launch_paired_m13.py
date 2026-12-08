"""M13 PR2 — 짝지은 Rust 워커의 앞단 시험(RP25 ~ RP91 중 앞단 몫)."""

from __future__ import annotations

from remote_ci_monitor.client import redact_userinfo


def test_rp_redact_userinfo_hides_a_password_with_a_slash():
    # 비밀번호의 `/` 에서 끊기면 `pa/ss` 의 뒷부분이 로그에 남는다(Rust 는 마지막 `@` 까지 지운다)
    assert redact_userinfo("http://alice:pa/ss@h:8787") == "http://***@h:8787"
