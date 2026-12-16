"""메인 쪽 SSH 준비(M10 §4.8 ~ §4.10 · §4.12, 결정 617 ~ 622).

짝지은 서브가 `POST /worker/ssh` 로 제안을 보내면 메인은 그 기기용 ed25519 키 한 쌍을 만들어
공개키를 돌려주고, 기기마다 managed `config` · `known_hosts` · `state.json` 을 `<data_dir>/ssh/` 에
쓴다. 메인 계정의 `~/.ssh/config` 에는 rcm 표식이 붙은 `Include` 묶음 하나만 더하고 뺀다. 그것도
`data_dir` 가 기본 자리일 때만이다(결정 622). 서버 프로세스는 기기 쪽으로 연결하지 않고(결정 404)
외부 프로그램은 `ssh-keygen` 뿐이다.

janitor 가 5초마다 `reconcile` 로 대조한다: 같은 이름 · 같은 `connected_at` · 폐기되지 않은 짝지은
토큰이 없는 기기는 키 · config 묶음 · known_hosts 줄 · state 항목을 지운다. 이 한 가지가 M5z 의
마무리, `rcm token revoke`, 교체 연결, 재시작 중의 폐기, 화면 끊기를 모두 덮는다.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from remote_ci_monitor import fsops, paths, winapi
from remote_ci_monitor import setup as account_setup
from remote_ci_monitor.core import devices as core_devices
from remote_ci_monitor.core import pairing as pair_core
from remote_ci_monitor.core import sshfiles as sf

LABEL_OFFER = pair_core.LABEL_SSH_OFFER
LABEL_ACCEPT = pair_core.LABEL_SSH_ACCEPT
#: 키를 만드는 프로그램 — 시험이 없는 이름으로 바꿔 「없음」을 흉내 낸다
KEYGEN = "ssh-keygen"
KEYGEN_TIMEOUT = 10.0
MAX_BODY = 8 * 1024
INCLUDE_STATES = ("ok", "home_mismatch", "custom_data_dir", "unsafe_ssh_path")


class SshOfferError(Exception):
    """제안을 받지 않는 이유 — 라우트가 `status` · `code` 로 답한다."""

    def __init__(self, status: int, message: str, code: str):
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def _utf8_surrogate(data: bytes) -> str:
    return data.decode("utf-8", errors="surrogateescape")


def _bytes(text: str) -> bytes:
    return text.encode("utf-8", errors="surrogateescape")


def _addr(raw: str | None) -> str:
    """출발 주소를 `HostName` 에 쓸 글로 — 범위 표시(`%eth0`)와 IPv4 매핑을 걷는다."""
    text = (raw or "").split("%", 1)[0].strip()
    if text.lower().startswith("::ffff:") and "." in text:
        text = text[7:]
    return text


def run_keygen(path: Path) -> None:
    """`ssh-keygen -q -t ed25519 -N "" -C "" -f <path>` — 없거나 실패하면 `OSError`."""
    exe = shutil.which(KEYGEN) or KEYGEN
    done = subprocess.run(
        [exe, "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(path)],
        capture_output=True,
        timeout=KEYGEN_TIMEOUT,
        check=False,
    )
    if done.returncode != 0:
        raise OSError(f"ssh-keygen exited {done.returncode}")


def known_hosts_has(name: str, path: Path) -> bool:
    """`ssh-keygen -F <이름> -f <known_hosts>` — 0 있음, 1 없음. 그 밖 · 도구 없음은 「있음」(닫힌
    쪽, F12b). known_hosts 가 없으면 부르지 않고 없다."""
    if not path.exists():
        return False
    exe = shutil.which("ssh-keygen")
    if exe is None:
        return True
    try:
        done = subprocess.run(
            [exe, "-F", name, "-f", str(path)],
            capture_output=True,
            timeout=KEYGEN_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return True
    return done.returncode != 1


class DeviceSsh:
    """메인의 SSH 준비 한 벌. 상태는 늘 `state.json` 에서 읽는다 — 프로세스가 둘이어도(재시작 ·
    시험) 같은 파일을 본다."""

    def __init__(
        self,
        *,
        data_dir: Callable[[], Path],
        enabled: Callable[[], bool],
        pair_key: Callable[[], bytes],
        tokens: Callable[[], list[Any]],
        now: Callable[[], datetime],
        log: Callable[[str], None],
    ):
        self._data_dir = data_dir
        self._enabled = enabled
        self._pair_key = pair_key
        self._tokens = tokens
        self._now = now
        self._log = log
        self._lock = threading.Lock()

    @classmethod
    def for_app(cls, app: Any) -> DeviceSsh:
        return cls(
            data_dir=lambda: app.config.data_dir,
            enabled=lambda: bool(getattr(app.config.server, "device_ssh", True)),
            pair_key=lambda: app.pair_key,
            tokens=app.store.list_tokens,
            now=app.now_fn,
            log=lambda msg: app.log(msg),
        )

    # ── 경로 ───────────────────────────────────────────────────────────────

    @property
    def root(self) -> Path:
        return self._data_dir() / "ssh"

    def _state_path(self) -> Path:
        return self.root / "state.json"

    def _load(self) -> dict[str, Any]:
        try:
            doc = json.loads(self._state_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
        if not isinstance(doc, dict) or doc.get("v") != 1:
            doc = {}
        doc.setdefault("v", 1)
        if not isinstance(doc.get("devices"), dict):
            doc["devices"] = {}
        doc.setdefault("include", "ok")
        if not isinstance(doc.get("inputs"), dict):
            doc["inputs"] = {}
        return doc

    def _save(self, doc: dict[str, Any]) -> None:
        sf.make_folder(self.root)
        with contextlib.suppress(OSError):
            os.chmod(self.root, 0o700)
        data = json.dumps(doc, indent=1, sort_keys=True).encode()
        try:
            if self._state_path().read_bytes() == data:
                return  # 5초마다 같은 글을 다시 쓰지 않는다
        except OSError:
            pass
        sf.atomic_write(self._state_path(), data, mode=0o600)

    # ── 사용자 홈 규칙(결정 622) ───────────────────────────────────────────

    def _place(self) -> tuple[str, Path | None]:
        """`(include 상태, 사용자 ~/.ssh 폴더)` — 폴더는 `ok` 일 때만 있다."""
        home = account_setup.account_home()
        if home is None or Path(os.path.realpath(home)) != Path(os.path.realpath(Path.home())):
            return "home_mismatch", None
        data = self._data_dir()
        if account_setup.real_path(data) != account_setup.real_path(
            paths.server_data_dir(home=home)
        ):
            return "custom_data_dir", None
        ssh = home / ".ssh"
        if not sf.path_safe(str(data)) or not sf.path_safe(str(ssh)):
            return "unsafe_ssh_path", None
        return "ok", ssh

    # ── 제안 ───────────────────────────────────────────────────────────────

    def offer(self, token: Any, body: Any, addr: str | None) -> dict[str, Any]:
        """`POST /worker/ssh` — 순서: 스위치 · 짝지음 · 꼴 · MAC · 파일(§4.8)."""
        if not self._enabled():
            raise SshOfferError(409, "device ssh is off on this server", "device_ssh_off")
        pair_id = getattr(token, "pair_id", None)
        if not pair_id:
            raise SshOfferError(403, "only a paired worker can offer ssh", "pair_required")
        if isinstance(body, dict):
            body = {k: v for k, v in body.items() if k != "worker_session_id"}
        problem = sf.check_offer(body)
        if problem is not None:
            raise SshOfferError(400, problem, "bad_ssh_offer")
        k = pair_core.derive_pair_secret(self._pair_key(), pair_id)
        want = pair_core.pair_mac(k, LABEL_OFFER, *sf.offer_mac_fields(token.name, body))
        if not pair_core.same_mac(body["mac"], want):
            raise SshOfferError(403, "the offer's mac is wrong", "ssh_offer_bad_mac")
        with self._lock:
            if body["state"] == "not_prepared":
                self._not_prepared(token, body["why"])
                return {"v": 1}
            return self._prepared(token, body, k, _addr(addr))

    def _entry_base(self, token: Any) -> dict[str, Any]:
        return {
            "connected_at": core_devices.connected_at_text(token.created_at),
            "at": self._now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def _not_prepared(self, token: Any, why: str) -> None:
        doc = self._load()
        self._drop_files(token.name)
        doc["devices"][token.name] = {
            **self._entry_base(token),
            "state": "not_prepared",
            "why": why,
            "aliases": [],
        }
        self._publish(doc)

    def _prepared(self, token: Any, body: dict[str, Any], k: bytes, addr: str) -> dict[str, Any]:
        keys = self.root / "keys"
        try:
            sf.make_folder(keys)
            with contextlib.suppress(OSError):
                os.chmod(self.root, 0o700)
                os.chmod(keys, 0o700)
            public = self._make_key(token.name)
        except (OSError, subprocess.SubprocessError) as e:
            self._log(f"ssh: could not make a key for {token.name} ({type(e).__name__})")
            raise SshOfferError(503, "ssh keys are unavailable", "ssh_unavailable") from e
        doc = self._load()
        blob = base64.b64decode(public.split()[1])
        doc["devices"][token.name] = {
            **self._entry_base(token),
            "state": "prepared",
            "why": None,
            "user": body["user"],
            "port": body["port"],
            "addr": addr,
            "host_keys": list(body["host_keys"]),
            "key_fp": "SHA256:"
            + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("="),
            "aliases": [],
        }
        self._publish(doc)
        entry = doc["devices"][token.name]  # `_publish` 가 별칭과 `alias_taken` 을 채웠다
        options = sf.OPTIONS
        mac = pair_core.pair_mac(k, LABEL_ACCEPT, body["nonce"], public, options)
        return {
            "v": 1,
            "public_key": public,
            "options": options,
            "aliases": list(entry["aliases"]),
            "ssh_mac": mac,
        }

    def _make_key(self, name: str) -> str:
        """새 키 쌍을 임시 이름으로 만들고 이름을 바꿔 둔다. 이미 있으면 갈아 끼운다. 공개키 글을
        돌려준다(주석 없는 두 칸)."""
        keys = self.root / "keys"
        tmp = keys / f".{name}.rcm-new"
        for stale in (tmp, Path(f"{tmp}.pub")):
            with contextlib.suppress(OSError):
                fsops.unlink(stale)
        try:
            run_keygen(tmp)
            pub = Path(f"{tmp}.pub").read_text(encoding="utf-8").split()
            public = f"{pub[0]} {pub[1]}"
            if not sf.public_key_ok(public):
                raise OSError("ssh-keygen made a key of an unexpected shape")
            if winapi.IS_WINDOWS:
                # 모드 비트가 뜻이 없다 — 만든 키를 읽어 나 · SYSTEM · Administrators 만 여는 파일로
                # 다시 쓴다(M17 §4.4). 공개 키도 같은 접근 목록이어도 sshd · ssh 는 읽는다
                sf.atomic_write(keys / name, tmp.read_bytes())
                sf.atomic_write(keys / f"{name}.pub", Path(f"{tmp}.pub").read_bytes())
            else:
                os.chmod(tmp, 0o600)
                os.chmod(f"{tmp}.pub", 0o644)
                fsops.replace(tmp, keys / name)
                fsops.replace(f"{tmp}.pub", keys / f"{name}.pub")
        finally:
            for left in (tmp, Path(f"{tmp}.pub")):
                with contextlib.suppress(OSError):
                    fsops.unlink(left)
        return public

    def _drop_files(self, name: str) -> None:
        keys = self.root / "keys"
        for path in (keys / name, keys / f"{name}.pub"):
            with contextlib.suppress(OSError):
                fsops.unlink(path)

    # ── 파일 맞추기 ────────────────────────────────────────────────────────

    def _entries(self, doc: dict[str, Any]) -> list[sf.Entry]:
        out = []
        for name, d in sorted(doc["devices"].items()):
            if d.get("state") != "prepared":
                continue
            out.append(
                sf.Entry(
                    name=name,
                    connected_at=d["connected_at"],
                    addr=d.get("addr", ""),
                    user=d["user"],
                    port=int(d["port"]),
                    aliases=list(d.get("aliases", [])),
                    host_keys=list(d["host_keys"]),
                    key_path=str(self.root / "keys" / name),
                )
            )
        return out

    def _realias(self, doc: dict[str, Any], include: str, ssh: Path | None) -> None:
        """기기마다 별칭을 다시 정한다. 사용자 config 를 읽을 수 있는 자리(`ok`)에서만 둘째 별칭을
        쓴다. 그 밖에는 `rcm-<기기>` 만이다."""
        managed = self.root / "config"
        if ssh is not None:
            tokens, inputs = sf.user_host_tokens(ssh / "config", ssh, skip=managed)
            kh = ssh / "known_hosts"
            doc["inputs"] = inputs
            if kh.exists():
                with contextlib.suppress(OSError):
                    st = kh.stat()
                    doc["inputs"][str(kh)] = [st.st_mtime_ns, st.st_size]

            def known(n: str) -> bool:
                return known_hosts_has(n, kh)

        else:
            tokens = set()
            doc["inputs"] = {}

            def known(n: str) -> bool:
                return False

        for name, d in doc["devices"].items():
            if d.get("state") != "prepared":
                continue
            if ssh is None:
                d["aliases"] = [f"rcm-{name}"]
            else:
                d["aliases"] = sf.choose_aliases(name, user_tokens=tokens, known=known)
            d["why"] = None if d["aliases"] else "alias_taken"

    def _publish(self, doc: dict[str, Any]) -> None:
        """별칭 → managed 파일 → 사용자 묶음 → state 순으로 맞춘다."""
        include, ssh = self._place()
        doc["include"] = include
        self._realias(doc, include, ssh)
        entries = self._entries(doc)
        data = self._data_dir()
        sf.make_folder(self.root)
        cfg_text = "" if not sf.path_safe(str(data)) else sf.managed_config(entries, data)
        self._write_if_changed(self.root / "config", cfg_text)
        self._write_if_changed(self.root / "known_hosts", sf.known_hosts_text(entries))
        self._sync_bundle(ssh, any(e.aliases for e in entries) and bool(cfg_text))
        self._save(doc)

    def _write_if_changed(self, path: Path, text: str) -> None:
        try:
            if path.read_text(encoding="utf-8") == text:
                return
        except OSError:
            pass
        sf.atomic_write(path, _bytes(text), mode=0o600)

    def _sync_bundle(self, ssh: Path | None, want: bool) -> None:
        if ssh is None:
            return
        cfg = ssh / "config"
        try:
            text = _utf8_surrogate(cfg.read_bytes())
        except FileNotFoundError:
            text = ""
        except OSError as e:
            self._log(
                f"ssh: cannot read {cfg} ({type(e).__name__}) — the Include bundle is not changed"
            )
            return
        data = self._data_dir()
        new = sf.bundle_add(text, data) if want else sf.bundle_remove(text, data)
        if new == text:
            return
        try:
            sf.atomic_write(cfg, _bytes(new))
        except OSError as e:
            self._log(f"ssh: cannot write {cfg} ({type(e).__name__})")

    # ── 대조 · 주소 · 지우기 ───────────────────────────────────────────────

    def reconcile(self) -> None:
        """janitor 의 한 차례. 짝지은 토큰이 사라진 기기를 지우고 별칭을 다시 정한다."""
        with self._lock:
            doc = self._load()
            if not self._enabled():
                self._remove_all(doc)
                return
            alive = {
                t.name: core_devices.connected_at_text(t.created_at)
                for t in self._tokens()
                if t.revoked_at is None and t.pair_id
            }
            for name in list(doc["devices"]):
                if alive.get(name) != doc["devices"][name].get("connected_at"):
                    del doc["devices"][name]
                    self._drop_files(name)
            if not doc["devices"] and not self._state_path().exists():
                return
            self._publish(doc)

    def addr_changed(self, name: str, addr: str | None) -> None:
        """등록 주소가 바뀌었으면 managed `HostName` 을 고친다(F14)."""
        if not self._enabled():
            return
        with self._lock:
            doc = self._load()
            d = doc["devices"].get(name)
            new = _addr(addr)
            if d is None or d.get("state") != "prepared" or not new or d.get("addr") == new:
                return
            d["addr"] = new
            self._publish(doc)

    def remove_all(self) -> None:
        with self._lock:
            self._remove_all(self._load())

    def _remove_all(self, doc: dict[str, Any]) -> None:
        for name in list(doc["devices"]):
            self._drop_files(name)
        doc["devices"] = {}
        if self._state_path().exists() or (self.root / "config").exists():
            self._publish(doc)
        else:
            _, ssh = self._place()
            self._sync_bundle(ssh, False)

    # ── 화면 ───────────────────────────────────────────────────────────────

    def doc(self) -> dict[str, Any]:
        """`GET /api/devices/ssh` — 열쇠 · 지문을 싣지 않는다(LV111)."""
        state = self._load()
        include, _ = self._place()
        devices = {
            name: {
                "state": d.get("state", "not_prepared"),
                "why": d.get("why"),
                "aliases": list(d.get("aliases", [])),
                "user": d.get("user"),
                "port": d.get("port"),
                "expires_at": None,
            }
            for name, d in sorted(state["devices"].items())
        }
        return {
            "v": 1,
            "enabled": bool(self._enabled()),
            "include": include if include in INCLUDE_STATES else "ok",
            "devices": devices if self._enabled() else {},
        }
