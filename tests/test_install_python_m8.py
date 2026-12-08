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


# ── MED 4 · remove_service 는 rcm 서비스가 아닌 낯선 파일을 지우지 않는다 ───────
# (코디네이터 결정 2라운드: 스캔이 rcm 서비스로 알아본 사용자 자리의 파일은 준비된 사본이 없어도
#  받는다 — IN136 은 그대로다. 낯선 파일과 시스템 자리만 거절한다.)


def _prepared(home: Path, manager: str, data: bytes | None = None) -> Path:
    config = home / ".config" / "rcm" / "worker.toml"
    path = core.staged_service_dir(config) / core.service_file_name(LABEL, manager)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if data is not None else worker_service_bytes(home, manager))
    return path


def _rcm_service(home: Path, manager: str) -> Path:
    path = core.install_path(LABEL, manager, home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(worker_service_bytes(home, manager))
    return path


def _stranger(home: Path, manager: str) -> Path:
    """라벨의 자리에 있지만 rcm 서비스가 아닌 파일."""
    path = core.install_path(LABEL, manager, home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"this is somebody else's file\n")
    return path


@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_review_med4_a_file_that_is_not_an_rcm_service_is_refused_untouched(home, fake, manager):
    path = _stranger(home, manager)
    before = path.read_bytes()
    with pytest.raises(install.ServiceError, match="not written by rcm-install"):
        install.remove_service(LABEL, manager=manager)
    assert path.read_bytes() == before
    assert not any(c[0] in ("launchctl", "systemctl") and c[1] != "print" for c in fake.calls)


@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_review_med4_an_rcm_service_with_no_prepared_copy_is_taken_down(home, fake, manager):
    path = _rcm_service(home, manager)
    install.remove_service(LABEL, manager=manager)
    assert not path.exists()


def test_review_med4_an_rcm_service_that_differs_from_the_prepared_copy_is_taken_down(home, fake):
    path = _rcm_service(home, core.LAUNCHD)
    _prepared(home, core.LAUNCHD, b"the staged copy was rewritten later")
    install.remove_service(LABEL, manager=core.LAUNCHD)
    assert not path.exists()
    assert fake.words("launchctl", "bootout")


def test_review_med4_a_stranger_the_marker_lists_is_removed(home, fake):
    path = _stranger(home, core.LAUNCHD)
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


# ═════════════════════════════════════════════════════════════════════════════
# M8 PR4 — 독립 Python(§4.1 · §4.2 의 3 · 5 · 6)
# ═════════════════════════════════════════════════════════════════════════════

TARGETS = (
    "aarch64-apple-darwin",
    "x86_64-apple-darwin",
    "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu",
)
PY_BUILD, PY_VERSION = "20991231", "3.12.8"
UTILS = (
    "sh grep rm mkdir cp cat tar gzip gunzip shasum sha256sum openssl chmod ls mv sed tr head "
    "dirname basename env cut awk date ln wc sort true false"
).split()
FAKE_UNAME = (
    '#!/bin/sh\ncase "$1" in -s) echo "$FAKE_UNAME_S";; -m) echo "$FAKE_UNAME_M";; '
    '*) echo "$FAKE_UNAME_S $FAKE_UNAME_M";; esac\n'
)
FAKE_LDD = '#!/bin/sh\necho "$FAKE_LDD" >&2\nexit "${FAKE_LDD_RC:-0}"\n'
FAKE_SUDO = '#!/bin/sh\necho "sudo $*" >> "$FAKE_LOG"\nexit 1\n'
FAKE_TAR = '#!/bin/sh\necho "tar $*" >> "$FAKE_LOG"\nexec "$REAL_TAR" "$@"\n'
PY_WRAPPER = r"""#!/bin/sh
case "$*" in
  *install.bootstrap*)
    echo "bootstrap-standalone $RCM_INSTALL_STANDALONE|$RCM_INSTALL_PY_VERSION|\
$RCM_INSTALL_PY_TARGET" >> "$FAKE_LOG"
    if [ -x "$RCM_INSTALL_STANDALONE/bin/python3" ]; then
      echo "STANDALONE_PRESENT" >> "$FAKE_LOG"
    fi
    exit "${FAKE_BOOT_RC:-0}";;
esac
exec "$REAL_PYTHON" "$@"
"""
OLD_PYTHON = (
    '#!/bin/sh\ncase "$*" in *version_info*) exit 1;; esac\n'
    'echo "old-python-ran $*" >> "$FAKE_LOG"\nexit 1\n'
)
SHIM = '#!/bin/sh\necho "SHIM-RAN $*" >> "$FAKE_LOG"\nexit 1\n'


def make_tarball(path: Path) -> str:
    import hashlib
    import io
    import tarfile

    with tarfile.open(path, "w:gz") as tar:
        for name, data, mode in (
            ("python/bin/python3", PY_WRAPPER.encode(), 0o755),
            ("python/lib/note.txt", b"stand-in\n", 0o644),
        ):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PyBox(sh_tests.Box):
    """PATH 에 Python 이 없는 상자 — 가짜 `uname` · `ldd` · `sudo` 와 쓸 도구들의 링크뿐이다."""

    def __init__(
        self, tmp_path: Path, *, system: str = "Linux", machine: str = "x86_64", digest=None
    ) -> None:
        import shutil

        tmp_path.mkdir(parents=True, exist_ok=True)
        super().__init__(tmp_path)
        (self.bin / "python3").unlink()
        for name in UTILS:
            found = shutil.which(name)
            if found and not (self.bin / name).exists():
                (self.bin / name).symlink_to(found)
        for name, body in (
            ("uname", FAKE_UNAME),
            ("ldd", FAKE_LDD),
            ("sudo", FAKE_SUDO),
            ("tar", FAKE_TAR),
        ):
            path = self.bin / name
            if path.is_symlink() or path.exists():
                path.unlink()
            path.write_text(body)
            path.chmod(0o755)
        curl = self.bin / "curl"
        curl.write_text(
            sh_tests.FAKE_CURL.replace(
                '  */releases/tags/*) src="$FAKE_JSON";;',
                '  *python-build-standalone*) src="$FAKE_PYTAR";;\n'
                '  */releases/tags/*) src="$FAKE_JSON";;',
            )
        )
        self.pytar = tmp_path / "python.tar.gz"
        self.good = make_tarball(self.pytar)
        stamped = self.script.read_text()
        stamped = stamped.replace("@PY_BUILD@", PY_BUILD).replace("@PY_VERSION@", PY_VERSION)
        for target in TARGETS:
            stamped = stamped.replace(f"@PY_SHA256_{target}@", digest or self.good)
        self.script.write_text(stamped)
        self.env.update(
            {
                "PATH": str(self.bin),
                "FAKE_UNAME_S": system,
                "FAKE_UNAME_M": machine,
                "FAKE_LDD": "ldd (GNU libc) 2.36",
                "FAKE_PYTAR": str(self.pytar),
                "REAL_TAR": shutil.which("tar") or "/usr/bin/tar",
            }
        )

    def sudo_calls(self) -> list[str]:
        return [c for c in self.calls() if c.startswith("sudo ")]

    def tmp_left(self) -> list[str]:
        return sorted(p.name for p in self.tmpdir.iterdir())


def test_in117_an_old_system_python_is_not_used_a_standalone_one_is(tmp_path):
    # IN117 — Debian 12 모양: PATH 의 python3 가 3.11.2
    box = PyBox(tmp_path)
    old = box.bin / "python3"
    old.write_text(OLD_PYTHON)
    old.chmod(0o755)
    done = box.run()
    assert done.returncode == 0, text(done)
    log = box.calls()
    assert not any(c.startswith("old-python-ran") for c in log)
    boot = [c for c in log if c.startswith("bootstrap-standalone ")]
    assert len(boot) == 1 and boot[0].endswith(f"|{PY_VERSION}|x86_64-unknown-linux-gnu"), log
    assert box.sudo_calls() == []


def test_in44_the_command_line_tools_shim_is_never_run_on_macos(tmp_path):
    # IN44
    box = PyBox(tmp_path, system="Darwin", machine="arm64")
    shim_dir = tmp_path / "shim"
    shim_dir.mkdir()
    shim = shim_dir / "python3"
    shim.write_text(SHIM)
    shim.chmod(0o755)
    box.env["PATH"] = f"{shim_dir}:{box.bin}"
    box.env["RCM_INSTALL_CLT_SHIM"] = str(shim)
    done = box.run()
    assert done.returncode == 0, text(done)
    assert not any("SHIM-RAN" in c for c in box.calls())
    asked = [c for c in box.curls() if "python-build-standalone" in c]
    assert len(asked) == 1 and "aarch64-apple-darwin" in asked[0]
    boot = [c for c in box.calls() if c.startswith("bootstrap-standalone ")]
    assert boot and boot[0].endswith("|aarch64-apple-darwin")
    assert box.sudo_calls() == []


def test_in86_a_standalone_python_with_the_wrong_digest_is_never_unpacked(tmp_path):
    # IN86
    box = PyBox(tmp_path, digest="0" * 64)
    done = box.run()
    assert done.returncode == 1, text(done)
    assert "does not match this release's checksum — nothing was installed" in text(done)
    assert not any(c.startswith("tar ") for c in box.calls())
    assert box.bootstrap_calls() == [] and box.sudo_calls() == []
    assert box.home_files() == [] and box.tmp_left() == []


@pytest.mark.parametrize(
    ("machine", "ldd", "rc"),
    [("armv7l", "ldd (GNU libc) 2.36", 0), ("x86_64", "musl libc (x86_64)", 1)],
)
def test_in87_a_machine_without_a_standalone_build_says_which_and_downloads_nothing(
    tmp_path, machine, ldd, rc
):
    # IN87
    box = PyBox(tmp_path, machine=machine)
    done = box.run(FAKE_LDD=ldd, FAKE_LDD_RC=str(rc))
    assert done.returncode == 1, text(done)
    assert "no Python build for" in text(done)
    assert "Python 3.11.4 or newer" in text(done)
    assert box.curls() == [] and box.sudo_calls() == [] and box.bootstrap_calls() == []
    assert box.tmp_left() == []


def test_in113_the_script_never_calls_sudo_even_when_it_fetches_a_python(tmp_path):
    # IN113 — 독립 Python 받기를 지나 wheel 받기에서 실패해도 그렇다
    ok = PyBox(tmp_path / "ok")
    assert ok.run().returncode == 0
    assert ok.sudo_calls() == []
    bad = PyBox(tmp_path / "bad")
    done = bad.run(FAKE_WHEEL="")
    assert done.returncode == 1, text(done)
    assert bad.sudo_calls() == [] and bad.tmp_left() == []


def test_in151_sh_waits_for_the_child_and_the_standalone_python_is_there_while_it_runs(tmp_path):
    # IN151 (sh 쪽) — 자식이 도는 동안 임시 폴더의 Python 이 있고 끝난 뒤에는 폴더가 없다
    box = PyBox(tmp_path)
    done = box.run()
    assert done.returncode == 0, text(done)
    assert "STANDALONE_PRESENT" in box.calls()
    assert box.tmp_left() == []


def standalone_source(rig: Rig) -> Path:
    src = rig.tmp / "tmp-from-sh" / "python"
    (src / "bin").mkdir(parents=True)
    (src / "bin" / "python3").write_text("#!/bin/sh\n")
    (src / "bin" / "python3").chmod(0o755)
    (src / "lib").mkdir()
    (src / "lib" / "libpy.so").write_text("lib")
    (src / "lib" / "link").symlink_to("libpy.so")
    return src


def use_standalone(rig: Rig, src: Path, running: Path | None = None) -> None:
    rig.env.python = str((running or src) / "bin" / "python3")
    rig.env.environ.update(
        {
            "RCM_INSTALL_STANDALONE": str(src),
            "RCM_INSTALL_PY_VERSION": PY_VERSION,
            "RCM_INSTALL_PY_TARGET": "x86_64-unknown-linux-gnu",
        }
    )


def test_in151_py_copies_the_standalone_python_and_builds_the_venv_from_the_copy(rig, monkeypatch):
    # IN151 (py 쪽)
    src = standalone_source(rig)
    use_standalone(rig, src)
    made: list[tuple[str, list[str]]] = []
    renames: list[tuple[str, str]] = []
    original = rig.env.build_venv
    real_rename = os.rename

    def spy_build(root, version, wheel, python):
        made.append((python, [str(p) for p in (root / "python").iterdir()]))
        original(root, version, wheel, python)

    def spy_rename(a, b, *args, **kw):
        renames.append((str(a), str(b)))
        return real_rename(a, b, *args, **kw)

    rig.env.build_venv = spy_build
    monkeypatch.setattr(os, "rename", spy_rename)
    assert rig.run() == 0, rig.text()
    dest = rig.root / "python" / f"{PY_VERSION}-x86_64-unknown-linux-gnu"
    assert made[0][0] == str(dest / "bin" / "python3")
    assert made[0][0] != rig.env.python
    assert renames == [(str(rig.root / "python" / f".tmp-{os.getpid()}"), str(dest))]
    assert (dest / "lib" / "link").is_symlink()
    assert not any(".tmp-" in p for p in made[0][1])
    marker = install.read_marker(rig.root)
    assert marker is not None and marker.python == str(dest)


def test_in151_a_standalone_folder_that_is_not_the_running_python_is_refused(rig):
    # IN151 — 환경 변수가 다른 폴더를 가리키면 복사하지 않는다
    other = rig.tmp / "elsewhere"
    (other / "bin").mkdir(parents=True)
    (other / "bin" / "python3").write_text("x")
    use_standalone(rig, other, running=rig.tmp / "somewhere-else")
    assert rig.run() == 1
    assert "not the Python that is running" in rig.text()
    assert not (rig.root / "python").exists()


def test_the_standalone_python_an_old_version_used_is_pruned_but_a_used_one_stays(rig):
    # §4.1 — venv 의 `pyvenv.cfg` 가 가리키는 독립 Python 폴더는 지우지 않는다
    root = rig.root
    for name in ("3.11.9-t", "3.12.8-t", "3.13.1-t"):
        (root / "python" / name / "bin").mkdir(parents=True)
    venv = root / "versions" / "9.9.9" / "venv"
    venv.mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text(f"home = {root / 'python' / '3.12.8-t' / 'bin'}\n")
    install.prune_python(root, keep=str(root / "python" / "3.13.1-t"))
    assert sorted(p.name for p in (root / "python").iterdir()) == ["3.12.8-t", "3.13.1-t"]
