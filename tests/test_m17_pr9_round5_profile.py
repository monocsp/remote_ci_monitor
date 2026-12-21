"""M17 PR9b 검증 2라운드(P2-5) N2: `ProfileList` 의 프로필 경로는 `%SystemDrive%` ·
`%SystemRoot%` 만 시스템이 준 값으로 풀고, 다른 `%` 는 거부하며, 절대 경로여야 한다 — 사용자
환경 변수로 풀지 않는다."""

from __future__ import annotations

import pytest

from remote_ci_monitor import winapi

ROOT = r"C:\Windows"


def test_r3_n2_the_system_variables_are_expanded_from_the_system_not_the_environment(monkeypatch):
    monkeypatch.setenv("SystemDrive", "Z:")
    monkeypatch.setenv("SystemRoot", r"Z:\evil")
    got = winapi.expand_profile(r"%SystemDrive%\Users\me", ROOT)
    assert got == r"C:\Users\me"
    assert winapi.expand_profile(r"%SystemRoot%\ServiceProfiles\x", ROOT) == (
        r"C:\Windows\ServiceProfiles\x"
    )


@pytest.mark.parametrize(
    "value", [r"%USERPROFILE%\x", r"C:\Users\%USERNAME%", r"%OneDrive%\a", "50%"]
)
def test_r3_n2_any_other_percent_is_refused(value):
    with pytest.raises(OSError):
        winapi.expand_profile(value, ROOT)


@pytest.mark.parametrize("value", [r"Users\me", "me", r"\Users\me", "", "C:Users"])
def test_r3_n2_a_relative_path_is_refused(value):
    with pytest.raises(OSError):
        winapi.expand_profile(value, ROOT)


def test_r3_n2_an_absolute_path_without_percent_is_kept():
    assert winapi.expand_profile(r"D:\Users\me", ROOT) == r"D:\Users\me"
