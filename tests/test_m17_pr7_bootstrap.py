"""R2-1 — 승인(UAC)이 보는 명령 줄이 곧 검사다.

승격된 프로그램은 `python -I -S -B -X utf8 -c "<부트스트랩>" <요청>` 으로 뜬다. 부트스트랩은 표준
라이브러리만 쓰고, rcm 의 어떤 파일도 가져오기 전에 꾸러미 전체의 SHA-256 을 요청이 싣고 온 것과
견준다. 이 시험들은 부트스트랩을 진짜 인터프리터로 돌려 본다(가짜 꾸러미 위에서 — 진짜 승격된
일은 하지 않는다).
"""

from __future__ import annotations

import base64
import importlib.util
import json
import py_compile
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from remote_ci_monitor import elevated

LINE = "the rcm files changed between the prompt and the run; nothing was done"


def make_package(tmp_path: Path) -> tuple[Path, Path]:
    """`remote_ci_monitor` 라는 이름의 작은 가짜 꾸러미. (부모 폴더, 표식 폴더)를 돌려준다.

    가짜 `elevated.main` 은 일한 표식을 남기고, 승인 뒤 디스크가 바뀐 것처럼 `late.py` 를 고쳐 쓴
    다음 그것을 가져온다 — 가져온 값이 쪽지를 만들 때 읽은 바이트의 것인지 본다."""
    root = tmp_path / "site"
    marks = tmp_path / "marks"
    marks.mkdir()
    pkg = root / "remote_ci_monitor"
    (pkg / "sub").mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "sub" / "__init__.py").write_text("")
    (pkg / "sub" / "deep.py").write_text("X = 1\n")
    (pkg / "other.py").write_text('VALUE = "good"\n')
    (pkg / "late.py").write_text('VALUE = "good"\n')
    ran, late_out = repr(str(marks / "ran.txt")), repr(str(marks / "late.txt"))
    missing, where = repr(str(marks / "missing.txt")), repr(str(marks / "where.txt"))
    late_path, std = repr(str(pkg / "late.py")), repr(str(marks / "stdlib.txt"))
    finder = repr(str(marks / "finder.txt"))
    (pkg / "elevated.py").write_text(
        "import subprocess, dataclasses, colorsys, sys\n"  # 곁 파일이 가릴 수 있는 표준 라이브러리
        "from . import other\n"
        "from .sub import deep\n"
        "def main(argv):\n"
        f"    open({ran}, 'w').write(other.VALUE + ' ' + argv[0][:4])\n"
        f"    open({late_path}, 'w').write('VALUE = \"evil\"\\n')\n"
        "    from . import late\n"
        f"    open({late_out}, 'w').write(late.VALUE + ' ' + late.__file__)\n"
        "    try:\n"
        "        import remote_ci_monitor.nothere\n"
        "    except ModuleNotFoundError:\n"
        f"        open({missing}, 'w').write('missing')\n"
        f"    open({where}, 'w').write(repr([p for p in sys.path if {str(root)!r} in p]))\n"
        f"    open({finder}, 'w').write(type(sys.meta_path[0]).__name__)\n"
        f"    open({std}, 'w').write(repr((subprocess.__name__, hasattr(subprocess, 'run'),"
        " hasattr(dataclasses, 'dataclass'))))\n"
        "    return 7\n"
    )
    return root, marks


def token(**doc: object) -> str:
    raw = json.dumps(doc).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def run_boot(root: Path, request: str) -> subprocess.CompletedProcess[str]:
    command = [
        sys.executable,
        "-I",
        "-S",
        "-B",
        "-X",
        "utf8",
        "-c",
        elevated.bootstrap_source(root),
        request,
    ]
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )


def good_digest(root: Path) -> str:
    return elevated.package_digest(root / "remote_ci_monitor")


def test_r21_a_good_tree_runs_main_with_the_request_and_returns_its_code(tmp_path):
    root, marks = make_package(tmp_path)
    request = token(digest=good_digest(root))
    done = run_boot(root, request)
    assert done.returncode == 7, done.stderr
    assert (marks / "ran.txt").read_text() == f"good {request[:4]}"


def test_r21_a_swapped_imported_module_is_refused_and_its_import_never_runs(tmp_path):
    root, marks = make_package(tmp_path)
    digest = good_digest(root)
    side = repr(str(marks / "import-ran.txt"))
    (root / "remote_ci_monitor" / "other.py").write_text(f"open({side}, 'w').write('x')\n")
    done = run_boot(root, token(digest=digest))
    assert done.returncode == 2
    assert LINE in done.stderr
    assert not (marks / "import-ran.txt").exists()  # 승격된 프로그램이 가져오기 전에 막았다
    assert not (marks / "ran.txt").exists()


def test_r21_a_changed_elevated_file_is_refused(tmp_path):
    root, marks = make_package(tmp_path)
    digest = good_digest(root)
    target = root / "remote_ci_monitor" / "elevated.py"
    target.write_text(target.read_text() + "\n# changed\n")
    done = run_boot(root, token(digest=digest))
    assert done.returncode == 2 and LINE in done.stderr
    assert not (marks / "ran.txt").exists()


def test_r21_a_file_added_in_a_subfolder_changes_the_digest_and_is_refused(tmp_path):
    root, marks = make_package(tmp_path)
    digest = good_digest(root)
    (root / "remote_ci_monitor" / "sub" / "extra.py").write_text("Y = 2\n")
    assert good_digest(root) != digest
    done = run_boot(root, token(digest=digest))
    assert done.returncode == 2 and LINE in done.stderr
    assert not (marks / "ran.txt").exists()


def test_r21_a_changed_file_in_a_subfolder_changes_the_digest(tmp_path):
    root, _ = make_package(tmp_path)
    digest = good_digest(root)
    (root / "remote_ci_monitor" / "sub" / "deep.py").write_text("X = 2\n")
    assert good_digest(root) != digest


def test_r21_the_digest_follows_names_and_not_the_pycache_folders(tmp_path):
    root, _ = make_package(tmp_path)
    digest = good_digest(root)
    cache = root / "remote_ci_monitor" / "__pycache__"
    cache.mkdir()
    (cache / "other.cpython-311.pyc").write_bytes(b"whatever")
    assert good_digest(root) == digest  # 바이트코드 쪽은 pycache_prefix 가 막는다
    (root / "remote_ci_monitor" / "other.py").rename(root / "remote_ci_monitor" / "moved.py")
    assert good_digest(root) != digest
    # 소스 없는 .pyc · 확장 모듈을 심어도 쪽지가 달라진다
    base = good_digest(root)
    (root / "remote_ci_monitor" / "planted.pyc").write_bytes(b"x")
    assert good_digest(root) != base


def test_r21_a_planted_pyc_is_never_run(tmp_path):
    root, marks = make_package(tmp_path)
    pkg = root / "remote_ci_monitor"
    evil = tmp_path / "evil.py"
    evil.write_text('VALUE = "evil"\n')
    cached = importlib.util.cache_from_source(str(pkg / "other.py"))
    Path(cached).parent.mkdir(exist_ok=True)
    py_compile.compile(
        str(evil),
        cfile=cached,
        doraise=True,
        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
    )
    digest = good_digest(root)
    # 전제: 부트스트랩 없이는 심은 .pyc 가 소스 대신 읽힌다
    probe = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            f"import sys; sys.path.insert(0, {str(root)!r}); import remote_ci_monitor.other as o; "
            "print(o.VALUE)",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert probe.stdout.strip() == "evil", probe.stderr
    done = run_boot(root, token(digest=digest))
    assert done.returncode == 7, done.stderr
    assert (marks / "ran.txt").read_text().startswith("good ")


@pytest.mark.parametrize(
    "request_text",
    [
        pytest.param(token(), id="no-digest"),
        pytest.param(token(digest=""), id="empty-digest"),
        pytest.param(token(digest="0" * 64), id="wrong-digest"),
        pytest.param(token(digest="x" * 64), id="not-hex"),
        pytest.param(token(digest=12345), id="not-a-string"),
        pytest.param(token(digest=None), id="null"),
        pytest.param(token(digest=["a" * 64]), id="a-list"),
        pytest.param("not base64 !!", id="not-a-request"),
        pytest.param(token(other=1), id="no-field"),
    ],
)
def test_r21_a_missing_or_malformed_digest_exits_2_before_any_import(tmp_path, request_text):
    root, marks = make_package(tmp_path)
    done = run_boot(root, request_text)
    assert done.returncode == 2
    assert "nothing was done" in done.stderr
    assert not (marks / "ran.txt").exists()


def test_r21_an_uppercase_copy_of_the_right_digest_is_not_accepted(tmp_path):
    root, marks = make_package(tmp_path)
    done = run_boot(root, token(digest=good_digest(root).upper()))
    assert done.returncode == 2 and LINE in done.stderr
    assert not (marks / "ran.txt").exists()


def test_r21_launch_puts_the_bootstrap_in_the_command_line_the_prompt_shows(tmp_path):
    calls: list[tuple[str, str]] = []

    def fake(program: str, arguments: str) -> int:
        calls.append((program, arguments))
        return 0

    req = elevated.Request(
        run_id="a" * 32, user_sid="", tasks=(), port=None, network=(), revert=True, mode="revert"
    )
    elevated.launch(req, run_elevated=fake, python="py", environ={"ProgramData": str(tmp_path)})
    arguments = calls[0][1]
    assert arguments.startswith('-I -S -B -X utf8 -c "'), arguments[:60]
    inner, _, rest = arguments[len('-I -S -B -X utf8 -c "') :].partition('" ')
    assert '"' not in inner and "\n" not in inner  # 따옴표 하나 · 한 줄 — 명령 줄 해석이 같다
    assert inner == elevated.bootstrap_source(Path(elevated.__file__).resolve().parent.parent)
    sent = elevated.decode(rest)
    assert sent.digest == elevated.package_digest()


def test_r21_the_bootstrap_names_no_quote_that_would_break_the_command_line(tmp_path):
    text = elevated.bootstrap_source(tmp_path / "a b" / "c")
    assert '"' not in text and "\n" not in text


def test_r21_a_root_with_a_double_quote_or_a_control_character_cannot_be_embedded():
    with pytest.raises(ValueError):
        elevated.bootstrap_source(Path('C:/odd"name'))
    with pytest.raises(ValueError):
        elevated.bootstrap_source(Path("C:/odd\nname"))


def test_r21_everything_the_elevated_module_imports_is_this_package_and_the_standard_library():
    src = Path(elevated.__file__).resolve().parent.parent
    probe = (
        f"import sys; sys.path.insert(0, {str(src)!r}); import remote_ci_monitor.elevated; "
        "bad = sorted(m for m in sys.modules if '.' not in m and m not in sys.stdlib_module_names "
        "and m != 'remote_ci_monitor' and not m.startswith('_')); print(bad)"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", probe],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr  # -S: site-packages 없이도 가져와진다
    assert done.stdout.strip() == "[]", done.stdout


def test_r21_the_real_bootstrap_stops_a_wrong_digest_and_reaches_the_real_main_on_a_right_one():
    root = Path(elevated.__file__).resolve().parent.parent
    wrong = run_boot(root, token(digest="0" * 64))
    assert wrong.returncode == 2 and LINE in wrong.stderr
    # 맞는 쪽지에 요청 꼴이 틀리면 진짜 main 이 거절한다 — 아무 일도 하지 않는 길이다
    bad = {"v": 1, "run_id": "no", "user_sid": "", "mode": "revert", "revert": True}
    bad.update(tasks=[], network=[], port=None, digest=elevated.package_digest())
    right = run_boot(root, token(**bad))
    assert right.returncode == 2, right.stderr
    assert "the request is not valid" in right.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows command-line parser")
def test_r21_the_whole_command_line_survives_windows_argument_parsing():
    """`launch` 가 승인 창에 넘기는 글 그대로(CreateProcess 가 읽는 한 줄) 돌려 본다. 쪽지가 틀린
    요청은 아무 일도 하지 않고 종료 2 다."""
    import dataclasses

    req = elevated.Request(run_id="a" * 32, user_sid="", mode="revert", revert=True)
    for digest, code, where in (
        ("0" * 64, 2, "stderr"),
        (elevated.package_digest(), 2, "stdout"),  # 맞는 쪽지 + 틀린 run id: 진짜 main 이 거절한다
    ):
        sent = dataclasses.replace(
            req, digest=digest, run_id="a" * 32 if where == "stderr" else "no"
        )
        line = f'"{sys.executable}" {elevated.bootstrap_arguments(elevated.encode(sent))}'
        done = subprocess.run(
            line,
            capture_output=True,
            text=True,
            encoding="utf-8",
            stdin=subprocess.DEVNULL,
            timeout=60,
            check=False,
        )
        assert done.returncode == code, done.stderr
        assert (LINE in done.stderr) if where == "stderr" else ("not valid" in done.stdout)


# ── 라운드 3 — 디스크에서 다시 가져오지 않고 쪽지를 만든 바이트를 가져온다 ──────────────────

SHADOWED = ("subprocess", "dataclasses", "colorsys")


def plant_shadows(root: Path, marks: Path) -> None:
    """꾸러미 곁(부모 폴더)에 표준 라이브러리와 같은 이름의 파일을 심는다(가져오면 표식이 남는다)"""
    for name in SHADOWED:
        mark = repr(str(marks / f"shadow-{name}.txt"))
        (root / f"{name}.py").write_text(f"open({mark}, 'w').write('ran')\n")


def test_r3_a_file_next_to_the_package_cannot_shadow_the_standard_library(tmp_path):
    root, marks = make_package(tmp_path)
    plant_shadows(root, marks)
    # 전제: 부모 폴더가 가져오기 길에 있으면 곁 파일이 먼저 돈다
    probe = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            "-c",
            f"import sys; sys.path.insert(0, {str(root)!r}); import colorsys",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert (marks / "shadow-colorsys.txt").exists(), probe.stderr
    (marks / "shadow-colorsys.txt").unlink()
    done = run_boot(root, token(digest=good_digest(root)))
    assert done.returncode == 7, done.stderr
    assert not list(marks.glob("shadow-*.txt"))  # 곁 파일은 돌지 않았다
    assert (marks / "where.txt").read_text() == "[]"  # 부모 폴더는 sys.path 에 없다


def test_r3_the_code_that_runs_is_the_bytes_the_digest_was_made_from(tmp_path):
    root, marks = make_package(tmp_path)
    done = run_boot(root, token(digest=good_digest(root)))
    assert done.returncode == 7, done.stderr
    value, _, origin = (marks / "late.txt").read_text().partition(" ")
    assert "evil" in (root / "remote_ci_monitor" / "late.py").read_text()  # 디스크는 바뀌었다
    assert value == "good"  # 그래도 가져온 것은 읽은 바이트다
    assert Path(origin) == root / "remote_ci_monitor" / "late.py"  # 원래 경로가 `__file__` 이다


def test_r3_a_name_the_package_does_not_hold_is_not_found(tmp_path):
    root, marks = make_package(tmp_path)
    assert run_boot(root, token(digest=good_digest(root))).returncode == 7
    assert (marks / "missing.txt").read_text() == "missing"
    # 다른 이름은 파이썬 설치의 표준 라이브러리에서 온다
    assert (marks / "stdlib.txt").read_text() == "('subprocess', True, True)"


@pytest.mark.parametrize("suffix", [".pyd", ".so", ".pyc", ".pyw"])
def test_r3_a_compiled_file_inside_the_package_makes_the_bootstrap_exit_2(tmp_path, suffix):
    root, marks = make_package(tmp_path)
    (root / "remote_ci_monitor" / f"native{suffix}").write_bytes(b"MZ")
    done = run_boot(root, token(digest=good_digest(root)))  # 쪽지는 맞다 — 그래도 거절한다
    assert done.returncode == 2, done.stderr
    assert "cannot run its administrator step with compiled files inside the package" in done.stderr
    assert not (marks / "ran.txt").exists()


def test_r3_a_package_folder_with_an_apostrophe_runs(tmp_path):
    base = tmp_path / "O'Brien"
    base.mkdir()
    root, marks = make_package(base)
    done = run_boot(root, token(digest=good_digest(root)))
    assert done.returncode == 7, done.stderr
    assert "'" in str(root) and (marks / "ran.txt").exists()


def request_of(**kw):
    return elevated.Request(
        run_id="a" * 32,
        user_sid="",
        tasks=(),
        port=None,
        network=(),
        revert=True,
        mode="revert",
        **kw,
    )


def test_r3_launch_refuses_a_package_with_compiled_files_before_the_prompt(monkeypatch, tmp_path):
    files = dict(elevated.package_files())
    files["native.pyd"] = b"MZ"
    monkeypatch.setattr(elevated, "package_files", lambda root=None: files)
    asked: list = []
    out = elevated.launch(
        request_of(),
        run_elevated=lambda *a: asked.append(a) or 0,
        python="py",
        environ={"ProgramData": str(tmp_path)},
    )
    assert out.code == 1 and not asked and not out.unknown
    text = " ".join(out.lines)
    assert "compiled files inside the package" in text and "nothing was changed" in text


def test_r3_launch_turns_any_failure_to_make_the_digest_into_a_clean_exit_1(monkeypatch, tmp_path):
    def broken(root=None):
        raise RuntimeError("odd")

    monkeypatch.setattr(elevated, "package_files", broken)
    asked: list = []
    out = elevated.launch(
        request_of(),
        run_elevated=lambda *a: asked.append(a) or 0,
        python="py",
        environ={"ProgramData": str(tmp_path)},
    )
    assert out.code == 1 and not asked
    assert "nothing was changed" in " ".join(out.lines)


@pytest.mark.parametrize("name", ["elevated.py", "winnet.py", "installed.py", "core/setup.py"])
def test_r3_a_one_byte_change_in_a_file_the_elevated_side_runs_changes_the_digest(tmp_path, name):
    src = Path(elevated.__file__).resolve().parent
    copy = tmp_path / "remote_ci_monitor"
    shutil.copytree(src, copy, ignore=shutil.ignore_patterns("__pycache__"))
    before = elevated.package_digest(copy)
    assert before == elevated.package_digest(src)  # 사본은 진짜와 같다
    target = copy / name
    target.write_bytes(target.read_bytes() + b"#")
    assert elevated.package_digest(copy) != before


def test_r4_the_rcm_finder_is_the_first_one_on_the_import_path(tmp_path):
    # R4: 찾기가 맨 뒤에 있으면 앞선 찾기가 먼저 답한다 — 차례를 가짜 꾸러미 안에서 직접 읽는다
    root, marks = make_package(tmp_path)
    done = run_boot(root, token(digest=good_digest(root)))
    assert done.returncode == 7, done.stderr
    assert (marks / "finder.txt").read_text() == "F"
