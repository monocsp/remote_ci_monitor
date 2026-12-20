# ruff: noqa: F811  # 픽스처(`sec` · `pd` · `tasks`)를 가져와 인자로 받는다
"""M17 PR8 3라운드 — 준비됐다는 읽기는 실제로 적용되는 것을 본다(O2), 임시 파일은 안전한 자리에만
둔다(O3), 목록이 모자라면 믿지 않는다(O4 · O5).

모든 자리는 임시 폴더이고, 작업 스케줄러 · 방화벽 · PowerShell 은 가짜다.
"""

from __future__ import annotations

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, install, winnet
from test_e2e_handover import LOGS, Bed, seed_files, srv  # noqa: F401
from test_m17_pr7_elevated import pd, sec  # noqa: F401 — 픽스처
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401
from test_m17_pr8_round2_staging import link_dir
from test_m17_pr8_round2_standby import reader, two_rules

# ── O2: 준비 확인은 ActiveStore(합쳐진 정책)에서 읽는다 ──────────────────────────────────────


def test_o2_the_active_rule_script_reads_the_effective_policy_and_the_plain_one_does_not():
    active = winnet.rule_script_get_active("rcm-mdns")
    plain = winnet.rule_script_get("rcm-mdns")
    assert "-PolicyStore ActiveStore" in active
    assert "-PolicyStore" not in plain  # 소유 확인 · 지우기는 저장소의 것을 읽는다


def test_o2_the_real_active_reader_runs_the_active_script(monkeypatch):
    seen: list[str] = []
    real = winnet.Real()
    monkeypatch.setattr(real, "_ps", lambda script: seen.append(script) or "")
    assert real.active_firewall_rule("rcm-tcp-9100") is None
    assert real.firewall_rule("rcm-tcp-9100") is None
    assert "ActiveStore" in seen[0] and "ActiveStore" not in seen[1]


def test_o2_a_rule_overridden_in_the_active_store_is_not_prepared(pd, sec, monkeypatch):
    rules = two_rules(pd, sec)
    persistent = reader(rules)
    overridden = {name: dict(rule) for name, rule in rules.items()}
    overridden["rcm-tcp-9100"]["action"] = "Block"  # 그룹 정책이 막는다
    monkeypatch.setattr(install.SYSTEM, "firewall_rule", persistent)  # 저장소에는 멀쩡하다
    monkeypatch.setattr(install.SYSTEM, "active_firewall_rule", reader(overridden), raising=False)
    with pytest.raises(OSError, match="firewall rule"):
        install.prepared_ports_live(pd.env)


def test_o2_a_rule_missing_in_the_active_store_is_not_prepared(pd, sec, monkeypatch):
    rules = two_rules(pd, sec)
    monkeypatch.setattr(install.SYSTEM, "firewall_rule", reader(rules))
    monkeypatch.setattr(install.SYSTEM, "active_firewall_rule", lambda name: None, raising=False)
    with pytest.raises(OSError, match="is gone"):
        install.prepared_ports_live(pd.env)


def test_o2_a_rule_present_in_the_active_store_is_prepared(pd, sec, monkeypatch):
    rules = two_rules(pd, sec)
    monkeypatch.setattr(install.SYSTEM, "firewall_rule", lambda name: None)  # 저장소는 안 본다
    monkeypatch.setattr(install.SYSTEM, "active_firewall_rule", reader(rules))
    assert install.prepared_ports_live(pd.env) == [9100]


# ── O3: 받는 폴더 안의 어느 링크도 따라가지 않고, 임시 파일은 전용 폴더에만 둔다 ─────────────────


def test_o3_a_link_in_the_middle_of_the_download_path_is_not_followed(srv, tmp_path):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.make_runner()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    files = bed.runner._staging() / "files"
    files.mkdir(parents=True)
    link_dir(files / "jobs", outside)  # 이어 받는 폴더 안의 한 단계 아래가 링크다
    assert bed.runner.run() == "rolled_back"
    assert list(outside.iterdir()) == []  # 링크를 따라 무엇도 쓰지 않았다
    assert bed.last()["code"] == become.CODE_FETCH


def test_o3_a_staging_link_is_refused_before_anything_is_changed_through_it(
    srv, tmp_path, monkeypatch
):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.make_runner()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    staging = bed.runner._staging()
    bed.server_data.mkdir(parents=True, exist_ok=True)
    link_dir(staging, outside)
    touched: list[bool] = []
    real_private = become.private_folder

    def private(folder):
        touched.append(become._is_link(folder))  # 링크인 채 권한을 바꾸면 밖의 폴더가 바뀐다
        real_private(folder)

    monkeypatch.setattr(become, "private_folder", private)
    assert bed.runner.run() == "rolled_back"
    assert touched == [] or not any(touched)


def test_o3_a_real_file_named_dot_part_is_never_deleted_by_the_sweep(srv, tmp_path):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.make_runner()
    bed.server_data.mkdir(parents=True, exist_ok=True)
    staging = bed.runner._staging()
    files = staging / "files" / "jobs" / "1"
    files.mkdir(parents=True)
    real = files / "report.part"  # 받은 트리에 원래 있던 파일이다
    real.write_bytes(b"belongs to the tree")
    longer = files / "report.part-0123456789ab"
    longer.write_bytes(b"also the tree's")
    bed.runner._check_staging()
    assert real.read_bytes() == b"belongs to the tree"
    assert longer.read_bytes() == b"also the tree's"


def test_o3_leftovers_in_the_part_folder_are_swept_and_a_link_there_is_not_followed(srv, tmp_path):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.make_runner()
    bed.server_data.mkdir(parents=True, exist_ok=True)
    staging = bed.runner._staging()
    folder = staging / ".rcm-part"  # 4라운드 M-e: `files/` 밖의 전용 폴더다
    folder.mkdir(parents=True)
    (folder / "aaaaaaaaaaaa.part").write_bytes(b"half")
    (folder / "cccccccccccc").write_bytes(b"half too")  # 이 폴더 안은 이름을 가리지 않고 치운다
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "keep.txt").write_bytes(b"outside")
    link_dir(folder / "bbbbbbbbbbbb.part", outside)
    bed.runner._check_staging()
    assert list(folder.iterdir()) == []
    assert (outside / "keep.txt").read_bytes() == b"outside"  # 링크의 대상은 건드리지 않았다


def test_o3_a_download_leaves_no_temp_file_and_keeps_to_the_part_folder(srv, tmp_path):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_fetch
    parts: list[str] = []

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        before = {p for p in dest.parent.rglob("*") if p.is_file()}
        got = real(what, hid, dest, path=path, on_bytes=on_bytes)
        parts.append(path or what)
        assert {p for p in dest.parent.rglob("*") if p.is_file()} - before <= {dest}
        return got

    bed.client.handover_fetch = fetch
    assert bed.run() == "committed"
    assert len(parts) >= 3
    leftovers = [p for p in bed.runner._staging().rglob("*") if ".part" in p.name]
    assert all(p.parent.name == ".rcm-part" or p.name == ".rcm-part" for p in leftovers)


def test_o3_a_part_name_taken_by_someone_else_is_never_written_into_or_deleted(
    srv, tmp_path, monkeypatch
):
    import types

    from remote_ci_monitor import client as client_module

    real_hex = client_module.secrets.token_hex
    monkeypatch.setattr(
        client_module,
        "secrets",
        types.SimpleNamespace(token_hex=lambda n=32: "0123456789ab" if n == 6 else real_hex(n)),
    )
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_fetch
    planted: list = []
    kept: list[bytes] = []

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        taken = dest.parent / "0123456789ab.part"  # 4라운드 M-e: 받는 자리가 전용 폴더다
        if not planted:
            taken.parent.mkdir(parents=True, exist_ok=True)
            taken.write_bytes(b"SOMEONE ELSE")  # 첫 받기 직전에 남이 그 이름을 먼저 차지했다
            planted.append(taken)
        try:
            return real(what, hid, dest, path=path, on_bytes=on_bytes)
        except FileExistsError:
            kept.append(taken.read_bytes())  # 우리가 만들지 않은 파일을 지우지 않았다
            raise

    bed.client.handover_fetch = fetch
    bed.run()
    assert planted and kept == [
        b"SOMEONE ELSE"
    ]  # 있는 이름 위에는 쓰지 않고 실패했고 지우지 않았다


# ── O4: 찾기가 아는 목록과 조회는 양쪽으로 맞아야 한다 ─────────────────────────────────────────

from test_m17_pr8_first_main import LAN, TAILSCALE, WSL, view  # noqa: E402
from test_m17_pr8_round1_first_main import unsure  # noqa: E402


def test_o4_a_queried_up_interface_missing_from_the_inventory_is_unsure():
    queried = (LAN, WSL, TAILSCALE)
    full = [(2, LAN), (27, WSL), (8, TAILSCALE)]
    assert not unsure(view(), queried=queried, inventory=full)
    # 찾기가 질의를 보냈고 조회도 켜져 있다고 하는데 찾기의 활성 목록은 비어 있다
    assert unsure(view(), queried=queried, inventory=[])
    # 하나만 빠져도 그 인터페이스는 어느 쪽이 맞는지 모른다
    for missing in full:
        assert unsure(view(), queried=queried, inventory=[x for x in full if x != missing])


def test_o4_the_inventory_check_is_off_when_no_inventory_is_supplied():
    assert not unsure(view(), queried=(LAN, WSL, TAILSCALE))  # 목록이 없으면 이 비교는 하지 않는다


def test_o4_an_interface_the_search_did_not_ask_on_is_not_required_in_the_inventory():
    # 질의를 보내지 않은 인터페이스(WSL · Tailscale)는 목록에 없어도 된다 — 그것까지 요구하면
    # 가상 어댑터가 있는 모든 PC 가 믿을 수 없게 된다
    assert not unsure(view(), queried=(LAN,), inventory=[(2, LAN)])


# ── O5: 작업 목록의 읽지 못한 꼬리와 지킴이처럼 보이는데 읽을 수 없는 동작은 「모름」이다 ────────

from remote_ci_monitor import setup as rcm_setup  # noqa: E402
from test_m17_pr8_round2_network import keeper_xml  # noqa: E402


def other_task() -> str:
    return keeper_xml("other").replace("remote_ci_monitor.worker_keeper", "other_tool")


@pytest.mark.parametrize(
    "tail",
    [
        '<?xml version="1.0"?><Tas',  # 선언 뒤에서 끊긴 다음 작업
        "garbage",  # 작업도 선언도 아닌 글
        "<Task version='1.4'><Actions><Exec><Command>C:/x.exe</Command>",  # 닫히지 않은 작업
    ],
)
def test_o5_any_unconsumed_text_after_the_complete_tasks_is_unreadable_not_empty(tail):
    with pytest.raises(ValueError):
        rcm_setup.parse_task_inventory(other_task() + "\n" + tail)


def test_o5_xml_declarations_and_blank_space_between_tasks_are_fine():
    declaration = '<?xml version="1.0" encoding="UTF-16"?>'
    raw = f"{declaration}\n{other_task()}\n\n{declaration}\n{keeper_xml('rcm-worker')}\n"
    (one,) = rcm_setup.parse_task_inventory(raw)
    assert one.label == "rcm-worker"


@pytest.mark.parametrize("option", ["-I", "-X utf8", "-u -B"])
def test_o5_a_keeper_with_python_options_before_the_module_is_not_read_as_no_keeper(option):
    raw = keeper_xml("rcm-worker").replace("<Arguments>", f"<Arguments>{option} ", 1)
    assert "worker_keeper" in raw and f"<Arguments>{option} -m" in raw
    with pytest.raises(ValueError):  # PowerShell 의 걸러내기는 이 작업을 지킴이로 잡는다
        rcm_setup.parse_task_inventory(raw)


def test_o5_a_foreign_action_that_only_mentions_nothing_of_the_keeper_is_still_skipped():
    assert rcm_setup.parse_task_inventory(other_task()) == []


def test_t4_a_task_start_that_no_closed_task_accounts_for_is_unreadable_not_one_task():
    # 닫힌 작업 하나가 시작을 둘 품는다(주석 안의 시작 · 닫히지 않은 작업이 삼킨 다음 작업). 남는
    # 글은 없으므로 이 경우를 잡는 것은 시작 수와 닫힌 작업 수의 비교뿐이다
    inner = keeper_xml("rcm-worker").replace(
        "<RegistrationInfo>", "<RegistrationInfo><!-- <Task version='1.4'> -->", 1
    )
    assert inner.count("<Task") == 2
    with pytest.raises(ValueError):
        rcm_setup.parse_task_inventory(inner)
