"""M10 PR1 e2e — 진짜 서버 · 진짜 Python 워커 · 진짜 끊기 프로세스(docs/m10-workplan.md §7.1).

서버와 워커를 띄우고 치우는 일은 `test_e2e_worker` 의 것이고, 자식이 이 컴퓨터의 서비스 관리자 ·
홈에 닿지 않게 하는 일은 `e2e_leave_support` 의 것이다. 시험은 기다림을 시계가 아니라 일이
끝났는지(상태 · 파일이 생겼는지)로 센다.
"""

from __future__ import annotations

import hashlib
import signal
import subprocess
from pathlib import Path

import pytest

from e2e_leave_support import (
    Counter,
    Iso,
    Relay,
    reap,
    shown_ids,
    sigterm_and_wait,
    spawn_worker,
    wait_gone,
    write_worker_toml,
)
from remote_ci_monitor import config_lock
from test_e2e_worker import (  # noqa: F401 — 픽스처도 들여온다
    RCM,
    WORKER,
    E2EServer,
    Stack,
    kill_group,
    last_json,
    make_stack,
    rcm,
    remote_lanes,
    stack,
    tree,
    wait_until,
)

LANES = 3


def always_admit(server: E2EServer) -> None:
    """부하에 따른 시작 간격(레인 쉼 30초)을 끈다 — 레인 셋이 한꺼번에 일을 잡게."""
    text = server.config.read_text()
    server.config.write_text(
        text.replace("grace_seconds = 2\n", 'grace_seconds = 2\nadmission = "always"\n', 1)
    )


def device_names(server: E2EServer, admin: str) -> list[str]:
    status, doc = server.get("/api/devices", admin)
    assert status == 200, (status, doc)
    return [d["name"] for d in doc["devices"]]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_lv18_lv19_lv20_lv32_lv36_a_real_leave_cancels_the_shown_jobs_and_the_worker_cleans_up(
    stack,  # noqa: F811
    tree,  # noqa: F811
    tmp_path,
):
    server = stack.server
    always_admit(server)
    admin = server.token("boss", admin=True)
    iso = Iso(tmp_path, server.env)
    config = write_worker_toml(
        tmp_path / "cfg" / "worker.toml",
        server_url=server.url,
        token=stack.worker_token,
        data_dir=stack.worker_data,
        lanes=LANES,
    )
    # LV36 — 같은 메인의 client.toml 은 건드리지 않는다
    client_toml = tmp_path / "cfg" / "client.toml"
    client_toml.write_text(f'server = "{server.url}"\ntoken = "{stack.client_token}"\n')
    client_toml.chmod(0o600)
    client_hash = sha(client_toml)
    server.start()
    worker = spawn_worker(stack, iso, config, lanes=LANES)
    try:
        running = [stack.submit(tree, "slowl") for _ in range(LANES)]
        for jid in running:
            stack.wait_state(jid, ("running",), 20)
            stack.wait_pid(jid)
        targeted_out = rcm(
            "run",
            "slowl",
            "--machine",
            WORKER,
            "--no-wait",
            "--no-join",
            env=server.client_env(admin),
            cwd=tree,
        )
        assert targeted_out.returncode == 0, targeted_out.stderr
        targeted = int(last_json(targeted_out.stdout)["job_id"])
        pool_job = stack.submit(tree, "slowl")  # 지정 없는 대기 — 이 컴퓨터의 일이 아니다
        assert stack.job(targeted)["state"] == "queued"
        assert stack.job(pool_job)["state"] == "queued"
        # LV19 — 다른 세션이 #N 을 기다리는 중
        waiter = subprocess.Popen(
            [*RCM, "wait", "--job", str(running[0])],
            env=stack.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            done = iso.leave(config)
            assert done.returncode == 0, (done.returncode, done.stdout, done.stderr)
            doc = last_json(done.stdout)
            expected = {*running, targeted}
            # LV18 — 보인 번호 = 끝난 번호. 서버는 보낸 목록이 자기 줄과 다르면 409 로 막으므로
            # 보낸 목록(POST 의 jobs)도 같은 집합이다
            assert shown_ids(done.stderr) == expected, done.stderr
            assert set(doc["cancelled"]) == expected, doc
            for jid in expected:
                job = stack.job(jid)
                assert (job["state"], job["cancelled_by"]) == ("cancelled", WORKER), job
            assert stack.job(pool_job)["state"] == "queued"
            # LV19
            out, err = waiter.communicate(timeout=60)
            assert waiter.returncode == 2, (out, err)
        finally:
            if waiter.poll() is None:
                waiter.kill()
                waiter.communicate(timeout=10)
        # LV20 — 끝났다. 줄이 없고 살아 있는 워커가 J6 뒤 안에서 치운다
        assert doc["state"] == "removed", doc
        assert WORKER not in device_names(server, admin)
        wait_gone(config, 60, "worker.toml to be removed")
        # LV32 — 워커 프로세스는 종료 0 으로 끝나고 그 뒤 그 토큰의 요청이 없다
        assert worker.wait_exit(60) == 0, worker.log_text()
        assert "Traceback" not in worker.log_text()
        # LV36
        assert sha(client_toml) == client_hash
        status, who = server.get("/api/whoami", stack.client_token)
        assert status == 200, (status, who)
        assert stack.job(pool_job)["state"] == "queued"  # client 의 작업은 그대로
        assert iso.manager_calls() == []  # 관리자 도구 호출 0
    finally:
        reap(stack.marks)


def test_lv139_a_revoked_workers_job_keeps_its_workspace_until_it_ends_then_the_worker_cleans_up(
    stack,  # noqa: F811
    tree,  # noqa: F811
    tmp_path,
):
    server = stack.server
    always_admit(server)
    iso = Iso(tmp_path, server.env)
    config = write_worker_toml(
        tmp_path / "cfg" / "worker.toml",
        server_url=server.url,
        token=stack.worker_token,
        data_dir=stack.worker_data,
    )
    server.start()
    worker = spawn_worker(stack, iso, config)
    try:
        jid = stack.submit(tree, "slowl")
        stack.wait_state(jid, ("running",), 20)
        pid = stack.wait_pid(jid)
        # `rcm token revoke` — M5z 의 취소를 거치지 않는 폐기(F70)
        revoke(server)
        done = iso.leave(config)
        assert done.returncode == 0, (done.stdout, done.stderr)
        doc = last_json(done.stdout)
        assert doc["state"] == "removed_earlier", doc
        assert str(config) in doc["keeps"] and str(stack.worker_data) in doc["keeps"], doc
        assert "worker is still running on this computer" in done.stderr, done.stderr
        # 잡 프로세스가 사는 동안 작업 폴더와 설정이 그대로다
        assert worker.proc.poll() is None
        assert (stack.worker_data / "workspaces" / str(jid)).exists()
        assert config.exists()
        # 잡 프로세스가 끝나면 그 워커가 치우고 종료 0 이다
        kill_group(pid)
        assert worker.wait_exit(60) == 0, worker.log_text()
        assert not config.exists()
        assert not (stack.worker_data / "workspaces").exists()
        assert not (stack.worker_data / "left.json").exists()
    finally:
        reap(stack.marks)


# ── 안에서의 치우기를 죽이고 다시 띄운다(LV156 · LV161) ────────────────────────────


def shape_of(data: Path) -> list[str]:
    """`data_dir` 바로 아래의 이름들 중 옮겨 둔 조각 폴더가 아닌 것."""
    return sorted(p.name for p in data.iterdir() if not p.name.startswith(".rcm-left-"))


def nothing_left(config: Path, data: Path) -> None:
    """이름들 · 조각 폴더 · 설정 · 표식이 하나도 없다."""
    assert not config.exists(), config
    assert not [p.name for p in config.parent.iterdir() if "rcm-left" in p.name]
    rest = [p.name for p in data.iterdir()] if data.exists() else []
    assert rest == [], rest


def revoke(server: E2EServer, name: str = WORKER) -> None:
    out = rcm("token", "--config", str(server.config), "revoke", name, env=server.env)
    assert out.returncode == 0, out.stderr


def idle_worker_with_leftovers(st: Stack, iso: Iso, tmp_path: Path, **extra: str):
    server = st.server
    always_admit(server)
    config = write_worker_toml(
        tmp_path / "cfg" / "worker.toml",
        server_url=server.url,
        token=st.worker_token,
        data_dir=st.worker_data,
    )
    server.start()
    worker = spawn_worker(st, iso, config, **extra)
    (st.worker_data / "jobs").mkdir(exist_ok=True)
    (st.worker_data / "jobs" / "leftover.txt").write_text("x")  # 지우는 중에 풀 파일 하나
    return config, worker


@pytest.mark.parametrize("stop_at", ["marker", "rename", "unlink", "before-config-aside"])
def test_lv156_a_worker_killed_while_cleaning_finishes_on_restart_without_any_http(
    stack,  # noqa: F811
    tmp_path,
    stop_at,
):
    iso = Iso(tmp_path, stack.server.env)
    reached = tmp_path / "reached"
    config, worker = idle_worker_with_leftovers(
        stack, iso, tmp_path, RCM_E2E_STOP_AT=stop_at, RCM_E2E_REACHED=str(reached)
    )
    left = iso.leave(config)  # 밖의 끊기 — 도는 워커가 있어 3b 에서 멈추고 워커가 J6 뒤 치운다
    assert left.returncode == 0, (left.stdout, left.stderr)
    wait_until(reached.exists, 60, f"the cleanup to reach {stop_at}")
    assert worker.proc.poll() is None
    kill_group(worker.proc.pid)  # SIGKILL — 신호 처리도 마무리도 없다
    worker.proc.wait(timeout=10)
    counter = Counter()
    try:
        again = spawn_worker(
            stack, iso, config, server_url=counter.url, register=False
        )  # 같은 설정으로
        assert again.wait_exit(60) == 0, again.log_text()
        assert counter.count == 0  # HTTP 요청 0건
    finally:
        counter.close()
    nothing_left(config, stack.worker_data)


@pytest.mark.slow
def test_lv35_after_the_leaving_marker_the_worker_sends_only_the_two_leave_requests(
    stack,  # noqa: F811
    tmp_path,
):
    server = stack.server
    always_admit(server)
    iso = Iso(tmp_path, server.env)
    admin = server.token("boss", admin=True)
    server.start()
    relay = Relay(server.url)
    try:
        config = write_worker_toml(
            tmp_path / "cfg" / "worker.toml",
            server_url=relay.url,
            token=stack.worker_token,
            data_dir=stack.worker_data,
        )
        worker = spawn_worker(stack, iso, config, server_url=relay.url, RCM_E2E_NOTIFIER_CYCLE="2")
        server.kill()  # 메인이 닿지 않을 때 끊는다 — 표식이 `leaving` 이다
        left = iso.leave(config)
        assert left.returncode == 3, (left.stdout, left.stderr)
        assert last_json(left.stdout)["state"] == "leaving"
        # 워커가 알리미가 된 첫 요청 — 그 뒤로는 두 길의 요청뿐이다
        wait_until(
            lambda: ("GET", "/worker/device") in relay.since(0)[-8:],
            60,
            "the notifier's first read",
        )
        mark = len(relay.log)
        wait_until(
            lambda: relay.since(mark).count(("GET", "/worker/device")) >= 2,
            60,
            "the notifier's second read",
        )
        allowed = {("GET", "/worker/device"), ("POST", "/worker/leave")}
        assert set(relay.since(mark)) <= allowed, relay.since(mark)
        server.start()  # 메인이 돌아온다
        assert worker.wait_exit(90) == 0, worker.log_text()
        assert set(relay.since(mark)) <= allowed, relay.since(mark)
        assert ("POST", "/worker/leave") in relay.since(mark)
        assert not config.exists()
        assert WORKER not in device_names(server, admin)
    finally:
        relay.close()


@pytest.mark.slow
@pytest.mark.parametrize("who_cleans", ["outside", "inside"])
def test_lv149_lv150_a_delayed_delete_never_touches_a_new_worker_set_up_in_the_meantime(
    stack,  # noqa: F811
    tree,  # noqa: F811
    tmp_path,
    who_cleans,
):
    """LV149 — 도는 워커가 없어 `rcm leave` 가 밖에서 치운다. LV150 — 도는 워커가 J6 뒤 안에서
    치운다(짝지지 않은 워커 · 짝지은 워커의 J6 은 `test_leave_paired_m10` 이 본다). 둘 다 지우기를
    늦추고, 그 사이 새 토큰의 `worker.toml` 을 쓰고 같은 `data_dir` 로 새 워커를 띄워 잡을 낸다."""
    server = stack.server
    always_admit(server)
    iso = Iso(tmp_path, server.env)
    config = write_worker_toml(
        tmp_path / "cfg" / "worker.toml",
        server_url=server.url,
        token=stack.worker_token,
        data_dir=stack.worker_data,
    )
    server.start()
    delay = {"RCM_E2E_SWEEP_DELAY": "15"}
    old = spawn_worker(stack, iso, config, **(delay if who_cleans == "inside" else {}))
    first = stack.submit(tree, "lin")
    assert stack.wait_terminal(first, 30)["state"] == "succeeded"
    leaver: subprocess.Popen | None = None
    if who_cleans == "outside":
        assert sigterm_and_wait(old, 30) == 0  # 도는 워커가 없는 컴퓨터
        leaver = subprocess.Popen(  # noqa: S603 — 지우기를 늦춘 끊기 프로세스
            iso.argv("leave", "--yes", "--json", "--config", str(config)),
            env=iso.env(**delay),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    else:
        left = iso.leave(config)
        assert left.returncode == 0, (left.stdout, left.stderr)
    try:
        wait_until(
            lambda: any(p.name.startswith(".rcm-left-") for p in stack.worker_data.iterdir()),
            60,
            "the old names to be moved aside (the delete waits)",
        )
        # `rcm setup` 의 쓰기 — 새 토큰의 설정을 같은 설정 잠금 안에서 쓴다
        new_name = "build-03"  # 폐기된 토큰의 이름은 다시 쓸 수 없다 — 새 이름의 새 토큰
        new_token = server.token(new_name, worker=True)
        with config_lock.hold(config):
            write_worker_toml(
                config,
                server_url=server.url,
                token=new_token,
                data_dir=stack.worker_data,
                name=new_name,
            )
        fresh = config.read_bytes()
        spawn_worker(stack, iso, config, token=new_token, register=False)
        wait_until(
            lambda: any(
                w["worker"] == new_name and w["state"] in ("idle", "busy")
                for w in remote_lanes(stack.status())
            ),
            30,
            "the new worker to register",
        )
        second = stack.submit(tree, "lin")
        assert stack.wait_terminal(second, 40)["state"] == "succeeded"
        shape = shape_of(stack.worker_data)
        assert "workspaces" in shape and "worker-sessions" in shape, shape
        # 늦춘 지우기가 끝난다
        if leaver is not None:
            leaver.communicate(timeout=90)
        else:
            assert old.wait_exit(90) == 0, old.log_text()
        assert config.read_bytes() == fresh
        assert shape_of(stack.worker_data) == shape  # 새 워커의 `workspaces/` 와 이름들이 그대로다
    finally:
        if leaver is not None and leaver.poll() is None:
            leaver.kill()
            leaver.communicate(timeout=10)


def test_lv161_a_sigterm_while_the_delayed_delete_waits_stops_at_once_and_the_restart_finishes(
    stack,  # noqa: F811
    tmp_path,
):
    iso = Iso(tmp_path, stack.server.env)
    config, worker = idle_worker_with_leftovers(stack, iso, tmp_path, RCM_E2E_SWEEP_DELAY="60")
    left = iso.leave(config)
    assert left.returncode == 0, (left.stdout, left.stderr)
    # 이름들을 옮기고 지우기를 늦추는 중이다 — 조각 폴더가 보인다
    wait_until(
        lambda: any(p.name.startswith(".rcm-left-") for p in stack.worker_data.iterdir()),
        60,
        "the moved names to wait for the delayed delete",
    )
    worker.signal(signal.SIGTERM)
    assert worker.wait_exit(10) == 0, worker.log_text()  # 10초 안에 종료 0
    assert config.exists() and (stack.worker_data / "left.json").exists()
    counter = Counter()
    try:
        again = spawn_worker(stack, iso, config, server_url=counter.url, register=False)
        assert again.wait_exit(60) == 0, again.log_text()
        assert counter.count == 0
    finally:
        counter.close()
    nothing_left(config, stack.worker_data)
