"""M17 PR7 — `%ProgramData%\\rcm\\installed.json` 과 그 폴더, 기계 전체 뮤텍스(§4.5).

위쪽 시험은 어느 OS 에서나 돈다. Windows 는 `winapi` 의 접근 목록 · 뮤텍스 함수를 가짜로 바꿔 흉내
낸다. `windows_only` 가 붙은 시험은 진짜 Windows API 를 쓴다. 건드리는 것은 `tmp_path` 뿐이다 —
진짜 `%ProgramData%` 는 환경 변수를 바꿔 가린다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import doctor, installed, winapi, winfiles

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")

ME = "S-1-5-21-1-2-3-1001"
ALIASES = {"BA": "S-1-5-32-544", "SY": "S-1-5-18", "BU": "S-1-5-32-545", "WD": "S-1-1-0"}
ADMIN_KEY = {
    "fingerprint": "SHA256:abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQ",
    "pair_id": "0123456789abcdef0123456789abcdef",
    "inserted_at": "2026-12-16T01:00:00Z",
    "expires_at": "2027-01-15T01:00:00Z",
}


class Clock:
    """손으로 미는 시계 — 진짜 기다림이 없다."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


# ── 어느 OS 에서나 도는 가짜 접근 목록과 뮤텍스 ────────────────────────────────


class Sec:
    """`winapi` 의 접근 목록 · 뮤텍스를 대신한다. 경로마다 만든 SDDL 을 기억한다."""

    def __init__(self) -> None:
        self.sddls: dict[str, str] = {}
        self.mutex_calls: list[tuple] = []
        self.wait_result = "ok"
        self.open_error: OSError | None = None
        self.moved: list[tuple[str, str]] = []


@pytest.fixture
def sec(monkeypatch) -> Sec:
    state = Sec()

    def make_folder(path, sddl):
        Path(path).mkdir()
        state.sddls[str(path)] = sddl

    def create_file(path, sddl):
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0)
        fd = os.open(path, flags)
        state.sddls[str(path)] = sddl
        return fd

    def read_sddl(target):
        try:
            return state.sddls[str(target)]
        except KeyError:
            raise OSError(0, "no access list", None, 2) from None

    def replace(src, dst, **kw):
        os.replace(src, dst)
        if str(src) in state.sddls:
            state.sddls[str(dst)] = state.sddls.pop(str(src))

    def rename(src, dst, **kw):
        os.rename(src, dst)
        state.moved.append((str(src), str(dst)))
        if str(src) in state.sddls:
            state.sddls[str(dst)] = state.sddls.pop(str(src))

    def full_sid(text):
        if text.startswith("S-1-"):
            return text
        try:
            return ALIASES[text]
        except KeyError:
            raise OSError(0, "unknown", None, 1332) from None

    def open_mutex(name, sddl):
        state.mutex_calls.append(("open", name, sddl))
        if state.open_error is not None:
            raise state.open_error
        return 77

    def wait_mutex(handle, seconds):
        state.mutex_calls.append(("wait", seconds))
        return state.wait_result

    monkeypatch.setattr(winapi, "make_folder", make_folder)
    monkeypatch.setattr(winapi, "create_file", create_file)
    monkeypatch.setattr(winapi, "read_sddl", read_sddl)
    monkeypatch.setattr(winapi, "user_sid", lambda: ME)
    monkeypatch.setattr(winapi, "full_sid", full_sid)
    monkeypatch.setattr(winapi, "open_mutex", open_mutex)
    monkeypatch.setattr(winapi, "wait_mutex", wait_mutex)
    monkeypatch.setattr(winapi, "release_mutex", lambda h: state.mutex_calls.append(("release",)))
    monkeypatch.setattr(winapi, "close_handle", lambda h: state.mutex_calls.append(("close",)))
    monkeypatch.setattr(winfiles, "replace", replace)
    monkeypatch.setattr(winfiles, "rename", rename)
    return state


@pytest.fixture
def pd(tmp_path, sec):
    """가짜 `%ProgramData%`. `env` 를 `Store` 와 `read` 에 준다."""
    root = tmp_path / "ProgramData"
    root.mkdir()
    env = {"ProgramData": str(root)}
    return SimpleNamespace(
        env=env, root=root, folder=root / "rcm", file=root / "rcm" / "installed.json"
    )


def store(pd, **kw) -> installed.Store:
    clock = Clock()
    kw.setdefault("clock", clock)
    kw.setdefault("sleep", clock.sleep)
    kw.setdefault("stamp", lambda: "20261216T010203")
    return installed.Store(pd.env, **kw)


def put(pd, sec, text: str, *, sddl: str | None = None) -> None:
    pd.folder.mkdir(exist_ok=True)
    sec.sddls.setdefault(str(pd.folder), installed.folder_sddl("BA"))
    pd.file.write_text(text, encoding="utf-8")
    sec.sddls[str(pd.file)] = sddl or installed.file_sddl("BA")


# ── 접근 목록을 읽는 순수 함수 ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "sddl",
    [
        "O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)",
        "O:SYD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FR;;;BU)",
        "O:S-1-5-32-544D:P(A;;FA;;;S-1-5-18)(A;;0x1200a9;;;WD)",
    ],
)
def test_wm161_only_system_and_administrators_may_write(sddl):
    assert installed.writers(sddl) == ()


@pytest.mark.parametrize(
    ("sddl", "who"),
    [
        (f"O:{ME}D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)", ME),  # 소유자가 사용자
        ("O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;BU)", "BU"),
        ("O:BAD:P(A;OICI;FA;;;BA)(A;;0x1301bf;;;AU)", "AU"),  # 쓰기 비트가 든 16진수
        (f"O:BAD:P(A;;FA;;;BA)(A;;FW;;;{ME})", ME),  # 데이터 쓰기도 쓰기다
        ("O:BAD:P(A;;FA;;;BA)(A;;FRFW;;;WD)", "WD"),
    ],
)
def test_wm161_anyone_else_who_can_change_it_is_named(sddl, who):
    assert who in installed.writers(sddl)


def test_wm161_an_entry_that_only_reaches_new_children_is_not_a_writer_of_the_folder_itself():
    assert installed.writers("O:BAD:P(A;OICIIO;FA;;;BA)(A;OICI;0x1200a9;;;BU)") == ()


def test_wm161_a_list_that_cannot_be_read_is_not_trusted():
    with pytest.raises(ValueError, match="access list"):
        installed.writers("garbage")


# ── 이름과 GUID 검증(WM139 · WM170) ───────────────────────────────────────────


@pytest.mark.parametrize("name", ["rcm-tcp-1", "rcm-tcp-8787", "rcm-tcp-65535", "rcm-mdns"])
def test_wm170_a_rule_name_rcm_could_have_made_is_accepted(name):
    assert installed.rule_problem(name) is None


@pytest.mark.parametrize(
    "name",
    [
        "*",
        "rcm-*",
        "rcm-tcp-70000",
        "rcm-tcp-0",
        "rcm-tcp-08787",
        "rcm-tcp-",
        "rcm-tcp-80 80",
        "rcm-mdns ",
        "rcm-mdns\n",
        "Rcm-mdns",
        "other-rule",
        "rcm 8787",
        "",
        None,
        8787,
    ],
)
def test_wm170_any_other_rule_name_is_refused(name):
    assert installed.rule_problem(name)


@pytest.mark.parametrize(
    "text",
    ["{00000000-0000-0000-0000-000000000000}", "{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}"],
)
def test_an_interface_guid_with_braces_is_accepted(text):
    assert installed.guid_problem(text) is None


@pytest.mark.parametrize(
    "text",
    ["", "*", "{1A2B}", "1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801", "{x}; calc", None, 5],
)
def test_any_other_interface_guid_is_refused(text):
    assert installed.guid_problem(text)


# ── 읽기: 믿을 수 있을 때만 ───────────────────────────────────────────────────


def test_a_missing_file_reads_as_nothing(pd):
    assert installed.read(pd.env) == {}
    assert installed.trust_problem(pd.env) is None


def test_the_file_the_elevated_side_wrote_is_read_with_its_admin_key(pd, sec):
    doc = {"v": 1, "ssh": {"admin_key": ADMIN_KEY}}
    put(pd, sec, json.dumps(doc))
    assert installed.read(pd.env) == doc
    assert installed.trust_problem(pd.env) is None


def test_the_doctor_and_ssh_offer_read_through_this_module(pd, sec, monkeypatch):
    # PR6 이 약속한 꼴(§13.9)을 이 모듈이 그대로 지킨다 — doctor 는 파일을 직접 읽지 않는다
    put(pd, sec, json.dumps({"v": 1, "ssh": {"admin_key": ADMIN_KEY}}))
    monkeypatch.setenv("ProgramData", pd.env["ProgramData"])
    got = doctor.read_installed(windows=True)
    assert got["ssh"]["admin_key"]["expires_at"] == ADMIN_KEY["expires_at"]
    assert doctor._admin_key_expiry(got) is not None
    seen = []
    monkeypatch.setattr(installed, "read", lambda environ=None: seen.append(1) or {})
    doctor.read_installed(windows=True)
    assert seen == [1]


def test_a_file_someone_else_can_replace_is_not_trusted(pd, sec):
    put(pd, sec, '{"v": 1}', sddl="O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;BU)")
    assert installed.trust_problem(pd.env)
    assert installed.read(pd.env) == {}


def test_a_folder_that_is_a_link_is_not_trusted(pd, sec):
    real = pd.root / "elsewhere"
    real.mkdir()
    (real / "installed.json").write_text('{"v": 1}', encoding="utf-8")
    try:
        os.symlink(real, pd.folder, target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic links here")
    sec.sddls[str(pd.folder)] = installed.folder_sddl("BA")
    sec.sddls[str(pd.file)] = installed.file_sddl("BA")
    assert "link" in (installed.trust_problem(pd.env) or "")
    assert installed.read(pd.env) == {}


def test_a_file_that_is_not_json_or_not_an_object_reads_as_nothing(pd, sec):
    put(pd, sec, "[1, 2")
    assert installed.read(pd.env) == {}
    put(pd, sec, "[1]")
    assert installed.read(pd.env) == {}


def test_a_read_that_fails_once_is_tried_again_once(pd, sec, monkeypatch):
    put(pd, sec, '{"v": 1}')
    real = installed._read_text
    calls = []

    def flaky(path):
        calls.append(path)
        if len(calls) == 1:
            raise PermissionError(13, "being replaced")
        return real(path)

    monkeypatch.setattr(installed, "_read_text", flaky)
    assert installed.read(pd.env) == {"v": 1}
    assert len(calls) == 2


def test_a_reader_never_takes_the_machine_wide_mutex(pd, sec):
    put(pd, sec, '{"v": 1}')
    installed.read(pd.env)
    installed.trust_problem(pd.env)
    assert sec.mutex_calls == []


# ── 폴더를 직접 만들고 믿지 않는 폴더는 옆으로(WM161 · WM186) ──────────────────


def test_wm161_the_first_run_makes_the_folder_with_a_protected_list(pd, sec):
    notes = store(pd).prepare()
    assert notes == []
    sddl = sec.sddls[str(pd.folder)]
    assert sddl.startswith("O:BAD:P") and installed.writers(sddl) == ()
    assert "BU" in sddl  # 사용자는 읽는다(WM185)


def test_wm161_a_folder_the_user_owns_is_moved_aside_and_made_again(pd, sec):
    pd.folder.mkdir()
    (pd.folder / "installed.json").write_text('{"v": 1, "planted": true}', encoding="utf-8")
    sec.sddls[str(pd.folder)] = f"O:{ME}D:P(A;OICI;FA;;;{ME})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
    notes = store(pd).prepare()
    aside = pd.root / "rcm.untrusted-20261216T010203"
    assert (aside / "installed.json").is_file()
    assert not (pd.folder / "installed.json").exists()
    assert any("rcm.untrusted-20261216T010203" in n for n in notes)
    new = sec.sddls[str(pd.folder)]
    assert new.startswith("O:BAD:P") and installed.writers(new) == ()


def test_wm161_a_link_is_moved_aside_and_what_it_points_to_is_left_alone(pd, sec):
    real = pd.root / "elsewhere"
    real.mkdir()
    (real / "keep.txt").write_text("mine", encoding="utf-8")
    try:
        os.symlink(real, pd.folder, target_is_directory=True)
    except OSError:
        pytest.skip("no symbolic links here")
    store(pd).prepare()
    assert (real / "keep.txt").read_text(encoding="utf-8") == "mine"
    assert not os.path.islink(pd.folder) and pd.folder.is_dir()
    assert os.path.islink(pd.root / "rcm.untrusted-20261216T010203")


def test_wm161_a_folder_that_can_be_trusted_stays_as_it_is(pd, sec):
    pd.folder.mkdir()
    sec.sddls[str(pd.folder)] = installed.folder_sddl("BA")
    assert store(pd).prepare() == []
    assert not list(pd.root.glob("rcm.untrusted-*"))


def test_wm161_a_list_that_cannot_be_read_counts_as_not_trusted(pd, sec):
    pd.folder.mkdir()  # sec 에 목록이 없다 — 읽으면 오류다
    notes = store(pd).prepare()
    assert (pd.root / "rcm.untrusted-20261216T010203").is_dir()
    assert notes


def test_wm186_a_folder_that_cannot_be_moved_stops_with_nothing_written(pd, sec, monkeypatch):
    pd.folder.mkdir()
    (pd.folder / "theirs.txt").write_text("x", encoding="utf-8")
    sec.sddls[str(pd.folder)] = f"O:{ME}D:P(A;OICI;FA;;;{ME})"

    def stuck(src, dst, **kw):
        raise PermissionError(13, "in use", None, 32)

    monkeypatch.setattr(winfiles, "rename", stuck)
    with pytest.raises(installed.Refused, match="nothing was written"):
        store(pd).prepare()
    assert [p.name for p in pd.folder.iterdir()] == ["theirs.txt"]
    assert not list(pd.root.glob("rcm.untrusted-*"))
    assert sec.sddls[str(pd.folder)].startswith(f"O:{ME}")  # 만들지도 않았다


def test_wm186_an_update_does_not_write_when_the_folder_was_not_prepared(pd, sec, monkeypatch):
    pd.folder.mkdir()
    sec.sddls[str(pd.folder)] = f"O:{ME}D:P(A;OICI;FA;;;{ME})"
    monkeypatch.setattr(
        winfiles, "rename", lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, "x"))
    )
    s = store(pd)
    with pytest.raises(installed.Refused):
        s.prepare()
    assert not pd.file.exists()


# ── 뮤텍스(WM183) ────────────────────────────────────────────────────────────


def test_wm183_the_mutex_is_made_for_system_and_administrators_only(pd, sec):
    store(pd).update(lambda doc: doc.update(note="x"))
    kind, name, sddl = sec.mutex_calls[0]
    assert (kind, name) == ("open", r"Global\rcm-programdata")
    assert sddl.startswith("D:P") and "SY" in sddl and "BA" in sddl
    assert "BU" not in sddl and "WD" not in sddl and "AU" not in sddl


def test_wm183_it_waits_thirty_seconds_and_lets_go_after_the_change(pd, sec):
    store(pd).update(lambda doc: doc.update(note="x"))
    assert ("wait", 30.0) in sec.mutex_calls
    kinds = [c[0] for c in sec.mutex_calls]
    assert kinds.index("release") > kinds.index("wait") and kinds[-1] == "close"
    assert json.loads(pd.file.read_text(encoding="utf-8"))["note"] == "x"


def test_wm183_a_holder_that_never_lets_go_is_named_and_nothing_is_changed(pd, sec):
    sec.wait_result = "timeout"
    changed = []
    with pytest.raises(installed.Refused) as e:
        store(pd).update(lambda doc: changed.append(1))
    assert r"Global\rcm-programdata" in str(e.value) and "30" in str(e.value)
    assert changed == [] and not pd.file.exists()
    assert ("release",) not in sec.mutex_calls  # 쥐지 못한 것은 놓지 않는다
    assert sec.mutex_calls[-1] == ("close",)


def test_wm183_a_holder_that_died_leaves_the_lock_to_us_and_the_file_is_read_again(pd, sec):
    put(pd, sec, json.dumps({"v": 1, "written_by_the_dead_holder": True}))
    sec.wait_result = "abandoned"
    seen = []
    store(pd).update(lambda doc: seen.append(dict(doc)))
    assert seen == [{"v": 1, "written_by_the_dead_holder": True}]
    assert ("release",) in sec.mutex_calls


def test_wm183_a_mutex_that_cannot_be_opened_is_named(pd, sec):
    sec.open_error = OSError(0, "Access is denied", None, 5)
    with pytest.raises(installed.Refused) as e:
        store(pd).update(lambda doc: None)
    assert r"Global\rcm-programdata" in str(e.value) and "denied" in str(e.value).lower()
    assert not pd.file.exists()


def test_wm183_the_mutex_is_let_go_when_the_change_fails(pd, sec):
    def boom(doc):
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        store(pd).update(boom)
    assert ("release",) in sec.mutex_calls and sec.mutex_calls[-1] == ("close",)
    assert not pd.file.exists()


# ── 고치기: 새 파일을 쓰고 바꾼다 ─────────────────────────────────────────────


def test_an_update_keeps_every_key_it_does_not_know(pd, sec):
    put(pd, sec, json.dumps({"v": 1, "ssh": {"admin_key": ADMIN_KEY}, "sshd": {"state": "done"}}))
    store(pd).update(lambda doc: doc.setdefault("firewall", {}).update(rules=[]))
    got = json.loads(pd.file.read_text(encoding="utf-8"))
    assert got["ssh"]["admin_key"] == ADMIN_KEY and got["sshd"] == {"state": "done"}
    assert got["firewall"] == {"rules": []} and got["v"] == 1


def test_an_update_writes_a_new_file_with_the_protected_list_and_leaves_no_temp(pd, sec):
    s = store(pd)
    s.prepare()
    s.update(lambda doc: doc.update(note="x"))
    assert sec.sddls[str(pd.file)] == installed.file_sddl("BA")
    assert installed.writers(sec.sddls[str(pd.file)]) == ()
    assert sorted(p.name for p in pd.folder.iterdir()) == ["installed.json"]


def test_a_file_of_another_version_is_refused_not_rewritten(pd, sec):
    put(pd, sec, json.dumps({"v": 2, "future": True}))
    with pytest.raises(installed.Refused, match="version"):
        store(pd).update(lambda doc: doc.update(note="x"))
    assert json.loads(pd.file.read_text(encoding="utf-8")) == {"v": 2, "future": True}


def test_a_file_that_is_not_json_is_refused_not_rewritten(pd, sec):
    put(pd, sec, "{broken")
    with pytest.raises(installed.Refused, match="installed.json"):
        store(pd).update(lambda doc: doc.update(note="x"))
    assert pd.file.read_text(encoding="utf-8") == "{broken"


def test_a_file_someone_else_can_write_is_refused_by_the_elevated_side(pd, sec):
    put(pd, sec, '{"v": 1}', sddl=f"O:BAD:P(A;;FA;;;BA)(A;;FW;;;{ME})")
    with pytest.raises(installed.Refused, match="installed.json"):
        store(pd).update(lambda doc: doc.update(note="x"))


def test_the_result_file_is_written_the_same_way(pd, sec):
    s = store(pd)
    s.prepare()
    s.write_result({"run_id": "r1", "status": "done"})
    assert (
        json.loads((pd.folder / "last-elevated.json").read_text(encoding="utf-8"))["run_id"] == "r1"
    )
    assert sec.sddls[str(pd.folder / "last-elevated.json")] == installed.file_sddl("BA")


def test_the_folder_comes_from_programdata_and_must_be_absolute():
    assert installed.folder({"ProgramData": "C:\\PD"}).name == "rcm"
    with pytest.raises(OSError, match="ProgramData"):
        installed.folder({"ProgramData": "relative"})
    with pytest.raises(OSError, match="ProgramData"):
        installed.folder({})


# ── 진짜 Windows ──────────────────────────────────────────────────────────────


def _mklink_junction(link: Path, target: Path) -> None:
    done = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True
    )
    if done.returncode != 0:
        pytest.skip(f"no junction here: {done.stdout!r}{done.stderr!r}")


@pytest.fixture
def real_pd(tmp_path):
    root = tmp_path / "ProgramData"
    root.mkdir()
    return SimpleNamespace(env={"ProgramData": str(root)}, root=root, folder=root / "rcm")


def _real_store(pd, **kw) -> installed.Store:
    me = winapi.user_sid()
    clock = Clock()
    return installed.Store(
        pd.env,
        owner=me,  # 승격 없이 도는 시험이라 소유자를 Administrators 로 줄 수 없다
        folder_extra=f"(A;OICI;FA;;;{me})",  # 시험이 폴더를 만들고 지우려고 받는 항목
        clock=clock,
        sleep=clock.sleep,
        **kw,
    )


@windows_only
def test_wm185_a_user_reads_installed_json_and_the_result_but_cannot_write_them(real_pd):
    if winapi.is_elevated():
        pytest.skip("an elevated process may write there")
    s = _real_store(real_pd)
    s.prepare()
    s.update(lambda doc: doc.setdefault("ssh", {}).update(admin_key=ADMIN_KEY))
    s.write_result({"run_id": "r1"})
    file = real_pd.folder / "installed.json"
    result = real_pd.folder / "last-elevated.json"
    assert json.loads(file.read_text(encoding="utf-8"))["ssh"]["admin_key"] == ADMIN_KEY
    assert json.loads(result.read_text(encoding="utf-8")) == {"run_id": "r1"}
    for path in (file, result):
        with pytest.raises(PermissionError):
            path.open("ab")  # 시험이 폴더에 준 항목은 지우기만 풀어 준다 — 파일 자체는 쓰지 못한다


@windows_only
def test_wm185_the_real_list_names_nobody_else_who_writes(real_pd):
    s = _real_store(real_pd)
    s.prepare()
    s.update(lambda doc: doc.update(note="x"))
    file = real_pd.folder / "installed.json"
    me = winapi.user_sid()
    assert installed.writers(winapi.read_sddl(file), allow=(me,)) == ()
    assert winfiles.replace_problem(file) is None


@windows_only
def test_wm161_a_real_junction_is_moved_aside_without_touching_its_target(real_pd):
    target = real_pd.root / "target"
    target.mkdir()
    (target / "keep.txt").write_text("mine", encoding="utf-8")
    _mklink_junction(real_pd.folder, target)
    notes = _real_store(real_pd, stamp=lambda: "T1").prepare()
    assert notes and (target / "keep.txt").read_text(encoding="utf-8") == "mine"
    assert real_pd.folder.is_dir() and not winfiles.is_reparse(real_pd.folder)
    assert winfiles.is_reparse(real_pd.root / "rcm.untrusted-T1")


@windows_only
def test_wm161_a_real_folder_with_an_open_access_list_is_moved_aside(real_pd):
    me = winapi.user_sid()
    winapi.make_folder(real_pd.folder, f"O:{me}D:P(A;OICI;FA;;;{me})(A;OICI;FA;;;BU)")
    (real_pd.folder / "planted.json").write_text("{}", encoding="utf-8")
    notes = _real_store(real_pd, stamp=lambda: "T2").prepare()
    assert notes
    assert (real_pd.root / "rcm.untrusted-T2" / "planted.json").is_file()
    assert not (real_pd.folder / "planted.json").exists()


@windows_only
def test_wm186_a_real_folder_held_open_cannot_be_moved_and_nothing_is_written(real_pd):
    real_pd.folder.mkdir()
    held = real_pd.folder / "held.txt"
    held.write_text("x", encoding="utf-8")
    with held.open("rb"):  # 열린 파일은 폴더를 옮기지 못하게 한다
        with pytest.raises(installed.Refused, match="nothing was written"):
            _real_store(real_pd, stamp=lambda: "T3").prepare()
    assert held.is_file() and not list(real_pd.root.glob("rcm.untrusted-*"))
    assert not (real_pd.folder / "installed.json").exists()


@windows_only
def test_wm183_a_real_mutex_held_by_another_thread_times_out_and_then_frees(real_pd):
    name = rf"Local\rcm-test-{uuid.uuid4().hex}"
    s = _real_store(real_pd, mutex_name=name, mutex_seconds=0.4)
    s.prepare()
    held, release, done = threading.Event(), threading.Event(), threading.Event()

    def holder():
        handle = winapi.open_mutex(name, "D:P(A;;GA;;;OW)(A;;GA;;;SY)(A;;GA;;;BA)")
        winapi.wait_mutex(handle, 5)
        held.set()
        release.wait(10)
        winapi.release_mutex(handle)
        winapi.close_handle(handle)
        done.set()

    t = threading.Thread(target=holder, daemon=True)
    t.start()
    assert held.wait(5)
    try:
        with pytest.raises(installed.Refused) as e:
            s.update(lambda doc: doc.update(note="never"))
        assert name in str(e.value)
    finally:
        release.set()
    assert done.wait(5)
    s.update(lambda doc: doc.update(note="now"))
    assert (
        json.loads((real_pd.folder / "installed.json").read_text(encoding="utf-8"))["note"] == "now"
    )
    t.join(5)


@windows_only
def test_a_real_mutex_acquired_twice_in_a_row_works(real_pd):
    name = rf"Local\rcm-test-{uuid.uuid4().hex}"
    handle = winapi.open_mutex(name, "D:P(A;;GA;;;OW)(A;;GA;;;SY)(A;;GA;;;BA)")
    try:
        assert winapi.wait_mutex(handle, 1) == "ok"
        winapi.release_mutex(handle)
        assert winapi.wait_mutex(handle, 1) == "ok"
        winapi.release_mutex(handle)
    finally:
        winapi.close_handle(handle)


@windows_only
def test_the_known_folder_for_programdata_is_asked_of_windows():
    assert Path(winapi.program_data_folder()).is_dir()
    assert Path(winapi.program_data_folder()).name.lower() == "programdata"
