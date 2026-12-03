"""M12 — 이 브라우저는 어느 컴퓨터인가(docs/m12-workplan.md §4.1.1 · §4.1.3).

화면을 켠 브라우저가 어느 컴퓨터에서 열렸는지를 서버가 두 길로 짐작한다.

- 토큰 길(`computer_of`): 부른 토큰이 짝지을 때 붙은 컴퓨터(`paired_host`)나 워커 토큰의 컴퓨터.
- 주소 길(`computer_by_addr`): 요청이 온 출발 주소가 워커가 마지막으로 들린 주소와 맞는가.

둘 다 순수 함수다. 시계도 소켓도 DB 도 모른다 — 부르는 쪽이 값을 모아서 넘긴다. 돌려주는 모양은
`{"label": str, "local": bool, "workers": [이름, …]}` 이고 주소 · 토큰 값은 어디에도 싣지 않는다.
짐작이 모호하면(컴퓨터 둘이 한 이름이나 한 주소를 쓴다) 고르지 않고 `None` 이다.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Collection, Iterable, Mapping
from typing import Any

# 토큰 종류. 서버의 상수와 같은 글자지만 이 모듈은 서버를 들여오지 않는다(순수 함수)
_WORKER = "worker"
_ADMIN = "admin"


def normalize_addr(addr: Any) -> str | None:
    """주소 글을 같은 꼴로 — IPv4 를 담은 IPv6(`::ffff:a.b.c.d`)는 그 IPv4 로 본다. 풀리지
    않으면 None. 적는 쪽(`note_heard_addr`)과 읽는 쪽이 같은 함수를 써야 서로 맞는다."""
    if not isinstance(addr, str) or not addr:
        return None
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return str(ip)


def _known_keys(names: Iterable[str], worker_hosts: Mapping[str, str | None]) -> set[str]:
    return {k for n in names if (k := worker_hosts.get(n)) is not None}


def _workers_on(keys: Collection[str], worker_hosts: Mapping[str, str | None]) -> set[str]:
    """그 호스트 열쇠들에 사는 워커 이름 전부."""
    return {n for n, k in worker_hosts.items() if k is not None and k in keys}


def computer_of(
    token: Any,
    tokens: Iterable[Any],
    worker_hosts: Mapping[str, str | None],
    local_label: str,
    local_host_key: str | None,
) -> dict[str, Any] | None:
    """토큰 길 — 이 토큰이 말하는 컴퓨터. 규칙은 위에서부터 본다(명세 §4.1.1).

    0. 관리자 토큰은 컴퓨터가 아니다(`paired_host` 가 있어도 — 메인이 브라우저에 주는 `<host>-web`).
    1. 워커 토큰: 그 워커와 같은 호스트의 워커들.
    2. 그 밖에 `paired_host` 가 있는 토큰: 같은 `paired_host` 의 워커 토큰들과 그 호스트의 워커들.
       찾은 워커들이 호스트 둘 이상이면 None(같은 호스트 이름을 쓰는 다른 컴퓨터).
    3. 나머지는 None.
    """
    kind = getattr(token, "kind", None)
    if kind == _ADMIN:  # mutcheck: here-admin-paired-host-has-computer
        return None
    name = getattr(token, "name", "")
    paired = getattr(token, "paired_host", None)
    if kind == _WORKER:
        key = worker_hosts.get(name)
        names = {name} | (_workers_on({key}, worker_hosts) if key is not None else set())
        return {
            "label": paired or name,
            "local": key is not None and key == local_host_key,
            "workers": sorted(names),
        }
    if not paired:
        return None
    found = {
        t.name
        for t in tokens
        if getattr(t, "kind", None) == _WORKER
        and getattr(t, "paired_host", None) == paired
        and getattr(t, "revoked_at", None) is None
    }
    keys = _known_keys(found, worker_hosts)
    if len(keys) > 1:  # mutcheck: here-route-ambiguous-picks-first
        return None
    # 호스트 이름은 기기가 보낸 값이다. 아직 등록하지 않아 호스트를 모르는 워커가
    # 알려진 컴퓨터에 섞이면 어느 컴퓨터인지 알 수 없다 — 주소 길과 같이 고르지 않는다
    unknown = [n for n in found if worker_hosts.get(n) is None]
    if (keys and unknown) or len(unknown) > 1:
        return None
    local = paired == local_label or (local_host_key is not None and local_host_key in keys)
    if not found and not local:
        return {"label": paired, "local": False, "workers": []}
    names = found | _workers_on(keys, worker_hosts)
    if local and local_host_key is not None:
        names |= _workers_on({local_host_key}, worker_hosts)
    return {
        "label": paired,
        "local": local,  # mutcheck: here-route-local-ignored
        "workers": sorted(names),
    }


def computer_by_addr(
    addr: Any,
    heard: Mapping[str, str],
    own_ips: Collection[str],
    worker_hosts: Mapping[str, str | None],
    local_host_key: str | None,
    local_label: str = "",
    alive: Collection[str] | None = None,
) -> dict[str, Any] | None:
    """주소 길 — 요청의 출발 주소가 가리키는 컴퓨터(명세 §4.1.3). 규칙은 위에서부터 본다.

    1. 주소를 같은 꼴로 바꾼다. 풀리지 않으면 None.
    2. 루프백이면 None — 서버 앞의 프록시나 터널이면 모든 요청이 루프백이라 모두가 「메인」이 된다.
    3. 서버 자신의 주소면 메인 컴퓨터.
    4. `alive` 인 워커 가운데 마지막으로 들린 주소가 그 주소인 것. 하나도 없으면 None, 호스트가
       둘 이상이면 None(공유기 · VPN 출구 뒤의 컴퓨터 여럿은 가를 수 없다).
    """
    ip = normalize_addr(addr)
    if ip is None:
        return None
    if ipaddress.ip_address(ip).is_loopback:  # mutcheck: here-addr-loopback-is-main
        return None
    own = {normalize_addr(a) for a in own_ips}
    if ip in own:
        names = _workers_on({local_host_key}, worker_hosts) if local_host_key else set()
        return {"label": local_label, "local": True, "workers": sorted(names)}
    hit = {n for n, a in heard.items() if normalize_addr(a) == ip and (alive is None or n in alive)}
    if not hit:
        return None
    keys = _known_keys(hit, worker_hosts)
    # 호스트를 모르는 워커가 섞이면 같은 컴퓨터인지 알 수 없다 — 고르지 않는다
    unknown = [n for n in hit if worker_hosts.get(n) is None]
    ambiguous = len(keys) > 1 or (bool(keys) and bool(unknown)) or len(unknown) > 1
    if ambiguous:  # mutcheck: here-addr-ambiguous-picks-first
        return None
    if keys:
        names = _workers_on(keys, worker_hosts)
        if alive is not None:
            names &= set(alive)
        names |= hit
    else:
        names = hit
    first = sorted(hit)[0]
    return {
        "label": first,
        "local": local_host_key is not None and local_host_key in keys,
        "workers": sorted(names),
    }


def same_computer(a: dict[str, Any] | None, b: dict[str, Any] | None) -> bool:
    """두 답이 같은 컴퓨터를 가리키나 — 둘 다 로컬이거나 워커가 하나라도 겹친다."""
    if a is None or b is None:
        return False
    if a.get("local") and b.get("local"):
        return True
    return bool(set(a.get("workers", ())) & set(b.get("workers", ())))
