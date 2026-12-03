# M9 작업 명세: 첫 설치가 메인 · 메인 교체

> 이 문서는 M9 의 작업 명세 3판(2판에 오너의 플러그 앤 플레이 원칙과 답을 반영)이다. 1판은 커밋 `e749d38eeb28e2af7cb8e6f1e3bc10250dc9941f`(초안 PR #363)이고 2판은 1판에서 격리 검증 1라운드의 지적을 고친 판이다. 3판은 격리 반박이 아니라 오너의 말로 바뀐 판이며 2판의 고침은 하나도 되돌리지 않았다. 판마다 바뀐 것은 §12 에 적었다. M9 는 rcm 1.0.0 을 이루는 묶음 가운데 하나이고 오너의 요구 2 하나를 덮는다(§1). 오너에게 물을 것은 없다. 2판이 물었던 Q1~Q6 과 레인은 오너의 답과 「진행해」로 확정됐고 새 ⛔ 도 없다(§11). §11 에서 「추천」이라고 적은 결정은 오너가 승인한 원칙에 따라 이 계획이 정한 값이다.
>
> 출처는 오너가 2026-12-03 에 한 첫 지시의 요구 2 다. 글자 그대로 옮긴다.
>
> 「2. 해당 와이파이망에 최초로 설치한 컴퓨터가 메인워커가 되며, 나중에 서브워커들이 붙어도 서브워커가 메인워커로 변경할 수 있도록 한다」
>
> 같은 지시는 요구 열둘을 적은 뒤 아래 두 문장으로 끝난다. 이것도 글자 그대로다.
>
> 「내 요구사항들을 정리했어 이걸 바탕으로 어떻게 개발해야하는지, 지금 이 프로젝트에 어떻게 개발이 되어있는지 분석해서 dev에 현재 영향주지않는ㄴ선에서 다른 브랜치 워크트리들 최대한 활용해서 작업해서 완성할 수 있도록 해줘」
>
> 「이게 1.0.0으로 할 수 있도록 하려고 해」
>
> 요구 5 의 괄호 안은 설치할 때의 자동 검색을 말한다. 그 일은 M8 의 몫이지만 판정에 쓰는 입력이 이 명세와 같아서 함께 옮긴다.
>
> 「(메인워커에서는 새로고침 같은걸로 검색할 수 있도록 하고, 서브워커에서는 메인워커를 찾는건 보통 rcm 처음 설치할때이므로 그때 자동으로 검색하는 시스템을 만들도록 한다. 마치 아이폰이나 맥에서 처음 설정할때 와이파이 찾듯이 구성하면 될듯)」
>
> 3판을 만든 것은 같은 날 오후에 오너가 한 말이다. 오너는 결정 페이지에 답하다가 일곱 개에 답하고 멈춘 뒤 아래처럼 말했다. 글자 그대로 옮긴다.
>
> 「아니 유저개입이 왜이리 많이하는걸 원하는거야? 추천이 죄다 유저가 직접하길 원하는내용이네? 결정페이지 답하는중인데 유저개입이 왜이리 심하도록 하는거야」
>
> 「대답하는거 7까지했는데 다시 유저가 이해를 굳이 많이하지않고 알아서 다 할 수 있는 플러그앤플레이를 만들려고하는거야 뭐 서브에 이 명령어치고~ 이거맞추고 이게 아니야」
>
> 메인 세션은 이 말에서 읽은 원칙과 값의 표를 오너에게 보이고 「이대로」 확인을 청했다. 오너는 아래처럼 답했다. 이것도 글자 그대로다.
>
> 「1. 설치할때 누르는거니까 어쩔수없는거 당연히 알아 / 2. 좋아 그건 당연히 해야할거같긴해 보안때문에 / 그리고 진행해」
>
> 이 답의 「1」은 사람 손이 남는 곳 가운데 설치할 때의 관리자 암호와 macOS 의 Local Network 허용 창을 가리킨다. 「2」는 메인 화면에서 새 기기를 승인하는 한 번을 가리킨다. 「진행해」로 표의 값이 승인됐다.
>
> 오너가 결정 페이지에 남긴 답 가운데 M9 의 것은 셋이다. M9-1 「메인이 안 보일 때」에는 「(b) 묻지 않고 메인이 된다」를 골랐다. M9-2 「메인 교체를 어디서 시작」에는 「(b) 지금 메인의 웹 화면에서 서브를 골라 버튼을 누른다」를 고르고 메모 「아니 유저개입이 왜이리 많이하는걸 원하는거야? 추천이 죄다 유저가 직접하길 원하는내용이네?」를 남겼다. M9-3 「교체 뒤 옛 메인」에는 「(b) 저절로 새 메인의 서브가 된다」를 골랐다.
>
> 결정 번호는 580 부터 599 까지 스무 개를 모두 쓴다. 남은 번호가 없어서 3판도 새 번호를 쓰지 않고 있는 번호의 내용을 고쳤다. 시나리오 접두어는 `HO` 이고 이 접두어를 쓰는 기존 시험은 0건이다.
>
> 기준 커밋은 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 다. origin/dev 이다. 이 문서에 적은 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 `setup.py` · `core/setup.py` 처럼 적기도 한다. 형제 명세는 아직 머지되지 않은 1판을 읽었다. M8 은 `origin/docs/m8-one-step-install-workplan` 의 `491666a7`, M10 은 `origin/docs/m10-leave-and-auto-ssh-workplan` 의 `fcfdf730`, M12 는 `origin/docs/m12-per-worker-queue-board-workplan` 의 `c91a8b0b` 다. 이 셋의 줄 번호는 그 커밋의 `docs/m<n>-workplan.md` 줄이다.
>
> 이 문서에서 「메인(메인워커)」은 코디네이터다. `coordinator-worker` 역할로 도는 `rcm serve` 를 가리킨다. 「서브(서브워커)」는 원격 워커(`rcm worker`)다. A 는 지금의 메인이고 B 는 메인이 될 서브다. 「버튼」은 웹 화면의 단추다.

## 0. 한 줄

이 계획은 같은 망에 처음 설치한 컴퓨터를 묻지 않고 메인으로 만든다. 그리고 메인의 웹 화면에서 버튼으로 서브를 메인으로 바꾸게 한다. 메인이 바뀌면 옛 메인은 저절로 새 메인의 서브가 되고 다른 기기는 저절로 새 메인을 따라간다.

**첫 설치.** `rcm setup` 을 역할 없이 실행하면 setup 은 같은 망에서 메인을 찾는다. M8 의 설치 프로그램이 부르는 길도 여기에 든다. 메인이 0대면 묻지 않고 메인(`coordinator-worker`)이 된다. bind 는 `0.0.0.0` 이고 광고를 켜며 질문은 0개다. 1대 이상이면 M8 의 서브 길로 간다. 찾기가 막혔거나 WSL 안이면 「없다」고 말할 수 없으므로 그때만 사람에게 묻는다(결정 581 · 582 · 583).

**나중에 보인 다른 메인.** 광고하는 메인은 60초마다 망을 찾는다. 다른 메인이 보이면 웹 맨 위에 경고와 버튼 「이 메인을 <다른 메인> 에 합치기」 하나를 보인다. 누르면 이 메인은 새 잡을 받지 않고 남은 잡을 다 돌린 뒤 다른 메인의 서브로 붙는다. 이때 승인 코드를 한 번 친다(결정 584).

**교체.** 메인의 웹 「근처 기기」 탭의 기기 줄에서 「메인으로 바꾸기」를 누른다. 서브는 heartbeat 로 「네가 뽑혔다」를 받아 스스로 점검하고 답한다. 서버는 기기로 연결하지 않는다는 결정 404 는 그대로다. 대화상자가 옮길 것, 크기, 새 메인에서 돌 수 없는 프리셋을 보이고 「바꾸기 시작」 한 번으로 끝까지 간다(결정 586).

**옮기는 것.** 전부 옮긴다. DB, 잡 로그, 대기와 예약 잡의 입력, 남은 산출물, 보관함, 서버가 내주는 워커 바이너리, 서버 설정, `pair.key`, 릴리스 비밀 폴더, 저장소 자격이다. `pair.key` 와 비밀과 자격은 대상 기기의 비밀로 봉한 상자에 담는다(§4.4). 큰 것은 메인이 일하는 동안 먼저 복사하고 잡을 멈춘 뒤에는 바뀐 것만 옮긴다(결정 593).

**끝.** 옛 메인은 일회용 비밀로 「내려갔다」를 증명하고 저절로 새 메인의 서브가 된다. 서브, 클라이언트, 브라우저는 옛 메인의 알림(`to_url`)이나 같은 신원 증명으로 저절로 따라간다(결정 591 · 592 · 596).

DB 판(v27)은 그대로다. `/api/status` 의 `schema_version`(1)과 워커 프로토콜(2)은 키를 더하기만 하고 번호는 그대로다. mDNS TXT 도 그대로다.

사람 손이 남는 곳은 §1.6 의 표에 모았다. 설치 때의 관리자 암호, macOS 의 Local Network 창, 새 기기 승인 한 번, 되돌릴 수 없는 일의 확인 한 번, 그리고 rcm 이 증명할 수 없는 드문 경우다.

## 1. 출처와 오너 결정

M9 는 1.0.0 의 묶음 가운데 하나다. 메인 세션이 2026-12-03 에 오너의 요구를 아래처럼 나눴다. 이 명세가 다른 묶음을 가리킬 때는 이 표의 코드를 쓴다. 요구 13 · 14 는 같은 날 오너가 더한 지시 둘이다. 「누가」 칸의 「이 세션」은 이 표를 정한 메인 세션이다.

| 코드 | 덮는 요구 | 접두어 | 결정 번호 | 누가 |
|---|---|---|---|---|
| M8 한 번 설치 | 1 · 5(설치 중 메인 찾아 고르기) · 10 · 11 의 남은 것 | IN | 550~579 | 이 세션 |
| M9 첫 설치가 메인 · 메인 교체 | 2 | HO | 580~599 | 이 세션 |
| M10 서브 쪽 끊기 · SSH 자동 | 7 · 9 | LV | 600~629 | 이 세션 |
| M11 통과한 일 · 캐시 공유 | 12 | SH | 630~649 | 이 세션 |
| M12 컴퓨터별 요약 · 워커별 큐 화면 | 13 · 14 | WB | 650~679 | 이 세션 |
| M7 스스로 나누는 배치 | 3 · 6 | PK | 520~545 | 이 세션(다른 세션에서 넘겨받음) |
| M5z 연결된 기기 · 삭제 | 8 | DV | 500~517 | 다른 세션(명세 머지됨, 구현 그쪽) |
| M5y 네이티브 Windows | 1 의 Windows | — | 4xx | 또 다른 세션(명세 머지됨) |

### 1.1 원하는 것

요구 2 를 둘로 나눴다. 첫 설치가 메인이 되는 것(①)과 서브가 메인으로 바뀌는 것(②)이다. ②′ 와 ②″ 는 요청에 없는 것이다. 표에서 「확정」은 오너가 결정 페이지에서 답했거나 「진행해」로 승인한 값이다. 「확정」 뒤에 붙은 Q 번호는 2판이 오너에게 물었던 질문의 번호이고 §11.1 에 풀어 두었다.

| 원하는 것 | 요청이 말하는 것 | 이 계획이 정하는 것 |
|---|---|---|
| ① 첫 설치가 메인 | 「해당 와이파이망에 최초로 설치한 컴퓨터가 메인워커가 되며」 | 찾기가 0대 · 오류 없음이면 **묻지 않고 메인**(581, 확정 Q1 (b)). 막힘 · WSL 은 「없다」를 말할 수 없어 그때만 묻는다(582). 쓰기 직전 다시 찾고, 나중에 다른 메인이 보이면 경고와 합치기 버튼(584) |
| ② 서브가 메인으로 | 「나중에 서브워커들이 붙어도 서브워커가 메인워커로 변경할 수 있도록 한다」 | 메인의 웹에서 서브를 골라 버튼(586, 확정 Q2 (b)). 서브는 heartbeat 로 받아 스스로. 옛 메인은 저절로 새 메인의 서브(592, 확정 M9-3 (b)) |
| ②′ 교체 뒤 다른 기기 | 요청에 없음 | 서브 · 클라이언트 · 브라우저가 저절로 따라간다(596, 확정 「진행해」) |
| ②″ 메인이 죽었을 때 | 요청에 없음 | 확정 Q4 (a) 그대로: 새 명령 없음 · 문서 길 · 같은 신원 시작 검사(598). 「백업에서 올리기」 검토 결과는 §1.4 |

### 1.2 이미 확정된 것

아래 결정은 이미 확정됐고 이 계획은 그대로 따른다.

- 결정 289(`docs/m5tc-workplan.md:1329`)는 「DB 와 키를 함께 두 살아 있는 코디네이터에 복원하는 것은 지원하지 않」는다고 정했다. 그래서 교체는 한 번에 한 대만 살아 있게 만든다(결정 590 · 598).
- 결정 306(`docs/m5tc-workplan.md:1346`)에 따라 `pair.key` 가 없고 짝 토큰이 살아 있으면 서버는 기동을 거절한다.
- 결정 309 · 310(`docs/m5tc-workplan.md:1349-1350`)에 따라 3xx 응답을 따르지 않는다. 다시 찾기는 hello 가 `ok` 인 후보가 정확히 하나일 때만 옮긴다. 결정 596 의 mDNS 길은 이 두 규칙을 그대로 따른다.
- 결정 404(`docs/m5w-workplan.md:725`)에 따라 서버는 기기로 연결하지 않는다. 3판도 이 결정을 지킨다. 교체는 서브가 heartbeat 로 받고 서브가 당긴다. 서버에서 서버로 가는 연결도 없다. B 의 서버는 A 에 묻지 않는다(§4.6).
- 결정 448(`docs/m5y-workplan.md:1204`)에 따라 Windows 에서는 코디네이터 명령을 전부 거절한다(결정 585).
- 결정 34(`PLAN.md:689`)에 따라 mDNS TXT 는 `v` · `name` · `lanes` 만 싣는다.
- 결정 255(`docs/m5t-workplan.md:1044`)의 워커 세션 펜싱은 서버 둘을 막지 않는다(§3 F27).
- PLAN 의 「fail-open 금지」(`PLAN.md:531-543`)에 따라 막힘을 0대로 읽지 않는다(결정 582).
- 오너의 답(2026-12-03). 결정 페이지의 M9-1 (b), M9-2 (b), M9-3 (b) 와, 「진행해」로 승인한 값의 표 가운데 M9 의 넷과 「전체 · 만드는 방식」이다. 승인한 값은 이렇다. 교체 때 옮길 것은 「전부(대기 · 예약 잡의 소스, 남은 산출물, 보관함, 릴리스 비밀 폴더는 신원 키처럼 봉해서). 새 메인에서 사람이 다시 넣을 것이 없게」다. 교체 뒤 서브 · 클라이언트는 「저절로 새 메인을 따라간다」. 서버 신원 키는 「자동으로 넘긴다(짝지은 기기의 비밀로 봉해서)」. 교체의 시작과 옛 메인은 「메인 웹의 버튼(오너의 답). 옛 메인은 저절로 서브가 된다(오너의 답)」다. 만드는 방식은 「꼼꼼한 길(조건에 안 걸리는 둘만 짧은 길)」이다. 결정마다 붙인 오너의 말은 §11 에 있다.
- 오너의 원칙 다섯(2026-12-03). 메인 세션이 오너의 말에서 읽었고 오너가 「진행해」로 승인했다.
  - 원칙 1 「설치하면 알아서 된다.」 기본값은 켜짐 · 자동이다. 「기존 설치의 동작은 운영자가 켜기 전까지 바뀌지 않는다」는 앞선 지시는 거둔다. 대신 「올릴 때 기존 설치가 깨지지 않는다」는 호환은 그대로 지킨다.
  - 원칙 2 「설치는 관리자 암호를 한 번 묻고 나머지를 스스로 한다」.
  - 원칙 3 「서브에서는 명령을 치지 않는다.」 승인, 메인 교체, 기기 삭제, 끊기는 화면에서 누른다. CLI 는 같은 일을 하는 뒷길로 남긴다.
  - 원칙 4 「사람에게 남기는 것」은 되돌릴 수 없는 일의 확인 한 번, 운영체제가 강제로 띄우는 창(macOS Local Network), 새 기기의 승인 한 번이다.
  - 원칙 5 「안전은 사용자에게 일을 시키지 않는 방식으로 지킨다」. 거짓 통과, 두 메인, 비밀 노출, 잡 유실을 막는 장치는 그대로 두되 그것을 사람의 손 단계로 만들지 않는다.

### 1.3 뒤집거나 좁히는 기존 결정

이번 요구가 기존 결정을 뒤집을 때는 어느 결정을 왜 뒤집는지 명세에 적기로 했다. 아래 표가 그 목록이다. 3판은 2판이 스스로 정한 결정 넷(586 · 592 · 593 · 588)과 앞선 지시 하나도 뒤집거나 바꾸므로 그것도 같은 표에 적었다. §11 의 결정 표에도 같은 표시를 했다.

| 기존 | 어디 | 이 계획 | 왜 |
|---|---|---|---|
| 「대화형 `rcm setup` 의 질문 문장은 바꾸지 않는다」 | `docs/m5w-workplan.md:96` | **뒤집음**: 역할 없는 setup 이 먼저 찾고, 0대면 질문 없이 메인(581) | 요구 2 · 5, 오너 답 Q1 (b) |
| 결정 241 의 bind 추천 「Tailscale 추천(고르면 `advertise = false`)」 | `docs/m5t-workplan.md:1034`, `core/setup.py:271-279` | **좁힘**: 자동 메인 길은 `0.0.0.0` + 광고 켬(583) | Tailscale bind 는 광고를 꺼서 다음 설치가 이 메인을 못 찾는다 |
| 결정 241 「등록 · 시작은 안 하고 명령만」 | `docs/m5t-workplan.md:1034`, `core/setup.py:573` | **뒤집음(교체 · 합치기에서)**: 교체가 B 의 서버 서비스를 올리고 워커 서비스를 내리며, A · 합친 메인의 워커 서비스를 올리고 서버 서비스를 끈다(595). 등록 함수는 M8 PR3 의 것(M8 결정 559 도 241 을 뒤집는다) | 오너 원칙 1 · 3 |
| 「A fixed `server = "http://…"` or `--server` is never looked up」 · 결정 285 「조용한 재발견 없음」 | `docs/configuration.md:1518`, `docs/m5tc-workplan.md:1325` | **뒤집음**: 교체 때 옛 메인이 알리는 `to_url` 로 모든 기기가 옮긴다(짝지은 기기는 같은 신원 증명 뒤). 짝지은 Python 기기는 알림을 놓쳤을 때 mDNS 로 다시 찾는다(596). 옮긴 주소는 `server-moved.json` 에 두고 설정 파일은 고치지 않는다 | 확정 「교체 뒤 서브 · 클라이언트: 저절로 새 메인을 따라간다」 |
| 결정 289 「…지원하지 않」음(문서로만) | `docs/operating.md:1631-1634` | **좁힘 + 강제**: 교체만 키를 옮긴다. 광고하는 서버는 같은 신원 서버가 망에 있으면 시작 거절, 실행 중에 보이면 스스로 멈춤(598) | 같은 잡을 두 번 돌린다(되돌릴 수 없음) |
| M5t-c 신원 모델: K 로 `pair.key` 를 알 수 없다 | `src/remote_ci_monitor/core/pairing.py:102-104`, `docs/m5tc-workplan.md:510-529` | **바꿈(교체에서만)**: A 의 관리자가 버튼으로 시작한 교체의 대상 기기는 자기 워커 토큰과 K 로 `pair.key` 상자를 받는다(590) | 확정 「서버 신원 키: 자동으로 넘긴다(짝지은 기기의 비밀로 봉해서)」. 2판보다 좁다: 2판은 「K + admin 토큰」이면 누구나 시작할 수 있었다. 3판은 A 의 관리자가 시작해야 하고 그 교체의 대상 토큰만 받는다 |
| 결정 280 「토큰은 사람이 연 창에서만」 | `docs/m5tc-workplan.md:1320` | **좁게 뒤집음**: 교체 봉인 때 A 가 **자기 자신의 워커 토큰 하나**를 만든다. 합치기에서는 뒤집지 않는다(승인 코드) | 확정 M9-3 (b). 교체 승인 한 번(대화상자의 「바꾸기 시작」)을 「사람이 연 창」으로 본다. 그 밖의 토큰 발급 길은 그대로 |
| **결정 586(2판 자기 결정)** 「B 에서 `rcm become-coordinator` + A 의 admin 토큰」 | 2판 §11 | **뒤집음**: 메인 웹 버튼. `rcm become-coordinator` 는 같은 API 를 부르는 뒷길 | 확정 Q2 (b) |
| **결정 592(2판)** 「옛 메인을 서브로 붙이는 것은 사람이(280)」 | 2판 §11 | **뒤집음**: 저절로 서브 | 확정 M9-3 (b) |
| **결정 593(2판)** 「보관함 · 비밀 · 자격 · 워커 바이너리는 안 옮김」 | 2판 §11 | **뒤집음**: 전부 옮김 | 확정 「교체 때 옮길 것: 전부」 |
| **결정 588(2판)** 「`rcm run` 은 409 `handing_over` → 2」 | 2판 §4.3 2 | **바꿈**: `rcm run` 은 거절로 끝내지 않고 기다렸다 따라간다 | 원칙 1 · 5. 교체 중 게이트를 다시 치게 하지 않는다 |
| P1-1 in 파일 §3 「기존 설치의 동작은 운영자가 켜기 전까지 바뀌지 않는다」 | `P1-1-in.md` §3 | **거둠**(오너 원칙 1) | M9 는 설정 키를 더하지 않는다. 호환(올릴 때 기존 설치가 깨지지 않음)은 지킨다: 교체를 시작하지 않은 설치에서 바뀌는 것은 첫 setup(역할 없음)과 망 찾기 경고뿐 |

### 1.4 이 계획이 하지 않는 것

- 설치 프로그램, 서비스 등록 함수, 관리자 암호, 도구 설치는 M8 이 한다. M9 는 M8 PR3 의 등록 함수를 부른다.
- 서브 길은 M8 이 한다(요구 5). 찾은 메인을 고르는 일과 그 메인에 짝짓는 일이다. M9 는 「0대면 메인」 갈래만 맡는다.
- 서브 쪽 끊기와 SSH 는 M10, 부하 분배는 M7, 캐시 공유는 M11, 컴퓨터별 요약과 워커 보드는 M12, 기기 목록과 삭제는 M5z 의 일이다.
- 자동 선출(합의 프로토콜)은 하지 않는다. 결정 584 의 쓰기 직전 찾기와 합치기 버튼으로 푼다.
- 「백업에서 올리기」는 1.0.0 에 넣지 않는다(결정 580, 추천). 오너가 검토를 청한 것이고 검토한 결과는 셋이다. 첫째로 메인이 죽었을 때 서브는 「죽음」과 「망이 끊김」을 구분할 수 없다. 그래서 자동으로 올리면 메인이 둘이 된다(결정 289). 둘째로 지금 서브가 가진 백업이 없다. 백업은 사람이 만든 파일이고 그 경로를 사람이 대야 한다. 화면에 버튼을 두어도 그 파일을 고르는 손일은 남는다. 셋째로 설치 순서(M8)에서 백업 폴더를 받게 하면 M8 의 플래그가 는다. 남는 길은 문서 «When the coordinator is gone» 과 같은 신원 검사(결정 598)다. 나중에 할 수 있는 길도 적어 둔다. 메인이 짝지은 서브에 봉한 백업을 주기적으로 보내 두는 길이다. 사람이 「메인이 죽었다」를 한 번 확인하면 그 서브가 올라온다. 이것은 새 명세의 일이다.
- Rust 워커는 교체 대상이 되지 않는다. Rust 워커는 짝짓기를 거절한다(F17). 그래서 대상은 짝지은 기기, 곧 Python 워커뿐이다. Rust 워커는 따라가기만 한다(§4.2).
- TLS 는 하지 않는다(결정 5).

### 1.5 시나리오 작성자의 질문과 답하는 곳

시나리오 작성자가 낸 질문 열다섯에 어디서 답하는지 적는다. 3판의 기본값과 이유를 함께 둔다. 「작성자 Q」 칸의 Q1~Q15 는 작성자가 매긴 번호다. 「확정 Q1 (b)」처럼 「확정」 뒤에 붙은 Q 번호는 2판이 오너에게 물었던 질문의 번호다(§11.1).

| 작성자 Q | 답하는 곳 | 3판 기본값 | 이유 |
|---|---|---|---|
| Q1 보이지 않는 메인이 있을 때 둘째 메인 | 581 · 582 · 584 | 0대 · 오류 없음이면 메인이 되고 「보이지 않는 메인」 경우를 한 줄 알린다. 나중에 보이면 경고 + 합치기 버튼. 막힘 · WSL 은 메인이 되지 않는다 | 확정 Q1 (b). 막힘을 0대로 읽으면 fail-open |
| Q2 동시에 처음 설치 | 584 | 쓰기 직전 다시 찾고, 보이면 메인이 되지 않고 서브 길로. 그래도 둘이 되면 60초 안에 서로 보고 경고 | 합의 프로토콜은 범위 밖 |
| Q3 교체를 누가 시작 · 승인 | 586 | A 의 웹 버튼(관리자). 대상 서브는 heartbeat 로 받는다 | 확정 Q2 (b), 결정 404 |
| Q4 평문 LAN 에서 `pair.key` 운반 | 590 | 대상 K 로 HMAC-SHA256 키 흐름 + 꼬리표 상자 | 표준 라이브러리에 대칭 암호가 없다 |
| Q5 메인 0대 구간 · 도는 잡 | 589 · 591 | 도는 잡을 기다림(상한 없음, 화면의 취소 버튼). 0대 구간은 A 의 은퇴 기록과 B 의 live 사이 | 잡을 닫으면 게이트 결과가 사라진다 |
| Q6 돌아온 옛 메인 | 592 · 598 | 교체로 은퇴한 A 는 서브가 되고, 서버로는 포트 전에 끝남. 교체 없이 돌아온 같은 신원은 시작 거절 | 확정 M9-3 (b) · Q4 (a) |
| Q7 명시 URL 서브 · 클라이언트 · Rust | 596 | 모두 옛 메인의 `to_url` 알림으로 따라간다. 짝지은 기기는 같은 신원 증명 뒤. mDNS 다시 찾기는 짝지은 Python 만 | 확정 「저절로 새 메인을 따라간다」 |
| Q8 보관함 · 로그 · 캐시 | 593 | 전부 옮김(먼저 복사 → 멈춘 뒤 차이만) | 확정 「전부」 |
| Q9 릴리스 비밀 · 저장소 자격 | 593 | 대상 K 상자로 옮김 | 확정 「신원 키처럼 봉해서」 |
| Q10 macOS 전용 도구 · Linux 새 메인 | 594 | B 가 경로를 직접 보고, 돌 수 없는 프리셋을 시작 전 화면에 | 확정 「옮길 수 없는 것은 교체 전에 화면에」 |
| Q11 옛 메인 로컬 레인을 서브로 | 592 | 저절로(봉인 때 만든 자기 워커 토큰) | 확정 M9-3 (b) |
| Q12 서브 빌드가 낮음 | 594 | 서브는 이미 메인 판을 따라 올라간다(F67). 다르면 점검이 `target_version_differs` 로 답하고 화면에 | 따라가기가 있다 |
| Q13 Windows 가 첫 컴퓨터 | 585 | 메인이 되지 않는다 | 결정 448 |
| Q14 백업 없이 죽은 메인 · 잡 번호 1부터 | 580 · 598 | 새 명령 없음. `docs/operating.md` «Resetting the server's identity»(`:1636`)의 「A fresh `data_dir`」 문단(`:1658-1660`) · `:725-731` 을 PR6 의 새 절 «When the coordinator is gone» 이 가리킨다 | 확정 Q4 (a) |
| Q15 새 메인이 일시정지로 시작? 되돌림 | 591 | 교체가 건 정지만 풀린다. 되돌림은 같은 버튼을 새 메인에서 | 사람이 건 정지만 사람이 푼다 |

### 1.6 사람 손이 남는 곳

3판에서 새로 둔 표다. 사람 손이 남는 곳을 모두 모았고 짧을수록 좋다. H1~H4 는 오너의 말과 원칙 4 가 남긴 손이다. H5~H11 은 그 밖에 남는 경우이고 행마다 자동으로 할 수 없는 이유를 적었다.

| # | 언제 | 사람이 하는 것 | 왜 자동이 안 되나 | 근거 |
|---|---|---|---|---|
| H1 | 설치(M8) | 관리자 암호 한 번 | 운영체제가 막는다 | 오너 「1. 설치할때 누르는거니까 어쩔수없는거 당연히 알아」 |
| H2 | macOS 에서 첫 망 찾기 | Local Network 허용 창 한 번 | 운영체제가 강제로 띄운다. 거부 상태의 송신은 `EHOSTUNREACH`(F8) | 오너 「1」, `mdns.py:60-66` |
| H3 | 합치기(584)로 다른 메인에 붙을 때 | 다른 메인의 웹 「근처 기기」에서 코드 한 번 | 보안상 증명이 필요하다(새 신뢰) | 오너 「2. 좋아 그건 당연히 해야할거같긴해 보안때문에」, 원칙 4 |
| H4 | 교체(586) | 대화상자의 「바꾸기 시작」 한 번 | 되돌릴 수 없는 일의 확인 한 번(옛 메인이 내려가고 큐가 옮겨진다) | 원칙 4 |
| H5 | 교체 중 옛 메인이 영영 답하지 않을 때(확인을 보낸 뒤) | 새 메인 화면의 「옛 메인 없이 시작」 한 번 | 보안상 증명이 필요하다: 일회용 비밀도 옛 메인의 워커 접속도 없으면 B 는 「A 가 내려갔다」를 증명할 수 없고, 잘못 누르면 메인이 둘(되돌릴 수 없음) | 591, F35 |
| H6 | 같은 신원 서버 둘이 실행 중에 보일 때(598) | 둘 중 하나를 멈춘다 | rcm 은 어느 쪽 큐가 맞는지 알 수 없다(두 DB 가 갈라졌다). 둘 다 스스로 정지는 건다(장치) | 598 |
| H7 | 첫 설치에서 찾기가 막혔거나 WSL 안 | 역할 질문 하나(대화형) | 운영체제가 막는다: 막힘 · WSL2 NAT 는 「없다」를 말할 수 없다(F6 · F49). 3번 다시 찾은 뒤에만 묻는다 | 582 |
| H8 | Windows 가 같은 망의 첫 컴퓨터 | 메인을 macOS · Linux 에 먼저 설치 | Windows 는 코디네이터가 될 수 없다 | 결정 448 |
| H9 | 새 메인에서 돌 수 없는 프리셋(rcm 밖의 절대 경로) | 그 파일을 새 메인에 둔다(또는 그대로 진행) | rcm 이 만들지 않은 파일이라 무엇이 필요한지 모른다. 시작 전에 화면이 목록을 보인다 | 593 · 594 |
| H10 | 교체 확인 뒤 B 를 영영 잃었을 때(드묾) | A 에서 `handed-over.json` 을 지운다(문서) | A 는 B 가 살아 있는지 증명할 수 없다 — 자동이면 메인 둘 | 592 |
| H11 | 짝짓지 않은 기기가 교체 내내 꺼져 있었다 | 그 기기의 `server` 주소 | 보안상 증명이 필요하다: 짝짓지 않은 기기는 mDNS 의 답이 같은 메인인지 증명할 수 없고, 알림을 받을 때 꺼져 있었다 | 596 |

### 1.7 앞선 판의 추천 가운데 사람에게 일을 시키던 것

2판의 추천 가운데 사람에게 일을 시키던 것을 모두 찾아 3판에서 뒤집었다. 「3판」 칸의 (가)는 자동으로 하는 것이다. (나)는 화면의 버튼 하나로 하는 것이다. (다)는 그래도 사람 손이 남는 것이고 §1.6 의 행을 가리킨다. 「2판 자리」 칸의 항목 번호는 2판 재료의 번호다. 2판 문서의 §4.1~§4.4 에는 항목 번호가 없었다.

| # | 2판의 추천 | 2판 자리 | 3판 | 결정 |
|---|---|---|---|---|
| R1 | 첫 설치 「메인을 제안하고 Enter 로 받는다」 | §4.1 3 | (가) 0대면 묻지 않고 메인 | 581 |
| R2 | 제안 경로의 bind · 광고 · data_dir · lanes 질문 | §4.1 4 | (가) `0.0.0.0` · 광고 켬 · 기본값, 질문 0개 | 583 |
| R3 | 쓰기 직전 메인이 나타나면 종료 1 「run rcm setup again」 | §4.1 5 | (가) 메인이 되지 않고 서브 길로 이어 감 | 584 |
| R4 | 막힘이면 「choose a role yourself, or pass --server later」 | §4.1 3 | (가) 3번 다시 찾음(Local Network 창을 누를 시간) → 그래도 막히면 (다) H7 | 582 |
| R5 | B 에서 `rcm become-coordinator` + A 의 admin 토큰 | §4.5 | (나) A 의 웹 「메인으로 바꾸기」. CLI 는 뒷길 | 586 |
| R6 | B 의 확인 질문(y/N, `confirm_person`) | §4.5 4 | (나) 대화상자 「바꾸기 시작」 = H4 | 586 |
| R7 | `--no-service` 면 「서비스 명령을 찍는다」 | §4.5 9 | (가) 서비스는 늘 rcm 이 올리고 내린다. 플래그 없앰 | 595 |
| R8 | 끝 화면 「A 를 서브로 붙이는 법」 | §4.5 13 | (가) A 는 저절로 서브 | 592 |
| R9 | 끝 화면 「Rust · 짝짓지 않은 기기는 `server` 를 바꾼다」 | §4.5 13 | (가) 옛 메인의 `to_url` 알림으로 따라감. 교체 내내 꺼져 있던 짝짓지 않은 기기만 (다) H11 | 596 |
| R10 | 「릴리스 비밀 · 저장소 자격 · 워커 바이너리 폴더를 B 에 다시 넣는다」 | §2 · §4.5 13 | (가) 옮긴다 | 593 |
| R11 | 보관함 파일은 A 에 남고 B 에서 `failed (missing)` | §4.4 | (가) 옮긴다 | 593 |
| R12 | `public_url` · `shelf_dir` · `worker_binaries_dir` 를 지우고 알린다 | §4.4 | (가) B 의 자리로 다시 쓴다. `public_url` 이 A 의 주소 · 호스트 이름이 아니면(프록시 · DNS 이름) 비우고 대화상자에 적는다 — rcm 밖의 장치라 (다)에 가깝지만 교체는 막지 않는다 | 593 |
| R13 | `rcm worker --check` 「server moved: set server = "<B>" in worker.toml」 | §4.2 3 | (가) `server-moved.json` 으로 저절로. `--check` 는 「using <B> (moved from <A>)」만 보인다 | 596 |
| R14 | 클라이언트 stderr 「set server = "<B>" in client.toml」 | §4.2 4 | (가) 같은 파일로 저절로 | 596 |
| R15 | `rcm run` 이 교체 중이면 거절(종료 2) | §4.3 2 | (가) 기다렸다 따라간다 | 588 |
| R16 | `--old-main-gone`(TTY y/N, 비TTY `--yes`) | §4.5 | (나) 새 메인 화면의 「옛 메인 없이 시작」 = H5. 옛 메인의 워커 접속이 자동 증거로 더해져 이 버튼이 필요한 경우가 줄었다 | 591 |
| R17 | 버전이 다르면 「install rcm <a> here first」 종료 1 | §4.8 | (가) 서브는 이미 메인 판을 따라 올라간다(F67). 점검이 `target_version_differs` 를 답하면 화면이 「서브가 새 판으로 올라가는 중」을 보이고 대상이 따라 올라간 뒤 버튼을 다시 누를 수 있다 | 594 |
| R18 | 포트가 쓰이면 거절 | §4.5 3 | (가) B 가 8787 부터 빈 포트를 골라 `to_url` 에 싣는다 | 594 |
| R19 | B 에 `server.toml` · `rcm.sqlite3` 가 있으면 거절 | §4.5 1 | (가) `handover-replaced-<id>/` 로 옮겨 둔다(지우지 않음, 되돌림 때 되돌린다). 다른 서비스가 그 자리를 쓰면 (다): 거절 `target_would_overwrite_service` | 594 |
| R20 | 시계 차 > 3600초 · 디스크 부족 거절 | §4.5 3 | (다) 화면에 이유와 숫자. 시계 · 디스크는 rcm 밖의 것 | 594 |
| R21 | A 로 되돌아가는 길 「사람이 `handed-over.json` 을 지운다」 | §4.6 | (다) 그대로 = H10 | 592 |
| R22 | 확인 화면이 보이던 「B 에 없는 절대 경로」 | §4.5 4 | (가) B 가 직접 확인해 목록을 만든다. 파일 자체는 (다) H9 | 594 |
| R23 | 「Q3 (c) 설정 키로 켠 기기만」(버린 안이었다) | §11.1 | 해당 없음 — 설정 키 없음 | 596 |

## 2. 범위

| 누가 | 무엇 |
|---|---|
| rcm (이 레포) | PR1~PR6 (§5). 문서: `docs/operating.md`(「Set a machine up: `rcm setup`」 · 새 절 «Moving the coordinator to another machine» · 새 절 «When the coordinator is gone» · 새 절 «Two coordinators on one network» · 「Pairing and the server's identity」), `docs/usage.md` · `docs/usage.ko.md`(근처 기기 탭의 「메인으로 바꾸기」 · 경고 띠), `docs/configuration.md`(「Finding the server」 문단 `:1504`), `docs/commands.md` · `docs/commands.ko.md`(`rcm become-coordinator` · 종료 코드), `CHANGELOG.md` |
| 다른 묶음(같은 1.0.0) | M8: `mdns.search_servers`(M8 557, PR1) · 서비스 등록 함수(M8 559, PR3). M5z: 「연결된 기기」 줄(PR3). M10: `<data_dir>/ssh/` 를 봉한 상자로 옮길 목록에 넣음(§4.4). M12: 머리 · 요약 영역(겹치지 않게 §5) |
| 다른 프로젝트 | 없음. 공개 레포라 운영 이름을 쓰지 않는다(`build-01` · `linux-01`) |
| 오너 | 운영에서 교체를 할지 · 언제(버튼 한 번). §1.6 의 손 |
| 메인 세션 | 운영 DB · `jobs/` · `artifacts/` · 보관함 크기를 읽기 전용으로(EXTERNAL, F39). M8 · M5z · M10 · M12 와 머지 순서(§5) |

## 3. 실측과 코드 제약

이 명세를 쓰면서 잰 값은 없다. 아래 표는 기준 커밋 `276b2355` 의 코드와 문서에서 확인한 사실이다. 운영의 숫자는 입력에 없었다. 그래서 그 칸은 `—` 로 두었다(F39 · F40). 운영 DB, `jobs/`, `artifacts/`, 보관함의 크기는 메인 세션이 읽기 전용으로 잰다(§2).

조사 때(dev `f147530a`) 확인한 지금 상태는 이렇다. `rcm setup` 에서 사람이 `client` · `worker` · `coordinator` · `coordinator-worker` 가운데 하나를 고른다. setup 은 망에 다른 코디네이터가 있는지 보지 않는다. 메인을 바꾸는 명령은 없다. `pair.key` 와 DB 를 백업하고 복원하는 문서는 있다. 같은 `pair.key` 로 주소만 바뀌면 워커가 따라간다. `rcm setup --knock` 과 웹의 근처 기기 검색은 v0.15.0 에 있지만 기본 setup 순서에는 자동 검색이 없다.

이 명세가 쓰는 말을 먼저 풀어 둔다.

- 「찾기」는 mDNS 로 같은 망에서 광고하는 서버를 찾는 일이다. 「막힘」은 찾기가 소켓이나 송신의 실패로 끝난 경우다. 「망 찾기」는 광고하는 메인이 60초마다 하는 찾기다(§4.8).
- 「짝지은 기기」는 `pair_secret` 을 가진 워커나 클라이언트다. 짝짓지 않은 기기는 토큰만 있다. K 는 그 `pair_secret` 이다.
- hello 는 짝지은 기기가 서버에 보내는 요청(`POST /pair/hello`)이다. 그 답으로 서버가 같은 신원인지 증명받는다.
- claim 은 레인이나 워커가 대기 잡을 집어 가는 일이다. 일시정지는 `server_state` 의 `paused` 행이다. 이 행이 있으면 로컬 레인과 원격 워커가 새 잡을 집지 않는다(F22).
- 「대기 잡」은 `queued` 상태의 잡이고 「예약 잡」은 `scheduled` 상태의 잡이다. 「대기 B」와 「대기로 뜬다」의 대기는 다른 말이다. B 의 서버가 `pending` 상태로 떠서 일을 받지 않는 것을 가리킨다(§4.6). B 가 일을 받기 시작하는 것은 「live」라고 적는다.
- 서버에 「닿지 않는다」는 연결 실패(상태 0)를 뜻한다. 서버가 409 나 503 으로 답한 것은 닿은 것이다.
- 「알림」은 옛 메인이 heartbeat 응답이나 503 응답에 실어 보내는 새 메인의 주소(`to_url`)다(§4.2).
- 「대상」은 교체에서 메인이 될 기기 B 다. 「러너」는 대상의 워커 안에서 교체를 실행하는 부분이다(§4.5). 「상자」는 대상의 K 로 잠근 작은 파일 묶음이다(§4.4).
- 「봉인」은 A 가 도는 잡이 0 이 된 뒤 상태를 `sealed` 로 바꾸고 DB 사본을 뜨는 일이다. 「리스」는 교체가 살아 있다고 보는 기한(`lease_until`)이다. 「유예」는 A 가 은퇴한 뒤 서버를 닫기 전까지의 30초다.
- 「띠」는 웹 화면에서 요약 앞에 두는 알림 줄이다(§4.7). 「합치기」는 한 메인이 남은 잡을 다 돌린 뒤 다른 메인의 서브가 되는 일이다(§4.8).
- 「되돌림」은 러너가 교체를 그만두고 B 를 평소 워커로 돌려놓는 절차다(§4.5 9). §1.5 의 Q15 가 말하는 되돌림은 다른 일이다. 새 메인에서 같은 버튼으로 교체를 반대로 한 번 더 하는 것이다. §4.10 의 「되돌림 로그」는 또 다른 것이고 §4.6 「A 로 되돌아가는 길」에서 A 가 남기는 로그다.
- 표에서 A 가 「얼어 있다」고 적은 것은 교체 때문에 A 가 새 잡을 받지 않는 상태를 말한다.
- PR 의 레인은 PR 마다 고르는 `full` · `short` 이다. 워커의 `lanes` 와는 다른 말이다.

F1~F50 은 2판의 행이다. 3판에서 뜻이 바뀐 행은 「설계에 미치는 것」 칸을 고쳤고 바뀐 곳에 「3판」이라고 적은 행도 있다. F51~F69 는 3판에서 더한 행이다.

| # | 사실 (`file:line`) | 설계에 미치는 것 |
|---|---|---|
| F1 | `DB_VERSION = 27` (`src/remote_ci_monitor/store.py:88`) | DB 판을 올리지 않는다. 교체 상태는 `server_state(key, value)`(`PLAN.md:307`)의 키 `handover` |
| F2 | 역할 넷 `client` · `worker` · `coordinator` · `coordinator-worker` (`src/remote_ci_monitor/core/doctor.py:28-32`), 서버 역할 둘 `SERVER_ROLES` (`src/remote_ci_monitor/core/setup.py:34`) | 새 역할 없음 |
| F3 | 역할 질문 `_ask_role` 에 기본 답이 없다 (`src/remote_ci_monitor/setup.py:793-805`). `_Ask.line(question, default)` 는 기본 답을 받는다 (`setup.py:754-761`) | 막힘 · WSL 에서만 묻는다(582) |
| F4 | 물을 사람이 없으면 `--role` 이 필수, 사용법 오류(종료 2) (`setup.py:1038-1040`) | **3판**: 0대 · 오류 없음이면 물을 사람이 없어도 메인이 된다(질문이 없으므로). 막힘 · WSL · 1대 이상은 지금처럼 종료 2 |
| F5 | `World.discover` 는 `--knock` 만 쓰고 기본값은 진짜 `mdns.discover` 다 (`setup.py:612-613`, `620-623`) | **3판**: 새 `World.search` 는 M8 이 만드는 `search_servers` 를 부른다. 기본값이 진짜 찾기라 대역을 안 넘긴 시험은 진짜 LAN 에 묻는다(F41) |
| F6 | `mdns.discover()` 는 소켓을 못 열면 `[]`, 첫 송신이 실패하면 조용히 멈추고 `[]` (`src/remote_ci_monitor/mdns.py:536-548`, `557-559`). 기본 소켓은 `_querier_socket()` 이다 (`mdns.py:546`) | 막힘과 0대를 구분 못 함 → `search_servers`(M8 557). **3판**: M9 는 만들지 않고 쓴다 |
| F7 | `search_knocks` 는 오류를 errno 이름으로 돌려준다: 소켓 실패 · 첫 송신 실패 · 수신 실패 · 루프백만 나가고 같은 망 송신은 못 나감 (`mdns.py:422-433`, `435-533`). 송신에는 `_send_query(..., legs)` 를 쓴다 (`mdns.py:590-636`) | `search_servers` 가 따른다(M8 §3 F10) |
| F8 | macOS 는 Local Network 권한이 없는 프로세스의 LAN 송신을 `EHOSTUNREACH` 로 막는다 · 안내 문구 `LOCAL_NETWORK_HINT` (`mdns.py:60-66`) | 막힘 안내 · H2 |
| F9 | `Found` 는 `name` · `host` · `port` · `ips` · `version` · `lanes` 뿐, 신원이 없다 (`src/remote_ci_monitor/core/mdns.py:66-74`) | 같은 메인인지는 hello 로만 |
| F10 | bind 선택지: Tailscale 주소가 있으면 그것만 권한다 (`core/setup.py:271-279`). Tailscale bind 면 `advertise = False` (`setup.py:1794-1797`) | 583: 자동 메인은 `0.0.0.0` |
| F11 | 고른 `data_dir` 에 `rcm.sqlite3` 가 있으면 거절(종료 1), `--reuse-data-dir` 로만 (`setup.py:1823-1828`) | **3판**: B 의 러너는 거절하지 않고 옮겨 둔다(R19). 첫 setup 은 그대로 |
| F12 | setup 은 `auto` 를 쓰지 않고 URL 을 쓴다 (`setup.py:910-917`) | 고정 URL 기기도 따라가야 한다(596) |
| F13 | 짝지은 `auto` 워커만 다시 찾기를 받는다: `discover=_paired_candidates if paired and discovered else None` (`src/remote_ci_monitor/cli.py:5259`). `_paired_candidates` 는 `mdns.discover` 를 쓴다 (`cli.py:5050-5052`) | 596 의 mDNS 길 |
| F14 | 연결 실패(상태 0)가 연속 `REDISCOVER_AFTER_FAILURES = 5` 번이면 다시 찾고, hello `ok` 가 정확히 하나일 때만 옮기며 `server moved: A → B` 를 남긴다 (`src/remote_ci_monitor/remote_worker.py:97`, `3069-3092`, `2015-2031`) | **3판**: mDNS 길은 알림을 놓친 기기의 대비. 은퇴한 A 의 서버는 유예 뒤 듣지 않는다 |
| F15 | 다시 찾기가 실패하면 상태 파일이 `server_identity=unknown` · `reason=discovery_ambiguous\|discovery_none` 이 된다 (`remote_worker.py:2033-2036`) | 고정 URL 은 덮지 않는다(HO34) |
| F16 | 클라이언트: 짝지은 `auto` 는 명령마다 찾고 증명이 하나면 그 서버, 둘 이상이면 `several servers prove this machine's identity …` (`cli.py:529-541`, `544-582`) | 고정 URL 클라이언트에도 |
| F17 | Rust 워커는 `server = "auto"` · `pair_secret` · `https://` 를 거절한다 (`docs/configuration.md:1557-1560`) | Rust 워커는 교체 대상이 아니다. 따라가기는 알림(`to_url`)으로만 |
| F18 | `rcm wait` 은 상태 0 · 500 · 502 · 503 · 504 가 `CONNECTION_GRACE_SECONDS = 60.0` 넘게 이어지면 3 (`src/remote_ci_monitor/client.py:60`, `2034-2075`). 창은 첫 실패에서 열리고 폴링은 `POLL_SECONDS = 2.0` 이다(`client.py:59`) | 3판: 503 `handed_over` 의 `to_url` 로 바로 옮긴다. 창 안의 실패한 폴링마다 다시 찾기는 대비로 남는다 |
| F19 | `pair.key`: `O_NOFOLLOW` · 보통 파일 · 0600 · 32바이트로 읽고, 없고 짝 토큰이 살아 있으면 거절, 만들 때는 임시 파일 → `fsync` → `os.link` (`src/remote_ci_monitor/pairing.py:91-131`, `148-208`) | B 에 같은 순서로 쓰고 다시 읽는다 |
| F20 | hello 는 `dialed` 가 서버 자신의 주소 집합에 없으면 421 (`pairing.py:457-466`) | A 의 `public_url` 을 그대로 옮기지 않는다(R12) |
| F21 | `serve()` 순서: 포트 → DB → `pair.key` → App (`src/remote_ci_monitor/server.py:6948-6980`) | 은퇴 표식은 포트 전에. 대기 판정 · 같은 신원 검사는 `pair.key` 뒤 App 전 |
| F22 | 일시정지는 `server_state` 의 `paused` 행이고 로컬 레인(`src/remote_ci_monitor/worker.py:380`)과 원격 claim(`src/remote_ci_monitor/remote_workers.py:1040-1041`)이 둘 다 본다. 라우트 `pause` · `resume` (`server.py:5401-5413`), 저장 `set_paused` (`store.py:5688-5692`) | 교체 · 같은 신원 충돌이 `paused` 를 건다 |
| F23 | 일시정지는 `POST /jobs` 를 막지 않는다(`pause` 는 행만 쓴다, `server.py:5401-5406`) | 쓰기 관문(588) |
| F24 | 모든 HTTP 요청은 `_route` 한 곳을 지난다 (`server.py:6139`) · 워커 라우트 `_WORKER_RE` · `_WORKER_JOB_RE` (`server.py:297-298`) | 관문은 `_route` 앞머리 |
| F25 | 일관된 DB 사본 `_copy_database`(`Connection.backup`, 원본 `mode=ro`, 마감) · 검증 `_verify_copy`(`integrity_check` · `user_version`) (`store.py:784-807`, `810-826`) | 봉인 DB 사본 |
| F26 | `rcm run` 거절 분류 `_REFUSED_CODES` (`cli.py:1269-1279`), `_submit_refused` (`cli.py:1258-1262`) | **3판**: `handing_over` 는 거절 목록에 넣지 않는다 — 기다린다(588) |
| F27 | 세션 펜싱은 워커 이름당 세션 하나다 (`docs/m5t-workplan.md:1044` 결정 255) | 서버 둘을 못 막는다 |
| F28 | 서버 서비스: launchd `KeepAlive = {SuccessfulExit: false}` (`core/setup.py:342`), systemd `Restart=on-failure` (`core/setup.py:409`) | 은퇴 · 합침 뒤 서버 종료는 0 → 다시 뜨지 않는다 |
| F29 | setup 은 서비스 등록 · 시작 명령을 찍기만 한다 (`core/setup.py:564-596`, 「⛔ Q9: setup 은 등록도 시작도 하지 않는다」 `core/setup.py:573`) | **3판**: 교체 · 합치기는 M8 PR3 의 등록 함수로 실제로 올리고 내린다(595) |
| F30 | `rcm token` 은 서버를 거치지 않고 DB 를 직접 연다 (`cli.py:5690-5698`) | 교체 중 거절(HO60) |
| F31 | 같은 호스트의 `rcm worker` 옆 `coordinator-worker` 는 경고 대상이다 (`setup.py:1849-1869` `_worker_next_door`) | B 의 워커 서비스 라벨을 찾는 데 쓴다 |
| F32 | 따라가기 제외 명령 `NO_FOLLOW_COMMANDS` (`src/remote_ci_monitor/follow.py:83-85`) · health 의 `version` (`server.py:5657`) | `become-coordinator` 를 목록에 |
| F33 | Windows 는 `cli.py:14-24` 에서 전부 거절, M5y PR7 이 명령별 거절 목록으로 바꾼다 (`docs/m5y-workplan.md:567-592`) | `become-coordinator` 를 목록에 |
| F34 | 응답기 `stop()` 은 goodbye 를 보낸다 (`mdns.py:332-345`) | 은퇴 · 합침 때 먼저 거둔다 |
| F35 | `pair_mac` · `same_mac` · `derive_pair_secret` (`src/remote_ci_monitor/core/pairing.py:92-104`). K = `HMAC-SHA256(pair.key, enc("rcm-pair-secret-v1", pair_id))` — 한 방향 | 상자 · 확인 증명의 원시 함수. **3판**: `pair.key` 로 만든 값은 은퇴 증명이 될 수 없다 — B 도 `pair.key` 를 갖게 되기 때문(2판의 약점). 은퇴 증명은 A 만 아는 일회용 비밀(591) |
| F36 | 짝 토큰 행에 `pair_id` · `paired_host` (`PLAN.md:307`). `active_paired_tokens()` 는 **수(int)** 만 돌려준다 (`store.py:4416-4423`) | 새 `Store.paired_token_ids()` |
| F37 | 운영 설정을 알아보고 거절하는 `production_refusal` (`core/setup.py:1036`) · `scan_services` (`setup.py:543`) | B 의 러너가 다른 서비스의 자리를 덮지 않는다(`target_would_overwrite_service`) |
| F38 | 이 Mac 은 운영 빌드 머신이고 운영 서버가 8787 에서 광고한다(AGENTS.md 「The build machine's own install」, 오너 메모리) | 시험은 진짜 LAN · launchctl 을 안 쓴다 |
| F39 | 운영 DB · `jobs/` · `artifacts/` · 보관함 크기: `—`(메인 세션이 읽기 전용으로) | 먼저 복사 · 멈춘 시간의 추정. 설계는 안 바뀐다 |
| F40 | 워커가 옮기기까지의 시간: `—`(잰 적 없음) | 시나리오는 사건 순서로(「유예 응답 다음 요청」) |
| F41 | 기존 setup 시험은 `setup.World(**fields)` 를 `search` 없이 만들고 `interactive` 를 켠다 (`tests/test_setup.py:75-93`; `setup.World` 생성 4곳) | conftest `_no_lan_query`(§4.1 9) |
| F42 | `serve()` 에 찾기를 바꿔 끼울 자리가 없다 (`server.py:6948-6980`). 기동 단계 수 `STARTUP_STEPS = 12` (`server.py:371`, `:6956`). 광고 여부 `advertise_enabled` — 명시값, 없으면 bind 가 루프백이 아닐 때만 (`src/remote_ci_monitor/config.py:395-399`) | `serve(…, search=…)` · `STARTUP_STEPS = 13`(PR6). 시험 서버는 루프백이라 찾지 않는다 |
| F43 | 원격 워커의 트리: `jobs/<id>/tree.tar.gz` → 없으면 `manifest.json` + `<data_dir>/blobs` 로 조립 → 둘 다 없으면 404 `snapshot file is missing` (`remote_workers.py:1153-1168`). 로컬 레인도 같다 → `MaterializeError("snapshot_missing")` (`worker.py:642-650`). git_ref 잡은 이 파일이 없다(`MODE_GIT_REF`, `core/model.py:89`) | 대기 잡의 입력을 옮긴다 |
| F44 | 업로드는 `jobs/<id>/tree.tar.gz` 에 쓴다 (`server.py:5118-5123`), 캐시 업로드는 `jobs/<id>/manifest.json` (`server.py:4771-4773`). 블롭 GC 가 지키는 집합은 「활성 잡 + 예약 잡의 manifest 가 가리키는 블롭」 (`janitor.py:779-797`, `list_active` · `list_scheduled` `store.py:1567` · `:1573`) | 3판: `jobs/` · `blobs/` 를 통째로 옮긴다(목록 규칙이 더 단순) |
| F45 | 산출물 묶음은 `<data_dir>/artifacts/<id>/bundle.tar` (`server.py:3297-3298`). 행이 `ready` 인데 파일이 없으면 503 `artifacts are unavailable` (`server.py:3419-3429`). 시작할 때 `reconcile_bundles_on_start` 가 `collecting` · `uploading` 행을 `failed(interrupted)` 로, 파일 없는 `ready` 를 `unavailable` 로 바꾼다 (`store.py:2231-2287`). 기본 TTL 24시간 · 서버 전체 상한 10 GiB (`config.py:139`, `:142`) | 봉인은 `collecting` · `uploading` 묶음 0 일 때 |
| F46 | 보관함: 시작할 때 표식 `.rcm-shelf` 가 없는데 보관 행(`SHELVED_STATES`)이 있으면 `shelf_available = False` 와 로그 「is the disk mounted? New items are refused until it is back」, 표식이 있고 폴더가 없으면 그 행을 `failed(missing)` 으로 (`janitor.py:252-321`, `core/shelf.py:28`, `:52`). `shelf_dir` 를 비우면 `<data_dir>/shelf` (`config.py:337-341`) | **3판**: 보관함을 표식째 옮긴다 → B 에서 옛 보관 항목이 그대로 쓰인다 |
| F47 | 내부 잡 생성: 점검 스위퍼 `sweep_checks` (`src/remote_ci_monitor/capabilities.py:1325`, 주기 `check_sweep_seconds` 30초 `config.py:156`)가 `_submit_check` → `submit_internal_check` → `store.create_job` 으로 잡을 만든다 (`capabilities.py:1449-1462`, `server.py:4598-4610`). 다시 시도 행은 `_next_attempt_tx` (`store.py:4013-4050`) | 스토어 관문 |
| F48 | `docs/operating.md` 에 «When the coordinator is gone» 절이 없다. 가까운 것은 «Pairing and the server's identity»(`:1605`) · «Resetting the server's identity»(`:1636`) · «Before you restore the database or revoke a token»(`:1662`) | PR6 가 새 절 |
| F49 | `_in_wsl()` (`setup.py:632-635` → `cli.py:461-466`, `/proc/version` 의 `microsoft`) | WSL 은 「없다」를 말할 수 없다(582) |
| F50 | 한국어 거울 문서는 `docs/commands.ko.md` · `docs/usage.ko.md` 둘뿐 | 같이 고친다 |
| F51 | 원격 워커는 등록 409 를 「그대로 출력하고 종료 2」 (`remote_worker.py:4`). 연결 실패 · 5xx 는 5초마다 다시 (`remote_worker.py:4`) | **교체 관문은 `/worker/*` 에 409 를 쓰지 않는다 — 503 `handing_over`**. 2판의 `sealed` · `pending` 관문은 막힌 `/worker/register` 에 409 를 줘 재시작한 워커가 종료 2 를 돌았다 |
| F52 | heartbeat 응답은 키를 더하며 커 왔고 「옛 워커는 무시한다」 (`remote_workers.py:1815-1825`). Rust 워커는 응답을 JSON 값으로 받아 키로 읽는다 (`rust/rcmw/src/worker.rs:1075`, `rust/rcmw/src/drain.rs:91-99`) | 응답 키 `handover` 를 더해도 프로토콜 2 그대로 |
| F53 | heartbeat 주기 `worker_heartbeat_seconds = 5` · 끊김 `worker_timeout_seconds = 60` (`config.py:132-133`) | 교체의 리스는 대상의 heartbeat 로 갱신(120초) |
| F54 | `Store.add_paired_token(name, *, kind, pool, pair_id, paired_host, paired_addr, now, replace=False)` 은 비밀을 한 번만 돌려주고 sha256 만 둔다 (`store.py:4425-4445`) | A 가 봉인 때 자기 워커 토큰을 같은 함수로 만든다(592). K 는 `derive_pair_secret(pair.key, pair_id)` |
| F55 | 릴리스 비밀 폴더 `<config_dir>/secrets/<repo>/` (`src/remote_ci_monitor/release_secrets.py:50-55`). `[[repos]] token_file` 은 읽는 머신의 HOME 으로 푼다 (`config.py:302-310`) | 둘 다 상자로 옮기고 B 의 자리에 둔다 |
| F56 | 워커 바이너리 폴더의 문서 예는 data_dir 안 `~/.local/share/rcm/worker-binaries` (`docs/configuration.md:1687`). 설정 `worker_binaries_dir` (`config.py:164-167`) | data_dir 안이면 함께 옮겨지고, 밖이면 B 의 `<data_dir>/worker-binaries` 로 옮기고 설정을 고친다 |
| F57 | `shelf_dir` 는 data_dir 밖이어도 되고(`config.py:158`) data_dir 의 하위 폴더 안이면 안 된다(`config.py:1387-1408`) | 밖이면 B 의 `<data_dir>/shelf` 로 옮기고 `shelf_dir` 를 지운다 |
| F58 | 응답기 이름 `instance_name(advertise_name or host)` (`server.py:838-860`), `_advertise_json` (`server.py:5444-5448`) | 망 찾기(584)에서 자기 자신을 뺀다 |
| F59 | 웹 토큰은 출처마다 localStorage `rcm.token` (`src/remote_ci_monitor/web/app.js:4348`, `:8669`). 그리기 순서 `render()` (`app.js:5561-5564`). 확인 창은 `<dialog>` (`src/remote_ci_monitor/web/index.html:104-257`). 근처 기기 탭은 관리자만 (`index.html:90-94`, `app.js:1590`, `drawNearby` `app.js:8404`) | 새 메인은 다른 출처라 토큰을 잃는다 → 옮길 때 한 번 실어 나른다(§4.7) |
| F60 | 워커의 `_begin_finishing(reason)` (`remote_worker.py:1883`) — 새 claim 을 멈추고 도는 잡을 끝까지 | B 의 워커가 교체를 받아들이면 쓴다 |
| F61 | M8 1판이 `mdns.search_servers`(결정 557, PR1)와 서비스 등록(결정 559, PR3, `core/install.py`)을 맡고 「M9 가 들어올 자리」를 둔다(`origin/docs/m8-one-step-install-workplan` `docs/m8-workplan.md:227`, `:251`, `:384-387`, 결정 569) | M9 PR1 은 M8 PR1 뒤, PR3 · PR6 은 M8 PR3 뒤 |
| F62 | M10 1판이 「M9: 메인 교체 때 `<data_dir>/ssh/` 를 옮길지」를 묻는다(`docs/m10-workplan.md:100`) | 옮긴다 — 봉한 상자 목록에 `ssh/`(§4.4) |
| F63 | M12 1판: 요약 · 보드 영역, 「M9(메인 교체): 「local」은 상태 문서마다 다시 계산」(`docs/m12-workplan.md:404`, 영역 표 `:465`) | M9 의 웹은 근처 기기 탭 · 새 대화상자 · 새 띠만. 요약 · 보드는 건드리지 않는다 |
| F64 | `/api/status` 는 키 더하기만이면 `schema_version` 1 그대로(`PLAN.md:146`, `:465` 「키 삭제·의미 변경은 schema_version 을 올린다」) | 새 키 `handover` · `coordinators_seen` |
| F65 | 응답기는 `App.start` 안에서 켠다 (`server.py:842-845`) | 대기 B · 합치는 중은 켜지 않는다 |
| F66 | 「연결된 기기」 목록 · `GET /api/devices` 는 M5z 의 것(`docs/m5z-workplan.md:187`, `:523` PR3, 결정 500) | 「메인으로 바꾸기」 버튼은 M5z PR3 의 줄에 붙는다. 자격은 M9 의 `GET /api/handover/targets` 가 준다(M5z 라우트를 바꾸지 않는다) |
| F67 | 클라이언트 · Python 워커 · Rust 워커는 메인 판을 따라간다(`follow.py:1456-1540`, `remote_worker.py:2790-2950`, 조사 요약 `P1-1-owner.md`) | 판이 다른 대상은 곧 같아진다 → 거절 대신 「올라가는 중」 |
| F68 | 서버가 내주는 워커 바이너리 경로 `/worker/binary/` (`server.py:6208`) | 옮긴 바이너리를 B 가 그대로 내준다 |
| F69 | `version_mismatch` 는 이미 따라가기 오류 코드다(`src/remote_ci_monitor/follow.py:159`, `:1222`). `clock_skew` 는 웹 i18n 키의 일부다(`src/remote_ci_monitor/web/i18n.js:250`, `:1626`) | 점검 거절 코드는 모두 `target_` 을 붙인다(`target_version_differs` · `target_clock_skew` · …) — 같은 낱말이 두 뜻이 되지 않게 |

이력 검색(edge-scope)의 결과는 이렇다. `git log origin/dev --grep` 과 `CHANGELOG.md`, `docs/acceptance/reports/` 에서 `handover` · `takeover` · `copied data_dir` · `server moved` · `pair window` · `instance name` · `disk full` 을 찾았고 모두 0건이었다. 3판에서는 `git log --grep=두 메인` 과 `--grep=coordinator twice` 를 더 찾았고 0건이었다. `--grep=코디네이터 둘` 은 1건(38bb4d38)이다. M5w 의 실기에서 knock 하나에 두 코디네이터가 답한 일이고 이 명세가 다루는 경우와 다르다. M8 §7 의 Excluded 와 같은 판단이다.

## 4. 설계

소절 제목의 괄호에 그 소절이 따르는 결정 번호와 그 일을 맡는 PR 을 적었다. 결정마다 확정인지 추천인지는 §11 에 있다. 명령이 찍는 글과 로그는 영어다. 웹 화면의 글은 `i18n.js` 의 영어 · 한국어 두 표에 두며 이 절에는 한국어 글을 적었다. 소절 안의 항목 번호는 다른 절이 「§4.1 9」처럼 가리키는 번호다.

### 4.1 0대면 묻지 않고 메인이 되는 첫 설치(결정 581 · 582 · 583 · 584 · 585, PR1)

1. 찾기에는 M8 이 만드는 함수를 쓴다(M8 결정 557). M9 는 이 함수를 만들지 않는다. `World.search` 가 이 함수를 부른다.

   ```python
   mdns.search_servers(timeout=1.5) -> ServerSearch
   ServerSearch(found, error)
   ```

2. 판정은 `core/setup.py` 의 순수 함수가 한다.

   ```python
   first_role_proposal(found: int, error: str | None, platform: str, in_wsl: bool) -> RoleProposal
   RoleProposal(role: str | None, kind: str)
   ```

   `kind` 는 아래 가운데 하나다.

   - `blocked`: `error` 가 있다. `role` 은 `None` 이다.
   - `wsl_unknown`: 오류 없이 0대이고 `in_wsl` 이 참이다. `role` 은 `None` 이다(F49).
   - `none_seen`: 오류 없이 0대이고 macOS 나 Linux 다. `role` 은 `coordinator-worker` 다.
   - `windows_none`: 0대이고 `platform` 이 `win32` 다. `role` 은 `None` 이다(결정 585).
   - `one` · `several`: `role` 은 `worker` 다. M8 의 서브 길로 간다.

3. 찾는 것은 `--role` 없는 setup 뿐이다. 대화형이든 아니든 찾는다. M8 설치 프로그램의 7단계도 여기에 든다. `--role` 이 있으면 찾지 않는다(HO32).

4. `none_seen` 이면 질문 없이 설정을 쓴다. `--role coordinator-worker --bind 0.0.0.0 --advertise` 를 준 것과 같고 나머지는 기본값이다. `data_dir` 은 템플릿의 기본값이고 `lanes = 1` 이다(결정 583). stdout 에 아래 두 줄을 찍는다.

   ```
   no rcm coordinator answered on this network — this machine is the coordinator now
   a coordinator that is switched off, has advertise = false, listens only on Tailscale, is on another subnet or behind a VPN does not answer; if one shows up later, the web page offers to join it
   ```

5. `blocked` 면 10초 간격으로 2번 더 찾는다. 첫 송신이 macOS 의 Local Network 창을 띄우므로 사람이 허용할 시간을 주는 것이다(H2). 셋째도 막히면 대화형은 역할을 묻는다. 기본 답은 없다. 아래 글을 찍고 macOS 면 `LOCAL_NETWORK_HINT` 를 붙인다. 비대화형은 지금처럼 종료 2 로 끝난다(F4). 다시 찾는 중에 막힘이 풀려 0대면 4 로 간다.

   ```
   cannot search this network: <errno>
   ```

6. `wsl_unknown` 이면 대화형은 역할을 묻는다. 기본 답은 없고 아래 글을 찍는다. 비대화형은 종료 2 로 끝난다. M8 의 WSL 설치는 `--server` 를 요구한다(M8 `docs/m8-workplan.md` §4.2 3단계). 그래서 이 길은 손으로 친 `rcm setup` 에서만 난다.

   ```
   inside WSL the search may not reach this network (WSL 2 in NAT mode does not pass mDNS) — choose a role yourself
   ```

7. `windows_none` 이면 아래 글을 찍고 M8 의 「없음」 화면(r · 주소 · 멈춤)으로 넘긴다(H8).

   ```
   this machine cannot be the coordinator on Windows — install rcm on a Mac or Linux machine first
   ```

8. 쓰기 직전에 다시 찾는다(결정 584 의 첫 갈래). `none_seen` 으로 왔으면 설정을 쓰기 직전에 한 번 더 찾는다. 메인이 보이면 아무것도 쓰지 않는다. 대화형은 M8 의 서브 길(`one` · `several`)로 넘어간다. 비대화형은 아래 글과 함께 종료 2 로 끝난다. 둘째 찾기가 막히면 막혔다고 적고 그대로 쓴다.

   ```
   a coordinator appeared on this network: <name> <address> — this machine was not made a coordinator
   ```

9. 시험이 LAN 에 묻지 않게 한다. 2판 그대로다(F41). PR1 은 `tests/conftest.py` 에 autouse 고정물 `_no_lan_query` 를 더한다. 이 고정물은 `remote_ci_monitor.mdns._querier_socket` 을 `OSError(errno.ENETUNREACH)` 를 내는 것으로 바꾼다. 진짜 질의 소켓이 필요한 시험은 마커 `allow_lan_query` 로 빠진다. M8 PR1 이 같은 고정물을 먼저 넣었으면 PR1 은 그것을 쓴다. 메인 세션이 머지 때 확인하고 §13 에 적는다.

10. 버린 안은 셋이다.

    - (a) 2판의 「제안 + Enter」: 오너의 답 Q1 (b) 로 버렸다.
    - (b) bind 를 LAN 주소로 하는 안: DHCP 가 주소를 바꾸면 서버가 뜨지 못한다(`DHCP_NOTE`, `core/setup.py:102`, `:288`).
    - (c) 막힘을 0대로 읽는 안: fail-open 이다.

### 4.2 모든 기기의 따라가기(결정 596 · 597, PR2)

옛 메인의 알림이 본선이다. mDNS 는 알림을 놓친 짝지은 Python 기기를 위한 대비다.

1. 알림. A 쪽은 PR3 이 만들고 받는 쪽은 PR2 가 만든다. A 는 `sealed` 부터 heartbeat 응답에 `handover: {id, state, to_url}` 을 싣는다(F52). 은퇴한 뒤 30초 유예 동안에는 모든 `/worker/*` 요청과 API 요청에 아래 503 으로 답한다.

   ```json
   {"code": "handed_over", "to_url": "<B>"}
   ```

2. 받는 쪽의 규칙. Python 워커, 클라이언트, `rcm wait` 가 같은 규칙을 쓴다. 판정은 `client.py` 의 새 함수 `moved_target(body) -> str | None` 이 한다.

   - heartbeat 응답의 `handover.state` 가 `"retired"` 이거나 503 `handed_over` 에 `to_url` 이 있으면 옮긴다. `sealed` 의 `to_url` 은 기억만 한다. 아직 A 가 메인이기 때문이다.
   - 짝지은 기기는 `to_url` 에 hello 를 보내 같은 신원을 증명받아야 옮긴다. 결정 310 과 같은 검사이고 후보는 하나다. 증명받지 못하면 옮기지 않고 그 주소에 토큰을 보내지 않는다(HO86).
   - 짝짓지 않은 기기는 A 의 알림을 믿고 옮긴다. mDNS 는 쓰지 않는다(HO35). 이 위험은 §9 에 적었다.
   - 옮기면 `server-moved.json` 을 쓴다. 내용은 `{v: 1, from, to, pair_id | null, at}` 이다. 0600 으로 쓰고 임시 파일, `fsync`, `os.replace` 의 순서를 따른다. 워커는 `<worker data_dir>/server-moved.json` 에 쓰고 클라이언트는 `client.toml` 옆의 `<config dir>/server-moved.json` 에 쓴다. 설정 파일의 바이트는 그대로다.
   - 시작할 때 설정의 `server` 가 파일의 `from` 과 같으면 `to` 를 쓴다. 다르면 사람이 `server` 를 바꾼 것이다. 이때는 파일을 무시하고 지운다(HO89). 짝지은 기기는 `to` 를 쓰기 전에 hello 로 다시 증명받는다.
   - 옮긴 뒤 새 주소가 503 `handing_over` 로 답하면 B 가 아직 대기인 것이다. 5초마다 다시 보낸다. F51 의 5xx 규칙 그대로다.

3. mDNS 대비. 2판 그대로다. 짝지은 Python 워커와 클라이언트는 루프백이 아닌 고정 URL 이어도 상태 0 이 연속 5번이면 `_paired_candidates` 로 다시 찾는다. 증명하는 서버가 정확히 하나면 옮기고 같은 `server-moved.json` 을 쓴다. 그러려고 `cli.py:5259` 의 조건식에 `or not loopback(server)` 를 더한다.

   ```python
   discover=_paired_candidates if paired and (discovered or not loopback(server)) else None
   ```

   고정 URL 의 호스트가 루프백(`127.0.0.0/8` · `::1` · `localhost`)이면 따라가지 않는다. 루프백 주소의 서버는 이 기계의 서버이고 다른 기계로 옮겨 갈 수 없기 때문이다. 시험 서버는 모두 루프백이라서 서브프로세스로 띄운 e2e 워커도 진짜 LAN 에 묻지 않는다. 다시 찾기가 실패하면 상태 파일을 덮어쓰지 않는다(F15, HO34). 증명하는 서버가 둘 이상이면 옮기지 않고 로그 한 줄을 남긴다(HO2).

4. `rcm worker --check` 는 `server-moved.json` 이 쓰이고 있으면 `server` 행에 아래 글을 보인다.

   ```
   using <B> (moved from <A> at <at>)
   ```

5. 클라이언트(`rcm run` 등)는 요청을 보내기 전에 상태 0 을 받으면 2 와 3 의 규칙을 따른다. 옮기면 stderr 에 한 줄을 적는다.

   ```
   server moved: <A> → <B>
   ```

6. `rcm run` 이 409 `handing_over` 를 받으면 거절로 끝내지 않고 5초마다 다시 보낸다(결정 588). 처음 한 번과 그 뒤 1분마다 stderr 에 아래 글을 적는다. 503 `handed_over` 를 받으면 2 의 규칙으로 옮겨서 보낸다. 상한은 없다. 교체에는 리스가 있어서 끝이 있다(결정 587). Ctrl-C 는 종료 130 이다.

   ```
   the coordinator is moving to another machine — waiting (Ctrl-C to stop)
   ```

7. `rcm wait`(결정 597)는 503 `handed_over` 의 `to_url` 을 받으면 다음 폴링을 그 주소로 보낸다. 짝지은 클라이언트는 증명받은 뒤에 보낸다. 같은 잡인지 확인하는 것은 2판 그대로다. 옮긴 서버에서 같은 잡 번호를 읽는다. 마지막으로 본 잡과 `preset` · `created_at` 이 같을 때만 기다리기를 이어 간다. 다르면 아래 글과 함께 종료 3 으로 끝난다. 마지막으로 본 잡이 없으면 옮기지 않는다. 알림이 없으면 2판처럼 60초 창 안에서 실패한 폴링마다 다시 찾는다.

   ```
   job <N> on <B> is not the job this command was waiting for
   ```

8. Rust 워커(rcmw)의 몫. rcmw 는 heartbeat 응답의 `handover.state` 가 `"retired"` 이거나 503 `handed_over` 에 `to_url` 이 있으면 `<worker data_dir>/server-moved.json` 을 쓴다. 그리고 지금의 다시 실행 길(`rust/rcmw/src/restart.rs`, 넘기기 문서의 `restart`)로 앞단 Python 을 다시 부른다. 앞단(`src/remote_ci_monitor/worker_launch.py` 의 `handoff`, `:321`)은 넘기기 전에 2 의 「시작할 때」 규칙으로 `server` 를 정해 넘긴다. rcmw 는 짝짓기를 하지 않는다. 그래서 짝짓지 않은 기기의 규칙대로 증명 없이 옮긴다.

9. 바뀌지 않는 것은 셋이다. `server = "auto"` 기기의 지금 동작(2판 HO10), 결정 309 · 310, `discover()` 다.

10. 버린 안은 셋이다.

    - (a) 설정 파일을 고쳐 쓰는 안: 한 번의 잘못된 알림이 영구가 된다. `server-moved.json` 은 설정이 바뀌면 무시되고 지워진다.
    - (b) 짝짓지 않은 기기도 mDNS 로 찾는 안: 증명 없이 토큰을 아무 응답자에게 보내게 된다.
    - (c) 2판의 「설정 키로 켠 기기만」.

### 4.3 옛 메인 A 쪽의 교체(결정 586 · 587 · 588 · 589, PR3)

교체 상태는 `server_state` 표의 키 `handover` 에 JSON 하나로 둔다. DB 판은 그대로다. 진행(바이트)은 메모리에만 둔다.

```
{v: 2, kind: "handover", id, state, target_name, target_pair_id, to_url, started_at, by, lease_until, offer_until, prior_paused, retire_hash, self_token_name, preflight}
```

상태는 아래와 같이 바뀐다.

```
(없음) --POST /api/handover--> offered --POST /api/handover/start--> copying --(B: 먼저 복사 끝)--> draining
   ^                              |                                    |                                  |
   +---- DELETE · 거절 · 리스/제안 만료 ------------------------------------------------------------------+
draining --(도는 · 취소 중 · 업로드 중 잡 0, 수집 · 업로드 중 묶음 0)--> sealed --POST /worker/handover/confirm--> retired
```

`pending` 은 B 쪽에만 있는 상태다(§4.6). 합치기(결정 584)는 같은 키에 `kind: "merge"` 로 둔다(§4.8).

1. `POST /api/handover` 는 admin 만 부른다. 본문은 `{target}` 이고 값은 토큰 이름이다. 대상은 `GET /api/handover/targets` 가 `eligible: true` 로 주는 이름이어야 한다. 아니면 409 `handover_bad_target` 과 `reason` 으로 답한다. 이미 상태가 있으면 409 `handover_active` 다. 받아들이면 상태는 `offered` 가 되고 `offer_until = now + 600s` 와 `retire_hash` 를 적는다. `retire_hash` 는 §4.6 「은퇴 증명」에서 설명한다.

2. `GET /api/handover/targets`(admin)는 `[{name, eligible, reason}]` 을 돌려준다. `reason` 은 셋 가운데 하나다. `unpaired` 는 짝 토큰이 아닌 것이고 Rust 워커가 여기에 든다. `down` 은 heartbeat 가 끊긴 것이다. `busy` 는 교체나 합치기 중인 것이다. Windows, 판, 디스크는 대상이 점검으로 답한다(4).

3. `handover: {id, state: "offered", role: "target"}` 은 대상의 heartbeat 응답에만 싣는다. 다른 워커에는 `sealed` 전까지 싣지 않는다.

4. 대상의 점검 답은 `POST /worker/handover/answer` 로 받는다. 대상 워커 토큰만 받고 다른 토큰에는 403 `handover_not_target` 으로 답한다. 본문은 아래와 같다.

   ```
   {id, ready: bool, code, to_url, missing: [{preset | notify | probe, name, path}], free_bytes, need_bytes}
   ```

   `ready: false` 면 A 는 상태를 지우고 결과를 `last` 로 남긴다. `GET /api/handover` 의 `last: {id, outcome: "refused", code, …}` 가 그것이다. 점검이 쓰는 자료는 `GET /worker/handover/plan?id=` 가 준다.

   ```
   {version, db_version, now, port, sizes: {db_bytes, files_bytes, files}, paths: [{kind, name, path}]}
   ```

5. `POST /api/handover/start`(admin)의 본문은 `{id}` 다. 상태가 `offered` 이고 답이 `ready` 일 때만 `copying` 으로 넘어간다. 이것이 H4 다.

6. 리스. 대상의 heartbeat 가 `handover: {id, phase, done_bytes, total_bytes}` 를 실을 때마다 `lease_until = now + 120s` 로 늘린다(F53). `offered` 에서는 `offer_until` 도 본다. 만료는 취소와 같다.

7. 쓰기 관문(결정 588). 관문이 걸리는 상태는 A 의 `draining` · `sealed` 와 B 의 `pending` 이다.

   - `/worker/*` 에는 409 를 쓰지 않는다(F51). 막힌 워커 요청에는 503 `{"code": "handing_over"}` 로 답한다. `draining` 에서는 `/worker/*` 를 그대로 둔다. 도는 잡이 끝나야 하기 때문이다. claim 은 `paused` 가 막는다. `sealed` 와 `pending` 에서는 `/worker/heartbeat` 와 대상의 `/worker/handover/*` 만 받고 나머지 `/worker/*` 는 503 이다.
   - API 쓰기(GET 과 HEAD 가 아닌 요청)는 허용 목록 밖이면 409 `{"code": "handing_over"}` 다. 허용하는 것은 `/api/handover*`, `POST /pair/hello`, `POST /api/eta` 다. `draining` 에서는 `POST /jobs/<id>/cancel` · `release-hold` 와, 이미 `uploading` 인 잡의 `tree/manifest` · `PUT tree` 도 허용한다. 막는 것은 `POST /jobs`, `pause` · `resume`, `/pair*` 의 쓰기, M5z 의 `POST /api/devices/remove`, 릴리스, `bump`, `recheck`, `gc`, `shelf rm` 이다.
   - 스토어 관문은 2판 그대로다(F47). 서버 안에서 잡을 만드는 길은 HTTP 관문을 지나지 않으므로 스토어에서도 막는다. `Store.create_job`(`store.py:2774`), `create_job_with_submission`(`store.py:2836`), `_next_attempt_tx`(`store.py:4013`)는 잡 행을 넣는 같은 트랜잭션에서 `handover` 행을 읽는다. 상태가 `sealed` 나 `pending` 이면 `StoreError("this coordinator is handing over — no new jobs")` 를 내고 행을 넣지 않는다. `sweep_checks` 는 `handover` 행이 있으면 그 회차를 건너뛴다.
   - `copying` 에는 관문이 없다. A 는 평소처럼 일한다.
   - 대상이 `offered` 나 `copying` 중에 M10 의 `POST /worker/leave`(M10 1판 `docs/m10-workplan.md:178`)를 보내면 A 는 교체를 먼저 취소하고 `last.code = "target_left"` 를 남긴다. 그 뒤 끊기를 그대로 처리한다. `draining` 부터는 위 규칙대로 503 `handing_over` 다.

8. 드레인과 봉인(결정 589). 대상이 heartbeat 의 `phase: "copied"` 로 「먼저 복사 끝」을 알리면 상태는 `draining` 이 된다. 같은 트랜잭션에서 지금의 `paused` 를 `prior_paused` 에 담는다. `paused` 가 없으면 `by = "handover"` 로 건다. 도는 잡, 취소 중인 잡, 업로드 중인 잡, 수집 · 업로드 중인 묶음이 모두 0 이 되면 janitor 주기나 다음 heartbeat 가 봉인한다. 봉인의 순서는 아래와 같다.

   - ① 같은 트랜잭션에서 `handover` 행을 `sealed` 로 바꾸고 A 자신의 워커 토큰 행을 만든다. `add_paired_token(self_name, kind="worker", pool=DEFAULT_POOL, pair_id=<새>, …)` 를 쓴다(F54). 풀은 로컬 레인의 풀 기본값과 같다(`core/model.py:79`, `:671`). 이름은 A 의 응답기 이름이고 겹치면 `-2` 처럼 번호를 붙인다.
   - ② `_copy_database` 로 사본을 만들고 `_verify_copy` 로 검증한다. 사본은 `<data_dir>/handover/<id>/rcm.sqlite3` 에 두고 폴더는 0700 이다.
   - ③ 마지막 파일 목록을 만든다(§4.4).
   - ④ 토큰 원문과 `pair_id` 를 `<data_dir>/handover/<id>/self-worker.json`(0600)에 쓴다.

   ②~④ 가 실패하면(ENOSPC 등) 상태와 자기 토큰 행을 지우고 `prior_paused` 를 되돌리고 폴더를 지운다. 그러면 A 는 그대로 메인이다(HO49).

9. `DELETE /api/handover?id=`(admin)는 `retired` 전의 어느 상태에서든 교체를 취소한다. 같은 트랜잭션에서 행을 지우고 `prior_paused` 를 되돌린다. 자기 토큰 행이 있으면 그것도 같은 트랜잭션에서 지운다. `retire.secret` 과 `handover/<id>/` 도 지운다. 대상은 다음 heartbeat 에 `handover` 가 없는 것을 보고 되돌림을 한다(§4.5). 상태가 `retired` 면 409 `handover_retired` 다.

10. 대상의 받기 라우트는 다섯이고 대상 워커 토큰만 받는다.

    - `GET /worker/handover/files?id=&phase=copy|final`: `[{path, size, mtime_ns}]` 을 준다.
    - `GET /worker/handover/file?id=&path=`: 목록에 있는 경로만 준다. 아니면 404 다. 경로 조작을 막으려는 것이다.
    - `GET /worker/handover/sum?id=&path=`: A 가 보내면서 잰 sha256 을 준다.
    - `GET /worker/handover/db?id=`: `sealed` 에서만 답한다. 사본과 sha256 을 준다.
    - `GET /worker/handover/boxes?id=`: `sealed` 에서만 답한다. §4.4 의 상자들을 준다.

11. `POST /worker/handover/confirm`(대상 워커 토큰)의 본문은 `{id, proof}` 다. `proof` 는 `pair_mac(pair_key, "rcm-handover-confirm-v1", id, to_url)` 이고 B 가 `key_box` 를 열었다는 증명이다. 증명이 틀리면 403 `handover_bad_proof` 다. 상태가 없거나 id 가 다르면 409 `no_handover` 다. 맞으면 §4.6 의 은퇴로 넘어간다.

12. `GET /api/handover`(admin)는 아래를 돌려준다.

    ```
    {handover: {id, kind, state, target, to_url, phase, done_bytes, total_bytes, running, uploading, bundles_busy, preflight, lease_until} | null, last}
    ```

    `/api/health` 에는 키 `handover: {state, id} | null` 을 더한다. `/api/status` 에는 누구나 읽는 요약인 키 `handover` 를 더한다. 값은 `{state, target, to_url, phase, done_bytes, total_bytes}` 이거나 `null` 이고 비밀은 없다.

13. `rcm token` 은 서버를 거치지 않고 DB 를 직접 연다(F30). 그래서 `handed-over.json` 이 있거나 `handover` 행이 `draining` · `sealed` · `pending` 이면 종료 2 로 끝난다(HO60).

### 4.4 무엇을 어떻게 옮기나(결정 590 · 593)

**옮기는 것(결정 593, 확정 「전부」).** 옮기는 것은 아래 다섯이다.

1. DB. 봉인 사본을 `/worker/handover/db` 로 받고 sha256 을 견준다.
2. `data_dir` 의 모든 파일. 다만 `HANDOVER_SKIP` 은 뺀다. `workspaces/`, `mirrors/`, `handover/`, `.handover-*`, `rcm.sqlite3*`, `*.part`, `*.tmp`, `.manifest.json.tmp` 다. DB 는 1 로 옮기므로 여기서 뺀다. 그래서 `jobs/`(로그와 대기 잡의 입력), `blobs/`, `artifacts/`, 기본 보관함 `<data_dir>/shelf`, `<data_dir>/worker-binaries`(F56)가 들어간다.
3. `shelf_dir` 가 data_dir 밖이면 그 폴더 전체를 표식 `.rcm-shelf` 까지 B 의 `<data_dir>/shelf` 로 옮기고 설정의 `shelf_dir` 를 지운다(F57).
4. `worker_binaries_dir` 가 data_dir 밖이면 그 폴더를 B 의 `<data_dir>/worker-binaries` 로 옮기고 설정을 그 경로로 고친다(F56 · F68).
5. 상자. 대상의 K 로 잠그고 `GET /worker/handover/boxes` 로 준다. `key_box` 는 `pair.key` 다. `SEALED_DATA_PATHS` 의 파일도 상자에 담는다. 이 목록은 `pair.key` 와 `ssh/` 다. `ssh/` 는 M10 이 머지되면 있는 폴더다(F62). `config_box` 는 `server.toml` 과 include 파일 전부이고 설정 폴더 밖의 include 도 든다. `secrets_box` 는 저장소마다 `<config_dir>/secrets/<repo>/` 의 파일이다(F55). `creds_box` 는 저장소마다 `token_file` 의 내용이다(F55).

`SEALED_DATA_PATHS` 의 파일은 data_dir 안에 있는데 `HANDOVER_SKIP` 에는 없다. 이 파일을 2 의 평문 목록에서 빼는 규칙은 재료에 없음. HO66 은 상자 밖의 응답에 `pair.key` 의 바이트가 없기를 요구한다.

**먼저 복사하고 멈춘 뒤에는 차이만.** `copying` 에서 B 는 `phase=copy` 목록의 파일을 받는다. 그동안 A 는 평소처럼 일한다. `sealed` 뒤에는 `phase=final` 목록과 견주어 `(size, mtime_ns)` 가 바뀐 파일과 새 파일만 다시 받는다. 없어진 파일은 받은 자리에서 지운다. B 는 파일마다 받으면서 sha256 을 재고 `/worker/handover/sum` 이 주는 A 의 값과 견준다. A 는 보내면서 재므로 파일을 다시 읽지 않는다. 진행은 heartbeat 의 `done_bytes/total_bytes` 에 실려 A 의 `GET /api/handover` 로 가고 웹의 진행 막대에 보인다.

**상자.** 상자의 모양은 2판 그대로다. K 는 대상 기기의 `pair_secret` 이고 A 는 `derive_pair_secret(pair.key, pair_id)` 로 구한다(F35 · F54). 상자는 `core/handover.py` 의 순수 함수 `seal_box(k, label, box_id, nonce, plaintext)` 로 잠그고 `open_box(...)` 로 연다.

- 키 흐름 블록 i = `HMAC-SHA256(K, enc("rcm-handover-box-v1", label, box_id, nonce_hex, str(i)))`
- 암호문 = 평문 XOR 키 흐름
- 꼬리표 = `pair_mac(K, "rcm-handover-tag-v1", label, box_id, nonce_hex, ciphertext_hex)`

`open_box` 는 꼬리표를 `same_mac` 으로 먼저 본다. 틀리면 평문을 돌려주지 않고 예외를 낸다(HO45). `nonce` 는 상자마다 16바이트 난수다. 순수 함수는 `nonce` 를 인자로 받는다(결정 311 의 순수 계층 규칙). 상자에는 작은 파일만 담는다. 키, 설정, 비밀이다. 큰 파일은 평문 LAN 으로 간다. 오늘의 산출물 내려받기와 같다.

**B 의 `server.toml` 다시 쓰기.** `bind = "0.0.0.0"`, `advertise = true` 로 쓴다. `port` 는 B 가 고른 포트, `data_dir` 은 B 의 자리, `lanes` 는 B 워커의 `lanes` 다. `shelf_dir` 와 `worker_binaries_dir` 는 위의 3 과 4 를 따른다. `public_url` 은 호스트가 A 의 주소나 A 의 호스트 이름이면 B 의 `to_url` 로 바꾼다. 아니면 지우고 점검 답의 `missing` 에 `{kind: "public_url"}` 로 적는다(R12). include 는 B 의 `<config dir>/included/<원래 이름>` 에 두고 경로를 고친다. `[[repos]]` 의 `token_file` 은 B 의 `<config dir>/repo-tokens/<repo>.token`(0600)에 두고 경로를 고친다.

**옮길 수 없는 것은 시작 전에 화면에(R22 · H9).** 프리셋의 argv[0], `[[notify]]` 의 argv, `[[probes]]` 의 argv 가 절대 경로이고 위의 자리(data_dir · 설정 폴더 · 보관함 · 워커 바이너리) 밖이면 B 가 그 경로를 직접 본다. 없으면 점검 답의 `missing` 에 넣는다. 교체는 막지 않는다. 화면이 「이 프리셋은 새 메인에서 돌 수 없다」로 보이고 사람이 「바꾸기 시작」을 누를지 정한다.

**신뢰 모델(결정 590, 확정).** 상자는 대상의 K 로만 연다. 받는 라우트는 그 교체의 대상 워커 토큰만 받는다. 교체는 A 의 관리자만 시작한다. 웹 버튼이나 뒷길 CLI 의 admin 토큰이 그 길이다. 그래서 짝지은 기기 하나의 K 와 토큰이 털린 것만으로는 신원 키를 받을 수 없다. 관리자가 그 기기를 대상으로 교체를 시작해야 한다. 2판보다 좁다.

버린 안은 넷이다.

- 2판의 「보관함 · 비밀 · 자격 · 바이너리는 안 옮김」: 확정 「전부」로 버렸다.
- 봉인 뒤에 한 번에 전부 복사하는 안: 옛 메인이 오래 얼어 있다. 오너가 「먼저 복사하고 마지막에 차이만」의 검토를 청했다.
- 0600 파일을 모두 상자로 옮기는 안: umask 가 077 이면 50 GiB 보관함까지 상자에 든다. 상자는 HMAC 블록 하나에 32바이트라 느리다. 속도는 `—` 다.
- 큰 파일을 sha256 목록으로 먼저 재는 안: 봉인 중에 파일을 다시 읽게 된다.

### 4.5 새 메인 B 쪽: 워커 안의 러너(결정 586 · 594 · 595, PR4)

러너는 B 의 `rcm worker`(Python) 안에서 도는 `become.py` 의 `HandoverRunner` 다. 사람은 B 에서 아무것도 치지 않는다.

1. 받기. heartbeat 응답의 `handover.role` 이 `"target"` 이면 러너를 띄운다. 한 번에 하나만 띄운다.

2. 점검(`offered`). `/worker/handover/plan` 을 받아 본다. 거절 코드는 여섯이다.

   - `target_windows`(결정 585)
   - `target_version_differs`: A 의 `version` 이 이 빌드와 다르다. 따라가기가 곧 맞춘다(F67).
   - `target_clock_skew`: 시계 차가 3600초를 넘는다.
   - `target_disk_short`: 여유가 `files_bytes + 2 × db_bytes + min_free_bytes` 보다 작다(`config.py:112`).
   - `target_would_overwrite_service`(F37)
   - `target_production`: 가드가 지키는 운영 자리다(F38).

   포트는 A 의 `port` 가 B 에서 비어 있으면 그것을 쓴다. 아니면 8787 부터 빈 포트를 고른다. 그래서 `to_url = http://<A 가 본 B 의 LAN 주소>:<port>` 다. B 는 A 가 heartbeat 응답에 실어 준 `seen_addr` 를 쓴다. 결정 404 를 지키면서 B 의 주소를 아는 길이다. `missing` 목록은 §4.4 대로 만든다. 답은 `POST /worker/handover/answer` 로 보낸다.

3. `copying`. `_begin_finishing("handover")` 를 부른다(F60). 그러면 B 의 레인은 새 claim 을 멈추고 도는 잡을 끝낸다. `phase=copy` 파일을 `<B data_dir>/.handover-<id>/` 에 받는다. 끝나면 heartbeat 에 `phase: "copied"` 를 싣는다. B 의 워커는 도는 잡이 끝날 때까지 A 의 claim 을 하지 않는다.

4. `sealed` 를 보면 DB, `phase=final` 의 차이, 상자를 받는다. 실패하면 되돌림을 한다. ENOSPC, sha256 다름, 꼬리표 틀림이 그런 실패다.

5. `place`. 순서는 2판 그대로다(r1-a #4).

   - ① `<B data_dir>/handover-in.json` 을 먼저 쓴다. 내용은 `{id, from_url, prior_paused, retire_hash, self_token_name, worker_service, confirm_sent: false, retired_proof: null, old_main_last_seen, live: false}` 다. 0600 으로 쓰고 임시 파일, `fsync`, `os.replace` 의 순서를 따른다.
   - ② B 에 `server.toml` 과 `rcm.sqlite3` 가 이미 있으면 `<config dir>/handover-replaced-<id>/` 와 `<data_dir>.before-<id>` 로 옮겨 둔다(R19).
   - ③ 받은 DB 와 파일을 자리로 옮긴다.
   - ④ `pair.key` 를 F19 의 순서로 쓴다.
   - ⑤ 상자의 비밀, 자격, 설정을 놓는다.
   - ⑥ 러너 상태를 `<worker data_dir>/handover-run.json` 에 `{id, server_data_dir, server_config, step}` 으로 쓴다.

6. `services`. M8 PR3 의 등록 함수로 B 의 서버 서비스를 설치하고 시작한다. B 의 워커 서비스는 아직 내리지 않는다. 러너가 그 안에 있기 때문이다. 워커 서비스는 B 의 서버가 live 가 된 뒤에 서버가 내린다(§4.6).

7. `wait_pending`. B 의 `/api/health` 가 `handover.state == "pending"` 으로 답할 때까지 최대 60초를 기다린다. 그렇게 답하지 않으면 되돌림을 한다(HO50).

8. `commit`. `handover-in.json` 에 `confirm_sent: true` 를 먼저 쓰고 `POST /worker/handover/confirm` 을 보낸다. 답의 `retired_proof` 를 `handover-in.json` 에 쓴다. 그러면 B 의 서버가 스스로 live 가 된다(§4.6). 답이 409 `no_handover` 면 되돌림을 한다. 답이 없으면 heartbeat 와 같은 confirm 을 30초 동안 다시 보낸다. 유예 중인 A 는 같은 답을 준다.

9. 되돌림. 한 곳에 정의한다. 이 절에서 「되돌림」이라고 적은 곳에서는 아래를 차례로 한다.

   - ① B 의 서버 서비스가 있으면 멈추고 지운다.
   - ② `data_dir` 를 `<data_dir>.failed-<id>` 로 옮긴다.
   - ③ 이 러너가 쓴 설정을 `<config dir>/handover-failed-<id>/` 로 옮긴다.
   - ④ 5 의 ②에서 옮겨 둔 것을 제자리로 되돌린다.
   - ⑤ A 에 상태가 있으면 `POST /worker/handover/abort {id, code}` 를 보낸다. A 는 `DELETE` 와 같이 처리하고 `last` 에 코드를 남긴다.
   - ⑥ `_begin_finishing` 은 되돌릴 수 없다. 그래서 워커는 지금의 다시 실행 길(드레인 뒤 같은 PID 로 다시 실행, `remote_worker.py:6-10`)로 평소 워커가 된다. 종료 0 으로 끝내면 launchd 와 systemd 가 다시 띄우지 않기 때문이다(F28).

   화면은 `last` 로 이유를 보인다.

10. 다시 시작. 워커가 재시작했거나 B 가 재부팅한 경우다. 러너는 `handover-run.json` 을 읽고 아래 표로 다음에 할 일을 정한다. 「〃」는 윗줄과 같다는 표시다.

| `handover-in.json` | A 의 heartbeat `handover` (또는 안 닿음) | 다음 |
|---|---|---|
| `live: true` | (보지 않음) | 러너 상태 지움, 끝 |
| `retired_proof` 있음 | (보지 않음) | B 의 서버가 live 하기를 기다림 |
| `retired_proof` 없음 | `retired` · 같은 id(유예 중, 대상에게는 `retired_proof` 를 싣는다) | 증명을 저장 |
| 〃 | `sealed` · 같은 id | 4 부터 다시(덮어씀) → 6 → 7 → 8 |
| 〃 | 상태 없음 · 다른 id | A 는 은퇴하지 않았다 → 되돌림 |
| `confirm_sent: false` | 안 닿음 | A 는 확인을 받은 적이 없어 은퇴할 수 없다 → 되돌림 |
| `confirm_sent: true` | 안 닿음 | 모름 → B 는 `pending` 으로 남고 화면이 「옛 메인 없이 시작」을 보인다(H5). 옛 메인의 워커가 접속하면 저절로 풀린다(§4.6) |

11. 진행과 리스. 러너의 단계와 바이트를 워커의 heartbeat 가 싣는다(§4.3 6). heartbeat 가 리스 지킴이다. 2판의 따로 도는 지킴이 스레드는 없앤다. heartbeat 스레드가 같은 일을 한다.

12. 뒷길 CLI `rcm become-coordinator`. B 에서 친다. 플래그는 다섯이다.

    - `--server URL`: A 의 주소다. 기본은 이 기기 `worker.toml` 의 `server` 이고 `server-moved.json` 의 규칙을 적용한다.
    - `--config PATH`: `worker.toml` 의 경로다.
    - `--yes` · `--cancel` · `--old-main-gone`: 아래에서 설명한다.

    admin 토큰은 `RCM_TOKEN` 이나 TTY 의 `getpass` 로 받는다. 명령이 하는 일은 이렇다. 먼저 `GET /api/whoami` 를 워커 토큰으로 불러 이 기기 워커 토큰의 이름을 안다. 다음으로 `POST /api/handover {target}` 을 보낸다. 점검 답을 찍고 TTY 에서 y/N 으로 묻는다. `--yes` 면 묻지 않는다. 비TTY 인데 `--yes` 가 없으면 종료 2 다. 그다음 `POST /api/handover/start` 를 보내고 `GET /api/handover` 로 2초마다 진행을 한 줄로 보인다.

    실행은 늘 워커 안의 러너가 한다. 이 명령은 같은 API 를 부르고 지켜볼 뿐이다. 이 기기의 워커가 돌고 있지 않으면 점검 답이 오지 않는다. 그때는 아래 글과 함께 종료 1 로 끝난다.

    ```
    the worker on this machine is not running — start it first
    ```

    `--cancel` 은 `DELETE` 를 보낸다. `--old-main-gone` 은 B 의 `POST /api/handover/live {id, old_main_gone: true}` 를 부른다. 종료 코드는 아래와 같다.

    | 코드 | 뜻 |
    |---|---|
    | 0 | live |
    | 1 | 거절 · 취소 · 되돌림(A 가 메인) |
    | 2 | 사용법 |
    | 3 | 모름 |
    | 130 | Ctrl-C(`DELETE` 한 번 뒤) |

13. 버린 안은 둘이다.

    - B 의 명령이 실행까지 하는 안(2판): 오너의 답 Q2 (b) 로 버렸다.
    - 러너를 따로 떠도는 프로세스로 두는 안: launchd 와 systemd 가 워커 서비스를 내릴 때 같이 죽는다. launchd 는 프로세스 그룹을, systemd 는 `KillMode=control-group` 을 쓴다. 워커 서비스를 B 의 서버가 live 가 된 뒤에 내리는 것도 같은 이유다.

### 4.6 커밋 지점 · 대기 · 은퇴 · 서브가 되는 옛 메인(결정 591 · 592)

**은퇴 증명(결정 591).** 2판의 약점을 닫는다. A 는 `POST /api/handover` 를 받을 때 일회용 비밀 R 을 만든다. R 은 `secrets.token_bytes` 로 만든 32바이트다. A 는 R 을 `<data_dir>/handover/<id>/retire.secret`(0600)에만 두고 DB 에 넣지 않는다. 그래서 봉인 사본에도 R 이 없다. 행에는 `retire_hash = sha256(R)` 을 hex 로 적는다. B 는 DB 사본의 `retire_hash` 로 `sha256(retired_proof) == retire_hash` 를 본다. B 는 `pair.key` 를 가져도 R 을 만들 수 없다. A 는 커밋 지점인 ① 뒤에만 R 을 내준다.

**둘째 증거.** 3판에서 더했다. 봉인 때 만든 A 의 자기 워커 토큰(`self_token_name`)은 DB 사본에 sha256 행으로만 있다. 원문은 A 의 `self-worker.json` 에만 있고 A 는 은퇴한 뒤에만 그 토큰으로 워커를 띄운다. 그래서 대기 B 에 그 토큰으로 온 `/worker/*` 요청이 인증을 통과하면 「A 가 은퇴했다」는 증거다. B 는 그 요청을 보고 live 가 된다. confirm 의 답을 잃어도 대개 사람 손 없이 풀린다.

**B 의 대기.** `serve()` 는 DB 를 연 뒤 App 으로 넘어가기 전에 `<data_dir>/handover-in.json` 을 본다. 갈래는 2판 그대로 셋이다.

- 파일의 id 와 DB 의 `handover` 행의 id 가 같고 행이 `sealed` 다. 서버는 행을 `pending` 으로 바꾸고 대기로 뜬다. 행이 이미 `pending` 이면 대기 B 가 다시 시작한 것이고 그때도 대기로 뜬다.
- 파일이 `live: true` 이고 행이 없다. 파일을 지우고 보통으로 뜬다.
- 그 밖이다. 아래 글과 함께 종료 2 로 끝난다.

```
cannot start server: handover-in.json (handover <id>) does not match this database
```

파일이 `live: true` 인데 행이 아직 `pending` 인 경우는 위 셋에 없다. live 가 되는 순서의 ①과 ② 사이에서 끊기면 이렇게 남는다. 이때 어느 갈래로 가는지는 재료에 없음.

대기 동안에는 아래와 같다.

- 관문이 요청을 막는다. `/worker/*` 는 503 이고 API 쓰기는 409 다.
- 응답기를 켜지 않는다(F65).
- 스토어 관문이 잡 행을 넣지 않는다.
- `paused` 행 때문에 레인이 잡을 집지 않는다.
- 같은 신원 검사를 하지 않는다.
- `/api/status` 의 `handover.state` 는 `"pending"` 이고 `old_main_reachable` 을 함께 싣는다. 파일의 `old_main_last_seen` 이 60초 안이면 참이다.

**B 가 live 가 되는 길.** 길은 셋이다.

- (a) `handover-in.json` 의 `retired_proof` 가 해시와 맞는다. 서버가 1초마다 파일을 본다.
- (b) 자기 토큰으로 온 요청이다. 위의 둘째 증거다.
- (c) `POST /api/handover/live {id, old_main_gone: true}`(admin)다. H5 이고 화면의 버튼이 부른다. `old_main_reachable` 이 참이면 409 `handover_old_main_alive` 로 거절한다. A 가 살아 있는데 누르는 것을 장치로 막는 것이다.

증명이 틀리면 403 `handover_bad_proof` 다(HO53). live 가 되는 순서는 이렇다. ① `handover-in.json` 에 `live: true` 를 쓴다. ② 한 트랜잭션으로 행을 지우고 `paused` 를 `prior_paused` 로 되돌린다. ③ 파일을 지운다. 그 뒤 응답기를 시작하고 레인을 깨운다. ④ B 의 옛 워커 서비스(`worker_service`)를 M8 PR3 의 함수로 멈추고 끈다(결정 595).

**결정 404 를 지키는 법.** B 의 서버는 A 에 묻지 않는다. A 가 살아 있는지는 B 의 워커 안의 러너가 heartbeat 로 알고 파일에 적는다.

**A 의 은퇴.** 확인을 받으면 A 는 한 잠금 안에서 아래를 차례로 한다.

- ① `handed-over.json` 에 `{v: 1, kind: "handover", id, to_url, at}` 을 쓴다. 0600 으로 쓰고 `fsync`, `os.link`, 폴더 `fsync` 의 순서를 따른다. 이것이 커밋 지점이다.
- ② 행을 `retired` 로 바꾼다.
- ③ `{state: "retired", retired_proof: R}` 로 답한다.
- ④ goodbye 를 보낸다(F34).
- ⑤ 30초 유예를 둔다. 그동안 `GET /api/handover`, `GET /api/health`, 대상의 heartbeat, 같은 confirm 에만 답한다. 대상의 heartbeat 응답에는 `retired_proof` 를 싣고 같은 confirm 에는 같은 답을 준다. 나머지에는 503 `{"code": "handed_over", "to_url"}` 로 답한다.
- ⑥ 서브가 된다(결정 592). `self-worker.json` 으로 `worker.toml` 을 쓴다. `server` 는 `to_url` 이고 토큰 파일을 둔다. `pair_secret` 은 `derive_pair_secret(pair.key, pair_id)` 이고 `lanes` 는 A 의 `[server] lanes` 이며 `name` 은 자기 토큰의 이름이다. 이미 `worker.toml` 이 있으면 `worker.toml.before-<id>` 로 옮겨 둔다. 다음으로 M8 PR3 의 함수로 워커 서비스를 설치하고 시작한다. 자기 서버 서비스는 끄기만 한다. launchd 와 systemd 모두 `disable` 이다. 멈추지는 않는다. 지금 프로세스가 곧 끝나기 때문이다. 마지막으로 서버를 닫고 종료 0 으로 끝난다. 종료 0 이라서 서비스가 다시 띄우지 않는다(F28).

**은퇴한 A 를 다시 시작.** `rcm serve` 는 포트를 잡기 전에 `handed-over.json` 을 본다. 있으면 stderr 에 아래 글을 적고 종료 0 으로 끝난다(HO1).

```
this data_dir handed the coordinator over to <to_url> on <at>; this machine is a worker of it now
```

**A 로 되돌아가는 길.** 2판 그대로이고 H10 이다. A 가 은퇴의 ①을 지난 뒤 B 가 live 가 되지 못했고 B 를 잃은 경우의 길이다. 사람이 A 의 `handed-over.json` 을 지운다. 새 문서 절 «When the coordinator is gone» 이 이 길을 적는다. 다음 `rcm serve` 는 행이 `retired` 면 아래 로그를 남기고 행을 지운다. `prior_paused` 를 되돌리고 자기 토큰 행을 폐기한다. 같은 신원 검사(결정 598)는 그 뒤에 돈다.

```
handover <id> to <to_url> was undone (handed-over.json removed) — this server is the coordinator again
```

버린 안은 넷이다.

- B 를 먼저 live 로 띄우고 A 를 나중에 내리는 안(2판 그대로): 그 사이에 두 메인이 둘 다 일을 받는다.
- A 를 먼저 내리고 B 를 나중에 띄우는 안(2판 그대로): B 가 못 뜨면 메인이 0대이고 A 의 상태가 이미 B 쪽에만 있다.
- 은퇴 증명을 `pair.key` 의 MAC 으로 만드는 안(2판): B 가 만들 수 있다.
- B 의 서버가 A 에 직접 묻는 안: 결정 404 에 어긋난다.

### 4.7 본선인 웹 화면(결정 586 · 596, PR5)

화면 파일은 이렇게 나눈다. M5z PR3 이 「근처 기기」 탭의 「연결된 기기」 줄을 그린다. M12 가 요약과 보드를 맡고 M5w 가 근처 기기 검색을 맡는다. M9 PR5 는 기기 줄의 버튼 하나, 새 대화상자 하나, 새 띠 하나, 옮겨 감 처리만 그린다.

1. 기기 줄의 버튼. 관리자에게만 보이고 M5z PR3 의 줄 안에 둔다. `GET /api/handover/targets` 의 `eligible` 이 참이면 「메인으로 바꾸기」를 보인다. 아니면 흐린 버튼과 이유를 보인다. `unpaired` 의 이유는 「짝지은 기기만 메인이 될 수 있다」이고 `down` 의 이유는 「연결이 끊겼다」다. `busy` 의 글은 재료에 없음. 진행 중인 교체가 있으면 모든 줄에서 버튼을 숨긴다.

2. `<dialog id="handover-dialog">`. 단계는 넷이다.

   - 점검. 버튼을 누르면 `POST /api/handover` 를 보내고 「<B> 가 확인하는 중」을 보인다. `GET /api/handover` 를 2초마다 부른다.
   - 점검 결과. 옮길 것과 바이트를 보인다. DB, 로그와 입력, 산출물, 보관함, 워커 바이너리, 비밀 상자의 개수다. 「새 메인에서 돌 수 없는 것」에는 `missing` 을 보인다. 프리셋 · 알림 · 프로브의 이름과 경로, 그리고 `public_url` 이다. 「옛 메인은 새 메인의 서브가 된다」와 「복사하는 동안 이 메인은 평소처럼 일하고, 잡을 멈추는 것은 마지막 차이를 옮기는 동안뿐이다」도 보인다. 버튼은 「바꾸기 시작」(H4)과 「닫기」다. 「닫기」는 `DELETE` 를 보낸다. 거절이면 코드별 이유 글과 「닫기」를 보인다.
   - 진행. 단계 이름과 진행 막대(`done_bytes/total_bytes`)를 보인다. 단계 이름은 복사 중, 도는 잡 N 개를 기다리는 중, 봉인, 마지막 차이, 새 메인 시작, 끝이다. 「취소」는 `DELETE` 를 보내고 `retired` 전까지 누를 수 있다.
   - 끝. 「메인이 <B> 로 옮겨졌다」를 보이고 3 의 이동을 한다.

3. 옮겨 감. 상태 조회나 SSE 가 503 `handed_over` 를 받으면 「메인이 <to_url> 로 옮겨졌다 — 이동합니다」를 보이고 `<to_url>/#/moved/<token>` 으로 간다. 은퇴 유예 동안에는 `/api/status` 도 503 이다(§4.6). 토큰은 있을 때만 base64url 로 싣는다. 새 출처의 `app.js` 는 시작할 때 `#/moved/` 를 읽어 `rcm.token` 에 넣고 `history.replaceState` 로 주소창에서 토큰을 지운다. 조각이라서 토큰은 서버로 가지 않는다. 토큰이 없으면 그냥 간다.

4. 띠 `<div id="coordinator-banner">`. 요약 앞에 두고 누구에게나 보인다. `draining` · `sealed` 면 「메인을 <B> 로 옮기는 중 — 새 작업은 잠시 기다린다」를 보인다. B 가 `pending` 이면 「새 메인으로 바뀌는 중 — 옛 메인의 확인을 기다린다」를 보인다. `pending` 이고 `old_main_reachable == false` 면 관리자에게 버튼 「옛 메인 없이 시작」(H5)을 보인다. 누르면 확인 `<dialog>` 가 「옛 메인이 꺼진 것을 확인했을 때만 — 아니면 메인이 둘이 되어 같은 잡이 두 번 돈다」를 보인다. 띠의 「다른 메인」 줄과 「같은 신원」 줄은 PR6 이 그린다.

5. 반응형. 375px 에서 대화상자와 띠에 가로 스크롤이 없다. M12 의 휴대폰 규칙과 같다.

6. 글은 `i18n.js` 의 EN · KO 두 표에 둔다. 확인 창은 `<dialog>` 규칙을 따른다(F59).

7. 버린 안은 둘이다.

   - 기기 목록 라우트(M5z 의 `GET /api/devices`)에 자격 키를 더하는 안: M5z 의 동결 계약을 바꾼다.
   - 옮겨 갈 때 토큰을 쿼리 문자열로 싣는 안: 서버 로그에 남는다.

### 4.8 같은 망의 다른 메인과 같은 신원(결정 584 · 598, PR6)

1. 망 찾기. 광고하는 서버(`advertise_enabled`, F42)는 기동한 뒤 `OTHER_COORDINATOR_SEARCH_SECONDS = 60` 마다 `search_servers` 를 부른다. 교체 중, 합치기 중, 대기 B 는 건너뛴다. 자기 응답기의 이름과 포트는 뺀다(F58). 후보는 최대 8개이고 후보마다 `Store.paired_token_ids()` 의 첫 `pair_id` 로 hello 를 보낸다. 자기 키로 맞으면 `same_identity: true` 다. 결과는 `/api/status` 의 키 `coordinators_seen: [{name, url, version, same_identity}]` 에 싣는다(F64). 찾기가 막히면 이전 값을 지우지 않고 로그 한 줄을 남긴다. 로그는 1시간에 한 번만 남긴다.

2. 다른 메인(`same_identity: false`). 띠에 「이 망에 다른 메인 <name> (<url>) 이 있다 — 메인이 둘이면 작업이 나뉜다」를 보이고 관리자에게 버튼 「이 메인을 <name> 에 합치기」를 보인다. 이 메인의 기기 수와 대기 잡 수를 같이 보인다. 둘 가운데 기기가 적은 쪽에서 누르기를 권한다.

3. 합치기. `POST /api/merge {url}`(admin)을 받으면 행 `{kind: "merge", state: "merging", to_url}` 을 둔다.

   - `merging` 에서 `POST /jobs` 는 409 `handing_over` 다. 클라이언트는 기다렸다 따라간다(§4.2 6). claim 은 멈추지 않는다. 남은 대기 잡을 이 메인에서 다 돌린다. 그래서 잃는 잡이 없다. 도는 잡, 대기 잡, 업로드가 0 이면 다음으로 넘어간다. 예약 잡이 남아 있을 때 어떻게 하는지는 재료에 없음.
   - 승인. M5w 의 노크 클라이언트(`knock_client.py`)로 `to_url` 에 노크하고 코드를 띠와 `<dialog id="merge-dialog">` 에 보인다. 글은 「<name> 의 웹 「근처 기기」 에서 이 코드를 친다」다(H3). 성공하면 받은 토큰과 `pair_secret` 으로 `worker.toml` 을 쓰고 워커 서비스를 설치하고 시작한다. 그다음 자기 서버 서비스를 끄고 `handed-over.json` 에 `{kind: "merge", to_url, at}` 을 쓴 뒤 서버를 종료 0 으로 끝낸다. 시작할 때 이 표식이 있으면 HO1 과 같이 종료 0 으로 끝난다.
   - 이 메인의 기록(DB · 로그)은 이 메인의 `data_dir` 에 남는다. 신원이 달라서 옮기지 않는다. 이 메인에 짝지어 있던 다른 기기들은 새 메인에서 다시 승인받아야 한다. 화면이 미리 그 수를 보인다(H3). 신원이 다르므로 보안상 필요한 승인이다.
   - 취소. 노크가 성공하기 전에는 `DELETE /api/handover?id=` 로 `merging` 을 푼다.

4. 같은 신원(`same_identity: true`). 두 사본이 같은 큐를 돌릴 수 있는 경우다.

   - 시작할 때. 2판의 결정 598 그대로이고 확정 Q4 (a) 다. `serve()` 는 `pair.key` 를 읽은 뒤 App 으로 넘어가기 전에 이 검사를 한다. 광고하는 서버이고 짝 토큰이 있으며 대기가 아닐 때만 찾는다. 후보마다 `Store.paired_token_ids()` 의 첫 `pair_id` 로 hello 를 보내고 MAC 을 자기 키로 검증한다. 후보는 최대 8개다. 증명하는 서버가 있으면 아래 글과 함께 종료 2 로 끝난다.

     ```
     cannot start server: the server at <address> proves this server's identity — a copied or restored data_dir is not supported (decision 289); stop one of them
     ```

     `search` 는 `serve()` 의 인자로 받는다. 서명은 `serve(config, *, debug=False, search=None)` 이다. 주지 않으면 `mdns.search_servers` 를 쓰고 단위 시험은 대역을 준다. 광고하지 않는 서버는 검사하지 않는다. bind 가 루프백이라 기본으로 광고하지 않는 서버와 `advertise = false` 인 서버가 그렇다. 찾기가 막혔으면 아래 로그 한 줄을 남기고 시작한다.

     ```
     could not check for another copy of this server on the network: <errno>
     ```

     이 검사는 기동 진행에 새 단계 `identity` 로 찍는다. 값은 `checked` · `skipped: advertise off` · `skipped: no paired tokens` · `skipped: pending` · `blocked: <errno>` 가운데 하나다. 기동 단계 수 `STARTUP_STEPS` 는 12 에서 13 이 된다(`server.py:371`). 이 검사가 막는 것은 셋이다. 교체 없이 죽었다가 돌아온 옛 메인, 다른 컴퓨터에 복원한 같은 `data_dir`, 교체 전의 백업을 다른 곳에 복원한 서버다. 같은 망에 있고 두 서버가 둘 다 광고할 때만 막는다.
   - 실행 중. 3판에서 더했고 추천이다. 1 의 찾기가 같은 신원을 보면 그 서버는 스스로 `paused` 를 `by = "identity_conflict"` 로 건다. 띠에는 빨간 줄 「같은 신원의 서버 <url> 이 또 있다 — 하나를 멈춘다. 둘 다 같은 잡을 돌릴 수 있어 둘 다 멈췄다」를 보인다(H6). 다른 쪽도 같은 판단으로 멈춘다. 그 서버가 사라지면 띠는 「사라졌다 — 다시 시작하려면 「다시 시작」」과 관리자 버튼을 보인다. 사라졌다는 것은 3회 연속 안 보인 것이다. 버튼은 지금의 resume 이다. 자동으로는 풀지 않는다. 어느 쪽 큐가 맞는지 모르기 때문이다.

5. 시험은 `serve(search=…)`, `App` 의 찾기 주입, `_no_lan_query` 를 쓴다. 루프백에 뜨는 시험 서버는 광고하지 않으므로 찾지 않는다.

6. 버린 안은 셋이다.

   - 자동 선출(합의).
   - 기기가 많은 쪽으로 자동으로 합치는 안: 두 메인이 동시에 같은 판단을 하면 둘 다 합치려 한다. 그래서 사람이 한쪽을 누른다.
   - 대기 잡을 다른 신원의 메인으로 옮기는 안: 신원과 토큰이 달라서 다시 제출하는 것이 된다.

### 4.9 운영체제와 판(결정 585 · 594)

**Windows.** 메인이 되지 않는다(§4.1 7). 교체 대상의 점검은 `target_windows` 로 거절한다. `become-coordinator` 는 M5y 결정 448 의 꼴로 답하고 종료 2 로 끝난다.

```
rcm: 'rcm become-coordinator' is not supported on Windows — run it on macOS or Linux, or inside WSL (see docs/usage.md «Windows»)
```

**WSL.** 첫 설치는 §4.1 6 을 따른다. 교체 대상은 될 수 있다. WSL 은 Linux 이기 때문이다. 다만 WSL2 NAT 의 B 는 같은 망에서 광고가 보이지 않는다. 그래서 점검 답의 `to_url` 은 A 가 본 B 의 주소이고 기기들은 알림으로 따라간다(§4.2). 이 사실을 문서에 적는다.

**판.** 판은 같아야 한다. 다르면 `target_version_differs` 다(R17).

### 4.10 얼리는 계약

아래 계약은 명세가 머지되면 얼린다.

| 종류 | 이 계획 |
|---|---|
| DB 판 | 27 그대로. `server_state` 키 `handover`(`v: 2`, `kind` ∈ `handover` · `merge`, `state` ∈ `offered` · `copying` · `draining` · `sealed` · `retired` · `pending` · `merging`), `paused.by` 값 `"handover"` · `"identity_conflict"` |
| `/api/status` | `schema_version` 1 그대로. 키 더하기: `handover`(요약 또는 `null`, B 의 `pending` 이면 `old_main_reachable`), `coordinators_seen`(배열) |
| `/api/health` | 키 `handover: {state, id} \| null` |
| 새 API 라우트(admin Bearer) | A: `GET /api/handover` · `GET /api/handover/targets` · `POST /api/handover` · `POST /api/handover/start` · `DELETE /api/handover` · `POST /api/merge`. B: `POST /api/handover/live` |
| 새 워커 라우트(대상 워커 토큰만) | `GET /worker/handover/plan` · `GET /worker/handover/files` · `GET /worker/handover/file` · `GET /worker/handover/sum` · `GET /worker/handover/db` · `GET /worker/handover/boxes` · `POST /worker/handover/answer` · `POST /worker/handover/confirm` · `POST /worker/handover/abort` |
| 워커 프로토콜 | 2 그대로. heartbeat 응답 키 `handover`(대상: `{id, state, role, seen_addr}`, `retired` 면 `retired_proof`; 나머지: `sealed` 부터 `{id, state, to_url}`). heartbeat 본문 키 `handover: {id, phase, done_bytes, total_bytes}`(대상만) |
| 새 오류 코드 | 409 `handing_over`(API) · 503 `handing_over`(`/worker/*`) · 409 `handover_active` · 409 `handover_bad_target` · 409 `no_handover` · 409 `handover_retired` · 409 `handover_old_main_alive` · 403 `handover_bad_proof` · 403 `handover_not_target` · 503 `handed_over`(+ `to_url`). 점검 거절 코드: `target_windows` · `target_version_differs` · `target_clock_skew` · `target_disk_short` · `target_would_overwrite_service` · `target_production`. 대상 자격 이유: `unpaired` · `down` · `busy`. `GET /api/handover` 의 `last.code`(끝난 까닭): 점검 거절 코드 · `admin_cancelled`(DELETE) · `offer_expired` · `lease_expired` · `target_left` · 러너의 되돌림 코드(`runner_fetch_failed` · `runner_sum_mismatch` · `runner_box_tag` · `runner_server_not_pending` · `no_handover`). `fetch_failed` · `cancelled` 는 이미 다른 뜻으로 쓰여(저장소 미러 오류 `server.py:1365`, 잡 상태) 접두어를 붙였다 |
| mDNS | TXT 그대로. `search_servers` 는 M8 |
| 종료 코드 | `rcm run`: 409 `handing_over` 는 거절이 아니다(기다림). `rcm serve`: 은퇴 · 합침 `data_dir` → 0, 같은 신원 서버 있음 → 2, `handover-in.json` 불일치 → 2. `rcm token`: 교체 중 · 은퇴 → 2. `rcm wait`: 옮긴 서버의 다른 잡 → 3. `rcm setup`(역할 없음, 비대화형): 0대면 0(메인), 쓰기 직전 메인이 나타나면 2. `rcm become-coordinator`: 0 · 1 · 2 · 3 · 130 |
| CLI | 새 명령 `rcm become-coordinator`(플래그 `--server` · `--config` · `--yes` · `--cancel` · `--old-main-gone`). 2판의 `--data-dir` · `--bind` · `--port` · `--lanes` · `--no-service` 는 없앤다(러너가 정한다). `serve()` 의 `search` 는 파이썬 인자 |
| 설정 키 | 없음 |
| 서버 로그 | 기동 단계 12 → 13(`identity`). 되돌림 로그 한 줄 |
| 파일 | A: `handed-over.json`(`kind`), `handover/<id>/`(사본 · `retire.secret` · `self-worker.json`), `worker.toml.before-<id>`. B: `handover-in.json`, `.handover-<id>/`, `<data_dir>.failed-<id>`, `<data_dir>.before-<id>`, `<config dir>/handover-failed-<id>/`, `<config dir>/handover-replaced-<id>/`, `<config dir>/included/`, `<config dir>/repo-tokens/`. 워커: `<worker data_dir>/handover-run.json`, `<worker data_dir>/server-moved.json`. 클라이언트: `<config dir>/server-moved.json` |
| MAC 라벨 | `rcm-handover-box-v1` · `rcm-handover-tag-v1` · `rcm-handover-confirm-v1`(2판의 `rcm-handover-retired-v1` 은 없앤다 — 은퇴 증명은 R) |
| 스토어 | 새 `Store.paired_token_ids()`. 잡 행 넣기는 `sealed` · `pending` 이면 `StoreError` |
| 웹 | `index.html`: `<dialog id="handover-dialog">` · `<dialog id="merge-dialog">` · `<div id="coordinator-banner">`. 경로 조각 `#/moved/<token>` |
| 시험 기반 | `tests/conftest.py` autouse `_no_lan_query` · 마커 `allow_lan_query` |

## 5. 작업 분할과 병렬

구현은 PR 여섯으로 나눈다. 레인 칸의 값은 확정이다(결정 599).

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 겹치는 파일과 머지 순서 | 레인(확정 규칙 · 이유) |
|---|---|---|---|---|---|---|---|
| PR1 | `feat/setup-becomes-first-coordinator` | §4.1: `first_role_proposal` · 0대 자동 메인 · 막힘 3회 · WSL · Windows · 쓰기 직전 찾기 · conftest `_no_lan_query` · 문서(`operating.md` 「Set a machine up」) | 명세 머지 · **M8 PR1 머지**(`search_servers`, F61) | 1 | PR2 | `setup.py` · `core/setup.py` 를 M8 · M5y PR6 와 → 늦게 머지하는 쪽이 dev 를 받는다 | **short** · 다섯 조건 없음, `src/` 2개 |
| PR2 | `feat/devices-follow-moved-coordinator` | §4.2: 알림 받기 · `server-moved.json` · mDNS 대비(루프백 제외) · `rcm run` 기다림 · `rcm wait` 옮김 · `worker --check` 행 · rcmw 의 몫 · 앞단 넘기기 · 문서(`configuration.md` 「Finding the server」, `commands.md` · `commands.ko.md`) | 명세 머지(A 는 대역 서버로) | 1 | PR1 | `cli.py` · `client.py` 를 PR4 와 → PR2 먼저. `remote_worker.py` 를 M10 PR2 · PR4 와(다른 함수) | **full** · wire · 재시작 · 보안 |
| PR3 | `feat/server-hands-over-coordinator` | §4.3 · §4.4 의 A 쪽 · §4.6: 상태 · 대상 자격 · 점검 자료 · 관문(503/409) · 스토어 관문 · 리스(heartbeat) · 봉인(자기 토큰) · 받기 라우트 · 상자 · 확인 · 은퇴 증명 R · 옛 메인이 서브로 · B 의 대기 · live 세 길 · 옛 워커 서비스 내림 · 되돌아가는 길 · `/api/status` · `/api/health` 키 · `rcm serve` · `rcm token` · 문서(`operating.md` 「Pairing and the server's identity」 신뢰 문단 · «Moving the coordinator to another machine» 앞부분) | **PR2 머지 · M8 PR3 머지**(등록 함수) | 2 | 없음 | `server.py` 를 M5z · M7 · M10 PR1 과, `store.py` · `remote_workers.py` · `cli.py` 를 **M5z PR1**(`docs/m5z-workplan.md:521`)과 → M5z PR1 이 먼저 머지되면 그 뒤, 아니면 PR3 먼저(메인 세션이 머지 때 정하고 §13 에). `capabilities.py` 한 줄은 M7 · M8 PR2 와 | **full** · wire · 보안 · 동시성 · 재시작 |
| PR4 | `feat/worker-takes-over-coordinator` | §4.5: `HandoverRunner`(점검 · 먼저 복사 · 차이 · `place` · 서비스 · 대기 · 확인 · 되돌림 · 다시 시작 표) · heartbeat 진행 · 뒷길 `rcm become-coordinator` · Windows 목록 · `tools/guard_production.py` · 문서(«Moving the coordinator to another machine» 뒷부분, `commands.md` · `commands.ko.md`) | PR3 머지 | 3 | PR5 · PR6 | `remote_worker.py` 를 PR2 다음, `cli.py` Windows 목록을 M5y PR7 과 | **full** · 보안 · 서비스 · 재시작 |
| PR5 | `feat/web-hands-over-coordinator` | §4.7: 기기 줄 버튼 · `#handover-dialog` · 진행 · `#coordinator-banner`(교체 · 대기 줄) · 옛 메인 없이 시작 · 옮겨 감 `#/moved/` · i18n · 반응형 · 문서(`usage.md` · `usage.ko.md`) | PR3 머지 · **M5z PR3 머지**(기기 줄, F66). 대역 API 로 PR4 와 같이 짓고 **머지는 PR4 뒤** | 3 | PR4 · PR6 | `web/app.js`(근처 기기 구역은 M5z PR3 다음 · 새 함수 · `render()` 한 줄) · `index.html`(요약 앞 띠 한 줄 · 대화상자) 을 M12 PR2 · PR3 과 → 구역이 다르다, 늦게 머지하는 쪽이 dev 를 받는다 | **full** · 웹 화면 · 보안(토큰 실어 나르기) |
| PR6 | `feat/coordinators-see-each-other` | §4.8: 같은 신원 시작 검사 · `serve(search=)` · `STARTUP_STEPS` · 60초 망 찾기 · `coordinators_seen` · 실행 중 같은 신원 정지 · 합치기(노크 · 서비스) · 띠의 두 줄 · `#merge-dialog` · 문서(`operating.md` «Two coordinators on one network» · «When the coordinator is gone») | PR3 머지 · M8 PR3 머지. 웹 부분은 PR5 의 띠 뒤 | 3 | PR4 · PR5 | `server.py` 를 PR3 다음, `web/*` 를 PR5 다음 | **full** · 동시성 · 웹 화면 · 보안 |

PR 마다 혼자 고치는 파일(`owns`)과 여러 PR 이 함께 고치는 파일(`shared`)은 아래와 같다. `shared` 에는 더하기만 한다.

| PR | owns | shared (더하기만) |
|---|---|---|
| PR1 | `src/remote_ci_monitor/core/setup.py`(`first_role_proposal` · `RoleProposal`), `src/remote_ci_monitor/setup.py`(`World.search` · 역할 없는 길), `tests/test_setup_first_install.py`(새) | `tests/conftest.py`(`_no_lan_query`), `tests/test_setup.py`(`Fake` 의 `search` 대역 한 줄), `docs/operating.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |
| PR2 | `tests/test_follow_moved_coordinator.py`(새), `tests/test_wait_moved_coordinator.py`(새), `tests/test_e2e_rust_follow_moved.py`(새) | `src/remote_ci_monitor/remote_worker.py`(heartbeat 응답 읽기 · 시작 때 파일), `src/remote_ci_monitor/cli.py`(`cmd_worker` 의 `discover=` · `_client` 갈래 · `rcm run` 기다림), `src/remote_ci_monitor/client.py`(`moved_target` · `_poll_for_job`), `src/remote_ci_monitor/worker_launch.py`(`handoff` 앞 `server`), `rust/rcmw/src/worker.rs` · `rust/rcmw/src/drain.rs`(heartbeat `handover` · 503 읽기 · 파일 쓰기), `docs/configuration.md`, `docs/commands.md`, `docs/commands.ko.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |
| PR3 | `src/remote_ci_monitor/core/handover.py`(새: 전이 · 관문 표 · 상자 · 증명 · 설정 다시 쓰기 · `HANDOVER_SKIP` · `SEALED_DATA_PATHS`), `src/remote_ci_monitor/handover.py`(새, `HandoverMixin`), `tests/test_handover_*.py`(새) | `src/remote_ci_monitor/server.py`(`_route` 관문 · mixin · `serve()` 대기 · 은퇴 표식 · 되돌아가는 길 · `status()` · `health()` 키), `src/remote_ci_monitor/remote_workers.py`(heartbeat 응답 · 본문 키), `src/remote_ci_monitor/store.py`(`handover` 행 함수 · `paired_token_ids` · 잡 넣기 관문), `src/remote_ci_monitor/capabilities.py`(`sweep_checks` 한 줄), `src/remote_ci_monitor/cli.py`(`cmd_serve` · `cmd_token`), `docs/operating.md`, `docs/commands.md`, `docs/commands.ko.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |
| PR4 | `src/remote_ci_monitor/become.py`(새, `HandoverRunner` · CLI 본체), `tests/test_become_coordinator*.py`(새), `tests/test_e2e_handover.py`(새) | `src/remote_ci_monitor/remote_worker.py`(러너 띄우기 · heartbeat 본문), `src/remote_ci_monitor/cli.py`(등록 · Windows 목록), `src/remote_ci_monitor/client.py`(handover 메서드), `src/remote_ci_monitor/follow.py`(`NO_FOLLOW_COMMANDS`), `tools/guard_production.py`, `docs/operating.md`, `docs/commands.md`, `docs/commands.ko.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |
| PR5 | `tests/web/handover.test.js`(새), `tests/test_web_browser_handover.py`(새) | `src/remote_ci_monitor/web/app.js`(근처 기기 줄의 버튼 · 새 함수 `drawHandoverDialog` · `renderCoordinatorBanner` · `render()` 한 줄 · 시작 때 `#/moved/`), `src/remote_ci_monitor/web/index.html`, `src/remote_ci_monitor/web/i18n.js`, `src/remote_ci_monitor/web/style.css`, `docs/usage.md`, `docs/usage.ko.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |
| PR6 | `src/remote_ci_monitor/coordinators.py`(새: 망 찾기 · 같은 신원 · 합치기), `tests/test_coordinators_*.py`(새), `tests/test_web_browser_coordinators.py`(새) | `src/remote_ci_monitor/server.py`(`serve(search=)` · `STARTUP_STEPS` · `identity` 단계 · `status()` 키), `src/remote_ci_monitor/web/app.js`(띠의 두 줄 · `#merge-dialog`), `src/remote_ci_monitor/web/index.html`, `src/remote_ci_monitor/web/i18n.js`, `src/remote_ci_monitor/web/style.css`, `docs/operating.md`, `docs/usage.md`, `docs/usage.ko.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |

PR 마다 혼자서도 쓸모가 있는지 보았다. PR1 은 혼자 쓸모가 있다. 첫 설치가 바뀐다. PR2 는 알림이 없어도 mDNS 대비와 `rcm run` 의 기다림이 쓸모가 있다. PR3~PR5 는 같은 릴리스로 나간다. 버튼 없이는 교체가 시작되지 않기 때문이다. PR4 가 머지된 뒤에도 PR5 전에는 뒷길 CLI 로만 시작할 수 있다. PR6 은 PR3 뒤 아무 때나 나갈 수 있다.

CI 를 아끼는 순서도 정한다. 오너는 같은 날 CI 를 두고 이렇게 말했다. 「ci를 왜이리 많이 올렸지? ci 가 시간 오래걸리니까 적당히 합쳐서 올리는건 어때? … 이 메인세션네가 오케스트레이트 해서 조율해서 ci 를 최소화해서 올려 진짜 필요한것들만 하도록 해」. 그래서 물결 3 의 PR4 · PR5 · PR6 은 각자 짓되 메인 세션이 rcm/ci 를 묶어 올린다. 어떻게 묶을지는 메인 세션이 정한다.

다른 묶음과 겹치는 파일은 메인 세션이 조정한다.

- M8: `setup.py` · `core/setup.py` · `mdns.py` · `core/install.py`
- M5z PR1: `store.py` · `remote_workers.py` · `cli.py`. M5z PR3: `web/*` 의 근처 기기 구역
- M5y PR6 · PR7: `setup.py` · `cli.py`
- M7: `server.py` · `remote_workers.py` · `capabilities.py`
- M10: `remote_worker.py` · `server.py`
- M12: `web/*`

## 6. 진행 체크리스트

행마다 그 일이 지키는 시나리오 ID 를 괄호에 적었다.

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 1 | 명세 PR 머지 | — | — | 대기 |
| 2 | conftest `_no_lan_query` · `first_role_proposal` · 0대 자동 메인 · 문구(HO17 · HO81 · HO82 · HO31 · HO21 · HO32) | PR1 | 1 · M8 PR1 | 대기 |
| 3 | 막힘 3회 · WSL · Windows · 쓰기 직전 찾기(HO20 · HO83 · HO75 · HO23 · HO22 · HO18) | PR1 | 2 | 대기 |
| 4 | PR1 문서 · CHANGELOG · 변이 | PR1 | 3 | 대기 |
| 5 | 알림 받기 · `server-moved.json` · 시작 때 규칙(HO84 · HO85 · HO86 · HO87 · HO88 · HO89) | PR2 | 1 | 대기 |
| 6 | mDNS 대비 · 루프백 제외 · 상태 파일(HO26 · HO25 · HO33 · HO34 · HO35 · HO2 · HO30 · HO15) | PR2 | 5 | 대기 |
| 7 | 클라이언트 · `rcm run` 기다림 · `worker --check` 행(HO36 · HO90 · HO39) | PR2 | 5 | 대기 |
| 8 | `rcm wait` 옮김 · 같은 잡 확인(HO7 · HO91 · HO65 · HO37 · HO38) | PR2 | 5 | 대기 |
| 9 | rcmw 의 몫 · 앞단 넘기기(HO92 · HO93) | PR2 | 5 | 대기 |
| 10 | PR2 문서 · CHANGELOG · 변이 | PR2 | 9 | 대기 |
| 11 | `core/handover.py` 순수 계층: 전이 · 관문 표 · 상자(HO45) · 설정 다시 쓰기(HO29) | PR3 | PR2 · M8 PR3 머지 | 대기 |
| 12 | 행 · 대상 자격 · 시작 · 점검 자료 · 관문 · 스토어 관문(HO24 · HO94 · HO41 · HO9 · HO64 · HO104 · HO96) | PR3 | 11 | 대기 |
| 13 | 리스 · 드레인 · 봉인(자기 토큰) · 취소(HO95 · HO40 · HO42 · HO80 · HO43 · HO44 · HO49 · HO107) | PR3 | 12 | 대기 |
| 14 | 받기 라우트 · 목록 · 상자(HO97 · HO98 · HO99 · HO68 · HO69 · HO66 · HO108 · HO109) | PR3 | 13 | 대기 |
| 15 | 확인 · 은퇴 증명 R · 유예 · 옛 메인이 서브로 · 서비스 끄기 · `rcm serve` · 되돌아가는 길(HO46 · HO47 · HO100 · HO101 · HO1 · HO105 · HO106 · HO71) | PR3 | 14 | 대기 |
| 16 | B 의 대기 · live 세 길 · 옛 워커 서비스 내림 · `rcm token`(HO51 · HO52 · HO53 · HO103 · HO110 · HO117 · HO60) | PR3 | 15 | 대기 |
| 17 | PR3 문서(신뢰 문단 포함) · CHANGELOG · 변이 | PR3 | 16 | 대기 |
| 18 | 러너 점검 · 포트 · 거절 · 경로 목록(HO16 · HO55 · HO56 · HO111 · HO62) | PR4 | PR3 머지 | 대기 |
| 19 | 먼저 복사 · 차이 · 진행 · `place` · 옮겨 둠(HO112 · HO113 · HO114 · HO115 · HO72 · HO67 · HO58 · HO11 · HO61 · HO13) | PR4 | 18 | 대기 |
| 20 | 서비스 · 대기 · 확인 · 되돌림 · 다시 시작 표(HO50 · HO74 · HO8 · HO63 · HO116) | PR4 | 19 | 대기 |
| 21 | 뒷길 CLI(HO14 · HO59 · HO54 · HO118) | PR4 | 20 | 대기 |
| 22 | 끝에서 끝 e2e(HO3 · HO4 · HO5 · HO6 · HO10 · HO12 · HO27 · HO28 · HO57 · HO70 · HO78 · HO79 · HO119 · HO120 · HO121) | PR4 | 21 | 대기 |
| 23 | 가드 · Windows 목록 · PR4 문서 · CHANGELOG · 변이 | PR4 | 22 | 대기 |
| 24 | 기기 줄 버튼 · 대화상자 점검 · 시작 · 진행 · 취소(HO122 · HO123 · HO124 · HO125 · HO126) | PR5 | PR3 · M5z PR3 머지 | 대기 |
| 25 | 띠 · 옛 메인 없이 시작 · 옮겨 감 · 반응형(HO127 · HO128 · HO129 · HO130) | PR5 | 24 | 대기 |
| 26 | PR5 문서 · CHANGELOG · 변이(머지는 PR4 뒤) | PR5 | 25 · PR4 머지 | 대기 |
| 27 | 같은 신원 시작 검사 · `search` 인자 · `STARTUP_STEPS`(HO48 · HO77) | PR6 | PR3 머지 | 대기 |
| 28 | 60초 망 찾기 · `coordinators_seen` · 실행 중 같은 신원 정지(HO131 · HO132 · HO133) | PR6 | 27 | 대기 |
| 29 | 합치기 · 띠 · `#merge-dialog`(HO134 · HO135 · HO136 · HO137) | PR6 | 28 · PR5 머지 | 대기 |
| 30 | PR6 문서(«When the coordinator is gone» · «Two coordinators on one network») · CHANGELOG · 변이 | PR6 | 29 | 대기 |

## 7. 시험 계획

### 7.1 시나리오 표

「어디서」 칸의 값은 넷이다. `unit` 은 단위 시험이다. `e2e` 는 시험 서버와 시험 워커를 띄운다. 둘은 루프백에 bind 하고 포트는 8790 이상이나 0 을 쓴다. `data_dir` 은 `/tmp` 밖에 두며 알림 훅은 쓰지 않는다. 프로세스 안에서 띄우는 서버, 워커, 클라이언트에는 찾기를 대역으로 넘긴다. `browser` 는 `tests/test_web_browser_*.py` 의 CDP 하네스이고 대역 API 를 쓴다. `e2e(rcmw)` 는 빌드한 rcmw 를 띄우는 `tests/test_e2e_rust_*` 꼴의 시험이다.

서비스 등록은 M8 PR3 의 등록 함수에 가짜 서비스 관리자를 넣어 시험한다. 진짜 `launchctl` 과 `systemctl` 은 쓰지 않는다.

진짜 LAN 에서 찾는 시험은 금지다(LIVE_FORBIDDEN, F38). 막는 장치는 셋이다. conftest 의 `_no_lan_query` 가 기본 질의 소켓을 막는다(§4.1 9). 루프백 고정 URL 은 mDNS 로 따라가지 않는다(§4.2 3). 시험 서버는 광고하지 않아서 망 찾기와 같은 신원 검사를 하지 않는다(§4.8 5). 3판에도 live lane 행은 없다.

<!-- scenario-prefix: HO -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| HO17 | `--role` 없는 `rcm setup`, 찾기 0대 · 오류 없음, macOS · Linux(WSL 아님) | `server.toml` 이 생기고 `lanes = 1` 이며 `worker.toml` · `pair.key` 는 없다 | unit(`World.search` 대역) | PR1 |
| HO81 | HO17 과 같은 길, 대화형 | 질문 대역(`ask`)이 한 번도 불리지 않는다 | unit | PR1 |
| HO82 | HO17 과 같은 길, 비대화형(`World.interactive` 거짓) | 종료 0 이고 `server.toml` 이 있다 | unit | PR1 |
| HO31 | HO17 의 길에서 LAN · Tailscale 주소가 둘 다 있다 | `server.toml` 의 `bind` 가 `0.0.0.0` 이고 `advertise` 가 `true` 다 | unit | PR1 |
| HO21 | HO17 과 같은 0대 | stdout 에 「꺼짐 · `advertise = false` · Tailscale 만 · 다른 서브넷 · VPN」의 메인은 답하지 않는다는 줄이 있다 | unit | PR1 |
| HO18 | `--role` 없는 setup, 찾기가 정확히 1대 | `server.toml` 과 서버 `data_dir` 이 생기지 않는다 | unit | PR1 |
| HO20 | 대화형 setup, 찾기 소켓이 세 번 모두 `EHOSTUNREACH` | 역할 질문에 기본 답 `[…]` 이 없고 stderr 에 `cannot search this network: EHOSTUNREACH` 가 있다 | unit(가짜 소켓 · 시계 대역) | PR1 |
| HO83 | 찾기가 첫 번째는 `EHOSTUNREACH`, 두 번째는 0대 · 오류 없음 | 질문 대역이 불리지 않고 `server.toml` 이 생긴다 | unit(찾기 대역 순서) | PR1 |
| HO75 | WSL 안(`in_wsl` 참) 대화형 setup, 찾기 0대 · 오류 없음 | 역할 질문에 기본 답이 없고 `server.toml` 이 생기지 않는다 | unit(`World.in_wsl` 대역) | PR1 |
| HO22 | 첫 찾기는 0대, 쓰기 직전 찾기는 1대 | `server.toml` · 서비스 파일이 하나도 없다 | unit(찾기 대역 [], [1대]) | PR1 |
| HO23 | Windows(`win32`) setup, 찾기 0대 | `server.toml` 이 생기지 않고 stdout 에 Windows 는 메인이 될 수 없다는 줄이 있다 | unit(platform 대역) | PR1 |
| HO32 | `rcm setup --role worker …` | `World.search` 가 한 번도 불리지 않는다 | unit | PR1 |
| HO84 | 짝지은 Python 워커, A 의 heartbeat 응답이 `handover: {state: "retired", to_url: B}` 이고 B 가 같은 `pair.key` 로 증명 | 다음 등록 요청이 B 로 간다 | unit(대역 서버 둘) + e2e(프로세스 안 서버 둘) | PR2 |
| HO85 | HO84 뒤 | `<worker data_dir>/server-moved.json` 의 `from` 이 A, `to` 가 B 이고 `worker.toml` 바이트가 그대로다 | unit | PR2 |
| HO86 | 짝지은 워커, 알림의 `to_url` 서버가 다른 신원 | 그 서버의 요청 기록에 이 워커의 `Authorization` 헤더가 0건이다 | unit | PR2 |
| HO87 | 짝짓지 않은 토큰 워커, A 의 503 `{"code": "handed_over", "to_url": B}` | 다음 등록 요청이 B 로 간다 | unit + e2e | PR2 |
| HO88 | `server-moved.json`(from = 설정의 `server`)이 있는 워커를 다시 시작 | 첫 요청이 B 로 간다 | unit | PR2 |
| HO89 | `server-moved.json` 의 `from` 이 설정의 `server` 와 다르다 | 첫 요청이 설정의 주소로 가고 파일이 지워진다 | unit | PR2 |
| HO26 | 짝지은 Python 워커, 루프백 아닌 고정 A. A 가 알림 없이 멈추고 B 가 같은 `pair.key` 로 증명. 연결 실패가 연달아 | 다섯 번째 실패 뒤 로그에 `server moved: <A> → <B>` 가 한 번 있고 B 에 등록된다 | unit(시계 · `discover` 대역) + e2e | PR2 |
| HO25 | HO26 과 같고 실패가 네 번째까지만 | hello 후보 조회가 0번이다 | unit | PR2 |
| HO33 | 고정 URL 짝지은 워커, A 가 멈추고 망에 다른 신원의 서버 C 만 | C 의 요청 기록에 이 워커의 `Authorization` 헤더가 0건이고 워커는 옮기지 않는다 | unit + e2e(찾기 대역) | PR2 |
| HO34 | 고정 URL 짝지은 워커, A 가 멈추고 증명하는 서버가 없다 | 상태 파일의 `reason` 이 `hello_no_answer` 그대로다 | unit | PR2 |
| HO35 | 짝짓지 않은 토큰 워커 · Rust 워커 설정 · 루프백 고정 URL 의 짝지은 워커, A 가 알림 없이 멈춘다 | 다섯 번 넘게 실패해도 mDNS 질의 · hello 가 0번이다 | unit | PR2 |
| HO2 | 고정 URL 짝지은 워커, A 가 멈추고 같은 `pair.key` 의 서버 둘이 증명 | 옮기지 않고 로그에 `several servers prove this worker's identity` 가 있다 | unit | PR2 |
| HO30 | 짝지은 워커가 붙은 서버를 평범하게 재시작 | 워커 로그에 `server moved` 줄이 0이다 | e2e | PR2 |
| HO15 | B 에 A 의 백업(DB + `pair.key`)을 `--reuse-data-dir` 로 복원해 띄웠다. W3 는 백업 뒤에 짝지어진 워커 | `rcm worker --check` 의 `worker state` 에 `(not proved by the coordinator)` 가 있다 | e2e | PR2 |
| HO36 | 짝지은 클라이언트, `client.toml` 의 `server` 가 루프백 아닌 고정 A. A 가 알림 없이 멈추고 B 가 증명. `rcm run` | 잡이 B 에 만들어진다 | e2e(`_paired_candidates` 대역) | PR2 |
| HO90 | 짝지은 클라이언트의 `rcm run` 이 503 `handed_over`(`to_url` B, B 증명)를 받는다 | 잡이 B 에 만들어지고 `<config dir>/server-moved.json` 의 `to` 가 B 다 | unit(대역 서버 둘) | PR2 |
| HO39 | `rcm run` 이 409 `handing_over` 를 세 번 받은 뒤 201 | 종료 코드가 2 가 아니라 그 잡의 결과 코드다 | unit(대역 서버) | PR2 |
| HO7 | 짝지은 클라이언트가 A 에서 `rcm wait --job N` 중, A 가 멈추고 N 을 가진 같은 신원 B 가 뜬다(같은 `preset` · `created_at`) | 종료 코드가 B 에서 끝난 N 의 실제 코드다 | e2e(프로세스 안 서버 둘, 찾기 대역) | PR2 |
| HO91 | `rcm wait --job N` 중 A 가 503 `handed_over`(`to_url` B) | 그 응답 다음 폴링이 B 로 가고 첫 실패에서 60초를 기다리지 않는다 | unit(시계 · 대역) | PR2 |
| HO65 | `rcm wait` 중 A 가 알림 없이 닫히고, B 는 첫 실패 40초 뒤에야 찾기에 보인다 | 종료 코드가 B 에서 끝난 N 의 실제 코드이고 3 이 아니다 | unit(시계 · 찾기 대역) | PR2 |
| HO37 | HO7 과 같지만 B 의 N 은 `created_at` 이 다른 잡 | 종료 3 이고 stderr 에 `is not the job this command was waiting for` 가 있다 | unit | PR2 |
| HO38 | `rcm wait` 중 A 가 멈추고 60초 동안 아무도 증명하지 않는다 | 60초 뒤 종료 3 이다 | unit(시계 대역) | PR2 |
| HO92 | rcmw 가 heartbeat 응답 `handover: {state: "retired", to_url}` 을 받는다 | `<worker data_dir>/server-moved.json` 이 생기고 rcmw 가 넘기기 문서의 `restart` argv 로 다시 실행한다 | e2e(rcmw, 대역 서버) | PR2 |
| HO93 | `server-moved.json` 이 있는 `implementation = "rust"` 워커의 `rcm worker` | rcmw 에 넘긴 설정의 `server` 가 B 다 | unit(`worker_launch` 넘기기 문서) | PR2 |
| HO24 | `POST /api/handover` 를 client · worker · 토큰 없음 · Basic 읽기 인증으로 | 각각 401 또는 403 이고 상태가 `null` 이다 | e2e(HTTP) | PR3 |
| HO94 | `offered` 인 A 에 대상 워커와 다른 워커가 heartbeat | 대상의 응답에만 `handover` 키가 있다 | unit | PR3 |
| HO96 | `copying` 인 A 에 `rcm run` | 201 이고 잡이 만들어진다 | e2e | PR3 |
| HO41 | `draining` 인 A 에 queued 잡 셋, 원격 워커와 로컬 레인이 있다 | 10초 동안 어느 잡도 `running` 이 되지 않는다 | e2e | PR3 |
| HO104 | `sealed` 인 A 에 대상이 아닌 워커가 `/worker/register` | 503 이고 본문 `code` 가 `handing_over` 다(409 가 아니다) | unit(HTTP) | PR3 |
| HO9 | `POST /api/handover` 둘이 같은 순간(다른 대상 둘) | 하나만 2xx 이고 다른 하나는 409 `handover_active` 다 | unit(장벽) | PR3 |
| HO64 | `sealed` 인 A 에서 `sweep_checks` 한 회차 + `Store.create_job` 직접 한 번 | A 의 `jobs` 행 수가 봉인 사본의 행 수와 같다 | unit(store) | PR3 |
| HO95 | `copying` 인 A, 대상의 heartbeat 가 121초 동안 없다 | 상태가 `null` 이다 | unit(시계 대역) | PR3 |
| HO40 | `draining` 이 시작될 때 원격 워커에서 도는 잡 하나 | 그 잡이 실제 결과로 닫히고 `lost` 가 아니다 | e2e | PR3 |
| HO42 | `draining` 인 A 에 도는 잡 하나 | 끝나기 전 상태는 `draining`, 끝난 뒤 첫 판정에서 `sealed` 다 | unit(store) + e2e | PR3 |
| HO80 | `draining`, 도는 잡 0 이지만 묶음 행 하나가 `uploading` | 상태가 `draining` 이고, 그 묶음이 `ready` 가 된 뒤 첫 판정에서 `sealed` 다 | unit(store) | PR3 |
| HO43 | `draining` 인 A, 교체 전에는 일시정지가 아니었다. 120초 동안 대상 heartbeat 가 없다 | `paused` 가 `null` 이고 `POST /jobs` 가 받아들여진다 | unit(시계 대역) | PR3 |
| HO44 | `sealed` 인 A 에 `DELETE /api/handover` | `POST /jobs` 가 받아들여지고 queued 잡이 다시 claim 된다 | e2e | PR3 |
| HO107 | `sealed` 인 A 에 `DELETE /api/handover` | 자기 워커 토큰 행이 없고 `<data_dir>/handover/<id>/` 가 없다 | unit | PR3 |
| HO49 | 봉인 사본을 쓰다가 `ENOSPC` | 상태가 `null` 이고 `<data_dir>/handover/` 에 사본이 남지 않는다 | unit(쓰기 오류 주입) | PR3 |
| HO97 | `copying` 인 A, `shelf_dir` · `worker_binaries_dir` 가 data_dir 밖에 있다 | `files?phase=copy` 목록에 두 폴더의 파일이 모두 있고 `workspaces/` · `mirrors/` 의 파일은 없다 | unit(HTTP) | PR3 |
| HO98 | 대상이 아닌 워커 토큰 · admin 토큰으로 `GET /worker/handover/file` | 403 `handover_not_target` 이다 | unit(HTTP) | PR3 |
| HO99 | 대상 토큰으로 `GET /worker/handover/file?path=../server.toml` 과 목록에 없는 경로 | 둘 다 404 이고 응답 본문에 그 파일의 바이트가 없다 | unit(HTTP) | PR3 |
| HO68 | `sealed` 인 A 에 대기 잡 둘(통째 업로드 · 캐시 업로드) | `files?phase=final` 목록에 두 잡의 `jobs/<id>/tree.tar.gz` · `jobs/<id>/manifest.json` 과 그 manifest 가 가리키는 `blobs/` 파일이 있다 | unit(HTTP) | PR3 |
| HO69 | `sealed` 인 A 에 끝난 잡의 `ready` 묶음 | `files` 목록에 그 잡의 `artifacts/<id>/bundle.tar` 가 있다 | unit(HTTP) | PR3 |
| HO66 | `pair.key` · admin 토큰 · 대상 `pair_secret` · 릴리스 비밀 · `token_file` 내용이 센티널인 A 에 `plan` · `files` · `db` · `boxes` | 응답 바이트(상자 밖)와 서버 로그 어디에도 센티널의 원바이트 · hex · base64 가 없다 | unit(HTTP) | PR3 |
| HO108 | HO66 의 `boxes` 를 대상 K 로 연다 | 릴리스 비밀 파일과 `token_file` 내용이 A 의 바이트와 같다 | unit | PR3 |
| HO109 | `draining` 인 A 에 대상 토큰으로 `GET /worker/handover/db` | 409 이고 DB 바이트가 없다 | unit(HTTP) | PR3 |
| HO45 | `seal_box` 로 만든 상자의 꼬리표 한 바이트를 바꿔 `open_box` | 예외가 나고 평문을 돌려주지 않는다 | unit | PR3 |
| HO29 | A 의 `server.toml`(include · `public_url` = A 의 주소 · 밖의 `shelf_dir` · `local_only` · `irreversible` 프리셋)을 다시 쓴다 | B 설정의 프리셋 이름과 `local_only` · `irreversible` · `concurrency_group` · `placement` 값이 A 와 같고 `public_url` 의 호스트가 B 다 | unit(설정 다시 쓰기) | PR3 |
| HO46 | `sealed` 인 A 에 맞는 증명으로 `confirm` | 응답이 `retired` 이고 30초 유예가 끝난 뒤 A 의 서버 포트에 연결이 거절된다 | e2e | PR3 |
| HO47 | 리스가 지난 뒤 맞는 증명으로 `confirm` | 409 이고 `handed-over.json` 이 없다 | unit(시계 대역) | PR3 |
| HO100 | `confirm` 의 답 `retired_proof` | 그 sha256 hex 가 봉인 사본의 `handover.retire_hash` 와 같다 | unit | PR3 |
| HO101 | 봉인 사본 DB 의 모든 행 · `files` 목록의 파일 | `retire.secret` 의 바이트가 어디에도 없다 | unit | PR3 |
| HO1 | 은퇴한 A(`handed-over.json` 있음)의 `rcm serve` 를 다시 시작 | 종료 0 으로 끝나고 그 포트를 잡지 않는다 | unit + e2e | PR3 |
| HO105 | 은퇴 유예가 끝난 A | A 의 설정 폴더에 `worker.toml` 이 있고 그 `server` 가 `to_url`, `lanes` 가 A 의 `[server] lanes` 다 | unit(가짜 서비스) | PR3 |
| HO106 | HO105 와 같은 때 | 가짜 서비스 관리자 기록에 워커 서비스 설치 · 시작과 서버 서비스 `disable` 이 있고 서버 서비스 `stop` 은 없다 | unit(가짜 서비스) | PR3 |
| HO71 | 은퇴한 A 에서 사람이 `handed-over.json` 을 지우고 `rcm serve`, B 는 live 가 된 적 없다 | A 가 뜨고 `POST /jobs` 를 받아들인다 | unit + e2e | PR3 |
| HO60 | `draining` 인 A 의 `data_dir` 로 `rcm token add x` · `rcm token revoke y` | 둘 다 종료 2 이고 `tokens` 행 수가 그대로다 | unit | PR3 |
| HO51 | 실제 봉인으로 만든 사본을 받아 B 가 대기로 떴다 | B 의 `POST /jobs` 가 409 `handing_over` 다 | e2e | PR3 |
| HO52 | HO51 과 같은 대기 B | B 의 mDNS 응답기가 시작되지 않는다 | unit | PR3 |
| HO53 | 대기 B 의 `handover-in.json` 에 sha256 이 `retire_hash` 와 다른 `retired_proof` | B 의 `handover.state` 가 `pending` 그대로다 | unit | PR3 |
| HO110 | 대기 B 의 `handover-in.json` 에 맞는 `retired_proof` 를 쓴다 | 2초 안에 B 의 `handover` 가 `null` 이고 `POST /jobs` 가 받아들여진다 | unit(시계 대역) | PR3 |
| HO103 | 대기 B 에 A 의 자기 워커 토큰으로 `/worker/register` | B 의 `handover` 가 `null` 이 된다 | unit | PR3 |
| HO117 | B 가 live 가 된다 | 가짜 서비스 관리자 기록에 B 의 옛 워커 서비스 `stop` 과 `disable` 이 있다 | unit(가짜 서비스) | PR3 |
| HO16 | 대상의 rcm 버전이 A 와 다르다 | 점검 답의 `code` 가 `target_version_differs` 이고 A 의 상태가 `null` 이다 | unit | PR4 |
| HO55 | A 의 `now` 가 대상의 시각과 3601초 다르다 | 점검 답의 `code` 가 `target_clock_skew` 다 | unit(시계 대역) | PR4 |
| HO56 | A 의 프리셋 하나가 대상에 없는 절대 경로 스크립트를 argv[0] 로 쓴다 | 점검 답의 `missing` 에 그 프리셋 이름과 경로가 있고 `ready` 가 참이다 | unit | PR4 |
| HO111 | 대상에서 A 의 포트가 다른 프로세스에 잡혀 있다 | 점검 답의 `to_url` 포트가 A 의 포트와 다르고 그 포트에 bind 할 수 있다 | unit | PR4 |
| HO62 | Windows 대상(platform 대역) | 점검 답의 `code` 가 `target_windows` 이고 대상에 파일이 하나도 생기지 않는다 | unit | PR4 |
| HO112 | 먼저 복사가 끝난 뒤 `draining` 동안 A 에 새 로그 하나와 바뀐 파일 하나가 생긴다 | `phase=final` 에서 러너가 `/worker/handover/file` 을 정확히 두 번 부른다 | unit(대역 A) | PR4 |
| HO113 | 받은 파일의 sha256 이 `/worker/handover/sum` 과 다르다 | 러너가 되돌림을 하고 A 의 상태가 `null` 이다 | unit | PR4 |
| HO114 | 먼저 복사 중 heartbeat 들 | 실린 `done_bytes` 가 줄지 않고 마지막 값이 `total_bytes` 와 같다 | unit | PR4 |
| HO115 | 대상에 이미 `server.toml` 과 `rcm.sqlite3` 가 있다 | 교체 뒤 둘이 `handover-replaced-<id>/` · `<data_dir>.before-<id>` 에 같은 바이트로 있다 | unit | PR4 |
| HO72 | `place` 에서 `handover-in.json` 과 DB 를 놓은 뒤 `pair.key` 전에 워커를 죽이고 다시 띄운다 | 러너가 이어 받아 B 가 메인이 된다 | unit(단계 오류 주입) | PR4 |
| HO67 | 상자의 `key_box` 꼬리표를 한 바이트 바꿨다 | B 에 `pair.key` 가 없고 A 의 상태가 `null` 이다 | unit | PR4 |
| HO58 | 대상에서 파일을 받다가 `ENOSPC` | B 에 `pair.key` 가 없고 A 의 상태가 `null` 이다 | unit(쓰기 오류 주입) | PR4 |
| HO11 | `pair.key` 를 B 에 쓰는 단계에서 `os.link` 실패 주입 | A 에 `handed-over.json` 이 없다 | unit | PR4 |
| HO61 | 교체가 끝난 B | `<data_dir>/pair.key` 가 보통 파일 · 0600 · 32바이트이고 바이트가 A 의 것과 같다 | e2e | PR4 |
| HO13 | 교체 한 번(`pair.key` · 토큰 · `pair_secret` · 릴리스 비밀 · `retire.secret` 은 알려진 센티널) | 워커 로그 · 서버 로그 · 응답 · 상태 파일 · 임시 파일 · `handover-run.json` 어디에도 센티널의 원바이트 · hex · base64 가 없다 | unit(출력 수집) + e2e | PR4 |
| HO50 | B 의 서버가 뜨지 못한다(포트를 다른 프로세스가 잡음) | A 가 다시 `POST /jobs` 를 받고 B 의 `data_dir` 이 `<data_dir>.failed-<id>` 로 옮겨져 있다 | unit(서비스 대역) + e2e | PR4 |
| HO74 | `commit` 의 `confirm` 이 409 `no_handover` | B 의 `data_dir` 이 `<data_dir>.failed-<id>` 로 옮겨져 있다 | unit | PR4 |
| HO8 | 러너의 단계 경계마다(`place` 하위 단계 포함, HO63 의 자리는 뺀다) 워커를 죽이고 A 가 살아 있는 채로 다시 띄운다 | (A 가 메인이고 B 에 서버 파일 없음) 또는 (B 가 메인이고 A 에 `handed-over.json`) 둘 중 정확히 하나다 | unit(단계 오류 주입) | PR4 |
| HO63 | `confirm` 을 보낸 뒤 답을 저장하기 전에 워커를 죽이고, A 는 유예를 마치고 서브가 되지 못한 채 꺼진다 | B 의 `handover.state` 가 `pending` 이고 `/api/status` 의 `old_main_reachable` 이 60초 뒤 거짓이다 | unit(단계 오류 주입 · 시계 대역) | PR4 |
| HO116 | HO63 과 같지만 A 는 유예 뒤 서브로 떠 B 에 접속한다 | B 의 `handover` 가 `null` 이 된다 | e2e | PR4 |
| HO14 | A 가 꺼져 있다. B 에서 `rcm become-coordinator` | 종료 1 이고 B 에 `server.toml` · `data_dir` 이 생기지 않는다 | unit + e2e | PR4 |
| HO59 | `rcm become-coordinator` 가 진행을 지켜보는 `draining` 동안 SIGINT | 종료 130 이고 A 의 상태가 `null` 이 된다 | unit + e2e | PR4 |
| HO54 | 비TTY 에서 `rcm become-coordinator --old-main-gone`(`--yes` 없음) | 종료 2 이고 B 의 `handover.state` 가 `pending` 그대로다 | unit | PR4 |
| HO118 | 이 기기의 워커가 돌지 않을 때 `rcm become-coordinator` | 종료 1 이고 stderr 에 `the worker on this machine is not running` 이 있다 | unit | PR4 |
| HO57 | 교체 전 A 가 admin 이 건 일시정지였다 / 아니었다 | 끝난 B 의 `paused` 가 앞 경우 그 사람의 정지, 뒤 경우 `null` 이다 | e2e | PR4 |
| HO3 | A 에 queued 잡(우선순위 셋 · supersede 한 쌍 · 대기 중 취소 하나)이 있다. 교체 | B 의 `rcm jobs --json` 의 (번호 · state · preset · inputs · priority · requester · 순서)가 A 에서 시작 직전에 찍은 것과 같다 | e2e | PR4 |
| HO78 | A 에 대기 `tree` 잡 둘(통째 업로드 · 캐시 업로드). 교체 뒤 B 에 워커가 붙는다 | 두 잡이 B 에서 `succeeded` 로 끝난다 | e2e | PR4 |
| HO4 | 교체 전 마지막 잡 번호 N, 끝난 잡 M 의 로그. 교체 뒤 B 에 새 잡 | 새 잡 번호 > N 이고 `GET /jobs/M/log` 의 바이트가 교체 전과 같다 | e2e | PR4 |
| HO79 | 교체 전 끝난 잡 M 의 묶음이 `ready` | 교체 뒤 B 의 `GET /jobs/M/artifacts/archive` 의 sha256 이 교체 전 A 의 것과 같다 | e2e | PR4 |
| HO70 | 교체 전 A 의 보관함(data_dir 밖)에 보관 항목 둘 | 교체 뒤 B 에서 두 항목을 내려받은 바이트가 A 의 것과 같다 | e2e | PR4 |
| HO5 | 교체를 시작할 때 원격 워커에서 잡 R 이 돈다 | 교체 뒤 B 에서 `rcm wait --job R` 이 R 의 결과 코드로 끝난다 | e2e | PR4 |
| HO6 | 교체 전 A 에 `irreversible` 그룹 홀드 | B 에서 같은 그룹 대기 잡이 `rcm release-hold N` 전에는 claim 되지 않는다 | e2e | PR4 |
| HO10 | 교체 전 짝지은 `server = "auto"` 워커 W | 교체 뒤 W 의 상태 파일이 `server_identity=verified` · `registration=registered` 다 | e2e(`RemoteWorker(discover=…)`) | PR4 |
| HO12 | 교체 전 모든 토큰의 원문으로 A 에 `GET /api/whoami` 표 | 교체 뒤 B 의 같은 표가 (이름 → HTTP 상태 · kind) 모두 같다 | e2e | PR4 |
| HO27 | 짝짓지 않은 클라이언트가 교체 내내 꺼져 있다가 A 의 유예가 끝난 뒤 `rcm run` | 종료 2 이고 A · B 어느 DB 에도 잡이 생기지 않는다 | e2e | PR4 |
| HO28 | B 는 교체 전 `b-w` 원격 워커였다 | 교체 뒤 B 의 `/api/machines` 에 `b-w` 원격 행이 없다 | e2e | PR4 |
| HO119 | 교체 전 A 의 `<config dir>/secrets/<repo>/` 에 파일 둘 | 교체 뒤 B 의 같은 자리에 같은 바이트 · 0600 으로 있다 | e2e | PR4 |
| HO120 | A 의 `[[repos]] token_file` 이 설정 폴더 밖 파일 | B 의 설정 `token_file` 이 `<config dir>/repo-tokens/<repo>.token` 이고 그 내용이 A 의 파일과 같다 | e2e | PR4 |
| HO121 | 교체 전 A 의 `worker_binaries_dir`(data_dir 밖)에 rcmw · `SHA256SUMS` | 교체 뒤 B 의 `GET /worker/binary/…` 바이트가 A 의 것과 같다 | e2e | PR4 |
| HO122 | 관리자가 근처 기기 탭을 연다. 기기 셋: 짝지은 대기 · 짝짓지 않은 · 끊긴 | 「메인으로 바꾸기」가 첫 줄에서만 누를 수 있고 나머지 둘에 이유 문구가 있다 | browser(대역 API) | PR5 |
| HO123 | 읽기 전용(관리자 아님)으로 근처 기기 탭 | `/api/handover/targets` 요청이 0 이고 버튼이 없다 | browser | PR5 |
| HO124 | 버튼을 누르고 점검 답에 `missing` 하나 | 「바꾸기 시작」이 보이기 전에 대화상자에 그 프리셋 이름과 경로가 있다 | browser | PR5 |
| HO125 | 「바꾸기 시작」을 누른다 | `POST /api/handover/start` 가 정확히 한 번 간다 | browser | PR5 |
| HO126 | 진행 중 `done_bytes/total_bytes` 가 1/4 · 3/4 로 온다 | 진행 막대의 값이 25 · 75 로 바뀐다 | browser | PR5 |
| HO127 | `/api/status` 가 503 `handed_over`(`to_url` B)로 답하고 토큰이 있다 | 새 출처에서 `localStorage` 의 `rcm.token` 이 그 토큰이고 주소창에 토큰이 없다 | browser(두 출처) | PR5 |
| HO128 | 관리자 아닌 사람이 `draining` 인 메인의 페이지를 연다 | 띠에 「메인을 <B> 로 옮기는 중」이 있다 | browser | PR5 |
| HO129 | 대기 B 의 상태가 `old_main_reachable: true` / `false` | 「옛 메인 없이 시작」이 뒤 경우에만 있다 | browser | PR5 |
| HO130 | 375px 폭에서 대화상자의 점검 결과 단계 | 문서의 `scrollWidth` 가 창 폭보다 크지 않다 | browser | PR5 |
| HO48 | `advertise = true` 인 A 를 시작하는데 같은 `pair.key` 와 짝 토큰의 서버가 이미 증명한다(교체 없음) | `rcm serve` 가 종료 2 이고 stderr 에 `proves this server's identity` 가 있다 | unit(`serve(search=…)` · hello 대역) | PR6 |
| HO77 | 광고하지 않는 서버(루프백 bind)에 짝 토큰이 있고 `rcm serve` | `search` 대역이 한 번도 불리지 않고 `identity` 단계가 `skipped: advertise off` 다 | unit | PR6 |
| HO131 | 광고하는 서버의 망 찾기 결과에 자기 자신과 다른 신원 서버 하나 | `/api/status` 의 `coordinators_seen` 이 그 다른 서버 하나만이다 | unit(찾기 대역) | PR6 |
| HO132 | 망 찾기가 같은 신원 서버를 본다 | `paused.by` 가 `identity_conflict` 다 | unit | PR6 |
| HO133 | HO132 뒤 그 서버가 세 번 연달아 안 보인다 | `paused` 가 그대로다(자동으로 풀리지 않는다) | unit | PR6 |
| HO134 | `coordinators_seen` 에 다른 신원 서버가 있는 페이지를 관리자가 연다 | 띠에 「이 메인을 <name> 에 합치기」 버튼이 있다 | browser | PR6 |
| HO135 | 합치기 시작 때 이 메인에 대기 잡 둘 | 두 잡이 이 메인에서 끝난 뒤에야 노크 요청이 간다 | unit(노크 대역) | PR6 |
| HO136 | `merging` 인 메인에 `rcm run` | 409 `handing_over` 이고 잡 행 수가 그대로다 | unit | PR6 |
| HO137 | 노크가 승인된 뒤 | `worker.toml` 의 `server` 가 다른 메인의 URL 이고 `handed-over.json` 의 `kind` 가 `merge` 다 | unit(노크 · 가짜 서비스) | PR6 |

Excluded (rare): 사람이 `rcm pair` 창을 연 채로 교체 시작 · ① · reports searched (`pair window`), 0 hits — 쓰기 관문의 409 로 끝난다.

Excluded (rare): 두 메인에서 같은 순간 서로를 향해 「합치기」를 누름 · ② · reports searched (`merge`, `합치기`), 0 hits — 둘 다 `merging` 이라 노크를 받지 않아 노크가 만료되고 띠가 다시 보인다(되돌릴 수 있음).

Excluded (rare): 호스트 이름이 같은 두 컴퓨터의 mDNS 인스턴스 이름 충돌 · ① · reports searched (`instance name`), 0 hits.

Excluded (rare): 사람이 B 가 live 인데도 A 의 `handed-over.json` 을 지움 · ① · reports searched (`handed-over`), 0 hits — B 가 광고하면 HO48 의 같은 신원 검사가 막는다.

Excluded (rare): 교체 중 대상 기기의 디스크가 먼저 복사 뒤에 가득 참 · ① · reports searched (`disk full`), 0 hits — HO58 의 되돌림과 같은 길.

Live lane cut (limit): 없음. 3판에도 live lane 행은 없다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

| 이름 | 바꾸는 것 | 빨개질 행 |
|---|---|---|
| `m9-search-error-read-as-none` | `first_role_proposal` 이 `error` 를 무시 | HO20 |
| `m9-auto-main-asks` | 0대 길에서 역할 질문을 함 | HO81 |
| `m9-auto-main-needs-tty` | 비대화형 0대에서 종료 2 | HO82 |
| `m9-blocked-no-retry` | 막힘 다시 찾기를 지움 | HO83 |
| `m9-setup-second-search-skipped` | 쓰기 직전 다시 찾기를 지움 | HO22 |
| `m9-auto-main-bind-lan` | 자동 메인 bind 를 LAN 주소로 | HO31 |
| `m9-wsl-becomes-coordinator` | `first_role_proposal` 이 `in_wsl` 을 무시 | HO75 |
| `m9-move-without-proof` | 짝지은 기기의 알림 갈래에서 hello 확인을 지움 | HO86 |
| `m9-moved-file-ignores-from` | 시작 때 `from` 비교를 지움 | HO89 |
| `m9-fixed-url-moves-without-proof` | mDNS 갈래에서 hello `ok` 확인을 지움 | HO33 |
| `m9-fixed-url-overwrites-state` | 고정 URL 실패 때 `_pair_discovery_failed` 를 부름 | HO34 |
| `m9-loopback-url-follows` | 루프백 고정 URL 도 `discover` 를 받음 | HO35 |
| `m9-run-handing-over-refused` | `rcm run` 이 409 `handing_over` 를 거절로 | HO39 |
| `m9-wait-ignores-to-url` | `rcm wait` 가 503 `to_url` 을 무시 | HO91 |
| `m9-wait-moved-job-not-compared` | `rcm wait` 의 `preset` · `created_at` 비교를 지움 | HO37 |
| `rs-m9-retired-not-followed` | rcmw 가 `handover` 키를 무시 | HO92 |
| `m9-handover-not-target-only` | heartbeat 응답의 `handover` 를 모든 워커에 | HO94 |
| `m9-worker-gate-409` | `/worker/*` 관문이 409 를 돌려줌 | HO104 |
| `m9-handover-gate-skipped` | `_route` 의 관문을 지움 | HO41 · HO51 |
| `m9-handover-no-pause` | 드레인 때 `paused` 를 걸지 않음 | HO41 |
| `m9-handover-seal-with-running` | 봉인 조건에서 도는 잡 수를 빼먹음 | HO42 |
| `m9-seal-with-uploading-bundle` | 봉인 조건에서 묶음 수를 빼먹음 | HO80 |
| `m9-store-allows-job-after-seal` | 스토어 관문을 지움 | HO64 |
| `m9-lease-not-from-heartbeat` | heartbeat 가 리스를 갱신하지 않음 | HO95 |
| `m9-cancel-keeps-self-token` | 취소가 자기 토큰 행을 남김 | HO107 |
| `m9-file-route-any-token` | 받기 라우트의 대상 확인을 지움 | HO98 |
| `m9-file-route-any-path` | 받기 라우트의 목록 확인을 지움 | HO99 |
| `m9-skip-list-ignored` | `HANDOVER_SKIP` 을 무시 | HO97 |
| `m9-secrets-in-plain` | 비밀을 상자 밖 목록에 | HO66 |
| `m9-retire-secret-in-db` | R 을 행에 넣음 | HO101 |
| `m9-pending-ignores-proof-hash` | 대기 B 가 해시를 보지 않음 | HO53 |
| `m9-self-token-not-evidence` | 자기 토큰 요청을 증거로 보지 않음 | HO103 |
| `m9-old-main-no-worker` | 은퇴 뒤 `worker.toml` 을 쓰지 않음 | HO105 |
| `m9-old-server-service-stopped` | 은퇴가 서버 서비스를 `disable` 대신 `stop` | HO106 |
| `m9-retired-start-binds-port` | 은퇴 확인을 포트 뒤로 | HO1 |
| `m9-undo-keeps-retired-row` | 표식이 지워진 A 가 `retired` 행을 지우지 않음 | HO71 |
| `m9-token-cmd-during-handover` | `cmd_token` 의 교체 확인을 지움 | HO60 |
| `m9-key-box-tag-not-checked` | `open_box` 가 꼬리표를 보지 않음 | HO45 |
| `m9-final-refetches-all` | 차이 대신 전부 다시 받음 | HO112 |
| `m9-sum-not-checked` | 러너가 sha256 비교를 지움 | HO113 |
| `m9-place-marker-last` | `place` 에서 `handover-in.json` 을 마지막에 씀 | HO72 |
| `m9-replaced-config-deleted` | 옮겨 두기 대신 지움 | HO115 |
| `m9-port-not-chosen` | 쓰인 포트를 그대로 `to_url` 에 | HO111 |
| `m9-web-start-twice` | 「바꾸기 시작」이 두 번 보냄 | HO125 |
| `m9-web-token-left-in-url` | `#/moved/` 뒤 `replaceState` 를 지움 | HO127 |
| `m9-identity-check-skipped` | 같은 신원 시작 검사를 지움 | HO48 |
| `m9-identity-check-ignores-advertise` | 광고 꺼진 서버도 검사 | HO77 |
| `m9-seen-includes-self` | 망 찾기에서 자기 자신을 빼지 않음 | HO131 |
| `m9-conflict-auto-resumes` | 같은 신원이 사라지면 정지를 스스로 품 | HO133 |
| `m9-merge-before-queue-empty` | 합치기가 대기 잡을 기다리지 않음 | HO135 |

## 8. 개인정보 점검

1.0.0 은 `main` 으로 가므로 아래를 지킨다.

- 시험, 문서, 예시에 운영의 기기 · 프로젝트 · 프리셋 이름을 쓰지 않는다. `build-01` · `linux-01` · 「다른 프로젝트」를 쓴다. 이미 레포에 있는 `rcm-ci` · `linux-checks` 는 써도 된다.
- 키, 토큰, `pair_secret`, 릴리스 비밀, `retire.secret` 은 시험에서 센티널 값으로 쓴다(HO13 · HO66 · HO101). 엔트로피가 높은 문자열 리터럴은 쪼갠다(gitleaks).
- 화면, 오류 문장, 로그에는 비밀 값이 없다(HO13). 옮겨 갈 때 토큰은 URL 조각으로만 싣고 서버로 보내지 않는다(HO127).
- main PR 전의 점검은 메인 세션이 레포 밖의 패턴 파일로 한다.

## 9. 위험

| 위험 | 막는 것 |
|---|---|
| 두 대가 같은 순간 처음 설치 | 쓰기 직전 찾기(HO22). 그래도 둘이면 60초 안에 서로 보고 띠 + 합치기(HO131 · HO134) |
| 찾기가 막힌 컴퓨터가 메인이 됨 | 막힘은 0대가 아니다(HO20). 다시 찾기 3번(HO83) |
| 보이지 않는 메인(광고 끔 · Tailscale · 다른 서브넷 · VPN · WSL2)이 있는데 둘째 메인 | 안내 줄(HO21), WSL 은 메인이 되지 않음(HO75). 다른 서브넷 · 광고 끔은 망 찾기도 못 본다 → 문서 «Two coordinators on one network» |
| 교체 중 A 가 오래 얼어 있음 | 먼저 복사(A 는 평소처럼 일함) → 멈춘 뒤 차이만(HO112). 화면 진행 막대 · 취소 버튼. 운영 크기 `—`(F39) |
| 리스가 끊김 | 리스는 대상 heartbeat(5초)로 갱신(HO95). 끊겼으면 confirm 의 409 로 알고 되돌린다(HO74) |
| 메인 0대 구간에 끊김 | 커밋 지점 + 다시 시작 표(HO8). 은퇴 증명 R · 자기 토큰 접속 두 증거(HO110 · HO103 · HO116). 둘 다 없을 때만 H5 |
| B 가 `pair.key` 로 은퇴 증명을 만들어 냄(2판의 약점) | R 은 A 의 파일에만, 해시만 사본에(HO100 · HO101 · HO53) |
| 「옛 메인 없이 시작」을 A 가 살아 있는데 누름 | `old_main_reachable` 이 참이면 409 `handover_old_main_alive`(장치). 다만 그 값은 B 의 워커(러너)가 적으므로 B 의 워커가 죽어 있으면 거짓으로 보인다 — 그때 막는 것은 확인 대화상자뿐이다(H5) |
| B 를 영영 잃음(① 뒤) | A 의 `handed-over.json` 을 지우는 길(HO71, H10) |
| 봉인 뒤 A 에 생긴 잡이 사라짐 | 스토어 관문 · 스위퍼 건너뜀(HO64) |
| 교체 · 대기 중 재시작한 워커가 종료 2 로 돔 | `/worker/*` 는 503(F51, HO104) |
| 교체 없이 죽은 메인이 돌아옴 · 복원한 사본 | 시작 검사(HO48), 실행 중 같은 신원은 둘 다 스스로 정지(HO132, H6). 광고하는 서버만 · 같은 망 · 찾기가 될 때만 |
| 키 · 비밀 유출 | 대상 K 상자 · 대상 토큰만 받는 라우트(HO98) · 관리자만 시작 · 출력에 없음(HO13 · HO66). **남는 위험**: 짝짓지 않은 기기가 따르는 옛 메인의 알림은 증명이 없다 — LAN 의 가로채는 자가 503 `to_url` 을 꾸며 그 기기를 다른 서버로 보낼 수 있다. 같은 자는 오늘도 평문 토큰을 볼 수 있다(결정 5). `server-moved.json` 은 설정이 바뀌면 무시된다 |
| 경로 조작으로 A 의 다른 파일을 받음 | 목록에 있는 경로만(HO99) |
| 새 메인에서 돌 수 없는 프리셋 | 시작 전 화면(HO124, H9) |
| 웹 토큰이 주소에 남음 | 조각 + `replaceState`(HO127) |
| 시험이 운영(8787, launchd)에 닿음 | `_no_lan_query` · 루프백 고정 URL 제외 · 광고 안 하는 서버는 찾지 않음 · `World` 대역 · 가짜 서비스 관리자 · `production_refusal` · 가드 훅 |
| M8 · M5z · M10 · M12 와 같은 파일 · 아직 없는 함수 | §5 순서. M8 의 `search_servers` · 등록 함수 이름은 M8 이 머지된 명세에서 받는다(questions) |

## 10. 요청서에 돌려줄 것

돌려줄 것은 없다. 이 명세의 출처는 다른 프로젝트의 요청서가 아니다.

## 11. 결정 표

「오너 확인」 칸의 「확정 2026-12-03」은 오너가 결정 페이지에서 답했거나 「진행해」로 승인한 값이다. 그 칸에 오너의 말을 글자 그대로 붙였다. 「추천」은 오너가 승인한 원칙으로 이 계획이 정한 값이고 명세가 머지되면 그대로 승인된다. 3판의 결정 표에 `⛔` 는 없다.

표에 붙인 오너의 말은 오너의 말 2(2026-12-03 오후)에서 왔다. 글자 그대로 옮긴다.

- 승인: 「1. 설치할때 누르는거니까 어쩔수없는거 당연히 알아 / 2. 좋아 그건 당연히 해야할거같긴해 보안때문에 / 그리고 진행해」
- M9-1 의 답: 「(b) 묻지 않고 메인이 된다」
- M9-2 의 답: 「(b) 지금 메인의 웹 화면에서 서브를 골라 버튼을 누른다」
- M9-2 의 메모: 「아니 유저개입이 왜이리 많이하는걸 원하는거야? 추천이 죄다 유저가 직접하길 원하는내용이네?」
- M9-3 의 답: 「(b) 저절로 새 메인의 서브가 된다」

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 580 | 범위 | M9 = 요구 2 의 둘 + 교체 뒤 따라가기 + 같은 망의 다른 메인(알림 · 합치기 · 같은 신원). 「백업에서 올리기」는 1.0.0 에 넣지 않는다(§1.4 의 검토) | 추천 | 요청에 없음(따라가기 · 다른 메인) |
| 581 | 첫 설치 | `--role` 없는 setup 이 찾고 0대 · 오류 없음이면 묻지 않고 `coordinator-worker`(대화형 · 비대화형) | **확정 2026-12-03** (오너: M9-1 「(b) 묻지 않고 메인이 된다」) | **뒤집음**: M5w 「질문 문장 그대로」(`docs/m5w-workplan.md:96`), 2판 581 「제안 · 받는다」 |
| 582 | 막힘 · WSL | 막힘은 10초 간격 3번 찾고 그래도 막히면 묻는다(대화형) · 종료 2(비대화형). WSL 은 메인이 되지 않고 묻는다. `search_servers` 는 M8 의 것 | 추천 | — |
| 583 | 자동 메인의 설정 | `bind = "0.0.0.0"` · `advertise = true` · 나머지 기본값 · 질문 0개 | 추천 | **좁힘**: 결정 241 의 Tailscale 추천(이 길만). 2판의 「LAN 주소」를 바꿈 |
| 584 | 동시 첫 설치 · 나중에 보인 다른 메인 | 쓰기 직전 다시 찾고 보이면 서브 길로. 광고하는 메인은 60초마다 찾고 다른 메인이 보이면 띠 + 「합치기」 버튼: 새 잡을 받지 않고 남은 잡을 다 돌린 뒤 노크(승인 코드 한 번)로 그 메인의 서브가 된다 | 추천 | 요청에 없음(나중의 다른 메인) |
| 585 | Windows | 메인이 되지 않는다 · 교체 대상의 점검이 `target_windows` 로 거절 · `become-coordinator` 종료 2 | 추천 | — (결정 448) |
| 586 | 교체를 시작하는 곳 | 지금 메인의 웹 「근처 기기」 기기 줄의 「메인으로 바꾸기」 → 대화상자(점검 결과) → 「바꾸기 시작」. 대상은 heartbeat 로 받아 워커 안의 러너가 스스로 한다. 결정 404 그대로(서버는 기기 · 다른 서버로 연결하지 않는다). `rcm become-coordinator` 는 같은 API 를 부르는 뒷길. 대상은 짝지은 기기(= Python 워커) | **확정 2026-12-03** (오너: M9-2 「(b) 지금 메인의 웹 화면에서 서브를 골라 버튼을 누른다」, 메모 「아니 유저개입이 왜이리 많이하는걸 원하는거야? 추천이 죄다 유저가 직접하길 원하는내용이네?」) | **뒤집음**: 2판 586(B 에서 명령) |
| 587 | 교체 상태 | `server_state.handover`(`v: 2`): `offered` → `copying` → `draining` → `sealed` → `retired`(A), `pending`(B). 봉인은 `sealed` 커밋(+ 자기 토큰) 뒤 사본. 리스 120초를 대상의 heartbeat 가 갱신. 제안은 600초. DB 판 그대로 | 추천 | — |
| 588 | 쓰기 관문 | `_route` 앞: API 쓰기는 409 `handing_over`, `/worker/*` 는 503 `handing_over`. `copying` 은 관문 없음. 스토어 관문 · 스위퍼 건너뜀. `rcm run` 은 거절로 끝내지 않고 기다렸다 따라감. `rcm token` 2 | 추천 | **바꿈**: 2판 「`rcm run` 2」 |
| 589 | 도는 잡 · 묶음 | 기다린다(상한 없음). 화면의 취소 버튼. `lost` 로 닫지 않는다 | 추천 | — |
| 590 | 키 운반 · 신뢰 | 대상 K 의 HMAC-SHA256 키 흐름 + 꼬리표 상자. 받는 라우트는 그 교체의 대상 워커 토큰만. 교체는 A 의 관리자만 시작 | **확정 2026-12-03** (오너: 「진행해」 — 승인 표 「서버 신원 키: 자동으로 넘긴다(짝지은 기기의 비밀로 봉해서)」) | **좁힘**: 결정 289(교체만 키를 옮긴다). **바꿈**: M5t-c 신원 모델(`core/pairing.py:102-104`) |
| 591 | 커밋 지점 · 은퇴 증명 · live | A 의 `handed-over.json` 이 커밋 지점. 은퇴 증명은 A 만 아는 일회용 비밀 R(행에는 `sha256(R)` 만). B 는 R · A 의 자기 토큰 접속 · 「옛 메인 없이 시작」(A 가 닿으면 409) 셋 중 하나로 live. 교체가 건 정지만 풀린다 | 추천 | — |
| 592 | 옛 메인 | 은퇴 유예 뒤 봉인 때 만든 자기 워커 토큰으로 `worker.toml` 을 쓰고 워커 서비스를 올리고 서버 서비스를 끈다 → 새 메인의 서브. 다시 시작하면 서버로는 포트 전에 종료 0. 사람이 `handed-over.json` 을 지우면 되돌아가는 길 | **확정 2026-12-03** (오너: M9-3 「(b) 저절로 새 메인의 서브가 된다」) | **좁게 뒤집음**: 결정 280 — 교체 승인 한 번을 「사람이 연 창」으로 보고 A 자신의 워커 토큰 하나만. 2판 592 를 뒤집음 |
| 593 | 옮기는 것 | 전부: DB · `data_dir` 의 모든 파일(`HANDOVER_SKIP` 밖) · 밖의 보관함 · 밖의 워커 바이너리 · 상자(`pair.key` · `ssh/` · 설정과 include · 릴리스 비밀 · 저장소 자격). 먼저 복사 → 멈춘 뒤 차이만, 진행률을 화면에. 절대 경로 설정은 B 의 자리로 다시 쓰고, 옮길 수 없는 경로는 시작 전에 화면에 | **확정 2026-12-03** (오너: 「진행해」 — 승인 표 「교체 때 옮길 것: 전부(대기 · 예약 잡의 소스, 남은 산출물, 보관함, 릴리스 비밀 폴더는 신원 키처럼 봉해서). 새 메인에서 사람이 다시 넣을 것이 없게」) | **뒤집음**: 2판 593 |
| 594 | 대상의 점검 | 대상이 스스로 본다: `target_windows` · `target_version_differs` · `target_clock_skew` · `target_disk_short` · `target_would_overwrite_service` · `target_production` 은 거절, 포트는 빈 것을 고름, 이미 있는 서버 설정 · DB 는 옮겨 둠, 돌 수 없는 경로는 `missing`. 결과는 화면에 | 추천 | — |
| 595 | 서비스 | B: live 뒤 서버가 옛 워커 서비스를 멈추고 끈다(서버 서비스는 러너가 올림). A · 합친 메인: 워커 서비스를 올리고 자기 서버 서비스를 끄기만. 등록 함수는 M8 PR3 | 추천 | **뒤집음**: 결정 241 「등록 · 시작 안 함」(교체 · 합치기에서) |
| 596 | 따라가기 | 옛 메인의 알림(`to_url`)이 본선: 짝지은 기기는 같은 신원 증명 뒤, 짝짓지 않은 기기 · Rust 워커는 알림대로. 알림을 놓친 짝지은 Python 기기는 mDNS(5번 실패 뒤, 루프백 제외). 옮긴 주소는 `server-moved.json`(설정이 바뀌면 무시). 브라우저는 토큰을 조각으로 실어 새 메인으로 | **확정 2026-12-03** (오너: 「진행해」 — 승인 표 「교체 뒤 서브 · 클라이언트: 저절로 새 메인을 따라간다」) | 요청에 없음. **뒤집음**: `docs/configuration.md:1518` · 결정 285 |
| 597 | `rcm wait` 와 옮긴 서버 | 503 `to_url` 이면 바로 옮김. 없으면 60초 창 안의 실패한 폴링마다 다시 찾음. `preset` · `created_at` 이 같을 때만 이어 감, 다르면 3 | 추천 | — |
| 598 | 같은 신원 | 시작 검사(광고하는 서버, 증명하는 서버가 있으면 종료 2). 실행 중 60초 망 찾기가 같은 신원을 보면 스스로 정지(`identity_conflict`)하고 띠 — 자동으로 풀지 않는다 | **확정 2026-12-03**(시작 검사 — 오너: 「진행해」, 2판 Q4 (a) 「그대로」) · 추천(실행 중 정지) | 요청에 없음. **좁힘 + 강제**: 결정 289 |
| 599 | 레인 | PR1 short · PR2~PR6 full(§3 「Lane」 다섯 조건에 걸리지 않는 것만 short) | **확정 2026-12-03** (오너: 「진행해」 — 승인 표 「전체 · 만드는 방식: 꼼꼼한 길(조건에 안 걸리는 둘만 짧은 길)」) | — |

### 11.1 오너에게 물을 것

없다. Q1~Q6 과 레인은 위 표의 확정 행이다. 3판이 새로 정한 갈래는 오너가 「진행해」로 승인한 원칙으로 정한 「추천」이다. 582 · 583 · 584 · 587 · 588 · 591 · 594 · 595 · 597 과 598 의 실행 중 정지가 그렇다.

이 문서가 「확정 Q1 (b)」처럼 적는 Q 번호는 2판이 오너에게 물었던 질문의 번호다. 질문과 확정 행은 아래와 같다.

- Q1(581): 같은 망에 메인이 안 보이는 첫 설치에서 무엇을 하나. 오너는 M9-1 에서 (b) 를 골랐다.
- Q2(586): 교체는 어디서 시작하나. 오너는 M9-2 에서 (b) 를 골랐다.
- Q3(596): 주소를 고정해 둔 서브와 클라이언트도 새 메인을 따라가나. 승인한 값은 「저절로 새 메인을 따라간다」다.
- Q4(598 · 580): 메인이 교체 없이 죽었을 때 무엇을 하나. 확정한 것은 (a) 다. 새 명령을 만들지 않고 문서의 길을 쓴다. 같은 신원 서버가 이미 망에 있으면 광고하는 서버가 시작을 거절한다.
- Q5(593): 무엇을 옮기나. 승인한 값은 「전부」다.
- Q6(590): 교체가 서버의 신원 키를 새 메인에 보내는 조건은 무엇인가. 승인한 값은 「자동으로 넘긴다(짝지은 기기의 비밀로 봉해서)」다.
- 레인(599): PR 마다 full 인지 short 인지 정한다. 승인한 값은 「꼼꼼한 길(조건에 안 걸리는 둘만 짧은 길)」이다.

## 12. 격리 반박에서 바뀐 것

### 12.1 1판: 시나리오 작성자 표에서 바꾼 행

1판에서는 시나리오 작성자의 표에서 바꾼 행을 이 절에 적었다. 「작성자 행」은 작성자가 매긴 번호다. HO1 과 HO7 행의 끝에는 2판에서 다시 바뀐 것을 덧붙였다.

표 안의 ⛔ 표시, 절 번호, 행 번호는 1판 때의 것이다. HO19 는 3판에서 뺐다(§12.3).

| 작성자 행 | 바뀐 것 | 왜 |
|---|---|---|
| HO1 | 「어느 시각에도 2xx 는 한 대 이하」「잡 번호 교집합」을 뺐다. 남은 결과: 은퇴한 A 가 다시 시작해도 포트를 잡지 않는다. 2판: live lane → pytest(r1-b #5) | 한 행 한 결과(scenario-trace). 「한 대 이하」는 HO39 · HO51 · HO46 이 나눠 본다 |
| HO2 | (i) 만 남겼다(고정 URL 워커가 둘이 증명하면 옮기지 않음). (ii) 돌아온 옛 메인은 HO48 로 | (ii) 는 같은 신원 시작 검사(598)의 결과다 |
| HO5 | 「lost 면 3」 갈래를 뺐다 | 설계가 도는 잡을 기다린다(589). lost 로 닫는 길이 없다 |
| HO7 | 60초 안 · 밖 둘을 HO7 · HO38 로 나눴다. 명시 URL 갈래는 HO36. 2판: live lane → e2e(r1-b #5) | 한 행 한 결과 |
| HO8 | 「메인 0대 구간을 출력으로 말한다」를 빼고 「다시 친 뒤 둘 중 하나」만 | 0대 구간의 말은 종료 3 문장(§4.5 11단계)이고 HO8 의 결과와 다르다 |
| HO11 | (ii) 「키 없이 DB 만 복원」은 기존 동작(결정 306)이라 뺐다 | 기존 시험이 이미 잠근다 |
| HO12 | 토큰 표 비교만 남기고 「교체 구간의 발급 · 폐기」는 HO60(거절)로 | 교체 중에는 발급 · 폐기가 거절되므로 반영할 것이 없다 |
| HO13 | 파일 모드 확인을 HO61 로 나눴다. 「A↔B 전송 구간 캡처」는 HO13 의 「꾸러미」 범위로 | 한 행 한 결과. 전송 바이트 = 꾸러미 |
| HO14 | 「백업 없이 승격」을 「A 가 꺼져 있으면 거절」로 바꿨다 | ⛔ Q4 기본값 (a) |
| HO15 | 승격 명령 대신 `--reuse-data-dir` 복원 + 따라가기 로 바꿨다. 「잡 번호가 사라진다는 출력」을 뺐다 | ⛔ Q4 기본값 (a). 출력할 명령이 없다 |
| HO16 | 「DB 판 · 프리셋 키」를 「버전 문자열이 다르면 거절」로 | 594. 같은 버전이면 같은 판 · 같은 키다 |
| HO17 | 「광고가 꺼진 구성 안내」를 HO21 · HO31 로 나눴다 | 한 행 한 결과 |
| HO18 | 「찾은 서버의 이름과 주소를 먼저 보인 뒤에만 인증된 요청」을 뺐다 | M8 몫(찾은 메인 고르기 · 짝짓기) |
| HO19 | 비대화 종료 코드 질문은 RESOLVED(`setup.py:1038-1040`, 지금처럼 2) | 비대화 실행은 찾지 않는다(581) |
| HO20 | 「종료 ≠ 0 · `server.toml` 0」을 「기본 답 없음 + errno 줄」로 | 대화형은 사람에게 묻는다. 막힘을 실패로 끝내면 사람이 역할을 고를 수 없다 |
| HO21 | undecided → 안내 줄이 결과 | 581 · ⛔ Q1 |
| HO22 | undecided → 쓰기 직전 다시 찾기의 종료 1 | 584 |
| HO23 | (a) 만 PR1 에, (b) 는 HO62 로. 「(a) 뒤 이어지는가」는 기본 답 `worker` 로 풀림 | 585 |
| HO24 | 웹 화면(CDP · 390px · ko/en) 부분을 뺐다 | 웹 화면 없음(⛔ Q2 기본값 (a)) |
| HO25 | 「둘 다 광고하는 구간」을 뺐다(대기 B 는 광고하지 않는다, HO52). 「상한 시간」은 「다섯 번째 실패, 네 번째에는 아님」으로 | 시간을 잰 적 없음(F40) |
| HO26 | undecided → 짝지은 Python 은 따라간다(HO26), 다른 기기는 그대로(HO35), 토큰은 증명 없는 서버에 안 감(HO33) | 596 · ⛔ Q3 |
| HO27 | 「새 409 코드 · 웹 안내」를 뺐다 | 은퇴한 A 는 듣지 않는다(592) → 보내기 전 실패 2 |
| HO28 | 「`concurrency_scope = host`」「A 의 워커 토큰 자동 발급」을 뺐다 | A 는 자동으로 서브가 되지 않는다(592) |
| HO29 | 「비밀 폴더가 없으면 409」를 뺐다 | 기존 동작(릴리스 라우트의 `setup_incomplete`) |
| HO30 | (a)(b)(c)(e) 「기존 시험 파일을 고치지 않는다」를 뺐다. (d) 만 남김 | 시험에 태그를 달 수 있는 결과가 아니다. P3 가 diff 로 본다(AGENTS.md 「Tests first」) |
| Cut C1 | 행 HO55 로 넣었다(시계 차 > 3600초면 시작 전 거절) | 되돌릴 수 없는 결과(보존 정리) |
| Cut C2 | 결정 593 으로 정했다. 행은 HO4(로그) · HO29(설정) | ⛔ Q5 |
| Cut C3 · C4 · C5 · C6 · C7 | 행으로 넣지 않았다 | C3: `public_url` 을 옮기지 않는다(593). C4: 같은 버전만(594). C5: 확인 목록(HO56)과 `rcm doctor`. C6: 정지는 HO57, 예약 잡은 기존 `expired` 규칙. C7: 웹 화면 없음 |
| Excluded 「A 디스크 가득 + 복사」 | 행 HO49 · HO58 로 넣었다 | edge-scope 가 「가득 찬 디스크」를 흔한 일로 적는다 |

### 12.2 2판: 격리 검증 1라운드

검토한 커밋은 `e749d38e` 다. 검증자 둘(r1-a · r1-b)은 서로의 표를 보지 않고 따로 검토했다. 지적 24건과 미확인 셋을 한 줄씩 적는다.

아래 표의 절 번호, PR 번호, 변이 이름, ⛔ 표시는 2판 때의 것이다. 3판에서 다시 바뀐 지적 다섯은 「결정」 칸 끝에 「3판: §12.3」을 붙였다.

| 지적 | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|
| r1-a #1 대기 잡의 입력(트리 · manifest · 블롭)이 꾸러미에 없어 B 에서 404 `snapshot file is missing` | HIGH | 593 이 트리 · 블롭 캐시를 옮기지 않음. HO3 은 DB 칸만 비교 | 대기 · 예약 잡의 `tree.tar.gz` · `manifest.json` · 참조 블롭을 옮긴다(F43 · F44, §4.4). 새 행 HO68(PR3 꾸러미) · HO78(PR4 B 에서 실행). 변이 `m9-queued-inputs-not-bundled` | 고침(593 · ⛔ Q5 선택지 글 고침) |
| r1-b #1 같은 지적(로컬 레인 `worker.py:642-647` 포함, Q5 선택지 글이 오해를 줌) | HIGH | 같음 | 위와 같음. Q5 (a) 글에 입력을 적었다 | 고침 |
| r1-b #2 끝난 잡의 산출물 묶음이 옮기지도 · 적지도 않음 | HIGH | `artifacts/` 언급 없음 | `ready` · 만료 전 묶음을 옮긴다. 봉인은 수집 · 업로드 중 묶음 0 일 때(F45). `plan.sizes.artifacts_bytes`. 행 HO69 · HO79 · HO80. 변이 둘 | 고침(589 · 593) |
| r1-a #2 사본은 `draining` 인데 B 는 `sealed` 행으로 대기를 안다 | MED | 봉인 = 사본 → `sealed` | 봉인 순서를 `sealed` 커밋 → 사본으로. B 는 행을 `pending` 으로 바꾼다(§4.3 「드레인과 봉인」 · §4.6). HO51 은 실제 봉인 꾸러미로, 변이 `m9-copy-before-seal` | 고침(587) |
| r1-a #3 6단계 밖(7~10)에 리스 갱신이 없고 11 의 409 `no_handover` 처리가 없다 | MED | 6단계 · `--no-service` 대기만 갱신 | 리스 지킴이 스레드(`start`~`commit`), 409 `no_handover` → 되돌림 · 종료 1. 행 HO73 · HO74 | 고침(587 · 591). 3판: §12.3(리스 지킴이 → heartbeat) |
| r1-a #4 `place` 중 끊기면 `handover-in.json` 없이 DB · `pair.key` 만 남아 다시 치기가 F11 로 거절 | MED | `handover-in.json` 을 키 · DB 뒤에 씀 | `handover-in.json` 을 먼저 쓰고 `check` 가 이어 하기로 안다. 행 HO72, 변이 `m9-place-marker-last` | 고침(591) |
| r1-a #5 ① 뒤 B 를 영영 잃으면 A 로 돌아가는 길이 없다 | MED | 없음 | 사람이 `handed-over.json` 을 지우면 A 가 행을 지우고 정지를 되돌린 뒤 같은 신원 검사(§4.6). 행 HO71, 새 절 «When the coordinator is gone» 이 적는다 | 고침(592). 3판: §12.3(되돌아가는 길은 그대로, H10) |
| r1-a #6 내부 잡 생성(`submit_internal_check` · `create_job`)이 관문을 우회 | MED | `_route` 관문만 | 스토어 관문(`sealed` · `pending`) + `sweep_checks` 건너뜀(F47). 행 HO64 | 고침(588) |
| r1-a #7 «When the coordinator is gone» 절이 없다 · «A fresh data_dir» 는 제목이 아니다 | MED | 없는 절을 오류 글이 가리킴 | PR4 가 새 절을 쓴다(F48, §5). §1.5 Q14 의 인용을 «Resetting the server's identity»(`:1636`) · 문단 `:1658-1660` 으로 | 고침 |
| r1-a #8 `rcm wait` 가 창의 시작에 한 번만 찾아 B(대기, 광고 안 함)를 못 본다 | MED | 창의 시작에 한 번 | 창 안의 실패한 폴링마다(§4.2 「`rcm wait`」). 행 HO65, 변이 `m9-wait-rediscovers-once` | 고침(597) |
| r1-a #9 시험이 진짜 LAN 에 닿음(`serve()` 의 찾기 · e2e 찾기 · `STARTUP_STEPS`) | MED | `World` 대역만 말함 | 같은 신원 검사는 광고할 때만 · `serve(search=…)` · `STARTUP_STEPS = 13` · 루프백 고정 URL 은 안 따라감 · conftest `_no_lan_query`. 행 HO77 · HO35 고침 | 고침(596 · 598) |
| r1-a #10 머지 순서 모순 · M5z PR1 과 겹침 · M8 확인 불가 | MED | PR3 시작이 PR1 만 | PR3 시작 = PR1 · PR2 머지. M5z PR1 과의 순서를 적음. M8 은 명세가 `origin/dev` 에 없어 메인 세션이 정한다고 적음 | 고침(§5 · §6 10번) |
| r1-a #11 신뢰 모델이 말없이 바뀜(K + admin → `pair.key`) | MED | §9 「K 없이는 못 연다」 만 | §1.3 새 행 · §4.4 · §9 · 590 을 ⛔ Q6 로 | 오너에게(⛔ Q6, POLICY). 3판: §12.3(⛔ Q6 → 확정 590) |
| r1-a #12 (a) HO57→HO58 (b) 「590 · 591」→「590 · 598」 (c) `setup.py:1849` | LOW | 어긋남 | 셋 다 고침 | 고침 |
| r1-b #3 B 의 보관함이 영영 `unavailable` | MED | 「A 에 둔다」만 | B 의 `place` 가 표식을 만든다 → 옛 행 `failed(missing)`, 새 보관 됨(F46). 확인 · 끝 화면에 수. 행 HO70 | 고침(593). 3판: §12.3(보관함은 이제 옮긴다) |
| r1-b #4 `commit`→`live` 경계에서 A 가 유예 뒤 닫히면 다시 치기가 증명을 못 받는다 | MED | 「정확히 하나」 | 받은 증명을 파일에 적고, 유예 중 `GET` 이 증명을 싣는다. 다시 치기 표(§4.5). 남는 한 자리(confirm 보냄 · 답 저장 전 · A 닫힘)는 종료 3 으로 HO63 에 따로. HO8 은 그 자리를 뺀다 | 고침(591 · 592) |
| r1-b #5 HO1 · HO7 이 live lane 행이라 변이가 pytest 에서 빨개질 행이 없다 | MED | live lane 둘 | HO1 unit + e2e, HO7 e2e(프로세스 안). live lane 행 0 | 고침 |
| r1-b #6 PR3 코드(상자 · 꾸러미)를 지키는 행 · 변이가 PR4 에 | MED | HO45 · HO13 · HO61 이 PR4 | HO45 를 PR3 `open_box` 단위로, 옛 결과는 HO67(PR4). PR3 에 HO66(꾸러미 · plan 누출) · HO68 · HO69. HO61(B 의 파일)은 PR4 코드라 PR4 그대로 | 고침 |
| r1-b #7 기존 setup 시험이 `World.search` 기본값으로 진짜 LAN 에 묻는다 | MED | 지시 없음 | conftest `_no_lan_query` · `Fake` 에 `search` 대역(§4.1 「시험이 LAN 에 묻지 않게」, F41) | 고침(582) |
| r1-b #8 「아무도 답하지 않음」 안내에 WSL2 NAT · VPN 이 없고 WSL 이 메인을 제안받음 | MED | 네 경우 | VPN 을 안내에, WSL 은 제안 없음(`wsl_unknown`, F49). 행 HO75 · HO21 고침 | 고침(581, Q1 글) |
| r1-b #9 `docs/commands.ko.md` 가 문서 목록에 없다 | LOW | 없음 | PR2 · PR3 · PR4 shared 에 더함(F50) | 고침 |
| r1-b #10 `active_paired_tokens` 는 수만 준다 | LOW | 함수 이름 없음 | 새 `Store.paired_token_ids()`(F36) | 고침 |
| r1-b #11 F31 `setup.py:1861-1870` → `1849-1869` | LOW | 어긋남 | 고침 | 고침 |
| r1-b #12 PR3 시작 조건이 PR1 만 | LOW | 〃 | r1-a #10 과 같이 고침 | 고침 |
| r1-a unknown: M8 명세가 `search_servers` 에 기대는지 | — | — | `origin/dev` 276b2355 에 M8 명세 없음. §5 에 메인 세션 몫으로 | 메인 세션 |
| r1-b unknown 1: 열지 않은 인용(F16 · F18 본문 · Rust) | — | — | F16 에 `cli.py:529-541` 더함, F18 은 `client.py:2025-2080` 을 다시 읽어 맞음을 확인. Rust 쪽 인용은 이 재료에 없다(문서 `configuration.md:1557-1560` 만) | 확인 |
| r1-b unknown 2: 옮긴 뒤 B 설정에 `worker_binaries_dir` 가 없어 Rust 워커가 Python 으로 떨어질 수 있음 | — | 언급 없음 | 끝 화면 · 확인 화면에 안내 줄(§4.4). 떨어지는 동작 자체는 코드로 확인하지 않았다(`—`) | 안내로 고침. 3판: §12.3(워커 바이너리는 이제 옮긴다) |

### 12.3 3판: 오너의 플러그 앤 플레이 원칙

격리 반박이 아니라 오너의 말(2026-12-03 오후)로 바뀐 것이다. 2판의 고침은 하나도 되돌리지 않았다.

| 무엇 | 2판 | 3판 | 근거 |
|---|---|---|---|
| 첫 설치 | 제안 + Enter | 묻지 않고 메인 | 확정 581 |
| 교체 시작 | B 의 CLI + admin 토큰 | A 의 웹 버튼, B 는 heartbeat 로 | 확정 586 |
| 옛 메인 | 멈추고 안내 | 저절로 서브 | 확정 592 |
| 옮기는 것 | 보관함 · 비밀 · 자격 · 바이너리 제외 | 전부, 먼저 복사 → 차이 | 확정 593 |
| 따라가기 | 짝지은 Python 만, 설정을 고치라는 안내 | 알림으로 모두, `server-moved.json` | 확정 596 |
| 은퇴 증명 | `pair.key` MAC(B 가 만들 수 있었다) | 일회용 비밀 R + 자기 토큰 접속 | in 파일 §3 9 |
| 워커 관문 | `/worker/register` 409 → 재시작한 워커 종료 2 | 503(F51) | 3판에서 찾은 결함 |
| 리스 | 따로 도는 지킴이 스레드 | 대상 heartbeat | 러너가 워커 안 |
| 같은 신원 검사 | PR3, 시작 때만 | PR6, 시작 + 실행 중 정지 | 584 와 같은 찾기 |
| PR 분할 | 넷 | 여섯(PR5 웹 · PR6 다른 메인) | 화면이 본선 |

2판의 격리 검증 고침 가운데 지킨 것은 아래와 같다. 괄호 안은 §12.2 의 지적이다.

- 대기 잡의 입력과 묶음을 옮긴다(r1-a #1 · r1-b #1 · #2).
- 봉인은 `sealed` 커밋 뒤에 사본을 뜬다(r1-a #2).
- 리스가 만료되면 409 `no_handover` 로 알고 되돌린다(r1-a #3).
- `handover-in.json` 을 먼저 쓴다(r1-a #4).
- A 로 되돌아가는 길을 둔다(r1-a #5).
- 스토어 관문을 둔다(r1-a #6).
- 새 절 «When the coordinator is gone» 을 쓴다(r1-a #7). 맡는 PR 은 PR6 으로 옮겼다.
- `rcm wait` 는 실패한 폴링마다 다시 찾는다(r1-a #8).
- 시험이 LAN 에 닿지 않는다(r1-a #9 · r1-b #7).
- 머지 순서를 적는다(r1-a #10).
- 신뢰 모델을 이름으로 적는다(r1-a #11).
- WSL(r1-b #8), `commands.ko.md`(r1-b #9), `paired_token_ids`(r1-b #10).

시나리오 행은 아래처럼 바뀌었다.

| 행 | 3판 | 왜 |
|---|---|---|
| HO19 | 뺐다 | 2대 이상의 목록은 M8 의 고르기 목록이 덮는다(M8 PR1) |
| HO17 · HO18 · HO20 · HO22 · HO23 · HO31 | 결과를 고쳤다(자동 메인 · 서브 길 · `0.0.0.0`) | 581 · 583 · 584 |
| HO14 · HO16 · HO55 · HO56 · HO62 · HO59 · HO54 | 뒷길 CLI 또는 점검 답의 결과로 | 586 · 594 |
| HO27 | 「교체 내내 꺼져 있던」 짝짓지 않은 클라이언트로 좁힘 | 596(H11) |
| HO39 | 종료 2 → 기다림 | 588 |
| HO53 | 틀린 해시의 증명 | 591 |
| HO63 | 「옛 메인 없이 시작」이 보이는 조건 | 591 |
| HO70 | 보관함 `failed(missing)` → 옮긴 항목을 내려받음 | 593 |
| HO28 · HO29 | 결과 하나로 좁힘 · `public_url` 다시 쓰기 | 한 행 한 결과 · 593 |
| HO73 | 뺐다 | 리스는 heartbeat 가 지킨다 — HO95 가 덮는다 |
| HO81~HO137 | 새 행 | 자동 메인 · 알림 따라가기 · 받기 라우트 · R · 옛 메인 서브 · 러너 · 웹 · 다른 메인 |
| HO48 · HO77 | PR3 → PR6 | 같은 신원 검사를 PR6 로 |
| HO45 · HO66 · HO68 · HO69 | 그대로(PR3), HO66 에 비밀 · 자격 센티널 | 593 |

변이도 바뀌었다. 2판의 변이 29개 가운데 열하나가 3판의 표에 없고 3판의 변이는 50개다. 없어진 것과 그것을 대신하는 것은 아래와 같다.

- `m9-wait-rediscovers-once`: HO65 는 남지만 3판의 본선은 알림이다.
- `m9-copy-before-seal`: 대신하는 변이는 재료에 없음.
- `m9-queued-inputs-not-bundled` · `m9-artifacts-not-bundled`: 옮기는 목록이 data_dir 통째라서 `m9-skip-list-ignored` 가 대신한다.
- `m9-live-without-retired-proof`: `m9-pending-ignores-proof-hash` 가 대신한다.
- `m9-handing-over-exits-3`: `m9-run-handing-over-refused` 가 대신한다.
- `m9-lease-keeper-stops-at-fetch`: `m9-lease-not-from-heartbeat` 가 대신한다.
- `m9-proposal-bind-tailscale`: `m9-auto-main-bind-lan` 이 대신한다.
- `m9-wsl-proposes-coordinator`: `m9-wsl-becomes-coordinator` 가 대신한다.
- `m9-handover-lease-not-restoring-pause` · `m9-confirm-after-expiry`: 3판의 표에 없다. 뺀 이유는 재료에 없음. 이 둘이 빨갛게 하던 HO43 과 HO47 은 3판의 표에 남아 있다.

## 13. 구현하며 바뀐 것

비어 있다. 승인 뒤에 메인 세션만 채운다.
