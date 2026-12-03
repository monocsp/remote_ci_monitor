# M8 작업 명세: 한 번 설치

> 이 문서는 M8 의 작업 명세 3판(2판에 오너의 플러그 앤 플레이 원칙과 답을 반영)이다. 오너에게 물을 것은 남아 있지 않다. 2판의 질문 Q1~Q6 은 오너의 답과 오너가 승인한 표로 닫혔다(§11.1). §11 에서 「확정 2026-12-03」 이라고 적은 결정은 오너가 정한 것이다. 「추천」이라고 적은 결정은 이 계획이 권하는 값이며 오너가 정한 것이 아니다. ⛔ 로 남은 결정은 없다. 2판이 격리 반박 1라운드에서 고친 것은 그대로 있다(§12.3).
>
> 출처는 2026-12-03 에 오너가 한 「rcm 1.0.0」 요청이다. 요구는 1번부터 14번까지 있다. 이 명세가 덮는 넷과 맺는 말을 글자 그대로 옮긴다.
>
> - 요구 1: 「이 rcm 프로젝트를 맥 리눅스 윈도우 범용으로 만들어서 전부 다 다운로드받아서 실행하면 될 수 있도록 한다」
> - 요구 5: 「메인워커와 서버워커는 플러그앤플레이처럼 같은망 컴퓨터가 rcm 에 연결하면, 메인워커를 찾거나 메인워커에서 서브워커를 찾을 수 있도록 한다 (메인워커에서는 새로고침 같은걸로 검색할 수 있도록 하고, 서브워커에서는 메인워커를 찾는건 보통 rcm 처음 설치할때이므로 그때 자동으로 검색하는 시스템을 만들도록 한다. 마치 아이폰이나 맥에서 처음 설정할때 와이파이 찾듯이 구성하면 될듯)」
> - 요구 10: 「플러터나 파이썬같은 설치가 만약 서브워커에 되어있지않다면, 서브워커에서는 설치 마지막에 이런것들을 설치해야한다 라는 목록들을 전달해주도록 한다 (메인워커와 버전이 맞아야함)」
> - 요구 11: 「메인워커의 버전이 올라가면 서브워커들은 그에 맞게 따라서 올라가게된다」
> - 맺는 말: 「이게 1.0.0으로 할 수 있도록 하려고 해」
>
> 같은 날 오후에 오너는 결정 페이지에 답하다가 일곱 개에 답하고 멈춘 뒤 아래와 같이 말했다. 3판은 이 말을 따른다. 글자 그대로 옮긴다.
>
> - 「아니 유저개입이 왜이리 많이하는걸 원하는거야? 추천이 죄다 유저가 직접하길 원하는내용이네? 결정페이지 답하는중인데 유저개입이 왜이리 심하도록 하는거야」
> - 「대답하는거 7까지했는데 다시 유저가 이해를 굳이 많이하지않고 알아서 다 할 수 있는 플러그앤플레이를 만들려고하는거야 뭐 서브에 이 명령어치고~ 이거맞추고 이게 아니야」
> - CI 를 두고 한 말: 「ci를 왜이리 많이 올렸지? ci 가 시간 오래걸리니까 적당히 합쳐서 올리는건 어때? … 이 메인세션네가 오케스트레이트 해서 조율해서 ci 를 최소화해서 올려 진짜 필요한것들만 하도록 해」
> - 메인 세션이 원칙과 값의 표를 보이고 확인을 청하자 한 승인: 「1. 설치할때 누르는거니까 어쩔수없는거 당연히 알아 / 2. 좋아 그건 당연히 해야할거같긴해 보안때문에 / 그리고 진행해」
>
> 승인의 「1」은 사람 손이 남는 곳 가운데 설치할 때의 관리자 암호와 macOS 의 Local Network 허용 창을 가리킨다. 「2」는 메인 화면에서 새 기기를 승인하는 한 번을 가리킨다. 「진행해」로 값의 표가 승인됐다. 오너가 결정 페이지에 남긴 답(M8-1 · M8-2 · M8-3 · M8-4 · M9-1 · M9-2 · M9-3)과 승인한 값은 §11 에서 그 답으로 닫히는 행에 글자 그대로 옮겼다.
>
> 메인 세션은 같은 날 1.0.0 을 여러 묶음으로 나눴다. 그 표에서 M8 「한 번 설치」가 덮는 요구는 「1 · 5(설치 중 메인 찾아 고르기) · 10 · 11 의 남은 것」이다.
>
> 시나리오 접두어는 `IN` 이다. `python3 tools/scenario_trace.py --prefix-usage IN` 은 이 접두어를 쓰는 시험이 없다고 답했다. 결정 번호는 550 부터 579 까지 모두 쓴다.
>
> 이번 요구와 오너의 원칙은 앞선 결정 몇을 뒤집는다. 뒤집는 것마다 §11 에 행이 있다.
>
> - 결정 241(setup 은 서비스를 등록하지 않는다)은 한 줄 설치 길에서만 뒤집는다. 2판과 같다.
> - 도구를 보여 주기만 한다는 결정들을 2판보다 넓게 뒤집는다. M5t §4.5, M5n §13, 결정 246, `config.py:180-183` 의 docstring 「표시 전용 … 실행하지 않고 sudo 로 설치하지도 않는다」, M5t `:120` · `:555` · `:666` 의 「설치 안내는 보여 주기만」이 그 결정들이다. 3판의 설치 프로그램은 허락을 한 번 받은 뒤 코디네이터가 준 설치 argv 를 실행한다.
> - M5w 의 「대화형 질문 문장은 바꾸지 않는다」를 뒤집는다.
> - M8 2판의 추천 552 · 556 · 559 · 563 · 571 을 뒤집는다. 「칠 줄을 찍는다」, 「사람이 고른다」, 「실행 안 함」, 「지우는 줄」이 그 추천들이다.
> - M10 1판의 「rcm 은 sshd 를 켜지 않는다」(결정 620)가 뒤집힌다. 이 행은 M10 의 것이고 M8 은 그 단계가 들어갈 자리를 낸다.
>
> 결정 30 은 설치할 때에 한해 오너가 정했다(결정 578). 결정 3(`PLAN.md:657`, 잡은 등록된 프리셋만)은 잡에 그대로 둔다. 설치 프로그램은 잡이 아니다. 결정 2 · 404(요구 7)는 M10 의 일이고 M8 은 다루지 않는다.
>
> 기준 커밋은 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 이다. origin/dev 이고 브랜치 `docs/m8-one-step-install-workplan` 이 갈라져 나온 커밋이다. 브랜치 헤드와는 다른 커밋이다. 브랜치의 커밋(1판 `491666a751a64763b13256d11c0833f92688d5fe` 과 그 뒤)은 기준 커밋 위에 이 명세만 더한다. origin/dev 는 다시 받아 오지 않았다. 이 문서에 적은 `파일:줄` 은 모두 기준 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 `setup.py`, `core/setup.py` 처럼 적는다. 다른 묶음의 명세는 머지되지 않은 1판 커밋에서 `git show` 로 읽었다. M9 는 `e749d38e`, M10 은 `fcfdf730`, M12 는 `c91a8b0b`, M7 은 `65467787` 이다.
>
> 이 문서가 쓰는 이름은 아래와 같다. 오너의 말 「메인워커」는 코디네이터이고 「서브워커」는 그 코디네이터에 붙는 워커다. 옮겨 온 표는 둘을 「메인」, 「서브」로도 적는다. 표에서 「판」은 rcm 의 버전을 가리킨다. 문서의 판 번호(3판)와는 다른 말이다. 「설치 프로그램」은 스크립트 `rcm-install.sh` 와 그 스크립트가 부르는 `python -m remote_ci_monitor.install` 을 합쳐 부르는 이름이며 표에서는 「설치」, 「설치기」로도 적는다. 「한 번의 승격」은 설치 프로그램이 관리자 암호를 한 번 받아 관리자 권한이 드는 단계만 그 권한으로 돌리는 일이다. 「넘겨받기」는 pipx 로 깐 옛 설치의 서비스를 설치 프로그램의 것으로 바꾸는 일이다. 「고르기 목록」은 같은 망에서 찾은 코디네이터가 여러 대일 때 번호로 보여 주고 사람이 고르게 하는 화면이다. 「기계 절」은 코디네이터의 웹에서 컴퓨터마다 프로브 값을 보이는 곳이다. 「본선」은 사람이 보통 쓰는 화면의 길이고 「뒷길」은 같은 일을 하는 CLI 다. H1~H8 은 §1.0 의 「사람 손이 남는 곳」 번호다. TTY 는 사람이 앉아 입력하는 터미널이다.

## 0. 한 줄

이 계획은 macOS 와 Linux 에서 README 의 한 줄로 rcm 을 설치하게 한다. 그 줄을 붙여 넣은 뒤에는 사람이 rcm 명령을 치지 않는다. 사람 손이 남는 곳은 §1.0 의 H1~H8 이 전부다.

**워커와 클라이언트 설치.** 사람은 한 줄(`curl … rcm-install.sh | sh`)을 붙여 넣는다. 그 줄은 릴리스 태그 하나에 고정돼 있다. 설치 프로그램은 Python 3.11.4 이상을 찾고 없으면 설치한다. 그 설치에 관리자 권한이 들면 관리자 암호를 **한 번** 묻는다. 이어서 그 릴리스의 wheel 을 개인 임시 폴더에 받아 GitHub 가 알려 주는 지문(digest)과 견준다. 이 컴퓨터에 rcm 서비스가 이미 있으면 그 서비스를 본다. 안전하게 넘겨받을 수 없는 서비스면 거절하고 pipx 로 깐 옛 워커 · 클라이언트 설치면 넘겨받는다. 그다음 venv 를 짓고 **같은 망을 검색한다**. 코디네이터가 한 대면 그 코디네이터를 쓴다. 여러 대면 번호 목록을 보인다. 없으면 이 컴퓨터가 코디네이터가 된다. 이것은 M9 의 규칙이고 묻지 않는다. 검색이 막혔으면 macOS 의 Local Network 창을 기다렸다가 다시 검색한다. 검색이 막힌 채로는 코디네이터가 되지 않는다.

코디네이터를 찾으면 설치 프로그램은 그 코디네이터의 이름 옆에 코드를 보인다. 사람은 그 코드를 코디네이터의 웹 「근처 기기」(Nearby) 탭에서 친다. 워커인지 클라이언트인지와 풀도 그 창에서 고른다. 설치 프로그램은 서비스를 등록한다. 종료 코드 0 은 그 역할이 하는 일을 본 뒤에만 낸다. 관리자 권한이나 사람의 허락이 필요한 일은 한 화면에 모아 보인다. Linux 에서 로그인 없이 시작하게 하는 일, M10 의 sshd 단계가 들어갈 자리, 코디네이터의 프리셋이 요구하는 도구를 코디네이터의 버전으로 설치하는 일이 거기에 든다. 도구마다 코디네이터가 준 명령을 그대로 보인다. 허락을 한 번 받아 그 일들을 하고 도구마다 「일치 / 불일치」 를 말한다. 단계의 차례는 §4.2 에 있다.

코디네이터의 웹은 기계 절에서 컴퓨터마다 도구별로 「일치 / 불일치 / 견주지 못함」 을 보인다.

**코디네이터 설치.** 같은 한 줄을 쓴다. 설치 프로그램은 그 릴리스의 Rust 워커 바이너리 `rcmw` 를 Rust 서브에게 내줄 곳에 둔다. 그리고 배포하는 템플릿의 도구 목록에서 이 컴퓨터에서 찾은 도구의 버전 프로브를 켠다. 그래서 사람이 프로브를 쓰지 않아도 「일치」 판정과 M11 의 재사용이 동작한다.

**코디네이터 올리기.** 새 릴리스의 한 줄을 코디네이터에서 실행한다(오너의 답 M8-4 (a)). 설치 프로그램은 큐를 멈추고 도는 잡이 없어질 때까지 기다린 뒤 버전을 바꾸고 확인하고 큐를 다시 연다. 임시 admin 토큰을 스스로 만들고 일지를 둔다. 그래서 사람이 치는 것이 없고 중간에 죽은 실행도 다시 실행하면 이어간다.

**지우기.** `--remove` 가 뒷길이다. M10 의 「끊기」 가 부르는 함수도 설치 프로그램이 낸다. 버튼은 화면에 있고 M10 과 M12 가 그린다.

**Windows.** M5y PR9 가 한다. 그쪽의 승격은 UAC 다.

DB, `/api/status`, 워커 프로토콜은 바뀌지 않는다. 전송 형식에는 `GET /worker/spec` 의 프로브 `reference` 와 `tools[]` 의 키 셋, `/api/machines` 의 프로브 `coordinator_match` 가 더해진다. 모두 더하기만 한다.

## 1. 출처와 오너 결정

### 1.0 사람 손이 남는 곳

2판에서 사람에게 치거나 복사하거나 고르게 하던 다른 단계는 모두 (가) 자동이 되었거나 (나) 버튼 하나가 되었다. 전체 분류는 §1.5 에 있다. 남는 것은 아래 여덟이다.

| # | 무엇 | 언제 | 왜 자동이 아닌가 | 출처 |
|---|---|---|---|---|
| H1 | 관리자 암호 한 번 | 설치가 관리자 권한이 드는 단계를 처음 만날 때(없으면 묻지 않는다) | 운영체제가 막는다(sudo · UAC). 오너: 「설치할때 누르는거니까 어쩔수없는거 당연히 알아」 | M8-1 (b), 579 |
| H2 | macOS Local Network 허용 창 | 이 컴퓨터가 처음 망으로 보낼 때(설치기의 찾기, 서비스의 첫 등록) | 운영체제가 강제로 띄운다(`docs/operating.md:1465-1489`, `mdns.py:62-66`). 오너 「1」 | 562 |
| H3 | 메인 화면에서 새 기기 승인(코드 치기 · 워커/클라이언트 · 풀 고르기) | 짝지을 때 한 번 | 보안상 증명: 코드를 아는 서버만 맞는 MAC 을 만든다(`setup.py:1423-1425`). 오너 M8-2 (a) · 「그건 당연히 해야할거같긴해 보안때문에」 | 558 |
| H4 | 도구 설치 허락 한 번 | 메인과 불일치 · 없는 도구가 있고 메인이 설치 방법을 줬을 때 | 오너: 「그 설치들은 관리자에게 허락받아야겠지 동일하게」. H1 과 겹치면 암호 입력이 곧 허락이다 | 563 |
| H5 | 메인이 여러 대일 때 고르기 | 찾은 메인이 둘 이상 | 어느 메인인지는 사람만 안다(원칙 3 「설치하면 메인을 찾아 붙는다」 — 하나면 묻지 않는다) | 556 |
| H6 | 메인 올리기의 시작: 새 판 줄을 메인에서 실행 | 새 릴리스가 나왔을 때 | 오너 답 M8-4 (a). 실행 중인 rcm 은 GitHub 에 묻지 않는다(382, 578 「설치할 때만」) — 새 판이 나온 줄 모른다 | 566 |
| H7 | 되돌릴 수 없는 일의 확인 한 번 | 메인 올리기가 DB 를 바꾼 뒤 새 판이 뜨지 못해 백업으로 돌아갈 때만 | 새 판이 쓴 DB 를 옆으로 치운다 — 원칙 4 「되돌릴 수 없는 일의 확인 한 번」 | 566 |
| H8 | macOS 재부팅 뒤 로그인 | 껐다 켠 뒤 | launchd `gui/<uid>` 는 로그인 세션이 있어야 한다(`docs/m5t-workplan.md:306`); 시뮬레이터 · 서명 도구는 사용자 세션이 필요하다(`docs/m5t-workplan.md:630` [미확인]); 자동 로그인은 FileVault 가 막는 보안 설정이다. 잰 값 `—`(PR4 실기: LaunchDaemon `UserName` 워커로 시뮬레이터 잡) | 559 |

실패했을 때만 사람 손이 필요한 경우는 아래와 같다. 설치 프로그램은 경우마다 무엇이 왜 안 됐는지를 한 줄로 말한다.

- 공식 Python 3.11.4 이상 패키지가 없는 Linux 배포판(552)
- 화면에 아무도 로그인하지 않은 Mac 에 SSH 로 설치할 때(562)
- WSL 안에서 sh 줄을 실행했을 때(573)
- 코디네이터가 설치 명령을 주지 않은 도구(563)
- 올리기가 읽지 못하는 DB(566)

### 1.1 요구마다 이 계획이 정하는 것

| 요구(머리 인용의 번호) | 이 계획이 정하는 것 | 결정 |
|---|---|---|
| 1 「전부 다 다운로드받아서 실행하면」(macOS · Linux) | 한 줄 → 자기 태그에 고정된 스크립트 → Python 을 찾거나 설치(필요하면 관리자 암호 한 번) → 임시 폴더에서 검사한 wheel → 넘겨받기 또는 거절 → venv → 코디네이터 찾기 → 코디네이터의 웹에서 코드 → 서비스 등록 → 그 역할의 「됐다」 를 봄 → 나머지(Linux linger, M10 자리, 도구)는 허락 한 번. 사람 손은 §1.0 의 H1~H8 뿐이다 | 550~555 · 559~562 · 571 · 575 · 578 · 579 |
| 1 (Windows) | M5y §4.12 와 PR9 가 한다(`docs/m5y-workplan.md:674-750`). 승격은 그쪽의 UAC 다. WSL 에서 한 번 실행으로 설치하는 스크립트는 이미 나갔다(#350). M8 은 Windows 파일을 더하지 않는다 | 574 |
| 1 「다운로드받아서 실행」 의 받는 길 | 받는 길은 터미널 한 줄 하나로 둔다. 서명 없는 `.command` · `.pkg` · `.sh` 를 브라우저로 받으면 격리 표지가 붙는다(`docs/configuration.md:1701-1702`). 그러면 macOS 가 System Settings ▸ Privacy & Security ▸ 「Open Anyway」 를 거치게 해 단계가 둘 는다. 서명은 하지 않는다(오너 2026-12-01). Linux 의 파일 관리자는 `.sh` 를 더블클릭해도 실행하지 않는다. 잰 값은 `—` 이다. Safari 로 받은 서명 없는 `.command` 를 macOS 27.2 의 Gatekeeper 가 어떻게 다루는지는 PR3 실기에서 잰다 | 551 |
| 5 서브워커 쪽 「처음 설치할때이므로 그때 자동으로 검색 … 와이파이 찾듯이」 | 설치 프로그램이 스스로 검색한다. 코디네이터가 **한 대**면 묻지 않고 그 코디네이터를 쓴다. 여러 대면 번호 목록을 보인다. 없으면 이 컴퓨터가 코디네이터가 된다(M9-1 (b)). 막혔으면 막혔다고 말하고 OS 의 창을 기다렸다가 다시 검색한다. 「막힘」 을 「0 곳」 으로 치는 일은 없다 | 556 · 557 · 569 |
| 5 메인워커 쪽 「새로고침 같은걸로 검색」 | 이미 있다: 웹 「근처 기기」 탭(M5w, 결정 395 · 402). 바꾸지 않는다 | — (이미 풀림) |
| 5 「연결하면」(믿음) | 찾은 코디네이터에 knock 한다. 코드는 그 코디네이터의 웹 「근처 기기」 탭에서 친다(오너의 답 M8-2 (a)). 기기 화면은 코드 옆에 그 코디네이터의 이름을 적는다. 코디네이터가 코드를 안다는 것을 증명하기 전에는 아무것도 쓰지 않는다(M5t-c · M5w 의 규칙 그대로) | 558 |
| 10 「설치 마지막에 … 목록」 | 목록은 이제 설치 프로그램이 실행하는 계획이다. 항목마다 「없음」 인지 「불일치」 인지와 두 값, 이 OS 에 코디네이터가 준 명령을 적고 표시가 있으면 「as administrator」 도 적는다. 허락을 한 번 받고 실행한 뒤 다시 잰다. 코디네이터가 명령을 주지 않은 도구는 「설치 방법이 없다」 와 그 이유를 말한다. 버전을 견줄 수 없으면 그렇다고 말하고 「nothing to install」 이라고 하지 않는다 | 563 |
| 10 「메인워커와 버전이 맞아야함」 + 오너의 M8-3 메모 「일치 불일치 이렇게 띄우는게 맞지 … 버전이 다르면 메인워커버전 따라가도록 해 … 그 설치들은 관리자에게 허락받아야겠지 동일하게」 | 정규화한 프로브 값을 글자 그대로 견준다(M8-3 (a)). 표시는 「일치 / 불일치」 이고 코디네이터에 값이 없으면 「견주지 못함」 이다. 코디네이터의 `[[tools]]` 가 OS 마다 `install_argv` 를 준다. `{version}` 은 코디네이터 자신의 프로브 값에서 `version_capture` 로 잡아 채운다. 설치는 그 한 번의 허락을 받아야 한다. **뒤집음**: 246 · M5n §13 · M5t 「보여 주기만」. **좁힘**: 레인이 0 인 코디네이터에는 값이 없어(`capabilities.py:451-457`) 어디서나 「견주지 못함」 이다 | 563 · 564 |
| 11 「메인워커의 버전이 올라가면 서브워커들은 … 따라서」 | 이미 있다: 클라이언트, Python 워커, Rust 워커는 코디네이터의 버전을 따라간다(M5q, M5u, `follow.py:1456-1538`). 여기서 하는 것은 둘이다. Rust 바이너리를 설치 프로그램이 둔다. 코디네이터는 새 줄을 다시 실행해 올리고(M8-4 (a)) 토큰을 치지 않는다. Windows 가 따라가는 것은 M5y PR8 이다 | 565~568 |

### 1.2 이미 정해진 것

아래는 앞선 결정과 오너의 말로 정해져 있으므로 다시 묻지 않는다.

- 오너(2026-12-03, `P1-owner-2.md`): 답은 M8-1 (b), M8-2 (a), M8-3 (a) 와 메모, M8-4 (a), M9-1 (b), M9-2 (b), M9-3 (b) 다. 원칙 다섯과 값의 표는 「진행해」 로 승인했다. §11 에서 그 답으로 닫히는 행에 글자 그대로 옮겼다.
- 오너가 승인한 원칙 1: 「기존 설치의 동작은 운영자가 켜기 전까지 바뀌지 않는다」 는 앞선 지시는 거둔다. 「올릴 때 기존 설치가 깨지지 않는다」(호환)는 그대로 지킨다. 그래서 M8 의 동작은 모두 기본으로 켜져 있고 호환을 보는 행(IN14 · IN18 · IN24 · IN50 · IN97)은 남는다.
- 오너가 CI 를 두고 한 말(머리 인용): 그래서 구현 PR 은 2판과 같은 **다섯** 이다. 새 일은 이미 있던 PR 에 넣었고 코디네이터 PR 둘은 하나로 합쳤다(§5).
- 결정 30(`PLAN.md:685`) 「GitHub 은 커밋·푸시·PR 머지에만 쓴다」, 결정 382(`docs/m5u-workplan.md:1303`, 실행 중에는 GitHub 를 쓰지 않는다), 그리고 오너가 2026-12-03 에 승인한 값이 있다. 값의 표에서 「설치할 때 GitHub 릴리스에서 받기」 의 값은 「받는다(설치할 때만, 해시 검사)」 다. 이것으로 결정 578 이 확정됐다.
- 결정 370: 공개하는 `rcmw` 는 `aarch64-apple-darwin` 하나뿐이다(`docs/m5u-workplan.md:1291`). 결정 378: 기본 워커는 Python 그대로다(`docs/m5u-workplan.md:1299`).
- M5y 의 결정 475 · 481 · 485(`docs/m5y-workplan.md:1231` · `:1237` · `:1241`): setup 은 아무것도 등록하지 않고 설치 스크립트가 등록한다. 설치는 한 줄이고 다시 실행하면 이어진다. 종료 0 은 등록된 워커를 보았다는 뜻이다.
- M5w 의 결정 404: 서버는 기기 쪽으로 연결하지 않는다(`docs/m5w-workplan.md:725`). M8 은 이 결정을 지킨다. 요구 7 은 M10 의 일이다.
- 오너(2026-12-01): PyPI 에 올리지 않고 Apple 서명도 하지 않는다.
- PLAN 「fail-open 금지」(`PLAN.md:531-543`): 막힌 검색, 알 수 없는 도구 목록, 견주지 못한 버전, 읽지 못한 DB 헤더를 0 건이나 「다 있음」, 「일치」, 「그대로」 로 그리지 않는다.
- AGENTS: 로그에 비밀을 남기지 않는다. 런타임 의존성은 0 이다. 주석과 docstring 은 한국어로 쓴다(`AGENTS.md:11`).
- 묶음 표: M9(첫 설치가 코디네이터가 되는 규칙 · 교체), M10(SSH · 끊기), M5z(기기 목록 · 삭제), M7(배치), M12(컴퓨터별 요약 · 워커별 화면), M5y(Windows)는 다른 마일스톤이다.

### 1.3 지금 동작을 넓히거나 좁히거나 뒤집는 곳

조용히 바뀌는 동작이 없도록 지금 동작과 이 계획이 하는 일을 나란히 적는다. 「M8 2판」 이 출처인 행은 2판의 추천을 3판이 뒤집거나 넓히는 곳이다.

| 지금 동작 | 출처 | 이 계획 |
|---|---|---|
| `rcm setup` 은 아무것도 등록하거나 시작하지 않는다 | 결정 241(`docs/m5t-workplan.md:1034`), `setup.py:2182`, `core/setup.py:573` | `rcm setup` 에서는 그대로 둔다. 등록은 설치 프로그램이 한다. 결정 241 은 한 줄 설치 길에서만 **뒤집음**(2판과 같다) |
| 대화형 setup 이 `coordinator URL` 을 묻는다 | `setup.py:1196-1202` | **뒤집음**: M5w 「대화형 질문 문장은 바꾸지 않는다」(`docs/m5w-workplan.md:96`). TTY 에서 `--server` 없이 도는 worker · client 는 먼저 검색한다. 한 대를 찾으면 묻지 않고 쓰고(3판) 여러 대면 목록을 보인다 |
| 2판 556 「한 대여도 답을 받는다」 | M8 2판 | **뒤집음**(오너가 승인한 원칙 3 「설치하면 메인을 찾아 붙는다」): 한 대를 찾으면 그 코디네이터를 쓴다. 안전은 사람 손이 아니라 장치로 지킨다. 그 코디네이터의 화면에서 치는 코드(H3)가 그 장치다. 혼자 답한 가짜는 기기 비밀을 알게 되지만 코드 없이는 그 비밀을 쓸 수 없다(F8, F83) |
| M5t §4.5 「첫 실행 안전 — mDNS 로 찾은 서버는 … 인증된 요청과 프로브를 보내기 전에 사람의 확인을 받는다」 | `docs/m5t-workplan.md:513` | **다시 읽음**: 그 확인은 사람이 그 코디네이터 자신의 화면에서 치는 코드다. 그 증명 전에는 인증된 요청도 프로브 argv 도 보내지 않는다(순서는 그대로, F84). 따로 질문하지는 않는다 |
| `--server` 없는 `--knock` 은 LAN 모드이고 8 곳까지 knock 한다 | `knock_client.py:438-451` | 비TTY 의 `rcm setup` 에서는 그대로다(IN14). 설치 프로그램은 스스로 검색해서 늘 `--server <찾은 주소>` 를 넘긴다 |
| 실패한 검색을 0 곳으로 센다 | `knock_client.py:439-442`, `mdns.py:544-548` | `search_servers` 가 막힘과 없음을 따로 말한다(2판). 3판: 막힌 검색은 「코디네이터가 된다」 로 이어지지 않는다(IN81) |
| `discover` 는 주소를 합치지 않는다 | `mdns.py:579-581` | `search_servers` 는 합친다(2판, IN4) |
| 도구: 버전을 비교하지 않는다. 설치 문구는 보이기만 하고 실행하지 않는다. sudo 를 쓰지 않는다 | 결정 246(`docs/m5t-workplan.md:1037`), M5n §13(`docs/m5n-workplan.md:650-653`), M5t `:120` · `:507` · `:555` · `:666`, `config.py:180-183` | **뒤집음**: 비교한다(글자 그대로, 564). 허락을 한 번 받은 뒤 코디네이터의 `install_argv` 를 실행한다. 관리자 표시가 있는 것은 한 번의 승격으로 실행한다(563 · 579). 텍스트 `install` 은 여전히 실행하지 않는다. 잡에서는 결정 3(`PLAN.md:657`)이 그대로다 |
| `[[tools]]` 의 키는 정확히 `name docs install` 이다. 모르는 키가 있으면 기동이 실패한다 | `config.py:1120`, `:1173-1175` | 키를 더한다: `install_argv`, `install_admin`, `version_capture`(563). 이 키를 쓴 설정은 더 옛 rcm 에서 기동하지 못한다. 버전을 내릴 때만 해당하고 문서에 적는다 |
| `/worker/spec` 에는 코디네이터가 잰 값이 없다 | `capabilities.py:375-425` | **넓힘**: `probes[].reference`(2판)와 `tools[].install_argv / install_admin / version_capture`(3판). `/api/machines` 는 계속 워커 토큰을 거절한다(`server.py:6231-6236`) |
| `/api/machines` 의 프로브는 `{state, value, previous}` 다 | `capabilities.py:916-924` | `coordinator_match`(true / false / null)를 더한다. 같은 문서에 이미 있는 값으로 계산한다. 새로 읽게 되는 쪽은 없다 |
| 2판 552 · 559 「sudo 를 쓰지 않고 칠 줄을 찍는다」. Python 은 사람이 설치한다 | M8 2판, M5t `:306`(등록을 손으로 하던 까닭: gui 세션, Local Network, linger 에 sudo 가 필요) | **뒤집음**(오너의 답 M8-1 (b)): 관리자 암호를 한 번 묻는다. linger 와 Python 은 설치 프로그램이 한다. 실행 전체를 root 로 돌리는 일은 없다(554 그대로) |
| 2판 555 「pipx 로 깐 옛 rcm 은 지우는 줄과 함께 거절」 | M8 2판 | **뒤집음**: pipx 로 깐 옛 **워커나 클라이언트** 설치는 넘겨받는다. 서비스 파일은 따로 보관하고 설정은 같은 것을 쓴다. 코디네이터, editable, 모르는 배치는 여전히 거절한다 |
| 2판 571 「`--uninstall` 없음, 지우는 줄을 찍는다」 | M8 2판 | **뒤집음**: `--remove`(뒷길)와 M10 의 끊기가 쓰는 `install.remove_service` 를 둔다(오너가 승인한 값 「끊으면 설정과 서비스 등록까지 rcm 이 치운다」) |
| 2판 566: admin 토큰을 `RCM_TOKEN` 이나 `client.toml` 에서 얻고 없으면 종료 1 | M8 2판 | **뒤집음**: 올리기가 **옛** 빌드로 임시 admin 토큰을 만들고 끝나면 폐기한다(IN56 · IN102 · IN103) |
| 2판 566: DB 가 바뀌었으면 «Going back» 의 줄 | M8 2판 | **넓힘**: 서버 자신의 백업이 있으면 확인을 한 번 받고 설치 프로그램이 스스로 되돌린다(H7, IN76 · IN106). 헤더를 읽지 못하면 여전히 «Going back» 이다(r1b-3) |
| M10 1판: rcm 은 sshd 를 켜지 않는다. 서비스 해제는 M8 의 일이다 | `m10-workplan.md:31` · `:108` · `:100`(`fcfdf730` 에서) | M8 은 승격 안의 자리(`EXTRA_ADMIN_STEPS`)와 `remove_service` 를 낸다. 그 자리에서 무엇을 돌릴지는 M10 이 정한다(오너가 승인한 값 「서브에 sshd 가 꺼져 있으면 설치가(관리자 암호를 받은 김에) 켠다」) |
| 템플릿의 도구 목록은 주석으로 있다. 사람이 원하는 항목에서 `# ` 를 지운다 | `templates/server.toml:295-300`, `docs/configuration.md:1022-1028` | **넓힘**(M11 의 요청, 오너가 승인한 원칙 1): 파일에 프로브가 하나도 없을 때 코디네이터 설치가 자기가 찾은 도구의 항목을 주석에서 꺼낸다(565 (2)). 목록의 글과 사람이 쓴 목록은 건드리지 않는다 |
| operating.md 「there is no `rcm self-update`」 | `docs/operating.md:1314-1316` | `rcm` 에서는 여전히 참이다. 설치 프로그램은 자기 배치를 올린다(566) |
| 결정 30 | `PLAN.md:685` | 설치할 때 받는 것은 오너가 확정했다(578) |

### 1.4 이 계획이 하지 않는 것

- 새 `rcm` 하위 명령이나 플래그를 만들지 않는다. 설치 프로그램은 `examples/install/rcm-install.sh` 와 `python -m remote_ci_monitor.install` 이다.
- 코디네이터를 자동으로 올리지 않는다. 웹에 「새 판으로 올리기」 버튼도 두지 않는다(§4.8 의 「버튼을 두지 않는 까닭」).
- 「첫 설치가 코디네이터가 된다」 는 규칙과 코디네이터 교체는 M9 의 것이다. M8 은 M9 의 함수를 부른다(569). SSH 키 교환은 M10 의 것이다. M8 은 M10 의 관리자 단계를 자기의 한 번의 승격 안에서 돌린다(570). 기기 목록과 삭제는 M5z 의 것이고 「끊기」 버튼은 M10 과 M12 의 것이다.
- 설치가 끝난 뒤에 어떤 도구가 코디네이터와 어긋나게 되어도 그것을 고치지 않는다. 코디네이터의 웹이 「불일치」 를 보이고 그 컴퓨터에서 줄을 다시 실행하면 다시 설치한다. 요구 10 은 「설치 마지막에」 라고 했고 오너의 M8-3 메모는 「서브워커 설치할때」 라고 했다.
- Windows 스크립트를 바꾸지 않는다(M5y PR9). WSL 스크립트도 바꾸지 않는다(#350).
- Rust 를 기본 워커로 하지 않는다(378). 공개하는 `rcmw` target 을 늘리지 않는다(370).
- DB 버전, `/api/status`, 워커 프로토콜, `release.yml` 을 바꾸지 않는다.
- `[[tools]]` 의 텍스트 `install` 을 실행하지 않는다. 코디네이터가 주지 않은 명령을 실행하지 않는다. 설치 프로그램 전체를 root 로 돌리지 않는다.
- macOS 에서 로그인 없이 부팅 뒤에 시작하게 하지 않는다(H8).

### 1.5 2판의 사람 손 단계가 3판에서 가는 곳

2판이 사람에게 맡기던 단계를 하나씩 셋으로 가른다. (가)는 자동으로 한다. (나)는 화면의 버튼이나 확인 하나로 한다. (다)는 그래도 사람 손이 필요하다. 「2판의 단계」 칸에 적은 결정 번호와 IN 번호는 2판의 것이다.

| 2판의 단계 | 3판 | 어떻게 · 왜 |
|---|---|---|
| Linux 의 `sudo loginctl enable-linger` 줄을 찍는다(559, `setup.py:74-77`) | (가) | 한 번의 승격 안에서 한다(579), IN104 |
| Python 3.11.4 이상을 사람이 설치한다(552) | (가). 공식 패키지가 없을 때만 (다) | brew 는 사용자 권한으로 돌린다. 아니면 python.org pkg 나 배포판 패키지를 한 번의 승격으로 설치한다(IN44 · IN86 · IN87) |
| 한 대만 답해도 목록에서 고른다(556, IN2) | 한 대면 (가), 여러 대면 (다) | 오너가 승인한 원칙 3. 여러 대일 때가 H5 다 |
| 찾지 못하면 멈추고 주소를 친다(556) | (가) | 코디네이터가 된다, M9-1 (b)(IN101) |
| 막히면 주소를 친다 | (가) + OS 의 창 | H2 를 기다렸다가 다시 검색한다(IN80). 검색이 막힌 채로는 코디네이터가 되지 않는다(IN81) |
| setup 의 역할 질문 | (나) | 코디네이터의 「근처 기기」 창에서 워커 · 클라이언트와 풀을 고른다(`index.html:236`, `setup.py:1632-1637`) |
| 도구 목록을 찍기만 하고 실행하지 않는다(563) | (나) 허락 한 번 | IN39 · IN88~IN93 |
| 이미 있는 `server.toml` 에 더할 `worker_binaries_dir` 줄을 찍는다(IN52) | (가) | 설치 프로그램이 쓴 파일이면 키를 더한다(IN52) |
| admin 토큰을 `RCM_TOKEN` 에서 얻는다(566, IN56) | (가) | 만들고 폐기한다(IN56 · IN102 · IN103) |
| 올리기 전에 `gc --dry-run` 줄을 권한다 | 뺌 | 필요 없다. 서버의 백업이 있다(F41) |
| DB 가 바뀌었으면 «Going back» 의 줄(IN76) | (나) 확인 한 번 | H7 |
| pipx 설치가 있으면 지우는 줄(555, IN71) | 워커 · 클라이언트는 (가), 코디네이터는 (다) | 코디네이터는 DB 마이그레이션 위험이 있다. operating 의 «Upgrade» 를 따른다 |
| 끝에 지우는 줄을 찍는다(571) | (가) | `--remove`. M10 은 `remove_service` 를 부른다 |
| `export PATH=…` 줄 | 뺌 | 서브에서는 아무도 `rcm` 을 치지 않는다. 서비스는 절대 경로를 쓴다. `rcm` 이 어디 있는지는 안내 한 줄이 말한다 |
| Local Network: 「allow, then restart the worker」(`docs/operating.md:1488-1489`) | (가) 다시 시작 + OS 의 창 | 등록될 때까지 설치 프로그램이 서비스를 다시 시작한다(IN105) |
| SSH 너머에서 `launchctl bootstrap` 이 실패한다(GUI 세션 없음) | (다) | launchd 에는 로그인 세션이 필요하다(`docs/m5t-workplan.md:306`) |
| WSL: 대신 ps1 을 실행한다(573) | (다) | Windows 쪽의 일(작업, 포트 프록시)은 WSL 밖에 있다. #350 의 ps1 이 정본이다 |
| 토큰이 발급됐는데 저장되지 않으면 관리자가 폐기한다(IN35) | 문구는 그대로다. 줄을 다시 실행하면 다시 knock 하고 코디네이터의 창이 교체를 권한다(`app.js:3924` 의 폼 `replace`) | 실패한 길에서만 나온다 |

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 계획, PR1~PR5) | setup 이 먼저 찾는 절차, `mdns.search_servers`(M9 PR1 과 함께 쓴다), `/worker/spec` 의 `probes[].reference` 와 `tools[]` 의 설치 키, `[[tools]]` 의 `install_argv` · `install_admin` · `version_capture`, doctor 의 `to_install` · `versions_unknown`, `/api/machines` 의 `coordinator_match`, 웹 기계 절의 「일치 / 불일치 / 견주지 못함」 태그, `examples/install/rcm-install.sh`, `remote_ci_monitor.install`(+ `core/install.py`, `core/pick.py`), 한 번의 승격, Python 설치, 도구 설치, 넘겨받기와 `--remove`, `worker_binaries_dir`, 코디네이터 설치(M9 가 들어올 자리)와 다시 실행해 올리기, 가드 규칙, 문서. M11 이 요청한 것도 한다(§4.7 · §10). 코디네이터 설치가 찾은 도구의 버전 프로브를 켜는 일(PR5)과 템플릿 목록의 설치 명령(PR2)이다. 도구를 설치한 뒤에는 코디네이터가 새 값을 바로 보도록 워커를 한 번 다시 띄운다(PR4) |
| M11(2026-12-03 에 메인 세션을 거쳐 요청) | 565 가 켜는 프로브가 있어야 한다. 프로브가 없으면 모든 컴퓨터의 지문이 같아(`core/capability.py:165-175`) 재사용이 꺼진 채로 있다. M8 이 사람 없이 프로브를 켠다. M11 은 `server.toml` 을 직접 쓰지 않는다 |
| 다른 세션 | M9 PR1(`search_servers` · `World.search` · 첫 역할 판정. 설치 프로그램이 이 판정을 부른다, 569)과 PR4(M8 의 서비스 등록을 다시 쓸 수 있다). M10(자기 sshd 단계를 `EXTRA_ADMIN_STEPS` 에 넣고 `install.remove_service` 를 부른다). M12(워커 카드가 이 태그를 다시 쓸 수 있다. 서브의 「끊기」 버튼). M5z(기기 목록, `app.js` 의 근처 기기 구역). M5y PR6(`setup.py` · `doctor.py` · `core/doctor.py`)과 PR9(네이티브 Windows 설치). M7(`config.py` · `capabilities.py` · `core/doctor.py` · `app.js` 를 함께 고친다) |
| 오너 | 실기 행을 둘째 Mac 과 Linux 기기에서 돌린다(`rcm/ci` 는 macOS 에서만 돈다). 릴리스한다. 운영은 지금 있는 손 절차 Upgrade 로 올린다(운영은 editable 체크아웃이다, 567) |
| 릴리스 커밋(메인 세션) | `rcm-install.sh` 에 버전과 `PY_PKG_VERSION` · `PY_PKG_SHA256` 을 `__version__` 과 함께 찍는다. README 에 한 줄을 넣는다(575). 릴리스 뒤에 IN67 을 돌린다 |

## 3. 실측과 코드 제약

아래 표는 모두 기준 커밋 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 의 코드와 문서를 읽어 확인한 사실이다. 이 판에서 잰 값은 없다. 재지 않은 수는 `—` 로 두고 재는 방법을 §3.2 에 적었다. 다른 절은 F 번호로 이 사실을 가리킨다. F1~F62 는 2판과 같고 **(3판)** 으로 표시한 칸만 바뀌었다. 칸에 남아 있는 **(2판)** 표시는 2판이 1판에서 바꾼 곳이다. F63~F88 은 3판에서 더한 사실이다. M9 · M10 · M12 의 명세에서 읽은 사실은 머지되지 않은 커밋의 줄이고 그 커밋을 칸에 적었다.

### 3.1 코드에서 확인한 사실

| # | 사실 | 자리 | 설계에 미치는 것 |
|---|---|---|---|
| F1 | `rcm setup` 의 종료 코드는 0 · 1 · 2 · 130 이다 | `setup.py:80` | 설치 프로그램은 같은 뜻을 다시 쓰고 자기 종료 코드도 0/1/2/130 으로 둔다(561) |
| F2 | setup 은 설치 줄을 찍기만 한다: `next — install and start the service yourself (setup registers nothing)`. 그 줄은 `core.install_commands` 가 만든다(`cp -n`, `cmp -s … &&` 뒤 시작) | `setup.py:2182`, `core/setup.py:564-596` | 등록은 설치 층에 두고 `install_commands` 의 논리를 다시 쓴다(559). setup 은 그대로이므로 `tools/guard_production.py` 의 setup 규칙도 그대로다 |
| F3 | 표준 라벨은 `com.remote-ci-monitor.server` / `.worker` 이고 systemd 는 `rcm-server` / `rcm-worker` 다 | `core/setup.py:36-45` | 설치 프로그램은 setup 의 라벨을 쓴다. **(3판)** 표준 라벨을 쓰는 옛 pipx 워커 · 클라이언트 설치는 넘겨받는다(555, IN71) |
| F4 | `setup._check_production` 은 이 컴퓨터의 rcm 서비스가 쓰는 곳에 쓰기를 거절한다(결정 352). 종료 1 이다 | `setup.py:1087-1122` | 설치 프로그램은 setup 을 부르므로 이 거절을 물려받는다. 그보다 앞서 도는, 컴퓨터 전체를 보는 거절을 하나 더 둔다. **(2판)** 이 거절은 wheel 을 임시 폴더에서 검사한 뒤, 그 폴더 밖에 무엇을 쓰기 전에 돈다(555) |
| F5 | `World` 가 바꿔 끼우는 지점이다: `interactive` `:596`, `find_rcm` `:602`, `services` `:603`, `discover` `:613`, `in_wsl` `:617` | `setup.py:588-617` | 고르기 목록은 주입할 수 있는 `search` 필드를 받는다(M9 PR1 과 같은 이름, F58). 설치 프로그램은 `find_rcm` 에 `<root>/current/bin/rcm` 을 주입해 서비스 파일이 올리기 뒤에도 맞게 한다(553). **(2판)** 코디네이터 역할에서는 `worker_binaries_dir` 도 주입한다(565, F56) |
| F6 | `find_rcm` 은 실행 중인 실행 파일, 없으면 Python 옆의 `rcm`, 없으면 PATH(경고와 함께) 순으로 찾는다 | `setup.py:101-116` | 주입하지 않으면 서비스 파일이 버전이 든 경로를 적게 되고, `current` 를 바꾼 뒤에 깨진다 |
| F7 | 대화형 URL 질문은 `coordinator URL` 이다. `--server` 없는 `--knock` 은 None 을 돌려준다(LAN 모드) | `setup.py:1196-1202` | **(3판)** TTY 에서는 먼저 검색하는 절차가 이 자유 입력 질문을 대신한다(556) |
| F8 | knock 의 LAN 모드: 30 초마다 `discover()` 를 부르고, 찾은 코디네이터 8 곳까지 `knock_secret` 을 실은 `POST /pair/knock` 을 보낸다. 검색에서 난 예외는 0 곳으로 센다 | `knock_client.py:438-451`, `:42-56` 상수, `:498-520` | 기기 비밀이 답한 모든 곳에 간다. 가짜 `_rcm._tcp` 도 받는다. **(3판)** 하나뿐인 응답기에 보내는 것은 지금의 LAN 모드보다 넓지 않다(F83) |
| F9 | `mdns.discover` 는 소켓을 못 열면 `[]` 를 돌려주고 보내기가 실패하면 보내기를 멈춘다. **(2판)** `(name, port)` 마다 첫 `Found` 를 두고 그 답에 `ips` 가 없을 때만 바꾼다. 주소를 합치지는 않는다 | `mdns.py:536-588`(`:546-548`, `:557-558`, `:579-581`) | 막힘과 없음이 똑같이 보인다. 그래서 새 `search_servers` 를 둔다(557). `(name, port)` 마다 한 줄인 것은 이미 그렇다. **여러 답의 주소를 그 줄에 합치는 것은 `search_servers` 의 새 동작이다**(IN4) |
| F10 | `search_knocks` 는 이미 `KnockSearch(found, error, dropped)` 를 돌려주고 LAN 구간의 errno 를 기록한다 | `mdns.py:422-535` | `search_servers` 는 그 오류 규칙을 그대로 따른다(같은 `_send_query` `legs`, `mdns.py:590-636`) |
| F11 | `BLOCKED_CODES = {EHOSTUNREACH, ENETUNREACH, EPERM, EACCES}`, `LOCAL_NETWORK_HINT` | `mdns.py:62-66` | 막힘 줄과 macOS 안내는 이 상수들을 다시 쓴다 |
| F12 | 안내 문구 `DISCOVER_NONE_HINT` · `DISCOVER_ADDRESS_HINT` · `WSL_MULTICAST_HINT`, `_in_wsl()` | `cli.py:447-467` | 고르기 목록은 이것들을 읽기만 하려고 가져다 쓴다(M8 은 `cli.py` 를 고치지 않는다) |
| F13 | `rcm discover --json` 의 키는 `name host port ips address version lanes` 이고, 찾은 것이 없으면 종료 1 이다 | `cli.py:4988-5011` | 바이트 하나까지 그대로여야 한다(IN14) |
| F14 | WSL 설치 스크립트는 코디네이터가 정확히 한 대 답하면 저절로 고른다. 없으면 `no coordinator answered on this network` 라고 말한다 | `examples/windows/install-rcm-worker.ps1:336-358` | **(3판)** M8 도 이제 같은 규칙을 쓴다(556). 「no coordinator answered」 문구도 같은 것을 쓴다 |
| F15 | WSL 설치 스크립트는 `pipx install --force git+…@v<ver>` 로 rcm 을 설치하고 0.15.0 보다 옛 코디네이터를 거절한다(knock) | `examples/windows/rcm-wsl-setup.sh:275-286`, `install-rcm-worker.ps1:361-374` | M8 에서는 버린 안이다(git 이 필요하고 digest 가 없다) |
| F16 | 코드는 플래그로 받지 않는다: TTY 에서는 글자가 보이지 않는 입력으로, 아니면 stdin 한 줄로 받는다 | `setup.py:1252-1266` | `curl … \| sh` 로 돌 때 스크립트는 `/dev/tty` 를 열 수 있으면 그것을 Python 에 넘기고 코드를 스스로 읽는 일은 절대 없다(IN28 · IN29). **(3판)** knock 은 코드를 stdout 에 보이고 아무것도 읽지 않는다(IN73) |
| F17 | 토큰은 발급됐는데 파일을 쓰지 못했을 때의 문구: `issued as '<name>' but not saved — on the coordinator: rcm token revoke <name>, then open a new window` | `setup.py:1699-1704` | 설치 프로그램은 이 문구를 그대로 둔다 **(2판)**(scenario-author 의 질문 AQ-13 의 기본값: 관리자가 폐기한다) |
| F18 | 워커가 등록됐다는 판정은 `the worker is registered with the verified coordinator` 다. `proof_expired` / `proof_reused` 는 `registering again`(경고)이다 | `pair_state.py:293-294`, `:101-102`, `:301-305` | 워커 역할에서 설치 프로그램의 「됐다」는 60 초 안에 그 ok 행이 나오는 것이다(560). 아니면 이유를 댄다 |
| F19 | 짝짓기 챌린지는 서버의 시계로 만들고 서버의 시계로 **검사도** 한다(hello 의 `make_challenge(… now …)`, 등록 때의 `register_proof_verdict(… now)`) | `pairing.py:468-469`, `pairing.py:1117-1120`, `core/pairing.py:156-158` | 컴퓨터 사이의 시계 차이로는 증명이 만료되지 않는다. 그래서 scenario-author 의 IN16(시계) 행을 뺐다(§12) |
| F20 | 서버는 자기 클라이언트 wheel 을 지어 익명으로 내준다(`/client/<name>`, 읽기 규칙은 `/api/status` 와 같다). `/api/health` 에 `client_wheel` `{path, sha256, bytes}` 가 있다 | `server.py:5472-5543`, `:5665-5666`, `:6397-6401`, `:6721-6745` | GitHub 없이 설치 프로그램에 wheel 을 줄 수 있는 길이지만 버렸다. 짝짓기 전에는 서버가 누구인지 증명되지 않았는데 설치 프로그램이 그 서버의 코드를 실행하게 된다(551) |
| F21 | 따라가기는 서버의 코드를 실행한다. sha256 은 전송 검사이고 위조를 막는 증명이 아니다. 토큰은 hello 로 확인한 서버에만 보낸다 | `follow.py:12-15`, `:677-710` | 첫 설치는 확인되지 않은 서버에서 코드를 받으면 안 된다(551). 짝지은 뒤의 따라가기는 M5q 의 길이다 |
| F22 | editable 설치는 따라가지 않는다(`install_kind` → `editable`) | `follow.py:460-477`(`:475-476`), `docs/configuration.md:1755` | 설치 프로그램은 editable 설치를 관리하기를 거절한다(567, IN60) |
| F23 | `/worker/spec` 은 worker_protocol, generation, probes `{name, argv, timeout_seconds}`, presets, tools `{name, docs, install}` 를 싣는다. 코디네이터가 잰 값은 없다 | `capabilities.py:375-425` | `probes[].reference` 를 더한다(564). **(3판)** `tools[]` 에 키 셋을 더한다(563) |
| F24 | `/api/machines` 는 워커 토큰을 거절한다 | `server.py:6231-6236` | 지금은 워커가 코디네이터의 프로브 값을 읽을 수 없다. 그래서 그 값은 `/worker/spec` 으로 가야 한다. **(2판)** 그러면 워커 토큰이 읽을 수 있는 것이 넓어진다. **(3판)** 이 넓힘은 564 에 적었다 |
| F25 | 코디네이터는 로컬 레인이 있을 때만 `@local` 프로브를 잰다 | `capabilities.py:451-457` | `coordinator` 역할만 하는 서버(레인 0)에서는 `reference` 가 `null` 이다 **(2판 번호)**(IN17). 거기서는 모든 버전이 「견주지 못함」 이다(IN62 · IN63) |
| F26 | 프로브 값은 정규화한 문자열이다. 120 자 이하, 처음 2 줄, 제어 글자 제거 | `core/capability.py:58-63` | **(3판)** 「일치 / 불일치」 는 이 문자열을 글자 그대로 견준 결과다(오너의 답 M8-3 (a)). **(2판)** 처음 두 줄에 든 제작사 · 빌드 · OS 글 때문에 같은 버전이 「불일치」 가 될 수 있다. 그 줄은 두 값을 모두 보인다 |
| F27 | 머신 문서에는 프로브마다 `value` 가 있다(`@local` 포함) | `capabilities.py:911-923` | `reference` 의 출처는 `@local` 보고의 값이다 |
| F28 | doctor 의 도구 안내는 OS 키, 없으면 `any`, 없으면 빈 값이다. `[[tools]]` 의 키는 `name docs install` 이고 OS 키는 `TOOL_OS_KEYS` 다 | `core/doctor.py:202-222`, **(3판)** `config.py:1119` | 「설치할 것」은 `hint_for` 를 고치지 않고 쓴다(IN19 · IN20). Windows 는 `any` 만 받는다(M5y 470) |
| F29 | doctor JSON: `presets[].missing`, `probes`, `problems`, `undecided`, `exit`, `doctor_version`(키는 더하기만 한다) | `doctor.py:2063-2087`, `core/doctor.py:248-260` | `to_install`, **(2판)** `versions_unknown`, `probes[].reference` 키를 더하고 doctor_version 은 그대로 둔다(563 · 564) |
| F30 | doctor 의 종료 규칙은 1 > 3 > 0 이다 | `core/doctor.py:101-108` | `to_install` 과 `versions_unknown` 은 이 규칙에 들지 않는다 **(2판 번호)**(IN25) |
| F31 | doctor 의 파서는 모르는 키를 무시한다(`shape_problem` 은 정해진 키만 검사한다) | `doctor.py:1429-1458` | `reference` 는 옛 doctor 에 안전하다 **(2판 번호)**(IN18) |
| F32 | Rust 워커는 `/worker/spec` 을 읽는다. `rust/` 어디에도 `deny_unknown_fields` 가 없다 | `rust/rcmw/src/client.rs:118-154`, `:267`. `rust/` 에서 `deny_unknown_fields` 를 grep 하면 0 건 | 더하는 키는 `rcmw` 에 안전하다 **(2판 번호)**(IN18 이 cargo 시험으로 확인한다) |
| F33 | 서버가 내주는 `rcmw` target 은 `("aarch64-apple-darwin",)` 이다. 라우트는 `/worker/binary/` 다. 404 `no_worker_binary` → Python 워커 줄 | `worker_binaries.py:54-60`, `worker_launch.py:416` | 설치 프로그램은 그 target 하나를 둔다(565) |
| F34 | 공개된 `rcmw` 가 없는 target 에서 `rust_binary` 도 없는 Rust 워커는 종료 2 로 멈춘다(Python 으로 내려가지 않는다) | `worker_launch.py:245-257`, `docs/configuration.md:1705-1710` | scenario-author 의 IN13 (a) 는 Python 으로 내려갈 것이라 기대했는데 틀렸다. 실제 동작을 적은 비회귀 행으로 남겼다(IN50, §12) |
| F35 | `worker_binaries_dir` 의 배치는 `<ver>/<target>/rcmw` 와 `<ver>/SHA256SUMS` 다. 서버는 기동 때 읽는다. 기본값 `""` 이면 라우트가 404 로 답한다 | `docs/configuration.md:1679-1700`, `config.py:165-167` | 설치 프로그램은 정확히 이 배치로 쓴다(565). 키를 적어야 하고 적지 않으면 아무것도 내주지 않는다(F56) |
| F36 | 릴리스 자산은 `dist/*`(sdist + wheel), `rcmw-aarch64-apple-darwin`, 그리고 `aarch64-apple-darwin/rcmw` 줄**만** 있는 `SHA256SUMS` 다 | `.github/workflows/release.yml:184-208`, 머리 `:9-12` | wheel 은 API digest 로 검사한다(551, M5y F45 `docs/m5y-workplan.md:199`). rcmw 는 SHA256SUMS 로, SHA256SUMS 는 API digest 로 검사한다(565). 릴리스 워크플로는 바꾸지 않는다 |
| F37 | `pyproject` 는 `name = "remote-ci-monitor"`, `requires-python = ">=3.11.4"` 다. README 는 git 에서 pipx 로 설치하고 PyPI 는 없다 | `pyproject.toml:6`, `:13`, `README.md:66-90` | 부트스트랩은 Python 3.11.4 이상을 찾아야 한다(552). wheel 자산의 이름은 `remote_ci_monitor-<ver>-py3-none-any.whl` 이다 |
| F38 | 짝짓기에는 `hashlib.scrypt` 가 필요하다(`PAIR_NO_SCRYPT`) | `setup.py:1225-1228`, `:2303-2306` | 부트스트랩은 venv 를 만들기 전에 scrypt 를 확인한다(552) |
| F39 | `LINGER_LINE`(`sudo loginctl enable-linger $USER`) | `setup.py:74-77` | **(3판)** 설치 프로그램은 이 줄을 찍지 않고 한 번의 승격 안에서 `loginctl enable-linger <user>` 를 실행한다(559) |
| F40 | `rcm pause` / `resume` 에는 admin 토큰이 필요하다 | `server.py:6291-6295` | 코디네이터 올리기에는 admin 토큰이 필요하다. **(3판)** 그 토큰은 설치 프로그램이 만든다(566, IN56) |
| F41 | 마이그레이션은 `<data_dir>/backup/rcm.sqlite3.v<old>.bak` 를 쓴다. 쓰지 못하면 기동을 거절한다 | `store.py:830-836`, `docs/operating.md:680-686`. 기존 시험은 `tests/test_store_m5i.py`, `tests/test_store_m5p.py` | 백업은 서버가 이미 하는 동작이고 시험도 이미 있다. M8 은 그것을 다시 단언하지 않는다(§12 의 r1b-12). **(3판)** 확인을 받고 되돌릴 때 다시 넣는 파일이 이 백업이다(H7) |
| F42 | `DB_VERSION = 27` | `store.py:88` | 바꾸지 않는다. 1.0.0 의 다른 묶음이 올릴 수는 있지만 M8 은 올릴 일이 없다. 그래서 M8 의 시험은 실제 스키마 올림에 기댈 수 없다 |
| F43 | setup 은 DB 에 연결하지 않고 헤더를 읽는다(`db_header_version`) | `setup.py:725-741` | 설치 프로그램은 되돌리기 판정에 이것을 다시 쓴다(연결하지 않으므로 마이그레이션도 없다). **(2판)** None 을 돌려줄 수 있다(F49) |
| F44 | operating 의 Upgrade 단계: 미리 보기, `rcm pause`, running · cancelling · uploading 이 없는지 확인, 정지, 사본, 코드 옮기기, 시작(백업), 확인, resume | `docs/operating.md:645-689` | **(3판)** 결정 566 이 설치 프로그램 자신의 배치에서 이 절차를 자동으로 한다. `gc --dry-run` 줄은 권하지 않는다(§1.5). 따로 뜨는 사본도 뜨지 않는다. 서버의 백업(F41)이 그 사본이다 |
| F45 | 가드는 `rcm setup` 을 `core.setup.where` 로 읽고, 단순한 꼴이 아닌 setup 명령을 거절한다 | `tools/guard_production.py:20-28`, `:2664-2680`, `_plain_setup` `:3219` | 설치 프로그램은 `rcm setup` 이 아니다. 그래서 가드에 자기 규칙이 필요하다(572) |
| F46 | 코디네이터를 올린 뒤 워커의 따라가기: 잡을 끝내고 새 버전으로 다시 시작한다 | `docs/configuration.md:1749-1758`, `docs/operating.md:1082` 절 | IN61 은 비회귀 행일 뿐이다 |
| F47 | WSL 에서 한 번 실행으로 설치하는 스크립트가 있다(#350) | `CHANGELOG.md` origin/dev `[Unreleased]` 28-41 줄, `examples/windows/install-rcm-worker.ps1` | WSL 안에서 돈 sh 설치 스크립트는 그쪽을 가리킨다(573) |
| F48 | M5y PR9(네이티브 Windows 설치)는 아직 짓지 않았다: `worker_install` / `winhop` 이 `src` `tests` `examples` 에 0 건이다 | 기준 커밋에서 grep | M8 은 거기에 기대면 안 된다. M5y PR9 가 고르기 목록을 물려받는다(574) |
| F49 | `db_header_version` 은 파일이 없거나, sqlite 가 아니거나, **`-wal` 이 비어 있지 않으면** None 을 돌려준다. 스토어는 WAL 로 돈다 | `setup.py:725-741`(`:736-739`), `store.py:1341` | 되돌리기는 헤더를 **읽을 수 있고 그대로일** 때만 한다. None 은 모른다는 뜻이다. 모르면 되돌리지 않고 «Going back» 의 줄을 찍는다(566, IN57) |
| F50 | 큐 멈춤은 DB 에 저장된다(`server_state` 의 키 `paused`, `{by, at}`). `/api/status` 에 보이고 재시작 뒤에도 남는다 | `store.py:5688-5701`, `server.py:5400-5405`, `server.py:1132` | 올리기 일지는 자기가 건 멈춤의 `paused.at` 을 적는다. 다시 실행한 설치 프로그램은 그 값으로 자기가 건 멈춤과 운영자가 건 멈춤을 가린다(566, IN64) |
| F51 | `/api/whoami` 는 요청한 쪽의 토큰에 `{name, admin, kind}` 로 답한다 | `server.py:6164-6167` | 큐를 멈추기 전에 admin 인지 확인한다(IN56) |
| F52 | `/api/health` 는 토큰이 필요 없다 | `server.py:6156-6160` | 코디네이터 역할의 「됐다」 는 자기 주소의 `/api/health` 가 `version == <ver>` 로 답하는 것이다(560, IN66) |
| F53 | `scan_homes()` 는 `[Path.home(), account_home]` 이다. passwd 의 홈은 임시 `HOME` 아래에서도 늘 살핀다. `World.services = scan_services` 다 | `setup.py:267-278`, `setup.py:543-578`, `setup.py:603` | 설치 시험은 서비스 스캔을 주입해야 한다. 임시 `HOME` 만으로는 빌드 머신의 운영 LaunchAgent 가 보인다(§7.3) |
| F54 | 찾은 서비스에는 `venv` 와 `checkout`(editable 의 원본)이 있다 | `core/setup.py:982-998` | 올리기 관문은 돌고 있는 프로세스가 아니라 **설치된 서비스 파일**을 읽는다(venv 가 `<root>/versions/` 아래이고 checkout 이 없다). 정지한 서비스도 통과한다(566). **(3판)** 넘겨받기도 같은 필드를 읽는다(pipx venv 이고 checkout 이 없다) |
| F55 | `version`, `doctor`, `setup` 은 서버를 따라가지 않는다 | `follow.py:83-85`(`NO_FOLLOW_COMMANDS`) | 설치 프로그램의 버전 확인과 doctor 실행은 설치된 venv 를 잰다(지적 r1b-7 은 받아들이지 않았다) |
| F56 | setup 은 `core.setup.server_toml` 로 `server.toml` 을 만든다. 이 함수는 `set_value` 로 템플릿의 줄을 고친다(`commented=True` 면 `# key = …` 줄을 살린다). 템플릿에는 `# worker_binaries_dir = …` 줄이 정확히 하나 있다. 부르는 곳은 `setup.py:1810` 이다 | `core/setup.py:307-327`, `src/remote_ci_monitor/templates/server.toml:74`, `setup.py:1810` | `worker_binaries_dir` 은 setup 을 거쳐 넘긴다(새 `World` 필드와 `server_toml` 의 키워드 인자). 그래서 첫 기동 전에 **setup** 이 쓰는 파일에 키가 든다. **(3판)** 이 일은 PR5 가 하고 `setup.py` 와 `core/setup.py` 는 PR5 의 shared 파일이다. 설치 프로그램이 쓴 옛 파일에는 같은 `set_value` 로 키를 더한다(565, IN52) |
| F57 | 릴리스 잡은 릴리스가 이미 있으면 `--clobber` 로 자산을 다시 올린다 | `.github/workflows/release.yml:205-206` | API digest 는 GitHub 가 지금 내주는 파일이 무엇인지를 증명한다. 자산과 같은 계정에서 나오는 값이고 서명이 아니다(§9) |
| F58 | M9 명세(머지 전, 커밋 `e749d38e`)는 PR1 에서 같은 `mdns.search_servers(timeout=1.5, *, sock_factory=None, clock=time.monotonic, mdns_port=MDNS_PORT) -> ServerSearch(found, error)` 와 `World.search` 를 정의하고 「M8 의 setup PR 과 `setup.py` · `core/setup.py` · `mdns.py` 가 겹친다 → PR1 먼저」 라고 적는다. M9 의 PR4 는 M8 이 먼저 머지되면 M8 의 서비스 등록을 다시 쓴다 | `docs/m9-workplan.md:205-206`, `:571`, `:589`(`e749d38e` 에서) | 머지 순서를 정하고 서명을 하나로 둔다(§5) |
| F59 | M5y PR9 의 시작 조건은 「PR7 머지, PR #345 머지, `feat/wsl-worker-one-command-install` 머지」 다. M8 PR1 은 들어 있지 않다. PR9 도 `CONTRIBUTING.md` 「Releasing」 에 더한다 | `docs/m5y-workplan.md:771` | 순서는 M8 쪽만 묶는다. 늦게 머지하는 쪽이 맞춘다(§5) |
| F60 | 집안 규칙: 주석은 한국어다. 지금 있는 WSL 셸 스크립트의 주석도 한국어다 | `AGENTS.md:11`, `examples/windows/rcm-wsl-setup.sh:2-10` | `rcm-install.sh` 는 주석을 한국어로, 출력을 영어로 쓴다. 「ASCII 만」 규칙은 없다(1판의 규칙을 버렸다) |
| F61 | operating 의 Upgrade 3 단계: 큐를 멈춰도 제출은 막히지 않는다. 확인과 정지 사이에 올리기 시작한 잡은 정지가 취소한다. 그 사이에 시각이 닿는 예약 잡은 `expired` 로 끝난다 | `docs/operating.md:667-673` | 설치 프로그램은 마지막 확인 바로 뒤에 정지하고 큐를 멈추기 전에 두 위험을 말한다(566) |
| F62 | WSL 설치 스크립트에는 잠금이 없다. setup 의 스캔은 읽을 수 없는 폴더를 거절한다(닫힌 쪽) | `examples/windows/rcm-wsl-setup.sh`(`flock` 없음), `setup.py:557-560` | 설치 프로그램은 자기 잠금을 잡는다(553, IN78) |
| F63 | 코디네이터의 「근처 기기」 창이 종류(worker / client)와 풀을 고른다. 코디네이터가 다른 종류를 고르면 setup 이 계획을 다시 세운다: `the coordinator chose {kind} for this machine (you asked for {asked})` | `web/index.html:236-242`, `web/app.js:8542`, `setup.py:1632-1637` | 설치 프로그램은 서브에서 역할을 묻지 않는다. 워커가 되겠다고 청하고 코디네이터의 화면이 정한다(§1.5) |
| F64 | 기기 화면은 `this machine: … asks to be a <role>` 과 `code: … — type it on the coordinator's web page (Nearby tab), next to <name> · <short>` 를 보인다. 어느 코디네이터인지는 적지 않는다 | `knock_client.py:204-209` | 코디네이터를 저절로 찾았을 때는 화면에 어느 코디네이터인지(이름 · 주소)를 더한다(IN1) |
| F65 | `[[tools]]` 의 키 집합은 닫혀 있다: `_TOOL_KEYS = {"name", "docs", "install"}`. 모르는 키는 `ConfigError` 다. 글의 규칙은 `_tool_text` 다(한 줄, 300 자 이하, 제어 글자 없음) | `config.py:1120`, `:1173-1175`, `:1126-1146` | 새 키는 저마다의 검사와 함께 `_TOOL_KEYS` 에 들어간다(IN94). argv 의 원소는 모두 `_tool_text` 를 통과해야 한다 |
| F66 | `ToolHint(name, docs, install)`. docstring 은 「표시 전용 … 실행하지 않고 sudo 로 설치하지도 않는다」 다 | `config.py:179-187` | 필드를 더한다. 뒤집는 결정이 적혀 있는 곳이 이 docstring 이다(563) |
| F67 | `/worker/spec` 의 `tools[]` 는 `{name, docs, install}` 이다 | `capabilities.py:421-424` | 키 셋을 더한다. 더하기만 한다 |
| F68 | 머신의 프로브 dict 는 `{state, value, previous}` 다. `host` 는 인증된 쪽에만 주고 지문은 읽는 모두에게 준다 | `capabilities.py:892-924` | `coordinator_match` 가 새로 드러내는 것은 없다(IN95) |
| F69 | 웹의 `probeShort` 는 첫 버전 토큰을 보이고 `probeSummary` 는 `<name> <value>` 를 잇는다 | `web/app.js:1116-1136` | 태그는 거기에 그린다(PR2 의 구역, §5) |
| F70 | 결정 3 「등록된 프리셋만. 임의 명령 없음, 셸 보간 없음」 | `PLAN.md:657` | 잡은 그대로다. 설치 프로그램이 도구를 실행할 때는 argv 로만 하고 셸은 절대 쓰지 않는다(IN39 · IN85) |
| F71 | `rcm token add <name> --admin` 은 비밀을 stdout 에 한 번 찍는다. `token revoke <name>` 이 있다 | `cli.py:6958-6970`, `:5705-5716`, `:5734-5738` | 올리기는 옛 빌드로 자기 admin 토큰을 만들고 폐기한다(566) |
| F72 | Local Network: 허용 여부는 프로세스마다 판정된다. 워커 로그에는 `register: … — retrying in 5s` 가 거듭 남는다. 문서는 허용한 뒤 워커를 다시 시작하라고 한다 | `docs/operating.md:1465-1489`, `remote_worker.py:2671`, `:2753` | 창이 뜬 뒤에는 설치 프로그램이 서비스를 스스로 다시 시작한다(IN105) |
| F73 | M5t 가 등록을 손으로 하게 둔 까닭은 셋이다. gui bootstrap 에는 로그인 세션이 필요하다. Local Network 창이 뜬다. `enable-linger` 에는 sudo 가 필요하다 | `docs/m5t-workplan.md:306` | 하나씩 답한다. 로그인은 H8, 창은 H2, sudo 는 한 번의 승격(579)이다 |
| F74 | 「iOS 서명 워커는 LaunchDaemon 이 아니라 사용자 LaunchAgent 여야 한다 [미확인]」 | `docs/m5t-workplan.md:630` | macOS 는 LaunchAgent 로 둔다(H8) |
| F75 | doctor 의 `linger` 행(`warn`, `sudo loginctl enable-linger {user}`) | `doctor.py:649-655` | 설치 프로그램이 그 단계를 한 뒤에는 ok 가 된다(IN104) |
| F76 | M9 1판의 PR1 은 첫 역할 판정을 `core/setup.py` 에 두고(거기서의 이름은 `first_role_proposal`) `bind_choices(prefer_lan)` 을 둔다. 오너의 답은 M9-1 (b) 「묻지 않고 메인이 된다」 다 | `m9-workplan.md:571`, `:580`(`e749d38e` 에서). 지금의 `bind_choices(addresses)` 는 `core/setup.py:271` | 설치 프로그램은 역할이 없는 길에서 M9 의 함수를 부른다. 이름은 M9 가 정한다(569) |
| F77 | M10 1판: 「sshd 를 켜는 일은 … rcm 이 하지 않는다」, 결정 620. 「서비스 해제는 M8」 | `m10-workplan.md:31`, `:108`, `:100`, `:688`(`fcfdf730` 에서) | M8 은 `EXTRA_ADMIN_STEPS` 와 `install.remove_service` 를 낸다(570 · 571) |
| F78 | M12 1판: 「설치 안내가 링크를 찍는 일은 M8 소관이다」. M12 의 `app.js` 구역은 요약(`:4529-4606`)과 새 보드 함수들이다 | `m12-workplan.md:202`, `:465`(`c91a8b0b` 에서) | M8 은 `probeShort` / `probeSummary` 안에서만 그린다(§5) |
| F79 | CLT 의 `python3` 는 3.11.4 를 보장하지 않는다(`doctor.py` 의 주석). macOS 의 `/usr/bin/python3` 는 CLT 의 shim 이다 | `doctor.py:1824-1828` | macOS 에서는 보통 Python 을 설치해야 한다(552). 잰 값은 `—` 이다: 새 macOS 27 사용자에서 `/usr/bin/python3 --version` |
| F80 | 하한을 정하는 것은 tarfile 의 data 필터다 | `cli.py:4299-4302`, `doctor.py:228-234`, `materialize.py:147` | 3.11.4 보다 낮은 배포판 Python 은 rcm 을 돌리지 못한다. 공식 패키지에 그 버전이 없으면 (다)다(552) |
| F81 | WSL 설치 스크립트는 배포판 안에서 root 로 linger 를 켠다 | `docs/usage.md:487` | rcm 이 linger 를 스스로 켜는 선례다 |
| F82 | sudo(레포 밖, sudo(8)): 암호를 터미널에서 스스로 읽는다. `-n` 은 절대 묻지 않는다. `-v` 는 sudo 표(ticket)를 새로 고친다. `-k` 는 표를 버린다. 표는 기본으로 터미널마다 따로다 | sudo 설명서. 코드가 아니다 | 승격의 설계(579). 잰 값은 `—` 이다: macOS 27.2 와 Ubuntu 24.04 에서 표의 범위와 기본 시한(root 로 `sudo -V`, PR4 실기 IN108) |
| F83 | LAN 모드는 이미 `knock_secret` 을 응답기 8 곳까지 보낸다. knock 신청을 받아 가려면 코드가 필요하다(`pair_mac(코드 키, …)`) | `knock_client.py:438-451`, `docs/m5w-workplan.md:209-210` | 한 대를 저절로 고르는 것은 그보다 넓지 않다(556) |
| F84 | M5t 「첫 실행 안전」 | `docs/m5t-workplan.md:513` | §1.3 에서 다시 읽었다. 확인은 그 코디네이터의 화면에서 치는 코드다. 그 전에는 인증된 요청도 프로브도 보내지 않는다 |
| F85 | 지문은 프로브의 `(name, state, value)` 를 정렬한 것의 sha256 이다. `[[probes]]` 가 없으면 모든 컴퓨터의 지문이 같다 | `core/capability.py:165-175` | M11(재사용이 기본으로 켜짐)은 프로브가 생길 때까지 컴퓨터를 구별하지 못한다. 그래서 코디네이터 설치가 프로브를 켠다(565, M11 의 요청) |
| F86 | 배포하는 템플릿은 **주석으로 된** 도구 목록으로 끝난다. Flutter, Xcode, CocoaPods, JDK, `sdkmanager`, Node, Python 의 `[[probes]]` · `[[tools]]` 다. `#` 하나로 시작하는 줄은 설정이고 `##` 는 설명이다. 통째로 주석을 풀어도 기동 검사를 통과한다 | `templates/server.toml:295-403`(항목은 `:312` 부터), `examples/server.toml:312`, `docs/configuration.md:1022-1028` | 새 코디네이터에는 사람이 주석을 풀기 전까지 프로브가 없다. 설치 프로그램은 자기가 찾은 도구의 항목을 주석에서 꺼낸다. 목록에 있는 항목만 쓰고 지어내지 않는다(565) |
| F87 | 도구를 실행해도 되는지는 함수 하나가 판정한다(macOS CLT shim 규칙). doctor, 프로브, `measure_tools`, `missing_tools` 가 그 함수를 쓴다 | `runner.py:200`(`tool_blocked`), `docs/m5t-workplan.md:509` | 565 에서 「찾았다」 는 서비스의 `PATH` 에 있고 막히지 않았다는 뜻이다. 프로브가 쓰는 판정과 같다 |
| F88 | 프로브 값은 워커가 재서 보고할 때 코디네이터에 간다(`measure`, `probe_interval_seconds` 마다, 기본 600) | `remote_worker.py:3114`, `templates/server.toml:67` | 도구를 설치한 뒤 설치 프로그램이 워커를 한 번 다시 시작한다. 「일치」 가 최대 10 분을 기다리지 않고 보이게 하려는 것이다. 읽지 않은 것이 있다. 새로 뜬 워커가 첫 주기 전에 보고하는지다. `—` 로 둔다. PR4 가 보고 반복을 읽고 IN111 이 관찰한 결과를 단언한다 |

### 3.2 잰 값

이 판에서 잰 값은 없다. 아래는 재야 할 값과 재는 방법이다.

| 값 | 잰 값 | 재는 방법 |
|---|---|---|
| 깨끗한 macOS 의 Python(`/usr/bin/python3 --version`) | — | 새 Mac 사용자에서 잰다. macOS 에서 Python 을 얼마나 자주 설치하게 되는지를 정한다(552) |
| 「Install Certificates」 를 하기 전 python.org macOS Python 의 HTTPS | — | 새로 설치한 python.org Python 에서 `python3 -c 'import urllib.request; urllib.request.urlopen("https://api.github.com")'`. 받을 때 `curl` 을 쓰는 까닭이다(551) |
| SSH 세션에서 `launchctl bootstrap gui/<uid>` 가 내는 오류 문구 | — | 시험용 Mac 에서 시험 라벨로 SSH 너머로 실행한다. 문구는 결정 562 의 줄에 넣는다 |
| LaunchAgent 로 뜬 Python 워커가 다른 컴퓨터로 갈 때 Local Network 창이 뜨는가, 어느 프로그램 이름으로 뜨는가 | — | 실기 행 IN37 / IN105 를 사람이 화면 앞에서 돌린다 |
| 부트스트랩이 보는 GitHub API 익명 요청 한도 | — | `curl -sI https://api.github.com/repos/monocsp/remote_ci_monitor/releases/tags/v<ver>` 의 `x-ratelimit-limit` 헤더 |
| 등록(워커)이나 `/api/health`(코디네이터)까지 60 초면 충분한가 | — | PR3 · PR5 실기 |
| `remote_ci_monitor.install.bootstrap` 이 시스템 Python 에서 wheel 로 도는가(zipimport) | — | PR3 단위 |
| curl 로 받은 파일의 격리 속성 | — | PR5: 받은 `rcmw` 에 `xattr -l` 을 돌린다 |
| sudo 표의 범위(tty 마다)와 시한, macOS 27.2 와 Ubuntu 24.04 | — | PR4 실기 IN108 |
| sudo 없이 자기 자신에게 하는 `loginctl enable-linger`(polkit `set-self-linger`) | — | PR4 실기: Ubuntu 24.04 에서 SSH 너머로. sudo 없이 되면 이 단계는 승격에서 빠진다 |
| 배포판마다 공식 Python 3.11.4 이상 패키지(Debian 12 `python3` 3.11.2?, Ubuntu 22.04 `python3.11`?) | — | 컨테이너에서 `apt-cache policy python3 python3.11 python3.12`. `PY_PACKAGES` 표를 채운다(552) |
| Safari 로 받은 서명 없는 `.command` 를 macOS 27.2 의 Gatekeeper 가 다루는 방식 | — | PR3 실기. 551 이 더블클릭으로 받는 길을 버린 것을 확인한다 |
| macOS 27 에서 sudo 로 `sshd` 켜기(`launchctl enable system/com.openssh.sshd` 대 `systemsetup -setremotelogin on`, Full Disk Access) | — | M10 이 잰다(M10 의 자리에 들어갈 단계) |

## 4. 설계

소절 제목의 괄호에 그 소절이 따르는 결정 번호를 적었다. 결정마다 오너가 확정했는지 추천인지는 §11 에 있다. 괄호 안의 `IN` 번호는 그 동작을 보는 §7.1 의 행이다.

### 4.1 층과 파일(결정 550 · 553 · 579)

설치 프로그램은 sh 스크립트 하나와 Python 모듈로 이루어진다. `rcm setup` 은 지금처럼 아무것도 등록하지 않고 그 위의 설치 층이 등록한다.

| 층 | 파일(따로 적지 않으면 새 파일) | 하는 일 |
|---|---|---|
| 부트스트랩 | `examples/install/rcm-install.sh`(POSIX sh. 주석은 한국어, 출력은 영어) | 본문 전체가 함수이고 마지막 줄이 `main "$@"` 다(IN74). root 를 거절한다(554). scrypt, venv, ensurepip 가 있는 Python 3.11.4 이상을 찾고 **없으면 설치한다**(552). brew 는 사용자 권한으로 돌리고 python.org pkg 나 배포판 패키지는 `sudo -v` 한 번과 `sudo -n` 으로 설치한다. `mktemp -d` 로 모드 0700 폴더를 만든다. 자기 태그의 릴리스 JSON 을 받는다. wheel 은 정확한 이름과 주소 앞부분으로 고른다. sha256 을 API `digest` 와 견준다(551). 그 wheel 위에서 도는 Python 에 넘긴다. stdin 은 `/dev/tty` 를 열 수 있으면 `/dev/tty` 이고 아니면 `/dev/null` 이다(IN73) |
| 부트스트랩(py, wheel 위에서) | `src/remote_ci_monitor/install.py` 의 `bootstrap()` | 인자를 해석한다. 사전 검사를 한다(555 의 넘겨받기 또는 거절, 567). 잠금을 잡고 표지를 쓴다. `versions/<ver>` 의 venv 를 짓는다. `versions/<ver>/venv/bin/python -m remote_ci_monitor.install` 을 `exec` 한다 |
| 설치 흐름 | `src/remote_ci_monitor/install.py` | 코디네이터 찾기(§4.3), 주입한 `World` 로 부르는 `setup.run`, 관리자 계획과 한 번의 허락(§4.5 · §4.6), 등록, 「됐다」 확인, 도구 설치, 코디네이터 역할에서 더 하는 일, 일지를 두는 올리기, `--remove`, `remove_service()`(M10 이 쓴다), `AdminSession`(sudo 표, 표를 살려 두기, `sudo -k`) |
| 순수 규칙 | `src/remote_ci_monitor/core/install.py` | 단계 표, 종료 판정, 실패를 알리는 줄, 표지와 일지의 모양, `to_install` 합치기, 도구 화면의 결과, `admin_plan()`(어느 단계에 관리자 권한이 드는지와 그 argv), `EXTRA_ADMIN_STEPS`(M8 에서는 비어 있고 M10 이 더한다), `{version}` 채우기 |
| 고르기 규칙 | `src/remote_ci_monitor/core/pick.py` | `ServerSearch` 로 줄 만들기, 글 정리, 답 읽기, 결과의 문장, **한 대면 쓰고 여러 대면 묻기** |
| 검색 | `mdns.search_servers()` → `ServerSearch(found, error)`(`src/remote_ci_monitor/mdns.py` 에 더한다. 서명은 M9 PR1 의 것과 같다) | 2판과 같다. `discover` 와 같은 보내기 · 받기에 `search_knocks` 와 같은 오류 보고를 더하고 한 `(name, port)` 의 `ips` 를 합친다 |
| 서버 · 설정 · doctor · 웹 | 지금 있는 파일들이다. `config.py`(`[[tools]]` 의 키), `capabilities.py`(`worker_spec` 의 `reference` 와 tools 키, `machine_json` 의 `coordinator_match`), `doctor.py` · `core/doctor.py`(`to_install.method`), `web/app.js`(`probeShort` · `probeSummary`), `web/i18n.js` | §4.4 |

설치 프로그램의 플래그는 아래가 전부이고 머지할 때 얼린다. sh 스크립트가 받는 플래그는 하나다.

```
--wheel FILE
```

`--wheel` 은 스크립트가 받아서 쓰고 시험과 오프라인에만 쓴다. 받기와 digest 검사를 건너뛰고 `test wheel <file>: digest not checked` 라고 말한다. 그 밖의 인자는 모두 그대로 Python 에 넘긴다. Python 이 받는 플래그는 일곱이다. `--remove` 는 3판에서 더했다.

```
--role {client,worker,coordinator-worker,coordinator}
--server URL
--pair
--pool NAME
--lanes N
--bind ADDR
--remove
```

인자 해석은 `allow_abbrev=False` 로 한다. 코드, 토큰, 암호를 싣는 플래그는 없다(IN29).

- 새로 읽는 환경 변수는 없다. 2판에서 올리기에 쓰던 `RCM_TOKEN` 은 없어졌다. 올리기가 토큰을 스스로 만든다(566).
- 설치 자리는 `~/.local/share/rcm-install/` 이다. 아래에서는 `<root>` 로도 적는다. 그 안에는 아래의 것들이 있다.
  - 표지 `rcm-install.json`. 모양은 `{"v": 1, "root", "versions", "label", "role", "files"}` 이다. `files` 는 설치 프로그램이 쓰거나 넘겨받은 설정 파일과 서비스 파일의 목록이다. 설치 프로그램이 고치거나 지워도 되는 것이 이 목록이다. 비밀은 들지 않는다. 설치 자리를 만들 때 **맨 먼저** 쓴다. 설치 자리가 없거나 비어 있으면 만들고 표지를 쓴다. 비어 있지 않은데 표지가 없으면 종료 2 이고 아무것도 건드리지 않는다(IN70).
  - `versions/<ver>/venv` 와 다 지었다는 표 `versions/<ver>/.rcm-install-ok`. 이 파일은 `<venv>/bin/python -I -c` 가 `__version__ == <ver>` 라고 답한 뒤 맨 마지막에 쓴다. 이 파일이 없는 `versions/<ver>` 는 짓다 만 것이므로 지우고 다시 짓는다. 표지가 있는 설치 자리 안에서만 그렇게 한다(IN69).
  - `current`. `versions/<ver>` 를 가리키는 심링크다. Python 흐름만 바꾸고(§4.2 의 8 단계, §4.8) 스크립트는 절대 바꾸지 않는다.
  - 잠금 `rcm-install.lock`. 기다리지 않는 `fcntl.flock` 이고 Python 으로 도는 부분마다 잡는다. 다른 실행이 잡고 있으면 `another rcm-install is running here` 와 함께 종료 1 이다(IN78).
  - 올리기 일지 `upgrade.json`(§4.8). 올리는 동안에만 있다.
  - `worker-binaries/`. 코디네이터 역할에서 쓴다(565).
  - `adopted-services/`. 넘겨받은 옛 설치의 서비스 파일을 여기에 둔다(555).
  - 실행이 성공으로 끝나면 `current` 가 가리키는 버전과 그 앞 버전을 뺀 나머지 `versions/*` 를 지운다. 표지가 있는 설치 자리의 것만 지운다.
- `~/.local/bin/rcm` 은 `…/current/bin/rcm` 을 가리키는 심링크다. 없으면 만들고 이 설치 자리를 가리키는 심링크일 때만 바꾼다. 그 경로에 다른 것(pipx 의 심링크, 파일)이 있으면 그대로 두고 두 경로를 댄 한 줄로 알린다(IN72). `export PATH` 줄은 찍지 않는다. 서브에서는 아무도 `rcm` 을 치지 않기 때문이다. `rcm` 이 어디 있는지는 안내 한 줄이 말한다.

버린 안은 여섯이다.

- `rcm install` 하위 명령: CLI 계약이 바뀐다.
- pipx: 올리기에서 바꿔 끼우는 규칙이 없다.
- `~/.local/share/rcm` 아래에 두기: 서버의 기본 `data_dir` 이고 빌드 머신에서는 운영이다.
- sh 에서 사전 검사 돌리기: `scan_services` 의 규칙(F53 · F54)을 한 벌 더 두는 일이고 두 벌은 어긋나게 된다.
- sh 에서 `current` 바꾸기: 설치 프로그램이 만든 서비스가 그 `current` 에서 도는지 sh 는 볼 수 없다(r1a-3).
- 더블클릭하는 `.command` · `.pkg` · `.sh` 로 받기: 서명 없는 파일은 macOS 가 단계를 둘 더 거치게 하고 Linux 의 파일 관리자는 `.sh` 를 실행하지 않는다(551, §1.1).

### 4.2 단계 표

설치 프로그램의 단계다. 단계마다 먼저 상태를 보고 이미 된 것은 건너뛴다. 그래서 다시 실행하면 이어진다. 「누가」 칸의 sh 는 부트스트랩 스크립트이고 py 는 `remote_ci_monitor.install` 이다.

| # | 누가 | 단계 | 실패하면 |
|---|---|---|---|
| 1 | sh | root 가 아니다(`id -u` ≠ 0) | 종료 2, 만든 것 없음(IN32) |
| 2 | sh | `hashlib.scrypt`, `venv`, `ensurepip` 가 있는 Python 3.11.4 이상을 `"$PY" -I -c` 로 확인한다. 찾는 곳은 2판과 같다(`python3.13 python3.12 python3.11 python3`, `/opt/homebrew/bin`, `/usr/local/bin`, `/Library/Frameworks/Python.framework/Versions/*/bin`). 없으면 설치를 계획한다(552). macOS 에 사용자 소유의 `brew` 가 있으면 사용자 권한으로 `brew install python@3.12` 를 돌린다(암호 없음). 그 밖의 macOS 는 `https://www.python.org/ftp/python/<PY_PKG_VERSION>/` 에서 `python-<PY_PKG_VERSION>-macos11.pkg` 를 임시 폴더에 받아 sha256 이 `PY_PKG_SHA256`(릴리스 때 찍는 값, 575)과 같은지 본다. **그다음에** 무엇에 관리자 암호가 필요한지 말하고 `sudo -v` 를 부른다(한 번뿐인 암호 입력, H1). 이어서 `sudo -n installer -pkg <file> -target /` 를 돌린다. Linux 는 패키지 관리자 표 `PY_PACKAGES`(apt · dnf · pacman · zypper)를 쓴다. 후보 버전이 3.11.4 이상인지 먼저 확인하고 `sudo -v`, `sudo -n <manager> install …` 순으로 돌린다 | pkg 의 digest 가 다르면 종료 1 이고 암호를 묻지 않으며 `installer` 도 부르지 않는다(IN86). 공식 패키지에 3.11.4 이상이 없으면 배포판과 그 배포판이 가진 버전을 댄 줄과 함께 종료 1 이고 암호를 묻지 않는다(IN87). 승격을 거절하면 `Python 3.11.4+ is needed — run this line again to install it` 과 함께 종료 1 이다 |
| 3 | sh | WSL 안(`/proc/version` 에 `microsoft`)이고 `--server` 가 없으면 `examples/windows/install-rcm-worker.ps1` 를 가리키는 줄을 찍는다 | 종료 2(IN46) |
| 4 | sh | wheel 은 2판과 같다. `<root>/versions/<ver>/.rcm-install-ok` 가 있으면 그 venv 의 Python 으로 5 단계로 건너뛴다. 없으면 `mktemp -d`(0700)로 폴더를 만들고 `curl --proto '=https' --tlsv1.2 -fsSL` 로 릴리스 JSON `https://api.github.com/repos/monocsp/remote_ci_monitor/releases/tags/v<ver>` 를 받아 `"$PY" -I -c`(json)로 읽는다. 받을 자산은 이름이 정확히 `remote_ci_monitor-<ver>-py3-none-any.whl` 이고 `browser_download_url` 이 `https://github.com/monocsp/remote_ci_monitor/releases/download/v<ver>/` 로 시작하는 것이다. 그 자산을 임시 폴더에 받고 sha256 이 자산의 `digest`(`sha256:<hex>`)와 같은지 본다. 검사한 파일과 설치하는 파일은 같은 파일이다. `--wheel FILE` 이면 받기와 digest 를 건너뛰고 그렇게 말한다 | 종료 1 이고 임시 폴더 밖에는 아무것도 없다(IN30 · IN75) |
| 5 | py(wheel 위에서) | 인자를 해석한다(모르는 인자는 종료 2, IN29). 임시 폴더 밖에 무엇을 쓰기 전에 사전 검사를 한다(555). `scan_services` 가 찾은 rcm 서비스 가운데 이 표지의 것이 아닌 서비스를 본다. editable 이면 종료 2 다(567, IN60). 서버 역할이거나, 표준 라벨이 아니거나, 모르는 배치면 찾은 것을 말하고 종료 1 이다(IN31 · IN98). 표지가 없고 표준 라벨의 **워커나 클라이언트** 서비스가 정확히 하나 있으며 그 venv 가 editable 이 아니면 넘겨받기를 계획한다(IN71). 잠금을 잡는다(IN78). 설치 자리가 없거나 비어 있으면 만들고 표지를 쓴다. 비어 있지 않은데 표지가 없으면 종료 2 다(IN70). 이 단계에서 끝날 때는 언제나 임시 폴더를 지운다 | |
| 6 | py | `versions/<ver>` 에 venv 를 만들고 `pip install --no-deps --no-index <wheel>` 을 한다. `__version__` 을 확인한 뒤 `.rcm-install-ok` 를 쓴다(IN69) | 종료 1 |
| 7 | py | `exec versions/<ver>/venv/bin/python -m remote_ci_monitor.install <args>`(IN77) | |
| 8 | py | `--remove` 면 §4.10 으로 간다. 일지가 있으면 §4.8 의 다시 실행으로 간다. 코디네이터 배치이고 그 서비스 파일이 있으면 §4.8 의 올리기로 간다. 워커 배치이고 그 서비스 파일이 있으면 `current` 와 서비스를 그대로 두고(568, IN45) 11 단계로 가서 도구 계획을 다시 세운다. 넘겨받기를 계획했으면 §4.10 으로 간다. 그 밖은 첫 설치다. `current` 를 두고 `~/.local/bin/rcm` 규칙을 따른다 | |
| 9 | py | 코디네이터를 찾는다(§4.3). `--server` 가 있으면 그 서버다. 없으면 `search_servers` 를 부른다. 한 대면 그 코디네이터다. 여러 대면 목록을 보이고(TTY) TTY 가 없으면 종료 2 다(IN73). 없으면 `--role` 이 없을 때 코디네이터의 길로 간다(§4.7, 569, PR5). `--role worker` 나 `--role client` 일 때는 `no coordinator answered on this network` 와 함께 종료 1 이고 다시 실행하면 이어진다. 막혔으면 막힘 줄과 Local Network 안내(darwin)를 내고 2 초마다 120 초까지 다시 검색한다(IN80). 그래도 막혀 있으면 종료 1 이고 코디네이터의 길로는 절대 가지 않는다(IN81) | |
| 10 | py | `--server <찾은 주소> --knock` 으로 `setup.run` 을 부른다. `--pair` 를 줬으면 `--pair` 로 부른다. `--role client` 가 아니면 `--role worker` 다. `World.find_rcm` 에는 `current/bin/rcm` 을 주입한다. 기기 화면은 코디네이터의 이름을 적는다(IN1). 코디네이터의 창이 client 나 다른 풀을 고를 수 있다(F63). 짝지은 설정이 이미 있고 hello 가 ok 면 건너뛴다(IN33) | setup 자신의 문구와 종료 코드. `_unsaved` 면 종료 1(IN35) |
| 11 | py | 관리자 계획과 도구 계획을 세운다(§4.5 · §4.6). Linux 에서 linger 가 꺼져 있는지 본다(`loginctl show-user <user> -p Linger`). `EXTRA_ADMIN_STEPS`(M10)를 부른다. doctor 의 `to_install` 가운데 `method` 가 있는 도구를 모은다. 한 화면에 보이고 허락을 한 번 받는다(IN107) | 거절하면 그 단계들을 `not done (administrator rights declined):` 아래에 `run this line again` 과 함께 적고 나머지는 계속한다(IN84) |
| 12 | py | 관리자 단계를 지금 한다. linger 와 M10 의 자리다 | 11 단계와 같다 |
| 13 | py | 서비스를 등록한다. macOS 는 `cp -n` 과 `cmp` 뒤에 `launchctl bootstrap gui/<uid>` 다. Linux 는 `systemctl --user daemon-reload`, `enable --now` 다. Linux 에 사용자 버스가 없고 linger 를 방금 켰으면 한 번 다시 해 본다(IN104). 넘겨받는 서비스는 옛것을 먼저 `bootout` / `disable` 하고 그 파일을 `adopted-services/` 로 옮긴다(IN71) | macOS 에 로그인 세션이 없으면 종료 1 과 562 의 줄(IN36) |
| 14 | py | 「됐다」(560). 워커는 60 초 안에 등록돼야 한다. 로그에 Local Network 실패가 있으면(darwin) 창이 떴다고 말하고 등록될 때까지 30 초마다 5 분까지 서비스를 다시 시작한다(`launchctl kickstart -k gui/<uid>/<label>`)(IN105). 코디네이터 역할은 60 초 안에 `/api/health` 가 이 버전으로 답해야 한다(IN66). 클라이언트는 setup 의 주소 확인을 통과해야 한다 | 종료 1 + 562 의 줄 + 로그 경로(IN27 · IN37) |
| 15 | py | 허락받은 도구를 설치한다. argv 마다 한 번씩 셸 없이 돌리고 관리자 표시가 있는 것은 `sudo -n --` 로 돌린다. 그다음 doctor 를 다시 돌려 도구마다 「일치 / 불일치」 를 말한다(IN39 · IN92) | 종료 코드를 바꾸지 않는다 |
| 16 | py | 요약을 찍는다. 관찰한 상태, 시작 시점(macOS 는 「starts when you log in」, linger 가 켜진 Linux 는 「starts at boot」), 하지 않은 것과 그 까닭, `rcm` 이 있는 곳이 요약에 든다. `sudo -k` 를 부른다. 끝나는 다른 모든 길에서도 부른다. 옛 `versions/*` 를 지운다 | |

### 4.3 코디네이터 찾기(결정 556 · 557 · 569)

같은 규칙을 두 곳에서 쓰고 규칙은 모듈 하나(`core/pick.py`)에 둔다. 본선은 설치 프로그램이다(§4.2 의 9 단계). 뒷길은 TTY 에서 `--server` 없이 도는 `rcm setup` 이다(PR1).

검색은 `search_servers(timeout=1.5)` 로 하고 `World.search` 를 거친다. 목록의 한 줄은 아래 모양이다.

```
<n>) <name>  <addresses>  rcm <version it says>
```

`(name, port)` 마다 한 줄이고 그 이름 · 포트로 온 답의 IPv4 를 그 줄에 합친다(IN4). 이름은 `clean_text` 로 정리한다(IN13).

결과는 넷이다.

- **한 대.** 묻지 않고 그 코디네이터를 쓴다. 기기 화면은 코드 앞에 `coordinator: <name> <address> (the only one that answered)` 한 줄을 더 보인다(IN1). knock 은 그 URL 에만 간다(IN11).
- **여러 대.** 목록과 `number, r to search again, or an address` 를 보인다. 답하기 전에는 목록의 어느 서버에도 아무것도 보내지 않는다(IN3). EOF 는 종료 2 이고 쓴 것이 없다(IN2). TTY 가 없으면 종료 2 다(IN73).
- **없음.** 역할을 준 setup 과 `--role worker` 나 `--role client` 를 준 설치 프로그램은 `no coordinator answered on this network` 와 `DISCOVER_ADDRESS_HINT` 를 보이고 WSL 이면 WSL 안내도 보인다(IN5 · IN9). TTY 의 setup 에는 `r`, 주소, 빈 답(멈춤)의 선택지가 그대로 있다(IN6). `--role` 없이 돈 설치 프로그램은 코디네이터의 길로 간다(569, IN101).
- **막힘.** `could not search this network: <ERRNO>` 를 보이고 darwin 이면 `LOCAL_NETWORK_HINT` 도 보인다. 「no coordinator answered」 줄은 절대 내지 않는다(IN7). TTY 의 setup 은 선택지가 「없음」 과 같다(IN8). 설치 프로그램은 2 초마다 120 초까지 다시 검색한다. 그 사이에 사람이 macOS 의 창에 답한다(IN80). 그래도 막혀 있으면 종료 1 이다. **막힌 검색은 코디네이터의 길로 이어지지 않는다.** 이어지면 한 망에 코디네이터가 둘 생긴다(IN81).

바뀌지 않는 것은 아래와 같다.

- 비TTY 의 `rcm setup` 은 그대로다(IN10 · IN14).
- `discover()`, `rcm discover`, `server = "auto"` 는 그대로다.

서브는 워커가 되겠다고 청한다. 워커인지 클라이언트인지와 풀은 코디네이터의 「근처 기기」 창이 고른다(F63). `--role client` 는 뒷길이다. Windows 는 M5y PR7 뒤에 같은 코드를 탄다(IN15).

버린 안은 셋이다.

- 한 대가 답해도 묻기: 2판의 안이다. 오너가 승인한 원칙 3 과 어긋난다.
- 찾은 모두에게 knock 하기: 여러 대를 알고 있을 때 기기 비밀이 답한 모든 곳에 간다.
- 검색이 막혔을 때 코디네이터가 되기: fail-open 이고 코디네이터가 둘 생긴다.

### 4.4 버전의 「일치 / 불일치」 와 코디네이터의 설치 명령(결정 563 · 564)

**서버.** `worker_spec()` 이 프로브마다 `"reference"` 를 더한다(2판, IN16 · IN17). 값은 `@local` 의 값이거나 null 이다. 도구마다는 키 셋을 더한다(IN19 · IN90). `"install_argv": {os: [..]}`, `"install_admin": [os…]`, `"version_capture": str 또는 null` 이다. 모두 더하기만 한다.

**설정.** `[[tools]]` 에 새 키 셋을 둔다(PR2, `config.py`).

```toml
[[tools]]
name = "flutter"
docs = "https://docs.flutter.dev/get-started/install"
install = { darwin = "fvm install <version>" }            # text, shown, never run (as today)
install_argv = { darwin = ["fvm", "install", "{version}"], linux = ["fvm", "install", "{version}"] }
install_admin = []                                         # OS keys whose argv runs as administrator
version_capture = "Flutter ([0-9][0-9.]*)"                 # one group, applied to the coordinator's probe value
```

서버는 기동할 때 아래를 검사하고 어긋나면 그 도구의 이름을 댄 `ConfigError` 를 낸다(IN94).

- `install_argv` 의 키는 `TOOL_OS_KEYS` 에 있어야 한다. 값은 문자열 1~32 개의 목록이고 문자열마다 `_tool_text` 를 통과해야 한다.
- `argv[0]` 은 맨 이름이거나 절대 경로여야 한다. `sudo` · `su` · `doas` · `pkexec` · `sh` · `bash` · `zsh` · `env` 는 받지 않는다. 관리자 권한은 `install_admin` 으로 표시하고 셸은 거절한다. 셸 보간이 없어야 하기 때문이다(F70).
- 자리표는 `{version}` 하나뿐이다.
- `install_admin` 의 값은 `TOOL_OS_KEYS` 에 있어야 한다.
- `version_capture` 는 컴파일돼야 하고 그룹이 정확히 하나여야 하며 120 자 이하여야 한다.

**`{version}` 채우기.** `re.search(version_capture, reference)` 의 그룹 1 을 쓴다. 그 값은 `^[0-9A-Za-z][0-9A-Za-z.+_-]{0,31}$` 에 맞아야 한다. 맨 앞의 `-` 와 공백을 막는 규칙이다. 맞지 않으면 그 argv 를 실행하지 않고 까닭을 한 줄로 말한다(IN91). `reference` 가 null 이거나 `version_capture` 가 없으면 `{version}` 이 든 argv 는 실행하지 않는다(「the coordinator has no version to follow」). `{version}` 이 없는 argv 는 받은 그대로 실행한다.

**비교.** 오너의 답 M8-3 (a) 대로 정규화한 값이 문자열로 정확히 같은지 본다(F26). 한국어 표시는 「일치 / 불일치 / 견주지 못함」 이고 영어 표시는 `same as coordinator` / `differs from coordinator` / `not compared` 다. 버전이 같아도 제작사 · 빌드 · OS 글이 다르면 「불일치」 가 될 수 있다. 그래서 「불일치」 는 늘 두 값을 보인다.

**doctor(워커 역할).** 프로브마다 `reference` 를 `probes[name]` 에 옮긴다. 최상위 키는 둘이다.

```
to_install: [{tool, reason: "missing"|"differs", presets, install, docs, here, coordinator, method}]
versions_unknown: [{probe, why: "old_server"|"no_coordinator_value"}]
```

`method` 는 `{"argv": [...], "admin": bool}` 이거나 null 이다. `argv` 는 `{version}` 을 채운 것이다. `to_install` 의 항목은 도구로 중복을 접고 이름순으로 정렬한다. `versions_unknown` 에는 버전을 견주지 못한 프로브가 모두 든다. 명세에 `reference` 키가 없으면 `why` 는 `old_server` 다(IN24). 값이 null 이면 `no_coordinator_value` 다(IN23 · IN63). 키는 더하기만 하고 `doctor_version` 과 종료 코드는 그대로다(IN25).

**`/api/machines`.** 원격 컴퓨터의 프로브마다 `coordinator_match` 를 둔다. `true` 는 `@local` 의 ok 값과 같다는 뜻이다. `false` 는 둘 다 ok 인데 값이 다르다는 뜻이다. `null` 은 `@local` 의 값이 없거나(레인 0, 재지 않음, 오류) 이 컴퓨터에서 그 프로브가 오류라는 뜻이다. `@local` 자신의 프로브는 `null` 이다. 계산은 doctor 와 함께 쓰는 순수 함수 하나가 하고 그 함수는 `core/capability.py` 에 둔다(IN95).

**웹(PR2).** 기계 절에서 프로브의 짧은 값 뒤에 태그를 둔다. 태그는 「일치」, 「불일치」(제목에 두 값), 「견주지 못함」 가운데 하나다. 키가 없으면 태그를 그리지 않는다(옛 서버, IN97). `null` 을 「일치」 로 그리는 일은 없다(IN96). i18n 키는 `probe.match` · `probe.mismatch` · `probe.uncompared` 이고 영어와 한국어를 둔다.

버린 안은 다섯이다.

- 버전 문법(`>=`, 주 버전): 오너의 답이 M8-3 (a)다.
- 「불일치」 면 설치를 실패시키기.
- 레인이 0 인 코디네이터에서 프로브 재기.
- 코디네이터가 서브에 설치를 밀어 넣기: 허락은 서브의 관리자가 준다(오너의 메모).
- 텍스트 `install` 실행하기: 사람이 읽는 글이다.

### 4.5 한 번의 승격(결정 579)

**관리자 권한이 드는 일.** 아래 넷이 전부다. 서비스 등록은 사용자 단위로 남는다(LaunchAgent, `systemctl --user`).

- Python 설치(sh 가 한다. macOS 는 pkg, Linux 는 패키지)
- Linux 의 `loginctl enable-linger <user>`
- `EXTRA_ADMIN_STEPS`(M10 의 sshd)
- 이 OS 가 `install_admin` 에 들어 있는 도구의 argv

**방법(macOS · Linux).** `sudo` 만 쓴다. 첫 관리자 단계에서 무엇을 관리자로 돌리고 왜 그런지 말한 뒤 `sudo -v` 를 부른다. 암호를 물을 수 있는 호출은 이것 **하나뿐**이다. 암호는 sudo 가 터미널에서 스스로 읽는다(F82). 관리자 단계는 모두 `sudo -n -- <argv>` 로 돌린다. 설치 프로그램이 도는 동안 `AdminSession` 이 60 초마다 `sudo -n -v` 로 표를 새로 고친다. 끝나는 모든 길(0, 1, 2, 130, 예외)에서 `sudo -k` 를 부른다(IN82). Windows 의 승격은 UAC 이고 M5y 의 일이다.

**묻는 때.** 그 실행에서 첫 관리자 단계를 만났을 때 묻는다. 보통의 차례에서는 11 단계의 화면이다. 짝짓기 뒤라서 도구가 무엇인지 알고 있고 암호 입력이 곧 허락이 된다. Python 이 없으면 sh 의 2 단계에서 묻는다. 그때 11 단계는 표가 살아 있음을 보고(`sudo -n -v` 가 ok) 암호 대신 `Install these now? [Y/n]` 로 묻는다(IN82).

**하지 않는 것.** `-S`, `-A`, `SUDO_ASKPASS` 를 쓰지 않는다. 암호를 argv, 환경 변수, stdout, stderr, 로그에 두지 않는다. 설치 프로그램은 암호를 읽지 않는다(IN83). `sudo sh -c`, `sudo python`, `sudo rcm`, `sudo env` 를 쓰지 않는다(IN85). 설치 프로그램 전체를 root 로 돌리지 않는다(554, IN32).

**거절했을 때.** 암호를 세 번 틀렸을 때, 암호 입력에서 Ctrl-C 를 눌렀을 때, 터미널이 없을 때가 거절이다. 이때의 Ctrl-C 는 잡아서 거절로 처리하고 종료 130 으로 끝내지 않는다. 관리자 단계들은 하지 않은 것으로 `run this line again` 과 함께 적고 나머지는 모두 끝낸다. 종료 코드는 561 을 따른다(IN84). sh 에서 Python 설치를 거절하면 거기서 끝난다. 다른 어떤 것도 돌 수 없기 때문이다.

버린 안은 넷이다.

- 오래 사는 root 도우미 프로세스: 그 코드는 사용자의 venv 이고 설치 내내 root 로 돌게 된다.
- `osascript … with administrator privileges`: GUI 창이고 SSH 너머에서는 안 된다. 터미널은 이미 있다.
- 필요한 것이 없어도 맨 처음에 묻기.
- LaunchDaemon(H8).

### 4.6 끝의 도구 화면과 설치(결정 563)

**화면.** 관리자 단계나 도구를 실행하기 전에 한 화면을 보인다(IN107).

```
this machine needs, for the coordinator's presets:
  flutter — differs: here Flutter 3.41.9, coordinator Flutter 3.47.8 — will run: fvm install 3.47.8
  java    — missing — will run as administrator: apt-get install -y openjdk-17-jdk
  xcodes  — missing — no install method from the coordinator for darwin (text: …)
and as administrator: loginctl enable-linger <user> (start at boot without logging in)
```

그다음 허락을 한 번 받는다. 표가 살아 있지 않고 관리자 단계가 화면에 있으면 `sudo -v` 의 암호 입력이 그 허락이다. 아니면 `Install these now? [Y/n]` 로 묻고 Enter 는 예다. 방법이 있는 항목도 관리자 단계도 없으면 묻지 않는다.

**실행.** 화면의 차례대로 `subprocess` 에 argv 를 넘겨 셸 없이 돌린다. 환경은 사용자의 것이다. 관리자 표시가 있는 것은 `sudo -n --` 로 돌린다. 출력은 터미널과 설치 로그로 간다. 하나가 실패해도 다음 것은 돌린다. 모두 돌린 뒤 doctor 를 다시 돌리고 요약에 도구마다 「일치 / 불일치 / 견주지 못함」 을 찍는다(IN92).

**2판에서 그대로 둔 머리 줄.** 방법이 없거나 설치할 것이 없는 경우에 쓴다. 빠진 것도 다른 것도 없고 모든 버전을 견줬을 **때만** 아래 줄을 낸다(IN41).

```
nothing to install for the coordinator's presets
```

빠진 것은 없는데 견주지 못한 버전이 있으면 아래 줄을 낸다. 이때 「nothing to install」 은 내지 않는다(IN62).

```
nothing missing for the coordinator's presets; versions not compared with the coordinator: <probes> (<why>)
```

doctor 가 종료 3 이거나 명세를 읽지 못했으면 아래 줄을 낸다(IN40).

```
could not tell what to install (<reason>) — run rcm doctor --role worker
```

`<why>` 에 들어가는 글은 2판과 같다. `old_server` 면 아래 글이다.

```
the coordinator is older than this rcm — run rcm doctor --role worker after it is upgraded
```

`no_coordinator_value` 면 아래 글이다.

```
the coordinator has no measured value — it has no local lanes, or its probe failed or has not run yet
```

**명령의 출처.** `/worker/spec` 뿐이다. setup 이 방금 짝지은 코디네이터에서 hello 확인 뒤에 이 컴퓨터의 짝지은 토큰으로 읽는다. 짝짓기 전에는 아무것도 읽거나 실행하지 않는다(IN93).

**줄을 다시 실행할 때.** 워커에서 줄을 다시 실행하면 도구 계획을 다시 세운다(568). 나중에 생긴 불일치를 고치는 뒷길이다.

**설치 뒤 워커 다시 띄우기.** 도구를 하나라도 실행했으면 설치 프로그램이 워커 서비스를 한 번 다시 시작한다(`launchctl kickstart -k gui/<uid>/<label>` / `systemctl --user restart <unit>`). 코디네이터가 `probe_interval_seconds` 를 기다리지 않고 새 프로브 값을 받게 하려는 것이다(F88). 그다음 등록을 60 초까지 다시 기다린다(IN111).

### 4.7 코디네이터 역할의 M9 자리 · Rust 바이너리 · 버전 프로브(결정 565 · 569)

**역할.** `--role` 이 없고 찾은 코디네이터가 없으면(§4.2 의 9 단계) M9 의 판정을 부른다. 판정은 M9 PR1 이 만들고 M9 1판에서의 이름은 `first_role_proposal` 이다. 결과는 `coordinator-worker` 이고 bind 는 M9 가 고른 것을 쓴다(M9 1판의 `bind_choices(prefer_lan)`). 묻지 않는다(오너의 답 M9-1 (b)). `--role coordinator…` 는 뒷길이다. 2판의 규칙대로 비TTY 에서는 `--bind` 가 필요하다(IN51).

**Rust 바이너리.** 2판과 같고 키를 적는 규칙만 바뀌었다. 코디네이터의 OS 는 가리지 않는다. 이 자산은 `aarch64-apple-darwin` 워커에게 내줄 것이기 때문이다(F33).

- **받기.** 설치 프로그램 자기 태그의 `rcmw-aarch64-apple-darwin` 과 `SHA256SUMS` 를 curl 로 받는다. 자산 규칙은 wheel 과 같다(정확한 이름, https, 주소 앞부분). 받는 때가 설치할 때이고 실행 중이 아니므로 결정 382 는 지켜진다. 설치할 때 GitHub 에서 받는 것은 오너가 확정했다(578). `SHA256SUMS` 는 API `digest` 로 검사하고 바이너리는 `SHA256SUMS` 의 `aarch64-apple-darwin/rcmw` 줄로 검사한다.
- **키.** `worker_binaries_dir` 은 setup 이 쓰는 새 `server.toml` 에 들어간다. 새 `World.worker_binaries_dir` 필드와 `core.setup.server_toml` 의 키워드 인자를 거친다(F56). **설치 프로그램이 쓴 옛 `server.toml`(표지의 `files` 에 있다)에 키가 없으면 같은 `set_value` 로 키를 더하고 다른 바이트는 그대로 둔다**(IN52). 남의 `server.toml` 에는 이르지 않는다. 555 가 먼저 거절한다.
- **두기.** `<worker_binaries_dir>/<ver>/aarch64-apple-darwin/rcmw`(0755, 사용자 소유)와 `<ver>/SHA256SUMS` 에 둔다. 파일마다 같은 폴더에 새 임시 이름으로 쓴 뒤(`O_EXCL`) 이름을 바꾼다. 그 경로의 폴더 가운데 하나라도 심링크이거나 사용자 소유가 아니면 두지 않고 경고한다. 코디네이터를 시작하거나 다시 시작하기 전에 둔다. 서버가 기동 때 그 폴더를 읽기 때문이다(F35).
- **macOS 격리 속성.** curl 로 받은 파일에는 격리 속성이 붙지 않을 것으로 본다. 재 본 값은 아니다: `—`. 브라우저로 받은 파일에는 붙는다(`docs/configuration.md:1701-1703`). PR5 가 `xattr -l` 로 확인하고 `com.apple.quarantine` 이 있으면 지운다.
- **실패.** digest, 합, 쓰기, 경로 규칙 가운데 하나가 실패하면 아무것도 두지 않고 `Rust workers will run the Python worker until …` 줄을 찍는다. 설치는 계속되고 종료 코드는 그대로다(IN48).
- **이 바이너리가 도는 곳.** 코디네이터는 이 바이너리를 모든 macOS arm64 Rust 워커에게 내준다. 그래서 그 워커 모두에서 돈다. 신뢰의 뿌리는 wheel 과 같다(GitHub 계정, §9).

**버전 프로브.** 3판에서 더했다. M11 이 메인 세션을 거쳐 요청했다. 코디네이터 설치가 새 `server.toml` 을 쓸 때, 또는 자기가 쓴 `server.toml`(표지의 `files`)에 **`[[probes]]` 가 하나도 없을** 때 한다. 템플릿의 도구 목록(F86)에서 이 컴퓨터에서 찾은 도구의 항목을 켠다. 「찾았다」 는 서비스 파일의 `PATH` 에 있고 `tool_blocked` 가 막지 않는다는 뜻이다(F87).

- 찾은 도구마다 목록의 `[[probes]]` 블록과 `[[tools]]` 블록을 그 자리에서 주석에서 꺼낸다. 그 항목의 `#` 하나짜리 줄만 풀고 `##` 설명은 둔다. `[[tools]]` 블록에는 목록에 있는 대로 PR2 의 `install_argv` · `version_capture` 가 함께 온다. 이 일은 `core/setup.py` 에서 `set_value` 옆에 두는 함수 하나가 한다. `set_value` 는 키 하나를 고치고 이 함수는 블록을 꺼낸다.
- 찾지 못한 도구는 주석으로 남는다. 코디네이터가 돌릴 수 없는 프로브는 서브에게 견줄 값을 주지 못한다. 어느 쪽이든 「견주지 못함」 이라고 말한다.
- 첫 시작이나 재시작 전에 한다. 그래야 서버가 그 프로브를 읽는다. 요약은 켠 프로브의 이름을 댄다(IN109).
- `[[probes]]` 가 이미 하나라도 있는 `server.toml` 은 고치지 않는다. 관리자가 쓴 목록이 이긴다(IN110). 목록에 없는 프로브는 쓰지 않는다. 지어내는 것이 없다.
- 켜는 도구는 이 컴퓨터에서 찾은 도구이거나 그 파일의 프리셋 `requires` 가 부르는 도구다. 뒤쪽은 관리자가 프리셋은 더했는데 프로브는 없는 코디네이터를 올릴 때다. 첫 설치에는 프리셋이 없으므로 찾은 도구만 켠다.
- 한계가 있고 숨기지 않는다. 로컬 레인이 없고 도구도 프리셋도 없는 코디네이터에는 프로브가 켜지지 않는다. 그런 코디네이터에서는 프리셋이 도구를 부르게 된 뒤 줄을 다시 실행하거나 사람이 프로브를 쓸 때까지 M11 의 재사용과 「일치」 판정이 꺼진 채로 있다. 레인이 0 인 코디네이터의 `@local` 은 어차피 아무것도 재지 않는다(F25). 그래도 서브는 프로브에서 지문을 얻는다. 그래서 프리셋이 도구를 부르면 위 규칙이 프로브를 켠다.
- 효과는 셋이다. M11 의 재사용이 도구 구성에 따라 다른 지문을 얻는다(F85). 레인이 있는 코디네이터에서는 요구 10 의 「일치 / 불일치」 가 `reference` 값을 얻는다(564). 새 프로브 집합은 모든 컴퓨터의 지문을 한 번 바꾼다. 새 코디네이터에서는 다시 확인할 것이 아직 없다. 올리기에서는 파일에 프로브가 없을 때만 일어나고 그때는 재사용과 버전 맞추기가 어차피 꺼져 있었다.
- 서브는 아무것도 쓰지 않는다. 프로브는 코디네이터의 설정이고 `/worker/spec` 으로 서브에 간다. 서브가 도구를 설치한 뒤에는 워커를 다시 띄워(§4.6) 새 값을 보고한다.
- 목록 자체는 PR2 가 고친다(`templates/server.toml`). `[[tools]]` 항목에 `install_argv` 와 `version_capture` 를 더하되 한 명령으로 정해진 버전을 설치할 수 있는 도구에만 더한다(예: `fvm install {version}`). 도구마다 되는지는 PR2 에서 Mac 한 대로 잰다. 그때까지는 `—` 다. 나머지 항목에는 텍스트 `install` 만 남고 서브에서는 「no install method」 가 된다(IN89).

버린 안은 Rust 바이너리에 셋, 버전 프로브에 셋이다.

- wheel 에 `rcmw` 를 싣기: wheel 은 `py3-none-any` 이고 서버가 다시 지어 모든 세션에 내준다. target 도 하나뿐이다.
- 서버가 기동 때 GitHub 에서 받기: 결정 382 에 어긋난다.
- 워커가 GitHub 에서 받기: 결정 382 에 어긋난다. 그리고 결정 370 은 다른 target 을 Python 에 둔다.
- 코디네이터에 없는 도구까지 목록의 모든 프로브를 켜기: 서브가 `missing` 과 견주게 된다.
- rcm 의 코드에 프로브를 넣어 두기: 프로브가 있는 곳은 목록 하나다. `docs/configuration.md:1024` 의 「None of these names is built into rcm」 을 지킨다.
- 어느 프로브를 켤지 사람에게 묻기: 오너가 승인한 원칙 1 은 기본으로 켜는 것이다.

### 4.8 줄을 다시 실행해 코디네이터 올리기(결정 566 · 567)

올리기는 §4.2 의 8 단계에서 두 조건이 모두 맞을 때 적용한다. 표지의 역할이 coordinator 나 coordinator-worker 여야 한다. 그리고 설치된 서비스 파일이 `<root>/versions/` 아래의 venv 를 돌리고 editable 체크아웃이 없어야 한다(F54). 돌고 있는 프로세스가 아니라 서비스 파일을 읽으므로 정지한 서비스도 통과한다. 아니면 아래 줄과 함께 종료 2 다(IN60).

```
this coordinator was not installed by rcm-install — follow docs/operating.md «Upgrade»
```

순서는 아래와 같다. 새 버전의 모듈이 이 순서를 실행한다(§4.2 의 7 단계, IN77). 큐를 멈추는 것(pause)과 서비스를 정지하는 것(stop)은 다른 일이다.

1. 새 wheel 을 받아 검사하고 `versions/<new>` 를 짓는다. 아직 아무것도 멈추거나 정지하지 않았다. 실패하면 종료 1 이고 옛 버전이 계속 돈다(IN59).
2. admin 토큰을 만든다(3판). 명령은 `versions/<from>/venv/bin/rcm token add rcm-install-upgrade-<8 hex> --admin --config <server.toml>` 이다. **옛** 빌드로 만든다. DB 에 적힌 버전이 그 빌드의 것이어서 아무것도 마이그레이션되지 않는다(IN102). 비밀은 그 명령의 stdout 에서 메모리로만 읽고 찍거나 파일에 쓰지 않는다. 토큰의 이름은 3 번보다 먼저 일지에 적는다(`upgrade_token`). `GET /api/whoami` 가 `admin: true` 라고 답해야 한다(F51). 아니면 토큰을 폐기하고 큐를 멈추기 전에 종료 1 이다(IN56).
3. `scheduled` 잡을 나열한다. 마지막 확인과 정지 사이에 올리기 시작한 잡은 정지가 취소한다는 것도 말한다(F61).
4. 일지 `upgrade.json` 을 쓴다. 모양은 `{"v": 1, "from", "to", "stage", "paused_by_installer", "paused_at", "db_user_version", "upgrade_token"}` 이다. 임시 파일에 쓰고 fsync 한 뒤 이름을 바꾼다. 아래에서 `stage` 가 바뀔 때마다 그 전에 이렇게 쓴다. 이어서 큐가 이미 멈춰 있지 않으면 멈추고 `paused_by_installer = true` 와 돌려받은 `paused.at` 을 적는다(F50). 이미 멈춰 있으면 `false` 를 적는다.
5. `stage` 는 `waiting` 이다. `running`, `cancelling`, `uploading` 인 잡이 없을 때까지 `/api/status` 를 살핀다. 기본은 시한이 없다. Ctrl-C 를 받으면 자기가 멈춘 큐일 때 resume 하고 토큰을 폐기하고 일지를 지운 뒤 종료 130 이다.
6. `stage` 는 `stopping` 이다. 마지막 확인 바로 뒤에 서비스를 정지한다. 여기서부터 9 번까지 받은 SIGINT 는 서비스를 시작할 때까지 보류한다. 프로세스가 죽는 경우는 일지가 맡는다.
7. `db_header_version`(F43 · F49)의 값을 `db_user_version` 으로 적는다. 정수이거나 null 이다.
8. `stage` 는 `switched` 다. `current` 를 `versions/<new>` 로 바꾼다.
9. `stage` 는 `started` 다. 서비스를 시작하고 `/api/health.version == <new>` 를 60 초까지 기다린다.
10. ok 면 resume 한다. 자기가 멈춘 큐이고 `paused.at` 이 그대로일 때만 한다(IN55). 그 사이 다른 사람이 다시 건 멈춤은 그대로 둔다. 그다음 `current`(지금 돌고 있는 버전)로 토큰을 폐기하고 일지를 지운 뒤 종료 0 이다.

시작이 실패했을 때, 곧 60 초 안에 `/api/health` 가 `<new>` 로 답하지 않았을 때는 DB 헤더를 보고 넷으로 가른다.

- 헤더를 읽을 수 있고 그대로면 2판과 같이 스스로 되돌린다. 적어 둔 `db_user_version` 이 정수이고 `db_header_version` 이 지금도 같은 정수를 돌려줄 때다. `current` 를 `<from>` 으로 되돌리고 옛 빌드를 시작한다. 옛 빌드의 `/api/health` 를 기다리고 자기가 멈춘 큐면 resume 하고 일지를 지운다. 서버 로그의 끝부분과 함께 종료 1 이다(IN58). 스키마 번호가 같으면 옛 빌드가 그 DB 를 연다.
- 헤더를 읽을 수 없으면(None, F49) 되돌리지 않고 일지를 남기며 «Going back» 의 줄을 찍는다(IN57). 모르는 것은 「그대로」 가 아니다(r1b-3).
- 헤더가 올랐고 `<data_dir>/backup/rcm.sqlite3.v<old>.bak` 가 헤더 `<old>` 로 있으면 **확인을 한 번 받는다**(H7, 3판). 묻는 줄은 아래 코드 블록에 있다. `y` 면 서비스를 정지하고 `rcm.sqlite3`(`-wal`, `-shm` 포함)를 그 이름으로 옮긴다. 지우는 일은 없다. 그다음 백업을 복사해 넣고 `current` 를 `<from>` 으로 되돌려 시작한다. `/api/health.version == <from>` 를 기다리고 자기가 멈춘 큐면 resume 한다. 토큰을 폐기하고 일지를 지운 뒤 종료 1 이다(IN76). `N`, EOF, TTY 없음은 헤더를 읽을 수 없을 때와 같다. 일지를 남기고 «Going back» 의 줄을 찍는다(IN106).
- 헤더가 올랐는데 백업이 없으면 «Going back» 이다. F41 의 거절이 있어 일어날 수 없는 경우이고 닫힌 쪽으로 남겨 둔다.

```
the new version changed the database and did not start; go back to <from> with the copy the server made before the change? the changed database is kept as backup/rcm.sqlite3.failed-<to>-<UTC> [y/N]
```

일지가 남아 있는 채로 다시 실행할 때가 있다. 실행이 죽었거나 실패한 뒤다. 그때는 일지에 `upgrade_token` 이 있으면 그 토큰부터 폐기한다(IN103). 그다음 아래 셋으로 가른다.

- `to` 가 이 스크립트의 버전과 다르면 종료 2 이고 아무것도 바꾸지 않는다(IN79). 이때 찍는 줄은 `an upgrade to <to> was interrupted here — run the v<to> line again` 이다.
- `stage` 가 `waiting` 이거나 그 앞이면 큐의 멈춤부터 본다. `paused_by_installer` 이고 `paused.at == paused_at` 이면 여전히 자기가 건 멈춤이다. 큐가 이제 멈춰 있지 않으면 다시 멈추고 자기 것으로 적는다. 그다음 5 번부터 이어간다(IN64).
- `stage` 가 `stopping`, `switched`, `started` 가운데 하나면 `current` 가 아직 `versions/<to>` 가 아닐 때 바꾸고 서비스가 로드돼 있지 않으면 시작한다. 그다음 9 번부터 이어간다(IN65).

설치 프로그램은 홀드를 풀지 않는다. 도는 잡이 0 이 될 때까지 기다리므로 돌고 있는 irreversible 잡도 그 기다림에 든다(IN54). 새 버전의 Rust 바이너리는 재시작 전에 둔다(§4.7).

**버튼을 두지 않는 까닭.** M8 은 웹에 「새 판으로 올리기」 버튼을 두지 않는다. 까닭은 셋이다. 첫째, 버튼이 있으려면 더 새 릴리스가 나왔는지 알아야 하고 그러려면 실행 중에 GitHub 에 물어야 한다. 결정 382 와 오너가 승인한 「설치할 때만」(578)에 어긋난다. 둘째, 서버가 띄운 프로세스는 서비스와 함께 멈춘다. launchd 는 그 잡의 프로세스들을 멈추고 systemd 는 기본값 `KillMode=control-group` 으로 그 유닛의 cgroup 을 멈춘다. 그러면 설치 프로그램이 서버를 정지하다가 자기도 죽는다. 이것을 피하려면 따로 뜨는 잡(`systemd-run --user`, 한 번 도는 LaunchAgent)과 admin 인증을 거쳐 코드를 실행하는 라우트가 필요하다. 셋째, 올리기는 이미 H6 이다. 코디네이터에서 줄을 실행하면 그 뒤에 치는 것이 없다. 오너가 나중에 버튼을 원하면 첫 단계는 릴리스 확인에 한해 결정 382 를 뒤집는 것이다.

버린 안은 여덟이다. 앞의 여섯은 2판의 것이고 뒤의 둘은 3판에서 더했다.

- 새 릴리스가 나오면 자동으로 올리기: 결정 30 · 382 에 어긋나고 사람의 잡 밑에서 재시작하게 된다.
- 큐를 멈추지 않고 정지하기: 확인과 정지 사이에 잡이 시작될 수 있고 그러면 `lost` 다.
- `rcm gc --dry-run` 을 반드시 거치게 하기: 따로 된 venv 와 운영 설정이 필요하다. 3판은 그 줄을 권하지도 않는다. 서버의 백업이 있다(F41).
- 「내가 멈췄다」 를 메모리에만 두기: 프로세스가 죽으면 큐가 멈춘 채 남고 서비스도 내려가 있을 수 있다(r1b-2).
- 돌고 있는 프로세스로 관문을 판정하기: 정지한 서비스가 관문을 통과하지 못한다(r1b-2).
- 헤더를 읽을 수 없는데 되돌리기: 모르는 것은 「그대로」 가 아니다(PLAN 「fail-open 금지」).
- 새 빌드로 토큰 만들기: 큐를 멈추기 전에 DB 를 마이그레이션하게 된다(IN102).
- 백업으로 되돌릴 때 바뀐 DB 를 지우기.

### 4.9 워커에서 더 새 태그의 줄을 실행할 때(결정 568)

설치 프로그램이 만든 워커 서비스가 있으면 `versions/<new>` 는 지을 수 있지만 `current` 와 서비스는 바꾸지 않는다. `the worker follows the coordinator's version by itself` 줄을 찍는다(IN45). 도구 계획(§4.6)은 다시 돈다.

### 4.10 옛 설치 넘겨받기와 지우기(결정 555 · 571)

**넘겨받기**(§4.2 의 5 · 13 단계). 조건은 넷이다. 표지가 없다. 표준 라벨의 rcm **워커나 클라이언트** 서비스가 정확히 하나 있다. 그 venv 가 editable 이 아니다(pipx 이거나 다른 평범한 venv). 서버 서비스가 없다. 조건이 맞으면 새 venv 를 지은 뒤에 아래 차례로 한다.

1. 옛 서비스 파일에서 설정 경로(`--config`)를 읽는다.
2. 옛 서비스를 `bootout` / `disable` 한다.
3. 그 파일을 `<root>/adopted-services/<label>.<ext>` 로 옮긴다.
4. 같은 라벨과 같은 설정으로 새 서비스를 등록한다. 짝짓기는 하지 않는다. 그 설정에 든 토큰을 여전히 쓸 수 있기 때문이다. hello 가 ok 이므로 10 단계는 건너뛴다.
5. 그 설정을 표지의 `files` 에 적는다.

옛 venv 는 그대로 두고 요약에서 그 경로를 댄다. 코디네이터 서비스, editable 서비스, 서비스가 둘 이상인 경우, 표준이 아닌 라벨은 찾은 것을 말하고 거절한다(IN31 · IN98).

**지우기.** `--remove` 에는 표지가 있어야 한다. 없으면 종료 2 다(IN100). 설치 프로그램의 서비스를 `bootout` / `disable` 하고 그 파일을 지운다. `~/.local/bin/rcm` 이 설치 자리를 가리키면 지운다. 설치 자리를 지운다. 설정과 데이터는 남긴다(IN99). 그것을 어떻게 할지는 M10 의 끊기가 정한다(오너가 승인한 값 「끊으면 설정과 서비스 등록까지 rcm 이 치운다」). M10 이 부르는 함수는 `install.remove_service(label)` 이다.

### 4.11 실패 진단 줄(결정 562)

본 것에 따라 서로 다른 한 줄을 낸다. 줄은 영어 초안이다.

| 본 것 | 줄(초안, 영어) |
|---|---|
| darwin 에서 워커 로그에 `EHOSTUNREACH` / `No route to host` 가 있다 | `macOS asks whether <program> may use the local network — click Allow in the window (or System Settings > Privacy & Security > Local Network); rcm restarts the worker until it registers`(그다음 IN105 의 반복) |
| 5 분 뒤에도 막혀 있다 | `the worker still cannot reach the coordinator: allow <program> in System Settings > Privacy & Security > Local Network, then run this line again` |
| `launchctl bootstrap` 이 실패하고 GUI 세션이 없다 | `launchd did not load the service (no login session here?): log in on this Mac's screen and run this line again` |
| `systemctl --user` 에 버스가 없고 linger 를 거절했다 | `no user service manager here: the start-without-login step was not done — run this line again and allow it` |
| `pair_state` 의 이유 | `pair_state.py:92-111` 의 `reason_text` |
| 워커: 60 초 동안 아무것도 없다 | `the worker did not register within 60 seconds — log: <path>; last lines: …` |
| 코디네이터: 60 초 안에 health 가 없다 | `the coordinator did not answer on <url> within 60 seconds — log: <path>; last lines: …` |
| 관리자 권한을 거절했다 | `not done (administrator rights declined): <steps> — run this line again to do them` |

### 4.12 가드(결정 572)

2판과 같다. `tools/guard_production.py` 에 규칙을 더한다. 운영 설치가 있는 컴퓨터에서 설치 프로그램을 **실행하는** 명령을 거절한다. 거절하는 모양은 넷이다.

- 셸 낱말(`sh`, `bash`, `zsh`, `dash`, `ksh`) 뒤에 `rcm-install.sh` 로 끝나는 경로가 오는 명령. 옵션이 `-n`(문법 검사) 하나뿐이면 거절하지 않는다.
- `rcm-install.sh` 로 끝나는 경로가 명령 낱말인 명령.
- `rcm-install.sh` 로 끝나는 URL 을 받아(`curl`, `wget`) 셸 낱말로 넘기는 명령.
- `python…` 에 `-m remote_ci_monitor.install` 을 준 명령. `--remove` 를 준 것도 거절한다.

이 네 모양은 IN43 이 본다. 이름을 대거나 읽기만 하는 명령은 통과한다. `cat`, `less`, `grep`, `shellcheck`, `sh -n`, 그 파일의 `git diff` 와 `git show` 가 그렇다(IN68). 허용하는 길은 없다. 에이전트는 그 컴퓨터에서 설치 프로그램을 실행하지 않는다. 시험은 가짜 서비스 관리자와 임시 `HOME` 을 쓰고 서비스 스캔을 주입한다. 실제 `sudo`, `installer`, `brew`, 패키지 관리자, 서비스 관리자에도 이르지 않는다(§7.3).

### 4.13 M9 · M10 이 들어올 자리(결정 569 · 570)

- M9: §4.2 의 9 단계에서 찾은 코디네이터가 없으면 M9 의 판정을 부른다(오너의 답 M9-1 (b)). M9 PR4 는 설치 프로그램의 등록을 다시 쓸 수 있다. 교체 버튼(M9-2 (b))과 옛 메인이 서브가 되는 일(M9-3 (b))은 M9 의 것이다.
- M10: `EXTRA_ADMIN_STEPS` 는 `AdminStep(name, argv, why)` 를 내는 제공자들의 튜플이고 11 단계에서 부른다. M8 에서는 비어 있다(IN42). M10 이 자기 sshd 단계를 더한다. 오너가 승인한 값은 「서브에 sshd 가 꺼져 있으면 설치가(관리자 암호를 받은 김에) 켠다」 다. M10 의 키 교환은 등록 뒤에 돈다. `install.remove_service` 는 M10 의 끊기가 쓴다.
- M10 에 남기는 메모가 있다. M8 의 결정은 아니다. rcm 이 sshd 를 켜면 키 전용이 아닌 한 LAN 에 비밀번호 로그인이 열린다. rcm 이 sshd 를 켰을 때만 키 전용 drop-in 을 쓰면 사람 손 없이 장치로 막을 수 있다(원칙 5).

### 4.14 화면마다 누가 무엇을 그리나

화면이 본선이고 CLI 는 같은 API 를 부르는 뒷길이다. 사람이 M8 의 일을 보거나 누르는 화면을 어느 묶음이 그리는지 적는다.

| 사람이 하는 일 | 화면(본선) | CLI(뒷길, 같은 API) | 누가 그리나 |
|---|---|---|---|
| 새 컴퓨터를 승인하고 워커 · 클라이언트와 풀을 고른다(H3) | 코디네이터 웹의 「근처 기기」 탭, 지금 있는 knock 창 | `rcm pair` / `rcm setup --pair` | M5w(이미 있다). M8 은 거기서 아무것도 바꾸지 않는다 |
| 컴퓨터마다 도구가 코디네이터와 맞는지 본다 | 코디네이터 웹 기계 절의 태그 「일치 / 불일치 / 견주지 못함」 | `rcm machines --json`(`coordinator_match`), `rcm doctor --role worker` | **M8 PR2**(`probeShort` · `probeSummary` 구역) |
| 같은 것을 워커 카드에서 본다 | M12 의 보드(M12 가 원하면) | — | M12(`probeShort` 를 부를 수 있다) |
| 연결된 컴퓨터를 보고 하나를 지운다 | 코디네이터 웹의 근처 기기 → 연결된 기기 | `rcm token revoke` | M5z |
| 서브에서 끊는다 | 서브의 웹 「끊기」 | M10 의 CLI | M10 · M12. M8 은 `remove_service` 를 낸다 |
| 코디네이터를 넘긴다 | 코디네이터 웹의 버튼 | M9 의 CLI | M9 |
| 새 컴퓨터에 설치한다 | 터미널의 한 줄(그 컴퓨터에는 아직 화면이 없다) | — | M8 |
| 코디네이터를 올린다 | 코디네이터에서 터미널의 한 줄(H6. 버튼 없음, §4.8) | — | M8 |

### 4.15 얼리는 계약

| 계약 | 바뀌는 것 |
|---|---|
| `/api/status` `schema_version` | 없음 |
| DB 버전 · 마이그레이션 | 없음(`DB_VERSION = 27`) |
| 워커 프로토콜 | 없음(2) |
| 전송 형식 | `GET /worker/spec`: `probes[].reference`, `tools[].install_argv` · `install_admin` · `version_capture`. `GET /api/machines`: `machines[].fingerprint.probes[].coordinator_match`. 모두 더하기만 한다 |
| doctor JSON | `to_install`(`method` 포함), `versions_unknown`, `probes[name].reference`. `doctor_version` 은 그대로다 |
| 설정 | `[[tools]]` 의 `install_argv`, `install_admin`, `version_capture`. 새 키이고 더 옛 rcm 은 이 키를 거절한다 |
| CLI | `rcm` 의 명령과 플래그: 없음. `rcm setup` 의 대화형 문구: 먼저 찾고 한 대면 쓴다. 설치 프로그램의 플래그(sh 의 `--wheel`, py 의 일곱. `--remove` 포함)와 종료 코드 0 · 1 · 2 · 130 |
| 웹 | 기계 절의 태그와 i18n 키 셋 |
| 설치 프로그램의 상태 파일 | 안에서만 쓴다(`rcm-install.json`, `upgrade.json`, `rcm-install.lock`, `.rcm-install-ok`, `adopted-services/`) |
| 릴리스 | `release.yml` 은 바꾸지 않는다. 릴리스 커밋이 `rcm-install.sh` 에 값을 찍는다(575) |

## 5. 작업 분할과 병렬

구현 PR 은 2판과 같은 다섯이다. 오너가 「ci 를 최소화해서 올려 진짜 필요한것들만」 이라고 했기 때문이다. 새 일은 PR2 와 새 PR4 에 넣었다. 2판의 PR4(코디네이터 설치)와 PR5(올리기)는 PR5 하나로 합쳤다. PR0 은 이 명세 PR 이다. 「owns」 는 그 PR 만 고치는 파일이고 「shared」 는 다른 PR 이나 다른 세션과 함께 고치는 파일이다. 레인 칸의 `full` 은 실기와 엣지 점검까지 하는 전체 레인이다. 레인은 오너가 확정했다(결정 577).

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 같이 도는 것 | owns | shared · 머지 순서 | 레인 추천 |
|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m8-one-step-install-workplan` | 이 명세 + PLAN E1~E4 | — | 0 | — | `docs/m8-workplan.md` | `PLAN.md` | — |
| PR1 | `feat/setup-finds-coordinator-first` | `mdns.search_servers`(M9 PR1 과 같은 서명) · `core/pick.py`(하나면 그것, 여럿이면 목록) · setup 의 찾기 먼저(§4.3) · 기기 화면에 찾은 코디네이터 한 줄 · 문서 | PR0 머지 | 1 | PR2 | `src/remote_ci_monitor/core/pick.py`(새) · `tests/test_pick_m8.py`(새) · `tests/test_setup_pick_m8.py`(새) | `src/remote_ci_monitor/mdns.py`(더하기만 — M9 PR1 이 먼저면 그것을 쓰고 주소 합치기만) · `src/remote_ci_monitor/setup.py`(`World.search` 는 M9 PR1 과 같은 필드 · M5y PR6 · M9 PR1 과 겹침, 늦게 머지하는 쪽이 맞춘다) · `src/remote_ci_monitor/knock_client.py`(기기 화면 한 줄) · `docs/usage.md` · `docs/usage.ko.md` · `docs/operating.md`(「Set a machine up」) · `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만 | full — 보안: 기기 비밀과 코드 증명이 어느 서버로 가는지 정한다 |
| PR2 | `feat/tools-match-the-coordinator` | `/worker/spec` `reference` · `[[tools]]` `install_argv` · `install_admin` · `version_capture` · doctor `to_install.method` · `versions_unknown` · `/api/machines` `coordinator_match` · 웹 기계 절의 「일치 / 불일치 / 견주지 못함」(§4.4) | PR0 머지 | 1 | PR1 | `tests/test_tool_versions_m8.py`(새) · `tests/test_tool_config_m8.py`(새) · `tests/web/tool_match_m8.test.js`(새) · `tests/test_web_browser_tool_match_m8.py`(새) | `src/remote_ci_monitor/config.py`(`_TOOL_KEYS` · `ToolHint` · `parse_tools` — M7 PR1 과 겹침) · `src/remote_ci_monitor/capabilities.py`(`worker_spec` · `machine_json` 만, M7 과 겹침) · `src/remote_ci_monitor/core/capability.py`(비교 함수 하나) · `src/remote_ci_monitor/doctor.py` · `src/remote_ci_monitor/core/doctor.py`(M5y PR6 · M7 PR1 과 겹침) · `src/remote_ci_monitor/web/app.js`(`probeShort` · `probeSummary` :1116-1136 만 — M12 요약 · 보드 구역, M5z 근처 기기 구역, M7 이유 줄과 다르다) · `src/remote_ci_monitor/web/i18n.js`(키 셋 더하기만) · `src/remote_ci_monitor/web/style.css`(규칙 더하기만) · `src/remote_ci_monitor/templates/server.toml`(주석 목록의 `[[tools]]` 에 `install_argv` · `version_capture` — 한 명령으로 판을 고를 수 있는 도구만) · `examples/server.toml`(같은 목록) · `rust/rcmw/src/client.rs`(시험 하나 더하기만) · `docs/configuration.md`(`[[tools]]`) · `docs/operating.md`(「rcm doctor」) · `docs/usage.md` · `docs/usage.ko.md`(기계 절) · `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만 | full — wire(`/worker/spec` · `/api/machines` 키) · 웹 화면 |
| PR3 | `feat/install-script-for-worker-and-client` | `rcm-install.sh`(Python 설치 빼고) · `install.py`(`bootstrap`) · `core/install.py` · 넘겨받기 · 거절 · 표지 · 잠금 · 찾기(하나 · 여럿 · 막힘 다시 찾기) · setup 호출 · 등록 · 「됐다」 · Local Network 다시 시작 · `--remove` · `remove_service` · 가드(§4.1~4.3 · 4.9 · 4.10 · 4.11 · 4.12) · 사용 문서 · 판 맞춤 시험 | PR1 · PR2 머지 | 2 | — | `examples/install/rcm-install.sh`(새) · `src/remote_ci_monitor/install.py`(새) · `src/remote_ci_monitor/core/install.py`(새) · `tests/test_install_m8.py`(새) · `tests/test_install_script_m8.py`(새) · `tests/test_guard_install_m8.py`(새) · `tests/test_docs_m8_install_version.py`(새) | `tools/guard_production.py`(더하기만) · `README.md` · `README.ko.md` · `docs/usage.md` · `docs/usage.ko.md` · `docs/operating.md` · `docs/commands.md` · `docs/commands.ko.md` · `CONTRIBUTING.md`(「Releasing」, M5y PR9 와 더하기만) · `PLAN.md`(E5) · `CHANGELOG.md` · `scripts/mutcheck.py` · `tests/doc_readers.txt` 더하기만 | full — 보안: 받은 파일 설치 · 서비스 등록 · 가드 훅 · 짝짓기 |
| PR4 | `feat/install-asks-admin-once` | 관리자 암호 한 번(`AdminSession`) · sh 의 Python 설치(`PY_PKG_*` · `PY_PACKAGES`) · linger · `EXTRA_ADMIN_STEPS` 자리 · 한 화면 한 허락 · 도구 설치 · 다시 재기 · 설치 뒤 워커 한 번 다시 띄우기(§4.5 · §4.6) | PR3 머지 | 3 | — | `tests/test_install_admin_m8.py`(새) · `tests/test_tool_install_m8.py`(새) | `examples/install/rcm-install.sh` · `src/remote_ci_monitor/install.py` · `src/remote_ci_monitor/core/install.py`(PR3 다음, 이어서) · `docs/usage.md` · `docs/usage.ko.md` · `docs/operating.md` · `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만 | full — 보안: 관리자 권한 · 메인이 준 명령 실행 |
| PR5 | `feat/install-sets-up-and-upgrades-the-coordinator` | 코디네이터 역할 설치(M9 판정 · `worker_binaries_dir` · `rcmw` · 찾은 도구의 버전 프로브 켜기 — M11 요청) · health 「됐다」 · 메인 다시 실행 = 올리기 · 일지 · 스스로 만드는 admin 토큰 · 되돌리기 · 백업 되돌리기 확인(§4.7 · §4.8) · 실기 스크립트 | PR4 머지 · M9 PR1 머지(역할 없는 길만; 없으면 그 길은 `--role` 을 요구하는 종료 2 로 남고 M9 PR1 머지 뒤 이어서 붙인다) | 4 | — | `tests/test_install_coordinator_m8.py`(새) · `tests/test_install_upgrade_m8.py`(새) · `tests/test_e2e_install_upgrade_m8.py`(새) · `tests/m8_release_fixture.py`(새) · `scripts/acceptance/m8_live.py`(새) | `src/remote_ci_monitor/install.py` · `src/remote_ci_monitor/core/install.py`(PR4 다음) · `src/remote_ci_monitor/setup.py`(`World.worker_binaries_dir`) · `src/remote_ci_monitor/core/setup.py`(`server_toml` 인자 · 주석 블록을 꺼내는 함수 하나)(M5y PR6 · M9 PR1 · PR4 와 겹침 — 늦게 머지하는 쪽이 맞춘다) · `docs/configuration.md`(「worker_binaries_dir」) · `docs/operating.md`(「Upgrade」) · `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만 | full — 재시작 · 신호 · DB 헤더 · 보안(바이너리 · admin 토큰) |

머지 순서는 PR0, PR1 과 PR2(둘은 서로 아무 순서), PR3, PR4, PR5 다. PR3~PR5 는 `install.py` 와 `core/install.py` 를 함께 고치므로 차례로 간다.

PR 하나만 머지된 상태에서 바뀌는 것은 아래와 같다.

- PR1 은 setup 의 대화형 문구만 바꾼다.
- PR2 는 키, 설정 키, 웹 태그를 더한다.
- PR3 은 새 파일을 더한다. README 에 한 줄이 들어가기 전에는 그 파일을 부르는 것이 없다(결정 575).
- PR4 는 설치 프로그램 안에서만 움직인다.
- PR5 는 설치 프로그램이 코디네이터 역할로 돌 때만 움직인다.

다른 세션과 함께 고치는 파일은 아래와 같다.

- M9(1판 `e749d38e`): M9 의 PR1 이 `search_servers` · `ServerSearch` · `World.search` 를 같은 서명으로 정의하고 첫 역할 판정도 정의한다. 기본은 **M9 PR1 이 M8 PR1 보다 먼저 머지되는 것**이다. 아니면 M8 PR1 이 그 서명으로 검색을 정의한다. M8 PR5 는 M9 의 판정을 부른다. M9 PR4 는 M8 의 등록을 다시 쓸 수 있다. 메인 세션이 M9 세션에 알린다.
- M10(1판 `fcfdf730`): M8 PR4 가 머지된 뒤에 자기 sshd 단계를 `EXTRA_ADMIN_STEPS` 에 더한다. M8 PR3 이 머지된 뒤에 `install.remove_service` 를 부른다. 메인 세션이 M10 세션에 알린다. M10 1판의 결정 620 과 「서비스 관리자 호출 0」 은 오너가 승인한 값에 따라 바뀐다.
- M12(1판 `c91a8b0b`): `app.js` 의 구역이 다르다. M12 는 요약과 보드를 고치고 M8 은 `probeShort` / `probeSummary` 를 고친다. `i18n.js` 와 `style.css` 는 서로 더하기만 한다. 늦게 머지하는 쪽이 맞춘다.
- M5z: `app.js` 의 근처 기기 구역을 맡는다. M8 은 그 구역을 건드리지 않는다.
- M5y: `setup.py` · `doctor.py` · `core/doctor.py` 가 PR6 과 겹친다. `CONTRIBUTING.md` 「Releasing」 은 PR9 와 서로 더하기만 한다.
- M7: `config.py`, `capabilities.py`, `core/doctor.py`, `app.js`, `i18n.js` 가 겹친다(M7 의 PR1 · PR3 · PR4 · PR5). 늦게 머지하는 쪽이 맞추고 양쪽의 시험이 초록이어야 한다.

`PLAN.md` 는 아래 줄을 고친다.

| # | 자리 | 고침 | PR |
|---|---|---|---|
| E1 | `PLAN.md:1` | 판 줄을 머지 순서로 다음 번호로 | PR0 |
| E2 | `PLAN.md:20` 뒤(다른 1.0.0 명세가 먼저 들어왔으면 그 뒤) | M8 문단: 명세, 결정 550~579, DB 그대로 | PR0 |
| E3 | M5z 마일스톤 줄(`PLAN.md:648`) 뒤 | M8 마일스톤 줄 | PR0 |
| E4 | 결정 번호 문단(`PLAN.md:772` 근처) | 550~579 는 `docs/m8-workplan.md` §11 | PR0 |
| E5 | 「패키지·모듈 구조」(`PLAN.md:545`) | `install.py` · `core/install.py` · `core/pick.py` · `examples/install/` | PR3 |

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 · `tools/scenario_trace.py docs/m8-workplan.md` | PR0 | — | [ ] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 | PR0 | 0 | [ ] |
| 2 | 오너 답(2026-12-03)을 §11 에 · 남은 질문 없음 확인 | — | 1 | [ ] |
| 3 | PLAN E1~E4 · 마지막 라운드 · PR0 머지 | PR0 | 2 | [ ] |
| 4 | `search_servers`(M9 PR1 과 순서 맞춤) · `core/pick.py` · setup 찾기 먼저 · 기기 화면 줄 | PR1 | 3 | [ ] |
| 5 | 찾기 문서(영 · 한) | PR1 | 4 | [ ] |
| 6 | `/worker/spec` `reference` · `tools` 키 · Rust 무시 시험 · `[[tools]]` 새 키 검사 | PR2 | 3 | [ ] |
| 7 | doctor `to_install.method` · `versions_unknown` · `/api/machines` `coordinator_match` · 문서 | PR2 | 6 | [ ] |
| 8 | 웹 기계 절 태그 · i18n · 브라우저 시험 | PR2 | 7 | [ ] |
| 9 | `rcm-install.sh` · 임시 폴더 · digest · root · Python 찾기 · `bootstrap` 넘겨받기 · 거절 · 표지 · 잠금 · venv | PR3 | 4 · 7 | [ ] |
| 10 | `install.py` 찾기 · setup 호출 · 등록 · 60초 확인 · Local Network 다시 시작 · 진단 줄 | PR3 | 9 | [ ] |
| 11 | `--remove` · `remove_service` · 가드 · README 한 줄 자리 · CONTRIBUTING 「Releasing」 · 판 맞춤 시험 · PLAN E5 | PR3 | 10 | [ ] |
| 12 | 실기: macOS 와 Linux 각 한 대, 헤드 wheel 을 `--wheel` 로(IN26 · IN37) | PR3 | 11 | [ ] |
| 13 | `AdminSession` · sh 의 Python 설치 · linger · `EXTRA_ADMIN_STEPS` · 한 화면 · 도구 설치 · 다시 재기 · 문서 | PR4 | 12 | [ ] |
| 14 | 실기: 암호 한 번(IN108), Python 없는 Mac · Linux | PR4 | 13 | [ ] |
| 15 | 코디네이터 역할 설치(M9 판정) · health 확인 · `worker_binaries_dir` · `rcmw` · 버전 프로브 켜기(M11 요청) · 문서 | PR5 | 14 · M9 PR1 | [ ] |
| 16 | 메인 올리기 · 일지 · admin 토큰 · 되돌리기 · 백업 확인 · 문서 | PR5 | 15 | [ ] |
| 17 | 실기: 도는 잡 · 홀드 · Python 서브 · Rust 서브 따라감(IN49 · IN53 · IN54 · IN61) | PR5 | 16 | [ ] |
| 18 | PR 마다: 변이(§7.2)가 들어갔고 빨개진다 | PR1~PR5 | — | [ ] |
| 19 | PR 마다: 기존 시험의 단언이 약해지지 않았다(뒤집는 결정의 단언만 고친다) | PR1~PR5 | — | [ ] |
| 20 | 릴리스(메인 세션): 스크립트 판 · `PY_PKG_*` · README 한 줄 · dev→main 개인정보 점검(§8) | 릴리스 | 12~17 | [ ] |
| 21 | 릴리스 뒤 실기: README 의 한 줄 그대로(IN67) | 릴리스 | 20 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 scenario-author 가 쓴 표를 바탕으로 만들었다. 거기서 바뀐 것은 §12 에 있다. 「확인할 결과」 나 「어디서」 칸이 `(live)` 로 끝나는 행은 실기로 증명한다.

<!-- scenario-prefix: IN -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| IN1 | [한 대 · 저절로] TTY 에서 `rcm setup --role worker --knock`(`--server` 없음), mDNS 에 코디네이터 한 대가 답한다 | stdin 읽기가 0 번이고, knock 신청이 간 URL 이 그 한 대뿐이며, 기기 화면에 코드 줄 앞에 그 코디네이터의 이름 · 주소 줄이 있다 | 단위(가짜 응답기 · 가짜 서버 요청 기록) | PR1 |
| IN2 | [여러 대 · 답 없음] 세 대가 답하고 답이 EOF 다 | 종료 2 이고 쓴 파일 0, knock 신청 0 이다(여럿이면 저절로 고르지 않는다) | 단위 | PR1 |
| IN3 | [여러 대] 세 대가 답하고 2 를 고른다 | 세 줄이 나오고, 답하기 전에 어느 주소로도 HTTP 요청(hello · health · knock)이 0 건이며, knock 신청이 간 URL 이 2 번 줄의 주소 하나뿐이다 | 단위 | PR1 |
| IN4 | [한 대가 두 번] 같은 `(이름, 포트)` 가 두 인터페이스에서 서로 다른 주소로 답한다 | 한 줄로 나오고 그 줄에 주소 둘이 적힌다 | 단위 | PR1 |
| IN5 | [아무도 없음 · 역할을 줌] `--role worker` TTY, 검색이 성공했고 답이 0 건이다 | `no coordinator answered on this network` 와 `--server http://<address>:8787` 안내가 나오고 「검색이 막혔다」 문장은 나오지 않는다 | 단위 | PR1 |
| IN6 | [다시 찾기] 0 건 화면에서 `r` 을 치고, 그 사이 응답기 하나가 뜬다 | 그 서버 한 줄이 나오고 그 서버로 knock 신청이 간다 | 단위 | PR1 |
| IN7 | [검색이 막힘] 소켓이 `EHOSTUNREACH` 로 실패한다(darwin) | `could not search this network: EHOSTUNREACH` 와 Local Network 안내가 나오고 `no coordinator answered` 는 나오지 않는다 | 단위(가짜 소켓 errno) | PR1 |
| IN8 | [막힘 뒤 주소] setup TTY 의 막힌 화면에서 주소를 친다 | knock 신청이 그 주소로 가고 설정의 `server` 가 그 주소다 | 단위 | PR1 |
| IN9 | [WSL] `in_wsl` 이 참이고 0 건이다 | `WSL_MULTICAST_HINT` 문장이 나온다 | 단위(가짜 `/proc/version`) | PR1 |
| IN10 | [비TTY] TTY 가 아니고 `--pair` 에 `--server` 가 없다 | mDNS 질의 0 번, 종료 2, 쓴 파일 0 이다 | 단위 | PR1 |
| IN11 | [가짜가 혼자 답함 · knock] 하나뿐인 응답기가 코드를 모르는 가짜다 | 기기 비밀이 실린 요청이 그 가짜 하나에만 가고, `worker.toml` 쓰기가 0 이다 | 단위 · e2e(시험 서버, 포트 8790~8899, `advertise = false`) | PR1 |
| IN12 | [가짜를 고름 · pair] `--pair` 로 고른 서버가 다른 `pair.key` 를 가진다 | 종료 1, 설정 쓰기 0, 가짜가 받은 요청에 토큰 · `pair_secret` 이 0 번이다 | 단위 | PR1 |
| IN13 | [목록 글 정리] TXT 이름에 ESC · 줄바꿈 · bidi 제어 글자가 있다 | 목록 줄과 기기 화면의 코디네이터 줄에 그 글자들이 없다 | 단위 | PR1 |
| IN14 | [비회귀] PR1 뒤 `rcm discover`(JSON 키 `name host port ips address version lanes`, 없으면 종료 1), `server = "auto"`, 비TTY `--knock` LAN 모드(기기 화면 두 줄 그대로), `--role … --yes` | 기존 시험(`tests/test_cli_discover.py` · `tests/test_mdns_knock.py` · `tests/test_knock_client.py` · `tests/test_setup.py` · `tests/test_setup_knock.py` · `tests/test_follow_cli.py`)의 단언이 바뀌지 않고 초록이다 | 기존 시험 · 단언 diff | PR1 |
| IN15 | [Windows 흐름] `World.platform = "win32"`, TTY, `--knock`, `--server` 없음, 한 대 | IN1 과 같은 결과다 | 단위 | PR1 |
| IN16 | [기준값] 로컬 레인이 있는 코디네이터의 `@local` 프로브 값이 `Flutter 3.47.8` 이다 | `GET /worker/spec` 의 그 프로브 `reference` 가 `Flutter 3.47.8` 이다 | 단위 | PR2 |
| IN17 | [기준값 없음] 로컬 레인이 0 인 코디네이터 | 모든 프로브의 `reference` 가 null 이다 | 단위 | PR2 |
| IN18 | [옛 워커] `reference` 와 `tools[]` 새 키가 든 명세를 옛 doctor 파서와 `rcmw` 가 읽는다 | 둘 다 오류 없이 읽는다(Python `parse_spec`, cargo 시험) | 단위 | PR2 |
| IN19 | [빠진 도구 · 방법 있음] 프리셋이 `flutter` · `java` 를 요구하고 `[[tools]]` 에 `darwin` 문구와 `install_argv.darwin` 이 있다. 이 머신(darwin)에 둘 다 없다 | `to_install` 에 두 항목이 `reason: missing`, 그 문구, `method.argv` 가 설정의 argv 로 있다 | 단위 | PR2 |
| IN20 | [방법 없음] `[[tools]]` 에 없거나 이 OS 의 `install_argv` 가 없는 도구가 빠졌다 | 그 항목의 `install` · `method` 가 null 이다(지어내지 않는다) | 단위 | PR2 |
| IN21 | [다른 OS] Windows 워커이고 그 도구의 문구 · argv 가 `darwin` 뿐이다 | `install` · `method` 가 null 이다(`any` 가 있으면 `any`) | 단위 | PR2 |
| IN22 | [불일치] 이 머신의 프로브 값이 `reference` 와 다르다 | 그 도구가 `reason: differs` 로 `here` · `coordinator` 두 값과 함께 있다 | 단위 | PR2 |
| IN23 | [기준을 모름] `reference` 가 null 이다 | 그 프로브는 `differs` 로 들지 않고 「일치」 로도 세지 않는다 | 단위 | PR2 |
| IN24 | [옛 서버] 명세에 `reference` 키가 없다 | 모든 프로브가 `versions_unknown` 에 `why: old_server` 로 있다 | 단위 | PR2 |
| IN25 | [종료 코드 그대로] 같은 머신 · 같은 명세에서 `to_install` · `versions_unknown` 이 있을 때와 없을 때 | doctor 의 종료 코드가 같다 | 단위 | PR2 |
| IN26 | [한 줄 설치 · macOS · Linux] 빈 새 기기에서 PR 헤드의 `rcm-install.sh` 를 헤드 wheel 과 `--wheel` 로 실행하고, 하나뿐인 코디네이터를 저절로 찾고, 그 웹 근처 기기 탭에 코드를 친다 | 서브에서 친 것은 그 한 줄뿐이고, 서비스가 로드되고 `rcm machines` 에 그 레인이 보이고 그 서브로 보낸 잡이 `succeeded` 다 (live) | 실기(macOS 한 대 · Linux 한 대) | PR3 |
| IN27 | [「됐다」 · 워커] 가짜 서비스 관리자 · 가짜 코디네이터, `pair_state` 가 60 초 동안 registered 가 아니다 | 종료 1 이다. registered 가 되는 경우에만 종료 0 이다 | 단위(주입 시계) | PR3 |
| IN28 | [비밀] 설치를 끝까지 돈다(워커 · 클라이언트) | stdout · stderr · 설치 로그 · 띄운 프로세스의 argv 에 토큰 · `pair_secret` · `knock_secret` · 코드가 0 번 나온다 | 단위 | PR3 |
| IN29 | [코드 · 암호 플래그 없음] `--code ABCDE-FGHJK` 나 `--password x` 를 준다 | 종료 2, 설치 자리가 생기지 않고 임시 폴더가 지워진다 | 단위 | PR3 |
| IN30 | [wheel 지문] 받은 wheel 의 sha256 이 API `digest` 와 다르다 | 종료 1, 설치 자리가 생기지 않는다(있던 `current` 는 그대로) | 단위(sh, PATH 의 가짜 `curl`) | PR3 |
| IN31 | [다른 rcm 서버 서비스] 이 컴퓨터에 다른 라벨의 rcm 서버 서비스가 있다(운영 빌드 머신 모양) | 종료 1, 그 서비스 파일 · 설정 · `data_dir` 의 바이트가 그대로이고 `~/.local/share/rcm-install` 이 생기지 않는다 | 단위(주입한 서비스 스캔) | PR3 |
| IN32 | [root] `id -u` 가 0 이다 | 종료 2, 만든 파일 0, `sudo` 호출 0 이다 | 단위(sh, 가짜 `id`) | PR3 |
| IN33 | [다시 실행 · 다 됨] 다 끝난 기기에서 같은 줄을 다시 실행한다 | 종료 0, `worker.toml` · 서비스 파일 바이트가 그대로, 짝짓기 요청 0 이다 | 단위 | PR3 |
| IN34 | [단계마다 끊김] 받기 · venv · 설정 쓰기 · 등록 · 확인 단계마다 죽이고 다시 실행한다 | 최종 파일 목록이 끊김 없는 설치와 같고, 토큰은 있는데 `pair_secret` 이 없는 설정이 남은 적이 없다 | 단위 | PR3 |
| IN35 | [발급 뒤 끊김] 토큰 발급 뒤 설정을 쓰기 전에 실패한다 | 종료 1, `issued as '<이름>' but not saved — … rcm token revoke <이름>` 줄이 나오고 토큰 값은 0 번 나온다 | 단위 | PR3 |
| IN36 | [등록 실패 · macOS] `launchctl bootstrap` 이 로그인 세션 없음으로 실패한다 | 종료 1, `log in on this Mac's screen and run this line again` 줄이 나오고 설정 · 서비스 파일은 남는다 | 단위(가짜 서비스 관리자) | PR3 |
| IN37 | [Local Network · 끝내 막힘] darwin 워커 로그에 `No route to host` 가 이어지고 5 분 동안 registered 가 아니다 | 종료 1, 허용할 프로그램 · System Settings 경로를 댄 줄이 나온다(일반 시간 초과 문장이 아니다) | 단위(가짜 로그 · 주입 시계) · 실기 한 번 (live) | PR3 |
| IN38 | [클라이언트] 코디네이터 창이 client 를 고른다 | `client.toml` 만 쓰고 서비스 파일과 로드된 서비스가 0 이다 | 단위 | PR3 |
| IN39 | [도구 · 허락함] `to_install` 에 방법 있는 두 항목(하나는 `install_admin`), 답 Enter | 각 argv 가 화면 차례대로 한 번씩 셸 없이 돌고(가짜 기록), 관리자 항목만 `sudo -n --` 로 돌며, 텍스트 `install` 은 실행되지 않는다 | 단위 | PR4 |
| IN40 | [목록 모름] doctor 가 종료 3(또는 명세를 못 읽음) | `could not tell what to install` 줄이 나오고 `nothing to install` 은 나오지 않으며 실행 0, 설치의 종료 코드는 그대로다 | 단위 | PR4 |
| IN41 | [다 일치] `to_install` 과 `versions_unknown` 이 둘 다 비었고 doctor 종료 0 | `nothing to install for the coordinator's presets` 가 나오고 묻는 줄이 0 이다 | 단위 | PR4 |
| IN42 | [M10 자리 비어 있음] `EXTRA_ADMIN_STEPS` 가 비었다 | `~/.ssh` 아래 파일 해시가 설치 전과 같고 sshd 관련 호출이 0 이다 | 단위(임시 HOME) | PR4 |
| IN43 | [가드 · 실행] 운영 설치가 있는 머신에서 `sh examples/install/rcm-install.sh` · `curl … rcm-install.sh \| sh` · `python -m remote_ci_monitor.install` · `python -m remote_ci_monitor.install --remove` | 가드 훅이 넷 다 거절한다 | 단위 | PR3 |
| IN44 | [Python 없음 · brew] macOS, PATH 에 3.11.4 미만 Python 만, 사용자 소유 가짜 `brew` 가 있다 | `brew install python@3.12` 가 사용자로 한 번 돌고 `sudo` 호출 0, 그다음 wheel 받기로 이어간다 | 단위(sh, 가짜 PATH) | PR4 |
| IN45 | [워커에서 새 판 줄] 설치가 만든 워커 서비스가 있는데 새 태그의 줄을 실행한다 | `current` 와 서비스 파일이 그대로이고 `follows the coordinator's version by itself` 줄이 나온다 | 단위 | PR3 |
| IN46 | [WSL 안] `/proc/version` 에 `microsoft` 가 있고 `--server` 가 없다 | `install-rcm-worker.ps1` 를 가리키는 줄과 종료 2 다 | 단위(sh) | PR3 |
| IN47 | [rcmw 두기] 코디네이터 역할 설치, 가짜 릴리스에 맞는 `rcmw` 와 `SHA256SUMS` | setup 이 쓴 새 `server.toml` 에 `worker_binaries_dir` 이 있고, `<그 폴더>/<판>/aarch64-apple-darwin/rcmw` 와 `SHA256SUMS` 가 생기며 `rcm check --config` 의 `local rcmw` 가 ok 다 | 단위 · e2e | PR5 |
| IN48 | [rcmw 지문] `rcmw` 의 sha256 이 `SHA256SUMS` 줄과 다르다 | 파일을 두지 않고 `Rust workers will run the Python worker` 줄이 나오며 설치의 종료 코드는 그대로다 | 단위 | PR5 |
| IN49 | [Rust 서브 따라감] macOS arm64 Rust 서브(`rust_binary` 없음), 운영자 손 0, 코디네이터를 새 판 줄로 올린다 | 드레인 뒤 `rcm machines` 에서 그 서브가 `rust` 이고 판이 코디네이터와 같다 (live) | 실기(macOS arm64) | PR5 |
| IN50 | [공개 target 없음 · 비회귀] Linux x86_64 워커가 `implementation = "rust"` 이고 `rust_binary` 가 없다 | 지금처럼 종료 2 와 `no rcmw is published for …` 한 줄이다 | 기존 시험 · 단위 | PR5 |
| IN51 | [코디네이터 비TTY · 뒷길] TTY 가 아니고 `--role coordinator --yes` 에 `--bind` 가 없다 | 종료 2, 만든 파일 0 이다 | 단위 | PR5 |
| IN52 | [설치가 쓴 옛 server.toml] 표지의 `files` 에 든 `server.toml` 에 `worker_binaries_dir` 키가 없다 | 그 키가 `set_value` 로 들어가고 다른 바이트는 그대로다 | 단위 | PR5 |
| IN53 | [올리기 · 도는 잡] 메인 올리기 때 잡 하나가 `running`, 하나가 `queued` | 도는 잡이 끝나기 전에는 서버 pid 가 그대로이고 `lost` 가 0 이다 | e2e(시험 서버 · `tests/m8_release_fixture.py`) · 실기 (live) | PR5 |
| IN54 | [되돌릴 수 없는 잡] `irreversible` 잡이 돌거나 그 그룹이 홀드 중이다 | 그 잡 밑에서 재시작하지 않고, 홀드가 올리기 뒤에도 그대로다 | e2e | PR5 |
| IN55 | [운영자가 멈춘 큐] 올리기 전에 이미 `paused` 다 | 올린 뒤에도 `paused` 다 | 단위 | PR5 |
| IN56 | [admin 토큰 · 스스로 만듦] `client.toml` 이 없거나 그 토큰이 admin 이 아니다 | 설치가 `rcm-install-upgrade-` 토큰을 만들어 `/api/whoami` admin 을 확인한 뒤 pause 하고, 끝나면 `rcm token list` 에 그 토큰이 없으며 출력 · 로그 · 일지에 토큰 값이 0 번이다 | 단위(가짜 서버) · e2e | PR5 |
| IN57 | [DB 판 모름] 새 판이 60 초 안에 답하지 않았고 `rcm.sqlite3-wal` 이 비어 있지 않다 | `current` 가 새 판에 남고 «Going back» 줄과 함께 종료 1 이며 `upgrade.json` 이 남고 묻는 줄이 0 이다 | 단위(가짜 서비스 관리자 · 시험 DB 파일) | PR5 |
| IN58 | [새 판이 못 뜸 · 되돌림] 새 판이 60 초 안에 `/api/health` 에 답하지 않고 DB 헤더 `user_version` 이 올리기 전과 같다 | `current` 가 옛 판으로 돌아가고 옛 판의 health 가 답하며, 설치가 멈춘 큐가 resume 되고 종료 1 이다 | 단위(가짜 서비스 관리자 · 가짜 health · 시험 DB 파일) | PR5 |
| IN59 | [새 wheel 지문] 올리기의 새 wheel sha256 이 다르다 | `/pause` 요청 0 번, 토큰 만들기 0 번, 서버 pid 그대로, 종료 1 이다 | 단위 | PR5 |
| IN60 | [editable 메인] 서비스 venv 가 체크아웃을 editable 로 가리킨다(이 레포 운영 모양) | 종료 2, 체크아웃 파일 해시 그대로, 재시작 0 이다 | 단위 | PR3 |
| IN61 | [Python 서브 따라감 · 비회귀] 메인 올리기 중 Python 서브가 잡을 돌린다 | 그 잡이 자기 결과로 끝나고 뒤에 `rcm machines` 의 서브 판이 메인과 같다 (live) | 실기 | PR5 |
| IN62 | [빠진 것 없음 · 판 비교 못 함] 로컬 레인이 0 인 메인에 붙은 워커, 빠진 도구가 없다 | `nothing missing for the coordinator's presets; versions not compared with the coordinator:` 줄이 프로브 이름과 함께 나오고 `nothing to install` 은 나오지 않는다 | 단위 | PR4 |
| IN63 | [판 비교 못 함 목록] `reference` 가 null 인 프로브 둘, 값이 있는 프로브 하나 | doctor JSON `versions_unknown` 에 그 둘이 `why: no_coordinator_value` 로 있고 셋째는 없다 | 단위 | PR2 |
| IN64 | [올리기 · 기다리다 죽음] 설치가 큐를 멈추고 도는 잡을 기다리는 중에 `kill -9` 된 뒤 같은 줄을 다시 실행한다 | 다시 실행이 새 판으로 올리기를 끝내고 큐가 `paused` 가 아니며 `upgrade.json` 이 없고 종료 0 이다 | 단위(가짜 서버 · 가짜 서비스 관리자) | PR5 |
| IN65 | [올리기 · 멈춘 뒤 죽음] 서비스를 멈춘 뒤 시작하기 전에 `kill -9` 된 뒤 다시 실행한다 | 서비스가 새 판으로 떠 health 가 새 판을 답하고, 설치가 멈춘 큐가 resume 되며 종료 0 이다 | 단위(가짜 서비스 관리자) | PR5 |
| IN66 | [「됐다」 · 코디네이터] 코디네이터 역할 설치, 서비스가 떴지만 `/api/health` 가 60 초 동안 이 판으로 답하지 않는다 | 종료 1 과 코디네이터 진단 줄이다. 이 판으로 답하는 경우에만 종료 0 이다 | 단위(주입 시계 · 가짜 health) | PR5 |
| IN67 | [릴리스 뒤 한 줄] 릴리스 뒤 빈 새 기기에서 README 의 한 줄을 그대로 실행한다 | wheel 이 API `digest` 로 검사됐다는 줄이 나오고 서비스가 로드되며 `rcm machines` 에 그 레인이 보인다 (live) | 실기(macOS 한 대 · Linux 한 대) | 릴리스 |
| IN68 | [가드 · 읽기] 운영 설치가 있는 머신에서 `cat`, `sh -n`, `shellcheck`, `git diff` 로 `examples/install/rcm-install.sh` 를 읽는다 | 가드 훅이 넷 다 통과시킨다 | 단위 | PR3 |
| IN69 | [반쯤 지은 판] `versions/<판>` 은 있는데 `.rcm-install-ok` 가 없다 | 그 폴더를 지우고 다시 지어 끝에 `.rcm-install-ok` 가 있고 그 venv 의 `__version__` 이 그 판이다 | 단위 | PR3 |
| IN70 | [표지 없는 폴더] `~/.local/share/rcm-install` 에 파일이 있는데 `rcm-install.json` 이 없다 | 종료 2, 그 폴더의 파일 해시가 그대로다 | 단위 | PR3 |
| IN71 | [pipx 로 깐 옛 워커 · 넘겨받음] 표지가 없고 표준 라벨의 rcm 워커 서비스 하나(pipx venv, editable 아님)가 있다 | 옛 서비스가 내려지고(가짜 관리자 기록) 그 파일이 `adopted-services/` 로 옮겨지며, 새 서비스가 같은 라벨 · 같은 `worker.toml` 로 `current/bin/rcm` 을 가리키고 짝짓기 요청이 0 이다 | 단위(주입한 서비스 스캔 · 가짜 서비스 관리자) | PR3 |
| IN72 | [PATH 의 다른 rcm] `~/.local/bin/rcm` 이 pipx venv 를 가리키는 심링크다 | 그 심링크가 그대로이고 두 경로를 댄 한 줄이 나온다 | 단위 | PR3 |
| IN73 | [TTY 없음] `/dev/tty` 를 열 수 없는 환경에서 `--server` 없이 실행한다 | 한 대면 knock 이 그 한 대로 가고 코드가 stdout 에 나오며 stdin 읽기 0 이다. 세 대면 종료 2, 쓴 설정 0 이다 | 단위(sh · py) | PR3 |
| IN74 | [잘린 스크립트] `rcm-install.sh` 의 앞 절반만 `sh` 에 들어간다 | 아무 명령도 돌지 않고(가짜 `curl` · `mktemp` · `sudo` 호출 0) 만든 파일 0 이다 | 단위(sh) | PR3 |
| IN75 | [다른 주소의 자산] 릴리스 JSON 의 wheel `browser_download_url` 이 `https://github.com/monocsp/remote_ci_monitor/releases/download/v<판>/` 로 시작하지 않는다(또는 `http://`) | 그 주소로 받는 요청 0 번, 종료 1 이다 | 단위(sh, 가짜 `curl`) | PR3 |
| IN76 | [DB 가 올라감 · 되돌림 승낙] 새 판이 60 초 안에 답하지 않았고 헤더 `user_version` 이 올랐고 `backup/rcm.sqlite3.v<옛>.bak` 이 있다. 답 `y` | 바뀐 DB(+`-wal` · `-shm`)가 `backup/rcm.sqlite3.failed-<새 판>-…` 로 옮겨져 남고, 백업이 `rcm.sqlite3` 로 들어가 옛 판의 health 가 답하며, 설치가 멈춘 큐가 resume 되고 종료 1 이다 | 단위(가짜 서비스 관리자 · 시험 DB 파일) | PR5 |
| IN77 | [새 모듈이 올린다] 메인에서 새 태그의 줄을 실행한다 | 올리기를 수행한 Python 이 `versions/<새 판>/venv/bin/python` 이고 그 모듈의 `__version__` 이 새 판이다 | 단위 | PR5 |
| IN78 | [동시에 둘] 설치 하나가 잠금을 쥔 동안 같은 컴퓨터에서 둘째를 실행한다 | 둘째가 `another rcm-install is running here` 와 종료 1 이고 쓴 파일 0 이다 | 단위 | PR3 |
| IN79 | [다른 판의 일지] `upgrade.json` 의 `to` 가 이번 줄의 판과 다르다 | 종료 2, 그 판의 줄을 다시 실행하라는 줄이 나오고 큐 · 서비스 · `current` 가 그대로다 | 단위 | PR5 |
| IN80 | [막힘 → 허용] 설치기, darwin, 검색이 두 번 `EHOSTUNREACH` 로 막힌 뒤 세 번째에 코디네이터 한 대가 답한다 | stdin 읽기 0 으로 그 한 대에 knock 신청이 가고 막힘 줄은 한 번만 나온다 | 단위(가짜 소켓 · 주입 시계) | PR3 |
| IN81 | [막힘은 메인이 되지 않음] 설치기, `--role` 없음, 120 초 동안 검색이 막혀 있다 | 종료 1, `server.toml` · 서버 서비스 파일 0, M9 판정 함수 호출 0 이다 | 단위(주입 시계) | PR5 |
| IN82 | [관리자 암호 한 번] Linux, Python 없음 · linger 꺼짐 · `install_admin` 도구 하나 | 가짜 `sudo` 기록에서 `-n` 없는 호출이 `sudo -v` 하나뿐이고 나머지는 `sudo -n` 이며 마지막 호출이 `sudo -k` 이고, 도구 화면에서는 `Install these now? [Y/n]` 로 묻는다 | 단위(sh · py, 가짜 sudo) | PR4 |
| IN83 | [암호는 설치가 보지 않는다] IN82 를 끝까지 돈다 | 모든 sudo 호출에 `-S` · `-A` 가 없고 env 에 `SUDO_ASKPASS` 가 없으며 sudo 의 stdin 이 파이프가 아니고, 가짜 tty 에 친 암호 글자가 stdout · stderr · 로그 · argv 에 0 번이다 | 단위 | PR4 |
| IN84 | [승격 거절] `sudo -v` 가 종료 1 이다(관리자 단계: linger · 관리자 도구 하나, 사용자 도구 하나) | 사용자 도구는 돌고 워커는 등록되고 종료 0 이며, 요약의 `not done (administrator rights declined):` 에 linger 와 그 관리자 도구만 있다 | 단위 | PR4 |
| IN85 | [root 로 통째로 돌지 않음] IN82 를 끝까지 돈다 | `sudo -n --` 뒤의 argv 가 모두 linger · `EXTRA_ADMIN_STEPS` · 허락받은 관리자 도구 · Python 설치 argv 가운데 하나이고 `sh` · `python` · `rcm` · `env` 로 시작하는 것이 0 이다 | 단위 | PR4 |
| IN86 | [Python 패키지 지문] macOS, brew 없음, 받은 python.org pkg 의 sha256 이 `PY_PKG_SHA256` 과 다르다 | 종료 1, `sudo -v` · `installer` 호출 0 이다 | 단위(sh, 가짜 `curl`) | PR4 |
| IN87 | [공식 Python 없음] Linux, 가짜 apt 의 후보가 `python3 3.11.2` 이고 더 새 패키지가 없다 | 종료 1, 배포판과 그 판을 댄 줄이 나오고 `sudo` 호출 0 이다 | 단위(sh, 가짜 apt) | PR4 |
| IN88 | [도구 · 허락 안 함] 답이 `n` 이거나 EOF 다 | 도구 실행 0, 요약에 그 도구들이 설치 안 됨으로 있고 종료 코드는 그대로다 | 단위 | PR4 |
| IN89 | [도구 · 방법 없음] `method` 가 null 인 항목뿐이다 | `no install method from the coordinator for <os>` 가 나오고 실행 0, 묻는 줄 0 이다 | 단위 | PR4 |
| IN90 | [메인의 판을 따라감] `version_capture = "Flutter ([0-9][0-9.]*)"`, 기준값 `Flutter 3.47.8 • channel stable`, argv `["fvm", "install", "{version}"]` | 돈 argv 가 `fvm install 3.47.8` 이다 | 단위 | PR4 |
| IN91 | [판 글 검사] 잡은 값이 `-rf` 이거나 공백이 있거나 잡히지 않는다 | 그 argv 는 돌지 않고 까닭을 댄 줄이 나온다 | 단위 | PR4 |
| IN92 | [설치 뒤 다시 잼] 설치한 뒤에도 프로브가 기준값과 다르다 | 요약에 그 도구가 불일치(`differs from coordinator`)로 두 값과 함께 나오고 종료 코드는 그대로다 | 단위 | PR4 |
| IN93 | [짝짓기 전에는 받지 않음] 짝짓기가 실패했다(설정을 쓰지 않음) | `/worker/spec` 읽기 0, 도구 실행 0, `sudo` 호출 0 이다 | 단위 | PR4 |
| IN94 | [설정 검사] `install_argv` 의 argv[0] 이 `sudo` · `sh`, 목록이 아님, 제어 글자, 33 개 원소, `install_admin` 의 모르는 OS 키, 그룹이 둘인 `version_capture` | 서버 기동이 그 도구 이름을 댄 `ConfigError` 로 실패한다 | 단위 | PR2 |
| IN95 | [`/api/machines` 일치] `@local` 값 `Flutter 3.47.8`, 원격 A 같음, B `Flutter 3.41.9`, C 오류 · 보고 없음 | A `coordinator_match: true`, B `false`, C `null`, `@local` 자신 `null` 이고 레인 0 서버에서는 모두 `null` 이다 | 단위 | PR2 |
| IN96 | [웹 · 일치 표시] IN95 의 문서로 기계 절을 그린다 | A 「일치」, B 「불일치」(두 값이 제목에), C 「견주지 못함」이고 `null` 이 「일치」 로 그려지는 곳이 0 이다 | node 단위 · 브라우저(CDP) | PR2 |
| IN97 | [옛 서버 · 웹] `coordinator_match` 키가 없는 문서 | 태그를 그리지 않는다(「일치」 0) | node 단위 | PR2 |
| IN98 | [pipx 코디네이터는 넘겨받지 않음] 표지가 없고 표준 라벨의 rcm 서버 서비스(pipx venv)가 있다 | 종료 1, 그 서비스 파일 · 설정 바이트가 그대로이고 설치 자리가 없다 | 단위(주입한 서비스 스캔) | PR3 |
| IN99 | [지우기] 설치가 만든 워커에서 `--remove` | 가짜 관리자에 그 라벨의 내리기 호출이 있고 서비스 파일 · 설치 자리 · 이 자리를 가리키던 `~/.local/bin/rcm` 이 없고, `worker.toml` 은 남으며 종료 0 이다 | 단위 | PR3 |
| IN100 | [지우기 · 표지 없음] 표지가 없는 컴퓨터에서 `--remove` | 종료 2, 지운 파일 0, 서비스 관리자 호출 0 이다 | 단위 | PR3 |
| IN101 | [메인 없음 → 메인] 설치기, `--role` 없음, 검색 성공 · 0 건 | M9 판정으로 코디네이터-워커 설정과 서버 서비스가 등록되고 stdin 읽기 0, `/api/health` 가 이 판으로 답해 종료 0 이다 | 단위(M9 판정 · 가짜 서비스 관리자) | PR5 |
| IN102 | [토큰은 옛 빌드로] 올리기의 토큰 만들기 | `token add` 를 돈 실행 파일이 `versions/<옛 판>/venv/bin/rcm` 이고 그 단계 앞뒤의 DB 헤더 `user_version` 이 같다 | 단위 | PR5 |
| IN103 | [토큰이 남지 않음] 토큰을 만든 뒤 `kill -9` 되고 다시 실행한다 | 다시 실행이 맨 먼저 일지의 토큰 이름을 revoke 하고, 일지에 토큰 값이 없다 | 단위(가짜 서버) | PR5 |
| IN104 | [Linux · 사용자 버스 없음] `systemctl --user` 에 버스가 없고 `Linger=no` 다 | `sudo -n -- loginctl enable-linger <user>` 뒤 같은 실행 안에서 등록을 다시 해 성공하고 종료 0 이다 | 단위(가짜 systemctl · 가짜 sudo) | PR4 |
| IN105 | [Local Network · 허용 뒤] darwin 로그에 `No route to host` 가 있다가 가짜 허용 뒤 다음 재시작에서 등록된다 | `launchctl kickstart -k` 가 한 번 이상 불리고 종료 0 이다 | 단위(가짜 로그 · 주입 시계) | PR3 |
| IN106 | [DB 가 올라감 · 되돌림 거절] IN76 에서 답이 `N` 이거나 TTY 가 없다 | `current` 가 새 판에 남고 DB 파일이 옮겨지지 않으며 «Going back» 줄 · `upgrade.json` 이 남고 종료 1 이다 | 단위 | PR5 |
| IN107 | [한 화면] 관리자 단계 둘과 도구 셋(방법 있음 둘 · 없음 하나) | 묻기 전 화면에 다섯이 모두 있고, 화면에 찍힌 argv 와 실제로 돈 argv 가 글자까지 같다 | 단위 | PR4 |
| IN108 | [암호 한 번 · 실기] Python 없는 Mac 한 대와 linger 꺼진 Ubuntu 한 대에서 관리자 도구가 있는 설치 | 사람이 암호를 친 것이 한 번뿐이다 (live) | 실기(macOS · Ubuntu) | PR4 |
| IN109 | [버전 프로브 켜기] 코디네이터 역할 첫 설치, 서비스 `PATH` 에 가짜 `flutter` · `java` 가 있고 `node` 는 없다 | 새 `server.toml` 에서 목록의 `flutter` · `java` 의 `[[probes]]` · `[[tools]]` 가 주석이 풀리고 `node` 는 주석 그대로이며 `##` 줄은 그대로이고, 서버가 그 설정으로 뜨고 `GET /worker/spec` 의 `probes` 에 둘이 있다 | 단위 · e2e(시험 서버) | PR5 |
| IN110 | [사람이 쓴 프로브는 그대로] 설치가 쓴 `server.toml` 에 `[[probes]]` 가 이미 하나 있고 다시 실행한다 | `server.toml` 바이트가 그대로다 | 단위 | PR5 |
| IN111 | [설치 뒤 바로 보고] 서브에서 도구 하나를 설치했다 | 워커 서비스 다시 띄우기가 한 번 불리고, 60 초 안에 코디네이터의 `/api/machines` 에서 그 프로브 값이 새 값이고 `coordinator_match` 가 true 다 | 단위(가짜 서비스 관리자 · 가짜 서버) | PR4 |

Excluded (rare): 설치 중 디스크가 가득 차는 동시에 코디네이터가 재시작 · ① · reports searched(`git log --grep=디스크가 가득` 2 hits: 66359f8e 키 쓰기 · f0f471b6 outbox. 둘 다 설치와 재시작이 겹친 경우가 아니다)

Excluded (rare): 같은 순간 두 컴퓨터가 서로를 메인으로 고르는 경우 · ① · M9 의 범위다. `git log --grep=코디네이터 둘` 1 hit(38bb4d38 m5w 실기. 코디네이터 둘이 knock 하나에 답한 경우이고 M5w Q7 이 덮는다. 이 경우가 아니다)

Excluded (rare): sudo 표가 설치 도중 시간 초과로 끝나는 동시에 keep-alive 가 실패 · ① · keep-alive 는 60 초마다 표를 새로 고친다. 실패하면 IN84 의 거절 길로 간다. `git log --grep=sudo` 로 찾은 것은 가드 시험뿐이다

Excluded (rare): 메인이 준 설치 명령이 도는 중에 메인이 `[[tools]]` 를 바꿈 · ② · 설치 프로그램은 화면에 보인 것을 실행한다(IN107). `git log --grep=tools` 에 이런 보고는 없다

Live lane (P5): 표시한 행이 없다. 설치 프로그램, 승격, 올리기는 `.claude/skills/_shared/edge-scope.md` «Live lane» 의 수단이 아니다. `(live)` 일곱 행(IN26 · IN37 · IN49 · IN53 · IN61 · IN67 · IN108)은 오너가 다른 컴퓨터에서 돌리는 P4 실기이고 P5 레인의 행이 아니다. IN37 은 단위 시험과 실기를 함께 한다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

`m8-` 로 시작하는 변이 이름은 지금 0 건이다.

| PR | 이름 | 바꾸는 것 | 빨개질 행 |
|---|---|---|---|
| PR1 | `m8-pick-asks-with-one` | 줄이 하나인데 답을 묻는다 | IN1 |
| PR1 | `m8-pick-takes-first-of-many` | 줄이 여럿인데 답 없이 첫 줄을 쓴다 | IN2 |
| PR1 | `m8-pick-hello-before-choice` | 답을 받기 전에 목록의 서버마다 hello 를 보낸다 | IN3 |
| PR1 | `m8-search-blocked-drawn-as-none` | `ServerSearch.error` 를 무시한다 | IN7 |
| PR1 | `m8-pick-knocks-every-found` | knock 대상을 찾은 모두로 한다 | IN3 · IN11 |
| PR1 | `m8-pick-row-not-cleaned` | `clean_text` 를 건너뛴다 | IN13 |
| PR2 | `m8-reference-from-any-machine` | `reference` 를 원격 머신에서 가져온다 | IN16 · IN17 |
| PR2 | `m8-unknown-reference-counts-same` | null 인 reference 를 「일치」 로 센다 | IN23 |
| PR2 | `m8-null-reference-not-listed` | null 인 reference 를 `versions_unknown` 에서 뺀다 | IN63 |
| PR2 | `m8-to-install-changes-exit` | `to_install` 이 비어 있지 않으면 종료 1 | IN25 |
| PR2 | `m8-tools-argv-allows-sudo` | `argv[0]` 거절 목록을 뺀다 | IN94 |
| PR2 | `m8-match-null-is-true` | `coordinator_match` 의 null 을 true 로 낸다 | IN95 |
| PR2 | `m8-web-uncompared-drawn-as-match` | 웹 태그가 null 을 「일치」 로 그린다 | IN96 |
| PR3 | `m8-install-exit-0-before-registered` | 「됐다」 를 서비스가 로드된 것으로 본다 | IN27 |
| PR3 | `m8-install-skips-digest` | digest 비교를 뺀다 | IN30 |
| PR3 | `m8-install-takes-any-asset-url` | 주소 앞부분 검사를 뺀다 | IN75 |
| PR3 | `m8-install-takes-a-code-flag` | `--code` 를 받는다 | IN29 |
| PR3 | `m8-install-over-another-service` | 컴퓨터 전체를 보는 거절을 뺀다 | IN31 · IN98 |
| PR3 | `m8-install-writes-before-refusal` | 사전 검사보다 먼저 표지와 설치 자리를 만든다 | IN31 |
| PR3 | `m8-install-adopts-unmarked-root` | 비어 있지 않고 표지가 없는 설치 자리를 그대로 쓴다 | IN70 |
| PR3 | `m8-adopt-coordinator` | 서버 서비스도 넘겨받게 한다 | IN98 |
| PR3 | `m8-adopt-loses-old-service-file` | 옛 서비스 파일을 옮기지 않고 지운다 | IN71 |
| PR3 | `m8-install-swaps-a-running-worker` | 워커 서비스 파일이 있는데 `current` 를 바꾼다 | IN45 |
| PR3 | `m8-blocked-search-gives-up-at-once` | 설치 프로그램이 다시 검색하지 않는다 | IN80 |
| PR3 | `m8-local-network-no-restart` | kickstart 반복을 뺀다 | IN105 |
| PR3 | `m8-remove-without-marker` | `--remove` 의 표지 검사를 뺀다 | IN100 |
| PR3 | `m8-guard-lets-the-installer-run` | 가드 규칙을 뺀다 | IN43 |
| PR3 | `m8-guard-blocks-reading` | `rcm-install.sh` 의 이름을 댄 명령이면 모두 규칙에 걸린다 | IN68 |
| PR4 | `m8-admin-asks-twice` | 관리자 단계마다 그 앞에서 `sudo -v` 를 부른다 | IN82 |
| PR4 | `m8-admin-password-through-stdin` | 설치 프로그램이 암호를 읽어 `sudo -S` 로 넘긴다 | IN83 |
| PR4 | `m8-admin-runs-a-shell` | 관리자 단계를 `sudo sh -c` 하나로 묶는다 | IN85 |
| PR4 | `m8-admin-decline-stops-all` | 거절하면 등록 전에 종료 1 로 끝낸다 | IN84 |
| PR4 | `m8-admin-no-sudo-k` | 끝나는 길에서 `sudo -k` 를 뺀다 | IN82 |
| PR4 | `m8-python-pkg-skips-digest` | `PY_PKG_SHA256` 비교를 뺀다 | IN86 |
| PR4 | `m8-python-takes-an-old-package` | 후보 버전 검사를 뺀다 | IN87 |
| PR4 | `m8-tools-run-without-consent` | 허락을 건너뛴다 | IN88 |
| PR4 | `m8-tools-invent-a-method` | `method` 가 null 일 때 텍스트 `install` 을 실행한다 | IN89 · IN39 |
| PR4 | `m8-tools-unchecked-version` | 잡은 버전을 검사하지 않는다 | IN91 |
| PR4 | `m8-tools-before-pairing` | setup 이 짝지은 설정을 쓰기 전에 명세를 읽는다 | IN93 |
| PR4 | `m8-install-unknown-says-nothing-to-install` | doctor 종료 3 을 「nothing to install」 로 낸다 | IN40 |
| PR4 | `m8-install-null-reference-says-nothing` | `to_install` 이 비었을 때 `versions_unknown` 을 무시한다 | IN62 |
| PR4 | `m8-tools-no-restart` | 도구 설치 뒤의 워커 다시 띄우기를 뺀다 | IN111 |
| PR5 | `m8-blocked-becomes-main` | 막힌 검색을 없음으로 다룬다 | IN81 |
| PR5 | `m8-rcmw-placed-without-sum` | SHA256SUMS 줄과 견주지 않는다 | IN48 |
| PR5 | `m8-install-coordinator-done-without-health` | 코디네이터의 「됐다」 를 서비스가 로드된 것으로 본다 | IN66 |
| PR5 | `m8-upgrade-stops-with-a-running-job` | 기다리는 반복을 뺀다 | IN53 |
| PR5 | `m8-upgrade-resumes-an-operator-pause` | 늘 resume 한다 | IN55 |
| PR5 | `m8-upgrade-pauses-without-admin` | `/api/whoami` 확인을 뺀다 | IN56 |
| PR5 | `m8-upgrade-token-from-new-build` | 토큰을 `versions/<to>` 로 만든다 | IN102 |
| PR5 | `m8-upgrade-token-left-active` | 폐기를 뺀다 | IN56 · IN103 |
| PR5 | `m8-upgrade-pauses-before-digest` | 새 wheel 을 검사하기 전에 pause 한다 | IN59 |
| PR5 | `m8-upgrade-no-rollback` | 되돌리기를 뺀다 | IN58 |
| PR5 | `m8-upgrade-rolls-back-unknown-header` | None 인 헤더를 그대로인 것으로 본다 | IN57 |
| PR5 | `m8-restore-without-confirm` | 답을 받지 않고 백업으로 되돌린다 | IN106 |
| PR5 | `m8-restore-deletes-failed-db` | 바뀐 DB 를 옮기지 않고 지운다 | IN76 |
| PR5 | `m8-upgrade-rerun-forgets-its-pause` | 일지의 `paused_by_installer` 를 무시한다 | IN64 |
| PR5 | `m8-upgrade-runs-the-old-module` | `versions/<ver>` 대신 `current` 를 exec 한다 | IN77 |
| PR5 | `m8-upgrade-allows-editable` | editable 검사를 뺀다 | IN60 |
| PR5 | `m8-probes-overwrite-admin-list` | 「`[[probes]]` 가 아직 없다」 는 검사를 뺀다 | IN110 |
| PR5 | `m8-probes-for-missing-tool` | 찾았든 못 찾았든 목록의 모든 항목을 켠다 | IN109 |

2판에서 뺀 변이는 둘이다. `m8-pick-takes-the-only-row` 는 그 변이가 이제 설계 자체여서 뺐고 `m8-pick-asks-with-one` 과 `m8-pick-takes-first-of-many` 가 대신한다. `m8-install-runs-the-hint` 는 `m8-tools-invent-a-method` 가 대신한다. 새 변이는 방법이 없을 때 텍스트를 실행한다.

### 7.3 `rcm/ci` 가 증명하지 못하는 것, 그리고 시험이 운영을 건드리지 않는 법

- `rcm/ci` 는 macOS 에서만 돈다. Linux 의 길(systemd, linger, apt)은 가짜를 쓴 단위 행과 실기 Linux 로 본다(IN26 · IN108).
- 빌드 머신에서는 실제 LAN 검색을 하지 않는다. 가짜 응답기와 `advertise = false` 인 시험 서버를 쓰고 포트는 8790~8899 다.
- 실제 서비스 등록은 절대 하지 않는다. 가짜 서비스 관리자와 임시 `HOME` 을 쓰고 서비스 스캔을 주입한다. `setup.scan_homes` 에는 덫을 둔다. 불리면 시험이 실패한다(F53).
- **실제 `sudo`, `installer`, `brew`, `apt-get` / `dnf` / `pacman` / `zypper`, `loginctl`, `launchctl kickstart` 는 절대 부르지 않는다.** sh 행은 가짜 `PATH` 의 맨 앞에 가짜를 둔다. py 행은 `AdminSession` 과 도구 실행기에 실행기를 주입한다. 설치 시험 모듈은 `/usr/bin/sudo` 를 찾아 쓰게 되는 시험을 실패시킨다.
- sh 행은 임시 `HOME` 과 가짜 `PATH`(`id`, `curl`, `mktemp`, `sudo`, `brew`, `apt-cache`) 아래에서 `sh` 로 스크립트를 돌리고 네트워크는 쓰지 않는다. IN83 에는 가짜 tty 를 쓴다.
- 올리기 e2e 는 `tests/m8_release_fixture.py` 를 쓴다. 헤드에서 지은 wheel 하나를 두 버전으로 쓰고 가짜 `curl` 을 쓰며 `rcm serve` 를 시험 포트에서 띄운다. DB 헤더로 갈리는 경우는 시험 DB 파일로 본다. 토큰 행은 시험 서버 자신의 `rcm token` 을 그 시험 설정으로 돌린다.
- 실기 행은 다른 Mac 과 Linux 기기에서 돌린다(오너).

## 8. 개인정보 점검

1.0.0 은 `main` 으로 가는 릴리스로 끝난다.

- dev 에서 main 으로 가는 PR 을 열기 전에 main PR 개인정보 점검을 한다.
- 예에는 `build-01`, `linux-01`, 「다른 프로젝트」 를 쓴다. 도구의 예는 `flutter` 와 `java` 만 쓴다.
- PR2 의 기계 절 태그를 문서 스크린샷으로 더한다면 `tools/screenshots` 에서 시험용 이름으로 만든다.
- 설치 프로그램의 출력과 로그에는 토큰, `pair_secret`, `knock_secret`, 코드, 암호가 나오지 않는다(IN28 · IN56 · IN83). 올리기가 만든 토큰도 나오지 않는다.

## 9. 위험

| 위험 | 막는 것 |
|---|---|
| `curl … \| sh` 가 서명 없는 스크립트를 실행한다 | 릴리스 태그에 고정한다. 마지막 줄이 `main` 이다(IN74). https 로만 받고 자산 이름과 주소 앞부분이 정확해야 한다(IN75). `mktemp -d` 폴더를 쓴다. digest 로 검사한다. 문서에 적는다(오너 2026-12-01: 서명하지 않는다) |
| 태그와 자산은 바뀔 수 있다(`--clobber`). digest 는 같은 계정에서 온다 | 문서에 적는다. 신뢰의 뿌리는 GitHub 계정이다(578 확정: 「설치할 때만, 해시 검사」) |
| python.org 의 pkg 가 바뀌어 있다 | 릴리스 때 태그에 고정된 스크립트에 찍은 `PY_PKG_SHA256` 과 견준다(IN86) |
| 관리자 암호가 드러난다 | 암호는 sudo 가 읽고 설치 프로그램은 보지 못한다. `-S`, askpass, argv, 로그 어디에도 두지 않는다(IN83) |
| 설치 프로그램이 도는 동안 sudo 표가 다른 일에 쓰인다 | 관리자 단계는 `admin_plan` 과 허락받은 argv 에서만 나온다(IN85). 끝나는 모든 길에서 `sudo -k` 를 부른다(IN82). 표는 터미널마다 따로다(F82, IN108 에서 잰다) |
| 코디네이터의 설치 명령이 모든 서브에서 관리자로 돈다(코디네이터의 설정이 뚫린 경우) | 허락 한 번을 받기 전에 전부 보인다(IN107). argv 로만 돌리고 셸은 쓰지 않는다. `argv[0]` 이 `sudo` 나 셸이면 설정을 읽을 때 거절한다(IN94). `{version}` 을 검사한다(IN91). 짝지었고 hello 로 확인한 코디네이터의 것만 받는다(IN93). 코디네이터는 이미 서브에서 프리셋의 argv 를 돌릴 수 있다(`m10-workplan.md` F4). 새로 생기는 것은 관리자 권한이고 그것은 사람이 그때마다 준다 |
| 가짜 응답기 하나만 답한다 | knock 비밀만 간다. 코드는 진짜 코디네이터의 화면에서 친다. 증명 없이는 아무것도 쓰지 않는다(IN11 · IN12) |
| 한 망에 코디네이터가 둘 생긴다 | 막힘은 없음이 아니다(IN81). M9 자신의 검사 |
| 옛 설치를 넘겨받다가 망가뜨린다 | 워커 · 클라이언트이고, editable 이 아니고, 표준 라벨이고, 서비스가 하나일 때만 넘겨받는다. 옛 파일은 `adopted-services/` 에 두고 옛 venv 는 그대로 둔다(IN71 · IN98) |
| 운영 빌드 머신에서 설치 프로그램을 실행한다 | 가드(IN43), editable 거절(IN60), 서버 서비스 거절(IN31 · IN98) |
| 설치 시험이 운영이나 실제 시스템을 건드린다 | §7.3 의 가짜와 덫 |
| 올리기가 도는 잡을 죽인다 | 큐를 멈추고 기다린다(IN53 · IN54). 마지막 확인 바로 뒤에 정지한다. 위험을 먼저 말한다(F61) |
| 만든 admin 토큰이 새거나 남는다 | 메모리에만 둔다. 일지에는 이름만 있다. 끝에 폐기하고 다시 실행할 때는 맨 먼저 폐기한다(IN56 · IN103) |
| 토큰을 만들다가 새 빌드가 DB 를 마이그레이션한다 | 옛 빌드로 만든다(IN102) |
| 백업으로 되돌리면 새 빌드가 쓴 것이 버려진다 | 확인을 한 번 받는다(H7). 바뀐 DB 는 옆으로 옮기고 지우지 않는다(IN76 · IN106) |
| 올리기 실행이 죽는다 | 일지(IN64 · IN65) |
| 설치 프로그램 둘이 동시에 돈다 | 잠금(IN78) |
| sshd 가 비밀번호 로그인을 연 채 켜진다(M10 의 단계) | M10 의 설계. §4.13 의 메모 |
| M5y · M7 · M9 · M10 · M12 와 함께 고치는 파일 | 늦게 머지하는 쪽이 맞춘다. 양쪽의 시험이 초록으로 남는다(IN14, §6 의 19). `search_servers` 의 서명은 하나로 둔다 |
| 공식 Python 3.11.4 이상이 없는 Linux 배포판 | 배포판과 버전을 대고 말한다(IN87). §1.0 의 「실패했을 때만」 목록에 있다 |
| macOS 가 재시작되면 서비스가 로그인을 기다린다 | 요약에서 말한다(H8) |
| GitHub API 요청 한도 | `—`. 응답의 상태와 함께 종료 1 이고 다시 실행하면 이어진다 |
| 레인이 0 인 코디네이터는 버전을 주지 못한다 | 어디서나 「견주지 못함」 이다(IN62 · IN95) |

## 10. 요청서에 돌려줄 것

이 요청은 오너 자신의 말이다. rcm 밖의 요청자 문서에 돌려줄 것은 없다.

M11 에는 돌려줄 답이 있다. M11 은 다른 묶음의 계획이고 2026-12-03 에 메인 세션을 거쳐 물었다. 질문은 「M8 의 설치가 메인을 설치할 때(그리고 서브에 도구를 메인 버전으로 맞춰 설치할 때) 찾아낸 도구마다 버전 프로브를 `server.toml` 에 스스로 써 줄 수 있는지」 다. 답은 「된다, PR5 에서 한다」 다(565 (2), §4.7, IN109 · IN110). 코디네이터 설치는 그 컴퓨터에서 찾았거나 프리셋이 부르는 도구의 `[[probes]]` 와 `[[tools]]` 를 템플릿 목록에서 켠다. 파일에 프로브가 없을 때만 그렇게 한다. 서브는 아무것도 쓰지 않는다. 프로브는 코디네이터의 설정이기 때문이다. 서브가 도구를 설치한 뒤에는 PR4 가 그 워커를 한 번 다시 시작해 새 값이 코디네이터에 바로 가게 한다(IN111).

M11 이 자기 계획에 옮겨 적을 것은 셋이다.

- 재사용은 M8 PR5 로 설치했거나 다시 실행한 코디네이터에서만 켜진다. 손으로 쓴 `server.toml` 에 프로브가 없으면 여전히 모든 컴퓨터의 지문이 하나다.
- 한계가 있다. 레인이 0 이고 도구도 프리셋도 없는 코디네이터에는 프로브가 켜지지 않는다.
- 프로브 집합이 생기면 모든 지문이 한 번 바뀐다. 새 코디네이터에서는 재사용 기록이 생기기 전의 일이다.

M8 PR5 가 머지되기 전에 M11 이 이것을 필요로 하면 M11 은 「프로브 없음」 에 자기 규칙(재사용 안 함)을 그대로 둔다. 그 규칙은 이미 닫힌 쪽(fail-closed)이다.

## 11. 결정 표

「오너 확인」 칸의 「확정 2026-12-03」 은 오너가 정한 결정이다. 괄호 안에는 오너의 말을 글자 그대로 적었다. 결정 페이지에서 고른 것, 메모, 「진행해」 가 그 말이다. 「진행해 — 표 …」 는 오너가 「진행해」 로 승인한 값의 표에서 그 칸을 옮긴 것이다. 「추천」은 이 계획이 권하는 값이며 오너가 정한 것이 아니다. ⛔ 로 남은 결정은 없다. 「요청과 다름」 칸의 「뒤집음」은 앞선 결정을 뒤집는다는 표시다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 550 | 설치의 층 | 태그에 고정한 `examples/install/rcm-install.sh` + `python -m remote_ci_monitor.install`(받은 wheel 위에서 먼저 도는 `bootstrap` 포함). `rcm setup` 은 등록하지 않고 설치 층이 등록한다(M5y 475 와 같은 모양). 결정 241 을 한 줄 설치 길에서 뒤집음. 버린 안: setup 이 등록, 새 `rcm install` 명령 | 추천 | 뒤집음: 241(설치 길에서만) |
| 551 | 받는 것 · 받는 길 | 스크립트 자기 태그의 wheel 을 curl 로 `mktemp -d` 폴더에 받고 GitHub API `digest` 로 검사. https 만, 자산 이름과 주소 앞부분이 정확해야 한다. 받는 길은 터미널 한 줄 하나. 버린 안: 코디네이터의 `/client/` wheel, `pip install git+…`, `SHA256SUMS`, urllib, **더블클릭 `.command` · `.pkg` · `.sh`(서명 없는 파일은 macOS 가 「그래도 열기」 두 단계를 더 시킨다 — 받은 파일의 격리 표지 `docs/configuration.md:1701-1702`; Linux 파일 관리자는 `.sh` 를 실행하지 않는다)** | 추천 | — |
| 552 | Python | 3.11.4 이상 + scrypt + venv + ensurepip 이 없으면 **설치가 깐다**: macOS 는 사용자 소유 brew 가 있으면 `brew install python@3.12`(암호 없음), 없으면 python.org pkg(판 · sha256 은 릴리스가 스크립트에 찍음)를 관리자 권한으로; Linux 는 배포판 패키지(후보 판을 먼저 보고) 관리자 권한으로. 공식 패키지에 3.11.4 이상이 없으면 그 배포판과 판을 말하고 멈춘다. 버린 안: 독립 Python(오너가 Q1 에서 (c) 대신 (b) 를 골랐다) | 확정 2026-12-03 (오너: M8-1 「(b) 설치가 관리자 암호를 한 번 물어 Linux 의 자동 시작과 Python 설치까지 스스로 한다」 · 메모 「보통 프로그램들은 설치할때 관리자 암호 물어보고 설치하는게 평범하던데? 」) | 공식 패키지가 없는 Linux 는 사람이 한다 |
| 553 | 설치 자리 | `~/.local/share/rcm-install/` 에 표지(맨 먼저, 쓴 파일 목록 `files` 포함) · `versions/<판>/venv` + `.rcm-install-ok` · `current`(Python 흐름만) · 잠금 · `adopted-services/` · 끝나면 지금 판과 그 앞 판만. `~/.local/bin/rcm` 은 없거나 이 자리를 가리킬 때만. PATH 줄은 찍지 않는다. 표지 없는 비지 않은 폴더는 종료 2 | 추천 | — |
| 554 | root | 설치 전체를 root 로 돌리면 파일을 만들기 전 종료 2. 관리자 권한은 단계마다만(579) | 추천 | — |
| 555 | 다른 rcm 서비스 | 받은 wheel 을 검사한 뒤 그 밖에 쓰기 전에 본다. 표지가 없고 표준 라벨의 워커 · 클라이언트 서비스 하나(editable 아님)면 **넘겨받는다**: 옛 서비스를 내리고 파일을 `adopted-services/` 로 옮기고 같은 라벨 · 같은 설정으로 새 서비스를 등록한다(짝짓기 다시 안 함). 서버 서비스 · 다른 라벨 · 둘 이상 · 모르는 모양은 찾은 것을 말하고 종료 1, editable 은 종료 2. 2판의 「지우는 줄과 함께 거절」 을 뒤집음 | 추천 | — |
| 556 | 코디네이터 찾기 | 설치기와 TTY 의 `rcm setup` 이 먼저 찾는다. 한 대면 묻지 않고 그 서버, 여러 대면 번호 목록에서 사람이 고른다(답하기 전에는 어느 서버로도 보내지 않는다), 없으면 역할이 없을 때 이 컴퓨터가 메인(569), 막히면 OS 창을 기다리며 2초마다 120초 다시 찾고 메인이 되지 않는다. 한 `(이름, 포트)` 의 주소는 한 줄에. 역할은 서브가 worker 로 청하고 메인의 근처 기기 창이 고른다. 비TTY setup 은 그대로. 2판 「한 대여도 답을 받는다」 를 뒤집음 | 확정 2026-12-03 (오너가 승인한 원칙 3: 「서브에서는 명령을 치지 않는다. 설치하면 메인을 찾아 붙는다」 — 오너: 「진행해」). 여러 대일 때의 목록 · 막힘 처리는 이 판의 추천 | 뒤집음: M5w 「대화형 질문 문장은 바꾸지 않는다」. 다시 읽음: M5t 「첫 실행 안전」(코드가 확인이다) |
| 557 | 찾기 결과 셋 | 찾음 · 없음 · 막힘(errno). `mdns.search_servers` 새 함수(M9 PR1 과 같은 서명), `discover` 그대로 | 추천 | — |
| 558 | 고른 뒤 믿음 | knock: 새 컴퓨터가 코드를 띄우고(옆에 찾은 메인의 이름 · 주소) 메인의 웹 「근처 기기」 탭에서 친다. `--pair` 는 뒷길 | 확정 2026-12-03 (오너: M8-2 「(a) 새 컴퓨터가 코드를 띄우고 메인의 웹 「근처 기기」 탭에서 친다」 · 「2. 좋아 그건 당연히 해야할거같긴해 보안때문에」) | — |
| 559 | 서비스 등록 · 자동 시작 | 설치가 `launchctl bootstrap gui/<uid>` · `systemctl --user enable --now` 를 셸 없이 부른다. Linux 는 linger 를 관리자 권한으로 켜 부팅 뒤 로그인 없이 돈다(버스가 없으면 켠 뒤 같은 실행에서 다시 등록). macOS 는 LaunchAgent 라 로그인 뒤 돈다. Windows 는 M5y PR9 | 확정 2026-12-03 (오너: M8-1 (b) — 위 552 와 같은 말) | macOS 는 재부팅 뒤 로그인이 있어야 돈다(H8) |
| 560 | 「됐다」 | 역할마다 본 것이 있을 때만 0: 워커는 60 초 안에 등록됨(Local Network 로 막히면 허용을 기다리며 서비스를 다시 띄워 5 분까지), 코디네이터 계열은 60 초 안에 자기 `/api/health` 가 이 판으로 답함, 클라이언트는 setup 의 주소 확인 통과 | 추천 | — |
| 561 | 종료 코드 | 0 됐다 · 1 덜 됐고 다시 실행하면 이어짐 · 2 이 컴퓨터나 이 창에서 안 됨 · 130 Ctrl-C. 도구 · 관리자 단계 거절은 종료 코드에 안 듦(Python 거절만 1) | 추천 | — |
| 562 | 실패 진단 줄 | Local Network(허용 창 · 다시 띄움 · 끝내 막힘) · 로그인 세션 없음 · 사용자 systemd 없음(linger 거절) · `pair_state` 이유 · 60 초 시간 초과 둘 · 관리자 단계 거절을 서로 다른 한 줄로 | 추천 | — |
| 563 | 도구: 목록 · 설치 | 설치 끝에 한 화면: 없음 · 불일치(두 값) · 메인이 준 명령(관리자 표시) · 방법 없음. 한 번 허락받고(관리자 암호가 필요하면 그 입력이 허락, 아니면 `[Y/n]`) 셸 없이 돌리고 다시 재 「일치 / 불일치」 를 말한다. 명령은 메인의 `[[tools]]` `install_argv`(OS 별) · `install_admin` · `version_capture`(메인의 값에서 판을 잡아 `{version}` 에) 에서만, 짝지은 메인의 `/worker/spec` 으로만. 방법이 없으면 무엇이 불일치인지와 이유를 말한다. 「nothing to install」 은 빠진 것도 다른 것도 없고 모든 판을 견줬을 때만. 텍스트 `install` 은 여전히 실행하지 않는다 | 확정 2026-12-03 (오너: 「진행해」 — 표 「「일치 / 불일치」로 보이고, 설치가 허락을 한 번 받아 메인의 버전에 맞춰 설치한다(설치 방법은 메인의 `[[tools]]` 가 준다. 방법이 없으면 무엇이 불일치인지와 이유를 말한다)」 · M8-3 메모 「버전이 다르면 메인워커버전 따라가도록 해 서브워커 설치할때 말이야 그래야지 버전이 맞지 다만, 그 설치들은 관리자에게 허락받아야겠지 동일하게 」) | 뒤집음: 246 · M5n §13 · M5t `:120` · `:555` · `:666` 「보여 주기만」, `config.py:180-183`. 설치 뒤에 생긴 불일치는 줄을 다시 실행해야 고친다 |
| 564 | 메인과 판 맞추기 | `/worker/spec` `probes[].reference` = 코디네이터 `@local` 의 정규화 값(없으면 null). 글자가 같으면 「일치」, 다르면 「불일치」(두 값), 값이 없으면 「견주지 못함」. doctor · `/api/machines` `coordinator_match` · 웹 기계 절이 같은 함수로. 워커 토큰이 코디네이터의 프로브 값을 읽게 된다(`/api/machines` 는 계속 거절). 레인 0 메인은 늘 「견주지 못함」. 버린 안: 판 문법, 다르면 실패 | 확정 2026-12-03 (오너: M8-3 「(a) 글자가 같으면 맞음, 다르면 표시, 설치는 성공」 · 메모 「근데 맞음 다름 이 아니라 일치 불일치 이렇게 띄우는게 맞지」) | 뒤집음(일부): M5n §13 · M5t §4.5 「버전 비교 없음」. 좁힘: 레인 0 메인 |
| 565 | 코디네이터 설치가 더 하는 일: Rust 바이너리 · 버전 프로브 | (1) 자기 태그의 `rcmw-aarch64-apple-darwin` · `SHA256SUMS` 를 검사해 `worker_binaries_dir/<판>/` 에 둔다. 키는 setup 이 새 `server.toml` 에, 설치가 쓴 옛 `server.toml` 에는 같은 `set_value` 로. 남의 파일은 닿지 않는다(555). 사용자 소유 0755, 임시 이름 뒤 이름 바꾸기, 심링크 · 남의 폴더 아래면 두지 않음. (2) `server.toml` 에 `[[probes]]` 가 하나도 없으면 템플릿 목록에서 이 컴퓨터에서 찾은 도구(또는 프리셋 `requires` 가 부르는 도구)의 `[[probes]]` · `[[tools]]` 를 주석에서 꺼낸다. 프로브가 하나라도 있으면 건드리지 않는다. 목록에 없는 프로브는 만들지 않는다. M11 의 요청(프로브가 없으면 모든 기계의 지문이 같아 재사용이 꺼진다) | 추천 | 레인 0 이고 도구 · 프리셋이 없는 메인에는 프로브가 켜지지 않는다 |
| 566 | 메인 올리기 | 새 판 줄을 메인에서 다시 실행: 받기 · 검사 → 옛 빌드로 임시 admin 토큰을 만들어 `/api/whoami` 확인 → 예약 잡 · 업로드 위험을 말함 → 일지 → pause → 도는 잡 0 → 멈춤 → 헤더 → `current` → 시작 → 판 확인 → 자기 pause 만 resume → 토큰 revoke. 못 뜨면: 헤더가 그대로면 스스로 되돌림, 모르면 «Going back», 올랐고 서버 백업이 있으면 한 번 묻고(y) 바뀐 DB 를 옆으로 옮긴 뒤 백업으로 되돌림. 죽은 뒤 다시 실행하면 토큰부터 치우고 이어간다. 웹 버튼은 두지 않는다(실행 중 GitHub 금지 382 · 578 「설치할 때만」, 서비스가 멈추면 띄운 프로세스도 멈춘다) | 확정 2026-12-03 (오너: M8-4 「(a) 메인에서 새 판 설치 줄을 다시 실행하면 멈춤 → 도는 잡 0 → 교체 → 확인 → 재개를 스스로」). 토큰 만들기 · 백업 되돌리기 확인은 이 판의 추천 | 올리기의 시작은 사람이 한다(H6) |
| 567 | editable · 다른 설치의 메인 | 올리기 거절 종료 2, operating.md 「Upgrade」 를 가리킴 | 추천 | — |
| 568 | 워커에서 새 판 줄 | 설치가 만든 워커 서비스가 있으면 `current` · 서비스를 안 바꾸고 「스스로 따라간다」 한 줄, 도구 화면은 다시 | 추천 | — |
| 569 | M9 자리 | 설치기가 역할 없이 돌고 찾기가 성공해 0 대면 M9 의 판정으로 이 컴퓨터가 코디네이터-워커가 된다(묻지 않음). 막힘은 0 대가 아니다 | 확정 2026-12-03 (오너: M9-1 「(b) 묻지 않고 메인이 된다」). 막힘 규칙은 이 판의 추천 | — |
| 570 | M10 자리 | 관리자 단계의 자리 `EXTRA_ADMIN_STEPS`(M8 에서는 비어 있음)를 한 번의 승격 안에서 부른다. M10 이 sshd 켜기를 넣는다. M8 은 `~/.ssh` 를 건드리지 않는다 | 확정 2026-12-03 (오너: 「진행해」 — 표 M10 「서브에 sshd 가 꺼져 있으면 설치가(관리자 암호를 받은 김에) 켠다」) | — |
| 571 | 지우기 | `--remove`(뒷길): 서비스 내리기 · 파일 · 설치 자리 · `~/.local/bin/rcm` 을 치우고 설정 · 데이터는 둔다. M10 의 끊기가 부르는 `install.remove_service`. 버튼은 서브에서 연 화면(M10 · M12) | 확정 2026-12-03 (오너: 「진행해」 — 표 M10 「끊으면 설정과 서비스 등록까지 rcm 이 치운다. 서브에서 연 화면의 버튼이 본선」) | — |
| 572 | 가드 | 운영 설치가 있는 머신에서 설치 스크립트를 **실행하는** 명령과 `python -m remote_ci_monitor.install`(`--remove` 포함)을 거절. 읽기는 통과 | 추천 | — |
| 573 | WSL | sh 설치는 WSL 이면 `install-rcm-worker.ps1` 를 가리키고 `--server` 가 있을 때만 이어간다 | 추천 | — |
| 574 | Windows 네이티브 | M8 은 ps1 을 고치지 않는다. 찾기 규칙은 setup 에 있어 M5y PR9 가 받는다. 승격은 M5y 의 UAC | 추천 | 요구 1 의 Windows 는 M5y PR9 가 한다 |
| 575 | 판 찍기 · README | 릴리스 커밋이 스크립트의 판과 `PY_PKG_VERSION` · `PY_PKG_SHA256` 을 `__version__` 과 함께 올리고 README 에 한 줄. `tests/test_docs_m8_install_version.py` 가 스크립트의 판 = `__version__`, README 의 태그도 같음, `PY_PKG_SHA256` 이 64 자 hex 임을 본다 | 추천 | — |
| 576 | 얼리는 계약 | DB · `/api/status` · 워커 프로토콜 그대로. `/worker/spec` 키 넷(`reference` · `install_argv` · `install_admin` · `version_capture`), `/api/machines` 키 하나(`coordinator_match`), doctor JSON 키 셋, `[[tools]]` 설정 키 셋, 웹 태그, 설치의 sh 플래그 하나 · py 플래그 일곱 · 종료 코드 | 추천 | — |
| 577 | 레인 | PR1~PR5 모두 full(다섯 모두 보안 · wire · 웹 · 재시작 조건에 걸린다) | 확정 2026-12-03 (오너: 「진행해」 — 표 「꼼꼼한 길(조건에 안 걸리는 둘만 짧은 길)」) | — |
| 578 | 설치할 때 GitHub 에서 받기 | 설치 프로그램만, 설치할 때만, 자기 태그의 wheel · `SHA256SUMS` · `rcmw` 를 GitHub 릴리스에서 받고 해시로 검사한다. 실행 중에는 받지 않는다(382 그대로) | 확정 2026-12-03 (오너: 「진행해」 — 표 「받는다(설치할 때만, 해시 검사)」) | — |
| 579 | 한 번의 승격 | macOS · Linux 는 `sudo` 만: 관리자 단계를 처음 만날 때 무엇을 왜 하는지 말하고 `sudo -v` 한 번(암호는 sudo 가 터미널에서 읽는다), 단계마다 `sudo -n --` 와 정해진 argv, 도는 동안 60 초마다 `sudo -n -v`, 모든 끝에서 `sudo -k`. 관리자 단계는 Python 설치 · linger · `EXTRA_ADMIN_STEPS` · 허락받은 관리자 도구뿐. 설치가 암호를 읽거나 넘기지 않는다(`-S` · askpass 없음). 거절하면 그 단계만 「사람 손」 으로 남기고 나머지를 끝낸다. Windows 는 M5y UAC. 버린 안: 오래 사는 root 도우미, `osascript` 암호 창, 처음부터 묻기, LaunchDaemon | 추천 (원칙은 552 · 559 의 오너 답, 오너 「1. 설치할때 누르는거니까 어쩔수없는거 당연히 알아」) | — |

### 11.1 오너에게 물을 것

남은 질문은 없다. 2판의 Q1~Q6 은 아래와 같이 닫혔다. 「닫은 말」 칸은 오너의 말을 글자 그대로 옮긴 것이다.

| 2판의 Q | 닫은 말 | 행 |
|---|---|---|
| Q1 설치 중 사람 손 | M8-1 「(b) 설치가 관리자 암호를 한 번 물어 Linux 의 자동 시작과 Python 설치까지 스스로 한다」 | 552 · 559 · 579 |
| Q2 믿음 | M8-2 「(a) 새 컴퓨터가 코드를 띄우고 메인의 웹 「근처 기기」 탭에서 친다」 | 558 |
| Q3 판 규칙 | M8-3 「(a) 글자가 같으면 맞음, 다르면 표시, 설치는 성공」 과 메모 | 563 · 564 |
| Q4 메인 올리기 | M8-4 「(a) 메인에서 새 판 설치 줄을 다시 실행하면 멈춤 → 도는 잡 0 → 교체 → 확인 → 재개를 스스로」 | 566 |
| Q5 레인 | 「진행해」 — 「꼼꼼한 길(조건에 안 걸리는 둘만 짧은 길)」 | 577 |
| Q6 설치할 때 GitHub | 「진행해」 — 「받는다(설치할 때만, 해시 검사)」 | 578 |

이 판에서 새로 생긴 갈래는 원칙에 따라 정했고 「추천」 으로 적었다. 오너에게 묻지 않았다. 되돌릴 수 없는 것도, 승인된 표의 값과 부딪치는 것도 없기 때문이다. 그 갈래는 아래와 같다.

- 한 대를 찾았을 때 저절로 고르는 세부
- 검색이 막혔을 때의 처리
- pipx 로 깐 옛 설치 넘겨받기
- 올리기가 스스로 만드는 토큰
- 백업으로 되돌리기 전의 확인
- `--remove`
- 더블클릭으로 받는 길을 버린 것
- 올리기 버튼을 두지 않는 것
- `[[tools]]` 새 키의 모양

### 11.2 scenario-author 의 질문과 답

scenario-author 의 질문이다. 질문마다 답과 그 까닭을 적는다. 질문 번호는 AQ-1 ~ AQ-17 로 적어 2판의 Q 와 겹치지 않게 한다. AQ-2 · AQ-10 · AQ-11 · AQ-13 · AQ-15 · AQ-17 은 2판과 같고 나머지는 3판의 답이다.

| scenario-author 의 질문 | 답 | 까닭(출처) |
|---|---|---|
| AQ-1 무엇을 받아 실행 | 태그에 고정한 sh 한 줄 + wheel digest. 확정(578) | 오너가 승인한 값 |
| AQ-2 종료 코드 | 0 · 1 · 2 · 130, 도구 목록은 안 듦; 메인을 못 찾은 비대화 = 2 | M5y §4.12(`docs/m5y-workplan.md:731-733`), 561 |
| AQ-3 믿음 | 확정 558 | M8-2 (a) |
| AQ-4 판 맞춤 | 확정 563 · 564 | M8-3 (a) 와 메모 |
| AQ-5 메인 올리기 | 확정 566 | M8-4 (a) |
| AQ-6 Rust 바이너리 | 설치 때만 GitHub(578 확정) | — |
| AQ-7 부팅 시작 | Linux 는 linger 를 설치가 켠다. macOS 는 로그인 뒤(H8) | M8-1 (b), F74 |
| AQ-8 손 단계 목록 | §1.0 의 H1~H8 | 오너가 승인한 원칙 4 |
| AQ-9 메인 역할 동의 | 묻지 않는다(M9-1 (b)). 막힘은 메인이 되지 않는다 | 569 |
| AQ-10 한 대가 두 번 | `(이름, 포트)` 로 한 줄, 주소는 `search_servers` 가 그 줄에 합친다(`discover` 는 합치지 않는다) | `mdns.py:579-581` |
| AQ-11 WSL | WSL 은 #350 의 ps1 이 정본, sh 설치는 그쪽을 가리킨다; systemd · 로그오프 약속은 #350 문서 | CHANGELOG origin/dev `[Unreleased]`(#350), 573 |
| AQ-12 이미 있는 rcm | 워커 · 클라이언트는 넘겨받는다. 서버 · editable 은 거절한다 | 555 |
| AQ-13 발급 뒤 끊김 | 관리자 손(지금 문장) | `setup.py:1699-1704`. 스스로 `--replace` 하면 토큰 없는 쪽이 이름을 덮는다 |
| AQ-14 SSH | M10. sshd 는 M8 의 승격 자리에서 켠다(570) | 오너가 승인한 값 |
| AQ-15 Windows 방화벽 | M5y 의 범위(EXTERNAL, 재지 않음). 막히면 주소 입력 길이 같다 | 556 |
| AQ-16 지우기 | `--remove` · `remove_service` | 571 |
| AQ-17 241 뒤집는 자리 | 설치 층 | 550, M5y 475 |

## 12. 격리 반박에서 바뀐 것

12.1 은 1판에서 scenario-author 의 표를 §7 로 옮기며 바뀐 것이고 12.2 는 격리 반박 1라운드에서 바뀐 것이다. 1라운드는 검증자 둘이 했고 서로의 표를 보지 않았다. 12.3 은 3판이 오너의 원칙을 따르며 바꾼 것이다. 12.1 과 12.2 는 2판 그대로이고 거기 적힌 절 번호, IN 번호, PR 번호, Q 번호는 그 판의 것이다.

### 12.1 scenario-author 의 표를 §7 로 옮기며 바뀐 것(1판)

「scenario-author 의 행」 칸의 번호는 그 표의 옛 번호이고 「새 IN」 은 §7.1 의 번호다.

| # | scenario-author 의 행 | 바뀐 것 | 까닭 |
|---|---|---|---|
| 12-1 | IN16(시계 차이) | 뺌 | 챌린지를 서버의 시계로 만들고 검사한다(`pairing.py:468-469`, `:1117-1120`). 컴퓨터의 시계 차이로는 만료되지 않는다(F19) |
| 12-2 | IN13 (a) 공개되지 않은 target 에서 Python 으로 내려감 | 실제 동작(종료 2)을 적어 새 IN50 으로 다시 씀 | `worker_launch.py:245-257`, `docs/configuration.md:1705-1710`. 설치 프로그램은 Rust 를 켜지 않는다(378) |
| 12-3 | IN13 (b) 코디네이터에서 rcmw 의 sha 가 다름 | 새 IN48(설치 프로그램이 두지 않는다) | M8 에서는 코디네이터가 `rcmw` 를 설치 프로그램에게서 받는다(565) |
| 12-4 | IN17 코디네이터가 보일 때의 확인 | M9 로 옮김. 새 IN51 은 지금 있는 `--bind` 규칙만 남긴다 | 역할 규칙은 M9 의 것이다(묶음 표) |
| 12-5 | IN24 Windows 전체 설치 | 새 IN15 로 좁힘(`win32` 에서의 고르기 목록). ps1 실기는 M5y NW117 에 남는다 | Windows 스크립트는 M5y PR9 의 것이다(574) |
| 12-6 | IN1/IN2/IN3/IN7/IN8(올리기) | 새 IN53~IN60 으로 나눠 한 행에 결과 하나를 둠. 올리기는 설치 프로그램 자신의 배치에 묶음 | 566 · 567 |
| 12-7 | IN5 | 새 IN28(비밀) · IN29(코드 플래그 없음)로 나눔. 파일 모드 부분은 뺌 | 파일 모드는 setup 의 기존 규칙이고(`setup.py` `write_synced` 0600) 새것이 아니다 |
| 12-8 | IN10 · IN11 · IN14 · IN15 | 새 IN35 · IN33 / IN34 · IN36 · IN37 | 한 행에 결과 하나 |
| 12-9 | IN19~IN22 | 새 IN5 · IN6 · IN7 · IN8 · IN9. IN22 의 `--server` 로 이어 가기는 IN8 에 넣음 | — |
| 12-10 | IN21 | 새 IN1 · IN2 · IN3 · IN4 | 한 행에 결과 하나 |
| 12-11 | IN26~IN29 | 새 IN19~IN25(doctor) + IN39~IN41(설치 프로그램이 찍는 것) | 563 · 564 |
| 12-12 | IN28 「맞다」 규칙이 정해지지 않음 | ⛔ Q3 에 정해지지 않은 채로 둠. 행은 기본값 (a) 를 단언한다 | — |
| 12-13 | IN30 웹 `#/nearby` CDP | M8 의 행에서 뺌 | M8 은 웹 파일을 바꾸지 않는다. `#/nearby` 시험은 M5w / M5z 에 남는다 |
| 12-14 | (새로) | IN11 · IN12 · IN13 · IN16 · IN17 · IN18 · IN43 · IN45 · IN46 · IN52 · IN55 · IN56 · IN59 를 더함 | scenario-author 가 볼 수 없던 설계의 행이다(고른 곳으로 좁히기, 전송 형식의 키, 가드, 워커 다시 실행, admin 토큰) |

scenario-author 는 표에 없는 비회귀 소비자 넷을 따로 적었다. doctor 종료 코드, `rcm run` 의 follow 줄, `/worker/spec` 을 읽는 옛 워커, 웹 `#/nearby` 다. doctor 종료 코드는 IN25 가, `/worker/spec` 을 읽는 옛 워커는 IN18 이 본다. 나머지 둘은 M8 이 건드리지 않고 기존 시험이 잠근다.

### 12.2 격리 반박 1라운드에서 바뀐 것(2판)

검토한 커밋은 `491666a7…` 이다. 검증자 a 의 지적은 r1a 로, 검증자 b 의 지적은 r1b 로 적는다. 두 표의 모든 행을 한 줄씩 옮겼다. 「1판」 칸은 1판이 말한 것이고 「2판」 칸은 이 판이 말하는 것이다.

| # | 지적 | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|---|
| r1a-1 | IN 인용 여덟 곳이 틀린 행을 가리킨다 | MED | F16 IN27·IN28, F25 IN22, F30 IN23, F31 IN17, F32 IN17, §4.1 IN28, §4.2 11 단계 IN25·IN37, §4.4 종료 코드 IN23 | F16 IN28·IN29·IN73, F25 IN17, F30 IN25, F31 IN18, F32 IN18, §4.1 IN29, §4.2 13 단계 IN27·IN37·IN66, §4.4 종료 코드 IN25 | 고침 |
| r1a-2 | 컴퓨터 전체를 보는 거절이 받기, venv, `current` 바꾸기 뒤에 돈다. 555 의 「받기 전에」 와 어긋난다 | MED | 거절은 6 단계이고 sh 의 4 단계(venv)와 5 단계(`current`) 뒤다 | sh 는 `mktemp -d` 폴더에 받기만 한다. 그 wheel 위에서 도는 Python 이 그 폴더 밖에 무엇을 쓰기 전에 거절한다. venv 는 그 뒤에 만든다. `current` 는 Python 만 바꾼다. 555 의 문장을 고쳤다. IN31 은 설치 자리가 생기지 않는 것도 단언한다 | 고침 |
| r1a-3 | sh 가 `current` 를 exec 하는데 다시 실행할 때는 `current` 가 바뀌지 않을 수 있다. 그러면 올리기를 옛 모듈이 한다 | MED | `exec <current>/bin/python -m …install` | `versions/<ver>/venv/bin/python` 을 exec 한다(`current` 로는 절대 하지 않는다). `current` 는 py 흐름만 바꾼다. IN77 · 변이 `m8-upgrade-runs-the-old-module` | 고침 |
| r1a-4 | 코디네이터 역할에는 「됐다」 를 보는 관찰이 없다 | MED | 「됐다」 는 워커와 클라이언트에만 있다 | coordinator · coordinator-worker: 자기 주소의 `/api/health` 가 60 초 안에 `version == <ver>` 로 답한다(F52). 560 · 562 · §0. IN66 | 고침 |
| r1a-5 | `worker_binaries_dir` 을 「setup 이」 적는다고 했는데 PR4 는 setup 파일을 맡지 않는다 | MED | 「setup 이 만드는 새 `server.toml` 에 적는다」, PR4 의 shared 에 setup 파일이 없다 | setup 이 `World.worker_binaries_dir` 와 `core.setup.server_toml` 의 키워드 인자를 거쳐 적는다(F56). PR4 의 shared 에 `setup.py` · `core/setup.py` 를 더했다. IN47 이 그 키를 단언한다 | 고침 |
| r1a-6 | IN26 은 태그가 생기기 전인 PR3 에서 README 의 한 줄을 실기로 돌린다. `--wheel` 은 py 플래그라고 했는데 wheel 단계는 sh 다 | MED | IN26 = PR3 에서 README 의 한 줄. `--wheel` 이 py 플래그 목록에 있다 | IN26 = PR3 에서 헤드의 스크립트에 헤드에서 지은 wheel 을 `--wheel` 로 준다. 새 IN67 = 릴리스 뒤 README 의 한 줄(§6 의 19). `--wheel` 은 sh 플래그이고 py 플래그는 여섯이다 | 고침 |
| r1a-7 | IN49(PR4)에는 PR5 의 올리기가 필요하다. IN57 · IN58 에는 M8 에 없는 스키마 올림이 필요하다 | MED | IN49 는 PR4. IN57 = 백업이 쓰였다. IN58 = 백업 폴더를 막는다 | IN49 를 PR5 로 옮겼다(§6 의 15). IN57 = 헤더를 읽을 수 없으면 되돌리지 않는다. IN58 = 헤더가 그대로면 되돌린다. 둘 다 시험 DB 파일을 쓰는 단위 행이다. 백업 자체는 이미 있고 시험도 있는 동작이다(F41). 새 IN76 은 헤더가 바뀐 경우다. 시험 도우미 `tests/m8_release_fixture.py` 의 이름을 적었다 | 고침 |
| r1a-8 | 설치할 때 GitHub 에서 받는 것은 결정 30 을 읽는 한 가지 방식이다. 1판은 그렇다고 적지 않았고 오너에게 보내지도 않았다 | MED | 551 · 565 는 추천이고 「요청과 다름」 은 —. 482 를 들어 결정 30 을 실행 중에만 해당한다고 했다 | 새 ⛔ 결정 578 · Q6. 551 · 565 에 「결정 30 의 해석」 을 적었다. §1.2 와 §1.3 이 482 는 추천이라고 말한다 | 오너(Q6) |
| r1a-9 | 함께 쓰는 검색 도우미와 화면을 두고 M9 와의 머지 순서가 없다 | MED | §5 는 M5y · M5z · M7 만 적는다 | M9 PR1 이 같은 `search_servers` · `ServerSearch` · `World.search` 를 정의한다(F58, `e749d38e` 에서 읽었다). 기본은 M9 PR1 이 먼저이고 M8 PR1 이 그것을 다시 쓴다. 아니면 같은 서명으로 만든다. M9 PR4 는 M8 의 등록을 다시 쓴다. M5y PR9 의 시작 조건도 적었다(F59) | 고침 |
| r1a-10 | 임시 `HOME` 만으로는 격리되지 않는다. `scan_homes` 가 passwd 의 홈을 늘 더한다 | MED | 「가짜 서비스 관리자와 임시 HOME」 | 시험이 `World.services` 와 설치 프로그램의 스캔을 주입한다. 설치 시험에서 `setup.scan_homes` 에 덫을 둔다(F53, §7.3) | 고침 |
| r1a-11 | 가드 규칙 「경로가 `rcm-install.sh` 로 끝난다」 는 그 파일을 읽는 것도 막는다 | LOW | 경로가 그렇게 끝나는 명령을 모두 거절한다 | 실행하는 명령만 거절한다(모양 넷). 읽기는 통과한다. IN68 · 변이 `m8-guard-blocks-reading` | 고침 |
| r1a-12 | IN4 의 주소 합치기는 새 동작인데 F9 는 이미 있는 동작이라고 했다 | LOW | 「`(name, port)` 마다 한 줄인 것은 이미 그렇다」 | F9 · §1.3 · AQ-10: `discover` 는 답 하나를 두고 합치지 않는다(`mdns.py:579-581`). `search_servers` 가 합친다(새 동작) | 고침 |
| r1a-13 | scenario-author 의 「Q」 번호가 §11.1 의 번호와 겹친다 | LOW | §11.2 의 Q1~Q17, F17 의 「Q13」 | AQ-1 ~ AQ-17. F17 은 AQ-13 이라고 적는다 | 고침 |
| r1a-14 | 「Live lane: 표시한 행이 없다」 가 「실기 행이 없다」 로 읽힌다 | LOW | 「Live lane: 표시한 행이 없다」 | 「Live lane (P5): 표시한 행이 없다 … `(live)` 여섯 행은 P4 실기다」 | 고침 |
| r1b-1 | `reference` 가 null 이면 버전을 하나도 견주지 않았는데도 설치 프로그램이 「nothing to install」 을 찍는다 | HIGH | IN23 null = 어느 쪽도 아님. IN41 `to_install` 이 비고 종료 0 → 「nothing to install」 | doctor 의 `versions_unknown`(`old_server` / `no_coordinator_value`). 「nothing to install」 은 그것도 비었을 때만 낸다. 아니면 `nothing missing …; versions not compared …` 를 낸다. IN62 · IN63. 변이 `m8-install-null-reference-says-nothing`, `m8-null-reference-not-listed`. 레인 0 메인을 564 와 Q3 에 적었다 | 고침 |
| r1b-2 | 올리기가 「내가 멈췄다」 를 메모리에만 둔다. 죽으면 큐가 멈춘 채 남거나 서비스가 내려가 있고 그 뒤에는 관문(돌고 있는 프로그램)이 다시 실행을 거절한다 | HIGH | 3~10 단계가 메모리에만 있다. 관문 = 돌고 있는 서비스의 프로그램. Ctrl-C 만 다룬다 | `stage` 가 바뀔 때마다 그 전에 일지 `upgrade.json` 을 쓴다. 멈춤이 누구 것인지는 `paused.at` 으로 가린다(F50). 다시 실행하면 `stage` 에서 이어간다. 관문은 설치된 서비스 파일을 읽는다(F54). IN64 · IN65 · IN79. 변이 `m8-upgrade-rerun-forgets-its-pause` | 고침 |
| r1b-3 | 되돌리기가 `db_header_version` 을 믿는데 이 함수는 `-wal` 이 비어 있지 않으면 None 을 돌려준다 | MED | 「그대로면 되돌린다」 | 헤더를 읽을 수 있고 같은 정수일 때만 되돌린다. None 이면 되돌리지 않고 «Going back» 이다(F49). IN57. 변이 `m8-upgrade-rolls-back-unknown-header`. 「떴다가 실패한 빌드가 데이터를 바꿨다」 쪽: 스키마 번호가 같으면 옛 빌드가 그 DB 를 연다(번호가 바뀐 경우에는 되돌리는 갈래가 없다, IN76) | 고침 |
| r1b-4 | r1a-2 와 같다(받은 뒤에 거절) | MED | r1a-2 와 같다 | r1a-2 와 같다 | 고침 |
| r1b-5 | 표지를 쓰기 전에 죽으면 표지 규칙이 다시 실행을 막을 수 있다 | MED | 표지의 모양만 있고 쓰는 순서를 적지 않았다 | 설치 자리를 만들 때 표지를 맨 먼저 쓴다. 빈 설치 자리는 새것으로 본다. 다 지었다는 표 `.rcm-install-ok` 를 두고 짓다 만 버전은 다시 짓는다. IN69 · IN70 | 고침 |
| r1b-6 | pipx 로 깐 옛 설치 위에서 다시 실행할 때의 동작이 정해지지 않았다. `~/.local/bin/rcm` 심링크를 조건 없이 바꾼다 | MED | 표지가 없을 때 「이 표지의 라벨이 아닌」 의 뜻이 정해지지 않았다. 심링크를 늘 바꾼다 | 표지가 없으면 모든 rcm 서비스가 「다른」 서비스다. 지우는 줄과 함께 종료 1 이다. `~/.local/bin/rcm` 은 이 설치 자리를 가리킬 때만 바꾼다. IN71 · IN72 | 고침 |
| r1b-7 | 건너뛸지 보는 검사 `rcm version` 이 서버를 따라가 서버의 버전을 말할 수 있다 | MED | `rcm version` = `<ver>` | **결함이 아니다**: `version`, `doctor`, `setup` 은 `NO_FOLLOW_COMMANDS` 에 있다(`follow.py:83-85`, F55). 검사는 이제 `<venv>/bin/python -I -c` 가 `__version__` 을 답한 뒤에 쓰는 파일 `.rcm-install-ok` 다. 다시 실행해도 결과가 같게 하려고 바꿨고(r1b-5) 따라가기 때문에 바꾼 것은 아니다 | 지적은 받아들이지 않음. 검사는 r1b-5 때문에 바꿈 |
| r1b-8 | `curl \| sh` 에서 빠진 것: 바뀔 수 있는 태그, 잘림, 임시 폴더, JSON 파서, 호스트 · TLS, 설치 뒤 버전 확인, digest 가 같은 계정에서 옴 | MED | 태그 고정과 digest 뿐이다 | 마지막 줄의 `main "$@"`(IN74). `mktemp -d` 0700 이고 검사한 파일이 설치하는 파일이다. JSON 은 `"$PY" -I -c` 로 읽는다. `--proto '=https' --tlsv1.2`, 정확한 자산 이름과 주소 앞부분(IN75). `.rcm-install-ok` 를 쓰기 전에 `__version__` 을 확인한다. §9 가 태그와 자산은 바뀔 수 있고(`--clobber`, F57) digest 는 서명이 아니라고 말한다 | 고침 |
| r1b-9 | `rcmw` 를 바꿔치면 모든 macOS arm64 워커에서 코드가 실행된다. 모드, 소유자, 바꿔 끼우는 방법을 적지 않았다 | MED | 0755, 임시 이름 뒤 이름 바꾸기 | 사용자 소유 0755, 같은 폴더의 `O_EXCL` 임시 이름 뒤 이름 바꾸기, 심링크이거나 남의 소유인 폴더 아래면 거절, 재시작 전에 둔다. §9 의 행이 미치는 범위와 신뢰의 뿌리를 적는다 | 고침 |
| r1b-10 | 제어 터미널이 없으면 `</dev/tty` 가 실패한다 | LOW | `exec … </dev/tty` | 열 수 있으면 `/dev/tty`, 아니면 `/dev/null`. IN73 | 고침 |
| r1b-11 | r1a-5 와 같다(`worker_binaries_dir` 을 누가 맡나) | MED | r1a-5 와 같다 | r1a-5 와 같다 | 고침 |
| r1b-12 | r1a-7 과 같다(IN49 를 둘 PR, IN57 · IN58 의 시험 도우미) | MED | r1a-7 과 같다 | r1a-7 과 같다 | 고침 |
| r1b-13 | 문자열을 그대로 견주면 OS 나 제작사가 다를 때 거짓 「다름」 이 나온다. 워커 토큰이 프로브 값을 새로 읽게 되는데 그것을 적지 않았다 | MED | 글자 그대로 견준다(Q3 의 기본값). 드러나는 범위를 적지 않았다 | 글자 그대로 견주는 것은 그대로 둔다(Q3 의 기본값). 다만 §4.4 · 564 · Q3 이 제작사나 빌드 글이 다를 수 있고 두 값을 보인다고 말한다. 넓힘은 §1.3 의 행이고 564 와 Q3 에도 있다 | 글은 고침. 규칙은 ⛔ Q3 그대로 |
| r1b-14 | 올리기: 확인과 정지 사이에 올리기 시작하는 잡과 예약 잡을 적지 않았다 | LOW | 예약 잡을 한 번 나열한다 | 마지막 확인 바로 뒤에 정지한다. 두 위험을 큐를 멈추기 전에 말한다(F61, §4.6 의 3 번, §9) | 고침 |
| r1b-15 | 잠금이 없다. `versions/` 를 지우지 않는다. `RCM_TOKEN=…` 이 셸 기록에 남는다. ASCII 규칙과 한국어 주석이 부딪친다 | LOW | 넷 다 없다 | `rcm-install.lock` flock(IN78). 지금 버전과 그 앞 버전만 남긴다. 문서는 `RCM_TOKEN="$(cat <파일>)"` 을 보인다. 주석은 `AGENTS.md:11` 대로 한국어이고 WSL 스크립트가 선례다(F60). 「ASCII」 규칙은 버렸다 | 고침 |
| r1b-16 | 변이가 비는 곳(root, 비밀, 비TTY, admin 토큰, digest 를 pause 보다 먼저) | LOW | 변이 19 개 | 변이 33 개: IN1, IN29, IN31(쓰는 순서), IN56, IN57, IN59, IN62, IN63, IN64, IN66, IN68, IN70, IN75, IN77 에 더했다. 더하지 않은 것: root(IN32, sh. `main` 의 첫 줄이라 변이가 곧 그 행이 된다), 비밀(IN28. 바꿀 한 줄이 없다), 비TTY(IN73. 단위 행이 덮는다) | 고침(일부, 까닭을 적음) |
| r1a-S | 제안: IN1 · IN12 · IN29 · IN56 의 변이, 575 의 문서 잠금 시험, `versions/<new>` 를 exec, 551 · 565 에 표시 | — | — | IN1 · IN29 · IN56 의 변이를 더했다(IN12 는 기존 `--pair` 의 hello 증명을 단언하는 행이고 그 증명은 `pair-hello-mac-not-checked` 와 그 형제 변이들이 이미 지킨다, `scripts/mutcheck.py:9218-9295`). `tests/test_docs_m8_install_version.py`(575, PR3 의 owns). exec 규칙(r1a-3). 551 · 565 에 표시(r1a-8) | 받음 |
| r1b-S | 제안: 「could not compare」 줄, 일지, `main()`, `mktemp`, `--no-follow`, 거절한 다음에 받기, pipx 결정 | — | — | `--no-follow` 를 뺀 모두를 받았다(`--no-follow` 는 필요 없다: F55) | 받음 |

### 12.3 오너의 원칙을 따르며 바뀐 것(3판)

이 판은 격리 반박 라운드가 아니다. `P1-owner-2.md` 를 따랐다. 아래 표는 2판의 고침 가운데 자동화가 되돌릴 수 있었던 것과 그것이 지금 어떻게 남아 있는지를 적는다.

| 2판의 고침 | 자동화가 되돌릴 수 있었던 곳 | 3판 |
|---|---|---|
| r1a-2 / r1b-4 무엇을 쓰기 전에 거절한다 | 넘겨받기는 다른 서비스에 쓴다 | 넘겨받을지는 같은 사전 검사에서, 무엇을 쓰기 전에 정한다. 파일은 새 venv 를 지은 뒤에만 옮긴다(IN71 · IN31 · `m8-install-writes-before-refusal`) |
| r1a-3 새 모듈이 올리기를 실행한다 | — | 그대로다(IN77) |
| r1a-4 코디네이터의 「됐다」 | M9 의 자동 길 | 그대로다. 저절로 만들어진 코디네이터도 `/api/health` 를 봐야 한다(IN101 · IN66) |
| r1a-8 결정 30 | — | 오너가 닫았다(578) |
| r1a-10 밖을 건드리지 않는 시험 | 이제 실제 sudo / brew / apt 를 부를 수 있다 | 가짜와 `/usr/bin/sudo` 덫(§7.3) |
| r1a-11 가드는 읽기를 통과시킨다 | `--remove` | 같은 규칙이고 읽기는 여전히 통과한다(IN68) |
| r1b-1 null 인 reference 는 「nothing to install」 이 아니다 | 설치 화면 | 같은 머리 줄 셋을 쓴다(IN40 · IN41 · IN62). 웹은 null 을 「일치」 로 그리지 않는다(IN96) |
| r1b-2 일지와 멈춤의 주인 | 실행 중간에 토큰을 만든다 | 토큰의 이름을 일지에 적고 다시 실행할 때 맨 먼저 폐기한다(IN103) |
| r1b-3 헤더를 읽을 수 있고 그대로일 때만 되돌린다 | 백업으로 자동 되돌리기 | 읽을 수 없는 헤더에서는 여전히 자동으로 하는 일이 없다(IN57). 바뀐 헤더에서는 서버의 백업이 있고 확인을 한 번 받았을 때만 되돌리고 바뀐 DB 는 남긴다(IN76 · IN106) |
| r1b-5 표지를 맨 먼저 쓴다 | 표지의 `files` | 여전히 맨 먼저 쓴다. `--remove` 와 넘겨받기에 표지가 필요하다(IN99 · IN100) |
| r1b-6 pipx 설치 · `~/.local/bin/rcm` | 넘겨받기 | 워커 · 클라이언트만 넘겨받고 파일은 남긴다. 심링크 규칙은 그대로다(IN71 · IN72 · IN98) |
| r1b-8 `curl \| sh` 에서 빠진 것 | sh 에서 Python 을 받는다 | pkg 에는 릴리스 때 찍은 자기 digest 가 있고 암호를 묻기 전에 검사한다(IN86) |
| r1b-9 `rcmw` 두기 | — | 그대로다(IN48) |
| r1b-10 제어 터미널 없음 | 묻지 않는 knock | 입력 없이 된다. 여러 대일 때는 종료 2 이고 관리자 단계는 하지 않은 것으로 적는다(IN73 · IN84) |
| r1b-13 글자 그대로 견주기, 넓힘을 적음 | — | 오너가 확정했다(564) |
| 2판의 IN1 「고르기 전에는 아무것도 보내지 않는다」 | 한 대면 그대로 쓴다 | 여러 대일 때는 그대로다(IN3). 한 대일 때의 확인은 그 코디네이터의 화면에서 치는 코드다(§1.3, F84) |

## 13. 구현하며 바뀐 것 (Changed while implementing)

비어 있다. 승인된 뒤에 메인 세션만 채운다.
