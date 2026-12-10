"""캡처용 rcm 진입점 — 화면에 이 머신의 진짜 이름과 사양이 남지 않게 고정한다.

호스트명뿐 아니라 호스트 카드의 표본(코어 수 · 메모리 · 디스크 · 프로세스 이름)도
문서용 값으로 바꾼다. CPU 사용률처럼 움직이는 값은 그대로 두어 화면이 살아 보이게 한다.
"""

import collections
import shutil
import socket
import sys

socket.gethostname = lambda: "macmini"  # 헤더 · 호스트 카드 · 기본 라벨에 쓰인다

from remote_ci_monitor import hostsample  # noqa: E402

#: 문서용 사양 — 둥근 값으로 고른다.
DEMO_CORES = 8
DEMO_MEM_BYTES = 16 * 1024**3
DEMO_DISK_TOTAL = 500 * 1000**3
DEMO_DISK_FREE = 320 * 1000**3
#: 진짜 프로세스 이름 대신 쓰는 이름. CPU 순서는 그대로 두고 이름만 차례로 바꾼다.
DEMO_PROCS = ["python3", "node", "rcm worker", "git", "sqlite3", "bash", "make", "ruby"]


def _demo_raw(raw: dict) -> dict:
    mem = dict(raw.get("memory") or {})
    total = mem.get("total_bytes")
    if total:
        # 쓰는 비율은 살리고 크기만 문서용 총량에 맞춘다
        for key in ("used_bytes", "compressed_bytes"):
            if mem.get(key) is not None:
                mem[key] = int(mem[key] / total * DEMO_MEM_BYTES)
    mem["total_bytes"] = DEMO_MEM_BYTES
    raw["memory"] = mem
    raw["top"] = [
        {**row, "comm": DEMO_PROCS[i % len(DEMO_PROCS)]}
        for i, row in enumerate(raw.get("top") or [])
    ]
    return raw


_real_disk_usage = shutil.disk_usage


def _demo_disk_usage(path):
    # 호스트 카드 · `rcm check` 의 storage 줄 · 청소 예산이 모두 이 값을 읽는다
    _real_disk_usage(path)  # 없는 경로는 원래처럼 OSError 를 낸다
    return _DiskUsage(DEMO_DISK_TOTAL, DEMO_DISK_TOTAL - DEMO_DISK_FREE, DEMO_DISK_FREE)


_DiskUsage = collections.namedtuple("usage", "total used free")
shutil.disk_usage = _demo_disk_usage

_init = hostsample.HostSampler.__init__


def _demo_init(self, *args, **kwargs):
    kwargs["cpu_count"] = DEMO_CORES
    _init(self, *args, **kwargs)


def _wrap(orig):
    return lambda self: _demo_raw(orig(self))


hostsample.HostSampler.__init__ = _demo_init
hostsample.HostSampler._collect_mac = _wrap(hostsample.HostSampler._collect_mac)
hostsample.HostSampler._collect_linux = _wrap(hostsample.HostSampler._collect_linux)

from remote_ci_monitor.cli import main  # noqa: E402

sys.exit(main())
