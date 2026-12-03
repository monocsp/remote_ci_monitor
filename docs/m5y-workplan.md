# M5y 작업 명세: 네이티브 Windows 워커와 클라이언트

> 이 문서는 M5y 의 작업 명세 2판이다. 1판은 커밋 `03842d96ff2f0dd4f173bafd83c26e79a7485b70` 이고 2판은 1라운드 격리 반박의 지적을 반영했다(§12). M5y 는 rcm 의 워커와 클라이언트를 WSL(Windows 안에서 리눅스를 돌리는 기능) 없이
> Windows 에서 바로 돌게 하는 마일스톤이다.
>
> 출처는 2026-12-03 오너의 말이다. 원문을 그대로 옮긴다. 본문에서는 아래 번호를 써서 「말 1」, 「답 2」처럼 부른다.
>
> 1. 「자 이 rcm에서 어떤프로젝트인지 분석하고 이거를 다른 컴퓨터에서 연결이 되어서 이 컴퓨터가 rcm ci게이트 들어오면 역할받아서 돌릴 수 있도록 환경을 만들려고 해 무슨말인지 분석해서 적용해봐 그리고 windows에 맞게 프로젝트가 짜여져있진않을거야 windows에도 맞게 잘 적용해야하는 내용들을 수정해서 dev main에 올리면 돼」
> 2. 두 물음의 답: 실행 환경 「둘 다, WSL2 먼저」, 돌릴 잡 「rcm-ci의 리눅스 검사 추가」.
> 3. 「우선 내가 대답한 작업이 되게 방대하니까, 이거를 명확하게 어떻게 작업할건지 따로 네가 작업진행표를 작성해두고 거기에 체크해가면서 작업하고 병렬로 진행할 수 있으면 최대한 멀티에이전트로 병렬로 진행해」
> 4. 「아 참 근데 이 메인워크트리는 데브브랜치 바라보고 작업하는게 가장 맞아보이고, 네가 멀티에이전트로 작업할때는 워크트리와 브랜치 만들면서 작업하고 다하면 삭제하는거 알지?」
>
> 같은 요청의 다른 절반인 WSL2 워커와 리눅스 검사는 이 명세에 들어 있지 않다. 다른 브랜치에서 진행한다.
>
> 설계에 관한 오너의 답은 아직 하나도 없다. 확정된 것은 결정 447 의 방향뿐이다. §4 의 설계는 §11 에 적은
> 추천과 질문의 기본값을 전제로 쓴 것이고 오너가 아직 확인하지 않았다. 오너에게 물을 여섯 가지는 §11 의 ⛔ 행에 있다. 본문의 「질문 1」부터 「질문 6」까지는 그
> 여섯 가지를 가리킨다.
>
> 결정 번호는 447 부터 473 까지 쓴다. 시나리오 접두어는 `NW` 다.
>
> 코드 핀은 `76865c5f8d61f9e30c1fdde2da66d63e4c0ebd02` 다(origin/dev, v0.15.1). 이 문서의 파일:줄은 모두 이 커밋 기준이다.

## 0. 한 줄

Windows 11 에서 WSL 없이 `rcm worker` 와 클라이언트 명령을 쓸 수 있게 한다. 코디네이터(`rcm serve`)와 Rust 워커는 계속
macOS 와 Linux 전용이다. 워커가 서버와 요청자에게 하는 약속은 셋이다. 거짓 성공을 내지 않는다. 되돌릴 수 없는 잡을 두 번
돌리지 않는다. 취소하면 자식 프로세스까지 끝낸다. 이 약속은 그대로 지키고 OS 수단만 바꾼다. 구현 PR 은 일곱 개다. 마지막
PR7 이 열기 전까지 Windows 는 지금처럼 한 줄을 찍고 종료 2 로 거절한다.

## 1. 출처와 오너 결정

| 원하는 것 | 요청의 말 | 이 계획이 정하는 것 |
|---|---|---|
| Windows 컴퓨터가 게이트 잡을 받아 돌린다 | 말 1 「이 컴퓨터가 rcm ci게이트 들어오면 역할받아서 돌릴 수 있도록」 | 워커: PR2 ~ PR7 |
| 프로젝트를 Windows 에 맞게 고친다 | 말 1 「windows에도 맞게 잘 적용해야하는 내용들을 수정해서」 | 파일 · 프로세스 · 비밀 · 표본 · 자동 시작(§4) |
| 네이티브를 따로 한다 | 답 2 「둘 다, WSL2 먼저」 | 이 명세. 결정 447 |
| 진행표 · 병렬 | 말 3 | §6 체크리스트. 물결 2 는 PR 다섯 개를 동시에 |
| 작업마다 워크트리 | 말 4 | PR 하나에 브랜치 하나 · 워크트리 하나. 머지 뒤 지운다 |
| dev · main 에 올린다 | 말 1 「dev main에 올리면 돼」 | PR7 뒤 릴리스. 버전은 메인 세션이 정한다 |

이미 확정된 것은 네이티브 이식을 한다는 방향이다(답 2). 나머지는 모두 §11 에 있다.

이 계획이 앞선 결정에 하는 일은 셋으로 나뉜다.

- **뒤집는 것.** `PLAN.md:36` 의 「Windows 는 범위 밖으로 명시한다」와 결정 381(`docs/m5u-workplan.md:1302`)이다.
- **좁히는 것.** 결정 396 의 「네이티브 Windows 는 안 된다」(`docs/m5w-workplan.md:717`)이다.
- **그대로 두는 것.** 결정 172(`docs/m5q-workplan.md:1033`)이다. 서버 버전이 오르면 워커와 클라이언트가 그 버전을 따라가는 기능을 Windows 에서는 끈다는 결정이다. 그대로 둘지는 질문 3 의 답에 따른다.

### 1.1 「네이티브 Windows 안 됨」을 말하거나 잠그는 곳

아래는 모두 PR7 이 다룬다. PR7 이 머지되기 전에는 지금 문장이 사실이다.

| 종류 | 자리 | 할 일 |
|---|---|---|
| 코드 | `src/remote_ci_monitor/cli.py:14-25`(import 관문) · `:148-153`(`NATIVE_WINDOWS_HINT`) | 명령별 관문으로 바꾼다(§4.10) |
| 코드 | `src/remote_ci_monitor/cli.py:4050-4062`(`init worker --service-file`) | Windows 면 `rcm setup --role worker` 를 가리키는 한 줄 · 종료 2 |
| 코드 | `src/remote_ci_monitor/cli.py:5320-5330` · `src/remote_ci_monitor/follow.py:48-51, 163, 1305` · `follow.py` `maybe_follow` 의 `osn != "posix"` | 질문 3 기본값이면 안 고친다 |
| 패키지 | `pyproject.toml:25-26` classifiers | Windows 줄을 더한다 |
| 문서 | `PLAN.md:36` · `README.md:43-44` · `README.ko.md:45-46` · `docs/usage.md:369-427` · `docs/usage.ko.md:355-413` · `docs/configuration.md:2800-2801` · `docs/acceptance/plan-conformance-checklist.md:15` | 새 동작으로 |
| 얼린 명세 · 이력 | `docs/m4-workplan.md:89` · `docs/m4-test-scenarios-b.md:126` · `docs/m5q-workplan.md:98, 810, 1033` · `docs/m5u-workplan.md:132, 160, 1302, 1501` · `docs/m5w-workplan.md:50, 88, 137, 717` · `docs/m5tb-workplan.md:200` · `docs/m5t-workplan.md:127, 584` · `CHANGELOG.md:598-601, 3055` | 고치지 않는다. 결정 447 이 대신한다 |
| 시험 | `tests/test_windows_wsl_hints.py:36-39, 93-123, 126-128` | 명령별 거절로 일부러 고친다 |
| 시험 | `tests/test_docs_windows_wsl.py` 의 `test_ww4_usage_windows_section_quotes_the_native_windows_line_from_the_code` · `test_ww4_the_native_windows_line_names_the_section_that_exists` · `test_ww5_readme_out_of_scope_sentence_links_the_windows_section` | 새 절 · 새 문장으로 |
| 시험 | `tests/test_packaging.py:139-142`(`test_classifiers_do_not_claim_windows`) | 뒤집는다 |
| 시험 | `tests/test_cli_init_worker.py:332-339` | 새 문장으로 |
| 시험 | `tests/test_follow_cli.py:959-962` · `tests/test_follow_rules.py:858-860` | 질문 3 기본값이면 그대로 |
| 변이 | `ww1-native-windows-not-refused`(`scripts/mutcheck.py:4984-4994`, 목록 `:70`) | 새 관문의 변이로 바꾼다 |

## 2. 범위

rcm 이 하는 일은 다음 셋이다.

- Windows 11 에서 네이티브로 도는 `rcm worker` 를 만든다. 등록, 잡 실행, 취소, 시한, 재시작 판정, 로그, 산출물, 짝짓기, `--check` 가 여기에 든다.
- Windows 에서 네이티브로 도는 클라이언트를 만든다. `docs/commands.md` 의 클라이언트 명령이 대상이다.
- `rcm setup --role worker|client` 와 `rcm doctor` 를 Windows 에서 쓸 수 있게 하고 자동 시작 파일을 만든다.

rcm 이 하지 않는 일은 다음과 같다.

- 코디네이터 명령과 `implementation = "rust"` 는 지원하지 않는다. 한 줄을 찍고 종료 2 로 끝난다. 거절하는 명령의 목록은 §4.10 에 있다.
- 서버 버전을 자동으로 따라가는 기능은 만들지 않는다(질문 3 의 기본값).
- Windows 서비스(SCM)로 등록하지 않고 MSI 나 winget 설치 파일도 만들지 않는다.
- ARM64 Windows, Windows 10, Windows Server 에서는 확인하지 않는다. 값은 `—` 이고 그 기기에서 §7.4 를 돌려야 알 수 있다.
- `rcm-ci` 프리셋을 Windows 에서 돌게 만들지 않는다. 프리셋이 `sh` 나 `bash` 를 요구하면 그 도구가 있는 Windows 만 그 잡을 할 수 있다.

오너가 할 일은 둘이다. §11 의 ⛔ 여섯 질문에 답한다. 서버를 올린 뒤에는 자기 Windows 컴퓨터에서 설치, 짝짓기, 자동 시작
등록 줄을 실행한다.

하위 프로젝트가 할 일은 없다.

얼린 계약에 주는 영향은 아래 표와 같다.

| 계약 | 바뀜 |
|---|---|
| `schema_version`(1) · DB 버전(27) · 마이그레이션 | 없음 |
| 워커 프로토콜(2) · 건강 기능 키 · `summary_code` | 없음 |
| `/api/status` · 잡 JSON | 키는 그대로. 값이 넓어진다: 호스트 `os = "windows"`, 호스트 `load = null`, `exit_code` 가 2147483648 ~ 4294967295 일 수 있다 |
| 종료 코드 | 없음. Windows 에서 지원하지 않는 명령은 지금처럼 2 |
| CLI 명령 · 플래그 | 새 것 없음 |
| 설정 키 | 없음 |
| `proc.json`(워커 로컬) | `start` 값의 새 꼴 `win:<숫자>` |

## 3. 실측과 코드 제약

잰 기기는 하나다. Windows 11 Pro 22631 에 Python 3.12.10 과 Git for Windows 가 깔려 있다. 시험이 스스로 띄운 프로세스와
자기 폴더만 썼다. 코드 줄은 고정 sha 기준이고 폴더를 적지 않은 파일은 `src/remote_ci_monitor/` 아래에 있다.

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

### 3.1 코드

| # | 사실 | 설계에 주는 것 |
|---|---|---|
| F1 | Windows 에서 import 가 안 되는 패키지 모듈은 넷(잼): `cli`(관문, 종료 2), `submissions.py:28` · `remote_worker.py:27`(`import fcntl`), `pair_state.py:329`(기본 인자 `os.geteuid`) | PR2 · PR3 이 먼저 import 를 연다 |
| F2 | 잡은 `runner.py:466-474` 한 자리에서 `start_new_session=True` 로 뜬다. 신호 자리 일곱: `runner.py:564, 583, 627, 645, 649, 690, 697`. 그중 `:583, :627, :649, :697` 이 `signal.SIGKILL` 을 쓰고 Windows 에는 그 이름이 없다(M1) | §4.2 |
| F3 | 그룹 확인은 `killpg(pgid, 0)`(`runner.py:665-672`). 표식 잡은 감독자 아래에서 돈다(`runner.py:451`). `job_supervisor.py` 는 POSIX 전용 | §4.2, 결정 453 |
| F4 | 신원 `start` 는 `linux:` · `ps:` 만 유효하다(`remote_worker.py:1288`). `judge_orphan`(`remote_worker.py:1429-1509`): `proc.json` 없음 → 확인됨, `start` 다름 → 확인됨(pid 재사용), 신호를 못 보냄 → 몫 안에 사라졌으면 확인됨, 아니면 모름 | §4.3 |
| F5 | 세션 잠금은 `flock`(`remote_worker.py:1383-1396`). 세션 폴더를 지울 때 잠금 fd 가 열려 있다(`prepare_sessions` `:2145`, `_drop_own_session` `:2196`, `_settle_reported` `:2207`) | Windows 는 공유 삭제 핸들(M3 · M3a) |
| F6 | 폴더 fsync 는 폴더를 열어야 한다(`remote_worker.py:1350`, `pair_state.py:522`). Windows 는 `PermissionError`(M3) | Windows 는 하지 않고 오류로 세지 않는다 |
| F7 | 등록은 워커 버전이 서버와 글자까지 같아야 한다(`remote_workers.py:685`, 아니면 409). 따라가지 않는 워커는 서버를 올릴 때마다 종료 2 로 멈춘다. 버전이 섞일 수 있는 것은 클라이언트뿐이다 | 질문 3, NW27 · NW28 |
| F8 | 종료 코드 요약은 절댓값 2^31 미만만 읽는다(`core/outcome.py:408-413`). 3221225477 을 넣으면 `exit ?` 가 나온다(잼). 서버는 정수면 받는다(`remote_workers.py:1452-1454`) | 결정 455 |
| F9 | 비밀 파일 검사는 POSIX 모드 비트다(`config.py:1735-1739`, 부르는 곳 `:1719, :1765, :2075`). Windows 의 모드는 늘 `0o100666` 이라 **늘 거절**한다. 쓰는 곳: `cli.py:3917-3929`, `setup.py:2032-2060`, `submissions.py:84-98`, `pair_state.py:491-526`. 짝짓기 상태 파일은 읽을 때도 uid 와 0600 을 본다(`pair_state.py:153-189`) | §4.6 |
| F10 | `pair_state.py:506-511` 은 `O_BINARY` 없이 연 fd 에 `os.write` 한다. Windows 는 `\n` 을 `\r\n` 로 바꾼다(M3). `fdopen(fd, "wb")` 길은 안 바꾼다 | PR3 이 플래그를 더한다 |
| F11 | `hostsample.py:206` `os.geteuid()` 때문에 호스트 사실이 `AttributeError` 로 죽는다(잼). `hardware_id` 는 None(잼). `sample_once` 는 `unsupported platform`. 서버는 `os` 로 64 자 이하 아무 글이나 받는다(`capabilities.py:102-131`). 레인 2 이상은 표본이 없으면 `no_sample` 로 붙들린다(fail-closed, `core/admission.py`). load 는 없어도 된다 | §4.7 |
| F12 | 프로브도 `start_new_session` · `killpg` 다(`hostsample.py:256-283, 353-360`) | PR5 가 §4.2 의 도우미를 쓴다 |
| F13 | 잡 환경의 기본은 `("PATH", "HOME", "LANG")`(`core/model.py:214`) | 결정 457(M4) |
| F14 | 도구 찾기는 `shutil.which`(`runner.py:210-215`). `requires` 는 `/` 로 시작하는 것만 절대 경로다(`config.py:720-738`) | 결정 458. Windows 프리셋은 도구 이름만 적는다(문서) |
| F15 | 오류 문구의 경로 지우기는 `/…` 만 안다(`runner.py:41, 48-52`). `C:/a/b` 는 `C:<path>` 가 된다(잼). 역슬래시 경로는 그 식에 안 걸려 그대로 남고, 그 문구는 공개 상태 JSON 에 실린다 | PR2 가 드라이브 경로 · UNC 도 지운다 |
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

### 3.3 재지 않은 것

| 값 | 무엇이 재나 |
|---|---|
| 작업 스케줄러: 작업을 감싼 Job Object, `schtasks /End` 가 끝내는 범위, 로그오프 때 동작, XML 인코딩 — `—` | PR6 이 시험용 이름으로 등록해 재고 PR 본문에 싣는다 |
| 다른 사용자 · 승격된 프로세스의 `OpenProcess` — `—`(접근 거부로 예상) | PR2 의 Windows 시험 |
| 심링크 권한이 진짜 없는 계정 — `—`(흉내만 냄) | PR4, 개발자 모드가 꺼진 계정에서 |
| Python 3.11.4 · 3.13 · Store Python — `—` | 그 Python 으로 §7.3 의 시험 |
| 사람이 콘솔에서 친 Ctrl-C — `—`(숨은 콘솔 흉내로는 결론이 없었다) | NW11 실기 |
| 방화벽이 켜진 mDNS 찾기 — `—` | NW25 실기의 `rcm discover` |
| WSL2 안의 시험 서버에 Windows 가 붙는 길 — `—` | §7.4 준비 |
| 50 MB 로그를 흘리는 시간 — `—` | NW62 실기 |
| 빌드 데몬이 잡마다 꺼질 때 느려지는 양 — `—` | 그 도구로 두 번 돌려 재기 |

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
| `winapi.py` | ctypes 얇은 층 + `IS_WINDOWS`. DLL 은 부를 때 연다 | PR1 |
| `winproc.py` | 프로세스 트리(만들기 · 공손한 멈춤 · 끝내기 · 남은 수), 프로세스 신원 | PR1 |
| `winfiles.py` | 비공개 파일 쓰기 · 검사, 잠금, 다시 해 보는 바꾸기와 지우기 | PR1 |
| `worker_keeper.py` | 자동 시작이 띄우는 지킴이 | PR6 |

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

### 4.3 세션 · 고아 판정 · 잠금 (결정 454)

프로세스 신원의 `start` 값은 `win:<생성 FILETIME>` 이다. `_start_valid`(`remote_worker.py:1288`)가 이 꼴을 받는다.

프로세스가 살아 있는지는 `OpenProcess` 로 열고 0 초 동안 기다려 본다. 오류 87 이면 없는 것이고 접근 거부면 있는 것이다.
그 밖의 오류는 「알 수 없음」이다. 열렸더라도 이미 끝난 프로세스면 없는 것이다. `os.kill` 은 쓰지 않는다.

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

JSON 파일 바꾸기가 `PermissionError` 로 막히면 20 ms 간격으로 2 초까지 다시 한다. 그래도 안 되면 지금의 쓰기 실패 처리로
간다. 폴더 fsync 는 하지 않고 오류로 세지도 않는다.

폴더를 지울 때는 읽기 전용을 풀고 다시 한다. 이 일은 2 초를 넘기지 않는다. 남은 폴더는 워커가 시작할 때 하는 쓸기가
지운다(F28).

### 4.4 환경과 도구 (결정 457 · 458)

잡 환경은 지금의 규칙(`env_passthrough` 와 프리셋 `env`)에 아래 목록을 더한 것이다. 이 목록은 Windows 에서 늘 더한다.

`SYSTEMROOT` `WINDIR` `SYSTEMDRIVE` `COMSPEC` `PATHEXT` `TEMP` `TMP` `USERPROFILE` `HOMEDRIVE` `HOMEPATH` `APPDATA` `LOCALAPPDATA` `PROGRAMDATA` `PROGRAMFILES` `PROGRAMFILES(X86)` `PROGRAMW6432` `NUMBER_OF_PROCESSORS` `PROCESSOR_ARCHITECTURE` `OS`

잡이 `HOME` 을 달라고 했는데 그 값이 없으면 `USERPROFILE` 값을 넣는다. 이름은 대소문자를 가리지 않고 찾는다.

도구는 잡의 PATH 폴더에서만 PATHEXT 순서로 찾는다. 현재 폴더는 보지 않는다. 찾은 절대 경로를 `argv[0]` 로 띄우므로 검사와
실행이 같은 파일을 쓴다(M4).

`.sh` 를 `argv[0]` 로 주면 Windows 는 띄우지 못하고(WinError 193) 결과는 `launch_failed` 다. 프리셋은 `bash x.sh` 로 쓴다.
이 점은 문서에 적는다.

### 4.5 워크스페이스와 스냅샷 (결정 459 ~ 462)

**워커가 풀 때.** 첫 바이트를 쓰기 전에 모든 멤버의 이름을 본다. 아래에 걸리면 거절한다.

- `< > : " | ? *`, 역슬래시, 제어 문자가 든 이름
- 점이나 빈칸으로 끝나는 이름
- 예약 이름 `CON` `PRN` `AUX` `NUL` `COM1`~`COM9` `LPT1`~`LPT9`. 확장자가 붙어도 거절한다. Windows 11 은 `nul.txt` 를 받지만(M5) 옛 프로그램이 다르게 읽는다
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

### 4.8 설정 · 자동 시작 · doctor (결정 468 · 470)

`rcm setup --role worker` 는 `worker.toml` 과 작업 스케줄러 XML 을 만든다. 그리고 등록, 시작, 상태, 지우기에 쓸 `schtasks`
줄을 찍는다. 등록은 POSIX 와 같이 사람이 한다.

XML 은 지금 사용자가 로그온할 때 승격 없이 띄우도록 적는다. 실행 시간 제한은 없고 배터리로 돌 때도 띄운다. 이미 떠 있으면
새것을 띄우지 않는다.

XML 이 띄우는 명령은 `pythonw -m remote_ci_monitor.worker_keeper` 이고 인자로 설정 경로를 준다. 이 지킴이가 워커를
`python -m remote_ci_monitor.cli worker --config …` 로 띄운다. 워커는 `CREATE_NO_WINDOW` 로 지킴이의 Job Object 안에서 뜬다.
숨은 콘솔이 있어야 워커가 잡에 Ctrl-Break 를 보낼 수 있다(M2b · M9).

워커가 종료 0 으로 끝나면 지킴이도 끝나고 워커는 내려간 채로 있다. 0 이 아니면 10 초 뒤 다시 띄운다. 60 초를 못 채운 실패가
이어지면 기다림을 두 배씩 늘리고 300 초에서 멈춘다. 버전이 다른 워커가 10 초마다 실패를 되풀이하지 않게 하려는 것이다(F7).

로그는 `~/.local/share/rcm-worker/worker.log` 에 쓴다. 10 MB 가 되면 새 파일로 넘기고 옛 파일은 하나만 둔다.

멈추기는 `schtasks /End` 다. 이것은 강제 종료로 다룬다. 도는 일반 잡은 `lost` 가 되고 표식 잡은 그룹 홀드가 된다. 로그오프도
같게 다루고 문서에 그렇게 적는다. `schtasks /End` 가 끝내는 범위와 로그오프 때의 동작은 아직 재지 않았다(§3.3). 공손한 멈춤이
필요하면 터미널에서 띄운 워커에 Ctrl-C 나 Ctrl-Break 를 친다.

`account_home` 은 `USERPROFILE` 이고 서비스 훑기는 그 홈만 본다.

doctor 는 OS 이름을 `windows` 로 넘긴다. 설정 키는 더하지 않는다. `[[tools]]` 의 `install` 에서 `any` 만 쓰고 없으면 안내를
비운다. macOS 와 Linux 전용 명령은 나오지 않는다.

`doctor.py` 에는 darwin 이 아니면 리눅스로 보는 곳이 더 있다(`:78-85, 157, 356, 396, 2140`). PR6 은 이 가지를 모두 보고 Windows
에서 launchd · systemd · 리눅스 명령이 나오지 않게 한다. 도구와 git 을 재는 프로브(`:292, 318`)는 시한을 넘기면 §4.2 의 도우미로
트리를 끝낸다.

### 4.9 클라이언트 출력과 시각 (결정 465 · 466)

Windows 에서 stdout 이나 stderr 가 TTY 가 아니면 UTF-8 과 `errors="replace"` 로 쓴다. TTY 면 인코딩은 그대로 두고
`errors="replace"` 만 준다. `--json` 은 늘 UTF-8 이다.

시간대 이름을 못 찾으면 이 컴퓨터의 로컬 시각으로 찍고 이름도 로컬이라고 쓴다. 사용자가 `tzdata` 를 깔았으면
그 이름대로 찍는다. `--at` 은 지금처럼 친 글자가 서버로 가고 서버가 푼다. wire 는 바꾸지 않는다.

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

버전 따라가기는 질문 3 의 기본값이면 지금의 `not supported on this platform` 안내를 한 번 낸다. 서버가 버전 때문에 등록을
거절하면 워커는 종료 2 로 끝난다.

## 5. 작업 분할과 병렬

PR2 부터 PR6 까지의 `src/` 파일은 서로 겹치지 않는다. 폴더를 적지 않은 파이썬 파일은 `src/remote_ci_monitor/` 아래에 있다.

물결은 함께 시작할 수 있는 PR 의 묶음이다. 표의 레인은 PR 이 머지되기 전에 거치는 검사 단계의 묶음이다. full 은 실기(실제
서버와 워커를 띄워 보는 확인)와 엣지 감사까지 거치고 short 는 둘을 거치지 않는다. 레인은 추천이고 질문 5 의 답으로 정한다.

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 같이 도는 것 | owns | shared · 머지 순서 | 레인 추천 |
|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m5y-native-windows-worker-workplan` | 이 명세 + PLAN E1 ~ E4 | — | 0 | — | `docs/m5y-workplan.md` · `PLAN.md` | — | — |
| PR1 | `feat/windows-process-tree-primitives` | 새 모듈 넷(§4.1). 부르는 곳 없음 | PR0 머지 | 1 | — | `core/winrules.py` · `winapi.py` · `winproc.py` · `winfiles.py` · `tests/test_win_rules.py` · `tests/test_win_primitives.py` | `scripts/mutcheck.py` 더하기만 | short — 부르는 코드가 없어 사용자도 wire 도 닿지 않는다. 동시성 · 보안 조건은 부르는 PR(모두 full)이 다시 본다 |
| PR2 | `feat/windows-job-process-tree` | 잡 트리 · 환경 · 도구 · 세션 · 고아 · 종료 코드 · 경로 지우기(§4.2 ~ §4.4) | PR1 머지 | 2 | PR3 PR4 PR5 PR6 | `runner.py` · `remote_worker.py` · `core/jobenv.py` · `core/outcome.py` · `tests/test_win_jobs.py` · `tests/test_win_sessions.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — 동시성 · 재시작 · 신호 |
| PR3 | `feat/windows-private-state-files` | 비밀 파일 · 상태 파일(§4.6) | PR1 머지 | 2 | PR2 PR4 PR5 PR6 | `config.py` · `submissions.py` · `pair_state.py` · `tests/test_win_secret_files.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — 보안: 토큰 파일 |
| PR4 | `feat/windows-fail-closed-workspace` | 풀기 · 수집 · 스냅샷 · git(§4.5) | PR1 머지 | 2 | PR2 PR3 PR5 PR6 | `materialize.py` · `collect.py` · `gitops.py` · `client.py` · `apply.py` · `core/snapshot.py` · `tests/test_win_workspace.py` · `tests/test_win_snapshot.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — 보안: tar · 경로 |
| PR5 | `feat/windows-host-sampling` | 호스트 사실 · 표본 · 프로브(§4.7) | PR1 머지 | 2 | PR2 PR3 PR4 PR6 | `hostsample.py` · `core/hostparse.py` · `tests/test_win_host.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — wire: 호스트 키에 새 값(`os`, null load) |
| PR6 | `feat/windows-worker-autostart` | setup · 지킴이 · doctor(§4.8) | PR1 머지 | 2 | PR2 PR3 PR4 PR5 | `setup.py` · `core/setup.py` · `doctor.py` · `core/doctor.py` · `worker_keeper.py` · `tests/test_win_autostart.py` · `tests/test_win_doctor.py` | `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만, 순서 없음 | full — 재시작 규칙, 비밀이 든 설정 쓰기 |
| PR7 | `feat/windows-native-run-enable` | 관문을 명령별로 · SIGBREAK · 출력 · 시간대 · 문서 · 실기 전부(§4.9 · §4.10 · §1.1) | PR2 ~ PR6 **모두** 머지 | 3 | — | `cli.py` · `worker_launch.py` · `core/render_text.py` · `pyproject.toml` · `README.md` · `README.ko.md` · `docs/usage.md` · `docs/usage.ko.md` · `docs/commands.md` · `docs/commands.ko.md` · `docs/configuration.md` · `docs/operating.md` · `docs/acceptance/plan-conformance-checklist.md` · `PLAN.md` · `scripts/acceptance/m5y_live.py` · `tests/test_win_commands.py` · `tests/test_win_output.py` · §1.1 의 시험 파일 | `CHANGELOG.md` · `scripts/mutcheck.py` | full — 사용자에게 처음 보이는 PR. 보안 · 재시작 · 실기 |

머지 순서는 PR0, PR1, 그다음 PR2 · PR3 · PR4 · PR5 · PR6, 마지막이 PR7 이다. 가운데 다섯은 순서를 가리지 않는다.

물결 2 에서 겹치는 파일은 `CHANGELOG.md` 와 `scripts/mutcheck.py` 뿐이다. 뒤에 머지하는 쪽이 `dev` 를 먼저 받고 `rcm/ci` 를
다시 돌린다.

PR 하나만 머지돼도 되는 까닭은 이렇다. PR1 부터 PR6 까지 Windows 에서 `rcm` 은 한 줄을 찍고 종료 2 로 끝난다. macOS 와
Linux 에서는 Windows 가지에 들어가지 않는다. 모든 OS 에서 바뀌는 것은 둘이다. 하나는 종료 코드 요약의 범위이고 POSIX 는 그
값을 낼 수 없다. 다른 하나는 공개 오류 문구의 경로 지우기다(F15). 드라이브 경로와 UNC 경로는 모든 OS 에서 지운다.

레인이 full 인 PR2 ~ PR6 의 실기에서는 macOS 시험 서버로 비회귀만 본다. Windows 에서는 아직 `rcm` 을 띄울 수 없기 때문이다.
Windows 실기 행은 모두 PR7 에 있다.

질문 1 의 답이 b 면 PR6 을 다시 계획하고 c 면 PR6 이 작아진다. 질문 3 의 답이 b 면 PR8 을 새로 계획한다. 질문 2 의 답이 b 나 c 면 PR2 의 §4.2 를 고친 뒤에 시작한다.

PR 마다 새 브랜치와 새 워크트리를 만들고 그 안에 자기 `.venv` 를 둔다. 머지한 뒤에 지운다(말 4).

함께 진행하는 형제 작업이 둘 있다. 하나는 PR #344(`scripts/ci/linux_checks.sh` · `CONTRIBUTING.md` · `CHANGELOG.md`)다.
다른 하나는 브랜치 `feat/wsl-worker-start-from-windows`(`.gitattributes` · `examples/windows/` · 문서)다. `CHANGELOG.md` 와
문서의 Windows 절이 겹칠 수 있다. PR7 은 그 둘이 머지된 뒤의 `dev` 에서 문서를 쓴다.

`PLAN.md` 에서 고칠 곳은 아래 표와 같다.

| # | 자리 | 고침 | PR |
|---|---|---|---|
| E1 | `PLAN.md:1` | 버전 줄을 v2.18 로 | PR0 |
| E2 | `PLAN.md:18` 뒤(v2.17 문단 다음) | v2.18 문단: M5y 명세, 결정 447 ~ 473, DB v27 그대로 | PR0 |
| E3 | M5x 마일스톤 줄(`PLAN.md:644`) 뒤 | M5y 마일스톤 줄 | PR0 |
| E4 | 결정 번호 문단(`PLAN.md:768`) | 447 ~ 473 은 `docs/m5y-workplan.md` §11 | PR0 |
| E5 | `PLAN.md:36` 이식성 | 코디네이터는 macOS · Linux, 워커와 클라이언트는 Windows 도. PR7 전까지는 지금 문장이 사실이다 | PR7 |
| E6 | 「패키지·모듈 구조」(`PLAN.md:543`) | 새 모듈 다섯 | PR7 |

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 1판 · `tools/scenario_trace.py docs/m5y-workplan.md` | PR0 | — | [ ] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 | PR0 | 0 | [ ] |
| 2 | 결정 페이지: 질문 1 ~ 6(레인 포함) · 답을 §11 에 | — | 1 | [ ] |
| 3 | PLAN E1 ~ E4 · 마지막 라운드 · PR0 머지 | PR0 | 2 | [ ] |
| 4 | 새 모듈 넷 + 순수 · 가짜 api 시험 + Windows 전용 시험 | PR1 | 3 | [ ] |
| 5 | 잡 트리 · 멈춤 · 남은 멤버 · 표식 잡 · 종료 코드 | PR2 | 4 | [ ] |
| 6 | 환경 · 도구 · 경로 지우기 · 세션 잠금 · 고아 판정 | PR2 | 4 | [ ] |
| 7 | 비밀 파일 쓰기 · 검사 · 상태 파일 · 취소 토큰 잠금 | PR3 | 4 | [ ] |
| 8 | 이름 검사 · 심링크 · 수집 · 받는 쪽 · 스냅샷 · git | PR4 | 4 | [ ] |
| 9 | 사실 · 표본 · 프로브 | PR5 | 4 | [ ] |
| 10 | setup · 지킴이 · XML · doctor + 작업 스케줄러 실측(§3.3) | PR6 | 4 | [ ] |
| 11 | 명령별 관문 · SIGBREAK · 출력 · 시간대 · `shelf get` 이름 검사 | PR7 | 5 ~ 10 | [ ] |
| 12 | 문서(영 · 한) · PLAN E5 · E6 · classifier · 잠금 시험 고침(§1.1) | PR7 | 11 | [ ] |
| 13 | `scripts/acceptance/m5y_live.py` 와 Windows 실기 행 전부(§7.4) | PR7 | 11 | [ ] |
| 14 | PR 마다: Windows 에서 돌린 전용 시험 출력(§7.3)을 PR 본문에 | PR1 ~ PR7 | — | [ ] |
| 15 | PR 마다: 변이(§7.2)가 들어갔고 빨개진다 | PR1 ~ PR7 | — | [ ] |
| 16 | PR 마다: 기존 시험의 단언이 약해지지 않았다(§1.1 의 시험만 고친다) | PR2 ~ PR7 | — | [ ] |
| 17 | 릴리스(버전은 메인 세션) · dev→main 개인정보 점검(§8) | 릴리스 | 11 ~ 13 | [ ] |
| 18 | 서버를 새 판으로 올린 뒤 오너의 Windows 컴퓨터에 설치 · 짝짓기 · 자동 시작 등록(오너) | — | 17 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 scenario-author 가 쓴 NW1 ~ NW30 에서 만들었다. scenario-author 는 설계를 정하기 전에 시나리오 표를 따로 쓰는
에이전트다. 한 행에 결과가 여럿이면 나눴다. 뺀 것과 고친 것은 §12 에 있다.

「어디서」 칸의 뜻은 이렇다.

- `단위`: `rcm/ci`(macOS)가 돌린다. Windows 가지는 가짜 api 로 탄다.
- `단위(win)`: 진짜 Windows API 를 쓴다. Windows 에서만 돌고 `rcm/ci` 는 건너뛴다.
- `(live)`: PR7 이 Windows 에서 시험 서버에 붙여 돌린다(§7.4).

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
| NW27 | 서버가 다른 버전이라 Windows 워커의 등록을 거절한다 | 종료 2 이고 내려받은 클라이언트 폴더가 안 생긴다 | 단위 `tests/test_win_commands.py` | PR7 |
| NW28 | 이 빌드의 Windows 클라이언트가 v0.15.1 서버에 잡을 내고 기다린다 | `rcm run` 이 잡의 결과로 끝난다(종료 0) | 실기 (live) | PR7 |
| NW29 | macOS 에서 워커가 잡 하나를 돌린다 | Windows 가지가 한 번도 안 불린다(`winapi` 의 DLL 열기 0 회) | 단위 `tests/test_win_jobs.py` | PR2 |
| NW30 | Windows 에서 §4.10 의 거절 목록을 하나씩 | stderr 한 줄 · 종료 2 이고 대상 `data_dir` 에 생긴 파일이 0 | 단위 `tests/test_win_commands.py` | PR7 |
| NW31 | 트리를 만들 때 잡 배정이 실패한다 | 멈춘 프로세스가 끝나고 재개 호출이 0 회 | 단위 `tests/test_win_primitives.py` | PR1 |
| NW32 | 트리를 쥔 프로세스가 강제로 끝난다 | 떼어 낸 손자까지 5 초 안에 0 | 단위(win) `tests/test_win_primitives.py` | PR1 |
| NW33 | macOS · Linux 에서 새 모듈을 import 한다 | 예외가 없고 Windows DLL 을 안 연다 | 단위 `tests/test_win_primitives.py` | PR1 |
| NW34 | 고아 판정: 산 프로세스의 생성 시각을 못 읽는다(접근 거부) | 모름이고, 2 초 이상 5 초 미만에 돌아온다 | 단위 `tests/test_win_sessions.py` | PR2 |
| NW35 | 잡이 시한을 넘긴다 | `timed_out` 이고 `grace_seconds` + 5 초 안에 트리가 0 | 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW36 | 명령이 0xC0000005 로 죽는다 | 종료 코드 3221225477 이고 요약에 그 수가 있다(`exit ?` 아님) | 단위 `tests/test_win_jobs.py` | PR2 |
| NW37 | 콘솔 전체의 Ctrl-Break 로 잡이 먼저 0xC000013A 로 끝나고 워커가 1 초 안에 멈춤을 안다 | `lost`(`failed` 아님) | 단위 `tests/test_win_jobs.py` | PR2 |
| NW38 | 아무도 멈추지 않았는데 명령이 0xC000013A 로 끝난다 | `failed` 이고 1 초 이상 3 초 미만에 정해진다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW39 | 기본 `env_passthrough` 로 `python` 잡이 소켓을 연다 | 성공(종료 0) | 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW40 | 요구한 도구가 워크스페이스(현재 폴더)에만 있고 PATH 에는 없다 | 못 찾음으로 판정하고 그 파일을 안 띄운다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW41 | PATH 에 있는 `.cmd` 를 이름만으로 쓴다 | 검사가 찾은 그 절대 경로가 뜬다 | 단위 · 단위(win) `tests/test_win_jobs.py` | PR2 |
| NW42 | 오류 문구에 역슬래시 드라이브 경로 · UNC 경로가 있다 | 공개 문구에 그 경로가 없다 | 단위 `tests/test_win_jobs.py` | PR2 |
| NW43 | 비밀 파일에 Users 읽기 허용을 더한 뒤 읽는다 | 거절하고, 안내한 `icacls` 줄을 돌리면 다음 읽기가 된다 | 단위(win) `tests/test_win_secret_files.py` | PR3 |
| NW44 | 비밀 파일의 DACL 을 못 읽는다 | 거절(통과 아님) | 단위 `tests/test_win_secret_files.py` | PR3 |
| NW45 | 두 프로세스가 취소 토큰 파일에 동시에 적는다 | 두 항목이 다 남는다 | 단위(win) `tests/test_win_secret_files.py` | PR3 |
| NW46 | 짝짓기 상태 파일을 쓴다 | 파일에 `\r` 이 없고 다시 읽은 값이 같다 | 단위(win) `tests/test_win_secret_files.py` | PR3 |
| NW47 | 심링크를 만들 권한이 없는 워커가 링크 든 스냅샷을 받는다 | `snapshot_rejected`(복사본으로 돌리지 않는다) | 단위 `tests/test_win_workspace.py` | PR4 |
| NW48 | 풀면 260 자 이상인 경로가 있고 긴 경로가 꺼져 있다 | `snapshot_rejected` 이고 생긴 파일이 0 | 단위 `tests/test_win_workspace.py` | PR4 |
| NW49 | 산출물 폴더 안에 밖을 가리키는 정션이 있다 | 그 아래 파일이 묶음에 없다 | 단위(win) `tests/test_win_workspace.py` | PR4 |
| NW50 | Windows 클라이언트가 적용할 산출물 묶음에 `C:evil.txt` 가 있다 | 쓴 파일이 0 이고 실패로 끝난다 | 단위 `tests/test_win_snapshot.py` | PR4 |
| NW51 | Windows 클라이언트가 git 에 100755 로 든 스크립트를 보낸다 | 목록의 모드가 100755 | 단위 `tests/test_win_snapshot.py` | PR4 |
| NW52 | git 이 아닌 폴더를 Windows 클라이언트가 두 번 보낸다 | 경로가 `/` 이고 두 `tree_hash` 가 같다 | 단위 `tests/test_win_snapshot.py` | PR4 |
| NW53 | Windows 의 호스트 사실 | 예외가 없고 `os` 가 `windows` | 단위 · 단위(win) `tests/test_win_host.py` | PR5 |
| NW54 | 호스트 id 를 두 번 읽는다 | 서버에 가는 값이 같고 그 안에 `MachineGuid` 원문이 없다 | 단위 `tests/test_win_host.py` | PR5 |
| NW55 | 프로브가 자식을 남기고 시한을 넘긴다 | 시한 + 5 초 안에 자식까지 없다 | 단위(win) `tests/test_win_host.py` | PR5 |
| NW56 | 지킴이: 워커가 종료 0 으로 끝난다 | 지킴이도 끝나고 워커를 다시 안 띄운다 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW57 | 지킴이: 60 초를 못 채운 실패가 이어진다 | 기다림이 10 · 20 · 40 초로 늘고 300 초를 안 넘는다 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW58 | Windows 의 `rcm setup --role worker` | 로그온 때 · 승격 없음인 XML 과 등록 · 지우기 줄이 나오고 `schtasks` 를 부르지 않는다 | 단위 `tests/test_win_autostart.py` | PR6 |
| NW59 | Windows 의 doctor 가 빠진 도구를 안내한다(`darwin` · `linux` 안내만 있음) | 안내가 비어 있고 `darwin` · `linux` 의 설치 명령이 안 나온다 | 단위 `tests/test_win_doctor.py` | PR6 |
| NW60 | 표식 잡의 워커를 강제로 끝낸 뒤 같은 그룹의 다음 잡 | 홀드를 풀기 전에는 `queued`, `rcm release-hold` 뒤 시작 | 실기 (live) | PR7 |
| NW61 | 서버가 꺼진 동안 잡이 끝나고 서버를 켠다 | `rcm logs N` 의 sha256 이 잡이 쓴 것과 같고 끝이 한 번만 기록된다 | 실기 (live) | PR7 |
| NW62 | 50 MB 와 UTF-8 이 아닌 바이트를 찍는 잡 | 잡이 `succeeded` 이고 로그의 마지막 줄까지 순서대로 있다 | 실기 (live) | PR7 |
| NW63 | 시험용 이름으로 등록한 작업이 띄운 워커를 강제로 끝낸다 | 10 초 이상 30 초 안에 `rcm machines` 에 레인이 다시 보인다 | 실기 (live) | PR7 |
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
| NW74 | 워커의 git 호출이 시한을 넘긴다(git 이 손자를 띄움) | 시한 오류가 나고 5 초 안에 트리가 0 | 단위(win) `tests/test_win_workspace.py` | PR4 |
| NW75 | Windows 클라이언트가 보낼 폴더 안에 밖을 가리키는 정션이 있다(git 이 아닌 폴더) | 그 아래 파일이 목록에 없고 건너뛴 이름을 한 줄로 알린다 | 단위 · 단위(win) `tests/test_win_snapshot.py` | PR4 |
| NW76 | 짝짓기 없는 `rcm setup --role worker` 가 쓴 `worker.toml`(`setup._write` 가 `cli.write_private` 를 부른다) | 나 · SYSTEM · Administrators 말고는 허용 항목이 없고 상속이 끊겨 있다 | 단위(win) `tests/test_win_commands.py` | PR7 |

드물고 되돌릴 수 있는 극단 사례는 표에서 뺐다. 번호는 `.claude/skills/_shared/edge-scope.md` 의 조건 번호다. ① 은 서로 무관한
두 조건이 한꺼번에 맞아야 하는 경우이고 ② 는 사람도 rcm 도 만들지 않는 타이밍이다. 이력은 `CHANGELOG.md`,
`docs/acceptance/reports/`, `PLAN.md` 에서 찾았다.

- 2 초 몫 안에 죽은 잡의 pid 가 남의 프로세스로 재사용됨 · ② · 이력 0 건
- 8.3 짧은 이름이 다른 파일의 이름과 같음 · ① · 짧은 이름 이야기는 0 건(글자가 맞은 2 건은 절 번호와 초 값)
- 백신이 쓰는 중인 도구를 가둠 · ① · `antivirus` 0 건(`quarantine` 은 모두 macOS 의 파일 속성 이야기)
- macOS 의 NFD 한글 이름을 NFC 로 찾는 스크립트 · ① · `NFD` 0 건
- 데이터 폴더가 네트워크 공유 · ① · `network share` 0 건

P5 엣지 감사의 Live lane 표시는 단 행이 없다. `edge-scope.md` 의 수단 표가 POSIX 신호(`tools/live_proc.py`)를 쓰므로 Windows
행은 조건 3 을 채우지 못한다. 실기 행은 PR7 의 P4(실기 단계)에서 §7.4 의 방법으로 돌린다.

### 7.2 더할 변이 (`scripts/mutcheck.py`)

변이는 macOS 에서 빨개져야 한다. 그래서 모두 가짜 api 를 쓰는 `단위` 시험이 잡는다. 변이 이름이 레포에 없다는 것은 확인했다.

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

### 7.3 Windows 전용 시험을 돌리는 법, `rcm/ci` 가 증명하지 못하는 것

`단위(win)` 시험은 `skipif(sys.platform != "win32")` 를 단다. PR 을 내는 쪽이 PR head 에서 Windows 의 pytest 로
`tests/test_win_*.py` 를 돌린다. PR 본문에는 통과와 건너뜀 수, Python 과 Windows 버전, head sha 를 싣는다. 어느 기기에서
돌릴지는 질문 4 다.

`cli` 를 import 하는 시험은 PR7 전까지 Windows 에서 관문 때문에 돌 수 없다. PR1 부터 PR6 까지의 `단위(win)` 시험은 `cli` 를
import 하지 않는다. `tests/conftest.py` 는 `follow` 와 `hostsample` 만 import 하고 둘 다 Windows 에서 import 된다.

전체 시험을 Windows 에서 초록으로 만드는 일은 범위 밖이다.

`rcm/ci` 가 초록이어도 증명되지 않는 것은 다음과 같다.

- ctypes 호출의 인자 꼴
- Job Object, Ctrl-Break, DACL, 잠금, 파일 바꾸기의 진짜 동작
- 작업 스케줄러
- 콘솔 인코딩
- Windows 의 git

이것을 증명하는 것은 PR 본문의 `단위(win)` 출력과 실기뿐이다. 나중에 깨져도 `rcm/ci` 는 빨개지지 않는다.

새 macOS 시험이 더하는 시간은 `—` 다. PR 마다 `pytest --durations` 로 잰다.

### 7.4 Windows 실기

시험 서버는 운영이 아닌 macOS 나 Linux(또는 WSL2) 위에 둔다. 설정, 포트(8787 아님), `data_dir` 은 그 서버 것을 따로 쓰고 토큰도
그 서버 것을 쓴다.

수단은 PR7 이 만드는 `scripts/acceptance/m5y_live.py` 다. 이 스크립트는 워커와 클라이언트를 스스로 띄우고 그 핸들만 끝낸다.
끝내는 방법은 강제 종료, Ctrl-Break, Ctrl-C 다. 프로세스를 이름으로 찾아 끝내지 않는다. 서버 주소의 포트가 8787 이면
거절한다.

자동 시작(NW63)은 시험용 이름으로 등록하고 끝에 지운다.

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

dev 에서 main 으로 가는 PR 을 내기 전의 점검은 메인 세션의 절차대로 한다.

## 9. 위험

| # | 위험 | 막는 것 |
|---|---|---|
| R1 | 끝나지 않은 트리를 끝났다고 읽어 되돌릴 수 없는 일이 두 번 돈다 | 활성 수 0 만 확인됨(결정 450), 못 읽으면 모름. NW7 · NW8 · NW60 |
| R2 | 고아 판정이 남의 프로세스를 끝낸다 | Windows 판정은 아무것도 보내지 않는다(결정 454). NW1 · NW34 |
| R3 | `rcm/ci` 가 Windows 를 안 봐서 나중에 말없이 깨진다 | 가짜 api 단위 시험과 변이가 규칙은 지킨다. 진짜 API 는 못 지킨다. 남는 위험이고 질문 4 의 b 가 줄인다 |
| R4 | macOS · Linux 동작이 바뀐다 | POSIX 줄을 안 옮긴다(§4.1). 기존 시험 단언 그대로(§6 16). NW29 |
| R5 | 서버를 올리면 Windows 워커가 손으로 올릴 때까지 잡을 받지 않는다(F7) | 문서에 올리는 순서와 줄. 그동안 지킴이가 최대 300 초 간격으로 다시 띄워 본다. 근본은 질문 3 |
| R6 | 로그오프 · `schtasks /End` · 콘솔 닫기가 도는 잡을 끝낸다 | 설계한 결과는 `lost`(종료 3)이고 표식 잡은 홀드다. 로그오프와 `schtasks /End` 는 아직 재지 않았다(§3.3). 잰 대로 문서에 적는다. 질문 1 · 2 |
| R7 | 빌드 데몬이 잡마다 꺼져 다음 잡이 느려진다 | 질문 2 에 결과로 적는다. 느려지는 양은 `—`(§3.3) |
| R8 | 그 PC 의 관리자가 비밀 파일을 읽는다 | 허용한다(POSIX 의 root 와 같다). 문서 |
| R9 | 산출물 수집에서 검사와 열기 사이에 정션으로 바꿔치기 | 연 뒤 최종 경로를 다시 본다(§4.5). 명령은 어차피 워커와 같은 사용자로 돈다 |
| R10 | 백신이 새 파일을 잡아 바꾸기 · 지우기가 늦다 | 2 초까지 다시 한다. 넘으면 지금의 실패 길. 백신이 켜진 기기의 값은 `—` |
| R11 | 물결 2 의 다섯 PR 이 `scripts/mutcheck.py` · `CHANGELOG.md` 에서 부딪힌다 | 더하기만 한다. 뒤에 머지하는 쪽이 dev 를 먼저 받는다 |
| R12 | WSL 형제 작업과 문서가 어긋난다 | PR7 이 그 머지 뒤의 dev 에서 쓴다. NW67 |

## 10. 요청자 문서에 돌려줄 것

없다. 요청자는 오너이고 돌려줄 다른 레포 문서가 없다.

## 11. 결정 표

「오너 확인」 열의 ⛔ 는 오너가 정해야 하는 항목이고 아직 답이 없다. 「추천」은 이 계획의 제안이며 오너가 확인하지 않았다.
항목의 「질문 N」은 표 아래의 질문 번호다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 447 | 네이티브 Windows | 워커와 클라이언트를 지원한다. `PLAN.md:36` 과 결정 381 을 뒤집고 결정 396 의 네이티브 부분을 좁힌다. 버린 안: WSL 만 | 확정(방향, 2026-12-03 「둘 다, WSL2 먼저」) | — |
| 448 | Windows 에서 안 되는 것(질문 6) | 코디네이터 명령 전부와 Rust 워커. 아무것도 만들기 전에 한 줄 · 종료 2. 버린 안: 서버까지 이식(DB · 잠금 · 서비스가 따로 큰 일이고 요청의 「역할받아서 돌릴」 쪽이 아니다) | ⛔ | 「windows에도 맞게」를 Windows 11 x64 의 워커 · 클라이언트로 좁혔다. 「rcm ci게이트」 잡은 `sh` · `bash` 를 쓰므로 네이티브 Windows 에서 돌게 만들지 않는다. 그 잡은 WSL2 워커가 받는다 |
| 449 | 여는 순서 | PR7 전까지 지금의 거절. 넘는 환경 변수 없음. 버린 안: 실험 플래그로 먼저 열기(반쯤 된 이식이 사용자에게 닿는다) | 추천 | — |
| 450 | 잡 트리 | 이름 없는 Job Object 에 멈춘 채 넣고 재개. 사라짐 = 활성 수 0. 버린 안: `taskkill /T`(부모가 끝난 손자를 놓친다), 이름 있는 잡 | 추천 | — |
| 451 | 잡의 수명(질문 2) | 워커가 죽거나 콘솔이 닫히면 잡 트리도 끝난다. 명령이 끝나면 남은 자식도 끝낸다. 요청자가 보는 결과는 POSIX 와 같다(`lost`). 버린 안: 잡마다 도우미 프로세스를 두어 워커보다 오래 살게 | ⛔ | POSIX 와 다르다: 남은 데몬이 꺼진다 |
| 452 | 멈추는 순서 | Ctrl-Break → `grace_seconds` → 끝내기. 못 보내면 바로 끝내기. 버린 안: 바로 끝내기만 | 추천 | — |
| 453 | `irreversible` 잡(질문 2) | Windows 에서도 돌린다. 워커가 죽으면 커널이 트리를 바로 끝낸다(정리 유예 없음). 홀드 규칙은 그대로. 버린 안: Windows 는 「할 수 없음」(새 wire 이유가 필요하다) | ⛔ | — |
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
| 468 | 자동 시작(질문 1) | 작업 스케줄러, 로그온할 때, 관리자 권한 없이. 지킴이가 10 초 뒤 다시 띄우고 종료 0 은 내려둔다. 등록은 사람이. 버린 안: Windows 서비스, 시작 폴더(다시 안 띄움), 없음 | ⛔ | — |
| 469 | 같은 PC 의 WSL 워커와 네이티브 워커 | 머신 둘. 문서에 적는다. 버린 안: 하나로 합치기(두 쪽이 같은 id 를 알 길이 따로 필요하다) | 추천 | — |
| 470 | 설치 안내 | 새 설정 키 없음. Windows 는 `[[tools]]` 의 `install` 에서 `any` 만 쓴다. 버린 안: `windows` 키(요청에 없는 키이고 그 키를 거절하는 기존 시험과 부딪힌다) | 추천 | — |
| 471 | 버전 따라가기(질문 3) | M5y 에 없음. 서버를 올리면 Windows 워커는 종료 2 로 멈추고 손으로 올린다. 결정 172 유지. 버린 안: 이 마일스톤에서 구현 | ⛔ | 서버를 올릴 때마다 손이 간다 |
| 472 | Windows 시험 기기(질문 4) | 오너의 Windows PC 에서 워크트리 · 자기 데이터 폴더 · 시험 서버로. 출력은 PR 본문에 | ⛔ | — |
| 473 | 레인(질문 5) | PR1 short, PR2 ~ PR7 full(이유는 §5) | ⛔ | — |

결정 페이지에서 오너에게 물을 질문은 여섯이다. 질문마다 첫째 답(a)이 기본값이고 이 계획의 추천이다.

| 질문 | 답 | 그러면 생기는 일 |
|---|---|---|
| 1. 워커를 무엇이 켜 두나(468) | a. 로그온할 때 자동 | 로그인해야 돈다. 로그오프하면 도는 잡이 「모름」(종료 3)으로 끝나도록 설계한다(아직 재지 않았다, §3.3). 관리자 권한이 필요 없다 |
| 1 | b. 로그인 없이 부팅 때 | 아무도 로그인하지 않아도 돈다. 등록에 관리자 권한이 필요하고, 화면이 필요한 시험은 못 돌 수 있다. PR6 을 다시 계획한다 |
| 1 | c. 없음 | 터미널에서 `rcm worker` 를 켜 둔 동안만 돈다. PR6 이 작아진다 |
| 2. 워커가 죽으면 도는 잡은(451 · 453) | a. 잡도 바로 끝난다 | 남는 프로세스가 없다. 배포 같은 잡도 Windows 에서 돌고, 끊기면 다음 배포를 막아 둔다. 빌드 데몬은 잡마다 꺼진다 |
| 2 | b. 잡이 워커보다 오래 산다 | 도우미 프로세스가 하나 더 필요하다. 요청자가 받는 결과는 그래도 「모름」이다. PR2 가 커진다 |
| 2 | c. a 와 같되 되돌릴 수 없는 잡은 Windows 에 안 보낸다 | 배포는 macOS · Linux 에서만. 서버와의 약속에 새 이유가 하나 생긴다 |
| 3. 서버를 새 버전으로 올렸을 때(471) | a. Windows 워커는 손으로 올린다 | 서버를 올릴 때마다 Windows 에서 설치 줄 하나. 안 하면 그 PC 는 잡을 안 받는다 |
| 3 | b. 자동으로 따라온다 | PR 하나(PR8)가 늘고 새로 계획한다 |
| 4. Windows 시험은 어디서(472) | a. 오너의 Windows PC | 준비가 가장 적다. PR 마다 그 PC 에서 시험을 돌려야 한다 |
| 4 | b. GitHub 의 windows 러너를 손으로 | PC 가 없어도 전용 시험이 돈다. 자동 시작 · 콘솔 실기는 따로 PC 가 필요하다. 워크플로 파일이 는다 |
| 4 | c. rcm 이 없는 가상 머신 | 쓰는 PC 와 섞이지 않는다. 가상 머신 준비가 필요하다 |
| 5. 레인(473) | a. PR1 만 short, 나머지 full | §5 의 이유대로 |
| 5 | b. 전부 full | PR1 에도 실기 · 엣지 감사가 붙는다. 부르는 코드가 없어 돌릴 것이 적다 |
| 6. Windows 에서 어디까지(448) | a. Windows 11 의 워커와 클라이언트만 | 맥미니 역할은 계속 macOS · Linux 가 한다. `rcm-ci` 같은 셸 스크립트 검사는 WSL2 워커가 받는다 |
| 6 | b. 코디네이터까지 | DB · 잠금 · 서비스를 따로 설계해야 한다. 새 명세가 필요하다 |

## 12. 격리 반박에서 바뀐 것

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
| NW29 | 문서 검사를 NW67 로. 「기존 시험이 초록」은 §6 16 | WSL2 안의 `discover` 안내는 기존 `tests/test_windows_wsl_hints.py` 가 본다 |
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
