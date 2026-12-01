# M5w 작업 명세: 같은 망 기기 찾기와 웹에서 연결

> 이 문서는 M5w 의 작업 명세 3판이다. 검증자 둘이 1판(head `8acaf3ea6cf1406f9909aa3c518eead46a53f572`)을 격리 반박한 1라운드에서 HIGH 0 · MED 11 · LOW 15 가 나왔고 2판은 그 지적을 반영했다. 3판은 2판(head `24dcd2be19e06bd9448de1206eddc4f95c82b71f`)을 검증자 둘이 다시 반박한 2라운드의 HIGH 0 · MED 1 · LOW 6 을 반영했다. 무엇이 바뀌었는지는 §12 의 1라운드 표와 2라운드 표에 있다. 다루는 일은 둘이다. 같은 공유기 안에서 연결을 기다리는 새 기기를 코디네이터의 웹 화면에서 찾는 일과, 찾은 기기를 그 화면에서 연결하는 일이다. 이 문서는 코디네이터를 서버라고도 부른다.
>
> 출처는 셋이다. 2026-12-01 오너와 메인 세션이 나눈 대화, 같은 날 메인 세션이 위임받아 정한 결정(Q1~Q8 · SSRF · 레인), scenario-author 가 쓴 시나리오 표 `scenarios-LF.md` 다. 오너의 말은 말한 순서대로 아래에 그대로 옮긴다. 날짜는 모두 2026-12-01 이다. 2 뒤에 붙은 「답」은 메인 세션이 한 답이다.
>
> 1. 「자 이거를 윈도우나 맥에서 설치하면, 같은공유기내에서 네가 탐지할 수 있다 이거지?」
> 2. 「자 그러면 내가 다른컴퓨터 그걸 조회하고있다는거를 어디서 어떻게 확인이 가능한데? rcm 큐에서 볼수있는거야? 웹에서? 아니면 어디에서?」 — 답: 지금은 조회가 어디에도 기록되지 않고, 붙은 뒤에만 웹 「머신」 · `rcm machines` · 서버 로그에 보인다.
> 3. 「아니 rcm 웹에 탭 만들어서 검색하기 이런거 만들어서 검색해서 확인할 수 있도록 하는게 나아보이는데?? 그리고 어떻게 연결할건지까지 작업해야지 이거 내가 무슨말하는지 알아들어? 그걸 바탕으로 계획하고 테스트케이스만들고 구현하고 테스트까지 진행해」
> 4. (같은 날, 설치 수정안을 두고) 「음? 1B는 뭔소리지? 그걸 왜 공개해? 9B도 뭔소리야 이거 내가 배포하고 그럴 생각이 전혀없는데?」 — 공개 배포(PyPI · Apple 서명)는 이번 계획에 넣지 않는다.
>
> 결정 번호는 394 에서 시작하고 이 판은 427 까지 쓴다. 420~424 는 2판에서, 425~427 은 3판에서 더했다. 시나리오 접두어는 `LF` 다. 2026-12-01 이 워크트리에서 `tools/scenario_trace.py --prefix-usage LF` 를 돌린 결과는 「no test uses it — free for a new workplan」이었다. DB 는 v27 그대로이고(`src/remote_ci_monitor/store.py:88` `DB_VERSION = 27`) 새 표는 더하지 않는다(결정 410).
>
> 코드 핀은 `59843a2cf3d5c06e980c9695d41bac9e23b023de` 다. dev 의 v0.14.2 이고 origin/dev 와 같다. 이 문서에 적은 `file:line` 은 모두 이 sha 의 줄이다.

## 0. 한 줄

새 기기(맥 · 리눅스 · WSL)에서 `rcm setup --role worker --knock` 을 치면 기기는 코디네이터가 자기를 연결해 주기를 기다린다. client 로 붙일 기기에는 `--role client` 를 준다. 이 계획은 새 기기가 「연결 대기」를 알리고 연결을 신청하는 일을 knock 이라고 부른다.

기기는 실행할 때마다 기기 비밀(`knock_secret`, hex 64자)을 새로 만들고 그 비밀에서 knock id 를 파생한다. knock id 는 기기 비밀에 라벨을 붙여 sha256 으로 해시한 값의 앞 32자다(결정 420). knock id 는 누구나 볼 수 있는 이름표이고 기기 비밀은 기기만 안다. 기기는 일회용 코드(`ABCDE-FGHJK`)와 짧은 표지를 자기 화면에 띄운다. 표지는 knock id 의 앞 6자다. `--server` 를 주지 않았으면 같은 망에 mDNS 서비스 `_rcm-knock._tcp` 로 연결 대기를 알리고 찾은 코디네이터에 `POST /pair/knock` 으로 직접 신청하면서 기다린다. `--server <URL>` 를 주었으면 mDNS 로 알리지 않고 그 서버 하나에만 신청한다. 신청 본문에는 기기 비밀이 실린다. knock id 는 본문에 없고 서버가 받은 기기 비밀에서 파생한다.

코디네이터의 웹에는 admin 만 쓰는 새 탭 「근처 기기」(`#/nearby`)가 생긴다. 「검색」을 누르면 서버가 3초 동안 `_rcm-knock._tcp` 를 묻고 그 답과 직접 신청한 기기를 합쳐 목록으로 보인다. 같은 탭의 「이 서버를 찾은 컴퓨터」 절에는 조회자가 나온다. 조회자는 `rcm discover` 나 `server = "auto"` 처럼 서버의 mDNS 서비스 `_rcm._tcp` 를 서비스 PTR 질의나 ANY 질의로 물은 컴퓨터다. 그 절은 조회자의 주소와 물은 횟수, 마지막 시각을 보인다. 서버 이름의 A · SRV · TXT 를 푸는 질의는 세지 않는다(결정 394). 그런 질의까지 세면 브라우저가 서버 주소(`http://<host>.local:8787`)를 열 때 하는 이름 풀이도 조회로 잡힌다.

관리자는 목록에서 줄을 골라 역할 · 풀 · 이름을 정하고 기기 화면에 뜬 코드를 쳐서 「연결」을 누른다. 그러면 서버는 그 knock id 에 묶인 짝짓기 창을 연다. 이 창은 기존 `rcm pair` 의 창과 같은 목록에 들어가고 종류(kind)마다 창이 하나라는 규칙도 같이 따른다. 기기는 2초 안에 돌아오는 다음 신청에서 「준비됨」 답과 ready proof 를 받는다. ready proof 는 서버가 그 코드를 안다는 증명이다. 서버는 ready 답을 그 knock id 의 기기 비밀을 낸 신청에만 준다. 그 밖의 신청에 대한 답과 창이 없을 때의 답은 `waiting` 답과 바이트가 같다(결정 420).

기기는 ready proof 가 맞을 때만 기기 비밀과 자기 증명을 보내 토큰을 받는다(`POST /pair/knock/claim`). 받은 응답에서 응답 MAC 까지 맞아야 기기가 `worker.toml` 이나 `client.toml` 을 쓴다. 응답 MAC 은 서버가 코드 키로 응답에 붙인 인증 값이고 코드 키는 코드를 scrypt 로 늘린 값이다. 기기가 쓰는 파일은 `rcm setup --pair` 가 쓰는 파일과 같다.

코드는 기기와 서버 사이의 망으로 나가지 않는다. m5tc T4 의 교환 규칙(결정 301, 교환 요청에 코드 없음)과 같다. 코드가 망을 지나는 것은 관리자 브라우저가 서버에 보내는 `POST /pair` 요청 본문에 실릴 때 한 번뿐이고 코드는 어떤 응답 · 로그 · 목록에도 나오지 않는다. 이 노출은 m5tc 에서 `rcm pair` 의 201 응답이 코드를 싣는 경우(T4(d), 코디네이터 밖에서 친 `rcm pair`)와 같은 급이다. 그 경로가 평문이면 연결 대화상자가 경고한다(LF38). 서버는 승인하기 전에도 뒤에도 기기 쪽의 어떤 주소로도 연결하지 않는다. `rcm pair` 와 `rcm setup --pair` 는 바뀌지 않는다.

## 1. 출처와 오너 결정

### 요구와 이 계획이 정하는 것

| 요구(원문) | 이 계획이 정하는 것 | 결정 |
|---|---|---|
| 1 「윈도우나 맥에서 설치하면, 같은공유기내에서 네가 탐지할 수 있다 이거지?」 | 설치만으로는 알리지 않는다. 새 기기에서 `rcm setup --role <worker\|client> --knock` 을 치는 동안 알린다. 맥 · 리눅스는 mDNS 로, WSL2(기본 NAT)는 멀티캐스트가 안 넘으므로 `--server <URL>` 직접 신청으로(또는 WSL mirrored 네트워크). 네이티브 Windows 는 rcm 이 실행을 거부한다(F22) | 396 |
| 2 「…조회하고있다는거를 어디서 어떻게 확인이 가능한데? …웹에서? 아니면 어디에서?」 | 웹 「근처 기기」 탭에 「이 서버를 찾은 컴퓨터」 절: `_rcm._tcp` 를 물은 출발 주소 · 횟수 · 마지막 시각. admin 만 · 메모리만 · 상한 32 | 394 · 395 |
| 3 「rcm 웹에 탭 만들어서 검색하기 … 검색해서 확인」 | 탭 「근처 기기」(`#/nearby`) · 「검색」 단추 · 결과 목록 | 395 · 402 · 405 · 406 · 413 |
| 3 「어떻게 연결할건지까지 작업해야지」 | 목록 줄의 「연결」 → 대화상자(역할 · 풀 · 이름 · 기기 화면의 코드) → 기기가 받아 설정을 쓴다 | 397 · 398 · 399 |
| 3 「계획하고 테스트케이스만들고 구현하고 테스트까지」 | 이 명세 → PR1~PR5 → PR5 의 실기 | 417 |
| 4 공개 배포(PyPI · Apple 서명)는 하지 않는다 | 넣지 않는다 | — |

### 이미 정해진 것

아래에 인용한 결정은 새로 묻지 않는다.

- 메인 세션의 위임 결정(2026-12-01)이다. in file 의 「메인 세션이 정한 것」 절에 있고, 메인 세션이 완료 보고서에 보고한다.
  - Q1 조회자 기록을 넣는다. admin 에게만 보이고 출발 주소 · 횟수 · 마지막 시각을 남긴다. 상한은 32 이고 중복은 접으며 서버 자신과 루프백은 뺀다. 기록은 메모리에만 두고, 출발 주소를 속인 폭주에도 메모리가 늘지 않게 한다.
  - Q2 검색 결과 · 조회자 · 연결 창은 admin 전용 경로로만 보인다. `/api/status` · `/api/machines` · 서버 광고 TXT 에는 싣지 않는다.
  - Q3 두 길을 모두 둔다. (a) 서버와 다른 서비스 이름으로 하는 멀티캐스트 알림과 (b) 서버 URL 로 보내는 직접 신청이다. 네이티브 Windows 에는 「WSL + 직접 신청(또는 mirrored)」만 약속한다.
  - Q4 일회용 코드는 새 기기 화면에 뜨고 관리자가 웹에서 그 기기 줄 옆에 친다. 코드는 망으로 나가지 않는다. 새 기기와 서버 사이에는 코드에서 만든 증명만 오간다.
  - Q5 알림에 적힌 역할은 힌트다. 역할 · 풀 · 이름은 관리자가 최종으로 정한다.
  - Q6 「거절」 단추는 두지 않는다.
  - Q7 코디네이터가 둘이면 먼저 끝난 쪽만 쓰인다. 나중에 연 창은 쓰이지 않은 채 만료되고, 기기 설정에는 서버 하나만 남는다.
  - Q8 웹 검색 시한은 3초이고 CLI 의 1.5초는 그대로 둔다. 목록 상한은 32, 낡음 TTL 은 2분이다. 동시 검색은 한 묶음만 돌고 나머지 요청은 그 결과를 함께 쓴다. 웹으로 연 창의 수명은 기본 10분, 최대 60분이다.
  - 서버는 승인 전에 알림에 적힌 주소로 어떤 연결도 내지 않는다. 서버가 남의 주소로 요청을 대신 보내게 만드는 SSRF 를 막으려는 결정이다.
  - 레인은 full 이다. DB 표는 더하지 않는 쪽을 먼저 검토한다.
- 이 계획은 m5tc 의 아래 결정과 위협 행을 넓힌다.
  - 결정 280: 사람이 연 짧은 창 안에서만 토큰을 발급한다(`docs/m5tc-workplan.md:1320`).
  - 결정 286: 두 번째 승인은 없다(`:1326`).
  - 결정 291: 창은 메모리에 두고 kind 마다 하나이며, 5회 제한과 같은 404 를 쓴다(`:1331`).
  - 결정 297: 익명 쓰기는 정확히 hello 와 exchange 둘이다(`:1337`).
  - 결정 301: 교환 요청에는 코드가 없다(`:1341`).
  - 결정 310: 후보는 최대 8개다(`:1350`).
  - 위협 모델 T4 · T5(`:498` · `:499`).
- PLAN 의 「fail-open 금지」(`PLAN.md:523-535`)를 따른다. 수집이나 조회가 실패했을 때 0건으로 그리지 않는다.
- AGENTS 의 「Rules」를 따른다. 런타임 의존성은 0 이고, 웹은 한국어를 먼저 쓰며, 비밀은 로그에 남기지 않는다.

### 이 계획이 넓히거나 좁히는 기존 동작

이미 있는 동작 가운데 이 계획이 넓히거나 좁히는 것을 모두 적었다. 조용히 뒤집는 동작은 없다.

| 기존 | 출처 | 이 계획 |
|---|---|---|
| 익명 쓰기는 정확히 `POST /pair/hello` · `POST /pair/exchange`(+ none 의 eta · restore) | 결정 297, `tests/test_pairing_server.py:1533-1542` | **넓힘.** `POST /pair/knock` · `POST /pair/knock/claim` 을 더한다(결정 409). 잠금 시험은 m5tc §4.7 표 ∪ M5w §4.7 표 |
| m5tc 「맞는 증명 전에는 아무것도 주지 않는다」 — 익명 교환은 코드 키 증명이 맞아야 답을 받고, 틀리거나 창이 없으면 같은 404, 읽기 라우트 · TXT 에 창 표시 없음 | m5tc T5(`docs/m5tc-workplan.md:499`) · 결정 291(`:1331`) | **넓힘(정직하게).** knock 은 두 겹이다. ① 기기 비밀이 맞아야 그 knock id 의 창 유무가 드러난다(ready · `window_id` · `kind` · `pool` · ready proof). 아니면 `waiting` 과 같은 바이트(결정 420). ② ready proof 는 코드 키로 만든 값인데 기기의 코드 증명보다 **먼저** 나간다 — 기기가 서버를 먼저 확인해야 하기 때문이다(T16, 결정 397). 그래서 기기 비밀을 손에 넣은 쪽 — 기기가 LAN 모드에서 신청한 서버(위장 `_rcm._tcp` 포함, 최대 8) · 기기 ↔ 서버 경로 위 엿보기 — 은 코드 증명 없이 창이 열린 동안 오프라인 추측 재료를 얻는다. 이는 m5tc 가 이미 받아들인 급과 같다: T12 「사칭자가 받은 증명으로 창이 열린 동안 오프라인 추측(T4 b)」 · T4(b) 「엿본 교환 증명으로 오프라인 추측」. 공개 knock id 만 아는 낯선 이(mDNS 를 듣는 누구나)는 아무것도 받지 못한다 |
| m5tc T5 「틀린 코드 5번으로 창을 닫는 방해」 — 같은 망의 누구나 | m5tc T5 `:499` | **좁힘.** knock 창은 기기 비밀 없이 닫을 수 없다 — mismatch 보고 · 틀린 claim 모두 그 knock id 의 기기 비밀이 있어야 그 창에 닿는다(결정 416 · 420). CLI 창은 그대로 |
| 익명 pair 라우트에는 속도 상한이 없다(동시 요청 상한 32 · 503 만) | F46 | 새 두 익명 쓰기에만 출발 주소별 · 전체 속도 상한, 넘으면 429 `knock_rate_limited`(결정 421). hello · exchange 는 그대로 |
| 코드는 서버가 만들고 `POST /pair` 201 응답에만 있다 | m5tc §4.4 「코드 노출」(`:850`) · `pairing.py:491` · `:546` | knock 창은 코드를 **기기**가 만든다. 코드는 관리자 브라우저 → 서버의 `POST /pair` 요청 본문에만 있고 어떤 응답에도 없다(201 `code: null`). CLI 창은 그대로(결정 397 · 398) |
| `POST /pair` 본문 키 `kind · pool · name · replace · ttl_minutes` | `pairing.py:45` `OPEN_KEYS` | `knock_id` · `code` 를 더한다(둘 다 있거나 둘 다 없거나). `GET /pair` 창에 `knock_id`, 닫힌 이유에 `code_mismatch`(결정 398 · 416) |
| 교환은 그 kind 의 열린 창을 본다 | `pairing.py:607` | 교환은 knock 에 묶이지 않은 창만 본다(결정 398) |
| `navModel` 은 저장소 · 보관함이 없으면 nav 를 숨긴다 | `web/app.js:1588` | admin 이면 「근처 기기」 링크 때문에 숨기지 않는다(결정 413) |
| 서버 mDNS 응답기는 `_rcm._tcp` 서비스 PTR/ANY · 자기 인스턴스 SRV/TXT · 자기 호스트 A 질의에 답만 한다 | `mdns.py:177-207`, `core/mdns.py:312-325` | 답 바이트는 그대로. 그 가운데 **서비스 PTR · ANY 질의**의 출발 주소만 조회자 기록에 넘긴다(결정 394) |

### 이 계획이 하지 않는 것

- 공개 배포(PyPI · Apple 서명)는 하지 않는다. 오너 말 4 가 그렇다.
- 네이티브 Windows 는 지원하지 않는다. `cli.py:19-25` 의 거절은 그대로다.
- 설치만으로 기기를 알리지 않고 상시 알림 서비스도 두지 않는다. 알림은 `rcm setup --knock` 이 도는 동안에만 나간다.
- 코디네이터 쪽 CLI 검색 명령(`rcm nearby` 같은 것)은 만들지 않는다. 검색과 연결은 웹 탭에서만 하고 `rcm pair` 는 그대로다.
- HTTP 로 `/api/status` 나 웹을 읽은 사람은 기록하지 않는다. 조회자는 mDNS 로 `_rcm._tcp` 를 물은 주소뿐이다(결정 394).
- DB 에 남기지 않는다. 목록 · 조회자 · 창은 메모리에 두고 재시작하면 빈다(결정 410).
- 서버가 기기로 밀어 보내지 않고 기기가 포트를 열지도 않는다. 언제나 기기가 당겨 온다(결정 404).
- 거절 상태와 거절 단추는 두지 않는다(Q6).
- `rcm discover` 의 출력과 동작, `server = "auto"` 의 동작은 바꾸지 않는다(LF28).
- 대화형 `rcm setup` 의 질문 문장은 바꾸지 않는다. `--knock` 은 플래그로만 켠다.
- TLS 는 넣지 않는다.

## 2. 범위

| 누가 | 무엇 |
|---|---|
| rcm(이 계획 PR1~PR5) | mDNS knock 레코드 · 질의, 기기 쪽 `rcm setup --knock`, 서버의 knock 라우트 · 속도 상한 · 검색 · 조회자 · knock 창, 웹 탭, 문서, e2e, 한 호스트 실기 |
| 하류 프로젝트 | 없음 |
| 메인 세션 | 명세 PR · 검증 라운드 · 위임 결정 보고 · P4 실기(§7 「실기 규칙」: 시험 서버 `bind = "127.0.0.1"` · `advertise = false` · `public_url`, 기기는 `--server http://127.0.0.1:<시험 포트>` 직접 신청만, `_rcm-knock._tcp` 알림은 하네스 알림기로, LAN 모드 기기 실기 없음) · 릴리스 여부 |
| 오너 | 「오너 두 기기 실기」 묶음(§7 LF57 · LF58 · LF109 · LF110): 다른 맥의 LAN 모드 연결 · 리눅스 worker · WSL2 `--server` · 다른 컴퓨터의 조회가 「이 서버를 찾은 컴퓨터」 에 보이는지(EXTERNAL 질문 1) · 운영 반영 |

이 계획의 어떤 단계도 운영 환경을 읽거나 쓰지 않는다. 운영 환경은 포트 8787, `~/.config/rcm`, `~/.local/share/rcm*`, launchd `com.remote-ci-monitor.*` 를 말한다. rcm 쪽 실기는 `.claude/skills/_shared/test-server.md` 의 시험 서버에서만 한다. 시험 서버는 포트 8790–8899 가운데 빈 포트를 쓰고 `data_dir` 을 `/tmp` 밖에 둔다. `--server` 없이 같은 망에서 코디네이터를 찾아 신청하는 기기(LAN 모드)는 실기에서 돌리지 않는다. 같은 망의 운영 서버로 knock 이 하나도 가지 않게 하려는 것이다(F51, 결정 423).

## 3. 실측과 코드 제약

측정한 숫자는 없다. F 행은 코드에서 읽은 사실이고 모두 핀 `59843a2c…` 의 줄이다. 재지 못한 숫자는 `—` 로 두고 재는 법을 적었다(M1 · M2). 다른 절은 이 표의 F 번호로 사실을 가리킨다. 2판에서 F11 · F18 · F22 · F25 · F29 를 고쳤고(「고침」 표시) F45~F54 를 더했다. 2판의 행은 이 워크트리(head `8acaf3ea…`)에서 다시 읽은 줄이다. 이 브랜치는 핀 위에 명세 커밋만 더했으므로 `src/` · `tests/` · `scripts/` 와 m5w 밖의 `docs/` 는 핀과 같다. 3판에서 F55 · F56 을 더했고 이 두 행은 head `24dcd2be…` 에서 읽은 줄이다.

| # | 사실 (`file:line`) | 설계에 미치는 것 |
|---|---|---|
| F1 | 짝짓기 창은 서버 메모리의 `PairWindows`, 잠금 하나, kind 마다 열린 창 하나(`open_of`) — `src/remote_ci_monitor/pairing.py:301-334`(`open_of` `:315-316`). 재시작하면 사라진다 | knock 창도 같은 목록 · 같은 잠금 · kind 당 하나(결정 398). DB 없음(410) |
| F2 | `POST /pair` 는 `OPEN_KEYS = {kind, pool, name, replace, ttl_minutes}` 밖의 키를 400 `bad_pair_admin_request` 로 거절 — `pairing.py:45` · `:452-454` | `knock_id` · `code` 를 이 집합에 더해야 한다(계약 변경, §4.7) |
| F3 | `pair_open` 은 코드를 서버에서 만들고(`new_code()` `:491`) scrypt 코드 키를 잠금 밖에서 만든다(`:491-492`), 201 에 `code` 를 싣는다(`:546`) | knock 창은 관리자가 보낸 코드로 같은 자리에서 코드 키를 만든다. 201 `code` 는 null |
| F4 | 같은 kind 창이 열려 있으면 409 `pair_window_open` 문장 `a {kind} pairing window is already open until … — close it with rcm pair --cancel --{kind}` — `pairing.py:497-507` | LF26 · LF36: knock 창과 CLI 창이 같은 409 를 낸다 |
| F5 | 루프백 bind 에 `public_url` 이 없으면 409 `pair_unreachable`, 창을 열지 않는다 — `pairing.py:420-435` | LF34: knock 창도 같은 규칙(기기가 닿을 수 없다) |
| F6 | 교환은 `windows.open_of(kind)` 로 창을 찾고(`:607`), 틀린 증명은 `win.failures += 1`(`:615`), 5번째에 `too_many_wrong_codes`(`:616-621`), 이름은 `win.name or clean_pair_label(host_name)`(`:622-623`), 행 쓰기 · `name_taken` · `pair_failed`(`:624-670`), 로그 줄 `pair: {kind} '{name}' paired from {addr} (host …, pool …)`(`:699-700`) | claim 은 이 처리를 그대로 쓴다. 교환이 knock 창을 집지 않게 `open_of` 에 knock 여부를 걸러야 한다(LF65) |
| F7 | `GET /pair` 는 창마다 `doc()` 를 싣고 코드 · 코드 키는 없다 — `pairing.py:282-299` · `:554-559` | `knock_id` 칸을 더한다. 코드는 여전히 없다(LF4) |
| F8 | `pair_window_state` 가 창의 `failures` 를 시험 · 진단용으로 준다 — `pairing.py:582-591` | LF65 가 이 값으로 「knock 창 실패 0」을 본다 |
| F9 | 코드 규칙: 알파벳 · 10자 · 5회(`core/pairing.py:43-46`), 정규화 · 형식 · 표시(`:388-401`), 코드 키 scrypt(`:408`), `clean_pair_label`(`:424`), `exchange_proof`(`:435`), 응답 MAC(`:444`), 라벨 상수(`:27-33`), 본문 상한 `PAIR_BODY_MAX = 1024`(`:41`) | knock 의 새 MAC 셋은 같은 `pair_mac` · `enc` 위에 새 라벨로(§4.2) |
| F10 | `/pair*` 라우터: hello · exchange 는 익명, `/pair` · `/pair/cancel` 은 `require_admin(self._token())` — `server.py:5997-6030`. `_token()` 은 Bearer 만(`server.py:5938-5939` → `authenticate` `:1158`), Basic 은 읽기 라우트만(`authenticate_read` `:1166-1186`) | 새 admin 라우트도 같은 갈래에 둔다 → Basic 으로는 못 쓴다(LF2 · LF48) |
| F11 (고침) | pair 본문: 1 KiB 넘으면 413(`server.py:5989-5990`), UTF-8 아님 · JSON 아님 · 깊이 초과(`RecursionError`)는 `loads_pair_body` 가 `ValueError` 하나로 바꿔 그 라우트의 고정 400 — `server.py:5985-5995`, `core/pairing.py:331-338`. 1 KiB 안의 `[` 1,000개도 400(`tests/test_pairing_wire.py:357-358`) | knock 두 라우트도 `_pair_body("bad knock request", "bad_knock_request")` 를 쓴다 → 413 · 400 이 창 조회 전에 난다(LF91 · LF92) |
| F12 | `/pair` 갈래는 `/api/*` 보다 앞에서 잡힌다 — `server.py:6081-6083` | 새 경로를 `/pair/…` 아래 두면 라우터 한 곳만 고친다 |
| F13 | 서버 광고: `advertise_enabled` 면 `Responder(instance, host, port, txt_fn={v, name, lanes})` — `server.py:812-831`, `config.py:395-399`(명시값 없으면 bind 가 루프백이 아닐 때) | 조회자 기록은 이 응답기가 있을 때만 생긴다. 광고가 꺼지면 「기록 안 함」으로 보여야 한다(LF59, FO) |
| F14 | `_advertise_json` = `{on, name, error}` — `server.py:5416-5420` | `GET /pair/nearby` 의 `advertise` 가 같은 모양을 쓴다 |
| F15 | `Responder.handle(packet, addr)` 가 질의 · 우리 이름 · 속도 상한을 보고 답한다 — `mdns.py:177-207`. 5353 아닌 포트의 질의는 그 주소로 유니캐스트 답(`:265-266`) | 조회자 기록 훅 자리(답 바이트는 그대로). 서버의 검색 질의기(임의 포트)는 기기의 유니캐스트 답을 받는다 |
| F16 | `discover()` 는 소켓을 못 열면 `[]`(`mdns.py:312-315`), 송신 실패면 루프를 끊고 빈 목록(`:325-326`) — 실패와 「없음」을 가르지 못한다 | 웹 검색은 새 함수로, 실패를 errno 와 함께 돌려준다(결정 406). `discover()` 는 그대로(LF28) |
| F17 | 송신 실패는 errno 이름으로 남기고 macOS 면 Local Network 안내 — `mdns.py:46-55` · `:226-236` | 검색 실패 · 기기 알림 실패 문장이 같은 상수를 쓴다(LF12 · LF33) |
| F18 (고침) | `SERVICE = "_rcm._tcp.local."`(`core/mdns.py:18`). `should_answer` 는 서비스 PTR/ANY(`:319-320`) **와** 우리 인스턴스의 SRV/TXT/ANY(`:321-322`) · 우리 호스트의 A/ANY(`:323-324`) 질의에 참이다. `found_from_records` 는 PTR 이름이 그 서비스인 것만 서버로 읽는다(`:328-374`) | (a) knock 을 다른 서비스 이름으로 내면 옛 `rcm discover` · `server = "auto"` 가 대기 기기를 서버로 오인하지 않는다(LF18 · LF28, 결정 407). (b) 조회자를 `should_answer` 로 세면 브라우저가 `http://<host>.local:8787` 을 열 때의 A 풀이까지 「조회」 가 된다 → 서비스 PTR · ANY 만 세는 새 판정 `asks_for_service`(결정 394, LF84) |
| F19 | `encode_response` 는 서비스가 고정이고 언제나 SRV · A 를 싣는다(`core/mdns.py:186-223`), 패킷 512 바이트 상한(`:19` · `:221-222`), TXT 항목 255 바이트 상한(`:172-179`), 질의 상한 20/s(`:32` · `:378-393`) | knock 응답은 별도 인코더(PTR + TXT 만). 서버 광고 바이트가 바뀌지 않게 골든(LF55) |
| F20 | `rcm discover` 의 JSON 키 `name host port ips address version lanes` 와 없으면 종료 1 — `cli.py:4893-4919` | LF28 회귀 |
| F21 | 못 찾았을 때 안내 상수 `DISCOVER_NONE_HINT` · `DISCOVER_ADDRESS_HINT` · `WSL_MULTICAST_HINT`, `_in_wsl()` — `cli.py:447-474` | 탭 빈 목록 꼬리말 · 기기 안내가 같은 뜻을 쓴다(LF19) |
| F22 (고침) | 네이티브 Windows 는 시작 전에 거절 — `cli.py:19-25`(`raise SystemExit(2)` 는 `:25`) | Windows 약속은 WSL 로만(396) |
| F23 | 짝지은 `auto` 의 후보 최대 8개 `PAIR_DISCOVERY_MAX = 8` — `remote_worker.py:194`, `_pick_proving` `cli.py:529-541` | 기기의 LAN 모드는 찾은 코디네이터 최대 8개에 신청한다(T14 규칙 상속) |
| F24 | `rcm setup` 순서 ⓪ scrypt → ① 계획 · 파일 검사 → ②③④ 교환 · 응답 검사 → ⑤ 쓰기 → ⑥ 주소 확인, 종료 0/1/2/130 — `setup.py:1962-2023`, 상수 `setup.py:78` | `--knock` 은 ②③④ 자리를 「기다림 → ready 검증 → (다시 계획) → claim → 응답 검사」로 바꾼다. 나머지는 같은 함수(결정 412) |
| F25 (고침) | `--pair` 의 풀 비교는 교환 **뒤**(토큰 발급 뒤)라 어긋나면 「issued as … but not saved」 — `setup.py:1387-1391` | knock 은 ready 단계에서 풀을 알므로 claim **전에** 멈춘다(토큰 0, LF75, 결정 399) |
| F26 | `_host_name` = 호스트 이름 첫 조각 64 코드 포인트, 엄격한 UTF-8 아니면 빈 값 — `setup.py:1218-1230` | knock 본문 · TXT 의 이름 출처 |
| F27 | `_paired_config` 가 `worker.toml` · `client.toml` 에 server · token · pair_secret 을 채운다 — `setup.py:1395-1412`, `_address_check` hello — `setup.py:1423-1446` | knock 도 같은 함수로 쓴다(파일 모양 그대로) |
| F28 | setup 인자 정의는 `core/setup.py:666-730` 하나이고 훅의 파서와 함께 쓴다(`--pair` `:724-729`) | `--knock` 을 여기 더하면 `tools/guard_production.py` 훅이 그대로 읽는다 |
| F29 (고침) | `--pair` 는 `--role worker` · `client` 만 — `setup.py:1010-1011` | `--knock` 도 같은 검사, `--pair` 와 함께 쓰면 2 |
| F30 | `navModel` 은 저장소 · 보관함이 둘 다 없으면 `hidden` — `web/app.js:1580-1597`; `parseRoute` 는 `#/store/…` 만 안다 — `app.js:1827-1835`; `applyHash` — `app.js:7671-7680`; `showView` 가 절을 숨긴다 — `app.js:5577-5588` | 새 경로 `#/nearby` 와 nav 링크(LF51 · LF52) |
| F31 | 웹의 admin 여부는 `/api/whoami` 의 `admin` — `app.js:3896-3914`(`state.admin`) | 탭의 단추는 `state.admin` 일 때만(LF29) |
| F32 | `esc` — `app.js:67`; 서버 호출 `api()` — `app.js:3809`; 대화상자 `<dialog>` 들 — `web/index.html:97-207` | 새 대화상자 `#nearby-dialog`, 모든 서버 글은 `esc` 로(LF11) |
| F33 | i18n 키 집합 같음 시험 — `tests/web/i18n.test.js:27-32`; nav 키 — `web/i18n.js:849-852`(en) · `:2092-2095`(ko) | 새 키 `nav.nearby` · `nearby.*`. LF53 은 기존 시험이 잠근다(§12) |
| F34 | 익명 쓰기 탐침: PLAN 「서버 API」 표의 모든 경로 + `EXTRA_BRANCHES` 에 익명 POST · PUT · DELETE 를 보내 401 · 403 · 405 가 아닌 것을 모은다, 기대 집합 `ANON_ACCEPTED` — `tests/test_pairing_server.py:1467-1558`; 그 집합 == m5tc §4.7 표 — `tests/test_docs_m5tc.py:46-64` | (a) PLAN 「서버 API」 표에 `/pair/knock` 행을 라우트보다 먼저 넣으면 404 가 「받음」으로 세어져 dev 가 빨개진다 → API 행은 라우트와 같은 PR3(결정 417). (b) 잠금 시험은 m5tc 표 ∪ M5w 표를 읽게 고친다(PR3, shared) |
| F35 | PLAN 「보안」 절의 「M5t-c 가 더한 익명 쓰기는 둘이다」 문장을 시험이 찾는다 — `tests/test_docs_m5tc.py:39-43`, `PLAN.md:245` | 그 문장은 두고 M5w 문장을 뒤에 더한다(PR3) |
| F36 | 서버 요청 동시 상한 `max_concurrent_requests = 32` — `config.py:102`, `server.py:6847` | 3초 검색을 요청 스레드에서 돌리면 20번 클릭이 슬롯 20개를 3초 잡는다 → 검색은 백그라운드 스레드, POST 는 바로 202(결정 405, LF50) |
| F37 | 짝짓기 창 수명 상수 `PAIR_TTL_DEFAULT_MINUTES = 10` · `PAIR_TTL_MAX_MINUTES = 60` — `pairing.py:36-37`; CLI `PAIR_TTL_MAX = 60` — `cli.py:5659` | Q8 「웹으로 연 창 수명은 CLI 와 같게」 = 같은 상수 |
| F38 | 평문 경고 판정 `_pair_host_kind`(루프백 · Tailscale 100.64.0.0/10 · ip · name) — `cli.py:5686-5711`, `pair_url_warnings` `:5722-5733` | 기기 쪽 경고는 같은 함수, 웹 대화상자 경고(LF38)는 같은 규칙을 JS 로 |
| F39 | 문자 정리 `clean_text` — `core/doctor.py:185`, CLI 가 mDNS 이름을 찍을 때 쓴다(`cli.py:484-489`) | 서버가 knock 의 이름 · os · 버전을 목록에 넣기 전에 같은 규칙으로 정리(LF31) |
| F40 | `local_ipv4s()` — `mdns.py:123-127`(호스트 이름 `getaddrinfo` 를 부른다), 서버는 `pair_ips_fn = local_ipv4s` — `server.py:581` | 조회자 「서버 자신 제외」의 자기 주소 집합. 질의마다 부르지 않고 60초마다 새로 읽는다(결정 403) |
| F41 | `origin/dev` 의 CHANGELOG `[Unreleased]` 는 비어 있다(`CHANGELOG.md:8-9`), 마지막 마이그레이션은 v27 | 형제 세션이 같은 질문에 답을 내지 않았다 |
| F42 | 형제 브랜치 `origin/fix/cli-check-config-uses-its-server`(a50a6a41) 가 `src/remote_ci_monitor/cli.py`(+104) · `follow.py` · `CHANGELOG.md` · `docs/configuration.md` · `docs/usage.md` · `docs/usage.ko.md` · `scripts/mutcheck.py` 를 고친다(`git diff --stat origin/dev...origin/fix/cli-check-config-uses-its-server`) | 이 계획은 `cli.py` 를 고치지 않는다. 겹치는 shared 파일은 덧붙이기만 — 나중에 머지하는 쪽이 맞춘다 |
| F43 | 기존 웹 시험 하네스는 `window.rcmStoreApi` 로 서버 호출을 바꿔 끼운다 — `app.js:5557-5560` | PR4 는 같은 꼴의 `window.rcmNearbyApi` 스텁으로 PR3 없이 만든다(병렬) |
| F44 | 이름 겹침 grep(이 워크트리, `src tests docs scripts tools rust README.md PLAN.md`): `knock` 0 · `_rcm-knock` 0 · `/pair/knock` 0 · `/pair/nearby` 0 · `nearby` 2(`tests/test_docs_m5g.py:47-48` 지역 변수, 무관) · `Nearby` 0 · `NEARBY` 0 · `KNOCK_` 0 · `VIEWER_` 0 · `knock_id` 0 · `bad_knock_request` 0 · `device_gone` 0 · `code_mismatch` 0 · `"--knock"` 0 · `rcm-knock-ready-v1` 등 라벨 0 · `search_knocks` 0 · `knocks_from_records` 0 · `encode_knock` 0. 버린 후보: `"--join"` 0 이지만 `join` 은 잡 합류(`POST /jobs` `join`, PLAN `:257`)와 겹친다 · `--ask` 0 이지만 setup 의 `_Ask`(`setup.py:719`) 와 겹친다 · `lan` 은 `LAN_`(61) · `state.lang` · `data-lanes` · `#lang` 부분 문자열에 걸린다 | 결정 408 의 이름 |
| F45 | `discover()` 는 같은 망에서 `_rcm._tcp` 로 답한 **모든** 서버를 돌려준다 — `mdns.py:303-355`. 광고 PTR 의 A 레코드 값은 답한 쪽이 정한다(`core/mdns.py:344-349` · `:367`) | LAN 모드 기기는 위장 서버 · 운영 서버에도 신청한다 → (a) 기기 비밀은 그 서버들에게 보인다(T16 · T21, 결정 420 의 남는 위험) (b) 실기에서 LAN 모드 기기를 돌리면 같은 망의 운영 서버(8787)로 `POST /pair/knock` 이 간다 → 금지(F51, 결정 423) |
| F46 | 서버에 HTTP 429 응답이 없다(`grep -n 429 src/remote_ci_monitor/server.py` → 0줄, 이 워크트리). 넘침은 동시 요청 상한의 503 + 연결 닫기뿐 — `server.py:5906-5908`(`_send_error(…, close=True)`, 정의 `:5807`). `ApiError` 는 응답 헤더(`Retry-After`)를 실을 수 있다 — `server.py:465-475`. m5tc 클라이언트는 이미 429 를 「잠시 못 씀」 으로 읽는다 — `core/pairing.py:208` | 새 두 익명 쓰기의 속도 상한은 429 + `Retry-After` + 연결 닫기(본문을 읽기 전에 거절하므로, 결정 421). 기기는 429 를 5xx 처럼 다시 시도 |
| F47 | mDNS 응답 상한 `RateLimiter` 는 시각을 받는 1초 고정 창 하나(전역) — `core/mdns.py:378-393`, `MAX_ANSWERS_PER_SECOND = 20`(`:32`) | knock 속도 상한도 같은 꼴(시각 주입 · 고정 창)로 만들되 출발 주소별 칸과 전체 칸을 둔다(`KnockRateLimiter`, `nearby.py`, PR3). 창이 바뀔 때 칸을 비우므로 표 크기는 한 창에 받은 요청 수(≤ 전체 상한)를 넘지 않는다 |
| F48 | `core/pairing.py` 의 순수 계산: `enc`(`:76`) · `pair_mac`(`:92`) · `HEX64_RE`(`:59`) · `PAIR_ID_RE`(`:58`) · `WINDOW_ID_RE`(`:62`) · `pair_code_key`(`:408`, 고정 소금 `PAIR_CODE_SALT` `:48`) · `clean_pair_label`(`:424`) · `exchange_proof`(`:435`). 서버 코드 생성 `new_code` 는 I/O 쪽 `pairing.py:199` | knock id 파생 `knock_id_of` 와 knock MAC 셋은 `enc` · `pair_mac` 위의 새 라벨뿐(새 암호 계산 없음). 기기의 코드는 `pairing.new_code()` |
| F49 | `setup.py` 는 `cli` 를 함수 안에서 늦게 import 한다 — `setup.py:103` · `:1100` · `:1129` · `:1158` · `:1347`. WSL 안내 상수 `WSL_MULTICAST_HINT`(`cli.py:453-456`)와 `_in_wsl()`(`cli.py:461-466`, `/proc/version` 의 `microsoft`) | 기기 쪽 WSL 경고는 `cli.py` 를 고치지 않고 같은 늦은 import 로 이 둘을 쓴다(결정 424, LF104). `cli.py` 는 이 계획에서 여전히 아무도 고치지 않는다 |
| F50 | 시험 서버 규칙: `advertise = false`(「otherwise discovery mixes this server up with production」, `.claude/skills/_shared/test-server.md:38`), 모든 rcm 명령에 `HOME=<data_dir>/home`(`:95-96`), `--config` 언제나 명시(`:93-94`), 포트 8790–8899 · 8787 · 8788 금지(`:13`). m5tc 실기 하네스는 시험 서버를 `bind 127.0.0.1` · `advertise = false` · `public_url = 중계 URL` 로 두고(`scripts/acceptance/m5tc_live.sh:20` · `:42-43`) 띄우기 전에 `port · advertise · data_dir · bind · public_url · lanes` 를 검사한다(`check_server_toml`, `:204-247`) | `m5w_live.sh` 도 같은 꼴. 루프백 bind 에 `public_url` 이 없으면 knock 창이 `pair_unreachable`(F5) → 시험 설정에 `public_url = "http://127.0.0.1:<시험 포트>"`(결정 423) |
| F51 | 기기의 LAN 모드 = `--server` 없음 → `discover()`(F45)로 찾은 코디네이터 최대 8개에 신청(1판 §4.5 ④). 운영 서버는 같은 망에서 8787 로 광고한다(`test-server.md:13`) | 실기에서 LAN 모드 기기를 돌리면 운영에 쓰기가 생긴다(지금 운영 0.14.2 에는 404 지만 반영 뒤에는 목록 행 쓰기). 그래서 LAN 모드는 단위 · e2e(가짜 소켓)와 오너 두 기기 실기로만(LF109) |
| F52 | 문서의 실제 절: `docs/configuration.md` 「Second build machine (remote worker)」(`:1399`) 안의 **Pairing.** 문단(`:1418`) · **Without pairing.** 문단(`:1447`), 다음 `###` 는 `### The worker binary the server hands out: worker_binaries_dir`(`:1571`) — 「Pairing」 이라는 절은 없다. `docs/operating.md` 「Pairing and the server's identity」(`:1601`) … `### Before you upgrade`(`:1771`) · 「Security notes」(`:1785`). `docs/usage.md` 「3. Your machine」 의 `### Windows (WSL)`(`:339`) · 「10. The web page」(`:736`) · `### The Store tab: review state and going live`(`:961`) · 「11. A second machine」(`:996`). `docs/usage.ko.md` `### Windows (WSL)`(`:326`) · 「10. 웹 화면」(`:702`) · 「11. 두 번째 컴퓨터」(`:947`). `README.md` 「First run」(`:74`) · 「Web UI」(`:299`), `README.ko.md` 「First run」(`:70`) · 「Web UI」(`:283`) | §5 의 문서 자리를 이 절 이름으로 쓴다(1판의 「Pairing 아래」 는 없는 절이었다) |
| F53 | 런타임 의존성 0 — `AGENTS.md:8`. 표준 라이브러리에는 공개키 서명(Ed25519 · ECDSA)이 없다 | 「기기가 서버마다 다른 서명으로 신청」 안은 쓸 수 없다 → 기기 비밀은 bearer 값이고, 그 값을 받은 서버가 볼 수 있다는 것을 남는 위험으로 적는다(결정 420) |
| F54 | 이름 겹침 grep(이 워크트리, `src tests docs scripts tools rust README.md README.ko.md PLAN.md`, `docs/m5w-workplan.md` 제외): `knock_secret` 0 · `knock_id_of` 0 · `KNOCK_ID_LABEL` 0 · `rcm-knock-id-v1` 0 · `knock_rate_limited` 0 · `KNOCK_RATE_PER_ADDR` 0 · `KNOCK_RATE_TOTAL` 0 · `KNOCK_RATE_WINDOW_SECONDS` 0 · `NEARBY_ROWS_PER_ADDR` 0 · `NEARBY_SEARCH_COLLECT_MAX` 0 · `KNOCK_NONE_FOUND_EVERY_SECONDS` 0 · `KnockRateLimiter` 0 · `KnockResponder` 0 · `KnockSearch` 0 · `asks_for_service` 0 · `should_answer_knock` 0 · `on_query` 0 · `devices_truncated` 0 · `encode_knock_response` 0 · `knock_goodbye` 0. 결정 번호 420~429 는 `docs` · `PLAN.md` 에 0(m5w 제외) | 결정 420~424 의 이름 |
| F55 | 이름 겹침 grep(이 워크트리, `src tests docs scripts tools rust README.md README.ko.md PLAN.md`, `docs/m5w-workplan.md` 제외): `KNOCK_RATE_LOG_SECONDS` 0 · `changed_since_first` 0 · `tracked_addrs` 0 · 변이 이름 `nearby-addr-cap-never-evicts` 0 · `knock-rate-claim-separate-bucket` 0 · `knock-rate-window-never-resets` 0 · `knock-rate-counts-refused` 0 · `nearby-changed-not-flagged` 0 · `nearby-changed-not-shown` 0. 결정 번호 「결정 425」 · 「결정 426」 · 「결정 427」 · `\| 425` 는 `docs` · `PLAN.md` 에 0(m5w 제외) | 결정 421 · 425~427 의 이름 |
| F56 | 짝짓기 서버 로그 줄은 `PairingMixin.log`(`src/remote_ci_monitor/pairing.py:372`, `App` 이 덮는다)로 나간다. 지금 쓰는 자리: 창 열기 `:536`, 취소 `:579`, 실패 닫기 `:618` · `:663`, 성공 `:700` | 속도 상한 요약 로그 줄(결정 426)도 같은 `log` 로. 요청마다 줄을 쓰지 않는다 |
| M1 | 실제 LAN 에서 기기 mDNS 답이 오는 시간 | — (PR5 실기에서 잰다: 검색 시작부터 첫 답까지, 두 호스트) |
| M2 | 이 맥에서 `pair_code_key` 한 번의 시간 | — (재지 않았다. m5tc M7 의 수치를 쓴다. 기기는 실행에 한 번, 서버는 knock 창 열 때 한 번) |

## 4. 설계

소절마다 제목에 그 소절이 기대는 결정 번호를 적었다.

### 4.1 위협 모델에 더하는 행

3판에서 세 행을 고쳤다. T15 에는 주소 상한에 걸렸을 때의 밀어냄 순서를 더했다(결정 425). T16 에는 기기 비밀을 가진 쪽이 직접 신청으로 행을 덮어쓰는 경우를 (e) 로 더했다(결정 427). T22 는 상한 값을 40 · 400 으로 고쳤다(결정 421). 여러 주소에서 홍수가 이어지면 정당한 기기도 그동안 붙지 못할 수 있다는 것도 남는 위험으로 적었다(결정 426). 나머지 행은 2판 그대로다.

자산 S1~S7 은 m5tc 그대로다. 기존 T1~T14 도 그대로 둔다. 특히 T4 의 규칙(기기와 서버 사이에 코드가 없다, 결정 301)과 T5 의 규칙(익명 라우트는 scrypt 를 부르지 않는다)을 지킨다. m5tc 의 「맞는 증명 전에는 아무것도 주지 않는다」 는 knock 에서 「기기 비밀 전에는 아무것도 주지 않는다」 가 된다. 기기 비밀을 가진 쪽이 받는 것은 m5tc T12 · T4(b) 와 같은 급이다(§1 표, 결정 420). 이 계획은 m5tc §4.1 에 아래 행을 더한다.

| # | 공격자 위치 | 노리는 것 | 이 계획이 하는 것 | 남는 위험 | 결정 | 시나리오 |
|---|---|---|---|---|---|---|
| T15 | 같은 망, 가짜 knock(가짜 이름 · 대량 · 제어 문자 · 남의 공개 knock id 를 베낌) | S5 · 가용성 · 관리자의 눈 | 창이 쓰이려면 관리자가 **기기 화면의 코드**를 쳐야 한다 → 가짜 줄을 골라도 칠 코드가 없다(토큰 0). 남의 knock id 를 베낀 직접 신청은 자기 비밀에서 파생한 **다른** id 의 행이 될 뿐이다(420). mDNS 로 같은 id 를 위조해도 직접 신청으로 확인된 행은 바뀌지 않는다(422). 속도 상한 · 주소당 4행 · 목록 32 · 밀어냄 순서(mDNS 로만 본 행 먼저, 창이 열린 행은 안 밀림). **주소 상한에 걸리면 거절이 아니라 그 주소의 확인되지 않은 mDNS 행부터 밀어낸다** — 출발 주소를 속인 mDNS 가짜 행이 그 주소의 진짜 직접 신청(TCP, 출발 주소를 속일 수 없다)을 가리지 못한다(425). 표시 전 정리 · `esc` | 위조 mDNS 행 홍수로 확인되지 않은 진짜 줄(mDNS 로만 보인 기기)을 밀어내는 방해. 같은 주소(같은 호스트 · 같은 NAT 뒤)에서 실제 TCP 로 기기 비밀 넷을 2초마다 신청하는 쪽은 그 주소의 다섯째 기기를 가린다(425 의 거절 갈래) — 그 주소 밖의 기기는 영향 없음. 공격자가 자기 화면의 코드를 보여 주며 관리자를 속이면 T8 급 사람 실수 — 양쪽 화면의 표지와 `rcm token list` 의 `paired from` 으로 줄인다 | 397 · 419 · 420 · 421 · 422 · 425 | LF1 · LF11 · LF14 · LF31 · LF86 · LF89 · LF98 · LF99 · LF100 · LF111 · LF113 · LF114 |
| T16 | 같은 망, 가짜 `_rcm._tcp` 서버(LAN 모드 기기가 찾아 신청하는 곳) | S1 · S2 · S3(기기가 믿게 될 서버) · 기기 비밀 | 두 단계: 서버가 먼저 코드 키로 만든 ready proof 를 보여야 기기가 claim proof 를 보낸다. 응답 MAC 이 맞을 때만 저장. `--server` 를 주면 이 길이 없다 | (a) 기기를 계속 기다리게 하는 방해 (b) 기기가 신청 본문에 실은 **기기 비밀**을 얻는다 → 진짜 서버에 그 기기인 척 신청해 창이 열린 동안 ready proof 를 받아 오프라인 추측 — m5tc T12 「사칭자가 받은 증명으로 오프라인 추측(T4 b)」 과 같은 급(M7: 10분 창에서 절반에 약 4.7e10 동시 scrypt) (c) 같은 비밀로 mismatch 보고 · 틀린 claim 5번으로 그 창을 닫는 방해 — m5tc T5(누구나 5번)보다 좁다 (d) 토큰은 0(claim proof 는 코드 키가 있어야 한다) (e) **같은 비밀로 직접 신청해 그 행의 이름 · os · 판 · 역할을 바꾸고 자기 출발 주소를 `addrs` 에 더한다**(직접 신청은 그 신청의 값으로 행을 갱신한다, §4.4) — 기기 비밀을 받은 쪽(기기가 LAN 모드로 신청한 서버, 위장 `_rcm._tcp` 포함) · 기기 ↔ 서버 경로 위 엿보기 모두. 얻는 것은 관리자의 눈 속임뿐: 토큰은 여전히 기기 화면의 코드가 있어야 하고(창의 이름은 관리자가 대화상자에서 정한다), 진짜 기기는 2초마다 자기 값으로 다시 갱신한다. 관리자가 볼 단서: 행의 `changed_since_first`(처음 직접 신청과 다른 이름 · os · 판 · 역할 · 출발 주소가 온 적이 있으면 그 칸 이름, 한번 서면 그대로) 와 「처음 본 때」 를 목록 · 대화상자에 보인다(427, §4.6). 같은 기기가 망을 옮겨도(와이파이 → 유선) `addr` 가 서므로 이 표시는 경고이지 거절 사유가 아니다(Q6 거절 없음) | 397 · 416 · 420 · 427 | LF62 · LF80 · LF120 · LF121 |
| T17 | 평문 LAN 엿보기: 관리자 브라우저 ↔ 서버, 기기 ↔ 서버 | S5 · S1 | 코드는 admin 요청 본문에만, 응답 · 로그 · 목록에 없다. 대화상자의 평문 경고 · Tailscale 권고. claim 에는 코드와 함께 기기 비밀도 있어야 한다 | 두 경로를 다 엿본 쪽은 엿본 코드 · 기기 비밀 · `window_id`(201 응답)로 창이 열린 동안 claim 을 먼저 낼 수 있다 — m5tc T4(d)(코디네이터 밖에서 친 `rcm pair` 의 201 과 admin 토큰)와 같은 급. 기기 ↔ 서버만 엿본 쪽은 T16 (b)(c) 와 같다 | 397 · 414 · 420 | LF38 |
| T18 | knock id 를 본 쪽(mDNS 는 공개, 웹 목록 · `POST /pair` 본문에도 있음) | S5 | knock id 는 기기 비밀의 sha256 앞 32자라 id 로 비밀을 만들 수 없다. 기기 비밀이 없는 신청은 `waiting` 과 같은 바이트, claim · mismatch 는 같은 404 이고 어느 창의 상태 · 실패 수도 바뀌지 않는다. claim 은 코드 키 증명 · 창당 5회 | 없음 — 그 기기의 비밀이 새지 않는 한(새는 길은 T16 · T17) | 397 · 416 · 420 | LF10 · LF86 · LF87 · LF88 |
| T19 | knock 에 내부 장비 주소를 실어 서버가 대신 요청하게(SSRF, 서버 쪽) | 내부망 | knock 레코드 · 본문에 주소 칸이 없다. 목록의 주소는 패킷 출발 주소(표시용). 서버는 기기 쪽 어떤 주소로도 연결하지 않는다 — 승인 전 · 뒤 모두 | 없음 | 404 · 407 | LF32 |
| T20 | 조회자 기록 오염(출발 주소 위조 · 폭주) | 가용성 · 관리자의 판단 | 서비스 PTR · ANY 질의만 센다(394). 상한 32 · 가장 오래 안 보인 것부터 밀어냄 + 밀어낸 수 · 같은 주소 2초 접기 · 서버 자신과 127/8 제외 · 메모리만 | 기록은 정보이지 증거가 아니다(UDP 출발 주소는 위조 가능) — 화면과 문서에 그렇게 적는다 | 394 · 419 | LF20 · LF47 · LF70 · LF71 · LF84 |
| T21 | 같은 망, 가짜 `_rcm._tcp` 레코드의 A 가 내부 주소(공유기 관리 화면 · 다른 기기의 HTTP)를 가리킴 — 기기 쪽 아웃바운드 | 내부망 · 기기 비밀 | LAN 모드 기기는 찾은 코디네이터 최대 8곳(F23)에만, 경로 `/pair/knock` 고정, 1 KiB 이하의 고정 꼴 JSON, 2초마다, 리디렉트를 따르지 않고(m5tc 309) 응답은 4096 바이트까지만 읽는다. 코드 · 토큰은 싣지 않는다. `--server` 를 주면 이 길이 없다 | 기기가 공격자가 고른 LAN 주소 · 포트로 작은 POST 를 2초마다 보낸다 — m5tc 의 `rcm setup --pair` 자동 후보 · 짝지은 `auto` 의 hello 후보 8개(T14)와 같은 급. 받는 쪽은 기기 비밀을 얻는다(T16 (b)(c)) | 404 · 420 | LF73 |
| T22 | 같은 망, 익명 knock 쓰기 홍수(직접 신청 · claim) | 가용성 · 서버 메모리 | 출발 주소별 10초 40번 · 전체 10초 400번(두 라우트가 같은 칸), 넘으면 본문을 읽기 전에 429 + `Retry-After: 10` + 연결 닫기(421). 429 로 거절한 요청은 칸에 세지 않는다 — 한 주소의 홍수가 전체 칸을 채워 다른 주소를 막지 못하게(426). 10초 창이 바뀌면 표를 비운다(표 크기 ≤ 400). 거절은 요약 로그 줄로 남긴다 — 60초에 많아야 한 줄, 그 창에서 가장 많이 거절된 출발 주소와 수(426). 주소당 4행 · 목록 32(419 · 425). scrypt 0(T5) | **한 주소의 홍수**는 그 주소만 막는다. **여러 주소의 지속 홍수**(주소 10개 이상이 저마다 40번을 채움 — 같은 망의 한 기계도 주소를 여럿 쓸 수 있다)가 이어지는 동안에는 전체 칸이 매 창 차서 **정당한 기기도 그동안 붙지 못할 수 있다**: 기기는 끝나지 않고 `Retry-After` 마다 다시 묻고(LF107 · LF119), 60분 뒤 포기한다(LF69). 전체 칸은 서버 하나의 칸이라 기기가 `--server`(Tailscale 같은 믿을 수 있는 망의 주소 포함)로 와도 같은 칸을 쓴다 — `--server` 는 위장 서버 길(T16 · T21)을 없앨 뿐 이 상한은 피하지 못한다. 처방: 서버 로그의 거절 요약 줄(426)로 출발 주소를 찾아 그 기계를 망에서 뺀다. 그동안은 이 상한이 걸리지 않는 기존 길 — 코디네이터에서 `rcm pair`, 기기에서 `rcm setup --pair`(hello · exchange 에는 속도 상한을 더하지 않는다, 421 · F46) — 로 붙인다. 프록시 · NAT 뒤에서 한 주소를 나눠 쓰는 기기들은 주소 상한(40 ≈ 기기 다섯)을 나눠 쓴다 | 419 · 421 · 425 · 426 | LF96 · LF97 · LF98 · LF107 · LF115 · LF116 · LF117 · LF118 · LF119 |

### 4.2 knock 와이어 (결정 397 · 398 · 404 · 407 · 409 · 420 · 421)

순수 계산은 새 모듈 `src/remote_ci_monitor/core/knock.py` 에 둔다(PR1). 새로 만드는 암호 계산은 없다. `core/pairing.py` 의 `enc` · `pair_mac` · `pair_code_key` · `clean_pair_label` · `HEX64_RE` · `PAIR_ID_RE` · `WINDOW_ID_RE` 위에 새 라벨만 더한다(F48).

| 항목 | 정한 것 |
|---|---|
| 기기 비밀 · knock id | 기기 실행마다 `knock_secret = secrets.token_hex(32)`(소문자 hex 64자). `knock_id = knock_id_of(knock_secret)` = `hashlib.sha256(enc("rcm-knock-id-v1", knock_secret)).hexdigest()[:32]`(소문자 hex 32자, `PAIR_ID_RE` 꼴, 라벨 상수 `KNOCK_ID_LABEL`). 표지 `short` = knock id 앞 6자. knock id 는 공개(mDNS TXT · 웹 목록 · `POST /pair` 본문 · 로그). 기기 비밀은 기기가 보내는 `POST /pair/knock` · `POST /pair/knock/claim` 본문에만 있다 — mDNS · 기기 화면 · 기기 로그 · 설정 파일 · 서버 응답 · 서버 로그 · 서버 목록에 없다. 서버는 받을 때 파생만 하고 비밀을 두지 않는다(결정 420) |
| 기기의 코드 | 실행마다 `pairing.new_code()`(10자 base32, `pairing.py:199`), 화면 표시 `format_pair_code`(`ABCDE-FGHJK`). 코드 키 = `pair_code_key(code)`(scrypt, 실행에 한 번). 코드는 인자 · 환경 변수 · 파일 · mDNS · HTTP 어디에도 없다 |
| mDNS 서비스 | `_rcm-knock._tcp.local.`(상수 `KNOCK_SERVICE`, `core/mdns.py` 의 `SERVICE` 옆). 인스턴스 `<라벨>-<short>._rcm-knock._tcp.local.`, 라벨 = `clean_pair_label(host_name)` 을 63바이트 안으로 자른 것(비면 `rcm`) |
| knock 레코드 | PTR(서비스 → 인스턴스, TTL 4500) + TXT(인스턴스, TTL 120, cache-flush). SRV · A 없음 — 기기는 어떤 포트도 열지 않는다. goodbye = 같은 PTR · TXT 를 TTL 0 으로. 답하는 질의: `KNOCK_SERVICE` 의 PTR/ANY · 자기 인스턴스의 TXT/ANY(`should_answer_knock`) |
| TXT 키 | 정확히 `v`(`"1"`) · `id`(knock id — 기기 비밀이 아니다) · `name`(호스트 이름 첫 조각, 제어 · bidi 제거, ≤64 코드 포인트 · `name=` 포함 255바이트 안) · `os`(`macos` · `linux` · `wsl` · `other`) · `ver`(rcm 버전, ≤32) · `role`(`worker` · `client`). 사용자 이름 · 경로 · 토큰 · 코드 · 기기 비밀 없음. 패킷 ≤ 512 바이트(F19) |
| 읽기(`knocks_from_records`) | PTR 이름이 `KNOCK_SERVICE` 인 것만, TXT 의 `v == "1"` 이고 `id` 가 hex32 인 것만. 깨진 TXT 항목은 버린다. 값은 `clean_text`(F39)로 다시 정리. TTL 0 PTR = 떠남 |
| 처리 순서(두 익명 라우트 공통) | ① 속도 상한(출발 주소 = 소켓 상대 주소 `client_address[0]` · 전체, 결정 421): 넘으면 본문을 읽지 않고 429 `{"error": "too many knock requests — try again in a few seconds", "code": "knock_rate_limited"}` + `Retry-After: 10` + 연결 닫기 ② `_pair_body("bad knock request", "bad_knock_request")`(F11): 1 KiB 초과 413, UTF-8 아님 · JSON 아님 · 깊이 초과는 400 ③ 키 집합 · 꼴 검사: 아니면 400 `{"error": "bad knock request", "code": "bad_knock_request"}`(고정 바이트, **창을 찾기 전** — 창이 열렸든 없든 같은 바이트, 어느 창의 실패 수도 안 바뀜) ④ `knock_id = knock_id_of(knock_secret)` ⑤ 라우트별 처리 |
| 직접 신청 `POST /pair/knock`(익명) | 본문 ≤ 1 KiB, 키 집합이 정확히 `{"v": 1, "knock_secret": <hex64>, "host_name": <0~64 코드 포인트, 엄격한 UTF-8>, "os": <위 넷 중>, "version": <^[0-9A-Za-z.+-]{1,32}$>, "role": "worker"\|"client", "nonce": <hex64>}` — `knock_id` 키는 없다(있으면 ③ 의 400). ⑤: 목록 행 갱신(4.4, 확인된 행 · `via` 에 `direct`) → 창 잠금 안에서 `knock_id` 에 묶인 열린 · 만료 전 창이 있으면 200 `{"v": 1, "state": "ready", "window_id": <hex16>, "kind": "worker"\|"client", "pool": <str\|null>, "proof": pair_mac(코드 키, "rcm-knock-ready-v1", knock_id, nonce, window_id, kind, pool 또는 "")}`, 아니면 200 `{"v": 1, "state": "waiting"}`. **`waiting` 바이트는 하나**: 창 없음 · 다른 knock id 의 창만 열림 · 그 id 의 창이 닫힘/만료/쓰임 · 목록 상한 때문에 행을 넣지 못함 모두 같다. scrypt 를 부르지 않는다(HMAC 하나, T5) |
| claim `POST /pair/knock/claim`(익명) | 본문 ≤ 1 KiB 둘 중 하나. (가) `{"v": 1, "knock_secret": <hex64>, "window_id": <hex16>, "host_name", "worker_nonce": <hex64>, "proof": pair_mac(코드 키, "rcm-knock-claim-v1", knock_id, window_id, kind, host_name, worker_nonce)}` (나) mismatch 보고 `{"v": 1, "knock_secret": <hex64>, "window_id": <hex16>, "mismatch": true}`. 둘이 섞이거나 꼴이 틀리면 ③ 의 400. ⑤: 창 잠금 안에서 `window_id` 의 창이 열림 · 만료 전 · `win.knock_id == knock_id`(파생 값) 이 **모두** 참이 아니면 404 `{"error": "no open pairing window for that code", "code": "no_pairing_window"}`(교환과 같은 고정 바이트) — 이때 **어느 창의 실패 수 · 상태도 바뀌지 않는다**(다른 knock 창 · CLI 창의 `window_id` 를 댄 경우 포함). (가) 증명이 틀리면 그 창 `failures += 1`, 5번째에 `too_many_wrong_codes`, 같은 404. 맞으면 교환과 같은 처리(F6: 이름 · `name_taken` 409 · 행 쓰기 · 저장 실패 503 `pair_failed`(창 `closed` · `reason: pair_failed`) · `used`) → 200 `{"v": 1, "name", "kind", "pool", "presets_count", "token", "pair_secret", "server_nonce", "mac": pair_mac(코드 키, "rcm-knock-response-v1", knock_id, window_id, kind, host_name, worker_nonce, server_nonce, name, pool 또는 "", presets_count 10진 또는 "", token, pair_secret)}`. (나) 창을 `closed` · `reason: code_mismatch` 로 닫고 200 `{"v": 1, "state": "closed", "reason": "code_mismatch"}`(pool · kind 없음) |
| 익명 답에 실리는 것 | 기기 비밀 없는 쪽이 받을 수 있는 것: `waiting` · 400 · 404 · 413 · 429 의 고정 바이트뿐. `window_id` · `kind` · `pool` · ready proof 는 그 knock id 의 기기 비밀을 낸 신청에만, 토큰 · `pair_secret` 은 코드 키 증명까지 맞은 claim 에만 |
| 기기의 검증 | ready: `proof` 가 자기 코드 키로 계산한 값과 `compare_digest` 로 같을 때만 다음으로. 다르면 그 `window_id` 에 mismatch 보고 **한 번**(기기 비밀과 함께), claim proof 는 보내지 않는다. claim 200: 형식 · `kind` 가 ready 의 kind 와 같음 · MAC 이 맞을 때만 저장(m5tc 301 과 같은 규칙) |
| 리디렉트 · 응답 한도 · 429 | 기기의 knock · claim 은 3xx 를 따르지 않는다(m5tc 309), 응답은 `PAIR_RESPONSE_MAX_BYTES`(4096, `client.py:103`) 안에서만 읽는다. 429 는 `Retry-After`(없거나 깨지면 10초, 최대 60초) 동안 그 서버로 보내지 않고 다시 시도 |
| 새 라벨 | `rcm-knock-id-v1` · `rcm-knock-ready-v1` · `rcm-knock-claim-v1` · `rcm-knock-response-v1`(F44 · F54: 0 hits) |

아래는 wire 예시다. 값은 엔트로피를 낮춘 자리 표시이고 `<…>` 는 계산 결과다. PR1 시험이 이 식과 필드 순서를 고정 벡터로 잠근다(LF85).

```
knock_secret = "<hex64>"                                     # 기기만 안다
knock_id     = knock_id_of(knock_secret)                      # 예시 자리 표시: "00112233445566778899aabbccddeeff"
             = sha256(enc("rcm-knock-id-v1", knock_secret)).hexdigest()[:32]
short        = "001122"
code         = "ABCDEFGHJK"   (기기 화면: ABCDE-FGHJK)
code_key     = pair_code_key("ABCDEFGHJK")                     # scrypt, m5tc 4.2.1 과 같은 매개변수

mDNS (기기 → 224.0.0.251:5353, 질의에 대한 답)
  PTR  _rcm-knock._tcp.local.  → mac-mini-001122._rcm-knock._tcp.local.   TTL 4500
  TXT  mac-mini-001122._rcm-knock._tcp.local.  "v=1" "id=00112233445566778899aabbccddeeff"
       "name=mac-mini" "os=macos" "ver=0.15.0" "role=worker"            TTL 120

POST /pair/knock
  {"v": 1, "knock_secret": "<hex64>", "host_name": "mac-mini",
   "os": "macos", "version": "0.15.0", "role": "worker", "nonce": "<hex64>"}
200 {"v": 1, "state": "waiting"}
200 {"v": 1, "state": "ready", "window_id": "0123456789abcdef", "kind": "worker", "pool": "default",
     "proof": pair_mac(code_key, "rcm-knock-ready-v1", knock_id, nonce, "0123456789abcdef", "worker", "default")}
429 {"error": "too many knock requests — try again in a few seconds", "code": "knock_rate_limited"}   Retry-After: 10

POST /pair/knock/claim
  {"v": 1, "knock_secret": "<hex64>", "window_id": "0123456789abcdef", "host_name": "mac-mini",
   "worker_nonce": "<hex64>",
   "proof": pair_mac(code_key, "rcm-knock-claim-v1", knock_id, window_id, "worker", "mac-mini", worker_nonce)}
200 {"v": 1, "name": "mac-mini", "kind": "worker", "pool": "default", "presets_count": 3,
     "token": "<token>", "pair_secret": "<pair_id>:<hex64>", "server_nonce": "<hex64>",
     "mac": pair_mac(code_key, "rcm-knock-response-v1", knock_id, window_id, "worker", "mac-mini",
                     worker_nonce, server_nonce, "mac-mini", "default", "3", token, pair_secret)}
POST /pair/knock/claim   {"v": 1, "knock_secret": "<hex64>", "window_id": "0123456789abcdef", "mismatch": true}
200 {"v": 1, "state": "closed", "reason": "code_mismatch"}
```

고정 벡터(LF85)의 입력은 위 자리 표시 꼴의 고정값이다. `knock_secret` 은 `"ab" * 32` 같은 값이고 코드 키는 32바이트 고정값이다. 벡터 시험은 scrypt 를 부르지 않는다. 기대 hex 는 PR1 이 한 번 계산해 시험에 적는다. 명세가 얼리는 것은 라벨과 필드 순서, 파생식이다.

### 4.3 knock 창과 기존 짝짓기의 공존 (결정 398 · 416 · 420)

knock 창과 기존 짝짓기 창, 교환이 한 서버에서 함께 도는 규칙이다.

| 항목 | 정한 것 |
|---|---|
| 창을 두는 곳 | 같은 `PairWindows` 목록 · 같은 잠금(F1). `PairWindow` 에 `knock_id: str \| None`(CLI 창은 None) |
| kind 당 하나 | 공유. knock 창이 열린 동안 `rcm pair --worker` 는 오늘 문장의 409(F4, LF26), 관리자 둘이 동시에 열면 201 하나 · 409 하나(LF36) |
| 열기 | `POST /pair`(admin) 본문에 `knock_id`(hex32) 와 `code`(문자열)를 **함께** 주면 knock 창. 하나만 주면 400 `bad_pair_admin_request`(창 0, LF94). `code` 는 `normalize_pair_code` 뒤 `pair_code_shape_ok` 가 아니면 400 `bad_pair_admin_request` — 문장에 보낸 값을 싣지 않는다(창 0, LF95). `knock_id` 가 근처 목록(직접 신청으로 확인된 행이든 mDNS 로만 본 행이든, TTL 안)에 없으면 409 `{"error": "that machine is no longer waiting — search again", "code": "device_gone"}`(창 0, LF68). 그 밖의 규칙(kind · pool · name · replace · ttl · 501 · `pair_unreachable` · `name_taken`)은 CLI 창과 같다 |
| 201 | 같은 키 집합 + `knock_id`. knock 창의 `code` 는 null — 서버가 만들지 않은 코드를 돌려주지 않는다(LF4) |
| 교환(`/pair/exchange`) | knock 에 묶이지 않은 창만 본다. knock 창이 열린 동안 CLI 교환은 404 이고 knock 창의 실패 수는 그대로(LF65) |
| knock · claim | 기기 비밀에서 파생한 knock id 에 묶인 창만 본다. 다른 knock id 의 창 · CLI 창의 `window_id` 를 대면 404 이고 그 창은 열린 채 실패 수 그대로(LF87 · LF88) |
| `GET /pair` | 창마다 `knock_id` 를 더한다(기기 비밀은 없다). `reason` 값 집합에 `code_mismatch` 를 더한다(`expired` · `too_many_wrong_codes` · `cancelled` · `pair_failed` · `code_mismatch`) |
| 취소 | `POST /pair/cancel`(오늘 그대로)이 knock 창도 닫는다 — `rcm pair --cancel --worker` 포함(LF26) |
| mismatch | 그 knock id 의 기기 비밀이 맞는 보고 **하나**로 창을 바로 닫는다(`code_mismatch`). 기기 비밀이 없으면 404 이고 창은 그대로(LF87). 버린 안: 별도 카운터 3회에 닫기 — 기기 비밀을 요구하면 닫을 수 있는 쪽은 이미 claim 5번으로도 닫을 수 있는 쪽(T16 (c))이라 카운터가 막는 것이 없고, 관리자의 오타가 몇 번의 신청 주기 동안 「기다림」 으로 보인다(결정 416) |
| 로그 | 열기: `pair: <kind> window opened by <admin> for nearby machine <정리한 이름> (<short>) until <iso> (pool <p>)`. 성공: 오늘 줄(F6) 끝에 ` — knock <short>`. mismatch: `pair: <kind> window for <정리한 이름> (<short>) closed — the machine reported a different code`. 코드 · 코드 키 · 토큰 · `pair_secret` · 기기 비밀 없음(LF39 · LF102) |

### 4.4 근처 목록 · 검색 · 조회자 (결정 394 · 395 · 402 · 403 · 405 · 406 · 419 · 421 · 422 · 425 · 426 · 427)

3판에서 고친 행은 행 키, 「갱신 — 직접 신청」, 「크기 상한」 의 (2), 밀어냄 순서, `devices_truncated`, 속도 상한이다. 행 키에는 `changed_since_first` 칸을 더했다. 밀어냄 순서는 목록 상한과 주소 상한의 두 행으로 나눴고 `changed_since_first` 행과 거절 기록 행은 새로 더했다. 나머지 행은 2판 그대로다.

새 I/O 모듈 `src/remote_ci_monitor/nearby.py` 를 둔다(PR3). 이 모듈에는 `NearbyList`(행 · 잠금 · 상한 · 밀어냄)와 `ViewerLog`, 백그라운드 스레드 하나로 도는 `SearchRunner`, 시각을 주입받는 고정 창 속도 상한 `KnockRateLimiter`(F47)가 있다.

| 항목 | 정한 것 |
|---|---|
| 행 키 | knock id. 칸: `id` · `short` · `name` · `os` · `version` · `role` · `addrs`(출발 주소, 최대 4, 처음 본 순서 — 다섯째부터는 넣지 않고 `changed_since_first` 의 `addr` 만 켠다) · `via`(`mdns` · `direct` 의 부분집합) · `first_seen` · `last_seen` · `stale` · `name_taken` · `changed_since_first`(아래, 결정 427) · `window`(그 knock id 에 묶인 가장 최근 창 `{id, kind, state, reason, expires_at}` 또는 null). 기기 비밀은 칸이 아니다. 서버 안에서만 행마다 **처음 직접 신청의 값**(이름 · os · 판 · 역할 · 출발 주소)을 둔다(와이어에 싣지 않는다) |
| `changed_since_first` | 문자열 목록, 고정 순서 `name` · `os` · `version` · `role` · `addr` 의 부분집합, 보통은 `[]`. 직접 신청이 처음 직접 신청의 값과 다른 칸을 싣고 오면 그 칸 이름을 더하고(`addr` = 출발 주소가 처음 직접 신청의 출발 주소와 다름), **한번 서면 행이 지워질 때까지 그대로**(진짜 기기가 2초 뒤 원래 값으로 돌려놓아도 남는다). mDNS 답은 이 칸을 바꾸지 않는다(확인되지 않은 행은 직접 신청이 없어 늘 `[]`, 확인된 행에는 422). 근거: 기기 한 실행은 이름 · os · 판 · 역할을 바꾸지 않으므로 다른 값 = 망을 옮긴 같은 기기(`addr` 만) 또는 기기 비밀을 아는 다른 쪽(T16 (e)). 버린 안: 처음 값을 고정하고 뒤 신청의 값을 버리기 — LAN 모드 기기는 여러 서버에 동시에 신청하므로 위장 서버가 받은 비밀로 진짜 서버에 먼저 닿으면 가짜 값이 고정된다(먼저 닿은 쪽 경쟁). 결정 427 |
| 확인된 행 | `via` 에 `direct` 가 있는 행 = 그 knock id 의 기기 비밀로 직접 신청이 한 번이라도 온 행(파생이 맞아야 그 id 가 나오므로). 별도 칸 없음 |
| 갱신 — 직접 신청 | 기기 비밀이 파생한 knock id 의 행을 만들거나 갱신한다: 이름 · os · 버전 · 역할 = 이 신청의 값, `addrs` 에 출발 주소, `via` 에 `direct`, `last_seen` = 지금. 그 행의 첫 직접 신청이면 처음 값을 남기고, 아니면 처음 값과 견주어 `changed_since_first` 를 더한다(427) |
| 갱신 — mDNS 답 | 행이 없으면 만든다(`via` = `mdns`). 확인되지 않은 행이면 이름 · os · 버전 · 역할 = 마지막 값, `addrs` 에 출발 주소, `last_seen` 갱신. **확인된 행에는 mDNS 답이 아무것도 바꾸지 않는다** — 칸 · `addrs` · `via` · `last_seen` 모두 그대로, TTL 0 답으로도 지워지지 않는다(결정 422, LF89) |
| 낡음 | `last_seen` 에서 `NEARBY_FRESH_SECONDS = 10` 넘으면 `stale: true`, `NEARBY_STALE_SECONDS = 120`(Q8) 넘으면 행을 지운다(읽을 때 지운다). 창이 열린 행도 120초가 지나면 지운다(창은 행과 따로 산다 — 기기는 knock id 로 창을 찾는다) |
| 크기 상한 | 세 상한(결정 419): (1) 검색 한 번의 수집 — `search_knocks` 가 서로 다른 knock id `NEARBY_SEARCH_COLLECT_MAX = 128`(= 4 × `NEARBY_LIST_MAX`)개까지만 모으고 나머지 답은 버린다 (2) 출발 주소당 행 `NEARBY_ROWS_PER_ADDR = 4` — 그 주소를 `addrs` 에 가진 행이 이미 4개일 때 그 주소에서 **새** knock id 가 오면 아래 「주소 상한의 밀어냄」 순서로 그 주소의 행 하나를 밀어내고 넣는다. 밀어낼 행이 없으면 넣지 않는다(직접 신청이면 답은 `waiting` 바이트 그대로, 결정 425) (3) 목록 `NEARBY_LIST_MAX = 32` — 꽉 찼을 때 새 행이 오면 하나를 밀어낸다 |
| 밀어냄 순서 — 목록 상한 (3) | 도착 종류로 가른다(주소 상한과 같은 원칙, 결정 422 · 425). 직접 신청: ① mDNS 로만 본 행(확인되지 않은 행) 가운데 `last_seen` 이 가장 오래된 것 ② 없으면 `stale`(10초 넘게 신청 없음)인 확인된 행 가운데 `last_seen` 이 가장 오래된 것 ③ 없으면 넣지 않는다(`waiting` 바이트 · `devices_truncated` +1). mDNS 답: ① 만 — mDNS 답은 확인된 행을 밀어내지 못한다. **열린 창에 묶인 행은 밀어내지 않는다**(kind 당 하나라 많아야 둘). 결정 419 |
| 주소 상한의 밀어냄 — (2) | 그 주소를 `addrs` 에 가진 행 가운데에서만 고른다. **열린 창에 묶인 행은 고르지 않는다.** 새 id 가 **직접 신청**(기기 비밀, TCP)으로 왔으면: ① 그 주소의 확인되지 않은 행(mDNS 로만 본 행) 가운데 `last_seen` 이 가장 오래된 것 ② 없으면 그 주소의 확인된 행 가운데 **`stale`(마지막 신청에서 `NEARBY_FRESH_SECONDS = 10` 초 넘게 지남)인 것** 중 `last_seen` 이 가장 오래된 것 ③ 없으면(그 주소의 확인된 행이 모두 2초마다 신청 중이거나 창에 묶임) 넣지 않는다 — `waiting` 바이트, `devices_truncated` +1. 새 id 가 **mDNS 답**으로 왔으면 ① 만 — 확인된 행은 mDNS 답으로 밀리지 않는다(422 의 원칙: 직접 신청으로 확인된 행이 mDNS 로만 본 행보다 앞선다). 결정 425. 근거(③ 의 거절 vs 가장 오래된 확인 행 밀어내기): (가) **같은 기기 재시작** — 실행마다 기기 비밀이 새것이라 새 id 가 된다. 옛 실행은 신청을 멈췄으므로 그 행은 10초 뒤 `stale` 이 되고, 새 실행은 2초마다 다시 묻기 때문에 늦어도 10초 안에 ② 로 들어온다(LF112) (나) **NAT 뒤 여러 기기**(한 주소 뒤에서 다섯 대 이상이 동시에 기다림) — 살아 있는 네 행을 밀어내지 않으므로 목록이 2초마다 바뀌지 않고(가장 오래된 확인 행을 늘 밀어내면 다섯 대가 서로를 번갈아 밀어 관리자가 누르려던 줄이 사라지고 `device_gone` 409 가 난다), 다섯째는 넷 가운데 하나가 연결돼(claim 성공 행은 바로 지운다) 빠지거나 멈춘 뒤 10초 안에 들어온다(LF113) (다) 같은 주소에서 실제 TCP 로 기기 비밀 넷을 2초마다 신청하는 쪽은 ③ 으로 그 주소의 다섯째 기기를 가릴 수 있다 — 같은 호스트 · 같은 NAT 뒤에서만 가능하고, 「늘 밀어냄」 안에서는 같은 쪽이 새 id 로 진짜 행을 2초마다 밀어낼 수 있어 더 나쁘다(T15 남는 위험). 버린 안: 늘 거절(2판 — 위조 mDNS 행 넷이 그 주소의 진짜 직접 신청을 가린다, 2라운드 MED · 재시작 뒤 옛 행이 120초 동안 자리를 잡는다) · 늘 가장 오래된 확인 행 밀어내기((나) 의 번갈아 밀기 · (다)) |
| `devices_truncated` | 정의 하나: 서버가 시작한 뒤 위 세 상한 때문에 **목록에 넣지 못했거나 목록에서 밀려난 knock 답 · 신청의 수**((1) 버린 답 + (2) 주소 상한에서 넣지 못한 새 id + 주소 상한으로 밀려난 행 + (3) 목록 상한으로 밀려난 행). 같은 knock id 가 여러 번 세질 수 있다(기기 수가 아니다). 재시작하면 0. 1판의 「마지막 검색 기준」 은 버린다 |
| 떠남 | TTL 0 답을 받으면 mDNS 로만 본 행을 지운다(확인된 행은 그대로). claim 성공 행은 바로 지운다 |
| `name_taken` | `clean_pair_label(name)` 이 이미 있는 토큰 이름이면 true(LF40) |
| 검색 | `POST /pair/nearby/search`(admin, 본문 ≤ 1 KiB, 비어도 된다) → 이미 도는 검색이 있으면 그 상태를, 없으면 새로 시작한 상태를 바로 202 `{"v": 1, "search": <search 문서>}`. 검색은 백그라운드 스레드 하나가 `mdns.search_knocks(timeout=NEARBY_SEARCH_SECONDS, limit=NEARBY_SEARCH_COLLECT_MAX)` 를 부른다(동시 묶음 1, Q8). 요청 스레드는 기다리지 않는다(F36) |
| `search_knocks` | PR1 의 새 함수(`mdns.py`): 임의 포트 질의 소켓, `_rcm-knock._tcp.local.` PTR 질의를 0 · 0.4 초에 두 번(LAN + 루프백, `_send_query` `mdns.py:357` 와 같은 규칙), 시한 동안 답을 모아 `KnockSearch(found, error, dropped)` 를 돌려준다. `found` 는 서로 다른 knock id 최대 `limit` 개(각 답의 출발 주소 포함), `dropped` 는 `limit` 을 넘어 버린 새 id 답 수. 소켓을 못 열거나 질의를 하나도 못 보냈으면 `error` = errno 이름(`EHOSTUNREACH` 등), 깨진 패킷은 건너뛴다(traceback 없음). `discover()` 는 바꾸지 않는다 |
| search 문서 | `{"running": bool, "started_at", "finished_at", "ok": bool\|null, "error": str\|null, "hint": str\|null, "found": int\|null}`. 실패면 `ok: false` · `error` · macOS 면 `hint` = `LOCAL_NETWORK_HINT`(F17). 실패를 `found: 0` 으로 그리지 않는다(PLAN fail-open). `found` 는 그 검색이 모은 서로 다른 knock id 수(≤ 128) |
| 목록 읽기 | `GET /pair/nearby`(admin) → 200 `{"v": 1, "advertise": <_advertise_json 모양>, "search": <search 문서 \| 한 번도 안 했으면 null>, "devices": [행…](이름 → 첫 주소 순), "devices_truncated": int, "viewers": {"recorded": bool, "since": iso, "rows": [{"addr", "count", "first_seen", "last_seen"}], "evicted": int}}` |
| 조회자 | 「조회」 = 서버 응답기가 받은 질의 가운데 **`_rcm._tcp.local.` 의 PTR 또는 ANY 질문이 하나라도 있는 것**(PR1 의 순수 판정 `asks_for_service(questions)`, `core/mdns.py`). 서버 인스턴스의 SRV · TXT, 서버 호스트 이름(`.local`)의 A 질의만 있는 패킷은 세지 않는다(F18 (b)). PR1 의 `Responder` 가 그런 질의에서 `on_query(addr)` 를 부르고(속도 상한과 무관, 훅의 예외는 삼킨다, 답 바이트는 그대로), PR3 이 `ViewerLog` 를 그 훅에 건다. 출발 주소만 남기고 포트는 버린다. 제외: 서버 자신의 주소(`local_ipv4s()` 를 `VIEWER_SELF_REFRESH_SECONDS = 60` 마다 다시 읽은 집합) · 127.0.0.0/8. 같은 주소가 `VIEWER_FOLD_SECONDS = 2` 안에 다시 물으면 `last_seen` 만 바꾸고 `count` 는 그대로. 상한 `VIEWER_MAX = 32`, 넘치면 `last_seen` 이 가장 오래된 것을 밀어내고 `evicted += 1`. 메모리만, `since` = 서버 시작. 응답기가 없으면(광고 꺼짐 · 소켓 실패) `recorded: false`(LF59) |
| 속도 상한 | `KnockRateLimiter`(결정 421 고침): 10초 고정 창(`KNOCK_RATE_WINDOW_SECONDS = 10`), 출발 주소마다 `KNOCK_RATE_PER_ADDR = 40`, 전체 `KNOCK_RATE_TOTAL = 400`. 두 익명 라우트(`POST /pair/knock` · `POST /pair/knock/claim`)가 **같은 칸**을 쓴다(LF115). 받은 요청만 센다 — 429 로 거절한 요청은 주소 칸에도 전체 칸에도 더하지 않는다(LF117, 결정 426). 창이 바뀌면 표를 통째로 비운다 → 주소 칸 수 ≤ 전체 상한 400(시험용 읽기 `KnockRateLimiter.tracked_addrs()` → 지금 창의 주소 칸 수, LF116). 근거(값): 기기 하나가 서버 하나에 10초에 보내는 요청 — 신청 5번(`KNOCK_POLL_SECONDS = 2`, 고정 창 경계에 따라 6번) + claim 1번 + mismatch 보고 1번 = 많아야 8. 주소당 40 = 한 주소(NAT · 프록시) 뒤 기기 다섯이 모두 claim · mismatch 까지 보내는 창에서도 넘지 않는 값이고, 평소(5~6번)라면 여섯 대 이상. 주소당 행 상한 4(419)보다 넉넉하므로 한 주소 뒤 다섯째 기기는 429 가 아니라 행 규칙(425 ③)으로 기다린다. 전체 400 = 주소 칸의 10배(2판 200/20 과 같은 비율 — 주소 10개가 함께 채워야 다른 주소가 막힌다), 기기 쉰 대(8번씩) 몫. 비용: 받은 요청 하나 = 1 KiB 이하 JSON 읽기 + sha256 하나 + HMAC 하나(scrypt 0, T5) → 초당 40개 |
| 거절 기록 | 거절은 요청마다 로그를 쓰지 않는다. 표의 주소 칸에 그 창의 거절 수를 함께 둔다(이미 칸이 있는 주소만 — 칸은 받은 요청이 있어야 생긴다. 전체 상한으로 거절된, 칸 없는 주소의 거절은 「전체 상한」 한 칸에 센다. 거절로 새 칸을 만들지 않는다 → 표 크기 그대로). 거절이 생겼는데 마지막 요약 줄에서 `KNOCK_RATE_LOG_SECONDS = 60` 초가 지났으면(또는 서버 시작 뒤 첫 거절이면) `PairingMixin.log`(F56)로 한 줄: `pair: knock requests over the rate limit — refused <n> since <iso>, most from <addr> (<k> in the last 10 s)`(지금 창에서 거절이 가장 많은 주소, 칸 있는 주소가 없으면 `most from — (total limit full)`). `<n>` = 지난 줄 뒤 거절 수 합. 본문을 읽기 전 거절이라 기기 비밀은 줄에 있을 수 없다. 지속 홍수에서 줄 수 ≤ 60초에 1(LF118). 결정 426 |
| 권한 | 두 admin 라우트 모두 `require_admin(self._token())`(F10): 토큰 없음 401, admin 아님 403, Basic 불가. `/api/status` · `/api/machines` · 서버 TXT 에 아무것도 더하지 않는다(LF27) |
| 연결 0 | 이 모듈과 knock 라우트는 기기 쪽 주소로 소켓을 열지 않는다. 검색 질의는 멀티캐스트 그룹으로만 나간다(결정 404) |

### 4.5 기기 쪽 `rcm setup --knock` (결정 396 · 399 · 401 · 412 · 420 · 424)

새 I/O 모듈 `src/remote_ci_monitor/knock_client.py` 를 둔다(PR2). 알림 응답기와 신청 고리, claim 이 여기 있다. 알림 응답기는 PR1 의 `KnockResponder` 다. 이 단계들은 setup 순서(F24)에 끼워 넣는다.

| 단계 | 정한 것 |
|---|---|
| 인자 | `rcm setup --role worker\|client --knock [--server URL] [--pool P] [--lanes N] [--config PATH] [--force] [--yes]`. `--knock` 와 `--pair` 함께 → 2. role 이 worker · client 가 아니면 2(F29 규칙). `--yes` 에도 `--server` 는 필요 없다 |
| ⓪ | scrypt 없음 → 2(`PAIR_NO_SCRYPT`, F24 와 같은 자리, LF82) |
| ① | `_plan` · `_refuse_symlinked_pair_config` · `_check_free`: 대상 설정이 있고 `--force` 없음 → 2, 알림 · 신청 0(LF81) |
| ①′ 비밀 · 코드 | `knock_secret`(hex64) · `knock_id = knock_id_of(knock_secret)` · 코드 · 코드 키를 만든다. 기기 비밀은 어떤 출력 · 로그 · 파일에도 쓰지 않는다(LF103) |
| ② 표시 | stdout 에 한 번: `this machine: <이름> · <os> · rcm <ver> · asks to be a <role>` / `code: ABCDE-FGHJK  — type it on the coordinator's web page (Nearby tab), next to <이름> · <short>`. 그다음 stderr: (LAN 모드이고 `_in_wsl()` 참이면 맨 먼저 한 번) `warning: <WSL_MULTICAST_HINT> — pass --server <URL> if no coordinator shows up`(F49, LF104) / `waiting for a coordinator to connect this machine (Ctrl-C to stop)` + `--server` 면 ` — asking <URL>`, 아니면 ` — announcing on this network`. 평문 경고는 `pair_url_warnings`(F38) |
| ③ 알림 | `--server` 없으면 knock 응답기를 띄운다. 첫 송신이 `BLOCKED_CODES` 로 실패하면 「waiting」 줄을 찍기 전에 종료 1: `cannot send on this network: <errno> — <LOCAL_NETWORK_HINT(macOS)> — or pass --server <URL>`(LF33). `--server` 가 있으면 mDNS 알림은 하지 않는다(직접 신청만) |
| ④ 신청 | `--server` 면 그 URL 하나. 아니면 `discover()` 를 `KNOCK_REDISCOVER_SECONDS = 30` 마다 다시 불러 찾은 코디네이터 최대 8개(F23). 각각에 `KNOCK_POLL_SECONDS = 2` 마다 `POST /pair/knock`(본문에 기기 비밀, nonce 매번 새로). 연결 실패 · 5xx 는 다시 시도하고 경고는 URL 마다 600초에 한 번. 429 는 `Retry-After` 동안 그 URL 에 보내지 않는다(LF107). 옛 서버(404 이고 본문 `code` 가 없음)는: `--server` 면 종료 1 `the server at <URL> does not accept knocks (rcm older than this) — upgrade rcm there, or use rcm pair there and rcm setup --pair here`(LF74), LAN 모드면 그 URL 을 빼고 로그 한 줄 |
| ④′ 찾은 수(LAN 모드) | 찾기마다 찾은 코디네이터 수가 바뀌면 stderr 한 줄 `found <n> coordinator(s) on this network: <URL>, …`. 0 이면 `found 0 coordinators on this network — pass --server <URL> if the coordinator is elsewhere` 를 첫 찾기 뒤 바로, 그 뒤 0 인 동안 `KNOCK_NONE_FOUND_EVERY_SECONDS = 120` 마다 다시(결정 424, LF105). 「알리는 중」 만 보이고 아무도 듣지 않는 상태를 화면에 남기지 않는다 |
| ⑤ ready | proof 검증(4.2). 틀리면 mismatch 보고 한 번(기기 비밀과 함께) · 출력 `the coordinator at <URL> opened a window for this machine with a different code — check the code typed there` · 계속 기다린다(LF62). 맞으면: `kind` 가 `--role` 과 다르면 출력 `the coordinator chose <kind> for this machine (you asked for <role>)` 뒤 그 kind 로 ① 을 다시 한다(파일 검사 포함, 토큰 0 상태, LF64). `--pool P` 를 줬고 ready 의 pool 과 다르면 claim 하지 않고 종료 2 `--pool P differs from the coordinator's pool '<p>' — nothing was issued`(LF75) |
| ⑥ claim | 4.2 의 claim(기기 비밀 + 코드 키 증명). 200 의 검증 실패 → 저장 0 · 종료 1(m5tc 문장 재사용 `… does not know this code … nothing was saved`, LF80). 409 `name_taken` → 종료 1 + 이름 · `--replace` 안내 없음(관리자가 웹에서 replace 를 고른다). 404 → 창이 닫혔다(취소 · 만료) → 출력 한 줄 뒤 계속 기다린다 |
| ⑦ 쓰기 · 주소 확인 · 보고 | `_paired_config` · `_write` · `_address_check` · `_report`(F27). 서버 URL 은 신청한 그 URL(LAN 모드면 `Found.address`) |
| 끝 | 성공 · 실패 · Ctrl-C 모두 알림 응답기를 멈추며 goodbye 를 보낸다(LF44). 성공 0 · Ctrl-C 130(파일 없음, LF79) · `KNOCK_GIVE_UP_MINUTES = 60` 동안 아무도 연결하지 않으면 종료 1 `no coordinator connected this machine within 60 minutes — run it again`(파일 없음, LF69) |
| 코디네이터 둘(Q7) | 먼저 검증되는 ready 하나만 claim 하고, 성공하면 다른 서버로의 신청을 멈춘다. 다른 창은 쓰이지 않은 채 만료(LF9) |

### 4.6 웹 탭 「근처 기기」 (결정 395 · 400 · 413 · 414 · 415 · 427)

3판에서 목록 행에 「처음 본 때」 와 바뀜 표지를, 연결 대화상자 행에 바뀜 경고를 더했다(결정 427). 나머지 행은 2판 그대로다.

PR4 가 `web/app.js` · `web/i18n.js` · `web/index.html` · `web/style.css` 를 고친다. 서버가 보낸 글은 번역하지 않고 그대로 보인다. 화면 글은 한국어를 먼저 쓴다.

| 항목 | 정한 것 |
|---|---|
| 경로 · nav | `#/nearby`. `navModel` 에 `admin` 을 넘겨 admin 이면 링크 `nav.nearby`(ko 「근처 기기」 · en "Nearby")를 더하고 저장소 · 보관함이 없어도 nav 를 보인다(LF51). admin 아닌 사람에게 링크 없음 |
| admin 아님 | `#/nearby` 를 직접 열면 이유 문장(「admin 토큰이 있어야 근처 기기를 찾고 연결할 수 있다」)과 토큰 단추만. 서버 호출 0, 검색 · 연결 단추 DOM 에 없음(LF29) |
| 머리 | 「검색」 단추 · 마지막 검색 시각 · 상태(검색 중 · 실패(error · hint) · N대). 누르면 즉시 「검색 중」 · 단추 disabled, `GET /pair/nearby` 를 1초마다 `search.running` 이 false 가 될 때까지(LF49). 실패와 0대는 다른 문장(LF12 · LF13) |
| 목록 | 줄마다 이름(한 줄 말줄임, 전문은 `title`) · 표지 · 주소 · OS · rcm 버전 · 원하는 역할 · 경로(mDNS · 직접, `via` 에 `direct` 가 없으면 「mDNS 만(확인 안 됨)」) · 처음 본 때(`first_seen`) · 마지막으로 본 때(낡음 표시) · 「연결」. 빈 칸은 `—`(LF41). `name_taken` 이면 「같은 이름의 토큰 있음」. `changed_since_first` 가 비어 있지 않으면 그 줄에 경고 표지 「처음 신청 뒤 바뀜: <칸 이름들>」(칸 이름 ko: 이름 · OS · 버전 · 역할 · 주소 / en: name · OS · version · role · address), 비어 있으면 표지 없음(LF121, 결정 427). 「이 브라우저에서 숨기기」 → `localStorage` `rcm.nearby.hidden`(knock id 최대 32, 목록에서 사라진 id 는 지운다, Q6) |
| 빈 목록 꼬리말 | 같은 망인지 · 기기에서 `rcm setup --role <worker\|client> --knock` 을 켰는지 · WSL2 기본 NAT 은 멀티캐스트를 못 넘기니 `--server <이 서버 URL>`(LF19) · `advertise.on` false 면 「광고가 꺼져 있어 기기가 이 서버를 찾지 못한다 — 기기에서 `--server <URL>`」(LF77) |
| 연결 대화상자 `#nearby-dialog` | 역할(worker · client, 기본 = 알린 역할) · 풀(worker 만, 기본 `default`) · 이름(기본 = 정리한 이름) · replace(이름이 있을 때만, 명시 체크) · 코드 입력(10자, `ABCDE-FGHJK` 꼴, 같은 정규화 · 형식 규칙을 JS 로, 틀리면 보내지 않는다). ttl 칸 없음(기본 10분). 그 줄의 `changed_since_first` 가 비어 있지 않으면 대화상자 맨 위에 경고: 「이 기기는 처음 직접 신청(<처음 직접 신청한 때 — mDNS 로 먼저 본 행이면 `first_seen` 이 아니라 그 시각>) 뒤 <칸 이름들> 이 바뀌었다 — 같은 기기가 망을 옮겼거나, 기기 비밀을 아는 다른 쪽이 같은 이름표로 신청했다. 기기 화면의 이름 · 표지 <short> 를 다시 확인하라」. 연결은 막지 않는다(거절 없음, Q6 · 결정 400 — 토큰은 여전히 기기 화면의 코드가 있어야 한다, T16 (e)). 보내는 동안 단추 disabled(한 번만 나간다, LF35). 보내자마자 입력값을 비운다. 코드는 `state` · `localStorage` · `sessionStorage` · URL 어디에도 두지 않는다(LF5) |
| 평문 경고 | 페이지가 `https:` 가 아니고 호스트가 루프백 · 100.64.0.0/10 이 아니면 대화상자에 「코드와 admin 토큰이 이 망을 평문으로 지난다 — 코디네이터에서 열거나 Tailscale 주소로 연다」(LF38). 규칙은 F38 과 같다 |
| 창 상태 | 201 뒤 `GET /pair` 를 `NEARBY_WINDOW_POLL_MS = 2000` 마다: 열림(「기기가 받으러 오기를 기다리는 중 · ~<만료>」 + 「취소」 → `POST /pair/cancel {kind, id}`) · used(「연결됨: <이름>」) · closed(이유별 문장: cancelled · expired · too_many_wrong_codes · code_mismatch(「기기가 코드가 다르다고 알렸다 — 기기 화면의 코드를 다시 확인」) · pair_failed). 그 줄의 `via` 에 `direct` 가 없을 때: `advertise.on` 이 true 면 「기기가 아직 이 서버에 묻지 않았다(최대 30초)」, **false 면 「이 서버는 광고가 꺼져 있어 기기가 스스로 찾지 못한다 — 기기에서 `--server <이 서버 URL>` 로 다시 시작」**(LF106) |
| 오류 | 409 `device_gone` · `pair_window_open` · `name_taken` · `pair_unreachable` 은 서버 `error` 를 그대로 보인다 |
| 조회자 절 | 「이 서버를 찾은 컴퓨터」: 주소 · 횟수 · 마지막 시각, `evicted` > 0 이면 「오래된 N개는 지웠다」, `recorded: false` 면 「광고가 꺼져 있어 기록하지 않는다」(「0」 아님, LF77), 「서버를 다시 시작하면 비운다 · 출발 주소는 위조될 수 있다」 |
| 갱신 | 탭이 보이는 동안 `NEARBY_REFRESH_MS = 5000` 마다 `GET /pair/nearby`. 다른 화면으로 가면 멈춘다 |
| 폰 | 390px 에서 가로 넘침 없음(LF30) |
| 시험 스텁 | `window.rcmNearbyApi`(F43 꼴) |

### 4.7 얼리는 계약

3판에서 「와이어 — 새 admin 라우트」 행에 `changed_since_first` 칸과 주소 상한의 밀어냄을 더했다. 「상수」 행에서는 속도 상한 값을 40 · 400 으로 고치고 `KNOCK_RATE_LOG_SECONDS` 를 더했다. 익명 쓰기 표는 그대로다.

머지한 뒤에는 바꾸지 않는 계약이다. 오른쪽 열에 이 계획이 그 계약에서 바꾸는 것을 적었다.

| 계약 | 바뀌는 것 |
|---|---|
| `/api/status` `schema_version` | 그대로 1, 새 키 없음(LF27) |
| `/api/health` · `/api/machines` | 그대로 |
| 서버 mDNS 광고 | 레코드 · TXT 키(`v` · `name` · `lanes`) · 바이트 그대로(LF55) |
| DB | v27 그대로(결정 410) |
| 설정 키 | 새 키 없음(결정 411). `--knock` 이 쓰는 `worker.toml` · `client.toml` 은 `--pair` 와 같은 모양 |
| 새 mDNS 서비스 | `_rcm-knock._tcp.local.`, PTR + TXT, TXT 키 집합(4.2) |
| knock id 파생 | `knock_id = sha256(enc("rcm-knock-id-v1", knock_secret)).hexdigest()[:32]`(결정 420) |
| 와이어 — 새 익명 라우트 | `POST /pair/knock` · `POST /pair/knock/claim` 본문 키 집합(`knock_secret` 포함, `knock_id` 없음) · 응답 · 처리 순서(4.2). 오류 `knock_rate_limited`(429 + `Retry-After`) · 413 · `bad_knock_request`(400) · `no_pairing_window`(404, 교환과 같은 바이트) · `name_taken`(409) · `pair_failed`(503). `waiting` 바이트 하나 |
| 와이어 — 새 admin 라우트 | `GET /pair/nearby` · `POST /pair/nearby/search` 본문 · 응답(4.4), 행 칸 `changed_since_first`(값 집합 · 순서 · 한번 서면 그대로, 427), `devices_truncated` 의 정의(4.4, 주소 상한의 밀어냄 포함 425) |
| 와이어 — 바뀌는 admin 라우트 | `POST /pair` 키 `knock_id` · `code`, 오류 `device_gone`(409), knock 창 201 `code: null` + `knock_id`. `GET /pair` 창에 `knock_id`, `reason` 에 `code_mismatch` |
| MAC 라벨 | `rcm-knock-id-v1` · `rcm-knock-ready-v1` · `rcm-knock-claim-v1` · `rcm-knock-response-v1` 과 필드 순서(4.2) |
| 익명 쓰기 | 아래 표(1판 그대로) |
| CLI | `rcm setup --knock`(4.5 의 인자 · 출력 줄 · 종료 0/1/2/130) |
| 상수 | `NEARBY_SEARCH_SECONDS = 3.0` · `NEARBY_LIST_MAX = 32` · `NEARBY_SEARCH_COLLECT_MAX = 128` · `NEARBY_ROWS_PER_ADDR = 4` · `NEARBY_STALE_SECONDS = 120` · `NEARBY_FRESH_SECONDS = 10` · `VIEWER_MAX = 32` · `VIEWER_FOLD_SECONDS = 2` · `VIEWER_SELF_REFRESH_SECONDS = 60` · `KNOCK_RATE_WINDOW_SECONDS = 10` · `KNOCK_RATE_PER_ADDR = 40` · `KNOCK_RATE_TOTAL = 400` · `KNOCK_RATE_LOG_SECONDS = 60` · `KNOCK_POLL_SECONDS = 2` · `KNOCK_REDISCOVER_SECONDS = 30` · `KNOCK_NONE_FOUND_EVERY_SECONDS = 120` · `KNOCK_GIVE_UP_MINUTES = 60` · 창 수명은 `PAIR_TTL_DEFAULT_MINUTES` · `PAIR_TTL_MAX_MINUTES` 그대로 |
| 웹 | 경로 `#/nearby`, `localStorage` 키 `rcm.nearby.hidden` |

아래는 이 명세가 더하는 익명 쓰기 표다. 잠금 시험은 m5tc §4.7 표와 이 표의 합집합을 `ANON_ACCEPTED` 와 견준다. 표 행의 꼴은 `tests/test_docs_m5tc.py:46-55` 의 정규식에 맞췄다.

| `read_auth` | 익명 쓰기를 받는 (메서드, 라우트) — 이 명세가 더하는 것 | 근거 |
|---|---|---|
| `none` | `POST /pair/knock` · `POST /pair/knock/claim` | 결정 409 |
| `basic` | `POST /pair/knock` · `POST /pair/knock/claim` | 결정 409 |

### 4.8 호환

| 조합 | 결과 |
|---|---|
| 새 기기(`--knock --server`) ↔ 옛 서버(0.14.2) | `POST /pair/knock` 404(경로 힌트, `code` 없음) → 종료 1 안내, 저장 0(LF74) |
| 새 기기(LAN) ↔ 옛 서버 | 그 서버를 빼고 로그 한 줄, 다른 서버를 계속 묻는다 |
| 옛 `rcm discover` · `server = "auto"` ↔ knock 중인 기기 | 다른 서비스 이름이라 보이지 않는다(F18, LF28) |
| 옛 `rcm pair` ↔ 새 서버 | 그대로. `GET /pair` 의 새 키는 무시한다(`cli.py:6088-6100` 은 `id` · `state` · `paired` 만 읽는다) |
| 새 서버의 웹 | 페이지는 서버가 내주므로 언제나 같은 판 |
| 옛 빌드가 새 서버의 knock 창 | 볼 일 없음(웹 · `rcm pair --cancel` 만 닫는다) |

## 5. 작업 분할과 병렬

3판에서 E1~E3 의 결정 범위를 394~427 로 고쳤다. PR3 · PR4 · PR5 행의 내용 칸에는 새 시나리오와 결정 425~427 의 일을 더했다. owns · shared · 머지 순서 · 레인 칸과 겹치는 파일 표는 그대로다.

PR0 은 이 명세 PR 이다(브랜치 `docs/m5w-lan-find-and-connect-workplan`). PR0 의 PLAN 편집은 마지막 격리 라운드가 끝난 뒤 마지막 커밋으로 넣는다. PR0 이 고칠 줄은 아래와 같다.

| # | 파일:줄 | 지금 | 바꿀 것 |
|---|---|---|---|
| E1 | `PLAN.md:1` · 머리 판 줄(`:16` 다음) | 「(v2.15, 2026-11-26)」 | 다음 판 번호 · 날짜, 머리 인용에 M5w 한 줄(명세 `docs/m5w-workplan.md` · 결정 394~427 · DB v27 그대로) |
| E2 | `PLAN.md` 「마일스톤과 완료 기준」 M5t-c 줄(`:636`) 다음 | 없음 | 「M5w — 같은 망 기기 찾기와 웹에서 연결(계획 2026-12-01, 명세 `docs/m5w-workplan.md` · 결정 394~427)」 한 줄 요약 |
| E3 | `PLAN.md:760` 결정 번호 안내 문단 | 「… 280~319 · 340~343 은 M5t-c 명세 …」 | 문단 끝에 「394~427 는 M5w 명세 `docs/m5w-workplan.md` §11 에 있다.」(M5u 의 번호 안내가 없으면 같은 문단에 맞춰 적는다) |

PLAN 「보안」 절의 익명 쓰기 문장(E4)과 「서버 API」 표의 새 행(E5)은 PR0 이 아니라 PR3 이 라우트와 함께 넣는다. API 행이 라우트보다 먼저 들어가면 `test_pi20_the_anonymous_writes_are_exactly_the_spec_table` 이 404 를 「받음」으로 세어 dev 가 빨개지기 때문이다(F34).

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 함께 도는 PR | owns | shared | 머지 순서 | lane(추천 · 이유) |
|---|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m5w-lan-find-and-connect-workplan`(이 PR) | 이 명세 + E1~E3(마지막 커밋) | — | 0 | — | `docs/m5w-workplan.md` | `PLAN.md` | 1 | — (명세 PR) |
| PR1 | `feat/mdns-knock-wire-core` | `core/knock.py`(`KNOCK_ID_LABEL` · `knock_id_of` · 본문 꼴 검사 · ready/claim/response MAC 과 검증 · TXT 만들기 · 읽기 · 이름 정리) · `core/mdns.py`(`KNOCK_SERVICE` · `encode_knock_response` · `knock_goodbye` · `knocks_from_records` · `should_answer_knock` · `asks_for_service`, 서버 광고 함수 · 바이트는 그대로) · `mdns.py`(`Responder` 의 `on_query` 훅 — 서비스 PTR/ANY 질의만 · `KnockResponder` · `search_knocks(timeout, limit)` 가 `KnockSearch(found, error, dropped)`) · `tests/test_docs_m5w.py` 뼈대 · LF18 · LF28 · LF31 · LF42 · LF43 · LF55 · LF84 · LF85 · LF101 | PR0 머지 | 1 | — | `src/remote_ci_monitor/core/knock.py`(새), `src/remote_ci_monitor/core/mdns.py`, `src/remote_ci_monitor/mdns.py`, `tests/test_knock_wire.py`(새), `tests/test_mdns_knock.py`(새), `tests/test_docs_m5w.py`(새 뼈대) | `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/test_mdns_packets.py`(LF55 골든 덧붙이기) | 2 | full · mDNS 와이어 · 보안 MAC |
| PR2 | `feat/setup-knock-wait-for-coordinator` | `knock_client.py`(기기 비밀 · 알림 응답기 · 신청 고리 · 429 · 찾은 수 줄 · WSL 경고 · ready 검증 · mismatch 한 번 · claim · goodbye · 60분) · `setup.py`(`--knock` 순서 ⓪~⑦, 다시 계획, ready 단계 풀 검사) · `core/setup.py`(`--knock` 인자) · 기기 쪽 문서 · 시험은 가짜 서버(4.2 와이어대로)로 · LF33 · LF44 · LF62 · LF64 · LF69 · LF72~LF75 · LF79~LF82 · LF103 · LF104 · LF105 · LF107 | PR1 머지 | 2 | PR3 · PR4 | `src/remote_ci_monitor/knock_client.py`(새), `src/remote_ci_monitor/setup.py`, `src/remote_ci_monitor/core/setup.py`, `tests/test_setup_knock.py`(새), `tests/test_knock_client.py`(새) | `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/test_docs_m5w.py`, `docs/configuration.md`(「Second build machine (remote worker)」 장, `### The worker binary the server hands out` 앞에 새 소절 `### Letting the coordinator connect this machine: --knock`) | 3(PR3 과는 아무 순서) | full · 토큰 · `pair_secret` · 기기 비밀을 다루는 보안, mDNS |
| PR3 | `feat/server-nearby-search-and-knock-windows` | `nearby.py`(목록 · 상한 · 밀어냄(목록 상한 419 · 주소 상한 425) · `changed_since_first`(427) · 조회자 · 검색 스레드 · `KnockRateLimiter`(40 · 400 · 같은 칸 · 거절 안 셈 · 창 비움 · `tracked_addrs()` · 거절 요약 로그 426)) · `pairing.py`(knock 창 · `POST /pair` 두 키 · `device_gone` · 교환 거르기 · knock · claim · mismatch · knock id 파생 · 로그) · `server.py`(`_pair_route` 네 갈래 · 429 · App 초기화 · 응답기 `on_query` 연결) · PLAN E4 · E5 · `ANON_ACCEPTED` 두 줄 · 잠금 시험 합집합 · 시험은 `core/knock` 로 만든 시험용 기기로 · LF1 · LF2 · LF4 · LF6 · LF7 · LF10 · LF12 · LF14~LF17 · LF20 · LF24 · LF26 · LF27 · LF34 · LF36 · LF39 · LF40 · LF45 · LF47 · LF48 · LF50 · LF59 · LF63 · LF65~LF68 · LF70 · LF71 · LF76 · LF83 · LF86~LF100 · LF102 · LF111~LF118 · LF120 | PR1 머지 | 2 | PR2 · PR4 | `src/remote_ci_monitor/nearby.py`(새), `src/remote_ci_monitor/pairing.py`, `src/remote_ci_monitor/server.py`, `tests/test_nearby_server.py`(새), `tests/test_knock_server.py`(새) | `PLAN.md`(E4 · E5), `tests/test_pairing_server.py`(`ANON_ACCEPTED` 덧붙이기), `tests/test_docs_m5tc.py`(표 합집합), `tests/test_docs_m5w.py`, `CHANGELOG.md`, `scripts/mutcheck.py`, `docs/operating.md`(「Pairing and the server's identity」 장 끝, `## Security notes` 앞에 새 소절 `### Nearby machines: the Nearby tab and knock windows`) | 3(PR2 와는 아무 순서) | full · 와이어 · 익명 쓰기 · 속도 상한 · 검색 스레드(동시성) |
| PR4 | `feat/web-nearby-tab-connect-dialog` | 탭 · nav · 대화상자 · 조회자 절 · 광고 꺼짐 힌트 · 처음 본 때 · 바뀜 표지 · 대화상자 바뀜 경고 · ko/en · 390px · `rcmNearbyApi` 스텁 · LF5 · LF11 · LF13 · LF19 · LF29 · LF30 · LF35 · LF38 · LF41 · LF49 · LF51 · LF52 · LF77 · LF106 · LF121 | 만들기: PR1 머지(와이어는 명세가 얼린다) | 2 | PR2 · PR3 | `src/remote_ci_monitor/web/app.js`, `src/remote_ci_monitor/web/i18n.js`, `src/remote_ci_monitor/web/index.html`, `src/remote_ci_monitor/web/style.css`, `tests/web/nearby.test.js`(새), `tests/test_web_browser_nearby.py`(새) | `docs/usage.md`(「10. The web page」 끝, `## 11. A second machine` 앞에 `### The Nearby tab`) · `docs/usage.ko.md`(「10. 웹 화면」 끝, 「11. 두 번째 컴퓨터」 앞에 같은 소절), `CHANGELOG.md`, `scripts/mutcheck.py`, `tests/test_docs_m5w.py` | 4(PR3 머지 뒤 — P4 실기가 진짜 서버를 쓴다) | full · 웹 UI |
| PR5 | `test/m5w-knock-e2e-live-acceptance` | 기기 + 서버 e2e(LF3 · LF8 · LF9 · LF23 · LF25 · LF32 · LF61 · LF119) · 실기 하네스 `scripts/acceptance/m5w_live.sh`(§7 「실기 규칙」, LF21 · LF22 · LF78 · LF108) · 보고서 · 오너 두 기기 실기 안내(LF57 · LF58 · LF109 · LF110) · `README.md` · `README.ko.md`(「First run」 · 「Web UI」 에 한 줄씩) · `docs/usage.md` · `docs/usage.ko.md`(`### Windows (WSL)` 에 `--knock --server`, 「11. A second machine」 / 「11. 두 번째 컴퓨터」 에 knock 길) · LF60 문서 잠금 · CHANGELOG 정리 | PR2 · PR3 · PR4 머지 | 3 | — | `tests/test_knock_e2e.py`(새), `scripts/acceptance/m5w_live.sh`(새), `docs/acceptance/reports/<날짜>-m5w-acceptance.md`(새) | `README.md`, `README.ko.md`, `docs/usage.md`, `docs/usage.ko.md`, `CHANGELOG.md`, `tests/test_docs_m5w.py` | 5 | full · 메인 세션이 레인 full 로 정함(in file). 내용만 보면 short 도 된다(`src/` 를 바꾸지 않는다) |
| 릴리스 | — | 버전은 메인 세션이 정한다 → dev → main(§8) → 태그. 운영 반영은 오너 | PR5 | — | — | — | — | 6 | — |

머지 순서는 아래 한 줄이 정본이다. 표의 「머지 순서」 칸 숫자는 이 줄의 순번이다.

PR0 → PR1 → PR2 · PR3(서로 아무 순서) → PR4(만들기는 PR1 머지 뒤 시작, 머지는 PR3 머지 뒤) → PR5(PR2 · PR3 · PR4 머지 뒤) → 릴리스

겹치는 파일은 아래와 같다.

| 파일 | PR1 | PR2 | PR3 | PR4 | PR5 | 규칙 |
|---|---|---|---|---|---|---|
| `src/remote_ci_monitor/core/mdns.py` · `mdns.py` | 고침 | 읽음 | 읽음 | — | 읽음(하네스 알림기) | PR1 만 고친다(물결 1) |
| `src/remote_ci_monitor/core/knock.py` | 새로 | 읽음 | 읽음 | — | 읽음 | PR1 만 |
| `src/remote_ci_monitor/setup.py` · `core/setup.py` | — | 고침 | — | — | — | PR2 만 |
| `src/remote_ci_monitor/pairing.py` · `server.py` | — | — | 고침 | — | — | PR3 만 |
| `src/remote_ci_monitor/web/*` | — | — | — | 고침 | — | PR4 만 |
| `src/remote_ci_monitor/cli.py` | — | 읽음(늦은 import, F49) | — | — | — | 아무도 고치지 않는다(형제 브랜치 F42 와 안 겹침) |
| `PLAN.md` | — | — | E4 · E5 | — | — | PR0(E1~E3) 다음 PR3 |
| `docs/configuration.md` | — | 소절 하나 | — | — | — | PR2 만 |
| `docs/operating.md` | — | — | 소절 하나 | — | — | PR3 만 |
| `docs/usage.md` · `usage.ko.md` | — | — | — | 소절 하나 | WSL · 「11」 | 덧붙이기, PR5 가 마지막 |
| `README.md` · `README.ko.md` | — | — | — | — | 한 줄씩 | PR5 만 |
| `CHANGELOG.md` · `scripts/mutcheck.py` · `tests/test_docs_m5w.py` | 덧붙이기 | 덧붙이기 | 덧붙이기 | 덧붙이기 | 정리 | registry · add-only |
| `tests/test_pairing_server.py` · `tests/test_docs_m5tc.py` | — | — | 덧붙이기 · 합집합 | — | — | PR3 만 |

물결 2 의 세 PR 은 같은 `src/` 파일을 고치지 않는다. 묶음 경로가 겹치지 않는지는 `tools/dev_batch.py` 로 확인한다. PR2 는 가짜 서버로, PR4 는 스텁으로 만들어 PR3 없이 진행한다. 진짜 서버와 진짜 기기를 함께 돌려야 하는 행은 PR5 로 모았다.

## 6. 진행 체크리스트

3판에서 1번과 2번 행을 고쳤다. 나머지 행은 2판 그대로다.

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 1판 · 시나리오 추적(`tools/scenario_trace.py`) | PR0 | — | [ ] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 반영 — 1라운드(MED 11 · LOW 15) 반영해 2판, 2라운드(HIGH 0 · MED 1 · LOW 6) 반영해 3판 | PR0 | 0 | [ ] |
| 2 | 결정 페이지 · 위임 결정 보고(§11 의 추천 행). ⛔ 오너가 볼 항목으로 따로 올린다: **m5tc 291 의 계약을 넓힘(결정 420)** — knock 의 ready proof 가 코드 증명보다 먼저 나가, 기기 비밀을 받은 쪽(위장 서버 · 경로 위 엿보기)이 창이 열린 동안 오프라인 추측 재료를 얻는다(§1 표 · T16 (b)). 같은 페이지에 결정 421(값 40 · 400 고침) · 425 · 426 · 427 의 추천 | — | 1 | [ ] |
| 3 | PR0 마지막 커밋: PLAN.md E1~E3 | PR0 | 1 · 2 | [ ] |
| 4 | PR0 머지 | PR0 | 3 | [ ] |
| 5 | PR1 knock 와이어 · knock id 파생 · mDNS 레코드 · 검색 함수(수집 상한) · 응답기 훅(서비스 PTR/ANY) | PR1 | 4 | [ ] |
| 6 | PR2 기기 `rcm setup --knock`(기기 비밀 · WSL 경고 · 찾은 수 줄 · 429) | PR2 | 5 | [ ] |
| 7 | PR3 서버 knock 창 · 근처 목록(상한 · 밀어냄) · 속도 상한 · 검색 · 조회자 · PLAN E4 · E5 · 익명 쓰기 잠금 | PR3 | 5 | [ ] |
| 8 | PR4 웹 탭(스텁으로 만들고, 머지 · 실기는 7 뒤) | PR4 | 5 (머지는 7 뒤) | [ ] |
| 9 | mutcheck 변이(§7)가 PR 마다 들어갔는지 | PR1~PR4 | — | [ ] |
| 10 | 형제 브랜치(`fix/cli-check-config-uses-its-server`)와 shared 문서 · CHANGELOG 맞춤 | 나중 머지 쪽 | — | [ ] |
| 11 | PR5 e2e · 한 호스트 실기(§7 「실기 규칙」: 시험 서버 advertise=false · `--server` 직접 신청 · 하네스 알림기) · 문서 · CHANGELOG 정리 | PR5 | 6 · 7 · 8 | [ ] |
| 12 | 오너 두 기기 실기(LF57 · LF58 · LF109 · LF110, EXTERNAL 질문 1) | — | 11 | [ ] |
| 13 | 릴리스 여부(메인 세션) · dev→main 개인정보 점검(§8) · 태그 | 릴리스 | 11 | [ ] |
| 14 | 운영 반영(오너, 큐가 빌 때) | — | 13 | [ ] |

## 7. 시험 계획

시나리오 표는 scenario-author 의 표에서 만들었다. 그 표의 본 행은 LF1~LF30 이고 예비 행은 LF31~LF60 이다. 메인 세션의 지시대로 예비 행 일부를 본 표로 올렸고 이 계획의 설계가 새로 필요로 하는 행을 더했다. 1판에서 LF61~LF82 를 더했고 2판에서 1라운드 지적에 따라 LF83~LF110 을 더했다. LF57 · LF58 은 1판에서 버렸다가 2판에서 「오너 두 기기 실기」 행으로 다시 올렸다. 3판에서 2라운드 지적에 따라 LF111~LF121 을 더하고 LF96 · LF97 · LF98 을 고쳤다. 버린 행과 고친 행은 §12 에 적었다. 30행 상한은 이 계획에 적용하지 않는다(메인 세션 결정).

<!-- scenario-prefix: LF -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| LF1 | [보안] 같은 망의 낯선 기기가 가짜 이름으로 knock 을 계속 보낸다(mDNS 답 + `POST /pair/knock`). 관리자는 검색만 하고 아무것도 승인하지 않는다 | 검색이 몇 번 돌아도 `GET /pair` 의 `state: open` 창 0, 토큰 행 수 그대로 | unit · 가짜 mDNS 소켓 | PR3 |
| LF2 | [보안] 토큰 없음 · client 토큰 · worker 토큰 · admin 의 Basic 자격으로 knock 창 열기(`POST /pair` + `knock_id` · `code`). `read_auth` none · basic 둘 | 전부 401 또는 403, `GET /pair`(admin Bearer)의 창 수 그대로 | unit | PR3 |
| LF3 | [보안] 웹에서 시작한 연결 한 번을 끝까지(검색 · 창 열기 · 목록 · claim · 취소) | 브라우저 쪽이 받은 모든 응답 본문과 서버 로그에 발급 토큰 문자열과 `pair_secret` 이 없다. 토큰은 기기가 받은 claim 200 에만 있다 | e2e · 응답 · 로그 가로채기 | PR5 |
| LF4 | [보안] knock 창을 연 뒤 `POST /pair` 201 · `GET /pair` · `GET /pair/nearby` · `/api/status` · `/api/machines` · 서버 로그를 읽는다 | 코드(`ABCDE-FGHJK` 꼴과 하이픈 뺀 10자)가 어디에도 없다. knock 창의 201 은 `code: null` | unit | PR3 |
| LF5 | [보안] 연결 대화상자에 코드를 넣고 보낸다. 창이 쓰이거나 · 닫히거나 · 만료된 뒤, 새로고침 뒤 | DOM 텍스트 · 입력값 · `location.href` · `localStorage` · `sessionStorage` 어디에도 코드가 없다 | browser · CDP (live) | PR4 |
| LF6 | [보안] 기기 이름이 이미 있는 토큰 이름과 같고 replace 없이 claim | claim 이 409 `name_taken`, 창은 열린 채, 옛 토큰으로 `GET /api/whoami` 가 200 | unit | PR3 |
| LF7 | [보안] knock 의 role 은 worker 인데 관리자가 client 로 연다. 따로, `POST /pair` 본문에 `kind: "admin"` 과 `knock_id` · `code` | 첫째: 만들어진 토큰은 kind client · pool 없음. 둘째: 400 `bad_pair_admin_request` 이고 admin 토큰 0 | unit | PR3 |
| LF8 | [보안] 웹에서 시작한 전 과정의 기기 ↔ 서버 요청 · 응답과 mDNS 패킷을 모두 녹음한다 | 코드 원문(대문자 · 하이픈 뺀 꼴 포함)이 한 바이트도 없다 | e2e · 가로채는 프록시 + 가짜 mDNS 소켓 | PR5 |
| LF9 | [보안] 같은 망에 코디네이터 둘(시험 서버 둘)이 있고 대기 기기 하나를 두 관리자가 모두 연결한다 | 기기의 설정에 서버 하나, 두 서버의 토큰을 합쳐 그 기기의 토큰이 정확히 1개, 다른 쪽 창은 `used` 가 아닌 채 `expired` 로 닫힌다(시계 주입) | e2e · 서버 둘 + 기기 | PR5 |
| LF10 | [보안] 성공한 claim 요청을 그대로 되풀이하고, 다른 창에서 기기 비밀은 맞고 증명이 틀린 claim 을 여섯 번 보낸다 | 토큰 수가 정당한 1개에서 늘지 않는다. 재생은 404 `no_pairing_window`, 다섯 번째 틀린 증명에 창이 `too_many_wrong_codes` 로 닫힌다 | unit | PR3 |
| LF11 | [보안] 낯선 기기가 이름 `<img src=x onerror=alert(1)>` · ESC · 줄바꿈 · 우→좌 덮어쓰기 문자 · 5,000자 · 가짜 os 로 knock 한다 | 탭 DOM 에 `img` · `script` · `on*` 속성 0(`querySelectorAll`), 이름은 한 줄 말줄임이고 전문은 `title` | browser · CDP (live) | PR4 |
| LF12 | [fail-open] 서버의 검색 송신이 `EHOSTUNREACH`(macOS Local Network 거부) | `GET /pair/nearby` 의 `search.ok` false · `error` `EHOSTUNREACH` · darwin 이면 `hint` 가 `LOCAL_NETWORK_HINT`, `found` null | unit · 가짜 소켓 | PR3 |
| LF13 | [fail-open] 탭의 상태 그리기: 검색 성공 + 빈 목록, 그리고 검색 실패 | 성공 + 빈 목록은 「0대」와 이유 힌트, 실패는 실패 문장과 error · hint 이며 「0대」가 아니다 | unit (node) | PR4 |
| LF14 | [찾기 · 홍수] 검색 한 번 동안 서로 다른 출발 주소 500개에서 서로 다른 knock id 의 mDNS 답 500개가 온다 | `devices` 32개, `devices_truncated` 468(수집 상한에서 버린 372 + 목록 상한에서 밀린 96), 같은 때 `/api/health` 가 1초 안에 200 | unit · 가짜 소켓 | PR3 |
| LF15 | [찾기] 대기 기기 한 대가 mDNS 로 답한다 | 행 하나에 이름 · 주소(답 패킷의 출발 주소) · os · 버전 · 역할 다섯 칸이 그 기기의 값과 같다 | unit · 가짜 소켓 | PR3 |
| LF16 | [찾기] 한 기기가 두 출발 주소에서 mDNS 로 답한 뒤(한 검색 안에서 두 번), 그 가운데 한 주소에서 직접 신청도 한다 | 행 하나, `addrs` 에 두 주소, `via` 에 `mdns` · `direct` | unit | PR3 |
| LF17 | [찾기] 기기가 goodbye 없이 사라진다 | 마지막으로 본 뒤 10초 넘고 120초 이하의 읽기에서는 행이 `stale: true` 로 남고, 120초를 넘긴 뒤 첫 `GET /pair/nearby` 부터 행이 없다 | unit · 시계 주입 | PR3 |
| LF18 | [찾기] (a) `_airplay._tcp` · `_http._tcp` 답, (b) 다른 코디네이터의 `_rcm._tcp` 답, (c) knock 을 모르는 0.14.2 의 답을 읽는다 | 셋 다 `knocks_from_records` 결과에 없다 | unit | PR1 |
| LF19 | [플랫폼] 빈 목록 꼬리말 | ko · en 둘 다 WSL2 기본 NAT 이 멀티캐스트를 못 넘긴다는 이유와 `rcm setup --role <worker 또는 client> --knock --server <URL>` 를 말한다 | unit (node) · 문구 카탈로그 | PR4 |
| LF20 | [조회자] 다른 주소(192.0.2.50)에서 `_rcm._tcp` PTR 질의가 서버 응답기에 온다 | `viewers.rows` 에 그 주소 · `count` 1 · `last_seen` 한 줄 | unit | PR3 |
| LF21 | [연결 · 한 호스트] 기기가 `rcm setup --role worker --knock --server http://127.0.0.1:<시험 포트>` 로 기다리고, 관리자가 웹에서 그 줄을 골라 worker · pool · 이름을 정하고 기기 화면의 코드를 쳐서 연결한다 | 기기에 `worker.toml`(모드 0600, 토큰과 `pair_secret`)이 생기고 `rcm worker --check` 종료 0, 워커가 돈 뒤 `/api/machines` 와 웹 「머신」의 `tr[data-machine]` 에 그 기기가 있다 | e2e (live) | PR5 |
| LF22 | [연결 · 한 호스트] 같은 흐름을 client 로(`--role client --knock --server http://127.0.0.1:<시험 포트>`) | 기기에 `client.toml`(모드 0600, 토큰과 `pair_secret`)이 생기고 `rcm check` 종료 0 | e2e (live) | PR5 |
| LF23 | [연결] 관리자가 창을 연 뒤 기기가 claim 하기 전에 웹에서 「취소」를 누른다 | 창이 `state: closed` · `reason: cancelled`, 그 뒤 그 창으로 한 claim 은 404 이고 토큰 행이 늘지 않는다 | e2e | PR5 |
| LF24 | [연결] knock 창이 쓰이지 않은 채 만료 시각이 지난다 | 만료 전 `open`, 만료 뒤 `closed` · `expired` · `closed_at` = `expires_at`, 그 뒤 기기의 신청은 `waiting` | unit · 시계 주입 | PR3 |
| LF25 | [연결] knock 창이 열린 동안 서버가 재시작한다 | 재시작 뒤 그 `window_id` 로 한 claim 은 404 이고 토큰 행 0 | e2e · 서버 재시작 | PR5 |
| LF26 | [회귀] 웹으로 연 worker knock 창이 열린 동안 CLI `rcm pair --worker`, 이어서 `rcm pair --cancel --worker` | 앞은 오늘 문장 `a worker pairing window is already open until … — close it with rcm pair --cancel --worker` 와 종료 1, 뒤는 그 knock 창을 `cancelled` 로 닫는다 | e2e(in-process `cmd_pair`) | PR3 |
| LF27 | [회귀] knock · 검색 기능이 있는 서버의 `/api/status` · `/api/machines` 와 서버 광고 TXT | `schema_version` 1 이고 기존 키 그대로, 근처 목록 · 조회자 · 창 키가 없고, TXT 키는 `v` · `name` · `lanes` 뿐 | unit | PR3 |
| LF28 | [회귀] knock 응답기가 답하는 중에 `rcm discover --json` · `discover()` 를 돌린다 | 결과에 그 기기가 없고 키가 `name host port ips address version lanes` 그대로, 코디네이터가 없으면 종료 1 | unit · 가짜 소켓 | PR1 |
| LF29 | [웹] 토큰이 없거나 admin 이 아닌 방문자가 `#/nearby` 를 연다 | 검색 · 연결 단추가 DOM 에 없고 이유 문장이 있으며 `/pair/nearby` 호출 0, admin 토큰을 넣으면 단추가 생긴다 | browser · CDP (live) | PR4 |
| LF30 | [웹] 폰 너비 390px 에서 목록과 연결 대화상자, 한국어(기본)와 EN | `document.documentElement.scrollWidth <= 390`, EN 화면에 한글 없음, 처음 화면 한국어, 페이지 오류 수집기 비어 있음 | browser · CDP (live) | PR4 |
| LF31 | [보안] knock 필드: 이름 5,000자 · 제어 · bidi 문자 · 255 바이트 넘는 TXT 항목 · UTF-8 아닌 TXT | 읽은 행의 이름은 제어 · bidi 없는 64 코드 포인트 이하, 깨진 항목은 버려지고 예외 0 | unit | PR1 |
| LF32 | [보안 · SSRF] knock 에는 주소 칸이 없다. 기기의 출발 주소에서 듣는 가짜 수신기를 두고 검색 · 창 열기 · claim 전 과정을 돈다 | 가짜 수신기의 accept 0(승인 전과 뒤 모두) | e2e | PR5 |
| LF33 | [fail-open] `--server` 없는 기기가 Local Network 거부(`sendto` `EHOSTUNREACH`) | `rcm setup --knock` 종료 1 + Local Network 안내, 「waiting」 줄 없음 | unit · 가짜 소켓 | PR2 |
| LF34 | [연결] 루프백 bind · `public_url` 없는 서버에서 knock 창 열기 | 409 `pair_unreachable`, 창 0 | unit | PR3 |
| LF35 | [연결] 대화상자의 「연결」을 두 번 빨리 누른다 | `POST /pair` 가 한 번만 나간다(스텁 호출 1) | browser · CDP (live) | PR4 |
| LF36 | [연결] 관리자 둘이 동시에 같은 kind 의 knock 창을 연다 | 201 하나와 409 `pair_window_open` 하나 | unit | PR3 |
| LF38 | [연결] 페이지 주소별 평문 경고 판정 | `http://192.0.2.10:8787` 은 경고, `http://127.0.0.1:8790` · `http://100.64.0.5:8787` · `https://…` 는 경고 없음 | unit (node) | PR4 |
| LF39 | [연결] knock 창 열기와 claim 성공 뒤의 서버 로그 | 연 admin 이름 · 기기 이름 · 표지가 있는 열기 줄과 `paired from <addr>` 줄이 있고, 코드 · 토큰 · `pair_secret` 문자열은 없다 | unit | PR3 |
| LF40 | [연결] knock 이름이 이미 있는 토큰 이름이다 | 그 행의 `name_taken` 이 true | unit | PR3 |
| LF41 | [찾기] os · 버전 · 역할 칸이 null 인 행 | 그 칸은 `—`, 화면 글에 `undefined` · `null` · `NaN` 이 없다 | unit (node) | PR4 |
| LF42 | [찾기] 호스트 이름이 한글 · 공백 · 작은따옴표 · 64 바이트 초과 | knock 레코드 인코딩이 예외 없이 512 바이트 안, 인스턴스 라벨 ≤ 63 바이트, 토큰 이름 후보는 `clean_pair_label` 규칙 | unit | PR1 |
| LF43 | [찾기] knock TXT 를 만든다 | 키는 정확히 `v` · `id` · `name` · `os` · `ver` · `role`, 항목마다 ≤ 255 바이트, 패킷 ≤ 512 바이트 | unit | PR1 |
| LF44 | [찾기] 기기 명령이 Ctrl-C 로 끝나거나 저장에 성공한다 | 두 경우 모두 TTL 0 PTR · TXT(goodbye) 패킷을 보낸다 | unit · 가짜 소켓 | PR2 |
| LF45 | [찾기] 깨진 · 잘린 · 압축 포인터가 순환하는 답이 검색 중에 온다 | 검색 스레드 예외 0, `search.ok` true, `/api/health` 200 | unit | PR3 |
| LF47 | [조회자] 서로 다른 출발 주소 10,000개에서 `_rcm._tcp` PTR 질의 | `viewers.rows` 32개, `evicted` 9,968 | unit | PR3 |
| LF48 | [조회자 · 보안] `GET /pair/nearby` · `POST /pair/nearby/search` 를 토큰 없음 · client 토큰 · Basic(`read_auth = basic`) · 토큰 없는 `read_auth = none` 으로 | 전부 401 또는 403, 본문에 `devices` · `viewers` 없음 | unit | PR3 |
| LF49 | [웹] 「검색」을 누른다 | 「검색 중」이 다음 프레임에 보이고 단추가 disabled, 결과가 4초 안에 그려진다 | browser · CDP (live) | PR4 |
| LF50 | [웹] `POST /pair/nearby/search` 를 동시에 20번 | 질의 묶음 1번(가짜 소켓의 검색 시작 1), 20개 모두 0.5초 안에 202, 같은 때 `/api/health` 가 1초 안에 200 | unit | PR3 |
| LF51 | [웹] 저장소 · 보관함이 없는 서버의 `navModel` | admin 이면 `hidden` false 이고 `nearby` 링크가 있다, admin 이 아니면 오늘처럼 `hidden` true | unit (node) | PR4 |
| LF52 | [웹] `#/nearby` 를 주소로 바로 열기 · 새로고침 · 뒤로가기 | 앞의 둘은 탭이 열린 채, 뒤로가기는 큐 화면 | browser · CDP (live) | PR4 |
| LF55 | [회귀] 서버 광고 응답(PTR · SRV · TXT · A)과 질의 상한 | 바이트가 base 의 골든과 같고 초당 20 상한 그대로 | unit · 골든 | PR1 |
| LF57 | [오너 실기 · 두 기기] 리눅스 기기(같은 공유기)에서 `rcm setup --role worker --knock` 을 치고 코디네이터 웹에서 연결한다 | 그 리눅스 기기에 `worker.toml` 이 생기고 `rcm worker --check` 종료 0 — 단위 · e2e 로 대신 잠그는 행: LF15 · LF16 · LF21 · LF61 | 오너 실기 · 두 기기 (live) | 오너 |
| LF58 | [오너 실기 · 두 기기] WSL2(기본 NAT) 기기에서 `rcm setup --role client --knock --server <코디네이터 URL>` 을 치고 웹에서 연결한다 | 그 WSL 기기에 `client.toml` 이 생기고 `rcm check` 종료 0 — 대신 잠그는 행: LF22 · LF61 · LF104 | 오너 실기 · 두 기기 (live) | 오너 |
| LF59 | [fail-open] `advertise = false` 서버의 `GET /pair/nearby` | `advertise.on` false 이고 `viewers.recorded` false | unit | PR3 |
| LF60 | [문서] `README.md` · `README.ko.md` · `docs/usage.md` · `usage.ko.md` · `operating.md` · `configuration.md` | 탭 · `rcm setup --knock` · WSL 우회(`--server` 또는 mirrored) · 「코드는 기기와 서버 사이 망으로 나가지 않는다」가 적혀 있고 `tests/test_docs_m5w.py` 가 그 문장을 읽는다 | unit | PR5 |
| LF61 | [연결 · 직접] 기기가 `rcm setup --role worker --knock --server <URL>` 로만(mDNS 없이) 기다린다 | 첫 신청 뒤 2초 안에 `GET /pair/nearby` 에 `via: ["direct"]` 행 | e2e | PR5 |
| LF62 | [보안] 가짜 `_rcm._tcp` 서버가 `ready` 를 틀린 proof 로 답한다 | 기기가 그 서버로 보낸 claim 본문 가운데 `proof` 가 있는 것 0, `mismatch` 보고 1 | unit · 가짜 서버 | PR2 |
| LF63 | [연결] 관리자가 코드를 잘못 쳐서 기기가 (자기 기기 비밀과 함께) mismatch 를 보고한다 | 창이 `closed` · `code_mismatch`, 토큰 행 0 | unit | PR3 |
| LF64 | [연결] `--role worker --knock` 기기를 관리자가 client 로 연다 | 기기는 claim 전에 다시 계획해 `client.toml` 만 쓰고 `worker.toml` 은 없다 | unit · 가짜 서버 | PR2 |
| LF65 | [회귀 · 보안] knock 창이 열린 동안 CLI 교환(`POST /pair/exchange`, 같은 kind) | 404 `no_pairing_window`, knock 창의 `failures` 0 그대로 | unit | PR3 |
| LF66 | [보안] 익명 `POST /pair/knock` · `POST /pair/knock/claim` 수백 번 | `hashlib.scrypt` 호출 0(spy) | unit | PR3 |
| LF67 | [보안] 익명 쓰기 탐침 | 받는 집합이 m5tc §4.7 표 ∪ M5w §4.7 표와 정확히 같다(`POST /pair/knock` · `POST /pair/knock/claim` 더함) | unit | PR3 |
| LF68 | [연결] 목록에 없는 knock id 로 창 열기(사라진 기기) | 409 `device_gone`, 창 0 | unit | PR3 |
| LF69 | [기기] 60분 동안 아무도 연결하지 않는다 | `rcm setup --knock` 종료 1 과 `no coordinator connected this machine within 60 minutes` 줄, 설정 파일 없음 | unit · 시계 주입 | PR2 |
| LF70 | [조회자] 같은 주소의 질의 두 번 | 2초 안이면 `count` 1, 2초 넘어 다시 오면 2 | unit | PR3 |
| LF71 | [조회자] 서버 자신의 주소와 127.0.0.0/8 에서 온 질의 | `viewers.rows` 에 없다 | unit | PR3 |
| LF72 | [기기] 기기 화면과 남는 것 | stdout 에 `ABCDE-FGHJK` 꼴 코드 한 번과 표지 6자, 쓴 설정 파일 · stderr 로그에 코드 없음 | unit | PR2 |
| LF73 | [보안] knock · claim 에 서버가 3xx 로 답한다 | 기기는 따라가지 않는다(다른 호스트로 간 요청 0) | unit · 가짜 서버 | PR2 |
| LF74 | [호환] knock 을 모르는 옛 서버(404 경로 힌트)에 `--server` 로 | 종료 1 과 `does not accept knocks` 안내, 저장 0 | unit · 가짜 서버 | PR2 |
| LF75 | [연결] `--pool P` 를 준 기기를 관리자가 다른 풀로 연다 | claim 0(토큰 0)이고 종료 2 와 `differs from the coordinator's pool` 줄 | unit · 가짜 서버 | PR2 |
| LF76 | [찾기] 검색 중에 TTL 0(goodbye) 답이 온다 | mdns 로만 본 그 행이 다음 `GET /pair/nearby` 에 없다 | unit | PR3 |
| LF77 | [fail-open · 웹] `advertise.on` false · `viewers.recorded` false 인 상태를 그린다 | 조회자 절은 「기록하지 않는다(광고 꺼짐)」이고 「0」이 아니며, 빈 목록 꼬리말에 `--server` 안내가 있다 | unit (node) | PR4 |
| LF78 | [기기] 기기가 기다리는 동안 서버가 재시작한다 | 기기 명령은 끝나지 않고(traceback 0) 서버가 다시 뜬 뒤 첫 신청 주기 안에 `via: direct` 행이 다시 보인다 | e2e · live lane · SIGTERM the test server (live) | PR5 |
| LF79 | [기기] 기다리는 중 Ctrl-C | 종료 130, 설정 파일 없음 | unit · live lane · SIGINT to the client's recorded pid (live) | PR2 |
| LF80 | [보안] claim 200 의 MAC 이 틀리다 | 저장 0, 종료 1 | unit · 가짜 서버 | PR2 |
| LF81 | [기기] 대상 설정이 이미 있고 `--force` 없음 | 알림 · 신청 0 으로 종료 2 | unit | PR2 |
| LF82 | [기기] 이 파이썬에 `hashlib.scrypt` 가 없다 | 코드를 만들기 전에 종료 2 와 `PAIR_NO_SCRYPT` 문장 | unit | PR2 |
| LF83 | [찾기] 서버 검색 중에 (a) `_airplay._tcp` · `_http._tcp` 답, (b) 다른 코디네이터의 `_rcm._tcp` 답, (c) 0.14.2 의 답이 온다 | 다음 `GET /pair/nearby` 의 `devices` 에 셋 다 없다 | unit · 가짜 소켓 | PR3 |
| LF84 | [조회자] 다른 주소에서 서버 응답기로 `_rcm._tcp` PTR · `_rcm._tcp` ANY · 서버 인스턴스의 SRV · 같은 인스턴스의 TXT · 서버 호스트 이름의 A 질의를 하나씩(패킷 다섯) 보낸다 | `on_query` 가 정확히 두 번(PTR 패킷 · ANY 패킷) 불린다 | unit · 가짜 소켓 | PR1 |
| LF85 | [보안 · 와이어] 고정 입력(`knock_secret` = `"ab" * 32`, 32바이트 고정 코드 키, §4.2 예시의 nonce · window_id 자리 표시)으로 `knock_id_of` · ready proof · claim proof · 응답 MAC 을 계산한다 | 네 값이 PR1 시험에 적은 고정 기대 hex 와 같다(변이 `knock-ready-mac-skips-kind` 가 이 시험에서 빨개진다) | unit · 고정 벡터 | PR1 |
| LF86 | [보안] 관리자가 knock id K 에 창을 연 동안, K 를 mDNS 에서 본 낯선 이가 자기 기기 비밀로 `POST /pair/knock` 한다 | 응답 바이트가 창이 하나도 없을 때의 `waiting` 응답과 같다(`window_id` · `kind` · `pool` · `proof` 없음) | unit | PR3 |
| LF87 | [보안] K 의 창이 열린 동안 다른 기기 비밀로 그 `window_id` 에 claim (가) 와 mismatch (나) 를 보낸다 | 둘 다 404 `no_pairing_window` 이고, 그 창은 `open` · `failures` 0 그대로 | unit | PR3 |
| LF88 | [보안] 맞는 기기 비밀로, 다른 knock id 의 창 `window_id` 와 CLI 창 `window_id` 에 claim 을 보낸다 | 둘 다 404 이고, 두 창 모두 `open` · `failures` 0 그대로 | unit | PR3 |
| LF89 | [보안] 직접 신청으로 확인된 행에 같은 knock id 의 mDNS 답이 다른 이름 · 다른 출발 주소로, 이어서 TTL 0 으로 온다 | 그 행의 이름 · os · `addrs` · `via` 가 그대로이고 행이 목록에 남는다 | unit | PR3 |
| LF90 | [형식] knock 창이 열린 동안, 키가 빠졌거나 · 더 있거나(`knock_id` 포함) · `knock_secret` 이 hex64 가 아닌 신청과 claim | 모두 400 `bad_knock_request` 이고 응답 바이트가 창이 없을 때와 같으며, 창의 `failures` 0 그대로 | unit | PR3 |
| LF91 | [형식] 두 익명 라우트에 1 KiB 넘는 본문 | 413 이고 목록 행 수 그대로 | unit | PR3 |
| LF92 | [형식] 두 익명 라우트에 JSON 아닌 본문 · UTF-8 아닌 본문 · `[` 1,000개(1 KiB 안의 깊이 초과) | 모두 400 `bad_knock_request`(500 아님) | unit | PR3 |
| LF93 | [연결] claim 의 증명은 맞는데 토큰 행 쓰기가 실패한다(가짜 Store 가 `StoreError`) | 503 `pair_failed`, 창이 `closed` · `reason: pair_failed`, 토큰 행 0 | unit | PR3 |
| LF94 | [연결] `POST /pair` 에 `knock_id` 만, 또 `code` 만 준다 | 둘 다 400 `bad_pair_admin_request` 이고 창 0 | unit | PR3 |
| LF95 | [연결] `POST /pair` 의 `code` 가 9자 · `0` 이 든 10자 · 숫자 | 모두 400 `bad_pair_admin_request`, 응답 본문에 보낸 값이 없고 창 0 | unit | PR3 |
| LF96 | [속도] 한 출발 주소가 10초 창 안에 `POST /pair/knock` 을 100번(시계 주입) | 처음 40번은 200, 나머지 60번은 429 `knock_rate_limited` 와 `Retry-After: 10` | unit · 시계 주입 | PR3 |
| LF97 | [속도] 출발 주소 50개가 한 10초 창 안에 10번씩 `POST /pair/knock` | 200 이 정확히 400번, 나머지 100번은 429 `knock_rate_limited` | unit · 시계 주입 | PR3 |
| LF98 | [홍수] 한 출발 주소가 한 10초 창 안에 서로 다른 기기 비밀로 직접 신청 10개(속도 상한 안, 모두 2초 안에 다시 묻는 중이라 `stale` 아님) | 그 주소를 가진 행이 4개이고, 뒤의 6개는 `waiting` 바이트를 받고 행이 없으며, `devices_truncated` 가 6 늘었다 | unit · 시계 주입 | PR3 |
| LF99 | [홍수] 목록이 mDNS 로만 본 행 32개로 찬 뒤 기기 하나가 직접 신청한다 | 그 기기의 행이 `devices` 에 있고 `devices` 는 32개(mDNS 행 하나가 밀렸다) | unit | PR3 |
| LF122 | [홍수] 목록이 2초마다 신청하는 확인된 행 32개로 찬 뒤 (가) 새 knock id 의 mDNS 답이 오고 (나) 새 기기가 직접 신청한다(시계 주입) | (가) 확인된 행 32개가 그대로이고 새 mDNS 행은 없으며 `devices_truncated` 가 1 늘었다 (나) 낡은 확인 행이 없으니 그 기기도 들어가지 못하고(`waiting`) `devices_truncated` 가 1 더 늘었다. 한 행을 12초 동안 신청하지 않게 한 뒤 (나) 를 다시 하면 그 행만 밀리고 새 기기가 들어간다 | unit · 시계 주입 | PR3 |
| LF100 | [홍수] knock id K 에 창이 열린 뒤 LF14 꼴 홍수가 온다 | K 의 행이 `devices` 에 남는다 | unit · 가짜 소켓 | PR3 |
| LF101 | [홍수] `search_knocks(limit=128)` 가 한 검색에서 서로 다른 knock id 답 500개를 받는다 | `found` 128개 · `dropped` 372 | unit · 가짜 소켓 | PR1 |
| LF102 | [보안] 직접 신청 · knock 창 열기 · claim 성공 · mismatch 를 모두 거친 뒤 `POST /pair` 201 · `GET /pair` · `GET /pair/nearby` · 서버 로그를 읽는다 | 기기 비밀 문자열이 어디에도 없다 | unit | PR3 |
| LF103 | [기기] 기기 명령의 stdout · stderr · 쓴 설정 파일 · 보낸 mDNS 패킷 | 기기 비밀 문자열이 어디에도 없다 | unit · 가짜 소켓 | PR2 |
| LF104 | [플랫폼] `--server` 없는 기기가 WSL 안에서 돈다(`/proc/version` 에 `microsoft` 를 둔 가짜 경로) | stderr 에 `WSL_MULTICAST_HINT` 를 담은 경고 한 줄이 「waiting」 줄보다 앞에 한 번 나온다 | unit | PR2 |
| LF105 | [기기] LAN 모드 기기가 찾은 코디네이터가 0 이다(가짜 `discover` 가 빈 목록) | `found 0 coordinators on this network` 줄이 첫 찾기 뒤 바로 나오고, 그 뒤 120초가 지나기 전에는 다시 나오지 않으며 120초 뒤 첫 찾기에 다시 나온다(시계 주입) | unit · 시계 주입 | PR2 |
| LF106 | [웹] `advertise.on` false 인 서버에서 창이 열린 줄의 `via` 에 `direct` 가 없다 | 창 상태 문장이 「광고가 꺼져 …`--server`」 이고 「최대 30초」 문장이 아니다 | unit (node) | PR4 |
| LF107 | [기기] 서버가 `POST /pair/knock` 에 429 `knock_rate_limited` · `Retry-After: 10` 으로 답한다 | 기기 명령은 끝나지 않고, 그 서버로의 다음 신청은 10초가 지나기 전에는 나가지 않는다(시계 주입) | unit · 가짜 서버 | PR2 |
| LF108 | [실기 · 알림] 하네스 알림기(`KnockResponder`, 시험용 knock id)가 루프백으로 `_rcm-knock._tcp` 를 알리고, 시험 서버의 탭에서 「검색」을 누른다 | 그 knock id 의 줄이 `via` mdns 로 4초 안에 보인다 | browser · 시험 서버 (live) | PR5 |
| LF109 | [오너 실기 · 두 기기] 다른 맥(같은 공유기)에서 `rcm setup --role worker --knock`(LAN 모드, `--server` 없음) → 코디네이터 탭에서 검색 · 연결 | 그 맥에 `worker.toml` 이 생기고 `rcm worker --check` 종료 0 — 대신 잠그는 행: LF15 · LF16 · LF21 · LF62 · LF105 | 오너 실기 · 두 기기 (live) | 오너 |
| LF110 | [오너 실기 · 두 기기] 광고가 켜진 코디네이터에 다른 컴퓨터가 `rcm discover` 를 돌린다 | 탭 「이 서버를 찾은 컴퓨터」 에 그 컴퓨터의 주소가 `count` 1 로 보인다 — 대신 잠그는 행: LF20 · LF70 · LF71 · LF84 | 오너 실기 · 두 기기 (live) | 오너 |
| LF111 | [홍수 · 주소 상한] 출발 주소 A(192.0.2.20)를 속인 mDNS 가짜 답 넷이 서로 다른 knock id 의 행 넷을 만든 뒤, A 에서 기기 하나가 자기 기기 비밀로 `POST /pair/knock` 한다 | 그 기기의 행이 `devices` 에 `via: ["direct"]` 로 있고, A 를 가진 행은 4개, 가짜 행 가운데 `last_seen` 이 가장 오래된 하나가 없으며, `devices_truncated` 가 1 늘었다 | unit | PR3 |
| LF112 | [주소 상한 · 재시작] 한 기기가 같은 주소에서 `rcm setup --knock` 을 다섯 번 다시 시작한다 — 실행마다 새 기기 비밀로 2초마다 20초 동안 신청하고 멈춘 뒤 바로 다음 실행(시계 주입) | 다섯째 실행의 첫 신청 뒤 그 knock id 의 행이 `devices` 에 있고, 첫째 실행의 행은 없으며, 그 주소를 가진 행은 4개 | unit · 시계 주입 | PR3 |
| LF113 | [주소 상한 · NAT] 한 주소 뒤의 기기 넷이 2초마다 신청하는 동안 다섯째 기기가 같은 주소에서 신청하고, 이어서 넷 가운데 하나가 신청을 멈춘다(시계 주입) | 다섯째의 신청은 `waiting` 바이트를 받고 행이 없으며 네 행은 그대로다. 멈춘 기기의 마지막 신청에서 10초가 지난 뒤 다섯째의 첫 신청에 그 행이 생기고 멈춘 기기의 행은 없다 | unit · 시계 주입 | PR3 |
| LF114 | [주소 상한 · mDNS] 주소 A 의 행 넷이 모두 직접 신청으로 확인된 상태에서 A 를 출발 주소로 한 새 knock id 의 mDNS 답이 온다 | 새 id 의 행이 없고, 확인된 네 행의 칸 · `last_seen` 이 그대로이며, `devices_truncated` 가 1 늘었다 | unit | PR3 |
| LF115 | [속도 · 같은 칸] 한 출발 주소가 한 10초 창 안에 `POST /pair/knock` 40번 뒤 `POST /pair/knock/claim` 1번. 다음 창에서 없는 `window_id` 로 claim 40번 뒤 `POST /pair/knock` 1번 | 앞의 claim 과 뒤의 knock 둘 다 429 `knock_rate_limited` 이고, 그 앞의 80번은 429 가 아니다 | unit · 시계 주입 | PR3 |
| LF116 | [속도 · 창 비움] 창 하나 안에 다른 출발 주소 360개가 한 번씩, 주소 A 가 40번(합 400). 이어서 시각 10.0 초에 A 가 한 번, 그 뒤 창 20개 동안 창마다 새 주소 400개가 한 번씩(시계 주입) | 10.0 초의 A 요청은 200 이고 그 직후 `tracked_addrs()` 가 1, 20개 창 내내 `tracked_addrs()` 가 400 을 넘지 않는다 | unit · 시계 주입 | PR3 |
| LF117 | [속도 · 거절 안 셈] 한 창 안에 출발 주소 다섯이 40번씩(200 받음) 보낸 뒤 그 가운데 A 가 300번 더 보내고(모두 429), 이어서 새 주소 Z 가 40번 보낸다 | Z 의 40번이 모두 200 이다 | unit · 시계 주입 | PR3 |
| LF118 | [속도 · 로그] 주소 A 가 0.05초부터 125초 직전까지 0.1초마다(10초에 100번, 시각은 정수 밀리초 틱으로 셈해 60초 배수에 걸리지 않는다) `POST /pair/knock` 을 보낸다(시계 주입, 서버 로그 가로채기) | 속도 상한 로그 줄이 정확히 3줄이고 줄마다 A 와 거절 수가 있으며, 기기 비밀 문자열은 없다 | unit · 시계 주입 | PR3 |
| LF119 | [속도 · 끝까지] 진짜 서버(in-process)의 상한기를 같은 루프백 주소의 신청 40번으로 채운 뒤 진짜 기기 코드(`rcm setup --role worker --knock --server http://127.0.0.1:<포트>`)를 띄운다. 서버 상한기와 기기의 시각 · 잠은 같은 가짜 시계 | 기기의 첫 신청이 429 와 `Retry-After: 10` 을 받고, 그 서버로의 다음 신청은 가짜 시계로 10초 뒤에 나가 `waiting` 을 받으며, 관리자가 창을 연 뒤 기기가 `worker.toml` 을 쓰고 종료 0 | e2e · 시계 주입 | PR5 |
| LF120 | [보안 · 비밀을 가진 쪽] 기기 D 가 192.0.2.10 에서 이름 `mac-mini` 로 직접 신청한 뒤, D 의 기기 비밀을 가진 쪽이 192.0.2.66 에서 이름 `build-box` · os `linux` 로 직접 신청하고, 이어서 D 가 다시 원래 값으로 신청한다 | 둘째 신청 뒤 그 행의 이름은 `build-box` 이고 `changed_since_first` 가 `["name", "os", "addr"]`, 셋째 신청 뒤 이름은 `mac-mini` 이고 `changed_since_first` 는 `["name", "os", "addr"]` 그대로 | unit | PR3 |
| LF121 | [웹 · 바뀜 표시] `changed_since_first` 가 `["name", "addr"]` 인 행과 `[]` 인 행을 그리고, 앞의 행으로 연결 대화상자를 연다 | 앞의 행에는 「처음 신청 뒤 바뀜」 표지와 「이름」 · 「주소」, 처음 본 때가 있고 대화상자 맨 위에 바뀜 경고가 있다. 뒤의 행에는 표지가 없다 | unit (node) | PR4 |

드물어서 행을 두지 않은 경우는 아래 네 줄에 적었다.

Excluded (rare): Local Network 거부가 서버와 기기 양쪽에 동시에 · ① · 한쪽씩은 LF12 · LF33(이력: `Local Network` log 13 · CHANGELOG 5 — 한쪽 거부는 흔하다, 둘이 겹치는 것은 0)
Excluded (rare): 승인 클릭이 창 만료 초와 같은 순간 · ② · 창 잠금이 열기 · claim · 만료를 줄 세운다, 기존 변이 `pair-cancel-without-lock`(이력: `same moment` 0)
Excluded (rare): 검색 도중 서버 재시작과 knock 홍수가 같은 순간 · ① · 각각 LF25 · LF78 과 LF14(이력: `flood` 0)
Excluded (rare): 기기가 claim 200 을 받은 직후 · 설정을 쓰기 전에 디스크가 가득 참 · ① · 쓰기 실패는 `--pair` 와 같은 `_write` 길(m5tc `_unsaved` 꼬리)

P5 의 live lane 에서 증명하는 행은 LF78 · LF79 둘이고 두 행의 「어디서」 칸에 표시해 두었다. P4 실기에서 증명하는 행은 LF5 · LF11 · LF21 · LF22 · LF29 · LF30 · LF35 · LF49 · LF52 · LF108 이다. LF57 · LF58 · LF109 · LF110 은 오너가 두 기기로 하는 실기다. 이 네 행의 PR 칸은 「오너」이고 rcm 세션은 이 행을 돌리지 않는다.

### 실기 규칙 (`scripts/acceptance/m5w_live.sh`, 결정 423)

1. 시험 서버의 `server.toml` 은 `bind = "127.0.0.1"` · `advertise = false` · `public_url = "http://127.0.0.1:<시험 포트>"` 로 둔다. `public_url` 이 없으면 knock 창이 `pair_unreachable` 로 열리지 않는다(F5). `port` 는 8790–8899 가운데 빈 포트를 쓰고 8787 · 8788 은 쓰지 않는다. `data_dir` 은 `/tmp` 밖의 `$HOME/.local/share/rcm-devtest-m5w` 다. 하네스는 서버를 띄우기 전에 이 다섯 값을 읽고 하나라도 다르면 멈춘다. 검사하는 꼴은 `scripts/acceptance/m5tc_live.sh:204-247` 의 `check_server_toml` 과 같다(F50).
2. 모든 `rcm` 명령은 `HOME=<시험 폴더>/<역할 home>` 과 시험 경로의 `--config` 를 명시한다. 기기 쪽 명령은 `rcm setup --role worker --knock --server http://127.0.0.1:<시험 포트> --config <시험 폴더>/dhome/worker.toml` 꼴이고 운영 `~/.config/rcm` 에 쓰지 않는다. 셸의 `RCM_*` 는 지운다. m5tc 하네스와 같은 규칙이다. 진짜 HOME 을 쓰는 것은 Chrome(CDP)뿐이다(test-server.md).
3. 기기는 언제나 `--server http://127.0.0.1:<시험 포트>` 로 직접 신청하는 길로만 돈다. LAN 모드(`--server` 없음) 기기는 실기에서 돌리지 않는다. LAN 모드 기기는 `discover()` 로 같은 망의 운영 서버(8787)를 찾아 `POST /pair/knock` 을 보내기 때문이다(F45 · F51).
4. `_rcm-knock._tcp` 알림은 하네스 알림기로만 증명한다. 하네스의 Python 이 PR1 의 `KnockResponder` 를 시험용 knock id 로 띄우고 끝에 goodbye 를 보낸다. 기기 비밀은 시험 때마다 새로 만든다. 이 규칙이 증명하는 것은 서버가 듣는 쪽, 곧 검색이다(LF108). 운영 0.14.2 의 응답기는 `_rcm._tcp` 질의에만 답하므로(F18) 이 패킷에 아무것도 하지 않는다. 알림기는 기기 명령이 아니어서 어떤 서버에도 신청하지 않는다.
5. 조회자는 실기로 보지 않는다. 시험 서버는 `advertise = false` 라서 응답기가 없다(LF59). 조회자 확인은 오너 실기 LF110 이 맡는다.
6. 실기로 볼 수 없는 것은 「오너 두 기기 실기」 행 LF57 · LF58 · LF109 · LF110 으로 묶었다. 두 실물 호스트의 LAN 모드, 리눅스, WSL, 실제 조회가 그렇다. 각 행의 결과 칸에는 그 행을 대신 잠그는 단위 · e2e 행을 이름으로 적었다.

### 변이

`scripts/mutcheck.py` 에 아래 변이를 더한다. 3판에서 마지막 여섯 행을 더하고 `knock-ignores-retry-after` 의 빨개질 시험에 LF119 를 더했다.

| 이름 | 자리 | 바꾸는 것 | 빨개질 시험 | PR |
|---|---|---|---|---|
| `knock-ready-mac-skips-kind` | `core/knock.py` | ready MAC 필드에서 kind 를 뺀다 | LF85(고정 벡터) | PR1 |
| `knock-id-not-derived` | `core/knock.py` | `knock_id_of` 가 해시 없이 기기 비밀 앞 32자를 돌려준다 | LF85 | PR1 |
| `knock-txt-extra-key` | `core/knock.py` | TXT 에 호스트 전체 이름 키를 더한다 | LF43 | PR1 |
| `knock-records-accept-rcm-service` | `core/mdns.py` | `knocks_from_records` 가 `_rcm._tcp` PTR 도 읽는다 | LF18 | PR1 |
| `mdns-responder-answers-knock-service` | `mdns.py` | 서버 `Responder` 의 질문 판정이 `should_answer` 대신 `should_answer_knock` 를 쓴다 | LF55 | PR1 |
| `viewer-hook-counts-any-question` | `mdns.py` | `on_query` 를 `asks_for_service` 대신 `should_answer` 가 참일 때 부른다 | LF84 | PR1 |
| `knock-search-collect-uncapped` | `mdns.py` | `search_knocks` 가 `limit` 을 무시한다 | LF101 | PR1 |
| `knock-name-not-cleaned` | `core/knock.py` | 읽은 TXT 이름을 정리하지 않는다 | LF31 | PR1 |
| `knock-claim-before-ready-proof` | `knock_client.py` | ready proof 검증을 건너뛰고 claim | LF62 | PR2 |
| `knock-saves-without-response-mac` | `knock_client.py` | 응답 MAC 검증을 건너뛴다 | LF80 | PR2 |
| `knock-replan-skipped` | `setup.py` | kind 가 달라도 다시 계획하지 않는다 | LF64 | PR2 |
| `knock-no-goodbye` | `knock_client.py` | 멈출 때 goodbye 를 보내지 않는다 | LF44 | PR2 |
| `knock-never-gives-up` | `knock_client.py` | 60분 상한을 없앤다 | LF69 | PR2 |
| `knock-follows-redirect` | `knock_client.py` | 3xx 를 따라간다 | LF73 | PR2 |
| `knock-local-network-ignored` | `knock_client.py` | 알림 송신 실패를 무시하고 기다린다 | LF33 | PR2 |
| `knock-secret-printed` | `knock_client.py` | 「waiting」 줄에 기기 비밀을 붙인다 | LF103 | PR2 |
| `knock-wsl-hint-missing` | `knock_client.py` | WSL 경고를 내지 않는다 | LF104 | PR2 |
| `knock-none-found-silent` | `knock_client.py` | 찾은 코디네이터 0 줄을 내지 않는다 | LF105 | PR2 |
| `knock-ignores-retry-after` | `knock_client.py` | 429 뒤 바로 다시 신청한다 | LF107(PR2) · LF119(PR5 e2e 도 빨개진다) | PR2 |
| `knock-poll-runs-scrypt` | `pairing.py` | knock 신청에서 코드 키를 다시 만든다 | LF66 | PR3 |
| `exchange-sees-knock-window` | `pairing.py` | 교환이 knock 창도 집는다 | LF65 | PR3 |
| `knock-ready-any-window` | `pairing.py` | ready 를 파생 knock id 가 아니라 아무 열린 knock 창으로 준다 | LF86 | PR3 |
| `knock-mismatch-without-secret` | `pairing.py` | mismatch 가 `window_id` 만 보고 창을 닫는다 | LF87 | PR3 |
| `knock-claim-other-window` | `pairing.py` | claim 이 `win.knock_id` 를 비교하지 않는다 | LF88 | PR3 |
| `knock-claim-wrong-proof-not-counted` | `pairing.py` | claim 의 틀린 증명을 세지 않는다 | LF10 | PR3 |
| `knock-window-echoes-code` | `pairing.py` | knock 창 201 에 코드를 싣는다 | LF4 | PR3 |
| `knock-window-unknown-device-accepted` | `pairing.py` | 목록에 없는 knock id 도 창을 연다 | LF68 | PR3 |
| `knock-secret-logged` | `pairing.py` | 직접 신청 로그 줄에 기기 비밀을 싣는다 | LF102 | PR3 |
| `knock-rate-unlimited` | `nearby.py` | `KnockRateLimiter` 가 언제나 받는다 | LF96 | PR3 |
| `knock-rate-total-unlimited` | `nearby.py` | 전체 상한을 보지 않는다 | LF97 | PR3 |
| `nearby-list-uncapped` | `nearby.py` | 목록 상한을 없앤다 | LF14 | PR3 |
| `nearby-rows-per-addr-uncapped` | `nearby.py` | 주소당 행 상한을 없앤다 | LF98 | PR3 |
| `nearby-evicts-verified-first` | `nearby.py` | 밀어낼 때 확인된 행을 먼저 고른다 | LF99 | PR3 |
| `nearby-evicts-open-window-row` | `nearby.py` | 창이 열린 행도 밀어낸다 | LF100 | PR3 |
| `nearby-mdns-overwrites-verified` | `nearby.py` | mDNS 답이 확인된 행의 칸을 바꾼다 | LF89 | PR3 |
| `nearby-search-error-as-empty` | `nearby.py` | 검색 실패를 `ok: true` · `found: 0` 으로 | LF12 | PR3 |
| `nearby-search-not-shared` | `nearby.py` | POST 마다 새 검색을 띄운다 | LF50 | PR3 |
| `nearby-stale-never-dropped` | `nearby.py` | 120초가 지나도 행을 지우지 않는다 | LF17 | PR3 |
| `viewer-log-uncapped` | `nearby.py` | 조회자 상한을 없앤다 | LF47 | PR3 |
| `viewer-self-not-excluded` | `nearby.py` | 자기 주소 · 루프백을 빼지 않는다 | LF71 | PR3 |
| `viewer-no-fold` | `nearby.py` | 2초 접기를 없앤다 | LF70 | PR3 |
| `viewer-off-reported-as-recorded` | `nearby.py` | 응답기가 없어도 `recorded: true` | LF59 | PR3 |
| `nearby-route-without-admin` | `server.py` | 근처 라우트의 `require_admin` 을 뺀다 | LF48 | PR3 |
| `nearby-nav-admin-ignored` | `web/app.js` | `navModel` 이 admin 을 보지 않는다 | LF51 | PR4 |
| `nearby-plain-warning-off` | `web/app.js` | 평문 경고 판정이 언제나 거짓 | LF38 | PR4 |
| `nearby-failed-drawn-as-empty` | `web/app.js` | 실패 상태를 「0대」로 그린다 | LF13 | PR4 |
| `nearby-viewers-off-as-zero` | `web/app.js` | `recorded: false` 를 0명으로 그린다 | LF77 | PR4 |
| `nearby-null-cell-not-dash` | `web/app.js` | null 칸을 `—` 로 바꾸지 않는다 | LF41 | PR4 |
| `nearby-via-hint-ignores-advertise` | `web/app.js` | 광고가 꺼져도 「최대 30초」 문장을 보인다 | LF106 | PR4 |
| `nearby-addr-cap-never-evicts` | `nearby.py` | 주소 상한에서 밀어내지 않고 언제나 거절한다(2판 동작) | LF111 | PR3 |
| `nearby-list-cap-mdns-evicts-confirmed` | `nearby.py` | 목록 상한에서 mDNS 답이 확인된 행을 밀어낸다(도착 종류를 가르지 않는 3판 첫 판 동작) | LF122 | PR3 |
| `knock-rate-claim-separate-bucket` | `nearby.py` | claim 이 knock 과 다른 칸을 센다 | LF115 | PR3 |
| `knock-rate-window-never-resets` | `nearby.py` | 창이 바뀌어도 표를 비우지 않는다 | LF116 | PR3 |
| `knock-rate-counts-refused` | `nearby.py` | 429 로 거절한 요청도 주소 칸 · 전체 칸에 더한다 | LF117 | PR3 |
| `nearby-changed-not-flagged` | `nearby.py` | 직접 신청이 처음 값과 달라도 `changed_since_first` 를 더하지 않는다 | LF120 | PR3 |
| `nearby-changed-not-shown` | `web/app.js` | `changed_since_first` 가 있어도 표지 · 대화상자 경고를 그리지 않는다 | LF121 | PR4 |

1판의 변이 `mdns-server-response-bytes-changed`(`encode_response` 의 기본 서비스 인자를 knock 서비스로 바꾸는 변이)는 버린다. PR1 은 `encode_response` 에 서비스 인자를 더하지 않고 서버 광고 함수를 그대로 두기 때문이다. 서버 광고가 knock 규칙으로 바뀌는 같은 위험은 `mdns-responder-answers-knock-service` 가 맡는다.

## 8. 개인정보 점검

메인 세션이 릴리스를 정해 main 으로 갈 때 아래를 점검한다.

- 명세와 문서, 시험 고정값에는 사람 이름 · 다른 레포 이름 · 집 경로를 쓰지 않는다. 시험 주소는 TEST-NET(192.0.2.0/24 · 198.51.100.0/24 · 203.0.113.0/24)과 루프백, 100.64.0.0/10 의 예시만 쓴다. 호스트 이름은 `mac-mini` 같은 자리 표시를 쓴다.
- 실기 보고서와 스크린샷에서는 호스트 이름 · LAN 주소 · 토큰 이름을 가린다. 조회자 절을 찍은 스크린샷은 실제 LAN 주소를 가린다.
- 와이어 예시에는 엔트로피를 낮춘 자리 표시를 쓴다(gitleaks, AGENTS 「Traps」).
- 레포 밖 패턴 파일 점검은 메인 세션의 규칙대로 한다.

## 9. 위험

3판에서 「익명 knock 쓰기 홍수」, 「속도 상한이 NAT · 프록시 뒤의 정당한 기기를 함께 막음」, 「knock · 조회자 홍수로 메모리 증가 · 진짜 줄이 밀림」 세 행과 끝 문단을 고쳤다. 여러 주소의 지속 홍수, 주소 상한에서 진짜 직접 신청이 가려지는 경우, 기기 비밀을 가진 쪽의 행 덮어쓰기를 다루는 행 셋은 새로 더했다.

이 설계가 막는 위험과 막는 법이다.

| 위험 | 막는 법 |
|---|---|
| 코드가 관리자 브라우저 → 서버 평문 경로를 지난다 | 대화상자 평문 경고(LF38) · 문서의 Tailscale 권고 · claim 에는 기기 비밀도 필요 · 남는 위험으로 적는다(T17) |
| 가짜 knock 줄로 관리자를 속임 | 기기 화면의 코드 없이는 창이 쓰이지 않는다 · 양쪽 화면의 표지 · `paired from`(T15) |
| 공개 knock id 로 남의 ready · kind · pool 을 받거나 창을 닫음 | knock id 는 기기 비밀의 해시 — 비밀 없이는 `waiting` 과 같은 바이트 · 404(결정 420, LF86 · LF87 · LF88) |
| 기기 비밀이 위장 `_rcm._tcp` 서버 · 경로 위 엿보기로 샌다 | 받은 쪽이 얻는 것은 창이 열린 동안의 오프라인 추측 재료 · 창 닫기 방해뿐(토큰 0) — m5tc T12 · T4(b) 급으로 적는다. `--server` 로 위장 서버 길을 없앨 수 있다고 문서에 쓴다(T16 · T21) |
| 가짜 `_rcm._tcp` 서버가 기기의 코드 증명을 모음 | 두 단계 — ready proof 검증 전에는 claim proof 0(LF62) |
| 서버가 기기 쪽 주소로 연결(SSRF) | 주소 칸 없음 · 연결 코드 없음 · LF32 e2e |
| 기기가 위조된 mDNS 주소로 POST 를 보냄 | 최대 8곳 · 고정 경로 · 작은 고정 본문 · 리디렉트 안 따름 · 응답 4096 바이트(T21) |
| 옛 클라이언트가 대기 기기를 서버로 오인 | 다른 서비스 이름(LF18 · LF28) |
| 응답기 일반화가 서버 광고 바이트를 바꿈 | 골든(LF55) · 변이 `mdns-responder-answers-knock-service` |
| 브라우저의 `.local` 이름 풀이까지 「조회」 로 셈 | 서비스 PTR · ANY 만(394, LF84) |
| PLAN API 행이 라우트보다 먼저 들어가 dev 가 빨개짐 | E4 · E5 는 PR3(결정 417, F34) |
| 검색이 요청 슬롯을 잡음 | 백그라운드 스레드 · 202(F36, LF50) |
| 익명 knock 쓰기 홍수 | 출발 주소별 · 전체 속도 상한(두 라우트 같은 칸), 본문을 읽기 전 429, 거절은 세지 않음, 창마다 표 비움(421 · 426, LF96 · LF97 · LF115 · LF116 · LF117) |
| 여러 주소의 지속 홍수 동안 정당한 기기가 붙지 못함 | 막지 못한다 — 정직하게 남는 위험(T22). 전체 칸은 서버 하나의 칸이라 `--server` 로도 피하지 못한다. 처방: 서버 로그의 거절 요약 줄(60초에 많아야 한 줄, 가장 많이 거절된 출발 주소, 426 · LF118)로 그 기계를 찾아 망에서 뺀다. 그동안은 속도 상한이 없는 기존 길 `rcm pair` + `rcm setup --pair` 로 붙인다. 기기는 끝나지 않고 `Retry-After` 마다 다시 묻는다(LF107 · LF119) |
| 속도 상한이 NAT · 프록시 뒤의 정당한 기기를 함께 막음 | 주소당 10초 40번(기기 하나는 서버 하나에 10초 많아야 8번 → 기기 다섯) · 기기는 429 를 다시 시도(LF107 · LF119). 남는 위험(T22) |
| knock · 조회자 홍수로 메모리 증가 · 진짜 줄이 밀림 | 수집 128 · 주소당 4행 · 목록 32 · 밀어냄 순서(mDNS 로만 본 행 먼저, 창 열린 행은 안 밀림) · 조회자 32 · 속도 상한 표 ≤ 400(LF14 · LF47 · LF98 · LF99 · LF100 · LF101 · LF116) |
| 출발 주소를 속인 mDNS 가짜 행이 그 주소의 진짜 직접 신청을 가림(2판 MED) | 주소 상한에서 거절하지 않고 그 주소의 확인되지 않은 행부터 밀어냄, 낡은 확인 행은 그다음, 살아 있는 확인 행은 안 밀림(425, LF111 · LF112 · LF113 · LF114) |
| 기기 비밀을 가진 쪽이 행의 이름 · os · 판을 바꿔 관리자를 속임 | 토큰은 여전히 기기 화면의 코드가 있어야 한다 · `changed_since_first` 표지 · 처음 본 때 · 대화상자 경고(427, T16 (e), LF120 · LF121) |
| 관리자가 다른 역할을 골라 기기가 예상과 다른 파일을 씀 | 출력 줄 · 다시 계획이 파일 검사를 지난 뒤에만 claim(LF64 · LF81) |
| 조회자 기록을 증거로 오해 | 화면 · 문서에 「출발 주소는 위조될 수 있다」(T20) |
| WSL2 에서 「알리는 중」 인데 아무도 못 들음 | 처음에 WSL 경고 · 찾은 코디네이터 수 줄(424, LF104 · LF105) |
| 실기가 같은 망의 운영 서버에 knock 하거나 운영 설정에 씀 | 실기 규칙(423): `advertise = false` · 격리 HOME · `--config` · `--server` 직접 신청만 · LAN 모드 기기 실기 없음 · 하네스가 서버 설정을 먼저 검사 |
| 형제 브랜치와 shared 문서 충돌 | `cli.py` 를 고치지 않는다 · shared 는 덧붙이기 · 나중 머지 쪽이 맞춤(§6 10) |

남는 위험은 T16 의 (a)~(c) · (e), T17, T21, T22(여러 주소의 지속 홍수 동안 정당한 기기가 붙지 못함), T15 의 방해(같은 주소에서 실제 TCP 로 다섯째 기기를 가림 포함), T20 의 위조 가능성이다. 모두 토큰을 잘못 내주지 않는 방해이거나 m5tc 가 이미 받아들인 급(T12 · T4(b) · T4(d) · T14)의 위험이다.

## 10. 요청자 문서에 돌려줄 것

해당하지 않는다. 요청자가 다른 프로젝트가 아니다.

## 11. 결정 표

「오너 확인」 열의 「위임 — 메인 세션」은 오너가 맡긴 결정을 메인 세션이 정했다는 뜻이다. 메인 세션은 이 결정들을 완료 보고서에 보고한다. 「추천」은 이 계획이 권하는 값이고, §6 의 2번 행에서 결정 페이지에 올린다. 2판에서 394 · 397 · 398 · 412 · 416 · 419 를 고쳤고 420~424 를 더했다. 3판에서 419 · 421 을 고쳤고 425~427 을 더했다. 420 은 「오너 확인」 칸만 바꿨다. 고친 까닭은 §12 의 1라운드 표와 2라운드 표에 있다. 「⛔ 오너 확인」 은 위임 결정 가운데 오너가 이미 정한 기존 계약(m5tc)을 넓히는 결정에 붙였다. 이런 결정은 메인 세션이 정했어도 결정 페이지와 완료 보고서에 오너가 볼 항목으로 따로 올린다(§6 2).

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 394 | 조회자 기록(Q1) | 넣는다. 「조회」 = 서버 응답기가 받은 질의 가운데 `_rcm._tcp.local.` 의 PTR 또는 ANY 질문이 있는 것(`asks_for_service`) — 서버 인스턴스의 SRV · TXT, 서버 호스트 이름의 A 풀이는 세지 않는다. 남기는 것: 출발 주소 · 횟수 · 처음 · 마지막 시각. admin 만, 상한 32(가장 오래 안 보인 것부터 밀어냄 + `evicted`), 같은 주소 2초 접기, 서버 자신과 127/8 제외, 메모리만, 광고가 꺼지면 `recorded: false`. HTTP 로 읽은 사람은 기록하지 않는다 | 위임 — 메인 세션(확정 2026-12-01). 범위(서비스 PTR · ANY 질의만)는 추천 | 오너 말 2 는 「어디서 확인」만 물었다 — 기록 범위는 이 계획이 좁힘 |
| 395 | 누가 보나(Q2) | 검색 결과 · 조회자 · knock 창은 admin 전용 경로 `GET /pair/nearby` · `POST /pair/nearby/search` · `POST /pair`. `/api/status` · `/api/machines` · 서버 TXT 에 싣지 않는다. Basic 은 받지 않는다(F10) | 위임 — 메인 세션(확정 2026-12-01) | — |
| 396 | 대기 기기가 보이는 길(Q3) | 둘 다: (a) mDNS `_rcm-knock._tcp`, (b) `POST /pair/knock` 직접 신청. Windows 는 「WSL + `--server` 직접 신청(또는 mirrored)」만 문서로 약속 | 위임 — 메인 세션(확정 2026-12-01) | 오너 말 1(윈도우) — 네이티브 Windows 는 안 된다 |
| 397 | 코드의 자리와 증명(Q4) | 기기가 코드를 만들어 자기 화면에 띄우고 관리자가 웹에서 친다. 기기 ↔ 서버에는 코드가 없다. 두 단계: 서버의 ready proof → 기기의 claim proof → 응답 MAC. ready proof 는 그 knock id 의 기기 비밀을 낸 신청에만(420). 버린 안: 한 단계(가짜 `_rcm._tcp` 서버가 증명을 모아 오프라인 추측) · 서버가 기기로 밀어 보내기(기기가 포트를 열고 SSRF 면이 생김) · 브라우저 scrypt(WebCrypto 에 scrypt 가 없다) | 위임 — 메인 세션(확정 2026-12-01). 두 단계는 추천 | — |
| 398 | 기존 짝짓기와 공존 | knock 창은 같은 `PairWindows` 목록 · 같은 잠금 · kind 당 하나를 나눠 쓴다. 교환은 knock 창을 보지 않고 knock · claim 은 기기 비밀에서 파생한 자기 knock id 의 창만 본다 — 다른 창의 `window_id` 를 대도 404 이고 그 창은 그대로. `POST /pair` 에 `knock_id` · `code`(둘 다), knock 창 201 `code: null`, `GET /pair` 에 `knock_id`, `rcm pair --cancel` 이 knock 창도 닫는다. 버린 안: 따로 된 목록(kind 당 하나라는 발급 상한이 깨진다) | 추천 | — |
| 399 | 역할 · 풀 · 이름(Q5) | 알림의 역할은 대화상자의 기본값. 관리자가 정한 kind 가 기기의 `--role` 과 다르면 기기는 claim 전에 그 kind 로 다시 계획한다. `--pool` 이 다르면 claim 전에 종료 2(토큰 0) | 위임 — 메인 세션(확정 2026-12-01). 다시 계획 · 풀 검사 자리는 추천 | — |
| 400 | 거절 단추(Q6) | 없음. 줄은 이 브라우저에서만 숨긴다(`localStorage` `rcm.nearby.hidden`) | 위임 — 메인 세션(확정 2026-12-01) | — |
| 401 | 코디네이터 둘(Q7) | 기기는 먼저 검증된 ready 하나만 claim 하고 다른 신청을 멈춘다. 다른 창은 쓰이지 않은 채 만료. 기기 설정에는 서버 하나 | 위임 — 메인 세션(확정 2026-12-01) | — |
| 402 | 상수(Q8) | 웹 검색 시한 3초(CLI 1.5초 그대로) · 목록 상한 32 · 낡음 TTL 120초 · 동시 검색 묶음 1(나머지는 결과 공유) · 웹으로 연 창 수명 기본 10분 · 최대 60분(`pairing.py:36-37`) | 위임 — 메인 세션(확정 2026-12-01) | — |
| 403 | 이 계획이 더한 상수 | `NEARBY_FRESH_SECONDS = 10` · `VIEWER_MAX = 32` · `VIEWER_FOLD_SECONDS = 2` · `VIEWER_SELF_REFRESH_SECONDS = 60` · `KNOCK_POLL_SECONDS = 2` · `KNOCK_REDISCOVER_SECONDS = 30` · `KNOCK_GIVE_UP_MINUTES = 60` · 웹 `NEARBY_REFRESH_MS = 5000` · `NEARBY_WINDOW_POLL_MS = 2000`(2판의 상한 · 속도 상수는 419 · 421 · 424, 3판의 `KNOCK_RATE_LOG_SECONDS` 는 426) | 추천 | — |
| 404 | 서버의 연결 | 서버는 knock 에서 나온 어떤 주소로도 연결하지 않는다 — 승인 전(위임)과 뒤(이 계획) 모두. 기기가 언제나 당긴다 | 위임 — 메인 세션(승인 전, 확정 2026-12-01) · 승인 뒤는 추천 | — |
| 405 | 검색 실행 | 백그라운드 스레드 하나, `POST /pair/nearby/search` 는 바로 202, 결과는 `GET /pair/nearby`. 근거 F36 | 추천 | — |
| 406 | 검색 실패 | `ok: false` + errno + macOS 안내. 「0대」로 그리지 않는다(PLAN fail-open). 새 함수 `search_knocks`, `discover()` 는 그대로 | 추천 | — |
| 407 | knock 레코드 | `_rcm-knock._tcp.local.` 의 PTR + TXT 만(SRV · A 없음), TXT 키 여섯, 주소는 패킷 출발 주소(표시용), 행은 knock id 로 합친다(주소 최대 4) | 추천 | — |
| 408 | 이름 | `rcm setup --knock`, 서비스 `_rcm-knock._tcp`, 라우트 `/pair/knock` · `/pair/knock/claim` · `/pair/nearby` · `/pair/nearby/search`, 웹 `#/nearby` 「근처 기기」 / "Nearby". 버린 안: `--join`(잡 합류) · `--ask`(setup 의 `_Ask`) · `lan`(부분 문자열 겹침) — F44 | 추천 — 머지하면 CLI 와 와이어가 얼므로 바꾸려면 지금 | — |
| 409 | 익명 쓰기 | `POST /pair/knock` · `POST /pair/knock/claim` 을 더한다(결정 297 의 「정확히 둘」을 넓힘, Q3 (b) 에서 따라 나옴). 잠금 시험은 두 표의 합집합 | 추천(위임 Q3 의 결과) | — |
| 410 | 저장 | DB 변경 없음(v27). 목록 · 조회자 · 창은 메모리, 재시작하면 빈다 | 위임 — 메인 세션(「DB 표는 더하지 않는 쪽을 먼저」) | — |
| 411 | 설정 키 | 새 키 없음. 버린 안: `[server]` 의 근처 기능 끄기 키(요청 없음, 나중에 더할 수 있다) | 추천 | — |
| 412 | `rcm setup --knock` 종료 | 0 저장 · 1 실패(포기 60분 · 응답 검증 실패 · `name_taken` · 옛 서버 · LAN 모드 Local Network 거부 · 주소 확인 실패) · 2 사용법(scrypt 없음 · `--pair` 와 함께 · role · 있는 설정 · `--pool` 불일치) · 130 Ctrl-C. 429 · 연결 실패 · 5xx 는 종료가 아니라 다시 시도 | 추천 | — |
| 413 | 웹 nav · 권한 | nav 링크는 admin 에게만, admin 이면 저장소 · 보관함이 없어도 nav 를 보인다. admin 아닌 사람의 `#/nearby` 는 이유 문장만, 서버 호출 0 | 추천 | — |
| 414 | 웹의 코드 | 입력칸에만 잠깐, 보내자마자 비운다. `state` · 저장소 · URL 에 없다. 평문 경고는 F38 규칙 | 추천 | — |
| 415 | 같은 이름 | 행의 `name_taken` 표시, replace 는 관리자가 명시로 고른다 | 추천 | — |
| 416 | mismatch | 그 knock id 의 기기 비밀이 맞는 보고 하나로 창을 `code_mismatch` 로 닫는다. 기기 비밀이 없으면 404 · 창 그대로. 응답에 pool · kind 없음. 버린 안: 5회에 세기(1판) · 별도 카운터 3회(기기 비밀을 가진 쪽은 claim 5번으로도 닫을 수 있어 막는 것이 없고, 관리자 오타가 늦게 보인다) | 추천 | — |
| 417 | PR 분할 | PR1(와이어 코어) → PR2 · PR3 · PR4 병렬로 만들기 → 머지 PR2 · PR3 → PR4 → PR5(e2e · 실기 · 문서). PLAN 「보안」 문장 · 「서버 API」 행은 PR3(F34) | 추천 | 메인 세션 예시는 4 PR — 공유 순수 모듈 때문에 물결 1 을 따로 둠 |
| 418 | 레인 | PR1~PR5 모두 full | 위임 — 메인 세션(in file 「레인: full」) | — |
| 419 | 목록 크기 · 밀어냄 | 세 상한: 검색 한 번 수집 `NEARBY_SEARCH_COLLECT_MAX = 128` · 출발 주소당 행 `NEARBY_ROWS_PER_ADDR = 4`(걸렸을 때의 밀어냄 · 거절은 425) · 목록 `NEARBY_LIST_MAX = 32`. 목록 상한의 밀어냄 순서(3판 마지막 라운드에서 도착 종류로 가름): 직접 신청은 mDNS 로만 본 행(오래된 것) → `stale` 인 확인된 행(오래된 것) → 넣지 않음, mDNS 답은 mDNS 로만 본 행만 밀어낸다. 열린 창에 묶인 행은 안 밀림. `devices_truncated` = 서버 시작 뒤 세 상한 때문에 넣지 못했거나 밀려난 knock 답 · 신청의 수(정의 하나). 조회자 넘침은 오래된 것을 밀어내고 `evicted`. 홍수로 확인되지 않은 진짜 줄이 밀리는 것은 방해로 남긴다 | 추천 | — |
| 420 | 기기 비밀 · knock id 파생 | 기기가 실행마다 `knock_secret`(hex64)을 만들고 `knock_id = sha256(enc("rcm-knock-id-v1", knock_secret))` 앞 32자. 공개되는 것은 knock id 뿐, 기기 비밀은 기기의 신청 본문에만. 서버는 신청마다 파생해 그 id 의 창에만 ready 를 주고, claim · mismatch 도 파생 id 의 창에만 닿는다. 그 밖은 `waiting` 과 같은 바이트 · 404. 고른 까닭: 상태 · 경쟁 · 사람 비교가 없다(서버는 아무것도 고정하지 않는다). 버린 안: (a) 첫 신청이 비밀의 해시를 행에 고정 + 관리자가 기기 화면의 지문과 비교 — 「먼저 고정한 쪽」 경쟁과 사람의 비교가 남는다 (b) 관리자가 치는 코드에 기기 nonce 를 묶기 — 코드가 길어지거나, 신청에 코드에서 만든 증명을 실으면 위장 서버가 오프라인 추측 재료를 먼저 받는다(397 이 버린 한 단계 안) (c) 서버마다 다른 서명 — 표준 라이브러리에 공개키 서명이 없다(F53). 남는 위험: 기기 비밀은 기기가 신청한 서버와 경로 위 엿보기에게 보인다 → m5tc T12 · T4(b) 급(§1 표 · T16 · T17) | **⛔ 오너 확인 — 위임(메인 세션), 완료 보고서에 보고.** m5tc 291(T5 「맞는 증명 전에는 아무것도 주지 않는다」)의 계약을 넓힌다: ready proof 가 코드 증명보다 먼저 나간다(§1 표). 방향 「ready 증명에 기기만 아는 값을 묶는다」 는 메인 세션(P1-2 in, 2026-12-01). 파생 방식(버린 안 (a)(b) 대신)은 추천 | — |
| 421 | 익명 두 쓰기의 속도 상한 | `POST /pair/knock` · `POST /pair/knock/claim` 이 함께 쓰는 10초 고정 창: 출발 주소마다 **40** · 전체 **400**(3판에서 20 · 200 을 고침). 넘으면 본문을 읽기 전에 429 `knock_rate_limited` + `Retry-After: 10` + 연결 닫기. 받은 요청만 세고 창이 바뀌면 표를 비운다. 기기는 `Retry-After`(≤ 60초) 뒤 다시 시도. hello · exchange 에는 더하지 않는다. 근거: 기기 하나가 서버 하나에 10초에 많아야 8번(신청 5~6 + claim 1 + mismatch 1) → 40 = 한 주소 뒤 기기 다섯(2판 20 은 기기 넷이면 꽉 차 여유가 없었다, 2라운드 LOW). 전체는 주소 칸의 10배를 유지(주소 10개가 함께 채워야 다른 주소가 막힌다). 버린 안: 주소 40 · 전체 200 그대로(주소 다섯만으로 전체가 찬다) | 추천 | — |
| 422 | 확인된 행과 mDNS 답 | 직접 신청(기기 비밀)으로 확인된 행은 같은 knock id 의 mDNS 답으로 칸 · 주소 · `via` · `last_seen` 이 바뀌지 않고 TTL 0 으로도 지워지지 않는다. 확인되지 않은 행은 mDNS 의 마지막 값 | 추천 | — |
| 423 | 실기 규칙 | `m5w_live.sh`: 시험 서버 `bind 127.0.0.1` · `advertise = false` · `public_url` · 시험 포트 · `/tmp` 밖 `data_dir` 을 띄우기 전에 검사, 격리 `HOME` · `--config`, 기기는 `--server http://127.0.0.1:<시험 포트>` 직접 신청만, `_rcm-knock._tcp` 는 하네스 알림기로만, LAN 모드 기기 · 조회자는 실기 없음 → 오너 두 기기 실기 LF57 · LF58 · LF109 · LF110 | 위임 — 메인 세션(P1-2 in 6, 2026-12-01) | 오너 말 3 「테스트까지 진행」 — 두 실물 기기의 LAN 모드 확인은 rcm 세션이 아니라 오너 몫 |
| 424 | WSL 경고 · 찾은 코디네이터 수 | LAN 모드에서 `_in_wsl()` 이면 「waiting」 줄 앞에 `WSL_MULTICAST_HINT` 경고 한 번. 찾기마다 찾은 수가 바뀌면 한 줄, 0 이면 첫 찾기 뒤 바로와 그 뒤 120초마다(`KNOCK_NONE_FOUND_EVERY_SECONDS`). `cli.py` 는 고치지 않고 늦은 import(F49) | 위임 — 메인 세션(P1-2 in 7, 2026-12-01) | — |
| 425 | 주소 상한에 걸렸을 때 | 거절하지 않고 그 주소의 행 가운데에서 밀어낸다(열린 창에 묶인 행은 제외). 직접 신청: ① 확인되지 않은 행(오래된 것) ② `stale`(10초 넘게 신청 없음)인 확인된 행(오래된 것) ③ 없으면 넣지 않음(`waiting` 바이트 · `devices_truncated` +1). mDNS 답: ① 만. 근거: 422 의 원칙(직접 신청 = TCP 로 확인된 행이 mDNS 로만 본 행보다 앞선다) · 같은 기기 재시작은 옛 행이 10초 뒤 낡아 늦어도 10초 안에 들어온다 · NAT 뒤 다섯 대 이상은 살아 있는 행을 번갈아 밀지 않는다. 버린 안: 늘 거절(2판 — 속인 mDNS 행 넷이 진짜 직접 신청을 가림, 2라운드 MED) · 늘 가장 오래된 확인 행 밀어내기(번갈아 밀기 · `device_gone` · 같은 주소의 새 id 로 진짜 행을 계속 밀 수 있음) | 메인 세션 지시(P1-3 in 1, 2026-12-01: 「확인되지 않은 mDNS 행부터 밀어낸다」). 확인 행만으로 찼을 때 ②③ 은 추천 | — |
| 426 | 거절된 요청을 셀지 · 지속 홍수 | 429 로 거절한 요청은 주소 칸 · 전체 칸에 더하지 않는다 — 더하면 한 주소의 홍수가 전체 칸을 채워 다른 주소를 모두 막는다(주소 칸을 둔 까닭이 사라진다). 거절은 주소별로 그 창 안에서만 세어 요약 로그 한 줄로: `KNOCK_RATE_LOG_SECONDS = 60` 초에 많아야 한 줄, 가장 많이 거절된 출발 주소와 수(거절로 새 칸을 만들지 않는다 → 표 ≤ 400). 와이어 · 웹에는 싣지 않는다. 여러 주소의 지속 홍수 동안 정당한 기기가 붙지 못할 수 있다는 것을 T22 · §9 에 남는 위험으로 적고, 처방은 로그로 출발 주소를 찾아 그 기계를 빼는 것과 그동안 속도 상한이 없는 `rcm pair` + `rcm setup --pair`. `--server` 는 이 상한을 피하지 못한다(서버 하나의 칸). 버린 안: 거절도 세기(위) · 요청마다 로그(지속 홍수에 10초 수백 줄) · `GET /pair/nearby` 에 거절 표(새 와이어 · 새 상한이 필요하고 오너 요청 밖) | 추천 | — |
| 427 | 비밀을 가진 쪽의 행 덮어쓰기 · 관리자 단서 | 직접 신청은 그 신청의 값으로 행을 갱신한다(그대로). 서버는 행마다 처음 직접 신청의 값을 두고, 다른 이름 · os · 판 · 역할 · 출발 주소가 오면 행 칸 `changed_since_first` 에 그 칸 이름을 더한다(한번 서면 그대로). 웹은 「처음 본 때」 와 「처음 신청 뒤 바뀜」 표지, 연결 대화상자 경고를 보인다. 연결은 막지 않는다(Q6). T16 (e). 버린 안: 처음 값 고정(위장 서버가 먼저 닿으면 가짜가 고정) · 바뀌면 행을 잠그거나 거절(같은 기기가 망을 옮겨도 막힌다 · Q6 거절 없음) | 추천 | — |

## 12. 격리 반박에서 바뀐 것

이 절에는 표가 다섯 있다. 1판 표는 scenario-author 의 표에서 옮기면서 버리거나 바꾼 행이다. 2판은 이 표를 그대로 두고 LF57 · LF58 행의 까닭 끝에 2판에서 다시 올렸다는 꼬리만 붙였다. 그 아래에 1라운드 격리 반박의 지적과 처리를 적은 표, 2판에서 바뀐 시나리오 행 표를 더했다. 3판은 앞의 세 표를 그대로 두고 2라운드 격리 반박의 지적과 처리를 적은 표, 3판에서 바뀐 시나리오 행 표를 더했다.

### 1판 표

| 행 | 처리 | 까닭 |
|---|---|---|
| LF32 | 바꿈 | 원문의 「알린 주소와 출발 주소가 다르면 불일치 표시」는 이 설계에서 생기지 않는다 — knock 에 주소 칸이 없다(결정 407). 남은 반쪽(서버가 어떤 연결도 내지 않는다)을 e2e 행으로(in file 이 SSRF 를 LF1 · LF32 에 걸었다) |
| LF1 | 바꿈 | 원문의 세 결과 가운데 「알린 주소로 낸 연결 0」을 LF32 로 옮겼다(한 행 한 결과) |
| LF20 | 바꿈 | 「서버 자신 · 루프백 제외」를 LF71 로 나눴다 |
| LF47 | 바꿈 | 「중복 접기 · 서버 자신 제외」를 LF70 · LF71 로 나눴다. 메모리 상한은 `rows` 32 · `evicted` 로 본다 |
| LF23 | 바꿈 | 원문 「새 머신의 명령은 0 이 아닌 코드로 끝난다」 → 이 설계에서 기기는 계속 기다린다(관리자가 다시 연결할 수 있다, Q6 · 결정 400). 행은 서버 쪽 결과로 |
| LF24 · LF25 | 바꿈 | 웹 화면 갱신 결과는 LF13 · LF77 의 상태 그리기와 브라우저 행이 맡고, 이 행은 서버 결과 하나로 |
| LF9 | 바꿈 | 「미정(Q7)」 → Q7 위임 결정대로 |
| LF20 · LF48 | 바꿈 | 「미정(Q1 · Q2)」 → 위임 결정대로 |
| LF37 | 버림 | 폐기된 admin 토큰은 서버에 「틀린 토큰」과 같은 길(`authenticate` → None → 401)이라 LF2 · LF48 이 덮는다 |
| LF46 | 버림 | 정렬은 표시일 뿐이고 상한은 LF14 가 본다 |
| LF53 | 버림 | `tests/web/i18n.test.js:27-32` 가 모든 키의 ko · en 집합을 이미 잠근다 |
| LF54 | 버림 | 기존 `tests/test_web_browser.py` 가 큐 · 호스트 · 머신 · 최근 절을 그린다. 새 절은 `showView` 에만 더한다 |
| LF56 | 버림 | Q5: 알림의 역할은 기본값일 뿐 — 대화상자 기본값은 LF64 · LF7 이 결과로 본다 |
| LF57 | 버림 | 리눅스 worker 끝까지는 LF21(맥 worker) · LF22(리눅스 client)와 같은 코드 길, 실기 시간 → 2판에서 리눅스 실기를 오너 두 기기 실기 행으로 다시 올림(1라운드 6) |
| LF58 | 버림 | 저장소의 실기 수단에 WSL 호스트가 없다. WSL 이 쓰는 직접 신청 길은 LF61 이 증명하고, 실제 WSL 확인은 오너 실기(§6 12, EXTERNAL 질문 1) → 2판에서 오너 두 기기 실기 행으로 다시 올림(1라운드 6) |
| LF59 | 바꿈 | 서버 결과(LF59)와 화면(LF77)으로 나눴다 |
| LF41 | 바꿈 | 서버는 null 을 싣고 화면이 `—` 로 — 화면 행으로 |
| LF44 | 바꿈 | 「다음 검색에 없다」(서버)는 LF76 으로 나눴다 |
| LF61~LF82 | 더함 | 이 설계의 새 갈래(직접 신청 · 두 단계 · mismatch · 다시 계획 · 교환 거르기 · scrypt 0 · 익명 집합 · `device_gone` · 60분 · 접기 · 자기 제외 · 화면 · 3xx · 옛 서버 · 풀 · goodbye · 재시작 · Ctrl-C · MAC · 있는 설정 · scrypt 없음) |

### 1라운드 (head `8acaf3ea6cf1406f9909aa3c518eead46a53f572`, 검증자 둘, HIGH 0 · MED 11 · LOW 15 · unknown 1)

| # | 지적 | 등급 | 1판 | 2판 | 결정 · 행 |
|---|---|---|---|---|---|
| R1-1 | 조회자를 `should_answer` 가 참인 모든 질의로 세면 서버 `.local` 이름의 A · SRV · TXT 풀이(브라우저가 서버 주소를 열 때)까지 「조회」 가 된다 | MED | `should_answer` 가 참인 것 | `_rcm._tcp` 서비스 PTR · ANY 질의만(`asks_for_service`), 훅은 PR1 `Responder.on_query` | 394 고침 · F18 고침 · LF84 · 변이 `viewer-hook-counts-any-question` |
| R1-2 | ready 증명이 공개 knock id 만으로 아무에게나 코드 키 MAC · kind · pool 을 준다 — m5tc 의 「맞는 증명 전엔 아무것도 안 준다」 가 조용히 바뀜 | MED | 본문의 `knock_id` 로 창을 찾아 ready | 기기 비밀 `knock_secret` · `knock_id = sha256(…)` 파생, ready 는 파생 id 의 창에만, 그 밖은 `waiting` 바이트. §1 표에 넓힘 · 좁힘을 정직하게 | 420 · 397 고침 · T15~T18 · LF85 · LF86 · 변이 `knock-ready-any-window` · `knock-id-not-derived` |
| R1-3 | mismatch 보고 두 요청으로 정당한 창을 닫는다 · 익명 답에 풀 이름 | MED | `window_id` 만 맞으면 mismatch 로 닫음 | mismatch · claim 모두 기기 비밀이 있어야 그 창에 닿는다(없으면 404 · 창 그대로). 한 번에 닫기는 유지, 별도 카운터 안은 버림. 익명 답에 pool 없음 | 416 고침 · LF87 · 변이 `knock-mismatch-without-secret` |
| R1-4 | 익명 두 쓰기 · `search_knocks` 수집에 출발 주소별 · 전체 상한 없음, `devices_truncated` 정의가 둘 | MED | 목록 32 만 | 속도 상한(주소 20 · 전체 200 / 10초, 429), 주소당 4행, 수집 128, 밀어냄 순서, `devices_truncated` 정의 하나 | 419 고침 · 421 · F46 · F47 · LF14 고침 · LF96~LF101 · T22 |
| R1-5 | §7 빠진 행: 창을 knock id 에 묶는 규칙 · 형식 오류 400 이 창 조회 전 · 413 · 깊이 초과 · 비 JSON · claim 503 · `POST /pair` 반쪽 입력 · code 형식 오류 · 와이어 MAC 벡터 · 같은 knock id 로 행 이름 덮어쓰기 | MED | 행 없음 | LF88(묶음) · LF90(형식 400 이 창 조회 전) · LF91(413) · LF92(비 JSON · UTF-8 · 깊이) · LF93(503) · LF94 · LF95(`POST /pair`) · LF85(벡터, `knock-ready-mac-skips-kind` 가 PR1 에서 빨개짐) · LF89(덮어쓰기 — 직접 신청은 420 으로 막혀 다른 id 가 되고, mDNS 위조는 422 로 막음) | 398 고침 · 422 |
| R1-6 | 실기가 같은 망 운영 서버에 노크하거나 `~/.config/rcm` 에 쓸 수 있음 · 시험 서버 `advertise = false` 규칙과 LAN 모드 · 조회자 실기가 맞지 않음 | MED | 「한 호스트의 루프백 mDNS」 실기, LF21 · LF22 가 맥 · 리눅스 | §7 「실기 규칙」: advertise=false · 격리 HOME · `--config` · `--server` 직접 신청만 · 하네스 알림기 · LAN 모드 실기 없음. LF21 · LF22 를 한 호스트 `--server` 로, 실기로 못 보는 것은 오너 두 기기 실기 LF57 · LF58 · LF109 · LF110 에 대신 잠그는 행을 이름으로 | 423 · F45 · F50 · F51 · LF108 |
| R1-7 | WSL2 에서 `--server` 없이 돌면 듣는 이 없이 「알리는 중」 만 보인다 | MED | 안내 없음 | 처음에 WSL 경고, 찾은 코디네이터 수 줄(0 이면 120초마다) | 424 · F49 · LF104 · LF105 |
| R1-8a | 광고가 꺼진 서버에서 `via` 힌트 「최대 30초」 가 틀린 말 | LOW | 한 문장 | 광고 꺼짐이면 「`--server` 로 다시 시작」 | §4.6 · LF106 |
| R1-8b | 기기 쪽 아웃바운드(위조 mDNS 주소로 신청)가 위협 모델에 없음 | LOW | 없음 | T21 | 404 · 420 |
| R1-8c | `file:line` 어긋남: `cli.py:19-25` · `setup.py:1011` · `setup.py:1387-1391` · `configuration.md` 의 「Pairing」 절(없음) | LOW | `cli.py:17-23`/`19-23` · `setup.py:1006-1009` · `:1385-1390` · 「Pairing 아래」 | F22 · F29 · F25 고침, F52 로 실제 절 이름, §5 문서 자리 고침(PR3 은 `configuration.md` 를 고치지 않고 `operating.md` 만) | — |
| R1-8d | mdns 변이가 PR1 범위와 맞지 않음(`encode_response` 에 서비스 인자가 없다) | LOW | `mdns-server-response-bytes-changed` | `mdns-responder-answers-knock-service` 로 바꿈 | — |
| R1-8e | LF18 이 PR 둘(PR1 표 · PR3 내용) | LOW | LF18 = `knocks_from_records` + `devices` | LF18(PR1, `knocks_from_records`) · LF83(PR3, `devices`)로 나눔 | — |
| R1-8f | 머지 순서 서술이 둘(「아무 순서」 와 「PR3 뒤」) | LOW | 표 칸마다 다른 말 | §5 의 한 문장이 정본, 표 칸은 순번 | 417 고침 |
| R1-8g | §0 의 「T4 를 그대로 지킨다」 가 과장 — 코드는 관리자 브라우저 → 서버 `POST /pair` 로 지난다 | LOW | 「T4 를 그대로 지킨다」 | §0 · §1 · T17 이 같은 말: 기기 ↔ 서버에 코드 없음(301), 브라우저 → 서버 한 번(T4(d) 급) | — |
| R1-8h | PR5 문서 목록에 `README.ko.md` 없음 | LOW | `README.md` 만 | `README.ko.md` 더함(PR5 shared, LF60) | — |
| R1-u | 시나리오 추적 미실행 | unknown | — | 메인 세션이 1판에 돌림: 형식 문제 없음. 2판 재료에도 돌림(out.json) | — |

검증 기록의 LOW 15 가운데 위 R1-8a~R1-8h 에 묶이지 않은 나머지는 이 판을 쓴 지시 파일(in file)에 없어서 처리하지 않았다. 메인 세션이 검증 원문과 맞춰 본다.

### 2판에서 바뀐 시나리오 행

| 행 | 처리 | 까닭 |
|---|---|---|
| LF14 | 바꿈 | 출발 주소 500개 · 한 검색으로 못 박고 `devices_truncated` 468 을 수집 372 + 목록 96 으로(정의 하나, 419) |
| LF16 | 바꿈 | mDNS 답이 먼저, 직접 신청은 그 두 주소 가운데 하나에서 — 확인된 뒤의 mDNS 답은 행을 바꾸지 않으므로(422) |
| LF18 | 바꿈 | `devices` 를 LF83(PR3)으로 나눔 |
| LF21 · LF22 | 바꿈 | 한 호스트 `--server http://127.0.0.1:<시험 포트>` 로(423). 리눅스는 LF57 로 |
| LF10 · LF63 | 바꿈 | claim · mismatch 가 기기 비밀을 싣는다는 것을 시나리오에 적음(결과는 그대로) |
| LF60 | 바꿈 | `README.ko.md` 를 더함 |
| LF57 · LF58 | 다시 올림 | 오너 두 기기 실기(1판 §12 에서 버렸던 행) |
| LF83~LF110 | 더함 | 1라운드 지적 R1-1~R1-8 |

### 2라운드 (head `24dcd2be19e06bd9448de1206eddc4f95c82b71f`, 검증자 둘, HIGH 0 · MED 1 · LOW 6 · unknown 0)

| # | 지적 | 등급 | 2판 | 3판 | 결정 · 행 |
|---|---|---|---|---|---|
| R2-1 | `NEARBY_ROWS_PER_ADDR` 상한이 밀어내지 않고 거절해, 출발 주소를 속인 mDNS 가짜 행 넷이 그 주소의 진짜 직접 신청을 `waiting` 으로 숨긴다(NAT · 재시작에도 걸림) | MED | 그 주소의 행이 4개면 새 id 거절 | 그 주소의 확인되지 않은 행부터 밀어냄 → 낡은 확인 행 → 살아 있는 확인 행뿐이면 거절. mDNS 답은 확인 행을 밀지 못함 | 425 · 419 고침 · T15 · LF111 · LF112 · LF113 · LF114 · LF98 고침 · 변이 `nearby-addr-cap-never-evicts` |
| R2-2 | 여러 주소의 지속 홍수에서 정상 기기가 못 붙을 수 있다는 것을 T22 가 말하지 않음 · 거절을 주소별로 셀지 | LOW | 「그 10초 동안 429(다시 시도)」 | T22 · §9 에 정직하게(전체 칸은 서버 하나라 `--server` 로도 못 피함), 처방은 거절 요약 로그로 출발 주소를 찾아 빼기 + 그동안 `rcm pair` / `rcm setup --pair`. 거절은 칸에 안 셈(한 주소가 전체를 막지 않게), 주소별 거절 수는 요약 로그에만 | 426 · T22 · F56 · LF117 · LF118 |
| R2-3 | 주소당 20/10초에 여유 없음(기기 넷이면 꽉 참) | LOW | 20 · 200 | 40 · 400(기기 하나 10초 많아야 8번 → 기기 다섯, 전체는 주소 칸의 10배 유지) | 421 고침 · LF96 · LF97 고침 |
| R2-4 | 상한기의 claim 공유 · 창 초기화 · 429 미계수 행과 변이 없음 | LOW | 행 · 변이 없음 | LF115 · LF116 · LF117(+ 시험용 읽기 `tracked_addrs()`) | 변이 `knock-rate-claim-separate-bucket` · `knock-rate-window-never-resets` · `knock-rate-counts-refused` |
| R2-5 | 실제 서버의 429 · `Retry-After` 를 실제 기기 코드가 읽는 e2e 없음 | LOW | LF107(가짜 서버)만 | LF119(PR5, 진짜 서버 + 진짜 기기 코드, 같은 가짜 시계) | `knock-ignores-retry-after` 가 LF119 에서도 빨개짐 |
| R2-6 | 비밀을 가진 쪽(기기가 신청한 서버 · 경로 위 엿보기)의 행 이름 덮어쓰기가 T16 에 없음 | LOW | 없음 | T16 (e) · 행 칸 `changed_since_first` · 웹 「처음 본 때」 · 바뀜 표지 · 대화상자 경고 | 427 · LF120 · LF121 · 변이 `nearby-changed-not-flagged` · `nearby-changed-not-shown` |
| R2-7 | 결정 420(m5tc 계약 넓힘)이 오너에게 보이는 항목이 아님 | LOW | 「위임 — 메인 세션 … 파생 방식은 추천」 | §11 420 행 「⛔ 오너 확인 — 위임(메인 세션), 완료 보고서에 보고」, §6 2 에 「m5tc 291 의 계약을 넓힘(결정 420)」 | 420(정한 것은 그대로) |

### 3판에서 바뀐 시나리오 행

| 행 | 처리 | 까닭 |
|---|---|---|
| LF96 · LF97 | 바꿈 | 421 의 값 40 · 400 으로(LF97 은 주소 50개 × 10번) |
| LF98 | 바꿈 | 「한 10초 창 안 · 모두 `stale` 아님」 을 못 박음 — 425 에서 거절은 살아 있는 확인 행뿐일 때만 |
| LF111~LF114 | 더함 | R2-1(주소 상한의 밀어냄 · 재시작 · NAT · mDNS 는 확인 행을 못 밈) |
| LF115~LF118 | 더함 | R2-4 · R2-2(같은 칸 · 창 비움 · 거절 안 셈 · 요약 로그) |
| LF119 | 더함 | R2-5 |
| LF120 · LF121 | 더함 | R2-6 |

### 마지막 라운드 (head `d5de7604be9b4a380ddac869007c440ceafb7503`, 검증자 하나, HIGH 0 · MED 1 · LOW 4 · unknown 0)

메인 세션이 머지 전에 직접 고쳤다.

| # | 지적 | 등급 | 고침 |
|---|---|---|---|
| R3-1 | 목록 상한(32)의 밀어냄 순서가 도착 종류를 가르지 않아, mDNS 답이 확인된 행을 밀어낼 수 있다(결정 422 · 425 원칙과 어긋남). ② 에 `stale` 조건도 없다 | MED | 목록 상한도 주소 상한처럼 가른다: 직접 신청은 확인 안 된 행 → `stale` 확인 행 → 넣지 않음, mDNS 답은 확인 안 된 행만. 419 고침 · LF122 · 변이 `nearby-list-cap-mdns-evicts-confirmed` |
| R3-2 | LF118 의 거절 시각이 60초 배수에 걸려 「정확히 3줄」 이 `>=` · `>` 와 부동소수 누적에 따라 흔들릴 수 있다 | LOW | 0.05초부터, 정수 밀리초 틱으로 센다 |
| R3-3 | 대화상자 경고의 「처음 신청(<처음 본 때>)」 은 mDNS 로 먼저 본 행이면 기준(처음 직접 신청)과 다르다 | LOW | 처음 직접 신청한 시각을 보인다고 적음 |
| R3-4 | `stale` 10초가 기기의 `Retry-After` · 묻기 주기와 같아, 429 로 물러난 확인 기기가 같은 주소의 다섯째 기기에 밀릴 수 있다 | LOW | 받아들임: 밀린 기기는 다음 신청에 새 행으로 다시 들어오고(같은 knock id), 창에 묶인 행은 밀리지 않으니 연결 중인 기기는 영향이 없다. NAT 뒤 다섯 대 이상 + 홍수가 겹칠 때만 일어난다 |
| R3-5 | `addrs` 다섯째 주소의 동작이 정해져 있지 않다 | LOW | 넣지 않고 `changed_since_first` 의 `addr` 만 켠다고 적음 |

## 13. 구현하며 바뀐 것 (Changed while implementing)

비어 있다. 승인 뒤에 메인 세션만 채운다.
