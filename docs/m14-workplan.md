# M14 작업 명세: Windows 가 메인이 된다

> 이 문서는 M14 의 작업 명세 9판이다. 1판은 커밋하지 않은 글이다. 2판은 커밋 `eeb388f5` 이고 오너가 결정 페이지에 한 답(말 5)과 필수 항목 설치 요구(말 6)를 반영했다. 3판은 커밋 `57d93198` 이고 2판에 대한 1라운드 격리 반박(§12)을 반영했다. 4판은 커밋 `cb9246a2` 이고 3판에 대한 2라운드 격리 반박(§12)을 반영했다. 5판은 커밋 `d3e28c35` 이고 4판에 대한 3라운드 격리 반박(§12)과 오너가 결정 페이지의 두 질문에 한 답(말 7)을 반영했다. 6판은 커밋 `bd1d78c8` 이고 5판에 대한 4라운드 격리 반박(§12)을 반영했다. 7판은 커밋 `61ad603e` 이고 6판에 대한 5라운드 격리 반박(§12)과 오너의 답(말 8)을 반영했다. 8판은 커밋 `3b5f32a9` 이고 7판에 대한 6라운드 격리 반박(§12)을 반영했다. 9판은 8판에 대한 7라운드(마무리) 격리 반박의 MED · LOW 를 반영했다. 7라운드는 HIGH 가 0 이었다. 코드 핀은 `c82a360a` 다. 이 커밋은 통합 브랜치 `feat/windows-native-worker-together` 에 있다. 그 브랜치는 M5y 통합 브랜치에 origin/dev 의 `8d0857d9` 를 합친 것이다. `8d0857d9` 는 rcm 1.0.0 이다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. 경로 `src/` 는 `src/remote_ci_monitor/` 를 줄여 쓴 것이다.
>
> 결정 번호는 710 부터 747 까지 쓴다. 724 는 731 로 바뀌어 비어 있다. 시나리오 접두어는 `WM` 이다. `tools/scenario_trace.py --prefix-usage WM` 은 이 접두어를 쓰는 시험이 0건이라고 답했다.
>
> 출처는 2026-12-15 에 오너가 한 말이다. 글자 그대로 옮긴다. 본문에서는 「말 1」부터 「말 8」까지로 부른다.
>
> 1. 「이 윈도우까지 작업해서 맥과 윈도우 연결도 원활하게 되는게 목표거든」
> 2. 「윈도우가 메인이 될 수 없다 라는 제한은 없는데?」
> 3. 세 선택지는 1 워커와 클라이언트만, 2 서브가 메인이 될 수 있게, 3 어디서든 첫 컴퓨터가 메인이 되어 맥과 동등하게 하는 것이었다. 이 선택지에 대한 답이다. 「당연히 3 번이 가장 맞고, 브랜치 합치기부터 하는게 맞고 맥미니 1.0.0 은 업그레이드가 안 됐어? 확인이 안 돼? 윈도우 버전 업데이트하면 1.1.0 을 생각하고있어」
> 4. 「개발을 어떻게할지 명확한 개발계획서 상세계획서 세우고, 그걸 바탕으로 네가 테스트케이스 베스트케이스 엣지케이스 만든다음에, 개발은 소넷 하이로 병렬로 개발하도록 해 그리고 테스트는 격리에이전트 소넷으로 테스트하고 이해했어? 명확한 지시사항이 있으면 소넷으로도 충분해」
> 5. 결정 페이지의 답(2026-12-15, 메모 없음):
>    - Q1 = b 「이번에 Windows용 rcmw도 짓기」
>    - Q2 = a 「설치기가 sshd 설치」
>    - Q3 = a 「개인으로 바꿀지 한 번 묻기」
>    - Q4 = a 「통합 브랜치에 모아 한 PR」
>    - Q5 = b 「모두 short — 빠르지만 실기·엣지 감사를 PR마다 하지 않는다. 마지막 실기에서 한꺼번에 본다.」
>    - Q6 = b 「Windows 관례대로 %LOCALAPPDATA% — %LOCALAPPDATA%\rcm 으로 옮긴다. 기존 Windows 워커를 옮기는 단계가 늘고 문서가 OS별로 갈린다.」
> 6. 「rustup 설치도 진행해 만약 윈도우에 처음설치할때 필수항목들 없으면（러스트같은거） 설치할 수 있도록 해」
> 7. 결정 페이지의 두 질문에 한 답(2026-12-15). 두 질문은 2라운드 뒤에 물었다.
>    - Q7 = c 「설치 때 승격 파일에 한 번 — 설치기가 승격 단계에서 키를 administrators_authorized_keys에 한 번 넣습니다. 키 갱신과 제거는 다음 승격 실행 때 되므로 만료와 떠나기 정리가 늦습니다.」(결정 739)
>    - Q8 = a 「이 PC에 설치해 재기 (Recommended) — 물결 4 앞에서 제가 UAC 창을 띄우면 오너가 승인합니다. 키 전용 설정, Include, expiry-time 을 sshd -T 로 재고 결과를 §13에 적습니다.」(sshd 측정)
> 8. 결정 747 에 한 답(2026-12-15, 5라운드 뒤): Q9 = 「30일 (Recommended) — 한 달에 한 번 설치기를 다시 실행(UAC 한 번)하면 됩니다. 7일 전부터 doctor와 웹이 알려 줍니다. 떠난 뒤 남는 기간이 최대 30일입니다.」
>
> Q1 · Q5 · Q6 의 답은 계획의 기본값과 다르다. 그래서 경로(4.9), Rust 워커(4.10), 필수 항목 설치(4.11)를 더하고 §5 를 다시 썼다. §6 과 §11 의 표도 새 §5 에 맞게 바꿨다. 4.11 은 말 6 을 따른다. 말 7 의 Q7 답은 4판이 추천한 a 와 달라서 4.4 와 결정 739 를 고쳤다. Q8 답은 §6 의 18 에 반영했다.
>
> 이 말이 근거로 삼는 1.0.0 요구는 2026-12-03 에 오너가 한 것이다. 이 명세가 쓰는 다섯을 글자 그대로 옮긴다. 요구 1 · 5 · 11 은 `docs/m8-workplan.md` 에서, 요구 2 는 `docs/m13-workplan.md:8` 에서 옮겼다. 요구 7 의 글은 `docs/m10-workplan.md:13` 과 같다.
>
> - 요구 1: 「이 rcm 프로젝트를 맥 리눅스 윈도우 범용으로 만들어서 전부 다 다운로드받아서 실행하면 될 수 있도록 한다」
> - 요구 2: 「나중에 서브워커들이 붙어도 서브워커가 메인워커로 변경할 수 있도록 한다」
> - 요구 5: 「메인워커와 서버워커는 플러그앤플레이처럼 같은망 컴퓨터가 rcm 에 연결하면, 메인워커를 찾거나 메인워커에서 서브워커를 찾을 수 있도록 한다 (메인워커에서는 새로고침 같은걸로 검색할 수 있도록 하고, 서브워커에서는 메인워커를 찾는건 보통 rcm 처음 설치할때이므로 그때 자동으로 검색하는 시스템을 만들도록 한다. 마치 아이폰이나 맥에서 처음 설정할때 와이파이 찾듯이 구성하면 될듯)」
> - 요구 7: 「ssh 연결도 메인워커에 연결하는순간 연결이 되어서 중요한 정보들은 주고받을 수 있도록 한다」
> - 요구 11: 「메인워커의 버전이 올라가면 서브워커들은 그에 맞게 따라서 올라가게된다」
>
> 그 밖에 요구 10 을 4.11 이 쓴다. 글은 F52 에 있다.

## 0. 한 줄

Windows 11 컴퓨터가 macOS 컴퓨터와 같은 자리에 선다. 같은 망에서 첫 번째로 켜진 컴퓨터는 묻지 않고 메인이 된다. 다만 Windows 에서는 메인이 없다는 판정을 믿을 수 있을 때만 묻지 않는다(4.6, 결정 742). 메인이 이미 있으면 그 컴퓨터는 워커가 된다. 여기서 메인은 코디네이터, 곧 서버를 돌리는 컴퓨터다. 첫 컴퓨터가 되는 메인은 코디네이터와 워커를 함께 맡는다.

짝지은 Windows 워커는 메인을 넘겨받을 수 있고 Windows 메인은 맥에 메인을 넘길 수 있다. 1.0.0 은 떠나기, SSH 준비, 메인 되기, 한 줄 설치, 제자리 업그레이드를 macOS 와 Linux 에만 지었다. 이 계획은 그 다섯 가지를 Windows 에서도 하게 한다.

M5y 의 결정 448 은 Windows 에서 코디네이터 명령을 거절하기로 했고 M9 의 결정 585 는 Windows 가 메인이 되지 않기로 했다. 이 계획은 그 두 결정을 뒤집는다. Rust 로 짠 워커(`rcmw`)도 Windows 용으로 짓는다. 그래서 결정 448 의 Rust 워커 절반도 뒤집는다(결정 711, 오너의 답 Q1 = b).

바뀌지 않는 것은 DB v27, `/api/status` 의 schema_version 1, 워커 프로토콜 2, 종료 코드다. 릴리스는 1.1.0 이다.

## 1. 출처와 오너 결정

아래 표는 오너가 원한 것마다 어느 말과 요구에서 나왔고 이 계획의 어느 결정과 어느 PR 이 맡는지 보여 준다. PR 은 풀 리퀘스트이고 PR1, PR3 부터 PR10 까지, R1 부터 R3 까지가 이 명세의 구현 단위다(§5). 옛 PR2 는 PR1 에 합쳐서 번호만 비어 있다. R1 부터 R3 은 Windows 용 Rust 워커를 짓는다(4.10). 표의 「서브」는 요구 2 의 서브워커다. 이 계획에서는 짝지은 워커가 메인을 넘겨받는 것으로 푼다(§4.6).

| 원하는 것 | 말 | 이 계획이 정하는 것 |
|---|---|---|
| Windows 도 메인이 된다 | 말 2, 말 3 「3 번」 | 결정 710 · 720 · PR4 · PR7 · PR8 |
| 맥과 Windows 가 원활히 연결 | 말 1 | 양방향 시나리오(맥 메인 + Windows 워커, Windows 메인 + 맥 워커, 두 방향 메인 교체) — §7 (live) 행 |
| 첫 컴퓨터가 메인 | 요구 5 · 말 3 | 결정 720 · 742 · PR8 |
| 서브가 메인으로 | 요구 2 | 결정 721 · PR8 |
| 연결 즉시 SSH | 요구 7 | 결정 722 · 739 · PR6 · PR9 |
| 내려받아 실행 | 요구 1 | 결정 723 · PR9 |
| 메인 버전을 따라감 | 요구 11 | 이미 M5y PR8 이 한다. Windows 메인은 PR9 의 제자리 업그레이드로 올린다 |
| Windows 용 Rust 워커 | 말 5 Q1 = b | 결정 711 · 733 · 734 · 735 · R1 · R2 · R3 |
| 경로를 Windows 관례로 | 말 5 Q6 = b | 결정 731 · 732 · PR3 · PR9 |
| 처음 설치할 때 없는 필수 항목 설치 | 말 6 · 요구 10 | 결정 736 · 737 · 741 · 743 · PR9 |
| 1.1.0 | 말 3 | §5 마지막 줄 |
| 개발·시험 방식 | 말 4 | §5 「누가 짓고 누가 시험하나」 |

2026-12-15 에 오너는 말 3 에서 범위를 3번으로, 릴리스를 1.1.0 으로 정했다. 말 4 에서는 개발을 Sonnet high 병렬로, 시험을 격리 Sonnet 으로 정했다. 이 셋은 확정이다. 말 5 에서는 결정 페이지의 여섯 질문에 답했고 말 6 에서는 필수 항목 설치를 요구했다. 말 7 에서는 2라운드 뒤에 더한 두 질문(Q7 · Q8)에 답했다. 이 셋도 확정이다.

이 계획이 뒤집는 것은 결정 448 의 코디네이터 절반(`docs/m5y-workplan.md:1204`)과 결정 585(`docs/m9-workplan.md:1619`)다. `PLAN.md` 19, 40, 684 줄의 「코디네이터는 macOS 와 Linux 전용」 문장도 뒤집는다. 결정 448 의 Rust 워커 절반도 뒤집는다. 1판은 그 절반을 남겼으나 오너가 Q1 에서 Windows 용 `rcmw` 를 짓기로 했다(결정 711). Q6 의 경로 답은 M5y 결정 464 도 뒤집는다. 결정 464 는 설정과 데이터의 자리에 관한 결정이고 버린 안은 `%APPDATA%` 였다(`docs/m5y-workplan.md:1220`). 결정 483 의 「설정과 데이터는 464 대로」 절(`docs/m5y-workplan.md:1239`)도 같이 뒤집는다(결정 731).

**말 6 을 어떻게 읽었나.** 「필수 항목」을 두 가지로 읽는다. 하나는 rcm 이 도는 데 필요한 것이고 Python 과 Git 이다. 다른 하나는 이 컴퓨터가 빌드 머신으로 쓰일 때 필요한 개발 도구다. Rust(rustup)는 오너가 예로 든 항목이라서 메인의 프리셋과 상관없이 늘 제안한다. 기본 답은 예다. rustup 의 msvc 툴체인은 Visual Studio C++ 빌드 도구가 있어야 하므로 그 도구도 같은 목록에 든다(결정 743).

## 2. 범위

범위는 세 갈래로 나뉜다.

- rcm 은 이 명세의 PR1 과 PR3 부터 PR10 까지, R1 부터 R3 까지를 짓는다.
- 오너는 결정 페이지에 답했다(말 5). 맥미니에서 하는 실기, 곧 실제 기계에서 돌리는 시험도 오너 몫이다. 맥미니의 rcm 업그레이드와 메인 교체 시험은 오너가 허락한 때만 한다. 이 명세를 쓴 Windows 컴퓨터(이하 이 PC)에서 사용자 계정 컨트롤(UAC) 승인을 누르는 것도 오너다.
- 이 명세는 Windows 10 과 ARM64 를 다루지 않는다. 이 둘은 M5y 와 같다. 짓는 Windows 용 Rust 워커의 대상은 `x86_64-pc-windows-msvc` 하나다(결정 711). Windows 서비스 제어 관리자(SCM)에 서비스로 등록하는 일도 하지 않고 작업 스케줄러를 쓴다(결정 717).

## 3. 실측과 코드 제약(핀 c82a360a)

표의 각 줄은 번호, 사실, 출처, 설계에 미치는 것 순이다. 사실은 조사 세 갈래(코디네이터, 1.0.0 기능, 설치)와 메인 세션의 실측에서 왔다. 메인 세션은 이 명세와 시험 케이스를 쓰는 세션이다. 이 PC 에서 잰 값은 2026-12-15 에 잰 것이다. `—` 가 적힌 곳은 아직 재지 않은 값이다.

| # | 사실 | 출처 | 설계에 미치는 것 |
|---|---|---|---|
| F1 | 코디네이터 명령 관문 `_refused_on_windows` 가 `serve` · `token`(무조건), `gc --dry-run --config`, `check --config`, 서버 역할의 `doctor`/`setup`, `init server`, `init worker --service-file` 을 종료 2 로 거절. 변이 `win-server-command-not-refused` | `src/cli.py:7743-7762`, 호출 `:7812` | PR4 가 서버 명령을 연다. `init worker --service-file` 은 PR7 |
| F2 | setup 의 두 번째 관문: win32 + 서버 역할이면 `SetupUsage(winrules.not_supported(...))` | `src/setup.py:1163-1164` | PR7 |
| F3 | `first_role_proposal` 은 0대 + win32 이면 `windows_none`(role None) → `_ASK` 와 `WINDOWS_MAIN_LINE` | `src/core/setup.py:173-212`, `src/setup.py:106-109`, `:1494-1530` | PR8: win32 도 `none_seen` 이 될 수 있다. 조건을 못 채우면 `windows_unsure` 로 묻는다(4.6) |
| F4 | `become._do_check` 가 win32 이면 `target_windows` 로 거절 | `src/become.py:89`, `:570-571` | PR8 이 뺀다 |
| F5 | 1.0.0 모듈 13개가 Windows 에서 import 실패. 맨 위 `import fcntl`: `become.py:12`, `config_lock.py:19`, `leave_marker.py:14`, `worker_helper.py:19`, `install.py:12`. `cli.py:47` 이 `config_lock` 을 맨 위에서 import 해서 `cli` 도 실패 | 메인 세션 실측(Windows Python 3.12.10 에서 `pkgutil.walk_packages` import) | PR1 |
| F6 | `install.System.uid = os.getuid`(데이터클래스 기본값, import 때 평가) | `src/install.py:58`, `:1066`, `:1930` | PR1: `getattr` 로 미룬다 |
| F7 | `O_CLOEXEC` · `O_NOFOLLOW` 직접 사용(호출 때 AttributeError) | `src/become.py:426`, `:890`, `src/worker_helper.py:272` | PR1: `getattr(os, "...", 0)`(이미 `tree_cache.py:65` 의 방식) |
| F8 | flock 자리 여섯: `config_lock.py:116,163`, `leave_marker.py:153`, `worker_helper.py:276`, `become.py:430`, `install.py:1155`. 같은 뜻의 Windows 잠금 `winfiles.try_lock`/`wait_lock`/`unlock` 이 이미 있다(1바이트 `msvcrt.locking`). 여섯 자리와 별도로 `remote_worker.py:1496-1497` 에는 이미 Windows 갈래(`winfiles.try_lock`)가 있다. 같은 파일의 1503 줄은 POSIX `fcntl.flock` 이다 | `src/winfiles.py:268-325`, `src/remote_worker.py:1496-1497` | PR1 이 여섯 자리를 모두 그 잠금으로 보내고 잠금 자리를 바꾼다(4.2) |
| F9 | `become._take_lock` 은 잠근 뒤 `st_ino` 로 같은 파일인지 본다 | `src/become.py:420-445` | Windows `os.stat` 의 `st_ino` 는 파일 인덱스다. 같은 비교를 쓴다(PR1). 열린 파일은 지워지지 않아 갈림길이 드물다 |
| F10 | 소유자 검사 `st_uid == os.getuid()`. Windows `st_uid` 는 늘 0 | `src/leave_cleanup.py:147`, `:178`, `:218` | PR1 이 `winfiles.owned_by_me(path)`(소유자 SID == 현재 사용자 SID) 를 더하고 PR5 가 쓴다 |
| F11 | 떠나기 치우기는 12 이름을 `.rcm-left-<hex>/` 로 rename 하고, rename 이 실패하면 설정 잠금을 쥔 채 제자리에서 지운다 | `src/leave_cleanup.py:50-63`, `:268-300`, `:293-297` | Windows 에서 rename 실패 = 누가 핸들을 쥠. 제자리 삭제도 반쯤 실패한다. PR5: 재시도(`winfiles.rename` 2초) 뒤에도 안 되면 제자리 삭제하지 않고 표지를 남겨 다음 기동이 잇는다(716) |
| F12 | `leave._spawn` 은 `start_new_session=True`(Windows 에서 무시) | `src/leave.py:136` | PR5: `winproc.spawn` |
| F13 | 서버 신원 키: `O_NOFOLLOW`/`ELOOP`, `S_IMODE & 0o077` 검사(변이 `pair-key-mode-not-checked`), `os.fchmod`(Windows 에 없음), `os.link(tmp, final)` | `src/pairing.py:92-194`(`os.link` 는 194), `:113` | PR4: Windows 는 `winfiles.create_private` 로 만들고 `private_problem` 으로 읽기 전에 본다. 권한 비트 검사는 POSIX 에만 |
| F14 | 서버 `data_dir` 을 `mkdir(parents=True, exist_ok=True)` 로만 만든다 | `src/server.py:8706` | PR4: Windows 는 `winfiles.make_private_folder` |
| F15 | `RcmHTTPServer.allow_reuse_address` 만 씀. Windows 의 `SO_REUSEADDR` 는 두 번째 프로세스가 같은 포트에 바인드하게 둔다 | `src/server.py:8613`(클래스), `:8615`(속성) | PR4: Windows 는 `allow_reuse_address = False` + `SO_EXCLUSIVEADDRUSE`(725). 「8787 이 비었으면 메인」(`src/setup.py:1533-1553`) 판정의 바탕 |
| F16 | `rcm reload` 는 HTTP(`POST /reload`). SIGHUP 은 `hasattr` 로 감쌌다 | `src/cli.py:2898-2941`, `src/server.py:8809-8829` | Windows 에서 손댈 것 없음 |
| F17 | 서버의 지우기 · 바꾸기 약 61 자리가 재시도 없는 `rmtree`/`replace`/`unlink`/`rename`(예 `store.py:1606`, `janitor.py:190`, `server.py:3376,3384,4134`, `store.py:2445,2490`, `tree_cache.py:301,384,477,493`, `handover.py:383,890,1008,1135`) | 조사 | PR4: Windows 에서는 `winfiles.replace`/`rename`/`remove_tree` 를 거친다. 자리 목록은 PR4 lead 가 grep 으로 만들어 §13 에 남긴다 |
| F18 | `tree_cache._private_dir` 은 `st_mode & 0o777 != 0o700` 이면 chmod. Windows 에서는 늘 다르다 | `src/tree_cache.py:57-58`, `:252-253` | PR4: Windows 는 ACL 판정(`private_problem`) |
| F19 | `tree_cache.py:502` `os.symlink` — 권한 없으면 WinError 1314 | | M5y 결정(심링크 잡은 실패로 말함)과 같게 한다. 이 PC 는 개발자 모드 켜짐(실측) |
| F20 | 릴리스 드라이버 실행 가능 검사 `st_mode & 0o111` | `src/server.py:3615` | PR4: Windows 는 「일반 파일이고 PATHEXT 확장자이거나 프리셋이 인터프리터를 준다」(726) |
| F21 | `config._check_include_stat` 의 `S_IMODE & 0o022` 검사가 Windows 의 가짜 모드에 걸린다 | `src/config.py:1873-1881` | PR4: Windows 는 `private_problem` 류 판정(쓰기 ACL) |
| F22 | handover 의 비공개 쓰기는 chmod + `os.link` | `src/handover.py:90-145`, `:878`, `:1064` | PR8: `winfiles.write_private`/`make_private_folder` |
| F23 | `install.register_service`/`restart_service`/`remove_service` 는 launchd/systemd 뿐. `manager_of` 는 win32 에 `TASK` 를 이미 준다 | `src/install.py:96-220`, `src/core/setup.py:1158-1167` | PR7 이 TASK 갈래를 더한다. handover · become · coordinators 가 이 함수를 부른다(`handover.py:419-572`, `coordinators.py:862-895`, `become.py:1002-1040`) |
| F24 | Windows 워커의 부팅 작업: `task_xml`(S4U · LeastPrivilege · BootTrigger · RestartOnFailure), `worker_keeper` 는 `cli worker --config` 로 고정 | `src/core/setup.py:900-1045`, `src/worker_keeper.py:152-153`, `src/worker_install.py:636-736` | PR7: 지킴이를 역할 인자로 일반화(`serve` / `worker`), 서버용 라벨 · 로그 |
| F25 | 1.0.0 설치기의 뿌리(`~/.local/share/<ROOT>`), 잠금(flock), `current`/`bin` 심링크, 서비스 등록, sudo 관리자 단계, 업그레이드 일지 `upgrade.json`(단계 `token, binaries, paused, waiting, stopping, switched, started, rolling-back`) | `src/install.py:1071-1081`, `:1148-1160`, `:1255-1285`, `:96-132`, `:416-727`, `:2440-2583`; `src/core/install.py:1231-1244` | PR9: OS 와 무관한 단계(토큰 · 일시정지 · 기다림 · health · 되돌리기 판정)는 다시 쓰고, 뿌리 · 바꾸기 · 서비스는 Windows 갈래 |
| F26 | Windows 설치기: ps1 이 Win11 · AMD64 · 승격 안 된 창을 확인, winget Python 3.12, venv `%LOCALAPPDATA%\Programs\rcm\venv`, `worker_install` 이 git · 짝짓기 · PATH · 부팅 작업 · 등록 확인. 역할은 워커뿐. 판 고정 0.15.1 | `examples/windows/rcm-native-worker.ps1:55,144-333`, `.cmd:6`, `src/worker_install.py:771-810` | PR9 가 역할을 더한다 |
| F27 | Windows 방화벽 코드 0건. macOS 는 `socketfilterfw`, Linux 는 ufw/firewalld | `src/core/install.py:555`(`socketfilterfw`), `src/install.py:1484-1549`(판정) | PR7: PowerShell `New-NetFirewallRule` 로 고유 이름의 규칙을 만든다(4.5, 결정 718) — 같은 승격 한 번 |
| F28 | 이 PC 실측(2026-12-15): 방화벽 세 프로필 켜짐 · 들어오는 기본 동작 NotConfigured(차단), Wi-Fi 네트워크 범주 **Public**, Tailscale 은 Private. sshd 없음(`C:\Windows\System32\OpenSSH\sshd.exe` 없음), `ssh.exe` · `ssh-keygen.exe` 있음. 개발자 모드 켜짐. 셸은 승격 안 됨. Python 3.12.10, SQLite 3.49.1, Windows 11 10.0.26300 | PowerShell `Get-NetFirewallProfile` · `Get-NetConnectionProfile` · `Get-Service sshd` · `Test-Path` | 718(Public 망), 722(sshd 설치) |
| F29 | mDNS: `mdns.py` 에 win32 갈래 없음, `SO_REUSEPORT` 는 `hasattr`. Windows DNS Client 가 UDP 5353 을 쥘 수 있다 — 같이 바인드되는지는 F53 에서 쟀다 | `src/mdns.py:92-94` | 719, 4.1 |
| F30 | SSH: `ssh_offer.plan()` 은 win 이면 `why="windows"`. `sshd_setup` 은 `/etc/ssh` · `/usr/sbin/sshd` · launchd/systemd 전용. 코디네이터 쪽 `device_ssh` 는 chmod · `~/.ssh/config` Include · `ssh-keygen` | `src/ssh_offer.py:47,120-136,388-452`, `src/sshd_setup.py:27-36,180-349`, `src/device_ssh.py:37-369`, `src/core/sshfiles.py:220-322` | PR6 |
| F31 | Windows OpenSSH 서버는 관리자 그룹 계정의 공개 키를 `%ProgramData%\ssh\administrators_authorized_keys` 에서 읽는다(기본 `sshd_config` 의 `Match Group administrators`) | Microsoft OpenSSH 문서 — 이 PC 에서 아직 재지 않음(`—`, §6 의 18 이 오너가 동의한 PC 에서 잰다) | 722 · 739 |
| F32 | Rust 워커: `rust/` 에 `cfg(windows)` 0건, `libc` 직접 호출, `worker_binaries.SERVED_TARGETS = ("aarch64-apple-darwin",)`, `install.RUST_TARGET` 도 같은 값 | `rust/rcmw/src/*.rs`, `src/worker_binaries.py:54,78-83`, `src/core/install.py:1141` | 711: 1판은 Windows 의 Rust 워커를 짓지 않기로 했으나 오너가 Q1 = b 로 짓기로 했다(4.10, F37~F50). Windows 메인은 macOS arm64 워커용 `rcmw` 를 릴리스에서 받아 둔다(PR9) |
| F33 | 기본 경로: 서버 `data_dir` `~/.local/share/rcm`, 설정 `~/.config/rcm/server.toml`. Windows 에서 `expanduser` 는 `USERPROFILE` 이라 `C:\Users\<u>\.local\share\rcm` | `src/config.py:54-64,99,360` | 724 는 731 로 바뀌었다. Q6 = b 로 Windows 의 기본 자리를 `%LOCALAPPDATA%\rcm` 으로 옮긴다(4.9, F51) |
| F34 | Windows 시험은 파일마다 `windows_only = pytest.mark.skipif(sys.platform != "win32", ...)`, Linux 에서는 `monkeypatch.setattr(winapi, "IS_WINDOWS", True)` 와 `.winerror` 를 단 가짜 OSError 로 갈래를 탄다 | `tests/test_win_primitives.py:29`, `tests/test_win_commands.py:72` 외 | 시험 방식은 이것을 따른다 |
| F35 | `rcm/ci`(맥미니)는 Windows 시험을 돌리지 않는다. Windows 실기는 이 PC 에서 | `.github/workflows/ci.yml`, CLAUDE.md | 각 PR 의 Windows 전체 시험은 이 PC 에서 돌리고 결과를 PR 기록에 남긴다 |
| F36 | 맥미니 코디네이터 1.0.0, LAN `192.168.10.125:8787`, Tailscale `100.75.116.13`. 이 PC 의 WSL 워커(pool linux)는 2026-12-15 Tailscale 주소로 다시 붙어 1.0.0 을 따라갔다 | `/api/health` 읽기 | (live) 행의 맥 쪽 |
| F37 | rcmw 는 크레이트 하나, 의존은 `libc` 와 `miniz_oxide` 둘, `cfg(unix)`/`cfg(windows)` 0건, OS 조건은 `target_os = "macos"/"linux"` 뿐 | `rust/rcmw/Cargo.toml:18-27`, `rust/rcmw/src/lib.rs:15-77` | R1 이 플랫폼 층을 나눈다. 의존 허용 목록 시험 `tests/test_rust_deps_m5u.py` 에 `windows-sys` 를 더한다 |
| F38 | 이 PC 에서 `cargo check --workspace --all-targets`(x86_64-pc-windows-msvc, rustc 1.100.1) → 오류 420개. 많은 순 `runner.rs` · `supervise.rs` · `session.rs` · `host.rs` · `collect.rs` · `tree_cache.rs` · `pair_state.rs` · `helper.rs` · `probe.rs` · `tar.rs` · `git.rs` · `marker.rs` · `restart.rs` | 메인 세션 실측 2026-12-15(rustup 1.29.3 을 winget 으로 설치, VS 2022 C++ 도구 있음) | R1~R3 의 크기 |
| F39 | 프로세스: 자식은 `setsid`/`process_group(0)` 로 띄우고 `killpg` 로 끝낸다(생성 약 7곳, 끝내기 약 12곳). `rcmw supervise` 는 `getppid` · `SIGCHLD` · `waitpid` · 신호 재발생 | `runner.rs:455-578`, `git.rs:192-234`, `host.rs:96-126`, `probe.rs:162-252`, `helper.rs:94-266`, `session.rs:170-1094`, `supervise.rs:226-372` | Windows 는 Job Object(KILL_ON_JOB_CLOSE) + `TerminateJobObject`, Python `winproc.py` 와 같은 규칙 |
| F40 | 잠금: `session.rs:154` · `marker.rs:133` 의 `flock` 은 Python 의 `fcntl.flock` 과 서로 보여야 한다(`session.rs:6-8`) | | Windows 는 `LockFileEx` 로 데이터 밖의 한 바이트(자리 `2**40`)를 기다리지 않고 잠근다. Python `winfiles._lock` 도 PR1 이 같은 자리로 바꾸므로 서로 보인다(결정 738) |
| F41 | 비공개 파일 · 모드 약 26곳(`pair_state.rs:216,563-582` 의 uid · 0o600 검사, `tree_cache.rs` DIR/FILE_MODE 약 10곳, `marker.rs`, `session.rs:151`, `worker.rs:206`, `leftovers.rs:66`, `tar.rs:745-870`) | | Windows 는 Python `winfiles` 와 같은 SDDL 의 ACL 로 만들고 검사 |
| F42 | 링크 안전 열기: `collect.rs:640-658` 의 `openat(O_NOFOLLOW|O_DIRECTORY)`, `pair_state.rs:220,581`, `tree_cache.rs:1084-1176` 의 `O_NOFOLLOW`, 심링크 만들기 `tar.rs:850` · `tree_cache.rs:1144`, `utimensat` `tar.rs:799` | | Windows 는 `FILE_FLAG_OPEN_REPARSE_POINT` 로 열고 재분석 지점이면 거절. 심링크 만들기는 Python 워커와 같은 정책(권한 없으면 잡 실패와 경로) |
| F43 | 사용자 · 난수 · fd: `geteuid`/`getpwuid` 9곳(`git.rs:453-456` 의 HOME), `getentropy` → `/dev/urandom`(`client.rs:202-205`), 인계 fd `fcntl(F_GETFD)` + `from_raw_fd`(`handoff.rs:285-301`), `/proc/self/fd` 훑기(`runner.rs:423-474`), 헬퍼 stdin `O_NONBLOCK`(`helper.rs:117`) | | Windows: 토큰 SID · `USERPROFILE`, `ProcessPrng`, 상속 핸들(값을 argv 로), 상속 목록을 `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` 로 좁힘, 헬퍼 쓰기는 쓰기 스레드 |
| F44 | 워커 자신의 신호: `install_signals` 의 `sigaction(SIGTERM/SIGINT)` — 첫 신호는 잡을 lost 로 보고하고 종료 0, 둘째는 즉시 | `worker.rs:3712-3727` | Windows 는 `SetConsoleCtrlHandler`(Ctrl-C · Ctrl-Break · 닫기). Python 워커의 Ctrl-Break 규칙(M5y)과 같게 |
| F45 | 제자리 교체: `restart.rs:92` `execve`(따라가기 · 드레인 · 재시작 6곳에서 부름), 앞단 `worker_launch.exec_rust` 도 `os.execve` | `restart.rs:92`, `worker.rs:359-3484`, `worker_launch.py:475-482` | Windows 는 M5y 의 앞단 · 자식(`winhop`) 구조: 앞단 Python 이 Job Object 안에서 rcmw 를 자식으로 띄우고 종료 코드를 넘긴다. rcmw 의 재시작은 「재시작을 바라는 종료 코드」로 앞단에 알린다 |
| F46 | 호스트 표본: `/proc/*` · `ioreg` · `ps` · `statvfs` · `getloadavg` · `sysconf` · `gethostname`, 프로세스 시작 신원 `/proc/<pid>/stat` 또는 `ps -o lstart`(`ident.rs:5-84`) | `host.rs`(약 23곳), `ident.rs`, `supervise.rs:372` | Windows API(`GetSystemTimes` · `GlobalMemoryStatusEx` · `GetDiskFreeSpaceExW` · `GetProcessTimes` · 컴퓨터 이름). 값은 Python 워커의 Windows 표본(`load` 은 null 등)과 같은 꼴 |
| F47 | POSIX 경로 · 도구: `/bin/sh` · `/bin:/usr/bin`(`runner.rs:47`, `host.rs:31`), `access(X_OK)` 도구 찾기(`tools.rs`), `GIT_CONFIG_GLOBAL=/dev/null`(`git.rs:549`), errno 문자열(`outbox.rs` `strerror_r`) | | Windows: PATHEXT 순서(Python `core/winrules` 와 같은 규칙), `NUL`, 오류 문장은 Python 워커의 Windows 문장과 같게(골든) |
| F48 | 앞단: `worker_launch.refuse_unsupported` 가 Windows 에서 거절(변이 `win-rust-worker-not-refused`), 헤더 판정은 Mach-O · ELF 뿐, 이름 `rcmw`(`.exe` 없음), 캐시 `follow.cache_root()/workers/<sha16>/rcmw` | `worker_launch.py:156-348`, `worker_binaries.py:54-83,318-373,507,607-640` | R2: 관문을 열고, PE(`MZ`) 판정, `rcmw.exe`, `SERVED_TARGETS` 에 `x86_64-pc-windows-msvc`, `_strict_dir` 의 Windows 갈래(`winfiles.private_problem`) |
| F49 | 배포: `release.yml` 의 `rcmw-build` 는 `macos-latest`(arm64)만, `SHA256SUMS` 는 `aarch64-apple-darwin/rcmw` 한 줄, `core/install.py:1141-1144` 의 `RUST_TARGET` 하나 | `.github/workflows/release.yml:108-208` | R3: `windows-latest` 짓기 · 연기 시험 잡, `SHA256SUMS` 두 줄(`x86_64-pc-windows-msvc/rcmw.exe`), 설치기의 대상 목록, `ci.yml` 의 수동 Windows 짓기 잡 |
| F50 | 시험: `tests/rust_tool.py` 가 `import fcntl` · `ps` 를 써 Windows 에서 import 실패. Rust 단위 시험은 `std::os::unix::fs::symlink` · `mkfifo` · `/bin/sh` 가짜 도구 · `umask` · `killpg` 에 기댄다. 골든 `tests/worker_golden.py` 의 `platform_values` 는 `sys.platform` 별 표 | `tests/rust_tool.py`, `tests/test_worker_golden_m5u.py:270`, `tests/conftest.py:902-1083` | R1: `rust_tool.py` 의 Windows 갈래(잠금 `msvcrt`, 생존 프로세스는 Job Object). POSIX 전용 Rust 시험은 `#[cfg(unix)]`, Windows 짝 시험을 더한다. 골든의 win32 줄은 R3 |
| F51 | Windows 경로 관례(Q6 b). 지금 Windows 워커 · 클라이언트는 `~/.config/rcm`(설정) · `~/.local/share/rcm-worker`(워커 데이터) · `~/.local/state/rcm`(제출 기록) · `~/.cache/rcm`(따라가기 캐시)를 `%USERPROFILE%` 아래에 쓴다 | `src/config.py:54-64,559,602`, `src/submissions.py:56-58`, `src/follow.py:65,500-511,907-913` | 4.9 |
| F52 | 1.0.0 요구 10: 「플러터나 파이썬같은 설치가 만약 서브워커에 되어있지않다면, 서브워커에서는 설치 마지막에 이런것들을 설치해야한다 라는 목록들을 전달해주도록 한다 (메인워커와 버전이 맞아야함)」. 지금 doctor 의 「설치할 것」은 `[[tools]] install` 의 OS 키(`darwin` · `linux` · `any`)만 보고 Windows 는 `any` 만(결정 470) | `docs/m8-workplan.md:15`, `src/core/doctor.py:239-259`, `src/config.py:1277, 1412-1420` | 4.11 |
| F53 | 이 PC 실측(2026-12-15, Python 3.12.10): UDP 5353 에 `SO_REUSEADDR` 로 바인드 됨(DNS Client 와 같이). `224.0.0.251` 로 보낸 질의는 기본 경로인 **Tailscale 인터페이스**(100.x)로 나가 자기 질의만 돌아왔고, 6초 동안 다른 기기의 응답 0. Wi-Fi 범주는 Public | 메인 세션의 일회성 탐침(2026-12-15, Python 3.12.10, `socket` 으로 5353 에 바인드한 뒤 `224.0.0.251` 에 PTR 질의를 보내고 6초 동안 받음). 스크립트는 레포에 없다 | 4.1 · 4.6: Windows 는 인터페이스마다 질의(`IP_MULTICAST_IF`), 「0대」를 그대로 믿지 않는다 |
| F54 | 설치기의 종료 코드: 남의 작업 · 다른 내용의 작업 · UAC 「아니요」는 1(다시 실행), 승격된 창 · OS 거절은 2 | `src/worker_install.py:67-70, 663-664, 829-850`, `tests/test_win_install.py:646, 673-676` | 종료 코드는 그대로. WM42 · WM45 를 고친다 |
| F55 | `[[tools]]` 는 `install`(OS 키 → 표시용 문자열, rcm 이 실행하지 않음)과 M8 결정 563 의 `install_argv` · `install_admin` 을 가진다. OS 키 `TOOL_OS_KEYS` 에 `windows` 는 없다(결정 470). `/worker/spec` 의 `tools[]` 가 이 값을 나른다 | `src/config.py:189-204, 1277, 1412-1420`, `src/core/doctor.py:223-259` | 4.11: 새 모양을 만들지 않고 `windows` 를 OS 키에 더한다 |
| F56 | 옛 경로 글자(`.local/share` · `.config/rcm` · `.local/state` · `.cache/rcm`)가 `src` 의 26 파일 77곳에 있다. 그 가운데 Python 호출 자리는 16 파일이고 나머지 10 파일은 글이다(스킬 `SKILL.md`, `.plist`, `.sh`, `templates/*.toml`, 패키지 밖에서 도는 `skills/rcm-ci-connect/templates/rcm_ci_*.py`) | 검증자 A 의 grep, 검증자 RA12 | PR3 의 파일 목록. PR3 은 Python 자리를 `paths.py` 호출로 바꾸고 글 쪽은 OS 별 문구로 고친다. 정확한 목록은 PR3 의 build-lead 가 `grep -rn` 으로 만든다 |
| F57 | 문서를 읽는 시험이 동작과 문서를 묶는다: `tests/test_docs_windows_wsl.py:264-280`(commands 문단 ↔ `_refused_on_windows`), `tests/test_win_commands.py:160`, `rcm-native-worker` 이름이 `tests/test_docs_windows_install.py`(3) · `tests/test_win_install.py`(6) · `docs/usage*.md` · `CONTRIBUTING.md` · `scripts/mutcheck.py`(14)에 | | 동작을 바꾸는 PR 이 그 문단과 시험을 같이 고친다 |
| F58 | `WINDOWS_LIKE` 는 win32 · cygwin · msys 를 묶고, 시험이 cygwin · msys 의 `windows_none` 을 본다 | `src/core/setup.py:176, 185, 203`, `tests/test_setup_first_install.py:91, 707-708` | 4.6 |
| F59 | `tools/scenario_trace.py` 는 칸이 `(live)` 이거나 ` (live)` 로 끝날 때만 실기 행으로 센다 | `tools/scenario_trace.py:174` | §7 의 실기 칸은 `(live)` 를 끝에 둔다 |
| F60 | 이 PC 실측(2026-12-15): `msvcrt.locking` 으로 자리 `2**40` 을 잠가도 파일 크기는 그대로(13바이트). 다른 프로세스가 데이터를 읽는 데 성공. 같은 자리를 잠그려 하면 errno 13(쥠). 자리 0 의 잠금과 서로 독립. `msvcrt.locking` 은 파일의 지금 위치부터 잠근다 | 메인 세션의 일회성 탐침(`lock_probe.py`), `src/remote_ci_monitor/winfiles.py:300-327`(`_lock` 은 seek 없음, `unlock` 은 `lseek(0)`) | 4.2 · 결정 738: 잠그기 전 `2**40` 으로 seek, 잠근 뒤 0 으로 되돌림(RB7) |
| F61 | 이 PC 실측(2026-12-15, `Get-NetAdapter` · `Get-NetConnectionProfile` · `Get-NetFirewallRule`): Tailscale 은 InterfaceType 53(가상), 범주 Private. Wi-Fi 는 InterfaceType 71, 범주 Public. WSL 의 `vEthernet` 은 InterfaceType 6 이지만 연결 프로필이 없다. Windows 기본 규칙 `MDNS-In-UDP-Private-Active` · `-Domain-Active` · `-Public-Active`(UDP 5353 들어옴, 허용)가 세 프로필 모두 켜져 있다 | 메인 세션의 PowerShell 조회 | 4.6 · 결정 742: 가상 · 터널 인터페이스는 세지 않는다(RB2). 기본 규칙이 Public 에도 켜져 있으므로 규칙만으로는 닿음을 증명하지 못하고, 범주 조건이 실제 관문이다. 조건 셋째는 F66 · F67 을 따른다 |
| F62 | `core/sshfiles.py:47-58` 의 `WHY_FROM_SUB` 가 서브워커가 보내는 `why` 낱말을 닫힌 집합으로 정하고 `:99-100` 이 모르는 낱말을 거절한다. 같은 낱말을 `web/app.js:4675`(`windows: not_supported` 매핑), `web/i18n.js:1246, 2965`(EN · KO `devices.ssh.*`), `doctor.py:307` 이 쓴다 | 검증자 RA1 | 4.4: 새 낱말은 이 다섯 자리와 M10 문서 · 어휘 시험을 같이 고친다 |
| F63 | `[[tools]]` 의 `install_argv` 는 OS 키마다 「단계 목록」이고 단계 하나가 문자열 목록이다(`config.py:203-204`, `:1675-1690`). `install_admin` 은 관리자가 필요한 OS 키의 목록이다. M8 의 설치 계획과 실행은 `src/remote_ci_monitor/doctor.py:1991-2035` 에 있고 관리자 여부를 메인의 `install_admin` 에서 가져와 `tool_argv_problem` 으로만 검사한다 | 검증자 RA2 · RA3 | 4.11: 허용 표 관문은 F71 의 두 곳(`doctor.plan_method`, `core/install.parse_tools`)에 둔다 |
| F64 | `rcm setup` 에는 지금 승격 길이 없다. `winapi.run_elevated`(`winapi.py:696`)를 부르는 곳은 `worker_install.py:661` 하나다. `core/setup.py:1034-1042` 는 손으로 칠 `schtasks` 줄을 만든다 | 검증자 RA6 | 4.5: PR7 이 `rcm setup` 에 승격을 더한다 |
| F65 | `leave_notifier.py:483, 515` 의 떠나기는 워커 안에서 세션 잠금을 놓아(`release_session_locks`) 치우기가 돌게 한다 | 검증자 RB8 | 4.10: Windows rcmw 에서는 앞단이 놓는다 |
| F66 | 이 PC 실측(2026-12-15): Windows 기본 규칙 `MDNS-In-UDP-Private-Active` · `-Public-Active` 는 프로그램 `%SystemRoot%\system32\svchost.exe`, 서비스 `dnscache`, 원격 `LocalSubnet` 에 묶여 있다. 그래서 Python 프로세스로 오는 5353 들어옴은 이 규칙이 허용하지 않는다. 켜진 들어옴 차단 규칙은 0. 세 프로필의 `AllowUnicastResponseToMulticast` 는 `NotConfigured`(기본값 = 허용) | `Get-NetFirewallRule` · `Get-NetFirewallApplicationFilter` · `Get-NetFirewallServiceFilter` · `Get-NetFirewallProfile` | 4.6: 조건 셋째를 들어옴 규칙이 아니라 유니캐스트 응답 허용으로 판단한다 |
| F67 | `mdns.discover` 의 질의 소켓은 임시 포트에 바인드한다(`mdns.py:787-792`). 응답기는 5353 이 아닌 포트에서 온 질의를 legacy unicast 로 보고 물은 그 주소로 답한다(`mdns.py:244-246, 318`). 찾기는 0초 · 0.4초 두 번 묻고 1.5초 기다린다(`mdns.py:684-735`) | 코드 | 4.6: 찾기의 답은 방화벽의 「멀티캐스트에 대한 유니캐스트 응답」(보낸 뒤 3초) 길로 들어온다. 5353 들어옴 규칙이 없어도 된다 |
| F68 | `worker_launch.check_file` 은 `rcmw --version` 이 `__version__` 과 다르면 `LaunchError` 로 멈추고 Python 으로 물러서지 않는다. 시험 `test_rw23_a_bad_binary_stops_before_start_and_never_falls_back_to_python` 이 이를 잠근다 | `src/remote_ci_monitor/worker_launch.py:276-280`, `tests/test_worker_launch_m5u.py:414` | 4.10: 판 맞춤은 이미 있다. 새로 만들지 않는다 |
| F69 | 인계 키 벡터는 한 목록이고 시험이 `set(vector['keys']) == HANDOFF_KEYS \| FRONT_STATE_KEYS` 를 본다 | `tests/test_worker_launch_m5u.py:394-401`, `tests/test_rust_worker_m5u.py:276`, `tests/test_tree_cache_m11.py:828` | 4.10: Windows 전용 키는 벡터에 `windows_keys` 목록을 따로 둔다 |
| F70 | Rust 워커의 떠나기는 `startup_leave` 에서 `leaving` 이면 `exec_notifier`, `left` 면 `clean_up("left")` 다 | `rust/rcmw/src/worker.rs:3254-3258` | 4.10: 두 갈래를 앞단의 종료 코드 두 개로 옮긴다 |
| F71 | M8 의 설치 단계를 만드는 것은 `doctor.plan_method`(`doctor.py:1967-2035`, 「단계를 싣기만 하고 실행하지 않는다」)이고 `used = next(k for k in dc.os_keys(platform) if …)`(`:1992`)로 OS 키를 고른다. `core/doctor.install_os_key` 는 Windows 에서 None 이다(`core/doctor.py:246-253`). 단계를 실행하는 쪽은 `core/install.parse_tools` 가 doctor JSON 의 `to_install[].method.steps` · `admin` 을 읽어 한다(`core/install.py:922-952`) | 코드 | 4.11: 관문은 `plan_method` 와 `parse_tools` 두 곳. `install_os_key` 에 win32 → `windows` |
| F72 | `winapi` 의 권한 판정은 `TokenElevation`(승격 여부)뿐이다(`winapi.py:599-609`). 승격 없이 도는 관리자 계정의 걸러진 토큰은 「승격 아님」 으로 읽힌다 | 코드 | 4.4: 관리자 그룹 소속은 따로 판정한다 |
| F73 | 이 PC 의 계정은 Administrators 에 「거부 전용」 으로 들어 있다(`whoami /groups` 의 `S-1-5-32-544 … Group used for deny only`, 2026-12-15) | 메인 세션 | 4.4: `is_admin_member` 는 거부 전용 항목도 관리자로 센다(WM152 의 실제 경우) |
| F74 | `core/sshfiles.py:27` 의 `EXPIRY_DAYS = 7` 로 rcm 의 키 줄은 7일 만료이고 `ssh_offer` 가 한 시간마다 갱신한다(`ssh_offer.py:10, 599`) | 검증자 RF6 | 4.4: 관리자 키 줄은 갱신할 수 없으니 수명을 따로 정한다(결정 747) |

## 4. 설계

소절 제목의 괄호에는 그 소절을 짓는 PR 과 따르는 결정 번호를 적었다. 결정마다 확정인지 추천인지는 §11 에 있다.

### 4.1 코디네이터가 Windows 에서 뜬다(PR4, 결정 710 · 714 · 715 · 719 · 725 · 726)

Windows 에서 코디네이터 명령을 막는 관문 `_refused_on_windows` 에서 PR4 는 서버 명령을 모두 뺀다. `serve`, `token`, `init server`, `gc --dry-run --config`, `check --config` 와 서버 역할의 `doctor` 가 열린다. 남는 항목은 `init worker --service-file` 하나이고 PR7 이 마저 뺀다. `implementation = "rust"` 워커의 거절(결정 711)은 `cli.py` 가 아니라 `worker_launch.refuse_unsupported` 에 있고 R2 가 연다(4.10). 변이는 코드를 일부러 한 곳 깨뜨려 시험이 그것을 잡아내는지 보는 검사다. 변이 `win-server-command-not-refused` 는 연 명령이 다시 거절되면 잡아내는 새 변이 `win-coordinator-command-refused-again` 으로 바꾼다.

서버 신원 키(F13)는 Windows 에서 `winfiles.create_private` 로 만든다. 접근 제어 목록(ACL)으로 소유자, SYSTEM, Administrators 만 읽게 한다. 읽기 전에 `winfiles.private_problem` 이 문제를 말하면 종료 2 로 끝난다. POSIX 에서 mode 가 맞지 않을 때의 거절과 같은 종료다. 고칠 `icacls` 줄도 찍는다. 링크와 재분석 지점(reparse point)은 `winfiles.is_reparse` 로 알아보고 거절한다.

`data_dir` 은 `winfiles.make_private_folder` 로 만든다(F14). 이미 있는 폴더가 남에게 열려 있어도 거절하지 않고 경고 한 줄만 찍는다. POSIX 도 폴더의 mode 는 거절하지 않는다. 서버가 파일을 바꾸고 지우는 약 61 자리(F17)는 Windows 에서 `winfiles.replace`, `rename`, `remove_tree` 를 거친다. 갈래만 더하므로 POSIX 의 동작은 같다. 골든과 기존 시험이 그것을 잠근다.

HTTP 서버는 Windows 에서 `SO_EXCLUSIVEADDRUSE` 로 바인드한다(F15, 결정 725). 같은 포트에 두 번째 `rcm serve` 를 띄우면 POSIX 와 같은 「port in use」 종료로 끝난다. 바인드가 「주소 사용 중」으로 실패하면 그 포트의 `/api/health` 가 답하는지 본다. 답하는 서버가 있으면 기다리지 않고 바로 「port in use」 로 끝난다. 답하지 않을 때만 15초까지 0.5초 간격으로 다시 바인드한다. 서버를 재시작한 직후에 TIME_WAIT 가 남아 있는 경우를 위한 것이다.

멀티캐스트 DNS(mDNS)의 광고와 찾기는 Windows 에서 IPv4 인터페이스마다 따로 보낸다(`IP_MULTICAST_IF`, F29, 결정 719). 이 PC 에서 잰 값이 근거다. UDP 5353 에는 DNS Client 와 함께 바인드됐지만 `224.0.0.251` 로 보낸 질의는 기본 경로인 Tailscale 인터페이스로 나갔고 6초 동안 다른 기기의 응답이 없었다(F53). 5353 포트에 바인드할 수 없어도 서버는 뜬다. 이유는 `/api/health` 의 `advertise.error` 가 말한다. 이 계약은 지금과 같다. 광고가 되는지는 마지막 실기에서 맥이 찾는 것으로만 확인한다(WM20). 요구 5 를 Windows 에서 지키는 장치는 4.6 의 「모름이면 묻기」와 근처 기기 탭의 주소 입력이다. 광고와 찾기 둘 다 PR4 가 `mdns.py` 에 짓는다. IPv4 인터페이스 목록은 표준 라이브러리 밖의 패키지 없이 `winapi` 의 ctypes(`GetAdaptersAddresses`)로 읽는다. 같은 함수가 인터페이스 종류(InterfaceType)와 색인을 돌려주고 4.6 이 그것을 쓴다.

`tree_cache` 의 비공개 폴더(F18), 설정의 include 검사(F21), 릴리스 드라이버의 실행 가능 판정(F20, 결정 726)에도 Windows 갈래를 둔다. 호스트 표본은 M5y 의 Windows 표본을 그대로 쓴다.

PR4 는 `docs/commands*.md` 의 거절 목록 문단과 그것을 읽는 시험(`tests/test_docs_windows_wsl.py:264-280`, `tests/test_win_commands.py:160`)을 같은 PR 에서 고친다. 문서를 읽는 시험이 동작과 문서를 묶고 있기 때문이다(F57).

### 4.2 1.0.0 모듈의 import 와 잠금(PR1, 결정 712 · 738)

1.0.0 의 모듈 13개가 Windows 에서 import 되지 않는다(F5). 맨 위에 `import fcntl` 을 둔 모듈이 다섯이고 `cli` 는 그중 `config_lock` 을 맨 위에서 import 해서 같이 실패한다. 다섯 곳의 `import fcntl` 을 `try/except ImportError` 로 감싸 `fcntl = None` 으로 둔다. `remote_worker.py:105-108` 이 이미 그 꼴이다.

flock 을 쓰는 여섯 자리(F8)는 `winapi.IS_WINDOWS` 일 때 `winfiles` 의 잠금으로 보낸다. 기다리지 않는 자리는 `winfiles.try_lock` 을 쓴다. 기다리는 자리는 `try_lock` 을 쓰되 기다림은 그 자리의 규칙을 따른다. `config_lock._take_one` 은 같은 `POLL_SECONDS` 와 `say` 규칙을 쓰고 `become._take_lock` 과 `worker_helper._flock` 은 같은 시한을 쓴다. 푸는 일은 `winfiles.unlock` 이 한다.

`leave_marker.notifier_lock` 은 결과가 셋이다. `mine`, `held`, `unknown` 이다. 이 셋을 가르려고 공개 함수 `winfiles.lock_state(path)` 하나를 더한다. 돌려주는 값은 `("mine", fd)`, `("held", None)`, `("unknown", None)` 가운데 하나다. 안에서는 `winfiles._lock` 이 None 을 돌려주면 쥔 것으로, OSError 를 내면 모르는 것으로 본다.

`winfiles.owned_by_me` 도 PR1 이 더한다(소유자 판정은 4.3). 옛 PR2 는 없고 번호는 비워 둔다. `winapi.exclusive_bind` 는 PR4 가 더한다.

Windows 의 잠금은 데이터 밖의 한 바이트(자리 `2**40`)를 잠근다(결정 738, F60). `msvcrt.locking` 은 파일의 지금 위치부터 잠그므로 `winfiles._lock` 은 `os.lseek(fd, 2**40, SEEK_SET)` 뒤에 잠그고 곧바로 `os.lseek(fd, 0, SEEK_SET)` 로 되돌린다. `unlock` 도 `2**40` 으로 seek 한 뒤 풀고 0 으로 되돌린다. 그래서 잠금 fd 로 쓰는 호출자가 있어도 파일이 1 TB 로 늘지 않는다. 다른 핸들이 데이터를 읽고 쓰는 일은 잠금에 막히지 않는다. Python 의 `winfiles` 와 Rust 의 `LockFileEx` 가 같은 자리를 쓴다. 통합 브랜치의 지금 `winfiles` 는 자리 0 을 잠그고 PR1 이 이를 바꾼다. 이 `winfiles` 는 아직 릴리스되지 않았다.

WM5 의 「열 수 없음」은 폴더에 쓰기를 거부하는 접근 제어 항목(ACE)을 달아서 만든다(`icacls <dir> /deny <사용자>:(W)`). 읽기 전용 속성으로는 만들 수 없다.

`O_CLOEXEC` 와 `O_NOFOLLOW` 는 `getattr(os, ..., 0)` 로 읽는다(F7). `install.System.uid` 처럼 `os.getuid` 를 기본값으로 쓰는 곳은 `getattr(os, "getuid", lambda: -1)` 로 바꿔 import 가 되게 한다(F6). 그 값을 쓰는 길에는 PR7 과 PR9 가 Windows 갈래를 둔다. `ssh_offer.default_user` 는 Windows 에서 `USERNAME` 을 쓴다.

이 PR 이 끝나면 Windows 에서 `remote_ci_monitor` 의 모든 모듈이 import 된다(전수 시험 WM1). 통합 브랜치의 Windows 시험 전체도 다시 초록이 된다(WM2).

### 4.3 떠나기(PR5, 결정 713 · 716)

떠나기는 워커가 메인의 기기 목록에서 빠지고 자기 `data_dir` 을 치우는 일이다. `rcm leave`, 알리미, 치우기가 Windows 워커에서 돌게 한다. 알리미는 `winproc.spawn` 으로 띄운다(F12). 멈춤 신호는 M5y 의 Ctrl-Break 규칙을 따른다.

소유자 판정(F10)은 `winfiles.owned_by_me(path)` 가 한다. 파일이나 폴더의 소유자 보안 식별자(SID)가 지금 사용자의 SID 와 같으면 참이다. 소유자를 읽지 못하면 거짓을 돌려 닫힌 쪽으로 판정한다. 정션을 포함한 재분석 지점은 `winfiles.is_reparse` 로 알아보고 따라가지 않는다.

치우기는 `data_dir` 의 12개 이름을 `.rcm-left-<hex>/` 로 옮긴 뒤 지운다(F11). POSIX 에서는 옮기기가 실패하면 설정 잠금을 쥔 채 제자리에서 지운다. Windows 에서 옮기기가 실패한다는 것은 누군가 핸들을 쥐고 있다는 뜻이다. 그 상태의 제자리 삭제도 반쯤 실패한다. 그래서 Windows 는 `winfiles.rename` 으로 2초 동안 다시 시도한다(결정 716). 그래도 실패하면 제자리에서 지우지 않는다. 옮긴 것만 지운다. 남은 이름과 까닭은 `leave` 결과와 로그에 적고 `left` 표지를 남긴다. 다음 워커 기동이나 다음 `rcm leave` 가 그 표지를 보고 이어서 치운다. POSIX 의 동작은 그대로 두고 제자리 삭제 갈래도 유지한다.

설정을 옆으로 옮겨 두는 일(`os.rename(config, aside)` 와 `os.link`)은 NTFS 에서 돈다. 실패하면 같은 표지 규칙을 따른다.

Windows 의 치우기는 워커 데이터 폴더(`%LOCALAPPDATA%\rcm\worker\`, 옛 배치면 옛 워커 폴더) 안만 다룬다. 서버 `data\` 는 절대 건드리지 않는다. coordinator-worker 역할에서 같은 부모를 나눠 써도 그렇다.

반쯤 끝난 떠나기 뒤에 새로 짝지을 때는 M13 결정 706 의 좁은 예외(치우는 동안 다시 연결)를 Windows 에서도 똑같이 적용한다(WM98).

### 4.4 SSH 양쪽(PR6 · PR9, 결정 722 · 739)

Windows 메인의 `device_ssh`(코디네이터 쪽)는 키 쌍을 `ssh-keygen.exe` 로 만든다. Windows 에 기본으로 든 OpenSSH 클라이언트의 도구다. 파일은 `winfiles.write_private` 와 `make_private_folder` 로 쓴다. `%USERPROFILE%\.ssh\config` 의 Include 블록에는 경로를 `/` 로 바꾸고 따옴표로 감싸 적는다. 그러면 Windows 에서 `ssh rcm-<워커>` 가 열린다.

Windows 워커 쪽(`ssh_offer`, `sshd_setup`)은 OpenSSH 서버 기능(`OpenSSH.Server~~~~0.0.1.0`)이 없으면 설치기의 승격 단계가 동의를 받아 설치한다(Q2 = a). 설치한 서버는 키로만 들어온다. 승격 단계가 `%ProgramData%\ssh\rcm.conf` 에 전역 줄 `PasswordAuthentication no` 와 `KbdInteractiveAuthentication no` 를 쓰고 `sshd_config` 맨 위(첫 `Match` 앞)에 `Include __PROGRAMDATA__/ssh/rcm.conf` 한 줄을 넣는다. Include 경로는 `__PROGRAMDATA__` 가 풀리는지 확인되지 않아 쓸 때 `%ProgramData%` 를 풀어 절대 경로(`C:/ProgramData/ssh/rcm.conf` 꼴)로 적는다. 그 sshd 는 rcm 이 방금 설치해서 다른 쓰임이 없다. 그래서 서버 전체를 키 전용으로 한다. `rcm.conf` 에는 `Match` 블록을 두지 않는다. 블록이 포함 파일 밖으로 이어지는지 모르는 문제를 피하려는 것이다. `rcm.conf` 는 승격 단계가 쓰므로 소유자가 Administrators 이고 사용자는 쓸 수 없다(sshd 의 StrictModes 조건). Include 줄과 `rcm.conf` 는 rcm 이 sshd 를 설치했다는 기록이 `installed.json`(4.5)에 있을 때만 쓴다.

승격 단계는 한 승격 안에서 아래 순서로 한다(RD10).

1. OpenSSH 서버 기능을 설치한다.
2. `sshd` 를 한 번 시작했다가 멈춘다. 그래야 `sshd_config` 가 기본 파일에서 복사된다. `sshd_config` 가 없으면 `sshd_config_default` 를 복사한다.
3. `rcm.conf` 를 쓰고 Include 줄을 첫 `Match` 앞에 넣는다. Include 줄이 이미 있으면 다시 넣지 않는다.
4. `Restart-Service sshd` 로 다시 띄우고 자동 시작으로 둔다.
5. `sshd -T -C user=<계정>,host=x,addr=127.0.0.1` 로 `passwordauthentication no`, `kbdinteractiveauthentication no`, `pubkeyauthentication yes` 를 확인한다. 하나라도 아니면 `rcm.conf` 와 Include 줄을 되돌리고 요약에 실패를 말한다.

sshd 설치 기록(RE3): 승격 단계는 기능 설치(1) 전에 `installed.json` 에 「rcm 이 sshd 를 설치하는 중」 을 적는다. 5 의 확인이 끝나면 그 기록을 「설치함」 으로 바꾼다. 이 기록에는 설치 전에 본 기능 상태(있음 · 없음)도 같이 적는다. 다시 실행했을 때 기록이 「설치하는 중」 이고 설치 전 상태가 「없음」 이면 sshd 가 있어도 rcm 이 설치한 것으로 보고 2 부터 잇는다(WM166). 설치 전 상태가 「있음」 이면 사람의 sshd 로 보고 `rcm.conf` 를 쓰지 않는다(WM179).

관리자 키 파일(RH6): 승격 단계는 `administrators_authorized_keys` 에 쓴 뒤 그 파일의 ACL 을 SYSTEM 과 Administrators 만 갖도록 상속을 끊어 다시 주고, 다시 읽어 rcm 줄이 들어 있고 ACL 이 그대로인지 확인한다. 확인이 어긋나면 요약에 실패를 말하고 종료 1 이다(WM176). `installed.json` 의 관리자 키 항목에는 지문과 함께 넣은 시각과 만료 시각을 적는다. doctor 는 이 파일(사용자도 읽을 수 있다)에서 만료를 읽는다(WM168).

키 파일(결정 739, 2026-12-15 확정): Windows OpenSSH 는 Administrators 그룹 계정의 키를 `%ProgramData%\ssh\administrators_authorized_keys` 에서만 읽는다. 이 파일은 승격해야 고칠 수 있다. 사용자 파일로 돌리면 그 계정에서 승격 없이 도는 아무 프로세스나 키를 넣어 SSH 로 관리자 전체 토큰을 얻는다(UAC 우회). 오너는 「설치 때 승격 파일에 한 번」 을 골랐다(말 7).

- 관리자가 아닌 계정: 기본 `sshd_config` 가 `.ssh/authorized_keys` 를 읽는다. 승격 없이 도는 워커가 키 한 줄을 넣고 빼고 갱신한다.
- 관리자 계정: 설치기의 승격 단계가 rcm 의 키 한 줄을 `administrators_authorized_keys` 에 넣는다. 그러려면 키가 승격 앞에 있어야 하므로 워커 역할의 설치기는 짝짓기와 SSH 준비 요청(메인의 공개 키 받기)을 승격 단계 앞에 한다. 키 줄에는 `expiry-time` 을 단다(§6 의 18 이 받는다고 재었을 때). 그 뒤의 갱신과 제거는 승격이 필요하므로 워커가 하지 못한다. 워커는 할 일을 기록한다(아래). 제안은 `not_prepared`, `why: admin_keys_need_elevation` 이 된다. 웹과 `rcm doctor` 는 「키를 바꾸려면 설치기를 다시 실행하거나 승격해서 `rcm setup --apply-ssh-key` 를 실행한다」 를 보인다. 떠나기도 키를 바로 지우지 못한다. 떠나기 결과와 doctor 가 「관리자 키 파일의 rcm 줄은 다음 승격 실행 때 지운다」 를 말한다. 그 사이 남은 키는 `expiry-time` 이 있으면 만료로 막힌다. 오너가 이 늦음을 받아들였다. 관리자 키 줄의 만료는 30일이다(결정 747). `EXPIRY_DAYS` 의 7일은 관리자가 아닌 계정에만 쓴다(F74). doctor 는 만료 7일 전부터 「설치기를 다시 실행하면 키를 새로 넣는다」 를 말하고 만료 뒤에는 「관리자 키가 만료되어 SSH 가 닫혔다」 를 말한다(WM168). 측정(§6 의 18)에서 `expiry-time` 을 받지 않으면 이 옵션을 쓰지 않는다. sshd 는 받지 않는 옵션이 든 줄을 통째로 버리기 때문이다. 그때 관리자 키 줄은 만료 없이 다음 승격 실행까지 남고 doctor 가 그렇게 말한다.
- 승격된 쪽에 넘기는 키(RF1): 승격된 단계는 키를 파일에서 읽지 않는다. 설치기는 승격 전에 받은 공개 키 · 메인 주소 · 지문을 4.7 의 인코딩된 명령에 데이터로 담아 넘긴다. 승격된 콘솔은 키를 쓰기 전에 키 지문 · 메인 이름 · 주소 · 계정을 보이고 「이 키를 관리자 키 파일에 넣을까요」 를 묻는다. 기본 답은 예다. 키 줄은 `ssh-ed25519 <base64>` 꼴만 받는다. 줄바꿈 · 옵션 · 따옴표가 있으면 거절한다(WM160). 같은 사용자로 도는 악성 프로그램이 승격 전에 데이터를 바꿀 수 있다는 점은 남는다. 그 프로그램은 사용자가 쓸 수 있는 설치기와 venv 자체도 바꿀 수 있으므로 rcm 이 막을 수 없는 범위다. rcm 의 규칙은 「승격 동의 없이 관리자 권한에 닿는 상시 경로를 만들지 않는다」 이다(§9).
- 할 일 기록: 승격 없는 쪽은 `%LOCALAPPDATA%\rcm\state\ssh-admin-wanted` 에 내용 없는 표시만 남긴다(「바꿀 것이 있다」). 무엇을 넣고 지울지는 승격된 쪽이 그때 메인에서 받은 지금의 키와 `%ProgramData%\rcm\installed.json`(4.5)의 기록으로 정한다. 승격된 쪽은 사용자가 쓸 수 있는 파일의 내용을 믿지 않는다.
- `--apply-ssh-key`(RE2): PR9 가 짓는다. 이 명령을 승격해서 실행하면 메인에서 지금 키를 받아 `administrators_authorized_keys` 의 rcm 줄 하나를 바꾸고 `ssh-admin-wanted` 를 지운다(WM167). 바꾸기 전에 위 「승격된 쪽에 넘기는 키」 와 같은 확인 화면을 보인다. PR6 의 `ssh_offer` 는 키를 갱신하거나 지워야 할 때 `ssh-admin-wanted` 를 쓴다. PR5 의 떠나기는 관리자 계정일 때 이 표시를 쓴다. 표시는 `state\` 에 있어서 워커 폴더 치우기가 지우지 않는다.
- 관리자 판정(F72): `winapi.is_admin_member()` 를 더한다(PR6). 지금 계정의 토큰에 연결된 토큰(`TokenLinkedToken`)이나 그룹 목록에서 `S-1-5-32-544` 가 거부 전용 항목으로라도 있으면 관리자다. `TokenElevation` 으로 판단하지 않는다. 판정이 실패하면 관리자로 본다. 키를 사용자 파일에 써서 조용히 안 되는 일을 막으려는 것이다.

사람이 미리 켠 sshd 나 손댄 `sshd_config` 는 건드리지 않는다. 1.0.0 의 규칙과 같다. 그 경우에도 위의 계정 규칙을 그대로 따른다. 관리자 계정이면 설치기의 승격 단계가 관리자 키 파일에 rcm 의 한 줄만 넣고 sshd 설정은 건드리지 않는다. 측정 결과 `expiry-time` 을 받지 않으면, 관리자 계정의 키 줄은 다음 승격 실행 때까지 남고 doctor 가 그 사실을 말한다(오너가 받아들인 늦음, 말 7).

키 파일의 ACL 도 본다. 사용자 `.ssh\authorized_keys` 에 소유자 · SYSTEM · Administrators 밖의 누군가가 쓸 수 있으면 Windows sshd 는 그 파일을 무시한다. 그때 rcm 은 그 파일에 쓰지 않는다. 제안은 `not_prepared`, `why: keys_file_shared` 다(WM38).

`restrict,pty,expiry-time=…` 옵션과 위 `Include` 의 효과는 이 PC 에 sshd 가 없어 아직 재지 못했다(F28, F31). 그래서 §6 에 측정 단계(18)를 둔다. 오너는 이 PC 에 설치해 재는 데 동의했고 UAC 창은 오너가 승인한다(말 7, Q8 = a). 측정은 물결 2 앞에 끝낸다. PR6 의 키 줄 옵션(`expiry-time`)이 이 측정에 기대기 때문이다. 측정 단계는 `sshd -T -C user=<계정>,host=x,addr=127.0.0.1` 을 돌려 `passwordauthentication no` 와 `authorizedkeysfile` 을 본다. `expiry-time` 을 받지 않으면 만료는 rcm 이 한 시간마다 키를 갱신하거나 제거하는 것으로만 지킨다. 이 말은 관리자가 아닌 계정의 키 줄에만 맞는다. 관리자 계정의 키 줄은 결정 747 을 따른다. 결과는 §13 에 적는다.

이유 어휘(F62)에는 새 낱말 `admin_keys_need_elevation` 과 `keys_file_shared` 를 더하고 `windows` 는 쓰지 않는다. sshd 가 없고 설치하지 않았으면 `sshd_off` 다. 이 집합은 닫혀 있다. 그래서 PR6 은 `core/sshfiles.py` 의 `WHY_FROM_SUB`, `web/app.js` 의 매핑, `web/i18n.js` 의 EN · KO `devices.ssh.*` 키, `doctor.py` 의 `ssh` 줄, M10 의 문서 · 어휘 시험을 같이 고친다. 메인이 1.1.0 이고 서브워커가 1.0.x 이면 옛 낱말 `windows` 가 올 수 있다. 그래서 메인은 `windows` 를 계속 받아 `sshd_off` 와 같이 보인다. 옛 낱말은 받는 쪽에서만 남긴다.

설치기는 OpenSSH 서버 기능이 만드는 `OpenSSH-Server-In-TCP` 규칙의 프로필을 같은 승격 안에서 Private 과 Domain 으로 좁힌다(WM104).

일은 둘로 나뉜다. PR6 은 키 파일과 `device_ssh` 와 이유 어휘와 계정 규칙을 짓는다. sshd 설치, `rcm.conf` 쓰기, 다시 띄우기, 관리자 키 파일에 한 줄 넣기는 설치기를 짓는 PR9 가 한다(4.7). WM34 · WM105 · WM115 · WM155 · WM156 은 PR9 몫이고 WM91 · WM114 · WM152 는 PR6 몫이다.

rcm 은 sshd 를 지우지 않는다. 설치기의 `-Uninstall` 은 rcm 이 설치한 sshd 일 때만 「OpenSSH 서버도 지울까요」 를 묻는다. 기본 답은 아니오다(WM100). 지우지 않으면 `rcm.conf` 와 Include 줄은 남긴다. 그래서 서버는 키 전용으로 남는다.

### 4.5 서비스, 작업 스케줄러(PR7, 결정 717 · 718 · 740 · 746)

서비스는 작업 스케줄러로 등록한다. 로그인하지 않아도 부팅 때 뜬다. 지킴이 `worker_keeper` 는 지금 `cli worker --config` 로 고정돼 있다(F24). 이를 역할 인자 `--role serve|worker` 를 받게 일반화한다. 서버 지킴이는 띄운 `rcm serve` 가 죽으면 10초 뒤 다시 띄우고 종료 코드가 0 이면 다시 띄우지 않는다(WM41). 서버의 로그 `server.log` 는 4.9 가 정한 로그 자리에 쓰고 10 MB 에서 회전한다. 워커와 같은 규칙이다.

작업은 메인용 `rcm-server` 와 워커용 작업이 있다. `rcm-server` 는 맥의 서비스 라벨 `com.remote-ci-monitor.server` 와 같은 이름이다. 워커용 작업은 지금 그대로다. coordinator-worker 역할은 작업 두 개를 등록한다. 맥의 서비스 둘과 같다. XML 은 `task_xml` 을 그대로 쓴다. S4U, LeastPrivilege, BootTrigger, RegistrationTrigger, RestartOnFailure 가 든다. 설명 글만 역할별로 다르다.

`install.register_service`, `restart_service`, `remove_service` 에 TASK 갈래를 더한다. 등록은 `schtasks /Create /XML` 로 하고 승격이 한 번 든다. 재시작은 `/End` 다음 `/Run` 이며 승격 없이 먼저 해 본다. 제거는 `/Delete` 다. 남이 만든 작업이나 내용이 다른 작업은 덮어쓰지 않는다. M5y 의 규칙이다. 다만 작업의 작성자, 프로그램(rcm 의 `pythonw.exe` 와 지킴이), 계정이 rcm 의 것과 같고 인자(`--config` 등)만 다르면 rcm 의 작업으로 보고 바꿀 수 있다(RC15). 4.9 의 옮기기와 업그레이드가 이 예외를 쓴다. 그 밖에 내용이 다르면 지금처럼 덮지 않는다. `rcm setup --role coordinator|coordinator-worker` 는 Windows 에서 설정과 작업 파일을 쓰게 한다. 그러려면 F2 의 관문을 빼고 `_refused_on_windows` 에 남은 `init worker --service-file` 항목도 뺀다(4.1). `rcm setup` 에는 지금 승격 길이 없다(F64). PR7 이 `winapi.run_elevated` 로 승격 한 번을 더해 작업 등록, 방화벽, 망 범주 바꾸기를 한다. 남이 만든 작업이나 내용이 다른 작업을 만나거나 UAC 에서 「아니요」를 누르면 `rcm setup` 도 설치기처럼 종료 1(다시 실행)로 끝나고 아무것도 바꾸지 않는다. 3판에 적은 「`rcm setup` 은 2」 는 근거 코드가 없어 버린다.

메인 역할이면 방화벽 규칙도 같은 승격 안에서 만든다(결정 718). 규칙은 프로그램이 아니라 포트와 프로토콜로 만든다. `netsh` 가 아니라 PowerShell `New-NetFirewallRule` 로 TCP `<port>` 규칙과 UDP 5353 규칙을 만들고 고유 `-Name`(`rcm-tcp-<port>`, `rcm-mdns`)과 표시 이름(`rcm <port>`, `rcm mdns`)을 준다. 프로필은 Private 과 Domain 이다. 원격 주소 범위는 두지 않는다. Tailscale 의 100.x 에서 맥이 닿아야 하는데 `localsubnet` 은 그것을 막기 때문이다. 만든 규칙의 `-Name` 은 `installed.json`(아래)에 적는다. 표시 이름이 같아도 기록에 없는 규칙은 남의 것으로 보고 건드리지 않는다. 같은 `-Name` 의 규칙이 이미 있을 때는 아래 「이미 있음」 을 따른다. 포트를 바꾸면 같은 승격 안에서 기록의 옛 규칙을 지우고 새 규칙을 만든다. 지우기는 `Remove-NetFirewallRule -Name <기록의 이름>` 이다. 망 범주 질문에 어떻게 답하든 규칙은 늘 만든다. 규칙이 Python 경로에 묶이지 않으므로 업그레이드로 Python 경로가 바뀌어도 그대로 닿는다(WM108).

범주 질문은 역할이 메인으로 정해진 뒤에만 한다(결정 740, Q3 = a). 찾기 앞에서는 묻지 않고 아무것도 바꾸지 않는다. 워커 역할은 범주를 바꾸지 않는다. 지금 메인이 쓸 LAN 인터페이스(4.6 에서 센 것)가 Public 이면, 또는 `revert-wanted` 가 있고, `installed.json` 에 기록된 인터페이스 GUID 가 메인이 쓸 그 인터페이스이며, 그 프로필의 지금 범주가 기록의 「바꾼 뒤 범주」 라서 되돌리면 Public 이 되면 「이 네트워크를 개인으로 바꿀까요」 를 한 번 묻는다. 예라고 답하면 같은 승격 안에서 PowerShell `Set-NetConnectionProfile` 로 범주를 Private 으로 바꾼다. 프로필은 승격된 쪽이 인터페이스 GUID 로 다시 찾는다(아래 「값 넘기기」). 그리고 `installed.json` 에 인터페이스 GUID, 프로필 이름, 바꾸기 전 범주, 바꾼 뒤 범주를 적는다. 되돌릴 때는 적은 인터페이스 GUID 와 프로필 이름으로 찾고 그 프로필의 범주가 아직 「바꾼 뒤 범주」일 때만 옛 범주로 돌린다. 인터페이스 색인으로는 찾지 않는다. 재부팅하거나 다른 망에 붙으면 색인이 바뀌기 때문이다. 아니요라고 답하면 범주는 그대로 두고 요약에 「다른 컴퓨터가 못 닿을 수 있다」를 적는다.

메인 역할을 내려놓을 때 하는 규칙 지우기와 범주 되돌리기에는 승격이 든다. 설치기의 `-Uninstall` 과 `rcm setup` 은 승격 안에서 한다(PR9 · PR7). 메인 교체의 은퇴는 승격 없이 도는 서버와 도우미가 하므로 그 자리에서는 하지 못한다. 그때는 `%LOCALAPPDATA%\rcm\state\revert-wanted` 에 내용 없는 표시만 남긴다. 은퇴 결과와 `rcm doctor` 는 「방화벽 규칙과 망 범주는 그대로다. 승격해서 `rcm setup --revert-network` 을 실행하거나 설치기를 다시 실행하면 되돌린다」 를 말한다. 되돌렸다고는 말하지 않는다(WM99). 다음 승격 실행(설치기, `rcm setup`)이 이 표시를 보고 `installed.json` 대로 되돌린다(WM126). 일은 셋으로 나뉜다(RC12). PR7 이 `installed.json` 의 모양과 읽는 쪽, `--revert-network`, `revert-wanted` 를 짓는다. PR8 은 은퇴 때 `become.py` 에서 `revert-wanted` 표시를 쓰기만 한다. PR9 의 설치기는 다시 실행될 때 이 표시를 보고 같은 승격 안에서 되돌린다(WM142).

승격된 쪽이 따르는 기록은 `%ProgramData%\rcm\installed.json` 하나다(결정 746, RD1 · RC4). 승격된 단계만 이 파일을 쓴다. 폴더와 파일의 ACL 은 SYSTEM 과 Administrators 에게 모든 권한을, Users 에게 읽기와 실행만 주고 상속은 끊는다. 그래서 승격 없는 설치기와 doctor 가 `installed.json` 과 `last-elevated.json` 을 읽을 수 있다(WM185). 이 파일에는 rcm 이 만든 방화벽 규칙의 `-Name`, rcm 이 바꾼 망 범주(인터페이스 GUID · 프로필 이름 · 전후 범주), rcm 이 sshd 를 설치했는지, 관리자 키 파일에 넣은 rcm 줄의 지문을 적는다. 4판이 사용자 자리(`%LOCALAPPDATA%\rcm\state\`)에 두던 방화벽 기록과 망 범주 기록은 없앤다. 승격 없는 쪽(은퇴하는 서버와 도우미, 워커)은 `revert-wanted` 와 `ssh-admin-wanted` 같은 내용 없는 표시만 쓴다. 승격된 쪽은 표시가 있으면 `installed.json` 과 지금 시스템을 다시 읽어 할 일을 정한다. 사람이 직접 실행하는 `rcm setup --revert-network` 와 `--apply-ssh-key` 는 `installed.json` 에 적힌 워커 계정 SID(설치기가 처음 승격할 때 적는다)와 승격된 토큰의 사용자 SID 를 맨 먼저 비교한다. 기록이나 SID 가 없으면 아무것도 바꾸지 않고 「run the Windows installer first」 를 찍고 종료 1 이다. 설치기도 기록된 SID 와 다른 계정이면 승격 단계에서 거절한다(한 PC 에 rcm 워커 계정은 하나). 다르면(표준 사용자가 다른 관리자 자격으로 승격) 「run this from the account that runs the rcm worker」 를 찍고 종료 1 이다(WM178). 기록의 규칙 이름은 와일드카드 없이 `rcm-tcp-<port>` 나 `rcm-mdns` 여야 한다. `<port>` 는 1~65535 정수인지 검증한다(WM170). 승격된 쪽은 규칙을 지우기 전에 `Get-NetFirewallRule -Name` 으로 그 규칙의 방향, 동작, 프로토콜, 포트, 표시 이름이 rcm 이 만든 것과 같은지 본다. 다르면 지우지 않고 한 줄을 말한다(WM138 · WM139). 승격 단계는 `%ProgramData%\rcm` 을 직접 만들고 보호된 DACL 을 준다. 쓰기는 SYSTEM 과 Administrators 에게만 주고 상속은 끊는다. 폴더가 이미 있으면 소유자가 SYSTEM 이나 Administrators 인지, 재분석 지점이 아닌지, 다른 쓰기 권한이 없는지 본다. 하나라도 아니면 그 폴더를 옆에 `rcm.untrusted-<시각>` 이라는 이름으로 옮겨 두고 새로 만든다(WM161). 옆으로 옮기지 못하면 아무것도 쓰지 않고 종료 1 이다(WM186). `installed.json` 은 기계 전체 뮤텍스 `Global\rcm-programdata` 를 읽고 고치고 바꾸는 동안만 쥔 채 고친다. 30초 안에 못 쥐면 그 이름을 말하고 종료 1 이다. 버려진 뮤텍스(쥔 프로세스가 죽음)는 쥔 것으로 보고 파일을 다시 읽는다. 뮤텍스를 열 때 접근이 거부되면 그 이름을 말하고 종료 1 이다. 승격된 쪽이 뮤텍스를 처음 만들 때는 SYSTEM 과 Administrators 만 쥘 수 있는 DACL 을 준다. 읽기만 하는 쪽(승격 없는 설치기, doctor)은 뮤텍스를 쥐지 않고, 읽을 수 없으면 한 번 다시 읽는다. `last-elevated.json` 을 읽을 수 없으면 「result unknown」 이다. PR9 의 `elevated.ps1` 도 PR7 이 짓는 같은 뮤텍스 도우미를 쓴다(WM183). 쓸 때는 임시 파일에 쓴 뒤 바꾼다. 다른 사용자의 설치기가 동시에 돌아도 고친 것을 잃지 않는다.

- 「이미 있음」(RD11 · RC5): 규칙을 만들기 전에 `installed.json` 에 의도를 먼저 적는다. `New-NetFirewallRule` 이 같은 `-Name` 때문에 실패하면 그 규칙을 읽는다. rcm 이 만들 것과 속성이 같으면 받아들여 기록에 넣는다. 다르면 충돌로 말하고 바꾸지 않는다(WM153). 충돌이나 실패로 규칙을 만들지 않으면 먼저 적은 의도 항목을 지운다(WM170).
- 승격된 단계의 순서와 실패(RD11): `revert-wanted` 되돌리기, 작업, 방화벽, 망 범주, sshd, 관리자 키 순으로 하고 처음 실패에서 멈춘다. 한 일과 못 한 일을 요약에 적고 종료 1 로 끝난다. 다시 실행하면 이미 된 일은 건너뛰므로 결과가 같다(WM154).
- 값 넘기기(RD2): 승격된 단계에 이름이나 경로 같은 값을 명령 줄 글로 넘기지 않는다. 스크립트와 데이터는 4.7 의 `-EncodedCommand` 안에 담아 넘기고 파일을 거치지 않는다. 승격된 쪽은 데이터의 꼴을 검증한다. 망 프로필은 승격된 쪽 안에서 인터페이스 GUID 로 `Get-NetConnectionProfile` 을 다시 읽어 찾는다. 찾은 프로필이 정확히 하나일 때만 바꾼다. 질문할 때 본 프로필과 바꿀 때의 프로필이 다르면(GUID 나 이름이 다름) 바꾸지 않는다. 프로필 이름은 Wi-Fi SSID 라서 주변 기기가 정할 수 있다. 그래서 비교에만 쓰고 명령에 끼워 넣지 않는다(WM140).

워커 역할은 `rcm <port>` 와 `rcm mdns` 규칙을 만들지 않는다. 들어오는 연결이 없기 때문이다. sshd 의 규칙은 4.4 가 다룬다.

종료 코드 표는 바뀌지 않는다. 남이 만든 작업이나 내용이 다른 작업을 만나거나 UAC 에서 「아니요」를 누르면 설치기와 `rcm setup` 모두 1(다시 실행)로 끝난다. 승격된 창에서 설치기를 실행하면 2 로 끝난다(F54).

### 4.6 첫 컴퓨터가 메인, 메인 교체(PR8, 결정 720 · 721 · 742)

`first_role_proposal` 은 같은 망에서 찾은 메인이 0대이고 Windows 이면 지금 `windows_none` 을 돌려준다(F3). PR8 은 win32 만 바꾼다. cygwin 과 msys 는 `other_none` 이다(F58). win32 에서 0대를 「메인 없음」으로 읽는 조건은 셋이고 셋 다 맞아야 한다(결정 742).

1. 찾기가 오류 없이 끝났다. Windows 에서는 인터페이스마다 보낸 질의의 결과만 본다. `_send_query` 의 루프백 갈래(`legs["loopback"]`)가 실패해도 오류로 치지 않는다(WM163). 같은 PC 에서 이미 도는 rcm 서버는 4.1 의 배타 바인드 판정(8787)과 `/api/health` 로 따로 알아본다.
2. 켜져 있고 IPv4 주소가 있으며 루프백이 아닌 인터페이스는 모두 「센다」 또는 「뺀다(이유)」 로 갈린다. 빼는 것은 InterfaceType 이 53(가상)이나 131(터널)인 것과 연결 프로필도 기본 게이트웨이도 없는 것(WSL 의 `vEthernet`, F61)이다. 기본 게이트웨이가 있는데 연결 프로필이 없는(아직 「식별 중」) 인터페이스가 하나라도 있으면 조건이 깨진다. 센 인터페이스가 하나 이상이고 모두 Private 이거나 Domain 이어야 한다. 센 인터페이스는 모두 찾기가 질의를 보낸 인터페이스여야 한다(`IP_MULTICAST_IF`, 4.1). 질의를 보낸 목록에 없는 센 인터페이스가 있으면 `windows_unsure` 다(WM163).
3. 센 인터페이스의 프로필마다 (가)나 (나)가 맞다. (가) 방화벽이 꺼져 있다. (나) `AllowInboundRules` 가 `False` 가 아니고(「들어오는 연결 모두 차단」 이 꺼짐), `AllowUnicastResponseToMulticast` 가 허용(`True` 또는 `NotConfigured`)이고 UDP 들어옴을 막는 켜진 차단 규칙 가운데 rcm 의 Python(`pythonw.exe` · `python.exe` 의 판 폴더 경로) · 모든 프로그램 · 그 프로필에 걸리는 것이 없다(F66 · F67). 값은 `-PolicyStore ActiveStore` 로 읽는다. 그룹 정책과 MDM 이 합쳐진 실제 값이다. 제3자 방화벽이 켜져 있거나(`Get-CimInstance -Namespace root/SecurityCenter2 FirewallProduct` 에 Windows 방화벽 밖의 제품이 있음) 값을 판단할 수 없으면 `windows_unsure` 다(WM162). 4판의 「제3자 방화벽 · 그룹 정책 때문에 판단할 수 없으면 `windows_unsure`」 를 되살린 것이다. 찾기의 답은 임시 포트로 오는 유니캐스트 응답이므로 5353 들어옴 규칙은 보지 않는다. Windows 기본 mDNS 규칙은 `dnscache` 서비스에 묶여 있어 Python 에 답을 들이지 않는다(F66).

조회는 PowerShell 한 번으로 한다. `Get-NetAdapter` · `Get-NetIPConfiguration` · `Get-NetConnectionProfile` · `Get-NetFirewallProfile` 의 결과를 `InterfaceGuid` 로 묶는다. 묶은 결과는 `@(...)` 와 `ConvertTo-Json -Compress -Depth 4` 로 UTF-8 파일에 쓰고 Python 이 그 파일을 읽는다. `netsh` 가 찍는 지역화된 글은 읽지 않는다. 열거형은 정수로 올 수 있으니 정수와 이름을 둘 다 읽는다. 결과가 하나면 객체로, 없으면 빈 값으로 오는 것도 다룬다. 한국어 별칭(`이더넷`)을 담은 시험 자료를 둔다. 조회가 실패하거나 결과를 읽을 수 없거나 모르는 값이 오면 `windows_unsure` 다. 조건이 하나라도 맞지 않으면 새 종류 `windows_unsure` 를 돌려주고 묻는다. 기본 답은 「이 컴퓨터를 메인으로」다. 셋 다 맞으면 다른 OS 와 같이 `none_seen`, 곧 coordinator-worker 다. 4.5 의 Public 질문은 찾기 앞이 아니라 역할이 메인으로 정해진 뒤에 한다. `windows_none` 상수와 `WINDOWS_MAIN_LINE` 은 지운다. 8787 이 비었는지는 4.1 의 배타 바인드 위에서 판단한다.

메인 교체에서는 `become` 의 `target_windows` 거절을 뺀다(F4). 짝지은 Python 워커인 Windows 컴퓨터가 맥 메인을 넘겨받는다. 반대로 Windows 메인은 맥 워커에게 메인을 넘긴다. `become.py` 의 파일 쓰기와 서비스 등록은 4.1 과 4.5 의 Windows 갈래를 쓴다. 은퇴한 옛 메인이 Windows 이면 그 작업을 `remove_service` 로 지운다. 방화벽 규칙과 망 범주 되돌리기는 4.5 의 `revert-wanted` 갈래를 따른다. PR8 은 은퇴 때 그 표시를 쓰기만 한다.

합치기(`POST /api/merge`)와 신원 충돌 판정은 운영체제와 상관없다. 신원 충돌은 같은 `data_dir` 을 복사했을 때 일어난다. Windows 메인에서도 같은 시험이 돈다.

PR8 은 PR7 이 합쳐진 뒤에 시작한다(물결 3b).

### 4.7 설치기(PR9, 결정 723 · 727 · 732 · 736)

`rcm-native-worker.ps1` 과 `.cmd` 의 이름을 `rcm-install-windows.ps1` 과 `.cmd` 로 바꾼다. 옛 이름은 새 것을 부르는 한 줄로 남긴다. 옛 이름은 문서, 시험, `scripts/mutcheck.py` 도 쓰고 있어서 이 PR 이 그것들을 같이 고친다(F57). 설치기는 역할을 받는다. 인자가 없으면 같은 망에서 메인을 찾는다. 0대면 coordinator-worker 가 되고 1대 이상이면 워커가 된다. Windows 에서 0대로 읽는 조건은 4.6 을 따른다. 1.0.0 의 `rcm-install.sh` 와 같은 규칙이다. 역할을 직접 정하려면 `-Role coordinator|coordinator-worker|worker` 를 쓴다.

승격은 한 번이다. 작업 등록과 방화벽을 하나의 승격된 단계에서 한다. 망 범주 바꾸기(4.5)도 같은 단계에 든다. Q2 = a 에 따라 sshd 설치와 `rcm.conf` 쓰기(4.4)도 같은 단계에 든다. 관리자 계정이면 `administrators_authorized_keys` 에 rcm 의 키 한 줄을 넣는 일(4.4)도 같은 단계에 든다. `revert-wanted` 표시가 있으면 같은 단계에서 되돌리고 표시를 지운다(4.5, WM142). 단계의 순서와 실패 처리는 4.5 를 따른다. rcm 의 UAC 창은 한 번 뜬다(WM92). 4.11 의 도구는 이 단계에 들지 않는다. VS 빌드 도구를 고르면 그 설치기가 스스로 UAC 를 하나 더 띄울 수 있다.

설치기는 승격 없이 돌고 승격된 자식 하나(UAC 한 번)를 띄운다. 승격된 자식은 `powershell -EncodedCommand` 로 띄운다. 인코딩된 명령에는 짧은 시작 스크립트, 데이터(경로, 포트, 키, 인터페이스 GUID), 본 스크립트의 SHA-256 을 담는다. 본 스크립트는 판 폴더의 `elevated.ps1` 이고, 시작 스크립트는 그 파일을 메모리로 읽어 해시가 같을 때만 실행한다. 다르면 아무것도 하지 않고 종료 1 이다. 그래서 동의와 실행 사이에 내용을 바꿔치기할 수 없다(WM159). 설치기는 UAC 전에 인코딩된 명령의 길이를 재어 30,000 자를 넘으면 승격하지 않고 그 사실을 한 줄로 찍고 종료 1 이다(WM175). 자식은 결과(한 일, 못 한 일, 이유)를 `%ProgramData%\rcm\last-elevated.json` 에 쓰고 종료 코드로도 알린다. 설치기는 실행마다 새 실행 id 를 데이터에 담고, 자식은 그 id 를 결과 파일에 적는다. 설치기는 id 가 같은 파일만 요약에 싣는다. 다르거나 없으면 「result unknown」 과 종료 코드만 말한다. 종료 코드가 0 이 아니면 파일이 무엇을 말하든 성공으로 보이지 않는다(WM180). 해시는 설치기가 실행 때 판 폴더의 `elevated.ps1` 의 바이트로 잰다. 자식은 그 파일을 한 번만 바이트로 읽어 해시를 맞추고, 같은 바이트를 UTF-8 로 풀어 실행한다. `elevated.ps1` 은 BOM 없이 배포하고, 해시를 맞춘 뒤 앞에 BOM 이 있으면 떼고 푼다. 경로를 다시 읽지 않는다(WM184). 길이는 `powershell` 뒤에 붙는 인자 문자열 전체로 잰다. 이 해시는 설치를 시작한 뒤 파일이 바뀌지 않았다는 것만 보인다. 그 전에 바뀐 경우는 §9 가 받아들인 범위다. 경로는 설치기가 승격 전에 푼 절대 경로를 넘긴다. 그래서 표준 사용자가 다른 관리자 계정의 자격으로 승격해도 옮기기와 작업은 설치기를 띄운 사용자의 프로필을 다룬다.

| 순서 | 무엇 | 누가 | 쥐는 것 |
|---|---|---|---|
| 1 | 설치기 전체 잠금 `Global\rcm-installer-<사용자 SID>`. 못 쥐면 「another rcm installer is running」 을 찍고 종료 1. 이 잠금을 쥔 뒤에야 무엇이든 쓴다 | 설치기 | 뮤텍스(끝까지) |
| 2 | 판 폴더 설치, 역할 정하기(4.6) | 설치기 | 뮤텍스 |
| 3 | 워커 역할이면 짝짓기와 SSH 준비 요청(메인 공개 키 받기). coordinator-worker 와 메인은 건너뜀. 새 뿌리에 `phase: "moving"` 인 `.moving.json` 이 있으면(옮기다 멈춘 PC) 짝짓기는 4 가 끝난 뒤로 미룬다. 짝짓기는 `rcm` CLI 를 거치지 않고 설치기의 함수로 한다 | 설치기 | 뮤텍스 |
| 4 | 승격된 자식: 업그레이드면 큐 멈춤과 잡 기다림(아래 제자리 업그레이드) → 4.9 의 옮기기(필요하면) → `revert-wanted` 되돌리기 → 작업 등록 → 방화벽 → 망 범주 → sshd → 관리자 키 | 승격된 자식 | 설정 잠금 · 세션 잠금(옮기기 동안, 자식이 직접 쥠) |
| 5 | 승격된 자식이 끝을 알리면 작업 시작 확인, `/api/health` | 설치기 | — |
| 6 | 짝지은 뒤 도구 목록을 받아 승격 없이 설치(4.11) | 설치기 | — |

4 에서 처음 실패하면 자식은 멈추고 한 일과 못 한 일을 설치기에 돌려준다. 다시 실행하면 이미 된 일은 건너뛴다. 업그레이드와 옮기기가 같은 실행에 있어도 UAC 는 한 번이다(WM92 를 업그레이드에도 적용한다). 짝짓기(3)는 옮기기보다 앞이므로 그 단계가 쓰는 설정과 토큰은 옛 자리에 쓰이고 옮기기가 함께 옮긴다. 옛 자리가 없는 새 PC 면 3 이 처음부터 새 자리에 쓴다. 옮기다 멈춘 PC 에서 미룬 짝짓기는 4 뒤에 새 자리에 쓴다.

판 폴더, 곧 판마다 따로 두는 폴더는 `%LOCALAPPDATA%\Programs\rcm\versions\<ver>\venv` 다. 작업 XML 은 그 판의 `pythonw.exe` 를 가리킨다. 심링크는 쓰지 않는다. 옛 단일 `venv` 설치는 첫 실행에서 판 폴더로 옮긴다. 판 폴더는 쓰는 판과 바로 앞 판만 남긴다(1.0.0 의 `prune_versions` 와 같다). 되돌리기 대상은 바로 앞 판이다.

Windows 메인의 제자리 업그레이드는 새 판의 ps1 을 다시 실행하는 것이다. 순서는 1.0.0 과 같다. 먼저 짧은 관리자 토큰을 만든다. 다음으로 큐를 일시정지한다. 사람이 멈춘 것이 아닐 때만 한다. 도는 잡과 `irreversible` 잡이 끝나기를 기다린 뒤 작업을 `/End` 로 멈춘다. XML 을 새 판으로 바꿔 등록하고 시작한다. `/api/health` 가 새 판을 말할 때까지 60초를 기다린다. 그다음 큐를 다시 풀고 토큰을 폐기한다. 일지 `upgrade.json` 과 단계 이름은 1.0.0 그대로다. 새 판이 뜨지 않으면 DB 헤더가 같을 때 스스로 옛 판으로 돌아간다. 헤더가 다르면 사용자에게 묻는다.

메인 역할이면 macOS arm64 워커용 `rcmw` 를 릴리스에서 받아 `SHA256SUMS` 로 확인하고 `worker_binaries_dir` 에 둔다. 1.0.0 이 하는 일과 같다. 받을 대상에 Windows 용 `x86_64-pc-windows-msvc/rcmw.exe` 가 더해진다(R3, 4.10). ps1 과 cmd 의 판 고정은 1.1.0 릴리스 커밋이 올린다(결정 727).

경로는 4.9 를 따른다(결정 731). 옛 자리가 있고 새 자리가 없으면 설치기가 4.9 의 0 ~ 8 로 옮기고 부팅 작업의 `--config` 도 새 경로로 바꾼다(결정 732, WM67). 옮기기는 설치기만 하고 PR9 가 짓는다. PR3 이 짓는 것은 런타임이 자리를 고르는 코드다.

처음 설치할 때 없는 필수 항목을 설치하는 일(4.11, 결정 736)도 이 설치기가 한다.

### 4.8 문서와 릴리스(PR10)

PR10 이 문서를 고친다. 고칠 곳은 README 와 README.ko 의 「빌드 머신은 macOS 나 Linux」 문장, `docs/usage*.md` 의 Windows 절, `docs/commands*.md` 의 거절 목록, `PLAN.md` 의 19, 40, 684, 688 줄, CHANGELOG 의 `[Unreleased]` 다. `docs/operating.md` 의 158 줄과 2663 줄은 조사 목록(§3) 밖에 있다. 그런 곳은 PR10 의 build-lead 가 grep 으로 모두 찾는다. 경로는 OS 별로 적는다(4.9). `PLAN.md` 의 구조 목록에는 `src/remote_ci_monitor/paths.py` 도 더한다(4.9).

실기 보고서는 `docs/acceptance/reports/<날짜>-m14-acceptance.md` 에 쓴다. 그다음 통합 브랜치를 dev 로 들이고(Q4 = a) `release/v1.1.0` 을 만든다.

### 4.9 Windows 경로(PR3 · PR9, 결정 731 · 732 · 744)

오너는 Q6 에서 Windows 의 기본 자리를 `%LOCALAPPDATA%\rcm` 으로 옮기기로 했다(말 5). 지금 Windows 의 워커와 클라이언트는 `%USERPROFILE%` 아래에 설정 `~/.config/rcm`, 워커 데이터 `~/.local/share/rcm-worker`, 제출 기록 `~/.local/state/rcm`, 따라가기 캐시 `~/.cache/rcm` 을 쓴다(F51). 이 선택은 기존 Windows 워커를 옮기는 단계를 늘리고 문서를 OS 별로 가른다.

새 모듈 `paths.py` 하나가 OS 별 기본 자리를 정한다. 환경을 읽으므로 `core/` 가 아니라 `src/remote_ci_monitor/paths.py` 에 둔다. `PLAN.md` 의 구조 목록에는 PR10 이 이 파일을 더한다. macOS 와 Linux 는 지금 값 그대로여서 경로가 같다. Windows 의 새 자리를 아래에 적는다.

- 설정: `%LOCALAPPDATA%\rcm\config\` 에 `server.toml`, `worker.toml`, `client.toml` 을 둔다.
- 서버 데이터: `%LOCALAPPDATA%\rcm\data\`
- 워커 데이터: `%LOCALAPPDATA%\rcm\worker\`
- 상태(제출 기록 등): `%LOCALAPPDATA%\rcm\state\`
- 캐시(따라가기와 `rcmw`): `%LOCALAPPDATA%\rcm\cache\`
- 로그: `%LOCALAPPDATA%\rcm\logs\`
- 설치: `%LOCALAPPDATA%\Programs\rcm\`. 지금 그대로다.

사람이 `--config`, `--data-dir`, `data_dir =`, `XDG_*`, `RCM_*` 로 자리를 준 경우에는 그 값이 이기고 아무것도 옮기지 않는다.

런타임은 파일을 옮기지 않는다(결정 732). Windows 에서 `paths.py` 는 자리를 이 순서로 고른다. 사람이 준 자리가 있으면 그 자리다. 없으면 새 배치(`%LOCALAPPDATA%\rcm\...`)에 그 파일이 있는지 본다. 있으면 새 배치를 쓴다. 새 배치에는 없고 옛 배치에만 있으면 옛 배치를 쓰고 한 줄을 안내한다(「run the Windows installer again to move rcm's files to %LOCALAPPDATA%\rcm」). 새 배치와 옛 배치에 둘 다 있으면 새 배치를 쓰고 옛 경로를 말하는 경고를 한 줄 낸다(WM68). 둘 다 없으면 새 배치다. 그래서 1.1.0 으로 따라간 워커는 옛 자리를 그대로 쓰며 돈다(WM107).

옮기기는 설치기만 한다(PR9, 결정 744). 4.7 의 4 에서 승격된 자식이 아래 순서로 한다.

0. 미리 본다. 옛 뿌리(`%USERPROFILE%`)와 새 뿌리(`%LOCALAPPDATA%`)가 다른 볼륨이면 옮기지 않는다. `winfiles.rename` 은 복사하지 않기 때문이다. 그때는 옛 배치를 그대로 쓰고 이유를 한 줄 찍는다. 설정 파일(`worker.toml`, `server.toml`, `client.toml`)에 사람이 적은 경로(`data_dir`, `worker_binaries_dir`, `token_file` 등)가 옛 뿌리 안을 가리키면 그 경로가 가리키는 이름은 옮기지 않고 키 이름을 한 줄로 말한다. 나머지는 옮긴다. 설정 내용은 고쳐 쓰지 않는다. 설치기 전체 잠금(뮤텍스)은 4.7 의 1 이 이미 쥐었다.
1. `.moving.json` 이 이미 있으면 그 파일에 적힌 작업 상태를 쓴다. 지금 시스템에서 다시 적지 않는다. 없으면 작업의 지금 상태(켜짐 · 꺼짐), 옮길 이름 목록, `phase: "waiting"` 을 적어 새 뿌리에 만든다. 런타임은 `waiting` 을 「옮기는 중」 으로 보지 않는다. 2 에서 작업을 멈춘 뒤에 `phase` 를 `"moving"` 으로 바꾼다. 이어 하는 실행이 `waiting` 을 보면 2 부터 다시 한다. `.moving.json` 은 임시 파일에 쓴 뒤 `os.replace` 로 바꾼다. 이번 실행의 시작 때 작업 상태도 따로 기억한다. 이름은 닫힌 목록(설정 · 데이터 · 상태 · 캐시 · 로그의 정해진 이름)에서만 받고 작업 이름은 rcm 의 두 작업 이름에서만 받는다. 목록 밖의 값이나 `..`, 절대 경로가 있으면 그 파일을 믿지 않는다(아래 「읽을 수 없음」).
2. 워커가 잡을 돌리는 중이면 끝나기를 기다린다. 「잡을 돌리는 중」 은 두 쪽에서 본다. 메인 쪽은 워커 토큰을 Bearer 로 `GET /api/status` 를 불러 `server.workers` 가운데 `worker` 가 이 워커의 등록 이름인 레인을 본다(`server.py:7640-7643`, `core/model.py:745-751`). 그 레인이 모두 `idle` 이어야 쉼이다. 레인이 없거나, `idle` 이 아닌 상태(`busy`, `down`, `held`, `unknown`)이거나, HTTP 오류 · 시한 초과 · 읽을 수 없는 몸통이면 쉬지 않는 것으로 본다. 프로세스 쪽은 작업 스케줄러의 실행 중 인스턴스(`IRunningTask.EnginePID`)로 워커 프로세스를 찾고 그 아래 자식 프로세스가 있으면 돌리는 중이다. 찾지 못하면 쉬지 않는 것으로 본다. 두 쪽 모두 쉼을 말하면 곧바로 워커 작업을 같은 승격 안에서 `schtasks /Change /DISABLE` 다음 `/End` 로 멈춘다. 2초는 기다림이 아니라 넘으면 다시 확인하는 시한이다. 이어 하는 실행에서 작업이 이미 꺼져 있고 워커가 돌지 않으면 기다리지 않는다. 30분을 기다려도 쉬지 않으면 옮기지 않는다. 이번에 만든 `.moving.json` 을 지우고 「this worker is running a job; run the installer again later」 를 찍고 종료 1 이다. 쉬는 것을 본 뒤 `/End` 까지의 짧은 사이에 메인이 새 잡을 줄 수 있다. 잡이 밀려 있으면 워커는 끝나자마자 다음 잡을 받으므로 이 사이는 늘 생길 수 있다. 그 잡은 1.0.0 의 `lost` 규칙으로 처리된다(§9). 30분 동안 한 번도 쉼을 보지 못하면 위처럼 종료 1 이다. 1.0.x 의 Windows 는 워커만 있었으므로 옛 배치에는 서버 작업이 없다. 서버 작업이 있는 PC(1.1.0 이후)는 이미 새 배치라 옮기지 않는다. 업그레이드면 이 단계 전에 4.7 의 잡 기다림이 끝나 있다(WM187).
3. 설정 잠금과 워커 세션 잠금을 쥔다. 쥔 채로 6 까지 간다. 못 쥐면 이번 실행이 1 에서 만든 `.moving.json` 만 지우고 작업을 이번 실행의 시작 때 상태로 되돌린 뒤 종료 1(다시 실행)로 끝난다. 이어 하는 실행이면 작업은 꺼진 채 그대로 둔다.
4. 이름마다 이렇게 한다. 옛 자리에만 있으면 `winfiles.rename` 으로 옮긴다. 새 자리에만 있으면 이미 옮긴 것으로 친다. 둘 다 없으면 「없음」 으로 적고 넘어간다. 둘 다 있으면 둘을 말하고 종료 1 로 멈춘다. 한 이름을 처리할 때마다 `.moving.json` 을 원자적으로 줄인다. rename 이 재시도 뒤에도 실패하면 멈춘다. 이때는 작업을 꺼 둔 채로 둔다. 반쯤 옮긴 상태에서 워커가 뜨면 바로 종료 1 로 되풀이되기 때문이다. `.moving.json` 은 남기고 종료 1 로 끝난다. 요약과 `rcm doctor` 는 「설치기를 다시 실행하면 이어서 옮긴다」 를 말한다.
5. 작업 XML 을 새 `--config` 로 바꿔 `<Enabled>false</Enabled>`, 곧 꺼진 채로 등록한다(4.5 의 rcm 작업 예외). 이 등록은 작업을 켜지 않는다. RegistrationTrigger 가 있어도 꺼진 작업은 뜨지 않는다.
6. 옛 자리에 `MOVED-TO-LOCALAPPDATA.txt` 를 쓰고 `.moving.json` 의 `phase` 를 `"enabling"` 으로 원자적으로 바꾼다. 설정 잠금과 세션 잠금을 놓는다.
7. `.moving.json` 에 적힌 대로 켜져 있던 작업만 켜고, 이미 돌고 있지 않을 때만 `/Run` 한다.
8. `.moving.json` 을 지운다.

`phase` 가 `"enabling"` 인데 `.moving.json` 에 켜져 있었다고 적힌 작업이 지금 꺼져 있으면(6 과 7 사이에서 멈춤) `rcm doctor` 와 클라이언트 명령은 「run the Windows installer again to finish」 을 찍는다(WM174).

런타임은 `phase` 가 `"enabling"` 인 `.moving.json` 을 「옮김이 끝남」 으로 보고 새 배치를 쓴다. `phase` 가 `"moving"` 이거나 읽을 수 없는 파일만 「옮기는 중」 으로 보고 종료 1 로 끝난다. 그래서 7 에서 뜬 워커는 막히지 않는다. 6 과 8 사이에서 설치기가 죽으면 다음 실행은 `phase: "enabling"` 을 보고 7 과 8 만 한다. 7 은 이미 켜져 도는 작업을 건너뛴다(WM116 · WM171 · WM174).

창을 닫거나 전원이 꺼져 설치기가 1 과 6 사이에서 죽으면 다음 실행이 `.moving.json` 을 먼저 읽는다. 남은 이름을 잇고 작업을 1 의 상태로 돌린다. 이 일은 「둘 다 있음」 판정보다 먼저 한다(WM69, WM116). 재부팅 뒤에도 작업은 꺼진 채로 있으므로 반쯤 옮긴 상태에서 워커가 뜨지 않는다. 대신 설치기를 다시 실행하기 전까지 워커가 멈춰 있다. 그래서 `rcm doctor` 와 다음 로그인 때의 클라이언트 명령은 `.moving.json` 이 「옮기는 중」 이면 「rcm is moving its files to %LOCALAPPDATA%\rcm; run the Windows installer again to finish」 를 찍는다.

`.moving.json` 을 읽을 수 없거나 믿을 수 없으면 설치기는 옮기지 않는다. 그 파일의 경로와 「지우고 다시 실행」 안내를 찍고 종료 1 로 끝난다(WM141 · WM151). 런타임은 그런 파일도 「옮기는 중」 으로 본다. 설치기는 1 과 8 사이에 rcm 명령을 부르지 않는다.

런타임 쪽은 PR3 이 짓는다. `paths.py` 는 새 뿌리의 `.moving.json` 이 「옮기는 중」 이면 자리를 고르지 않는다. rcm 의 설정 · 데이터 · 상태 · 캐시 자리를 읽거나 쓰는 명령(`rcm submit`, `rcm token`, `rcm gc`, `rcm worker`, `rcm serve` 등)은 위 문구를 찍고 종료 1 로 끝나며 옛 자리와 새 자리 어디에도 쓰지 않는다. `rcm doctor` 는 같은 줄을 찍고 계속한다. 그래서 옮기는 동안 다른 창의 명령이 옛 자리에 새 파일을 만들지 못한다.

`.moving.json` 없이 둘 다 있으면 옮기지 않고 새 배치를 쓰며 경고를 한 줄 찍는다(WM68).

PR3 은 F56 의 Python 호출 자리 16 파일에서 옛 경로 글자를 `paths.py` 호출로 바꾸고 글 10 파일은 OS 별 문구로 고친다. PR3 은 물결 1b 에서 PR1 이 합쳐진 뒤에 짓는다. 문서는 OS 별로 경로를 적는다.

### 4.10 Windows 용 Rust 워커(R1 · R2 · R3, 결정 711 · 733 · 734 · 735 · 738 · 745)

오너는 Q1 에서 이번에 Windows 용 `rcmw` 도 짓기로 했다(말 5). 1판의 기본값은 짓지 않는 것이었고 결정 711 은 이 답으로 바뀌었다. 결정 448 의 Rust 절반도 같이 뒤집는다.

`rcmw` 는 크레이트 하나이고 의존은 `libc` 와 `miniz_oxide` 둘이다. `cfg(unix)` 와 `cfg(windows)` 는 0건이고 OS 조건은 `target_os = "macos"` 와 `"linux"` 뿐이다(F37). 이 PC 에서 `cargo check --workspace --all-targets` 를 돌리면 오류가 420개 나온다(F38). 이 오류 수가 R1 부터 R3 까지 할 일의 크기다.

대상은 `x86_64-pc-windows-msvc` 하나다. 의존에 `windows-sys` 를 필요한 기능만 더하고 허용 목록 시험(`tests/test_rust_deps_m5u.py`)을 고친다. `rust-toolchain.toml` 에는 `targets` 를 더하지 않는다. 그 컴퓨터의 기본 대상으로 짓는다.

플랫폼 층(결정 733, R1)은 `rcmw::os` 모듈에 `unix.rs` 와 `windows.rs` 를 두는 것이다. 위쪽 모듈은 그 함수만 부른다. 이 층이 맡는 일은 프로세스 트리(Job Object), 잠금(`LockFileEx`, F40), 비공개 파일(ACL), 재분석 지점을 따라가지 않는 열기, 난수, 사용자와 홈, 시계, 호스트 표본, 콘솔 신호다. `os::{unix,windows}` 의 모든 함수를 R1 이 짓는다. Windows 에서 아직 옮기지 않은 모듈은 `cfg(windows)` 갈래가 「지원 안 함」 오류를 돌려주는 자리표시(이름 `os::windows::not_yet`)로 컴파일만 되게 한다. POSIX 쪽은 지금 코드를 그대로 옮겨 담는다. 동작은 같고 POSIX 골든도 그대로다. R1 의 끝 조건은 셋이다. Windows 에서 `cargo build --locked` 가 오류 0 이다. 플랫폼 층 시험이 초록이다. macOS 의 cargo 시험과 골든이 그대로다.

Windows 에서는 Python 앞단이 남아 `rcmw` 를 Job Object 안의 자식으로 띄운다(결정 734, R2). POSIX 는 지금 `execve` 로 제자리에서 바꾸지만 Windows 는 M5y 의 앞단 · 자식 구조(`winhop`)를 쓴다(F45). 인계 문서는 상속 핸들로 주고 그 값을 `--handoff-handle <n>` 으로 넘긴다. POSIX 는 `--handoff-fd` 를 그대로 쓴다. 상속은 그 핸들 하나와 표준 입출력으로 좁힌다. `rcmw` 의 재시작과 따라가기는 정해진 종료 코드로 앞단에 알리고 앞단이 다시 띄운다. 앞단이 죽으면 Job Object 가 `rcmw` 와 잡까지 끝낸다. R2 는 `worker_launch.py` 와 `handoff.rs` 를 같이 고친다.

R2 는 자리표시를 모두 실제 구현으로 바꾼다. 끝에 `not_yet` 은 0건이다. grep 으로 센다. 앞단 관문도 R2 가 연다. `worker_launch.refuse_unsupported` 의 Windows 거절을 없앤다. PE 헤더 판정, `rcmw.exe` 이름, `SERVED_TARGETS` 의 `x86_64-pc-windows-msvc`, `_strict_dir` 의 Windows 갈래까지 R2 가 한다. 그래서 R2 의 e2e 행이 R2 에서 돈다. WM63 은 R2 행이다.

Windows 에서 `rcmw` 의 재시작은 앞단이 새 자식을 띄우는 것이다. 그 사이에 잠금이 비면 치우기가 워커를 죽은 것으로 볼 수 있다. 그래서 Windows 에서는 Python 앞단이 워커 세션 잠금을 쥔다(결정 738 · 745). `rcmw` 는 그 잠금을 다시 잡지 않고 인계 문서의 키 `session_lock_by_front` 를 본다. 세부는 아래와 같다.

- 떠나기(F70): Windows `rcmw` 는 `startup_leave` 의 두 갈래를 정해진 종료 코드 둘로 바꾼다. 하나는 「leaving: 알리미에게 넘김」 이고 하나는 「left: 치움」 이다. 두 값은 R2 가 다른 종료 코드와 겹치지 않게 정하고 표로 잠근다. 앞단은 이 두 코드에서만 잠금을 놓는다. leaving 이면 Python 알리미를, left 면 Python 치우기를 띄운다. 그 밖의 종료 코드(충돌, 강제 종료)에서는 놓지 않는다. 치우기를 띄운 뒤 앞단은 종료 0 으로 끝나고 작업은 다시 띄우지 않는다.
- Job 이 비기를 기다림: 앞단은 잠금을 놓기 전에 Job 의 활성 프로세스가 0 이 되기를 10초 기다린다. 남아 있으면 `TerminateJobObject` 로 끝내고 다시 5초 본다. 그래도 남으면 잠금을 놓지 않고 치우기를 띄우지 않으며 이유를 찍고 종료 1 로 끝난다.
- 앞단이 스스로 끝날 때: 작업 `/End` 의 Ctrl-Break, 로그오프, 종료로 앞단이 스스로 끝날 때도 같은 규칙(10초, `TerminateJobObject`, 5초)으로 Job 의 프로세스가 0 이 되기를 기다린 뒤에 끝나면서 잠금을 놓는다. 그래도 남으면 잠금을 쥔 채 이유를 로그에 적고 끝난다. 프로세스가 끝나면 잠금은 OS 가 푼다(WM169). 세션 파일은 앞단만 쓴다. 같은 사용자가 그 파일을 고치면 새 앞단이 10초 기다린 뒤 종료 1 로 끝날 수 있다. 이 경우는 번거로울 뿐 권한을 넘지 않으므로 받아들인다.
- 앞단이 강제로 죽었을 때: 세션 파일에는 `rcmw` 의 pid 와 프로세스 생성 시각(`GetProcessTimes`)을 적는다. 새 앞단은 잠금을 쥔 뒤 그 pid 를 `OpenProcess(SYNCHRONIZE)` 로 연다. 생성 시각이 같을 때만 그 핸들이 끝나기를 10초 기다린다. 열 수 없거나 생성 시각이 다르면 이미 끝난 것으로 본다(pid 재사용, 재부팅). 10초 뒤에도 같은 프로세스가 살아 있으면 종료 1 로 끝난다.
- 판 맞춤(F68): 앞단은 이미 있는 `worker_launch.check_file` 을 Windows 에서도 그대로 탄다. 판이 다르면 지금처럼 `LaunchError` 로 멈추고 Python 으로 물러서지 않는다. 판이 다를 때 Python 워커로 물러서던 4판의 규칙은 버린다.
- 인계 키(F69): `session_lock_by_front` 는 Windows 인계 문서에만 들어간다. 벡터 `tests/vectors/worker/handoff_keys.json` 에 `windows_keys` 목록을 따로 둔다. 키 집합 시험은 OS 에 따라 `keys` 또는 `keys + windows_keys` 를 본다. POSIX 의 `keys` 목록은 바뀌지 않는다.

배포(결정 735, R3)는 릴리스 워크플로, `SHA256SUMS`, 설치기의 대상 목록, 골든, 짝 기능의 e2e 를 맡는다. 릴리스 워크플로에는 `windows-latest` 짓기와 연기 시험 잡을 더한다. `SHA256SUMS` 에는 `<sha256>  x86_64-pc-windows-msvc/rcmw.exe` 줄이 더해져 두 줄이 된다. 설치기의 대상 목록에도 Windows 대상을 더한다. 이 바이너리는 메인이 어느 OS 든 내준다. `SERVED_TARGETS` 와 파일 이름 `rcmw.exe` 는 R2 가 이미 바꿔 두었다. Windows 용 `rcmw` 를 릴리스 때 처음 짓지 않도록 `ci.yml` 에 수동(`workflow_dispatch`) Windows 짓기 잡을 더한다. §6 의 마지막 실기 앞에 그 잡을 한 번 돌린다. WM84 는 워크플로 글을 읽는 시험이다.

Windows `rcmw` 는 같은 골든(`tests/golden/worker/` 와 `tests/golden/worker_pair/`)을 통과한다. 허용하는 차이는 Python 워커의 Windows 와 같은 `platform_values` 줄이고 R3 이 골든에 win32 줄을 더한다(F50).

짝지은 Rust 워커의 M13 기능(떠나기, SSH, 메인 되기)은 Python 도우미를 부른다. 그래서 PR5 · PR6 · PR8 의 Windows 갈래를 그대로 쓴다. R3 은 이 기능들을 끝에서 끝까지 시험한다(WM83).

시험은 이렇게 나눈다. Rust 단위 시험 가운데 POSIX 전용은 `#[cfg(unix)]` 로 두고 Windows 짝 시험을 더한다. `tests/rust_tool.py` 에는 Windows 갈래를 둔다(F50). Windows 의 cargo 시험은 이 PC 에서 돌린다. 맥미니의 `rcm/ci` 는 POSIX cargo 를 계속 돈다.

### 4.11 처음 설치할 때 없는 필수 항목을 설치한다(PR9, 결정 736 · 737 · 741 · 743)

말 6 은 Windows 에 처음 설치할 때 Rust 같은 필수 항목이 없으면 설치할 수 있게 하라는 요구다. 1.0.0 요구 10 도 같은 방향이다. 서브워커에 플러터나 파이썬 같은 설치가 없으면 설치 마지막에 설치할 것의 목록을 전달하라는 것이고 메인워커와 버전이 맞아야 한다고 했다(F52).

설치기는 세 묶음을 본다.

- rcm 자체는 Python 3.12 와 Git 이다. 지금처럼 winget 사용자 범위로 설치한다.
- Rust 워커를 쓰는 컴퓨터는 `rcmw.exe` 만 받는다. Rust 툴체인은 필요 없다.
- 이 컴퓨터가 빌드 머신으로 쓰일 때 필요한 개발 도구다. 메인의 프리셋이 이 컴퓨터(풀)에 요구하는 도구가 1.0.0 요구 10 에 해당한다. rustup 과 VS 빌드 도구는 프리셋과 상관없이 없으면 늘 이 목록에 든다(결정 743). 메인에 짝지은 뒤 `rcm doctor --json` 의 「설치할 것」 목록(메인의 버전 확인 값 포함)을 받아 한 화면에 보이고 한 번 동의받아 설치한다.

`[[tools]]` 의 `install` · `install_argv` · `install_admin` 에 OS 키 `windows` 를 더한다(결정 737, 결정 470 을 넓힌다). 새 설정 모양은 만들지 않는다. 값의 모양은 `darwin` · `linux` 와 같다(F63). `install.windows` 는 표시용 문자열이다. `install_argv.windows` 는 단계 목록이고 단계 하나가 문자열 목록이다(예: `[["winget", "install", "--id", "GitHub.cli", "-e", "--source", "winget"]]`). `install_admin` 은 관리자가 필요한 OS 키의 목록이다. 다만 워커는 메인이 준 `install_admin` 에 든 `windows` 를 무시하고 관리자 여부를 워커의 허용 표에서만 정한다. `bin_dirs.windows`(winget 설치 뒤의 PATH)도 같은 OS 키 규칙으로 더한다. PR9 는 `examples/server.toml` 과 `templates/server.toml` 에 예를 더한다. `/worker/spec` 의 모양은 그대로이고 값 하나가 늘 수 있을 뿐이다. 지금 doctor 의 「설치할 것」은 이 키의 OS 값(`darwin`, `linux`, `any`)만 보고 Windows 는 `any` 만 본다(결정 470, F52).

워커가 실행하는 것은 워커 코드 안의 허용 표뿐이다(결정 741). 표는 아래와 같다.

| 도구 | winget 패키지 id | 워커가 실행하는 argv(winget 뒤) |
|---|---|---|
| `rustup` | `Rustlang.Rustup` | `install --id Rustlang.Rustup -e --source winget` |
| `vs-build-tools` | `Microsoft.VisualStudio.2022.BuildTools` | `install --id Microsoft.VisualStudio.2022.BuildTools -e --source winget --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"` |
| `git` | `Git.Git` | `install --id Git.Git -e --source winget --scope user` |
| `python` | `Python.Python.3.12` | `install --id Python.Python.3.12 -e --source winget --scope user` |
| `node` | `OpenJS.NodeJS.LTS` | `install --id OpenJS.NodeJS.LTS -e --source winget` |
| `gh` | `GitHub.cli` | `install --id GitHub.cli -e --source winget` |
| `jq` | `jqlang.jq` | `install --id jqlang.jq -e --source winget` |
| `gitleaks` | `Gitleaks.Gitleaks` | `install --id Gitleaks.Gitleaks -e --source winget` |

`--scope user` 는 사용자 범위 설치기가 있다고 확인된 `git` 과 `python` 에만 둔다. 이 PC 에서 `Rustlang.Rustup` 은 `--scope user` 로는 「맞는 설치기 없음」(종료 16)이었고 범위 없이 설치됐다(3판 §5 의 준비 기록). 나머지 id 의 범위는 PR9 의 build-lead 가 `winget show --id <id>` 로 재어 표를 확정하고 §13 에 적는다.

워커는 메인이 준 `install_argv.windows` 를 실행하지 않는다(결정 741). 메인이 준 단계에서 읽는 것은 `--id <id>` 와 `--version <판>` 둘뿐이다. id 가 허용 표에 있으면 워커는 표의 argv 를 실행한다. `--version` 값이 `^[0-9][0-9A-Za-z.+-]{0,31}$` 에 맞으면 그 argv 뒤에 `--version <판>` 을 붙인다. 판은 동의 화면에 그대로 보인다(RB13). 다른 인자가 붙었거나 id 가 표에 없거나 모양이 다르면 실행하지 않고 「손으로 칠 명령」 으로만 보인다. 인자는 셸 없이 argv 로 넘긴다. 관문은 두 곳에 둔다(F71). 단계를 만드는 `doctor.plan_method` 는 Windows 에서 허용 표의 argv 만 싣는다. 단계를 실행하는 `core/install.parse_tools` 와 그 실행기는 Windows 에서 표에 없는 단계를 다시 거절한다. 두 번 확인하는 것이다. 그래서 기존 길로 표에 없는 Windows 단계가 도는 일이 없다. `core/doctor.install_os_key` 에는 win32 이면 `windows` 를 돌려주는 갈래를 더한다. PR9 의 파일에 `doctor.py`, `capabilities.py`, `core/install.py` 를 더한다. 4판이 적은 관문 함수 이름은 코드에 없으므로 버린다(RC1).

도구 설치는 짝짓기가 끝나 메인의 신원을 확인한 뒤에만 한다. 가짜 메인이 짝짓기 전에 목록을 줄 수 없게 하려는 것이다. 처음 컴퓨터가 메인이 되는 경우는 자기 설정이라서 같은 표만 쓴다.

rustup 은 기본으로 stable 을 깐다. 레포 안에서는 `rust-toolchain.toml` 이 판을 정하므로 메인과 같은 판이 된다. 요구 10 이 말한 「버전이 맞아야함」이 이 경우다. WM85 의 판 확인은 레포 안에서 한다.

rcm 은 winget 을 승격해서 실행하지 않는다(결정 741). VS 빌드 도구 설치기는 `--quiet` 이면 승격을 요구하며 오류 740 으로 끝날 수 있어서 `--passive` 를 쓴다. 승격 없이 띄웠을 때 스스로 UAC 를 띄우는지는 PR9 의 build-lead 가 재어 §13 에 적는다. 띄우지 않고 실패하면 그 도구는 손으로 칠 명령으로만 보인다. 모든 도구 설치는 승격 없이 돈다. `vs-build-tools` 처럼 기계 전체에 설치하는 것은 그 설치기가 스스로 UAC 를 띄운다. 그래서 rcm 의 승격은 한 번이다(4.7). VS 빌드 도구를 고르면 그 설치기의 UAC 가 하나 더 뜰 수 있고 동의 화면이 이것을 미리 말한다. winget 은 절대 경로로 찾는다. `shutil.which` 를 쓰지 않고 `%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe` 를 쓰며 지금 폴더에서 찾지 않는다. winget 은 승격되지 않은 같은 사용자로 돌므로 그 자리에 심긴 파일이 얻는 권한은 사용자 권한보다 크지 않다.

도구 설치는 설치기의 콘솔 창, 곧 사용자가 보고 있는 데스크톱에서만 한다(RD12). 워커, 도우미, S4U 작업은 설치하지 않는다. 그곳에는 UAC 창을 띄울 데스크톱이 없다. 사용자 범위가 아닌 id 는 그 설치기가 UAC 를 띄울 수 있다고 동의 화면이 미리 말한다. 표에 `--scope user` 가 없는 rustup, vs-build-tools, node, gh, jq, gitleaks 가 그렇다(WM158).

순서는 이렇다. 워커 역할의 설치기는 어느 계정이든 짝짓기와 SSH 준비 요청을 먼저 하고, 그다음에 승격 단계(작업, 방화벽, 범주, sshd, 관리자 계정이면 키 한 줄)를 한 번 한다. 메인 역할은 짝지을 상대가 없으므로 바로 승격 단계로 간다. 도구 목록은 짝짓기로 메인의 신원을 확인한 뒤에 받고 승격 없이 설치기 콘솔에서 설치한다.

사용자가 거절하거나 winget 이 없거나 설치가 실패해도 설치는 이어 간다. 요약과 `rcm doctor` 가 빠진 도구와 직접 칠 명령을 말한다. 그 도구가 없는 동안 M7 의 능력 판정은 그 프리셋을 이 컴퓨터에 보내지 않는다.

이미 있는 도구의 판이 메인과 다르면 바꾸지 않는다. 「판이 다름」으로 보이고 바꿀지 묻는다. 기본 답은 아니오다.

## 5. 작업 분할과 병렬

작업의 바탕은 통합 브랜치 `feat/windows-native-worker-together` 다. 각 PR 은 이 브랜치에서 가지를 따서 같은 브랜치로 합친다(Q4 = a). 이 합치기에서는 GitHub 의 PR 을 열지 않는다. 열린 PR 마다 맥미니가 긴 검사를 돌리기 때문이다. 모두 끝나면 통합 브랜치를 dev 로 보내는 PR 하나를 연다. #375 와 같은 방식이다.

레인은 모두 short 다(Q5 = b). short 는 문서를 읽는 시험까지만 도는 짧은 검사다. PR 마다 짓기, 격리 검증(diff), 합침 순으로 하고 실기와 엣지 감사는 마지막에 한 번 한다(§6 의 12 · 13). R1 부터 R3 은 Windows 용 Rust 워커를 짓는 PR 이다(4.10). 물결은 같이 짓는 묶음이다. 1a 와 1b 처럼 문자를 붙인 물결은 앞 문자의 물결이 합쳐진 뒤에 시작한다.

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 겹치는 파일 · 합치는 순서 | 레인 |
|---|---|---|---|---|---|---|---|
| PR1 | `fix/win-v1-modules-import-and-lock`(이미 있음) | 4.2(옛 PR2 포함: `owned_by_me` · `lock_state`, 잠금 자리 `2**40`) | 승인 | 1a | R1 | `config_lock` `leave_marker` `worker_helper` `become` `install` `ssh_offer` `winfiles` | short |
| R1 | `feat/rcmw-windows-platform-layer` | 4.10 의 R1 | 승인 | 1a | PR1 | `rust/`, `tests/rust_tool.py`, `tests/test_rust_deps_m5u.py` | short |
| PR3 | `feat/win-paths-under-localappdata` | 4.9 의 런타임 쪽(`paths.py`, F56 의 26 파일) | PR1 합침 | 1b | — | PR1 과 겹치는 파일이 있어 PR1 뒤 | short |
| PR4 | `feat/win-coordinator-serves` | 4.1 + 그 문서 문단 · 시험 | PR3 | 2 | PR5 · PR6 · R2 | `cli.py` 관문, `server.py` `pairing.py` `store.py` `janitor.py` `tree_cache.py` `config.py` `winapi.py` `mdns.py` — PR4 먼저 | short |
| PR5 | `feat/win-leave-and-cleanup` | 4.3 + 관리자 계정이면 `ssh-admin-wanted` 쓰기(4.4) | PR3 | 2 | PR4 · PR6 · R2 | `leave*.py` | short |
| PR6 | `feat/win-ssh-both-sides` | 4.4 의 PR6 몫 | PR3 | 2 | PR4 · PR5 · R2 | `ssh_offer.py` `sshd_setup.py` `device_ssh.py` `core/sshfiles.py` `web/app.js` `web/i18n.js` `doctor.py`(`ssh` 줄) `winapi.py`(`is_admin_member`) | short |
| R2 | `feat/rcmw-windows-jobs-and-handoff` | 4.10 의 R2 | R1 · PR3 | 2 | PR4 · PR5 · PR6 | `rust/`, `worker_launch.py`, `worker_binaries.py`, `tests/vectors/worker/handoff_keys.json`, `tests/test_worker_launch_m5u.py`, `tests/test_rust_worker_m5u.py`, `tests/test_tree_cache_m11.py` — PR4 다음 | short |
| PR7 | `feat/win-coordinator-boot-task` | 4.5 | 물결 2 합침 | 3a | R3 | `install.py` 서비스 함수, `core/setup.py` `setup.py` `worker_keeper.py` `cli.py`(`--revert-network`) `winapi.py`, `installed.json` 을 다루는 새 모듈(이름은 PR7 이 정한다) | short |
| R3 | `feat/rcmw-windows-binaries-and-release` | 4.10 의 R3 | R2 | 3a | PR7 | `.github/workflows/release.yml` `ci.yml` `core/install.py` `tests/golden/` | short |
| PR8 | `feat/win-first-main-and-handover` | 4.6 | PR7 합침 | 3b | — | `core/setup.py`(4.6 의 판정) `setup.py` `become.py`(은퇴 갈래, `revert-wanted` 표시) `handover.py` `doctor.py` | short |
| PR9 | `feat/win-installer-roles-and-upgrade` | 4.7 · 4.9 의 옮기기 · 4.11 · 4.4 의 sshd 설치 · `--apply-ssh-key` | 물결 3 합침 | 4 | — | `setup.py`(`--apply-ssh-key` 처리) · 관리자 키 파일을 쓰는 새 모듈 · `examples/windows/*` `worker_install.py` `install.py` `core/doctor.py` `config.py` `doctor.py` `capabilities.py` `core/install.py` `cli.py`(`--apply-ssh-key`) `examples/server.toml` `templates/server.toml` + 이름 바꾸기의 문서 · 시험 | short |
| PR10 | `docs/win-main-guide-and-release` | 4.8 + PLAN.md 구조 목록 | PR9 | 5 | — | 문서 | short |

PR2 는 없다. PR1 에 합쳤다. 문서를 읽는 시험이 걸린 동작은 그 동작을 바꾸는 PR 이 문단과 시험을 같이 고친다(F57).

변이는 맥미니의 `scripts/mutcheck.py` 에서 돈다. 그래서 변이마다 Windows 를 흉내 낸 단위 시험(`IS_WINDOWS` · `.winerror` 가짜, F34)이 있어야 한다. 진짜 API 시험(`win`)은 그 옆에 더한다. 변이와 행의 짝은 §7 변이 표가 정한다.

누가 짓고 누가 시험하나(말 4): PR 마다 `build-lead`(모델 sonnet, effort high) 하나가 짓고 같은 물결은 동시에 짓는다. 시험은 `isolated-verifier`(sonnet) 둘이 diff 를 서로 모르게 읽는 것으로 한다. 마지막 실기는 `live-verifier`(sonnet) 둘이 이 PC 와 맥미니에서 한다. 엣지 감사는 `isolated-verifier`(sonnet) 둘이 §7 의 엣지 행을 코드에 대고 한다.

build-lead 는 자기 PR 의 §7 행을 행 ID 를 이름에 단 시험으로 먼저 쓰고, 그 시험이 지금 코드에서 빨간 것을 보인 뒤에 짓는다. 메인 세션은 계획과 시험 케이스를 쓰고 합치기와 판정만 한다. 짓는 에이전트와 시험하는 에이전트는 서로 다르다.

이 PC 의 준비는 2026-12-15 에 이미 마쳤다. winget 으로 rustup 1.29.3 을 깔았고 툴체인은 1.100.1-x86_64-pc-windows-msvc 이며 Visual Studio 2022 의 C++ 도구가 있다.

릴리스는 1.1.0 이다(말 3). DB v27, schema_version 1, 워커 프로토콜 2 는 그대로다.

## 6. 진행 체크리스트

진행 상황은 표의 상태 칸에 적는다. 지금은 1번이 진행 중이다.

| # | 할 일 | PR | 기대는 것 | 상태 |
|---|---|---|---|---|
| 1 | 명세 격리 반박 라운드 · 승인 | — | — | 7라운드에서 HIGH 0, 9판 |
| 2 | 물결 1a 짓기(병렬) · 격리 검증 · 합침 | PR1 R1 | 1 | |
| 3 | 물결 1b 짓기 · 검증 · 합침 | PR3 | 2 | |
| 4 | 물결 1 확인: Windows 전체 시험, Linux 전체 시험(WSL), 맥미니 `rcm run rcm-ci --source git_ref --ref feat/windows-native-worker-together -f plan=full --no-wait`(macOS cargo · 골든 · 변이) | — | 2 3 | |
| 5 | 물결 2 짓기(병렬) · 검증 · 합침(PR4 → PR5 → PR6 → R2) | PR4 PR5 PR6 R2 | 4 18 | |
| 6 | 물결 2 확인(4 와 같은 셋) | — | 5 | |
| 7 | 물결 3a 짓기(병렬) · 검증 · 합침 | PR7 R3 | 6 | |
| 8 | 물결 3b 짓기 · 검증 · 합침 | PR8 | 7 | |
| 9 | 물결 3 확인(4 와 같은 셋) + `ci.yml` 의 Windows 짓기 잡 한 번 | — | 8 | |
| 10 | 물결 4 짓기 · 검증 · 합침 | PR9 | 9 18 | |
| 11 | 문서 | PR10 | 10 | |
| 12 | 마지막 실기: §7 의 (live) 행 전부(이 PC · 맥미니, 오너와 시간 맞춤) | — | 11 | |
| 13 | 마지막 엣지 감사: §7 의 「엣지」 · 「되돌릴 수 없음」 행을 통합 브랜치 코드에 대고 | — | 11 | |
| 14 | GAP 고침 | — | 12 13 | |
| 15 | **오너에게 dev 로 들일지 묻는다**. 결정 739 는 2026-12-15 에 오너가 답했다(말 7) | — | 14 | |
| 16 | 통합 브랜치 → dev PR, `rcm/ci` plan=full, 격리 검증, `merge_pr.py` | — | 15 | |
| 17 | `release/v1.1.0` → dev → main | — | 16 | |
| 18 | sshd 측정: OpenSSH 서버를 설치하고 `Include` · `PasswordAuthentication` · `expiry-time` 을 `sshd -T` 로 잰다. 결과는 §13 에 적는다. 오너 동의 받음(2026-12-15, 말 7). 이 PC 에 설치한다. UAC 는 오너가 승인한다. 측정 전 상태(기능 설치 여부, `sshd_config` 의 해시)를 적는다. 측정 뒤 `rcm.conf` 와 Include 줄은 지운다. 기능은 오너의 답대로 남긴다. 그러면 이 PC 는 「rcm 이 설치하지 않은 sshd 가 있는 PC」(WM156 의 경우)가 된다. 설치기가 sshd 를 설치하는 실기 행(WM34 · WM105 · WM115 의 (live) 부분)은 마지막 실기 앞에 오너에게 기능을 지울지 묻는다. 지우지 않으면 sshd 가 없는 다른 PC 에서 한다(RE5) | — | 4 | |

## 7. 시험 계획

아래 표의 종류 칸은 행이 어떤 경우인지 가른다. 정상, 엣지, 되돌릴 수 없음 셋이다. 마지막 엣지 감사(§6 의 13)가 엣지와 되돌릴 수 없음 행을 통합 브랜치 코드에 대 본다. 어디서 칸은 시험이 도는 곳을 가른다. 단위는 Linux 와 macOS 에서도 도는 시험이다. Windows 갈래는 `IS_WINDOWS` 를 참으로 바꾼 가짜로 탄다. win 은 이 PC 의 진짜 Windows API 로 도는 시험이고 `windows_only` 표시가 붙는다. e2e 는 프로세스 둘을 띄우는 시험이다. (live) 는 실제 기계에서 하는 시험으로, 맥미니나 이 PC 의 실제 UAC, 재부팅, 방화벽을 쓴다. `tools/scenario_trace.py` 는 칸이 `(live)` 이거나 ` (live)` 로 끝날 때만 실기 행으로 세므로 `(live)` 는 칸 끝에 둔다. 브라우저는 화면 시험이다. 「P5 실기 줄」 표시가 붙은 행은 엣지 실기 대상이다.

<!-- scenario-prefix: WM -->
| ID | 종류 | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|---|
| WM1 | 정상 | Windows 에서 `remote_ci_monitor` 의 모든 모듈을 import 한다 | 실패 0개(지금 13개). `pkgutil.walk_packages` 전수 | win | PR1 |
| WM2 | 정상 | 통합 브랜치의 Windows 시험 전체 | 실패 0, 건너뜀은 POSIX 전용 표시가 붙은 것뿐(`pytest -rs` 의 이유 목록으로 확인) | win | PR1 |
| WM3 | 엣지 | `rcm worker` 두 개가 같은 `config_lock` 을 Windows 에서 쥐려 한다 | 둘째는 `waiting for another rcm process that is changing <config>` 를 찍고 첫째가 놓은 뒤 이어 간다. 동시에 쥐는 순간 0 | win | PR1 |
| WM4 | 엣지 | `leave_marker.notifier_lock` 을 다른 프로세스가 쥐고 있다 | `("held", None)`. 쥔 프로세스가 끝나면 `("mine", fd)` | win | PR1 |
| WM5 | 엣지 | 잠금 파일이 쓰기 거부 ACE 를 단 폴더에 있어 열 수 없다 | `notifier_lock` 은 `("unknown", None)`, `config_lock.hold(required=False)` 는 「cannot lock … rcm goes on without the lock」 한 줄 뒤 계속, `required=True` 는 `CannotLock` | 단위 · win | PR1 |
| WM6 | 엣지 | `become._take_lock` 을 다른 러너가 30초 넘게 쥐고 있다 | 거짓을 돌려주고 `handover-run.json` 은 바이트 그대로 | win | PR1 |
| WM7 | 정상 | macOS · Linux 에서 PR1 의 잠금 자리 | `fcntl.flock` 을 그대로 부른다(갈래가 POSIX 동작을 바꾸지 않음 — 기존 시험 전부 초록) | 단위 | PR1 |
| WM8 | 정상 | `winfiles.owned_by_me` — 내가 만든 파일, SYSTEM 소유 파일(`C:\Windows\win.ini`), 소유자를 읽을 수 없는 경로 | 참 · 거짓 · 거짓 | win | PR1 |
| WM9 | 정상 | `winfiles.lock_state` 가 쥠 · 남이 쥠 · 열 수 없음을 가른다 | `mine` · `held` · `unknown` | win | PR1 |
| WM10 | 엣지 | 같은 포트에 Windows `rcm serve` 를 두 번 띄운다 | 둘째는 POSIX 와 같은 「port in use」 줄 · 같은 종료 코드로 끝나고 첫째는 계속 응답 | win · e2e | PR4 |
| WM11 | 정상 | Windows 에서 `rcm init server` → `rcm serve` → `rcm token` → 같은 PC 의 `rcm run demo` | 잡이 `succeeded`, `/api/health` `ok: true`, `rcm token` 이 토큰을 찍는다 | e2e(win) | PR4 |
| WM12 | 정상 | Windows 에서 처음 뜬 서버의 `pair.key` | 소유자 · SYSTEM · Administrators 만 읽는 ACL(`winfiles.private_problem` 이 None), 32바이트 | win | PR4 |
| WM13 | 엣지 | `pair.key` 에 Everyone 읽기 권한을 더한 뒤 `rcm serve` | 종료 2, 고칠 `icacls` 줄, 키를 쓰지 않음 | win | PR4 |
| WM14 | 엣지 | `pair.key` 자리가 심링크 · 정션이다 | 따라가지 않고 종료 2 | win | PR4 |
| WM15 | 정상 | Windows 메인에 맥 워커가 붙어 잡을 받는다 | 맥 워커가 짝짓기 → 잡 `succeeded`, 로그가 Windows 메인의 `rcm logs` 로 끝까지 나온다 | P5 실기 줄 (live) | PR4 |
| WM16 | 정상 | Windows 메인에 Windows 워커(같은 PC 의 둘째 워커)와 WSL 워커가 붙는다 | 세 워커 모두 근처 기기 탭 · `rcm workers` 에 보이고 풀별 잡을 받는다 | e2e(win) | PR4 |
| WM17 | 정상 | Windows 메인의 `rcm reload`(HTTP) | 프리셋 변경이 재시작 없이 반영, 드라이런은 바꾸지 않음 | e2e(win) | PR4 |
| WM18 | 엣지 | 잡이 끝나는 순간 janitor 가 Windows 에서 작업 폴더를 지운다(잡 프로세스가 핸들을 늦게 놓음) | 재시도로 지워진다. 남으면 다음 청소가 지우고 서버는 죽지 않는다 | win | PR4 |
| WM19 | 엣지 | Windows 메인의 DB 백업(`store.py` 의 `os.replace`)을 다른 프로세스가 백업 파일을 연 채로 | 재시도 뒤 바뀌거나, 바꾸지 못하면 옛 백업을 남기고 오류 한 줄 — 원본 DB 손상 0 | win | PR4 |
| WM20 | 정상 | Windows 메인의 mDNS 광고를 맥에서 `rcm setup` 이 찾는다 | 맥에서 `rcm setup` 의 찾기가 Windows 메인을 찾는다(목록에 하나). Windows 는 인터페이스마다 광고한다. 5353 바인드 실패면 `/api/health` `advertise.error` 가 이유를 말한다 | (live) | PR4 |
| WM21 | 엣지 | Windows 메인의 `tree_cache` 폴더가 다른 계정에 열려 있다 | 비공개로 다시 만들거나 쓰지 않고 이유 한 줄(POSIX 0700 규칙과 같은 뜻) | win | PR4 |
| WM22 | 엣지 | 심링크를 담은 스냅샷을 개발자 모드가 꺼진 Windows 메인이 받는다 | 잡이 실패로 끝나고 로그가 그 경로와 「symbolic link」 이유를 말한다. 서버는 계속 | 단위 · win | PR4 |
| WM23 | 엣지 | Windows 메인의 릴리스 드라이버가 `.ps1` · `.cmd` · 확장자 없는 파일 | `.cmd` 는 받고, 인터프리터를 주지 않은 확장자 없는 파일은 POSIX 의 「not executable」 과 같은 거절 | 단위 | PR4 |
| WM24 | 정상 | macOS · Linux 의 서버 시험 전체 | PR4 전후 그대로 초록(갈래가 POSIX 동작을 바꾸지 않음) | 단위 | PR4 |
| WM25 | 되돌릴 수 없음 | Windows 워커에서 `rcm leave`(도는 잡 없음) | 메인의 기기 목록에서 빠지고, 워커 `data_dir` 의 12 이름이 `.rcm-left-<hex>/` 로 옮겨진 뒤 지워진다. 토큰은 401 | e2e(win) | PR5 |
| WM26 | 되돌릴 수 없음 | Windows 워커에서 `rcm leave`, 도는 잡 1개 | 묻는다 → 예 → 잡 `cancelled`(자식 프로세스 트리까지 끝남), 그 뒤 치우기 | e2e(win) | PR5 |
| WM27 | 엣지 | 치우기 도중 `workspaces` 안의 파일을 다른 프로세스가 연 채로 | rename 재시도 뒤 실패 → 그 이름은 제자리에서 지우지 않고 남김, 결과가 그 이름과 까닭을 말함, `left` 표지 남음. 핸들을 놓고 다음 기동에서 이어 지워짐 | win | PR5 |
| WM28 | 엣지 | `.rcm-left-<hex>` 가 남의 계정 소유 · 정션 | 치우기가 건드리지 않는다(지운 파일 0) | win | PR5 |
| WM29 | 되돌릴 수 없음 | 메인 웹에서 Windows 워커를 지운다(도는 잡 있음) | 잡 취소 → 토큰 폐기 → 워커가 검증된 401 을 받고 스스로 치운다 | e2e(win) | PR5 |
| WM30 | 엣지 | 알리미가 도는 중 Windows 워커 프로세스를 강제 종료 | 다음 기동이 `leaving` 표지를 읽고 이어 간다. 잡은 두 번 돌지 않는다 | win | PR5 |
| WM31 | 정상 | POSIX 의 떠나기 시험 전체 | 그대로 초록(rename 실패 시 제자리 삭제 갈래 유지) | 단위 | PR5 |
| WM32 | 정상 | Windows 메인에 맥 워커가 짝지어 SSH 를 준비한다 | Windows 메인의 `ssh rcm-<워커>` 가 비밀번호 없이 들어간다. `%USERPROFILE%\.ssh\config` 에 표시된 Include 블록 하나 | P5 실기 줄 (live) | PR6 |
| WM33 | 엣지 | Windows 메인의 Include 블록 경로에 공백(`C:\Users\First Last\…`) | 블록의 경로가 `/` 와 따옴표로 쓰여 `ssh -G rcm-<워커>` 가 그 파일을 읽는다 | win | PR6 |
| WM34 | 정상 | 맥 메인에 Windows 워커가 짝지어 SSH 를 준비한다(sshd 설치에 동의) | 맥에서 `ssh rcm-<Windows 워커>` 가 들어간다. 관리자가 아닌 계정이면 키 줄은 사용자 `.ssh\authorized_keys` 에, 관리자 계정이면 설치기의 승격 단계가 `administrators_authorized_keys` 에 넣은 한 줄 | P5 실기 줄 (live) | PR9 |
| WM35 | 엣지 | Windows 워커에 sshd 가 없고 설치하지 않았다 | 제안 `not_prepared`, `why: sshd_off`(지금의 `windows` 가 아님). `rcm doctor` 의 `ssh` 줄이 같은 말 | 단위 · win | PR6 |
| WM36 | 엣지 | 사람이 켠 sshd · 손댄 `sshd_config` 가 있고 관리자가 아닌 계정의 Windows 워커 | rcm 은 sshd 설정을 바꾸지 않고 키 한 줄만 다룬다(1.0.0 규칙) | win | PR6 |
| WM37 | 되돌릴 수 없음 | Windows 워커에서 `rcm leave` 또는 검증된 401 | rcm 이 넣은 키 줄 정확히 하나만 빠진다. 다른 줄은 바이트 그대로 | win | PR6 |
| WM38 | 엣지 | 키를 넣을 사용자 파일 `.ssh\authorized_keys` 의 ACL 이 남에게 열려 있다 | 소유자 · SYSTEM · Administrators 밖의 누군가에게 쓰기 권한이 있으면(Windows sshd 가 그 파일을 무시하는 조건) 그 파일에 쓰지 않고 `not_prepared`, `why: keys_file_shared` | win | PR6 |
| WM39 | 정상 | Windows 에서 `rcm setup --role coordinator-worker` | 설정 둘 · 작업 둘(`rcm-server`, 워커 라벨), UAC 한 번, 재부팅 없이 `/Run` 으로 둘 다 뜸 | (live) | PR7 |
| WM40 | 정상 | Windows 메인을 재부팅하고 아무도 로그인하지 않는다 | 서버가 뜨고(맥에서 `/api/health` 응답), 같은 PC 의 워커도 다시 붙는다 | P5 실기 줄 (live) | PR7 |
| WM41 | 정상 | 서버 지킴이가 띄운 `rcm serve` 가 죽는다 | 10초 뒤 다시 뜬다. 종료 0 이면 다시 띄우지 않는다. `schtasks /End` 는 자식까지 끝낸다 | win | PR7 |
| WM42 | 엣지 | `rcm setup` 에서 같은 이름의 작업이 이미 있고 내용(계정 · 프로그램)이 다르다 | 덮지 않고 종료 1. 지울 `schtasks /Delete` 줄 | 단위 · win | PR7 |
| WM43 | 정상 | 메인 역할 설치, 망이 Private | 방화벽 규칙 `rcm-tcp-8787`(표시 이름 `rcm 8787`, TCP) · `rcm-mdns`(UDP 5353) 들어옴이 Private · Domain 프로필로, 프로그램 조건 없이(`-Program Any`) 생김. `installed.json` 에 이름이 적힘. 다시 실행하면 규칙이 늘지 않음 | 단위(가짜 승격) · (live) | PR7 |
| WM44 | 되돌릴 수 없음 | Public 망 PC 에 메인 설치(이 PC 의 지금 상태) | 범주를 바꿀지 묻는다. 답하기 전에는 범주 · 규칙 아무것도 바뀌지 않는다 | (live) | PR7 |
| WM45 | 엣지 | `rcm setup` 의 UAC 에서 아니요(가짜 `run_elevated` 가 1223) | 작업 · 방화벽 · 범주 아무것도 바뀌지 않고 종료 1 | 단위 | PR7 |
| WM46 | 정상 | 같은 망에 메인이 없는 Windows PC 에서 역할 없이 `rcm setup`. 찾기가 오류 없이 끝나고 센 인터페이스가 모두 Private · Domain 이고 유니캐스트 응답 허용이 기본값이다 | 묻지 않고 coordinator-worker 가 된다(`windows_none` 문구 없음) | 단위 · (live) | PR8 |
| WM47 | 정상 | 같은 망에 메인이 하나 있는 Windows PC 에서 역할 없이 `rcm setup` | 워커가 된다(1.0.0 의 `one` 길) | 단위 | PR8 |
| WM48 | 엣지 | 찾기가 막힌 Windows PC(5353 막힘) | `blocked` → 묻는다. 「없음」으로 읽지 않는다 | 단위 | PR8 |
| WM49 | 엣지 | 8787 을 다른 프로그램이 쥔 Windows PC, 메인 없음 | 메인이 되지 않고 묻는다(배타 바인드 판정) | win | PR8 |
| WM50 | 되돌릴 수 없음 | 맥 메인 → 짝지은 Windows 워커로 메인 교체 | Windows 가 메인이 되고 맥미니는 은퇴 · 워커가 된다. 큐 · 토큰 · 기기가 옮겨지고 웹이 새 주소로 간다 | P5 실기 줄 (live) | PR8 |
| WM51 | 되돌릴 수 없음 | Windows 메인 → 짝지은 맥 워커로 메인 교체 | 맥이 메인, Windows 는 워커. Windows 의 `rcm-server` 작업이 지워진다 | (live) | PR8 |
| WM52 | 엣지 | 교체 도중 Windows 대상의 워커 · 서버 프로세스를 강제 종료(전원 끊김 대신) | 옛 메인이 시한 뒤 되돌리기 · 취소 버튼을 보인다. 잡 손실 0, 두 메인이 동시에 잡을 주지 않는다 | e2e(win) | PR8 |
| WM53 | 정상 | 근처 기기 탭의 Windows 워커 줄 | 「메인으로 만들기」 버튼이 있고 대상 점검이 `target_windows` 로 거절하지 않는다(지금은 대상 점검이 거절, `become.py:568-571`) | 브라우저 | PR8 |
| WM54 | 정상 | 새 Windows PC 에서 `rcm-install-windows.cmd` 더블클릭, 같은 망에 메인 없음 | Python · rcm · Git 설치, UAC 한 번, 메인 + 워커 작업, 방화벽, 끝에 「이 컴퓨터에서 웹 열기」 링크, 종료 0 은 `/api/health` 가 새 판을 말한 뒤 | P5 실기 줄 (live) | PR9 |
| WM55 | 정상 | 새 Windows PC, 같은 망에 맥 메인 | 워커가 되고 짝짓기 코드를 맥의 웹에 보이고 등록을 본 뒤 종료 0 | (live) | PR9 |
| WM56 | 되돌릴 수 없음 | Windows 메인(1.1.0)에서 더 새 판의 설치기를 다시 실행, 도는 잡 1개 | 큐 일시정지 → 잡이 끝날 때까지 기다림 → 바꿈 → 새 판 health → 큐 재개 → 토큰 폐기. 잡 손실 0 | e2e(win, 가짜 릴리스) · (live) | PR9 |
| WM57 | 엣지 | 업그레이드 도중 설치기 창을 닫는다 | 같은 줄을 다시 실행하면 `upgrade.json` 에서 이어 간다 | e2e(win) | PR9 |
| WM58 | 엣지 | 새 판이 뜨지 않는다(health 60초 안에 새 판 아님), DB 헤더 같음 | 스스로 옛 판으로 되돌리고 그렇게 말한다. 큐는 재개 | e2e(win) | PR9 |
| WM59 | 되돌릴 수 없음 | 새 판이 뜨지 않고 DB 헤더가 바뀌었다 | 묻기 전에는 백업을 되돌리지 않는다 | e2e(win) | PR9 |
| WM60 | 되돌릴 수 없음 | 옛 단일 `venv` 설치(1.0.x 의 워커)가 있는 PC 에서 설치기 | 판 폴더로 옮기고 워커 작업을 새 경로로. 짝짓기 · 토큰 그대로 | win | PR9 |
| WM61 | 엣지 | 설치기를 관리자 창에서 실행 | 종료 2(M5y 규칙 그대로) | 단위(가짜 승격 판정) | PR9 |
| WM62 | 엣지 | 메인 역할 설치가 맥 워커용 `rcmw` 를 받는다, `SHA256SUMS` 불일치 | 두지 않고 이유 한 줄, 설치는 이어 가되 요약이 「Rust 워커 없음」 을 말한다 | 단위 | PR9 |
| WM63 | 정상 | R2 가 합쳐진 뒤 Windows 에서 `implementation = "rust"` 워커 | 관문이 거절하지 않고(변이 `win-rust-worker-not-refused` 는 「다시 거절하면 잡는」 변이 `win-rust-worker-refused-again` 으로 바뀜) `rcmw.exe` 를 찾는다. 메인에 맞는 바이너리가 없으면 1.0.0 규칙대로 Python 워커로 돈다 | 단위 | R2 |
| WM64 | 정상 | 문서: README · usage · commands · operating 에서 「Windows 는 메인이 될 수 없다」류 문장 | 0건. Windows 메인 설치 · 업그레이드 · 방화벽 절이 있다 | 단위(문서 시험) | PR10 |
| WM65 | 정상 | CHANGELOG `[Unreleased]` | Windows 메인 · 떠나기 · SSH · 설치 · 업그레이드 항목, 결정 448 · 585 를 뒤집었다는 줄 | 단위(문서 시험) | PR10 |
| WM66 | 정상 | 새 Windows PC 에 1.1.0 설치 | 설정 · 데이터 · 상태 · 캐시 · 로그가 모두 `%LOCALAPPDATA%\rcm\` 아래. `%USERPROFILE%\.config` · `.local` · `.cache` 에 rcm 파일 0 | win · (live) | PR3 |
| WM67 | 되돌릴 수 없음 | 1.0.x Windows 워커(`~/.config/rcm/worker.toml`, `~/.local/share/rcm-worker`)가 있는 PC 에서 1.1.0 설치기를 실행한다 | 4.9 의 0 ~ 8 이 끝난 상태: 새 자리로 옮겨지고 짝짓기 · 토큰 · 풀 그대로, 메인이 같은 워커로 본다(새 기기 아님). 옛 자리엔 `MOVED-TO-LOCALAPPDATA.txt` 만. 작업이 새 `--config` 를 가리킨다 | win · e2e(win) | PR9 |
| WM68 | 엣지 | `.moving.json` 없이 옛 · 새 자리가 둘 다 있다 | 옮기지 않고 새 배치를 쓴다. 옛 경로를 말하는 경고 한 줄 | win | PR3 |
| WM69 | 엣지 | 설치기의 옮기기 도중(4.9 의 4) 강제 종료, 옛 · 새 자리가 둘 다 있고 `.moving.json` 이 있다 | 다시 실행하면 남은 이름부터 잇고 짝짓기 · 토큰이 그대로. 잃은 파일 0, 반쯤 옮긴 파일 0 | win | PR9 |
| WM70 | 엣지 | `--config` · `RCM_*` · `XDG_*` 로 자리를 준 경우 | 그 자리를 쓰고 아무것도 옮기지 않는다 | 단위 | PR3 |
| WM71 | 정상 | macOS · Linux 의 기본 자리 | PR3 전후 같다(같은 경로) | 단위 | PR3 |
| WM72 | 정상 | R1 끝의 Windows cargo | `cargo build --locked` 오류 0(지금 420, 자리표시 포함). 플랫폼 층 시험 초록 | win | R1 |
| WM73 | 정상 | macOS 의 cargo 시험 · 골든 | R1 · R2 · R3 전후 그대로 초록 | 단위(rcm/ci) | R1 · R2 · R3 |
| WM74 | 정상 | Windows rcmw 워커가 `demo` 잡을 받는다 | `succeeded`, 골든 비교가 Python 워커(Windows)와 허용 차이 안 | e2e(win) | R2 · R3 |
| WM75 | 엣지 | Windows rcmw 워커의 잡을 취소, 잡이 손자 프로세스를 띄워 둠 | 잡 트리 전체가 끝나고 상태 `cancelled`. 남은 프로세스 0 | e2e(win) | R2 |
| WM76 | 엣지 | Windows rcmw 워커 프로세스(또는 앞단)를 강제 종료 | Job Object 가 잡 트리를 끝내고 서버는 유예 뒤 `lost`. 잡이 두 번 돌지 않는다 | e2e(win) | R2 |
| WM77 | 엣지 | Windows rcmw 워커에 Ctrl-Break(`schtasks /End` 포함) 한 번, 두 번 | 한 번: 도는 잡을 lost 로 보고하고 종료 0. 두 번: 즉시 종료 | win | R2 |
| WM78 | 엣지 | Python 워커와 rcmw 가 같은 세션 잠금 · 표지 잠금을 다툰다 | 한쪽이 쥐면 다른 쪽은 「쥠」으로 본다(두 방향) | win | R1 · R2 |
| WM79 | 엣지 | 인계 문서: 모르는 키, 너무 큼, 상속 핸들이 잘못됨 | 종료 2 와 그 이유. 인계 핸들 값을 잡의 시험용 자식이 열려 하면 무효 핸들 오류(상속되지 않았음) | win | R2 |
| WM80 | 정상 | 서버 판이 오르고 Windows rcmw 워커가 따라간다 | 드레인 → 앞단이 새 판으로 다시 띄움 → 같은 워커 이름으로 등록. 종료 코드 보존 | e2e(win) | R2 · R3 |
| WM81 | 정상 | 메인이 `x86_64-pc-windows-msvc/rcmw.exe` 를 내준다, `SHA256SUMS` 불일치 | 일치하면 Windows 워커가 받아 돈다. 불일치면 내주지 않고 워커는 Python 으로(1.0.0 규칙) | e2e | R3 |
| WM82 | 엣지 | Windows 에서 `rust_binary` 가 ELF · Mach-O 파일 | 「built for another platform」 류 거절, 종료 2 | 단위 | R2 |
| WM83 | 정상 | 짝지은 Windows rcmw 워커의 떠나기 · SSH 준비 · 메인 되기 | Python 워커와 같은 결과(WM25 · WM34 · WM50 과 같은 확인) | e2e(win) · (live) | R3 |
| WM84 | 정상 | 릴리스 워크플로 | Windows 짓기 · 연기 시험 잡이 있고 `SHA256SUMS` 에 두 줄 | 단위(워크플로 시험) | R3 |
| WM85 | 정상 | 새 Windows PC, 메인의 프리셋이 `cargo` · `node` 를 요구, 둘 다 없음 | 설치기가 목록(메인 기준 판 포함)을 한 화면에 보이고 한 번 동의 → winget 으로 설치 → `rcm doctor` 의 「설치할 것」이 빈다. 목록에 rustup · VS 빌드 도구도 든다. 레포 안에서 `cargo --version` 이 `rust-toolchain.toml` 의 판 | P5 실기 줄 (live) | PR9 |
| WM86 | 엣지 | 도구 설치에 「아니요」 | 설치는 이어 가고 요약 · `rcm doctor` 가 빠진 도구와 칠 명령을 말한다. 그 프리셋은 이 컴퓨터로 오지 않는다 | win · e2e | PR9 |
| WM87 | 엣지 | winget 이 없는 PC | Python 이 없으면 지금처럼 python.org 링크와 종료, 도구는 손으로 칠 명령 목록 | win | PR9 |
| WM88 | 엣지 | 이미 있는 도구의 판이 메인과 다르다 | 바꾸지 않고 「판이 다름」으로 보이고 묻는다(기본 아니오) | 단위 | PR9 |
| WM89 | 정상 | `server.toml` 의 `[[tools]]` 에 `install_argv.windows` 와 `install.windows` 를 적는다 | 설정 검증을 통과한다(모양은 `darwin` · `linux` 와 같음). Windows 워커의 doctor 가 그 값을 보인다 | 단위 | PR9 |
| WM90 | 되돌릴 수 없음 | Public 망의 PC 에 메인 설치, 「Private 으로 바꿀까요?」 에 예 / 아니요 | 예: 망 범주 Private, 규칙 생김, 맥에서 닿음. 아니요: 범주 그대로, 규칙은 Private · Domain 용으로 생김, 요약이 「다른 컴퓨터가 못 닿을 수 있다」 | (live) | PR7 |
| WM91 | 정상 | 워커에 설치된 sshd 에 키를 넣고 뺀다(키 파일 쪽) | 넣으면 메인에서 SSH 가 열린다. 빼면 rcm 이 넣은 줄만 빠진다. 키 줄은 관리자가 아닌 계정의 사용자 파일에 있다 | win · (live) | PR6 |
| WM92 | 정상 | 메인 + 워커 + sshd 를 한 번에 설치(VS 빌드 도구는 고르지 않음, node · gh 처럼 사용자 범위가 아닌 도구는 고르지 않음). 새 설치와, 옮기기가 든 업그레이드 둘 다 | 두 경우 모두 rcm 의 UAC 창이 한 번만 뜬다 | (live) | PR9 |
| WM93 | 엣지 | 메인이 준 `install_argv.windows` 가 허용 표에 없는 id, 또는 표의 id 에 다른 인자(`--source` · `--override` · `;`)가 붙음 | 실행하지 않고 「손으로 칠 명령」 으로만 보인다. 승격 0 | 단위 | PR9 |
| WM94 | 엣지 | 짝짓기 전(신원 확인 전)에 도구 목록을 받으려 함 | 도구 설치 단계가 돌지 않는다 | 단위 | PR9 |
| WM95 | 엣지 | 잠근 파일의 데이터를 다른 프로세스가 읽는다(세션 잠금 · 표지 파일) | 읽기 성공(잠금은 데이터 밖 바이트) | win · 단위 | PR1 |
| WM96 | 엣지 | Windows rcmw 가 따라가기로 재시작하는 사이에 치우기 · 알리미가 세션 잠금을 본다 | 앞단이 쥐고 있어 「살아 있음」. 치우기가 돌지 않는다 | e2e(win) | R2 |
| WM97 | 엣지 | Windows 서버를 클라이언트 연결이 붙은 채 죽이고 10초 안에 지킴이가 다시 띄운다 | 다시 바인드되어 응답한다(15초 안). 다른 서버가 그 포트에 답하면 바로 「port in use」 | win | PR4 |
| WM98 | 되돌릴 수 없음 | 반쯤 끝난 떠나기(표지 남음) 뒤 새 짝짓기 | 결정 706 대로 새 연결이 서고 남은 치우기가 새 연결의 파일을 지우지 않는다 | e2e(win) | PR5 |
| WM99 | 되돌릴 수 없음 | Windows 메인을 메인 교체로 은퇴(승격 없음) | 규칙 · 범주를 바꾸지 않고 `revert-wanted` 표시를 쓴다. 은퇴 결과와 `rcm doctor` 가 되돌리지 않았다고 말하고 승격 명령을 보인다 | 단위 | PR8 |
| WM100 | 되돌릴 수 없음 | `-Uninstall`, rcm 이 설치한 sshd | 「OpenSSH 서버도 지울까요」(기본 아니오). 아니요면 sshd · 사용자 키 파일의 다른 줄 그대로, rcm 줄만 빠짐 | 단위 · (live) | PR9 |
| WM101 | 엣지 | 설치기가 옮기기를 시작하려는데 워커가 돌고 있다(작업이 켜져 있음) | 작업을 끄고 끝난 뒤 옮긴다. 세션 잠금을 못 쥐면 옮기지 않고 종료 1. 종료 뒤 작업이 실행 전 상태(켜짐)로 돌아와 있다 | win | PR9 |
| WM102 | 엣지 | 메인이 있는데 Windows 의 멀티캐스트 응답이 막혔다(Public 망, 또는 유니캐스트 응답이 막힘) | `windows_unsure` → 묻는다. 묻지 않고 메인이 되지 않는다 | 단위 | PR8 |
| WM103 | 엣지 | 사람이 켠 sshd, 관리자 계정의 Windows 워커 | sshd 설정을 바꾸지 않고 `not_prepared`, `why: admin_keys_need_elevation` | 단위 · win | PR6 |
| WM104 | 엣지 | 설치기가 설치한 sshd 의 `OpenSSH-Server-In-TCP` 규칙 | 프로필이 Private · Domain 뿐 | (live) | PR9 |
| WM105 | 되돌릴 수 없음 | 워커 설치, sshd 설치 동의 예 / 아니요 | 예: OpenSSH 서버 설치 · `rcm.conf` · 자동 시작, 메인에서 SSH 가 열림. 아니요: `sshd_off` | (live) | PR9 |
| WM106 | 정상 | R2 끝의 Windows cargo | 자리표시 `not_yet` 0건, Windows 에서 도는 cargo 시험 모두 초록 | win | R2 |
| WM107 | 정상 | Windows 에서 옛 배치만 있는 워커(1.1.0 으로 따라감) | 옛 자리를 그대로 쓰고 안내 한 줄. 옮기지 않는다 | 단위 | PR3 |
| WM108 | 정상 | 업그레이드로 Python 경로가 바뀐 Windows 메인에 맥이 닿는다 | 규칙이 포트 기준이라 그대로 닿는다. 규칙의 프로그램 조건이 Any | 단위 · (live) | PR7 · PR9 |
| WM109 | 엣지 | 도구 설치 중 지금 폴더와 PATH 앞자리에 가짜 `winget.exe` 가 있다 | 가짜는 실행되지 않는다(`%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe` 만). 승격된 단계의 argv 기록에 `winget` 0 | 단위 | PR9 |
| WM110 | 정상 | 메인이 `vs-build-tools` 를 요구, 동의 예 | 워커가 실행한 argv 가 표의 `--override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"` 꼴 그대로, `--scope` 없음, 승격 없이 실행 | 단위 | PR9 |
| WM111 | 엣지 | Wi-Fi 가 Public, Tailscale 이 Private, 찾은 메인 0대(이 PC 의 지금 상태) | `windows_unsure` → 묻는다. Tailscale(InterfaceType 53)은 셈에 들지 않는다 | 단위 | PR8 |
| WM112 | 엣지 | 방화벽 · 범주 조회가 실패하거나 JSON 을 읽을 수 없다 | `windows_unsure` → 묻는다 | 단위 | PR8 |
| WM113 | 정상 | 새 PC, 센 인터페이스가 모두 Private, 방화벽은 기본값(`AllowUnicastResponseToMulticast` 가 `NotConfigured`), 찾은 메인 0대 | `none_seen` → 묻지 않고 coordinator-worker. 5353 들어옴 규칙은 보지 않는다 | 단위 | PR8 |
| WM114 | 되돌릴 수 없음 | rcm 이 설치한 sshd, 워커 계정이 Administrators 그룹, 설치 뒤 메인이 키를 갱신하려 한다 | 설치 때 넣은 한 줄 말고는 키 파일이 바뀌지 않는다. 사용자 `authorized_keys` 에 0줄. 제안은 `not_prepared`, `why: admin_keys_need_elevation`, `ssh-admin-wanted` 표시가 생기고 웹 · doctor 가 다시 실행할 명령을 보인다 | 단위 · win | PR6 |
| WM115 | 정상 | 설치기가 sshd 를 설치하고 `rcm.conf` 를 쓴다 | `rcm.conf` 는 전역 `PasswordAuthentication no` · `KbdInteractiveAuthentication no`(`Match` 없음), Include 줄은 첫 `Match` 앞, 쓴 뒤 `Restart-Service sshd` 를 부른다. `sshd -T` 가 `passwordauthentication no`, `kbdinteractiveauthentication no`, `pubkeyauthentication yes` | 단위 · (live) | PR9 |
| WM116 | 되돌릴 수 없음 | 옮기기의 2(작업 끔) 뒤 · 4 도중 · 5 뒤 · 7 과 8 사이에 설치기를 죽이고 재부팅한 뒤 다시 실행 | 2 · 4 · 5 뒤라면 재부팅 동안 워커가 뜨지 않는다. 7 과 8 사이라면 작업은 켜져 있고 `phase: "enabling"` 이라 런타임이 막지 않고 새 배치로 뜬다. 다음 실행은 8 만 한다(6 과 7 사이는 WM174). 다시 실행하면 남은 이름을 잇고 작업이 1 에 적은 상태로 돌아온다. 잃은 파일 0. 4 의 rename 실패로 멈춘 경우 작업은 꺼진 채이고 doctor 가 다시 실행하라고 말한다 | 단위(가짜 schtasks · rename) · win | PR9 |
| WM117 | 엣지 | 옮기기의 3 에서 세션 잠금을 못 쥔다. 처음 실행 / 이어 하는 실행 | 처음 실행: 이번에 만든 `.moving.json` 이 지워지고 작업이 켜짐. 이어 하는 실행: `.moving.json` 그대로, 작업은 꺼진 채. 두 경우 모두 옮긴 이름 0, 종료 1 | 단위 | PR9 |
| WM118 | 엣지 | 옮기기의 5 에서 작업을 새 XML 로 등록 | 등록된 작업이 `<Enabled>false</Enabled>`, 7 전에 `/Run` 이나 작업 시작 0 | 단위 | PR9 |
| WM119 | 엣지 | 옮기는 동안(`.moving.json` 있음) 다른 창에서 `rcm submit` · `rcm token` | 「rcm is moving its files …」 줄, 종료 1, 옛 · 새 자리에 새 파일 0. `rcm doctor` 는 같은 줄 뒤 계속 | 단위 | PR3 |
| WM120 | 엣지 | `%USERPROFILE%` 와 `%LOCALAPPDATA%` 가 다른 볼륨(가짜 볼륨 판정) | 옮기지 않고 옛 배치를 쓴다. 이유 한 줄. 작업 상태 그대로 | 단위 | PR9 |
| WM121 | 엣지 | `worker.toml` 에 옛 뿌리 안을 가리키는 `data_dir` 이 적혀 있다 | 그 폴더는 옮기지 않고 키 이름을 한 줄로 말한다. 나머지는 옮긴다. 설정 내용 바이트 그대로 | 단위 | PR9 |
| WM122 | 엣지 | `winfiles.try_lock` 으로 쥔 뒤 · `unlock` 뒤 fd 의 위치와 파일 크기 | 위치 0, 크기 그대로(빈 잠금 파일이면 0) | 단위 · win | PR1 |
| WM123 | 되돌릴 수 없음 | Windows rcmw 워커에서 `rcm leave` | rcmw 가 떠나기 코드로 끝나고, 앞단이 Job 이 빈 뒤 잠금을 놓고 치우기가 돈다. 결과는 WM25 와 같다 | e2e(win) | R2 |
| WM124 | 엣지 | Windows 앞단을 강제 종료하고 곧바로 새 앞단을 띄운다 | 새 앞단은 옛 `rcmw` pid 가 끝난 뒤에 새 `rcmw` 를 띄운다. 두 `rcmw` 가 동시에 산 순간 0 | win | R2 |
| WM125 | 엣지 | Windows 앞단과 POSIX 쪽이 인계 문서를 만든다 | Windows 앞단이 만드는 인계 문서에는 `session_lock_by_front: true`, POSIX 문서에는 그 키가 없다 | 단위 | R2 |
| WM126 | 엣지 | 은퇴 뒤 `revert-wanted` 표시가 있고, 승격해서 `rcm setup --revert-network` | `installed.json` 의 규칙이 지워지고, 기록한 GUID 의 프로필이 아직 바꾼 뒤 범주면 옛 범주로. `revert-wanted` 와 `installed.json` 의 방화벽 · 망 항목이 지워진다. sshd · 관리자 키 항목은 그대로 | 단위(가짜 승격) | PR7 |
| WM127 | 엣지 | `installed.json` 에 없는 남의 규칙 `rcm 8787` 이 있고, 포트를 8787 에서 8788 로 바꿔 다시 `rcm setup` | 남의 규칙은 그대로. 기록의 `rcm-tcp-8787` 은 지워지고 `rcm-tcp-8788` 이 생긴다 | 단위 | PR7 |
| WM128 | 엣지 | 범주를 바꾼 뒤 다른 망에 붙어 같은 인터페이스 색인을 쓴다, 그리고 되돌리기 | 기록한 인터페이스 GUID 와 프로필 이름이 다른 망의 범주는 바뀌지 않는다 | 단위 | PR7 |
| WM129 | 엣지 | 메인이 `install_argv.windows` 에 `--version 1.0.0` 을 준다(허용 id) | 동의 화면에 판이 그대로 보이고, 실행 argv 는 표의 꼴 + `--version 1.0.0` | 단위 | PR9 |
| WM130 | 엣지 | 도구 설치 동의에 아니요(WM86 의 단위 짝) | winget 호출 0, 요약 · doctor 가 빠진 도구를 말한다 | 단위 | PR9 |
| WM131 | 엣지 | 옮기기에서 `.moving.json` 을 쓰기 전에 rename 하면 안 된다(WM69 의 단위 짝, 가짜 rename 기록) | 첫 rename 전에 `.moving.json` 이 있다 | 단위 | PR9 |
| WM132 | 엣지 | 업그레이드에서 도는 잡이 끝나기 전에 작업을 멈추면 안 된다(WM56 의 단위 짝, 가짜 서버) | 「잡 끝남」 보고 전에 `/End` 0 | 단위 | PR9 |
| WM133 | 엣지 | 메인이 `install_admin = ["windows"]` 를 준다 | 무시한다. 관리자 여부는 표에서만 정한다(승격 0) | 단위 | PR9 |
| WM134 | 엣지 | M8 의 기존 설치 길(`doctor.plan_method` 와 `core/install.parse_tools`)에 표에 없는 Windows 단계가 들어온다 | 실행하지 않고 손으로 칠 명령으로만 | 단위 | PR9 |
| WM135 | 엣지 | 설치기에서 같은 이름의 작업이 이미 있고 내용이 다르다 | 덮지 않고 종료 1. 지울 `schtasks /Delete` 줄 | 단위 · win | PR9 |
| WM136 | 엣지 | 설치기의 UAC 에서 아니요(가짜 `run_elevated` 가 1223) | 아무것도 바뀌지 않고 종료 1, 다시 실행하면 처음부터 | 단위 | PR9 |
| WM137 | 되돌릴 수 없음 | 설치기의 `-Uninstall`(메인 역할) | 기록의 규칙이 지워지고, rcm 이 바꾼 범주면 옛 범주로 | 단위(가짜 승격) · (live) | PR9 |
| WM138 | 엣지 | 사용자가 쓸 수 있는 자리의 기록을 고친다: `revert-wanted` 옆에 가짜 규칙 이름(`*`, 남의 규칙 이름), 가짜 프로필 기록을 둔다 | 승격된 쪽은 `installed.json` 만 따르고 사용자 자리의 내용은 읽지 않는다. 지운 남의 규칙 0, 바뀐 남의 망 범주 0 | 단위 | PR7 |
| WM139 | 엣지 | `installed.json` 의 규칙 이름이 패턴에 맞지 않거나(`*`, `rcm-*`), 이름은 맞지만 그 규칙의 포트 · 방향이 다르다 | 지우지 않고 한 줄을 말한다 | 단위 | PR7 |
| WM140 | 엣지 | 망 프로필 이름(SSID)이 `x';$(calc);'` 와 한글을 담는다, 범주를 Private 으로 바꾼다 | 명령 줄에 이름이 들어가지 않는다(승격 단계 argv 기록에 그 글자 0). GUID 로 찾은 프로필 하나만 바뀐다 | 단위 | PR7 |
| WM141 | 엣지 | `.moving.json` 에 목록 밖 이름(`..\..\x`)이나 rcm 의 것이 아닌 작업 이름이 있다 | 옮기지 않고, 그 작업을 켜지도 실행하지도 않는다. 파일 경로와 안내, 종료 1 | 단위 | PR9 |
| WM142 | 엣지 | `revert-wanted` 표시가 있는 PC 에서 설치기를 다시 실행 | 같은 승격 안에서 되돌리고 표시를 지운다 | 단위(가짜 승격) | PR9 |
| WM143 | 엣지 | 기본 게이트웨이가 있는데 연결 프로필이 아직 없는(식별 중) Wi-Fi, 다른 인터페이스는 Private | `windows_unsure` | 단위 | PR8 |
| WM144 | 엣지 | 조회 JSON 이 객체 하나 · 빈 값 · 정수 열거형 · 한국어 별칭 | 모두 읽고 같은 판정. 읽을 수 없을 때만 `windows_unsure` | 단위 | PR8 |
| WM145 | 엣지 | 프로필의 `AllowUnicastResponseToMulticast` 가 `False`(그룹 정책) | `windows_unsure` | 단위 | PR8 |
| WM146 | 엣지 | 떠나기에서 Job 의 프로세스가 10초 뒤에도, `TerminateJobObject` 뒤에도 남는다 | 잠금을 놓지 않고 치우기를 띄우지 않는다. 이유, 종료 1 | 단위(가짜 Job) | R2 |
| WM147 | 엣지 | 세션 파일의 옛 pid 를 다른 프로세스가 재사용했다(생성 시각 다름), 또는 재부팅 뒤 | 기다리지 않고 바로 새 `rcmw` 를 띄운다 | 단위(가짜 프로세스 표) · win | R2 |
| WM148 | 엣지 | Windows rcmw 의 `leaving` 코드 · `left` 코드 · 다른 0 아닌 코드 | leaving → 알리미, left → 치우기, 그 밖 → 잠금을 놓지 않음 | 단위 | R2 |
| WM149 | 엣지 | 같은 계정의 두 로그온 세션(콘솔과 원격 데스크톱)에서 설치기를 동시에 실행 | 둘째는 「다른 설치기가 돈다」 로 종료 1. 첫째의 `.moving.json` · 작업 상태 그대로 | 단위 · win | PR9 |
| WM150 | 엣지 | 옮기기 4 에서 이름이 새 자리에만 있다 · 둘 다 없다 · 둘 다 있다 | 이미 옮긴 것으로 침 · 「없음」 으로 적고 계속 · 멈추고 종료 1(둘을 말함) | 단위 | PR9 |
| WM151 | 엣지 | `.moving.json` 이 반쯤 쓰여 읽을 수 없다 | 설치기는 옮기지 않고 경로와 「지우고 다시 실행」 안내, 종료 1. 런타임 명령은 「옮기는 중」 줄과 종료 1 | 단위 | PR3 · PR9 |
| WM152 | 엣지 | 관리자 계정이 승격 없이 돈다(걸러진 토큰) | `is_admin_member()` 가 참. 판정 실패면 참으로 본다 | 단위 · win | PR6 |
| WM153 | 엣지 | `installed.json` 에 기록이 없는데 `rcm-tcp-8787` 이 이미 있다(같은 속성 / 다른 속성) | 같으면 받아들여 기록, 다르면 충돌로 말하고 바꾸지 않음 | 단위 | PR7 |
| WM154 | 엣지 | 승격된 단계의 방화벽 단계가 실패한다 | 작업은 등록된 채, 범주 · sshd 는 하지 않음. 요약이 한 일 · 못 한 일, 종료 1. 다시 실행하면 방화벽부터 | 단위(가짜 승격) | PR7 |
| WM155 | 엣지 | sshd 를 설치한 직후 `sshd_config` 가 아직 없다, 또는 Include 가 이미 있다 | 기본 파일을 만든 뒤 Include 한 줄. 다시 실행해도 Include 는 한 줄 | 단위 | PR9 |
| WM156 | 엣지 | rcm 이 설치하지 않은 sshd(`installed.json` 에 기록 없음) | `rcm.conf` · Include 를 쓰지 않는다 | 단위 | PR9 |
| WM157 | 되돌릴 수 없음 | 관리자 계정 Windows 워커에서 `rcm leave` | 사용자 쪽 치우기는 끝나고, 관리자 키 파일의 rcm 줄은 남는다. 떠나기 결과 · doctor 가 「다음 승격 실행 때 지운다」 를 말한다. 설치기를 다시 실행하면 그 줄만 빠진다 | 단위 · (live) | PR6 · PR9 |
| WM158 | 정상 | 메인이 `node` 를 요구, 설치기 콘솔에서 동의 | 동의 화면이 「이 설치기는 UAC 창을 띄울 수 있다」 를 말한다. 워커 · S4U 작업에서 설치 호출 0 | 단위 | PR9 |
| WM159 | 엣지 | 승격된 자식을 띄우는 명령 | 시작 스크립트 · 데이터 · 본 스크립트의 SHA-256 이 `-EncodedCommand` 안에 있고, 승격된 자식은 해시를 맞춘 `elevated.ps1` 말고는 사용자 쓰기 가능 파일을 읽지 않는다 | 단위(가짜 `run_elevated` 기록) | PR9 |
| WM160 | 엣지 | 승격 전 데이터의 키가 `ssh-ed25519 AAAA… \nssh-rsa …` 이거나 `command="…"` 옵션을 담는다 | 관리자 키 파일에 쓰지 않고 거절 한 줄 | 단위 | PR9 |
| WM161 | 엣지 | 첫 승격 전에 `%ProgramData%\rcm` 이 사용자 소유로 이미 있다 · 정션이다 | 옆으로 옮기고 새로 만든 폴더의 소유자가 Administrators, 다른 쓰기 권한 0 | 단위 · win | PR7 |
| WM162 | 엣지 | `ActiveStore` 에 UDP 들어옴 차단 규칙(모든 프로그램)이 있다 · 그룹 정책이 `AllowUnicastResponseToMulticast` 를 `False` 로 · 제3자 방화벽이 켜져 있다 | 셋 다 `windows_unsure` | 단위 | PR8 |
| WM163 | 엣지 | 센 Private 인터페이스가 찾기의 질의 목록에 없다 / 루프백 갈래만 실패 | 앞: `windows_unsure`. 뒤: 오류로 치지 않음 | 단위 | PR8 |
| WM164 | 엣지 | sshd 설정 뒤 `sshd -T`(가짜)가 `passwordauthentication yes` 를 돌려준다 | `rcm.conf` 와 `sshd_config` 가 바이트 그대로 되돌아가고 요약이 실패를 말하며 종료 1 | 단위 | PR9 |
| WM165 | 엣지 | 따라가기 캐시의 `rcmw.exe` 판이 앞단과 다르다(Windows) | `LaunchError` 한 줄로 멈추고 Python 으로 물러서지 않는다(F68) | 단위 | R2 |
| WM166 | 엣지 | sshd 기능 설치 뒤 · `rcm.conf` 쓰기 전에 승격 단계가 죽고 다시 실행 | `installed.json` 의 「설치하는 중」 을 보고 이어서 `rcm.conf` 와 Include 를 쓴다 | 단위 | PR9 |
| WM167 | 정상 | 관리자 계정, `ssh-admin-wanted` 가 있고 메인의 키가 바뀌었다, 승격해서 `rcm setup --apply-ssh-key` | 확인 화면에 새 지문, rcm 줄 하나만 바뀜(다른 줄 바이트 그대로), 표시가 지워짐 | 단위(가짜 승격) | PR9 |
| WM168 | 엣지 | 관리자 키 줄의 만료 7일 전 · 만료 뒤 | doctor 가 「다시 실행하면 새로 넣는다」 · 「만료되어 닫혔다」 를 말한다 | 단위 | PR6 |
| WM169 | 엣지 | 앞단이 Ctrl-Break 로 스스로 끝나는데 `rcmw` 의 잡이 아직 돈다 | Job 이 빈 뒤에 잠금이 풀린다. 남으면 로그에 이유 | 단위(가짜 Job) | R2 |
| WM170 | 엣지 | 방화벽 규칙 이름 `rcm-tcp-70000` · 충돌로 만들지 못한 규칙의 의도 항목 | 앞: 검증에서 거절. 뒤: 의도 항목이 지워진다 | 단위 | PR7 |
| WM171 | 엣지 | `.moving.json` 의 `phase` 가 `"enabling"` 이다 / `"moving"` 이다 | 앞: 런타임 명령이 새 배치로 돈다. 뒤: 「옮기는 중」 줄과 종료 1 | 단위 | PR3 |
| WM172 | 되돌릴 수 없음 | 옛 배치의 1.0.x 워커만 있는 PC, 워커가 `irreversible` 잡을 돌리는 중, 설치기가 옮기기를 시작 | 메인 기록과 프로세스 트리가 둘 다 쉼을 말하기 전에는 `/End` · `/DISABLE` 0. 30분 안에 쉬지 않으면 옮긴 이름 0, 종료 1. 메인에 닿지 않고 프로세스 트리는 빈 경우도 `/End` 0, 종료 1. 잡 손실 0 | 단위(가짜 메인 · 프로세스 표 · schtasks) | PR9 |
| WM173 | 엣지 | 은퇴해 `revert-wanted` 가 있는 PC 를 다시 메인으로 설치 | 되돌리기가 방화벽 단계보다 먼저 돌아, 새로 만든 `rcm-tcp-<port>` · `rcm-mdns` 규칙이 남는다 | 단위(가짜 승격) | PR9 |
| WM174 | 엣지 | 옮기기의 6 과 7 사이에서 설치기가 죽는다(`phase: "enabling"`, 작업 꺼짐) | doctor 와 클라이언트 명령이 「run the Windows installer again to finish」. 다시 실행하면 7 · 8 만 하고, 이미 도는 작업에는 `/Run` 하지 않는다 | 단위 | PR9 |
| WM175 | 엣지 | 인코딩된 명령이 30,000 자를 넘는다 · 판 폴더의 `elevated.ps1` 해시가 다르다 | 앞: UAC 전에 한 줄과 종료 1. 뒤: 자식이 아무것도 하지 않고 종료 1 | 단위 | PR9 |
| WM176 | 엣지 | 관리자 키 파일에 쓴 뒤 ACL 이 상속된 채다 · 다시 읽은 ACL 이나 rcm 줄이 어긋난다 | 앞: ACL 을 SYSTEM · Administrators 만으로 다시 주고 다시 읽어 확인. 뒤: 요약에 실패, 종료 1 | 단위 · win | PR9 |
| WM177 | 엣지 | 프로필의 `AllowInboundRules` 가 `False` · SecurityCenter2 를 읽을 수 없다 | 둘 다 `windows_unsure` | 단위 | PR8 |
| WM178 | 엣지 | `installed.json` 의 워커 계정 SID 와 다른 관리자 계정으로 승격해 `rcm setup --revert-network`(PR7) · `--apply-ssh-key`(PR9) | 「run this from the account that runs the rcm worker」, 종료 1, 바뀐 것 0. `installed.json` 이나 SID 가 없으면 「run the Windows installer first」, 종료 1 | 단위 | PR7 · PR9 |
| WM179 | 엣지 | sshd 를 설치하다 죽은 뒤 사람이 sshd 를 손으로 설치했다(기록의 설치 전 상태 「없음」 / 사람이 설치 전부터 있었음 「있음」) | 「없음」: 이어서 `rcm.conf` 를 쓴다. 「있음」: `rcm.conf` · Include 를 쓰지 않는다 | 단위 | PR9 |
| WM180 | 엣지 | `last-elevated.json` 에 지난 실행의 성공 결과가 남아 있고, 이번 자식은 해시 불일치로 쓰지 않고 종료 1 | 요약은 「result unknown」 과 종료 코드. 지난 결과를 싣지 않는다 | 단위 | PR9 |
| WM181 | 되돌릴 수 없음 | 은퇴해 `revert-wanted` 가 있는 PC(rcm 이 Public → Private 으로 바꿨던 망)를 다시 메인으로 설치 | 승격 전에 범주 질문을 한다. 예면 끝난 뒤 프로필이 Private, 규칙이 남는다. 아니요면 Public 과 요약의 「못 닿을 수 있다」. 기록의 GUID 가 다른 인터페이스이거나 지금 범주가 이미 기록과 다르면 묻지 않는다 | 단위(가짜 승격) | PR9 |
| WM182 | 엣지 | 뮤텍스를 쥐기 전 / `phase: "moving"` 인 반쯤 옮긴 PC 에서 짝짓기 | 뮤텍스 전에 쓴 파일 0. 짝짓기는 4 가 끝난 뒤 새 자리에 쓰고, 4 전에 옛 · 새 자리에 쓴 것 0 | 단위 | PR9 |
| WM183 | 엣지 | 다른 사용자가 `Global\rcm-programdata` 를 쥐고 있다 · 쥔 프로세스가 죽었다 | 앞: 30초 뒤 이름을 말하고 종료 1. 뒤: 쥔 것으로 보고 다시 읽어 고친다 | 단위 | PR7 |
| WM184 | 엣지 | 해시를 잰 뒤 판 폴더의 `elevated.ps1` 을 바꾼다 · BOM 이 붙은 `elevated.ps1` | 자식은 해시를 맞춘 바이트만 실행하고 그 경로를 다시 읽지 않는다. BOM 이 있어도 실행된다 | 단위 · win | PR9 |
| WM185 | 정상 | 표준 사용자가 `installed.json` · `last-elevated.json` 을 읽고 쓰려 한다 | 읽기 성공, 쓰기 거부 | win | PR7 |
| WM186 | 엣지 | `%ProgramData%\rcm` 이 남의 것이라 옆으로 옮기려는데 옮기지 못한다 | 아무것도 쓰지 않고 종료 1 | 단위 · win | PR7 |
| WM187 | 되돌릴 수 없음 | Windows 메인(새 배치, 옮기기 없음)의 제자리 업그레이드, 도는 잡과 `irreversible` 잡이 있다 | 큐 멈춤과 잡 끝남 보고 전에 서버 작업의 `/End` 0, 잡 손실 0 | 단위(가짜 서버 · schtasks) | PR9 |
| WM188 | 엣지 | 옮기기의 1 과 2 사이(`phase: "waiting"`, 쉼을 기다리는 중)에 설치기가 죽고 재부팅한다 | 워커는 그대로 뜨고 런타임이 막지 않는다. 다음 실행은 2 부터 한다 | 단위 | PR3 · PR9 |

### 7.1 변이 시험

변이 시험은 아래 표를 `scripts/mutcheck.py` 에 더한다. 이름은 각 PR 이 확정한다. 변이 하나에 PR 하나이다. 짝 행은 단위 행이다. 변이는 맥미니에서 돌므로 Windows 를 흉내 낸 단위 시험이 짝으로 있어야 한다(§5).

| 변이 | PR | 잡는 행(단위) |
|---|---|---|
| `win-lock-falls-back-to-no-lock` | PR1 | WM5 |
| `win-lock-byte-inside-data` | PR1 | WM95 |
| `win-owner-check-always-true` | PR1 | WM8 의 단위 짝(가짜 SID) |
| `win-paths-old-layout-ignored` | PR3 | WM107 |
| `win-paths-explicit-config-overridden` | PR3 | WM70 |
| `win-coordinator-command-refused-again` | PR4 | WM11 의 단위 짝(관문 판정) |
| `win-pair-key-acl-unchecked` | PR4 | WM13 의 단위 짝(가짜 `private_problem`) |
| `win-http-bind-not-exclusive` | PR4 | WM10 의 단위 짝(소켓 옵션 기록) |
| `win-leave-deletes-in-place` | PR5 | WM27 의 단위 짝(가짜 rename 실패) |
| `win-ssh-key-line-wrong-file` | PR6 | WM114 |
| `rcmw-win-lock-not-shared-with-python` | R1 | WM78 의 Rust 단위 짝(같은 바이트 자리 상수) |
| `win-rust-worker-refused-again` | R2 | WM63 |
| `rcmw-win-pe-header-unchecked` | R2 | WM82 |
| `rcmw-win-job-tree-not-killed` | R2 | WM75 의 Rust 단위 짝 |
| `rcmw-win-handoff-handle-leaks` | R2 | WM79 의 Rust 단위 짝(상속 목록) |
| `win-task-overwrites-foreign` | PR7 | WM42 |
| `win-firewall-rule-bound-to-program` | PR7 | WM108 |
| `win-first-main-trusts-unsure-search` | PR8 | WM102 |
| `win-handover-target-windows-refused` | PR8 | WM53 의 단위 짝 |
| `win-tools-run-unlisted-id` | PR9 | WM93 |
| `win-tools-install-without-consent` | PR9 | WM130 |
| `win-tools-version-downgrade` | PR9 | WM88 |
| `win-upgrade-skips-job-wait` | PR9 | WM132 |
| `win-paths-move-before-marker` | PR9 | WM131 |
| `win-lock-fd-left-at-lock-byte` | PR1 | WM122 |
| `win-moving-marker-ignored-by-runtime` | PR3 | WM119 |
| `win-firewall-removes-unrecorded-rule` | PR7 | WM127 |
| `win-first-main-counts-tunnel-interface` | PR8 | WM111 |
| `win-retire-claims-network-reverted` | PR8 | WM99 |
| `win-tools-winget-from-cwd` | PR9 | WM109 |
| `win-tools-main-argv-executed` | PR9 | WM134 |
| `win-move-leaves-tasks-disabled` | PR9 | WM117 |
| `rcmw-win-front-omits-lock-key` | R2 | WM125 |
| `win-elevated-trusts-user-state` | PR7 | WM138 |
| `win-firewall-name-not-validated` | PR7 | WM139 |
| `win-profile-name-in-command` | PR7 | WM140 |
| `win-first-main-ignores-unidentified-lan` | PR8 | WM143 |
| `win-move-trusts-marker-names` | PR9 | WM141 |
| `win-admin-check-uses-elevation` | PR6 | WM152 |
| `rcmw-win-front-releases-on-crash-code` | R2 | WM148 |
| `rcmw-win-front-waits-on-reused-pid` | R2 | WM147 |
| `win-elevated-reads-user-file` | PR9 | WM159 |
| `win-admin-key-line-not-validated` | PR9 | WM160 |
| `win-programdata-folder-trusted-as-is` | PR7 | WM161 |
| `win-first-main-ignores-block-rule` | PR8 | WM162 |
| `win-runtime-blocks-enabling-marker` | PR3 | WM171 |
| `win-move-before-drain` | PR9 | WM187 |
| `win-revert-after-firewall` | PR9 | WM173 |
| `win-elevated-script-hash-unchecked` | PR9 | WM175 |
| `win-worker-move-without-idle` | PR9 | WM172 |
| `win-elevated-result-stale` | PR9 | WM180 |
| `win-pairing-into-half-moved-root` | PR9 | WM182 |
| `win-admin-key-acl-unchecked` | PR9 | WM176 |
| `win-different-admin-accepted` | PR7 | WM178 |
| `win-sshd-prior-state-ignored` | PR9 | WM179 |

## 8. 개인정보 점검

이 작업은 main 릴리스로 끝난다. 실기 보고서와 스크린샷에서는 호스트 이름, IP(맥미니의 LAN 주소와 Tailscale 주소), 사용자 이름, SID 를 가린다. `pair.key`, 토큰, SSH 키의 내용은 어디에도 싣지 않는다.

## 9. 위험

위험마다 막는 수단을 짝지어 적었다.

| 위험 | 막는 것 |
|---|---|
| Windows 갈래가 POSIX 동작을 바꾼다 | WM7 · WM24 · WM31: POSIX 시험 전체 초록, 갈래는 `IS_WINDOWS` 안에만 |
| 열린 핸들 때문에 반쯤 지운 상태 | 716(제자리 삭제 금지), WM27 |
| 같은 포트에 서버 둘 → 두 메인 | 725, WM10 · WM49 |
| 메인이 된 Windows PC 가 Public 망이라 맥이 못 닿음 | 718 · 740 · Q3, WM44 · WM90(아니요면 요약이 「다른 컴퓨터가 못 닿을 수 있다」 를 적음) |
| S4U 작업에 네트워크 자격 증명이 없어 SMB · 자격 증명 저장소를 쓰는 프리셋 실패 | M5y 와 같은 한계. 문서에 적음(PR10) |
| sshd 설치가 보안 표면을 연다 | Q2 로 오너가 정함. 키만, 사람이 켠 sshd 는 건드리지 않음 |
| Windows Defender 가 판 폴더 · 작업 폴더 스캔으로 rename 을 막음 | `winfiles` 재시도(2초), WM18 · WM27 |
| 이 PC 의 UAC · 재부팅 실기가 오너의 손을 요함 | (live) 행은 오너와 함께, 시간을 미리 알림 |
| 관리자 계정의 키를 사용자 파일로 돌려 UAC 우회 길이 생김 | 739(오너 답 c): 관리자 계정의 키는 승격 파일에만, WM114 |
| 승격된 단계가 심긴 실행 파일을 돌림 | 741: winget 은 승격하지 않고 절대 경로로, WM109 |
| 옮기기가 실패해 워커가 꺼진 채 남음 | 744: 작업 상태를 먼저 적고, 잠금을 못 쥐면 되돌리고, rename 이 실패하면 꺼 둔 채 다시 실행을 안내, WM116 · WM117 |
| 은퇴한 메인에 방화벽 규칙이 열린 채 남음 | 740: `revert-wanted` 표시와 doctor 안내, 되돌렸다고 말하지 않음, WM99 · WM126 |
| 망 규칙에 원격 주소 범위가 없어 Private 망의 누구나 포트에 닿음 | 받아들임: 맥이 Tailscale(100.x)에서 닿아야 한다. 토큰 인증이 막는다. 문서에 적음(PR10) |
| 승격 없는 프로세스가 기록을 심어 승격된 실행이 남의 규칙 · 망을 바꿈 | 746: 승격된 쪽은 `%ProgramData%\rcm\installed.json` 만 따르고 이름을 검증 · 다시 읽음, WM138 · WM139 |
| SSID 가 승격된 명령에 끼어 코드가 돎 | 값은 `-EncodedCommand` 안의 데이터로, 프로필은 GUID 로, WM140 |
| 관리자 키가 떠난 뒤에도 남음 | 739(오너 답 c): `expiry-time` 과 다음 승격 실행, doctor 안내, WM157 |
| 쉼을 본 뒤 `/End` 까지 사이에 메인이 준 잡 | 받아들임: 잡이 밀려 있으면 늘 생길 수 있다. 그 잡은 막 받은 참이라 보통 아직 스냅샷을 받는 중이고 1.0.0 의 `lost` 규칙으로 처리된다. 옮기기는 1.0.x 에서 1.1.0 으로 한 번만 일어난다(WM172) |
| 설치 도중 죽은 뒤 사람이 sshd 를 손으로 설치하면 rcm 이 자기 것으로 보고 `rcm.conf` 를 씀 | 받아들임: 설치 전 상태가 「없음」 인 기록과 그 사이의 손 설치가 겹치는 좁은 경우뿐이다. `rcm.conf` 는 키 전용으로만 바꾼다(WM179) |
| 같은 사용자의 악성 프로그램이 승격 전에 설치기 · venv · 데이터를 바꿈 | 받아들임: rcm 이 막을 수 없는 범위(사용자 쓰기 가능 코드). 대신 승격된 단계는 데이터를 `-EncodedCommand` 로 받고 본 스크립트는 해시를 맞춰서만 실행하며, 키 지문을 승격된 콘솔에서 확인받고, 승격 동의 없이 관리자 권한에 닿는 상시 경로를 만들지 않는다(739 · 746), WM159 · WM160 |
| 관리자 SSH 가 만료로 조용히 닫힘 | 747: 30일, 7일 전부터 doctor 안내, WM168 |

## 11. 결정 표

오너 확인 칸의 「확정」은 오너가 한 말이 있는 결정이다. 「추천」은 이 명세가 권하는 값이다. 결정 페이지의 아홉 질문에는 오너가 모두 답했다(§11.1). 요청과 다른가 칸에는 오너의 요청이나 계획의 기본값, POSIX 동작과 달라지는 곳을 적었다. 결정 739 는 2라운드 뒤 오너에게 물었고 2026-12-15 에 답을 받았다(Q7).

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다른가 |
|---|---|---|---|---|
| 710 | Windows 메인 | Windows 11 에서 코디네이터 명령 전부. 결정 448 과 585 를 뒤집는다 | 확정(2026-12-15, 말 3) | — |
| 711 | Windows 의 Rust 워커 | 짓는다(`x86_64-pc-windows-msvc`). 결정 448 의 Rust 절반도 뒤집는다 | 확정(2026-12-15, Q1 = b) | 계획의 기본값과 다름 |
| 712 | 잠금 | Windows 는 `winfiles` 의 1바이트 잠금, 기다림 · 시한은 각 자리의 POSIX 규칙 | 추천 | — |
| 713 | 소유자 판정 | 소유자 SID == 지금 사용자 SID, 못 읽으면 거짓 | 추천 | — |
| 714 | 비공개 파일 · 폴더 | Windows 는 ACL, 권한 비트 검사는 POSIX 에만 | 추천 | — |
| 715 | 바꾸기 · 지우기 | Windows 는 `winfiles` 재시도 도우미 | 추천 | — |
| 716 | 떠나기 rename 실패 | Windows 는 제자리에서 지우지 않고 표지를 남겨 다음 기동이 잇는다 | 추천 | POSIX 와 다름 |
| 717 | 서비스 | 작업 스케줄러(S4U). 메인과 워커는 작업 둘 | 추천 | — |
| 718 | 방화벽 | 메인 역할만, 같은 승격 안에서 PowerShell `New-NetFirewallRule` 로 고유 이름(`rcm-tcp-<port>`, `rcm-mdns`)의 포트 · 프로토콜 규칙, Private · Domain, 만든 이름을 `installed.json`(746)에 적고 그것만 지운다. Public 망이면 Private 으로 바꿀지 한 번 묻는다 | 확정(2026-12-15, Q3 = a) | — |
| 719 | mDNS | Windows 는 IPv4 인터페이스마다 광고 · 찾기(`IP_MULTICAST_IF`, `GetAdaptersAddresses`), PR4. 바인드 실패는 `advertise.error` | 추천 | — |
| 720 | 첫 컴퓨터가 메인 | Windows 도 `none_seen` → coordinator-worker(Windows 의 조건은 742) | 확정(말 3) | — |
| 721 | 메인 교체 | `target_windows` 를 뺀다. 두 방향 | 확정(말 3, 요구 2) | — |
| 722 | SSH | Windows 메인의 `device_ssh` 를 한다. Windows 워커는 설치기가 동의를 받아 OpenSSH 서버를 설치, 키만 | 확정(2026-12-15, Q2 = a) | — |
| 723 | 설치기 | 이름 `rcm-install-windows.*`, 역할 자동 · 지정, 승격 한 번, 판 폴더, 제자리 업그레이드 | 추천 | — |
| 724 | (지움 — 731 로 바뀜) | — | — | — |
| 725 | 포트 | Windows 는 `SO_EXCLUSIVEADDRUSE` | 추천 | — |
| 726 | 릴리스 드라이버 | Windows 는 일반 파일 + PATHEXT 확장자 또는 인터프리터 | 추천 | — |
| 727 | 판 고정 | ps1 · cmd 의 판은 1.1.0 릴리스 커밋이 올린다 | 추천 | — |
| 728 | dev 로 들이기 | 통합 브랜치에 PR 별로 합치고 마지막에 dev 로 한 PR | 확정(2026-12-15, Q4 = a) | — |
| 729 | 레인 | 모두 short. 실기 · 엣지 감사는 마지막에 한 번 | 확정(2026-12-15, Q5 = b) | 계획의 기본값과 다름 |
| 730 | 짓기 · 시험 | 짓기 build-lead(sonnet, high) 병렬, 시험 isolated-verifier · live-verifier(sonnet) | 확정(말 4) | — |
| 731 | Windows 경로 | `%LOCALAPPDATA%\rcm\{config,data,worker,state,cache,logs}`, 설치는 `%LOCALAPPDATA%\Programs\rcm` | 확정(2026-12-15, Q6 = b) | 계획의 기본값과 다름. M5y 464 · 483 을 뒤집음 |
| 732 | 경로 옮기기 | 런타임은 옮기지 않고 옛 배치를 읽는다. 옮기기는 설치기가 작업을 끄고 `.moving.json` 을 먼저 써서 한다 | 추천 | — |
| 733 | rcmw 플랫폼 층 | `rcmw::os::{unix,windows}`, 의존 `windows-sys`. R1 은 플랫폼 층 전부 + `not_yet` 자리표시, R2 가 자리표시를 다 지우고 앞단 관문 · PE · `.exe` 까지 | 추천 | — |
| 734 | rcmw 앞단 · 자식 | Windows 는 Python 앞단이 남고 rcmw 는 Job Object 안의 자식, 인계는 상속 핸들 `--handoff-handle` | 추천 | — |
| 735 | rcmw 배포 | `x86_64-pc-windows-msvc/rcmw.exe`, `SHA256SUMS` 두 줄, `windows-latest` 짓기 잡 + `ci.yml` 의 수동 Windows 짓기 잡 | 추천 | — |
| 736 | 필수 항목 설치 | rcm 자체(Python · Git), 메인 프리셋의 도구(doctor 목록, 한 번 동의, winget), Rust 는 rustup + `rust-toolchain.toml` | 확정(2026-12-15, 말 6) | — |
| 737 | `[[tools]]` 의 windows 키 | `[[tools]]` 의 `install` · `install_argv` · `install_admin` 에 OS 키 `windows`. 새 모양 없음, `/worker/spec` 모양 그대로. 결정 470 을 넓힘 | 추천 | — |
| 738 | Windows 잠금 자리와 세션 잠금 | 데이터 밖 바이트 `2**40` 을 잠근다(Python · Rust 같음). Windows 의 rcmw 워커는 Python 앞단이 세션 잠금을 쥔다(인계 키 `session_lock_by_front`, 세부는 745) | 추천 | — |
| 739 | Windows 워커의 SSH 키 파일 | rcm 이 설치한 sshd 는 전역 `PasswordAuthentication no` · `KbdInteractiveAuthentication no`(`rcm.conf`, `Match` 없음, `sshd -T` 로 확인). 관리자가 아닌 계정은 사용자 `authorized_keys`. 관리자 계정은 설치기의 승격 단계가 `administrators_authorized_keys` 에 한 줄을 넣고, 갱신 · 제거는 다음 승격 실행 때(그동안 `admin_keys_need_elevation`). 관리자 판정은 그룹 소속(`is_admin_member`). 사용자 키 파일이 남에게 쓰기 열려 있으면 `keys_file_shared` | 확정(2026-12-15, Q7 = c) | 추천(a)과 다름. 만료와 떠나기 정리가 늦다 |
| 740 | 망 범주 바꾸기 | `Set-NetConnectionProfile`(프로필은 승격된 쪽이 인터페이스 GUID 로 다시 찾고 이름은 명령에 넣지 않음), 인터페이스 GUID · 프로필 이름 · 전후 범주를 `installed.json` 에 적고, 메인 역할로 정해진 뒤에만 묻는다. 승격 없는 은퇴는 `revert-wanted` 표시를 남기고 다음 승격 실행이 되돌린다 | 추천(Q3 = a 의 방법) | — |
| 741 | 도구 설치의 신뢰 경계 | 워커의 허용 표에 있는 id 만, 표가 정한 argv 만(메인 argv 에서는 id · 판만 읽음), 짝짓기 뒤에만, winget 은 승격하지 않고 절대 경로로. 관문은 `doctor.plan_method` 와 `core/install.parse_tools` 두 곳. 설치는 설치기 콘솔에서만 | 추천 | — |
| 742 | Windows 의 「메인 없음」 판정 | 찾기 성공 + 켜진 IPv4 인터페이스를 모두 센다 · 뺀다로 가르고(가상 · 터널 · 프로필과 게이트웨이 없음은 뺌, 게이트웨이 있는데 프로필 없음은 unsure) 센 것이 모두 Private/Domain + 그 프로필의 유니캐스트 응답 허용(기본값). 조회는 PowerShell 한 번, JSON 파일. 실패는 `windows_unsure`. cygwin · msys 는 `other_none`. `ActiveStore` 로 읽고 차단 규칙 · 제3자 방화벽 · 질의하지 않은 인터페이스는 unsure, 루프백 갈래는 오류가 아님 | 추천 | 요구 5 의 「묻지 않고」를 Windows 에서 조건부로 좁힘 |
| 743 | 말 6 의 범위 | rcm 자체 + 메인 프리셋 도구 + rustup · VS 빌드 도구는 늘 제안(기본 예) | 추천(말 6 의 읽기) | — |
| 744 | 경로 옮기기의 안전 | 작업 상태를 `.moving.json` 에 먼저 적고, 잠금을 쥔 채 옮기고, 잠금을 못 쥐면 작업을 되돌리고(rename 실패면 꺼 둔 채 안내), 새 작업은 꺼진 채 등록했다가 끝에 켠다. 다른 볼륨 · 사람이 적은 경로는 옮기지 않는다. `.moving.json` 의 `phase` 가 `moving` 이거나 읽을 수 없으면 런타임 명령은 종료 1. 설치기 뮤텍스, 이름 닫힌 목록, 원자적 쓰기, 이름마다 다시 해도 같은 결과, rename 실패 때는 작업을 꺼 둔 채 다시 실행을 안내, 끝에 `.moving.json` 을 지움. `phase`(`moving` · `enabling`)로 런타임이 켜진 작업을 막지 않음, 이어 하는 실행은 작업을 꺼 둔 채, 뮤텍스는 `Global\rcm-installer-<SID>` | 추천 | — |
| 745 | Windows rcmw 의 세션 잠금 | 앞단이 잠금을 쥐고 rcmw 의 leaving · left 코드에서만 놓는다. 놓기 전에 Job 이 비기를 기다리고(안 비면 놓지 않음), 새 앞단은 옛 rcmw 의 pid + 생성 시각으로 기다린다. 판 맞춤은 기존 `check_file`(물러서지 않음). 인계 키는 Windows 에만, 벡터의 `windows_keys` | 추천 | — |
| 746 | 승격된 쪽이 믿는 기록 | `%ProgramData%\rcm\installed.json`(승격 단계만 씀, Administrators 만 쓰기). 승격 없는 쪽은 내용 없는 표시만. 이름은 패턴으로 검증하고 실제 규칙을 다시 읽음. 값은 명령 줄 글로 끼우지 않는다. 승격된 자식은 `-EncodedCommand` 로 스크립트와 데이터를 받음, `%ProgramData%\rcm` 은 직접 만들고 검증 | 추천 | — |
| 747 | 관리자 키 줄의 수명 | 30일(관리자가 아닌 계정은 7일 그대로). 7일 전부터 doctor 안내. `expiry-time` 을 받지 않으면 옵션 없이 쓰고 doctor 가 말한다. 떠난 뒤 남는 기간은 최대 30일 | 확정(2026-12-15, Q9) | 739(Q7 = c)의 세부 |

### 11.1 오너의 답

결정 페이지 질문은 아홉이었다. 오너가 2026-12-15 에 모두 답했다. Q1 부터 Q6 까지는 말 5 이고 메모는 없다. Q9 는 5라운드 뒤에 물었고 답은 말 8 이다. Q7 · Q8 은 2라운드 뒤에 물었고 답은 말 7 이다. Q1 · Q5 · Q6 의 답은 1판이 적은 기본값과 다르고 Q7 의 답은 4판의 추천(a)과 다르다.

| 질문 | 오너의 답(말 5 · 말 7) | 기본값과 | 반영한 곳 |
|---|---|---|---|
| Q1 Windows 의 Rust 워커 | b 「이번에 Windows용 rcmw도 짓기」 | 다름 | 결정 711 · 733 · 734 · 735, 4.10, R1 · R2 · R3 |
| Q2 Windows 워커의 SSH | a 「설치기가 sshd 설치」 | 같음 | 결정 722 · 739, 4.4 · 4.7, PR6 · PR9 |
| Q3 메인을 Public 망에 설치 | a 「개인으로 바꿀지 한 번 묻기」 | 같음 | 결정 718 · 740, 4.5, PR7 |
| Q4 dev 로 들이기 | a 「통합 브랜치에 모아 한 PR」 | 같음 | 결정 728, §5 |
| Q5 레인 | b 「모두 short — 빠르지만 실기·엣지 감사를 PR마다 하지 않는다. 마지막 실기에서 한꺼번에 본다.」 | 다름 | 결정 729, §5 |
| Q6 경로 | b 「Windows 관례대로 %LOCALAPPDATA% — %LOCALAPPDATA%\rcm 으로 옮긴다. 기존 Windows 워커를 옮기는 단계가 늘고 문서가 OS별로 갈린다.」 | 다름 | 결정 731 · 732, 4.9, PR3 · PR9 |
| Q7 관리자 계정의 SSH 키 | c 「설치 때 승격 파일에 한 번」 | 추천(a)과 다름 | 결정 739, 4.4, PR6 · PR9 |
| Q8 sshd 측정 | a 「이 PC에 설치해 재기」 | 같음 | §6 의 18. 오너의 답은 「물결 4 앞」 이었다. PR6 의 키 줄 옵션이 측정에 기대므로 물결 2 앞으로 당겼다(RE5). 2026-12-15 첫 UAC 요청은 승인되지 않아 측정은 아직이다. 다음 UAC 는 오너와 시간을 맞춘다 |
| Q9 관리자 키 줄의 수명 | 「30일 (Recommended)」 | 같음 | 결정 747, 4.4 |

## 12. 격리 반박에서 바뀐 것

1라운드(2026-12-15): isolated-verifier 둘(sonnet), 2판 커밋 `eeb388f5` 를 읽음. HIGH 9 · MED 22 · LOW 7. 모두 3판에 반영했다.

반박 번호의 A 와 B 는 격리 검증자 둘을 가른다.

| 반박 | 등급 | 2판 | 3판 | 결정 |
|---|---|---|---|---|
| B1 도구 설치 신뢰 경계 | HIGH | 메인의 id 를 설치 | 허용 표 · 정해진 argv · 짝짓기 뒤 · 승격 안 함 | 741 |
| B2 경로 옮기기 재개 · 도는 워커 | HIGH | 런타임이 옮김, 둘 다 있으면 멈춤 | 런타임은 옛 배치를 읽고, 설치기가 작업을 끄고 `.moving.json` 먼저 | 732 |
| B3 방화벽 규칙이 프로그램에 묶임 | HIGH | 서비스 Python 규칙 | 포트 기준 규칙 | 718 |
| B4 관리자 키 파일을 승격 없이 못 고침 | HIGH | `administrators_authorized_keys` | `rcm.conf` 의 `Match User` 로 사용자 파일 | 739 |
| B5 R1 이 오류 0 을 못 만듦 | HIGH | R1 = 층 + 오류 0 | R1 = 층 + 자리표시 | 733 |
| B6 R2 e2e 가 R3 관문을 기다림 | HIGH | 관문 R3 | 관문 · PE · `.exe` 를 R2 로 | 733 |
| B7 「0대」 를 믿어 메인 둘 | HIGH | win32 → none_seen | 조건부, 아니면 묻기 | 742 |
| B8 변이가 맥에서 안 잡힘 | HIGH | `win` 행만 | 변이마다 단위 짝 | §7 변이 표 |
| A1 종료 코드 | HIGH | WM42 · WM45 종료 2 | 설치기 1 · setup 2 | — |
| A2 `[[tools]]` 새 모양 | MED | 표 값 | OS 키만 더함 | 737 |
| A3 464 · 483 을 말하지 않음 | MED | — | §1 · 731 에 적음 | 731 |
| A4 Rust 거절의 자리 | MED | cli 관문 | `worker_launch`, R2 | — |
| A5 cygwin · msys | MED | — | `other_none` | 742 |
| A6 · B9 같은 물결의 의존 | MED | PR1 · PR2 병렬, PR8 3 | PR2 를 PR1 에, PR8 3b | — |
| A7 PR3 의 파일 | MED | 셋 | 26 파일, 1b | — |
| A8 문서 시험이 PR 마다 빨강 | MED | PR10 에 몰아 | 동작 PR 이 같이 고침 | — |
| A9 POSIX 확인이 늦음 | MED | 물결 1 만 | 물결마다 셋(§6 4 · 6 · 9) | — |
| A10 실기 표시 | MED | `(live)` 앞 | 끝에 | — |
| A11 WM34 · WM91 의 PR | MED | PR6 | PR9 · 둘로 나눔 | — |
| A12 말 6 을 좁힘 · VS 도구 | MED | 프리셋이 원할 때만 | 늘 제안, VS 빌드 도구 포함 | 743 |
| A13 시험 준비 | MED | 읽기 전용 · 승격 | 거부 ACE · 가짜 승격 | — |
| A14 종류 칸 · 빠진 되돌릴 수 없음 | MED | 없음 | 종류 칸, WM99 · WM100 · WM101 | — |
| A15 mDNS 막힘 | MED | 재지 않음 | F53 실측, 인터페이스마다, 묻기 | 742 |
| B10 잠금이 데이터를 막음 · 재시작 틈 | MED | 자리 0 | `2**40`, 앞단이 쥠 | 738 |
| B11 TIME_WAIT | MED | — | 15초 다시 바인드 | — |
| B12 범주 바꾸기 방법 · 되돌리기 | MED | netsh | `Set-NetConnectionProfile`, 적고 되돌림 | 740 |
| B13 sshd 규칙 프로필 | MED | — | Private · Domain | 739 |
| B14 관찰 못 하는 행 | MED | — | WM44 · WM45 · WM52 · WM79 · WM2 고침 | — |
| B15 Windows rcmw 를 릴리스 때 처음 지음 | MED | release.yml 만 | `ci.yml` 수동 잡, §6 9 | 735 |
| B16 치우기 뿌리 · 반쯤 떠난 뒤 짝짓기 | MED | — | 워커 폴더만, WM98 | — |
| A16 줄 번호 | LOW | — | 고침 | — |
| A17 리눅스 rcmw | LOW | 맥 · 리눅스 | macOS arm64 | — |
| A18 변이 이름 · PR | LOW | 둘에 걸침 | 하나씩 | — |
| A19 dev 앞 오너 확인 | LOW | 없음 | §6 15 | — |
| A20 WM2 · WM53 | LOW | — | 고침 | — |
| B17 「바이트 같음」 | LOW | 바이트 | 동작 같음(골든) | — |
| B18 판 폴더 정리 | LOW | — | 둘만 남김 | — |

2라운드(2026-12-15): isolated-verifier 둘(sonnet), 3판 커밋 `57d93198` 을 읽음. HIGH 4 · MED 16 · LOW 9. RB10 의 원격 주소 범위 하나만 받아들이고 고치지 않았다(§9). 나머지는 4판에 반영했다.

| 반박 | 등급 | 3판 | 4판 | 결정 |
|---|---|---|---|---|
| RB1 승격된 winget 이 심긴 파일을 돌림 | HIGH | VS 도구를 승격 단계에서 winget | winget 은 승격하지 않음, 절대 경로 | 741 |
| RB2 Tailscale 이 Private 이라 Public LAN 에서 메인 둘 | HIGH | 쓴 인터페이스 가운데 하나라도 Private | 가상 · 터널 제외, 모두 Private/Domain | 742 |
| RB3 관리자 키를 사용자 파일로 = UAC 우회 | HIGH | `Match User` 로 사용자 파일(추천) | 관리자 계정은 키를 넣지 않음, ⛔ 로 오너에게 | 739 |
| RB4 옮기기 실패 때 작업이 꺼진 채 | HIGH | 끄고 실패면 종료 1 | 상태를 먼저 적고 되돌림, 꺼진 채 등록 | 744 |
| RB5 옮기는 동안 다른 명령 | MED | 잠금을 볼 뿐 | 잠금을 쥔 채, `.moving.json` 이면 런타임 종료 1, 다른 볼륨 | 744 |
| RB6 설정에 적힌 옛 경로 | MED | — | 그 이름은 옮기지 않음 | 744 |
| RB7 잠금 fd 의 위치 | MED | 자리만 | seek 후 0 으로 되돌림 | 738 |
| RB8 앞단 잠금의 떠나기 · 강제 종료 · 판 차이 | MED | — | 떠나기 코드, pid 기다림, 판 같음 | 745 |
| RB9 sshd 설정의 뜻 | MED | `Match User` | 전역 한 줄, `Match` 없음, 다시 띄움, 측정 단계 | 739 |
| RB10 승격 없는 은퇴 · 색인 · 같은 이름 규칙 | MED | 은퇴가 되돌림 | `revert-pending.json`, 프로필 이름, 기록한 이름만 | 718 · 740 |
| RB11 방화벽 판단을 글로 읽음 | MED | `netsh` | PowerShell 속성, 실패는 unsure | 742 |
| RB12 VS 작업 부하와 argv 꼴 | MED | 한 가지 꼴 | 도구마다 워커가 정한 argv | 741 |
| RB13 오래된 판 설치 | LOW | 판 정규식 | 동의 화면에 판을 보임 | 741 |
| RA1 이유 어휘의 닫힌 집합 | MED | `sshfiles.py` 만 | 다섯 자리와 시험, 옛 `windows` 받기 | 739 |
| RA2 `install_argv` 의 모양 | MED | 문자열 목록 | 단계 목록, `install_admin` 무시 | 737 |
| RA3 M8 설치 길 | MED | 새 함수 | `doctor.py` 에 관문 | 741 |
| RA4 행의 PR | MED | PR7 | PR7 · PR8 · PR9 로 나눔 | — |
| RA5 찾기 앞 Public 질문 | MED | 찾기 앞 | 메인으로 정한 뒤, 기본 규칙으로 조건 셋째 | 740 · 742 |
| RA6 `rcm setup` 의 승격 | MED | 근거 없는 종료 2 | PR7 이 승격을 더함, 종료 1 | — |
| RA7 sshd 를 잴 곳 | MED | PR6 | PR9 앞 측정 단계(오너 동의) | 739 |
| RA8 변이 짝이 단위가 아님 | MED | e2e · win 짝 | 단위 행 WM130 ~ WM132 | — |
| RA9 718 · 719 의 글 | LOW | 옛 글 | 고침 | 718 · 719 |
| RA10 `mdns.py` 의 PR | LOW | PR8 | PR4 | 719 |
| RA11 같이 도는 칸 | LOW | R1 · R3 | — | — |
| RA12 F56 의 셈 | LOW | 79곳 | 77곳, Python 16 · 글 10 | — |
| RA13 F8 의 줄 | LOW | 1503 | 1496-1497 | — |
| RA14 인계 키의 POSIX | LOW | — | Windows 에만 | 745 |
| RA15 F53 의 출처 | LOW | 스크립트 | 측정 방법을 적음 | — |
| RA16 예시 설정 · `bin_dirs` | LOW | — | PR9 에 더함 | 737 |

3라운드(2026-12-15): isolated-verifier 둘(sonnet), 4판 커밋 `cb9246a2` 와 3판에서 바뀐 곳을 읽음. HIGH 5 · MED 18 · LOW 6. 모두 5판에 반영했다. 그 사이 오너가 739(Q7 = c)와 sshd 측정(Q8 = a)에 답했다.

| 반박 | 등급 | 4판 | 5판 | 결정 |
|---|---|---|---|---|
| RD1 · RC4 승격된 쪽이 사용자 자리의 기록을 따름 | HIGH | `state\*.json` | `%ProgramData%\rcm\installed.json`, 표시만, 이름 검증 | 746 |
| RD2 SSID 가 승격된 명령에 끼어듦 | HIGH | `-Name <프로필 이름>` | JSON 파일, GUID 로 찾음 | 746 |
| RD3 기본 mDNS 규칙은 Python 을 들이지 않음 | HIGH | 5353 들어옴 규칙 | 유니캐스트 응답 허용(F66 · F67) | 742 |
| RC1 없는 함수에 관문 | HIGH | `install_plan` | `plan_method` · `parse_tools`, `install_os_key` | 741 |
| RC2 판 맞춤이 이미 있음 · 물러서지 않음 | HIGH | Python 으로 물러섬 | 기존 `check_file`, 멈춤 | 745 |
| RD4 세지 않은 인터페이스 | MED | 걸러서 셈 | 모두 셈 · 뺌, 식별 중이면 unsure, GUID | 742 |
| RD5 · RC8 pid 재사용 | MED | pid | pid + 생성 시각, 핸들 | 745 |
| RD6 · RC8 Job 이 안 빔 · 종료 코드 | MED | — | 놓지 않음, 코드 둘, 종료 0 | 745 |
| RC9 Rust 떠나기 두 갈래 | MED | 코드 하나 | leaving · left | 745 |
| RD7 `.moving.json` 이 깨짐 · 다시 함 · 되풀이 | MED | — | 원자적, 이름마다 같은 결과, 작업 꺼 둠 | 744 |
| RD8 설치기 둘 | MED | — | 뮤텍스, 이번에 만든 것만 지움 | 744 |
| RC3 6 과 7 사이 | MED | 6 에서 지움 | 7(끝)에서 지움 | 744 |
| RD9 · RC6 관리자 판정 | MED | — | `is_admin_member`, 실패면 관리자 | 739 |
| RC7 관리자 계정에 쓸모없는 sshd | MED | 키 없음 | 오너 답 c 로 승격 파일에 한 번 | 739 |
| RD10 `sshd_config` 가 없음 · 다시 실행 | MED | — | 시작했다 멈춤, `sshd -T` 셋 확인 | 739 |
| RD11 · RC5 기록 없는 규칙 · 중간 실패 | MED | 기록만 봄 | 의도 먼저, 같으면 받아들임, 처음 실패에서 멈춤 | 746 |
| RC10 인계 키 벡터 | MED | 그대로 | `windows_keys` | 745 |
| RC11 739 답과 측정의 순서 | MED | 15행 | 답 받음, 18 을 물결 2 앞으로 | — |
| RC12 `revert-pending` 의 주인 | MED | PR7 · PR8 | PR7 이 모양, PR8 은 표시, PR9 행 | 746 |
| RD12 설치하는 자리 · UAC | LOW | — | 설치기 콘솔에서만, 동의 화면 | 741 |
| RD13 PowerShell JSON | LOW | — | `@()` · UTF-8 파일 · 정수 · 한국어 | 742 |
| RC13 파일 목록 | LOW | — | 더함 | — |
| RC14 옛 글자 | LOW | `program=` | `-Program Any`, 새 이름 | — |
| RC15 rcm 작업 예외 | LOW | — | 인자만 다르면 rcm 작업 | — |
| RC16 sshd 측정 전 설계 | LOW | — | 18 을 물결 2 앞으로 | — |

4라운드(2026-12-15): isolated-verifier 둘(sonnet), 5판 커밋 `d3e28c35` 과 4판에서 바뀐 곳을 읽음. HIGH 3 · MED 10 · LOW 6. 모두 6판에 반영했다. RF1 의 「같은 사용자의 악성 프로그램」 부분은 받아들였다(§9).

| 반박 | 등급 | 5판 | 6판 | 결정 |
|---|---|---|---|---|
| RE1 · RF4 켠 작업이 표지에 막힘 · 이어 하는 실행 | HIGH · MED | 7 에서 표지 지움 | `phase`, 6 에서 enabling, 8 에서 지움, 이어 하는 실행은 꺼 둠 | 744 |
| RF1 승격된 쪽에 넘기는 스크립트 · 데이터 · 키 | HIGH | JSON 파일 | `-EncodedCommand`, 키 지문 확인, 키 줄 검증, 받아들인 범위 | 746 · 739 |
| RF2 차단 규칙 · 그룹 정책 · 제3자 방화벽 | HIGH | 프로필 값만 | `ActiveStore`, 차단 규칙, 제3자, unsure | 742 |
| RE2 `--apply-ssh-key` 의 주인 | MED | PR7 | PR9, 표시는 PR5 · PR6 | 739 |
| RE3 sshd 설치 기록의 순서 | MED | — | 「설치하는 중」 먼저 | 739 |
| RE4 · RF5 설치기 단계와 승격 한 번 | MED | 셋이 어긋남 | 4.7 의 단계 표, 승격된 자식이 잠금 | — |
| RE5 측정 뒤 이 PC 의 상태 · 시기 | MED | — | 18 에 전후 상태, 시기 바뀐 것을 §11.1 에 | — |
| RE6 질의하지 않은 인터페이스 | MED | 행 없음 | unsure, WM163 | 742 |
| RF3 `%ProgramData%\rcm` 을 미리 만듦 | MED | — | 직접 만들고 검증 | 746 |
| RF6 관리자 키 수명 | MED | — | 30일 | 747 |
| RF7 루프백 갈래 | MED | — | 오류 아님 | 742 |
| RE7 WM115 의 되돌리기 | LOW | 한 행 | WM164 로 나눔 | — |
| RE8 F68 의 줄 | LOW | 404-414 | 414 | — |
| RE9 WM125 · WM126 | LOW | 섞임 | 나눔 · 남는 항목 | — |
| RF8 앞단 스스로 끝남 | LOW | 빠짐 | 같은 규칙 | 745 |
| RF9 뮤텍스 범위 | LOW | `Local\` | `Global\…-<SID>` | 744 |
| RF10 의도 항목 · 포트 범위 | LOW | — | 지움 · 1~65535 | 746 |

5라운드(2026-12-15): isolated-verifier 둘(sonnet), 6판 커밋 `bd1d78c8` 과 5판에서 바뀐 곳을 읽음. HIGH 1 · MED 9 · LOW 6. 모두 7판에 반영했다. RH5 는 오너에게 물어 30일로 확정했다(Q9).

| 반박 | 등급 | 6판 | 7판 | 결정 |
|---|---|---|---|---|
| RG1 · RH4 옮기기가 잡 기다림보다 앞 | HIGH · MED | 옮기기 → 기다림 | 기다림 → 옮기기, 옛 배치에 서버 작업 없음 | 744 |
| RG2 · RH1 · RG5 뮤텍스 앞의 짝짓기 | MED · LOW | 3 에서 뮤텍스 | 1 에서 뮤텍스, 옮기다 멈춘 PC 는 짝짓기를 뒤로 | 744 |
| RG3 되돌리기가 새 규칙을 지움 | MED | 맨 끝 | 방화벽 앞 | 746 |
| RG4 `--apply-ssh-key` 의 파일 | MED | `cli.py` 만 | `setup.py` · 새 모듈 | — |
| RH2 · RG6 6 과 7 사이 | MED · LOW | 알림 없음 | doctor 줄, `/Run` 은 돌지 않을 때만, WM116 나눔 | 744 |
| RH3 인코딩된 명령의 크기 · 결과 | MED | 스크립트 전부 | 시작 스크립트 + 해시, 길이 검사, `last-elevated.json` | 746 |
| RH5 관리자 키 30일 | MED | 추천 | 오너 확정(Q9) | 747 |
| RH6 키 파일 ACL · 옆으로 옮기기 실패 | MED | — | ACL 다시 주고 다시 읽음, 실패면 종료 1 | 739 · 746 |
| RG7 만료의 출처 | LOW | 지문만 | 넣은 시각 · 만료 시각 | 747 |
| RH7 들어오는 연결 모두 차단 | LOW | — | `AllowInboundRules`, SecurityCenter2 못 읽으면 unsure | 742 |
| RH8 다른 관리자 계정 · `installed.json` 동시 고침 | LOW | — | 거절, `Global\rcm-programdata` | 746 |
| RH9 사람이 나중에 설치한 sshd | LOW | — | 설치 전 상태를 적음 | 739 |

6라운드(2026-12-15): isolated-verifier 둘(sonnet), 7판 커밋 `61ad603e` 과 6판에서 바뀐 곳을 읽음. HIGH 1(두 표가 같은 것) · MED 6 · LOW 6. 모두 8판에 반영했다. 2초 창과 sshd 손 설치 경우는 받아들였다(§9).

| 반박 | 등급 | 7판 | 8판 | 결정 |
|---|---|---|---|---|
| RI1 · RJ1 옮기는 워커의 잡을 기다리지 않음 | HIGH | 메인의 큐 기다림만 | 워커 쪽 쉼(메인 기록 + 프로세스 트리), 30분, 아니면 종료 1 | 744 |
| RI2 · RJ2 지난 결과 파일 | MED | id 없음 | 실행 id, 종료 코드가 이김 | 746 |
| RJ3 다시 메인이 될 때의 범주 | MED | 되돌린 뒤 묻지 않음 | 되돌린 뒤의 범주로 묻기 | 740 |
| RI4 · RJ4 다른 관리자 판정 | MED | 표시를 쓴 계정 | `installed.json` 의 SID, PR7 · PR9 | 746 |
| RJ5 `%ProgramData%\rcm` 읽기 | MED | 쓰기만 말함 | Users 읽기와 실행 | 746 |
| RI3 뮤텍스 먼저 · 짝짓기 미루기 행 | MED | 없음 | WM182, 변이 | 744 |
| RJ6 `rcm-programdata` 뮤텍스 | LOW | — | 고치는 동안만, 30초, 버려진 것 | 746 |
| RJ7 · RI6 해시 세부 | LOW | — | 바이트로 한 번 읽음, 인자 전체 길이, 해시의 뜻 | 746 |
| RI5 옛 참조 | LOW | 4.7 의 3 | 4.7 의 1 | — |
| RI7 · RJ8 변이 · WM176 | LOW | — | 변이 여섯, WM176 나눔(WM186), §9 | — |

7라운드(2026-12-15, 마무리): isolated-verifier 둘(sonnet), 8판 커밋 `3b5f32a9` 과 7판에서 바뀐 곳을 읽음. HIGH 0 · MED 6 · LOW 7. 두 표 모두 HIGH 가 없어 라운드를 닫았다. MED · LOW 는 모두 9판에 반영했다.

| 반박 | 등급 | 8판 | 9판 | 결정 |
|---|---|---|---|---|
| RL1 워커 토큰으로 부를 API | MED | 이름 없음 | `GET /api/status` 의 레인, 매칭 규칙 | 744 |
| RL2 모름을 쉼으로 읽음 | MED | — | 모름은 쉬지 않음, WM172 의 경우 | 744 |
| RL3 기다리는 동안 죽음 | MED | `moving` 먼저 | `waiting` 먼저, 멈춘 뒤 `moving`, WM188 | 744 |
| RK1 · RL4 메인 쪽 잡 기다림의 행 | MED | WM172 를 바꿔 씀 | WM187 로 되살림, 변이 짝 | 744 |
| RL5 2초 창의 이유 | MED | 좁다 | 시한, 밀려 있으면 늘 생김을 §9 에 | 744 |
| RL6 · RK2 SID 가 없을 때 · 두 번째 사용자 | MED · LOW | — | 없으면 거절, 다른 계정 설치기 거절 | 746 |
| RL7 범주 질문의 대상 | LOW | — | 기록 GUID = 메인 인터페이스, 지금 범주 = 바꾼 뒤 | 740 |
| RL8 뮤텍스 읽기 쪽 · 거부 · DACL | LOW | — | 읽기는 다시 읽기, 거부는 종료 1, DACL | 746 |
| RL9 · RK3 BOM · 워커 프로세스 찾기 · 이어 하기 | LOW | — | BOM 뗌, `EnginePID`, 이어 하면 기다리지 않음 | 744 · 746 |
| RK4 PR9 의 뮤텍스 | LOW | — | PR7 도우미를 씀 | 746 |

## 13. 구현하며 바뀐 것 (Changed while implementing)

승인 때는 비어 있다. PR 마다 이 명세와 달라진 것을 여기에 적는다. PR4 의 build-lead 가 grep 으로 만드는 파일 바꾸기와 지우기 자리 목록(F17)과 §6 의 18 이 잰 sshd 결과(4.4)가 이 절에 들어간다.

### 13.1 §6 의 18 — 이 PC 에서 잰 sshd (2026-12-15)

Windows 11 Pro 10.0.26300 에 OpenSSH 서버를 기능으로 깔고 관리자 권한 PowerShell 에서 쟀다. 판은 `OpenSSH_9.5p2` 다. `sshd_config` 는 서비스를 처음 켤 때 생긴다.

| 잰 것 | 결과 | 설계에 주는 것 |
|---|---|---|
| `Include C:/ProgramData/ssh/rcm.conf` 를 맨 앞에 두고 `sshd -T` | 비밀번호와 키보드 대화형 인증이 `yes` 로 남는다. 줄이 무시된다 | 드라이브 문자를 붙인 경로는 쓰지 않는다 |
| `Include __PROGRAMDATA__/ssh/rcm.conf` | 위와 같이 무시된다 | 쓰지 않는다 |
| `Include rcm.conf` | 둘 다 `no` 가 된다 | 설치기는 이 줄을 쓴다. 상대 경로는 `%ProgramData%\ssh` 를 기준으로 읽힌다 |
| `Include /ProgramData/ssh/rcm.conf` | 둘 다 `no` 가 된다 | 쓸 수 있지만 위 줄을 고른다 |
| `administrators_authorized_keys` 의 `restrict,pty` 키 | 로그인된다 | 4.4 그대로 |
| 같은 키에 `expiry-time` 이 하루 뒤 | 로그인된다 | 결정 747 의 30일 줄이 그대로 돈다 |
| 같은 키에 `expiry-time` 이 하루 전 | 거부된다 | 만료가 실제로 막는다 |

잰 뒤에 `rcm.conf`, `Include` 줄, `administrators_authorized_keys` 를 지웠다. 오너 답대로 OpenSSH 서버 기능은 남겼다. 방화벽 규칙 `OpenSSH-Server-In-TCP` 는 개인과 도메인 프로필에만 열려 있다.

### 13.2 PR1 (`fix/win-v1-modules-import-and-lock`, 머리 `7b4afeac`)

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세에 없음 | `winfiles.lock_attempt(path)` | `lock_state` 만 있다 | `lock_state` 는 `lock_attempt` 를 감싼다. `config_lock` 과 `leave_marker` 는 `lock_attempt` 를 부른다 | 「잠글 수 없음 (EACCES)」 줄과 알리미 기록에 errno 이름을 싣는다 |
| 명세에 없음 | `leave_marker.release_lock` | 잠금 자리 여섯 곳만 있다 | Windows 는 잠금을 풀고 닫는다. 닫다가 난 `OSError` 는 두 OS 모두 삼킨다 | Windows 는 잠긴 채 닫힌 핸들의 잠금을 언제 풀지 정해 두지 않았다 |
| 명세와 다름 | WM2 시험 | Windows 전체 시험 실패 0 | 시험은 Windows 시험 파일이 모이는지만 본다. 전체 실행은 아래 기록으로 남긴다 | 전체 실행을 시험 안의 시험으로 둘 수 없다 |
| 명세에 없음 | 낡은 변이 넷의 기준 줄 | 없음 | `m9-db-world-readable`, `win-ctrl-break-kills-the-worker`, `leave-lock-file-removed`, `m7-doctor-installs-for-a-preset-that-never-comes` 를 다시 맞췄다. 지키는 규칙은 같다 | 앞의 둘과 세 번째는 이 PR 이 줄을 옮겼다. 마지막 것은 이미 낡아 있었다 |
| 명세에 없음 | `test_ctrl_break_stops_a_worker_like_sigterm` | 없음 | 워커가 도는 동안 처리기를 읽는다. 비교하는 사실은 같다 | 1.0.0 의 `cmd_worker` 는 끝날 때 처리기를 되돌린다. 그래서 이 시험은 cli 가 Windows 에서 import 되자마자 빨갰다 |
| 명세에 없음 | `.gitattributes` 의 `*.ps1 text eol=lf` | 없음 | 더했다 | `core.autocrlf=true` 체크아웃에서 `test_nw108` 이 실패했다 |

WM2 실행 기록(머리 `7b4afeac`, 이 PC): `pytest tests/test_win_*.py tests/test_windows_wsl*.py tests/test_docs_windows_*.py tests/test_m14_pr1_*.py -rs` 가 1327 통과, 1 실패, 23 건너뜀이다. 실패는 `test_nw134` 하나이고 원인은 `rcm-native-worker.ps1` 의 `$Version = '0.15.1'` 이다. F26 대로 PR9 가 고친다. 건너뜀 23 은 Linux 스크립트 18, 작업 스케줄러 환경 변수 2, POSIX 워커 1, Windows 밖 전용 1, 긴 경로 설정 1 이다.
