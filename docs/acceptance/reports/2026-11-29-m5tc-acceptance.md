# M5t-c 실기 확인 (짝짓기 끝까지 · 위장 서버와 웹)

- 날짜: 2026-11-29
- 대상: 브랜치 `test/m5tc-live-pairing-acceptance`. 두 검증자가 검증한 head 는
  `c6dc92735f9971fccb0b3e58206d9886dcc4c499` 다. 이 브랜치의 `src/` 와 `web/` 는 `dev` 의
  `2d1bcaa60d3bbac6d982572b41e9a330024e172f` 와 같다. M5t-c 의 PR1(#293), PR2(#295), PR3(#296),
  PR4(#299), PR5(#301)가 모두 머지된 판이다. 이 PR 은 하네스와 이 보고서만 더하고 `src/` 를 바꾸지 않는다.
- 명세: `docs/m5tc-workplan.md` 의 §5 PR6 행과 §7 의 PI31 · PI32 행이다. 완료 줄은 PI25 를, 워커 문장은
  §4.3 판정 표의 J2 · J4 · J6 을 따른다. 문장과 종료 코드가 명세와 다른 곳은 §13 의 PR1~PR5 표대로
  구현을 기준으로 본다.
- 다시 돌리는 법: 워크트리에서 `bash scripts/acceptance/m5tc_live.sh` 를 돌린다. 1분 남짓 걸린다.
  검출기만 볼 때는 `--self-test`(rcm 없이 6초쯤), 판정 ID 표는 `--list` 다. 포트는 8870~8899 에서 빈 것을
  고르고, 서버 포트는 `M5TC_PORT` 로 정할 수 있다. 시험 폴더는 `M5TC_BASE` 로 정할 수 있다(그 자리의 새
  폴더만 받는다). 도우미의 파이썬은 `M5TC_PY` 다. 시험 폴더를 통째로 남기려면 `M5TC_KEEP=all` 을 준다.
- 시작 전 검사는 `.venv/bin/rcm` 이 실제로 돌리는 파이썬과 도우미의 파이썬이 둘 다 이 체크아웃의
  `src/` 를 들여오는지 본다. 아니면 종료 2 로 멈춘다.
- 종료 코드: FAIL 이 하나라도 있으면 1, 시작 전 검사에서 멈추면 2 다. 시험 폴더를 이미 만들었으면
  `out/` 까지 지운다. UNKNOWN 이 하나라도 있으면 3 이다. 서버를 띄운 뒤 더 갈 수 없을 때와 하네스가
  뜻하지 않게 멈춘 때도 FAIL 이 없으면 3 이다. 모두 PASS 여야 0 이다. 앞 단계가 막혀 돌지 못한 판정도
  UNKNOWN 줄을 받는다. Ctrl-C 나 TERM 으로 멈추면 130 이고, 정리하는 동안 받은 두 번째 신호는 무시한다.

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
- 비밀: 하네스는 `umask 077` 로 돌아 만드는 파일이 모두 0600, 폴더가 0700 이다. 코드는 `rcm pair` 의
  화면 파일에만 있고 셸 변수로 `rcm setup` 의 stdin 에 간다. 토큰은 파일과 환경 변수로만 간다. 요청
  캡처도 실행 폴더 안에 있다.
- 정리: 끝나면 실패해도 띄운 프로세스를 모두 거두고, 이 실행이 만든 작업 폴더를 지운다. 증거 `out/`
  만 남긴다. `out/` 에 비밀이 0건인지는 두 번 본다. PI31-g 는 프로세스를 모두 거둔 뒤 `out/` 전부를
  `summary.txt` 까지 읽는다. 해시 목록까지 쓴 뒤에는 마지막 검사가 `out/` 을 한 번 더 읽고, 결과를
  종료 코드와 stderr 로만 알린다. 그 사이에 `out/` 에 쓰는 것은 판정 낱말, 수, 고정 문장, 해시뿐이다.

운영 서버 · 운영 설정 · 운영 data_dir 는 읽지도 열지도 않았다.

## 하네스가 만드는 장면

PI32 의 위장 서버를 명세는 별칭 루프백 주소(예: 127.0.0.2)에 띄우라고 한다. macOS 는 `lo0` 에 별칭이
없으면 그 주소에 bind 하지 못하고, 별칭을 만들려면 sudo 가 필요하다. 하네스는 sudo 를 쓰지 않는다. 그래서
워커가 부르는 주소를 중계 하나로 두고, 중계가 그 주소 뒤의 서버를 바꾼다. 위장 서버는 127.0.0.2 에 bind 가
되면 거기에, 안 되면 127.0.0.1 의 다른 포트에 뜬다. 중계는 뒤 서버를 「호스트:포트」 로 받아 그 호스트로
건다. 이 Mac 에서는 127.0.0.2 에 bind 가 되지 않아 위장 서버가 127.0.0.1 에 떴다. 「같은 주소를 다른 머신이
잡았다」는 상황은 두 방식에서 같다.

c6dc927 까지의 중계는 포트만 받고 늘 127.0.0.1 로 걸었다. 그래서 127.0.0.2 에 bind 되는 머신에서는 PI32 와
`--self-test` 가 실패했을 것이다(P3 1라운드 지적). 고친 판의 `--self-test` 는 SELF-relayhost 로 이 갈래를
본다. 위장 서버가 없는 쪽 호스트로 보낸 hello 는 닿지 않아야 하고, 위장 서버의 호스트로 보낸 hello 는 J2
여야 한다. 127.0.0.2 에 bind 되는 머신에서 전체 실행을 돌린 적은 아직 없다.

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
대조군을 파일에 쓰고 같은 읽기 길로 읽어 찾게 한다. 하나라도 못 찾으면 PI31-g 를 UNKNOWN 으로 둔다
(PLAN.md 「fail-open 금지」). 아무것도 못 본 찾기도 깨끗함이 아니다. 없는 뿌리, 못 읽은 파일, 읽지 못한
필수 파일(이 실행의 로그, 중계와 위장 서버의 캡처, 서버 DB, `summary.txt`)이 하나라도 있거나 읽은 파일이
0 이면 PI31-g 는 UNKNOWN 이다. 일부러 빼는 것은 워커 설정, `rcm pair` 화면, 토큰 파일, 웹 시험의 Chrome
프로필 넷이다. 넷 모두 설계상 비밀을 담는다.

`--self-test` 는 rcm 없이 검출기만 본다. 심은 가짜 비밀(소문자 · 대시 없는 코드, Authorization 머리의
토큰, pair_secret 의 키 부분)을 찾는지, 아무것도 못 본 찾기를 UNKNOWN 으로 두는지, `summary.txt` 에 심은
비밀을 찾는지, 마지막 검사가 심은 비밀에 1 을 내는지 본다. 도우미가 죽은 단계와 빈 판정 문장이 UNKNOWN
인지, 셸 리다이렉트로 만든 파일이 0600 인지도 본다. 위장 서버 기록이 Authorization 머리를 실은 요청을
세는지, 중계가 거부한 뒤 같은 포트로 다시 여는지, 받은 호스트로 거는지도 본다.

## 시나리오 표

「확인할 결과」 칸은 `docs/m5tc-workplan.md` §7 의 PI31 · PI32 행을 결과 단위로 나눈 것이다. 「리드
시험 실행」 칸은 P2 리드가 2026-11-29 09:53(KST)에 돌린 실행(`live-76de6cb7`, 아래)의 판정이다. 검증자
칸에는 P4 의 두 live-verifier 가 각자의 시험 서버에서 하네스를 돌리고 결과 파일을 열어 본 판정과
근거 파일을 적었다. 검증자 2 가 직접 보지 않고 하네스 줄에 기댄 값은 그 칸에 「하네스 줄」 이라고 적었다.

| 행 | 확인할 결과 | 판정 ID | 하네스가 보는 것 | 리드 시험 실행 | 검증자 1 | 검증자 2 |
|---|---|---|---|---|---|---|
| PI31 | 창을 열 때의 화면이 PI25 (a) 대로다 | PI31-a | `rcm pair --worker` 화면의 코드 한 줄 · `kind: worker · pool: default · name: m5tc-w1 · presets that can go there: 1` · `public_url` 과 같은 URL · `expires: … local time (in 5 min)` · stderr 의 기다림 줄 · 루프백이라 경고 0 | PASS | PASS · `pair.screen.txt` 1-4행(코드 줄은 가림) · `pair.err` 는 기다림 줄뿐 | PASS · `pair.screen.txt` |
| PI31 | 워커의 완료 줄이 PI25 (b) 대로이고 코드 입력 뒤 두 번째 승인이 없다 | PI31-b | `rcm setup --role worker --pair` 종료 0(코드는 stdin 한 줄, 묻는 것 없음) · `paired with <URL> as 'm5tc-w1' · pool default · 1 presets can come here · results go back to the coordinator and the requester's rcm wait gets them` · `worker.toml` 0600 · server · name · pool · pair_secret 꼴 | PASS | PASS · `setup.err` 1행의 완료 줄 · `worker.toml` 에 server · name · pool · token · `pair_secret`(97자 `<hex32>:<hex64>`) · 두 번째 승인 질문 없음 | PASS · `setup.err` |
| PI31 | 코디네이터의 완료 줄이 PI25 (b) 대로다 | PI31-c | `rcm pair` 종료 0 · `paired: worker 'm5tc-w1' · pool default · host <host> · from 127.0.0.1 · at … local time` · `next: rcm machines … rcm token revoke m5tc-w1` | PASS | PASS · `pair.screen.txt` 5-6행의 `paired:` 줄과 `next:` 줄 | PASS · `pair.screen.txt` |
| PI31 | 엉뚱한 머신을 `rcm token list` 의 paired from 으로 알아본다(PI25 (c)) | PI31-d | `rcm token list` 의 `m5tc-w1` 행에 `<host> @ 127.0.0.1` | PASS | PASS · `token-list.txt` 4행의 paired-from 칸 | PASS · `token-list.txt` |
| PI31 | 워커가 붙어 잡을 끝내고 요청자의 `rcm wait` 가 0 으로 끝난다 | PI31-e | `/api/status` 에 idle · 기본 풀 잡 #1 succeeded · 잡의 `worker` 가 `m5tc-w1` · `rcm wait --job 1` 종료 0 | PASS | PASS · `jobs.json` 의 잡 1 succeeded · worker `m5tc-w1` · `wait-job1.out` 종료 0 · `worker.log` 2-3행 | PASS · `wait-job1.out` |
| PI31 | 폐기 뒤 워커 호출이 401 이고 워커는 종료 0 이다 | PI31-f | `rcm token revoke` 종료 0 · 그 토큰으로 `GET /worker/spec` 401 · 워커 로그에 J6 문장 · 워커 종료 0 · 상태 파일 `token_rejected` | PASS | PASS · `token 'm5tc-w1' revoked` · `worker.log` 의 J6 문장 · 상태 파일 `exited_code=0` · `token_rejected` · `reject_verified=True` · `GET /worker/spec` 401 | PASS · `revoke.out` · `worker.log` 의 J6 문장 · 401 은 하네스 줄 |
| PI31 | 모든 로그와 교환 요청 캡처에 코드 · 토큰 · `pair_secret` 이 0건이다 | PI31-g | 교환 요청 캡처 있음(`POST /pair/exchange` 1번) · `out/` · 실행 폴더 · 서버와 워커의 data_dir(DB · 잡 로그 · 세션 · 상태 파일) · 서비스 파일 62개에서 코드(다섯 꼴) · 워커 토큰 · `pair_secret` 과 그 키 · 시험 admin · client 토큰 0건 · 대조군은 모두 찾음. 고친 판은 `summary.txt` 까지 65개를 읽고, 못 읽은 파일이나 빠진 필수 파일이 있으면 UNKNOWN 이다 | PASS | PASS · 교환 캡처 1건 · 파일 62개에서 0건 · 심어 둔 대조값은 찾음 | PASS · `secret-scan` 62개 0건 · `relay-requests` 의 교환 1 · hello 8 |
| PI32 | 위장 서버 요청 기록에 hello 만 있다 | PI32-a | 위장 서버 기록 4건이 모두 `POST /pair/hello`, Authorization 머리 0. 워커 hello 2번과 `--check` · doctor 의 hello 각 1번이다 | PASS | PASS · `requests=4 hello=4 other=0 auth=0`(색인 파일에서 4건 모두 `POST /pair/hello`) | PASS · `impostor-requests` 4/4/0/0 |
| PI32 | 워커는 종료하지 않고 J2 문장을 내며 hello 를 되풀이한다 | PI32-a · PI32-b | 같은 pid · 시작 시각 · 워커 로그에 J2 문장(`client.hello_sentence` 가 만든 글 그대로) · 검사 전 워커 hello 2번 · 상태 파일 `failing` · `hello_bad_mac` | PASS | PASS · `worker.log` 6행의 J2 문장(명세 757행과 같음) · 상태 파일 `failing` · `hello_bad_mac` · `exited_code` 없음 · 같은 pid 가 뒤에 `verified again` 과 잡 2 를 돌림 | PASS · `worker.log` 의 J2 문장 · 상태 파일의 같은 pid |
| PI32 | `rcm worker --check` 가 서버 신원을 FAIL 로 보인다 | PI32-c | 종료 1 · `FAIL  server identity <J2 문장>` · server · token · presets 행은 `— skipped: server not verified` | PASS | PASS · `FAIL  server identity …` · server · token · presets 행은 `skipped: server not verified` · 종료 1 | PASS · `worker-check.txt` 의 FAIL |
| PI32 | `rcm doctor --role worker` 가 서버 신원을 FAIL 로 보인다 | PI32-d | 종료 1 · `pairing.server_identity = failing` · `reason = hello_bad_mac` · `problems` 에 J2 문장(역할 worker) | PASS | PASS · `paired` true · `failing` · `hello_bad_mac` · `problems` 에 J2 글(문구 차이는 「검증자 결과」) · 종료 1 | PASS · `doctor.json` · 종료 코드는 하네스 줄 |
| PI32 | 위장 서버를 내리면 워커가 사람 손 없이 다시 붙는다 | PI32-e | 같은 워커 프로세스의 `server at <URL> verified again` · 다시 idle · 잡 #2 succeeded(`m5tc-w1`) · `rcm wait` 종료 0 | PASS | PASS · J4 줄 `cannot verify … (no answer)` → `verified again` → `reachable again` → 잡 2 succeeded(`m5tc-w1`) · `rcm wait` 0 | PASS · `worker.log` 의 J4 문장 · `wait-job2.out` |
| PI32 | 웹의 토큰 입력 · 큐 갱신이 변경 전과 같고 CDP 오류 수집기가 비어 있다 | PI32-web | `tests/test_web_browser.py` 의 CDP Chrome. 390px(페이지 안에서 잰 폭) 영어 화면을 SSE 로 연다. 토큰 대화상자에 client 토큰을 넣으면 `ok · m5tc-client` 가 뜨고 대화상자가 닫히며 localStorage 에 남는다. 화면이 준비된 뒤 낸 잡 #2 의 행이 다시 읽지 않고 나타난다(서버가 센 SSE 연결 1). 오류 수집기는 0 이다. 1280px 한국어 폴링 화면도 토큰을 기억하고 최근 행이 있으며 오류 0 이다 | PASS | PASS · 390px 영어: `ok · m5tc-client` · 대화상자 닫힘 · 저장됨 · SSE 연결 2 · 잡 행이 0.11초 만에 새로 고침 없이 나타남 · 오류 0 · 1280px 한국어: 잡 행 있음 · 오류 0 | PASS · `web.log` 의 390px · 1280px 오류 0 |
| 하네스 | 띄운 프로세스가 모두 사라진다 | CLEANUP | procs.tsv 의 모든 pid 가 끝남 | PASS | PASS · 끝난 뒤 `ps` · `lsof` 로 남은 프로세스 · 리스너 0 | PASS · 끝난 뒤 `ps` · `lsof` 로 남은 프로세스 · 리스너 0 |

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

**P3 지적을 고친 뒤 다시 돌린 실행.** P3 1라운드에서 두 검증자가 하네스 결함 열한 개를 적었다. rcm-ci
#4459 는 `tests/test_shell_pipefail.py` 에서 열두 번째를 찾았다(pipefail 아래 파이프 끝의 `head` 와
`grep -q`). 리드가 열둘을 고친 판 `04d80602cfc2cf6a9327251a20b9c72c17dfe4fc` 로 2026-11-29 10:36(KST)에
다시 돌렸다.

- `--self-test` 는 SELF 판정 13개와 CLEANUP 이 모두 PASS 였고 종료 0, 6초쯤 걸렸다. 새로 더한 사례는
  고치기 전에 빨간 것을 먼저 봤다.
- 전체 실행은 판정 16행이 모두 PASS 였고 종료 0, 1분 5초 걸렸다. 시험 폴더는 `live-f0419416`, 서버 8872 ·
  중계 8875 · 위장 서버 `127.0.0.1:8876` 이다.
- PI31-g 는 `summary.txt` 와 `timeline.txt` 를 포함해 파일 65개를 읽었다. 맞은 것, 못 읽은 것, 빠진 필수
  파일이 모두 0 이었다. 해시 목록을 쓴 뒤의 마지막 검사도 깨끗했다.
- `out/` 의 파일 31개는 모두 0600 이다. 그 `out/sha256.txt` 의 sha256 은
  `5e6bbd793ada45657680162f3af5805598095fc47d7a7f9b1de1e77e4c2f6609` 다.
- 실행 도중 하네스 pid 에 TERM 을 0.15초 간격으로 두 번 보낸 실행(`live-947b256d`)은 종료 130 이었다. 남은
  프로세스와 리스너는 0 이었고 `out/` 과 표지 파일만 남았다. 가짜 `git` 으로 사전 검사를 멈춘 실행은 종료
  2 였고 시험 폴더가 남지 않았다.
- 이 실행 뒤 하네스에서 바뀐 것은 머리말 주석(걸리는 시간, umask 와 검사 범위의 설명)뿐이다.

## 명세와 다르게 한 것

- PI32 의 「별칭 루프백 주소」: 위 「하네스가 만드는 장면」대로 중계로 대신했다. 워커가 보는 주소와
  위장 서버가 받는 요청은 명세가 그린 것과 같다.
- PI32 의 「변경 전과 같고」: 하네스는 M5t-c 이전 빌드를 함께 띄우지 않는다. 대신 레포의 웹 시험
  (`tests/test_web_browser.py`)이 잠근 것과 같은 요소(`#tok-btn` · `#tok-input` · `[data-tok-status]` ·
  `#queue` · `#recent` 의 `[data-job]`)와 흐름을 이 빌드에서 확인했다. 이전 빌드와 나란히 비교하는 것은
  검증자 몫으로 남긴다.

## 검증자 결과

검증한 판은 `c6dc92735f9971fccb0b3e58206d9886dcc4c499` 다. 그 뒤 P3 1라운드 지적으로 하네스를 고쳤고, 고친
판은 리드가 한 번 더 돌렸다(위 「P3 지적을 고친 뒤 다시 돌린 실행」). 고친 판을 검증자가 다시 돌리지는
않았다. 아래는 c6dc927 판의 결과다.

두 검증자는 head `c6dc92735f9971fccb0b3e58206d9886dcc4c499` 를 macOS 에서 돌렸고 버전 문자열은
rcm 0.12.0 이다. 둘 다 `--self-test` 가 종료 0 이었다. 전체 실행도 종료 0 이었고 판정 16행이 모두
PASS 였다. 실행이 끝난 뒤에는 둘 다 `ps` 와 `lsof` 로 남은 프로세스와 리스너가 0 인지 직접 확인했다.
각 실행의 시작 시각과 걸린 시간, 검증자 실행의 `out/sha256.txt` 해시는 재료에 없다. 「명세와 다르게 한
것」 이 검증자 몫으로 남긴 이전 빌드와의 웹 비교를 했는지도 재료에 없다.

| 검증자 | 포트 | 실행 폴더 | `--self-test` | 전체 실행 | summary |
|---|---|---|---|---|---|
| 1 | 8873 · 중계 8871 · 위장 서버 8872 | `live-85166913` | 종료 0 | 첫 실행 종료 2, 다시 돌린 실행 종료 0 | high 0 · medium 0 · low 4 · unknown 1 |
| 2 | 8877 · 위장 서버 8875 · 중계는 재료에 없음 | `live-bf4523e2` | 종료 0 | 종료 0 | high 0 · medium 0 · low 3 · unknown 0 |

**검증자 1.** 첫 전체 실행은 포트 8873 이 TIME_WAIT 상태여서 bind 하지 못했고 종료 2 로 바로 멈췄다.
이때 하네스는 아무것도 만들지 않았다. 같은 워크트리에서 다른 검증자의 실행이 돌던 때였다. 약 30초 뒤에
다시 돌린 실행은 끝까지 갔다. 포트 검사가 안전한 쪽으로 멈춘 경우이고 F4 로 적었다.

검증자 1 은 하네스의 PASS 줄만 믿지 않고 판정마다 증거 파일을 직접 열었다. 연 파일과 행 번호는 시나리오
표에 있다. PI32-web 의 CDP 오류 수집기는 없으면 예외를 내므로 오류 0 은 실제로 센 값이다. 실패할 수 없는
PASS 도 찾아봤지만 찾지 못했다. 하네스는 J4 줄을 요구하고 pid 와 시작 시각이 같은지 비교하며 hello 가
두 번 이상인지 본다. 위장 서버 기록의 other 와 auth 가 0 인지도 본다. 401 과 종료 코드는 `=` 로
비교한다. 웹 도우미나 JSON 이 없으면 판정은 UNKNOWN 이다.

PI32-d 에서 doctor 의 `problems` 줄은 J2 문장과 문구가 조금 다르다. J2 는 「this worker」 로 쓰는데
doctor 는 「this machine was paired with …」 를 낸다(`src/remote_ci_monitor/client.py:377`). 검증자 1 의
summary 는 이것을 발견 수에 넣지 않았다. 두 문구를 맞추는 일은 후속 후보로 남았다.

검증자 1 은 하네스와 따로 실행 폴더 전체를 `grep -F -a` 로 찾았다. 코드, 워커 토큰, `pair_secret` 의
전체와 키 부분, admin 토큰, client 토큰은 저마다 정해 둔 파일(`pair.screen` · `worker.toml` · `run/tok`)에만
있었다. 증거 폴더 `out/` 에서는 모두 0건이었다. client 토큰은 웹 시험용 Chrome 프로필의 localStorage
파일에도 있었다(F1). `pair.key` 를 hex 로 찾은 결과는 0건이다. summary 의 unknown 1 은 명세 §13 의
PR1~PR5 를 하나씩 감사하지 않은 몫이다. 검증자 1 은 이 빌드에서 끝까지 동작하는지만 봤다.

**검증자 2.** 같은 16행을 모두 PASS 로 봤고 증거도 같은 종류의 파일에서 읽었다. 훅이 Python 검사
스크립트를 막아서 자기 비밀 검사는 `grep -F` 와 `grep -E` 로만 했다. 그 검사의 결과는 재료에 없다. 전체
출력도 파일로 남기지 못해 `summary.txt` 와 `timeline.txt` 로 대신했다. `GET /worker/spec` 의 401 과
doctor 의 종료 코드는 직접 보지 않고 하네스 줄에 기댔다. 위장 서버는 127.0.0.2 가 아니라 127.0.0.1 의
다른 포트 8875 에 떴다. 「하네스가 만드는 장면」 에 적은 물러나는 길이다.

## 발견

P2 리드의 시험 실행에 이어 두 검증자도 제품 결함을 찾지 못했다. 발견은 모두 하네스 쪽이고 심각도는
`isolated-verifier` 의 정의로 LOW 다. 검증자 1 이 넷, 검증자 2 가 셋을 적었다. 둘이 같이 적은 Chrome
프로필 건을 F1 하나로 합쳐 모두 여섯이다.

- **F1** (LOW, 검증자 1 · 2) PI31-g 의 비밀 검사가 `run/web/chrome` 을 보지 않아서 「0건」 이 웹 시험용
  Chrome 프로필을 덮지 않는다. 기본 실행은 `run/` 을 지우지만 `M5TC_KEEP=all` 이면 그 프로필에 진짜 시험
  토큰이 남는다. 후속 후보는 프로필을 비밀 검사에 넣거나 Chrome 을 멈출 때 지우는 것이다.
- **F2** (LOW, 검증자 1) PI31-g 의 요약 문장이 일부러 빼는 파일(`worker.toml` · `pair.screen` · `run/tok`)을
  말하지 않는다. 고친 판의 PASS 문장은 빼는 넷(Chrome 프로필 포함)을 밝힌다.
- **F3** (LOW, 검증자 1) `M5TC_KEEP=all` 로 남긴 실행 폴더에는 진짜 시험 비밀이 남는다. 그 폴더를 통째로
  레포에 넣으면 안 된다.
- **F4** (LOW, 검증자 1) 두 실행이 동시에 돌면 하네스는 다음 빈 포트를 골라 충돌을 피한다. 그러나
  TIME_WAIT 상태인 포트에서는 종료 2 로 멈춘다. 검증자 1 의 첫 실행이 이 경우였다.
- **F5** (LOW, 검증자 2) 하네스는 `out/` 의 호스트 이름과 홈 경로를 가리지 않는다. 어느 파일에 있는지는
  「증거 파일」 에 적었다.
- **F6** (LOW, 검증자 2) 위장 서버 주소가 명세와 다르다. 까닭과 대신한 방법은 「하네스가 만드는 장면」 과
  「명세와 다르게 한 것」 에 있다.

## 보지 않은 것

- 다른 머신에서의 짝짓기. 이 실기는 한 Mac 의 루프백에서만 돈다. 평문 경고와 이름 URL 경고는 루프백
  URL 에서 나오지 않아야 하고, 실제로 나오지 않았다는 것만 봤다.
- `rcm pair --client` 와 `rcm setup --role client --pair`. PI31 · PI32 는 워커 짝짓기만 실기 대상으로
  둔다. 클라이언트 짝짓기는 `tests/test_setup_pair.py` 와 `tests/test_cli_pair.py` 가 본다.
- 이름 URL 의 주소 집합이 바뀌는 J14. 그 경우는 `tests/test_pairing_client.py` 가 주입한 이름 풀기로 본다.
- 명세의 127.0.0.2 경우. 리드 실행처럼 검증자 2 의 실행에서도 위장 서버는 127.0.0.1 의 다른 포트에 떴다.
  고친 판의 `--self-test` 는 중계가 받은 호스트로 거는지만 본다. sudo 로 `lo0` 에 별칭을 만든 머신에서
  전체 실행을 돌리는 일이 후속 후보로 남았다.
- 명세 §13 의 PR1~PR5 를 하나씩 감사하는 일. 이 실기는 이 빌드에서 짝짓기가 끝까지 동작하는지만 봤다.
  검증자 1 의 summary 에 있는 unknown 1 이 이것이다.

## 증거 파일

마지막 실행의 `out/` 에 31개 파일이 있다. 파일마다 sha256 은 `out/sha256.txt` 에 있고 그 파일의 sha256 은
`5757adf21db7f3eee321a71dfe9bf6a42065148590f2de3136ec93c82bbfdbe2` 다. 판정을 읽을 때 여는 파일은 다음과
같다.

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

증거 파일은 레포에 넣지 않고 이 보고서에 해시만 적는다. 두 검증자의 실행에서 공통으로
`out/pair.screen.txt` · `out/token-list.txt` · `out/server.log` 에는 시험한 Mac 의 실제 호스트 이름이 있다.
`out/setup.out` · `out/setup.err` · `out/server.log` 에는 개인 홈 경로와 계정 이름이 있다. 사설 IP 는
0건이었다. 이 값은 보고서와 하네스에 넣지 않았고 이 보고서에서는 `<host>` · `<HOME>` 으로 적었다.
`M5TC_KEEP=all` 로 남긴 실행 폴더는 진짜 시험 비밀도 담고 있으므로 통째로 레포에 넣으면 안 된다(F3).
