"""M17 PR8 라운드 1 — 첫 메인 판정이 열린 채로 틀리는 길을 막는다(Group A, 검토 1.1~1.6).

「메인 없음」은 모든 것이 읽혔고 맞아떨어질 때만 믿는다. 이 파일의 시험은 그 가운데 읽지 못했거나
맞추지 못한 것이 하나라도 있으면 `windows_unsure` 가 되는지 본다. 바깥 세계는 가짜이고 모든 자리
(HOME · USERPROFILE · LOCALAPPDATA · APPDATA · ProgramData · XDG)는 임시 폴더다. 진짜 작업 스케줄러
· 방화벽 · 네트워크에는 닿지 않는다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from remote_ci_monitor import mdns, setup, winapi
from remote_ci_monitor.core import setup as core
from test_m17_pr7_setup import home  # noqa: F401 — 격리 픽스처
from test_m17_pr8_first_main import (
    LAN,
    RCM_PYTHONS,
    TAILSCALE,
    WSL,
    became_main,
    block,
    first_world,
    fw,
    nic,
    run_first,
    text,
    verdict,
    view,
    with_interface,
)
from test_setup_knock import Clock

pytestmark = pytest.mark.usefixtures("home")

ETH = "192.0.2.9"


def unsure(doc: Any, **kw: Any) -> bool:
    """읽지 못해 `ValueError` 이거나 믿을 수 없다고 하면 참 — 어느 쪽이든 「메인 없음」은 아니다."""
    queried = kw.pop("queried", (LAN, WSL, TAILSCALE, ETH))
    try:
        got = core.windows_main_verdict(
            core.parse_network_view(text(doc)), queried, RCM_PYTHONS, **kw
        )
    except ValueError:
        return True
    return not got.reliable


# ── A1 · 보낸 인터페이스만 물은 것이다(1.1) ──────────────────────────────────


def _quiet_socket(fail_on: set[str], port: int | None = 54321):
    from test_m17_pr4_mdns import FakeSocket

    clock = Clock()

    class Quiet(FakeSocket):
        def settimeout(self, seconds: float) -> None:
            pass

        def recvfrom(self, size: int) -> tuple[bytes, tuple[str, int]]:
            clock.sleep(0.2)
            raise TimeoutError

        def getsockname(self) -> tuple[str, int]:
            return ("0.0.0.0", port)

    return Quiet(fail_on=fail_on), clock


def test_wm163_an_interface_whose_send_failed_is_not_counted_as_asked(monkeypatch, tmp_path):
    from test_m17_pr4_mdns import adapter

    sock, clock = _quiet_socket({ETH})
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(
        winapi,
        "ipv4_adapters",
        lambda: [adapter(LAN, kind=71, index=2), adapter(ETH, kind=6, index=10)],
    )
    got = mdns.search_servers(0.5, sock_factory=lambda: sock, clock=clock)
    assert got.error is None and got.found == ()  # 한쪽 송신 실패는 오류로 올라오지 않는다
    assert got.asked == (LAN,)  # 둘째 인터페이스는 두 번 다 실패했다 — 물은 것이 아니다
    doc = view(
        interfaces=[
            nic("Wi-Fi", index=2, ipv4=(LAN,)),
            nic("이더넷", index=10, kind=6, ipv4=(ETH,), category=1),
        ]
    )
    # 낡은 길(`queried_ips`)은 둘 다 물었다고 말한다 — 판정은 그것을 믿지 않는다
    win = first_world(tmp_path, doc, found_result=got, queried=(LAN, ETH))
    assert run_first(win) == 2, win.text
    assert not became_main(win)
    assert "이더넷" in win.text and "did not ask" in win.text


def test_wm163_the_default_route_send_alone_does_not_make_an_interface_asked(monkeypatch):
    from test_m17_pr4_mdns import adapter

    sock, clock = _quiet_socket({LAN, ETH})  # 인터페이스마다의 송신은 모두 실패, 기본 경로만 나간다
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(
        winapi,
        "ipv4_adapters",
        lambda: [adapter(LAN, kind=71, index=2), adapter(ETH, kind=6, index=10)],
    )
    got = mdns.search_servers(0.5, sock_factory=lambda: sock, clock=clock)
    assert got.asked == ()


def test_wm163_the_search_records_the_local_port_of_its_socket(monkeypatch):
    sock, clock = _quiet_socket(set(), port=40123)
    got = mdns.search_servers(0.5, sock_factory=lambda: sock, clock=clock)
    assert got.local_port == 40123
    sock2, clock2 = _quiet_socket(set())
    sock2.getsockname = lambda: (_ for _ in ()).throw(OSError("closed"))  # type: ignore[method-assign]
    assert mdns.search_servers(0.5, sock_factory=lambda: sock2, clock=clock2).local_port is None


# ── A2 · 조회의 합침: 어댑터 · 설정 · 프로필 · 목록이 맞아야 한다(1.2) ──────────


def test_wm112_the_script_includes_hidden_adapters_and_hides_no_ambiguity():
    script = setup.NETWORK_VIEW_SCRIPT
    assert "-IncludeHidden" in script
    assert "Select-Object -First 1" not in script  # 여럿이 맞아도 하나만 고르는 길이 없다


def test_wm112_an_up_adapter_whose_ip_configuration_is_not_found_once_is_unsure():
    for count in (0, 2):
        doc = with_interface(view(), "Wi-Fi", cfg_count=count)
        assert unsure(doc), count


def test_wm112_a_profile_matched_twice_or_a_guid_that_disagrees_is_unsure():
    assert unsure(with_interface(view(), "Wi-Fi", profile_count=2))
    other = "{FFFFFFFF-0000-0000-0000-000000000000}"
    assert unsure(with_interface(view(), "Wi-Fi", cfg_guid=other))
    # 설정이 GUID 를 말하지 않으면(null) 색인만 본다
    assert not unsure(with_interface(view(), "Wi-Fi", cfg_guid=None), queried=(LAN, WSL, TAILSCALE))


def test_wm112_the_discovery_inventory_must_match_the_view_one_to_one():
    inventory = [(2, LAN), (27, WSL), (8, TAILSCALE)]
    queried = (LAN, WSL, TAILSCALE)
    assert not unsure(view(), queried=queried, inventory=inventory)
    # 찾기가 아는 활성 인터페이스(색인 31)가 조회에 없다 — 맞출 수 없다
    assert unsure(view(), queried=queried, inventory=[*inventory, (31, ETH)])
    # 색인은 맞는데 그 설정에 그 주소가 없다
    assert unsure(view(), queried=queried, inventory=[(2, "192.0.2.77"), (27, WSL), (8, TAILSCALE)])
    # 같은 색인이 조회에 두 번 나온다(숨은 어댑터와 겹침)
    twice = view(interfaces=[*view()["interfaces"], nic("Wi-Fi 숨김", index=2, ipv4=(LAN,))])
    assert unsure(twice, queried=queried, inventory=inventory)


# ── A3 · 덜 온 JSON 은 모른다(1.3) ────────────────────────────────────────────


def test_wm112_an_incomplete_answer_is_not_read_as_no_interface_no_rule_or_no_product():
    public = nic("Ethernet 2", index=12, kind=6, ipv4=(ETH,), category=0)
    up_unknown = view(interfaces=[*view()["interfaces"], {**public, "up": None}])
    assert unsure(up_unknown)  # `up: null` 을 내려 있다고 읽지 않는다
    no_rules = view()
    del no_rules["rules"]
    assert unsure(no_rules)  # `rules` 가 아예 없다 — 빈 목록이 아니다
    assert unsure(view(rules=[block(protocol=None)]))  # 프로토콜을 모르는 규칙
    assert unsure(view(rules=[block(protocol="Carrier Pigeon")]))
    assert unsure(view(rules=[{k: v for k, v in block().items() if k != "program"}]))
    assert unsure(view(products=["Windows Firewall", ""]))  # 이름이 빈 제품


def test_wm112_the_legitimate_empty_answers_still_read_as_reliable():
    queried = (LAN, WSL, TAILSCALE)
    for doc in (view(rules=[]), view(rules=None), view(rules=""), view(products=[])):
        assert not unsure(doc, queried=queried), doc.get("rules")
    # 숫자 프로토콜과 이름 프로토콜은 안다
    for proto in ("UDP", "TCP", "Any", "ICMPv4", "ICMPv6", "17", 6):
        assert not unsure(view(rules=[block(protocol=proto, profile="Public")]), queried=queried)


# ── A4 · 49152 아래의 차단 규칙(1.4) ──────────────────────────────────────────


def test_wm162_a_rule_below_49152_blocks_a_reply_when_the_socket_is_in_its_range():
    rule = view(rules=[block(port="20000-45000")])
    queried = (LAN, WSL, TAILSCALE)
    assert unsure(rule, queried=queried, local_port=30000)  # 응답이 오는 포트가 그 범위다
    assert not unsure(rule, queried=queried, local_port=54321)  # 범위 밖이다
    assert unsure(rule, queried=queried, local_port=None)  # 포트를 모르면 막을 수 있는 규칙이다


def test_wm162_a_rule_on_a_single_low_port_matters_only_when_that_is_the_port():
    queried = (LAN, WSL, TAILSCALE)
    assert not unsure(view(rules=[block(port="53")]), queried=queried, local_port=54321)
    assert unsure(view(rules=[block(port="53")]), queried=queried, local_port=53)
    assert unsure(view(rules=[block(port="53")]), queried=queried, local_port=None)


def test_wm113_a_rule_only_on_the_mdns_listener_port_is_never_consulted():
    queried = (LAN, WSL, TAILSCALE)
    rule = view(rules=[block(port="5353")])
    for known in (None, 54321, 5353):
        assert not unsure(rule, queried=queried, local_port=known)
    # 5353 과 다른 포트를 같이 막는 규칙은 아니다
    assert unsure(view(rules=[block(port="5353,40000-50000")]), queried=queried, local_port=None)


# ── A5 · 링크 로컬 인터페이스(1.5) ────────────────────────────────────────────


def test_wm111_a_link_local_adapter_that_is_up_and_not_virtual_is_part_of_the_decision():
    queried = (LAN, WSL, TAILSCALE)
    public = nic("Ethernet 2", index=12, kind=6, ipv4=("169.254.7.7",), gateway=False, category=0)
    doc = view(interfaces=[*view()["interfaces"], public])
    got = verdict(doc, queried)
    assert not got.reliable
    assert any("Ethernet 2" in r for r in got.reasons), got.reasons
    # Private 이어도 찾기가 거기로는 묻지 않는다(링크 로컬은 질의 목록에 없다) — 물은 곳이 아니다
    private = {**public, "category": 1}
    got = verdict(view(interfaces=[*view()["interfaces"], private]), queried)
    assert not got.reliable and any("did not ask" in r for r in got.reasons), got.reasons


def test_wm111_a_link_local_adapter_with_no_profile_and_no_gateway_is_not_counted():
    quiet = nic("vEthernet (Default)", index=30, kind=6, ipv4=("169.254.1.1",), gateway=False)
    quiet["category"], quiet["profile_count"] = None, 0
    doc = view(interfaces=[*view()["interfaces"], quiet])
    assert verdict(doc, (LAN, WSL, TAILSCALE)).reliable


# ── A6 · 이미 있는 Windows 작업은 첫 설치를 막는다(1.6) ───────────────────────


def a_task(label: str = "my-own-worker", config: str = r"D:\other\worker.toml"):
    return setup.WindowsTask(label=label, role="worker", config=config)


def test_wm46_an_installed_rcm_task_under_any_label_stops_the_automatic_promotion(tmp_path):
    win = first_world(tmp_path, view(), windows_tasks=lambda: [a_task()])
    assert run_first(win) == 2, win.text
    assert not became_main(win)
    assert "my-own-worker" in win.text and "already has an rcm" in win.text


def test_wm46_an_unreadable_task_list_never_promotes_the_machine(tmp_path):
    def unreadable() -> list[Any]:
        raise OSError("schtasks did not answer")

    win = first_world(tmp_path, view(), windows_tasks=unreadable)
    assert run_first(win) == 2, win.text
    assert not became_main(win)
    assert "Task Scheduler" in win.text


def test_wm46_an_empty_task_list_leaves_the_decision_to_the_search(tmp_path):
    win = first_world(tmp_path, view(), windows_tasks=lambda: [])
    assert run_first(win) == 0, win.text
    assert became_main(win)


def test_wm46_the_task_inventory_reads_only_rcm_keeper_tasks():
    keeper = core.task_xml(
        command=r"C:\Tools\v\Scripts\pythonw.exe",
        arguments=core.keeper_arguments(r"C:\cfg\worker.toml", "worker"),
        user="S-1-5-21-1-2-3-1001",
        label="rcm-worker",
        role="worker",
    ).decode("utf-16")
    inner = keeper.split("?>", 1)[1].strip()
    uri = "<RegistrationInfo><URI>" + chr(92) + "rcm-worker</URI>"
    named = inner.replace("<RegistrationInfo>", uri)
    foreign = named.replace("remote_ci_monitor.worker_keeper", "other_tool")
    # `Export-ScheduledTask` 는 작업마다 이어 내고 감싸는 요소가 없다(3라운드 O5: 남는 글은 모른다)
    doc = f'<?xml version="1.0"?>{named}{foreign}'
    (one,) = setup.parse_task_inventory(doc)
    assert (one.label, one.role, one.config) == ("rcm-worker", "worker", r"C:\cfg\worker.toml")
    with pytest.raises(ValueError):
        setup.parse_task_inventory("not xml at all")


def test_wm46_the_inventory_is_not_asked_off_windows(tmp_path):
    """다른 OS 의 첫 설치는 작업 스케줄러에 묻지 않는다."""
    win = first_world(tmp_path, view(), windows_tasks=lambda: pytest.fail("asked"))
    win.world.platform = "linux"
    args = setup.build_parser().parse_args([])
    setup._why_not_main(args, win.world, [])


def test_the_json_helper_round_trips():
    assert json.loads(text(fw("Private")))["profile"] == "Private"


# ── E3: 판정의 양쪽 끝을 시험으로 잡는다 ──────────────────────────────────────────


def test_wm143_an_identifying_wifi_is_unsure_even_beside_a_private_counted_ethernet():  # WM143
    doc = with_interface(view(), "Wi-Fi", category=None)  # 게이트웨이는 있고 프로필이 아직 없다
    doc["interfaces"].append(
        nic("이더넷 2", index=11, kind=6, ipv4=(ETH,), gateway=True, category=1)  # 센 Private
    )
    got = verdict(doc, queried=(LAN, WSL, TAILSCALE, ETH))
    assert not got.reliable
    assert any("Wi-Fi" in r for r in got.reasons), got.reasons
    assert not any("이더넷 2" in r for r in got.reasons)  # 문제는 식별 중인 쪽 하나다
    # 같은 PC 에서 Wi-Fi 가 식별을 마치면 믿는다 — 앞의 불확실은 Private 이웃 때문에 사라지지 않았다
    done = with_interface(doc, "Wi-Fi", category=1)
    assert verdict(done, queried=(LAN, WSL, TAILSCALE, ETH)).reliable


def test_wm102_an_empty_answer_to_the_role_question_makes_this_the_coordinator_worker(
    tmp_path, monkeypatch
):  # WM102
    doc = with_interface(view(), "Wi-Fi", category=0)  # Public: 묻는다
    win = first_world(tmp_path, doc, answers=[""])
    argv = ["--config", str(win.config), "--service-file", str(win.service), "--label", "x.y"]
    chosen: list[str] = []
    real = setup._ask_role

    def spy(ask, default=None):
        chosen.append(real(ask, default))
        return chosen[-1]

    monkeypatch.setattr(setup, "_ask_role", spy)
    setup.run(setup.build_parser().parse_args(argv), win.world)
    assert chosen == ["coordinator-worker"]  # 빈 답이 질문의 기본값을 그대로 받아 메인으로 간다


@pytest.mark.parametrize("role", ["coordinator-worker", "worker"])
def test_the_task_file_setup_renders_is_the_one_register_service_accepts_byte_for_byte(
    tmp_path, monkeypatch, role
):  # E3
    """`_task_file` 의 바이트가 `install._register_task` 의 「rcm 이 쓴 그대로」 검사를 넘고 승격
    요청의 작업 하나가 된다 — 다시 만든 바이트와 한 글자도 다르면 등록하지 않는 문이다."""
    from remote_ci_monitor import elevated, install

    pythonw = r"C:\Tools\rcm venv\Scripts\pythonw.exe"
    sid = "S-1-5-21-1-2-3-1001"
    monkeypatch.setattr(setup, "find_pythonw", lambda: pythonw)
    monkeypatch.setattr(setup, "_task_account", lambda: sid)
    config = r"C:\Users\me\AppData\Local\rcm\config\server.toml"
    plan = type("P", (), {"role": role, "config": config})()
    raw = setup._task_file(plan, "com.remote-ci-monitor.x")
    asked: list[elevated.Request] = []

    def elevate(req):
        asked.append(req)
        return elevated.Outcome(code=0, lines=(), failed=())

    monkeypatch.setattr(install, "SYSTEM", install.System(elevate=elevate, sid=lambda: sid))
    path = tmp_path / "t.xml"
    path.write_bytes(raw)
    install.register_service(path, label="com.remote-ci-monitor.x", manager=core.TASK)
    (req,) = asked
    (spec,) = req.tasks
    assert spec.command == pythonw and spec.user == sid
    assert spec.role == ("server" if role in core.SERVER_ROLES else "worker")
    text_ = raw.decode("utf-16")  # 작업 XML 은 UTF-16 이다
    assert "<Description>" in text_ or "<Command>" in text_
    path.write_bytes(
        text_.replace("<Command>", "<Command> ", 1).encode("utf-16")
    )  # 공백 하나만 달라도
    with pytest.raises(install.ServiceError, match="not the one rcm writes|not an rcm keeper"):
        install.register_service(path, label="com.remote-ci-monitor.x", manager=core.TASK)
    assert len(asked) == 1
