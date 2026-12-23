# M17 작업 명세: Windows 가 메인이 된다

> 이 문서는 M17 의 작업 명세 9판이다. 1판은 커밋하지 않은 글이다. 2판은 커밋 `eeb388f5` 이고 오너가 결정 페이지에 한 답(말 5)과 필수 항목 설치 요구(말 6)를 반영했다. 3판은 커밋 `57d93198` 이고 2판에 대한 1라운드 격리 반박(§12)을 반영했다. 4판은 커밋 `cb9246a2` 이고 3판에 대한 2라운드 격리 반박(§12)을 반영했다. 5판은 커밋 `d3e28c35` 이고 4판에 대한 3라운드 격리 반박(§12)과 오너가 결정 페이지의 두 질문에 한 답(말 7)을 반영했다. 6판은 커밋 `bd1d78c8` 이고 5판에 대한 4라운드 격리 반박(§12)을 반영했다. 7판은 커밋 `61ad603e` 이고 6판에 대한 5라운드 격리 반박(§12)과 오너의 답(말 8)을 반영했다. 8판은 커밋 `3b5f32a9` 이고 7판에 대한 6라운드 격리 반박(§12)을 반영했다. 9판은 8판에 대한 7라운드(마무리) 격리 반박의 MED · LOW 를 반영했다. 7라운드는 HIGH 가 0 이었다. 코드 핀은 `c82a360a` 다. 이 커밋은 통합 브랜치 `feat/windows-native-worker-together` 에 있다. 그 브랜치는 M5y 통합 브랜치에 origin/dev 의 `8d0857d9` 를 합친 것이다. `8d0857d9` 는 rcm 1.0.0 이다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. 경로 `src/` 는 `src/remote_ci_monitor/` 를 줄여 쓴 것이다.
>
> 결정 번호는 748 부터 785 까지 쓴다. 762 는 769 로 바뀌어 비어 있다. 시나리오 접두어는 `WM` 이다. `tools/scenario_trace.py --prefix-usage WM` 은 이 접두어를 쓰는 시험이 0건이라고 답했다.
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
>    - Q7 = c 「설치 때 승격 파일에 한 번 — 설치기가 승격 단계에서 키를 administrators_authorized_keys에 한 번 넣습니다. 키 갱신과 제거는 다음 승격 실행 때 되므로 만료와 떠나기 정리가 늦습니다.」(결정 777)
>    - Q8 = a 「이 PC에 설치해 재기 (Recommended) — 물결 4 앞에서 제가 UAC 창을 띄우면 오너가 승인합니다. 키 전용 설정, Include, expiry-time 을 sshd -T 로 재고 결과를 §13에 적습니다.」(sshd 측정)
> 8. 결정 785 에 한 답(2026-12-15, 5라운드 뒤): Q9 = 「30일 (Recommended) — 한 달에 한 번 설치기를 다시 실행(UAC 한 번)하면 됩니다. 7일 전부터 doctor와 웹이 알려 줍니다. 떠난 뒤 남는 기간이 최대 30일입니다.」
>
> Q1 · Q5 · Q6 의 답은 계획의 기본값과 다르다. 그래서 경로(4.9), Rust 워커(4.10), 필수 항목 설치(4.11)를 더하고 §5 를 다시 썼다. §6 과 §11 의 표도 새 §5 에 맞게 바꿨다. 4.11 은 말 6 을 따른다. 말 7 의 Q7 답은 4판이 추천한 a 와 달라서 4.4 와 결정 777 를 고쳤다. Q8 답은 §6 의 18 에 반영했다.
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

Windows 11 컴퓨터가 macOS 컴퓨터와 같은 자리에 선다. 같은 망에서 첫 번째로 켜진 컴퓨터는 묻지 않고 메인이 된다. 다만 Windows 에서는 메인이 없다는 판정을 믿을 수 있을 때만 묻지 않는다(4.6, 결정 780). 메인이 이미 있으면 그 컴퓨터는 워커가 된다. 여기서 메인은 코디네이터, 곧 서버를 돌리는 컴퓨터다. 첫 컴퓨터가 되는 메인은 코디네이터와 워커를 함께 맡는다.

짝지은 Windows 워커는 메인을 넘겨받을 수 있고 Windows 메인은 맥에 메인을 넘길 수 있다. 1.0.0 은 떠나기, SSH 준비, 메인 되기, 한 줄 설치, 제자리 업그레이드를 macOS 와 Linux 에만 지었다. 이 계획은 그 다섯 가지를 Windows 에서도 하게 한다.

M5y 의 결정 448 은 Windows 에서 코디네이터 명령을 거절하기로 했고 M9 의 결정 585 는 Windows 가 메인이 되지 않기로 했다. 이 계획은 그 두 결정을 뒤집는다. Rust 로 짠 워커(`rcmw`)도 Windows 용으로 짓는다. 그래서 결정 448 의 Rust 워커 절반도 뒤집는다(결정 749, 오너의 답 Q1 = b).

바뀌지 않는 것은 DB v27, `/api/status` 의 schema_version 1, 워커 프로토콜 2, 종료 코드다. 릴리스는 1.1.0 이다.

## 1. 출처와 오너 결정

아래 표는 오너가 원한 것마다 어느 말과 요구에서 나왔고 이 계획의 어느 결정과 어느 PR 이 맡는지 보여 준다. PR 은 풀 리퀘스트이고 PR1, PR3 부터 PR10 까지, R1 부터 R3 까지가 이 명세의 구현 단위다(§5). 옛 PR2 는 PR1 에 합쳐서 번호만 비어 있다. R1 부터 R3 은 Windows 용 Rust 워커를 짓는다(4.10). 표의 「서브」는 요구 2 의 서브워커다. 이 계획에서는 짝지은 워커가 메인을 넘겨받는 것으로 푼다(§4.6).

| 원하는 것 | 말 | 이 계획이 정하는 것 |
|---|---|---|
| Windows 도 메인이 된다 | 말 2, 말 3 「3 번」 | 결정 748 · 758 · PR4 · PR7 · PR8 |
| 맥과 Windows 가 원활히 연결 | 말 1 | 양방향 시나리오(맥 메인 + Windows 워커, Windows 메인 + 맥 워커, 두 방향 메인 교체) — §7 (live) 행 |
| 첫 컴퓨터가 메인 | 요구 5 · 말 3 | 결정 758 · 780 · PR8 |
| 서브가 메인으로 | 요구 2 | 결정 759 · PR8 |
| 연결 즉시 SSH | 요구 7 | 결정 760 · 777 · PR6 · PR9 |
| 내려받아 실행 | 요구 1 | 결정 761 · PR9 |
| 메인 버전을 따라감 | 요구 11 | 이미 M5y PR8 이 한다. Windows 메인은 PR9 의 제자리 업그레이드로 올린다 |
| Windows 용 Rust 워커 | 말 5 Q1 = b | 결정 749 · 771 · 772 · 773 · R1 · R2 · R3 |
| 경로를 Windows 관례로 | 말 5 Q6 = b | 결정 769 · 770 · PR3 · PR9 |
| 처음 설치할 때 없는 필수 항목 설치 | 말 6 · 요구 10 | 결정 774 · 775 · 779 · 781 · PR9 |
| 1.1.0 | 말 3 | §5 마지막 줄 |
| 개발·시험 방식 | 말 4 | §5 「누가 짓고 누가 시험하나」 |

2026-12-15 에 오너는 말 3 에서 범위를 3번으로, 릴리스를 1.1.0 으로 정했다. 말 4 에서는 개발을 Sonnet high 병렬로, 시험을 격리 Sonnet 으로 정했다. 이 셋은 확정이다. 말 5 에서는 결정 페이지의 여섯 질문에 답했고 말 6 에서는 필수 항목 설치를 요구했다. 말 7 에서는 2라운드 뒤에 더한 두 질문(Q7 · Q8)에 답했다. 이 셋도 확정이다.

이 계획이 뒤집는 것은 결정 448 의 코디네이터 절반(`docs/m5y-workplan.md:1204`)과 결정 585(`docs/m9-workplan.md:1619`)다. `PLAN.md` 19, 40, 684 줄의 「코디네이터는 macOS 와 Linux 전용」 문장도 뒤집는다. 결정 448 의 Rust 워커 절반도 뒤집는다. 1판은 그 절반을 남겼으나 오너가 Q1 에서 Windows 용 `rcmw` 를 짓기로 했다(결정 749). Q6 의 경로 답은 M5y 결정 464 도 뒤집는다. 결정 464 는 설정과 데이터의 자리에 관한 결정이고 버린 안은 `%APPDATA%` 였다(`docs/m5y-workplan.md:1220`). 결정 483 의 「설정과 데이터는 464 대로」 절(`docs/m5y-workplan.md:1239`)도 같이 뒤집는다(결정 769).

**말 6 을 어떻게 읽었나.** 「필수 항목」을 두 가지로 읽는다. 하나는 rcm 이 도는 데 필요한 것이고 Python 과 Git 이다. 다른 하나는 이 컴퓨터가 빌드 머신으로 쓰일 때 필요한 개발 도구다. Rust(rustup)는 오너가 예로 든 항목이라서 메인의 프리셋과 상관없이 늘 제안한다. 기본 답은 예다. rustup 의 msvc 툴체인은 Visual Studio C++ 빌드 도구가 있어야 하므로 그 도구도 같은 목록에 든다(결정 781).

## 2. 범위

범위는 세 갈래로 나뉜다.

- rcm 은 이 명세의 PR1 과 PR3 부터 PR10 까지, R1 부터 R3 까지를 짓는다.
- 오너는 결정 페이지에 답했다(말 5). 맥미니에서 하는 실기, 곧 실제 기계에서 돌리는 시험도 오너 몫이다. 맥미니의 rcm 업그레이드와 메인 교체 시험은 오너가 허락한 때만 한다. 이 명세를 쓴 Windows 컴퓨터(이하 이 PC)에서 사용자 계정 컨트롤(UAC) 승인을 누르는 것도 오너다.
- 이 명세는 Windows 10 과 ARM64 를 다루지 않는다. 이 둘은 M5y 와 같다. 짓는 Windows 용 Rust 워커의 대상은 `x86_64-pc-windows-msvc` 하나다(결정 749). Windows 서비스 제어 관리자(SCM)에 서비스로 등록하는 일도 하지 않고 작업 스케줄러를 쓴다(결정 755).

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
| F11 | 떠나기 치우기는 12 이름을 `.rcm-left-<hex>/` 로 rename 하고, rename 이 실패하면 설정 잠금을 쥔 채 제자리에서 지운다 | `src/leave_cleanup.py:50-63`, `:268-300`, `:293-297` | Windows 에서 rename 실패 = 누가 핸들을 쥠. 제자리 삭제도 반쯤 실패한다. PR5: 재시도(`winfiles.rename` 2초) 뒤에도 안 되면 제자리 삭제하지 않고 표지를 남겨 다음 기동이 잇는다(754) |
| F12 | `leave._spawn` 은 `start_new_session=True`(Windows 에서 무시) | `src/leave.py:136` | PR5: `winproc.spawn` |
| F13 | 서버 신원 키: `O_NOFOLLOW`/`ELOOP`, `S_IMODE & 0o077` 검사(변이 `pair-key-mode-not-checked`), `os.fchmod`(Windows 에 없음), `os.link(tmp, final)` | `src/pairing.py:92-194`(`os.link` 는 194), `:113` | PR4: Windows 는 `winfiles.create_private` 로 만들고 `private_problem` 으로 읽기 전에 본다. 권한 비트 검사는 POSIX 에만 |
| F14 | 서버 `data_dir` 을 `mkdir(parents=True, exist_ok=True)` 로만 만든다 | `src/server.py:8706` | PR4: Windows 는 `winfiles.make_private_folder` |
| F15 | `RcmHTTPServer.allow_reuse_address` 만 씀. Windows 의 `SO_REUSEADDR` 는 두 번째 프로세스가 같은 포트에 바인드하게 둔다 | `src/server.py:8613`(클래스), `:8615`(속성) | PR4: Windows 는 `allow_reuse_address = False` + `SO_EXCLUSIVEADDRUSE`(763). 「8787 이 비었으면 메인」(`src/setup.py:1533-1553`) 판정의 바탕 |
| F16 | `rcm reload` 는 HTTP(`POST /reload`). SIGHUP 은 `hasattr` 로 감쌌다 | `src/cli.py:2898-2941`, `src/server.py:8809-8829` | Windows 에서 손댈 것 없음 |
| F17 | 서버의 지우기 · 바꾸기 약 61 자리가 재시도 없는 `rmtree`/`replace`/`unlink`/`rename`(예 `store.py:1606`, `janitor.py:190`, `server.py:3376,3384,4134`, `store.py:2445,2490`, `tree_cache.py:301,384,477,493`, `handover.py:383,890,1008,1135`) | 조사 | PR4: Windows 에서는 `winfiles.replace`/`rename`/`remove_tree` 를 거친다. 자리 목록은 PR4 lead 가 grep 으로 만들어 §13 에 남긴다 |
| F18 | `tree_cache._private_dir` 은 `st_mode & 0o777 != 0o700` 이면 chmod. Windows 에서는 늘 다르다 | `src/tree_cache.py:57-58`, `:252-253` | PR4: Windows 는 ACL 판정(`private_problem`) |
| F19 | `tree_cache.py:502` `os.symlink` — 권한 없으면 WinError 1314 | | M5y 결정(심링크 잡은 실패로 말함)과 같게 한다. 이 PC 는 개발자 모드 켜짐(실측) |
| F20 | 릴리스 드라이버 실행 가능 검사 `st_mode & 0o111` | `src/server.py:3615` | PR4: Windows 는 「일반 파일이고 PATHEXT 확장자이거나 프리셋이 인터프리터를 준다」(764) |
| F21 | `config._check_include_stat` 의 `S_IMODE & 0o022` 검사가 Windows 의 가짜 모드에 걸린다 | `src/config.py:1873-1881` | PR4: Windows 는 `private_problem` 류 판정(쓰기 ACL) |
| F22 | handover 의 비공개 쓰기는 chmod + `os.link` | `src/handover.py:90-145`, `:878`, `:1064` | PR8: `winfiles.write_private`/`make_private_folder` |
| F23 | `install.register_service`/`restart_service`/`remove_service` 는 launchd/systemd 뿐. `manager_of` 는 win32 에 `TASK` 를 이미 준다 | `src/install.py:96-220`, `src/core/setup.py:1158-1167` | PR7 이 TASK 갈래를 더한다. handover · become · coordinators 가 이 함수를 부른다(`handover.py:419-572`, `coordinators.py:862-895`, `become.py:1002-1040`) |
| F24 | Windows 워커의 부팅 작업: `task_xml`(S4U · LeastPrivilege · BootTrigger · RestartOnFailure), `worker_keeper` 는 `cli worker --config` 로 고정 | `src/core/setup.py:900-1045`, `src/worker_keeper.py:152-153`, `src/worker_install.py:636-736` | PR7: 지킴이를 역할 인자로 일반화(`serve` / `worker`), 서버용 라벨 · 로그 |
| F25 | 1.0.0 설치기의 뿌리(`~/.local/share/<ROOT>`), 잠금(flock), `current`/`bin` 심링크, 서비스 등록, sudo 관리자 단계, 업그레이드 일지 `upgrade.json`(단계 `token, binaries, paused, waiting, stopping, switched, started, rolling-back`) | `src/install.py:1071-1081`, `:1148-1160`, `:1255-1285`, `:96-132`, `:416-727`, `:2440-2583`; `src/core/install.py:1231-1244` | PR9: OS 와 무관한 단계(토큰 · 일시정지 · 기다림 · health · 되돌리기 판정)는 다시 쓰고, 뿌리 · 바꾸기 · 서비스는 Windows 갈래 |
| F26 | Windows 설치기: ps1 이 Win11 · AMD64 · 승격 안 된 창을 확인, winget Python 3.12, venv `%LOCALAPPDATA%\Programs\rcm\venv`, `worker_install` 이 git · 짝짓기 · PATH · 부팅 작업 · 등록 확인. 역할은 워커뿐. 판 고정 0.15.1 | `examples/windows/rcm-native-worker.ps1:55,144-333`, `.cmd:6`, `src/worker_install.py:771-810` | PR9 가 역할을 더한다 |
| F27 | Windows 방화벽 코드 0건. macOS 는 `socketfilterfw`, Linux 는 ufw/firewalld | `src/core/install.py:555`(`socketfilterfw`), `src/install.py:1484-1549`(판정) | PR7: PowerShell `New-NetFirewallRule` 로 고유 이름의 규칙을 만든다(4.5, 결정 756) — 같은 승격 한 번 |
| F28 | 이 PC 실측(2026-12-15): 방화벽 세 프로필 켜짐 · 들어오는 기본 동작 NotConfigured(차단), Wi-Fi 네트워크 범주 **Public**, Tailscale 은 Private. sshd 없음(`C:\Windows\System32\OpenSSH\sshd.exe` 없음), `ssh.exe` · `ssh-keygen.exe` 있음. 개발자 모드 켜짐. 셸은 승격 안 됨. Python 3.12.10, SQLite 3.49.1, Windows 11 10.0.26300 | PowerShell `Get-NetFirewallProfile` · `Get-NetConnectionProfile` · `Get-Service sshd` · `Test-Path` | 756(Public 망), 760(sshd 설치) |
| F29 | mDNS: `mdns.py` 에 win32 갈래 없음, `SO_REUSEPORT` 는 `hasattr`. Windows DNS Client 가 UDP 5353 을 쥘 수 있다 — 같이 바인드되는지는 F53 에서 쟀다 | `src/mdns.py:92-94` | 757, 4.1 |
| F30 | SSH: `ssh_offer.plan()` 은 win 이면 `why="windows"`. `sshd_setup` 은 `/etc/ssh` · `/usr/sbin/sshd` · launchd/systemd 전용. 코디네이터 쪽 `device_ssh` 는 chmod · `~/.ssh/config` Include · `ssh-keygen` | `src/ssh_offer.py:47,120-136,388-452`, `src/sshd_setup.py:27-36,180-349`, `src/device_ssh.py:37-369`, `src/core/sshfiles.py:220-322` | PR6 |
| F31 | Windows OpenSSH 서버는 관리자 그룹 계정의 공개 키를 `%ProgramData%\ssh\administrators_authorized_keys` 에서 읽는다(기본 `sshd_config` 의 `Match Group administrators`) | Microsoft OpenSSH 문서 — 이 PC 에서 아직 재지 않음(`—`, §6 의 18 이 오너가 동의한 PC 에서 잰다) | 760 · 777 |
| F32 | Rust 워커: `rust/` 에 `cfg(windows)` 0건, `libc` 직접 호출, `worker_binaries.SERVED_TARGETS = ("aarch64-apple-darwin",)`, `install.RUST_TARGET` 도 같은 값 | `rust/rcmw/src/*.rs`, `src/worker_binaries.py:54,78-83`, `src/core/install.py:1141` | 711: 1판은 Windows 의 Rust 워커를 짓지 않기로 했으나 오너가 Q1 = b 로 짓기로 했다(4.10, F37~F50). Windows 메인은 macOS arm64 워커용 `rcmw` 를 릴리스에서 받아 둔다(PR9) |
| F33 | 기본 경로: 서버 `data_dir` `~/.local/share/rcm`, 설정 `~/.config/rcm/server.toml`. Windows 에서 `expanduser` 는 `USERPROFILE` 이라 `C:\Users\<u>\.local\share\rcm` | `src/config.py:54-64,99,360` | 762 는 769 로 바뀌었다. Q6 = b 로 Windows 의 기본 자리를 `%LOCALAPPDATA%\rcm` 으로 옮긴다(4.9, F51) |
| F34 | Windows 시험은 파일마다 `windows_only = pytest.mark.skipif(sys.platform != "win32", ...)`, Linux 에서는 `monkeypatch.setattr(winapi, "IS_WINDOWS", True)` 와 `.winerror` 를 단 가짜 OSError 로 갈래를 탄다 | `tests/test_win_primitives.py:29`, `tests/test_win_commands.py:72` 외 | 시험 방식은 이것을 따른다 |
| F35 | `rcm/ci`(맥미니)는 Windows 시험을 돌리지 않는다. Windows 실기는 이 PC 에서 | `.github/workflows/ci.yml`, CLAUDE.md | 각 PR 의 Windows 전체 시험은 이 PC 에서 돌리고 결과를 PR 기록에 남긴다 |
| F36 | 맥미니 코디네이터 1.0.0, LAN `192.168.10.125:8787`, Tailscale `100.75.116.13`. 이 PC 의 WSL 워커(pool linux)는 2026-12-15 Tailscale 주소로 다시 붙어 1.0.0 을 따라갔다 | `/api/health` 읽기 | (live) 행의 맥 쪽 |
| F37 | rcmw 는 크레이트 하나, 의존은 `libc` 와 `miniz_oxide` 둘, `cfg(unix)`/`cfg(windows)` 0건, OS 조건은 `target_os = "macos"/"linux"` 뿐 | `rust/rcmw/Cargo.toml:18-27`, `rust/rcmw/src/lib.rs:15-77` | R1 이 플랫폼 층을 나눈다. 의존 허용 목록 시험 `tests/test_rust_deps_m5u.py` 에 `windows-sys` 를 더한다 |
| F38 | 이 PC 에서 `cargo check --workspace --all-targets`(x86_64-pc-windows-msvc, rustc 1.100.1) → 오류 420개. 많은 순 `runner.rs` · `supervise.rs` · `session.rs` · `host.rs` · `collect.rs` · `tree_cache.rs` · `pair_state.rs` · `helper.rs` · `probe.rs` · `tar.rs` · `git.rs` · `marker.rs` · `restart.rs` | 메인 세션 실측 2026-12-15(rustup 1.29.3 을 winget 으로 설치, VS 2022 C++ 도구 있음) | R1~R3 의 크기 |
| F39 | 프로세스: 자식은 `setsid`/`process_group(0)` 로 띄우고 `killpg` 로 끝낸다(생성 약 7곳, 끝내기 약 12곳). `rcmw supervise` 는 `getppid` · `SIGCHLD` · `waitpid` · 신호 재발생 | `runner.rs:455-578`, `git.rs:192-234`, `host.rs:96-126`, `probe.rs:162-252`, `helper.rs:94-266`, `session.rs:170-1094`, `supervise.rs:226-372` | Windows 는 Job Object(KILL_ON_JOB_CLOSE) + `TerminateJobObject`, Python `winproc.py` 와 같은 규칙 |
| F40 | 잠금: `session.rs:154` · `marker.rs:133` 의 `flock` 은 Python 의 `fcntl.flock` 과 서로 보여야 한다(`session.rs:6-8`) | | Windows 는 `LockFileEx` 로 데이터 밖의 한 바이트(자리 `2**40`)를 기다리지 않고 잠근다. Python `winfiles._lock` 도 PR1 이 같은 자리로 바꾸므로 서로 보인다(결정 776) |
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
| F60 | 이 PC 실측(2026-12-15): `msvcrt.locking` 으로 자리 `2**40` 을 잠가도 파일 크기는 그대로(13바이트). 다른 프로세스가 데이터를 읽는 데 성공. 같은 자리를 잠그려 하면 errno 13(쥠). 자리 0 의 잠금과 서로 독립. `msvcrt.locking` 은 파일의 지금 위치부터 잠근다 | 메인 세션의 일회성 탐침(`lock_probe.py`), `src/remote_ci_monitor/winfiles.py:300-327`(`_lock` 은 seek 없음, `unlock` 은 `lseek(0)`) | 4.2 · 결정 776: 잠그기 전 `2**40` 으로 seek, 잠근 뒤 0 으로 되돌림(RB7) |
| F61 | 이 PC 실측(2026-12-15, `Get-NetAdapter` · `Get-NetConnectionProfile` · `Get-NetFirewallRule`): Tailscale 은 InterfaceType 53(가상), 범주 Private. Wi-Fi 는 InterfaceType 71, 범주 Public. WSL 의 `vEthernet` 은 InterfaceType 6 이지만 연결 프로필이 없다. Windows 기본 규칙 `MDNS-In-UDP-Private-Active` · `-Domain-Active` · `-Public-Active`(UDP 5353 들어옴, 허용)가 세 프로필 모두 켜져 있다 | 메인 세션의 PowerShell 조회 | 4.6 · 결정 780: 가상 · 터널 인터페이스는 세지 않는다(RB2). 기본 규칙이 Public 에도 켜져 있으므로 규칙만으로는 닿음을 증명하지 못하고, 범주 조건이 실제 관문이다. 조건 셋째는 F66 · F67 을 따른다 |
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
| F74 | `core/sshfiles.py:27` 의 `EXPIRY_DAYS = 7` 로 rcm 의 키 줄은 7일 만료이고 `ssh_offer` 가 한 시간마다 갱신한다(`ssh_offer.py:10, 599`) | 검증자 RF6 | 4.4: 관리자 키 줄은 갱신할 수 없으니 수명을 따로 정한다(결정 785) |

## 4. 설계

소절 제목의 괄호에는 그 소절을 짓는 PR 과 따르는 결정 번호를 적었다. 결정마다 확정인지 추천인지는 §11 에 있다.

### 4.1 코디네이터가 Windows 에서 뜬다(PR4, 결정 748 · 752 · 753 · 757 · 763 · 764)

Windows 에서 코디네이터 명령을 막는 관문 `_refused_on_windows` 에서 PR4 는 서버 명령을 모두 뺀다. `serve`, `token`, `init server`, `gc --dry-run --config`, `check --config` 와 서버 역할의 `doctor` 가 열린다. 남는 항목은 `init worker --service-file` 하나이고 PR7 이 마저 뺀다. `implementation = "rust"` 워커의 거절(결정 749)은 `cli.py` 가 아니라 `worker_launch.refuse_unsupported` 에 있고 R2 가 연다(4.10). 변이는 코드를 일부러 한 곳 깨뜨려 시험이 그것을 잡아내는지 보는 검사다. 변이 `win-server-command-not-refused` 는 연 명령이 다시 거절되면 잡아내는 새 변이 `win-coordinator-command-refused-again` 으로 바꾼다.

서버 신원 키(F13)는 Windows 에서 `winfiles.create_private` 로 만든다. 접근 제어 목록(ACL)으로 소유자, SYSTEM, Administrators 만 읽게 한다. 읽기 전에 `winfiles.private_problem` 이 문제를 말하면 종료 2 로 끝난다. POSIX 에서 mode 가 맞지 않을 때의 거절과 같은 종료다. 고칠 `icacls` 줄도 찍는다. 링크와 재분석 지점(reparse point)은 `winfiles.is_reparse` 로 알아보고 거절한다.

`data_dir` 은 `winfiles.make_private_folder` 로 만든다(F14). 이미 있는 폴더가 남에게 열려 있어도 거절하지 않고 경고 한 줄만 찍는다. POSIX 도 폴더의 mode 는 거절하지 않는다. 서버가 파일을 바꾸고 지우는 약 61 자리(F17)는 Windows 에서 `winfiles.replace`, `rename`, `remove_tree` 를 거친다. 갈래만 더하므로 POSIX 의 동작은 같다. 골든과 기존 시험이 그것을 잠근다.

HTTP 서버는 Windows 에서 `SO_EXCLUSIVEADDRUSE` 로 바인드한다(F15, 결정 763). 같은 포트에 두 번째 `rcm serve` 를 띄우면 POSIX 와 같은 「port in use」 종료로 끝난다. 바인드가 「주소 사용 중」으로 실패하면 그 포트의 `/api/health` 가 답하는지 본다. 답하는 서버가 있으면 기다리지 않고 바로 「port in use」 로 끝난다. 답하지 않을 때만 15초까지 0.5초 간격으로 다시 바인드한다. 서버를 재시작한 직후에 TIME_WAIT 가 남아 있는 경우를 위한 것이다.

멀티캐스트 DNS(mDNS)의 광고와 찾기는 Windows 에서 IPv4 인터페이스마다 따로 보낸다(`IP_MULTICAST_IF`, F29, 결정 757). 이 PC 에서 잰 값이 근거다. UDP 5353 에는 DNS Client 와 함께 바인드됐지만 `224.0.0.251` 로 보낸 질의는 기본 경로인 Tailscale 인터페이스로 나갔고 6초 동안 다른 기기의 응답이 없었다(F53). 5353 포트에 바인드할 수 없어도 서버는 뜬다. 이유는 `/api/health` 의 `advertise.error` 가 말한다. 이 계약은 지금과 같다. 광고가 되는지는 마지막 실기에서 맥이 찾는 것으로만 확인한다(WM20). 요구 5 를 Windows 에서 지키는 장치는 4.6 의 「모름이면 묻기」와 근처 기기 탭의 주소 입력이다. 광고와 찾기 둘 다 PR4 가 `mdns.py` 에 짓는다. IPv4 인터페이스 목록은 표준 라이브러리 밖의 패키지 없이 `winapi` 의 ctypes(`GetAdaptersAddresses`)로 읽는다. 같은 함수가 인터페이스 종류(InterfaceType)와 색인을 돌려주고 4.6 이 그것을 쓴다.

`tree_cache` 의 비공개 폴더(F18), 설정의 include 검사(F21), 릴리스 드라이버의 실행 가능 판정(F20, 결정 764)에도 Windows 갈래를 둔다. 호스트 표본은 M5y 의 Windows 표본을 그대로 쓴다.

PR4 는 `docs/commands*.md` 의 거절 목록 문단과 그것을 읽는 시험(`tests/test_docs_windows_wsl.py:264-280`, `tests/test_win_commands.py:160`)을 같은 PR 에서 고친다. 문서를 읽는 시험이 동작과 문서를 묶고 있기 때문이다(F57).

### 4.2 1.0.0 모듈의 import 와 잠금(PR1, 결정 750 · 776)

1.0.0 의 모듈 13개가 Windows 에서 import 되지 않는다(F5). 맨 위에 `import fcntl` 을 둔 모듈이 다섯이고 `cli` 는 그중 `config_lock` 을 맨 위에서 import 해서 같이 실패한다. 다섯 곳의 `import fcntl` 을 `try/except ImportError` 로 감싸 `fcntl = None` 으로 둔다. `remote_worker.py:105-108` 이 이미 그 꼴이다.

flock 을 쓰는 여섯 자리(F8)는 `winapi.IS_WINDOWS` 일 때 `winfiles` 의 잠금으로 보낸다. 기다리지 않는 자리는 `winfiles.try_lock` 을 쓴다. 기다리는 자리는 `try_lock` 을 쓰되 기다림은 그 자리의 규칙을 따른다. `config_lock._take_one` 은 같은 `POLL_SECONDS` 와 `say` 규칙을 쓰고 `become._take_lock` 과 `worker_helper._flock` 은 같은 시한을 쓴다. 푸는 일은 `winfiles.unlock` 이 한다.

`leave_marker.notifier_lock` 은 결과가 셋이다. `mine`, `held`, `unknown` 이다. 이 셋을 가르려고 공개 함수 `winfiles.lock_state(path)` 하나를 더한다. 돌려주는 값은 `("mine", fd)`, `("held", None)`, `("unknown", None)` 가운데 하나다. 안에서는 `winfiles._lock` 이 None 을 돌려주면 쥔 것으로, OSError 를 내면 모르는 것으로 본다.

`winfiles.owned_by_me` 도 PR1 이 더한다(소유자 판정은 4.3). 옛 PR2 는 없고 번호는 비워 둔다. `winapi.exclusive_bind` 는 PR4 가 더한다.

Windows 의 잠금은 데이터 밖의 한 바이트(자리 `2**40`)를 잠근다(결정 776, F60). `msvcrt.locking` 은 파일의 지금 위치부터 잠그므로 `winfiles._lock` 은 `os.lseek(fd, 2**40, SEEK_SET)` 뒤에 잠그고 곧바로 `os.lseek(fd, 0, SEEK_SET)` 로 되돌린다. `unlock` 도 `2**40` 으로 seek 한 뒤 풀고 0 으로 되돌린다. 그래서 잠금 fd 로 쓰는 호출자가 있어도 파일이 1 TB 로 늘지 않는다. 다른 핸들이 데이터를 읽고 쓰는 일은 잠금에 막히지 않는다. Python 의 `winfiles` 와 Rust 의 `LockFileEx` 가 같은 자리를 쓴다. 통합 브랜치의 지금 `winfiles` 는 자리 0 을 잠그고 PR1 이 이를 바꾼다. 이 `winfiles` 는 아직 릴리스되지 않았다.

WM5 의 「열 수 없음」은 폴더에 쓰기를 거부하는 접근 제어 항목(ACE)을 달아서 만든다(`icacls <dir> /deny <사용자>:(W)`). 읽기 전용 속성으로는 만들 수 없다.

`O_CLOEXEC` 와 `O_NOFOLLOW` 는 `getattr(os, ..., 0)` 로 읽는다(F7). `install.System.uid` 처럼 `os.getuid` 를 기본값으로 쓰는 곳은 `getattr(os, "getuid", lambda: -1)` 로 바꿔 import 가 되게 한다(F6). 그 값을 쓰는 길에는 PR7 과 PR9 가 Windows 갈래를 둔다. `ssh_offer.default_user` 는 Windows 에서 `USERNAME` 을 쓴다.

이 PR 이 끝나면 Windows 에서 `remote_ci_monitor` 의 모든 모듈이 import 된다(전수 시험 WM1). 통합 브랜치의 Windows 시험 전체도 다시 초록이 된다(WM2).

### 4.3 떠나기(PR5, 결정 751 · 754)

떠나기는 워커가 메인의 기기 목록에서 빠지고 자기 `data_dir` 을 치우는 일이다. `rcm leave`, 알리미, 치우기가 Windows 워커에서 돌게 한다. 알리미는 `winproc.spawn` 으로 띄운다(F12). 멈춤 신호는 M5y 의 Ctrl-Break 규칙을 따른다.

소유자 판정(F10)은 `winfiles.owned_by_me(path)` 가 한다. 파일이나 폴더의 소유자 보안 식별자(SID)가 지금 사용자의 SID 와 같으면 참이다. 소유자를 읽지 못하면 거짓을 돌려 닫힌 쪽으로 판정한다. 정션을 포함한 재분석 지점은 `winfiles.is_reparse` 로 알아보고 따라가지 않는다.

치우기는 `data_dir` 의 12개 이름을 `.rcm-left-<hex>/` 로 옮긴 뒤 지운다(F11). POSIX 에서는 옮기기가 실패하면 설정 잠금을 쥔 채 제자리에서 지운다. Windows 에서 옮기기가 실패한다는 것은 누군가 핸들을 쥐고 있다는 뜻이다. 그 상태의 제자리 삭제도 반쯤 실패한다. 그래서 Windows 는 `winfiles.rename` 으로 2초 동안 다시 시도한다(결정 754). 그래도 실패하면 제자리에서 지우지 않는다. 옮긴 것만 지운다. 남은 이름과 까닭은 `leave` 결과와 로그에 적고 `left` 표지를 남긴다. 다음 워커 기동이나 다음 `rcm leave` 가 그 표지를 보고 이어서 치운다. POSIX 의 동작은 그대로 두고 제자리 삭제 갈래도 유지한다.

설정을 옆으로 옮겨 두는 일(`os.rename(config, aside)` 와 `os.link`)은 NTFS 에서 돈다. 실패하면 같은 표지 규칙을 따른다.

Windows 의 치우기는 워커 데이터 폴더(`%LOCALAPPDATA%\rcm\worker\`, 옛 배치면 옛 워커 폴더) 안만 다룬다. 서버 `data\` 는 절대 건드리지 않는다. coordinator-worker 역할에서 같은 부모를 나눠 써도 그렇다.

반쯤 끝난 떠나기 뒤에 새로 짝지을 때는 M13 결정 706 의 좁은 예외(치우는 동안 다시 연결)를 Windows 에서도 똑같이 적용한다(WM98).

### 4.4 SSH 양쪽(PR6 · PR9, 결정 760 · 777)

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

키 파일(결정 777, 2026-12-15 확정): Windows OpenSSH 는 Administrators 그룹 계정의 키를 `%ProgramData%\ssh\administrators_authorized_keys` 에서만 읽는다. 이 파일은 승격해야 고칠 수 있다. 사용자 파일로 돌리면 그 계정에서 승격 없이 도는 아무 프로세스나 키를 넣어 SSH 로 관리자 전체 토큰을 얻는다(UAC 우회). 오너는 「설치 때 승격 파일에 한 번」 을 골랐다(말 7).

- 관리자가 아닌 계정: 기본 `sshd_config` 가 `.ssh/authorized_keys` 를 읽는다. 승격 없이 도는 워커가 키 한 줄을 넣고 빼고 갱신한다.
- 관리자 계정: 설치기의 승격 단계가 rcm 의 키 한 줄을 `administrators_authorized_keys` 에 넣는다. 그러려면 키가 승격 앞에 있어야 하므로 워커 역할의 설치기는 짝짓기와 SSH 준비 요청(메인의 공개 키 받기)을 승격 단계 앞에 한다. 키 줄에는 `expiry-time` 을 단다(§6 의 18 이 받는다고 재었을 때). 그 뒤의 갱신과 제거는 승격이 필요하므로 워커가 하지 못한다. 워커는 할 일을 기록한다(아래). 제안은 `not_prepared`, `why: admin_keys_need_elevation` 이 된다. 웹과 `rcm doctor` 는 「키를 바꾸려면 설치기를 다시 실행하거나 승격해서 `rcm setup --apply-ssh-key` 를 실행한다」 를 보인다. 떠나기도 키를 바로 지우지 못한다. 떠나기 결과와 doctor 가 「관리자 키 파일의 rcm 줄은 다음 승격 실행 때 지운다」 를 말한다. 그 사이 남은 키는 `expiry-time` 이 있으면 만료로 막힌다. 오너가 이 늦음을 받아들였다. 관리자 키 줄의 만료는 30일이다(결정 785). `EXPIRY_DAYS` 의 7일은 관리자가 아닌 계정에만 쓴다(F74). doctor 는 만료 7일 전부터 「설치기를 다시 실행하면 키를 새로 넣는다」 를 말하고 만료 뒤에는 「관리자 키가 만료되어 SSH 가 닫혔다」 를 말한다(WM168). 측정(§6 의 18)에서 `expiry-time` 을 받지 않으면 이 옵션을 쓰지 않는다. sshd 는 받지 않는 옵션이 든 줄을 통째로 버리기 때문이다. 그때 관리자 키 줄은 만료 없이 다음 승격 실행까지 남고 doctor 가 그렇게 말한다.
- 승격된 쪽에 넘기는 키(RF1): 승격된 단계는 키를 파일에서 읽지 않는다. 설치기는 승격 전에 받은 공개 키 · 메인 주소 · 지문을 4.7 의 인코딩된 명령에 데이터로 담아 넘긴다. 승격된 콘솔은 키를 쓰기 전에 키 지문 · 메인 이름 · 주소 · 계정을 보이고 「이 키를 관리자 키 파일에 넣을까요」 를 묻는다. 기본 답은 예다. 키 줄은 `ssh-ed25519 <base64>` 꼴만 받는다. 줄바꿈 · 옵션 · 따옴표가 있으면 거절한다(WM160). 같은 사용자로 도는 악성 프로그램이 승격 전에 데이터를 바꿀 수 있다는 점은 남는다. 그 프로그램은 사용자가 쓸 수 있는 설치기와 venv 자체도 바꿀 수 있으므로 rcm 이 막을 수 없는 범위다. rcm 의 규칙은 「승격 동의 없이 관리자 권한에 닿는 상시 경로를 만들지 않는다」 이다(§9).
- 할 일 기록: 승격 없는 쪽은 `%LOCALAPPDATA%\rcm\state\ssh-admin-wanted` 에 내용 없는 표시만 남긴다(「바꿀 것이 있다」). 무엇을 넣고 지울지는 승격된 쪽이 그때 메인에서 받은 지금의 키와 `%ProgramData%\rcm\installed.json`(4.5)의 기록으로 정한다. 승격된 쪽은 사용자가 쓸 수 있는 파일의 내용을 믿지 않는다.
- `--apply-ssh-key`(RE2): PR9 가 짓는다. 이 명령을 승격해서 실행하면 메인에서 지금 키를 받아 `administrators_authorized_keys` 의 rcm 줄 하나를 바꾸고 `ssh-admin-wanted` 를 지운다(WM167). 바꾸기 전에 위 「승격된 쪽에 넘기는 키」 와 같은 확인 화면을 보인다. PR6 의 `ssh_offer` 는 키를 갱신하거나 지워야 할 때 `ssh-admin-wanted` 를 쓴다. PR5 의 떠나기는 관리자 계정일 때 이 표시를 쓴다. 표시는 `state\` 에 있어서 워커 폴더 치우기가 지우지 않는다.
- 관리자 판정(F72): `winapi.is_admin_member()` 를 더한다(PR6). 지금 계정의 토큰에 연결된 토큰(`TokenLinkedToken`)이나 그룹 목록에서 `S-1-5-32-544` 가 거부 전용 항목으로라도 있으면 관리자다. `TokenElevation` 으로 판단하지 않는다. 판정이 실패하면 관리자로 본다. 키를 사용자 파일에 써서 조용히 안 되는 일을 막으려는 것이다.

사람이 미리 켠 sshd 나 손댄 `sshd_config` 는 건드리지 않는다. 1.0.0 의 규칙과 같다. 그 경우에도 위의 계정 규칙을 그대로 따른다. 관리자 계정이면 설치기의 승격 단계가 관리자 키 파일에 rcm 의 한 줄만 넣고 sshd 설정은 건드리지 않는다. 측정 결과 `expiry-time` 을 받지 않으면, 관리자 계정의 키 줄은 다음 승격 실행 때까지 남고 doctor 가 그 사실을 말한다(오너가 받아들인 늦음, 말 7).

키 파일의 ACL 도 본다. 사용자 `.ssh\authorized_keys` 에 소유자 · SYSTEM · Administrators 밖의 누군가가 쓸 수 있으면 Windows sshd 는 그 파일을 무시한다. 그때 rcm 은 그 파일에 쓰지 않는다. 제안은 `not_prepared`, `why: keys_file_shared` 다(WM38).

`restrict,pty,expiry-time=…` 옵션과 위 `Include` 의 효과는 이 PC 에 sshd 가 없어 아직 재지 못했다(F28, F31). 그래서 §6 에 측정 단계(18)를 둔다. 오너는 이 PC 에 설치해 재는 데 동의했고 UAC 창은 오너가 승인한다(말 7, Q8 = a). 측정은 물결 2 앞에 끝낸다. PR6 의 키 줄 옵션(`expiry-time`)이 이 측정에 기대기 때문이다. 측정 단계는 `sshd -T -C user=<계정>,host=x,addr=127.0.0.1` 을 돌려 `passwordauthentication no` 와 `authorizedkeysfile` 을 본다. `expiry-time` 을 받지 않으면 만료는 rcm 이 한 시간마다 키를 갱신하거나 제거하는 것으로만 지킨다. 이 말은 관리자가 아닌 계정의 키 줄에만 맞는다. 관리자 계정의 키 줄은 결정 785 을 따른다. 결과는 §13 에 적는다.

이유 어휘(F62)에는 새 낱말 `admin_keys_need_elevation` 과 `keys_file_shared` 를 더하고 `windows` 는 쓰지 않는다. sshd 가 없고 설치하지 않았으면 `sshd_off` 다. 이 집합은 닫혀 있다. 그래서 PR6 은 `core/sshfiles.py` 의 `WHY_FROM_SUB`, `web/app.js` 의 매핑, `web/i18n.js` 의 EN · KO `devices.ssh.*` 키, `doctor.py` 의 `ssh` 줄, M10 의 문서 · 어휘 시험을 같이 고친다. 메인이 1.1.0 이고 서브워커가 1.0.x 이면 옛 낱말 `windows` 가 올 수 있다. 그래서 메인은 `windows` 를 계속 받아 `sshd_off` 와 같이 보인다. 옛 낱말은 받는 쪽에서만 남긴다.

설치기는 OpenSSH 서버 기능이 만드는 `OpenSSH-Server-In-TCP` 규칙의 프로필을 같은 승격 안에서 Private 과 Domain 으로 좁힌다(WM104).

일은 둘로 나뉜다. PR6 은 키 파일과 `device_ssh` 와 이유 어휘와 계정 규칙을 짓는다. sshd 설치, `rcm.conf` 쓰기, 다시 띄우기, 관리자 키 파일에 한 줄 넣기는 설치기를 짓는 PR9 가 한다(4.7). WM34 · WM105 · WM115 · WM155 · WM156 은 PR9 몫이고 WM91 · WM114 · WM152 는 PR6 몫이다.

rcm 은 sshd 를 지우지 않는다. 설치기의 `-Uninstall` 은 rcm 이 설치한 sshd 일 때만 「OpenSSH 서버도 지울까요」 를 묻는다. 기본 답은 아니오다(WM100). 지우지 않으면 `rcm.conf` 와 Include 줄은 남긴다. 그래서 서버는 키 전용으로 남는다.

### 4.5 서비스, 작업 스케줄러(PR7, 결정 755 · 756 · 778 · 784)

서비스는 작업 스케줄러로 등록한다. 로그인하지 않아도 부팅 때 뜬다. 지킴이 `worker_keeper` 는 지금 `cli worker --config` 로 고정돼 있다(F24). 이를 역할 인자 `--role serve|worker` 를 받게 일반화한다. 서버 지킴이는 띄운 `rcm serve` 가 죽으면 10초 뒤 다시 띄우고 종료 코드가 0 이면 다시 띄우지 않는다(WM41). 서버의 로그 `server.log` 는 4.9 가 정한 로그 자리에 쓰고 10 MB 에서 회전한다. 워커와 같은 규칙이다.

작업은 메인용 `rcm-server` 와 워커용 작업이 있다. `rcm-server` 는 맥의 서비스 라벨 `com.remote-ci-monitor.server` 와 같은 이름이다. 워커용 작업은 지금 그대로다. coordinator-worker 역할은 작업 두 개를 등록한다. 맥의 서비스 둘과 같다. XML 은 `task_xml` 을 그대로 쓴다. S4U, LeastPrivilege, BootTrigger, RegistrationTrigger, RestartOnFailure 가 든다. 설명 글만 역할별로 다르다.

`install.register_service`, `restart_service`, `remove_service` 에 TASK 갈래를 더한다. 등록은 `schtasks /Create /XML` 로 하고 승격이 한 번 든다. 재시작은 `/End` 다음 `/Run` 이며 승격 없이 먼저 해 본다. 제거는 `/Delete` 다. 남이 만든 작업이나 내용이 다른 작업은 덮어쓰지 않는다. M5y 의 규칙이다. 다만 작업의 작성자, 프로그램(rcm 의 `pythonw.exe` 와 지킴이), 계정이 rcm 의 것과 같고 인자(`--config` 등)만 다르면 rcm 의 작업으로 보고 바꿀 수 있다(RC15). 4.9 의 옮기기와 업그레이드가 이 예외를 쓴다. 그 밖에 내용이 다르면 지금처럼 덮지 않는다. `rcm setup --role coordinator|coordinator-worker` 는 Windows 에서 설정과 작업 파일을 쓰게 한다. 그러려면 F2 의 관문을 빼고 `_refused_on_windows` 에 남은 `init worker --service-file` 항목도 뺀다(4.1). `rcm setup` 에는 지금 승격 길이 없다(F64). PR7 이 `winapi.run_elevated` 로 승격 한 번을 더해 작업 등록, 방화벽, 망 범주 바꾸기를 한다. 남이 만든 작업이나 내용이 다른 작업을 만나거나 UAC 에서 「아니요」를 누르면 `rcm setup` 도 설치기처럼 종료 1(다시 실행)로 끝나고 아무것도 바꾸지 않는다. 3판에 적은 「`rcm setup` 은 2」 는 근거 코드가 없어 버린다.

메인 역할이면 방화벽 규칙도 같은 승격 안에서 만든다(결정 756). 규칙은 프로그램이 아니라 포트와 프로토콜로 만든다. `netsh` 가 아니라 PowerShell `New-NetFirewallRule` 로 TCP `<port>` 규칙과 UDP 5353 규칙을 만들고 고유 `-Name`(`rcm-tcp-<port>`, `rcm-mdns`)과 표시 이름(`rcm <port>`, `rcm mdns`)을 준다. 프로필은 Private 과 Domain 이다. 원격 주소 범위는 두지 않는다. Tailscale 의 100.x 에서 맥이 닿아야 하는데 `localsubnet` 은 그것을 막기 때문이다. 만든 규칙의 `-Name` 은 `installed.json`(아래)에 적는다. 표시 이름이 같아도 기록에 없는 규칙은 남의 것으로 보고 건드리지 않는다. 같은 `-Name` 의 규칙이 이미 있을 때는 아래 「이미 있음」 을 따른다. 포트를 바꾸면 같은 승격 안에서 기록의 옛 규칙을 지우고 새 규칙을 만든다. 지우기는 `Remove-NetFirewallRule -Name <기록의 이름>` 이다. 망 범주 질문에 어떻게 답하든 규칙은 늘 만든다. 규칙이 Python 경로에 묶이지 않으므로 업그레이드로 Python 경로가 바뀌어도 그대로 닿는다(WM108).

범주 질문은 역할이 메인으로 정해진 뒤에만 한다(결정 778, Q3 = a). 찾기 앞에서는 묻지 않고 아무것도 바꾸지 않는다. 워커 역할은 범주를 바꾸지 않는다. 지금 메인이 쓸 LAN 인터페이스(4.6 에서 센 것)가 Public 이면, 또는 `revert-wanted` 가 있고, `installed.json` 에 기록된 인터페이스 GUID 가 메인이 쓸 그 인터페이스이며, 그 프로필의 지금 범주가 기록의 「바꾼 뒤 범주」 라서 되돌리면 Public 이 되면 「이 네트워크를 개인으로 바꿀까요」 를 한 번 묻는다. 예라고 답하면 같은 승격 안에서 PowerShell `Set-NetConnectionProfile` 로 범주를 Private 으로 바꾼다. 프로필은 승격된 쪽이 인터페이스 GUID 로 다시 찾는다(아래 「값 넘기기」). 그리고 `installed.json` 에 인터페이스 GUID, 프로필 이름, 바꾸기 전 범주, 바꾼 뒤 범주를 적는다. 되돌릴 때는 적은 인터페이스 GUID 와 프로필 이름으로 찾고 그 프로필의 범주가 아직 「바꾼 뒤 범주」일 때만 옛 범주로 돌린다. 인터페이스 색인으로는 찾지 않는다. 재부팅하거나 다른 망에 붙으면 색인이 바뀌기 때문이다. 아니요라고 답하면 범주는 그대로 두고 요약에 「다른 컴퓨터가 못 닿을 수 있다」를 적는다.

메인 역할을 내려놓을 때 하는 규칙 지우기와 범주 되돌리기에는 승격이 든다. 설치기의 `-Uninstall` 과 `rcm setup` 은 승격 안에서 한다(PR9 · PR7). 메인 교체의 은퇴는 승격 없이 도는 서버와 도우미가 하므로 그 자리에서는 하지 못한다. 그때는 `%LOCALAPPDATA%\rcm\state\revert-wanted` 에 내용 없는 표시만 남긴다. 은퇴 결과와 `rcm doctor` 는 「방화벽 규칙과 망 범주는 그대로다. 승격해서 `rcm setup --revert-network` 을 실행하거나 설치기를 다시 실행하면 되돌린다」 를 말한다. 되돌렸다고는 말하지 않는다(WM99). 다음 승격 실행(설치기, `rcm setup`)이 이 표시를 보고 `installed.json` 대로 되돌린다(WM126). 일은 셋으로 나뉜다(RC12). PR7 이 `installed.json` 의 모양과 읽는 쪽, `--revert-network`, `revert-wanted` 를 짓는다. PR8 은 은퇴 때 `become.py` 에서 `revert-wanted` 표시를 쓰기만 한다. PR9 의 설치기는 다시 실행될 때 이 표시를 보고 같은 승격 안에서 되돌린다(WM142).

승격된 쪽이 따르는 기록은 `%ProgramData%\rcm\installed.json` 하나다(결정 784, RD1 · RC4). 승격된 단계만 이 파일을 쓴다. 폴더와 파일의 ACL 은 SYSTEM 과 Administrators 에게 모든 권한을, Users 에게 읽기와 실행만 주고 상속은 끊는다. 그래서 승격 없는 설치기와 doctor 가 `installed.json` 과 `last-elevated.json` 을 읽을 수 있다(WM185). 이 파일에는 rcm 이 만든 방화벽 규칙의 `-Name`, rcm 이 바꾼 망 범주(인터페이스 GUID · 프로필 이름 · 전후 범주), rcm 이 sshd 를 설치했는지, 관리자 키 파일에 넣은 rcm 줄의 지문을 적는다. 4판이 사용자 자리(`%LOCALAPPDATA%\rcm\state\`)에 두던 방화벽 기록과 망 범주 기록은 없앤다. 승격 없는 쪽(은퇴하는 서버와 도우미, 워커)은 `revert-wanted` 와 `ssh-admin-wanted` 같은 내용 없는 표시만 쓴다. 승격된 쪽은 표시가 있으면 `installed.json` 과 지금 시스템을 다시 읽어 할 일을 정한다. 사람이 직접 실행하는 `rcm setup --revert-network` 와 `--apply-ssh-key` 는 `installed.json` 에 적힌 워커 계정 SID(설치기가 처음 승격할 때 적는다)와 승격된 토큰의 사용자 SID 를 맨 먼저 비교한다. 기록이나 SID 가 없으면 아무것도 바꾸지 않고 「run the Windows installer first」 를 찍고 종료 1 이다. 설치기도 기록된 SID 와 다른 계정이면 승격 단계에서 거절한다(한 PC 에 rcm 워커 계정은 하나). 다르면(표준 사용자가 다른 관리자 자격으로 승격) 「run this from the account that runs the rcm worker」 를 찍고 종료 1 이다(WM178). 기록의 규칙 이름은 와일드카드 없이 `rcm-tcp-<port>` 나 `rcm-mdns` 여야 한다. `<port>` 는 1~65535 정수인지 검증한다(WM170). 승격된 쪽은 규칙을 지우기 전에 `Get-NetFirewallRule -Name` 으로 그 규칙의 방향, 동작, 프로토콜, 포트, 표시 이름이 rcm 이 만든 것과 같은지 본다. 다르면 지우지 않고 한 줄을 말한다(WM138 · WM139). 승격 단계는 `%ProgramData%\rcm` 을 직접 만들고 보호된 DACL 을 준다. 쓰기는 SYSTEM 과 Administrators 에게만 주고 상속은 끊는다. 폴더가 이미 있으면 소유자가 SYSTEM 이나 Administrators 인지, 재분석 지점이 아닌지, 다른 쓰기 권한이 없는지 본다. 하나라도 아니면 그 폴더를 옆에 `rcm.untrusted-<시각>` 이라는 이름으로 옮겨 두고 새로 만든다(WM161). 옆으로 옮기지 못하면 아무것도 쓰지 않고 종료 1 이다(WM186). `installed.json` 은 기계 전체 뮤텍스 `Global\rcm-programdata` 를 읽고 고치고 바꾸는 동안만 쥔 채 고친다. 30초 안에 못 쥐면 그 이름을 말하고 종료 1 이다. 버려진 뮤텍스(쥔 프로세스가 죽음)는 쥔 것으로 보고 파일을 다시 읽는다. 뮤텍스를 열 때 접근이 거부되면 그 이름을 말하고 종료 1 이다. 승격된 쪽이 뮤텍스를 처음 만들 때는 SYSTEM 과 Administrators 만 쥘 수 있는 DACL 을 준다. 읽기만 하는 쪽(승격 없는 설치기, doctor)은 뮤텍스를 쥐지 않고, 읽을 수 없으면 한 번 다시 읽는다. `last-elevated.json` 을 읽을 수 없으면 「result unknown」 이다. PR9 의 `elevated.ps1` 도 PR7 이 짓는 같은 뮤텍스 도우미를 쓴다(WM183). 쓸 때는 임시 파일에 쓴 뒤 바꾼다. 다른 사용자의 설치기가 동시에 돌아도 고친 것을 잃지 않는다.

- 「이미 있음」(RD11 · RC5): 규칙을 만들기 전에 `installed.json` 에 의도를 먼저 적는다. `New-NetFirewallRule` 이 같은 `-Name` 때문에 실패하면 그 규칙을 읽는다. rcm 이 만들 것과 속성이 같으면 받아들여 기록에 넣는다. 다르면 충돌로 말하고 바꾸지 않는다(WM153). 충돌이나 실패로 규칙을 만들지 않으면 먼저 적은 의도 항목을 지운다(WM170).
- 승격된 단계의 순서와 실패(RD11): `revert-wanted` 되돌리기, 작업, 방화벽, 망 범주, sshd, 관리자 키 순으로 하고 처음 실패에서 멈춘다. 한 일과 못 한 일을 요약에 적고 종료 1 로 끝난다. 다시 실행하면 이미 된 일은 건너뛰므로 결과가 같다(WM154).
- 값 넘기기(RD2): 승격된 단계에 이름이나 경로 같은 값을 명령 줄 글로 넘기지 않는다. 스크립트와 데이터는 4.7 의 `-EncodedCommand` 안에 담아 넘기고 파일을 거치지 않는다. 승격된 쪽은 데이터의 꼴을 검증한다. 망 프로필은 승격된 쪽 안에서 인터페이스 GUID 로 `Get-NetConnectionProfile` 을 다시 읽어 찾는다. 찾은 프로필이 정확히 하나일 때만 바꾼다. 질문할 때 본 프로필과 바꿀 때의 프로필이 다르면(GUID 나 이름이 다름) 바꾸지 않는다. 프로필 이름은 Wi-Fi SSID 라서 주변 기기가 정할 수 있다. 그래서 비교에만 쓰고 명령에 끼워 넣지 않는다(WM140).

워커 역할은 `rcm <port>` 와 `rcm mdns` 규칙을 만들지 않는다. 들어오는 연결이 없기 때문이다. sshd 의 규칙은 4.4 가 다룬다.

종료 코드 표는 바뀌지 않는다. 남이 만든 작업이나 내용이 다른 작업을 만나거나 UAC 에서 「아니요」를 누르면 설치기와 `rcm setup` 모두 1(다시 실행)로 끝난다. 승격된 창에서 설치기를 실행하면 2 로 끝난다(F54).

### 4.6 첫 컴퓨터가 메인, 메인 교체(PR8, 결정 758 · 759 · 780)

`first_role_proposal` 은 같은 망에서 찾은 메인이 0대이고 Windows 이면 지금 `windows_none` 을 돌려준다(F3). PR8 은 win32 만 바꾼다. cygwin 과 msys 는 `other_none` 이다(F58). win32 에서 0대를 「메인 없음」으로 읽는 조건은 셋이고 셋 다 맞아야 한다(결정 780).

1. 찾기가 오류 없이 끝났다. Windows 에서는 인터페이스마다 보낸 질의의 결과만 본다. `_send_query` 의 루프백 갈래(`legs["loopback"]`)가 실패해도 오류로 치지 않는다(WM163). 같은 PC 에서 이미 도는 rcm 서버는 4.1 의 배타 바인드 판정(8787)과 `/api/health` 로 따로 알아본다.
2. 켜져 있고 IPv4 주소가 있으며 루프백이 아닌 인터페이스는 모두 「센다」 또는 「뺀다(이유)」 로 갈린다. 빼는 것은 InterfaceType 이 53(가상)이나 131(터널)인 것과 연결 프로필도 기본 게이트웨이도 없는 것(WSL 의 `vEthernet`, F61)이다. 기본 게이트웨이가 있는데 연결 프로필이 없는(아직 「식별 중」) 인터페이스가 하나라도 있으면 조건이 깨진다. 센 인터페이스가 하나 이상이고 모두 Private 이거나 Domain 이어야 한다. 센 인터페이스는 모두 찾기가 질의를 보낸 인터페이스여야 한다(`IP_MULTICAST_IF`, 4.1). 질의를 보낸 목록에 없는 센 인터페이스가 있으면 `windows_unsure` 다(WM163).
3. 센 인터페이스의 프로필마다 (가)나 (나)가 맞다. (가) 방화벽이 꺼져 있다. (나) `AllowInboundRules` 가 `False` 가 아니고(「들어오는 연결 모두 차단」 이 꺼짐), `AllowUnicastResponseToMulticast` 가 허용(`True` 또는 `NotConfigured`)이고 UDP 들어옴을 막는 켜진 차단 규칙 가운데 rcm 의 Python(`pythonw.exe` · `python.exe` 의 판 폴더 경로) · 모든 프로그램 · 그 프로필에 걸리는 것이 없다(F66 · F67). 값은 `-PolicyStore ActiveStore` 로 읽는다. 그룹 정책과 MDM 이 합쳐진 실제 값이다. 제3자 방화벽이 켜져 있거나(`Get-CimInstance -Namespace root/SecurityCenter2 FirewallProduct` 에 Windows 방화벽 밖의 제품이 있음) 값을 판단할 수 없으면 `windows_unsure` 다(WM162). 4판의 「제3자 방화벽 · 그룹 정책 때문에 판단할 수 없으면 `windows_unsure`」 를 되살린 것이다. 찾기의 답은 임시 포트로 오는 유니캐스트 응답이므로 5353 들어옴 규칙은 보지 않는다. Windows 기본 mDNS 규칙은 `dnscache` 서비스에 묶여 있어 Python 에 답을 들이지 않는다(F66).

조회는 PowerShell 한 번으로 한다. `Get-NetAdapter` · `Get-NetIPConfiguration` · `Get-NetConnectionProfile` · `Get-NetFirewallProfile` 의 결과를 `InterfaceGuid` 로 묶는다. 묶은 결과는 `@(...)` 와 `ConvertTo-Json -Compress -Depth 4` 로 UTF-8 파일에 쓰고 Python 이 그 파일을 읽는다. `netsh` 가 찍는 지역화된 글은 읽지 않는다. 열거형은 정수로 올 수 있으니 정수와 이름을 둘 다 읽는다. 결과가 하나면 객체로, 없으면 빈 값으로 오는 것도 다룬다. 한국어 별칭(`이더넷`)을 담은 시험 자료를 둔다. 조회가 실패하거나 결과를 읽을 수 없거나 모르는 값이 오면 `windows_unsure` 다. 조건이 하나라도 맞지 않으면 새 종류 `windows_unsure` 를 돌려주고 묻는다. 기본 답은 「이 컴퓨터를 메인으로」다. 셋 다 맞으면 다른 OS 와 같이 `none_seen`, 곧 coordinator-worker 다. 4.5 의 Public 질문은 찾기 앞이 아니라 역할이 메인으로 정해진 뒤에 한다. `windows_none` 상수와 `WINDOWS_MAIN_LINE` 은 지운다. 8787 이 비었는지는 4.1 의 배타 바인드 위에서 판단한다.

메인 교체에서는 `become` 의 `target_windows` 거절을 뺀다(F4). 짝지은 Python 워커인 Windows 컴퓨터가 맥 메인을 넘겨받는다. 반대로 Windows 메인은 맥 워커에게 메인을 넘긴다. `become.py` 의 파일 쓰기와 서비스 등록은 4.1 과 4.5 의 Windows 갈래를 쓴다. 은퇴한 옛 메인이 Windows 이면 그 작업을 `remove_service` 로 지운다. 방화벽 규칙과 망 범주 되돌리기는 4.5 의 `revert-wanted` 갈래를 따른다. PR8 은 은퇴 때 그 표시를 쓰기만 한다.

합치기(`POST /api/merge`)와 신원 충돌 판정은 운영체제와 상관없다. 신원 충돌은 같은 `data_dir` 을 복사했을 때 일어난다. Windows 메인에서도 같은 시험이 돈다.

PR8 은 PR7 이 합쳐진 뒤에 시작한다(물결 3b).

### 4.7 설치기(PR9, 결정 761 · 765 · 770 · 774)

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

메인 역할이면 macOS arm64 워커용 `rcmw` 를 릴리스에서 받아 `SHA256SUMS` 로 확인하고 `worker_binaries_dir` 에 둔다. 1.0.0 이 하는 일과 같다. 받을 대상에 Windows 용 `x86_64-pc-windows-msvc/rcmw.exe` 가 더해진다(R3, 4.10). ps1 과 cmd 의 판 고정은 1.1.0 릴리스 커밋이 올린다(결정 765).

경로는 4.9 를 따른다(결정 769). 옛 자리가 있고 새 자리가 없으면 설치기가 4.9 의 0 ~ 8 로 옮기고 부팅 작업의 `--config` 도 새 경로로 바꾼다(결정 770, WM67). 옮기기는 설치기만 하고 PR9 가 짓는다. PR3 이 짓는 것은 런타임이 자리를 고르는 코드다.

처음 설치할 때 없는 필수 항목을 설치하는 일(4.11, 결정 774)도 이 설치기가 한다.

### 4.8 문서와 릴리스(PR10)

PR10 이 문서를 고친다. 고칠 곳은 README 와 README.ko 의 「빌드 머신은 macOS 나 Linux」 문장, `docs/usage*.md` 의 Windows 절, `docs/commands*.md` 의 거절 목록, `PLAN.md` 의 19, 40, 684, 688 줄, CHANGELOG 의 `[Unreleased]` 다. `docs/operating.md` 의 158 줄과 2663 줄은 조사 목록(§3) 밖에 있다. 그런 곳은 PR10 의 build-lead 가 grep 으로 모두 찾는다. 경로는 OS 별로 적는다(4.9). `PLAN.md` 의 구조 목록에는 `src/remote_ci_monitor/paths.py` 도 더한다(4.9).

실기 보고서는 `docs/acceptance/reports/<날짜>-m17-acceptance.md` 에 쓴다. 그다음 통합 브랜치를 dev 로 들이고(Q4 = a) `release/v1.1.0` 을 만든다.

### 4.9 Windows 경로(PR3 · PR9, 결정 769 · 770 · 782)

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

런타임은 파일을 옮기지 않는다(결정 770). Windows 에서 `paths.py` 는 자리를 이 순서로 고른다. 사람이 준 자리가 있으면 그 자리다. 없으면 새 배치(`%LOCALAPPDATA%\rcm\...`)에 그 파일이 있는지 본다. 있으면 새 배치를 쓴다. 새 배치에는 없고 옛 배치에만 있으면 옛 배치를 쓰고 한 줄을 안내한다(「run the Windows installer again to move rcm's files to %LOCALAPPDATA%\rcm」). 새 배치와 옛 배치에 둘 다 있으면 새 배치를 쓰고 옛 경로를 말하는 경고를 한 줄 낸다(WM68). 둘 다 없으면 새 배치다. 그래서 1.1.0 으로 따라간 워커는 옛 자리를 그대로 쓰며 돈다(WM107).

옮기기는 설치기만 한다(PR9, 결정 782). 4.7 의 4 에서 승격된 자식이 아래 순서로 한다.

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

### 4.10 Windows 용 Rust 워커(R1 · R2 · R3, 결정 749 · 771 · 772 · 773 · 776 · 783)

오너는 Q1 에서 이번에 Windows 용 `rcmw` 도 짓기로 했다(말 5). 1판의 기본값은 짓지 않는 것이었고 결정 749 은 이 답으로 바뀌었다. 결정 448 의 Rust 절반도 같이 뒤집는다.

`rcmw` 는 크레이트 하나이고 의존은 `libc` 와 `miniz_oxide` 둘이다. `cfg(unix)` 와 `cfg(windows)` 는 0건이고 OS 조건은 `target_os = "macos"` 와 `"linux"` 뿐이다(F37). 이 PC 에서 `cargo check --workspace --all-targets` 를 돌리면 오류가 420개 나온다(F38). 이 오류 수가 R1 부터 R3 까지 할 일의 크기다.

대상은 `x86_64-pc-windows-msvc` 하나다. 의존에 `windows-sys` 를 필요한 기능만 더하고 허용 목록 시험(`tests/test_rust_deps_m5u.py`)을 고친다. `rust-toolchain.toml` 에는 `targets` 를 더하지 않는다. 그 컴퓨터의 기본 대상으로 짓는다.

플랫폼 층(결정 771, R1)은 `rcmw::os` 모듈에 `unix.rs` 와 `windows.rs` 를 두는 것이다. 위쪽 모듈은 그 함수만 부른다. 이 층이 맡는 일은 프로세스 트리(Job Object), 잠금(`LockFileEx`, F40), 비공개 파일(ACL), 재분석 지점을 따라가지 않는 열기, 난수, 사용자와 홈, 시계, 호스트 표본, 콘솔 신호다. `os::{unix,windows}` 의 모든 함수를 R1 이 짓는다. Windows 에서 아직 옮기지 않은 모듈은 `cfg(windows)` 갈래가 「지원 안 함」 오류를 돌려주는 자리표시(이름 `os::windows::not_yet`)로 컴파일만 되게 한다. POSIX 쪽은 지금 코드를 그대로 옮겨 담는다. 동작은 같고 POSIX 골든도 그대로다. R1 의 끝 조건은 셋이다. Windows 에서 `cargo build --locked` 가 오류 0 이다. 플랫폼 층 시험이 초록이다. macOS 의 cargo 시험과 골든이 그대로다.

Windows 에서는 Python 앞단이 남아 `rcmw` 를 Job Object 안의 자식으로 띄운다(결정 772, R2). POSIX 는 지금 `execve` 로 제자리에서 바꾸지만 Windows 는 M5y 의 앞단 · 자식 구조(`winhop`)를 쓴다(F45). 인계 문서는 상속 핸들로 주고 그 값을 `--handoff-handle <n>` 으로 넘긴다. POSIX 는 `--handoff-fd` 를 그대로 쓴다. 상속은 그 핸들 하나와 표준 입출력으로 좁힌다. `rcmw` 의 재시작과 따라가기는 정해진 종료 코드로 앞단에 알리고 앞단이 다시 띄운다. 앞단이 죽으면 Job Object 가 `rcmw` 와 잡까지 끝낸다. R2 는 `worker_launch.py` 와 `handoff.rs` 를 같이 고친다.

R2 는 자리표시를 모두 실제 구현으로 바꾼다. 끝에 `not_yet` 은 0건이다. grep 으로 센다. 앞단 관문도 R2 가 연다. `worker_launch.refuse_unsupported` 의 Windows 거절을 없앤다. PE 헤더 판정, `rcmw.exe` 이름, `SERVED_TARGETS` 의 `x86_64-pc-windows-msvc`, `_strict_dir` 의 Windows 갈래까지 R2 가 한다. 그래서 R2 의 e2e 행이 R2 에서 돈다. WM63 은 R2 행이다.

Windows 에서 `rcmw` 의 재시작은 앞단이 새 자식을 띄우는 것이다. 그 사이에 잠금이 비면 치우기가 워커를 죽은 것으로 볼 수 있다. 그래서 Windows 에서는 Python 앞단이 워커 세션 잠금을 쥔다(결정 776 · 783). `rcmw` 는 그 잠금을 다시 잡지 않고 인계 문서의 키 `session_lock_by_front` 를 본다. 세부는 아래와 같다.

- 떠나기(F70): Windows `rcmw` 는 `startup_leave` 의 두 갈래를 정해진 종료 코드 둘로 바꾼다. 하나는 「leaving: 알리미에게 넘김」 이고 하나는 「left: 치움」 이다. 두 값은 R2 가 다른 종료 코드와 겹치지 않게 정하고 표로 잠근다. 앞단은 이 두 코드에서만 잠금을 놓는다. leaving 이면 Python 알리미를, left 면 Python 치우기를 띄운다. 그 밖의 종료 코드(충돌, 강제 종료)에서는 놓지 않는다. 치우기를 띄운 뒤 앞단은 종료 0 으로 끝나고 작업은 다시 띄우지 않는다.
- Job 이 비기를 기다림: 앞단은 잠금을 놓기 전에 Job 의 활성 프로세스가 0 이 되기를 10초 기다린다. 남아 있으면 `TerminateJobObject` 로 끝내고 다시 5초 본다. 그래도 남으면 잠금을 놓지 않고 치우기를 띄우지 않으며 이유를 찍고 종료 1 로 끝난다.
- 앞단이 스스로 끝날 때: 작업 `/End` 의 Ctrl-Break, 로그오프, 종료로 앞단이 스스로 끝날 때도 같은 규칙(10초, `TerminateJobObject`, 5초)으로 Job 의 프로세스가 0 이 되기를 기다린 뒤에 끝나면서 잠금을 놓는다. 그래도 남으면 잠금을 쥔 채 이유를 로그에 적고 끝난다. 프로세스가 끝나면 잠금은 OS 가 푼다(WM169). 세션 파일은 앞단만 쓴다. 같은 사용자가 그 파일을 고치면 새 앞단이 10초 기다린 뒤 종료 1 로 끝날 수 있다. 이 경우는 번거로울 뿐 권한을 넘지 않으므로 받아들인다.
- 앞단이 강제로 죽었을 때: 세션 파일에는 `rcmw` 의 pid 와 프로세스 생성 시각(`GetProcessTimes`)을 적는다. 새 앞단은 잠금을 쥔 뒤 그 pid 를 `OpenProcess(SYNCHRONIZE)` 로 연다. 생성 시각이 같을 때만 그 핸들이 끝나기를 10초 기다린다. 열 수 없거나 생성 시각이 다르면 이미 끝난 것으로 본다(pid 재사용, 재부팅). 10초 뒤에도 같은 프로세스가 살아 있으면 종료 1 로 끝난다.
- 판 맞춤(F68): 앞단은 이미 있는 `worker_launch.check_file` 을 Windows 에서도 그대로 탄다. 판이 다르면 지금처럼 `LaunchError` 로 멈추고 Python 으로 물러서지 않는다. 판이 다를 때 Python 워커로 물러서던 4판의 규칙은 버린다.
- 인계 키(F69): `session_lock_by_front` 는 Windows 인계 문서에만 들어간다. 벡터 `tests/vectors/worker/handoff_keys.json` 에 `windows_keys` 목록을 따로 둔다. 키 집합 시험은 OS 에 따라 `keys` 또는 `keys + windows_keys` 를 본다. POSIX 의 `keys` 목록은 바뀌지 않는다.

배포(결정 773, R3)는 릴리스 워크플로, `SHA256SUMS`, 설치기의 대상 목록, 골든, 짝 기능의 e2e 를 맡는다. 릴리스 워크플로에는 `windows-latest` 짓기와 연기 시험 잡을 더한다. `SHA256SUMS` 에는 `<sha256>  x86_64-pc-windows-msvc/rcmw.exe` 줄이 더해져 두 줄이 된다. 설치기의 대상 목록에도 Windows 대상을 더한다. 이 바이너리는 메인이 어느 OS 든 내준다. `SERVED_TARGETS` 와 파일 이름 `rcmw.exe` 는 R2 가 이미 바꿔 두었다. Windows 용 `rcmw` 를 릴리스 때 처음 짓지 않도록 `ci.yml` 에 수동(`workflow_dispatch`) Windows 짓기 잡을 더한다. §6 의 마지막 실기 앞에 그 잡을 한 번 돌린다. WM84 는 워크플로 글을 읽는 시험이다.

Windows `rcmw` 는 같은 골든(`tests/golden/worker/` 와 `tests/golden/worker_pair/`)을 통과한다. 허용하는 차이는 Python 워커의 Windows 와 같은 `platform_values` 줄이고 R3 이 골든에 win32 줄을 더한다(F50).

짝지은 Rust 워커의 M13 기능(떠나기, SSH, 메인 되기)은 Python 도우미를 부른다. 그래서 PR5 · PR6 · PR8 의 Windows 갈래를 그대로 쓴다. R3 은 이 기능들을 끝에서 끝까지 시험한다(WM83).

시험은 이렇게 나눈다. Rust 단위 시험 가운데 POSIX 전용은 `#[cfg(unix)]` 로 두고 Windows 짝 시험을 더한다. `tests/rust_tool.py` 에는 Windows 갈래를 둔다(F50). Windows 의 cargo 시험은 이 PC 에서 돌린다. 맥미니의 `rcm/ci` 는 POSIX cargo 를 계속 돈다.

### 4.11 처음 설치할 때 없는 필수 항목을 설치한다(PR9, 결정 774 · 775 · 779 · 781)

말 6 은 Windows 에 처음 설치할 때 Rust 같은 필수 항목이 없으면 설치할 수 있게 하라는 요구다. 1.0.0 요구 10 도 같은 방향이다. 서브워커에 플러터나 파이썬 같은 설치가 없으면 설치 마지막에 설치할 것의 목록을 전달하라는 것이고 메인워커와 버전이 맞아야 한다고 했다(F52).

설치기는 세 묶음을 본다.

- rcm 자체는 Python 3.12 와 Git 이다. 지금처럼 winget 사용자 범위로 설치한다.
- Rust 워커를 쓰는 컴퓨터는 `rcmw.exe` 만 받는다. Rust 툴체인은 필요 없다.
- 이 컴퓨터가 빌드 머신으로 쓰일 때 필요한 개발 도구다. 메인의 프리셋이 이 컴퓨터(풀)에 요구하는 도구가 1.0.0 요구 10 에 해당한다. rustup 과 VS 빌드 도구는 프리셋과 상관없이 없으면 늘 이 목록에 든다(결정 781). 메인에 짝지은 뒤 `rcm doctor --json` 의 「설치할 것」 목록(메인의 버전 확인 값 포함)을 받아 한 화면에 보이고 한 번 동의받아 설치한다.

`[[tools]]` 의 `install` · `install_argv` · `install_admin` 에 OS 키 `windows` 를 더한다(결정 775, 결정 470 을 넓힌다). 새 설정 모양은 만들지 않는다. 값의 모양은 `darwin` · `linux` 와 같다(F63). `install.windows` 는 표시용 문자열이다. `install_argv.windows` 는 단계 목록이고 단계 하나가 문자열 목록이다(예: `[["winget", "install", "--id", "GitHub.cli", "-e", "--source", "winget"]]`). `install_admin` 은 관리자가 필요한 OS 키의 목록이다. 다만 워커는 메인이 준 `install_admin` 에 든 `windows` 를 무시하고 관리자 여부를 워커의 허용 표에서만 정한다. `bin_dirs.windows`(winget 설치 뒤의 PATH)도 같은 OS 키 규칙으로 더한다. PR9 는 `examples/server.toml` 과 `templates/server.toml` 에 예를 더한다. `/worker/spec` 의 모양은 그대로이고 값 하나가 늘 수 있을 뿐이다. 지금 doctor 의 「설치할 것」은 이 키의 OS 값(`darwin`, `linux`, `any`)만 보고 Windows 는 `any` 만 본다(결정 470, F52).

워커가 실행하는 것은 워커 코드 안의 허용 표뿐이다(결정 779). 표는 아래와 같다.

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

워커는 메인이 준 `install_argv.windows` 를 실행하지 않는다(결정 779). 메인이 준 단계에서 읽는 것은 `--id <id>` 와 `--version <판>` 둘뿐이다. id 가 허용 표에 있으면 워커는 표의 argv 를 실행한다. `--version` 값이 `^[0-9][0-9A-Za-z.+-]{0,31}$` 에 맞으면 그 argv 뒤에 `--version <판>` 을 붙인다. 판은 동의 화면에 그대로 보인다(RB13). 다른 인자가 붙었거나 id 가 표에 없거나 모양이 다르면 실행하지 않고 「손으로 칠 명령」 으로만 보인다. 인자는 셸 없이 argv 로 넘긴다. 관문은 두 곳에 둔다(F71). 단계를 만드는 `doctor.plan_method` 는 Windows 에서 허용 표의 argv 만 싣는다. 단계를 실행하는 `core/install.parse_tools` 와 그 실행기는 Windows 에서 표에 없는 단계를 다시 거절한다. 두 번 확인하는 것이다. 그래서 기존 길로 표에 없는 Windows 단계가 도는 일이 없다. `core/doctor.install_os_key` 에는 win32 이면 `windows` 를 돌려주는 갈래를 더한다. PR9 의 파일에 `doctor.py`, `capabilities.py`, `core/install.py` 를 더한다. 4판이 적은 관문 함수 이름은 코드에 없으므로 버린다(RC1).

도구 설치는 짝짓기가 끝나 메인의 신원을 확인한 뒤에만 한다. 가짜 메인이 짝짓기 전에 목록을 줄 수 없게 하려는 것이다. 처음 컴퓨터가 메인이 되는 경우는 자기 설정이라서 같은 표만 쓴다.

rustup 은 기본으로 stable 을 깐다. 레포 안에서는 `rust-toolchain.toml` 이 판을 정하므로 메인과 같은 판이 된다. 요구 10 이 말한 「버전이 맞아야함」이 이 경우다. WM85 의 판 확인은 레포 안에서 한다.

rcm 은 winget 을 승격해서 실행하지 않는다(결정 779). VS 빌드 도구 설치기는 `--quiet` 이면 승격을 요구하며 오류 740 으로 끝날 수 있어서 `--passive` 를 쓴다. 승격 없이 띄웠을 때 스스로 UAC 를 띄우는지는 PR9 의 build-lead 가 재어 §13 에 적는다. 띄우지 않고 실패하면 그 도구는 손으로 칠 명령으로만 보인다. 모든 도구 설치는 승격 없이 돈다. `vs-build-tools` 처럼 기계 전체에 설치하는 것은 그 설치기가 스스로 UAC 를 띄운다. 그래서 rcm 의 승격은 한 번이다(4.7). VS 빌드 도구를 고르면 그 설치기의 UAC 가 하나 더 뜰 수 있고 동의 화면이 이것을 미리 말한다. winget 은 절대 경로로 찾는다. `shutil.which` 를 쓰지 않고 `%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe` 를 쓰며 지금 폴더에서 찾지 않는다. winget 은 승격되지 않은 같은 사용자로 돌므로 그 자리에 심긴 파일이 얻는 권한은 사용자 권한보다 크지 않다.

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

진행 상황은 표의 상태 칸에 적는다. 지금은 6번이 진행 중이다.

| # | 할 일 | PR | 기대는 것 | 상태 |
|---|---|---|---|---|
| 1 | 명세 격리 반박 라운드 · 승인 | — | — | 7라운드에서 HIGH 0, 9판. 통합 브랜치에 `9e98f4ed`(머리 `d9e42149`)로 합쳤다. |
| 2 | 물결 1a 짓기(병렬) · 격리 검증 · 합침 | PR1 R1 | 1 | 마쳤다. PR1 은 `6f7f3f15`(머리 `7b4afeac`), R1 은 `ea813a8d`(머리 `1bba4a42`)로 합쳤다. 둘 다 격리 검증을 두 라운드씩 거쳤다. 자세한 것은 13.2 와 13.3 에 있다. |
| 3 | 물결 1b 짓기 · 검증 · 합침 | PR3 | 2 | 마쳤다. PR3 은 `7f380117`(머리 `5c4dd166`)로 합쳤고 검증은 다섯 라운드였다. 자세한 것은 13.4 에 있다. |
| 4 | 물결 1 확인: Windows 전체 시험, Linux 전체 시험(WSL), 맥미니 `rcm run rcm-ci --source git_ref --ref feat/windows-native-worker-together -f plan=full --no-wait`(macOS cargo · 골든 · 변이) | — | 2 3 | 마친 것으로 세고 실패를 적는다. Windows 전체 시험(`ea813a8d`)은 `nw134` 하나만 실패했다(F26, PR9). Linux(WSL) 전체 시험(`ea813a8d`)은 바탕과 같은 실패 103 개에 새 실패 2 개였고 새것은 `d358e337` 이 고쳤다. 맥에서만 나던 실패는 `551df3dd` 가 고쳤다. 맥미니 `rcm-ci` plan=full 은 #5172 가 ruff 에서(고침), #5174 가 pytest 에서(`551df3dd` 로 고침), #5178 이 pytest 에서 실패했다. #5178 의 실패는 dev 의 CSP, `nw134`, Rust 시간 초과 `r2_rp147` 이고 `r2_rp147` 은 #5182 에서 통과했다. #5182 는 `7f380117` 에서 돌았고 실패는 알려진 둘, `test_the_page_has_no_inline_style_its_csp_refuses`(dev 쪽 결함이고 다른 세션이 고친다)와 `test_nw134`(PR9 가 고친다)뿐이었다. cargo 시험은 518 개 통과했다. 같은 잡에서 `sh24`·`sh25` 가 끝정리 때 「worker processes leaked」를 냈는데 WSL 에서 세 번 모두 통과해서 맥의 부하 흔들림으로 봤다. 이 잡들은 `rcm/ci` 의 변이와 골든 단계까지 가지 못했다. 맥 plan=full 이 초록으로 끝난 기록은 재료에 없음. 물결 1 확인은 마친 것으로 세고 물결 2 에서 다시 확인한다. |
| 5 | 물결 2 짓기(병렬) · 검증 · 합침(PR4 → PR5 → PR6 → R2) | PR4 PR5 PR6 R2 | 4 18 | 마쳤다. PR4 `6c53b9ed`(머리 `b1b32046`), PR5 `01ba4388`(머리 `160075b4`), PR6 `b4d8ae89`(머리 `8e0e333b`), R2 `bc85fe00`(머리 `7418ee4c`) 순서로 합쳤다. 격리 검증은 PR4 셋, PR5 셋, PR6 둘, R2 둘이다. 자세한 것은 13.5~13.8 에 있다. |
| 6 | 물결 2 확인(4 와 같은 셋) | — | 5 | Windows 와 WSL 은 마쳤다. Windows 전체 시험은 1.0.0 의 POSIX 전용 시험 때문에 6600초에 시간이 다 됐고, 13.2 의 WM2 묶음(`70f5a4ab`)은 `nw134` 하나만 실패했다. WSL 전체 시험은 실패 105 개였고 바탕에 없던 것은 같은 시점의 `origin/dev` 에서도 똑같이 실패하거나 병렬 실행 때만 흔들렸다. M17 회귀는 없었다. 맥미니 `rcm-ci` 는 오너가 멈춰 두어서 오너의 허락을 기다린다. |
| 7 | 물결 3a 짓기(병렬) · 검증 · 합침 | PR7 R3 | 6 | 마쳤다. R3 `c0de0dba`(머리 `7e2e2c3f`), PR9a `5de298cf`(머리 `ad1fb41e`), PR7 `e3f44cf8`(머리 `2113549d`) 순서로 합쳤다. PR7 은 여덟 라운드 검증을 거쳤다. 자세한 것은 13.12, 13.13, 13.15 에 있다. |
| 8 | 물결 3b 짓기 · 검증 · 합침 | PR8 | 7 | 마쳤다. PR8 은 `63aa3991`(머리 `ebaf7e7e`)로 합쳤고 검증은 아홉 라운드였다. 1라운드 뒤 오너가 D1(메인 교체 때 UAC 를 묻지 않고 설치 때 준비)과 D2(은퇴한 Windows 메인의 서버 작업은 은퇴 모드로 남김)를 정했다. 자세한 것은 13.16 에 있다. |
| 9 | 물결 3 확인(4 와 같은 셋) + `ci.yml` 의 Windows 짓기 잡 한 번 | — | 8 | 끝(§13.17, 맥미니 `rcm-ci` 는 오너 재개 뒤) |
| 10 | 물결 4 짓기 · 검증 · 합침 | PR9 | 9 18 | 끝(PR9a §13.13, PR9b §13.18) |
| 11 | 문서 | PR10 | 10 | 끝(`63824497`) |
| 12 | 마지막 실기: §7 의 (live) 행 전부(이 PC · 맥미니, 오너와 시간 맞춤) | — | 11 | |
| 13 | 마지막 엣지 감사: §7 의 「엣지」 · 「되돌릴 수 없음」 행을 통합 브랜치 코드에 대고 | — | 11 | 끝(§13.19) |
| 14 | GAP 고침 | — | 12 13 | 끝(§13.19, `1dee2c79`) |
| 15 | **오너에게 dev 로 들일지 묻는다**. 결정 777 는 2026-12-15 에 오너가 답했다(말 7) | — | 14 | |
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
| 열린 핸들 때문에 반쯤 지운 상태 | 754(제자리 삭제 금지), WM27 |
| 같은 포트에 서버 둘 → 두 메인 | 763, WM10 · WM49 |
| 메인이 된 Windows PC 가 Public 망이라 맥이 못 닿음 | 756 · 778 · Q3, WM44 · WM90(아니요면 요약이 「다른 컴퓨터가 못 닿을 수 있다」 를 적음) |
| S4U 작업에 네트워크 자격 증명이 없어 SMB · 자격 증명 저장소를 쓰는 프리셋 실패 | M5y 와 같은 한계. 문서에 적음(PR10) |
| sshd 설치가 보안 표면을 연다 | Q2 로 오너가 정함. 키만, 사람이 켠 sshd 는 건드리지 않음 |
| Windows Defender 가 판 폴더 · 작업 폴더 스캔으로 rename 을 막음 | `winfiles` 재시도(2초), WM18 · WM27 |
| 이 PC 의 UAC · 재부팅 실기가 오너의 손을 요함 | (live) 행은 오너와 함께, 시간을 미리 알림 |
| 관리자 계정의 키를 사용자 파일로 돌려 UAC 우회 길이 생김 | 777(오너 답 c): 관리자 계정의 키는 승격 파일에만, WM114 |
| 승격된 단계가 심긴 실행 파일을 돌림 | 741: winget 은 승격하지 않고 절대 경로로, WM109 |
| 옮기기가 실패해 워커가 꺼진 채 남음 | 744: 작업 상태를 먼저 적고, 잠금을 못 쥐면 되돌리고, rename 이 실패하면 꺼 둔 채 다시 실행을 안내, WM116 · WM117 |
| 은퇴한 메인에 방화벽 규칙이 열린 채 남음 | 740: `revert-wanted` 표시와 doctor 안내, 되돌렸다고 말하지 않음, WM99 · WM126 |
| 망 규칙에 원격 주소 범위가 없어 Private 망의 누구나 포트에 닿음 | 받아들임: 맥이 Tailscale(100.x)에서 닿아야 한다. 토큰 인증이 막는다. 문서에 적음(PR10) |
| 승격 없는 프로세스가 기록을 심어 승격된 실행이 남의 규칙 · 망을 바꿈 | 746: 승격된 쪽은 `%ProgramData%\rcm\installed.json` 만 따르고 이름을 검증 · 다시 읽음, WM138 · WM139 |
| SSID 가 승격된 명령에 끼어 코드가 돎 | 값은 `-EncodedCommand` 안의 데이터로, 프로필은 GUID 로, WM140 |
| 관리자 키가 떠난 뒤에도 남음 | 777(오너 답 c): `expiry-time` 과 다음 승격 실행, doctor 안내, WM157 |
| 쉼을 본 뒤 `/End` 까지 사이에 메인이 준 잡 | 받아들임: 잡이 밀려 있으면 늘 생길 수 있다. 그 잡은 막 받은 참이라 보통 아직 스냅샷을 받는 중이고 1.0.0 의 `lost` 규칙으로 처리된다. 옮기기는 1.0.x 에서 1.1.0 으로 한 번만 일어난다(WM172) |
| 설치 도중 죽은 뒤 사람이 sshd 를 손으로 설치하면 rcm 이 자기 것으로 보고 `rcm.conf` 를 씀 | 받아들임: 설치 전 상태가 「없음」 인 기록과 그 사이의 손 설치가 겹치는 좁은 경우뿐이다. `rcm.conf` 는 키 전용으로만 바꾼다(WM179) |
| 같은 사용자의 악성 프로그램이 승격 전에 설치기 · venv · 데이터를 바꿈 | 받아들임: rcm 이 막을 수 없는 범위(사용자 쓰기 가능 코드). 대신 승격된 단계는 데이터를 `-EncodedCommand` 로 받고 본 스크립트는 해시를 맞춰서만 실행하며, 키 지문을 승격된 콘솔에서 확인받고, 승격 동의 없이 관리자 권한에 닿는 상시 경로를 만들지 않는다(777 · 784), WM159 · WM160 |
| 관리자 SSH 가 만료로 조용히 닫힘 | 747: 30일, 7일 전부터 doctor 안내, WM168 |

## 11. 결정 표

오너 확인 칸의 「확정」은 오너가 한 말이 있는 결정이다. 「추천」은 이 명세가 권하는 값이다. 결정 페이지의 아홉 질문에는 오너가 모두 답했다(§11.1). 요청과 다른가 칸에는 오너의 요청이나 계획의 기본값, POSIX 동작과 달라지는 곳을 적었다. 결정 777 는 2라운드 뒤 오너에게 물었고 2026-12-15 에 답을 받았다(Q7).

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다른가 |
|---|---|---|---|---|
| 748 | Windows 메인 | Windows 11 에서 코디네이터 명령 전부. 결정 448 과 585 를 뒤집는다 | 확정(2026-12-15, 말 3) | — |
| 749 | Windows 의 Rust 워커 | 짓는다(`x86_64-pc-windows-msvc`). 결정 448 의 Rust 절반도 뒤집는다 | 확정(2026-12-15, Q1 = b) | 계획의 기본값과 다름 |
| 750 | 잠금 | Windows 는 `winfiles` 의 1바이트 잠금, 기다림 · 시한은 각 자리의 POSIX 규칙 | 추천 | — |
| 751 | 소유자 판정 | 소유자 SID == 지금 사용자 SID, 못 읽으면 거짓 | 추천 | — |
| 752 | 비공개 파일 · 폴더 | Windows 는 ACL, 권한 비트 검사는 POSIX 에만 | 추천 | — |
| 753 | 바꾸기 · 지우기 | Windows 는 `winfiles` 재시도 도우미 | 추천 | — |
| 754 | 떠나기 rename 실패 | Windows 는 제자리에서 지우지 않고 표지를 남겨 다음 기동이 잇는다 | 추천 | POSIX 와 다름 |
| 755 | 서비스 | 작업 스케줄러(S4U). 메인과 워커는 작업 둘 | 추천 | — |
| 756 | 방화벽 | 메인 역할만, 같은 승격 안에서 PowerShell `New-NetFirewallRule` 로 고유 이름(`rcm-tcp-<port>`, `rcm-mdns`)의 포트 · 프로토콜 규칙, Private · Domain, 만든 이름을 `installed.json`(784)에 적고 그것만 지운다. Public 망이면 Private 으로 바꿀지 한 번 묻는다 | 확정(2026-12-15, Q3 = a) | — |
| 757 | mDNS | Windows 는 IPv4 인터페이스마다 광고 · 찾기(`IP_MULTICAST_IF`, `GetAdaptersAddresses`), PR4. 바인드 실패는 `advertise.error` | 추천 | — |
| 758 | 첫 컴퓨터가 메인 | Windows 도 `none_seen` → coordinator-worker(Windows 의 조건은 780) | 확정(말 3) | — |
| 759 | 메인 교체 | `target_windows` 를 뺀다. 두 방향 | 확정(말 3, 요구 2) | — |
| 760 | SSH | Windows 메인의 `device_ssh` 를 한다. Windows 워커는 설치기가 동의를 받아 OpenSSH 서버를 설치, 키만 | 확정(2026-12-15, Q2 = a) | — |
| 761 | 설치기 | 이름 `rcm-install-windows.*`, 역할 자동 · 지정, 승격 한 번, 판 폴더, 제자리 업그레이드 | 추천 | — |
| 762 | (지움 — 769 로 바뀜) | — | — | — |
| 763 | 포트 | Windows 는 `SO_EXCLUSIVEADDRUSE` | 추천 | — |
| 764 | 릴리스 드라이버 | Windows 는 일반 파일 + PATHEXT 확장자 또는 인터프리터 | 추천 | — |
| 765 | 판 고정 | ps1 · cmd 의 판은 1.1.0 릴리스 커밋이 올린다 | 추천 | — |
| 766 | dev 로 들이기 | 통합 브랜치에 PR 별로 합치고 마지막에 dev 로 한 PR | 확정(2026-12-15, Q4 = a) | — |
| 767 | 레인 | 모두 short. 실기 · 엣지 감사는 마지막에 한 번 | 확정(2026-12-15, Q5 = b) | 계획의 기본값과 다름 |
| 768 | 짓기 · 시험 | 짓기 build-lead(sonnet, high) 병렬, 시험 isolated-verifier · live-verifier(sonnet) | 확정(말 4) | — |
| 769 | Windows 경로 | `%LOCALAPPDATA%\rcm\{config,data,worker,state,cache,logs}`, 설치는 `%LOCALAPPDATA%\Programs\rcm` | 확정(2026-12-15, Q6 = b) | 계획의 기본값과 다름. M5y 464 · 483 을 뒤집음 |
| 770 | 경로 옮기기 | 런타임은 옮기지 않고 옛 배치를 읽는다. 옮기기는 설치기가 작업을 끄고 `.moving.json` 을 먼저 써서 한다 | 추천 | — |
| 771 | rcmw 플랫폼 층 | `rcmw::os::{unix,windows}`, 의존 `windows-sys`. R1 은 플랫폼 층 전부 + `not_yet` 자리표시, R2 가 자리표시를 다 지우고 앞단 관문 · PE · `.exe` 까지 | 추천 | — |
| 772 | rcmw 앞단 · 자식 | Windows 는 Python 앞단이 남고 rcmw 는 Job Object 안의 자식, 인계는 상속 핸들 `--handoff-handle` | 추천 | — |
| 773 | rcmw 배포 | `x86_64-pc-windows-msvc/rcmw.exe`, `SHA256SUMS` 두 줄, `windows-latest` 짓기 잡 + `ci.yml` 의 수동 Windows 짓기 잡 | 추천 | — |
| 774 | 필수 항목 설치 | rcm 자체(Python · Git), 메인 프리셋의 도구(doctor 목록, 한 번 동의, winget), Rust 는 rustup + `rust-toolchain.toml` | 확정(2026-12-15, 말 6) | — |
| 775 | `[[tools]]` 의 windows 키 | `[[tools]]` 의 `install` · `install_argv` · `install_admin` 에 OS 키 `windows`. 새 모양 없음, `/worker/spec` 모양 그대로. 결정 470 을 넓힘 | 추천 | — |
| 776 | Windows 잠금 자리와 세션 잠금 | 데이터 밖 바이트 `2**40` 을 잠근다(Python · Rust 같음). Windows 의 rcmw 워커는 Python 앞단이 세션 잠금을 쥔다(인계 키 `session_lock_by_front`, 세부는 783) | 추천 | — |
| 777 | Windows 워커의 SSH 키 파일 | rcm 이 설치한 sshd 는 전역 `PasswordAuthentication no` · `KbdInteractiveAuthentication no`(`rcm.conf`, `Match` 없음, `sshd -T` 로 확인). 관리자가 아닌 계정은 사용자 `authorized_keys`. 관리자 계정은 설치기의 승격 단계가 `administrators_authorized_keys` 에 한 줄을 넣고, 갱신 · 제거는 다음 승격 실행 때(그동안 `admin_keys_need_elevation`). 관리자 판정은 그룹 소속(`is_admin_member`). 사용자 키 파일이 남에게 쓰기 열려 있으면 `keys_file_shared` | 확정(2026-12-15, Q7 = c) | 추천(a)과 다름. 만료와 떠나기 정리가 늦다 |
| 778 | 망 범주 바꾸기 | `Set-NetConnectionProfile`(프로필은 승격된 쪽이 인터페이스 GUID 로 다시 찾고 이름은 명령에 넣지 않음), 인터페이스 GUID · 프로필 이름 · 전후 범주를 `installed.json` 에 적고, 메인 역할로 정해진 뒤에만 묻는다. 승격 없는 은퇴는 `revert-wanted` 표시를 남기고 다음 승격 실행이 되돌린다 | 추천(Q3 = a 의 방법) | — |
| 779 | 도구 설치의 신뢰 경계 | 워커의 허용 표에 있는 id 만, 표가 정한 argv 만(메인 argv 에서는 id · 판만 읽음), 짝짓기 뒤에만, winget 은 승격하지 않고 절대 경로로. 관문은 `doctor.plan_method` 와 `core/install.parse_tools` 두 곳. 설치는 설치기 콘솔에서만 | 추천 | — |
| 780 | Windows 의 「메인 없음」 판정 | 찾기 성공 + 켜진 IPv4 인터페이스를 모두 센다 · 뺀다로 가르고(가상 · 터널 · 프로필과 게이트웨이 없음은 뺌, 게이트웨이 있는데 프로필 없음은 unsure) 센 것이 모두 Private/Domain + 그 프로필의 유니캐스트 응답 허용(기본값). 조회는 PowerShell 한 번, JSON 파일. 실패는 `windows_unsure`. cygwin · msys 는 `other_none`. `ActiveStore` 로 읽고 차단 규칙 · 제3자 방화벽 · 질의하지 않은 인터페이스는 unsure, 루프백 갈래는 오류가 아님 | 추천 | 요구 5 의 「묻지 않고」를 Windows 에서 조건부로 좁힘 |
| 781 | 말 6 의 범위 | rcm 자체 + 메인 프리셋 도구 + rustup · VS 빌드 도구는 늘 제안(기본 예) | 추천(말 6 의 읽기) | — |
| 782 | 경로 옮기기의 안전 | 작업 상태를 `.moving.json` 에 먼저 적고, 잠금을 쥔 채 옮기고, 잠금을 못 쥐면 작업을 되돌리고(rename 실패면 꺼 둔 채 안내), 새 작업은 꺼진 채 등록했다가 끝에 켠다. 다른 볼륨 · 사람이 적은 경로는 옮기지 않는다. `.moving.json` 의 `phase` 가 `moving` 이거나 읽을 수 없으면 런타임 명령은 종료 1. 설치기 뮤텍스, 이름 닫힌 목록, 원자적 쓰기, 이름마다 다시 해도 같은 결과, rename 실패 때는 작업을 꺼 둔 채 다시 실행을 안내, 끝에 `.moving.json` 을 지움. `phase`(`moving` · `enabling`)로 런타임이 켜진 작업을 막지 않음, 이어 하는 실행은 작업을 꺼 둔 채, 뮤텍스는 `Global\rcm-installer-<SID>` | 추천 | — |
| 783 | Windows rcmw 의 세션 잠금 | 앞단이 잠금을 쥐고 rcmw 의 leaving · left 코드에서만 놓는다. 놓기 전에 Job 이 비기를 기다리고(안 비면 놓지 않음), 새 앞단은 옛 rcmw 의 pid + 생성 시각으로 기다린다. 판 맞춤은 기존 `check_file`(물러서지 않음). 인계 키는 Windows 에만, 벡터의 `windows_keys` | 추천 | — |
| 784 | 승격된 쪽이 믿는 기록 | `%ProgramData%\rcm\installed.json`(승격 단계만 씀, Administrators 만 쓰기). 승격 없는 쪽은 내용 없는 표시만. 이름은 패턴으로 검증하고 실제 규칙을 다시 읽음. 값은 명령 줄 글로 끼우지 않는다. 승격된 자식은 `-EncodedCommand` 로 스크립트와 데이터를 받음, `%ProgramData%\rcm` 은 직접 만들고 검증 | 추천 | — |
| 785 | 관리자 키 줄의 수명 | 30일(관리자가 아닌 계정은 7일 그대로). 7일 전부터 doctor 안내. `expiry-time` 을 받지 않으면 옵션 없이 쓰고 doctor 가 말한다. 떠난 뒤 남는 기간은 최대 30일 | 확정(2026-12-15, Q9) | 777(Q7 = c)의 세부 |

### 11.1 오너의 답

결정 페이지 질문은 아홉이었다. 오너가 2026-12-15 에 모두 답했다. Q1 부터 Q6 까지는 말 5 이고 메모는 없다. Q9 는 5라운드 뒤에 물었고 답은 말 8 이다. Q7 · Q8 은 2라운드 뒤에 물었고 답은 말 7 이다. Q1 · Q5 · Q6 의 답은 1판이 적은 기본값과 다르고 Q7 의 답은 4판의 추천(a)과 다르다.

| 질문 | 오너의 답(말 5 · 말 7) | 기본값과 | 반영한 곳 |
|---|---|---|---|
| Q1 Windows 의 Rust 워커 | b 「이번에 Windows용 rcmw도 짓기」 | 다름 | 결정 749 · 771 · 772 · 773, 4.10, R1 · R2 · R3 |
| Q2 Windows 워커의 SSH | a 「설치기가 sshd 설치」 | 같음 | 결정 760 · 777, 4.4 · 4.7, PR6 · PR9 |
| Q3 메인을 Public 망에 설치 | a 「개인으로 바꿀지 한 번 묻기」 | 같음 | 결정 756 · 778, 4.5, PR7 |
| Q4 dev 로 들이기 | a 「통합 브랜치에 모아 한 PR」 | 같음 | 결정 766, §5 |
| Q5 레인 | b 「모두 short — 빠르지만 실기·엣지 감사를 PR마다 하지 않는다. 마지막 실기에서 한꺼번에 본다.」 | 다름 | 결정 767, §5 |
| Q6 경로 | b 「Windows 관례대로 %LOCALAPPDATA% — %LOCALAPPDATA%\rcm 으로 옮긴다. 기존 Windows 워커를 옮기는 단계가 늘고 문서가 OS별로 갈린다.」 | 다름 | 결정 769 · 770, 4.9, PR3 · PR9 |
| Q7 관리자 계정의 SSH 키 | c 「설치 때 승격 파일에 한 번」 | 추천(a)과 다름 | 결정 777, 4.4, PR6 · PR9 |
| Q8 sshd 측정 | a 「이 PC에 설치해 재기」 | 같음 | §6 의 18. 오너의 답은 「물결 4 앞」 이었다. PR6 의 키 줄 옵션이 측정에 기대므로 물결 2 앞으로 당겼다(RE5). 2026-12-15 첫 UAC 요청은 승인되지 않아 측정은 아직이다. 다음 UAC 는 오너와 시간을 맞춘다 |
| Q9 관리자 키 줄의 수명 | 「30일 (Recommended)」 | 같음 | 결정 785, 4.4 |

## 12. 격리 반박에서 바뀐 것

1라운드(2026-12-15): isolated-verifier 둘(sonnet), 2판 커밋 `eeb388f5` 를 읽음. HIGH 9 · MED 22 · LOW 7. 모두 3판에 반영했다.

반박 번호의 A 와 B 는 격리 검증자 둘을 가른다.

| 반박 | 등급 | 2판 | 3판 | 결정 |
|---|---|---|---|---|
| B1 도구 설치 신뢰 경계 | HIGH | 메인의 id 를 설치 | 허용 표 · 정해진 argv · 짝짓기 뒤 · 승격 안 함 | 779 |
| B2 경로 옮기기 재개 · 도는 워커 | HIGH | 런타임이 옮김, 둘 다 있으면 멈춤 | 런타임은 옛 배치를 읽고, 설치기가 작업을 끄고 `.moving.json` 먼저 | 770 |
| B3 방화벽 규칙이 프로그램에 묶임 | HIGH | 서비스 Python 규칙 | 포트 기준 규칙 | 756 |
| B4 관리자 키 파일을 승격 없이 못 고침 | HIGH | `administrators_authorized_keys` | `rcm.conf` 의 `Match User` 로 사용자 파일 | 777 |
| B5 R1 이 오류 0 을 못 만듦 | HIGH | R1 = 층 + 오류 0 | R1 = 층 + 자리표시 | 771 |
| B6 R2 e2e 가 R3 관문을 기다림 | HIGH | 관문 R3 | 관문 · PE · `.exe` 를 R2 로 | 771 |
| B7 「0대」 를 믿어 메인 둘 | HIGH | win32 → none_seen | 조건부, 아니면 묻기 | 780 |
| B8 변이가 맥에서 안 잡힘 | HIGH | `win` 행만 | 변이마다 단위 짝 | §7 변이 표 |
| A1 종료 코드 | HIGH | WM42 · WM45 종료 2 | 설치기 1 · setup 2 | — |
| A2 `[[tools]]` 새 모양 | MED | 표 값 | OS 키만 더함 | 775 |
| A3 464 · 483 을 말하지 않음 | MED | — | §1 · 769 에 적음 | 769 |
| A4 Rust 거절의 자리 | MED | cli 관문 | `worker_launch`, R2 | — |
| A5 cygwin · msys | MED | — | `other_none` | 780 |
| A6 · B9 같은 물결의 의존 | MED | PR1 · PR2 병렬, PR8 3 | PR2 를 PR1 에, PR8 3b | — |
| A7 PR3 의 파일 | MED | 셋 | 26 파일, 1b | — |
| A8 문서 시험이 PR 마다 빨강 | MED | PR10 에 몰아 | 동작 PR 이 같이 고침 | — |
| A9 POSIX 확인이 늦음 | MED | 물결 1 만 | 물결마다 셋(§6 4 · 6 · 9) | — |
| A10 실기 표시 | MED | `(live)` 앞 | 끝에 | — |
| A11 WM34 · WM91 의 PR | MED | PR6 | PR9 · 둘로 나눔 | — |
| A12 말 6 을 좁힘 · VS 도구 | MED | 프리셋이 원할 때만 | 늘 제안, VS 빌드 도구 포함 | 781 |
| A13 시험 준비 | MED | 읽기 전용 · 승격 | 거부 ACE · 가짜 승격 | — |
| A14 종류 칸 · 빠진 되돌릴 수 없음 | MED | 없음 | 종류 칸, WM99 · WM100 · WM101 | — |
| A15 mDNS 막힘 | MED | 재지 않음 | F53 실측, 인터페이스마다, 묻기 | 780 |
| B10 잠금이 데이터를 막음 · 재시작 틈 | MED | 자리 0 | `2**40`, 앞단이 쥠 | 776 |
| B11 TIME_WAIT | MED | — | 15초 다시 바인드 | — |
| B12 범주 바꾸기 방법 · 되돌리기 | MED | netsh | `Set-NetConnectionProfile`, 적고 되돌림 | 778 |
| B13 sshd 규칙 프로필 | MED | — | Private · Domain | 777 |
| B14 관찰 못 하는 행 | MED | — | WM44 · WM45 · WM52 · WM79 · WM2 고침 | — |
| B15 Windows rcmw 를 릴리스 때 처음 지음 | MED | release.yml 만 | `ci.yml` 수동 잡, §6 9 | 773 |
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
| RB1 승격된 winget 이 심긴 파일을 돌림 | HIGH | VS 도구를 승격 단계에서 winget | winget 은 승격하지 않음, 절대 경로 | 779 |
| RB2 Tailscale 이 Private 이라 Public LAN 에서 메인 둘 | HIGH | 쓴 인터페이스 가운데 하나라도 Private | 가상 · 터널 제외, 모두 Private/Domain | 780 |
| RB3 관리자 키를 사용자 파일로 = UAC 우회 | HIGH | `Match User` 로 사용자 파일(추천) | 관리자 계정은 키를 넣지 않음, ⛔ 로 오너에게 | 777 |
| RB4 옮기기 실패 때 작업이 꺼진 채 | HIGH | 끄고 실패면 종료 1 | 상태를 먼저 적고 되돌림, 꺼진 채 등록 | 782 |
| RB5 옮기는 동안 다른 명령 | MED | 잠금을 볼 뿐 | 잠금을 쥔 채, `.moving.json` 이면 런타임 종료 1, 다른 볼륨 | 782 |
| RB6 설정에 적힌 옛 경로 | MED | — | 그 이름은 옮기지 않음 | 782 |
| RB7 잠금 fd 의 위치 | MED | 자리만 | seek 후 0 으로 되돌림 | 776 |
| RB8 앞단 잠금의 떠나기 · 강제 종료 · 판 차이 | MED | — | 떠나기 코드, pid 기다림, 판 같음 | 783 |
| RB9 sshd 설정의 뜻 | MED | `Match User` | 전역 한 줄, `Match` 없음, 다시 띄움, 측정 단계 | 777 |
| RB10 승격 없는 은퇴 · 색인 · 같은 이름 규칙 | MED | 은퇴가 되돌림 | `revert-pending.json`, 프로필 이름, 기록한 이름만 | 756 · 778 |
| RB11 방화벽 판단을 글로 읽음 | MED | `netsh` | PowerShell 속성, 실패는 unsure | 780 |
| RB12 VS 작업 부하와 argv 꼴 | MED | 한 가지 꼴 | 도구마다 워커가 정한 argv | 779 |
| RB13 오래된 판 설치 | LOW | 판 정규식 | 동의 화면에 판을 보임 | 779 |
| RA1 이유 어휘의 닫힌 집합 | MED | `sshfiles.py` 만 | 다섯 자리와 시험, 옛 `windows` 받기 | 777 |
| RA2 `install_argv` 의 모양 | MED | 문자열 목록 | 단계 목록, `install_admin` 무시 | 775 |
| RA3 M8 설치 길 | MED | 새 함수 | `doctor.py` 에 관문 | 779 |
| RA4 행의 PR | MED | PR7 | PR7 · PR8 · PR9 로 나눔 | — |
| RA5 찾기 앞 Public 질문 | MED | 찾기 앞 | 메인으로 정한 뒤, 기본 규칙으로 조건 셋째 | 778 · 780 |
| RA6 `rcm setup` 의 승격 | MED | 근거 없는 종료 2 | PR7 이 승격을 더함, 종료 1 | — |
| RA7 sshd 를 잴 곳 | MED | PR6 | PR9 앞 측정 단계(오너 동의) | 777 |
| RA8 변이 짝이 단위가 아님 | MED | e2e · win 짝 | 단위 행 WM130 ~ WM132 | — |
| RA9 756 · 757 의 글 | LOW | 옛 글 | 고침 | 756 · 757 |
| RA10 `mdns.py` 의 PR | LOW | PR8 | PR4 | 757 |
| RA11 같이 도는 칸 | LOW | R1 · R3 | — | — |
| RA12 F56 의 셈 | LOW | 79곳 | 77곳, Python 16 · 글 10 | — |
| RA13 F8 의 줄 | LOW | 1503 | 1496-1497 | — |
| RA14 인계 키의 POSIX | LOW | — | Windows 에만 | 783 |
| RA15 F53 의 출처 | LOW | 스크립트 | 측정 방법을 적음 | — |
| RA16 예시 설정 · `bin_dirs` | LOW | — | PR9 에 더함 | 775 |

3라운드(2026-12-15): isolated-verifier 둘(sonnet), 4판 커밋 `cb9246a2` 와 3판에서 바뀐 곳을 읽음. HIGH 5 · MED 18 · LOW 6. 모두 5판에 반영했다. 그 사이 오너가 777(Q7 = c)와 sshd 측정(Q8 = a)에 답했다.

| 반박 | 등급 | 4판 | 5판 | 결정 |
|---|---|---|---|---|
| RD1 · RC4 승격된 쪽이 사용자 자리의 기록을 따름 | HIGH | `state\*.json` | `%ProgramData%\rcm\installed.json`, 표시만, 이름 검증 | 784 |
| RD2 SSID 가 승격된 명령에 끼어듦 | HIGH | `-Name <프로필 이름>` | JSON 파일, GUID 로 찾음 | 784 |
| RD3 기본 mDNS 규칙은 Python 을 들이지 않음 | HIGH | 5353 들어옴 규칙 | 유니캐스트 응답 허용(F66 · F67) | 780 |
| RC1 없는 함수에 관문 | HIGH | `install_plan` | `plan_method` · `parse_tools`, `install_os_key` | 779 |
| RC2 판 맞춤이 이미 있음 · 물러서지 않음 | HIGH | Python 으로 물러섬 | 기존 `check_file`, 멈춤 | 783 |
| RD4 세지 않은 인터페이스 | MED | 걸러서 셈 | 모두 셈 · 뺌, 식별 중이면 unsure, GUID | 780 |
| RD5 · RC8 pid 재사용 | MED | pid | pid + 생성 시각, 핸들 | 783 |
| RD6 · RC8 Job 이 안 빔 · 종료 코드 | MED | — | 놓지 않음, 코드 둘, 종료 0 | 783 |
| RC9 Rust 떠나기 두 갈래 | MED | 코드 하나 | leaving · left | 783 |
| RD7 `.moving.json` 이 깨짐 · 다시 함 · 되풀이 | MED | — | 원자적, 이름마다 같은 결과, 작업 꺼 둠 | 782 |
| RD8 설치기 둘 | MED | — | 뮤텍스, 이번에 만든 것만 지움 | 782 |
| RC3 6 과 7 사이 | MED | 6 에서 지움 | 7(끝)에서 지움 | 782 |
| RD9 · RC6 관리자 판정 | MED | — | `is_admin_member`, 실패면 관리자 | 777 |
| RC7 관리자 계정에 쓸모없는 sshd | MED | 키 없음 | 오너 답 c 로 승격 파일에 한 번 | 777 |
| RD10 `sshd_config` 가 없음 · 다시 실행 | MED | — | 시작했다 멈춤, `sshd -T` 셋 확인 | 777 |
| RD11 · RC5 기록 없는 규칙 · 중간 실패 | MED | 기록만 봄 | 의도 먼저, 같으면 받아들임, 처음 실패에서 멈춤 | 784 |
| RC10 인계 키 벡터 | MED | 그대로 | `windows_keys` | 783 |
| RC11 777 답과 측정의 순서 | MED | 15행 | 답 받음, 18 을 물결 2 앞으로 | — |
| RC12 `revert-pending` 의 주인 | MED | PR7 · PR8 | PR7 이 모양, PR8 은 표시, PR9 행 | 784 |
| RD12 설치하는 자리 · UAC | LOW | — | 설치기 콘솔에서만, 동의 화면 | 779 |
| RD13 PowerShell JSON | LOW | — | `@()` · UTF-8 파일 · 정수 · 한국어 | 780 |
| RC13 파일 목록 | LOW | — | 더함 | — |
| RC14 옛 글자 | LOW | `program=` | `-Program Any`, 새 이름 | — |
| RC15 rcm 작업 예외 | LOW | — | 인자만 다르면 rcm 작업 | — |
| RC16 sshd 측정 전 설계 | LOW | — | 18 을 물결 2 앞으로 | — |

4라운드(2026-12-15): isolated-verifier 둘(sonnet), 5판 커밋 `d3e28c35` 과 4판에서 바뀐 곳을 읽음. HIGH 3 · MED 10 · LOW 6. 모두 6판에 반영했다. RF1 의 「같은 사용자의 악성 프로그램」 부분은 받아들였다(§9).

| 반박 | 등급 | 5판 | 6판 | 결정 |
|---|---|---|---|---|
| RE1 · RF4 켠 작업이 표지에 막힘 · 이어 하는 실행 | HIGH · MED | 7 에서 표지 지움 | `phase`, 6 에서 enabling, 8 에서 지움, 이어 하는 실행은 꺼 둠 | 782 |
| RF1 승격된 쪽에 넘기는 스크립트 · 데이터 · 키 | HIGH | JSON 파일 | `-EncodedCommand`, 키 지문 확인, 키 줄 검증, 받아들인 범위 | 784 · 777 |
| RF2 차단 규칙 · 그룹 정책 · 제3자 방화벽 | HIGH | 프로필 값만 | `ActiveStore`, 차단 규칙, 제3자, unsure | 780 |
| RE2 `--apply-ssh-key` 의 주인 | MED | PR7 | PR9, 표시는 PR5 · PR6 | 777 |
| RE3 sshd 설치 기록의 순서 | MED | — | 「설치하는 중」 먼저 | 777 |
| RE4 · RF5 설치기 단계와 승격 한 번 | MED | 셋이 어긋남 | 4.7 의 단계 표, 승격된 자식이 잠금 | — |
| RE5 측정 뒤 이 PC 의 상태 · 시기 | MED | — | 18 에 전후 상태, 시기 바뀐 것을 §11.1 에 | — |
| RE6 질의하지 않은 인터페이스 | MED | 행 없음 | unsure, WM163 | 780 |
| RF3 `%ProgramData%\rcm` 을 미리 만듦 | MED | — | 직접 만들고 검증 | 784 |
| RF6 관리자 키 수명 | MED | — | 30일 | 785 |
| RF7 루프백 갈래 | MED | — | 오류 아님 | 780 |
| RE7 WM115 의 되돌리기 | LOW | 한 행 | WM164 로 나눔 | — |
| RE8 F68 의 줄 | LOW | 404-414 | 414 | — |
| RE9 WM125 · WM126 | LOW | 섞임 | 나눔 · 남는 항목 | — |
| RF8 앞단 스스로 끝남 | LOW | 빠짐 | 같은 규칙 | 783 |
| RF9 뮤텍스 범위 | LOW | `Local\` | `Global\…-<SID>` | 782 |
| RF10 의도 항목 · 포트 범위 | LOW | — | 지움 · 1~65535 | 784 |

5라운드(2026-12-15): isolated-verifier 둘(sonnet), 6판 커밋 `bd1d78c8` 과 5판에서 바뀐 곳을 읽음. HIGH 1 · MED 9 · LOW 6. 모두 7판에 반영했다. RH5 는 오너에게 물어 30일로 확정했다(Q9).

| 반박 | 등급 | 6판 | 7판 | 결정 |
|---|---|---|---|---|
| RG1 · RH4 옮기기가 잡 기다림보다 앞 | HIGH · MED | 옮기기 → 기다림 | 기다림 → 옮기기, 옛 배치에 서버 작업 없음 | 782 |
| RG2 · RH1 · RG5 뮤텍스 앞의 짝짓기 | MED · LOW | 3 에서 뮤텍스 | 1 에서 뮤텍스, 옮기다 멈춘 PC 는 짝짓기를 뒤로 | 782 |
| RG3 되돌리기가 새 규칙을 지움 | MED | 맨 끝 | 방화벽 앞 | 784 |
| RG4 `--apply-ssh-key` 의 파일 | MED | `cli.py` 만 | `setup.py` · 새 모듈 | — |
| RH2 · RG6 6 과 7 사이 | MED · LOW | 알림 없음 | doctor 줄, `/Run` 은 돌지 않을 때만, WM116 나눔 | 782 |
| RH3 인코딩된 명령의 크기 · 결과 | MED | 스크립트 전부 | 시작 스크립트 + 해시, 길이 검사, `last-elevated.json` | 784 |
| RH5 관리자 키 30일 | MED | 추천 | 오너 확정(Q9) | 785 |
| RH6 키 파일 ACL · 옆으로 옮기기 실패 | MED | — | ACL 다시 주고 다시 읽음, 실패면 종료 1 | 777 · 784 |
| RG7 만료의 출처 | LOW | 지문만 | 넣은 시각 · 만료 시각 | 785 |
| RH7 들어오는 연결 모두 차단 | LOW | — | `AllowInboundRules`, SecurityCenter2 못 읽으면 unsure | 780 |
| RH8 다른 관리자 계정 · `installed.json` 동시 고침 | LOW | — | 거절, `Global\rcm-programdata` | 784 |
| RH9 사람이 나중에 설치한 sshd | LOW | — | 설치 전 상태를 적음 | 777 |

6라운드(2026-12-15): isolated-verifier 둘(sonnet), 7판 커밋 `61ad603e` 과 6판에서 바뀐 곳을 읽음. HIGH 1(두 표가 같은 것) · MED 6 · LOW 6. 모두 8판에 반영했다. 2초 창과 sshd 손 설치 경우는 받아들였다(§9).

| 반박 | 등급 | 7판 | 8판 | 결정 |
|---|---|---|---|---|
| RI1 · RJ1 옮기는 워커의 잡을 기다리지 않음 | HIGH | 메인의 큐 기다림만 | 워커 쪽 쉼(메인 기록 + 프로세스 트리), 30분, 아니면 종료 1 | 782 |
| RI2 · RJ2 지난 결과 파일 | MED | id 없음 | 실행 id, 종료 코드가 이김 | 784 |
| RJ3 다시 메인이 될 때의 범주 | MED | 되돌린 뒤 묻지 않음 | 되돌린 뒤의 범주로 묻기 | 778 |
| RI4 · RJ4 다른 관리자 판정 | MED | 표시를 쓴 계정 | `installed.json` 의 SID, PR7 · PR9 | 784 |
| RJ5 `%ProgramData%\rcm` 읽기 | MED | 쓰기만 말함 | Users 읽기와 실행 | 784 |
| RI3 뮤텍스 먼저 · 짝짓기 미루기 행 | MED | 없음 | WM182, 변이 | 782 |
| RJ6 `rcm-programdata` 뮤텍스 | LOW | — | 고치는 동안만, 30초, 버려진 것 | 784 |
| RJ7 · RI6 해시 세부 | LOW | — | 바이트로 한 번 읽음, 인자 전체 길이, 해시의 뜻 | 784 |
| RI5 옛 참조 | LOW | 4.7 의 3 | 4.7 의 1 | — |
| RI7 · RJ8 변이 · WM176 | LOW | — | 변이 여섯, WM176 나눔(WM186), §9 | — |

7라운드(2026-12-15, 마무리): isolated-verifier 둘(sonnet), 8판 커밋 `3b5f32a9` 과 7판에서 바뀐 곳을 읽음. HIGH 0 · MED 6 · LOW 7. 두 표 모두 HIGH 가 없어 라운드를 닫았다. MED · LOW 는 모두 9판에 반영했다.

| 반박 | 등급 | 8판 | 9판 | 결정 |
|---|---|---|---|---|
| RL1 워커 토큰으로 부를 API | MED | 이름 없음 | `GET /api/status` 의 레인, 매칭 규칙 | 782 |
| RL2 모름을 쉼으로 읽음 | MED | — | 모름은 쉬지 않음, WM172 의 경우 | 782 |
| RL3 기다리는 동안 죽음 | MED | `moving` 먼저 | `waiting` 먼저, 멈춘 뒤 `moving`, WM188 | 782 |
| RK1 · RL4 메인 쪽 잡 기다림의 행 | MED | WM172 를 바꿔 씀 | WM187 로 되살림, 변이 짝 | 782 |
| RL5 2초 창의 이유 | MED | 좁다 | 시한, 밀려 있으면 늘 생김을 §9 에 | 782 |
| RL6 · RK2 SID 가 없을 때 · 두 번째 사용자 | MED · LOW | — | 없으면 거절, 다른 계정 설치기 거절 | 784 |
| RL7 범주 질문의 대상 | LOW | — | 기록 GUID = 메인 인터페이스, 지금 범주 = 바꾼 뒤 | 778 |
| RL8 뮤텍스 읽기 쪽 · 거부 · DACL | LOW | — | 읽기는 다시 읽기, 거부는 종료 1, DACL | 784 |
| RL9 · RK3 BOM · 워커 프로세스 찾기 · 이어 하기 | LOW | — | BOM 뗌, `EnginePID`, 이어 하면 기다리지 않음 | 782 · 784 |
| RK4 PR9 의 뮤텍스 | LOW | — | PR7 도우미를 씀 | 784 |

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
| 같은 키에 `expiry-time` 이 하루 뒤 | 로그인된다 | 결정 785 의 30일 줄이 그대로 돈다 |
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

WM2 실행 기록(머리 `7b4afeac`, 이 PC): `pytest tests/test_win_*.py tests/test_windows_wsl*.py tests/test_docs_windows_*.py tests/test_m17_pr1_*.py -rs` 가 1327 통과, 1 실패, 23 건너뜀이다. 실패는 `test_nw134` 하나이고 원인은 `rcm-native-worker.ps1` 의 `$Version = '0.15.1'` 이다. F26 대로 PR9 가 고친다. 건너뜀 23 은 Linux 스크립트 18, 작업 스케줄러 환경 변수 2, POSIX 워커 1, Windows 밖 전용 1, 긴 경로 설정 1 이다.

### 13.3 R1 (`feat/rcmw-windows-platform-layer`, 머리 `1bba4a42`)

통합 브랜치에는 `ea813a8d` 로 합쳤다. 1라운드 머리는 `e6da4681` 이고 2라운드가 그 위에 고침을 더했다. 커밋은 아홉 개다. R1 의 검증 결과 파일(out.json)은 남아 있지 않다. 그래서 아래 행은 커밋 메시지와 진행 기록에서 옮겼고 행마다 커밋을 달았다. 검토 diff(`.scratch/verify-r1/r1.diff`, `r2.diff`)는 줄 단위로 읽지 않았다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세와 다름 | POSIX 에서만 도는 Rust 시험 모듈 | §4.10 마지막 문단: POSIX 전용 Rust 단위 시험에 `#[cfg(unix)]` 를 달고 Windows 짝 시험을 더한다 | 첫 커밋 `e6da4681` 은 시험 모듈 전체를 `cfg(all(test, unix))` 로 막았다. 고침 `0efe1814` 가 모듈 단위의 막음을 걷어 냈다. 대신 시험 하나하나와 도우미에 `#[cfg(unix)]` 를 달았다(모듈 14개). Windows `cargo test --locked` 의 통과가 139 에서 333 으로 늘었다(실패 0, 무시 2). Windows 짝 시험은 아직 R2 몫이다 | 모듈을 통째로 막으면 두 OS 에서 결과가 같아야 하는 시험까지 빠진다 (`0efe1814`) |
| 명세에 없음 | 시험 도우미 `pair_state` | 없음 | 도우미가 `geteuid` 를 바로 불러서 시험 열두 개가 막혀 있었다. `os::euid` 로 바꿨고 그 가운데 열 개가 Windows 에서 돈다 (`0efe1814`) | Windows 에는 `geteuid` 가 없다 |
| 명세에 없음 | 워커 시험의 핸드오프 JSON | 없음 | Windows 경로의 역슬래시를 이스케이프하지 않고 핸드오프 JSON 에 써서 시험 백 개 가까이가 해석에 실패했다. 시험 코드에서 고쳤다 (`0efe1814`) | Windows 의 경로 구분자 때문이다 |
| 명세에 없음 | `.gitattributes` 에 `tests/golden/worker/disk/*/jobs/1/stream.log` 의 `-text` | 없음 | 더했다. 시험 `rw3_the_python_outbox_reads_back_and_saves_the_same_bytes` 는 고치기 전에 길이가 7 이 아니라 8 로 나와 빨갰다 (`4969883a`) | `autocrlf` 체크아웃은 LF 를 CRLF 로 바꾸는데 이 시험은 파일을 바이트로 읽는다 |
| 명세에 없음 | Windows 의 `supervise` | §4.10 은 플랫폼 층이 맡을 일만 적는다(Job Object, `LockFileEx`, 비공개 파일, 재분석 지점을 따라가지 않는 열기, 난수, 사용자와 홈, 시계, 호스트 표본, 콘솔 신호). `supervise` 는 적지 않았다 | `supervise` 는 POSIX 파일 그대로 둔다. Windows 에는 상수 셋과 「not supported」로 끝나는 `main` 만 있는 인라인 모듈을 뒀다 (`33ded6b3`) | 컴파일만 되게 둔 자리 채움이다. R2 가 완성한다 |
| 명세에 없음 | `windows-sys` 허용 목록 시험이 `[target.…]` 의존성과 실제로 쓰는 기능을 읽는다 | §4.10: 허용 목록 시험 `tests/test_rust_deps_m5u.py` 가 `windows-sys` 를 받아들이게 고친다 | 시험은 이제 소스가 쓰는 모듈과 켠 기능을 맞대 본다. `tests/rust_tool.py` 를 Windows 에서 import 할 수 있다. cargo 출력은 UTF-8 로 읽는다. 기본값 cp949 로 읽으면 한국어 오류 문구에서 깨졌다 (`aa0ab1b9`, `33ded6b3`) | WM72·WM73·WM78 을 먼저 빨갛게 만들려면 필요했다 |
| 명세에 없음 | `windows-sys` 판 | 「필요한 기능만 켠 windows-sys」 | `windows-sys` 0.61 이다 (`33ded6b3`) | 사실 기록이다 |
| 명세에 없음 | 변이 `rcmw-win-lock-not-shared-with-python` | §7.1 에 있다(R1, 「WM78 Rust 단위 쌍둥이」) | `LOCK_BYTE_OFFSET` 을 `1 << 40` 에서 `1 << 39` 로 바꾸는 변이로 더했다. 상수 줄에 `// mutcheck:` 표시를 달았고 `os::tests::wm78_the_lock_byte_is_two_to_the_fortieth` 가 잡는다. 둘째 커밋은 ruff E501 을 넘지 않게 `old` 문자열을 줄였다. 기준 문구는 그대로다 (`ff402dc5`, `1bba4a42`) | WM78 |
| 명세에 없음 | `rcmw::os::windows::read_access` | §4.10 은 이 층이 비공개 파일(ACL)을 맡는다고만 적는다 | 객체 허용 항목과 콜백 허용 항목(`OA`, `XA`, `ZA`)도 SID 자리로 센다. 모르는 항목 종류는 건너뛰어 비공개로 치지 않고 오류(읽을 수 없는 목록)로 본다. 마스크가 0 인 항목을 건너뛰던 줄은 지웠다 (`bdafa79c`) | Python `winrules` 는 허용 항목을 모두 센다. 닫힌 쪽으로 읽는다(P3 1라운드 F2) |
| 명세에 없음 | `rcmw::os::windows::pid_alive` | 없음 | `WAIT_OBJECT_0` 일 때만 「살아 있지 않음」이다. `WAIT_FAILED` 와 그 밖의 값은 살아 있는 것으로 본다 (`bdafa79c`) | 함수 자신의 문서와 맞춘다. 닫힌 쪽이다(P3 F3) |
| 명세에 없음 | Windows 의 `marker::write` | 없음 | 폴더를 `File::open` 으로 열어서 이름 바꾸기가 끝난 뒤에 접근 거부가 났다. 이제 `os::sync_dir_path` 를 쓴다. 막혀 있던 `rp208` 쓰기 시험이 Windows 에서 돈다 (`bdafa79c`) | P3 1라운드에서 찾았다 |
| 명세에 없음 | 남에게 열린 파일의 음성 시험 | 없음 | `private_problem` 이 남에게 열린 파일(POSIX `0644`, Windows Everyone 읽기)을 걸러 내는지 보는 시험을 더했다 (`bdafa79c`) | 닫힌 쪽을 확인한다 |
| 명세에 없음 | 프로세스 안 핸들 시험의 이름 | 없음 | 다른 프로세스를 보는 것처럼 들리지 않게 이름을 고쳤다. 프로세스를 넘는 짝 시험은 PR1 뒤의 일이라 거기서 더했다 (`bdafa79c`) | 이름이 하는 일과 맞지 않았다 |
| 명세에 없음 | Windows 에서 `tests/rust_tool.py` 의 빌드 잠금 | 없음 | `_windows_lock` 은 `OSError` 면 무엇이든 다시 시도했다. 이제 잠금이 바쁠 때(EACCES, EDEADLK)만 다시 시도한다. 시험 `test_wm72_the_windows_build_lock_retries_only_a_busy_lock` 은 고치기 전에 빨갰다 (`97355775`) | 잘못된 fd 가 오면 끝없이 돌게 되어 있었다 |
| 명세에 없음 | 라이브러리 맨 위의 Windows `allow(dead_code …)` | §4.10: R2 가 자리 채움을 모두 갈아 끼워서 끝에는 `not_yet` 이 0 개다 | R2 가 모듈을 이을 때까지 둔다 (`e6da4681`) | R2 가 지운다 |
| 명세에 없음 | 아직 옮기지 않은 곳 | §4.10: `os::windows::not_yet` 자리 채움. 예는 `collect::open_anchored`, `tar` 풀기, `runner::spawn` 이다 | 명세대로 「unsupported」를 돌려준다 (`e6da4681`) | R2 몫이다. 명세와 맞지만 §13 이 정확한 자리를 적도록 넣었다 |

R1 을 마칠 때 기록한 조건은 다음과 같다. Windows `cargo build --locked` 는 오류 0 이고 Windows `cargo test --locked` 는 333 통과다. linux-gnu 와 aarch64-apple-darwin 에서 `cargo check --all-targets` 가 깨끗하다. 변이 기준 418 개는 저마다 한 번씩만 찾아진다. PR1 과 R1 을 합친 시험 42 개가 cargo 와 함께 통과한다(`0efe1814`, `ff402dc5`).

진행 기록은 뒤처리 둘을 남겼다. `test_rust_build_m5u` 가 `fcntl` 을 import 하는 것과 Windows 에서 `test_mutcheck_anchors` 의 `win-ctrl-break` 가 걸리는 것이다. 둘은 뒤에 `d358e337` 과 `551df3dd` 가 처리했다. 검토자가 낸 발견(F1 에서 F9)의 원문 파일은 재료에 없음. 위 행은 커밋 메시지와 진행 기록이 적은 것만 옮겼다.

### 13.4 PR3 (`feat/win-paths-under-localappdata`, 머리 `5c4dd166`)

통합 브랜치에는 `7f380117` 로 합쳤다. 짓는 쪽의 첫 머리는 `2a6915d8` 이다. 검증 결과 파일은 없고 짓는 쪽의 진행 파일만 남았다. 아래 행은 그 진행 파일과 커밋 메시지에서 옮겼다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세에 없음 | 표시 타입 `DefaultPath` | §4.9: `paths.py` 가 자리를 고르고 사람이 준 자리가 이긴다 | 기본 `data_dir` 는 `str` 의 하위 타입 `DefaultPath` 다. 그래서 사람이 똑같은 문자열을 쳐 넣어도 둘을 가를 수 있다 (`478e3328`) | 「사람이 준 자리가 이긴다」를 시험하려면 필요했다 |
| 명세에 없음 | 일의 순서 | PR 하나 | 첫 커밋은 순수 리팩터다. 16 개 파일의 기본 자리를 값을 바꾸지 않고(Windows 에서도) `paths.py` 로 옮겼다. 다음이 빨간 시험이고 그다음이 Windows 배치다 (`478e3328`) | POSIX 를 바이트 단위로 같게 지킨다 |
| 명세에 없음 | 「옮기는 중」을 처리하는 고리 | §4.9: 명령은 한 줄을 찍고 1 로 끝난다 | `paths.Moving` 은 `SystemExit` 의 하위 클래스다. `cli._main`, `rcm doctor`, 제출 앞의 `rcm run` 에 처리기가 있다 (`478e3328`, `be486903`) | `except Exception` 이 이것을 삼키면 안 된다 |
| 명세에 없음 | 어떤 `.moving.json` 을 믿나 | §4.9: 읽을 수 없거나 믿을 수 없는 파일은 「옮기는 중」으로 본다. 이름은 닫힌 목록과 작업 이름으로 적는다 | 다음 경우에도 옮기는 중으로 본다: JSON 이 아님, 모르는 `phase`, `..` 나 경로 구분자가 든 이름, 폴더나 링크, 1 MiB 초과. `enabling` 은 끝났다는 뜻이고 새 배치를 쓴다(WM171). `waiting` 은 옮기는 중이 아니다(WM188). `names` 는 `paths.MOVE_NAMES` 에 있는 것만 받는다. `tasks` 는 rcm 작업 이름 둘(`paths.TASK_NAMES`)을 키로 하고 값이 bool 인 것만 받는다 (`be486903`, `1f1ed545`) | 명세는 생각만 적었다. 정확히 무엇을 거부할지는 짓는 쪽이 정했다 |
| 명세에 없음 | `MOVE_NAMES` 가 빠짐없나 | 「닫힌 목록(설정, 데이터, 상태, 캐시, 로그의 정해진 이름)」 | 목록에 `server-moved.json`(설정), `clients`, `follow.json`, `workers`(캐시)가 들어 있다. 잠금 `*.lock`, 임시 파일(`*.tmp`, `.tmp-*`, `.trash-*`, `.<name>.<hex8>`, `.<name>.<pid>.<hex>.new`, `.<name>.rcm-left-<hex32>`), 넘김마다 생기는 `handover-replaced-<hid>` 와 `handover-failed-<hid>` 는 `is_transient()` 가 이름으로 뺀다. 런타임이 쓰는 파일 이름을 모두 모아서 어느 목록에도 없는 이름이 있으면 실패하는 시험이 있다 (`8a8d113d`, `a197e8de`, `f01e0822`, `aa8428db`) | 검토 R2-1 과 3라운드에서 나왔다 |
| 명세에 없음 | 설정 폴더를 파일마다 고른다 | 「설정 폴더」 | `user_config_dir()` 에 파일 이름을 넘긴다. 옛 `worker.toml` 과 새 `client.toml` 이 섞인 배치에서는 파일마다 자기 배치를 고른다. 부르는 곳(leave, setup, doctor, remote_worker, worker_helper, install)은 모두 이름을 넘긴다. 이름 없이 부르면 AST 시험이 실패한다 (`1f1ed545`, `891356e5`, `f01e0822`) | 1라운드 HIGH F1: `rcm leave` 가 없는 새 `worker.toml` 을 가리켜서 토큰이 든 옛 파일을 남겼다 |
| 명세에 없음 | 설정 객체는 처음 고른 자리를 기억한다 | 없음 | `ServerConfig.data_dir` 와 `WorkerConfig.data_path` 는 객체마다 기본 자리를 한 번만 고른다. 값은 dataclass 필드가 아니라 인스턴스 속성에 둔다 (`5cc360b1`, `c9ccd526`) | 도는 서버나 워커에 표지 파일이 생기면 레인 스레드 안에서 `Moving` 이 올라와 레인이 소리 없이 끝났다 |
| 명세에 없음 | 사람이 자리를 줬으면 조용하다 | 「사람이 준 자리가 이기고 아무것도 옮기지 않는다」 | `setup` 에 `--config` 나 `--data-dir` 를 줬거나 `data_dir` 를 물어서 받았으면 기본 자리를 고르지 않는다. 안내도 경고도 찍지 않는다. 서버 `setup` 의 `--data-dir` 도 같다. `doctor --config` 도 안내를 찍지 않는다(`paths.quiet`) (`40312fbb`, `8a8d113d`) | 검토 F3 과 R2-2 |
| 명세에 없음 | 옮기는 중이면 keeper 와 `release golive` 가 일찍 멈춘다 | 「읽거나 쓰는 명령은 … 한 줄을 찍고 1 로 끝난다」 | keeper 는 옮기는 중이라는 줄을 stderr 에 찍고 1 로 끝난다. stderr 가 없으면(pythonw 등) 줄만 건너뛴다. `rcm release golive` 는 서버에 무엇이든 보내기 전에 제출 기록의 자리를 고른다 (`40312fbb`) | F4·F5: golive 가 서버 잡을 만든 뒤에야 멈췄다 |
| 명세에 없음 | Windows 서버 템플릿 | 없음 | Windows 에서 `read_template` 은 POSIX 자리 문자열을 그 PC 의 절대 경로로 바꾼다. 켜져 있는 `data_dir` 줄은 주석으로 돌려서 기본 자리가 이기게 한다. 켜진 줄이 없으면 `setup.server_toml` 이 주석 처리된 줄을 되살린다. 이것이 없으면 `test_setup_first_install` 시험 36 개가 깨졌다 (`be486903`, `2a6915d8`) | 전체 시험을 바탕과 견줘서 찾았다 |
| 명세에 없음 | `doctor` 가 옛 자리도 본다 | §4.9: 옛 배치와 호환한다 | Windows 에서 `doctor` 는 새 배치를 골랐어도 마지막에 옛 `~/.config/rcm/service` 의 잡 파일까지 찾는다 (`a74fb60e`) | 1.1.0 전에 설치한 잡이 있다 |
| 명세에 없음 | `rcm leave --help` | 없음 | `--config` 도움말이 `paths.shown` 으로 OS 마다 기본 자리를 적는다 (`f6814249`) | Windows 에서도 도움말이 `~/.config/rcm/worker.toml` 이라고 했다 |
| 명세에 없음 | 일부러 POSIX 문자열로 남긴 곳(F56 grep 목록) | §4.9: PR3 가 Python 파일 16 개와 텍스트 파일 10 개의 옛 경로 문자열을 바꾼다 | 이제 `paths.*` 를 쓰는 Python 호출 자리는 become, cli, config, core/setup(staged, legacy), device_ssh, doctor, follow, leave_cleanup, leave_marker, leave_cli(도움말), remote_worker, setup, ssh_offer, submissions, worker_helper, worker_install, worker_keeper 다. POSIX 문자열로 남긴 곳은 `install.py`(`.local/share` 뿌리 이름, `.local/bin`), `setup._DATA_DIRS`, `core/setup` 의 `DEFAULT_DATA_DIR`·`log_dir`·`keeper_log`(순수 함수), `config.py` 의 `DEFAULT_*` 표시, `core/install.py` 의 fish conf.d, systemd 사용자 유닛 폴더, `doctor` 의 user_dir, 쓰지 않는 `leave_marker.DEFAULT_DATA_DIR` 이다. 텍스트 쪽은 SKILL.md 넷의 문구를 OS 마다 나눴다. 템플릿은 쓸 때 `paths.localize` 가 그 PC 에 맞춘다. `.plist`, `rcm_ci_job.sh`, `rcm_ci_watch.py`, `rcm_ci_status.py`, `ci-watch.toml`·`presets.ci.toml` 은 POSIX 로 남는다. launchd 와 sh 로 도는 빌드 머신 파일이다 | 범위를 정한 결과다 |
| 명세에 없음 | 변이(처음 넷과 그 뒤) | §7.1 의 PR3 변이 | 짓는 쪽이 처음 넣은 넷은 `win-paths-old-layout-ignored`, `win-paths-explicit-config-overridden`, `win-moving-marker-ignored-by-runtime`, `win-runtime-blocks-enabling-marker` 다. 뒤에 `win-paths-config-file-name-ignored`, `win-marker-names-not-closed`, `win-marker-tasks-not-closed`, `win-config-data-dir-not-remembered`, `win-worker-data-path-not-remembered`, `win-golive-state-path-precheck-removed`, `win-run-state-path-precheck-removed`, `win-transient-dot-temp-ignored` 를 더했다. `device-ssh-include-any-data-dir` 와 `m8-config-flag-is-not-server-toml` 은 기준 줄을 다시 맞췄다 (`c1923167`, `1f1ed545`, `5d8502b8`, `c2c440d3`) | 검토 라운드마다 더했다 |
| 명세에 없음 | WM70·WM71 은 지킴 시험이라 바탕에서도 초록이다 | 「시험은 먼저 빨갛게」 | WM70(사람이 준 자리가 이긴다)과 WM71(POSIX 값이 같다)은 바탕에서 빨갛게 만들 수 없다. WM70 은 변이로 증명한다. WM71 은 바탕에 있던 문자열과 견준다 | 시험의 성질이 그렇다 |
| 명세에 없음 | Windows 에서만 짓는 쪽은 POSIX 실패를 놓친다 | 없음 | 4라운드에서 Linux 시험 2 개가 실패한 뒤 규칙을 더했다. 짓는 쪽은 바꾼 시험을 WSL `~/rcm-m17` 에서도 돌린다. writer 가 이끄는 시험은 이제 `follow.save_record` 를 거쳐 Windows DLL 을 부르지 않는다. 서버 템플릿 시험은 기대 문자열을 Windows 꼴로 만든다 (`5c4dd166`) | 진행 기록에 교훈으로 남겼다 |
| 명세에 없음 | 문서 | §4.9: OS 마다 문서를 쓴다 | usage.md(한국어판 포함)와 configuration.md 가 폴더 여섯, 옛 자리, 둘 다 있을 때의 경고, 사람이 준 자리가 이긴다는 것을 적는다. 시험은 `tests/test_docs_m17_pr3_paths.py` 이고 코드가 찍는 「옮기는 중」 줄을 그대로 인용한다 (`6048cd06`) | 명세와 맞는다. 기록으로 남긴다 |

PR3 가 다른 PR 로 넘긴 것이 있다. `rcm run` 경고가 상태 파일 경로를 보여 주는 일(`e.strerror`)과 `rcm cancel` 이 SID 를 찍는 일은 PR7 이 `cli.py` 에서 정한다. `submissions.refusal()` 호출도 PR7 몫이다. `core.log_dir(TASK)` 는 PR4 로 넘겼다. PR9 로 넘긴 것은 13.9 에 모았다.

Windows 호스트에서만 `in63` 이 실패한다. Linux 에서는 `in5` 와 `in7` 만 실패하며 둘 다 WSL 에서만 나고 PR3 전부터 있었다.

### 13.5 PR4 (`feat/win-coordinator-serves`, 머리 `b1b32046`)

통합 브랜치에는 `6c53b9ed` 로 합쳤다. 검증 결과 파일은 2라운드 것이고 머리 `c87b9890` 을 가리킨다. 그 뒤로 커밋 여섯이 더 들어갔다. 「메인」이라고 적은 것은 메인 세션이 정했다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세와 다름 | 파일 바꾸기를 맡는 모듈(F1, F17) | §4.1: 서버의 자리 약 61 곳이 `winfiles.replace`, `rename`, `remove_tree` 를 거친다 | 명세에 없는 새 모듈 `src/remote_ci_monitor/fsops.py` 를 만들었다. POSIX 에서는 예전과 같은 호출을 그대로 한다. 서버 쪽 모듈 17 개의 날 `os.replace`·`os.rename`·`shutil.rmtree`·`Path.unlink`·`os.unlink` 는 모두 이 모듈을 거친다. 자리 수는 61 이 아니라 2라운드 뒤 약 8 + 85 다. 목록은 표 아래에 있다 | 시험이 구문 트리로 확인할 수 있는 길목을 하나로 둔다 |
| 명세에 없음 | 길목을 지키는 시험 | 없음 | `tests/test_m17_pr4_chokepoint.py` 가 서버 쪽 모듈 17 개를 구문 트리로 검사한다. 허용 목록은 처음에 비어 있었다. 합친 머리에는 `release_secrets` 의 `<path>.rmdir` 와 `become` 의 `<path>.rmdir` 두 항목이 있다. 둘 다 빈 폴더를 지우는 자리이고 이유를 달았다. 항목마다 이유가 있어야 하고 낡은 항목이 남으면 시험이 실패한다. 검사기는 `rmdir` 과 `from os import replace` 로 들여온 이름도 센다 (`2df5ae08`) | 3라운드가 검사기를 넓혔다. 검증 결과 파일의 「ALLOWLIST: empty」 문장은 합친 머리에서는 낡았다 |
| 명세에 없음 | 지킴 밖(클라이언트, 워커, 설치기 쪽) | 없음 | `client.py`, `cli.py`, `follow.py`, `install.py`, `leave_*.py`, `setup.py`, `apply.py`, `collect.py`, `worker*.py`, `remote_worker.py`, `ssh_offer.py`, `worker_binaries.py`, `worker_install.py`, `worker_keeper.py` 는 지킴 밖이다. 일부러 날 호출로 남긴 것은 `release_secrets._rmdir` 의 `Path.rmdir` 와 `become` 의 data.rmdir 이다 | 이쪽은 PR1 에서 PR3 까지가 `winfiles` 로 다뤘거나 범위 밖이다 |
| 명세에 없음 | Windows 에서 폴더에 부른 `fsops.unlink` | 「2초 동안 다시 시도한다」 | 폴더면 WinError 5 를 바로 내고 2초 동안 다시 시도하지 않는다 (`045a9c9c`). `fsops.unlink` 는 읽기 전용 처리를 약속하지 않는다. `rmtree` 는 `PermissionError('could not remove it')` 를 낸다 | 폴더를 다시 시도하면 옛 호출보다 느려지기만 했다 |
| 명세에 없음 | `tests/test_handover_retire.py` | 없음 | monkeypatch 대상 하나를 `handover_mod.shutil` 에서 `handover_mod.fsops.shutil` 로 바꿨다 (`a1b3cfd9`) | `handover` 가 이제 `shutil` 을 import 하지 않는다 |
| 명세에 없음 | 맡은 파일 목록(in-file) 밖의 파일 | 없음 | 2라운드가 `config_lock.py`, `device_ssh.py`, `materialize.py`, `pair_state.py`, `release_driver.py`, `release_secrets.py`, `remote_workers.py`, `shelf_copier.py`, `submissions.py`, `become.py`, `coordinators.py`, `handover.py`, `cli.py`(`cmd_token`), `pairing.py`(힌트)를 고쳤다. 그 앞에 `doctor.py`, `setup.py`, `tests/test_win_commands.py`, `tests/test_docs_windows_wsl.py`, `tests/test_windows_wsl_hints.py`, `tests/test_mdns_*.py` 도 고쳤다 | F1 이 서버 쪽 모듈 전부를 요구했다 |
| 명세와 다름 | WM16 e2e 는 `rcm workers` 가 아니라 `rcm machines` 를 쓴다(F3, 메인) | WM16: 워커 셋이 가까운 기기(Nearby) 탭과 `rcm workers` 에 보이고 WSL 워커도 들어간다 | `rcm workers` 는 없는 명령이다. CLI 는 얼려 두어서 새 명령을 넣지 않는다. e2e 는 Windows `rcm worker` 프로세스 셋(풀 pa, pb, pc)을 띄우고 `rcm machines --json` 을 확인한다. 원격 기기가 셋이라는 것, 기기마다 풀 하나만 맡아 그 풀의 프리셋만 받을 수 있다는 것, 호스트 OS 가 windows 라는 것을 본다. WSL 쪽과 가까운 기기 탭은 마지막 실기로 넘겼다 (`e39fd710`) | WM16 의 문구가 레포에 없는 명령을 적었다 |
| 명세에 없음 | Windows `setup --role coordinator` 는 아직 거부한다(F9, 메인) | §4.1: 「남은 것은 `init worker --service-file` 하나이고 PR7 이 지운다」 | `rcm setup --role coordinator` 와 `coordinator-worker` 는 설치기(PR9)가 나올 때까지 Windows 에서 한 줄을 찍고 2 로 끝난다. 명세의 목록에서도 `init worker --service-file` 만 남는다. M5y CHANGELOG 항목은 코디네이터가 macOS·Linux 에 남는다고 적었는데 서비스 설치 명령만 멈춘다고 고쳤다 (`9785a306`) | 서비스 설치는 설치기의 일이다 |
| 명세와 다름 | 「PATHEXT 나 해석기」(F10, 결정 764) | §4.1, F20: Windows 에서 릴리스 드라이버를 실행할 수 있게 한다(결정 764) | PATHEXT 쪽만 지었다. `release_driver` 는 아직 `/bin/sh` 로 드라이버를 띄우므로 Windows 에서는 릴리스 드라이버가 돌지 않는다. 뒤의 PR 몫이다. 종료 파일을 지우는 한 곳은 `fsops` 가 맡는다 | 끝내 PR4 에 맡기지 않았다. 잊지 않게 적는다 |
| 명세에 없음 | 독점 바인드를 못 하면 시작하지 않는다(메인) | §4.1: `SO_EXCLUSIVEADDRUSE` 로 바인드한다. 둘째 `rcm serve` 는 「port in use」로 끝난다 | `server_bind` 가 `winapi.exclusive_bind` 를 부른다. 옵션이 없으면 오류를 낸다. 서버는 보통 바인드로 물러서지 않고 「cannot start server」로 멈춘다. 다른 OS 에서 Windows 를 흉내 내는 시험은 `winapi.exclusive_bind` 를 막는다. 변이는 `win-http-bind-not-exclusive` 다 (`4a34cda6`, `c87b9890`, `b22d8030`) | 보통 바인드로 물러서면 둘째 서버가 포트를 같이 쓸 수 있다. 앞 커밋 `c87b9890` 은 소켓 모듈에 옵션이 없으면 바인드를 건너뛰었고 `4a34cda6` 이 그 길을 바꿨다 |
| 명세에 없음 | WSAEACCES 로 거부된 포트(F8) | §4.1: 「address in use」면 `/api/health` 에 묻는다. 답이 오면 바로 「port in use」다. 답이 없으면 0.5초 간격으로 15초 동안 다시 시도한다 | 바인드가 15초 동안 WSAEACCES 나 EACCES 로 계속 실패하고 아무도 답하지 않으면 오류는 `<system text> — port N may be in a range Windows has reserved (netsh int ipv4 show excludedportrange protocol=tcp) or held by another program` 이고 errno 는 EACCES 다. rcm 이 답하면 「Address already in use」 그대로다. 15초 기다림은 바뀌지 않았다 (`919979b9`) | WSAEACCES 는 바쁜 포트가 아니라 예약된 범위를 뜻한다 |
| 명세에 없음 | Windows 의 릴리스 비밀값(a) | §4.1 은 `release_secrets` 를 적지 않는다. 적은 것은 `tree_cache`, 설정 include, 릴리스 드라이버다 | Windows 에는 `os.fchmod` 가 없어서 비밀값을 저장하면 요청이 죽었다. 이제 Windows 는 임시 파일을 `winfiles.create_private` 로 만들어 첫 바이트부터 비공개로 둔다. 폴더와 하위 폴더는 `make_private_folder` 로 만든다. 이미 있는 폴더가 비공개가 아니면 503 「the secrets folder is not private」를 낸다. 서버 로그에는 폴더와 `winfiles.private_fix` 의 icacls 줄을 남긴다. 응답 문구에는 경로를 싣지 않는다. 변이는 `win-secret-write-calls-fchmod` 다 (`45df333c`, `f2f8bca6`) | 첫 검토에서 찾았다 |
| 명세에 없음 | 하드 링크를 못 쓸 때의 문구(b) | 없음 | Windows 에서는 `data_dir` 를 로컬 NTFS 디스크로 옮기라고 한다. POSIX 문구는 바이트까지 같다. 옛 문구는 Windows 에 없는 `umask 077; head -c 32 /dev/urandom` 을 권했다 (`d049b625`) | 첫 검토에서 찾았다 |
| 명세에 없음 | `rcm token` 이 없는 `data_dir` 를 비공개로 만든다(c) | 없음 | Windows 에서 `cmd_token` 은 Store 를 열기 전에 없는 `data_dir` 를 `server.make_data_dir`(비공개 ACL)로 만든다. POSIX 는 그대로다 (`edf85a34`) | 그러지 않으면 Store 의 `mkdir -p` 가 열린 폴더를 만들고 뒤의 `serve` 도 그 ACL 을 고치지 않았다 |
| 명세에 없음 | mDNS 작별 알림(F7) | §4.1: IPv4 인터페이스마다(`IP_MULTICAST_IF`) 알리고 찾는다 | 작별 알림(TTL 0)도 인터페이스마다 보낸다. 인터페이스마다 먼저 설정하고 그다음 보내는 순서를 시험으로 고정했다. 인터페이스별 보내기는 보내는 동안 내내 잠금을 건다. `stop()` 은 스레드를 먼저 끝낸 뒤에 작별 알림을 보낸다. 그러지 않으면 패킷이 다른 인터페이스로 나갈 수 있었다. 변이는 `win-mdns-sends-before-setting-the-interface` 다 (`72e7ce7f`, `925bd994`) | Wi-Fi 쪽 상대가 알림이 사라진 것을 늦게 알았다 |
| 명세에 없음 | 로그 경로를 고르는 함수는 `paths` 가 아니라 `setup.service_log_dir` 다(WM151) | 없음 | `paths` 에서 `setup` 으로 옮겼다 (`06f53626`) | `paths` 가 `core` 를 끌어오면 안 된다 |
| 명세에 없음 | WM11 e2e 는 자기 `server.toml` 을 쓴다 | `rcm init server` 템플릿 | 시험은 `rcm init server` 뒤에 자기 `server.toml` 을 쓴다. 템플릿의 포트는 8787 이다 | 시험을 격리한다 |
| 명세에 없음 | WM22 는 진짜 `os.symlink` 실패를 쓴다 | WM22: 심볼릭 링크가 든 스냅숏, 개발자 모드가 없는 Windows 메인 | 흉내 낸 `_extract_one_on_windows` 를 지웠다. `os.symlink` 가 `OSError(1, …, None, 1314)` 를 낸다. 로컬 레인이 심볼릭 링크가 든 tar 를 받으면 잡은 `failed` 로 끝나고 `summary_code` 는 `snapshot_rejected` 다. 로그에 `latest` 와 `symbolic link` 가 찍히고 `/api/health` 는 ok 로 남는다. 동작이 이미 있었으므로 빨간 단계는 없다. Windows 에서는 링크를 풀려고 하지 않는다. 심볼릭 링크가 든 스냅숏은 tar 전체를 쓰는 길로 돌아간다 (`3ee70e43`) | 흉내 내지 않은 시험이 더 강하다 |
| 명세에 없음 | 실기 스크립트(WM15, WM20) | 없음 | `scripts/acceptance/m17_pr4_live.sh` 는 XDG 넷, `HOME`, `USERPROFILE`, `LOCALAPPDATA` 를 모두 시험 폴더의 `home` 안으로 돌린다. 그래서 진짜 `%LOCALAPPDATA%\rcm` 을 건드리지 않는다. 토큰은 argv 가 아니라 환경 변수(`M17_JOB_TOKEN`)로 python 에 넘긴다. 시험 삼아 돌린 증거 폴더 둘을 레포 밖에 남겼다 (`7a57e5c5`) | 1라운드 F2, F11 |
| 명세에 없음 | 변이 목록 | §4.1: `win-server-command-not-refused` 를 `win-coordinator-command-refused-again` 으로 바꾼다 | 바꿨다. `win-found-server-role-not-refused` 와 `win-refused-check-asks-a-server` 도 지웠다. 기준 줄을 다시 맞춘 것은 `serve-store-before-bind`, `md-responder-skips-the-loopback-join`(둘째 시험으로 `test_wm20` 을 더함), `tar-upload-after-manifest`, `manifest-tmp-kept-on-refusal`, `pair-state-written-in-place`, `m13-refused-handover-leaves-the-run-file` 이다. 새 변이는 `win-pair-key-acl-unchecked`, `win-http-bind-not-exclusive`, `win-server-file-op-skips-fsops`, `win-secret-write-calls-fchmod`, `win-mdns-sends-before-setting-the-interface` 다 (`467a70e6`) | 명세는 하나만 적었다 |
| 명세에 없음 | Windows 에서 「대조 시험 초록」을 보일 수 없는 변이 | 없음 | 기준 줄을 다시 맞춘 변이 가운데 넷과 `serve-store-before-bind` 는 대조 시험이 POSIX 전용이다. 어느 넷인지는 재료에 없음. 이 변이들은 맥과 Linux 의 `rcm/ci` 가 확인한다 | 이 호스트의 한계다 |
| 명세에 없음 | CHANGELOG | 없음 | M17 항목 하나를 두었다. 뒤에 포트 거부 문구, 비밀값 폴더, `fsops` 의 범위를 더했다 (`e0fd0e99`, `36d9bc36`, `b1b32046`) | 재료에 없음 |

PR4 가 넘긴 것도 있다. `retired._Server` 의 독점 바인드는 PR8 몫이다. 진행 기록과 검증 결과 파일이 이 일을 가리키기만 해서 코드 쪽 기록은 재료에 없음. PLAN.md 와 README 는 아직 코디네이터가 macOS·Linux 전용이라고 적는다. 이 문구는 PR10 이 고친다.

시험 빚이 하나 남았다. `tests/test_m17_pr4_bind.py` 의 `test_wm10_two_real_servers_on_*` 가 진짜 `rcm serve` 프로세스를 살려 둔 채 끝나서 손으로 죽였다. `finally` 에서 죽이는 정리는 뒤 물결에서 한다.

F17 의 파일 바꾸기와 지우기 자리 목록은 검증 결과 파일에서 옮겼다. 1라운드는 `server.py` 8 곳(workspace `rmtree` 둘, artifacts `rmtree`, manifest `replace` 둘, `tmp.replace(final)`, `part.replace(final)`)을 바꿨다. 같은 라운드에 `store.py`(backup replace·unlink, prune unlink, staging rmtree·unlink, orphan rmtree), `janitor.py`(`remove_under_root` 의 unlink·rmtree, `_clear` unlink, `_remove_tree` unlink, blob unlink), `tree_cache.py`(`_clear`, 시작 때 unlink, materialize rmtree, `.part` unlink, replace, assemble rmtree, copy unlink)도 바꿨다. 1라운드 기록에는 store, janitor, tree_cache 의 개수가 없다. 2라운드는 모듈 14 개에서 날 호출 85 개를 바꿨다(F1 문구).

| 모듈 | 자리 | 줄과 무엇 |
|---|---|---|
| `server.py` | 2라운드 12 (1라운드 8 은 따로) | 3379 stamp unlink, 5827 manifest tmp unlink, 5969-5996 upload tmp·part unlink, 6357-6400 final·part unlink, 6579 manifest tmp unlink, 8235 part unlink |
| `handover.py` | 9 | 101 `os.replace`, 103·149 tmp unlink, 169 marker `os.replace`, 383 `os.replace(target, aside)`, 890·1008·1135 rmtree, 1652 in-file unlink |
| `coordinators.py` | 3 | 830 aside 로 replace, 852 unlink, 855 되돌리는 replace |
| `shelf_copier.py` | 5 | 294 rename, 298 rmtree, 320 replace, 324 rmtree, 465 rmtree |
| `release_secrets.py` | 2 | 335 replace, 368 unlink |
| `release_driver.py` | 1 | 273 exit 파일 unlink |
| `pair_state.py` | 2 | 576 replace, 579 tmp unlink |
| `submissions.py` | 2 | 144 replace, 147 tmp unlink |
| `remote_workers.py` | 5 | 1439·1445·1682·1686 part unlink, 1681 `part.replace` |
| `pairing.py` | 1 | 261 key unlink |
| `materialize.py` | 11 | workspace rmtree 8, 460 part replace, 462·465 part unlink |
| `device_ssh.py` | 5 | 274·288·295 unlink, 283·284 key replace |
| `config_lock.py` | 2 | 88·95 aside unlink |
| `become.py` | 25 | run 파일·잠금·staging unlink, 891-1206 data·before 를 옮기는 `os.replace`, staging 과 secrets 의 rmtree |

2라운드 열을 더하면 85 다. 지키는 모듈은 위의 14 개에 `store`, `janitor`, `tree_cache` 를 더한 17 개다. 명세는 「약 61」이라고 적었다. 합친 머리의 허용 목록에는 위 표에서 본 `rmdir` 두 항목이 있다.

### 13.6 PR5 (`feat/win-leave-and-cleanup`, 머리 `160075b4`)

통합 브랜치에는 `01ba4388` 로 합쳤다. 검증 결과 파일은 남아 있지 않다. 아래 행은 커밋 메시지와 진행 기록에서 옮겼다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세에 없음 | 이름을 옮기지 못했을 때의 결과 상태 | §4.3: 「남은 이름과 까닭은 `leave` 결과와 로그에 적고 `left` 표지를 남긴다」. 상태 낱말은 정하지 않았다 | 결과 상태는 `in_use` 다. 다음 워커 시작이나 다음 `rcm leave` 가 일을 마친다(결정 754, WM27) (`25f49bea`) | 명세가 비워 둔 상태 낱말을 정했다 |
| 명세에 없음 | 알리미를 leave 명령의 Job 밖에서 띄운다 | §4.3: 알리미는 `winproc.spawn` 으로 띄운다(F12). Ctrl-Break 멈춤 규칙이 있다 | 알리미는 콘솔 없이 새 프로세스 그룹에서 시작한다. 부모가 Job 안에 있으면 먼저 `CREATE_BREAKAWAY_FROM_JOB` 으로 띄워 본다. 허락되지 않으면 그 플래그 없이 띄운다. `_spawn` 은 프로세스를 돌려준다. `winproc.spawn` 의 Job 은 `KILL_ON_JOB_CLOSE` 라서 Job 에 남은 알리미는 `rcm leave` 와 함께 죽는다 (`25f49bea`, `65cf5691`) | 1라운드 F7 |
| 명세에 없음 | 알리미 로그를 지우기 공유로 연다(N/F1) | 없음 | `winapi.open_shared` 가 `leave-notifier.log` 를 연다. 그래서 알리미가 파일을 열어 둔 동안에도 정리가 그 파일을 옮길 수 있다. 로그는 남은 조각을 쓸어 지우는 단계(sweep)가 치운다. 진짜 Windows 에서 재현하니 옮기기가 막혔다 (`ae9717e0`, `65cf5691`) | 1라운드 MED F1 |
| 명세에 없음 | 이번 실행이 만든 조각은 소유자와 상관없이 쓸어 지운다 | §4.3, F10: `owned_by_me` 가 정한다. 「소유자를 읽지 못하면 닫힌 쪽 = 건너뜀」 | 이번 실행이 만든 폴더는 소유자를 보지 않고 쓸어 지운다. 승격된 셸에서는 Administrators 가 그 폴더의 소유자다. 링크는 따라가지 않는다 (`65cf5691`) | 1라운드 MED F2 |
| 명세에 없음 | 앞서 승격해 돌린 실행이 남긴 Administrators 소유 조각(N/R2-2) | 없음 | 관리자 그룹 계정이 다음에 돌리면 Administrators 소유로 남은 조각을 자기 것으로 보고 쓸어 지운다. 그룹을 정하지 못한 경우도 같다. 링크 확인이 언제나 먼저다. 관리자가 아닌 계정에는 「another account」가 아니라 「the Administrators group」이라고 알린다 (`c1c95dc5`, `f2d1a66b`) | 그러지 않으면 조각이 아무 말 없이 남아 영영 지워지지 않는다 |
| 명세에 없음 | 건너뛴 조각은 지우지 못한 것으로 센다 | §4.3: WM28 「지운 파일 0」 | 다른 소유자나 링크 때문에 건너뛴 조각은 보고하고 지우지 못한 폴더로 센다. 그래서 결과가 `done` 이 되지 않는다. 건너뛴 조각만 남으면 문구는 「run again」 대신 「clean them by hand」다. 조각 이름 아래에 심볼릭 링크나 폴더가 아닌 것이 있어도 보고한다. WM28 의 기대값을 이에 맞춰 고쳤다 (`65cf5691`, `c1c95dc5`, `ae9717e0`) | 닫힌 쪽으로 실패한다 |
| 명세와 다름 | 서버 `data\` 지킴(N2, 새 `why` 값 `data_dir_refused`) | §4.3: 「정리는 워커 데이터 폴더만 다루고 서버 `data\` 는 건드리지 않는다」. 규칙만 있고 거부 상태는 없다 | `leave_cleanup.data_problem` 을 공개 함수로 두었다. `rcm leave` 는 `self.data` 를 정하자마자 이 함수를 부른다. 표지 읽기, 알리미 로그, 설정 쓰기보다 앞이다. 워커 데이터 폴더가 코디네이터의 `data` 이거나 그 안에 있거나 링크면 `rcm leave` 는 아무것도 쓰지 않는다. 결과는 `failed`, `why` 는 `data_dir_refused` 이고 종료 코드는 1 이다. 설치기가 파일을 옮기는 중에도 거부한다. CHANGELOG 에 적었다 (`65cf5691`, `c1c95dc5`, `160075b4`) | 사용자가 데이터 폴더를 따로 정했을 때 명세의 규칙을 지키게 하는 코드가 없었다 |
| 명세에 없음 | 지킴이 견주는 것(N3) | 없음 | 견주는 곳은 기본 서버 자리, `RCM_SERVER_DATA_DIR`, 이 컴퓨터 `server.toml` 의 `data_dir` 셋이다. `--config` 와 `$RCM_CONFIG` 는 견주지 않는다. 이 한계는 문서에 적었다. `server.toml` 이 있는데 읽거나 해석하지 못하면 「could not read the server settings, so that data_dir was not compared」 한 줄을 찍고 leave 는 이어 간다. 파일이 없으면 조용하다. leave 와 정리가 같은 줄을 찍는다 (`c1c95dc5`, `1fd0b0dc`, `160075b4`, `ebdd8ff8`) | 일부러 고른 한계이고 operating.md 에 적었다 |
| 명세에 없음 | 관리자 계정 표시와 아직 없던 관리자 판정 | §4.4: PR6 이 `winapi.is_admin_member()` 를 더하고 PR5 의 leave 가 그 표시를 쓴다 | PR5 는 `is_admin_member` 가 생기기 전에 지었다. `leave_ssh_flag.admin_kind()` 는 그 함수를 `getattr` 로 읽는다. 함수가 없으면 결과는 UNKNOWN 이고 표시 파일 `%LOCALAPPDATA%\rcm\state\ssh-admin-wanted` 를 늘 쓴다. 판정에 실패하면 관리자로 센다는 규칙(F72)이다. PR6 을 합친 뒤에는 `winapi.py` 에 `is_admin_member` 가 있으므로 PR5 의 파일을 고치지 않아도 판정이 돈다 (`src/remote_ci_monitor/leave_ssh_flag.py:28-37`) | 합친 순서가 PR4, PR5, PR6 이었다 |
| 명세에 없음 | 표시 파일 자리는 `XDG_STATE_HOME` 을 따르지 않는다 | §4.4: `%LOCALAPPDATA%\rcm\state\ssh-admin-wanted` | `paths.state_dir(xdg=False, name=...)` 를 쓴다. 옛 배치에 있는 표시 파일도 찾는다. 설치기가 옮기는 중이면 leave 는 그렇다고 알리고 이어 간다. 관리자 표시는 모든 결과 종류에 실린다 (`65cf5691`, `leave_ssh_flag.py:20-23`) | 승격된 쪽은 새 상태 폴더만 읽는다 |
| 명세에 없음 | 표지와 설정 사본 | §4.3: NTFS 에서 표지와 설정을 `os.rename` 과 `os.link` 로 옆에 둔다 | 표지는 `winfiles.write_private` 로 쓴다(`fchmod` 없음, 폴더 fsync 없음). 링크는 `winfiles` 로 지우며 읽기 전용 속성을 푼다. 링크가 남으면 보고한다. 지우지 못한 설정 사본은 보고하고 `kept` 에 넣는다 (`25f49bea`, `65cf5691`) | 재료에 없음 |
| 명세에 없음 | 변이 | §7.1 | 새 변이는 `win-leave-deletes-in-place`, `win-leave-reparse-followed`, `win-leave-owner-unchecked`, `win-leave-own-piece-owner-checked`, `win-leave-admins-owner-ignored`, `win-leave-link-piece-forgotten`, `win-leave-skipped-only-still-says-run-again`, `win-leave-coordinator-default-only`, `win-leave-data-guard`, `win-leave-notifier-log-plain-open`, `win-leave-notifier-no-breakaway` 다. 기준 줄을 다시 맞춘 것은 `leave-take-not-compared-in-the-lock`, `leave-unmovable-name-skipped`, `leave-deletes-the-fixed-names`, `leave-config-unlinked-without-a-look`, `leave-leftovers-follow-links`, `leave-read-only-folders-kept`, `leave-undeletable-blocks-the-finish`, `leave-in-place-delete-unlocked`, `leave-leftovers-never-swept` 이다. 첫 번째 맞추기에서 여덟, 두 번째에서 넷을 맞췄다 (`53b3f946`, `8169f1b4`, `b9faf6e3`, `68d255aa`) | 재료에 없음 |
| 명세에 없음 | 시험 픽스처의 꼴 | 없음 | `pc` 픽스처는 `fake`(어느 OS 에서나 Windows 부분을 갈아 끼운다)와 `real`(진짜 Windows) 둘로 돈다. U1(정리하는 동안 알리미가 자기 로그를 열어 둔 경우)은 지킴 시험이라 고치기 전에 이미 `done` 이었다 (`16868b32`, `af23ccf7`) | 재료에 없음 |
| 명세에 없음 | 문서와 CHANGELOG | 없음 | operating.md 는 다섯 가지를 적는다. 다른 프로그램이 열어 둔 항목은 `keeps` 에 남는다. 정션과 다른 계정의 폴더는 건드리지 않는다. 관리자 계정은 `ssh-admin-wanted` 를 남긴다. 서버 `data` 이거나 링크인 데이터 폴더는 거부한다. 건너뛴 조각이 있으면 결과가 끝나지 않는다. CHANGELOG 에는 M17 줄을 더했다 (`907fa46c`, `01746e4f`, `160075b4`) | 재료에 없음 |

### 13.7 PR6 (`feat/win-ssh-both-sides`, 머리 `8e0e333b`)

통합 브랜치에는 `b4d8ae89` 로 합쳤다. 검증 결과 파일은 1라운드 고침 뒤의 것이고 머리 `cf31c52b` 를 가리킨다. `8e0e333b` 는 그 위에 변이 둘을 더했다. 「메인」이라고 적은 것은 메인 세션이 정했다. PR9 가 지킬 것은 13.9 에 따로 모았다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세와 다름 | 관리자 계정의 제안(메인, §4.4 의 「not_prepared」를 글자대로 따르지 않는다) | §4.4, WM103, WM114: 관리자 계정의 제안은 언제나 `not_prepared` 이고 `why: admin_keys_need_elevation` 이다 | `SshOffer.fetch_main_key()` 는 보통의 `prepared` 주고받기를 한다. 본문과 MAC 확인도 같다. 다만 키 파일 쓰기와 자체 시험은 건너뛴다. 상태는 지문과 함께 `admin_pending` 으로 적는다. 돌려주는 값은 `AdminKey(public_key, fingerprint, server, user, port, pair_id)` 이고 설치기가 이것을 승격 단계에 넘긴다. 관리자 계정의 주기 제안은 `installed.json` 의 `ssh.admin_key` 를 읽는다. 아래 행의 조건에 맞으면 제안을 보내지 않는다. 상태는 `admin_installed` 이고 표시 파일도 쓰지 않는다. 맞지 않으면 예전처럼 `admin_keys_need_elevation` 을 단 `not_prepared` 를 보내고 `ssh-admin-wanted` 표시를 쓴다. `sf.key_fingerprint()` 와 `SshOffer(server=…)` 를 더했다 (`ed0f94f4`) | 코디네이터는 `prepared` 제안마다 새 키 쌍을 만들고 `not_prepared` 를 받으면 기기의 키 파일을 버린다. 그래서 글자대로 따르면 설치기가 줄을 쓴 한 시간 뒤에 메인 컴퓨터의 개인 키가 지워진다(짓는 쪽이 적은 위험 1) |
| 명세와 다름 | 조용한 길의 조건과 하루 유예(`admin_pending`) | 없음. 결정 라운드의 문구는 「`installed.json` 이 마지막으로 받은 지문을 갖고 있고 만료되지 않은 동안 조용하다」였다 | 조용한 길(`admin_installed`, 제안 없음, 표시 없음)은 네 조건을 모두 만족할 때만 탄다. 상태 파일의 `pair_id` 가 이 짝이다. 상태가 지문을 가진 `admin_pending` 이나 `admin_installed` 다. `installed.json` 의 `ssh.admin_key` 에 그 지문과 이 `pair_id` 가 있다. 만료가 유효하다(13.9). `plan()` 이 어떤 로컬 사유(sshd_off, 배너 불일치 등)를 찾았어도 조용하다. 사유는 `state.why` 에 남고 doctor 가 보여 준다. 받아 온 뒤 하루 동안(`admin_pending` 이고 `at` 이 하루가 안 됐을 때)은 아무것도 보내지 않고 상태 파일도 다시 쓰지 않는다. 그래서 `at` 은 받아 온 시각을 그대로 갖는다. 유예가 지났을 때, 기록이 없거나 만료됐거나 다른 키나 짝의 것이거나 믿을 수 없을 때는 `not_prepared` 와 표시를 낸다. `not_prepared` 는 상태에서 `fingerprint` 를 빼고 `last_fingerprint` 로 남긴다. `last_fingerprint` 는 doctor 만 읽는다. 조용한 길은 `fingerprint` 만 읽으므로 메인 컴퓨터가 버린 키를 되살릴 수 없다 (`b9360be5`) | 검토 F1 에서 F5 |
| 명세와 다름 | `installed.json` 의 `ssh.admin_key` 약속 | §4.4: `installed.json` 은 지문, 넣은 시각, 만료를 적는다. 필드 이름은 PR7·PR9 에 맡겼다 | 파일 자리, 필드, 읽는 규칙을 정했다. 13.9 에 그대로 옮겼다 | F1: 다시 짝지은 메인 컴퓨터가 옛 짝의 줄 때문에 조용해지면 안 된다. F5: 읽을 수 없거나 말이 안 되는 만료가 워커를 영영 조용하게 두면 안 된다. F7: 필드 이름은 하나여야 한다 |
| 명세에 없음 | 한 번의 승격 안에서 PR9 가 따를 순서 | §4.4 RD10 의 순서: 기능 설치, `sshd` 한 번 시작, `rcm.conf` 쓰기, 재시작, `sshd -T` 확인. 키는 승격 전에 받아 온다(「워커 역할의 설치기는 … 승격 단계 앞에 한다」) | `fetch_main_key` 는 같은 사용자의 승격 단계 안에서도 돈다. 순서와 조건은 13.9 에 적었다. 승격된 프로세스는 호스트 키 파일을 직접 읽고 루프백 `ssh-keyscan` 결과와 견준다. 워커 상태의 파일과 폴더는 모두 사용자 SID 를 소유자로 만든다. ACL 은 사용자, SYSTEM, Administrators 에게 준다. `core/sshfiles.make_folder` 는 이제 없는 부모 폴더도 같은 방식으로 만든다. 실제 승격 실행은 여기서 시험할 수 없었다. 소유자를 흉내 낸 시험이 모든 생성 호출에 `O:<user sid>` 가 실리는지 본다. Windows 전용 시험은 `winfiles.owned_by_me` 를 보고 승격 실행의 부모 폴더를 `mkdir` 로 만들면 빨갛다 (`c67af315`) | F6: 승격된 프로세스가 `mkdir` 로 만든 부모 폴더는 Administrators 소유라서 승격하지 않은 워커가 뒤에 쓸 수 없다 |
| 명세에 없음 | Windows 의 호스트 키(ssh-keyscan 대체) | §4.4 는 말하지 않는다. `ssh_offer` 는 POSIX 처럼 호스트 키 폴더에서 키를 읽는다 | Windows 는 `%ProgramData%/ssh/ssh_host_*_key.pub` 를 읽는다. 읽을 수 없으면 루프백 `ssh-keyscan -T 5 -p <port> 127.0.0.1` 을 돌려 꼴이 맞는 키 줄을 셋까지 받는다. `.pub` 파일을 읽을 수 있어도 견주려고 스캔을 돌린다. 거부(`self_test_failed`, 로그에 남김)는 스캔에 파일에 없는 키가 보일 때만 한다. 스캔의 키가 더 적거나 스캔이 비면 받아들이고 파일의 키를 제안한다. sshd 가 일부 호스트 키만 올리는 경우가 있다. 둘 다 안 되면 `self_test_failed` 다. 키 파일 폴더의 ACL 도 본다 (`24709845`, `b9360be5`) | 이 PC 에서 쟀더니 승격하지 않은 계정은 `.pub` 파일에 접근이 거부됐다. 그대로 두면 표준 Windows 워커가 모두 `self_test_failed` 로 답한다(F9, F13) |
| 명세에 없음 | Windows 사용자 이름을 소문자로 바꾼다 | 없음 | 제안 전에 Windows 사용자 이름을 소문자로 바꾼다. 그래도 `sf.USER_RE` 에 맞지 않는 이름(공백, 도메인 꼴)은 `self_test_failed` 다 | 코디네이터는 `[a-z_][a-z0-9._-]{0,31}` 만 받는다. 이 PC 의 계정은 `FM_` 이다. Windows 이름은 대소문자를 가리지 않는다 |
| 명세에 없음 | `AdminKey.server` 에서 사용자 정보를 지운다(N1) | 없음 | `fetch_main_key` 는 `AdminKey.server` 를 돌려주기 전에 `redact_userinfo` 로 주소에서 `user:pass@` 를 지운다. 부르는 곳 두 군데가 모두 이 길을 거친다 (`3ad02e6b`) | userinfo 가 든 주소가 승격된 쪽의 화면이나 로그에 나갈 수 있었다 |
| 명세에 없음 | 메인 컴퓨터 주소가 없으면 `fetch_main_key` 가 거부한다(F8) | 없음 | `SshOffer.server` 가 비면 아무것도 보내기 전에 `None` 을 돌려주고 로그를 남긴다. `remote_worker.ssh_start` 는 `str(self.client.server)` 를 넘긴다. `worker_helper._ssh` 는 `str(start.get('server') or cfg.server)` 를 넘긴다. 둘 다 맡은 파일 목록 밖에 한 줄씩 더했다 (`d85ef043`) | 설치기에 보이는 주소가 비어 있었다 |
| 명세에 없음 | `admin_installed` 의 doctor 문구(N2) | §4.4, WM168: doctor 가 만료를 읽는다 | 행은 `ok` 가 아니라 `info` 로 시작하고 「per the installer's record」라고 적는다. 워커가 확인한 것이 아니라 설치기의 기록이기 때문이다. operating.md 는 기록이 맞는 동안 워커는 메인 컴퓨터가 키를 버렸는지 알 수 없다고 한 문장으로 적는다. doctor 는 `admin_pending`(「waiting … run the Windows installer again」)과 `admin_installed` 를 따로 적는다. 만료 문구는 지문이 같을 때만 보인다 (`0acfde8d`, `b9360be5`) | 하지 않은 확인을 한 것처럼 적으면 안 된다 |
| 명세에 없음 | doctor 가 읽는 `installed.json`(WM168, WM157) | 필드 이름은 PR7·PR9 에 맡겼다 | `doctor.read_installed()` 는 `%ProgramData%/rcm/installed.json` 을 읽고 `ssh.admin_key.expires_at` 만 쓴다. 다른 것은 무시한다. PR9 는 이 이름으로 써야 하고 그러지 않으려면 `doctor._admin_key_expiry` 를 고쳐야 한다 | 가정한 스키마였는데 위의 약속 행이 고정했다 |
| 명세에 없음 | `rcm setup --apply-ssh-key` | §4.4 RE2: PR9 가 이 명령을 짓는다 | 웹 페이지 문구(영어와 한국어 `devices.ssh.admin_keys_need_elevation`), doctor, 문서가 이 명령을 적는다(「run the Windows installer again, or run `rcm setup --apply-ssh-key` as administrator」). 명령은 `src` 에 없다. PR9 는 정확히 이 명령을 더하거나 이 문구를 모두 고쳐야 한다 (`src/remote_ci_monitor/doctor.py:297`, `web/i18n.js`) | 명령보다 문구를 먼저 썼다 |
| 명세에 없음 | `ssh-admin-wanted` 자리 | §4.4: `%LOCALAPPDATA%\rcm\state\ssh-admin-wanted`, 빈 파일 | `paths.state_dir() / "ssh-admin-wanted"` 를 `sf.atomic_write` 로 비워서 쓴다. `ssh_offer.ADMIN_WANTED` 가 PR5 와 PR9 를 위해 이 이름을 담는다 | `state_dir` 는 이미 옛 배치와 새 배치, 옮김 표지를 안다 |
| 명세에 없음 | `sshd_setup` | F30: `sshd_setup` 은 POSIX 전용이고 PR6 이 이 파일을 맡는다 | 한 줄만 바꿨다. `reason()` 이 `win32` 에서도 `sshd_off` 를 돌려준다(빈 계획, 같은 낱말). Windows 계획은 없다. sshd 설치는 PR9 몫이다 | 설치 출력의 낱말을 하나로 맞춘다 |
| 명세에 없음 | Windows 에서는 `sshd -G` 를 돌리지 않는다 | 없음 | 포트는 22 나 `ssh_port` 다. 표준 계정이면 키 파일은 언제나 사용자의 파일이다(짓는 쪽이 적은 위험 4) | 재료에 없음 |
| 명세에 없음 | `core/sshfiles.py` 가 `winapi` 를 import 한다 | 없음 | `core/jobenv.py` 와 같은 방식이다 | 재료에 없음 |
| 명세에 없음 | 상태와 키 파일을 `winfiles.write_private` 로 쓴다 | §4.4: `write_private` 와 `make_private_folder` | Windows 의 `state.json` 과 키 파일은 `winfiles.write_private` 로 쓴다. `.ssh` 폴더는 없을 때만 `make_private_folder` 로 만든다 (`2e51e003`) | 재료에 없음 |
| 명세에 없음 | 웹 사유 문구 둘과 옛 낱말 | §4.4 F62: 새 낱말 `admin_keys_need_elevation` 과 `keys_file_shared` 를 쓰고 `windows` 는 보내지 않는다. 메인은 `windows` 를 계속 받아 `sshd_off` 로 보여 준다 | 명세대로다. `web/app.js` 의 대응표와 영어·한국어 문구를 더했다. `not_supported` 는 이제 WSL 전용 문구다. 문서 낱말 시험을 더했다 (`16168983`, `1c284abf`) | 명세와 맞는다. 기록으로 남긴다 |
| 명세에 없음 | 기존 시험을 바꿨다(F9) | 없음 | `tests/test_m17_pr6_ssh.py` 의 `test_wm91_a_readable_host_key_folder_needs_no_keyscan_and_none_at_all_is_not_prepared` 를 `…_is_what_is_sent_…` 로 이름을 바꿨다. 이제 견주려고 스캔을 돌리므로 「ssh-keyscan 을 돌리지 않았다」는 단언을 뺐다 | F9 가 견주기를 요구한다 |
| 명세에 없음 | 시험은 System32 의 `ssh.exe` 를 지정해 쓴다 | 없음 | Windows OpenSSH 의 `ssh.exe` 는 포함할 파일의 ACL 이 비공개일 때만 `Include "C:/…/ssh/config"` 를 읽는다. OWNER RIGHTS 가 있으면 거부한다. Git Bash 에서 PATH 맨 앞에 오는 Git 의 `/usr/bin/ssh` 는 그 Include 꼴을 읽지 않는다. 그래서 WM33 시험은 `C:/Windows/System32/OpenSSH/ssh.exe` 를 돌린다 | 이 PC 에서 쟀다 |
| 명세에 없음 | `is_admin_member` | §4.4 F72 | `winapi.py` 에 지었다. 이 토큰의 연결 토큰이나 그룹 목록에 `S-1-5-32-544` 가 있으면 거부 전용이어도 참이다. 판정에 실패해도 참이다(WM152). 이 PC 의 계정은 참이고 `whoami /groups` 와 맞춰 봤다 (`5f3bcba8`) | 명세와 맞는다 |
| 명세에 없음 | 변이 | §7.1 | 먼저 `win-ssh-key-line-wrong-file` 과 `win-admin-check-uses-elevation` 을 넣었다. 다음에 넷을 넣었다. 언제나 설치된 것으로 보기, `pair_id` 를 보지 않기, 만료 상한을 보지 않기, 키를 받아 오면서 줄을 쓰기다. `ssh-admin-record-pair-id` 가 이 넷 가운데 있다. 마지막으로 `_admin_pending_fresh` 를 언제나 거짓으로 두기와 호스트 키 견주기를 언제나 통과시키기를 넣었다 (`f3f1c017`, `22755337`, `8e0e333b`, `3ad02e6b`) | N6, F12 |

§4.4 의 「제안은 `not_prepared`, `why: admin_keys_need_elevation` 이 된다」는 이제 유효한 설치기 기록이 없을 때만 맞다. 실기 확인은 하나도 하지 않았다. WM32 와 WM91·WM157 의 실기 부분은 PR9 와 마지막 실기가 맡는다.

### 13.8 R2 (`feat/rcmw-windows-jobs-and-handoff`, 머리 `7418ee4c`)

통합 브랜치에는 `bc85fe00` 로 합쳤다. 바탕은 `7f380117` 이고 커밋은 13 개다. 아래 행은 2차 검증 뒤의 검증 결과 파일(`verify-r2r2/P2-1-out-final.json`)에서 옮겼다. 그 파일은 모든 행을 「명세와 다름」으로 적었다. 여기서는 명세가 정하지 않은 행을 앞 절들처럼 「명세에 없음」으로 적었다. 「메인」이라고 적은 것은 메인 세션이 정했다. 앞단(front)은 `rcm worker` 가 rcmw 를 띄우고 잠금을 잡는 Python 쪽 과정이다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세와 다름 | Windows 세션 잠금을 누가 잡나(F12 문구 고침) | 앞단이 rcmw 세션 잠금을 잡는다 | 앞단은 `data_dir` 마다 정해지는 폴더 잠금 `<data>/worker-sessions/<sha256 of realpath(data_dir)[:32]>/lock` 을 잡는다. 상태는 `<folder>/rcmw.json` 에 {pid, start} 로 둔다. rcmw 는 POSIX 와 똑같이 세션마다 자기 폴더 `worker-sessions/<session>/` 를 만들고 잠근다. `session_lock_by_front` 가 참이면 앞단의 폴더 잠금만 잡지 않는다. 두 폴더는 부딪히지 않는다. 앞단 폴더에는 owner 파일이 없다. owner 파일이 없는 폴더는 다른 워커가 넘겨받을 세션을 찾을 때 건너뛰므로 앞단 폴더는 넘겨지지 않는다 | rcmw 세션 id 는 rcmw 안에서 정해지는데 앞단은 그보다 먼저 잠금이 필요하다. 폴더가 고정돼 있으면 재시작 앞뒤의 rcmw 와 정리가 같은 잠금을 본다. 앞의 문구는 rcmw 가 세션 잠금을 전혀 잡지 않는다고 적었는데 틀렸다 |
| 명세에 없음 | 종료 코드 | 명세 본문은 restart, leaving, left 의 코드를 정하지 않았다 | 70 은 restart, 71 은 leaving, 72 는 left 다. `tests/vectors/worker/handoff_keys.json` 의 `windows_exit_codes` 에 고정하고 두 쪽이 함께 쓴다 | 벡터 하나로 Python 과 Rust 를 같게 둔다. 다른 코드(69, 73 포함)는 모두 잠금을 잡은 채 그대로 넘긴다 |
| 명세와 다름 | 앞단 아래의 left 코드 | left 는 정리다 | rcmw 는 표지를 쓰고 정리 도우미를 돌리지 않은 채 72 를 돌려준다. 앞단이 잠금을 풀고 설치된 rcm 을 다시 실행하면 그 rcm 이 정리한다 | 잠긴 앞단 폴더는 옮길 수 없다 |
| 명세와 다름 | Windows 의 rcm check | `CHECK_TARGETS` 가 `SERVED_TARGETS` 를 따른다 | `CHECK_TARGETS` 는 POSIX 대상을 그대로 둔다. 그래서 POSIX 의 `rcm check --config` 출력이 R3 까지 바이트 단위로 같다 | R2 는 POSIX 동작을 바꾸면 안 된다 |
| 명세와 다름 | 재시작 때 잠금이 풀리는 틈(F5, 메인) | 앞단이 재시작 내내 잠금을 잡고 있다 | 다시 실행(re-exec)하면 잠금을 잡은 프로세스가 끝나므로 잠금이 잠깐 풀린다. 메인 세션은 1차 검증 F5 에서 이 틈을 앞단 폴더의 `restarting` 표식으로 막기로 정했다. 옛 앞단은 재시작 코드(70)일 때만 잠금을 풀기 전에 `<front folder>/restarting` 에 {pid, at, exec} 표식을 쓰고 폴더를 남긴다. `at` 은 벽시계 시각이다. 다시 실행된 앞단은 환경의 재시작 stamp 변수(`restart.stamp_env`)로 자기를 알아보고 잠금을 잡은 뒤 표식을 지운다. `rcm leave` 의 정리(`leave_cleanup._check_workers`)는 60초가 안 된 표식을 살아 있는 워커로 보고 「a worker is still running on this computer; it removes its settings when its jobs end」로 멈춘다. 정리는 잠금을 먼저 잡고 잡은 뒤에 표식을 본다(2차 검증 N1). 앞단은 잠금을 풀기 전에 표식을 쓰므로 두 단계 사이에 넘김이 일어나도 놓치지 않는다. stamp 변수가 없는 둘째 `rcm worker` 앞단은 새 표식을 잠금처럼 기다린다(`FRONT_LOCK_SECONDS`). 그때까지 표식이 남아 있으면 1 로 끝난다. 60초 이상 됐거나 60초 넘게 미래인 표식은 무시하고 지운다. leaving(71)과 left(72)는 표식을 남기지 않는다. 남기면 다시 실행이 시작하는 정리가 자기 자신을 거부한다. 새 앞단은 옛 rcmw pid 를 여전히 10초까지 기다린다(WM124). 표식 쓰기에 실패하면 「cannot write the restart mark」를 로그에 남기고 재시작은 이어 간다(2차 검증 N4) | WM96: 정리나 둘째 워커가 데이터를 비었다고 보는 틈이 없어야 한다. 두 앞단은 다른 프로세스라서 표식은 벽시계를 쓴다. 그 틈 안에서 시계를 60초 넘게 되돌리면 새 표식이 미래 것으로 보여 정리와 둘째 앞단이 모두 무시한다. 드물지만 틈이 다시 열리는 경우다 |
| 명세와 다름 | 표식의 pid 가 사라진 경우(2차 검증 N3, 요청과 다르게 고침) | N3 의 요청: pid 가 사라지면 표식을 죽은 것으로 본다 | pid 가 사라졌을 때(`winproc.look_up` 이 GONE) 죽은 것으로 보고 지우는 표식은 `exec: true` 가 없는 것뿐이다. 앞단은 `execve` 바로 앞에 표식을 `exec: true` 로 다시 쓴다. 다시 실행에 실패하면 표식을 지운다. Windows 밖에서는 `look_up` 을 넘기지 않으면 `restart_in_progress` 가 pid 를 보지 않는다. 개발 에이전트가 이렇게 바꿨고 메인 세션이 받아들였다 | Windows 의 `os.execve` 는 새 프로세스를 띄우고 옛 프로세스를 끝낸다. 이 PC 에서 쟀을 때 pid 가 24248 에서 21536 으로 바뀌었다. 그래서 성공한 재시작마다 표식의 pid 가 사라지고 pid 만 보면 F5 가 막은 틈이 다시 열린다. pid 확인이 쓰이는 곳은 표식을 쓴 뒤 exec 표시를 쓰기 전에 앞단이 죽은 아주 짧은 경우뿐이다. 그래서 N3 의 실제 보호는 다시 실행에 실패했을 때 표식을 지우는 일이다 |
| 명세와 다름 | 핸드오프 문서를 넘기는 방법(F7) | 상속한 핸들 | 앞단 폴더(`data_dir` 안, 비공개)에 `winfiles.write_private` 로 비공개 파일 `handoff-<random>.json` 을 쓰고 `O_TEMPORARY` 로 연다. 상속되는 핸들은 이것 하나뿐이다(STARTUPINFO handle_list). rcmw 가 읽고 닫는다. 부모도 자기 사본을 닫으면 마지막 핸들과 함께 파일이 사라진다. 새로 쓰기 전에 폴더에 남은 `handoff-*` 와 `.handoff-*`(`write_private` 의 임시 이름)를 쓸어 지운다(2차 검증 N2). `%TEMP%` 에는 아무것도 쓰지 않는다. 진짜 자식 프로세스가 상속한 핸들로 문서를 읽고 아무것도 남기지 않는 것을 확인했다 | 문서에 워커 토큰이 들어 있다. `data_dir` 는 비공개지만 `%TEMP%` 는 비공개라고 할 수 없다. WM79 는 여전히 argv 에 핸들 번호만 실리는지 고정한다 |
| 명세와 다름 | Windows 실행의 Job 수명 | POSIX 와 같다 | 러너의 Job 은 `run_job` 이 돌아올 때 닫힌다. 그래서 잡이 뒤에 남긴 프로세스는 잡이 끝날 때 함께 끝난다. POSIX 는 그런 프로세스를 남겨 둔다. Windows 에서는 supervisor 로 감싸지 않는다. Job 이 그 일을 한다. Windows 의 `rcmw supervise` 는 쓰지 않는다고 알리고 125 로 끝난다 | `KILL_ON_JOB_CLOSE` 가 정리를 보장한다(F39). `wm75_a_job_that_leaves_a_process_behind_is_ended_with_its_job` 이 이 동작을 고정한다 |
| 명세와 다름 | Windows 의 tar 풀기와 커밋 이름(F2, F3) | Python winrules 를 옮긴다 | 예약 이름, 못 쓰는 글자, 끝의 점과 공백, 대소문자 충돌을 거부한다. 심볼릭 링크는 맨 나중에 만들고 링크 권한이 없어 실패하면 멤버 이름과 사유를 알린다. 충돌 키는 글자마다 lower, upper, lower 로 접어서 Python `str.casefold` 가 접는 것을 따른다. dotless ı(U+0131)는 Python 이 접지 않으므로 rcmw 도 접지 않는다. 검토는 I 와 dotless ı 가 충돌한다고 적었으나 Python 에서는 충돌하지 않는다. NFC 와 체로키 소문자는 따르지 않는다. Python 의 too_long 검사는 뺐다(std 가 verbatim 경로를 쓴다). git_ref 체크아웃 전에는 커밋의 ls-tree 에 같은 이름 규칙을 돌린다(`check_windows_commit`, `_check_windows_commit` 의 이식). 체크아웃 뒤에는 `ls-files --deleted` 를 본다. 거부하면 `snapshot_rejected`, kind `unreadable`, 멤버 이름을 내고 작업 공간을 비운다. 미뤄 둔 심볼릭 링크는 만들 때 놓이는 자리에서 다시 확인한다. 실제 부모 폴더와 실제 대상이 작업 공간 안에 없으면 `link_outside` 다. rw16 tar 필터 벡터는 unix 전용으로 남는다. Windows 충돌 규칙이 그 벡터의 `a` 와 `a/evil` 을 일부러 거부하기 때문이다 | 의존성 없는 crate 에는 std 밖의 유니코드 표를 넣지 않는다. dotless ı 를 접지 않는 것은 Python 의 casefold 와 같게 하려는 것이다. git 은 그런 두 이름을 한 파일로 접고도 0 으로 끝나므로 체크아웃 전에 본다 |
| 명세에 없음 | Windows 의 캐시 경로 | 정하지 않았다 | `tree_cache` 의 심볼릭 링크는 `symlink_file` 을 쓴다. 권한이 없으면(1314) Python 의 `OSError` 처럼 tar 길로 물러난다. blob mtime 을 건드릴 때는 `FILE_WRITE_ATTRIBUTES` 로 연다(`os::open_nofollow_touch`). 이것으로 R1 의 숨은 결함을 고쳤다. R1 은 blob mtime 을 읽기 전용 핸들로 건드려서 Windows 의 캐시 경로가 늘 EIO 를 내고 tar 로 물러났다 | `sh56_windows_a_link_is_made_when_the_account_may_and_else_the_cache_path_gives_way` 가 찾았다 |
| 명세와 다름 | Windows 잡 환경(F6) | `windows_job_env` 와 같다 | Windows 의 `build_env` 는 `jobenv.windows_job_env` 의 이식이다. 기본 이름 19 개(SYSTEMROOT, TEMP, USERPROFILE 등)를 워커 환경에서 대소문자를 가리지 않고 찾는다. 다음에 env_passthrough(HOME 이 없으면 USERPROFILE), 이름마다 표기 하나로 맞춘 프리셋 env, `RCM_*` 와 `RCM_INPUT_*` 를 차례로 더한다. 마지막으로 소문자 쌍둥이를 지운다. 그래서 프리셋의 `rcm_job_id` 가 `RCM_JOB_ID` 를 이길 수 없다. 벡터 `tests/vectors/worker/windows_job_env.json` 을 Python 과 Rust 가 함께 읽는다. 유효한 유니코드가 아닌 값은 Windows 에서 손실을 감수하고 넘긴다 | rcmw 잡과 Python 워커 잡이 같은 환경을 받는다(결정 457) |
| 명세와 다름 | `cfg(unix)` 시험 풀기 | 자리 채움에 기대던 시험을 푼다 | unix 로 막힌 시험 170 개를 모두 Windows 에서 돌려 봤다. 4 개는 통과해서 풀어 두었다. 166 개는 sh, 신호, 모드, POSIX 자식이 필요해서 다시 막았다. 막힌 시험 수는 170 에서 167 이 됐다 | 이 시험들을 막은 이유는 자리 채움이 아니었다 |
| 명세와 다름 | e2e(win) 행(메인) | 실제 Windows rcmw 와 서버로 e2e 를 한다 | WM74·75·76·77·79·80·96 은 단위 시험까지만 했다. cargo 의 wmNN 시험을 감싼 Python 시험(`tests/test_rust_worker_m5u.py`), 앞단 순서 시험(WM96, WM123, WM77), 진짜 Windows Job 시험(WM76)이 그것이다. 실제 `rcmw.exe` 를 서버에 붙이는 확인은 마지막 실기가 맡는다 | `scenario_trace` 는 pytest 만 읽는다. 실기 부분은 메인 세션 몫이다 |
| 명세에 없음 | 옛 rcmw 를 기다릴 때의 접근 거부(F10) | 정하지 않았다 | `winproc.look_up` 은 ERROR_ACCESS_DENIED 를 시작 시각을 모르는 ALIVE 로 알린다. `_wait_old_rcmw` 는 시작 시각을 모르는 살아 있는 프로세스와 기록된 시작 시각이 없는 프로세스를 모두 같은 프로세스로 본다. 앞단은 10초 기다린 뒤 둘째 rcmw 를 띄우지 않고 1 로 끝난다. 앞단이 이어 가는 것은 양쪽 시작 시각을 다 알고 서로 다를 때나 pid 가 사라졌을 때뿐이다 | rcmw 둘이 함께 사는 것이 시작을 거부하는 것보다 나쁘다. 거부 문구는 pid 와 초를 적는다 |
| 명세에 없음 | `data_dir` 하나에 앞단 하나(F8) | 정하지 않았다 | 앞단 폴더 이름은 `data_dir` 의 실제 경로에서 나온다. 그래서 같은 폴더를 가리키는 링크나 정션은 같은 잠금을 가리킨다. 이미 있는 앞단 폴더는 재분석 지점이 아닌 진짜 폴더여야 하고 지금 계정이 소유해야 한다. 아니면 앞단이 시작하지 않는다. `docs/configuration.md` 는 `data_dir` 하나에 `rcm worker` 하나라고 적는다 | 잠금 폴더가 다른 앞단 둘이 한 `data_dir` 에 붙으면 같은 데이터에서 워커 둘이 돈다 |
| 명세와 다름 | 1차 검증 F9 | 1차 검증 F9 | 코드를 바꾸지 않고 받아들였다 | 그 라운드의 입력 파일에는 「accepted, record it in workplan_diff」라는 판정만 있었다. F9 의 내용은 재료에 없음 |

1차 검증은 HIGH 1 이었다. Ctrl-Break 가드(F1)다. 이제 `ask_tree_to_stop` 은 순수 규칙 `os::ask_to_stop_with` 를 거친다. 트리가 우리 것이고 리더가 살아 있으며 그 pid 가 `GetConsoleProcessList` 에 있어야 참이다. 오류가 나면 거짓이다(`winproc.Tree.ask_to_stop` 과 같다). 고치기 전에 진짜 API 로 재 보니 가드 없는 호출이 우리 콘솔 목록에 없는 리더에도 참을 돌려줬다. 변이는 `rcmw-win-ctrl-break-unguarded` 와 2차에서 더한 `rcmw-win-ctrl-break-ignores-console-list` 다. 표에 없는 1차 고침은 둘이다. F4 는 `git.rs` 와 `probe.rs` 의 프로세스 띄우기를 `SPAWN_LOCK` 으로 줄 세웠다. `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` 는 더하지 않았다. 검토가 둘 중 하나를 허락했고 잠금이 더 싸다. F11 은 `os::open_nofollow_held` 가 `FILE_SHARE_READ | FILE_SHARE_WRITE` 로만 열게 했다. `collect.rs` 의 `open_anchored` 가 내려가며 열어 두는 폴더에 이 함수를 쓴다.

2차 검증은 HIGH 0 이었다. N1 에서 N3 은 표에 적었다. N4 는 표식 쓰기 실패 문구와 wm96 시험들을 더했다. N5 는 부모가 자기 사본을 닫은 뒤에도 진짜 자식이 문서를 읽는지 보는 지킴 시험이다. 이미 되던 동작이라 처음부터 초록이었다.

시험 결과는 다음과 같다. Windows `cargo test --locked -p rcmw --lib` 는 393 통과, 0 실패, 2 무시다(바탕 333). Linux(WSL 사본)는 534 통과, 0 실패, 5 무시다. 새 변이와 다시 맞춘 변이는 Windows 와 Linux 에서 모두 대조 초록, 변이 빨강이었다. `rcmw-win-restart-gap-ignored` 는 `fcntl` 이 필요해서 Linux 에서만 돈다. 바탕에서도 실패하던 시험은 그대로 실패한다. `test_jobenv.py` 의 rw23·rw32 시험 15 개와 서버 시험 10 개(역슬래시가 든 TOML 경로), POSIX 시험 수를 세는 Rust 감싸기 시험(handoff rw, tar rw16, tree rw, worker rw4), 이 Windows 호스트의 `test_examples.py` 감싸기 시험이 그렇다. 정리할 것으로 `stash@{0}` 이 남았다. 내용은 앞 라운드에서 되살렸고 메인 세션이 지울 수 있다.

### 13.9 PR9 가 지킬 약속

PR4 에서 PR6 까지는 이미 합쳤고 아래 여섯은 그 코드와 문구가 PR9 에 기대는 것이다. 여섯째는 PR1 의 WM2 기록(13.2)에서 왔다.

**`installed.json` 의 `ssh.admin_key` 형식.** 파일은 `%ProgramData%\rcm\installed.json` 이고 꼴은 다음과 같다.

```
{"v": 1, "ssh": {"admin_key": {"fingerprint": "SHA256:<base64 without padding, as ssh-keygen -l prints; equals AdminKey.fingerprint>", "pair_id": "<AdminKey.pair_id, 32 hex>", "inserted_at": "<ISO-8601 UTC with Z>", "expires_at": "<ISO-8601 UTC with Z>"}}}
```

`ssh_offer` 는 `fingerprint`, `pair_id`, `expires_at` 을 읽는다. `inserted_at` 은 사람과 PR9 가 보는 값이다. `expires_at` 은 시간대가 붙은 문자열이어야 한다. 시간대가 없거나 문자열이 아니면 설치되지 않은 것으로 본다. 값은 미래여야 하고 지금부터 31일 안이어야 한다. 31일은 결정 785 의 30일 줄에 하루를 더했다. 파일과 `%ProgramData%\rcm` 은 링크가 아니어야 하고 `winfiles.replace_problem` 을 통과해야 한다. 곧 소유자, SYSTEM, Administrators 만 바꿀 수 있어야 한다. 그렇지 않으면 `ssh_offer` 는 「installed.json is not trusted (...)」를 로그에 남기고 설치되지 않은 것으로 본다. doctor 의 `doctor.read_installed()` 는 `ssh.admin_key.expires_at` 만 쓴다. PR9 가 다른 이름으로 쓰려면 `doctor._admin_key_expiry` 를 함께 고쳐야 한다.

**한 번의 승격 안에서의 순서.** sshd 를 설치하고 시작한다. 그다음 `fetch_main_key` 를 부른다. 마지막으로 키 줄과 `installed.json` 을 쓴다. 이 셋을 UAC 창 한 번으로 한다. 승격된 프로세스는 같은 사용자(같은 SID)여야 한다. 다른 관리자 계정이면 소유하는 폴더가 달라진다. `fetch_main_key` 는 워커 상태의 파일과 폴더를 사용자 SID 소유로 만든다. 실제 승격 실행으로는 아직 시험하지 않았다.

**`fetch_main_key` 는 sshd 를 먼저 요구한다.** 포트에서 sshd 가 배너로 답해야 하므로 sshd 를 시작한 뒤에 부른다. sshd 가 없으면 `None` 을 돌려주고 「cannot ask the main computer for a key yet (sshd_off)」를 로그에 남긴다. `SshOffer.server` 가 비어 있어도 아무것도 보내기 전에 `None` 을 돌려준다. Windows 에서 sshd 를 설치하는 계획은 `sshd_setup` 에 없고 PR9 가 맡는다.

**`rcm setup --apply-ssh-key` 이름.** 웹 페이지 문구(영어와 한국어 `devices.ssh.admin_keys_need_elevation`), doctor(`src/remote_ci_monitor/doctor.py:297`), 문서가 이미 이 명령을 적는다. 명령은 `src` 에 없다. PR9 는 정확히 이 이름으로 명령을 더하거나 이 문구를 모두 고쳐야 한다.

**`state.json` 잠금.** 설치기와 워커가 모두 `ssh/state.json` 을 쓰는데 두 프로세스 사이에 잠금이 없다. PR9 는 잠금을 잡거나 워커를 거쳐 써야 한다.

**`rcm-native-worker.ps1` 의 판.** 이 스크립트의 `$Version = '0.15.1'` 때문에 `test_nw134` 가 실패한다. F26 대로 PR9 가 고친다.

다른 절에서 PR9 로 넘긴 것도 있다.

- `.moving.json` 의 `tasks` 꼴은 `{label: bool}` 이다(13.4).
- `remote_worker.py:2341` 와 `become.py:548` 는 부를 때마다 자리를 고른다. 레인 스레드에서 오르는 `Moving` 과 어떻게 맞출지가 PR9 에 넘어갔다(13.4).
- `rcm.exe.new`·`rcm.exe.old`, `data.before-<hid>`·`data.failed-<hid>` 는 여섯 폴더 밖에 있다. 자리는 PR9 가 정한다(13.4).
- Windows 에서 `rcm setup --role coordinator` 와 `coordinator-worker` 는 설치기가 나올 때까지 거부한다(13.5).
- `ssh_offer.ADMIN_WANTED` 가 표시 파일 이름을 PR5 와 PR9 에 준다(13.7).
- WM32 와 WM91·WM157 의 실기 부분은 PR9 와 마지막 실기가 맡는다(13.7).

### 13.10 이 PC 에서만 실패하는 1.1.0 전부터의 시험

M17 를 짓는 동안 기록한 실패 가운데 1.1.0 작업 전부터 있었거나 이 PC 의 환경 때문에 나는 것을 모았다. 같은 기록에 WSL 과 맥의 알려진 실패도 함께 적혀 있어서 그것도 옮겼다.

| 어디서 | 시험 | 기록 |
|---|---|---|
| Windows(이 PC, 바탕 `7f380117`) | `tests/test_doctor.py` 60 개, `tests/test_worker_helper_m13.py` 5 개, `tests/test_docs_m5p` 1 개, `tests/test_docs_m5u` 1 개 | 마지막 두 파일은 경로 구분자 때문이다. 진행 기록은 「마지막 확인 전에 고치거나 막는다」고 적었다 |
| Windows(이 PC, 같은 바탕) | `test_cli_serve_refusal` 수집 실패(`os.geteuid`), `test_local_only`(도우미 TOML 의 역슬래시 경로), mdns errno 이름 시험 넷, `test_release_secrets` 와 `test_pairing_server` 의 POSIX 모드 시험(0600, 0644) | PR4 검증 결과 파일이 적었다. 대조 시험이 POSIX 전용인 변이는 이 호스트에서 대조 초록을 보일 수 없다 |
| Windows(이 PC) | M10 ssh 시험 모듈 | 바탕과 머리 모두에서 모이지 않는다(`pwd`). PR6 검증 결과 파일이 적었다 |
| Linux(PR6 검증) | 8 개 | 바탕과 같은 실패다 |
| Windows(이 PC) | `test_nw134` | rcmw 의 ps1 이 `$Version = '0.15.1'` 이다. F26 대로 PR9 가 고친다 |
| Windows(이 PC) | `in63` | Windows 호스트에서만 실패한다 |
| WSL(이 PC) | `test_nw30` | 끝정리 오류가 이 WSL 에서만 난다. 진짜 `~/.config/rcm/worker.toml` 때문이다 |
| Windows(이 PC) | mutcheck | `PYTHONUTF8=1` 이 있어야 돈다 |
| Windows | `nw79` 흔들림 | 시험 빚은 옛 M5y 줄에 있었고 M17 것이 아니다 |
| WSL(바탕) | `test_setup_first_install` 30 개, `test_e2e_handover` 6 개, `test_handover_retire` 3 개, `test_coordinators_merge` 3 개, `test_setup_pick_m8` 2 개, `test_win_install` 의 `nw134`, `test_redgreen`, `test_leave_notifier_m10` | PR4 검증 결과 파일이 적었다. install_*_m8, install_sshd, web 파일은 그 실행에서 뺐다. 가장 큰 파일 8 개의 바탕 실패 86 개는 `origin/dev` `8d0857d9` 에서도 똑같이 실패한다. 물결 1 에서 바탕과 같은 실패는 103 개였다 |
| WSL, 맥 | `test_web_browser::test_the_page_has_no_inline_style_its_csp_refuses` | `origin/dev` 에서도 실패한다. 다른 세션이 `fix/web-usage-bars-fill-under-csp` 에서 고친다 |
| 맥(`rcm-ci`) | CSP 시험, `nw134`, `sh24`·`sh25` | `sh24`·`sh25` 는 끝정리에서 흔들린다 |

### 13.11 이름과 번호를 옮김

dev 에 다른 세션의 M14(결정 707~725)와 M15(결정 726~747)가 먼저 들어갔고 PLAN.md 가 M16 을 맡겨 두었다. 그래서 이 명세는 M14 에서 M17 로 이름을 바꾸고 결정 번호를 모두 38 씩 올렸다. 시나리오 접두사 WM 은 그대로다.

| 옛 번호 | 새 번호 |
|---|---|
| 710 | 748 |
| 711 | 749 |
| 712 | 750 |
| 713 | 751 |
| 714 | 752 |
| 715 | 753 |
| 716 | 754 |
| 717 | 755 |
| 718 | 756 |
| 719 | 757 |
| 720 | 758 |
| 721 | 759 |
| 722 | 760 |
| 723 | 761 |
| 724 | 762 |
| 725 | 763 |
| 726 | 764 |
| 727 | 765 |
| 728 | 766 |
| 729 | 767 |
| 730 | 768 |
| 731 | 769 |
| 732 | 770 |
| 733 | 771 |
| 734 | 772 |
| 735 | 773 |
| 736 | 774 |
| 737 | 775 |
| 738 | 776 |
| 739 | 777 |
| 740 | 778 |
| 741 | 779 |
| 742 | 780 |
| 743 | 781 |
| 744 | 782 |
| 745 | 783 |
| 746 | 784 |
| 747 | 785 |

### 13.12 R3 (`feat/rcmw-windows-binaries-and-release`, 머리 `7e2e2c3f`)

통합 브랜치에는 `c0de0dba` 로 합쳤다. 검토는 두 라운드였다. 1라운드는 머리 `084b3efe` 에서 열렸고 높음 0 건, 중간 6 건을 냈다. 중간 6 건은 nvidia-smi 의 상대 PATH, Windows 에서만 돌아야 하는 `release_own_session`, Python 워커와 견주지 않은 호스트 값, `ci.yml` 에서 빠진 `--remap-path-prefix`, WM83 의 짝지은 떠나기, 빠진 변이다. 고칠 목록은 `.scratch/verify-r3/round1-fixes.md` 로 짓는 쪽에 갔다. 2라운드는 머리 `bd3a8e5a` 에서 통과했고 1라운드 항목이 모두 닫혔다. 낮은 등급 F1 에서 F4 는 머리 `7e2e2c3f` 가 고쳤다. F5(PR 링크)는 dev 로 보내는 PR 에서 처리한다.

합치는 순서도 바뀌었다. 진행 기록의 순서는 PR7, R3, PR9a 였는데 R3 가 PR7 에 기대지 않고 PR7 은 4라운드 고침 중이어서 R3 와 PR9a 를 PR7 보다 먼저 합쳤다.

아래 행은 짓는 쪽의 검증 결과 파일(out.json)의 `workplan_diff` 와 `notes`, 진행 기록의 중단 보고에서 옮겼다. 커밋을 특정할 수 있는 행에만 커밋을 달았다. D1 에서 D4 는 짓는 쪽이 붙인 결함 번호이고 B-F, S-F 는 1라운드 검토의 지적 번호다. 앞단은 `rcm worker` 가 rcmw 를 띄우는 Python 쪽이다. 13.8 은 실제 `rcmw.exe` 를 서버에 붙이는 끝에서 끝까지(e2e) 확인을 마지막 실기에 미뤘다. R3 가 그 확인을 이 PC 에서 먼저 돌렸고 D1 과 D2 를 찾았다. 둘은 검토에 보내기 전에 짓는 쪽이 고쳤다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세와 다름 | WM81 의 해시 불일치 | WM81 행: `SHA256SUMS` 가 맞지 않으면 내주지 않고 워커는 Python 으로 물러선다(1.0.0 규칙) | 해시가 `SHA256SUMS` 의 줄과 맞지 않으면 앞단이 종료 2 로 끝난다. Python 워커로 물러서지 않는다. 줄이 없거나 이름이 틀리면 404 `no_worker_binary` 가 나고 Python 워커가 돈다. 시험이 둘 다 고정한다 | 결정 362 를 따랐다. `implementation = "rust"` 일 때 믿을 수 없는 바이너리는 기동 전에 종료 2 로 끝난다(m5u 명세 §4.3) |
| 명세와 다름 | 설치기와 `rcm check` 의 대상 목록을 고친 파일 | §5 표: R3 와 겹치는 파일은 `core/install.py` 다 | `place_binaries`, `_already_placed`, `_release_binary` 는 `core/install.py` 가 아니라 `src/remote_ci_monitor/install.py` 에 있어서 그 파일을 고쳤다. `worker_binaries.py` 는 `CHECK_TARGETS = SERVED_TARGETS` 로 바꿨다. 변이 `m17-already-placed-false-for-windows` 를 위한 표지 주석 한 줄도 `install.py` 에 있다 | WM81 은 `install.py` 를 고치지 않고는 할 수 없다. `rcm check` 가 두 대상을 모두 보게 하려면 13.8 이 R3 로 넘긴 `CHECK_TARGETS` 를 바꿔야 한다 |
| 명세에 없음 | Windows rcmw 의 호스트 정보(D1) | WM74: 골든 비교가 Python 워커와 허용 차이 안 | 실제 `rcmw.exe` 를 서버에 붙인 시험에서 등록과 능력 보고의 호스트 값(`os_release` 와 `arch` 는 null, `container` 는 참거짓 값)이 Python 워커와 달랐고 하트비트에는 `host_sample` 이 없었다. 지금은 `os` 가 `windows` 이고 `arch` 는 AMD64 면 `x86_64`, ARM64 면 `arm64`, 그 밖이면 unknown 이다. `container`, `rosetta`, `os_like`, `package_manager` 는 null 이고 `root` 는 승격 여부다. `host_sample` 의 cpu 는 `GetSystemTimes` 로 읽고 첫 표본은 null 이다. 메모리는 `GlobalMemoryStatusEx` 로 읽는다. 크레이트는 더하지 않았다. `windows-sys` 에 `Win32_System_Registry` 기능을 켜고 `RtlGetVersion` 은 ntdll 에서 직접 이었다 | 고치기 전에 값 비교 시험이 문제 여덟 건으로 빨갰다. 파일은 `Cargo.toml`, `host.rs`, `os/windows.rs`, `os/unix.rs` 다 |
| 명세에 없음 | Windows 의 `os_release`(B-F8 포함) | 없음 | `RtlGetVersion` 의 빌드 번호를 Python 3.12 의 `platform.release()` 표로 옮겨 `10`, `11`, Server 이름을 낸다. 표에 없는 빌드는 짐작하지 않고 null 로 보고한다. 표는 Python 3.12.10 을 따른다. 3.11 은 (major, minor) 표를 써서 Windows 11 을 10 으로 읽고 Server 2016 이후 이름이 없다. 3.12.3 에는 Server 2025 행이 없다. 시험은 Python 에 2025 행이 있으면 값이 정확히 같은지 보고 없으면 2025 아래만 같은지 본다 | 지원하는 모든 Python 판과 표를 맞출 수 없다. 맞지 않는 빌드를 짐작해서 채우지 않는다 |
| 명세에 없음 | Windows 의 호스트 키 | 없음 | rcmw 는 레지스트리의 `MachineGuid` 를 `hardware_id` 로 쓴다 | Python 워커가 같은 값을 쓴다 |
| 명세에 없음 | Windows 의 GPU 읽기 | 없음 | rcmw 가 `nvidia-smi` 를 창 없이 Job 으로 띄워 읽는다 | `nvidia-smi` 가 설치돼 있으면 `host_sample` 에 gpu 부분이 나타나게 한다 |
| 명세에 없음 | 떠나기 정리가 `worker-sessions` 를 못 옮김(D2) | §4.3 과 결정 754: 이름 바꾸기가 실패하면 Windows 는 제자리에서 지우지 않고 표지를 남겨 다음 기동이 잇는다 | Windows 에서 정리가 `worker-sessions` 를 치워 두려다 접근 거부로 막혔다. Python 워커와 rcmw 가 모두 그랬다. 이제 Windows 정리는 옮기기 전에 죽은 세션의 잠금 fd 를 닫는다. 닫은 틈에 다른 쪽이 잡으면 `in_use` 를 내고 표지를 남기고 살아 있는 세션이 쥐고 있으면 전처럼 `live_worker` 다. `clean_inside` 는 워커 자신의 세션 잠금을 놓는다(`release_own_session`). `hand_over` 는 놓지 않는다. 결정 754 는 그대로여서 다른 프로그램이 쥔 파일은 제자리에서 지우지 않는다. WM123 은 xfail 없이 Python 과 rust 로 나눈 보통 e2e 시험이 됐다. 고친 파일은 `leave_cleanup.py`, `leave_notifier.py`, `remote_worker.py` 다 | Restart Manager 와 `sitecustomize` 후크로 정리 프로세스 자신이 핸들을 쥐고 있음을 증명했다. 쥔 것은 정리 쪽 `_check_workers` 가 `_take` 뒤까지 들고 있던 죽은 세션의 잠금 fd 와 Python 워커 자신의 `_session_fd` 다(`release_session_locks` 는 죽은 세션 것만 놓는다). Windows 는 폴더 안에 열린 파일이 있으면 그 폴더의 이름을 바꿀 수 없다 |
| 명세에 없음 | `release_own_session` 은 Windows 에서만(B-F1) | 없음 | POSIX 에서는 돌지 않는다. 변이 `own-session-lock-released-on-posix` 가 지킨다 | 1라운드 중간 지적이다. 고치기 전에는 `IS_WINDOWS` 가 거짓인데도 돌았다 |
| 명세와 다름 | 상대 PATH 항목(S-F1) | R2 의 시험 `wm74_the_program_is_looked_for_in_path_then_with_each_pathext` 와 그 docstring: 상대 PATH 항목을 잡 폴더에 붙여 찾는다 | `windows_candidates` 는 cwd 인자를 버리고 상대 PATH 항목을 건너뛴다. R2 의 잡 띄우기도 같다. git, 프로브, 호스트 명령도 같다. 부르는 곳과 R2 시험의 상대 항목 줄만 함께 고쳤다(`runner.rs`, `git.rs`, `probe.rs`) | 결정 458 과 Python 의 `windows_tool` 은 상대 항목을 보지 않는다. R2 의 동작은 의도한 것이 아니라고 보고 Python 과 같게 했다. 고치기 전에는 `PATH=.` 로 심은 도구가 찾아졌다 |
| 명세에 없음 | 맨 이름의 띄우기 실패(F1) | 없음 | 후보가 하나도 없는 맨 이름은 `launch_executable_missing`(「cannot start '<name>'」)로 끝난다. Python 워커의 ENOENT 와 같다. 경로 구분자가 든 이름은 전과 같다(`43eb3632`) | 2라운드 낮은 지적이다. 맨 이름으로 물러나 자식의 PATH 에 맡기던 동작을 없앤다 |
| 명세와 다름 | GPU MiB 값의 넘침(F2) | WM74: 값 수준이 Python 워커와 같다 | `parse_nvidia_smi` 는 `<< 20` 대신 `saturating_mul` 을 쓴다. `plausible_gpu` 의 상한은 포함하지 않는다(2^63 바이트 미만). 아주 큰 값이 오면 Python 은 정확한 큰 정수를 그대로 두고 Rust 는 `i128::MAX` 에서 멈춘다. Windows 는 둘 다 거절한다(`cf1d6ed8`) | 2라운드 낮은 지적이다. 20 비트를 밀면 값이 한 바퀴 돌았다 |
| 명세에 없음 | 짝지은 떠나기 시험의 이름(F3) | 없음 | 시험 이름을 `test_wm83_b_f4_…` 로 고쳤고 `tests/test_m17_r3_trace.py` 가 WM83 을 이 시험에 묶는다(`8ca82228`) | 2라운드 낮은 지적이다 |
| 명세에 없음 | 실기 스크립트의 비공개 설정 실패(F4) | 없음 | `private()` 가 `icacls` 에 실패하면 `summary.txt` 에 `WARN private-failed` 를 적고 스크립트를 죽인다. 글자를 잠그는 시험만 있고 스크립트는 다시 돌리지 않았다(`7e2e2c3f`) | 2라운드 낮은 지적이다. 실패가 조용히 지나갔다 |
| 명세에 없음 | Ctrl-Break 두 번(B-F9) | WM77: 두 번이면 즉시 종료 | 시험은 앞단과 rcmw 가 10초 안에 끝나는지, 로그가 stopped 를 말하는지, 서버에서 잡이 lost 가 되어 계속 돌지 않는지를 본다 | 1라운드 지적의 전제가 맞지 않았다. 그 전제는 「Ctrl-Break 두 번 뒤에 앞단이 잡을 lost 로 보고하지 않는다」였다. 앞단은 `lane 1: #1 lost` 를 로그에 남기고 잡은 lost 로 끝난다 |
| 명세와 다름 | WM74 의 `/manifest` 헤더(D4) | WM74: 골든 비교가 Python 워커와 허용 차이 안 | 값 수준 비교가 Windows 에서 통과한다(`test_d1_rcmw_on_windows_matches_the_python_worker_wire`). 예외는 `/manifest` 의 `Accept-Encoding` 하나다. Python 은 gzip 을 보내고 rcmw 는 identity 를 보낸다. 시험은 양쪽 `/manifest` 줄에서 그 헤더만 무시하고 비교한다. 고치지 않았다 | Windows 에만 있는 차이가 아니다. 새 항목으로 남겼다 |
| 명세와 다름 | WM83 의 실기 부분 | WM83: e2e(win)와 (live)에서 Python 워커와 같은 결과 | 떠나기는 Windows e2e 와 `scripts/acceptance/m17_r3_live.sh` 에서 돈다. 짝지은 워커의 떠나기 e2e(B-F4)는 Python 과 rcmw 모두 초록이라 짝지은 떠나기는 실기에 남기는 것이 없다. SSH 준비와 메인 되기는 맥 메인이 필요해서 `M17_MAC_SSH`, `M17_MAC_RCM`, `M17_LAN_IP` 를 주지 않으면 스크립트가 UNKNOWN 으로 낸다. 따로 세운 서버(포트 8790)에서 마른 실행을 하면 WM83-leave 와 CLEANUP 은 통과하고 WM83-ssh 와 WM83-main 은 UNKNOWN 이며 종료 3 이다. 운영 서버에는 돌리지 않는다 | 마른 실행에 맥이 없었다 |
| 명세에 없음 | `GOLDEN_WORKER_DIGEST` 를 다시 셈 | §4.10: R3 이 골든에 win32 줄을 더한다(F50). 해시는 적지 않았다 | R3 가 `tests/golden/worker/allowed.json` 을 바꿔서 `tests/test_e2e_pair_rust_m13.py` 의 `GOLDEN_WORKER_DIGEST` 를 LF 바이트로 다시 셌다. 합칠 때는 합쳐진 git blob 으로 한 번 더 세어 `f9038b16…` 을 얻었다 | `test_rp83` 이 그 바이트를 잠근다. 합칠 때는 dev 의 M15 PR4 가 `git_ref` 의 `log_bytes` 를 다시 기록해 둔 상태였다 |
| 명세에 없음 | 소유 밖에서 고친 나머지 | §5 표의 R3 파일 목록 | `scripts/ci/rcm-ci.sh` 의 `RUST_PATHS` 에 `tests/*rcmw*` 를 더했다. `scripts/mutcheck.py` 는 변이를 더하기만 했고 오래된 변이 둘의 기준 줄은 짓는 쪽의 첫 짓기에서 다시 맞췄다. 대상 하나를 잠그던 옛 시험(`tests/test_ci_release_workflow.py`, `tests/test_rust_worker_m5u.py`, `tests/rust_tool.py`, `tests/m8_release_fixture.py`, `tests/test_worker_binaries_m5u.py`)은 대상 둘 꼴로 고쳤다. 짓는 쪽은 약화가 아니라고 적었다 | `tests/rcmw_rig.py` 와 e2e 가 `rust_tool` 을 import 해서 `test_the_rust_paths_cover_what_the_rust_tests_read` 가 WSL 에서 실패했다. 이 실패와 골든 해시는 WSL 전체 시험에서 찾은 R3 자신의 퇴행이었고 `187533db` 가 고쳤다 |
| 명세에 없음 | `tests/rust_tool.release_binary`(D3) | 없음 | Windows 에서 `.exe` 를 붙인다 | `.exe` 가 빠져 있었다. 짓는 쪽의 첫 짓기에서 고쳤다 |

시험 결과는 다음과 같다. 마지막 머리에서 Windows `cargo test` 는 411 개, WSL 은 545 개가 통과했다. 합친 뒤 WSL 에서는 골든 시험과 R3 시험이 통과했고 cargo 는 546 개였다. WSL 전체 시험(느린 것 제외)에서 머리와 바탕 `70f5a4ab` 의 실패 목록은 84 개로 같다. 앞서 보였던 82 대 81 의 실패 하나는 이름을 댈 수 없다. 옛 머리의 목록을 남기지 않았고 마지막 머리에서는 나타나지 않는다. `tests/test_m17_r3_install.py` 는 `fcntl` 이 필요하고 `tests/test_worker_binaries_m5u.py` 는 Windows 에서 `os.geteuid` 때문에 모이지 않아서 둘은 WSL 에서만 돌았다. Windows 전용 e2e 시험에는 맥 변이가 없다. 맥의 `rcm/ci` 에서 돌지 않기 때문이다. 대신 Rust 변이 `rs-windows-*` 가 cargo 로 돈다. CRLF 로 체크아웃한 Windows 에서는 `test_rp83` 이 이 PR 과 상관없는 이유로 다르다.

남은 것은 다음과 같다.

- D4: `/manifest` 의 `Accept-Encoding` 이 Python 은 gzip, rcmw 는 identity 다.
- 맥의 연기 시험 `tests/test_rust_smoke_m5u.py` 에는 S-F4 가 Windows 연기 시험에서 고친 빈 환경 구멍이 그대로 있다. 이 PR 의 범위 밖이어서 고치지 않았다.
- 커밋 `e486b5c4` 의 메시지는 변이를 열아홉 개 더했다고 적었지만 실제로는 열여덟 개를 더한다. 고치지 않았다.
- 실기 스크립트는 S-F6 고침 뒤에 다시 돌리지 않았다. 글자를 잠그는 시험만 있다.
- WM83 의 SSH 준비와 메인 되기는 맥 메인이 있는 실기에서 확인한다.
- `tests/test_rcm_ci_script.py` 의 시험 하나가 WSL 에서 29.5 초 걸려 20 초 경고를 넘는다. 이 PR 이 소유한 파일이 아니어서 고치지 않았다.
- 2라운드의 F5(PR 링크)는 dev 로 보내는 PR 에서 처리한다.

### 13.13 PR9a (`feat/win-installer-prerequisite-tools`, 머리 `ad1fb41e`)

통합 브랜치에는 `5de298cf` 로 합쳤다. 합칠 때 충돌은 `scripts/mutcheck.py` 의 끝부분 하나뿐이었다. 바탕은 `70f5a4ab` 이고 커밋은 아홉 개다. 짓는 쪽의 첫 머리는 `c3090dfe` 이고 1라운드 검토의 고침이 머리 `ad1fb41e` 가 됐다. 검토는 1라운드였다. 그 고침 뒤 합칠 준비가 된 것으로 보고 2라운드는 하지 않았다. 아래 행은 짓는 쪽의 검증 결과 파일(out.json)의 `workplan_diff` 와 `notes`, 진행 기록에서 옮겼다. 「조정하는 쪽」은 짓는 쪽의 질문에 판정을 내린 쪽이다. 판정 (a) 와 (b) 는 아래 행에 나온다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세와 다름 | PR9 를 둘로 쪼갬 | §5 표: PR9(`feat/win-installer-roles-and-upgrade`) 하나가 4.7, 4.9 의 옮기기, 4.11, 4.4 의 sshd 설치, `--apply-ssh-key` 를 맡고 시작 조건은 물결 3 합침이다 | PR9a 가 4.11 을 맡아 WM85 86 87 88 89 93 94 109 110 129 130 133 134 158 의 열네 행을 먼저 짓는다. PR9b 는 4.7, 4.9 의 옮기기, 4.4 의 sshd 와 관리자 키, `--apply-ssh-key`, 나머지 55 행을 물결 3 뒤에 짓는다. 합치는 순서는 PR7, R3, PR9a 에서 R3, PR9a, PR7 로 바뀌었다 | 2026-12-16 에 오너가 「이 컴퓨터 내에서 할 수 있는 것 최대한 먼저」라고 했다. 쪼개기는 메인 세션이 정했다 |
| 명세와 다름 | `--scope user` 를 붙이는 도구 | §4.11 표 아래 문단은 「`--scope user` 는 사용자 범위 설치기가 있다고 확인된 `git` 과 `python` 에만 둔다」고 하고 나머지 id 의 범위는 PR9 의 build-lead 가 `winget show --id <id>` 로 재어 §13 에 적는다고 한다. 표의 `gh`, `jq`, `gitleaks` 줄에는 `--scope user` 가 없다. 같은 절의 「도구 설치는 설치기의 콘솔 창」 문단은 「표에 `--scope user` 가 없는 rustup, vs-build-tools, node, gh, jq, gitleaks 가 그렇다(WM158)」고 적는다 | 표는 `git`, `python`, `gh`, `jq`, `gitleaks` 에 `--scope user` 를 붙인다. 동의 화면이 UAC 를 띄울 수 있다고 미리 말하는 도구는 rustup, vs-build-tools, node 셋이다. 명세는 고치지 않았다. 위 두 문단과 `gh`, `jq`, `gitleaks` 표 줄이 낡았으니 이 행이 기록이다 | 이 PC 에서 `winget show` 로만 쟀고 아무것도 설치하지 않았다. 사용자 범위 설치기가 있는 id 는 `Git.Git`, `Python.Python.3.12`, `GitHub.cli`, `jqlang.jq`, `Gitleaks.Gitleaks` 다. 없는 id 는 `Rustlang.Rustup`, `Microsoft.VisualStudio.2022.BuildTools`, `OpenJS.NodeJS.LTS` 다. 조정하는 쪽의 판정 (b) 로 표를 이렇게 정했다 |
| 명세와 다름 | `any` 키의 자유형 단계 | 결정 779: 허용 표에 있는 id 만, 표가 정한 argv 만 실행한다. 관문은 `doctor.plan_method` 와 `core/install.parse_tools` 다. §4.11 은 doctor 의 「설치할 것」이 Windows 에서는 `any` 만 본다고 적는다(결정 470) | Windows 에서 `plan_method` 와 `parse_tools` 는 `any` 를 포함한 모든 OS 키의 단계에 관문을 건다. 표에 없는 자유형 단계는 거절한다(판정 (a)). `tests/test_tool_versions_m8.py` 의 `test_in21` 은 표의 단계를 쓰도록 맞췄고 이름을 `test_in21_a_windows_worker_takes_the_any_key_when_there_is_no_windows_line` 으로 고쳤다(`c3090dfe`, `16db1d05`). `doctor.os_name` 의 docstring 은 Windows 가 `windows` 키를 먼저 읽고 `windows` 줄이 없을 때만 `any` 를 읽는다고 말한다 | 결정 779 는 표에 없는 Windows 단계를 실행하지 않는다고 정한다. 이 거절이 `any` 키를 거쳐 새지 않게 한다 |
| 명세에 없음 | `windows` OS 키 | 결정 775: `[[tools]]` 에 OS 키 `windows` 를 더한다 | `TOOL_OS_KEYS` 에 `windows` 가 들어갔다. 모르는 OS 키의 예로 `windows` 를 쓰던 시험 둘(`tests/test_tool_config_m8.py`, `tests/test_doctor.py:417`)은 `freebsd` 를 쓰게 바꿨다. `/worker/spec` 의 모양은 그대로이고 기존 install 키 아래에 windows 값이 나타난다는 시험이 있다 | 결정 775 가 계약을 바꾸라고 정했다 |
| 명세에 없음 | 흐름을 두 모듈로 나눔 | §4.11 은 모듈 이름을 정하지 않았다 | 순수한 `core/wintools.py`(허용 표, 판 모양, winget 경로, 실행 때 확인, `bin_dirs` 규칙, 손으로 칠 명령)와 부수 효과가 있는 `win_tools.py`(설치기 콘솔 흐름, `ToolsWorld`, 동의, 실행)로 나눴다. 시험도 관문 파일과 도구 파일로 나눴다 | `core/` 는 `core/` 밖을 import 할 수 없다. `test_td23` 은 카탈로그의 도구 이름을 `src` 안의 문자열 상수로 두지 못하게 한다 |
| 명세에 없음 | winget 종료 코드와 이미 설치됨 | §4.11: 이미 있는 도구의 판이 메인과 다르면 바꾸지 않고 「판이 다름」으로 보인다(WM88) | `0x8A150061`(음수로 와도 같다)은 설치가 아니라 「이미 있어서 바꾸지 않음」으로 보고한다(`Outcome.already`, 판이 다른 도구는 `left_differs`). 이때 PATH 폴더는 더하지 않는다. 깨끗이 끝난 뒤 rustup 과 VS Build Tools 는 다시 찾아 보고 못 찾으면 실패로 센다. 음수 종료 코드는 실패이고 부호 없는 수로 보인다. 다른 도구는 찾아볼 방법이 없어서 종료 0 이면 설치된 것으로 센다(`d5c65713`) | 1라운드 고침의 제목은 「이미 설치됨을 설치로 세지 않고 승격 여부를 못 읽으면 멈춘다」다. 이미 있는 도구를 설치한 것으로 세면 안 된다 |
| 명세에 없음 | 승격된 창, 콘솔 없음, 승격 여부를 못 읽음 | §4.11: 도구 설치는 설치기의 콘솔 창에서만 하고 승격 없이 돈다 | `install_prerequisites` 는 승격된 창에서도 콘솔이 없어도 아무것도 설치하지 않는다. 승격 여부를 읽다가 `OSError` 가 나도 같다. 알 수 없으면 설치하지 않은 것으로 보고 이유와 손으로 칠 명령을 보인다(`d5c65713`) | 1라운드 고침이다. 읽지 못한 승격 여부를 설치 쪽으로 풀지 않는다 |
| 명세에 없음 | Windows 거절 문구의 길이 | 없음 | 거절 문구는 600자(`SHOWN_MAX`)까지다. 넘으면 설명만 말줄임표로 자르고 칠 명령은 온전히 둔다. 명령이 상한에 들어가지 않으면 말줄임표로 끝내고 잘렸다는 것과 길이를 줄에 적는다 | 1라운드 검토 뒤 더했다. 까닭은 기록에 남지 않았다. 시험 커밋의 제목이 「잘린 명령」을 말한다(`16db1d05`) |
| 명세에 없음 | `bin_dirs.windows` 의 규칙 | §4.11: `bin_dirs.windows`(winget 설치 뒤의 PATH)도 같은 OS 키 규칙으로 더한다 | 값은 변수 다섯(`%LOCALAPPDATA%`, `%USERPROFILE%`, `%APPDATA%`, `%ProgramFiles%`, `%ProgramData%`) 가운데 하나로 시작해서 그 아래 폴더로 들어가야 한다. `..`, `;`, 다른 변수는 안 된다. `C:\tools` 같은 드라이브 경로는 더는 받지 않는다. 변수는 설치할 때 `wintools.expand_bin_dir` 만 펼친다 | 검토자가 제안했고 PATH 에 무엇이든 쓰기 전에 적용했다 |
| 명세에 없음 | vswhere 와 rustup 찾기 | 없음 | 둘 다 환경 변수를 대소문자 가리지 않고 읽고 기준 경로가 절대 경로여야 한다(`wintools._absolute`). vswhere 는 cwd 를 `%SystemRoot%` 로 두고 돌린다. `SystemRoot` 나 `ProgramFiles(x86)` 가 절대 경로가 아니면 돌리지 않는다 | 까닭은 기록에 남지 않았다 |
| 명세와 다름 | VS Build Tools 가 `--passive` 에서 UAC 를 띄우는지 | §4.11: 승격 없이 띄웠을 때 스스로 UAC 를 띄우는지는 PR9 의 build-lead 가 재어 §13 에 적는다 | 재지 못했다. 재려면 이 PC 에 설치해야 하는데 짓는 쪽의 입력 파일이 금한다. 흐름은 `--scope user` 가 없는 항목(rustup, vs-build-tools, node)을 모두 UAC 를 띄울 수 있는 것으로 보고 동의 화면이 그렇게 말한다 | 실제 동작은 PR9b 의 실기가 기록해야 한다 |

PR9b 에 넘기는 것은 다음과 같다. 13.9 와 함께 읽는다.

- 진입점은 `remote_ci_monitor.win_tools.install_prerequisites(doc, world=None, *, own_config=False)` 이고 `Outcome` 을 돌려준다. `doc` 은 `rcm doctor --json --role worker` 의 사전이다. 짝짓기가 메인을 확인한 뒤(`pairing.paired` 가 참이고 `pairing.server_identity == 'verified'`)에만 받는다. 처음 컴퓨터가 메인이 되면 `own_config=True` 를 준다. `Outcome` 은 `installed`, `already`, `declined`, `failed`, `by_hand`, `left_differs`, `summary` 를 갖고 설치를 멈추려고 예외를 던지지 않는다.
- 호출하는 곳은 `src/remote_ci_monitor/worker_install.py` 다. 거기에 호출을 더할 때 `tests/test_m17_pr9a_tools.py::test_wm158_nothing_but_the_installer_reaches_the_install_flow` 의 기대 목록을 `['worker_install.py']` 로 바꿔야 한다. 지금은 `win_tools.py` 말고는 `install_prerequisites` 를 이름으로 부르는 파일이 없다고 확인한다. 나머지 모듈은 AST 잠금 `test_wm158_the_worker_the_helper_and_the_tasks_never_install_tools` 가 계속 지킨다. 잠금 목록에는 `winproc.py`, `setup.py`, `cli.py` 도 들어 있다. `rcm setup` 이나 cli 명령이 이 흐름을 불러야 한다고 PR9b 가 정하면 그 파일을 목록에서 빼고 그렇다고 적는다.
- `worker_install.find_git` 은 아직 `which('winget')` 을 쓴다. `core/wintools.winget_path` 를 거치게 해야 한다. 그 함수는 `%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe` 만 믿는다.
- VS Build Tools 의 UAC 가 `--passive` 에서 어떻게 되는지는 PR9b 의 실기가 기록한다.
- PR9b 나 실기에 남은 것은 WM87 의 python.org 링크(Python 이 없을 때), WM85 의 rustup 뒤 `cargo --version`, WM86 의 끝에서 끝까지 동의, `rcm-native-worker.ps1` 의 `$Version` 처리(`test_nw134`)다.

시험 결과는 다음과 같다. Windows 에서는 `tests/test_m17_pr9a_gates.py`, `tests/test_m17_pr9a_tools.py`, `tests/test_docs_m17_pr9a_tools.py`, `tests/test_mutcheck_anchors.py`, `tests/test_toolchain_catalog.py` 가 `ad1fb41e` 에서 모두 통과하고 ruff 점검과 형식 점검이 깨끗하다. WSL 의 새 클론에서는 PR9a 시험, 도구 설정과 설치와 판 시험, 문서 시험을 묶은 한 벌이 664 개 통과하고 1 개를 건너뛰었다. 더 넓은 묶음의 실패 33 개는 바탕 `70f5a4ab` 의 실패와 같고 머리에서만 나는 실패는 없다. 변이 열다섯 개를 `--only` 로 한 번씩 돌렸고 모두 대조는 초록, 변이는 빨강이었다. 1라운드가 셋을 더하고 승격 변이의 기준 줄을 옮겼다. 전체 변이 실행은 `rcm-ci` 몫이다. 시나리오 추적의 문제 77 건은 다른 PR 의 행이고 PR9a 의 열네 행은 들어 있지 않다. 합친 뒤 WSL 에서는 m8 도구 시험과 PR9a 시험과 닻 시험이 통과하고 `nw134` 만 실패했다. Windows 의 m8 시험 실패(95/161)는 합치기 전 `c0de0dba` 와 같다. 원인은 역슬래시가 든 TOML 경로와 POSIX 전용 시험이다.

### 13.14 dev 1.0.1 합침 (`183e0e42`, 고침 `7c0d3cb8`)

2026-12-20 에 오너가 맥미니를 rcm 1.0.1 로 올렸다. `origin/dev` 의 `3f4be5eb`(1.0.1, 커밋 52개)를 통합 브랜치에 합쳐 `183e0e42` 가 됐고 밀어 올렸다. 충돌은 셋이었다.

| 충돌한 곳 | 푼 방법 |
|---|---|
| `cli.py` 의 `rcm logs` 반복문 | dev 쪽을 택했다. 통합 브랜치의 변이 `logs-first-answer-only` 는 버렸다. dev 의 `m15-logs-*` 변이가 같은 곳을 지킨다 |
| `CHANGELOG.md` 의 Fixed | dev 의 줄과 bars 항목과 M17 항목을 모두 남겼다. bars 항목은 웹 화면 호스트 카드의 막대가 CSP 때문에 비어 보이던 것을 고친 줄이다 |
| `scripts/mutcheck.py` | 양쪽을 모두 남겼다 |

합친 뒤 확인에서 WSL 의 퇴행 둘이 나왔다. `wm114` 시험은 CHANGELOG 항목이 1.0.1 아래로 옮겨 가서 실패했고 옛 `logs` 시험은 dev 의 M15 반복문과 맞지 않았다. `7c0d3cb8` 이 둘을 고쳤고 밀어 올렸다. CHANGELOG 는 dev 의 1.0.1 절에 없는 항목 14개를 [Unreleased] 의 같은 소제목으로 되돌렸다. 옛 `logs` 시험은 offset 을 보지 않는 가짜 서버에서 한 조각만 찍기를 바랐는데, dev 가 M15 §4.5 로 정한 계약과 맞지 않아 지웠다. 그 고리는 dev 의 시험과 m15-logs-* 변이가 지킨다. Windows 의 WM2 묶음 1341 개는 알려진 `nw134` 하나만 실패했다. CSP 인라인 스타일 시험은 합치기 전부터 있던 실패다. cargo 시험은 535 개가 통과했다.

PR7, R3, PR9a 는 이 합침보다 앞선 바탕 `70f5a4ab` 에서 시작했다. 진행 기록은 이 셋을 `183e0e42` 에 나중에 합치기로 하면서 `scripts/mutcheck.py` 의 끝부분에서 충돌이 날 것으로 예상했다. PR9a(13.13)는 실제로 그 부분에서만 충돌했다.

### 13.15 PR7 (`feat/win-coordinator-boot-task`, 머리 `2113549d`)

통합 브랜치에는 `e3f44cf8` 로 합쳤다. 합칠 때 충돌은 `scripts/mutcheck.py` 의 끝부분 하나뿐이었고 양쪽 변이 목록을 모두 남겼다. 짓는 쪽(build-lead) 단계 하나에서 처음 지었고 2라운드에서 8라운드까지 고쳤다. 라운드마다 Sonnet 이 격리 검토를 했고 3라운드부터는 Codex GPT-6.3-Astra(high)도 읽기 전용 스냅숏에서 검토했다. 4라운드에서 6라운드까지 Codex 는 높음 등급 지적을 여럿 냈고 메모리 안에서 재현한 결과를 함께 냈다. 7라운드에서 Sonnet 은 지적이 없었고 Codex 는 좁게 남은 지적 둘(N4, N6)을 냈다. 둘은 7라운드에 고쳤다. 8라운드에서 Sonnet 이 중간 등급 하나(R8-1)를 냈고 같은 라운드에 고쳤다. PR7 의 변이 약 190 개를 `--only` 로 하나씩 돌렸고 모두 잡혔다. 합친 뒤 Windows 에서 `tests/test_mutcheck_anchors.py`, `tests/test_m17_pr7_*.py`, `tests/test_docs_m17*.py` 를 빠르게 확인했다. 912 개를 돌려 실패는 없었고 하나를 건너뛰었다. 「메인」이라고 적은 것은 메인 세션이 정했다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세와 다름 | 승격 단계는 PowerShell 이 아니라 Python 이다(메인) | §4.7: 승격된 자식을 `powershell -EncodedCommand` 로 띄운다. 인코딩된 명령에 시작 스크립트, 데이터, 본 스크립트 `elevated.ps1` 의 SHA-256 을 담고 해시가 같을 때만 실행한다(WM159). §4.5 「값 넘기기」도 데이터를 `-EncodedCommand` 안에 담는다 | 승격 단계는 Python 모듈 `remote_ci_monitor.elevated` 다. `winapi.run_elevated` 가 base64 로 싼 JSON 요청을 넘기고 결과는 `last-elevated.json` 에 남는다. 시작 명령은 `python.exe -I -S -B -X utf8 -c "<bootstrap>" <b64 request>` 다. 시작 코드는 패키지에서 import 할 수 있는 파일을 모두 한 번씩 메모리로 읽고 그 바이트로 해시를 잰다. 그다음 맨 앞에 둔 `sys.meta_path` 찾기 객체가 `remote_ci_monitor.*` 를 그 바이트에서 내준다. 패키지의 부모 폴더는 `sys.path` 에 들어가지 않고 바이트코드는 읽지도 쓰지도 않는다. 패키지 안에 컴파일된 파일이 있으면 종료 2 다 | 2026-12-16 에 오너가 정했다. §9 에서 받아들인 위험은 같은 사용자의 악성 프로그램이 UAC 를 누르기 전에 파일을 바꾸는 것이다. Codex 는 관리자가 관리하는 런타임을 권했지만 오너 결정에 따라 받아들이지 않았다. 1라운드 검토가 명세와 다른 Python 모듈을 문제 삼았다. 오너는 Python 모듈을 그대로 두고 SHA-256 확인을 더하기로 했다. 메인 세션이 본 이점은 기록 읽기, 작업 XML 만들기, 비교 같은 rcm 코드를 승격 안팎에서 함께 쓰는 것이다. 2라운드에 확인이 import 뒤에 돌아 바꿔치기를 막지 못한다는 지적(R2-1)이 나와 표준 라이브러리만 쓰는 부트스트랩으로 옮겼다 |
| 명세에 없음 | 승격 단계 안의 일은 결과가 셋이다(메인) | §4.5 「승격된 단계의 순서와 실패」: 처음 실패에서 멈추고 한 일과 못 한 일을 요약에 적고 종료 1 로 끝난다 | 승격 단계 안의 일은 하나하나 「바뀌지 않았음을 확인」, 「했음을 확인」, 「모름」 가운데 하나로 끝난다. 시작했지만 끝을 보지 못한 일은 `winapi.MayHaveHappened` 로 표시한다. 「모름」이면 `installed.json` 의 기록과 이미 쓴 파일을 남긴다 | 4라운드에 정했다. 「실패」와 「성공」 둘뿐이면 바꾸는 명령을 보낸 뒤 결과를 읽지 못한 경우를 어느 한쪽으로 몰아야 했다. 실패로 몰면 바뀐 기계를 두고 기록과 파일을 되돌렸고, 성공으로 몰면 하지 않은 일을 했다고 말했다. 모르면 모른다고 말하고 기록과 파일을 남겨야 다음 실행과 되돌리기가 이어 갈 수 있다 |
| 명세에 없음 | 바꾼 것을 적는 장부(메인) | 없음 | 바꾸는 일은 모두 `out.changed` 에 적힌다. 작업 등록·멈춤·시작, 규칙 만들기·지우기·받아들이기, 범주 바꾸기·되돌리기, 기록 쓰기, `worker_sid` 를 자기 것으로 적는 일, 재시작 표시가 그렇다. 부모의 파일 되돌리기와 `worker_sid` 거두기는 장부가 비어 있고 「모름」이 하나도 없을 때만 한다. 「nothing was changed」는 부모가 되돌린 결과를 본 뒤에만 찍는다. 승격 단계는 「the administrator step changed nothing」이라고 찍는다 | 5라운드에 정했다. 그전에는 되돌릴지를 사람이 읽는 `done` 목록으로 정했는데 작업 시작·멈춤, 규칙 받아들이기, 지운 뒤 읽기 실패가 그 목록에 들지 않았다. 그래서 기계를 바꿔 놓고 「nothing was changed」라 말하며 파일을 되돌리는 길이 여럿 있었다(5라운드 검토가 재현했다). 판정을 문구에서 떼어 장부 하나로 모았다 |
| 명세에 없음 | 기록한 망의 이름이 바뀌었을 때(메인) | §4.5: 되돌릴 때는 기록한 인터페이스 GUID 와 프로필 이름으로 찾고 범주가 아직 「바꾼 뒤 범주」일 때만 옛 범주로 돌린다 | 망 기록은 GUID 와 프로필 이름으로 알아본다(4라운드 H5). 기록한 망의 어댑터가 지금 다른 이름을 보이면 기록을 남기고 가벼운 실패(soft failure)로 친다 | 4라운드의 M1 이 3라운드 F4 의 일부를 뒤집었다. 3라운드는 범주를 이름보다 먼저 봤다. 범주가 「바꾼 뒤 범주」가 아니면 이름이 달라도 망을 그대로 두고 기록을 버렸다. GUID 가 같은 어댑터에 다른 이름이 보이면 rcm 이 바꾼 그 망인지 알 수 없다. 기록을 버리면 rcm 이 바꾼 망을 되돌릴 길이 사라지므로 기록을 두고 사용자에게 알린다 |
| 명세에 없음 | 망 범주의 의도 기록(메인) | §4.5: Private 으로 바꾼 뒤 GUID, 프로필 이름, 전후 범주를 `installed.json` 에 적는다. 의도를 먼저 적는 것은 방화벽 규칙의 「이미 있음」에만 있다 | Public 을 Private 으로 바꾸기 전에 `intent` 기록을 쓴다. 이 기록은 이번 실행이 스스로 바꾸고 확인했을 때만 `changed` 로 올라간다. 되돌릴 때나 보통 `rcm setup` 에서 Private 으로 읽힌 의도는 의도로 남기고 알린다. 되돌리기는 이를 가벼운 실패로 알리고 종료 1 로 끝나며 손으로 Public 으로 돌린 뒤 다시 되돌리라고 말한다. Public 으로 읽힌 의도는 버린다 | 7라운드와 8라운드에 정했다. 5·6라운드에는 Private 으로 읽힌 의도를 `changed` 로 올렸다. 7라운드가 되돌리기 쪽을 바꿨고 8라운드가 나머지 길을 바꿨다. 「지금 Private 이다」는 rcm 이 바꿨다는 증거가 아니다. 사용자가 손으로 Private 으로 바꿨을 수 있다. 그 의도를 `changed` 로 올리면 다음 되돌리기가 사용자의 망을 Public 으로 돌린다(7라운드 N6, 8라운드 R8-1 이 재현했다) |
| 명세에 없음 | 받아들인 방화벽 규칙과 중복 판정(메인) | §4.5 「이미 있음」: 같은 `-Name` 때문에 `New-NetFirewallRule` 이 실패하면 그 규칙을 읽고 속성이 같으면 받아들여 기록에 넣는다. 지우기 전에는 `Get-NetFirewallRule -Name` 으로 rcm 이 만든 것과 같은지 본다 | 받아들인 규칙은 `adopted` 로 적는다. 되돌리기는 만든 항목과 받아들인 항목 가운데 지금 규칙이 아직 맞는 것만 지운다. 중복은 메시지 글이 아니라 구조화된 오류 값(`FullyQualifiedErrorId`, HResult `-2147023673`, NativeErrorCode `AlreadyExists`)으로 알아보고 `winnet.Duplicate` 타입으로 돌려준다 | 진짜 오류 id 는 실기에서 확인한다. 글로 가르면 「already exists」가 든 다른 오류도 중복으로 읽혀 남의 규칙을 받아들일 수 있었다. 오류 글은 지역화되기도 한다 |
| 명세에 없음 | 승격 단계 잠금(메인) | §4.5: `installed.json` 은 기계 전체 뮤텍스 `Global\rcm-programdata` 를 읽고 고치고 바꾸는 동안만 쥔다. 30초 안에 못 쥐면 종료 1. §4.7: 설치기 전체 잠금은 `Global\rcm-installer-<사용자 SID>` 다 | 승격 단계 전체를 `Global\rcm-elevated-operation` 뮤텍스(20초)로 감싼다. 못 쥐면 종료 4 이고 요약을 쓰지 않는다 | 4라운드에 정했다. 승격 단계 둘이 겹쳐 돌면 서로의 기록과 작업을 읽고 바꾸는 사이에 끼어든다. `installed.json` 뮤텍스는 읽고 쓰는 동안만 쥐므로 단계 전체를 묶지 못한다 |
| 명세에 없음 | 부모의 설정 잠금과 늦은 되돌리기(메인) | 없음 | Windows 서버 역할이면 부모는 처음 쓸 때 설정 잠금을 쥔다. 이 잠금은 필수이고 기다리지 않는다. 부모는 UAC 를 기다리는 동안에도 잠금을 쥐고 되돌릴지 정할 때까지 놓지 않는다. 둘째 setup 은 「another setup is running … (nothing was written)」으로 거부된다. 파일마다 sha256 을 보고 되돌리는 것은 이 늦은 되돌리기뿐이다. 보통의 쓰기 실패 되돌리기는 전처럼 확인 없이 되돌린다 | 6라운드에 정했다. 옛 두 잠금 동작을 잠그던 시험은 고쳤다. 잠금을 UAC 앞에서 놓으면 그사이 다른 `rcm setup` 이 같은 파일을 쓰고 성공할 수 있다. 그 뒤 앞 실행이 거절되어 되돌리면 뒤 실행의 파일을 지웠다(6라운드 N2) |
| 명세에 없음 | 승격 단계의 종료 코드(메인) | §4.7: 본 스크립트의 해시가 다르면 아무것도 하지 않고 종료 1. §4.5: 설치기와 `rcm setup` 의 종료 코드 표는 바뀌지 않는다 | 0 은 성공이고 1 은 실패다. 요약을 쓰지 못한 경우도 1 이다. 2 는 잘못된 요청이나 패키지 안의 컴파일된 파일이다. 3 은 기록을 거부했고 아무것도 하지 않았다는 뜻이다(장부가 빔). 4 는 승격 단계 잠금을 거부당했거나 열 수 없다는 뜻이다 | 5라운드에 3 의 뜻을 좁히고 4 를 새로 만들었다. 부모의 `launch()` 는 4 를 잠금 문구로 바꾼다. 부모 쪽 문구는 잠금이 바쁜 경우와 열 수 없는 경우를 모두 덮는다. 잠금 거절을 「기록을 믿을 수 없다」(3)로 말하면 사용자가 원인을 잘못 안다. 3 은 장부가 비었을 때만 써서 「아무것도 하지 않았다」가 참일 때만 나오게 했다 |
| 명세와 다름 | coordinator-worker 는 설정 하나와 작업 하나다(WM39, 메인) | §4.5: coordinator-worker 역할은 작업 두 개를 등록한다. 맥의 서비스 둘과 같다 | 잡을 돌리는 레인 수 `lanes` 가 0 보다 큰 `server.toml` 하나와 부팅 작업 하나다. 부팅 작업은 지킴이를 `--role serve` 로 띄운다. 워커만 하는 역할은 바뀌지 않았다 | 서버 하나가 잡도 돌리므로(`lanes>0`) 작업 둘은 같은 포트와 같은 `data_dir` 를 두고 다툰다. 맥의 서비스 둘은 서버와 워커가 다른 설정을 쓰지만 coordinator-worker 의 워커는 서버 안 레인이다 |
| 명세와 다름 | 같은 이름의 작업을 바꾸는 조건(RC15, 메인) | §4.5: 작성자, 프로그램(rcm 의 `pythonw.exe` 와 지킴이), 계정이 rcm 의 것과 같고 인자(`--config` 등)만 다르면 rcm 의 작업으로 보고 바꿀 수 있다 | 다른 점이 프로그램 경로 하나뿐이고 두 인자 목록이 모두 (`-m`, 지킴이 모듈)로 시작할 때만 바꾼다. 그 밖에 같은 이름의 작업이 다르면 덮지 않는다. 종료 1 로 끝나며 `/End` 와 `/Delete` 줄을 찍는다. 작업 비교는 계정, 로그온, 권한, 프로그램(경로는 대소문자 무시), 인자(튜플 그대로), 시작 폴더(working directory), 트리거, 설정을 본다. 설정에는 Priority, RestartOnFailure 의 Count 와 Interval, RunOnlyIfIdle, RunOnlyIfNetworkAvailable, StartWhenAvailable, AllowStartOnDemand, Enabled, 배터리 설정, ExecutionTimeLimit 이 든다 | 4라운드에 비교를 넓혔고 바꾸기는 프로그램만 다를 때로 좁혔다. 인자만 다른 같은 이름의 작업은 다른 설정을 쓰는 rcm 서버일 수 있어서 덮지 않는다. 업그레이드로 Python 판 폴더가 바뀌는 경우는 프로그램만 다르므로 바꾼다. 명세 §4.5 는 4.9 의 옮기기와 업그레이드가 「인자만 다를 때」 예외를 쓴다고 적었다. PR9b 는 옮기기를 지을 때 이 좁힌 조건을 넓히지 말고 자기 승격 요청에 바꿀 작업을 따로 적어야 한다 |
| 명세와 다름 | 재시작과 포트를 바꿀 때의 규칙 순서(메인) | §4.5: 재시작은 `/End` 다음 `/Run` 이고 승격 없이 먼저 해 본다. 포트를 바꾸면 같은 승격 안에서 기록의 옛 규칙을 지우고 새 규칙을 만든다 | 설정의 `[server]` port 나 bind 가 달라졌거나 작업을 바꿨으면 재시작한다. 설정은 tomllib 로 읽고 읽을 수 없으면 재시작한다. `restart_pending`(작업 이름 목록)은 처음 바꾸기 전에 `installed.json` 에 쓴다. 멈춘 상태에서 도는 상태로 바뀌는 재시작을 본 뒤에야 지우고 실행이 아무것도 바꾸지 않았으면 거둔다. 새 규칙을 먼저 만들고 확인한다. 옛 TCP 규칙은 요청한 서버 작업이 도는 것을 본 뒤에야 치운다. 멈춤은 `/End` 뒤에 멈춘 상태를 읽었을 때만 센다. 장부에는 `/End` 가 받아들여지면 「asked the task X to stop」을, 멈춘 상태를 읽으면 「stopped the task X」를 적는다 | 6·7라운드 검토가 재현한 실패를 막는다. 재시작이 끝났는지 보지 않고 옛 규칙을 치우면 아직 옛 포트로 도는 서버가 규칙 없이 남았다. 재시작 요구를 작업 단계 안에서만 적으면 앞 단계에서 실패한 뒤 같은 설정으로 다시 실행할 때 요구를 잊었다. 설정을 글로 훑으면 `[[presets]]` 의 `port =` 를 서버 포트로 읽었다 |
| 명세와 다름 | `revert-wanted` 표시를 지우는 쪽(메인) | §4.7: `revert-wanted` 표시가 있으면 승격된 단계에서 되돌리고 표시를 지운다. §4.5: 승격된 쪽은 표시가 있으면 `installed.json` 과 지금 시스템을 다시 읽어 할 일을 정한다 | 승격된 되돌리기가 성공한 뒤 승격 없는 쪽이 표시를 지운다. 승격된 쪽은 표시를 참고로만 보고 `%ProgramData%\rcm\installed.json` 만 믿는다. `--revert-network` 와 `--role` 은 함께 쓸 수 없다(종료 2). 찍는 되돌리기 안내는 `rcm setup --revert-network` 다 | 표시는 `%LOCALAPPDATA%` 에 있어서 같은 사용자의 프로세스가 쓰고 지울 수 있다. 승격된 쪽이 그 파일을 믿거나 다루면 사용자 쪽 파일이 승격된 동작을 이끈다(§9 의 경계). 그래서 승격된 쪽은 보호된 `installed.json` 만 믿고 표시는 그것을 만든 쪽이 치운다 |
| 명세와 다름 | 범주를 물을 망을 고르는 법(메인) | §4.5: 메인이 쓸 LAN 인터페이스(4.6 에서 센 것)가 Public 이면 묻는다 | bind 주소로 고른다. 와일드카드 bind 면 기본 경로의 로컬 주소를 쓴다. 그 어댑터가 가상이나 터널(InterfaceType 24, 53, 131)이면 센 어댑터 가운데 Public 망에 있는 것이 정확히 하나일 때 그것을 쓴다. 명시한 bind 주소는 물러서지 않는다. 다른 Public 망은 한 줄로 이름만 말하고 묻지 않는다. 고르는 일은 도우미 `setup.server_interface` 하나가 맡고 계획하는 쪽과 실기 스크립트가 함께 쓴다 | 서버가 실제로 받는 인터페이스가 묻는 대상이어야 한다. 4.6 에서 센 인터페이스가 여럿이면 어느 것을 물을지 정할 수 없고, 서버와 상관없는 망을 Private 으로 바꾸게 된다. InterfaceType 24 는 소프트웨어 루프백, 53 은 가상, 131 은 터널이다 |
| 명세에 없음 | `installed.json` 의 검증과 더한 칸(메인) | §4.5: 기록의 규칙 이름은 와일드카드 없이 `rcm-tcp-<port>` 나 `rcm-mdns` 이고 `<port>` 는 1~65535 정수인지 본다(WM170). `ssh.admin_key` 의 꼴은 13.9 에 있다 | 더하기만 하는 칸 `restart_pending` 이 생겼고 판 번호(VERSION)는 그대로다. 모든 절과 항목을 검증한다. 망 전환은 Public→Private 만 받고 GUID, 상태, 규칙 이름, `ssh.admin_key` 칸도 본다. 꼴이 틀린 항목이 하나라도 있으면 기록 전체를 거부하고 파일을 고치지 않는다(종료 1). 기록을 읽을 수 없으면 범주 되돌리기를 미루고 표시를 남긴다 | 1~4라운드에는 낡거나 틀린 항목을 한 줄로 알리고 버렸다. 5라운드부터 기록 전체를 거부한다. 5라운드 검토가 꼴이 틀린 기록으로 rcm 이 만들지 않은 전환(Private→Public)을 되돌리게 만드는 길을 재현했다. 항목 하나를 버리고 나머지로 일하면 그 기록이 무엇을 뜻하는지 모르는 채 기계를 바꾼다 |
| 명세에 없음 | 승격 단계가 띄우는 프로세스의 환경(메인) | 없음 | 승격 단계가 띄우는 schtasks 와 powershell 에는 허용 목록으로 만든 환경만 준다. 값은 Windows API 에서 얻고 TEMP 와 TMP 는 Windows 폴더 아래를 쓴다. 시작 폴더는 시스템 폴더다 | ShellExecuteEx runas 로 뜬 프로세스는 사용자의 환경을 물려받는다. PATH, PSModulePath, TEMP 같은 값은 같은 사용자가 바꿀 수 있어서 승격된 schtasks 와 powershell 이 어디서 무엇을 읽을지 바꿀 수 있다(4라운드 검토 N2) |
| 명세에 없음 | 지킴이가 다시 띄우는 간격(메인) | §4.5: 서버 지킴이는 `rcm serve` 가 죽으면 10초 뒤 다시 띄운다(WM41). 워커 쪽은 적지 않았다 | 서버 지킴이는 늘 10초 뒤에 다시 띄운다. 워커는 늘어나는 간격을 그대로 쓴다 | 명세와 맞는다. 서버도 간격이 늘어나기를 기대하던 옛 지킴이 시험은 10초 규칙으로 바꿨고 워커 간격 시험을 새로 더했다 |
| 명세와 다름 | `_refuse_same_destination` 이 POSIX 에서도 돈다(메인) | §9: Windows 갈래가 POSIX 동작을 바꾸는 위험은 POSIX 시험 전체 초록과 `IS_WINDOWS` 안에만 둔 갈래로 막는다(WM7·WM24·WM31) | 설정 파일과 서비스 파일이 같은 경로면 거부하는 검사가 POSIX 를 포함한 모든 플랫폼에서 돈다. POSIX 동작이 바뀐 것으로 기록했다. POSIX 시험은 `tests/test_m17_pr7_round5_posix.py` 에 따로 두었고 CHANGELOG 와 usage 문서가 이 사실을 적는다 | 데이터를 잃지 않게 막는 검사다. 시험 파일을 따로 둔 것은 `tests/test_setup.py` 를 Windows 에서 모을 수 없어서다 |
| 명세에 없음 | 토큰 안내의 따옴표(메인) | 없음 | Windows 의 토큰 안내 문구는 PowerShell 의 따옴표 규칙을 쓴다 | Windows 사용자는 안내를 PowerShell 에 붙여 넣는다. POSIX 의 `shlex.quote` 따옴표는 PowerShell 에서 다르게 읽힌다(4라운드 검토) |
| 명세에 없음 | 실기 스크립트 `scripts/acceptance/m17_pr7_live.sh`(메인) | 없음 | 망을 이 실행이 바꿨다고 보려면 세 가지가 맞아야 한다. 읽을 수 있는 스냅숏 둘, setup 종료 0, 계획한 GUID 와 이름에 맞는 새 `changed` 기록 정확히 하나다. 작업은 저장해 둔 정의와 새로 다시 읽은 정의가 같을 때만 지운다. 이때 설정 경로는 대소문자와 빗금 방향을 무시하고 견준다. WM40 은 부팅 시각을 견준다. `M17_SSH_CMD`(기본 `ssh`)로 Git Bash 의 `/usr/bin/ssh` 앞에 가짜 ssh 를 둘 수 있다. 진짜 기계에서는 아직 한 번도 돌리지 않았다 | 설정 경로 비교는 6라운드 고칠 목록이 정한 「설정 경로가 정확히 같다」에서 벗어났다. 진짜 작업 스케줄러나 setup 이 대소문자를 고칠 수 있어서다. 다른 폴더는 여전히 다른 것으로 본다. 파싱한 정의의 나머지는 등록과 제거 사이에 통째로 같아야 한다 |

PR8 에는 두 가지를 넘긴다. 하나는 4라운드 검토 M14 로, `rcm doctor` 가 PR7 의 서비스 모듈을 거쳐 서버 작업을 읽는 일이다. 다른 하나는 은퇴할 때 `revert-wanted` 표시를 쓰는 일이다. 이때 PR8 은 PR7 이 찍는 `rcm setup --revert-network` 문자열을 그대로 쓴다.

13.9 의 약속 가운데 Windows `rcm setup --role coordinator` 와 `coordinator-worker` 는 PR7 이 열었다. 두 역할은 이제 Windows 에서 UAC 단계를 거쳐 돌고 WM39 에서 WM45 까지의 시험이 이를 확인한다. PR4 가 두었던 거부(13.5 의 F9)는 없어졌다. 설치기(PR9b)는 같은 승격 모듈을 부른다. 13.5 가 남긴 시험 빚도 갚았다. 진짜 서버를 살려 둔 채 끝나던 `test_wm10` 시험은 PR7 에서 `finally` 로 서버를 정리한다.

실기로 미룬 것도 있다. UAC 와 부팅 등록, 로그인 없이 재부팅하는 WM40 은 실기에서 본다. 따로 둔 신원으로 운영 ACL 을 보는 WM185 도 같다. 진짜 작업 스케줄러에 XML 을 등록했다가 다시 읽었을 때 비교의 기본값과 맞는지, 진짜 중복 규칙의 오류 id, 방화벽 주소 필터 `Any` 도 실기에서 확인한다. 진짜로 Public 을 Private 으로 바꾸는 일과 그 기록, 실기 스크립트의 대화형 WM44·WM90 부분도 남았다. 작업 조회가 실패한 뒤 다시 시도하는 재시작과 진짜로 쥔 잠금 옆에서 찍히는 종료 4 문구도 실기 몫이다.

이 PC 의 Windows 에서 PR7 과 상관없이 실패하는 시험이 있다. `test_examples` 7 개, `test_shell_pipefail` 1 개, `test_docs_m5p` 와 `test_docs_m5u` 각 1 개, `nw134` 다. `nw134` 는 PR9b 가 고친다. 뒤의 셋은 13.10 에도 적혀 있다. `test_examples` 와 `test_shell_pipefail` 은 bash 래퍼를 이 PC 의 셸에서 돌리는 시험이고 PR7 의 바탕과 머리에서 같은 시험이 똑같이 실패한다.

### 13.16 PR8 (`feat/win-first-main-and-handover`, 머리 `ebaf7e7e`)

통합 브랜치에는 `63aa3991` 로 합쳤다. 바탕 뒤로 통합 브랜치에 들어온 것은 13.15 문서뿐이어서 충돌은 없었다. 짓는 쪽(build-lead) 단계 하나(P2-1, 머리 `5c52c96c`)에서 처음 지었고 2라운드에서 8라운드까지(P2-2 에서 P2-8) 고쳤다. 라운드마다 Sonnet 이 격리 검토를 했고 Codex GPT-6.3-Astra(high)도 읽기 전용 스냅숏에서 검토했다. Codex 는 메모리 안에서 재현한 결과를 함께 냈다. 1라운드 검토는 두 가지를 찾았다. 메인 교체에서 넘겨받는 Windows 컴퓨터와 은퇴하는 Windows 메인이 대화형이 아닌 작업에서 PR7 의 승격 단계(UAC)에 닿았고 넘겨받는 쪽에는 방화벽 규칙이 없었다. 이 일은 2026-12-20 에 오너에게 갔고 결정 D1 과 D2 가 나왔다. 2라운드에서 4라운드까지 Codex 는 높음 등급 지적을 여럿 냈다. 새 메인이 일을 시작할 때와 합치기로 은퇴할 때와 시작하면서 은퇴할 때 여전히 승격 단계에 닿는 길이 있었다. 낡았거나 꺼진 작업을 준비된 것으로 셌고 등록 트리거가 대기 작업을 띄웠으며 되돌리기와 복구가 서로 경합했다. Sonnet 은 4라운드에서 지적이 없었고 5라운드에서 8라운드까지도 매번 없었다. Codex 의 지적은 라운드마다 줄고 좁아졌으며 대부분 앞 라운드가 쓴 코드 안에 있었다. 9라운드(`f089dc0b`)에서는 두 쪽 모두 높음 등급과 중간 등급 지적을 내지 않았다. 남은 낮음 등급 하나는 봉인(seal)을 설명하는 문구였고 메인 세션이 `ebaf7e7e` 에서 고쳤다. 합친 뒤 Windows 에서 `tests/test_mutcheck_anchors.py`, `tests/test_m17_pr8_*.py`, `tests/test_m17_pr7_*.py`, `tests/test_docs_m17_pr8.py` 를 `-n 6` 으로 돌렸다. 실패는 PR7 시험 `test_wm185_the_real_list_names_nobody_else_who_writes` 하나였다. 이 시험은 혼자 돌리면 세 번 모두 통과했으므로 병렬로 돌릴 때만 흔들린다. 라운드마다 시험 실패를 그 라운드의 바탕과 견줬다. Windows 의 실패 18 개(`test_e2e_handover` 11, `test_handover_retire` 3, `test_coordinators_merge` 3, `test_coordinators_start` 1)와 WSL 의 기준 실패(12 개와 `nw134`)는 바탕과 머리에서 같았다. 「오너」라고 적은 것은 오너가 정했고 「메인」이라고 적은 것은 메인 세션이 정했다.

| 표시 | 무엇 | 명세 | 만든 것 | 이유 |
|---|---|---|---|---|
| 명세와 다름 | Windows 가 끼는 메인 교체(D1, 오너) | §4.6, WM50–53: 넘겨받는 쪽과 은퇴하는 메인이 메인 교체 때 작업을 등록하고 지운다(PR7 의 승격 단계) | Windows 에서는 메인 교체 때도, 합치기로 은퇴할 때도 승격 단계와 `register_service`, `remove_service` 를 부르지 않는다. 승격하는 설치 단계가 미리 준비한다. 코디네이터의 `rcm setup` 은 대기 워커 작업을 등록한다. `rcm setup --prepare main\|worker` 는 대기 서버 작업이나 대기 워커 작업과 함께 Private·Domain 방화벽 규칙(TCP `rcm-tcp-<port>`, `rcm-mdns`)을 등록한다. 메인 교체는 그 작업을 `/Run` 하고 `/End` 할 뿐이다 | 2026-12-20 에 오너가 정했다. 사람 없이 도는 메인 교체는 UAC 에 답할 수 없다 |
| 명세에 없음 | `rcm setup --prepare main\|worker`(오너, 메인) | 없음 | `--port`, `--config`, `--yes` 만 받는다. 설정 파일과 서비스 파일은 쓰지 않는다. 같은 승격 흐름에 새로 더한 칸 `elevated.Request.prepare` 를 보내고 두 번째 길은 두지 않았다. PR7 의 서버 setup 처럼 UAC 를 기다리는 동안 설정 잠금을 쥔다. 이미 있는 대기 작업이 같은 것으로 판정되면(`keeper_twins`) 보통 setup 도, 승격된 쪽의 비교도 받아들인다. 로컬 주소로 제한된 규칙이 이미 있으면 「이미 있음」이 아니라 충돌이다 | D1 은 설치 때 준비하라고 정했지만 이미 설치한 컴퓨터를 준비할 길이 없었다. 전체 setup 을 다시 돌리지 않고 승격 한 번으로 준비만 하게 했다. 두 번째 승격 길을 만들면 PR7 의 보장(해시 확인, 장부, 잠금)을 다시 지어야 하므로 같은 흐름에 칸을 더했다 |
| 명세에 없음 | 대기 작업(메인) | 없음 | 대기 작업에는 등록 트리거가 없다. 대기 작업의 지킴이(`--standby`)는 상태 폴더에 활성 표시 `standby-active-<role>` 가 있을 때만 자식을 띄운다. 이 표시에는 설정이 적혀 있다. 메인 교체는 `/Run` 바로 앞에 이 표시를 쓰고(`install.start_prepared_task`) 되돌리기는 `/End` 앞에 지운다. 지킴이는 자식을 띄울 때마다 그 전에 활성 표시와 떠남 표시를 다시 본다 | 2라운드에 Codex 가 찾았다. RegistrationTrigger 가 `/Create` 때와 부팅 때 작업을 띄워서 이미 있던 낡은 `server.toml` 이나 `worker.toml` 로 돌았다. 설정 파일이 있다는 것은 돌리라는 지시가 아니다 |
| 명세에 없음 | 떠남 표시 `standby-left-<role>`(메인) | 없음 | 컴퓨터가 워커 역할을 떠날 때 쓴다. 다시 메인이 되는 은퇴한 메인, 일을 시작하는 합쳐진 코디네이터, 옛 설정을 되살리기 전의 실패한 합치기가 그렇다. 표시에는 설정이 적혀 있다. 읽을 수 없으면 떠난 것으로 본다(닫힌 쪽으로 실패). 같은 설정일 때만 지우고 지우는 쪽은 `rcm setup`(워커 역할), 워커 설치기, `activate` 셋이다. coordinator-worker 의 setup 은 지우지 않는다. 실패한 합치기에서 표시를 쓰지 못하면 되살리기 전에 들어온 `worker.toml` 을 `worker.toml.merge-failed-<hid>` 로 옮기고 되살린 것을 확인한 뒤 지운다. 그 옮기기마저 실패하면 새 설정이 다음 부팅 때 시작할 수 있다고 로그에 적는다 | 은퇴한 메인이 다시 메인이 되면 옛 워커 작업은 다음 교체에 쓰려고 지우지 않고 남긴다(D1). 남긴 보통 지킴이는 부팅 때 옛 `worker.toml` 로 워커를 다시 띄우므로 그 설정을 떠났다는 표시가 있어야 한다. 표시를 읽지 못할 때 워커를 띄우면 메인과 워커가 한 컴퓨터에서 같이 돌 수 있어 닫힌 쪽을 골랐다(3라운드 X4). 다른 설정의 표시를 지우던 길은 6라운드 검토가 재현했다 |
| 명세에 없음 | 준비됐다고 보는 조건(메인) | 없음 | 지금 등록된 작업의 XML 을 PR7 의 `task_differences` 로 견주고 보통 작업과 대기 작업의 차이만 허용한다. 꺼져 있거나, 동작이 더 있거나, Python 이 다르거나, 설정이 다르면 준비되지 않은 것이다. 방화벽 규칙은 `-PolicyStore ActiveStore`(실제로 적용되는 정책)에서 바로 읽어 `elevated.rule_differences` 로 견준다. LocalAddress 와 RemoteAddress 는 Any 여야 한다. 고른 포트는 활성화 바로 앞에 다시 확인한다. `installed.json` 의 꼴은 바꾸지 않았다(`prepared` 절이 없다) | 2·3라운드에서 기록만 보거나 영구 저장소만 보면 없거나 꺼졌거나 다른 정책에 덮인 규칙도 받아들인다는 것이 드러났다 |
| 명세에 없음 | 준비되지 않았을 때의 거절 코드(오너, 문구는 메인) | 없음 | 넘겨받는 쪽을 확인하는 단계는 `target_windows_not_prepared` 로 거절한다. `handover_not_prepared` 는 제안(offer) 때 409 로 거절하고 은퇴를 커밋하기 전에 한 번 더 거절한다. 코드마다 이유와 정확한 명령(`core.setup.prepare_command`)을 싣는다. 포트나 설정이 기본값이 아니면 `--port`·`--config` 를 붙인다. 확정(confirm) 때 받은 `handover_not_prepared` 는 짝 거절 MAC(paired reject-MAC)으로 인증됐을 때만(`reject_verified`) 커밋 전의 분명한 거절로 본다. 이 코드를 거절 MAC 목록에 더했고 PLAN.md 와 `docs/m5tc-workplan.md` 를 고쳤다. 그러면 옛 메인은 자기 잠금을 쥔 채 메인 교체를 취소하고 넘겨받는 쪽은 되돌린다 | D1 은 준비가 안 된 Windows 를 거절하고 돌릴 명령을 함께 보이라고 정했다. 확정 때의 거절을 인증 없이 믿으면 가짜 응답 하나로 이미 은퇴한 메인 교체를 되돌릴 수 있다(3라운드 Codex F2) |
| 명세와 다름 | 은퇴한 Windows 메인의 서버 작업(D2, 오너) | WM51: 은퇴할 때 Windows 의 `rcm-server` 작업을 지운다 | 은퇴한 Windows 메인은 서버 작업을 그대로 두고 은퇴 모드로 돈다. 메인 교체는 이 작업을 지우지 않는다. 넘겨받는 쪽의 준비된 작업도 되돌릴 때 멈추기만 하고 지우지 않는다. 시험 하나가 이 동작을 고정한다 | 2026-12-20 에 오너가 정했다(M13 의 약속 O: 은퇴한 메인은 서버를 은퇴 모드로 계속 돌린다) |
| 명세와 다름 | `revert-wanted` 표시와 문구(메인) | §4.5 · §4.6 · WM99: 은퇴 때 규칙과 범주를 바꾸지 않고 `revert-wanted` 표시를 쓴다. 은퇴 결과와 `rcm doctor` 가 되돌리지 않았다고 말하고 승격 명령을 보인다 | 표시는 설정 폴더가 아니라 상태 폴더에 두는 빈 파일이다. 은퇴가 확정된 뒤, 워커 작업이 시작하기 전에 쓴다. 복구 길(`pre_serve`, `retire_on_start`, cleanup, merge)마다 표시를 고쳐 두지만 사용자가 지운 뒤에는 다시 쓰지 않는다. `rcm setup --revert-network` 는 표시를 지우기 전에 완료 기록(`revert-done`)을 남기고 그 기록이 실패하면 종료 1 이다. 은퇴 로그는 늘 `rcm setup --revert-network` 와 망 설정이 그대로라는 문장을 찍는다. 이 컴퓨터가 다시 메인이 되면 낡은 안내를 지운다. 어느 길로 일을 시작하든, undo 로 돌아오든 같다 | 1라운드 검토가 실패와 재시작 경로에서 표시가 빠지고 명령이 안 보이는 길을 찾았다(C1, C3). 3라운드는 사용자가 되돌린 뒤 표시가 다시 생기는 길과 다시 메인이 된 컴퓨터에 낡은 알림이 남는 길을 재현했다. 알림이 남으면 doctor 가 지금 메인에 필요한 규칙을 지우라고 권한다 |
| 명세와 다름 | Windows 의 첫 메인 판정(§4.6 의 세 조건, 메인) | §4.6(결정 780): 찾기가 오류 없이 끝났고, 센 인터페이스가 모두 Private 이나 Domain 이며 질의를 보낸 인터페이스이고, 프로필마다 방화벽이 유니캐스트 응답을 막지 않는다. 조회는 `InterfaceGuid` 로 묶고 UTF-8 파일로 읽는다. 셋이 다 맞지 않으면 `windows_unsure` 로 묻고 기본 답은 「이 컴퓨터를 메인으로」다 | 실제로 질의를 보낸 인터페이스만 센다. 켜진 인터페이스 목록과 PowerShell 행을 양쪽으로 견주고 켜짐과 꺼짐이 어긋나거나 행이 빠지면 믿을 수 없다고 본다. 숨은 어댑터도 읽는다. 어댑터, IP 구성, 프로필은 각각 한 번씩 맞아야 한다(InterfaceIndex 로 묶고 guid 를 함께 싣는다). 프로필 수와 범주가 서로 맞아야 한다. 방화벽 프로필 행이 겹치면 믿을 수 없다. null 은 PowerShell 을 거쳐도 null 로 남긴다. 목록이 없으면 빈 목록이 아니라 읽을 수 없는 것이다. 차단 규칙은 질의 소켓의 로컬 포트로 판단하고 5353 예외를 둔다. 링크 로컬 어댑터도 센다. 등록된 rcm 지킴이 작업이 하나라도 있거나 작업 목록을 읽을 수 없으면 자동으로 메인이 되지 않는다. 지킴이 작업은 Exec 동작을 모두 보고 XML 이 일부만 있으면 읽을 수 없는 것으로 친다. 망 스크립트는 JSON 을 stdout 으로 찍고 임시 파일을 쓰지 않는다. 제3자 방화벽은 SecurityCenter2 에 다른 이름의 제품이 하나라도 있으면 판단 불가(unsure)다. Cygwin 과 msys 는 이 판정에서 Windows 가 아니다. 판단 불가면 coordinator-worker 를 기본 답으로 두고 묻는다. 터미널이 없으면 종료 2 그대로다 | 1라운드부터 4라운드까지 Codex 가 매번 질문 없이 메인이 되는 길(fail-open)을 재현했다. 보내지 못한 질의를 물어본 것으로 세거나, 빠진 목록을 빈 목록으로 읽거나, 어긋난 행을 넘기면 다른 메인이 있는 망에서 메인이 둘 생긴다. `InterfaceGuid` 는 세 cmdlet 에 모두 있지 않아 `InterfaceIndex` 로 묶었고 임시 파일은 정리와 경합을 없애려고 버렸다 |
| 명세에 없음 | 메인 교체가 실패할 때의 안전(메인) | 없음 | 서비스 단계에서 바깥으로 나가는 스케줄러 호출과 서비스 호출은 모두 엄격한 시간 제한과 취소 지점을 둔다. 되돌리기는 서비스 스레드가 끝나기를 기다리고 끝날 때까지 실행 잠금과 실행 기록을 쥔다. 그래서 버려진 스레드가 남지 않는다. 되돌리기는 먼저 들어온 `server.toml` 이 쓰이지 않게 빼낸다. 그다음 멈춤을 확인해야 한다. 작업 등록이 사라진 것은 확인된 멈춤으로 치지 않는다. 멈추는 작업은 그 역할과 설정에 맞는 rcm 자신의 작업뿐이고(`end_owned_task`), 아니면 TaskConflict 다. 데이터는 그 뒤에 옮긴다. 되살리기는 다시 돌려도 안전하다. 단계마다 진행을 적고(`rb_done`) 들어온 것으로 증명되지 않은 경로는 옮기지 않는다. `.before-<id>` 가 남아 있는 동안에는 `before` 단계를 끝났다고 적지 않는다. 확정을 보냈을 수 있는 시점부터는 파괴적인 되돌리기를 하지 않는다. 그 경계는 보내기 전에 쓴다. 이미 은퇴한 메인 교체에 확정이 다시 오면 있던 증명을 돌려준다. 들어온 표시 없이 다시 이어 가는 커밋은 증거가 있을 때만 끝낸다. 증거는 `proof_written`, 또는 새 서버의 DB 를 조회 전용으로 읽어 찾은 이 id 의 `handover_done` 이다. 증거가 없으면 멈추고 기록을 남긴다 | 2라운드에서 8라운드까지 Codex 가 낸 지적에서 나왔다. 실패한 교체가 메인 둘이나 잡 손실로 끝나지 않게 하는 것이 목적이다. 스레드를 버리는 설계는 되돌린 뒤 늦게 작업을 띄웠고(3라운드), 되돌리기를 다시 돌리면 이미 되살린 DB 를 치웠다(3라운드) |
| 명세에 없음 | 넘겨받는 Windows 컴퓨터의 파일 이름(메인) | 없음 | 새 거절 코드 `target_file_names` 를 확인 단계에서 보고 놓기 전에 한 번 더 본다. 확인 단계는 내려받기와 봉인보다 앞이다. 거절하는 이름은 넷이다. 드라이브가 붙은 이름이나 절대 이름, staging 밖으로 풀리는 이름, 모든 이름 공간(파일, ssh, 릴리스 비밀, 저장소 토큰, includes)을 통틀어 Windows 규칙으로 겹치는 이름, 메인 교체 제어 파일의 이름과 겹치는 이름이다. 제어 파일은 `handover-in.json`, `handed-over.json`, `pair.key`, `rcm.sqlite3` 와 그 곁 파일, `pair.key.tmp-*`, `.handover-*` 다. 두 이름은 casefold 키나 글자별 대문자 키가 같으면 같다고 본다. 지나치게 거절하는 쪽은 안전하다. 계획 응답 `GET /worker/handover/plan` 에 `names` = {ssh, secrets, creds, includes} 를 더했다. 이름만 담고 내용은 담지 않는다. 이 칸이 없으면 이름이 없는 것으로 보므로 옛 메인을 거절하지 않는다. 이 칸은 `docs/m9-workplan.md` 와 PLAN.md 에 없어서 여기 적는다. 마지막 동기화는 키가 새 이름과 맞는 낡은 manifest 항목을 `samefile` 이 다른 파일이라고 답할 때만 지운다. `samefile` 이 판단하지 못하면 동기화를 멈추고 되돌린다. 이 일은 봉인 뒤, DB 를 가져오거나 무엇이든 놓기 전에 일어난다 | Windows 는 대소문자를 가리지 않으므로 리눅스나 맥에서 서로 다른 두 이름이 한 파일이 된다. 하나가 다른 하나를 덮고, 옛 메인이 은퇴 정리로 원본을 지우면 잡 결과가 사라진다(4라운드 H4). 드라이브가 붙은 이름은 Windows 의 경로 합치기에서 staging 앞부분을 버린다. 교체가 쓰는 제어 파일을 덮으면 확정 전에 서버가 시작할 수 있다(6라운드). 두 키 가운데 하나라도 같으면 같다고 보는 것은 Windows 의 비교와 정확히 같은 키를 Python 으로 만들 수 없어서다. 더 거절하는 쪽은 안전하고 마지막 동기화는 `samefile` 이 정한다 |
| 명세에 없음 | staging 폴더를 남이 못 보게 하기(메인) | 없음 | chmod 하기 전에 staging 폴더를 확인한다. 놓을 경로의 조상 폴더마다 링크나 재분석 지점인지 본다. 폴더는 첫 바이트부터 남이 못 본다. Windows 는 `winfiles` 를 쓰고 POSIX 는 0700 이다. POSIX 쪽 변경은 일부러 둔 것이고 CHANGELOG 에 적었다. 가져오기를 이어 갈 때마다 다시 확인한다. 임시 내려받기 파일은 복사하는 트리 밖인 `<staging>/.rcm-part/<random>.dl` 에 두고 배타적으로 만든다 | 옮기는 파일에는 비밀(SSH 키, 릴리스 비밀, 저장소 토큰)이 있다. 1라운드 B3 이 처음 만든 폴더만 비공개이고 이어 받기와 이미 있던 폴더는 확인하지 않는 길을 찾았다. 3라운드는 중첩된 링크를 따라 바깥에 쓰는 길을, 4라운드는 `.rcm-part` 라는 진짜 파일과 부딪히는 길을 재현했다 |
| 명세에 없음 | Windows 의 합치기(`/api/merge` 은퇴, 메인) | 없음 | 메인 교체와 같은 준비된 워커 활성화와 거절을 쓴다. 레인 수는 1 이상이고 `revert-wanted` 표시와 로그도 같다. 마지막 빈 큐 확인과, 새로 받아들이기를 막는 MERGING 행(`closing`)을 쓰는 일은 한 트랜잭션이다. 자동 합치기도 같다. 틱이나 두 번째 두드림(knock)은 살아 있는 참여(join)가 가진 closing 행을 다시 열지 않는다. 옛 워커가 도는지 모르면 합치기를 거부한다. Running 만 도는 것으로 보고 Ready 와 Disabled 만 멈춘 것으로 본다. 옛 워커는 그 설정이 되살아난 것을 확인한 뒤에만 다시 켠다 | `/api/merge` 의 은퇴도 메인 교체와 같은 은퇴이므로 D1 을 따른다. 2라운드가 합치기 은퇴가 아직 승격 단계를 부르는 길을 찾았다. 3라운드는 빈 큐를 확인한 뒤 은퇴 표시를 쓰기 전에 들어온 잡이 은퇴한 쪽에 남는 길을, 4라운드는 두 번째 노크가 닫은 문을 다시 여는 길을 재현했다. 앞의 경합은 바탕에도 있었고 Windows 의 준비 확인이 그 틈을 넓혔다 |
| 명세와 다름 | `rcm doctor`(메인) | §4.5 · PR7 4라운드 M14: `rcm doctor` 는 Windows 서버 작업을 PR7 의 서비스 모듈로 읽고 없거나 꺼졌거나 경로가 다르면 알린다. WM99: 은퇴 뒤 되돌리지 않았다고 말하고 승격 명령을 보인다 | Windows 작업 행의 역할은 엄격한 지킴이 줄(역할과 설정)에서 읽는다. 남의 작업은 프로그램과 인자를 찍지 않는다. 스케줄러 상태를 모르면 ok 가 아니라 모름이다. 인자 없는 doctor 는 작업 행을 판정하기 전에 서버 설정을 찾는다. 은퇴한 Windows 메인의 워커 쪽에서는 준비된 작업이 없거나 다르면 `worker task` 행이 준비 명령과 함께 나온다. 은퇴한 서버 설정(그 `data_dir` 에 `handed-over.json` 이 있다)이 워커 설정 옆에 있으면 서버 역할로 보지 않는다. 모든 플랫폼에서 그렇게 하기로 정했고 POSIX 시험과 CHANGELOG 가 있다. Windows 에서는 역할 선택이 모호하게 남아도 망 되돌리기 안내를 보인다 | 1라운드 검토(D-1 에서 D-5)가 서버 작업을 워커로 읽는 길, 은퇴 뒤 설정이 둘이라 역할을 못 고르는 길, 남의 작업 인자를 찍는 길, 읽지 못한 상태를 ok 로 말하는 길을 찾았다. 남의 작업 인자에는 토큰이 들어 있을 수 있다. 은퇴한 서버 설정을 역할에서 빼는 것은 POSIX 에서도 맞는 동작이어서 모든 플랫폼에 두기로 2라운드에 정했다 |
| 명세와 다름 | 실기 스크립트 `scripts/acceptance/m17_pr8_live.sh`(메인) | §6 · §7: 실기 행(WM46, WM50–WM53)은 마지막 실기에서 돌리고 PR 은 그 스크립트를 쓴다. WM46 의 기대는 판정만 읽는다 | WM46 은 `rcm setup` 이 읽기만 하는 판정을 돌린다. 진짜 찾기와 역할 판정과 `M17_PORT` 의 포트 확인이 든다. `M17_PORT` 는 10진수로 바꿔 읽고 8787 은 어떻게 적든 거부한다. 바인드 결과를 모르면 모름으로 둔다. 이미 있는 코디네이터를 거르는 setup 의 확인(`coordinator_here`)을 그대로 쓰고 `M17_EXPECT=main\|unsure\|found` 를 받는다. WM50–53 단계는 `--prepare` 명령과 거절을 이름으로 적는다. 진짜 기계에서는 아직 한 번도 돌리지 않았다 | 판정만 읽으면 실기가 setup 이 실제로 내리는 결정을 확인하지 못한다(1라운드 E2). 포트는 `08787` 처럼 적어도 정수로 바꾸면 8787 이 되므로 문자열 비교로는 운영 포트를 막지 못했다(2라운드) |
| 명세와 다름 | `retired._Server` 의 바인드와 변이 이름(메인) | §4.1: Windows 서버는 8787 을 배타로 바인드한다(`SO_EXCLUSIVEADDRUSE`). 은퇴한 서버의 리다이렉트 서버는 적지 않았다. 변이 이름은 §7.1 에 없다 | `retired._Server` 는 Windows 에서 독점으로 바인드한다. 변이 `m8-config-flag-is-not-server-toml` 의 이름을 `m8-every-computer-counts-as-a-coordinator` 로 바꿨다. 옛 이름을 적은 §13 의 줄은 이보다 앞 절에 있다 | 은퇴한 서버도 같은 포트를 쥐므로 다른 프로세스가 같은 포트를 나눠 쓰지 못하게 4.1 과 같은 규칙을 썼다(PR4 가 넘긴 일). 변이는 PR8 이 바꾼 코드에서 뜻이 바뀌어 이름을 그 동작에 맞췄다 |

엣지 감사로 넘긴 것이 있다. PR8 에서 고치지 않았고 바탕에 이미 있었거나 아주 드물게 일어난다. Codex F8 은 들어온 `server.toml` 을 쓴 뒤 `placed` 를 저장하기 전(5단계)에 죽는 경우다. Codex F12 는 확정이 겹친 뒤 증명을 읽을 수 없을 때 인증되지 않은 `409 no_handover` 를 받는 경우다. 이 응답을 인증하려면 1.0.x 서버와 주고받는 형식을 바꿔야 한다. POSIX 에서는 `install.py` 가 실패한 멈춤 명령을 무시하고 `become.py` 가 지우기 예외를 삼킨다. 둘 다 바탕에 있던 동작이다. 5라운드 검토의 R5-L4 는 `proof_written` 저장이 실패하고 프로세스가 죽는 경우다. 실행 기록이 걸린 채 남지만 안전하고 6라운드의 G4(새 서버 DB 의 `handover_done` 을 증거로 읽기)가 대부분을 덮는다. 짓는 쪽 메모에 있던 1라운드 B2 의 서비스 스레드 설계(시간이 지나면 스레드를 버림)는 다른 설계로 바뀌어 남은 일이 없다. 준비 상태를 보이는 doctor 행도 이제 있다.

실기로 미룬 것도 있다. 먼저 승격 없이 ActiveStore 의 규칙을 포트, 주소, 프로그램 필터와 함께 읽는 일이다. 준비된 PC 에서 `winnet.Real().active_firewall_rule('rcm-tcp-<port>')` 가 `firewall_rule` 과 같아야 한다. 읽을 수 없으면 Windows 메인 교체는 모두 거절된다(닫힌 쪽으로 실패). 진짜 망에서 돌리는 WM46, 이 PC 와 두 기계로 하는 WM50–WM53 메인 교체도 실기에서 본다. 대기 작업이 재부팅 때 어떻게 도는지도 실기 몫이다. 부팅 트리거가 지킴이를 띄운 뒤 활성 표시가 없을 때 지킴이가 그대로 끝나는지 본다. 마지막으로 바탕에서 Windows 와 WSL 모두 대조 시험이 실패하는 변이 넷은 POSIX 호스트의 `rcm-ci` 로 증명한다. `m9-join-service-left-up`, `m9-retired-service-back-after-failed-restore`, `m9-retired-service-needs-the-marker`, `m9-includes-share-a-name` 이다.

커밋 `caa9317a` 의 제목은 76자여서 한도 72자를 넘는다. 개발하는 동안에는 히스토리를 다시 쓰지 않으므로 고치지 않았다. `e9101fe6` 의 본문에는 오타가 하나 있다.

### 13.17 물결 3 확인과 CI 고침(`5e9ca18f` · `a3f8125d` · `5cb36512`)

PR8 을 합친 뒤 통합 브랜치에서 GitHub 의 `ci.yml` 을 돌렸고 dev 와 실패를 견줬다. 통합 브랜치에서만 깨지는 것을 세 갈래로 고쳤다. 맥미니의 `rcm-ci` 는 오너가 멈춰 두어서 이 확인에 넣지 않았다. 「메인」이라고 적은 것은 메인 세션이 정했다.

| 표시 | 무엇 | 만든 것 | 이유 |
|---|---|---|---|
| 명세에 없음 | 지킴이의 떠남 표시(메인) | `worker_keeper.is_left` 는 상태 폴더 경로에서 `FileNotFoundError` 나 `NotADirectoryError` 가 나면 표시가 없는 것으로 본다. 읽을 수 없는 표시는 여전히 떠난 것으로 본다 | 상태 폴더 자리에 파일이 있으면 표시는 있을 수 없다. 이것을 떠남으로 보면 워커가 영영 뜨지 않았다 |
| 명세에 없음 | 시험 고침(메인) | 합치기 목록 시험의 노크가 승인 없이 `KnockStop` 으로 끝난다. Rust 의 `rq32` 시험은 `#[cfg(unix)]` 에서만 돈다. 웹 보드 덩어리의 카드 수는 CSP 가 버리는 `style=` 대신 `data-n` 으로 싣고 넣은 뒤에 `--n` 을 준다. 변이 `win-rollback-without-the-config-lock` 의 닻을 들여쓰기에 맞췄다. `test_win_snapshot` 은 git 2.56 의 문구와 저장소 안에서 도는 경우를, `test_m17_pr8_round7` 의 K5 는 APFS 처럼 이름을 접는 파일 시스템을 건너뛴다 | Linux 와 macOS 의 `ci.yml` 에서만 깨지던 시험이다. 웹 고침은 실제 화면에서 덩어리 폭이 0 이 되던 결함이었다 |

`ho17` 은 WSL 에서만 실패하고 바탕에서도 같아서 그대로 두었다. 견준 결과 통합 브랜치에만 있는 실패는 `nw134`(PR9b 가 고친다)와 이 일과 상관없는 `rp108_to_rp113` 만 남았다. `ci.yml` 의 `rcmw-windows` 잡은 성공했다.

### 13.18 PR9b (`feat/win-installer-roles-and-upgrade`, 머리 `6ea6a273`)

통합 브랜치에는 `6bbe887d` 로 합쳤다. `scripts/mutcheck.py` 에서 충돌이 났고 양쪽 변이를 모두 남겨 풀었다. 짓는 쪽 단계는 여섯이다(P2-1 에서 P2-6). 라운드마다 Sonnet 이 격리 검토를 했고 Codex GPT-6.3-Astra(high)가 읽기 전용 스냅숏에서 메모리 안 재현과 함께 검토했다. 1라운드에 Codex 가 높음 등급 17 개를, 2라운드에 7 개, 3라운드에 6 개를 냈다. Sonnet 은 2라운드부터 높음 등급이 없었다. 4라운드 확인은 Codex 의 사용 한도 때문에 Sonnet 이 했고 높음 등급 없이 수렴했다. 오너가 빨리 끝내라고 해서(2026-12-21) 4라운드는 고친 항목만 확인했다. 합친 뒤 Windows 에서 M17 · Windows 시험을 `-n 6` 으로 돌렸고 실패는 병렬에서만 흔들리는 `test_wm185` 하나였다. 혼자 돌리면 통과한다. 라운드마다 Windows 와 WSL 의 실패를 바탕과 견줬고 새 실패는 없었다. 「오너」라고 적은 것은 오너가 정했고 「메인」이라고 적은 것은 메인 세션이 정했다.

| 표시 | 무엇 | 만든 것 | 이유 |
|---|---|---|---|
| 명세에 없음 | D3: 워커 설치도 메인이 될 준비를 한다(오너, 2026-12-21) | Windows 워커 설치의 승격 요청 하나에 대기 서버 작업(트리거 없음)과 서버 포트의 Private·Domain 방화벽 규칙을 같이 싣는다 | 나중에 메인 교체로 메인이 될 때 UAC 없이 넘겨받게 한다(D1) |
| 명세와 다름 | RC15 의 방향(메인) | 같은 이름의 작업은 프로그램 경로만 다르고, 인자가 같고 둘 다 `-m` 과 지킴이 모듈로 시작하고, 옛 프로그램이 rcm 의 `Programs\rcm\(versions\<v>\)?venv\Scripts\python(w).exe` 일 때만 바꾼다. 준비된 대기 작업도 이 규칙으로 바꾼다 | PR7 의 코드가 반대로 되어 있었다(§13.15). `venv\custom.exe` 같은 이름을 받아들이던 길은 4라운드에 막았다 |
| 명세와 다름 | 버전마다 venv(메인) | `rcm-install-windows.ps1` 은 버전마다 `versions\<version>\venv` 에 깐다. 옛 단일 venv 는 그대로 두고 안내만 한다 | 도는 버전의 파일을 건드리지 않고 새 버전을 옆에 깔아 한 번의 UAC 로 바꾼다 |
| 명세에 없음 | 업그레이드 비우기와 기록(메인) | 큐 멈춤, 잡 기다림, 작업 멈춤은 승격 전에 일반 권한 설치기가 한다. 기록 `upgrade.json` 의 단계는 그 전환을 확인한 뒤에만 쓴다. 이어받을 때는 스케줄러와 `/health` 의 버전을 읽어 정한다. DB 를 옮기기 전에 서버 작업을 끄고, 옛 빌드는 DB 머리가 맞을 때만 띄운다. 되돌리기가 실패하면 작업이 꺼진 채라고 말한다 | 2·3라운드에 확인 안 된 멈춤을 믿거나 새 코디네이터를 비우지 않고 끝내는 길이 재현됐다 |
| 명세에 없음 | 도는 워커 작업 바꾸기(메인, R1) | 파일을 옮기지 않아도 늘 끄기, 쉬는지 다시 보기, `/End`, 끝난 것 확인 순서로 멈춘다. 꺼져 있어도 도는 인스턴스가 있으면 같은 순서다. 멈춘 뒤 새로 뜬 워커는 다시 끝내지 않는다. `/End` 앞에 `helper-handover.lock` 을 쥔다 | 도는 잡을 끊지 않으려고 |
| 명세에 없음 | 승격된 쪽이 쓰는 자리(메인, R3) | 승격된 자식은 워커 상태(`ssh/state.json`)를 쓰지 않고 키만 돌려준다. 일반 권한 설치기가 기록한다. 워커 데이터 폴더는 설정 잠금 아래에서 한 번 읽고 검사한 목록만 잠근다. 프로필 밖이거나 링크를 거친 폴더, 링크인 잠금 파일은 거절한다. 옮기기는 프로필에서 `AppData\Local\rcm` 까지 모든 조각의 링크를 본다 | 사용자가 쓸 수 있는 것을 승격된 쪽이 믿지 않는다(P-a) |
| 명세와 다름 | 관리자 키 줄(메인, R4) | 키 파일은 바이트 범위로 읽고 LF 와 CRLF 를 모두 찾는다. 짝 id 와 지문이 맞는 줄만 바꾸고 지운다. 바꾼 뒤 옛 줄이 없는지 확인하고 기록을 고친다. 같은 짝의 다른 지문 줄이 있으면 실패하고 기록을 남긴다. SYSTEM 과 Administrators 가 지키지 않는 기존 키 파일은 읽지 않고 실패한다(WM167 의 「다른 줄은 바이트 그대로」보다 앞선다) | 이전 키가 권한을 가진 채 남는 길이 2·3라운드에 재현됐다 |
| 명세에 없음 | 자동 역할(메인, R5) | 첫 메인은 PR8 의 Windows 판정이 믿을 만할 때만 고른다. 설치기가 고른 역할이면 setup 이 쓰기 직전에 설정 잠금 아래에서 `_recheck_before_write` 를 돌리고 달라졌으면 아무것도 쓰지 않고 종료 1 이다. 남은 업그레이드 기록은 역할 선택보다 먼저 처리하고 명시한 역할과 다르면 거절한다 | 메인이 둘 생기는 틈을 막는다 |
| 명세와 다름 | sshd 첫 시작(메인, R6) | 정책을 쓰기 전에 sshd 를 켜지 않는다. 기본 설정을 복사하고 `rcm.conf` 와 Include 를 쓰고 `ssh-keygen -A` 로 호스트 키를 만들고 `sshd -T` 로 확인한 뒤에만 켠다. `%ProgramData%\ssh` 는 먼저 링크, 소유자, ACL 을 본다. 방화벽 규칙이 없으면 실패다. Include 는 상대 경로 `Include rcm.conf` 다(§13.1 측정) | 키 전용 정책 없이 닿을 수 있는 sshd 를 한 순간도 두지 않는다 |
| 명세에 없음 | 알 수 없는 상태(메인, R7) | 알 수 없는 큐 상태, 빈 풀 목록, `/End` 실패, 끈 뒤의 Unknown 상태는 모두 모름이고 거절한다 | 안전 검사는 닫힌 쪽으로 실패한다(P-b) |
| 명세에 없음 | 남겨 둔 것(메인) | 표지 꼴에 계획한 작업 목록과 켜짐 표시를 넣는 일(1라운드 HIGH-4)은 짓지 않았다. 복구는 아직 기록의 작업 목록을 읽는다. 되돌리기가 스스로 끈 서버 작업을 replace 요청으로 다시 켜는 일은 요청 꼴을 바꿔야 해서 두었다. 열린 핸들을 믿을 만한 뿌리에 대 보는 검사, 기본 sshd 설정의 명시 ACL, 옮기기 전 작업 전체 비교는 겹 방어로 남겼다 | 4라운드 확인에서 남은 것이 높음 등급으로 닿지 않는다고 봤다. 마지막 엣지 감사에서 다시 본다 |

실기로 미룬 것이 있다. 비승격 `schtasks /Change /DISABLE`(`hold_task`), COM `GetRunningTasks`(`task_instances`), `ssh-keygen -A` 가 만든 호스트 키의 ACL, 새로 만든 `%ProgramData%\ssh` 가 물려받는 ACL 이 검사를 통과하는지를 진짜 기계에서 본다. `scripts/acceptance/m17_pr9_live.sh` 가 이 PR 의 실기 행을 적는다.

### 13.19 마지막 엣지 감사와 갭 고침(`1dee2c79`)

§7 의 「엣지」 · 「되돌릴 수 없음」 행 139 개와 §13.16 · §13.18 에서 넘긴 항목을 Sonnet 둘이 반씩 통합 브랜치 머리 `99735342` 에 대고 판정했다. 높음 등급 GAP 은 없었다. 중간 등급 GAP 은 둘이었다. 하나는 업그레이드 되돌리기가 DB 를 되살린 뒤에도 스스로 끈 서버 작업을 켜지 않아 옛 판이 뜨지 않는 길이었다(Codex 3라운드 §4 MED 1 과 같다). 메인이 `fix/win-upgrade-rollback-reenables-task` 로 고쳤다. 일지의 `restore` 에 `held` 를 적고 그때만 일반 권한으로 `schtasks /Change /ENABLE` 해서 켜진 것을 읽은 뒤 옛 판을 띄운다. 켜지 못하면 그 명령을 찍고 종료 1 이다. 다른 하나는 Codex F12 이고 오너가 1.1.0 에는 고치지 않기로 했다(2026-12-21). 겹친 확정 뒤 증명을 읽지 못하면 인증되지 않은 `409 no_handover` 에 넘겨받는 쪽이 되돌아가서 사람이 나설 때까지 메인이 없을 수 있다. 메인 둘이나 잡 손실은 없다. 막으려면 1.0.x 와 주고받는 형식을 바꿔야 한다. CHANGELOG 의 알려진 한계에 적었다. 낮음 등급 여섯(POSIX 의 멈춤 실패 무시와 지우기 예외 삼킴, PR9b 의 HIGH-4 표지 꼴, 열린 핸들 검사, 기본 sshd 설정의 명시 ACL, 작업 전체 비교)은 다음 판으로 넘긴다. F8 과 R5-L4 는 드물다(RARE)고 판정했다.

실기는 오너가 이 PC 에서 하는 것만 하기로 했다(2026-12-21). 맥이 끼는 행(WM15 · WM20 · WM50–WM53 · WM83)은 1.1.0 에서 실기로 확인하지 않는다. 자동 실기는 `m17_pr9_live.sh` 의 WM69 · WM131 이 PASS 였고 `m17_pr8_live.sh` 의 판정은 같은 망의 맥미니 메인을 찾아 `found` 였다.

### 13.20 맥과 함께 한 확인(2026-12-22)

오너가 일을 다시 시작하고 맥미니의 `rcm-ci` 실행도 다시 돌리기로 했다(2026-12-22). 검토는 Sonnet 이 하고 Codex Astra 는 중요한 지점에서만 쓴다. 이 PC 에서 맥미니로 SSH 해도 된다고 했다. 이 결정은 맥이 끼는 행을 1.1.0 에서 실기로 확인하지 않는다던 §13.19 의 2026-12-21 규칙을 대신한다. 실기는 맥에 따로 둔 시험 클론 `~/rcm-m17-live` 와 포트 8790–8899 의 버리는 서버로 했다. 맥의 운영 rcm 인 체크아웃, 서비스, `~/.config/rcm`, 포트 8787 은 건드리지 않았다.

dev 로 보낼 PR 은 오너가 (가)안을 골랐다. `rcm/ci` 는 `mutcheck=off` 로 돌리고 근거로는 바뀐 범위(changed set)를 끝까지 돌린 mutcheck 기록을 낸다. 이 기록은 90 분 잡 제한 밖에서 맥으로 돌린 것이다. 이 통합 브랜치에서 `mutcheck=changed` 는 dev `9f22958b` 이후로 변이 2849 개를 고른다. 이 변이를 pytest 뒤에 돌리면 잡 제한 안에 끝나지 않는다. 잡 #5364 는 1963 개쯤 돌린 채 90 분에서 시간 초과로 멈췄다.

통합 브랜치에는 먼저 `c7c76ecb` 로 origin/dev 를 합쳤다. 들어온 것은 M16 작업 계획서뿐이고 커밋은 8 개다. 이 머리에서 돈 맥 `rcm-ci` #5363 은 pytest 에서 실패했다. 실패 여덟은 모두 macOS 에서만 났고 제품 결함은 하나도 없었다. `fix/m17-macos-rcm-ci-failures`(머리 `32ed4e2a`)가 이 여덟을 고쳤고 `77f98572` 로 합쳤다.

시험이 실제 HOME 에 있는 옛 설정 `~/.config/rcm` 을 읽었는데 맥미니에는 그 자리에 운영 설정이 있다. 고침은 HOME 과 USERPROFILE 을 격리하고 XDG_CONFIG_HOME, RCM_CONFIG, RCM_SERVER_DATA_DIR 를 비운다. 지킴 시험 `tests/test_m17_macos_home_isolation.py` 는 피해를 입은 시험 다섯을 가짜 운영 홈에 대고 돌린다. 넘겨주기 시험의 스텁은 PR8 이 새로 정한 서명 `_restore_local(stopped) -> bool` 을 따르지 않았다. 한 시험은 `IS_WINDOWS=True` 를 전역으로 두어 POSIX 에서 `msvcrt` 까지 닿았다. Rust 잠금 시험은 다른 시험에서 프로세스를 띄우는 스레드와 경합했다. 그 스레드가 물려받은 fd 를 잠깐 쥐고 있었기 때문이다. 운영 코드의 잠금 fd 는 O_CLOEXEC 이고 Windows 에서는 핸들이 물려지지 않는다. 시험이 다시 시도하게 고쳤고 부하 시험을 더했다. `m17_pr9_live.sh` 는 pipefail 아래에서 `echo | grep -q` 를 썼다. 오래된 시험 둘에는 경합이 있었다. sh89 의 manifest 시간 초과와 doctor 의 git 시간 초과다.

같은 고침에서 Rust 시험 서버가 리스너를 닫지 않는 것도 찾았다. 맥 셸의 열린 파일 한도는 256 이고 이 한도에서 `cargo test --lib` 이 멈췄다. 고침은 시험 코드 안에서 `testserver::Server` 에 Drop 을 준 것이다. 그 뒤 한도 256 에서 20 번 중 20 번, 10 번 중 10 번 통과했다. 넘겨주기 시험 ho159 와 review2_l2 는 이제 macOS 가 아니면 건너뛴다. FakeServices 가 launchctl 만 흉내 내기 때문이다.

`77f98572` 에서 돈 #5364 는 pytest, cargo(554 통과), node(1458)가 PASS 였다. mutcheck 은 90 분에서 시간 초과로 멈췄다. 그래서 바뀐 범위의 mutcheck 을 잡 밖에서 끝까지 돌렸다. 맥에 `837cdbb6` 의 부모를 담은 시험 클론을 두고 돌렸고 변이 2849 개에 80.5 분이 걸렸다. OK 가 2777 개, FAIL 이 72 개였다. 72 개는 진짜 실패 9 개, 실행 방식 탓 4 개, 웹 변이 59 개로 나뉜다. 진짜 실패 9 개는 #5364 에서 실패한 둘과 함께 아래 `837cdbb6` 에서 고쳤다(모두 11 개). 실행 방식 탓 4 개는 실행을 띄운 방식에서 생겼다. nohup 아래에서 SIGINT 가 무시됐고 LANG 이 비어 있었다. 이 넷은 #5364 에서 모두 OK 였다. 웹 변이 59 개는 ssh 세션에서 Chrome 이 화면을 그리지 못해 실패했다. 그중 55 개는 #5364 에서 OK 였다. 나머지 넷(`web-leave-*`)은 따로 확인 잡에 보냈고 잡 #5372(`mutcheck=only`, 2026-12-22)에서 넷 다 OK 였다. 이로써 바뀐 범위의 변이 2849 개는 저마다 한 번 이상 잡혔다. 다만 웹 변이 55 개가 잡힌 것은 `837cdbb6` 이 아니라 #5364 의 `77f98572` 에서다.

`fix/m17-mutants-the-bundle-breaks` 는 `837cdbb6` 로 합쳤고 이 통합 브랜치가 깨뜨린 변이 11 개를 고쳤다. 닻이 낡은 변이와 시험이 더는 잡지 못하는 변이가 있었다. `rs-orphan-term-ignoring-group-left` 는 `#[cfg(unix)]` 줄 때문에 컴파일되지 않았다. 변이 `m9-join-marker-checked-late` 는 넣어도 시험이 초록이었다. `tick_merge` 가 이미 있는 표지에서 멈추기 때문이다(S7). 새 시험은 노크가 기다리는 동안 표지를 쓴다. Windows 에서만 하는 판정을 맥에서도 시험하려고 `rust/rcmw/src/runner.rs` 의 spawn 에서 `windows_program` 을 떼어 냈다. 동작은 그대로다. 커밋 `dca42421` 의 제목은 변이 여덟을 고친다고 적었지만 실제로 고친 것은 아홉이다.

실기 하네스 `m17_pr4_live.sh` 는 `416f7e0f` · `2c1d2d12` · `b1dbb7d9` 로 고쳤다. 이제 Windows 토큰 파일의 CR 을 떼고 맥에 넘긴다. 이 CR 이 Authorization 헤더를 깨서 WM15 가 실패했었다. 끝에서는 하네스가 맥에 띄운 워커를 멈추고 그 워커가 남아 있으면 CLEANUP 이 실패한다. 편집하다가 떠돌이 CR 에서 쪼개진 주석 줄도 되돌렸다. 맥에서 쓰는 pkill · pgrep 패턴은 `[/]` 로 시작해서 그 명령을 돌리는 원격 셸 자신과는 맞지 않는다.

WM20 은 실기에서 실패했다. 맥의 `dns-sd` 는 Windows 시험 서버의 광고를 봤지만 맥의 `rcm discover` 는 그 서버를 찾지 못했다. `fix/mdns-discover-every-interface`(머리 `c2b99783`, 검토 세 라운드)가 원인 셋을 고쳤고 `14c372d6` 로 합쳤다.

첫째, 맥미니는 두 망에 걸쳐 있다. 기본 경로는 en0(192.168.10.x)에 있고 이 PC 의 LAN 은 en1(192.168.0.x)이다. `rcm discover` 는 기본 인터페이스로만 물었다. 이제는 모든 OS 에서 쓸 수 있는 IPv4 인터페이스마다 묻는다. POSIX 에서는 ctypes 로 getifaddrs 를 불러 목록을 읽고 의존성은 더하지 않는다. 목록을 읽지 못하면 예전처럼 기본 경로로 묻는다.

둘째, Windows 응답기는 호스트 주소 전부를 모든 인터페이스에서 한 응답에 실었다. WSL vEthernet 의 172.25.64.1, Wi-Fi 의 192.168.0.6, Tailscale 의 100.92.99.62 가 함께 나갔다. 이제 멀티캐스트 알림과 응답은 저마다 나가는 인터페이스의 주소만 싣는다.

셋째, 이 PC 의 Tailscale 이 192.168.0.0/24 를 광고해서 그 경로가 Wi-Fi 경로를 이긴다. 그래서 맥의 질의에 보낸 일반 유니캐스트 응답이 Tailscale 로 들어갔다. 이제 Windows 의 legacy-unicast 응답은 `IP_UNICAST_IF` 로 묻는 쪽이 서브넷 안에 있는 인터페이스로만 나가고 그 인터페이스의 주소를 싣는다(RFC 6762 §11). `winapi.Adapter` 는 on-link 접두어 길이를 갖게 됐다. 묻는 쪽을 담은 인터페이스가 없으면 경로를 따라 한 번만 보내고 주소도 하나만 싣는다. 전체 목록은 보내지 않는다. 루프백에서 물으면 여전히 전체 목록을 받는다. `Found.address` 는 응답의 출발 주소를 먼저 고르고 그다음 같은 /24 의 주소를 고른다.

고친 뒤 `m17_pr4_live.sh` 에서 WM15 · WM20 · CLEANUP 이 PASS 였다. WM15 에서는 맥 워커가 Windows 시험 서버에 붙어 잡을 돌렸고 `rcm logs` 가 그 잡을 끝까지 보여 줬다. WM20 은 mDNS 고침 뒤에 PASS 였다. `m17_r3_live.sh` 의 WM83-leave 도 PASS 였다. rcmw 워커는 Python 워커와 같은 방식으로 떠난다. 앞단은 0 으로 끝나고 상태는 지워진다. 목록에서도 사라지고 남은 rcmw 는 없다.

WM83-ssh 와 WM83-main 은 아직 열려 있다. 오너가 UAC 창 앞에 있어야 하기 때문이다. 이 PC 에서 오너를 기다리는 것은 이 밖에도 있다. PR7 의 UAC 행, PR9 의 설치기와 sshd 행, 맥의 시험 메인을 두고 하는 WM34 · WM50–WM53 · WM83-ssh · WM83-main 이 남았다. 그다음이 제거와 재설치 확인이다.

### 13.21 M16 합침과 PR7 실기(2026-12-23)

이날 통합 브랜치 `feat/windows-native-worker-together` 에 dev 의 M16 을 합쳤고 PR7 의 실기에서 찾은 결함 셋을 고쳤다. 머리는 `f005eb2f` 다. 이 머리에서 맥 `rcm-ci` 는 ALL GREEN 이었다. PR7 의 실기 행 WM39 · WM43 · WM44 · WM90 · WM108 과 재부팅 뒤의 WM40 도 이 머리에서 PASS 였고 이 PASS 에는 단서가 둘 붙는다. WM40 에는 보지 못한 것이 있고 오너는 지금 있는 근거로 우선 닫기로 했다. 남은 일은 이 절의 마지막 문단에 모았다.

origin/dev `14d73264` 를 `bec6068d` 로 합쳤다. 들어온 것은 M16 인 #393–#398 이다. 충돌은 `CHANGELOG.md` 와 `scripts/mutcheck.py` 두 파일에서 났고 둘 다 양쪽을 모두 남겼다. CHANGELOG 의 `[Unreleased]` 는 절마다 M17 항목 뒤에 M16 항목을 두었다. 합친 뒤 변이는 모두 3547 개다. §13.20 의 2849 개는 합치기 전에 `mutcheck=changed` 가 고른 바뀐 범위의 수다.

맥 `rcm-ci` 잡은 `plan=full`, `mutcheck=off` 로 돌렸다. `bec6068d` 에서 돈 #5388 은 실패했다. #397 이 새로 넣은 시험 `test_only_the_harness_builds_a_chrome_command_line` 이 `scripts/acceptance/m5y_live.py` 를 잡았다. 이 스크립트는 Chrome 을 띄우면서 키체인 플래그를 주지 않았다. 고침은 `501c627a` 다. `m5y_live.py` 의 Chrome 명령줄에 `--use-mock-keychain` 과 `--password-store=basic` 을 더했다. `tests/test_chrome_keychain.py` 의 알려진 목록에도 이 파일을 넣어서 두 파일 모두 플래그를 갖도록 시험이 지키게 했다. 플래그를 빼면 시험이 실패하는 것을 확인했다.

`501c627a` 에서 돈 #5392 는 ALL GREEN 이었다. 다만 M15 의 시험 `test_rq60_status_size_grows_only_by_the_values_and_cli_lines_do_not` 가 첫 판에 실패했고(81980 > 81960) 다시 돌려서 통과했다. #5388 에서도 같았다. `f005eb2f` 에서 돈 #5401 은 ALL GREEN 이었고 다시 돌린 시험이 없었다. cargo 는 555, node 는 1458 이었다. rq60 시험이 흔들리는 원인은 조사하지 않았다. dev 에서도 흔들리는지는 보지 않았다.

PR7 의 실기에서 찾은 결함은 셋이다. 첫째는 글자가 깨진 도구 출력 때문에 하네스의 거두기가 traceback 을 내고 `FAIL CLEANUP` 으로 끝난 결함이다. `install.remove_service` 가 부르는 `_run_real` 은 `text=True` 로 `schtasks` 의 출력을 읽는다. PYTHONUTF8=1 에서는 cp949 로 나온 한국어 출력을 UTF-8 로 풀다가 죽었다. 작업 자체는 지워져 있었다. `24e90b4e` 는 `install._run_real` 의 `subprocess.run` 에 `errors="replace"` 를 주었다. 시험은 `tests/test_m17_install_tool_output_encoding.py` 이고 변이는 `install-tool-output-decode-strict` 다. 빌더 B 의 `95005cd9` 는 같은 꼴 19 곳에 `errors="replace"` 를 주었다. 고친 파일은 `client.py`, `doctor.py`, `gitops.py`, `hostsample.py`, `install.py`, `release_verify.py`, `remote_worker.py`, `ssh_offer.py`, `win_real.py`, `win_tools.py`, `worker_binaries.py` 와 스킬 템플릿 `rcm_ci_watch.py` · `rcm_candidate.py` 다. 시험은 `tests/test_m17_tool_output_encoding_everywhere.py` 이고 `*-decode-strict` 변이 19 개를 넣었다. 일부러 엄격하게 둔 곳도 있다. 토큰 명령(`rcm_ci_watch.py:237`), origin URL(`rcm_candidate.py:186`), `worker_install.py:151` 이다. CHANGELOG 의 Fixed 에 이 고침을 적었고 macOS 와 Linux 에도 적용된다고 적었다.

빌더 B 의 변경은 Sonnet 이 격리 검토를 했고 PASS 였다. 높음 등급과 중간 등급은 없었고 낮음 등급이 다섯이었다. F1 은 고치지 않았다. `sshd -G` 가 낸 경로에 U+FFFD 가 섞이면 그 경로가 키 파일 경로가 될 수 있다. F2 도 고치지 않았다. `client._git` 이 읽은 브랜치 이름이나 레포 이름에 U+FFFD 가 섞이면 그 이름이 서버로 가고 대체(supersede) 판단에 쓰인다. F3 은 CHANGELOG 문구이고 `38ff54c8` 로 고쳤다. F4 는 시험 둘이 None 인지만 본다는 지적이고 고치지 않았다. F5 는 토큰 명령의 stderr 를 엄격하게 푼다는 지적이고 이것도 고치지 않았다. 빌더 B 는 질문 둘을 남겼고 둘 다 아직 정하지 않았다. 하나는 Windows 에서 git 과 rcm 의 출력을 UTF-8 로 읽게 할지다. 다른 하나는 `win_sshd._decode` 가 sshd_config 를 엄격한 utf-8-sig 로 읽는다는 것인데 보았을 뿐 재현하지 않았다.

둘째 결함은 재부팅하지 않은 PC 에 하네스가 WM40 PASS 를 낸 것이다. own1222 실행의 `--after-reboot` 가 `PASS WM40` 을 적었는데 PC 는 재부팅하지 않았다. Windows 의 LastBootUpTime 은 읽을 때마다 1 초 안쪽으로 흔들린다. …36.9559180Z 와 …36.9564970Z 가 같은 부팅이다. 하네스는 이 값을 글자로 견주었다. 그 PASS 는 세지 않는다. 이 결함은 `24e90b4e` 와 `7e17a888` 에서 고쳤다. 고침은 `same_boot()` 다. 두 시각이 120 초 안이면 같은 부팅으로 보고 읽지 못한 값도 같은 부팅으로 친다. 시험은 `test_r5f_a_boot_time_that_differs_by_a_fraction_of_a_second_is_the_same_boot` 와 `test_r5f_a_boot_time_days_later_is_another_boot` 다. 변이 `m17-live-boot-time-not-compared` 는 닻을 `same_boot` 줄로 옮겼고(`7e17a888`) 변이 `m17-live-boot-time-compared-as-text` 를 새로 넣었다. 시험을 쓰다가 본 것도 있다. 시험의 가짜 python 은 모르는 `-c` 본문을 적기만 하고 0 으로 끝났다. 그래서 첫 시험은 아무것도 확인하지 않은 채 통과했다. `*total_seconds*` 본문은 진짜 python 으로 넘기게 고쳤다.

셋째 결함은 하네스가 워커 작업을 PC 에 남긴 것이다. 실행이 끝난 뒤 작업 `com.remote-ci-monitor.worker` 가 남은 일이 두 번 있었다. 작업의 XML 이 시험 폴더를 가리키는 것을 보고 손으로 지웠다. 빌더 A 가 고쳤다(`f005eb2f`). 하네스는 시작하기 전에 그 작업이 이미 있으면 실행을 거부한다. state.env 에는 `WORKER_FREE=1` 을 적는다. 거둘 때는 WORKER_FREE 가 1 이고 작업의 XML 이 시험 폴더의 worker.toml 을 가리킬 때만 그 작업을 지운다. 워커 작업이 남으면 CLEANUP 은 FAIL 이다. 변이는 `m17-live-cleanup-skips-the-worker-task` 다. 같은 PR 이 WM108 의 판정도 고쳤다. WM108 이 UNKNOWN 인 까닭이 망이 Public 이라는 것뿐이었으면 WM90 이 답 y 로 통과한 뒤에 `judge_wm108()` 을 다시 부른다. 변이는 `m17-live-wm108-not-asked-again` 이고 시험은 `test_r9_*` 다. 빌더 A 의 변경은 격리 검토를 받지 않았다. 하네스와 시험만 바꿨고 메인 세션이 diff 를 읽었으며 실기에서 그 코드가 실행됐다.

아래 표는 이 PC 에서 맥미니와 함께 돌린 PR7 실기의 결과다.

| 실행 | 권한 | 결과 |
|---|---|---|
| own1222 (12-22) | 오너가 승인 창을 직접 누름 | WM39 PASS, WM90 PASS, WM43 FAIL(두 번째 승인 창이 거절되거나 시간 초과), WM44 FAIL(「물었나」 확인에 y 가 아님), WM108 UNKNOWN |
| adm1223 | 관리자 권한 세션 | WM39 · 43 · 44 · 90 · CLEANUP PASS, WM108 UNKNOWN |
| adm1223b (머리 f005eb2f) | 관리자 권한 세션 | WM39 · 43 · 44 · 90 · 108 · CLEANUP PASS |
| wm40r1 (M17_KEEP=1, 머리 f005eb2f) | 준비는 관리자 권한, 재부팅 뒤 판정은 일반 권한 | WM39 · 43 · 44 · 90 · 108 PASS, 재부팅 뒤 WM40 PASS, CLEANUP FAIL(아래) |

WM108 에서는 망을 Private 으로 바꾼 뒤 맥이 `http://192.168.0.6:8790/api/health` 에서 200 을 받았다. 이 표에는 단서가 둘 있다. 첫째 단서는 UAC 승인 창이다. 관리자 권한 세션에서는 승인 창이 뜨지 않는다. 「승인 창 한 번」은 12-22 의 오너 실행(WM39)에서 본 것이다. 그 실행에서 WM43 과 WM44 는 FAIL 이었고 승인 창이 뜨는 조건에서 이 둘을 다시 돌리지는 않았다. 둘째 단서는 방화벽 규칙이다. 맥이 이 PC 에 닿게 한 것이 어느 방화벽 규칙인지는 하네스가 증명하지 않는다. 이 PC 에는 예전부터 `Python312\python.exe` 를 Private 과 Public 에서 허용하는 규칙이 있다.

WM40 은 wm40r1 실행에서 PC 를 재부팅해 판정했다. 앞 부팅은 2026-12-11T15:14:36Z 이고 새 부팅은 2026-12-23T04:17:45Z 다. 재부팅 뒤 `http://127.0.0.1:8790/api/health` 는 200 이었다. 하네스는 `PASS WM40 재부팅 뒤 서버가 답하고 맥에서도 /api/health 200 이다` 를 적었다. 서버 프로세스(pythonw 둘, 부모 PID 2832 와 자식 PID 4604)는 세션 0 에서 04:18:03.15Z 에 시작했다. 탐색기(세션 1)는 04:18:04.79Z 에 시작했다. 작업은 BootTrigger 와 S4U 로 등록돼 있었다. 보지 못한 것은 「로그인하지 않은 채 몇 분 동안 서버가 답한다」 이다. 부팅한 지 19 초 만에 로그인이 됐다. AutoAdminLogon 값은 비어 있다. Windows 의 재시작 뒤 자동 로그인으로 보이나 확인하지 않았다. 맥에서 10 초마다 이 서버에 요청을 보낸 기록은 02:42Z 에 시작해 03:22Z 에 끝나서 재부팅 구간을 덮지 못했다. 재부팅 뒤 맥이 200 을 받은 것은 하네스가 판정하면서 본 한 번이다. 같은 PC 의 워커가 재부팅 뒤 다시 붙었는지는 보지 않았다. 오너는 2026-12-23 에 「근거로 우선 닫아」 라고 정했다. 위 근거로 WM40 을 닫는다.

wm40r1 의 거두기는 `FAIL CLEANUP` 으로 끝났다(revert exit 1). 재부팅 뒤 세션이 일반 권한이었고 승인 창이 거절됐다. 작업 둘은 하네스가 지웠다. 그 뒤 관리자 권한 세션에서 `rcm setup --revert-network` 를 손으로 돌려 규칙 둘을 지우고 Wi-Fi 를 Public 으로 되돌렸다. 끝 상태는 작업 없음, `rcm-*` 규칙 없음, Wi-Fi Public, 8790 닫힘이다.

mutcheck 기록은 §13.20 의 것이 `837cdbb6` 까지다. 그 뒤의 변경은 M16 합치기, 키체인 시험, 글자 깨짐 고침, 하네스 고침이다. 그래서 맥에서 `f005eb2f` 의 변이 3547 개를 모두 돌렸고 저마다 한 번 이상 잡혔다. 잡은 셋으로 나뉜다. `mutcheck=only` 잡 #5425 는 2569 개를 돌려 모두 잡았고 90 분 제한에서 멈췄다. 나머지 978 개는 그것만 돌게 고친 확인용 가지 `test/m17-mutcheck-rest-probe`(`187ea918`)를 잡 #5431 로 돌렸다. 977 개가 잡혔고 `m16-example-drops-pools` 하나는 변이를 넣기 전의 대조 실행이 실패했다. 이 변이가 쓰는 시험 `test_lc19_stage_one_sends_each_job_to_its_own_pool` 이 30.5 초 걸려서 느린 시험 표시가 없는 시험의 20 초 한도에 걸렸다. 변이 다섯을 함께 돌리는 부하 때문으로 보이나 확인하지 않았다. 이 변이 하나만 돌린 잡 #5434(`e1c86dab`)에서는 잡혔다. 확인용 가지는 합치지 않고 지웠다. 이날 새로 넣은 변이는 이 PC 에서도 `--only` 로 하나씩 돌려 잡히는 것을 보았다.

아직 남은 것이 있다. 빌더 B 의 낮음 등급 넷(F1 · F2 · F4 · F5)과 질문 둘, rq60 시험의 흔들림은 그대로다. `test_lc19_…` 시험이 부하에서 20 초를 넘는 것도 그대로다. 손으로 하는 절차로는 PR9 의 설치기와 sshd 행, WM83-ssh 와 WM83-main, 맥의 시험 메인을 두고 하는 WM34 · WM50–WM53 이 남았다. 이 절차는 이 PC 에 진짜 OpenSSH 서버와 진짜 이름의 작업을 깔므로 제거와 재설치 확인과 함께 한다. §6 의 행 12 · 15 · 16 · 17 은 그대로 열려 있다.
