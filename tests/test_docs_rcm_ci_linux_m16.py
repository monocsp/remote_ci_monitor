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

import re
import shutil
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
PINNED = {"NV": "22.22.3", "GV": "8.30.1", "CFT": "159.0.8154.112"}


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


def unreleased() -> str:
    text = read(CHANGELOG)
    m = re.search(r"^## \[Unreleased\]$(.+?)(?=^## \[)", text, re.M | re.S)
    assert m, "CHANGELOG.md has no [Unreleased] part"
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
        "the Unreleased changelog": unreleased(),
    }
    for where, text in wide.items():
        for banned in ("/Users/", "/home/", "mac2-worker"):
            assert banned not in text, f"{where} contains {banned!r}"
    assert "SVC_PATH=/usr/local/bin:/usr/bin:/bin" in install(), "SVC_PATH is a generic placeholder"


def test_lc38_the_changelog_has_the_entry():
    entry = squash(unreleased())
    assert "examples/preset/rcm-ci-linux.toml" in entry, "[Unreleased] must name the example file"
    assert TITLE in entry, f"the entry must name the section «{TITLE}»"


# ── 2차 검토(P2-2) — 오너가 붙여 넣는 설치 · 되돌림 글이 오너의 도구를 지우거나 가리지 않는다 ─────
# 이 시험들은 글을 읽을 뿐 설치 글을 돌리지 않는다(`bash -n` 은 문법만 본다).

#: 이 순서가 `~/.local/bin` 에 만들 수 있는 이름의 전부 — 이름마다 표지 하나
LINKED = ("python3.11", "python3.14", "node", "npm", "npx", "gitleaks", "google-chrome")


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


def test_r2_every_name_this_order_links_has_a_marker_and_the_rollback_obeys_it():
    block, back = install(), rollback_code()
    for name in ("python3.11", "python3.14", "gitleaks", "google-chrome"):
        assert f"save {name}" in block, f"no save {name}"
        assert f"mark {name}" in block[block.index(f"save {name}") :], f"no marker for {name}"
    loops = [ln for ln in block.splitlines() if "save $b" in ln]
    assert any("for b in node npm npx" in ln and "mark $b" in ln for ln in loops), loops
    for name in ("node-dir", "chrome-dir"):
        assert f"rcm-m16-made-{name}" in block or f"mark {name}" in block, (
            f"the install writes no folder marker {name}"
        )
    names = re.search(r"^for n in ([^;\n]+); do", back, re.M)
    assert names and set(names.group(1).split()) == set(LINKED), names and names.group(1)
    assert '[ -e "$MK/rcm-m16-made-$n" ] || continue' in back, "a tool goes only with its marker"
    assert 'rm -f "$MK/rcm-m16-made-$n"' in back, "the marker goes too, so a second run is a no-op"
    for name in LINKED:
        assert not re.search(rf"\brm\b[^\n]*\.local/bin/{re.escape(name)}\b", back), (
            f"the rollback removes {name} without looking at its marker"
        )
    for folder in ("node-dir", "chrome-dir", "uv", "rust"):
        assert re.search(rf"drop {folder} ", back), f"the rollback has no `drop {folder} …`"
    flat = squash(rollback())
    for marker in ("node", "gitleaks", "google-chrome"):
        assert f"rcm-m16-made-{marker}" in flat, f"the rollback prose lacks rcm-m16-made-{marker}"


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


def test_r5_nothing_in_local_bin_changes_before_its_download_succeeded():
    block = install()
    assert re.search(r"^set -e\b", block, re.M), "the block must stop at the first failure"
    assert block.index("set -e") < block.index("curl"), "set -e must precede the first curl"
    assert not re.search(r"\|\s*(sh|bash|tar)\b", block), "nothing may be piped into sh or tar"
    assert "die()" in block and "download failed" in block
    for later, earlier in (
        ("save $b", 'get "https://nodejs.org'),
        ("save gitleaks", 'get "https://github.com/gitleaks'),
        ("save python3.11", '"$UV" python install'),
        ("save google-chrome", 'ldd "$C"'),
        ("save google-chrome", "--dump-dom"),
    ):
        assert block.index(earlier) < block.index(later), f"{later!r} must come after {earlier!r}"
    assert not re.search(r'ldd "\$C"[^\n]*(?<!\|)\|(?!\|)', block), (
        "the ldd check must not be a pipe"
    )
    assert '*"not found"*' in block, "a missing library must stop the block with one line"


def test_r6_save_skips_only_what_this_order_made_and_never_overwrites_a_backup():
    m = re.search(r"^save\(\) \{[^\n]*\n(.*?)^\}$", install(), re.M | re.S)
    assert m, "save() must be a multi-line function ending in a } at the line start"
    body = m.group(1)
    assert "rcm-m16-made-$1" in body, "save skips only a name with this order's marker"
    for guess in ("readlink", "chrome-for-testing", ".local/share/"):
        assert guess not in body, f"save still guesses by {guess!r}"
    line = next((ln for ln in body.splitlines() if '.pre-m16" ]' in ln and "die" in ln), None)
    assert line, "save must stop when <name>.pre-m16 already exists"
    assert "mv -f" not in body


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
