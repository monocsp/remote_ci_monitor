"""M14 PR3 — Windows 의 기본 자리가 `%LOCALAPPDATA%\\rcm` 이다 (`docs/m14-workplan.md` §4.9).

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
    follow,
    leave_marker,
    paths,
    submissions,
    winapi,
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
    code, out, err = run(capsys, ["doctor", "--role", "client"])
    assert paths.MOVING_LINE in err + out
    assert "rcm doctor" in out or "client" in out  # 보고가 이어졌다
    assert code != 0 or out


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
    for phase in ("waiting", "moving", "enabling"):
        mark(pc, {"phase": phase, "names": ["worker.toml", "rcm-worker"], "tasks": {"a": True}})
        assert paths.moving_state() == phase
    (pc.root / ".moving.json").unlink()
    assert paths.moving_state() == "none"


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


def toml_escaped(path: Path) -> str:
    return str(path).replace("\\", "\\\\")


def test_wm66_the_server_template_on_windows_pins_nothing_and_names_localappdata(pc):
    text = cli.read_template("server.toml").decode("utf-8")
    for posix_spelling in ("~/.local/share", "~/.config/rcm", "~/.local/state"):
        assert posix_spelling not in text, posix_spelling
    server = tomllib.loads(text)["server"]
    assert "data_dir" not in server  # 기본 자리가 이긴다 — 새 배치와 옛 배치 가운데 paths 가 고른다
    assert toml_escaped(pc.root / "data") in text
    assert toml_escaped(pc.root / "data" / "worker-binaries") in text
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
