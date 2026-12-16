"""`rcm worker` 앞단을 「따라가기」 로 돌리는 시험용 진입점(M17 R3, WM80 · WM96).

    python rcmw_front_driver.py <기록 파일> -- <rcm worker 인자…>

진짜 `cli.main` 이 진짜 `worker_launch.run_front` 로 진짜 `rcmw.exe` 를 Job Object 안에서 띄운다.
달라지는 것은 둘이다. (1) 이 설치는 editable 이라 「서버 판이 바뀌면 드레인하고 다시 실행한다」 를
꺼 두므로(`cli._worker_follow_policy`) 그 정책만 켠다. rcmw 는 넘기기 문서의 `following` 으로 그
일을 한다. (2) 따라가기는 `execve` 로 다시 뜨는데, 시험은 그 자리에서 설치본을 새로 받을 수 없다.
그래서 `execve` 만 기록하는 가짜로 바꾼다. 앞단이 잠금을 놓고 `restarting` 표식을 쓴 **뒤**, 곧 새
앞단이 뜨기 전의 그 틈에 치우기의 「살아 있음」 판정(`leave_cleanup._check_workers`)을 한 번 부르고,
다시 실행할 명령과 틈의 모양을 기록 파일에 적는다. 시험이 그 명령을 그대로 실행해 새 앞단을 띄운다.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    record = Path(argv[0])
    assert argv[1] == "--", argv
    args = argv[2:]
    from remote_ci_monitor import cli, follow, leave_cleanup, worker_launch

    def execve(path: str, command: list[str], env: dict[str, str]) -> None:
        data = Path(args[args.index("--data") + 1])
        sessions = data / "worker-sessions"
        folders = [p for p in sessions.iterdir() if p.is_dir()] if sessions.is_dir() else []
        lines: list[str] = []
        state, held = leave_cleanup._check_workers(data, None, lines.append)
        for fd in held:  # 판정만 본다 — 잡은 잠금은 놓는다
            os.close(fd)
        marker = [(p / worker_launch.RESTARTING_FILE).is_file() for p in folders]
        record.write_text(
            json.dumps(
                {
                    "path": path,
                    "argv": command,
                    "stamp": env.get(follow.ENV_WORKER_RESTARTED_AT),
                    "pid": os.getpid(),
                    "cleanup_state": state,
                    "cleanup_lines": lines,
                    "markers": marker,
                }
            ),
            encoding="utf-8",
        )

    cli._worker_follow_policy = lambda state: (True, None)  # type: ignore[assignment]
    return int(cli._main(args, follow_enabled=False, execve=execve))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
