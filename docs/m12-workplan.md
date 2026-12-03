# M12 작업 명세: 컴퓨터별 요약 · 워커별 큐 화면

> **2판 — 격리 검증 1라운드 반영.** 이 문서는 M12 의 작업 명세 2판이다. 격리 반박 1라운드는 2026-12-03 에 검증자 둘이 명세 브랜치의 head `c91a8b0` 을 읽고 냈다. 이 판은 거기서 나온 HIGH 셋을 고쳤고 MED 와 LOW 는 §12 에 한 줄씩 적었다. 오너의 답은 아직 받기 전이다. §11 에서 ⛔ 로 적은 결정은 오너의 답이 있어야 머지한다. 질문 다섯(Q1~Q5)과 PR 의 레인이 거기에 들고 결정 페이지에 올라가 있다. 「추천」이라고 적은 결정은 이 명세가 머지되면 확정된다.
>
> 출처는 오너가 2026-12-03 에 한 말이다. rcm 1.0.0 지시에 같은 날 덧붙인 「추가 지시」이고 글자 그대로 옮긴다(`P1-1-owner.md`). 본문과 표는 아래 둘을 요구 13, 요구 14 라고 부른다.
>
> - 요구 13: 「아참 추가적으로 rcm 큐를 각 메인워커 서브워커 등에서 켜더라도 상단에있는 내작업 확인필요한작업 호스트부하 등은 각 워커들 로컬 컴퓨터들에게서 켜고 있을거니까 각 컴퓨터들에 맞게,워커들에게 맞게 뜨도록 해야해」
> - 요구 14: 「그리고 작업하고있는것들의 rcm 큐에는 각 워커들이 어떤작업들 하고있고 어떤것들을 대기맡고있는지 보기쉽게 UI 작업을 진행해주도록 해줘 이것도 추가요구사항이고, UI 는 UI web skills 를 github star 많은순으로 해서 찾아서 참고해서 개발할 수 있도록 해줘 당연히 반응형으로 휴대폰이나 작은창에서도 충분히 파악이 잘 될 수 있도록 해야해」
>
> 1.0.0 전체 지시의 끝에는 두 말이 있다. 「이게 1.0.0으로 할 수 있도록 하려고 해」, 그리고 「dev에 현재 영향주지않는ㄴ선에서 다른 브랜치 워크트리들 최대한 활용해서 작업해서 완성할 수 있도록 해줘」다.
>
> 1.0.0 의 묶음은 메인 세션이 2026-12-03 에 나눴다(`P1-1-owner.md` 의 표). M12 는 요구 13 · 14 를 맡는다. 시나리오 접두어는 `WB` 이고 결정 번호는 650 부터 쓴다. 받은 범위는 650~679 이고 이 판은 650~674 를 쓴다. 1판이 650~668 을 썼고 2판이 669~674 를 더했다. M7(가중치 배치, 결정 520~545)은 이 세션이 다른 세션에서 넘겨받아 따로 진행한다.
>
> 접두어와 번호가 비어 있는지는 2026-12-03 에 확인했다. `tools/scenario_trace.py --prefix-usage WB` 는 「no test uses it」이라고 답했다. `git grep -F '| 650 |'` · `'결정 650'` · `'| 679 |'` 는 모두 0건이었다.
>
> 요구 14 의 「UI web skills」는 메인 세션의 조사 에이전트가 찾았다. 2026-12-03 에 `gh api` 로 별 수를 확인한 레포 11개와 지침 25개가 그 결과다(`P1-1-research.md` 「나」 절). 별 수와 라이선스의 표는 별이 많은 순으로 §4.10 에 그대로 싣는다. 이 명세는 지침을 우리 말로 바꾼 규칙과 출처 레포의 이름만 싣고 문구를 옮기지 않는다. 라이선스에 관한 문장은 §4.10 의 끝에 있다.
>
> 기준 커밋은 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 이다. origin/dev 이고 2026-12-03 에 `git fetch` 한 뒤에도 같았다. 이 문서에 적은 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 적는다. `app.js` 는 `src/remote_ci_monitor/web/app.js` 다.
>
> 표에 나오는 「in file」은 이 명세를 쓰라고 준 지시 파일 `P1-1-in.md` 이고 「작성자」는 시나리오 작성자(scenario-author)다.

## 0. 한 줄

이 계획은 큐 화면 위쪽의 요약이 화면을 켠 컴퓨터를 따르게 한다. 그리고 워커마다 무엇을 돌리고 무엇을 대기로 맡았는지 보이는 「워커」 절을 큐 화면에 더한다.

**컴퓨터를 따르는 요약.** 원격 워커가 하나라도 있는 서버에서 브라우저가 어느 컴퓨터인지 알면 요약 세 칸이 그 컴퓨터 기준이 된다. 세 칸은 「내 작업」, 「확인이 필요한 작업」, 「호스트 부하」다. 모르면 지금처럼 서버(메인) 기준으로 그리고 그 값에 주인 이름을 단다. 사람이 「이 컴퓨터」를 고를 수 있고 브라우저가 그 선택을 기억한다.

**「워커」 절.** 큐 화면의 요약 아래에 새 절이 생긴다. 워커마다 카드가 하나다. 카드에는 레인별로 지금 도는 작업, 그 워커를 지정한 대기 작업, 그 컴퓨터의 부하 한 줄이 있다. 레인은 워커가 작업을 돌리는 칸이다. 풀은 워커의 묶음이고 풀 머리 줄이 그 풀의 공용 대기를 센다. 바닥 줄은 「어느 머신이든」, 「실행할 머신 없음」, 「어느 워커인지 모름」을 센다. 대기 작업은 모두 정확히 한 곳에 센다. 폭이 720 이하면 카드가 한 줄로 접힌다. 큐를 읽지 못하면 「알 수 없음」이라고 말하고 0 이나 「없음」으로 그리지 않는다.

**컴퓨터가 하나인 서버.** 원격 워커가 없는 서버는 화면이 오늘과 같다. 스토어 탭과 근처 기기 탭에서는 워커 절이 숨는다.

`/api/status`(schema 1), DB(v27), CLI, 종료 코드, 설정 키, 워커 프로토콜은 바뀌지 않는다. `GET /api/whoami` 에 키 `computer` 하나를 더한다(PR1).

구현 PR 은 셋이다. PR1 은 whoami, PR2 는 요약과 고르기, PR3 은 워커 절이다. PR1 과 PR2 는 함께 짓고 PR3 은 PR2 가 머지된 뒤에 짓는다. M7 의 웹 PR(PR5)은 PR3 이 머지된 뒤 카드에 「예상 대기」 한 줄을 더한다. PR 의 레인은 오너의 답으로 정한다. 오너에게 묻는 질문 다섯과 레인은 §11 에 있다.

이 문서가 쓰는 낱말을 먼저 정한다. 메인은 서버가 도는 컴퓨터이고 서브는 워커가 도는 다른 컴퓨터다. 원격 워커는 서버의 로컬 레인이 아닌 워커다. 상태 문서의 `server.workers[]` 에서 `worker` 가 null 이 아닌 줄이 원격 워커의 레인이다. 상태 문서는 `/api/status` 의 응답이다. 표본은 한 컴퓨터의 부하(CPU · 메모리 · GPU 등)를 한 번 잰 값이다. 지정 작업은 `target_worker` 로 워커를 지정한 작업이다. 끊김 유예는 워커가 끊긴 뒤에도 그 작업을 `running` 으로 두고 기다리는 상태다. 표와 식별자에 나오는 「잡」은 작업과 같은 말이고 「보드」는 「워커」 절이다.

## 1. 출처와 오너 결정

### 1.1 원하는 것과 이 계획이 정하는 것

오너의 요구 둘을 넷으로 나눠 적는다. 줄마다 오너의 말, 이 계획이 정하는 것, 결정 번호를 나란히 둔다.

| # | 오너 말(머리 인용) | 이 계획이 정하는 것 | 결정 |
|---|---|---|---|
| W1 | 요구 13 「상단에있는 내작업 확인필요한작업 호스트부하 등은 … 각 컴퓨터들에 맞게,워커들에게 맞게 뜨도록」 | 브라우저의 컴퓨터를 고르기 · 토큰 · 페이지 주소로 알아내고, 요약 세 칸을 그 컴퓨터 기준으로 그린다. 모르면 서버 기준 + 주인 이름표(1초 틱에도 남는다). 토큰이 바뀌면 컴퓨터도 다시 안다 | 651 · 652 · 653 · 654 · 655 · 656 · 669 · 674 |
| W2 | 요구 14 「각 워커들이 어떤작업들 하고있고 어떤것들을 대기맡고있는지 보기쉽게」 | 워커 절: 카드마다 레인별 도는 작업과 그 워커를 지정한 대기. 지정 없는 대기는 풀 머리 줄 · 바닥 줄(모든 대기 잡이 정확히 한 곳). 큐를 못 읽으면 「알 수 없음」. 다른 탭에서는 숨는다 | 657 · 658 · 659 · 670 · 671 · 672 |
| W3 | 요구 14 「UI web skills 를 github star 많은순으로 해서 찾아서 참고」 | 조사한 11개 레포를 별 많은 순(2026-12-03 `gh api`)으로 §4.10 표에 싣고, 지침 25개 가운데 맞는 것을 화면 규칙 U1~U18 로(출처 레포 이름만) | 660 |
| W4 | 요구 14 「반응형으로 휴대폰이나 작은창에서도 충분히 파악이 잘 될 수 있도록」 | 320 · 390 · 720 · 721 · 960 확인, 720 이하는 카드 한 줄 접힘(기존 중단점과 같음), 새 조작은 터치 또는 720 이하에서 44px, 가로 넘침 0, 갱신 때 흔들림 0, 새 문구는 한 · 영 둘 다 | 660 · 661 · 662 · 673 |

### 1.2 이미 정해진 것

아래 넷은 이미 정해져 있어 다시 묻지 않는다.

- 큐 화면의 배치, 상태, 문구의 정본은 목업 `docs/wireframes/web-queue.html` 이다(PLAN.md:3 · :520). 이 명세의 PR 이 목업을 같이 고친다(in file §3 「설계 단서」).
- `/api/status` 는 schema v1 로 얼어 있고 키를 더하는 것만 된다(PLAN.md:465 마지막 문장).
- 작업 없는 풀의 한 줄(M5z 결정 513)은 오너가 확정했고 다른 세션이 구현한다(`docs/m5z-workplan.md:907`). M12 는 그 줄을 건드리지 않는다(결정 663).
- 이 레포는 공개 레포다. 운영의 실제 기기, 프로젝트, 프리셋 이름을 쓰지 않는다(in file §3).

이 명세가 쓰는 이름도 정해 둔다. 메인은 `main-01` 이다. 워커는 `build-01`(풀 `mac`, 레인 2)과 `linux-01`(풀 `linux`)이다. 메인과 같은 컴퓨터의 워커는 `main-01-w` 다. client 토큰은 `build-01-client` 이고 사람 토큰은 `alice` 와 `bob` 이다.

### 1.3 요청과 다르거나 기존 규칙을 뒤집는 곳

요청을 좁히거나 기존 문서의 규칙을 뒤집는 곳을 모두 적는다. 조용히 좁히지 않는다.

| # | 무엇 | 지금(출처) | 이 계획 | 성격 | 결정 · 질문 |
|---|---|---|---|---|---|
| D1 | 워커가 「대기 맡은」 작업 | 요구 14 「어떤것들을 대기맡고있는지」 | 당겨 가는 모델이라 지정 잡(`target_worker`)만 그 워커의 것이다(`docs/m5n-workplan.md:266-296` §5.2). 풀 잡 · 「어느 머신이든」 잡은 워커 카드에 넣지 않고 풀 머리 줄 · 바닥 줄에서 센다. M7 이 예상 배치를 내면 그 자리(카드의 「예상 대기」)에 더한다 | 요청과 다름(좁힘) | 659 · Q4 |
| D2 | 컴퓨터가 하나뿐인 서버 | 요구 13 「각 컴퓨터들에 맞게」 | 원격 워커가 없으면 오늘 화면 그대로(고르기 · 워커 절 없음) | 요청과 다름(좁힘) | 653 · Q5 |
| D3 | 브라우저가 어느 컴퓨터인지 모를 때 | 요구 13 | 서버(메인) 값에 주인 이름표 + 고르기 안내. 지금은 알 길이 없다(§3 F8 · F9) | 요청과 다름 | 651 · 654 · Q1 |
| D4 | 「내 작업」의 뜻 | PLAN.md:119 「요청자와 합류자 **모두** 「내 잡」이다(화면의 Your jobs · `rcm jobs --mine`)」 · PLAN.md:520 「Your jobs(요청자·합류자 기준 내 잡의 순번·ETA)」 | 다중 머신 화면에서 이 컴퓨터에서 도는 잡 · 이 컴퓨터를 지정한 잡을 더한다(줄마다 표지, 한 번만 센다). `rcm jobs --mine` 은 그대로 | 뒤집음(넓힘) — 요구 13 근거 | 655 · Q2 |
| D5 | 「확인이 필요한 작업」의 범위 | PLAN.md:520 · app.js:632-669 서버 전체 | 다중 머신 화면에서 이 컴퓨터 줄과 공통 줄을 먼저, 다른 컴퓨터 줄은 「다른 컴퓨터 N건」으로 접는다. 숨기지 않는다 | 뒤집음(배치만) | 656 · Q3 |
| D6 | 「호스트 부하」의 데이터 | 목업 항목 25 「데이터 `hosts[0]`」(`docs/wireframes/web-queue.html:526`) · app.js:4572 | 다중 머신 화면에서 이 컴퓨터의 표본 | 뒤집음 — 요구 13 근거 | 654 |
| D7 | `GET /api/whoami` 본문 | PLAN.md:267 `{name, admin}`(코드는 이미 `kind` 도, server.py:6167) | `computer` 키 더하기 | 계약 더하기 | 652 |

지시 파일은 1.0.0 의 뒤집기로 결정 2 · 404, M5t §4.5, 결정 241, M5w 를 나열했다. M12 는 이 가운데 어느 것도 건드리지 않는다.

### 1.4 시나리오 작성자의 질문 11개

시나리오 작성자가 질문 11개를 남겼다. 앞의 여섯은 오너 질문 다섯(Q1~Q5)으로 모았다. 뒤의 다섯은 근거 칸에 적은 문서와 코드로 풀었고 표에 RESOLVED 라고 적었다.

| 작성자 Q | 처리 | 근거 |
|---|---|---|
| 1 내 작업의 뜻 | 오너 Q2(기본: 토큰의 잡 ∪ 이 컴퓨터가 돌리거나 지정된 잡, 표지) | 요구 13 |
| 2 확인 필요 범위 | 오너 Q3(기본: 이 컴퓨터 · 공통 먼저, 나머지 접기) | 요구 13 · PLAN.md:540 |
| 3 기기 알아내기 | 오너 Q1(기본: 고르기 > 토큰 > 페이지 주소 localhost) | §3 F8 · F9 · F10 |
| 4 못 알아냈을 때 | Q1 의 기본에 포함(서버 값 + 이름표 + 고르기) | PLAN.md:540 · AGENTS.md:17 |
| 5 맡은 대기 | 오너 Q4 | `docs/m5n-workplan.md:266-296` |
| 6 단일 머신 | 오너 Q5 | PLAN.md:614 「풀 하나면 화면 그대로」 |
| 7 같은 컴퓨터의 로컬 레인 + 워커 | RESOLVED(추천 654 · 657): 그 컴퓨터의 부하는 서버 샘플러의 표본, 카드는 워커마다 + 「같은 컴퓨터」 표지 | PLAN.md:70 · :241(서버 프로세스 안 샘플러가 그 머신의 자원) · `docs/m5n-workplan.md:316-317`(로컬 레인과 워커가 같은 호스트인 설정이 실제로 있다 — 그 사실만 이 줄의 근거다) |
| 8 터치 표적 | RESOLVED(662): 기존 24px(폰 32px) 그대로, 새 조작만 coarse 44px | PLAN.md:528 |
| 9 M5z 빈 풀 줄과 겹침 | RESOLVED(663): 513 그대로, 워커 절은 대체하지 않는다 | `docs/m5z-workplan.md:907` |
| 10 M7 과 만나는 자리 | RESOLVED(650): 필드 이름은 M7 명세, M12 는 미리 읽지 않는다 | `P1-1-in.md:26` |
| 11 따라 올리는 중 · 삭제 중 | RESOLVED(667): 상태 문서에 없으므로 그리지 않는다 | AGENTS.md:17 · core/status.py:560-573(레인 키에 그 상태 없음) |

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 레포) | §4 전부. PR0(이 명세 · 목업 · PLAN 줄) · PR1 · PR2 · PR3 |
| 오너 | Q1~Q5 와 레인 답 · 릴리스(1.0.0 묶음) 여부 · 운영 반영 |
| M5z 구현 세션(다른 세션) | `app.js` · `index.html` · `i18n.js` · `style.css` 를 같이 고친다 — 구역 표(§5)와 「나중에 머지하는 쪽이 dev 를 받는다」 |
| M7(이 세션, 따로 — 명세 초안 PR #359) | `/api/status` 대기 줄마다 `expected_lane`, any-capable 줄에 `placement_choice` 를 더하고(M7 PR 몫), 자기 웹 PR(PR5)에서 「고른 이유」와 카드의 「예상 대기」 한 줄을 그린다. M12 PR3 머지 뒤에 머지한다(§5.3) — M7 명세 소관. 필드 이름은 메인 세션 전언(2026-12-03)이고 이 리드는 M7 명세를 읽지 않았다(워크트리 밖) |
| 다른 프로젝트 | 없음 |

이 계획이 하지 않는 것은 아래와 같다.

- `/api/status` 를 바꾸지 않는다. 키도 더하지 않는다. 로컬 샘플러가 실패하면 기본 풀의 `hosts` 전체가 null 이 되는 지금 동작(`server.py:3877`)도 그대로 둔다(결정 668).
- DB 의 열, 표, 마이그레이션을 더하지 않는다. v27 그대로다. 그래서 「머지 순서로 다음 DB 번호」도 쓰지 않는다.
- CLI 의 명령, 옵션, 출력, 종료 코드를 바꾸지 않는다. `rcm top` 에 워커별 보기를 더하지 않는다. `rcm jobs --mine` 의 뜻도 그대로다.
- 워커(Python · `rcmw`)에 HTTP 리스너를 더하지 않는다. 서브의 브라우저는 메인 URL 을 연다.
- 요청 주소(IP)로 컴퓨터를 맞추지 않는다. URL 파라미터로 컴퓨터를 받지도 않는다.
- M5z 의 빈 풀 한 줄과 `/api/devices` 를 바꾸거나 대신하지 않는다.
- M7 의 필드(`expected_lane` · `placement_choice`)를 읽지 않는다. 없는 필드를 미리 읽으면 거짓 소속이 생긴다. 그 필드를 그리는 일은 M7 PR5 가 M12 PR3 위에 더한다.
- 「업데이트 중」, 「삭제 중」, 「재시작 중」을 그리지 않는다.
- `viewport-fit=cover` 와 `env(safe-area-inset-*)`(조사 지침 5), `content-visibility`(지침 25)는 하지 않는다(§4.10).
- 기존 조작의 표적 크기(펼침 24px, 폰 32px)를 바꾸지 않는다.
- 워커 카드에 「이 컴퓨터」 표시를 하지 않는다. 요구에 없는 일이다. PR3 은 PR2 의 함수(`computerList` · `pressureOf` 열쇠 · `hostLabText`)를 쓰므로 PR2 가 머지된 뒤에 짓는다(§5.2, 결정 665).

## 3. 실측과 코드 제약

운영에서 잰 값은 없다. 지시 파일이 준 운영 수치가 없고 이 설계에 필요한 운영 수치도 없다. 아래 표는 모두 기준 커밋의 코드를 읽어 확인한 사실이다. 측정한 값은 표 아래의 M1 과 M2 둘이다. 다른 절은 F 번호로 이 사실을 가리킨다.

| F | 사실 | 자리 | 설계에 미치는 것 |
|---|---|---|---|
| F1 | 요약의 호스트 부하는 첫 풀의 첫 표본만 읽는다: `var host = p && Array.isArray(p.hosts) ? p.hosts[0] : null;` | app.js:4572 | 서브에서 열어도 늘 메인 숫자. 바꾸는 곳(결정 654) |
| F2 | 서버는 기본 풀 `hosts` 에 자기 표본을 먼저 넣고 그 뒤에 원격 표본을 붙인다. 로컬 샘플러가 실패하면 기본 풀 `hosts` 전체가 `None`(원격 표본까지) | server.py:3835 · :3874-3879 · :3895-3896 | F1 의 첫 표본 = 메인. 실패 때 기본 풀 워커 표본도 없음 → 페이지는 「읽지 못함」이라고 말한다(결정 654 · 668, WB6) |
| F3 | 원격 표본은 heartbeat 의 `host_sample` 에서 오고 이름은 토큰 이름(`name=token.name, source="worker"`), 메모리 `_worker_samples` 에만 있다 | remote_workers.py:1799-1807 | 표본 이름 = 워커 이름. 서버 재시작 뒤 첫 heartbeat 전에는 없다 |
| F4 | `remote_hosts` 는 살아 있는 워커의 표본만 싣는다 | remote_workers.py:638-650 · :565-567(`worker_alive`) | 끊긴 워커의 표본은 사라진다 → 「측정값 없음」(WB5 a) |
| F5 | 로컬 표본 이름은 `socket.gethostname().split(".")[0] or "host"` | server.py:804-807 · hostsample.py:545-547 | 메인 이름 = 로컬 표본 `name` |
| F6 | 표본 JSON 에는 `host_key` 가 없다. `server.workers[]` 에는 레인마다 `worker`(로컬 null) · `display_name` · `pool` · `host_key` · `state` · `job_id` · `since` · `hold_*` 가 있다 | core/status.py:576-597 · :560-573 | 같은 컴퓨터 묶기는 `server.workers[]` 의 `host_key` 로 한다. 로컬 레인이 0 이면 로컬 `host_key` 를 상태 문서에서 모른다(제외 줄 ①) |
| F7 | 로컬 레인 정보에 `host_key = local_host_key()` 를 단다 | server.py:1033-1042 · capabilities.py:429-434 | 로컬 레인이 있으면 「메인 컴퓨터의 host_key」를 안다 |
| F8 | 「나」는 `GET /api/whoami` 의 토큰 이름뿐이다. 응답은 `{name, admin, kind}` | server.py:6164-6167 · app.js:4342-4348 | 브라우저가 어느 컴퓨터인지 알 길이 지금 없다(결정 651) |
| F9 | 정적 파일은 메인 서버만 내준다. 워커에 HTTP 리스너가 없다 | server.py:408-413(`_STATIC_FILES`) · :6392 · :6750 | 서브의 브라우저도 메인 URL 을 연다 → 서버도 그 브라우저가 어느 컴퓨터인지 모른다 |
| F10 | 토큰 행에 `paired_host`(짝지을 때 보낸 `host_name` 을 `clean_pair_label` 로 정리한 값)가 있다 | store.py:986-996 · pairing.py:732 · :757 · core/pairing.py:424-429 | 같은 컴퓨터에서 짝지은 client 토큰과 worker 토큰은 `paired_host` 가 같다 → 토큰으로 컴퓨터를 찾는 길(결정 652) |
| F11 | 짝짓기의 `host_name` 은 호스트 이름의 첫 `.` 앞, 64 코드 포인트까지 | setup.py:1269-1277 · core/pairing.py:39 | 서버가 자기(메인) 이름을 같은 규칙으로 정리하면 「메인에서 짝지은 토큰」을 안다(WB34) |
| F12 | Python 워커는 등록 때 `host_name` 에 **워커 이름**을 보낸다(`host_name=self.name`, 이름 기본값은 호스트 이름이지만 설정으로 바뀐다) | remote_worker.py:2723 · :1676 | `workers.host_name` 으로 컴퓨터를 맞추지 않는다(결정 652 의 버린 안) |
| F13 | Rust 워커는 짝지은 설정을 거절한다(짝지은 워커는 늘 Python) | `docs/m5z-workplan.md:158`(F44) | Rust 워커 · `rcm token add` 워커는 `paired_host` 가 없다 → 토큰 길로는 못 찾고 `host_key` 로만 묶인다. 고르기로 보완 |
| F14 | `/api/whoami` 는 워커도 부른다(Rust 시작 때 이름 확인) | rust/rcmw/src/worker.rs:1939-1947 · rust/rcmw/src/client.rs:276-277 | `computer` 를 만들다 실패해도 whoami 는 200 이어야 한다(결정 652, WB33) |
| F15 | `rcm doctor` 는 whoami 의 `kind` 를 읽고 모양이 틀리면 FAIL. 모양 표는 쓰는 키만 적는다(`name` · `kind`(필수) · `admin`) — 모르는 키는 보지 않는다 | doctor.py:1399 · :1305-1321(`Shape`) · docs/operating.md:467 · :540 | 키 더하기만. `kind` 를 건드리지 않는다(WB30) |
| F16 | 큐 행에 `ran_on`(원격이면 `worker_name`, 로컬이면 이 서버 이름, 모르면 null) · `lane` · `target_worker` · `placement` · `placement_detail[]` · `display_pool` · `host_key` 가 있다. 별도의 `worker` 키는 없다 | core/status.py:276-297 · :300-361 · core/queue.py:578 | 도는 잡을 카드에 붙이는 근거. 로컬 이름과 원격 워커 이름이 같으면 `ran_on` 만으로는 못 가른다 → 레인 `job_id` 먼저, 그다음 `ran_on`, 둘 다 안 되면 「모름」(결정 658) |
| F17 | 끊긴 원격 레인은 `job_id` 를 싣지 않는다(`state: down`, `error: "no heartbeat"`) | remote_workers.py:589-601 | 끊김 유예 잡은 `ran_on` 과 `lane` 으로 붙인다(WB9) |
| F18 | 끊김 유예 행(`reason: worker_unreachable_grace`)은 스스로 세지 않는다 | app.js:614-616(`heardLive`) | 카드의 그 줄도 `[data-tick]` 없이(WB9, 변이 `board-grace-row-ticks`) |
| F19 | 지정 잡은 그 워커만, 풀 잡은 그 풀의 아무 워커가, `capable` 잡은 eligible 인 아무 워커가 집는다 | `docs/m5n-workplan.md:266-296` | 대기 잡의 「주인」은 지정 잡뿐(결정 659, D1) |
| F20 | 압력 판정의 이력 기억은 표본 `name` 하나를 열쇠로 쓴다(`state.hostVerdicts[host.name]`) | app.js:4535-4541 · :4143 | 로컬 `main-01` 과 같은 이름의 워커 토큰(같은 컴퓨터에서 짝지으면 토큰 이름 기본값이 호스트 이름 — pairing.py:733)이 서로의 이력을 쓴다 → 열쇠를 `source + ":" + name` 으로(WB11) |
| F21 | 「확인이 필요한 작업」은 모든 풀의 `ACTIONABLE` 행 + 열린 홀드 + 예약 행. 보는 사람과 무관 | app.js:632-669 · :21 | 결정 656 은 이 목록을 그대로 두고 배치만 바꾼다 |
| F22 | 긍정 문구는 조회 성공 + 값 완전일 때만 | PLAN.md:540 · app.js:673-683(`stuckBand`) | 「다른 컴퓨터 N건」이 있으면 서버 전체 긍정 문구를 쓰지 않는다(WB13) |
| F23 | 「내 작업」은 `isMine`(요청자 · 합류자 토큰 이름) 두 줄 + 「N개 더」 | app.js:685-689 · :763-800 | 결정 655 는 같은 두 줄 + 꼬리 모양을 쓴다 |
| F24 | 큐 머리 수는 모든 풀의 running · 대기 수 | app.js:831-850(`queueHeader`) · :453-462(`queueOf`) | 보드의 합이 맞아야 하는 기준(WB7 · WB19) |
| F25 | 머리 워커 필: 로컬 레인 · 원격 `이름 상태 #id` · 일시정지 | app.js:907-932 | 그대로 둔다(WB29). 보드와 중복이지만 머리 줄은 PLAN 「웹 UI」의 것 |
| F26 | 작업 없는 풀은 큐 표에서 건너뛴다(`if (!p.queue.length) return;`) — M5z PR2 가 바꿀 줄 | app.js:4746 · `docs/m5z-workplan.md:166` | PR3 은 `renderQueue` · `extraPoolsQueueHtml` 를 건드리지 않는다 |
| F27 | 렌더 순서 `renderHeader → renderSummary → renderQueue → renderHost → renderMachines → renderRecent`, `withFocus` 로 초점 보존 | app.js:5561-5565 · :5539 | PR3 은 `renderSummary` 와 `renderQueue` 사이에 `renderBoard()` 한 줄 |
| F28 | 요약 절은 세 칸 `[data-yours]` · `[data-stuck]` · `[data-host-lab]`+`[data-pressure]` | index.html:47-51 | PR2 가 이 절에 고르기 줄을 더하고 PR3 이 그 뒤(`#queue` 앞, index.html:54)에 `<section id="board">` |
| F29 | 페이지 안 확인 창은 `<dialog>` 이고 `tok-dialog` · `cancel-dialog` · … · `nearby-dialog` 가 있다. M5z 는 `device-dialog` 를 예약했다 | index.html:104-257 · `docs/m5z-workplan.md:437` | 새 창은 `computer-dialog`(이름 겹침 없음 — `grep` 0건) |
| F30 | 기억은 localStorage `rcm.token` · `rcm.lang` · `rcm.expanded` · `rcm.place_all` · `rcm.host` | app.js:4192-4193 · :4348 · :5099 · :5901 | 새 키 `rcm.computer` · `rcm.board`(`grep` 0건). 다른 탭은 `storage` 이벤트로 따라온다(app.js:4389 `window.addEventListener("storage", …)`, 그 안의 토큰 분기 :4390 — `wireTokenDialog` 안) |
| F31 | 미디어 쿼리 중단점은 720 · 960, 움직임은 `prefers-reduced-motion: no-preference` 안에만, viewport 메타는 `width=device-width, initial-scale=1` | style.css:655 · :660 · :750 · index.html:5 | 새 규칙도 같은 중단점 · 같은 움직임 규칙 |
| F32 | 넘침 검사 `OVERFLOW_JS`(390 · 1240, 두 언어), 흔들림 검사(layout-shift 합 ≤ 0.001, 행 `top` · 높이 ±1px), 390px CDP(`c.viewport(390, 844, mobile=True)`) | tests/test_web_layout.py:44 · :157 · tests/test_web_layout_queue_edges.py:708-806 · tests/test_web_browser.py:585-599 | 새 시험은 이 도우미를 쓴다(WB22 · WB27) |
| F33 | 「풀 하나면 화면 그대로」와 단일 레인 필 접기(오너 결정 12) | PLAN.md:614 · :525 | 결정 653 이 같은 결: 원격 워커가 없으면 오늘 화면 |
| F34 | 접근성 규칙: 조작은 `button`/`summary`, 포커스 링 파랑 2px, `aria-live="polite"` 는 상태 전이만, 띠는 `role="alert"` | `docs/wireframes/web-queue.html:658`(4절 「키보드·보조기기」) · PLAN.md:529 | WB24 의 기준 |
| F35 | 목업 기획 항목은 1~35 까지다 | `docs/wireframes/web-queue.html:487-645` | 새 항목 36~38(결정 666) |
| F36 | `DB_VERSION = 27` | store.py:88 | M12 는 올리지 않는다 |
| F37 | `/api/whoami` 를 가짜로 세우는 시험 꼴이 여러 곳 — 키를 통째로 잠그는 시험은 없다(`{"name": …, "admin": …}` 꼴의 대역뿐) | tests/test_cli_m5n.py:257 · tests/test_cli_schedule_m5s.py:67 · tests/test_hold_display_m5tb.py:157 | 키 더하기로 빨개질 시험 없음(추정 아님: 대역은 서버 응답을 흉내 낼 뿐이다). P2 가 PR1 의 관련 시험을 돌려 확인 |

아래는 2판에서 더한 사실이다. 격리 반박 1라운드의 지적을 기준 커밋의 코드에서 다시 확인했다.

| F | 사실 | 자리 | 설계에 미치는 것 |
|---|---|---|---|
| F38 | 요약의 호스트 이름표 `[data-host-lab]` 에 `data-tick="pressure"` 를 달고, 1초 틱이 그 요소의 글 전체를 `tr("summary.host_sampled", {age})` 로 다시 쓴다. 그 문구는 `age` 하나만 받는다. 이 틱은 시험이 잠근다(「sampled Ns ago」가 초마다 늘어난다) | app.js:4587-4590 · :5484 · :5495 · i18n.js:282 · :1657 · tests/test_web_browser.py:1288-1308 | 이름표에 주인 이름을 넣으면 1초 뒤 지워진다 → 이름은 `data-owner` 속성에 두고 렌더와 틱이 같은 함수 `hostLabText` 로 글을 만든다(결정 669, WB42) |
| F39 | 큐 조회가 실패하면 서버는 모든 풀의 `queue` 를 `null` 로, `queue_error` 를 싣는다. 페이지의 `queueOf` 는 어느 풀이든 `queue` 가 배열이 아니면 `undefined` 이고 큐 머리는 「알 수 없음」 | server.py:3870-3872 · :3884-3885 · app.js:453-462 · :831-833 · i18n.js:596 · :1959 | 보드가 이때 「맡은 대기 없음」 · 0 을 그리면 fail-open(PLAN.md:535 · :540) → 결정 670, WB43 |
| F40 | 탭 전환 `showView` 는 `["#summary", "#queue", "#host", "#recent"]` 를 하드코딩해 `hidden` 을 바꾸고, 머신 절은 따로 `renderMachinesVisibility` 가 「보기 = queue 이고 보일 이유가 있을 때만」으로 정한다. index.html 주석: 스토어 탭에서 「큐 절들은 이때 hidden」 | app.js:6025-6039 · :5180-5188 · index.html:83-84 | `#board` 를 목록에 넣으면 단일 머신 서버에서도 큐로 돌아올 때 드러난다. 넣지 않으면 스토어 · 근처 기기 탭에 남는다 → 머신 절과 같은 꼴 `renderBoardVisibility`(결정 671, WB45) |
| F41 | 갱신 뒤 초점 되돌리기 `focusKey` 는 id, 없으면 속성 목록(`data-goto` 가 맨 앞) 가운데 첫 속성으로 선택자를 만들고, `withFocus` 는 그 선택자의 **문서 첫 요소**로 초점을 옮긴다. `data-goto` 는 요약(`jl`) · 큐 이유 · 머리 필에 이미 여럿이다. 클릭 위임은 :5924 의 선택자 목록과 :5939 분기. M5z PR3 도 이 속성 목록을 고친다 | app.js:5531-5537 · :5539-5560 · :4542 · :4804 · :4447 · :5924 · :5939 · `docs/m5z-workplan.md:547` | 보드의 `#id` 가 `data-goto` 를 쓰면 갱신 뒤 초점이 요약의 같은 번호로 뛴다 → 보드는 `data-board-goto` · `data-board-toggle`, 요약의 접힘 버튼은 `data-other-computers`, 고르기 버튼은 id(결정 672, WB24) |
| F42 | 토큰 상태를 지우는 곳이 다섯이다: 거절(`tokenRejected`) · whoami 401/403 · 「토큰 잊기」 · 다른 탭의 `rcm.token` 바뀜(`storage`) · 네트워크 오류(catch 는 `state.token` 만 바꾸고 `state.me` 는 그대로 둔다) | app.js:4332-4337 · :4347 · :4351-4356 · :4380-4382 · :4389-4390 | whoami `computer` 를 `state.me` 옆에 두면 이 다섯 곳에서 같이 지워야 한다(결정 674, WB46) |
| F43 | 문구 시험은 두 언어 키 집합이 같은지, 그리고 **모든 키**를 고정 인자 표로 불러 `undefined` · `NaN` 이 없는지 본다. 그 표에 없는 인자 이름을 쓰는 새 함수형 키는 빨개진다. 표에 있는 이름 가운데 M12 가 쓸 것: `name` · `age` · `n` · `count` · `pool` · `lane` · `running` · `waiting` · `state` | tests/web/i18n.test.js:27-32 · :56-92 | 새 문구의 인자는 이 아홉 이름만 쓴다 — 시험 파일을 고치지 않는다(결정 673) |
| F44 | 원격 워커 표본 하나 · 풀 둘의 브라우저 시험이 `#queue` 밖의 `.pool-h` 가 0 이고 `body.innerText` 에 `NO HOST SAMPLE` · `NO WORKERS` · `undefined` · `NaN` 이 없다고 단언한다(영어 화면, CSS 대문자 변환 뒤의 글) | tests/test_web_browser.py:777-887(`test_remote_worker_sample_is_a_host_card_and_recent_has_no_pool_host_header`, 단언 :864-866 · :882 · :886-887) | 보드는 `.pool-h` 를 쓰지 않고 클래스는 `board-*` 로만, 영어 문구에 「no host sample」 · 「no workers」를 쓰지 않는다(결정 673, §7.3) |
| F45 | 시험 하네스의 `Chrome` 은 `viewport(width, height, mobile=…)`(`Emulation.setDeviceMetricsOverride`)와 `emulate_media`(`Emulation.setEmulatedMedia`)만 감싼다. 터치 흉내 도우미는 없다(`setTouchEmulationEnabled` 0건). 아무 CDP 호출은 `c.call(...)` 로 된다 | tests/test_web_browser.py:322-340 · :1101 | `(pointer: coarse)` 를 켜는 길이 확인되지 않았다 → 새 조작의 큰 표적은 `(pointer: coarse), (max-width: 720px)` 에 걸어 폭만으로도 시험된다. coarse 자체는 시험이 먼저 `matchMedia` 로 켜졌는지 확인한다(결정 662, WB23 · WB39) |
| F46 | 카드 테두리 색 `--line` 은 밝은 모드 `#D8DEE6` on `--surface #FFFFFF`, 어두운 모드 `#2C3745` on `#171F29` 다. 기존 요약 칸(`.sum`)도 같은 테두리다. 상태 색(`--ok` · `--warn` · `--bad` · `--queued` · `--lost`)은 두 모드에서 글자 대비 4.5:1 이상이다 | style.css:6 · :20-21 · :40-42 · :126-127 · :12-18(주석) | 테두리는 3:1 에 못 미친다(M2) → WB25 는 테두리를 재지 않는다(카드는 안의 글로 알아본다). 상태 표식만 3:1(결정 660 의 U13) |
| F47 | 기존 폰 규칙은 `@media (max-width: 720px)` 이고 넓은 화면 규칙은 `@media (min-width: 721px)` 이다 — 정확히 720 은 폰 쪽이다 | style.css:660 · :164 | 보드도 「720 이하 접힘 · 721 이상 펼침」(결정 657, WB22) |
| F48 | 대기 상태는 `uploading` · `queued` 둘이다. 대기 행의 `placement_detail` 은 배치 판정이 있을 때만 차고(없으면 빈 목록) 8개에서 잘린다. 사유 `check_failed` · `check_pending` · `no_capable_machine` 이 있다. 큐 머리는 `running` · `cancelling` 이 아닌 행을 모두 대기로 센다 | core/model.py:35 · :137-142 · core/queue.py:81 · :765 · app.js:836-842 | 1판의 대기 표는 `capable` 인데 eligible 0 · 다른 사유인 행, `uploading` 행을 빼먹었고 `target_worker` + `no_capable_machine` 행을 두 번 셌다 → 위에서부터 첫 일치 · 마지막 줄이 나머지 전부(결정 659, WB19). 후보 수는 잘렸으면 「이상」(WB18 d) |
| F49 | M7(가중치 배치)은 `/api/status` 대기 줄마다 `expected_lane`, any-capable 줄에 `placement_choice` 를 더하고 자기 웹 PR(PR5)에서 「고른 이유」를 그린다 | 메인 세션 전언 2026-12-03 · M7 명세 초안 PR #359(이 워크트리 밖이라 읽지 않았다) | M12 PR2 · PR3 과 M7 PR5 가 `app.js` · `style.css` · `i18n.js` 를 같이 고친다 → §5.3 에 M7 열과 순서(M12 PR3 먼저) |
| F50 | 「UI web skills」 조사 결과: 레포 11개의 별 수 · 라이선스 · 쓸모(2026-12-03 `gh api` 로 메인 세션의 조사 에이전트가 확인) | `P1-1-research.md` 나.절(핸드오프 폴더) | §4.10 표에 그대로 싣는다. 이 리드는 별 수를 다시 재지 않았다 |

측정은 둘이다.

M1 은 접두어 확인이다. 아래 명령이 「prefix WB: no test uses it — free for a new workplan」을 내고 종료 코드 0 으로 끝났다(2026-12-03).

```sh
cd <wt> && python3 tools/scenario_trace.py --prefix-usage WB
```

M2 는 색 대비다. WCAG 2 의 상대 휘도 식을 스크래치 스크립트로 계산했다(2026-12-03). 값은 열둘이다.

- 테두리 색 `--line` 과 그 바탕(F46): `#D8DEE6`/`#FFFFFF` 1.35 · `#2C3745`/`#171F29` 1.38
- 바탕이 흰색일 때: `--ok #1B7C44` 5.23 · `--warn #9E5E00` 5.18 · `--bad #BC3930` 5.58 · `--queued #606E7D` 5.22 · `--lost #6E5FA6` 5.45
- 어두운 모드(바탕 `#171F29`): `#4CC27A` 7.36 · `#E0A23A` 7.43 · `#F06E63` 5.63 · `#97A5B6` 6.62 · `#A99AD9` 6.57

그 밖에 측정한 것은 없다. 운영 수치도 없다.

## 4. 설계

소절 제목의 괄호에 그 소절이 따르는 결정 번호를 적었다. 결정마다 오너가 확인했는지는 §11 에 있다. 새 화면 문구의 한국어판과 영어판은 §4.14 에 있다.

### 4.1 이 브라우저는 어느 컴퓨터인가(결정 651 · 652 · 674)

「컴퓨터」는 페이지 안의 모형이고 상태 문서에서 만든다. 만드는 함수는 순수 함수 `computerList(status)` 다. `app.js` 의 새 함수이고 `rcm` 객체에 더해 내보낸다. 모형은 세 부분이다.

- `local` 은 서버 자신이다. 이름은 기본 풀에서 `source: "local"` 인 표본의 `name` 이다. 그 표본이 없으면 `server.machines[]` 에서 `kind: "local"` 인 줄의 `display_name` 을 쓰고 그것도 없으면 `—` 로 적는다. host_key 는 `server.workers[]` 에서 `worker: null` 인 레인의 `host_key` 다. 로컬 레인이 0 이면 null 이다.
- 원격 워커는 `server.workers[].worker` 의 고유한 이름마다 하나다. 워커의 `host_key` 가 로컬 host_key 와 같으면 `local` 에 붙인다. 이 경우를 「같은 컴퓨터」라고 부른다. 다르면 `host_key` 가 같은 워커끼리 한 컴퓨터로 묶는다. `host_key` 가 null 인 워커는 혼자 한 컴퓨터다.
- 컴퓨터의 열쇠는 `local` 이거나 `worker:<이름>` 이다. 이름에는 그 컴퓨터의 워커 가운데 이름순으로 첫째를 쓴다. 이름표는 워커들의 `display_name`(없으면 이름)을 ` · ` 로 이은 것이다.

지금 화면을 켠 컴퓨터는 순수 함수 `hereComputer(status, picked, me, pageHost)` 가 고르고 `{key, how, missing}` 을 돌려준다. 아래 순서로 본다.

1. 사람이 고른 것. localStorage 의 `rcm.computer` 다. 값은 `local`, `none`, `worker:<이름>` 가운데 하나다. `none` 은 전체 보기이고 서버 기준과 같다. 값이 없으면 다음으로 간다. 고른 워커가 상태 문서에 없으면 `missing: true` 다. 그때 화면은 「고른 컴퓨터(<이름>)가 지금 목록에 없습니다」라고 적고 서버 기준으로 그린다. 값은 지우지 않는다. 워커가 돌아오면 다시 맞기 때문이다(WB36).
2. 토큰. whoami 의 `computer` 다(§4.1.1). 페이지 안에서는 이 값을 `state.meComputer` 에 둔다(§4.1.2). `computer.local` 이 참이면 `local` 이다. 아니면 `workers[]` 를 앞에서부터 보고 상태 문서에 있는 첫 이름을 골라 `worker:<그 이름>` 으로 한다. `workers` 가 비었으면 client 만 있는 컴퓨터다. 컴퓨터는 알지만 워커가 없는 경우이므로 서버 기준으로 그리고 꼬리에 「이 컴퓨터는 작업을 돌리지 않습니다」를 붙인다. 꼬리는 칸의 끝에 붙는 글이다. `workers` 에 이름이 있는데 그 이름이 상태 문서에 하나도 없는 경우도 있다. 워커가 지워졌거나 아직 등록하기 전이다. 이때 토큰 길은 답이 없으므로 다음(3)으로 간다. 거짓 컴퓨터를 고르지 않고 이름표가 주인을 말한다(WB47).
3. 페이지 주소. `location.hostname` 이 `localhost`, `127.0.0.1`, `[::1]`, `::1` 가운데 하나면 `local` 이다. 브라우저가 서버와 같은 컴퓨터에 있는 경우다.
4. 모름. 서버 기준으로 그린다(`how: null`).

고르기 화면은 요약 절(`#summary`)의 첫 자식인 한 줄이다(결정 651 · 662 · 672). 줄은 `<div class="here-line" data-here-line hidden>` 이고 그리드의 한 줄 전체를 쓴다(`grid-column: 1 / -1`). 줄 안에는 「기준: <이름>」을 적는 `<span data-here-basis>` 와 「바꾸기」 버튼 `<button id="computer-btn" type="button" aria-haspopup="dialog">` 이 있다. 1판의 `[data-computer]` 는 쓰지 않는다. 둘 다 `index.html` 에 고정으로 있고 렌더는 `[data-here-basis]` 의 글과 줄의 `hidden` 만 바꾼다. 버튼을 다시 만들지 않으므로 초점이 남는다. 이 줄은 `#summary` 안에 있어서 탭을 바꾸면 요약과 같이 숨는다(F40). 다중 머신이 아니면 `hidden` 이다. WB29 는 요약 세 칸의 DOM 을 비교하고 이 줄은 `hidden` 인지만 본다.

버튼을 누르면 `<dialog id="computer-dialog">` 가 열린다. 대화상자의 선택지는 셋이다.

- 컴퓨터마다 라디오 하나. 이름, 「메인」 또는 「워커 N대」, 상태 낱말을 적는다.
- 「전체 보기(서버 기준)」.
- 「자동」. 고르면 `rcm.computer` 를 지운다. 그 아래에 지금 자동으로 찾은 길을 「토큰으로 찾음」, 「이 주소가 이 컴퓨터」, 「찾지 못함」 가운데 하나로 적는다.

목록은 대화상자를 열 때 한 번 그린다. `render()` 는 대화상자를 건드리지 않는다. 대화상자를 열면 초점은 지금 고른 라디오에 있다. Esc 나 닫기로 닫으면 아무것도 바꾸지 않고 초점을 「바꾸기」 버튼으로 돌린다. 하나를 고르면 `rcm.computer` 에 쓰고 대화상자를 닫은 뒤 화면을 다시 그린다. 다른 탭은 `storage` 이벤트로 따라온다(WB41). 토큰과 같은 규칙이다(목업 4절 「권한」). 리스너(app.js:4389)에 `rcm.computer` 분기 한 줄을 더한다.

버린 안은 다섯이다.

- 요청 주소(IP)를 워커 주소와 맞추는 안: VPN, NAT, 주소 변경, 한 컴퓨터의 여러 주소에 약하다(작성자 Q3-B).
- 워커에 HTTP 리스너를 두는 안: 새 접속 경로와 보안 면적이 생긴다. PLAN.md:40 의 「두 번째 접속 경로를 요구하지 않는다」와 같은 취지로 버렸다.
- `/api/status` 에 보는 사람별 키를 싣는 안: 한 문서를 모든 독자가 ETag 로 나눠 쓴다(server.py:6168-6175).
- URL 파라미터 `?computer=` 로 받는 안: 지금 페이지는 해시 경로만 읽고 기억은 localStorage 에 둔다(F30). 설치 안내가 링크를 찍는 일은 M8 소관이다.
- `workers.host_name` 으로 맞추는 안: 그 값은 워커 이름이다(F12).

#### 4.1.1 `GET /api/whoami` 의 `computer`(결정 652, PR1)

응답은 `{"name", "admin", "kind", "computer"}` 다. `computer` 는 `null` 이거나 아래 모양이다.

```
{"label": <str>, "local": <bool>, "workers": [<워커 토큰 이름>, …]}
```

값은 순수 함수가 만든다. 새 파일 `src/remote_ci_monitor/core/computer.py` 의 `computer_of(token, tokens, worker_hosts, local_label, local_host_key) -> dict | None` 이다. 입력은 다섯이다.

- 부른 토큰의 `kind` · `name` · `paired_host`.
- 폐기되지 않은 토큰들. `store.list_tokens()`(store.py:4392)의 `kind` · `name` · `paired_host` · `revoked_at` 을 쓴다.
- 워커 이름에서 `host_key` 를 찾는 표(`host_of`, capabilities.py:785).
- 서버 이름을 짝짓기 규칙으로 정리한 값. `clean_pair_label(gethostname 첫 조각[:64])` 이다(F11).
- `local_host_key()` 의 값.

규칙은 셋이고 위에서부터 본다.

1. `kind == "worker"` 인 토큰. `workers` 는 그 이름과, `host_key` 가 같은 다른 워커다(이름순). `local` 은 그 `host_key` 가 로컬 host_key 와 같은지다. `label` 은 `paired_host` 또는 이름이다.
2. 그 밖에 `paired_host` 가 있는 토큰. `workers` 는 `paired_host` 가 같고 폐기되지 않은 `worker` 토큰들이다. 그 워커들과 `host_key` 가 같은 워커도 더한다. `local` 은 `paired_host == local_label` 이거나 찾은 워커의 `host_key` 가 로컬 것일 때 참이다. 찾은 워커들의 `host_key` 가 둘 이상이면 `null` 이다. 다른 컴퓨터 둘이 같은 호스트 이름을 쓰는 경우다(WB32). 워커가 하나도 없고 local 도 아니면 `{"label": paired_host, "local": false, "workers": []}` 다.
3. 그 밖의 토큰. 짝짓지 않은 토큰과 admin 이 여기에 든다. `null` 이다.

서버의 whoami 분기(server.py:6164-6167)는 이 함수를 `try` 로 감싼다. 어떤 예외가 나도 `computer: null` 로 답하고 로그 한 줄을 남긴다. 로그에는 경로와 토큰을 적지 않는다. whoami 의 상태 코드와 다른 키는 그대로다(WB33).

다른 토큰의 `paired_host`, client 토큰 이름, `pair_id`, `paired_addr`, `sha256` 은 싣지 않는다(WB15). 워커 이름은 이미 `/api/status` 에 공개돼 있다.

버린 안은 새 라우트(`/api/viewer` 류)다. 이 정보는 토큰이 있어야 쓸모가 있으므로 whoami 에 두는 것이 맞다. 「viewer」는 M5w 가 mDNS 조회자에 쓰는 낱말이기도 하다(PLAN.md:289 `viewers`).

#### 4.1.2 토큰이 바뀔 때의 컴퓨터(결정 674, PR2)

페이지는 whoami 의 `computer` 를 `state.meComputer` 에 둔다. `state.me` 옆이다.

`state.me` 를 쓰거나 지우는 곳마다 `state.meComputer` 도 같이 쓴다. 그런 곳은 다섯이다(F42). whoami 가 성공하면 `me.computer` 를 넣고 키가 없으면 null 을 넣는다. 거절, 401/403, 「토큰 잊기」, 다른 탭에서 `rcm.token` 이 바뀐 경우는 null 이다. 네트워크 오류(catch)도 null 이다. 검증하지 못한 토큰의 컴퓨터를 이름표에 쓰지 않으려는 것이다. 토큰 길이 없으면 페이지 주소나 모름으로 떨어진다.

whoami 를 다시 묻는 때도 정한다. 상태 문서가 올 때 원격 워커의 이름 집합이 직전 문서와 다르고 토큰이 있으면 `refreshComputer()` 가 whoami 를 한 번 부른다. 이름 집합은 `server.workers[].worker` 에서 null 이 아닌 값들이다. 응답이 올 때 토큰이 그대로면 `state.meComputer` 만 바꾸고 다시 그린다. `verifyToken` 은 부르지 않는다. 토큰 단추와 스토어 쪽을 건드리지 않으려는 것이다. 페이지를 연 뒤 같은 컴퓨터의 워커가 새로 짝지어진 경우가 여기에 든다(WB48).

버린 안은 둘이다.

- 상태 문서마다 whoami 를 부르는 안: 요청이 두 배가 된다.
- 다시 묻지 않는 안: 새 워커가 붙어도 새로 고치기 전까지 「모름」이다.

### 4.2 다중 머신일 때만 바뀐다(결정 653 · 671)

「다중 머신」은 `server.workers[]` 에 `worker` 가 null 이 아닌 줄이 하나라도 있는 서버다. 순수 함수 `multiMachine(status)` 가 판정한다.

다중 머신이 아니면 고르기 줄이 `hidden` 이다. 요약 세 칸은 오늘의 함수를 그대로 쓰고 이름표에 `data-owner` 를 달지 않는다(§4.3). 워커 절도 `hidden` 이다(WB29 · WB40). 컴퓨터를 `local` 로 알아도 같다.

워커 절이 보이는지는 `renderBoardVisibility()` 하나가 정한다. 규칙은 `#board.hidden = state.view !== "queue" || !multiMachine(state.status)` 다. `renderBoard` 가 이 함수를 먼저 부르고 `showView` 는 `renderMachinesVisibility()` 바로 옆에서 부른다. `#board` 는 `showView` 의 하드코딩 목록(`#summary` · `#queue` · `#host` · `#recent`)에 넣지 않는다(F40, 결정 671, WB45).

「풀 하나면 화면 그대로」(F33)와 같은 방향이다. 버린 안은 둘이다.

- 늘 보이는 안: 가장 흔한 설정에서 카드 한 장이 머리 필과 큐 표를 되풀이해 폰 화면을 차지한다. 머리 필은 화면 머리 줄에서 로컬 레인, 원격 워커의 이름 · 상태 · 작업 번호, 일시정지를 적는 표식이다(F25).
- `#board` 를 `showView` 목록에 넣는 안: 단일 머신 서버에서 큐 탭으로 돌아올 때 워커 절이 드러난다(F40).

### 4.3 호스트 부하(결정 654 · 669)

순수 함수 `hereSample(status, computer)` 가 `{state: "ok"|"none"|"unavailable", host, name, server: bool}` 을 돌려준다. 컴퓨터에 따라 그리는 표본은 아래와 같다.

| 컴퓨터 | 그리는 표본 | 이름표 |
|---|---|---|
| `local` | 기본 풀의 `source: "local"` 표본(같은 컴퓨터의 워커 표본이 있어도 — 서버 샘플러가 그 머신의 정본, PLAN.md:70 · :241) | 「호스트 부하 · main-01 · 3초 전 측정」 |
| 원격 컴퓨터(워커 하나 이상) | 그 워커들의 `source: "worker"` 표본(모든 풀의 `hosts[]`) 중 `sampled_at` 이 가장 새 것(같으면 이름순) | 그 표본의 `name` |
| 원격, 표본 없음(F3 · F4) | 없음 → `summary.host_no_sample` + 이름표. **메인 숫자로 채우지 않는다** | 워커 이름 |
| 원격, 그 워커 풀의 `hosts` 가 `null`(F2) | 없음 → `summary.host_unavailable` + 이름표 | 워커 이름 |
| 모름 · `none` · client 만 있는 컴퓨터 · 고른 것이 사라짐 | 오늘과 같은 서버 표본(`pools[0].hosts[0]`) | 그 표본 `name` + 「서버」 표지(`here.server_owner` → 「main-01(서버)」) |

이름표가 1초 틱에도 남게 한다(결정 669, F38). 주인 이름은 `[data-host-lab]` 의 속성 `data-owner` 에 둔다. 글은 늘 순수 함수 `hostLabText(ageText, owner, lang)` 가 만든다. `owner` 가 있으면 `here.host_sampled`(`name` · `age`)로 「호스트 부하 · main-01 · 3초 전 측정」을 만들고 없으면 오늘의 `summary.host_sampled`(`age`)를 쓴다. `renderSummary` 와 `tickTexts` 의 `"pressure"` 갈래(app.js:5495)가 둘 다 이 함수를 부른다. 틱은 `el.getAttribute("data-owner")` 를 넘긴다.

표본이 없거나 읽지 못한 때는 틱이 없다. 이때 `owner` 가 있으면 `here.host_of`(`name`)로 「호스트 부하 · build-01」을 적고 없으면 오늘의 `summary.host` 를 쓴다. 다중 머신이 아니면 `data-owner` 를 지운다. 그러면 글과 DOM 이 오늘과 같다(WB29). 시험 `tests/test_web_browser.py:1288-1308` 이 보는 「sampled Ns ago」는 두 갈래 모두에서 맞는다. 영어 `here.host_sampled` 도 「sampled 3s ago」로 끝난다.

버린 안은 둘이다.

- 이름을 `[data-host-lab]` 의 자식 노드로 두는 안: 틱이 `textContent` 로 덮어 지운다.
- 이름을 값 칸 `[data-pressure]` 로 옮기는 안: 1판의 WB1 과 WB3 이 이름표를 `[data-host-lab]` 에서 찾는다. 「숫자의 주인」은 머리말이 말하는 것이 자연스럽다.

그 밖의 규칙은 아래와 같다.

- stale, 일부 null, 디스크의 규칙은 오늘의 `hostPressure` 를 그대로 쓴다(app.js:805-829). stale 은 표본의 `stale` 이 참이거나 나이가 3 × `interval_seconds` 를 넘은 경우다.
- 압력 판정의 이력 기억은 열쇠를 `source + ":" + name` 으로 바꾼다(F20). 요약, 호스트 절, 워커 카드가 같은 기억을 쓴다. app.js:4535-4541 의 주석이 정한 규칙을 지킨다.
- 단일 머신(§4.2)이면 이름표를 달지 않고 오늘의 DOM 그대로다.

### 4.4 내 작업(결정 655 · Q2)

다중 머신이고 컴퓨터를 알 때 「내 작업」의 줄은 아래 셋의 합집합이다.

- 토큰의 작업(`isMine`).
- 이 컴퓨터에서 도는 작업. §4.8 의 붙이기로 그 컴퓨터의 카드에 붙는 작업이다.
- 이 컴퓨터의 워커를 지정한 대기 작업.

한 작업은 한 번만 넣는다. 정렬은 `sortQueue` 를 쓴다. 두 줄을 보이고 나머지는 「N개 더」로 접는다. 오늘의 모양이다(F23).

줄마다 표지를 단다. 표지는 `내가 냄`, `합류`, `이 컴퓨터에서 도는 중`, `이 컴퓨터를 지정` 넷이다. `내가 냄` 은 토큰이 요청자일 때이고 `합류` 는 오늘의 `row.you_joined` 와 같은 뜻이다. 둘 이상에 해당하면 앞의 것 하나만 단다.

토큰이 없는 경우는 둘로 나뉜다. 컴퓨터를 알면 이 컴퓨터의 줄만 보이고 꼬리에 「토큰을 넣으면 내가 낸 작업도 보입니다」를 적는다(WB37). 컴퓨터도 모르면 오늘의 글 「토큰을 넣으면 내 작업이 표시됩니다」를 쓴다.

큐를 읽지 못한 경우는 토큰이 있든 없든 오늘의 `yourJobs` 가 내는 「알 수 없음」 결과(`kind: "unknown"`)와 같다. `queueOf` 가 `undefined` 를 돌려주는 때다(F39). 「토큰을 넣으면」 꼬리와 「없음」을 그리지 않는다(결정 670, WB44). 오늘의 `yourJobs` 는 토큰이 없으면 큐를 보기 전에 `no_token` 을 돌려준다(app.js:763-766). 그래서 `hereYours` 는 토큰이 없고 컴퓨터를 아는 갈래에서 큐를 먼저 본다.

순수 함수는 `hereYours(status, me, computer, lang)` 다. 단일 머신이면 오늘의 `yourJobs` 결과를 그대로 돌려준다. 큐 표의 `mine` 강조(파란 선 · `row.you`)는 토큰 기준 그대로이고 바꾸지 않는다.

### 4.5 확인이 필요한 작업(결정 656 · Q3)

`notMoving` 이 만드는 줄 목록(F21)은 그대로 만든다. 그다음 줄마다 어느 컴퓨터의 일인지 정한다.

- 이 컴퓨터: 행의 `ran_on` 이나 `target_worker` 가 이 컴퓨터의 워커 이름이다. `local` 이면 로컬 이름과, 메인과 같은 컴퓨터에 있는 워커의 이름을 본다. `isMine` 인 줄과, 홀드의 `worker` 가 이 컴퓨터의 워커인 줄도 여기에 든다. 홀드의 `worker: null` 은 메인이다.
- 다른 컴퓨터: 위의 근거가 다른 컴퓨터의 워커를 가리킨다.
- 공통: 어느 쪽도 아니다. 풀 전체의 `worker_down`, `no_capable_machine`, `not_scheduled`, 예약 행, `paused` 같은 줄이다. 사람만 풀 수 있는 일이라 어디서 켜도 보인다.

이 컴퓨터의 줄과 공통 줄은 오늘의 규칙으로 그린다. 세 줄까지이고 `stuckBand` 를 쓴다. 다른 컴퓨터의 줄은 꼬리의 「다른 컴퓨터 N건」 버튼으로 접는다. 버튼은 `<button type="button" data-other-computers>` 이고 누르면 그 줄들이 펼쳐진다. 펼친 상태는 페이지 상태로만 두고 기억하지 않는다. 이 버튼은 렌더마다 다시 그려진다. 그래서 `focusKey` 의 속성 목록에 `data-other-computers` 를 더하고 클릭 위임의 선택자(app.js:5924)에도 더한다(결정 672).

오늘의 긍정 문구 「확인이 필요한 작업이 없습니다」는 모든 줄이 0 이고 모르는 것이 없을 때만 쓴다. 이 컴퓨터와 공통이 0 인데 다른 컴퓨터가 N>0 이면 「이 컴퓨터는 확인할 작업이 없습니다 · 다른 컴퓨터 N건」이라고 적는다(WB13). 모름, 일부 모름, 큐를 읽지 못한 경우는 오늘의 규칙을 따른다(F22 · F39). `notMoving` 이 이미 `unknown` 을 낸다.

순수 함수는 `hereNeedsLook(nm, status, computer, me)` 다. 단일 머신이거나 컴퓨터를 모르면 오늘의 결과를 돌려준다.

### 4.6 고르기 줄과 대화상자(결정 651 · 662 · 672)

줄과 대화상자의 모양은 §4.1 에 적었다. 여기서는 표적 크기를 정한다. 「바꾸기」 버튼, 대화상자의 선택지, 요약의 「다른 컴퓨터 N건」 버튼은 `@media (pointer: coarse), (max-width: 720px)` 에서 44×44 이상이고 이웃과의 간격이 8px 이상이다(WB39). 그 밖(fine 이고 721 이상)에서는 24×24 이상이다.

폭 조건도 거는 까닭은 시험에 있다(F45). 시험 하네스가 `pointer: coarse` 를 켜는 길이 확인되지 않았다. 폭 조건을 더하면 390 뷰포트만으로 큰 표적을 시험할 수 있고 좁은 창의 마우스 사용자에게도 해가 없다. coarse 자체는 WB23 과 WB39 가 잰다. 두 시험은 `Emulation.setTouchEmulationEnabled` 를 부른 뒤 `matchMedia("(pointer: coarse)").matches` 가 참인지 먼저 확인한다. 거짓이면 그 시험은 실패한다. 건너뛰지 않는다. P2 는 그 호출로 켜지지 않으면 질문으로 멈춘다.

### 4.7 워커 절의 자리와 카드(결정 657 · 671 · 672)

요약 절 다음, 큐 절 앞에 새 `<section id="board" class="s-section" hidden>` 을 둔다(`index.html`, `#queue` :54 앞). 보이는지는 `renderBoardVisibility` 가 정한다(§4.2). 절의 머리에는 「워커 · N대 · 도는 작업 R · 대기 W」를 적는다. R 과 W 는 §4.8 과 §4.9 의 합이고 큐 머리와 같은 수다. 큐를 읽지 못하면 머리는 「워커 · N대 · 큐를 읽지 못함」이다(§4.8 의 끝).

새 클래스의 이름은 모두 `board-` 로 시작한다. `board-pool` 은 풀 머리 줄, `board-card` 는 카드, `board-foot` 은 바닥 줄, `board-live` 는 알림 영역이다. 기존의 `.pool-h` · `.hostcard` · `.wk` 는 쓰지 않는다. 기존 시험이 `#queue` 밖의 `.pool-h` 를 0 으로 잠근다(F44).

풀마다 머리 줄이 하나 있고 그 아래에 그 풀의 카드가 온다. 기본 풀이 먼저이고 그다음은 이름순이다. 풀 머리 줄은 카드가 있거나 그 풀의 공용 대기가 하나라도 있는 풀마다 있다. 워커 없는 풀의 대기도 셀 곳이 있게 하려는 것이다(§4.9 의 항등식). 풀이 하나면 풀 머리 줄에 이름을 적지 않고 공용 대기만 적는다.

카드는 워커 하나다. 로컬 레인은 카드 하나 「main-01 · 메인」으로 그린다. 로컬 레인이 0 이면(결정 243) 그 카드는 「main-01 · 작업을 돌리지 않는 머신」 한 줄이다. `0/0` 은 쓰지 않는다(WB16).

카드의 줄은 네 가지다. 줄 수는 레인 수로만 바뀐다(결정 661).

1. 머리. 이름, 상태 글리프와 낱말, 칩을 적는다. 이름은 가운데 말줄임(`midSplit`)으로 줄이고 전문은 `title` 에 둔다. 글리프는 `aria-hidden` 이다. 서버가 `paused` 면 「일시정지」 칩을 달고 메인과 같은 컴퓨터면 「같은 컴퓨터: main-01」 칩을 단다. 같은 컴퓨터인지는 PR2 의 `computerList` 로 안다. 카드의 상태 낱말은 아래 순서로 정한다.
   - 모든 레인이 `down` 이면 끊김이고 `since` 를 붙인다.
   - 하나라도 `busy` 면 진행 중이다.
   - 남은 레인이 모두 `held` 면 부하로 대기다. CPU 최댓값 %를 말하고 `holdWord` 규칙을 쓴다.
   - 그 밖은 대기다.
2. 부하 한 줄. 그 워커 표본의 `CPU · 메모리 · GPU`, 판정, stale 배지를 적는다. 표본이 없으면 「측정값 없음」이다. §4.3 과 같은 함수와 같은 기억을 쓴다.
3. 레인마다 한 줄. `레인 N · #id 프리셋 · 경과`, `레인 N · 대기`, `레인 N · 부하로 대기`, `레인 N · 끊김` 가운데 하나다. 끊김 유예 작업이 있으면 `#id · 연결 끊김 유예` 를 붙인다. 이 글은 스스로 세지 않는다.
4. 맡은 대기 한 줄. `맡은 대기 K · #a #b +n` 이거나 `맡은 대기 없음` 이다. 큐를 읽지 못하면 `맡은 대기: 알 수 없음` 이다.

폭이 721 이상이면 카드를 펼친 채 그리드에 둔다(F47). 그리드는 `grid-template-columns: repeat(auto-fill, minmax(min(100%, 280px), 1fr))` 이다. `min(100%, …)` 는 좁은 폭에서 넘치지 않게 하려는 것이다. 1280 에서는 4열이다(`.page` 의 최대 폭 1220px, style.css:56). 720 이하면 카드가 머리 한 줄로 접힌다. 그 줄에는 이름, 상태 낱말, 「도는 R · 맡은 K」 숫자, 펼침 버튼 하나가 있다. 접힌 줄에는 `#id` 버튼을 두지 않는다. `#id` 는 펼친 몸통에만 있다. 한 줄 말줄임과 44px 표적이 부딪치지 않게 하려는 것이다. 펼친 상태는 워커 이름별로 `rcm.board` 에 기억한다.

조작의 손잡이는 아래와 같다(결정 672, F41). 펼침 버튼은 `<button type="button" data-board-toggle="<워커 이름>" aria-expanded>` 다. 카드의 `#id` 는 `<button type="button" class="jlink" data-board-goto="<id>">` 이고 기존의 `data-goto` 를 달지 않는다. 한 작업은 보드에 한 번만 나오므로(§4.8 · §4.9) `data-board-goto` 의 값은 문서에서 하나다. 클릭 위임은 `data-board-goto` 를 `gotoJob` 으로, `data-board-toggle` 을 펼침으로 보낸다. 고칠 곳은 app.js:5924 의 선택자와 :5939 옆의 분기다. `focusKey` 의 속성 목록(app.js:5534)에는 `data-board-goto` 와 `data-board-toggle` 을 끝에 더한다. 기존 순서는 그대로 둔다. M5z PR3 도 이 목록에 더한다.

카드는 `<article>` 이고 접근 이름은 이름, 상태 낱말, 도는 작업 수다(`board.card_label`). 절에는 `aria-live="polite"` 영역을 하나 두고 시각적으로 숨긴다(`board-live`). 이 영역은 워커가 끊기거나 돌아오는 전이만 알린다. 1초마다 갱신되는 글에는 `aria-live` 를 달지 않는다.

버린 안은 넷이다.

- 컴퓨터마다 카드를 두는 안: 요구 14 는 「각 워커들이」라고 했다.
- 큐 표 안에 워커 열을 두는 안: 표가 넓어져 폰에서 읽지 못한다.
- 머리 필을 워커 절로 바꾸는 안: 머리 필은 PLAN 「웹 UI」의 머리 규칙이다(WB29).
- 보드의 `#id` 에 `data-goto` 를 그대로 다는 안: 갱신 뒤 초점이 요약의 같은 번호로 뛴다(F41).

### 4.8 지금 도는 작업 붙이기(결정 658 · 670)

순수 함수 `boardModel(status, lang)` 이 `running` · `cancelling` 행마다 아래를 차례로 본다.

1. `server.workers[]` 의 `busy` 레인 가운데 `job_id` 가 같은 것이 있으면 그 워커의 그 레인에 붙인다.
2. 없으면 `ran_on` 이 원격 워커 이름과 정확히 하나 맞는지 본다. 맞으면 그 워커에 붙이고 레인은 행의 `lane` 을 쓴다. 끊김 유예 작업이 이 길로 붙는다(F17).
3. 그것도 아니면 `ran_on` 이 로컬 이름이고 같은 이름의 원격 워커가 없는지 본다. 그렇다면 로컬 카드에 붙이고 레인은 행의 `lane` 을 쓴다.
4. 그 밖은 바닥 줄 「어느 워커인지 모름」에 `#id` 로 적는다. `ran_on` 이 비었거나, 모르는 이름이거나, 로컬 이름과 원격 워커 이름이 같은 경우다.

레인이 `busy · job_id 813` 인데 큐에 813 이 없으면 그 레인 줄에 `#813` 만 그린다. 두 읽기 사이에 작업이 끝난 경우다(WB7 b).

항등식이 하나 있다. 카드에 붙은 도는 작업 수와 「모름」 수를 더하면 큐 머리의 running 수다(F24).

`server.workers` 가 없거나 null 이면 절 자리에 `role="alert"` 띠(`data-error="board"`)를 그린다. 「워커 없음」이라고 말하지 않는다(WB8).

큐를 읽지 못한 때의 규칙도 정한다(결정 670, F39). `queueOf(status)` 가 `undefined` 를 돌려주는 때다. 카드는 `server.workers[]` 로 그대로 그린다. 레인 줄에는 레인 상태와 `busy` 레인의 `#job_id` 만 적고 프리셋과 경과는 적지 않는다. 맡은 대기 줄은 `맡은 대기: 알 수 없음` 이고 풀 머리 줄은 「<풀> · 공용 대기: 알 수 없음」이다. 바닥 줄은 「큐를 읽지 못해 대기를 셀 수 없습니다」 한 줄이다. `queue_error_code` 가 있으면 오늘의 `errorText` 꼬리를 붙인다. 머리는 「워커 · N대 · 큐를 읽지 못함」이다. 이때 `맡은 대기 없음`, `공용 대기 없음`, `대기 없음`, 0 을 그리지 않고 항등식도 재지 않는다(PLAN.md:535 · :540, WB43). 버린 안은 큐 대신 레인만으로 「대기 0」을 그리는 것이다. 그렇게 하면 fail-open 이다.

### 4.9 맡은 대기와 공용 대기(결정 659 · Q4)

대기 행은 `running` 과 `cancelling` 이 아닌 행이다. 큐 머리와 같은 나눔이다(app.js:836-842). 대기 행마다 아래 표를 위에서부터 보고 첫 번째로 맞는 줄 하나에만 센다(F48).

| 순서 | 대기 잡 | 그리는 곳 |
|---|---|---|
| 1 | `target_worker` 가 비어 있지 않다(사유 · `placement` 무관) | 그 워커 카드의 「맡은 대기」(`position` 오름차순). 그 워커가 `server.workers[]` 에 없으면 바닥 줄 「어느 워커인지 모름」 |
| 2 | `placement: "capable"` 이고 `reason: "no_capable_machine"` | 바닥 줄 「실행할 머신 없음 N개」(확인 필요 칸에도 오늘처럼) |
| 3 | `placement: "capable"`(그 밖의 사유 전부 — `check_failed` · `check_pending` · `uploading` 상태 · `placement_detail` 이 빈 행 포함) | 바닥 줄 「어느 머신이든 N개(후보 k대)」. k = 그 행들의 `placement_detail` 에서 `state: "eligible"` 인 `worker` 의 서로 다른 이름 수. 어느 행이든 `placement_detail` 길이가 8(`PLACEMENT_DETAIL_MAX`, core/queue.py:81)이면 「후보 k대 이상」. k 가 0 이면 「(후보 k대)」를 붙이지 않는다 |
| 4 | 그 밖 전부(`placement: "pool"` · 키 없는 옛 행 · 모르는 값) | 그 풀(`display_pool` 또는 `pool`) 머리 줄의 「공용 대기 N · #a #b +n · 먼저 비는 워커가 가져갑니다」 |

- 마지막 줄이 나머지를 모두 받으므로 모든 대기 행은 정확히 한 곳에 한 번 센다. 항등식은 이렇다. 맡은 대기의 합, 공용 대기의 합, 「어느 머신이든」, 「실행할 머신 없음」, 대기 쪽 「모름」을 더하면 큐 머리의 대기 수다(WB19). 보드에서 한 `#id` 는 한 번만 나온다.
- 바닥 줄은 워커 절이 보이는 동안 늘 한 줄로 있다. 값이 0 이면 「어느 머신이든 대기 없음」처럼 적는다. 줄이 생겼다 사라지며 아래를 밀지 않게 하려는 것이다(결정 661).
- M7 과 만나는 곳도 여기다(F49). M7 은 `/api/status` 의 대기 줄에 `expected_lane` 을, any-capable 줄에 `placement_choice` 를 더한다. M7 PR5 가 카드에 「예상 대기」 한 줄과 「고른 이유」를 그린다. 이 일은 M7 명세가 정하고 M12 PR3 이 머지된 뒤에 머지한다(§5.3). M12 는 그 필드를 미리 읽지 않는다(결정 650). M12 가 시험으로 잠그는 조건이 둘 있고 M7 PR5 는 이 조건을 지키거나 자기 명세대로 고쳐 쓴다. 한 대기 작업은 보드에서 한 번만 센다(WB17 · WB18 · WB19). 카드의 줄 수는 레인 수로만 바뀐다(WB27).

버린 안은 둘이다.

- 「후보」 작업을 후보 워커의 카드마다 그리는 안: 한 작업이 여러 카드에 나와서 아무도 가져가지 않은 작업이 가져간 것처럼 보인다(WB18).
- 표의 줄마다 조건을 따로 거는 안(1판): `capable` 인데 eligible 이 0 이거나 사유가 다른 행과 `uploading` 행이 어디에도 맞지 않았다. `target_worker` 와 `no_capable_machine` 이 함께 있는 행은 두 번 맞았다(F48).

### 4.10 화면 규칙(결정 660)

요구 14 는 「UI web skills 를 github star 많은순으로 해서 찾아서」라고 했다. 이에 따라 메인 세션의 조사 에이전트가 웹 UI 스킬 레포 11개를 찾았고 2026-12-03 에 `gh api` 로 별 수와 라이선스를 확인했다(F50). 아래 표는 별이 많은 순이고 `P1-1-research.md` 「나」 절 그대로다. 이 명세를 쓴 리드는 별 수를 다시 재지 않았다. 검색어는 조사 재료에 없다. 「쓸모」 칸은 조사 에이전트의 판정이다. 마지막 칸은 이 명세의 U 규칙이 그 레포에서 왔는지를 적는다.

| 레포 | 별(2026-12-03) | 라이선스 | 쓸모 | U 규칙 출처 |
|---|---|---|---|---|
| anthropics/skills (frontend-design) | 203,760 | 폴더 Apache-2.0 | 중 | U15 |
| nextlevelbuilder/ui-ux-pro-max-skill | 157,792 | MIT | 중 | U4 · U6 |
| VoltAgent/awesome-design-md | 131,604 | MIT | 낮음 | — |
| Leonxlnx/taste-skill | 124,866 | MIT | 낮음 | — |
| pbakaus/impeccable | 121,105 | Apache-2.0 + NOTICE | 높음 | U1 · U2 · U3 · U5 · U8 · U11 · U12 · U16 |
| emilkowalski/skills | 62,277 | MIT | 중 | U10 |
| vercel-labs/agent-skills (web-design-guidelines) | 35,379 | 표기 없음 | 높음(문구 복사 금지) | — (같은 지침의 MIT 원본 vercel-labs/web-interface-guidelines 를 출처로 쓴다) |
| Dammyjay93/interface-design | 6,074 | MIT | 높음(대시보드 전용) | U8 · U9 · U12 |
| jakubkrehel/make-interfaces-feel-better | 4,450 | MIT | 중 | U6 · U10 · U17 |
| addyosmani/web-quality-skills | 3,167 | MIT | 높음 | U5 · U6 · U13 · U14 · U18 |
| vercel-labs/web-interface-guidelines | 1,323 | MIT | 높음(원본) | U4 · U7 · U10 · U11 · U14 · U15 · U17 · U18 |

조사한 지침(`P1-1-research.md` 「나」 절)을 우리 말로 바꿔 화면 규칙 U1~U18 로 삼는다. 「출처」 칸은 레포 이름이다. 문구는 옮기지 않았다.

| U | 규칙 | 출처 | 어디 · 어느 행 |
|---|---|---|---|
| U1 | 좁은 폭부터 쌓고 중단점은 내용이 깨지는 곳만 — 기존 720 · 960 을 쓴다(정확히 720 은 폰 쪽, F47) | pbakaus/impeccable | style.css · WB22 |
| U2 | 좁으면 카드는 머리 한 줄로 접고 나머지는 펼침 뒤에 | pbakaus/impeccable | 4.7 · WB22 · WB23 |
| U3 | 터치 기기(`pointer: coarse`)와 좁은 창(720 이하)에서 새 조작의 표적을 키운다, hover 효과는 `(hover: hover)` 안에만, 기능을 hover 에 걸지 않는다 | pbakaus/impeccable | 4.6 · WB23 · WB39 |
| U4 | 가로 스크롤 금지, 확대 금지 메타 금지 | nextlevelbuilder/ui-ux-pro-max-skill · vercel-labs/web-interface-guidelines | WB22 |
| U5 | 320 · 가로 방향 · 200% 확대로 확인 | pbakaus/impeccable · addyosmani/web-quality-skills | WB22 |
| U6 | 새 조작의 표적 44×44 · 간격 8px(coarse 또는 720 이하), 최소 24×24(그 밖), 작은 표식은 가상 요소로 넓힌다 | nextlevelbuilder/ui-ux-pro-max-skill · addyosmani/web-quality-skills · jakubkrehel/make-interfaces-feel-better | 662 · WB23 · WB39 |
| U7 | 새 버튼에 `touch-action: manipulation` | vercel-labs/web-interface-guidelines | style.css |
| U8 | 간격은 4 단위, 밀도 숫자 하나를 보드 전체에 | Dammyjay93/interface-design · pbakaus/impeccable | style.css |
| U9 | 위계는 크기보다 굵기 · 색(값 600 · 라벨 500 · 메타 400) | Dammyjay93/interface-design | 카드 |
| U10 | 바뀌는 숫자에 `font-variant-numeric: tabular-nums` | vercel-labs/web-interface-guidelines · emilkowalski/skills · jakubkrehel/make-interfaces-feel-better | 카드 · 요약 · WB27 |
| U11 | 긴 이름: flex 자식 `min-width: 0` + 가운데 말줄임(기존 `midSplit`) | vercel-labs/web-interface-guidelines · pbakaus/impeccable | WB28 |
| U12 | 회색은 구조, 색은 상태 · 동작에만 — 카드 테두리는 기존 `--line`(요약 칸과 같음) | Dammyjay93/interface-design · pbakaus/impeccable | 카드 |
| U13 | 색만으로 알리지 않는다(글리프 + 낱말), 글자 대비 4.5:1 · 상태 표식 3:1. 카드 테두리는 이 기준을 재지 않는다 — 카드는 안의 글로 알아보고 테두리는 장식이다(M2: `--line` 은 1.35 · 1.38) | addyosmani/web-quality-skills | WB20 · WB25 |
| U14 | 비동기 갱신은 `aria-live="polite"` 를 전이에만, 띠는 `role="alert"`, 갱신이 초점을 옮기지 않는다 | vercel-labs/web-interface-guidelines · addyosmani/web-quality-skills | WB24 |
| U15 | 빈 상태는 다음 행동을, 오류는 무엇이 틀렸는지를 말한다 | anthropics/skills(frontend-design) · vercel-labs/web-interface-guidelines | WB8 · WB43 · 「맡은 대기 없음」 |
| U16 | 빈 값 · 한 글자 · 아주 긴 값 · 오프라인으로 깨뜨려 본다 | pbakaus/impeccable | WB5 · WB8 · WB28 · WB43 |
| U17 | `transform` · `opacity` 만 움직이고 `transition: all` 금지, 자주 바뀌는 곳에 등장 애니메이션 없음(있어도 150ms 이하) | vercel-labs/web-interface-guidelines · jakubkrehel/make-interfaces-feel-better | WB26 |
| U18 | 동작은 `<button>`, 이동은 `<a>`, `:focus-visible` 링 유지 | vercel-labs/web-interface-guidelines · addyosmani/web-quality-skills | WB24 |

쓰지 않는 지침과 까닭은 아래와 같다. 번호는 조사 목록의 번호다.

- 5 `viewport-fit=cover` · `safe-area-inset`: 실기에서만 보이고 대역이 없다(작성자 제외 목록).
- 8 의 `overscroll-behavior`: 시트가 없다.
- 13 절대 날짜: 기존 시각 규칙을 따른다(목업 4절 「표기」).
- 14 표준 컨트롤 뼈대: 이미 그렇다.
- 18 로딩 문구: 기존 것을 쓴다.
- 24 URL 상태: 기존 기억은 localStorage 에 있다(§4.1 의 버린 안).
- 25 `content-visibility`: 카드가 수십 개 이하다.

프레임워크, Tailwind, 하단 내비, 서체 개성은 이 화면에 맞지 않는다(조사 「나」 절 끝).

U 규칙을 가져온 레포는 위 별 수 표의 마지막 칸에 적은 여덟이다. MIT 가 여섯이고 Apache-2.0 이 둘이다. MIT 여섯은 nextlevelbuilder/ui-ux-pro-max-skill, emilkowalski/skills, Dammyjay93/interface-design, jakubkrehel/make-interfaces-feel-better, addyosmani/web-quality-skills, vercel-labs/web-interface-guidelines 다. Apache-2.0 둘은 pbakaus/impeccable 과 anthropics/skills 의 frontend-design 폴더다. pbakaus/impeccable 에는 NOTICE 파일이 있다.

이 명세와 구현은 그 레포의 문장, 코드, 파일을 옮기지 않고 생각만 우리 말로 다시 쓴다. MIT 의 고지 조건은 「사본 또는 상당 부분」에 걸리고 Apache-2.0 의 NOTICE 조건은 「저작물 또는 2차 저작물의 재배포」에 걸린다. 그래서 옮기지 않는 이 명세는 고지문과 NOTICE 를 싣지 않고 출처로 레포 이름만 적는다. 라이선스 표기가 없는 vercel-labs/agent-skills 와, 쓰지 않은 VoltAgent/awesome-design-md · Leonxlnx/taste-skill 은 출처로 쓰지 않는다. 구현 PR 이 어느 레포의 문장이나 코드를 그대로 가져오면 그 PR 이 그 레포의 고지를 함께 싣는다. 이 명세는 그런 가져오기를 계획하지 않는다.

### 4.11 갱신과 흔들림(결정 661 · 669)

- 요약과 워커 절은 기존 `render()` 한 번에 같이 그린다(F27). 카드의 순서는 기본 풀이 먼저이고 그다음은 풀 이름순이다. 풀 안에서는 로컬이 먼저이고 그다음은 워커 이름순이다. 갱신마다 순서가 같다.
- 카드의 줄 수는 1 + 1 + 레인 수 + 1 이다. 펼친 카드의 줄 수이고 접힌 카드는 1 이다. 값만 바뀌면 높이가 그대로다. 줄 수는 워커나 레인의 수가 바뀔 때와 사람이 카드를 펼치거나 접을 때만 바뀐다.
- 줄마다 한 줄 말줄임을 건다(`white-space: nowrap` · `text-overflow: ellipsis`). 숫자는 `tabular-nums` 로 적는다.
- 등장 애니메이션은 없다. 상태 색은 즉시 바뀐다.
- 단계와 경과의 1초 틱은 기존 `data-tick` 규칙을 쓴다. 끊김 유예는 세지 않는다. 요약 이름표의 틱은 `data-owner` 를 읽어 이름을 지키며 센다(§4.3, 결정 669, WB42).

### 4.12 다른 마일스톤과 만나는 곳(결정 650 · 663)

- M5z(다른 세션이 구현 중): 결정 513 의 빈 풀 한 줄은 그대로다. 워커 절이 있어도 지우지 않는다(오너 확정, `docs/m5z-workplan.md:907`). PR3 은 `renderQueue` 와 `extraPoolsQueueHtml` 를 건드리지 않는다. 워커가 지워지면(M5z PR1) 다음 상태 문서에서 카드가 사라질 뿐이고 「삭제 중」은 그리지 않는다(WB21, 결정 667). M5z PR3 도 `focusKey` 의 속성 목록(app.js:5534)에 더한다. 둘 다 끝에 더하고 나중 PR 이 dev 를 받는다(§5.3).
- M7(F49): §4.9 의 끝에 적었다. 순서는 M12 PR3 이 먼저이고 M7 PR5 가 그다음이다(§5.3).
- M9(메인 교체): 「local」은 이 페이지가 말하는 서버 자신이고 상태 문서마다 다시 계산한다. host_key 를 저장하지 않는다.
- M5y(네이티브 Windows 워커): 표본의 일부(CPU 등)가 null 이면 §4.3 의 「일부만 확인됨」으로 그린다(WB5 c).

### 4.13 얼리는 계약(결정 664)

| 계약 | 바뀌는 것 |
|---|---|
| `/api/status` `schema_version` | 1 그대로. 키 추가도 없음 |
| DB | v27 그대로. 마이그레이션 없음 |
| HTTP | `GET /api/whoami` 에 키 `computer`(null 또는 `{label, local, workers[]}`) 추가. `name` · `admin` · `kind` · 상태 코드 그대로. 새 라우트 없음 |
| 워커 프로토콜 | 그대로(2) |
| 종료 코드 · CLI 명령 · 옵션 · 출력 | 그대로 |
| 설정 키 | 없음 |
| 브라우저 기억(계약은 아니지만 적는다) | localStorage `rcm.computer`(`local` · `none` · `worker:<이름>`) · `rcm.board`(펼친 워커 이름) |
| 작업 상태 · `summary_code` · 이유 코드 | 새것 없음 |

### 4.14 새 화면 문구(결정 673)

- 키의 앞머리는 PR2 가 `here.`, PR3 이 `board.` 다. `i18n.js` 에 둘 다 0건이다. `workers.` 는 머리 필 띠가 이미 써서 쓰지 않는다(i18n.js:1587-1589 · :2933-2935).
- 인자 이름은 문구 시험의 고정 인자 표에 있는 아홉만 쓴다(F43). `name` · `age` · `n` · `count` · `pool` · `lane` · `running` · `waiting` · `state` 다. 그래서 `tests/web/i18n.test.js` 를 고치지 않고 초록이다. 새 인자가 필요해지면 그 PR 이 시험 파일의 인자 표에 더하고 `shared` 에 그 파일을 적는다.
- 영어 문구에 「no host sample」과 「no workers」를 쓰지 않는다(F44 의 단언).

아래 표가 마지막 꼴이다. `{x}` 는 인자다. 구현은 기존 키처럼 함수형(`function (a) { … }`)으로 쓴다.

| 키 | 인자 | 한국어 | English | PR |
|---|---|---|---|---|
| `here.basis` | name | 기준: {name} | Showing: {name} | PR2 |
| `here.change` | — | 바꾸기 | Change | PR2 |
| `here.server_owner` | name | {name}(서버) | {name} (server) | PR2 |
| `here.host_sampled` | name · age | 호스트 부하 · {name} · {age} 측정 | Host pressure · {name} · sampled {age} | PR2 |
| `here.host_of` | name | 호스트 부하 · {name} | Host pressure · {name} | PR2 |
| `here.picked_missing` | name | 고른 컴퓨터({name})가 지금 목록에 없습니다 | The chosen computer ({name}) is not in the list now | PR2 |
| `here.no_lanes` | — | 이 컴퓨터는 작업을 돌리지 않습니다 | This computer runs no jobs | PR2 |
| `here.add_token` | — | 토큰을 넣으면 내가 낸 작업도 보입니다 | Add a token to also see the jobs you submitted | PR2 |
| `here.tag_mine` | — | 내가 냄 | yours | PR2 |
| `here.tag_joined` | — | 합류 | joined | PR2 |
| `here.tag_running` | — | 이 컴퓨터에서 도는 중 | running here | PR2 |
| `here.tag_targeted` | — | 이 컴퓨터를 지정 | assigned here | PR2 |
| `here.clear_here` | n | 이 컴퓨터는 확인할 작업이 없습니다 · 다른 컴퓨터 {n}건 | Nothing to check on this computer · {n} on other computers | PR2 |
| `here.other` | n | 다른 컴퓨터 {n}건 | {n} on other computers | PR2 |
| `here.dialog_title` | — | 이 컴퓨터 고르기 | Choose this computer | PR2 |
| `here.role_main` | — | 메인 | main | PR2 |
| `here.role_workers` | n | 워커 {n}대 | workers: {n} | PR2 |
| `here.all` | — | 전체 보기(서버 기준) | Whole server | PR2 |
| `here.auto` | — | 자동 | Automatic | PR2 |
| `here.how_token` | — | 토큰으로 찾음 | Found by token | PR2 |
| `here.how_address` | — | 이 주소가 이 컴퓨터 | This address is this computer | PR2 |
| `here.how_none` | — | 찾지 못함 | Not found | PR2 |
| `board.title` | — | 워커 | Workers | PR3 |
| `board.head` | n · running · waiting | {n}대 · 도는 작업 {running} · 대기 {waiting} | {n} · running {running} · waiting {waiting} | PR3 |
| `board.head_unknown` | n | {n}대 · 큐를 읽지 못함 | {n} · queue unreadable | PR3 |
| `board.main` | — | 메인 | main | PR3 |
| `board.no_lanes` | — | 작업을 돌리지 않는 머신 | runs no jobs | PR3 |
| `board.same_computer` | name | 같은 컴퓨터: {name} | same computer: {name} | PR3 |
| `board.state_busy` | — | 진행 중 | running | PR3 |
| `board.state_idle` | — | 대기 | idle | PR3 |
| `board.state_held` | — | 부하로 대기 | held for load | PR3 |
| `board.state_down` | — | 끊김 | disconnected | PR3 |
| `board.lane` | lane | 레인 {lane} | lane {lane} | PR3 |
| `board.grace` | — | 연결 끊김 유예 | disconnected · grace | PR3 |
| `board.no_sample` | — | 측정값 없음 | not measured yet | PR3 |
| `board.assigned` | n | 맡은 대기 {n} | assigned {n} | PR3 |
| `board.assigned_none` | — | 맡은 대기 없음 | nothing assigned | PR3 |
| `board.assigned_unknown` | — | 맡은 대기: 알 수 없음 | assigned: unknown | PR3 |
| `board.shared` | n | 공용 대기 {n} · 먼저 비는 워커가 가져갑니다 | shared {n} · the first free worker takes them | PR3 |
| `board.pool_shared` | pool · n | {pool} · 공용 대기 {n} · 먼저 비는 워커가 가져갑니다 | {pool} · shared {n} · the first free worker takes them | PR3 |
| `board.shared_none` | — | 공용 대기 없음 | nothing shared | PR3 |
| `board.pool_shared_none` | pool | {pool} · 공용 대기 없음 | {pool} · nothing shared | PR3 |
| `board.pool_shared_unknown` | pool | {pool} · 공용 대기: 알 수 없음 | {pool} · shared: unknown | PR3 |
| `board.any` | n · count | 어느 머신이든 {n}개(후보 {count}대) | any machine {n} ({count} candidates) | PR3 |
| `board.any_plus` | n · count | 어느 머신이든 {n}개(후보 {count}대 이상) | any machine {n} ({count}+ candidates) | PR3 |
| `board.any_bare` | n | 어느 머신이든 {n}개 | any machine {n} | PR3 |
| `board.any_none` | — | 어느 머신이든 대기 없음 | any machine: none waiting | PR3 |
| `board.no_machine` | n | 실행할 머신 없음 {n}개 | no machine can run {n} | PR3 |
| `board.unknown_worker` | n | 어느 워커인지 모름 {n}개 | worker unknown {n} | PR3 |
| `board.queue_unknown` | — | 큐를 읽지 못해 대기를 셀 수 없습니다 | Queue unreadable — waiting jobs cannot be counted | PR3 |
| `board.workers_unknown` | — | 워커 목록을 읽지 못했습니다 | Could not read the worker list | PR3 |
| `board.more` | n | +{n} | +{n} | PR3 |
| `board.folded` | running · n | 도는 {running} · 맡은 {n} | running {running} · assigned {n} | PR3 |
| `board.expand` | name | {name} 펼치기 | Expand {name} | PR3 |
| `board.collapse` | name | {name} 접기 | Collapse {name} | PR3 |
| `board.card_label` | name · state · running | {name} · {state} · 도는 작업 {running} | {name} · {state} · running {running} | PR3 |
| `board.live_down` | name | {name} 연결 끊김 | {name} disconnected | PR3 |
| `board.live_back` | name | {name} 다시 연결됨 | {name} reconnected | PR3 |

바닥 줄 한 줄은 조각을 ` · ` 로 이어 만든다. 「어느 머신이든」 조각은 늘 있고 `board.any` · `board.any_plus` · `board.any_bare` · `board.any_none` 가운데 하나다. 「실행할 머신 없음」과 「어느 워커인지 모름」은 0 보다 클 때만 잇는다. 큐를 읽지 못하면 `board.queue_unknown` 하나만 적는다.

## 5. 작업 분할과 병렬

### 5.1 PR0 이 고치는 줄

PR0 은 이 명세 PR 이다. 명세와 함께 `PLAN.md` 와 목업의 아래 줄을 고친다.

| # | 파일:줄 | 지금 | 바꿀 것 |
|---|---|---|---|
| E1 | `PLAN.md:1` · 머리 인용(`:20` 다음) | 「(v2.19, 2026-12-03)」 | 머지 순서로 다음 판 번호 · 날짜, 머리 인용에 M12 한 줄(명세 `docs/m12-workplan.md` · 결정 650~674 · DB v27 · schema 1 그대로 · whoami 키 하나). 1.0.0 의 다른 명세(M8~M11)와 같은 네 곳을 고친다 — 나중에 머지되는 쪽이 dev 를 받아 양쪽 줄을 남기고 큰 판 번호를 쓴다(M5z §5 와 같은 규칙) |
| E2 | `PLAN.md` 「마일스톤과 완료 기준」 M5z 줄(`:648`) 다음 | 없음 | 「M12 — 컴퓨터별 요약 · 워커별 큐 화면(계획 2026-12-03, 명세 `docs/m12-workplan.md` · 결정 650~674)」 한 줄 |
| E3 | `PLAN.md:772` 결정 번호 안내 | 「… 500~517 은 M5z 명세 … 옛 번호는 다시 쓰지 않는다.」 | 「옛 번호는」 앞에 「650~674 는 M12 명세 `docs/m12-workplan.md` §11 에 있다.」 |
| E4 | `PLAN.md:520` 「웹 UI (M2)」 요지 문단 끝 | 요약 세 칸 = 서버 기준 | 「원격 워커가 있는 서버에서는 요약 세 칸이 이 브라우저의 컴퓨터 기준이고(고르기 · 토큰 · 주소), 요약 아래 「워커」 절이 워커마다 도는 작업과 지정 대기를 보인다 — M12(`docs/m12-workplan.md` §4)」 |
| E5 | `PLAN.md:119` `joiners[]` 행 | 「요청자와 합류자 **모두** 「내 잡」이다(화면의 Your jobs · `rcm jobs --mine`)」 | 끝에 「(원격 워커가 있는 서버의 화면은 이 컴퓨터가 돌리거나 지정된 잡도 「내 작업」에 더한다 — M12 결정 655. `rcm jobs --mine` 은 그대로)」 |
| W1 | `docs/wireframes/web-queue.html` 1절 | 단일 머신 화면 | 1절 아래 「1-b. 원격 워커 둘 — 서브 컴퓨터(build-01)에서 연 화면」: 고르기 줄 · 컴퓨터 기준 요약 · 워커 절(카드 셋 · 풀 머리 줄 · 바닥 줄) — 1280 · 390 두 폭 |
| W2 | 같은 파일 3절(항목 `c35` 뒤) | 항목 1~35 | 새 항목 36 「이 컴퓨터 고르기」 · 37 「워커 카드」 · 38 「풀 머리 줄 · 바닥 줄」(보여주는 것 · 데이터 · 상태 · 규칙 · 상호작용) |
| W3 | 같은 파일 항목 23 · 24 · 25(`:512-533`) | 데이터 `hosts[0]` 등 | 각 항목 「데이터」 끝에 「원격 워커가 있으면 M12 §4.3~§4.5」 |
| W4 | 같은 파일 2절 변형 | — | 변형 넷: 고른 컴퓨터가 없음(WB36) · 워커 끊김 카드(WB9) · 「어느 워커인지 모름」(WB7) · 큐를 읽지 못함(WB43) |

「서버 API」 표의 whoami 행(`PLAN.md:267`)은 PR1 이 `{name, admin, kind, computer}` 로 고친다. 지금은 `{name, admin}` 이라고 적혀 있고 코드는 `kind` 도 낸다.

W1~W4 는 메인 세션이 쓴다. HTML 목업이라 `korean-writer` 의 몫이 아니다. PR0 에 넣는 까닭은 목업이 화면의 정본이라 계획 라운드가 같이 읽어야 하기 때문이다(in file §3).

### 5.2 PR 표

구현은 PR 셋으로 나눈다. 레인 칸의 레인은 PR 의 레인이고 워커의 레인과 다른 말이다. `short` 는 실기, 엣지 점검, 엣지 고침을 건너뛴다. 세 PR 모두 `full` 을 추천하고 오너의 답으로 정한다(결정 665).

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 함께 도는 PR | owns | shared | 머지 순서 | lane(추천 · 이유) |
|---|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m12-per-worker-queue-board-workplan`(이 PR) | 이 명세 + E1~E5 + W1~W4 | — | 0 | — | `docs/m12-workplan.md` | `PLAN.md`, `docs/wireframes/web-queue.html` | 1 | — (명세 PR) |
| PR1 | `feat/whoami-names-this-computer` | `GET /api/whoami` 의 `computer`(4.1.1), PLAN API 행 | PR0 머지 | 1 | PR2 | `src/remote_ci_monitor/core/computer.py`(새), `tests/test_whoami_computer_m12.py`(새 — 단위와 WB30 의 e2e 둘 다 이 파일) | `src/remote_ci_monitor/server.py`(`_route` 안 whoami 분기 :6164-6167 한 곳), `PLAN.md`(API 표 whoami 행), `CHANGELOG.md`, `scripts/mutcheck.py` | 2 | full — 전송 형식(whoami 본문)과 토큰에 묶인 정보(보안) 조건 |
| PR2 | `feat/web-summary-follows-this-computer` | 컴퓨터 모형 · 고르기 줄과 대화상자 · 요약 세 칸의 컴퓨터 기준 · 이름표와 1초 틱 · 이력 열쇠 · 토큰이 바뀔 때의 컴퓨터 · 사용 문서 | PR0 머지(whoami 는 대역으로 짓는다 — 키가 없으면 「모름」이라 PR1 에 기대지 않는다) | 1 | PR1 | `tests/web/computer.test.js`(새), `tests/test_web_browser_computer.py`(새 — WB1 의 e2e 도 이 파일: 진짜 서버의 heartbeat 경로, `tests/test_web_browser.py:777-821` 의 꼴), `tests/test_docs_m12_summary.py`(새) | `src/remote_ci_monitor/web/app.js`(요약 구역: `pressureOf` · `renderSummary` · 새 순수 함수 · `rcm` 내보내기 / 토큰: `tokenRejected` · `verifyToken` · 「토큰 잊기」 · `storage` 리스너(:4332-4392) / `tickTexts` 의 `"pressure"` 한 줄(:5495) / `focusKey` 속성 목록 끝(:5534) · 클릭 위임 선택자(:5924)에 `data-other-computers`), `src/remote_ci_monitor/web/index.html`(요약 절 :47-51 의 첫 줄 · 새 `<dialog id="computer-dialog">`), `src/remote_ci_monitor/web/i18n.js`(`here.*`), `src/remote_ci_monitor/web/style.css`, `docs/usage.md` · `docs/usage.ko.md`(§10 「The queue」 앞 한 소절), `CHANGELOG.md`, `scripts/mutcheck.py` | 2 | full — 웹 화면 조건 |
| PR3 | `feat/web-board-shows-each-worker` | 워커 절(카드 · 풀 머리 줄 · 바닥 줄 · 720 이하 접힘 · 큐를 못 읽을 때 · 탭 전환 숨김) · 사용 문서 · 스크린샷 | **PR2 머지 뒤**(PR2 의 `computerList` · `pressureOf` 열쇠 · `hostLabText` 를 쓰고, WB24 · WB27 이 고르기 줄과 요약을 함께 본다) | 2 | — | `tests/web/board.test.js`(새), `tests/test_web_browser_board.py`(새), `tests/test_web_layout_board.py`(새), `tests/test_e2e_board_m12.py`(새), `tests/test_docs_m12_board.py`(새), `docs/images/ui/web-board.png`(새) | `src/remote_ci_monitor/web/app.js`(새 함수 `boardModel` · `renderBoard` · `renderBoardVisibility` · `render()` 한 줄(:5563) · `showView` 한 줄(:6028 옆) · `focusKey` 속성 목록 끝(:5534) · 클릭 위임(:5924 선택자 · :5939 옆 분기) · `rcm` 내보내기), `src/remote_ci_monitor/web/index.html`(요약 절 뒤 `<section id="board" hidden>`), `src/remote_ci_monitor/web/i18n.js`(`board.*`), `src/remote_ci_monitor/web/style.css`(`.board-*`), `docs/usage.md` · `docs/usage.ko.md`(§10 새 소절 「Workers」), `tools/screenshots/`(장면 하나), `CHANGELOG.md`, `scripts/mutcheck.py` | 3 | full — 웹 화면 조건 |
| 릴리스 | — | 1.0.0 묶음의 버전은 메인 세션 → dev → main(§8) → 태그. 운영 반영은 오너 | PR1~PR3 머지 | — | — | — | — | 4 | — |

머지 순서는 PR0 이 처음이고 그다음이 PR1 과 PR2 다. 둘은 서로 아무 순서로 머지해도 된다. 그 뒤에 PR3, 마지막에 릴리스가 온다. M7 PR5 는 PR3 이 머지된 뒤다(§5.3).

물결 1 에서 PR1 과 PR2 를 함께 짓는다. PR2 가 머지되면 물결 2 에서 PR3 을 짓는다. PR2 의 토큰 길 실기(WB31 의 화면 쪽)는 PR1 이 dev 에 들어온 뒤 dev 를 받아서 돌린다.

더 쪼개지 않은 까닭은 이렇다. PR2 의 고르기와 요약은 같은 순수 모형(`computerList` · `hereComputer`)을 쓴다. PR3 도 그 모형을 「같은 컴퓨터」 칩에 쓴다. 같은 부하 기억 열쇠(`pressureOf`)와 같은 이름표 함수도 쓴다. 그래서 PR3 은 PR2 위에 짓는다. 같은 계산을 두 번 만들어 어긋나게 두지 않으려는 것이다. 1판은 PR3 을 PR2 와 함께 지으려 했다(§12).

### 5.3 여러 PR 과 다른 세션이 함께 고치는 파일

| 파일 | PR1 | PR2 | PR3 | M5z(다른 세션) | M7 PR5(이 세션, 따로 — F49) | 규칙 |
|---|---|---|---|---|---|---|
| `server.py` | `_route`(정의 :6139) 안 whoami 분기(:6164-6167) | — | — | 같은 `_route` 의 새 분기(:6231 옆) · `App` · `_janitor_loop` · `health()` · `status()` 의 `Pool(...)` | M7 명세 소관(`status()` 의 대기 줄 키 — M7 의 다른 PR) | 같은 `_route` 안이지만 분기가 멀다(:6164 와 :6231). 줄이 겹치지 않는다. 나중 PR 이 dev 를 받는다 |
| `web/app.js` | — | 요약 구역(:4529-4606) · 토큰(:4331-4396) · 새 순수 함수(요약 도우미 근처 :805 뒤) · `tickTexts`(:5495) · `focusKey` 목록 끝(:5534) · 클릭 위임(:5924) · `rcm` 객체(:4098) | 새 함수(큐 렌더 뒤) · `render()`(:5563) · `showView`(:6028 옆) · `focusKey` 목록 끝 · 클릭 위임(:5924 · :5939 옆) · `rcm` 객체 | `renderQueue`(:4644) · `extraPoolsQueueHtml`(:4736) · `focusKey` 목록(:5534, `docs/m5z-workplan.md:547`) · 근처 기기(:3644-4057 · :8128-8640) | `boardModel` · `renderBoard`(카드에 「예상 대기」 한 줄 · 「고른 이유」) | 구역이 다르다. `rcm` 객체 · `focusKey` 목록 · 클릭 위임 선택자는 add-only(끝에 더하고 기존 순서를 바꾸지 않는다). 나중 PR 이 dev 를 받는다. M7 PR5 는 M12 PR3 머지 뒤에 시작하거나 dev 를 받아 PR3 의 함수 위에 더한다 |
| `web/index.html` | — | 요약 절(:47-51)의 첫 줄 · 대화상자 하나(`nearby-dialog` 뒤) | `#queue`(:54) 앞 새 절 | `device-dialog` 하나 · 근처 기기 절 | M7 명세 소관(필요하면) | 이웃 줄 — PR2 먼저, PR3 이 dev 를 받는다 |
| `web/i18n.js` · `web/style.css` | — | `here.*` 키 · 규칙 더하기 | `board.*` 키 · `.board-*` 규칙 더하기 | 키 · 규칙 더하기 | 키 · 규칙 더하기 | add-only. EN · KO 두 표. 인자 이름은 `tests/web/i18n.test.js:56-92` 의 표에 있는 것만(4.14) |
| `PLAN.md` | API 표 whoami 행 | — | — | API 표 두 행 · 상태 JSON 예 | M7 명세 소관 | 줄이 다르다 |
| `docs/usage.md` · `docs/usage.ko.md` | — | §10 소절 하나 | §10 소절 하나 | 근처 기기 절 | M7 명세 소관 | 소절이 다르다. PR3 이 dev 를 받는다 |
| `CHANGELOG.md` · `scripts/mutcheck.py` | 더하기 | 더하기 | 더하기 | 더하기 | 더하기 | registry · add-only. `[Unreleased]` 같은 소제목 아래, 남의 항목은 고치지 않는다. `Mutant(...)` 하나를 통째로. 부딪치면 dev 를 앞에 둘 다 남긴다(`.claude/skills/dev-batch/SKILL.md` 의 규칙, M5z §5 와 같음). 덧붙이기가 아닌 충돌은 `git merge --abort` 하고 새 리드 |

M7 과의 순서는 메인 세션이 2026-12-03 에 정했다. M12 PR3 이 먼저 머지되고 M7 PR5 가 그 뒤에 카드에 「예상 대기」 한 줄을 더한다. M7 PR5 가 M12 의 시험(WB17 · WB18 · WB19 · WB27)을 빨갛게 만들면 M7 명세가 정한 대로 그 PR 에서 고쳐 쓰고 PR 본문에 적는다. M12 의 항등식 「한 대기 잡은 보드에서 한 번」은 M7 이 지킬 조건으로 넘긴다(§4.9 의 끝).

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 1판 · `tools/scenario_trace.py docs/m12-workplan.md`(missing 만) | PR0 | — | [ ] |
| 1 | 목업 W1~W4 · PLAN E1~E5 | PR0 | 0 | [ ] |
| 2 | 격리 반박 라운드(HIGH 없을 때까지) · §12 반영 — 1라운드(2026-12-03, HIGH 3)를 2판이 반영 | PR0 | 0 · 1 | [ ] |
| 3 | 결정 페이지 Q1~Q5 · 레인 → §11 · 답이 바꾸는 §4~§7 | PR0 | 2 | [ ] |
| 4 | 마지막 라운드 · 머지 | PR0 | 3 | [ ] |
| 5 | PR1 시험 먼저(WB15 · WB30~WB34) · 구현 · 변이 · PLAN API 행 · CHANGELOG | PR1 | 4 | [ ] |
| 6 | PR2 시험 먼저(WB1~WB6 · WB10~WB14 · WB29 · WB35~WB39 · WB41 · WB42 · WB44 · WB46~WB48, whoami 대역) · 구현 · 변이 · 사용 문서 · `tests/test_docs_m12_summary.py` · CHANGELOG | PR2 | 4 | [ ] |
| 7 | PR1 · PR2 머지(아무 순서) · PR2 의 토큰 길 실기는 PR1 머지 뒤 | PR1 · PR2 | 5 · 6 | [ ] |
| 8 | PR3 시험 먼저(WB7~WB9 · WB16~WB28 · WB40 · WB43 · WB45) · 구현 · 변이 · 사용 문서 · 스크린샷 · `tests/test_docs_m12_board.py` · CHANGELOG | PR3 | 7(PR2 머지) | [ ] |
| 9 | PR3 이 dev 를 받고 머지 · M7 PR5 에 알림(카드 위에 더할 차례) | PR3 | 8 | [ ] |
| 10 | 릴리스 여부(메인 세션, 1.0.0 묶음) · dev→main 개인정보 점검(§8) · 태그 | 릴리스 | 9 | [ ] |
| 11 | 운영 반영(오너, 큐가 빌 때) | — | 10 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 scenario-author 가 쓴 표 WB1~WB30(`P1-1-scenarios.md`)을 바탕으로 만들었다. 고친 행, 쪼갠 행, 더한 행은 §12 에 있다. 더한 행은 1판의 WB31~WB41 과 2판의 WB42~WB48 이다.

「어디서」 칸의 「단위」는 서버와 순수 파이썬의 시험이고 가짜 시계를 쓴다. 「웹 단위」는 node 로 도는 `tests/web/*.test.js` 다. 「브라우저」는 CDP 시험이며 `tests/test_web_browser*.py` 와 `tests/test_web_layout*.py` 의 도우미를 쓴다. 「e2e」는 실제 서버와 워커 프로세스를 띄운다.

이름은 §1.2 와 같다. 메인은 `main-01`, 워커는 `build-01`(풀 `mac`, 레인 2)과 `linux-01`(풀 `linux`)이다. `main-01-w` 는 메인과 `host_key` 가 같은 워커다. client 토큰은 `build-01-client`, 사람 토큰은 `alice` 와 `bob` 이다. 「다중 머신」은 `server.workers[]` 에 원격 워커가 있다는 뜻이고 「고름」은 localStorage 의 `rcm.computer` 다.

행은 Q1~Q5 의 기본값으로 썼다. 오너의 답이 기본값과 다르면 해당 행(WB4 · WB13 · WB14 · WB17~WB19 · WB29 · WB31~WB37 · WB40 · WB46~WB48)을 다시 쓰고 재승인을 받는다.

브라우저 행은 시험 하네스를 이렇게 쓴다. 폭은 `c.viewport(...)` 로, 색과 움직임은 `c.emulate_media(...)` 로 바꾼다(tests/test_web_browser.py:322-340). 그 밖의 CDP 호출(`Emulation.setTouchEmulationEnabled` · `Accessibility.getFullAXTree`)은 `c.call(...)` 로 한다. 두 브라우저 맥락은 `Chrome` 둘을 서로 다른 프로필 폴더로 띄워서 만든다. 그러면 localStorage 가 따로다.

<!-- scenario-prefix: WB -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| WB1 | 다중 머신. 고름 = `worker:build-01`. 메인 로컬 표본 CPU 10%, `build-01` 표본(`source: "worker"`) CPU 90%, 둘 다 신선. `build-01` 이 기본 풀일 때와 풀 `mac` 일 때 | 「호스트 부하」 칸(`[data-pressure]`)에 `CPU 90%` 와 `바쁨` 이 있고 `CPU 10%` 는 없으며 이름표(`[data-host-lab]`)에 `build-01` 이 있다 | 웹 단위(`hereSample`) · 브라우저 · e2e(진짜 서버의 heartbeat 경로로 들어간 표본 — `tests/test_web_browser_computer.py`, `tests/test_web_browser.py:777-821` 의 꼴) | PR2 |
| WB2 | WB1 의 상태, 고름 = `local` | `[data-pressure]` 에 `CPU 10%` 와 `여유` 가 있고 `90%` 는 없으며 이름표가 `main-01` 이다 | 웹 단위 · 브라우저 | PR2 |
| WB3 | 다중 머신, 컴퓨터를 모름(토큰 없음 · 고름 없음 · 페이지 주소가 루프백 아님) | 호스트 칸의 숫자 옆 이름표가 그 표본의 `name`(`main-01`)과 「서버」 표지이고, 숫자가 있는데 이름표가 비었거나 `—` 인 경우와 「이 컴퓨터」 글이 0이다 | 웹 단위 · 브라우저 | PR2 |
| WB4 | 셋이 다 있다: 고름 = `worker:build-01`, whoami `computer.workers = ["linux-01"]`, 페이지 주소 `127.0.0.1`. 입력을 하나씩 뺀다 | 이름표가 차례로 `build-01`(고름) → 고름을 지우면 `linux-01`(토큰) → whoami 에 `computer` 가 없으면 `main-01`(주소) | 웹 단위(`hereComputer`) | PR2 |
| WB5 | 고름 = `worker:build-01`, 그 표본이 (a) `hosts[]` 에 없음(워커 down 으로 빠짐) (b) `stale: true` 또는 나이 > 3 × `interval_seconds` (c) `cpu` 만 null | 세 경우 모두 메인 숫자(`CPU 10%`)가 없고, (a) `호스트: 아직 측정값이 없습니다` + 이름표 `build-01` (b) 숫자 + stale 배지 (c) CPU `—` · `일부만 확인됨` 이다 | 웹 단위 · 브라우저 | PR2 |
| WB6 | 기본 풀 `hosts: null` + `hosts_error`(메인 샘플러 실패), 고름 = 기본 풀 워커 `worker:build-01` | `[data-pressure]` 가 `호스트: 읽지 못함` 이고 이름표가 `build-01` 이며, 메인 숫자와 `아직 측정값이 없습니다` 는 없다 | 웹 단위 | PR2 |
| WB7 | 한 상태 문서의 어긋남: (a) `running` #812 의 `ran_on` 이 비었거나 모르는 이름이고 어느 레인의 `job_id` 도 812 가 아님 (b) 레인이 `busy · job_id 813` 인데 큐에 #813 이 없음 | (a) #812 가 바닥 줄 「어느 워커인지 모름」에 있고 카드의 도는 작업 수 + 그 수 = `[data-queue-header]` 의 running 수 (b) 그 레인 줄에 `#813` 이 있고 예외 · `undefined` 글이 0이다 | 웹 단위(`boardModel`) · 브라우저 | PR3 |
| WB8 | `server.workers` 가 (a) 키 없음 (b) null, 큐 행에 `ran_on` · `target_worker` · `placement` 가 없는 옛 모양 | 보드 자리에 `role="alert"` 띠(`data-error="board"`)가 있고 「워커 없음」 글과 콘솔 오류가 0이다 | 웹 단위 · 브라우저 | PR3 |
| WB9 | 워커 `build-01` 끊김(레인 `down`, `since` 3분 전). #812 는 `running` · `reason: worker_unreachable_grace` · `ran_on: build-01` · `lane: 1` | 카드에 `끊김` 과 `since` 시각이 있고 #812 가 그 카드 레인 1 줄에 있으며, 그 줄에 `[data-tick]` 이 없어 3초 뒤에도 경과 글이 같고, 「업데이트 중」 「재시작 중」 글이 0이다 | 웹 단위 · 브라우저 · e2e(`WorkerProc` kill -9) | PR3 |
| WB10 | 메인 `main-01`(로컬 레인 1)과 같은 `host_key` 의 워커 `main-01-w`. 표본 local CPU 12% · worker CPU 14%. 고름 = `local` | 호스트 칸의 CPU 숫자가 정확히 하나이고 `12%` 이며 이름표가 `main-01` 이다 | 웹 단위 · 브라우저 | PR2 |
| WB11 | 표본 이름이 같은 둘(local `main-01` · worker 토큰 `main-01`). local 에 CPU 85% 를 먹인 뒤 둘 다 82% | worker 쪽 판정은 `여유` 이고 local 은 82% 에서도 `바쁨` 을 지킨다 | 웹 단위(`pressureOf` 열쇠) | PR2 |
| WB12 | 같은 서버를 두 브라우저 맥락(고름 `local` · `worker:build-01`)이 연다. SSE 부분 갱신 · 폴링 · 재조회 5번, 그 사이 표본과 잡이 바뀐다 | 각 화면 `[data-host-lab]` 의 MutationObserver 기록에 자기 컴퓨터 이름만 있고 다른 이름으로 깜빡인 순간이 0이다 | 브라우저(`Chrome` 둘 · 프로필 폴더 둘) | PR2 |
| WB13 | 고름 = `worker:build-01`. 다른 컴퓨터 일 둘(`ran_on: linux-01` 의 `stuck`, `target_worker: linux-01` 의 `check_failed`), 이 컴퓨터 · 공통 일 0. 변형: 큐를 못 읽음 | `확인이 필요한 작업이 없습니다` 가 없고 「이 컴퓨터는 확인할 작업이 없습니다」와 「다른 컴퓨터 2건」이 있으며, 큐를 못 읽은 변형은 `알 수 없음` 이다 | 웹 단위(`hereNeedsLook`) · 브라우저 | PR2 |
| WB14 | 토큰 `alice`, 고름 = `worker:build-01`. #801(alice, `linux-01` 대기) · #812(bob, `build-01` 에서 돎) · #813(alice, `build-01` 에서 돎) | 「내 작업」의 `#id` 가 각각 한 번씩이고 #812 줄에 「이 컴퓨터에서 도는 중」 표지가 있으며 셋째 잡은 `1개 더` 로 접힌다 | 웹 단위(`hereYours`) | PR2 |
| WB15 | 새 서버에 토큰 없음 · client · worker · admin 으로 `/api/status` · `/api/whoami`, 그리고 `read_auth = "basic"` 에서 토큰 없이 | 본문에 토큰 원문 · sha256 · `pair_id` · `paired_addr` 가 0건이고, whoami `computer` 에 다른 토큰의 `paired_host` · client 토큰 이름이 0건이며, `basic` 이면 두 라우트가 401 이다 | 단위(서버) | PR1 |
| WB16 | 원격 워커 1 · 3 · 8대 × 레인 1 · 3 × 도는 잡 0 · 일부 · 전부, 메인 `lanes: 0` 과 기본 풀이 아닌 풀 포함 | 원격 워커마다 카드가 하나, 레인마다 줄이 하나이고 running `#id` 가 레인 줄에 한 번씩이며, 노는 레인은 `대기`, `lanes: 0` 메인은 `작업을 돌리지 않는 머신` 한 줄(`0/0` 글 0), 8대면 카드 8개와 머리 수 8 이다 | 웹 단위 · 브라우저 · e2e | PR3 |
| WB17 | 지정 대기 둘(`target_worker: linux-01` · `target_worker: build-01`)과 풀 잡 하나 | 지정 잡 `#id` 는 해당 카드의 「맡은 대기」 줄에만 있고 다른 카드에는 0회이며 카드 안 순서는 `position` 오름차순이다 | 웹 단위 · 브라우저 | PR3 |
| WB18 | 지정 없는 대기 넷: (a) `placement: pool` 풀 `mac` (b) `placement: capable`, `build-01` · `linux-01` eligible (c) `capable`, `reason: no_capable_machine` (d) `capable`, `placement_detail` 8개(잘림)가 모두 eligible 인 행 하나만 | 넷 다 어느 카드의 「맡은 대기」에도 0회이고, (a) 풀 `mac` 머리 줄 공용 대기에 1회 (b) 바닥 줄 「어느 머신이든」에 후보 2대와 1회 (c) 바닥 줄 「실행할 머신 없음」에 1회 (d) 바닥 줄이 「후보 8대 이상」이다 | 웹 단위 · 브라우저 | PR3 |
| WB19 | 대기 60, 워커 3대: 지정 4(그중 1 은 목록에 없는 워커, 1 은 `target_worker` + `reason: no_capable_machine`) · 풀 49(그중 1 은 `placement` 키 없음) · capable 6(그중 1 은 `uploading` · `placement_detail` 빈 목록, 1 은 `check_failed` · eligible 0) · `no_capable_machine` 1 | 보드의 맡은 대기 합 + 공용 대기 합 + 「어느 머신이든」 + 「실행할 머신 없음」 + 대기 쪽 「모름」 = 60 = `[data-queue-header]` 의 대기 수이고, 60 개의 `#id` 가 보드 데이터에 각각 정확히 한 번 있으며, `target_worker` + `no_capable_machine` 행은 그 워커 카드에만 있다 | 웹 단위 | PR3 |
| WB20 | 워커 상태 `idle` · `busy` · `held` · `down` 과 서버 `paused` 가 한 화면 | 카드마다 상태 낱말과 `aria-hidden="true"` 글리프가 둘 다 있고, `held` 카드는 CPU 최댓값 %를 말하며, `paused` 면 모든 카드에 `일시정지` 가 있다 | 웹 단위 · 브라우저 | PR3 |
| WB21 | 두 렌더 사이에 `build-01` 이 `server.workers[]` 에서 빠진다(삭제 · 잊힘) | 다음 렌더에서 보드에 `build-01` 카드와 「삭제 중」 글이 0이다 | 웹 단위 · 브라우저 | PR3 |
| WB22 | 폭 320 · 390 · 720 · 721 · 960 · 1280 · 1920, 가로 844×390, 1280 에서 200% 확대(CSS 640), 한국어 · 영어. 워커 8대 · 도는 잡 6 · 대기 50 · 긴 이름 · 끊긴 워커 1 | 모든 조합에서 `OVERFLOW_JS` 의 넘침이 0이고 보드 카드끼리 겹침이 0이며 요약 세 칸의 높이가 0보다 크고, 720 이하(320 · 390 · 720 · 640)에서는 카드가 접힌 머리 한 줄이고 721 이상에서는 펼쳐져 있다 | 브라우저(`c.viewport`) | PR3 |
| WB23 | (a) 390×844 모바일 뷰포트 (b) 1280 에서 `c.call("Emulation.setTouchEmulationEnabled", …)` 뒤 — 시험이 먼저 `matchMedia("(pointer: coarse)").matches` 가 참인지 단언한다 (c) 1280 마우스(fine). 보드의 누를 수 있는 것: 접힌 카드의 펼침 버튼, 펼친 카드의 `#id` 버튼 | (a) · (b) 에서 각각 44×44 CSS px 이상 · 이웃 간격 8px 이상, (c) 에서 24×24 이상이고, 접힌 카드 머리 줄에 `#id` 버튼이 0개이며, hover 로만 되는 기능이 0이다 | 브라우저 | PR3 |
| WB24 | 키보드만(Tab · Shift+Tab · Enter · Space · Esc)으로 고르기 → 요약 → 보드 → 큐. 그리고 #812 가 「내 작업」과 보드에 함께 있을 때 보드의 `#812` 에 초점을 둔 채 SSE 갱신 · 재조회 셋 | Tab 순서가 DOM 순서이고, 조작이 모두 `button` · `a` · `summary` 이며, 카드 접근 이름에 워커 이름 · 상태 낱말 · 도는 작업 수가 있고, `aria-live="polite"` 는 워커 끊김 · 복구 알림 한 곳뿐이며, 갱신 뒤 `document.activeElement` 가 여전히 보드의 그 버튼(`[data-board-goto="812"]`)이다 | 브라우저(`c.call("Accessibility.getFullAXTree")`) | PR3 |
| WB25 | `prefers-color-scheme` dark · light 에뮬(`c.emulate_media`, `matchMedia` 로 되물음) | 두 모드에서 보드 · 고르기 줄의 글자 대비가 4.5:1 이상이고 상태 글리프 색이 3:1 이상이다(`getComputedStyle` 색의 상대 휘도, 바탕은 카드 `--surface`). 카드 테두리는 재지 않는다(U13) | 브라우저 | PR3 |
| WB26 | `prefers-reduced-motion` reduce · no-preference | reduce 에서 보드 · 요약 아래 도는 애니메이션이 0이고(`getAnimations()`), no-preference 에서 새 움직임은 `transform` · `opacity` 만, 150ms 이하, 등장 애니메이션 0이다 | 브라우저 | PR3 |
| WB27 | 1초 틱 둘 · 재조회 · SSE 로 값만 바뀐다(busy↔idle, 잡 시작 · 끝, 카드 · 레인 수 그대로, 긴 글) | layout-shift 합이 0.001 이하이고 요약 칸 · 보드 카드 · 큐 머리의 `top` · 높이 변화가 1px 이하다 | 브라우저(PerformanceObserver) | PR3 |
| WB28 | 워커 이름 64자 둘(공통 접두사 55자 + `-07` / `-08`) · 한글 이름 · 40자 넘는 요청자, 한↔영 전환 | 두 카드 이름의 끝 토막이 보여 서로 다르고 전문은 `title` 에 있으며, 전환 뒤 이름 · `#id` · 프리셋은 바이트 그대로이고 영어 화면의 고정 문구에 한글이 0이며 새 문구가 ko · en 에 다 있다 | 웹 단위(`tests/web/i18n.test.js`) · 브라우저 | PR3 |
| WB29 | 원격 워커 0 · 레인 1 · 토큰 `alice`(내 잡 3)의 오늘 fixture 를 고름 `local` 로, 그리고 모름으로 먹인다 | 머리 필 · `[data-host-name]` · 요약 세 칸 · 큐 표 · 호스트 절 · 최근 완료의 DOM 이 기준 커밋 276b2355 와 같고(`[data-host-lab]` 에 `data-owner` 가 없다), 고르기 줄 `[data-here-line]` 이 `hidden` 이다 | 브라우저 · 웹 단위 | PR2 |
| WB30 | 새 서버의 `/api/status` · `rcm top --json` · `/api/whoami` 와 소비자(`rcm doctor` · Python 워커 · `rcmw` · `client.whoami` · `rcm top` · `rcm worker --check`) | 기존 키의 삭제 · 의미 변경이 0이고 `schema_version` 1 · `/api/status` 키 집합이 기준 커밋과 같으며, whoami `name` · `admin` · `kind` 값 · 타입과 소비자의 종료 코드 · 출력이 같고 DB `user_version` 이 27 이다 | 단위 · e2e(진짜 생산자 → 진짜 소비자, `tests/test_whoami_computer_m12.py` 안) | PR1 |
| WB31 | client 토큰 `build-01-client` 와 worker 토큰 `build-01` 이 둘 다 `paired_host: build-01`, `build-01` 등록됨. `build-01-client` 로 whoami | `computer` 가 `{"label": "build-01", "local": false, "workers": ["build-01"]}` 이다 | 단위(`core/computer.py` · 서버) | PR1 |
| WB32 | `host_key` 가 다른 워커 토큰 둘이 같은 `paired_host: mac`(호스트 이름이 같은 두 컴퓨터)이고 client 토큰도 `paired_host: mac` | 그 client 의 whoami `computer` 가 `null` 이다 | 단위 | PR1 |
| WB33 | whoami 가 `computer` 를 만들다 예외(`list_tokens` 가 DB 오류) | 응답이 200 이고 `name` · `admin` · `kind` 가 있으며 `computer` 가 `null` 이다 | 단위(서버) | PR1 |
| WB34 | 메인에서 짝지은 client 토큰(`paired_host` = 서버 호스트 이름 첫 조각을 `clean_pair_label` 한 값)으로 whoami | `computer.local` 이 `true` 이다 | 단위 | PR1 |
| WB35 | 고르기 대화상자에서 `build-01` 을 고르고 새로 고친 뒤, 「전체 보기」를 고른다 | 새로 고친 뒤 이름표가 `build-01` 이고(`rcm.computer = worker:build-01`), 「전체 보기」 뒤에는 이름표가 `main-01` 과 「서버」 표지이며 `rcm.computer = none` 이다 | 브라우저 | PR2 |
| WB36 | 고름 = `worker:old-01` 인데 상태 문서에 `old-01` 이 없다 | 「고른 컴퓨터(old-01)가 지금 목록에 없습니다」와 서버 기준 숫자(이름표 `main-01`)가 있고 `rcm.computer` 는 `worker:old-01` 그대로다 | 웹 단위 · 브라우저 | PR2 |
| WB37 | 토큰 없음, 고름 = `worker:build-01`, #812 가 `build-01` 에서 돎 | 「내 작업」에 #812 줄과 「이 컴퓨터에서 도는 중」 표지, 꼬리 「토큰을 넣으면 내가 낸 작업도 보입니다」가 있고 `토큰을 넣으면 내 작업이 표시됩니다` 는 없다 | 웹 단위 · 브라우저 | PR2 |
| WB38 | 고르기 · 토큰 입력 · whoami 를 거친 뒤 localStorage · 주소창 · DOM 을 훑는다 | `rcm.computer` 값이 `local` · `none` · `worker:<이름>` 중 하나이고, 주소창에 토큰 · 컴퓨터 값이 0이며, DOM · `title` · `aria-label` 에 토큰 원문이 0이다 | 브라우저 | PR2 |
| WB39 | (a) 390×844 모바일 뷰포트 (b) 1280 에서 터치 흉내(`matchMedia("(pointer: coarse)")` 참을 먼저 단언) 에서 「바꾸기」 버튼 · 대화상자 선택지 · 「다른 컴퓨터 N건」 버튼, 그리고 Esc 로 닫기 | 각각 44×44 CSS px 이상 · 간격 8px 이상이고, Esc 뒤 `rcm.computer` 가 그대로이며 초점이 「바꾸기」 버튼(`#computer-btn`)에 있다 | 브라우저 | PR2 |
| WB40 | 원격 워커가 0 인 서버 | `#board` 가 `hidden` 이고 높이가 0이며 보드 문구가 DOM 에 0이다 | 웹 단위 · 브라우저 | PR3 |
| WB41 | 같은 브라우저의 두 탭, 한 탭에서 컴퓨터를 `build-01` 로 바꾼다 | 다른 탭의 이름표가 다음 렌더에 `build-01` 이 된다(`storage` 이벤트) | 브라우저 | PR2 |
| WB42 | 다중 머신, 고름 = `worker:build-01`, `build-01` 표본이 2초 전. 갱신을 멈추고(`#live-btn`) 1초 틱 셋을 기다린다. 영어 · 한국어 | 세 틱 뒤에도 `[data-host-lab]` 글에 `build-01` 이 있고 나이 숫자가 2 이상 늘었으며(영어 「sampled Ns ago」), 모름 상태면 「main-01 (server)」 · 「main-01(서버)」가 틱 뒤에도 있다 | 브라우저 · 웹 단위(`hostLabText`) | PR2 |
| WB43 | 다중 머신(워커 둘, `build-01` 레인 하나 `busy · job_id 812`)에서 모든 풀의 `queue: null` + `queue_error`(큐 조회 실패) | 워커 절 머리가 「큐를 읽지 못함」이고, 카드 둘과 `#812` 레인 줄이 있으며, 「맡은 대기: 알 수 없음」 · 「공용 대기: 알 수 없음」 · 「큐를 읽지 못해 대기를 셀 수 없습니다」가 있고, `맡은 대기 없음` · `공용 대기 없음` · `대기 없음` · `대기 0` 글이 0이다 | 웹 단위(`boardModel`) · 브라우저 | PR3 |
| WB44 | 다중 머신, 고름 = `worker:build-01`, 모든 풀 `queue: null`. 토큰 없음 · 토큰 `alice` 둘 다 | 「내 작업」 칸이 둘 다 `알 수 없음` 이고 「토큰을 넣으면 내가 낸 작업도 보입니다」 · 「이 컴퓨터는 확인할 작업이 없습니다」 · 「확인이 필요한 작업이 없습니다」 글이 0이다 | 웹 단위(`hereYours` · `hereNeedsLook`) | PR2 |
| WB45 | 다중 머신 서버에서 `#/store` → `#/nearby` → `#/` 로 옮긴다. 그리고 원격 워커가 0 인 서버에서 같은 순서 | 다중 머신: 스토어 · 근처 기기 탭에서 `#board` 가 `hidden` 이고 큐 탭으로 돌아오면 보인다. 단일 머신: 세 탭 모두에서 `#board` 가 `hidden` 이다 | 브라우저 | PR3 |
| WB46 | 토큰 `build-01-client`(whoami `computer.workers = ["build-01"]`)로 「기준: build-01」인 화면에서 (a) 「토큰 잊기」 (b) 다음 whoami 가 401 (c) 다른 탭이 `rcm.token` 을 지움 (d) whoami 네트워크 오류. 고름 없음, 페이지 주소 루프백 아님 | 네 경우 모두 다음 렌더의 이름표가 `build-01` 이 아니라 `main-01(서버)` 이고 고르기 줄이 「기준: main-01(서버)」다 | 웹 단위(whoami 대역) · 브라우저 | PR2 |
| WB47 | whoami `computer = {"label": "old-pc", "local": false, "workers": ["old-01"]}` 인데 상태 문서에 `old-01` 이 없다. 페이지 주소 (a) 루프백 아님 (b) `127.0.0.1` | (a) 이름표가 `main-01(서버)` 이고 (b) 이름표가 `main-01`(「서버」 표지 없음, `how` = 주소)이며, 둘 다 `old-01` · `old-pc` 숫자를 그리지 않는다 | 웹 단위(`hereComputer`) | PR2 |
| WB48 | 토큰 `build-01-client` 로 연 화면, 처음에는 whoami `computer = null`(그 컴퓨터의 워커가 아직 없음). 다음 상태 문서에 원격 워커 `build-01` 이 새로 나타나고 그 뒤 whoami 는 `workers: ["build-01"]` 을 준다 | whoami 가 한 번 더 불리고(대역의 호출 수 2), 그 뒤 렌더의 이름표가 `build-01` 이며, 워커 집합이 같은 상태 문서가 더 와도 whoami 호출 수는 2 그대로다 | 웹 단위(whoami 대역) · 브라우저 | PR2 |

Excluded (rare): 서버 정지 + 워커 8대 down + 폰 가로 + 200% + 다크가 한꺼번에 · ① · 축마다 행이 있다(WB20 · WB22 · WB25)

Excluded (rare): 같은 이름의 워커 토큰을 두 컴퓨터가 동시에 써서 표본이 번갈아 덮인다 · ① · 설정 오류와 동시 heartbeat 의 겹침, M5t-b 세션 펜싱(결정 255)이 옛 세션을 끊는다 · CHANGELOG 「same name」 3건은 보관함 · 버전 초안 건이고 워커 건 0, `git log --grep` 0

Excluded (rare): 브라우저 시계가 30초 넘게 어긋난 채 끊김 유예 잡의 경과가 오른다 · ① · `clock` 칩과 유예 규칙이 따로 있다 · reports 「skew」 1건(`docs/acceptance/reports/2026-09-06-plan-J-M.md`, 시계 칩 수용 검사 — 이 겹침 아님)

Excluded (rare): 서브에서 SSH 터널로 `localhost:8787` 을 열어 페이지 주소 규칙이 메인으로 잘못 읽는다 · ① · 터널 + 고르기를 하지 않음, 고르기가 이기고 이름표가 주인을 말한다 · 「tunnel」 0건

Excluded (rare): 로컬 레인 0 인 메인에 같은 컴퓨터 워커가 함께 있어 「같은 컴퓨터」 표지를 못 단다(로컬 `host_key` 가 상태 문서에 없다, F6) · ① · 표시만 두 컴퓨터로 나뉘고 숫자 주인은 이름표가 말한다 · 「host_key」 이력 16건은 M5n 설계 · 고침이고 이 표시 건 0

작성자의 제외 줄 「Q3-B 의 IPv6 임시 주소」는 버린 안(주소 맞추기)에 딸린 것이라 해당하지 않는다.

Live lane: 없음. 조건 2(되돌릴 수 없는 결과 · HIGH 1 · 2)를 만족하는 행이 없다. 화면 표시만 바뀌고 작업, DB, 토큰을 바꾸지 않는다. PR1 의 whoami 실패는 WB33 단위 시험이 잠근다. 작성자가 후보로 낸 WB9 와 WB22 는 pytest(e2e · CDP)로 잠긴다. P4 실기는 `live-verify` 가 정한다. 웹 화면 PR 이라 PR2 와 PR3 에는 실기가 있다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

| 이름 | 바꾸는 것 | 빨개질 행 | PR |
|---|---|---|---|
| `whoami-computer-ambiguous-picks-first` | `core/computer.py` 에서 `host_key` 가 여럿이면 null 로 하는 검사를 없앤다 | WB32 | PR1 |
| `whoami-computer-error-propagates` | whoami 분기의 `try` 를 없앤다 | WB33 | PR1 |
| `whoami-computer-local-ignored` | `local` 을 늘 `false` 로 | WB34 | PR1 |
| `here-host-falls-back-to-main` | `hereSample` 이 컴퓨터 표본이 없을 때 `pools[0].hosts[0]` 을 쓴다 | WB5 | PR2 |
| `here-host-null-reads-as-no-sample` | 그 풀 `hosts` 가 null 일 때 「측정값 없음」으로 | WB6 | PR2 |
| `here-verdict-key-name-only` | `pressureOf` 열쇠에서 `source` 를 뺀다 | WB11 | PR2 |
| `here-needs-look-all-clear-with-others` | 이 컴퓨터 · 공통 0 이면 다른 컴퓨터 줄이 있어도 서버 전체 긍정 문구 | WB13 | PR2 |
| `here-yours-counts-twice` | 합집합에서 같은 잡을 거르지 않는다 | WB14 | PR2 |
| `here-picked-loses-to-token` | 고름과 토큰의 순서를 바꾼다 | WB4 | PR2 |
| `board-unattributed-dropped` | 붙일 곳 없는 도는 잡을 버린다 | WB7 | PR3 |
| `board-grace-row-ticks` | 끊김 유예 줄에 `data-tick` 을 단다 | WB9 | PR3 |
| `board-designated-on-every-card` | 맡은 대기에서 `target_worker` 비교를 뺀다 | WB17 | PR3 |
| `board-capable-on-worker-card` | eligible 인 `capable` 잡을 후보 카드의 맡은 대기에 넣는다 | WB18 | PR3 |
| `here-host-label-tick-drops-owner` | `tickTexts` 의 `"pressure"` 갈래가 `data-owner` 를 넘기지 않는다(오늘 문구로 덮는다) | WB42 | PR2 |
| `here-computer-kept-after-token-forget` | 「토큰 잊기」에서 `state.meComputer` 를 지우지 않는다 | WB46 | PR2 |
| `board-queue-null-reads-empty` | `boardModel` 이 `queueOf` 의 `undefined` 를 빈 목록으로 읽는다 | WB43 | PR3 |
| `board-visible-on-other-views` | `renderBoardVisibility` 에서 `state.view !== "queue"` 조건을 뺀다 | WB45 | PR3 |
| `board-focus-uses-data-goto` | 보드 `#id` 버튼을 `data-board-goto` 대신 `data-goto` 로 그린다 | WB24 | PR3 |
| `board-waiting-catch-all-dropped` | 4.9 표의 마지막 줄(그 밖 전부 → 공용 대기)을 「`placement === "pool"` 일 때만」으로 좁힌다 | WB19 | PR3 |

이 이름들은 `scripts/mutcheck.py` 에 없다(`grep` 0건). 2판에서 더한 여섯도 확인했다. 패턴 줄은 P2 가 `# mutcheck: <이름>` 표식과 함께 정한다.

### 7.3 고치지 않고 초록이어야 하는 기존 시험

- 웹 단위: `tests/web/summary.test.js` · `host_hysteresis.test.js` · `workers.test.js` · `pools.test.js` · `hosts_pools.test.js` · `lanes_zero.test.js` · `unreachable_m5tb.test.js` · `i18n.test.js`. `i18n.test.js` 는 두 가지를 본다. 키 집합이 두 언어에서 같아야 한다(:27-32). 모든 키를 고정 인자 표로 불렀을 때 `undefined` 와 `NaN` 이 없어야 한다(:56-92). 새 문구는 §4.14 의 인자 아홉만 쓰므로 이 시험은 고치지 않고 초록이다(F43).
- 브라우저: `tests/test_web_layout.py` · `tests/test_web_layout_queue_edges.py` · `tests/test_web_layout_host_edges.py` · `tests/test_web_layout_m5n.py` · `tests/test_web_browser.py` · `tests/test_web_readability_r1.py` · `tests/test_web_readability_r2.py`.
- 서버: whoami 대역을 쓰는 시험(F37)과 `tests/test_status_schema.py`. 키 집합은 그대로다.

브라우저 시험 가운데 원격 워커가 없는 fixture 는 §4.2 에 따라 DOM 이 같다. 원격 워커가 있는 fixture(`test_web_layout_m5n.py` 류)는 워커 절이 새로 생겨 그 아래가 내려간다. 단언이 절대 위치에 의존하면 P2 가 그 단언만 결정 657 에 맞게 고치고 PR 본문에 적는다. 이 부분은 재지 않았다. 시험을 돌려 보지 않았다(§9 R8).

이름을 집어 지키는 단언이 둘 있다(F38 · F44). 둘 다 고치지 않고 초록이어야 한다.

- `tests/test_web_browser.py::test_remote_worker_sample_is_a_host_card_and_recent_has_no_pool_host_header`(:777-887): 원격 워커 `build-02` 가 있어 워커 절이 생기는 fixture 다. 이 시험은 `#queue` 밖의 `.pool-h` 가 0 이라고 단언한다(:882). 워커 절은 `.board-*` 만 쓴다. `body.innerText` 에 `NO HOST SAMPLE` · `NO WORKERS` · `undefined` · `NaN` 이 없다는 단언도 있다(:886-887). 워커 절의 영어 문구는 그 낱말을 쓰지 않고(§4.14) 이 fixture 에는 표본이 있다. `#host` 절의 카드 단언(:873-879)은 워커 절과 무관하다(`#host .hostcard`).
- `tests/test_web_browser.py::test_the_host_summary_counts_the_age_of_its_sample_every_second`(:1288-1308): 원격 워커가 없는 fixture 라 오늘의 문구 그대로다. 다중 머신이어도 영어 `here.host_sampled` 가 「sampled Ns ago」로 끝나서 정규식이 맞는다(§4.3).

## 8. 개인정보 점검

이 마일스톤은 1.0.0 묶음의 main 릴리스로 끝난다. 다른 레포에서 가져온 내용은 없다.

- 명세, 시험, 문서, 스크린샷에는 `main-01` · `build-01` · `linux-01` · `main-01-w` · `build-01-client` · `alice` · `bob` 이라는 이름만 쓴다. 운영의 기기 이름과 프리셋 이름은 쓰지 않는다. 시나리오 작성자의 표에 있던 운영 이름은 바꿨다(§12).
- whoami 의 `computer` 는 그 토큰의 주인에게 자기 `paired_host` 와 이미 공개된 워커 이름만 준다(WB15).
- 스크린샷(`docs/images/ui/web-board.png`)은 테스트 서버에서 찍는다.
- dev 에서 main 으로 가는 PR 의 점검은 메인 세션의 절차대로 한다. 레포 밖 패턴 파일, 비밀 검사, 커밋 이메일을 본다.

## 9. 위험

| # | 위험 | 막는 것 |
|---|---|---|
| R1 | 다른 컴퓨터의 숫자를 「이 컴퓨터」 것으로 보인다(오늘의 결함, F1) | 숫자마다 주인 이름표(WB3), 이름표가 1초 틱에도 남는다(F38 · 결정 669 · WB42, 변이 `here-host-label-tick-drops-owner`), 컴퓨터 표본이 없으면 메인으로 채우지 않는다(WB5 · WB6, 변이 `here-host-falls-back-to-main`), 토큰이 바뀌면 그 토큰의 컴퓨터를 버린다(결정 674 · WB46) |
| R2 | 컴퓨터를 잘못 안다(같은 호스트 이름 · 터널) | 모호하면 `null`(WB32), 고르기가 이긴다(WB4), 이름표가 주인을 말한다 |
| R3 | 단일 머신 화면이 바뀐다 | 4.2 · WB29 · WB40 |
| R4 | 아무도 안 가져간 잡을 워커가 가져간 것처럼 보인다 | 지정 잡만 카드에(WB17 · WB18, 변이 둘) |
| R5 | 도는 잡이 보드에서 사라진다 | 「어느 워커인지 모름」 줄과 항등식(WB7 · WB19) |
| R6 | 갱신 때 화면이 뛴다 | 카드 줄 수 고정 · 바닥 줄 상주(4.11, WB27) |
| R7 | whoami 가 깨져 워커가 시작하지 못한다(F14) | 실패 → `computer: null` · 200(WB33), 키 더하기만(WB30) |
| R8 | 원격 워커가 있는 기존 브라우저 시험이 보드 때문에 위치가 바뀌어 빨개진다 | 측정하지 않았다. P2 가 PR3 에서 `tests/test_web_layout_m5n.py` 등을 먼저 돌려 바뀌는 단언을 PR 본문에 적는다(§7.3) |
| R9 | 다른 세션(M5z)과 같은 파일에서 부딪친다 | 구역 표(§5.3) · 나중 PR 이 dev 를 받는다 |
| R10 | 폰에서 워커가 많으면 큐가 아래로 밀린다 | 720 이하 카드 한 줄 접힘(4.7) |
| R11 | 「내 작업」 뜻이 바뀌어 토큰 주인이 헷갈린다 | 줄마다 표지(4.4), 큐 표 강조는 토큰 기준 그대로, `rcm jobs --mine` 그대로 |
| R12 | 큐를 못 읽는데 보드가 「맡은 대기 없음」 · 0 을 그린다(fail-open, PLAN.md:535 · :540) | 결정 670 · WB43 · WB44, 변이 `board-queue-null-reads-empty` |
| R13 | 워커 절이 스토어 · 근처 기기 탭에 남거나 단일 머신 서버에서 드러난다 | `renderBoardVisibility`(결정 671) · WB45, 변이 `board-visible-on-other-views` |
| R14 | 갱신 뒤 초점이 보드에서 요약의 같은 번호로 뛴다 | `data-board-goto` · `focusKey` 끝에 더하기(결정 672) · WB24, 변이 `board-focus-uses-data-goto` |
| R15 | 대기 잡 하나가 보드에서 빠지거나 두 번 센다 | 4.9 의 첫 일치 순서와 마지막 「그 밖 전부」 줄 · WB19, 변이 `board-waiting-catch-all-dropped` |
| R16 | M7 PR5 와 같은 카드 코드를 동시에 고쳐 부딪친다 | §5.3 의 M7 열 — M12 PR3 먼저, M7 PR5 가 그 위에 |
| R17 | 터치 흉내가 하네스에서 켜지지 않아 coarse 시험이 거짓으로 초록이다 | 시험이 먼저 `matchMedia("(pointer: coarse)")` 참을 단언(WB23 · WB39), 큰 표적 규칙은 720 이하에도 걸려 폭만으로 시험된다(결정 662) |

## 10. 요청서에 돌려줄 것

돌려줄 것은 없다. 이 요청은 오너의 말이고 요청 문서가 따로 없다.

## 11. 결정 표

「오너 확인」 칸의 ⛔ 는 오너의 답이 있어야 머지하는 결정이고 결정 페이지의 질문(Q)으로 묻는다. 「추천」은 이 명세가 머지되면 확정되는 결정이다. 「확정」은 오너의 말에 근거가 있는 결정이다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 650 | 범위 · 다른 묶음 | M12 = 요구 13 · 14. M7 의 예상 배치(`expected_lane` · `placement_choice`)를 보드에 그리는 일은 M7 명세 · M7 PR5 몫이고 M12 PR3 머지 뒤에 머지한다. M12 는 그 필드를 미리 읽지 않는다(§5.3). M5z 와 겹치지 않는다(663) | 추천(묶음은 메인 세션 2026-12-03) | — |
| 651 | 이 브라우저의 컴퓨터를 아는 길 | 고름(`rcm.computer`, 고르기 대화상자) > whoami `computer`(`workers[]` 가운데 상태 문서에 있는 첫 이름. 하나도 없으면 이 길은 답이 없어 다음으로) > 페이지 주소가 루프백이면 메인 > 모름(서버 기준 + 이름표 + 고르기 안내). 고르기 줄은 `#summary` 의 첫 줄(`#computer-btn` 고정). 버린 안: 주소(IP) 맞추기 · 워커 HTTP 리스너 · `/api/status` 의 보는 사람별 키 · URL 파라미터 · `workers.host_name` | ⛔ Q1 | 모를 때는 서버 기준(D3) |
| 652 | whoami `computer` | `null` 또는 `{label, local, workers[]}`. `paired_host` 가 같은 worker 토큰 + 같은 `host_key` 로 찾는다. 워커 토큰은 자기 `host_key`. 서로 다른 `host_key` 가 걸리면 null. 만들다 실패하면 null 이고 whoami 는 200. 다른 토큰의 `paired_host` · client 이름은 싣지 않는다 | 추천(Q1 의 「토큰」 길을 고르면) | 계약 더하기(D7) |
| 653 | 다중 머신일 때만 | 원격 워커가 하나라도 있을 때만 고르기 · 컴퓨터 기준 요약 · 워커 절. 아니면 오늘 화면 | ⛔ Q5 | 컴퓨터 하나면 바꾸지 않는다(D2) |
| 654 | 호스트 부하 | 메인 = 서버 샘플러 표본(같은 컴퓨터 워커가 있어도). 원격 컴퓨터 = 그 워커 표본 중 가장 새 것. 없으면 「측정값 없음」, 그 풀 hosts 가 null 이면 「읽지 못함」 — 메인 숫자로 채우지 않는다. 모름 · 전체 보기 · client 만 · 사라진 고름 = 서버 표본 + 「서버」 표지. 이력 열쇠 `source:name` | 추천 | 목업 항목 25 의 데이터 `hosts[0]` 을 뒤집는다(D6) |
| 655 | 내 작업 | 토큰의 잡 ∪ 이 컴퓨터에서 도는 잡 ∪ 이 컴퓨터를 지정한 대기, 한 번씩, 줄마다 표지. 토큰 없이 컴퓨터를 알면 컴퓨터 줄 + 안내. `rcm jobs --mine` · 큐 표 강조는 그대로 | ⛔ Q2 | PLAN.md:119 · :520 의 「요청자 · 합류자」를 다중 머신 화면에서 넓힌다(D4) |
| 656 | 확인이 필요한 작업 | 줄 목록은 그대로. 이 컴퓨터 + 공통 먼저, 다른 컴퓨터 줄은 「다른 컴퓨터 N건」으로 접는다(숨기지 않음). 서버 전체 긍정 문구는 모든 줄 0 일 때만 | ⛔ Q3 | 서버 전체 목록의 배치를 바꾼다(D5) |
| 657 | 워커 절 — 자리 · 단위 · 카드 | 요약 아래 · 큐 위 새 절(`hidden` 으로 시작). 카드 = 워커(로컬 레인은 카드 하나), 풀 머리 줄(카드나 공용 대기가 있는 풀마다) · 바닥 줄, 같은 컴퓨터 표지, 카드 줄 수 고정, 721 이상 그리드 `minmax(min(100%, 280px), 1fr)` 펼침 · 720 이하 한 줄 접힘(이름 · 상태 · 「도는 R · 맡은 K」 · 펼침 버튼, `#id` 는 펼친 몸통에만, `rcm.board`), 클래스 `board-*`. 버린 안: 컴퓨터별 카드 · 큐 표에 워커 열 · 머리 필 대체 | 추천 | — |
| 658 | 도는 작업 붙이기 | 레인 `job_id` → 원격 `ran_on` → 로컬 `ran_on`(이름 충돌 없을 때) → 「어느 워커인지 모름」. 큐에 없는 레인 잡은 `#id` 만. 카드 합 + 모름 = 큐 머리 running. 워커 목록을 못 읽으면 띠. 큐를 못 읽으면 레인의 `#job_id` 만(670) | 추천 | — |
| 659 | 맡은 대기 | 카드에는 지정 잡만. 대기 행마다 위에서부터 첫 일치 하나: `target_worker` → 그 카드(없는 워커면 「모름」) · `capable` + `no_capable_machine` → 「실행할 머신 없음」 · 그 밖의 `capable` → 「어느 머신이든(후보 k대, 잘렸으면 「이상」)」 · 나머지 전부 → 풀 머리 줄 공용 대기. 한 잡은 보드에서 한 번, 합 = 큐 머리 대기. M7 이후 「예상 대기」는 M7 PR5 몫 | ⛔ Q4 | 요구 14 「대기맡고있는지」를 지정 잡으로 좁힌다(D1) |
| 660 | 화면 규칙 | §4.10: 조사한 11개 레포의 별 수 · 라이선스 표(별 많은 순, 2026-12-03 `gh api`)와 U1~U18(출처 레포 이름만, 문구 복사 없음). 쓰지 않는 지침과 까닭, 라이선스 문장(규칙을 가져온 여덟 레포 — MIT 여섯 · Apache-2.0 둘)도 거기. 카드 테두리는 3:1 을 재지 않는다(U13) | 추천 | — |
| 661 | 갱신 · 흔들림 | 한 렌더에 같이, 순서 고정, 카드 줄 수 = 1 + 1 + 레인 + 1, 바닥 줄 상주, 등장 애니메이션 없음, 끊김 유예는 세지 않음 | 추천 | — |
| 662 | 터치 표적 | 새 조작(바꾸기 · 대화상자 선택지 · 「다른 컴퓨터 N건」 · 카드 펼침 · 보드의 `#id`)만 `(pointer: coarse), (max-width: 720px)` 에서 44×44 · 간격 8px, 그 밖 24×24. 기존 24px(폰 32px)은 그대로(PLAN.md:528). coarse 시험은 `matchMedia` 로 켜졌는지 먼저 확인 | 추천 | — |
| 663 | M5z 와 만나는 자리 | 빈 풀 한 줄(513) 그대로. 보드가 대체하지 않는다. 지워진 워커는 다음 상태 문서에서 카드가 사라질 뿐 | 추천(513 은 확정, `docs/m5z-workplan.md:907`) | — |
| 664 | 얼리는 계약 | §4.13 표: `/api/status` · DB · 워커 프로토콜 · CLI · 종료 코드 · 설정 그대로, whoami 키 하나 | 추천 | — |
| 665 | PR 분할 · 레인 | PR1 whoami · PR2 요약을 물결 1 에서 함께, PR3 워커 절은 PR2 머지 뒤 물결 2(PR2 의 모형 · 열쇠 · 이름표 함수를 쓴다). 머지 PR1 · PR2 → PR3 → M7 PR5. 셋 다 full 추천(§5.2 이유) | ⛔ 레인 | — |
| 666 | 목업 | PR0 이 `docs/wireframes/web-queue.html` 에 1-b 화면 · 항목 36~38 · 23~25 의 데이터 주 · 변형 넷을 더한다(메인 세션이 쓴다) | 추천 | — |
| 667 | 상태 문서에 없는 상태 | 「업데이트 중」 · 「삭제 중」 · 「재시작 중」을 그리지 않는다(AGENTS.md:17) | 추천 | — |
| 668 | 로컬 샘플러 실패 때의 서버 동작 | `server.py:3877` 그대로(기본 풀 hosts 전체 null + `hosts_error`, PLAN.md:465 의 null + `*_error` 규칙). 페이지가 「읽지 못함」이라 말한다. 버린 안: 원격 표본만 남기기 — 「목록 + 오류」라는 새 모양이 옛 `rcm top` · 옛 화면에서 워커 숫자를 메인 것으로 보이게 한다 | 추천 | 작성자 WB6 의 「status 에 표본이 남아 있다」를 버린다(§12) |
| 669 | 이름표와 1초 틱 | 주인 이름은 `[data-host-lab]` 의 `data-owner` 속성. 글은 `hostLabText(ageText, owner, lang)` 하나가 만들고 렌더와 `tickTexts` 의 `"pressure"` 갈래가 같이 부른다. 단일 머신이면 `data-owner` 없음 → 오늘 글 그대로. 버린 안: 이름을 자식 노드로(틱이 덮는다) · 값 칸으로 옮기기 | 추천 | — |
| 670 | 큐를 못 읽을 때의 워커 절과 요약 | `queueOf` 가 `undefined` 면 카드는 레인 상태와 `#job_id` 만, 맡은 대기 · 공용 대기는 「알 수 없음」, 바닥 줄은 「큐를 읽지 못해 대기를 셀 수 없습니다」, 머리는 「큐를 읽지 못함」. 0 · 「없음」을 그리지 않는다. 「내 작업」은 토큰이 없어도 「알 수 없음」(PLAN.md:535 · :540) | 추천 | — |
| 671 | 탭 전환 때 워커 절 | `renderBoardVisibility()` 가 `state.view === "queue"` 이고 다중 머신일 때만 보인다. `showView` 는 그 함수를 부르고 하드코딩 목록에 `#board` 를 넣지 않는다(머신 절과 같은 꼴) | 추천 | — |
| 672 | 갱신 뒤 초점 | 보드 `#id` 는 `data-board-goto`(문서에서 하나), 펼침은 `data-board-toggle`, 요약의 접힘은 `data-other-computers`, 고르기는 `#computer-btn`. 셋을 `focusKey` 목록 끝과 클릭 위임 선택자에 더한다(기존 순서 그대로). 대화상자 목록은 열 때 한 번 그린다 | 추천 | — |
| 673 | 새 화면 문구 | §4.14 표(한 · 영). 키 앞머리 `here.` · `board.`, 인자는 `tests/web/i18n.test.js:56-92` 의 표에 있는 아홉만, 영어에 「no host sample」 · 「no workers」를 쓰지 않는다 | 추천 | — |
| 674 | 토큰이 바뀔 때의 컴퓨터 | `state.meComputer` 는 `state.me` 를 쓰고 지우는 다섯 곳에서 같이 바뀐다(네트워크 오류면 null). 원격 워커 이름 집합이 바뀌고 토큰이 있으면 `refreshComputer()` 가 whoami 를 한 번 더 부른다 | 추천(Q1 의 「토큰」 길을 고르면) | — |

### 결정 페이지에 올릴 질문

오너에게 묻는 것은 질문 다섯과 레인이다. 아직 답을 받지 않았다. 「기본값(추천)」 칸은 이 계획이 권하는 값이다.

| Q | 질문(짧게) | 고를 것 | 기본값(추천) | 고르면 생기는 것 |
|---|---|---|---|---|
| Q1 | 이 브라우저가 어느 컴퓨터인지 어떻게 알까요? | (a) 화면에서 고르기만 (b) 고르기 + 짝지은 토큰 + localhost 로 연 화면은 메인 (c) 자동만 | (b) — 한 번 고르면 기억하고, 토큰을 넣은 컴퓨터는 고르지 않아도 맞는다. 모르면 서버 값에 이름표를 단다 | (a) PR1 이 빠진다. (c) 짝짓지 않은 워커 컴퓨터는 영영 못 찾는다 |
| Q2 | 「내 작업」에 무엇을 넣을까요? | (a) 지금처럼 내 토큰이 낸 · 합류한 작업 (b) + 이 컴퓨터에서 도는 작업 · 이 컴퓨터를 지정한 작업(줄마다 표지) | (b) — 서브 컴퓨터에서 켠 사람이 가장 궁금한 것이 「내 컴퓨터가 지금 뭘 하나」라서 | (a) 요약의 「내 작업」은 컴퓨터를 따르지 않는다 |
| Q3 | 「확인이 필요한 작업」은? | (a) 지금처럼 서버 전체 (b) 이 컴퓨터 · 모두의 일 먼저, 다른 컴퓨터 것은 「다른 컴퓨터 N건」으로 접기 (c) 이 컴퓨터 것만 | (b) — 홀드 · 맞는 머신 없음 · 일시정지는 어디서든 보여야 하고 아무것도 숨기지 않는다 | (c) 다른 컴퓨터의 막힌 작업을 아무도 못 볼 수 있다 |
| Q4 | 워커 카드의 「맡은 대기」는? | (a) 그 워커를 지정한 작업만, 나머지는 풀 줄 · 아래 줄에서 개수로 (b) 그 워커가 받을 수 있는 대기도 카드마다 「후보」로 | (a) — rcm 은 워커가 비는 순간 가져가는 방식이라 그 전에는 주인이 없다. M7 이 예상 배치를 내면 카드에 「예상 대기」가 생긴다 | (b) 한 작업이 여러 카드에 나온다 |
| Q5 | 원격 워커가 없는 서버(컴퓨터 하나)도 화면을 바꿀까요? | (a) 바꾸지 않는다 (b) 워커 절 카드 한 장과 컴퓨터 기준 표시를 늘 | (a) — 컴퓨터가 하나면 「각 컴퓨터」가 없고 폰 화면만 길어진다 | (b) 가장 흔한 설정의 화면이 바뀐다(WB29 를 고쳐 써야 한다) |
| 레인 | PR1 · PR2 · PR3 의 레인 | full · short | 셋 다 full — PR1 은 whoami 본문(전송 형식)과 토큰 정보, PR2 · PR3 은 웹 화면 | short 면 실기 · 엣지 점검 · 엣지 고침을 건너뛴다 |

## 12. 격리 반박에서 바뀐 것

### 12.1 1라운드

1라운드는 2026-12-03 에 검증자 A 와 B 가 head `c91a8b0` 을 읽고 냈다. 둘은 서로의 표를 보지 않았다. 결과는 A 가 HIGH 0 · MED 6 · LOW 6 · 모름 1 이고 B 가 HIGH 3 · MED 10 · LOW 1 · 모름 2 다. 두 표의 모든 행을 아래에 한 줄씩 적는다. 한쪽만 낸 지적도 센다. 「등급」은 낸 쪽의 등급이다. 둘이 같은 것을 다른 등급으로 냈으면 높은 쪽을 따른다. 근거로 적은 `파일:줄` 은 이 판이 기준 커밋 276b2355 에서 다시 확인했다.

| 지적 | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|
| B1 · A1(같은 지적) | HIGH(B) · MED(A) | §4.3 이 `[data-host-lab]` 에 주인 이름을 넣지만 1초 틱이 그 글을 `summary.host_sampled`(`age` 만)로 덮는다(F38: app.js:4587-4590 · :5495, i18n.js:282 · :1657). WB1 · WB3 · WB12 가 1초 뒤 빨개진다 | 이름은 `data-owner` 속성, 글은 `hostLabText` 하나가 렌더 · 틱 둘 다에서 만든다. 새 키 `here.host_sampled` · `here.host_of`. WB42 · 변이 `here-host-label-tick-drops-owner` · §5.2 PR2 shared 에 `tickTexts` 한 줄 | 669 |
| B2 | HIGH | 큐 조회 실패(`queue: null`)일 때 보드 규칙이 없어 「맡은 대기 없음」 · 합 0 을 그린다(F39: server.py:3870-3872 · :3884-3885, app.js:453-462 · :831-833) — PLAN.md:535 · :540 위반 | 큐를 못 읽으면 카드는 레인과 `#job_id` 만, 대기 칸은 「알 수 없음」, 바닥 줄은 `board.queue_unknown`, 항등식 생략. 「내 작업」도 토큰 없이 「알 수 없음」. WB43 · WB44 · 변이 `board-queue-null-reads-empty` · R12 | 670 |
| B3 | HIGH | `showView` 가 하드코딩 목록으로 큐 절들을 숨기는데(F40: app.js:6025-6039) `#board` 를 다루지 않는다 — 스토어 · 근처 기기 탭에 남는다. 목록에 넣으면 단일 머신 서버에서도 드러난다 | `renderBoardVisibility()`(머신 절의 `renderMachinesVisibility` app.js:5180-5188 과 같은 꼴), `showView` 가 부르고 목록에는 넣지 않는다. 고르기 줄은 `#summary` 안이라 같이 숨는다. WB45 · 변이 `board-visible-on-other-views` · R13 | 671 |
| B4 · A3(같은 지적) | MED | §4.9 표가 (a) `uploading` · `placement_detail` 빈 `capable` 행 (b) eligible 0 · `check_failed` · `check_pending` 의 `capable` 행을 어디에도 넣지 않고 (c) `target_worker` + `no_capable_machine` 을 두 번 맞추며 (d) 후보 수가 8 에서 잘린다(F48) | 위에서부터 첫 일치 하나, 마지막 줄 「그 밖 전부 → 공용 대기」. `capable` 은 사유와 무관하게 「어느 머신이든」(단 `no_capable_machine` 은 앞 줄). 잘렸으면 「후보 k대 이상」. 공용 대기 머리 줄은 워커 없는 풀에도. WB18 (d) · WB19 다시 씀 · 변이 `board-waiting-catch-all-dropped` · R15 | 659(⛔ Q4 그대로) |
| B5 | MED | 보드 `#id` 가 `data-goto` 를 쓰면 `focusKey`(app.js:5531-5537)가 문서 첫 `[data-goto="N"]` 로 초점을 돌려 요약으로 뛴다. M5z PR3 도 그 목록을 고치는데 §5.3 에 없다 | 보드는 `data-board-goto` · `data-board-toggle`, 요약은 `data-other-computers`, 고르기는 `#computer-btn`. `focusKey` 목록 · 클릭 위임 선택자 끝에 더한다. §5.3 에 `focusKey` 목록(M5z PR3 와 공유) · 클릭 위임 줄. WB24 에 같은 번호 두 곳 · 변이 `board-focus-uses-data-goto` · R14 | 672 |
| B6 | MED | whoami `computer` 를 `state.me` 옆에 두는데 `state.me` 를 지우는 다섯 곳(F42: app.js:4332-4337 · :4347 · :4351-4356 · :4380-4382 · :4389-4390)을 말하지 않는다 — 앞 토큰의 컴퓨터가 남는다 | 4.1.2: `state.meComputer` 는 그 다섯 곳에서 같이(네트워크 오류면 null). WB46 · 변이 `here-computer-kept-after-token-forget` | 674 |
| B7 | MED | 새 함수형 키의 인자가 `tests/web/i18n.test.js:56-92` 의 고정 인자 표에 없으면 그 시험이 빨개지는데 §7.3 은 키 짝만 말한다 | 4.14: 인자는 그 표의 아홉 이름만. §7.3 에 적음 | 673 |
| B8 | MED | 원격 워커가 있는 기존 브라우저 시험이 `#queue` 밖 `.pool-h` 0 과 `NO HOST SAMPLE` · `NO WORKERS` · `undefined` · `NaN` 없음을 단언한다(F44: tests/test_web_browser.py:777-887) — §7.3 에 없다 | 보드 클래스는 `board-*` 만(4.7), 영어 문구에 그 낱말 없음(4.14). §7.3 에 그 시험과 1초 틱 시험(:1288-1308)을 이름으로 적음 | 657 · 673 |
| B9 · A 모름(같은 축) | MED | 하네스에 `pointer: coarse` 흉내가 없다(F45). A 는 WB12 의 두 맥락을 확인하지 못했다고 적었다 | 큰 표적 규칙을 `(pointer: coarse), (max-width: 720px)` 에 걸어 390 뷰포트만으로 시험. coarse 는 `c.call("Emulation.setTouchEmulationEnabled")` 뒤 `matchMedia` 참을 먼저 단언(거짓이면 실패, P2 가 질문으로 멈춤). WB12 는 `Chrome` 둘 · 프로필 폴더 둘(localStorage 가 따로 — B 가 확인). §7.1 머리에 하네스 줄 · R17 | 662 |
| B10 | MED | WB25 가 카드 테두리 3:1 을 요구하는데 `--line` 은 1.35 · 1.38 이다(M2) — U12 와 부딪친다 | 테두리는 재지 않는다(카드는 안의 글로 알아본다, 테두리는 장식). 글자 4.5:1 · 상태 글리프 3:1 만. U12 · U13 문장 고침, WB25 다시 씀 | 660 |
| B11 | MED | §4.7 「720 이상 펼침 · 720 미만 접힘」이 기존 CSS(정확히 720 은 폰 쪽, F47: style.css:660 · :164)와 1px 어긋난다 | 「720 이하 접힘 · 721 이상 펼침」. WB22 에 721 을 더하고 접힘 여부를 단언 | 657 |
| B12 · A4(같은 지적) | MED | 「재료에 없음」 셋: (a) 토큰의 첫 워커가 상태 문서에 없을 때 (b) 카드 `minmax` 값 (c) 새 문구의 영어 | (a) `workers[]` 를 앞에서부터 보고 상태 문서에 있는 첫 이름. 하나도 없으면 토큰 길은 답이 없어 주소 · 모름으로(4.1, WB47). (b) `minmax(min(100%, 280px), 1fr)`(4.7). (c) §4.14 의 한 · 영 표 | 651 · 657 · 673 |
| B13 · A5(같은 지적) | MED | §5.3 에 M7 웹 PR 의 열과 순서가 없다 — 같은 `app.js` · `style.css` · `i18n.js` 를 고친다 | §5.3 에 M7 PR5 열, 순서 M12 PR3 → M7 PR5(메인 세션 2026-12-03). M7 의 필드 `expected_lane` · `placement_choice`(F49, M7 명세는 읽지 않았다). 4.9 끝에 M7 이 지킬 조건 · R16 | 650 |
| B14 | LOW | 접힌 카드의 한 줄 말줄임과 44px `#id` 버튼 여럿이 320 폭에서 함께 설 수 없다 | 접힌 머리 줄은 이름 · 상태 · 「도는 R · 맡은 K」 · 펼침 버튼 하나. `#id` 는 펼친 몸통에만. WB23 에 「접힌 줄의 `#id` 0개」 | 657 |
| A2 | MED | §4.10 의 라이선스 문장이 U 규칙의 출처가 아닌 vercel-labs/agent-skills 를 말하고, 「star 많은순」의 근거(별 수 · 조회 날짜)가 명세에 없다 | §4.10 에 11개 레포의 별 · 라이선스 · 쓸모 · U 출처 표(2026-12-03 `gh api`, `P1-1-research.md` 나.절 그대로, 메인 세션 지시). 라이선스 문장은 규칙을 가져온 여덟 레포(MIT 여섯 · Apache-2.0 둘)에 맞춤. agent-skills 는 출처로 쓰지 않는다고 적음 | 660 |
| A6 | MED | PR3 이 PR2 에 기대지 않는다는데 WB24 의 Tab 순서가 고르기(PR2)에서 시작하고 「같은 컴퓨터」 칩이 PR2 의 `computerList` 를 쓴다 | PR3 은 PR2 머지 뒤 물결 2. §2 의 「PR3 이 PR2 에 기대지 않게」 문장을 지움. §5.2 · §6 고침 | 665(⛔ 레인 — 분할 줄도 같은 행) |
| A7 | LOW | WB1 의 e2e 가 PR2 인데 PR2 가 e2e 파일을 갖지 않는다. WB30 의 e2e 가 PR1 의 유일한 시험 파일에 있다고 적혀 있지 않다 | WB1 의 e2e 는 `tests/test_web_browser_computer.py`(진짜 서버의 heartbeat 경로, tests/test_web_browser.py:777-821 의 꼴), WB30 의 e2e 는 `tests/test_whoami_computer_m12.py` 안이라고 §5.2 · §7.1 에 적음 | — |
| A8 | LOW | §8 은 운영 기기 이름을 쓰지 않는다는데 §12 가 그 이름 셋을 적는다(이미 PLAN.md · docs/usage.md 에 있지만 글이 스스로 어긋난다) | §12.2 의 「전체」 · WB6 행에서 이름을 빼고 「작성자 표의 운영 기기 이름」으로 | — |
| A9 | LOW | 새 문구의 키 앞머리가 정해지지 않았다. `workers.` 는 이미 쓰인다(i18n.js:1587-1589 · :2933-2935) | `here.` · `board.`(i18n.js 에 0건, §4.14) | 673 |
| A10 | LOW | whoami `computer` 를 페이지를 열 때 한 번만 읽는다 — 그 뒤 짝지은 워커가 새로 고침 전까지 안 보인다 | 원격 워커 이름 집합이 바뀌면 `refreshComputer()` 가 whoami 를 한 번 더(4.1.2, WB48) | 674 |
| A11 | LOW | §5.3 「함수가 겹치지 않는다」 — PR1 과 M5z 는 같은 `_route`(server.py:6139) 안에 분기를 더한다 | 「같은 `_route` 안이지만 분기가 멀다(:6164 와 :6231)」로 고침 | — |
| A12 | LOW | §1.4 Q7 행이 `docs/m5n-workplan.md:317-318` 을 샘플러 근거로 인용하지만 그 줄은 「로컬 레인과 워커가 같은 호스트」만 말한다 | 샘플러 근거는 PLAN.md:70 · :241, m5n 은 :316-317 로 고치고 「같은 호스트 설정이 실제로 있다」의 근거로만 | — |
| A 의 「storage 리스너는 :4391-4392」(본문 안의 지적) | — | F30 이 app.js:4389 를 인용 | 고치지 않는다: :4389 가 `window.addEventListener("storage", …)` 줄이고 토큰 분기가 :4390 이다(기준 커밋에서 확인). F30 에 두 줄을 다 적었다 | — |
| B 의 「F15 는 operating.md 를 인용 — 코드는 doctor.py:1399」(본문 안의 지적) | — | F15 의 자리가 문서뿐 | F15 에 `doctor.py:1399` · `:1305-1321`(`Shape` 은 쓰는 키만 본다)을 더함 | — |
| B 모름 「m5n-workplan.md:266-296 · :317-318 을 열지 못함」 | — | — | :266-296 은 D1 · F19 의 근거로 그대로. :317-318 은 A12 로 고침 | — |

### 12.2 1판이 시나리오 작성자의 표에서 바꾼 것

아래 표는 1판이 시나리오 작성자의 표(`P1-1-scenarios.md`)에서 바꾼 것이다.

| 작성자 행 | 바꾼 것 | 까닭 |
|---|---|---|
| 전체 | 작성자 표에 있던 운영 기기 이름 셋을 `main-01` · `build-01` · `main-01-w` 로 | 공개 레포 규칙(in file §3) |
| WB1 | 「기기 인식은 Q1 · Q3 이 정한 입력」 → 고름 `worker:build-01` | 기본값으로 구체화 |
| WB4(undecided) | 우선순위 한 행(WB4) + WB31~WB36 으로 | Q1 기본값으로 구체화. 4×4 칸 전부는 우선순위와 각 길의 행이 덮는다 |
| WB6 | 「status 에 그 워커 표본이 남아 있다」(서버 변경) 를 버리고 페이지가 「읽지 못함」이라 말하는 행으로 | 결정 668 — PLAN.md:465 의 null + `*_error` 규칙과 옛 클라이언트. 전체 샘플러 실패는 CHANGELOG · 이력에 보고 0건 |
| WB8 | (c) `[]` 를 뺐다 | 결정 653 으로 원격 워커가 없으면 보드를 그리지 않는다 — WB40 이 덮는다 |
| WB10 | 「어느 표본을 쓰는지는 Q7」 → 로컬 표본 12% | 결정 654(PLAN.md:70 · :241) |
| WB14(undecided) | Q2 기본값의 구체 행 + 토큰 없는 경우 WB37 | Q2 기본값 |
| WB15 | 페이지 쪽 (b) 를 WB38 로 나눴다. (b) 의 「토큰 없는 화면은 로그를 부르지 않는다」는 기존 규칙(PLAN.md:523)이고 M12 가 바꾸지 않아 뺐다 | 한 행 한 PR |
| WB16 | 「워커 0」을 WB40 으로 | 결정 653 |
| WB19 | 「대기 20건 접힘 · N개 더 보기」를 뺐다 | 큐 표의 기존 동작(목업 4절 「정렬·많은 잡」, `docs/wireframes/web-queue.html:653`)이고 보드는 대기를 하나씩 나열하지 않는다(4.9). 항등식만 남겼다 |
| WB21 | M5z 줄과 「정확히 한 곳」을 뺐다 | 결정 663(513 그대로). 머리 필도 이름을 이미 보인다 |
| WB23 | Q8 의존을 결정 662 로, 고르기 조작은 WB39 로 | RESOLVED PLAN.md:528 |
| WB24 | 순서에 「고르기」를 더했다 | 결정 651 의 새 조작 |
| WB29 | 보드 부재를 WB40 으로 | 한 행 한 PR |
| 질문 11개 | §1.4 표 | 다섯 + 레인만 오너에게 |
| Live lane 후보 WB9 · WB22 | 표시하지 않았다 | `edge-scope.md` 「Live lane」 조건 2 를 만족하지 않는다 |

## 13. 구현하며 바뀐 것
