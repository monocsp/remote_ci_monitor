"""`rcm token list` — 부모가 죽은 브라우저 토큰을 살아 있는 것으로 보이지 않는다.

브라우저 토큰(`<부모>-web`)은 부모 토큰이 폐기되면 `verify_token` 이 401 로 답하지만 행의
`revoked_at` 은 비어 있다. 목록이 그 열만 보면 이미 죽은 토큰이 살아 있는 줄 안다. 기기 목록이 쓰는
`Store.dead_browser_tokens()` 로 표시한다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from remote_ci_monitor.cli import main
from remote_ci_monitor.store import Store

T0 = datetime(2026, 12, 4, 9, 0, 0, tzinfo=UTC)
ADDR = "127.0.0.1"


def config_for(tmp_path: Path, data: Path) -> Path:
    cfg = tmp_path / "server.toml"
    cfg.write_text(f'[server]\nbind = "127.0.0.1"\ndata_dir = "{data}"\n')
    return cfg


def browser_token(store: Store, parent: str) -> str:
    """부모 아래에 `<부모>-web` 브라우저 토큰을 하나 낸다(로그인 표 교환과 같은 Store 길)."""
    info = store.verify_token(
        store.add_paired_token(
            parent,
            kind="client",
            pool=None,
            pair_id="p-" + parent,
            paired_host=parent,
            paired_addr=None,
            now=T0,
        )
    )
    assert info is not None
    ticket = store.new_login_ticket()
    store.put_login_ticket(
        ticket,
        kind="client",
        name=f"{parent}-web",
        paired_host=info.paired_host,
        sources=["local"],
        parent=parent,
        parent_sha=info.sha256,
        now=T0,
    )
    got = store.redeem_login_ticket(ticket, ADDR, lambda entry, addr: True, T0)
    assert got is not None and got[1] == f"{parent}-web"
    return got[1]


def listing(cfg: Path, capsys) -> dict[str, str]:
    assert main(["token", "--config", str(cfg), "list"]) == 0
    lines = capsys.readouterr().out.splitlines()[1:]
    return {line.split()[0]: line for line in lines}


def test_token_list_dead_browser_a_browser_token_with_a_revoked_parent_is_marked(tmp_path, capsys):
    data = tmp_path / "data"
    store = Store(data / "rcm.sqlite3")
    live = browser_token(store, "mbp-kim")
    dead = browser_token(store, "mbp-lee")
    assert store.revoke_token("mbp-lee", T0)
    assert store.token_row(dead).revoked_at is None  # 행 자체는 폐기되지 않았다
    store.close()
    rows = listing(config_for(tmp_path, data), capsys)
    assert "parent-gone" in rows[dead], rows[dead]
    assert "parent-gone" not in rows[live], rows[live]  # 부모가 살아 있으면 그대로 「—」
    assert "parent-gone" not in rows["mbp-lee"], rows["mbp-lee"]  # 폐기된 행은 날짜가 나온다
