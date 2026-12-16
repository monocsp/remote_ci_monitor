"""M17 PR3 — Windows 의 기본 자리가 `%LOCALAPPDATA%\\rcm` 이다 (`docs/m17-workplan.md` §4.9).

`pc` 픽스처는 `winapi.IS_WINDOWS` 만 켜고 임시 `USERPROFILE` 과 `LOCALAPPDATA` 를 준다.
어느 OS 에서나 돌고 진짜 Windows API 를 부르지 않는다. `windows_only` 가 붙은 시험은 진짜
비공개 파일을 쓴다.
운영의 설정 · 데이터는 열지 않는다 — 건드리는 것은 `tmp_path` 뿐이다.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import (
    cli,
    config,
    doctor,
    follow,
    leave,
    leave_marker,
    paths,
    setup,
    submissions,
    winapi,
    worker_binaries,
    worker_keeper,
)
from remote_ci_monitor.core import setup as core_setup

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
OLD_NEW_HINT = "run the Windows installer again to move rcm's files to %LOCALAPPDATA%\\rcm"


@pytest.fixture
def pc(monkeypatch, tmp_path) -> SimpleNamespace:
    """Windows 로 보이는 임시 계정. 옛 배치는 홈 아래에, 새 배치는 `AppData` 아래에 생긴다."""
    home = tmp_path / "profile"
    local = home / "AppData" / "Local"
    local.mkdir(parents=True)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    for name in [n for n in os.environ if n.startswith(("RCM_", "XDG_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    paths.reset_notices()
    root = local / "rcm"
    return SimpleNamespace(
        home=home,
        local=local,
        root=root,
        old_config=home / ".config" / "rcm",
        old_server=home / ".local" / "share" / "rcm",
        old_worker=home / ".local" / "share" / "rcm-worker",
        old_state=home / ".local" / "state" / "rcm",
        old_cache=home / ".cache" / "rcm",
    )


@pytest.fixture
def posix(monkeypatch, tmp_path) -> SimpleNamespace:
    home = tmp_path / "profile"
    home.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    for name in [n for n in os.environ if n.startswith(("RCM_", "XDG_"))]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    paths.reset_notices()
    return SimpleNamespace(home=home)


def put(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def snapshot(*roots: Path) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    for root in roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*")):
            out.append((str(p), p.stat().st_size if p.is_file() else -1))
    return out


def run(capsys, argv: list[str]) -> tuple[int, str, str]:
    try:
        code = cli.main(argv)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
    got = capsys.readouterr()
    return code, got.out, got.err


def mark(pc, doc: object) -> Path:
    text = doc if isinstance(doc, str) else json.dumps(doc)
    return put(pc.root / ".moving.json", text)


# ── WM66 새 PC ────────────────────────────────────────────────────────────────


def test_wm66_a_new_windows_pc_keeps_every_place_under_localappdata(pc, capsys):
    root = pc.root
    assert paths.config_dir() == root / "config"
    assert paths.config_dir(name="worker.toml") == root / "config"
    assert paths.server_data_dir() == root / "data"
    assert paths.worker_data_dir() == root / "worker"
    assert paths.state_dir() == root / "state"
    assert paths.cache_dir() == root / "cache"
    assert paths.logs_dir() == root / "logs"
    assert paths.keeper_log() == root / "logs" / "worker.log"
    assert submissions.state_path() == root / "state" / "submissions.json"
    assert follow.cache_root() == Path(os.path.realpath(root / "cache"))
    assert config.user_config_dir() == root / "config"
    assert config.ServerConfig().data_dir == root / "data"
    assert config.WorkerConfig().data_path == root / "worker"
    # 고르기만 했다 — 폴더를 만들지 않고, 안내도 경고도 찍지 않는다
    assert not root.exists()
    assert capsys.readouterr().err == ""


@windows_only
def test_wm66_init_worker_writes_into_localappdata_and_nothing_into_the_old_places(pc, capsys):
    code, out, _ = run(capsys, ["init", "worker", "--server", "http://127.0.0.1:9"])
    assert code == 0, out
    assert (pc.root / "config" / "worker.toml").is_file()
    assert not (pc.home / ".config").exists()
    assert not (pc.home / ".local").exists()
    assert not (pc.home / ".cache").exists()


# ── WM68 둘 다 있다 ───────────────────────────────────────────────────────────


def test_wm68_both_layouts_use_the_new_one_and_name_the_old_path_once(pc, capsys):
    put(pc.old_config / "worker.toml", "old")
    put(pc.root / "config" / "worker.toml", "new")
    before = snapshot(pc.home)
    assert paths.config_dir(name="worker.toml") == pc.root / "config"
    err = capsys.readouterr().err
    lines = [x for x in err.splitlines() if x.strip()]
    assert len(lines) == 1, err
    assert str(pc.old_config) in lines[0]
    # 같은 실행에서 다시 물어도 같은 줄을 또 찍지 않는다
    assert paths.config_dir(name="worker.toml") == pc.root / "config"
    assert capsys.readouterr().err == ""
    # 옮기지 않는다 — 어느 파일도 바뀌지 않았다
    assert snapshot(pc.home) == before
    assert (pc.old_config / "worker.toml").read_text(encoding="utf-8") == "old"


def test_wm68_every_place_gets_its_own_warning(pc, capsys):
    for old, new in (
        (pc.old_worker, pc.root / "worker"),
        (pc.old_state, pc.root / "state"),
        (pc.old_cache, pc.root / "cache"),
    ):
        put(old / "f", "old")
        put(new / "f", "new")
    assert paths.worker_data_dir() == pc.root / "worker"
    assert paths.state_dir() == pc.root / "state"
    assert paths.cache_dir() == pc.root / "cache"
    err = capsys.readouterr().err
    for old in (pc.old_worker, pc.old_state, pc.old_cache):
        assert str(old) in err


# ── WM70 사람이 준 자리 ───────────────────────────────────────────────────────


def test_wm70_a_place_the_person_gave_wins_and_nothing_else_happens(pc, monkeypatch, capsys):
    put(pc.old_config / "server.toml", "old")
    put(pc.root / "config" / "server.toml", "new")
    put(pc.old_state / "f", "old")
    put(pc.root / "state" / "f", "new")
    before = snapshot(pc.home)
    chosen = pc.home.parent / "mine"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(chosen / "c"))
    monkeypatch.setenv("XDG_STATE_HOME", str(chosen / "s"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(chosen / "k"))
    assert paths.config_dir(name="server.toml") == chosen / "c" / "rcm"
    assert config.user_config_dir() == chosen / "c" / "rcm"
    assert paths.state_dir() == chosen / "s" / "rcm"
    assert submissions.state_path() == chosen / "s" / "rcm" / "submissions.json"
    assert paths.cache_dir() == chosen / "k" / "rcm"
    assert capsys.readouterr().err == ""  # 둘 다 있다는 경고도 없다
    assert snapshot(pc.home) == before


def test_wm70_a_config_flag_and_rcm_variables_win_over_both_layouts(pc, monkeypatch, capsys):
    put(pc.old_config / "server.toml", "[server]\nport = 1111\n")
    put(pc.root / "config" / "server.toml", "[server]\nport = 2222\n")
    mine = put(pc.home.parent / "mine" / "s.toml", "[server]\nport = 3333\n")
    assert config.find_server_config(str(mine)) == mine
    monkeypatch.setenv("RCM_CONFIG", str(mine))
    assert config.find_server_config(None) == mine
    cfg = config.load_server_config(None, check_tools=False)
    assert cfg.server.port == 3333
    assert capsys.readouterr().err == ""


def test_wm70_a_data_dir_the_person_wrote_is_used_as_written(pc, monkeypatch, capsys):
    # 옛 기본과 같은 글자를 사람이 적었다 — 새 배치가 있어도 그 글자가 이긴다
    put(pc.root / "data" / "rcm.sqlite3", "new")
    put(pc.old_server / "rcm.sqlite3", "old")
    toml = put(pc.home.parent / "mine" / "s.toml", '[server]\ndata_dir = "~/.local/share/rcm"\n')
    cfg = config.load_server_config(toml, check_tools=False)
    assert cfg.data_dir == pc.old_server
    monkeypatch.setenv("RCM_SERVER_DATA_DIR", str(pc.home.parent / "env-data"))
    cfg = config.load_server_config(None, check_tools=False)
    assert cfg.data_dir == pc.home.parent / "env-data"
    monkeypatch.delenv("RCM_SERVER_DATA_DIR")
    wtoml = put(pc.home.parent / "mine" / "w.toml", 'server = "http://x"\ndata_dir = "~/w"\n')
    wcfg = config.load_worker_config(wtoml)
    assert wcfg.data_path == pc.home / "w"
    flagged = config.load_worker_config(wtoml, overrides={"data_dir": str(pc.home.parent / "f")})
    assert flagged.data_path == pc.home.parent / "f"
    assert capsys.readouterr().err == ""


# ── WM71 POSIX 는 그대로 ──────────────────────────────────────────────────────


def test_wm71_posix_places_are_the_values_the_code_had_before(posix, monkeypatch, tmp_path):
    h = posix.home
    assert paths.config_dir() == h / ".config" / "rcm"
    assert paths.config_dir(name="worker.toml") == h / ".config" / "rcm"
    assert paths.legacy_config_dir() == h / ".config" / "rcm"
    assert paths.server_data_dir() == Path("~/.local/share/rcm").expanduser()
    assert paths.server_data_dir() == h / ".local" / "share" / "rcm"
    assert paths.worker_data_dir() == Path("~/.local/share/rcm-worker").expanduser()
    assert paths.state_dir() == h / ".local" / "state" / "rcm"
    assert paths.cache_dir() == h / ".cache" / "rcm"
    assert paths.logs_dir() == h / ".local" / "share" / "rcm-worker"
    assert paths.keeper_log(home=h) == core_setup.keeper_log(h)
    assert paths.server_data_dir(home=h / "other") == h / "other" / ".local" / "share" / "rcm"
    # 이 OS 는 PR3 의 이유로 한 줄도 찍지 않고 아무것도 만들지 않는다
    assert snapshot(h) == []
    # 지금까지의 모든 호출 자리가 같은 값을 낸다
    assert config.user_config_dir() == h / ".config" / "rcm"
    assert config.ServerConfig().data_dir == h / ".local" / "share" / "rcm"
    assert config.WorkerConfig().data_path == h / ".local" / "share" / "rcm-worker"
    assert submissions.state_path() == h / ".local" / "state" / "rcm" / "submissions.json"
    assert follow.cache_root() == Path(os.path.realpath(h / ".cache" / "rcm"))
    assert follow.pin_file_paths({"HOME": str(h)}) == [h / ".config" / "rcm" / "client-version"]
    assert config.DEFAULT_DATA_DIR == "~/.local/share/rcm"
    assert leave_marker.DEFAULT_DATA_DIR == "~/.local/share/rcm-worker"
    # XDG 는 지금처럼: 설정 · 상태는 `~` 를 풀고, 캐시는 절대 경로일 때만
    monkeypatch.setenv("XDG_CONFIG_HOME", "~/xc")
    monkeypatch.setenv("XDG_STATE_HOME", "~/xs")
    monkeypatch.setenv("XDG_CACHE_HOME", "relative-cache")
    assert paths.config_dir() == h / "xc" / "rcm"
    assert paths.state_dir() == h / "xs" / "rcm"
    assert paths.cache_dir() == h / ".cache" / "rcm"
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xk"))
    assert paths.cache_dir() == tmp_path / "xk" / "rcm"


def test_wm71_posix_help_text_names_the_old_spellings(posix):
    assert paths.shown("config", "client.toml") == "~/.config/rcm/client.toml"
    assert paths.shown("config", "server.toml") == "~/.config/rcm/server.toml"
    assert paths.shown("server_data") == "~/.local/share/rcm"
    assert paths.shown("state", "submissions.json") == "~/.local/state/rcm/submissions.json"


def test_wm71_posix_never_reads_the_moving_marker(posix, monkeypatch, tmp_path):
    local = tmp_path / "local"
    (local / "rcm").mkdir(parents=True)
    (local / "rcm" / ".moving.json").write_text('{"phase": "moving"}', encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    assert paths.config_dir() == posix.home / ".config" / "rcm"
    assert paths.new_root() is None
    assert paths.moving_state() == "none"


# ── WM107 옛 배치만 있다 ──────────────────────────────────────────────────────


def test_wm107_an_old_only_worker_keeps_running_on_the_old_places(pc, capsys):
    put(pc.old_config / "worker.toml", 'server = "http://x"\n')
    put(pc.old_worker / "worker.log", "old log")
    put(pc.old_state / "submissions.json", "[]")
    put(pc.old_cache / "client-version" / "x", "x")
    before = snapshot(pc.home)
    assert paths.config_dir(name="worker.toml") == pc.old_config
    assert paths.worker_data_dir() == pc.old_worker
    assert paths.state_dir() == pc.old_state
    assert paths.cache_dir() == pc.old_cache
    assert paths.keeper_log() == pc.old_worker / "worker.log"
    assert config.user_config_dir("worker.toml") == pc.old_config
    assert config.WorkerConfig().data_path == pc.old_worker
    err = capsys.readouterr().err
    lines = [x for x in err.splitlines() if x.strip()]
    assert len(lines) == 1, err  # 한 줄 안내
    assert OLD_NEW_HINT in lines[0]
    # 옮기지 않는다 — 새 뿌리를 만들지도 않는다
    assert not pc.root.exists()
    assert snapshot(pc.home) == before


def test_wm107_each_place_is_chosen_by_its_own_files(pc, capsys):
    # 설정은 새 자리에 있고 워커 데이터는 옛 자리에만 있다
    put(pc.root / "config" / "worker.toml", "new")
    put(pc.old_worker / "workspaces" / "x", "old")
    assert paths.config_dir(name="worker.toml") == pc.root / "config"
    assert paths.worker_data_dir() == pc.old_worker
    # 같은 폴더의 다른 파일은 다른 물음이다: 새 자리에 server.toml 이 없고 옛 자리에 있다
    put(pc.old_config / "server.toml", "old")
    assert paths.config_dir(name="server.toml") == pc.old_config
    assert paths.config_dir(name="worker.toml") == pc.root / "config"
    assert OLD_NEW_HINT in capsys.readouterr().err


# ── WM119 · WM151 · WM171 · WM188 옮기는 동안 ─────────────────────────────────


def test_wm119_while_moving_no_place_is_chosen(pc, capsys):
    mark(pc, {"phase": "moving"})
    for pick in (
        lambda: paths.config_dir(name="worker.toml"),
        paths.server_data_dir,
        paths.worker_data_dir,
        paths.state_dir,
        paths.cache_dir,
        paths.logs_dir,
        paths.keeper_log,
        submissions.state_path,
        config.user_config_dir,
        lambda: config.ServerConfig().data_dir,
        lambda: config.WorkerConfig().data_path,
    ):
        with pytest.raises(paths.Moving) as caught:
            pick()
        assert str(caught.value.line) == paths.MOVING_LINE
    assert paths.moving_state() == "moving"


def test_wm119_the_line_says_what_to_do():
    assert paths.MOVING_LINE == (
        "rcm is moving its files to %LOCALAPPDATA%\\rcm; run the Windows installer again to finish"
    )


def test_wm119_rcm_commands_stop_with_exit_1_and_make_no_file(pc, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_refused_on_windows", lambda args: None)  # PR4 가 서버 명령을 연다
    monkeypatch.setenv("RCM_SERVER", "http://127.0.0.1:9")
    monkeypatch.setenv("RCM_TOKEN", "t")
    cfg = put(pc.home.parent / "mine" / "server.toml", "[server]\n")
    mark(pc, {"phase": "moving"})
    before = snapshot(pc.home, pc.home.parent / "mine")
    for argv in (
        ["run", "demo"],
        ["token", "--config", str(cfg), "list"],
        ["worker", "--check"],
        ["init", "client", "--server", "http://127.0.0.1:9"],
        ["init", "worker"],
        ["gc", "--dry-run"],
    ):
        code, out, err = run(capsys, argv)
        assert code == 1, (argv, out, err)
        assert paths.MOVING_LINE in err, (argv, err)
        assert out == "", (argv, out)
        assert snapshot(pc.home, pc.home.parent / "mine") == before, argv
        paths.reset_notices()


def test_wm119_doctor_says_the_same_line_and_goes_on(pc, monkeypatch, capsys):
    monkeypatch.setenv("RCM_SERVER", "http://127.0.0.1:9")
    monkeypatch.setenv("RCM_TOKEN", "t")
    mark(pc, {"phase": "moving"})
    before = snapshot(pc.home)
    code, out, err = run(capsys, ["doctor", "--role", "client"])
    assert paths.MOVING_LINE in err
    assert out.startswith("rcm doctor · client")  # 보고가 이어졌다
    rows = out.splitlines()
    assert any(r.startswith("  ok  python") for r in rows), out
    assert any(r.startswith("  ok  pairing") for r in rows), out
    assert rows[-1] == f"exit {code}" and code == 3  # 서버에 닿지 못한 보고 — 막힌 것이 아니다
    assert snapshot(pc.home) == before  # 어디에도 쓰지 않았다


def test_wm151_a_marker_that_cannot_be_trusted_counts_as_moving(pc):
    bad = [
        b"",
        b"{",
        b'{"phase": "mov',
        b"[]",
        b'{"phase": 5}',
        b'{"phase": "done"}',
        b'{"phase": "moving", "names": ["..\\\\x"]}',
        b'{"phase": "moving", "names": ["C:\\\\x"]}',
        b'{"phase": "moving", "names": ["a/b"]}',
        b'{"phase": "waiting", "names": ["..\\\\x"]}',
        b'{"phase": "enabling", "names": "worker.toml"}',
        b"\xff\xfe\x00",
        b"x" * (1 << 21),
    ]
    for raw in bad:
        (pc.root).mkdir(parents=True, exist_ok=True)
        (pc.root / ".moving.json").write_bytes(raw)
        assert paths.moving_state() == "moving", raw[:40]
        with pytest.raises(paths.Moving):
            paths.config_dir()
    # 파일이 아니라 폴더가 있어도 믿지 않는다
    (pc.root / ".moving.json").unlink()
    (pc.root / ".moving.json").mkdir()
    assert paths.moving_state() == "moving"


def test_wm151_a_good_marker_is_read(pc):
    doc = {
        "names": ["worker.toml", "service", "rcm-worker", "worker.log"],
        "tasks": {"com.remote-ci-monitor.worker": True, "com.remote-ci-monitor.server": False},
    }
    for phase in ("waiting", "moving", "enabling"):
        mark(pc, {"phase": phase, **doc})
        assert paths.moving_state() == phase
    (pc.root / ".moving.json").unlink()
    assert paths.moving_state() == "none"


def test_wm151_the_closed_lists_are_what_the_installer_may_write(pc):
    # 설치기(PR9)도 이 목록을 쓴다 — 목록 밖의 이름은 `paths` 가 믿지 않는다
    assert "worker.toml" in paths.MOVE_NAMES and "client-version" in paths.MOVE_NAMES
    assert set(paths.TASK_NAMES) == {
        "com.remote-ci-monitor.server",
        "com.remote-ci-monitor.worker",
    }
    assert not [n for n in paths.MOVE_NAMES if "/" in n or "\\" in n or n in ("", ".", "..")]


@pytest.mark.parametrize(
    "doc",
    [
        {"names": ["notes.txt"]},  # 안전한 글자여도 닫힌 목록 밖이다
        {"names": ["worker.toml", "Worker.toml"]},
        {"names": ["worker.toml", 5]},
        {"names": "worker.toml"},
        {"tasks": ["com.remote-ci-monitor.worker"]},  # dict 가 아니다
        {"tasks": "com.remote-ci-monitor.worker"},
        {"tasks": {"com.example.other": True}},  # rcm 의 작업 이름이 아니다
        {"tasks": {"com.remote-ci-monitor.worker": "yes"}},
        {"tasks": {"com.remote-ci-monitor.worker": True, "..\\x": False}},
        {"tasks": None},
        {"names": None},
    ],
)
def test_wm151_a_name_or_task_outside_the_closed_lists_is_not_trusted(pc, doc):
    for phase in ("waiting", "moving", "enabling"):
        mark(pc, {"phase": phase, **doc})
        assert paths.moving_state() == "moving", (phase, doc)
        with pytest.raises(paths.Moving):
            paths.worker_data_dir()


def test_wm171_an_enabling_marker_means_the_move_is_done_and_the_new_layout_runs(pc, capsys):
    put(pc.root / "config" / "worker.toml", "new")
    put(pc.old_config / "worker.toml", "left behind")  # 둘 다 있어도 경고하지 않는다
    mark(pc, {"phase": "enabling"})
    assert paths.moving_state() == "enabling"
    assert paths.config_dir(name="worker.toml") == pc.root / "config"
    assert paths.worker_data_dir() == pc.root / "worker"
    assert paths.state_dir() == pc.root / "state"
    assert paths.cache_dir() == pc.root / "cache"
    assert paths.keeper_log() == pc.root / "logs" / "worker.log"
    assert capsys.readouterr().err == ""


def test_wm171_a_moving_marker_stops_the_commands(pc, capsys):
    mark(pc, {"phase": "moving"})
    code, _, err = run(capsys, ["init", "worker"])
    assert code == 1
    assert paths.MOVING_LINE in err


def test_wm188_a_waiting_marker_does_not_block_the_runtime(pc, capsys):
    put(pc.old_config / "worker.toml", 'server = "http://x"\n')
    mark(pc, {"phase": "waiting", "names": ["worker.toml"]})
    assert paths.moving_state() == "waiting"
    assert paths.config_dir(name="worker.toml") == pc.old_config
    assert config.user_config_dir("worker.toml") == pc.old_config
    err = capsys.readouterr().err
    assert paths.MOVING_LINE not in err
    assert "Traceback" not in err


def test_wm188_waiting_leaves_a_new_layout_alone_too(pc):
    put(pc.root / "config" / "worker.toml", "new")
    mark(pc, {"phase": "waiting"})
    assert paths.config_dir(name="worker.toml") == pc.root / "config"
    assert paths.worker_data_dir() == pc.root / "worker"


def test_the_explicit_place_wins_even_while_moving(pc, monkeypatch):
    mark(pc, {"phase": "moving"})
    monkeypatch.setenv("XDG_CONFIG_HOME", str(pc.home.parent / "mine"))
    assert paths.config_dir() == pc.home.parent / "mine" / "rcm"
    toml = put(pc.home.parent / "x.toml", '[server]\ndata_dir = "~/elsewhere"\n')
    assert config.load_server_config(toml, check_tools=False).data_dir == pc.home / "elsewhere"


def test_allow_moving_lets_doctor_choose_without_writing(pc):
    mark(pc, {"phase": "moving"})
    put(pc.old_config / "worker.toml", "old")
    with paths.allow_moving():
        assert paths.config_dir(name="worker.toml") == pc.old_config
    with pytest.raises(paths.Moving):
        paths.config_dir(name="worker.toml")


def test_moving_is_a_system_exit_so_no_except_exception_swallows_it(pc):
    mark(pc, {"phase": "moving"})
    swallowed = False
    caught = None
    try:
        try:
            paths.state_dir()
        except Exception:  # noqa: BLE001
            swallowed = True
    except paths.Moving as e:
        caught = e
    assert not swallowed
    assert caught is not None
    assert isinstance(caught, SystemExit)
    assert caught.code == paths.MOVING_LINE


# ── 새 뿌리를 쓸 수 없을 때 ──────────────────────────────────────────────────


def test_without_a_usable_localappdata_windows_uses_the_old_places(pc, monkeypatch, capsys):
    for value in (None, "", "relative\\path"):
        if value is None:
            monkeypatch.delenv("LOCALAPPDATA")
        else:
            monkeypatch.setenv("LOCALAPPDATA", value)
        assert paths.new_root() is None
        assert paths.config_dir() == pc.old_config
        assert paths.worker_data_dir() == pc.old_worker
        assert paths.moving_state() == "none"
    assert capsys.readouterr().err == ""


def test_notices_go_to_stderr_not_stdout(pc, capsys, monkeypatch):
    put(pc.old_config / "worker.toml", "old")
    paths.config_dir(name="worker.toml")
    got = capsys.readouterr()
    assert got.out == ""
    assert got.err.strip()
    buf = io.StringIO()
    monkeypatch.setattr(sys, "stderr", buf)
    paths.reset_notices()
    paths.config_dir(name="worker.toml")
    assert OLD_NEW_HINT in buf.getvalue()


def test_shown_names_the_localappdata_spelling_on_windows(pc):
    assert paths.shown("config", "client.toml") == "%LOCALAPPDATA%\\rcm\\config\\client.toml"
    assert paths.shown("server_data") == "%LOCALAPPDATA%\\rcm\\data"
    assert paths.shown("worker_data") == "%LOCALAPPDATA%\\rcm\\worker"
    assert paths.shown("state", "submissions.json") == (
        "%LOCALAPPDATA%\\rcm\\state\\submissions.json"
    )
    assert paths.shown("cache") == "%LOCALAPPDATA%\\rcm\\cache"
    assert paths.shown("logs") == "%LOCALAPPDATA%\\rcm\\logs"


# ── 템플릿 글 ─────────────────────────────────────────────────────────────────


def toml_escaped(path: Path | str) -> str:
    return str(path).replace("\\", "\\\\")


def test_wm66_the_server_template_on_windows_pins_nothing_and_names_localappdata(pc):
    text = cli.read_template("server.toml").decode("utf-8")
    for posix_spelling in ("~/.local/share", "~/.config/rcm", "~/.local/state"):
        assert posix_spelling not in text, posix_spelling
    server = tomllib.loads(text)["server"]
    assert "data_dir" not in server  # 기본 자리가 이긴다 — 새 배치와 옛 배치 가운데 paths 가 고른다
    assert toml_escaped(pc.root / "data") in text
    # 글자는 늘 Windows 모양(`\` 구분)이다 — 시험이 가짜 Windows 로 도는 POSIX 에서도 같다
    assert toml_escaped(str(pc.root / "data") + "\\worker-binaries") in text
    assert "%LOCALAPPDATA%" in text
    assert config.load_server_config(None, check_tools=False).data_dir == pc.root / "data"


def test_wm66_the_worker_and_client_templates_on_windows_name_localappdata(pc):
    worker = cli.read_template("worker.toml").decode("utf-8")
    assert "~/.local/share" not in worker
    assert toml_escaped(pc.root / "worker") in worker
    tomllib.loads(worker.replace("# data_dir", "data_dir", 1))
    client = cli.read_template("client.toml").decode("utf-8")
    assert "~/.config/rcm" not in client
    assert "%LOCALAPPDATA%" in client
    tomllib.loads(client)


def test_wm71_the_templates_are_the_packaged_bytes_on_posix(posix):
    import importlib.resources

    for name in ("server.toml", "worker.toml", "client.toml"):
        packaged = (
            importlib.resources.files("remote_ci_monitor") / "templates" / name
        ).read_bytes()
        assert cli.read_template(name) == packaged, name


def test_wm66_setup_writes_the_chosen_data_dir_into_the_windows_server_template(pc):
    template = cli.read_template("server.toml").decode("utf-8")
    assert "\ndata_dir = " not in template  # 켜진 줄은 주석이 되어 있다
    chosen = str(pc.root / "data")
    text = core_setup.server_toml(
        template, bind="127.0.0.1", port=8787, data_dir=chosen, lanes=1, advertise=None
    )
    assert tomllib.loads(text)["server"]["data_dir"] == chosen


# ── P3 1라운드: 파일마다 고르는 설정 폴더(F1) ─────────────────────────────────────


@pytest.fixture
def mixed(pc):
    """옛 배치에는 worker.toml, 새 배치에는 client.toml 만 있다(`rcm init client` 뒤)."""
    pc.old_worker_toml = put(pc.old_config / "worker.toml", 'server = "http://old:8787"\n')
    pc.new_client_toml = put(pc.root / "config" / "client.toml", 'server = "http://new:8787"\n')
    return pc


def test_wm68_a_mixed_layout_is_chosen_file_by_file(mixed, capsys):
    assert paths.config_dir(name="worker.toml") == mixed.old_config
    assert paths.config_dir(name="client.toml") == mixed.root / "config"
    assert paths.config_dir(name="server.toml") == mixed.root / "config"  # 어느 쪽에도 없다
    assert config.user_config_dir("worker.toml") == mixed.old_config
    assert "warning" not in capsys.readouterr().err  # 한 파일은 한쪽에만 있다


def test_wm68_leave_finds_the_worker_toml_where_it_is(mixed):
    assert leave._default_worker_toml() == mixed.old_worker_toml
    assert leave._default_client_toml() == mixed.new_client_toml


def test_wm68_setup_names_the_worker_toml_that_exists(mixed):
    args = SimpleNamespace(config=None)
    found = setup._why_not_main(args, None, [])
    assert found is not None
    assert str(mixed.old_worker_toml) in found[0]


def test_wm68_doctor_looks_for_each_file_in_its_own_layout(mixed):
    context = doctor.Context(
        environ={},
        discover=lambda s: [],
        ls_remote=lambda u, g, e: None,
        worker_service_path="",
    )
    run_ = doctor._Run(doctor.Options(role="worker"), context, "worker", str(mixed.home))
    assert run_.config_dirs({}, "worker.toml")[0] == mixed.old_config
    assert run_.config_dirs({}, "client.toml")[0] == mixed.root / "config"


def nameless_config_calls(tree) -> list[int]:
    """`user_config_dir` · `config_dir` 를 파일 이름 없이 부른 줄. `user_config_dir(name)` 은 첫
    자리 인자가 이름이고 `paths.config_dir(*, name=)` 은 키워드뿐이다. `None` 이어도 없는 것이다.
    `core.setup` 의 순수 함수 `config_dir(environ, ...)` 는 다른 함수라 거른다."""
    import ast

    names = ("user_config_dir", "config_dir")
    core_aliases = {
        a.asname or a.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for a in node.names
        if node.module == "remote_ci_monitor.core.setup"
        or (node.module == "remote_ci_monitor.core" and a.name == "setup")
    }
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if isinstance(fn, ast.Name) and fn.id in names:
            called, owner = fn.id, None
        elif isinstance(fn, ast.Attribute) and fn.attr in names:
            called, owner = fn.attr, fn.value
        else:
            continue
        if isinstance(owner, ast.Name) and owner.id in core_aliases:
            continue
        given = node.args[0] if node.args and called == "user_config_dir" else None
        for kw in node.keywords:
            if kw.arg == "name":
                given = kw.value
        if given is None or (isinstance(given, ast.Constant) and given.value is None):
            lines.append(node.lineno)
    return lines


def test_wm68_no_call_site_asks_for_the_config_folder_without_a_file_name():
    import ast

    src = Path(config.__file__).parent
    bare = []
    for path in sorted(src.rglob("*.py")):
        if path.name == "setup.py" and path.parent.name == "core":
            continue  # 순수 함수 `config_dir(environ, ...)` 를 정의하는 모듈이다
        tree = ast.parse(path.read_text(encoding="utf-8"))
        bare += [f"{path.name}:{n}" for n in nameless_config_calls(tree)]
    assert bare == []


@pytest.mark.parametrize(
    ("code", "flagged"),
    [
        ("config.user_config_dir()", True),
        ("p.config_dir()", True),
        ("paths.config_dir(xdg=False)", True),
        ("config.user_config_dir(name=None)", True),
        ("user_config_dir(None)", True),
        ("config.user_config_dir('worker.toml')", False),
        ("paths.config_dir(name='worker.toml')", False),
        ("core.config_dir(environ)", True),  # 이 줄의 `core` 는 들여온 적이 없는 이름이다
    ],
)
def test_wm68_the_ast_check_sees_attribute_calls_too(code, flagged):
    import ast

    assert bool(nameless_config_calls(ast.parse(code))) is flagged, code


def test_wm68_the_ast_check_skips_the_core_setup_module_only():
    import ast

    tree = ast.parse(
        "from remote_ci_monitor.core import setup as core\ncore.config_dir(environ)\n"
        "other.config_dir()\n"
    )
    assert nameless_config_calls(tree) == [3]


# ── P3 1라운드: 한 번 고른 자리 · 사람이 준 설정 · 지킴이 · golive ─────────────────────


def test_wm119_a_config_object_keeps_the_place_it_chose_first(pc):
    toml = put(pc.home.parent / "work" / "server.toml", "[server]\n")
    server = config.load_server_config(toml, check_tools=False)
    wtoml = put(pc.home.parent / "work" / "worker.toml", 'server = "http://x:8787"\n')
    worker = config.load_worker_config(wtoml)
    first = (server.data_dir, worker.data_path)
    assert first == (pc.root / "data", pc.root / "worker")
    mark(pc, {"phase": "moving"})  # 도는 도중에 설치기가 표지를 둔다
    put(pc.old_server / "x")
    put(pc.old_worker / "x")
    assert (server.data_dir, worker.data_path) == first  # 레인 스레드가 Moving 으로 끝나지 않는다
    with pytest.raises(paths.Moving):  # 새로 읽는 설정은 새로 고른다
        config.load_server_config(toml, check_tools=False)


def test_wm119_a_config_that_chose_before_the_marker_ignores_a_layout_change(pc):
    toml = put(pc.home.parent / "work" / "server.toml", "[server]\n")
    server = config.load_server_config(toml, check_tools=False)
    assert server.data_dir == pc.root / "data"
    put(pc.old_server / "x")  # 옛 자리에 파일이 생겨도 이 설정의 자리는 그대로다
    assert server.data_dir == pc.root / "data"


def test_wm70_explicit_settings_never_hint_warn_or_get_blocked(pc, capsys, monkeypatch):
    put(pc.old_config / "worker.toml", 'server = "http://x:8787"\n')  # 옛 배치만 있다
    mine = pc.home.parent / "mine"
    args = SimpleNamespace(
        config=str(mine / "worker.toml"), label=None, service_file=None, data_dir=str(mine / "d")
    )
    found = setup._where(args, setup.World(platform="win32"), "worker")
    assert found.config == mine / "worker.toml"
    assert capsys.readouterr().err == ""  # 옛 자리 안내도 경고도 없다
    mark(pc, {"phase": "moving"})
    setup._where(args, setup.World(platform="win32"), "worker")  # 막히지도 않는다
    assert capsys.readouterr().err == ""


def test_wm70_doctor_with_an_explicit_config_does_not_hint_about_the_default(
    pc, capsys, monkeypatch
):
    put(pc.old_config / "worker.toml", 'server = "http://x:8787"\n')
    monkeypatch.setattr(doctor, "PLATFORM", "win32")
    monkeypatch.setattr(doctor, "registry_paths", lambda: ("", ""))
    monkeypatch.setattr(doctor, "pick_service_file", lambda *a, **k: None)
    context = doctor.Context(
        environ=dict(os.environ),
        discover=lambda s: [],
        ls_remote=lambda u, g, e: None,
        worker_service_path="",
    )
    mine = pc.home.parent / "mine" / "worker.toml"
    for given, hint in ((str(mine), False), (None, True)):
        paths.reset_notices()
        run_ = doctor._Run(
            doctor.Options(role="worker", config=given), context, "worker", str(pc.home)
        )
        run_.windows_service_env()
        assert ("still using" in capsys.readouterr().err) is hint, given


def test_wm119_the_keeper_says_the_moving_line_before_it_returns_1(pc, capsys):
    mark(pc, {"phase": "moving"})
    code = worker_keeper.run(
        r"C:\cfg\worker.toml",
        environ=dict(os.environ),
        spawn=lambda *a, **k: pytest.fail("a moving PC must not start a worker"),
        profile_dir=lambda: str(pc.home),
    )
    assert code == 1
    assert capsys.readouterr().err.strip() == paths.MOVING_LINE


def test_wm119_release_golive_refuses_before_a_server_job_exists(pc):
    mark(pc, {"phase": "moving"})
    posts: list[str] = []

    class Client:
        server = "http://127.0.0.1:9"
        token = "t"

        def post_json(self, path, body):
            posts.append(path)
            return {"job_id": 1, "submission": {"id": "s1", "cancel_token": "tok"}}

    args = SimpleNamespace(
        plan=False,
        build_name="b",
        platform="ios",
        confirm_build_number=3,
        at=None,
        start_in=None,
        json=True,
    )
    with pytest.raises(paths.Moving):
        cli._release_golive(Client(), "demo", args)
    assert posts == []


def test_wm70_a_server_setup_with_an_explicit_data_dir_never_hints(pc, capsys):
    put(pc.old_server / "rcm.db")  # 옛 배치의 서버 데이터만 있다
    mine = pc.home.parent / "mine"
    args = SimpleNamespace(
        config=str(mine / "server.toml"),
        label=None,
        service_file=None,
        data_dir=str(mine / "data"),
        bind="127.0.0.1",
        port=8787,
        lanes=1,
        advertise=None,
        reuse_data_dir=False,
    )
    plan = setup._server(args, None, setup.World(platform="win32"), "coordinator", [])
    assert plan.config == mine / "server.toml"
    assert capsys.readouterr().err == ""  # 옛 자리 안내도 경고도 없다
    mark(pc, {"phase": "moving"})
    setup._server(args, None, setup.World(platform="win32"), "coordinator", [])  # 막히지도 않는다
    assert capsys.readouterr().err == ""


# ── P3 2라운드: 런타임이 쓰는 이름은 모두 닫힌 목록 아니면 이름 붙은 제외 목록에 ─────────────────


def test_wm151_the_closed_list_holds_the_files_the_runtime_writes_under_the_places():
    from remote_ci_monitor import client, config_lock

    wrote = {
        "config": [
            *core_setup.CONFIG_NAMES.values(),
            client.SERVER_MOVED_FILE,
            follow.PIN_FILE,
            core_setup.staged_service_dir(Path("x") / "worker.toml").name,
        ],
        "state": [submissions.STATE_FILE],
        "cache": [follow.RECORD, follow.CLIENTS_DIR, worker_binaries.CACHE_DIR],
        "logs": [paths.KEEPER_LOG, paths.KEEPER_LOG + ".1"],
        "data": ["rcm", "rcm-worker"],  # 데이터 폴더는 통째로 옮긴다 — 안의 이름은 따로 적지 않는다
    }
    missing = {
        place: [n for n in names if n not in paths.MOVE_NAMES and not paths.is_transient(n)]
        for place, names in wrote.items()
    }
    assert {k: v for k, v in missing.items() if v} == {}
    # 같은 이름이 한 번에 두 목록에 있지 않다
    assert not [n for n in paths.MOVE_NAMES if paths.is_transient(n)]
    # 잠금 · 임시 · 동적 이름은 닫힌 목록에 넣지 않고 제외 목록이 이름을 붙여 거른다
    transient = [
        config_lock.lock_path(Path("worker.toml")).name,
        submissions.STATE_FILE + ".lock",
        "helper-handover.lock",
        "helper-retired.lock",
        "left.lock",
        worker_binaries.TMP_PREFIX + "ab12",
        worker_binaries.TRASH_PREFIX + "ab12",
        "handover-replaced-0123abcd",
        "handover-failed-0123abcd",
    ]
    assert [n for n in transient if not paths.is_transient(n)] == []
    assert not paths.is_transient("worker.toml")


def test_wm151_the_task_names_equal_the_ones_setup_registers():
    assert set(paths.TASK_NAMES) == set(core_setup.STANDARD_LABELS.values())


def core_imports(tree) -> list[str]:
    """`remote_ci_monitor.core` 를 끌어오는 import — 절대 · 상대 · `from 패키지 import core`."""
    import ast

    pulled = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            pulled += [a.name for a in node.names if a.name.startswith("remote_ci_monitor.core")]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:  # `from .core import x` · `from . import core`
                inside = module == "core" or module.startswith("core.")
                if inside or (not module and any(a.name == "core" for a in node.names)):
                    pulled.append("." * node.level + module)
            elif module.startswith("remote_ci_monitor.core"):
                pulled.append(module)
            elif module == "remote_ci_monitor" and any(a.name == "core" for a in node.names):
                pulled.append(module)
    return pulled


@pytest.mark.parametrize(
    ("code", "flagged"),
    [
        ("import remote_ci_monitor.core.setup", True),
        ("from remote_ci_monitor.core.setup import X", True),
        ("from remote_ci_monitor.core import setup", True),
        ("from remote_ci_monitor import core", True),
        ("from .core import setup", True),
        ("from .core.setup import X", True),
        ("from . import core", True),
        ("from .. import core", True),
        ("from . import winapi", False),
        ("from remote_ci_monitor import winapi", False),
        ("import os", False),
    ],
)
def test_wm151_the_core_import_check_sees_every_spelling(code, flagged):
    import ast

    assert bool(core_imports(ast.parse(code))) is flagged, code


def test_wm151_paths_imports_nothing_from_core():
    import ast  # paths 가 core 를 끌어오면 `paths` 를 부르는 모든 곳이 core.setup 을 들인다

    tree = ast.parse(Path(paths.__file__).read_text(encoding="utf-8"))
    assert core_imports(tree) == []


@pytest.fixture
def writers(pc, monkeypatch):
    """진짜 쓰기 함수가 자리에 만드는 이름을 모은다 — 임시 파일 이름은 순간 나타났다 사라진다."""
    from remote_ci_monitor import winfiles

    seen: set[str] = set()
    real_replace, real_link, real_rename = os.replace, os.link, os.rename
    real_open = os.open

    def create(path):
        seen.add(Path(path).name)
        return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))

    def replace(src, dst, **kw):
        seen.update((Path(src).name, Path(dst).name))
        return real_replace(src, dst)

    def lock(path, *a, **kw):
        seen.add(Path(path).name)
        return real_open(path, os.O_RDWR | os.O_CREAT)

    def make_folder(path):
        Path(path).mkdir(parents=True)  # 이미 있으면 `FileExistsError` 다 — 진짜와 같다

    def link(src, dst, **kw):
        seen.update((Path(src).name, Path(dst).name))
        return real_link(src, dst, **kw)

    def rename(src, dst, **kw):
        seen.update((Path(src).name, Path(dst).name))
        return real_rename(src, dst, **kw)

    monkeypatch.setattr(winfiles, "create_private", create)
    monkeypatch.setattr(winfiles, "replace", replace)
    monkeypatch.setattr(os, "replace", replace)  # 따라가기 기록의 `.follow-*.tmp` 도 모은다
    # 진짜 Windows 에서만 되는 것들 — 가짜 Windows 로 도는 POSIX 에서도 같은 이름이 나오게 대신한다
    monkeypatch.setattr(winfiles, "make_private_folder", make_folder)
    monkeypatch.setattr(winfiles, "wait_lock", lock)
    monkeypatch.setattr(winfiles, "unlock", os.close)
    monkeypatch.setattr(
        follow, "_make_private", lambda p: Path(p).mkdir(parents=True, exist_ok=True)
    )
    monkeypatch.setattr(submissions, "read_private", lambda p, *a: Path(p).read_bytes())
    monkeypatch.setattr(os, "link", link)
    monkeypatch.setattr(os, "rename", rename)
    return SimpleNamespace(seen=seen, config=pc.root / "config", state=pc.root / "state")


def test_wm151_every_name_the_writers_put_in_a_place_is_listed_or_transient(writers, pc):
    from remote_ci_monitor import leave_cleanup, winfiles

    cfg = writers.config
    cfg.mkdir(parents=True)
    writers.state.mkdir(parents=True)
    cache = pc.root / "cache"
    cache.mkdir(parents=True)
    winfiles.write_private(cfg / "worker.toml", b"x")  # 설정 파일을 바꿔 쓴다
    setup.write_synced(cfg / "server.toml", b"x", 0o600)  # Windows 가지 — 덮어쓰기
    setup.write_synced(cfg / "client.toml", b"x", 0o600, exclusive=True)  # 「없을 때만」
    submissions.remember(  # 잠금 · 읽기 · 쓰기를 모두 거친다
        "http://x:8787",
        1,
        "s1",
        "tok",
        role=submissions.ROLE_CANCEL_JOB,
        path=writers.state / submissions.STATE_FILE,
    )
    follow.save_record(cache, None, server="http://x:8787", failed_at=1.0)
    # 설정 잠금 안의 마무리가 설정을 옆으로 옮겼다 지운다
    leave_cleanup._put_config_aside_and_remove(
        cfg / "worker.toml", "0" * 64, lambda _line: None, []
    )
    leftovers = {n for place in (cfg, writers.state, cache) for n in os.listdir(place)}
    names = writers.seen | leftovers
    assert {"worker.toml", "server.toml", "client.toml", "submissions.json", "follow.json"} <= names
    assert "submissions.json.lock" in names  # 잠금 파일 이름도 나타난다
    assert any(n.startswith(".follow-") and n.endswith(".tmp") for n in names)
    unknown = sorted(n for n in names if n not in paths.MOVE_NAMES and not paths.is_transient(n))
    assert unknown == []


@pytest.mark.parametrize(
    "name",
    [
        ".worker.toml.1a2b3c4d",  # winfiles.write_private 의 임시 파일
        ".client.toml.4242.1a2b3c4d.new",  # write_synced(exclusive) 의 임시 파일
        "..client.toml.4242.1a2b3c4d.new.5e6f7a8b",  # 그 임시 파일을 write_private 로 쓴 임시 파일
        ".worker.toml.rcm-left-" + "ab" * 16,  # 옮기다 만 설정
        ".follow-x1y2z3.tmp",
        "submissions.json.4242.tmp",
    ],
)
def test_wm151_the_temp_shapes_the_runtime_writes_are_transient(name):
    assert paths.is_transient(name)


@pytest.mark.parametrize(
    "name", [".gitignore", ".env", "notes.1a2b3c4d", "worker.toml", ".worker.toml.bak"]
)
def test_wm151_a_real_name_is_not_taken_for_a_temp_file(name):
    assert not paths.is_transient(name)


def test_wm119_rcm_run_refuses_before_it_talks_to_the_server(pc, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_refused_on_windows", lambda args: None)  # PR4 가 서버 명령을 연다
    mark(pc, {"phase": "moving"})
    touched: list[str] = []

    class Client:
        def __getattr__(self, name):
            touched.append(name)
            raise AssertionError(f"a moving PC must not use the client ({name})")

    monkeypatch.setattr(cli, "_client", lambda args: Client())
    code, out, err = run(capsys, ["run", "demo"])
    assert (code, out) == (1, "")
    assert paths.MOVING_LINE in err
    assert touched == []  # 서버에 아무것도 보내지 않았다
