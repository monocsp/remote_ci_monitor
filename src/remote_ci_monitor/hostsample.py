"""호스트 자원 샘플러 — 서버 프로세스 안의 스레드. 명령·파일을 읽어 `core/hostparse` 에 넘긴다.

- macOS: `vm_stat` · `sysctl -n hw.memsize` · `top -l 2 -n 0 -s 1`(두 번째 표본만) ·
  `ps -Aro %cpu=,rss=,comm=` · `ioreg -r -d 1 -w 0 -c IOAccelerator`(gpu = auto 일 때만).
- Linux: `/proc/loadavg` · `/proc/meminfo` · `/proc/stat` 두 번(1초 차분) ·
  `ps -eo %cpu=,rss=,comm= --sort=-%cpu` · `nvidia-smi …`(있을 때만).
- Windows: `GetSystemTimes`(앞 표본과의 차분이라 첫 표본은 cpu 가 None) · `GlobalMemoryStatusEx` ·
  `nvidia-smi …`. 부하 평균은 없어 load 는 늘 None 이고 상위 프로세스는 비어 있다(M5y §4.7).
- 부분 실패는 그 칸만 None. cpu·memory·load 가 전부 None 이면 표본을 만들지 않고 `hosts_error`.
- 마지막 표본 하나 + `history`(deque, `history_samples`) 를 메모리에 둔다. 재시작하면 비운다.
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, NamedTuple

from remote_ci_monitor import winapi, winproc
from remote_ci_monitor.config import HostSection
from remote_ci_monitor.core.hostparse import (
    mac_memory,
    parse_ioreg_gpu,
    parse_nvidia_smi,
    parse_os_release,
    parse_proc_loadavg,
    parse_proc_meminfo,
    parse_proc_stat_cpu,
    parse_ps,
    parse_sysctl_int,
    parse_top_cpu,
    parse_top_load,
    parse_vm_stat,
    real_arch,
    windows_arch,
    windows_cpu,
    windows_memory,
)
from remote_ci_monitor.core.model import HostSample
from remote_ci_monitor.core.status import iso
from remote_ci_monitor.runner import tool_blocked, windows_tool

COMMAND_TIMEOUT = 8.0
#: 시한을 넘긴 Windows 프로브의 트리를 끝낸 뒤 리더를 기다리는 시간(초)
TREE_END_SECONDS = 2.0
#: 프로그램이 아니거나 다른 CPU 의 것인 `.exe` — Python 은 이 번호를 `ENOEXEC` 로 옮기지 않는다
ERROR_EXE_MACHINE_TYPE_MISMATCH = 216
PROC_STAT_DELTA_SECONDS = 1.0
EVENT_HOST_SAMPLE = "host_sample"

MAC_VM_STAT = ["vm_stat"]
MAC_MEMSIZE = ["sysctl", "-n", "hw.memsize"]
MAC_TOP = ["top", "-l", "2", "-n", "0", "-s", "1"]
MAC_PS = ["ps", "-Aro", "%cpu=,rss=,comm="]
#: GPU 표본이 없는 이유(결정 37). 화면이 「GPU — 없음」을 자기 말로 쓴다.
GPU_NO_SAMPLER = "no_sampler"
GPU_NO_GPU = "no_gpu"
GPU_SAMPLER_FAILED = "sampler_failed"

MAC_IOREG = ["ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"]
LINUX_PS = ["ps", "-eo", "%cpu=,rss=,comm=", "--sort=-%cpu"]
LINUX_NVIDIA = [
    "nvidia-smi",
    "--query-gpu=utilization.gpu,memory.used,memory.total",
    "--format=csv,noheader,nounits",
]


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _run_command(argv: list[str]) -> str | None:
    """명령의 stdout. 없거나 실패하면 None(호출자가 그 칸을 None 으로 둔다)."""
    if winapi.IS_WINDOWS:
        return _run_windows_command(argv)
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            errors="replace",  # mutcheck: hostsample-command-decode-strict
            timeout=COMMAND_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


# ── Windows (M5y §4.7) ──────────────────────────────────────────────────────


def _run_windows_command(argv: list[str]) -> str | None:
    """트리로 돌린다. `subprocess.run` 은 시한에 리더만 끝내고 파이프를 쥔 자식을 기다린다."""
    tool = windows_tool(argv[0], os.environ)
    if tool is None:
        return None
    try:
        with winproc.spawn(
            [tool, *argv[1:]],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            encoding="utf-8",  # 기본은 이 컴퓨터의 코드 페이지이고 못 읽는 바이트에서 예외가 난다
            errors="replace",
            creationflags=winapi.CREATE_NO_WINDOW,
        ) as tree:
            output, _ = tree.proc.communicate(timeout=COMMAND_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return output if tree.proc.returncode == 0 else None


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("rest", ctypes.c_uint64 * 5),
    ]


def _system_times() -> tuple[int, int, int] | None:
    """부팅 뒤 쌓인 (유휴, 커널, 사용자) 시간. 커널에 유휴가 들어 있다. 못 읽으면 None."""
    idle, kernel, user = ctypes.c_uint64(), ctypes.c_uint64(), ctypes.c_uint64()
    try:
        call = winapi.open_dll("kernel32").GetSystemTimes
    except OSError:
        return None
    if not call(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return None
    return idle.value, kernel.value, user.value


def _memory_status() -> tuple[int, int] | None:
    """물리 메모리의 (총량, 쓸 수 있는 양) 바이트. 못 읽으면 None."""
    status = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
    try:
        call = winapi.open_dll("kernel32").GlobalMemoryStatusEx
    except OSError:
        return None
    return (status.ullTotalPhys, status.ullAvailPhys) if call(ctypes.byref(status)) else None


def _elevated() -> bool | None:
    """이 프로세스가 관리자 권한으로 도는가. 못 읽으면 None."""
    value, size = ctypes.c_uint32(), ctypes.c_uint32()
    try:
        call = winapi.open_dll("advapi32").GetTokenInformation
    except OSError:
        return None
    me, elevation = ctypes.c_void_p(-4), 20  # GetCurrentProcessToken() · TokenElevation
    if not call(me, elevation, ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(size)):
        return None
    return value.value != 0


def _machine_guid() -> str | None:
    """Windows 가 설치할 때 만든 id 원문. 못 읽으면 None."""
    import winreg

    try:
        # 32 비트 Python 이 보는 쪽에는 이 값이 없다 — 64 비트 쪽을 연다
        with winreg.OpenKey(  # type: ignore[attr-defined]
            winreg.HKEY_LOCAL_MACHINE,  # type: ignore[attr-defined]
            r"SOFTWARE\Microsoft\Cryptography",
            access=winreg.KEY_READ | winreg.KEY_WOW64_64KEY,  # type: ignore[attr-defined]
        ) as key:
            value = winreg.QueryValueEx(key, "MachineGuid")[0]  # type: ignore[attr-defined]
    except OSError:
        return None
    return str(value).strip() or None


def _windows_facts(python: str | None) -> dict[str, Any]:
    """`host_facts` 의 Windows 쪽. 명령을 부르지 않는다."""
    import platform as platform_mod

    machine = platform_mod.machine() or None
    return {
        "os": "windows",
        "os_release": platform_mod.release() or None,
        "os_like": None,
        "arch": windows_arch(machine),
        "machine": machine,
        "rosetta": None,
        "container": None,
        "root": _elevated(),
        "package_manager": None,
        "python": python or platform_mod.python_version(),
    }


# ── 머신의 신원 · 지문 (M5n §3 · §4.1) ──────────────────────────────────────

MAC_PLATFORM = ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"]
LINUX_MACHINE_ID = ("/etc/machine-id", "/var/lib/dbus/machine-id")


def hardware_id() -> str | None:
    """이 컴퓨터의 하드웨어 신원 원문(macOS `IOPlatformUUID` · Linux `machine-id` · Windows
    `MachineGuid`). 못 읽으면 None.

    원문은 이 프로세스 밖으로 나가지 않는다 — 호출자가 `capability.host_key_from` 으로 해시한다.
    """
    if sys.platform == "darwin":
        out = _run_command(MAC_PLATFORM)
        for line in (out or "").splitlines():
            if '"IOPlatformUUID"' in line and "=" in line:
                value = line.split("=", 1)[1].strip().strip('"')
                return value or None
        return None
    if sys.platform == "win32":
        return _machine_guid()
    for path in LINUX_MACHINE_ID:
        text = _read_file(path)
        if text and text.strip():
            return text.strip()
    return None


# ── 호스트 사실 (M5t-a 결정 246 · `rcm doctor`) ──────────────────────────────

#: doctor 가 호스트 사실을 재려고 부르는 명령. **코어에 드는 도구 이름은 이 목록과 아래 패키지
#: 관리자뿐이다**(PLAN 이식성, 명세 §4.5 「툴체인 카탈로그」). 프리셋이 쓰는 도구의 이름은 서버
#: 설정 템플릿의 주석에만 둔다.
HOST_FACT_COMMANDS: dict[str, list[str]] = {
    "os_version": ["sw_vers", "-productVersion"],
    "machine": ["uname", "-m"],
    "arm64": ["sysctl", "-n", "hw.optional.arm64"],
    "translated": ["sysctl", "-n", "sysctl.proc_translated"],
    "virt": ["systemd-detect-virt", "-c"],
}
#: 있는지만 본다(실행하지 않는다) — 설치 안내를 고르는 데 쓴다
PACKAGE_MANAGERS = ("brew", "apt-get", "dnf", "pacman")


class PackageManagerNames(NamedTuple):
    brew: str
    apt: str
    dnf: str
    pacman: str


def package_manager_names(managers: tuple[str, ...] = PACKAGE_MANAGERS) -> PackageManagerNames:
    """허용 목록에서 패키지 관리자 이름을 이름으로 찾는다 — 순서에 기대지 않는다.

    목록에 없는 이름이 있으면 KeyError 로 바로 터진다.
    """
    found = {}
    for key, name in (("brew", "brew"), ("apt", "apt-get"), ("dnf", "dnf"), ("pacman", "pacman")):
        if name not in managers:
            raise KeyError(name)
        found[key] = name
    return PackageManagerNames(**found)


#: 호스트 사실 명령에만 거는 로케일. 서버 · 워커의 `[[probes]]` 에는 걸지 않는다(TD54)
HOST_FACT_ENV = {"LANG": "C", "LC_ALL": "C"}
CONTAINER_MARKERS = ("/.dockerenv", "/run/.containerenv")
#: 0 이 아닌 종료에도 stdout 이 답인 명령 — `systemd-detect-virt` 는 컨테이너가 아니면 `none` 을
#: 찍고 1 로 끝난다. 그 답을 버리면 보통 리눅스 머신이 모두 「모름」이 된다
ANSWER_ON_FAILURE = frozenset({"systemd-detect-virt"})
#: 패키지 관리자를 찾는 PATH — 서비스 PATH 를 주지 않았을 때
FACT_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def _fact_command(argv: list[str], env: dict[str, str]) -> str | None:
    """호스트 사실 명령 하나의 stdout. 없거나 실패하거나 멈추면 None."""
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            errors="replace",  # mutcheck: hostsample-fact-decode-strict
            timeout=COMMAND_TIMEOUT,
            env=env,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode == 0 or (argv[0] in ANSWER_ON_FAILURE and proc.stdout.strip()):
        return proc.stdout
    return None


def host_facts(
    *,
    runner: Callable[[list[str], dict[str, str]], str | None] | None = None,
    platform: str = sys.platform,
    exists: Callable[[str], bool] = os.path.exists,
    read_file: Callable[[str], str | None] | None = None,
    euid: int | None = None,
    which: Callable[[str], str | None] | None = None,
    python: str | None = None,
    path: str | None = None,
) -> dict[str, Any]:
    """OS 버전 · 실제 arch · Rosetta · 컨테이너 · root · 패키지 관리자 · Python(명세 §4.5).

    명령은 `LANG=C` 로 돈다 — 로케일에 따라 바뀌는 출력을 읽지 않게. 실패한 칸은 None 이다.
    Rosetta 와 컨테이너도 답을 못 얻으면 거짓이 아니라 None(모름)이다.
    Windows 의 `root` 는 관리자 권한으로 도는가이고 `rosetta` 와 `container` 는 None 이다.
    """
    if platform == "win32":
        return _windows_facts(python)
    import platform as platform_mod

    env = {"PATH": path or FACT_PATH, **HOST_FACT_ENV}
    run = runner or _fact_command

    def fact(key: str) -> str | None:
        out = run(list(HOST_FACT_COMMANDS[key]), dict(env))
        text = (out or "").strip()
        return text or None

    os_name = (
        "darwin"
        if platform.startswith("darwin")
        else ("linux" if platform.startswith("linux") else platform)
    )
    machine = fact("machine")
    os_like: str | None = None
    rosetta: bool | None = None
    container: bool | None = False
    if os_name == "darwin":
        release = fact("os_version")
        arch, rosetta = real_arch(machine, fact("arm64"), fact("translated"))
    else:
        info = parse_os_release((read_file or _read_file)("/etc/os-release") or "")
        release = " ".join(x for x in (info.get("ID"), info.get("VERSION_ID")) if x) or None
        os_like = info.get("ID_LIKE") or None
        arch = machine
        container = any(exists(p) for p in CONTAINER_MARKERS)
        if not container and os_name == "linux":
            virt = fact("virt")
            # 표지 파일이 없고 `systemd-detect-virt` 도 답하지 않으면 모른다(None)
            container = None if virt is None else virt != "none"
    find = which or (lambda name: shutil.which(name, path=env["PATH"]))
    return {
        "os": os_name,
        "os_release": release,
        "os_like": os_like,
        "arch": arch,
        "machine": machine,
        "rosetta": rosetta,
        "container": container,
        "root": (os.geteuid() if euid is None else euid) == 0,
        "package_manager": next((n for n in PACKAGE_MANAGERS if find(n)), None),
        "python": python or platform_mod.python_version(),
    }


def run_probes(probes: Any, env: dict[str, str]) -> dict[str, Any]:
    """`[[probes]]` 를 **잡과 같은 환경**(서비스의 PATH)에서 돌린다 → 이름 → ProbeResult(설정 순서).

    셸은 없다. 실행 파일은 `env` 의 PATH 로 찾는다 — 이 프로세스의 PATH 로 물러나지 않는다.

    **함께 돌린다.** 차례로 돌면 시간이 더해진다 — 64개 × 60초면 한 시간이고, 그동안 서버 기동 ·
    `rcm reload`(요청 스레드) · SIGHUP(받는 루프) 가 멈춘다. 함께 돌면 가장 긴 시한 하나(≤ 60초)다.
    """
    probes = list(probes)
    results: dict[str, Any] = {}
    threads = [
        threading.Thread(
            target=lambda p=probe: results.__setitem__(p.name, _run_probe(p, env)),
            name=f"rcm-probe-{probe.name}",
            daemon=True,
        )
        for probe in probes
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return {p.name: results[p.name] for p in probes}


#: 지금 도는 프로브 프로세스 — 워커가 exec 로 다시 실행하기 직전에 끝낸다(M5q §14 B질문13)
#: Windows 에서는 프로세스가 아니라 트리(`winproc.Tree`)가 들어 있다
_LIVE_PROBES: set[Any] = set()
_LIVE_LOCK = threading.Lock()
#: 참이면 새 프로브를 띄우지 않는다 — `kill_probes` 뒤에는 곧 exec 한다
_PROBES_CLOSED = False


def kill_probes() -> int:
    """도는 프로브를 그룹째 끝내고 그 뒤로는 새 프로브를 띄우지 않는다. 끝낸 수를 돌려준다.
    시작과 등록은 같은 잠금 안이라 그 사이에 끼인 프로브가 빠지지 않는다."""
    global _PROBES_CLOSED
    with _LIVE_LOCK:
        _PROBES_CLOSED = True
        procs = list(_LIVE_PROBES)
    for proc in procs:
        _kill_group(proc)
    return len(procs)


def _run_probe(probe: Any, env: dict[str, str]) -> Any:
    from remote_ci_monitor.core.capability import normalize_probe_output

    if winapi.IS_WINDOWS:
        return _run_windows_probe(probe, env)
    path = env.get("PATH", "")
    argv = list(probe.argv)
    exe = argv[0]
    if not os.path.isabs(exe) and shutil.which(exe, path=path) is None:
        return normalize_probe_output(None, None, missing=True)
    if os.path.isabs(exe) and not (os.path.isfile(exe) and os.access(exe, os.X_OK)):
        return normalize_probe_output(None, None, missing=True)
    if not os.path.isabs(exe):
        argv[0] = shutil.which(exe, path=path) or exe
    if tool_blocked(argv[0]):  # CLT 없는 macOS 의 shim — 띄우면 설치 대화상자가 뜬다(결정 246)
        return normalize_probe_output(None, None, missing=True)
    with _LIVE_LOCK:
        if _PROBES_CLOSED:  # 곧 exec 한다 — 띄우지 않는다
            return normalize_probe_output(None, None, timed_out=True)
        try:
            # 자기 프로세스 그룹 — 시한을 넘기면 손자까지 거둔다(`runner` 의 잡과 같은 규칙).
            # 감싸는 스크립트(`flutter` · `xcrun` 류)를 죽여도 그 자식은 남아 주기마다 쌓였다.
            proc = subprocess.Popen(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
            )
        except OSError:
            return normalize_probe_output(None, None, missing=True)
        _LIVE_PROBES.add(proc)
    try:
        return _wait_probe(proc, probe)
    finally:
        with _LIVE_LOCK:
            _LIVE_PROBES.discard(proc)


def _run_windows_probe(probe: Any, env: dict[str, str]) -> Any:
    """`_run_probe` 의 Windows 쪽. 리더가 끝나면 남은 자식도 끝난다 — 잡과 같다(결정 451)."""
    from remote_ci_monitor.core.capability import normalize_probe_output

    tool = windows_tool(probe.argv[0], env)
    if tool is None:
        return normalize_probe_output(None, None, missing=True)
    with _LIVE_LOCK:
        if _PROBES_CLOSED:
            return normalize_probe_output(None, None, timed_out=True)
        try:
            tree = winproc.spawn(
                [tool, *probe.argv[1:]],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=env,
                # 자기 콘솔을 준다 — 프로브가 코드 페이지를 바꿔도 워커의 콘솔은 그대로다
                creationflags=winapi.CREATE_NO_WINDOW,
            )
        except OSError as e:
            # 그새 없어졌거나 프로그램이 아닌 파일만 「없다」이다. 트리를 못 만든 것은 도구가 없다는
            # 말이 아니라 이번에 못 쟀다는 말이다 — 시한을 넘긴 것처럼 앞 값을 잇는다(결정 90)
            missing = e.errno in (errno.ENOENT, errno.ENOEXEC) or (
                winapi.error_code(e) == ERROR_EXE_MACHINE_TYPE_MISMATCH
            )
            return normalize_probe_output(None, None, missing=missing, timed_out=not missing)
        _LIVE_PROBES.add(tree)
    try:
        return _wait_probe(tree.proc, probe, tree)
    finally:
        with _LIVE_LOCK:
            _LIVE_PROBES.discard(tree)
        tree.close()


def _wait_probe(proc: subprocess.Popen[bytes], probe: Any, tree: winproc.Tree | None = None) -> Any:
    from remote_ci_monitor.core.capability import normalize_probe_output

    # 출력은 **앞부분만** 지닌다 — 지문에 드는 것은 앞 두 줄 · 120자다. communicate 로 다 담으면
    # `yes` 같은 프로브 하나가 3초에 10 GB 를 먹는다(엣지 검증 실측). 나머지는 읽어서 버린다 —
    # 안 읽으면 파이프가 차서 정상 프로브(큰 목록을 찍는 것)가 시한까지 멈춘다.
    timeout = float(probe.timeout_seconds)
    deadline = time.monotonic() + timeout
    kept = (bytearray(), bytearray())
    readers = [
        threading.Thread(target=_drain, args=(stream, buf), daemon=True)
        for stream, buf in zip((proc.stdout, proc.stderr), kept, strict=True)
    ]
    for r in readers:
        r.start()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(tree or proc)
        # 끝내기와 닫기가 둘 다 실패한 트리의 리더는 살아 있다 — 끝없이 기다리지 않는다
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=None if tree is None else TREE_END_SECONDS)
        for r in readers:
            r.join(1.0)
        return normalize_probe_output(None, None, timed_out=True)
    # 우두머리는 끝났다 — 그룹의 손자가 파이프를 쥐고 있으면 시한까지 기다린다(communicate 와 같다)
    for r in readers:
        r.join(max(0.0, deadline - time.monotonic()))
    if any(r.is_alive() for r in readers):
        _kill_group(tree or proc)
        for r in readers:
            r.join(1.0)
        return normalize_probe_output(None, None, timed_out=True)
    stdout, stderr = bytes(kept[0]), bytes(kept[1])
    output = stdout if stdout.strip() else stderr
    return normalize_probe_output(output, proc.returncode)


#: 프로브 출력 중 지니는 앞부분(스트림마다). 지문은 앞 두 줄 · 120자만 쓴다.
PROBE_OUTPUT_KEEP = 64 * 1024


def _drain(stream: Any, keep: bytearray) -> None:
    """EOF 까지 읽되 앞 `PROBE_OUTPUT_KEEP` 바이트만 남긴다."""
    try:
        while True:
            chunk = stream.read1(65536)
            if not chunk:
                break
            room = PROBE_OUTPUT_KEEP - len(keep)
            if room > 0:
                keep += chunk[:room]
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _kill_group(proc: Any) -> None:
    if winapi.IS_WINDOWS:
        if not proc.terminate():  # mutcheck: win-probe-timeout-kills-leader-only
            proc.close()  # 끝내지 못했다 — 핸들이 닫히면 커널이 트리를 끝낸다
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass


def _read_file(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _disk_usage(path: str | None) -> dict[str, Any] | None:
    """그 경로가 앉은 파일 시스템의 사용량. 잡이 쓰는 공간이라 데이터 디렉터리를 본다.

    못 읽으면 None — 표본의 다른 칸은 그대로 산다(부분 실패는 그 칸만 None).
    """
    if not path:
        return None
    try:
        u = shutil.disk_usage(path)
    except (OSError, ValueError):
        return None
    return {
        "used_bytes": int(u.used),
        "free_bytes": int(u.free),
        "total_bytes": int(u.total),
        "path": str(path),
    }


def _safe_loadavg() -> tuple[float, float, float] | None:
    """`os.getloadavg()` 를 두 자리로 — 이진 소수(6.60693359375)를 JSON 에 그대로 싣지 않는다."""
    try:
        a, b, c = os.getloadavg()
        return (round(a, 2), round(b, 2), round(c, 2))
    except (OSError, AttributeError):
        return None


class HostSampler(threading.Thread):
    """`interval_seconds` 마다 표본 하나. `latest()` 가 (hosts, hosts_error) 를 돌려준다."""

    def __init__(
        self,
        config: HostSection,
        *,
        name: str,
        publish: Callable[[str, dict[str, Any]], None] | None = None,
        stop: threading.Event | None = None,
        now_fn: Callable[[], datetime] = _utcnow,
        runner: Callable[[list[str]], str | None] = _run_command,
        read_file: Callable[[str], str | None] = _read_file,
        platform: str = sys.platform,
        cpu_count: int | None = None,
        loadavg: Callable[[], tuple[float, float, float] | None] | None = _safe_loadavg,
        sleep: Callable[[float], None] | None = None,
        disk_path: str | None = None,
        disk_usage: Callable[[str | None], dict[str, Any] | None] = _disk_usage,
    ):
        super().__init__(name="rcm-hostsample", daemon=True)
        self.config = config
        self.host_name = name
        self.publish = publish
        self.stop_event = stop or threading.Event()
        self.now_fn = now_fn
        self.runner = runner
        self.read_file = read_file
        self.platform = platform
        self.cpu_count = cpu_count if cpu_count is not None else os.cpu_count()
        self.loadavg = loadavg
        # 잡이 쓰는 디스크. 데이터 디렉터리가 앉은 파일 시스템을 본다.
        self.disk_path = disk_path
        self.disk_usage = disk_usage
        # 기본은 stop 이벤트를 기다리는 sleep — Linux 1초 차분 중에도 shutdown 이 안 늦어진다
        self.sleep = sleep or (lambda seconds: self.stop_event.wait(seconds) and None)
        self._lock = threading.Lock()
        self._latest: HostSample | None = None
        self._history: deque[dict[str, Any]] = deque(maxlen=max(1, config.history_samples))
        self.error: str | None = None
        self._cpu_times: tuple[int, int, int] | None = None  # 앞 표본의 값(Windows)

    # ── 조회 ────────────────────────────────────────────────────────────────

    def latest(self) -> tuple[list[HostSample], str | None]:
        with self._lock:
            if self._latest is None:
                return [], self.error
            return [self._latest], None

    @property
    def os_name(self) -> str:
        if self.platform.startswith("darwin"):
            return "darwin"
        if self.platform.startswith("linux"):
            return "linux"
        return "windows" if self.platform == "win32" else self.platform

    # ── 수집 ────────────────────────────────────────────────────────────────

    def _collect_mac(self) -> dict[str, Any]:
        vm = parse_vm_stat(self.runner(MAC_VM_STAT) or "")
        total = parse_sysctl_int(self.runner(MAC_MEMSIZE) or "")
        top_text = self.runner(MAC_TOP) or ""
        cpu = parse_top_cpu(top_text)
        load = (self.loadavg() if self.loadavg else None) or parse_top_load(top_text)
        top = parse_ps(self.runner(MAC_PS) or "", self.config.top_processes)
        gpu: dict[str, Any] | None = None
        note: str | None = None
        code: str | None = None
        if self.config.gpu == "off":
            note, code = "disabled", GPU_NO_GPU
        else:
            gpu, note = parse_ioreg_gpu(self.runner(MAC_IOREG) or "")
            code = None if gpu is not None else GPU_SAMPLER_FAILED
        return {
            "cpu": cpu,
            "memory": mac_memory(vm, total),
            "load": load,
            "top": top,
            "gpu": gpu,
            "gpu_note": note,
            "gpu_note_code": code,
        }

    def _collect_linux(self) -> dict[str, Any]:
        load_text = self.read_file("/proc/loadavg") or ""
        load = parse_proc_loadavg(load_text) or (self.loadavg() if self.loadavg else None)
        memory = parse_proc_meminfo(self.read_file("/proc/meminfo") or "")
        first = self.read_file("/proc/stat") or ""
        if first:
            self.sleep(PROC_STAT_DELTA_SECONDS)
        second = self.read_file("/proc/stat") or ""
        cpu = parse_proc_stat_cpu(first, second) if first and second else None
        top = parse_ps(self.runner(LINUX_PS) or "", self.config.top_processes)
        gpu: dict[str, Any] | None = None
        note: str | None = None
        code: str | None = None
        if self.config.gpu == "off":
            note, code = "disabled", GPU_NO_GPU
        else:
            out = self.runner(LINUX_NVIDIA)
            if out is None:
                note, code = "nvidia-smi not found", GPU_NO_SAMPLER
            else:
                gpu = parse_nvidia_smi(out)
                if gpu is None:
                    note, code = "nvidia-smi returned no usable data", GPU_SAMPLER_FAILED
        return {
            "cpu": cpu,
            "memory": memory,
            "load": load,
            "top": top,
            "gpu": gpu,
            "gpu_note": note,
            "gpu_note_code": code,
        }

    def _collect_windows(self) -> dict[str, Any]:
        before, self._cpu_times = self._cpu_times, _system_times()
        gpu: dict[str, Any] | None = None
        note: str | None = None
        code: str | None = None
        if self.config.gpu == "off":
            note, code = "disabled", GPU_NO_GPU
        else:
            out = self.runner(LINUX_NVIDIA)
            if out is None:
                note, code = "nvidia-smi not found", GPU_NO_SAMPLER
            else:
                gpu = parse_nvidia_smi(out)
                if gpu is None:
                    note, code = "nvidia-smi returned no usable data", GPU_SAMPLER_FAILED
        return {
            "cpu": windows_cpu(before, self._cpu_times),
            "memory": windows_memory(_memory_status()),
            "load": None,  # 부하 평균이 없다 — 0 이 아니다  # mutcheck: win-load-zero
            "top": [],
            "gpu": gpu,
            "gpu_note": note,
            "gpu_note_code": code,
        }

    def sample_once(self) -> HostSample | None:
        """한 번 수집해 latest 와 history 를 갱신한다. 전부 실패면 None + `self.error`."""
        try:
            if self.os_name == "darwin":
                raw = self._collect_mac()
            elif self.os_name == "linux":
                raw = self._collect_linux()
            elif self.os_name == "windows":
                raw = self._collect_windows()
            else:
                self._set_error(f"sampler: unsupported platform {self.platform}")
                return None
        except Exception as e:  # noqa: BLE001 — 수집기 예외는 표본 실패로만 남긴다
            self._set_error(f"sampler: {type(e).__name__}")
            return None
        memory = raw["memory"] or {}
        core_values = [raw["cpu"], memory.get("used_bytes"), raw["load"]]
        if all(v is None for v in core_values):
            self._set_error("sampler: all collectors failed (cpu, memory, load are unknown)")
            return None
        now = self.now_fn()
        # 잠금 밖에서 잰다 — 멈춘 마운트에서 syscall 이 걸려도 `latest()` 가 같이 서면 안 된다
        disk = self.disk_usage(self.disk_path)
        entry = {
            "at": iso(now),
            "cpu_busy": (raw["cpu"] or {}).get("busy"),
            "mem_used_bytes": memory.get("used_bytes"),
            "gpu_util_pct": (raw["gpu"] or {}).get("util_pct"),
        }
        with self._lock:
            self._history.append(entry)
            sample = HostSample(
                name=self.host_name,
                source="local",
                sampled_at=now,
                interval_seconds=float(self.config.interval_seconds),
                os=self.os_name,
                cores=self.cpu_count,
                load=raw["load"],
                cpu=raw["cpu"],
                memory=memory,
                gpu=raw["gpu"],
                disk=disk,
                gpu_note=raw["gpu_note"],
                gpu_note_code=raw.get("gpu_note_code"),
                top=tuple(raw["top"]),
                history=tuple(self._history),
            )
            self._latest = sample
            self.error = None
        if self.publish is not None:
            try:
                self.publish(EVENT_HOST_SAMPLE, {"name": self.host_name, "sampled_at": iso(now)})
            except Exception:  # noqa: BLE001 — 발행 실패가 샘플러를 죽이면 안 된다
                pass
        return sample

    def _set_error(self, msg: str) -> None:
        with self._lock:
            self.error = msg

    def run(self) -> None:
        interval = max(2.0, float(self.config.interval_seconds))
        while not self.stop_event.is_set():
            started = time.monotonic()
            self.sample_once()
            took = time.monotonic() - started
            if self.stop_event.wait(max(0.5, interval - took)):
                break
