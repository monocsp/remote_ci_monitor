"""M15 PR1 — 알림 훅의 `RCM_INPUTS` 는 4096 바이트에서 자르지 않는다(명세 `docs/m15-workplan.md`
§4.1 · 결정 747, 행 RQ57).

64 KiB 이하면 통째, 넘으면 빈 문자열이다. URL 규칙의 본문(`job.inputs`)은 늘 입력 전체를 싣는다.
구현보다 먼저 썼다(test-first). 기준 커밋에서는 4096 바이트에서 잘린다.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest

from remote_ci_monitor import config as config_mod
from remote_ci_monitor.core.model import FAILED, QUEUED, Requester, Source
from remote_ci_monitor.core.notify import notify_env
from remote_ci_monitor.core.queue import join_key
from remote_ci_monitor.events import EventBus
from remote_ci_monitor.store import Store
from test_notify import (
    ALICE,
    FakeOpener,
    FakeRun,
    at,
    notifier_for,
    poll,
    publish_finished,
    rule,
)
from test_worker import make_config

LIMIT = 65536  # 64 KiB — 기준 커밋의 글자 수 · 바이트 수를 import 하지 않고 숫자로 적는다


def env_inputs(inputs: dict[str, Any]) -> str:
    return notify_env({"id": 7, "inputs": inputs}, "r")["RCM_INPUTS"]


def json_bytes(inputs: dict[str, Any]) -> int:
    return len(json.dumps(inputs, sort_keys=True).encode("utf-8"))


def test_rq57_rcm_inputs_is_whole_up_to_64_kib_and_empty_past_it():
    # (a) 짧은 값은 기준 커밋과 같은 바이트다
    short = {"chunks": "a,b,c", "scope": "full"}
    assert env_inputs(short) == '{"chunks": "a,b,c", "scope": "full"}'
    # (b) 4096 바이트를 넘고 64 KiB 이하: 통째 — 잘린 JSON 이 아니다
    astral = {"chunks": "\U0001f600" * 4096}
    assert 4096 < json_bytes(astral) <= LIMIT
    assert json.loads(env_inputs(astral)) == astral
    # (c) 64 KiB 를 넘으면 빈 문자열이다
    ascii_big = {"chunks": "a" * 70000}
    assert json_bytes(ascii_big) > LIMIT
    assert env_inputs(ascii_big) == ""
    two = {"a": "\U0001f600" * 4096, "b": "\U0001f600" * 2000}
    assert json_bytes(two) > LIMIT
    assert env_inputs(two) == ""
    # (d) DEL 은 json.dumps 가 이스케이프하므로 날것으로 새지 않는다(기준 커밋과 같은 바이트)
    assert env_inputs({"chunks": "a\x7fb"}) == r'{"chunks": "a\u007fb"}'
    assert "\x7f" not in env_inputs({"chunks": "a\x7fb"})
    assert json.loads(env_inputs({"chunks": "a\x7fb"})) == {"chunks": "a\x7fb"}


def test_rq57_the_limit_is_65536_bytes_of_json_inclusive():
    overhead = json_bytes({"k": ""})
    exact = {"k": "a" * (LIMIT - overhead)}
    assert json_bytes(exact) == LIMIT
    assert env_inputs(exact) == json.dumps(exact, sort_keys=True)
    over = {"k": "a" * (LIMIT - overhead + 1)}
    assert json_bytes(over) == LIMIT + 1
    assert env_inputs(over) == ""


def test_rq57_the_other_env_values_keep_their_4096_byte_cut():
    row = {"id": 7, "inputs": {}, "summary": "x" * 5000}
    env = notify_env(row, "r")
    assert len(env["RCM_SUMMARY"].encode()) == 4096
    assert env["RCM_INPUTS"] == "{}"


# ── 진짜 알림 길(잡 행 → 훅) ─────────────────────────────────────────────────


@pytest.fixture
def env(tmp_path):
    cfg = make_config(tmp_path, public_url="http://build.example:8787")
    cfg.presets = (
        config_mod.parse_preset({"name": "ok", "argv": ["true"], "timeout_seconds": 60}),
    )
    store = Store(cfg.data_dir / "rcm.sqlite3")
    bus = EventBus()
    yield store, cfg, bus
    store.close()


def finished_with(store: Store, inputs: dict[str, Any]):
    created = at(0) - timedelta(seconds=90)
    j = store.create_job(
        preset="ok",
        inputs=inputs,
        key="ok",
        concurrency_group=None,
        source=Source(mode="tree", repo="org/app", base_sha="abc", dirty=False, tree_hash="t-57"),
        requester=Requester(name=ALICE.name, label=ALICE.label),
        timeout_seconds=60,
        join_key=join_key("ok", inputs, "t-57"),
        now=created,
        state=QUEUED,
    )
    assert store.claim(1, created + timedelta(seconds=10)) is not None
    store.finish(j.id, FAILED, now=at(0), exit_code=2, summary="s", failed_step="t")
    return store.get_job(j.id)


def test_rq57_a_hook_gets_the_whole_inputs_and_the_url_body_always_does(env):
    store, cfg, bus = env
    cfg.notify = (rule("cmd", argv=("true",)), rule("hook", url="https://hooks.example/x"))
    inputs = {"chunks": "\U0001f600" * 4096}
    run, opener = FakeRun(), FakeOpener()
    n, _ = notifier_for(store, cfg, bus, run=run, opener=opener)
    n.start()
    try:
        publish_finished(bus, finished_with(store, inputs))
        poll(lambda: len(run.calls) == 1 and len(opener.requests) == 1, 3.0, "both rules")
    finally:
        n.stop()
    assert json.loads(run.envs()[0]["RCM_INPUTS"]) == inputs
    body = json.loads(opener.requests[0].data)
    assert body["job"]["inputs"] == inputs


def test_rq57_past_64_kib_the_env_is_empty_but_the_url_body_keeps_every_input(env):
    store, cfg, bus = env
    cfg.notify = (rule("cmd", argv=("true",)), rule("hook", url="https://hooks.example/x"))
    inputs = {"a": "\U0001f600" * 4096, "b": "\U0001f600" * 2000}
    run, opener = FakeRun(), FakeOpener()
    n, _ = notifier_for(store, cfg, bus, run=run, opener=opener)
    n.start()
    try:
        publish_finished(bus, finished_with(store, inputs))
        poll(lambda: len(run.calls) == 1 and len(opener.requests) == 1, 3.0, "both rules")
    finally:
        n.stop()
    assert run.envs()[0]["RCM_INPUTS"] == ""
    assert json.loads(opener.requests[0].data)["job"]["inputs"] == inputs
