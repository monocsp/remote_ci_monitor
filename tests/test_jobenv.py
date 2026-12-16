"""잡이 보게 될 환경(`core/jobenv.py`)과 서버가 그것을 재는 자리(M5m).

실측에서 온 요구다(2026-11-11): 프리셋이 `JAVA_HOME` 을 `env_passthrough` 로 넘기도록 적어
두었는데 launchd 유닛에 그 변수가 없어, 세션의 셸에서는 `rcm check` 가 초록인데 잡은 빈 값을
받았다. 사람이 추론으로 찾아냈다 — 그래서 **서버가 자기 환경으로** 재고 말해야 한다.
"""

import importlib.util
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from remote_ci_monitor.core import jobenv  # noqa: E402

# ── 순수 규칙 ────────────────────────────────────────────────────────────────


def test_missing_passthrough_names_what_the_environment_lacks():
    assert jobenv.missing_passthrough(("PATH", "JAVA_HOME"), {"PATH": "/bin"}, preset_env={}) == (
        "JAVA_HOME",
    )


def test_missing_passthrough_keeps_the_declared_order():
    absent = jobenv.missing_passthrough(("B", "A", "C"), {"A": "1"}, preset_env={})
    assert absent == ("B", "C")


def test_an_empty_value_counts_as_present():
    """유닛이 일부러 빈 값을 주는 일이 있다. 판정은 키의 유무다."""
    assert jobenv.missing_passthrough(("JAVA_HOME",), {"JAVA_HOME": ""}, preset_env={}) == ()


def test_nothing_declared_means_nothing_missing():
    assert jobenv.missing_passthrough((), {"PATH": "/bin"}, preset_env={}) == ()


def test_a_name_the_preset_env_sets_is_not_missing():
    """운영 실측(2026-11-18): ipf-verify 가 `JAVA_HOME` 을 `env_passthrough` 에도 적고
    `[presets.env]` 로도 준다. 서비스 환경엔 없지만 잡은 프리셋 값을 받는다 — `unset` 이 아니다."""
    absent = jobenv.missing_passthrough(
        ("HOME", "JAVA_HOME", "ANDROID_HOME"),
        {"HOME": "/Users/x"},
        preset_env={"JAVA_HOME": "/jdk"},
    )
    assert absent == ("ANDROID_HOME",)
    env = jobenv.job_env(("HOME", "JAVA_HOME"), {"JAVA_HOME": "/jdk"}, {"HOME": "/Users/x"})
    assert env["JAVA_HOME"] == "/jdk"  # 판정과 실제 잡 환경이 같은 말을 한다


def test_job_env_passes_through_then_the_preset_overrides():
    env = jobenv.job_env(("PATH", "LANG"), {"LANG": "C.UTF-8"}, {"PATH": "/bin", "LANG": "ko_KR"})
    assert env == {"PATH": "/bin", "LANG": "C.UTF-8"}


def test_job_env_skips_a_passthrough_name_that_is_absent():
    env = jobenv.job_env(("PATH", "JAVA_HOME"), {}, {"PATH": "/bin"})
    assert env == {"PATH": "/bin"}
    assert "JAVA_HOME" not in env


def test_the_preset_can_set_a_variable_the_environment_lacks():
    """`env_passthrough` 에 없어도 `[presets.env]` 가 주면 잡은 받는다 — 그건 빠진 게 아니다."""
    env = jobenv.job_env((), {"JAVA_HOME": "/jdk"}, {})
    assert env["JAVA_HOME"] == "/jdk"


# ── 서버가 재는 자리 ─────────────────────────────────────────────────────────


def _app(tmp: Path, preset_toml: str):
    from remote_ci_monitor import config, server, store

    path = tmp / "rcm.toml"
    path.write_text(f'[server]\ndata_dir = "{tmp}"\n{preset_toml}', encoding="utf-8")
    cfg = config.load_server_config(path)
    return server.App(cfg, store.Store(cfg.data_dir / "db.sqlite3"))


PRESET = """
[[presets]]
name = "gate"
argv = ["sh", "-c", "true"]
env_passthrough = ["PATH", "JAVA_HOME"]
requires = ["sh"]
"""


@pytest.fixture
def tmp_dir():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


def test_the_server_reports_a_passthrough_name_its_environment_lacks(tmp_dir):
    app = _app(tmp_dir, PRESET)
    app.measure_preset_env({"PATH": "/bin:/usr/bin"})
    assert app.preset_env["gate"]["missing_passthrough"] == ["JAVA_HOME"]
    assert app.preset_env["gate"]["missing_tools"] == []


def test_the_server_does_not_report_a_name_the_preset_env_sets(tmp_dir):
    """운영 ipf-verify 모양 그대로 — 넘기기에도 적고 `[presets.env]` 로도 준다. 시작 줄도
    `rcm check` 의 `service preset tools` 도 이것을 FAIL 로 그리지 않는다."""
    app = _app(tmp_dir, PRESET + '[presets.env]\nJAVA_HOME = "/jdk"\n')
    app.measure_preset_env({"PATH": "/bin:/usr/bin"})
    assert app.preset_env["gate"]["missing_passthrough"] == []
    assert "JAVA_HOME" not in app.preset_env_summary()


def test_the_server_reports_a_tool_the_job_path_cannot_reach(tmp_dir):
    app = _app(tmp_dir, PRESET)
    app.measure_preset_env({"PATH": str(tmp_dir), "JAVA_HOME": "/jdk"})
    assert app.preset_env["gate"]["missing_tools"] == ["sh"]
    assert app.preset_env["gate"]["missing_passthrough"] == []


def test_an_absolute_requires_entry_is_reported_by_basename_only(tmp_dir):
    """`/api/health` 는 기본 설정에서 토큰 없이 읽힌다 — 선언한 경로를 그대로 실으면 안 된다
    (잡 로그·`local preset tools` 와 같은 규칙, M5l S3)."""
    app = _app(
        tmp_dir,
        '\n[[presets]]\nname = "gate"\nargv = ["true"]\n'
        'requires = ["/opt/nowhere/private-build-tool"]\n',
    )
    app.measure_preset_env({"PATH": "/bin:/usr/bin"})
    assert app.preset_env["gate"]["missing_tools"] == ["private-build-tool"]
    _code, body = app.health()
    assert "/opt/nowhere" not in str(body["preset_env"])


def test_a_preset_that_declares_nothing_still_gets_the_default_passthrough(tmp_dir):
    """`env_passthrough` 의 기본값은 비어 있지 않다(HOME·LANG) — 그래서 모든 프리셋이 재어진다.

    그게 맞다. launchd 유닛에 `HOME` 이 없으면 그것이야말로 말해 줘야 할 사실이다.
    """
    app = _app(tmp_dir, '\n[[presets]]\nname = "bare"\nargv = ["sh", "-c", "true"]\n')
    app.measure_preset_env({"PATH": "/bin:/usr/bin"})
    assert app.preset_env["bare"]["missing_passthrough"] == ["HOME", "LANG"]


def test_a_preset_that_declares_neither_is_left_out(tmp_dir):
    """`env_passthrough = []` 에 `requires` 도 없으면 잴 것이 없다 — 행을 만들지 않는다."""
    app = _app(
        tmp_dir,
        '\n[[presets]]\nname = "bare"\nargv = ["sh", "-c", "true"]\nenv_passthrough = []\n',
    )
    app.measure_preset_env({"PATH": "/bin:/usr/bin"})
    assert app.preset_env == {}


def test_the_startup_line_names_the_preset_not_just_a_count(tmp_dir):
    """「문제 1건」만 찍으면 어느 프리셋인지 보려고 다시 물어야 한다."""
    app = _app(tmp_dir, PRESET)
    app.measure_preset_env({"PATH": "/bin:/usr/bin"})
    line = app.preset_env_summary()
    assert "gate" in line and "JAVA_HOME unset" in line


def test_the_startup_line_says_so_when_everything_is_present(tmp_dir):
    app = _app(tmp_dir, PRESET)
    app.measure_preset_env({"PATH": "/bin:/usr/bin", "JAVA_HOME": "/jdk"})
    assert "all tools and passthrough present" in app.preset_env_summary()


def test_health_carries_what_the_server_measured(tmp_dir):
    app = _app(tmp_dir, PRESET)
    app.measure_preset_env({"PATH": "/bin:/usr/bin"})
    _code, body = app.health()
    assert body["preset_env"]["gate"]["missing_passthrough"] == ["JAVA_HOME"]


# ── `rcm check` 의 행 ────────────────────────────────────────────────────────


def _cli():
    spec = importlib.util.spec_from_file_location(
        "rcm_cli_for_rows", ROOT / "src" / "remote_ci_monitor" / "cli.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_check_row_fails_when_the_service_lacks_something():
    row = _cli()._service_preset_env_row(
        {"preset_env": {"gate": {"missing_passthrough": ["JAVA_HOME"], "missing_tools": []}}}
    )
    assert row is not None
    name, ok, detail = row
    assert name == "service preset tools" and ok is False
    assert "JAVA_HOME unset" in detail and "as the service sees it" in detail


def test_the_check_row_does_not_fail_on_an_any_capable_preset():
    """any-capable 프리셋은 도구가 있는 머신으로 간다 — 서버에 없는 것은 정상(M5n 수용 시험)."""
    row = _cli()._service_preset_env_row(
        {"preset_env": {"capgate": {"missing_passthrough": [], "missing_tools": ["ftool"]}}},
        capable=frozenset({"capgate"}),
    )
    assert row is not None and row[1] is True, row
    assert "capgate (missing ftool · any machine)" in row[2], row


def test_the_check_row_passes_when_nothing_is_missing():
    row = _cli()._service_preset_env_row(
        {"preset_env": {"gate": {"missing_passthrough": [], "missing_tools": []}}}
    )
    assert row is not None and row[1] is True and "gate (ok)" in row[2]


@pytest.mark.parametrize("health", [{}, {"preset_env": {}}, {"preset_env": None}, None])
def test_an_older_server_draws_no_row_at_all(health):
    """없는 키를 FAIL 로 그리면 업그레이드 안 된 서버가 고장으로 보인다."""
    assert _cli()._service_preset_env_row(health) is None


# ── 같은 판정을 하는 나머지 두 자리 — 로컬 능력 측정 · 원격 워커 측정(M5n) ──────────────


def test_the_local_capability_report_does_not_list_a_name_the_preset_env_sets(tmp_dir):
    from remote_ci_monitor.capabilities import LOCAL

    app = _app(tmp_dir, PRESET + '[presets.env]\nJAVA_HOME = "/jdk"\n')
    app.measure_capabilities({"PATH": "/bin:/usr/bin"})
    report = app.report_of(LOCAL)
    assert report is not None and report.presets["gate"].missing_passthrough == ()


def test_a_remote_worker_does_not_list_a_name_the_preset_env_sets():
    from remote_ci_monitor import remote_worker as rw
    from remote_ci_monitor.config import WorkerConfig

    cfg = WorkerConfig(server="http://127.0.0.1:1", token="t", pool="mbp", lanes=1)
    worker = rw.RemoteWorker(cfg, client=object(), log=lambda _m: None, environ={"PATH": "/bin"})
    body = worker.measure(
        {
            "generation": "1:1",
            "probes": [],
            "presets": [
                {
                    "name": "gate",
                    "env_passthrough": ["PATH", "JAVA_HOME", "ANDROID_HOME"],
                    "env": {"JAVA_HOME": "/jdk"},
                    "requires": [],
                }
            ],
        }
    )
    assert body["presets"]["gate"]["missing_passthrough"] == ["ANDROID_HOME"]


# ── WM109: Windows 잡 환경의 기본 이름 층 — Python 과 rcmw 가 한 벡터를 본다 ─────────────────────


def _windows_env_vector():
    import json

    return json.loads((ROOT / "tests/vectors/worker/windows_job_env.json").read_text("utf-8"))


def test_wm109_the_vector_lists_the_base_env_names():
    from remote_ci_monitor.core import winrules

    assert tuple(_windows_env_vector()["base_names"]) == winrules.BASE_ENV_NAMES


@pytest.mark.parametrize("case", _windows_env_vector()["cases"], ids=lambda c: c["name"])
def test_wm109_windows_job_env_is_what_the_vector_says(case):
    """rcmw 의 `windows_job_env`(`runner.rs`)가 같은 벡터를 읽는다 — 한쪽만 바뀌면 둘 중
    하나가 붉다."""
    got = jobenv.windows_job_env(case["passthrough"], case["preset"], case["environ"])
    assert sorted([name, value] for name, value in got.items()) == case["expect"]
