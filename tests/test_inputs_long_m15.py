"""M15 PR1 단위 시험 — 긴 입력 선언 `max_length`(명세 `docs/m15-workplan.md` §4.1).

구현보다 먼저 썼다(test-first). 행 ID: RQ2 · RQ33 · RQ34.

- RQ2: 선언 없는 입력은 지금처럼 256(`listing_json` 은 65536)이고, 새 서버 문서의 `max_length` 를
  읽은 클라이언트만 4096 을 보낸다. 키가 없는 옛 서버 문서는 보내기 전에 거절한다.
- RQ33: 잘못된 `max_length` 와 합 · `duration_key_inputs` 규칙은 설정 오류다.
- RQ34: `/api/status` 의 `presets[].inputs[].max_length` 가 실효 상한이고 클라이언트가 읽는다.

기준 커밋에서 빨간 까닭은 「`max_length` 를 아는 곳이 없다」 하나다. 설정 오류 시험은 `unknown key`
로 거절된 것을 통과로 치지 않는다.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from fake_rcm_http import FakeRcm
from remote_ci_monitor import SCHEMA_VERSION, __version__, cli
from remote_ci_monitor.client import preset_from_json
from remote_ci_monitor.config import ConfigError, load_server_config
from remote_ci_monitor.core.inputs import InputError, validate_inputs
from remote_ci_monitor.core.model import InputSpec, Preset
from remote_ci_monitor.core.status import preset_json

ROOT = Path(__file__).resolve().parents[1]
S = '"string"'

# ── 도우미 ───────────────────────────────────────────────────────────────────


def input_block(name: str, **keys: Any) -> str:
    """`[[presets.inputs]]` 하나. 값은 TOML 글자로 이미 적은 것(문자열은 따옴표 포함)."""
    lines = ["[[presets.inputs]]", f'name = "{name}"']
    lines += [f"{k} = {v}" for k, v in keys.items()]
    return "\n".join(lines) + "\n"


def preset_block(name: str, *inputs: str, extra: str = "") -> str:
    """`extra` 는 최상위 키라 `[[presets.inputs]]` 보다 앞에 온다."""
    return f'[[presets]]\nname = "{name}"\nargv = ["true"]\n{extra}' + "".join(inputs)


def write_config(tmp_path: Path, *presets: str) -> Path:
    path = tmp_path / "server.toml"
    path.write_text(f'[server]\ndata_dir = "{tmp_path / "data"}"\n\n' + "\n".join(presets))
    return path


def load(tmp_path: Path, *presets: str):
    return load_server_config(write_config(tmp_path, *presets), environ={})


def refused(tmp_path: Path, *presets: str) -> str:
    """설정 오류의 문장. 「모르는 키」로 거절된 것은 이 키를 아는 거절이 아니다."""
    with pytest.raises(ConfigError) as e:
        load(tmp_path, *presets)
    msg = str(e.value)
    assert "unknown key" not in msg, msg
    return msg


def chars(n: int) -> str:
    return "a" * n


# ── RQ2 ──────────────────────────────────────────────────────────────────────

OLD_INPUT_KEYS = {"name", "type", "choices", "default", "pattern", "description"}


def test_rq2_undeclared_input_keeps_256_and_listing_json_65536():
    preset = Preset(name="p", argv=("x",), inputs=(InputSpec("chunks"), InputSpec("listing_json")))
    base = {"chunks": "x", "listing_json": "x"}  # 기본값 없는 입력은 모두 준다
    assert validate_inputs(preset, {**base, "chunks": chars(256)})["chunks"] == chars(256)
    with pytest.raises(InputError) as e:
        validate_inputs(preset, {**base, "chunks": chars(257)})
    assert str(e.value) == "preset 'p' input 'chunks': value longer than 256 characters"
    long = validate_inputs(preset, {**base, "listing_json": chars(65536)})
    assert len(long["listing_json"]) == 65536
    with pytest.raises(InputError) as e:
        validate_inputs(preset, {**base, "listing_json": chars(65537)})
    assert str(e.value) == "preset 'p' input 'listing_json': value longer than 65536 characters"
    # 새 문서의 선언은 그 입력만 바꾼다 — 같은 프리셋의 다른 입력은 그대로다
    declared = preset_from_json(
        {
            "name": "p",
            "inputs": [
                {"name": "chunks", "type": "string", "max_length": 4096},
                {"name": "other", "type": "string", "max_length": 256},
            ],
        }
    )
    both = {"chunks": chars(4096), "other": "x"}
    assert validate_inputs(declared, both)["chunks"] == chars(4096)
    with pytest.raises(InputError) as e:
        validate_inputs(declared, {**both, "other": chars(257)})
    assert "value longer than 256 characters" in str(e.value)


def fake_status(input_doc: dict[str, Any]) -> dict[str, Any]:
    preset = {
        "name": "p",
        "description": "",
        "source_modes": ["git_ref"],
        "repo": "app",
        "inputs": [input_doc],
        "pool": "default",
        "pools": [],
        "placement": "pool",
        "checks": [],
        "concurrency_scope": "pool",
        "sample": True,
        "timeout_seconds": 1200,
    }
    return {
        "schema_version": 1,
        "generated_at": "2026-12-16T00:00:00Z",
        "display_timezone": "UTC",
        "server": {"lanes": 2, "workers": []},
        "presets": [preset],
        "pools": [{"name": "default", "queue": [], "recent": [], "medians": {}, "hosts": []}],
    }


@pytest.fixture
def fake(monkeypatch, tmp_path) -> Iterator[FakeRcm]:
    home = tmp_path / "home"
    home.mkdir()
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("HOME", str(home))
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "RCM_LABEL", "RCM_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    srv = FakeRcm()
    monkeypatch.setenv("RCM_SERVER", srv.url)
    monkeypatch.setenv("RCM_TOKEN", "t0ken-alice")
    srv.route("GET", "/api/health", {"ok": True, "version": __version__})
    srv.route("GET", "/api/whoami", {"name": "alice", "admin": False, "kind": "client"})
    srv.route(
        "POST",
        "/jobs",
        {"job_id": 1, "joined": False, "state": "queued", "sha": "a" * 40, "url": "http://x/#/1"},
    )
    yield srv
    srv.close()


def run_p(capsys, value: str) -> tuple[int, str]:
    try:
        code = cli.main(["run", "p", "--ref", "main", "--no-wait", "-f", f"chunks={value}"])
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 2
    return code, capsys.readouterr().err


def input_doc(**extra: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {"name": "chunks", "type": "string", "choices": None, "default": None}
    doc.update(pattern=None, description="", **extra)
    return doc


def test_rq2_old_server_document_without_max_length_refuses_before_sending(fake, capsys):
    old = input_doc()
    assert set(old) == OLD_INPUT_KEYS  # 기존 여섯 키만 — `max_length` 가 없는 옛 서버
    fake.route("GET", "/api/status", fake_status(old))
    code, err = run_p(capsys, chars(4096))
    assert code == 2, err
    assert "value longer than 256 characters" in err, err
    assert fake.calls("POST", "/jobs") == []


def test_rq2_new_document_lets_the_client_send_4096(fake, capsys):
    fake.route("GET", "/api/status", fake_status(input_doc(max_length=4096)))
    code, err = run_p(capsys, chars(4096))
    assert code == 0, err
    sent = fake.calls("POST", "/jobs")
    assert len(sent) == 1
    assert sent[0].body["inputs"] == {"chunks": chars(4096)}
    # 상한 넘는 값은 새 문서에서도 보내기 전에 거절한다
    code, err = run_p(capsys, chars(4097))
    assert code == 2 and "value longer than 4096 characters" in err, err
    assert len(fake.calls("POST", "/jobs")) == 1


def test_rq2_new_status_document_keeps_the_six_old_input_keys(tmp_path):
    cfg = load(tmp_path, preset_block("p", input_block("chunks", type=S, max_length=64)))
    doc = preset_json(cfg.preset("p"))["inputs"][0]
    assert set(doc) >= OLD_INPUT_KEYS  # 같음 검사가 아니다 — 키만 더한다
    assert doc["max_length"] == 64


# ── RQ33 ─────────────────────────────────────────────────────────────────────


def total_msg(n: int) -> str:
    return (
        f"preset 'p': its inputs may add up to {n} characters, more than 4096 "
        "(an input without max_length counts 256, listing_json 65536)"
    )


BAD_CASES = [
    # (id, 입력 조각들, 메시지에 들어갈 글들)
    ("zero", [input_block("c", type=S, max_length=0)], ["max_length must be between 1 and 4096"]),
    (
        "over",
        [input_block("c", type=S, max_length=4097)],
        ["max_length must be between 1 and 4096"],
    ),
    ("bool", [input_block("c", type=S, max_length="true")], ["max_length must be an integer"]),
    ("str", [input_block("c", type=S, max_length='"10"')], ["max_length must be an integer"]),
    (
        "choice",
        [input_block("mode", type='"choice"', choices='["a", "b"]', max_length=10)],
        ["'max_length' is only valid for type 'string'"],
    ),
    (
        "default-too-long",
        [input_block("c", type=S, default=f'"{chars(11)}"', max_length=10)],
        ["max_length"],
    ),
    (
        "sum-4097",
        [input_block("a", type=S, max_length=2048), input_block("b", type=S, max_length=2049)],
        [total_msg(4097)],
    ),
    (
        "undeclared-string-counts-256",
        [input_block("a", type=S, max_length=4096), input_block("b", type=S)],
        [total_msg(4352)],
    ),
    (
        "listing-json-counts-65536",
        [input_block("a", type=S, max_length=64), input_block("listing_json", type=S)],
        [total_msg(65600)],
    ),
    (
        "choice-counts-its-longest-option",
        [
            input_block("a", type=S, max_length=4090),
            input_block("mode", type='"choice"', choices='["ab", "abcdefg"]'),
        ],
        [total_msg(4097)],
    ),
]


@pytest.mark.parametrize(("case", "blocks", "wanted"), BAD_CASES, ids=[c[0] for c in BAD_CASES])
def test_rq33_bad_max_length_values_are_config_errors(tmp_path, case, blocks, wanted):
    msg = refused(tmp_path, preset_block("p", *blocks))
    assert "preset 'p'" in msg and "max_length" in msg, msg
    for text in wanted:
        assert text in msg, (text, msg)


def test_rq33_duration_key_inputs_may_not_name_a_long_input(tmp_path):
    msg = refused(
        tmp_path,
        preset_block(
            "p",
            input_block("chunks", type=S, max_length=300),
            extra='duration_key_inputs = ["chunks"]\n',
        ),
    )
    assert "preset 'p'" in msg and "duration_key_inputs" in msg, msg


def test_rq33_duration_key_inputs_may_name_an_input_of_256(tmp_path):
    cfg = load(
        tmp_path,
        preset_block(
            "p",
            input_block("chunks", type=S, max_length=256),
            extra='duration_key_inputs = ["chunks"]\n',
        ),
    )
    assert cfg.preset("p").inputs[0].max_length == 256


def test_rq33_good_max_length_values_load(tmp_path):
    cfg = load(
        tmp_path,
        preset_block("one", input_block("chunks", type=S, max_length=1)),
        preset_block("full", input_block("chunks", type=S, max_length=4096)),
        preset_block(
            "exactly",
            input_block("a", type=S, max_length=2048),
            input_block("b", type=S, max_length=2048),
        ),
        preset_block("wide", *(input_block(f"i{n:02d}", type=S) for n in range(20))),
    )
    assert cfg.preset("one").inputs[0].max_length == 1
    assert cfg.preset("full").inputs[0].max_length == 4096
    assert [i.max_length for i in cfg.preset("exactly").inputs] == [2048, 2048]
    # 선언이 하나도 없으면 합을 세지 않는다 — 20개(5120)여도 오늘처럼 로드된다
    assert all(i.max_length is None for i in cfg.preset("wide").inputs)


def test_rq33_choice_counts_its_longest_option_and_bool_int_count_zero(tmp_path):
    cfg = load(
        tmp_path,
        preset_block(
            "choice-fits",
            input_block("a", type=S, max_length=4090),
            input_block("mode", type='"choice"', choices='["ab", "abcdef"]'),
        ),
        preset_block(
            "bool-int-free",
            input_block("a", type=S, max_length=4096),
            input_block("flag", type='"bool"'),
            input_block("n", type='"int"'),
        ),
    )
    assert cfg.preset("choice-fits").inputs[0].max_length == 4090
    assert [i.type for i in cfg.preset("bool-int-free").inputs] == ["string", "bool", "int"]


def test_rq33_a_config_with_a_bad_total_fails_the_check_command(tmp_path):
    path = write_config(
        tmp_path,
        preset_block(
            "p", input_block("a", type=S, max_length=64), input_block("listing_json", type=S)
        ),
    )
    env = {"HOME": str(tmp_path), "PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin"}
    out = subprocess.run(
        [sys.executable, "-m", "remote_ci_monitor.cli", "check", "--config", str(path)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    text = out.stdout + out.stderr
    assert out.returncode != 0, text
    assert "65600" in text, text


# ── RQ34 ─────────────────────────────────────────────────────────────────────


def test_rq34_status_document_carries_the_effective_max_length(tmp_path):
    cfg = load(
        tmp_path,
        preset_block(
            "p",
            input_block("declared", type=S, max_length=100),
            input_block("plain", type=S),
            input_block("mode", type='"choice"', choices='["a", "bb"]'),
            input_block("flag", type='"bool"'),
            input_block("count", type='"int"'),
        ),
        preset_block("q", input_block("listing_json", type=S)),
    )
    assert SCHEMA_VERSION == 1
    p = preset_json(cfg.preset("p"))
    q = preset_json(cfg.preset("q"))
    assert [i["max_length"] for i in p["inputs"]] == [100, 256, 256, None, None]
    assert [i["max_length"] for i in q["inputs"]] == [65536]
    # 클라이언트가 같은 값을 읽는다(null → None). choice 의 256 은 실효 상한이라 그대로 읽힌다
    back = preset_from_json(p)
    assert [i.max_length for i in back.inputs] == [100, 256, 256, None, None]
    # bool · int 의 검사 결과는 기준 커밋 987732c9 와 같다
    full = {"declared": "x", "plain": "x", "mode": "a", "flag": "true", "count": "12"}
    got = validate_inputs(back, full)
    assert got["flag"] is True and got["count"] == 12
    with pytest.raises(InputError) as e:
        validate_inputs(back, {**full, "count": "x"})
    assert str(e.value) == "preset 'p' input 'count': expected an int, got 'x'"
    # 키가 없는 문서: 오늘 규칙(256 · listing_json 65536)
    for doc in (p, q):
        for i in doc["inputs"]:
            del i["max_length"]
    old_p = preset_from_json(p)
    assert all(i.max_length is None for i in old_p.inputs)
    with pytest.raises(InputError):
        validate_inputs(old_p, {**full, "declared": chars(257)})
    old_q = preset_from_json(q)
    ok = validate_inputs(old_q, {"listing_json": chars(65536)})
    assert len(ok["listing_json"]) == 65536
    with pytest.raises(InputError):
        validate_inputs(old_q, {"listing_json": chars(65537)})


def test_rq34_client_reads_only_positive_integers():
    def read(value: Any) -> int | None:
        doc = {"name": "p", "inputs": [{"name": "c", "type": "string", "max_length": value}]}
        return preset_from_json(doc).inputs[0].max_length

    for bad in (0, -1, "4096", True, None):
        assert read(bad) is None, bad
    assert read(4096) == 4096
