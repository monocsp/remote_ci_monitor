"""승격된 자식을 띄우는 길의 증명 행(M17 §7 WM159 · WM175 · WM180 · WM184).

명세는 이 행들을 `elevated.ps1` 로 적었지만 PR7 이 짠 것은 해시를 재는 파이썬 시작 코드다
(`python -I -S -B -X utf8 -c <시작 코드> <요청>`). 같은 약속을 그 길에서 증명한다 — 요청이 너무
길면 UAC 앞에서 멈춘다, 해시가 다르면 자식은 아무것도 하지 않는다, 지난 실행의 결과를 이번 것으로
싣지 않는다, 해시를 잰 바이트만 실행한다."""

from __future__ import annotations

import json

import pytest

from m17_pr7_support import make_pd, make_sec
from remote_ci_monitor import elevated, installed
from test_m17_pr7_bootstrap import (
    LINE,
    good_digest,
    make_package,
    request_of,
    run_boot,
    token,
)
from test_m17_pr7_elevated import store_for


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


def test_wm175_a_request_that_is_too_long_stops_before_the_prompt(tmp_path, monkeypatch):
    # 한계는 30000 자다. 꼴이 맞는 요청으로 그 한계를 넘기기는 어려우니 한계를 줄여서 본다
    assert elevated.REQUEST_LIMIT == 30000
    monkeypatch.setattr(elevated, "REQUEST_LIMIT", 100)
    asked: list = []
    out = elevated.launch(
        request_of(),
        run_elevated=lambda *a: asked.append(a) or 0,
        python="py",
        environ={"ProgramData": str(tmp_path)},
    )
    assert asked == [] and out.code == 1 and not out.unknown
    assert "too long" in " ".join(out.lines) and elevated.NOT_RUN in " ".join(out.lines)


def test_wm175_a_child_whose_files_differ_from_the_digest_does_nothing_and_ends_with_1(tmp_path):
    root, marks = make_package(tmp_path)
    digest = good_digest(root)
    (root / "remote_ci_monitor" / "elevated.py").write_text("raise SystemExit(0)\n")
    done = run_boot(root, token(digest=digest))
    assert done.returncode == 2 and LINE in done.stderr and not (marks / "ran.txt").exists()
    # 부른 쪽은 그 종료 코드를 「아무것도 안 했다」 로 읽고 종료 1 이다
    out = elevated.launch(
        request_of(),
        run_elevated=lambda *a: 2,
        python="py",
        environ={"ProgramData": str(tmp_path)},
    )
    assert out.code == 1 and "nothing was done" in " ".join(out.lines) and not out.unknown


def test_wm180_a_summary_of_a_former_run_is_not_shown_for_this_one(pd, sec):
    store_for(pd).prepare()
    stale = {
        "run_id": "b" * 32,
        "status": "done",
        "lines": ["registered the task com.remote-ci-monitor.worker"],
    }
    path = pd.folder / "last-elevated.json"
    path.write_text(json.dumps(stale), encoding="utf-8")
    sec.sddls[str(path)] = installed.file_sddl("BA")
    assert installed.read_result(pd.env, "a" * 32) is None  # mutcheck: win-elevated-result-stale
    # 이번 자식은 해시가 달라 쓰지 않고 1 로 끝났다 — 지난 결과 대신 「모른다」 와 종료 코드다
    out = elevated.launch(request_of(), run_elevated=lambda *a: 1, python="py", environ=pd.env)
    text = " ".join(out.lines)
    assert out.code == 1 and out.unknown and "result unknown" in text and "code 1" in text
    assert "registered the task" not in text


def test_wm184_the_child_runs_the_bytes_the_digest_was_made_from_not_the_path_again(tmp_path):
    root, marks = make_package(tmp_path)
    done = run_boot(root, token(digest=good_digest(root)))
    assert done.returncode == 7, done.stderr
    value = (marks / "late.txt").read_text().partition(" ")[0]
    # 자식이 도는 동안 디스크의 파일이 바뀌었지만 가져온 것은 재 둔 바이트다
    assert "evil" in (root / "remote_ci_monitor" / "late.py").read_text() and value == "good"


def test_wm184_a_file_that_starts_with_a_byte_order_mark_still_runs(tmp_path):
    root, marks = make_package(tmp_path)
    other = root / "remote_ci_monitor" / "other.py"
    other.write_bytes(b"\xef\xbb\xbf" + other.read_bytes())  # BOM 이 붙은 파일
    done = run_boot(root, token(digest=good_digest(root)))
    assert done.returncode == 7, done.stderr
    assert (marks / "ran.txt").read_text().startswith("good ")
