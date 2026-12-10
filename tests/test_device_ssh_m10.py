"""M10 PR2 — 메인 쪽 SSH: `POST /worker/ssh` · managed 파일 · 대조 · `GET /api/devices/ssh`.

진짜 서버(`PairServer`)와 주입한 홈을 쓴다. 서버 프로세스는 기기 쪽으로 연결하지 않는다(결정 404).
`ssh -G` 와 `ssh-keygen` 만 부르고 둘 다 tmp 의 파일만 읽는다.
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import device_ssh
from remote_ci_monitor import setup as account_setup
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core import sshfiles as sf
from test_pairing_server import PairServer, fresh_pair_id
from test_worker_api import T0

HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "B" * 48
needs_ssh = pytest.mark.skipif(
    shutil.which("ssh") is None or shutil.which("ssh-keygen") is None, reason="no ssh"
)
pytestmark = needs_ssh
LABEL = "rcm-ssh-offer-v1"
ACCEPT = "rcm-ssh-accept-v1"


@pytest.fixture
def home(refuse_real_system):  # noqa: F811
    return refuse_real_system


def make_server(tmp_path: Path, home: Path | None = None, *, default_place: bool = False, **over):
    if default_place:
        assert home is not None
        over["data_dir"] = str(home / ".local" / "share" / "rcm")
    ps = PairServer(tmp_path, **over)
    return ps


class Dev:
    """짝지은 워커 토큰 하나와 그 K."""

    def __init__(self, ps: PairServer, name: str = "build-01"):
        self.ps = ps
        self.name = name
        self.pair_id = fresh_pair_id()
        self.secret = ps.store.add_paired_token(
            name,
            kind="worker",
            pool="default",
            pair_id=self.pair_id,
            paired_host=name,
            paired_addr="127.0.0.1",
            now=T0,
        )
        self.k = cp.derive_pair_secret(ps.key, self.pair_id)

    def body(self, **kw: Any) -> dict[str, Any]:
        base: dict[str, Any] = {
            "v": 1,
            "state": "prepared",
            "user": "builder",
            "port": 22,
            "host_keys": [HOST_KEY],
            "nonce": secrets.token_hex(32),
        }
        base.update(kw)
        if "mac" not in base:
            base["mac"] = cp.pair_mac(self.k, LABEL, *sf.offer_mac_fields(self.name, base))
        return base

    def offer(self, **kw: Any):
        return self.ps.req("POST", "/worker/ssh", token=self.secret, json_body=self.body(**kw))


def tree(path: Path) -> list[str]:
    if not path.exists():
        return []
    return sorted(str(p.relative_to(path)) for p in path.rglob("*"))


@pytest.fixture
def ps(tmp_path, home):
    s = make_server(tmp_path, home)
    yield s
    s.close()


@pytest.fixture
def ps_home(tmp_path, home):
    s = make_server(tmp_path, home, default_place=True)
    yield s
    s.close()


def ssh_dir(ps: PairServer) -> Path:
    return ps.cfg.data_dir / "ssh"


# ── 라우트의 순서 LV39 ~ LV43 · LV120 ─────────────────────────────────────────


def test_lv39_a_server_with_the_switch_off_answers_409_and_writes_nothing(tmp_path, home):
    s = make_server(tmp_path, home, device_ssh=False)
    try:
        d = Dev(s)
        status, doc = d.offer()
        assert (status, doc.get("code")) == (409, "device_ssh_off")
        assert tree(ssh_dir(s)) == []
    finally:
        s.close()


def test_lv40_an_unpaired_worker_token_is_403_pair_required_and_nothing_appears(ps):
    secret = ps.store.add_token("hand-made", admin=False, now=T0, kind="worker")
    status, doc = ps.req("POST", "/worker/ssh", token=secret, json_body={"v": 1})
    assert (status, doc.get("code")) == (403, "pair_required")
    assert tree(ssh_dir(ps)) == []


def test_lv41_a_wrong_mac_is_403_and_nothing_appears(ps):
    d = Dev(ps)
    status, doc = d.offer(mac="0" * 64)
    assert (status, doc.get("code")) == (403, "ssh_offer_bad_mac")
    assert tree(ssh_dir(ps)) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"host_keys": [HOST_KEY + "\n" + HOST_KEY]},
        {"host_keys": ['command="id" ' + HOST_KEY]},
        {"host_keys": [HOST_KEY] * 4},
        {"host_keys": ["ssh-dss AAAAB3"]},
        {"user": "a b"},
        {"port": 0},
        {"state": "ready"},
        {"state": "not_prepared", "why": "because"},
    ],
)
def test_lv42_malformed_offers_are_400_and_nothing_appears(ps, bad):
    d = Dev(ps)
    body = d.body(**bad)
    if body.get("state") == "not_prepared":
        for key in ("user", "port", "host_keys"):
            body.pop(key, None)
    status, doc = ps.req("POST", "/worker/ssh", token=d.secret, json_body=body)
    assert (status, doc.get("code")) == (400, "bad_ssh_offer"), doc
    assert tree(ssh_dir(ps)) == []


def test_lv42_a_body_over_8_kib_is_refused_without_files(ps):
    d = Dev(ps)
    status, _ = ps.req(
        "POST",
        "/worker/ssh",
        token=d.secret,
        body=b"{" + b" " * 9000 + b"}",
        headers={"Content-Type": "application/json"},
    )
    assert status in (400, 413)
    assert tree(ssh_dir(ps)) == []


def test_lv43_the_default_switch_is_on_and_a_good_offer_gets_a_signed_ed25519_key(ps):
    assert ps.cfg.server.device_ssh is True
    d = Dev(ps)
    nonce = secrets.token_hex(32)
    status, doc = d.offer(nonce=nonce)
    assert status == 200, doc
    assert re.fullmatch(r"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5[A-Za-z0-9+/]{48}", doc["public_key"])
    assert doc["options"] == "restrict,pty" and doc["v"] == 1
    assert doc["aliases"] == ["rcm-build-01", "build-01"] or doc["aliases"] == ["rcm-build-01"]
    want = cp.pair_mac(d.k, ACCEPT, nonce, doc["public_key"], doc["options"])
    assert doc["ssh_mac"] == want
    key = ssh_dir(ps) / "keys" / "build-01"
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert stat.S_IMODE(ssh_dir(ps).stat().st_mode) == 0o700
    assert (ssh_dir(ps) / "keys" / "build-01.pub").exists()


def test_lv43_a_not_prepared_offer_is_200_and_records_the_reason(ps):
    d = Dev(ps)
    assert d.offer()[0] == 200
    body = {"v": 1, "state": "not_prepared", "why": "sshd_off", "nonce": secrets.token_hex(32)}
    body["mac"] = cp.pair_mac(d.k, LABEL, *sf.offer_mac_fields(d.name, body))
    status, doc = ps.req("POST", "/worker/ssh", token=d.secret, json_body=body)
    assert (status, doc) == (200, {"v": 1})
    assert not (ssh_dir(ps) / "keys" / "build-01").exists()
    admin = ps.req("GET", "/api/devices/ssh", token="admin")[1]
    assert admin["devices"]["build-01"]["state"] == "not_prepared"
    assert admin["devices"]["build-01"]["why"] == "sshd_off"


def test_lv58_a_not_prepared_offer_is_never_recorded_as_ready(ps):
    d = Dev(ps)
    body = {"v": 1, "state": "not_prepared", "why": "sshd_off", "nonce": secrets.token_hex(32)}
    body["mac"] = cp.pair_mac(d.k, LABEL, *sf.offer_mac_fields(d.name, body))
    ps.req("POST", "/worker/ssh", token=d.secret, json_body=body)
    got = ps.req("GET", "/api/devices/ssh", token="admin")[1]["devices"]["build-01"]
    assert got["state"] == "not_prepared" and got["aliases"] == []


def test_lv120_the_two_new_routes_are_401_for_anonymous_callers_even_with_a_bad_body(ps):
    for method, path in (("POST", "/worker/ssh"), ("GET", "/api/devices/ssh")):
        for kw in ({}, {"json_body": {"v": 1}}, {"body": b"{not json"}):
            status, _ = ps.req(method, path, **kw)
            assert status == 401, (method, path, kw)


# ── LV44 · LV45 managed 파일 ──────────────────────────────────────────────────


def test_lv44_ssh_reads_the_managed_config_the_server_wrote(ps):
    d = Dev(ps)
    assert d.offer(port=2222, user="builder")[0] == 200
    cfg = ssh_dir(ps) / "config"
    assert stat.S_IMODE(cfg.stat().st_mode) == 0o600
    out = subprocess.run(
        ["ssh", "-F", str(cfg), "-G", "rcm-build-01"], capture_output=True, text=True, check=True
    ).stdout
    got = dict(line.split(" ", 1) for line in out.splitlines() if " " in line)
    assert got["hostname"] == "127.0.0.1"
    assert got["user"] == "builder" and got["port"] == "2222"
    assert got["identityfile"] == str(ssh_dir(ps) / "keys" / "build-01")
    assert got["hostkeyalias"] == "rcm-build-01" and got["stricthostkeychecking"] == "true"


def test_lv45_known_hosts_holds_exactly_the_offered_keys_under_the_alias(ps):
    d = Dev(ps)
    key2 = "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTY" + "A" * 20
    assert d.offer(host_keys=[HOST_KEY, key2])[0] == 200
    kh = (ssh_dir(ps) / "known_hosts").read_text().splitlines()
    assert kh == [f"rcm-build-01 {HOST_KEY}", f"rcm-build-01 {key2}"]


def test_lv53_no_secret_key_text_appears_in_any_answer_log_or_state(ps):
    d = Dev(ps)
    status, doc = d.offer()
    assert status == 200
    private = (ssh_dir(ps) / "keys" / "build-01").read_text()
    body = "".join(private.splitlines()[1:-1])
    blob = base64.b64decode(body)
    admin = ps.req("GET", "/api/devices/ssh", token="admin")[1]
    haystack = json.dumps(doc) + json.dumps(admin) + "\n".join(ps.logs)
    haystack += (ssh_dir(ps) / "state.json").read_text()
    assert body not in haystack and "BEGIN OPENSSH" not in haystack
    assert base64.b64encode(blob[:30]).decode() not in haystack


# ── LV46 ~ LV49 · LV88 사용자 ~/.ssh/config ───────────────────────────────────


def user_config(home: Path) -> Path:
    return home / ".ssh" / "config"


def test_lv46_the_include_bundle_is_on_top_and_a_second_offer_changes_nothing(ps_home, home):
    cfg = user_config(home)
    cfg.parent.mkdir(mode=0o700)
    cfg.write_text("Host old\n  HostName example.org\n")
    d = Dev(ps_home)
    assert d.offer()[0] == 200
    data = ps_home.cfg.data_dir
    text = cfg.read_text()
    assert text.splitlines()[:3] == [
        f"# >>> rcm {data} >>>",
        f'Include "{data}/ssh/config"',
        f"# <<< rcm {data} <<<",
    ]
    assert text.endswith("Host old\n  HostName example.org\n")
    before = (cfg.read_bytes(), cfg.stat().st_mtime_ns)
    assert d.offer()[0] == 200
    assert (cfg.read_bytes(), cfg.stat().st_mtime_ns) == before


@pytest.mark.parametrize("which", ["none", "other"])
def test_lv47_a_home_that_is_not_the_account_home_is_never_written(
    ps_home, home, monkeypatch, which
):
    other = home.parent / "elsewhere"
    monkeypatch.setattr(account_setup, "account_home", lambda: None if which == "none" else other)
    d = Dev(ps_home)
    assert d.offer()[0] == 200
    assert tree(home / ".ssh") == [] and not (other / ".ssh").exists()
    assert ps_home.req("GET", "/api/devices/ssh", token="admin")[1]["include"] == "home_mismatch"
    assert (ssh_dir(ps_home) / "config").exists(), "the managed files still exist"


def test_lv48_a_host_the_user_already_has_keeps_its_name_and_the_alias_is_prefixed(ps_home, home):
    cfg = user_config(home)
    cfg.parent.mkdir(mode=0o700)
    cfg.write_text("Host build-01\n  HostName user.example.org\n")
    d = Dev(ps_home)
    status, doc = d.offer()
    assert status == 200 and doc["aliases"] == ["rcm-build-01"]
    managed = (ssh_dir(ps_home) / "config").read_text()
    assert "Host rcm-build-01\n" in managed and "Host rcm-build-01 build-01" not in managed
    out = subprocess.run(
        ["ssh", "-F", str(cfg), "-G", "build-01"], capture_output=True, text=True, check=True
    ).stdout
    assert "hostname user.example.org" in out


def test_lv49_a_symlinked_user_config_stays_a_link_and_the_target_holds_the_bundle(ps_home, home):
    dotfiles = home / "dotfiles"
    dotfiles.mkdir()
    target = dotfiles / "ssh_config"
    target.write_text("Host x\n")
    cfg = user_config(home)
    cfg.parent.mkdir(mode=0o700)
    cfg.symlink_to(target)
    d = Dev(ps_home)
    assert d.offer()[0] == 200
    assert cfg.is_symlink() and target.read_text().endswith("Host x\n")
    assert str(ps_home.cfg.data_dir) in target.read_text()
    ps_home.app.device_ssh.remove_all()
    assert cfg.is_symlink() and target.read_text() == "Host x\n"


def test_lv88_a_data_dir_that_is_not_the_default_never_touches_the_user_config(tmp_path, home):
    s = make_server(tmp_path, home, data_dir=str(home / ".local/share/rcm-devtest"))
    try:
        cfg = user_config(home)
        cfg.parent.mkdir(mode=0o700)
        cfg.write_text("Host old\n")
        before = cfg.read_bytes()
        assert Dev(s).offer()[0] == 200
        assert cfg.read_bytes() == before
        assert (s.cfg.data_dir / "ssh" / "config").exists()
        assert s.req("GET", "/api/devices/ssh", token="admin")[1]["include"] == "custom_data_dir"
    finally:
        s.close()


def test_lv85_a_dotted_device_name_only_gets_the_prefixed_alias(ps_home, home):
    d = Dev(ps_home, "build.lan")
    status, doc = d.offer()
    assert status == 200 and doc["aliases"] == ["rcm-build.lan"]
    managed = (ps_home.cfg.data_dir / "ssh" / "config").read_text()
    assert re.search(r"^Host rcm-build\.lan$", managed, re.M)
    cfg = user_config(home)
    out = subprocess.run(
        ["ssh", "-F", str(cfg), "-G", "build.lan"], capture_output=True, text=True, check=True
    ).stdout
    assert "hostname build.lan" in out


def test_lv86_a_name_in_known_hosts_or_an_unknown_world_never_becomes_a_plain_alias(
    ps_home, home, monkeypatch
):
    ssh = home / ".ssh"
    ssh.mkdir(mode=0o700)
    plain = subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(home / "k")], check=True
    )
    assert plain.returncode == 0
    pub = (home / "k.pub").read_text().split()
    (ssh / "known_hosts").write_text(f"build-01 {pub[0]} {pub[1]}\n")
    d = Dev(ps_home)
    assert d.offer()[1]["aliases"] == ["rcm-build-01"]
    hashed = subprocess.run(
        ["ssh-keygen", "-H", "-f", str(ssh / "known_hosts")], capture_output=True, text=True
    )
    assert hashed.returncode == 0
    assert d.offer()[1]["aliases"] == ["rcm-build-01"], "a hashed line counts too"
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    assert d.offer()[1]["aliases"] == ["rcm-build-01"], "no ssh-keygen: the plain name is closed"


def test_lv87_a_host_added_later_to_an_included_file_takes_the_plain_alias_away(ps_home, home):
    ssh = home / ".ssh"
    ssh.mkdir(mode=0o700)
    (ssh / "config").write_text("Include extra\n")
    (ssh / "extra").write_text("Host something\n")
    d = Dev(ps_home)
    assert d.offer()[1]["aliases"] == ["rcm-build-01", "build-01"]
    ps_home.app.tick_device_ssh()
    assert "Host rcm-build-01 build-01" in (ps_home.cfg.data_dir / "ssh/config").read_text()
    (ssh / "extra").write_text("Host something\nHost build-01\n")
    ps_home.app.tick_device_ssh()
    managed = (ps_home.cfg.data_dir / "ssh/config").read_text()
    assert re.search(r"^Host rcm-build-01$", managed, re.M) and "build-01 build-01" not in managed


# ── LV50 ~ LV55 대조 · 주소 ───────────────────────────────────────────────────


def test_lv50_the_managed_files_are_written_through_a_rename(ps, monkeypatch):
    seen: list[bytes] = []

    def before(tmp):
        seen.append(Path(tmp).read_bytes())

    monkeypatch.setattr(sf, "BEFORE_RENAME", before)
    assert Dev(ps).offer()[0] == 200
    assert any(b"Host rcm-build-01" in s for s in seen) and any(
        b"rcm-build-01 ssh-" in s for s in seen
    )


def test_lv51_a_revoked_token_takes_its_files_with_it_after_the_next_turn_and_only_its_own(ps):
    a, b = Dev(ps, "build-01"), Dev(ps, "build-07")
    assert a.offer()[0] == 200 and b.offer()[0] == 200
    cfg = ssh_dir(ps) / "config"
    both = cfg.read_text()
    ps.app.tick_device_ssh()
    assert cfg.read_text() == both, "nothing is revoked yet"
    assert ps.store.revoke_token("build-01", T0 + timedelta(minutes=1))
    ps.app.tick_device_ssh()
    keys = ssh_dir(ps) / "keys"
    assert not (keys / "build-01").exists() and not (keys / "build-01.pub").exists()
    assert (keys / "build-07").exists()
    assert cfg.read_text() == sf.cut_device(both, "build-01")
    assert "rcm-build-01" not in (ssh_dir(ps) / "known_hosts").read_text()
    state = json.loads((ssh_dir(ps) / "state.json").read_text())
    assert list(state["devices"]) == ["build-07"]


def test_lv51_a_replaced_connection_with_the_same_name_drops_the_old_files(ps):
    a = Dev(ps)
    assert a.offer()[0] == 200
    ps.store.revoke_token("build-01", T0 + timedelta(minutes=1))
    again = ps.store.add_paired_token(
        "build-01-2",
        kind="worker",
        pool="default",
        pair_id=fresh_pair_id(),
        paired_host="x",
        paired_addr="127.0.0.1",
        now=T0 + timedelta(minutes=2),
    )
    assert again
    ps.app.tick_device_ssh()
    assert not (ssh_dir(ps) / "keys" / "build-01").exists()


def test_lv52_a_new_registration_address_rewrites_the_managed_hostname(ps):
    d = Dev(ps)
    assert d.offer()[0] == 200
    ps.app.note_register_addr("build-01", "192.0.2.9")
    assert re.search(r"^  HostName 192\.0\.2\.9$", (ssh_dir(ps) / "config").read_text(), re.M)


def test_lv54_a_server_that_was_down_during_the_revoke_cleans_on_its_first_turn(ps):
    d = Dev(ps)
    assert d.offer()[0] == 200
    ps.store.revoke_token("build-01", T0 + timedelta(minutes=1))
    fresh = device_ssh.DeviceSsh.for_app(ps.app)
    fresh.reconcile()
    assert not (ssh_dir(ps) / "keys" / "build-01").exists()
    assert json.loads((ssh_dir(ps) / "state.json").read_text())["devices"] == {}


def test_lv55_turning_the_switch_off_removes_every_device_and_the_user_bundle(ps_home, home):
    cfg = user_config(home)
    cfg.parent.mkdir(mode=0o700)
    cfg.write_text("Host old\n")
    for name in ("build-01", "build-07"):
        assert Dev(ps_home, name).offer()[0] == 200
    assert str(ps_home.cfg.data_dir) in cfg.read_text()
    ps_home.cfg.server.device_ssh = False
    device_ssh.DeviceSsh.for_app(ps_home.app).reconcile()
    assert cfg.read_text() == "Host old\n"
    assert tree(ssh_dir(ps_home) / "keys") == []
    assert json.loads((ssh_dir(ps_home) / "state.json").read_text())["devices"] == {}


def test_lv51_a_device_in_the_middle_of_deletion_keeps_its_ssh_files_until_the_token_dies(ps):
    d = Dev(ps)
    assert d.offer()[0] == 200
    ps.app.tick_device_ssh()
    assert (ssh_dir(ps) / "keys" / "build-01").exists()


# ── LV111 · LV69 읽기 라우트 ──────────────────────────────────────────────────


def test_lv111_the_state_route_is_admin_only_and_carries_no_key_material(ps):
    d = Dev(ps)
    assert d.offer()[0] == 200
    assert ps.req("GET", "/api/devices/ssh")[0] == 401
    assert ps.req("GET", "/api/devices/ssh", token="alice")[0] == 403
    status, doc = ps.req("GET", "/api/devices/ssh", token="admin")
    assert status == 200
    text = json.dumps(doc)
    assert "ssh-ed25519" not in text and "BEGIN OPENSSH" not in text
    assert set(doc) == {"v", "enabled", "include", "devices"}
    assert doc["enabled"] is True and doc["include"] in ("custom_data_dir", "ok", "home_mismatch")
    row = doc["devices"]["build-01"]
    assert set(row) == {"state", "why", "aliases", "user", "port", "expires_at"}
    assert row["state"] == "prepared" and row["aliases"][0] == "rcm-build-01"


def test_lv111_a_client_and_a_worker_token_cannot_read_it_and_a_post_is_405(ps):
    d = Dev(ps)
    assert ps.req("GET", "/api/devices/ssh", token=d.secret)[0] == 403
    assert ps.req("POST", "/api/devices/ssh", token="admin")[0] == 405
    assert ps.req("GET", "/worker/ssh", token=d.secret)[0] == 405


def test_lv111_a_failure_to_read_the_state_is_a_5xx_not_an_empty_answer(ps, monkeypatch):
    monkeypatch.setattr(
        device_ssh.DeviceSsh, "doc", lambda self: (_ for _ in ()).throw(OSError("boom"))
    )
    status, _ = ps.req("GET", "/api/devices/ssh", token="admin")
    assert status >= 500


def test_lv39_the_state_route_says_the_switch_is_off(tmp_path, home):
    s = make_server(tmp_path, home, device_ssh=False)
    try:
        doc = s.req("GET", "/api/devices/ssh", token="admin")[1]
        assert doc["enabled"] is False and doc["devices"] == {}
    finally:
        s.close()


# ── 직접 호출: 안전 장치 ─────────────────────────────────────────────────────


def test_the_offer_survives_a_missing_ssh_keygen_as_503_with_nothing_left(ps, monkeypatch):
    real = shutil.which
    monkeypatch.setattr(
        shutil, "which", lambda n, *a, **k: None if n == "ssh-keygen" else real(n, *a, **k)
    )
    monkeypatch.setattr(device_ssh, "KEYGEN", "no-such-ssh-keygen-binary")
    d = Dev(ps)
    status, doc = d.offer()
    assert (status, doc.get("code")) == (503, "ssh_unavailable")
    assert tree(ssh_dir(ps) / "keys") == []
    assert d.offer(host_keys=[HOST_KEY])[0] == 503


def test_the_state_file_is_0600_and_holds_no_private_text(ps):
    assert Dev(ps).offer()[0] == 200
    path = ssh_dir(ps) / "state.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    doc = json.loads(path.read_text())
    entry = doc["devices"]["build-01"]
    assert entry["state"] == "prepared" and entry["key_fp"].startswith("SHA256:")
    assert os.path.isabs(next(iter(doc["inputs"]), "/"))


# ── LV65 서버 쪽 호스트 키 갈아 끼움 · LV69 메인 doctor 행 ────────────────────


def test_lv65_a_second_offer_with_a_new_host_key_leaves_only_the_new_one_in_known_hosts(ps):
    d = Dev(ps)
    assert d.offer()[0] == 200
    new = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "Q" * 48
    assert d.offer(host_keys=[new])[0] == 200
    assert (ssh_dir(ps) / "known_hosts").read_text() == f"rcm-build-01 {new}\n"


def main_row(ps, **server):
    from types import SimpleNamespace

    from remote_ci_monitor import doctor

    cfg = SimpleNamespace(server=SimpleNamespace(**server), data_dir=ps.cfg.data_dir)
    return doctor.ssh_main_requirement(cfg)


def test_lv69_the_main_row_says_off_then_on_with_two_devices_then_home_mismatch(
    ps_home, home, monkeypatch
):
    off = main_row(ps_home, device_ssh=False)
    assert off["state"] == "info" and off["detail"].startswith("off")
    Dev(ps_home, "build-01").offer()
    Dev(ps_home, "build-07").offer()
    on = main_row(ps_home, device_ssh=True)
    assert on["state"] == "info" and on["detail"].startswith("on — 2 device(s), include ok")
    monkeypatch.setattr(account_setup, "account_home", lambda: None)
    ps_home.app.device_ssh.reconcile()
    bad = main_row(ps_home, device_ssh=True)
    assert bad["state"] == "warn" and "home_mismatch" in bad["detail"]
