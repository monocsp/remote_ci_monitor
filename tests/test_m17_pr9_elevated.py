"""M17 PR9 — 승격된 단계가 옮기기 · sshd · 관리자 키를 한다(`docs/m17-workplan.md` §4.7 · §4.9 ·
§4.4, 13.9). PR7 의 가짜 세계 위에서 어느 OS 에서나 돈다. 진짜 작업 스케줄러 · sshd ·
`%ProgramData%` 는 건드리지 않는다.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from m17_pr7_support import ME, make_pd, make_sec
from m17_pr9_support import KEY, PAIR, KeyWorld, SshdWorld, old_layout
from remote_ci_monitor import admin_key, elevated, installed, win_real, win_sshd
from remote_ci_monitor.core import setup as core
from remote_ci_monitor.core import sshfiles as sf
from test_m17_pr7_elevated import (
    FakeWorld,
    expected_rule,
    go,
    record,
    request,
    seed,
)

WORKER = "com.remote-ci-monitor.worker"
SERVER = "com.remote-ci-monitor.server"


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


class World(FakeWorld):
    """PR7 의 가짜에 옮기기 · sshd · 키가 더 부르는 것을 더한다."""

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.sshd = SshdWorld()
        self.keys = KeyWorld()
        self.fetched: object = None
        self.order: list[str] = []

    def task_create(self, label, xml, replace=False) -> None:
        facts = core.task_facts(xml)
        off = dict(facts.settings).get("Enabled") == "false"
        super().task_create(label, xml, replace)
        if off:  # 꺼진 작업은 방아쇠가 있어도 뜨지 않는다
            self.states[label] = "Disabled"
            if label in self.trigger_started:
                self.trigger_started.remove(label)

    def task_set_enabled(self, label: str, enabled: bool) -> None:
        self.calls.append(("task_set_enabled", label, enabled))
        if enabled:
            self.states[label] = (
                "Ready" if self.states.get(label) == "Disabled" else self.states.get(label, "Ready")
            )
        else:
            self.states[label] = "Disabled"

    def sshd_world(self):
        self.order.append("sshd")
        return self.sshd

    def key_world(self):
        return self.keys

    def profile_dir(self, sid):
        return r"C:\cfg"  # 설정 경로가 이 아래면 요청한 계정의 것이다(`home` 이 바꿔 끼운다)

    def fetch_main_key(self, spec, profile=None):
        self.order.append("fetch")
        return self.fetched


RCM_PYTHONW = r"C:\Users\me\AppData\Local\Programs\rcm\venv\Scripts\pythonw.exe"


def worker_xml(config: Path, *, user: str = ME, command: str = RCM_PYTHONW) -> bytes:
    return core.task_xml(
        command=command,
        arguments=core.keeper_arguments(str(config), "worker"),
        user=user,
        label=WORKER,
        role="worker",
    )


@pytest.fixture
def home(tmp_path, monkeypatch):
    base = tmp_path / "Users" / "me"
    old_layout(base)
    local = base / "AppData" / "Local"
    local.mkdir(parents=True)
    # 옮기기의 두 뿌리는 요청한 계정의 프로필 아래여야 한다 — 가짜 세계가 이 폴더를 프로필로 답한다
    monkeypatch.setattr(World, "profile_dir", lambda self, sid: str(base), raising=False)
    # 이 시험들은 진짜 폴더를 옮긴다 — 어느 OS 에서나 도는 경로는 Windows 절대 경로 꼴이 아니다
    monkeypatch.setattr(elevated, "_absolute_config", lambda path: True)
    monkeypatch.setattr(win_real, "main_idle", lambda home, get=None, config=None: "idle")
    monkeypatch.setattr(win_real, "tree_idle", lambda world, label: "idle")
    monkeypatch.setattr(win_real, "take_locks", lambda home, root=None, **kw: lambda: None)
    return base, local


def move_request(home, **kw):
    base, local = home
    return request(move=elevated.MoveSpec(str(base), str(local)), **kw)


# ── 요청의 꼴 ────────────────────────────────────────────────────────────────


def test_wm159_a_request_with_a_move_an_sshd_and_a_key_goes_through_the_command_line():
    req = request(
        move=elevated.MoveSpec(r"C:\Users\me", r"C:\Users\me\AppData\Local"),
        sshd=elevated.SshdSpec(user="me"),
        admin_key=elevated.AdminKeySpec(action="fetch", config=r"C:\cfg\worker.toml"),
    )
    assert elevated.decode(elevated.encode(req)) == req
    assert len(elevated.encode(req)) < elevated.REQUEST_LIMIT


@pytest.mark.parametrize(
    ("bad", "word"),
    [
        (dict(move=elevated.MoveSpec("relative", r"C:\x")), "move"),
        (dict(move=elevated.MoveSpec(r"C:\x", "a\nb")), "move"),
        (dict(sshd=elevated.SshdSpec(user="a b; calc")), "sshd"),
        (dict(admin_key=elevated.AdminKeySpec(action="launch")), "action"),
        (dict(admin_key=elevated.AdminKeySpec(action="fetch", config="rel.toml")), "path"),
        (dict(mode="key"), "key request"),
        (dict(mode="key", admin_key=elevated.AdminKeySpec(action="remove"), port=8787), "key"),
        (dict(mode="revert", sshd=elevated.SshdSpec(user="me")), "revert"),
    ],
)
def test_wm160_a_request_of_a_wrong_shape_is_refused_before_anything_is_done(bad, word):
    why = elevated.problem(request(**bad))
    assert why is not None and word in why


def test_wm160_a_key_line_with_options_or_two_lines_is_not_accepted_in_the_request():
    for line in (f'command="x" {KEY}', KEY + "\n" + KEY):
        spec = elevated.AdminKeySpec(
            action="set", public_key=line, fingerprint=sf.key_fingerprint(KEY),
            server="http://m:8787", user="me", pair_id=PAIR,
        )  # fmt: skip
        why = elevated.problem(request(mode="key", admin_key=spec))
        assert why is not None and "not accepted" in why


def test_the_steps_run_in_the_order_move_revert_tasks_firewall_sshd_key():
    req = request(
        move=elevated.MoveSpec(r"C:\h", r"C:\l"),
        revert=True,
        tasks=(),
        port=8787,
        sshd=elevated.SshdSpec(user="me"),
        admin_key=elevated.AdminKeySpec(action="fetch", config=r"C:\cfg\worker.toml"),
    )
    assert elevated.step_names(req) == [
        "the move",
        "the revert",
        "the firewall rules",
        "the move's end",
        "the OpenSSH server",
        "the administrator key",
    ]


# ── 옮기기(WM67 · WM118 · RC15) ──────────────────────────────────────────────


def test_wm118_the_task_is_registered_off_with_the_new_config_and_never_started(pd, home):
    base, local = home
    world = World()
    world.tasks[WORKER] = worker_xml(base / ".config" / "rcm" / "worker.toml")
    world.states[WORKER] = "Running"
    out = go(pd, world, move_request(home))
    assert out.code == 0, out.lines
    facts = core.task_facts(world.tasks[WORKER])
    assert facts.arguments[-1] == str(local / "rcm" / "config" / "worker.toml")
    assert dict(facts.settings).get("Enabled") == "false"
    registered = [c for c in world.calls if c[0] == "task_create"]
    assert registered == [("task_create", WORKER, True)]
    first_run = next(i for i, c in enumerate(world.calls) if c[0] == "task_run")
    assert world.calls.index(registered[0]) < first_run  # 7 전에는 /Run 이 없다
    assert world.trigger_started == []
    assert world.states[WORKER] == "Running"  # 7 에서 켜고 /Run 했다
    assert (local / "rcm" / "config" / "worker.toml").exists()


def test_rc15_a_task_that_is_not_rcms_keeper_for_the_old_place_stops_the_move_untouched(pd, home):
    base, local = home
    world = World()
    other = worker_xml(base / "elsewhere" / "worker.toml")
    world.tasks[WORKER] = other
    out = go(pd, world, move_request(home))
    assert world.tasks[WORKER] == other  # 다시 등록하지 않았다
    assert out.code == 1 and any("not what rcm registered" in line for line in out.lines)
    assert (base / ".config" / "rcm" / "worker.toml").exists()  # 파일도 옮기기 전에 멈췄다
    assert not world.ops("task_run") and not world.ops("task_end")


def test_wm67_the_move_goes_through_the_closed_list_and_ends_with_a_single_summary(pd, home):
    base, local = home
    world = World()
    out = go(pd, world, move_request(home))
    assert out.code == 0, out.lines
    assert "the move" in out.finished
    assert not (base / ".config" / "rcm" / "worker.toml").exists()
    assert (local / "rcm" / "config" / "worker.toml").read_bytes().startswith(b"server")
    assert out.changed  # 장부에 옮긴 일이 오른다


def test_wm150_a_name_that_is_in_both_places_is_left_where_it_is_and_said(pd, home):
    base, local = home
    world = World()
    (local / "rcm" / "config").mkdir(parents=True)
    (local / "rcm" / "config" / "worker.toml").write_text("both")
    out = go(pd, world, move_request(home))
    assert any("in both" in line for line in out.lines)
    assert (local / "rcm" / "config" / "worker.toml").read_text() == "both"
    assert (base / ".config" / "rcm" / "worker.toml").exists()


# ── sshd 와 키(WM115 · WM167 · WM178) ────────────────────────────────────────


def good_spec(**kw) -> elevated.AdminKeySpec:
    args = dict(
        action="set", public_key=KEY, fingerprint=sf.key_fingerprint(KEY),
        server="http://m:8787", user="me", pair_id=PAIR,
    )  # fmt: skip
    args.update(kw)
    return elevated.AdminKeySpec(**args)


def test_wm167_the_key_request_writes_one_line_and_the_record_in_one_step(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    world = World()
    world.keys.text = "ssh-rsa AAAAother keep me\n"
    out = go(pd, world, request(mode="key", admin_key=good_spec()))
    assert out.code == 0, out.lines
    assert world.keys.text.startswith("ssh-rsa AAAAother keep me\n")
    assert KEY in world.keys.text
    got = record(pd)["ssh"]["admin_key"]
    assert got["fingerprint"] == sf.key_fingerprint(KEY) and got["pair_id"] == PAIR
    assert set(got) == {"fingerprint", "pair_id", "inserted_at", "expires_at"}


def test_wm178_the_key_request_from_another_account_changes_nothing(pd, sec):
    seed(pd, sec, {"worker_sid": "S-1-5-21-1-2-3-9999"})
    world = World()
    out = go(pd, world, request(mode="key", admin_key=good_spec()))
    assert out.code == 1 and elevated.WORKER_ACCOUNT_LINE in out.lines
    assert world.keys.text is None and "ssh" not in record(pd)


def test_wm178_the_key_request_without_a_record_says_to_run_the_installer_first(pd):
    world = World()
    out = go(pd, world, request(mode="key", admin_key=good_spec()))
    assert out.code == 1 and elevated.NO_RECORD_LINE in out.lines
    assert world.keys.text is None


def test_wm167_a_key_request_that_the_person_declines_changes_nothing(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    world = World()
    world.keys.answer = False
    out = go(pd, world, request(mode="key", admin_key=good_spec()))
    assert out.code == 1 and world.keys.text is None
    assert "ssh" not in record(pd)


def test_wm115_the_sshd_step_records_installing_before_the_feature_is_installed(pd):
    world = World()
    out = go(pd, world, request(sshd=elevated.SshdSpec(user="me")))
    assert out.code == 0, out.lines
    assert record(pd)["ssh"]["sshd"] == {"state": "installed", "before": "absent"}
    assert "rcm.conf" in world.sshd.files


def test_wm115_a_failed_sshd_check_stops_the_key_from_being_written(pd):
    world = World()
    world.sshd.effective_map["passwordauthentication"] = "yes"
    req = request(sshd=elevated.SshdSpec(user="me"), admin_key=good_spec())
    out = go(pd, world, req)
    assert out.code == 1 and world.keys.text is None
    assert "rcm.conf" not in world.sshd.files  # 바이트 그대로 되돌렸다(WM164)


def test_wm34_the_key_is_fetched_after_sshd_is_up_and_written_in_the_same_step(pd):
    world = World()
    world.fetched = admin_key.Key(KEY, sf.key_fingerprint(KEY), "http://m:8787", "me", PAIR)
    req = request(
        sshd=elevated.SshdSpec(user="me"),
        admin_key=elevated.AdminKeySpec(action="fetch", config=r"C:\cfg\worker.toml"),
    )
    out = go(pd, world, req)
    assert out.code == 0, out.lines
    assert world.order == ["sshd", "fetch"]
    assert "service_restart" in world.sshd.calls and KEY in world.keys.text
    assert record(pd)["ssh"]["admin_key"]["fingerprint"] == sf.key_fingerprint(KEY)


def test_wm34_a_key_that_was_not_received_does_not_fail_the_install(pd):
    world = World()
    req = request(
        sshd=elevated.SshdSpec(user="me"),
        admin_key=elevated.AdminKeySpec(action="fetch", config=r"C:\cfg\worker.toml"),
    )
    out = go(pd, world, req)
    assert out.code == 0 and world.keys.text is None
    assert any("rcm setup --apply-ssh-key" in line for line in out.lines)


def test_wm157_the_installer_run_after_a_leave_takes_only_the_rcm_line_out(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    world = World()
    world.keys.text = "ssh-rsa AAAAother keep\n"
    go(pd, world, request(mode="key", admin_key=good_spec()))
    assert KEY in world.keys.text
    out = go(pd, world, request(mode="key", admin_key=elevated.AdminKeySpec(action="remove")))
    assert out.code == 0, out.lines
    assert world.keys.text == "ssh-rsa AAAAother keep\n"
    assert "admin_key" not in record(pd).get("ssh", {})


# ── 되돌리기가 방화벽보다 앞이다(WM173) ──────────────────────────────────────


def test_wm173_the_revert_runs_before_the_new_rules_are_made(pd, sec):
    names = ("rcm-tcp-8787", "rcm-mdns")
    seed(
        pd,
        sec,
        {
            "worker_sid": ME,
            "firewall": {"rules": [{"name": n, "state": "created"} for n in names]},
        },
    )
    world = World()
    world.rules = {n: expected_rule(n) for n in names}
    out = go(pd, world, request(revert=True, port=8787))
    kinds = [c[0] for c in world.calls if c[0] in ("firewall_remove", "firewall_new")]
    assert out.code == 0, out.lines
    assert kinds == ["firewall_remove", "firewall_remove", "firewall_new", "firewall_new"]
    assert set(world.rules) == set(names)  # 새로 만든 규칙이 남는다
    assert installed.shape_problem(record(pd)) is None


# ── -Uninstall(WM100 · WM137) ────────────────────────────────────────────────


def test_wm100_the_uninstall_request_removes_the_rcm_sshd_and_its_key_line_in_one_step(pd, sec):
    seed(pd, sec, {"worker_sid": ME, "ssh": {"sshd": {"state": "installed", "before": "absent"}}})
    world = World()
    world.keys.text = "ssh-rsa AAAAother keep\n"
    go(pd, world, request(mode="key", admin_key=good_spec()))
    world.sshd = SshdWorld(feature="present", config=b"Include rcm.conf\nPort 22\n")
    world.sshd.files["rcm.conf"] = win_sshd.CONF_TEXT.encode()
    req = request(
        mode="revert",
        sshd=elevated.SshdSpec(user="me", action="remove"),
        admin_key=elevated.AdminKeySpec(action="remove"),
    )
    assert elevated.problem(req) is None
    out = go(pd, world, req)
    assert out.code == 0, out.lines
    assert world.sshd.state == "absent" and "rcm.conf" not in world.sshd.files
    assert world.keys.text == "ssh-rsa AAAAother keep\n"
    got = record(pd)
    assert "sshd" not in got.get("ssh", {}) and "admin_key" not in got.get("ssh", {})


def test_wm100_the_uninstall_leaves_an_sshd_that_rcm_did_not_install(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    world = World()
    world.sshd = SshdWorld(feature="present", config=b"Port 22\n")
    req = request(mode="revert", sshd=elevated.SshdSpec(user="me", action="remove"))
    out = go(pd, world, req)
    assert out.code == 0, out.lines
    assert world.sshd.state == "present" and "remove_feature" not in world.sshd.calls


def test_wm100_a_revert_that_asks_to_install_an_sshd_is_still_refused():
    req = request(mode="revert", sshd=elevated.SshdSpec(user="me"))
    assert "revert asks for nothing else" in (elevated.problem(req) or "")


def test_wm167_a_key_request_that_cannot_fetch_the_key_fails_and_keeps_the_mark(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    world = World()
    world.fetched = None  # 메인이 키를 내주지 않는다
    spec = elevated.AdminKeySpec(action="fetch", config="C:\\cfg\\worker.toml")
    out = go(pd, world, request(mode="key", admin_key=spec))
    assert out.code == 1 and world.keys.text is None, out.lines
    assert any("key was not received" in line for line in out.lines)
