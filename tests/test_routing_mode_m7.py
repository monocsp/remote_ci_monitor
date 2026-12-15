"""M7 PR4 — 서버가 스스로 「먼저 끝날 곳으로 보내기」를 켜고 끈다(명세 `docs/m7-workplan.md` §4.4 의
「스스로 켜고 끈다」 · §7.1 의 PK23 · PK37 · PK90 · PK107 · PK108 · PK109 · PK110 · PK126 · PK127).

위는 순수 함수다 — `review_rows` 는 기록(`RoutedJob`)과 지금의 모드를 받아 바뀔 때만 새 모드를 준다.
아래는 시험 서버로 프리셋 키 · 열쇠 `routing_mode:<프리셋>` · `GET /api/routing` 의 줄을 본다.
시계는
주입한 것을 손으로 민다.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import pytest

from remote_ci_monitor.config import ConfigError, parse_preset
from remote_ci_monitor.core import routing as r
from remote_ci_monitor.core.model import QUEUED, Requester, Source
from test_routing_m7 import NOW, batch, routed
from test_server_m5n import HOST_B, HOST_C, PRESETS, PROBES, M5nServer

# ── 설정 키 `machine_choice` · `yield_seconds` ────────────────────────────────


def preset(**kw: Any):
    return parse_preset({"name": "p", "argv": ["true"], **kw})


def test_pk90_fastest_on_a_pool_preset_is_a_config_error_naming_the_preset():
    """PK90 — `machine_choice = "fastest"` 를 `any-capable` 이 아닌 프리셋에 적는다: 설정 오류이고
    글이 프리셋 이름을 댄다."""
    with pytest.raises(ConfigError) as caught:
        preset(machine_choice="fastest")
    assert "preset 'p'" in str(caught.value) and "machine_choice" in str(caught.value)


def test_pk90_fastest_on_a_local_only_any_capable_preset_is_a_config_error_naming_the_preset():
    """PK90 — `local_only` 인 `any-capable` 프리셋에 적는다(따로): 같은 설정 오류다."""
    with pytest.raises(ConfigError) as caught:
        preset(placement="any-capable", local_only=True, machine_choice="fastest")
    assert "preset 'p'" in str(caught.value) and "local_only" in str(caught.value)


def test_the_keys_are_read_and_the_default_is_auto():
    p = preset(placement="any-capable")
    assert (p.machine_choice, p.yield_seconds) == (None, None)
    p = preset(placement="any-capable", machine_choice="fastest", yield_seconds=120)
    assert (p.machine_choice, p.yield_seconds) == ("fastest", 120)
    assert preset(machine_choice="first-free").machine_choice == "first-free"  # 어디서나 받는다
    assert preset(machine_choice="auto").machine_choice == "auto"


@pytest.mark.parametrize("bad", ["Fastest", "", 1, True, "slow"])
def test_a_machine_choice_outside_the_three_words_is_a_config_error(bad):
    with pytest.raises(ConfigError, match="machine_choice"):
        preset(placement="any-capable", machine_choice=bad)


@pytest.mark.parametrize("bad", [-1, 3601, True, 1.5, "300"])
def test_a_yield_seconds_outside_zero_to_3600_is_a_config_error(bad):
    with pytest.raises(ConfigError, match="yield_seconds"):
        preset(placement="any-capable", yield_seconds=bad)
    assert preset(placement="any-capable", yield_seconds=0).yield_seconds == 0
    assert preset(placement="any-capable", yield_seconds=3600).yield_seconds == 3600


# ── 순수: 켜고 끈다 ────────────────────────────────────────────────────────────


def review(state, rows, preset="p", now=NOW):
    return r.review_rows(preset, state, rows, now=now)


def test_pk107_the_forty_ninth_run_does_not_turn_it_on_and_the_fiftieth_does():
    """PK107 — `since` 뒤 `decided` 49 · `moved` 20 · `net` 양수: 모드가 그대로다. 한 건 더 끝나
    `decided` 50: `fastest` · `auto_on` 이고 그 숫자가 열쇠에 든다."""
    assert review(None, batch(49, 20)) is None
    got = review(None, batch(50, 20))
    assert got is not None
    assert (got.mode, got.reason, got.since) == (r.MODE_FASTEST, r.REASON_AUTO_ON, NOW)
    nums = got.numbers
    assert nums is not None and (nums["decided"], nums["moved"]) == (50, 20)
    assert nums["net"] is not None and nums["net"] > 0
    assert set(nums) == {"decided", "moved", "error", "saved", "net"}


def test_pk107_twenty_moved_is_the_floor_and_a_non_positive_net_never_turns_it_on():
    assert review(None, batch(50, 19)) is None
    assert review(None, batch(50, 20, best_in=3000)) is None  # net 이 0 이하다


def test_pk107_a_state_that_already_says_fastest_is_not_turned_on_again():
    on = r.ModeState(r.MODE_FASTEST, NOW - timedelta(hours=1), r.REASON_AUTO_ON, None)
    assert review(on, batch(50, 20)) is None  # 같은 모드라 바뀔 것이 없다


def fastest_rows(decided: int, **kw: Any) -> list[r.RoutedJob]:
    """켠 뒤의 기록 — 양보한 컴퓨터가 더 빨랐을 것으로 나오는(= 옮긴 것이 손해인) 잡들."""
    return [
        routed(i, mode=r.MODE_FASTEST, code=r.CODE_YIELDED, best_in=500, took_in=1500, **kw)
        for i in range(decided)
    ]


def on_since(hours: float = 1) -> r.ModeState:
    return r.ModeState(r.MODE_FASTEST, NOW - timedelta(hours=hours), r.REASON_AUTO_ON, None)


def test_pk108_twenty_decided_with_a_negative_net_turns_it_off_and_nineteen_does_not():
    """PK108 — 서버가 켠 뒤 `decided` 20 · `net` 음수: `first-free` · `auto_off` 이고 `since` 가
    그때로 옮는다. `decided` 19 · `net` 음수: `fastest` 그대로다."""
    # 켠 뒤에 끝난 잡이다 — 기록의 끝난 시각이 `since` 뒤여야 센다
    state = r.ModeState(r.MODE_FASTEST, NOW - timedelta(seconds=10_000), r.REASON_AUTO_ON, None)
    rows = fastest_rows(20)  # 끝난 시각이 since 뒤다
    got = review(state, rows)
    assert got is not None
    assert (got.mode, got.reason, got.since) == (r.MODE_FIRST_FREE, r.REASON_AUTO_OFF, NOW)
    assert got.numbers is not None and got.numbers["net"] is not None and got.numbers["net"] < 0
    assert review(state, fastest_rows(19)) is None


def test_pk108_a_net_of_zero_or_better_keeps_it_on():
    state = on_since()
    good = [
        routed(i, mode=r.MODE_FASTEST, code=r.CODE_YIELDED, best_in=2500, took_in=1500)
        for i in range(25)
    ]
    assert review(state, good) is None


def test_pk126_the_turn_off_moves_since_so_the_old_good_records_do_not_turn_it_back_on():
    """PK126 — 꺼진 바로 다음 검토에서 모드는 `first-free` 그대로다(켜기 전의 50건은 `since` 앞).
    새 기록 49건에서도 그대로이고 50건(옮길 20건 · `net` 양수)에서 `fastest` · `auto_on` 이 된다."""
    off_at = NOW
    off = r.ModeState(r.MODE_FIRST_FREE, off_at, r.REASON_AUTO_OFF, {"net": -5})
    # 켜기 전의 좋은 기록 50건은 off_at 앞에 끝났다
    before = [
        replace_finished(row, off_at - timedelta(minutes=30 + i))
        for i, row in enumerate(batch(50, 20))
    ]
    assert review(off, before, now=off_at + timedelta(seconds=600)) is None
    later = off_at + timedelta(hours=2)
    fresh_49 = [replace_finished(row, later) for row in batch(49, 20)]
    assert review(off, before + fresh_49, now=later) is None
    fresh_50 = [replace_finished(row, later) for row in batch(50, 20)]
    got = review(off, before + fresh_50, now=later)
    assert got is not None and (got.mode, got.reason) == (r.MODE_FASTEST, r.REASON_AUTO_ON)


def replace_finished(row: r.RoutedJob, at: datetime) -> r.RoutedJob:
    from dataclasses import replace

    return replace(row, finished_at=at, recorded_at=at - timedelta(seconds=1500))


def test_pk127_an_error_that_cannot_be_measured_never_turns_it_on():
    """PK127 — `decided` 60 · `moved` 25 인데 어느 잡에도 `took_host` 후보의 예상이 없다:
    `GET /api/routing` 의 그 줄은 `net` 이 null · `not enough runs` 이고 검토 뒤에도 모드는
    `first-free`."""
    rows = batch(60, 25, took_in=None)
    (line,) = r.routing_stats(rows)
    assert (line.decided, line.moved) == (60, 25)
    assert (line.net, line.ready) == (None, r.READY_NOT_ENOUGH)
    assert review(None, rows) is None


def test_pk127_a_null_net_after_twenty_runs_turns_a_server_made_fastest_off():
    """켠 프리셋의 `since` 뒤 기록이 `decided` 20 인데 `net` 이 null 이다: `first-free` ·
    `auto_off` 이고 열쇠의 `numbers.net` 이 null 이다. 같은데 `decided` 19 면 그대로다."""
    state = r.ModeState(r.MODE_FASTEST, NOW - timedelta(seconds=10_000), r.REASON_AUTO_ON, None)
    rows = [routed(i, mode=r.MODE_FASTEST, code=r.CODE_YIELDED, took_in=None) for i in range(20)]
    got = review(state, rows)
    assert got is not None
    assert (got.mode, got.reason) == (r.MODE_FIRST_FREE, r.REASON_AUTO_OFF)
    assert got.numbers is not None and got.numbers["net"] is None
    assert review(state, rows[:19]) is None


def test_the_state_round_trips_through_its_key_text_and_a_broken_text_is_not_a_state():
    state = r.ModeState(r.MODE_FASTEST, NOW, r.REASON_AUTO_ON, {"decided": 52, "net": 2260})
    assert r.mode_state_from_text(state.as_text()) == state
    assert json.loads(state.as_text())["v"] == 1
    for bad in ("", "{", "[]", '{"v": 2, "mode": "fastest"}', '{"v": 1, "mode": "slow"}', "null"):
        assert r.mode_state_from_text(bad) is None, bad
    assert r.mode_key("gate") == "routing_mode:gate"


# ── 서버: 열쇠 · 검토 · 뒷길 · 재시작 ─────────────────────────────────────────

AUTO = "autoany"  # 적지 않음 = auto
OVER_FAST = "overfast"  # 사람이 fastest 를 적었다
OVER_FREE = "overfree"  # 사람이 first-free 를 적었다
OVER_ZERO = "overzero"  # yield_seconds = 0: 기다리지 않는 프리셋
SLOW, FAST = "build-02", "mac2-worker"

MODE_PRESETS = (
    PRESETS
    + f"""
[[presets]]
name = "{AUTO}"
placement = "any-capable"
argv = ["sh", "-c", "echo auto"]

[[presets]]
name = "{OVER_FAST}"
placement = "any-capable"
machine_choice = "fastest"
argv = ["sh", "-c", "echo fast"]

[[presets]]
name = "{OVER_FREE}"
placement = "any-capable"
machine_choice = "first-free"
argv = ["sh", "-c", "echo free"]

[[presets]]
name = "{OVER_ZERO}"
placement = "any-capable"
yield_seconds = 0
argv = ["sh", "-c", "echo zero"]
"""
)


@pytest.fixture
def ms(tmp_path):
    s = M5nServer(tmp_path, presets=MODE_PRESETS)
    yield s
    s.close()


def seed(srv: M5nServer, preset: str, rows: list[r.RoutedJob], *, hours_ago: float = 2) -> None:
    """끝난 잡과 그 잡의 `routing` 기록을 DB 에 둔다. `rows` 의 `record` 를 그대로 쓴다."""
    for i, row in enumerate(rows):
        made = srv.store.create_job(
            preset=preset, inputs={}, key=preset, concurrency_group=None,
            source=Source(mode="tree", tree_hash=f"mode-{preset}-{hours_ago}-{i}-{row.job_id}"),
            requester=Requester(name="alice-laptop", label="alice@host"),
            timeout_seconds=600, join_key=None,
            now=srv.clock() - timedelta(hours=hours_ago + 1), state=QUEUED,
        )  # fmt: skip
        start = srv.clock() - timedelta(hours=hours_ago)
        actual = (row.finished_at - row.recorded_at).total_seconds()
        srv.store._conn().execute(
            "UPDATE jobs SET state=?, started_at=?, finished_at=? WHERE id=?",
            (
                row.state,
                start.timestamp(),
                (start + timedelta(seconds=actual)).timestamp(),
                made.id,
            ),
        )
        srv.store._conn().execute(
            "INSERT INTO events (job_id, at, kind, payload) VALUES (?, ?, 'routing', ?)",
            (made.id, start.timestamp(), json.dumps(row.record)),
        )
    srv.app._mark_dirty()


def key_of(srv: M5nServer, name: str) -> dict[str, Any] | None:
    row = (
        srv.store._conn()
        .execute("SELECT value FROM server_state WHERE key=?", (f"routing_mode:{name}",))
        .fetchone()
    )
    return None if row is None else json.loads(row["value"])


def lines_of(srv: M5nServer) -> dict[tuple[str, str], dict[str, Any]]:
    status, doc = srv.req("GET", "/api/routing?days=45")
    assert status == 200, doc
    return {(x["preset"], x["mode"]): x for x in doc["presets"]}


def test_pk107_the_server_review_writes_the_key_and_the_next_asks_are_gated(ms):
    """PK107 — 앞의 검토 뒤 모드는 `first-free` 이고(열쇠 없음) 뒤의 검토 뒤 열쇠가 `fastest` ·
    `auto_on` 이며 다음 물음부터 양보가 걸린다(`Claimant.choosy`)."""
    seed(ms, AUTO, batch(49, 20))
    ms.app.review_routing_modes(ms.clock())
    assert key_of(ms, AUTO) is None and AUTO not in ms.app.choosy_presets(ms.clock())
    seed(ms, AUTO, batch(1, 0, mode="first-free"), hours_ago=3)
    ms.app.review_routing_modes(ms.clock())
    key = key_of(ms, AUTO)
    assert key is not None and (key["v"], key["mode"], key["reason"]) == (1, "fastest", "auto_on")
    assert key["numbers"]["decided"] == 50 and key["numbers"]["moved"] == 20
    assert AUTO in ms.app.choosy_presets(ms.clock())


def test_pk109_a_preset_with_a_human_value_is_never_switched_and_the_api_names_the_override(ms):
    """PK109 — 문턱을 넘은 프리셋 둘: 하나는 `first-free` 를 하나는 `fastest` 를 적었다. 검토가 두
    프리셋의 모드를 바꾸지 않고 `override` 가 적은 값이다."""
    seed(ms, OVER_FREE, batch(50, 20))
    seed(ms, OVER_FAST, batch(50, 20))
    ms.app.review_routing_modes(ms.clock())
    assert key_of(ms, OVER_FREE) is None and key_of(ms, OVER_FAST) is None
    got = lines_of(ms)
    assert got[(OVER_FREE, "first-free")]["override"] == "first-free"
    assert got[(OVER_FAST, "first-free")]["override"] == "fastest"
    names = ms.app.choosy_presets(ms.clock())
    assert OVER_FAST in names and OVER_FREE not in names


def test_r2_5_the_review_skips_a_preset_that_never_waits(ms):
    """검토 2라운드 LOW 5 — `yield_seconds = 0` 인 프리셋은 `first-free` 와 같다. 문턱을 넘어도
    열쇠를 적지 않는다: 열쇠가 효과 없는 전환을 말하면 안 된다."""
    seed(ms, OVER_ZERO, batch(50, 20))
    ms.app.review_routing_modes(ms.clock())
    assert key_of(ms, OVER_ZERO) is None
    assert OVER_ZERO not in ms.app.choosy_presets(ms.clock())


def test_the_api_lines_carry_mode_since_reason_override_and_say_which_line_is_current(ms):
    seed(ms, AUTO, batch(50, 20))
    ms.app.review_routing_modes(ms.clock())
    seed(ms, AUTO, fastest_rows(3), hours_ago=0.01)
    got = lines_of(ms)
    old, new = got[(AUTO, "first-free")], got[(AUTO, "fastest")]
    assert (new["current"], old["current"]) == (True, False)
    assert new["reason"] == "auto_on" and new["since"] is not None and new["override"] is None
    assert old["since"] == new["since"]  # 프리셋의 지금 모드가 언제부터인지는 한 값이다


def test_pk110_a_restart_keeps_fastest_and_since(tmp_path):
    """PK110 — 서버가 켠 뒤(`fastest`) 서버를 멈췄다 다시 띄운다: 다시 뜬 서버의 첫 물음부터
    `fastest` 이고 `since` 가 그대로다."""
    first = M5nServer(tmp_path, presets=MODE_PRESETS)
    try:
        seed(first, AUTO, batch(50, 20))
        first.app.review_routing_modes(first.clock())
        before = key_of(first, AUTO)
        tokens = first.tokens
    finally:
        first.close()
    again = M5nServer(tmp_path, presets=MODE_PRESETS, tokens=tokens)
    try:
        assert key_of(again, AUTO) == before
        assert AUTO in again.app.choosy_presets(again.clock())
        assert lines_of(again)[(AUTO, "first-free")]["since"] == before["since"]
    finally:
        again.close()


def test_pk127_the_api_line_of_an_unmeasurable_preset_says_not_enough_runs(ms):
    seed(ms, AUTO, batch(60, 25, took_in=None))
    ms.app.review_routing_modes(ms.clock())
    line = lines_of(ms)[(AUTO, "first-free")]
    assert (line["net"], line["ready"]) == (None, "not enough runs")
    assert key_of(ms, AUTO) is None


def test_pk108_the_server_turns_a_server_made_fastest_off_and_keeps_the_numbers(ms):
    seed(ms, AUTO, batch(50, 20))
    ms.app.review_routing_modes(ms.clock())
    on = key_of(ms, AUTO)
    assert on is not None
    ms.clock.advance(7200)
    # 켠 뒤에 끝난 기록이다 — `since` 뒤여야 센다
    rows = [replace_finished(x, ms.clock()) for x in fastest_rows(20)]
    seed(ms, AUTO, rows, hours_ago=0)
    ms.app.review_routing_modes(ms.clock())
    off = key_of(ms, AUTO)
    assert off is not None and (off["mode"], off["reason"]) == ("first-free", "auto_off")
    assert off["numbers"]["net"] < 0 and off["since"] != on["since"]
    assert AUTO not in ms.app.choosy_presets(ms.clock())


def test_a_review_that_raises_changes_no_mode_and_reports_once(ms, monkeypatch):
    seed(ms, AUTO, batch(50, 20))
    monkeypatch.setattr(ms.store, "routing_rows", lambda since: 1 / 0)
    ms.app.review_routing_modes(ms.clock())  # 밖으로 예외가 나가지 않는다
    assert key_of(ms, AUTO) is None
    assert "routing review" in (ms.app.last_error or "")


def test_a_key_that_cannot_be_read_counts_as_first_free(ms):
    ms.store._conn().execute(
        "INSERT OR REPLACE INTO server_state (key, value) VALUES (?, ?)",
        (f"routing_mode:{AUTO}", "{not json"),
    )
    assert AUTO not in ms.app.choosy_presets(ms.clock())


# ── 뒷길: 프리셋 키와 reload ──────────────────────────────────────────────────


def test_pk23_first_free_and_reload_hands_the_waiting_job_to_the_idle_lane_keeping_the_running(
    tmp_path,
):
    """PK23 — 양보되는 잡 하나와 다른 컴퓨터에서 도는 잡 하나가 있을 때 `machine_choice =
    "first-free"` 를 적고 `rcm reload` 한다: 기다리던 잡은 다음 물음에서 노는 레인이 집고 돌던 잡은
    자기 결과로 끝난다."""
    from test_yield_m7 import FAST, FASTANY, SLOW, rereport, yield_state

    srv = M5nServer(tmp_path, presets=PRESETS + FASTANY)
    try:
        running, waiting = yield_state(srv)  # SLOW 는 FAST 에서 도는 잡 때문에 waiting 을 양보한다
        assert srv.claim(SLOW)[0] == 204
        srv.write(
            PROBES
            + PRESETS
            + FASTANY.replace('machine_choice = "fastest"', 'machine_choice = "first-free"')
        )
        assert srv.req("POST", "/reload", token="admin", json_body={})[0] == 200
        rereport(srv)
        status, body = srv.claim(SLOW)
        assert status == 200 and int(body["job"]["id"]) == waiting
        assert srv.store.get_job(running).state == "running"
        assert srv.finish(FAST, running, "succeeded", exit_code=0)[0] == 200
        assert srv.store.get_job(running).state == "succeeded"
    finally:
        srv.close()


def test_pk37_reload_adding_fastest_succeeds_names_the_key_and_gates_the_waiting_job(tmp_path):
    """PK37 — 이미 기다리는 잡이 있는 프리셋에 `machine_choice = "fastest"` 를 적고 reload 한다:
    reload 가 성공하고 바뀐 프리셋의 키 이름을 말한다. 기다리던 그 잡에 다음 물음부터 규칙이
    걸린다."""
    from test_yield_m7 import FAST, FASTANY, SLOW, idle_fast_asks, rereport, samples, two_computers

    plain = FASTANY.replace('machine_choice = "fastest"\n', "")
    srv = M5nServer(tmp_path, presets=PRESETS + plain)
    try:
        two_computers(srv)
        idle_fast_asks(srv)  # 노는 FAST 가 방금 물었다
        jid = srv.queued("fastany")
        assert "fastany" not in srv.app.choosy_presets(srv.clock())
        srv.write(PROBES + PRESETS + FASTANY)
        status, body = srv.req("POST", "/reload", token="admin", json_body={})
        assert status == 200, body
        assert body["presets_changed_keys"]["fastany"] == ["machine_choice"]
        assert "fastany" in srv.app.choosy_presets(srv.clock())
        rereport(srv)  # reload 가 세대를 올렸다 — 두 컴퓨터가 새 세대로 다시 보고한다
        # 같은 잡이 큐에 그대로 있고 다음 물음부터 규칙이 걸린다 — 노는 FAST 가 있으니 SLOW 는 못
        # 집는다
        assert srv.store.get_job(jid).state == "queued"
        samples(srv)
        srv.app._mark_dirty()
        assert srv.claim(SLOW)[0] == 204
        assert srv.store.get_job(jid).state == "queued"
        status, got = srv.claim(FAST)  # 규칙이 말하는 곳은 노는 FAST 다
        assert status == 200 and int(got["job"]["id"]) == jid
    finally:
        srv.close()


def test_hosts_are_not_leaked_into_the_mode_key(ms):
    seed(ms, AUTO, batch(50, 20))
    ms.app.review_routing_modes(ms.clock())
    text = json.dumps(key_of(ms, AUTO))
    assert HOST_B not in text and HOST_C not in text
