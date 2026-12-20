"""PowerShell 로 방화벽 규칙과 망 범주를 읽고 바꾼다(M17 §4.5).

승격된 쪽(`elevated`)이 쓴다. 여기 있는 스크립트 만드는 함수는 **검사를 거친 값만** 글자에 넣는다.

- 규칙 이름은 `installed.rule_problem` 을 통과한 `rcm-tcp-<포트>` 와 `rcm-mdns` 뿐이다. 와일드카드
  · 따옴표 · 공백이 들어갈 수 없다(WM139 · WM170).
- 망 범주는 **프로필 이름이 아니라 정수 인터페이스 색인**으로 바꾼다. 프로필 이름(Wi-Fi 이름)은 남이
  정할 수 있는 글자라 명령에 넣지 않는다(WM140). 어느 프로필인지는 GUID 로 찾는다.
- 스크립트는 `-EncodedCommand` 로 건넨다. 명령 줄에 따옴표를 겹칠 일이 없다.
- 규칙은 **포트에** 묶는다. 프로그램에 묶지 않는다(`-Program Any`, WM108) — Python 을 올려 경로가
  바뀌어도 규칙이 맞다.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path, PureWindowsPath
from typing import Any

from . import installed, winapi

#: `NetworkCategory` 가 숫자로 올 때의 이름
_CATEGORY_NAMES = {0: "Public", 1: "Private", 2: "DomainAuthenticated"}
CATEGORIES = frozenset(_CATEGORY_NAMES.values())
PROTOCOLS = frozenset({"TCP", "UDP"})
MDNS_PORT = 5353


class Duplicate(str):
    """`Real.firewall_new` 가 「같은 이름의 규칙이 이미 있다」(Windows 오류 183)를 알아봤을 때
    돌려주는 **종류**다. 글이 같다고 중복이 아니다 — 보통의 오류가 같은 글을 달고 와도 이 종류가
    아니다(N10)."""


#: 그 결과의 글. 이 종류만이 WM153 의 받아들이기(adopt)로 간다 — 다른 만들기 오류는 모르는
#: 결과다(H7)
DUPLICATE = Duplicate("a rule with that name already exists")
#: `rule_script_new` 가 같은 이름의 규칙 오류(Windows 오류 183)를 알아봤을 때 표준 출력에 쓰는 표지
DUPLICATE_MARK = "rcm-duplicate-rule"
_DISPLAY = re.compile(r"rcm [0-9a-z]{1,5}")
#: 읽기 전용 조회가 받는 이름(검사 없는 읽기 시험이 쓴다). 따옴표와 와일드카드가 없다
_SAFE_NAME = re.compile(r"[A-Za-z0-9_.-]{1,80}")
#: 모든 스크립트의 첫 줄 자리 — `Real._ps` 가 이 줄을 `module_path_line` 으로 바꿔 보낸다. 모듈
#: (`NetSecurity` · `NetConnection` · `ScheduledTasks`)을 이 컴퓨터의 시스템 폴더에서만 찾아,
#: 사용자가 고칠 수 있는 `PSModulePath` 의 모듈이 승격된 쪽에서 돌 수 없다
MODULE_PATH_LINE = "# the module path is set when the script is sent"


def module_path_line(system: str) -> str:
    """`PSModulePath` 를 `system`(Windows 에 물어 얻은 `System32`) 아래 모듈 폴더 하나로 고정하는
    줄. 환경 변수(`SystemRoot`)는 사용자가 바꿀 수 있어 읽지 않는다."""
    modules = PureWindowsPath(system) / "WindowsPowerShell" / "v1.0" / "Modules"
    return "$env:PSModulePath = '" + str(modules).replace("'", "''") + "'"


PREAMBLE = (
    MODULE_PATH_LINE + "\n"
    "$ErrorActionPreference = 'Stop'\n"
    "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)\n"
)


# ── 스크립트 ─────────────────────────────────────────────────────────────────


def _name(name: object) -> str:
    problem = installed.rule_problem(name)
    if problem is not None:
        raise ValueError(problem)
    assert isinstance(name, str)
    return name


def profiles_script() -> str:
    """연결된 망 프로필의 색인 · 인터페이스 GUID · 이름 · 범주를 JSON 으로."""
    return (
        PREAMBLE + "$out = @(Get-NetConnectionProfile | ForEach-Object {\n"
        "  $a = Get-NetAdapter -InterfaceIndex $_.InterfaceIndex -ErrorAction Stop\n"
        '  if (-not $a) { throw "no adapter answered for the connection profile $($_.Name)" }\n'
        "  [pscustomobject]@{ index = [int]$_.InterfaceIndex;"
        " guid = [string]$a.InterfaceGuid; name = [string]$_.Name;"
        " category = [string]$_.NetworkCategory }\n"
        "})\n"
        "if ($out.Count -gt 0) { ConvertTo-Json -Compress -InputObject $out }\n"
    )


#: 「없다」(ObjectNotFound)만 없는 것으로 읽는다. 다른 오류는 읽지 못한 것이다 — 없다고 잘못 말하면
#: 기록을 지우거나 같은 이름으로 다시 만들려 한다
_NOT_FOUND = (
    "catch { if ($_.CategoryInfo.Category -eq 'ObjectNotFound') { $%s = $null } else { throw } }\n"
)


def _rule_get(name: str, *, active: bool = False) -> str:
    """규칙 하나를 읽는 스크립트. `active` 면 합쳐진 실제 정책(`-PolicyStore ActiveStore`)에서
    읽는다 — 그룹 정책 · MDM 이 덮거나 지운 규칙은 거기서 다르게 보인다(O2)."""
    store = " -PolicyStore ActiveStore" if active else ""
    return (
        PREAMBLE
        + f"try {{ $r = Get-NetFirewallRule -Name '{name}'{store} -ErrorAction Stop }}\n"
        + _NOT_FOUND % "r"
        + "if ($r) {\n"
        "  $p = $r | Get-NetFirewallPortFilter\n"
        "  $a = $r | Get-NetFirewallApplicationFilter\n"
        "  $d = $r | Get-NetFirewallAddressFilter\n"
        "  [pscustomobject]@{ name = [string]$r.Name; display = [string]$r.DisplayName;"
        " direction = [string]$r.Direction; action = [string]$r.Action;"
        " enabled = [string]$r.Enabled; profile = [string]$r.Profile;"
        " protocol = [string]$p.Protocol; local_port = [string]$p.LocalPort;"
        " program = [string]$a.Program; remote_address = [string]$d.RemoteAddress;"
        " local_address = [string]$d.LocalAddress }"
        " | ConvertTo-Json -Compress\n"
        "}\n"
    )


def rule_script_get(name: str) -> str:
    """이름이 `rcm-tcp-<포트>` · `rcm-mdns` 인 규칙 하나를 JSON 으로. 없으면 아무것도 쓰지
    않는다."""
    return _rule_get(_name(name))


def rule_script_get_active(name: str) -> str:
    """`rule_script_get` 와 같되 실제로 적용되는 정책(`ActiveStore`)에서 읽는다(O2)."""
    return _rule_get(_name(name), active=True)


def rule_script_remove(name: str) -> str:
    return PREAMBLE + f"Remove-NetFirewallRule -Name '{_name(name)}'\n"


def rule_script_new(name: str, display: str, protocol: str, port: Any) -> str:
    """포트에 묶은 들어오는 허용 규칙. 프로그램을 묻지 않고(`-Program Any`) 사설 · 도메인 망에만,
    원격 주소 제한은 없다(결정 755)."""
    checked = _name(name)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError(f"the port {port!r} is not a number from 1 to 65535")
    if protocol not in PROTOCOLS:
        raise ValueError(f"the protocol {protocol!r} is not TCP or UDP")
    tcp = installed.tcp_port(checked)
    if (port, protocol) != ((tcp, "TCP") if tcp else (MDNS_PORT, "UDP")):
        raise ValueError(f"the port {port} and protocol {protocol} do not fit the rule name")
    if not isinstance(display, str) or _DISPLAY.fullmatch(display) is None:
        raise ValueError(f"the display name {display!r} is not one rcm gives a rule")
    # 같은 이름의 규칙이 이미 있다는 오류(183)만 표지로 알린다 — 다른 오류는 그대로 던진다(H7)
    return (
        PREAMBLE
        + "try {\n"
        + f"  New-NetFirewallRule -Name '{checked}' -DisplayName '{display}' -Direction Inbound"
        f" -Action Allow -Protocol {protocol} -LocalPort {port} -Program Any"
        " -Profile Private,Domain | Out-Null\n"
        "} catch {\n"
        "  if ($_.FullyQualifiedErrorId -match 'Windows System Error 183|0x800700B7'"
        " -or $_.Exception.HResult -eq -2147023673"
        " -or [string]$_.Exception.NativeErrorCode -eq 'AlreadyExists')"
        f" {{ Write-Output '{DUPLICATE_MARK}' }} else {{ throw }}\n"
        "}\n"
    )


def category_script(index: Any, category: str) -> str:
    """망 하나의 범주를 바꾼다. 고르는 것은 **정수 색인**뿐이다 — 이름은 명령에 들어가지 않는다."""
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError(f"the interface index {index!r} is not a whole number")
    if category not in CATEGORIES:
        raise ValueError(f"the category {category!r} is not one Windows names")
    return PREAMBLE + (
        f"Set-NetConnectionProfile -InterfaceIndex {index} -NetworkCategory {category}\n"
    )


# ── 읽기 ─────────────────────────────────────────────────────────────────────


def _json(text: str, what: str) -> Any:
    text = text.strip().lstrip("﻿")
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError as e:
        raise OSError(f"cannot read the {what} ({e})") from None


def parse_profiles(text: str) -> list[dict]:
    """`profiles_script` 의 답. 하나면 객체로, 여럿이면 목록으로 온다. 읽지 못하면 `OSError` —
    빈 목록으로 보지 않는다(없는 것과 못 읽은 것은 다르다)."""
    found = _json(text, "network profile list")
    if found is None:
        return []
    items = found if isinstance(found, list) else [found]
    out = []
    for item in items:
        if not isinstance(item, dict):
            raise OSError("cannot read the network profile list (an entry is not an object)")
        index, guid, name = item.get("index"), item.get("guid"), item.get("name")
        category = item.get("category")
        if isinstance(category, int) and not isinstance(category, bool):
            category = _CATEGORY_NAMES.get(category)
        if (
            isinstance(index, bool)
            or not isinstance(index, int)
            or installed.guid_problem(guid) is not None
            or not isinstance(name, str)
            or category not in CATEGORIES
        ):
            raise OSError(
                "cannot read the network profile list (an entry is not of the known form)"
            )
        out.append({"index": index, "guid": guid, "name": name, "category": category})
    return out


def parse_rule(text: str) -> dict | None:
    """`rule_script_get` 의 답. 규칙이 없으면 None."""
    found = _json(text, "firewall rule")
    if found is None:
        return None
    if not isinstance(found, dict):
        raise OSError("cannot read the firewall rule (the answer is not an object)")
    return {str(k): ("" if v is None else str(v)) for k, v in found.items()}


def error_text(raw: bytes) -> str:
    """PowerShell 의 표준 오류. `-EncodedCommand` 로 돌리면 오류가 CLIXML 로 온다 — 글자를
    꺼낸다."""
    text = raw.decode("utf-8", "replace").strip()
    if text.startswith("#< CLIXML"):
        parts = re.findall(r'<S S="Error">(.*?)</S>', text, re.DOTALL)
        text = "".join(parts)
        text = re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), text)
        text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    text = " ".join(text.split())
    return text[:300]


# ── 진짜 PowerShell ──────────────────────────────────────────────────────────


class Real:
    """PowerShell 로 일하는 바깥 세계. `elevated.RealWorld` 가 작업 스케줄러 쪽을 더한다."""

    seconds = 60

    def _ps(self, script: str) -> str:
        system = winapi.system_folder()
        first, _, rest = script.partition("\n")
        if first != MODULE_PATH_LINE:
            raise ValueError("a script must start with the module path line")
        script = module_path_line(system) + "\n" + rest
        environment = winapi.clean_environment()  # 사용자가 바꿀 수 있는 환경을 물려주지 않는다(N2)
        shell = Path(system) / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        # 끝의 `exit 0`: 조용히 건너뛴 오류(`SilentlyContinue`)가 종료 코드를 1 로 만들지 못하게
        # 한다.
        # 정말 실패하면 `Stop` 이 그 앞에서 스크립트를 끝낸다
        encoded = base64.b64encode((script + "exit 0\n").encode("utf-16-le")).decode("ascii")
        try:
            done = subprocess.run(
                [
                    str(shell),
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-EncodedCommand",
                    encoded,
                ],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                creationflags=winapi.CREATE_NO_WINDOW,
                timeout=self.seconds,
                check=False,
                env=environment,
            )
        except subprocess.TimeoutExpired:  # 일이 시작됐다 — 끝났는지는 모른다
            raise winapi.MayHaveHappened(
                f"PowerShell did not answer within {self.seconds} seconds"
            ) from None
        except subprocess.SubprocessError as e:
            raise OSError(f"PowerShell could not be run ({e})") from None
        if done.returncode != 0:
            raise OSError(error_text(done.stderr) or f"PowerShell ended with {done.returncode}")
        return done.stdout.decode("utf-8-sig", "replace")

    def profiles(self) -> list[dict]:
        return parse_profiles(self._ps(profiles_script()))

    def firewall_rule(self, name: str) -> dict | None:
        return parse_rule(self._ps(rule_script_get(name)))

    def active_firewall_rule(self, name: str) -> dict | None:
        """실제로 적용되는 정책에서 읽은 규칙(O2). 소유 확인 · 지우기는 `firewall_rule` 이다."""
        return parse_rule(self._ps(rule_script_get_active(name)))

    def _read_rule_unchecked(self, name: str) -> dict | None:
        """읽기만 하는 시험이 Windows 의 기본 규칙을 읽는다. 이름에 따옴표 · 와일드카드는 없다."""
        if _SAFE_NAME.fullmatch(name) is None:
            raise ValueError("not a plain rule name")
        return parse_rule(self._ps(_rule_get(name)))

    def task_xml(self, label: str) -> bytes | None:
        """등록된 작업의 XML. 없으면 None, 못 읽으면 `OSError`. 라벨은 평범한 이름이어야 한다."""
        if _SAFE_NAME.fullmatch(label) is None:
            raise ValueError("not a plain task name")
        text = self._ps(
            PREAMBLE + f"try {{ $t = Get-ScheduledTask -TaskPath '\\' -TaskName '{label}'"
            " -ErrorAction Stop }\n"
            + _NOT_FOUND % "t"
            + "if ($t) { Export-ScheduledTask -InputObject $t }\n"
        )
        return text.encode("utf-8") if text.strip() else None

    def task_state(self, label: str) -> str | None:
        """등록된 작업의 상태(`Running` · `Ready` …). 없으면 None, 못 읽으면 `OSError`."""
        if _SAFE_NAME.fullmatch(label) is None:
            raise ValueError("not a plain task name")
        text = self._ps(
            PREAMBLE + f"try {{ $t = Get-ScheduledTask -TaskPath '\\' -TaskName '{label}'"
            " -ErrorAction Stop }\n" + _NOT_FOUND % "t" + "if ($t) { [string]$t.State }\n"
        )
        return text.strip() or None

    def firewall_new(
        self, name: str, display: str, protocol: str, port: int, program: str = "Any"
    ) -> tuple[bool, str]:
        if program != "Any":
            raise ValueError("a rule is bound to a port, never to a program")
        script = rule_script_new(name, display, protocol, port)
        try:
            said = self._ps(script)
        except winapi.MayHaveHappened:
            raise
        except OSError as e:
            return False, str(e)
        if DUPLICATE_MARK in said:
            return False, DUPLICATE
        return True, ""

    def firewall_remove(self, name: str) -> None:
        self._ps(rule_script_remove(name))

    def set_category(self, index: int, category: str) -> None:
        self._ps(category_script(index, category))
