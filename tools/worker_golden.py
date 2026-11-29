#!/usr/bin/env python3
"""워커 와이어 · 디스크 골든을 녹화하거나 대조한다(M5u §4.1 · RW10).

진짜 `rcm serve` 와 이 체크아웃의 Python `rcm worker` 를 시나리오마다 새 임시 폴더에 띄우고, 서버
바로 앞의 녹화기(`tests/request_recorder.py`)가 서버에 닿은 요청을 적는다. 정규화와 대조 규칙은
`tests/worker_golden.py` 의 모듈 설명에 있다. 표준 라이브러리만 쓰고 네트워크는 127.0.0.1 뿐이다.

다시 녹화하는 순서(Python 워커의 와이어나 세션 폴더 파일을 바꾸는 PR 은 같은 PR 에서 — §4.10):

    ./.venv/bin/python tools/worker_golden.py --record            # 열한 시나리오 모두
    ./.venv/bin/python tools/worker_golden.py --record --scenario cancel
    git diff tests/golden/worker/                                 # 녹화 diff 가 리뷰 대상이다
    ./.venv/bin/python -m pytest tests/test_worker_golden_m5u.py -q

`--record` 는 줄 골든(`<시나리오>.jsonl`), 순서 골든(`sequence.json` 의 그 시나리오 칸), 디스크
골든(`disk/<상태>/`)을 쓴다. 쓰기 전에 버전 · 연결 · 횟수 규칙과 개인정보(§8, 이 머신의 홈 경로 ·
호스트 이름 · 사용자 이름 · 토큰 · 사설 IP)를 보고, 걸리면 그 시나리오를 쓰지 않고 종료 1 이다.

`--check` 는 녹화하지 않고 지금 워커를 골든 전부(줄 · 횟수 · 순서 · 디스크 바이트)와 대조해
차이를 찍는다(종료 0 같음 · 1 다름). slow 시험
`test_rw10_the_python_worker_still_matches_the_golden` 과 같은 `recording_problems` 를 쓴다.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

import worker_golden as wg  # noqa: E402

wg.python_path()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="worker_golden.py",
        description=(
            "Record or check the Python worker's wire and disk golden "
            "(tests/golden/worker/, M5u §4.1). Re-record in the same PR as any change to the "
            "worker's requests or session files, then review `git diff tests/golden/worker/`."
        ),
    )
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--record", action="store_true", help="run the scenarios and write the golden"
    )
    mode.add_argument("--check", action="store_true", help="run the scenarios and compare")
    ap.add_argument(
        "--scenario",
        action="append",
        choices=wg.SCENARIOS,
        help="only this scenario (repeatable; default: all)",
    )
    ap.add_argument("--keep", action="store_true", help="keep the scratch folders")
    args = ap.parse_args(argv)
    allowed = wg.load_allowed()
    failed = 0
    for name in args.scenario or wg.SCENARIOS:
        tmp = wg.scratch_dir()
        try:
            rec = wg.run_scenario(name, tmp)
        finally:
            if not args.keep:
                shutil.rmtree(tmp, ignore_errors=True)
        if args.record:
            problems = wg.version_problems(rec.records, rec.version)
            problems += wg.connection_problems(rec.records) + wg.rule_problems(rec.records)
            me = wg.this_machine()
            for file, text in wg.recording_texts(rec).items():
                hits = wg.private_hits(text, **me)
                problems += [f"{file}: {hit}" for hit in hits]  # mutcheck: m5u-record-skips-private
            if problems:
                print(f"{name}: not recorded — {'; '.join(problems)}", file=sys.stderr)
                failed += 1
                continue
            for path in wg.write_recording(rec):
                print(f"wrote {path.relative_to(wg.ROOT)}")
            continue
        # 줄 · 횟수 규칙 · 순서 · 디스크까지 — slow 시험과 같은 함수다
        problems = wg.recording_problems(rec, allowed)
        print(f"{name}: {'ok' if not problems else 'DIFFERS'}")
        for p in problems:
            print(f"  {p}")
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
