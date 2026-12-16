"""M17 R3 — 와이어 골든의 Windows 줄 (`docs/m17-workplan.md` §4.10, F50 · WM74).

골든은 macOS 에서 녹화했다. Linux 워커가 다르게 보내는 자리는 `allowed.json` 의
`platform_values.linux` 가 이미 있고, R3 이 `win32` 줄을 더한다. 값은 Windows 의 Python 워커가
실제로 보내는 꼴이다(진짜 서버 앞의 녹화기로 읽었다). `host` 의 `os_release` 는 `"11"` 처럼
숫자만이거나 `"10.0.19045"` 처럼 점이 있고(`<digits>` 또는 `<str>`), `os_like` · `rosetta` ·
`container` · `package_manager` 는 `null` 이다. `host_sample` 은 `load` 와 `cpu` 가 `null` 이고
메모리의 `compressed_bytes` 도 `null` 이다. GPU 는 NVIDIA 가 있으면 값 넷(Linux 와 같다)이고 없으면
`gpu` 가 `null` 이고 이유가 붙는다.

이 시험은 어느 OS 에서나 돈다(파일을 읽고 줄을 바꿔 견줄 뿐이다). 진짜 Windows 워커를 진짜 서버
앞에서 견주는 것은 `tests/test_e2e_rcmw_win_m17.py` 다.
"""

from __future__ import annotations

import copy

import pytest

import worker_golden as wg

WIN_GPU = {
    "util_pct": "<int>",
    "mem_used_bytes": "<int>",
    "mem_total_bytes": "<int>",
    "source": "<str>",
}
NO_GPU = {"gpu": "<null>", "gpu_note": "<str>", "gpu_note_code": "<str>"}
#: 두 번째 표본부터 `GetSystemTimes` 의 차분이 있다(첫 표본은 `null`)
CPU = {"user": "<float>", "sys": "<float>", "idle": "<float>", "busy": "<float>"}


@pytest.fixture(scope="module")
def allowed():
    return wg.load_allowed()


@pytest.fixture(scope="module")
def success():
    return wg.read_golden("success")


def _windows(lines, *, host=None, memory=None, sample=None):
    """골든(macOS) 줄을 Windows 의 Python 워커가 보내는 꼴로 바꾼 사본. 인자는 덮을 값이다."""
    out = copy.deepcopy(lines)
    base_host = {
        "os_release": "<digits>",
        "os_like": "<null>",
        "rosetta": "<null>",
        "container": "<null>",
        "package_manager": "<null>",
    }
    for line in out:
        body = line.get("body")
        if not isinstance(body, dict):
            continue
        if "host" in body:
            body["host"].update(base_host | (host or {}))
        if "host_sample" in body:
            body["host_sample"]["memory"].update({"compressed_bytes": "<null>"} | (memory or {}))
            body["host_sample"].update(
                {"load": "<null>", "cpu": "<null>", "gpu": dict(WIN_GPU)} | (sample or {})
            )
    return out


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"host": {"os_release": "<str>"}},
        {"sample": NO_GPU},
        {"sample": {"cpu": CPU}},
        {"sample": NO_GPU | {"cpu": CPU}},
    ],
    ids=["nvidia", "dotted-os-release", "no-gpu", "second-sample", "second-sample-no-gpu"],
)
def test_wm74_a_windows_python_worker_matches_the_golden_recorded_on_macos(
    success, allowed, changes
):
    actual = _windows(success, **changes)
    assert wg.compare(success, actual, allowed, platform="win32") == []
    assert wg.compare(success, actual, allowed) != []  # macOS 의 대조는 그대로 엄격하다


@pytest.mark.parametrize(
    "changes",
    [
        {"host": {"rosetta": "<bool>"}},  # Windows 는 Rosetta 를 모른다고 보낸다
        {"host": {"container": "<bool>"}},
        {"host": {"package_manager": "<str>"}},
        {"host": {"os_like": "<str>"}},
        {"host": {"os_release": "<null>"}},  # 값이 없다는 것은 허용 꼴이 아니다(D1 이 고친 것)
        {"host": {"arch": "<null>"}},  # 표에 없는 칸은 골든과 그대로 견준다
        {"memory": {"compressed_bytes": "<int>"}},
        {"memory": {"used_bytes": "<null>"}},
        {"sample": {"load": "<list>"}},
        {"sample": {"cpu": {"user": "<float>"}}},
        {"sample": {"gpu": WIN_GPU | {"mem_total_bytes": "<null>"}}},
        {"sample": {"gpu_note": "<str>"}},  # GPU 값이 있으면 이유가 없다
        {"sample": NO_GPU | {"gpu_note_code": "<null>"}},  # GPU 가 없으면 이유가 있다
    ],
)
def test_wm74_another_form_from_a_windows_worker_is_still_a_difference(success, allowed, changes):
    actual = _windows(success, **changes)
    problems = wg.compare(success, actual, allowed, platform="win32")
    assert any("values not in the golden" in p for p in problems), problems


def test_wm74_a_windows_worker_that_sends_the_macos_forms_is_a_difference(success, allowed):
    assert wg.compare(success, success, allowed, platform="win32") != []


def test_wm74_the_win32_lines_name_the_same_places_the_linux_lines_do(allowed):
    # 같은 자리(`at`)를 다른 꼴로 허용한다 — 새 자리가 몰래 늘지 않는다. 호스트 · 표본 · 메모리다
    values = allowed["platform_values"]
    assert {e["at"] for e in values["win32"]} == {e["at"] for e in values["linux"]}
    for entry in values["win32"]:
        keys = [set(form) for form in entry["any_of"]]
        assert all(k == keys[0] for k in keys), entry["at"]  # 한 자리의 꼴은 같은 키 집합이다
    assert {e["at"] for e in values["linux"]} == {
        "body.host",
        "body.host_sample.memory",
        "body.host_sample",
    }
