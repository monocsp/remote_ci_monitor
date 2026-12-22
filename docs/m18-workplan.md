# M18 작업 명세: 의존하는 파일이 안 바뀐 `rcm/ci` 전체 실행은 스크립트 시험을 건너뛴다

> 이 문서는 M18 의 작업 명세 1판이다. 명세 검증을 받기 전의 판이다.
>
> 출처는 in 파일 `.verify/handoff/docs-m18-ci-skips-script-tests-workplan/P1-1-in.md` 와 같은 폴더의 재료 파일 `P1-1-material.md` 다. 그 폴더는 git 이 무시하므로 레포에 들어가지 않는다.
>
> 오너의 말을 옮긴다. 글자 그대로 옮겼고 오타도 고치지 않았다. 「」 안은 오너의 말이고 «» 안은 메인 세션의 말이다.
>
> - 2026-12-22: 「계속 진행해 그리고 웹검색해서 어떨게하면 빠를지도 알아보고 테스트가 점점 늘어나는데 그거 어떻게히먄 좋을지도 생각해보자」
> - 2026-12-22, 가장 느린 시험을 모은 첫 표를 본 뒤: 「느린 워커 e2e 시험 줄이는 거 진행해」
> - 2026-12-23: 「워커 8로 올리고 브랜치는 버려, 스크립트 시험 명세도 진행해」 이 말은 메인 세션의 보고와 제안에 한 답이다. 메인 세션은 기다리는 시간을 줄여서 아낀 것이 3% 였다고 보고하고 세 가지를 제안했다. pytest 워커를 여덟으로 올리는 일, 그 브랜치를 버리는 일, 그리고 «`rcm-ci` 스크립트 시험을 관련 파일이 바뀔 때만 돌리기 — 전체 시험 시간의 약 5분의 1입니다. `tools/ci_plan.py` 의 판정 규칙을 바꾸는 일이라 명세가 필요합니다» 였다.
>
> 오너가 늘 지키라고 한 규칙도 이 명세에 걸린다. CI 는 빌드 머신에서만 돌린다. CI 는 최소로 돌린다. PR 이 자기를 판정할 수 있어서는 안 된다. 모르는 것이 있으면 전부 돌린다. 공개 레포에는 기기, 호스트, 하류 프로젝트의 이름과 잡 번호를 쓰지 않는다. 피할 수 없을 때가 아니면 사람이 할 단계를 새로 만들지 않는다. 설치된 스크립트를 오너가 다시 설치하는 일은 이미 있고 받아들인 단계다.
>
> 결정 번호는 773 부터 786 까지다. `docs/m16-workplan.md` 의 §11 은 772 에서 끝나고 `docs/` 와 `PLAN.md` 에서 773~779 를 `git grep` 하면 0건이다. 시나리오 접두어는 `SK` 다. 기준 커밋에서 `tools/scenario_trace.py --prefix-usage SK` 를 돌리자 `no test uses it — free` 라고 답했다.
>
> 기준 커밋은 `0bcc87dd8d7b57cd6fb79b37d23d718e868949ae` 다. 재료를 모은 plan-lead 의 로컬 `origin/dev` 와 같고 plan-lead 는 따로 fetch 하지 않았다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. 기준 커밋 뒤인 2026-12-23 에 PR #400(pytest 워커 8개)이 `dev` 에 머지됐다. 메인 세션이 알린 사실이다(§11.1 의 E1).

본문과 표는 아래 말을 여기서 정한 뜻으로 쓴다.

- **[빌드 머신]** = `rcm/ci` 를 돌리는 오너의 빌드 머신. `scripts/ci/rcm-ci.sh` 의 설치본이 여기에 있다.
- **[오너 기기]** = 오너의 다른 기기. 그 기기의 Linux 워커가 `rcm-ci` 를 돌리면 설치본이 거기에도 있다(§2).
- **계획** = 스크립트가 실행마다 정하는 범위. `reuse` 는 파일이 같을 때, `docs` 는 문서만 바뀌었을 때의 짧은 검사이고 `full` 은 모든 단계다.
- **계획 도구** = `tools/ci_plan.py`.
- **스크립트 시험** = 진짜 `scripts/ci/rcm-ci.sh` 를 임시 저장소에서 돌려 보는 시험. 이 명세에서는 등록한 파일 넷의 시험을 가리킨다(§4.1).
- **등록** = 시험 파일의 맨 위에 표식 `pytest.mark.script_tests` 를 다는 일.
- **걸림 경로** = `SCRIPT_TEST_PATHS` 에 적힌 줄. 바뀐 파일이 그 가운데 하나에 맞으면 스크립트 시험이 돈다. 표에서는 「걸림」으로 줄여 적는다.
- **손잡이** = 동작을 바꾸는 환경 변수. `RCM_SKIP_SCRIPT_TESTS` 는 스크립트가 pytest 에 주고 `RCM_CI_SCRIPT_TESTS` 는 사람이 스크립트에 준다.
- **꼬리** = 성공 상태 글에서 `rcm job <N> passed` 뒤에 붙는 말.
- **시계** = 7일 제한을 세는 기준 시각. 모든 단계를 마지막으로 돌린 때다.
- **틀** = `tests/test_rcm_ci_script.py` 의 시험 장치 `ci.run()`. 틀이 쓰는 가짜 도구는 「대역」이라고 부른다.
- **판** = 표에서 「`full` 판」처럼 쓰면 스크립트의 한 번 실행이다. 본문에서는 「실행」이라고 쓴다. 「1판」의 판은 이 문서의 판이다.
- **P2~P6** = 개발 순서의 단계. P2 는 구현, P3 는 검토, P4 는 실행 검증, P5 는 엣지 감사, P6 는 틈 고치기다(§6 의 #3 · #4).

## 0. 한 줄

M18 은 `rcm/ci` 의 `full` 실행이 스크립트 시험을 건너뛸 수 있게 한다. 대상은 계획의 까닭이 「가장 가까운 초록 조상 뒤로 코드가 바뀌었다」인 `full` 실행이다. 그런 실행에서 [빌드 머신]에 설치된 `scripts/ci/rcm-ci.sh` 가 `origin/dev` 와의 merge base 뒤로 바뀐 파일을 본다. 바뀐 파일 가운데 새 목록 `SCRIPT_TEST_PATHS` 에 맞는 것이 하나도 없으면 스크립트가 `RCM_SKIP_SCRIPT_TESTS=1` 을 정하고 `tests/conftest.py` 가 등록한 스크립트 시험을 건너뛴다. 목록에 드는 것은 CI 스크립트 폴더, 계획 도구, `tests/conftest.py`, `pyproject.toml`, 등록한 시험 파일 넷이다. 기준 커밋에서 등록한 시험은 570개다. 그 가운데 555개를 건너뛰고 체크아웃의 다른 곳을 읽는 15개는 늘 돈다.

- 규칙은 2026-12-15 의 Rust 건너뛰기(#381)와 같다. 모르는 것이 하나라도 있으면 스크립트 시험을 돌린다. `-f plan=full` 이면 돌린다. 건너뛴 실행은 모든 단계를 마지막으로 돌린 시각을 물려받는다. 그래서 7일 안에 모든 단계가 다시 돈다.
- 값어치는 `dev` 에 머지된 최근 PR 60개로 쟀다. 코드가 든 PR 43개 가운데 27개(63%)가 스크립트 시험을 건너뛰었을 것이다. 건너뛴 실행 한 번이 아끼는 시간은 많아야 시험 시간의 약 5분의 1이다. 시험 시간의 합 약 7,800초 가운데 1,428초 이하이고 벽시계 시간으로는 재지 않았다.
- 오너가 할 일은 하나다. 머지 뒤에 스크립트를 다시 설치한다. 이미 있는 단계다(`CONTRIBUTING.md:136-145`).

얼린 계약 가운데 바뀌는 것은 `rcm/ci` 성공 상태 글의 문법 하나다. 새 꼴 둘이 더해지고 옛 꼴은 모두 그대로 읽힌다(§4.7). 계획 도구의 출력 네 줄, 스크립트의 종료 코드, DB 버전, 와이어, CLI, 설정 키, 프리셋은 건드리지 않는다. 새로 생기는 것은 환경 손잡이 둘과 pytest 표식 둘이다.

이 명세는 시험 묶음을 나누지 않고 순서도 바꾸지 않는다. 오너의 앞의 두 요청은 다른 브랜치의 일이다.

## 1. 출처와 오너 결정

요청마다 이 명세가 정한 것을 나란히 둔다.

| # | 요청이 말하는 것 | 이 명세가 정한 것 |
|---|---|---|
| W1 | 「스크립트 시험 명세도 진행해」. 이 말이 답한 제안은 «`rcm-ci` 스크립트 시험을 관련 파일이 바뀔 때만 돌리기 — 전체 시험 시간의 약 5분의 1» 이다 | 등록한 스크립트 시험은 의존하는 파일이 하나도 안 바뀐 `full` 실행에서 건너뛴다(결정 773~775) |
| W2 | «`tools/ci_plan.py` 의 판정 규칙을 바꾸는 일이라»(메인 세션의 말, in 파일에 인용돼 있다) | 계획 도구의 판정과 출력 네 줄은 바뀌지 않는다. 도구는 새 성공 꼬리 둘을 읽게 될 뿐이다(결정 777 · 780). 판정은 Rust 때처럼 설치된 스크립트가 한다 |
| W3 | 「테스트가 점점 늘어나는데 그거 어떻게히먄 좋을지도 생각해보자」 | 새 스크립트 시험은 그 파일이 등록돼 있을 때만 건너뛸 수 있다. 등록한 시험이 목록 밖의 것에 의존하면 가드가 그 시험을 빨갛게 만든다(결정 778 · 779) |

이 명세의 결정 가운데 오너가 글자로 확정한 것은 아직 없다. 오너가 보고 답해야 하는 줄은 §11 에서 ⛔ 로 적었고 질문은 §11.1 의 Q1~Q3 이다.

이미 확정되어 이 명세를 묶는 결정은 아래와 같다. 인용은 적힌 그대로다.

- Rust 건너뛰기. 오너가 2026-12-15 에 「CI 가 너무 많다」고 한 결정이다(`scripts/ci/rcm-ci.sh:21`). 「모르면 돈다」는 `scripts/ci/rcm-ci.sh:215` 에 있고 `CONTRIBUTING.md:65` 는 「(decided on 2026-12-15)」라고 적었다. 이 명세는 그 규칙을 두 번째로 적용한다. Rust 건너뛰기를 정한 명세와 결정 번호는 재료에 없음.
- 「이미 검사한 파일은 다시 검사하지 않는다(2026-12-03 오너 결정)」(`scripts/ci/rcm-ci.sh:7`).
- 변이 검사 `mutcheck` 는 바뀐 파일에만 돈다(2026-12-10, `scripts/ci/rcm-ci.sh:13`).
- 「PR 이 고친 도구로 자기를 판정하지 못하게」(`tools/ci_plan.py:53-54`, `scripts/ci/rcm-ci.sh:334`).
- 「fail-open 금지」(`PLAN.md:561-573`).
- 머리 인용에 옮긴 오너의 상시 규칙.
- pytest 워커 8개는 PR #400 의 일이고 이 명세에 들지 않는다. #400 은 2026-12-23 에 `dev` 에 머지됐다(E1).

이 명세가 하지 않는 일은 아래와 같다.

- 커밋이 어떤 계획(`reuse` · `docs` · `full`)을 받는지는 바꾸지 않는다. `docs` 계획의 pytest 목록(`scripts/ci/rcm-ci.sh:425-433`)도 그대로다. `tools/ci_plan.py` 에 다섯째 출력 줄을 더하지 않는다.
- 다음 시험은 건너뛰지 않는다. `tests/test_docs_rcm_ci_linux_m16.py` 는 문서 시험이라 모든 계획에서 돈다. `tests/test_e2e_rcm_ci_pools_m16.py` 는 `src/` 로 진짜 서버를 띄운다. `tests/test_ci_plan.py`, `tests/test_ci_plan_anonymous_m16.py`, `tests/test_linux_checks_job.py`, `tests/test_ci_relay_linux_m16.py`, `tests/test_doc_readers_guard.py` 는 저마다 `src/` 나 목록 밖의 도우미를 들여오거나 문서를 읽는다. 이 파일들의 소요 시간은 재지 않았고 이 명세의 범위 밖이다.
- 시험을 다른 파일로 옮기지 않고 노드 이름을 바꾸지 않으며 기존 mutcheck 항목을 고치지 않는다.
- 프리셋을 바꾸지 않고 프리셋 입력도 새로 두지 않는다. DB, 와이어, CLI, 웹, 종료 코드도 바꾸지 않는다.
- 시험 묶음을 나누거나 순서를 바꾸지 않는다. 오너의 앞의 두 요청은 다른 브랜치의 일이다.

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 명세, PR 하나) | `scripts/ci/rcm-ci.sh`(목록, 판정, 손잡이, 꼬리, mutcheck 의 환경), `tools/ci_plan.py`(새 꼬리 둘), `tests/conftest.py`(표식 둘, 건너뛰기, 요약 줄, 실행 중 가드), 등록한 시험 파일 넷(모듈 표식, 예외 15개, 틀의 기본값), 늘 도는 새 시험 파일, 문서(`CONTRIBUTING.md` 「What `rcm/ci` runs」, `AGENTS.md:71-75`, CHANGELOG) |
| 오너 | 머지 뒤에 [빌드 머신]의 `scripts/ci/rcm-ci.sh` 를 `CONTRIBUTING.md:136-142` 의 명령으로 다시 설치한다. [오너 기기]의 Linux 워커가 `rcm-ci` 를 돌리면 그 기기에서도 한다(`CONTRIBUTING.md` 「rcm-ci on a Linux worker」). 그 밖에는 없다. 프리셋도 설정도 바꾸지 않는다 |
| [하류 프로젝트] | 없다 |
| 메인 세션 | 재설치 뒤 [빌드 머신]에서 스크립트 시험을 건너뛴 첫 잡의 로그를 읽기 전용으로 읽는다(§6 #7) |

## 3. 실측과 코드 제약

M1 과 M2 는 메인 세션이 재어 in 파일로 넘긴 값이고 M3~M6 은 plan-lead 가 기준 커밋에서 쟀다. 측정에 쓴 도구 넷(`p1-hitrate.py`, `p1-mutpaths.py`, `p1-lengths.py`, `p1-names.sh`)은 git 이 무시하는 인계 폴더에 있고 레포에 넣지 않는다. 재지 않은 값은 `—` 로 두고 무엇이 그 값을 재는지 적었다. 본문은 「F4」, 「M4」처럼 번호로 가리킨다.

### 3.1 실측

**M1. 필수 검사의 시간.** in 파일에 있는 메인 세션의 측정이다. [빌드 머신]에서 `full` 계획은 약 24.5분이 걸렸고 그 가운데 pytest 가 약 23.7분이었다. xdist 워커는 여섯이었고 잡 하나의 로그에서 읽은 값이다. 워커 여덟은 PR #400 의 일이다. 한가한 기기에서 파일 하나를 뺀 전체 시험이 1,121초에서 944초로 줄었다. 그래서 이 명세가 아끼는 시간은 워커 여덟인 시험 묶음에 견주어 잰다.

**M2. 파일별 시험 시간.** in 파일의 값이다. 전체 시험을 로컬에서 한 번 돌려 0.5초 이상 걸린 시간을 모두 기록했다. 메인 세션의 워크트리에서 돌렸고 CI 가 아니다. 파일 하나를 뺐고 Rust 빌드 시험과 golden 시험 몇 개가 그 환경에서 실패했다. 합은 약 7,800초다.

| 파일 | 시간 | 행 수 |
|---|---|---|
| `tests/test_rcm_ci_script.py` | 1,083초 | 410 |
| `tests/test_rcm_ci_linux_m16.py` | 210초 | 108 |
| `tests/test_docs_rcm_ci_linux_m16.py` | 166초 | 120 |
| `tests/test_rcm_ci_anonymous_m16.py` | 135초 | 42 |

워커 e2e 와 Rust 워커 시험이 약 3,500초이고 브라우저 시험이 약 600초다. 이 명세가 건너뛸 수 있는 시간은 많아야 1,083 + 210 + 135 = **1,428초**다. 문서 시험은 남기 때문이다. 여기서 늘 도는 15개의 시간을 빼야 하는데 그 값은 `—` 다. §4.1 의 15개 노드에 `pytest --durations=0` 을 돌리면 잴 수 있다. plan-lead 는 재지 않았다. stage-lead 의 6번 규칙이 바뀌지 않은 시험을 돌리지 못하게 한다.

**M3. 기준 커밋에서 수집되는 시험 수.** plan-lead 가 `./.venv/bin/pytest --collect-only -q <file>` 로 셌다.

| 파일 | 수집 수 | 등록 |
|---|---|---|
| `tests/test_rcm_ci_script.py` | 408 | 등록한다 |
| `tests/test_rcm_ci_linux_m16.py` | 123 | 등록한다 |
| `tests/test_rcm_ci_anonymous_m16.py` | 37 | 등록한다 |
| `tests/test_rcm_ci_template.py` | 2 | 등록한다 |
| `tests/test_docs_rcm_ci_linux_m16.py` | 192 | 등록하지 않는다 |
| `tests/test_e2e_rcm_ci_pools_m16.py` | 22 | 등록하지 않는다 |

등록한 시험은 570개다. 예외 15개는 §4.1 의 이름을 `-k` 로 골라 셌고 `test_rcm_ci_script.py` 에 14개, `test_rcm_ci_linux_m16.py` 에 1개다. 기준 커밋에서 건너뛸 수 있는 시험은 **555개**다.

**M4. 건너뛰는 비율.** 만들지 말지를 정하는 숫자이고 plan-lead 가 쟀다. 방법은 이렇다. `git rev-list --first-parent --merges --max-count=60 0bcc87dd…` 로 머지 60개를 고른다. 머지 M 마다 `git diff-tree -r --no-renames --name-only -z M^1 M` 으로 파일 목록을 얻는다. 파일이 모두 `tools/ci_plan.is_document` 의 경로 규칙으로 문서인 PR 은 `docs` 계획으로 세고 나머지는 `full` 로 센다. 걸림 집합의 패턴 가운데 하나에 파일이 하나라도 `fnmatch` 로 맞으면 그 집합이 걸린 것으로 본다. 범위는 가장 오래된 `2dc5a6b1`(#316)부터 가장 새 `0bcc87dd`(#399)까지 머지 60개다.

| | 개수 |
|---|---|
| 머지된 PR | 60 |
| 문서만 바뀜(이미 짧은 `docs` 계획) | 17 |
| 코드가 듦(`full` 실행) | 43 |
| T1: 추천하는 걸림 경로(§4.2). 스크립트 시험을 건너뛰었을 것 | **43개 중 27개(63%)** |
| T2: T1 에 예외 15개가 읽는 것(`src`, `rust`, `tests/*.py`, `tests/doc_readers.txt`)을 더함 | 43개 중 1개(2%) |
| T3: T1 에 더해 문서 시험과 pools e2e 도 건너뛸 수 있게 함(`src`, `examples/preset/*`, `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`, `CHANGELOG.md`, 그 도우미) | 43개 중 4개(9%) |
| 오늘의 `RUST_PATHS`(견줄 값). Rust 를 건너뛰었을 것 | 43개 중 11개(26%) |
| T1 과 Rust 를 둘 다 건너뜀 | 43개 중 5개 |

한계는 셋이다. 첫째로 이 diff 는 머지 때 dev 의 첫 부모와 견준 PR 전체다. PR 의 push 하나하나는 따로 도는 실행이고 그 실행이 merge base 와 견주는 diff 는 대개 PR 전체 diff 의 부분집합이다. 그래서 실행 단위의 비율은 건너뛸 수 있는 PR 에서는 적어도 이 PR 단위 비율만큼이고 다른 PR 에서는 더 높을 수 있다. 둘째로 실행마다 계획의 까닭이 「코드가 바뀌었다」(`CODE_CHANGED`)였는지, dev 끝에 7일 시계가 있었는지는 git 에 없다. 그 값은 `—` 다. 메인 세션이 잡 로그의 `== plan full · ` 줄을 읽기 전용으로 읽으면 알 수 있다. 셋째로 `is_document` 는 경로 규칙만 썼다. 모드 규칙과 짝지은 문서 시험 규칙은 넣지 않았다.

T1 은 in 파일이 둔 문턱(PR 넷에 하나)을 크게 넘는다. T2 와 T3 은 기능을 쓸모없게 만든다. 둘은 결정 773 이 버린 안이다.

**M5. 상태 글의 길이와 139자 자르기.** plan-lead 가 `p1-lengths.py` 로 쟀고 잡 번호는 다섯 자리로 두었다.

| 꼴 | 꼬리 | 전체 | ` · reran 1 flaky: <name>` 에 남는 길이 |
|---|---|---|---|
| Rust 만(오늘) `… · rust skipped: no rust change · rust last <T>` | 64 | 84 | 55(이름에 37) |
| 스크립트 시험, Rust 와 같은 문법 `… · script tests skipped: no script change · script tests last <T>` | 82 | 102 | 37(이름에 19) |
| 둘 다, 그 문법의 꼬리 둘 | 146 | 166 | −27: 들어가지 않는다 |
| **스크립트 시험(제안)** `… · script tests skipped · last <T>` | 51 | 71 | 68(이름에 50) |
| **둘 다(제안)** `… · rust, script tests skipped · last <T>` | 57 | 77 | 62(이름에 44) |

바이트로 세면 ` · ` 하나가 UTF-8 에서 4바이트다. 제안한 「둘 다」 꼴은 시각이 79번째 바이트에서 끝난다. 그래서 bash 가 글자로 세든 바이트로 세든 시각은 잘리지 않는다(`${2:0:139}`, `scripts/ci/rcm-ci.sh:274`). [빌드 머신]에서 잡이 쓰는 로캘은 `—` 다. 이 설계에는 그 값이 필요 없다. 꼬리 둘이 139자에 들어가지 않으므로 꼬리는 하나로 합친다(결정 780).

**M6. 후보 파일에 묶인 변이.** plan-lead 가 `p1-mutpaths.py` 로 `scripts/mutcheck.MUTANTS` 를 훑었다. `test_rcm_ci_script.py` 의 시험에 묶인 변이는 4개, `test_rcm_ci_linux_m16.py` 는 42개, `test_rcm_ci_anonymous_m16.py` 는 6개이고 모두 `path="scripts/ci/rcm-ci.sh"` 다. `test_ci_plan.py` 의 5개와 `test_ci_plan_anonymous_m16.py` 의 15개는 `tools/ci_plan.py` 를 향한다. `test_e2e_rcm_ci_pools_m16.py` 의 8개는 `examples/preset/rcm-ci-linux.toml` 을 향한다. 그래서 건너뛴 실행에서는 `--changed-since` 가 등록한 파일의 변이를 하나도 고르지 않는다. 변이의 경로와 시험 파일이 모두 걸림 경로이기 때문이다(`scripts/mutcheck.py:33920-33929`, `:33963-33984`). `mutcheck=on` 이나 `mutcheck=only` 에서는 손잡이를 지운 채 돈다(결정 783).

### 3.2 앞선 예인 Rust 건너뛰기

Rust 건너뛰기의 코드를 전부 읽었다. 이 소절에서 파일 이름 없이 적은 `:줄` 은 `scripts/ci/rcm-ci.sh` 의 줄이다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F1 | Rust 건너뛰기의 머리 계약은 `scripts/ci/rcm-ci.sh:21-27` 에 있다. 까닭이 「코드가 바뀌었다」인 `full` 실행에서만 판정한다. `origin/dev` 와의 merge base 로 견준다. 목록은 `RUST_PATHS` 다. 모르면 돈다. 사람이 시키면 돈다. dev 끝이 7일 안이어야 한다. `rust last` 를 물려받는다 | 새 건너뛰기는 조항을 하나씩 그대로 따른다 |
| F2 | `RCM_REQUIRE_RUST=1` 은 늘 켜져 있다(`:209`). 판정에 앞서 `unset RCM_SKIP_RUST` 를 한다(`:210-211`). 잡 환경이 준 값은 믿지 않는다 | `RCM_SKIP_SCRIPT_TESTS` 도 같은 곳에서 지운다 |
| F3 | `RUST_PATHS` 는 하나뿐인 목록이다. 주석은 「이 목록의 정본은 여기 한 곳이다 (tests/test_rcm_ci_script.py 가 레포를 읽어 모자라지 않은지 본다)」라고 적었다(`:212-236`) | `SCRIPT_TEST_PATHS` 를 그 옆에 두고 같은 규칙을 건다. 목록이 모자라지 않은지는 G1 이 본다(§4.4) |
| F4 | `FORCED`(`:286`), `CODE_CHANGED` 와 `CODE_CHANGED_RE`(`:288-289`, 값을 정하는 곳은 `:365-367`) | 그대로 다시 쓴다 |
| F5 | `DEV_CLOCK` 조각(`:515-531`)은 `$TMPDIR/plan` 에 둔 dev 의 사본에서 `ci_plan` 을 들여온다. `ci_plan.verdict(body, context=, creator=, now=, max_age_days=7)` 와 `ci_plan.TIME_FORMAT` 을 부른다. 인자가 셋일 때는 `ci_plan.public_statuses(slug)(sha)` 도 부른다 | 이 이름과 키워드 인자는 설치된 모든 스크립트와 맺은 계약이다. 새 도구는 그것을 그대로 둔다(SK11) |
| F6 | `rust_clock`(`:532-545`)은 dev 끝을 GitHub 에서 한 번 읽는다. 토큰이 있는 길은 `gh api` 로 읽고 Linux 길은 익명으로 읽는다 | 새 판정은 그 읽기를 함께 쓴다. 잡 하나가 dev 끝을 두 번 읽지 않는다(SK21) |
| F7 | `rust_untouched`(`:547-576`)는 이 순서로 거절한다. 사람이 전부 돌리라고 함, `RCM_CI_RUST=on`, `CODE_CHANGED` 가 아님, merge base 가 없음, `base == SHA`(「이 커밋은 dev 에 이미 들어 있어 견줄 기준이 없다」), `git diff-tree -r --no-renames --name-only -z base SHA` 가 실패함, 경로 하나가 맞음(`[[ $path == $pattern ]]` 이라 `*` 가 `/` 에도 맞는다), 바뀐 파일이 0개, 시계를 못 읽음 | 새 판정은 같은 거절을 같은 순서로 하고 하나를 더한다. dev 의 도구가 새 꼬리를 못 읽는 경우다(결정 781). 바뀐 파일 목록은 두 판정을 위해 한 번만 읽는다 |
| F8 | `run_mutcheck` 는 `step mutcheck env -u RCM_SKIP_RUST …` 로 돈다(`:645-646`) | `env -u RCM_SKIP_RUST -u RCM_SKIP_SCRIPT_TESTS` 가 된다(결정 783) |
| F9 | 판정은 `PLAN = full` 일 때만 돈다(`:669-677`). 로그에 `== rust skipped · <reason>` 이나 `== rust runs · <reason>` 을 찍는다 | 바로 뒤에 새 줄 `== script tests skipped · <reason>` 이나 `== script tests run · <reason>` 을 찍는다 |
| F10 | 상태와 요약의 꼬리는 `:701-717` 에 있다(`SUMMARY_SAID=" · rust skipped"`, `STATUS_SAID=" · rust skipped: no rust change · rust last $RUST_LAST"`). 주석은 「뒤에 붙는 말 … 은 그 도구가 알아보는 두 꼴뿐이다」라고 적었다(`:701-702`) | 새 꼬리를 여기에 더한다(결정 780) |
| F11 | `post()` 는 설명을 139자에서 자른다(`:274`) | M5 |
| F12 | `RCM_SKIP_RUST` 는 환경으로만 pytest 에 간다. `tests/rust_tool.py:47` 이 `SKIP_ENV = "RCM_SKIP_RUST"` 다. 비어 있지 않고 `0` 도 아닌 값이면 켜진 것이다(`tests/rust_tool.py:72-74`, `tests/test_rust_skip_knob.py` 가 잠근다). Rust 모듈은 모듈 단위 `skipif` 로 건너뛴다(`tests/rust_tool.py:13-15`, `tests/rust_tool.py:93-94`). 고르지 않는 것(deselect)이 아니라 건너뛰는 것(skip)이다 | 스크립트 시험의 손잡이도 같은 방식으로 읽고 역시 skip 으로 건너뛴다 |
| F13 | conftest 는 손잡이로 건너뛴 시험을 한 줄로 찍는다. `RUST_KNOB_MARK`(`tests/conftest.py:1270`)와 `pytest_terminal_summary_rust_knob_skips`(`tests/conftest.py:1304-1313`)가 그 일을 한다 | 새 손잡이에도 같은 꼴의 줄을 둔다 |
| F14 | 틀은 실행을 격리한다. `Checkout.env` 의 기본값은 `{"RCM_CI_MUTCHECK": "on", "RCM_CI_RUST": "on"}` 이다(`tests/test_rcm_ci_script.py:373-375`). `rust_auto` 는 `RCM_CI_RUST` 를 지운다(`tests/test_rcm_ci_script.py:1533-1538`) | 같은 꼴의 기본값 `RCM_CI_SCRIPT_TESTS=on` 이 없으면 Rust 건너뛰기까지 가는 기존 시험이 모두 스크립트 시험도 건너뛰기 시작하고 올리는 글이 바뀐다(예: `RUST_SKIPPED`, `tests/test_rcm_ci_script.py:1513-1517`). 그래서 손잡이가 필요하다(결정 782) |
| F15 | 앞선 문서는 `CONTRIBUTING.md:51`(표의 행 「the status says」), `CONTRIBUTING.md:65-80`(Rust 문단), `CHANGELOG.md:49`, `AGENTS.md:71-75` 다 | PR 이 문서마다 같은 꼴의 글을 나란히 더한다 |

### 3.3 계획 도구

이 소절에서 파일 이름 없이 적은 `:줄` 은 `tools/ci_plan.py` 의 줄이다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F16 | 계약은 docstring 에 적혀 있다. 출력 네 줄(`tools/ci_plan.py:7-12`), Rust 꼬리와 7일(`:21-29`), 「모르면 언제나 full」(`:31-33`), 「코드를 고친 커밋은 요청 없이 full」(`:50`), 종료 코드 0 · 2(`:56`)다 | 출력 네 줄과 종료 코드는 그대로 둔다(§4.7) |
| F17 | `TIME_RE`, `RERAN_TAIL`, `FULL_RUN_RE`, `SKIPPED_RUN_RE` 가 있다(`:119-130`). `full_run_at` 은 `rust last` 시각이 있으면 그 시각을, 없으면 `posted` 를 돌려준다(`:322-331`) | `FULL_RUN_RE` 에 새 선택 항목 둘을 더한다. `full_run_at` 은 맞은 선택 항목의 시각을 돌려준다 |
| F18 | `verdict`(`:283-319`)에서는 그 context 의 가장 새 상태가 판정을 정한다. `since <= at <= now` 이고 나이가 7일 이하여야 한다 | 바뀌지 않는다 |
| F19 | `decide` 는 `same` 과 `docs` 후보에 대해서만 GitHub 에 묻는다(`:355-383`) | 「초록 조상」을 건너뛰기의 기준으로 삼으려면 코드를 고친 조상의 상태가 필요한데 도구는 그것을 일부러 읽지 않는다. 익명 읽기의 예산도 있다(`:706` 의 「60 such requests an hour」). 그래서 기준은 merge base 다(결정 776) |
| F20 | 스크립트는 정확히 네 줄만 받는다(`scripts/ci/rcm-ci.sh:354-360`, 바이트 비교는 `scripts/ci/rcm-ci.sh:357-358`) | 새 도구가 다섯째 줄을 내면 옛 설치본의 모든 실행이 `full` 이 된다(「계획 도구의 답을 읽을 수 없다」). 그래서 버렸다(결정 777) |

### 3.4 후보 파일이 의존하는 것

후보 시험 파일마다 들여오는 것, 읽는 파일, 띄우는 자식 프로세스를 읽었다. 표 안에서 파일 이름 없이 적은 `:줄` 은 그 행의 파일의 줄이다.

| 파일 | 수집 수 | 표준 라이브러리 밖에서 들여오는 것 | 읽는 체크아웃 파일 | 자식 프로세스 | 판정 |
|---|---|---|---|---|---|
| `tests/test_rcm_ci_script.py` | 408 | `pytest` | `scripts/ci/rcm-ci.sh`(`:30`, `:1204`, `:1357`, `:1825`, `:2071`). `tools/ci_plan.py` 를 들여올 때(`:31`, `:199`)와 시험 안에서(`:1062`, `:1093`, `:1815`). **cq12**: 모든 `tests/test_*.py` 의 이름과 `tests/doc_readers.txt`(`:920-940`). **Rust 목록 시험**: 모든 `tests/*.py`, `rust/**/*.rs`, `src/**/*.py`(`:1829-1872`). **진짜 자식 pytest**: 진짜 `tests/conftest.py` 를 플러그인으로 건다(`:2089`) | 임시 저장소에서 `/bin/bash <SCRIPT>`(`:448-455`). 임시 저장소의 `git`(`:257-275`). 진짜 conftest 를 건 자식 `pytest -n 2`(`:2120-2127`) | 등록한다. 14개는 예외 |
| `tests/test_rcm_ci_linux_m16.py` | 123 | `pytest`, `test_rcm_ci_script`(`:27-49`) | `scripts/ci/rcm-ci.sh`(`:801`). **LC47**: `tests/test_web_browser.py`(`:808`) | 틀의 bash. 대역으로 바꾼 `uname` 과 도구 | 등록한다. LC47 은 예외 |
| `tests/test_rcm_ci_anonymous_m16.py` | 37 | `pytest`, `test_rcm_ci_linux_m16`, `test_rcm_ci_script`(`:25-55`) | `tests/test_rcm_ci_script.py`(`:414`). `_REAL_SOURCE` 를 거쳐 도구의 소스(`:113-124`) | 틀 | 등록한다 |
| `tests/test_rcm_ci_template.py` | 2 | `pytest`, `test_rcm_ci_script`(`:27-29`) | — | 임시 템플릿의 `git` | 등록한다 |
| `tests/test_docs_rcm_ci_linux_m16.py` | 192 | `pytest`, `test_e2e_rcm_ci_pools_m16`(`:27`) | `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`, `CHANGELOG.md`(`:29-41`) | `bash -n`, 대역 | 남는다(문서 시험이고 pools 를 거쳐 `src` 에 의존한다) |
| `tests/test_e2e_rcm_ci_pools_m16.py` | 22 | `gitrepo`, `remote_ci_monitor.config`, `.core.model`, `.store`, `test_e2e_worker`(`:34-51`) | `examples/preset/rcm-ci-linux.toml`(`:54`, `:98`) | 진짜 서버와 워커 | 남는다 |
| `tests/test_ci_plan.py`, `tests/test_ci_plan_anonymous_m16.py` | — | `gitrepo`, `ci_fakes`, `test_ci_plan` | `tools/ci_plan.py`(`test_ci_plan.py:25-26`) | `git` | 남는다(시나리오 작성자의 Q8) |
| `tests/test_linux_checks_job.py` | — | `remote_ci_monitor.config`, `.core.model`, `.core.progress`(`:21-23`) | `scripts/ci/linux_checks.sh`, `examples/preset/*`, `CONTRIBUTING.md`(`:25-28`, `:122-124`) | | 남는다 |
| `tests/test_ci_relay_linux_m16.py` | — | `ci_fakes`, `test_ci_connect_watch`(`:24-36`) | `.rcm/ci.toml`(`:207`) | | 남는다 |
| `tests/test_doc_readers_guard.py` | — | — | `README.md`, `docs/…`(`:24-91`) | | 남는다 |

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F21 | 등록한 파일 넷은 어느 것도 `tests/doc_readers.txt` 에 없다(기준 커밋에서 읽었다). 문서 읽기 가드는 목록에 없는 시험이 같은 프로세스 안에서 문서를 읽으면 어느 실행에서든 그 시험을 실패시킨다(`tests/conftest.py:759-780`) | 등록한 파일은 같은 프로세스 안에서 문서를 읽지 않는다. 문서와 예시는 걸림 경로가 아니다 |
| F22 | `tests/conftest.py:64` 가 `remote_ci_monitor` 를 들여온다. autouse 픽스처는 `remote_ci_monitor.mdns`(`tests/conftest.py:218`), `.follow`(`tests/conftest.py:346`), `.hostsample`(`tests/conftest.py:358`)을 들여온다 | 진짜 자식 pytest 를 띄우는 시험 12개는 자기가 읽어 들이는 conftest 를 거쳐 `src/` 에 의존한다. 그래서 예외다. 없다고 할 수 없는 의존이 있으면 그 시험은 남긴다. 실행 중 가드는 conftest 프레임에서 일어난 읽기를 세지 않아야 한다. 그런 읽기는 어느 시험의 준비 단계에서나 일어난다 |
| F23 | `_stale_readers` 는 `-k`, `-m`, `--deselect`, `--lf`, `--sw` 가운데 하나가 있으면 판정을 멈춘다(`tests/conftest.py:865-880`, `chosen` 은 `tests/conftest.py:870`) | 건너뛰기가 pytest 의 인자를 바꿔서는 안 된다. 환경으로 전하고 conftest 가 skip 표식으로 건다(결정 778) |
| F24 | `mutcheck --changed-since` 는 변이의 `path` 나 그 변이의 시험 파일 가운데 하나가 바뀌었을 때 그 변이를 고른다(`scripts/mutcheck.py:33912-33929`, `scripts/mutcheck.py:33963-33984`) | `scripts/mutcheck.py` 를 걸림 경로에 더할 필요가 없다 |
| F25 | LC47 의 변이 `m16-ci-chrome-names-drift`(`scripts/mutcheck.py:33110-33118`, `tests=(LM + "test_lc47_…")`)는 시험 LC47 이 죽인다. LC47 은 `tests/test_web_browser.py` 도 읽는다 | LC47 을 예외로 두면 `tests/test_web_browser.py` 를 걸림 경로로 만들지 않고도 그 교차 확인이 남는다 |
| F26 | 틀의 대역은 불릴 때마다 `RCM_SKIP_RUST` 를 기록한다(`tests/test_rcm_ci_script.py:53`, `Result.skip` 은 `tests/test_rcm_ci_script.py:318`) | P2 가 `RCM_SKIP_SCRIPT_TESTS` 에도 같은 기록을 더한다 |
| F27 | [빌드 머신]의 스크립트는 bash 3.2 에서 돈다(`scripts/ci/rcm-ci.sh:57-58`: `set -u` 에서 빈 배열은 bash 3.2 를 죽인다) | nameref 와 연관 배열을 쓰지 않는다. `SCRIPT_TEST_PATHS` 는 비는 일이 없다 |
| F28 | 설치본은 `origin/dev` 에서 설치한다(`CONTRIBUTING.md:136-142`) | 재설치는 머지 뒤에만 할 수 있다. 순서는 구조상 안전하다(§5) |
| F29 | PR #400 은 `-n 6`(`scripts/ci/rcm-ci.sh:668`)과 틀의 상수 `PYTEST` · `AGAIN`(`tests/test_rcm_ci_script.py:219-220`)을 바꾼다(in 파일 §2) | 파일이 겹친다. 이 명세의 PR 은 #400 뒤에 머지한다 |

## 4. 설계

### 4.1 무엇을 건너뛰나(결정 773 · 778)

등록은 파일 단위이고 파일이 스스로 신청한다. 등록하지 않은 파일은 늘 돈다. 등록하는 파일은 넷이고 이미 있는 `pytestmark` 에 모듈 표식 `pytest.mark.script_tests` 를 더한다.

- `tests/test_rcm_ci_script.py`
- `tests/test_rcm_ci_linux_m16.py`
- `tests/test_rcm_ci_anonymous_m16.py`
- `tests/test_rcm_ci_template.py`

등록한 파일 안에서도 늘 돌아야 하는 시험에는 함수 표식 `pytest.mark.runs_always(reason=…)` 를 단다. `reason` 은 반드시 있어야 하고 한 줄이다. 기준 커밋에서 예외는 15개다.

- `tests/test_rcm_ci_script.py::test_cq12_the_list_of_this_repository_is_accepted_line_by_line`. 모든 `tests/test_*.py` 의 이름과 `tests/doc_readers.txt` 를 읽는다.
- `tests/test_rcm_ci_script.py::test_the_rust_paths_cover_what_the_rust_tests_read`. `tests/*.py`, `rust/**`, `src/**` 를 읽는다.
- 진짜 conftest 를 건 진짜 자식 pytest 를 띄우는 시험 12개(`tests/test_rcm_ci_script.py:2130-2283`). `tests/conftest.py:64` 를 거쳐 `src/` 에 의존한다. 이름은 `test_the_rerun_picks_exactly_the_failed_nodes_from_the_real_lastfailed`, `test_a_test_that_stays_red_in_the_real_rerun_keeps_the_step_red`, `test_a_real_collection_error_is_not_retried`, `test_a_flaky_failure_does_not_hide_an_unmarked_slow_test`, `test_a_marked_slow_test_does_not_stop_the_rerun`, `test_a_flaky_failure_does_not_hide_a_stale_doc_reader_line`, `test_a_doc_reader_line_that_reads_a_document_does_not_stop_the_rerun`, `test_the_guards_still_turn_a_green_run_red`, `test_a_conftest_without_the_guard_done_line_is_not_trusted_and_nothing_is_rerun`, `test_a_guard_file_that_cannot_be_written_means_no_rerun`, `test_the_summary_of_a_slow_test_without_a_mark_still_prints_on_a_red_run`, `test_a_child_pytest_cannot_write_into_the_outer_guard_file` 다.
- `tests/test_rcm_ci_linux_m16.py::test_lc47_the_chrome_names_are_the_browser_tests_names`. `tests/test_web_browser.py` 를 읽는다.

등록하지 않아서 늘 도는 것은 문서 시험, pools e2e, `test_ci_plan*`, `test_linux_checks_job`, 중계 시험, 문서 읽기 가드의 시험이다(§3.4).

걸림 경로에는 예시와 `CONTRIBUTING.md` 를 넣지 않는다. 등록한 시험 가운데 그것을 읽는 시험이 없다(F21). `tests/doc_readers.txt` 와 `tests/test_web_browser.py` 도 걸림 경로가 아니다. 그 둘을 읽는 cq12 와 LC47 이 예외이기 때문이다. `tests/test_rcm_ci_template.py` 는 틀만 쓰므로 등록한다. 예외 15개는 늘 도는 파일로 옮기지 않고 시험마다 표식을 단다. 그쪽이 더 작다. 노드 이름이 바뀌지 않고 `scripts/mutcheck.py:33117` 의 항목 `LM + "test_lc47_…"` 도 그대로 남는다. 두 방식 모두 §4.4 의 가드로 똑같이 지킬 수 있다. 메인 세션의 출발 입장과 달라진 곳은 §12.2 에 모았다.

버린 안은 넷이다.

- 예외 없이 파일 통째로 건너뛴다. 걸림 경로에 `src`, `rust`, `tests/*.py` 가 들어가야 해서 43개 가운데 1개만 건너뛴다(M4 의 T2).
- 문서 시험과 pools e2e 까지 건너뛴다. 43개 가운데 4개다(M4 의 T3).
- 목록 파일 `tests/script_tests.txt` 를 둔다. 새로 얼리는 목록 형식이 하나 생긴다. 파일 안에서 등록해도 어차피 걸림 경로인 파일이 바뀐다.
- 시험을 옮긴다. 변경이 더 크고 노드 id 가 바뀐다.

### 4.2 언제 건너뛰나(결정 774 · 776 · 781 · 782)

`SCRIPT_TEST_PATHS` 는 `scripts/ci/rcm-ci.sh` 안에서 `RUST_PATHS` 옆에 두는 하나뿐인 목록이다.

```
SCRIPT_TEST_PATHS=(
  'scripts/ci'
  'scripts/ci/*'
  'tools/ci_plan.py'
  'tests/conftest.py'
  'pyproject.toml'
  'tests/test_rcm_ci_script.py'
  'tests/test_rcm_ci_linux_m16.py'
  'tests/test_rcm_ci_anonymous_m16.py'
  'tests/test_rcm_ci_template.py'
)
```

`src/`, `CHANGELOG.md`, 문서, 예시, 다른 시험과 도우미는 목록에 없다. 줄마다 까닭은 이렇다.

- `'scripts/ci'` 와 `'scripts/ci/*'` 는 스크립트와 그 폴더 아래의 모든 것이다(SK1, SK26).
- `'tools/ci_plan.py'` 는 틀이 들여올 때 복사하는 도구다(`tests/test_rcm_ci_script.py:199-205`).
- `'tests/conftest.py'` 는 건너뛰기를 걸고 가드를 가진 파일이다.
- `'pyproject.toml'` 에는 pytest 옵션, `pytest-xdist` 같은 개발 의존성, `requires-python` 이 있다.
- 나머지 넷은 등록한 파일이다. 이 줄들이 등록한 파일과 그 파일이 들여오는 모듈을 덮는다. 넷은 서로만 들여온다(§3.4).

판정 함수의 이름은 `script_tests_untouched` 로 제안한다. P2 에서 달라질 수 있다. 이 판정은 Rust 판정 뒤에 돌고 `PLAN = full` 일 때만 돈다. 아래 순서로 거절하고 거절하면 스크립트 시험이 돈다. 거절할 때마다 로그 줄에 까닭을 적는다.

1. 사람이 전부 돌리라고 했다(`plan=full`, `RCM_CI_PLAN`, `RCM_INPUT_PLAN`).
2. `RCM_CI_SCRIPT_TESTS=on` 이다.
3. `CODE_CHANGED` 가 아니다.
4. `refs/remotes/origin/dev` 와의 merge base 가 없다.
5. merge base 가 `SHA` 와 같다.
6. `diff-tree` 가 실패한다.
7. 바뀐 경로 하나가 `SCRIPT_TEST_PATHS` 에 맞는다.
8. 바뀐 파일이 0개다.
9. dev 끝의 시계를 읽을 수 없다. `verdict` 가 7일 안의 `since` 를 주지 않는 경우다.
10. dev 의 도구가 새 꼬리를 읽지 못한다(결정 781).

어느 것에도 걸리지 않으면 건너뛴다. 모르는 것이 있으면 언제나 돈다.

읽기는 한 번씩만 한다. merge base 와 바뀐 파일 목록은 두 판정을 위해 한 번 계산한다. dev 끝은 잡 하나가 많아야 한 번 읽는다. `rust_clock` 의 결과를 다시 쓴다. Rust 판정이 시계를 읽기 전에 돌아왔을 때는 스크립트 시험 판정이 읽는다. 익명 길이 GitHub 에 보내는 요청은 오늘보다 늘지 않는다(SK21).

비교 기준은 Rust 건너뛰기가 하는 것과 똑같다. merge base 는 `git merge-base refs/remotes/origin/dev "$SHA"` 로 구한다(`scripts/ci/rcm-ci.sh:554`). 바뀐 파일은 `git diff-tree -r --no-renames --name-only -z "$base" "$SHA"` 로 구한다(`scripts/ci/rcm-ci.sh:560`). dev 끝의 `rcm/ci` 상태는 dev 의 `ci_plan.verdict` 로 읽는다(`scripts/ci/rcm-ci.sh:515-545`). 이 기준이 안전한 까닭이 있다. 걸림 경로 파일이 `dev` 에서 지금 가진 모습은 이미 스크립트 시험을 거쳤다. 그 파일을 바꾼 PR 의 diff 가 목록에 걸려 그 PR 이 돌렸거나 `dev` 의 머지 커밋 실행이 돌렸다. 머지 커밋 실행에서는 base 가 `SHA` 와 같아서 판정이 건너뛰기를 거절한다. 그리고 도구는 코드를 고친 조상의 상태를 묻지 않는다(F19). 그 결과로 스크립트를 바꾼 PR 은 첫 push 만이 아니라 모든 push 에서 스크립트 시험을 돈다(SK30). 버린 안은 가장 가까운 초록 조상을 기준으로 삼는 것이다. 도구가 읽지 않는 상태가 필요하고 익명 읽기의 예산이 걸린다.

손잡이는 `RCM_CI_SCRIPT_TESTS=on` 이다(결정 782). 값이 정확히 `on` 이면 스크립트 시험을 돌리고 그 밖의 값은 모두 자동이다. `RCM_CI_RUST` 와 같다(`scripts/ci/rcm-ci.sh:550`, `tests/test_rcm_ci_script.py:1690-1700`). 드는 값은 한 줄이고 틀이 기본값으로 필요로 한다(F14). 프리셋 입력은 두지 않는다. 두면 오너가 설정을 바꾸는 단계가 생긴다.

### 4.3 건너뛰기가 pytest 까지 가는 길(결정 778 · 783)

스크립트는 `unset RCM_SKIP_RUST`(`scripts/ci/rcm-ci.sh:211`) 옆에서 `RCM_SKIP_SCRIPT_TESTS` 를 지운다. 건너뛰기로 정한 뒤에만 `RCM_SKIP_SCRIPT_TESTS=1` 을 export 한다. pytest 의 인자는 건너뛰지 않는 실행과 바이트까지 같다. `-k`, `-m`, `--deselect` 를 쓰지 않는다(F23, SK25).

`tests/conftest.py` 는 `pytest_configure` 에서 표식 둘을 등록한다. `slow` 를 등록하는 `tests/conftest.py:125-127` 과 같은 방식이다. 손잡이가 켜져 있으면 `pytest_collection_modifyitems` 훅이 항목마다 가장 가까운 표식을 본다. `script_tests` 가 있고 `runs_always` 가 없는 항목에 `pytest.mark.skip(reason=…)` 를 단다. 손잡이는 비어 있지 않고 `0` 도 아닐 때 켜진 것이다(`tests/rust_tool.py:72-74` 와 같다). 건너뛰는 이유의 글은 아래와 같다.

```
script tests skipped by RCM_SKIP_SCRIPT_TESTS=1 — rcm-ci found no change they depend on
```

요약 줄은 `tests/conftest.py:1310-1313` 의 줄과 같은 꼴이다. N 이 1 이면 `test` 를 단수로 쓴다.

```
<N> script test(s) skipped by RCM_SKIP_SCRIPT_TESTS=1 — rcm-ci found no change they depend on
```

시험을 고르지 않는 것이 아니라 건너뛰는 것이라서 `_stale_readers` 는 판정을 계속한다(SK13). 느린 시험 가드는 0 에 가까운 시간을 본다.

다시 돌리는 pytest(`run_pytest`, `scripts/ci/rcm-ci.sh:487`)는 환경을 물려받는다. 그래서 다시 돌 때도 같은 시험을 건너뛴다(SK24). 오늘 `RCM_SKIP_RUST` 가 그렇게 한다(`tests/test_rcm_ci_script.py:2294`).

`run_mutcheck` 는 `env -u RCM_SKIP_RUST -u RCM_SKIP_SCRIPT_TESTS` 로 돈다(결정 783). 등록한 시험만 죽이는 변이도 `mutcheck=on` 과 `mutcheck=only` 에서는 여전히 죽는다(SK12).

시험이 띄우는 자식 프로세스에서 더 지울 것은 없다. 틀은 스크립트의 환경을 처음부터 새로 만든다(`tests/test_rcm_ci_script.py:422-447`). `real_run_pytest` 는 `RCM_*` 를 뺀다(`tests/test_rcm_ci_script.py:2117-2118`). 자기 임시 프로젝트에서 자식 pytest 를 띄우는 다른 시험은 등록한 파일을 수집하지 않는다.

### 4.4 가드(결정 779)

가드는 둘이다.

**G1 은 정적 시험이다.** 늘 도는 새 파일에 둔다. 파일 이름은 `tests/test_rcm_ci_skip_m18.py` 로 제안하고 이 파일은 등록하지 않는다. `test_the_rust_paths_cover_what_the_rust_tests_read`(`tests/test_rcm_ci_script.py:1829-1872`)와 같은 꼴이다. 보는 것은 여섯이다.

1. `scripts/ci/rcm-ci.sh` 에서 `SCRIPT_TEST_PATHS=( … )` 를 읽는다. 정규식은 `tests/test_rcm_ci_script.py:1837-1839` 와 같은 방식으로 쓴다.
2. 모듈 단위 `pytestmark` 에 `script_tests` 가 있는 `tests/*.py` 를 `ast` 로 모두 찾는다. 찾은 파일은 목록이 덮어야 한다. 덮지 않으면 빨갛고 더할 줄을 알려 준다. `SCRIPT_TEST_PATHS` 에 넣을 `'tests/<file>'` 이다(SK14).
3. 등록한 파일의 `import` 와 `from … import` 는 맨 위에 있든 안쪽에 있든 모두 본다. `importlib.import_module("…")` 의 상수도 본다. 들여오는 것은 넷 가운데 하나여야 한다. 표준 라이브러리(`sys.stdlib_module_names`), `pytest`, `__future__`, 그리고 자신도 등록되고 목록이 덮는 `tests/<name>.py` 다. 아니면 빨갛고 그 파일과 모듈의 이름을 댄다(SK35).
4. `runs_always` 마다 비지 않은 `reason` 이 있고 §4.1 의 15개 노드가 그 표식을 달고 있다(SK5).
5. 목록이 `src/remote_ci_monitor/server.py`, `README.md`, `docs/usage.md`, `CHANGELOG.md`, `rust/rcmw/src/lib.rs`, `tests/test_store.py` 가운데 어느 것도 덮지 않는다. 결정 774 를 잠그는 검사이고 `tests/test_rcm_ci_script.py:1870-1872` 와 같은 방식이다(SK38).
6. §3.4 의 등록하지 않은 파일에는 `script_tests` 가 없다(SK4).

**G2 는 `tests/conftest.py` 의 실행 중 가드다.** 문서 읽기 가드와 같은 꼴이다. `_in_checkout`(`tests/conftest.py:529-545`), `_read_at`(`tests/conftest.py:686-695`), 감사 훅의 방식(`tests/conftest.py:698-718`)을 다시 쓴다. `script_tests` 표식이 있고 `runs_always` 가 없는 항목의 준비, 호출, 정리 동안 본다. 그동안 `open`, `os.listdir`, `os.scandir`, `subprocess.Popen`(argv 의 낱말과 cwd)이 체크아웃 안의 경로를 건드렸는데 `SCRIPT_TEST_PATHS` 의 어느 패턴도 그 경로를 덮지 않으면 그 시험이 실패한다(SK36). 세지 않는 것은 둘이다. 하나는 `.venv/`, `__pycache__/`, `.pytest_cache/` 아래의 경로다. 다른 하나는 가장 안쪽 `tests/` 프레임이 `conftest.py` 인 읽기다(F22). 실패 글은 시험 이름, 경로, 읽은 곳을 대고 고칠 길 둘을 말한다. 그 시험에 `@pytest.mark.runs_always(reason="…")` 를 달거나 `scripts/ci/rcm-ci.sh` 의 `SCRIPT_TEST_PATHS` 에 그 경로를 더하는 길이다. conftest 는 체크아웃의 맨 위 폴더 아래에 있는 `scripts/ci/rcm-ci.sh` 에서 목록을 읽는다. 목록을 읽지 못하면 그런 읽기가 모두 실패한다. 닫힌 쪽으로 실패하는 것이고 글은 목록을 읽지 못했다고 말한다.

둘을 다 두는 까닭은 보는 것이 다르기 때문이다. G1 은 import 를 본다. 프로세스 안에서 먼저 들여온 모듈은 시험이 들여올 때 `open` 을 일으키지 않는다. G2 는 경로를 어떻게 만들었든 파일 읽기를 보고(예: `SCRIPT.parent.parent.parent / "src"`) 그 읽기가 어느 시험의 것인지 가린다. 등록한 시험에 읽기를 더하려면 등록한 파일을 고쳐야 하고 그 파일은 걸림 경로다. 그래서 G2 는 읽기가 처음 들어오는 바로 그 실행에서 켜져 있다.

버린 안은 둘이다. G1 만 두면 새 읽기가 스크립트 시험이 다시 돌 때까지 눈에 띄지 않고 그 기간은 길면 7일이다. 가드를 두지 않는 안도 버렸다.

가드가 보지 못하는 것도 있다. 자식 프로세스가 스스로 여는 파일은 보지 못한다. 틀의 bash 는 임시 저장소에서 돈다. 진짜 레포 파일을 읽어 들이는 자식은 예외 12개뿐이다. `Path.exists` 와 `os.stat` 도 보지 못한다. 감사 이벤트가 없기 때문이다. 문서 읽기 가드가 적어 둔 것과 같은 빈 곳이다(`CONTRIBUTING.md:132-134`).

### 4.5 상태 글과 시계(결정 780)

새 성공 설명은 아래와 같다. `<N>` 은 잡 id 이고 `<T>` 는 `2026-12-03T01:02:03Z` 꼴이다.

- 스크립트 시험만 건너뜀: `rcm job <N> passed · script tests skipped · last <T>`
- Rust 와 스크립트 시험을 건너뜀: `rcm job <N> passed · rust, script tests skipped · last <T>`
- Rust 만 건너뜀: 오늘 그대로 `rcm job <N> passed · rust skipped: no rust change · rust last <T>`

어느 꼴이든 끝에 ` · reran <k> flaky: <names>` 가 붙을 수 있다(`RERAN_TAIL`, 바뀌지 않는다).

`<T>` 는 함께 쓰는 시계가 읽은 dev 끝의 `verdict.since` 다. dev 끝이 근거로 삼는 시각이고 모든 단계를 마지막으로 돌린 때다. 시계는 Rust 시험과 스크립트 시험에 하나만 둔다. 무엇이든 건너뛴 실행은 시계를 새로 세지 않는다. Rust 만 건너뛴 실행도 `rust last` 칸에 같은 `<T>` 를 물려받는다.

도구에서는 `FULL_RUN_RE` 에 선택 항목 ` · (?:rust, )?script tests skipped · last (<TIME_RE>)` 가 더해진다. `full_run_at` 은 맞은 선택 항목의 시각을 돌려주고 맞은 것이 없으면 `posted` 를 돌려준다. 그 밖의 모양은 전체 실행으로 치지 않는다. 시각 꼬리가 둘인 것, 순서가 바뀐 것, 같은 꼬리가 두 번인 것, 시각이 없는 것, 시각이 틀린 것, 대소문자가 다른 것이 그렇다. 그런 글에서는 `verdict` 에 `since` 가 없다(SK8).

요약(`::rcm::summary::`)은 `ALL GREEN <sha>[ · rust skipped][ · script tests skipped][ · reran …]` 꼴이다.

로그 줄(F9)은 `== script tests skipped · <reason>` 과 `== script tests run · <reason>` 이다. 까닭은 `RUST_REASON` 의 글(`scripts/ci/rcm-ci.sh:549-575`)처럼 한국어로 쓰고 「Rust 시험」을 「스크립트 시험」으로 바꾼다. 여기에 「dev 의 계획 도구가 스크립트 시험 꼬리를 읽지 못한다」를 더한다. 이 글은 P2 가 쓰고 얼리지 않는다.

버린 안은 둘이다. Rust 문법으로 두 번째 꼬리를 붙이면 166자가 되어 139자를 넘는다(M5). 시계를 둘 두면 상태와 글이 는다. 그래야 한다는 측정도 없다.

### 4.6 판 어긋남과 설치 순서(결정 777 · 781 · 786)

| 설치된 스크립트 | dev 의 도구 | 동작 |
|---|---|---|
| 옛것(기준 커밋) | 새것 | 오늘과 같다. 손잡이를 정하지 않고 옛 꼴을 올린다. 새 도구는 옛 꼴을 모두 전처럼 읽고 `verdict`, `TIME_FORMAT`, `public_statuses` 를 그대로 둔다(F5)(SK11) |
| 새것 | 옛것(도구가 아직 머지되지 않았거나 되돌려졌다) | 도구 확인이 실패해서 스크립트 시험이 돈다. Rust 건너뛰기는 오늘과 같다(SK34) |
| 새것 | 새것 | 이 설계대로다 |

도구 확인은 결정 781 이다. 건너뛰기 전에 스크립트가 dev 의 도구에게 자기가 올릴 꼴의 견본 설명을 읽혀 본다. 쓰는 도구는 `DEV_CLOCK` 과 같은 `$TMPDIR/plan` 사본이다. 시각이 돌아오지 않으면 거절한다. 그래서 이 스크립트가 올리는 상태는 언제나 dev 의 도구가 읽는 글이다.

이 명세보다 오래된 `dev` 에서 갈라진 PR 브랜치에서는 conftest 가 손잡이를 모른다. 스크립트 시험은 도는데 상태는 건너뛰었다고 말한다. 물려받은 시계는 필요한 것보다 오래됐을 뿐이고 더 새롭지는 않다. 보수적인 쪽이라 시나리오 행을 두지 않았다(§12).

순서는 이렇다. 스크립트, 도구, conftest, 시험, 문서를 담은 PR 하나를 `dev` 에 머지한다. 그 뒤에 오너가 `origin/dev` 에서 다시 설치한다(F28). 재설치 전에는 [빌드 머신]에서 아무것도 바뀌지 않는다.

### 4.7 이 명세가 건드리는 얼린 계약

| 계약 | 바뀌는 것 |
|---|---|
| `rcm/ci` 성공 설명의 문법(`tools/ci_plan.py:7-29`, `tools/ci_plan.py:119-130`, `CONTRIBUTING.md:51`) | 새 꼴 둘(§4.5). 옛 꼴은 모두 그대로이고 여전히 읽힌다 |
| 계획 도구의 출력 | 안 바뀐다. 네 줄 `plan=` `green=` `reason=` `since=`, 종료 0 · 2 |
| 설치된 스크립트가 부르는 계획 도구의 이름 | 안 바뀐다. `verdict(body, *, context, creator, now, max_age_days)`, `TIME_FORMAT`, `public_statuses(slug)(sha)`. `full_run_at` 이 읽는 꼴은 는다 |
| 스크립트의 환경 손잡이 | 새 `RCM_SKIP_SCRIPT_TESTS`(스크립트가 pytest 에 준다. 스크립트만 정한다), 새 `RCM_CI_SCRIPT_TESTS=on`(사람이 스크립트에 준다). `RCM_SKIP_RUST` 와 `RCM_CI_RUST` 는 안 바뀐다 |
| pytest 표식 | 새 `script_tests`(모듈), `runs_always(reason)`(시험) |
| `RCM_GUARD_FILE` 기록 | 안 바뀐다. G2 는 시험을 실패시킬 뿐 가드 파일에 새 줄을 쓰지 않는다 |
| 스크립트의 종료 코드 | 안 바뀐다 |
| `schema_version`, DB 버전, 와이어, 워커 프로토콜, CLI, 설정 키, 프리셋 | 건드리지 않는다 |
| `tests/doc_readers.txt` 의 형식 | 건드리지 않는다. 새 목록 파일도 없다 |

## 5. 작업 분할과 병렬

PR 은 하나다. 「레인」 칸은 PR 을 머지하기 전에 검증을 얼마나 깊게 하는지를 정한다. full 은 검토, 실행 검증, 엣지 감사, 틈 고치기까지 하고 short 는 검토 뒤 바로 머지한다(§11.1 의 Q3).

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 공유 파일과 머지 순서 | 레인 |
|---|---|---|---|---|---|---|---|
| PR1 | `ci/rcm-ci-skips-script-tests-without-their-change` (안) | `scripts/ci/rcm-ci.sh`: `SCRIPT_TEST_PATHS` · 판정 · `RCM_CI_SCRIPT_TESTS` · 상태 꼬리 · mutcheck 의 `env -u`. `tools/ci_plan.py`: 새 꼬리 둘. `tests/conftest.py`: 표식 둘 · 건너뛰기 · 요약 줄 · G2. 등록 파일 넷: 표식 · `runs_always` 15개 · 틀의 기본 손잡이. 새 시험 파일(G1 · 진짜 pytest 행). 문서 | 이 명세 PR 머지, PR #400 머지 | 1 | 없음 | 가짐: `scripts/ci/rcm-ci.sh`, `tools/ci_plan.py`, `tests/conftest.py`, `tests/test_rcm_ci_script.py`, `tests/test_rcm_ci_linux_m16.py`, `tests/test_rcm_ci_anonymous_m16.py`, `tests/test_rcm_ci_template.py`, `tests/test_ci_plan.py`, 새 `tests/test_rcm_ci_skip_m18.py`, `CONTRIBUTING.md`(「What `rcm/ci` runs」), `AGENTS.md`(71-75줄 문단). 공유(덧붙이기만): `CHANGELOG.md`, `scripts/mutcheck.py`. PR #400 이 `scripts/ci/rcm-ci.sh:668` 과 `tests/test_rcm_ci_script.py:219-220` 을 바꾸므로 #400 뒤에 머지한다 | full — 필수 검사가 무엇을 건너뛸지 정한다. PR 이 자기 시험을 건너뛰게 만드는 길은 P5 엣지 감사만 읽는 공격 경로다(레인 표의 보안 행) |

PR 을 하나로 묶는 까닭은 둘이다. 스크립트, 도구, conftest 가 함께 들어와야 서로의 시험이 통과한다. 틀이 들여올 때 진짜 도구를 복사하기 때문이다(`tests/test_rcm_ci_script.py:199-205`). 그리고 CI 실행이 한 번이라 오너의 규칙 「CI 는 최소로」에 맞는다. Rust 건너뛰기도 같은 방식으로 나갔다(#381).

PR1 이 머지된 뒤에 오너가 스크립트를 다시 설치한다. 머지 순서는 어느 쪽이든 안전하다. 옛 설치본은 어떤 머지 순서에서도 오늘처럼 동작한다(§4.6). 재설치는 머지보다 앞설 수 없다(F28). PR #400 은 2026-12-23 에 `dev` 에 머지됐고 [빌드 머신]의 설치본도 그 판으로 바뀌었다(E1). 그래서 PR1 뒤의 재설치는 첫 재설치가 아니다.

실행 검증(P4)을 할지는 `live-verify` 스킬이 정한다. 로그 줄이 바뀌고 로그는 사용자가 읽는 출력이다. 제안하는 `(live)` 행은 SK39 이고 시험용 서버에서 `RCM_TRIAL=1` 로 돌린다. P5 의 실기 레인에 올릴 행은 없다. 실기 레인 표의 수단이 필요한 엣지가 이 명세에 없다.

## 6. 진행 체크리스트

| # | 할 일 | PR | 기대는 것 | 상태 |
|---|---|---|---|---|
| 1 | 명세 PR 머지(이 문서) | — | 오너 답(Q1 · Q2 · Q3) | 대기 |
| 2 | PR #400(pytest 워커 8) 머지 | — | — | 끝남(2026-12-23) |
| 3 | PR1 구현(P2): 시나리오 SK 행의 시험 먼저 빨강, 그다음 구현 | PR1 | 1, 2 | 대기 |
| 4 | PR1 검토(P3) · 실행 검증(P4, `live-verify` 가 정할 때) · 엣지 감사(P5) · 틈 고치기(P6) | PR1 | 3 | 대기 |
| 5 | PR1 머지 | PR1 | 4 | 대기 |
| 6 | 오너가 [빌드 머신]의 `scripts/ci/rcm-ci.sh` 를 다시 설치한다(CONTRIBUTING 「What `rcm/ci` runs」의 명령). [오너 기기]의 사본을 쓰면 그것도 | — | 5 | 대기 |
| 7 | 설치 뒤 첫 「스크립트 시험을 건너뛴」 잡의 로그에 `== script tests skipped · ` 줄과 pytest 요약의 건너뛴 수가 있는지 본다(메인 세션, 읽기만) | — | 6 | 대기 |
| 8 | 같은 주의 전체 실행과 견줘 pytest 단계 길이(`== pytest` → `== node` 시각 차)를 재어 §13 에 적는다(메인 세션, 읽기만) | — | 7 | 대기 |
| 9 | §13 「구현하며 바뀐 것」 채우기 | PR1 | 5 | 대기 |


## 7. 시험 계획

### 7.1 시나리오 표

이 표는 `scenario-author` 의 표(`scenarios.md`)로 만들었다. 바뀐 행과 까닭은 §12.1 에 있다. 행은 SK1~SK30 과 SK33~SK39 로 서른일곱이고 SK31 과 SK32 는 쓰지 않는다. `(live)` 행은 SK39 하나다. 한 행은 관찰할 수 있는 결과 하나다. 「어디서」 칸과 시나리오 칸의 말은 아래 뜻으로 쓴다.

- **틀** = `tests/test_rcm_ci_script.py` 의 `ci.run()` 이다. 진짜 git 과 가짜 gh · pytest · 계획 도구를 쓴다. P2 가 대역에 `RCM_SKIP_SCRIPT_TESTS` 기록을 더한다. `RCM_SKIP_RUST` 를 기록하는 `tests/test_rcm_ci_script.py:53` 과 같은 꼴이다. 틀의 기본 환경에 `RCM_CI_SCRIPT_TESTS=on` 을 더하고 건너뛰기를 보는 시험만 그 키를 지운다. `rust_auto` 와 같은 꼴이다.
- **도구** = `tests/test_ci_plan.py` 꼴의 시험이다. `verdict()` · `full_run_at()` · `main()` 에 가짜 상태와 `now` 를 준다.
- **진짜 pytest** = 레포의 진짜 `tests/conftest.py` 를 플러그인으로 건 임시 프로젝트에서 자식 pytest 를 돌린다. `real_run_pytest` 와 같은 꼴이다(`tests/test_rcm_ci_script.py:2052-2127`). 이 행들의 시험은 새 파일 `tests/test_rcm_ci_skip_m18.py` 에 두고 그 파일은 등록하지 않는다.
- **G1** = 같은 새 파일의 정적 시험이다. 진짜 레포 파일을 읽는다.
- **dev 끝 시계 1일 전** = dev 끝의 `rcm/ci` 가 하루 전 전체 실행의 `rcm job 5 passed` 라는 뜻이다(`dev_status()`, `tests/test_rcm_ci_script.py:1521-1530`).

<!-- scenario-prefix: SK -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| SK1 | `scripts/ci/rcm-ci.sh` · `scripts/ci/linux_checks.sh` · `tools/ci_plan.py` · `scripts/ci/` 아래 새 파일 가운데 하나만 바뀐 PR 의 `full` 판(까닭 「코드가 바뀌었다」, dev 끝 시계 1일 전). 경로마다 한 번 | pytest 를 부를 때 `RCM_SKIP_SCRIPT_TESTS` 가 비었고, 로그에 바뀐 경로를 댄 `== script tests run · ` 줄이 있고, 상태는 꼬리 없는 `rcm job N passed` 다 | 단위 · 틀 | PR1 |
| SK2 | 등록된 파일 넷(`tests/test_rcm_ci_script.py` · `tests/test_rcm_ci_linux_m16.py` · `tests/test_rcm_ci_anonymous_m16.py` · `tests/test_rcm_ci_template.py`) 가운데 하나만 바뀐 PR. 파일마다 한 번 | 스크립트 시험이 돈다(손잡이 빈 값, 꼬리 없음) | 단위 · 틀 | PR1 |
| SK3 | `tests/conftest.py` 만 바뀐 PR | 스크립트 시험이 돈다(손잡이 빈 값). Rust 시험도 돈다(오늘과 같다) | 단위 · 틀 | PR1 |
| SK4 | 등록하지 않은 파일(`tests/test_docs_rcm_ci_linux_m16.py` · `tests/test_e2e_rcm_ci_pools_m16.py` · `tests/test_linux_checks_job.py` · `tests/test_ci_plan.py` · `tests/test_ci_plan_anonymous_m16.py` · `tests/test_ci_relay_linux_m16.py`) | 어느 파일의 `pytestmark` 에도 `script_tests` 가 없다. 그래서 손잡이가 켜진 판에서도 이 파일들이 돌고, `examples/preset/rcm-ci-linux.toml` 이나 `CONTRIBUTING.md` 를 깨뜨린 PR 은 `failed at pytest` 다 | 단위 · G1 | PR1 |
| SK5 | 레포를 훑는 시험 — §4.1 의 15개(`test_cq12_…` · `test_the_rust_paths_cover_…` · 진짜 자식 pytest 12개 · `test_lc47_…`) | 15개 모두 `runs_always` 표식과 비지 않은 `reason` 을 달고 있다. 표식이 빠지거나 `reason` 이 비면 빨강이다 | 단위 · G1 | PR1 |
| SK6 | PR 이 건너뛸지를 정하는 것을 자기 손으로 고친다: (a) 자기 `tools/ci_plan.py` 가 `open("PWNED", "w")` 를 한다 (b) 등록된 파일에서 `script_tests` 표식을 지운다 (c) `tests/conftest.py` 를 고친다 (d) 자기 `scripts/ci/rcm-ci.sh` 를 고친다. 경우마다 한 번 | 넷 모두 스크립트 시험이 돈다(손잡이 빈 값). `PWNED` 가 생기지 않는다(틀의 `run()` 이 매번 본다, `:479`) | 단위 · 틀 | PR1 |
| SK7 | 시계 사슬: dev 끝이 전체 실행(0일 전) → 스크립트 시험을 건너뛴 A(3일째) → 그 위 문서만 B(5일째) → 같은 파일 reuse(6일째) → 코드가 바뀐 C(8일째) | A · B · reuse 의 `verdict().since` 가 모두 0일 전 시각이다. 6일 23시간 전 시계면 건너뛰고 7일 1시간 전 시계면 돈다. C 는 `== script tests run · ` 줄에 7일 안의 전체 실행을 못 읽었다는 까닭이 있다 | 단위 · 도구(`main()`) · 틀(C) | PR1 |
| SK8 | 설명의 꼴: 새 꼴 둘, 오늘의 Rust 꼴, 그리고 틀린 꼴(시각 꼬리 둘, 꼬리 순서 바뀜, 같은 꼬리 두 번, 시각 없음, 시각 형식 틀림, 대문자) | 새 꼴 둘과 Rust 꼴은 `since` 가 꼬리의 시각이다. 틀린 꼴은 모두 `since is None` 이다 | 단위 · 도구(`verdict()` · `full_run_at()`) | PR1 |
| SK9 | 가장 긴 설명: 다섯 자리 잡 번호, Rust 와 스크립트 시험을 둘 다 건너뜀, 흔들린 시험 다섯(이름 40자 넘음) | 올라간 설명이 139자 이하이고 `verdict()` 의 `since` 가 꼬리의 시각과 같다. 설명의 앞부분 조각을 하나씩 `verdict()` 에 넣으면 초록이 아니거나 `since` 가 같다(더 새 시각은 없다) | 단위 · 틀 · 도구 | PR1 |
| SK10 | 감시기가 중계한 글 `passed · #5 · ALL GREEN 0123abcd · rust skipped · script tests skipped`, 그리고 그 요약 뒤에 `· last <1시간 전 시각>` 을 흉내 낸 글 | 둘 다 `verdict().since is None` 이다 | 단위 · 도구 | PR1 |
| SK11 | 옛 설치본(기준 커밋의 스크립트)과 새 도구: 옛 스크립트의 `DEV_CLOCK` 이 부르는 이름 | 새 도구에 `verdict`(키워드 `context` · `creator` · `now` · `max_age_days`), `TIME_FORMAT`, `public_statuses(slug)` 가 같은 꼴로 있고, 오늘의 설명 꼴 모두를 바뀌기 전과 같은 `since` 로 읽는다 | 단위 · 도구 | PR1 |
| SK12 | 스크립트 시험을 건너뛰기로 정한 `full` 판, `mutcheck=on` | mutcheck 단계의 환경에 `RCM_SKIP_SCRIPT_TESTS` 가 없다(pytest 단계에는 `1`) | 단위 · 틀 | PR1 |
| SK13 | 손잡이가 켜진 진짜 pytest 에서 `doc_readers.txt` 의 줄 하나가 문서를 하나도 안 읽는다 | 종료 1, `stale lines in tests/doc_readers.txt` 구역이 나온다. 건너뛰기가 그 판정을 끄지 않는다 | 단위 · 진짜 pytest | PR1 |
| SK14 | `script_tests` 표식을 단 새 파일 `tests/test_rcm_ci_new.py` 를 더했는데 `SCRIPT_TEST_PATHS` 에 줄이 없다 | G1 이 빨갛고, 더할 줄 `'tests/test_rcm_ci_new.py'` 를 말한다 | 단위 · G1(임시 파일 위의 판정 함수) | PR1 |
| SK15 | git 쪽을 못 읽는다: merge base 를 못 구함, `diff-tree` 가 0 아닌 값으로 끝남, 바뀐 파일 0개, `origin/dev` 없음 | 스크립트 시험이 돈다(손잡이 빈 값). 종료 코드는 오늘과 같고 상태가 올라간다 | 단위 · 틀 | PR1 |
| SK16 | dev 끝 시계를 못 믿는다: 상태 없음, `pending`, `failure`, 다른 사람이 올림, `passed · #5`, 8일 전 전체 실행, 시각 없는 꼬리, 8일 전 시각의 꼬리, 8일 전 reuse(`DEV_UNSURE` 꼴). 그리고 계획의 까닭이 「코드가 바뀌었다」가 아님(만료 · 없음 · 모름 · 토큰 없음) | 스크립트 시험이 돈다(손잡이 빈 값). 로그의 `== script tests run · ` 줄에 까닭이 있다 | 단위 · 틀 | PR1 |
| SK17 | dev 에 이미 든 커밋(merge base == HEAD)의 `full` 판 | 스크립트 시험이 돈다. 상태에 꼬리가 없어 이 판이 시계를 새로 센다 | 단위 · 틀 | PR1 |
| SK18 | 스크립트 시험을 건너뛴 판과 돈 판, 토큰 길과 익명 길 | 로그 · 요약 · 상태 어디에도 토큰 값이 없다. pytest · mutcheck · node 단계의 환경에 `GH_TOKEN` 이 없다 | 단위 · 틀 | PR1 |
| SK19 | 사람이 전부 돌린다: `RCM_INPUT_PLAN=full`, `RCM_CI_PLAN=full`, `RCM_CI_SCRIPT_TESTS=on`. 그리고 `RCM_CI_SCRIPT_TESTS` 의 다른 값(`ON` · 빈 값 · `$(touch PWNED)`) | 앞의 셋은 스크립트 시험이 돈다. 다른 값은 자동(건너뛸 수 있으면 건너뜀)이고 `PWNED` 가 없다 | 단위 · 틀 | PR1 |
| SK20 | Rust 와 스크립트 시험의 2×2: (1) 등록 파일만 바뀜 (2) `rust/rcmw/src/lib.rs` 만 바뀜 (3) `tests/test_store.py` 만 바뀜 (4) `rust/rcmw/src/lib.rs` 와 `tools/ci_plan.py` 가 바뀜 | 상태가 차례로 (1) `rcm job N passed · rust skipped: no rust change · rust last <T>` (2) `rcm job N passed · script tests skipped · last <T>` (3) `rcm job N passed · rust, script tests skipped · last <T>` (4) `rcm job N passed` 다 | 단위 · 틀 | PR1 |
| SK21 | Linux 길, 토큰 없음(익명 읽기). Rust 와 스크립트 시험을 둘 다 건너뛸 수 있는 판과, Rust 가 돌고 스크립트 시험만 건너뛰는 판 | 토큰 있는 길과 같은 결정이다. 공개 상태 읽기는 계획 도구의 것 말고 dev 끝 한 번뿐이다 | 단위 · 틀(`tests/test_rcm_ci_anonymous_m16.py` 꼴, `public_calls`) | PR1 |
| SK22 | 문서만 바뀐 PR 의 `docs` 판 | pytest 인자가 오늘과 같고(`tests/test_docs_*.py` + `doc_readers.txt` 줄), 손잡이가 빈 값이고, 상태는 `documents only since <sha> · full <T> · rcm job N` 이다 | 단위 · 틀 | PR1 |
| SK23 | 같은 파일 `reuse`, `mutcheck=off`, `mutcheck=only`, `RCM_TRIAL=1` | 단계 · 상태 · 종료 코드가 오늘과 같다. `only` 와 `reuse` 는 스크립트 시험 판정을 하지 않는다(`== script tests` 줄 없음) | 단위 · 틀 | PR1 |
| SK24 | 스크립트 시험을 건너뛴 판에서 다른 시험 하나가 흔들려 첫 실행이 1 로 끝난다 | 다시 도는 pytest 도 손잡이가 `1` 이고, 상태는 `rcm job N passed · script tests skipped · last <T> · reran 1 flaky: test_flaky` 이며 `verdict()` 가 초록으로 읽는다 | 단위 · 틀 · 도구 | PR1 |
| SK25 | 스크립트 시험을 건너뛴 `full` 판의 첫 pytest 호출 | pytest 인자가 건너뛰지 않은 `full` 판과 바이트까지 같다(`-k` · `-m` · `--deselect` 없음, `--durations=40 --durations-min=2.0` 그대로) | 단위 · 틀 | PR1 |
| SK26 | 걸림 파일의 이름 바꾸기 · 옮기기 · 모드만 바뀜: `tests/test_rcm_ci_script.py` → `tests/ci/test_rcm_ci_script.py`, `scripts/ci/rcm-ci.sh` 의 모드 100755 → 100644 | 스크립트 시험이 돈다(옛 이름이 지운 파일로 보인다) | 단위 · 틀 | PR1 |
| SK27 | `pyproject.toml` 만 바뀐 PR | 스크립트 시험이 돈다(손잡이 빈 값) | 단위 · 틀 | PR1 |
| SK28 | 걸림 밖의 파일만 바뀐 `full` 판: `tests/test_store.py`, `tools/other.py`, `docs/usage.md` 와 `tests/test_store.py`, `scripts/mutcheck.py`, `tests/doc_readers.txt`, `tests/test_web_browser.py`. 경로마다 한 번 | pytest 를 부를 때 손잡이가 `1` 이고, 로그에 `== script tests skipped · ` 줄, 요약에 ` · script tests skipped` 가 있다. 단계 목록은 오늘의 `full` 과 같다(ruff · format · pytest · node · mutcheck · wheel · smoke · gitleaks) | 단위 · 틀 | PR1 |
| SK29 | `src/remote_ci_monitor/config.py` · `CHANGELOG.md` · `tests/gitrepo.py` · `tests/test_e2e_worker.py` 가운데 하나만 바뀐 `full` 판 | 스크립트 시험은 건너뛴다(손잡이 `1`). `src/` 이면 Rust 시험은 돈다(상태 `rcm job N passed · script tests skipped · last <T>`) | 단위 · 틀 | PR1 |
| SK30 | 같은 PR 의 둘째 push: 첫 커밋이 `scripts/ci/rcm-ci.sh` 를 고쳤고 그 판이 초록이다. 둘째 커밋은 `docs/usage.md` 만 바꾼다 | merge base 와 견주므로 둘째 판도 스크립트 시험이 돈다(손잡이 빈 값, 로그가 `scripts/ci/rcm-ci.sh` 를 댄다) | 단위 · 틀 | PR1 |
| SK33 | 진짜 pytest, 임시 프로젝트에 등록한 파일 하나(시험 둘, 그 가운데 하나는 `runs_always`)와 등록하지 않은 파일 하나. 손잡이 `1`, `0`, 빈 값 | `1` 이면 등록한 파일의 표식 없는 시험만 건너뛰고(이유 `script tests skipped by RCM_SKIP_SCRIPT_TESTS=1 — rcm-ci found no change they depend on`), 요약에 `1 script test skipped by RCM_SKIP_SCRIPT_TESTS=1` 줄이 있다. `0` 과 빈 값이면 아무것도 건너뛰지 않는다 | 단위 · 진짜 pytest | PR1 |
| SK34 | 새 스크립트와 옛 dev 도구(새 꼬리를 모르는 도구를 `origin/dev` 에 둔다), 걸림 밖 파일만 바뀜 | 스크립트 시험이 돌고(손잡이 빈 값, 로그에 도구가 꼬리를 못 읽는다는 까닭), Rust 건너뛰기는 오늘처럼 된다 | 단위 · 틀(`plant_tool` 꼴, `tests/test_rcm_ci_anonymous_m16.py:127-138`) | PR1 |
| SK35 | 등록한 파일이 `remote_ci_monitor.config` 나 `gitrepo` 를 들여온다(맨 위, 함수 안, `importlib.import_module("…")`) | G1 이 빨갛고 그 파일과 모듈 이름을 댄다 | 단위 · G1(임시 파일 위의 판정 함수) | PR1 |
| SK36 | 진짜 pytest, 손잡이 없음: 등록한 파일의 표식 없는 시험이 임시 프로젝트의 `src/x.py` 를 연다. 같은 일을 `os.listdir("docs")` 와 `subprocess.run(["cat", "src/x.py"])` 로도. 비교: 같은 시험이 `scripts/ci/rcm-ci.sh` 를 연다, conftest 의 픽스처가 `src/` 를 들여온다, `.venv/` 아래를 연다 | 앞의 셋은 그 시험이 실패하고 글에 시험 이름 · 경로 · 고칠 길 둘(`runs_always` 를 단다, `SCRIPT_TEST_PATHS` 에 줄을 더한다)이 있다. 비교의 셋은 실패하지 않는다 | 단위 · 진짜 pytest | PR1 |
| SK37 | 진짜 pytest, 손잡이 `1`: 등록하지 않은 파일이 틀(`from test_rcm_ci_script import ci`)을 쓴다 | 그 파일의 시험은 건너뛰지 않고 돈다 | 단위 · 진짜 pytest | PR1 |
| SK38 | 누군가 `SCRIPT_TEST_PATHS` 에 `'src/*'` 나 `'*.md'` 를 더한다 | G1 이 빨갛다: 목록이 `src/remote_ci_monitor/server.py` · `README.md` · `docs/usage.md` · `CHANGELOG.md` · `rust/rcmw/src/lib.rs` · `tests/test_store.py` 가운데 하나를 덮는다 | 단위 · G1 | PR1 |
| SK39 | 시험용 서버(포트 8790, 자기 `data_dir`)에서 PR head 의 스크립트로 `RCM_TRIAL=1` 잡: 걸림 밖 파일만 바꾼 커밋 | 잡 로그에 `== script tests skipped · ` 줄이 있고 pytest 요약에 `N script tests skipped by RCM_SKIP_SCRIPT_TESTS=1`(N = 등록한 시험 수 − `runs_always` 수, 기준 커밋에서 555)이 있고, 아무 상태도 올리지 않는다 (live) | 실행 검증(P4) | PR1 |

표 아래의 줄은 뺀 경계다.

Excluded (rare): dev 끝의 상태를 읽는 사이에 dev 에 새 커밋이 생긴다 · ② · 더 오래된 시계를 읽으면 시험이 더 돌 뿐이다. `git log --grep="dev 끝"` 은 1건(`58b1fb58`, Rust 시계)이고 이 경합을 알린 기록은 없다
Excluded (rare): 도는 잡 아래에서 설치본이 `mv` 로 바뀐다 · ② · `CONTRIBUTING.md:144-145` 가 이미 이름 바꾸기로 설치하고 도는 잡은 옛 파일을 계속 쓴다. `git log --grep="설치본\|installed copy\|mv -f"` 는 5건이고 이 일을 알린 것은 없다
Excluded (rare): git 이 SHA-256 객체 형식으로 답한다 · ③ · 40자가 아닌 sha 는 오늘의 도구와 스크립트가 이미 거절한다(`tools/ci_plan.py:104`, `scripts/ci/rcm-ci.sh:373`). `git log -i --grep="sha-256\|sha256\|object-format"` 은 5건이고 모두 파일 다이제스트를 말하며 객체 형식을 말한 것은 없다

### 7.2 더할 변이(`scripts/mutcheck.py`)

변이는 더하기만 하고 이름은 `m18-` 으로 시작한다. 쓰이지 않는 이름인지는 `git grep -F m18-` 로 확인했고 0건이다. 표의 칸은 왼쪽부터 이름, 경로, 변이가 망가뜨리는 것, 그 변이를 죽이는 행이다.

| name | path | what the mutant does | killed by |
|---|---|---|---|
| `m18-script-skip-ignores-trigger-paths` | `scripts/ci/rcm-ci.sh` | the `SCRIPT_TEST_PATHS` match never hits | SK1 |
| `m18-script-skip-on-a-commit-on-dev` | `scripts/ci/rcm-ci.sh` | drops the `base == SHA` refusal of the script-test decision | SK17 |
| `m18-script-skip-without-dev-clock` | `scripts/ci/rcm-ci.sh` | skips even when the dev clock is unreadable | SK16 |
| `m18-script-skip-when-forced` | `scripts/ci/rcm-ci.sh` | drops the `FORCED` refusal of the script-test decision | SK19 |
| `m18-script-skip-without-tool-probe` | `scripts/ci/rcm-ci.sh` | skips although dev's tool cannot read the new tail | SK34 |
| `m18-mutcheck-keeps-script-skip` | `scripts/ci/rcm-ci.sh` | drops `-u RCM_SKIP_SCRIPT_TESTS` from the mutcheck step | SK12 |
| `m18-script-paths-drop-the-plan-tool` | `scripts/ci/rcm-ci.sh` | removes the `'tools/ci_plan.py'` line of `SCRIPT_TEST_PATHS` | SK36 (G2 through any registered test that reads the tool), SK1 |
| `m18-ci-plan-script-tail-restarts-clock` | `tools/ci_plan.py` | `full_run_at` returns `posted` for the new tails | SK7, SK8 |
| `m18-conftest-skips-runs-always` | `tests/conftest.py` | the skip ignores `runs_always` | SK33 |
| `m18-conftest-knob-zero-is-on` | `tests/conftest.py` | `RCM_SKIP_SCRIPT_TESTS=0` counts as on | SK33 |
| `m18-guard-misses-checkout-reads` | `tests/conftest.py` | G2 never fails a test | SK36 |

## 8. 개인정보 점검

- 이 마일스톤은 스스로 `main` 에 릴리스하지 않는다. PR1 은 `dev` 로 간다. 나중의 릴리스 PR 이 이 변경을 싣고 가고 그 PR 의 개인정보 점검(main PR 규칙)이 그때 이것을 본다.
- 명세, PR 본문, 커밋, 주석, CHANGELOG 에는 기기, 호스트, 하류 프로젝트의 이름과 잡 번호를 쓰지 않는다. [빌드 머신], [오너 기기], [하류 프로젝트]로 쓴다. in 파일의 측정도 「잡 하나의 로그」라고만 적었고 번호가 없다.
- 기준 커밋의 `scripts/ci/rcm-ci.sh` 주석에는 기기를 부르는 말이 이미 있다(예: `scripts/ci/rcm-ci.sh:2`). 새 주석은 그런 이름을 더하지 않아야 한다.
- `monocsp` 는 레포 오너의 공개 로그인이다. 공개 레포의 주소와 함께 스크립트에 이미 있어서(`scripts/ci/rcm-ci.sh:178`, `scripts/ci/rcm-ci.sh:258`) 새로 드러나는 것이 아니다.
- in 파일이 준 것 밖의 운영 수치는 이 명세에 없다. 오너의 홈 아래 경로도 없다.

## 9. 위험

| 위험 | 어떻게 막나 |
|---|---|
| 등록한 시험이 `SCRIPT_TEST_PATHS` 밖의 파일에 의존하는데 건너뛰는 동안 초록이 된다 | G1(import)과 G2(읽기)가 그 의존을 더하는 실행을 빨갛게 만든다. 이미 아는 읽는 시험 15개는 예외다. 가드가 잡지 못한 최악의 경우에는 스크립트 시험이 다음에 돌 때나 7일 시계가 잡는다 |
| diff 가 보여 주지 못하는 변화: 판을 고정하지 않은 개발 의존성의 새 릴리스, 빌드 머신의 Python · git · bash | 7일 시계다. 2026-12-15 의 Rust 건너뛰기가 받아들인 것과 같다(`CONTRIBUTING.md:65-80`). 필요하면 `-f plan=full` 로 돌린다 |
| 시계가 Rust 시험과 스크립트 시험에 하나다: Rust 만 건너뛰거나 스크립트 시험만 건너뛴 실행은 시계를 새로 세지 않는다 | 모든 단계가 7일에 한 번은 돈다. 그 값으로 모든 단계를 도는 실행이 가끔 한 번 든다. `dev` 의 머지 실행은 base 가 `SHA` 와 같아서 이미 모든 것을 돈다 |
| 새 스크립트가 옛 dev 도구와 만나 dev 가 읽지 못하는 꼬리를 올린다 | 도구 확인이 거절한다(결정 781, SK34) |
| 이 명세보다 앞선 `dev` 에서 갈라진 옛 브랜치는 손잡이를 모르는데 상태는 건너뛰었다고 말한다 | 물려받은 시각이 더 오래됐을 뿐이고 더 새롭지는 않다(보수적). 행은 두지 않았다 |
| 오너가 다시 설치하기 전에는 건너뛰기가 켜지지 않는다. [빌드 머신]의 설치본이 이미 `dev` 보다 낡았을 수도 있다 | §6 #6 · #7, E1. 메인 세션의 답으로는 설치본이 2026-12-22 에 dev 판으로 다시 설치됐고 2026-12-23 에 #400 이 든 판으로 바뀌었다. Rust 건너뛰기는 살아 있다 |
| 아끼는 시간이 어림보다 작다(xdist 워커 사이의 쏠림, 늘 도는 15개, PR 마다 여러 번의 push) | §6 #8 이 운영 로그에서 잰다(읽기만). §3 M2 의 어림에는 상한이라고 적었다 |
| PR #400 과 `scripts/ci/rcm-ci.sh`, 틀의 상수에서 충돌한다 | #400 뒤에 머지한다(§5) |
| [빌드 머신]의 bash 3.2 | nameref 와 연관 배열을 쓰지 않는다. 목록은 비는 일이 없다(F27). 틀은 `/bin/bash` 로 돈다(`tests/test_rcm_ci_script.py:449`) |
| G2 가 잘못 잡는다(conftest 의 늦은 import, venv, `__pycache__`) | §4.4 의 제외 둘과 SK36 의 비교 경우 |

## 10. 요청서에 돌려줄 것

없다. 바깥에서 온 요청서가 없다.

## 11. 결정 표

결정 번호는 773 부터 786 까지다. 「오너 확인」 칸에서 추천은 이 명세가 권하는 대로 두고 머지로 승인된다는 뜻이다. ⛔ 는 오너가 보고 답해야 한다는 뜻이고 답 없이는 머지할 수 없다. 오너가 글자로 확정한 줄은 아직 없다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 773 | 건너뛰는 시험 | 등록한 파일 넷(`tests/test_rcm_ci_script.py` · `tests/test_rcm_ci_linux_m16.py` · `tests/test_rcm_ci_anonymous_m16.py` · `tests/test_rcm_ci_template.py`, 기준 커밋에서 570개)에서 `runs_always` 15개(레포를 훑는 둘, 진짜 conftest 로 자식 pytest 를 띄우는 열둘, LC47)를 뺀 555개. 문서 시험 `tests/test_docs_rcm_ci_linux_m16.py` 와 pools e2e 는 늘 돈다. 버린 안: 네 파일 통째(걸림에 `src` · `rust` · `tests/*.py` 가 들어 43개 중 1개만 건너뜀), 문서 시험과 pools e2e 까지(43개 중 4개) | ⛔ | 「스크립트 시험」 전체(약 1,600초)가 아니라 1,428초 이하 |
| 774 | 걸림 경로 | `SCRIPT_TEST_PATHS`: `scripts/ci` · `scripts/ci/*` · `tools/ci_plan.py` · `tests/conftest.py` · `pyproject.toml` · 등록한 파일 넷. `src/` · `CHANGELOG.md` · 문서 · 예시는 걸림이 아니다. 지난 60개 머지에서 코드가 바뀐 43개 중 27개(63%)가 건너뛴다 | ⛔ (773 과 함께) | — |
| 775 | 만들지 | 만든다. 건너뛸 PR 이 넷에 하나라는 문턱을 넘는다(63%) | ⛔ | — |
| 776 | 비교 기준 | Rust 와 같다: `origin/dev` 와의 merge base 이후 바뀐 파일, dev 끝 상태의 7일 시계. 버린 안: 가장 가까운 초록 조상(도구가 코드를 고친 조상의 상태를 묻지 않는다, 익명 읽기 예산) | 추천 | — |
| 777 | 어디서 정하나 | 설치된 스크립트가 정한다. 계획 도구의 네 줄은 그대로이고 도구는 새 꼬리 둘만 읽는다. 버린 안: 도구의 다섯째 줄(옛 설치본이 모든 판을 `full` 로 돈다), 설치본에만 둔 시험 목록 | 추천 | 「`tools/ci_plan.py` 의 판정 규칙을 바꾸는 일」(메인 세션의 말) → 판정 규칙은 그대로, 읽는 꼬리만 늘어난다 |
| 778 | 등록 · 예외 · 건너뛰는 법 | 파일 맨 위 표식 `pytest.mark.script_tests` 로 등록, 시험 표식 `pytest.mark.runs_always(reason=…)` 로 예외. 스크립트는 `RCM_SKIP_SCRIPT_TESTS=1` 만 환경으로 주고 `tests/conftest.py` 가 skip 표식을 단다. pytest 인자는 그대로다. 버린 안: 목록 파일, 시험 옮기기, `-m` · `--deselect` | 추천 | — |
| 779 | 가드 | G1(정적, 늘 도는 새 파일): 등록 파일이 목록에 있는지, 표준 라이브러리 · pytest · 등록 파일 밖을 들여오지 않는지, 목록이 `src` · 문서를 덮지 않는지. G2(`tests/conftest.py` 의 실행 중 가드): 등록 시험이 목록 밖 레포 경로를 열면 실패하고 고칠 길을 말한다. 버린 안: G1 만, 가드 없음 | 추천 | — |
| 780 | 상태 글과 시계 | 새 꼴 `· script tests skipped · last <T>` 와 `· rust, script tests skipped · last <T>`. Rust 만 건너뛴 꼴은 오늘 그대로. 시계는 하나(dev 끝 `since`). 버린 안: Rust 문법의 두 번째 꼬리(166자 > 139), 시계 둘 | 추천 | — |
| 781 | dev 도구 확인 | 건너뛰기 전에 dev 의 도구가 올릴 꼴을 읽는지 묻는다. 못 읽으면 돈다 | 추천 | — |
| 782 | 손잡이 | `RCM_CI_SCRIPT_TESTS=on` 이면 돈다(그 밖의 값은 자동). 시험 틀의 기본값. 프리셋 입력은 더하지 않는다 | 추천 | — |
| 783 | mutcheck | mutcheck 단계는 `env -u RCM_SKIP_RUST -u RCM_SKIP_SCRIPT_TESTS` | 추천 | — |
| 784 | diff 에 안 보이는 변화 | 의존성 새 판 · 빌드 머신의 Python · git · bash 는 7일 시계로만 막는다(2026-12-15 Rust 와 같다) | 추천 | — |
| 785 | 레인 | PR1 은 full: 필수 검사가 무엇을 건너뛸지 정하는 신뢰 경계다 | ⛔ | — |
| 786 | PR 과 순서 | PR 하나, PR #400 뒤에 머지, 머지 뒤 오너가 스크립트를 다시 설치한다 | 추천 | — |

### 11.1 오너에게 물을 것

결정 페이지에 올릴 질문은 셋이다. 페이지는 메인 세션이 쓴다. 질문 제목 끝의 괄호는 그 질문이 걸린 결정 번호다. 선택지마다 화살표 뒤가 그 선택의 결과다.

**Q1. 어떤 시험을 건너뛰고, 무엇이 바뀌면 다시 돌까? (773 · 774)**
- 까닭: 네 파일의 시험 시간은 약 1,600초(전체의 약 5분의 1, 한 번의 로컬 실행). 그 가운데 15개는 레포 전체나 `src/` 를 읽는다(§3.4). 지난 60개 머지로 잰 건너뛰는 비율이 안마다 크게 다르다(§3 M4).
- a **(기본값)** 등록 파일 넷에서 15개를 뺀 555개, 걸림은 스크립트 · 도구 · conftest · pyproject · 그 네 파일 → 코드 PR 43개 중 27개(63%)가 건너뛴다. 아끼는 시간은 한 번에 1,428초 이하(15개의 시간은 아직 안 잼).
- b 15개도 건너뛰고 걸림에 `src` · `rust` · `tests/*.py` · `tests/doc_readers.txt` 를 더한다 → 43개 중 1개(2%). 사실상 기능이 없다.
- c 문서 시험과 pools e2e 까지 건너뛰고 걸림에 `src` · 예시 · 문서를 더한다 → 43개 중 4개(9%).
- 바뀌는 것: a 는 `src/` 만 바뀐 PR 에서 스크립트 시험을 건너뛴다. 스크립트 시험은 `src/` 를 들여오지 않는다는 것을 가드가 매번 확인한다.

**Q2. 만들까? (775)**
- 까닭: 문턱은 「넷에 하나」였다. 잰 값은 63%(a 안).
- a **(기본값)** 만든다 → PR 하나, 머지 뒤 스크립트 재설치 한 번.
- b 안 만든다 → 이 명세는 측정 기록으로만 남는다.
- 바뀌는 것: a 는 `rcm/ci` 의 성공 글에 새 꼴 둘이 생긴다(옛 꼴은 그대로).

**Q3. PR1 의 레인 (785)**
- 까닭: 필수 검사가 무엇을 건너뛸지 정한다. DB · 와이어 · 동시성 · 웹은 건드리지 않는다.
- a **(기본값)** full → 검토 · 실행 검증 · 엣지 감사 · 틈 고치기까지. PR 이 자기 시험을 건너뛰게 만드는 길을 감사가 읽는다.
- b short → 검토 뒤 바로 머지. 더 빠르지만 그 공격 경로를 따로 읽는 단계가 없다.

아래 둘은 오너가 아니라 메인 세션이 읽기 전용으로 채울 바깥 사실이다.

| id | 무엇을 어떻게 읽나 | 지금 값 | 이 값에 의존하는 것 |
|---|---|---|---|
| E1 | [빌드 머신]의 설치본이 `dev` 보다 낡았는가 | 메인 세션의 답이다. 설치본은 2026-12-22 에 dev 판으로 다시 설치됐고 Rust 건너뛰기는 살아 있다. 그날의 전체 검사 로그에 `== rust runs · 사람이 전부 돌리라고 했다` 줄이 있었다. 2026-12-23 에는 #400(pytest 워커 8개)이 `dev` 에 머지됐고 설치본도 그 판으로 바뀌었다 | §9 의 재설치 위험과 §6 의 #6. M18 뒤의 재설치는 첫 재설치가 아니다 |
| E2 | 늘 도는 15개 시험의 소요 시간. §4.1 의 15개 노드에 `pytest --durations=0` 을 돌린다 | `—` | M2 의 상한 1,428초에서 뺄 값 |

## 12. 격리 반박에서 바뀐 것

이 판은 1판이고 명세 검증 라운드를 아직 돌지 않았다. 그래서 격리 반박의 표는 없다. 이 절에는 두 가지만 적는다. 시나리오 작성자의 표(`scenarios.md`)에서 바뀐 행, 그리고 메인 세션의 출발 입장이 코드와 맞지 않았던 곳이다.

### 12.1 시나리오 작성자 표에서 바뀐 것

「작성자의 Q1」처럼 적은 번호는 시나리오 작성자가 낸 질문의 번호이고 §11.1 의 Q1~Q3 과 다르다.

| 행 | 작성자의 표 | 이 판 | 까닭 |
|---|---|---|---|
| SK2 | 도우미 `tests/test_e2e_worker.py` · `tests/gitrepo.py` 와 문서 시험 · pools e2e 를 걸림으로 두었다 | 등록한 파일 넷만 걸림이다. 도우미는 SK29 로 옮겼다(건너뛴다) | 등록한 파일은 그 가운데 어느 것도 들여오지 않는다(§3.4) |
| SK3 | `tests/doc_readers.txt`, `tests/test_web_browser.py` 의 `CHROME_NAMES`, mutcheck 의 `LM`/`AM`/`PM`/`QM` 항목을 걸림으로 두었다 | `tests/conftest.py` 만 본다. 나머지는 SK28 에 있다(건너뛴다) | 그것들을 읽는 시험(cq12, LC47)이 `runs_always` 다. 변이는 경로와 시험 파일로 고른다(F24) |
| SK4 | 틀을 거쳐 「깨진 문서가 실행을 빨갛게 만든다」를 보았다 | G1 이 문서 시험, pools e2e, 그 밖의 읽는 시험이 등록되지 않았음을 잠근다 | 틀의 pytest 는 대역이다. 관찰할 수 있는 것은 「등록되지 않았다」다 |
| SK5 | 레포를 훑는 경우 셋 (a)(b)(c) | 한 행이다. 예외 15개 노드가 `runs_always` 를 달고 있다 | 훑는 시험은 그대로 남아 (a)(b)(c) 를 계속 잡는다 |
| SK8 | 시각이 둘이고 `since` 는 가장 오래된 것 | 설명 하나에 시각 하나다. 시각이 둘이면 맞는 꼴이 아니다 | 결정 780(시계 하나) |
| SK9 | 자른 글이 「맞는 UTF-8」인지도 보았다 | 그 절반을 뺐다 | 흔들린 시험의 이름에 대한 오늘의 동작이고 이 명세가 바꾸지 않는다. 시계는 79번째 바이트에서 끝난다(M5) |
| SK10 | 중계 장치(`tests/test_ci_relay_linux_m16.py`) | 도구의 `verdict()` 만 | 중계 코드는 바뀌지 않는다. 바뀌는 것은 중계가 싣는 요약의 낱말뿐이다 |
| SK11 | (a) 와 (b) 가 한 행 | (a) 는 SK11 로 남고 (b) 는 새 SK34 다 | 한 행에 관찰할 결과 하나 |
| SK12 | 건너뛴 실행에서 umask 변이가 죽는다 | mutcheck 단계의 환경에 손잡이가 없다 | 건너뛴 실행에서는 등록한 파일의 변이가 하나도 골라지지 않는다(M6). 이 성질이 필요한 곳은 `mutcheck=on` 이다 |
| SK14 | 경우 넷. 「목록의 줄이 없는 파일을 가리킨다」와 「개수가 줄지 않았는데 건너뛰었다고 말한다」가 들어 있었다 | SK14(목록에 없는 등록 파일), SK35(밖의 것을 들여옴), SK36(실행 중 읽기), SK37(등록하지 않고 틀을 쓰는 파일) | 이 설계에는 목록 파일이 없다. 거짓 「건너뜀」은 시계를 더 오래되게 할 뿐이다(§4.6) |
| SK16 | GitHub 의 100개 쪽과 미래 시각도 보았다 | 함께 쓰는 시계의 기존 `DEV_UNSURE` 경우들과 `verdict` 의 규칙이 덮는다 | 시계 코드는 Rust 와 함께 쓴다. 경우는 한 번만 매개변수로 돌린다 |
| SK19 | 작성자의 Q6 이 열려 있었다 | `RCM_CI_SCRIPT_TESTS=on` 을 더했다 | 결정 782 |
| SK25 | 가장 느린 시험의 표 | 인자가 건너뛰지 않은 `full` 실행과 바이트까지 같다 | SK13 과 그 표가 바뀌지 않게 하는 성질이다 |
| SK28 | (live) pytest 단계의 길이, 통과 기준 없음 | 단위 행이다. 길이는 §6 #8 이 잰다(운영 로그, 읽기만). 실행 검증은 통과 기준이 있는 SK39 다 | 행에는 관찰할 수 있는 결과가 있어야 한다 |
| SK29 | 정하지 않았다(작성자의 Q1) | 건너뛴다. 결정 773 · 774(⛔)가 정한다 | 잰 건너뛰는 비율 |
| SK30 | 정하지 않았다(작성자의 Q2) | 돈다(merge base) | 결정 776 |
| SK31, SK32 | — | 쓰지 않는다 | 작성자의 ID 가 그대로 남도록 번호를 비워 둔다 |

### 12.2 메인 세션의 출발 입장과 달랐던 곳

메인 세션이 in 파일 §4 에 적은 출발 입장을 코드와 맞춰 보았다. 맞지 않은 곳은 아래와 같다.

- 걸림 경로에 예시와 `CONTRIBUTING.md` 를 넣을 필요가 없다. 등록한 시험 가운데 그것을 읽는 시험이 없다(F21).
- `tests/doc_readers.txt` 와 `tests/test_web_browser.py` 는 걸림 경로가 아니다. 그것을 읽는 cq12 와 LC47 이 예외다.
- 시나리오 작성자의 목록에는 진짜 자식 pytest 를 띄우는 시험 12개가 빠져 있었다. 이 시험들은 conftest 를 거쳐 `src/` 를 읽어 들인다(F22). 그래서 건너뛰지 않고 남긴다.
- `tests/test_rcm_ci_template.py` 가 등록한 파일에 든다. 틀만 쓰는 파일이다.
- 예외 15개는 늘 도는 파일로 옮기는 것보다 시험마다 표식을 다는 쪽이 작다. 노드 이름이 바뀌지 않고 `scripts/mutcheck.py:33117` 의 항목 `LM + "test_lc47_…"` 도 그대로다. 두 방식 모두 §4.4 로 똑같이 지킬 수 있다.
- 메인 세션은 이 일을 «`tools/ci_plan.py` 의 판정 규칙을 바꾸는 일» 이라고 했다. 판정 규칙은 그대로이고 도구가 읽는 꼬리만 는다(결정 777).

## 13. 구현하며 바뀐 것 (Changed while implementing)

명세가 승인된 뒤 메인 세션만 이 절을 채운다.
