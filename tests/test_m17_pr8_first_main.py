"""M17 PR8 — 같은 망에 메인이 없는 Windows 컴퓨터가 첫 컴퓨터로 메인이 된다
(`docs/m17-workplan.md` §4.6, 결정 758 · 780: WM46 · WM47 · WM48 · WM49 · WM102 · WM111 · WM112 ·
WM113 · WM143 · WM144 · WM145 · WM162 · WM163 · WM177).

바깥 세계는 가짜다. 망 조회(`World.network_view`)는 PowerShell 이 돌려줄 JSON 을 그대로 준다 —
이 PC 에서 읽은 모양(한국어 별칭 `이더넷`, 정수 열거형, Tailscale 의 InterfaceType 53)이다. 진짜
조회는 읽기만 하는 `windows_only` 시험 하나가 돌린다. 진짜 망에 질의도 알림도 하지 않고, 모든 자리
(HOME · USERPROFILE · LOCALAPPDATA · APPDATA · ProgramData · XDG)는 임시 폴더다.
"""

from __future__ import annotations

import errno
import json
import socket
import sys
from typing import Any

import pytest

from remote_ci_monitor import mdns, setup, winapi
from remote_ci_monitor.core import setup as core
from test_m17_pr7_setup import LABEL, PYTHONW, Win, home, profile  # noqa: F401 — 격리 픽스처
from test_setup_knock import Clock
from test_setup_pick_m8 import Search, found

pytestmark = pytest.mark.usefixtures("home")  # 임시 HOME · XDG · LOCALAPPDATA
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")

LAN = "192.0.2.5"
WSL = "172.20.0.1"
TAILSCALE = "100.64.0.5"
NOBODY = mdns.ServerSearch(found=(), error=None)
BLOCKED = mdns.ServerSearch(found=(), error="EHOSTUNREACH")
ROLE_QUESTION = "Which role does this machine take?"
RCM_PYTHONS = (PYTHONW, PYTHONW.replace("pythonw.exe", "python.exe"))


# ── 이 PC 에서 읽은 모양의 조회 결과 ─────────────────────────────────────────


def nic(
    alias: str = "Wi-Fi",
    *,
    index: int = 2,
    kind: int = 71,
    ipv4: Any = (LAN,),
    gateway: Any = True,
    category: Any = 1,
    up: Any = True,
    guid: str | None = None,
) -> dict[str, Any]:
    return {
        "guid": guid or f"{{{index:08X}-0000-0000-0000-000000000000}}",
        "index": index,
        "alias": alias,
        "type": kind,
        "up": up,
        "ipv4": list(ipv4) if isinstance(ipv4, tuple) else ipv4,
        "gateway": gateway,
        "category": category,
        # 스크립트가 어댑터마다 세어 싣는 것 — 설정 · 프로필이 색인으로 몇 개 맞았나(A2)
        "hidden": False,
        "cfg_count": 1,
        "profile_count": 0 if category is None else 1,
        "cfg_guid": guid or f"{{{index:08X}-0000-0000-0000-000000000000}}",
    }


def fw(name: str, *, enabled: Any = 1, inbound: Any = 1, unicast: Any = 2) -> dict[str, Any]:
    return {"profile": name, "enabled": enabled, "inbound": inbound, "unicast": unicast}


def block(
    *, profile: str = "Any", program: str = "Any", port: str = "Any", protocol: str = "UDP"
) -> dict[str, Any]:
    return {
        "name": "block-x",
        "profile": profile,
        "protocol": protocol,
        "program": program,
        "local_port": port,
    }


def view(**kw: Any) -> dict[str, Any]:
    """새 PC: Wi-Fi 가 Private 이고 게이트웨이가 있다. WSL 의 vEthernet 은 프로필도 게이트웨이도
    없다(F61). Tailscale 은 InterfaceType 53 이다. 방화벽은 기본값이다."""
    base: dict[str, Any] = {
        "interfaces": [
            nic("Wi-Fi", index=2, kind=71, ipv4=(LAN,), gateway=True, category=1),
            nic("vEthernet (WSL)", index=27, kind=6, ipv4=(WSL,), gateway=False, category=None),
            nic("Tailscale", index=8, kind=53, ipv4=(TAILSCALE,), gateway=False, category=1),
            nic("이더넷", index=10, kind=6, ipv4=(), gateway=False, category=None, up=False),
        ],
        "firewall": [fw("Domain"), fw("Private"), fw("Public")],
        "rules": [],
        "products": ["Windows Firewall"],
    }
    base.update(kw)
    return base


def text(doc: Any) -> str:
    return json.dumps(doc, ensure_ascii=False)


def verdict(
    doc: Any, queried: tuple[str, ...] = (LAN, WSL, TAILSCALE), local_port: int | None = None
) -> core.WindowsVerdict:
    return core.windows_main_verdict(
        core.parse_network_view(text(doc)), queried, RCM_PYTHONS, local_port=local_port
    )


def reliable(
    doc: Any, queried: tuple[str, ...] = (LAN, WSL, TAILSCALE), local_port: int | None = None
) -> bool:
    return verdict(doc, queried, local_port).reliable


def with_interface(doc: dict[str, Any], alias: str, **changes: Any) -> dict[str, Any]:
    out = json.loads(json.dumps(doc))
    for one in out["interfaces"]:
        if one["alias"] == alias:
            one.update(changes)
    return out


# ── 순수 판정: 셋 다 맞아야 「메인 없음」 ────────────────────────────────────


def test_wm113_a_new_pc_with_every_counted_interface_private_and_default_firewall_is_none_seen():
    got = verdict(view())
    assert got.reliable and got.reasons == ()
    proposal = core.first_role_proposal(0, None, "win32", False, got)
    assert (proposal.kind, proposal.role) == ("none_seen", "coordinator-worker")


def test_wm113_the_mdns_5353_inbound_rule_is_not_consulted():
    doc = view(rules=[block(port="5353", program="C:\\Windows\\System32\\svchost.exe")])
    assert reliable(doc)
    assert reliable(
        view(rules=[block(port="5353")])
    )  # 낮은 고정 포트 — 임시 포트로 오는 응답이 아니다


def test_wm111_wifi_public_with_tailscale_private_is_unsure_and_tailscale_is_not_counted():
    doc = view()
    doc = with_interface(doc, "Wi-Fi", category=0)  # Public
    got = verdict(doc)
    assert not got.reliable
    assert any("Wi-Fi" in r and "Public" in r for r in got.reasons), got.reasons
    # Tailscale(InterfaceType 53)이 Private 이어도 Wi-Fi 의 Public 을 가리지 못한다
    only_tailscale = view(
        interfaces=[nic("Tailscale", index=8, kind=53, ipv4=(TAILSCALE,), category=1)]
    )
    assert not reliable(only_tailscale)  # 센 인터페이스가 하나도 없다
    # 터널(131)도 센 것에 들지 않는다
    tunnel = view(interfaces=[*view()["interfaces"], nic("tun", index=40, kind=131, category=0)])
    assert reliable(tunnel)


def test_wm111_the_proposal_is_windows_unsure_when_the_verdict_is_not_reliable():
    bad = verdict(with_interface(view(), "Wi-Fi", category=0))
    got = core.first_role_proposal(0, None, "win32", False, bad)
    assert (got.kind, got.role) == ("windows_unsure", None)
    # 판정을 주지 않으면 (아직 안 읽었으면) 「모른다」다
    assert core.first_role_proposal(0, None, "win32", False).kind == "windows_unsure"


def test_wm102_a_public_network_or_blocked_multicast_replies_make_the_proposal_unsure():
    assert not reliable(with_interface(view(), "Wi-Fi", category=0))
    assert not reliable(view(firewall=[fw("Domain"), fw("Private", unicast=0), fw("Public")]))


def test_wm112_a_missing_or_unreadable_answer_is_unsure():
    for raw in ("", "   ", "not json", "[1, 2]", "{}", '{"interfaces": 5}'):
        with pytest.raises(ValueError):
            core.parse_network_view(raw)
    bad = core.windows_main_verdict(None, (LAN,), RCM_PYTHONS)  # 읽지 못했다
    assert not bad.reliable and bad.reasons


def test_wm143_a_default_gateway_without_a_connection_profile_is_still_identifying():
    # 게이트웨이 있음 · 프로필 없음. 프로필 수도 0 이어야 범주와 수가 어긋났다는 다른 이유로 막히지
    # 않고 게이트웨이 가지에 닿는다
    doc = with_interface(view(), "Wi-Fi", category=None, profile_count=0)
    got = verdict(doc)
    assert not got.reliable
    assert any("Wi-Fi" in r for r in got.reasons), got.reasons
    # 게이트웨이도 프로필도 없는 인터페이스(WSL)는 빼서 판정을 깨지 않는다
    assert reliable(view())


@pytest.mark.parametrize(
    "doc",
    [
        # 객체 하나가 목록이 아닌 채로 온다
        view(
            interfaces=nic("이더넷", index=10, kind=6, ipv4=("192.0.2.9",), category=1),
            firewall=fw("Private"),
            rules=block(profile="Public", port="5353"),
            products="Windows Firewall",
        ),
        # 빈 값은 null · 빈 목록 · 빈 글로 온다
        view(rules=None),
        view(rules=[]),
        view(rules=""),
        # 정수 열거형
        view(
            interfaces=[nic("Wi-Fi", category=1, up=1)],
            firewall=[fw("Private", enabled=1, inbound=1, unicast=2)],
        ),
        # 이름 글
        view(
            interfaces=[nic("Wi-Fi", category="Private", up="Up")],
            firewall=[
                fw("Private", enabled="True", inbound="True", unicast="NotConfigured"),
                fw("Domain", enabled="True", inbound="True", unicast="True"),
                fw("Public", enabled="True", inbound="True", unicast="True"),
            ],
        ),
        # 도메인 인증
        view(interfaces=[nic("이더넷", index=10, kind=6, ipv4=("192.0.2.9",), category=2)]),
        view(
            interfaces=[
                nic("이더넷", index=10, kind=6, ipv4=("192.0.2.9",), category="DomainAuthenticated")
            ]
        ),
    ],
)
def test_wm144_the_answer_is_read_in_every_form_the_query_can_take(doc):
    queried = ("192.0.2.9", LAN, WSL)
    assert reliable(doc, queried), verdict(doc, queried).reasons


def test_wm144_a_value_it_does_not_know_is_unsure_not_a_crash():
    for bad in (
        view(interfaces=[nic("Wi-Fi", category="Guest")]),
        view(interfaces=[nic("Wi-Fi", category=7)]),
        view(firewall=[fw("Private", unicast="Maybe"), fw("Domain"), fw("Public")]),
        view(firewall=[fw("Private", inbound=9), fw("Domain"), fw("Public")]),
    ):
        try:
            got = verdict(bad)
        except ValueError:
            continue  # 읽지 못한 것 — 호출한 쪽이 「모른다」로 읽는다
        assert not got.reliable


def test_wm145_unicast_responses_to_multicast_denied_is_unsure_for_a_counted_profile_only():
    assert not reliable(view(firewall=[fw("Domain"), fw("Private", unicast=0), fw("Public")]))
    assert not reliable(view(firewall=[fw("Domain"), fw("Private", unicast="False"), fw("Public")]))
    # 센 인터페이스가 쓰지 않는 프로필(Public)의 값은 판정에 들지 않는다
    assert reliable(view(firewall=[fw("Domain"), fw("Private"), fw("Public", unicast=0)]))
    # 켜진 값이 NotConfigured(2) 이거나 True(1) 이면 허용이다
    assert reliable(view(firewall=[fw("Domain"), fw("Private", unicast=1), fw("Public")]))


def test_wm162_a_block_rule_a_policy_denial_or_a_third_party_firewall_each_make_it_unsure():
    # 모든 프로그램에 걸린 UDP 들어옴 차단 규칙
    assert not reliable(view(rules=[block()]))
    # rcm 의 pythonw · python 에 걸린 규칙
    assert not reliable(view(rules=[block(program=PYTHONW)]))
    assert not reliable(view(rules=[block(program=RCM_PYTHONS[1].upper())]))
    # 협정되지 않은 프로그램 · 쓰지 않는 프로필 · 낮은 고정 포트의 규칙은 통과한다
    assert reliable(view(rules=[block(program="C:\\Other\\x.exe")]))
    assert reliable(view(rules=[block(profile="Public")]))
    # 응답이 오는 포트(질의 소켓의 지역 포트)를 알면 그 포트를 막는 규칙만 막는다(검토 1.4). 포트를
    # 모르면 막을 수 있는 규칙이다 — `test_m17_pr8_round1_first_main` 이 본다
    assert reliable(view(rules=[block(port="53")]), local_port=54321)
    # 이 프로필에 걸리는 규칙: 목록 · 숫자 플래그
    assert not reliable(view(rules=[block(profile="Domain, Private")]))
    assert not reliable(view(rules=[block(profile=2)]))  # 1 Domain · 2 Private · 4 Public
    # 임시 포트에 걸린 규칙은 응답을 막는다
    assert not reliable(view(rules=[block(port="49152-65535")]))
    # 모르는 글(`RPC`)은 낮은 고정 포트로 읽지 않는다
    assert not reliable(view(rules=[block(port="RPC")]))
    # 그룹 정책이 유니캐스트 응답을 막음
    assert not reliable(view(firewall=[fw("Domain"), fw("Private", unicast=0), fw("Public")]))
    # 제3자 방화벽
    assert not reliable(view(products=["Windows Firewall", "Acme Shield"]))
    # UDP 가 아닌 규칙은 해당 없음
    assert reliable(view(rules=[block(protocol="TCP")]))


def test_wm162_a_firewall_that_is_off_for_the_profile_needs_no_rule_reading():
    off = view(
        firewall=[fw("Domain"), fw("Private", enabled=0, inbound=0, unicast=0), fw("Public")],
        rules=[block()],
    )
    assert reliable(off)


def test_wm177_blocking_all_inbound_or_an_unreadable_security_center_is_unsure():
    assert not reliable(view(firewall=[fw("Domain"), fw("Private", inbound=0), fw("Public")]))
    assert not reliable(view(firewall=[fw("Domain"), fw("Private", inbound="False"), fw("Public")]))
    assert not reliable(view(products=None))  # SecurityCenter2 를 읽을 수 없었다
    got = verdict(view(products=None))
    assert any("firewall" in r.lower() for r in got.reasons), got.reasons


def test_wm163_a_counted_interface_the_search_did_not_ask_on_is_unsure():
    got = verdict(view(), queried=(WSL, TAILSCALE))  # Wi-Fi 로는 묻지 않았다
    assert not got.reliable
    assert any("Wi-Fi" in r for r in got.reasons), got.reasons
    assert not reliable(view(), queried=())  # 질의 목록을 못 읽었다(POSIX 와 같은 빈 목록)


def test_wm163_a_failing_loopback_leg_alone_is_not_a_search_error(monkeypatch):
    from test_m17_pr4_mdns import FakeSocket, adapter

    clock = Clock()

    class Quiet(FakeSocket):
        """질의만 나가고 답은 없다 — 기다림은 가짜 시계가 받는다."""

        def settimeout(self, seconds: float) -> None:
            pass

        def recvfrom(self, size: int) -> tuple[bytes, tuple[str, int]]:
            clock.sleep(0.2)
            raise TimeoutError

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "ipv4_adapters", lambda: [adapter(LAN, kind=71, index=3)])
    sock = Quiet(fail_on={"127.0.0.1"})
    got = mdns.search_servers(0.5, sock_factory=lambda: sock, clock=clock)
    assert got.error is None and got.found == ()
    assert LAN in {s[0] for s in sock.sent}  # 같은 망 송신은 나갔다


# ── 제품 쪽 판정: 8787 · 오류 · 한 대 ────────────────────────────────────────


def first_world(tmp_path, doc: Any, *, found_result=NOBODY, answers=None, queried=(LAN,), **kw):
    """Windows 인 척하는 세계 + 정해 준 찾기 결과 · 망 조회. 잠은 가짜 시계가 받는다."""
    clock = Clock()
    win = Win(
        tmp_path,
        answers=answers,
        profiles=[profile("Private")],
        counted=[7],
        clock=clock,
        sleep=clock.sleep,
        **kw,
    )
    win.world.search = Search(found_result)
    win.world.network_view = lambda: doc if isinstance(doc, str) else text(doc)
    win.world.queried_ips = lambda: list(queried)
    if "active_adapters" not in kw:  # 찾기가 질의를 보낸 켜진 인터페이스는 찾기의 목록에도 있다(O4)
        win.world.active_adapters = lambda: _inventory_of(doc, queried)
    win.clock = clock
    return win


def _inventory_of(doc: Any, queried: tuple[str, ...]) -> list[tuple[int, str]]:
    """조회 결과에서 켜져 있고 질의를 보낸 주소를 가진 인터페이스 — 실제 찾기의 목록과 같은 모양."""
    try:
        found = json.loads(doc) if isinstance(doc, str) else doc
        return [
            (one["index"], address)
            for one in found["interfaces"]
            if one.get("up") and isinstance(one.get("ipv4"), list)
            for address in one["ipv4"]
            if address in queried
        ]
    except (ValueError, KeyError, TypeError):
        return []


def run_first(win: Win, *extra: str) -> int:
    argv = ["--config", str(win.config), "--service-file", str(win.service), "--label", LABEL]
    return setup.run(setup.build_parser().parse_args([*argv, *extra, "--yes"]), win.world)


def became_main(win: Win) -> bool:
    return win.config.exists()


def test_wm46_a_windows_pc_with_no_coordinator_and_private_networks_becomes_the_main(tmp_path):
    win = first_world(tmp_path, view())
    assert run_first(win) == 0, win.text
    assert became_main(win)
    assert "cannot be the coordinator on Windows" not in win.text
    assert "this machine is the coordinator now" in win.text


def test_wm47_a_windows_pc_that_finds_one_coordinator_follows_it_as_a_worker(tmp_path, monkeypatch):
    win = first_world(tmp_path, view(), found_result=found("http://192.0.2.77:8787"))
    followed: list[Any] = []

    def follow(args, world, search, explicit):
        followed.append(search)
        return args, None

    monkeypatch.setattr(setup, "_follow_found", follow)
    args = setup.build_parser().parse_args([])
    setup._find_first(args, win.world)
    assert [s.found[0].port for s in followed] == [8787]  # 1.0.0 의 `one` 길
    assert not became_main(win)
    assert setup._proposal_of(followed[0], win.world).kind == "one"


def test_wm48_a_blocked_search_on_windows_asks_and_never_reads_as_nobody(tmp_path):
    win = first_world(tmp_path, view(), found_result=BLOCKED)
    code = run_first(win)
    assert code == 2, win.text
    assert not became_main(win)
    assert "cannot search this network: EHOSTUNREACH" in win.text
    assert sum(1 for _ in win.clock.slept) == 2  # 세 번 찾는다(10초 간격, 가짜 시계)


def test_wm102_an_unsure_windows_pc_asks_and_does_not_become_the_main(tmp_path):
    doc = with_interface(view(), "Wi-Fi", category=0)
    win = first_world(tmp_path, doc)
    code = run_first(win)
    assert code == 2, win.text  # 묻는 말이 터미널 없이 닿을 곳이 없다
    assert not became_main(win)
    assert "Wi-Fi" in win.text and "Public" in win.text
    assert "cannot be the coordinator on Windows" not in win.text


def test_wm102_the_question_offers_this_computer_as_the_main_by_default(tmp_path):
    doc = with_interface(view(), "Wi-Fi", category=0)
    win = first_world(tmp_path, doc, answers=[""])
    argv = ["--config", str(win.config), "--service-file", str(win.service), "--label", LABEL]
    setup.run(setup.build_parser().parse_args(argv), win.world)
    err = win.err.getvalue()
    assert ROLE_QUESTION in err
    assert "role [coordinator-worker]" in err, err  # 빈 답이 이 컴퓨터를 메인으로 만든다


def test_wm112_a_failing_query_asks_and_names_why(tmp_path):
    win = first_world(tmp_path, view())

    def fails() -> str:
        raise OSError("PowerShell could not be run")

    win.world.network_view = fails
    assert run_first(win) == 2, win.text
    assert not became_main(win)
    assert "could not read the network state" in win.text


@pytest.mark.parametrize("raw", ["", "not json", "{}", '{"interfaces": []}'])
def test_wm112_an_unreadable_answer_asks(tmp_path, raw):
    win = first_world(tmp_path, raw)
    assert run_first(win) == 2, win.text
    assert not became_main(win)


@pytest.mark.parametrize("name", ["cygwin", "msys"])
def test_wm46_cygwin_and_msys_stay_other_none(name):
    got = core.first_role_proposal(0, None, name, False)
    assert (got.kind, got.role) == ("other_none", None)


def test_wm46_the_old_windows_none_names_are_gone():
    assert not hasattr(core, "PROPOSAL_WINDOWS_NONE") and not hasattr(core, "WINDOWS_LIKE")
    assert not hasattr(setup, "WINDOWS_MAIN_LINE")


# ── 8787 (WM49) ──────────────────────────────────────────────────────────────


def test_wm49_a_port_held_by_another_program_does_not_make_this_pc_the_main(tmp_path):
    win = first_world(tmp_path, view(), port_in_use=lambda host, port: True)
    assert run_first(win) == 2, win.text
    assert not became_main(win)
    assert "already in use" in win.text


class _Refusing:
    """`bind` 가 정해 둔 오류로 실패하는 소켓 대역."""

    def __init__(self, error: int | None):
        self.error, self.bound, self.options = error, [], []

    def setsockopt(self, *a: Any) -> None:
        self.options.append(a)

    def bind(self, address: Any) -> None:
        self.bound.append(address)
        if self.error is not None:
            raise OSError(self.error, "x")

    def __enter__(self) -> _Refusing:
        return self

    def __exit__(self, *a: Any) -> None:
        pass


@pytest.mark.parametrize(
    ("error", "want"), [(None, False), (errno.EADDRINUSE, True), (errno.EACCES, True)]
)
def test_wm49_on_windows_the_port_is_tried_with_an_exclusive_bind(monkeypatch, error, want):
    sock = _Refusing(error)
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "exclusive_bind", lambda s: s.setsockopt("exclusive"))
    monkeypatch.setattr(socket, "socket", lambda *a, **k: sock)
    assert setup.port_in_use("0.0.0.0", 8787) is want
    assert sock.options == [("exclusive",)]  # 바인드하기 전에 독점을 건다


@windows_only
def test_wm49_real_a_server_bound_only_to_loopback_still_holds_the_port():
    held = socket.socket()
    try:
        held.bind(("127.0.0.1", 0))
        held.listen()
        port = held.getsockname()[1]
        assert setup.port_in_use(core.ALL_ADDRESS, port) is True
    finally:
        held.close()


@windows_only
def test_wm49_real_a_free_port_is_free():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    assert setup.port_in_use(core.ALL_ADDRESS, port) is False


# ── 진짜 조회(읽기만) ────────────────────────────────────────────────────────


@windows_only
def test_wm144_real_the_query_reads_this_pc_and_the_answer_parses():
    raw = setup.network_view()
    parsed = core.parse_network_view(raw)
    assert parsed.interfaces and parsed.firewall
    got = core.windows_main_verdict(parsed, tuple(mdns.interface_ips()), RCM_PYTHONS)
    assert isinstance(got.reliable, bool) and (got.reliable or got.reasons)
