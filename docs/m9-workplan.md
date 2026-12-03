# M9 작업 명세: 첫 설치가 메인 · 메인 교체

> 이 문서는 M9 의 작업 명세 2판이다(2판 — 격리 검증 1라운드 반영). 2판은 1판(커밋 `e749d38eeb28e2af7cb8e6f1e3bc10250dc9941f`)에서 격리 검증 1라운드의 지적을 고친 판이다. 지적마다 무엇을 했는지는 §12.2 에 적었다. M9 는 rcm 1.0.0 을 이루는 묶음 가운데 하나이고 오너의 요구 2 하나를 덮는다(§1). 오너에게 물을 것 여섯(Q1~Q6)과 PR 마다의 레인은 아직 답을 받지 않았다(§11.1). §11 에서 「추천」이라고 적은 결정은 이 계획이 권하는 값이며 오너가 정한 것이 아니다.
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
> 결정 번호는 580 부터 599 까지 스무 개를 모두 쓴다. 남은 번호가 없어서 2판은 새 번호를 쓰지 않고 있는 번호의 내용을 고쳤다. 시나리오 접두어는 `HO` 이고 이 접두어를 쓰는 기존 시험은 0건이다.
>
> 기준 커밋은 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 다. origin/dev 이다. 이 문서에 적은 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 `setup.py` · `core/setup.py` 처럼 적기도 한다.
>
> 이 문서에서 「메인(메인워커)」은 코디네이터다. `coordinator-worker` 역할로 도는 `rcm serve` 를 가리킨다. 「서브(서브워커)」는 원격 워커(`rcm worker`)다. A 는 지금의 메인이고 B 는 메인이 될 서브다.

## 0. 한 줄

이 계획은 같은 망에 처음 설치한 컴퓨터를 메인으로 제안하고 서브를 메인으로 바꾸는 명령을 만든다. 메인이 바뀐 뒤에는 짝지은 기기가 새 메인을 따라간다.

**첫 설치.** `rcm setup` 을 역할 없이 대화형으로 실행하면 setup 은 먼저 같은 망에서 메인을 찾는다. 메인이 0대면 `coordinator-worker` 를, 1대 이상이면 `worker` 를 기본 답으로 내민다. 찾기가 막혔거나 WSL 안이면 기본 답이 없다. 막혔다는 것은 소켓을 열지 못했거나 송신에 실패했다는 뜻이다. 역할은 사람이 Enter 로 받아야 정해진다(결정 581 · 582).

**교체.** 서브 B 에서 `rcm become-coordinator` 를 실행하고 A 의 admin 토큰을 넣는다. A 는 새 잡을 받지 않고 도는 잡이 끝나기를 기다린다. 그 뒤 큐 그대로를 넘긴다. 넘기는 것은 DB 사본, 잡 로그, 대기 잡의 입력(트리 · manifest · 그 블롭), 받을 수 있는 산출물 묶음, 서버 설정, 서버의 신원 키 파일 `pair.key` 다. `pair.key` 는 B 의 `pair_secret` 으로 잠근 상자에 담아 보낸다. B 의 서버는 「대기」로 뜬다. A 가 B 의 확인을 검증하고 은퇴 표식을 쓰고 멈춘 뒤에만 B 가 일을 받기 시작한다(결정 586~595).

**따라가기.** 짝지은 Python 워커와 클라이언트는 루프백이 아닌 고정 주소가 다섯 번 연달아 닿지 않으면 같은 신원을 증명하는 서버로 옮긴다(결정 596 · 597). Rust 워커와 짝짓지 않은 기기는 사람이 손으로 주소를 바꾼다.

DB 판(v27), `/api/status` 의 `schema_version`(1), 워커 프로토콜(2), mDNS TXT 는 그대로다.

오너가 답해야 머지할 수 있는 결정은 Q1~Q6 이 걸린 여섯과 레인이다. 질문과 추천은 §11.1 에 있다.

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

요구 2 를 둘로 나눴다. 첫 설치가 메인이 되는 것(①)과 서브가 메인으로 바뀌는 것(②)이다. ②′ 와 ②″ 는 요청에 없는 것이다. 요청과 다르게 정한 곳은 표에 「요청과 다름」, 「요청에 없음」으로 적었다.

| 원하는 것 | 요청이 말하는 것 | 이 계획이 정하는 것 |
|---|---|---|
| ① 첫 설치가 메인 | 「해당 와이파이망에 최초로 설치한 컴퓨터가 메인워커가 되며」 | 설치 때 같은 망을 찾고 0대면 메인을 **제안**한다. 사람이 Enter 로 받는다. 막힘 · WSL · 보이지 않는 메인 · 동시 설치 때 메인이 둘 생기지 않게 하려는 것이다(581 · 582 · 584, ⛔ Q1). **요청과 다름**: 「된다」→「제안하고 받는다」 |
| ② 서브가 메인으로 | 「나중에 서브워커들이 붙어도 서브워커가 메인워커로 변경할 수 있도록 한다」 | 서브에서 시작하는 교체 명령 `rcm become-coordinator`(586, ⛔ Q2). 옛 메인은 멈추고, 서브로 다시 붙이는 법은 안내만 한다(592. **요청에 없음**: 옛 메인이 어떻게 되는지는 요청에 없다) |
| ②′ 교체 뒤 다른 기기 | 요청에 없음 | 짝지은 Python 워커 · 클라이언트는 따라간다(596, ⛔ Q3). Rust 워커 · 짝짓지 않은 기기는 손으로 바꾼다 |
| ②″ 메인이 죽었을 때 | 요청에 없음 | 새 명령 없음. 있는 문서 길(백업 복원 · 새로 시작) + 새 문서 절 «When the coordinator is gone» + 같은 신원 서버가 이미 광고 중이면 시작 거절(598, ⛔ Q4) |

### 1.2 이미 확정된 것

아래 결정은 이미 확정됐고 이 계획은 그대로 따른다.

- 결정 289(`docs/m5tc-workplan.md:1329`)는 「DB 와 키를 함께 두 살아 있는 코디네이터에 복원하는 것은 지원하지 않」는다고 정했다. 그래서 교체는 한 번에 한 대만 살아 있게 만든다. 이 계획은 289 를 뒤집지 않는다. 「교체 명령이 한쪽을 은퇴시킨 뒤에만 다른 쪽이 일을 받는다」로 좁혀 쓴다(§11 의 590 · 598).
- 결정 306(`docs/m5tc-workplan.md:1346`)에 따라 `pair.key` 가 없고 짝 토큰이 살아 있으면 서버는 기동을 거절한다. 조용히 새 키를 만들지 않는다. 그래서 B 는 키 없이 서버가 되지 않는다.
- 결정 309 · 310(`docs/m5tc-workplan.md:1349-1350`)에 따라 3xx 응답을 따르지 않는다. 다시 찾기는 hello 가 `ok` 인 후보가 정확히 하나일 때만 옮긴다. 따라가기(결정 596)도 이 두 규칙을 그대로 따른다.
- 결정 280(`docs/m5tc-workplan.md:1320`)에 따라 토큰은 사람이 연 창에서만 발급한다. 그래서 옛 메인을 서브로 붙일 때 토큰을 자동으로 발급하지 않는다(결정 592).
- 결정 404(`docs/m5w-workplan.md:725`)에 따라 서버는 기기로 연결하지 않고 기기가 당긴다. 교체에서도 기기인 B 가 서버인 A 에서 당긴다. A 는 B 로 연결하지 않는다.
- 결정 448(`docs/m5y-workplan.md:1204`)에 따라 Windows 에서는 코디네이터 명령을 전부 거절한다. 그래서 Windows 는 메인 제안의 대상도 교체의 대상도 되지 않는다(결정 585 · 594).
- 결정 34(`PLAN.md:689`)에 따라 mDNS TXT 는 `v` · `name` · `lanes` 만 싣는다. 세대 번호 같은 것을 TXT 에 싣지 않는다.
- 결정 255(`docs/m5t-workplan.md:1044`)는 워커 이름당 세션을 하나로 두고 새 세션이 옛 세션을 펜싱하게 했다. 이것은 워커 세션의 펜싱이다. 서버 둘을 막는 장치가 아니다(§3 F27). 이 명세의 입력 파일이 단서로 든 「M5t-b 세션 펜싱」은 확인했고 쓰지 않는다.
- PLAN 의 「fail-open 금지」(`PLAN.md:531-543`)는 모르는 것을 「없다」로 그리지 않는다는 원칙이다. 그래서 찾기가 막힌 것을 「메인 0대」로 읽지 않는다(결정 582). `rcm wait` 은 결과를 모를 때 3 으로 끝난다. 그래서 따라가기에서도 다른 잡을 같은 잡으로 읽지 않는다(결정 597).

### 1.3 뒤집거나 좁히는 기존 결정

이번 요구가 기존 결정을 뒤집을 때는 어느 결정을 왜 뒤집는지 명세에 적기로 했다. 아래 표가 그 목록이다. §11 의 결정 표에도 같은 표시를 했다.

| 기존 | 어디 | 이 계획 | 왜 |
|---|---|---|---|
| 「대화형 `rcm setup` 의 질문 문장은 바꾸지 않는다」 | `docs/m5w-workplan.md:96` | **뒤집음**: 역할 질문 앞에 찾기 결과 한 줄과 기본 답이 생긴다(581) | 요구 2 · 요구 5 「처음 설치할때 자동으로 검색」. 오너 파일이 이 뒤집음을 요구 5 에 이미 적었다 |
| 결정 241 의 bind 추천 「Tailscale 추천(고르면 `advertise = false`)」 | `docs/m5t-workplan.md:1034`, `core/setup.py:271-279` | **좁힘**: 첫 설치 제안 경로에서만 LAN 주소 + 광고 켬을 기본으로 한다(583). `--role` 을 준 경로는 그대로 | Tailscale bind 는 광고를 꺼서 다음 설치가 이 메인을 못 찾고 둘째 메인이 된다 |
| 결정 241 「등록·시작은 안 하고 명령만」 | `docs/m5t-workplan.md:1034`, `core/setup.py:573` | **뒤집음(이 명령에서만)**: `rcm become-coordinator` 는 B 의 서버 서비스를 올리고 B 의 워커 서비스를 내린다. `--no-service` 면 명령만 찍고 기다린다(595) | 사람이 다른 터미널에서 칠 때까지 A 가 얼어 있다. 오너 파일이 241 뒤집음을 요구 1(M8)에 이미 적었다 |
| 「A fixed `server = "http://…"` or `--server` is never looked up」 · 결정 285 「조용한 재발견 없음」 | `docs/configuration.md:1518`, `docs/m5tc-workplan.md:1325` | **뒤집음(짝지은 Python 워커 · 클라이언트, 루프백이 아닌 고정 주소만)**: 고정 주소가 다섯 번 연달아 안 닿으면 같은 신원을 증명하는 서버로 옮긴다(596, ⛔ Q3) | `rcm setup --pair` · `--knock` 이 쓰는 것은 고정 URL 이다(`setup.py:910-917`). 그대로 두면 교체 뒤 거의 모든 서브가 옛 주소에 남는다 |
| 결정 289 「DB 와 키를 함께 두 살아 있는 코디네이터에 복원하는 것은 지원하지 않」음(문서로만) | `docs/operating.md:1631-1634` | **좁힘 + 강제**: 교체만 키를 옮긴다. 같은 신원을 증명하는 다른 서버가 이미 망에 있으면 광고하는 `rcm serve` 가 시작을 거절한다(598, ⛔ Q4) | 죽은 줄 알았던 옛 메인이 돌아오면 같은 잡이 두 번 돈다(되돌릴 수 없음) |
| **(2판 새 행)** M5t-c 신원 모델: 기기의 K 는 `pair.key` 에서 한 방향으로 만든다(`HMAC-SHA256(pair.key, …)`) — K 로 `pair.key` 를 알 수 없다 | `src/remote_ci_monitor/core/pairing.py:102-104`, `docs/m5tc-workplan.md:510-529` | **바꿈(교체 명령에서만)**: 짝지은 기기 하나의 K + A 의 admin 토큰이 있으면 `plan` · `bundle` 의 `key_box` 로 `pair.key` 를 받는다(590, ⛔ Q6) | 교체는 키를 B 로 옮겨야 한다. admin 토큰은 평문 HTTP 로 다닌다(결정 5). 그래서 「짝지은 기기 하나가 털림 + admin 토큰 엿보기」가 서버 신원 탈취로 커진다. 1판은 이 바뀜을 적지 않았다(r1-a #11) |

### 1.4 이 계획이 하지 않는 것

- 설치 프로그램, 서비스 등록 일반, 한 줄 설치는 M8 이 한다. M9 는 판정 함수와 `rcm setup` 의 기본 답만 바꾼다.
- 설치하다가 찾은 메인을 고르는 일과 그 메인에 짝짓는 일의 자동화도 M8 이 한다(요구 5). M9 가 `worker` 를 제안한 뒤의 순서는 지금 그대로다.
- 웹 화면은 만들지 않는다. 교체 단추도 상태 카드도 없다. ⛔ Q2 의 답이 (b) 면 바뀐다. 교체 중에는 기존의 `paused` 표시가 보인다(§4.3).
- 서브 쪽 끊기와 SSH 는 M10, 부하 분배는 M7, 캐시 공유는 M11, 컴퓨터별 화면은 M12 의 일이다.
- 자동 선출(합의 프로토콜)은 하지 않는다. 두 대가 동시에 처음 설치하는 경쟁은 사람의 확인과 쓰기 직전 다시 찾기로 푼다(결정 584).
- 죽은 메인을 대신하는 승격 명령(`--from-backup`)은 만들지 않는다. ⛔ Q4 의 기본값이다.
- 옛 메인을 자동으로 서브로 바꾸지 않는다. 토큰을 자동으로 발급하지 않는다는 결정 280 을 지킨다.
- 보관함(`shelf_dir`) 안의 파일, 워크스페이스, 미러, 워커 바이너리, 릴리스 비밀 폴더, `[[repos]]` 토큰 파일은 옮기지 않는다(결정 593, ⛔ Q5). 대기 잡의 입력(트리 · manifest · 그 블롭)과 받을 수 있는 산출물 묶음은 2판에서 옮기는 것으로 바꿨고 이 목록에서 뺐다.
- Rust 워커는 따라가지 않는다. Rust 워커는 `pair_secret` 과 `auto` 를 거절한다(`docs/configuration.md:1557-1560`).
- TLS 는 하지 않는다(결정 5).

### 1.5 시나리오 작성자의 질문과 답하는 곳

시나리오 작성자가 낸 질문 열다섯에 어디서 답하는지 적는다. 기본값과 이유를 함께 둔다. 이 표의 Q1~Q15 는 작성자가 매긴 번호다. 「⛔ Q1」처럼 ⛔ 가 붙은 번호는 오너에게 물을 질문이다(§11.1).

| 작성자 Q | 답하는 곳 | 기본값 | 이유 |
|---|---|---|---|
| Q1 보이지 않는 메인이 있을 때 둘째 메인이 되어도 되나 | ⛔ Q1 · 결정 581 · 582 | 막힘 · WSL 이면 제안 없음. 0대면 제안하되 「보이지 않는 메인」의 경우(꺼짐 · `advertise = false` · Tailscale 만 · 다른 서브넷 · VPN)를 같은 화면에 적고 사람이 받는다 | 막힘을 0대로 읽으면 fail-open. 보이지 않는 메인은 기계가 알 수 없다 |
| Q2 동시에 처음 설치 | 결정 584 | 쓰기 직전에 다시 찾고, 그때 메인이 보이면 쓰지 않고 종료 1. 자동 강등 없음 | 사람의 확인이 몇 초~몇 분 걸리는 구간이 실제 경쟁 창이다. 합의 프로토콜은 범위 밖 |
| Q3 교체를 누가 시작 · 승인 | ⛔ Q2 · 결정 586 | B 에서 `rcm become-coordinator` + A 의 admin 토큰 | 결정 404(기기가 당긴다)를 지킨다. 웹 단추는 서버가 기기에 알려야 해서 워커 프로토콜이 바뀐다 |
| Q4 평문 LAN 에서 `pair.key` 운반 | 결정 590(⛔ Q6) | B 의 `pair_secret`(K, 32바이트)으로 만든 HMAC-SHA256 키 흐름 + 꼬리표. 평문 전송 없음. 사람이 파일을 옮기지 않는다 | 표준 라이브러리에 대칭 암호가 없다. K 는 짝짓기 때 이미 A 와 B 만 아는 비밀이고 엔트로피가 256비트라 오프라인 추측이 안 된다 |
| Q5 메인 0대 구간 · 도는 잡 | 결정 589 · 591(추천) | 도는 잡이 끝나기를 기다린다(상한 없음, Ctrl-C 로 취소). `lost` 로 닫지 않는다. 0대 구간은 A 의 은퇴 기록과 B 의 live 사이 HTTP 두 번뿐 | 잡을 닫으면 게이트 결과가 사라진다. 기다림이 길면 사람이 취소하고 A 가 그대로 메인이다 |
| Q6 돌아온 옛 메인 | 결정 592 · 598(⛔ Q4) | 교체로 은퇴한 A 는 다시 시작해도 포트를 잡기 전에 끝난다. 교체 없이 죽었다 돌아온 A 는 같은 신원 시작 검사로 막는다 | 은퇴 표식은 A 자신의 `data_dir` 에 있다. 죽은 A 에는 표식이 없으니 망에서 확인한다 |
| Q7 명시 URL 서브 · 클라이언트 · Rust | ⛔ Q3 · 결정 596 | 짝지은 Python 워커 · 클라이언트는 따라감(루프백 주소 제외). Rust · 짝짓지 않은 기기는 안내만 | hello 증명이 있어야 안전하게 옮긴다. Rust 는 `pair_secret` 을 못 쓴다 |
| Q8 보관함 · 로그 · 캐시 | ⛔ Q5 · 결정 593 | DB · 잡 로그 · 대기 잡의 입력과 그 블롭 · 받을 수 있는 산출물은 옮긴다. 보관함 파일 · 워크스페이스 · 미러는 A 에 두고(지우지 않음), B 의 보관함은 새로 시작하며 옛 보관 행은 `failed(missing)` | 대기 잡은 입력 없이 못 돈다(r1 HIGH). 보관함은 최대 50 GiB 라 A 가 그동안 얼어 있다 |
| Q9 릴리스 비밀 · 저장소 자격 | ⛔ Q5 · 결정 593 | 옮기지 않는다. B 에서 사람이 다시 넣는다. 그동안 릴리스 쓰기는 지금의 409 `setup_incomplete` | 결정 281 은 비밀을 DB 밖에 둔다. API 는 비밀 값을 돌려주지 않는다 |
| Q10 macOS 전용 도구 · Linux 새 메인 | 결정 594(추천) | 시작 전 확인 화면에 B 에서 없는 절대 경로를 적는다. 막지 않는다 | 되돌릴 수 있다(교체를 다시 하면 된다). `rcm doctor` 가 이미 빠진 도구를 보인다 |
| Q11 옛 메인 로컬 레인을 서브로 붙일 때 토큰 자동 발급 | 결정 592(추천) | 자동 발급하지 않는다. 끝 화면이 `rcm setup --role worker --knock` 을 안내한다 | 결정 280 유지. 옛 메인의 서비스 교체도 사람 손이 필요하다 |
| Q12 서브 빌드가 낮음 · 따라가기 꺼짐 | 결정 594(추천) | 버전 문자열이 A 와 다르면 A 를 얼리기 전에 종료 1 과 올리는 법 | DB 판이 같아야 B 가 열 수 있다. 판이 다른 사본은 한 방향 마이그레이션이다 |
| Q13 Windows 가 첫 컴퓨터 | 결정 585(추천) | 메인을 제안하지 않는다. 0대여도 기본 답은 `worker` 이고 Windows 안내를 한 줄 적는다 | 결정 448. 서버 역할을 고르면 M5y PR7 의 거절이 그대로 난다 |
| Q14 백업 없이 죽은 메인 · 잡 번호 1부터 | ⛔ Q4 · 결정 580 | 새 명령 없음. 있는 문서가 다시 짝짓기와 번호 재사용을 말한다: `docs/operating.md` «Resetting the server's identity»(`:1636`)의 「A fresh `data_dir`」 문단(`:1658-1660`)과 `:725-731`. PR4 가 새 절 «When the coordinator is gone» 에서 이 둘을 가리킨다 | 범위 밖. 문서에 이미 있다. 1판이 적은 «A fresh data_dir» 는 제목이 아니라 문단이다(r1-a #7) |
| Q15 새 메인이 일시정지로 시작? 되돌림 | 결정 591(추천) | A 의 교체 전 일시정지 상태를 B 가 이어받는다(교체 때문에 건 정지는 풀고, 사람이 걸어 둔 정지는 둔다). 되돌림은 같은 명령을 A 에서 다시 치는 것 | 사람이 건 정지만 사람이 푼다. 따로 되돌림 명령을 만들지 않는다 |

## 2. 범위

| 누가 | 무엇 |
|---|---|
| rcm (이 레포) | PR1~PR4 (§5). 문서: `docs/operating.md`(「Set a machine up: `rcm setup`」 절 · 새 절 «Moving the coordinator to another machine» · 새 절 «When the coordinator is gone» · 「Pairing and the server's identity」), `docs/configuration.md`(「Finding the server」 문단, `:1504`), `docs/commands.md` 와 그 한국어 거울 `docs/commands.ko.md`(명령 · 종료 코드), `CHANGELOG.md` |
| 다른 프로젝트 | 없음. 공개 레포라 운영의 실제 기기 · 프로젝트 · 프리셋 이름을 쓰지 않는다(`build-01` · `linux-01` · 「다른 프로젝트」) |
| 오너 | ⛔ Q1~Q6 과 PR 마다의 레인. 운영에서 교체를 실제로 할지 · 언제 할지. 교체 뒤 B 에 릴리스 비밀 폴더 · 저장소 자격 · (Rust 워커를 서버가 내줄 때) 워커 바이너리 폴더를 다시 넣기. Rust 워커 기기의 `server` 주소를 바꾸기 |
| 메인 세션 | 운영 DB · `jobs/` · `artifacts/` 크기를 읽기 전용으로 재 주기(questions 의 EXTERNAL). M8 과의 경계 조정(M8 명세가 아직 `origin/dev` 에 없다, §5 「다른 묶음과 겹치는 파일」) |

## 3. 실측과 코드 제약

이 명세를 쓰면서 잰 값은 없다. 아래 표는 기준 커밋 `276b2355` 의 코드와 문서에서 확인한 사실이다. 운영의 숫자는 입력에 없었다. 그래서 그 칸은 `—` 로 두었다(F39 · F40). 운영 DB 와 잡 로그의 크기는 메인 세션이 읽기 전용으로 잰다(§2).

조사 때(dev `f147530a`) 확인한 지금 상태는 이렇다. `rcm setup` 에서 사람이 `client` · `worker` · `coordinator` · `coordinator-worker` 가운데 하나를 고른다. setup 은 망에 다른 코디네이터가 있는지 보지 않는다. 메인을 바꾸는 명령은 없다. `pair.key` 와 DB 를 백업하고 복원하는 문서는 있다. 같은 `pair.key` 로 주소만 바뀌면 워커가 따라간다. `rcm setup --knock` 과 웹의 근처 기기 검색은 v0.15.0 에 있지만 기본 setup 순서에는 자동 검색이 없다.

이 명세가 쓰는 말을 먼저 풀어 둔다.

- 「찾기」는 mDNS 로 같은 망에서 광고하는 서버를 찾는 일이다. 「막힘」은 찾기가 소켓이나 송신의 실패로 끝난 경우다.
- 「짝지은 기기」는 `pair_secret` 을 가진 워커나 클라이언트다. 짝짓지 않은 기기는 토큰만 있다.
- hello 는 짝지은 기기가 서버에 보내는 요청(`POST /pair/hello`)이다. 그 답으로 서버가 같은 신원인지 증명받는다.
- claim 은 레인이나 워커가 대기 잡을 집어 가는 일이다. 일시정지는 `server_state` 의 `paused` 행이다. 이 행이 있으면 로컬 레인과 원격 워커가 새 잡을 집지 않는다(F22).
- 서버에 「닿지 않는다」는 연결 실패(상태 0)를 뜻한다. 서버가 409 나 503 으로 답한 것은 닿은 것이다.
- 표에서 A 가 「얼어 있다」, A 를 「얼린다」고 적은 것은 교체 때문에 A 가 새 잡을 받지 않는 상태를 말한다.
- PR 의 레인은 PR 마다 고르는 `full` · `short` 이다. 워커의 `lanes` 와는 다른 말이다.

| # | 사실 (`file:line`) | 설계에 미치는 것 |
|---|---|---|
| F1 | `DB_VERSION = 27` (`src/remote_ci_monitor/store.py:88`) | DB 판을 올리지 않는다. 교체 상태는 이미 있는 `server_state(key, value)` 표(`PLAN.md:307`)의 새 키 `handover` 에 둔다 |
| F2 | 역할 넷 `client` · `worker` · `coordinator` · `coordinator-worker` (`src/remote_ci_monitor/core/doctor.py:28-32`), 서버 역할 둘 `SERVER_ROLES` (`src/remote_ci_monitor/core/setup.py:34`) | 제안은 이 넷 가운데 하나다. 새 역할을 만들지 않는다 |
| F3 | 역할 질문 `_ask_role` 에 기본 답이 없다 (`src/remote_ci_monitor/setup.py:793-805`). `_Ask.line(question, default)` 는 기본 답을 받는다 (`setup.py:754-761`) | 기본 답을 넘기는 것만으로 「제안 + Enter 로 수락」이 된다 |
| F4 | 물을 사람이 없으면 `--role` 이 필수, 사용법 오류(종료 2) (`setup.py:1038-1040`) | 비대화형은 바꾸지 않는다. 작성자 HO19 의 「비대화 종료 코드 미정」은 여기서 풀린다(RESOLVED) |
| F5 | `World.discover` 는 `--knock` 만 쓰고 기본값은 진짜 `mdns.discover` 다 (`setup.py:612-613`, `620-623`) | 시험이 바꿔 끼울 자리는 이미 있다. 새 `World.search` 를 같은 꼴로 더한다. **기본값이 진짜 찾기라 대역을 안 넘긴 시험은 진짜 LAN 에 묻는다**(F41) |
| F6 | `mdns.discover()` 는 소켓을 못 열면 `[]`, 첫 송신이 실패하면 조용히 멈추고 `[]` (`src/remote_ci_monitor/mdns.py:536-548`, `557-559`). 기본 소켓은 `_querier_socket()` 이다 (`mdns.py:546`) | **막힘과 0대를 구분할 수 없다.** 판정에 `discover()` 를 쓰면 fail-open. `discover()` 는 그대로 두고(LF28, `docs/m5w-workplan.md:95`) 오류를 돌려주는 `search_servers` 를 더한다 |
| F7 | `search_knocks` 는 오류를 errno 이름으로 돌려준다: 소켓 실패 · 첫 송신 실패 · 수신 실패 · 루프백만 나가고 같은 망 송신은 못 나감 (`mdns.py:422-433`, `435-533`) | `search_servers` 는 이 규칙을 그대로 따른다(같은 `_send_query(..., legs)` 를 쓴다, `mdns.py:590-636`) |
| F8 | macOS 는 Local Network 권한이 없는 프로세스의 LAN 송신을 `EHOSTUNREACH` 로 막는다 · 안내 문구 `LOCAL_NETWORK_HINT` (`mdns.py:60-66`) | 막힘 안내에 그 문구를 그대로 쓴다 |
| F9 | `Found` 는 `name` · `host` · `port` · `ips` · `version` · `lanes` 뿐, 신원이 없다 (`src/remote_ci_monitor/core/mdns.py:66-74`) | 「같은 메인인가」는 mDNS 로 알 수 없고 hello 증명으로만 안다 |
| F10 | bind 선택지: Tailscale 주소가 있으면 그것만 권한다 (`core/setup.py:271-279`). Tailscale bind 면 `advertise = False` (`setup.py:1794-1797`) | 첫 설치 제안 경로에서 Tailscale 을 권하면 다음 설치가 이 메인을 못 찾는다(583) |
| F11 | 고른 `data_dir` 에 `rcm.sqlite3` 가 있으면 거절(종료 1), `--reuse-data-dir` 로만 (`setup.py:1823-1828`) | 교체가 쓰는 B 의 `data_dir` 도 비어 있어야 한다(같은 규칙). 단 이어 하기(`handover-in.json` 있음)는 예외다(§4.5) |
| F12 | setup 은 `auto` 를 쓰지 않고 URL 을 쓴다 (`setup.py:910-917`) | 짝지은 기기 대부분은 고정 URL 이다 → 교체 뒤 따라가기가 없으면 옛 주소에 남는다(596) |
| F13 | 짝지은 `auto` 워커만 다시 찾기를 받는다: `discover=_paired_candidates if paired and discovered else None` (`src/remote_ci_monitor/cli.py:5259`). `_paired_candidates` 는 `mdns.discover` 를 쓴다 (`cli.py:5050-5052`) | 고정 URL 짝지은 워커에 `discover` 를 넘기는 한 줄이 596 의 중심이다 |
| F14 | 연결 실패(상태 0)가 연속 `REDISCOVER_AFTER_FAILURES = 5` 번이면 다시 찾고, hello `ok` 가 정확히 하나일 때만 옮기며 `server moved: A → B` 를 남긴다 (`src/remote_ci_monitor/remote_worker.py:97`, `3069-3092`, `2015-2031`) | 옮기는 규칙(310)을 그대로 쓴다. 답한 hello(409 · 503 · 421 …)는 세지 않는다 → 은퇴한 A 는 **듣지 않아야** 워커가 옮긴다(592) |
| F15 | 다시 찾기가 실패하면 상태 파일이 `server_identity=unknown` · `reason=discovery_ambiguous|discovery_none` 이 된다 (`remote_worker.py:2033-2036`) | 고정 URL 워커는 이 덮어쓰기를 하지 않는다(오늘 보이는 상태를 바꾸지 않는다, HO34) |
| F16 | 클라이언트: 짝지은 `auto` 는 명령마다 찾고 증명이 하나면 그 서버, 둘 이상이면 `several servers prove this machine's identity …` (`cli.py:529-541`, `544-582`) | 고정 URL 클라이언트에도 같은 `_pick_proving` 을 「연결 실패 뒤 한 번」으로 쓴다 |
| F17 | Rust 워커는 `server = "auto"` · `pair_secret` · `https://` 를 거절한다 (`docs/configuration.md:1557-1560`) | Rust 워커 기기는 따라가지 않는다. 교체 끝 화면이 주소를 바꾸라고 말한다 |
| F18 | `rcm wait` 은 상태 0 · 500 · 502 · 503 · 504 가 `CONNECTION_GRACE_SECONDS = 60.0` 넘게 이어지면 3 (`src/remote_ci_monitor/client.py:60`, `2034-2075`). 창은 첫 실패에서 열리고 폴링은 `POLL_SECONDS = 2.0` 이다(`client.py:59`) | **2판**: 창 안의 실패한 폴링마다 다시 찾는다(한 번이 아니다). A 의 503 `handed_over` 유예와 B 의 대기(광고 안 함) 뒤에 B 가 live 가 되는 순서 때문이다(r1-a #8). 옮긴 서버의 잡이 같은 잡인지 확인한다(597) |
| F19 | `pair.key`: `O_NOFOLLOW` · 보통 파일 · 0600 · 32바이트로 읽고, 없고 짝 토큰이 살아 있으면 거절, 만들 때는 임시 파일 → `fsync` → `os.link` (`src/remote_ci_monitor/pairing.py:91-131`, `148-208`) | B 에 키를 쓸 때 같은 순서(임시 파일 0600 → `fsync` → `os.link` → 폴더 `fsync`)를 쓰고, 쓴 뒤 `read_pair_key` 로 다시 읽어 확인한다 |
| F20 | hello 는 `dialed` 가 서버 자신의 주소 집합에 없으면 421 (`pairing.py:457-466`) | 옮긴 워커는 B 를 mDNS 로 찾은 주소로 부르므로 B 의 집합에 든다. A 의 `public_url` 은 B 에 옮기지 않는다(593) |
| F21 | `serve()` 순서: 포트 → DB → `pair.key` → App (`src/remote_ci_monitor/server.py:6948-6980`) | 은퇴 표식은 **포트를 잡기 전에** 파일로 본다(DB 를 열지 않는다, 592). 대기 판정과 같은 신원 시작 검사는 `pair.key` 를 읽은 뒤, App 이 광고를 켜기 전에 한다(598) |
| F22 | 일시정지는 `server_state` 의 `paused` 행이고 로컬 레인(`src/remote_ci_monitor/worker.py:380`)과 원격 claim(`src/remote_ci_monitor/remote_workers.py:1040-1041`)이 둘 다 본다. 라우트 `pause` · `resume` (`server.py:5401-5413`), 저장 `set_paused` (`store.py:5688-5692`) | 교체가 `paused` 행을 걸면 claim 이 양쪽에서 멈춘다. 새 claim 경로를 만들지 않는다 |
| F23 | 일시정지는 `POST /jobs` 를 막지 않는다(`pause` 는 행만 쓴다, `server.py:5401-5406`) | 교체는 따로 쓰기 관문이 필요하다(588) |
| F24 | 모든 HTTP 요청은 `_route` 한 곳을 지난다 (`server.py:6139`) · 워커 라우트 `_WORKER_RE` · `_WORKER_JOB_RE` (`server.py:297-298`) | 쓰기 관문은 `_route` 앞머리 한 곳의 허용 목록이다 |
| F25 | 일관된 DB 사본 `_copy_database`(`Connection.backup`, 원본 `mode=ro`, 마감) · 검증 `_verify_copy`(`integrity_check` · `user_version`) (`store.py:784-807`, `810-826`) | 꾸러미의 DB 는 이 둘로 만든다. 새 사본 코드를 쓰지 않는다 |
| F26 | `rcm run` 의 제출 거절: 400 · 401 · 403 · 413 · 0 과 `_REFUSED_CODES` 의 409 만 2, 그 밖의 409 · 503 은 3 (`cli.py:1255-1279`, `1319`) | 새 409 `handing_over` 를 `_REFUSED_CODES` 에 더해야 `rcm run` 이 2 다. 안 더하면 3 |
| F27 | 세션 펜싱은 워커 이름당 세션 하나다 (`docs/m5t-workplan.md:1044` 결정 255) | 서버 둘을 막는 장치로 쓸 수 없다 |
| F28 | 서버 서비스: launchd `KeepAlive = {SuccessfulExit: false}` (`core/setup.py:342`), systemd `Restart=on-failure` (`core/setup.py:409`) | 종료 0 이면 다시 띄우지 않는다. 은퇴한 서버의 시작 거절을 종료 0 으로 하면 서비스가 10초마다 되살리는 고리가 없다(592) |
| F29 | setup 은 서비스 등록 · 시작 명령을 찍기만 한다 (`core/setup.py:564-596`, 「⛔ Q9: setup 은 등록도 시작도 하지 않는다」 `core/setup.py:573`) | `become-coordinator` 는 같은 명령을 실행한다(595, 241 뒤집음) |
| F30 | `rcm token` 은 서버를 거치지 않고 DB 를 직접 연다 (`cli.py:5690-5698`) | 쓰기 관문을 지나지 않는다 → 교체 중 · 은퇴한 `data_dir` 에서는 `rcm token` 이 따로 거절해야 한다(HO60) |
| F31 | 같은 호스트의 `rcm worker` 옆 `coordinator-worker` 는 경고 대상이다 (`setup.py:1849-1869` `_worker_next_door`) | B 의 옛 워커 서비스를 내리지 않으면 B 호스트에 레인이 두 벌 돈다(HO28) |
| F32 | 따라가기 제외 명령 `NO_FOLLOW_COMMANDS` (`src/remote_ci_monitor/follow.py:83-85`) · health 의 `version` (`server.py:5657`) | `become-coordinator` 는 따라가지 않는 명령에 넣고, 버전을 health 로 비교한다(594) |
| F33 | Windows 는 `cli.py:14-24` 에서 전부 거절, M5y PR7 이 명령별 거절 목록으로 바꾼다 (`docs/m5y-workplan.md:567-592`) | `become-coordinator` 를 그 목록에 더한다(M5y 와 겹치는 줄, §5) |
| F34 | 응답기 `stop()` 은 goodbye 를 보낸다 (`mdns.py:332-345`) | 은퇴할 때 광고를 먼저 거둔다 |
| F35 | `pair_mac(key, label, *fields)` · `derive_pair_secret(key, pair_id)` · `parse_pair_secret` (`src/remote_ci_monitor/core/pairing.py:92-121`). K = `HMAC-SHA256(pair.key, enc("rcm-pair-secret-v1", pair_id))` (`:102-104`)이고 한 방향이다 | 키 상자 · 확인 증명 · 은퇴 증명을 같은 원시 함수로 만든다(새 라벨만). **K 에서 `pair.key` 로 가는 길은 지금 없다 → 상자가 그 길을 처음 만든다(§1.3 의 새 행, ⛔ Q6)** |
| F36 | 짝 토큰 행에 `pair_id` · `paired_host` (`PLAN.md:307`). `active_paired_tokens()` 는 **수(int)** 만 돌려준다 (`store.py:4416-4423`) | 대상 기기를 `pair_id` 로 찾는다. 짝 토큰이 0개인 서버는 같은 신원 검사를 할 `pair_id` 가 없어 건너뛴다. **2판**: 살아 있는 `pair_id` 목록을 주는 새 함수 `Store.paired_token_ids()` 가 필요하다(§4.3 · §4.7, r1-b #10) |
| F37 | 운영 설정을 알아보고 거절하는 `production_refusal` (`core/setup.py:1036`) · `scan_services` (`setup.py:543`) | `become-coordinator` 도 쓸 자리가 운영이면 거절한다 |
| F38 | 이 Mac 은 운영 빌드 머신이고 운영 서버가 8787 에서 광고한다(AGENTS.md 「The build machine's own install」, 오너 메모리) | 찾기 · 광고 · 서비스를 건드리는 시험은 진짜 LAN 과 진짜 launchctl 을 쓰지 않는다(F41 · F42) |
| F39 | 운영 DB · `jobs/` · `artifacts/` 크기: `—`(재지 않았다. 메인 세션이 `test-server.md` 의 읽기 전용 길로 잴 것) | A 가 얼어 있는 시간(꾸러미 전송)을 가늠하는 데 필요. 설계를 바꾸지는 않는다 |
| F40 | 워커가 옮기기까지 걸리는 시간: `—`(실패 5번 × 재시도 간격 2~60초, `remote_worker.py:88` · `:191-192`. 잰 적 없음) | 시나리오는 시간이 아니라 「다섯 번째 실패 뒤, 네 번째에는 아님」으로 적는다(HO25) |
| F41 | 기존 setup 시험은 `setup.World(**fields)` 를 `search` 없이 만들고 `interactive` 를 켠다 (`tests/test_setup.py:75-93`; `setup.World` 생성 4곳) | `World.search` 기본값이 진짜 찾기면 PR1 뒤 이 시험들이 진짜 LAN 에 묻는다 → conftest 가 기본 질의 소켓을 막는다(§4.1 「시험이 LAN 에 묻지 않게」, r1-b #7) |
| F42 | `serve()` 에 찾기를 바꿔 끼울 자리가 없다 (`server.py:6948-6980`). 기동 단계 수 `STARTUP_STEPS = 12` (`server.py:371`, `:6956`). 광고 여부 `advertise_enabled` — 명시값, 없으면 bind 가 루프백이 아닐 때만 (`src/remote_ci_monitor/config.py:395-399`) | 같은 신원 검사는 `advertise_enabled` 일 때만 · `serve(…, search=…)` 주입 · `STARTUP_STEPS = 13`(§4.7, r1-a #9). 시험 서버는 루프백이라 검사가 돌지 않는다 |
| F43 | 원격 워커의 트리: `jobs/<id>/tree.tar.gz` → 없으면 `manifest.json` + `<data_dir>/blobs` 로 조립 → 둘 다 없으면 404 `snapshot file is missing` (`remote_workers.py:1153-1168`). 로컬 레인도 같다 → `MaterializeError("snapshot_missing")` (`worker.py:642-650`). git_ref 잡은 이 파일이 없다(`MODE_GIT_REF`, `core/model.py:89`) | **대기 중인 `tree` 잡은 이 파일 없이는 돌 수 없다** → 옮긴다(593, r1 HIGH a#1 · b#1) |
| F44 | 업로드는 `jobs/<id>/tree.tar.gz` 에 쓴다 (`server.py:5118-5123`), 캐시 업로드는 `jobs/<id>/manifest.json` (`server.py:4771-4773`). 블롭 GC 가 지키는 집합은 「활성 잡 + 예약 잡의 manifest 가 가리키는 블롭」 (`janitor.py:779-797`, `list_active` · `list_scheduled` `store.py:1567` · `:1573`) | 옮길 입력 = 같은 집합(`list_active()` ∪ `list_scheduled()` 의 `tree.tar.gz` · `manifest.json` · 그 manifest 의 블롭) |
| F45 | 산출물 묶음은 `<data_dir>/artifacts/<id>/bundle.tar` (`server.py:3297-3298`). 행이 `ready` 인데 파일이 없으면 503 `artifacts are unavailable` (`server.py:3419-3429`). 시작할 때 `reconcile_bundles_on_start` 가 `collecting` · `uploading` 행을 `failed(interrupted)` 로, 파일 없는 `ready` 를 `unavailable` 로 바꾼다 (`store.py:2231-2287`). 기본 TTL 24시간 · 서버 전체 상한 10 GiB (`config.py:139`, `:142`) | **2판**: `ready` 이고 만료 전인 묶음을 옮긴다. 봉인은 `collecting` · `uploading` 묶음이 0 일 때만(r1-b HIGH #2) |
| F46 | 보관함: 시작할 때 표식 `.rcm-shelf` 가 없는데 보관 행(`SHELVED_STATES`)이 있으면 `shelf_available = False` 와 로그 「is the disk mounted? New items are refused until it is back」, 표식이 있고 폴더가 없으면 그 행을 `failed(missing)` 으로 (`janitor.py:252-321`, `core/shelf.py:28`, `:52`). `shelf_dir` 를 비우면 `<data_dir>/shelf` (`config.py:337-341`) | **2판**: 옮기지 않는 보관함이 B 에서 영영 「unavailable」로 남지 않게, B 의 `place` 가 표식을 만든다 → 옛 보관 행은 `failed(missing)`, 새 보관은 된다(r1-b #3) |
| F47 | 내부 잡 생성: 점검 스위퍼 `sweep_checks` (`src/remote_ci_monitor/capabilities.py:1325`, 주기 `check_sweep_seconds` 30초 `config.py:156`)가 `_submit_check` → `submit_internal_check` → `store.create_job` 으로 잡을 만든다 (`capabilities.py:1449-1462`, `server.py:4598-4610`). 다시 시도 행은 `_next_attempt_tx` (`store.py:4013-4050`) | HTTP 관문을 지나지 않는다 → 봉인 사본 뒤에 생긴 잡이 사라진다. **스토어에서 막는다**(§4.3 「스토어 관문」, r1-a #6) |
| F48 | `docs/operating.md` 에 «When the coordinator is gone» 절이 없다. 가까운 것은 «Pairing and the server's identity»(`:1605`) · «Resetting the server's identity»(`:1636`) · «Before you restore the database or revoke a token»(`:1662`) | PR4 가 새 절을 쓴다(r1-a #7) |
| F49 | `_in_wsl()` (`setup.py:632-635` → `cli.py:461-466`, `/proc/version` 의 `microsoft`) | WSL 에서는 0대여도 제안하지 않는다(WSL2 NAT 는 LAN 멀티캐스트를 못 본다, r1-b #8) |
| F50 | 한국어 거울 문서는 `docs/commands.ko.md` · `docs/usage.ko.md` 둘뿐 | PR2~PR4 가 `commands.md` 를 고치면 `commands.ko.md` 도(r1-b #9) |

이력 검색(edge-scope)의 결과는 이렇다. `git log origin/dev --grep` 과 `CHANGELOG.md`, `docs/acceptance/reports/` 에서 `handover` · `takeover` · `copied data_dir` · `server moved` · `pair window` · `instance name` · `disk full` 을 찾았고 모두 0건이었다. `ENOSPC` 는 커밋 4건에 나오는데 다른 기능의 것이다. `clock` 은 커밋 11건, CHANGELOG 10건, 보고서 3건에 나온다.

## 4. 설계

소절 제목의 괄호에 그 소절이 따르는 결정 번호와 그 일을 맡는 PR 을 적었다. 결정마다 오너의 답이 필요한지(⛔) 추천인지는 §11 에 있다. 화면과 로그에 찍는 글은 영어다.

### 4.1 첫 설치 판정(결정 581 · 582 · 583 · 584 · 585, PR1)

찾기에는 새 함수를 쓴다.

```python
mdns.search_servers(timeout=1.5, *, sock_factory=None, clock=time.monotonic, mdns_port=MDNS_PORT) -> ServerSearch
ServerSearch(found: tuple[Found, ...], error: str | None)
```

질의를 보내고 답을 모으는 방법은 `discover()` 와 같다. 오류 규칙은 `search_knocks` 와 같다(F7). `discover()` 는 바꾸지 않는다.

판정은 `core/setup.py` 의 순수 함수가 한다.

```python
first_role_proposal(found: int, error: str | None, platform: str, in_wsl: bool) -> RoleProposal
RoleProposal(role: str | None, kind: str)
```

`kind` 는 다섯이다. `wsl_unknown` 은 2판에서 더했다.

- `blocked`: `error` 가 있다. `role` 은 `None` 이고 기본 답이 없다.
- `wsl_unknown`: 오류 없이 0대이고 `in_wsl` 이 참이다. `role` 은 `None` 이다. WSL2 의 NAT 는 LAN 의 mDNS 를 보지 못한다(F49).
- `none_seen`: 오류 없이 0대다. `role` 은 `coordinator-worker` 다. Windows 면(`platform` 이 `win32`) `worker` 다.
- `one`: 1대다. `role` 은 `worker` 다.
- `several`: 2대 이상이다. `role` 은 `worker` 다.

이 판정은 대화형 `rcm setup` 에서만 쓴다. `--role` 이 없고 물을 사람이 있는(`asking`) 실행이다. setup 은 역할 질문 전에 `world.search()` 를 한 번 부르고 결과를 찍은 뒤 `_ask_role(ask, default=proposal.role)` 로 묻는다. 찍는 글의 문구는 구현이 정하되 아래의 뜻을 담는다.

| 경우 | 찍는 글 |
|---|---|
| `none_seen` | 첫 줄 `no rcm coordinator answered on this network — this machine can be the coordinator`. 둘째 줄 `a coordinator that is switched off, has advertise = false, listens only on Tailscale, is on another subnet or behind a VPN does not answer; if this network already has one, choose worker` |
| `wsl_unknown` | `inside WSL the search may not reach this network (WSL 2 in NAT mode does not pass mDNS) — choose a role yourself` |
| `one` · `several` | `found N rcm coordinator(s): <name> <address> …`. 이름과 주소를 적고 결정 34 의 TXT 에 있는 것만 쓴다 |
| `blocked` | `cannot search this network: <errno>`. macOS 면 `LOCAL_NETWORK_HINT` 를 붙인다. 이어서 `choose a role yourself, or pass --server <URL> later` |
| Windows 의 `none_seen` | `this machine cannot be the coordinator on Windows (run it on macOS or Linux, or inside WSL)` |

`--role` 을 줬거나 묻지 않는 실행은 찾지 않는다. 질의를 하나도 보내지 않는다(HO32). 인자 없이 `rcm` 만 친 첫 실행(`setup.first_run`)도 대화형이므로 같은 길을 따른다.

**제안 경로의 bind(결정 583).** 사람이 기본 답을 받아 `coordinator-worker` 가 된 경우에만 bind 질문이 달라진다. LAN 주소를 앞에 두고 기본 답으로 삼는다. Tailscale 주소는 목록에 남기되 「다른 컴퓨터가 자동으로 찾지 못한다」는 말을 붙인다. 광고 질문의 기본 답은 `y` 다. 선택지는 `core.bind_choices(addresses, prefer_lan=True)` 로 만든다. LAN 주소가 없으면 지금 규칙 그대로다. LAN 이 없고 Tailscale 이 있으면 Tailscale 이 기본이다. `0.0.0.0` 이 저절로 기본이 되지 않는 것도 지금과 같다.

**쓰기 직전 다시 찾기(결정 584).** 역할이 `none_seen` 제안에서 왔으면 파일을 쓰기 직전에 `world.search()` 를 한 번 더 부른다. 그때 메인이 1대 이상 보이면 아무것도 쓰지 않고 아래 글과 함께 종료 1 로 끝난다.

```
a coordinator appeared on this network while you answered: <name> <address> — run rcm setup again
```

두 번째 찾기가 막히면 막혔다고 적고 그대로 쓴다. 첫 찾기는 성공했기 때문이다.

자동 선출은 없다. 두 컴퓨터가 같은 순간에 제안을 받으면 메인이 둘 생길 수 있다. 이 위험은 §9 에 적었다.

버린 안은 셋이다.

- (a) 0대면 묻지 않고 메인이 되는 안: 막힘과 보이지 않는 메인을 기계가 구분하지 못해 메인이 둘 생긴다.
- (b) `discover()` 에 오류를 싣는 안: M5w 의 LF28 이 그 동작을 고정했다(F6).
- (c) `--role auto` 로 비대화형 실행도 판정하는 안: M8 의 설치 프로그램이 할 일이다. `--yes` 의 필수 인자(`--bind` 등)가 역할마다 달라서 플래그 하나로 정할 수도 없다.

**시험이 LAN 에 묻지 않게(2판, F41).** PR1 은 `tests/conftest.py` 에 autouse 고정물 `_no_lan_query` 를 더한다. 이 고정물은 `remote_ci_monitor.mdns._querier_socket` 을 `OSError(errno.ENETUNREACH)` 를 내는 것으로 바꾼다. `_querier_socket()` 은 `discover()` 와 `search_servers` 의 기본 소켓이다(F6). 그러면 대역을 넘기지 않은 `World.search` 는 `search_servers` 를 거쳐 `blocked` 가 되고 `discover()` 는 `[]` 를 돌려준다. 진짜 패킷은 하나도 나가지 않는다. 진짜 질의 소켓이 필요한 시험은 마커 `allow_lan_query` 로 빠진다. 지금 그런 시험은 없다. 기존 mDNS 시험은 `sock_factory` 를 넘긴다(`tests/test_mdns_loopback.py:166-169` · `tests/test_mdns_servers_on_one_host.py:168`). `tests/test_setup.py` 의 `Fake` 는 `search` 대역을 기본으로 받는다.

### 4.2 짝지은 고정 주소 기기의 따라가기(결정 596 · 597, PR2)

**워커.** `cli.py:5259` 의 조건을 `discover=_paired_candidates if paired and (discovered or not loopback(server)) else None` 으로 바꾼다. 그러면 짝지은 워커는 고정 URL 이어도 후보를 받는다. 다만 고정 URL 의 호스트가 루프백(`127.0.0.0/8` · `::1` · `localhost`)이면 따라가지 않는다. 루프백 주소의 서버는 이 기계의 서버이고 다른 기계로 옮겨 갈 수 없기 때문이다. 시험 서버는 모두 루프백이라서 서브프로세스로 띄운 e2e 워커도 진짜 LAN 에 묻지 않는다(2판, r1-a #9). `_connection_failed` 의 짝지은 워커 쪽 분기(`remote_worker.py:3070-3092`)는 그대로 쓴다. 상태 0 이 연속 5번이면 후보에 hello 를 보낸다. `ok` 가 정확히 하나면 그 서버로 옮기고(`server move`) 로그를 남긴다. 설정 파일은 고치지 않는다.

고정 URL 워커에서 다시 찾기가 실패하면 상태 파일을 덮어쓰지 않는다. 증명하는 서버가 0개이거나 둘 이상이면 실패다. 상태 파일에는 오늘 보이는 `hello_no_answer` 같은 값이 그대로 남는다(F15). 둘 이상일 때는 로그 한 줄(`A2_SEVERAL`)을 남긴다.

옮긴 고정 URL 워커는 옮긴 주소를 저장하지 않는다. 그래서 다시 시작하면 설정에 적힌 옛 주소에서 다시 시작한다. `rcm worker --check` 는 옛 주소가 닿지 않고 증명하는 서버가 하나면 아래 글을 warn 행으로 보인다.

```
server moved: set server = "<B>" in worker.toml
```

**클라이언트.** 루프백이 아닌 고정 URL 을 쓰는 짝지은 클라이언트가 요청을 보내기 전에 서버에 닿지 못하면 `_pick_proving` 을 한 번 한다. hello 나 health 가 상태 0 이면 닿지 못한 것이다. 증명하는 서버가 하나면 이번 명령을 그 서버로 하고 stderr 에 아래 한 줄을 적는다. 증명하는 서버가 없거나 둘 이상이면 지금 그대로다. 보내기 전 실패이고 종료 2 다.

```
server moved: <A> → <B> — set server = "<B>" in client.toml
```

**`rcm wait`.** 짝지은 클라이언트는 60초 창 안에 있는 동안 실패한 폴링마다 `_pick_proving` 을 한 번 한다(F18). 실패한 폴링은 상태 0 이거나 503 가운데 본문의 `code` 가 `handed_over` 인 것이다. 증명하는 서버가 하나면 그 서버에서 같은 잡 번호를 읽는다. 마지막으로 본 잡과 `preset` · `created_at` 이 같을 때만 그 서버에서 기다리기를 이어 간다. 다르면 아래 글과 함께 종료 3 으로 끝난다. 마지막으로 본 잡이 없으면 옮기지 않는다. 처음부터 닿지 못한 경우가 그렇다. 창은 지금처럼 60초에서 닫힌다.

```
job <N> on <B> is not the job this command was waiting for
```

폴링마다 찾는 것은 2판에서 바꿨다(r1-a #8). 교체 때의 순서가 이렇기 때문이다. A 는 유예 동안 503 `handed_over` 로 답한다. 유예는 30초 이하다. 그 뒤 A 가 닫히고 B 가 live 가 되어 광고를 시작한다. 그러면 다음 폴링의 찾기가 B 를 본다.

바뀌지 않는 것은 아래와 같다.

- 짝짓지 않은 워커와 클라이언트. 토큰만 있고 `pair_secret` 이 없다.
- Rust 워커
- `server = "auto"` 의 지금 동작
- 결정 309(3xx 를 따르지 않는다)와 결정 310(정확히 하나)

버린 안은 셋이다.

- (a) 교체 중에 A 가 워커에게 새 주소를 알리는 안. heartbeat 응답에 MAC 을 단 이동 알림을 싣는 방법이다. 워커 프로토콜이 바뀌고 Rust 워커와 클라이언트에는 전해지지 않는다.
- (b) 설정 키(`follow_moves`)로 켜는 안: 기존 기기마다 손을 대야 해서 주소를 바꾸는 것과 같은 일이 된다. ⛔ Q3 의 (c) 로 남긴다.
- (c) `rcm wait` 가 창의 시작에서 한 번만 찾는 안: A 의 유예 동안 B 는 대기라서 광고하지 않는다. 그래서 그 한 번은 늘 아무것도 찾지 못한다. 1판의 안이었고 2판에서 버렸다.

### 4.3 옛 메인 A 쪽의 교체(결정 586 · 587 · 588 · 589, PR3)

교체 상태는 `server_state` 표의 키 `handover` 에 JSON 하나로 둔다. `id` 는 무작위 16 hex 다. DB 판은 그대로다.

```
{v: 1, id, state, target_pair_id, target_name, to_url, started_at, by, lease_until, prior_paused}
```

상태는 아래와 같이 바뀐다.

```
(없음) --POST /api/handover--> draining --(도는·취소 중·업로드 중 잡 0, 수집·업로드 중 묶음 0)--> sealed --POST /api/handover/confirm--> retired
   ^                             |                                                                 |
   +---- DELETE /api/handover ---+-------------------- (리스 120초 만료) ------------------------------+
```

`pending` 은 B 쪽에만 있는 상태다(§4.6).

**시작.** `POST /api/handover` 는 admin 만 부른다. 본문은 `{target_pair_id, to_url}` 이다. 대상 `pair_id` 는 `Store.paired_token_ids()` 에 있어야 한다. 이 함수는 새로 만들며 폐기되지 않은 짝 토큰의 `pair_id` 목록을 돌려준다(F36). 목록에 없으면 409 `handover_bad_target` 이다. 이미 상태가 있으면 409 `handover_active` 다(HO9). 서버는 같은 트랜잭션에서 지금의 `paused` 행을 `prior_paused` 에 담는다. `paused` 행이 없으면 `by = "handover"` 로 건다(F22). 그러면 claim 이 멈춘다.

**쓰기 관문(결정 588).** 상태가 `draining` · `sealed` · `pending` 이면 `_route` 앞머리에서 요청을 거른다. GET 과 HEAD 가 아닌 요청 가운데 허용 목록 밖의 것은 409 로 답한다.

```json
{"code": "handing_over", "error": "this coordinator is handing over to <to_url> — try again there"}
```

`draining` 의 허용 목록은 아래와 같다.

- `/worker/*`(heartbeat · 로그 · finish · 등록 · claim). claim 은 일시정지라서 빈 답을 받는다.
- `POST /jobs/<id>/cancel` · `POST /jobs/<id>/release-hold`(`server.py:289`)
- 이미 `uploading` 인 잡의 `POST /jobs/<id>/tree/manifest` · `PUT /jobs/<id>/tree`(`server.py:6308-6324`). 새 잡은 만들 수 없으므로 교체 전에 시작한 업로드만 해당한다.
- `POST /pair/hello`
- `POST /api/eta`(읽기 계산)
- `/api/handover*`

`sealed` 의 허용 목록은 `/worker/heartbeat`, `POST /pair/hello`, `/api/handover*` 다. 도는 잡이 0 이라서 그 밖의 워커 쓰기는 없다.

막히는 요청의 예는 `POST /jobs`(합류 포함), `POST /resume` · `POST /pause`, `POST /pair` · `/pair/exchange` · `/pair/knock*`, M5z 의 `POST /api/devices/remove`, 릴리스 라우트, `bump`, `recheck`, `gc`, `shelf rm` 이다.

`rcm run` 은 409 `handing_over` 를 확실한 거절로 읽고 종료 2 로 끝난다. 그러려면 `_REFUSED_CODES` 에 이 코드를 더한다(F26).

**스토어 관문(결정 588, 2판).** 서버 안에서 잡을 만드는 길은 HTTP 관문을 지나지 않는다. 점검 스위퍼 `sweep_checks`(`capabilities.py:1325`)가 그런 길이다(F47, r1-a #6). 그래서 스토어에서도 막는다. `Store.create_job`(`store.py:2774`), `create_job_with_submission`(`store.py:2836`), `_next_attempt_tx`(`store.py:4013`)는 잡 행을 넣는 같은 트랜잭션에서 `handover` 행을 읽는다. 상태가 `sealed` 나 `pending` 이면 `StoreError("this coordinator is handing over — no new jobs")` 를 내고 행을 넣지 않는다. `sweep_checks` 는 `handover` 행이 있으면 어느 상태든 그 회차를 건너뛴다. 로그는 남기지 않는다. 그러면 봉인 사본 뒤에 A 에 생기는 잡이 없다(HO64).

**드레인과 봉인(결정 589).** 드레인은 도는 잡이 끝나기를 기다리는 단계다. `GET /api/handover`(admin)는 상태, 도는 잡 수, 업로드 중인 잡 수, 수집 · 업로드 중인 묶음 수, 리스를 돌려준다. 리스는 `lease_until` 시각이다. 부를 때마다 `lease_until = now + 120s` 로 늘린다. 이 시각은 A 의 단조 시계가 아니라 서버 시각이며 서버 하나 안에서만 비교한다.

도는 잡, 취소 중인 잡, 업로드 중인 잡, 수집 · 업로드 중인 묶음이 모두 0 이면 그 `GET` 이 봉인(seal)한다. 봉인의 순서는 2판에서 아래처럼 바꿨다(r1-a #2).

- ① `handover` 행을 `sealed` 로 커밋한다.
- ② `_copy_database` 로 사본을 만들고 `_verify_copy` 로 검증한다(F25). 사본은 `<data_dir>/handover/<id>/rcm.sqlite3` 에 둔다. 폴더는 0700 이다.
- ③ 옮길 파일의 목록과 sha256(§4.4)을 `<data_dir>/handover/<id>/files.json` 에 쓴다.
- ④ `sealed` 로 답한다.

그래서 사본은 `sealed` 행을 담는다. B 는 이 행을 보고 대기를 안다(§4.6). ②나 ③이 실패하면(ENOSPC 등) 상태를 지우고 `prior_paused` 를 되돌리고 사본 폴더를 지운다(HO49). 그러면 A 는 그대로 메인이다.

**리스 만료.** `draining` 이나 `sealed` 에서 `lease_until` 이 지나면 취소와 같다. 상태를 지우고 `prior_paused` 를 되돌리고 사본을 지운다. 만료는 확인 처리와 같은 잠금 안에서 판정한다. 그래서 확인과 만료 가운데 먼저 잠금을 잡은 쪽 하나만 일어난다(HO47). 판정하는 곳은 App 의 잠금과 기존 janitor 주기이며 구현할 때 확인한다.

**취소.** `DELETE /api/handover?id=<id>`(admin)는 `draining` · `sealed` 에서 교체를 취소한다. `retired` 에서는 409 `handover_retired` 다.

**계획 읽기.** `GET /api/handover/plan`(admin)은 상태가 없어도 답한다. `config_box` 는 §4.4 의 상자다. `target_pair_id` 를 쿼리로 받아 그 기기의 K 로 잠근다. 응답은 아래와 같다.

```
{version, db_version, now, running, queued, presets: [...], config_box, sizes: {db_bytes, logs_bytes, log_files, inputs_bytes, artifacts_bytes, shelved_count}}
```

`sizes` 의 뒤 셋은 2판에서 더했다. `inputs_bytes` 는 §4.4 의 대기 잡 입력의 바이트다. `artifacts_bytes` 는 옮길 묶음의 바이트다. `shelved_count` 는 옮기지 않는 보관 행의 수다. 봉인 전에 센 값이라서 추정이다. 정확한 값은 봉인 뒤의 `files.json` 에 있다.

**꾸러미.** `GET /api/handover/bundle?id=<id>`(admin)는 `sealed` 에서만 답한다. 압축하지 않은 tar 스트림이다. 안에는 `handover.json`, `rcm.sqlite3`, 그리고 `files.json` 에 적힌 파일들(§4.4)이 있다. `handover.json` 은 아래와 같다.

```
{v: 1, id, from_url, from_version, db_version, created_at, prior_paused, key_box, config_box, files: {path: sha256}}
```

**확인.** `POST /api/handover/confirm`(admin)의 본문은 `{id, proof}` 다. `proof` 는 `pair_mac(pair_key, "rcm-handover-confirm-v1", id, to_url)` 이다(F35). 증명이 틀리면 403 `handover_bad_proof` 다. 상태가 없거나 id 가 다르면 409 `no_handover` 다. 맞으면 §4.6 의 은퇴로 넘어간다.

**health.** `/api/health` 에 `handover: {"state": …, "id": …} | null` 을 더한다. 정보를 싣는 칸이고 HTTP 상태는 그대로다. `/api/status` 는 바꾸지 않는다. 큐 화면에는 `paused`(by `handover`)가 보인다.

**`rcm token`.** 이 명령은 서버를 거치지 않고 DB 를 직접 연다(F30). 그래서 DB 를 열기 전에 따로 확인한다. `<data_dir>/handed-over.json` 이 있거나 `handover` 행이 `draining` · `sealed` · `pending` 이면 아래 글과 함께 종료 2 로 끝난다(HO60).

```
this coordinator is handing over (or handed over) to <to_url> — manage tokens there
```

### 4.4 꾸러미와 키 상자로 운반(결정 590 · 593)

**K.** K 는 대상 기기의 `pair_secret` 32바이트다. 서버 쪽에서는 `derive_pair_secret(pair_key, target_pair_id)` 로 구한다(F35). B 는 자기 `worker.toml` 이나 `client.toml` 의 `pair_secret` 에서 같은 K 를 읽는다. 대상은 짝지은 기기만이다. 워커든 클라이언트든 된다. 짝짓지 않은 기기에서는 `rcm become-coordinator` 가 시작 전에 종료 1 과 「먼저 짝지으라」는 말로 끝난다.

**상자.** 상자는 `core/handover.py` 의 순수 함수 `seal_box(k, label, box_id, nonce, plaintext)` 로 잠그고 `open_box(...)` 로 연다.

- 키 흐름 블록 i = `HMAC-SHA256(K, enc("rcm-handover-box-v1", label, box_id, nonce_hex, str(i)))`
- 암호문 = 평문 XOR 키 흐름
- 꼬리표 = `pair_mac(K, "rcm-handover-tag-v1", label, box_id, nonce_hex, ciphertext_hex)`

여는 쪽은 꼬리표를 `same_mac` 으로 먼저 본다. 틀리면 평문을 돌려주지 않고 예외를 낸다(HO45). `nonce` 는 상자마다 16바이트 난수다. 순수 함수는 `nonce` 를 인자로 받는다(결정 311 의 순수 계층 규칙).

상자는 둘이다. `key_box` 의 평문은 `pair.key` 32바이트다. `config_box` 의 평문은 `{"server.toml": text, "<include 상대 경로>": text, …}` JSON 이다. DB, 로그, 입력, 묶음은 상자에 넣지 않는다. 토큰은 DB 에 sha256 만 있다(`PLAN.md:307`). 로그는 오늘도 토큰으로 평문 LAN 에서 읽힌다(결정 4 · 5).

**신뢰 모델의 바뀜(결정 590, ⛔ Q6, 2판).** 짝지은 기기 하나의 K 와 A 의 admin 토큰이 있으면 누구든 `plan` 과 `bundle` 로 `pair.key` 를 받는다. 오늘은 K 에서 `pair.key` 를 얻을 길이 없다(F35). 기본값은 (a) 다. 이 바뀜을 받아들이고 문서(§9 와 「Pairing and the server's identity」)에 적는다. 다른 선택지는 §11.1 의 Q6 에 있다.

**옮기는 것(결정 593, 2판).** 옮기는 것은 아래 다섯이다.

1. DB 사본(`rcm.sqlite3`).
2. 모든 `jobs/<id>/log.txt`.
3. 대기 잡의 입력(F43 · F44). `list_active()` 와 `list_scheduled()` 가 돌려주는 잡마다 `jobs/<id>/tree.tar.gz` 와 `jobs/<id>/manifest.json` 가운데 있는 것을 옮긴다. 그 manifest 들이 가리키는 `blobs/` 의 파일도 옮긴다. 블롭은 `Janitor._referenced_blob_keys`(`janitor.py:779-797`)와 같은 규칙으로 읽는다. `janitor.py` 는 고치지 않는다. 봉인 때는 도는 잡이 0 이므로 이 집합은 `queued` 와 `scheduled` 잡이다. `.part` 와 `.manifest.json.tmp` 는 옮기지 않는다.
4. 산출물 묶음(F45). `job_artifacts` 행이 `ready` 이고 `expires_at` 이 봉인 시각 뒤인 잡의 `artifacts/<id>/` 폴더를 옮긴다. `.staging` 은 옮기지 않는다. 행의 `expires_at` 이 그대로 오므로 B 에서도 같은 때 만료된다.
5. `pair.key`(`key_box`), 그리고 `server.toml` 과 `include` 파일(`config_box`). `include` 는 설정 폴더 안의 상대 경로만 옮긴다.

옮기지 않는 것은 아래와 같다. A 쪽에서는 아무것도 지우지 않는다.

- 보관함 폴더(`shelf_dir`)의 파일. ⛔ Q5 의 답이 (b) 면 옮긴다.
- `workspaces/` · `mirrors/`
- 워커 바이너리 폴더
- 릴리스 비밀 폴더(`<config dir>/secrets/<repo>/`)
- `[[repos]]` 의 `token_file` 이 가리키는 파일
- 설정 폴더 밖 절대 경로의 `include`
- 만료됐거나 `ready` 가 아닌 묶음

**B 의 `server.toml`.** A 의 글에서 `[server]` 의 `bind` · `port` · `data_dir` · `advertise` · `lanes` 를 B 의 값으로 바꾼다. `public_url` · `shelf_dir` · `worker_binaries_dir` 는 지우고 지운 키 이름을 출력에 적는다. 나머지(프리셋 · `[[notify]]` · `[[repos]]` · `[[tools]]` · `[[probes]]`)는 글자 그대로 둔다. `worker_binaries_dir` 를 지울 때는 아래 안내를 함께 적는다. 「이 서버가 Rust 워커 바이너리를 내주던 경우, B 에 바이너리를 놓고 `worker_binaries_dir` 를 다시 적기 전까지 따라 올라가는 Rust 워커는 Python 워커로 돈다」. Rust 워커가 Python 워커로 떨어지는 동작 자체는 코드로 확인하지 않았다(`—`, §12.2).

버린 안은 일곱이다. (e) · (f) · (g) 는 2판에서 더했다.

- (a) 평문으로 보내는 안: 경로에서 엿본 쪽이 서버 신원을 얻으면 가짜 서버로 짝지은 워커의 토큰을 모은다. M5t-c 가 막은 일이다.
- (b) 사람이 파일을 옮기는 안(scp · USB): 「플러그앤플레이」에서 멀고 키 파일이 사람 손을 지난다.
- (c) 일회용 코드와 scrypt 를 쓰는 안: 짧은 코드는 전송을 잡히면 오프라인으로 추측할 수 있다. 결정 397 이 버린 한 단계 안과 같은 약점이다.
- (d) 새 키를 만들고 옛 키로 서명하는 안: 표준 라이브러리에 공개키 서명이 없다(결정 420 의 F53).
- (e) 대기 `tree` 잡이 있으면 봉인을 거절하는 안: 바쁜 큐에서는 교체가 끝나지 않는다.
- (f) 대기 `tree` 잡을 실패로 닫고 목록에 적는 안: 게이트가 사라진다(되돌릴 수 없음).
- (g) 묶음을 옮기지 않고 B 에서 `unavailable` 로 두는 안: 끝난 잡의 결과(요구 4)를 잃는다. 묶음에는 서버 전체 10 GiB 상한(`config.py:142`)이 있어서 옮길 크기도 그 안이다.

### 4.5 새 메인 B 쪽의 명령 `rcm become-coordinator`(결정 586 · 594 · 595, PR4)

플래그는 열 개다.

- `--server URL`: A 의 주소다. 없으면 이 기기의 `worker.toml`, 그다음 `client.toml` 의 `server` 를 쓴다.
- `--config PATH`: B 의 `server.toml` 을 둘 곳이다. 기본은 사용자 설정 폴더다.
- `--data-dir PATH`: 기본은 템플릿 값이다.
- `--bind ADDRESS` · `--port N`(기본 A 와 같은 값)
- `--lanes N`: 기본은 이 기기 `worker.toml` 의 `lanes` 이고 없으면 1 이다.
- `--yes`: 묻지 않는다. `--bind` 가 필수다.
- `--no-service` · `--cancel` · `--old-main-gone`: 아래 순서와 「다시 치기」에서 설명한다.

admin 토큰은 TTY 의 `getpass` 나 `RCM_TOKEN` 으로 받는다. 새 환경 변수는 만들지 않는다. 토큰을 플래그로는 받지 않는다. 플래그는 `ps` 에 보이기 때문이다.

**리스 지킴이(2판, r1-a #3).** 5단계 `start` 가 2xx 를 받은 때부터 백그라운드 스레드가 2초마다 A 에 `GET /api/handover` 를 보낸다. 11단계 `commit` 의 답을 받거나 답을 끝내 모르는 것으로 정해질 때까지 보낸다. 그래서 6~10단계가 얼마나 걸려도 리스가 끊기지 않는다. 지킴이가 연달아 실패하면 A 에 닿지 않는다는 사실을 한 줄로 찍고 계속 시도한다. 리스가 끊겨 A 가 취소했는지는 11단계에서 안다.

**되돌림.** 2판에서 한 곳에 정의했다. 아래에서 「되돌림」이라고 적은 곳은 이 다섯을 차례로 하고 종료 1 로 끝난다는 뜻이다.

- ① B 의 서버 서비스가 있으면 멈추고 지운다.
- ② `data_dir` 를 `<data_dir>.failed-<id>` 로 옮긴다.
- ③ 이 명령이 쓴 `server.toml` 과 include 를 `<config dir>/handover-failed-<id>/` 로 옮긴다.
- ④ 내린 워커 서비스를 되살린다.
- ⑤ A 에 상태가 있으면 `DELETE /api/handover` 를 보낸다.

명령은 아래 순서로 움직인다. 단계 이름은 HO8 이 오류를 주입하는 경계다.

1. `check`: 아무것도 쓰기 전에 거절할 것을 거절한다. 경우는 다섯이다.
   - Windows 다(종료 2, M5y 결정 448 의 문장).
   - 이 기기에 `server.toml` 이 이미 있다(종료 1).
   - `data_dir` 에 `rcm.sqlite3` 가 있다(종료 1, F11).
   - 쓸 곳이 운영이다(`production_refusal`, 종료 1, F37).
   - `pair_secret` 이 없다(종료 1).

   다만 `<data_dir>/handover-in.json` 이 있으면 이어 하기다. 이때는 위의 둘째와 셋째 경우(`server.toml` 과 `rcm.sqlite3` 가 이미 있다)를 건너뛰고 아래 「다시 치기」 표로 간다(2판, r1-a #4).
2. `hello`: 저장한 `pair_secret` 으로 A 에 hello 를 보낸다(지금의 `PairGate`). A 에 닿지 않으면 종료 1 과 「옛 메인에 닿지 않는다 — 메인이 없어졌으면 docs/operating.md «When the coordinator is gone»」으로 끝난다(HO14, ⛔ Q4 (a)). 그 절은 PR4 가 쓴다(F48).
3. `plan`: `GET /api/handover/plan` 을 읽는다. 아래 경우에는 A 를 얼리기 전에 종료 1 로 거절한다.
   - `version` 이 이 빌드의 `__version__` 과 다르다(HO16).
   - `|A.now − 이 기기 시각| > 3600초` 다(HO55). 보존 기간 계산을 보호하려는 조건이다.
   - `config_box` 가 열리지 않는다.
   - 그 설정이 이 빌드의 `load_server_config` 로 읽히지 않는다.
   - 포트가 쓰는 중이다(`port_in_use`).
   - 남은 디스크 < (`sizes.db_bytes + sizes.logs_bytes + sizes.inputs_bytes + sizes.artifacts_bytes`) × 2 다.
4. `confirm_person`: 요약을 보이고 묻는다. TTY 에서 묻고 `--yes` 면 생략한다. 요약에는 아래가 있다.
   - 옮기는 것과 그 바이트, 옮기지 않는 것
   - 「보관 항목 `shelved_count` 개는 A 에 남고 B 에서는 `failed (missing)` 으로 보인다」
   - 지운 설정 키
   - B 에 없는 절대 경로. 프리셋 argv[0], `[[notify]]` argv[0], `token_file`, 비밀 폴더를 본다(HO56).
   - 도는 잡 수
   - 「이 동안 A 는 새 잡을 받지 않는다」
   - 「끝나면 A 는 서버를 멈춘다」
5. `start`: `POST /api/handover` 를 보낸다. 리스 지킴이가 이때 시작한다. 이때부터 종료 신호(SIGINT · SIGTERM · SIGHUP)를 받으면 `DELETE /api/handover` 를 한 번 보내고 종료 130 으로 끝난다(HO59).
6. `drain`: 2초마다 `GET /api/handover` 를 불러 리스를 늘린다. 도는 잡 수를 한 줄로 갱신한다. 상한은 없다(결정 589).
7. `fetch`: 상태가 `sealed` 가 되면 `GET /api/handover/bundle` 을 `<data_dir>/.handover-<id>/` 에 받는다. 파일마다 sha256 을 확인하고 `_verify_copy` 로 검증하고(F25) `key_box` 를 연다. 꼬리표가 틀린 경우가 HO67 이다. 실패하면(ENOSPC 포함) 되돌림으로 끝난다(HO58).
8. `place`: 받은 것을 제자리에 놓는다. 순서는 2판에서 아래처럼 정했다(r1-a #4).
   - ① `<data_dir>/handover-in.json` 을 먼저 쓴다. 내용은 `{id, from_url, prior_paused, confirm_sent: false, retired_proof: null, live: false}` 다. 0600 으로 쓰고 임시 파일, `fsync`, `os.replace` 의 순서를 따른다.
   - ② 받은 DB, 로그, 입력, 묶음을 `data_dir` 의 자리로 옮긴다.
   - ③ `pair.key` 를 F19 의 순서로 쓰고 `read_pair_key` 로 다시 읽는다(HO11 · HO61).
   - ④ 보관함 폴더와 표식 `.rcm-shelf` 를 B 의 `shelf_dir`(기본 `<data_dir>/shelf`)에 만든다(F46).
   - ⑤ `server.toml`, include 파일, 서버 서비스 파일을 쓴다.

   어느 하위 단계에서 끊겨도 `handover-in.json` 이 있으므로 다시 치기가 이어 받는다(HO72).
9. `services`: `--no-service` 가 아니면 이 기기의 워커 서비스를 멈추고 끈다. `scan_services` 로 찾은 라벨에 `launchctl bootout` 이나 `systemctl --user disable --now` 를 쓴다. 그다음 서버 서비스를 설치하고 시작한다. `install_commands` 와 같은 명령이다(F29). `--no-service` 면 그 명령을 찍고 B 의 health 를 기다린다. 최대 600초를 기다리고 그동안 리스를 늘린다.
10. `wait_pending`: B 의 `/api/health` 가 `handover.state == "pending"` 으로 답할 때까지 최대 60초를 기다린다. B 가 뜨지 못하면 되돌림으로 끝난다(HO50).
11. `commit`: 먼저 `handover-in.json` 에 `confirm_sent: true` 를 쓰고 A 에 `POST /api/handover/confirm` 을 보낸다. 답이 `retired` 와 `retired_proof` 면 그 증명을 `handover-in.json` 에 쓰고 다음 단계로 간다. 답이 409 `no_handover` 면 리스가 만료됐거나 취소된 것이고 A 는 은퇴하지 않았다. 이때는 되돌림으로 끝난다(2판, HO74). 연결이 끊겨 답이 없으면 30초 동안 `GET /api/handover` 로 다시 묻는다. 그 30초가 A 의 유예 창이다(§4.6). 끝내 모르면 종료 3 과 아래 글로 끝난다.

    ```
    the old coordinator did not answer after the handover was confirmed — which machine is the coordinator is unknown; run rcm become-coordinator again, or --old-main-gone once you have checked that <A> is stopped
    ```
12. `live`: B 에 `POST /api/handover/live` 를 보내며 `retired_proof` 를 싣는다. B 가 받아들이면 끝 화면을 보이고 종료 0 으로 끝난다.
13. 끝 화면: B 의 URL 과 옮긴 것을 적고 아래 안내를 보인다.
    - 「A 의 서버는 멈췄다. A 를 서브로 붙이려면 A 에서 `rcm setup --role worker --knock`」. 서버 서비스를 지우는 명령을 함께 적는다.
    - 「짝지은 Python 워커 · 클라이언트는 따라온다(596)」
    - 「Rust 워커 · 짝짓지 않은 기기는 `server` 를 `<B>` 로 바꾼다」
    - 「릴리스 비밀 폴더와 저장소 자격은 B 에 다시 넣는다. 워커 바이너리 폴더가 있었다면 그것도 다시 넣는다」
    - 「보관 항목은 A 에 남았다」

**다시 치기(2판, r1-a #4 · r1-b #4).** `handover-in.json` 이 있으면 같은 명령은 그 파일을 읽고 하던 일을 이어서 한다. 다음에 할 일은 아래 표로 정한다. 「〃」는 윗줄과 같다는 표시다.

| `handover-in.json` | A 의 `GET /api/handover` | 다음 |
|---|---|---|
| `live: true` | (묻지 않음) | 끝 화면, 종료 0 |
| `retired_proof` 있음 | (묻지 않음) | 12 `live` |
| `retired_proof` 없음 | `retired` · 같은 id(유예 중, 답에 `retired_proof` 가 있다) | 증명을 저장하고 12 |
| 〃 | `sealed` · 같은 id | `place` 를 처음부터(덮어씀) → 9 → 10 → 11 |
| 〃 | 상태 없음 · 다른 id | A 는 은퇴하지 않았다(은퇴는 되돌아가지 않는다) → 되돌림, 종료 1 |
| `confirm_sent: false` | 안 닿음 | A 는 확인을 받은 적이 없어 은퇴할 수 없다 → 되돌림, 종료 1 |
| `confirm_sent: true` | 안 닿음 | 모름 → 종료 3 과 `--old-main-gone` 안내(HO63) |

`--cancel` 은 A 에 `DELETE` 를 보내고 되돌림을 한다.

`--old-main-gone` 은 `handover-in.json` 이 있을 때만 쓴다. 명령은 사람에게 「<A> 가 꺼져 있고 다시 서버로 켜지지 않는다」를 묻는다. TTY 면 y/N 으로 묻는다. 비TTY 면 `--yes` 가 필수이고 없으면 종료 2 다(HO54). 그다음 B 의 `POST /api/handover/live` 를 `{"old_main_gone": true}` 로 부른다.

새 명령의 종료 코드는 아래와 같다.

| 코드 | 뜻 |
|---|---|
| 0 | B 가 메인이 됨 |
| 1 | 거절 또는 실패하고 A 가 그대로 메인(되돌림 끝) |
| 2 | 사용법(Windows · 플래그 · `--old-main-gone` 확인 없음) |
| 3 | 확인을 보냈는데 결과를 모름 |
| 130 | 신호로 취소(A 에 취소를 보냄) |

버린 안은 셋이다.

- (a) A 에서 시작하는 명령: A 가 B 로 연결해야 한다(결정 404).
- (b) 설정 파일 꾸러미를 만들어 사람이 B 에 가져가 `rcm setup --reuse-data-dir` 을 쓰는 안: 사람이 비밀 파일을 나른다(§4.4 (b)).
- (c) 다른 명령 이름. `rcm promote` 는 스토어 출시 쪽의 `promote` 입력(`src/remote_ci_monitor/skills/rcm-store-connect/SKILL.md:105`)과 겹친다. `rcm takeover` 는 문서에서 이미 「같은 토큰의 새 프로세스가 넘겨받음」(`docs/operating.md:1718`)을 뜻한다.

### 4.6 커밋 지점 · 대기 · 은퇴(결정 591 · 592)

**B 의 「대기(pending)」.** `serve()` 는 DB 를 연 뒤 App 으로 넘어가기 전에 `<data_dir>/handover-in.json` 을 본다(2판, r1-a #2). 경우는 셋이다.

- 파일의 id 와 DB 의 `handover` 행의 id 가 같고 행이 `sealed` 다. 이 행은 봉인 사본에 담겨 온 것이다(§4.3 「드레인과 봉인」의 ①). 서버는 행을 `pending` 으로 바꾸고 대기로 뜬다. 행이 이미 `pending` 이면 대기 B 가 다시 시작한 것이고 그때도 대기로 뜬다.
- 파일이 `live: true` 이고 행이 없다. live 는 끝났는데 파일만 남은 것이다. 파일을 지우고 보통으로 뜬다.
- 그 밖이다. 행이 없거나 id 가 다르거나 상태가 다른 경우다. 아래 글과 함께 종료 2 로 끝난다.

```
cannot start server: handover-in.json (handover <id>) does not match this database — run rcm become-coordinator again, or --cancel
```

대기 동안에는 아래와 같다.

- 쓰기 관문이 요청을 막는다. 허용 목록은 `sealed` 의 것에 `POST /api/handover/live` 를 더한 것이다(HO51).
- mDNS 광고를 켜지 않는다(HO52).
- 스토어 관문이 잡 행을 넣지 않는다(§4.3 「스토어 관문」).
- `paused` 행 때문에 레인이 잡을 집지 않는다.
- 같은 신원 시작 검사(결정 598)를 하지 않는다. A 가 아직 증명하고 있기 때문이다.
- `/api/health` 의 `handover.state` 는 `pending` 이다.

**A 의 은퇴.** 확인을 받으면 A 는 한 잠금 안에서 아래를 차례로 한다.

- ① `<data_dir>/handed-over.json` 에 `{id, to_url, at}` 을 쓴다. 임시 파일(0600), `fsync`, `os.link`, 폴더 `fsync` 의 순서다. 이것이 커밋 지점이다.
- ② `handover` 행을 `retired` 로 바꾼다.
- ③ `{state: "retired", retired_proof}` 로 답한다. `retired_proof` 는 `pair_mac(pair_key, "rcm-handover-retired-v1", id)` 다.
- ④ mDNS goodbye 를 보낸다(F34).
- ⑤ 30초 유예를 둔다. 그동안 `GET /api/handover` 와 `GET /api/health` 만 답하고 나머지는 503 `{"code": "handed_over"}` 로 답한다. 2판부터 `GET /api/handover` 는 상태가 `retired` 일 때 `retired_proof` 를 싣는다.
- ⑥ HTTP 서버를 닫고 `rcm serve` 는 종료 0 으로 끝난다. 종료 0 이라서 서비스가 다시 띄우지 않는다(F28).

같은 id 의 확인이 다시 오면 같은 답을 준다(멱등).

**B 의 live.** `POST /api/handover/live`(admin)는 `retired_proof` 를 자기 `pair.key` 로 검증한다. 틀리면 403 `handover_bad_proof` 다(HO53). 증명 대신 `old_main_gone: true` 도 받는다. 그다음 순서는 2판에서 이렇게 정했다. 먼저 `handover-in.json` 에 `live: true` 를 쓴다. 다음으로 한 트랜잭션으로 `handover` 행을 지우고 `paused` 를 `prior_paused` 로 되돌린다. 이때 교체가 건 정지만 풀린다(HO57). 마지막으로 `handover-in.json` 을 지운다. 그 뒤 mDNS 광고를 시작하고 레인을 깨운다.

**메인 0대 구간.** 메인이 0대인 구간은 ①과 B 의 live 사이다. HTTP 요청 두 번의 길이다. 이 구간에서 끊기면 다시 치기로 이어진다(§4.5). A 가 ①과 ③ 사이에 꺼지면 B 는 증명을 받지 못한다. 그러면 명령은 종료 3 으로 끝난다. 사람이 A 를 확인한 뒤 `--old-main-gone` 을 쓴다.

**은퇴한 A 를 다시 시작.** 사람이 시작하든 서비스가 시작하든 재부팅으로 시작하든 같다. `cmd_serve` 는 설정을 읽은 직후, 포트를 잡기 전에 `handed-over.json` 을 본다. 있으면 stderr 에 아래 글을 적고 종료 0 으로 끝난다(HO1).

```
rcm: this data_dir was handed over to <to_url> at <at> — this machine is no longer the coordinator; remove its server service and join <to_url> as a worker (rcm setup --role worker --knock)
```

종료 2 로 끝내는 안은 버렸다. launchd 의 `KeepAlive.SuccessfulExit = false` 와 systemd 의 `Restart=on-failure` 가 10초 · 5초마다 다시 띄운다(F28).

**A 로 되돌아가는 길(2판, r1-a #5).** A 가 은퇴의 ①을 지난 뒤 B 가 live 가 되지 못했고 B 기기를 잃은 경우의 길이다. 사람이 A 에서 `<data_dir>/handed-over.json` 을 지운다. 새 문서 절 «When the coordinator is gone» 이 이 길과 「B 가 live 가 아님을 먼저 확인하라」를 적는다. 다음 `rcm serve` 는 표식이 없고 `handover` 행이 `retired` 면 아래 로그를 남긴다. 그리고 행을 지우고 `prior_paused` 를 되돌린 뒤 평소대로 뜬다(HO71).

```
handover <id> to <to_url> was undone (handed-over.json removed) — this server is the coordinator again
```

같은 신원 시작 검사(결정 598)는 그 뒤에 돈다. 그래서 B 가 live 로 광고하며 증명하고 있으면 A 는 종료 2 로 끝난다.

**옛 메인을 서브로.** 자동으로 하지 않는다(결정 280). 끝 화면과 A 의 거절 문장이 같은 길을 가리킨다.

순서를 두고 버린 안은 둘이다.

- B 를 먼저 live 로 띄우고 A 를 나중에 내리는 안: 그 사이에 두 메인이 둘 다 일을 받는다.
- A 를 먼저 내리고 B 를 나중에 띄우는 안: B 가 못 뜨면 메인이 0대이고 A 의 상태가 이미 B 쪽에만 있다.

### 4.7 같은 신원 시작 검사(결정 598, ⛔ Q4 (a), PR3)

`serve()` 는 `pair.key` 를 읽은 뒤, App 이 광고를 켜기 전에 이 검사를 한다(F21). 조건은 셋이다. `advertise_enabled(config.server)` 가 참이어야 한다(2판, F42). 짝 토큰이 하나 이상이어야 한다(F36). 대기(§4.6)가 아니어야 한다. 먼저 `search` 로 찾는다. 후보마다 `Store.paired_token_ids()` 의 첫 `pair_id` 로 hello 를 보내고 MAC 을 자기 키로 검증한다. 후보는 최대 8개다(결정 310 의 상한). `ok` 가 하나라도 있으면 아래 글과 함께 시작을 거절하고 종료 2 로 끝난다.

```
cannot start server: the server at <address> proves this server's identity — a copied or restored data_dir is not supported (decision 289); stop one of them
```

`search` 는 2판에서 `serve()` 의 인자로 받게 했다. 서명은 `serve(config, *, debug=False, search=None)` 이다. `search` 를 주지 않으면 `mdns.search_servers` 를 쓴다. 단위 시험은 대역을 준다.

광고하지 않는 서버는 검사하지 않는다. bind 가 루프백이라 기본으로 광고하지 않는 서버와 `advertise = false` 인 서버가 그렇다. 이 검사는 같은 망에 메인이 둘 서는 것을 막으려는 것이다. 같은 망의 기기가 찾는 서버는 광고하는 서버다(F9). 그래서 루프백에 뜨는 시험 서버는 LAN 에 묻지 않는다. 이 한계는 §9 에 적었다.

찾기가 막혔으면 아래 로그 한 줄을 남기고 시작한다. macOS launchd 의 Local Network 거부가 그런 경우다. 찾기는 부가 기능이다. `mdns.py:318-330` 의 응답기와 같은 태도다. 이것은 이 검사의 한계이며 §9 에 적었다.

```
could not check for another copy of this server on the network: <errno>
```

이 검사는 기동 진행에 새 단계 `identity` 로 찍는다. 값은 `checked` · `skipped: advertise off` · `skipped: no paired tokens` · `skipped: pending` · `blocked: <errno>` 가운데 하나다. 기동 단계 수 `STARTUP_STEPS` 는 12 에서 13 이 된다(`server.py:371`).

이 검사가 막는 것은 셋이다. 같은 망에 있고 두 서버가 둘 다 광고할 때만 막는다.

- 교체 없이 죽었다가 돌아온 옛 메인
- 다른 컴퓨터에 복원한 같은 `data_dir`
- 교체 전의 백업을 다른 곳에 복원한 서버

### 4.8 운영체제와 판(결정 585 · 594)

**Windows.** 메인을 제안하지 않는다(§4.1). `become-coordinator` 는 M5y 결정 448 의 거절 문장 꼴로 답하고 종료 2 로 끝난다. M5y PR7 이 머지되기 전에는 `cli.py:14-24` 의 전체 거절이 먼저 난다. 그때도 종료 2 다.

```
rcm: 'rcm become-coordinator' is not supported on Windows — run it on macOS or Linux, or inside WSL (see docs/usage.md «Windows»)
```

**WSL.** 2판에서 더했다. 0대여도 메인을 제안하지 않는다(§4.1, F49). `become-coordinator` 는 WSL 에서 막지 않는다. WSL 은 Linux 이기 때문이다.

**판.** `become-coordinator` 는 서버 버전을 따라가지 않는 명령의 목록 `NO_FOLLOW_COMMANDS` 에 넣는다(F32). 이 목록의 「따라가기」는 버전을 맞추는 기존 기능이고 §4.2 의 따라가기와 다른 것이다. 이 기기의 `version` 문자열은 A 와 같아야 한다. 다르면 아래 글과 함께 종료 1 로 끝난다.

```
this machine runs rcm <b>, the coordinator runs <a> — install rcm <a> here first
```

### 4.9 얼리는 계약

아래 계약은 명세가 머지되면 얼린다.

| 종류 | 이 계획 |
|---|---|
| DB 판 | 27 그대로. `server_state` 새 키 `handover`(`state` ∈ `draining` · `sealed` · `retired` · `pending`), `paused.by` 값 `"handover"` |
| `/api/status` | `schema_version` 1 그대로, 키 추가 없음 |
| `/api/health` | 키 `handover`(`null` 또는 `{state, id}`, `state` ∈ `draining` · `sealed` · `retired` · `pending`) 추가 |
| 새 라우트(전부 admin Bearer) | A: `GET /api/handover` · `GET /api/handover/plan` · `POST /api/handover` · `DELETE /api/handover` · `GET /api/handover/bundle` · `POST /api/handover/confirm`. B: `POST /api/handover/live`. 익명 쓰기는 늘지 않는다(결정 297 · 409 의 표 그대로). 2판: `GET /api/handover` 는 `retired` 일 때 `retired_proof` 를 싣는다. `plan.sizes` 에 `inputs_bytes` · `artifacts_bytes` · `shelved_count` |
| 새 오류 코드 | 409 `handing_over` · 409 `handover_active` · 409 `handover_bad_target` · 409 `no_handover` · 409 `handover_retired` · 403 `handover_bad_proof` · 503 `handed_over` |
| 워커 프로토콜 | 2 그대로 |
| mDNS | TXT 그대로(결정 34). 새 함수 `mdns.search_servers` · `ServerSearch`, `discover()` 그대로 |
| 종료 코드 | `rcm run`: 409 `handing_over` → 2. `rcm serve`: 은퇴한 `data_dir` → 0(새), 같은 신원 서버 있음 → 2(새 사유), `handover-in.json` 이 DB 와 안 맞음 → 2(새 사유, 2판). `rcm token`: 교체 중(`draining` · `sealed` · `pending`) · 은퇴 → 2(새 사유). `rcm wait`: 옮긴 서버의 다른 잡 → 3(새 사유). `rcm setup`: 쓰기 직전 메인이 나타남 → 1(새 사유). `rcm become-coordinator`: 0 · 1 · 2 · 3 · 130 |
| 서버 로그 | 기동 단계 수 12 → 13, 새 단계 `identity`. 되돌림 로그 한 줄(§4.6) |
| CLI | 새 명령 `rcm become-coordinator` 와 플래그 10개(§4.5). `rcm setup` 플래그 그대로. `serve()` 의 `search` 는 파이썬 인자이지 CLI 플래그가 아니다 |
| 설정 키 | 없음 |
| 파일 | A: `<data_dir>/handed-over.json`, `<data_dir>/handover/<id>/`(봉인 사본 · `files.json`, 취소 · 은퇴 뒤 지움). B: `<data_dir>/handover-in.json`(`{id, from_url, prior_paused, confirm_sent, retired_proof, live}`), `<data_dir>/.handover-<id>/`(받는 중), `<data_dir>.failed-<id>` · `<config dir>/handover-failed-<id>/`(되돌림) |
| MAC 라벨 | `rcm-handover-box-v1` · `rcm-handover-tag-v1` · `rcm-handover-confirm-v1` · `rcm-handover-retired-v1` |
| 스토어 | 새 `Store.paired_token_ids()`. 잡 행 넣기는 `handover` 가 `sealed` · `pending` 이면 `StoreError` |
| 시험 기반 | `tests/conftest.py` autouse `_no_lan_query` · 마커 `allow_lan_query` |

## 5. 작업 분할과 병렬

구현은 PR 넷으로 나눈다. 레인 칸의 값은 추천이고 오너의 답을 기다린다(결정 599, ⛔ 레인).

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 겹치는 파일과 머지 순서 | 레인(추천 · 이유) |
|---|---|---|---|---|---|---|---|
| PR1 | `feat/setup-proposes-first-coordinator` | §4.1: `search_servers` · `first_role_proposal`(WSL 포함) · 대화형 기본 답 · 제안 경로 bind · 쓰기 직전 다시 찾기 · conftest `_no_lan_query` · 문서(`operating.md` 「Set a machine up」) | 명세 머지 | 1 | PR2 | `tests/conftest.py` · `docs/operating.md`(절이 다름) · `CHANGELOG.md` · `scripts/mutcheck.py` · `tests/doc_readers.txt` 는 더하기만. M8 과 `setup.py` · `core/setup.py` · `mdns.py` 가 겹친다(M8 명세가 `origin/dev` 에 아직 없다 → 순서는 M8 명세가 정하고, 그 전에는 PR1 먼저) | **short** · 다섯 조건 없음(DB · wire · 동시성 · 웹 · 보안 아님), `src/` 3개 |
| PR2 | `feat/pairing-follows-moved-coordinator` | §4.2: 고정 URL 짝지은 워커 · 클라이언트 따라가기(루프백 제외) · `rcm wait` 폴링마다 다시 찾기와 같은 잡 확인 · `worker --check` 행 · 문서(`configuration.md` 「Finding the server」, `commands.md` · `commands.ko.md` 종료 코드) | 명세 머지 | 1 | PR1 | `cli.py` · `client.py` 를 PR3 · PR4 와 나눈다(다른 함수) → PR2 가 PR3 보다 먼저 머지 | **full** · 보안(토큰은 증명한 서버에만) · 재시작 · 연결 끊김 |
| PR3 | `feat/server-hands-over-coordinator` | §4.3 · §4.4 의 A 쪽 · §4.6 · §4.7: `handover` 상태 · 쓰기 관문 · 스토어 관문 · 리스 · 봉인(입력 · 묶음 포함) · 꾸러미 · 확인 · 은퇴 · 대기 · live · 되돌아가는 길 · 같은 신원 시작 검사 · `rcm serve` · `rcm token` 거절 · `_REFUSED_CODES` · 문서(`operating.md` 새 절 앞부분, 「Pairing and the server's identity」의 신뢰 모델 한 문단, `commands.md` · `commands.ko.md`) | **PR1 · PR2 머지**(2판) | 2 | 없음 | `server.py` 를 M5z(`/api/devices*`) · M7 과 나눈다. `store.py` · `remote_workers.py` · `cli.py`(`cmd_token`)를 **M5z PR1**(`docs/m5z-workplan.md:521`)과 나눈다 → **M5z PR1 이 먼저 머지되면 그 뒤에, 아니면 PR3 먼저 머지하고 M5z PR1 이 따라 고친다**(메인 세션이 머지 때 정하고 §13 에 적는다). `capabilities.py` 는 M7 과(한 줄). `cli.py` · `client.py` 는 PR2 다음 | **full** · wire(새 라우트 · health 키) · 보안(키 · admin) · 동시성(리스 · 확인 경쟁 · 재시작) |
| PR4 | `feat/cli-become-coordinator` | §4.5 · §4.8: `rcm become-coordinator` · 리스 지킴이 · 되돌림 · 다시 치기 표 · 서비스 처리 · Windows 거절 줄 · `tools/guard_production.py` · 문서(`operating.md` 새 절 «Moving the coordinator to another machine» · **«When the coordinator is gone»**, `commands.md` · `commands.ko.md`) | PR3 머지 | 3 | 없음 | `setup.py` · `core/setup.py` 를 PR1 · M8 과, `cli.py` 의 Windows 거절 목록을 M5y PR7 과 나눈다 → PR1 · PR3 다음 | **full** · 보안(키 · admin 토큰 · 운영 보호) · 서비스 · 재시작 |

PR 마다 혼자 고치는 파일(`owns`)과 여러 PR 이 함께 고치는 파일(`shared`)은 아래와 같다. `shared` 에는 더하기만 한다.

| PR | owns | shared (더하기만) |
|---|---|---|
| PR1 | `src/remote_ci_monitor/mdns.py`(새 함수), `src/remote_ci_monitor/core/setup.py`(`first_role_proposal` · `bind_choices(prefer_lan)`), `src/remote_ci_monitor/setup.py`(`World.search` · `_plan` · `_ask_role`), `tests/test_setup_first_install.py`(새), `tests/test_mdns_search_servers.py`(새) | `tests/conftest.py`(`_no_lan_query`), `tests/test_setup.py`(`Fake` 의 `search` 대역 한 줄), `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt`, `docs/operating.md` |
| PR2 | `src/remote_ci_monitor/remote_worker.py`, `tests/test_follow_moved_coordinator.py`(새), `tests/test_wait_moved_coordinator.py`(새) | `src/remote_ci_monitor/cli.py`(`cmd_worker` 의 `discover=` · `_client` 갈래), `src/remote_ci_monitor/client.py`(`_poll_for_job`), `docs/configuration.md`, `docs/commands.md`, `docs/commands.ko.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |
| PR3 | `src/remote_ci_monitor/core/handover.py`(새, 순수: 상태 전이 · 허용 목록 · 상자 · 증명 · 설정 다시 쓰기), `src/remote_ci_monitor/handover.py`(새, `HandoverMixin`: 라우트 · 봉인 · 꾸러미 · 은퇴 · 대기 · live), `tests/test_handover_*.py`(새) | `src/remote_ci_monitor/server.py`(`_route` 관문 · mixin · `serve()` 의 대기 · 되돌아가는 길 · 같은 신원 검사 · `search` 인자 · `STARTUP_STEPS`), `src/remote_ci_monitor/store.py`(`handover` 행 함수 · `paired_token_ids` · 잡 넣기 관문), `src/remote_ci_monitor/capabilities.py`(`sweep_checks` 한 줄), `src/remote_ci_monitor/cli.py`(`cmd_serve` · `cmd_token` · `_REFUSED_CODES`), `docs/operating.md`, `docs/commands.md`, `docs/commands.ko.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |
| PR4 | `src/remote_ci_monitor/become.py`(새, 명령 · `World`), `tests/test_become_coordinator*.py`(새) | `src/remote_ci_monitor/cli.py`(등록 · Windows 목록), `src/remote_ci_monitor/client.py`(handover 메서드), `src/remote_ci_monitor/follow.py`(`NO_FOLLOW_COMMANDS`), `src/remote_ci_monitor/core/setup.py`(서비스 명령 argv), `tools/guard_production.py`, `docs/operating.md`, `docs/commands.md`, `docs/commands.ko.md`, `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/doc_readers.txt` |

PR 마다 혼자서도 쓸모가 있는지 보았다. PR1 과 PR2 는 혼자서도 쓸모가 있다. PR2 는 DHCP 로 주소가 바뀐 메인과 백업에서 복원한 메인도 따라간다. PR3 은 혼자서 안전하다. 새 라우트는 admin 만 부를 수 있고 아무도 부르지 않으면 동작이 지금과 같다. 같은 신원 시작 검사(결정 598)는 PR3 만으로 쓸모가 있다. 교체 자체는 PR4 가 있어야 쓸 수 있다. 그래서 PR3 과 PR4 는 같은 릴리스로 나간다. 둘을 합치면 `src/` 파일이 8개 이상이라서 나눴다.

다른 묶음과 겹치는 파일은 메인 세션이 조정한다.

- M8: `setup.py` · `core/setup.py` · `mdns.py` 와 서비스 등록 함수가 겹친다. M8 명세가 `origin/dev`(`276b2355`)에 없어서 「M8 의 setup PR 보다 먼저」는 확인할 수 없다. 순서는 메인 세션이 M8 명세에서 정한다. M8 이 같은 함수를 먼저 머지하면 PR4 의 9단계는 그 함수를 쓴다.
- M5z PR1: `store.py` · `remote_workers.py` · `cli.py` 가 겹친다. 순서는 위 PR 표의 PR3 줄에 적었다. `server.py` 의 라우트도 M5z 와 겹친다. 쓰기 관문의 허용 목록에 `/api/devices/remove` 를 넣지 않는다.
- M5y PR7: `cli.py` 의 Windows 목록이 겹친다.
- M7: `server.py` · `remote_workers.py` · `capabilities.py` 가 겹친다.

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 1 | 명세 PR 머지(⛔ Q1~Q6 · 레인 답 반영) | — | — | 대기 |
| 2 | conftest `_no_lan_query` · `search_servers` · `ServerSearch` 와 시험(HO20) | PR1 | 1 | 대기 |
| 3 | `first_role_proposal` · 대화형 기본 답 · 문구(HO17~HO19 · HO21 · HO23 · HO32 · HO75) | PR1 | 2 | 대기 |
| 4 | 제안 경로 bind · 광고 기본(HO31) · 쓰기 직전 다시 찾기(HO22) | PR1 | 3 | 대기 |
| 5 | PR1 문서 · CHANGELOG · 변이 | PR1 | 4 | 대기 |
| 6 | 고정 URL 짝지은 워커 다시 찾기 · 루프백 제외 · 상태 파일 그대로(HO26 · HO33 · HO34 · HO35 · HO2 · HO25 · HO30) | PR2 | 1 | 대기 |
| 7 | 고정 URL 짝지은 클라이언트 · `worker --check` 행(HO36 · HO15) | PR2 | 6 | 대기 |
| 8 | `rcm wait` 폴링마다 다시 찾기 · 같은 잡 확인(HO7 · HO37 · HO38 · HO65) | PR2 | 6 | 대기 |
| 9 | PR2 문서(`commands.ko.md` 포함) · CHANGELOG · 변이 | PR2 | 8 | 대기 |
| 10 | `core/handover.py` 순수 계층: 전이 · 허용 목록 · 상자(HO45) · 증명 · 설정 다시 쓰기 | PR3 | PR1 · PR2 머지 | 대기 |
| 11 | `handover` 행 · `paired_token_ids` · 시작 · 쓰기 관문 · 스토어 관문 · `_REFUSED_CODES`(HO24 · HO39 · HO41 · HO9 · HO64) | PR3 | 10 | 대기 |
| 12 | 드레인 · 봉인 순서 · 입력과 묶음 목록 · 리스 · 취소(HO40 · HO42 · HO43 · HO44 · HO49 · HO68 · HO69 · HO80) | PR3 | 11 | 대기 |
| 13 | plan · bundle · confirm · 은퇴 · 유예 · `rcm serve` 거절 · 되돌아가는 길(HO46 · HO47 · HO1 · HO66 · HO71) | PR3 | 12 | 대기 |
| 14 | B 의 대기 판정 · live 순서(HO51 · HO52 · HO53) · `rcm token` 거절(HO60) | PR3 | 13 | 대기 |
| 15 | 같은 신원 시작 검사 · `search` 인자 · `STARTUP_STEPS`(HO48 · HO77) | PR3 | 11 | 대기 |
| 16 | PR3 문서(신뢰 모델 문단 · `commands.ko.md`) · CHANGELOG · 변이 | PR3 | 15 | 대기 |
| 17 | `rcm become-coordinator` 1~4단계(HO14 · HO16 · HO55 · HO56 · HO62) | PR4 | PR3 머지 | 대기 |
| 18 | 5~8단계 · 리스 지킴이 · `place` 순서(HO67 · HO57 · HO58 · HO59 · HO11 · HO61 · HO13 · HO72 · HO73) | PR4 | 17 | 대기 |
| 19 | 9~13단계 · 서비스 · 되돌림(HO50 · HO28 · HO74) | PR4 | 18 | 대기 |
| 20 | 다시 치기 표 · `--cancel` · `--old-main-gone`(HO8 · HO54 · HO63) | PR4 | 19 | 대기 |
| 21 | 끝에서 끝 e2e(HO3 · HO4 · HO5 · HO6 · HO10 · HO12 · HO27 · HO29 · HO70 · HO78 · HO79) | PR4 | 20 | 대기 |
| 22 | `tools/guard_production.py` · Windows 목록 · PR4 문서(«When the coordinator is gone» 포함) · CHANGELOG · 변이 | PR4 | 21 | 대기 |

## 7. 시험 계획

### 7.1 시나리오 표

「어디서」 칸의 값은 `unit` 과 `e2e` 다. `e2e` 는 시험 서버와 시험 워커를 띄운다. 둘은 루프백에 bind 하고 포트는 8790 이상이나 0 을 쓴다. `data_dir` 은 `/tmp` 밖에 두며 알림 훅은 쓰지 않는다. 프로세스 안에서 띄우는 서버, 워커, 클라이언트에는 찾기를 대역으로 넘긴다. 2판에는 live lane 행이 없다.

진짜 LAN 에서 찾는 시험은 금지다(LIVE_FORBIDDEN). 운영 서버가 8787 에서 광고하기 때문이다(F38). 막는 장치는 셋이다. conftest 의 `_no_lan_query` 가 기본 질의 소켓을 막는다(§4.1 「시험이 LAN 에 묻지 않게」). 서브프로세스로 띄운 워커와 클라이언트는 루프백 고정 주소라서 따라가지 않는다(§4.2 「워커」). 시험 서버는 광고하지 않아서 같은 신원 시작 검사를 하지 않는다(§4.7). 진짜 `launchctl` 과 `systemctl` 도 쓰지 않는다. `World` 의 서비스 대역을 쓴다.

<!-- scenario-prefix: HO -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| HO17 | 대화형 `rcm setup`(역할 없음), 찾기가 0대 · 오류 없음, macOS · Linux(WSL 아님). 역할 질문에 Enter | `server.toml` 이 생기고 `lanes = 1` 이며 `worker.toml` · `pair.key` 는 없다(Store 를 열지 않는다) | unit(`World.search` 대역) | PR1 |
| HO31 | HO17 의 길에서 이 기기에 LAN 주소와 Tailscale 주소가 둘 다 있다. bind 질문과 광고 질문에 Enter | `server.toml` 의 `bind` 가 그 LAN 주소이고 `advertise` 가 켜져 있다(`0.0.0.0` 도 Tailscale 주소도 아니다) | unit | PR1 |
| HO18 | 대화형 `rcm setup`, 찾기가 정확히 1대. 역할 질문에 Enter | 고른 역할이 `worker` 이고 `server.toml` 과 서버 `data_dir` 이 생기지 않는다 | unit | PR1 |
| HO19 | 대화형 `rcm setup`, 찾기가 서로 다른 서버 2대 | 역할 질문 앞 줄에 두 서버의 이름과 주소가 모두 있고 기본 답이 `worker` 다 | unit | PR1 |
| HO20 | 대화형 `rcm setup`, 찾기 소켓이 `EHOSTUNREACH` 를 낸다(같은 망 송신 실패, 루프백만 나감) | 역할 질문에 기본 답 `[…]` 이 없고, stderr 에 `cannot search this network: EHOSTUNREACH` 가 있다 | unit(가짜 소켓) | PR1 |
| HO21 | HO17 과 같은 0대 | 제안 줄 다음에 「꺼짐 · `advertise = false` · Tailscale 만 · 다른 서브넷 · VPN」의 메인은 답하지 않으니 이미 있으면 `worker` 를 고르라는 줄이 있다 | unit | PR1 |
| HO75 | WSL 안(`in_wsl` 참)에서 대화형 setup, 찾기 0대 · 오류 없음 | 역할 질문에 기본 답이 없고 stderr 에 WSL 에서는 찾기가 망에 닿지 않을 수 있다는 줄이 있다 | unit(`World.in_wsl` 대역) | PR1 |
| HO22 | 첫 찾기는 0대, 사람이 질문에 답하는 동안 메인 하나가 나타나 쓰기 직전 찾기에는 1대 | 종료 1, 나타난 메인의 이름과 주소를 말하고 설정 · 서비스 파일이 하나도 없다 | unit(찾기 대역이 [], [1대] 순서로 답함) | PR1 |
| HO23 | Windows(`platform = win32`) 에서 대화형 setup, 찾기 0대 | 역할 질문의 기본 답이 `worker` 이고 Windows 에서는 메인이 될 수 없다는 줄이 있다 | unit(platform 대역) | PR1 |
| HO32 | `rcm setup --role worker …`(역할을 줌) 과 `--yes` 실행 | `World.search` 가 한 번도 불리지 않는다(mDNS 질의 0) | unit | PR1 |
| HO26 | 짝지은 Python 워커, `server = "http://<루프백 아닌 A>…"` 고정. A 가 멈추고 B 가 같은 `pair.key` 로 증명한다. 연결 실패가 연달아 일어난다 | 다섯 번째 실패 뒤 로그에 `server moved: <A> → <B>` 가 한 번 있고 B 에 등록되며 `worker.toml` 의 바이트가 그대로다 | unit(시계 · `discover` 대역) + e2e(프로세스 안 `RemoteWorker(discover=…)`) | PR2 |
| HO25 | HO26 과 같고 실패가 네 번째까지만 일어난다 | hello 후보 조회가 0번이고 `server moved` 줄이 없다 | unit | PR2 |
| HO33 | 고정 URL 짝지은 워커, A 가 멈추고 망에 다른 신원의 서버 C 만 있다 | C 의 요청 기록에 이 워커의 `Authorization` 헤더가 0건이고 워커는 옮기지 않는다 | unit + e2e(찾기 대역) | PR2 |
| HO34 | 고정 URL 짝지은 워커, A 가 멈추고 증명하는 서버가 없다 | 상태 파일의 `reason` 이 오늘과 같은 `hello_no_answer` 이고 `discovery_none` 으로 바뀌지 않는다 | unit | PR2 |
| HO35 | 짝짓지 않은 토큰 워커(고정 URL) · Rust 워커 설정 · 루프백 고정 URL 의 짝지은 워커, A 가 멈춘다 | 다섯 번 넘게 실패해도 mDNS 질의 · hello 가 0번이다 | unit | PR2 |
| HO2 | 고정 URL 짝지은 워커, A 가 멈추고 같은 `pair.key` 를 가진 서버 둘(B · B′)이 증명한다 | 옮기지 않고 로그에 `several servers prove this worker's identity` 줄이 있다 | unit | PR2 |
| HO30 | 짝지은 워커가 붙은 서버를 평범하게 재시작한다(교체 없음) | 워커 로그에 `server moved` 줄이 0이고 같은 서버에 다시 등록한다 | e2e | PR2 |
| HO36 | 짝지은 클라이언트, `client.toml` 의 `server` 가 루프백 아닌 고정 A. A 가 멈추고 B 가 증명한다. `rcm run` | 잡이 B 에 만들어지고 stderr 에 `server moved: <A> → <B> — set server = "<B>" in client.toml` 이 있다 | e2e(프로세스 안 클라이언트, `_paired_candidates` 대역) | PR2 |
| HO7 | 짝지은 클라이언트가 A 에서 `rcm wait --job N` 중, A 를 멈추고 N 을 가진 같은 신원 B 를 띄운다(B 의 N 은 같은 `preset` · `created_at`) | 종료 코드가 B 에서 끝난 N 의 실제 코드(0 또는 1)이고 3 이 아니다 | e2e(프로세스 안 서버 둘, 찾기 대역) | PR2 |
| HO65 | 짝지은 클라이언트의 `rcm wait --job N` 중 A 가 30초 동안 503 `handed_over` 로 답하다 닫히고, B 는 첫 실패 40초 뒤에야 찾기에 보인다 | 종료 코드가 B 에서 끝난 N 의 실제 코드이고 3 이 아니다 | unit(시계 · 찾기 대역) | PR2 |
| HO37 | HO7 과 같지만 B 의 N 은 `created_at` 이 다른 잡(백업 뒤 번호 재사용) | 종료 3 이고 stderr 에 `is not the job this command was waiting for` 가 있다 | unit(클라이언트 대역) | PR2 |
| HO38 | 짝지은 클라이언트가 `rcm wait` 중 A 가 멈추고 60초 동안 아무도 증명하지 않는다 | 60초 뒤 종료 3 이고 1 이 아니다 | unit(시계 대역) | PR2 |
| HO15 | B 에 A 의 백업(DB + `pair.key`)을 `--reuse-data-dir` 로 복원해 띄웠다. W3 는 백업 뒤에 짝지어진 워커 | W3 는 종료하지 않고 `rcm worker --check` 의 `worker state` 에 `(not proved by the coordinator)` 가 있다 | e2e | PR2 |
| HO24 | `POST /api/handover` 를 client · worker · 토큰 없음 · Basic 읽기 인증으로 부른다 | 각각 401 또는 403 이고 `GET /api/handover`(admin)의 상태가 `null` 이다 | e2e(HTTP) | PR3 |
| HO39 | 상태 `draining` 인 A 에 `rcm run` | 종료 2 이고 A 의 잡 수가 그대로다 | e2e | PR3 |
| HO41 | `draining` 인 A 에 queued 잡 셋, 원격 워커와 로컬 레인이 있다 | 10초 동안 어느 잡도 `running` 이 되지 않는다(claim 이 빈 답) | e2e | PR3 |
| HO40 | `draining` 이 시작될 때 원격 워커에서 도는 잡 하나 | 그 잡이 `succeeded`(또는 실제 결과)로 닫히고 `lost` 가 아니다 | e2e | PR3 |
| HO42 | `draining` 인 A 에 도는 잡이 하나 있다 | 그 잡이 끝나기 전 `GET /api/handover` 는 `draining`, 끝난 뒤 첫 `GET` 은 `sealed` 다 | unit(store) + e2e | PR3 |
| HO80 | `draining` 인 A, 도는 잡은 0 이지만 끝난 잡 하나의 산출물 묶음 행이 `uploading` 이다 | `GET /api/handover` 가 `draining` 이고, 그 묶음이 `ready` 가 된 뒤 첫 `GET` 이 `sealed` 다 | unit(store) | PR3 |
| HO43 | `draining` 인 A, 교체 전에는 일시정지가 아니었다. 120초 동안 `GET /api/handover` 가 없다 | 상태가 `null` 이 되고 `paused` 가 `null` 이며 `POST /jobs` 가 다시 받아들여진다 | unit(시계 대역) | PR3 |
| HO44 | `sealed` 인 A 에 `DELETE /api/handover` | `POST /jobs` 가 받아들여지고 queued 잡이 다시 claim 된다 | e2e | PR3 |
| HO9 | `POST /api/handover` 둘이 같은 순간에 온다(다른 대상 둘) | 하나만 2xx 이고 다른 하나는 409 `handover_active` 다 | unit(장벽으로 동시 실행) | PR3 |
| HO64 | `sealed` 인 A 에서 점검 스위퍼 `sweep_checks` 가 한 회차 돌고 `Store.create_job` 을 직접 한 번 부른다 | A 의 `jobs` 행 수가 봉인 사본의 행 수와 같다 | unit(store) | PR3 |
| HO49 | 봉인 사본을 쓰다가 `ENOSPC` 가 난다 | 상태가 `null` 이고 A 가 `POST /jobs` 를 받으며 `<data_dir>/handover/` 에 사본이 남지 않는다 | unit(쓰기 오류 주입) | PR3 |
| HO68 | `sealed` 인 A 에 대기 잡 둘: 통째 업로드(`tree.tar.gz`) 하나와 캐시 업로드(`manifest.json` + 블롭) 하나 | `GET /api/handover/bundle` 의 tar 에 두 잡의 `jobs/<id>/tree.tar.gz` · `jobs/<id>/manifest.json` 과 그 manifest 가 가리키는 `blobs/` 파일이 모두 있고 sha256 이 A 의 파일과 같다 | unit(HTTP) | PR3 |
| HO69 | `sealed` 인 A 에 끝난 잡 셋: 묶음 `ready` 만료 전 하나 · `ready` 만료 지남 하나 · `empty` 하나 | 꾸러미에 첫 잡의 `artifacts/<id>/bundle.tar` 만 있고 나머지 둘의 `artifacts/` 는 없다 | unit(HTTP) | PR3 |
| HO66 | `pair.key` · admin 토큰 · 대상 `pair_secret` 이 알려진 센티널인 A 에 `GET /api/handover/plan` 과 `GET /api/handover/bundle` | 두 응답 바이트와 A 의 서버 로그 어디에도 센티널의 원바이트 · hex · base64 가 없다 | unit(HTTP) | PR3 |
| HO45 | `seal_box` 로 만든 상자의 꼬리표 한 바이트를 바꿔 `open_box` | 예외가 나고 평문을 돌려주지 않는다 | unit | PR3 |
| HO46 | `sealed` 인 A 에 맞는 증명으로 `POST /api/handover/confirm` | 응답이 `retired` 이고, 30초 유예가 끝난 뒤 A 의 포트에 연결이 거절된다 | e2e | PR3 |
| HO47 | 리스가 지난 뒤 맞는 증명으로 `confirm` | 409 이고 `handed-over.json` 이 없다 | unit(시계 대역) | PR3 |
| HO1 | 은퇴한 A(`handed-over.json` 있음)의 `rcm serve` 를 다시 시작한다 | `rcm serve` 가 종료 0 으로 끝나고 그 포트를 잡지 않는다 | unit(`cmd_serve` + `handed-over.json` 고정물) + e2e | PR3 |
| HO71 | 은퇴한 A 에서 사람이 `handed-over.json` 을 지우고 `rcm serve`, B 는 live 가 된 적 없다 | A 가 뜨고 `POST /jobs` 를 받아들인다 | unit + e2e | PR3 |
| HO48 | `advertise = true` 인 A 를 시작하는데 같은 `pair.key` 와 짝 토큰의 서버 B 가 이미 증명한다(교체 없음) | `rcm serve` 가 종료 2 이고 stderr 에 `proves this server's identity` 가 있다 | unit(`serve(search=…)` · hello 대역, 응답기 시작 전에 끝남) | PR3 |
| HO77 | 광고하지 않는 서버(루프백 bind, `advertise` 안 적음)에 짝 토큰이 있고 `rcm serve` | `search` 대역이 한 번도 불리지 않고 기동 로그의 `identity` 단계가 `skipped: advertise off` 다 | unit | PR3 |
| HO60 | `draining` 인 A 의 `data_dir` 로 `rcm token add x` · `rcm token revoke y` | 둘 다 종료 2 이고 `tokens` 행 수가 그대로다 | unit | PR3 |
| HO51 | A 의 실제 봉인으로 만든 꾸러미를 받아 B 가 대기(`handover-in.json` 있음)로 떴다 | B 의 `POST /jobs` 가 409 `handing_over` 다 | e2e | PR3 |
| HO52 | HO51 과 같은 대기 B | B 의 mDNS 응답기가 시작되지 않는다(`advertise` 상태가 꺼짐) | unit | PR3 |
| HO53 | 대기 B 에 틀린 `retired_proof` 로 `POST /api/handover/live` | 403 `handover_bad_proof` 이고 B 의 `handover.state` 가 `pending` 그대로다 | unit | PR3 |
| HO14 | A 가 꺼져 있다. B 에서 `rcm become-coordinator` | 종료 1, stderr 가 «When the coordinator is gone» 를 가리키고 B 에 `server.toml` · `data_dir` 이 생기지 않는다 | unit + e2e | PR4 |
| HO16 | B 의 rcm 버전 문자열이 A 와 다르다 | 종료 1 이고 A 의 `GET /api/handover` 상태가 `null`(얼리지 않았다) | unit | PR4 |
| HO55 | A 의 `now` 가 B 의 시각과 3601초 다르다 | 종료 1 이고 A 의 상태가 `null` 이다 | unit(시계 대역) | PR4 |
| HO56 | A 의 프리셋 하나가 B 에 없는 절대 경로 스크립트를 argv[0] 로 쓴다 | 확인 질문 전에 그 경로가 출력에 적힌다 | unit | PR4 |
| HO62 | Windows 에서 `rcm become-coordinator` | 종료 2, 거절 한 줄, A 의 상태 `null`, B 에 파일 0 | unit(platform 대역) | PR4 |
| HO59 | `draining` 동안 `rcm become-coordinator` 에 SIGINT | 종료 130 이고 A 의 상태가 `null` 이 된다 | unit + e2e | PR4 |
| HO67 | 꾸러미의 `key_box` 꼬리표를 한 바이트 바꿨다 | 종료 1 이고 B 에 `pair.key` 가 없다 | unit | PR4 |
| HO58 | B 에서 꾸러미를 받다가 `ENOSPC` | 종료 1, A 의 상태 `null`(취소됨), B 에 `pair.key` 가 없다 | unit(쓰기 오류 주입) | PR4 |
| HO11 | `pair.key` 를 B 에 쓰는 단계에서 `os.link` 실패를 주입한다 | 종료 1 이고 A 에 `handed-over.json` 이 없다 | unit | PR4 |
| HO72 | `place` 에서 `handover-in.json` 과 DB 를 놓은 뒤 `pair.key` 전에 명령 프로세스를 죽이고 같은 명령을 다시 친다 | 다시 친 명령이 `check` 에서 거절되지 않고 종료 0 으로 끝나며 B 가 메인이다 | unit(단계 오류 주입) | PR4 |
| HO73 | `fetch` · `place` · `services` · `wait_pending` 이 모두 합쳐 300초 걸린다(시계 대역) | `commit` 때 A 의 상태가 `sealed` 이고 명령이 종료 0 이다 | unit(시계 대역) | PR4 |
| HO74 | `commit` 의 `confirm` 이 409 `no_handover` 로 답한다 | 종료 1 이고 B 의 `data_dir` 이 `<data_dir>.failed-<id>` 로 옮겨져 있다 | unit | PR4 |
| HO61 | 교체가 끝난 B | `<data_dir>/pair.key` 가 보통 파일 · 0600 · 32바이트이고 바이트가 A 의 것과 같다 | e2e | PR4 |
| HO13 | 교체 한 번(`pair.key` · 토큰 · `pair_secret` 은 알려진 센티널) | stdout · stderr · 서버 로그 · 응답 · 상태 파일 · 임시 파일 · 꾸러미의 `handover.json` 어디에도 센티널의 원바이트 · hex · base64 가 없다 | unit(출력 수집) + e2e | PR4 |
| HO50 | B 의 서버가 뜨지 못한다(포트를 다른 프로세스가 잡음) | 종료 1, A 가 다시 `POST /jobs` 를 받고 B 의 `data_dir` 이 `<data_dir>.failed-<id>` 로 옮겨져 있다 | unit(서비스 대역) + e2e | PR4 |
| HO8 | `check`~`live` 의 단계 경계마다(`place` 의 하위 단계 포함, 단 HO63 의 자리는 뺀다) 명령 프로세스를 죽이고 A 가 살아 있는 채로 같은 명령을 다시 친다 | 다시 친 뒤 (A 가 메인이고 B 에 서버 파일 없음) 또는 (B 가 메인이고 A 에 `handed-over.json`) 둘 중 정확히 하나다 | unit(단계 오류 주입) | PR4 |
| HO63 | `confirm` 을 보낸 뒤 답을 저장하기 전에 명령 프로세스를 죽이고, A 가 유예를 마치고 닫힌 뒤 같은 명령을 다시 친다 | 종료 3 이고 stderr 에 `--old-main-gone` 이 있으며 B 의 `handover.state` 가 `pending` 이다 | unit(단계 오류 주입 · A 대역) | PR4 |
| HO54 | 대기 B 에서 비TTY 로 `rcm become-coordinator --old-main-gone`(`--yes` 없음) | 종료 2 이고 B 의 `handover.state` 가 `pending` 그대로다 | unit | PR4 |
| HO57 | 교체 전 A 가 admin 이 건 일시정지 상태였다 / 아니었다 | 끝난 B 의 `paused` 가 앞 경우 그 사람의 정지 그대로, 뒤 경우 `null` 이다 | e2e | PR4 |
| HO3 | A 에 queued 잡(우선순위 셋 · supersede 한 쌍 · 대기 중 취소 하나)이 있다. 교체 | B 의 `rcm jobs --json` 의 (번호 · state · preset · inputs · priority · requester · 순서)가 A 에서 시작 직전에 찍은 것과 같다 | e2e | PR4 |
| HO78 | A 에 대기 `tree` 잡 둘(통째 업로드 하나 · 캐시 업로드 하나)이 있다. 교체 뒤 B 에 원격 워커가 붙는다 | 두 잡이 B 에서 `succeeded` 로 끝난다 | e2e | PR4 |
| HO4 | 교체 전 마지막 잡 번호가 N, 끝난 잡 M 의 로그가 있다. 교체 뒤 B 에 새 잡 | 새 잡 번호 > N 이고 `GET /jobs/M/log` 의 바이트가 교체 전과 같다 | e2e | PR4 |
| HO79 | 교체 전 끝난 잡 M 의 산출물 묶음이 `ready` 다 | 교체 뒤 B 의 `GET /jobs/M/artifacts/archive` 바이트의 sha256 이 교체 전 A 의 것과 같다 | e2e | PR4 |
| HO70 | 교체 전 A 의 보관함에 보관 항목 둘이 있다. 교체 뒤 B 에서 keep 잡 하나가 끝나 묶음이 `ready` 가 된다 | 그 잡의 보관 행이 B 에서 `pending` 으로 선다(보관함이 `unavailable` 이 아니다) | e2e | PR4 |
| HO5 | 교체를 시작할 때 원격 워커에서 잡 R 이 돈다 | R 은 실제 결과로 닫히고, 교체 뒤 B 에서 `rcm wait --job R` 이 그 결과의 코드로 끝난다 | e2e | PR4 |
| HO6 | 교체 전 A 에 `irreversible` 그룹 홀드가 열려 있다 | B 에서 같은 그룹 대기 잡의 reason 이 `needs_action` · `irreversible_hold` 이고 `rcm release-hold N` 뒤에만 claim 된다 | e2e | PR4 |
| HO10 | 교체 전 짝지은 `server = "auto"` 워커 W | 교체 뒤 다시 짝짓지 않고 W 의 상태 파일이 `server_identity=verified` · `registration=registered` 다 | e2e(프로세스 안 `RemoteWorker(discover=…)`) | PR4 |
| HO12 | 교체 전 모든 토큰(admin · client · worker · 짝 · 폐기)의 원문으로 A 에 `GET /api/whoami` 표를 만든다 | 교체 뒤 B 에 같은 원문으로 만든 표가 (이름 → HTTP 상태 · kind) 모두 같다 | e2e | PR4 |
| HO27 | 짝짓지 않은 클라이언트가 교체 뒤 옛 주소(A)로 `rcm run` | 종료 2 이고 A · B 어느 DB 에도 잡이 생기지 않는다 | e2e | PR4 |
| HO28 | B 는 교체 전 `b-w` 라는 이름의 원격 워커였다 | 교체 뒤 B 의 `/api/machines` 에 `b-w` 원격 행이 없고, 서비스 대역에 B 의 워커 라벨 bootout(또는 disable)이 기록돼 있다 | unit(서비스 대역) + e2e | PR4 |
| HO29 | A 의 `server.toml`(include 하나 · `public_url` · `shelf_dir` · `local_only` · `irreversible` 프리셋 포함) | B 의 `rcm check --config` 프리셋 이름과 `local_only` · `irreversible` · `concurrency_group` · `placement` 값이 A 와 같고 `public_url` · `shelf_dir` 키가 없다 | unit(설정 다시 쓰기) + e2e | PR4 |

Excluded (rare): 사람이 `rcm pair` 창을 연 채로 교체가 시작됨 · ① · reports searched (`pair window`), 0 hits — 그 창의 교환은 쓰기 관문의 409 로 끝나고, 새 메인에서 다시 열면 된다.

Excluded (rare): 서브 셋 이상이 같은 순간 교체를 시작함 · ① · reports searched (`handover`), 0 hits — 시작은 한 잠금 안이라 HO9 의 「하나만」과 같은 벽이다.

Excluded (rare): 호스트 이름이 같은 두 컴퓨터의 mDNS 인스턴스 이름 충돌이 교체와 겹침 · ① · reports searched (`instance name`), 0 hits.

Excluded (rare): 사람이 B 가 live 인데도 A 의 `handed-over.json` 을 지움 · ① · reports searched (`handed-over`), 0 hits — 문서가 먼저 확인하라고 적고, B 가 광고하면 HO71 의 같은 신원 검사가 막는다.

Live lane cut (limit): 없음. 2판에는 live lane 행이 없다(1판의 HO1 · HO7 은 pytest 로 옮김, r1-b #5).

### 7.2 더할 변이(`scripts/mutcheck.py`)

| 이름 | 바꾸는 것 | 빨개질 행 |
|---|---|---|
| `m9-search-error-read-as-none` | `search_servers` 가 송신 실패 때 `error=None` | HO20 |
| `m9-setup-second-search-skipped` | 쓰기 직전 다시 찾기를 지움 | HO22 |
| `m9-proposal-bind-tailscale` | 제안 경로에서 `prefer_lan` 을 무시 | HO31 |
| `m9-wsl-proposes-coordinator` | `first_role_proposal` 이 `in_wsl` 을 무시 | HO75 |
| `m9-fixed-url-moves-without-proof` | 고정 URL 갈래에서 hello `ok` 확인을 지움 | HO33 |
| `m9-fixed-url-overwrites-state` | 고정 URL 실패 때 `_pair_discovery_failed` 를 부름 | HO34 |
| `m9-loopback-url-follows` | 루프백 고정 URL 도 `discover` 를 받음 | HO35 |
| `m9-wait-moved-job-not-compared` | `rcm wait` 의 `preset` · `created_at` 비교를 지움 | HO37 |
| `m9-wait-rediscovers-once` | `rcm wait` 가 창의 첫 실패에서만 찾음 | HO65 |
| `m9-handover-gate-skipped` | `_route` 의 관문을 지움 | HO39 · HO51 |
| `m9-handover-no-pause` | 시작 때 `paused` 행을 걸지 않음 | HO41 |
| `m9-handover-seal-with-running` | 봉인 조건에서 도는 잡 수를 빼먹음 | HO42 |
| `m9-seal-with-uploading-bundle` | 봉인 조건에서 수집 · 업로드 중 묶음 수를 빼먹음 | HO80 |
| `m9-copy-before-seal` | 봉인에서 사본을 `sealed` 커밋 전에 뜸 | HO51 |
| `m9-store-allows-job-after-seal` | 스토어 관문을 지움 | HO64 |
| `m9-queued-inputs-not-bundled` | 꾸러미에서 대기 잡 입력을 뺌 | HO68 |
| `m9-artifacts-not-bundled` | 꾸러미에서 묶음을 뺌 | HO69 |
| `m9-handover-lease-not-restoring-pause` | 만료 때 `prior_paused` 를 되돌리지 않음 | HO43 |
| `m9-confirm-after-expiry` | 확인이 만료 판정 밖에서 일어남 | HO47 |
| `m9-retired-start-binds-port` | 은퇴 확인을 포트 뒤로 옮김 | HO1 |
| `m9-undo-keeps-retired-row` | 표식이 지워진 A 가 `retired` 행을 지우지 않음 | HO71 |
| `m9-identity-check-skipped` | 같은 신원 시작 검사를 지움 | HO48 |
| `m9-identity-check-ignores-advertise` | 광고 꺼진 서버도 검사 | HO77 |
| `m9-token-cmd-during-handover` | `cmd_token` 의 교체 확인을 지움 | HO60 |
| `m9-live-without-retired-proof` | live 의 증명 검증을 지움 | HO53 |
| `m9-key-box-tag-not-checked` | `open_box` 가 꼬리표를 보지 않음 | HO45 |
| `m9-handing-over-exits-3` | `_REFUSED_CODES` 에서 `handing_over` 를 뺌 | HO39 |
| `m9-lease-keeper-stops-at-fetch` | 리스 지킴이가 `fetch` 에서 멈춤 | HO73 |
| `m9-place-marker-last` | `place` 에서 `handover-in.json` 을 마지막에 씀 | HO72 |

## 8. 개인정보 점검

1.0.0 은 `main` 으로 가므로 아래를 지킨다.

- 시험, 문서, 예시에 운영의 기기 · 프로젝트 · 프리셋 이름을 쓰지 않는다. `build-01` · `linux-01` · 「다른 프로젝트」를 쓴다. 이미 레포에 있는 `rcm-ci` · `linux-checks` 는 써도 된다.
- 키, 토큰, `pair_secret` 은 시험에서 센티널 값으로 쓴다(HO13 · HO66). 엔트로피가 높은 문자열 리터럴은 쪼갠다(gitleaks, AGENTS.md 「Traps」).
- 끝 화면과 오류 문장에는 비밀 값이 없다(HO13). 주소와 호스트 이름은 사람이 준 것만 찍는다.
- main PR 전의 점검은 메인 세션이 레포 밖의 패턴 파일로 한다(오너 메모리 「main PR 전 개인정보 점검」).

## 9. 위험

| 위험 | 막는 것 |
|---|---|
| 두 대가 같은 순간 처음 설치해 메인이 둘 | 쓰기 직전 다시 찾기(584)가 몇 초~몇 분 창을 줄인다. 그래도 둘이면 신원이 서로 달라 짝지은 기기는 섞이지 않는다. 문서에 「하나를 `become-coordinator` 로 정리」. 자동 선출 없음 |
| 찾기가 막힌 컴퓨터가 메인이 됨 | 막힘이면 기본 답이 없다(582). 사람이 직접 고르면 그 사람의 결정이다 |
| 보이지 않는 메인(광고 끔 · Tailscale · 다른 서브넷 · VPN · WSL2 NAT)이 있는데 둘째 메인 | 제안 줄의 경우 안내(HO21). WSL 은 제안 없음(HO75). 기계로는 알 수 없다 |
| 교체 중 A 가 얼어 있는 시간이 김(긴 잡 · 큰 DB · 큰 입력 · 묶음 최대 10 GiB) | 사람이 Ctrl-C 로 취소하면 A 가 그대로 메인. 확인 화면이 바이트를 보인다. 운영 DB · 로그 · 묶음 크기는 `—`(F39) → 메인 세션이 잰다 |
| 6~10 단계가 길어 리스가 끊김 | 리스 지킴이(HO73). 끊겼으면 `confirm` 의 409 로 알고 되돌린다(HO74) |
| 메인 0대 구간에 끊김 | 커밋 지점 하나(`handed-over.json`) + 증명 + 다시 치기 표(HO8). `confirm` 뒤 답 저장 전 + A 닫힘이면 종료 3(HO63) 과 `--old-main-gone` |
| B 를 영영 잃음(A 의 은퇴 ① 뒤) | A 의 `handed-over.json` 을 지우는 되돌아가는 길(HO71) |
| 봉인 뒤 A 에 생긴 잡이 사라짐 | 스토어 관문 · 스위퍼 건너뛰기(HO64) |
| 교체 없이 죽은 메인이 돌아와 같은 잡이 두 번 돎 | 같은 신원 시작 검사(598). **광고하는 서버만**, 같은 망 · 찾기가 될 때만. Tailscale 만 · `advertise = false` · launchd 의 Local Network 거부면 검사하지 않거나 못 한다(로그 한 줄) → 문서 |
| 키 유출 | 상자는 B 의 K 로만 열린다. **짝지은 기기 하나의 K + admin 토큰이 둘 다 새면 서버 신원을 받을 수 있다(⛔ Q6)** — 문서에 적는다. 로그 · 출력에 없음(HO13 · HO66) |
| 보관 항목을 B 에서 잃음 | A 에 그대로 남는다(지우지 않음). 확인 · 끝 화면이 수를 말한다. B 에서는 `failed (missing)`. ⛔ Q5 (b) 면 옮긴다 |
| Rust 워커가 서버가 내주는 바이너리를 못 받음 | 끝 화면 안내(`worker_binaries_dir`) |
| B 에 프리셋이 쓰는 스크립트 · 도구 · 비밀이 없음 | 확인 전 목록(HO56) · `rcm doctor` · 릴리스 쓰기는 409 `setup_incomplete` |
| Rust 워커 · 짝짓지 않은 기기가 옛 주소에 남음 | 끝 화면 안내. 그 기기들은 일을 받지 않을 뿐 다른 서버에 토큰을 보내지 않는다 |
| 시험이 운영(8787, launchd)에 닿음 | conftest `_no_lan_query` · 루프백 고정 URL 은 따라가지 않음 · 광고 안 하는 서버는 같은 신원 검사 안 함. 서비스는 `World` 대역. 시험 서버는 루프백 bind · 8790 이상 또는 0 · `/tmp` 밖 `data_dir`. `become-coordinator` 는 `production_refusal` 로 운영 자리를 거절 · 가드 훅에 명령 추가(PR4) |
| M8 · M5z 와 같은 파일을 동시에 고침 | §5 머지 순서. 서비스 등록 함수는 먼저 머지한 쪽 것을 쓴다 |

## 10. 요청서에 돌려줄 것

돌려줄 것은 없다. 이 명세의 출처는 다른 프로젝트의 요청서가 아니다.

## 11. 결정 표

「오너 확인」 칸의 `⛔` 는 오너가 답해야 머지할 수 있는 결정이다. 「추천」은 명세가 머지되면 그대로 승인되는 결정이다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 580 | 범위 | M9 는 요구 2 의 둘(첫 설치 판정 · 교체)과 교체 뒤 따라가기 · 같은 신원 시작 검사. 웹 화면 · 죽은 메인 승격 명령 · 옛 메인 자동 서브 전환 · 비밀 옮기기는 하지 않는다 | 추천 | 요청에 없음(따라가기 · 시작 검사) |
| 581 | 첫 설치는 제안 | 대화형 `rcm setup`(역할 없음)만 찾고 기본 답을 내민다. Enter 로 받는다. 막힘 · WSL 이면 기본 답 없음. `--role` 을 주거나 묻지 않는 실행은 찾지 않는다. 버린 안: 0대면 묻지 않고 메인 | ⛔ Q1 | **다름**: 「된다」→「제안 · 받는다」. **뒤집음**: M5w 「질문 문장 그대로」(`docs/m5w-workplan.md:96`) |
| 582 | 막힘 ≠ 0대 | 새 `mdns.search_servers` 가 errno 를 돌려준다(`search_knocks` 규칙). 막힘이면 기본 답 없음. `discover()` 는 그대로(LF28). 시험은 conftest `_no_lan_query` 로 진짜 질의 소켓을 못 연다 | 추천 | — |
| 583 | 제안 경로의 bind | LAN 주소 + 광고 켬이 기본. Tailscale 은 목록에 경고와 함께. `--role` 경로는 그대로 | 추천 | **좁힘**: 결정 241 의 Tailscale 추천(이 경로만) |
| 584 | 동시 첫 설치 | 쓰기 직전 한 번 더 찾고 메인이 보이면 쓰지 않고 종료 1. 자동 선출 · 자동 강등 없음 | 추천 | — |
| 585 | Windows | 메인을 제안하지 않는다(0대여도 `worker`), 교체 대상이 되지 않는다(종료 2) | 추천 | — (결정 448 그대로) |
| 586 | 교체를 시작하는 곳 | 새 메인이 될 기기에서 `rcm become-coordinator` + 옛 메인의 admin 토큰(TTY 또는 `RCM_TOKEN`). B 가 A 에서 당긴다(404). 대상은 짝지은 기기. 버린 안: 웹 단추(워커 프로토콜이 바뀜) · A 에서 시작(A 가 B 로 연결) · 파일을 사람이 옮김 | ⛔ Q2 | — |
| 587 | 교체 상태 | `server_state.handover`: `draining` → `sealed` → `retired`(A), `pending`(B). 봉인은 `sealed` 커밋 뒤 사본. 취소 · 120초 리스 만료, B 의 명령이 `start`~`commit` 동안 리스 지킴이로 갱신. DB 판 그대로 | 추천 | — |
| 588 | 쓰기 관문 | `_route` 앞의 허용 목록, 밖은 409 `handing_over`. 스토어 관문(`sealed` · `pending` 이면 잡 행을 넣지 않음)과 점검 스위퍼 건너뜀. `rcm run` 은 2. `rcm token` 은 따로 거절(2) | 추천 | — |
| 589 | 도는 잡 · 묶음 | 도는 잡과 수집 · 업로드 중 묶음이 끝나기를 기다린다(상한 없음, Ctrl-C · 신호로 취소). `lost` 로 닫지 않는다 | 추천 | — |
| 590 | 키 운반 · 신뢰 모델 | 대상 기기의 `pair_secret` K 로 HMAC-SHA256 키 흐름 + 꼬리표 상자. 짝지은 기기 하나의 K + admin 토큰으로 서버 신원 키를 받을 수 있게 되는 것을 받아들이고 문서에 적는다. 평문 · 사람 운반 · 코드 + scrypt 는 버림 | ⛔ Q6 | **좁힘**: 결정 289 — 교체 명령만 키를 옮긴다. **바꿈**: M5t-c 신원 모델 「K 에서 `pair.key` 를 알 수 없다」(`core/pairing.py:102-104`) |
| 591 | 커밋 지점 · 대기 · 정지 상태 | A 의 `handed-over.json`(증명 확인 뒤)이 커밋 지점. B 는 `handover-in.json`(먼저 씀) + 사본의 `sealed` 행으로 대기를 알고 A 의 은퇴 증명(또는 `--old-main-gone`)으로 live. `confirm` 보냄 · 받은 증명을 파일에 적어 다시 치기 표로 이어 간다. live 때 교체가 건 정지만 풀린다 | 추천 | — |
| 592 | 은퇴한 옛 메인 | goodbye · 30초 유예(`GET /api/handover` 가 증명을 싣는다) · 종료 0. 다시 시작하면 포트를 잡기 전에 종료 0 과 안내. 사람이 `handed-over.json` 을 지우면 되돌아가는 길(행 삭제 · 정지 복원 · 같은 신원 검사). 서브로 다시 붙이는 것은 사람이(결정 280 그대로) | 추천 | 요청에 없음(옛 메인의 운명) |
| 593 | 옮기는 것 | 옮김: DB · 잡 로그 · 대기 · 예약 잡의 입력(`tree.tar.gz` · `manifest.json` · 그 블롭) · `ready` 이고 만료 전인 산출물 묶음 · `pair.key` · `server.toml` · 설정 폴더 안 include. 안 옮김: 보관함 파일(B 는 새 보관함, 옛 보관 행은 `failed(missing)`) · 워크스페이스 · 미러 · 워커 바이너리 · 릴리스 비밀 폴더 · `token_file` · 폴더 밖 include. A 쪽은 지우지 않음. `public_url` · `shelf_dir` · `worker_binaries_dir` 는 지우고 알린다 | ⛔ Q5 | — |
| 594 | 시작 전 거절 | 버전 문자열이 다름 · 시계 차 > 3600초 · Windows · 짝짓지 않음 · 서버 설정이 이미 있음(이어 하기 제외) · 운영 자리 · 디스크 부족(입력 · 묶음 포함 × 2). 없는 절대 경로는 막지 않고 적는다 | 추천 | — |
| 595 | B 의 서비스 | 워커 서비스를 내리고 서버 서비스를 올린다. `--no-service` 면 명령을 찍고 기다린다. 실패하면 한 곳에 정의한 되돌림 | 추천 | **뒤집음**: 결정 241 「등록 · 시작 안 함」(이 명령에서만) |
| 596 | 따라가기 | 짝지은 Python 워커 · 클라이언트는 루프백이 아닌 고정 URL 이어도 상태 0 연속 5번 뒤 같은 신원을 증명하는 서버가 정확히 하나면 옮긴다. 설정 파일은 안 고친다. 상태 파일은 옮길 때만 바뀐다. Rust · 짝짓지 않은 기기 · 루프백 주소는 그대로 | ⛔ Q3 | 요청에 없음. **뒤집음**: `docs/configuration.md:1518` 「never looked up」 · 결정 285 「조용한 재발견 없음」(짝지은 Python 만) |
| 597 | `rcm wait` 와 옮긴 서버 | 60초 창 안에서 실패한 폴링마다 다시 찾는다. 마지막으로 본 잡과 `preset` · `created_at` 이 같을 때만 옮겨서 기다린다. 다르면 3 | 추천 | — |
| 598 | 같은 신원 시작 검사 | 광고하는 `rcm serve` 가 광고 전에 같은 신원을 증명하는 다른 서버를 찾으면 종료 2. 막히면 로그 한 줄 뒤 시작. 광고 안 함 · 짝 토큰 0 · 대기 B 는 건너뜀 | ⛔ Q4 | 요청에 없음. **좁힘 + 강제**: 결정 289 |
| 599 | 레인 | PR1 short · PR2 full · PR3 full · PR4 full(§5 의 이유) | ⛔ 레인 | — |

### 11.1 오너에게 물을 것

질문은 여섯이고 레인이 하나 더 있다. 괄호 안은 그 질문이 걸린 결정 번호다.

**Q1(581).** 같은 망에 메인이 안 보이는 첫 설치에서 무엇을 하나.

- (a) 이 컴퓨터를 메인으로 제안하고 사람이 Enter 로 받는다. 찾기가 막혔거나 WSL 안이면 제안하지 않는다. 추천이다.
- (b) 묻지 않고 바로 메인이 된다.
- (c) 제안도 하지 않고 지금처럼 고르게 한다.
- 바뀌는 것: (b) 는 막힘 · 보이지 않는 메인 · 동시 설치 · WSL2 NAT 때 메인이 둘이 된다.

**Q2(586).** 교체는 어디서 시작하나.

- (a) 메인이 될 서브에서 명령 하나와 지금 메인의 관리자 토큰으로 시작한다. 추천이다.
- (b) 지금 메인의 웹 화면 단추로 시작한다. 워커 프로토콜이 바뀌고 서버가 기기에 알려야 한다. 결정 404 를 뒤집는다.
- (c) 둘 다.

**Q3(596).** 주소를 고정해 둔 서브와 클라이언트도 새 메인을 따라가나. 고정 주소는 `rcm setup --pair` 가 쓰는 기본이다.

- (a) 짝지은 Python 워커와 클라이언트는 옛 주소가 다섯 번 연달아 닿지 않으면 같은 신원을 증명하는 메인으로 옮긴다. 루프백 주소(`127.0.0.1` 등)로 적은 기기는 따라가지 않는다. 추천이다. 문서의 「고정 주소는 찾지 않는다」를 바꾼다.
- (b) 따라가지 않고 끝 화면이 기기마다 바꿀 명령을 알려 준다.
- (c) 설정 키로 켠 기기만 따라간다.

**Q4(598 · 580).** 메인이 교체 없이 죽었을 때 무엇을 하나.

- (a) 새 명령은 만들지 않고 문서의 백업 복원 길과 새로 시작하는 길을 쓴다. 이 길은 새 절 «When the coordinator is gone» 에 적는다. 광고하는 서버는 같은 신원 서버가 이미 망에 있으면 시작을 거절한다. 추천이다.
- (b) (a) 에서 시작 거절을 빼고 문서만 둔다.
- (c) `rcm become-coordinator --from-backup` 같은 승격 명령도 만든다. 범위가 커진다.

**Q5(593).** 무엇을 옮기나.

- (a) 큐와 잡 기록(DB), 잡 로그, 대기 잡의 입력, 받을 수 있는 산출물(서버 전체 최대 10 GiB), 서버 신원, 서버 설정을 옮긴다. 보관함 파일, 캐시, 릴리스 비밀, 저장소 자격은 옮기지 않는다. 옛 보관 항목은 옛 메인에 남고 새 메인에서는 「없음」으로 보인다. 추천이다.
- (b) (a) 에 보관함을 더한다. 보관함은 최대 50 GiB 이고 그만큼 옛 메인이 오래 얼어 있다.
- (c) (a) 에 릴리스 비밀 폴더를 더한다. 상자로 잠가서 옮긴다.

**Q6(590).** 교체가 서버의 신원 키를 새 메인에 보내는 조건은 무엇인가. 2판에서 새로 묻는다.

- (a) 대상 기기의 짝짓기 비밀(K)과 지금 메인의 관리자 토큰이 있으면 보낸다. 그래서 짝지은 기기 하나가 털리고 관리자 토큰도 엿보이면 서버 신원을 빼앗길 수 있다. 관리자 토큰은 평문 HTTP 로 다닌다. 이 사실을 문서에 적는다. 추천이다.
- (b) (a) 에 더해 지금 메인에서 사람이 연 창이 있어야 보낸다. `rcm pair` 처럼 하는 것이고 결정 280 과 같은 모양이다. 교체에 지금 메인 앞에서 하는 한 단계가 더해지고 새 명령이 하나 는다.
- (c) 교체는 키를 옮기지 않고 새 키를 만든다. 짝지은 기기가 모두 다시 짝지어야 한다. 요구 2 의 「변경」이 기기마다 손으로 하는 일이 된다.

**레인(599).** PR 마다 full 인지 short 인지 정한다. 추천은 PR1 short, PR2 · PR3 · PR4 full 이다.

## 12. 격리 반박에서 바뀐 것

### 12.1 1판: 시나리오 작성자 표에서 바꾼 행

1판에서는 시나리오 작성자의 표에서 바꾼 행을 이 절에 적었다. 「작성자 행」은 작성자가 매긴 번호다. HO1 과 HO7 행의 끝에는 2판에서 다시 바뀐 것을 덧붙였다.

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

| 지적 | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|
| r1-a #1 대기 잡의 입력(트리 · manifest · 블롭)이 꾸러미에 없어 B 에서 404 `snapshot file is missing` | HIGH | 593 이 트리 · 블롭 캐시를 옮기지 않음. HO3 은 DB 칸만 비교 | 대기 · 예약 잡의 `tree.tar.gz` · `manifest.json` · 참조 블롭을 옮긴다(F43 · F44, §4.4). 새 행 HO68(PR3 꾸러미) · HO78(PR4 B 에서 실행). 변이 `m9-queued-inputs-not-bundled` | 고침(593 · ⛔ Q5 선택지 글 고침) |
| r1-b #1 같은 지적(로컬 레인 `worker.py:642-647` 포함, Q5 선택지 글이 오해를 줌) | HIGH | 같음 | 위와 같음. Q5 (a) 글에 입력을 적었다 | 고침 |
| r1-b #2 끝난 잡의 산출물 묶음이 옮기지도 · 적지도 않음 | HIGH | `artifacts/` 언급 없음 | `ready` · 만료 전 묶음을 옮긴다. 봉인은 수집 · 업로드 중 묶음 0 일 때(F45). `plan.sizes.artifacts_bytes`. 행 HO69 · HO79 · HO80. 변이 둘 | 고침(589 · 593) |
| r1-a #2 사본은 `draining` 인데 B 는 `sealed` 행으로 대기를 안다 | MED | 봉인 = 사본 → `sealed` | 봉인 순서를 `sealed` 커밋 → 사본으로. B 는 행을 `pending` 으로 바꾼다(§4.3 「드레인과 봉인」 · §4.6). HO51 은 실제 봉인 꾸러미로, 변이 `m9-copy-before-seal` | 고침(587) |
| r1-a #3 6단계 밖(7~10)에 리스 갱신이 없고 11 의 409 `no_handover` 처리가 없다 | MED | 6단계 · `--no-service` 대기만 갱신 | 리스 지킴이 스레드(`start`~`commit`), 409 `no_handover` → 되돌림 · 종료 1. 행 HO73 · HO74 | 고침(587 · 591) |
| r1-a #4 `place` 중 끊기면 `handover-in.json` 없이 DB · `pair.key` 만 남아 다시 치기가 F11 로 거절 | MED | `handover-in.json` 을 키 · DB 뒤에 씀 | `handover-in.json` 을 먼저 쓰고 `check` 가 이어 하기로 안다. 행 HO72, 변이 `m9-place-marker-last` | 고침(591) |
| r1-a #5 ① 뒤 B 를 영영 잃으면 A 로 돌아가는 길이 없다 | MED | 없음 | 사람이 `handed-over.json` 을 지우면 A 가 행을 지우고 정지를 되돌린 뒤 같은 신원 검사(§4.6). 행 HO71, 새 절 «When the coordinator is gone» 이 적는다 | 고침(592) |
| r1-a #6 내부 잡 생성(`submit_internal_check` · `create_job`)이 관문을 우회 | MED | `_route` 관문만 | 스토어 관문(`sealed` · `pending`) + `sweep_checks` 건너뜀(F47). 행 HO64 | 고침(588) |
| r1-a #7 «When the coordinator is gone» 절이 없다 · «A fresh data_dir» 는 제목이 아니다 | MED | 없는 절을 오류 글이 가리킴 | PR4 가 새 절을 쓴다(F48, §5). §1.5 Q14 의 인용을 «Resetting the server's identity»(`:1636`) · 문단 `:1658-1660` 으로 | 고침 |
| r1-a #8 `rcm wait` 가 창의 시작에 한 번만 찾아 B(대기, 광고 안 함)를 못 본다 | MED | 창의 시작에 한 번 | 창 안의 실패한 폴링마다(§4.2 「`rcm wait`」). 행 HO65, 변이 `m9-wait-rediscovers-once` | 고침(597) |
| r1-a #9 시험이 진짜 LAN 에 닿음(`serve()` 의 찾기 · e2e 찾기 · `STARTUP_STEPS`) | MED | `World` 대역만 말함 | 같은 신원 검사는 광고할 때만 · `serve(search=…)` · `STARTUP_STEPS = 13` · 루프백 고정 URL 은 안 따라감 · conftest `_no_lan_query`. 행 HO77 · HO35 고침 | 고침(596 · 598) |
| r1-a #10 머지 순서 모순 · M5z PR1 과 겹침 · M8 확인 불가 | MED | PR3 시작이 PR1 만 | PR3 시작 = PR1 · PR2 머지. M5z PR1 과의 순서를 적음. M8 은 명세가 `origin/dev` 에 없어 메인 세션이 정한다고 적음 | 고침(§5 · §6 10번) |
| r1-a #11 신뢰 모델이 말없이 바뀜(K + admin → `pair.key`) | MED | §9 「K 없이는 못 연다」 만 | §1.3 새 행 · §4.4 · §9 · 590 을 ⛔ Q6 로 | 오너에게(⛔ Q6, POLICY) |
| r1-a #12 (a) HO57→HO58 (b) 「590 · 591」→「590 · 598」 (c) `setup.py:1849` | LOW | 어긋남 | 셋 다 고침 | 고침 |
| r1-b #3 B 의 보관함이 영영 `unavailable` | MED | 「A 에 둔다」만 | B 의 `place` 가 표식을 만든다 → 옛 행 `failed(missing)`, 새 보관 됨(F46). 확인 · 끝 화면에 수. 행 HO70 | 고침(593) |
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
| r1-b unknown 2: 옮긴 뒤 B 설정에 `worker_binaries_dir` 가 없어 Rust 워커가 Python 으로 떨어질 수 있음 | — | 언급 없음 | 끝 화면 · 확인 화면에 안내 줄(§4.4). 떨어지는 동작 자체는 코드로 확인하지 않았다(`—`) | 안내로 고침 |

## 13. 구현하며 바뀐 것

비어 있다. 승인 뒤에 메인 세션만 채운다.
