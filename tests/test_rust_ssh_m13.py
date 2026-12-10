"""M13 PR4 — SSH 제안의 Python 쪽(RP138 와 L1).

도우미 `ssh` 의 Rust 연결은 이 파일에 이어서 더한다. 여기 시험은 같은 프로세스에서 부르고
시계는 주입한다(진짜 sleep 없음).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import socket
import sys
import threading
from datetime import timedelta
from pathlib import Path

import pytest

import rust_tool
from m10_system_guard import refuse_real_system  # noqa: F401  (픽스처)
from remote_ci_monitor import worker_helper, worker_launch
from remote_ci_monitor.client import ClientError
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core import sshfiles as sf
from test_e2e_pair_move_rust_m13 import seen, serve
from test_e2e_pair_rust_m13 import stop, wait_until
from test_pairing_client import jbody
from test_rust_leave_m13 import _config, _launch, binary, box  # noqa: F401  (픽스처)
from test_ssh_offer_m10 import OTHER, PUB, home, sub  # noqa: F401  (픽스처)

SSH_TOKEN = "tok-ssh"


def test_rp138_a_code_less_404_is_not_asked_again_within_an_hour(sub):  # noqa: F811
    # RP138 — 옛 메인의 코드 없는 404 는 not_prepared 와 같은 1시간 간격이다
    def old_coordinator(body):
        raise ClientError(404, "not found", {})

    sub.respond = old_coordinator
    sub.offer.prepare()
    assert len(sub.posts) == 1
    sub.clock.t += timedelta(minutes=59)
    sub.offer.periodic()
    assert len(sub.posts) == 1, "no second request before the hour"
    sub.clock.t += timedelta(minutes=2)
    sub.offer.periodic()
    assert len(sub.posts) == 2


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp132_rp209_the_ssh_helper_starts_once_and_last_ok_counts_only_heartbeats(request):
    # RP132 · RP209 — worker.rs 의 시험을 감싼다
    passed, output = rust_tool.cargo_test("worker::tests::rp132_", request)
    assert passed >= 2, output[-3000:]
    passed, output = rust_tool.cargo_test("worker::tests::rp209_", request)
    assert passed >= 1, output[-3000:]


def test_l1_the_two_ssh_keys_belong_to_the_front_end_not_to_the_refusal():
    # L1 — PR4: FRONT_KEYS 는 다섯, RUST_REFUSED_KEYS 는 비었다
    assert {"ssh_port", "ssh_authorized_keys"} <= set(worker_launch.FRONT_KEYS)
    assert len(worker_launch.FRONT_KEYS) == 5
    assert not worker_launch.RUST_REFUSED_KEYS


# ── 도우미 `ssh`(RP134 ~ RP137) — 같은 프로세스에서 부른다 ──────────────────────────────────────


def _ssh_helper(sub, *, last_ok_age: int = 3, name: str | None = None):  # noqa: F811
    """도우미 `ssh` 를 한 번 돌린다 — 설정 · 시작 메시지는 진짜, 서버 · sshd · 시계는 대역이다."""
    path = Path(sub.home) / "worker.toml"
    path.write_text(
        f'server = "http://127.0.0.1:9"\ntoken = "{SSH_TOKEN}"\n'
        f'pair_secret = "{cp.format_pair_secret(sub.pair_id, sub.k)}"\n'
        f'implementation = "rust"\ndata_dir = "{sub.data}"\nname = "build-01"\n',
        encoding="utf-8",
    )
    path.chmod(0o600)
    start = {
        "v": 1,
        "kind": "ssh",
        "session_id": "1" * 32,
        "server": "http://127.0.0.1:9",
        "token_sha256": hashlib.sha256(SSH_TOKEN.encode()).hexdigest(),
        "last_ok": int(sub.clock.t.timestamp()) - last_ok_age,
        "reason": None,
    }
    if name is not None:
        start["name"] = name
    out: list[dict] = []
    worker_helper.run_helper(
        "ssh",
        start,
        ["worker", "--config", str(path)],
        out.append,
        ssh_env=sub.env,
        ssh_post=sub._post,
    )
    return out


def test_rp134_a_wrong_ssh_mac_leaves_authorized_keys_as_it_was(sub):  # noqa: F811
    # RP134 — 메인의 `ssh_mac` 이 틀리면 키 파일의 바이트가 그대로다
    sub.put_ak(OTHER)
    before = sub.ak_bytes()
    sub.respond = lambda body: {**sub.good(body), "ssh_mac": "0" * 64}
    out = _ssh_helper(sub)
    assert out and out[-1]["type"] == "done", out
    assert sub.ak_bytes() == before


def test_rp135_signed_options_that_are_not_ours_are_not_written(sub):  # noqa: F811
    # RP135 — `ssh_mac` 은 맞고 `options` 가 `restrict,pty,command="x"` 다
    sub.put_ak(OTHER)
    before = sub.ak_bytes()
    sub.respond = lambda body: sub.good(body, options='restrict,pty,command="x"')
    out = _ssh_helper(sub)
    assert out and out[-1]["type"] == "done", out
    assert sub.ak_bytes() == before


def _prepared_near_expiry(sub):  # noqa: F811
    sub.put_ak(OTHER)
    sub.offer.prepare()
    assert sub.state()["state"] == "prepared"
    sub.clock.t += timedelta(days=2)  # 남은 기한 5일 — 6일보다 짧다
    return sub.ak_bytes()


def _without_expiry(data: bytes) -> str:
    return re.sub(r'expiry-time="[0-9]+Z"', "", data.decode())


def test_rp136_a_recent_heartbeat_lets_the_helper_extend_only_the_expiry(sub):  # noqa: F811
    # RP136 — 마지막 연락이 2H 안이면 줄의 `expiry-time` 만 지금 + 7일로 바뀐다
    before = _prepared_near_expiry(sub)
    out = _ssh_helper(sub, last_ok_age=3)
    assert out and out[-1]["type"] == "done" and out[-1]["ok"], out
    after = sub.ak_bytes()
    assert after != before
    assert _without_expiry(after) == _without_expiry(before)
    want = (sub.clock.t + timedelta(days=7)).strftime("%Y%m%d%H%M%SZ")
    assert f'expiry-time="{want}"' in after.decode()


def test_pr4_the_offer_is_signed_with_the_name_the_parent_registered_under(sub):  # noqa: F811
    # M13 PR4 — 메인이 매기는 이름은 설정의 이름과 다를 수 있다. 서명은 부모가 등록한 이름으로 한다
    # (골든의 POST /worker/ssh 가 ssh_offer_bad_mac 403 으로 갈렸던 자리)
    sub.respond = lambda body: sub.good(body)
    _ssh_helper(sub, name="assigned-07")
    assert sub.posts, "an offer was sent"
    body = sub.posts[0]
    want = cp.pair_mac(sub.k, cp.LABEL_SSH_OFFER, *sf.offer_mac_fields("assigned-07", body))
    assert body["mac"] == want


def test_rp137_an_old_last_contact_keeps_the_bytes(sub):  # noqa: F811
    # RP137 — 마지막 연락이 2H 보다 오래됐으면 키 파일이 그대로다
    before = _prepared_near_expiry(sub)
    out = _ssh_helper(sub, last_ok_age=3 * 3600)
    assert out and out[-1]["type"] == "done", out
    assert sub.ak_bytes() == before


# ── 진짜 Rust 워커 + 진짜 도우미 `ssh`(RP133 · RP139) ────────────────────────────────────────────
# 서버 · sshd · 호스트 키 폴더 · `ssh` 는 대역이고 홈은 주입한 것이다. 도우미는 발사기로 뜬다:
# 호스트 키 폴더(`ssh_offer.HOST_KEY_DIR`)만 이 시험의 폴더로 바꾸고 나머지는 같은
# `worker_helper.main` 이다. 설정에 `ssh_port` 와 `ssh_authorized_keys` 를 적어 `sshd -G` 와
# 계정 홈을 보지 않게 한다


class SshdDouble:
    """루프백에서 `SSH-2.0-` 배너만 내는 서버 — 도우미의 배너 확인(2초)이 본다."""

    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with contextlib.suppress(OSError):
                conn.sendall(b"SSH-2.0-double\r\n")
                conn.close()

    def close(self) -> None:
        self.sock.close()


HELPER_LAUNCHER = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from pathlib import Path\n"
    "from remote_ci_monitor import ssh_offer, worker_helper\n"
    "ssh_offer.HOST_KEY_DIR = Path({keys!r})\n"
    "code = worker_helper.main()\n"
    "open({done!r}, 'a').write('done\\n')\n"
    "raise SystemExit(code)\n"
)


def _ssh_rig(tmp_path, coord, rec):
    """sshd 대역 · 호스트 키 · 가짜 `ssh` · 키 파일(다른 줄 하나가 이미 있다)과 그것을 쓰는 설정."""
    sshd = SshdDouble()
    keys = tmp_path / "hostkeys"
    keys.mkdir(exist_ok=True)
    (keys / "ssh_host_ed25519_key.pub").write_text(
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5" + "H" * 48 + " host\n", encoding="utf-8"
    )
    fake = tmp_path / "fakebin"
    fake.mkdir(exist_ok=True)
    (fake / "ssh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (fake / "ssh").chmod(0o755)
    ak = tmp_path / "authorized_keys"
    ak.write_text(OTHER, encoding="utf-8")
    ak.chmod(0o600)
    done = tmp_path / "helper.done"
    launcher = HELPER_LAUNCHER.format(keys=str(keys), done=str(done))
    helper = [sys.executable, "-P", "-c", launcher, worker_helper.package_folder()]
    config = _config(
        tmp_path,
        coord,
        rec.url,
        extra=f'ssh_port = {sshd.port}\nssh_authorized_keys = "{ak}"\n',
    )

    def accept(r, s):
        body = json.loads(s.body)
        options = "restrict,pty"
        mac = cp.pair_mac(coord.k, "rcm-ssh-accept-v1", body["nonce"], PUB, options)
        return jbody(
            200,
            {"v": 1, "public_key": PUB, "options": options, "aliases": ["rcm-w1"], "ssh_mac": mac},
        )

    rec.routes[("POST", "/worker/ssh")] = accept
    return sshd, ak, done, helper, config, fake


def _managed(ak: Path) -> list[str]:
    return [ln for ln in ak.read_text(encoding="utf-8").splitlines() if "rcm-managed" in ln]


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp133_rp139_a_registered_rust_worker_prepares_ssh_once_and_a_restart_asks_nothing(
    binary,  # noqa: F811
    tmp_path,
    box,  # noqa: F811
):
    # RP133 — 짝지은 Rust 워커가 등록하면 키 파일에 `rcm-managed pair:<pair_id>` 줄이 하나 생기고
    #         나머지 바이트는 그대로다
    # RP139 — 같은 data_dir 로 다시 뜬 Rust 워커는 `POST /worker/ssh` 를 보내지 않는다. 준비는 이미
    #         끝났고 준비한 쪽이 Python 이든 Rust 든 같은 `ssh/state.json` 이다
    coord, rec = box
    serve(rec, coord)
    sshd, ak, done, helper, config, fake = _ssh_rig(tmp_path, coord, rec)
    posts = lambda: len(seen(rec, "POST", "/worker/ssh"))  # noqa: E731
    try:
        proc = _launch(
            binary, tmp_path, coord, rec.url, config=config, helper=helper, path_front=fake
        )
        try:
            wait_until(lambda: done.exists() and _managed(ak), "the key line", timeout=90)
        finally:
            stop(proc)
        managed = _managed(ak)
        assert len(managed) == 1 and f"pair:{coord.pair_id}" in managed[0], managed
        rest = "".join(
            ln
            for ln in ak.read_text(encoding="utf-8").splitlines(keepends=True)
            if "rcm-managed" not in ln
        )
        assert rest == OTHER
        first = posts()
        assert first >= 1
        runs = done.read_text().count("done")
        # 같은 data_dir 로 다시 — 도우미는 다시 돌지만 아무것도 묻지 않는다
        proc = _launch(
            binary, tmp_path, coord, rec.url, config=config, helper=helper, path_front=fake
        )
        try:
            wait_until(
                lambda: done.read_text().count("done") > runs, "the second helper", timeout=90
            )
        finally:
            stop(proc)
        assert posts() == first, "a restart sent POST /worker/ssh again"
    finally:
        sshd.close()
