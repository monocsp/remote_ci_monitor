"""M8 PR2 — `[[tools]]` 의 새 키와 한 단계의 검사(docs/m8-workplan.md §4.4 · IN94).

설정 검사는 서버가 기동할 때 한 번, 서브가 받은 명세에 다시 한 번 돈다. 한 단계(argv)의 검사는
함수 하나 `config.tool_argv_problem(argv, described)` 다. 진짜 설정 파일을 `load_server_config`
로 읽고, 외부 프로세스나 네트워크는 쓰지 않는다.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from remote_ci_monitor.config import ConfigError, load_server_config, tool_argv_problem

TOOL = "rcm-m8-fvm"
HEAD = """[server]
data_dir = "{data}"

[[presets]]
name = "app"
argv = ["true"]
requires = ["rcm-m8-fvm"]

[[probes]]
name = "java"
argv = ["java", "-version"]

[[tools]]
name = "node"
docs = "https://example.invalid/node"
"""


def load(tmp_path: Path, tool_lines: str, *, head: str = HEAD):
    p = tmp_path / "server.toml"
    p.write_text(
        head.format(data=tmp_path / "data")
        + f'\n[[tools]]\nname = "{TOOL}"\ndocs = "https://example.invalid/fvm"\n{tool_lines}\n',
        encoding="utf-8",
    )
    return load_server_config(p, environ={}, check_tools=False)


# ── IN94 ─────────────────────────────────────────────────────────────────────

#: (줄 하나, 에러 글에 든 낱말) — 서버 기동이 그 도구의 이름을 대고 멈춘다
BAD_TOOLS = {
    "sudo": ('install_argv = { darwin = [["sudo", "brew", "install", "x"]] }', "argv[0] 'sudo'"),
    "shell": ('install_argv = { darwin = [["sh", "-c", "x"]] }', "argv[0] 'sh'"),
    "absolute python": (
        'install_argv = { darwin = [["/usr/bin/python3", "x.py"]] }',
        "argv[0] 'python3'",
    ),
    "perl": ('install_argv = { darwin = [["perl", "x.pl"]] }', "argv[0] 'perl'"),
    "a tool of the same config (node)": (
        'install_argv = { darwin = [["node", "x.js"]] }',
        "argv[0] 'node' is a tool or probe program",
    ),
    "a probe program of the same config (java)": (
        'install_argv = { darwin = [["java", "-jar", "x.jar"]] }',
        "argv[0] 'java' is a tool or probe program",
    ),
    "code flag in argv[1]": (
        'install_argv = { darwin = [["brew", "-e", "x"]] }',
        "argv[1] '-e' runs code",
    ),
    "a step that is not a list": (
        'install_argv = { darwin = ["brew install x"] }',
        "step 1 must be a list",
    ),
    "an os value that is not a list": (
        'install_argv = { darwin = "brew install x" }',
        "install_argv.darwin must be a list",
    ),
    "a control character": (
        'install_argv = { darwin = [["brew", "a\\u0007b"]] }',
        "control character",
    ),
    "a bidi override": ('install_argv = { darwin = [["brew", "a\\u202eb"]] }', "control character"),
    "33 elements": ('install_argv = { darwin = [["brew"' + ', "a"' * 32 + "]] }", "at most 32"),
    "9 steps": (
        "install_argv = { darwin = [" + ", ".join(['["brew", "x"]'] * 9) + "] }",
        "1 to 8 steps",
    ),
    "an unknown os key": (
        'install_argv = { windows = [["brew", "x"]] }',
        "unknown install_argv key(s): windows",
    ),
    "an unknown install_admin os": ('install_admin = ["windows"]', "unknown install_admin"),
    "two capture groups": ("version_capture = '(a)(b)'", "exactly one group"),
    "a capture that does not compile": ("version_capture = '('", "does not compile"),
    "a probe that does not exist": (
        'version_probe = "no-such-probe"',
        "'no-such-probe' is not a [[probes]] name",
    ),
    "dot-dot in bin_dirs": ('bin_dirs = { darwin = ["~/x/../y"] }', "must not hold .."),
    "a relative bin dir": ('bin_dirs = { darwin = ["bin"] }', "must be absolute"),
    "a placeholder that is not {version}": (
        'install_argv = { darwin = [["brew", "install", "{name}"]] }',
        "placeholder other than {version}",
    ),
    "a placeholder as the program": (
        'install_argv = { darwin = [["{version}", "x"]] }',
        "argv[0] must not hold a placeholder",
    ),
}


@pytest.mark.parametrize("what", sorted(BAD_TOOLS))
def test_in94_a_bad_install_method_stops_the_server_and_names_the_tool(tmp_path, what):
    lines, needle = BAD_TOOLS[what]
    with pytest.raises(ConfigError) as e:
        load(tmp_path, lines)
    assert TOOL in str(e.value), (what, str(e.value))
    assert needle in str(e.value), (what, str(e.value))


def test_in94_the_catalog_shaped_method_starts_and_is_read_back(tmp_path):
    """대조: 템플릿 목록과 같은 꼴 — `brew` · `fvm` 으로 시작하는 단계는 통과한다."""
    cfg = load(
        tmp_path,
        'install_argv = { darwin = [["brew", "install", "fvm"], ["fvm", "install", "{version}"],'
        ' ["fvm", "global", "{version}"]] }\n'
        'install_admin = []\nversion_probe = "java"\n'
        'version_capture = \'"frameworkVersion": "([0-9][0-9.]*)"\'\n'
        'bin_dirs = { darwin = ["~/fvm/default/bin", "/opt/x/{version}/bin"] }',
    )
    tool = next(t for t in cfg.tools if t.name == TOOL)
    assert tool.install_argv == {
        "darwin": (
            ("brew", "install", "fvm"),
            ("fvm", "install", "{version}"),
            ("fvm", "global", "{version}"),
        )
    }
    assert tool.install_admin == ()
    assert tool.version_probe == "java"
    assert tool.version_capture == '"frameworkVersion": "([0-9][0-9.]*)"'
    assert tool.bin_dirs == {"darwin": ("~/fvm/default/bin", "/opt/x/{version}/bin")}
    node = next(t for t in cfg.tools if t.name == "node")
    assert node.install_argv == {} and node.version_probe is None


def test_in94_a_tool_without_the_new_keys_reads_as_before(tmp_path):
    cfg = load(tmp_path, '[tools.install]\ndarwin = "brew install fvm"')
    tool = next(t for t in cfg.tools if t.name == TOOL)
    assert tool.install == {"darwin": "brew install fvm"}
    assert (tool.install_argv, tool.install_admin, tool.bin_dirs) == ({}, (), {})
    assert (tool.version_capture, tool.version_probe) == (None, None)


# ── 한 단계의 검사(함수) ─────────────────────────────────────────────────────


def test_in94_tool_argv_problem_refuses_each_rule_and_accepts_a_plain_step():
    described = frozenset({"node", "java"})
    assert tool_argv_problem(["brew", "install", "fvm"], described) is None
    assert tool_argv_problem(["/opt/homebrew/bin/brew", "install", "x"], described) is None
    for bad in (
        ["sudo", "brew"],
        ["su", "root"],
        ["doas", "x"],
        ["pkexec", "x"],
        ["bash", "-c", "x"],
        ["/bin/zsh", "x"],
        ["env", "x"],
        ["osascript", "x"],
        ["ruby", "x"],
        ["python3.13", "x"],
        ["python", "x"],
        ["./brew", "x"],
        ["bin/brew", "x"],
        [""],
        [],
        ["brew", "-c", "x"],
        ["brew", "--eval", "x"],
        ["brew", "--command", "x"],
        ["brew", "-E", "x"],
        ["brew", "a‮b"],
        ["brew", "a​b"],
        ["brew", "a\nb"],
        ["brew", 1],
        "brew install x",
        None,
    ):
        assert tool_argv_problem(bad, described), bad


def test_in94_described_programs_are_refused_by_their_basename(tmp_path):
    described = frozenset({"node", "java"})
    for bad in (["node", "x.js"], ["/opt/homebrew/bin/node", "x"], ["java", "-jar", "x"]):
        assert tool_argv_problem(bad, described), bad
    # 같은 단계라도 설정이 그 프로그램을 기술하지 않으면 통과한다
    assert tool_argv_problem(["node", "x.js"], frozenset()) is None


def test_in94_the_only_placeholder_is_version_and_a_filled_step_passes_again():
    assert tool_argv_problem(["fvm", "install", "{version}"], frozenset()) is None
    assert tool_argv_problem(["fvm", "install", "{name}"], frozenset())
    assert tool_argv_problem(["fvm", "install", "{version"], frozenset())
    assert tool_argv_problem(["fvm", "install", "3.44.8"], frozenset()) is None
    assert tool_argv_problem(["{version}", "install"], frozenset())


def test_in94_a_step_has_one_to_thirty_two_strings():
    assert tool_argv_problem(["brew", *["a"] * 31], frozenset()) is None
    assert tool_argv_problem(["brew", *["a"] * 32], frozenset())


# ══ 격리 검토 1라운드(batch-2) ═══════════════════════════════════════════════════════════════════

CONFIG_DOC = Path(__file__).resolve().parents[1] / "docs" / "configuration.md"


def test_in94_the_example_in_the_configuration_guide_loads(tmp_path):
    # Opus #3: 문서의 `[[tools]]` 예가 실제로 읽힌다(도구 이름 `flutter` 는 그 프로브 `flutter`)
    text = CONFIG_DOC.read_text(encoding="utf-8")
    start = text.index("#### Matching the coordinator's versions")
    block = text[start:].split("```toml\n", 1)[1].split("\n```", 1)[0]
    p = tmp_path / "server.toml"
    p.write_text(f'[server]\ndata_dir = "{tmp_path / "data"}"\n\n{block}\n', encoding="utf-8")
    cfg = load_server_config(p, environ={}, check_tools=False)
    tool = next(t for t in cfg.tools if t.name == "flutter")
    assert tool.install_argv["darwin"][1] == ("fvm", "install", "{version}")
    assert tool.version_probe == "flutter" and tool.version_capture and tool.bin_dirs


@pytest.mark.parametrize(
    "program",
    [
        "/bin/BASH",
        "/usr/bin/SUDO",
        "Sudo",
        "PERL",
        "ſudo",  # U+017F: casefold 는 `sudo` 로 접는다
        "Python3",
        "ENV",
        "perl5.34",
        "ruby3.2",
        "busybox",
        "nohup",
        "nice",
        "xargs",
        "time",
        "timeout",
        "stdbuf",
        "setsid",
    ],
)
def test_in94_the_refusal_ignores_case_and_covers_versioned_interpreters_and_wrappers(program):
    from remote_ci_monitor.config import tool_argv_problem

    assert tool_argv_problem([program, "x"], frozenset()), program


def test_in94_a_described_program_is_matched_without_case():
    from remote_ci_monitor.config import tool_argv_problem

    assert tool_argv_problem(["Node", "x.js"], frozenset({"node"}))
    assert tool_argv_problem(["node", "x.js"], frozenset({"NODE"}))


@pytest.mark.parametrize("flag", ["--eval=process.exit()", "--command=x", "--EVAL=x"])
def test_in94_a_code_flag_with_an_equals_sign_is_refused(flag):
    from remote_ci_monitor.config import tool_argv_problem

    assert tool_argv_problem(["brew", flag], frozenset())


def test_in94_a_bin_dir_holds_no_path_separator(tmp_path):
    with pytest.raises(ConfigError) as e:
        load(tmp_path, 'bin_dirs = { darwin = ["/opt/x:."] }')
    assert TOOL in str(e.value) and "':'" in str(e.value)


@pytest.mark.parametrize("pattern", ["(a+)+b", "(a*)*b", "((?:a|aa)+)b", "([0-9]+)+\\."])
def test_in94_a_capture_that_can_backtrack_forever_is_refused(tmp_path, pattern):
    # Sonnet T12: 되풀이 안의 되풀이 · 되풀이 안의 갈래
    with pytest.raises(ConfigError) as e:
        load(tmp_path, f"version_capture = '{pattern}'")
    assert TOOL in str(e.value) and "backtrack" in str(e.value)


def test_in94_the_captures_the_guide_and_the_catalog_use_still_load(tmp_path):
    for pattern in (
        r'"frameworkVersion": "([0-9][0-9.]*)"',
        r"Python ([0-9]+\.[0-9]+)",
        r"^v([0-9]+)\.",
        r'version "([0-9]+)',
    ):
        cfg = load(tmp_path, f"version_capture = '{pattern}'")
        assert cfg.tools[-1].version_capture == pattern


# ══ 격리 검토 2라운드(batch-3) ═══════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "program",
    [
        "arch",
        "xcrun",
        "caffeinate",
        "script",
        "ssh",
        "ash",
        "mksh",
        "pwsh",
        "pypy3",
        "pypy",
        "php",
        "php8.2",
        "nodejs",
        "gtimeout",
        "gnice",
        "chroot",
        "ionice",
        "/usr/bin/ARCH",
    ],
)
def test_in94_more_programs_that_start_other_programs_are_refused(program):
    from remote_ci_monitor.config import tool_argv_problem

    assert tool_argv_problem([program, "x"], frozenset()), program


@pytest.mark.parametrize("flag", ["--to-command=sh", "--TO-COMMAND=x", "--use-compress-program=x"])
def test_in94_tar_may_not_run_a_program(flag):
    from remote_ci_monitor.config import tool_argv_problem

    assert tool_argv_problem(["tar", "-xf", "a.tar", flag], frozenset())
    assert tool_argv_problem(["tar", "-xf", "a.tar"], frozenset()) is None


@pytest.mark.parametrize("program", ["ruby-build", "ruby-install", "perlbrew", "rubygems"])
def test_in94_installers_named_like_an_interpreter_pass_again(program):
    from remote_ci_monitor.config import tool_argv_problem

    assert tool_argv_problem([program, "install", "x"], frozenset()) is None


@pytest.mark.parametrize("program", ["perl", "perl5", "perl5.34", "ruby", "ruby3.2", "Ruby3.2"])
def test_in94_the_interpreter_name_alone_or_with_a_version_is_still_refused(program):
    from remote_ci_monitor.config import tool_argv_problem

    assert tool_argv_problem([program, "x"], frozenset()), program


@pytest.mark.parametrize(
    "pattern",
    [
        "(aa?)+b",  # 반복 안의 `?`
        "(?:a?){40}(a{40})c",  # 고정 반복 안의 `?`
        "(a)a*a*a*a*b",  # 바뀌는 반복이 너무 많다
        "(.*).*.*.*.*x",
        "([0-9]+(?:\\.[0-9]+)*)",  # 평범하지만 반복 안의 반복이다
    ],
)
def test_in94_a_capture_with_a_changing_repeat_inside_a_repeat_or_too_many_is_refused(
    tmp_path, pattern
):
    with pytest.raises(ConfigError) as e:
        load(tmp_path, f"version_capture = '{pattern}'")
    assert TOOL in str(e.value) and "backtrack" in str(e.value)
    assert "([0-9][0-9.]*)" in str(e.value)  # 대신 쓸 꼴을 알려 준다


@pytest.mark.parametrize(
    "pattern",
    [
        r'"frameworkVersion": "([0-9][0-9.]*)"',
        r"Python ([0-9]+\.[0-9]+)",
        r"^v([0-9]+)\.",
        r'version "([0-9]+)',
        r"(\d+\.\d+\.\d+)",
        r"Xcode ([0-9.]+)",
        r"Docker version ([0-9]+\.[0-9]+\.[0-9]+)",
        r"^.*?([0-9]+\.[0-9]+)",
        r"(?i)java ([0-9]+)",
    ],
)
def test_in94_the_ordinary_version_patterns_still_load(tmp_path, pattern):
    cfg = load(tmp_path, f"version_capture = '{pattern}'")
    assert cfg.tools[-1].version_capture == pattern


def test_in94_a_huge_repeat_count_is_a_config_error_naming_the_tool(tmp_path):
    # Opus F6: `OverflowError` 가 아니라 도구 이름을 댄 `ConfigError`
    with pytest.raises(ConfigError) as e:
        load(tmp_path, "version_capture = '(a{99999999999999999999})'")
    assert TOOL in str(e.value) and "version_capture" in str(e.value)


# ══ 격리 검토 3라운드(batch-4) ═══════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "pattern",
    [
        "(x)?(?(1)(?:a+)+b|c)",  # 조건 묶음 안에 숨은 반복
        "(x)?(?(1)d|(?:a+)+b)",
        "(a)(?(1)b|c)",  # 평범한 조건 묶음도 버전 패턴에는 필요 없다
        "(a)\\1",  # 되돌아보기
    ],
)
def test_in94_a_capture_uses_only_syntax_the_check_knows(tmp_path, pattern):
    # Opus G1 · Sonnet N15b: 아는 구문만 통과한다 — 모르는 구문은 거절한다
    with pytest.raises(ConfigError) as e:
        load(tmp_path, f"version_capture = '{pattern}'")
    assert TOOL in str(e.value) and "not allowed" in str(e.value)


@pytest.mark.parametrize(
    "pattern", ["(a{301})", "((?:){100000})", "(a{1,301})", "([0-9]{1,300}){1}"]
)
def test_in94_a_finite_repeat_above_300_is_refused(tmp_path, pattern):
    # Opus G2: 끝이 있는 반복의 위 값이 300 을 넘는다
    if pattern.endswith("{1}"):
        with_ok = load(tmp_path, f"version_capture = '{pattern}'")  # 300 이하는 실린다
        assert with_ok.tools[-1].version_capture == pattern
        return
    with pytest.raises(ConfigError) as e:
        load(tmp_path, f"version_capture = '{pattern}'")
    assert TOOL in str(e.value) and "300" in str(e.value)


@pytest.mark.parametrize(
    "pattern",
    [
        r"v?([0-9]+\.[0-9]+\.[0-9]+)",
        r"([0-9]+\.[0-9]+(?:\.[0-9]+)?)",
        r"v?([0-9]+)(?:\.[0-9]+)?(?:\.[0-9]+)?",
    ],
)
def test_in94_plain_semver_patterns_with_an_optional_part_load(tmp_path, pattern):
    # Sonnet N13b: `?` 는 값싼 것으로 따로 센다
    assert load(tmp_path, f"version_capture = '{pattern}'").tools[-1].version_capture == pattern


@pytest.mark.parametrize(
    "pattern",
    [
        r"([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)",  # 많이 도는 반복 넷
        r"v?w?x?(y?)",  # `?` 넷
        r"(a?)+b",  # 반복 안의 `?` 는 그대로 거절이다
    ],
)
def test_in94_the_two_caps_still_hold(tmp_path, pattern):
    with pytest.raises(ConfigError) as e:
        load(tmp_path, f"version_capture = '{pattern}'")
    assert TOOL in str(e.value)


# ══ 격리 검토 4라운드(batch-5) ═══════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "pattern",
    [
        "(?:(?:(?:(?=a){300}){300}){300}){300}(a)",  # 낱개는 300 이지만 곱이 8 십억이다
        "((?:(?:a{20}){20}){20})",  # 20 × 20 × 20
        "((?:a{301}))",
    ],
)
def test_in94_the_product_of_nested_fixed_counts_is_limited_to_300(tmp_path, pattern):
    # Opus H2
    with pytest.raises(ConfigError) as e:
        load(tmp_path, f"version_capture = '{pattern}'")
    assert TOOL in str(e.value) and "300" in str(e.value)


def test_in94_nested_counts_whose_product_is_300_or_less_load(tmp_path):
    for pattern in ("((?:a{15}){20})", "((?:(?:a{5}){6}){10})", "(a{300})"):
        assert load(tmp_path, f"version_capture = '{pattern}'").tools[-1].version_capture == pattern


def test_in94_a_missing_parser_constant_refuses_the_key_and_names_the_tool(tmp_path, monkeypatch):
    # Opus: 이 파이썬에서 파서 상수 이름이 바뀌었다. 설정 읽기는 터지지 않고 ConfigError 다
    import re._constants as consts

    monkeypatch.delattr(consts, "ATOMIC_GROUP")
    with pytest.raises(ConfigError) as e:
        load(tmp_path, r"version_capture = 'v ([0-9.]+)'")
    assert TOOL in str(e.value) and "cannot check" in str(e.value)
    # 키를 쓰지 않은 설정은 영향이 없다
    assert load(tmp_path, "").tools[-1].version_capture is None
