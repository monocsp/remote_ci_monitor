# M5x 작업 명세: 고아 판정과 첫 claim 의 경쟁 고침

> 이 문서는 M5x 의 작업 명세 1판이다. rcm-ci(PR 마다 macOS 한 대에서 도는 검사 잡)에서 가끔 빨개지는 시험 두 건을 조사했더니 두 시험 모두 워커 코드의 결함을 잡고 있었다. 이 계획은 그 결함 둘을 두 워커 구현(Python · Rust)에서 고치고, 결함을 `KeyError` 로 가리던 시험 도우미 하나를 고친다.
>
> 출처는 셋이다. 첫째는 2026-12-02 오너의 말이다. 둘째는 조사 보고서 `flaky-races-20261202.md` 다. 레포 밖 핸드오프 폴더에 있고 원인과 재현, 제안 패치를 담았다. 보고서의 값은 dev @ ad4b44e7 을 origin/dev 로 빨리감기(ff)한 트리에서 코드를 읽기만 하며 잰 것이다. 셋째는 scenario-author 가 쓴 시나리오 표 `scenarios-1.md` 다. 같은 핸드오프 폴더에 있고 XR1~XR30 행과 질문 Q1~Q6 을 담았다. scenario-author 는 고침안을 보지 않고 이 표를 썼다. §7 의 시나리오 표는 이 표에서 만들었고, 뺀 행은 §12 에 적었다.
>
> 오너의 말은 아래에 그대로 옮긴다.
>
> 1. 2026-12-02: 「그동안 흔들리는 시험 두 건 명세 작업 시작해」
> 2. 2026-12-02 (앞선 맥락): 「남은거 끝까지 진행해」, 「근데 그동안 니가 다른거 할 수 있는거아니야? 멀티에이전트로 말이야」
> 3. 상시 규칙(2026-12-01): 독립 일은 병렬 멀티에이전트, 개발은 dev-loop. 오너 결정은 위임됨 — 추천대로 조치하고 사후 보고(보고서에 결정 절). PyPI · Apple 서명 같은 공개 배포 제안 금지.
>
> 두 시험은 모두 `tests/test_e2e_worker_impl_m5u.py` 에 있다. `test_rw1_rw25_b_d_kill_9_and_the_other_implementation_takes_the_folder[ship]` 은 rcm-ci 잡 4621 에서 실패했다. `test_rw12_c_48_lanes_of_empty_claims_spread_and_status_never_503` 은 잡 4592 · 4613 · 4617 에서 실패했다. 이 문서는 앞의 것을 `[ship]` 시험, 뒤의 것을 RW12(c) 시험이라고 부른다.
>
> 결정 번호는 428 에서 시작해 444 까지 쓴다. 마지막으로 쓴 번호는 M5w 의 427 이다(`docs/m5w-workplan.md` §11). `docs/` 에는 `| 428 ` 부터 `| 439 ` 까지로 시작하는 결정 행이 없었다. m5r 에 「429 와 …」로 시작하는 줄이 하나 있지만 HTTP 코드를 말하는 문장이라 결정 행이 아니다. 440~444 도 같은 방법으로 찾았고 결정 행은 없었다(`docs/plans/web-queue-plain-korean-stall-rule.md:260` 의 `437` 은 표의 숫자 칸이라 결정 행이 아니다, 2026-12-02).
>
> 시나리오 접두어는 `XR` 이다. 2026-12-02 이 워크트리에서 `./.venv/bin/python tools/scenario_trace.py --prefix-usage XR` 을 돌린 결과는 「prefix XR: no test uses it — free for a new workplan」이었다. DB 는 v27 그대로이고(`src/remote_ci_monitor/store.py:88` `DB_VERSION = 27`) 이 계획은 DB 를 바꾸지 않는다.
>
> 코드 핀은 `7a1605b5a9c528cfe12aa29415b78a8f1f4593de` 다. dev 에서 v0.15.0 릴리스를 머지한 커밋(#333)이고, 이 워크트리의 `origin/dev` 도 같은 sha 였다(`git rev-parse origin/dev`). 이 문서에 적은 `file:line` 은 모두 이 sha 의 줄이다. 재료를 모은 리드는 `git fetch` 를 하지 않았다. 그래서 메인 세션이 명세 PR 을 열기 전에 `git fetch` 한 뒤 다시 본다. `origin/dev` 의 CHANGELOG `[Unreleased]` 는 비어 있고(`CHANGELOG.md:8-9`, 다음 줄이 `## [0.15.0] - 2026-12-02`) 형제 세션이 같은 문제에 답을 낸 흔적은 없다.

## 0. 한 줄

워커가 같은 머신과 데이터 폴더로 다시 뜨면, 앞 프로세스가 남긴 잡마다 그 프로세스 그룹이 사라졌는지 판정한다. 이 문서는 이 판정을 고아 판정(`judge_orphan`)이라고 부른다. 판정이 「확인됨」(CONFIRMED)이면 워커는 그 잡을 바로 닫는다. 「모름」(UNKNOWN)이면 그 그룹을 홀드한다. 다른 쪽에 넘기지 않고 잡아 둔 채 나중에 다시 확인한다는 뜻이다.

Python 과 Rust 두 구현의 고아 판정에는 방금 끝난 그룹을 「모름」으로 읽는 경쟁 창이 둘 있다. 창 (a) 는 리더가 `kill(0)` 과 `ps` 사이에 끝나 거둬진 경우다. 창 (b) 는 리더가 좀비로 남아 `killpg` 가 EPERM(권한 없음)을 돌려주는 경우다. 좀비는 끝났지만 부모가 아직 거두지 않은 프로세스다. 이 계획은 두 창을 닫는다. 고친 판정은 pid 와 그룹이 둘 다 ESRCH(그런 프로세스 없음)일 때만 「확인됨」을 낸다. 이 증거는 지금 코드가 「리더 없음 · 그룹 없음」을 확인됨으로 보는 코드(`remote_worker.py:1421-1425`)와 같다.

레인은 워커 하나가 동시에 잡을 받는 칸이고, claim 은 워커가 서버에 잡을 달라고 보내는 요청이다. 지금은 레인 48 개의 첫 claim 이 10 ms 안에 몰려 서버의 동시 요청 상한 32 를 넘고, 그 순간에는 `/api/status` 까지 503 을 돌려준다. 이 계획은 레인이 여럿인 워커가 시작할 때 레인 2..N 의 첫 claim 을 `[0, 1)` 초 안에 흩는다. 레인 1 은 지금처럼 바로 claim 한다.

e2e 시험(실제 서버와 워커를 띄워 끝까지 보는 시험)의 등록 대기 도우미 둘은 503 본문을 상태 문서로 읽어 `KeyError: 'server'` 를 냈다. 이 계획은 두 도우미가 상태 코드와 본문을 담은 실패를 내도록 바꾼다.

서버 · DB · 와이어 · CLI · 설정 · 종료 코드는 그대로다. PR 은 둘이다. PR1 은 고아 판정을 고치고, PR2 는 첫 claim 과 도우미를 고친다. 두 PR 은 물결 1 에서 함께 만들고, PR 검사 레인은 둘 다 full 을 추천한다.

## 1. 출처와 오너 결정

### 1.1 요구와 이 계획이 정하는 것

오너의 말과 in 파일(이 명세를 쓰라고 준 지시서 `P1-1-in.md`)이 요구한 것과, 이 계획이 그 요구에 답한 것이다.

| 요구(출처) | 이 계획 |
|---|---|
| 「흔들리는 시험 두 건 명세 작업 시작해」(오너 2026-12-02) — 시험 1: `[ship]` 교차 kill -9 | 시험이 잡은 것은 제품 결함이다: 감독 잡이 워커가 죽은 뒤 63 초 넘게 `running`. 판정 고침(결정 428 · 429 · 430). 시험의 30 초 한도는 그대로 |
| 같은 말 — 시험 2: RW12(c) 48 레인 | 시험이 잡은 것은 제품 결함이다: m5u RW12(c) 「48레인에서 `/api/status` 503 이 안 난다」를 시작 순간에 어김. 첫 claim 흩기(결정 434 · 435). 시험의 단언은 그대로 |
| in 파일 §3 (3) 시험 도우미가 503 본문을 상태 문서로 읽음 | 도우미가 200 이 아니면 바로 실패(결정 437, Q5) |
| in 파일 §3 「서버 쪽 고침은 대안으로 §4 에서 따져 보되 고르는 것은 결정 표의 추천으로」 | 서버 쪽 셋을 따져 버림(결정 444) |
| in 파일 §3 「PR 분할과 레인 추천 … full 레인 조건에 걸림 — 확인해서 적을 것」 | 두 PR 다 「concurrency, restart or signals」 조건 → full 추천(결정 440) |
| 상시 규칙 「오너 결정은 위임됨 — 추천대로 조치하고 사후 보고」 | §11 의 행은 모두 「추천(위임 · 사후 보고)」. 레인 행은 결정 페이지에 언제나 올린다(workplan §5) |

### 1.2 이미 정해진 것 (이 계획이 따르는 결정, 인용)

아래 결정과 문장은 이미 정해져 있다. 이 계획은 새로 묻지 않고 그대로 따른다.

- m5tb 결정 268: 「신원을 못 확인한 세션은 넘기지 않음(2차 Q-D, fail-closed)」, 「「확인됨」은 그룹 소멸까지 확인」(`docs/m5tb-workplan.md:2233`).
- m5tb 결정 327: 「리더 없는 살아 있는 그룹 · 읽기 실패 · `proc.json` 없음은 「모름」 → `unverified_sessions` 로 등록, `D.ok_at + G_J − m_J` 에 재확인」(`docs/m5tb-workplan.md:2252`).
- m5tb RL31 (b): 「리더(pid = pgid)가 죽고 멤버만 살아 있음」이면 모름이고 신호는 0 이다(`docs/m5tb-workplan.md:1852`).
- m5u RW1: 「`ps` 실패, 리더만 죽고 멤버가 산 그룹, `pgid` null 은 「모름」 … 산 그룹이 확인됨으로 읽혀 홀드가 풀리면 같은 일이 두 번 도는 길이라 그 경로는 0건」(`docs/m5u-workplan.md:1024`).
- m5u RW12 (c): 「빈 204 사이 쉬는 시간이 1초 이상 2초 미만의 지터라 같은 격자에 묶이지 않고 48레인에서 `/api/status` 503 이 안 난다」(`docs/m5u-workplan.md:1035`).
- m5u 결정 370(오너 Q8 (d), 2026-11-28): Rust 는 macOS arm64 만 배포하므로 Linux 증거를 낼 길이 없다(`docs/m5u-workplan.md:837-845`).
- M5f §15-C4: 지터 없는 1초 격자에서는 48레인의 첫 `/api/status` 가 503 이었다. 0~1초 지터를 넣자 128레인의 claim 503 이 406 건에서 36 건으로 줄었다(`docs/m5f-workplan.md:603`).
- 사용자 문서의 약속: 「A worker that is restarted on the same machine and data folder checks the jobs its last process left: a job whose process group is gone is closed at once」(`docs/configuration.md:1778-1779`). 이 계획은 그 약속을 되살리고 문서는 고치지 않는다(결정 441).
- AGENTS.md: 「Tests first. A fix ships with the test that was red before it. Never weaken a test to make a change pass.」

### 1.3 이 계획이 하지 않는 것

- 서버 코드 · `/api/status` · 세마포어 · `max_concurrent_requests` 기본값을 바꾸지 않는다(결정 444).
- 재확인 시각(`D.ok_at + G_J − m_J`, 결정 320 · 327)을 바꾸지 않는다.
- 감독자(`rust/rcmw/src/supervise.rs`, `src/remote_ci_monitor/job_supervisor.py`)를 바꾸지 않는다.
- 공유 신원 함수(`_pid_alive` · `_group_alive` · `process_start` · `ident::pid_alive` · `ident::group_alive` · `ident::process_start`)를 바꾸지 않는다(결정 431).
- 빈 204 뒤와 오류 뒤에 정상 상태에서 쉬는 지터(`_backoff` 의 `[base, 2·base)`)를 바꾸지 않는다.
- 시험 한도(`wait_state` 30 초)를 늘리지 않는다. 흔들리는 시험을 다시 돌리거나 격리하지도 않는다.
- Linux 실행 증거를 만들지 않는다(m5u 결정 370 그대로).
- 공개 배포(PyPI · Apple 서명)는 제안하지 않는다.

## 2. 범위

누가 무엇을 맡는지 적었다.

| 누구 | 무엇 |
|---|---|
| rcm (이 레포) | PR0 명세 · PR1 고아 판정(Python + Rust) · PR2 첫 claim 흩기(Python + Rust) + e2e 도우미 · 릴리스(버전은 메인 세션) |
| 메인 세션 | 결정 페이지, P4 부하 루프(XR16 · XR27), P5 live lane(XR32), 릴리스, dev→main 개인정보 점검 |
| 오너 | 승인(spec PR 머지), 운영 반영(큐가 빌 때). 운영 mac2 는 Rust 워커라 Rust 쪽 고침은 서버가 내주는 `rcmw` 바이너리를 새 판으로 놓아야 닿는다(m5u PR6 `worker_binaries_dir`, `docs/m5u-workplan.md:960`) |
| 다른 레포 | 없음 |

## 3. 실측과 코드 제약

### 3.1 코드 사실 (@ 7a1605b)

F 행은 코드에서 읽은 사실이고 모두 핀 `7a1605b5…` 의 줄이다. 다른 절은 이 표의 F 번호로 사실을 가리킨다.

| # | 사실 | 근거 | 설계에 주는 것 |
|---|---|---|---|
| F1 | `judge_orphan` 은 `_pid_alive(pgid)` 가 거짓이면 `_group_alive(pgid)` 를 보고, 그룹도 없으면 CONFIRMED, 그룹이 살면 로그 한 줄 + UNKNOWN | `src/remote_ci_monitor/remote_worker.py:1399` · `:1421-1425` | 「pid ESRCH + 그룹 ESRCH = 확인됨」은 이미 믿는 증거다 → (a) 창의 다시 보기가 같은 증거를 쓴다(결정 429) |
| F2 | 리더가 살아 있으면 `process_start(pgid)` 를 읽고, 기록이나 지금 값이 형식에 안 맞으면 `orphan #<N>: cannot verify process <pgid> — not touching it` 을 찍고 UNKNOWN | `remote_worker.py:1426-1429` | 창 (a): `:1421` 과 `:1426` 사이에 리더가 끝나 거둬지면 `ps -o lstart= -p <pid>` 가 종료 1 → None → UNKNOWN |
| F3 | 신원이 같으면 `os.killpg(pgid, SIGTERM)`. `ProcessLookupError` → CONFIRMED, `PermissionError` → 로그 없이 UNKNOWN | `remote_worker.py:1432-1437` | 창 (b): 그룹에 거두지 않은 좀비 리더만 남으면 macOS 의 `killpg` 가 EPERM(보고서 측정 M2) → 조용한 UNKNOWN. 로그도 없어 사람이 이유를 못 본다(결정 430 의 새 로그 줄) |
| F4 | SIGTERM 뒤 `while _group_alive(pgid) and < grace` → SIGKILL → 2 초 더 → 남았으면 `(still there)` + UNKNOWN | `remote_worker.py:1438-1454` (`gone_by = time.monotonic() + 2` 는 `:1446`) | 좀비만 남은 그룹은 `_group_alive` 가 참(EPERM → True, `:1306-1313`)이라 거둬질 때까지 기다린다. 거둬지면 확인됨 — 이 길은 이미 맞다(XR12 는 비회귀) |
| F5 | `_pid_alive`: `kill(pid, 0)` 의 EPERM 은 산 것 | `remote_worker.py:1296-1303` | 좀비 리더는 `_pid_alive` 참 → 창 (b) 는 신원 검사를 지나 `killpg` 에 닿는다 |
| F6 | `process_start` = Linux `/proc/<pid>/stat` 22번째 칸, 그 밖 `ps_start`. `ps_start` 는 `timeout=5`, `OSError` · `SubprocessError` 면 None(`:1273-1274`), 종료 코드가 0 이 아니거나 형식이 다르면 None(`:1276-1277`) | `remote_worker.py:1260-1285` | ps 시한 초과도 None 이다 → 산 리더 + None 은 계속 UNKNOWN 이어야 한다(XR5) |
| F7 | Rust `judge_orphan_with` 가 같은 모양: 리더 없음 `:191-196`, 신원 `:197-203`, 재사용 `:204-206`, `killpg` 실패는 `ESRCH → Confirmed`, `_ → Unknown`(`:207-213`), 기다림 `:214-230`. `GONE_WAIT_SECONDS = 2.0` | `rust/rcmw/src/session.rs:160-231` · `:33` | 두 창이 Rust 에도 같다 → 같은 고침 · 같은 로그 글(결정 429 · 430) |
| F8 | Rust 시험 주입 자리는 `start_of` 하나(`judge_orphan(...)` 는 `&ident::process_start` 를 넘김) | `session.rs:154-165` | EPERM 을 Rust 시험에서 만들 길이 없다(다른 uid 필요) → `send_group` 주입 자리를 더한다(결정 433) |
| F9 | `ident::pid_alive` · `ident::group_alive` 는 EPERM 을 산 것으로 | `rust/rcmw/src/ident.rs:145-165` | 공유 함수 — 바꾸면 러너 · 짝 상태가 같이 바뀐다(F10) |
| F10 | 공유 신원 함수를 쓰는 다른 곳: `pair_state.writer_alive` 가 `_pid_alive` · `process_start` 를 import(`src/remote_ci_monitor/pair_state.py:192-205`), Rust 러너가 `ident::group_alive`(`rust/rcmw/src/runner.rs:575-577`, 쓰임 `:985` · `:995` · `:1018-1021`) · `ident::pid_alive`(`:1197` 시험, `:1340`). Python 러너는 자기 사본 `_group_alive`(`src/remote_ci_monitor/runner.py:665-672`) | grep | 공유 함수는 그대로 두고 판정 안에서만 다시 본다(결정 431). scenario-author 의 XR17 · XR18 · Q6 이 필요 없어진다(§12) |
| F11 | 러너는 이미 「좀비 리더는 그룹에 남는다」를 안다: `_abandon` · `_reap_group` docstring, Rust `signal_group` 의 「그룹에 못 보내면(EPERM) 아직 안 거둔 프로세스에만」 | `runner.py:640-662` · `:675-684`, `rust/rcmw/src/runner.rs:562-573` | EPERM = 「좀비만 남은 그룹」이 레포의 기존 이해와 맞다. 그래도 진짜 권한 오류와 구별해야 해서 「사라질 때까지 기다림」으로 확인(결정 430) |
| F12 | `prepare_sessions` 가 죽은 세션의 잡마다 `judge_orphan` → 하나라도 확인 안 되면 로그 「dead session <8자>: process identity unknown — keeping its group held, checking again later」 + `unverified_sessions` | `remote_worker.py:2090-2137` (판정 `:2116-2118`, 로그 `:2122-2127`, 목록 `:2133`) | UNKNOWN 하나로 등록이 그 잡을 닫지 않는다 |
| F13 | 「모름」 잡은 `D.ok_at + self_stop_threshold(G, grace_J)` 에 재확인. 문턱 = `G − (15 + grace_J + 10)` | `remote_worker.py:2160-2179` · `:2290-2293` · `HEARTBEAT_DEADLINE_SECONDS = 15`(`:128`) · `SELF_STOP_SLACK_SECONDS = 10`(`:132`) | e2e 설정 `disconnect_grace_seconds = 90`(`tests/test_e2e_worker.py:95`) · `grace_seconds = 2`(`:89`) → 90 − 27 = 63 초 > 시험의 `wait_state(jid, TERMINAL, 30)`(`tests/test_e2e_worker_impl_m5u.py:673`). 재확인 시각은 그대로 두고(결정 320 · 327) 첫 판정을 고친다 |
| F14 | Rust 재확인도 같은 `session::judge_orphan` 을 부른다 | `rust/rcmw/src/worker.rs:2043-2083` | 판정만 고치면 재확인도 같이 고쳐진다(재확인 행을 따로 두지 않음) |
| F15 | 감독자(그룹 리더)는 부모가 죽으면 0.25 초 안에 알아채고 그룹을 내린 뒤 끝난다: Rust `watch_parent`(`rust/rcmw/src/supervise.rs:433`, 부름 `:494` · `:499`) · `members_left`(`:371`, 고리 `:504`). Python 감독자 `watch_parent`(`src/remote_ci_monitor/job_supervisor.py:182`) · `_members_left`(`:72`) | 보고서 §1 | `[ship]` 에서 새 워커의 판정과 감독자의 퇴장이 같은 순간에 겹친다 → 창 (a) · (b) 가 실제로 열린다. 감독자는 고치지 않는다 |
| F16 | Python `_lane_loop` 은 들어오자마자 claim 한다. 지터(`_backoff`, `[base, 2·base)`)는 빈 204 뒤(`:3227-3228`)와 오류 뒤(`:3180` · `:3211` · `:3214`)에만 | `remote_worker.py:3138-3146` · `:3148-3236`, `CLAIM_MIN_INTERVAL = 1.0`(`:87`) · `RETRY_WAIT_SECONDS = 2.0`(`:88`) | 첫 바퀴에는 지터가 없다 → 첫 claim 앞에 대기를 더한다(결정 434) |
| F17 | Rust `lane_loop` 도 같다: 바로 claim, `backoff` 는 오류 뒤(`:1290`) · 빈 204 뒤(`:1296-1297`) | `rust/rcmw/src/worker.rs:1213-1300` · `backoff` `:838-845` · `CLAIM_MIN_INTERVAL` `:223` · `RETRY_WAIT_SECONDS` `:225` | 같은 고침. `backoff` 의 xorshift 를 `rand01` 로 떼어 둘이 나눠 쓴다(결정 434) |
| F18 | 레인 스레드는 등록 · 측정 · 첫 heartbeat 뒤 한꺼번에 뜬다: Python `range(1, lanes + 1)` 스레드(`remote_worker.py:3826-3832`, 그 앞 `heartbeat_once()` `:3822`), Rust `for lane in 1..=self.h.lanes`(`worker.rs:2189-2195`, 그 앞 `heartbeat_guarded()` `:2182`) | 코드 | 첫 heartbeat 이 `paused` 를 먼저 싣는다(`remote_worker.py:2820`, `worker.rs:1078`) → 일시정지 중 시작하면 레인들이 첫 claim 대신 `wait(1.0)` 격자에 들어간다(`remote_worker.py:3161-3164`, `worker.rs:1225-1229`). 흩기를 고리 앞에 두면 각 레인의 위상이 그 격자에서도 남는다(결정 436) |
| F19 | 서버의 요청 세마포어: `self.slots = threading.BoundedSemaphore(max_concurrent_requests)`(`src/remote_ci_monitor/server.py:6927`), 못 잡으면 503 `too many concurrent requests`(`:5946-5949`). SSE 는 따로(`:5940` 앞) | `config.py:102` `max_concurrent_requests: int = 32` | `/api/status` 도 같은 32 칸을 쓴다 |
| F20 | long-poll claim 은 동시에 8 개까지 기다린다 | `src/remote_ci_monitor/remote_workers.py:82` `CLAIM_WAIT_SLOTS = 8` · `:413` | e2e `worker_claim_wait_seconds = 2`(`tests/test_e2e_worker.py:94`) — 8 칸이 2 초씩 잡히고 나머지 40 은 SQLite 쓰기에 줄을 선다 |
| F21 | 워커의 claim 503 은 이미 `[2, 4)` 초 뒤 다시 한다: Python `remote_worker.py:3210-3212`, Rust `worker.rs:1287-1290` | 코드 | 워커는 503 에서 스스로 회복한다 — 해가 되는 것은 같은 순간의 `/api/status` 503 이다 |
| F22 | RW12(c) 시험: `cross.spawn_impl("rust", url=rec.url, lanes=48, timeout=60)`(`tests/test_e2e_worker_impl_m5u.py:1044`) 안의 `wait_registered` 가 먼저 `/api/status` 를 읽고, 그 뒤 12 초 표본 · `assert set(codes) == {200}`(`:1054`) | 시험 `:1028-1075` | 표본이 등록 직후 시작 → 시작 몰림 창에 떨어진다 |
| F23 | 등록 대기 도우미 둘이 상태 코드를 안 본다: `WorkerProc.wait_registered`(`tests/test_e2e_worker.py:557-576`), `GWorker.wait_registered`(`tests/test_e2e_worker_grace_m5tb.py:138-156`) — `_, doc = self.server.get(...)` 뒤 `remote_lanes(doc)` 가 `doc["server"]["workers"]`(`tests/test_e2e_worker.py:392`) | 시험 코드 | 503 본문 `{"error": ...}` → `KeyError: 'server'`(잡 4613 · 4617). scenario-author 가 같은 꼴로 든 `tests/test_e2e_worker_m5q.py:148` 은 HTTP 가 아니라 `self.srv.store.get_worker` 를 읽는다 → 대상 아님(§12) |
| F24 | 다중 레인을 원격 워커로 실제로 띄우는 e2e 는 RW12(c) 하나. 다른 워커 e2e 는 모두 `--lanes 1`(`tests/test_e2e_worker.py:12` · `:535`, `tests/test_e2e_worker_m5q.py:123`, `tests/test_e2e_m5n.py:176`) | grep `--lanes` | 레인 1 을 그대로 두면 다른 e2e 의 시간은 안 바뀐다 |
| F25 | 레인 2 로 `RemoteWorker` 를 실제로 돌리는 단위 시험: `tests/test_worker_m5q_drain.py:619` · `:789` · `:846`(`rig.worker(lanes=2, once=True)` · `rig.start(lanes=2)`). `rand_fn` 을 주입하는 시험은 `tests/test_pairing_worker_e2e.py:577` · `tests/test_worker_client.py:553` 둘 | grep | 레인 2 가 최대 1 초 늦게 첫 claim → 이 셋의 시간 단언을 P2 가 확인(§9 R3) |
| F26 | Rust 시험이 `lane_loop` 을 직접 부를 때는 모두 레인 1(`worker.rs:3742` · `:3780` · `:3895` · `:3903`). Python 도 `_lane_loop(1)` 만(`tests/test_pairing_worker_e2e.py:592` · `:858`, `tests/test_worker_outbox_m5tb.py:1294`, `tests/test_worker_selfstop_m5tb.py:1196`) | grep | 레인 1 즉시 → 기존 시험 영향 없음 |
| F27 | cargo 시험은 `scenario_trace.py` 에 안 잡힌다(`tools/scenario_trace.py:22-25` · `:310-326`, `test_*.py` 만). m5u 는 pytest 래퍼가 접두어별 「N passed」 ≥ 기대 수를 단언(`tests/test_rust_session_m5u.py:28-33` · `:37-50`) | m5u F35 | Rust 행은 래퍼에 `xr` 접두어 묶음을 더하고 래퍼 이름에 태그 |
| F28 | 워커 로그 계약 RW34: `tests/vectors/worker/log_contract.json` + 스캐너가 `E2E_FILES` 다섯(`tests/test_worker_vectors_m5u.py:756-762`)의 로그 단언을 본다. `test_e2e_worker_impl_m5u.py` 는 그 다섯에 없다 | `tests/test_worker_vectors_m5u.py:741` · `:915` | 새 로그 줄을 그 다섯 파일에서 단언하면 벡터에 더해야 한다. XR13 의 「없음」 단언은 impl_m5u 파일이라 대상 아님 |
| F29 | e2e 서버 일시정지는 admin 의 `POST /pause` · `/resume`(`server.py:6291-6295`) | 코드 | XR28 의 수단 |
| F30 | 「좀비 리더가 그룹을 붙든다」는 이 레포에서 이미 두 번 고쳤다: `e316b7e1 fix(rust): 호스트 명령이 우두머리를 거두기 전에 그룹을 끝낸다`, `5733516e fix(rust): 프로브 우두머리를 끝낼 목록에서 뺀 뒤에 거둔다` | `git log origin/dev --grep=좀비` | edge-scope: 보고된 적 있음 → 좀비 행(XR10 · XR11 · XR12 · XR31)은 common |

### 3.2 실측

M 행은 조사 보고서 `flaky-races-20261202.md` 에서 옮긴 값이다. in 파일 §5 가 다시 재지 않아도 된다고 했으므로 이 계획은 다시 재지 않았다. 잰 방법은 행마다 적었다.

| # | 값 | 잰 방법 | 설계에 주는 것 |
|---|---|---|---|
| M1 | `[ship]` 시험: 부하에서 60 회 중 1 회 실패(같은 메시지 `job #1 is running`), 부하 없이 40 회 중 0 회 | 같은 시험 루프 둘(각 30 회) + 동시에 `pytest -n 8 tests/test_e2e_worker_grace_m5tb.py tests/test_e2e_worker.py`. 실패한 판의 Python 워커 로그: `orphan #1: cannot verify process 76593 — not touching it` → `dead session 9c9268d5: process identity unknown …` | 창 (a) 가 CI 실패의 원인. 부하 루프의 기준선(XR16) |
| M2 | 좀비 리더 → `unknown` 0.01 초, 로그 없음(창 b). `process_start` 를 「리더를 죽이고 거둔 뒤 읽기」로 바꿈 → `unknown` + `cannot verify process` 줄(창 a) | `judge_mech.py`(보고서 폴더, 워크트리 venv) — 결정적 | 두 창 모두 주입으로 결정적으로 재현된다 → 단위 시험이 고치기 전에 빨갛다(XR8 · XR10) |
| M3 | 제안 고침으로 두 창 모두 `confirmed`, 산 그룹 + `ps` 실패는 여전히 `unknown`(신호 0) | `judge_fixed.py` | 고침이 RL31(a) 를 깨지 않는다(XR5) |
| M4 | RW12(c) 측정 8 회: 6 회에서 첫 claim 일부가 503(판마다 17 · 0 · 0 · 2 · 2 · 14 · 2 · 5 개), 모두 첫 claim 뒤 0.01 초 안. 그 뒤 503 0. 첫 48 claim 이 8~18 ms 안에 도착. 1 회는 50 ms `/api/status` 폴링이 t = 0.01 초에 503 | `rw12_measure.py`, 시험 서버 포트 8890–8892, data_dir `~/.local/share/rcm-devtest-flaky`(지움) | 몰림은 시작 첫 바퀴에만 있다 → 첫 claim 만 흩으면 된다(결정 434) |
| M5 | RW12(c) 시험 전체 20 회 중 1 회 `KeyError: 'server'`(잡 4613 · 4617 과 같은 꼴), 머신 부하 평균 약 15 | 시험 루프 | XR27 기준선. 도우미가 503 을 KeyError 로 숨긴다(결정 437) |
| M6 | rcm-ci 실패 잡: 4621(`[ship]`, `tests/test_e2e_worker_impl_m5u.py:673`), 4592(`:1054` `[200, 503]`), 4613 · 4617(`tests/test_e2e_worker.py:392` KeyError) | 보고서 §1 · §2 | — |
| M7 | 정상 상태 지터의 효과(M5f): 128 레인 claim 503 406 → 36 | `docs/m5f-workplan.md:603` | 같은 지터를 첫 바퀴에도 |

### 3.3 재지 않은 것 (`—`)

아래 값은 재지 않았고 `—` 로 둔다. 그 값 대신 무엇으로 보는지를 오른쪽 열에 적었다.

| 값 | 왜 필요한가 | 무엇이 잴 것인가 |
|---|---|---|
| 흩기 뒤 시작 순간의 서버 동시 요청 최댓값 | 32 칸 안의 여유 | `—` — 서버 세마포어 수는 밖에서 안 보인다. 결과(503 0건)로 본다(XR19 · XR20 · XR27). 보고서도 「48 claims spread over 1 s against 24 free slots … has not been run」 |
| Python 48 레인 시작의 503 기준선 | XR27 Python 루프의 비교값 | `—` — Python 48 레인 e2e 가 지금 없다(F24). PR2 의 새 시험이 처음 잰다 |
| Linux 에서 좀비만 남은 그룹에 `killpg` 의 답 | 창 (b) 가 Linux 에도 있는가 | `—` — rcm-ci 는 macOS 한 대(m5u 결정 370). 고침은 ESRCH 만 믿으므로 어느 답이든 안전 쪽(§4.9) |
| 부하에서 launchd 가 좀비를 거두기까지 걸리는 시간 | EPERM 기다림 2 초가 충분한가 | `—` — 2 초를 넘으면 UNKNOWN → 재확인(오늘과 같은 결과, 더 나빠지지 않음) |
| 운영 워커의 레인 수 | 운영 영향 | `—` — in 파일에 없음. 레인 1 은 그대로라 운영 판단에 필요 없음 |

## 4. 설계

소절 제목에 그 소절이 기대는 결정 번호를 적었다.

### 4.1 고아 판정 창 (a): 신원 읽기 사이에 리더가 끝남 (결정 429)

고치는 곳은 Python `remote_worker.py:1427-1429` 의 UNKNOWN 앞과 Rust `session.rs:199-203` 의 Unknown 앞이다.

신원을 못 읽었으면 판정은 `_pid_alive(pgid)` 와 `_group_alive(pgid)` 를 한 번 더 본다. 둘 다 거짓(ESRCH)이면 CONFIRMED 를 돌려주고 로그는 쓰지 않는다. `:1425` 의 CONFIRMED 가 로그를 쓰지 않는 것과 같다. 둘 중 하나라도 참이면 지금처럼 `cannot verify process` 로그 한 줄을 쓰고 UNKNOWN 을 돌려준다.

다시 보는 사이에 pid 가 다른 프로세스에 재사용되면 `_pid_alive` 가 참이므로 UNKNOWN 이 나온다. 이쪽이 안전한 쪽이다. 리더만 끝나고 멤버가 살아 있으면 `_group_alive` 가 참이므로 역시 UNKNOWN 이다. 그래서 RL31 (b) 는 그대로 지켜진다(XR1 · XR2).

버린 안은 둘이다.

- `ps` 를 다시 읽는다. 같은 창이 다시 열린다.
- 신원을 못 읽으면 확인됨으로 본다. 산 그룹과 `ps` 실패가 겹친 경우까지 확인됨이 되어 RL31 (a) 와 m5u RW1 의 「그 경로는 0건」을 어긴다. 실패했을 때 열어 주는 쪽(fail-open)이다.

### 4.2 고아 판정 창 (b): 좀비 리더와 EPERM (결정 430 · 432 · 433)

고치는 곳은 Python `remote_worker.py:1436-1437` 과 Rust `session.rs:209-212` 다.

SIGTERM 을 보내는 `killpg` 가 EPERM 이면 판정은 `GONE_WAIT` 동안 0.05 초마다 `pid` 와 그룹이 둘 다 ESRCH 인지 본다. `GONE_WAIT` 는 2 초이고, Python 에서는 `:1446` 의 2, Rust 에서는 `GONE_WAIT_SECONDS` 다. 그 안에 둘 다 사라지면 CONFIRMED 를 돌려주고 로그는 쓰지 않는다. `:1434-1435` 의 ESRCH 길과 같다. 2 초 뒤에도 남아 있으면 아래 로그 한 줄을 새로 쓰고 UNKNOWN 을 돌려준다.

```
orphan #<N>: cannot signal process group <pgid> — not touching it
```

새 도우미의 이름은 Python `_gone_within(pgid, seconds)` 와 Rust `gone_within(pgid, seconds)`(session.rs 안)다. 2026-12-02 `git grep` 에서 이 이름은 0건이었고, 새 로그 글 「cannot signal process group」도 0건이었다. 두 구현은 이 로그 줄을 같은 바이트로 쓴다.

확인됨은 좀비가 거둬진 뒤에만 나온다. 좀비가 남아 있는 동안에는 CONFIRMED 가 나오지 않는다(XR31). m5tb 결정 268 의 「「확인됨」은 그룹 소멸까지 확인」을 그대로 따른다. 다른 uid 의 산 멤버 때문에 생긴 진짜 권한 오류라면 2 초 뒤에도 그룹이 남으므로 UNKNOWN 이 나온다(XR3 · XR4).

좀비 리더와 산 멤버가 함께 있는 그룹(Q2, XR6)은 오늘대로 다룬다. 좀비의 시작 문자열이 신원을 증명하고, 좀비가 pid 를 쥐는 동안에는 그 pid 가 재사용되지 않는다. 그래서 `killpg` 는 산 멤버에 닿아 성공하고, 판정은 그룹을 멈춘 뒤 확인됨을 낸다(결정 432).

Rust 시험에서 EPERM 을 진짜로 만들려면 다른 uid 가 필요하다(root). 그래서 `judge_orphan_with` 에 그룹 신호 매개변수 `send_group` 을 더하고 시험은 이 매개변수로 EPERM 을 주입한다. `judge_orphan` 은 여기에 `libc::killpg` 를 넘긴다. `send_group` 이라는 이름도 `git grep` 0건이다(결정 433).

버린 안은 넷이다.

- EPERM 이면 바로 CONFIRMED 를 낸다. 진짜 권한 오류에서 산 그룹을 확인됨으로 읽는 fail-open 이고, XR3 가 이 안을 막는다.
- `ps -o stat=` 으로 좀비를 알아보고 「좀비만 남은 그룹 = 없는 그룹」으로 본다. 새 `ps` 호출과 `Z` 판정이 필요하고, 「그룹 소멸까지 확인」과 다르다.
- 기다림을 `grace_seconds`(기본 10) + 2 로 둔다. 진짜 EPERM 이면 등록이 잡마다 최대 12 초 늦어진다. 이 계획의 2 초는 SIGKILL 뒤 기다림과 같은 값이다.
- 재확인을 2 초 뒤로 당긴다. 결정 320 · 327 의 일정을 바꾸고, 좁은 finish 를 더 일찍 보낸다.

### 4.3 공유 신원 함수는 그대로 (결정 431)

Python 의 `_pid_alive` · `_group_alive` · `process_start` 와 Rust 의 `ident::pid_alive` · `ident::group_alive` · `ident::process_start` 는 바꾸지 않는다. PR1 이 맡는 파일(owns)에 `ident.rs` 는 없다.

`pair_state.writer_alive`(`rcm worker --check` · `rcm doctor`)와 Rust 러너의 그룹 확인이 같은 함수를 쓰기 때문이다(F10). 그래서 다시 보기는 고아 판정 안에서만 한다. 이 결정에 따라 scenario-author 의 XR17(짝 상태) · XR18(러너 그룹 확인) · Q6 은 바뀔 것이 없어 뺐다(§12).

버린 안은 공유 함수가 좀비를 죽은 것으로 보게 하는 것이다. 그렇게 하면 러너와 짝 상태가 쓰는 뜻이 바뀌고 `ps` 호출이 늘어난다.

### 4.4 첫 claim 흩기 (결정 434 · 435 · 436)

고치는 곳은 Python `_lane_loop` 의 `while` 앞(`remote_worker.py:3148-3149`)과 Rust `lane_loop` 의 `while` 앞(`worker.rs:1213-1214`)이다.

레인 1 은 바로 고리에 들어간다. 레인 k ≥ 2 는 `r × CLAIM_MIN_INTERVAL` 을 `stopping.wait` 로 한 번 기다린 뒤 고리에 들어간다. r 은 [0, 1) 의 난수이고 지금의 지터와 같은 난수원에서 뽑는다. 기다리는 동안 정지가 켜지면 레인은 claim 없이 끝난다.

새 이름은 셋이다. Python 메서드 `RemoteWorker._first_claim_delay(lane) -> float` 는 `self.rand_fn` 을 쓴다. `rand_fn` 은 이미 주입할 수 있다(`remote_worker.py:1576` · `:1608`). Rust 에는 순수 함수 `first_claim_delay(lane: u32, r: f64) -> f64` 와 `Worker::rand01(&self) -> f64` 를 둔다. `rand01` 은 지금 `backoff` 안에 있는 xorshift 를 떼어 낸 것이고, 고친 뒤의 `backoff` 는 `base + rand01() * base` 다. `first_claim_delay` · `_first_claim_delay` · `rand01` 은 `git grep` 에서 0건이었다.

흩는 폭은 `CLAIM_MIN_INTERVAL`(1.0 초)이다. 새 상수나 설정 키는 없다(결정 435).

흩기는 고리 앞에 있다. 그래서 `finishing` · 드레인 · 열린 큐 · `paused` 검사는 흩기 뒤 첫 바퀴에서 그대로 돈다(XR25). 일시정지 중에 시작한 레인은 흩어진 위상을 지닌 채 `wait(1.0)` 격자를 돌고, 해제된 뒤에도 흩어져 있다(결정 436, F18).

레인 번호로 정한 고정 간격(`(k−1)/N` 초)은 쓰지 않는다. 머신을 재부팅해 여러 워커가 같은 순간에 시작해도, 난수로 흩으면 같은 격자에 묶이지 않는다.

버린 안은 넷이다.

- 시험만 고친다. 도우미가 503 을 「아직」으로 보고 표본을 첫 claim 들 뒤에 시작하는 안이다. RW12(c) 의 글을 「정상 상태에서만」으로 좁히게 된다.
- 레인 번호로 정한 고정 간격.
- 2 초 폭. 첫 잡이 더 늦게 돈다.
- 새 설정 키. 얼리는 계약이 늘어난다.

### 4.5 서버 쪽 대안과 버린 이유 (결정 444)

in 파일 §3 은 서버 쪽 고침을 대안으로 따져 보라고 했다. 아래 셋을 따졌고 모두 버렸다.

| 안 | 버린 이유 |
|---|---|
| S1 `/api/status` 에 따로 칸(세마포어 분리 · 예약) | 원인은 클라이언트의 몰림. `/api/status` 만 지키면 워커 claim 503 은 남아 첫 잡이 `[2, 4)` 초 늦게 돈다. 서버 동작 변경이라 서버 · 문서 · 시험이 늘어남 |
| S2 `max_concurrent_requests` 기본값 올리기 | 얼린 설정 기본값 변경. 레인 64(최대) 워커 둘이면 다시 넘는다 |
| S3 서버가 claim 답을 늦춰 흩기 | 늦추는 동안 칸을 더 오래 쥔다 — 더 나빠짐 |

### 4.6 e2e 등록 대기 도우미 (결정 437)

`WorkerProc.wait_registered`(`tests/test_e2e_worker.py:557`)와 `GWorker.wait_registered`(`tests/test_e2e_worker_grace_m5tb.py:138`)는 `/api/status` 가 200 이 아니면 그 자리에서 `AssertionError` 를 낸다. 메시지에는 상태 코드와 본문을 싣는다. 연결 실패(`OSError`)는 지금처럼 「아직」으로 본다.

버린 안은 둘이다. 200 이 아닐 때 「아직」으로 보고 다시 묻는 안은 RW12(c) 의 위반을 숨긴다. 지금 그대로 두면 `KeyError: 'server'` 만 남아 원인이 보이지 않는다.

`tests/test_e2e_worker_m5q.py:148` 은 HTTP 를 읽지 않으므로 대상이 아니다(F23).

### 4.7 얼리는 계약

머지한 뒤에는 바꾸지 않는 계약이다. 이 계획은 이 계약을 바꾸지 않는다. 더하는 것은 워커 로그 줄 하나이고, 와이어에서는 레인 2..N 의 첫 claim 시각만 0~1 초 늦어진다.

| 계약 | 상태 |
|---|---|
| `/api/status` `schema_version` | 그대로(서버 코드 안 바뀜) |
| DB 버전 · 마이그레이션 | v27 그대로(`store.py:88`) |
| 와이어(워커 프로토콜 2 · 요청/응답 본문 · health 키) | 그대로. claim 요청 모양 · 순서 그대로, 레인 2..N 의 첫 claim 시각만 0~1 초 늦음 |
| 종료 코드 | 그대로 |
| CLI 명령 · 플래그 | 그대로 |
| 설정 키 | 그대로(결정 435) |
| 워커 로그 줄 | 하나 더함: `orphan #<N>: cannot signal process group <pgid> — not touching it`(두 구현 같은 바이트). `log_contract.json` 에는 `E2E_FILES` 다섯에서 단언할 때만 더한다(F28) |

### 4.8 문서 (결정 441)

`CHANGELOG.md` `[Unreleased]` 의 `### Fixed` 에 두 줄을 더한다. PR1 과 PR2 가 한 줄씩 쓴다.

사용자 문서는 고치지 않는다. `docs/configuration.md:1778-1779` 가 이미 「a job whose process group is gone is closed at once」를 약속하고 있고, 이번 고침은 그 약속을 되살린다. 흩기는 `docs/` 에 지터 설명이 없고(`git grep -n 'jitter' docs/configuration.md docs/operating.md docs/usage.md` 0건) 늦어지는 시간도 1 초 미만이다.

버린 안은 `lanes` 키 설명에 한 줄을 더하는 것이다. 사용자가 볼 차이가 1 초 미만이다.

### 4.9 Linux (결정 442)

rcm-ci 는 macOS 한 대에서 돈다(m5u 결정 370). 주입으로 만드는 시험(XR1 · XR2 · XR3 · XR4 · XR8 · XR9)은 OS 와 무관하다. 실제 좀비를 쓰는 시험(XR6 · XR10 · XR11 · XR12 · XR31)은 macOS 에서만 돈다.

Linux 에서 좀비만 남은 그룹에 `killpg` 가 무엇을 돌려주는지는 재지 않았다(`—`, §3.3). 고침은 「pid · 그룹 ESRCH」만 믿으므로 Linux 에서 EPERM 이 나지 않아도 결과는 같다. 그때는 신호가 성공해 F4 의 기다림으로 들어가고, 좀비가 거둬지면 확인됨이 된다.

Linux 의 Python 워커에도 같은 고침이 들어간다.

## 5. 작업 분할과 병렬

PR0 은 이 명세 PR 이다. PR0 의 PLAN 편집은 마지막 격리 라운드가 끝난 뒤 마지막 커밋으로 넣는다. PR0 이 고칠 줄은 아래와 같다.

| # | 파일:줄 | 지금 | 바꿀 것 |
|---|---|---|---|
| E1 | `PLAN.md:1` · 머리 판 줄(`:17` 다음) | 「(v2.16, 2026-12-01)」 | 다음 판 번호 · 날짜, 머리 인용에 M5x 한 줄(명세 `docs/m5x-workplan.md` · 결정 428~444 · DB v27 그대로) |
| E2 | `PLAN.md` 「마일스톤과 완료 기준」 M5w 줄(`:642`) 다음 | 없음 | 「M5x — 고아 판정 · 첫 claim 경쟁 고침(계획 2026-12-02, 명세 `docs/m5x-workplan.md` · 결정 428~444)」 한 줄 |
| E3 | `PLAN.md:766` 결정 번호 안내 문단 | 「… 394~427 은 M5w 명세 `docs/m5w-workplan.md` §11 에 있다. 옛 번호는 다시 쓰지 않는다.」 | 「옛 번호는」 앞에 「428~444 는 M5x 명세 `docs/m5x-workplan.md` §11 에 있다.」 |

PR 마다 맡는 일과 파일, 레인 추천은 아래 표에 있다.

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 함께 도는 PR | owns | shared | 머지 순서 | lane(추천 · 이유) |
|---|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m5x-orphan-check-and-first-claim-races-workplan`(이 PR) | 이 명세 + E1~E3(마지막 커밋) | — | 0 | — | `docs/m5x-workplan.md` | `PLAN.md` | 1 | — (명세 PR) |
| PR1 | `fix/worker-orphan-check-confirms-a-group-that-just-ended` | Python `judge_orphan` 창 (a) · (b) + `_gone_within` + 새 로그 줄, Rust `judge_orphan_with` 같은 고침 + `gone_within` + `send_group` 주입 자리, 단위(XR1 · XR3 · XR5 · XR6 · XR8 · XR10 · XR12 · XR31 Python), cargo(XR2 · XR4 · XR9 · XR11 · XR12 · XR31 Rust) + 래퍼, FLIPS e2e 태그 · 로그 단언(XR13 · XR14 · XR15), 변이 8, CHANGELOG 한 줄 | PR0 머지 | 1 | PR2 | `rust/rcmw/src/session.rs`, `tests/test_worker_orphan_m5x.py`(새), `tests/test_rust_session_m5u.py` | `src/remote_ci_monitor/remote_worker.py`(`judge_orphan` · `_gone_within` 만), `tests/test_e2e_worker_impl_m5u.py`(FLIPS 시험의 태그 · 단언만), `scripts/mutcheck.py`, `CHANGELOG.md` | 2 · 3(PR2 와 아무 순서) | full — 신호 · 재시작(고아 SIGTERM/SIGKILL, kill -9 뒤 재시작) 조건. P4 부하 루프 XR16, P5 live lane XR32 |
| PR2 | `fix/worker-spread-first-claims-across-lanes` | Python `_first_claim_delay` + `_lane_loop` 앞 대기, Rust `rand01` · `first_claim_delay` + `lane_loop` 앞 대기, 단위 · cargo(XR22 · XR33 · XR24 · XR25) + 래퍼, 48 레인 e2e 두 구현(XR19 · XR20 · XR23 · XR28), 도우미 둘(XR29), 기존 지터 시험 태그(XR26), 변이 4, CHANGELOG 한 줄 | PR0 머지 | 1 | PR1 | `rust/rcmw/src/worker.rs`, `tests/test_worker_first_claim_m5x.py`(새), `tests/test_e2e_wait_registered_m5x.py`(새), `tests/test_rust_worker_m5u.py`, `tests/test_e2e_worker.py`(`WorkerProc.wait_registered` 만), `tests/test_e2e_worker_grace_m5tb.py`(`GWorker.wait_registered` 만), `tests/test_worker_client.py` · `tests/test_cli_worker.py`(XR26 태그 주석만) | `src/remote_ci_monitor/remote_worker.py`(`_lane_loop` · `_first_claim_delay` 만), `tests/test_e2e_worker_impl_m5u.py`(새 시험 · RW12(c) 태그만), `scripts/mutcheck.py`, `CHANGELOG.md` | 2 · 3(PR1 과 아무 순서) | full — 동시성(claim) 조건. P4 부하 루프 XR27 |
| 릴리스 | — | 버전은 메인 세션 → dev → main(§8) → 태그. 운영 반영은 오너, Rust 바이너리 새 판 놓기 포함 | PR1 · PR2 머지 | — | — | — | — | 4 | — |

머지 순서는 아래 한 줄이 정본이다.

PR0 → PR1 · PR2(서로 아무 순서. 나중 것은 dev 를 받은 뒤 머지) → 릴리스

겹치는 파일은 아래와 같다.

| 파일 | PR1 | PR2 | 규칙 |
|---|---|---|---|
| `src/remote_ci_monitor/remote_worker.py` | `judge_orphan`(`:1399-1454`) + 새 `_gone_within` | `_lane_loop`(`:3148`) + 새 `_first_claim_delay` | 함수가 1700 줄 떨어져 있다. 서로의 함수를 건드리지 않는다 |
| `tests/test_e2e_worker_impl_m5u.py` | FLIPS 시험(`:657-692`)의 태그 주석 · 로그 단언 | 새 48 레인 시험 덧붙이기 · RW12(c)(`:1028`) 태그 주석 | 덧붙이기 |
| `scripts/mutcheck.py` · `CHANGELOG.md` | 덧붙이기 | 덧붙이기 | registry · add-only |
| `rust/rcmw/src/session.rs` | 고침 | — | PR1 만 |
| `rust/rcmw/src/worker.rs` | — | 고침 | PR2 만 |
| `rust/rcmw/src/ident.rs` | — | — | 아무도 안 고침(결정 431) |

두 PR 의 묶음 경로가 겹치지 않는지는 `tools/dev_batch.py` 로 확인한다. 이때 shared 파일은 덧붙이기만 한다(add-only)고 선언한다.

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 1판 · 시나리오 추적(`tools/scenario_trace.py docs/m5x-workplan.md`) | PR0 | — | [ ] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 반영 | PR0 | 0 | [ ] |
| 2 | 결정 페이지: 레인(결정 440) · Q1(결정 439) · Q2(결정 432) · Q3(결정 438) · Q5(결정 437), 나머지는 §11 추천 사후 보고 | — | 1 | [ ] |
| 3 | PR0 마지막 커밋: PLAN.md E1~E3 | PR0 | 1 · 2 | [ ] |
| 4 | PR0 머지 | PR0 | 3 | [ ] |
| 5 | PR1 Python 판정 고침 + 단위(XR1 · XR3 · XR5 · XR6 · XR8 · XR10 · XR12 · XR31) | PR1 | 4 | [ ] |
| 6 | PR1 Rust 판정 고침 + `send_group` + cargo · 래퍼(XR2 · XR4 · XR9 · XR11 · XR12 · XR31) | PR1 | 4 | [ ] |
| 7 | PR1 FLIPS e2e 태그 · 로그 단언(XR13 · XR14 · XR15) | PR1 | 5 · 6 | [ ] |
| 8 | PR1 P4 부하 루프 XR16 · P5 live lane XR32 | PR1 | 7 | [ ] |
| 9 | PR2 Python 흩기 + 단위(XR22 · XR33 · XR24 · XR25) | PR2 | 4 | [ ] |
| 10 | PR2 Rust 흩기 + cargo · 래퍼(XR22 · XR33 · XR24 · XR25) | PR2 | 4 | [ ] |
| 11 | PR2 48 레인 e2e 두 구현(XR19 · XR20 · XR23 · XR28) · 도우미(XR29) · 지터 태그(XR26) | PR2 | 9 · 10 | [ ] |
| 12 | PR2 P4 부하 루프 XR27 | PR2 | 11 | [ ] |
| 13 | 변이(§7.2)가 PR 마다 들어갔고 빨개지는지(XR30) | PR1 · PR2 | 5~11 | [ ] |
| 14 | 기존 RL15 · RL31 · RW12(c) · FLIPS 시험의 단언이 diff 에서 약해지지 않았는지(P3 확인 항목, §12 의 XR7) | PR1 · PR2 | — | [ ] |
| 15 | 레인 2 rig 시험 시간(`tests/test_worker_m5q_drain.py:619` · `:789` · `:846`) 확인(§9 R3) | PR2 | 9 | [ ] |
| 16 | CHANGELOG `Fixed` 두 줄 | PR1 · PR2 | — | [ ] |
| 17 | 릴리스 여부(메인 세션) · dev→main 개인정보 점검(§8) · 태그 | 릴리스 | 8 · 12 · 13 | [ ] |
| 18 | 운영 반영(오너, 큐가 빌 때, `rcmw` 새 판 바이너리 먼저) | — | 17 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

scenario-author 의 표(XR1~XR30)에서 만들었다. 뺀 행 XR7 · XR17 · XR18 · XR21 과 고친 행, 새로 더한 행 XR31 · XR32 · XR33 은 §12 에 적었다. 「출처 · 축」 칸의 「기대 A」 · 「기대 B」 · 「기대 C」 는 scenario-author 에게 준 기대 동작 세 문단이다. A: 워커가 죽고(kill -9) 같은 data_dir 로 새 워커(같은 구현이든 다른 구현이든)가 뜰 때, 고아의 프로세스 그룹이 실제로 끝났으면(검사 중에 리더가 끝났거나 거두지 않은 좀비로만 남았어도) 판정이 바로 나서 잡이 시험의 대기 안에 끝 상태에 닿는다. 신원을 확인할 수 없는 산 그룹에는 여전히 신호를 보내지 않는다. 두 구현, 감독 잡과 일반 잡 모두. B: 레인이 많은(48) 워커가 뜰 때 레인들의 첫 claim 이 서버 동시 요청 상한(32)을 넘지 않아 시작 때 `/api/status` 와 claim 이 503 을 내지 않는다(RW12 (c) 글자대로). 레인 하나짜리 워커는 눈에 띄게 느려지지 않고, 빈 답 뒤의 정상 상태 지터는 그대로다. 두 구현 모두. C: 등록을 기다리는 e2e 도우미가 503 본문을 상태 문서로 읽는 것(KeyError `'server'`) — 상태 코드를 알리게 할지 따진다.

「어디서」 칸에 (live) 를 단 행은 메인 세션이 시험 서버에서 돌린다. XR16 · XR27 은 P4 부하 루프에서, XR32 는 P5 live lane 에서 증명한다.

<!-- scenario-prefix: XR -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| XR1 | [기대 A · RL31 (b) · 안전] Python 판정: 리더가 `_pid_alive` 뒤 `process_start` 전에 끝나 거둬졌고 같은 그룹에 산 멤버가 남는다 | UNKNOWN. `os.killpg` 의 SIGTERM · SIGKILL 호출 0회, 멤버는 판정 뒤에도 산다(`os.kill(member, 0)` 성공), 로그에 `orphan #<N>: cannot verify process <pgid> — not touching it` 한 줄 | 단위 `tests/test_worker_orphan_m5x.py` — `rw.process_start` 를 「리더만 SIGKILL · waitpid 한 뒤 None」으로 바꾸고 `os.killpg` 를 감시 | PR1 |
| XR2 | [기대 A · RL31 (b) · 안전] Rust 판정: XR1 과 같은 순간 | `Verdict::Unknown`. 주입한 `send_group` 호출 0회, 멤버 산 채, 같은 로그 한 줄 | cargo `session::tests::xr2_…`(`judge_orphan_with` 의 `start_of` 가 리더만 죽이고 거둔 뒤 None) · 래퍼 `tests/test_rust_session_m5u.py` | PR1 |
| XR3 | [기대 A · 안전 · 되돌릴 수 없음(산 그룹을 확인됨으로)] Python 판정: 신원이 맞는 산 리더 + 산 멤버인데 SIGTERM 의 `killpg` 가 EPERM | UNKNOWN 이 SIGTERM 시도 뒤 2.0 초 이상 3.0 초 미만에 돌아온다. 멤버 산 채, 로그 `orphan #<N>: cannot signal process group <pgid> — not touching it` 한 줄 | 단위: `os.killpg` 가 SIGTERM 에만 `PermissionError`(신호 0 은 진짜로), 그룹에 진짜 `sleep` 멤버 | PR1 |
| XR4 | [기대 A · 안전] Rust 판정: XR3 과 같다 | `Verdict::Unknown` 이 2.0 초 이상 3.0 초 미만에, 멤버 산 채, 같은 로그 한 줄 | cargo — `send_group` 이 SIGTERM 에 EPERM | PR1 |
| XR5 | [기대 A · RL31 (a) · 부하] 리더가 판정 내내 살고 `proc.json` 의 start 는 맞는데 지금 신원을 못 읽는다(`ps` 실패 · 5 초 시한 초과 · `/proc` 못 읽음 — 모두 `process_start` 가 None) | UNKNOWN. 신호 0, `cannot verify process` 한 줄, 리더 산 채 | py 단위 새 시험(`process_start` → None, 로그 단언 포함) · cargo 기존 `rl31_a_live_group_whose_start_ps_cannot_read_is_unknown`(`session.rs:1245`, 래퍼에 태그 주석) | PR1 |
| XR6 | [Q2 · 결정 432] 리더가 거두지 않은 좀비이고 같은 그룹에 산 멤버가 있다. 시험이 판정 시작 0.3 초 뒤 리더를 거둔다 | 오늘과 같다: SIGTERM 이 그룹에 가 멤버가 끝나고 CONFIRMED, 로그 `orphan #<N>: stopped process group <pgid>`(`(still there)` 없음) | py 단위 + cargo(실제 좀비) | PR1 |
| XR8 | [기대 A 첫 문장 · 고침] Python 판정: 리더가 `process_start` 가 None 을 돌려주기 직전에 끝나 거둬졌고 그룹이 비었다 | CONFIRMED. `os.killpg` SIGTERM · SIGKILL 0회, 로그에 `cannot verify process` 줄 없음 | 단위(XR1 과 같은 주입, 멤버 없음 — 보고서 `judge_mech.py` 방식) | PR1 |
| XR9 | [기대 A · 고침] Rust 판정: XR8 과 같다 | `Verdict::Confirmed`, `send_group` 0회, `cannot verify` 줄 없음 | cargo `start_of` 주입 | PR1 |
| XR10 | [기대 A · 좀비 리더 · 고침] Python 판정: 리더가 거두지 않은 좀비이고 다른 멤버가 없다. `grace_seconds=30` 으로 부르고 시험이 판정 시작 0.3 초 뒤 좀비를 거둔다 | CONFIRMED 가 거둔 뒤에(거두기 전에는 돌아오지 않는다) 거둔 때부터 1.0 초 안에 돌아온다. 로그에 `not touching it` 줄 없음 | 단위(실제 좀비 — macOS 에서 `killpg` EPERM 길) | PR1 |
| XR11 | [기대 A · 고침] Rust 판정: XR10 과 같다 | XR10 과 같은 시각 범위의 `Verdict::Confirmed`, `not touching it` 줄 없음 | cargo(실제 좀비) | PR1 |
| XR12 | [기대 A · 비회귀] 판정이 SIGTERM 을 보낸 뒤 리더가 끝나 좀비로 남고(멤버 없음) 시험이 리더가 끝난 0.3 초 뒤 거둔다. 두 구현 | CONFIRMED 가 SIGTERM 뒤 5 초 안(grace 30 보다 앞)에, 로그 `orphan #<N>: stopped process group <pgid>` 이고 `(still there)` 없음 | py 단위 + cargo | PR1 |
| XR13 | [기대 A · m5u RW1 · RW25 (b) · Rust→Python · 감독 잡] `ship` 잡을 쥔 Rust 워커를 `kill -9` 하고 같은 data_dir 로 Python 워커를 띄운다. 감독자가 내려가는 중이어도 같다(FLIPS 1 · 3 단계) | 새 워커가 뜬 뒤 30 초 안에 잡이 `lost` / `worker_restarted_without_job`, `cross.holds() == []`, `rcm wait --job N` 종료 3, 새 워커 로그에 `process identity unknown` · `cannot verify process` · `cannot signal process group` 0줄 | e2e `test_rw1_rw25_b_d_kill_9_and_the_other_implementation_takes_the_folder[ship]`(태그 주석 · 로그 단언 더함) | PR1 |
| XR14 | [기대 A · RW1 · Python→Rust · 감독 잡] `ship` 잡을 쥔 Python 워커를 `kill -9`, Rust 워커가 뜬다(FLIPS 2 단계, Python 감독자 `job_supervisor`) | XR13 과 같은 결과를 같은 한도 안에 | XR13 과 같은 시험의 2 단계 | PR1 |
| XR15 | [기대 A · RW1 · 비회귀] 일반 잡(`plain`, 감독자 없음): `kill -9` 뒤 다른 구현이 뜬다. 두 방향 | 잡 `lost` / `worker_restarted_without_job`, 홀드 0, `rcm wait` 종료 3, 새 워커 로그에 `orphan #<N>: stopped process group` 줄, 잡 프로세스는 `kill -9` 직후 산다 | 같은 시험의 `[plain]`(이미 단언함, 태그 주석만) | PR1 |
| XR16 | [기대 A · 부하 · 보고서 M1] XR13 · XR14 를 부하 속에서 되풀이: 같은 시험 루프 둘 + 동시에 `pytest -n 8 tests/test_e2e_worker_grace_m5tb.py tests/test_e2e_worker.py` | 180 회(루프 둘 × 90) 중 실패 0(결정 438). 고치기 전 기준선 60 회 중 1 회 | P4 부하 루프, 메인 세션 (live) | PR1 |
| XR19 | [기대 B · RW12 (c) 글자대로 · M5f §15-C4] Python 워커 레인 48 개가 뜬다. `/api/status` 폴링을 워커를 띄우기 전에 시작해 등록 뒤 12 초까지 0.1 초 이하 간격으로 | 모든 `/api/status` 답이 200 이고, 녹화기가 본 `/worker/*` 답(등록 · heartbeat · claim)에 503 0건 | e2e 새 시험(`tests/test_e2e_worker_impl_m5u.py`, impl 매개변수 python), `TimedRecorder` + 따로 도는 폴링 스레드 | PR2 |
| XR20 | [기대 B · RW12 (c) · 보고서 M4] Rust 워커 레인 48 개, XR19 와 같은 관찰 | XR19 와 같은 결과 | 같은 새 시험(rust). 기존 RW12(c) 시험은 단언 그대로 | PR2 |
| XR22 | [기대 B · 단일 레인 속도] 레인 1 의 첫 claim | 첫 claim 앞 대기가 정확히 0: `_first_claim_delay(1) == 0.0` · `first_claim_delay(1, r) == 0.0`(모든 r), 첫 claim 전에 `stopping.wait` 호출 0회 | 단위 py · cargo | PR2 |
| XR23 | [기대 B · 속도 · Q1] 레인 48 개 워커의 첫 claim 들 | 녹화기에서 마지막 레인의 첫 claim 머리가 레인 1 의 첫 claim 머리보다 0.3 초 이상 2.0 초 이하 늦다(결정 439) | e2e 새 시험(두 구현) | PR2 |
| XR24 | [기대 B · 비회귀 · 정지 뒤 claim 은 `lost` 를 만든다] 레인 k ≥ 2 가 첫 claim 을 기다리는 동안 정지가 켜진다. 두 구현 | 레인이 claim 없이 끝난다(가짜 클라이언트 `claim` 호출 0회) | 단위 py · cargo | PR2 |
| XR25 | [기대 B · 비회귀 · M5q 드레인 · M5t-c `finishing`] 첫 claim 을 기다리는 동안 `paused` · 드레인(`_lane_waits` / `drain.lane_waits`) · `finishing`(Python 만)이 켜진다. 두 구현 | 켜져 있는 동안 `claim` 호출 0회, 풀리면 그때부터 claim 한다 | 단위: 가짜 클라이언트가 `claim` 호출을 센다 | PR2 |
| XR26 | [기대 B 마지막 문장 · RW12 (c) · 비회귀] 빈 204 · 오류 뒤 쉼(정상 상태). 두 구현 | 빈 204 뒤 `[1, 2)` 초, 오류 뒤 `[2, 4)` 초. 즉시 204 서버에서 뜨거운 고리 아님 | 기존 `test_backoff_*` 넷(`tests/test_worker_client.py:557-585`) · `test_an_immediate_204_is_not_retried_in_a_hot_loop`(`tests/test_cli_worker.py:497`) · RW12(c) 시험에 태그 주석, 변이 `rs-claim-backoff-no-jitter` 그대로 | PR2 |
| XR27 | [기대 B · 부하 · 보고서 M5] XR19 · XR20 을 부하 속에서 되풀이(다른 CI 가 부하 평균 약 15 를 만든 맥) | 구현마다 60 회 중 실패 0 — `KeyError` 꼴 · `set(codes) == {200}` 꼴 모두(결정 438). Rust 기준선 20 회 중 1 회, Python 기준선 `—` | P4 부하 루프, 메인 세션 (live) | PR2 |
| XR28 | [결정 436 · Q4] 서버가 일시정지인 채로 레인 48 개 워커가 뜨고 5 초 뒤 풀린다. 두 구현 | 해제 뒤 12 초 동안 `/api/status` 모두 200, `/worker/*` 503 0건, 해제 뒤 레인들의 첫 claim 가운데 마지막이 처음 것보다 0.3 초 이상 늦다 | e2e(admin `POST /pause` · `/resume`, `server.py:6291-6295`) | PR2 |
| XR29 | [기대 C · 결정 437] e2e 등록 대기 도우미 `WorkerProc.wait_registered` · `GWorker.wait_registered` 가 `/api/status` 에서 503 `{"error": "too many concurrent requests"}` 를 읽는다 | 첫 503 에서 바로 `AssertionError`, 메시지에 `503` 과 본문이 있다(`KeyError` 아님) | 단위 `tests/test_e2e_wait_registered_m5x.py`(가짜 서버가 503) | PR2 |
| XR30 | [AGENTS.md 「Checks before a pull request」] 이번에 더한 판정 · 대기마다 변이(§7.2)와 cargo 접두어 잠금 | 변이를 넣으면 해당 XR 시험이 빨갛고, 새 cargo 시험을 지우면 래퍼의 접두어 잠금이 빨갛다 | `./.venv/bin/python scripts/mutcheck.py --only <name>` · `tests/test_rust_session_m5u.py` · `tests/test_rust_worker_m5u.py` | PR1 · PR2 |
| XR31 | [기대 A · 안전 · 결정 430] 좀비 리더(멤버 없음)를 기다림 안에 아무도 거두지 않는다(시험이 3 초 뒤 거둔다). 두 구현 | UNKNOWN 이 SIGTERM 시도 뒤 2.0 초 이상 3.0 초 미만에(거두기 전) 돌아온다, 로그 `cannot signal process group` 한 줄 | py 단위 + cargo(실제 좀비) | PR1 |
| XR32 | [기대 A · live lane] 시험 서버에서 `ship` 잡을 쥔 Rust 워커를 `kill -9` 하고 같은 data_dir 로 Python 워커를 띄운다 | 새 워커가 뜬 뒤 30 초 안에 잡이 `lost` / `worker_restarted_without_job`, `/api/status` 의 홀드 0, `rcm wait --job N` 종료 3 | live lane · kill -9 the worker (live) | PR1 |
| XR33 | [기대 B · 결정 434] 레인 k ≥ 2 의 첫 claim | 첫 claim 전에 `stopping.wait(r × 1.0)` 한 번(주입 r = 0.5 → 0.5 초, r = 0 → 0), 그 뒤 claim. 대기는 0 이상 1.0 초 미만 | 단위 py(`rand_fn` 주입 · `stopping` 기록) · cargo(`first_claim_delay(k, r)`) | PR2 |

드물어서 행을 두지 않은 경우는 아래 세 줄에 적었다.

Excluded (rare): 두 검사 사이에 리더 pid 가 다른 프로세스로 재사용된다 · ② · 고침 뒤에도 `_pid_alive` 참 → UNKNOWN(안전 쪽). `git log --grep='pid 재사용'` 3건은 m5u 시험 · 변이 커밋(368ba54e · 4386c5d4 · 137799c7)이지 사고 보고가 아니다. CHANGELOG · reports 0건
Excluded (rare): 48 레인 가운데 일부 스레드를 못 띄운다(`lane N: cannot start a thread`, `worker.rs:2193`) · ③ · 되돌릴 수 있다(레인이 모자란 채 돈다, 로그 한 줄). `git log` · CHANGELOG · reports 0건
Excluded (rare): 409 `not_registered` 뒤 재등록 직후 레인들이 같은 순간 claim 한다 · ② · 레인들이 이미 지터로 흩어져 있어 같은 순간에 409 를 받지 않고, 결과는 503 한 번이라 되돌릴 수 있다. CHANGELOG 2건 · `git log` 1건은 재등록 기능 자체의 기록이지 몰림 보고가 아니다

아래 길은 드물어서가 아니라 이 계획이 바꾸지 않아서 일부러 뺐다.

- 재확인(`recheck`, `remote_worker.py:2182-2186` · `worker.rs:2081-2083`)의 좀비 행과 창 (a) 행. 재확인도 같은 `judge_orphan` 을 부르므로 XR8~XR12 · XR31 이 덮는다(F14).
- `killpg` 가 신원 읽기 뒤에 ESRCH 를 주는 길. 이미 CONFIRMED 이고(`remote_worker.py:1434-1435`, `session.rs:210`) 이 계획이 건드리지 않는다.
- 다른 클라이언트가 서버 칸 32 개를 따로 채운 순간에 워커가 뜨는 경우. 그때의 503 은 설계된 과부하 답이다(`docs/acceptance/reports/2026-09-06-plan-A-I.md:113` H8 이 확인한 동작). 워커가 503 뒤 `[2, 4)` 초에 다시 시도하는 동작(F21)은 이 계획이 바꾸지 않는다.
- 서버를 고치는 길(결정 444), CHANGELOG 와 문서 행.

live lane 에서 잘라 낸 행은 없다. 그 판단과 근거는 아래 줄에 있다.

Live lane cut (limit): 없음(PR1 은 XR32 하나, PR2 는 live lane 조건 2(되돌릴 수 없음 · HIGH 1/2)에 맞는 행이 없다 — 시작 503 은 워커가 재시도로 회복하고 `/api/status` 503 은 다음 폴링에서 회복).

### 7.2 변이

변이는 코드를 일부러 망가뜨려 맞는 시험이 빨개지는지 보는 장치다. `scripts/mutcheck.py` 에 아래 열두 개를 더한다. 이름은 모두 2026-12-02 `git grep` 에서 0건이었다.

| 이름 | 파일 | 바꾸는 것 | 빨개질 시험 | PR |
|---|---|---|---|---|
| `orphan-exited-before-ps-unknown` | `src/remote_ci_monitor/remote_worker.py` | 신원 실패 뒤 다시 보기를 지운다(늘 UNKNOWN) | XR8 | PR1 |
| `orphan-exited-before-ps-ignores-group` | `remote_worker.py` | 다시 보기에서 `_group_alive` 를 뺀다(리더만 본다) | XR1 | PR1 |
| `orphan-zombie-leader-unknown` | `remote_worker.py` | EPERM 이면 기다리지 않고 UNKNOWN | XR10 | PR1 |
| `orphan-eperm-confirmed-without-gone` | `remote_worker.py` | EPERM 이면 `_gone_within` 없이 CONFIRMED | XR3 · XR31 | PR1 |
| `rs-orphan-exited-before-ps-unknown` | `rust/rcmw/src/session.rs` | 같은 것 | XR9 | PR1 |
| `rs-orphan-exited-before-ps-ignores-group` | `session.rs` | 같은 것 | XR2 | PR1 |
| `rs-orphan-zombie-leader-unknown` | `session.rs` | 같은 것 | XR11 | PR1 |
| `rs-orphan-eperm-confirmed-without-gone` | `session.rs` | 같은 것 | XR4 · XR31 | PR1 |
| `first-claim-not-spread` | `remote_worker.py` | `_first_claim_delay` 가 늘 0 | XR33 | PR2 |
| `first-claim-ignores-stop` | `remote_worker.py` | 흩기 대기의 `stopping.wait` 결과를 버린다 | XR24 | PR2 |
| `rs-first-claim-not-spread` | `rust/rcmw/src/worker.rs` | `first_claim_delay` 가 늘 0 | XR33 | PR2 |
| `rs-first-claim-ignores-stop` | `worker.rs` | 같은 것 | XR24 | PR2 |

새 시험 파일 `tests/test_worker_orphan_m5x.py` · `tests/test_worker_first_claim_m5x.py` · `tests/test_e2e_wait_registered_m5x.py` 의 이름도 `git grep` 0건이다. cargo 시험 이름은 `xr<번호>_…` 꼴이고 래퍼 접두어는 `session::tests::xr` · `worker::tests::xr` 다.

### 7.3 시험 시간

실제 좀비와 EPERM 을 쓰는 시험 가운데 2~3 초 걸리는 것이 있다(XR3 · XR4 · XR31). 20 초를 넘는 시험에는 `@pytest.mark.slow` 를 단다(AGENTS.md 「Traps」).

48 레인 e2e 에도 기존 RW12(c) 처럼 `@pytest.mark.slow` 를 단다. 새 e2e 는 넷이다(XR19/XR20 두 구현, XR28 두 구현). 걸리는 시간은 `—` 이고 PR2 가 잰다.

## 8. 개인정보 점검

이 마일스톤은 main 릴리스로 끝나고 버전은 메인 세션이 정한다.

다른 레포에서 가져온 내용은 없다. 보고서에 적힌 사용자 경로(`/Users/...`)는 레포 밖 핸드오프 폴더에만 있고 이 명세에는 옮기지 않는다. 데이터 폴더는 `~/.local/share/rcm-devtest-flaky` 꼴로만 적는다.

dev 에서 main 으로 가는 PR 전의 점검은 메인 세션의 절차대로 한다.

## 9. 위험

이 설계가 막는 위험과 막는 법이다.

| # | 위험 | 막는 것 |
|---|---|---|
| R1 | 고침이 산 그룹을 확인됨으로 읽어 홀드를 풀고 같은 일이 두 번 돈다(되돌릴 수 없음) | 확인됨은 pid · 그룹 둘 다 ESRCH 일 때만(결정 429 · 430). XR1 · XR2 · XR3 · XR4 · XR5 · XR31 + 변이 `*-ignores-group` · `*-eperm-confirmed-without-gone` |
| R2 | EPERM 기다림 2 초가 등록을 늦춘다 | 그 잡에서만, 최대 2 초. 진짜 EPERM 은 드물다 |
| R3 | 흩기가 레인 2 rig 시험을 늦춘다(`tests/test_worker_m5q_drain.py:619` · `:789` · `:846`) | P2 가 확인(§6 15). 필요하면 그 rig 에 `rand_fn=lambda: 0.0` 주입(시험 약화 아님 — 흩기 자체는 XR33 이 잠근다) |
| R4 | 두 구현이 어긋난다 | 행마다 두 구현, 같은 로그 바이트, 짝 변이 |
| R5 | 흩기만으로 부하 큰 맥미니에서 시작 503 이 다 안 사라진다(보고서 확신 「Medium」) | XR27 루프. 남으면 서버 쪽 S1 을 새 명세로(이 계획의 §13 이 아니라 새 승인) |
| R6 | 형제 세션이 같은 문제를 반대로 고친다 | spec PR 전에 메인 세션이 `git fetch` 뒤 dev 의 `[Unreleased]` · 열린 PR 을 다시 본다 |
| R7 | 운영 반영 때 Rust 고침이 안 닿는다(서버가 내주는 `rcmw` 가 옛 판) | §6 18 — 새 판 바이너리를 먼저 놓는다 |
| R8 | Linux 의 좀비 동작이 다르다 | 고침은 ESRCH 만 믿는다(§4.9). Linux 실행 증거는 m5u 결정 370 대로 없음 |
| R9 | 기존 시험 단언이 몰래 약해진다 | §6 14 를 P3 이 본다 |

## 10. 요청자 문서에 돌려줄 것

없다. 요청자는 오너이고 돌려줄 다른 레포 문서가 없다.

## 11. 결정 표

「오너 확인」 열의 「추천(위임 · 사후 보고)」은 상시 규칙 「오너 결정은 위임됨 — 추천대로 조치하고 사후 보고」(2026-12-01)를 따른다는 뜻이다. 이 계획은 추천대로 하고 완료 보고서에 보고한다. 레인은 결정 페이지에 언제나 올린다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 428 | 범위 | 두 시험이 잡은 것은 제품 결함 — 두 워커 구현을 고친다. 시험 한도 · 단언은 그대로. 버린 안: `wait_state` 를 63 초 넘게(감독 잡이 1 분 넘게 `running` 인 결함을 숨김), 다시 돌리기 · 격리 | 추천(위임 · 사후 보고) | 오너 말은 「흔들리는 시험 두 건」 — 이 계획은 시험이 아니라 제품을 고친다 |
| 429 | 창 (a) | 신원을 못 읽으면 `_pid_alive` · `_group_alive` 를 한 번 더 보고 둘 다 ESRCH 면 CONFIRMED, 아니면 오늘대로 로그 + UNKNOWN. 두 구현. 버린 안: `ps` 다시 읽기 · 못 읽으면 확인됨 | 추천(위임 · 사후 보고) | — |
| 430 | 창 (b) | SIGTERM 의 `killpg` EPERM → 2 초 동안 pid · 그룹 ESRCH 를 기다려 사라지면 CONFIRMED, 남으면 새 로그 `orphan #<N>: cannot signal process group <pgid> — not touching it` + UNKNOWN. 새 도우미 `_gone_within` / `gone_within`. 버린 안: EPERM = 바로 확인됨 · `ps -o stat=` 로 좀비 판정 · grace + 2 기다림 · 재확인 당기기 | 추천(위임 · 사후 보고) | 새 로그 줄(요청에 정의 없음) |
| 431 | 공유 신원 함수 | `_pid_alive` · `_group_alive` · `process_start` · `ident::*` 는 그대로. 판정 안에서만 다시 본다. 짝 상태 · 러너 영향 0 → XR17 · XR18 · Q6 뺌 | 추천(위임 · 사후 보고) | — |
| 432 | 좀비 리더 + 산 멤버(Q2) | 오늘대로 그룹에 신호를 보내고 멈춘 뒤 확인. 근거: 좀비의 시작 문자열이 신원을 증명, 좀비가 pid 를 쥐는 동안 재사용 없음. 버린 안: UNKNOWN(산 멤버가 63 초 재확인까지 남음) | 추천(위임 · 사후 보고) — 결정 페이지 Q2 | — |
| 433 | Rust 시험 자리 | `judge_orphan_with` 에 `send_group` 매개변수, `judge_orphan` 은 `libc::killpg`. 버린 안: 다른 uid 프로세스로 진짜 EPERM(root 필요) | 추천(위임 · 사후 보고) | — |
| 434 | 첫 claim 흩기 | 레인 1 은 바로, 레인 k ≥ 2 는 `r × CLAIM_MIN_INTERVAL`(r ∈ [0,1), 같은 난수원)을 `stopping.wait` 로 기다린 뒤 고리에. Python `_first_claim_delay`, Rust `first_claim_delay` · `rand01`. 버린 안: 시험만 고침 · 레인 번호 고정 간격 · 2 초 폭 | 추천(위임 · 사후 보고) | 레인 2..N 의 첫 claim 이 0~1 초 늦어짐(요청에 정의 없음) |
| 435 | 흩는 폭 | `CLAIM_MIN_INTERVAL`(1.0 초). 새 상수 · 설정 키 없음 | 추천(위임 · 사후 보고) | — |
| 436 | 일시정지 중 시작(Q4) | 흩기가 `paused` 검사보다 앞이라 각 레인의 위상이 `wait(1.0)` 격자에 남는다 — 따로 코드 없이 범위에 넣고 XR28 로 확인 | 추천(위임 · 사후 보고) | — |
| 437 | 등록 대기 도우미(Q5) | 200 이 아니면 바로 `AssertionError`(상태 코드 · 본문), 다시 묻지 않음. `OSError` 는 지금처럼 「아직」. 버린 안: 「아직」으로 다시 묻기 · 그대로 | 추천(위임 · 사후 보고) — 결정 페이지 Q5 | — |
| 438 | 부하 루프 횟수(Q3) | XR16 180 회(루프 둘 × 90): 고치지 않은 코드가 통과할 확률 (59/60)^180 ≈ 4.9 %. XR27 구현마다 60 회: Rust 기준선 1/20 이면 (19/20)^60 ≈ 4.6 %. Python 기준선 `—` | 추천(위임 · 사후 보고) — 결정 페이지 Q3 | — |
| 439 | XR23 시각 범위(Q1) | 마지막 레인의 첫 claim 이 레인 1 의 첫 claim 보다 0.3 초 이상 2.0 초 이하 늦다. 레인 1 대기는 0(XR22). 하한 0.3: 47 개 균등 난수의 최댓값이 0.3 미만일 확률 0.3^47 | 추천(위임 · 사후 보고) — 결정 페이지 Q1 | — |
| 440 | PR 분할 · 레인 | PR1 고아 판정 · PR2 첫 claim + 도우미, 물결 1 에서 함께. 둘 다 full(신호 · 재시작 / 동시성 조건) | 추천 — 결정 페이지(레인은 오너의 답) | — |
| 441 | 문서 | CHANGELOG `Fixed` 두 줄만. `docs/configuration.md:1778-1779` 의 약속을 되살리는 고침이고 흩기는 1 초 미만이라 문서 안 고침. 버린 안: `lanes` 설명에 한 줄 | 추천(위임 · 사후 보고) | — |
| 442 | Linux | 주입 시험은 OS 무관, 실제 좀비 시험은 macOS(rcm-ci)에서만. Linux 증거는 m5u 결정 370 대로 없음 | 추천(위임 · 사후 보고) | — |
| 443 | 변이 | §7.2 의 12 개(Python 6 · Rust 6) | 추천(위임 · 사후 보고) | — |
| 444 | 서버 쪽 고침 | 버림: S1 `/api/status` 칸 분리 · S2 `max_concurrent_requests` 올리기 · S3 서버가 claim 늦추기(§4.5). 흩기로 남는 503 이 XR27 에 보이면 새 명세 | 추천(위임 · 사후 보고) | in 파일이 대안으로 따져 보라 한 것 — 고르지 않음 |

## 12. 격리 반박에서 바뀐 것

### 1판 표

scenario-author 의 표에서 옮기면서 빼거나 고치거나 더한 행이다.

| 행 | 바뀐 것 | 이유 |
|---|---|---|
| XR7 | 뺌 → §6 14(P3 확인 항목) | 기존 시험 이름의 목록이라 행으로 두면 태그 주석만 늘고, 「단언이 diff 에서 안 바뀜」은 시험이 아니라 리뷰가 본다. 그 시험들은 rcm-ci 가 매 PR 돌린다 |
| XR17 | 뺌 | 결정 431 — `pair_state.writer_alive` 가 쓰는 공유 함수를 바꾸지 않는다. Q6 도 사라짐 |
| XR18 | 뺌 | 결정 431 — 러너의 `ident::group_alive` 를 바꾸지 않는다(`ident.rs` 는 어느 PR 의 owns 에도 없다) |
| XR21 | 뺌 | 녹화기에 응답 끝 시각이 없고(`tests/request_recorder.py:98-109` 의 기록 키에 `done_at` 없음), 프록시의 겹침은 서버 세마포어 수와 같지 않다. 같은 결과를 XR19 · XR20 의 「503 0건」이 직접 본다 |
| XR3 · XR4 | 결과에 시각 범위(2.0~3.0 초) | 결정 430 의 기다림 |
| XR5 | 「어디서」를 기존 시험 + 새 Python 시험으로 | `ps` 시한 초과는 `ps_start` 가 None(F6) — 같은 길 |
| XR6 | undecided → 결정 432 의 결과로 | Q2 |
| XR10 · XR11 | 시험이 0.3 초 뒤 거둔다 · 「거둔 뒤 1.0 초 안」 | 결정 430: 거두기 전 확인됨 없음(양쪽 경계) |
| XR12 | 「리더가 끝난 0.3 초 뒤 거둔다」 · 비회귀로 | F4: 이 길은 오늘도 맞다 |
| XR13 | 「등록한 뒤」 → 「뜬 뒤」, 로그 0줄 목록에 `cannot signal process group` 더함 | 시험이 등록 시각을 따로 안 잰다(`wait_state` 는 새 워커를 띄운 뒤 부름). 새 로그 줄(결정 430) |
| XR16 · XR27 | N 을 결정 438 로 | Q3 |
| XR19 · XR20 | 같은 새 시험의 두 매개변수로 | Python 48 레인 e2e 가 없었다(F24) |
| XR22 | B1 = 0 으로 정함 | 결정 434: 레인 1 은 대기 없음 |
| XR23 | 등록 응답이 아니라 레인 1 의 첫 claim 을 기준으로, 0.3~2.0 초 | 등록과 첫 claim 사이에 측정 · 첫 heartbeat(F18)이 있어 부하에서 늘어난다. 결정 439 |
| XR24 | e2e 부분 뺌, 단위만 | 신호가 닿은 순간과 녹화기 시각을 같은 시계로 못 맞춘다(신호 처리 지연). 레인이 claim 없이 끝나는 것은 단위가 결정적으로 본다 |
| XR26 | 어디서에 줄 번호 | — |
| XR28 | undecided → 결정 436 의 결과, 해제 5 초 뒤 | Q4 |
| XR29 | `tests/test_e2e_worker_m5q.py:148` 뺌, 결과를 결정 437 로 | F23(HTTP 를 안 읽음), Q5 |
| XR31 | 더함 | 결정 430 의 안전 쪽: 좀비가 남은 동안 확인됨이 안 나온다 |
| XR32 | 더함 | edge-scope 「Live lane」: 워커 재시작은 common, 결과는 잡이 잘못된 상태(HIGH 2), 수단은 `kill -9` |
| XR33 | 더함 | 흩기 자체를 결정적으로 잠그는 행(XR19 · XR20 은 확률적) — 변이 `first-claim-not-spread` 가 빨개질 자리 |
| 제외 줄 | 「다른 클라이언트가 칸 32 를 채움」을 Excluded 에서 「일부러 뺀 것」으로 | 보고서 검색 1건(H8)이 그 동작을 확인한 기록 — 「rare」가 아니라 이 계획이 안 바꾸는 길 |

### 1라운드

비어 있다. 메인 세션이 라운드 뒤에 채운다.

## 13. 구현하며 바뀐 것 (Changed while implementing)
