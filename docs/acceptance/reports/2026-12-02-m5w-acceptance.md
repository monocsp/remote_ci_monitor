# M5w 실기 확인 (같은 망 기기 찾기와 웹에서 연결)

- 날짜: 2026-12-02
- 대상: 브랜치 `test/m5w-knock-e2e-live-acceptance`. 판정표의 하네스 실행은 커밋
  `14657f846cf1fbb0b8aaf0b4831bbde9ff19df43` 에서 돌렸다. P3 1라운드 지적을 고친 하네스가 든
  커밋이다. 고정한 기준은 `dev` 의
  `c7253e8abff4b6baba73207b0aefd33b6bc4853d` 이고, 여기에 아직 `dev` 에 머지되지 않은 PR4 의 head
  `ae87c465d863b58ce4248566a546e40696ea04ca` 를 머지 커밋으로 합쳐 두었다. 그래서 웹 · 서버 · 기기
  코드가 모두 진짜다.
- 포함한 PR: 명세 #327, PR1 knock 와이어와 mDNS 레코드 #328, PR2 기기 쪽 `rcm setup --knock` #331,
  PR3 서버의 근처 목록과 knock 창 #330, PR4 웹의 근처 기기 탭 #329(머지 전 head). 이 PR 은 시험 ·
  하네스 · 문서 · 이 보고서만 더하고 `src/` 를 바꾸지 않는다.
- 명세: `docs/m5w-workplan.md` 의 §5 PR5 행, §7 시나리오 표와 「실기 규칙」(결정 423), §4 계약.

## 다시 돌리는 법

pytest 로 도는 e2e 는 다음 한 줄이다. 진짜 서버를 프로세스 안에 띄우고 기기 쪽 setup 본체를 그대로
붙인다. 시간은 손으로 미는 시계 하나로 가고, 진짜 망에 알리거나 묻지 않는다. 1초 남짓 걸린다.

```sh
./.venv/bin/python -m pytest tests/test_knock_e2e.py -q
```

실기 하네스는 워크트리에서 다음처럼 돌린다. 1분 남짓 걸린다. 판정 표는 `--list` 가 찍는다.

```sh
bash scripts/acceptance/m5w_live.sh
M5W_PORT=8851 M5W_NAME=<새 이름> bash scripts/acceptance/m5w_live.sh
```

하네스는 시작 전에 `.venv/bin/rcm` 이 실제로 돌리는 파이썬과 도우미의 파이썬이 둘 다 이 체크아웃의
`src/` 를 들여오는지 본다. 아니면 종료 2 로 멈춘다. 포트는 8790~8899 에서 빈 것을 고른다. 시험 폴더는
`~/.local/share/rcm-devtest-m5w-<이름>` 으로 새로 만들고, 있는 폴더는 받지 않는다. 하네스는 어떤 폴더도
지우지 않고 끝에 폴더 경로를 찍는다. 증거를 본 뒤 그 경로 하나로 지운다. 종료 코드는 FAIL 이 있으면 1,
시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0 이다. Ctrl-C 나 TERM 이면 띄운
프로세스를 거둔 뒤 130 이다.

하네스의 안전 검사는 pytest 가 잠근다. 다음 시험은 스크립트를 source 해서 검사 함수만 부르고, 서버나
rcm 프로세스는 띄우지 않는다.

```sh
./.venv/bin/python -m pytest tests/test_acceptance_m5w_live.py -q
```

이 시험은 포트 8787 · 8788 · 범위 밖 포트, 이미 있는 시험 폴더, `/tmp` 아래 폴더를 거절하는지 본다.
`advertise = true`, loopback 아닌 bind, `public_url` 없음, 알림 훅, include 가 든 `server.toml` 도
거절해야 한다. 신호는 기록한 시작 시각이 같은 프로세스에만 가야 하고, `--list` 는 실기 네 행을 내야
한다. `--server` 없는 `--knock` 기기 명령이 스크립트에 없다는 것도 본다.

## 설정

시험은 Apple Silicon Mac 한 대(macOS 27.2.1, Darwin 27.2.0, Python 3.11.15, 워크트리의 rcm 0.14.2)에서
했다. 이 Mac 에서는 운영 rcm 이 서비스로 돌며 포트 8787 을 쓴다. 운영 설정과 데이터 폴더는 읽지도
쓰지도 않았다.

- 시험 서버: 워크트리의 `.venv/bin/rcm serve`, bind `127.0.0.1`, `advertise = false`, `public_url`
  `http://127.0.0.1:<시험 포트>`, `lanes = 0`, heartbeat 2초, 알림 훅 없음. 하네스는 서버를 띄우기 전에
  port · advertise · data_dir · bind · public_url 다섯 값과 알림 훅 0 을 읽고, 하나라도 다르면 멈춘다.
  프리셋은 표식만 찍는 가짜 `m5w-ok` 하나다.
- 기기: 역할마다 시험 폴더 안의 HOME 과 XDG 폴더, 시험 경로의 `--config` 로 돈다. 셸의 `RCM_*` 는
  지운다. 기기는 언제나 `--server http://127.0.0.1:<시험 포트>` 로 직접 신청한다. LAN 모드 기기는 같은
  망의 운영 서버에 knock 을 보내므로 돌리지 않았다(실기 규칙 3).
- 알림기: `_rcm-knock._tcp` 알림은 하네스의 파이썬이 PR1 의 `KnockResponder` 를 새 기기 비밀의 knock
  id 로 띄워 보인다. 끝에 goodbye 를 보낸다. 알림기는 어떤 서버에도 신청하지 않는다(실기 규칙 4).
- 관리자: 웹의 「연결」 대화상자가 보내는 것과 같은 admin 라우트(`GET /pair/nearby`, `POST /pair`)를
  부른다. 화면은 CDP Chrome(`tests/test_web_browser.py`)으로 근처 기기 탭의 「검색」 과 머신 표를 본다.
  Chrome 만 진짜 HOME 으로 돈다.
- 신호는 하네스가 기록한 pid 와 시작 시각이 지금도 같을 때만 보낸다. 예외는 웹 도우미가 띄운
  Chrome 이다. 명령줄에 이 실행의 프로필 폴더가 든 프로세스만 찾아 멈추고, CLEANUP 이 남은 수를
  센다. 실패해도 EXIT 트랩이 띄운 프로세스를 모두 멈춘다.
- launchctl: 하네스는 부르지 않는다. `rcm setup --role worker` 는 같은 라벨의 서비스가 이미 있는지
  `launchctl print gui/<uid>/<라벨>` 로 한 번 묻는다. 읽기만 하는 조회이고, 라벨은 이 실행의 시험
  라벨이다. 같은 setup 은 운영 자리에 쓰지 않으려고 진짜 계정 홈의 서비스 파일 자리를 읽는다.

## 판정표

e2e 는 pytest 로, 실기는 커밋 `14657f84` 에서 돌린 하네스(시험 폴더 `rcm-devtest-m5w-live-3d3cbf5f`,
포트 8790, 종료 0)로 판정했다.

| ID | 한 일 | 명령 | 관찰 | 판정 |
|---|---|---|---|---|
| LF3 | 웹에서 시작한 연결 한 번: 검색 → 창 열기 → 취소 → 다시 열기 → claim → 목록 | `pytest tests/test_knock_e2e.py::test_lf3_…` | 관리자가 받은 응답 일곱과 서버 로그에 토큰 · `pair_secret` · 그 키가 0건. 기기와 서버 사이 녹음에서는 claim 연결의 답에만 있다 | PASS |
| LF8 | 같은 흐름의 기기 ↔ 서버 바이트 전부와 기기의 mDNS 패킷을 녹음 | `pytest …::test_lf8_…` | 코드의 네 꼴(하이픈 · 뺀 꼴 · 소문자)이 녹음과 패킷과 관리자 응답에 0건. 같은 녹음에서 토큰은 찾힌다(대조) | PASS |
| LF9 | 시험 서버 둘이 모두 대기 기기에 창을 연다 | `pytest …::test_lf9_…` | 기기 설정의 서버는 하나, 두 서버의 짝지은 토큰 합 1, claim 뒤 다른 서버로 신청 0. 다른 창은 열린 채 있다가 그 서버 시계 10분 1초 뒤 `closed` · `expired` | PASS |
| LF23 | 창을 연 뒤 기기의 claim 바로 전에 「취소」 | `pytest …::test_lf23_…` | 창 `closed` · `cancelled`, 기기의 claim 은 404 `no_pairing_window`, 토큰 행 그대로, 설정 파일 없음. 기기는 다시 `waiting` 을 받으며 기다린다 | PASS |
| LF25 | 기기가 ready 를 받은 뒤 claim 전에 서버 재시작(같은 data_dir · 포트) | `pytest …::test_lf25_…` | 재시작 뒤 claim 404, 창 목록 비어 있음, 토큰 행 그대로, 짝지은 토큰 0 | PASS |
| LF32 | 출발 주소 127.0.0.1 에서 듣는 가짜 수신기를 두고 검색 · 창 · claim | `pytest …::test_lf32_…` | 수신기 accept 0, 프로세스의 TCP 연결은 모두 중계와 서버 포트로만 | PASS |
| LF61 | `--server` 로만(알림기를 부르면 시험이 실패) 기다리는 기기 | `pytest …::test_lf61_…` | 첫 신청 전 목록에 없고, 첫 신청의 답을 받은 그때(0초) `via: ["direct"]` 행 | PASS |
| LF119 | 같은 루프백 주소의 신청 40번으로 상한을 채운 뒤 진짜 기기 | `pytest …::test_lf119_…` | 첫 신청 429 · `Retry-After: 10` · `knock_rate_limited`, 429 는 한 번, 다음 신청은 10.0초 뒤 `waiting`, 창이 열린 뒤 `worker.toml` 과 종료 0 | PASS |
| LF21 | `rcm setup --role worker --knock --server <시험 URL>` 을 띄우고 관리자가 그 줄에 worker 창(pool default, 이름 `m5w-w1`)을 연다 | `bash scripts/acceptance/m5w_live.sh` | setup 종료 0, `paired with … as 'm5w-w1' · pool default` 줄, `worker.toml` 0600(token · pair_secret 꼴), `rcm worker --check` 종료 0, `rcm worker` 를 띄운 뒤 `/api/machines` 와 웹 머신 표의 `tr[data-machine="m5w-w1"]` 에 있다 | PASS |
| LF22 | 같은 길로 client 창(이름 `m5w-c1`) | 같은 하네스 | setup 종료 0, `client.toml` 0600(token · pair_secret 꼴), `rcm check` 종료 0 | PASS |
| LF108 | 알림기가 알리는 동안 근처 기기 탭에서 「검색」 을 누른다 | 같은 하네스 | 그 knock id 의 줄이 「mDNS 만(확인 안 됨)」 으로 3.05초 뒤에 보였다(상한 4초). 페이지 오류 0, goodbye 보냄. admin 라우트로 다시 물어도 `via` 는 mdns 다 | PASS |
| LF78 | 기기가 기다리는 동안 시험 서버(기록한 pid)에 SIGTERM, 3초 뒤 같은 설정으로 다시 띄운다 | 같은 하네스 | 기기 명령은 끝나지 않았고 traceback 0. 서버가 `/api/health` 에 다시 답한 뒤 첫 조회에서 `via direct` 행이 이미 보였다(0.00초, 상한 3초). 기기의 신청이 그 사이에 먼저 닿았다. 기기는 마지막 SIGTERM 에 130 으로 끝나고 아무것도 쓰지 않았다 | PASS |
| LF60 | 문서 잠금 | `pytest tests/test_docs_m5w.py -q` | README 두 판 · 사용법 두 판 · operating · configuration · PLAN · CHANGELOG 잠금 일곱이 통과 | PASS |

하네스는 같은 실행에서 CLEANUP(띄운 프로세스 모두 사라짐, 남은 Chrome 0)과 OUT-CLEAN(`out/` 의
스무 파일에 비밀 열아홉 꼴 0건)도 PASS 로 찍었다. 1라운드의 실행(커밋 `4556a8a3`, 폴더
`rcm-devtest-m5w-live-35c45fa1`)도 여섯 줄 모두 PASS 였다.

e2e 의 빨강은 임시 고장으로 확인했고, 영구 변이는 LF119 의 `knock-ignores-retry-after` 하나다. 임시
고장은 행마다 제품에 결함을 잠시 넣고 시험이 단언에서 빨개지는 것을 본 뒤 되돌린 것이다. 성공 로그에
토큰을 싣기(LF3), 신청 본문에 코드를 붙이기(LF8), 신청마다 기기 주소로 연결하기(LF32), claim 뒤에도
창을 열어 두기(LF9), 창 상태를 보지 않는 claim(LF23), 재시작에도 남는 창(LF25), 목록 갱신
빼기(LF61)가 그렇다. 이 고장들은 `scripts/mutcheck.py` 에 없으므로 rcm-ci 가 다시 돌리지 않는다.
LF119 는 `scripts/mutcheck.py` 의 변이 `knock-ignores-retry-after` 에서 429 를 다섯 번 받아
빨개진다. rcm-ci 는 이 변이를 판마다 돌린다.

## 발견

제품 결함은 찾지 못했다. 하네스를 만드는 동안 세 번 실패했고 셋 모두 하네스의 잘못이었다.

- 처음 실행에서 LF22 의 `rcm check` 가 종료 1 이었다. 원격 워커가 하나도 없어 「capacity」 줄이
  FAIL 이었기 때문이다(서버 `lanes = 0`). 문서대로의 동작이다. 하네스는 LF21 의 워커를 먼저 띄우도록
  순서를 바꿨다.
- 웹 도우미가 토큰을 넣은 뒤 해시만 바꿔 근처 기기 탭을 열어 페이지가 토큰을 다시 읽지 않았다. 쿼리를
  바꿔 새로 읽게 고쳤다.
- 줄을 찾는 JavaScript 식에 중괄호가 두 겹으로 남아 식이 매번 예외였다. 고친 뒤 화면과 admin 라우트가
  같은 줄을 보였다.

앞 리드가 남긴 항목도 확인했다. 서버는 429 를 보낸 뒤 읽지 않은 본문을 두고 연결을 닫으므로 기기가
ECONNRESET 을 볼 수 있다는 걱정이었다. LF119 에서 진짜 기기는 진짜 소켓으로 429 와 `Retry-After` 를
그대로 받았다. 다만 이 확인은 이 Mac 의 루프백 한 번이고, 부하 아래의 재현은 하지 않았다.

## 못 본 것과 이유

- LAN 모드 기기(`--server` 없음): 같은 망의 운영 서버에 knock 이 간다(실기 규칙 3). 대신 e2e 의
  LF3 · LF8 · LF9 · LF32 가 LAN 모드 기기를 가짜 mDNS 소켓과 가짜 `discover` 로 돌렸다. 실물은 오너
  실기 LF109 다.
- 조회자(「이 서버를 찾은 컴퓨터」): 시험 서버가 `advertise = false` 라 응답기가 없다(실기 규칙 5).
  오너 실기 LF110 이 맡는다.
- 리눅스와 WSL2 기기: 이 저장소의 실기 수단에 그 호스트가 없다. 오너 실기 LF57 · LF58 이 맡는다.
- 다른 호스트의 출발 주소: 모든 기기가 127.0.0.1 에서 신청했다. 주소당 행 상한과 밀어냄은 PR3 의 단위
  시험이 잠근다.

## 오너가 할 실기

두 기기가 같은 공유기에 있어야 한다. 코디네이터는 이 기능이 든 판으로 운영 반영한 서버다. 웹 화면은
admin 토큰으로 연다. 행마다 대신 잠그는 단위 · e2e 행을 적었다. 실기가 실패하면 그 행들이 놓친 것이다.

| ID | 명령 | 기대 결과 | 대신 잠그는 행 |
|---|---|---|---|
| LF57 | 리눅스 기기에서 `rcm setup --role worker --knock`. 코디네이터 웹의 근처 기기 탭에서 「검색」, 그 이름과 표지의 줄에서 「연결」, 기기 화면의 코드를 친다. 그다음 기기에서 `rcm worker --check` | 리눅스 기기에 `worker.toml` 이 생기고 `rcm worker --check` 종료 0 | LF15 · LF16 · LF21 · LF61 |
| LF58 | WSL2(기본 NAT) 기기에서 `rcm setup --role client --knock --server http://<코디네이터 주소>:8787`. 웹에서 같은 순서로 연결. 그다음 `rcm check` | WSL 기기에 `client.toml` 이 생기고 `rcm check` 종료 0 | LF22 · LF61 · LF104 |
| LF109 | 다른 맥에서 `rcm setup --role worker --knock`(LAN 모드, `--server` 없음). 코디네이터 탭에서 「검색」 과 「연결」. 그다음 `rcm worker --check` | 그 맥에 `worker.toml` 이 생기고 `rcm worker --check` 종료 0. 처음 몇 초 안에 기기가 `found 1 coordinator(s) on this network` 를 찍는다 | LF15 · LF16 · LF21 · LF62 · LF105 |
| LF110 | 광고가 켜진 코디네이터에 다른 컴퓨터가 `rcm discover` 를 한 번 돌린다. 코디네이터 웹의 근처 기기 탭을 다시 읽는다 | 「이 서버를 찾은 컴퓨터」 에 그 컴퓨터의 주소가 `count` 1 로 보인다 | LF20 · LF70 · LF71 · LF84 |

LF109 의 `found 1 coordinator(s)` 는 같은 망에 광고를 켠 코디네이터가 하나일 때의 기대 결과다. 광고를
켠 다른 rcm 서버가 같은 망에 있으면 수가 달라지고 그 주소도 함께 찍힌다. 그때는 수가 아니라 오너의
코디네이터 주소가 목록에 있는지 본다.

macOS 기기에서 LAN 모드가 `cannot send on this network: …` 로 바로 끝나면 그 터미널 앱의 로컬 네트워크
권한이 꺼진 것이다. 시스템 설정에서 켜거나 `--server` 를 준다.

LF57 · LF58 · LF109 의 연결은 시험이 아니라 운영 코디네이터에 진짜 토큰을 만들고 그 기기를 등록한다.
실기를 마친 뒤 그 기기를 남기지 않으려면 다음처럼 되돌린다.

1. 코디네이터에서 `rcm token list` 로 그 기기의 토큰 이름을 찾는다. 연결로 만든 토큰은 `paired from`
   칸에 기기의 호스트와 주소가 있다. `rcm token` 은 운영 서비스가 쓰는 rcm 과 `--config` 로 부른다.
   다른 빌드의 rcm 은 여는 DB 를 마이그레이션한다(docs/operating.md 「Resetting the server's
   identity」 2번).
2. `rcm token revoke <이름>` 으로 그 토큰을 폐기한다. 웹 화면에는 토큰을 폐기하는 곳이 없다. 폐기한
   토큰도 이름은 남으므로, 같은 기기를 같은 이름으로 다시 연결하려면 `--replace` 나 새 이름이
   필요하다(같은 문서 「Before you restore the database or revoke a token」).
3. 시험 기기에서 `rcm worker` 나 그 서비스를 띄웠으면 먼저 멈춘다. 그다음 setup 이 쓴 파일을 지운다.
   worker 로 연결한 기기(LF57 · LF109)는 `worker.toml` 과 서비스 파일이고, client 로 연결한
   기기(LF58)는 `client.toml` 이다. worker 의 setup 은 끝에 그 파일들을 지우는 `to remove:` 줄을
   찍는다(이번 실기 LF21 의 기기 출력에서 확인했다).

## 증거 폴더

하네스는 실행마다 새 폴더를 만들고 지우지 않는다. 이번 작업에서 다섯 번 돌렸고 다섯 폴더가 남아
있다. 마지막 실행이 판정표의 근거다. 처음 세 폴더는 위 「발견」 의 하네스 실패 기록이고, 넷째는
1라운드에서 모두 PASS 였던 실행이다.

- `<HOME>/.local/share/rcm-devtest-m5w-live-092bb6cf`
- `<HOME>/.local/share/rcm-devtest-m5w-live-80ab564f`
- `<HOME>/.local/share/rcm-devtest-m5w-live-daee118d`
- `<HOME>/.local/share/rcm-devtest-m5w-live-35c45fa1`(1라운드, 커밋 `4556a8a3`)
- `<HOME>/.local/share/rcm-devtest-m5w-live-3d3cbf5f`(판정표, 커밋 `14657f84`)

각 폴더의 `out/summary.txt` 가 판정이고 `out/timeline.txt` 가 순서다. `run/` 과 설정 파일에는 시험
토큰과 기기 화면의 코드가 0600 으로 남아 있다. 증거를 본 뒤 폴더 경로 하나씩 지운다.
