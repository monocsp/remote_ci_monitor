"""M17 PR9a — 도구 설치의 두 관문과 설정의 OS 키 `windows`(docs/m17-workplan.md §4.11, 결정 775 ·
779).

단계를 만드는 `doctor.plan_method` 와 단계를 읽는 `core/install.parse_tools` 가 Windows 에서
허용 표에 없는 단계를 거절하는지 본다. Windows 를 흉내 낸다 — 플랫폼 이름 `"win32"` 를 인자로
넘기므로 Linux 와 macOS 에서도 돈다. 도구는 하나도 설치하지 않는다.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import capabilities, doctor
from remote_ci_monitor.config import ConfigError, load_server_config
from remote_ci_monitor.core import doctor as dc
from remote_ci_monitor.core import install as ci

ROOT = Path(__file__).resolve().parents[1]
# 표의 한 줄(결정 779): gh 는 사용자 범위 설치기가 있다
GH = ["winget", "install", "--id", "GitHub.cli", "-e", "--source", "winget", "--scope", "user"]
NODE = ["winget", "install", "--id", "OpenJS.NodeJS.LTS", "-e", "--source", "winget"]
GIT = ["winget", "install", "--id", "Git.Git", "-e", "--source", "winget", "--scope", "user"]
VS = [
    "winget",
    "install",
    "--id",
    "Microsoft.VisualStudio.2022.BuildTools",
    "-e",
    "--source",
    "winget",
    "--override",
    "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended",
]


def info(*steps: list[str], key: str = "windows", admin: tuple[str, ...] = (), **more: Any):
    """`doctor.tool_methods` 가 만드는 한 도구의 방법."""
    return {
        "install_argv": {key: [list(s) for s in steps]},
        "install_admin": list(admin),
        "version_probe": more.pop("probe", "x"),
        "version_capture": more.pop("capture", None),
        "bin_dirs": more.pop("bin_dirs", {}),
    }


def plan(*steps: list[str], reference: str | None = None, **more: Any):
    return doctor.plan_method(info(*steps, **more), reference, "win32", frozenset())


def _server(tmp_path: Path, tools: str):
    path = tmp_path / "server.toml"
    data = (tmp_path / "data").as_posix()
    path.write_text(f'[server]\ndata_dir = "{data}"\n\n{tools}', encoding="utf-8")
    return load_server_config(path, environ={}, check_tools=False)


GH_TOOL = (
    '[[tools]]\nname = "gh"\ndocs = "https://cli.github.com/"\n'
    'install = { windows = "winget install --id GitHub.cli" }\n'
    'install_argv = { windows = [["winget", "install", "--id", "GitHub.cli", "-e", "--source",'
    ' "winget", "--scope", "user"]] }\n'
    'install_admin = ["windows"]\n'
    "bin_dirs = { windows = ['%LOCALAPPDATA%\\Microsoft\\WinGet\\Links',"
    " '%ProgramFiles%\\GitHub CLI\\{version}\\bin'] }\n"
)


# ═════════════════════════════════════════════════════════════════════════════
# WM89 — `[[tools]]` 의 OS 키 `windows`(결정 775)
# ═════════════════════════════════════════════════════════════════════════════


def test_wm89_a_windows_tool_entry_passes_the_config_check(tmp_path):
    # WM89 — 모양은 darwin · linux 와 같다
    cfg = _server(tmp_path, GH_TOOL)
    (tool,) = cfg.tools
    assert tool.install == {"windows": "winget install --id GitHub.cli"}
    assert tool.install_argv == {"windows": (tuple(GH),)}
    assert tool.install_admin == ("windows",)
    assert tool.bin_dirs == {
        "windows": (
            "%LOCALAPPDATA%\\Microsoft\\WinGet\\Links",
            "%ProgramFiles%\\GitHub CLI\\{version}\\bin",
        )
    }


def test_wm89_an_unknown_os_key_is_still_refused(tmp_path):
    with pytest.raises(ConfigError, match="unknown install_argv key.*freebsd"):
        _server(tmp_path, '[[tools]]\nname = "x"\ninstall_argv = { freebsd = [["pkg", "x"]] }\n')
    with pytest.raises(ConfigError, match="unknown install_admin os key.*freebsd"):
        _server(tmp_path, '[[tools]]\nname = "x"\ninstall_admin = ["freebsd"]\n')
    with pytest.raises(ConfigError, match="unknown install key.*freebsd"):
        _server(tmp_path, '[[tools]]\nname = "x"\ninstall = { freebsd = "pkg" }\n')


@pytest.mark.parametrize(
    "path",
    [
        "/opt/gh/bin",
        "~/gh/bin",
        "bin",
        "C:\\a;C:\\b",
        "C:\\tools\\bin",  # 알려진 변수 밖의 드라이브 경로는 PATH 에 쓰지 않는다
        "D:\\x",
        "%LOCALAPPDATA%",
        "%LOCALAPPDATA%\\a;%USERPROFILE%\\b",
        "%SystemRoot%\\System32",
        "C:\\a\\..\\b",
        "%PATH%\\x",
        "\\\\host\\s\\x",
    ],
)
def test_wm89_a_windows_bin_dir_is_an_absolute_windows_folder(tmp_path, path):
    line = "bin_dirs = { windows = ['" + path + "'] }\n"
    with pytest.raises(
        ConfigError, match=r"bin_dirs\.windows .*(absolute Windows folder|must not hold [.][.])"
    ):
        _server(tmp_path, '[[tools]]\nname = "x"\n' + line)


@pytest.mark.parametrize(
    "path",
    [
        "%LOCALAPPDATA%\\Programs\\x\\{version}\\bin",
        "%ProgramFiles%\\GitHub CLI",
        "%USERPROFILE%\\.cargo\\bin\\",
        "%APPDATA%\\x y\\bin",
        "%ProgramData%\\chocolatey\\bin",
    ],
)
def test_wm89_good_windows_bin_dirs(tmp_path, path):
    cfg = _server(tmp_path, '[[tools]]\nname = "x"\nbin_dirs = { windows = [\'' + path + "'] }\n")
    assert cfg.tools[0].bin_dirs == {"windows": (path,)}


def test_wm89_a_posix_folder_is_still_a_posix_folder_for_the_other_keys(tmp_path):
    cfg = _server(tmp_path, '[[tools]]\nname = "x"\nbin_dirs = { darwin = ["~/x/bin"] }\n')
    assert cfg.tools[0].bin_dirs == {"darwin": ("~/x/bin",)}
    with pytest.raises(ConfigError, match="must be absolute"):
        _server(tmp_path, "[[tools]]\nname = \"x\"\nbin_dirs = { darwin = ['C:\\x'] }\n")


def test_wm89_the_windows_worker_reads_the_windows_key():
    # WM89 — Windows 워커의 doctor 가 그 값을 보인다. 지금은 Windows 가 `any` 만 본다(결정 470)
    assert dc.install_os_key("win32") == "windows"
    assert dc.install_os_key("darwin") == "darwin" and dc.install_os_key("linux") == "linux"
    assert dc.os_keys("win32") == ["windows", "any"]
    hints = dc.tool_hints(
        [{"name": "gh", "docs": "d", "install": {"windows": "W", "any": "A", "darwin": "D"}}]
    )
    assert dc.install_text("gh", hints, "win32") == "W"
    assert dc.install_text("gh", hints, "darwin") == "D"
    only_any = dc.tool_hints([{"name": "gh", "install": {"any": "A"}}])
    assert dc.install_text("gh", only_any, "win32") == "A"
    method, refused = plan(GH)
    assert refused is None and method == {"steps": [GH], "admin": False, "bin_dirs": []}


def test_wm89_the_spec_carries_the_windows_values_in_the_same_shape(tmp_path):
    cfg = _server(tmp_path, GH_TOOL)

    class Server(capabilities.CapabilitiesMixin):
        def __init__(self) -> None:
            self.config = cfg
            self._epoch, self._reloads = 1, 0

        def local_references(self) -> dict[str, str]:
            return {}

        def _guarded(self, _what: str, call: Any) -> Any:
            return call()

    (tool,) = Server().worker_spec("default")["tools"]
    assert set(tool) == {
        "name",
        "docs",
        "install",
        "install_argv",
        "install_admin",
        "version_probe",
        "version_capture",
        "bin_dirs",
    }
    assert tool["install_argv"] == {"windows": [GH]}
    assert tool["install"] == {"windows": "winget install --id GitHub.cli"}
    assert tool["install_admin"] == ["windows"]


@pytest.mark.parametrize(
    "name", ["examples/server.toml", "src/remote_ci_monitor/templates/server.toml"]
)
def test_wm89_the_catalog_has_a_windows_example_that_the_worker_would_run(name, tmp_path):
    # 템플릿과 예시의 카탈로그에 `windows` 예가 있고, 그 단계가 허용 표를 통과한다
    lines = [
        ln
        for ln in (ROOT / name).read_text(encoding="utf-8").splitlines()
        if ln.startswith("# install_argv") and "windows" in ln
    ]
    assert lines, name
    from remote_ci_monitor.core import wintools

    for line in lines:
        cfg = _server(tmp_path, '[[tools]]\nname = "x"\n' + line[2:] + "\n")
        for steps in cfg.tools[0].install_argv.values():
            gated, why = wintools.gate_steps([list(s) for s in steps])
            assert gated is not None, (name, why)


# ═════════════════════════════════════════════════════════════════════════════
# WM93 · WM134 — 두 관문: `plan_method` 와 `parse_tools`
# ═════════════════════════════════════════════════════════════════════════════

NOT_ALLOWED = {
    "an id that is not in the table": ["winget", "install", "--id", "Evil.Tool", "-e"],
    "another source": [*GH[:6], "msstore", "--scope", "user"],
    "an override on an id without one": [*GH, "--override", "calc.exe"],
    "a different override on vs": [*VS[:-1], "--quiet"],
    "a semicolon in the id": ["winget", "install", "--id", "GitHub.cli;calc"],
    "two ids": ["winget", "install", "--id", "GitHub.cli", "--id", "Evil.Tool"],
    "a chained command": [*GH, "&&", "calc"],
    "a program that is not winget": ["powershell", "-c", "calc"],
    "winget by a path": ["C:\\x\\winget.exe", "install", "--id", "GitHub.cli"],
    "uninstall": ["winget", "uninstall", "--id", "GitHub.cli"],
    "an extra flag": [*GH, "--force"],
    "a missing id": ["winget", "install"],
    "the order changed": ["winget", "install", "-e", "--id", "GitHub.cli", "--source", "winget"],
    "a version in the middle": [*GH[:3], "--version", "1.0", *GH[3:]],
    "a version with a space": [*GH, "--version", "1.0 --force"],
    "a version that starts with a letter": [*GH, "--version", "v1.0"],
    "a version with a newline": [*GH, "--version", "1.0\n"],
    "a version that is too long": [*GH, "--version", "1" * 33],
    "a version with a semicolon": [*GH, "--version", "1.0;calc"],
}


@pytest.mark.parametrize("what", sorted(NOT_ALLOWED))
def test_wm93_plan_method_refuses_a_step_that_is_not_in_the_table(what):
    # WM93 — 실행하지 않고 「손으로 칠 명령」 으로만 보인다. 승격 0
    step = NOT_ALLOWED[what]
    method, refused = plan(step, admin=("windows",))
    assert method is None, what
    assert refused and "type:" in refused, (what, refused)
    command = subprocess.list2cmdline(step)
    if command.isprintable():
        assert command in refused, (what, refused)


@pytest.mark.parametrize("what", sorted(NOT_ALLOWED))
def test_wm134_the_old_install_route_refuses_it_again(what, monkeypatch):
    # WM134 — M8 의 기존 길(`parse_tools`)에 표에 없는 Windows 단계가 들어와도 돌지 않는다.
    # `plan_method` 를 거치지 않은 문서다 — 두 관문 가운데 둘째만 본다
    step = NOT_ALLOWED[what]
    document = {
        "to_install": [
            {
                "tool": "t",
                "reason": "missing",
                "method": {"steps": [step], "admin": True, "bin_dirs": []},
            }
        ]
    }
    monkeypatch.setattr(sys, "platform", "win32")  # 플랫폼을 안 주면 이 프로세스의 것이다
    (item,) = ci.parse_tools(document).items
    assert item.steps == () and not item.runnable, what
    assert item.refused and "type:" in item.refused
    assert item.admin is False
    (again,) = ci.parse_tools(document, "win32").items
    assert again.steps == () and again.refused == item.refused


def test_wm134_a_step_of_the_any_key_is_gated_on_windows_too():
    # `any` 의 단계도 Windows 에서는 표에 든 것만 간다 — 옛 길로 `fvm` 이 도는 일이 없다
    method, refused = plan(["fvm", "install", "3.1"], key="any")
    assert method is None and "type:" in refused


def test_wm134_the_other_systems_are_unchanged():
    # POSIX 의 길은 그대로다: 같은 단계가 darwin 에서는 통과한다
    method, refused = doctor.plan_method(
        info(["fvm", "install", "3.1"], key="darwin"), None, "darwin", frozenset()
    )
    assert refused is None and method["steps"] == [["fvm", "install", "3.1"]]
    document = {
        "to_install": [
            {"tool": "t", "method": {"steps": [["fvm", "install", "3.1"]], "admin": True}}
        ]
    }
    (item,) = ci.parse_tools(document, "darwin").items
    assert item.steps == (("fvm", "install", "3.1"),) and item.admin is True


@pytest.mark.parametrize(
    "step,expected",
    [
        (GH, GH),
        (["winget", "install", "--id", "GitHub.cli"], GH),  # 짧은 꼴은 표의 argv 가 된다
        (["winget", "install", "--id", "Git.Git"], GIT),
        (NODE, NODE),
        (VS, VS),
        ([*GH, "--version", "2.40.1"], [*GH, "--version", "2.40.1"]),
        (
            ["winget", "install", "--id", "GitHub.cli", "--version", "2.40.1"],
            [*GH, "--version", "2.40.1"],
        ),
    ],
)
def test_wm134_what_runs_is_the_tables_argv_not_the_mains(step, expected):
    # WM134 — 메인이 짧게 줘도 실행하는 것은 표의 argv 다
    method, refused = plan(step)
    assert refused is None and method["steps"] == [expected]
    document = {"to_install": [{"tool": "t", "method": {"steps": [step]}}]}
    (item,) = ci.parse_tools(document, "win32").items
    assert item.steps == (tuple(expected),) and item.runnable


# ═════════════════════════════════════════════════════════════════════════════
# WM129 · WM133 — 판과 관리자 여부
# ═════════════════════════════════════════════════════════════════════════════


def test_wm129_a_version_from_the_main_is_carried_into_the_argv():
    # WM129 의 단위 부분 — 동의 화면과 실행은 test_m17_pr9a_tools.py
    method, refused = plan([*GH, "--version", "1.0.0"])
    assert refused is None and method["steps"] == [[*GH, "--version", "1.0.0"]]


def test_wm129_the_version_placeholder_is_read_from_the_mains_value_and_is_checked():
    step = [*GH, "--version", "{version}"]
    method, refused = plan(
        step, reference="gh version 2.40.1 (2026)", capture=r"gh version ([0-9][0-9.]*)", probe="gh"
    )
    assert refused is None and method["steps"] == [[*GH, "--version", "2.40.1"]]
    # M8 의 판 꼴은 글자로 시작하는 판을 받는다. Windows 의 표는 숫자로 시작하는 판만 받는다
    method, refused = plan(
        step, reference="gh version v2.40", capture=r"gh version (\S+)", probe="gh"
    )
    assert method is None and "type:" in refused


def test_wm133_install_admin_windows_from_the_main_is_ignored():
    # WM133 — 관리자 여부는 표에서만 정한다(승격 0)
    method, refused = plan(GH, admin=("windows",))
    assert refused is None and method["admin"] is False
    method, _ = plan(GH, key="any", admin=("any",))
    assert method["admin"] is False
    document = {"to_install": [{"tool": "gh", "method": {"steps": [GH], "admin": True}}]}
    (item,) = ci.parse_tools(document, "win32").items
    assert item.admin is False and item.runnable


def test_wm89_windows_bin_dirs_are_checked_with_the_windows_rule_by_both_gates():
    method, refused = plan(GH, bin_dirs={"windows": ["%LOCALAPPDATA%\\x\\bin"]})
    assert refused is None and method["bin_dirs"] == ["%LOCALAPPDATA%\\x\\bin"]
    method, refused = plan(GH, bin_dirs={"windows": ["/opt/x/bin"]})
    assert method is None and "absolute Windows folder" in refused
    document = {
        "to_install": [{"tool": "t", "method": {"steps": [GH], "bin_dirs": ["C:\\a;C:\\b"]}}]
    }
    (item,) = ci.parse_tools(document, "win32").items
    assert item.steps == () and "absolute Windows folder" in item.refused


def test_the_screen_line_of_a_windows_tool_is_typed_the_windows_way():
    document = {"to_install": [{"tool": "vs", "method": {"steps": [VS]}}]}
    view = ci.parse_tools(document, "win32")
    line = ci.tool_line(view.items[0], "win32")
    assert subprocess.list2cmdline(VS) in line and "'" not in line
    assert ci.os_word("win32") == "windows"
