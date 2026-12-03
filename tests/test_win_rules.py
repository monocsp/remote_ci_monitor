"""Windows 의 순수 규칙 (`core/winrules.py`, docs/m5y-workplan.md §4.4 ~ §4.6).

파일도 API 도 안 쓰므로 어느 OS 에서나 같은 답이다. 부르는 PR(PR2 ~ PR4)의 시나리오 행은 그 PR 의
시험이 단다. 여기서는 규칙의 답만 잠근다.
"""

from __future__ import annotations

import itertools

import pytest

from remote_ci_monitor.core import artifacts, winrules

ME = "S-1-5-21-1-2-3-1001"


@pytest.mark.parametrize(
    "name",
    [
        "C:evil.txt",
        "a.txt:stream",
        "..\\..\\outside.txt",
        "a<b",
        "a>b",
        'a"b',
        "a|b",
        "q?",
        "a*",
        "tab\there",
        "nul\x00byte",
        "bell\x1f",
        "trail.",
        "trail ",
        ".",
        "..",
        "",
        "CON",
        "nul",
        "NUL.txt",
        "aux.c",
        "Prn.tar.gz",
        "com1",
        "COM9.log",
        "lpt1",
        "LPT9",
        "nul .txt",
        "COM\u00b9",
        "com\u00b2.txt",
        "LPT\u00b3",
        "conin$",
        "CONOUT$",
    ],
)
def test_a_name_windows_cannot_keep_is_refused(name):
    assert winrules.name_problem(name)


@pytest.mark.parametrize(
    "name",
    [
        "a.txt",
        ".gitignore",
        "한글 이름.txt",
        "console",
        "com0",
        "com10",
        "lpt",
        "x.nul",
        "a..b",
        "ß",
    ],
)
def test_an_ordinary_name_is_kept(name):
    assert winrules.name_problem(name) is None


@pytest.mark.parametrize(
    "path", ["a/CON/b.txt", "a/b.", "/abs", "a//b", "a/../b", "a/b\\c", "C:/x", ""]
)
def test_a_path_is_refused_by_any_of_its_parts(path):
    assert winrules.path_problem(path)


def test_an_ordinary_path_is_kept():
    assert winrules.path_problem("src/한글/a b.txt") is None


def test_the_first_folded_pair_names_both_paths():
    assert winrules.first_collision(["x", "Readme.md", "readme.md"]) == ("Readme.md", "readme.md")
    # 디렉터리 접두 — 파일 `A` 와 폴더 `a` 는 같은 이름이다
    assert winrules.first_collision(["a/b.png", "A"]) == ("A", "a/b.png")
    # NFC 와 NFD 로 적은 같은 글자
    assert winrules.first_collision(["\u00e9", "e\u0301"]) == ("e\u0301", "\u00e9")
    assert winrules.first_collision(["a/b", "a/c", "ab"]) is None


def test_the_folded_pair_rule_is_the_artifact_rule():
    """`core/artifacts.py` 의 `collisions` 와 답이 갈리면 한쪽만 거절하는 트리가 생긴다."""
    pool = ["A", "a", "a/b", "A/B", "a/b/c", "ab", "B", "a/B/d", "\u00e9", "e\u0301/x"]
    for size in (1, 2, 3):
        for paths in itertools.permutations(pool, size):
            pairs = artifacts.collisions(paths)
            first = winrules.first_collision(paths)
            assert (first is None) == (pairs == []), paths
            assert first is None or first in pairs, paths


def test_path_length_limits_count_utf16_units():
    """파일은 260 자, 폴더는 248 자부터 안 된다(이 PC 에서 잼). 글자 수는 UTF-16 단위다."""
    assert not winrules.too_long("C:\\" + "a" * 256)
    assert winrules.too_long("C:\\" + "a" * 257)
    assert not winrules.too_long("C:\\" + "a" * 244, folder=True)
    assert winrules.too_long("C:\\" + "a" * 245, folder=True)
    assert winrules.too_long("C:\\" + "\U0001f600" * 129)


def test_base_environment_is_found_without_case():
    env = {"SystemRoot": "C:\\Windows", "Path": "x", "ProgramFiles(x86)": "P", "RCM_TOKEN": "t"}
    assert winrules.env_get(env, "SYSTEMROOT") == "C:\\Windows"
    assert winrules.env_get(env, "HOME") is None
    assert winrules.base_env(env) == {"SYSTEMROOT": "C:\\Windows", "PROGRAMFILES(X86)": "P"}


def test_the_base_environment_is_the_list_of_the_plan():
    assert winrules.BASE_ENV_NAMES == (
        "SYSTEMROOT",
        "WINDIR",
        "SYSTEMDRIVE",
        "COMSPEC",
        "PATHEXT",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "HOMEDRIVE",
        "HOMEPATH",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "OS",
    )


def test_pathext_keeps_its_order():
    assert winrules.pathext_order(".EXE; .cmd;;.EXE;bad;.Py") == (".exe", ".cmd", ".py")
    assert winrules.pathext_order(None) == (".com", ".exe", ".bat", ".cmd")
    assert winrules.pathext_order("") == (".com", ".exe", ".bat", ".cmd")


def test_tool_candidates_follow_path_then_pathext():
    path = 'C:\\one;"D:\\two x"'
    assert winrules.tool_candidates("tool", path, ".EXE;.CMD") == (
        "C:\\one\\tool.exe",
        "C:\\one\\tool.cmd",
        "D:\\two x\\tool.exe",
        "D:\\two x\\tool.cmd",
    )
    # 확장자를 적은 이름은 그 파일을 먼저 본다
    assert winrules.tool_candidates("tool.CMD", "C:\\one", ".EXE;.CMD") == (
        "C:\\one\\tool.CMD",
        "C:\\one\\tool.CMD.exe",
        "C:\\one\\tool.CMD.cmd",
    )


def test_tool_candidates_never_point_at_the_current_folder():
    """상대 폴더는 잡의 워크스페이스나 워커의 현재 폴더로 풀린다."""
    assert winrules.tool_candidates("tool", ".;;bin;C:rel;\\rooted;%X%", ".EXE") == ()
    assert winrules.tool_candidates("tool", "\\\\host\\share\\bin", ".EXE") == (
        "\\\\host\\share\\bin\\tool.exe",
    )
    for name in ("", ".\\tool", "dir/tool", "C:tool"):
        assert winrules.tool_candidates(name, "C:\\one", ".EXE") == ()


def strangers(sddl: str) -> tuple[str, ...]:
    return winrules.strangers(winrules.parse_sddl(sddl), ME)


def test_the_private_descriptor_names_three_principals_and_no_inheritance():
    acl = winrules.parse_sddl(winrules.private_sddl(ME))
    assert acl == winrules.Acl(owner=ME, protected=True, allowed=(ME, "SY", "BA"))
    assert winrules.strangers(acl, ME) == ()
    folder = winrules.private_sddl(ME, folder=True)
    assert winrules.parse_sddl(folder).allowed == (ME, "SY", "BA")
    assert folder.count("OICI") == 3


@pytest.mark.parametrize("who", ["BU", "WD", "AU", "S-1-5-21-1-2-3-1002", "AN", "CO"])
def test_another_principal_is_a_stranger(who):
    assert strangers(f"O:{ME}D:P(A;;FA;;;{ME})(A;;FR;;;{who})") == (who,)


def test_owner_rights_system_and_administrators_are_not_strangers():
    sddl = f"O:BAG:SYD:PAI(A;;FA;;;{ME})(A;;FA;;;SY)(A;ID;FA;;;BA)(A;;FR;;;OW)"
    assert strangers(sddl) == ()
    assert strangers(f"O:{ME}D:(A;;FA;;;S-1-5-18)(A;;FA;;;S-1-5-32-544)(A;;FR;;;S-1-3-4)") == ()


def test_a_foreign_or_missing_owner_is_a_stranger():
    """소유자는 허용 항목이 없어도 DACL 을 고칠 수 있다. POSIX 의 uid 검사에 해당한다."""
    assert strangers(f"O:S-1-5-21-1-2-3-1002D:P(A;;FA;;;{ME})") == ("S-1-5-21-1-2-3-1002",)
    with pytest.raises(ValueError):
        winrules.parse_sddl(f"D:P(A;;FA;;;{ME})")


@pytest.mark.parametrize(
    ("entry", "found"),
    [
        ("(A;;FA;;;BU)", ("BU",)),
        ("(A;OICI;0x1301bf;;;BU)", ("BU",)),  # icacls 의 M
        ("(A;CIOI;SD;;;BU)", ("BU",)),
        ("(A;;CCDT;;;BU)", ("BU",)),  # 안의 이름을 지우는 권한
        ("(A;;WO;;;BU)", ("BU",)),
        ("(A;;??;;;BU)", ("BU",)),  # 모르는 권한은 바꿀 수 있는 것으로 센다
        ("(A;;0x1200a9;;;BU)", ()),  # RX
        ("(A;;FRFX;;;BU)", ()),
        ("(A;;0x100020;;;S-1-15-3-65536-1)", ()),  # 프로필 폴더에 있는 지나가기 권한
        ("(A;OICIIO;FA;;;BU)", ()),  # 안에 만드는 것에만 걸린다
        ("(D;;FA;;;BU)", ()),
        ("(A;;FA;;;SY)(A;;FA;;;BA)", ()),
    ],
)
def test_who_can_replace_a_folder(entry, found):
    assert winrules.replacers(f"O:{ME}D:AI(A;OICI;FA;;;{ME}){entry}", ME) == found


def test_a_foreign_owner_and_a_null_dacl_can_replace_a_folder():
    other = "S-1-5-21-1-2-3-1002"
    assert winrules.replacers(f"O:{other}D:(A;;FA;;;{ME})", ME) == (other,)
    assert winrules.replacers(f"O:{ME}D:NO_ACCESS_CONTROL", ME) == ("WD",)
    with pytest.raises(ValueError):
        winrules.replacers(f"O:{ME}", ME)


def test_a_null_dacl_lets_everyone_in():
    assert strangers(f"O:{ME}D:NO_ACCESS_CONTROL") == ("WD",)


def test_deny_entries_do_not_grant_and_conditions_are_read():
    assert strangers(f"O:{ME}D:(D;;FA;;;WD)(A;;FA;;;{ME})") == ()
    conditional = (
        f'O:{ME}D:(XA;;FR;;;BU;(Title == "a)(b" && (Member_of {{SID(BA)}})))(A;;FA;;;{ME})'
    )
    assert strangers(conditional) == ("BU",)


@pytest.mark.parametrize(
    "sddl",
    [
        "",
        f"O:{ME}",
        f"O:{ME}G:SY",
        f"O:{ME}D:(A;;FA;;;{ME}",
        f"O:{ME}D:(A;;FA;;)",
        f"O:{ME}D:(??;;FA;;;{ME})",
        f"O:{ME}D:(A;;FA;;;{ME})tail",
        f"O:{ME}D:(A;;FA;;;)",
    ],
)
def test_a_descriptor_that_cannot_be_read_is_an_error(sddl):
    """해석하지 못한 목록을 비공개로 세지 않는다(PLAN 「fail-open 금지」)."""
    with pytest.raises(ValueError):
        winrules.parse_sddl(sddl)
