"""M17 PR9b 1라운드 — 관리자 키 파일(A5 A6 A7 A9 A11, Codex H5 H6 H8 MED-2 MED-14, Sonnet F7 F9).

진짜 `win_real.Keys` 가 `tmp_path` 의 진짜 파일을 만진다. 접근 목록과 사용자 SID 를 읽고 쓰는 줄만
가짜다(PR7 의 `make_sec`).
"""

from __future__ import annotations

import builtins
from datetime import UTC, datetime

import pytest

from m17_pr7_support import ME, make_pd, make_sec
from m17_pr9_support import KEY, PAIR, KeyWorld
from remote_ci_monitor import admin_key, elevated, win_real, winapi
from remote_ci_monitor.core import sshfiles as sf
from test_m17_pr7_elevated import go, request
from test_m17_pr9_elevated import World

USER = "fm_"
FINAL = "O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)"


def the_key(**kw) -> admin_key.Key:
    args = {
        "public_key": KEY,
        "fingerprint": sf.key_fingerprint(KEY),
        "server": "http://main:8787",
        "user": USER,
        "pair_id": PAIR,
    }
    args.update(kw)
    return admin_key.Key(**args)


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def ssh(tmp_path, sec, monkeypatch):
    """가짜 `%ProgramData%\\ssh` — 접근 목록은 믿을 만한 것으로 놓인 폴더."""
    data = tmp_path / "ProgramData"
    folder = data / "ssh"
    folder.mkdir(parents=True)
    sec.sddls[str(folder)] = "O:SYD:PAI(A;;FA;;;SY)(A;;FA;;;BA)(A;OICI;0x1200a9;;;AU)"
    monkeypatch.setattr(winapi, "program_data_folder", lambda: str(data))
    monkeypatch.setattr(win_real, "_is_reparse", lambda path: False)
    monkeypatch.setattr(win_real, "_has_console", lambda: True)  # 승격된 콘솔에서 「예」
    monkeypatch.setattr(builtins, "input", lambda prompt="": "y")
    return folder


# ── A5: 접근 목록 읽기 ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("sddl", "want"),
    [
        ("O:BAD:PAI(A;;FA;;;SY)(A;;FA;;;BA)", True),
        ("O:SYD:P(A;;GA;;;SY)(A;;GA;;;BA)", True),
        ("O:BAD:P(A;;0x1f01ff;;;SY)(A;;0x1f01ff;;;BA)", True),
        ("O:S-1-5-21-1-2-3-1001D:P(A;;FA;;;SY)(A;;FA;;;BA)", False),
        ("D:P(A;;FA;;;SY)(A;;FA;;;BA)", False),
        ("O:BAD:P(A;;FR;;;SY)", False),
        ("O:BAD:P(A;;FA;;;SY)", False),
        ("O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;S-1-5-21-1-2-3-1001)", False),
        ("O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(OA;;FA;1234;;WD)", False),
        ("O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FR;;;BU)", False),
        ("O:BAD:(A;;FA;;;SY)(A;;FA;;;BA)", False),
        ("O:BAD:P(D;;FA;;;SY)(A;;FA;;;BA)", False),
    ],
    ids=[
        "inherited flag",
        "system owner and GA",
        "hex mask",
        "user owner",
        "no owner",
        "read-only system only",
        "no administrators",
        "extra user",
        "unparsed ace",
        "extra readers",
        "inheriting",
        "deny first",
    ],
)
def test_r2_h5_the_key_files_access_list_must_be_exactly_system_and_administrators_wm176(
    sddl, want
):
    assert win_real.acl_only_trusted(sddl) is want


# ── A5: 폴더와 파일을 쓰기 전에 본다 · 임시 파일로 바꿔 놓는다 ─────────────────


def test_r2_h5_the_key_file_is_made_with_its_final_access_list_and_swapped_in_wm176(ssh, sec):
    path = ssh / "administrators_authorized_keys"
    path.write_bytes(b"ssh-ed25519 other-key someone\n")
    sec.sddls[str(path)] = (
        FINAL  # 믿을 만한 접근 목록의 옛 파일(사용자 소유 파일은 P2-6 이 읽지 않는다)
    )
    keys = win_real.Keys(SimpleWorld())
    res = admin_key.apply(keys, the_key())
    assert res.ok, res.lines
    assert sec.sddls[str(path)] == win_real.KEY_FILE_SDDL
    assert path.read_bytes().startswith(b"ssh-ed25519 other-key someone\n")
    assert [p.name for p in ssh.iterdir()] == ["administrators_authorized_keys"]


@pytest.mark.parametrize(
    "folder_sddl",
    [
        "O:S-1-5-21-1-2-3-1001D:PAI(A;;FA;;;SY)(A;;FA;;;BA)",
        "O:BAD:PAI(A;;FA;;;SY)(A;;FA;;;BA)(A;OICI;FA;;;S-1-5-21-1-2-3-1001)",
        "O:BAD:PAI(A;;FA;;;SY)(A;;FA;;;BA)(A;OICI;0x1301bf;;;BU)",
    ],
    ids=["user owns the folder", "user may write", "users may write"],
)
def test_r2_h5_a_folder_a_user_can_write_is_refused_before_anything_is_written_wm176(
    ssh, sec, folder_sddl
):
    sec.sddls[str(ssh)] = folder_sddl
    world = SimpleWorld()
    res = admin_key.apply(win_real.Keys(world), the_key())
    assert not res.ok and res.changed == [] and "folder" in " ".join(res.lines)
    assert not (ssh / "administrators_authorized_keys").exists()


def test_r2_h5_a_folder_that_is_a_reparse_point_is_refused_wm176(ssh, monkeypatch):
    monkeypatch.setattr(win_real, "_is_reparse", lambda path: True)
    res = admin_key.apply(win_real.Keys(SimpleWorld()), the_key())
    assert not res.ok and res.changed == []


def test_r2_h5_a_missing_folder_is_refused_not_created_wm176(tmp_path, sec, monkeypatch):
    monkeypatch.setattr(winapi, "program_data_folder", lambda: str(tmp_path / "none"))
    res = admin_key.apply(win_real.Keys(SimpleWorld()), the_key())
    assert not res.ok and res.changed == []


# ── A6: 다른 줄은 바이트 그대로 ───────────────────────────────────────────────


def test_r2_f7_other_lines_keep_their_bytes_crlf_included_wm167(ssh, sec):
    path = ssh / "administrators_authorized_keys"
    other = b"# my keys\r\nssh-ed25519 AAAAother me@laptop\r\n"
    path.write_bytes(other)
    sec.sddls[str(path)] = FINAL
    res = admin_key.apply(win_real.Keys(SimpleWorld()), the_key())
    assert res.ok, res.lines
    assert path.read_bytes().startswith(other)
    assert path.read_bytes().count(b"rcm-managed") == 1


def test_r2_f7_a_file_that_is_not_utf8_stops_with_a_line_and_changes_nothing_wm167(ssh, sec):
    path = ssh / "administrators_authorized_keys"
    path.write_bytes(b"\xff\xfe broken\n")
    sec.sddls[str(path)] = FINAL
    res = admin_key.apply(win_real.Keys(SimpleWorld()), the_key())
    assert not res.ok and res.changed == [] and res.lines
    assert path.read_bytes() == b"\xff\xfe broken\n"


def test_r2_m14_the_removal_takes_the_recorded_pair_not_the_first_rcm_looking_line_wm157():
    other = "b" * 32
    when = datetime(2027, 1, 1, tzinfo=UTC)
    mine = sf.authorized_line(KEY, PAIR, when)
    theirs = sf.authorized_line(KEY, other, when)
    world = KeyWorld(f"{theirs}\n{mine}\n")
    res = admin_key.remove(world, pair_id=PAIR)
    assert res.ok, res.lines
    assert world.text == f"{theirs}\n"


# ── A9: 확인은 닫힌 채로 실패한다 ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("answer", "want"),
    [("", True), ("y", True), ("Yes", True), ("n", False), ("maybe", False), ("yy", False)],
)
def test_r2_h8_only_a_clear_yes_confirms_the_key_wm167(ssh, monkeypatch, answer, want):
    keys = win_real.Keys(SimpleWorld())
    monkeypatch.setattr(win_real, "_has_console", lambda: True)
    monkeypatch.setattr(builtins, "input", lambda prompt="": answer)
    assert keys.confirm("put it in?") is want


@pytest.mark.parametrize("error", [EOFError(), OSError("closed")], ids=["eof", "io"])
def test_r2_h8_a_prompt_that_cannot_be_read_is_a_no_wm167(ssh, monkeypatch, error):
    keys = win_real.Keys(SimpleWorld())
    monkeypatch.setattr(win_real, "_has_console", lambda: True)

    def broken(prompt=""):
        raise error

    monkeypatch.setattr(builtins, "input", broken)
    assert keys.confirm("put it in?") is False


def test_r2_h8_no_console_is_a_no_wm167(ssh, monkeypatch):
    monkeypatch.setattr(win_real, "_has_console", lambda: False)
    monkeypatch.setattr(builtins, "input", lambda prompt="": "y")
    assert win_real.Keys(SimpleWorld()).confirm("put it in?") is False


# ── A11: 쓴 것은 바로 장부에 ──────────────────────────────────────────────────


def test_r2_med2_a_write_that_succeeded_is_in_the_ledger_even_when_the_acl_check_fails_wm176():
    world = KeyWorld("")

    def broken():
        raise OSError(5, "access denied")

    world.protected = broken
    res = admin_key.apply(world, the_key())
    assert not res.ok
    assert res.changed, "the key file was written; the ledger must say so"


def test_r2_med2_a_read_back_that_fails_after_the_write_is_in_the_ledger_wm176():
    world = KeyWorld("")
    reads = iter([None])

    def read():
        try:
            return next(reads)
        except StopIteration:
            raise OSError(5, "access denied") from None

    world.read = read
    res = admin_key.apply(world, the_key())
    assert not res.ok and res.changed


# ── A7: 승격한 계정이 다르면 키에 손대지 않는다 ───────────────────────────────


def test_r2_h6_an_installer_request_with_a_key_from_another_account_changes_nothing_wm178(
    tmp_path, sec
):
    pd = make_pd(tmp_path)
    other = "S-1-5-21-1-2-3-2002"
    world = World(sid=other)
    spec = elevated.AdminKeySpec(
        action="set",
        public_key=KEY,
        fingerprint=sf.key_fingerprint(KEY),
        server="http://main:8787",
        user=USER,
        pair_id=PAIR,
    )
    out = go(pd, world, request(admin_key=spec, user_sid=ME))
    assert out.code == 1, out.lines
    assert not pd.file.exists() or "worker_sid" not in pd.file.read_text("utf-8")


class SimpleWorld:
    """`Keys` 가 들고만 있는 승격 세계 — 이 시험들은 부르지 않는다."""


# ── A10: 기록의 ssh.admin_key 꼴 ──────────────────────────────────────────────

from remote_ci_monitor import installed  # noqa: E402

GOOD_KEY = {
    "fingerprint": "SHA256:" + "A" * 43,
    "pair_id": "ab" * 16,
    "inserted_at": "2026-12-21T03:00:00Z",
    "expires_at": "2027-01-20T03:00:00Z",
}


def _doc(**changes):
    return {"ssh": {"admin_key": {**GOOD_KEY, **changes}}}


def test_r2_med1_a_well_formed_admin_key_record_is_readable_even_when_expired_wm168():
    assert installed.shape_problem(_doc()) is None
    assert (
        installed.shape_problem(
            _doc(expires_at="2020-01-02T03:00:00Z", inserted_at="2020-01-01T03:00:00Z")
        )
        is None
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"fingerprint": "x"},
        {"fingerprint": "SHA256:short"},
        {"pair_id": "x"},
        {"pair_id": "AB" * 16},
        {"inserted_at": "x"},
        {"expires_at": "tomorrow"},
        {"inserted_at": "2026-12-21T03:00:00+09:00"},
        {"expires_at": "2026-12-20T03:00:00Z"},
    ],
    ids=[
        "fp x",
        "fp short",
        "pair x",
        "pair upper",
        "inserted x",
        "expires x",
        "offset",
        "reversed",
    ],
)
def test_r2_med1_a_malformed_admin_key_record_is_refused_wm168(changes):
    assert installed.shape_problem(_doc(**changes)) is not None
