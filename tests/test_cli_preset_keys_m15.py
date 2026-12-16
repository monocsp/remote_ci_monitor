"""M15 PR3(§4.3 · 결정 734): `rcm presets --keys`.

이 rcm 이 받는 설정 키를 JSON 문서 하나로 찍는다. 서버 판과 다르거나 개발 설치
(editable · source)면 종료 2 로 거절하고, `--json` 과는 배타다.

행: RQ12 · RQ13 · RQ14 · RQ45. (RQ40 은 `test_docs_keys_m15.py`,
RQ15 · RQ16 · RQ69 · RQ70 은 `test_skills_refresh_m15.py`.)

기준 커밋에서 이미 초록인 행(비회귀·설계상 초록): RQ14 의 셋. 이 행들을 지키는 것은
구현이 `cmd_presets` 의 기존 코드를 바이트 하나 바꾸지 않는다는 점이고, 손 변이로
물리는지 보였다(`tests-red.md`). 시험은 구현보다 먼저 썼다(test-first).

모두 프로세스 안에서 `main(argv)` 를 부른다. 대역 서버는 `FakeRcm`.
`follow.install_kind` 는 바꿔 끼운다(시험 프로세스는 editable 설치라서).
HOME · RCM_* 는 고정 장치가 비워 운영 설정에 닿지 않는다.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from fake_rcm_http import FakeRcm
from remote_ci_monitor import __version__, config, follow
from remote_ci_monitor.cli import main
from remote_ci_monitor.core import model

TOKEN = "t" * 16


def run(capsys, argv: list[str]) -> tuple[int, str, str]:
    try:
        code = main(argv)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 2
    cap = capsys.readouterr()
    return code, cap.out, cap.err


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for var in ("XDG_CONFIG_HOME", "RCM_LABEL", "RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    return h


PRESETS: list[dict[str, Any]] = [
    {
        "name": "gate",
        "description": "Full gate",
        "expected_seconds": 900,
        "timeout_seconds": 3600,
        "concurrency_group": "gate",
        "source_modes": ["git_ref", "tree"],
        "repo": "app",
        "inputs": [
            {"name": "mode", "type": "choice", "choices": ["fast", "full"], "default": "fast"},
            {"name": "build", "type": "string", "pattern": "^[0-9]+$", "max_length": 4096},
            {"name": "note", "type": "string"},
        ],
    },
    {"name": "tiny", "description": "", "source_modes": ["tree"], "inputs": []},
]

# 기준 커밋(9043420d)의 `cmd_presets` 로 위 PRESETS 에 한 번 얻은 값이다
PLAIN_PRESETS = (
    "gate             Full gate  [expected 15m 00s · timeout 1h 00m · group gate · "
    "modes git_ref,tree · repo app]\n"
    "    -f mode=<choice fast|full> (default fast)\n"
    "    -f build=<string /^[0-9]+$/>\n"
    "    -f note=<string>\n"
    "tiny               [modes tree]\n"
)


def serve(monkeypatch, version: Any = __version__, presets=None) -> FakeRcm:
    f = FakeRcm()
    monkeypatch.setenv("RCM_SERVER", f.url)
    monkeypatch.setenv("RCM_TOKEN", TOKEN)
    health: dict[str, Any] = {"ok": True}
    if version is not None:
        health["version"] = version
    f.route("GET", "/api/health", health)
    f.route("GET", "/api/status", {"presets": PRESETS if presets is None else presets})
    return f


@pytest.fixture
def fake(home, monkeypatch):
    f = serve(monkeypatch)
    yield f
    f.close()


def release_install(monkeypatch, kind: str = "wheel") -> None:
    """시험 프로세스는 editable 설치라 「릴리스 설치」를 흉내 낸다.
    `main(argv)` 의 따라가기 상태는 None."""
    monkeypatch.setattr(follow, "install_kind", lambda: kind)
    monkeypatch.setattr(follow, "current_state", lambda: None)


def paths(f: FakeRcm) -> list[str]:
    return [r.path for r in f.requests]


# ── RQ12 ─────────────────────────────────────────────────────────────────────


def test_rq12_keys_lists_what_the_config_loader_accepts(fake, monkeypatch, capsys):
    release_install(monkeypatch)
    code, out, err = run(capsys, ["presets", "--keys"])
    assert code == 0, err
    assert out.count("\n") == 1, out  # JSON 문서 하나, 한 줄
    doc = json.loads(out)
    assert isinstance(doc, dict)
    assert doc["keys_version"] == 1
    assert doc["rcm_version"] == __version__
    assert set(doc["preset_keys"]) == config._PRESET_KEYS
    assert set(doc["input_keys"]) == config._INPUT_KEYS
    assert "max_length" in doc["input_keys"]
    assert set(doc["input_types"]) == set(model.INPUT_TYPES)
    assert set(doc["needs_keys"]) == config._NEEDS_KEYS
    assert set(doc["retry_keys"]) == config._RETRY_KEYS
    # 요청은 `GET /api/health` 하나이고 `/api/status` 는 읽지 않는다
    assert [(r.method, r.path) for r in fake.requests] == [("GET", "/api/health")]


def _config_with(tmp_path, group: str, key: str) -> str:
    """`key` 하나를 `group` 자리에 적은 설정. 값은 형만 아무거나(값 오류는 이 행이 보지 않는다)."""
    head = (
        f'[server]\ndata_dir = "{tmp_path / "data"}"\n\n[[presets]]\nname = "p"\nargv = ["true"]\n'
    )
    if group == "preset":
        return head.replace('argv = ["true"]\n', f'argv = ["true"]\n{key} = "x"\n')
    if group == "input":
        return head + f'\n[[presets.inputs]]\nname = "chunks"\n{key} = "x"\n'
    if group == "needs":
        return head + f'\n[presets.needs]\n{key} = "x"\n'
    return head + f'\n[presets.retry]\n{key} = "x"\n'


def test_rq12_every_listed_key_passes_check_config_and_an_unlisted_one_fails(
    fake, monkeypatch, capsys, tmp_path
):
    release_install(monkeypatch)
    code, out, err = run(capsys, ["presets", "--keys"])
    assert code == 0, err
    doc = json.loads(out)
    groups = {
        "preset": [k for k in doc["preset_keys"] if k not in ("name", "argv")],
        "input": [k for k in doc["input_keys"] if k != "name"],
        "needs": doc["needs_keys"],
        "retry": doc["retry_keys"],
    }
    assert sum(len(v) for v in groups.values()) > 20, groups  # 빈 목록이 통과하지 못하게

    def check(group: str, key: str) -> str:
        cfg = tmp_path / f"server-{group}-{key}.toml"
        cfg.write_text(_config_with(tmp_path, group, key), encoding="utf-8")
        _, o, e = run(capsys, ["check", "--config", str(cfg)])
        return o + e

    for group, keys in groups.items():
        for key in keys:
            text = check(group, key)
            assert "unknown key(s)" not in text, (group, key, text)
    # 목록에 없는 키는 같은 자리에서 거절된다 — 위 반복이 아무 설정도 읽지 않은 것이 아님을 보인다
    for group in groups:
        text = check(group, "bogus_key")
        assert "unknown key(s)" in text and "bogus_key" in text, (group, text)


# ── RQ13 ─────────────────────────────────────────────────────────────────────


def test_rq13_a_different_server_version_is_refused(home, monkeypatch, capsys):
    f = serve(monkeypatch, version="0.0.1-other")
    try:
        release_install(monkeypatch)
        code, out, err = run(capsys, ["presets", "--keys"])
    finally:
        f.close()
    assert code == 2, err
    assert out == ""
    assert f"this rcm is v{__version__}" in err
    assert "the server runs v0.0.1-other" in err
    assert "run it without --no-follow" in err
    assert "preset_keys" not in out + err  # 클라이언트 자기 목록을 찍지 않는다


def test_rq13_a_server_that_does_not_say_its_version_is_refused(home, monkeypatch, capsys):
    f = serve(monkeypatch, version=None)
    try:
        release_install(monkeypatch)
        code, out, err = run(capsys, ["presets", "--keys"])
    finally:
        f.close()
    assert code == 2, err
    assert out == ""
    assert f"this rcm is v{__version__}" in err
    assert "unknown" in err  # Q1: `the server runs an unknown version`
    assert "preset_keys" not in out + err


# ── RQ14 (비회귀: 기준 커밋에서 초록) ─────────────────────────────────────────


def test_rq14_presets_json_is_the_server_array_unchanged(fake, capsys):
    code, out, err = run(capsys, ["presets", "--json"])
    assert code == 0, err
    assert json.loads(out) == PRESETS  # 최상위 배열, 원소의 키 · 값 그대로(`max_length` 포함)
    assert isinstance(json.loads(out), list)


def test_rq14_plain_presets_is_byte_identical_to_the_base(fake, capsys):
    code, out, err = run(capsys, ["presets"])
    assert code == 0, err
    assert out == PLAIN_PRESETS


def test_rq14_no_presets_says_so(home, monkeypatch, capsys):
    f = serve(monkeypatch, presets=[])
    try:
        code, out, err = run(capsys, ["presets"])
    finally:
        f.close()
    assert code == 0, err
    assert out == "no presets configured on the server\n"


# ── RQ45 ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["editable", "source"])
def test_rq45_editable_and_source_installs_are_refused(fake, monkeypatch, capsys, kind):
    release_install(monkeypatch, kind)
    code, out, err = run(capsys, ["presets", "--keys"])
    assert code == 2, err
    assert out == ""
    assert f"this rcm is a {kind} install of v{__version__}" in err
    assert f"use a release install of v{__version__}" in err


def test_rq45_a_wheel_install_prints_the_list(fake, monkeypatch, capsys):
    release_install(monkeypatch, "wheel")
    code, out, err = run(capsys, ["presets", "--keys"])
    assert code == 0, err
    assert isinstance(json.loads(out), dict)


def test_rq45_a_followed_process_prints_the_list(fake, monkeypatch, capsys):
    release_install(monkeypatch, "editable")
    monkeypatch.setattr(follow, "current_state", lambda: SimpleNamespace(followed=True))
    code, out, err = run(capsys, ["presets", "--keys"])
    assert code == 0, err
    assert isinstance(json.loads(out), dict)


def test_rq45_keys_and_json_together_are_refused_before_any_request(fake, monkeypatch, capsys):
    release_install(monkeypatch)
    code, out, err = run(capsys, ["presets", "--keys", "--json"])
    assert code == 2
    assert "not allowed with argument" in err
    assert out == ""
    assert fake.requests == []
