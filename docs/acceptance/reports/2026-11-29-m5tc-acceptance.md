# M5t-c 실기 확인 (짝짓기 끝까지 · 위장 서버와 웹)

- 날짜: 2026-11-29
- 대상: 브랜치 `test/m5tc-live-pairing-acceptance`. 검증한 head 는 검증자 결과와 함께 메인 세션이
  적는다(아래 「검증자 결과」). 이 브랜치의 `src/` 와 `web/` 는 `dev` 의
  `2d1bcaa60d3bbac6d982572b41e9a330024e172f` 와 같다. M5t-c 의 PR1(#293), PR2(#295), PR3(#296),
  PR4(#299), PR5(#301)가 모두 머지된 판이다. 이 PR 은 하네스와 이 보고서만 더하고 `src/` 를 바꾸지 않는다.
- 명세: `docs/m5tc-workplan.md` 의 §5 PR6 행과 §7 의 PI31 · PI32 행이다. 완료 줄은 PI25 를, 워커 문장은
  §4.3 판정 표의 J2 · J4 · J6 을 따른다. 문장과 종료 코드가 명세와 다른 곳은 §13 의 PR1~PR5 표대로
  구현을 기준으로 본다.
- 다시 돌리는 법: 워크트리에서 `bash scripts/acceptance/m5tc_live.sh` 를 돌린다. 1분쯤 걸린다. 검출기만
  볼 때는 `--self-test`(rcm 없이 2초쯤), 판정 ID 표는 `--list` 다. 포트는 8870~8899 에서 빈 것을 고르고,
  서버 포트는 `M5TC_PORT` 로 정할 수 있다. 시험 폴더를 통째로 남기려면 `M5TC_KEEP=all` 을 준다.
- 종료 코드: FAIL 이 하나라도 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 하나라도 있으면 3 이다.
  모두 PASS 여야 0 이다. 앞 단계가 막혀 돌지 못한 판정도 UNKNOWN 줄을 받는다.

## 무엇을 어디서 어떻게 돌렸나

시험은 Apple Silicon Mac 한 대(macOS 27.2.1, Darwin 27.2.0, Python 3.11.15, rcm 0.12.0)에서 했다.
이 Mac 에서는 운영 rcm 이 서비스로 돌며 포트 8787 을 쓴다. 하네스는 그 옆에 시험 서버를 따로 띄운다.

- 시험 서버: 워크트리의 `.venv/bin/rcm serve`, bind `127.0.0.1`, `advertise = false`, `lanes = 0`(잡은
  원격 워커만 받는다), `public_url` 은 아래 중계의 URL, heartbeat 2초, `worker_timeout_seconds` 30.
  알림 훅은 없다. 프리셋은 `sh -c` 로 표식만 찍는 가짜 둘이다. 기본 풀의 `m5tc-ok` 와 다른 풀의
  `m5tc-other` 를 두어, 창이 찍는 「그 풀로 갈 프리셋 수」가 1 이어야 하게 했다.
- 시험 폴더: `<HOME>/.local/share/rcm-devtest-m5tc/live-<무작위>`. 하네스가 실행마다 새로 만든다.
  `/tmp` 아래, 운영 경로, 이미 있는 폴더는 아무것도 만들기 전에 거절한다(종료 2).
- 환경: rcm 명령은 역할마다 시험 폴더 안의 `HOME` 과 XDG 폴더 넷으로 돈다. 코디네이터는 `home`,
  일회용 워커는 `whome`, 클라이언트는 `chome` 이다. 셸의 `RCM_*` 는 비운다. 워커 설정은
  `rcm setup --pair` 가 쓴 `whome/cfg/worker.toml` 하나이고, 서비스 라벨은
  `com.example.rcm-m5tc-live-<무작위>` 다. 하네스는 launchctl 을 부르지 않는다.
- 신호: 하네스가 띄운 자식에게만, 띄울 때 적은 pid 와 시작 시각이 지금도 같을 때만 보낸다.
- 비밀: 코드는 `rcm pair` 의 화면 파일(0600)에만 있고 셸 변수로 `rcm setup` 의 stdin 에 간다. 토큰은
  0600 파일과 환경 변수로만 간다. 요청 캡처도 실행 폴더 안 0600 이다.
- 정리: 끝나면 실패해도 띄운 프로세스를 모두 거두고, 이 실행이 만든 작업 폴더를 지운다. 증거 `out/`
  만 남긴다. `out/` 에 비밀이 0건인지는 PI31-g 가 본다.

운영 서버 · 운영 설정 · 운영 data_dir 는 읽지도 열지도 않았다.

## 하네스가 만드는 장면

PI32 의 위장 서버를 명세는 별칭 루프백 주소(예: 127.0.0.2)에 띄우라고 한다. macOS 는 `lo0` 에 별칭이
없으면 그 주소에 bind 하지 못하고, 별칭을 만들려면 sudo 가 필요하다. 하네스는 sudo 를 쓰지 않는다. 그래서
워커가 부르는 주소를 중계 하나로 두고, 중계가 그 주소 뒤의 서버를 바꾼다. 위장 서버는 127.0.0.2 에 bind 가
되면 거기에, 안 되면 127.0.0.1 의 다른 포트에 뜬다. 이 Mac 에서는 bind 가 되지 않아 127.0.0.1 에 떴다.
「같은 주소를 다른 머신이 잡았다」는 상황은 두 방식에서 같다.

1. 중계(`run/relay`)는 서버의 `public_url` 이다. `rcm pair` 가 그 URL 을 찍고, 워커는 그 URL 로 짝짓고
   일한다. 중계는 모든 연결의 메서드 · 경로 · Authorization 머리가 있었는지를 적는다. 머리의 값은 적지
   않는다. 바이트를 그대로 적는 것은 `/pair/*` 요청뿐이고, 이것이 교환 요청 캡처다.
2. 주소를 옮기기 전에 중계가 잠깐 연결을 거부한다. 워커가 「확인 전」으로 돌아가 J4 문장을 낸 것을 본
   뒤에야 중계를 위장 서버로 잇는다. 하네스가 이미 확인된 연결로 토큰 요청을 위장 서버에 흘려보내는
   장면을 만들지 않으려는 순서다.
3. 위장 서버는 자기 `pair.key` 로 형식이 맞는 hello 답을 낸다. 짝지은 코디네이터의 키가 아니므로 워커의
   검증은 J2 다. 다른 요청에는 404 를 낸다. 받은 요청은 모두 메서드 · 경로 · Authorization 유무로 적고,
   바이트도 0600 캡처에 남겨 PI31-g 의 비밀 찾기가 함께 본다.
4. 위장 서버를 내리고 중계를 진짜 서버로 되돌린 뒤, 같은 워커 프로세스가 다시 붙는지 본다.

비밀 찾기가 0건을 내도 찾기 함수가 고장 난 것일 수 있다. 그래서 같은 실행에서 찾을 값을 모두 담은
대조군을 메모리에 만들어 찾게 하고, 하나라도 못 찾으면 PI31-g 를 UNKNOWN 으로 둔다(PLAN.md 「fail-open
금지」). `--self-test` 는 심은 가짜 비밀(소문자 · 대시 없는 코드, Authorization 머리의 토큰,
pair_secret 의 키 부분)을 찾는지, Authorization 머리를 실은 요청을 위장 서버 기록이 세는지, 중계가
거부한 뒤 같은 포트로 다시 여는지를 rcm 없이 본다.

## 시나리오 표

「확인할 결과」 칸은 `docs/m5tc-workplan.md` §7 의 PI31 · PI32 행을 결과 단위로 나눈 것이다. 「리드
시험 실행」 칸은 P2 리드가 2026-11-29 09:53(KST)에 돌린 실행(`live-76de6cb7`, 아래)의 판정이다. 검증자
칸은 P4 의 두 live-verifier 가 각자의 시험 서버에서 하네스를 돌리고 그 결과 파일을 직접 열어 본 뒤
채운다.

| 행 | 확인할 결과 | 판정 ID | 하네스가 보는 것 | 리드 시험 실행 | 검증자 1 | 검증자 2 |
|---|---|---|---|---|---|---|
| PI31 | 창을 열 때의 화면이 PI25 (a) 대로다 | PI31-a | `rcm pair --worker` 화면의 코드 한 줄 · `kind: worker · pool: default · name: m5tc-w1 · presets that can go there: 1` · `public_url` 과 같은 URL · `expires: … local time (in 5 min)` · stderr 의 기다림 줄 · 루프백이라 경고 0 | PASS | | |
| PI31 | 워커의 완료 줄이 PI25 (b) 대로이고 코드 입력 뒤 두 번째 승인이 없다 | PI31-b | `rcm setup --role worker --pair` 종료 0(코드는 stdin 한 줄, 묻는 것 없음) · `paired with <URL> as 'm5tc-w1' · pool default · 1 presets can come here · results go back to the coordinator and the requester's rcm wait gets them` · `worker.toml` 0600 · server · name · pool · pair_secret 꼴 | PASS | | |
| PI31 | 코디네이터의 완료 줄이 PI25 (b) 대로다 | PI31-c | `rcm pair` 종료 0 · `paired: worker 'm5tc-w1' · pool default · host <host> · from 127.0.0.1 · at … local time` · `next: rcm machines … rcm token revoke m5tc-w1` | PASS | | |
| PI31 | 엉뚱한 머신을 `rcm token list` 의 paired from 으로 알아본다(PI25 (c)) | PI31-d | `rcm token list` 의 `m5tc-w1` 행에 `<host> @ 127.0.0.1` | PASS | | |
| PI31 | 워커가 붙어 잡을 끝내고 요청자의 `rcm wait` 가 0 으로 끝난다 | PI31-e | `/api/status` 에 idle · 기본 풀 잡 #1 succeeded · 잡의 `worker` 가 `m5tc-w1` · `rcm wait --job 1` 종료 0 | PASS | | |
| PI31 | 폐기 뒤 워커 호출이 401 이고 워커는 종료 0 이다 | PI31-f | `rcm token revoke` 종료 0 · 그 토큰으로 `GET /worker/spec` 401 · 워커 로그에 J6 문장 · 워커 종료 0 · 상태 파일 `token_rejected` | PASS | | |
| PI31 | 모든 로그와 교환 요청 캡처에 코드 · 토큰 · `pair_secret` 이 0건이다 | PI31-g | 교환 요청 캡처 있음(`POST /pair/exchange` 1번) · `out/` · 실행 폴더 · 서버와 워커의 data_dir(DB · 잡 로그 · 세션 · 상태 파일) · 서비스 파일 62개에서 코드(네 꼴) · 워커 토큰 · `pair_secret` 과 그 키 · 시험 admin · client 토큰 0건 · 대조군은 모두 찾음 | PASS | | |
| PI32 | 위장 서버 요청 기록에 hello 만 있다 | PI32-a | 위장 서버 기록 4건이 모두 `POST /pair/hello`, Authorization 머리 0. 워커 hello 2번과 `--check` · doctor 의 hello 각 1번이다 | PASS | | |
| PI32 | 워커는 종료하지 않고 J2 문장을 내며 hello 를 되풀이한다 | PI32-a · PI32-b | 같은 pid · 시작 시각 · 워커 로그에 J2 문장(`client.hello_sentence` 가 만든 글 그대로) · 검사 전 워커 hello 2번 · 상태 파일 `failing` · `hello_bad_mac` | PASS | | |
| PI32 | `rcm worker --check` 가 서버 신원을 FAIL 로 보인다 | PI32-c | 종료 1 · `FAIL  server identity <J2 문장>` · server · token · presets 행은 `— skipped: server not verified` | PASS | | |
| PI32 | `rcm doctor --role worker` 가 서버 신원을 FAIL 로 보인다 | PI32-d | 종료 1 · `pairing.server_identity = failing` · `reason = hello_bad_mac` · `problems` 에 J2 문장(역할 worker) | PASS | | |
| PI32 | 위장 서버를 내리면 워커가 사람 손 없이 다시 붙는다 | PI32-e | 같은 워커 프로세스의 `server at <URL> verified again` · 다시 idle · 잡 #2 succeeded(`m5tc-w1`) · `rcm wait` 종료 0 | PASS | | |
| PI32 | 웹의 토큰 입력 · 큐 갱신이 변경 전과 같고 CDP 오류 수집기가 비어 있다 | PI32-web | `tests/test_web_browser.py` 의 CDP Chrome. 390px(페이지 안에서 잰 폭) 영어 화면을 SSE 로 연다. 토큰 대화상자에 client 토큰을 넣으면 `ok · m5tc-client` 가 뜨고 대화상자가 닫히며 localStorage 에 남는다. 화면이 준비된 뒤 낸 잡 #2 의 행이 다시 읽지 않고 나타난다(서버가 센 SSE 연결 1). 오류 수집기는 0 이다. 1280px 한국어 폴링 화면도 토큰을 기억하고 최근 행이 있으며 오류 0 이다 | PASS | | |
| 하네스 | 띄운 프로세스가 모두 사라진다 | CLEANUP | procs.tsv 의 모든 pid 가 끝남 | PASS | | |

## 리드 시험 실행 (2026-11-29)

P2 리드가 하네스를 네 번 끝까지 돌렸고 네 번 모두 PASS 16 · FAIL 0 · UNKNOWN 0, 종료 0 이었다. 첫
실행 뒤에 기준을 늦춘 판정은 없다. PI32-web 에 검사 둘(서버가 센 SSE 연결 수, 화면이 준비됐을 때 그
잡의 행이 없었는지)을 더했고, 찾은 파일 목록을 남기게 했고, 잡 목록을 비밀 찾기 전에 쓰게 했고, 웹
도우미를 거둘 때 Chrome 도 거두게 했다. 아래 값은 마지막 실행의 것이다.

- 하네스는 커밋 `85aed91d27cfe17c32163c951f18f770cfa615fc` 의 `scripts/acceptance/m5tc_live.sh` 와
  같다. 그 커밋 전의 작업 트리에서 돌렸고, 실행 뒤 하네스를 고치지 않았다.
- 시작 09:53(KST), 1분 5초. 이 Mac 의 부하는 13 안팎이었다(다른 프로젝트의 잡과 겹침).
- 시험 폴더 `<HOME>/.local/share/rcm-devtest-m5tc/live-76de6cb7`, 서버 8871 · 중계 8872 · 위장 서버
  `127.0.0.1:8874`.
- 주소를 옮긴 뒤 워커는 J4 를 낸 다음 J2 를 냈고, 위장 서버를 내린 뒤 19초 안에 `verified again` 을 냈다.
  이 사이에 워커 프로세스는 바뀌지 않았다.
- 실행 도중 SIGTERM 을 받은 경우도 따로 봤다. 위장 서버가 주소를 쥔 때 하네스 pid 에만 보냈고, 종료
  130 · 남은 프로세스 0 이었으며 `out/` 과 표지 파일만 남았다(`live-913a2491`).
- 시작 전 검사는 `M5TC_PORT=8787`, `/tmp` 아래의 시험 폴더, `~/.local/share/rcm`, 이미 있는 시험 폴더,
  모르는 옵션을 모두 종료 2 로 거절했고 아무것도 만들지 않았다.

## 명세와 다르게 한 것

- PI32 의 「별칭 루프백 주소」: 위 「하네스가 만드는 장면」대로 중계로 대신했다. 워커가 보는 주소와
  위장 서버가 받는 요청은 명세가 그린 것과 같다.
- PI32 의 「변경 전과 같고」: 하네스는 M5t-c 이전 빌드를 함께 띄우지 않는다. 대신 레포의 웹 시험
  (`tests/test_web_browser.py`)이 잠근 것과 같은 요소(`#tok-btn` · `#tok-input` · `[data-tok-status]` ·
  `#queue` · `#recent` 의 `[data-job]`)와 흐름을 이 빌드에서 확인했다. 이전 빌드와 나란히 비교하는 것은
  검증자 몫으로 남긴다.

## 검증자 결과

(P4 의 두 live-verifier 결과로 메인 세션이 채운다: 검증한 head 의 40자 sha, 검증자마다 포트 · 시험
폴더 · 시작 시각 · 걸린 시간 · 종료 코드, 판정 ID 마다 직접 연 결과 파일과 관찰, 환경 전후 비교.)

## 발견

(검증자 결과에서 `F1…` 로 적는다. 심각도는 `isolated-verifier` 의 정의를 따른다. P2 리드의 시험 실행에서는
제품 결함을 찾지 못했다.)

## 보지 않은 것

- 다른 머신에서의 짝짓기. 이 실기는 한 Mac 의 루프백에서만 돈다. 평문 경고와 이름 URL 경고는 루프백
  URL 에서 나오지 않아야 하고, 실제로 나오지 않았다는 것만 봤다.
- `rcm pair --client` 와 `rcm setup --role client --pair`. PI31 · PI32 는 워커 짝짓기만 실기 대상으로
  둔다. 클라이언트 짝짓기는 `tests/test_setup_pair.py` 와 `tests/test_cli_pair.py` 가 본다.
- 이름 URL 의 주소 집합이 바뀌는 J14. 그 경우는 `tests/test_pairing_client.py` 가 주입한 이름 풀기로 본다.

## 증거 파일

마지막 실행의 `out/` 에 31개 파일이 있다. 파일마다 sha256 은 `out/sha256.txt` 에 있고 그 파일의 sha256 은
`5757adf21db7f3eee321a71dfe9bf6a42065148590f2de3136ec93c82bbfdbe2` 다. 판정을 읽을 때 여는 파일은 다음과
같다. 호스트 이름은 `pair.screen.txt` · `server.log` · `token-list.txt` 에 그대로 있으므로 그 파일을
레포에 옮길 때는 가린다.

| 파일 | 담은 것 | sha256 |
|---|---|---|
| `summary.txt` | 판정 줄 16개 | `215f9518074044ed7623af081fc6c18ca56780b71d82265781fda0dd3164096f` |
| `pair.screen.txt` | `rcm pair` 화면(코드는 `<code>` 로 바꿈) | `00018934001be75fb56b25e2a8058c357e77459176f88017b4eed64a4817eedb` |
| `worker.log` | 워커 로그(J4 · J2 · verified again · J6 · stopped) | `33c904c7bac7498a7500a698c789f6cb16d06b1c691fee9b5904f27f7a0e1da2` |
| `impostor-requests.txt` | 위장 서버가 받은 요청의 수와 경로 | `d4f057beae86a7e32b1c2b438b18103a898a7bb29f3e1c0fd1616ee4df17f907` |
| `relay-requests.txt` | 중계를 지난 연결 수 · 교환 · hello · 캡처 덩이 수 | `a96f35a3946a37ae90dae347f7bb8e6b8302dc2272608dbccdaa74f3d64cf8eb` |
| `worker-check.txt` | 위장 서버가 주소를 쥔 때의 `rcm worker --check` | `e878762944e1433fa47b7243af311295a4721f86f171caa5f37a8a42a67fd655` |
| `doctor.json` | 같은 때의 `rcm doctor --role worker --json` | `e9e9fa0f93263e2e9c80a7c7a094dd3c214a8126488f6c853f9c596bb8a75091` |
| `web.log` | CDP 화면의 사실(`키=값`) | `e6522ab110d7f3239a51991147449c0c7ed04902e2de3e00cf42c7d62c6c6395` |
| `secret-scan.txt` | 찾은 파일 62개와 맞은 수(0) | `d3dd69e1333b9f5598dee349e83c5e34740bd1e43899f46df72ccc0e78a902d9` |
| `jobs.json` | 잡 두 개의 마지막 행 | `be9a19e17f5c95e00b56a4ab7a288fa5ac4ee12190610e9305d5aa3159d0252f` |
| `timeline.txt` | 단계마다 시각 | `3c615985f0cb168585f2b9e649c2f41396c337e79baf344b4a0872db33284b71` |
