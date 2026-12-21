"""M17 PR9b 2라운드 F1 — PowerShell 부트스트랩의 설치 뮤텍스와 실행마다 다른 내려받기 폴더.

글로 읽는 시험은 어느 OS 에서나 돈다. 진짜 PowerShell 시험은 Windows 에서만 돈다.
"""

from __future__ import annotations

import re
import sys

import pytest

from test_win_install import CHANGES, SCRIPT, body, first
from test_windows_wsl_holder import needs_powershell
from test_windows_wsl_install import with_functions

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="named mutexes")
MUTEX_NAME = r"Global\rcm-installer-$sid"


def test_r2_f1_the_installer_mutex_is_taken_before_anything_is_changed_wm131():
    start = body("Invoke-Install")
    take = first(start, r"Enter-Installer")
    assert first(start, "Assert-Computer") < take < first(start, r"Get-Python|Install-Rcm")
    enter = body("Enter-Installer")
    assert not re.search(CHANGES, enter)
    # 쥐지 못하면 아무것도 하지 않고 1 로 끝난다
    assert "WaitOne(0)" in enter and "Stop-Install" in enter[first(enter, "WaitOne") :]


def test_r2_f1_the_mutex_has_the_name_python_takes_and_is_handed_over_just_before_it_runs():
    enter = body("Enter-Installer")
    assert MUTEX_NAME in enter
    assert "WindowsIdentity]::GetCurrent().User.Value" in enter
    start = body("Invoke-Install")
    run = first(start, r"exit \(Invoke-Here \$VenvPython")
    leave = first(start, r"Exit-Installer")
    assert first(start, "Install-Rcm") < leave < run
    assert not re.search(
        CHANGES, start[leave:run]
    )  # 놓은 뒤 파이썬이 쥘 때까지 아무것도 쓰지 않는다
    assert "ReleaseMutex" in body("Exit-Installer")


def test_r2_f1_the_download_folder_is_new_for_every_run_and_only_it_is_removed():
    install, wheel = body("Install-Rcm"), body("Get-Wheel")
    assert re.search(r"\$folder = Join-Path \$Root \('download\\' \+ \[Guid\]", install)
    assert "NewGuid" in install
    assert "Remove-Item -LiteralPath $folder -Recurse -Force" in install
    assert "-OutFile $file" in wheel


CHILD = "\n".join(
    [
        "$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value",
        "$m = New-Object Threading.Mutex($false, ('Global' + [char]92 + 'rcm-installer-' + $sid))",
        "try { if ($m.WaitOne(0)) { exit 0 } else { exit 3 } } catch { exit 0 }",
    ]
)


@windows_only
@needs_powershell
def test_r2_f1_a_second_installer_of_the_same_account_is_refused_by_the_real_mutex(tmp_path):
    child = tmp_path / "child.ps1"
    child.write_text(CHILD + "\n", encoding="ascii")
    start = (
        "$p = Start-Process -FilePath (Get-Process -Id $PID).Path -PassThru -Wait -NoNewWindow "
        f"-ArgumentList @('-NoProfile', '-File', '{child}')"
    )
    ran = with_functions(
        tmp_path,
        "\n".join(
            [
                'function Stop-Install([string]$Text) { Write-Output "BUSY: $Text"; exit 1 }',
                "Enter-Installer",
                "Write-Output 'first took it'",
                start,
                'Write-Output "second=$($p.ExitCode)"',
                "Exit-Installer",
                start,
                'Write-Output "after=$($p.ExitCode)"',
            ]
        ),
        script=SCRIPT,
    )
    out = ran.stdout + ran.stderr
    assert "first took it" in out and "second=3" in out and "after=0" in out, out
