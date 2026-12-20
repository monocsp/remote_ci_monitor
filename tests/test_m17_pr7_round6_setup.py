"""M17 PR7 라운드 6 — 설치 쪽: 설정 잠금 · 되돌리기 범위 · 재시작 판단 · 경고.

승격된 쪽의 장부 · 재시작 · 비교는 `test_m17_pr7_round6.py` 가 본다. 여기는 그 결과를 받고 파일을
쓰고 되돌리는 설치 쪽(`setup`)이다. 바깥 세계는 모두 가짜다.
"""

from __future__ import annotations

import contextlib
import types
from pathlib import Path

import pytest

from remote_ci_monitor import config_lock, elevated, setup
from test_m17_pr7_setup import CAFE, GUID, MADE, Win, home, profile  # noqa: F401 — `home` is a fixture

OTHER_GUID = "{00000000-0000-0000-0000-000000000009}"


def failed_and_unchanged(req):
    return elevated.Outcome(1, ["cannot register the task"], failed=["cannot register the task"])


class Locks:
    """설정 잠금의 가짜 — 누가 쥐고 있나, 어떻게 쥐었나를 적는다. 진짜 잠금처럼 이미 쥐고 있으면
    `stop()` 이 참일 때만 포기하고, 아니면 끝없이 기다린다(시험은 그것을 실패로 센다)."""

    def __init__(self) -> None:
        self.held: set[str] = set()
        self.log: list[tuple] = []

    @contextlib.contextmanager
    def hold(self, config, *, say=lambda line: None, stop=lambda: False, required=True, **kw):
        key = str(config)
        if key in self.held:
            if stop():
                raise config_lock.Interrupted()
            raise AssertionError("a second setup would wait for the first without end")
        self.held.add(key)
        self.log.append(("take", required, bool(stop())))
        try:
            yield
        finally:
            self.held.discard(key)
            self.log.append(("release",))


@pytest.fixture
def locks(monkeypatch) -> Locks:
    fake = Locks()
    monkeypatch.setattr(config_lock, "hold", fake.hold)
    return fake


# ── 설정 잠금(N2): 첫 쓰기부터 되돌릴지 정할 때까지, 승인을 기다리는 동안도 ─────────────────────


def test_r6c_the_config_lock_is_held_while_the_administrator_step_runs(home, tmp_path, locks):  # noqa: F811
    seen: list[bool] = []

    def watching(req):
        seen.append(str(win.config) in locks.held)
        return failed_and_unchanged(req)

    win = Win(tmp_path, outcome=watching)
    assert win.setup() == 1
    assert seen == [True], "the lock was not held while the administrator step ran"
    assert locks.log[0][:2] == ("take", True), "the lock must be required"
    assert locks.log[-1] == ("release",) and not locks.held
    assert len([e for e in locks.log if e[0] == "take"]) == 1, "the lock was let go and retaken"


def test_r6c_a_second_setup_during_the_approval_is_refused_and_does_not_interleave(
    home,  # noqa: F811
    tmp_path,
    locks,
):
    second: list[Win] = []

    def meanwhile(req):
        other = Win(tmp_path)
        second.append(other)
        other_code = other.setup("coordinator-worker", "--force", "all")
        assert other_code == 1, other.text
        return failed_and_unchanged(req)

    win = Win(tmp_path, outcome=meanwhile)
    assert win.setup() == 1
    (other,) = second
    assert "another setup is running" in other.text and other.requests == []
    assert not win.config.exists() and not win.service.exists()  # 첫 실행은 자기 것을 되돌렸다


def test_r6c_a_lock_that_cannot_be_taken_stops_before_anything_is_written(home, tmp_path, locks):  # noqa: F811
    locks.held.add(str(Win(tmp_path).config))
    win = Win(tmp_path)
    assert win.setup() == 1
    assert "another setup is running" in win.text and "nothing was written" in win.text
    assert not win.config.exists() and win.requests == []


# ── 되돌리기 범위(N17): 내용 확인은 승격된 단계의 늦은 되돌리기에만 ───────────────────────────


def planned(root: Path, *names: str) -> types.SimpleNamespace:
    files = [setup.Planned(root / n, f"# {n}\n".encode(), 0o600, "config") for n in names]
    return types.SimpleNamespace(files=files, unrestored=[], left_changed=[], left_why={})


def test_r6c_an_ordinary_write_failure_restores_a_file_it_cannot_read_back(tmp_path, monkeypatch):
    plan = planned(tmp_path, "first.toml")
    (tmp_path / "blocked").write_text("a file where the folder should be", encoding="utf-8")
    plan.files.append(setup.Planned(tmp_path / "blocked" / "second.toml", b"x", 0o600, "config"))
    real = Path.read_bytes

    def unreadable(self):
        if self.name == "first.toml" and self.exists():
            raise PermissionError(13, "access denied")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", unreadable)
    with pytest.raises(setup.SetupFailed):
        setup._write(plan)
    assert not (tmp_path / "first.toml").exists(), "the first file was left although it was ours"
    assert plan.left_changed == [] and plan.unrestored == []


def test_r6c_the_delayed_rollback_says_what_is_wrong_with_each_file_it_leaves(home, tmp_path):  # noqa: F811
    def another_setup(req):
        win.config.write_text("# written by a later setup\n", encoding="utf-8")
        return failed_and_unchanged(req)

    win = Win(tmp_path, outcome=another_setup)
    assert win.setup() == 1
    assert "was changed since this setup wrote it" in win.err.getvalue()


def test_r6c_a_file_that_is_gone_is_said_to_be_gone_not_changed(home, tmp_path):  # noqa: F811
    def gone(req):
        win.config.unlink()
        return failed_and_unchanged(req)

    win = Win(tmp_path, outcome=gone)
    assert win.setup() == 1
    text = win.err.getvalue()
    assert str(win.config) in text and "is gone" in text
    assert "changed since" not in text and "another setup" not in text, text


def test_r6c_a_file_that_cannot_be_read_is_not_said_to_be_changed_by_another_setup(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    real = Path.read_bytes

    def locked(req):
        def unreadable(self):
            if self.name == "server.toml":
                raise PermissionError(13, "access denied")
            return real(self)

        monkeypatch.setattr(Path, "read_bytes", unreadable)
        return failed_and_unchanged(req)

    win = Win(tmp_path, outcome=locked)
    assert win.setup() == 1
    text = win.err.getvalue()
    assert "could not be read" in text and "access denied" in text, text
    assert "changed since" not in text and "another setup" not in text, text


# ── 재시작 판단(N5): `[server]` 만 읽는다 ───────────────────────────────────────────────────


def _plan_for(config: Path, port: int, bind: str) -> types.SimpleNamespace:
    return types.SimpleNamespace(config=config, port=port, bind=bind)


PRESET_FIRST = """\
[[presets]]
name = "ok"
argv = ["echo", "ok"]

[presets.env]
port = "8882"
bind = "0.0.0.0"

[server]
port = 8881
bind = "127.0.0.1"
"""


@pytest.mark.parametrize(
    ("text", "port", "bind", "wanted"),
    [
        (PRESET_FIRST, 8882, "0.0.0.0", True),  # [server] 는 8881 이다
        (PRESET_FIRST, 8881, "127.0.0.1", False),  # 프리셋의 값에 속지 않는다
        ('[server]\nport = 8881\nbind = "127.0.0.1"\n', 8881, "127.0.0.1", False),
        ('[server]\nport = 8881\nbind = "127.0.0.1"\n', 8882, "127.0.0.1", True),
        ("[server\nport = ", 8881, "127.0.0.1", True),  # 읽을 수 없다 — 다시 띄운다
        ('[client]\nurl = "x"\n', 8881, "127.0.0.1", True),  # [server] 가 없다 — 모른다
        ('[server]\nbind = "127.0.0.1"\n', 8881, "127.0.0.1", True),  # port 가 없다 — 모른다
        ('[server]\nport = "8881"\nbind = "127.0.0.1"\n', 8881, "127.0.0.1", True),  # 모르는 꼴
    ],
    ids=[
        "preset env first, port differs",
        "preset env first, same",
        "same",
        "port differs",
        "malformed",
        "no server section",
        "no port",
        "port is text",
    ],
)
def test_r6b_the_restart_check_reads_the_server_section_only(tmp_path, text, port, bind, wanted):
    config = tmp_path / "server.toml"
    config.write_text(text, encoding="utf-8")
    assert setup._restart_wanted(_plan_for(config, port, bind)) is wanted


def test_r6b_no_config_means_nothing_to_restart(tmp_path):
    assert setup._restart_wanted(_plan_for(tmp_path / "none.toml", 1, "x")) is False


# ── 경고(N11): 되돌렸다고 읽은 망의 이름만 ───────────────────────────────────────────────────


def test_r6c_the_public_again_warning_names_only_the_networks_the_revert_restored(
    home,  # noqa: F811
    tmp_path,
):
    second = dict(MADE, guid=OTHER_GUID, name="Library")

    def mixed(req):
        return elevated.Outcome(
            0,
            ["x"],
            ["x"],
            finished=["the revert"],
            changed=["x"],
            networks=[
                {"guid": GUID, "name": CAFE, "result": "restored"},
                {"guid": OTHER_GUID, "name": "Library", "result": "left"},
            ],
        )

    win = Win(
        tmp_path,
        marked=True,
        recorded=[dict(MADE), second],
        answers=["n"],
        profiles=[profile("Private"), profile("Private", name="Library", guid=OTHER_GUID)],
        outcome=mixed,
    )
    assert win.setup(yes=False) == 0, win.text
    warnings = [line for line in win.err.getvalue().splitlines() if "Public again" in line]
    assert len(warnings) == 1 and CAFE in warnings[0] and "Library" not in warnings[0], warnings


# ── §6: POSIX 서비스 파일은 통째로 맞는 글이다 ────────────────────────────────────────

SERVICE_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
POSIX_RCM = Path("/opt/rcm/bin/rcm")


def _unit_word(text: str) -> str:
    """systemd 가 한 낱말로 읽도록 — 공백 · 따옴표 · 역슬래시가 있으면 따옴표로 감싼다."""
    if any(c.isspace() or c in "\"'\\;" for c in text):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def test_r6g_the_launchd_file_is_exactly_the_plist_the_server_needs(home, tmp_path):  # noqa: F811
    import plistlib

    from test_m17_pr7_setup import LABEL

    win = Win(
        tmp_path,
        platform="darwin",
        find_rcm=lambda: (POSIX_RCM, False),
        elevate=lambda req: pytest.fail("no elevation here"),
    )
    assert win.setup() == 0
    log = Path.home() / "Library" / "Logs" / "rcm" / f"{LABEL}.log"
    assert plistlib.loads(win.service.read_bytes()) == {
        "Label": LABEL,
        "ProgramArguments": [str(POSIX_RCM), "serve", "--config", str(win.config)],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10,
        "SoftResourceLimits": {"NumberOfFiles": 4096},
        "WorkingDirectory": str(Path.home()),
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
        "EnvironmentVariables": {
            "PATH": SERVICE_PATH,
            "HOME": str(Path.home()),
            "LANG": "en_US.UTF-8",
            "PYTHONUNBUFFERED": "1",
        },
    }


def test_r6g_the_systemd_file_is_exactly_the_unit_the_server_needs(home, tmp_path):  # noqa: F811
    from test_m17_pr7_setup import LABEL

    win = Win(
        tmp_path,
        platform="linux",
        find_rcm=lambda: (POSIX_RCM, False),
        elevate=lambda req: pytest.fail("no elevation here"),
    )
    assert win.setup() == 0
    home_dir = Path.home()
    log = home_dir / ".local" / "state" / "rcm" / f"{LABEL}.log"
    start = " ".join(_unit_word(a) for a in (str(POSIX_RCM), "serve", "--config", str(win.config)))
    lines = [
        f"# remote_ci_monitor server ({LABEL}) — written by `rcm setup`.",
        "[Unit]",
        f"Description=remote_ci_monitor job server ({LABEL})",
        "After=network-online.target",
        "Wants=network-online.target",
        "",
        "[Service]",
        "Type=simple",
        f"WorkingDirectory={home_dir}",
        f"ExecStart={start}",
        "Restart=on-failure",
        "RestartSec=5",
        "KillSignal=SIGTERM",
        "KillMode=mixed",
        "TimeoutStopSec=30",
        "LimitNOFILE=4096",
        "Environment=PYTHONUNBUFFERED=1",
        "Environment=LANG=en_US.UTF-8",
        f"Environment={_unit_word(f'HOME={home_dir}')}",
        f"Environment=PATH={SERVICE_PATH}",
        f"StandardOutput=append:{log}",
        f"StandardError=append:{log}",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    assert win.service.read_bytes().decode("utf-8").split("\n") == lines
