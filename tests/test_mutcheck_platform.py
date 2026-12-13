"""`scripts/mutcheck.py` 의 `Mutant.only_on` — 한 OS 에서만 잡을 수 있는 변이(PS).

2026-12-03 에 Linux(Ubuntu 24.04 · Python 3.12)에서 전체를 돌리자 변이 열하나가 초록으로 남았다.
열은 시험을 고쳐 Linux 에서도 잡는다. 남은 하나는 바꾸는 줄이 macOS 에서만 컴파일된다. 그런 변이는
다른 OS 에서 돌리지 않고 SKIP 으로 말한다. 건너뛴 것은 마지막 줄에 세고 잡힌 것으로 세지 않으며,
macOS 에서는 아무것도 새로 건너뛰지 않는다.
"""

import dataclasses

import pytest

from test_mutcheck_parallel import M, fake_project, mc

VALUE = ("VALUE = 1", "VALUE = 2")
SURVIVES = ("# the answer", "# an answer")


@pytest.fixture
def project(tmp_path, monkeypatch):
    """가짜 프로젝트. `set_up(platform, *mutants)` 가 이 프로세스의 OS 이름과 변이를 정한다."""
    monkeypatch.setattr(mc, "ROOT", fake_project(tmp_path))

    def set_up(platform, *mutants):
        monkeypatch.setattr(mc.sys, "platform", platform)
        monkeypatch.setattr(mc, "MUTANTS", mutants)

    return set_up


def test_ps1_a_mutant_of_another_platform_is_skipped_aloud_and_not_counted_as_caught(
    project, capsys
):
    project("linux", M("mac", *VALUE, only_on="darwin"), M("plain", *VALUE))
    assert mc.main([]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("[SKIP] mac: skipped: ")
    assert "darwin" in lines[0] and "linux" in lines[0]
    assert lines[1].startswith("[OK ] plain: ")
    assert lines[-1] == "mutcheck: all 1 mutants caught (1 skipped: 1 only on darwin)"


def test_ps2_on_its_own_platform_the_mutant_runs_and_an_uncaught_one_fails(project, capsys):
    project(
        "darwin", M("caught", *VALUE, only_on="darwin"), M("green", *SURVIVES, only_on="darwin")
    )
    assert mc.main([]) == 1
    got = capsys.readouterr()
    lines = got.out.splitlines()
    assert lines[0].startswith("[OK ] caught: control green, mutant red")
    assert lines[1].startswith("[FAIL] green: tests stayed GREEN")
    assert got.err.splitlines()[-1] == "mutcheck: 1 of 2 mutants NOT caught"


def test_ps3_a_skip_does_not_hide_a_failure_and_the_failure_line_counts_it(project, capsys):
    project("linux", M("mac", *VALUE, only_on="darwin"), M("green", *SURVIVES))
    assert mc.main([]) == 1
    err = capsys.readouterr().err.splitlines()
    assert err[-1] == "mutcheck: 1 of 1 mutants NOT caught (1 skipped: 1 only on darwin)"


def test_ps4_only_names_the_skip_and_claims_nothing_was_caught(project, capsys):
    project("linux", M("mac", *VALUE, only_on="darwin"), M("plain", *VALUE))
    assert mc.main(["--only", "mac"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("[SKIP] mac: skipped: ") and "darwin" in lines[0]
    assert lines[-1] == "mutcheck: no mutant was run (1 skipped: 1 only on darwin)"


def test_ps5_the_last_line_tells_the_two_reasons_apart(project, monkeypatch, capsys):
    monkeypatch.setattr(mc, "chrome_available", lambda: False)
    project(
        "linux",
        M("mac", *VALUE, only_on="darwin"),
        M("chrome", *VALUE, needs_chrome=True),
        M("plain", *VALUE),
    )
    assert mc.main([]) == 0
    last = capsys.readouterr().out.splitlines()[-1]
    assert last == "mutcheck: all 1 mutants caught (2 skipped: 1 no Chrome, 1 only on darwin)"


def test_ps6_nothing_is_skipped_for_the_platform_on_macos():
    """필수 체크 `rcm/ci` 는 macOS 에서 돈다. 다른 OS 이름을 적으면 그 체크가 그 변이를 건너뛴다.
    그래서 `only_on` 은 darwin 뿐이고, 새로 붙이려면 이 목록에 이름을 적는다."""
    limited = {m.name: m.only_on for m in mc.MUTANTS if m.only_on}
    assert limited == {"rs-supervisor-clock-not-pythons": "darwin"}
    fields = {f.name: f.default for f in dataclasses.fields(mc.Mutant)}
    assert fields["only_on"] == ""
