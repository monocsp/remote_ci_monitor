"""M16 PR3 의 문서 잠금(LC38) — `CONTRIBUTING.md` 의 새 절 「rcm-ci on a Linux worker」, 고친 문장,
`AGENTS.md` · `CLAUDE.md` 의 한 문장, `CHANGELOG.md` 의 항목, 그리고 예시 파일과 글자까지 같은
런처 글.

문서를 읽는 시험이라 파일 이름이 `test_docs_*.py` 다(`tests/conftest.py` — 문서만 바뀐 PR 에서도
이 파일은 늘 돈다). 예시 파일을 읽는 도우미는 `tests/test_e2e_rcm_ci_pools_m16.py` 의 것을 쓴다.

새 절의 모양에 이 시험이 기대는 것: 제목 `## rcm-ci on a Linux worker`(코드 블록 밖), 설치 순서는
`sh` 블록 하나(`save()` 를 정의하고 `# 0.` ~ `# 8.` 주석이 있다), 되돌림은 제목에 `Rollback` 이 든
`###` 소절, 문은 `| G1` · `| G2` · `| S6b` · `| S7w` 로 시작하는 표의 줄.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import re
import shlex
import shutil
import signal
import subprocess
from pathlib import Path

import pytest

import test_e2e_rcm_ci_pools_m16 as pools

ROOT = Path(__file__).resolve().parents[1]
CONTRIBUTING = ROOT / "CONTRIBUTING.md"
AGENTS = ROOT / "AGENTS.md"
CLAUDE = ROOT / "CLAUDE.md"
CHANGELOG = ROOT / "CHANGELOG.md"
TITLE = "rcm-ci on a Linux worker"
#: 메인 세션이 주소를 직접 열어 확인한 판(결정 A3)
PINNED = {"NV": "22.22.3", "GV": "8.30.1", "GHV": "2.108.0", "CFT": "159.0.8154.112"}


def read(path: Path) -> str:
    assert path.is_file(), f"missing {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def squash(text: str) -> str:
    """줄바꿈으로 끊긴 문장을 한 줄로 — 문장 단위로 찾으려고."""
    return " ".join(text.split())


def paragraph(text: str, needle: str) -> str:
    """`needle` 이 든 첫 문단(빈 줄로 나뉜) — 한 줄로 합쳐서. 없으면 시험이 그 자리에서 실패한다."""
    for p in text.split("\n\n"):
        if needle in squash(p):
            return squash(p)
    raise AssertionError(f"no paragraph contains {needle!r}")


def prose(text: str) -> str:
    """코드 블록(```) 밖의 글."""
    return re.sub(r"^```.*?^```$", "", text, flags=re.M | re.S)


def section() -> str:
    """`## rcm-ci on a Linux worker` 부터 다음 `## ` 앞까지. 제목이 코드 블록 안이면 없는 것이다."""
    text = read(CONTRIBUTING)
    assert f"## {TITLE}" in prose(text).splitlines(), (
        f"CONTRIBUTING.md has no «## {TITLE}» section outside a code block"
    )
    m = re.search(rf"^## {re.escape(TITLE)}$(.+?)(?=^## |\Z)", text, re.M | re.S)
    assert m, f"CONTRIBUTING.md has no «## {TITLE}» section"
    return m.group(1)


def install() -> str:
    """설치 순서의 `sh` 블록 — `save()` 를 정의한 블록 하나."""
    blocks = re.findall(r"^```(?:sh|bash)\n(.*?)^```$", section(), flags=re.M | re.S)
    mine = [b for b in blocks if "save()" in b]
    assert len(mine) == 1, f"expected one sh block that defines save(), found {len(mine)}"
    return mine[0]


def rollback() -> str:
    """제목에 `Rollback` 이 든 소절의 글 — 같거나 높은 제목 앞까지."""
    sec = section()
    m = re.search(r"^(#{3,6}) .*rollback.*$", sec, re.M | re.I)
    assert m, "the section needs a heading (### …) with «Rollback» in it"
    level = len(m.group(1))
    rest = sec[m.end() :]
    end = re.search(rf"^#{{1,{level}}} ", rest, re.M)
    return rest[: end.start()] if end else rest


def sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s+", squash(text))


def released() -> str:
    """1.1.0 릴리스 뒤에는 M16 항목이 `[Unreleased]` 가 아니라 `[1.1.0]` 절에 있다."""
    text = read(CHANGELOG)
    m = re.search(r"^## \[1\.1\.0\] - [0-9-]+$(.+?)(?=^## \[)", text, re.M | re.S)
    assert m, "CHANGELOG.md has no [1.1.0] part"
    return m.group(1)


# ── 고친 문장 — 필수 체크를 올리는 쪽이 하나로 말해진다(F6) ──────────────────


def test_lc38_only_the_build_machine_posts_and_the_old_sentences_are_gone():
    text = squash(read(CONTRIBUTING))
    for old in (
        "only the Mac's job may post it",
        "The required check runs on a Mac.",
        "posted by the build machine's rcm job",
    ):
        assert old not in text, f"CONTRIBUTING.md still says «{old}»"
    contributing = read(CONTRIBUTING)
    top = paragraph(contributing, "The required check is the")
    assert any("watcher" in s and "Linux worker" in s for s in sentences(top)), (
        f"a sentence of the top paragraph must say the watcher posts for a Linux worker: {top}"
    )
    check_job = re.search(r"^## The Linux check job$(.+?)^## ", contributing, re.M | re.S)
    assert check_job, "CONTRIBUTING.md has no «The Linux check job» section"
    items = re.split(r"\n(?=- )", check_job.group(1))
    bullet = squash(next(b for b in items if "does not block a merge" in b))
    assert "`rcm/ci`" in bullet and "watcher" in bullet, (
        f"the «does not block a merge» bullet must name the watcher that posts `rcm/ci`: {bullet}"
    )

    agents = read(AGENTS)
    assert "which the build machine's rcm job `rcm-ci` posts" not in squash(agents)
    para = paragraph(agents, "required check on `dev` and `main`")
    assert any("watcher" in s and "Linux worker" in s for s in sentences(para)), para

    claude = read(CLAUDE)
    assert "맥미니 rcm 잡 `rcm-ci` 가 올리는 커밋 상태" not in squash(claude)
    bullets = [
        b for b in re.split(r"\n(?=- )", claude) if "main-from-dev-only" in b and "필수 체크" in b
    ]
    assert len(bullets) == 2, f"expected the two bullets about the required check: {len(bullets)}"
    for b in bullets:
        assert "감시기" in b, squash(b)


def test_lc38_by_hand_runs_name_pool_mac2():
    sec = squash(section())
    assert "rcm run rcm-ci --pool mac2 --source git_ref --ref <branch>" in sec
    assert "not relayed" in sec, "the section must say a job submitted by hand is not relayed"
    top = paragraph(read(CONTRIBUTING), "A watcher on the build machine submits that job")
    assert "--pool mac2" in top or "#rcm-ci-on-a-linux-worker" in top, (
        f"the top paragraph needs a pointer to the pool rule: {top}"
    )


# ── 설치 순서 — 여덟 단계 ────────────────────────────────────────────────────


def test_lc38_the_install_order_has_eight_steps_with_every_command():
    block = install()
    steps = re.findall(r"^# (\d)\.", block, re.M)
    assert steps == [str(i) for i in range(9)], f"step comments: {steps}"
    for needle in (
        "raw.githubusercontent.com/monocsp/remote_ci_monitor/dev/scripts/ci/rcm-ci.sh",
        "astral.sh/uv/install.sh",
        'UV_INSTALL_DIR="$HOME/.local/share/uv/bin"',
        "UV_NO_MODIFY_PATH=1",
        "python install 3.11 3.14",
        "nodejs.org/dist/v$NV/node-v$NV-linux-x64.tar.gz",
        "sh.rustup.rs",
        "--no-modify-path",
        "command -v cc",
        "gitleaks/gitleaks/releases/download/v$GV/",
        "@puppeteer/browsers install chrome@$CFT",
        'ldd "$C"',
        "'^\\[\\[repos\\]\\]'",
        'env -i HOME="$HOME" PATH="$SVC_PATH" /usr/bin/nice -n 10 /bin/bash -c "$L"',
        '"$L" rcm-ci --preflight',
    ):
        assert needle in block, f"the install order lacks {needle!r}"


def test_lc38_versions_are_pinned_digits():
    sec, block = section(), install()
    nv = re.search(r"^NV=(22\.\d+\.\d+)\s*(?:#.*)?$", block, re.M)
    gv = re.search(r"^GV=(\d+)\.(\d+)\.\d+\s*(?:#.*)?$", block, re.M)
    cft = re.search(r"^CFT=(\d+\.\d+\.\d+\.\d+)\s*(?:#.*)?$", block, re.M)
    assert nv, "NV= must be three dotted digits starting with 22"
    assert gv and (int(gv.group(1)), int(gv.group(2))) >= (8, 19), "GV= must be 8.19 or newer"
    assert cft, "CFT= must be four dotted digits"
    for moving in ("chrome@stable", "chrome@latest", "latest-v22.x", "releases/latest"):
        assert moving not in sec, f"the section names the moving target {moving!r}"


def test_lc38_the_pinned_versions_are_the_ones_the_main_session_opened():
    """결정 A3 — 메인 세션이 내려받기 주소를 열어 200 을 본 판이다."""
    block = install()
    for name, value in PINNED.items():
        assert re.search(rf"^{name}={re.escape(value)}\s*(?:#.*)?$", block, re.M), (
            f"{name} must be {value}"
        )
    assert "chrome/linux-$CFT/chrome-linux64/chrome" in block


def test_lc38_existing_entries_are_saved_and_markers_guard_the_rollback():
    block, text = install(), prose(section())
    for needle in (
        ".pre-m16",
        "save python3.11",
        "save python3.14",
        "save $b",
        "save gitleaks",
        "save google-chrome",
        "rcm-m16-made-uv",
        "rcm-m16-made-rust",
        'cp -p "$W" "$W.bak-',
    ):
        assert needle in block, f"the install order lacks {needle!r}"
    marker = next(ln for ln in block.splitlines() if ": > ~/.local/share/rcm-m16-made-uv" in ln)
    assert "[ -e ~/.local/share/uv ] ||" in marker, f"the uv marker is not guarded: {marker}"
    assert "set -o pipefail" in block
    assert block.index("set -o pipefail") < block.index("curl"), (
        "pipefail must precede the first curl"
    )
    flat = squash(text)
    assert "pipefail" in flat, "the prose must explain what pipefail does to the ldd line"
    assert "did not exist" in flat, "the prose must say the marker is left only for a new uv folder"
    assert "already existed" in flat and "bin/uv" in flat, "the prose must name what stays behind"


def test_lc38_the_launcher_text_equals_the_example():
    block = install()
    m = re.search(r"L=\$\(cat <<'EOF'\n(.*?)\nEOF\n\)", block, re.S)
    assert m, "step 8 must define L=$(cat <<'EOF' … EOF)"
    assert m.group(1) == pools.launcher()[5].removesuffix("\n"), "the launcher text differs"
    assert "examples/preset/rcm-ci-linux.toml" in section()


# ── 되돌림 · 문 · 멈춤 규칙 · 판정표가 말하지 않는 것 ────────────────────────


def test_lc38_the_rollback_names_everything():
    back = rollback()
    for needle in (
        ".pre-m16",
        "~/.local/share/uv",
        "~/.cache/uv",
        "~/.npm",
        "~/.cargo",
        "~/.rustup",
        "~/.local/share/node",
        "~/.local/share/chrome-for-testing",
        "~/.profile",
        "~/.bashrc",
        "worker.toml",
        "accept_any = false",
        "rcm-m16-made-uv",
        "rcm-m16-made-rust",
    ):
        assert needle in back, f"the rollback lacks {needle!r}"
    assert re.search(r"step 7", back, re.I), "the worker.toml copy is step 7"
    near = r"step 5[^.\n]{0,60}\[\[repos\]\]|\[\[repos\]\][^.\n]{0,60}step 5"
    assert not re.search(near, squash(section()), re.I), "[[repos]] is step 7, not step 5"


def test_lc38_the_gates_and_the_stop_rule_are_written():
    sec = section()
    for gate in ("G1", "G2", "S6b", "S7w"):
        assert re.search(rf"^\| *{gate}\b", sec, re.M), f"the gate table has no row for {gate}"
    flat = squash(sec)
    assert "rcm reload --dry-run" in flat
    at = flat.index("infra at tools")
    window = flat[max(0, at - 300) : at + 400]
    assert "--pool mac2" in window and "--preflight" in window, (
        "next to «infra at tools» say to resubmit with --pool mac2 and to run --preflight"
    )
    low = flat.lower()
    first, second = low.find("server-side revert"), low.find("accept_any = false")
    assert 0 <= first < second, (
        "the stop rule names the server-side revert before accept_any = false"
    )


def test_lc38_ok_in_rcm_machines_is_not_proof():
    flat = squash(section())
    assert "rcm machines" in flat and "--preflight" in flat
    negation = re.compile(r"does not|do not|cannot|can not|never|doesn't|neither", re.I)
    for i, s in enumerate(sentences(section())):
        if "script" in s and "version" in s and negation.search(s):
            before = " ".join(sentences(section())[max(0, i - 3) : i + 1])
            if "rcm machines" in before:
                return
    pytest.fail("no sentence near «rcm machines» says it sees neither the script nor the versions")


# ── 이름 · 개인정보 · CHANGELOG ─────────────────────────────────────────────


def test_lc38_no_machine_names_or_home_paths():
    wide = {
        "the new section": section(),
        "the example": pools.example(),
        "AGENTS.md": read(AGENTS),
        "CLAUDE.md": read(CLAUDE),
        "the 1.1.0 changelog": released(),
    }
    for where, text in wide.items():
        for banned in ("/Users/", "/home/", "mac2-worker"):
            assert banned not in text, f"{where} contains {banned!r}"
    assert re.search(r"^SVC_PATH=REPLACE-ME\b", install(), re.M), (
        "SVC_PATH is a placeholder to fill"
    )


def test_lc38_the_changelog_has_the_entry():
    entry = squash(released())
    assert "examples/preset/rcm-ci-linux.toml" in entry, "[1.1.0] must name the example file"
    assert TITLE in entry, f"the entry must name the section «{TITLE}»"


# ── 2차 검토(P2-2) — 오너가 붙여 넣는 설치 · 되돌림 글이 오너의 도구를 지우거나 가리지 않는다 ─────
# 이 시험들은 글을 읽을 뿐 설치 글을 돌리지 않는다(`bash -n` 은 문법만 본다).

#: 이 순서가 `~/.local/bin` 에 만들 수 있는 이름의 전부 — 이름마다 표지 하나
LINKED = ("python3.11", "python3.14", "node", "npm", "npx", "gitleaks", "gh", "google-chrome")


def sh_blocks() -> list[str]:
    return re.findall(r"^```(?:sh|bash)\n(.*?)^```$", section(), flags=re.M | re.S)


def heredoc(block: str) -> str | None:
    m = re.search(r"L=\$\(cat <<'EOF'\n(.*?)\nEOF\n\)", block, re.S)
    return m.group(1) if m else None


def rollback_code() -> str:
    blocks = re.findall(r"^```(?:sh|bash)\n(.*?)^```$", rollback(), flags=re.M | re.S)
    assert len(blocks) == 1, f"the rollback needs one sh block for the worker, found {len(blocks)}"
    return blocks[0]


def test_r1_the_rust_marker_is_written_only_when_neither_folder_existed():
    block = install()
    line = next(ln for ln in block.splitlines() if ": > ~/.local/share/rcm-m16-made-rust" in ln)
    assert "[ -e ~/.cargo ]" in line and "[ -e ~/.rustup ]" in line, (
        f"the rust marker must check both folders before the installer runs: {line}"
    )
    assert block.index(line) < block.index("--no-modify-path"), "decide before installing"
    paras = [squash(p) for p in prose(section()).split("\n\n")]
    assert any(
        "rcm-m16-made-rust" in p and "nor `~/.rustup`" in p and "stays" in p for p in paras
    ), "the prose must say what stays behind when ~/.cargo or ~/.rustup already existed"
    assert not any("works the same way" in p and "rcm-m16-made-rust" in p for p in paras), (
        "the rust marker does not work like the uv marker; the old sentence must go"
    )


def test_r2_the_rollback_names_every_marker_the_install_can_write():
    """표지를 쓰고 되돌리는 일은 `test_x*` 가 돌려서 본다 — 여기는 못 보는 것만: 말과 이름의 짝."""
    block, back, flat = install(), rollback_code(), squash(rollback())
    names = re.search(r"^for n in ([^;\n]+); do", back, re.M)
    assert names and set(names.group(1).split()) == set(LINKED), names and names.group(1)
    written = set(re.findall(r"rcm-m16-made-([\w.-]+)", block))
    handled = {*LINKED, "script", "node-dir", "chrome-dir", "uv", "rust"}
    unhandled = {w for w in written if w not in handled and "<" not in w and "$" not in w}
    assert not unhandled, f"the install writes markers the rollback does not know: {unhandled}"
    for marker in ("node", "gitleaks", "google-chrome", "node-dir", "chrome-dir"):
        assert f"rcm-m16-made-{marker}" in flat, f"the rollback prose lacks rcm-m16-made-{marker}"
    for word in ("`had`", "`new`"):
        assert word in squash(prose(section())), f"the prose must explain the marker word {word}"


def test_r3_the_rollback_puts_the_old_argv_back_and_stage_one_says_to_keep_a_copy():
    back = squash(rollback())
    assert not re.search(r"remove[^.]*launcher `argv`", back), (
        "removing the launcher argv leaves a preset with no argv; `rcm reload` fails"
    )
    assert "put back the `argv` the preset had before" in back
    assert "`pools`" in back and "rcm reload --dry-run" in back
    stage = re.search(r"^- \*\*Stage 1\*\*.*?(?=^- \*\*Stage 2\*\*)", section(), re.M | re.S)
    assert stage, "no Stage 1 bullet"
    text = squash(stage.group(0))
    assert "copy" in text and "[[presets]]" in text and "argv" in text, (
        f"Stage 1 must say to copy the preset block before changing it: {text}"
    )


def test_r4_the_build_machine_check_defines_its_own_launcher_text():
    blocks = [b for b in sh_blocks() if heredoc(b) is not None]
    assert len(blocks) == 2, (
        f"the install order and the build machine check each hold L: {len(blocks)}"
    )
    for b in blocks:
        assert heredoc(b) == pools.launcher()[5].removesuffix("\n"), "a launcher copy differs"
    (build,) = [b for b in blocks if "save()" not in b]
    assert 'env -i HOME="$SVC_HOME" PATH="$SVC_PATH"' in build, (
        "run under env -i with the service's HOME and PATH"
    )
    assert '/usr/bin/nice -n 10 /bin/bash -c "$L" rcm-ci --preflight' in build
    assert "<the service" not in section(), "a placeholder in angle brackets is not shell"
    flat = squash(section())
    assert "rcm-ci preflight: build machine path: nothing to check here" in flat
    assert "not a pass" in squash(prose(section())), "say what a missing first line means"


def test_r5_no_line_that_carries_a_step_is_an_and_list():
    """`a && b` 에서 a 가 실패하면 `set -e` 는 멈추지 않는다. 조건(`if` · `elif`)만 허락한다.

    돌려서 보는 `test_x4_*` 는 부른 명령이 실패하는 길을 보고, 이 시험은 그런 줄이 아예
    없음을 본다.
    """
    for name, text in (("install", install()), ("rollback", rollback_code())):
        code = re.sub(r"<<'EOF'\n.*?\nEOF\n", "", text, flags=re.S)
        for ln in code.splitlines():
            bare = ln.split(" #", 1)[0].strip()
            if "&&" in bare and not bare.startswith(("if ", "elif ", "#")):
                pytest.fail(f"{name}: a step in an && list: {ln.strip()}")
    block = install()
    assert block.index("set -e") < block.index("curl"), "set -e must precede the first curl"
    assert not re.search(r"\|\s*(sh|bash|tar)\b", block), "nothing may be piped into sh or tar"


def test_r6_the_prose_says_what_is_copied_and_when():
    flat = squash(prose(section()))
    assert "`<name>.pre-m16`" in flat and "whole one" in flat, "say a .pre-m16 is a whole copy"
    assert "UV_PYTHON_INSTALL_BIN=0" in flat and "already exists" in flat, (
        "say what step 2 asks of uv"
    )
    assert "cut off" in flat and "rcm-m16-running" in flat, "say what a cut-off run leaves"
    assert "m16 install stopped:" in flat and "ERR" in flat


def test_r8_step_seven_says_the_worker_must_be_in_pool_linux():
    step7 = install().split("# 7.")[1].split("# 8.")[0]
    assert 'pool = "linux"' in step7 and "rcm machines" in step7 and "worker.toml" in step7


def test_r9_the_rollback_restores_the_script_the_worker_had_before():
    block, back = install(), squash(rollback())
    assert "rcm-m16-made-script" in block and "rcm-m16-made-script" in back
    assert "and its `.bak-` copies" not in back, "the only copy of an earlier script must not go"
    assert "mv -f" in rollback_code() and ".bak-" in back


def test_r10_stage_one_is_written_for_a_preset_that_has_pool_and_no_env_table():
    flat = squash(prose(section()))
    assert "Keep your `pool` line" in flat
    assert 'add the line `pools = ["linux"]`' in flat
    assert "replace the whole `argv`" in flat.lower()
    assert "env_passthrough" in flat
    assert "the three variables `[presets.env]` sets" not in squash(section())
    head = squash(re.sub(r"^# ?", "", pools.example().split("[[presets]]", 1)[0], flags=re.M))
    assert re.search(r"keep your `pool`", head, re.I), "the example header must keep `pool`"
    assert "whole `argv`" in head, "the example header must say the new argv replaces the old"
    assert "`[presets.env]`, `requires`" not in head, "the header must not assume an env table"


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not on PATH")
def test_r_the_shell_blocks_are_valid_bash():
    checked = 0
    for b in [*sh_blocks(), rollback_code()]:
        if "save()" in b or "L=$(cat" in b or "drop()" in b:
            r = subprocess.run(["bash", "-n"], input=b, capture_output=True, text=True, timeout=10)
            assert r.returncode == 0, f"bash -n failed:\n{r.stderr}\n{b}"
            checked += 1
    assert checked >= 3, f"expected the install, build machine and rollback blocks: {checked}"


# ── 3차 검토(P2-3) — 설치 · 되돌림 글을 진짜로 돌린다 ─────────────────────────────
# 글에서 sh 블록을 꺼내 가짜 HOME 안에서 bash 로 돌린다. PATH 는 이 시험이 만든 폴더 하나뿐이고,
# 그 안의 curl · tar · uv · npx · ldd 따위는 진짜 도구가 만들 파일을 만들고 부른 기록을 남기는
# 가짜다. 샌드박스(tmp_path) 밖 경로를 받으면 가짜가 99 로 끝나고 시험이 실패한다.
# `kill` 시험은 가짜가 블록의 프로세스 그룹을 SIGKILL 로 죽인다(전원이 나간 것과 같다).

BASH = shutil.which("bash") or "/bin/bash"
HAS_NICE = Path("/usr/bin/nice").exists() and Path("/bin/bash").exists()
STOP_LINE = re.compile(r"^m16 install stopped: .+", re.M)

#: 진짜 도구를 그대로 부르는 감싸개 — (이름, 부를 때마다 세는가)
WRAPPED = {
    "mkdir": True,
    "rm": True,
    "cp": True,
    "mv": True,
    "ln": True,
    "install": True,
    "chmod": True,
    "sh": True,
    "mktemp": False,
    "date": False,
    "cat": False,
    "grep": False,
    "readlink": False,
    "env": False,
    "bash": False,
}
#: 경로 검사를 하지 않는 감싸개(절대 경로 인자가 당연한 것)
UNGUARDED = {"env", "bash"}

LIB_SH = r"""
. "$STATE/knobs.sh"
SANDBOX="${STATE%/*}"
guard() {
  local a
  for a in "$@"; do
    case "$a" in -*=*) a="${a#*=}" ;; esac
    case "$a" in
      /dev/null) ;;
      "$SANDBOX"|"$SANDBOX"/*) ;;
      /*) echo "$a" >> "$STATE/violations.log"
          echo "stub: a path outside the sandbox: $a" >&2; exit 99 ;;
    esac
  done
}
failpath() {
  local a
  if [ -z "$FAIL_PATH" ]; then return 0; fi
  for a in "$@"; do
    case "$a" in *"$FAIL_PATH") echo "stub: cannot touch $a" >&2; exit 1 ;; esac
  done
  return 0
}
kill_group() { local pg; read -r pg < "$STATE/blockpid"; kill -KILL -- "-$pg"; exit 137; }
tick() {
  local c=0 k=0
  if [ -e "$STATE/ticks" ]; then read -r c < "$STATE/ticks"; fi
  c=$((c + 1)); echo "$c" > "$STATE/ticks"
  if [ -e "$STATE/n-$1" ]; then read -r k < "$STATE/n-$1"; fi
  k=$((k + 1)); echo "$k" > "$STATE/n-$1"
  echo "$1 $k $*" >> "$STATE/calls.log"
  if [ "$FAIL_CMD" = "$1" ] && [ "$FAIL_NTH" = "$k" ]; then
    echo "stub $1: failed on purpose (call $k)" >&2; exit 1
  fi
  HIT=0
  if [ "$KILL_CMD" = "$1" ] && [ "$KILL_NTH" = "$k" ]; then HIT=1; fi
  if [ "$HIT" = 1 ] && [ "$KILL_MODE" = before ]; then kill_group; fi
  return 0
}
tock() { if [ "${HIT:-0}" = 1 ] && [ "$KILL_MODE" = after ]; then kill_group; fi; return 0; }
torn() { [ "${HIT:-0}" = 1 ] && [ "$KILL_MODE" = torn ]; }
"""

HEAD_SH = r"""#!/bin/bash
STATE="${0%/bin/*}/state"
. "$STATE/lib.sh"
"""

PLAIN_SH = (
    HEAD_SH
    + r"""@GUARD@
failpath "$@"
@TICK@
@REAL@ "$@"
rc=$?
tock
exit $rc
"""
)

MV_SH = (
    HEAD_SH
    + r"""guard "$@"
failpath "$@"
tick mv "$@"
if torn; then
  src=""; dest=""
  for a in "$@"; do
    case "$a" in -*) ;; *) if [ -z "$src" ]; then src="$a"; else dest="$a"; fi ;; esac
  done
  if [ -d "$src" ]; then
    @MKDIR@ -p "$dest"
    for f in "$src"/*; do @CP@ -R "$f" "$dest/"; break; done
  fi
  kill_group
fi
@REAL@ "$@"
rc=$?
tock
exit $rc
"""
)

#: GNU 의 `mktemp -d` 는 `$TMPDIR` 아래에 만든다. macOS 의 것은 그러지 않아서 같게 만든다
MKTEMP_SH = (
    HEAD_SH
    + r"""if [ "$*" = "-d" ]; then exec @REAL@ -d "$TMPDIR/tmp.XXXXXXXXXX"; fi
exec @REAL@ "$@"
"""
)

TAR_SH = (
    HEAD_SH
    + r"""guard "$@"
tick tar "$@"
archive=""; dir=""; member=""
while [ $# -gt 0 ]; do
  case "$1" in
    -xzf) archive="$2"; shift 2 ;;
    -C) dir="$2"; shift 2 ;;
    --strip-components=*) shift ;;
    *) member="$1"; shift ;;
  esac
done
case "${archive##*/}" in
  node.tar.gz)
    if [ "$FAIL_TAR" = node ]; then echo "tar: invalid archive" >&2; exit 2; fi
    @MKDIR@ -p "$dir/bin"
    @CP@ "$STATE/node-stub.sh" "$dir/bin/node"
    if torn; then kill_group; fi
    @CP@ "$STATE/npm-stub.sh" "$dir/bin/npm"
    @CP@ "$STATE/npx-stub.sh" "$dir/bin/npx"
    @CHMOD@ 755 "$dir/bin/node" "$dir/bin/npm" "$dir/bin/npx" ;;
  gitleaks.tar.gz)
    if [ "$FAIL_TAR" = gitleaks ]; then echo "tar: invalid archive" >&2; exit 2; fi
    if torn; then kill_group; fi
    @CP@ "$STATE/gitleaks-stub.sh" "$dir/$member"
    @CHMOD@ 755 "$dir/$member" ;;
  gh.tar.gz)
    if [ "$FAIL_TAR" = gh ]; then echo "tar: invalid archive" >&2; exit 2; fi
    if torn; then kill_group; fi
    @MKDIR@ -p "$dir/${member%/*}"
    @CP@ "$STATE/gh-stub.sh" "$dir/$member"
    @CHMOD@ 755 "$dir/$member" ;;
  *) echo "tar: unknown archive $archive" >&2; exit 2 ;;
esac
tock
exit 0
"""
)

CURL_SH = (
    HEAD_SH
    + r"""url=""; out=""
while [ $# -gt 0 ]; do
  case "$1" in
    --proto) shift 2 ;;
    -o) out="$2"; shift 2 ;;
    -*) shift ;;
    *) url="$1"; shift ;;
  esac
done
guard "$out"
tick curl "$url"
if [ -n "$FAIL_CURL" ]; then
  case "$url" in
    *"$FAIL_CURL"*) echo "curl: (22) The requested URL returned error: 404" >&2; exit 22 ;;
  esac
fi
if torn; then printf 'part' > "$out"; kill_group; fi
case "$url" in
  *rcm-ci.sh)
    if [ -n "$SCRIPT_INVALID" ]; then
      echo 'if then' > "$out"
    else
      @CP@ "$STATE/script-stub.sh" "$out"
    fi ;;
  *astral.sh/uv*) @CP@ "$STATE/uv-installer.sh" "$out" ;;
  *sh.rustup.rs*) @CP@ "$STATE/rustup-init.sh" "$out" ;;
  *nodejs.org*|*github.com/gitleaks*|*github.com/cli/cli*) printf 'ARCHIVE %s\n' "$url" > "$out" ;;
  *) echo "curl: unexpected url $url" >&2; exit 22 ;;
esac
tock
exit 0
"""
)

SCRIPT_STUB = r"""#!/bin/bash
. "@STATE@/knobs.sh"
# like the real script: ~/.local/bin goes in front of its PATH; SCRIPT_NEEDS names are looked up
PATH="$HOME/.local/bin:$PATH"
for n in $SCRIPT_NEEDS; do
  p=$(command -v "$n") || { echo "rcm-ci preflight: $n missing"; exit 75; }
  echo "rcm-ci preflight: $n $p"
done
echo "rcm-ci preflight: stub script ($*)"
exit "${SCRIPT_RC:-0}"
"""
UV_INSTALLER = r"""#!/bin/sh
. "@STATE@/knobs.sh"
if [ -n "$FAIL_UVINSTALL" ]; then echo "uv installer failed" >&2; exit 1; fi
d="${UV_INSTALL_DIR:-$HOME/.local/bin}"
mkdir -p "$d"
cp "@STATE@/uv-stub.sh" "$d/uv"
cp "@STATE@/uv-stub.sh" "$d/uvx"
chmod 755 "$d/uv" "$d/uvx"
if [ "$UV_NO_MODIFY_PATH" != 1 ]; then
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.profile"
fi
"""
RUSTUP_INIT = r"""#!/bin/sh
. "@STATE@/knobs.sh"
if [ -n "$FAIL_RUSTUP" ]; then echo "rustup: failed" >&2; exit 1; fi
mkdir -p "$HOME/.cargo/bin" "$HOME/.rustup/toolchains/stable"
cp "@STATE@/cargo-stub.sh" "$HOME/.cargo/bin/cargo"
chmod 755 "$HOME/.cargo/bin/cargo"
case " $* " in
  *" --no-modify-path "*) ;;
  *) echo 'export PATH="$HOME/.cargo/bin:$PATH"' >> "$HOME/.profile" ;;
esac
"""
UV_STUB = r"""#!/bin/bash
STATE=@STATE@
. "$STATE/lib.sh"
UVHOME="$HOME/.local/share/uv"
if [ "$1 $2" = "python find" ]; then
  if [ -n "$FAIL_UVFIND" ]; then echo "error: no interpreter found" >&2; exit 2; fi
  p="$UVHOME/python/cpython-$3/bin/python$3"
  if [ -x "$p" ]; then echo "$p"; exit 0; fi
  echo "error: no interpreter found for $3" >&2; exit 2
fi
if [ "$1 $2" = "python install" ]; then
  shift 2
  tick uvpy "$@"
  if [ -n "$FAIL_UVPY" ]; then echo "error: failed to download cpython" >&2; exit 1; fi
  i=0
  for v in "$@"; do
    i=$((i + 1))
    if [ "$i" = 2 ] && torn; then kill_group; fi
    mkdir -p "$UVHOME/python/cpython-$v/bin"
    printf '#!/bin/sh\necho Python %s\n' "$v" > "$UVHOME/python/cpython-$v/bin/python$v"
    chmod 755 "$UVHOME/python/cpython-$v/bin/python$v"
  done
  mkdir -p "$HOME/.cache/uv"
  : > "$HOME/.cache/uv/stub"
  if [ "$UV_MODE" = honor ]; then
    case "$UV_PYTHON_INSTALL_BIN" in 0|false) tock; exit 0 ;; esac
  fi
  bd="$HOME/.local/bin"
  if [ "$UV_MODE" = honor ] && [ -n "$UV_PYTHON_BIN_DIR" ]; then bd="$UV_PYTHON_BIN_DIR"; fi
  mkdir -p "$bd"
  for v in "$@"; do
    l="$bd/python$v"
    if [ -L "$l" ]; then
      case "$(readlink "$l")" in "$UVHOME"/python/*) rm -f "$l" ;; esac
    fi
    if [ -e "$l" ] || [ -L "$l" ]; then
      echo "error: Executable already exists at \`$l\` but is not managed by uv;" >&2
      echo "use \`--force\` to replace it" >&2
      tock
      exit 2
    fi
    ln -s "$UVHOME/python/cpython-$v/bin/python$v" "$l"
  done
  tock
  exit 0
fi
echo "uv stub: $*"
"""
NPX_STUB = r"""#!/bin/bash
STATE=@STATE@
. "$STATE/lib.sh"
tick npx "$@"
if [ -n "$FAIL_NPX" ]; then echo "npx: the download failed" >&2; exit 1; fi
v=""; dir=""
while [ $# -gt 0 ]; do
  case "$1" in chrome@*) v="${1#chrome@}"; shift ;; --path) dir="$2"; shift 2 ;; *) shift ;; esac
done
guard "$dir"
mkdir -p "$dir/chrome/linux-$v/chrome-linux64"
if torn; then kill_group; fi
cp "$STATE/chrome-stub.sh" "$dir/chrome/linux-$v/chrome-linux64/chrome"
chmod 755 "$dir/chrome/linux-$v/chrome-linux64/chrome"
mkdir -p "$HOME/.npm/_cacache"
: > "$HOME/.npm/_cacache/stub"
tock
"""
CHROME_STUB = """#!/bin/bash
. "@STATE@/knobs.sh"
if [ -n "$CHROME_BROKEN" ]; then echo "chrome: cannot start" >&2; exit 1; fi
exit 0
"""
LDD_SH = (
    HEAD_SH
    + r"""guard "$@"
if [ -n "$LDD_FAIL" ]; then echo "ldd: not a dynamic executable" >&2; exit 1; fi
echo "	linux-vdso.so.1 (0x00007ffd)"
if [ -n "$LDD_MISSING" ]; then echo "	libnss3.so => not found"; fi
exit 0
"""
)
UNAME_SH = r"""#!/bin/bash
case "$1" in -m) echo x86_64 ;; *) echo Linux ;; esac
"""
SIMPLE_STUBS = {
    "node-stub.sh": '#!/bin/bash\ncase "$1" in --version|-v) echo v22.22.3 ;; esac\n',
    "npm-stub.sh": "#!/bin/bash\necho 10.9.0\n",
    "gitleaks-stub.sh": '#!/bin/bash\ncase "$1" in version) echo 8.30.1 ;; esac\n',
    "gh-stub.sh": '#!/bin/bash\ncase "$1" in --version) echo "gh version 2.108.0" ;; esac\n',
    "cargo-stub.sh": "#!/bin/bash\necho cargo 1.100.1\n",
}
KNOB_DEFAULTS = {
    "KILL_CMD": "",
    "KILL_NTH": "0",
    "KILL_MODE": "before",
    "FAIL_CMD": "",
    "FAIL_NTH": "0",
    "FAIL_PATH": "",
    "FAIL_UVFIND": "",
    "FAIL_CURL": "",
    "FAIL_TAR": "",
    "FAIL_UVINSTALL": "",
    "FAIL_UVPY": "",
    "FAIL_RUSTUP": "",
    "FAIL_NPX": "",
    "LDD_MISSING": "",
    "LDD_FAIL": "",
    "CHROME_BROKEN": "",
    "SCRIPT_RC": "0",
    "SCRIPT_NEEDS": "",
    "SCRIPT_INVALID": "",
    "UV_MODE": "honor",
    "NO_CC": "",
}


def _put(path: Path, text: str, mode: int = 0o755) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


class Box:
    """가짜 HOME 하나 — 홈 · TMPDIR · 가짜 도구 폴더 · 상태 폴더가 한 뿌리 아래에 있다."""

    def __init__(self, tmp_path: Path, *, uv_mode: str = "honor"):
        self.root = Path(os.path.realpath(tmp_path))
        self.home = self.root / "home"
        self.tmp = self.root / "tmp"
        self.bin = self.root / "bin"
        self.state = self.root / "state"
        self.cwd = self.root / "cwd"
        for d in (self.home, self.tmp, self.bin, self.state, self.cwd):
            d.mkdir(parents=True)
        self.local_bin = self.home / ".local/bin"
        self.share = self.home / ".local/share"
        self.uv_mode = uv_mode
        self._build_tools()
        self.knobs()

    @staticmethod
    def _real(name: str) -> str:
        found = shutil.which(name, path="/bin:/usr/bin:/usr/sbin:/sbin")
        assert found, f"the test needs /bin/{name} or /usr/bin/{name}"
        return found

    def _build_tools(self) -> None:
        st = str(self.state)
        _put(self.state / "lib.sh", LIB_SH, 0o644)
        for name, body in SIMPLE_STUBS.items():
            _put(self.state / name, body)
        for name, body in {
            "script-stub.sh": SCRIPT_STUB,
            "uv-installer.sh": UV_INSTALLER,
            "rustup-init.sh": RUSTUP_INIT,
            "uv-stub.sh": UV_STUB,
            "npx-stub.sh": NPX_STUB,
            "chrome-stub.sh": CHROME_STUB,
        }.items():
            _put(self.state / name, body.replace("@STATE@", st))
        real = {n: self._real(n) for n in ("mkdir", "cp", "chmod")}
        for name, counted in WRAPPED.items():
            if name == "mv":
                text = MV_SH.replace("@REAL@", self._real("mv"))
            elif name == "mktemp":
                text = MKTEMP_SH.replace("@REAL@", self._real("mktemp"))
            else:
                text = PLAIN_SH.replace("@REAL@", self._real(name))
                text = text.replace("@GUARD@", "" if name in UNGUARDED else 'guard "$@"')
                text = text.replace("@TICK@", f'tick {name} "$@"' if counted else "")
            _put(self.bin / name, self._fill(text, real))
        _put(self.bin / "tar", self._fill(TAR_SH, real))
        _put(self.bin / "curl", self._fill(CURL_SH, real))
        # 시스템의 git — 설치가 만들지 않는다
        _put(self.bin / "git", "#!/bin/bash\necho git version 2.43.0\n")
        _put(self.bin / "ldd", LDD_SH)
        _put(self.bin / "uname", UNAME_SH)

    @staticmethod
    def _fill(text: str, real: dict[str, str]) -> str:
        for k, v in real.items():
            text = text.replace(f"@{k.upper()}@", v)
        return text

    def knobs(self, **values: str) -> None:
        unknown = set(values) - set(KNOB_DEFAULTS)
        assert not unknown, f"unknown knobs {unknown}"
        merged_knobs = {**KNOB_DEFAULTS, "UV_MODE": self.uv_mode, **values}
        lines = [f"{k}={shlex.quote(str(v))}" for k, v in merged_knobs.items()]
        (self.state / "knobs.sh").write_text("\n".join(lines) + "\n", encoding="utf-8")
        cc = self.bin / "cc"
        if merged_knobs["NO_CC"]:
            cc.unlink(missing_ok=True)
        elif not cc.exists():
            _put(cc, "#!/bin/bash\nexit 0\n")

    def env(self) -> dict[str, str]:
        return {
            "HOME": str(self.home),
            "TMPDIR": str(self.tmp),
            "PATH": str(self.bin),
            "LANG": "C",
        }

    def reset_ticks(self) -> None:
        for p in self.state.glob("n-*"):
            p.unlink()
        for name in ("ticks", "calls.log", "blockpid"):
            (self.state / name).unlink(missing_ok=True)

    def run(self, script: Path, *, timeout: int = 90, **knobs: str) -> subprocess.CompletedProcess:
        self.knobs(**knobs)
        self.reset_ticks()
        launch = 'echo $$ > "$1"; shift; exec "$@"'
        proc = subprocess.Popen(
            [BASH, "-c", launch, "x", str(self.state / "blockpid"), BASH, str(script)],
            env=self.env(),
            cwd=self.cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # 직계 자식만이 아니라 블록이 낳은 것 전부 — 새 세션이라 그룹 번호가 곧 pid
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            pytest.fail(f"{script.name} ran longer than {timeout} s; its process group was killed")
        proc = subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
        bad = self.state / "violations.log"
        assert not bad.exists(), (
            f"a stub was asked for a path outside the sandbox:\n{bad.read_text()}"
        )
        return proc

    def calls(self) -> list[str]:
        p = self.state / "calls.log"
        return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def snapshot(root: Path) -> dict[str, tuple]:
    """홈 아래의 모든 것 — 내용(해시) · 링크 대상 · 실행 비트까지."""
    out: dict[str, tuple] = {}
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            p = Path(base) / name
            rel = str(p.relative_to(root))
            if p.is_symlink():
                out[rel] = ("link", os.readlink(p))
            elif p.is_dir():
                out[rel] = ("dir",)
            else:
                digest = hashlib.sha256(p.read_bytes()).hexdigest()
                out[rel] = ("file", digest, bool(p.stat().st_mode & 0o111))
    return out


def seed_state(box: Box, name: str) -> None:
    """시작 상태 — a: 깨끗한 사용자, b: 도구가 이미 그 판, c: 오너의 것들, d: c + 매달린 링크."""
    h, b = box.home, box.local_bin
    if name == "a":
        return
    if name == "b":
        _put(b / "node", '#!/bin/bash\ncase "$1" in --version) echo v22.22.3 ;; esac\n')
        _put(b / "npm", "#!/bin/bash\necho 10.9.0\n")
        _put(b / "npx", (box.state / "npx-stub.sh").read_text(encoding="utf-8"))
        _put(b / "gitleaks", '#!/bin/bash\ncase "$1" in version) echo 8.30.1 ;; esac\n')
        _put(b / "gh", '#!/bin/bash\ncase "$1" in --version) echo "gh version 2.40.0" ;; esac\n')
        _put(b / "google-chrome", '#!/bin/sh\nexec /nonexistent/chrome "$@"\n')
        uvp = h / ".local/share/uv/python/cpython-3.12/bin/python3.12"
        _put(uvp, "#!/bin/sh\necho owner python\n")
        (b / "python3.11").symlink_to(uvp)
        _put(h / ".local/share/uv/bin/uv", (box.state / "uv-stub.sh").read_text(encoding="utf-8"))
        _put(h / ".cargo/bin/cargo", (box.state / "cargo-stub.sh").read_text(encoding="utf-8"))
        _put(h / ".rustup/toolchains/stable/marker", "owner toolchain\n", 0o644)
        _put(
            h / ".local/share/chrome-for-testing/chrome/linux-150.0.1/chrome-linux64/chrome",
            "#!/bin/sh\nexit 0\n",
        )
        _put(h / ".config/rcm/scripts/rcm-ci.sh", "#!/bin/bash\n# owner script, installed before\n")
        return
    if name == "e":  # a, but the owner's gh is a link to a file that does not run
        _put(
            h / ".local/share/owner-gh/gh",
            "#!/bin/sh\necho owner gh that does not run >&2\nexit 1\n",
        )
        b.mkdir(parents=True, exist_ok=True)
        (b / "gh").symlink_to(h / ".local/share/owner-gh/gh")
        return
    if name == "f":  # a, but the owner's gh is a dangling link
        b.mkdir(parents=True, exist_ok=True)
        (b / "gh").symlink_to("../share/gone-gh")
        return
    assert name in ("c", "d"), name
    if name == "d":  # c 에 더해, 관리 이름 하나가 오너의 매달린 링크다
        seed_state(box, "c")
        (b / "python3.14").symlink_to("../share/gone-python")
        return
    _put(b / "python3.11", "#!/bin/sh\necho owner python3.11\n")
    _put(b / "node", '#!/bin/bash\ncase "$1" in --version) echo v18.20.0 ;; esac\n')
    _put(h / ".local/lib/node_modules/npm/bin/npm-cli.js", "// owner npm\n", 0o644)
    (b / "npm").symlink_to("../lib/node_modules/npm/bin/npm-cli.js")
    (b / "npx").symlink_to("npm")
    _put(b / "gitleaks", '#!/bin/bash\ncase "$1" in version) echo 8.18.0 ;; esac\n')
    # 오너의 gh — 돌지 않는다
    _put(b / "gh", "#!/bin/sh\necho owner gh that does not run >&2\nexit 1\n")
    # 이 순서가 만든 것처럼 `~/.local/share` 를 가리키는 오너의 링크 — 모양으로 짐작하면 건너뛴다
    _put(h / ".local/share/owner-chrome/google-chrome", "#!/bin/sh\necho owner chrome\n")
    (b / "google-chrome").symlink_to(h / ".local/share/owner-chrome/google-chrome")
    (b / "dangling-before").symlink_to("../share/gone")
    _put(h / ".cargo/config.toml", "# owner cargo config\n", 0o644)
    _put(h / ".local/share/uv/owner.txt", "owner uv folder\n", 0o644)
    _put(h / ".config/rcm/scripts/rcm-ci.sh", "#!/bin/bash\n# owner script v1\n")
    _put(h / ".config/rcm/scripts/rcm-ci.sh.bak-20250101-000000", "# an older copy\n", 0o644)
    _put(h / ".config/rcm/worker.toml", 'pool = "default"\n', 0o644)
    _put(h / ".profile", "# owner profile\n", 0o644)


def block_file(box: Box, name: str, text: str, svc: str | None = None) -> Path:
    """블록을 파일로 쓴다. `SVC_PATH` 는 글이 시키는 대로(서비스의 PATH) 바꾼다.

    기본은 오너가 서비스 PATH 에 `~/.local/bin` 을 넣은 모양이다(글이 시키는 것).
    """
    svc = svc if svc is not None else f"{box.local_bin}:{box.bin}"
    text = re.sub(r"^SVC_PATH=[^\s#]*", f'SVC_PATH="{svc}"', text, count=1, flags=re.M)
    return _put(box.root / name, text, 0o644)


def install_file(box: Box, svc: str | None = None) -> Path:
    return block_file(box, "m16-install.sh", install(), svc)


def rollback_file(box: Box) -> Path:
    return block_file(box, "m16-rollback.sh", rollback_code())


def leftover_tokens() -> list[str]:
    """글의 「What stays behind by design:」 목록에 적힌 `~/…` 경로 — 끝이 `/` 면 그 아래 전부."""
    m = re.search(r"What stays behind by design:\n\n((?:- .*\n(?:  .*\n)*)+)", rollback())
    assert m, "the rollback needs a list that starts «What stays behind by design:»"
    tokens = re.findall(r"`(~/[^`\s]+)`", m.group(1))
    assert tokens, "the leftover list names no `~/…` path"
    return tokens


def covered(rel: str, tokens: list[str]) -> bool:
    path = "~/" + rel
    for t in tokens:
        if t.endswith("/"):
            if path == t[:-1] or path.startswith(t):
                return True
        elif fnmatch.fnmatch(path, t):
            return True
    return False


def check_restored(box: Box, before: dict, label: str) -> set[str]:
    """되돌림 뒤: 오너의 것이 그대로, 표지 없음, 매달린 링크 없음, 남은 것은 글에 적힌 것뿐."""
    after = snapshot(box.home)
    broken = [p for p, rec in before.items() if after.get(p) != rec]
    assert not broken, f"{label}: the owner's entries changed or are gone: {broken[:6]}"
    extras = set(after) - set(before)
    markers = [p for p in extras if os.path.basename(p).startswith("rcm-m16-")]
    assert not markers, f"{label}: markers left behind: {markers}"
    pre = [p for p in extras if ".pre-m16" in p]
    assert not pre, f"{label}: .pre-m16 files left behind: {pre}"
    dangling = [
        p
        for p, rec in after.items()
        if rec[0] == "link" and not os.path.exists(box.home / p) and before.get(p) != rec
    ]
    assert not dangling, f"{label}: dangling links left behind: {dangling}"
    stray = sorted(p for p in extras if not covered(p, leftover_tokens()))
    assert not stray, f"{label}: left behind and not in the doc's list: {stray[:8]}"
    return extras


def assert_installed(box: Box, proc: subprocess.CompletedProcess, label: str) -> None:
    assert proc.returncode == 0, f"{label}: install rc {proc.returncode}\n{proc.stderr[-800:]}"
    assert not STOP_LINE.search(proc.stderr), (
        f"{label}: a successful install printed «m16 install stopped:»:\n{proc.stderr[-600:]}"
    )
    assert proc.stdout.rstrip().splitlines()[-1] == "exit 0", proc.stdout[-300:]
    for n in LINKED:
        assert os.path.exists(box.local_bin / n), f"{label}: {n} is not usable after the install"
    assert not (box.share / "rcm-m16-running").exists(), f"{label}: the running flag stayed"


needs_bash_run = pytest.mark.skipif(not HAS_NICE, reason="/usr/bin/nice and /bin/bash are needed")
STATES = ("a", "b", "c", "d")
UV_MODES = ("honor", "ignore")


@needs_bash_run
@pytest.mark.parametrize("uv_mode", UV_MODES)
@pytest.mark.parametrize("state", STATES)
def test_x1_install_then_rollback_gives_the_owner_back_everything(tmp_path, state, uv_mode):
    box = Box(tmp_path, uv_mode=uv_mode)
    seed_state(box, state)
    before = snapshot(box.home)
    label = f"state {state}, uv {uv_mode}"
    assert_installed(box, box.run(install_file(box)), label)
    first = box.run(rollback_file(box))
    assert first.returncode == 0, first.stderr
    check_restored(box, before, label)
    settled = snapshot(box.home)
    again = box.run(rollback_file(box))
    assert again.returncode == 0, again.stderr
    assert snapshot(box.home) == settled, f"{label}: the second rollback changed something"


def fresh(tmp_path: Path, name: str, state: str, uv_mode: str = "honor") -> tuple[Box, dict]:
    """같은 시험 안에서 따로 쓰는 샌드박스 — 시작 상태를 심고 그 모습을 적어 둔다."""
    root = tmp_path / name
    root.mkdir()
    box = Box(root, uv_mode=uv_mode)
    seed_state(box, state)
    return box, snapshot(box.home)


def must_stop(proc: subprocess.CompletedProcess, label: str) -> None:
    assert proc.returncode != 0, f"{label}: the block went on although a step failed"
    lines = STOP_LINE.findall(proc.stderr)
    assert len(lines) == 1, (
        f"{label}: the block must stop with exactly one «m16 install stopped:» line, "
        f"it printed {len(lines)}:\n{proc.stderr[-600:]}"
    )


@needs_bash_run
@pytest.mark.parametrize("state", ("a", "c"))
def test_x2_installing_twice_changes_nothing_and_one_rollback_still_restores(tmp_path, state):
    box, before = fresh(tmp_path, "twice", state)
    assert_installed(box, box.run(install_file(box)), f"{state} first")
    once = snapshot(box.home)
    assert_installed(box, box.run(install_file(box)), f"{state} second")
    assert snapshot(box.home) == once, "the second install changed the tree"
    assert box.run(rollback_file(box)).returncode == 0
    check_restored(box, before, f"state {state}, installed twice")


@needs_bash_run
def test_x3_install_rollback_install_rollback(tmp_path):
    box, before = fresh(tmp_path, "again", "c")
    assert_installed(box, box.run(install_file(box)), "first install")
    assert box.run(rollback_file(box)).returncode == 0
    check_restored(box, before, "after the first rollback")
    assert_installed(box, box.run(install_file(box)), "install after a rollback")
    assert box.run(rollback_file(box)).returncode == 0
    check_restored(box, before, "after the second rollback")


#: 한 단계가 실패하는 길 — (가짜의 손잡이, 그 단계가 건드리는 `~/.local/bin` 의 이름들)
FAILURES = {
    "download-the-script": ({"FAIL_CURL": "rcm-ci.sh"}, ()),
    "script-is-not-bash": ({"SCRIPT_INVALID": "1"}, ()),
    "download-uv": ({"FAIL_CURL": "astral.sh"}, ("python3.11", "python3.14")),
    "uv-installer": ({"FAIL_UVINSTALL": "1"}, ("python3.11", "python3.14")),
    "uv-python-download": ({"FAIL_UVPY": "1"}, ("python3.11", "python3.14")),
    "uv-python-find": ({"FAIL_UVFIND": "1"}, ()),
    "download-node": ({"FAIL_CURL": "nodejs.org"}, ("node", "npm", "npx")),
    "unpack-node": ({"FAIL_TAR": "node"}, ("node", "npm", "npx")),
    "download-rustup": ({"FAIL_CURL": "sh.rustup.rs"}, ()),
    "rustup-installer": ({"FAIL_RUSTUP": "1"}, ()),
    "no-c-compiler": ({"NO_CC": "1"}, ()),
    "download-gitleaks": ({"FAIL_CURL": "github.com/gitleaks"}, ("gitleaks",)),
    "unpack-gitleaks": ({"FAIL_TAR": "gitleaks"}, ("gitleaks",)),
    "download-gh": ({"FAIL_CURL": "github.com/cli/cli"}, ("gh",)),
    "unpack-gh": ({"FAIL_TAR": "gh"}, ("gh",)),
    "chrome-download": ({"FAIL_NPX": "1"}, ("google-chrome",)),
    "chrome-needs-libraries": ({"LDD_MISSING": "1"}, ("google-chrome",)),
    "ldd-fails": ({"LDD_FAIL": "1"}, ("google-chrome",)),
    "chrome-does-not-start": ({"CHROME_BROKEN": "1"}, ("google-chrome",)),
    "preflight-fails": ({"SCRIPT_RC": "75"}, ()),
}


@needs_bash_run
@pytest.mark.parametrize("flow", ("rollback", "fix-and-rerun"))
@pytest.mark.parametrize("name", sorted(FAILURES))
def test_x4_a_failing_step_stops_with_one_line_and_touches_nothing_of_its_own(tmp_path, name, flow):
    knobs, names = FAILURES[name]
    box, before = fresh(tmp_path, "fail", "c")
    failed = box.run(install_file(box), **knobs)
    must_stop(failed, name)
    mid = snapshot(box.home)
    for n in names:
        key = f".local/bin/{n}"
        assert mid.get(key) == before.get(key), f"{name}: {n} changed although its step failed"
    if flow == "rollback":
        assert box.run(rollback_file(box)).returncode == 0
        check_restored(box, before, f"after {name}, rolled back")
    else:
        assert_installed(box, box.run(install_file(box)), f"{name}: rerun without the fault")
        assert box.run(rollback_file(box)).returncode == 0
        check_restored(box, before, f"after {name}, fixed, installed, rolled back")


#: 가짜 `mv` · `ln` · `install` · `cp` · `chmod` 의 n번째 부름이 실패하는 길 — 없으면 표가 낡은 것
FAIL_POINTS = [
    *(("mv", n) for n in (1, 2, 3, 5, 9, 10)),
    *(("ln", n) for n in (1, 2, 3, 5)),
    *(("install", n) for n in (1, 2, 3)),
    *(("cp", n) for n in (1, 2, 3, 6, 9, 12, 13)),
    *(("chmod", n) for n in (1, 3)),
]


@needs_bash_run
@pytest.mark.parametrize("cmd,nth", FAIL_POINTS, ids=[f"{c}{n}" for c, n in FAIL_POINTS])
def test_x4_any_command_that_fails_in_the_middle_is_named_and_taken_back(tmp_path, cmd, nth):
    box, before = fresh(tmp_path, "cmd", "c")
    failed = box.run(install_file(box), FAIL_CMD=cmd, FAIL_NTH=str(nth))
    assert failed.returncode != 0, f"the fail table is stale: the install has no {cmd} call #{nth}"
    must_stop(failed, f"{cmd} #{nth}")
    assert box.run(rollback_file(box)).returncode == 0
    check_restored(box, before, f"{cmd} #{nth} failed, rolled back")


@needs_bash_run
def test_x4_a_stale_pre_m16_stops_the_node_step_before_anything_moves(tmp_path):
    box, _ = fresh(tmp_path, "stale", "c")
    _put(box.local_bin / "npm.pre-m16", "# stale, not from this order\n", 0o644)
    before = snapshot(box.home)
    failed = box.run(install_file(box))
    must_stop(failed, "stale npm.pre-m16")
    assert "npm.pre-m16" in failed.stderr, failed.stderr[-400:]
    mid = snapshot(box.home)
    for n in ("node", "npm", "npx"):
        assert mid[f".local/bin/{n}"] == before[f".local/bin/{n}"], f"{n} changed before the stop"
        assert mid.get(f".local/bin/{n}.pre-m16") == before.get(f".local/bin/{n}.pre-m16"), (
            f"{n}.pre-m16 was made before the three names were checked"
        )
    assert ".local/share/node" not in mid, "the node folder was made before the names were checked"
    assert box.run(rollback_file(box)).returncode == 0
    check_restored(box, before, "stale npm.pre-m16, rolled back")


@needs_bash_run
def test_x4_a_node_folder_that_is_not_ours_stops_the_block_untouched(tmp_path):
    box, _ = fresh(tmp_path, "nodedir", "c")
    _put(box.share / "node/owner.txt", "the owner's node folder\n", 0o644)
    before = snapshot(box.home)
    failed = box.run(install_file(box))
    must_stop(failed, "a node folder of the owner's")
    assert box.run(rollback_file(box)).returncode == 0
    check_restored(box, before, "owner's node folder, rolled back")


@needs_bash_run
def test_x6_an_empty_marker_never_costs_the_owner_anything(tmp_path):
    """표지를 쓰다 죽으면 빈 파일이 남는다 — 되돌림은 그것으로 아무것도 지우지 않는다."""
    box, before = fresh(tmp_path, "empty", "c")
    for n in (*LINKED, "script"):
        _put(box.share / f"rcm-m16-made-{n}", "", 0o644)
    assert box.run(rollback_file(box)).returncode == 0
    check_restored(box, before, "empty markers")


# ── 끊긴 길 — 어느 명령 앞 · 뒤에서 죽어도 되돌림이 오너의 것을 돌려준다 ──────────
#: 설치가 부르는 명령마다 몇 번째 부름까지 죽여 볼지(상태 c 의 한 번 완주가 부르는 수 이상)
KILL_MAX = {
    "curl": 6,
    "tar": 3,
    "sh": 2,
    "mv": 10,
    "ln": 7,
    "install": 3,
    "cp": 13,
    "rm": 10,
    "uvpy": 2,
    "npx": 1,
}
#: 반쯤 하다 죽는 길이 있는 명령 — 폴더 옮기기 · 풀기 · 내려받기 · 설치
TORN = ("mv", "tar", "curl", "uvpy", "npx")
#: 죽여 볼 자리 — (명령, 몇 번째 부름). 부름을 다 돌리면 문서만 바뀐 PR 의 짧은 검사가
#: 길어져서, 단계마다(스크립트 · uv · node 이름들 · 폴더 옮기기 · gitleaks · chrome) 앞 · 가운데 ·
#: 끝을 고른다. 완주의 부름 수가 KILL_MAX 를 넘으면 아래 test_x5_the_kill_table 이 이 자리를
#: 다시 보라고 실패한다.
KILL_FULL = [
    *(("curl", n) for n in (1, 4, 6)),
    *(("tar", n) for n in (1, 2, 3)),
    *(("sh", n) for n in (1, 2)),
    *(("mv", n) for n in (1, 2, 3, 5, 7, 9, 10)),
    *(("ln", n) for n in (1, 2, 3, 5)),
    *(("install", n) for n in (1, 2, 3)),
    *(("cp", n) for n in (1, 2, 3, 6, 9, 12, 13)),
    *(("rm", n) for n in (1, 2, 5)),
    *(("uvpy", n) for n in (1, 2)),
    ("npx", 1),
]
KILL_SMALL_A = [("mv", 1), ("mv", 2), ("ln", 1), ("install", 1), ("cp", 1), ("tar", 2)]
KILL_SMALL_C = [("mv", 1), ("mv", 4), ("mv", 9), ("ln", 2), ("cp", 3), ("cp", 12), ("tar", 1)]
KILL_RERUN = [
    *(("mv", n) for n in (1, 3, 5, 9)),
    *(("ln", n) for n in (2, 5)),
    *(("cp", n) for n in (2, 6, 12)),
    *(("rm", n) for n in (1, 2)),
    ("install", 2),
    ("tar", 1),
    ("uvpy", 1),
    ("uvpy", 2),
    ("npx", 1),
]
KILL_SMALL_D = [("cp", 4), ("mv", 4), ("ln", 1), ("ln", 2)]
KILL_X5 = (
    [("a", "honor", c, n) for c, n in KILL_SMALL_A]
    + [("d", "ignore", c, n) for c, n in KILL_SMALL_D]
    + [("c", "honor", c, n) for c, n in KILL_SMALL_C]
    + [("c", "ignore", c, n) for c, n in KILL_FULL]
)


def killed(box: Box, cmd: str, nth: int, mode: str) -> subprocess.CompletedProcess | None:
    proc = box.run(install_file(box), KILL_CMD=cmd, KILL_NTH=str(nth), KILL_MODE=mode)
    return proc if proc.returncode == -9 else None


def kill_modes(cmd: str) -> tuple[str, ...]:
    return ("before", "after", "torn") if cmd in TORN else ("before", "after")


@needs_bash_run
@pytest.mark.parametrize(
    "state,uv_mode,cmd,nth", KILL_X5, ids=[f"{s}-{u}-{c}{n}" for s, u, c, n in KILL_X5]
)
def test_x5_a_run_cut_off_at_any_point_is_taken_back_whole(tmp_path, state, uv_mode, cmd, nth):
    for mode in kill_modes(cmd):
        box, before = fresh(tmp_path, mode, state, uv_mode)
        assert killed(box, cmd, nth, mode) is not None, (
            f"the kill table is stale: {mode} {cmd} #{nth} not reached (state {state}, {uv_mode})"
        )
        assert box.run(rollback_file(box)).returncode == 0
        check_restored(box, before, f"state {state}, killed {mode} {cmd} #{nth}, rolled back")


@needs_bash_run
@pytest.mark.parametrize("cmd,nth", KILL_RERUN, ids=[f"{c}{n}" for c, n in KILL_RERUN])
def test_x6_after_a_cut_the_file_either_carries_on_or_sends_you_to_the_rollback(tmp_path, cmd, nth):
    for mode in ("before", "after"):
        box, before = fresh(tmp_path, mode, "c", "ignore")
        assert killed(box, cmd, nth, mode) is not None, (
            f"the kill table is stale: {mode} {cmd} #{nth} was not reached"
        )
        again = box.run(install_file(box))
        if again.returncode == 0:
            assert_installed(box, again, f"rerun after {mode} {cmd} #{nth}")
        else:
            must_stop(again, f"rerun after {mode} {cmd} #{nth}")
            assert "rollback" in again.stderr.lower(), (
                f"a refused rerun must say to run the rollback first:\n{again.stderr[-500:]}"
            )
        assert box.run(rollback_file(box)).returncode == 0
        check_restored(box, before, f"killed {mode} {cmd} #{nth}, rerun, rolled back")


@needs_bash_run
def test_x5_the_kill_table_reaches_every_call_of_a_full_install(tmp_path):
    """표가 낡아 새 부름이 빠지지 않게 — 완주가 부른 수가 표를 넘으면 실패한다."""
    for uv_mode in UV_MODES:
        box, _ = fresh(tmp_path, uv_mode, "c", uv_mode)
        assert_installed(
            box, box.run(install_file(box)), f"a full install in state c, uv {uv_mode}"
        )
        counts: dict[str, int] = {}
        for line in box.calls():
            counts[line.split()[0]] = counts.get(line.split()[0], 0) + 1
        over = {c: n for c, n in counts.items() if c in KILL_MAX and n > KILL_MAX[c]}
        assert not over, (
            f"the install now calls more; extend KILL_MAX and look at KILL_FULL: {over}"
        )
        unknown = sorted(set(counts) - set(KILL_MAX) - {"mkdir", "chmod"})
        assert not unknown, f"calls the kill table does not know: {unknown}"


# ── 되돌린 뒤에 남는 것 — 글의 목록이 거짓이 아닌지 ────────────────────────────


@needs_bash_run
def test_x7_the_list_of_what_stays_behind_is_exactly_what_stays(tmp_path):
    tokens = leftover_tokens()
    seen: set[str] = set()
    for i, (state, mode) in enumerate(
        (("a", "honor"), ("b", "honor"), ("c", "honor"), ("c", "ignore"))
    ):
        box, before = fresh(tmp_path, f"left{i}", state, mode)
        assert_installed(box, box.run(install_file(box)), f"state {state}, uv {mode}")
        assert box.run(rollback_file(box)).returncode == 0
        seen |= check_restored(box, before, f"state {state}, uv {mode}")
    stale = [t for t in tokens if not any(covered(p, [t]) for p in seen)]
    assert not stale, f"the doc lists what no rollback leaves behind: {stale}"


# ── gh — 프리셋의 `requires` 가 이름을 요구한다(로그인은 필요 없다) ───────────────────────────────
# 서비스 PATH 로 이름을 찾는 쪽은 코디네이터다. `~/.local/bin` 에만 있는 이름은 안 보인다.

GH_URL = "https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_linux_amd64.tar.gz"


def gh_downloads(box: Box) -> list[str]:
    return [c for c in box.calls() if c.startswith("curl ") and "cli/cli" in c]


def run_gh(box: Box) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(box.local_bin / "gh"), "--version"],
        capture_output=True,
        text=True,
        timeout=10,
        env=box.env(),
        check=False,
    )


@needs_bash_run
@pytest.mark.parametrize("state,word", (("a", "new"), ("c", "had")))
def test_gh1_the_install_leaves_a_working_gh_and_a_marker(tmp_path, state, word):
    box, _ = fresh(tmp_path, "gh", state)
    own = (box.local_bin / "gh").read_bytes() if state == "c" else None
    assert_installed(box, box.run(install_file(box)), f"state {state}")
    shown = run_gh(box)
    assert shown.returncode == 0 and "gh version" in shown.stdout, (shown.stdout, shown.stderr)
    marker = box.share / "rcm-m16-made-gh"
    assert marker.read_text(encoding="utf-8").strip() == word
    got = gh_downloads(box)
    assert len(got) == 1 and got[0].endswith(GH_URL), got
    kept = box.local_bin / "gh.pre-m16"
    if own is None:
        assert not kept.exists()
    else:
        assert kept.read_bytes() == own, "a gh of the owner's must be copied to gh.pre-m16 first"


@needs_bash_run
def test_gh2_a_gh_that_runs_is_left_alone_and_a_rerun_skips(tmp_path):
    box, _ = fresh(tmp_path, "gh-have", "b")
    own = (box.local_bin / "gh").read_bytes()
    assert_installed(box, box.run(install_file(box)), "a gh that already runs")
    assert (box.local_bin / "gh").read_bytes() == own, "the owner's working gh was replaced"
    assert not (box.share / "rcm-m16-made-gh").exists(), "a gh that is left alone gets no marker"
    assert not gh_downloads(box), "a gh that already runs must not be downloaded"

    again, _ = fresh(tmp_path, "gh-twice", "a")
    assert_installed(again, again.run(install_file(again)), "first run")
    assert len(gh_downloads(again)) == 1
    settled = snapshot(again.home)
    assert_installed(again, again.run(install_file(again)), "second run")
    assert not gh_downloads(again), "the second run downloaded gh again"
    assert snapshot(again.home) == settled


@needs_bash_run
def test_gh3_the_rollback_puts_the_owners_own_gh_back_and_removes_ours(tmp_path):
    box, before = fresh(tmp_path, "gh-back", "c")
    own = (box.local_bin / "gh").read_bytes()
    assert_installed(box, box.run(install_file(box)), "state c")
    assert (box.local_bin / "gh").read_bytes() != own
    assert (box.local_bin / "gh.pre-m16").read_bytes() == own
    assert box.run(rollback_file(box)).returncode == 0
    assert (box.local_bin / "gh").read_bytes() == own, "the owner's gh did not come back"
    assert not (box.local_bin / "gh.pre-m16").exists()
    assert not (box.share / "rcm-m16-made-gh").exists()
    check_restored(box, before, "gh of the owner's")

    clean, start = fresh(tmp_path, "gh-new", "a")
    assert_installed(clean, clean.run(install_file(clean)), "state a")
    assert clean.run(rollback_file(clean)).returncode == 0
    assert not (clean.local_bin / "gh").exists(), "the gh this order made stayed after the rollback"
    check_restored(clean, start, "gh of ours")


@needs_bash_run
@pytest.mark.parametrize("state", ("e", "f"))
def test_gh8_an_owner_gh_that_is_a_link_is_saved_replaced_and_put_back(tmp_path, state):
    """e: a link to a gh that does not run; f: a dangling link. `install` must not write through."""
    box, before = fresh(tmp_path, f"gh-link-{state}", state)
    target = box.home / ".local/share/owner-gh/gh"
    kept = target.read_bytes() if target.exists() else None
    link = os.readlink(box.local_bin / "gh")
    assert_installed(box, box.run(install_file(box)), f"state {state}")
    gh = box.local_bin / "gh"
    assert not gh.is_symlink(), "the link of the owner's must be replaced, not written through"
    shown = run_gh(box)
    assert shown.returncode == 0 and "gh version" in shown.stdout, (shown.stdout, shown.stderr)
    saved = box.local_bin / "gh.pre-m16"
    assert saved.is_symlink() and os.readlink(saved) == link, "the link itself must be saved"
    if kept is not None:
        assert target.read_bytes() == kept, "the file the owner's link points at was written to"
    assert (box.share / "rcm-m16-made-gh").read_text(encoding="utf-8").strip() == "had"
    assert box.run(rollback_file(box)).returncode == 0
    assert (box.local_bin / "gh").is_symlink() and os.readlink(box.local_bin / "gh") == link
    check_restored(box, before, f"an owner's gh that is a link, state {state}")


@needs_bash_run
def test_gh9_the_launcher_of_step_8_still_finds_what_only_the_scripts_own_path_has(tmp_path):
    """The four names are on the service PATH, python3.14 only in ~/.local/bin."""
    box, _ = fresh(tmp_path, "svc-own", "a")
    svc = box.root / "svc-bin"
    for name, stub in (
        ("node", "node-stub.sh"),
        ("gitleaks", "gitleaks-stub.sh"),
        ("gh", "gh-stub.sh"),
    ):
        _put(svc / name, (box.state / stub).read_text(encoding="utf-8"))
    path = f"{svc}:{box.bin}"
    proc = box.run(install_file(box, svc=path), SCRIPT_NEEDS="python3.14")
    assert proc.returncode == 0, proc.stderr
    assert not re.search(r"^step 8: ", proc.stderr, re.M), proc.stderr
    assert f"rcm-ci preflight: python3.14 {box.local_bin}/python3.14" in proc.stdout, proc.stdout
    assert proc.stdout.rstrip().splitlines()[-1] == "exit 0"
    # a name that is in neither place: the launcher's own line is what ends it
    again = box.run(install_file(box, svc=path), SCRIPT_NEEDS="python3.14 nosuchtool")
    assert "nosuchtool missing" in again.stdout, again.stdout
    assert again.stdout.rstrip().splitlines()[-1] == "exit 75", again.stdout


@needs_bash_run
def test_gh4_a_required_tool_that_only_the_login_path_has_is_named(tmp_path):
    """`requires` is read on the service PATH; the block adds ~/.local/bin on its own."""
    box, before = fresh(tmp_path, "svc", "a")
    proc = box.run(install_file(box, svc=str(box.bin)))
    must_stop(proc, "a service PATH without ~/.local/bin")
    err = proc.stderr
    for name in ("node", "gitleaks", "gh"):
        assert re.search(rf"^step 8: {name} is only in \S*\.local/bin", err, re.M), (name, err)
    assert not re.search(r"^step 8: git ", err, re.M), "git is on the service PATH"
    assert re.search(r"add \S*\.local/bin .*PATH of the worker's service", err), err
    assert "restart" in err and "SVC_PATH" in err, err
    stop = STOP_LINE.search(err)
    assert stop and all(n in stop.group(0) for n in ("node", "gitleaks", "gh")), err
    assert os.path.exists(box.local_bin / "gh"), "the tools are installed; only the PATH is wrong"
    assert box.run(rollback_file(box)).returncode == 0
    check_restored(box, before, "service PATH without ~/.local/bin, rolled back")

    fixed, _ = fresh(tmp_path, "svc-fixed", "a")
    assert_installed(fixed, fixed.run(install_file(fixed)), "~/.local/bin on the service PATH")


@needs_bash_run
def test_gh4_a_required_tool_that_is_nowhere_is_named_too(tmp_path):
    box, _ = fresh(tmp_path, "svc-git", "a")
    proc = box.run(install_file(box, svc=str(box.local_bin)))
    must_stop(proc, "a service PATH with no git")
    assert re.search(r"^step 8: git is not on the service PATH", proc.stderr, re.M), proc.stderr
    assert STOP_LINE.search(proc.stderr).group(0).count("git") >= 1


def test_gh5_the_step_checks_every_name_the_preset_requires():
    block = install()
    step8 = block.split("# 8.")[1]
    loop = re.search(r"^for n in ([^;\n]+); do", step8, re.M)
    assert loop and loop.group(1).split() == ["git", "node", "gitleaks", "gh"], loop
    assert "hash -r" in step8, "a name hashed from ~/.local/bin must not pass for the service PATH"
    assert step8.index("for n in git") < step8.index("/bin/bash -c"), "check the names first"
    lines = ("# 8." + step8).splitlines()
    comment = squash(" ".join(ln.lstrip("# ") for ln in lines if ln.startswith("#")))
    assert "the worker looks each one up just before it starts a job" in comment, comment
    assert "coordinator" not in comment, "the worker checks `requires`, not the coordinator"
    assert "# 5." in block and "gh_${GHV}_linux_amd64" in block
    code = [ln for ln in block.splitlines() if not ln.lstrip().startswith("#")]
    assert not any("gh auth" in ln for ln in code), "gh needs no login: the name only has to exist"


def flat_of(text: str) -> str:
    return squash(prose(text))


def test_gh6_the_prose_says_how_requires_is_checked_and_that_gh_needs_no_login():
    sec = section()
    part = re.search(r"^### What the Linux path checks$(.+?)^### ", sec, re.M | re.S)
    assert part, "no «What the Linux path checks» part"
    para = paragraph(part.group(1), "`requires`")
    for needle in (
        "`git`",
        "`node`",
        "`gitleaks`",
        "`gh`",
        "The worker looks each name up",
        "just before it starts the job",
        "the `PATH` the job gets",
        "`PATH` of the worker's service",
        "`env_passthrough`",
        "replaces it",
        "required tool <name> is missing",
        "no status",
    ):
        assert needle in para, f"the paragraph on `requires` lacks {needle!r}: {para}"
    # 이름을 보는 쪽은 워커다 — 코디네이터가 잡이 시작되기 전에 본다는 옛 문장은 틀렸다
    for stale in ("The coordinator looks each name", "before the job starts"):
        assert stale not in para, f"the paragraph still says {stale!r}: {para}"
    assert "The coordinator checks one more thing" not in flat_of(sec)
    flat = squash(prose(sec))
    assert "gh auth login" in flat, "say that no login is needed"
    assert "`~/.local/bin` to the PATH of the worker's service" in flat, (
        "say what to do when a name is only in ~/.local/bin"
    )
    assert "rcm-m16-made-gh" in flat
    assert "`SVC_PATH` is the `PATH` the job gets only when" in flat, (
        "say that step 8 reads the PATH the owner typed: the job's PATH only if it is the service's"
    )


def test_gh7_the_changelog_names_gh_and_its_pr():
    entry = squash(released())
    assert "[#399](https://github.com/monocsp/remote_ci_monitor/pull/399)" in entry
    mine = next(e for e in re.split(r"\n(?=- )", released()) if "#399" in e)
    flat = squash(mine.split("\n\n")[0])
    assert "`gh`" in flat and "the service's `PATH`" in flat and "required tool" in flat, flat
    assert "the worker" in flat and "just before" in flat, "say who checks and when"
    assert "coordinator" not in flat.split("The section")[0], "the worker checks"


# ── 빌드 머신 확인 블록 ─────────────────────────────────────────────────────────


def build_block() -> str:
    mine = [b for b in sh_blocks() if heredoc(b) is not None and "save()" not in b]
    assert len(mine) == 1, f"expected one build machine block, found {len(mine)}"
    return mine[0]


@needs_bash_run
def test_x8_the_build_machine_check_needs_the_service_values_and_uses_them(tmp_path):
    box = Box(tmp_path)
    text = build_block()
    svc_home = box.root / "svc-home"
    script = _put(
        svc_home / ".config/rcm/scripts/rcm-ci.sh",
        "#!/bin/bash\necho 'rcm-ci preflight: build machine path: nothing to check here'\n",
    )
    assert script.exists()

    def fill(**values: str) -> Path:
        out = text
        for key, value in values.items():
            out = re.sub(rf"^{key}=\S*", f'{key}="{value}"', out, count=1, flags=re.M)
        return _put(box.root / "m16-build-check.sh", out, 0o644)

    for label, values in (
        ("nothing filled in", {}),
        ("only HOME", {"SVC_HOME": str(svc_home)}),
        ("only PATH", {"SVC_PATH": str(box.bin)}),
    ):
        r = box.run(fill(**values))
        assert r.returncode != 0, f"{label}: the block ran with an unset placeholder"
        assert "SVC_HOME" in r.stderr and "SVC_PATH" in r.stderr, r.stderr
        assert "exit " not in r.stdout, f"{label}: it ran the check: {r.stdout}"
    ok = box.run(fill(SVC_HOME=str(svc_home), SVC_PATH=str(box.bin)))
    assert ok.returncode == 0, ok.stderr
    assert ok.stdout.splitlines() == [
        "rcm-ci preflight: build machine path: nothing to check here",
        "exit 0",
    ], ok.stdout


# ── 4차 검토(P2-4) — 덜 된 되돌림은 성공이 아니다 · 서비스 PATH 자리 · 끊긴 시험 ──────────────────


@needs_bash_run
@pytest.mark.parametrize(
    "stuck,marker",
    (
        (".local/share/node", "node-dir"),
        (".local/bin/node.pre-m16", "node"),
        (".config/rcm/scripts/rcm-ci.sh", "script"),
    ),
    ids=("node-folder", "copy-of-your-node", "your-script"),
)
def test_x11_an_incomplete_rollback_says_so_keeps_the_flag_and_can_be_run_again(
    tmp_path, stuck, marker
):
    """N1 — 하나라도 못 지우면 0 으로 끝나지 않고, 실행 중 표지와 그 일의 표지를 남긴다."""
    box, before = fresh(tmp_path, "stuck", "c", "honor")
    cut = box.run(install_file(box), KILL_CMD="ln", KILL_NTH="4", KILL_MODE="before")
    assert cut.returncode == -9, "the install was not cut off where this test needs it"
    flag = box.share / "rcm-m16-running"
    assert flag.exists() and (box.share / f"rcm-m16-made-{marker}").exists()

    bad = box.run(rollback_file(box), FAIL_PATH=stuck)
    assert bad.returncode != 0, f"the rollback said it was done although {stuck} is still there"
    assert stuck in bad.stderr, f"it must say what is left:\n{bad.stderr[-600:]}"
    assert flag.exists(), "the running flag must stay while the rollback is incomplete"
    assert (box.share / f"rcm-m16-made-{marker}").exists(), "the marker of what is left must stay"
    again = box.run(install_file(box))
    must_stop(again, "install over an incomplete rollback")
    assert "rollback" in again.stderr.lower()

    good = box.run(rollback_file(box))
    assert good.returncode == 0, good.stderr
    assert not flag.exists()
    check_restored(box, before, f"{stuck} stuck, then rolled back again")


@needs_bash_run
@pytest.mark.parametrize(
    "value",
    (None, "", "bin:/usr/bin", "/usr/bin::/bin", "/usr/bin:", "~/bin:/usr/bin"),
    ids=("as-shipped", "empty", "relative-entry", "empty-entry", "trailing-colon", "tilde"),
)
def test_x9_the_install_needs_the_services_path_before_it_touches_anything(tmp_path, value):
    """N7 — SVC_PATH is a placeholder with absolute entries, never a default."""
    box = Box(tmp_path)
    text = install()
    if value is not None:
        fill = f'SVC_PATH="{value}"'
        text = re.sub(r"^SVC_PATH=[^\s#]*", lambda _: fill, text, count=1, flags=re.M)
    proc = box.run(_put(box.root / "m16-install.sh", text, 0o644))
    must_stop(proc, f"SVC_PATH={value!r}")
    assert "SVC_PATH" in proc.stderr, proc.stderr
    assert snapshot(box.home) == {}, "the block touched the home before it checked SVC_PATH"
    assert not box.calls(), f"the block ran commands before it checked SVC_PATH: {box.calls()[:3]}"


def test_r11_the_prose_says_to_roll_back_before_installing_by_hand():
    """N8 — a marker from a cut-off run is never decided again, so the order of the two matters."""
    flat = squash(prose(section()))
    assert "Run the rollback before you install" in flat, (
        "say that the rollback comes before a hand install of uv, rustup, node, gitleaks or Chrome"
    )
    assert "removes what the marker names" in flat


def _gone(pid: int) -> bool:
    """프로세스가 없거나 좀비(부모가 거두기를 기다리는 것)다."""
    seen = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=10
    ).stdout.strip()
    return not seen or seen.startswith("Z")


@needs_bash_run
def test_x10_a_timeout_ends_the_whole_process_group_and_fails(tmp_path):
    """N9 — the harness kills the block's group, not only its direct child."""
    box = Box(tmp_path)
    pidfile = box.root / "child.pid"
    script = _put(box.root / "hang.sh", f'/bin/sleep 300 &\necho $! > "{pidfile}"\nwait\n', 0o644)
    try:
        box.run(script, timeout=2)
        raised = False
    except (pytest.fail.Exception, subprocess.TimeoutExpired):
        raised = True
    pid = int(pidfile.read_text())
    gone = False
    for _ in range(100):  # 부모 없는 자식이 거두어지는 시간 — 시계가 아니라 상태를 본다
        gone = _gone(pid)
        if gone:
            break
        subprocess.run(["sleep", "0.1"], timeout=10, check=False)
    if not gone:  # 시험이 남긴 것은 시험이 치운다
        os.kill(pid, 9)
    assert gone, "a child of the block outlived the timeout"
    assert raised, "a timeout must fail the test"
