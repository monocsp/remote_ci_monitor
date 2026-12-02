# M5x 작업 명세: 고아 판정과 첫 claim 의 경쟁 고침

> 이 문서는 M5x 의 작업 명세 4판이다. 1판은 커밋 `910a2a6334d3c67d4bf159255eb91bcd43ff30a9`, 2판은 커밋 `e32f53121ee125fb8e33e1e7674f3cbb4f753508`, 3판은 커밋 `2a0a6ffc9c38e79c4b946d786e1f8e25ef4a5549` 이다. 2판은 1판에 1라운드 격리 반박의 지적을 반영했다. 3판은 2판에 2라운드 지적을 반영했고 4판은 3판에 3라운드 지적을 반영하면서 결정을 접었다(§12). 결정을 접었다는 것은 §11 의 결정을 모두 확정했다는 뜻이다. 자세한 내용은 아래 결정 번호 문단 다음에 적었다. 4판은 새 결정 번호를 쓰지 않고 결정 446 을 다시 정했다. rcm-ci(PR 마다 macOS 한 대에서 도는 검사 잡)에서 가끔 빨개지는 시험 두 건을 조사했더니 두 시험 모두 워커 코드의 결함을 잡고 있었다. 이 계획은 그 결함 둘을 두 워커 구현(Python · Rust)에서 고친다. 결함을 `KeyError` 로 가리던 e2e 등록 대기 도우미 둘도 고친다.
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
> 결정 번호는 428 에서 시작해 446 까지 쓴다. 445 는 2판에서, 446 은 3판에서 더했다. 마지막으로 쓴 번호는 M5w 의 427 이다(`docs/m5w-workplan.md` §11). `docs/` 에는 `| 428 ` 부터 `| 439 ` 까지로 시작하는 결정 행이 없었다. m5r 에 「429 와 …」로 시작하는 줄이 하나 있지만 HTTP 코드를 말하는 문장이라 결정 행이 아니다. 440~445 도 같은 방법으로 찾았고 결정 행은 없었다(445 는 2판을 쓰며 `git grep -n "^| 445 " -- docs PLAN.md` 로 찾아 0건이었다. `docs/plans/web-queue-plain-korean-stall-rule.md:260` 의 `437` 은 표의 숫자 칸이라 결정 행이 아니다, 2026-12-02). 446 은 3판을 쓰며 `git grep -n "^| 446 " -- docs PLAN.md` 로 찾았고 0건이었다.
>
> §11 의 결정은 모두 「확정(위임 · 사후 보고, 2026-12-02)」이다. 오너가 상시 규칙(2026-12-01, 「오너 결정은 위임됨 — 추천대로 조치하고 사후 보고(보고서에 결정 절)」)으로 결정을 위임했기 때문이다. 그래서 결정 페이지를 따로 띄우지 않고 §11 의 모든 행을 확정으로 바꿨다(in 파일 §4). 레인 결정(440)도 같다. 답이 추천과 다른 행은 없다. 오너의 답을 기다리며 일을 멈추게 하는 ⛔ 행도 없다. 「요청과 다름」 칸은 완료 보고서에 사후 보고할 목록으로 그대로 둔다.
>
> 시나리오 접두어는 `XR` 이다. 2026-12-02 이 워크트리에서 `./.venv/bin/python tools/scenario_trace.py --prefix-usage XR` 을 돌린 결과는 「prefix XR: no test uses it — free for a new workplan」이었고, 2판을 쓸 때 다시 돌려도 같았다. DB 는 v27 그대로이고(`src/remote_ci_monitor/store.py:88` `DB_VERSION = 27`) 이 계획은 DB 를 바꾸지 않는다.
>
> 코드 핀은 `7a1605b5a9c528cfe12aa29415b78a8f1f4593de` 다. dev 에서 v0.15.0 릴리스를 머지한 커밋(#333)이다. 이 워크트리의 `origin/dev` 도 같은 sha 였고, 3판을 쓸 때 다시 봐도 같았다(`git rev-parse origin/dev`, 2026-12-02). 이 문서에 적은 `file:line` 은 모두 이 sha 의 줄이다. 워크트리 head `2a0a6ffc9c38e79c4b946d786e1f8e25ef4a5549` 는 그 위에 명세 1판~3판만 더한 커밋이라 코드 줄은 같다. 재료를 모은 리드는 `git fetch` 를 하지 않았다. 그래서 메인 세션이 다음 커밋 전에 `git fetch` 한 뒤 dev 의 `[Unreleased]` 와 열린 PR 을 다시 본다. `origin/dev` 의 CHANGELOG `[Unreleased]` 는 비어 있고(`CHANGELOG.md:8-9`, 다음 줄이 `## [0.15.0] - 2026-12-02`) 형제 세션이 같은 문제에 답을 낸 흔적은 없다.

## 0. 한 줄

워커가 같은 머신과 데이터 폴더로 다시 뜨면, 앞 프로세스가 남긴 잡마다 그 프로세스 그룹이 사라졌는지 판정한다. 이 문서는 이 판정을 고아 판정(`judge_orphan`)이라고 부른다. 판정이 「확인됨」(CONFIRMED)이면 워커는 그 잡을 바로 닫는다. 「모름」(UNKNOWN)이면 그 그룹을 홀드한다. 다른 쪽에 넘기지 않고 잡아 둔 채 나중에 다시 확인한다는 뜻이다.

Python 과 Rust 두 구현의 고아 판정에는 방금 끝난 그룹을 「모름」으로 읽는 경쟁 창이 셋 있다. 창 (a) 는 리더가 `kill(0)` 과 `ps` 사이에 끝나 거둬진 경우다. 창 (b) 는 리더가 좀비로 남아 `killpg` 가 EPERM(권한 없음)을 돌려주는 경우다. 좀비는 끝났지만 부모가 아직 거두지 않은 프로세스다. 창 (c) 는 리더는 이미 거둬졌고 그룹에 좀비 멤버나 끝나 가는 멤버만 남은 경우다. 이 계획은 세 창을 닫는다. 고친 판정은 세 창 모두에서 최대 2 초(`GONE_WAIT`)를 기다린 뒤에 판정한다.

확인됨의 증거는 창마다 다르다. 창 (a) 와 창 (c) 에서는 리더 pid 가 ESRCH(그런 프로세스 없음)인 것을 본 뒤에 그룹(pgid)도 ESRCH 여야 한다. 이 증거는 지금 코드가 「리더 없음 · 그룹 없음」을 확인됨으로 보는 코드(`remote_worker.py:1421-1425`)와 같다. 창 (b) 에서는 기다리는 동안 pid 와 그룹이 둘 다 ESRCH 가 되어야 한다. 산 멤버가 남은 그룹은 지금처럼 「모름」으로 두고 신호를 보내지 않는다(m5tb RL31 (b)).

워커는 시작할 때 같은 주인의 죽은 세션을 모두 한 번 판정한 뒤에 등록한다. 이 문서는 이 판정을 등록 전 판정이라고 부른다. 등록 전 판정에서 세 창의 기다림은 2 초짜리 몫 하나를 나눠 쓴다. 몫은 판정 전체가 기다리는 데 쓸 수 있는 시간이다. 그래서 이 계획이 더하는 기다림은 시작 한 번에 합쳐 2 초를 넘지 않는다. 몫이 떨어진 뒤의 잡은 기다리지 않고 한 번만 본다. 오늘과 같은 판정이므로 안전한 쪽이다. 몫이 없으면 그룹이 남는 잡 수만큼 2 초씩 끝없이 쌓인다. 확인되지 않은 죽은 세션은 7 일까지 남아 시작마다 다시 판정되기 때문이다(F38). 그래서 4판에서 결정 446 을 다시 정했다. 등록 뒤의 재확인은 잡마다 따로 도는 타이머가 하므로 잡마다 제 2 초를 쓴다.

레인은 워커 하나가 동시에 잡을 받는 칸이고, claim 은 워커가 서버에 잡을 달라고 보내는 요청이다. 지금은 레인 48 개의 첫 claim 이 10 ms 안에 몰려 서버의 동시 요청 상한 32 를 넘고, 그 순간에는 `/api/status` 까지 503 을 돌려준다. 이 계획은 레인이 여럿인 워커가 시작할 때 레인 2..N 의 첫 claim 을 `[0, 1)` 초 안에 흩는다. 레인 1 은 지금처럼 바로 claim 한다.

e2e 시험(실제 서버와 워커를 띄워 끝까지 보는 시험)의 등록 대기 도우미 둘은 503 본문을 상태 문서로 읽어 `KeyError: 'server'` 를 냈다. 이 계획은 두 도우미가 상태 코드와 본문을 담은 실패를 내도록 바꾼다.

서버 · DB · 와이어 · CLI · 설정 · 종료 코드는 그대로다. PR 은 둘이다. PR1 은 고아 판정을 고치고, PR2 는 첫 claim 과 도우미를 고친다. 두 PR 은 물결 1 에서 함께 만들고, PR 검사 레인은 둘 다 full 을 추천한다.

## 1. 출처와 오너 결정

### 1.1 요구와 이 계획이 정하는 것

오너의 말과 in 파일(이 명세를 쓰라고 준 지시서 `P1-1-in.md`)이 요구한 것과, 이 계획이 그 요구에 답한 것이다.

| 요구(출처) | 이 계획 |
|---|---|
| 「흔들리는 시험 두 건 명세 작업 시작해」(오너 2026-12-02) — 시험 1: `[ship]` 교차 kill -9 | 시험이 잡은 것은 제품 결함이다: 감독 잡이 워커가 죽은 뒤 63 초 넘게 `running`. 판정 고침(결정 428 · 429 · 430 · 445 · 446). 시험의 30 초 한도는 그대로 |
| 같은 말 — 시험 2: RW12(c) 48 레인 | 시험이 잡은 것은 제품 결함이다: m5u RW12(c) 「48레인에서 `/api/status` 503 이 안 난다」를 시작 순간에 어김. 첫 claim 흩기(결정 434 · 435). 시험의 단언은 그대로 |
| in 파일 §3 (3) 시험 도우미가 503 본문을 상태 문서로 읽음 | 도우미가 200 이 아니면 바로 실패(결정 437, Q5) |
| in 파일 §3 「서버 쪽 고침은 대안으로 §4 에서 따져 보되 고르는 것은 결정 표의 추천으로」 | 서버 쪽 셋을 따져 버림(결정 444) |
| in 파일 §3 「PR 분할과 레인 추천 … full 레인 조건에 걸림 — 확인해서 적을 것」 | 두 PR 다 「concurrency, restart or signals」 조건 → full 추천(결정 440) |
| 상시 규칙 「오너 결정은 위임됨 — 추천대로 조치하고 사후 보고(보고서에 결정 절)」 | §11 의 행은 모두 「확정(위임 · 사후 보고, 2026-12-02)」 — 레인(결정 440)도. 결정 페이지는 띄우지 않는다(위임이 workplan §5 의 결정 페이지를 대신한다, in 파일 §4). 완료 보고서의 결정 절은 §11 의 「요청과 다름」 칸이 있는 행(428 · 430 · 434 · 444 · 445 · 446)과 레인 행(440)을 사후 보고한다 |

### 1.2 이미 정해진 것 (이 계획이 따르는 결정, 인용)

아래 결정과 문장은 이미 정해져 있다. 이 계획은 새로 묻지 않고 그대로 따른다.

- m5tb 결정 268: 「신원을 못 확인한 세션은 넘기지 않음(2차 Q-D, fail-closed)」, 「「확인됨」은 그룹 소멸까지 확인」(`docs/m5tb-workplan.md:2233`).
- m5tb 결정 327: 「리더 없는 살아 있는 그룹 · 읽기 실패 · `proc.json` 없음은 「모름」 → `unverified_sessions` 로 등록, `D.ok_at + G_J − m_J` 에 재확인」(`docs/m5tb-workplan.md:2252`).
- m5tb RL31 (b): 「리더(pid = pgid)가 죽고 멤버만 살아 있음」이면 모름이고 신호는 0 이다(`docs/m5tb-workplan.md:1852`). 이 계획은 이 규칙을 지킨다. 결정 445 의 기다림 뒤에도 그룹이 남으면 모름이고 신호는 0 이다(XR36).
- 결정 432 와 RL31 (b) 의 관계(2판에서 적음): 「좀비 리더 + 산 멤버」는 일부러 RL31 (b) 로 보지 않는다. RL31 (b) 는 리더 pid 가 없는 그룹이다. 좀비 리더는 pid 를 쥐고 있어서 그 pid 가 재사용될 수 없고, 기록된 신원과 맞춰 볼 수 있다(측정 M8: `ps -o lstart= -p <좀비>` 가 종료 0 과 시작 문자열을 준다). 그래서 신원이 유효한 그룹으로 보고 오늘처럼 신호를 보낸다. 이것은 RL31 (b) 를 뒤집는 것이 아니다.
- m5u RW1: 「`ps` 실패, 리더만 죽고 멤버가 산 그룹, `pgid` null 은 「모름」 … 산 그룹이 확인됨으로 읽혀 홀드가 풀리면 같은 일이 두 번 도는 길이라 그 경로는 0건」(`docs/m5u-workplan.md:1024`).
- m5u RW12 (c): 「빈 204 사이 쉬는 시간이 1초 이상 2초 미만의 지터라 같은 격자에 묶이지 않고 48레인에서 `/api/status` 503 이 안 난다」(`docs/m5u-workplan.md:1035`). 단언하는 대상은 `/api/status` 뿐이다. 시험의 `assert set(codes) == {200}`(`tests/test_e2e_worker_impl_m5u.py:1054`)에서 `codes` 는 `/api/status` 를 폴링한 답이다. RW12 (c) 는 `/worker/*` 의 503 을 요구하지 않으므로 XR19 · XR20 · XR27 · XR28 도 요구하지 않는다(2판).
- m5u 결정 370(오너 Q8 (d), 2026-11-28): Rust 는 macOS arm64 만 배포하므로 Linux 증거를 낼 길이 없다(`docs/m5u-workplan.md:837-845`).
- M5f §15-C4: 지터 없는 1초 격자에서는 48레인의 첫 `/api/status` 가 503 이었다. 0~1초 지터를 넣자 128레인의 claim 503 이 406 건에서 36 건으로 줄었다(`docs/m5f-workplan.md:603`). 지터가 claim 503 을 0 으로 만든 것은 아니다.
- 사용자 문서의 약속: 「A worker that is restarted on the same machine and data folder checks the jobs its last process left: a job whose process group is gone is closed at once」(`docs/configuration.md:1779-1780`). 이 계획은 그 약속을 되살리고 문서는 고치지 않는다(결정 441).
- AGENTS.md: 「Tests first. A fix ships with the test that was red before it. Never weaken a test to make a change pass.」

### 1.3 이 계획이 하지 않는 것

- 서버 코드 · `/api/status` · 세마포어 · `max_concurrent_requests` 기본값을 바꾸지 않는다(결정 444).
- 재확인 시각(`D.ok_at + G_J − m_J`, 결정 320 · 327)을 바꾸지 않는다.
- 감독자(`rust/rcmw/src/supervise.rs`, `src/remote_ci_monitor/job_supervisor.py`)를 바꾸지 않는다. 감독자의 `members_left` 는 좀비 멤버도 세므로(F15 · M8) 고칠 것이 없다.
- 죽은 세션 폴더를 지우는 규칙(`_settle_reported` 와 `sweep_sessions` 의 7 일)과 잡 폴더를 남기는 규칙(`_group_unconfirmed`)을 바꾸지 않는다(F38). 등록이 늦어지는 시간은 판정의 기다림 몫으로 묶는다(결정 446).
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
| 메인 세션 | 결정 접기(오너 위임 — 결정 페이지 없음, 완료 보고서에 사후 보고), P4 부하 루프(XR16 · XR27), P5 live lane(XR32), 릴리스, dev→main 개인정보 점검 |
| 오너 | 승인(spec PR 머지), 운영 반영(큐가 빌 때). 운영 mac2 는 Rust 워커라 Rust 쪽 고침은 서버가 내주는 `rcmw` 바이너리를 새 판으로 놓아야 닿는다(m5u PR6 `worker_binaries_dir`, `docs/m5u-workplan.md:960`) |
| 다른 레포 | 없음 |

## 3. 실측과 코드 제약

### 3.1 코드 사실 (@ 7a1605b)

F 행은 코드에서 읽은 사실이고 모두 핀 `7a1605b5…` 의 줄이다. 다른 절은 이 표의 F 번호로 사실을 가리킨다.

| # | 사실 | 근거 | 설계에 주는 것 |
|---|---|---|---|
| F1 | `judge_orphan` 은 `_pid_alive(pgid)` 가 거짓이면 `_group_alive(pgid)` 를 보고, 그룹도 없으면 CONFIRMED, 그룹이 살면 로그 `leader gone but its group is alive — not touching it` + UNKNOWN(기다림 · 재확인 없음) | `src/remote_ci_monitor/remote_worker.py:1399` · `:1421-1425` | 「pid ESRCH + 그룹 ESRCH = 확인됨」은 이미 믿는 증거다 → 세 창의 다시 보기가 같은 증거를 쓴다(결정 429 · 430 · 445). 「그룹이 산다」는 좀비만 든 그룹에서도 참이다(F5 · M8) → 창 (c)(결정 445) |
| F2 | 리더가 살아 있으면 `process_start(pgid)` 를 읽고, 기록이나 지금 값이 형식에 안 맞으면 `orphan #<N>: cannot verify process <pgid> — not touching it` 을 찍고 UNKNOWN | `remote_worker.py:1426-1429` | 창 (a): `:1421` 과 `:1426` 사이에 리더가 끝나 거둬지면 `ps -o lstart= -p <pid>` 가 종료 1 → None → UNKNOWN |
| F3 | 신원이 같으면 `os.killpg(pgid, SIGTERM)`. `ProcessLookupError` → CONFIRMED, `PermissionError` → 로그 없이 UNKNOWN | `remote_worker.py:1432-1437` | 창 (b): 그룹에 거두지 않은 좀비 리더만 남으면 macOS 의 `killpg` 가 EPERM(보고서 측정 M2, 이 판의 M8) → 조용한 UNKNOWN. 로그도 없어 사람이 이유를 못 본다(결정 430 의 새 로그 줄) |
| F4 | SIGTERM 뒤 `while _group_alive(pgid) and < grace` → SIGKILL → 2 초 더 → 남았으면 `(still there)` + UNKNOWN | `remote_worker.py:1438-1454` (`gone_by = time.monotonic() + 2` 는 `:1446`) | 좀비만 남은 그룹은 `_group_alive` 가 참(EPERM → True, `:1306-1313`)이라 거둬질 때까지 기다린다. 거둬지면 확인됨 — 이 길은 이미 맞다(XR12 는 비회귀) |
| F5 | `_pid_alive`: `kill(pid, 0)` 의 EPERM 은 산 것. `_group_alive`: `killpg(pgid, 0)` 의 EPERM 은 산 것 | `remote_worker.py:1296-1303` · `:1306-1313` | 좀비 리더는 `_pid_alive` 참(M8: 좀비에 `kill(pid, 0)` 은 성공) → 창 (b) 는 신원 검사를 지나 `killpg` 에 닿는다. 좀비 멤버만 든 그룹은 `_group_alive` 참(M8: `killpg(pgid, 0)` EPERM) → 창 (c) |
| F6 | `process_start` = Linux `/proc/<pid>/stat` 22번째 칸, 그 밖 `ps_start`. `ps_start` 는 `timeout=5`, `OSError` · `SubprocessError` 면 None(`:1273-1274`), 종료 코드가 0 이 아니거나 형식이 다르면 None(`:1276-1277`) | `remote_worker.py:1260-1285` | ps 시한 초과도 None 이다 → 산 리더 + None 은 계속 UNKNOWN 이어야 한다(XR5) |
| F7 | Rust `judge_orphan_with` 가 같은 모양: 리더 없음 `:191-197`(로그 `:193`), 신원 `:198-203`(로그 `:201`), 재사용 `:204-206`, `killpg` 실패는 `ESRCH → Confirmed`, `_ → Unknown`(`:208-213`), 기다림 `:214-230`. `GONE_WAIT_SECONDS = 2.0` | `rust/rcmw/src/session.rs:160-231` · `:33` | 세 창이 Rust 에도 같다 → 같은 고침 · 같은 로그 글(결정 429 · 430 · 445) |
| F8 | Rust 시험 주입 자리는 `start_of` 하나(`judge_orphan(...)` 는 `&ident::process_start` 를 넘김) | `session.rs:154-165` | EPERM 을 Rust 시험에서 만들 길이 없다(다른 uid 필요) → `send_group` 주입 자리를 더한다(결정 433) |
| F9 | `ident::pid_alive` · `ident::group_alive` 는 EPERM 을 산 것으로 | `rust/rcmw/src/ident.rs:145-165` | 공유 함수 — 바꾸면 러너 · 짝 상태가 같이 바뀐다(F10) |
| F10 | 공유 신원 함수를 쓰는 다른 곳: `pair_state.writer_alive` 가 `_pid_alive` · `process_start` 를 import(`src/remote_ci_monitor/pair_state.py:192-205`), Rust 러너가 `ident::group_alive`(`rust/rcmw/src/runner.rs:575-577`, 쓰임 `:985` · `:995` · `:1018-1021`) · `ident::pid_alive`(`:1197` 시험, `:1340`). Python 러너는 자기 사본 `_group_alive`(`src/remote_ci_monitor/runner.py:665-672`) | grep | 공유 함수는 그대로 두고 판정 안에서만 다시 본다(결정 431). scenario-author 의 XR17 · XR18 · Q6 이 필요 없어진다(§12) |
| F11 | 러너는 이미 「좀비 리더는 그룹에 남는다」를 안다: `_abandon` · `_reap_group` docstring, Rust `signal_group` 의 「그룹에 못 보내면(EPERM) 아직 안 거둔 프로세스에만」 | `runner.py:640-662` · `:675-684`, `rust/rcmw/src/runner.rs:562-573` | EPERM = 「좀비만 남은 그룹」이 레포의 기존 이해와 맞다. 그래도 진짜 권한 오류와 구별해야 해서 「사라질 때까지 기다림」으로 확인(결정 430 · 445) |
| F12 | `prepare_sessions` 가 같은 주인의 죽은 세션마다(`sorted(base.iterdir())`, `:2105`), 그 안의 잡마다 `judge_orphan` → 하나라도 확인 안 되면 로그 「dead session <8자>: process identity unknown — keeping its group held, checking again later」 + `unverified_sessions` | `remote_worker.py:2090-2137` (세션 고리 `:2105`, 잡 고리 `:2115-2119`, 판정 `:2117`, 로그 `:2122-2127`, 목록 `:2133`). Rust 는 `SessionDir::prepare`(`rust/rcmw/src/session.rs:545`) 의 세션 고리 `:576` · 잡 고리 `:591-594`(판정 `:594`) | UNKNOWN 하나로 등록이 그 잡을 닫지 않는다. 세션마다 · 잡마다 차례로 판정한다 → 판정 안의 기다림은 그 시작이 보는 모든 죽은 세션의 잡 수만큼 쌓인다(F38). 그래서 기다림은 등록 전 판정 한 번에 몫 하나(결정 446, §4.11) |
| F13 | 「모름」 잡은 `D.ok_at + self_stop_threshold(G, grace_J)` 에 재확인. 문턱 = `G − (15 + grace_J + 10)` | `remote_worker.py:2160-2179` · `:2290-2293` · `HEARTBEAT_DEADLINE_SECONDS = 15`(`:128`) · `SELF_STOP_SLACK_SECONDS = 10`(`:132`) | e2e 설정 `disconnect_grace_seconds = 90`(`tests/test_e2e_worker.py:95`) · `grace_seconds = 2`(`:89`) → 90 − 27 = 63 초 > 시험의 `wait_state(jid, TERMINAL, 30)`(`tests/test_e2e_worker_impl_m5u.py:673`). 재확인 시각은 그대로 두고(결정 320 · 327) 첫 판정을 고친다 |
| F14 | Rust 재확인도 같은 `session::judge_orphan` 을 부른다 | `rust/rcmw/src/worker.rs:2043-2083` | 판정만 고치면 재확인도 같이 고쳐진다(재확인 행을 따로 두지 않음) |
| F15 | 감독자(그룹 리더)는 부모가 죽으면 0.25 초 안에 알아채고 그룹에 SIGTERM 한 뒤, 남은 멤버가 없을 때까지 `ps` 로 보고(grace 가 지나면 그룹 SIGKILL) 끝난다: Rust `watch_parent`(`rust/rcmw/src/supervise.rs:433`, 부름 `:494` · `:499`) · `members_left`(`:371-408`, 고리 `:504-510`). Python `watch_parent`(`src/remote_ci_monitor/job_supervisor.py:182`) · `_members_left`(`:72-98`, 고리 `:199-202`). 둘 다 `ps -A -o pid= -o pgid=` 를 읽고 자기와 그 `ps` 만 뺀다(Rust `members_in` `:357-368`, 비교 `:364`; Python 비교 `:96`) — 상태 칸을 보지 않으므로 **좀비 멤버도 센다**(측정 M8: 이 명령이 좀비를 줄에 낸다) | 코드 · M8 | (1) 정상 퇴장(쓸기가 끝남)에서는 감독자가 끝날 때 그룹에 자기 말고 아무도 없다 → 남는 것은 좀비가 된 감독자 하나 = 창 (b). (2) 창 (c) 는 감독자가 쓸기를 마치지 못하고 끝날 때 열린다: grace 뒤 그룹 SIGKILL 이 감독자 자신도 죽인다(Rust `:496` · `:506`, Python `:194` · `:201`, 주석 「감독자 자신도 함께 끝난다」). e2e `grace_seconds = 2`(F13)라 부하에서 쓸기가 2 초를 넘으면 이 길이다. 그때 리더와 멤버를 launchd 가 제 순서로 거둔다 — 리더가 먼저 거둬지면 좀비 멤버만 든 그룹이 남는다. 그 상태는 짧다: 이 꼴(부모가 이미 끝난 리더 + 그 자식 멤버, 그룹 SIGKILL · 또는 좀비 멤버를 쥔 리더만 SIGKILL)에서 그룹이 ESRCH 가 되기까지 300 회 최대 0.7 ms(M11, 4판). 감독자는 고치지 않는다 |
| F16 | Python `_lane_loop` 은 들어오자마자 claim 한다. 지터(`_backoff`, `[base, 2·base)`)는 빈 204 뒤(`:3227-3228`)와 오류 뒤(`:3180` · `:3211` · `:3214`)에만 | `remote_worker.py:3138-3146` · `:3148-3236`, `CLAIM_MIN_INTERVAL = 1.0`(`:87`) · `RETRY_WAIT_SECONDS = 2.0`(`:88`) | 첫 바퀴에는 지터가 없다 → 첫 claim 앞에 대기를 더한다(결정 434) |
| F17 | Rust `lane_loop` 도 같다: 바로 claim, `backoff` 는 오류 뒤(`:1290`) · 빈 204 뒤(`:1296-1297`) | `rust/rcmw/src/worker.rs:1213-1300` · `backoff` `:838-845` · `CLAIM_MIN_INTERVAL` `:223` · `RETRY_WAIT_SECONDS` `:225` | 같은 고침. `backoff` 의 xorshift 를 `rand01` 로 떼어 둘이 나눠 쓴다(결정 434) |
| F18 | 레인 스레드는 등록 · 측정 · 첫 heartbeat 뒤 한꺼번에 뜬다: Python `range(1, lanes + 1)` 스레드(`remote_worker.py:3826-3832`, 그 앞 `heartbeat_once()` `:3822`), Rust `for lane in 1..=self.h.lanes`(`worker.rs:2189-2195`, 그 앞 `heartbeat_guarded()` `:2182`) | 코드 | 첫 heartbeat 이 `paused` 를 먼저 싣는다(`remote_worker.py:2820`, `worker.rs:1078`) → 일시정지 중 시작하면 레인들이 첫 claim 대신 `wait(1.0)` 격자에 들어간다(`remote_worker.py:3161-3164`, `worker.rs:1225-1229`). 흩기를 고리 앞에 두면 각 레인의 위상이 그 격자에서도 남는다(결정 436) |
| F19 | 서버의 요청 세마포어: `self.slots = threading.BoundedSemaphore(max_concurrent_requests)`(`src/remote_ci_monitor/server.py:6927`), 못 잡으면 503 `too many concurrent requests`(`:5946-5949`). SSE 는 따로(`:5940` 앞) | `config.py:102` `max_concurrent_requests: int = 32` | `/api/status` 도 같은 32 칸을 쓴다 |
| F20 | long-poll claim 은 동시에 8 개까지 기다린다 | `src/remote_ci_monitor/remote_workers.py:82` `CLAIM_WAIT_SLOTS = 8` · `:413` | e2e `worker_claim_wait_seconds = 2`(`tests/test_e2e_worker.py:94`) — 8 칸이 2 초씩 잡히고 나머지 40 은 SQLite 쓰기에 줄을 선다 |
| F21 | 워커의 claim 503 은 이미 `[2, 4)` 초 뒤 다시 한다: Python `remote_worker.py:3210-3212`, Rust `worker.rs:1287-1290` | 코드 | 워커는 503 에서 스스로 회복한다 — 해가 되는 것은 같은 순간의 `/api/status` 503 이다. 그래서 e2e 는 `/worker/*` 503 을 단언하지 않는다(2판, XR19 · XR20) |
| F22 | RW12(c) 시험: `cross.spawn_impl("rust", url=rec.url, lanes=48, timeout=60)`(`tests/test_e2e_worker_impl_m5u.py:1044`) 안의 `wait_registered` 가 먼저 `/api/status` 를 읽고, 그 뒤 12 초 표본 · `assert set(codes) == {200}`(`:1054`) | 시험 `:1028-1075` | 표본이 등록 직후 시작 → 시작 몰림 창에 떨어진다 |
| F23 | 등록 대기 도우미 둘이 상태 코드를 안 본다: `WorkerProc.wait_registered`(`tests/test_e2e_worker.py:557-576`), `GWorker.wait_registered`(`tests/test_e2e_worker_grace_m5tb.py:138-156`) — `_, doc = self.server.get(...)` 뒤 `remote_lanes(doc)` 가 `doc["server"]["workers"]`(`tests/test_e2e_worker.py:392`) | 시험 코드 | 503 본문 `{"error": ...}` → `KeyError: 'server'`(잡 4613 · 4617). scenario-author 가 같은 꼴로 든 `tests/test_e2e_worker_m5q.py:148` 은 HTTP 가 아니라 `self.srv.store.get_worker` 를 읽는다 → 대상 아님(§12) |
| F24 | 다중 레인을 원격 워커 **프로세스**로 띄우는 e2e 는 RW12(c) 하나. 다른 워커 e2e 는 모두 `--lanes 1`(`tests/test_e2e_worker.py:12` · `:535`, `tests/test_e2e_worker_m5q.py:123`, `tests/test_e2e_m5n.py:176`) | grep `--lanes` | 레인 1 을 그대로 두면 다른 e2e 의 시간은 안 바뀐다 |
| F25 | 레인 2 로 `RemoteWorker` 를 같은 프로세스에서 돌리는 단위 시험: `tests/test_worker_m5q_drain.py` 의 `Rig.worker` 기본값이 `lanes: int = 2`(`:160`) — 그 파일의 rig 시험은 `lanes=1` 을 넘기지 않는 한 모두 레인 2 다(1판은 `:619` · `:789` · `:846` 셋만 들었다). Rust 는 `worker::tests::rw21_drain_a_the_running_job_is_reported_then_the_worker_execs_restart`(`rust/rcmw/src/worker.rs:4498`, `following_worker(…, 2, …)` `:4504`) 하나. `rand_fn` 을 주입하는 시험은 `tests/test_pairing_worker_e2e.py:577` · `tests/test_worker_client.py:553` 둘 | grep `lanes=2` · `following_worker(` | 레인 2 가 최대 1 초 늦게 첫 claim → 측정 M10 으로 영향을 봤다(§9 R3) |
| F26 | Rust 시험이 `lane_loop` 을 직접 부를 때는 모두 레인 1(`worker.rs:3742` · `:3780` · `:3895` · `:3903`). Python 도 `_lane_loop(1)` 만(`tests/test_pairing_worker_e2e.py:592` · `:858`, `tests/test_worker_outbox_m5tb.py:1294`, `tests/test_worker_selfstop_m5tb.py:1196`) | grep | 레인 1 즉시 → 기존 시험 영향 없음 |
| F27 | cargo 시험은 `scenario_trace.py` 에 안 잡힌다(`tools/scenario_trace.py:22-25` · `:310-326`, `test_*.py` 만). m5u 는 pytest 래퍼가 접두어별 「N passed」 ≥ 기대 수를 단언(`tests/test_rust_session_m5u.py:28-33` · `:37-50`) | m5u F35 | Rust 행은 래퍼에 `xr` 접두어 묶음을 더하고 래퍼 이름에 태그 |
| F28 | 워커 로그 계약 RW34: `tests/vectors/worker/log_contract.json` + 스캐너가 `E2E_FILES` 다섯(`tests/test_worker_vectors_m5u.py:756-762`)의 로그 단언을 본다. `test_e2e_worker_impl_m5u.py` 는 그 다섯에 없다 | `tests/test_worker_vectors_m5u.py:741` · `:915` | 새 로그 줄을 그 다섯 파일에서 단언하면 벡터에 더해야 한다. XR13 의 「없음」 단언은 impl_m5u 파일이라 대상 아님 |
| F29 | e2e 서버 일시정지는 admin 의 `POST /pause` · `/resume`(`server.py:6291-6295`) | 코드 | XR28 의 수단 |
| F30 | 「좀비 리더가 그룹을 붙든다」는 이 레포에서 이미 두 번 고쳤다: `e316b7e1 fix(rust): 호스트 명령이 우두머리를 거두기 전에 그룹을 끝낸다`, `5733516e fix(rust): 프로브 우두머리를 끝낼 목록에서 뺀 뒤에 거둔다` | `git log origin/dev --grep=좀비` | edge-scope: 보고된 적 있음 → 좀비 행(XR10 · XR11 · XR12 · XR31 · XR34 · XR35)은 common |
| F31 | 기존 변이 닻(고침이 지켜야 할 줄): Python `m5tb-leaderless-group-confirmed` 의 `old` = `        if _group_alive(pgid):\n            log(f"orphan #{job_dir.name}: leader gone`(`scripts/mutcheck.py:5321-5329`), `orphan-kill-no-lstart` 의 `    if recorded != now:  # mutcheck: orphan-kill-no-lstart\n`(`:5289-5296`). Rust `rs-m5tb-leaderless-group-confirmed`(`:11751-11755`, `session.rs:192` 의 표식 줄), `rs-orphan-ps-failure-same-process`(`:11993-11998`, `session.rs:198` 의 `let now = start_of(pgid);` 줄), `rs-orphan-kill-no-lstart`(`:11717`), `rs-orphan-term-ignoring-group-left`(`:12003-12011`) | `grep -n 'name="orphan\|name="rs-orphan\|leaderless' scripts/mutcheck.py` | 결정 445 의 기다림은 `if _group_alive(pgid):` / `if ident::group_alive(pgid) {` **앞에** 한 줄로 넣어 그 닻을 그대로 둔다. 창 (a) 의 다시 보기는 `let now = start_of(pgid);` 줄 뒤에 둔다 |
| F32 | 드레인은 살아 있는 레인이 모두 「잡 없이 기다림」에 들어가야 끝난다: Python `_drained` 의 `alive <= self._idle_lanes`(`remote_worker.py:2984-2985`), Rust `drained` 의 `alive.is_subset(&st.idle)`(`rust/rcmw/src/drain.rs:194`). 레인은 고리 안 `_lane_waits` / `drain.lane_waits`(`remote_worker.py:2958-2965`, `drain.rs:177-185`)에서만 그 표시를 한다 | 코드 | 첫 claim 을 기다리는 레인은 살아 있되 아직 idle 이 아니다 → 드레인이 그 레인을 건너뛰지 않고 최대 1 초 더 기다린다(안전 쪽). 기다림이 끝나면 고리 첫 검사가 `_lane_waits` 라 claim 없이 idle 이 된다 |
| F33 | 기존 그룹 시험 도우미: Python `_spawn_group`(`tests/test_worker_session_m5tb.py:1236-1240`) 은 `start_new_session=True`(`:1237`)로 새 세션을 만들고 리더를 스레드에서 곧바로 거둔다(`:1239`). Rust `spawn_group`(`rust/rcmw/src/session.rs:866-880`) 은 `pre_exec` 에서 `libc::setsid()`(`:871`) 하고 스레드에서 거둔다(`:877-879`). 기존 RL31 (b) 시험: Python `test_rl31_a_leaderless_group_is_unknown_and_left_alone`(`tests/test_worker_session_m5tb.py:1349`, `judge_orphan(d, 1, …)`), Rust `rl31_a_leaderless_group_is_unknown_and_left_alone`(`session.rs:1340`, 리더 `sh -c 'sleep 30 & echo $! > …; exit 0'` `:1343-1344`, 로그 목록을 정확히 한 줄로 단언 `:1356-1357`). 둘 다 시각을 단언하지 않는다 | grep · 읽기 | (1) 결정 445 뒤에 두 RL31 (b) 시험은 단언 그대로 통과하고 2 초 늘어난다. 기다림의 시각은 새 XR36 이 본다. (2) 이 도우미들로는 「리더 그룹 안의 좀비 멤버」를 만들 수 없다: 좀비로 남으려면 멤버가 시험 프로세스의 자식이어야 하고, 그 자식을 다른 세션(setsid)의 그룹에 넣는 `setpgid` 는 EPERM 이다. 그래서 XR34 · XR35 · XR37 의 실제 좀비는 리더를 **시험 세션 안의 자기 그룹**으로 만든다 — Python `subprocess.Popen(…, process_group=0)`(Python 3.11+, `pyproject.toml:13` `requires-python = ">=3.11.4"`), Rust `std::os::unix::process::CommandExt::process_group(0)` — 그리고 멤버를 `process_group=<리더 pid>` / `.process_group(<리더 pid>)` 로 넣는다(측정 M8 (2) 가 이 준비로 쟀다, §3.2.1). (3) Rust 의 `sh -c 'sleep N & …; exit 0'` 꼴(RL31 시험)은 멤버가 고아가 되어 launchd · init 이 거둔다 → 「끝나 가는 멤버」 쌍둥이(XR35 · XR37 Rust)의 OS 무관 준비로 쓴다 |
| F34 | 로그 글을 찾는 곳 둘: (1) live 수락 시험의 정적 잠금 `tests/test_acceptance_m5tb_live.py:548` 「orphan #{job_dir.name}: leader gone but its group is alive」. (2) 실기 하네스 `scripts/acceptance/m5tb_live.sh:2897-2902`(RL15 마지막 단계): 워커와 감독자를 함께 죽인 뒤(`:2897`) `W_LANES=2 worker_start rl15 …`(`:2900`) → `sleep 5`(`:2901`) → `grep -q "orphan #$x3: leader gone but its group is alive" "$W_LOG"`(`:2902`), 판정 `leader_line`(`:1477`). 같은 글은 로그 모음 패턴 `WORKER_LINES`(`:334`)에도 있다. `worker_start` 는 `wait_registered "$name" 30`(`:2273`)으로 등록을 30 초까지 기다린 뒤 돌아온다. 워커는 판정을 등록 **전에** 한다: Python `prepare_sessions()`(`remote_worker.py:3797`) → `send_dead_queues()`(`:3799`) → `register()`(`:3801`), Rust `SessionDir::prepare`(`worker.rs:2114`) → `send_dead_queues`(`:2127`) → 등록. 로그는 바로 나간다(Python `print(…, file=sys.stderr, flush=True)` `remote_worker.py:1609`, Rust `Notes::log` 가 콜백을 바로 부름 `session.rs:503-505`) | grep · 읽기 | 결정 445 는 로그 글을 바꾸지 않는다. 그 줄은 2 초 늦게 나오지만 여전히 등록보다 먼저라 `worker_start` 가 돌아올 때 이미 `$W_LOG` 에 있다 — 2 초는 `wait_registered` 의 30 초 안에서 쓰이고 `sleep 5` 의 여유는 줄지 않는다. 하네스는 고치지 않는다(§5 PR1, §12) |
| F35 | 등록 전 판정의 기존 비용: 신원이 맞는 그룹이 SIGTERM 을 무시하면 `grace_seconds` + 2 초를 기다린다(Python `remote_worker.py:1438-1447`, Rust `session.rs:214-224`), 기본 `grace_seconds = 10`(`src/remote_ci_monitor/config.py:534`) → 잡 하나에 최대 12 초. 그 그룹은 SIGKILL 을 받아 사라지므로 다음 시작에서는 다시 비용을 치르지 않는다. 레인 수는 어느 워커든 1~64(`config.py:2107-2108` 의 검사 — 지금 설정만이 아니라 죽은 워커도 이 검사를 지나 떴다). 러너는 잡이 끝날 때 남은 그룹을 거둔다(`src/remote_ci_monitor/runner.py:675-684` `_reap_group`). 재확인은 잡마다 따로 도는 타이머 스레드다(Python `threading.Timer` `remote_worker.py:2176`, Rust `worker.rs:2071`) — heartbeat 를 막지 않고 서로 쌓이지 않는다. 재확인이 또 「모름」이면 로그 한 줄만 남기고 끝난다(Python `remote_worker.py:2188-2190`, Rust `worker.rs:2081-2087`) | 코드 | 3판은 「기존 grace 길(잡마다 12 초)보다 작다」로 2 초 기다림을 받아들였다. 틀렸다: grace 길의 그룹은 그 시작에서 사라지지만, 기다림이 2 초를 다 쓰는 그룹(산 멤버 · 진짜 EPERM)은 일부러 건드리지 않으므로 다음 시작에도 남아 다시 2 초를 쓴다(F38). 결정 446 |
| F36 | Rust cargo 래퍼: `ran()` 이 접두어마다 `passed >= want`(`tests/test_rust_session_m5u.py:28-33`), 파일 전체는 cargo 가 없을 때만 건너뜀(`:25` `pytest.mark.skipif(not rust_tool.AVAILABLE, …)`). `rust_tool.cargo_test` 는 `cargo test --locked -- <접두어>` 의 통과 수(`tests/rust_tool.py:370-378`) — 접두어는 이름의 부분 문자열로 거른다. 레포에 `#[cfg(target_os = "macos")]` 가 이미 있다(`rust/rcmw/src/runner.rs:51` · `:495`, `supervise.rs:45` · `:684`). 워커 쪽 래퍼 `tests/test_rust_worker_m5u.py` 의 `ran(request, prefix, expected)`(`:69-71`)는 접두어 하나에 기대 수 하나 | 코드 | `#[cfg(target_os = "macos")]` 시험은 비 macOS 에서 컴파일되지 않아 통과 수가 모자란다 → 래퍼의 기대 수를 플랫폼으로 나눈다(결정 442). 래퍼는 cargo 와 같은 머신에서 돌아 `sys.platform` 이 시험 바이너리의 대상과 같다. PR2 의 래퍼도 기대 수를 적는다(§4.9, 3라운드 A2) |
| F37 | Rust 워커에 시험 빌드 전용 도달 기록이 있다: `#[cfg(test)] fn reach(&self, at: &'static str)` 가 `self.reached`(`rust/rcmw/src/worker.rs:669`, 워커 하나에 목록 하나 — 레인들이 같이 쓴다)에 넣는다(`:829-831`, 비시험 빌드는 빈 함수 `:835`). 기존 쓰임 `reach("await_queue")`(`:1836`), 시험이 `lock(&w.reached).contains(&"await_queue")`(`:3984`). 난수 상태는 `rand: Mutex<u64>`(`:677`, 시드 `:725`)이고 `backoff`(`:838-845`)가 xorshift 로 읽는다. 시험이 `lane_loop(1)` 을 직접 부르는 길이 이미 있다(`:3742`, 워커는 `worker_at` `:2685`) | 코드 | XR22 의 Rust 관찰(「레인 1 은 첫 claim 앞에서 기다리지 않는다」)을 이 기록으로 본다 — Python 의 「`stopping.wait` 0회」와 같은 꼴(결정 443). 기록이 워커 하나에 하나라 다른 레인이 `"first_claim_wait"` 를 넣으면 레인 1 의 관찰이 흐려진다 → XR22 는 `lane_loop(1)` 을 직접 부르거나 레인 하나짜리 워커로 준비한다(3라운드 참고). XR24 Rust 는 같은 모듈 시험이 `w.rand` 에 시드를 넣어 `rand01()` 이 0.95 이상이 되는 시드를 고른 뒤(시드를 바꿔 가며 `rand01` 을 불러 보고, 고른 시드를 다시 넣는다) `lane_loop(2)` 를 부른다 |
| F38 | 죽은 세션 D 의 폴더와 잡 폴더가 남는 규칙: (1) 등록 뒤 `_settle_reported` 는 **확인된** D 의 폴더만 지운다(`remote_worker.py:2146-2158`, Rust `settle_reported` `session.rs:634-646`). 「모름」 D 는 재확인이 쓰므로 남기고, 재확인이 확인해도 폴더를 지우지 않는다(`recheck` `remote_worker.py:2182-2206` 에 `rmtree` 없음, Rust `recheck` `worker.rs:2081` 에 `remove_dir_all` 없음). (2) 남은 D 는 시작 청소 `sweep_sessions` 가 폴더 mtime 이 7 일 넘고 잠글 수 있을 때만 지운다(`remote_worker.py:1488-1507`, `WORKSPACE_KEEP_DAYS = 7` `:94`; Rust `session.rs:469-487` · `:31`). 그 전까지 **시작마다** `prepare_sessions` 가 그 D 를 다시 잠가 다시 판정한다(F12). (3) D 의 잡 폴더 수 J_D: 그 워커가 죽을 때 돌던 잡(≤ 그 워커의 레인 수 ≤ 64) + 그 세션 동안 끝났지만 그룹을 확인 못 한 표식(irreversible) 잡(`_group_unconfirmed` 에 넣고 폴더를 남김, `remote_worker.py:3622-3623` · `_forget_job_dir` `:2242-2244`; Rust `job_finished` `session.rs:683-686` · `forget_job_dir` `:690-692`) — 뒤의 것은 세션당 상한이 없다. 끝난 다른 잡의 폴더는 지운다(`:2245-2247`) | 코드 | 3판 설계(잡마다 제 2 초)의 등록 지연은 시작 한 번에 2 초 × N, N = 이 시작이 잠그는 모든 D(7 일 안)의 잡 폴더 가운데 첫 검사 뒤에도 그룹이 남는 잡 수 = Σ_D J'_D(J'_D ≤ J_D). 그런 그룹은 RL31 (b) 규칙대로 건드리지 않으므로 남고, 크래시 · 재시작 고리에서 크래시마다 D 가 늘면 N 이 늘어 시작마다 더 늦어진다 — 고정된 상한이 없다. 3판의 「한 죽은 세션에 최대 128 초」·「J ≤ 레인 수」는 상한이 아니었다(3라운드 B1). → 결정 446 을 다시 정함: 시작 한 번에 몫 하나(§4.11) |
| F39 | 레인 고리의 머리가 정지를 다시 본다: Python `while not self.stopping.is_set():`(`remote_worker.py:3149`), Rust `while !self.stopping.is_set() {`(`worker.rs:1214`). 고리 뒤에는 아무 일도 하지 않는다(Python `_lane_loop` 은 `:3237` 의 `break` 로 끝나고, Rust `lane_loop` 은 `:1317` 에서 끝남) | 코드 | 흩기 대기 뒤 `if … stopping.wait(delay): return` 의 결과를 버려도 고리 머리가 정지를 보고 claim 0 으로 끝난다 — 3판 변이 `first-claim-ignores-stop` · `rs-first-claim-ignores-stop` 은 원본과 같게 군다(죽일 수 없는 변이, 3라운드 A1). 지켜야 할 것은 「대기가 정지로 끊긴다」이다 → 변이를 `*-wait-not-interruptible` 로 바꾸고 XR24 가 돌아오는 시각을 본다 |

### 3.2 실측

M1~M7 은 조사 보고서 `flaky-races-20261202.md` 에서 옮긴 값이다. in 파일 §5 가 다시 재지 않아도 된다고 했으므로 이 계획은 그 값을 다시 재지 않았다. M8~M11 은 리드가 잰 값이다. 2판의 값은 명세에 싣지 않은 스크립트로 잰 것이어서 3판에서 §3.2.1 에 실은 스크립트로 M8~M10 을 다시 쟀다. 그래서 이 표의 M8~M10 에는 3판의 값만 싣는다. M11 은 4판에서 더했다. 3라운드 지적 B3 에 따르면 M9 는 산 고아가 끝난 뒤 거둬지는 시간이다. 그런데 §4.10 · XR13 · R10 이 기대는 것은 부모가 죽어 launchd 로 넘어간 그룹이 사라지는 시간이다. 그 그룹에는 이미 좀비가 된 멤버도 들어 있다. 그래서 그 꼴 그대로 다시 잰 것이 M11 이다. 누구든 §3.2.1 의 명령으로 다시 돌릴 수 있다. 공용 기계에 부하를 일부러 걸지는 않았다. 잰 방법은 행마다 적었다.

| # | 값 | 잰 방법 | 설계에 주는 것 |
|---|---|---|---|
| M1 | `[ship]` 시험: 부하에서 60 회 중 1 회 실패(같은 메시지 `job #1 is running`), 부하 없이 40 회 중 0 회 | 같은 시험 루프 둘(각 30 회) + 동시에 `pytest -n 8 tests/test_e2e_worker_grace_m5tb.py tests/test_e2e_worker.py`. 실패한 판의 Python 워커 로그: `orphan #1: cannot verify process 76593 — not touching it` → `dead session 9c9268d5: process identity unknown …` | 창 (a) 가 CI 실패의 원인. 부하 루프의 기준선(XR16) |
| M2 | 좀비 리더 → `unknown` 0.01 초, 로그 없음(창 b). `process_start` 를 「리더를 죽이고 거둔 뒤 읽기」로 바꿈 → `unknown` + `cannot verify process` 줄(창 a) | `judge_mech.py`(보고서 폴더, 워크트리 venv) — 결정적 | 두 창 모두 주입으로 결정적으로 재현된다 → 단위 시험이 고치기 전에 빨갛다(XR8 · XR10) |
| M3 | 제안 고침으로 두 창 모두 `confirmed`, 산 그룹 + `ps` 실패는 여전히 `unknown`(신호 0) | `judge_fixed.py` | 고침이 RL31(a) 를 깨지 않는다(XR5) |
| M4 | RW12(c) 측정 8 회: 6 회에서 첫 claim 일부가 503(판마다 17 · 0 · 0 · 2 · 2 · 14 · 2 · 5 개), 모두 첫 claim 뒤 0.01 초 안. 그 뒤 503 0. 첫 48 claim 이 8~18 ms 안에 도착. 1 회는 50 ms `/api/status` 폴링이 t = 0.01 초에 503 | `rw12_measure.py`, 시험 서버 포트 8890–8892, data_dir `~/.local/share/rcm-devtest-flaky`(지움) | 몰림은 시작 첫 바퀴에만 있다 → 첫 claim 만 흩으면 된다(결정 434) |
| M5 | RW12(c) 시험 전체 20 회 중 1 회 `KeyError: 'server'`(잡 4613 · 4617 과 같은 꼴), 머신 부하 평균 약 15 | 시험 루프 | XR27 기준선. 도우미가 503 을 KeyError 로 숨긴다(결정 437) |
| M6 | rcm-ci 실패 잡: 4621(`[ship]`, `tests/test_e2e_worker_impl_m5u.py:673`), 4592(`:1054` `[200, 503]`), 4613 · 4617(`tests/test_e2e_worker.py:392` KeyError) | 보고서 §1 · §2 | — |
| M7 | 정상 상태 지터의 효과(M5f): 128 레인 claim 503 406 → 36 | `docs/m5f-workplan.md:603` | 같은 지터를 첫 바퀴에도. 지터 뒤에도 claim 503 은 0 이 아니다 → e2e 는 `/worker/*` 503 을 단언하지 않는다 |
| M8 | macOS 27.2.1(10 코어, 이 워크트리 머신) 좀비 동작, 2026-12-02: (1) 거두지 않은 자식(좀비)이 `ps -A -o pid= -o pgid=`(LC_ALL=C)의 줄에 나온다, `ps -o stat=` = `Z`, 자기 좀비에 `kill(pid, 0)` 은 **성공**, `ps -o lstart= -p <좀비>`(LC_ALL=C TZ=UTC) 는 종료 0 과 시작 문자열. (2) 리더를 이 프로세스 세션 안의 자기 그룹으로(`process_group=0`), 멤버를 그 그룹에(`process_group=<리더>`) 띄우고, 멤버는 좀비로 두고 리더만 SIGKILL · wait: `kill(리더, 0)` = ESRCH, `killpg(리더, 0)` = **EPERM**, `killpg(리더, SIGTERM)` = EPERM. 멤버를 거둔 뒤 `killpg(리더, 0)` = ESRCH | §3.2.1 `zprobe.py` 의 `m8()`, 1 회 — 결정적(2판 때와 같은 답) | (1) 감독자의 `members_left` 는 좀비를 센다(F15) · 좀비 리더의 신원은 읽힌다(결정 432). (2) 창 (c) · 창 (a) 뒤의 상태가 macOS 에서 실제로 「리더 없음 · 그룹 산 것」으로 읽힌다 → 결정 445 · 429. (2) 의 준비가 XR34 · XR35 · XR37 실제 좀비의 준비다(F33) |
| M9 | launchd 가 고아를 거두는 시간: 중간 프로세스가 손자를 띄우고 끝나 손자가 고아가 된 뒤, 손자가 막고 있는 파이프의 쓰는 끝을 닫은 순간부터 `kill(손자, 0)` 이 ESRCH 가 될 때까지(손자가 깨어나 끝나는 시간 + 거둬지는 시간 — 거두는 시간의 위 한계). 300 회: 중앙값 0.0008 초, p95 0.0008, p99 0.0009, 최대 0.0009 초. 그때 부하 평균(1 · 5 · 15 분) 6.61 · 11.39 · 14.95 | §3.2.1 `zprobe.py` 의 `m9(300)`, 0.5 ms 폴링, `time.monotonic()` | launchd 로 넘어간 **산** 고아가 끝나 거둬지는 시간 — 감독자(리더)가 끝날 때의 꼴. 멤버가 이미 좀비인 꼴은 M11 이 잰다(4판) |
| M11 | 부모가 이미 끝나 launchd 의 자식인 리더 S(자기 그룹)와 그 자식 멤버 C(같은 그룹) — F15 (2) 의 꼴. Z: C 가 먼저 끝나 좀비(S 가 거두지 않음), S 만 SIGKILL → 신호 직전부터 `killpg(S, 0)` 이 ESRCH 가 될 때까지(EPERM 은 아직, M8 (2)) 300 회: 중앙값 0.0006 초, p95 0.0007, p99 0.0007, 최대 0.0007 초. K: C 는 산 채 그룹 SIGKILL(감독자가 grace 뒤 자기 그룹에 보내는 것) → 같은 잼 300 회: 중앙값 0.0007, p95 0.0007, p99 0.0007, 최대 0.0007 초. macOS 27.2.1, 10 코어, 2026-12-02, 부하 평균(1 · 5 · 15 분) 3.93 · 8.72 · 11.71 | §3.2.1 `zreap.py 300`, 0.5 ms 폴링, `time.monotonic()` | 창 (c) 의 「좀비 멤버만 든 그룹」은 부모가 죽은 뒤 1 ms 안에 사라진다 — 기다림 2 초(결정 429 · 430 · 445)는 잰 최대의 2800 배가 넘는다. §4.1 · §4.10 · XR13 · R10 의 근거. 1 분 부하 평균 15 의 값은 `—`(§3.3) |
| M10 | 첫 claim 흩기를 가장 나쁜 값으로 흉내 내고 `tests/test_worker_m5q_drain.py` 를 돌림: 레인 ≥ 2 가 첫 claim 전에 `stopping.wait(0.999)` → **44 passed in 61.53s**(`-n 0`, 3판에서 1 회. 2판에서도 두 번 44 개 통과). 대조: 기다림을 25 초로 하면 `test_once_lane_409_drains_then_ends_with_2` 가 `tests/test_worker_m5q_drain.py:624` 에서 부른 `Rig.until`(`:201`, 20 초)에서 `AssertionError`(1 failed in 21.65s) — 흉내가 실제로 걸렸다는 확인. 부하 평균 6.93 · 11.15 · 14.78 | §3.2.1 `zdelay_plugin.py`(`RemoteWorker._lane_loop` 을 감쌈) | 레인 2 rig 시험은 레인 2 의 첫 claim 시각에 기대지 않는다 → `rand_fn` 주입 같은 rig 변경이 필요 없다(§9 R3). Rust `rw21_drain_a_…` 는 흉내를 못 냈다 — P2 가 고친 뒤 돌린다 |

#### 3.2.1 재현 스크립트 (M8 · M9 · M10 · M11)

이 스크립트들은 레포에 넣지 않고 명세에 글로만 싣는다. 아무 빈 임시 폴더에 저장해서 돌리면 된다. 운영 서버와 시험 서버는 쓰지 않는다. M9 와 M11 은 300 번씩 fork 하는 가벼운 고리다. M10 은 시험 파일 하나를 돌린다.

M8 과 M9 는 `zprobe.py` 로 잰다. 아래 명령으로 돌린다. `process_group=` 인자를 쓰므로 Python 3.11 이상이 필요하고, macOS 의 `/usr/bin/python3` 는 쓰지 않는다.

```sh
<워크트리>/.venv/bin/python -I zprobe.py 300
```

```python
"""M5x M8 · M9 측정: macOS 좀비와 고아 거두기. 사용: python -I zprobe.py [회수]"""

import errno
import os
import signal
import statistics
import subprocess
import sys
import time

ENV = dict(os.environ, LC_ALL="C", TZ="UTC")


def err(fn, *a):
    try:
        fn(*a)
        return "ok"
    except OSError as e:
        return errno.errorcode[e.errno]


def ps(*args):
    r = subprocess.run(["ps", *args], capture_output=True, text=True, env=ENV)
    return r.returncode, r.stdout.strip()


def stat_of(pid):
    return ps("-o", "stat=", "-p", str(pid))[1]


def wait_zombie(pid):
    for _ in range(500):
        if stat_of(pid).startswith("Z"):
            return True
        time.sleep(0.01)
    return False


def m8():
    # (1) 거두지 않은 자식 = 좀비
    z = subprocess.Popen(["/usr/bin/true"])
    assert wait_zombie(z.pid)
    rows = ps("-A", "-o", "pid=", "-o", "pgid=")[1].splitlines()
    listed = any(line.split()[0] == str(z.pid) for line in rows)
    rc, lstart = ps("-o", "lstart=", "-p", str(z.pid))
    print(
        f"M8(1) zombie {z.pid}: stat={stat_of(z.pid)} listed_by_ps_A={listed} "
        f"kill0={err(os.kill, z.pid, 0)} lstart_rc={rc} lstart={lstart!r}"
    )
    z.wait()
    # (2) 리더(자기 그룹, 이 프로세스의 세션 안 — process_group=0) + 같은 그룹의 좀비 멤버
    # (process_group=리더). 리더만 죽이고 거둔다. setsid 로 만든 리더에는 멤버를 넣을 수 없다(EPERM)
    leader = subprocess.Popen(["/bin/sleep", "30"], process_group=0)
    member = subprocess.Popen(["/usr/bin/true"], process_group=leader.pid)
    assert wait_zombie(member.pid)
    leader.send_signal(signal.SIGKILL)
    leader.wait()
    g = leader.pid
    print(
        f"M8(2) leader {g} reaped, member {member.pid} zombie: kill(leader,0)={err(os.kill, g, 0)} "
        f"killpg(leader,0)={err(os.killpg, g, 0)} "
        f"killpg(leader,SIGTERM)={err(os.killpg, g, signal.SIGTERM)}"
    )
    member.wait()
    print(f"M8(2) member reaped: killpg(leader,0)={err(os.killpg, g, 0)}")


def m9(n):
    times = []
    for _ in range(n):
        r, w = os.pipe()
        rp, wp = os.pipe()
        mid = os.fork()
        if mid == 0:
            g = os.fork()
            if g == 0:
                os.close(w)
                os.read(r, 1)  # 쓰는 끝이 모두 닫히면 EOF 로 깨어나 끝난다
                os._exit(0)
            os.write(wp, str(g).encode())
            os._exit(0)
        os.close(wp)
        g = int(os.read(rp, 32))
        os.close(rp)
        os.waitpid(mid, 0)  # 손자는 이제 고아 — launchd 가 거둔다
        os.close(r)
        t0 = time.monotonic()
        os.close(w)
        while True:
            try:
                os.kill(g, 0)
            except ProcessLookupError:
                break
            time.sleep(0.0005)
        times.append(time.monotonic() - t0)
    times.sort()

    def q(p):
        return times[min(len(times) - 1, int(p * len(times)))]

    print(
        f"M9 n={n} median={statistics.median(times):.4f} p95={q(0.95):.4f} "
        f"p99={q(0.99):.4f} max={times[-1]:.4f} s (pipe close -> kill(pid,0)=ESRCH)"
    )


if __name__ == "__main__":
    print("loadavg before", os.getloadavg())
    m8()
    m9(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
    print("loadavg after", os.getloadavg())
```

3판에서 돌린 출력은 아래와 같다.

```
loadavg before (6.61083984375, 11.390625, 14.94677734375)
M8(1) zombie 18697: stat=Z listed_by_ps_A=True kill0=ok lstart_rc=0 lstart='Wed Dec  2 01:50:25 2026'
M8(2) leader 18702 reaped, member 18703 zombie: kill(leader,0)=ESRCH killpg(leader,0)=EPERM killpg(leader,SIGTERM)=EPERM
M8(2) member reaped: killpg(leader,0)=ESRCH
M9 n=300 median=0.0008 p95=0.0008 p99=0.0009 max=0.0009 s (pipe close -> kill(pid,0)=ESRCH)
loadavg after (6.61083984375, 11.390625, 14.94677734375)
```

M10 은 `zdelay_plugin.py` 로 잰다. 이 파일을 빈 폴더 `<D>` 에 두고 워크트리에서 아래 두 명령을 돌린다. 첫 명령은 0.999 초를 흉내 낸다. 둘째 명령은 대조 실험이라 실패해야 한다.

```sh
PYTHONPATH=<D> ./.venv/bin/python -m pytest -p zdelay_plugin tests/test_worker_m5q_drain.py -n 0
ZDELAY=25 PYTHONPATH=<D> ./.venv/bin/python -m pytest -p zdelay_plugin "tests/test_worker_m5q_drain.py::test_once_lane_409_drains_then_ends_with_2" -n 0
```

```python
"""M5x M10: 레인 2 이상이 첫 claim 전에 ZDELAY 초(기본 0.999, 결정 434 의 가장 나쁜 값) 기다리는
흉내. pytest 플러그인 — `PYTHONPATH=<이 폴더> python -m pytest -p zdelay_plugin …`."""

import os

from remote_ci_monitor import remote_worker as rw

DELAY = float(os.environ.get("ZDELAY", "0.999"))
_orig = rw.RemoteWorker._lane_loop


def _lane_loop(self, lane):
    if lane >= 2 and self.stopping.wait(DELAY):
        return
    return _orig(self, lane)


rw.RemoteWorker._lane_loop = _lane_loop
```

3판에서 흉내는 `44 passed in 61.53s (0:01:01)` 였다. 대조는 `tests/test_worker_m5q_drain.py:624:` 를 거쳐 `tests/test_worker_m5q_drain.py:201: AssertionError` 로 실패했고 `1 failed in 21.65s` 였다.

M11 은 4판에서 더했고 `zreap.py` 로 잰다. 아래 명령으로 돌린다.

```sh
<워크트리>/.venv/bin/python -I zreap.py 300
```

```python
"""M5x M11 측정: 부모가 죽어 launchd 로 넘어간 그룹이 사라지는 시간. 사용: python -I zreap.py [회수]

꼴은 F15 (2) 와 같다: 리더 S(자기 그룹, 부모는 이미 끝나 launchd 의 자식)와 같은 그룹의 멤버 C(S 의 자식).
Z: C 는 먼저 끝나 좀비(S 가 거두지 않음) → S 만 SIGKILL. 좀비 C 가 launchd 로 넘어가 거둬지는 시간.
K: C 는 산다 → 그룹 SIGKILL(감독자가 grace 뒤 자기 그룹에 SIGKILL). S · C 가 함께 죽어 거둬지는 시간.
재는 것: 신호 직전부터 killpg(S, 0) 이 ESRCH 가 될 때까지(EPERM = 좀비만 남음 = 아직)."""

import os
import signal
import statistics
import subprocess
import sys
import time

ENV = dict(os.environ, LC_ALL="C", TZ="UTC")


def stat_of(pid):
    r = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, env=ENV
    )
    return r.stdout.strip()


def group_gone(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def one(kind):
    rp, wp = os.pipe()
    hold_r, hold_w = os.pipe()  # S 와 C(K) 가 막고 있을 파이프 — 둘 다 SIGKILL 로 끝난다
    m = os.fork()
    if m == 0:
        s = os.fork()
        if s == 0:
            os.setpgid(0, 0)
            c = os.fork()
            if c == 0:
                if kind == "Z":
                    os._exit(0)
                os.read(hold_r, 1)
                os._exit(0)
            os.write(wp, f"{os.getpid()} {c}".encode())
            os.read(hold_r, 1)  # S 는 C 를 거두지 않고 막혀 있다
            os._exit(0)
        os._exit(0)  # M 이 끝나 S 는 launchd 의 자식
    os.close(wp)
    s, c = map(int, os.read(rp, 64).split())
    os.close(rp)
    os.waitpid(m, 0)
    if kind == "Z":
        for _ in range(500):
            if stat_of(c).startswith("Z"):
                break
            time.sleep(0.01)
        else:
            raise SystemExit("member never became a zombie")
    t0 = time.monotonic()
    if kind == "Z":
        os.kill(s, signal.SIGKILL)
    else:
        os.killpg(s, signal.SIGKILL)
    while not group_gone(s):
        time.sleep(0.0005)
    dt = time.monotonic() - t0
    os.close(hold_r)
    os.close(hold_w)
    return dt


def report(kind, times):
    times.sort()

    def q(p):
        return times[min(len(times) - 1, int(p * len(times)))]

    print(
        f"M11{kind} n={len(times)} median={statistics.median(times):.4f} p95={q(0.95):.4f} "
        f"p99={q(0.99):.4f} max={times[-1]:.4f} s (signal -> killpg(leader,0)=ESRCH)"
    )


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    print("loadavg before", os.getloadavg())
    for kind in ("Z", "K"):
        report(kind, [one(kind) for _ in range(n)])
    print("loadavg after", os.getloadavg())
```

4판에서 돌린 출력은 아래와 같다.

```
loadavg before (3.92919921875, 8.720703125, 11.71240234375)
M11Z n=300 median=0.0006 p95=0.0007 p99=0.0007 max=0.0007 s (signal -> killpg(leader,0)=ESRCH)
M11K n=300 median=0.0007 p95=0.0007 p99=0.0007 max=0.0007 s (signal -> killpg(leader,0)=ESRCH)
loadavg after (3.9345703125, 8.64208984375, 11.6669921875)
```

### 3.3 재지 않은 것 (`—`)

아래 값은 재지 않았고 `—` 로 둔다. 그 값 대신 무엇으로 보는지를 오른쪽 열에 적었다.

| 값 | 왜 필요한가 | 무엇이 잴 것인가 |
|---|---|---|
| 흩기 뒤 시작 순간의 서버 동시 요청 최댓값 | 32 칸 안의 여유 | `—` — 서버 세마포어 수는 밖에서 안 보인다. 결과(`/api/status` 503 0건)로 본다(XR19 · XR20 · XR27). 보고서도 「48 claims spread over 1 s against 24 free slots … has not been run」 |
| Python 48 레인 시작의 503 기준선 | XR27 Python 루프의 비교값 | `—` — Python 48 레인 e2e 가 지금 없다(F24). PR2 의 새 시험이 처음 잰다(`/worker/*` 503 수도 정보로 남긴다) |
| Linux 에서 좀비만 남은 그룹에 `killpg` 의 답 | 창 (b) · (c) 가 Linux 에도 있는가 | `—` — rcm-ci 는 macOS 한 대(m5u 결정 370). 고침은 ESRCH 만 믿으므로 어느 답이든 안전 쪽(§4.9). 실제 좀비 시험은 macOS 에서만 돈다(결정 442) |
| 1 분 부하 평균 15 에서 launchd 가 좀비만 든 그룹을 거두기까지 걸리는 시간 | 기다림 2 초가 충분한가(XR13) | 그 꼴(부모가 죽어 launchd 로 넘어간 리더 · 좀비 멤버)은 1 분 부하 평균 약 3.9(15 분 평균 11.7)에서 잼(M11, 최대 0.7 ms). 산 고아의 꼴은 1 분 평균 약 6.6 에서 잼(M9, 최대 0.9 ms). 1 분 평균 15 는 `—` — 머신에 부하를 일부러 만들면 다른 세션의 시간 시험이 빨개진다(2026-11-20 기록, stage-lead 규칙 6). 2 초를 넘으면 UNKNOWN → 재확인(오늘과 같은 결과, 더 나빠지지 않음). 위험 R10 |
| 운영에서 시작 한 번이 잠그는 「모름」 죽은 세션 수와 그 안의 「그룹이 남는 잡」 수(F38 의 N) | 몫이 없을 때 등록이 얼마나 늦었을지 | `—` — 운영 값은 in 파일에 없다. 운영 로그의 `dead session <8자>: process identity unknown` 줄 수가 시작마다의 「모름」 D 수를 준다(메인 세션이 읽기 전용 길로 셀 수 있다). 결정 446 의 몫으로 이 계획이 더하는 기다림은 N 과 상관없이 시작 한 번에 2 초 이하라 설계에는 필요 없다 |
| 운영 워커의 레인 수 | 운영 영향 | `—` — in 파일에 없음. 레인 1 은 그대로라 운영 판단에 필요 없음 |

## 4. 설계

소절 제목에 그 소절이 기대는 결정 번호를 적었다.

### 4.1 고아 판정 창 (a): 신원 읽기 사이에 리더가 끝남 (결정 429)

고치는 곳은 Python `remote_worker.py:1427-1429` 의 로그 · UNKNOWN 앞과 Rust `session.rs:200-202` 의 로그 · Unknown 앞이다. Rust 에서 신원을 읽는 줄은 `:198-203` 이다. 그 첫 줄 `let now = start_of(pgid);`(`:198`)는 변이 `rs-orphan-ps-failure-same-process` 의 닻이라 그대로 둔다(F31).

3판에서 규칙을 고쳤다. 신원을 못 읽었으면 판정은 리더 pid 를 다시 본다.

`_pid_alive(pgid)` 가 참이면 리더가 살아 있는 것이다. `ps` 가 실패했거나, 5 초 시한을 넘겼거나, `/proc` 를 못 읽은 경우다. 이때는 기다리지 않고 지금처럼 `cannot verify process` 로그 한 줄을 쓰고 UNKNOWN 을 돌려준다(RL31 (a), XR5).

`_pid_alive(pgid)` 가 거짓이면 신원을 읽는 사이에 리더가 끝나 거둬진 것이다. 이때는 창 (c) 와 같은 기다림을 둔다. 판정은 기다림 몫에서 `budget.wait(pgid)` 로 최대 2 초를 기다리고 결과는 버린다(§4.11). 그 뒤 `_group_alive(pgid)` / `ident::group_alive(pgid)` 가 거짓이면 CONFIRMED 를 돌려주고 로그는 쓰지 않는다. `:1425` 의 CONFIRMED 가 로그를 쓰지 않는 것과 같다. 참이면 지금처럼 `cannot verify process` 로그를 쓰고 UNKNOWN 을 돌려준다. 신호는 보내지 않는다.

Python 으로 쓰면 아래 꼴이다. 재료로 든 꼴이므로 P2 가 이대로 쓸 필요는 없다. `budget` 은 `judge_orphan` 에 새로 더하는 매개변수다. 넘기지 않으면 새 2 초 몫이 만들어진다(§4.11).

  ```python
  if not (_start_valid(recorded) and _start_valid(now)):
      if not _pid_alive(pgid):  # mutcheck: orphan-exited-before-ps-unknown
          budget.wait(pgid)  # mutcheck: orphan-exited-before-ps-not-waited
          if not _group_alive(pgid):  # mutcheck: orphan-exited-before-ps-ignores-group
              return CONFIRMED
      log(f"orphan #{job_dir.name}: cannot verify process {pgid} — not touching it")
      return UNKNOWN
  ```

Rust 도 같은 세 줄(`budget.wait(pgid);`)을 `:200` 의 `if !(ident::start_valid(&recorded) && now_valid) {` 안, 로그(`:201`) 앞에 넣는다. 변이 닻은 표식 주석이 붙은 줄이라서, 글자가 같은 `:191` 의 `if !ident::pid_alive(pgid) {` 와 겹치지 않는다.

기다림을 두는 이유는 2라운드 지적 B1 에서 나왔다. 창 (a) 는 리더가 거둬지는 그 순간에만 열린다. 감독 잡이면 그때 launchd 가 리더와 멤버를 1 ms 안에 거둔다(F15 (2), M11). M11 은 4판에서 이 꼴 그대로 다시 잰 값이다. 그래서 창 (a) 가 났을 때 다시 보기가 「리더는 거둬졌고 멤버는 아직 좀비」인 상태를 보는 일은, 서로 무관한 두 사건이 겹쳐야 하는 드문 일이 아니다. 기다리지 않고 다시 보면 같은 63 초 `running` 이 남는다. 2판에 적은 「1 ms 안에 겹쳐야 해서 드물다」는 틀렸다(§12 2라운드).

판정의 증거는 리더 pid 가 ESRCH 인 것을 본 뒤 그룹도 ESRCH 인 것이다. 오늘 `:1421-1425` 가 쓰는 증거와 같다. 기다리는 동안 pid 가 그룹 리더가 아닌 프로세스에 재사용되면 원래 그룹(pgid)은 없으므로 CONFIRMED 가 나온다. 오늘 `recorded != now` 이면 CONFIRMED 를 내는 판단(`remote_worker.py:1430-1431`, 「pid 가 재사용됐다 — 원래 그룹은 없다」)과 같다. pid 가 새 그룹의 리더로 재사용되면 그 그룹이 살아 있으므로 UNKNOWN 이 나오고, 이쪽이 안전한 쪽이다. 리더만 끝나고 멤버가 살아 있으면 2 초 뒤 `_group_alive` 가 참이므로 UNKNOWN 이다. 그래서 RL31 (b) 는 그대로 지켜지고, 다만 판정이 2 초 늦게 나온다(XR1 · XR2). 몫이 이미 떨어졌으면 기다리지 않고 한 번만 본다. 같은 등록 전 판정에서 앞의 잡이 몫을 다 쓴 경우다. 규칙은 같고 판정 시각은 오늘과 같다(§4.11).

버린 안은 넷이다.

- `ps` 를 다시 읽는다. 같은 창이 다시 열린다.
- 신원을 못 읽으면 확인됨으로 본다. 산 그룹과 `ps` 실패가 겹친 경우까지 확인됨이 되어 RL31 (a) 와 m5u RW1 의 「그 경로는 0건」을 어긴다. 실패했을 때 열어 주는 쪽(fail-open)이다.
- 기다리지 않고 한 번만 다시 본다. 2판의 안이고, 위의 「기다림을 두는 이유」 때문에 버렸다.
- 리더가 살아 있어도 기다린다. `ps` 시한을 넘긴 산 리더에서 등록만 2 초 늦어지고 결과는 같은 UNKNOWN 이다.

### 4.2 고아 판정 창 (b): 좀비 리더와 EPERM (결정 430 · 432 · 433)

고치는 곳은 Python `remote_worker.py:1436-1437` 과 Rust `session.rs:208-213` 이다.

SIGTERM 을 보내는 `killpg` 가 EPERM 이면 판정은 기다림 몫에서 `budget.wait(pgid)` 로 기다린다(§4.11). 기다림은 최대 `GONE_WAIT` 동안이다. 그동안 판정은 0.05 초마다 `pid` 와 그룹이 둘 다 ESRCH 인지 본다. `GONE_WAIT` 는 2 초이고 Python 에서는 `:1446` 의 2, Rust 에서는 `GONE_WAIT_SECONDS` 다. 그 안에 둘 다 사라지면 CONFIRMED 를 돌려주고 로그는 쓰지 않는다. `:1434-1435` 의 ESRCH 길과 같다. 기다림이 끝난 뒤에도 남아 있으면 아래 로그 한 줄을 새로 쓰고 UNKNOWN 을 돌려준다.

```
orphan #<N>: cannot signal process group <pgid> — not touching it
```

새 도우미는 Python `_gone_within(pgid, seconds) -> bool` 과 Rust `gone_within(pgid, seconds) -> bool`(session.rs 안)이다. `seconds` 안에 pid 와 그룹이 둘 다 ESRCH 가 되면 참을 돌려준다. 4판에서 도우미의 첫 검사는 잠들기 전에 하기로 정했다(3라운드 B2). 부르는 순간 pid 와 그룹이 이미 ESRCH 면 도우미는 잠들지 않고 바로 참을 돌려준다. `seconds` 가 0 이면 한 번만 보고 돌아온다. 그래서 2 초를 다 쓰는 것은 그룹이 남는 잡뿐이다. 이 동작은 XR8 · XR9 의 1.0 초 상한과 변이 `gone-within-sleeps-first` · `rs-gone-within-sleeps-first` 가 잠근다. 몫 `_GoneBudget` / `GoneBudget` 의 `wait(pgid)` 는 남은 몫만큼 이 도우미를 부르고 쓴 시간을 몫에서 뺀다(§4.11).

2026-12-02 핀 sha 의 코드 · 시험 · 스크립트에서 `_gone_within` · `gone_within` · `GoneBudget` 을 `git grep` 으로 찾았더니 0건이었다. 새 로그 글 「cannot signal process group」도 0건이었다. 두 구현은 이 로그 줄을 같은 바이트로 쓴다. 결정 445 와 429 도 같은 몫을 쓰지만 결과는 버리고 기다림 뒤의 그룹으로 판정한다(§4.1 · §4.10). 도우미의 결과로 판정하는 것은 창 (b) 뿐이다.

확인됨은 좀비가 거둬진 뒤에만 나온다. 좀비가 남아 있는 동안에는 CONFIRMED 가 나오지 않는다(XR31). m5tb 결정 268 의 「「확인됨」은 그룹 소멸까지 확인」을 그대로 따른다. 다른 uid 의 산 멤버 때문에 생긴 진짜 권한 오류라면 2 초 뒤에도 그룹이 남으므로 UNKNOWN 이 나온다(XR3 · XR4).

좀비 리더와 산 멤버가 함께 있는 그룹(Q2, XR6)은 오늘대로 다룬다. 좀비의 시작 문자열이 신원을 증명하고(M8: 좀비에서도 `ps -o lstart=` 가 읽힌다), 좀비가 pid 를 쥐는 동안에는 그 pid 가 재사용되지 않는다. 그래서 `killpg` 는 산 멤버에 닿아 성공하고, 판정은 그룹을 멈춘 뒤 확인됨을 낸다(결정 432). 이 그룹은 RL31 (b) 가 말하는 「리더 pid 가 없는 그룹」이 아니다(§1.2).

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

레인 조건을 두는 자리는 3판에서 정했다(2라운드 A5). 「레인 1 은 0」이라는 조건은 두 함수 안에만 둔다. `_first_claim_delay` 의 첫 줄 `if lane < 2: return 0.0` 과 `first_claim_delay` 의 첫 줄 `if lane < 2 { return 0.0; }` 이 그 자리이고, 변이 `first-claim-lane1-waits` · `rs-first-claim-lane1-waits` 의 닻이 된다. 고리 쪽은 레인 번호를 보지 않고, 받은 대기가 0 보다 클 때만 기다린다. Python 고리는 `delay = self._first_claim_delay(lane)` 뒤에 `if delay > 0 and self.stopping.wait(delay): return` 을 둔다. Rust 고리는 `let delay = first_claim_delay(lane, self.rand01());` 뒤에 `if delay > 0.0 { self.reach("first_claim_wait"); if self.stopping.wait(delay) { return; } }` 를 둔다. `reach` 는 시험 빌드에서만 기록하는 기존 갈고리다(F37). `first_claim_wait` 라는 이름은 `git grep` 에서 0건이었다.

대기는 정지로 끊겨야 한다(4판, 3라운드 A1). `stopping.wait(delay)` 는 정지가 켜지면 바로 돌아온다. `time.sleep` 이나 `std::thread::sleep` 처럼 끊기지 않는 대기는 안 된다. 그런 대기를 쓰면 레인이 정지 뒤 최대 1 초 더 살아 있다. 대기 결과로 `return` 하는 줄은 동작을 바꾸지 않는다. 고리 머리가 정지를 다시 보기 때문이다(F39). 그래도 뜻을 적어 두는 줄이므로 그대로 둔다. XR24 는 정지 뒤 레인이 곧 돌아오는지를 시각으로 본다.

흩는 폭은 `CLAIM_MIN_INTERVAL`(1.0 초)이다. 새 상수나 설정 키는 없다(결정 435).

흩기는 고리 앞에 있다. 그래서 `finishing` · 드레인 · 열린 큐 · `paused` 검사는 흩기 뒤 첫 바퀴에서 그대로 돈다(XR25). 일시정지 중에 시작한 레인은 흩어진 위상을 지닌 채 `wait(1.0)` 격자를 돌고, 해제된 뒤에도 흩어져 있다(결정 436, F18).

드레인과의 관계는 2판에서 적었다(F32). 첫 claim 을 기다리는 레인은 아직 idle 이 아니어서 드레인이 최대 1 초 더 기다린다. 기다림이 끝나면 고리의 첫 검사가 드레인이므로 레인은 claim 없이 idle 이 된다. 드레인이 그 레인을 건너뛰는 일은 없다.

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
| 워커 로그 줄 | 하나 더함: `orphan #<N>: cannot signal process group <pgid> — not touching it`(두 구현 같은 바이트). `log_contract.json` 에는 `E2E_FILES` 다섯에서 단언할 때만 더한다(F28). 기존 `leader gone but its group is alive` 줄은 글 그대로, 결정 445 의 기다림 뒤에 찍힌다(F34) |

### 4.8 문서 (결정 441)

`CHANGELOG.md` `[Unreleased]` 의 `### Fixed` 에 두 줄을 더한다. PR1 과 PR2 가 한 줄씩 쓴다.

사용자 문서는 고치지 않는다. `docs/configuration.md:1779-1780` 가 이미 「a job whose process group is gone is closed at once」를 약속하고 있고, 이번 고침은 그 약속을 되살린다. 흩기는 `docs/` 에 지터 설명이 없고(`git grep -n 'jitter' docs/configuration.md docs/operating.md docs/usage.md` 0건) 늦어지는 시간도 1 초 미만이다.

버린 안은 `lanes` 키 설명에 한 줄을 더하는 것이다. 사용자가 볼 차이가 1 초 미만이다.

### 4.9 Linux (결정 442)

rcm-ci 는 macOS 한 대에서 돈다(m5u 결정 370). OS 와 무관한 시험은 Linux 에서도 「확인됨은 ESRCH 뒤에만」과 「2 초 뒤 UNKNOWN」 규칙을 본다. 주입으로 만드는 시험은 XR1 · XR2 · XR3 · XR4 · XR8 · XR9 와 XR34 의 쌍둥이, XR37 의 Python 쌍둥이다. 진짜 프로세스를 쓰는 시험은 두 구현의 XR36 과, XR35 · XR37 의 Rust 「끝나 가는 멤버」 쌍둥이다. 끝나 가는 멤버 쌍둥이에서는 멤버가 시험이 정한 순간에 스스로 끝나고 launchd 나 init 이 그 멤버를 거둔다(F33 (3)).

실제 좀비를 쓰는 시험(XR6 · XR10 · XR11 · XR12 · XR31 · XR34 · XR35 · XR37 의 실제 좀비 부분)은 macOS 에서만 돈다. pytest 시험에는 `@pytest.mark.skipif(sys.platform != "darwin", reason=…)` 를, cargo 시험에는 `#[cfg(target_os = "macos")]` 를 단다. 이 시험들은 macOS 에서 좀비만 든 그룹에 `killpg` 를 보내면 EPERM 이 나는 동작(M8)에 기대기 때문이다. Linux 의 답은 재지 않았다(`—`, §3.3). Linux 에서 신호가 성공하면 XR31 은 grace 고리로 들어가고, 좀비가 거둬진 뒤 CONFIRMED 를 내므로 기대(UNKNOWN)와 다르다. Rust 는 macOS 에만 배포하므로(결정 370) cargo 표식은 시험이 이 동작에 기댄다는 사실을 코드에 적어 두는 뜻이다.

XR31 의 Linux 쌍둥이는 3판에서 뺐다. 2판의 쌍둥이는 SIGTERM 에 EPERM 을 주입하고 리더를 진짜 `sleep` 으로 두는 시험이었다. 이 준비는 XR3 과 같고(XR3 은 멤버가 하나 더 있을 뿐이다) 단언도 같다. 둘 다 2.0 초 이상 5.0 초 미만에 UNKNOWN 이 나오고 `cannot signal process group` 줄이 한 줄 찍혀야 한다. Linux 에서 「2 초 뒤 UNKNOWN」 규칙은 XR3 · XR4 가 본다.

cargo 래퍼의 기대 수는 3판에서 정했고(2라운드 A3) 4판에서 고쳤다(3라운드 A2 · XR38). PR1 이 `tests/test_rust_session_m5u.py` 에 더하는 새 래퍼는 접두어 `session::tests::xr` 의 기대 수를 `7 + (6 if sys.platform == "darwin" else 0)` 으로 둔다. OS 와 무관한 일곱(XR2 · XR4 · XR9 · XR35 쌍둥이 · XR36 · XR37 쌍둥이 · XR38)에 macOS 에서만 도는 여섯(XR6 · XR11 · XR12 · XR31 · XR35 · XR37)을 더한 수다. cargo 가 있는 비 macOS 머신에서는 macOS 시험이 컴파일되지 않아 통과 수에 들지 않는다(F36). macOS 시험에 따로 접두어를 두는 안은 버렸다. 한 행의 두 시험(쌍둥이와 실제 좀비)이 서로 다른 접두어로 갈려 행 번호로 찾기 어려워지기 때문이다. 기대 수를 플랫폼으로 나누면 같은 잠금이 된다.

PR2 가 `tests/test_rust_worker_m5u.py` 에 더하는 새 래퍼는 `ran(request, "worker::tests::xr", 6)` 이다(F36 의 `ran`). 6 은 XR22 둘(순수 함수 · 고리), XR33 하나, XR24 하나, XR25 둘(`paused` · 드레인)을 더한 수다. `finishing` 시험은 Python 에만 있다. 이 여섯은 모두 OS 와 무관하므로 기대 수를 나누지 않는다.

4판에서는 3라운드 참고 지적에 따라 한 가지를 더 적는다. XR35 · XR37 의 Rust 「끝나 가는 멤버」 쌍둥이는 끝난 멤버를 launchd 나 init 이 거둔다는 데 기댄다. 고아를 거두지 않는 PID 1 을 쓰는 Linux 컨테이너에서는 멤버가 좀비로 남아 이 쌍둥이가 빨개질 수 있다. init 없이 시험 프로세스가 PID 1 인 컨테이너가 그렇다. 시험에는 그 뜻의 주석만 둔다(rcm-ci 는 macOS, 결정 370).

고침은 「pid · 그룹 ESRCH」만 믿는다. 그래서 Linux 에서 EPERM 이 나지 않아도 결과는 안전한 쪽이다. 그때는 신호가 성공해 F4 의 기다림으로 들어가고, 좀비가 거둬지면 확인됨이 된다.

Linux 의 Python 워커에도 같은 고침이 들어간다.

### 4.10 고아 판정 창 (c): 리더는 거둬졌고 좀비(또는 끝나 가는) 멤버만 남음 (결정 445, 2판에서 더함)

이 창은 `_pid_alive(pgid)` 가 거짓이고(리더가 거둬짐) `_group_alive(pgid)` 가 참인 상태다. 지금은 이 상태에서 바로 `leader gone but its group is alive` 로그를 쓰고 UNKNOWN 을 낸다(F1). 그러면 잡은 재확인까지 63 초 동안 `running` 으로 남는다(F13). macOS 에서는 좀비 멤버만 든 그룹에 `killpg(pgid, 0)` 이 EPERM 을 돌려주므로 그룹이 산 것으로 읽힌다(M8). 창 (b) 와 같은 기전이 리더에서 멤버로 옮겨 간 것이다.

창 (c) 는 감독자가 쓸기를 마치지 못하고 끝날 때 열린다(F15). grace 가 지난 뒤 감독자가 보내는 그룹 SIGKILL 이 감독자 자신도 죽이면 launchd 가 리더와 멤버를 제 순서로 거둔다. 그룹 전체는 1 ms 안에 사라진다. 4판에서 이 꼴 그대로 다시 잰 M11 의 최대는 0.7 ms 다. 리더가 먼저 거둬지면 좀비 멤버만 든 그룹이 남는다. 정상 퇴장에서는 감독자의 `members_left` 가 좀비까지 세므로(M8) 이 상태가 남지 않는다.

고치는 곳은 Python `remote_worker.py:1421-1425` 와 Rust `session.rs:191-197` 이다. 기다림은 `if _group_alive(pgid):` / `if ident::group_alive(pgid) {` 줄 앞에 한 줄로 넣는다. 그 한 줄은 `budget.wait(pgid)` / `budget.wait(pgid);` 이고 결과는 버린다(§4.11). 그 줄 뒤는 글자 그대로 두므로 기존 변이 `m5tb-leaderless-group-confirmed` · `rs-m5tb-leaderless-group-confirmed` 의 닻이 남는다(F31).

규칙은 이렇다. 리더가 없으면 판정은 기다림 몫에서 최대 2 초 동안 0.05 초마다 보고 결과는 버린다. 첫 검사는 잠들기 전에 한다(§4.2). 그래서 그룹이 이미 없으면 잠들지 않고 바로 다음 줄로 간다. 죽은 세션의 끝난 잡은 대부분 이 경우다. 그 뒤의 판정은 기존 줄 그대로 그룹으로 한다. 그룹이 없으면 CONFIRMED 를 돌려주고 로그는 쓰지 않는다. `:1425` 와 같다. 그룹이 남으면 지금 그대로 `leader gone but its group is alive — not touching it` 한 줄을 쓰고 UNKNOWN 을 돌려준다. 신호는 하나도 보내지 않는다.

판정의 증거는 「리더 pid 가 ESRCH 인 것을 본 뒤, 기다림 끝에 그룹(pgid)이 ESRCH 면 CONFIRMED」다. 3판에서 이 글을 설계에 맞췄다(2라운드 A1 = B2). 2판의 글은 「pid 와 그룹이 둘 다 없어야 CONFIRMED 이고, 기다리는 중에 pid 가 재사용되면 UNKNOWN」이었다. 이 글은 결과를 버리고 기존 `_group_alive` 줄로 판정하는 설계와 어긋났다.

기다리는 동안 pid 가 그룹 리더가 아닌 프로세스에 재사용되면 `_gone_within` 은 2 초를 다 쓴다. 그 뒤 원래 그룹이 없으므로 CONFIRMED 가 나온다. 오늘 `recorded != now` 이면 CONFIRMED 를 내는 판단(`remote_worker.py:1430-1431`)과 같고, 원래 그룹에는 아무도 없다. pid 가 새 그룹의 리더로 재사용되면 그 그룹이 살아 있으므로 UNKNOWN 이 나오고, 이쪽이 안전한 쪽이다. 이 길을 잠그는 행은 두지 않는다. 2 초 안에 pid 가 재사용되는 경우는 Excluded (rare) 줄에 적었고, 결과는 오늘의 재사용 판정과 같다. 산 그룹을 확인됨으로 읽지 않는다는 안전한 쪽은 XR36 과 기존 변이 `m5tb-leaderless-group-confirmed` 짝이 잠근다.

기존 줄을 그대로 두는 데에도 이유가 있다. `_gone_within` 의 결과로 판정하려면 `if _group_alive(pgid):` 줄을 바꿔야 한다. 그러면 기존 변이 `m5tb-leaderless-group-confirmed` · `rs-m5tb-leaderless-group-confirmed` 의 닻이 깨진다(F31).

RL31 (b) 의 안전 규칙은 그대로다. 산 멤버가 2 초 넘게 남으면 UNKNOWN 이고, 신호는 0 이며, 멤버는 산 채로 남는다(XR36, 기존 시험 F33). 산 멤버가 그 2 초 안에 스스로 끝나면 그룹이 없어진 것이므로 CONFIRMED 다. m5tb 결정 268 의 「「확인됨」은 그룹 소멸까지 확인」과 같은 증거이고, XR35 의 Rust 쌍둥이가 이 길을 본다.

치르는 값도 있다. RL31 (b) 의 진짜 경우, 곧 산 멤버가 남은 그룹은 재확인 때 그 잡마다 2 초 늦어진다. 재확인은 잡마다 따로 도는 타이머이기 때문이다(F35). 등록 전 판정에서는 그런 잡이 몇 개든 합쳐 2 초까지만 늦어진다. 기다림 몫이 하나뿐이기 때문이다(결정 446, §4.11, R2). 기존 RL31 (b) 시험 둘은 단언을 그대로 두고 2 초 길어진다(F33). 실기 하네스 `m5tb_live.sh` 의 RL15 리더 줄 단계는 영향을 받지 않는다(F34).

버린 안은 다섯이다.

- XR13 의 「없어야 할 로그」에 그 줄만 더한다. 결함은 남고 시험만 빨개지므로, 로그 단언은 고침과 함께 넣는다.
- `ps -o stat=` 로 그룹 멤버가 모두 `Z` 인지 본다. 새 `ps` 호출과 상태 문자 판정이 필요하고 「그룹 소멸까지 확인」과 다르다. 결정 430 에서 둘째 안을 버린 것과 같은 이유다.
- 리더 없음과 EPERM 을 없는 그룹으로 본다. 다른 uid 의 산 멤버를 확인됨으로 읽는 fail-open 이다.
- 감독자를 고쳐 SIGKILL 전에 멤버를 모두 거둔다. 감독자는 멤버의 부모가 아니라서 거둘 수 없다(§1.3).
- `_gone_within` 의 결과로 판정한다. 그러면 pid 재사용이 UNKNOWN 이 되지만 기존 변이 닻을 바꿔야 하고, 얻는 것은 원래 그룹이 없는 경우의 UNKNOWN 뿐이다.

2판에서 다섯째로 버렸던 「기다림을 신원 다시 보기에도 두기」는 3판에서 받아들였다(§4.1, 결정 429).

### 4.11 등록 전 판정의 기다림 몫 (결정 446, 4판에서 다시 정함)

이 절은 3라운드 지적 B1 을 받아 4판에서 새로 썼다(F38). 3판은 기다림을 잡마다 제 2 초로 두고 「한 죽은 세션에 최대 128 초」를 상한이라고 적었다. 그것은 상한이 아니었다. 등록 전 판정은 이 시작이 잠그는 모든 죽은 세션 D 의 모든 잡 폴더를 차례로 본다(F12). 「모름」 D 는 지워지지 않고 7 일까지 남아 시작마다 다시 판정된다(F38 (1) · (2)). 2 초를 다 쓰는 잡은 산 멤버가 남았거나 진짜 EPERM 인 잡이다. 판정은 그런 그룹을 일부러 건드리지 않으므로 그 그룹은 다음 시작에도 남는다.

그래서 3판 설계에서는 시작할 때마다 등록이 `2 초 × N` 늦어진다. N 은 각 D 에서 첫 검사 뒤에도 그룹이 남는 잡 수를 모든 D 에 걸쳐 더한 값이다. D 의 잡 폴더 수 J_D 는 죽은 워커의 레인 수에 그룹을 확인하지 못한 표식 잡(irreversible) 수를 더한 것이다. 레인 수는 64 이하다. `config.py:2107-2108` 은 지금 설정에만이 아니라 어느 워커에나 걸리는 검사다. 표식 잡은 세션마다 상한이 없다(F38 (3)). 크래시와 재시작이 되풀이되면서 크래시마다 그런 잡을 남기면 N 이 늘어 시작이 점점 늦어진다. 고정된 상한이 없다.

규칙은 이렇다. 등록 전 판정 한 번은 기다림 몫 하나를 만들어 모든 `judge_orphan` 에 넘긴다. 등록 전 판정 한 번이란 Python `prepare_sessions` 와 Rust `SessionDir::prepare` 의 죽은 세션 고리 전체를 말한다. Python 은 세션 고리(`remote_worker.py:2105`) 앞에 `budget = _GoneBudget(2)` 를 두고 판정 줄(`:2117`)을 `judge_orphan(job_dir, float(self.config.grace_seconds), self.log, budget)` 으로 부른다. Rust 는 세션 고리(`session.rs:576`) 앞에 `let budget = GoneBudget::new(GONE_WAIT_SECONDS);` 를 두고 잡 고리(`:594`)에서 `judge_orphan_with(&job_dir, grace_seconds, &log, &ident::process_start, <killpg>, &budget)` 를 부른다. prepare 는 같은 모듈에 있어 `judge_orphan_with` 를 바로 부를 수 있으므로 `judge_orphan` 의 서명은 바뀌지 않는다.

몫 `_GoneBudget(seconds)` / `GoneBudget::new(seconds)` 는 남은 초를 쥔다. `wait(pgid) -> bool` 은 `_gone_within(pgid, 남은 초)` / `gone_within(pgid, 남은 초)` 를 부른 뒤 그 안에서 쓴 시간을 남은 초에서 뺀다. 남은 초는 0 아래로 내려가지 않는다. 남은 초가 0 이면 한 번만 보고 돌아온다(§4.2 의 「첫 검사는 잠들기 앞」). 세 창(§4.1 · §4.2 · §4.10)은 모두 이 `wait` 로 기다린다. Rust 의 prepare 는 한 스레드에서 돌므로 `Cell<f64>` 로 충분하다. 이 선택은 P2 가 판단한다.

`judge_orphan` 에 몫을 넘기지 않으면 새 2 초 몫을 쓴다. 재확인과 판정을 직접 부르는 시험이 그렇다. Python 은 `judge_orphan(job_dir, grace_seconds, log, budget=None)` 안에서 `budget or _GoneBudget(2)` 를 쓴다. Rust 의 `judge_orphan(job_dir, grace, log)` 는 `&GoneBudget::new(GONE_WAIT_SECONDS)` 를 넘긴다. 재확인은 등록 뒤에 잡마다 따로 도는 타이머라(F35) 등록을 늦추지 않는다. 그래서 재확인은 잡마다 제 2 초를 그대로 쓴다. 재확인을 부르는 곳(Python `remote_worker.py:2185-2187`, Rust `worker.rs:2083`)은 바뀌지 않으므로 PR1 은 `worker.rs` 를 건드리지 않는다.

그 결과 이 계획이 등록 전 판정에 더하는 기다림은 시작 한 번에 합쳐 2 초 이하가 된다. N 이 얼마든 상관없다. 기존 grace 길은 몫을 쓰지 않고 그대로다. grace 길이란 신원이 맞는 그룹에 SIGTERM 을 보내고 `grace_seconds` 를 기다린 뒤 SIGKILL 을 보내고 2 초를 더 기다리는 길이다(F4 · F35). 그 그룹은 그 시작에서 사라지므로 다음 시작에 다시 비용을 치르지 않는다.

몫이 떨어진 뒤의 잡은 기다리지 않고 한 번만 본다. 오늘(고침 전)과 같은 판정이다. 그 잡이 마침 방금 끝난 그룹이면 오늘처럼 UNKNOWN 이 나오고 재확인까지 63 초 `running` 으로 남는다. 안전한 쪽이고 고침 전보다 나빠지지 않는다. 몫이 떨어지려면 같은 시작에서 그룹이 남는 잡이 앞에 있어야 한다. 그 뒤의 잡도 1 ms 남짓한 창(M11)에 걸려야 한다. 두 조건 모두 드물다.

확인됨의 증거는 바뀌지 않는다. 몫은 기다리는 시간만 줄인다. 기다림이 짧아지면 CONFIRMED 가 UNKNOWN 으로 바뀔 수는 있어도 그 반대는 없다. 그래서 실패했을 때 열어 주는 길(fail-open)은 생기지 않는다(R1).

이 규칙은 XR38 과 변이 `orphan-gone-budget-per-job` · `rs-orphan-gone-budget-per-job` 이 잠근다. XR38 은 죽은 세션 셋에 그룹이 남는 잡을 하나씩 두고 판정 전체가 2.0 초 이상 4.0 초 미만에 끝나는지 본다. 두 변이는 prepare 가 몫을 넘기지 않게 만든다. 그러면 잡마다 2 초를 써서 6 초가 걸린다.

버린 안은 다섯이다.

- 3판 그대로 잡마다 2 초를 두고 식만 적는다. 시작마다 2 초 × N 이 끝없이 늘 수 있다. 크래시가 되풀이되면 워커가 점점 늦게 등록한다.
- 판정 시작부터 2 초까지라는 기한 하나를 둔다. 기존 grace 길이 12 초를 쓰면 뒤의 모든 잡이 기다림을 잃는다. grace 길은 kill -9 뒤에 흔한 길이다.
- 모든 잡을 먼저 한 번씩 보고 남은 것을 한꺼번에 기다린다. 시간은 같은 2 초에 묶이고 순서에도 기대지 않는다. 그러나 차례로 도는 판정을 두 단계로 나누는 큰 고침이라 세 창의 로그와 변이 닻이 모두 움직인다. 얻는 것은 몫이 떨어진 뒤 잡의 드문 창뿐이다.
- 한 번 「모름」이던 잡은 다음 시작에 기다리지 않는다. 세션 폴더에 새 표시 파일을 두어야 해서 두 구현이 같이 읽는 폴더 형식이 바뀐다.
- 「모름」 D 를 더 빨리 지운다. m5tb 결정 327 의 재확인 · 홀드 규칙을 바꾸게 된다.

## 5. 작업 분할과 병렬

PR0 은 이 명세 PR 이다. PR0 의 PLAN 편집은 마지막 격리 라운드가 끝난 뒤 마지막 커밋으로 넣는다. PR0 이 고칠 줄은 아래와 같다.

| # | 파일:줄 | 지금 | 바꿀 것 |
|---|---|---|---|
| E1 | `PLAN.md:1` · 머리 판 줄(`:17` 다음) | 「(v2.16, 2026-12-01)」 | 다음 판 번호 · 날짜, 머리 인용에 M5x 한 줄(명세 `docs/m5x-workplan.md` · 결정 428~446 · DB v27 그대로) |
| E2 | `PLAN.md` 「마일스톤과 완료 기준」 M5w 줄(`:642`) 다음 | 없음 | 「M5x — 고아 판정 · 첫 claim 경쟁 고침(계획 2026-12-02, 명세 `docs/m5x-workplan.md` · 결정 428~446)」 한 줄 |
| E3 | `PLAN.md:766` 결정 번호 안내 문단 | 「… 394~427 은 M5w 명세 `docs/m5w-workplan.md` §11 에 있다. 옛 번호는 다시 쓰지 않는다.」 | 「옛 번호는」 앞에 「428~446 는 M5x 명세 `docs/m5x-workplan.md` §11 에 있다.」 |

PR 마다 맡는 일과 파일, 레인 추천은 아래 표에 있다.

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 함께 도는 PR | owns | shared | 머지 순서 | lane(추천 · 이유) |
|---|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m5x-orphan-check-and-first-claim-races-workplan`(이 PR) | 이 명세 + E1~E3(마지막 커밋) | — | 0 | — | `docs/m5x-workplan.md` | `PLAN.md` | 1 | — (명세 PR) |
| PR1 | `fix/worker-orphan-check-confirms-a-group-that-just-ended` | Python `judge_orphan` 창 (a) · (b) · (c) + `_gone_within`(첫 검사는 잠들기 앞) + 몫 `_GoneBudget` + `prepare_sessions` 의 몫 하나(§4.11) + 새 로그 줄, Rust `judge_orphan_with` 같은 고침 + `gone_within` + `GoneBudget` + `SessionDir::prepare` 의 몫 하나 + `send_group` 주입 자리, 단위 Python(XR1 · XR3 · XR5 · XR6 · XR8 · XR10 · XR12 · XR31 · XR34 · XR36 · XR37 · XR38), cargo(XR2 · XR4 · XR6 · XR9 · XR11 · XR12 · XR31 · XR35 · XR36 · XR37 · XR38) + 래퍼(접두어 `session::tests::xr` 기대 수 `7 + (6 if sys.platform == "darwin" else 0)`, §4.9), 실제 좀비 시험에 macOS 표식(결정 442), FLIPS e2e 태그 · 로그 단언(XR13 · XR14 · XR15), 변이 16, CHANGELOG 한 줄. `scripts/acceptance/m5tb_live.sh` 의 RL15 리더 줄 단계(`:2900-2902`)는 고치지 않는다 — 그 줄은 등록 전에 나와 `worker_start` 의 등록 대기 안에 든다(F34) | PR0 머지 | 1 | PR2 | `rust/rcmw/src/session.rs`, `tests/test_worker_orphan_m5x.py`(새), `tests/test_rust_session_m5u.py` | `src/remote_ci_monitor/remote_worker.py`(`judge_orphan` · `_gone_within` · `_GoneBudget` · `prepare_sessions` 의 몫 줄과 판정 줄만), `tests/test_e2e_worker_impl_m5u.py`(FLIPS 시험의 태그 · 단언만), `scripts/mutcheck.py`, `CHANGELOG.md` | 2 · 3(PR2 와 아무 순서) | full — 신호 · 재시작(고아 SIGTERM/SIGKILL, kill -9 뒤 재시작) 조건. P4 부하 루프 XR16, P5 live lane XR32 |
| PR2 | `fix/worker-spread-first-claims-across-lanes` | Python `_first_claim_delay` + `_lane_loop` 앞 대기, Rust `rand01` · `first_claim_delay` + `lane_loop` 앞 대기(레인 조건은 두 함수 안에만, Rust 대기 앞 `reach("first_claim_wait")` — §4.4), 단위 · cargo(XR22 · XR33 · XR24 · XR25) + 래퍼(`ran(request, "worker::tests::xr", 6)`, §4.9), 48 레인 e2e 두 구현(XR19 · XR20 · XR23 · XR28), 도우미 둘(XR29), 기존 지터 시험 태그(XR26), 변이 6, Rust `rw21_drain_a_…`(`worker.rs:4498`) 를 고친 뒤 돌려 확인(§9 R3), CHANGELOG 한 줄 | PR0 머지 | 1 | PR1 | `rust/rcmw/src/worker.rs`, `tests/test_worker_first_claim_m5x.py`(새), `tests/test_e2e_wait_registered_m5x.py`(새), `tests/test_rust_worker_m5u.py`, `tests/test_e2e_worker.py`(`WorkerProc.wait_registered` 만), `tests/test_e2e_worker_grace_m5tb.py`(`GWorker.wait_registered` 만), `tests/test_worker_client.py` · `tests/test_cli_worker.py`(XR26 태그 주석만) | `src/remote_ci_monitor/remote_worker.py`(`_lane_loop` · `_first_claim_delay` 만), `tests/test_e2e_worker_impl_m5u.py`(새 시험 · RW12(c) 태그만), `scripts/mutcheck.py`, `CHANGELOG.md` | 2 · 3(PR1 과 아무 순서) | full — 동시성(claim) 조건. P4 부하 루프 XR27 |
| 릴리스 | — | 버전은 메인 세션 → dev → main(§8) → 태그. 운영 반영은 오너, Rust 바이너리 새 판 놓기 포함 | PR1 · PR2 머지 | — | — | — | — | 4 | — |

머지 순서는 아래 한 줄이 정본이다.

PR0 → PR1 · PR2(서로 아무 순서. 나중 것은 dev 를 받은 뒤 머지) → 릴리스

겹치는 파일은 아래와 같다.

| 파일 | PR1 | PR2 | 규칙 |
|---|---|---|---|
| `src/remote_ci_monitor/remote_worker.py` | `judge_orphan`(`:1399-1454`) + 새 `_gone_within` · `_GoneBudget` + `prepare_sessions` 의 몫 줄 · 판정 줄(`:2105` 앞 · `:2117`) | `_lane_loop`(`:3148`) + 새 `_first_claim_delay` | PR1 의 가장 뒤 줄(`:2117`)과 PR2 의 첫 줄(`:3148`)이 1000 줄 넘게 떨어져 있다. 서로의 함수를 건드리지 않는다 |
| `tests/test_e2e_worker_impl_m5u.py` | FLIPS 시험(`:657-692`)의 태그 주석 · 로그 단언 | 새 48 레인 시험 덧붙이기 · RW12(c)(`:1028`) 태그 주석 | 덧붙이기 |
| `scripts/mutcheck.py` · `CHANGELOG.md` | 덧붙이기 | 덧붙이기 | registry · add-only. 기존 변이 항목은 고치지 않는다(F31) |
| `rust/rcmw/src/session.rs` | 고침 | — | PR1 만 |
| `rust/rcmw/src/worker.rs` | — | 고침 | PR2 만 |
| `rust/rcmw/src/ident.rs` | — | — | 아무도 안 고침(결정 431) |

두 PR 의 묶음 경로가 겹치지 않는지는 `tools/dev_batch.py` 로 확인한다. 이때 shared 파일은 덧붙이기만 한다(add-only)고 선언한다.

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 1판 · 시나리오 추적(`tools/scenario_trace.py docs/m5x-workplan.md`) | PR0 | — | [x] #335 |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 반영 | PR0 | 0 | [x] #335 |
| 2 | 결정 접기: 오너 위임(상시 규칙 2026-12-01)으로 §11 의 모든 행 확정(2026-12-02, 레인 결정 440 포함) — 결정 페이지 없음. 완료 보고서의 결정 절에 §11 사후 보고 | — | 1 | [x] 4판 |
| 3 | PR0 마지막 커밋: PLAN.md E1~E3 | PR0 | 1 · 2 | [x] #336 |
| 4 | PR0 머지 | PR0 | 3 | [x] #335 |
| 5 | PR1 Python 판정 고침(창 a · b · c, 창 a 도 기다림) + `_gone_within`(첫 검사는 잠들기 앞) · `_GoneBudget` · `prepare_sessions` 의 몫 하나(§4.11) + 단위(XR1 · XR3 · XR5 · XR6 · XR8 · XR10 · XR12 · XR31 · XR34 · XR36 · XR37 · XR38), 실제 좀비 시험에 `skipif(sys.platform != "darwin")` · 실제 좀비 준비는 `process_group=0` 리더(F33) | PR1 | 4 | [x] #337 |
| 6 | PR1 Rust 판정 고침(창 a · b · c, 창 a 도 기다림) + `gone_within` · `GoneBudget` · `SessionDir::prepare` 의 몫 하나 + `send_group` + cargo · 래퍼(XR2 · XR4 · XR6 · XR9 · XR11 · XR12 · XR31 · XR35 · XR36 · XR37 · XR38), 실제 좀비 시험에 `#[cfg(target_os = "macos")]`, 래퍼 기대 수 `7 + (6 if sys.platform == "darwin" else 0)` | PR1 | 4 | [x] #337 |
| 7 | PR1 FLIPS e2e 태그 · 로그 단언(XR13 · XR14 · XR15) | PR1 | 5 · 6 | [x] #337 |
| 8 | PR1 P4 부하 루프 XR16 · P5 live lane XR32 | PR1 | 7 | [x] #337 |
| 9 | PR2 Python 흩기(레인 조건은 `_first_claim_delay` 안에만, 대기는 `stopping.wait`) + 단위(XR22 · XR33 · XR24 · XR25) | PR2 | 4 | [x] #338 |
| 10 | PR2 Rust 흩기(레인 조건은 `first_claim_delay` 안에만, 대기 앞 `reach("first_claim_wait")`, 대기는 `stopping.wait`) + cargo · 래퍼(XR22 · XR33 · XR24 · XR25, `ran(request, "worker::tests::xr", 6)`) | PR2 | 4 | [x] #338 |
| 11 | PR2 48 레인 e2e 두 구현(XR19 · XR20 · XR23 · XR28) · 도우미(XR29) · 지터 태그(XR26) | PR2 | 9 · 10 | [x] #338 |
| 12 | PR2 P4 부하 루프 XR27 | PR2 | 11 | [x] #338 |
| 13 | 변이(§7.2, PR1 16 · PR2 6)가 PR 마다 들어갔고 빨개지는지(XR30) | PR1 · PR2 | 5~11 | [x] #337 · #338 |
| 14 | 기존 RL15 · RL31 · RW12(c) · FLIPS 시험의 단언이 diff 에서 약해지지 않았는지(P3 확인 항목, §12 의 XR7) | PR1 · PR2 | — | [x] #337 · #338 |
| 15 | 레인 2 시험 확인: Python `tests/test_worker_m5q_drain.py` 는 측정 M10 으로 끝남(흉내 0.999 초에서 44 개 통과). Rust `worker::tests::rw21_drain_a_…`(`worker.rs:4498`)를 고친 뒤 돌린다(§9 R3) | PR2 | 10 | [x] #338 |
| 16 | CHANGELOG `Fixed` 두 줄 | PR1 · PR2 | — | [x] #337 · #338 |
| 17 | 릴리스 여부(메인 세션) · dev→main 개인정보 점검(§8) · 태그 | 릴리스 | 8 · 12 · 13 | [ ] |
| 18 | 운영 반영(오너, 큐가 빌 때, `rcmw` 새 판 바이너리 먼저) | — | 17 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

scenario-author 의 표(XR1~XR30)에서 만들었다. 뺀 행 XR7 · XR17 · XR18 · XR21 과 고친 행, 새로 더한 행 XR31 · XR32 · XR33(1판) · XR34 · XR35 · XR36(2판) · XR37(3판) · XR38(4판)은 §12 에 적었다. 「출처 · 축」 칸의 「기대 A」 · 「기대 B」 · 「기대 C」 는 scenario-author 에게 준 기대 동작 세 문단이다. A: 워커가 죽고(kill -9) 같은 data_dir 로 새 워커(같은 구현이든 다른 구현이든)가 뜰 때, 고아의 프로세스 그룹이 실제로 끝났으면(검사 중에 리더가 끝났거나 거두지 않은 좀비로만 남았어도) 판정이 바로 나서 잡이 시험의 대기 안에 끝 상태에 닿는다. 신원을 확인할 수 없는 산 그룹에는 여전히 신호를 보내지 않는다. 두 구현, 감독 잡과 일반 잡 모두. B: 레인이 많은(48) 워커가 뜰 때 레인들의 첫 claim 이 서버 동시 요청 상한(32)을 넘지 않아 시작 때 `/api/status` 와 claim 이 503 을 내지 않는다(RW12 (c) 글자대로). 레인 하나짜리 워커는 눈에 띄게 느려지지 않고, 빈 답 뒤의 정상 상태 지터는 그대로다. 두 구현 모두. C: 등록을 기다리는 e2e 도우미가 503 본문을 상태 문서로 읽는 것(KeyError `'server'`) — 상태 코드를 알리게 할지 따진다.

시간 상한에는 2판에서 공통 규칙을 두었다. 하한은 규칙 자체(기다림 2.0 초, 거두기 전에는 확인 없음)에서 나오므로 그대로 둔다. 상한은 구현이 다른 길로 갔는지만 가르면 된다. 다른 길이란 grace 30 초 고리나 레인마다 쌓이는 대기를 말한다. 그래서 상한은 넉넉히 `< 5.0` 초로 둔다. rcm-ci 맥미니의 부하 평균은 약 15 이고(M5), 0.05 초 폴링과 스레드가 깨어나는 시간도 그만큼 늘어난다. 판정을 부르는 시험은 `grace_seconds=30` 으로 불러서, grace 고리로 간 구현은 5 초 안에 돌아올 수 없게 한다.

「어디서」 칸에 (live) 를 단 행은 메인 세션이 시험 서버에서 돌린다. XR16 · XR27 은 P4 부하 루프에서, XR32 는 P5 live lane 에서 증명한다.

<!-- scenario-prefix: XR -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| XR1 | [기대 A · RL31 (b) · 안전] Python 판정: 리더가 `_pid_alive` 뒤 `process_start` 전에 끝나 거둬졌고 같은 그룹에 산 멤버가 남는다 | UNKNOWN 이 판정 시작 2.0 초 이상 5.0 초 미만에(결정 429 의 기다림 뒤). `os.killpg` 의 SIGTERM · SIGKILL 호출 0회, 멤버는 판정 뒤에도 산다(`os.kill(member, 0)` 성공), 로그에 `orphan #<N>: cannot verify process <pgid> — not touching it` 한 줄 | 단위 `tests/test_worker_orphan_m5x.py` — `rw.process_start` 를 「리더만 SIGKILL · waitpid 한 뒤 None」으로 바꾸고 `os.killpg` 를 감시. OS 무관 | PR1 |
| XR2 | [기대 A · RL31 (b) · 안전] Rust 판정: XR1 과 같은 순간 | `Verdict::Unknown` 이 2.0 초 이상 5.0 초 미만에. 주입한 `send_group` 호출 0회, 멤버 산 채, 같은 로그 한 줄 | cargo `session::tests::xr2_…`(`judge_orphan_with` 의 `start_of` 가 리더만 죽이고 거둔 뒤 None) · 래퍼 `tests/test_rust_session_m5u.py`. OS 무관 | PR1 |
| XR3 | [기대 A · 안전 · 되돌릴 수 없음(산 그룹을 확인됨으로)] Python 판정(`grace_seconds=30`): 신원이 맞는 산 리더 + 산 멤버인데 SIGTERM 의 `killpg` 가 EPERM | UNKNOWN 이 SIGTERM 시도 뒤 2.0 초 이상 5.0 초 미만에 돌아온다(하한 = 결정 430 의 기다림, 상한 = grace 고리가 아님, 부하 여유 3 초). 멤버 산 채, 로그 `orphan #<N>: cannot signal process group <pgid> — not touching it` 한 줄 | 단위: `os.killpg` 가 SIGTERM 에만 `PermissionError`(신호 0 은 진짜로), 그룹에 진짜 `sleep` 멤버. OS 무관 | PR1 |
| XR4 | [기대 A · 안전] Rust 판정: XR3 과 같다 | `Verdict::Unknown` 이 2.0 초 이상 5.0 초 미만에, 멤버 산 채, 같은 로그 한 줄 | cargo — `send_group` 이 SIGTERM 에 EPERM | PR1 |
| XR5 | [기대 A · RL31 (a) · 부하] 리더가 판정 내내 살고 `proc.json` 의 start 는 맞는데 지금 신원을 못 읽는다(`ps` 실패 · 5 초 시한 초과 · `/proc` 못 읽음 — 모두 `process_start` 가 None) | UNKNOWN. 신호 0, `cannot verify process` 한 줄, 리더 산 채 | py 단위 새 시험(`process_start` → None, 로그 단언 포함) · cargo 기존 `rl31_a_live_group_whose_start_ps_cannot_read_is_unknown`(`session.rs:1245`, 래퍼에 태그 주석) | PR1 |
| XR6 | [Q2 · 결정 432] 리더가 거두지 않은 좀비이고 같은 그룹에 산 멤버가 있다. 시험이 판정 시작 0.3 초 뒤 리더를 거둔다. 두 구현 | 오늘과 같다: SIGTERM 이 그룹에 가 멤버가 끝나고 CONFIRMED, 로그 `orphan #<N>: stopped process group <pgid>`(`(still there)` 없음) | py 단위 + cargo `session::tests::xr6_…`(실제 좀비, macOS 만 — 결정 442) | PR1 |
| XR8 | [기대 A 첫 문장 · 고침] Python 판정: 리더가 `process_start` 가 None 을 돌려주기 직전에 끝나 거둬졌고 그룹이 비었다 | CONFIRMED 가 판정 시작 1.0 초 안에(4판: 그룹이 이미 없으면 기다림이 잠들지 않는다 — §4.2 「첫 검사는 잠들기 앞」, 늘 2 초를 쓰는 구현과 가른다). `os.killpg` SIGTERM · SIGKILL 0회, 로그에 `cannot verify process` 줄 없음 | 단위(XR1 과 같은 주입, 멤버 없음 — 보고서 `judge_mech.py` 방식). OS 무관 | PR1 |
| XR9 | [기대 A · 고침] Rust 판정: XR8 과 같다 | `Verdict::Confirmed` 가 판정 시작 1.0 초 안에, `send_group` 0회, `cannot verify` 줄 없음 | cargo `start_of` 주입. OS 무관 | PR1 |
| XR10 | [기대 A · 좀비 리더 · 고침] Python 판정: 리더가 거두지 않은 좀비이고 다른 멤버가 없다. `grace_seconds=30` 으로 부르고 시험이 판정 시작 0.3 초 뒤 좀비를 거둔다 | CONFIRMED 가 거둔 뒤에(거두기 전에는 돌아오지 않는다) 판정 시작 5.0 초 안에 돌아온다(상한은 grace 30 초 고리가 아님만 가른다). 로그에 `not touching it` 줄 없음 | 단위(실제 좀비 — macOS 에서 `killpg` EPERM 길, `skipif(sys.platform != "darwin")`) | PR1 |
| XR11 | [기대 A · 고침] Rust 판정: XR10 과 같다 | XR10 과 같은 시각 범위의 `Verdict::Confirmed`, `not touching it` 줄 없음 | cargo(실제 좀비, `#[cfg(target_os = "macos")]`) | PR1 |
| XR12 | [기대 A · 비회귀] 판정이 SIGTERM 을 보낸 뒤 리더가 끝나 좀비로 남고(멤버 없음) 시험이 리더가 끝난 0.3 초 뒤 거둔다. 두 구현 | CONFIRMED 가 SIGTERM 뒤 5 초 안(grace 30 보다 앞)에, 로그 `orphan #<N>: stopped process group <pgid>` 이고 `(still there)` 없음 | py 단위 + cargo(실제 좀비, macOS 만 — 결정 442) | PR1 |
| XR13 | [기대 A · m5u RW1 · RW25 (b) · Rust→Python · 감독 잡] `ship` 잡을 쥔 Rust 워커를 `kill -9` 하고 같은 data_dir 로 Python 워커를 띄운다. 감독자가 내려가는 중이어도 같다(FLIPS 1 · 3 단계) | 새 워커가 뜬 뒤 30 초 안에 잡이 `lost` / `worker_restarted_without_job`, `cross.holds() == []`, `rcm wait --job N` 종료 3. 그 **뒤에** 그 단계의 새 워커 로그에 `process identity unknown` · `cannot verify process` · `cannot signal process group` · `leader gone but its group is alive` 0줄(로그 단언은 끝 상태 단언 뒤에 둔다 — 정당한 `ps` 5 초 시한 초과(F6 · XR5)나 산 멤버로 UNKNOWN 이 되면 잡이 63 초 `running` 이라 30 초 단언이 먼저 빨갛다. 로그 단언은 새 거짓 빨강을 만들지 않고 어느 길로 갔는지 이름만 붙인다) | e2e `test_rw1_rw25_b_d_kill_9_and_the_other_implementation_takes_the_folder[ship]`(태그 주석 · 로그 단언 더함) | PR1 |
| XR14 | [기대 A · RW1 · Python→Rust · 감독 잡] `ship` 잡을 쥔 Python 워커를 `kill -9`, Rust 워커가 뜬다(FLIPS 2 단계, Python 감독자 `job_supervisor`) | XR13 과 같은 결과를 같은 한도 안에 | XR13 과 같은 시험의 2 단계 | PR1 |
| XR15 | [기대 A · RW1 · 비회귀] 일반 잡(`plain`, 감독자 없음): `kill -9` 뒤 다른 구현이 뜬다. 두 방향 | 잡 `lost` / `worker_restarted_without_job`, 홀드 0, `rcm wait` 종료 3, 새 워커 로그에 `orphan #<N>: stopped process group` 줄, 잡 프로세스는 `kill -9` 직후 산다 | 같은 시험의 `[plain]`(이미 단언함, 태그 주석만) | PR1 |
| XR16 | [기대 A · 부하 · 보고서 M1] XR13 · XR14 를 부하 속에서 되풀이: 같은 시험 루프 둘 + 동시에 `pytest -n 8 tests/test_e2e_worker_grace_m5tb.py tests/test_e2e_worker.py` | 180 회(루프 둘 × 90) 중 실패 0(결정 438). 고치기 전 기준선 60 회 중 1 회 | P4 부하 루프, 메인 세션 (live) | PR1 |
| XR19 | [기대 B · RW12 (c) 글자대로 · M5f §15-C4] Python 워커 레인 48 개가 뜬다. `/api/status` 폴링을 워커를 띄우기 전에 시작해 등록 뒤 12 초까지 0.1 초 이하 간격으로 | 모든 `/api/status` 답이 200(RW12 (c) 가 요구하는 것만 단언). 녹화기가 본 `/worker/*` 503 수는 단언하지 않고 시험 끝에 한 줄로 찍는다(`worker 503: <n>`) — 워커는 claim 503 에서 `[2, 4)` 초로 회복하고(F21) 지터는 claim 503 을 0 으로 만들지 않는다(M7) | e2e 새 시험(`tests/test_e2e_worker_impl_m5u.py`, impl 매개변수 python), `TimedRecorder` + 따로 도는 폴링 스레드 | PR2 |
| XR20 | [기대 B · RW12 (c) · 보고서 M4] Rust 워커 레인 48 개, XR19 와 같은 관찰 | XR19 와 같은 결과(`/api/status` 모두 200, `/worker/*` 503 수는 정보) | 같은 새 시험(rust). 기존 RW12(c) 시험은 단언 그대로 | PR2 |
| XR22 | [기대 B · 단일 레인 속도] 레인 1 의 첫 claim | 첫 claim 앞 대기가 정확히 0: `_first_claim_delay(1) == 0.0`(`rand_fn` 주입 0.5 · 0.999) · `first_claim_delay(1, r) == 0.0`(r = 0.0 · 0.5 · 0.999). 고리 관찰: Python 레인 1 은 첫 claim 전에 `stopping.wait` 호출 0회, Rust `lane_loop(1)` 은 첫 claim 이 가짜 서버에 닿은 뒤 `w.reached` 에 `"first_claim_wait"` 가 없다(F37) | 단위 py · cargo(`worker::tests::xr22_…` 둘 — 순수 함수 · 고리). Rust 고리 시험은 `reached` 가 워커 하나에 하나라(`worker.rs:669`) 다른 레인이 섞이지 않게 `w.lane_loop(1)` 을 직접 부른다(기존 `:3742` 처럼, 워커는 `worker_at`) | PR2 |
| XR23 | [기대 B · 속도 · Q1] 레인 48 개 워커의 첫 claim 들 | 녹화기에서 레인 2..48 의 첫 claim 가운데 가장 늦은 것의 머리가 레인 1 의 첫 claim 머리보다 0.3 초 이상 5.0 초 미만 늦다(결정 439). 레인 48 하나만 보면 그 레인의 r 이 0.3 미만일 확률 0.3 으로 실패한다 — 「가장 늦은 것」이어야 0.3^47 이다. 상한은 레인마다 누적되는 대기(`lane × 1.0` 이면 47 초) 같은 큰 잘못만 가른다 — 폭이 정확히 1.0 초인지는 XR33 이 결정적으로 본다 | e2e 새 시험(두 구현) | PR2 |
| XR24 | [기대 B · 비회귀 · 정지 뒤 claim 은 `lost` 를 만든다] 레인 2 가 첫 claim 을 기다리는 동안(대기 0.95 초 이상) 시험이 0.05 초 뒤 정지를 켠다. 두 구현 | 레인이 claim 없이 끝나고(가짜 클라이언트 `claim` 호출 0회) **정지를 켠 뒤 0.5 초 안에** 돌아온다 — 대기가 정지로 끊긴다(4판, 3라운드 A1: claim 0회만으로는 끊기지 않는 대기도 통과한다, 고리 머리가 정지를 다시 보므로 — F39). 끊기지 않는 대기면 정지 뒤 0.9 초 넘어 돌아온다 | 단위 py(`rand_fn` 주입 0.999 → `_first_claim_delay(2) == 0.999`, `_lane_loop(2)` 를 스레드로) · cargo `worker::tests::xr24_…`(같은 모듈 시험이 `w.rand` 에 `rand01()` 이 0.95 이상이 되는 시드를 골라 넣고 `w.lane_loop(2)` 를 스레드로 — F37) | PR2 |
| XR25 | [기대 B · 비회귀 · M5q 드레인 · M5t-c `finishing`] 첫 claim 을 기다리는 동안 `paused` · 드레인(`_lane_waits` / `drain.lane_waits`) · `finishing`(Python 만)이 켜진다. 두 구현 | 켜져 있는 동안 `claim` 호출 0회, 풀리면 그때부터 claim 한다 | 단위: 가짜 클라이언트가 `claim` 호출을 센다 | PR2 |
| XR26 | [기대 B 마지막 문장 · RW12 (c) · 비회귀] 빈 204 · 오류 뒤 쉼(정상 상태). 두 구현 | 빈 204 뒤 `[1, 2)` 초, 오류 뒤 `[2, 4)` 초. 즉시 204 서버에서 뜨거운 고리 아님 | 기존 `test_backoff_*` 넷(`tests/test_worker_client.py:557-585`) · `test_an_immediate_204_is_not_retried_in_a_hot_loop`(`tests/test_cli_worker.py:496`) · RW12(c) 시험에 태그 주석, 변이 `rs-claim-backoff-no-jitter` 그대로 | PR2 |
| XR27 | [기대 B · 부하 · 보고서 M5] XR19 · XR20 을 부하 속에서 되풀이(다른 CI 가 부하 평균 약 15 를 만든 맥) | 구현마다 60 회 중 실패 0(결정 438). 실패 = `/api/status` 가 200 이 아님 · 도우미의 `AssertionError`(결정 437, 옛 `KeyError` 꼴) · 시험의 다른 단언. `/worker/*` 503 수는 실패가 아니라 판마다 모아 보고한다. Rust 기준선 20 회 중 1 회, Python 기준선 `—` | P4 부하 루프, 메인 세션 (live) | PR2 |
| XR28 | [결정 436 · Q4] 서버가 일시정지인 채로 레인 48 개 워커가 뜨고 5 초 뒤 풀린다. 두 구현 | 해제 뒤 12 초 동안 `/api/status` 모두 200, 해제 뒤 레인들의 첫 claim 가운데 마지막이 처음 것보다 0.3 초 이상 늦다. `/worker/*` 503 수는 XR19 처럼 정보로 찍는다 | e2e(admin `POST /pause` · `/resume`, `server.py:6291-6295`) | PR2 |
| XR29 | [기대 C · 결정 437] e2e 등록 대기 도우미 `WorkerProc.wait_registered` · `GWorker.wait_registered` 가 `/api/status` 에서 503 `{"error": "too many concurrent requests"}` 를 읽는다 | 첫 503 에서 바로 `AssertionError`, 메시지에 `503` 과 본문이 있다(`KeyError` 아님) | 단위 `tests/test_e2e_wait_registered_m5x.py`(가짜 서버가 503) | PR2 |
| XR30 | [AGENTS.md 「Checks before a pull request」] 이번에 더한 판정 · 대기마다 변이(§7.2)와 cargo 접두어 잠금 | 변이를 넣으면 해당 XR 시험이 빨갛고, 새 cargo 시험을 지우면 래퍼의 접두어 잠금이 빨갛다 | `./.venv/bin/python scripts/mutcheck.py --only <name>` · `tests/test_rust_session_m5u.py` · `tests/test_rust_worker_m5u.py` | PR1 · PR2 |
| XR31 | [기대 A · 안전 · 결정 430] 좀비 리더(멤버 없음)를 기다림 안에 아무도 거두지 않는다(시험이 판정 시작 6 초 뒤 거둔다). 두 구현 | UNKNOWN 이 SIGTERM 시도 뒤 2.0 초 이상 5.0 초 미만에(거두기 전) 돌아온다, 로그 `cannot signal process group` 한 줄 | py 단위 + cargo(실제 좀비, macOS 만 — 결정 442). Linux 의 「2 초 뒤 UNKNOWN」 규칙은 준비가 같은 XR3 · XR4 가 본다(2판의 주입 쌍둥이는 XR3 과 겹쳐 뺌) | PR1 |
| XR32 | [기대 A · live lane] 시험 서버에서 `ship` 잡을 쥔 Rust 워커를 `kill -9` 하고 같은 data_dir 로 Python 워커를 띄운다 | 새 워커가 뜬 뒤 30 초 안에 잡이 `lost` / `worker_restarted_without_job`, `/api/status` 의 홀드 0, `rcm wait --job N` 종료 3 | live lane · kill -9 the worker (live) | PR1 |
| XR33 | [기대 B · 결정 434] 레인 k ≥ 2 의 첫 claim | 주입 r = 0.5 → 첫 claim 전에 `stopping.wait(0.5)` 정확히 한 번, 그 뒤 claim. `_first_claim_delay(k)` / `first_claim_delay(k, r)` 는 r = 0 → 0.0, r = 0.5 → 0.5, r = 0.999 → 0.999(0 이상 1.0 초 미만) | 단위 py(`rand_fn` 주입 · `stopping` 기록) · cargo(`first_claim_delay(k, r)`) | PR2 |
| XR34 | [결정 445 · 창 (c) · 고침] Python 판정(`grace_seconds=30`): 리더는 끝나 거둬졌고 같은 그룹에 거두지 않은 좀비 멤버 하나만 남는다. 시험이 판정 시작 0.3 초 뒤 그 멤버를 거둔다 | CONFIRMED 가 거둔 뒤에(거두기 전에는 돌아오지 않는다) 판정 시작 5.0 초 안에 돌아온다. `os.killpg` 의 SIGTERM · SIGKILL 호출 0회, 로그에 `leader gone but its group is alive` 줄 없음 | 단위 `tests/test_worker_orphan_m5x.py`: 실제 좀비(macOS 만, `skipif(sys.platform != "darwin")`) — 리더를 시험 세션 안의 자기 그룹으로 `subprocess.Popen(["sleep", "30"], process_group=0)`, 멤버를 `subprocess.Popen(["true"], process_group=<리더 pid>)` 로 띄워 기다리지 않음(좀비), 리더만 SIGKILL · wait. 기존 `_spawn_group`(setsid · 스레드가 거둠)은 쓰지 않는다 — 다른 세션의 그룹에는 `setpgid` 가 EPERM(F33 (2), M8 (2) 와 같은 준비). 주입 쌍둥이(OS 무관): `rw._pid_alive` 거짓, `rw._group_alive` 가 판정 시작 0.3 초까지 참 그 뒤 거짓 | PR1 |
| XR35 | [결정 445 · 창 (c) · 고침] Rust 판정: XR34 와 같다 | `Verdict::Confirmed` 가 거둔 뒤(쌍둥이는 표식 뒤) 판정 시작 5.0 초 안에, `send_group` 호출 0회, `leader gone` 줄 없음 | cargo `session::tests::xr35_…` 둘: (1) 실제 좀비(`#[cfg(target_os = "macos")]`) — 리더 `Command::new("sleep").arg("30").process_group(0)`, 멤버 `Command::new("true").process_group(<리더 pid>)`(`std::os::unix::process::CommandExt::process_group`, 레포에 아직 쓰임 없음) 를 띄워 `Child` 를 쥐고 기다리지 않음, 리더만 kill · wait. 기존 `spawn_group`(setsid, `session.rs:871`)은 쓰지 않는다(F33 (2)). (2) 「끝나 가는 멤버」 쌍둥이(OS 무관) — 기존 `spawn_group` 으로 `sh -c '(while [ ! -e <표식> ]; do sleep 0.05; done) & echo $! > <pid 파일>; exit 0'`, 리더가 끝나 멤버가 고아(launchd · init 이 거둠), 시험이 판정 시작 0.3 초 뒤 표식 파일을 만든다. `Confirmed` 가 판정 시작 0.3 초 이상 뒤에 와야 한다(기다렸다는 증거). 쌍둥이에는 「고아를 거두지 않는 PID 1 의 Linux 컨테이너에서는 멤버가 좀비로 남는다」는 주석만(§4.9) · 래퍼 | PR1 |
| XR36 | [RL31 (b) · 안전 · 결정 445 의 기다림 뒤] 리더가 죽고 산 멤버(`sleep 30`)가 기다림 내내 남는다(`grace_seconds=30`). 두 구현 | UNKNOWN 이 판정 시작 2.0 초 이상 5.0 초 미만에, 신호 0(`os.killpg` SIGTERM · SIGKILL 0회 / `send_group` 0회), 멤버 산 채, 로그 `orphan #<N>: leader gone but its group is alive — not touching it` 정확히 한 줄 | py 단위 새 시험 · cargo `session::tests::xr36_…`(OS 무관). 기존 `test_rl31_a_leaderless_group_is_unknown_and_left_alone`(`tests/test_worker_session_m5tb.py:1349`) · `rl31_a_leaderless_group_is_unknown_and_left_alone`(`session.rs:1340`)은 단언 그대로 태그 주석만. 등록 전 판정에서 이런 잡이 여럿일 때의 시각(몫 하나, 결정 446)은 XR38 이 본다 | PR1 |
| XR37 | [결정 429 · 창 (a) 뒤 좀비 멤버 · 고침, 2라운드 B1] 판정이 리더를 산 것으로 본 뒤 신원을 읽는 사이 리더가 끝나 거둬졌고, 같은 그룹에 거두지 않은 좀비(또는 끝나 가는) 멤버만 남는다. 시험이 신원 읽기가 돌아온 0.3 초 뒤 그 멤버를 거둔다(쌍둥이는 끝나게 한다). 두 구현 | CONFIRMED 가 멤버가 사라진 뒤에(그 전에는 돌아오지 않는다) 판정 시작 5.0 초 안에. 신호 0(`os.killpg` SIGTERM · SIGKILL 0회 / `send_group` 0회), 로그에 `cannot verify process` 줄 없음 | 단위 `tests/test_worker_orphan_m5x.py`: 실제 좀비(macOS 만) — XR34 와 같은 준비(`process_group=0` 리더 + `process_group=<리더>` 좀비 멤버), `rw.process_start` 를 「리더만 SIGKILL · wait 한 뒤 None」으로. 주입 쌍둥이(OS 무관) — `rw._pid_alive` 첫 부름 참 · 그 뒤 거짓, `rw.process_start` → None, `rw._group_alive` 가 `process_start` 가 돌아온 0.3 초 뒤까지 참. cargo `session::tests::xr37_…` 둘: 실제 좀비(`#[cfg(target_os = "macos")]`, XR35 (1) 의 준비, `start_of` 가 리더만 kill · wait 한 뒤 None) · 「끝나 가는 멤버」 쌍둥이(OS 무관, 리더 `sh -c '(while [ ! -e <표식> ]; do sleep 0.05; done) & echo $! > <pid 파일>; exec sleep 30'` 를 `spawn_group` 으로, `start_of` 가 리더 pid 에 SIGKILL 하고 사라질 때까지 본 뒤 0.3 초 뒤 표식을 만들 스레드를 띄우고 None — 쌍둥이에는 XR35 와 같은 Linux 컨테이너 주석만, §4.9) · 래퍼 | PR1 |
| XR38 | [결정 446 · 등록 지연 상한 · 3라운드 B1] 같은 주인의 죽은 세션 셋(잠글 수 있음), 각각 잡 하나 — 리더가 죽고 산 멤버(`sleep 30`)가 남은 그룹(RL31 (b)). 워커가 시작해 등록 전 판정을 한다(`grace_seconds=30`). 두 구현 | 등록 전 판정 전체(Python `prepare_sessions()`, Rust `SessionDir::prepare`)가 2.0 초 이상 4.0 초 미만에 끝난다(몫 하나 2 초 — 잡마다 2 초면 6 초, 세션마다 2 초여도 6 초). 세 잡 모두 UNKNOWN(세 D 가 `unverified_sessions` 에), 신호 0(Python 은 `os.killpg` 의 SIGTERM · SIGKILL 0회를 감시, Rust 는 prepare 가 진짜 `killpg` 를 넘기므로 멤버가 산 채인 것으로 본다), 세 멤버 산 채, 로그 `leader gone but its group is alive` 세 줄 · `dead session <8자>: process identity unknown` 세 줄 | py 단위 `tests/test_worker_orphan_m5x.py`(임시 data_path 에 세션 폴더 셋 — `owner.json` 은 그 워커의 주인, 잡 폴더에 `proc.json` `{pgid, start}`; 그룹은 기존 `_spawn_group` 꼴 `sh -c 'sleep 30 & …; exit 0'` 로 리더가 끝나고 멤버만 산다 — RL31 (b) 기존 시험과 같은 준비) · cargo `session::tests::xr38_…`(`SessionDir::prepare(&data, …, 30.0, notes)`, 그룹은 기존 `spawn_group`). OS 무관 · 래퍼 | PR1 |

드물어서 행을 두지 않은 경우는 아래 세 줄에 적었다.

Excluded (rare): 두 검사 사이 또는 2 초 기다림 동안 리더 pid 가 다른 프로세스로 재사용된다 · ② · 그룹 리더가 아닌 프로세스면 원래 그룹이 없어 CONFIRMED(오늘 `recorded != now` 판정 `remote_worker.py:1430-1431` 과 같음, 원래 그룹에 아무도 없다), 새 그룹의 리더면 그 그룹이 살아 UNKNOWN(안전 쪽). `git log --grep='pid 재사용'` 3건은 m5u 시험 · 변이 커밋(368ba54e · 4386c5d4 · 137799c7)이지 사고 보고가 아니다. CHANGELOG · reports 0건
Excluded (rare): 48 레인 가운데 일부 스레드를 못 띄운다(`lane N: cannot start a thread`, `worker.rs:2193`) · ③ · 되돌릴 수 있다(레인이 모자란 채 돈다, 로그 한 줄). `git log` · CHANGELOG · reports 0건
Excluded (rare): 409 `not_registered` 뒤 재등록 직후 레인들이 같은 순간 claim 한다 · ② · 레인들이 이미 지터로 흩어져 있어 같은 순간에 409 를 받지 않고, 결과는 503 한 번이라 되돌릴 수 있다. CHANGELOG 2건 · `git log` 1건은 재등록 기능 자체의 기록이지 몰림 보고가 아니다

아래 길은 드물어서가 아니라 이 계획이 바꾸지 않아서 일부러 뺐다.

- 재확인(`recheck`, `remote_worker.py:2182-2186` · `worker.rs:2081-2083`)의 좀비 행과 창 (a) · (c) 행. 재확인도 같은 `judge_orphan` 을 부르므로 XR1 · XR2 · XR8~XR12 · XR31 · XR34~XR37 이 덮는다(F14).
- `killpg` 가 신원 읽기 뒤에 ESRCH 를 주는 길. 이미 CONFIRMED 이고(`remote_worker.py:1434-1435`, `session.rs:210`) 이 계획이 건드리지 않는다.
- 다른 클라이언트가 서버 칸 32 개를 따로 채운 순간에 워커가 뜨는 경우. 그때의 503 은 설계된 과부하 답이다(`docs/acceptance/reports/2026-09-06-plan-A-I.md:113` H8 이 확인한 동작). 워커가 503 뒤 `[2, 4)` 초에 다시 시도하는 동작(F21)은 이 계획이 바꾸지 않는다.
- 감독자의 쓸기(F15). 쓸기는 좀비를 이미 세므로(M8) 고칠 것이 없다.
- 서버를 고치는 길(결정 444), CHANGELOG 와 문서 행.

live lane 에서 잘라 낸 행은 없다. 그 판단과 근거는 아래 줄에 있다.

Live lane cut (limit): 없음(PR1 은 XR32 하나, PR2 는 live lane 조건 2(되돌릴 수 없음 · HIGH 1/2)에 맞는 행이 없다 — 시작 503 은 워커가 재시도로 회복하고 `/api/status` 503 은 다음 폴링에서 회복).

### 7.2 변이

변이는 코드를 일부러 망가뜨려 맞는 시험이 빨개지는지 보는 장치다. `scripts/mutcheck.py` 에 아래 스물두 개를 더한다. 이름은 모두 2026-12-02 `git grep` 에서 0건이었다.

| 이름 | 파일 | 바꾸는 것 | 빨개질 시험 | PR |
|---|---|---|---|---|
| `orphan-exited-before-ps-unknown` | `src/remote_ci_monitor/remote_worker.py` | 창 (a) 의 `if not _pid_alive(pgid):` 를 `if False:` 로(다시 보기를 지움, 늘 UNKNOWN) | XR8 (OS 무관) | PR1 |
| `orphan-exited-before-ps-ignores-group` | `remote_worker.py` | 창 (a) 의 `if not _group_alive(pgid):` 를 `if True:` 로(리더만 본다) | XR1 (OS 무관) | PR1 |
| `orphan-exited-before-ps-not-waited` | `remote_worker.py` | 창 (a) 의 `budget.wait(pgid)` 줄을 지운다(2판처럼 기다리지 않고 한 번만 봄) | XR37 (주입 쌍둥이 OS 무관 · 실제 좀비 macOS) | PR1 |
| `orphan-zombie-leader-unknown` | `remote_worker.py` | EPERM 이면 기다리지 않고 UNKNOWN | XR10 (macOS) · XR3 (OS 무관 — 하한 2.0 초를 어김) | PR1 |
| `orphan-eperm-confirmed-without-gone` | `remote_worker.py` | EPERM 이면 `budget.wait` 없이 CONFIRMED | XR3 (OS 무관) · XR31 (macOS) | PR1 |
| `orphan-leaderless-group-not-waited` | `remote_worker.py` | 리더 없음 가지의 `budget.wait(pgid)` 줄을 지운다(오늘처럼 바로 UNKNOWN) | XR34 (주입 쌍둥이 OS 무관 · 실제 좀비 macOS) | PR1 |
| `gone-within-sleeps-first` | `remote_worker.py` | `_gone_within` 이 첫 검사 전에 `seconds` 를 다 잔다(늘 2 초를 씀) | XR8 (OS 무관 — 1.0 초 상한) | PR1 |
| `orphan-gone-budget-per-job` | `remote_worker.py` | `prepare_sessions` 의 판정 줄이 몫 `budget` 을 넘기지 않는다(잡마다 새 2 초) | XR38 (OS 무관 — 4.0 초 상한) | PR1 |
| `rs-orphan-exited-before-ps-unknown` | `rust/rcmw/src/session.rs` | Python 과 같은 자리 · 같은 바꿈 | XR9 (OS 무관) | PR1 |
| `rs-orphan-exited-before-ps-ignores-group` | `session.rs` | Python 과 같은 자리 · 같은 바꿈 | XR2 (OS 무관) | PR1 |
| `rs-orphan-exited-before-ps-not-waited` | `session.rs` | 창 (a) 의 `budget.wait(pgid);` 줄을 지운다 | XR37 (끝나 가는 멤버 쌍둥이 OS 무관 · 실제 좀비 macOS) | PR1 |
| `rs-orphan-zombie-leader-unknown` | `session.rs` | Python 과 같은 자리 · 같은 바꿈 | XR11 (macOS) · XR4 (OS 무관 — 하한 2.0 초) | PR1 |
| `rs-orphan-eperm-confirmed-without-gone` | `session.rs` | Python 과 같은 자리 · 같은 바꿈 | XR4 (OS 무관) · XR31 (macOS) | PR1 |
| `rs-orphan-leaderless-group-not-waited` | `session.rs` | 리더 없음 가지의 `budget.wait(pgid);` 줄을 지운다 | XR35 (끝나 가는 멤버 쌍둥이 OS 무관 · 실제 좀비 macOS) | PR1 |
| `rs-gone-within-sleeps-first` | `session.rs` | `gone_within` 이 첫 검사 전에 `seconds` 를 다 잔다 | XR9 (OS 무관 — 1.0 초 상한) | PR1 |
| `rs-orphan-gone-budget-per-job` | `session.rs` | `SessionDir::prepare` 의 판정 줄이 `&budget` 대신 잡마다 새 `GoneBudget::new(GONE_WAIT_SECONDS)` 를 넘긴다 | XR38 (OS 무관 — 4.0 초 상한) | PR1 |
| `first-claim-not-spread` | `remote_worker.py` | `_first_claim_delay` 가 늘 0 | XR33 | PR2 |
| `first-claim-wait-not-interruptible` | `remote_worker.py` | 흩기 대기의 `self.stopping.wait(delay)` 를 `time.sleep(delay)` 로(정지로 끊기지 않는 대기 — 3판의 `first-claim-ignores-stop` 을 바꿈) | XR24 (정지 뒤 0.5 초 상한) | PR2 |
| `first-claim-lane1-waits` | `remote_worker.py` | `_first_claim_delay` 안의 `if lane < 2: return 0.0` 을 `if lane < 1:` 로(레인 1 도 r 만큼 기다림) | XR22 (함수 값 · `stopping.wait` 0회 둘 다) | PR2 |
| `rs-first-claim-not-spread` | `rust/rcmw/src/worker.rs` | `first_claim_delay` 가 늘 0 | XR33 | PR2 |
| `rs-first-claim-wait-not-interruptible` | `worker.rs` | 흩기 대기의 `self.stopping.wait(delay)` 를 `{ std::thread::sleep(Duration::from_secs_f64(delay)); false }` 로(3판의 `rs-first-claim-ignores-stop` 을 바꿈) | XR24 (정지 뒤 0.5 초 상한) | PR2 |
| `rs-first-claim-lane1-waits` | `worker.rs` | `first_claim_delay` 안의 `if lane < 2 { return 0.0; }` 를 `if lane < 1` 로 | XR22 (순수 함수 `first_claim_delay(1, 0.5) == 0.0` · 고리의 `reached` 에 `"first_claim_wait"` 없음 둘 다) | PR2 |

레인 조건의 자리는 3판에서 정했다(2라운드 A5). 레인 조건은 `_first_claim_delay` / `first_claim_delay` 안에만 있고 고리는 레인 번호를 보지 않는다(§4.4). 그래서 lane1 변이는 순수 함수의 값을 바꾸고, 함수 값 단언과 고리 관찰 둘 다에서 빨개진다. 고리 관찰은 Python 에서는 `stopping.wait` 0회이고 Rust 에서는 `reach` 기록이다. 고리 안에 레인 조건을 따로 두는 구현은 §4.4 와 다르므로 P3 이 확인한다.

플랫폼도 3판에서 다시 봤다(2라운드 참고 지적). orphan 변이마다 OS 와 무관한 시험이 하나 이상 있다. 2판은 `*-zombie-leader-unknown` 두 변이가 macOS 의 실제 좀비 시험(XR10 · XR11)에서만 빨개진다고 적었다. 실제로는 XR3 · XR4 의 하한(2.0 초)이 같은 변이를 OS 와 무관하게 잡는다.

죽일 수 없던 변이 둘은 4판에서 바꿨다(3라운드 A1). 3판의 `first-claim-ignores-stop` · `rs-first-claim-ignores-stop` 은 대기 결과를 버리는 변이였다. 그런데 고리 머리가 정지를 다시 보므로(F39) 이 변이는 원본과 똑같이 움직이고 mutcheck 에서 살아남는다. 지켜야 할 뜻은 「대기가 정지로 끊긴다」이다. 그래서 그 뜻을 깨는 `*-wait-not-interruptible` 로 바꿨다. XR24 에는 「정지 뒤 0.5 초 안」이라는 시각을 더했다. 대기 앞의 `if delay > 0` 가드를 지우는 변이는 두지 않는다. 그 가드를 지우면 레인 1 이 `stopping.wait(0.0)` 을 한 번 부른다. 이것은 `first-claim-lane1-waits` 와 같은 종류의 잘못이고 같은 XR22 관찰(`stopping.wait` 0회)에서 잡힌다.

몫과 첫 검사의 변이는 4판에서 더했다(3라운드 B1 · B2). `*-gone-budget-per-job` 은 몫을 잡마다 새로 만드는 잘못이고 3판 설계와 같다. `*-gone-within-sleeps-first` 는 「이미 없으면 바로 돌아온다」를 깨는 잘못이다. 두 변이 모두 시각 상한으로만 보이므로 상한을 넉넉히 둔다. XR8 · XR9 의 1.0 초 상한은 변이가 쓰는 2.0 초와 1 초 차이가 난다. XR38 의 4.0 초 상한은 변이가 쓰는 6.0 초와 2 초 차이가 난다.

RL31 (b) 의 안전 쪽은 기존 변이 `m5tb-leaderless-group-confirmed` · `rs-m5tb-leaderless-group-confirmed`(F31)가 지킨다. 결정 445 의 기다림 뒤에 산 그룹을 확인됨으로 읽는 잘못을 막는 변이다. 기다림을 그 닻 줄 앞에 두므로 두 변이는 그대로 적용된다. 두 변이의 빨개질 시험에 XR36 의 새 시험을 더해도 된다(add-only). 기존 항목의 `tests` 를 고칠지는 P2 가 판단한다. 고치지 않아도 기존 시험이 빨개진다.

XR6 에는 변이를 두지 않는다. XR6 은 새 줄이 아니라 오늘 동작(결정 432)을 잠그는 행이라 망가뜨릴 새 줄이 없다. 고침이 판정 앞에 좀비 판정을 넣는 쪽으로 가면 XR6 이 빨개진다.

새 시험 파일 `tests/test_worker_orphan_m5x.py` · `tests/test_worker_first_claim_m5x.py` · `tests/test_e2e_wait_registered_m5x.py` 의 이름도 `git grep` 0건이다. cargo 시험 이름은 `xr<번호>_…` 꼴이고 래퍼 접두어는 `session::tests::xr` · `worker::tests::xr` 다.

### 7.3 시험 시간

실제 좀비와 EPERM 을 쓰는 시험 가운데 2~5 초 걸리는 것이 있다. XR1 · XR2 · XR3 · XR4 · XR31 · XR36 은 2 초를 기다린다. XR31 의 실제 좀비 시험은 6 초 뒤에 좀비를 거둔다. XR38 은 몫 하나인 2 초를 기다린다. XR34 · XR35 · XR37 은 0.3 초 뒤에 멤버를 거두거나 끝나게 하므로 1 초 안팎이 걸린다. XR8 · XR9 는 1 초 안에 끝나고 XR24 는 0.1 초 남짓 걸린다. 기존 RL31 (b) 시험 둘은 2 초 길어진다(F33). 20 초를 넘는 시험에는 `@pytest.mark.slow` 를 단다(AGENTS.md 「Traps」).

실제 좀비 시험은 macOS 에서만 돈다(결정 442). pytest 시험은 `skipif(sys.platform != "darwin")` 를, cargo 시험은 `#[cfg(target_os = "macos")]` 를 쓴다. cargo 래퍼의 기대 수는 `sys.platform` 으로 나눈다(§4.9).

실제 좀비는 `process_group=0` 으로 띄운 리더와 `process_group=<리더>` 로 띄운 멤버로 준비한다(F33 (2)). 기존 `_spawn_group` · `spawn_group` 은 setsid 로 새 세션을 만들기 때문에 이 준비에 쓸 수 없다.

48 레인 e2e 에도 기존 RW12(c) 처럼 `@pytest.mark.slow` 를 단다. 새 e2e 는 넷이다(XR19/XR20 두 구현, XR28 두 구현). 걸리는 시간은 `—` 이고 PR2 가 잰다.

## 8. 개인정보 점검

이 마일스톤은 main 릴리스로 끝나고 버전은 메인 세션이 정한다.

다른 레포에서 가져온 내용은 없다. 보고서에 적힌 사용자 경로(`/Users/...`)는 레포 밖 핸드오프 폴더에만 있고 이 명세에는 옮기지 않는다. 데이터 폴더는 `~/.local/share/rcm-devtest-flaky` 꼴로만 적는다. 측정 스크립트는 §3.2.1 에 전문을 싣되 저장 경로는 싣지 않고 `<워크트리>` · `<D>` 같은 자리표시자만 쓴다. 출력에 나오는 pid 와 시각은 개인정보가 아니다.

dev 에서 main 으로 가는 PR 전의 점검은 메인 세션의 절차대로 한다.

## 9. 위험

이 설계가 막는 위험과 막는 법이다.

| # | 위험 | 막는 것 |
|---|---|---|
| R1 | 고침이 산 그룹을 확인됨으로 읽어 홀드를 풀고 같은 일이 두 번 돈다(되돌릴 수 없음) | 확인됨은 ESRCH 뒤에만: (a) · (c) 는 리더 pid ESRCH 를 본 뒤 기다림 끝의 그룹 ESRCH(결정 429 · 445 — 오늘 `remote_worker.py:1421-1425` 와 같은 증거), (b) 는 기다림 안에 pid · 그룹 둘 다 ESRCH(결정 430). pid 가 기다리는 동안 그룹 리더가 아닌 프로세스로 재사용되면 원래 그룹이 없어 CONFIRMED — 오늘 재사용 판정(`:1430-1431`)과 같고 산 그룹을 확인됨으로 읽는 길이 아니다(§4.10). 기다림 몫(결정 446)은 기다리는 시간만 줄인다 — 몫이 떨어지면 오늘처럼 한 번만 보고 판정하므로 CONFIRMED 가 UNKNOWN 으로 바뀔 수는 있어도 그 반대는 없다(§4.11). XR1 · XR2 · XR3 · XR4 · XR5 · XR31 · XR36 · XR38 + 변이 `*-ignores-group` · `*-eperm-confirmed-without-gone` · 기존 `m5tb-leaderless-group-confirmed` 짝 |
| R2 | 기다림 2 초가 등록을 늦춘다 | 이 계획이 등록 전 판정에 더하는 기다림은 시작 한 번에 **합쳐 2 초 이하**다 — 등록 전 판정 전체가 몫 하나를 나눠 쓴다(결정 446, §4.11, XR38 · 변이 `*-gone-budget-per-job`). 몫이 없으면(3판) 시작마다 `2 초 × N`, N = 이 시작이 잠그는 모든 「모름」 죽은 세션(7 일까지 남아 시작마다 다시 판정됨)의 「그룹이 남는 잡」 수의 합이라 크래시 · 재시작 고리에서 끝없이 늘 수 있었다(F38, 3라운드 B1 — 3판의 「한 죽은 세션에 최대 128 초」는 상한이 아니었다). 그룹이 이미 없는 잡은 기다림이 잠들지 않아 몫을 쓰지 않는다(§4.2 첫 검사, XR8 · XR9 · 변이 `*-gone-within-sleeps-first`). 좀비만 남은 그룹은 1 ms 안에 사라진다(M11). 기존 grace 길(잡마다 최대 12 초, F35)은 그대로이고 몫을 쓰지 않는다. 재확인은 등록 뒤 잡마다 따로 도는 타이머라 등록을 늦추지 않고 heartbeat 를 막지 않는다(F35) |
| R3 | 흩기가 레인 2 시험을 늦추거나 깨뜨린다 | Python: `tests/test_worker_m5q_drain.py`(`Rig.worker` 기본 레인 2, `:160`)를 가장 나쁜 대기 0.999 초로 흉내 내 44 개 모두 통과(M10) — rig 변경 없음. 드레인은 대기 중인 레인을 기다린다(F32). Rust: `rw21_drain_a_…`(`worker.rs:4498`, 레인 2)는 흉내를 못 냈다 → P2 가 고친 뒤 돌린다(§6 15). 깨지면 그 시험의 기다림만 늘리지 않고 원인을 §13 에 적는다 |
| R4 | 두 구현이 어긋난다 | 행마다 두 구현, 같은 로그 바이트, 짝 변이 |
| R5 | 흩기만으로 부하 큰 맥미니에서 시작 503 이 다 안 사라진다(보고서 확신 「Medium」) | XR27 루프(`/api/status` 기준). 남으면 서버 쪽 S1 을 새 명세로(이 계획의 §13 이 아니라 새 승인). `/worker/*` 503 수는 루프가 모아 보고한다 |
| R6 | 형제 세션이 같은 문제를 반대로 고친다 | spec PR 전에 메인 세션이 `git fetch` 뒤 dev 의 `[Unreleased]` · 열린 PR 을 다시 본다 |
| R7 | 운영 반영 때 Rust 고침이 안 닿는다(서버가 내주는 `rcmw` 가 옛 판) | §6 18 — 새 판 바이너리를 먼저 놓는다 |
| R8 | Linux 의 좀비 동작이 다르다 | 고침은 ESRCH 만 믿는다(§4.9). 실제 좀비 시험은 macOS 표식(결정 442), 규칙은 OS 무관 시험(주입 XR1~XR4 · XR8 · XR9 · XR34 쌍둥이 · XR37 Python 쌍둥이, 끝나 가는 멤버 XR35 · XR37 Rust 쌍둥이, XR36)이 본다. cargo 래퍼 기대 수는 플랫폼으로 나눠 비 macOS 에서 거짓 빨강이 없다(F36). Linux 실행 증거는 m5u 결정 370 대로 없음 |
| R9 | 기존 시험 단언이 몰래 약해진다 | §6 14 를 P3 이 본다 |
| R10 | 1 분 부하 평균 15 에서 launchd 가 좀비를 2 초 안에 거두지 못한다(XR13 · XR16 이 기댐) | 이 계획이 기대는 꼴(부모가 죽어 launchd 로 넘어간 리더와 이미 좀비인 멤버 · 그룹 SIGKILL)을 그대로 쟀다: 1 분 부하 평균 약 3.9(15 분 평균 11.7)에서 그룹이 사라지기까지 최대 0.7 ms(M11, 4판 — 3라운드 B3: 3판이 든 M9 는 산 고아를 거두는 시간이라 대용 값이었다). 산 고아의 꼴은 1 분 평균 약 6.6 에서 최대 0.9 ms(M9). §3.2.1 로 다시 잴 수 있다 — 2 초는 2800 배가 넘는 여유. 넘으면 UNKNOWN → 63 초 재확인(오늘과 같음, 안전 쪽)이고 XR16 루프의 실패로 보인다. 1 분 평균 15 의 값은 `—`(§3.3) |

## 10. 요청자 문서에 돌려줄 것

없다. 요청자는 오너이고 돌려줄 다른 레포 문서가 없다.

## 11. 결정 표

「오너 확인」 열의 「확정(위임 · 사후 보고, 2026-12-02)」은 상시 규칙 「오너 결정은 위임됨 — 추천대로 조치하고 사후 보고(보고서에 결정 절)」(2026-12-01)에 따라 추천대로 확정했다는 뜻이다. 4판에서 결정을 접으며 이렇게 바꿨다(in 파일 §4). 확정한 결정은 완료 보고서의 결정 절에 사후 보고한다. 결정 페이지는 띄우지 않았다. 레인(440)도 같다. 답이 추천과 다른 행은 없다. 오너의 답을 기다리며 일을 멈추게 하는 ⛔ 행도 없다. 「요청과 다름」 칸이 있는 행(428 · 430 · 434 · 444 · 445 · 446)이 사후 보고 목록이다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 428 | 범위 | 두 시험이 잡은 것은 제품 결함 — 두 워커 구현을 고친다. 시험 한도 · 단언은 그대로. 버린 안: `wait_state` 를 63 초 넘게(감독 잡이 1 분 넘게 `running` 인 결함을 숨김), 다시 돌리기 · 격리 | 확정(위임 · 사후 보고, 2026-12-02) | 오너 말은 「흔들리는 시험 두 건」 — 이 계획은 시험이 아니라 제품을 고친다 |
| 429 | 창 (a) | 신원을 못 읽으면(Python `remote_worker.py:1426-1429`, Rust `session.rs:198-203`) 리더 pid 를 다시 본다. 살아 있으면 기다리지 않고 오늘대로 `cannot verify process` 로그 + UNKNOWN. 없으면(3판) 결정 445 와 같은 기다림 — 판정의 몫 `budget.wait(pgid)`(최대 2 초, 결과는 버림, 4판 결정 446) 뒤 그룹이 ESRCH 면 CONFIRMED, 남으면 오늘대로 로그 + UNKNOWN, 신호 0. 두 구현. 이유: 창 (a) 는 리더가 거둬지는 순간에만 열리고 그때 멤버 좀비가 거둬지는 중일 수 있다 — 그룹 전체가 1 ms 안에 사라진다(F15, M11 — 2라운드 B1, 4판에서 그 꼴로 다시 잼). 버린 안: `ps` 다시 읽기 · 못 읽으면 확인됨 · 기다림 없이 한 번만 다시 보기(2판) · 산 리더에서도 기다리기 | 확정(위임 · 사후 보고, 2026-12-02) | — |
| 430 | 창 (b) | SIGTERM 의 `killpg` EPERM → 최대 2 초(판정의 몫, 결정 446) 동안 pid · 그룹 ESRCH 를 기다려 사라지면 CONFIRMED, 남으면 새 로그 `orphan #<N>: cannot signal process group <pgid> — not touching it` + UNKNOWN. 새 도우미 `_gone_within` / `gone_within`(첫 검사는 잠들기 앞 — 이미 없으면 바로 참, 4판). 시험 시각 범위는 `2.0 ≤ t < 5.0` 초(상한은 grace 고리가 아님만 가름, 부하 여유). 버린 안: EPERM = 바로 확인됨 · `ps -o stat=` 로 좀비 판정 · grace + 2 기다림 · 재확인 당기기 | 확정(위임 · 사후 보고, 2026-12-02) | 새 로그 줄(요청에 정의 없음) |
| 431 | 공유 신원 함수 | `_pid_alive` · `_group_alive` · `process_start` · `ident::*` 는 그대로. 판정 안에서만 다시 본다. 짝 상태 · 러너 영향 0 → XR17 · XR18 · Q6 뺌 | 확정(위임 · 사후 보고, 2026-12-02) | — |
| 432 | 좀비 리더 + 산 멤버(Q2) | 오늘대로 그룹에 신호를 보내고 멈춘 뒤 확인. 근거: 좀비의 시작 문자열이 신원을 증명(M8), 좀비가 pid 를 쥐는 동안 재사용 없음. 이것은 일부러 RL31 (b)(리더 pid 가 없는 그룹)가 아니다 — 좀비 리더는 pid 를 쥐어 신원이 유효하다. 버린 안: UNKNOWN(산 멤버가 63 초 재확인까지 남음) | 확정(위임 · 사후 보고, 2026-12-02) — 3판까지 결정 페이지 Q2 로 올릴 질문이었음 | — |
| 433 | Rust 시험 자리 | `judge_orphan_with` 에 `send_group` 매개변수, `judge_orphan` 은 `libc::killpg`. 버린 안: 다른 uid 프로세스로 진짜 EPERM(root 필요) | 확정(위임 · 사후 보고, 2026-12-02) | — |
| 434 | 첫 claim 흩기 | 레인 1 은 바로, 레인 k ≥ 2 는 `r × CLAIM_MIN_INTERVAL`(r ∈ [0,1), 같은 난수원)을 `stopping.wait` 로 기다린 뒤 고리에. Python `_first_claim_delay`, Rust `first_claim_delay` · `rand01`. 버린 안: 시험만 고침 · 레인 번호 고정 간격 · 2 초 폭 | 확정(위임 · 사후 보고, 2026-12-02) | 레인 2..N 의 첫 claim 이 0~1 초 늦어짐(요청에 정의 없음) |
| 435 | 흩는 폭 | `CLAIM_MIN_INTERVAL`(1.0 초). 새 상수 · 설정 키 없음 | 확정(위임 · 사후 보고, 2026-12-02) | — |
| 436 | 일시정지 중 시작(Q4) | 흩기가 `paused` 검사보다 앞이라 각 레인의 위상이 `wait(1.0)` 격자에 남는다 — 따로 코드 없이 범위에 넣고 XR28 로 확인 | 확정(위임 · 사후 보고, 2026-12-02) | — |
| 437 | 등록 대기 도우미(Q5) | 200 이 아니면 바로 `AssertionError`(상태 코드 · 본문), 다시 묻지 않음. `OSError` 는 지금처럼 「아직」. 버린 안: 「아직」으로 다시 묻기 · 그대로 | 확정(위임 · 사후 보고, 2026-12-02) — 3판까지 결정 페이지 Q5 로 올릴 질문이었음 | — |
| 438 | 부하 루프 횟수 · 실패의 뜻(Q3) | XR16 180 회(루프 둘 × 90): 고치지 않은 코드가 통과할 확률 (59/60)^180 ≈ 4.9 %. XR27 구현마다 60 회: Rust 기준선 1/20 이면 (19/20)^60 ≈ 4.6 %. Python 기준선 `—`. XR27 의 실패는 `/api/status` 비 200 · 도우미 실패 · 시험의 다른 단언이고 `/worker/*` 503 은 세어 보고만 한다(RW12 (c) 는 `/api/status` 만 요구, `docs/m5u-workplan.md:1035`) | 확정(위임 · 사후 보고, 2026-12-02) — 3판까지 결정 페이지 Q3 로 올릴 질문이었음 | — |
| 439 | XR23 시각 범위(Q1) | 레인 2..48 의 첫 claim 가운데 가장 늦은 것이 레인 1 의 첫 claim 보다 0.3 초 이상 5.0 초 미만 늦다(3판: 「마지막 레인」을 이렇게 고침 — 레인 48 하나로 읽으면 확률 0.3 으로 실패). 레인 1 대기는 0(XR22). 하한 0.3: 47 개 균등 난수의 최댓값이 0.3 미만일 확률 0.3^47. 상한 5.0: 누적 대기 같은 큰 잘못만 가르고 부하(평균 약 15)의 여유를 둔다 — 폭 1.0 초는 XR33 이 결정적으로 본다 | 확정(위임 · 사후 보고, 2026-12-02) — 3판까지 결정 페이지 Q1 로 올릴 질문이었음 | — |
| 440 | PR 분할 · 레인 | PR1 고아 판정 · PR2 첫 claim + 도우미, 물결 1 에서 함께. 둘 다 full(신호 · 재시작 / 동시성 조건) | 확정(위임 · 사후 보고, 2026-12-02) — 레인도 위임(in 파일 §4) | — |
| 441 | 문서 | CHANGELOG `Fixed` 두 줄만. `docs/configuration.md:1779-1780` 의 약속을 되살리는 고침이고 흩기는 1 초 미만이라 문서 안 고침. 버린 안: `lanes` 설명에 한 줄 | 확정(위임 · 사후 보고, 2026-12-02) | — |
| 442 | Linux · 플랫폼 표식 | OS 무관: 주입(XR1~XR4 · XR8 · XR9 · XR34 쌍둥이 · XR37 Python 쌍둥이), 진짜 프로세스(XR36, XR35 · XR37 의 Rust 「끝나 가는 멤버」 쌍둥이). 실제 좀비 시험(XR6 · XR10 · XR11 · XR12 · XR31 · XR34 · XR35 · XR37 의 실제 좀비 부분)은 pytest `skipif(sys.platform != "darwin")` · cargo `#[cfg(target_os = "macos")]` — macOS 의 「좀비만 든 그룹에 `killpg` EPERM」(M8)에 기대고 Linux 의 답은 `—`. 실제 좀비 준비는 `process_group=0` 리더 + `process_group=<리더>` 멤버(setsid 도우미는 EPERM, F33). cargo 래퍼 `session::tests::xr` 기대 수는 `7 + (6 if sys.platform == "darwin" else 0)`(F36, 4판에서 XR38 더함), `worker::tests::xr` 는 6(모두 OS 무관). XR31 의 2판 Linux 쌍둥이는 XR3 과 겹쳐 뺌. 「끝나 가는 멤버」 쌍둥이에는 고아를 거두지 않는 PID 1 의 Linux 컨테이너 주석만. Linux 증거는 m5u 결정 370 대로 없음 | 확정(위임 · 사후 보고, 2026-12-02) | — |
| 443 | 변이 | §7.2 의 22 개(Python 11 · Rust 11, PR1 16 · PR2 6). 3판에서 `orphan-exited-before-ps-not-waited` · `rs-orphan-exited-before-ps-not-waited`(→ XR37) 더함. 4판에서 죽일 수 없던 `first-claim-ignores-stop` · `rs-first-claim-ignores-stop` 을 `first-claim-wait-not-interruptible` · `rs-first-claim-wait-not-interruptible`(→ XR24 의 시각) 로 바꾸고(F39), `gone-within-sleeps-first` · `rs-gone-within-sleeps-first`(→ XR8 · XR9 의 1.0 초) · `orphan-gone-budget-per-job` · `rs-orphan-gone-budget-per-job`(→ XR38) 더함. lane1 변이의 자리는 `_first_claim_delay` / `first_claim_delay` 안의 레인 조건이고 XR22 가 함수 값과 고리 관찰(Python `stopping.wait` 0회 · Rust `reach("first_claim_wait")` 없음)로 잡는다. orphan 변이마다 OS 무관 시험이 하나 이상. XR6 은 변이 없음(오늘 동작을 잠그는 행) | 확정(위임 · 사후 보고, 2026-12-02) | — |
| 444 | 서버 쪽 고침 | 버림: S1 `/api/status` 칸 분리 · S2 `max_concurrent_requests` 올리기 · S3 서버가 claim 늦추기(§4.5). 흩기로 남는 `/api/status` 503 이 XR27 에 보이면 새 명세 | 확정(위임 · 사후 보고, 2026-12-02) | in 파일이 대안으로 따져 보라 한 것 — 고르지 않음 |
| 445 | 창 (c): 리더 없음 · 그룹 산 것 | 리더가 없으면 판정의 몫 `budget.wait(pgid)`(Python `_gone_within` / Rust `gone_within` 을 부름)로 최대 2 초 기다린다(결과는 버림, 몫은 결정 446). 그 뒤 기존 줄 그대로: 그룹이 ESRCH 면 CONFIRMED, 남으면 `leader gone but its group is alive` + UNKNOWN, 신호 0. 증거는 「리더 pid ESRCH 를 본 뒤 그룹 ESRCH」(3판에서 글을 설계에 맞춤 — 2판의 「pid 와 그룹 둘 다 · 재사용이면 UNKNOWN」은 설계와 어긋났다). 기다리는 동안 pid 가 그룹 리더가 아닌 프로세스로 재사용되면 원래 그룹이 없어 CONFIRMED(오늘 `remote_worker.py:1430-1431` 의 재사용 판정과 같음), 새 그룹의 리더면 UNKNOWN. 그 길에는 행을 두지 않음(Excluded (rare), §4.10). 기다림은 기존 `if _group_alive(pgid):` 줄 앞에(변이 닻 유지, F31). RL31 (b) 안전 규칙 그대로(XR36). 버린 안: XR13 로그 목록에만 더함 · `ps -o stat=` 로 좀비 판정 · 리더 없음 + EPERM = 없음 · 감독자 고침 · `_gone_within` 결과로 판정(닻이 깨짐). 2판의 버린 안 「신원 다시 보기에도 기다림」은 3판에서 받아들임(결정 429) | 확정(위임 · 사후 보고, 2026-12-02) | 리더 없는 산 그룹의 「모름」이 2 초 늦게 나온다(요청에 정의 없음) |
| 446 | 등록 전 판정의 기다림 몫(3판에서 더함, 4판에서 다시 정함 — 3라운드 B1) | 등록 전 판정 한 번(Python `prepare_sessions` · Rust `SessionDir::prepare`, 같은 주인의 죽은 세션 전체)이 기다림 몫 하나 2 초(`_GoneBudget(2)` / `GoneBudget::new(GONE_WAIT_SECONDS)`)를 만들어 모든 판정에 넘긴다. 결정 429 · 430 · 445 의 기다림은 그 몫에서 쓴다 → 이 계획이 더하는 기다림은 시작 한 번에 합쳐 2 초 이하. 몫이 떨어진 뒤의 잡은 한 번만 본다(오늘과 같은 판정, 안전 쪽). `_gone_within` / `gone_within` 의 첫 검사는 잠들기 앞이라 그룹이 이미 없는 잡은 몫을 쓰지 않는다. 재확인(등록 뒤, 잡마다 따로 도는 타이머)은 잡마다 새 2 초 — `judge_orphan` 서명 그대로(몫은 선택 매개변수). 기존 grace 길(F35)은 몫 밖, 그대로. 이유(F38): 「모름」 죽은 세션은 7 일까지 남아 시작마다 다시 판정되고 2 초를 다 쓰는 그룹은 일부러 건드리지 않아 남으므로, 잡마다 2 초(3판)면 등록 지연이 `2 초 × N`(N = 모든 「모름」 D 의 그룹이 남는 잡 수의 합, J_D 는 죽은 워커의 레인 수 ≤ 64 + 그룹 미확인 표식 잡 — 상한 없음)으로 크래시 · 재시작 고리에서 끝없이 는다. 3판의 「한 죽은 세션에 최대 128 초」는 상한이 아니었다. 잠금: XR38, 변이 `*-orphan-gone-budget-per-job` · `*-gone-within-sleeps-first`. 버린 안: ① 3판 그대로(잡마다 2 초, 식만 적기 — 끝없이 늘 수 있다) ② 판정 시작부터 2 초까지 기한 하나(기존 grace 길이 몫을 다 먹는다 — kill -9 뒤 흔한 길) ③ 모두 한 번 본 뒤 남은 것을 한꺼번에 기다림(두 단계로 나누는 큰 고침, 로그 · 변이 닻이 모두 움직임 — 얻는 것은 몫이 떨어진 뒤 잡의 드문 창뿐) ④ 한 번 「모름」이던 잡은 다음 시작에 안 기다림(세션 폴더 형식이 바뀜) ⑤ 「모름」 D 를 더 빨리 지움(m5tb 결정 327 을 바꿈) | 확정(위임 · 사후 보고, 2026-12-02) | 등록 전 판정이 이 계획 때문에 늦어지는 시간이 시작 한 번에 최대 2 초(요청에 정의 없음). 몫이 떨어진 뒤의 잡은 방금 끝난 그룹이어도 오늘처럼 「모름」 → 재확인 |

## 12. 격리 반박에서 바뀐 것

### 1판 표

scenario-author 의 표에서 옮기면서 빼거나 고치거나 더한 행이다.

| 행 | 바뀐 것 | 이유 |
|---|---|---|
| XR7 | 뺌 → §6 14(P3 확인 항목) | 기존 시험 이름의 목록이라 행으로 두면 태그 주석만 늘고, 「단언이 diff 에서 안 바뀜」은 시험이 아니라 리뷰가 본다. 그 시험들은 rcm-ci 가 매 PR 돌린다 |
| XR17 | 뺌 | 결정 431 — `pair_state.writer_alive` 가 쓰는 공유 함수를 바꾸지 않는다. Q6 도 사라짐 |
| XR18 | 뺌 | 결정 431 — 러너의 `ident::group_alive` 를 바꾸지 않는다(`ident.rs` 는 어느 PR 의 owns 에도 없다) |
| XR21 | 뺌 | 녹화기에 응답 끝 시각이 없고(`tests/request_recorder.py:98-109` 의 기록 키에 `done_at` 없음), 프록시의 겹침은 서버 세마포어 수와 같지 않다. 같은 결과를 XR19 · XR20 의 `/api/status` 단언이 직접 본다 |
| XR3 · XR4 | 결과에 시각 범위 | 결정 430 의 기다림 |
| XR5 | 「어디서」를 기존 시험 + 새 Python 시험으로 | `ps` 시한 초과는 `ps_start` 가 None(F6) — 같은 길 |
| XR6 | undecided → 결정 432 의 결과로 | Q2 |
| XR10 · XR11 | 시험이 0.3 초 뒤 거둔다 · 거두기 전 확인 없음 | 결정 430: 거두기 전 확인됨 없음(양쪽 경계) |
| XR12 | 「리더가 끝난 0.3 초 뒤 거둔다」 · 비회귀로 | F4: 이 길은 오늘도 맞다 |
| XR13 | 「등록한 뒤」 → 「뜬 뒤」, 로그 0줄 목록에 `cannot signal process group` 더함 | 시험이 등록 시각을 따로 안 잰다(`wait_state` 는 새 워커를 띄운 뒤 부름). 새 로그 줄(결정 430) |
| XR16 · XR27 | N 을 결정 438 로 | Q3 |
| XR19 · XR20 | 같은 새 시험의 두 매개변수로 | Python 48 레인 e2e 가 없었다(F24) |
| XR22 | B1 = 0 으로 정함 | 결정 434: 레인 1 은 대기 없음 |
| XR23 | 등록 응답이 아니라 레인 1 의 첫 claim 을 기준으로 | 등록과 첫 claim 사이에 측정 · 첫 heartbeat(F18)이 있어 부하에서 늘어난다. 결정 439 |
| XR24 | e2e 부분 뺌, 단위만 | 신호가 닿은 순간과 녹화기 시각을 같은 시계로 못 맞춘다(신호 처리 지연). 레인이 claim 없이 끝나는 것은 단위가 결정적으로 본다 |
| XR26 | 어디서에 줄 번호 | — |
| XR28 | undecided → 결정 436 의 결과, 해제 5 초 뒤 | Q4 |
| XR29 | `tests/test_e2e_worker_m5q.py:148` 뺌, 결과를 결정 437 로 | F23(HTTP 를 안 읽음), Q5 |
| XR31 | 더함 | 결정 430 의 안전 쪽: 좀비가 남은 동안 확인됨이 안 나온다 |
| XR32 | 더함 | edge-scope 「Live lane」: 워커 재시작은 common, 결과는 잡이 잘못된 상태(HIGH 2), 수단은 `kill -9` |
| XR33 | 더함 | 흩기 자체를 결정적으로 잠그는 행(XR19 · XR20 은 확률적) — 변이 `first-claim-not-spread` 가 빨개질 자리 |
| 제외 줄 | 「다른 클라이언트가 칸 32 를 채움」을 Excluded 에서 「일부러 뺀 것」으로 | 보고서 검색 1건(H8)이 그 동작을 확인한 기록 — 「rare」가 아니라 이 계획이 안 바꾸는 길 |

### 1라운드

검증 기록은 PR #335 에 남은 `verify-round: 910a2a6334d3c67d4bf159255eb91bcd43ff30a9 stage=P1 verifiers=2 high=0 medium=3 low=5 unknown=3` 이다. 받아들이지 않은 지적은 없다. LOW 「XR6 변이」만 일부를 받아들였다(아래 표).

| 지적 | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|
| B1 셋째 좀비 경합(리더 거둬짐 · 좀비 멤버만) | MED | 리더 없음 · 그룹 산 것 → 바로 UNKNOWN(F1), §3 은 `members_left` 가 좀비를 세는지 말하지 않음, XR13 0줄 목록에 `leader gone` 없음 | 창 (c) 로 닫음: 2 초 `_gone_within` 뒤 사라지면 CONFIRMED, 남으면 오늘대로 UNKNOWN · 신호 0(§4.10). `members_left` 는 좀비를 센다(M8, F15) — 창 (c) 는 감독자의 자기 SIGKILL 길에서 열린다. XR13 0줄 목록에 `leader gone but its group is alive` 더함. 새 행 XR34 · XR35 · XR36, 변이 둘 | 445(새), 442 · 443 고침 |
| A1 = B2 XR19 · XR20(· XR27 · XR28)이 `/worker/*` 503 0건까지 단언 | MED | 「`/worker/*` 답에 503 0건」 단언 | `/api/status == 200` 만 단언(RW12 (c) 글자대로). `/worker/*` 503 수는 `worker 503: <n>` 한 줄로 찍고 XR27 루프가 모아 보고 | 438 고침 |
| A2 실제 좀비 시험에 플랫폼 가드 없음 | MED | 「macOS 에서만 돈다」 문장만 | pytest `skipif(sys.platform != "darwin")` · cargo `#[cfg(target_os = "macos")]` 를 XR6 · XR10 · XR11 · XR12 · XR31 · XR34 · XR35 의 실제 좀비 부분에. XR31 · XR34 에 OS 무관 주입 쌍둥이 | 442 고침 |
| Rust XR6 이 §5 · §6 에 없고 변이 없음 | LOW | PR1 cargo 목록 · §6 6 행에 XR6 없음 | 둘 다에 XR6 더함(cargo `session::tests::xr6_…`). 변이는 두지 않음 — XR6 은 오늘 동작을 잠그는 행이라 바꿀 새 줄이 없다(§7.2 끝) | 443(일부 받아들임) |
| 「레인 1 대기 0」 변이 없음 | LOW | `*-not-spread` 둘은 대기를 늘 0 으로 만들어 XR22 를 못 깬다 | `first-claim-lane1-waits` · `rs-first-claim-lane1-waits` 더함(레인 1 도 대기) → XR22 | 443 고침 |
| 줄 번호 셋 | LOW | `tests/test_cli_worker.py:497`, `session.rs:197-203`, `docs/configuration.md:1778-1779` | `:496`, `:198-203`, `:1779-1780` | 429 · 441 고침 |
| 새 시간 상한 여유가 좁음 · XR13 「cannot verify process 0건」 거짓 빨강 | LOW | XR3 · XR4 · XR31 `2.0 ≤ t < 3.0`, XR10 · XR11 「거둔 뒤 1.0 초 안」, XR23 「≤ 2.0」 | 모두 상한 `< 5.0` 초 + 이유(§7.1 공통 규칙). XR13 의 로그 단언은 끝 상태 단언 뒤에 두고, 정당한 `ps` 시한 초과면 30 초 단언이 먼저 빨갛다는 이유를 행에 적음 | 430 · 439 고침 |
| 결정 432 를 §1.2 에 RL31 (b) 와 구별해 적기(제안) | LOW | §1.2 에 없음 | §1.2 · §4.2 · 결정 432 행에 「일부러 RL31 (b) 가 아니다 — 좀비는 pid 를 쥐어 신원이 유효」 | 432 고침 |
| unknown: 부하에서 launchd 가 감독자 좀비를 2 초 안에 거두는가 | unknown | §3.3 `—` | 잼(M9): 부하 평균 약 9 에서 300 회 최대 1.6 ms. 15 는 `—`, 위험 R10 | — |
| unknown: lanes=2 rig 시험이 레인 2 의 첫 claim 시각에 기대는가(R3) | unknown | `:619` · `:789` · `:846` 셋만 들고 「P2 가 확인」 | `Rig.worker` 기본 레인 2(`:160`)라 그 파일 전체가 대상. 가장 나쁜 대기로 흉내 내 44 개 통과(M10) → rig 변경 없음. 드레인은 대기 레인을 기다린다(F32). Rust `rw21_drain_a_…` 는 P2 가 돌린다 | — |

### 2라운드

검증 기록은 PR #335 에 남은 `verify-round: e32f53121ee125fb8e33e1e7674f3cbb4f753508 stage=P1 verifiers=2 high=0 medium=1 low=9 unknown=1` 이다. 받아들이지 않은 지적은 A2 의 대응 부분 하나다. A2 는 sleep 을 늘리거나 로그 줄을 기다리게 하자고 했고, 받아들이지 않은 이유는 아래 표의 A2 행에 적었다. 나머지 지적은 모두 받아들였다.

| 지적 | 등급 | 2판 | 3판 | 결정 |
|---|---|---|---|---|
| B1 창 (a) 다시 보기에 기다림이 없다 — 창 (a) 는 리더가 거둬지는 순간에만 나고 그때 멤버 좀비가 약 1 ms 간격으로 거둬지는 중이라, 다시 보기가 「리더는 거둬졌고 멤버는 좀비」를 보는 일이 독립적으로 드문 일이 아니다 | MED | 한 번만 다시 봄(기다림 없음). 「1 ms 안에 겹쳐야 해서 드물다」(§4.1, Excluded (rare) 줄, 결정 445 의 버린 안 ⑤) | 리더 pid 가 없으면 결정 445 와 같은 `_gone_within` / `gone_within` 2 초 기다림 뒤 그룹으로 판정(§4.1). 리더가 살면 기다리지 않음(XR5 그대로). 그 Excluded 줄은 뺌. 새 행 XR37(두 구현, 실제 좀비 + OS 무관 쌍둥이), 새 변이 `orphan-exited-before-ps-not-waited` · `rs-orphan-exited-before-ps-not-waited`. XR1 · XR2 에 2 초 시각 범위. XR8 의 로그 줄 `cannot verify process` 는 1판부터 XR13 의 「없어야 할 줄」 목록에 있다 — 고칠 것 없음 | 429 · 443 · 445 고침 |
| A1 = B2 결정 445 · §0 · §4.10 · R1 의 「pid 와 그룹 둘 다 없어야 CONFIRMED, 재사용이면 UNKNOWN」과 결과를 버리는 설계가 어긋남 | LOW | 글: pid · 그룹 둘 다. 설계: 결과를 버리고 기존 `_group_alive` 줄로 판정 | 글을 설계에 맞춤: (a) · (c) 는 「리더 pid ESRCH 를 본 뒤 그룹 ESRCH」, (b) 만 「pid · 그룹 둘 다」. 그룹 리더가 아닌 프로세스로의 재사용은 CONFIRMED(오늘 `remote_worker.py:1430-1431` 의 재사용 판정과 같음), 새 그룹 리더로의 재사용은 UNKNOWN. 잠그는 행은 두지 않음 — 2 초 안 pid 재사용은 Excluded (rare) 줄(그 줄을 고쳐 적음), 결과가 오늘 판정과 같고, 안전 쪽은 XR36 · 기존 `m5tb-leaderless-group-confirmed` 짝이 잠근다. 설계를 글에 맞추는 안은 기존 변이 닻을 깨서 버림(§4.10 ⑤) | 445 고침 |
| A6 = B3 등록 전 판정이 잡마다 2 초씩 쌓인다(48 레인이면 최대 96 초) | LOW | R2 · §4.10 「그 잡에서만」 | 상한을 적음: 그룹이 남는 잡 J 개 → 약 2J 초, 한 죽은 세션에 최대 128 초(64 레인). 기존 grace 길이 잡마다 최대 12 초를 이미 차례로 쓴다(F35). 묶는 안 둘(기한 하나 · 한꺼번에 기다림)은 이유와 함께 버림. R2 · XR36 · §0 에 반영 | 446 새로 |
| A2 `m5tb_live.sh:2898-2902` 의 RL31(b) 실기 줄이 `sleep 5` 뒤 grep — 445 로 그 줄이 2 초 늦어진다 | LOW | F34 에 정적 잠금 시험만 | F34 에 하네스를 더함(`:2897-2902`, `:1477`, `:334`). 대응(sleep 늘리기 · 줄 기다리기)은 **받아들이지 않음**: 그 줄은 등록 전 판정에서 나오고(Python `remote_worker.py:3797` → `:3801`, Rust `worker.rs:2114` → `:2127`), 로그는 바로 나가며(`remote_worker.py:1609` flush, `session.rs:503-505`), `worker_start` 는 등록을 30 초까지 기다린 뒤 돌아온다(`m5tb_live.sh:2273`). 2 초는 그 30 초 안에서 쓰이고 `sleep 5` 는 줄이 이미 있는 뒤에 시작한다. PR1 범위에 「하네스 안 고침」과 이유를 적음 | — |
| A3 cargo 래퍼 `ran()` 은 접두어마다 `passed >= want`, cargo 가 없을 때만 건너뜀 — `#[cfg(target_os = "macos")]` 시험이 비 macOS 에서 수를 모자라게 한다 | LOW | 래퍼 기대 수 언급 없음 | 접두어 `session::tests::xr` 기대 수를 `6 + (6 if sys.platform == "darwin" else 0)` 으로(§4.9, F36). 접두어를 따로 두는 안은 버림 | 442 고침 |
| A4 XR23 · 결정 439 의 「마지막 레인」 | LOW | 「마지막 레인의 첫 claim」 | 「레인 2..48 의 첫 claim 가운데 가장 늦은 것」(레인 48 하나면 0.3 확률로 실패) | 439 고침 |
| A5 `rs-first-claim-lane1-waits` 의 자리가 「같은 것」뿐 — 레인 조건이 고리 안에 있으면 XR22 Rust 칸이 못 잡는다 | LOW | 자리 미정, XR22 Rust 는 순수 함수 값만 | 레인 조건은 `_first_claim_delay` / `first_claim_delay` 안에만, 고리는 대기 > 0 일 때만 기다림(§4.4). 두 lane1 변이의 바꿈을 그 줄로 적음. XR22 Rust 에 고리 관찰(`reach("first_claim_wait")` 이 `reached` 에 없음, F37) 더함 — Python 의 「`stopping.wait` 0회」와 같은 꼴 | 443 고침 |
| B4 XR34 · XR35 의 실제 좀비 준비 — `_spawn_group`(setsid) · `spawn_group`(setsid)으로는 다른 세션의 그룹에 `setpgid` 할 수 없다(EPERM) | LOW | 「리더 그룹에 `os.setpgid` 로 넣은 자식」 · 「`process_group(<리더>)`」 | 리더를 시험 세션 안의 자기 그룹으로(`Popen(…, process_group=0)` · `Command::process_group(0)`), 멤버를 `process_group=<리더 pid>` 로. 기존 setsid 도우미는 쓰지 않는다(F33 (2)). M8 (2) 를 이 준비로 다시 쟀다(§3.2.1) | 442 고침 |
| (참고) `orphan-zombie-leader-unknown` 두 변이는 darwin 가드 시험으로만 빨개진다 · XR31 의 Linux 쌍둥이가 XR3 과 같은 준비면 중복 | 참고 | 두 변이의 빨개질 시험 XR10 · XR11 만, XR31 에 주입 쌍둥이 | XR3 · XR4 의 하한 2.0 초가 두 변이를 OS 무관하게 잡는다 — §7.2 표에 OS 를 적음. XR31 쌍둥이는 XR3 과 겹쳐 뺌. XR35 · XR37 Rust 에 「끝나 가는 멤버」 OS 무관 쌍둥이를 두어 Rust 의 not-waited 변이도 OS 무관하게 잡힘 | 442 · 443 고침 |
| unknown: M8~M10 은 저장소 밖 측정이라 읽기만으로 확인 못 함 | unknown | 「레포 밖 scratchpad 스크립트」 | 스크립트 둘의 전문과 실행 명령 · 출력을 §3.2.1 에 실음(저장소 밖 경로 없음). 3판에서 그 스크립트로 다시 쟀다: M8 같은 답, M9 최대 0.9 ms(1 분 부하 6.6), M10 44 passed · 대조 실패 | — |

### 3라운드

검증 기록은 PR #335 에 남은 `verify-round: 2a0a6ffc9c38e79c4b946d786e1f8e25ef4a5549 stage=P1 verifiers=2 high=0 medium=2 low=4 unknown=1` 이다. 모든 지적을 받아들였고 받아들이지 않은 지적은 없다. 표의 마지막 행인 결정 접기는 지적에서 나온 것이 아니고 in 파일 §4 를 따른 것이다.

| 지적 | 등급 | 3판 | 4판 | 결정 |
|---|---|---|---|---|
| A1 변이 `first-claim-ignores-stop` · `rs-first-claim-ignores-stop` 은 XR24 로 빨개질 수 없다 — 흩기 대기가 고리 앞이고 고리 머리가 `stopping` 을 다시 본다(`remote_worker.py:3149`, `worker.rs:1214`). 대기 결과를 버려도 claim 0 으로 끝나 mutcheck 에서 살아남는다 | MED | 변이 둘(대기 결과를 버림) · XR24 는 「claim 0회」만 | 사실 F39 로 적음. 변이를 `first-claim-wait-not-interruptible` · `rs-first-claim-wait-not-interruptible`(대기를 `time.sleep` / `std::thread::sleep` 로 — 정지로 끊기지 않음)로 바꾸고, XR24 에 「정지를 켠 뒤 0.5 초 안에 돌아온다」를 더함(대기 0.95 초 이상: Python `rand_fn` 0.999, Rust 는 `w.rand` 시드를 골라 `rand01()` ≥ 0.95, F37). §4.4 에 「대기는 정지로 끊겨야 한다」 한 줄. `if delay > 0` 가드를 지우는 변이는 두지 않음 — XR22 의 `stopping.wait` 0회 · `reach` 관찰이 lane1 변이와 같은 꼴로 잡는다(§7.2) | 443 고침 |
| B1 결정 446 · R2 · §3.3 의 「죽은 세션 하나에 최대 128 초」는 등록 지연의 상한이 아니다 — 판정 고리는 죽은 세션마다, 그 안에서 잡마다 돌고(`remote_worker.py:2105-2119`, `session.rs:576-598`), 확인되지 않은 D 는 지워지지 않아(`_settle_reported` `:2146-2158`) 다음 시작에서 다시 판정되므로 크래시 재시작 고리에서 쌓인다. 「J ≤ 레인 수」도 지금 설정이다 | MED | 잡마다 제 2 초, 「한 죽은 세션에 최대 128 초 · 기존 grace 길보다 작다」, 묶지 않음 | 총합을 정확히 적음(F38): 시작마다 `2 초 × N`, N = 이 시작이 잠그는 모든 「모름」 D(7 일까지 남음, `sweep_sessions`)의 그룹이 남는 잡 수의 합, J_D 는 죽은 워커의 레인 수(≤ 64 — `config.py:2107-2108` 은 어느 워커에나 걸린 검사라 「지금 설정」 문제는 없지만 레인 수만으로 묶이지도 않음) + 그룹을 확인 못 한 표식 잡(세션당 상한 없음, `_group_unconfirmed`). 상한이 없어 받아들이지 않고 설계로 묶음: 등록 전 판정 한 번에 몫 하나 2 초(`_GoneBudget` / `GoneBudget`, §4.11). 「기존 grace 길보다 작다」는 근거도 틀렸다(grace 길의 그룹은 그 시작에서 사라지지만 2 초를 다 쓰는 그룹은 남는다, F35). 새 행 XR38, 변이 `orphan-gone-budget-per-job` · `rs-orphan-gone-budget-per-job`. 3판의 버린 안 ① 「기한 하나」는 여전히 버림(grace 길이 몫을 먹음), ② 「한꺼번에 기다림」도 버림(큰 고침) — 「쓴 시간만 세는 몫」은 둘과 다른 안 | 446 다시 정함, 429 · 430 · 442 · 443 · 445 고침 |
| A2 PR2 의 cargo 래퍼 기대 수가 없다(PR1 은 있음). XR22 만 해도 Rust 시험이 둘 | LOW | §5 PR2 행 · §4.9 에 「래퍼」만 | `ran(request, "worker::tests::xr", 6)` — XR22 둘 · XR33 하나 · XR24 하나 · XR25 둘(`paused` · 드레인), 모두 OS 무관(§4.9, §5, §6 10). PR1 래퍼는 XR38 로 `7 + (6 if sys.platform == "darwin" else 0)` | 442 고침 |
| B2 「2 초를 다 쓰는 것은 그룹이 남는 잡뿐」은 `_gone_within` 이 이미 ESRCH 면 바로 돌아온다는 전제인데 잠그는 행이 없다 | LOW | 전제만 | §4.2 에 「첫 검사는 잠들기 앞, `seconds` 0 이면 한 번만 봄」. XR8 · XR9 에 「판정 시작 1.0 초 안」 상한. 변이 `gone-within-sleeps-first` · `rs-gone-within-sleeps-first`(첫 검사 전에 다 잠 → 늘 2 초) | 430 · 443 고침 |
| B3 M9 는 「산 고아가 끝난 뒤 launchd 가 거두는 시간」이고 §4.10 · XR13 · R10 이 기대는 것은 「부모가 죽어 launchd 로 넘어간, 이미 좀비인 멤버를 거두는 시간」 | LOW | M9 를 근거로 듦 | 그 꼴로 다시 잼: M11(`zreap.py`, §3.2.1) — Z(좀비 멤버를 쥔 리더만 SIGKILL) 최대 0.7 ms, K(산 멤버와 그룹 SIGKILL) 최대 0.7 ms, 각 300 회, 1 분 부하 평균 3.93. 공용 기계에 부하를 일부러 걸지 않음. §4.1 · §4.10 · F15 · R10 · 결정 429 의 근거를 M11 로, M9 는 「산 고아의 꼴」로 낮춤 | 429 고침 |
| (참고) XR22 Rust 의 `reached` 는 워커 하나가 공유(`worker.rs:669`) · 「끝나 가는 멤버」 쌍둥이는 init 이 없는 Linux 컨테이너에서 좀비가 남는다 | 참고 | 없음 | XR22 Rust 는 `w.lane_loop(1)` 직접 호출(기존 `worker.rs:3742` 처럼)로 준비(F37, XR22). XR35 · XR37 Rust 쌍둥이에 컨테이너 주석만(§4.9) | 442 고침 |
| unknown: M8~M10 출력과 doc-lock 시험은 읽기만 함 | unknown | — | 고칠 것 없음. M11 도 같은 꼴(스크립트 전문 · 명령 · 출력, §3.2.1)로 실어 누구든 다시 돌릴 수 있다 | — |
| 결정 접기(in 파일 §4, 지적 아님) | — | §11 「추천(위임 · 사후 보고)」, 레인은 결정 페이지 | §11 의 모든 행 「확정(위임 · 사후 보고, 2026-12-02)」, 결정 페이지 없음(§1.1 · §6 2 · §11 머리 줄). 답이 추천과 다른 행 없음, ⛔ 없음 | 모든 행 |

### 마지막 라운드

검증 기록은 PR #335 에 남은 `verify-round: ea8ac8c78c134ac5c575af79b2777988220487ed stage=P1 verifiers=2 high=0 medium=0 low=6 unknown=1` 이다. HIGH · MED 가 없어 명세는 4판 내용으로 머지하고, 아래 LOW 여섯은 명세를 다시 고치지 않고 P2 로 넘긴다. 구현 PR 이 각 행을 처리하고 그 결과를 §13 에 적는다. 4판 뒤에 이 문서에서 바뀐 것은 이 절과 §3.2.1 코드 블록의 `ruff format` 줄바꿈(rcm/ci 4645 의 format 단계)뿐이고, 스크립트의 동작은 같다.

| 지적 | 등급 | 넘기는 곳 |
|---|---|---|
| A1 XR38 을 더하면서 §4.9 · R8 · 결정 442 의 「실제 프로세스 시험」 목록에 XR38 이 빠졌다(래퍼 수 `7 +` 에는 들어 있음) | LOW | PR1: 목록을 맞추고 §13 에 적음 |
| A2 · B2 몫을 다 쓴 뒤의 한 번 보기는 창 (a) · (b) 에서 오늘의 「모름」 대신 CONFIRMED 를 낼 수 있고(안전한 쪽), 확인 안 된 D 가 7 일 남는 동안 「몫이 떨어지는」 조건은 드물지 않다(`sorted(base.iterdir())` 순서에 따라). 몫을 다 쓴 뒤의 한 번 보기와 재확인이 새 2 초를 받는 것을 잠그는 행이 없다 | LOW | PR1: §4.11 의 「오늘의 판정 · 드물다」 문구를 고치고, 몫 0 에서 한 번 보는 것과 재확인의 새 몫을 잠그는 시험을 XR38 옆에 더함(필요하면 그룹이 남는 잡을 먼저 판정) |
| A3 결정 446 의 「judge_orphan 서명 그대로」는 Rust 만 정확하다 — Python 은 선택 매개변수 `budget` 이 하나 는다(부르는 쪽은 그대로) | LOW | PR1: 문구를 §13 에서 바로잡음. 기본값은 `budget if budget is not None else _GoneBudget(2)` |
| A4 XR25 행에 Rust 시험 수가 없다 — PR2 래퍼 수 6 은 `paused` · 드레인 둘을 전제로 한다 | LOW | PR2: XR25 Rust 시험 둘을 쓰고 래퍼 수와 맞춤 |
| B1 레인(결정 440)을 상시 위임으로 확정했다 — 스킬 글은 레인을 결정 페이지의 오너 답으로 적는다 | LOW | 완료 보고서의 결정 절에 따로 적음 |

## 13. 구현하며 바뀐 것 (Changed while implementing)

### PR2 (#338, `fix/worker-spread-first-claims-across-lanes`)

PR2 가 명세와 다르게 한 것이다. 마지막 계획 라운드가 PR2 에 넘긴 A4(XR25 Rust 시험 수)는 `paused` · 드레인 두 시험으로 래퍼 수 6 과 맞췄다.

| 무엇 | 명세 | PR2 | 이유 |
|---|---|---|---|
| XR26 의 변이 `rs-claim-backoff-no-jitter` | 「그대로 둔다」 | `scripts/mutcheck.py` 에 그 이름의 변이가 없다(4f18f79 전부터, `worker.rs` 의 표식만 있음). PR2 는 더하지 않았다 | 명세가 「그대로」 라 범위 밖. 후속으로 남김 |
| Rust `lane_loop` 의 난수 | 레인 1 은 대기 0 | 레인 1 도 `rand01()` 을 한 번 뽑고 대기는 0(Python 은 레인 1 에서 뽑지 않음) | 동작 영향 없음 |
| 48 레인 e2e 의 `/api/status` 폴러(XR19 · XR20 · XR28) | 「모든 답이 200」 | 시한 초과 · 연결 오류는 「답 없음」 으로 따로 세어 출력만 하고, 받은 답은 503 을 포함해 모두 답으로 본다(모두 200 이어야 함). 감시한 초마다 최소 1 개의 답을 받아야 한다 | P3 1라운드 LOW(A3 = B2): 부하에서 느린 읽기 하나가 503 이 아닌 이유로 시험을 실패시켰다 |
| Rust `xr25` 드레인 시험 | — | 드레인 갈래에 `#[cfg(test)]` 도달점 `reach("drain_wait")` 하나를 더하고, 시험은 1.5 초 고정 sleep 대신 그 도달을 본 뒤 claim 을 센다. 제품 빌드에서 `reach` 는 빈 함수다 | P3 1라운드 LOW(B1): 고정 sleep 은 부하에서 거짓 초록이 났다 |
| §7.2 변이(PR2 몫 6) | 6 | 8 — `first-claim-wait-ends-the-drain`(레인이 첫 대기 앞에서 idle 로 들어감) · `rs-first-claim-wait-ends-the-drain`(`drain.rs` 의 판정이 아직 드레인을 보지 않은 레인을 idle 로 셈)을 더하고, 두 구현의 XR25 드레인 시험이 첫 claim 대기 중 「레인은 idle 이 아니고 드레인은 끝나지 않음」을 단언한다 | P5 경계 검토 1라운드 GAP E1(낮음): 코드는 맞게 막지만 잠그는 단언이 없었다 |

### PR1 (#337, `fix/worker-orphan-check-confirms-ended-group`)

PR1 이 명세와 다르게 한 것이다. 마지막 계획 라운드(§12 「마지막 라운드」)가 PR1 에 넘긴 A1 · A2 · A3 은 여기서 처리했다.

| 무엇 | 명세 | PR1 | 이유 |
|---|---|---|---|
| 브랜치 이름(§5) | `fix/worker-orphan-check-confirms-a-group-that-just-ended` | `fix/worker-orphan-check-confirms-ended-group` | 이름 규칙은 2~7 낱말이다(`tools/guard_naming.py`) |
| XR38 의 분류(A1) | §4.9 · R8 · 결정 442 의 「실제 프로세스 시험」 목록에 없다 | OS 무관 실제 프로세스 시험으로 다룬다(리더가 끝난 진짜 `sleep` 그룹) | 마지막 라운드 A1 |
| cargo 래퍼 기대 수(§4.9 · 결정 442) | `7 + (6 if darwin)` | `9 + (6 if darwin)` | 마지막 라운드 A2 · B2 가 요구한 xr38 둘째 · 셋째 시험(몫을 다 쓴 뒤 한 번 보기, 재확인의 새 2 초)이 OS 무관으로 둘 더해졌다 |
| §4.11 「몫이 떨어진 뒤는 오늘과 같은 판정 · 드물다」(A2) | 오늘과 같은 판정 | 창 (a) · (b) 는 몫 0 에서도 한 번 보므로 이미 사라진 그룹은 확인됨이 된다(안전한 쪽). `test_xr38_a_spent_budget_…` · `xr38_a_spent_budget_…` 로 잠근다. 확인 안 된 D 가 7 일 남는 동안 몫이 떨어지는 조건은 드물지 않다. 그룹이 남는 잡을 먼저 판정하는 순서 바꾸기는 하지 않았다(명세에 없음) | 마지막 라운드 A2 · B2 |
| 결정 446 「judge_orphan 서명 그대로」(A3) | 서명 그대로 | Python 은 선택 매개변수 `budget` 하나가 는다(기본 `budget if budget is not None else _GoneBudget(2)`, 부르는 쪽은 그대로). Rust `judge_orphan` 은 그대로이고 `judge_orphan_with` 가 매개변수를 받는다 | 마지막 라운드 A3. §4.11 의 코드 꼴과 맞다 |
| Rust `send_group` 의 범위 | 어느 신호가 지나는지 정하지 않음 | SIGTERM 만 `send_group` 으로 보내고 grace 뒤 SIGKILL 은 `libc::killpg` 그대로. `judge_orphan` 과 `SessionDir::prepare` 는 같은 이름의 도우미 `killpg_send` 를 쓴다 | 기존 변이 `rs-orphan-term-ignoring-group-left` 의 닻을 지킨다(F31) |
| 기존 RL31 (b) 시험의 XR36 태그 | 태그 주석 | 붙이지 않았다. 새 `test_xr36_…` · `xr36_…` 가 맡는다 | `tests/test_worker_session_m5tb.py` 는 PR1 범위 밖이고 cargo 시험은 추적되지 않는다(F27) |
| CHANGELOG 의 2 초 문구 | — | 「이 고침이 더하는 기다림은 시작마다 최대 2 초」로 적었다. 신원이 확인된 산 그룹의 SIGTERM → `grace_seconds` 정지는 지금처럼 따로 시간이 든다 | P3 1라운드 LOW(A) |
| XR8 · XR9 · XR38 시험의 시간 상한 | XR8 「판정 시작 1.0 초 안」, XR38 「2.0 초 이상 4.0 초 미만」 | 시계는 준비(프로세스 띄우기 · `ps` · 잡 폴더, 창 (a) 주입의 리더 kill · wait) 뒤, 판정 호출 바로 앞에서 켠다. XR8 · XR9 는 신원 읽기가 끝난 때부터 2.0 초 미만(Python 은 잠듦 0 회 단언 그대로), 몫을 다 쓴 XR38 은 판정 호출마다 2.0 초 미만, 세 세션 XR38 은 2.0 초 이상 6.0 초 미만(잡마다 몫이면 6 초 이상; Python 은 `_gone_within` 이 잠든 합 2.1 초 미만도 단언). 하한은 그대로 | P5 경계 검토 1라운드 GAP E1(낮음): 준비 구간이 창에 들어 부하에서 규칙이 맞아도 빨강이 났다(준비에 1 초를 넣으면 옛 시험 6 개 빨강, 새 시험 초록) |

시험 정직성 고침(P3 1라운드 LOW(B)): Rust `mark_after` · 실제 좀비 `Reaper` · xr12 감시자와 Python `Reaper.reap` · XR12 감시자가 표식을 쓰거나 거두기 **전에** 시각을 잡는다. 옛 순서는 그 사이에 판정이 끝나면 거짓 빨강이 났다(1 초 sleep 을 넣어 확인).
