"""문서 잠금 — Windows(WSL) 길과 여러 서버 가운데 고르기 (dev-lite 카드 WW, 2026-11-26).

격리 에이전트 넷이 「Windows 에서 쓰면 잘 연결되나」, 「같은 망의 다른 컴퓨터를 찾아 붙나」 를
따라가 보고 찾은 것을 문서에 적었다. 이 파일은 그 글이 남아 있는지, 두 거울(usage.md ·
usage.ko.md)이 같은 단계를 같은 번호로 말하는지, 문서가 인용하는 안내 문구가 코드의 문구와
같은지(코드에서 읽어 견준다) 본다.

- WW4 사용 안내 3절의 「Windows (WSL)」: WSL2 Ubuntu 의 Python, pipx, `rcm setup --role client`,
  NAT 망과 mirrored 망, Tailscale, 저장소 자리와 CRLF, `--notify`.
- WW5 README 두 언어: Ubuntu 의 apt pipx 한 줄과 Python 이 낮은 배포판의 uv 길, Windows 문장의 두 절
  링크(네이티브와 WSL). PEP 668 이 왜 막는지는 사용 안내의 Windows 절(WW4)이 말한다.
- WW6 여러 서버: 클라이언트는 고르지 않고 멈춘다, `--server` · `client.toml` · `server_name` 으로
  하나를 적는다, `rcm setup --role client` 는 네트워크를 뒤지지 않는다, `advertise_name` 은
  server.toml 에 적는다.
- NW67 네이티브 Windows(docs/m5y-workplan.md): 사용 안내 3절의 「Windows」, 코드의 거절 문장,
  거절하는 명령의 목록, 「지원하지 않는다」는 옛 문장이 없는지.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from remote_ci_monitor import cli, worker_keeper
from remote_ci_monitor.config import load_server_config
from remote_ci_monitor.core import winrules
from test_docs_m5t import anchors, flat, numbered, rcm_lines, steps

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
README_KO = ROOT / "README.ko.md"
USAGE = ROOT / "docs" / "usage.md"
USAGE_KO = ROOT / "docs" / "usage.ko.md"
CONFIGURATION = ROOT / "docs" / "configuration.md"
OPERATING = ROOT / "docs" / "operating.md"
COMMANDS = ROOT / "docs" / "commands.md"
COMMANDS_KO = ROOT / "docs" / "commands.ko.md"
TEMPLATE = ROOT / "src" / "remote_ci_monitor" / "templates" / "worker.toml"
EXAMPLE = ROOT / "examples" / "worker.toml"
CLI_SRC = ROOT / "src" / "remote_ci_monitor" / "cli.py"
SETUP_SRC = ROOT / "src" / "remote_ci_monitor" / "setup.py"

USAGE_GUIDES = [pytest.param(USAGE, id="en"), pytest.param(USAGE_KO, id="ko")]
READMES = [pytest.param(README, id="en"), pytest.param(README_KO, id="ko")]
WINDOWS = "Windows (WSL)"
ANCHOR = "windows-wsl"
README_LINK = {README: "docs/usage.md", README_KO: "docs/usage.ko.md"}
#: 절 안에서 허용하는 바깥 링크는 Microsoft 의 WSL 네트워크 문서 하나다
MS_NETWORKING = re.compile(r"https://learn\.microsoft\.com/[a-z-]+/windows/wsl/networking")
#: 여러 서버가 보일 때 클라이언트가 멈추며 찍는 문장의 고정된 앞 · 뒤(`_resolve_server`)
SEVERAL_HEAD = "several rcm servers on this network:"
SEVERAL_TAIL = "pick one with --server or client.toml"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def windows_section(path: Path) -> str:
    """3절 안의 `### Windows (WSL)` — 다음 제목 직전까지."""
    sec = numbered(read(path), 3)
    m = re.search(rf"^### {re.escape(WINDOWS)}[ \t]*$", sec, re.M)
    assert m, f"{path.name}: no '### {WINDOWS}' in section 3"
    rest = sec[m.end() :]
    nxt = re.search(r"^##+ ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


# ── WW4 사용 안내의 Windows (WSL) ─────────────────────────────────────────────

WINDOWS_MUST = [
    ("Windows 11", r"Windows 11"),
    ("WSL2 Ubuntu", r"WSL2?\b.*Ubuntu|Ubuntu.*WSL2?\b"),
    ("Python floor", r"3\.11\.4"),
    ("22.04 is too old", r"22\.04.*3\.10|3\.10.*22\.04"),
    ("24.04 has 3.12", r"24\.04.*3\.12|3\.12.*24\.04"),
    ("pipx from apt", r"sudo apt install pipx"),
    ("ensurepath", r"pipx ensurepath"),
    ("PEP 668", r"PEP 668"),
    ("pip --user is refused", r"pip install --user pipx"),
    ("client setup", r"rcm setup --role client --server http://192\.0\.2\.\d+:8787 --yes"),
    ("the token", r"RCM_TOKEN"),
    ("IP over .local", r"\.local"),
    ("NAT network", r"NAT"),
    ("mirrored", r"networkingMode=mirrored"),
    ("wslconfig", r"\.wslconfig"),
    ("22H2", r"22H2"),
    ("mirrored is unconfirmed", r"not (been )?(confirmed|verified|tested)|확인(되|하)지 않았다"),
    ("server auto", r'server = "auto"'),
    ("Tailscale on Windows", r"Tailscale"),
    ("not under /mnt/c", r"/mnt/c"),
    ("execute bit", r"execute bit|실행 비트"),
    ("CRLF", r"core\.autocrlf"),
    ("gitattributes", r"\*\.sh text eol=lf"),
    ("notify", r"--notify"),
]


@pytest.mark.parametrize("path", USAGE_GUIDES)
@pytest.mark.parametrize(("what", "pattern"), WINDOWS_MUST, ids=[w for w, _ in WINDOWS_MUST])
def test_ww4_usage_windows_section_has(path: Path, what: str, pattern: str):
    sec = flat(windows_section(path))
    assert re.search(pattern, sec, re.S), f"{path.name} {WINDOWS} lacks {what}: /{pattern}/"


def test_ww4_usage_mirrors_number_the_same_windows_steps():
    got = [steps(windows_section(p)) for p in (USAGE, USAGE_KO)]
    assert got[0] == got[1], got
    assert len(got[0]) >= 5, got
    cmds = [rcm_lines(windows_section(p)) for p in (USAGE, USAGE_KO)]
    assert cmds[0] == cmds[1], cmds
    assert cmds[0], "no rcm command in a code block"


@pytest.mark.parametrize("path", USAGE_GUIDES)
def test_ww4_usage_windows_section_quotes_the_wsl_hint_from_the_code(path: Path):
    sec = flat(windows_section(path))
    assert cli.DISCOVER_ADDRESS_HINT in sec, path.name
    assert cli.WSL_MULTICAST_HINT in sec, path.name


@pytest.mark.parametrize("path", USAGE_GUIDES)
def test_ww4_usage_windows_section_links_only_the_microsoft_networking_page(path: Path):
    """명령과 예시 주소 안의 URL 은 링크가 아니다 — 마크다운 링크 `](…)` 만 센다."""
    links = re.findall(r"\]\((https?://[^)\s]+)\)", windows_section(path))
    assert links, f"{path.name}: no link to the WSL networking page"
    assert all(MS_NETWORKING.fullmatch(u) for u in links), links


@pytest.mark.parametrize("path", USAGE_GUIDES)
def test_ww4_usage_windows_section_uses_documentation_addresses_only(path: Path):
    """공개 레포 — 예시 주소는 문서용 대역(192.0.2.x)만 쓴다."""
    ips = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", windows_section(path))
    assert ips, f"{path.name}: no example address"
    assert all(ip.startswith("192.0.2.") for ip in ips), ips


# ── NW67 네이티브 Windows 절(docs/m5y-workplan.md §1.1) ──────────────────────

NATIVE = "Windows"
NATIVE_ANCHOR = "windows"
#: 네이티브 Windows 를 지원하지 않는다는 옛 문장들
OLD_CLAIM = re.compile(
    r"native Windows is (still )?not supported|Windows is (out of scope|not supported)"
    r"|rcm does not run on Windows|Windows 는 빌드 머신으로 지원하지 않"
    r"|Windows 자체에서는 돌지 않|네이티브 Windows 는 (지원하지 않|안 된)",
    re.I,
)
#: 열린 명령 — 안내가 이름을 대고 코드가 거절하지 않는다. M17 PR4 가 코디네이터 명령을, PR7 이
#: 서버 역할의 `setup` 과 `init worker --service-file` 을 열어 Windows 가 거절하는 명령은 없다
OPENED = {
    "rcm serve": ["serve"],
    "rcm token": ["token", "list"],
    "rcm init server": ["init", "server"],
    "rcm gc --dry-run --config": ["gc", "--dry-run", "--config", "s.toml"],
    "rcm check --config": ["check", "--config", "s.toml"],
    "rcm doctor": ["doctor", "--role", "coordinator"],
    "rcm setup": ["setup", "--role", "coordinator", "--yes"],
    "rcm init worker --service-file": ["init", "worker", "--service-file", "x"],
}


def native_section(path: Path) -> str:
    """3절 안의 `### Windows` — 다음 제목 직전까지(`####` 는 포함)."""
    sec = numbered(read(path), 3)
    m = re.search(rf"^### {NATIVE}[ \t]*$", sec, re.M)
    assert m, f"{path.name}: no '### {NATIVE}' in section 3"
    rest = sec[m.end() :]
    nxt = re.search(r"^##{1,2} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


@pytest.mark.parametrize("path", USAGE_GUIDES)
def test_nw67_the_windows_section_no_longer_quotes_a_refusal_of_setup(path: Path):
    """PR7 이 코디네이터 역할의 `setup` 을 열었다 — 절이 옛 거절 문장을 싣지 않고 설치를 말한다."""
    said = winrules.not_supported("rcm setup --role coordinator")
    section = native_section(path)
    assert f"rcm: {said}" not in section, path.name
    assert "not supported on Windows" not in section, path.name


def test_nw67_the_refusal_names_the_section_that_exists():
    """거절이 가리키는 「docs/usage.md «Windows»」 가 두 안내에 있고 옛 앵커도 남아 있다."""
    assert f"docs/usage.md «{NATIVE}»" in winrules.not_supported("rcm serve")
    for path in (USAGE, USAGE_KO):
        assert {NATIVE_ANCHOR, ANCHOR} <= anchors(path), path.name


@pytest.mark.parametrize("path", [README, README_KO, USAGE, USAGE_KO, CONFIGURATION, OPERATING])
def test_nw67_no_document_says_that_native_windows_is_not_supported(path: Path):
    found = OLD_CLAIM.search(flat(read(path)))
    assert found is None, f"{path.name}: {found and found.group()!r}"


NATIVE_MUST = [
    ("Windows 11", r"Windows 11"),
    ("the coordinator runs here", r"coordinator.{0,160}`rcm serve`|코디네이터.{0,160}`rcm serve`"),
    ("the other way", rf"\]\(#{ANCHOR}\)"),
    ("sh and bash", r"`sh`.{0,60}`bash`"),
    ("two machines on one PC", r"two machines|머신 둘"),
    ("the Store Python is refused", r"Microsoft Store"),
    ("the client", r"rcm setup --role client --pair --server http://192\.0\.2\.10:8787"),
    ("the worker", r"rcm setup --role worker --pair --lanes 1 --server http://192\.0\.2\.10:8787"),
    ("the boot task", r"schtasks /Create /TN 'com\.remote-ci-monitor\.worker' /XML"),
    ("setting up a coordinator", r"rcm setup --role coordinator --bind 192\.0\.2\.10 --yes"),
    ("the coordinator's boot task", r"com\.remote-ci-monitor\.server"),
    ("the revert", r"rcm setup --revert-network"),
    ("the one record", r"%ProgramData%\\rcm\\installed\.json"),
    ("a task that is not setup's is kept", r"schtasks /Delete /TN"),
    ("one administrator window", r"administrator PowerShell|관리자 PowerShell"),
    ("the log", r"worker\.log"),
    ("the installer", r"rcm-install-windows\.cmd"),
    ("following works", r"follows? the server's version by itself|스스로 서버 버전을 따라"),
    ("the first release that runs here", r"after v0\.15\.1|v0\.15\.1 다음 판"),
    ("the task itself was not tried", r"task has not been tried|예약 작업은 아직 시험하지 못했다"),
    ("a job ends with the worker", r"worker (stops|ends|dies)|워커가 (멈추|끝나|죽)"),
    ("names Windows cannot hold", r"`aux\.txt`"),
    ("the mode of artifacts", r"0644"),
    ("cmd.exe reads them again", r"`& \| < > \^ %`"),
    ("the access list", r"icacls"),
    ("load is unknown", r"`—` for the load|부하를 `—`"),
    ("the first sample has no CPU", r"first sample|첫 표본"),
    ("a screen", r"screen|화면"),
    ("Windows PowerShell 5.1", r"Windows PowerShell 5\.1"),
    ("what is not verified", r"[Nn]ot verified|확인하지 못했다"),
    ("over a restart", r"restart of Windows|Windows 를 재시작"),
]


@pytest.mark.parametrize("path", USAGE_GUIDES)
@pytest.mark.parametrize(("what", "pattern"), NATIVE_MUST, ids=[w for w, _ in NATIVE_MUST])
def test_nw67_the_windows_section_has(path: Path, what: str, pattern: str):
    sec = flat(native_section(path))
    assert re.search(pattern, sec), f"{path.name} {NATIVE} lacks {what}: /{pattern}/"


def test_the_operating_guide_has_the_waits_of_the_keeper():
    text = flat(read(OPERATING))
    first, longest = int(worker_keeper.FIRST_WAIT), int(worker_keeper.LONGEST_WAIT)
    assert f"after {first} seconds at first, later up to {longest} seconds apart" in text


def test_nw67_both_guides_show_the_same_windows_steps_and_blocks():
    en, ko = native_section(USAGE), native_section(USAGE_KO)
    assert steps(en) == steps(ko) and len(steps(en)) >= 5, (steps(en), steps(ko))
    found = [re.findall(r"```(\w+)\n(.*?)```", sec, re.S) for sec in (en, ko)]
    blocks = [
        [(kind, re.sub(r"<[^>]*>|\s+#.*", "", body).split()) for kind, body in one] for one in found
    ]
    assert blocks[0] == blocks[1]


@pytest.mark.parametrize("path", USAGE_GUIDES)
def test_nw67_the_windows_section_names_no_real_address_or_account(path: Path):
    sec = native_section(path)
    ips = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", sec)
    assert ips and all(ip.startswith("192.0.2.") for ip in ips), ips
    assert not re.search(r"[A-Za-z]:\\Users\\|S-1-5-21-", sec), path.name


@pytest.mark.parametrize("path", USAGE_GUIDES)
def test_nw67_the_example_preset_loads_and_needs_no_unix_shell(path: Path, tmp_path: Path):
    blocks = re.findall(r"```toml\n(.*?)```", native_section(path), re.S)
    assert len(blocks) == 1, path.name
    conf = tmp_path / "server.toml"
    # 안내의 블록은 단계 목록 안이라 들여쓰기가 있다 — TOML 은 앞의 빈칸을 보지 않는다
    conf.write_text(f'[server]\ndata_dir = "{tmp_path.as_posix()}/d"\n{blocks[0]}', "utf-8")
    (preset,) = load_server_config(conf, check_tools=False).presets
    assert preset.pool == "windows"
    assert preset.argv[0] not in ("sh", "bash") and preset.argv[0] in preset.requires


@pytest.mark.parametrize("path", [COMMANDS, COMMANDS_KO], ids=["en", "ko"])
def test_nw67_the_command_reference_names_the_commands_that_are_open_on_windows(path: Path):
    """목록의 명령을 코드가 거절하지 않고 안내가 이름을 댄다. 절 이름 없이 문단 하나를 찾는다."""
    paras = [p for p in re.split(r"\n\s*\n", read(path)) if "`rcm gc --dry-run --config`" in p]
    assert len(paras) == 1, f"{path.name}: {len(paras)} paragraphs"
    para = flat(paras[0])
    parser = cli.build_parser()
    for name, argv in OPENED.items():
        assert f"`{name}`" in para, f"{path.name} lacks {name}"
        assert cli._refused_on_windows(parser.parse_args(argv)) is None, name
    for word in (
        "coordinator",
        "coordinator-worker",
        'implementation = "rust"',
        f"#{NATIVE_ANCHOR}",
    ):
        assert word in para, f"{path.name} lacks {word}"


def test_nw67_the_probe_table_says_that_timeout_also_means_not_started():
    row = next(
        ln for ln in read(CONFIGURATION).splitlines() if ln.startswith("| `timeout` | still")
    )
    assert "could not be started" in row and "Windows" in row, row


@pytest.mark.parametrize("path", [TEMPLATE, EXAMPLE], ids=["template", "example"])
def test_nw67_the_worker_template_names_the_command_windows_has(path: Path):
    """Windows 의 워커는 `rcm setup --role worker` 로 올린다. 틀의 머리글이 그것을 말한다."""
    head = read(path).partition("\nserver = ")[0]
    line = next((ln for ln in head.splitlines() if "Windows" in ln), "")
    assert "rcm setup --role worker" in line, head


def test_nw67_the_plan_lists_the_new_modules_and_no_longer_puts_windows_out_of_scope():
    """PLAN E5 · E6(§5). 모듈 구조의 새 이름은 실제 파일이다."""
    plan = read(ROOT / "PLAN.md")
    assert "Windows 는 범위 밖" not in plan
    tree = plan.partition("## 패키지·모듈 구조")[2].partition("## 테스트·품질")[0]
    for name in ("winapi", "winproc", "winfiles", "core/winrules", "worker_keeper"):
        assert re.search(rf"^ +{name.rpartition('/')[2]}\.py +#", tree, re.M), name
        assert (ROOT / "src" / "remote_ci_monitor" / f"{name}.py").is_file(), name


# ── WW5 README ───────────────────────────────────────────────────────────────


INSTALL = {README: "Install", README_KO: "설치"}


def install(path: Path) -> str:
    text = read(path)
    m = re.search(rf"^## {INSTALL[path]}[ \t]*$", text, re.M)
    assert m, f"{path.name}: no '## {INSTALL[path]}'"
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


@pytest.mark.parametrize("path", READMES)
def test_ww5_readme_install_names_a_way_that_works_on_each_distribution(path: Path):
    """PEP 668 배포판은 `pip install --user pipx` 를 거절한다. 그래서 README 는 그 줄을 싣지 않고
    Ubuntu 24.04 이상은 apt 의 pipx 로, 시스템 Python 이 3.11.4 보다 낮은 Debian 12 · Ubuntu 22.04
    는 자기 Python 을 가져오는 uv 로 보낸다."""
    sec = flat(install(path))
    assert "pip install --user" not in sec, path.name
    ubuntu = next((ln for ln in install(path).splitlines() if "Ubuntu 24.04" in ln), "")
    assert "`sudo apt install pipx && pipx ensurepath`" in ubuntu and "WSL" in ubuntu, path.name
    old = re.search(r"3\.11\.4[^.]{0,30}\(Debian 12, Ubuntu 22\.04\).*", sec)
    assert old, f"{path.name}: nothing for a system Python older than 3.11.4"
    assert (
        "`uv tool install --python 3.12 git+https://github.com/monocsp/remote_ci_monitor`"
        in old.group(0)
    ), path.name


@pytest.mark.parametrize("path", READMES)
def test_ww5_readme_windows_sentence_links_both_windows_sections(path: Path):
    """첫 절이 Windows 11 컴퓨터의 두 길(Windows 자체와 WSL)을 말하고 각각의 절로 보낸다."""
    head = flat(read(path)).partition("Status: **")[0]
    tail = head[head.index("Windows 11") :]
    for anchor in (NATIVE_ANCHOR, ANCHOR):
        assert f"]({README_LINK[path]}#{anchor})" in tail, f"{path.name}: {tail!r}"


# ── WW6 여러 서버 가운데 고르기 ───────────────────────────────────────────────


def test_ww6_the_quoted_several_servers_message_is_the_codes():
    """문서가 인용하는 앞 · 뒤가 `_resolve_server` 의 문장 그대로다."""
    src = read(CLI_SRC)
    assert SEVERAL_HEAD in src and f"— {SEVERAL_TAIL}" in src


SEVERAL_MUST = [
    ("the message", re.escape(SEVERAL_HEAD) + r" … — " + re.escape(SEVERAL_TAIL)),
    ("the client does not pick", r"does not pick|고르지 않"),
    ("--server", r"--server"),
    ("client.toml server", r"client\.toml"),
    ("worker server_name", r"server_name"),
    (
        "setup does not search",
        r"rcm setup --role client.{0,40}(does not|never) (search|look)"
        r"|rcm setup --role client.{0,60}(찾지|뒤지지) 않",
    ),
    ("server auto", r'server = "auto"'),
    ("advertise_name in server.toml", r"advertise_name.*server\.toml|server\.toml.*advertise_name"),
]


def several_paragraph(path: Path) -> str:
    """3절에서 여러 서버를 말하는 문단."""
    sec = numbered(read(path), 3)
    paras = [p for p in re.split(r"\n\s*\n", sec) if SEVERAL_HEAD in p]
    assert len(paras) == 1, f"{path.name}: {len(paras)} paragraphs quote {SEVERAL_HEAD!r}"
    return flat(paras[0])


@pytest.mark.parametrize("path", USAGE_GUIDES)
@pytest.mark.parametrize(("what", "pattern"), SEVERAL_MUST, ids=[w for w, _ in SEVERAL_MUST])
def test_ww6_usage_section_3_says_how_to_pick_one_of_several(path: Path, what: str, pattern: str):
    assert re.search(pattern, several_paragraph(path)), f"{path.name} lacks {what}: /{pattern}/"


def client_files(path: Path) -> str:
    text = read(path)
    m = re.search(r"^## Client and worker files[ \t]*$", text, re.M)
    assert m, "no '## Client and worker files'"
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.M)
    return flat(rest[: nxt.start()] if nxt else rest)


@pytest.mark.parametrize(("what", "pattern"), SEVERAL_MUST, ids=[w for w, _ in SEVERAL_MUST])
def test_ww6_configuration_client_files_say_how_to_pick_one_of_several(what: str, pattern: str):
    assert re.search(pattern, client_files(CONFIGURATION)), f"lacks {what}: /{pattern}/"


def test_ww6_setup_really_refuses_auto_and_has_no_advertise_name_flag():
    """문서의 두 말이 코드와 맞는다 — setup 은 `server = "auto"` 를 쓰지 않고 `--server` 가
    필요하다, `advertise_name` 을 받는 setup 플래그는 없다."""
    setup_src = read(SETUP_SRC)
    assert 'setup does not write server = "auto"' in setup_src
    assert "--advertise-name" not in read(CLI_SRC) + setup_src
