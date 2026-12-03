# M5y 작업 명세: 네이티브 Windows 워커와 클라이언트

> 이 문서는 M5y 의 작업 명세 4판이다. 1판은 커밋 `a38647215774f91a4ae258302ae1a3ed45cfe8cb` 이고 2판은 커밋
> `159a378c88eb0a892908daf3269afbb2ba74cef2` 이다. 3판은 2라운드 격리 반박의 지적과 오너가 2026-12-03 에 결정 페이지에서 고른
> 답(말 5), 오너의 새 말(말 6)을 반영했다. 3판은 커밋하지 않았고 sha256 이
> `af5f8c78ec3cd5bb8cb30b1b92608394d2d0dc591a52321c6ae7699dbe861c9e` 인 글이다. 4판은 3라운드와 4라운드 격리 반박의 지적과
> 오너의 답(말 7)을 반영했다(§12). M5y 는 rcm 의 워커와 클라이언트를 WSL(Windows 안에서 리눅스를 돌리는 기능) 없이 Windows
> 에서 바로 돌게 하는 마일스톤이다.
>
> 출처는 2026-12-03 오너의 말이다. 원문을 그대로 옮긴다. 본문에서는 아래 번호를 써서 「말 1」, 「답 2」처럼 부른다.
>
> 1. 「자 이 rcm에서 어떤프로젝트인지 분석하고 이거를 다른 컴퓨터에서 연결이 되어서 이 컴퓨터가 rcm ci게이트 들어오면 역할받아서 돌릴 수 있도록 환경을 만들려고 해 무슨말인지 분석해서 적용해봐 그리고 windows에 맞게 프로젝트가 짜여져있진않을거야 windows에도 맞게 잘 적용해야하는 내용들을 수정해서 dev main에 올리면 돼」
> 2. 두 물음의 답: 실행 환경 「둘 다, WSL2 먼저」, 돌릴 잡 「rcm-ci의 리눅스 검사 추가」.
> 3. 「우선 내가 대답한 작업이 되게 방대하니까, 이거를 명확하게 어떻게 작업할건지 따로 네가 작업진행표를 작성해두고 거기에 체크해가면서 작업하고 병렬로 진행할 수 있으면 최대한 멀티에이전트로 병렬로 진행해」
> 4. 「아 참 근데 이 메인워크트리는 데브브랜치 바라보고 작업하는게 가장 맞아보이고, 네가 멀티에이전트로 작업할때는 워크트리와 브랜치 만들면서 작업하고 다하면 삭제하는거 알지?」
> 5. 결정 페이지의 답(2026-12-03, 메모 없음): Q1 = b, Q2 = a, Q3 = b, Q4 = a, Q5 = a, Q6 = a. 오너가 고른 선택지의 글은 §11 의 「오너의 답」 표에 있다.
> 6. 「일단 대답 다 했고, 다음번에 다른 컴퓨터에서 이걸 윈도우에서 실행하면 자동으로 다 설정되도록 해야해 이해했어? 설치되듯이 말이야」
> 7. 결정 480 · 481 · 487 을 물은 질문의 답(2026-12-03): 「다 추천대로」.
>
> 같은 요청의 다른 절반인 WSL2 워커와 리눅스 검사는 이 명세에 들어 있지 않다. 다른 브랜치에서 진행한다.
>
> 여섯 질문에 오너가 모두 답했다(말 5). 이 답으로 결정 448 · 451 · 453 · 468 · 471 · 472 · 473 이 확정됐다. 질문 1 과 질문 3
> 의 답은 이 계획의 기본값과 달랐다. 그래서 §4.8 을 다시 쓰고 §4.11 을 더했다. §4.12 는 말 6 때문에 더했다.
>
> 결정 480 · 481 · 487 도 오너가 답해서 확정됐다(말 7). 답을 기다리는 ⛔ 행은 없다. §11 에서 「추천」으로 적은 나머지 행은
> 오너가 하나씩 확인하지 않았다. 그 행은 이 명세 PR 의 머지로 승인된다. 본문의 「질문 1」부터 「질문 6」까지는 §11 「오너의
> 답」 표의 번호다.
>
> 결정 번호는 447 부터 487 까지 쓴다. 시나리오 접두어는 `NW` 다.
>
> 코드 핀은 `76865c5f8d61f9e30c1fdde2da66d63e4c0ebd02` 다(origin/dev, v0.15.1). 이 문서의 파일:줄은 모두 이 커밋 기준이다.

## 0. 한 줄

Windows 11 에서 WSL 없이 `rcm worker` 와 클라이언트 명령을 쓸 수 있게 한다. 코디네이터(`rcm serve`)와 Rust 워커는 계속 macOS
와 Linux 전용이다. 워커가 서버와 요청자에게 하는 약속은 셋이다. 거짓 성공을 내지 않는다. 되돌릴 수 없는 잡을 두 번 돌리지
않는다. 취소하면 자식 프로세스까지 끝낸다. 이 약속은 그대로 지키고 OS 수단만 바꾼다. 워커는 아무도 로그인하지 않아도
컴퓨터가 켜지면 뜨고(PR6) 서버가 새 버전이 되면 스스로 따라간다(PR8). 새 컴퓨터에서는 한 줄을 실행하면 설치와 짝짓기와 자동
시작까지 된다(PR9). 구현 PR 은 아홉 개다. PR7 이 열기 전까지 Windows 는 지금처럼 한 줄을 찍고 종료 2 로 거절한다.

## 1. 출처와 오너 결정

| 원하는 것 | 요청의 말 | 이 계획이 정하는 것 |
|---|---|---|
| Windows 컴퓨터가 게이트 잡을 받아 돌린다 | 말 1 「이 컴퓨터가 rcm ci게이트 들어오면 역할받아서 돌릴 수 있도록」 | 워커: PR2 ~ PR7 |
| 프로젝트를 Windows 에 맞게 고친다 | 말 1 「windows에도 맞게 잘 적용해야하는 내용들을 수정해서」 | 파일 · 프로세스 · 비밀 · 표본 · 자동 시작(§4) |
| 네이티브를 따로 한다 | 답 2 「둘 다, WSL2 먼저」 | 이 명세. 결정 447 |
| 진행표 · 병렬 | 말 3 | §6 체크리스트. 물결 2 는 PR 다섯 개를 동시에 |
| 작업마다 워크트리 | 말 4 | PR 하나에 브랜치 하나 · 워크트리 하나. 머지 뒤 지운다 |
| dev · main 에 올린다 | 말 1 「dev main에 올리면 돼」 | PR9 뒤 릴리스. 버전은 메인 세션이 정한다 |
| 로그인 없이 켜진다 | 말 5 Q1 = b 「로그인하지 않아도 부팅하면 켜진다. 등록할 때 관리자 권한이 필요합니다. 화면이 필요한 시험은 못 돌 수 있습니다.」 | §4.8 · PR6. 결정 468 · 474 ~ 476 |
| 서버 버전을 따라간다 | 말 5 Q3 = b 「자동으로 따라가게 만든다. PR 하나가 늘고 그 부분을 새로 계획합니다.」 | §4.11 · PR8. 결정 471 · 477 ~ 480 |
| 다른 컴퓨터에서 설치되듯이 | 말 6 「실행하면 자동으로 다 설정되도록」 「설치되듯이 말이야」 | §4.12 · PR9. 결정 481 ~ 483 · 485 · 486 |

확정된 것은 결정 447 의 방향(답 2)과 말 5 의 여섯 답과 말 7 의 답이다. 나머지는 모두 §11 에 있다.

이 계획이 앞선 결정에 하는 일은 셋으로 나뉜다.

- **뒤집는 것.** `PLAN.md:36` 의 「Windows 는 범위 밖으로 명시한다」와 결정 381(`docs/m5u-workplan.md:1302`)이다.
- **좁히는 것.** 둘이다. 하나는 결정 396 의 「네이티브 Windows 는 안 된다」(`docs/m5w-workplan.md:717`)이다. 다른 하나는 서버 버전이 오르면 워커와 클라이언트가 그 버전을 따라가는 기능을 Windows 에서 끈 결정 172(`docs/m5q-workplan.md:1033` 「Windows · 따라가기 꺼짐(`os.name != "posix"`). 클라이언트 자체가 이미 POSIX 전용이다」)이다. 이 계획은 결정 172 를 POSIX 도 Windows 도 아닌 OS 에서만 끄는 것으로 좁힌다. 결정 172 의 이유였던 「클라이언트가 POSIX 전용」은 PR7 이 없앤다. 좁히는 근거는 질문 3 의 답 b 이고 새 규칙은 결정 477 · 480 이다.
- **그대로 두는 것.** 따라가기의 나머지 규칙(결정 149 ~ 171)을 그대로 쓴다. `rcm setup` 은 지금처럼 자동 시작을 등록하지 않는다(`setup.py:11-12`, 결정 475). 짝짓기 코드는 인자로 받지 않는다(PI17, `setup.py:1253`).

### 1.1 「네이티브 Windows 안 됨」을 말하거나 잠그는 곳

아래 표에서 할 일에 PR8 을 적은 두 행은 PR8 이 다루고 나머지는 모두 PR7 이 다룬다. PR7 이 머지되기 전에는 지금 문장이 사실이다.

| 종류 | 자리 | 할 일 |
|---|---|---|
| 코드 | `src/remote_ci_monitor/cli.py:14-25`(import 관문) · `:148-153`(`NATIVE_WINDOWS_HINT`) | 명령별 관문으로 바꾼다(§4.10) |
| 코드 | `src/remote_ci_monitor/cli.py:4050-4062`(`init worker --service-file`) | Windows 면 `rcm setup --role worker` 를 가리키는 한 줄 · 종료 2 |
| 코드 | `src/remote_ci_monitor/cli.py:5320-5330`(`_worker_follow_policy`) · `cli.py:5613` · `cli.py:7197` · `src/remote_ci_monitor/follow.py:48-51, 113-118, 898-903, 953, 1036, 1305, 1486` | PR8 이 Windows 에서도 따라가게 고친다(§4.11) |
| 패키지 | `pyproject.toml:25-26` classifiers | Windows 줄을 더한다 |
| 문서 | `PLAN.md:36` · `README.md:43-44` · `README.ko.md:45-46` · `docs/usage.md:369-427` · `docs/usage.ko.md:355-413` · `docs/configuration.md:2800-2801` · `docs/acceptance/plan-conformance-checklist.md:15` | 새 동작으로 |
| 얼린 명세 · 이력 | `docs/m4-workplan.md:89` · `docs/m4-test-scenarios-b.md:126` · `docs/m5q-workplan.md:98, 810, 1033` · `docs/m5u-workplan.md:132, 160, 1302, 1501` · `docs/m5w-workplan.md:50, 88, 137, 717` · `docs/m5tb-workplan.md:200` · `docs/m5t-workplan.md:127, 584` · `CHANGELOG.md:598-601, 3055` | 고치지 않는다. 결정 447 이 대신한다 |
| 시험 | `tests/test_windows_wsl_hints.py:36-39, 93-123, 126-128` | 명령별 거절로 일부러 고친다 |
| 시험 | `tests/test_docs_windows_wsl.py` 의 `test_ww4_usage_windows_section_quotes_the_native_windows_line_from_the_code` · `test_ww4_the_native_windows_line_names_the_section_that_exists` · `test_ww5_readme_out_of_scope_sentence_links_the_windows_section` | 새 절 · 새 문장으로 |
| 시험 | `tests/test_packaging.py:139-142`(`test_classifiers_do_not_claim_windows`) | 뒤집는다 |
| 시험 | `tests/test_cli_init_worker.py:332-339` | 새 문장으로 |
| 시험 | `tests/test_follow_cli.py:959-962` · `tests/test_follow_rules.py:858-860` | PR8: 「지원하지 않는 OS」의 예를 `nt` 에서 다른 이름으로 바꾸고 `nt` 가 따라가는 시험을 더한다. 단언은 그대로 |
| 변이 | `ww1-native-windows-not-refused`(`scripts/mutcheck.py:4984-4994`, 목록 `:70`) | 새 관문의 변이로 바꾼다 |

## 2. 범위

rcm 이 하는 일은 다음 다섯이다.

- Windows 11 에서 네이티브로 도는 `rcm worker` 를 만든다. 등록, 잡 실행, 취소, 시한, 재시작 판정, 로그, 산출물, 짝짓기, `--check` 가 여기에 든다.
- Windows 에서 네이티브로 도는 클라이언트를 만든다. `docs/commands.md` 의 클라이언트 명령이 대상이다.
- `rcm setup --role worker|client` 와 `rcm doctor` 를 Windows 에서 쓸 수 있게 하고 자동 시작 파일을 만든다. 그 파일은 컴퓨터가 부팅할 때 로그인 없이 워커를 띄운다.
- Windows 의 워커와 클라이언트가 서버 버전을 따라가게 한다.
- 새 Windows 11 컴퓨터에서 한 번 실행하면 설치, 짝짓기, 자동 시작, 확인까지 하는 스크립트를 둔다.

rcm 이 하지 않는 일은 다음과 같다.

- 코디네이터 명령과 `implementation = "rust"` 는 지원하지 않는다. 한 줄을 찍고 종료 2 로 끝난다. 거절하는 명령의 목록은 §4.10 에 있다.
- Windows 서비스(SCM)로 등록하지 않고 MSI 나 winget 설치 파일도 만들지 않는다. rcm 을 winget 에 올리지 않는다는 말이다. 설치 스크립트(§4.12)는 winget 을 쓴다.
- ARM64 Windows, Windows 10, Windows Server 에서는 확인하지 않는다. 값은 `—` 이고 그 기기에서 §7.4 를 돌려야 알 수 있다.
- `rcm-ci` 프리셋을 Windows 에서 돌게 만들지 않는다. 프리셋이 `sh` 나 `bash` 를 요구하면 그 도구가 있는 Windows 만 그 잡을 할 수 있다.
- 부팅할 때 뜬 워커에서 화면이 필요한 시험을 돌게 만들지 않는다. 질문 1 의 답이 받아들인 제한이다.
- 지우는 프로그램(언인스톨러)은 만들지 않는다. 지우는 줄을 문서에 적는다.
- Microsoft Store 판 Python 은 지원하지 않는다(결정 486).

오너는 여섯 질문과 결정 480 · 481 · 487 을 물은 질문에 모두 답했다. 오너에게 남은 일은 넷이다.

- PR6 · PR7 · PR9 를 확인할 때 뜨는 관리자 승인 창(UAC)을 승인한다. 그 확인에 필요한 다시 시작, 로그오프, 종료 뒤 켜기도 한다(§7.4).
- 코디네이터를 새 판으로 올린다(§6 23).
- 새 컴퓨터에서 설치 한 줄을 실행한다(§4.12).
- 짝짓기 코드를 한 번 친다. 코디네이터 쪽 사람만 할 수 있는 일이다.

하위 프로젝트가 할 일은 없다.

얼린 계약에 주는 영향은 아래 표와 같다.

| 계약 | 바뀜 |
|---|---|
| `schema_version`(1) · DB 버전(27) · 마이그레이션 | 없음 |
| 워커 프로토콜(2) · 건강 기능 키 · `summary_code` · `GET /client/…` | 없음. 따라가기는 지금의 health 와 wheel 을 그대로 쓴다 |
| `/api/status` · 잡 JSON | 키는 그대로. 값이 넓어진다: 호스트 `os = "windows"`, 호스트 `load = null`, `exit_code` 가 2147483648 ~ 4294967295 일 수 있다 |
| 종료 코드 | 없음. Windows 에서 지원하지 않는 명령은 지금처럼 2 |
| CLI 명령 · 플래그 | 새 것 없음. 설치 도구는 `rcm` 하위 명령이 아니라 `examples/windows/rcm-native-worker.ps1` 과 `python -m remote_ci_monitor.worker_install` 이다 |
| 설정 키 | 없음 |
| `proc.json`(워커 로컬) | `start` 값의 새 꼴 `win:<숫자>` |
| 앞단과 자식의 넘기기(한 PC 안, §4.11) | 새 것: 환경 변수 `RCM_HOP_HANDLE` 과 파이프로 가는 JSON `{"v": 1, "argv": […], "env": {…}}`. 앞단은 설치본이라 오래 안 바뀌므로 `v` 1 의 꼴은 PR8 머지 뒤 얼린다 |

knock 은 이 컴퓨터가 보인 코드를 코디네이터의 웹에 쳐서 짝짓는 방식이다. knock 이 싣는 `os` 값은 닫힌 목록
`macos · linux · wsl · other`(`core/knock.py:53`)에서만 고른다. Windows 는 `other` 로 간다(`core/setup.py:191-197`). wire 를
바꾸지 않으려고 이 목록을 그대로 둔다.

## 3. 실측과 코드 제약

잰 기기는 하나다. Windows 11 Pro 에 Python 3.12.10 과 Git for Windows 가 깔려 있다. 2판은 M1 ~ M9 를 잰 이 PC 의 빌드를
22631 로 적었다. M10 ~ M19 를 잰 날의 빌드는 26200 이다(`sys.getwindowsversion()`). M10 ~ M19 는 관리자 권한 없이 쟀고 작업
스케줄러에 아무것도 등록하지 않았다. 여기까지는 시험이 스스로 띄운 프로세스와 자기 폴더만 썼다. M20 ~ M22 는 3라운드 뒤에
메인 세션이 쟀다. 코드 줄은 고정 sha 기준이고 폴더를 적지 않은 파일은 `src/remote_ci_monitor/` 아래에 있다.

이 명세가 쓰는 낱말을 먼저 풀어 둔다.

- **잡 트리.** 잡의 명령과 그 명령이 띄운 자식, 손자 프로세스 전부다.
- **Job Object.** Windows 커널이 프로세스 여럿을 한 묶음으로 다루는 기능이다. `KILL_ON_JOB_CLOSE` 를 켜 두면 묶음의 핸들이 모두 닫힐 때 커널이 안의 프로세스를 끝낸다. 활성 수는 그 묶음 안에 살아 있는 프로세스 수다.
- **Ctrl-Break.** Windows 콘솔로 보내는 멈춤 신호다. Python 은 이것을 SIGBREAK 로 받는다.
- **고아 판정.** 워커가 다시 뜰 때 앞 프로세스가 남긴 잡의 프로세스가 사라졌는지 보는 일이다. 결과는 「확인됨」이거나 「모름」이다.
- **표식 잡과 그룹 홀드.** 표식 잡은 프리셋이 `irreversible` 로 선언한 되돌릴 수 없는 잡이다. 그 잡이 끊기면 같은 그룹의 다음 잡은 `rcm release-hold` 로 풀 때까지 `queued` 로 기다린다. 이 기다림이 그룹 홀드다.
- **DACL 과 SDDL.** DACL 은 누가 파일에 접근할 수 있는지 적은 허용 목록이고 SDDL 은 그 목록을 글자로 적은 꼴이다. 목록은 계정을 SID 라는 식별자로 적는다.
- **재분석 지점.** 정션과 심링크를 함께 부르는 Windows 의 이름이다. 정션은 다른 폴더를 가리키는 폴더 링크다.
- **지킴이.** 자동 시작이 띄우는 프로세스다. 워커를 띄우고 워커가 죽으면 다시 띄운다.
- **wire.** 서버가 클라이언트나 워커와 주고받는 요청과 응답의 꼴이다.
- **세션 0.** Windows 가 로그인과 상관없이 서비스를 돌리는 세션이다. 화면이 없다.
- **S4U.** 작업 스케줄러가 어떤 계정으로 작업을 띄우되 그 계정의 암호를 저장하지 않는 방식이다. `schtasks /Create /?` 는 `/NP` 를 「No password is stored. The task runs non-interactively as the given user. Only local resources are available.」라고 설명한다.
- **앞단.** 서버 버전을 따라갈 때 남아서 자식을 기다리는 설치본 프로세스다. 설치본은 그 컴퓨터에 설치된 rcm 이다.
- **UAC.** Windows 가 관리자 권한을 줄지 묻는 창이다.

### 3.1 코드

| # | 사실 | 설계에 주는 것 |
|---|---|---|
| F1 | Windows 에서 import 가 안 되는 패키지 모듈은 넷(잼): `cli`(관문, 종료 2), `submissions.py:28` · `remote_worker.py:27`(`import fcntl`), `pair_state.py:329`(기본 인자 `os.geteuid`) | PR2 · PR3 이 먼저 import 를 연다 |
| F2 | 잡은 `runner.py:466-474` 한 자리에서 `start_new_session=True` 로 뜬다. 신호 자리 일곱: `runner.py:564, 583, 627, 645, 649, 690, 697`. 그중 `:583, :627, :649, :697` 이 `signal.SIGKILL` 을 쓰고 Windows 에는 그 이름이 없다(M1) | §4.2 |
| F3 | 그룹 확인은 `killpg(pgid, 0)`(`runner.py:665-672`). 표식 잡은 감독자 아래에서 돈다(`runner.py:451`). `job_supervisor.py` 는 POSIX 전용 | §4.2, 결정 453 |
| F4 | 신원 `start` 는 `linux:` · `ps:` 만 유효하다(`remote_worker.py:1288`). `judge_orphan`(`remote_worker.py:1429-1509`): `proc.json` 없음 → 확인됨, `start` 다름 → 확인됨(pid 재사용), 신호를 못 보냄 → 몫 안에 사라졌으면 확인됨, 아니면 모름 | §4.3 |
| F5 | 세션 잠금은 `flock`(`remote_worker.py:1383-1396`). 세션 폴더를 지울 때 잠금 fd 가 열려 있다(`prepare_sessions` `:2145`, `_drop_own_session` `:2196`, `_settle_reported` `:2207`) | Windows 는 공유 삭제 핸들(M3 · M3a) |
| F6 | 폴더 fsync 는 폴더를 열어야 한다(`remote_worker.py:1350`, `pair_state.py:522`). Windows 는 `PermissionError`(M3) | Windows 는 하지 않고 오류로 세지 않는다 |
| F7 | 등록은 워커 버전이 서버와 글자까지 같아야 한다(`remote_workers.py:685`, 아니면 409). 따라가지 않는 워커는 서버를 올릴 때마다 종료 2 로 멈춘다. 버전이 섞일 수 있는 것은 클라이언트뿐이다 | §4.11, NW27 · NW28 · NW96 |
| F8 | 종료 코드 요약은 절댓값 2^31 미만만 읽는다(`core/outcome.py:408-413`). 3221225477 을 넣으면 `exit ?` 가 나온다(잼). 서버는 정수면 받는다(`remote_workers.py:1452-1454`) | 결정 455 |
| F9 | 비밀 파일 검사는 POSIX 모드 비트다(`config.py:1735-1739`, 부르는 곳 `:1719, :1765, :2075`). Windows 의 모드는 늘 `0o100666` 이라 **늘 거절**한다. 쓰는 곳: `cli.py:3917-3929`, `setup.py:2032-2060`, `submissions.py:84-98`, `pair_state.py:491-526`. 짝짓기 상태 파일은 읽을 때도 uid 와 0600 을 본다(`pair_state.py:153-189`) | §4.6 |
| F10 | `pair_state.py:506-511` 은 `O_BINARY` 없이 연 fd 에 `os.write` 한다. Windows 는 `\n` 을 `\r\n` 로 바꾼다(M3). `fdopen(fd, "wb")` 길은 안 바꾼다 | PR3 이 플래그를 더한다 |
| F11 | `hostsample.py:206` `os.geteuid()` 때문에 호스트 사실이 `AttributeError` 로 죽는다(잼). `hardware_id` 는 None(잼). `sample_once` 는 `unsupported platform`. 서버는 `os` 로 64 자 이하 아무 글이나 받는다(`capabilities.py:102-131`). 레인 2 이상은 표본이 없으면 `no_sample` 로 붙들린다(fail-closed, `core/admission.py`). load 는 없어도 된다 | §4.7 |
| F12 | 프로브도 `start_new_session` · `killpg` 다(`hostsample.py:256-283, 353-360`) | PR5 가 §4.2 의 도우미를 쓴다 |
| F13 | 잡 환경의 기본은 `("PATH", "HOME", "LANG")`(`core/model.py:214`) | 결정 457(M4) |
| F14 | 도구 찾기는 `shutil.which`(`runner.py:210-215`). `requires` 는 `/` 로 시작하는 것만 절대 경로다(`config.py:720-738`) | 결정 458. Windows 프리셋은 도구 이름만 적는다(문서) |
| F15 | 오류 문구의 경로 지우기는 `/…` 만 안다(`runner.py:41, 48-52`). 역슬래시 경로는 안 걸리고 그 문구는 공개 상태 JSON 에 실린다. 같은 식이 Rust 워커에도 있다(`rust/rcmw/src/runner.rs:239-241`, 시험 `tests/test_rust_runner_m5u.py:76`). 서버의 `_PATH_RE`(`server.py:423`)는 서버 자신의 오류 문구용이다 | 결정 484: Windows 워커에서만 더 지운다. macOS · Linux · Rust · 서버는 글자 그대로 |
| F16 | 풀기는 `materialize.py:142-163`, 목록 조립은 `:189-233`. 거절 종류는 닫힌 표(`core/outcome.py:108-118`, 모르면 `unreadable`). `os.path.commonpath` 는 `a:b` 에서 `ValueError` 를 내는데 아무도 안 잡는다 | §4.5 |
| F17 | 수집은 `O_DIRECTORY` · `O_NOFOLLOW` · `dir_fd` 를 쓴다(`collect.py:65-103`). Windows 에 없다(M1). `os.walk` 는 `collect.py:248` | §4.5 |
| F18 | 산출물 이름 검사(`core/artifacts.py:239-257`)는 `C:x` · 스트림 · 예약 이름을 안 막는다. 받는 쪽은 `apply.py` 와 `rcm shelf get`(`cli.py:2325-2362`)이다. Windows 에서 `os.path.join("W:\\ws", "C:evil.txt")` 는 `C:evil.txt` 다(잼). 폴더 밖 쓰기다 | §4.5. 공용 검사를 안 바꾸고 Windows 에서만 더 본다 |
| F19 | git 이 아닌 폴더의 목록은 `\` 경로다(`client.py:1025-1032`). `core/manifest.py:68` 이 거절한다. 모드는 `st_mode` 에서 온다(`client.py:1035-1046`, `core/snapshot.py:162-166`) | 결정 461(M5c) |
| F20 | git 호출은 `text=True` 에 인코딩이 없다(`gitops.py:146-174`, `client.py:994-1007`) | UTF-8 로 고정(M1) |
| F21 | `cli.py:664` `_print_json` 은 `ensure_ascii=False` | 결정 465(M6) |
| F22 | `core/render_text.py:478-488` 은 모르는 시간대면 UTC 로 떨어지는데 `:1337` 은 서버 시간대 이름을 그대로 찍는다. 이름이 틀린 시각이다. `cli.py:924-933` 은 로컬로 떨어진다 | 결정 466 |
| F23 | 워커의 멈춤 신호는 SIGINT · SIGTERM 만이다(`cli.py:5278-5298`) | SIGBREAK 을 더한다 |
| F24 | `setup.py:246-254` 는 `pwd`, `:267-278` 은 `os.getuid()`. `core/setup.py:826` `manager_of` 는 Windows 에서 None. 서비스 계약: 비정상 종료는 10 초(launchd) · 5 초(systemd) 뒤 다시 띄우고 종료 0 은 내려둔다(`cli.py:3994-4047`). setup 은 줄을 찍기만 하고 등록하지 않는다 | §4.8 |
| F25 | doctor 는 darwin 이 아니면 linux 안내를 준다(`doctor.py:2741, 2966`). `[[tools]]` 의 `install` 키는 `darwin` · `linux` · `any` 만(`config.py:1119`). `windows` 키를 거절하는 시험이 있다(`tests/test_doctor.py:417`) | 키를 더하지 않는다(결정 470) |
| F26 | 패키지에 `__main__.py` 가 없다. `cli.py` 끝에 `__main__` 줄이 있어 `python -m remote_ci_monitor.cli` 로 띄운다 | §4.8 |
| F27 | 일반 잡을 워커가 죽은 뒤 이어받는 길은 POSIX 에도 없다. m5tb W7(`docs/m5tb-workplan.md:606`): 고아로 돌다가 다음 프로세스가 멈추고 `lost`(`worker_restarted_without_job`)로 끝난다. 결정 253(`docs/m5t-workplan.md:1042`)은 워커가 죽을 때가 아니라 **연결이 끊길 때**의 규칙이다 | NW4 를 고쳤다(§12). 결정 451 |
| F28 | 워크스페이스는 잡 번호마다 따로다(`remote_worker.py:3348`). 못 지운 폴더는 시작할 때 `_sweep_workspaces`(`remote_worker.py:3794`)가 나이로 지운다 | NW17 을 고쳤다 |
| F29 | 마커는 끝의 `\r\n` 을 이미 지운다(`core/progress.py` `parse_marker`) | 시험으로 잠그기만 한다(NW19) |
| F30 | `rcm/ci` 는 macOS 맥미니에서만 돈다. `.github/workflows/ci.yml` 은 `workflow_dispatch` 만이고 ubuntu · macOS 뿐이다 | §7.3 |
| F31 | `tools/live_proc.py` 는 `ps` 와 POSIX 신호로 동작한다 | Windows 실기에는 다른 수단(§7.4) |
| F32 | 추적 도구는 조건이 상수가 아닌 `skipif` 를 「건너뜀」으로 세지 않는다(`tools/scenario_trace.py:240-261`). Windows 전용 시험의 태그는 `rcm/ci` 에서 추적을 통과하지만 **돌지는 않는다** | §7.3 에 따로 적는다 |
| F33 | git 의 시한 · Ctrl-C 처리는 `os.killpg` 가 있을 때만 그룹을 끝낸다(`gitops.py:146-174`). Windows 에서는 git 만 끝나고 ssh · credential helper 가 남는다. doctor 의 프로브도 `start_new_session` 에 기댄다(`doctor.py:292, 318`) | PR4 와 PR6 이 §4.2 의 도우미를 쓴다 |
| F34 | 따라가기는 **설치본을 안 건드린다**. 서버의 wheel 을 `~/.cache/rcm/clients/<sha256 앞 16자>/` 에 풀고(`follow.py:1239-1286`) 같은 인터프리터를 `-P -c BOOT` 로 다시 실행한다(`follow.py:1352-1388`). 최근 셋을 남긴다(`:75`) | 「도는 `.exe` 와 venv 를 못 덮는다」(M14)는 문제가 생기지 않는다. 되돌리기도 캐시에 있는 앞 버전이다 |
| F35 | 다시 실행은 어디서나 `execve` 인자로 주입된다(`follow.py:1360, 1395, 1465`, `cli.py:5137, 5189, 5338, 7197-7200`) | Windows 는 그 자리에 §4.11 의 함수를 넣는다. 규칙 코드는 안 바꾼다 |
| F36 | `os.execve` 는 Windows 에서 쓸 수 없다(M13) | 앞단이 남아 기다린다 |
| F37 | BOOT 는 `import fcntl` 을 `except OSError` 로만 감싼다(`follow.py:113-118`). Windows 의 `ImportError` 는 안 잡혀 트레이스백이 된다 | PR8: `.lock` 을 먼저 열고 `ImportError` 도 넘긴다. macOS 동작은 같다 |
| F38 | 캐시 권한 검사가 `os.geteuid` 다(`follow.py:898-903`, `:953`). Windows 에 그 이름이 없다(M1) | 결정 478 |
| F39 | 드레인: heartbeat 가 다른 서버 버전을 말하면 새 잡을 안 받고 받은 잡을 끝까지 돌려 보고한 뒤 다시 실행한다(`remote_worker.py:2951-3056`). 300 초 안의 재실행은 다시 드레인하지 않는다(`follow.py:74`, `remote_worker.py:2966-2983`) | 그대로 쓴다. POSIX 로 묶는 것은 `cli.py:5328` 한 줄이다 |
| F40 | `pair_state.writer_alive`(`pair_state.py:192-202`)가 `remote_worker._pid_alive`(`remote_worker.py:1296-1303`, `os.kill(pid, 0)`)를 부른다. 부르는 곳은 `rcm worker --check`(`cli.py:5430`)와 doctor(`doctor.py:1948`) | §4.3. PR2 가 맡는다 |
| F41 | `rcm worker --check` 의 `worker state` 행은 도는 워커가 남긴 상태 파일을 읽어 `the worker is registered with the verified coordinator` 라고 말한다(`cli.py:5424-5432`, `pair_state.py:253-300`) | 설치의 「됐다」 판정(결정 485) |
| F42 | setup 은 서비스 파일을 쓰고 등록 줄을 찍기만 한다(`setup.py:11-12`). Windows 는 `manager_of` 가 None 이라 서비스 파일이 없다(`core/setup.py:826-832`, `setup.py:1903-1918`) | PR6 이 관리자 종류 하나(작업 스케줄러)를 더한다 |
| F43 | macOS 와 Linux 의 워커 서비스도 **설치한 사람의 계정**으로 돈다(LaunchAgent · `systemctl --user`, `cli.py:3994-4047`). Linux 는 로그인 없이 돌도록 linger 줄을 먼저 찍는다(`setup.py:2182-2186`) | 결정 474 의 전례 |
| F44 | doctor 는 서비스의 PATH 로 도구를 잰다(`doctor.py:2160-2175`). Windows 작업에는 서비스 파일에 적힌 PATH 가 없다 | §4.8: 레지스트리의 시스템 · 사용자 PATH 로 잰다 |
| F45 | 릴리스의 `SHA256SUMS` 는 **`rcmw` 하나만** 적는다(v0.15.1 에서 봄, `.github/workflows/release.yml:184-188`). GitHub 릴리스 API 는 자산마다 `digest = "sha256:…"` 를 준다(v0.15.1 의 wheel 에서 봄) | 결정 482: API 의 digest 로 검사한다 |
| F46 | 같은 망에서 코디네이터를 찾는 것은 `--knock` 뿐이다(`setup.py:1196-1202`) | §4.12 의 `-Server` 와 `-Pair`, NW125 |

### 3.2 측정

| # | 잰 것 | 값 | 설계에 주는 것 |
|---|---|---|---|
| M1 | Python 에 없는 이름 · 기본값 | `killpg` `geteuid` `getuid` `getpgrp` `fchmod` `O_NOFOLLOW` `O_DIRECTORY` `O_NONBLOCK` `WIFEXITED` `SIGKILL` `SIGHUP` 없음. `start_new_session` 은 받고 무시. 기본 인코딩 cp949. `HOME` 없음 | §4.1 ~ §4.9 |
| M1a | `os.kill(pid, 0)` | 산 pid · 죽은 pid 모두 예외 없음. 산 자식은 살아남음. 신호 0 은 Windows 에서 `CTRL_C_EVENT` 다 | 살았는지 답을 안 주므로 쓰지 않는다 |
| M1b | venv 의 `python` | `Popen.pid` 와 자식의 `os.getpid()` 가 다르다(중간 실행 파일) | pid 하나가 아니라 트리로 다룬다 |
| M2 | Job Object(`KILL_ON_JOB_CLOSE`) + 멈춘 채 만들기 + 배정 + 재개 | 자식 · 손자 · `DETACHED_PROCESS` 손자까지 셋 다 들어감. `TerminateJobObject` 뒤 활성 수 0(0.0 ms), rc 1. 잡을 쥔 프로세스를 강제로 끝내면 트리가 2.3 ms 안에 사라짐. venv 를 거친 트리도 활성 수 5 → 0 | 결정 450 · 451 |
| M2a | 리더가 정상으로 끝난 뒤의 손자 | 잡 안에 살아 있고 활성 수에 보인다. `TerminateJobObject` 로 끝난다 | 결정 451 |
| M2b | Ctrl-Break 를 `CREATE_NEW_PROCESS_GROUP` 자식에게 | 워커에 콘솔이 있으면(숨은 콘솔 포함) 자식 · 손자에 닿고 0.05 초 안에 끝남. 처리기가 정한 종료 코드 유지. 처리기가 없으면 rc 3221225786(0xC000013A). 워커에 콘솔이 없으면 `OSError` winerror 6 이고 아무것도 안 감 | 결정 452 · 468 |
| M2c | 콘솔 전체(그룹 0)에 Ctrl-Break | 워커의 SIGBREAK 처리기가 불리고 **잡도 끝난다** | 결정 456 |
| M2d | 프로세스 신원 | 생성 시각(FILETIME)은 같은 프로세스에서 늘 같다. 죽은 pid 는 `OpenProcess` 오류 87. 끝났지만 핸들이 남은 pid 는 `WaitForSingleObject` 가 「끝남」이라고 답한다 | 결정 454 |
| M3 | 파일 | 보통 핸들이 열린 폴더를 `rmtree` 하면 `lock` 이 남음. 읽기 전용 파일이 남음. 읽는 중인 파일로 `os.replace` → WinError 5. 20 ms 마다 다시 하면 읽는 쪽이 닫을 때 됨(15 회, 0.31 초). 폴더 열기 → `PermissionError`. `O_BINARY` 없는 `os.write` 는 `\n` 을 `\r\n` 로 바꿈 | §4.3, §4.6 |
| M3a | 공유 삭제 핸들 + `msvcrt.locking` | 둘째 프로세스를 막음(errno 13). 쥔 프로세스를 강제로 끝내면 바로 풀림. 핸들이 열린 채 폴더가 지워짐. `LK_LOCK` 은 9.1 초 뒤 포기(errno 36) | 결정 454 |
| M4 | 실행 | `Popen` 은 자식 `env` 의 PATH 가 아니라 **부모의 PATH** 로 찾는다. 이름만 준 `.cmd` 는 `which` 는 찾고 `Popen` 은 `FileNotFoundError`. 절대 경로 `.cmd` 는 인자 · 종료 코드 그대로. `.sh` 는 WinError 193. `which` 는 PATH 에 없는 현재 폴더의 파일도 찾는다(`NoDefaultCurrentDirectoryInExePath` 가 없을 때). `SYSTEMROOT` 없는 자식은 소켓을 못 엶(WinError 10106) | 결정 457 · 458 |
| M4a | 종료 코드 | 0xC0000005 → `returncode` 3221225477. 7 → 7 | 결정 455 |
| M5 | 이름 | `a:b` → `ValueError`. `q?` → `OSError` 22. `trail.` 은 말없이 `trail`. `nul` 은 쓴 것이 사라짐. `con` · `nul.txt` · `aux.c` · `com1` 은 Windows 11 에서 됨. `Readme.md` 와 `readme.md` 는 말없이 한 파일(뒤의 내용). `LongPathsEnabled` = 0 에서 260 자 넘는 경로는 WinError 206, `\\?\` 접두사면 됨 | 결정 459 |
| M5a | 심링크 | 그 기기는 만들 수 있었다. 권한이 없을 때를 흉내 내면(`os.symlink` 가 1314 로 실패) `tarfile` 은 **오류 없이** 파일 링크를 복사본으로 만들고, 먼저 나온 폴더 링크는 아예 안 만든다 | 결정 460 |
| M5b | 정션 | `islink` 는 거짓이고 `os.walk(followlinks=False)` 가 **안으로 들어간다**. 부모 `rmtree` 는 대상 폴더를 안 건드린다 | §4.5 |
| M5c | git | 전역 `core.autocrlf=true` 면 clone 이 LF 스크립트를 CRLF 로 바꾼다. `-c core.autocrlf=false` 면 바이트 그대로. `git ls-files -s` 는 100755 인데 `st_mode` 는 `0o100666` | 결정 461 · 462 |
| M6 | 출력 · 시간대 | 파이프에 `—` → `UnicodeEncodeError`. `reconfigure(encoding="utf-8", errors="replace")` 로 해결. `ZoneInfo("Asia/Seoul")` → `ZoneInfoNotFoundError` | 결정 465 · 466 |
| M7 | ACL | 만들 때 준 DACL(나 · SYSTEM · Administrators, 상속 끊음)은 `os.replace` · `os.chmod` 뒤에도 남는다. `icacls` 로 Users · Everyone · Authenticated Users 에 읽기를 주면 SDDL 에 `BU` · `WD` · `AU` 로 보인다. `icacls <파일> /inheritance:r /grant:r *<내 SID>:F /remove:g *S-1-5-32-545 *S-1-1-0 *S-1-5-11` 이 그 셋을 지운다(종료 0, SDDL 로 확인). 소유자 권한(`OW`) 항목은 남는다 | 결정 463. `OW` 는 허용 |
| M8 | 호스트 값 | `GetSystemTimes`(커널 시간에 유휴 포함), `GlobalMemoryStatusEx`, `MachineGuid`(36 자), `platform.machine()` = `AMD64`, 릴리스 11 을 ctypes · `winreg` 로 읽음. `os.getloadavg` 없음 | 결정 467 |
| M9 | `pythonw` → 워커(`CREATE_NO_WINDOW`) → 잡 | Ctrl-Break 가 잡에 닿는다 | 결정 468 |
| M10 | 중첩 Job Object(메인 세션, `nested_job.py` 세 번). 바깥 `KILL_ON_JOB_CLOSE` 잡 안의 워커가 안쪽 잡을 만들고 강제로 끝난다 | 안쪽 자식 · 손자가 3.0 · 10.5 · 24.6 ms 에 끝났다. 바깥 잡의 다른 멤버는 살아 있었다 | §4.2, 지킴이 · 앞단 아래의 워커 |
| M11 | 비대화형 창 스테이션(세션 0 이 쓰는 종류, `WSF_VISIBLE` 꺼짐)에 콘솔 없는 `pythonw` 를 띄우고 그것이 `CREATE_NO_WINDOW` 로 워커를, 워커가 잡을 띄움. **세션 번호는 1 이었다** | Ctrl-Break 가 잡에 닿고 처리기가 정한 종료 코드 5, 남은 프로세스 0 | §4.8. 진짜 세션 0 은 B5 가 잰다 |
| M12 | 앞단 흉내(venv 의 `python`, 파이프로 다음 `argv` · `env` 를 넘김, 세 번 연달아) | 종료 코드 7 과 3221225477 이 그대로 나온다. 2 만 자 환경 값이 넘어간다. 한 번 갈아타는 데 71 ~ 152 ms(아홉 번). 앞단을 강제로 끝내면 자식과 그 잡 트리가 4.4 ms 안에 끝난다. 콘솔 전체의 Ctrl-Break 에 앞단은 남고 자식의 코드 5 를 돌려준다. Ctrl-C 는 재지 않았다 | 결정 477 |
| M13 | `os.execve`(Windows) 네 번 | 부모가 0.03 ~ 0.05 초 만에 끝나고 종료 코드는 자식의 7 이 아니라 3221225477. pid 도 다르다 | F36 |
| M14 | 파일이 열린 폴더의 이름 바꾸기 | 안의 파일을 누가 열고 있으면 WinError 5, 그 프로세스가 끝나면 된다. import 만 하고 핸들이 없으면 바뀐다. 도는 venv 의 `python.exe` 는 쓰기로 못 연다(errno 13) | 결정 478: 열린 `.lock` 이 「쓰는 중」 표시다 |
| M15 | 작업 XML 을 `TASK_VALIDATE_ONLY`(등록하지 않는 검사)로 | 통과: `BootTrigger` + `RegistrationTrigger` + `S4U` + `LeastPrivilege` + `RestartOnFailure` PT1M · 255, 한글 · 빈칸 · `&amp;` 가 든 경로, `UserId` 에 SID. 거절: 간격 PT10S(0x80041318), 우선순위 11(0x80041318), 날 `&`(0x8004131A). 검사 뒤 남은 작업 없음 | §4.8 의 XML, NW84 |
| M16 | 작업 정의의 기본값 | 우선순위 **7**(보통보다 낮음), 시간 제한 **PT72H**. 그 PC 는 빠른 시작이 켜져 있다(`HiberbootEnabled` = 1) | 결정 476, B9 |
| M17 | 새 컴퓨터의 준비물 | winget 1.29 가 `Python.Python.3.12`(3.12.10)와 사용자 범위의 `Git.Git` 을 찾는다(깔지는 않음). `WindowsApps` 의 `python3.exe` 는 빈 껍데기라 종료 9009. 사용자 `Path` 는 `REG_EXPAND_SZ` 이고 `%…%` 가 들어 있다 | 결정 482 · 483 |
| M18 | 관리자 권한 없이 작업이 있는지 보기 | `schtasks /Query` 는 없는 이름에 종료 1. `%SystemRoot%\System32\Tasks\<없는 이름>` 을 `os.stat` 하면 `FileNotFoundError` | §4.8 의 세 갈래 판정 |
| M19 | 터미널의 PATH 와 레지스트리의 PATH | 터미널 42 개, 레지스트리 19 개, 터미널에만 있는 것 23 개 | doctor 가 터미널 PATH 로 재면 없는 도구를 있다고 한다(NW86) |
| M20 | Windows 경로의 `token_file`(이 개발 PC, git 2.53.0.windows.2) | `gitops._credential_helper` 와 같은 방식의 셸 헬퍼에 빈칸과 역슬래시가 든 Windows 경로를 `shlex.quote` 로 넣고 `git credential fill` 을 부르면 토큰이 나온다. 앞 슬래시 경로도 같다 | §4.5: 헬퍼를 바꾸지 않는다 |
| M21 | GitHub 의 `releases/latest` 와 `releases/tags/v0.15.1` 을 토큰 없이 부름 | v0.15.1 의 wheel 과 `SHA256SUMS` 에 `digest` 가 `sha256:…` 꼴로 붙어 있다. `releases/tags/v0.15.1` 도 토큰 없이 답했고 wheel 에 `digest` 가 있다. 내려받아 설치하는 것은 아직 재지 않았다 | 결정 482 |
| M22 | 도는 venv 의 폴더 이름 바꾸기(Windows 11, Python 3.12) | venv 의 python 이 도는 동안에도 venv 폴더의 이름이 바뀌었다 | §4.12: 폴더 이름 바꾸기로는 도는 중인지 알 수 없다 |

### 3.3 재지 않은 것

| 값 | 무엇이 재나 |
|---|---|
| 다른 사용자 · 승격된 프로세스의 `OpenProcess` — `—`(접근 거부로 예상) | PR2 의 Windows 시험 |
| 심링크 권한이 진짜 없는 계정 — `—`(흉내만 냄) | PR4, 개발자 모드가 꺼진 계정에서 |
| Python 3.11.4 · 3.13 — `—` | 그 Python 으로 §7.3 의 시험 |
| 사람이 콘솔에서 친 Ctrl-C — `—`(숨은 콘솔 흉내로는 결론이 없었다) | NW11 실기 |
| 방화벽이 켜진 mDNS 찾기 — `—` | NW25 실기의 `rcm discover` |
| 방화벽을 켠 채 Windows 에서 `rcm setup --role worker --knock` 이 코디네이터에 보이는지 — `—` | PR7 |
| venv 의 워커와 그 실행기가 설치의 프로세스 조회에 보이는지, S4U 작업의 지킴이가 보통 창에서 보이는지 — `—` | PR9 |
| WSL2 안의 시험 서버에 Windows 가 붙는 길 — `—` | §7.4 준비 |
| 50 MB 로그를 흘리는 시간 — `—` | NW62 실기 |
| 빌드 데몬이 잡마다 꺼질 때 느려지는 양 — `—` | 그 도구로 두 번 돌려 재기 |

아래 B 표는 관리자 승인이 있어야 잴 수 있는 값이다. 값은 모두 `—` 다. PR6 이 `scripts/acceptance/m5y_boot_task.py` 로 시험용
이름의 작업을 등록해 재고 지운다. B15 는 재지 않는다. 결과는 PR6 본문에 싣는다. B1 · B2 · B3 · B4 · B8 · B16 가운데 하나라도
설계와 다르면 PR7 을 시작하지 않고 오너에게 묻는다. B10 은 `token_file` 이라는 다른 길이 있어 이 목록에 넣지 않는다. 다만
B10 에서 `token_file` 로도 비공개 저장소를 받지 못하면 헬퍼를 고치는 PR 을 PR7 앞에 둔다. 나머지가 설계와 다르면 메인 세션이
§13 에 적고 이어 간다. B6 에서 작업의 XML 을 읽지 못하거나 꼴만 다르다고 나오면, 또는 다른 관리자가 등록한 작업을 보통
창에서 읽지 못하면(B14) PR9 를 시작하기 전에 등록한 작업의 확인(§4.12)을 다시 설계한다. 둘째 계정이 없으면 B14 는 `—` 이고
문서의 「확인하지 못한 것」에 적는다.

| # | 값 | 재는 것(그대로 한다) | 승인 |
|---|---|---|---|
| B1 | S4U 등록 — `—` | setup 이 쓴 XML 을 관리자 창에서 `schtasks /Create /TN <시험 이름> /XML <파일>`. 종료 코드, 암호를 묻는지, UTF-16(BOM) 파일이 받아지는지 | UAC 1 회 |
| B2 | 작업의 신원 — `—` | 작업 안에서 `whoami /all` 과 `ProcessIdToSessionId`: SID 가 나인지, 승격됐는지, 세션 번호 | B1 과 같은 승인 |
| B3 | 작업의 환경 — `—` | 작업 안에서 `USERPROFILE` `LOCALAPPDATA` `TEMP` `PATH` 를 찍고 §4.8 의 레지스트리 PATH 와 견준다 | 같음 |
| B4 | 설정 읽기 — `—` | 작업 안에서 비공개 DACL 의 시험용 `worker.toml` 을 §4.6 의 검사로 읽는다 | 같음 |
| B5 | 세션 0 의 숨은 콘솔과 Ctrl-Break — `—` | M11 과 같은 사슬을 작업으로 띄운다 | 같음 |
| B6 | 끝내기와 다시 시작의 권한 — `—` | 보통 창에서 `schtasks /End` · `/Run` · `/Query` 의 종료 코드, `schtasks /Query /XML` 의 종료 코드와 내용, 읽은 XML 을 설치가 쓰는 방법 그대로 견주면 같은지, `/End` 5 초 뒤 남은 자손 수 | 같음 |
| B7 | 로그오프 — `—` | 1 초마다 시각을 쓰는 시험 작업을 두고 로그오프 · 로그인. 빈 구간 | 오너가 로그오프 |
| B8 | 로그인 없는 부팅 — `—` | 다시 시작하고 2 분 뒤 로그인. 작업의 첫 시각이 로그인 시각보다 앞인지 | 오너가 다시 시작 |
| B9 | 빠른 시작이 켜진 채 종료 → 켜기 — `—` | B8 과 같되 「종료」와 전원 단추로. 작업이 이어졌는지, 다시 떴는지, 안 떴는지 | 오너가 종료 · 켜기 |
| B10 | 저장된 자격 증명 — `—` | 작업 안에서 `CryptUnprotectData` 로 시험용 값 풀기, Git Credential Manager 가 필요한 비공개 저장소 `git ls-remote`, `token_file` 로 비공개 저장소 받기 | B1 과 같음 |
| B11 | 지킴이가 죽은 뒤 — `—` | 시험용 작업을 작업 관리자로 끝내고 `RestartOnFailure` 가 다시 띄우는 시간 | 같음 |
| B12 | 보통 창에서 작업의 프로세스 보기 — `—` | 로그인한 창에서 그 pid 를 `OpenProcess` 로 열고 생성 시각을 읽는다(`writer_alive`) | 같음 |
| B13 | 같은 이름이 이미 있을 때 — `—` | `/F` 없는 `schtasks /Create` 의 종료 코드와 묻는지 | 같음 |
| B14 | 관리자가 아닌 계정에 다른 관리자가 승인 — `—` | 보통 계정에서 설치하고 다른 관리자 계정으로 승인. 작업이 보통 계정으로 도는지 | 두 번째 계정이 있을 때만 |
| B15 | Store 판 Python 이 S4U 에서 뜨는지 — `—` | 재지 않는다. 거절로 정했다(결정 486) | — |
| B16 | 작업에서 코디네이터로 붙기 — `—` | 작업 안에서 시험 서버의 `GET /api/health` 를 부른다. 같은 LAN 의 다른 컴퓨터 주소로 한다 | B1 과 같음 |

## 4. 설계

소절마다 결정 번호를 단다. 결정의 내용과 오너 확인 여부는 §11 에 모았다.

### 4.1 원칙과 모듈 (결정 449 · 450)

POSIX 에서 도는 줄과 `# mutcheck:` 앵커는 위치와 글자를 그대로 둔다. `# mutcheck:` 앵커는 변이 시험이 바꿀 줄을 찾는
주석이다. Windows 가지는 함수 맨 위에 따로 넣는다.

예외는 하나다. `runner.py` 에서 `signal.SIGKILL` 을 쓰는 네 곳(F2)은 모듈 상수로 바꾼다. `scripts/mutcheck.py` 에 이 네 줄을
닻으로 쓰는 변이는 없으므로 기존 변이는 고치지 않는다.

`IS_WINDOWS` 는 `sys.platform == "win32"` 를 담은 모듈 값이고 시험은 이 값을 바꾼다. `os.name` 을 바꾸면 `pathlib` 이
깨지므로 그 방법은 쓰지 않는다.

새 모듈은 모두 표준 라이브러리만 쓰고 macOS 와 Linux 에서도 import 된다. 모듈 이름이 레포에 없다는 것은 grep 으로
확인했다.

| 모듈 | 내용 | PR |
|---|---|---|
| `core/winrules.py` | 순수 규칙: 쓸 수 없는 이름, 접었을 때 겹치는 이름, 기본 환경 이름 목록, PATHEXT 순서, SDDL 이 비공개인가 | PR1 |
| `winapi.py` | ctypes 얇은 층 + `IS_WINDOWS`. DLL 은 부를 때 연다. `GetUserProfileDirectoryW` 도 여기에 둔다 | PR1 |
| `winproc.py` | 프로세스 트리(만들기 · 공손한 멈춤 · 끝내기 · 남은 수), 프로세스 신원 | PR1 |
| `winfiles.py` | 비공개 파일 쓰기 · 검사, 잠금, 다시 해 보는 바꾸기와 지우기 | PR1 |
| `worker_keeper.py` | 자동 시작이 띄우는 지킴이 | PR6 |
| `winhop.py` | 따라가기의 다시 실행: 앞단, 자식의 넘기기 | PR8 |
| `worker_install.py` | 설치의 뒤 절반: git · 짝짓기 · 등록 · 확인 · PATH | PR9 |

`rcm/ci` 는 macOS 에서 돌기 때문에 가짜 api 를 넣어 Windows 가지를 돌린다. 진짜 ctypes 호출은 Windows 에서만 돈다(§7.3).

### 4.2 잡 프로세스 트리 (결정 450 ~ 453 · 455 · 456)

1. 워커가 `KILL_ON_JOB_CLOSE` 를 켠 Job Object 를 만든다. 이 Job Object 에는 이름이 없고 자식에게 물려주지도 않는다.
2. 명령을 `CREATE_SUSPENDED | CREATE_NEW_PROCESS_GROUP` 으로 만들고 Job Object 에 넣은 뒤 재개한다. 배정이나 재개가 실패하면 멈춰 있는 프로세스를 끝내고 결과는 `launch_failed` 다. 추적하지 못하는 명령은 돌리지 않는다.
3. 공손한 멈춤은 그 그룹에 보내는 Ctrl-Break 다. `grace_seconds` 뒤에도 남은 프로세스가 있으면 `TerminateJobObject` 를 부른다. 콘솔이 없어 Ctrl-Break 를 못 보내면 바로 끝낸다.
4. 그룹이 사라졌는지는 Job Object 의 활성 프로세스 수가 0 인지로 본다. 그 수를 못 읽으면 「안 사라짐」이다.
5. 리더가 끝나면 남은 멤버를 끝낸다(결정 451). POSIX 의 일반 잡은 남은 데몬을 그대로 두므로 이 동작은 POSIX 와 다르다.
6. 표식(`irreversible`) 잡은 `job_supervisor.py` 없이 같은 방법으로 돈다. 워커가 죽으면 커널이 트리를 끝낸다. 명령이 정리할 유예는 없다.
7. 종료 코드는 부호 없는 32 비트 값을 그대로 싣는다. `core/outcome.py:408-413` 의 위 한계를 `1 << 32` 로 넓힌다.
8. 러너가 멈춤을 보내지 않았는데 종료 코드가 0xC000013A 면 1 초까지 `should_stop` 을 다시 본다. 참이면 `lost` 이고 아니면 `failed` 다. 콘솔 전체에 보낸 Ctrl-Break 가 워커와 잡에 같이 가는 경우를 가려내려는 것이다(M2c).

Job Object 의 핸들은 워커 프로세스에만 있다. 이름이 없고 자식에게 물려주지도 않으므로 워커가 끝나면 마지막 핸들이 닫힌다.
워커 자신은 지킴이의 Job Object 와 앞단의 Job Object 안에 있다(§4.8 · §4.11). 안쪽 Job Object 는 바깥 것과 따로 닫힌다(M10).
NW79 가 이 동작을 본다.

### 4.3 세션 · 고아 판정 · 잠금 (결정 454)

프로세스 신원의 `start` 값은 `win:<생성 FILETIME>` 이다. `_start_valid`(`remote_worker.py:1288`)가 이 꼴을 받는다.

프로세스가 살아 있는지는 `OpenProcess` 로 열고 0 초 동안 기다려 본다. 오류 87 이면 없는 것이고 접근 거부면 있는 것이다.
그 밖의 오류는 「알 수 없음」이다. 열렸더라도 이미 끝난 프로세스면 없는 것이다. `os.kill` 은 쓰지 않는다.

`_pid_alive` 와 `_group_alive` 는 부르는 곳이 어디든 Windows 에서 위의 `OpenProcess` 방법으로 답한다. 짝짓기 상태 파일을 쓴
프로세스가 살아 있는지 보는 `pair_state.writer_alive`(F40)도 같다. PR2 가 `remote_worker.py` 안에서 고치므로 `pair_state.py`
의 그 줄은 바뀌지 않는다. `process_start` 도 Windows 에서 `win:<생성 FILETIME>` 을 준다. 그래서 `writer_alive` 의 시작 시각
비교가 그대로 맞는다. NW78 이 이 동작을 본다.

고아 판정은 Windows 에서 **아무것도 보내지 않는다**. 본 것에 따라 판정은 아래와 같다.

| 본 것 | 판정 |
|---|---|
| `proc.json` 없음 | 확인됨(오늘과 같다) |
| pid 없음 | 확인됨. 워커가 죽으면 커널이 잡 트리를 함께 끝내므로(M2) 리더만 사라지고 멤버가 남는 경우를 따로 보지 않는다 |
| 있는지 알 수 없음(그 밖의 오류) | 몫 안에 없음으로 바뀌면 확인됨, 아니면 모름 + 오늘의 경고 로그 |
| 생성 시각이 다름 | 확인됨(오늘과 같다, pid 재사용) |
| 생성 시각을 못 읽음 | 몫(2 초, 결정 446) 안에 사라지면 확인됨, 아니면 모름 + 오늘의 경고 로그 |
| 생성 시각이 같고 살아 있음 | 위와 같다. 커널이 트리를 끝내는 짧은 사이에만 생긴다 |

세션 잠금은 공유 삭제로 연 핸들에 `msvcrt.locking` 으로 한 바이트를 잠그는 방식이다. 기다리는 잠금(`submissions.py:72-81`)은
짧은 간격으로 다시 해 보는 고리로 만든다. `LK_LOCK` 은 9.1 초 뒤에 포기하기 때문이다.

JSON 파일 바꾸기가 WinError 5 나 32 로 막히면 20 ms 간격으로 2 초까지 다시 한다. 다른 오류이거나 바꿀 자리에 폴더가 있으면
기다려도 풀리지 않으니 바로 오류를 낸다. 그래도 안 되면 지금의 쓰기 실패 처리로 간다. 폴더 fsync 는 하지 않고 오류로 세지도 않는다.

폴더를 지울 때는 읽기 전용을 풀고 다시 한다. 2 초는 다시 해 보는 시간만 센다. 첫 훑기는 끝까지 한다. 남은 폴더는 워커가 시작할 때 하는 쓸기가
지운다(F28).

### 4.4 환경과 도구 (결정 457 · 458)

잡 환경은 지금의 규칙(`env_passthrough` 와 프리셋 `env`)에 아래 목록을 더한 것이다. 이 목록은 Windows 에서 늘 더한다.

`SYSTEMROOT` `WINDIR` `SYSTEMDRIVE` `COMSPEC` `PATHEXT` `TEMP` `TMP` `USERPROFILE` `HOMEDRIVE` `HOMEPATH` `APPDATA` `LOCALAPPDATA` `PROGRAMDATA` `PROGRAMFILES` `PROGRAMFILES(X86)` `PROGRAMW6432` `NUMBER_OF_PROCESSORS` `PROCESSOR_ARCHITECTURE` `OS`

잡이 `HOME` 을 달라고 했는데 그 값이 없으면 `USERPROFILE` 값을 넣는다. 이름은 대소문자를 가리지 않고 찾는다.

도구는 잡의 PATH 폴더에서만 PATHEXT 순서로 찾는다. 현재 폴더는 보지 않는다. 찾은 절대 경로를 `argv[0]` 로 띄우므로 검사와
실행이 같은 파일을 쓴다(M4).

`.sh` 를 `argv[0]` 로 주면 Windows 는 띄우지 못하고(WinError 193) 결과는 `launch_failed` 다. 프리셋은 `bash x.sh` 로 쓴다.
이 점은 문서에 적는다.

#### 공개 오류 문구의 경로 지우기 (결정 484)

`runner.safe_error` 는 `IS_WINDOWS` 가 참일 때만 아래 식을 쓴다. 거짓이면 지금의 `_PATH_RE` 를 그대로 쓴다.

```
(?<![A-Za-z0-9])[A-Za-z]:[\\/][^'"\r\n]*|\\\\[^'"\r\n]+|/[^\s'"]+
```

따옴표가 없는 드라이브 경로와 UNC 경로는 따옴표나 줄 끝까지 지운다. 빈칸이 든 사용자 폴더 이름의 뒤쪽이 남지 않게 하려는
것이다. 덜 지우는 쪽보다 더 지우는 쪽이 안전하다.

식이 앞 글자를 검사하므로 `https://…` 의 `s:/` 는 드라이브로 읽히지 않는다. `https:` 뒤는 지금처럼 `<path>` 가 된다. 이
식으로 여덟 문구를 돌려 확인했다.

Rust 의 `safe_error` 와 서버의 `_safe` 는 바꾸지 않는다. 둘 다 Windows 에서 돌지 않는다.

### 4.5 워크스페이스와 스냅샷 (결정 459 ~ 462)

**워커가 풀 때.** 첫 바이트를 쓰기 전에 모든 멤버의 이름을 본다. 아래에 걸리면 거절한다.

- `< > : " | ? *`, 역슬래시, 제어 문자가 든 이름
- 점이나 빈칸으로 끝나는 이름
- 예약 이름 `CON` `PRN` `AUX` `NUL` `COM1`~`COM9` `LPT1`~`LPT9` 와 `COM¹²³` `LPT¹²³` `CONIN$` `CONOUT$`. 확장자가 붙어도 거절한다. Windows 11 은 `nul.txt` 를 받지만(M5) 옛 프로그램이 다르게 읽는다
- 대소문자와 유니코드를 접었을 때 같아지는 두 이름(`core/artifacts.py:265-278` `collisions` 와 같은 규칙)
- 풀었을 때 260 자 이상인 경로. `LongPathsEnabled` 가 1 이면 거절하지 않는다

거절한 결과는 오늘의 `snapshot_rejected` 에 종류 `unreadable` 이고 이름은 기존 규칙대로 basename 이다. 거절한 까닭은
토큰이 필요한 잡 로그에 적는다. 명령은 돌지 않고 `exit_code` 는 null 이다.

심링크는 만든 뒤 `os.path.islink` 로 확인한다. 링크가 아니거나 없으면 거절한다. 「밖을 가리키는 링크 거절」 규칙은 그대로
둔다. `ValueError` 도 거절로 바꾼다(F16). 목록을 조립하는 경로(`materialize.py:189-233`)에도 같은 검사를 넣는다.

**워커가 산출물을 모을 때.** 경로 조각마다 보고 재분석 지점(정션이나 심링크)이면 거절한다. `os.walk` 는 정션 안으로
들어가지 않게 한다. Python 3.11 에는 `os.path.isjunction` 이 없으므로 `lstat` 의 재분석 속성을 본다. 파일은 `O_BINARY` 로
연다. Windows 에는 `dir_fd` 가 없어 검사와 열기 사이에 시간차가 생긴다. 그래서 연 뒤에 핸들의 최종 경로가 워크스페이스
안인지 다시 본다.

**클라이언트가 받을 때.** Windows 면 쓰기 전에 같은 이름 검사를 한다. 하나라도 걸리면 아무것도 쓰지 않는다. `apply.py` 는
PR4 가 고치고 `rcm shelf get` 은 PR7 이 고친다. 공용 검사 `check_path` 는 바꾸지 않으므로 macOS 동작이 유지된다.

**클라이언트가 보낼 때.** 경로는 늘 `/` 로 적는다. git 폴더면 실행 비트와 링크 여부를 `git ls-files -s` 에서 읽는다. git 이
모르는 파일은 100644 다. 심링크 대상도 `/` 로 적는다. 폴더를 직접 훑을 때(`client.py:1025-1032`)는 정션 안으로 들어가지 않고
건너뛴 이름을 알린다. `os.walk` 가 정션을 따라가 트리 밖의 파일을 보낼 수 있기 때문이다(M5b).

**워커가 `git_ref` 를 체크아웃할 때.** 그 clone 에만 `-c core.autocrlf=false` 를 준다. 저장소의 `.gitattributes` 는 git 이
그대로 따른다. git 출력은 UTF-8 로 읽고 git 환경에도 §4.4 의 목록을 넣는다. git 호출은 §4.2 의 Job Object 안에서 돌린다.
시한을 넘기거나 Ctrl-C 가 오면 트리 전체를 끝낸다(F33).

사용자 작업 폴더의 줄 끝은 바꾸지 않는다. CRLF 로 받은 체크아웃을 보내면 CRLF 로 간다. 문서에 `.gitattributes` 안내를
적는다.

**시험이 바꿔 끼울 함수.** 정션인지는 `winfiles.is_reparse(path)` 하나가 판정한다. `collect.py` 와 `client.py` 가 이 함수를
부르고 macOS 시험은 이 함수를 바꿔 끼운다. 그래서 NW49 와 NW75 의 `단위` 쪽과 변이가 macOS 에서 빨개진다.

git 의 트리를 끝내는 곳은 `gitops._run_process` 하나다. Windows 가지는 git 을 `winproc` 의 트리로 띄운다. 시한을 넘기거나
Ctrl-C(`KeyboardInterrupt`)나 그 밖의 예외가 나면 트리를 끝낸 뒤 같은 예외를 다시 던진다. 다시 던지는 것은 지금의
규칙이다(`gitops.py:147-174`). macOS 시험은 가짜 `winproc` 으로 트리 끝내기를 부른 횟수를 본다(NW74 · NW80).

**클라이언트의 git 호출.** 이 호출(`client.py:994-1007`, `:1014-1019`)을 끝내는 방식은 바꾸지 않는다. `rev-parse` 와
`ls-files` 는 로컬 명령이라 ssh 나 자격 도우미를 띄우지 않는다. macOS 에서도 지금 트리로 끝내지 않는다.

비공개 저장소의 토큰을 git 에 넘기는 헬퍼(`gitops._credential_helper`)는 바꾸지 않는다. 빈칸과 역슬래시가 든 Windows 경로의
`token_file` 에서도 토큰이 나온다(M20 · NW124).

### 4.6 비밀 파일 (결정 463 · 464)

비밀 파일은 만들 때부터 비공개 DACL 로 쓴다. 나, SYSTEM, Administrators 만 허용하고 상속을 끊는다. 대상은 `worker.toml`,
`client.toml`, 취소 토큰 파일(`submissions.py`), 짝짓기 상태 파일이다. `cli.py` 의 `write_private` 는 PR7 이 바꾼다. `cli.py` 를 고치는 PR 을 하나로 두고 Windows 시험도
그때부터 돌 수 있기 때문이다.

읽을 때는 나, SYSTEM, Administrators, 소유자 권한 말고 다른 주체에게 허용 항목이 있으면 거절하고 `icacls` 한 줄을 안내한다.
POSIX 의 `chmod 600` 안내에 해당한다. DACL 을 못 읽거나 해석하지 못해도 거절한다(PLAN 「fail-open 금지」).
`read_pair_state`(`pair_state.py:153-189`)의 uid · 0600 검사도 Windows 에서는 이 검사로 바꾼다.

파일 위치는 지금 문서와 같은 `~/.config/rcm` 과 `~/.local/share/rcm-worker` 다. 둘 다 사용자 프로필 아래에 있다.

### 4.7 호스트 사실과 표본 (결정 467 · 469)

호스트 사실은 `os = "windows"`, 릴리스, arch, `root`, `rosetta`, `container` 다. arch 는 `AMD64` 를 `x86_64` 로, `ARM64` 를
`arm64` 로 바꿔 적는다. `root` 는 승격(관리자 권한으로 실행)됐는지를 담고 모르면 null 이다. `rosetta` 와 `container` 는 null 이다.

호스트 id 는 `MachineGuid` 로 만든다. 서버에는 지금처럼 해시로 간다(`core/capability.py:319` `host_key_from`).

표본은 아래처럼 잰다. 첫 표본은 CPU 가 null 이다. 못 읽은 값은 0 이 아니라 null 로 둔다.

- CPU 는 `GetSystemTimes` 를 두 번 읽은 차이다.
- 메모리는 `GlobalMemoryStatusEx` 로 읽는다.
- load 는 null 이다.
- GPU 는 지금처럼 `nvidia-smi` 로 읽는다.
- 상위 프로세스는 빈 목록이다.
- 디스크는 지금 그대로 잰다.

프로브도 §4.2 의 트리로 돈다.

같은 PC 의 WSL 워커와 네이티브 워커는 id 가 달라 머신 둘로 보인다. `concurrency_scope = host` 도 둘로 센다. 이 점은 문서에
적는다.

### 4.8 설정 · 자동 시작 · doctor (결정 468 · 470 · 474 ~ 476 · 486)

**무엇을 쓰나.** `rcm setup --role worker` 는 `worker.toml` 과 작업 스케줄러 XML 을 쓴다. 작업을 등록하지는 않는다. 지금의
규칙과 같다(F42). 그리고 관리자 창에서 칠 등록 줄 하나와 상태, 끝내기, 다시 시작, 지우기에 쓸 줄을 찍는다. 등록 줄은 아래와
같다.

```
schtasks /Create /TN "<라벨>" /XML "<파일>"
```

`/RU`, `/RP`, `/F` 는 쓰지 않는다. 암호를 묻지도 적지도 않는다. 같은 이름의 작업이 있으면 덮지 않는다.

**누구로 도나 (결정 474).** 작업은 setup 을 돌린 계정으로 돈다. 방식은 `S4U` 이고 권한은 `LeastPrivilege` 다. 암호는
어디에도 저장하지 않는다. 잡은 그 계정의 파일에 접근한다. macOS 의 LaunchAgent 와 Linux 의 `systemctl --user` 도 같다(F43).

S4U 작업은 로컬 자원만 쓴다(`/NP` 의 설명). 코디네이터에 TCP 로 붙는 데는 문제가 없다고 설계했고 아직 재지 않았다(B16). 못 쓰는
것은 네트워크 공유의 로그인과 Windows 에 저장된 자격 증명(Git Credential Manager, B10)이다. 비공개 저장소는 지금 있는
`[[repos]]` 의 `token_file` 을 쓴다. 이 점은 문서에 적는다.

**XML 에 적는 값 (결정 476).** 값과 이유는 아래 표와 같다.

| 항목 | 값 | 이유 |
|---|---|---|
| 트리거 | `BootTrigger` 와 `RegistrationTrigger` | 부팅할 때 뜬다. 등록한 순간에도 떠서 관리자 승인이 한 번이면 된다(M15) |
| `LogonType` | `S4U` | 로그인 없이, 암호 없이 |
| `RunLevel` | `LeastPrivilege` | 잡에 관리자 권한을 주지 않는다 |
| `ExecutionTimeLimit` | `PT0S`(제한 없음) | 기본은 72 시간이다(M16) |
| `Priority` | `5` | 기본 7 은 보통보다 낮아 잡이 느려진다(M16) |
| 배터리 조건 둘 | 거짓 | 노트북이 배터리로 돌아도 |
| `MultipleInstancesPolicy` | `IgnoreNew` | 둘이 안 뜬다 |
| `RestartOnFailure` | `PT1M` · `255` | 지킴이 자신이 죽었을 때. 1 분보다 짧으면 거절된다(M15). 효과는 B11 |

**무엇을 띄우나.** XML 이 띄우는 것은 지킴이다.

```
pythonw -m remote_ci_monitor.worker_keeper --config "<절대 경로>"
```

지킴이는 워커를 `python -m remote_ci_monitor.cli worker --config …` 로 띄운다. 워커는 `CREATE_NO_WINDOW` 로 지킴이의 Job
Object 안에서 뜬다.

세션 0 에는 콘솔이 없다. 워커가 숨은 콘솔을 얻으면 잡에 Ctrl-Break 를 보낼 수 있다. 화면이 없는 창 스테이션에서는 됐다(M11).
진짜 세션 0 에서 되는지는 B5 가 잰다. 안 되면 §4.2 의 3 번 규칙대로 유예 없이 끝낸다. 이것이 안전한 쪽이고 잡이 정리할
시간만 없어진다.

설정은 XML 에 적힌 절대 경로로 읽는다. 환경의 `USERPROFILE` 에 의존하지 않는다. `data_dir` 이 `~` 로 시작하면 그 계정의
프로필로 푼다(B3).

작업의 환경에 `USERPROFILE` 이 비어 있으면 지킴이가 채운다. 지킴이는 자기 토큰에서 프로필 폴더를 얻는다(`winapi.py` 의
`GetUserProfileDirectoryW`). 워커와 앞단과 그 자식은 그 환경을 물려받는다(NW121). 프로필 폴더를 얻지 못하면 로그를 쓸 곳이
없으므로 로그 없이 종료 1 로 끝난다(NW135). 작업 스케줄러의 마지막 결과에 1 이 남는다.

**지킴이의 규칙.** 워커가 종료 0 으로 끝나면 지킴이도 끝나고 워커는 내려간 채로 있다. 0 이 아니면 10 초 뒤 다시 띄운다. 60
초를 못 채운 실패가 이어지면 기다림을 두 배씩 늘리고 300 초에서 멈춘다. 버전이 다른 워커가 10 초마다 실패를 되풀이하지 않게
하려는 것이다(F7).

로그는 `~/.local/share/rcm-worker/worker.log` 에 쓴다. 10 MB 가 되면 새 파일로 넘기고 옛 파일은 하나만 둔다.

**로그오프와 끝내기.** 작업은 로그인한 세션에 속하지 않는다. 그래서 로그오프해도 워커와 잡이 이어진다고 설계했다. 아직 재지
않았다(B7).

컴퓨터 종료, 다시 시작, `schtasks /End` 는 강제 종료로 다룬다. 일반 잡은 `lost` 가 되고 표식 잡은 그룹 홀드가 된다. 부팅하면
워커가 다시 뜬다. 공손한 멈춤이 필요하면 터미널에서 띄운 워커에 Ctrl-C 나 Ctrl-Break 를 친다.

빠른 시작이 켜진 PC 의 「종료」는 컴퓨터를 완전히 끄지 않는다. 그 뒤에 켰을 때 부팅 트리거가 도는지는 모른다(B9). 돌지
않으면 문서에 「다시 시작」을 적고 §13 에 남긴다.

**이미 있는 작업 알아보기.** `service_loaded` 가 내는 세 가지 답을 지킨다. `%SystemRoot%\System32\Tasks\<라벨>` 이
`FileNotFoundError` 면 없음이다. `schtasks /Query` 가 종료 0 이면 있음이다. 그 밖은 모름이고 지금의 「모른다」 경고를
낸다(M18).

**Python (결정 486).** `sys.base_prefix` 가 `WindowsApps` 아래면 `rcm setup --role worker` 는 아무것도 쓰지 않고 한 줄을
찍은 뒤 종료 1 로 끝난다. 그 줄은 python.org 판이나 winget 의 `Python.Python.3.12` 를 가리킨다.

**doctor.** 서비스 PATH 는 레지스트리의 시스템 `Path` 와 사용자 `Path` 를 이은 것이다(F44). 터미널의 PATH 로 재지
않는다(M19). 둘 중 하나를 못 읽으면 `the service PATH is unknown` 쪽으로 간다. 도구를 새로 깔았으면 작업을 다시 시작해야
워커가 그 도구를 본다. 이 점은 문서에 적는다.

`account_home` 은 `USERPROFILE` 이고 서비스 훑기는 그 홈만 본다. OS 이름은 `windows` 다. 설정 키는 더하지 않는다. `[[tools]]` 의 `install` 은 `any` 만
쓴다(결정 470).

`doctor.py` 에는 darwin 이 아니면 리눅스로 보거나 OS 를 가르는 곳이 여럿 있다. 다시 grep 해서 센 목록은 `:78-85`(표),
`:138`(`import pwd`), `:157`, `:356`, `:396`, `:415`, `:2140`, `:2640`, `:2741`, `:2812`, `:2814`, `:2966` 이다. PR6 은 이
목록을 믿지 말고 `PLATFORM`, `sys.platform`, `darwin` 을 다시 grep 한다. Windows 의 doctor 에서 launchd, systemd, 리눅스
명령이 나오지 않게 하는 것이 목적이다.

도구와 git 을 재는 프로브(`:292, 318`)는 시한을 넘기면 §4.2 의 도우미로 트리를 끝낸다(NW81).

### 4.9 클라이언트 출력과 시각 (결정 465 · 466)

Windows 에서 stdout 이나 stderr 가 TTY 가 아니면 UTF-8 과 `errors="replace"` 로 쓴다. TTY 면 인코딩은 그대로 두고
`errors="replace"` 만 준다. `--json` 은 늘 UTF-8 이다.

시간대 이름을 못 찾으면 이 컴퓨터의 로컬 시각으로 찍고 이름도 로컬이라고 쓴다. 사용자가 `tzdata` 를 깔았으면 그 이름대로
찍는다. `--at` 은 지금처럼 친 글자가 서버로 가고 서버가 푼다. wire 는 바꾸지 않는다. 모르는 이름이면 UTC 로 찍는 지금의
되돌림은 Windows 에서만 바뀐다(결정 466). macOS 와 Linux 의 출력은 지금과 같다.

### 4.10 여는 순서와 거절 (결정 447 ~ 449)

PR1 부터 PR6 까지는 `cli.py:19` 의 관문을 그대로 둔다. 환경 변수나 숨은 플래그로 그 관문을 넘는 방법은 만들지 않는다. 그동안의
Windows 시험은 모듈을 직접 부른다.

PR7 이 관문을 명령별로 바꾼다. 거절은 데이터 폴더, DB, 키, 서비스 파일을 만들기 **전**에 한다. 거절 문장은 영어이고 명령 이름이
들어간다.

```
rcm: 'rcm serve' is not supported on Windows — run it on macOS or Linux, or inside WSL (see docs/usage.md «Windows»)
```

거절하는 것은 아래와 같다.

- `serve`
- `token`
- `gc --dry-run --config`
- `check --config`(서버 검사)
- `doctor --role coordinator|coordinator-worker`
- `setup --role coordinator|coordinator-worker`
- `init server`
- `init worker --service-file`. 이 거절은 `rcm setup --role worker` 를 가리킨다
- `implementation = "rust"`

워커는 SIGBREAK 를 SIGTERM 과 같은 멈춤으로 다룬다.

PR7 만 머지됐을 때 버전 따라가기는 지금의 `not supported on this platform` 안내를 낸다. 버전이 다른 서버는 워커의 등록을
거절하고 워커는 종료 2 로 끝난다. PR8 이 이 동작을 §4.11 로 바꾼다.

### 4.11 서버 버전 따라가기 (결정 471 · 477 ~ 480)

따라가기는 서버의 버전이 다를 때 워커와 클라이언트가 서버의 버전을 받아 그 코드로 다시 실행하는 기능이다. 이 기능을 만든 M5q
의 규칙을 그대로 쓴다. 그대로 쓰는 규칙은 아래와 같다.

- 따라가는 때: ① 기동할 때, ② 등록이 409 로 거절됐을 때, ③ heartbeat 가 다른 서버 버전을 말할 때, ④ 레인 재등록이 409 로 거절됐을 때
- 무엇을 받는지와 sha256 검사
- 버전 고정과 끄기(`RCM_CLIENT_VERSION`, `--no-follow`)
- 300 초 고리 막기(F39)
- 실패하면 설치본으로 도는 것
- editable 설치는 따라가지 않는 것

Windows 에서 바뀌는 것은 넷이다.

**1. 다시 실행 (결정 477).** POSIX 는 `os.execve` 로 같은 PID 를 이어 간다. Windows 는 `winhop.execve(exe, argv, env)` 를
쓴다. 인자가 같으므로 F35 의 주입 자리에 그대로 들어간다.

앞단은 자식을 멈춘 채 만들고 `KILL_ON_JOB_CLOSE` 를 켠 Job Object 에 넣은 뒤 재개한다. 그리고 자식이 끝날 때까지 기다린다.
앞단이 죽으면 자식도 끝난다(M12).

자식이 다시 다른 버전으로 갈아타야 할 때는 새 프로세스를 스스로 띄우지 않는다. 물려받은 파이프(`RCM_HOP_HANDLE`)에
`{"v": 1, "argv": […], "env": {…}}` 를 쓰고 끝난다. 앞단이 그것을 띄운다. 그래서 서버를 몇 번 올려도 프로세스는 앞단과 자식
둘뿐이다. 자식 쪽의 `winhop.execve` 는 다 쓴 뒤 `os._exit(0)` 으로 끝나며 돌아오지 않는다. 쓰기에 실패하면 `OSError` 를
낸다(NW137). `exec_into` 로 온 길은 지금의 `exec_failed` 로 가고 `restart_via_installed` 로 온 길은 부르는 쪽이 종료 1 로
끝낸다. 어느 길이든 앞단인 설치본 프로세스는 워커로 이어지지 않는다.

자식이 아무것도 쓰지 않고 끝나면 앞단은 그 종료 코드를 그대로 낸다. 앞단이 모르는 `v` 를 받으면 갈아타지 않고 종료 1 로
끝난다(NW122). 지킴이가 다시 띄우면 설치본이 ① 부터 한다.

앞단은 콘솔의 Ctrl-C 와 Ctrl-Break 에 아무 일도 하지 않는다. 자식이 지금의 규칙으로 끝난다. 클라이언트는 종료 3 이고 워커는
멈춘다. M12 는 Ctrl-Break 만 쟀다. 앞단이 Ctrl-C 를 받는 경우는 재지 않았고 NW123 이 실기로 본다. NW123 이 다르게 나오면
앞단에 Ctrl-C 처리기를 명시해 자식이 끝나기를 기다리게 한다.

파이프로 넘기는 환경에는 토큰(`RCM_WORKER_TOKEN`)이 들어 있을 수 있다. 파이프에는 이름이 없고 그 내용을 디스크, argv, 로그에
쓰지 않는다. 자식은 시작하자마자 `RCM_HOP_HANDLE` 을 환경에서 지우고 핸들을 물려주지 않게 바꾼다. 잡은 그 변수를 보지 못하고
핸들도 물려받지 않는다(NW103).

**2. 워커의 앞단은 워커 일을 하지 않는다.** 따라가기가 켜진 Windows 의 `rcm worker` 는 시작하자마자 앞단이 되고 `RESTART`
코드로 첫 자식을 띄운다. 앞단은 `data_dir` 을 열지 않는다. 다시 실행한 뒤에도 앞단 프로세스가 남기 때문이다. 앞단이
워커였으면 세션 잠금과 상태 파일의 pid 가 살아 있는 것으로 보인다. POSIX 에서는 exec 가 fd 를 닫는다.

`rcm worker --check` 와 따라가기를 끈 워커는 앞단 없이 지금처럼 돈다. 클라이언트는 설치본이 ① 을 하고 따라갈 때만 앞단이
된다.

**3. 캐시 폴더 (결정 478).** `~/.cache/rcm` 과 그 아래 `clients` 는 만들 때부터 비공개 DACL 이고 안의 파일이 그 DACL 을
물려받는다. 이미 있는 폴더는 §4.6 의 검사로 본다. 다른 주체가 있거나 DACL 을 못 읽으면 `cache_unsafe` 이고 받지도 실행하지도
않는다.

쓰는 중이라는 표시는 열린 `.lock` 이다. 다시 실행한 프로세스는 `-c` 로 받은 코드 BOOT 부터 돈다(F34). BOOT 가 `.lock` 을
열어 두면 폴더의 이름 바꾸기가 WinError 5 로 막힌다(M14). 청소는 폴더의 이름을 바꿔 보고 막히면 남긴다.

푼 폴더를 제자리로 옮기는 이름 바꾸기가 `PermissionError` 면 20 ms 간격으로 2 초까지 다시 한다. 백신이 막는 경우를 위한
것이다. 그래도 안 되면 지금의 실패 처리대로 한 줄을 내고 설치본으로 돈다.

wheel 안의 이름에는 지금 검사에 §4.5 의 Windows 이름 검사를 더한다. `pkg/C:x` 같은 이름은 폴더 밖에 쓰기 때문이다(F18).

**4. Windows 를 모르는 버전 (결정 479).** 받은 트리에 `remote_ci_monitor/winhop.py` 가 없으면 갈아타지 않는다. 지금의 한 줄
`not following … not supported on this platform — running installed v…` 을 내고 설치본으로 계속한다. 버전은 크기로 견주지
않는다. 이것도 M5q 규칙이다.

그래서 서버가 이 마일스톤 전 버전이면 클라이언트는 설치본으로 잡을 낸다. NW28 은 그대로 성립한다. 워커는 등록이 409 라 종료
2 로 끝나고 지킴이가 300 초 간격까지 다시 해 본다. 서버를 다시 올리면 워커가 저절로 붙는다.

**도는 잡, 끊긴 업그레이드, 되돌리기.** 때마다 일어나는 일은 아래 표와 같다.

| 때 | 일어나는 일 | 행 |
|---|---|---|
| 서버가 올라갔는데 잡이 돈다 | 새 잡을 안 받고, 도는 잡을 끝까지 돌려 보고하고, 그다음 갈아탄다. 갈아탈 때 잡 트리는 없다 | NW95 · NW104 |
| 받는 중에 PC 가 꺼졌다 | `.tmp-…` 만 남는다. 고르지 않는다. 다음 시작이 다시 받는다. 한 시간 지난 것은 치운다(지금 규칙) | NW101 |
| 받은 코드가 안 뜬다 | BOOT 가 `.bad` 를 남기고 설치본으로 돌아간다. 설치본은 서버와 버전이 달라 등록이 안 되고 지울 폴더를 한 줄로 말한다(지금 규칙) | NW97 |
| 서버를 앞 버전으로 되돌렸다 | 같은 규칙으로 그 버전을 따라간다. 캐시에 있으면 안 받는다 | NW105 |
| 새 버전이 더 높은 Python 을 요구한다 | `needs Python …` 한 줄과 설치본. 사람이 Python 을 올리고 다시 설치한다 | 지금 시험 |
| 설치본 자신 | 안 바뀐다. 앞단과 지킴이는 설치한 버전으로 남는다 | — |

**클라이언트도 따라간다 (결정 480).** 워커와 같은 `maybe_follow` 이고 같은 앞단이다. 워커만 열면 클라이언트를 막는 규칙이
하나 더 필요하다. 그러면 Windows 의 모든 클라이언트 명령이 `not supported on this platform` 한 줄을 낸다. 지금 코드는 버전이
같아도 그 줄을 낸다(`follow.py:1485-1487`).

### 4.12 새 컴퓨터 한 번에 설치 (결정 475 · 481 ~ 483 · 485 · 486)

사용자는 보통 PowerShell 창에 문서의 한 줄을 붙인다. 그 줄은 `examples/windows/rcm-native-worker.ps1` 을 받아
실행한다(`-ExecutionPolicy Bypass`). 받는 주소는 릴리스 태그를 가리킨다. 브랜치를 가리키지 않는다. README 의 설치 한 줄은
릴리스 커밋이 넣는다(§6 22). PR9 때는 그 태그가 아직 없기 때문이다. 사람 손이 드는 일은 둘이다. 짝짓기 코드를 한 번 치고
관리자 승인 창(UAC)에서 한 번 승인한다.

옵션은 넷이다.

- `-Server <주소>`: 코디네이터의 주소다. `-Pair` 를 쓰지 않을 때만 뺄 수 있고 그때는 같은 망에서 찾는다. 같은 망에서 찾는 것은 `--knock` 뿐이다(F46).
- `-Pair`: 코디네이터가 준 코드를 이 컴퓨터에 친다. `-Server` 가 있어야 하고 없으면 아무것도 쓰기 전에 한 줄과 종료 2 로 끝난다(NW125). `-Pair` 를 주지 않으면 이 컴퓨터가 보인 코드를 코디네이터의 웹에 친다(`--knock`).
- `-Lanes <수>`: 레인 수다. 주지 않으면 1 이다. 스크립트는 늘 `--lanes` 를 넘긴다. 이미 있는 `worker.toml` 의 값과 다르면 바꾸지 않고 알린다(NW132).
- `-Wheel <파일>`: 릴리스 대신 이 파일을 깐다. 시험용이다. 사용자가 준 파일이라 지문을 견주지 않는다고 찍는다.

WSL2 워커의 한 줄 설치는 브랜치 `feat/wsl-worker-one-command-install` 에서 만드는 중이고 아직 올리지 않았다. 네이티브 설치는
그 브랜치가 머지된 뒤의 모양을 따른다. 옵션 이름, 단계를 말하는 문장, 다시 실행했을 때의 태도, 종료 코드가 여기에 든다. PR9
는 그 브랜치와 PR #345 가 머지된 뒤에 시작하고 다른 점이 있으면 그쪽에 맞춘다. 스크립트는 형제 브랜치
`feat/wsl-worker-start-from-windows`(PR #345, §5)가 다루는 `examples/windows/` 에 함께 둔다.

**단계.** 설치는 단계마다 먼저 보고 이미 됐으면 건너뛴다. 그래서 중간에 끊겨도 같은 줄을 다시 실행하면 된다.

| # | 하는 쪽 | 일 | 안 되면 |
|---|---|---|---|
| 1 | ps1 | Windows 11(빌드 22000 이상) x64 이고 **승격되지 않은** 창인지 본다. 파일을 만들기 전에 끝난다 | 아무것도 안 바꾸고 한 줄 · 종료 2. 승격 창이면 다른 계정의 프로필에 깔릴 수 있다 |
| 2 | ps1 | Python 3.11.4 이상을 찾는다. `WindowsApps` 의 것은 없는 것으로 친다(M17). 없으면 winget 으로 `Python.Python.3.12` 를 사용자 범위로 | winget 이 없으면 받을 주소 한 줄 · 종료 1 |
| 3 | ps1 | `%LOCALAPPDATA%\Programs\rcm\venv` 를 만든다. 표지 파일이 없는 폴더가 이미 있으면 건드리지 않는다. `rcm version` 이 받으려는 판과 같으면 건너뛴다. 있는데 `rcm version` 이 안 되면 자기가 만든 폴더(표지 파일이 있는 것)만 지우고 다시 만든다 | 종료 1. 설치본이 도는 중이면 아무것도 지우지 않고 걸린 프로세스의 pid 와 실행 파일 이름, 끝내는 줄을 찍는다 |
| 4 | ps1 | 자기 태그의 wheel 을 받아 GitHub API 의 `digest` 와 `Get-FileHash` 로 견준 뒤(`-Wheel` 이면 견주지 않는다) 의존성 없이 깐다(F45). 3 에서 판이 같았으면 건너뛴다. 설치본이 도는 중이면 깔지 않는다 | digest 가 없거나 다르면 깔지 않는다 · 종료 1 |
| 5 | `worker_install` | git 을 찾고 없으면 winget 으로 `Git.Git` 을 사용자 범위로 | 경고하고 계속한다. `git_ref` 프리셋만 못 돈다 |
| 6 | `worker_install` | `rcm setup --role worker --knock`(`-Pair` 면 `--pair`). 짝지은 `worker.toml` 이 있고 신원 · 토큰이 맞으면 건너뛴다. 안 맞으면 덮지 않고 `--force config` 를 말한다 | setup 의 문장 · 종료 1 |
| 7 | `worker_install` | `%LOCALAPPDATA%\Programs\rcm\bin` 에 `rcm.exe` 를 두고(지문이 같으면 건너뛴다. 설치본이 도는 중이면 바꾸지 않는다) 사용자 `Path` 끝에 더한다 | 경고하고 계속한다 |
| 8 | `worker_install` | 같은 이름의 작업이 있으면 XML 의 세 값(아래)을 견주어 같을 때만 건너뛴다. 없으면 `schtasks.exe` 하나만 승격해 부른다(`ShellExecuteExW` 의 `runas`). 등록하면 바로 뜬다. 등록한 뒤 작업의 XML 을 다시 읽어 쓴 것과 견준다 | 거절(오류 1223)하면 설정은 남기고 관리자 창에 칠 줄을 찍는다 · 종료 1. 어느 쪽이든 세 값이 다르면 지우는 줄을 찍는다 · 종료 1. XML 을 읽지 못하면 한 줄 · 종료 1 |
| 9 | `worker_install` | 60 초까지 `rcm worker --check` 를 되풀이해 `worker state` 가 등록됨인지 본다(F41) | 로그의 마지막 줄들과 로그 위치 · 종료 1 |

**워커가 도는 컴퓨터에서 다시 실행할 때.** 설치본이 도는 중이면 venv 와 `rcm.exe` 를 바꾸지 않는다(NW120). 도는 중인지는
작업의 상태가 아니라 실행 파일의 경로가 설치 venv 아래인 프로세스가 있는지로 본다. 그래서 터미널에서 띄운 워커도 걸린다.
설치 자신과 그 조상 프로세스는 모두 조회에서 뺀다. 조회 전체가 실패하거나 자기 pid 의 경로도 못 읽으면 도는 중으로
친다(NW130 · NW131). 자기 것은 읽히는데 다른 하나의 경로만 비면 그 하나는 무시한다. 폴더 이름 바꾸기로는 알 수 없다(M22).
venv 의 워커와 부팅 작업의 지킴이가 이 조회에 보이는지는 PR9 가 잰다(§3.3). 보이지 않으면 등록된 작업이 있는 동안 venv 를
바꾸지 않는 쪽으로 물러난다.

판이 다르면 워커가 서버 버전을 스스로 따라간다(§4.11)는 한 줄을 찍고 설치본을 그대로 둔다. 더 새 판을 설치하려는데 워커가
도는 중이면 멈추는 줄과 「멈춘 뒤 다시 실행하라」를 이어서 찍는다. 어느 쪽이든 나머지 단계로 가고 종료 코드는 그 단계들이
정한다.

venv 가 망가져 다시 만들어야 하는데 설치본이 도는 중이면 아무것도 지우지 않고 종료 1 로 끝난다. 이때 걸린 프로세스의 pid 와 실행 파일 이름을 찍는다. 등록된 작업이 도는 중이면 작업을
끝내는 줄을 함께 찍고 아니면 그 워커를 띄운 터미널에서 Ctrl-C 로 끝내라는 줄을 함께 찍는다. 설치는 프로세스를 끝내지 않는다.

venv 폴더가 있는데 표지 파일이 없으면 설치가 만든 것이 아니다. 그 폴더는 건드리지 않고 종료 1 로 끝난다(NW133).

**등록한 작업 확인하기.** 등록한 뒤 작업의 XML 을 다시 읽는다. `UserId` 는 SID 로 풀고 `RunLevel` 과 명령 · 인자는 앞뒤
빈칸을 뺀 값으로 견준다. 하나라도 쓴 것과 다르면 지우는 줄을 찍고 종료 1 로 끝난다(NW128). 지우는 줄은 작업을 끝낸 뒤
지운다. 같은 이름의 작업이 이미 있을 때도 같은 세 값을 견준다. 다르면 건너뛰지 않고 지우는 줄을 찍은 뒤 종료 1 로
끝난다(NW129). XML 을 읽지 못하면 맞는지 모르는 것이므로 한 줄을 찍고 종료 1 로 끝난다. 보통 창에서 읽을 수 있는지는 B6 이
잰다. 읽지 못하거나 꼴만 다르다고 나오면, 또는 다른 관리자가 등록한 작업을 보통 창에서 읽지 못하면(B14) PR9 를 시작하기 전에
이 확인을 다시 설계한다. 등록과 확인 사이에 작업이 이미 떴을 수 있다. 그래서 이 확인은 바꿔치기를 막지 못하고 알아채기만
한다(§9 R17).

종료 코드 0 은 등록된 워커를 본 것이다(결정 485). 1 은 덜 됐고 다시 실행하면 이어지는 것이다. 2 는 이 컴퓨터나 이 창에서 안
되거나 `-Pair` 에 `-Server` 가 없는 것이다. 이 셋은 `rcm` 의 종료 코드 계약과 별개다.

rcm 코드와 Python 은 승격해 돌지 않는다(결정 475). 승격된 창인지는 두 곳에서 검사한다. ps1 의 검사가 먼저이고 파일을 만들기
전에 끝난다(NW126). `worker_install` 에도 승격 여부를 묻는 파이썬 함수를 두고 시험이 그 함수를 바꿔 끼운다(NW115).

사용자 `Path` 는 레지스트리에서 펼치지 않고 읽어 `REG_EXPAND_SZ` 로 다시 쓴다. `[Environment]::SetEnvironmentVariable` 은
펼친 값을 쓰므로 사용하지 않는다(M17).

ps1 은 ASCII 만 쓴다. Windows PowerShell 5.1 이 BOM 없는 UTF-8 을 ANSI 로 읽기 때문이다. 할 일의 대부분은 파이썬에 둔다.
`rcm/ci`(macOS)가 PowerShell 을 못 돌리기 때문이다. wheel 의 지문은 ps1 이 `Get-FileHash` 로 설치 전에 견준다. 검사하지 않은
wheel 의 코드로 그 wheel 을 검사하지 않기 위해서다. macOS 에서는 ps1 의 글을 보고 순서를 잠근다(NW126 · NW127 · NW131).

설치하는 버전은 기본으로 스크립트 자신의 릴리스 태그다. ps1 은 자기 판을 글자로 갖고 릴리스 커밋이 `__version__` 과 함께
올린다(NW134). 코디네이터와 버전이 다르면 첫 시작에서 따라간다(§4.11). 그러려면 코디네이터가 먼저 이 마일스톤이 든
버전이어야 한다(결정 479). 아니면 표의 9 번 단계가 실패로 말한다.

짝짓기 코드는 자동으로 넣지 않는다. 코드는 서버를 맡은 사람이 이 컴퓨터를 믿는다는 확인이라 없앨 수 없고 인자로도 받지
않는다(`setup.py:1253`).

## 5. 작업 분할과 병렬

PR2 부터 PR6 까지의 `src/` 파일은 서로 겹치지 않는다. 폴더를 적지 않은 파이썬 파일은 `src/remote_ci_monitor/` 아래에 있다.

물결은 함께 시작할 수 있는 PR 의 묶음이다. 표의 레인은 PR 이 머지되기 전에 거치는 검사 단계의 묶음이다. full 은 실기(실제
서버와 워커를 띄워 보는 확인)와 엣지 감사까지 거치고 short 는 둘을 거치지 않는다. PR1 부터 PR7 까지의 레인은 질문 5 의
답으로 정해졌다. PR1 만 short 이고 나머지 여섯은 full 이다(결정 473). 그 답은 PR 일곱 개를 놓고 나왔다. 새로 생긴 PR8 과 PR9
도 오너의 답으로 full 이다(결정 487, 말 7).

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 같이 도는 것 | owns | shared · 머지 순서 | 레인 추천 |
|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m5y-native-windows-worker-workplan` | 이 명세 + PLAN E1 ~ E4 | — | 0 | — | `docs/m5y-workplan.md` · `PLAN.md` | — | — |
| PR1 | `feat/windows-process-tree-primitives` | 새 모듈 넷(§4.1, `GetUserProfileDirectoryW` 포함). 부르는 곳 없음 | PR0 머지 | 1 | — | `core/winrules.py` · `winapi.py` · `winproc.py` · `winfiles.py` · `tests/test_win_rules.py` · `tests/test_win_primitives.py` | `scripts/mutcheck.py` 더하기만 | short — 부르는 코드가 없어 사용자도 wire 도 닿지 않는다. 동시성 · 보안 조건은 부르는 PR(모두 full)이 다시 본다 |
| PR2 | `feat/windows-job-process-tree` | 잡 트리 · 환경 · 도구 · 세션 · 고아 · `writer_alive` 의 산 판정 · 종료 코드 · Windows 의 경로 지우기(§4.2 ~ §4.4) | PR1 머지 | 2 | PR3 PR4 PR5 PR6 | `runner.py` · `remote_worker.py` · `core/jobenv.py` · `core/outcome.py` · `tests/test_win_jobs.py` · `tests/test_win_sessions.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — 동시성 · 재시작 · 신호 |
| PR3 | `feat/windows-private-state-files` | 비밀 파일 · 상태 파일(§4.6) | PR1 머지 | 2 | PR2 PR4 PR5 PR6 | `config.py` · `submissions.py` · `pair_state.py` · `tests/test_win_secret_files.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — 보안: 토큰 파일 |
| PR4 | `feat/windows-fail-closed-workspace` | 풀기 · 수집 · 스냅샷 · git(§4.5) | PR1 머지 | 2 | PR2 PR3 PR5 PR6 | `materialize.py` · `collect.py` · `gitops.py` · `client.py` · `apply.py` · `core/snapshot.py` · `tests/test_win_workspace.py` · `tests/test_win_snapshot.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — 보안: tar · 경로 |
| PR5 | `feat/windows-host-sampling` | 호스트 사실 · 표본 · 프로브(§4.7) | PR1 머지 | 2 | PR2 PR3 PR4 PR6 | `hostsample.py` · `core/hostparse.py` · `tests/test_win_host.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — wire: 호스트 키에 새 값(`os`, null load) |
| PR6 | `feat/windows-worker-starts-at-boot` | setup · 부팅 작업 XML · 지킴이 · doctor(§4.8) · 관리자 승인 측정 B1 ~ B14 와 B16 | PR1 머지 | 2 | PR2 PR3 PR4 PR5 | `setup.py` · `core/setup.py` · `doctor.py` · `core/doctor.py` · `worker_keeper.py` · `scripts/acceptance/m5y_boot_task.py` · `tests/test_win_autostart.py` · `tests/test_win_doctor.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — 재시작 규칙, 비밀이 든 설정 쓰기, 관리자 승인 |
| PR7 | `feat/windows-native-run-enable` | 관문을 명령별로 · SIGBREAK · 출력 · 시간대 · 문서 · 실기(PR8 과 PR9 의 행은 빼고)(§4.9 · §4.10 · §1.1) | PR2 ~ PR6 **모두** 머지 | 3 | — | `cli.py` · `worker_launch.py` · `core/render_text.py` · `pyproject.toml` · `README.md` · `README.ko.md` · `docs/usage.md` · `docs/usage.ko.md` · `docs/commands.md` · `docs/commands.ko.md` · `docs/configuration.md` · `docs/operating.md` · `docs/acceptance/plan-conformance-checklist.md` · `PLAN.md` · `scripts/acceptance/m5y_live.py` · `tests/test_win_commands.py` · `tests/test_win_output.py` · §1.1 의 시험 파일 | `CHANGELOG.md` · `scripts/mutcheck.py` | full — 사용자에게 처음 보이는 PR. 보안 · 재시작 · 실기 |
| PR8 | `feat/windows-worker-follows-server-version` | 따라가기를 Windows 에서도(§4.11) · 앞단 · 캐시 DACL | PR7 머지 | 4 | PR9 | `follow.py` · `winhop.py` · `winfiles.py`(더하기만) · `cli.py` · `docs/operating.md` · `tests/test_win_follow.py` · `tests/test_follow_cli.py` · `tests/test_follow_rules.py` | `CHANGELOG.md` · `scripts/mutcheck.py` · `winapi.py` 더하기만. `docs/usage.md` · `docs/usage.ko.md` · `PLAN.md` 는 PR9 보다 **먼저** 머지 | full — 재시작 · 동시성 · 받은 코드 실행 |
| PR9 | `feat/windows-worker-one-command-install` | 한 줄 설치(§4.12) | PR7 머지, PR #345 머지, `feat/wsl-worker-one-command-install` 머지 | 4 | PR8 | `worker_install.py` · `examples/windows/rcm-native-worker.ps1` · `CONTRIBUTING.md`(「Releasing」 1번에 ps1 의 판) · `tests/test_win_install.py` | `CHANGELOG.md` · `scripts/mutcheck.py` · `winapi.py` 더하기만. `docs/usage.md` · `docs/usage.ko.md` · `PLAN.md` 는 PR8 **다음** | full — 보안: 받은 파일 설치, 관리자 승인, 짝짓기 |

머지 순서는 PR0, PR1, 그다음 PR2 · PR3 · PR4 · PR5 · PR6, 그다음 PR7, PR8, PR9 다. 가운데 다섯은 순서를 가리지 않는다. PR8
과 PR9 는 같이 만들고 PR8 을 먼저 머지한다. 설치한 워커가 서버가 올라간 뒤에도 잡을 받으려면 PR8 이 있어야 하기 때문이다.

물결 2 에서 겹치는 파일은 `CHANGELOG.md` 와 `scripts/mutcheck.py` 뿐이다. 뒤에 머지하는 쪽이 `dev` 를 먼저 받고 `rcm/ci` 를
다시 돌린다.

PR 하나만 머지돼도 되는 까닭은 이렇다. PR1 부터 PR6 까지 Windows 에서 `rcm` 은 한 줄을 찍고 종료 2 로 끝난다. macOS 와 Linux
에서는 Windows 가지에 들어가지 않는다. 모든 OS 에서 바뀌는 동작은 하나다. 종료 코드 요약의 범위이고 POSIX 는 그 값을 낼 수
없다. 공개 오류 문구의 경로 지우기는 Windows 에서만 바뀐다(결정 484). PR8 은 BOOT 의 글을 모든 OS 에서 바꾸지만(F37) macOS
와 Linux 의 동작은 같다. 기존 `tests/test_follow_exec.py` 가 그대로 초록인 것과 NW107 로 확인한다.

레인이 full 인 PR2 ~ PR6 의 실기에서는 macOS 시험 서버로 비회귀만 본다. Windows 에서는 아직 `rcm` 을 띄울 수 없기 때문이다.
그래서 PR6 은 Windows 에서 §3.3 의 B 표만 잰다. Windows 실기 행은 PR7(2판의 행들과 부팅 행), PR8(NW104 ~ NW106 · NW123),
PR9(NW117 · NW120)에 있다.

질문 1 의 답 b 로 PR6 을 다시 계획했다. 질문 3 의 답 b 로 PR8 을 더하고 말 6 으로 PR9 를 더했다.

PR 마다 새 브랜치와 새 워크트리를 만들고 그 안에 자기 `.venv` 를 둔다. 머지한 뒤에 지운다(말 4).

함께 진행하는 형제 작업이 셋 있다. 하나는 브랜치 `ci/linux-checks-as-rcm-preset`(PR #344, `scripts/ci/linux_checks.sh` ·
`CONTRIBUTING.md` · `CHANGELOG.md`)다. 둘째는 브랜치 `feat/wsl-worker-start-from-windows`(PR #345, `.gitattributes` ·
`examples/windows/` · 문서)다. 셋째는 브랜치 `feat/wsl-worker-one-command-install`(WSL2 워커의 한 줄 설치)이다. 앞의 둘은
열려 있고 셋째는 만드는 중이며 아직 올리지 않았다. `CHANGELOG.md` 와 문서의 Windows 절이 겹칠 수 있다. PR7 은 앞의 둘이
머지된 뒤의 `dev` 에서 문서를 쓴다. PR9 는 둘째와 셋째가 머지된 뒤의 `dev` 에서 시작한다.

`PLAN.md` 에서 고칠 곳은 아래 표와 같다.

| # | 자리 | 고침 | PR |
|---|---|---|---|
| E1 | `PLAN.md:1` | 버전 줄을 v2.18 로 | PR0 |
| E2 | `PLAN.md:18` 뒤(v2.17 문단 다음) | v2.18 문단: M5y 명세, 결정 447 ~ 487, DB v27 그대로 | PR0 |
| E3 | M5x 마일스톤 줄(`PLAN.md:644`) 뒤 | M5y 마일스톤 줄 | PR0 |
| E4 | 결정 번호 문단(`PLAN.md:768`) | 447 ~ 487 은 `docs/m5y-workplan.md` §11 | PR0 |
| E5 | `PLAN.md:36` 이식성 | 코디네이터는 macOS · Linux, 워커와 클라이언트는 Windows 도. PR7 전까지는 지금 문장이 사실이다 | PR7 |
| E6 | 「패키지·모듈 구조」(`PLAN.md:543`) | 새 모듈 다섯 | PR7 |
| E7 | 「패키지·모듈 구조」 | `winhop.py`. 따라가기가 Windows 에서도 된다(결정 172 를 477 이 좁힘) | PR8 |
| E8 | 「패키지·모듈 구조」 | `worker_install.py` | PR9 |

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 · `tools/scenario_trace.py docs/m5y-workplan.md` | PR0 | — | [x] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 | PR0 | 0 | [x] |
| 2 | 결정 페이지: 질문 1 ~ 6(레인 포함) · 답을 §11 에 | — | 1 | [x] |
| 3 | PLAN E1 ~ E4 · 4판의 마지막 라운드 · PR0 머지 | PR0 | 2 | [x] |
| 4 | 새 모듈 넷 + 순수 · 가짜 api 시험 + Windows 전용 시험 | PR1 | 3 | [ ] |
| 5 | 잡 트리 · 멈춤 · 남은 멤버 · 표식 잡 · 종료 코드 | PR2 | 4 | [ ] |
| 6 | 환경 · 도구 · Windows 경로 지우기 · 세션 잠금 · 고아 판정 · `writer_alive` | PR2 | 4 | [ ] |
| 7 | 비밀 파일 쓰기 · 검사 · 상태 파일 · 취소 토큰 잠금 | PR3 | 4 | [ ] |
| 8 | 이름 검사 · 심링크 · 수집 · 받는 쪽 · 스냅샷 · git | PR4 | 4 | [ ] |
| 9 | 사실 · 표본 · 프로브 | PR5 | 4 | [ ] |
| 10 | setup · 부팅 작업 XML · 지킴이 · doctor | PR6 | 4 | [ ] |
| 11 | 관리자 승인 측정 B1 ~ B14 와 B16(§3.3)을 오너와 한자리에서 · 값을 PR6 본문에 | PR6 | 10 | [ ] |
| 12 | 명령별 관문 · SIGBREAK · 출력 · 시간대 · `shelf get` 이름 검사 | PR7 | 5 ~ 11 | [ ] |
| 13 | 문서(영 · 한) · PLAN E5 · E6 · classifier · 잠금 시험 고침(§1.1) | PR7 | 12 | [ ] |
| 14 | `scripts/acceptance/m5y_live.py` 와 PR7 의 Windows 실기 행(§7.4) | PR7 | 12 | [ ] |
| 15 | 앞단 · 캐시 DACL · BOOT · 드레인 열기 · 문서 · PLAN E7 | PR8 | 12 ~ 14 | [ ] |
| 16 | 따라가기 실기: 올리기 · 되돌리기 · 클라이언트 | PR8 | 15 | [ ] |
| 17 | 설치 스크립트 · `worker_install` · 지우는 줄 · PLAN E8 | PR9 | 12 ~ 14, PR #345 머지, WSL 한 줄 설치 머지 | [ ] |
| 18 | 설치 실기(rcm 이 없는 자리에서) | PR9 | 16 · 17 | [ ] |
| 19 | PR 마다: Windows 에서 돌린 전용 시험 출력(§7.3)을 PR 본문에 | PR1 ~ PR9 | — | [ ] |
| 20 | PR 마다: 변이(§7.2)가 들어갔고 빨개진다 | PR1 ~ PR9 | — | [ ] |
| 21 | PR 마다: 기존 시험의 단언이 약해지지 않았다(§1.1 의 시험만 고친다) | PR2 ~ PR9 | — | [ ] |
| 22 | 릴리스(버전은 메인 세션. 릴리스 커밋이 ps1 의 판을 `__version__` 과 함께 올리고 README 에 설치 한 줄을 넣는다) · dev→main 개인정보 점검(§8) | 릴리스 | 12 ~ 18 | [ ] |
| 23 | 코디네이터를 새 판으로 올린다(오너) | — | 22 | [ ] |
| 24 | 다른 Windows 11 컴퓨터에서 한 줄을 실행한다(오너) | — | 23 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 scenario-author 가 쓴 NW1 ~ NW30 에서 만들었다. scenario-author 는 설계를 정하기 전에 시나리오 표를 따로 쓰는
에이전트다. 한 행에 결과가 여럿이면 나눴다. 뺀 것과 고친 것은 §12 에 있다.

「어디서」 칸의 뜻은 이렇다.

- `단위`: `rcm/ci`(macOS)가 돌린다. Windows 가지는 가짜 api 로 탄다.
- `단위(win)`: 진짜 Windows API 를 쓴다. Windows 에서만 돌고 `rcm/ci` 는 건너뛴다.
- `(live)`: PR7 · PR8 · PR9 가 저마다 자기 행을 Windows 에서 시험 서버에 붙여 돌린다(§7.4).

<!-- scenario-prefix: NW -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| NW1 | 고아 판정: `proc.json` 의 pid 가 지금은 상관없는 산 프로세스다 | 그 프로세스가 판정 뒤에도 살아 있고 `os.kill` · 끝내기 · Ctrl-Break 호출이 0 회 | 단위 · 단위(win) `tests/test_win_sessions.py` | PR2 |
| NW2 | 고아 판정: 산 프로세스의 생성 시각이 적은 것과 다르다 | 확인됨 | 단위 `tests/test_win_sessions.py` | PR2 |
| NW3 | 한 세션 폴더를 두 프로세스가 잠그려 한다 | 둘째는 못 잠근다. 첫째를 강제로 끝내면 5 초 안에 잠긴다 | 단위(win) `tests/test_win_sessions.py` | PR2 |
| NW4 | 일반 잡이 도는 중에 워커만 강제로 끝내고 유예 안에 다시 띄운다 | 잡이 `lost` / `worker_restarted_without_job`, `rcm wait` 종료 3 | 실기 (live) | PR7 |
| NW5 | 워커가 돌아오지 않는다(짧은 유예 설정) | 유예 전에는 `running`, 유예 뒤 30 초 안에 `lost`, `rcm wait` 종료 3 | 실기 (live) | PR7 |
| NW6 | 보고 큐 파일을 다른 핸들이 읽는 중에 바꾼다 | 읽는 쪽이 닫으면 2 초 안에 새 내용이고, 그 사이 파일은 늘 온전한 JSON | 단위 · 단위(win) `tests/test_win_sessions.py` | PR2 |
| NW7 | `irreversible` 잡이 도는 중에 워커를 강제로 끝내고 다시 띄운다 | 명령이 정확히 한 번 돌았다(표시 파일 한 줄) | 실기 (live) | PR7 |
| NW8 | `irreversible` 잡을 멈춘 뒤 활성 프로세스 수를 못 읽는다 | `group_gone` 이 참이 아니다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW9 | 자식과 손자가 있는 잡을 취소한다(하나는 Ctrl-Break 를 무시, 하나는 콘솔에서 떼어 냄) | Ctrl-Break 가 먼저 가고, `grace_seconds` 전에는 끝내기를 안 부르고, `grace_seconds` + 5 초 안에 트리가 0 | 단위 · 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW10 | 명령이 `7` 로 끝난다 | 결과의 종료 코드 7 | 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW11 | Windows 콘솔의 `rcm run` 에 Ctrl-C | `detached from job #N` 과 종료 3 이고, 잡은 이어져 `succeeded` | 실기 (live) | PR7 |
| NW12 | 취소 토큰 파일 · 짝짓기 상태 파일 | 나 · SYSTEM · Administrators 말고는 허용 항목이 없고 상속이 끊겨 있다 | 단위(win) `tests/test_win_secret_files.py` | PR3 |
| NW13 | `rcm setup --role worker --pair`: 코드를 프롬프트에 친다 | 코드 · 토큰 · `pair_secret` 이 stdout · stderr · 로그 · 상태 파일 어디에도 없다 | 실기 (live) | PR7 |
| NW14 | 워커 환경에 비밀 이름(`RCM_TOKEN`, 가짜 비밀)이 있다 | 잡 환경에 그 이름이 없다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW15 | 스냅샷에 쓸 수 없는 이름이 하나 있다(`C:evil.txt`, `..\..\outside.txt`, `CON`, `NUL.txt`, `a.txt:stream`, 끝의 점, 끝의 빈칸 — 하나씩) | `snapshot_rejected` 이고 워크스페이스 안팎에 생긴 파일이 0 | 단위 `tests/test_win_workspace.py` | PR4 |
| NW16 | 스냅샷에 `Readme.md` 와 `readme.md` 가 같이 있다 | `snapshot_rejected` 이고 생긴 파일이 0 | 단위 `tests/test_win_workspace.py` | PR4 |
| NW17 | 명령은 끝났는데 떼어 낸 자식이 워크스페이스의 파일을 쥐고 있다 | 자식이 끝나고 워크스페이스가 5 초 안에 지워진다 | 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW18 | 전역 `core.autocrlf=true` 인 워커의 `git_ref` 체크아웃 | LF 스크립트의 sha256 이 커밋의 것과 같다 | 단위 `tests/test_win_workspace.py` | PR4 |
| NW19 | 잡이 `::rcm::step::name` 을 `\r\n` 으로 찍는다 | 스텝 이름이 `name`(뒤에 `\r` 없음) | 단위 `tests/test_win_jobs.py` | PR2 |
| NW20 | 데이터 폴더에 한글과 빈칸이 있고 입력이 `k=값` 이다 | 잡 로그의 현재 폴더와 입력이 글자 그대로다 | 실기 (live) | PR7 |
| NW21 | 프리셋이 `bash` 를 요구하고 PATH 에 없다 | 그 워커의 판정이 「할 수 없음」이고 빠진 도구 이름이 `bash` 다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW22 | 지킴이: 워커가 종료 1 로 죽는다 | 다시 띄운다: 10 초 전에는 아니고 12 초 안에(가짜 시계) | 단위 `tests/test_win_autostart.py` | PR6 |
| NW23 | Windows 표본 두 번 | `load` 가 null(0 이 아님), 메모리 총량이 양수, 둘째 표본의 `cpu.busy` 가 0 이상 100 이하 | 단위 · 단위(win) `tests/test_win_host.py` | PR5 |
| NW24 | cp949 환경에서 `rcm top --json` 을 파이프로 보낸다(한글 이름과 `—`) | 바이트가 UTF-8 JSON 으로 읽힌다 | 단위 `tests/test_win_output.py` | PR7 |
| NW25 | `docs/commands.md` 의 클라이언트 명령과 `--help`, `rcm worker --check` 를 시험 서버에 하나씩 | 어느 것도 traceback 이 없고 문서의 종료 코드다 | 실기 (live) | PR7 |
| NW26 | 시간대 이름을 못 찾는 클라이언트의 `rcm top` | 시각이 이 컴퓨터 로컬이고, 옆에 서버의 시간대 이름이 안 붙는다 | 단위 `tests/test_win_output.py` | PR7 |
| NW27 | 따라가기를 끈(`RCM_CLIENT_VERSION=installed`) Windows 워커의 등록을 다른 버전의 서버가 거절한다 | 종료 2 이고 내려받은 클라이언트 폴더가 안 생긴다 | 단위 `tests/test_win_commands.py` | PR7 |
| NW28 | 이 빌드의 Windows 클라이언트가 v0.15.1 서버에 잡을 내고 기다린다 | `rcm run` 이 잡의 결과로 끝난다(종료 0) | 실기 (live) | PR7 |
| NW29 | macOS 에서 워커가 잡 하나를 돌린다 | Windows 가지가 한 번도 안 불린다(`winapi` 의 DLL 열기 0 회) | 단위 `tests/test_win_jobs.py` | PR2 |
| NW30 | Windows 에서 §4.10 의 거절 목록을 하나씩 | stderr 한 줄 · 종료 2 이고 대상 `data_dir` 에 생긴 파일이 0 | 단위 `tests/test_win_commands.py` | PR7 |
| NW31 | 트리를 만들 때 잡 배정이 실패한다 | 멈춘 프로세스가 끝나고 재개 호출이 0 회 | 단위 `tests/test_win_primitives.py` | PR1 |
| NW32 | 트리를 쥔 프로세스가 강제로 끝난다 | 떼어 낸 손자까지 5 초 안에 0. 가짜 api 에서는 배정 전에 `KILL_ON_JOB_CLOSE` 를 켠 호출이 있다 | 단위 · 단위(win) `tests/test_win_primitives.py` | PR1 |
| NW33 | macOS · Linux 에서 새 모듈을 import 한다 | 예외가 없고 Windows DLL 을 안 연다 | 단위 `tests/test_win_primitives.py` | PR1 |
| NW34 | 고아 판정: 산 프로세스의 생성 시각을 못 읽는다(접근 거부) | 모름이고, 2 초 이상 5 초 미만에 돌아온다 | 단위 `tests/test_win_sessions.py` | PR2 |
| NW35 | 잡이 시한을 넘긴다 | `timed_out` 이고 `grace_seconds` + 5 초 안에 트리가 0 | 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW36 | 명령이 0xC0000005 로 죽는다 | 종료 코드 3221225477 이고 요약에 그 수가 있다(`exit ?` 아님) | 단위 `tests/test_win_jobs.py` | PR2 |
| NW37 | 콘솔 전체의 Ctrl-Break 로 잡이 먼저 0xC000013A 로 끝나고 워커가 1 초 안에 멈춤을 안다 | `lost`(`failed` 아님) | 단위 `tests/test_win_jobs.py` | PR2 |
| NW38 | 아무도 멈추지 않았는데 명령이 0xC000013A 로 끝난다 | `failed` 이고 1 초 이상 3 초 미만에 정해진다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW39 | 기본 `env_passthrough` 로 `python` 잡이 소켓을 연다 | 성공(종료 0) | 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW40 | 요구한 도구가 워크스페이스(현재 폴더)에만 있고 PATH 에는 없다 | 못 찾음으로 판정하고 그 파일을 안 띄운다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW41 | PATH 에 있는 `.cmd` 를 이름만으로 쓴다 | 검사가 찾은 그 절대 경로가 뜬다 | 단위 · 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW42 | Windows 워커의 오류 문구에 역슬래시 드라이브 경로(빈칸 든 사용자 폴더) · UNC 경로 · `https://` 주소가 있다 | 공개 문구에 그 두 경로의 글자가 하나도 없고 `https:` 는 남는다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW43 | 비밀 파일에 Users 읽기 허용을 더한 뒤 읽는다 | 거절하고, 안내한 `icacls` 줄을 돌리면 다음 읽기가 된다 | 단위(win) `tests/test_win_secret_files.py` | PR3 |
| NW44 | 비밀 파일의 DACL 을 못 읽는다 | 거절(통과 아님) | 단위 `tests/test_win_secret_files.py` | PR3 |
| NW45 | 두 프로세스가 취소 토큰 파일에 동시에 적는다 | 두 항목이 다 남는다 | 단위(win) `tests/test_win_secret_files.py` | PR3 |
| NW46 | 짝짓기 상태 파일을 쓴다 | 파일에 `\r` 이 없고 다시 읽은 값이 같다 | 단위(win) `tests/test_win_secret_files.py` | PR3 |
| NW47 | 심링크를 만들 권한이 없는 워커가 링크 든 스냅샷을 받는다 | `snapshot_rejected`(복사본으로 돌리지 않는다) | 단위 `tests/test_win_workspace.py` | PR4 |
| NW48 | 풀면 260 자 이상인 경로가 있고 긴 경로가 꺼져 있다 | `snapshot_rejected` 이고 생긴 파일이 0 | 단위 `tests/test_win_workspace.py` | PR4 |
| NW49 | 산출물 폴더 안에 밖을 가리키는 정션이 있다 | 그 아래 파일이 묶음에 없다 | 단위(`is_reparse` 를 바꿔 끼움) · 단위(win) `tests/test_win_workspace.py` | PR4 |
| NW50 | Windows 클라이언트가 적용할 산출물 묶음에 `C:evil.txt` 가 있다 | 쓴 파일이 0 이고 실패로 끝난다 | 단위 `tests/test_win_snapshot.py` | PR4 |
| NW51 | Windows 클라이언트가 git 에 100755 로 든 스크립트를 보낸다 | 목록의 모드가 100755 | 단위 `tests/test_win_snapshot.py` | PR4 |
| NW52 | git 이 아닌 폴더를 Windows 클라이언트가 두 번 보낸다 | 경로가 `/` 이고 두 `tree_hash` 가 같다 | 단위 `tests/test_win_snapshot.py` | PR4 |
| NW53 | Windows 의 호스트 사실 | 예외가 없고 `os` 가 `windows` | 단위 · 단위(win) `tests/test_win_host.py` | PR5 |
| NW54 | 호스트 id 를 두 번 읽는다 | 서버에 가는 값이 같고 그 안에 `MachineGuid` 원문이 없다 | 단위 `tests/test_win_host.py` | PR5 |
| NW55 | 프로브가 자식을 남기고 시한을 넘긴다 | 시한 + 5 초 안에 자식까지 없다. 가짜 `winproc` 에서는 트리 끝내기를 한 번 부른다 | 단위 · 단위(win) `tests/test_win_host.py` | PR5 |
| NW56 | 지킴이: 워커가 종료 0 으로 끝난다 | 지킴이도 끝나고 워커를 다시 안 띄운다 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW57 | 지킴이: 60 초를 못 채운 실패가 이어진다 | 기다림이 10 · 20 · 40 초로 늘고 300 초를 안 넘는다 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW58 | Windows 의 `rcm setup --role worker` | XML 의 트리거에 `BootTrigger` 가 있고 로그온 트리거가 없으며 `LogonType` 이 `S4U`, `RunLevel` 이 `LeastPrivilege` 이고, 등록 줄이 나오고 `schtasks /Create` 를 부르지 않는다 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW59 | Windows 의 doctor 가 빠진 도구를 안내한다(`darwin` · `linux` 안내만 있음) | 안내가 비어 있고 `darwin` · `linux` 의 설치 명령이 안 나온다 | 단위 `tests/test_win_doctor.py` | PR6 |
| NW60 | 표식 잡의 워커를 강제로 끝낸 뒤 같은 그룹의 다음 잡 | 홀드를 풀기 전에는 `queued`, `rcm release-hold` 뒤 시작 | 실기 (live) | PR7 |
| NW61 | 서버가 꺼진 동안 잡이 끝나고 서버를 켠다 | `rcm logs N` 의 sha256 이 잡이 쓴 것과 같고 끝이 한 번만 기록된다 | 실기 (live) | PR7 |
| NW62 | 50 MB 와 UTF-8 이 아닌 바이트를 찍는 잡 | 잡이 `succeeded` 이고 로그의 마지막 줄까지 순서대로 있다 | 실기 (live) | PR7 |
| NW63 | 시험용 이름으로 등록한 부팅 작업이 띄운 워커를 강제로 끝낸다 | 10 초 이상 30 초 안에 `rcm machines` 에 레인이 다시 보인다 | 실기(관리자 승인) (live) | PR7 |
| NW64 | Windows 워커가 있는 웹 「머신」 탭(390 px · 데스크톱) | 부하 칸이 `—` 이고 브라우저 오류가 0 | 실기 (live) | PR7 |
| NW65 | 터미널의 워커에 Ctrl-Break(잡이 도는 중) | 잡이 `lost`(`failed` 아님) | 실기 (live) | PR7 |
| NW66 | 사람 출력에 cp949 로 못 쓰는 글자가 있다 | 종료 코드가 명령의 것이고 `UnicodeEncodeError` 가 없다 | 단위 `tests/test_win_output.py` | PR7 |
| NW67 | 새 문서의 Windows 절과 코드의 거절 문장 | 글자 그대로 같고, 두 README 와 두 usage 에 「네이티브 Windows 는 지원하지 않는다」는 문장이 없다 | 단위 `tests/test_docs_windows_wsl.py` | PR7 |
| NW68 | Windows 클라이언트의 `rcm shelf get` 이 받은 zip 에 `C:evil.txt` 가 있다 | 쓴 파일이 0 이고 종료 3 | 단위 `tests/test_win_commands.py` | PR7 |
| NW69 | `rcm setup` 의 쓰기 함수 `setup.write_synced` 를 직접 불러 쓴 `worker.toml` | 나 · SYSTEM · Administrators 말고는 허용 항목이 없고 상속이 끊겨 있다 | 단위(win) `tests/test_win_autostart.py` | PR6 |
| NW70 | 서버 설정 `[[tools]]` 의 `install` 에 `any` 와 `linux` 안내가 있고 doctor 가 Windows 다 | `any` 의 글이 나오고 `linux` 의 글은 안 나온다 | 단위 `tests/test_win_doctor.py` | PR6 |
| NW71 | Windows 의 `rcm init` 이 쓴 설정(`cli.py` 의 `write_private`) | 나 · SYSTEM · Administrators 말고는 허용 항목이 없고 상속이 끊겨 있다 | 단위(win) `tests/test_win_commands.py` | PR7 |
| NW72 | 고아 판정: `OpenProcess` 가 87 도 접근 거부도 아닌 오류를 낸다 | 모름이고 끝내기 호출이 0 회 | 단위 `tests/test_win_sessions.py` | PR2 |
| NW73 | 고아 판정: 생성 시각이 같은 프로세스가 2 초 넘게 살아 있다 | 모름이고 끝내기 호출이 0 회 | 단위 `tests/test_win_sessions.py` | PR2 |
| NW74 | 워커의 git 호출이 시한을 넘긴다(git 이 손자를 띄움) | 시한 오류가 나고 5 초 안에 트리가 0. 가짜 `winproc` 에서는 트리 끝내기를 한 번 부른다 | 단위 · 단위(win) `tests/test_win_workspace.py` | PR4 |
| NW75 | Windows 클라이언트가 보낼 폴더 안에 밖을 가리키는 정션이 있다(git 이 아닌 폴더) | 그 아래 파일이 목록에 없고 건너뛴 이름을 한 줄로 알린다 | 단위(`is_reparse` 를 바꿔 끼움) · 단위(win) `tests/test_win_snapshot.py` | PR4 |
| NW76 | 짝짓기 없는 `rcm setup --role worker` 가 쓴 `worker.toml`(`setup._write` 가 `cli.write_private` 를 부른다) | 나 · SYSTEM · Administrators 말고는 허용 항목이 없고 상속이 끊겨 있다 | 단위(win) `tests/test_win_commands.py` | PR7 |
| NW77 | macOS · Linux 워커의 오류 문구에 역슬래시 경로와 `/` 경로가 있다 | 지금의 식이 낸 글자와 똑같다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW78 | Windows: 짝짓기 상태 파일을 쓴 워커가 죽었다 | `pair_state.writer_alive` 가 거짓이고 `os.kill` 호출이 0 회 | 단위 · 단위(win) `tests/test_win_sessions.py` | PR2 |
| NW79 | 바깥 Job Object 안의 프로세스가 안쪽 트리를 쥔 채 강제로 끝난다 | 안쪽 트리가 5 초 안에 0 이고 바깥 잡의 다른 프로세스는 살아 있다 | 단위(win) `tests/test_win_primitives.py` | PR1 |
| NW80 | Windows 에서 git 이 도는 중에 Ctrl-C 가 온다 | 트리 끝내기를 한 번 부른 뒤 `KeyboardInterrupt` 가 그대로 나온다 | 단위 `tests/test_win_workspace.py` | PR4 |
| NW81 | doctor 의 도구 프로브가 손자를 남기고 시한을 넘긴다 | 시한 + 5 초 안에 트리가 0. 가짜 `winproc` 에서는 트리 끝내기를 한 번 부른다 | 단위 · 단위(win) `tests/test_win_doctor.py` | PR6 |
| NW82 | setup 이 쓴 작업 XML | 시간 제한 `PT0S`, 우선순위 5, 배터리 조건 둘이 거짓, `IgnoreNew` | 단위 `tests/test_win_autostart.py` | PR6 |
| NW83 | setup 이 찍은 등록 줄 | `/RP` · `/RU` · `/F` 가 없고 관리자 창에서 치라는 말이 있다 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW84 | 한글 · 빈칸 · `&` 가 든 경로로 만든 작업 XML 을 등록하지 않는 검사(`TASK_VALIDATE_ONLY`)에 넣는다 | Windows 가 받고, 검사 뒤 그 이름의 작업이 없다 | 단위(win) `tests/test_win_autostart.py` | PR6 |
| NW85 | Microsoft Store 판 Python 으로 `rcm setup --role worker` | 한 줄 · 종료 1 이고 쓴 파일이 0 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW86 | 도구가 터미널 PATH 에만 있고 레지스트리의 시스템 · 사용자 PATH 에는 없다 | doctor 가 그 도구를 빠졌다고 말한다 | 단위 `tests/test_win_doctor.py` | PR6 |
| NW87 | 시험용 부팅 작업이 있는 PC 를 다시 시작하고 로그인하지 않는다 | 다른 컴퓨터의 `rcm machines` 에 5 분 안에 레인이 보이고 그 시각이 로그인 시각보다 앞이다 | 실기(오너가 다시 시작) (live) | PR7 |
| NW88 | 부팅 작업의 워커가 잡을 도는 중에 로그오프한다 | 잡이 `succeeded`, `rcm wait` 종료 0 | 실기(오너가 로그오프) (live) | PR7 |
| NW89 | 부팅 작업의 워커가 도는 잡을 `rcm cancel` 한다(잡은 Ctrl-Break 를 받으면 파일에 적는다) | 그 파일이 있고 `grace_seconds` + 5 초 안에 잡의 프로세스가 0 | 실기(관리자 승인) (live) | PR7 |
| NW90 | 빠른 시작이 켜진 PC 를 「종료」하고 전원을 켠 뒤 로그인하지 않는다 | 다른 컴퓨터의 `rcm machines` 에 5 분 안에 레인이 보인다 | 실기(오너가 종료 · 켜기) (live) | PR7 |
| NW91 | 따라가기가 켜진 Windows 의 `rcm worker` 를 시작한다 | 앞단이 `RESTART` 코드로 자식 하나를 띄우고, 앞단은 `data_dir` 에 아무것도 안 만든다 | 단위 `tests/test_win_follow.py` | PR8 |
| NW92 | 자식이 세 번 연달아 갈아타고 3221225477 로 끝난다 | 자식이 한순간에 둘 이상인 적이 없고 앞단의 종료 코드가 3221225477 이고 설치본 프로세스가 워커로 이어지지 않는다 | 단위(win) `tests/test_win_follow.py` | PR8 |
| NW93 | 잡이 도는 중에 앞단을 강제로 끝낸다 | 워커와 잡 트리가 5 초 안에 0 | 단위(win) `tests/test_win_follow.py` | PR8 |
| NW94 | 콘솔 전체에 Ctrl-Break 가 온다 | 앞단이 남아 기다렸다가 자식이 정한 종료 코드를 낸다 | 단위(win) `tests/test_win_follow.py` | PR8 |
| NW95 | Windows 워커가 잡을 도는 중에 heartbeat 가 다른 서버 버전을 말한다 | 새 claim 이 0 이고, 잡의 끝이 보고된 뒤에만 갈아타기를 청한다 | 단위 `tests/test_win_follow.py` | PR8 |
| NW96 | 서버의 wheel 에 `winhop.py` 가 없다(v0.15.1) | 자식을 안 띄우고 `not supported on this platform` 한 줄을 내고 설치본으로 계속한다 | 단위 `tests/test_win_follow.py` | PR8 |
| NW97 | `fcntl` 이 없는 파이썬이 BOOT 로 깨진 캐시 폴더를 띄운다 | 트레이스백 없이 설치본이 돌고 그 폴더에 `.bad` 가 있다 | 단위 · 단위(win) `tests/test_win_follow.py` | PR8 |
| NW98 | 오래된 캐시 폴더를 다른 프로세스가 쓰는 중에 청소가 돈다 | 그 폴더가 온전히 남고, 그 프로세스가 끝난 뒤의 청소가 지운다 | 단위(win) `tests/test_win_follow.py` | PR8 |
| NW99 | 캐시 폴더의 DACL 에 Users 가 있거나 DACL 을 못 읽는다 | 받은 파일이 0 이고 띄운 자식이 0 이며 이유 한 줄이 나온다 | 단위 `tests/test_win_follow.py` | PR8 |
| NW100 | 푼 폴더를 제자리로 옮길 때 잠깐 WinError 5 가 난다 | 2 초 안에 다시 해서 그 버전으로 간다 | 단위 `tests/test_win_follow.py` | PR8 |
| NW101 | wheel 을 받는 중에 프로세스를 강제로 끝내고 다시 시작한다 | 남은 `.tmp-` 폴더를 고르지 않고 다시 받아 서버 버전으로 돈다 | 단위(win) `tests/test_win_follow.py` | PR8 |
| NW102 | 서버의 wheel 에 `remote_ci_monitor/C:evil.py` 가 있다 | 따라가지 않고, 캐시 밖에 생긴 파일이 0 | 단위 `tests/test_win_follow.py` | PR8 |
| NW103 | 따라간 워커가 잡을 띄운다 | 잡의 환경에 `RCM_HOP_HANDLE` 이 없고 잡 프로세스가 그 핸들을 물려받지 않는다 | 단위 · 단위(win) `tests/test_win_follow.py` | PR8 |
| NW104 | 잡이 도는 중에 시험 서버를 다음 버전으로 다시 띄운다 | 잡이 `succeeded` 이고, 그 뒤 `rcm machines` 의 그 워커 버전이 서버와 같다(사람 손 0) | 실기 (live) | PR8 |
| NW105 | 이어서 시험 서버를 앞 버전으로 되돌린다 | 워커의 버전이 앞 버전이고 서버 로그에 wheel 요청이 새로 없다 | 실기 (live) | PR8 |
| NW106 | 버전이 다른 서버에 Windows 의 `rcm run` 이 실패하는 잡을 낸다 | `following server v…` 한 줄이 나오고 종료 1 | 실기 (live) | PR8 |
| NW107 | macOS · Linux 에서 따라간다 | `os.execve` 로 가고 `winhop` 을 안 부른다 | 단위 `tests/test_win_follow.py` | PR8 |
| NW108 | 설치 스크립트의 글자와 부르는 명령 | 모두 ASCII 이고, 부르는 `rcm` 명령 · 플래그가 지금 파서에 있다 | 단위 `tests/test_win_install.py` | PR9 |
| NW109 | 컴퓨터에 `WindowsApps` 의 빈 껍데기 `python.exe` 만 있다 | winget 을 `Python.Python.3.12` 와 사용자 범위로 한 번 부른다(가짜 winget) | 단위(win) `tests/test_win_install.py` | PR9 |
| NW110 | 받은 wheel 의 sha256 이 릴리스의 digest 와 다르다 | 종료 1 이고 깔린 패키지가 없다 | 단위(win) `tests/test_win_install.py` | PR9 |
| NW111 | 다 된 컴퓨터에서 설치를 다시 실행한다 | 종료 0 이고 짝짓기 · 등록 · 승격 호출이 0 회 | 단위 `tests/test_win_install.py` | PR9 |
| NW112 | 관리자 승인 창에서 「아니요」를 누른다 | 종료 1 이고 `worker.toml` 이 남아 있고 관리자 창에 칠 등록 줄이 나온다 | 단위 `tests/test_win_install.py` | PR9 |
| NW113 | 그 뒤 설치를 다시 실행하고 승인한다 | 짝짓기를 다시 안 하고 등록부터 해서 종료 0 | 단위 `tests/test_win_install.py` | PR9 |
| NW114 | 사용자 `Path` 에 `%USERPROFILE%\bin` 이 있다 | 설치 뒤에도 그 항목이 글자 그대로이고 값의 종류가 `REG_EXPAND_SZ` 다 | 단위 `tests/test_win_install.py` | PR9 |
| NW115 | 관리자 창에서 설치를 실행한다(승격 여부를 묻는 `worker_install` 의 함수를 바꿔 끼움) | 종료 2 이고 만든 파일이 0 | 단위 `tests/test_win_install.py` | PR9 |
| NW116 | 설치를 끝까지 돈다(가짜 코디네이터) | 출력과 승격해 부른 명령 줄에 토큰 · `pair_secret` 이 없다 | 단위 `tests/test_win_install.py` | PR9 |
| NW117 | rcm 이 없는 자리(새 계정 · 다른 컴퓨터 · Windows 샌드박스 중 되는 것)에서 ps1 을 `-Wheel` 로 실행한다. 릴리스 태그를 가리키는 한 줄은 릴리스 뒤 §6 24 에서 본다 | 종료 0 이고, `rcm machines` 에 레인이 보이고, 그 워커로 보낸 잡이 `succeeded` | 실기(관리자 승인) (live) | PR9 |
| NW118 | 승격해 부르는 명령 | `schtasks.exe` 한 번뿐이고 Python 과 rcm 은 승격하지 않는다 | 단위 `tests/test_win_install.py` | PR9 |
| NW119 | 등록은 됐는데 워커가 60 초 안에 코디네이터에 등록되지 않는다 | 종료 1(0 아님)이고 워커 로그의 자리와 마지막 줄이 나온다 | 단위 `tests/test_win_install.py` | PR9 |
| NW120 | NW117 을 마친 뒤 워커가 도는 채로 판이 다른 wheel 을 `-Wheel` 로 주고 설치를 한 번 더 실행한다 | venv 의 파일이 하나도 바뀌지 않는다 | 실기 (live) | PR9 |
| NW121 | `USERPROFILE` 을 뺀 환경에서 가짜 프로필 조회로 지킴이를 띄운다 | 워커가 받는 환경에 그 폴더가 들어 있다 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW122 | 앞단이 모르는 `v` 를 받는다 | 갈아타지 않고 종료 1 | 단위 `tests/test_win_follow.py` | PR8 |
| NW123 | 따라간 뒤의 Windows 클라이언트에 Ctrl-C 를 친다 | 종료 코드가 따라가지 않은 클라이언트와 같고 남은 프로세스가 0 | 실기 (live) | PR8 |
| NW124 | 빈칸 든 Windows 경로의 `token_file` 을 진짜 `_credential_helper` 로 git 에 넘긴다 | 그 파일의 토큰이 나온다 | 단위(win) `tests/test_win_workspace.py` | PR4 |
| NW125 | 설치 스크립트에 `-Server` 없이 `-Pair` 만 준다 | 종료 2 이고 쓴 파일이 0 | 단위(win) `tests/test_win_install.py` | PR9 |
| NW126 | ps1 의 글에서 승격 검사가 있는 곳 | 파일을 만드는 첫 명령보다 앞에 있다 | 단위 `tests/test_win_install.py` | PR9 |
| NW127 | ps1 의 글에서 wheel 의 지문을 견주는 곳 | 설치 명령보다 앞에 있고 다르면 종료 1 이다 | 단위 `tests/test_win_install.py` | PR9 |
| NW128 | 등록한 뒤 되읽은 작업 XML 의 `UserId` · `RunLevel` · 실행 명령 가운데 하나가 쓴 것과 다르다 | 종료 1 이고 작업을 끝낸 뒤 지우는 줄을 찍는다 | 단위 `tests/test_win_install.py` | PR9 |
| NW129 | 같은 이름의 작업이 이미 있고 `UserId` · `RunLevel` · 실행 명령 가운데 하나가 다르다 | 건너뛰지 않고 종료 1 이고 작업을 끝낸 뒤 지우는 줄을 찍는다 | 단위 `tests/test_win_install.py` | PR9 |
| NW130 | `worker_install` 의 조회 전체가 실패하거나 자기 pid 의 경로도 못 읽는다 | 도는 중으로 쳐서 이미 있는 `rcm.exe` 와 작업을 바꾸지 않는다 | 단위 `tests/test_win_install.py` | PR9 |
| NW131 | ps1 의 글에서 venv 아래에서 도는 프로세스를 조회하는 곳 | venv 를 지우거나 설치하는 첫 명령보다 앞에 있고 도는 중이거나 조회가 실패하면 바꾸지 않는 쪽으로 간다 | 단위 `tests/test_win_install.py` | PR9 |
| NW132 | `-Lanes` 를 이미 있는 `worker.toml` 과 다른 값으로 주고 설치를 다시 실행한다 | `worker.toml` 이 바뀌지 않고 값이 다르다고 알린다 | 단위 `tests/test_win_install.py` | PR9 |
| NW133 | 설치할 곳에 표지 파일이 없는 venv 폴더가 있다 | 종료 1 이고 그 폴더의 파일이 하나도 바뀌지 않는다 | 단위(win) `tests/test_win_install.py` | PR9 |
| NW134 | ps1 이 글자로 가진 자기 판 | `__version__` 과 같다 | 단위 `tests/test_win_install.py` | PR9 |
| NW135 | 지킴이가 `USERPROFILE` 이 빈 환경에서 프로필 폴더를 얻지 못한다 | 워커를 띄우지 않고 종료 1 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW136 | ps1 의 글에서 Windows 11(빌드 22000 이상)과 x64 를 검사하는 곳 | 파일을 만드는 첫 명령보다 앞에 있고 아니면 종료 2 다 | 단위 `tests/test_win_install.py` | PR9 |
| NW137 | 자식 쪽의 `winhop.execve` 가 파이프에 쓰지 못한다 | `OSError` 를 낸다 | 단위 `tests/test_win_follow.py` | PR8 |

드물고 되돌릴 수 있는 극단 사례는 표에서 뺐다. 번호는 `.claude/skills/_shared/edge-scope.md` 의 조건 번호다. ① 은 서로 무관한
두 조건이 한꺼번에 맞아야 하는 경우이고 ② 는 사람도 rcm 도 만들지 않는 타이밍이다. 이력은 `CHANGELOG.md`,
`docs/acceptance/reports/`, `PLAN.md` 에서 찾았다.

- 2 초 몫 안에 죽은 잡의 pid 가 남의 프로세스로 재사용됨 · ② · 이력 0 건
- 8.3 짧은 이름이 다른 파일의 이름과 같음 · ① · 짧은 이름 이야기는 0 건(글자가 맞은 2 건은 절 번호와 초 값)
- 백신이 쓰는 중인 도구를 가둠 · ① · `antivirus` 0 건(`quarantine` 은 모두 macOS 의 파일 속성 이야기)
- macOS 의 NFD 한글 이름을 NFC 로 찾는 스크립트 · ① · `NFD` 0 건
- 데이터 폴더가 네트워크 공유 · ① · `network share` 0 건
- 관리자 승인 창이 떠 있는 사이 같은 계정의 다른 프로그램이 XML 을 바꿈 · ① · 이력 0 건(§9 R17)
- 앞단이 파이프를 읽는 순간에 앞단만 끝남 · ② · 이력 0 건. 자식도 같이 끝나고 지킴이가 다시 띄운다
- 설치 스크립트 둘을 동시에 실행 · ② · 이력 0 건

작업 스케줄러라는 말은 이 명세 밖에 0 건이다.

2판은 재부팅과 로그오프를 보는 행을 뺐다. 질문 1 의 답으로 부팅이 요구가 되어 그 행은 NW87 · NW88 · NW90 으로 돌아왔다.
명령으로 되풀이할 수 없어 오너의 손이 든다. NW87 과 NW90 의 5 분은 잠정값이다.

P5 엣지 감사의 Live lane 표시는 단 행이 없다. `edge-scope.md` 의 수단 표가 POSIX 신호(`tools/live_proc.py`)를 쓰므로 Windows
행은 조건 3 을 채우지 못한다. 실기 행은 그 행의 PR 칸에 적힌 PR 의 P4(실기 단계)에서 §7.4 의 방법으로 돌린다.

### 7.2 더할 변이 (`scripts/mutcheck.py`)

변이는 macOS 에서 빨개져야 한다. 그래서 모두 `단위` 시험이 잡는다. 가짜 api 를 쓰거나 ps1 의 글을 보는 시험이다. `단위(win)`
만 있는 행에는 변이가 없다. 3판과 4판이 더한 행 가운데 NW79 · NW84 · NW92 ~ NW94 · NW98 · NW101 · NW109 · NW110 · NW124 ·
NW125 · NW133 이 그렇고 2판의 `단위(win)` 행이 그렇다. 이 행이 지키는 것은 진짜 API 나 PowerShell 이라 macOS 에서 흉내 내면
가짜를 시험하게 된다. NW103 의 둘째 결과(핸들을 물려받지 않는다)와 NW125 는 Windows 에서만 볼 수 있어 변이를 두지 않는다.
변이 이름이 레포에 없다는 것은 확인했다.

| PR | 이름 | 바꾸는 것 | 잡는 행 |
|---|---|---|---|
| PR1 | `win-unassigned-process-resumed` | 배정 실패를 무시하고 재개 | NW31 |
| PR2 | `win-orphan-signals-live-pid` | 고아 판정이 산 pid 를 끝냄 | NW1 |
| PR2 | `win-unreadable-start-confirmed` | 생성 시각을 못 읽으면 확인됨 | NW34 |
| PR2 | `win-open-error-is-gone` | 그 밖의 오류를 없음으로 | NW72 |
| PR2 | `win-group-gone-unknown-is-true` | 활성 수를 못 읽으면 사라짐 | NW8 |
| PR2 | `win-terminate-before-grace` | 유예 없이 끝냄 | NW9 |
| PR2 | `win-exit-code-31-bits` | 종료 코드 범위를 되돌림 | NW36 |
| PR2 | `win-console-break-is-failure` | 0xC000013A 뒤 `should_stop` 을 안 봄 | NW37 |
| PR2 | `win-tool-found-in-cwd` | 현재 폴더에서도 찾음 | NW40 |
| PR2 | `win-drive-path-not-masked` | 드라이브 경로를 안 지움 | NW42 |
| PR2 | `win-replace-not-retried` | 한 번만 바꿔 봄 | NW6 |
| PR3 | `win-unreadable-acl-accepted` | DACL 을 못 읽으면 통과 | NW44 |
| PR4 | `win-bad-name-extracted` | 이름 검사를 건너뜀 | NW15 |
| PR4 | `win-case-pair-extracted` | 겹침 검사를 건너뜀 | NW16 |
| PR4 | `win-symlink-copy-accepted` | 만든 뒤 링크인지 안 봄 | NW47 |
| PR4 | `win-autocrlf-kept` | `core.autocrlf=false` 를 뺌 | NW18 |
| PR4 | `win-exec-bit-from-stat` | 모드를 `st_mode` 에서 | NW51 |
| PR4 | `win-applied-name-unchecked` | 받은 산출물의 이름 검사를 건너뜀 | NW50 |
| PR4 | `win-client-enters-junction` | 정션 안으로 들어감 | NW75 |
| PR5 | `win-load-zero` | load 를 0 으로 | NW23 |
| PR6 | `win-keeper-restarts-exit-0` | 종료 0 도 다시 띄움 | NW56 |
| PR6 | `win-doctor-linux-hint` | OS 이름을 linux 로 | NW59 |
| PR7 | `win-server-command-not-refused` | `serve` 거절을 뺌(`ww1-native-windows-not-refused` 를 대신) | NW30 |
| PR7 | `win-zone-label-of-server` | 로컬 시각에 서버 시간대 이름 | NW26 |
| PR7 | `win-shelf-name-unchecked` | 받은 zip 의 이름 검사를 건너뜀 | NW68 |
| PR1 | `win-job-without-kill-on-close` | `KILL_ON_JOB_CLOSE` 를 안 켬 | NW32 |
| PR2 | `win-mask-on-every-os` | Windows 식을 모든 OS 에서 씀 | NW77 |
| PR2 | `win-writer-alive-by-kill` | `_pid_alive` 의 Windows 가지를 뺌 | NW78 |
| PR2 | `win-live-same-start-confirmed` | 살아 있는 같은 프로세스를 확인됨으로 | NW73 |
| PR4 | `win-git-timeout-kills-git-only` | 시한에 리더만 끝냄 | NW74 |
| PR4 | `win-git-interrupt-leaves-tree` | Ctrl-C 에 트리를 안 끝냄 | NW80 |
| PR4 | `win-collect-enters-junction` | 수집이 정션 안으로 들어감 | NW49 |
| PR5 | `win-probe-timeout-kills-leader-only` | 시한에 리더만 끝냄 | NW55 |
| PR6 | `win-task-logon-trigger` | 부팅 트리거를 로그온 트리거로 | NW58 |
| PR6 | `win-task-default-limits` | 우선순위와 시간 제한을 안 적음 | NW82 |
| PR6 | `win-store-python-accepted` | Store 판 검사를 뺌 | NW85 |
| PR6 | `win-doctor-shell-path` | 터미널 PATH 로 잼 | NW86 |
| PR6 | `win-doctor-probe-timeout-kills-leader-only` | 시한에 리더만 끝냄 | NW81 |
| PR8 | `win-front-opens-data-dir` | 앞단이 워커 일을 함 | NW91 |
| PR8 | `win-worker-does-not-drain` | 드레인 정책을 POSIX 로만 | NW95 |
| PR8 | `win-follows-tree-without-hop` | `winhop.py` 검사를 뺌 | NW96 |
| PR8 | `win-cache-acl-unchecked` | 캐시 DACL 검사를 뺌 | NW99 |
| PR8 | `win-follow-rename-once` | 한 번만 옮겨 봄 | NW100 |
| PR8 | `win-wheel-name-unchecked` | wheel 의 Windows 이름 검사를 뺌 | NW102 |
| PR9 | `win-install-unregistered-is-ready` | 등록을 안 보고 종료 0 | NW119 |
| PR9 | `win-install-path-expanded` | 펼친 `Path` 를 씀 | NW114 |
| PR9 | `win-install-pairs-again` | 있는 짝짓기를 안 봄 | NW113 |
| PR6 | `win-keeper-home-not-filled` | 빈 `USERPROFILE` 을 안 채움 | NW121 |
| PR8 | `win-boot-import-error-uncaught` | BOOT 가 `ImportError` 를 안 잡음 | NW97 |
| PR8 | `win-hop-handle-left-in-env` | 자식이 `RCM_HOP_HANDLE` 을 안 지움 | NW103 |
| PR8 | `win-unknown-hop-version-run` | 모르는 `v` 도 띄움 | NW122 |
| PR9 | `win-install-digest-unchecked` | ps1 이 지문을 안 견줌 | NW127 |
| PR9 | `win-install-registers-again` | 있는 작업을 안 보고 다시 등록 | NW111 |
| PR9 | `win-install-prints-token` | 토큰을 출력에 찍음 | NW116 |
| PR9 | `win-install-elevates-python` | `schtasks.exe` 대신 Python 을 승격 | NW118 |
| PR9 | `win-install-task-not-read-back` | 등록한 뒤 작업 XML 을 안 되읽음 | NW128 |
| PR9 | `win-install-failed-query-is-idle` | ps1 이 조회 실패를 도는 중이 아닌 것으로 침 | NW131 |
| PR9 | `win-install-running-branch-dropped` | ps1 에서 도는 중이면 건너뛰는 갈래를 뺌 | NW131 |
| PR9 | `win-install-unknown-is-idle` | `worker_install` 이 조회 실패를 도는 중이 아닌 것으로 침 | NW130 |
| PR9 | `win-install-elevation-check-late` | ps1 의 승격 검사를 파일을 만든 뒤로 옮김 | NW126 |
| PR9 | `win-install-existing-task-trusted` | 같은 이름의 작업이 있으면 안 견주고 건너뜀 | NW129 |

### 7.3 Windows 전용 시험을 돌리는 법, `rcm/ci` 가 증명하지 못하는 것

`단위(win)` 시험은 `skipif(sys.platform != "win32")` 를 단다. PR 을 내는 쪽이 PR head 에서 Windows 의 pytest 로
`tests/test_win_*.py` 를 돌린다. PR 본문에는 통과와 건너뜀 수, Python 과 Windows 버전, head sha 를 싣는다. 돌리는 기기는
질문 4 의 답대로 「지금 이 Windows PC」다(결정 472).

`cli` 를 import 하는 시험은 PR7 전까지 Windows 에서 관문 때문에 돌 수 없다. PR1 부터 PR6 까지의 `단위(win)` 시험은 `cli` 를
import 하지 않는다. PR8 과 PR9 의 시험은 PR7 뒤라 `cli` 를 import 해도 된다. `tests/conftest.py` 는 `follow` 와 `hostsample`
만 import 하고 둘 다 Windows 에서 import 된다.

전체 시험을 Windows 에서 초록으로 만드는 일은 범위 밖이다.

`rcm/ci` 가 초록이어도 증명되지 않는 것은 다음과 같다.

- ctypes 호출의 인자 꼴
- Job Object, Ctrl-Break, DACL, 잠금, 파일 바꾸기의 진짜 동작
- 작업 스케줄러
- 콘솔 인코딩
- Windows 의 git
- 앞단과 자식 사이의 진짜 파이프와 핸들 물려주기
- PowerShell 스크립트의 실행
- winget
- UAC
- 세션 0

이것을 증명하는 것은 PR 본문의 `단위(win)` 출력과 실기뿐이다. 나중에 깨져도 `rcm/ci` 는 빨개지지 않는다.

새 macOS 시험이 더하는 시간은 `—` 다. PR 마다 `pytest --durations` 로 잰다.

### 7.4 Windows 실기

시험 서버는 운영이 아닌 macOS 나 Linux(또는 WSL2) 위에 둔다. 설정, 포트(8787 아님), `data_dir` 은 그 서버 것을 따로 쓰고 토큰도
그 서버 것을 쓴다.

수단은 PR7 이 만드는 `scripts/acceptance/m5y_live.py` 다. 이 스크립트는 워커와 클라이언트를 스스로 띄우고 그 핸들만 끝낸다.
끝내는 방법은 강제 종료, Ctrl-Break, Ctrl-C 다. 프로세스를 이름으로 찾아 끝내지 않는다. 서버 주소의 포트가 8787 이면
거절한다.

자동 시작(NW63)은 시험용 이름으로 등록하고 끝에 지운다.

실기 PC 도 「지금 이 Windows PC」다(결정 472). 시험용 작업 이름, 라벨, 데이터 폴더, 설치 폴더를 따로 쓰고 끝에 지운다. 이 PC
의 WSL 워커나 다른 설치를 건드리지 않는다.

오너가 곁에 있어야 하는 일은 아래와 같다. 메인 세션이 미리 말하고 시각을 잡는다. 에이전트는 승인 창을 대신 누르지 않는다.

- UAC 승인: PR6 의 B1, PR7 의 NW63 과 NW87 ~ NW90 준비, PR9 의 NW117
- 다시 시작: B8 · NW87
- 로그오프: B7 · NW88
- 종료와 켜기: B9 · NW90

PR8 의 실기에는 시험 서버 두 버전이 필요하다. 하나는 PR 의 head 이고 하나는 `__version__` 만 바꾼 시험용 빌드다. 운영 서버로
하지 않는다. `m5y_live.py` 가 진짜 Ctrl-C 를 보낼 수 있는지는 재지 않았다. 못 보내면 NW123 은 사람이 한 번 친다.

PR9 의 실기는 rcm 이 없는 새 로컬 계정이나 다른 컴퓨터나 Windows 샌드박스에서 한다. 새 로컬 계정은 관리자 승인이 필요하고
샌드박스는 Windows 기능을 켜야 한다. 샌드박스 안에서는 다시 시작한 뒤가 남지 않을 수 있다. 그래서 NW117 과 그다음의 NW120 만
보고 부팅은 NW87 이 본다. NW117 을 할 때 진짜 관리자 창에서 설치가 거절되는지도 한 번 본다(NW115). 진짜 「다른 컴퓨터」는
릴리스 뒤에 오너가 한다(§6 24).

결과는 `docs/acceptance/reports/` 의 M5y 보고서에 적는다. 기기 이름, 사용자 경로, 주소는 자리표시자로 바꿔 적는다.

## 8. 개인정보 점검

이 마일스톤은 main 릴리스로 끝난다. 명세, 시험, 문서에는 기기 이름, 계정, 사용자 경로, 주소를 쓰지 않는다. 예시는
`192.0.2.10` 이나 `<내 SID>` 같은 꼴로 적는다.

개인정보가 새로 샐 수 있는 경로와 막는 방법은 아래와 같다.

- 역슬래시 경로가 공개 상태 JSON 에 실릴 수 있다(F15). NW42 가 본다.
- `MachineGuid` 원문이 서버로 갈 수 있다. NW54 가 본다.
- `icacls` 안내 줄에는 SID 가 들어간다. 그 줄은 로컬 stderr 에만 찍고 서버로 보내지 않는다.
- 실기 출력에 사용자 경로가 들어갈 수 있다. §7.4 대로 자리표시자로 바꾼다.
- PR 본문에 싣는 시험 출력에 사용자 경로가 들어갈 수 있다. 올리기 전에 지운다.
- 작업 XML 에는 계정의 SID 와 사용자 폴더 경로가 있다. 이 PC 에만 두고 서버로 보내지 않는다. PR 본문과 보고서에 붙일 때는 `<내 SID>` 와 `<사용자 폴더>` 로 바꾼다.
- B 표의 `whoami /all` 출력에는 계정, 그룹, 컴퓨터 이름이 있다. 원문을 싣지 않고 예 · 아니요와 숫자만 싣는다.
- 설치 스크립트는 GitHub 와 winget 에 기본 이름으로만 묻는다. 계정, 컴퓨터 이름, 서버 주소를 보내지 않는다.
- 앞단의 파이프에 토큰이 지나갈 수 있다. 디스크, argv, 로그에 쓰지 않는다(§4.11). NW103 과 NW116 이 본다.

dev 에서 main 으로 가는 PR 을 내기 전의 점검은 메인 세션의 절차대로 한다.

## 9. 위험

| # | 위험 | 막는 것 |
|---|---|---|
| R1 | 끝나지 않은 트리를 끝났다고 읽어 되돌릴 수 없는 일이 두 번 돈다 | 활성 수 0 만 확인됨(결정 450), 못 읽으면 모름. NW7 · NW8 · NW60 |
| R2 | 고아 판정이 남의 프로세스를 끝낸다 | Windows 판정은 아무것도 보내지 않는다(결정 454). NW1 · NW34 |
| R3 | `rcm/ci` 가 Windows 를 안 봐서 나중에 말없이 깨진다 | 가짜 api 단위 시험과 변이가 규칙은 지킨다. 진짜 API 는 못 지킨다. 남는 위험이고 질문 4 의 답(이 PC 에서 손으로)이 받아들인 것이다 |
| R4 | macOS · Linux 동작이 바뀐다 | POSIX 줄을 안 옮긴다(§4.1). 경로 지우기는 Windows 에서만(결정 484). 기존 시험 단언 그대로(§6 21). NW29 · NW77 · NW107 |
| R5 | 서버를 올리면 Windows 워커가 잡을 받지 않는다(F7) | PR8 뒤에는 스스로 따라간다(§4.11). PR7 과 PR8 사이, 그리고 서버가 Windows 를 모르는 버전이면 종료 2 이고 지킴이가 300 초 간격까지 다시 해 본다 |
| R6 | 종료 · 다시 시작 · `schtasks /End` 가 도는 잡을 끝낸다 | 설계한 결과는 `lost`(종료 3)이고 표식 잡은 홀드다. 로그오프는 작업이 세션 0 이라 안 끊긴다고 설계했다. 재지 않았다(B6 · B7) |
| R7 | 빌드 데몬이 잡마다 꺼져 다음 잡이 느려진다 | 질문 2 의 답 a 가 받아들인 것이다. 느려지는 양은 `—`(§3.3) |
| R8 | 그 PC 의 관리자가 비밀 파일을 읽는다 | 허용한다(POSIX 의 root 와 같다). 문서 |
| R9 | 산출물 수집에서 검사와 열기 사이에 정션으로 바꿔치기 | 연 뒤 최종 경로를 다시 본다(§4.5). 명령은 어차피 워커와 같은 사용자로 돈다 |
| R10 | 백신이 새 파일을 잡아 바꾸기 · 지우기가 늦다 | 2 초까지 다시 한다. 넘으면 지금의 실패 길. 백신이 켜진 기기의 값은 `—` |
| R11 | 물결 2 의 다섯 PR 이 `scripts/mutcheck.py` · `CHANGELOG.md` 에서 부딪힌다 | 더하기만 한다. 뒤에 머지하는 쪽이 dev 를 먼저 받는다 |
| R12 | WSL 형제 작업과 문서가 어긋난다 | PR7 이 그 머지 뒤의 dev 에서 쓴다. NW67 |
| R13 | 세션 0 에서 콘솔 · 환경 · 빠른 시작이 설계와 다르다 | B1 ~ B14 와 B16 을 PR7 **전에** PR6 이 잰다. Ctrl-Break 가 안 되면 유예 없이 끝내는 안전한 쪽이 이미 있다. B1 · B2 · B3 · B4 · B8 · B16 가운데 하나라도 설계와 다르면 PR7 을 시작하지 않고 오너에게 묻는다. 나머지는 §13 에 적고 이어 간다 |
| R14 | 화면이 필요한 시험이 부팅 워커에서 실패한다 | 질문 1 의 답이 받아들인 것. 문서에 적고, 그 잡은 터미널에서 띄운 워커나 다른 풀로 보낸다 |
| R15 | 부팅 워커가 Windows 에 저장된 git 자격 증명을 못 쓴다 | `[[repos]]` 의 `token_file`. `rcm doctor` 는 로그인한 사람의 자격으로 재므로 초록이어도 작업에서 못 쓸 수 있다. 문서와 B10. `token_file` 로도 안 되면 헬퍼를 고치는 PR 을 PR7 앞에 둔다 |
| R16 | 앞단(설치본)과 나중 버전의 넘기기 꼴이 어긋난다 | `v` 를 얼린다. 모르는 값이면 갈아타지 않고 종료 1, 지킴이가 다시 |
| R17 | 승인 창이 떠 있는 사이 같은 계정의 다른 프로그램이 XML 을 바꿔 관리자 작업을 등록하게 한다 | 설치는 작업 XML 을 쓰기와 지우기를 막아 열고, 연 것이 자기가 쓴 글과 같은지 본 뒤, 승격된 `schtasks.exe` 가 끝날 때까지 놓지 않는다. 그래서 다른 프로세스는 승인 창이 떠 있는 동안 그 파일과 그 위의 폴더를 바꾸지 못한다(Windows 에서 시험했다. 진짜 승인 창과 승격된 `schtasks.exe` 로는 해 보지 않았다). 남는 위험은 둘이다. 같은 계정의 프로그램이 설치 프로세스 자체를 바꾸거나(메모리 쓰기, 끝내기) 설치된 rcm 파일을 바꾸면 막지 못한다. 승인을 거절한 사람이 안내된 줄을 나중에 관리자 PowerShell 에 손으로 치면 그때의 파일은 아무도 쥐고 있지 않다. 등록한 뒤 되읽는 확인(NW128 · NW129)은 그대로다. 4판의 글과 다른 점은 §13 PR9 에 있다 |
| R18 | 설치 스크립트가 인터넷에서 받은 것을 실행한다 | HTTPS 와 릴리스 digest. 그 digest 도 같은 GitHub 에서 오므로 전송 중 깨짐을 잡을 뿐 위조를 막지 않는다(M5q §4 와 같은 선). 스크립트의 주소는 릴리스 태그를 가리킨다. 스크립트 자신의 지문은 확인하지 않는다 |
| R19 | 코디네이터보다 새 판을 먼저 깔아 등록이 안 된다 | 설치가 실패로 말한다(NW119). 순서는 §6 23 다음 24 |

## 10. 요청자 문서에 돌려줄 것

없다. 요청자는 오너이고 돌려줄 다른 레포 문서가 없다.

## 11. 결정 표

⛔ 인 행은 없다. 「오너 확인」 열의 「확정」은 오너가 답한 항목이고 여섯 질문의 답과 말 7 의 답도 여기에 든다. 「추천」은 이
계획의 제안이며 오너가 하나씩 확인하지 않았다. 추천 행은 이 명세 PR 의 머지로 승인된다. 항목의 「질문 N」은 아래 「오너의
답」 표의 번호다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 447 | 네이티브 Windows | 워커와 클라이언트를 지원한다. `PLAN.md:36` 과 결정 381 을 뒤집고 결정 396 의 네이티브 부분을 좁힌다. 버린 안: WSL 만 | 확정(방향, 2026-12-03 「둘 다, WSL2 먼저」) | — |
| 448 | Windows 에서 안 되는 것(질문 6) | 코디네이터 명령 전부와 Rust 워커. 아무것도 만들기 전에 한 줄 · 종료 2. 버린 안: 서버까지 이식 | 확정(2026-12-03, Q6 = a 「Windows 11의 워커와 클라이언트만」) | 「windows에도 맞게」를 Windows 11 x64 의 워커 · 클라이언트로 좁혔다. 「rcm ci게이트」 잡은 `sh` · `bash` 를 쓰므로 WSL2 워커가 받는다 |
| 449 | 여는 순서 | PR7 전까지 지금의 거절. 넘는 환경 변수 없음. 버린 안: 실험 플래그로 먼저 열기(반쯤 된 이식이 사용자에게 닿는다) | 추천 | — |
| 450 | 잡 트리 | 이름 없는 Job Object 에 멈춘 채 넣고 재개. 사라짐 = 활성 수 0. 버린 안: `taskkill /T`(부모가 끝난 손자를 놓친다), 이름 있는 잡 | 추천 | — |
| 451 | 잡의 수명(질문 2) | 워커가 죽거나 콘솔이 닫히면 잡 트리도 끝난다. 명령이 끝나면 남은 자식도 끝낸다. 요청자가 보는 결과는 POSIX 와 같다(`lost`). 버린 안: 잡마다 도우미 프로세스 | 확정(2026-12-03, Q2 = a 「잡도 바로 끝낸다」) | POSIX 와 다르다: 남은 데몬이 꺼진다 |
| 452 | 멈추는 순서 | Ctrl-Break → `grace_seconds` → 끝내기. 못 보내면 바로 끝내기. 버린 안: 바로 끝내기만 | 추천 | — |
| 453 | `irreversible` 잡(질문 2) | Windows 에서도 돌린다. 워커가 죽으면 커널이 트리를 바로 끝낸다(정리 유예 없음). 홀드 규칙은 그대로. 버린 안: Windows 는 「할 수 없음」 | 확정(2026-12-03, Q2 = a) | — |
| 454 | 신원 · 고아 · 잠금 | `win:<생성 시각>`, `OpenProcess` 로 묻기, 고아에게 아무것도 안 보냄, 공유 삭제 핸들 잠금. 버린 안: `os.kill(pid, 0)`(답을 안 준다, M1a) | 추천 | — |
| 455 | 종료 코드 | 부호 없는 32 비트 그대로. 요약 범위를 `1 << 32` 로 넓힌다(서버 공용 코드). 버린 안: 음수로 바꾸기, null | 추천 | — |
| 456 | 콘솔 전체의 Ctrl-Break | 0xC000013A 로 끝났는데 1 초 안에 워커도 멈추면 `lost`. 버린 안: 늘 `failed`(사람이 멈춘 것을 잡의 실패로 적는다) | 추천 | — |
| 457 | 잡 환경 | Windows 기본 이름 목록(§4.4)을 `env_passthrough` 위에 늘 더한다. 버린 안: 프리셋마다 적게 하기(기본 설정의 자식이 소켓을 못 연다, M4) | 추천 | — |
| 458 | 도구 찾기 | 잡의 PATH + PATHEXT, 현재 폴더는 안 봄, 찾은 절대 경로로 띄움. 버린 안: `shutil.which` 그대로(검사와 실행이 다른 파일을 본다) | 추천 | — |
| 459 | Windows 가 못 쓰는 이름 · 긴 경로 | 풀기 전에 전부 검사해 `snapshot_rejected`. 260 자 이상은 긴 경로가 켜진 기기만. 새 코드 없음. 버린 안: 이름 바꾸기(낸 트리와 다른 트리가 돈다), `\\?\` 접두사로 풀기(풀려도 빌드 도구가 못 열 수 있다) | 추천 | — |
| 460 | 심링크 | 만들 수 있으면 만들고, 만든 것이 링크가 아니면 거절. 버린 안: 늘 거절, 복사 | 추천 | — |
| 461 | 실행 비트 | Windows 클라이언트는 git 목록에서 읽는다. 버린 안: 확장자로 짐작 | 추천 | — |
| 462 | 줄 끝 | 워커의 clone 은 `core.autocrlf=false`. 사용자 작업 폴더는 안 건드림. 버린 안: 전역 설정 따르기 | 추천 | — |
| 463 | 비밀 파일 | 만들 때부터 비공개 DACL. 다른 주체가 있으면 읽기를 거절하고 `icacls` 줄. 못 읽으면 거절. 버린 안: 경고만, 프로필 폴더 믿기 | 추천 | — |
| 464 | 설정 · 데이터 자리 | `~/.config/rcm` · `~/.local/share/rcm-worker` 그대로. 버린 안: `%APPDATA%`(문서가 둘로 갈린다) | 추천 | — |
| 465 | 출력 | 파이프 · 파일은 UTF-8, 못 쓰는 글자는 바꿔 쓴다. 버린 안: ANSI 코드 페이지 | 추천 | — |
| 466 | 시간대 | 못 찾으면 이 컴퓨터의 로컬 시각 + 로컬 이름. 버린 안: 서버가 오프셋을 보냄(wire 변경), `tzdata` 의존(의존성 0 원칙) | 추천 | — |
| 467 | 호스트 | `os = "windows"`, id 는 `MachineGuid` 의 해시, load null. 버린 안: `win32` 그대로 | 추천 | — |
| 468 | 자동 시작(질문 1) | 작업 스케줄러, **부팅할 때, 로그인 없이**. 지킴이가 10 초 뒤 다시 띄우고 종료 0 은 내려둔다. 등록에 관리자 승인이 한 번 든다. 버린 안: 로그온할 때(이 계획의 기본값이었다), Windows 서비스(서비스 호스트 실행 파일이나 의존성이 따로 필요하다), 시작 폴더, 없음 | 확정(2026-12-03, Q1 = b) | 기본값(a)과 다른 답 |
| 469 | 같은 PC 의 WSL 워커와 네이티브 워커 | 머신 둘. 문서에 적는다. 버린 안: 하나로 합치기(두 쪽이 같은 id 를 알 길이 따로 필요하다) | 추천 | — |
| 470 | 설치 안내 | 새 설정 키 없음. Windows 는 `[[tools]]` 의 `install` 에서 `any` 만 쓴다. 버린 안: `windows` 키(요청에 없는 키이고 그 키를 거절하는 기존 시험과 부딪힌다) | 추천 | — |
| 471 | 버전 따라가기(질문 3) | M5y 에서 만든다(PR8). 결정 172 를 좁힌다(477). 버린 안: 손으로 올리기(이 계획의 기본값이었다) | 확정(2026-12-03, Q3 = b) | 기본값(a)과 다른 답 |
| 472 | Windows 시험 기기(질문 4) | 지금 이 Windows PC 에서 워크트리 · 자기 데이터 폴더 · 시험 서버로. 출력은 PR 본문에 | 확정(2026-12-03, Q4 = a 「지금 이 Windows PC」) | — |
| 473 | 레인(질문 5) | PR1 short, PR2 ~ PR7 full | 확정(2026-12-03, Q5 = a 「첫 PR만 short, 나머지 6개는 full」). 페이지는 PR 일곱 개였고 새 PR8 · PR9 는 487 | — |
| 474 | 부팅 작업의 계정 | setup 을 돌린 계정, `S4U`, 승격 없음. 암호를 저장하지 않는다. 전례: LaunchAgent · `systemctl --user`(F43). 버린 안: SYSTEM(잡이 그 PC 의 모든 것에 닿는다), LocalService(사용자가 깐 도구와 설정을 못 읽는다), 전용 계정(암호와 도구 설치를 또 관리한다), 암호 저장 | 추천 | — |
| 475 | 승격의 범위 | `schtasks.exe` 한 번뿐. rcm 과 Python 은 승격하지 않는다. `rcm setup` 은 지금처럼 등록하지 않고 줄을 찍고, 설치 스크립트가 그 줄을 승격해 부른다. 버린 안: 설치 전체를 관리자 창에서(다른 계정의 프로필에 깔리고 사용자가 쓸 수 있는 코드가 관리자로 돈다) | 추천 | — |
| 476 | 작업의 값 | 우선순위 5, 시간 제한 없음, 배터리 상관없음, 하나만, 실패하면 1 분 뒤(255 번), 등록하면 바로 시작. 버린 안: 기본값(우선순위가 낮고 72 시간에 끝낸다, M16) | 추천 | — |
| 477 | Windows 의 다시 실행 | M5q 규칙 그대로, `execve` 자리만 앞단으로. **결정 172 를 「POSIX 도 Windows 도 아닌 OS 에서만 꺼짐」으로 좁힌다.** 버린 안: 설치본을 새로 깔기(도는 venv 를 못 덮는다, M14), 자식이 자식을 띄우기(서버를 올릴 때마다 사슬이 길어진다), 워커가 종료하고 지킴이가 다시 띄우기만(터미널에서 띄운 워커가 서버를 올릴 때마다 꺼진다) | 추천(따라가는 것 자체는 471 로 확정) | — |
| 478 | Windows 의 캐시 | 비공개 DACL, 못 읽으면 안 쓴다. 쓰는 중 표시는 열린 `.lock`. 버린 안: `LockFileEx` 공유 잠금(이름 바꾸기가 어차피 막힌다) | 추천 | — |
| 479 | Windows 를 모르는 서버 버전 | 안 따라가고 설치본으로 계속한다. 트리에 `winhop.py` 가 있는지로 안다. 버린 안: 버전 크기 비교(M5q 가 금지), 그대로 실행(옛 클라이언트가 종료 2 로 거절해 명령이 안 된다) | 추천 | — |
| 480 | 클라이언트도 따라가나 | 따라간다. 질문 3 은 워커를 물었다. 같은 함수이고 macOS · Linux 의 클라이언트와 같아진다. 버린 안: 워커만(막는 규칙이 따로 필요하고 모든 명령이 「not supported」 한 줄을 낸다) | 확정(2026-12-03, 「다 추천대로」) | 질문 3 의 글(「Windows 워커」)보다 넓다 |
| 481 | 새 컴퓨터 설치 | 보통 창에서 한 줄. 이어서 할 수 있고, 다시 실행해도 안전하다. 모양은 `feat/wsl-worker-one-command-install` 을 따른다. 버린 안: MSI(서명과 빌드 기계가 필요하다), 코디네이터가 스크립트를 내주기(새 HTTP 길 = wire 변경) | 확정(2026-12-03, 「다 추천대로」) | 「자동으로 다」 가운데 짝짓기 코드 한 번과 관리자 승인 한 번은 사람이 한다 |
| 482 | 설치가 받는 것 | Python 과 git 은 winget(사용자 범위), rcm 은 설치 스크립트 자신의 릴리스 태그에 있는 wheel 을 GitHub API 의 digest 로 검사. 버린 안: uv(설치 도구가 하나 는다), `pip install git+…`(git 이 먼저 있어야 하고 digest 가 없다), `SHA256SUMS`(wheel 이 안 적혀 있다, F45) | 추천 | — |
| 483 | 설치 자리 | `%LOCALAPPDATA%\Programs\rcm`, 사용자 `Path` 끝에 `bin` 하나. 설정 · 데이터는 464 그대로. 버린 안: `Scripts` 폴더째 `Path` 에(그 venv 의 `python` 이 사용자의 것을 가린다), 모든 사용자 설치(관리자 권한) | 추천 | — |
| 484 | 경로 지우기 | Windows 워커에서만 드라이브 · UNC 경로를 더 지운다. macOS · Linux · Rust 는 글자 그대로. 버린 안: 모든 OS(2판. Rust 의 같은 식과 어긋난다) | 추천 | — |
| 485 | 설치의 「됐다」 | `rcm worker --check` 의 `worker state` 가 등록됨일 때만 종료 0. 버린 안: 작업 등록이 되면 0(거짓 성공) | 추천 | — |
| 486 | Store 판 Python | 워커 설정과 설치에서 거절 · 없는 것으로 침. 로그인 없이 앱 실행 별칭이 되는지 모르고 재지 않는다. 버린 안: 되는지 해 보기 | 추천 | — |
| 487 | PR8 과 PR9 의 레인 | 둘 다 full | 확정(2026-12-03, 「다 추천대로」) | 질문 5 는 PR 일곱 개를 놓고 물었다. 그 답에는 PR8 과 PR9 가 없다 |

### 오너의 답

오너가 2026-12-03 에 결정 페이지에서 답했다. 메모는 없었다. 물음과 답의 글은 오너가 본 그대로다.

| 질문 | 오너가 본 물음 | 답 | 답의 글 | 기본값 | 결정 |
|---|---|---|---|---|---|
| 1 | 「워커를 무엇이 켜 두면 될까요?」 | b | 「로그인하지 않아도 부팅하면 켜진다. 등록할 때 관리자 권한이 필요합니다. 화면이 필요한 시험은 못 돌 수 있습니다.」 | a (**다름**) | 468 |
| 2 | 「워커가 갑자기 죽으면 돌던 잡은 어떻게 할까요?」 | a | 「잡도 바로 끝낸다. 남는 프로세스가 없습니다. 배포처럼 되돌릴 수 없는 잡도 돌리고, 도중에 끊기면 다음 배포를 막아 둡니다. 잡이 띄운 빌드 데몬은 잡이 끝날 때마다 꺼집니다.」 | a | 451 · 453 |
| 3 | 「서버를 새 버전으로 올리면 Windows 워커는 어떻게 따라갈까요?」 | b | 「자동으로 따라가게 만든다. PR 하나가 늘고 그 부분을 새로 계획합니다.」 | a (**다름**) | 471 |
| 4 | 「Windows에서만 도는 시험은 어디서 돌릴까요?」 | a | 「지금 이 Windows PC. 준비가 가장 적습니다. PR마다 별도 폴더와 시험용 서버로 돌리고 결과를 PR에 적습니다.」 | a | 472 |
| 5 | 「PR마다 검증을 얼마나 깊게 할까요?」 | a | 「첫 PR만 short, 나머지 6개는 full. 첫 PR은 아직 아무도 부르지 않는 기초 코드라서 띄워 볼 것이 거의 없습니다.」 | a | 473 |
| 6 | 「Windows에서 어디까지 되게 할까요?」 | a | 「Windows 11의 워커와 클라이언트만. 맥미니가 하는 코디네이터 역할은 계속 macOS와 Linux가 합니다. rcm-ci처럼 셸 스크립트로 된 검사는 지금 연결하는 WSL2 워커가 받습니다.」 | a | 448 |

## 12. 격리 반박에서 바뀐 것

### 4라운드 표

4라운드는 HIGH 0 · MED 5 · LOW 7 · 모름 0 이었다. 판은 4판 그대로 두고 고쳤다.

| 지적 | 무엇 | 한 일 |
|---|---|---|
| F-1 | 등록한 작업의 XML 을 무엇으로 견주나 | `UserId` 는 SID 로 풀고 나머지는 앞뒤 빈칸을 뺀 값으로 견준다. B6 과 다시 설계하는 조건을 고쳤다(§3.3 · §4.12) |
| F-2 | 도는 중인지의 판단 | 조상 프로세스를 모두 빼고 경로를 못 읽는 경우를 정했다. PR9 가 잴 값을 더했다(§3.3 · §4.12) |
| F-3 | NW120 · NW130 이 보는 것 | NW130 은 파이썬 쪽만 보고 NW120 은 실기로 바꿨다. 변이 둘을 더했다 |
| F-4 | ps1 이 자기 태그를 아는 법 | 판을 글자로 갖고 릴리스 커밋이 올린다. README 의 한 줄도 릴리스 커밋이 넣는다(§4.12 · §6 22 · NW134) |
| F-5 | PR7 을 멈추는 목록 | B4 를 더하고 B10 을 넣지 않는 이유를 적었다(§3.3 · R13) |
| F-6 | `winhop.execve` 의 예외 | 실패하면 `OSError` 라고 적고 NW137 을 더했다(§4.11) |
| F-7 | 더 새 판을 설치하려는데 워커가 돈다 | 멈추는 줄과 「멈춘 뒤 다시 실행하라」를 찍는다(§4.12) |
| F-8 | 설치의 작은 빈틈 다섯 | `-Lanes`(NW132), 표지 없는 venv(NW133), `-Wheel` 의 지문, 안내의 pid 와 실행 파일 이름, 지우는 줄의 순서(NW128 · NW129)를 정했다 |
| F-9 | 변이와 행이 없는 규칙 | NW126 과 NW129 에 변이를, NW135 와 NW136 을 더하고 변이를 두지 않는 행을 §7.2 에 적었다 |
| F-10 | NW123 이 다르게 나올 때 | 앞단에 Ctrl-C 처리기를 명시한다. 스크립트가 못 보내면 사람이 친다(§4.11 · §7.4) |
| F-11 | 부팅 작업 안의 `token_file` | B10 에 더하고 안 될 때 할 일을 적었다(§3.3 · R15) |
| F-12 | PR8 · PR9 의 조건 | PR9 의 시작 조건에 PR #345 를 더하고 PR8 의 `winfiles.py` 를 「더하기만」으로 적었다(§5) |
| 오너의 답 | 결정 480 · 481 · 487 | 「다 추천대로」라는 답으로 셋을 확정했다(말 7) |

### 3라운드 표

검증자 한 명이 3판을 읽었다. HIGH 0 · MED 7 · LOW 6 · 모름 3 을 냈다. 「남은 1」부터 「남은 14」까지는 지적을 반영한 뒤에
남은 빈틈이고 메인 세션이 정했다.

| 지적 | 등급 | 무엇 | 4판에서 한 일 |
|---|---|---|---|
| F-1 | MED | 워커가 도는 컴퓨터에서 설치를 다시 실행할 때 | 단계마다 「이미 됐다」의 기준을 적고 설치본이 도는 중이면 설치본을 바꾸지 않게 했다(§4.12 · NW120) |
| F-2 | MED | B16 이 일정에 없다 | PR6 의 측정을 B1 ~ B14 와 B16 으로 맞추고 PR7 을 시작하지 않는 조건을 적었다(§3.3 · §5 · §6 11 · R13) |
| F-3 | MED | 작업의 환경에 홈이 없을 때 | 지킴이가 프로필 폴더를 얻어 `USERPROFILE` 을 채운다(§4.8 · NW121 · 변이 하나) |
| F-4 | MED | 관찰하는 행이 없는 규칙 | 모르는 `v`(NW122 · 변이 하나)와 따라간 클라이언트의 Ctrl-C(NW123)를 더하고 NW103 에 핸들을 더했다 |
| F-5 | MED | Windows 의 `token_file` | 재 보니 토큰이 나와서 헬퍼를 바꾸지 않는다고 적었다(§4.5 · M20 · NW124) |
| F-6 | MED | 오너가 봐야 할 행이 추천이다 | 결정 480 과 481 을 ⛔ 로 바꾸고 PR8 과 PR9 의 레인을 결정 487(⛔)로 뗐다 |
| F-7 | MED | `-Server` 설명이 틀렸다 | `-Pair` 는 `-Server` 가 있어야 한다고 고쳤다(§4.12 · F46 · NW125) |
| F-8 | LOW | R17 | 다른 관리자가 승인하는 경우를 적고 등록한 작업의 XML 을 다시 읽어 알아채게 했다(§4.12 · R17) |
| F-9 | LOW | NW115 | 승격 여부를 묻는 함수를 바꿔 끼우는 `단위` 행으로 바꿨다. ps1 의 검사는 그대로 먼저 둔다 |
| F-10 | LOW | 변이 | NW97 · NW103 · NW111 · NW116 · NW118 에 변이를 하나씩 더했다. 지문 비교의 변이는 NW127 에 붙였다 |
| F-11 | LOW | 시간대 | 모르는 이름일 때의 동작은 Windows 에서만 바뀐다고 적었다(§4.9) |
| F-12 | LOW | 설치 한 줄의 주소 | 주소가 릴리스 태그를 가리키고 스크립트가 자기 태그의 wheel 을 받는다고 적었다(§4.12 · 결정 482 · R18) |
| F-13 | LOW | `winhop.execve` | 다 쓴 뒤 돌아오지 않고 끝난다고 적고 NW92 에 확인할 결과를 더했다(§4.11) |
| 모름 1 | — | 형제 브랜치의 상태 | 열린 PR 둘과 아직 올리지 않은 브랜치 하나를 적었다(§5 · §4.12) |
| 모름 2 | — | 방화벽을 켠 `--knock` | PR7 이 잴 값으로 더했다(§3.3) |
| 모름 3 | — | 릴리스 API 의 `digest` | 메인 세션이 잰 값을 적었다(M21) |
| 남은 1 | — | 승격 검사를 어디서 하나 | ps1 과 `worker_install` 에 둘 다 두고 ps1 의 순서를 잠그는 NW126 을 더했다 |
| 남은 2 | — | wheel 의 지문을 무엇이 견주나 | ps1 이 설치 전에 `Get-FileHash` 로 견준다. NW110 은 `단위(win)` 이고 순서를 잠그는 NW127 과 변이를 두었다 |
| 남은 3 | — | 프로필 폴더를 얻지 못했을 때의 로그 | 로그 없이 종료 1 이고 작업 스케줄러의 마지막 결과에 1 이 남는다고 적었다(§4.8) |
| 남은 4 | — | `winhop.execve` 의 쓰기 실패 | `exec_into` 와 `restart_via_installed` 의 두 길을 다 적었다(§4.11) |
| 남은 5 | — | 등록 뒤 되읽기를 보는 행이 없다 | NW128 과 변이 하나를 더했다 |
| 남은 6 | — | 같은 이름의 다른 작업이 있을 때 | 세 값이 다르면 건너뛰지 않고 종료 1 로 끝낸다(§4.12 · NW129) |
| 남은 7 | — | 설치본이 도는 중인지 무엇으로 아나 | 설치 venv 아래의 실행 파일로 도는 프로세스로 보고 모르면 도는 중으로 친다(§4.12 · M22 · NW120 · NW130) |
| 남은 8 | — | `GetUserProfileDirectoryW` 를 둘 파일 | PR1 의 `winapi.py` 에 둔다(§4.1 · §5) |
| 남은 9 | — | 태그별 릴리스 주소 | `releases/tags/v0.15.1` 을 잰 값을 M21 에 더했다 |
| 남은 10 | — | 쓰기에 실패한 자식이 설치본으로 계속 돈다 | 지금의 `exec_failed` 동작과 같으므로 그대로 둔다(§4.11) |
| 남은 11 | — | 설치가 자기를 도는 워커로 본다 | 자기 pid 와 그 부모를 조회에서 빼고 `rcm.exe` 놓기를 작업 등록보다 앞으로 옮겼다(§4.12) |
| 남은 12 | — | ps1 의 조회를 보는 행이 없다 | NW131 과 변이 하나를 더했다 |
| 남은 13 | — | 터미널에서 띄운 워커에 맞지 않는 안내 | pid 를 찍고 작업이냐 터미널이냐에 따라 끝내는 줄을 다르게 찍는다(§4.12) |
| 남은 14 | — | 보통 창에서 작업의 XML 을 읽을 수 있나 | B6 에 더하고 읽지 못하면 종료 1 로 정했다(§3.3 · §4.12) |

### 3판 표 (오너의 답과 말 6)

| 자리 | 2판 | 3판 | 까닭 |
|---|---|---|---|
| §4.8 · PR6 · NW58 · NW63 | 로그온할 때, 관리자 권한 없이 | 부팅할 때, `S4U`, 관리자 승인 한 번 | Q1 = b |
| §3.3 | 작업 스케줄러 한 줄 | 관리자 승인이 있어야 재는 B1 ~ B16 | Q1 = b |
| NW87 · NW88 · NW90 | 재부팅 · 로그오프 행을 뺐다 | 행으로 돌아왔다 | 부팅이 요구가 됐다 |
| NW82 ~ NW86 · NW89 | 없음 | 새 행 | 작업 값 · XML 검사 · Store 판 · 서비스 PATH · 세션 0 의 취소 |
| §4.11 · PR8 · NW91 ~ NW107 | 손으로 올린다. 결정 172 유지 | 따라간다. 172 를 좁힌다 | Q3 = b |
| NW27 | 다른 버전이면 종료 2 | 따라가기를 **껐을 때** 종료 2 | Q3 = b |
| §4.12 · PR9 · NW108 ~ NW119 | 없음 | 한 줄 설치 | 말 6 |
| 결정 448 · 451 · 453 · 468 · 471 ~ 473 | ⛔ | 확정 | 말 5 |
| §3 의 기기 빌드 | 22631 | M10 ~ M19 는 26200 | 다시 읽은 값 |

### 2라운드 표

검증자 A 와 B 가 2판을 따로 읽었다. A 는 HIGH 0 · MED 3 · LOW 3 · 모름 1, B 는 HIGH 0 · MED 1 · LOW 3 · 모름 1 을 냈다.

| 지적 | 등급 | 2판 | 3판 |
|---|---|---|---|
| A F-1 | MED | 드라이브 · UNC 경로를 모든 OS 에서 지운다. 식이 없다 | Windows 에서만. 식을 적고 `https://` 를 확인했다. Rust 는 안 바꾼다(결정 484 · F15 · NW42 · NW77) |
| A F-2 | MED | doctor 프로브의 시한과 git 의 Ctrl-C 를 보는 행이 없다 | NW81 · NW80 |
| A F-3 · B F-3 | MED · LOW | NW49 · NW55 · NW74 · NW32 는 Windows 에서만 빨개지고 NW75 의 끼울 자리가 없다 | `winfiles.is_reparse` 와 가짜 `winproc` 를 끼울 자리로 정했다(§4.5). 네 행에 `단위` 쪽과 변이를 더했다. NW73 의 변이도 더했다 |
| A F-4 · B F-2 | LOW | doctor 의 OS 가지 목록이 덜 찼다 | 다시 grep 해 적고, PR6 이 또 grep 한다(§4.8) |
| A F-5 | LOW | §6 0 이 「명세 1판」 | 「명세」 |
| A F-6 | LOW | 잡의 핸들을 누가 쥐는지, 중첩이 되는지 안 적었다 | §4.2 · M10 · NW79. A 의 「모름」은 이 측정이 답했다 |
| B F-1 | MED | `pair_state.writer_alive` 가 `os.kill` 로 산 판정을 한다 | 모든 부르는 곳이 `OpenProcess` 길. PR2 가 맡는다(F40 · §4.3 · NW78) |
| B F-4 | LOW | 클라이언트의 git 은 트리로 안 끝낸다 | 안 바꾼다고 적었다(§4.5). 로컬 명령이고 macOS 와 같다 |

B 의 「모름」(`os.kill(pid, 0)` 이 남의 콘솔 프로세스에 닿는지)은 재지 않았다. 부르는 곳이 Windows 에 남지 않으므로 답이
설계를 바꾸지 않는다.

### 1라운드 표

검증자 A 와 B 가 1판을 따로 읽었다. A 는 HIGH 0 · MED 5 · LOW 5, B 는 HIGH 1 · MED 4 · LOW 4 를 냈다.

| 지적 | 등급 | 1판 | 2판 |
|---|---|---|---|
| B1 · B2 | HIGH · MED | `[[tools]]` 에 `windows` 키를 더한다. 그 키를 거절하는 시험이 있고 문서와 예시를 맡은 PR 이 없다 | 키를 더하지 않는다. `any` 만 쓴다(결정 470 · NW70) |
| A1 · B3 | MED | `runner-abandon-leaves-group` 의 앵커를 고쳐야 한다 | 그 앵커는 SIGTERM 이라 고칠 것이 없다(§4.1 · §5 · R11) |
| A2 | MED | git 과 doctor 프로브의 시한 처리가 빠졌다 | F33 · §4.5 · §4.8 · NW74 |
| A3 | MED | 클라이언트가 정션을 따라 밖의 파일을 보낼 수 있다 | §4.5 · NW75 · 변이 하나 |
| A4 · B5 | MED | 요청보다 좁힌 범위가 추천으로만 있거나 §11 에 없다 | 결정 448 을 ⛔ 로 올리고 질문 6 을 더했다 |
| A5 | MED | 짝짓기 없는 `rcm setup` 이 쓴 설정을 보는 행이 없다 | NW76(PR7) |
| B4 | MED | `OpenProcess` 의 다른 오류를 정하지 않았다 | 모름으로 정했다(§4.3 · NW72 · NW73 · 변이 하나) |
| A6 | LOW | 짝짓기 상태 파일의 읽는 쪽이 빠졌다 | F9 · §4.6 |
| A7 · B7 | LOW | NW29 가 PR7 에 있다 | PR2 로 옮겼다 |
| A8 | LOW | 관찰하기 어려운 문구 | NW12 · NW59 · NW69 · NW71 을 고쳤다. NW8 은 그대로 둔다. 거짓과 모름을 둘 다 「안 사라짐」으로 다루기 때문이다. NW9 는 멈춤 순서 하나를 보는 행이라 나누지 않았다 |
| A9 | LOW | doctor 의 다른 리눅스 가지 | §4.8 |
| A10 | LOW | R5 와 §4.8 의 말이 다르다 | R5 를 맞췄다 |
| B6 | LOW | 모든 OS 에서 바뀌는 경로 지우기가 §5 에 없다 | §5 에 적었다 |
| B8 | LOW | 변이가 없는 규칙 | NW50 · NW68 의 변이를 더했다. `단위(win)` 행은 macOS 변이가 잡지 못해 더하지 않았다(§7.2) |
| B9 | LOW | PR1 의 short 추천이 레인 조건의 글자와 다르다 | 바꾸지 않았다. 질문 5 로 오너가 정한다 |

A 의 「모름」 둘 가운데 형제 PR 은 메인 세션이 있는 것을 확인했고 §1.1 의 줄 범위는 B 가 확인했다. B 의 「모름」(F1)은 이
sha 의 패키지 모듈을 Windows 의 Python 3.12 로 하나씩 import 해서 확인했다. 실패한 모듈은 F1 의 넷뿐이었다.

### 1판 표 (scenario-author 의 표에서 바뀐 것)

| 행 | 바뀐 것 | 이유 |
|---|---|---|
| NW1 | 「`os.kill(pid, 0)` 이 대상을 끝낸다」를 지움 | 잰 것은 다르다: 예외 없음, 산 자식 생존(M1a). 신호 0 은 `CTRL_C_EVENT` 이고 답을 안 주므로 여전히 쓰지 않는다 |
| NW2 (a) | 「확인됨 아님」 → 확인됨 | 생성 시각이 다르면 pid 가 재사용된 것이고 오늘의 판정이 확인됨이다(F4) |
| NW2 (b) | NW34 로 나눔 | 한 행에 결과 하나 |
| NW3 | 잠금만 남김 | 서버의 펜싱(옛 워커 종료 0)은 OS 와 무관하고 기존 시험이 지킨다 |
| NW4 (a) | 「다시 뜬 워커가 이어받아 `succeeded`」 → `lost` · 종료 3 | 이어받는 길은 POSIX 에도 없다(F27) |
| NW4 (b) | NW65 로 나눔 | 한 행에 결과 하나 |
| NW5 | 늦은 결과(`late_result`)를 뺌 | 트리가 워커와 같이 끝나 늦은 결과를 낼 프로세스가 없다 |
| NW6 | 파일 바꾸기(NW6) · 끊긴 동안의 결과(NW61)로 나눔 | 쓰는 순간에 워커를 죽이는 것은 명령으로 못 맞춘다 |
| NW7 | 한 번 실행(NW7) · 홀드(NW60)로 나눔. `release-hold` 둘째 종료 1 은 뺌 | 뒤의 것은 서버 동작이고 OS 와 무관하다 |
| NW8 | 「감독자를 죽이면」을 빼고 사라짐 판정으로 | Windows 에는 감독자가 없다(결정 453) |
| NW9 | 시한을 NW35 로 나눔 | 한 행에 결과 하나 |
| NW10 | 7(NW10) · 깨짐 코드(NW36)로 나눔. 종료 0 과 띄우지 못함은 NW39 · NW31 | 한 행에 결과 하나 |
| NW11 | Ctrl-C 만 남김 | 종료 코드 표 자체는 OS 와 무관하다. 실기 NW25 가 명령마다 종료 코드를 본다 |
| NW12 | 쓰기(NW12 · NW69 · NW71) · 검사(NW43 · NW44)로 나눔 | 한 행에 결과 하나, PR 경계 |
| NW13 | 새지 않음만 남김 | 나머지 짝짓기 흐름은 OS 와 무관하다. 짝지은 워커는 NW25 의 `--check` 가 본다 |
| NW14 | 비밀(NW14) · 기본 목록(NW39)으로 나눔 | 한 행에 결과 하나 |
| NW15 | 긴 경로를 NW48 로. `/abs` 를 뺌 | `/abs` 는 기존 거절 종류 `absolute_path` 가 다룬다 |
| NW16 | 겹치는 이름(NW16) · 심링크(NW47) · 실행 비트(NW51) · 두 번 같은 해시(NW52)로 나눔 | 한 행에 결과 하나 |
| NW17 | 「다음 잡이 더러운 폴더」와 「청소기의 다음 회차」를 뺌 | 폴더는 잡마다 따로이고 워커에는 회차 청소기가 없다(F28). 남은 자식은 끝난다(결정 451) |
| NW19 | 마커(NW19) · 큰 출력(NW62)으로 나눔. `--follow` 로 곧바로 보이는지는 뺌 | 로그 흘리기 코드는 OS 와 무관하다 |
| NW20 · NW21 | NW21 은 판정만. 안내는 NW59 · NW70. 예시 사용자 이름을 지움 | 한 행에 결과 하나. 공개 레포의 개인정보 |
| NW22 | 지킴이(NW22 · NW56 · NW57) · setup(NW58) · 실기(NW63)로 나눔. 재부팅 · 로그오프 행은 뺌 | 명령으로 되풀이할 수 없다. PR6 이 손으로 한 번 재어 PR 본문에 싣는다. 설계와 다르면 §13 에 적는다 |
| NW23 | 표본(NW23) · 사실(NW53) · id(NW54) · 화면(NW64)으로 나눔 | 한 행에 결과 하나 |
| NW24 | JSON(NW24) · 사람 출력(NW66)으로 나눔 | 한 행에 결과 하나 |
| NW26 | `--at` 이 친 글자대로 가는지는 뺌 | 서버가 푸는 값이고 OS 와 무관하다 |
| NW27 | 「따라간다」 갈래를 뺌 | 질문 3 의 기본값. 답이 b 면 PR8 이 행을 새로 쓴다 |
| NW28 | 「이 빌드의 워커가 옛 서버에 등록」과 「옛 macOS 워커」를 빼고 클라이언트만 | 등록은 같은 버전만 된다(F7) |
| NW29 | 문서 검사를 NW67 로. 「기존 시험이 초록」은 §6 21 | WSL2 안의 `discover` 안내는 기존 `tests/test_windows_wsl_hints.py` 가 본다 |
| 새 행 | NW32 · NW33 · NW37 · NW38 · NW40 ~ NW42 · NW45 · NW46 · NW49 · NW50 · NW55 · NW68 | 설계와 측정에서 나왔다(M2 · M2c · M3 · M4 · M5b · F10 · F12 · F15 · F18) |

scenario-author 가 남긴 물음 Q1 ~ Q16 은 아래 결정과 질문으로 갔다.

| 물음 | 간 곳 | 물음 | 간 곳 |
|---|---|---|---|
| Q1 | 448 | Q9 | 464 |
| Q2 | 질문 1(468) | Q10 | 463 |
| Q3 | 452 | Q11 | 질문 3(471) |
| Q4 | 질문 2(451) | Q12 | 465 |
| Q5 | 질문 2(453). 추천이 다르다: 「할 수 없음」이 아니라 돌린다. Job Object 가 트리를 끝냄을 쟀다(M2) | Q13 | 466. 추천이 다르다: 서버 오프셋은 wire 변경이다 |
| Q6 | 460 · 461. 추천이 다르다: 심링크를 늘 거절하지 않고, 만들어 확인한다 | Q14 | 469 |
| Q7 | 459 | Q15 | 질문 4(472) |
| Q8 | 457 | Q16 | 462 |

scenario-author 의 표에 없던 새 물음은 레인 하나이고 질문 5(473)로 갔다.

## 13. 구현하며 바뀐 것

PR 마다 구현 라운드의 `workplan_diff` 를 옮겼다. 오너는 이 행들을 아직 하나씩 확인하지 않았다. PR1 부터
PR6 까지의 행은 여기에 없다.

### PR7 명령 열기 · 출력 · 문서 (`feat/windows-native-run-enable`, `docs/windows-native-worker-guide`)

| 표시 | 무엇 | 명세 | 구현 | 까닭 | 정한 곳 |
|---|---|---|---|---|---|
| not in spec | `rcm shelf get` 의 대소문자만 다른 두 이름 | no definition | 하나도 쓰지 않고 종료 3 | 하나가 다른 하나를 말없이 덮는다 | implementation call (P2), owner not yet confirmed |
| not in spec | Windows 터미널의 ANSI | no definition | 명령이 시작할 때 켠다 | 옛 콘솔 창은 화면을 지우는 글자를 그대로 찍는다 | implementation call (P2), owner not yet confirmed |
| not in spec | `implementation = "rust"` 거절 문장의 뒷부분 | no definition | `use implementation = "python"` | WSL 로 가라는 말보다 바로 쓸 수 있는 답이다 | implementation call (P2), owner not yet confirmed |
| not in spec | 역할을 안 적은 `rcm setup` 과 `rcm doctor` | no definition | 물어서 고르거나 스스로 찾은 코디네이터 역할도 같은 문장으로 거절한다 | 적은 역할만 보면 빠져나간다 | implementation call (P2), owner not yet confirmed |
| not in spec | `rcm init client` 와 `rcm init worker` 의 다음 할 일 줄 | no definition | Windows 에서는 `export` 와 `--service-file` 대신 설정 파일의 token 과 `rcm setup --role worker` 를 말한다 | Windows 에 없는 명령이었다 | implementation call (P2), owner not yet confirmed |
| not in spec | 상태 파일을 남이 열 수 있을 때의 `rcm run` 경고 | no definition | 경로와 SID 없이 `rcm cancel` 이 고치는 법을 말한다고만 쓴다 | CI 로그에 남기 쉽다 | in file of P2-1, scope 4 |
| not in spec | 프로브가 찾는 `bash` 와 `python` | no definition | WSL 을 여는 파일과 스토어 별칭을 건너뛴다 | 잡과 같은 도구를 재야 한다 | in file of P2-1, scope 5 |
| not in spec | 패키지 분류의 Windows 줄 | no definition | `Windows :: Windows 11` 하나만 | 다른 Windows 는 돌려 보지 않았다(§2) | implementation call (P2), owner not yet confirmed |
| not in spec | CHANGELOG 의 앞 PR 항목(PR2 · PR3 · PR5 · #345) | no definition | 「rcm 은 아직 Windows 를 거절한다」는 말을 뺐다 | 같은 릴리스에서 사실이 아니게 된다 | implementation call (P2), owner not yet confirmed |

### PR8 서버 버전 따라가기 (`feat/windows-worker-follows-server-version`)

| 표시 | 무엇 | 명세 | 구현 | 까닭 | 정한 곳 |
|---|---|---|---|---|---|
| differs from spec | §4.11 1 · NW94 의 자식 띄우기 | `winproc.spawn` 과 같은 방법으로 읽힌다 | `winhop._spawn` 이 새 프로세스 그룹 없이 띄운다 | 새 그룹의 프로세스는 Ctrl-C 를 받지 못한다. 진짜 콘솔 신호 시험으로 확인했다 | implementation call (P2), owner not yet confirmed |
| not in spec | §4.11 1 의 쓰다 끊긴 글 | no definition | 갈아타지 않는다. 자식의 종료 코드가 0 이 아니면 그 코드로, 0 이면 1 로 끝난다 | 자식이 쓰는 중에 강제로 끝난 경우의 코드를 잃지 않는다 | implementation call (P2), owner not yet confirmed |
| not in spec | §4.11 1 의 자식이 끝난 뒤 남은 자손 | no definition | 앞단이 트리를 끝내고 비었는지 본 다음에만 다음 자식을 띄운다. 5 초 안에 안 비면 갈아타지 않는다 | 자식이 한순간에 둘이 되지 않게 한다(NW92) | implementation call (P2), owner not yet confirmed |
| differs from spec | §4.11 2 의 첫 자식 | `RESTART` 코드로 띄운다 | 같은 코드를 `restart_via_installed` 가 아니라 `become_worker_front` 가 띄운다 | `restart_via_installed` 는 다시 실행한 시각을 남겨 처음 300 초 동안 서버를 따라가지 않게 만든다 | implementation call (P2), owner not yet confirmed |
| differs from spec | 권한이 넓은 캐시 폴더(§4.11 3 · §4.6) | 이유 한 줄 | 이유 한 줄 다음에 폴더를 지우라는 줄을 하나 더 낸다. `icacls` 줄은 내지 않는다 | 남이 쓸 수 있던 폴더의 코드는 권한을 고쳐도 믿을 수 없고 캐시는 지우면 다시 만든다 | implementation call (P2), owner not yet confirmed |
| differs from spec | §4.11 3 의 캐시 폴더 검사 | 캐시 뿌리와 `clients` 의 접근 목록을 본다 | 둘 중 하나가 정션이나 링크여도, 뿌리의 부모를 남이 바꿀 수 있어도 `cache_unsafe` 다 | 검사한 뒤에 바꿔칠 수 있었다. 진짜 정션으로 확인했다 | review round 1, finding 3 |
| not in spec | §4.11 2 의 자식을 못 띄운 `rcm worker` | no definition | `rcm: cannot start the worker: <이유>` 한 줄과 종료 1 | 앞단이 되지 못한 프로세스가 워커로 이어지면 안 된다 | implementation call (P2), owner not yet confirmed |
| not in spec | §4.11 1 의 갈아타지 못한 앞단의 문구 | no definition | 모르는 꼴, 쓰다 끊긴 글, 끝난 것을 못 보거나 못 읽은 것을 세 문장으로 따로 말한다 | 원인을 모르는데 버전 탓이라고 말했다 | review rounds 1 and 2 |
| differs from spec | `rcm worker --check` 의 `version` 행 | §1.1 에 고칠 곳으로만 있다 | Windows 에서도 「registering follows the server version」 이라고 말한다 | `os.name` 을 보던 자리다 | implementation call (P2), owner not yet confirmed |
| differs from spec | §7.1 의 버전 확인(NW104 · NW105) | `rcm machines` 의 워커 버전으로 판정한다 | 서버 DB 의 `workers` 표를 읽기 전용으로 본다 | `rcm machines` 와 어떤 API 도 워커의 버전을 보이지 않는다. 사람이 볼 곳은 워커 로그뿐이다 | implementation call (P2), owner not yet confirmed |
| differs from spec | 되돌린 서버를 따라가는 때(NW105) | 이어서 되돌리면 워커의 버전이 앞 버전이다 | 되돌린 지 약 5 분 뒤에 바뀐다(실측 294 ~ 296 초). 그동안 옛 버전으로 잡을 돈다 | M5q 의 300 초 고리 막기를 그대로 쓴다 | implementation call (P2), owner not yet confirmed |
| differs from spec | 드레인 중의 claim(NW95) | 새 claim 이 0 이다 | 드레인을 시작할 때 이미 열려 있던 long poll 이 돌려준 잡은 받아서 돈다. 그 뒤의 claim 은 0 이다 | M5q §3.3 의 2 가 정한 것이다. 실기에서 봤다 | `docs/m5q-workplan.md` §3.3 |
| differs from spec | §7.2 의 PR8 변이 | 아홉 | 열아홉 | `cli` 의 두 자리와 검증 1라운드의 몫을 더했다 | review round 1, finding 4 |
| differs from spec | NW104 ~ NW106 · NW123 의 실기 수단(§7.3) | `m5y_live.py` 가 돈다 | 인계 폴더의 `live_follow.py` 로 돌았다 | 그 파일은 다른 리드가 만드는 중이었다 | implementation call (P2), owner not yet confirmed |

### PR9 한 번 실행하는 설치 (`feat/windows-worker-one-command-install`)

| 표시 | 무엇 | 명세 | 구현 | 까닭 | 정한 곳 |
|---|---|---|---|---|---|
| not in spec | `-Pool` 옵션 | no definition | 기본 `windows`. 페이지에서 다른 풀을 고르면 거절하고 새 코드로 다섯 번까지 한다 | 페이지의 풀 칸이 `default` 로 열려 남의 잡이 올 수 있다 | implementation call (P2), owner not yet confirmed |
| not in spec | `rcm-native-worker.cmd` | no definition | 두 번 눌러 실행하는 파일. 릴리스 태그의 스크립트를 받는다 | 터미널에 치지 않게 한다 | implementation call (P2), owner not yet confirmed |
| differs from spec | `-Server` 없이 실행 | `--knock` 의 LAN 모드 | 먼저 망에서 찾는다. 하나만 답하면 이름과 주소를 보이고 한 번 묻는다. 예가 아니거나 터미널이 없으면 종료 2 다. 답이 없거나 여럿이면 LAN 모드다 | 망의 답은 누구나 낼 수 있다 | review round 1, finding 2 |
| not in spec | 화면에 그대로 보일 수 없는 주소가 답함 | no definition | 묻지 않고 종료 2 로 끝내고 `-Server` 로 달라고 한다 | 사람이 보지 못한 주소에 예라고 답하게 된다 | review round 2 |
| not in spec | 찾은 주소로 짝지을 때의 안내 | no definition | 링크 없이 늘 쓰던 rcm 페이지를 열라고 한다 | 그 링크에 관리자 토큰을 넣게 된다 | review round 1, finding 2 |
| differs from spec | 승인 창 사이의 XML 바꿔치기(§9 R17, §4.12) | 막지 못하고 알아채기만 한다 | 파일을 쥐고 글자까지 견준 뒤 승격하고 끝날 때까지 놓지 않는다. 다르거나 못 열면 승인을 묻지 않고 종료 1 | 승인한 사람이 관리자 작업을 등록할 수 있었다 | review round 1, finding 1 |
| differs from spec | 등록 확인 | `rcm worker --check` 실행 | 그 명령의 `worker state` 판정 함수를 직접 부른다 | 같은 판정이고 출력을 해석하지 않는다 | implementation call (P2), owner not yet confirmed |
| not in spec | 맞는 작업이 있는데 워커가 안 돎 | no definition | `schtasks /Run` 으로 시작하고 보통 권한으로 안 될 때만 승격한다 | 멈춘 뒤 다시 실행하라는 안내가 끝까지 되게 한다 | implementation call (P2), owner not yet confirmed |
| not in spec | 작업은 없고 터미널에서 워커가 돎 | no definition | 종료 1 로 끝내고 워커를 끝내는 법을 안내한다 | 둘째 워커가 첫째의 잡을 끊는다 | implementation call (P2), owner not yet confirmed |
| not in spec | 등록되지 않은 옛 작업 XML 이 다른 설치를 가리킴 | no definition | `.old` 로 옮기고 새로 쓴다 | 그대로 등록하면 없는 Python 을 띄운다 | implementation call (P2), owner not yet confirmed |
| differs from spec | ps1 의 도는 프로세스 조회 | 설치 자신과 그 조상을 뺀다 | 자기 조상을 빼지 않는다 | 설치 venv 안에서 부른 스크립트는 도는 것으로 치는 쪽이 안전하다 | implementation call (P2), owner not yet confirmed |
| differs from spec | 도는 워커를 끝내는 줄 | 작업이 도는 중이면 작업을 끝내는 줄, 아니면 Ctrl-C | 늘 둘 다 찍는다 | 보통 창이 그 작업을 못 볼 수 있다 | implementation call (P2), owner not yet confirmed |
| not in spec | `-Lanes` 안내 | no definition | 사람이 `-Lanes` 를 줬고 값이 다를 때만 적용하지 않았다고 한다 | 기본값 1 은 사람이 고른 값이 아니다 | implementation call (P2), owner not yet confirmed |
| not in spec | 새로 짝짓는 안내 줄 | no definition | `--force config` 를 쓰고 작업 XML 이 있으면 `--force service` 도 쓴다 | 하나만 쓰면 setup 이 거절한다 | implementation call (P2), owner not yet confirmed |
| not in spec | 설치된 rcm 이 스크립트보다 새것 | no definition | 그대로 둔다. `-Wheel` 을 준 때만 내린다 | 앞선 버전을 되돌리지 않는다 | review round 1, finding 7 |
| not in spec | winget 의 시간 제한 | no definition | 30 분 | 멈춘 설치를 끝없이 기다린다 | review round 1, finding 9 |
| differs from spec | 표지 없는 venv 폴더(NW133) | 건드리지 않고 종료 1 | 비어 있으면 이어서 쓴다 | 표지를 쓰기 전에 끊긴 실행이다 | review round 1, finding 6 |
