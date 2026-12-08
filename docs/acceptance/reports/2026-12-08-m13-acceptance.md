# M13 PR8 실기 확인 (짝지은 Rust 서브의 제약 걷어내기)

- 날짜: 2026-12-08
- 대상: 브랜치 `feat/rust-worker-limits-lifted`, 시작 커밋 `1abf6825672c47c9b898715ad47873cba663be49`.
- 명세: `docs/M13-workplan.md` 의 §5 PR8 행, §4.10 · §4.11, §7.1 의 RP159 ~ RP165.
- 상태: 이 컴퓨터에서 할 수 있는 것은 돌렸다. 다른 컴퓨터와 진짜 LAN 이 필요한 행은 **실기 대기**다.
  이 보고서는 주소, 호스트 키, 사용자 이름을 싣지 않는다(§8).

## 다시 돌리는 법

pytest 로 도는 시험은 다음 한 줄이다. Chrome 이 없으면 브라우저 시험은 건너뛴다.

```sh
./.venv/bin/python -m pytest tests/test_docs_m13.py tests/test_frozen_m13.py tests/test_web_browser_m13.py -q
./.venv/bin/python -m pytest tests/test_setup_pair.py -q -k "rp163 or rp164"
node --test tests/web/limits_lifted_m13.test.js
```

시험 서버를 띄우는 대본은 워크트리에서 다음처럼 돌린다. 1분 남짓 걸리고 `--list` 가 판정 표를 찍는다.
포트는 8790 ~ 8899 에서 고르고, 시험 폴더는 `~/.local/share/rcm-devtest-m13-<이름>` 으로 새로 만든다.
있는 폴더는 받지 않고, 어떤 폴더도 지우지 않는다. 운영 포트 8787 과 운영 설정 폴더는 읽지도 쓰지도
않는다. 이 대본은 `launchctl` 과 `systemctl` 을 부르지 않는다.

```sh
bash scripts/acceptance/m13_live.sh --list
bash scripts/acceptance/m13_live.sh
```

종료 코드는 FAIL 이 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0 이다.
아래 세 줄은 이 컴퓨터에서 돌릴 수 없어 UNKNOWN 으로 남기므로 대본의 정상 종료는 3 이다.

## 판정표

| ID | 한 일 | 명령 | 관찰 | 판정 |
|---|---|---|---|---|
| RP159 | 짝짓지 않은 기기의 까닭 · 끊기 창 · SSH 칸의 글을 두 언어로 그린다 | `node --test tests/web/limits_lifted_m13.test.js` | 세 키와 카탈로그 전체에 「Rust」 가 0건. 손으로 만든 토큰만 남는다 | PASS |
| RP160 | 짝지은 서브가 서브 컴퓨터의 로그인 링크 화면에서 끊긴다(폭 390 px, 두 언어) | `pytest tests/test_web_browser_m13.py` | 요청 한 번, 끝낸 안내에 「Rust」 0건, 가로 넘침 0, 페이지 오류 0. 워커 프로세스의 종료 0 은 보지 못했다 | 화면 PASS · 프로세스 **실기 대기** |
| RP161 | 관리자가 기기 탭을 연다. 짝지은 서브 줄을 본다(폭 390 px, 두 언어) | 같은 시험 | 그 줄에만 「메인으로 바꾸기」 단추가 있고 어느 글에도 「Rust」 가 없다 | PASS |
| RP162 | 문서의 Rust 워커 절과 기기 삭제 절 | `pytest tests/test_docs_m13.py` | 「every Rust worker」 0건, `pair_secret` 을 거절한다는 문장 0건, 옛 제약 문장 0건, 앵커가 실제 제목 | PASS |
| RP163 | `implementation = "rust"` 와 `rust_binary` 가 든 `worker.toml` 을 `--force config` 로 다시 짝짓는다 | `pytest tests/test_setup_pair.py -k rp163`, 대본 | 새 파일에 두 값이 그대로, 토큰은 새것, 모드 600 | PASS |
| RP164 | 같은데 옛 파일이 TOML 이 아니다 | `pytest tests/test_setup_pair.py -k rp164`, 대본 | 짝짓기 종료 0, 새 파일에 `implementation` 값이 없다. 절대 경로가 아닌 `rust_binary` 와 모르는 구현 값도 같다 | PASS |
| RP165 | M13 이 모두 들어간 빌드의 계약 | `pytest tests/test_frozen_m13.py`, 대본 | DB 판 27, `/api/status` 의 `schema_version` 1, 워커 프로토콜 2(Python 둘, Rust 의 hello) | PASS |
| H2 | macOS 에서 Python 에서 Rust 로 바꾼 뒤 처음 다른 컴퓨터의 메인에 붙는다 | 실물과 진짜 LAN | 허용 창의 수를 세지 못했다 | **실기 대기** |
| RP158 | 시험용 컴퓨터 두 대에서 짝지은 Rust 서브를 메인으로 바꾼다 | 실물 둘 | 하지 못했다 | **실기 대기** |

## 실기 대기

돌려야 할 것과 보아야 할 것을 적는다. 실물 컴퓨터를 오너가 정해 주면 돌린다.

1. RP160 의 프로세스 쪽. 짝지은 Rust 서브가 있는 컴퓨터의 로그인 링크로 화면을 열어 「이 컴퓨터 끊기」 를
   누른다. 그 기기가 연결된 기기 목록에서 사라지고, 그 컴퓨터의 워커 프로세스가 종료 0 으로 끝나는지
   `ps` 와 서비스 로그로 본다. 설정과 서비스 파일이 스스로 지워졌는지도 본다.
2. H2. macOS 에서 워커를 Python 에서 Rust 로 바꾼 뒤 처음 다른 컴퓨터의 메인에 붙는다. Local Network
   허용 창이 몇 번 뜨는지 센다(한 번이면 앞단과 `rcmw` 가 같은 허용으로 판정된 것이고, 두 번이면
   프로그램마다 따로다). 센 수를 `docs/M13-workplan.md` 의 H2 칸에 옮긴다.
3. RP158. 시험용 컴퓨터 둘에서 짝지은 Rust 서브를 메인으로 바꾼다. 새 메인의 화면이 뜨고, 잡 하나가
   `succeeded` 가 되고, 옛 메인이 서브로 보여야 한다.

## 이 PR 의 판단

- 영어 까닭 글(`handover.reason.unpaired`)은 명세 §4.10 의 글에서 앞머리 「this device cannot become
  the main —」 를 뺐다. 화면이 그 앞머리를 `handover.cannot` 으로 이미 붙이므로 그대로 두면 문장이 두 번
  나온다. 한국어 글은 명세 그대로다.
- RP160 의 화면 시험은 M10 PR3 의 가짜 층(`/api/devices*`)을 쓴다. 서버가 구현(Python · Rust)을 가르지
  않으므로(F26) 가짜 층에 Rust 표식이 없다. 이 시험이 잠그는 것은 화면 글과 요청의 모양이다.
- 다시 짝지을 때 옛 `implementation` 과 `rust_binary` 는 둘 다 검사를 통과해야 옮긴다. 하나라도 지면
  둘 다 템플릿 값이다(Rust 로 고른 채 바이너리 없이 서버가 주는 `rcmw` 를 받게 되는 것을 막는다).
