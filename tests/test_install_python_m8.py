"""M8 PR4 — 독립 Python 과 설치 프로그램의 Python 쪽(docs/m8-workplan.md §4.1 · §4.2 의 3 · 5 · 6).

앞 절은 M8 PR3 검증(`review-m8pr3`)이 찾은 것의 회귀 시험이다. 바깥 세계는 모두 대역이다:
서비스 관리자(`install.SYSTEM`), 가짜 `curl` · `uname` · `ldd`, 진짜 `sh`. 진짜 서비스 · 망 ·
sudo 에 닿지 않는다.
"""
# ruff: noqa: F811 — 다른 시험 파일의 고정물을 이름으로 가져온다

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

import test_install_script_m8 as sh_tests
from remote_ci_monitor import install
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import setup as core
from test_install_m8 import Rig
from test_install_script_m8 import box, text  # noqa: F401 — 고정물
from test_install_service_m8 import (  # noqa: F401 — 고정물
    GUI,
    LABEL,
    _no_real_manager,
    fake,
    home,
    worker_service_bytes,
)


@pytest.fixture
def rig(tmp_path, monkeypatch) -> Rig:
    return Rig(tmp_path, monkeypatch)


# ═════════════════════════════════════════════════════════════════════════════
# M8 PR3 검증의 고침(review-m8pr3)
# ═════════════════════════════════════════════════════════════════════════════


def _server_config(tmp: Path) -> Path:
    data = tmp / "data"
    data.mkdir(exist_ok=True)
    config = tmp / "server.toml"
    config.write_text(f'[server]\ndata_dir = "{data}"\n', encoding="utf-8")
    return config


def test_review_high1_a_missing_database_is_unknown_not_idle(tmp_path):
    assert install._real_jobs_running(_server_config(tmp_path)) is None


def test_review_high1_a_corrupt_database_is_unknown_not_idle(tmp_path):
    config = _server_config(tmp_path)
    (tmp_path / "data" / "rcm.sqlite3").write_bytes(b"this is not a database" * 50)
    assert install._real_jobs_running(config) is None


def test_review_high1_a_database_without_the_jobs_table_is_unknown(tmp_path):
    config = _server_config(tmp_path)
    con = sqlite3.connect(tmp_path / "data" / "rcm.sqlite3")
    con.execute("CREATE TABLE other (x)")
    con.commit()
    con.close()
    assert install._real_jobs_running(config) is None


def test_review_high1_an_empty_real_store_has_no_running_jobs(tmp_path):
    from remote_ci_monitor.store import Store

    config = _server_config(tmp_path)
    Store(tmp_path / "data" / "rcm.sqlite3").close()
    assert install._real_jobs_running(config) is False


@pytest.mark.parametrize("state", ["running", "uploading", "cancelling"])
def test_review_high1_every_active_busy_state_counts(tmp_path, state):
    config = _server_config(tmp_path)
    con = sqlite3.connect(tmp_path / "data" / "rcm.sqlite3")
    con.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, state TEXT)")
    con.execute("INSERT INTO jobs (state) VALUES (?)", (state,))
    con.commit()
    con.close()
    assert install._real_jobs_running(config) is True


def test_review_high1_remove_refuses_when_it_cannot_tell_whether_jobs_run(rig):
    rig.role = "coordinator-worker"
    assert rig.run() == 0, rig.text()
    rig.env.jobs_running = lambda config: None
    rig.manager.calls.clear()
    assert rig.run("--remove") == 1
    assert "cannot tell whether jobs are running" in rig.text()
    assert not rig.manager.calls
    assert rig.root.exists() and core.install_path(LABEL, core.LAUNCHD, rig.home).exists()


# ── MED 4 · remove_service 는 설치 프로그램의 파일만 ─────────────────────────


def _prepared(home: Path, manager: str, data: bytes | None = None) -> Path:
    config = home / ".config" / "rcm" / "worker.toml"
    path = core.staged_service_dir(config) / core.service_file_name(LABEL, manager)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if data is not None else worker_service_bytes(home, manager))
    return path


def _foreign(home: Path, manager: str) -> Path:
    path = core.install_path(LABEL, manager, home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(worker_service_bytes(home, manager))
    return path


@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_review_med4_a_service_file_nobody_prepared_is_refused_untouched(home, fake, manager):
    path = _foreign(home, manager)
    before = path.read_bytes()
    (home / ".config" / "rcm" / "service").mkdir(parents=True, exist_ok=True)
    with pytest.raises(install.ServiceError, match="not written by rcm-install"):
        install.remove_service(LABEL, manager=manager)
    assert path.read_bytes() == before
    assert not any(c[0] in ("launchctl", "systemctl") and c[1] != "print" for c in fake.calls)


def test_review_med4_a_file_that_differs_from_the_prepared_copy_is_refused(home, fake):
    path = _foreign(home, core.LAUNCHD)
    _prepared(home, core.LAUNCHD, b"another file")
    with pytest.raises(install.ServiceError, match="not written by rcm-install"):
        install.remove_service(LABEL, manager=core.LAUNCHD)
    assert path.exists()


@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_review_med4_a_file_equal_to_the_prepared_copy_is_removed(home, fake, manager):
    path = _foreign(home, manager)
    _prepared(home, manager)
    install.remove_service(LABEL, manager=manager)
    assert not path.exists()


def test_review_med4_a_path_the_marker_lists_is_removed(home, fake):
    path = _foreign(home, core.LAUNCHD)
    root = home / ".local" / "share" / ci.ROOT_NAME
    root.mkdir(parents=True)
    marker = ci.Marker(root=str(root))
    marker.add_file(path, "service")
    install.write_marker(root, marker)
    install.remove_service(LABEL, manager=core.LAUNCHD)
    assert not path.exists()


# ── MED 5 · enable 이 실패하면 알린다 ────────────────────────────────────────


def _staged_plain(tmp_path: Path, home: Path, manager: str) -> Path:
    path = tmp_path / "staged" / core.service_file_name(LABEL, manager)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(worker_service_bytes(home, manager))
    return path


def test_review_med5_a_failed_launchctl_enable_is_an_error(home, fake, tmp_path):
    fake.fail[f"launchctl enable {GUI}/{LABEL}"] = (1, "enable failed")
    with pytest.raises(install.ServiceError, match="enable"):
        install.register_service(
            _staged_plain(tmp_path, home, core.LAUNCHD), label=LABEL, manager=core.LAUNCHD
        )
    assert not fake.words("launchctl", "bootstrap")


def test_review_med5_a_failed_systemctl_enable_is_an_error(home, fake, tmp_path):
    fake.fail["systemctl --user enable"] = (1, "Failed to enable unit")
    with pytest.raises(install.ServiceError, match="enable"):
        install.register_service(
            _staged_plain(tmp_path, home, core.SYSTEMD), label=LABEL, manager=core.SYSTEMD
        )


# ── LOW 6 · 링크가 이 설치 자리의 것인지는 경로 마디로 ──────────────────────


def test_review_low6_a_link_into_a_sibling_folder_with_the_same_prefix_is_not_ours(rig):
    other = rig.root.parent / (rig.root.name + "-other") / "current" / "bin" / "rcm"
    other.parent.mkdir(parents=True)
    other.write_text("x")
    link = rig.home / ".local" / "bin" / "rcm"
    link.parent.mkdir(parents=True)
    link.symlink_to(other)
    assert rig.run() == 0, rig.text()
    assert os.readlink(link) == str(other)
    assert str(link) in rig.text()


def test_review_low6_remove_leaves_a_link_into_a_sibling_folder_alone(rig):
    assert rig.run() == 0, rig.text()
    link = rig.home / ".local" / "bin" / "rcm"
    other = rig.root.parent / (rig.root.name + "-other") / "bin" / "rcm"
    other.parent.mkdir(parents=True)
    other.write_text("x")
    link.unlink()
    link.symlink_to(other)
    assert rig.run("--remove") == 0, rig.text()
    assert link.is_symlink() and os.readlink(link) == str(other)


# ── LOW 8 · 9 — sh 의 정리 trap 과 인자 · curl 의 리다이렉트 ────────────────


def test_review_low8_the_cleanup_trap_is_set_before_the_temporary_folder_exists():
    body = sh_tests.script_text()
    trap = body.index("trap cleanup")
    made = min(i for i in (body.find("mktemp -d"), body.find('mkdir "$RCM_TMP"')) if i >= 0)
    assert trap < made, "an interrupt between the two leaves the folder behind"


def test_review_low8_an_argument_with_a_newline_reaches_python_whole(box):
    py = box.bin / "python3"
    py.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        '  *install.bootstrap*) shift 3; printf \'%s\\0\' "$@" > "$FAKE_ARGS"; exit 0;;\n'
        "esac\n"
        'exec "$REAL_PYTHON" "$@"\n'
    )
    py.chmod(0o755)
    args_file = box.tmp / "args.bin"
    done = box.run("--role", "worker", "--pool", "a\nb c", FAKE_ARGS=str(args_file))
    assert done.returncode == 0, text(done)
    got = args_file.read_bytes().split(b"\0")[:-1]
    assert got[1:] == [b"--role", b"worker", b"--pool", b"a\nb c"]


def test_review_low9_every_download_refuses_a_redirect_to_plain_http(box):
    real = box.bin / "curl"
    (box.bin / "curl.real").write_text(real.read_text())
    (box.bin / "curl.real").chmod(0o755)
    real.write_text(
        '#!/bin/sh\necho "curlargs $*" >> "$FAKE_LOG"\nexec "$(dirname "$0")/curl.real" "$@"\n'
    )
    real.chmod(0o755)
    done = box.run()
    assert done.returncode == 0, text(done)
    seen = [c for c in box.calls() if c.startswith("curlargs ")]
    assert len(seen) == 2
    assert all("--proto-redir =https" in c for c in seen), seen
