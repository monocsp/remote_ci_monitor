# M10 작업 명세: 서브 쪽 끊기 · SSH 자동 연결

> 이 문서는 M10 의 작업 명세 1판이다. 격리 반박은 아직 거치지 않았다. 첫 결정 번호는 600 이다. §11 에서 ⛔ 로 적은 결정은 오너가 답해야 이 명세를 머지할 수 있다. 「추천」이라고 적은 결정은 이 계획이 권하는 값이고 명세가 머지되면 승인된다.
>
> 출처는 오너가 2026-12-03 에 말한 rcm 1.0.0 의 요구 1~14 다(`P1-1-owner.md`). 이 명세가 덮는 것은 요구 7 과 요구 9 다. 요구 8 의 메인 쪽은 M5z 가 정했다(`docs/m5z-workplan.md`). 아래 셋은 오너의 말을 글자 그대로 옮긴 것이다. 요구 8 은 맥락으로 함께 적는다.
>
> - 요구 7: 「ssh 연결도 메인워커에 연결하는순간 연결이 되어서 중요한 정보들은 주고받을 수 있도록 한다」
> - 요구 8(맥락): 「워커들끼리 끊는거는 메인워커에서도 서브워커에서도 가능하며 메인워커에서 삭제하면 서브워커에 맡겨진 게이트들 작업들은 삭제하는지 물어보고 삭제하도록 한다 게이트들은 다시 되돌려지지않는다」
> - 요구 9: 「서브워커에서도 삭제하면 게이트있는거 취소하는지 물어보고, 게이트들은 다시 되돌려지지않는다」
>
> SSH 에 관해서는 오너가 앞서 한 말이 있다. 요청 파일이 옮긴 말은 「설치하고 코드로 연결하면 SSH 접속까지 자동」이다. 요청 파일은 이어서 손 단계 없음, 이름으로 접속, 기기 삭제 때 권한도 삭제를 적었다. 이 셋은 요약이다. 오너의 말이 글자 그대로 남아 있지 않다. 본문과 표에서 「앞선 말(요약)」이라고 적은 것이 이 셋이다.
>
> 메인 세션은 1.0.0 을 묶음으로 나누면서 M10 에 요구 7 · 9, 시나리오 접두어 `LV`, 결정 번호 600~629 를 줬다(`P1-1-owner.md` 의 묶음 표). 이 명세는 그 가운데 600 부터 625 까지 쓴다. `tools/scenario_trace.py --prefix-usage LV` 는 「no test uses it」이라고 답했다. `git grep -F "| 600 |"` 과 같은 방법으로 확인한 번호(600 · 610 · 620 · 625 · 629)는 `docs/` 와 `PLAN.md` 에 0건이었다.
>
> 기준 커밋은 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 이다. 2026-12-03 의 origin/dev 다. 이 문서에 적은 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 파일 이름만 적는다.
>
> M5z(결정 500~517)의 구현 PR1 은 다른 세션(9b)이 짓는 중이고 dev 에 아직 없다. `git grep begin_device_removal -- src tests` 는 0건이고 그 이름은 `docs/m5z-workplan.md:272` 에만 있다. 이 명세는 M5z 명세의 계약을 그대로 쓰고 바꾸지 않는다.
>
> 이 문서가 쓰는 말 몇 가지를 먼저 정한다. 「메인」은 서버(coordinator)를 돌리는 기계이고 오너의 말에서는 메인워커다. 「서브」는 그 메인에 연결된 워커 기계이고 오너의 말에서는 서브워커다. 「in file」은 메인 세션이 이 명세를 쓰라고 준 요청 파일이다. 「questions E1~E3」은 이 명세의 리드가 메인 세션과 다른 세션에 남긴 질문의 번호다. §5 의 E1~E4(PR0 이 `PLAN.md` 에서 고치는 줄)와 다른 번호다. §1.1 의 W6 에 적힌 「E1」은 questions E1 이다. 위 요약의 원문을 묻는 질문이다.

## 0. 한 줄

이 계획은 서브에서 메인과의 연결을 끊는 명령 `rcm leave` 를 만든다. 짝지을 때 메인에서 서브로 들어가는 SSH 접속도 준비한다.

**서브 쪽 끊기.** 서브에서 `rcm leave` 를 한 번 치면 메인과의 연결이 끊긴다. 명령은 그 서브가 돌리는 작업과 그 서브를 지정해 기다리는 작업을 보여 주고 「취소하고 끊기」를 묻는다. 확인하면 M5z 의 삭제 절차를 그대로 탄다. 서버가 취소를 먼저 보낸다. 그동안 기기는 「삭제 중」이고 작업이 닫힌 뒤에 토큰이 폐기된다. 취소한 작업은 돌아오지 않는다.

**메인이 꺼져 있을 때.** 기본은 거절이고 종료 코드는 3 이다. `--local-only` 를 줄 때만 그 서브에서만 끊는다. 이 기본안은 오너가 답해야 한다(⛔ Q2).

**SSH 준비.** 짝지을 때 서브가 한 번 동의하면 rcm 은 메인 계정에서 `ssh build-01` 처럼 기기 이름으로 그 서브에 들어갈 수 있게 준비한다. 방향은 메인에서 서브다. 사람과 에이전트가 셸로 쓴다. 이것도 오너가 답해야 하는 기본안이다(⛔ Q1). 키는 기기마다 따로 만들어 메인의 `<data_dir>/ssh/` 에 둔다. 그 기기의 토큰이 폐기되는 순간 메인 쪽 키와 설정이 지워진다. 토큰이 폐기되는 때는 M5z 삭제가 끝날 때, `rcm token revoke`, 교체 연결이다. rcm 자신은 SSH 로 아무것도 보내지 않는다. 코드와 로그와 산출물은 지금처럼 HTTP 로 간다.

**사용자의 파일.** 사용자의 `~/.ssh/config` 에는 rcm 표식이 붙은 `Include` 한 묶음만 더하고 뺀다. 서브의 `authorized_keys` 에는 rcm 표식이 붙은 한 줄만 더하고 뺀다. 다른 바이트는 바꾸지 않는다. sshd 를 켜는 일은 관리자 권한이 드는 일이고 rcm 이 하지 않는다.

DB 버전(27), `/api/status` 의 `schema_version`(1), 워커 프로토콜(2)은 그대로다. 새로 생기는 것은 라우트 셋, CLI 명령 하나, setup 플래그 넷, 서버 설정 키 하나다.

## 1. 출처와 오너 결정

### 1.1 원하는 것

오너의 말에서 이 계획이 맡는 것을 일곱으로 나눴다. 「결정」 칸의 번호는 §11 의 결정 번호다. ⛔ 가 붙은 질문은 오너가 답해야 하고 질문의 내용은 §1.4 에 있다.

| # | 오너의 말 | 이 계획이 정하는 것 | 결정 |
|---|---|---|---|
| W1 | 요구 9 「서브워커에서도 삭제하면 게이트있는거 취소하는지 물어보고」 | 서브에서 `rcm leave`: 도는 작업 · 지정 대기 작업을 보이고 묻는다. 확인하면 M5z 삭제 흐름으로 취소 → 삭제 | 601~606 · 610 |
| W2 | 요구 9 「게이트들은 다시 되돌려지지않는다」 | 시작한 끊기는 되돌릴 수 없다. 되돌리는 명령 · 라우트 없음(M5z 503 그대로) | 603 |
| W3 | in file 설계 단서 「메인이 꺼져 있을 때의 끊기」 · 「끊은 뒤 서브에 남는 것」 | 메인 꺼짐: 기본 거절, `--local-only` 만 로컬 끊기(⛔ Q2). 남는 것: §4.4(⛔ Q3) | 607 · 608 · 609 |
| W4 | 요구 7 「ssh 연결도 메인워커에 연결하는순간 연결이 되어서」 | 짝짓는 setup 끝에서 한 번 묻고(⛔ Q5), 메인 쪽에 기기 이름으로 들어가는 설정을 만든다 | 617 · 618 · 619 |
| W5 | 요구 7 「중요한 정보들은 주고받을 수 있도록」 | 무엇인지가 갈린다 → ⛔ Q1. 기본안: 사람 · 에이전트가 메인에서 서브로 셸을 연다. rcm 자신은 SSH 로 보내지 않는다 | 614 · 615 · 616 |
| W6 | 앞선 말 「기기 삭제 때 권한도 삭제」(요약, E1) | 메인이 기기마다 키를 따로 쥐고, 그 기기의 토큰이 폐기되면 그 키를 지운다 → 서브가 꺼져 있어도 메인 쪽 접근은 그때 끝난다 | 617 · 621 |
| W7 | 앞선 말 「손 단계 없음」(요약) · 「이름으로 접속」(요약) | 서브 쪽 사람 단계는 동의 한 번(TTY). sshd 가 꺼진 기계는 건너뛰고 한 줄로 알린다(⛔ Q6). 이름: `Host <기기 이름>` | 617 · 619 · 620 |

### 1.2 이미 정해진 것

아래 둘은 앞선 명세가 정했으므로 다시 묻지 않는다.

- M5z 가 정한 삭제 절차 전부다. 서버는 취소를 먼저 보내고 작업이 닫힌 뒤에 토큰을 폐기한다(결정 503 · 506 · 507, M5z 의 오너 말 3 · 4). 닿지 않는 작업은 끊김 유예를 기다린다(512, M5z 의 Q2 확정). client 를 지워도 그 client 의 작업은 그대로다(512, M5z 의 Q3 확정). 지운 이름은 폐기된 행이 계속 차지한다(509). 열린 홀드는 풀지 않는다(510). 근거는 `docs/m5z-workplan.md:60-67` 과 `:888-911` 이다.
- 「서버는 기기 쪽 주소로 연결하지 않는다」(M5w 결정 404, `docs/m5w-workplan.md:725`). 이 계획은 이 결정을 지킨다(§4.5).

### 1.3 이 요구가 건드리는 기존 결정과 그 범위(결정 614)

메인 세션의 묶음 나누기는 요구 7 이 「서버는 기기 쪽으로 연결하지 않는다」(결정 2 · 404)를 뒤집는다고 적었다. 뒤집을 때는 어느 결정을 왜 뒤집는지 명세에 적으라고도 했다(`P1-1-owner.md`). 아래 표가 그 답이다. 「이 계획」 칸은 Q1 의 답이 기본안 (가)일 때의 값이다. 기본안에서는 결정 2 와 404 를 뒤집지 않는다. 새로 생기는 것은 rcm 이 동의를 받아 `~/.ssh` 에 표식 묶음과 표식 줄을 쓰는 일이다.

| 기존 | 자리 | 이 계획(Q1 기본안 (가)일 때) | 표시 |
|---|---|---|---|
| 결정 2 「전송은 rsync/SSH 가 아니라 같은 HTTP·같은 토큰의 tar 업로드」 | `PLAN.md:656` | **지킨다.** 코드 · 로그 · 산출물 · 비밀은 SSH 로 가지 않는다 | 그대로 |
| 결정 404 「서버는 knock 에서 나온 어떤 주소로도 연결하지 않는다」 | `docs/m5w-workplan.md:725` | **지킨다.** `rcm serve` 프로세스는 SSH 로도 TCP 로도 기기에 연결하지 않는다. 연결하는 것은 메인 계정의 사람 · 에이전트가 치는 `ssh` 다 | 그대로 |
| 「세션 쪽은 SSH·rsync 데몬 같은 두 번째 접속 경로를 **요구하지** 않는다」 | `PLAN.md:40` | **지킨다(요구하지 않음).** SSH 준비는 고를 수 있고 없어도 모든 기능이 돈다. 다만 rcm 이 동의를 받아 두 번째 접속 경로를 **만들 수는** 있게 된다 — 이것이 새것이다. PR0 이 `PLAN.md:40` 에 그 단서 한 구절을 단다(E4) | 넓힘(요청과 다름 아님) |
| 「Flutter·시크릿·SSH 가 필요 없다」(세션 쪽) | `PLAN.md:85` | 지킨다(필요 없음) | 그대로 |
| 「잡 페이로드에 시크릿을 싣지 않는다(빌드 머신에 상주)」 | `PLAN.md:41` | 지킨다. Q1 에서 (다)「rcm 이 SSH 로 비밀 파일을 서브에 보낸다」를 고르면 **이 줄을 뒤집는다** → 이 명세 밖의 새 마일스톤 | Q1 (다)일 때만 뒤집음 |
| rcm 은 `~/.ssh` 를 건드리지 않는다(명시한 결정 없음. 코드 0줄 — F3) | — | **새로 건드린다**: 메인 계정 `~/.ssh/config` 의 표식 묶음 하나, 서브 계정 `authorized_keys` 의 표식 줄 하나 | 새것(결정 617 · 622) |
| M5z §2 「CLI 명령을 더하지 않는다」 | `docs/m5z-workplan.md:104` | M5z 의 범위 문장이다. M10 은 요구 9 를 위해 `rcm leave` 를 더한다. M5z 의 명령 · 출력 · 종료 코드(`rcm token …` · `rcm machines`)는 바꾸지 않는다 | 앞 명세의 「하지 않는 것」을 새 마일스톤이 더함(결정 602) |
| M5b-2 「인증 분리(워커 토큰은 `/worker/*` 만)」 | `PLAN.md:615` · `server.py:6607-6611` | 지킨다. 새 서브 쪽 라우트를 `/worker/` 아래에 둔다(결정 601) | 그대로 |
| M5t-a 결정 241 「setup 은 서비스를 등록하지 않는다」 | `docs/m5t-workplan.md:1034` | M10 은 서비스 관리자를 부르지 않는다(호출 0, 결정 608). 뒤집는 것은 M8 의 몫 | 그대로 |
| M5t-a 결정 240 「묻는 것은 stdin · stderr 가 TTY 일 때만, 아니면 종료 2」 | `docs/m5t-workplan.md:1033` | `rcm leave` · setup 의 SSH 질문이 같은 규칙을 쓴다 | 그대로 |

### 1.4 시나리오 작성자의 질문과 이 계획의 답

시나리오 작성자가 남긴 질문은 열하나다. 오너가 답해야 하는 것은 ⛔ 로 적은 Q1 · Q2 · Q3 · Q5 · Q6 다섯이다. 나머지는 이 계획이 추천으로 정한다. 오너에게는 레인(§5, 결정 625)도 함께 묻는다.

| 질문 | 답 | 근거 · 결정 |
|---|---|---|
| Q1 SSH 방향과 쓰임 | ⛔ 오너. 기본 (가) 메인 → 서브, 사람 · 에이전트의 셸, rcm 은 SSH 로 안 보냄 | §4.5 · 결정 615 |
| Q2 메인 꺼짐 | ⛔ 오너. 기본 거절(종료 3), `--local-only` 일 때만 | §4.3 · 결정 607 |
| Q3 끊은 뒤 남는 것 | ⛔ 오너. 기본 §4.4 표 | 결정 608 |
| Q4 종료 코드 · 비대화형 | 이 계획이 정한다(추천): 0 끊음 · 1 거절됨 · 2 사용법/안 물음/거절함 · 3 모름. 작성자 추천(그만두기 0)과 다르다: 2 는 rcm 의 「취소」(`rcm wait` 2) · 결정 240 의 거절과 같은 수 | 결정 605 |
| Q5 SSH 동의 | ⛔ 오너. 기본: 서브 setup 이 한 번 묻고, 거절해도 연결은 됨, 비대화형은 `--ssh` 가 있어야 켬. 메인 쪽은 `[server] device_ssh` | 결정 619 |
| Q6 sshd 없는 기계 | ⛔ 오너. 기본: 연결은 성공, SSH 만 건너뛰고 까닭과 OS 별 한 줄 명령을 보임. rcm 은 sshd 를 켜지 않음 | 결정 620 |
| Q7 키의 힘 | 추천: `restrict,pty` — 셸은 되고 포워딩 · 에이전트 · X11 은 막힘. (가)에서는 신뢰가 넓어지지 않는다: 메인의 프리셋 argv 가 이미 서브에서 그 OS 사용자로 돈다(F4) | 결정 616 |
| Q8 회수 시점 | 추천: 토큰이 폐기되는 순간(M5z 마무리 · `rcm token revoke` · 교체) 다음 janitor 차례(≤5초). 「삭제 중」 동안은 남겨 둔다 — 관리자가 멈추지 않는 프로세스를 SSH 로 확인할 수 있게(M5z 다이얼로그가 「머신을 확인하고 `rcm release-hold`」라고 말한다, `docs/m5z-workplan.md:446`) | 결정 621 |
| Q9 서브의 인증과 웹 | 서브는 자기 워커 토큰(+ 짝지은 증명)으로 자기만 끊는다. 이름은 본문에 없다. 서브에서 여는 웹의 끊기 단추는 M12(화면이 기기를 안다) | 결정 601 · 613 |
| Q10 맡은 대기 · 이중 토큰 | 맡은 대기 = 그 기기를 지정한 `uploading` · `queued` · `scheduled` 작업(M5z `targeted`). 같은 기계의 client 토큰은 그대로 둔다(워커로서 떠나는 것이지 요청자로서 떠나는 것이 아님). M5z Q3 과 일관 | 결정 611 |
| Q11 끊은 이름 | M5z 509 그대로(폐기된 행이 쥠, 다시 붙을 때 교체) | 결정 612 |

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 레포) | §4 전부. PR1~PR4 |
| 다른 프로젝트 | 없음 |
| 오너 | ⛔ Q1 · Q2 · Q3 · Q5 · Q6 · 레인의 답, 릴리스 여부, 운영 반영, 서브 기계의 sshd 켜기(원하면), Windows · 다른 사용자 계정 실기 |
| 다른 묶음(같은 세션) | M8: 서비스 등록 · 해제(결정 241 을 뒤집음) — M10 은 그 해제를 부르지 않는다. M9: 메인 교체 때 `<data_dir>/ssh/` 를 옮길지 · 옛 메인의 사본을 지울지. M12: 서브에서 여는 웹의 끊기 단추 |

이 계획이 하지 않는 것은 아래와 같다.

- 웹 화면을 바꾸지 않는다. 서브에서 여는 화면의 「끊기」 단추는 M12 가 맡는다(결정 613).
- DB 의 열, 표, 마이그레이션을 더하지 않는다. DB 는 v27 그대로다. SSH 상태는 파일에 둔다(결정 624).
- M5z 의 라우트, 응답 모양, 저장소 판정을 바꾸지 않는다. M5z 의 저장소 함수를 `by` 만 바꿔 부른다(결정 603).
- 서비스 관리자(launchctl · systemctl)를 부르지 않는다. 서비스 파일도 지우지 않는다(결정 608).
- sshd 를 켜거나 설치하지 않는다. `sshd_config` 는 읽지도 고치지도 않는다(결정 620).
- rcm 이 SSH 로 파일, 비밀, 로그를 보내지 않는다(결정 615, Q1 기본안).
- Rust 워커(`rust/`)를 고치지 않는다. 짝짓지 않은 Rust 워커는 끊은 뒤에도 401 을 받으면서 다시 시도한다. M5z 의 F44 와 같은 한계다(`docs/m5z-workplan.md:158`). `rcm leave` 의 출력이 서비스 제거 명령을 보인다.
- 네이티브 Windows 와 WSL 서브에서는 SSH 준비를 건너뛴다(결정 620). Windows 워커 자체는 M5y 가 다룬다.
- 같은 기계의 client 토큰은 폐기하지 않는다(결정 611).
- `rcm token revoke`, `rcm machines`, M5z `GET /api/devices` 의 출력과 종료 코드는 그대로다.

## 3. 실측과 코드 제약

운영에서 잰 값은 없다. in file 이 준 운영 수치도 없다. 표에서 「잰 값」이라고 적은 것은 이 명세의 리드가 이 Mac 의 스크래치 폴더에서 잰 것이다. 이 Mac 은 macOS 27.2.1 이고 OpenSSH_10.5p1 · LibreSSL 3.3.6 을 쓴다. 어디에도 연결하지 않고 `ssh -G` 와 `ssh-keygen` 만 돌렸다. 스크립트 셋(`…/scratchpad/probe_include.sh` · `probe_missing.sh` · `probe_keygen.sh`)은 레포 밖에 있고 커밋하지 않는다. 운영 파일과 운영 `~/.ssh` 는 읽지도 쓰지도 않았다. `/etc/ssh/*.pub` 에 `ls -l` 만 했다. 다른 절은 F 번호로 아래 사실을 가리킨다.

표를 읽는 데 필요한 말은 다음과 같다. 짝지은 기계마다 비밀 K 가 있고 메인과 서브가 모두 K 를 안다(F5). 짝지은 기계는 토큰을 보내기 전에 hello 로 서버를 확인한다(F25). 서버가 거절 응답에 다는 MAC 을 「거절 MAC」이라고 적는다(F6). 거절 MAC 이 맞는 401 은 「검증된 401」이라고 적는다. janitor 는 서버에서 5초마다 도는 고리이고(F31) 그 한 번을 「차례」라고 적는다. 교체 연결은 같은 이름으로 다시 연결하면서 토큰을 바꾸는 것이다. 표식 파일은 끊은 서브가 워커 데이터 폴더에 남기는 `left.json` 이다(§4.4). managed 는 rcm 이 메인의 `<data_dir>/ssh/` 아래에 두고 관리하는 SSH 설정을 가리킨다(§4.8). 끊김 유예와 홀드의 뜻은 M5z 명세 §3 의 풀이를 따른다.

### 3.1 SSH 와 신뢰

| F | 사실 | 자리 · 잰 방법 | 설계에 미치는 것 |
|---|---|---|---|
| F1 | PLAN 은 두 번째 접속 경로를 「요구하지 않는다」고만 하고 금지하지 않는다. 코드 전달은 HTTP · 토큰(결정 2) | `PLAN.md:40` · `:656` | 고를 수 있는 SSH 준비는 결정 2 · `:40` 과 부딪치지 않는다. 단서 한 구절을 단다(E4, 결정 614) |
| F2 | 서버 프로세스는 기기 쪽으로 연결하지 않는다 | `docs/m5w-workplan.md:725`(결정 404) · `:191`(T19) | `rcm serve` 는 `ssh` 를 실행하지 않고 기기에 접속을 열지 않는다. 기기 주소는 기기가 보낸 요청의 출발 주소만 쓴다(결정 618) |
| F3 | SSH 코드는 0줄. `ssh` 가 나오는 곳은 git 의 자격 전달뿐 | `gitops.py:5` · `:33`(`SSH_AUTH_SOCK` 을 git 에 넘김). `grep -rni ssh src` | 새 모듈 둘(메인 · 서브), 순수 모듈 하나 |
| F4 | 메인은 이미 서브에서 임의 명령을 돌린다: claim 응답이 프리셋 `argv` 를 싣고 워커가 그대로 실행한다 | `remote_workers.py:939` · `remote_worker.py:3340` | 메인 → 서브 셸 키는 메인 관리자의 힘을 넓히지 않는다(같은 OS 사용자). 서브 → 메인은 넓힌다: 워커 토큰은 `/worker/*` 만이라 메인에서 코드를 못 돌린다(F11) → Q1 기본안의 근거(결정 615 · 616) |
| F5 | 짝지은 기계마다 비밀 K = `HMAC-SHA256(pair.key, enc("rcm-pair-secret-v1", pair_id))`. 양쪽이 K 를 안다. MAC 은 `pair_mac(K, label, *fields)` | `core/pairing.py:102-104` · `:92-94` · `:76-89`(`enc`) | 키 교환의 두 방향 모두 K 로 MAC 을 단다. 짝짓지 않은 토큰(`pair_id` 없음)은 SSH 를 받지 않는다(결정 618) |
| F6 | 거절 MAC 은 401 · 403 `pair_proof_required` · `pair_proof_invalid`(`bad_mac`) · 409 `pool_mismatch` · `session_fenced` · `protocol_required` 에만 달린다. 다는 곳은 `_send_error` 하나 | `pairing.py:261-276`(`reject_target`) · `server.py:5855` · `:5879` · `core/pairing.py:528-557` | 새 403 코드에는 거절 MAC 이 달리지 않는다. 서브는 SSH 거절을 「준비 안 됨」으로만 읽으므로 필요 없다. 끊기의 성공 응답(200 · 202 · 409)은 새 `leave_mac` 으로 덮는다(결정 604) |
| F7 | 기기 이름은 `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` — 공백 · `*` · `?` · `!` · `,` 가 없다 | `core/pairing.py:65`(`PAIR_NAME_RE`) | ssh_config 의 `Host` 토큰으로 그대로 쓸 수 있다(패턴 문자가 없다) |
| F8 | **잰 값:** OpenSSH 10.5p1 은 `$HOME` 이 아니라 passwd 의 홈에서 `~/.ssh/config` 를 읽는다. `HOME=<tmp> ssh -G foo` → `hostname foo`(tmp 의 config 무시), `ssh -F <tmp>/.ssh/config -G foo` → `hostname 10.9.9.9` | `probe_include.sh` 앞의 HOME 탐침 | 시험이 `HOME` 을 바꿔도 `ssh` 는 진짜 홈을 읽는다. rcm 은 `Path.home()` 과 passwd 홈(`setup.account_home()`)이 다르면 `~/.ssh` 에 쓰지 않는다(결정 622). 시험 · 실기는 `ssh -F` 로 본다 |
| F9 | passwd 홈을 읽는 함수가 이미 있다 | `setup.py:246-254`(`account_home`) | 그대로 쓴다 |
| F10 | **잰 값:** 사용자 config 맨 위의 `Include` 가 그 뒤의 사용자 `Host build-01` 을 이긴다(hostname · user · hostkeyalias 모두 managed 값). 끝에 `Match all` + `Include` 를 두면 섞인다(hostname 은 사용자 것, user · hostkeyalias 는 managed 것). 끝에 `Match all` 없이 두면 마지막 `Host` 블록 안이 되어 적용되지 않는다 | `probe_include.sh` 의 `top` · `end` · `endnomatch` 세 파일, `ssh -F <f> -G build-01` | 묶음은 맨 위에 둔다. 사용자 config 가 이미 그 이름을 `Host` 에 쓰면 그 이름을 managed 쪽에 쓰지 않고 `rcm-<이름>` 만 쓴다 — 사용자의 설정을 이기지도 섞지도 않는다(결정 617) |
| F11 | **잰 값:** 없는 파일을 `Include` 하면 조용히 무시하고 종료 0(`hostname 10.9.9.9` 는 사용자 블록 값) | `probe_missing.sh` | 메인의 `data_dir` 가 옮겨지거나 지워져도 남은 `Include` 줄이 `ssh` 를 깨지 않는다(결정 623) |
| F12 | **잰 값:** `ssh-keygen -q -t ed25519 -N "" -f <f>` 다섯 번 모두 `real 0.00`(10ms 미만). 비밀키 0600, 공개키 0644 · 94바이트 | `probe_keygen.sh` | 교환 요청 안에서 키를 만들어도 된다. 외부 프로그램 `ssh-keygen` 이 없으면 SSH 만 건너뛴다(런타임 의존성 0 그대로 — 표준 라이브러리에 ed25519 가 없다) |
| F13 | 이 Mac 의 sshd 호스트 공개키 셋(`ssh_host_{ecdsa,ed25519,rsa}_key.pub`)은 `root:wheel 0644` | `ls -l /etc/ssh/` | 서브는 관리자 권한 없이 자기 호스트 공개키를 읽어 보낼 수 있다. 메인은 그것을 MAC 이 맞는 교환으로만 받는다 → 첫 접속에서 「yes」를 묻지 않는다(결정 618) |
| F14 | 등록 주소는 서버 메모리에만 있고 등록이 성공할 때 갱신된다 | `remote_workers.py:856-869`(`note_register_addr`) · 부르는 곳 `server.py:6624-6625` | managed `HostName` 은 교환 요청의 출발 주소로 시작하고 등록 주소가 바뀌면 그때 고친다(결정 618) |
| F15 | WSL 을 알아보는 함수가 있다 | `setup.py:632`(`_in_wsl`) | WSL 서브는 SSH 를 건너뛴다(기본 NAT 라 메인이 그 sshd 에 닿지 않는다, 결정 620) |

### 3.2 끊기의 길

| F | 사실 | 자리 | 설계에 미치는 것 |
|---|---|---|---|
| F16 | 워커 토큰은 `/worker/*` 만. 읽기 라우트에도 워커 Bearer 가 오면 403 | `server.py:6607-6611`(`_no_worker_token`) | 서브 쪽 라우트는 `/worker/` 아래에 둔다(결정 601) |
| F17 | `/worker/*` 는 인증을 먼저 한다(라우트가 있는지 익명에게 알리지 않음). 모르는 `/worker/…` 는 인증 뒤 404 `{"error": "not found"}`, `code` 없음 | `server.py:6613-6615` · `:6644-6646` · 정규식 `:297-298` | 익명은 새 라우트에서도 401 이다(LV8). 옛 메인은 404(코드 없음)로 답한다 → 새 서브가 「메인을 올려라」를 말한다(LV30) |
| F18 | 워커 토큰 검사: 없음 401, 다른 종류 403 | `remote_workers.py:556-561` | client · admin 토큰은 403(LV7) |
| F19 | M5z 의 삭제는 `POST /api/devices/remove {name, connected_at, jobs}` → `store.begin_device_removal` 한 트랜잭션. 409 `device_changed` · 202 반복 · 200. `cancel_by` 는 누른 관리자 이름 | `docs/m5z-workplan.md:256-297` | 서브의 끊기는 같은 저장소 함수를 `name` = 토큰 이름, `connected_at` = 그 토큰의 지금 값, `by` = 토큰 이름으로 부른다. 응답 몸통도 같다(결정 603) |
| F20 | M5z 의 한 줄 모양(`jobs` · `targeted` · `holds` · `pool_waiting` · `closes_in_seconds` · `removing`)은 명세 머지로 얼었다 | `docs/m5z-workplan.md:209-245` | 서브의 「내 줄」 라우트가 같은 줄을 싣는다(결정 601). 새 모양을 만들지 않는다 |
| F21 | M5z 는 「CLI 명령을 더하지 않는다」 | `docs/m5z-workplan.md:104` | 결정 602 |
| F22 | 검증된 401 을 받은 짝지은 워커는 새 claim · 토큰 없이 도는 작업을 끝내고 종료 0. 문장 J6 | `remote_worker.py:1876-1895`(`_pair_terminal` · `_begin_finishing` · `_pair_end`) · `:222-227` | 메인이 끊기를 마치면(토큰 폐기) 서브의 Python 워커가 스스로 멈춘다. 서브 쪽 SSH 줄 지우기를 그 자리(`_pair_terminal`)에 건다(결정 621) |
| F23 | 예시 서비스는 종료 0 이면 다시 띄우지 않는다: launchd `KeepAlive{SuccessfulExit=false}`, systemd `Restart=on-failure` · `RestartSec=5`. 0 이 아닌 종료는 다시 띄운다 | `examples/launchd/com.remote-ci-monitor.worker.plist:46-52` · `examples/systemd/rcm-worker.service:32-33` | 끊은 뒤 `worker.toml` 을 지우거나 망가뜨리면 다음 기동이 설정 오류(0 아님)로 끝나 **재시작 고리**가 된다. 그래서 설정은 그대로 두고, 표식 파일이 있으면 기동하자마자 종료 0(결정 608 · 609) |
| F24 | setup 은 서비스 파일을 설정 폴더 아래에 쓰고 등록하지 않는다. 서비스 파일을 찾는 함수가 있다 | `setup.py:1897-1898` · `:1926-1932` · `:543`(`scan_services`) | `rcm leave` 는 서비스를 부르지 않고 찾은 서비스와 제거 명령을 보이기만 한다(결정 608) |
| F25 | 짝지은 기계는 토큰을 보내기 전에 hello 로 서버를 확인한다(관문 하나) | `client.py:457`(`PairGate`) · `:291`(`pair_hello`) · 헤더 `client.py:115` | `rcm leave` 도 같은 관문을 지난다. 확인 못 하면 토큰을 보내지 않고 종료 3(결정 605) |
| F26 | 워커 설정: `server` · `data_dir`(기본 `~/.local/share/rcm-worker`) · `pair_secret`. `data_path` | `config.py:525` · `:533` · `:545` · `:568` | 표식 파일 · 서브의 SSH 상태는 워커 `data_path` 아래(결정 608 · 619) |
| F27 | 역할은 있는 설정에서 읽는다(서버 설정 → coordinator 계열, `worker.toml` → worker) | `doctor.py:1225-1250`(`infer_roles`) · `setup.py:674`(`existing_roles`) | `worker.toml` 이 없으면 `rcm leave` 는 종료 2. 서버 DB 는 열지 않는다(LV31, 결정 610) |
| F28 | 묻는 규칙: stdin · stderr 둘 다 TTY 일 때만 `[y/N]` | `doctor.py:112-120`(`is_tty` · `ask`) · 결정 240 | `rcm leave` 의 질문도 같다(결정 605) |
| F29 | `rcm wait` 는 서버 연결 실패가 60초 넘게 이어지면 3, Ctrl-C 는 떼어 놓기 | `PLAN.md:472` · 결정 17(`PLAN.md:672`) | `rcm leave` 의 기다림도 같은 수와 같은 뜻(결정 606) |
| F30 | 정지 · 재시작 · 끊김 유예 동안 `cancelling` 은 DB 에 남고 다음 heartbeat 로 전해진다. 유예는 기동부터 다시 센다 | 결정 256 · 266, `docs/m5z-workplan.md:145`(F15) | 서버가 잠깐 꺼져도 끊기가 이어진다(LV23) |
| F31 | janitor 는 5초마다 돈다. M5z 의 `tick_device_removals` 가 여기 `mark_lost_workers` 다음에 들어간다 | `server.py:281` · `:883-903` · `docs/m5z-workplan.md:350` | 메인의 SSH 대조(결정 621)도 이 고리에서, M5z 블록 뒤에 자기 `try` 로 돈다 |
| F32 | `rcm token revoke` 는 DB 를 직접 고치고 서버를 부르지 않는다. 폐기는 `revoked_at` 만 채운다 | `cli.py:5690` · `store.py:4471-4475` | SSH 회수를 CLI 에 걸지 않고 서버의 대조가 토큰 표를 읽어 맞춘다(결정 621) |
| F33 | 서버 설정의 모르는 키는 오류다 | `config.py:631` · `ServerSection` `config.py:90` | `device_ssh` 를 넣은 설정은 옛 서버가 거절한다 → CHANGELOG · 문서에 「서버를 먼저 올린 뒤 켠다」(M5p 결정 127 과 같은 모양) |
| F34 | JSON 키 `left` 는 이미 「합류자가 빠졌다」는 뜻으로 쓰인다 | `server.py:5240` · `:5265` · `cli.py:1597-1608` | `rcm leave --json` 은 `left` 키를 쓰지 않는다. 상태 값은 M5z 의 `removed` · `removing` 을 따른다(결정 605) |
| F35 | 익명 쓰기 잠금 시험은 PLAN 「서버 API」 표의 모든 경로를 토큰 없이 두드린다 | `tests/test_pairing_server.py:1535-1566`(`test_pi20_the_anonymous_writes_are_exactly_the_spec_table`) | 새 라우트를 PLAN 표에 넣으면 그 시험이 자동으로 덮는다. 기대 집합은 그대로여야 한다(LV8) |
| F36 | DB 는 v27 | `store.py:88` | 올리지 않는다(결정 624) |

## 4. 설계

소절 제목의 괄호에 그 소절이 따르는 결정 번호를 적었다. 결정마다 오너의 답이 필요한지(⛔) 추천인지는 §11 에 있다.

### 4.1 서브의 라우트(결정 601 · 603 · 604)

서브가 부르는 라우트 둘을 `/worker/` 아래에 더한다. `_worker_route` 가 워커 토큰 인증을 먼저 한다(F17). 서버는 기기 이름을 본문에서 받지 않는다. 토큰이 곧 그 기기이기 때문이다.

| 라우트 | 동작 |
|---|---|
| `GET /worker/device` | 200 `{"v": 1, "generated_at", "device": <M5z §4.2 의 한 줄>}`. 줄은 M5z PR1 의 목록 함수로 그 토큰 이름의 줄을 만든다. 못 만들면 5xx(M5z 결정 500 과 같이 빈 값으로 답하지 않는다) |
| `POST /worker/leave` | 본문 `{"v": 1, "jobs": [정수…]}` 정확히 이 두 키. 그 밖은 400 `bad_device_request`(M5z 코드 재사용). 서버가 지금 토큰의 `connected_at` 을 읽어 `begin_device_removal(name=<토큰 이름>, connected_at=<그 값>, jobs, by=<토큰 이름>)` 을 부른다. 응답은 M5z §4.3 표 그대로(200 `removed` · 202 `removing` · 409 `device_changed` + `device`) |

두 라우트는 인증(401 · 403), 메서드(405), 본문(400), 저장소 순서로 본다. M5z 는 메서드를 먼저 본다. 여기서 순서가 다른 까닭은 `/worker/*` 의 기존 순서를 따르기 때문이다(F17).

취소의 `cancel.by` 와 `cancelled_by` 에는 그 기기의 이름이 들어간다. 값의 뜻(누가 취소했나)은 그대로이고 값의 범위가 넓어진다.

본문의 `jobs` 에 다른 기기의 작업 번호가 있어도 저장소는 그 기기의 작업과 지정 작업만 바꾼다(M5z §4.3 의 6 · 7). 다른 기기의 작업은 그대로다(LV6).

**`leave_mac`(결정 604).** 토큰에 `pair_id` 가 있고 요청에 `X-RCM-Pair-Nonce`(소문자 hex 64)가 있으면 서버는 200 · 202 · 409 본문에 `leave_mac` 을 단다. 값은 아래와 같이 만든다.

```
leave_mac = pair_mac(K, "rcm-leave-v1", "POST", "/worker/leave", <상태 수>, <200 · 202 면 state, 409 면 code>, <nonce>, <받은 본문의 sha256>)
```

401 에는 기존 거절 MAC 이 달린다(F6). `GET /worker/device` 에는 MAC 을 달지 않는다. 이 라우트는 보여 주는 데만 쓴다. 위조된 줄을 보고 보낸 `jobs` 는 진짜 서버에서 409 가 된다.

버린 안은 넷이다.

- `/api/devices/leave` 에 워커 토큰을 받는 안: M5b-2 의 인증 분리(F16)를 깬다.
- 이름을 본문에 싣는 안: 남의 이름을 지우는 길이 생긴다.
- 미리보기 모드, 곧 `jobs` 없이 보내면 목록만 답하는 안: 한 라우트가 두 뜻을 갖는다.
- 새 삭제 의미, 곧 서브가 끊으면 토큰을 즉시 폐기하는 안: M5z 의 결정 503 · 506 을 뒤집는다. 워커가 취소를 듣기 전에 토큰이 죽는다.

이 소절은 M5z PR1 이 dev 에 있어야 지을 수 있다. `begin_device_removal` 이 `by` 를 받지 않으면 M10 PR1 이 인자 하나를 더한다. 이 함수는 내부 함수이고 M5z 가 얼린 계약이 아니다. 이 점은 M5z 를 짓는 세션(9b)과 맞춰야 한다(questions E2).

### 4.2 `rcm leave`(결정 602 · 605 · 606 · 610 · 611)

명령은 아래와 같다. `--config` 의 기본값은 `rcm worker` 와 같은 `worker.toml` 이다.

```
rcm leave [--config PATH] [--yes] [--local-only] [--json]
```

도움말은 `leave the coordinator this worker is connected to (cancels its jobs after asking)` 이다.

명령은 아래 순서로 움직인다.

1. `worker.toml` 을 읽는다. 없거나 못 읽으면 요청을 하나도 보내지 않고 종료 2 로 끝난다. 서버 설정과 서버 DB 는 열지 않는다(LV31).
2. TTY 가 아니고 `--yes` 도 없으면 요청을 보내지 않고 종료 2 로 끝난다. 결정 240 과 같은 모양이다.
3. 짝지은 워커면 `PairGate` 로 hello 를 보낸다(F25). 서버를 확인하지 못하면 토큰을 보내지 않는다. 서버가 닿지 않을 때와 증명이 없을 때가 그렇다. 이때 `--local-only` 가 아니면 종료 3 이다.
4. `GET /worker/device` 로 그 기기의 줄을 읽어 보인다. M5z 의 다이얼로그 표(`docs/m5z-workplan.md:441-449`)와 같은 사실을 같은 순서로 보인다.
   - 도는 작업: `#번호 · 프리셋 · 상태 · 요청자 · 합류자 수`. irreversible 작업에는 되돌릴 수 없다는 표시가 붙는다.
   - 지정 대기 작업
   - 열린 홀드: `rcm release-hold <번호>`
   - `pool_waiting`: 이 서브가 그 풀의 마지막 워커이고 기다리는 N개는 취소하지 않는다는 말
   - `closes_in_seconds`: 취소가 닿지 않는 작업이 닫히기를 최대 그 시간만큼 기다린다는 말
5. 묻는다. 작업이 있으면 `Cancel these N jobs and leave <server>? Cancelled jobs do not come back. [y/N]` 이라고 묻는다. 작업이 없으면 `Leave <server>? [y/N]` 이라고 묻고 이 질문에는 「cancel」이라는 낱말이 없다. `--yes` 면 묻지 않는다.
6. `POST /worker/leave {"v": 1, "jobs": <보인 jobs + targeted 의 번호>}` 를 보낸다. 답에 따라 아래와 같이 한다.
   - 409 `device_changed`: 새 줄을 보이고 다시 묻는다. 저절로 다시 보내지 않는다. `--yes` 면 다시 물을 수 없으므로 종료 1 이다. 아무것도 바뀌지 않았고 출력은 다시 실행하라고 말한다.
   - 200 `removed`: 짝지은 워커면 `leave_mac` 을 확인한다. 그 뒤 로컬 정리(§4.4)를 하고 종료 0 이다.
   - 202 `removing`: 7번처럼 기다린다.
   - 짝지었는데 `leave_mac` 이 없거나 틀린 답: 끝났다고도 실패했다고도 말하지 않는다. 종료 3 이고 로컬 정리는 하지 않는다(LV28).
   - `code` 가 없는 404(옛 메인): ``the coordinator does not know `rcm leave` — upgrade it to <이 판>`` 이라고 말하고 종료 1 이다(LV30).
7. 기다린다. `GET /worker/device` 를 5초마다 읽어 남은 시간(`closes_in_seconds`)을 stderr 에 그린다. 끝났다는 신호는 그 토큰이 받는 401 이다. 짝지은 워커면 거절 MAC 이 맞는 401 이어야 한다. 이 401 은 M5z 의 마무리가 토큰을 폐기했다는 뜻이다. 그때 로컬 정리를 하고 종료 0 이다. 서버 연결 실패가 60초 넘게 이어지면 종료 3 이다. 로컬 정리는 하지 않고 `rcm leave` 를 다시 치라고 말한다. Ctrl-C 는 떼어 놓기다. 명령은 종료 3 으로 끝난다. 끊기는 메인에서 계속되니 다시 `rcm leave` 를 치라고 말한다(F29).

처음부터 토큰이 이미 폐기돼 있을 수 있다. 관리자가 먼저 지운 경우이고 거절 MAC 이 맞는 401 이 온다. 그때는 `the coordinator had already removed this machine` 이라고 말하고 로컬 정리를 한 뒤 종료 0 이다(LV29).

종료 코드는 아래와 같다(결정 605, 추천).

| 종료 코드 | 언제 |
|---|---|
| 0 | 끊음(서버 확인) · `--local-only` 를 마침 |
| 1 | 서버가 거절(옛 메인, `--yes` 의 409, 그 밖의 4xx) |
| 2 | 사용법 · 묻지 못함 · 사람이 「아니오」 · Ctrl-C(질문 중) · `--local-only` 인데 메인이 답함 |
| 3 | 모름(닿지 않음 · 확인 못 한 답 · 기다림 중단 · 60초 넘는 실패) |

`--json` 을 주면 stdout 에 아래 한 줄을 쓴다. `left` 키는 쓰지 않는다(F34). 상태 값 `removed` 와 `removing` 은 M5z 의 값을 따른다. 나머지 네 값이 각각 어느 경우에 나오는지와 `keeps` 에 드는 경로는 재료에 없음.

```
{"v": 1, "name", "server", "state": "removed" | "removing" | "left_here_only" | "declined" | "unknown" | "refused", "cancelled": [번호], "keeps": [경로]}
```

출력에는 토큰과 `pair_secret` 의 값을 싣지 않는다(LV38). 서버 주소에서는 사용자 정보(`user:pass@`)를 가린다. `client.py:279` 의 `redact_userinfo` 를 다시 쓴다.

coordinator 계열 기계에서는 `worker.toml` 이 없으면 1번에서 종료 2 로 끝난다. 서버 DB 를 열지 않으므로 로컬 레인과 토큰은 바뀌지 않는다(결정 610).

같은 기계에 같은 메인을 가리키는 `client.toml` 이 있어도 건드리지 않는다. 출력의 끝 줄이 `this machine's client token <이름> stays; an admin removes it in Nearby → Connected devices` 라고 말한다(결정 611).

버린 안은 둘이다.

- `--no-wait`: 202 에서 끝내면 짝짓지 않은 워커의 로컬 정리가 영영 되지 않는다. Ctrl-C 로 떼어 놓고 다시 실행하는 것으로 충분하다.
- 409 에서 자동으로 다시 보내는 안: M5z 가 버린 안과 같다.

### 4.3 메인이 꺼져 있을 때(결정 607, ⛔ Q2)

이 소절의 내용은 오너가 답해야 하는 기본안이다.

기본은 거절이다. §4.2 의 3번에서 종료 3 으로 끝나고 로컬 파일, 서비스, SSH 줄은 그대로다.

`--local-only` 는 메인이 hello 에도 연결에도 답하지 않을 때만 받는다. 명령은 같은 확인을 거친다. 작업 목록은 알 수 없다고 말한 뒤 로컬 정리를 한다. 표식 파일에는 `confirmed: false` 를 적는다. 끝 줄은 아래와 같다.

```
the coordinator still lists this machine and its token; remove it there (Nearby → Connected devices) when it is back. Jobs this machine was running there end as lost after the disconnect grace
```

메인이 답하는데 `--local-only` 를 주면 종료 2 이고 아무것도 바뀌지 않는다. 메인이 있을 때는 살아 있는 토큰을 남기는 길을 열지 않는다.

메인에 자동으로 가는 통지는 없다. 메인은 나중에 다음과 같이 알게 된다. 그 워커는 heartbeat 가 끊겨 `down` 으로 보인다. 7일 뒤 `forget_workers` 가 행을 지우면 M5z 목록에 `unregistered` 로 남는다(`store.py:5031`). 그 기기는 관리자가 지운다. 메인 쪽 SSH 키도 그 삭제 때 지워진다(결정 621).

버린 안은 둘이다.

- 언제나 로컬만 끊는 안: 살아 있는 토큰과 SSH 키가 메인에 남고 메인은 그 사실을 모른다.
- 다음 기동마다 끊기를 다시 보내는 안: 끊은 기계가 메인에 계속 요청을 보내게 된다.

### 4.4 끊은 뒤 서브에 남는 것(결정 608 · 609, ⛔ Q3)

아래 표는 오너가 답해야 하는 기본안이다. §4.2 가 말하는 로컬 정리는 이 표의 일이다. 표식 파일을 쓰고 서브의 SSH 줄을 지운다. 표에 적힌 `true\|false` 의 `\|` 는 표 칸을 깨지 않으려는 이스케이프이고 실제 값은 `true` 나 `false` 다.

| 것 | 끊은 뒤 | 까닭 |
|---|---|---|
| `worker.toml`(토큰 · `pair_secret` · 서버 주소) | 그대로 | 지우거나 망가뜨리면 서비스가 0 아닌 종료로 다시 뜨는 고리가 된다(F23). 토큰은 메인에서 폐기됐다(`--local-only` 만 예외 — 출력이 말한다). `pair_secret` 은 그 짝 하나에만 쓰는 값이고 메인의 거절을 검증하는 데 필요하다 |
| 표식 파일 `<워커 data_path>/left.json`(0600) | 새로 쓴다: `{"v": 1, "server", "name", "token_sha256", "at", "confirmed": true\|false}` | Python 워커가 이 파일과 자기 토큰의 sha256 이 맞으면 서버에 아무 요청 없이 종료 0(결정 609) |
| 서브의 SSH 줄(§4.8) | 지운다 | 메인 쪽 키는 메인이 이미 지웠다(결정 621). 남은 공개키 줄은 쓸모없지만 지운다 |
| 서비스 파일 · 등록 | 그대로. 출력이 찾은 rcm 워커 서비스와 그 제거 명령(`docs/operating.md` 의 것)을 보인다 | 서비스 관리자 호출은 시스템 변경이고 M8 의 몫(결정 241). 표식 덕에 다음 기동은 종료 0 이라 고리가 없다 |
| 워커 데이터 폴더 · 따라가기 캐시 · 워크스페이스 | 그대로 | 사용자 데이터. 옛 메인의 코드는 표식이 기동 전에 막는다(결정 609) |
| 같은 기계의 `client.toml` | 그대로 | 결정 611 |

표식 파일은 토큰의 sha256 으로 그 토큰과 짝지어진다. 다시 setup 해서 새 토큰을 받으면 표식 파일은 그 토큰과 맞지 않아 무시된다(LV34). 토큰 값 자체는 표식 파일에 없다.

### 4.5 표식을 지키는 워커(결정 609)

`cmd_worker`(`cli.py:5201`)는 설정을 읽은 직후에 표식 파일을 본다. 따라가기 관문(`follow.set_pair_gate`, `cli.py:5269`)보다 앞이다. 따라가기는 워커가 메인의 판을 따라 올리는 기능이다. 표식 파일이 자기 토큰과 맞으면 워커는 `this worker left <server> at <at>; run rcm setup to connect again` 한 줄을 쓰고 종료 0 으로 끝난다. 요청은 하나도 보내지 않는다(LV33). 따라가기보다 앞에서 보므로 메인의 옛 판 코드를 받지 않는다.

도는 Python 워커는 heartbeat 고리에서 표식 파일을 5초마다 본다. 파일 stat 한 번이다. 맞으면 `_begin_finishing("left")` 를 부른다. 그 뒤로 워커는 새 claim 을 하지 않고 토큰도 보내지 않는다. 도는 작업은 끝까지 돌리고(M5t-c R19 그대로) 그다음에 종료 0 으로 끝난다(LV35).

확인된 끊기에서는 이때 도는 작업이 없다. M5z 가 작업을 닫은 뒤에 토큰을 폐기하기 때문이다. `--local-only` 에서는 도는 작업이 끝까지 돌지만 보고가 메인에 닿지 못한다. 그 작업은 메인에서 `lost` 가 된다.

Rust 워커는 고치지 않는다(§2). 짝지은 워커는 늘 Python 워커다. Rust 워커는 `pair_secret` 설정을 거절한다(`docs/m5z-workplan.md:158`).

### 4.6 SSH 가 하는 일(결정 614 · 615 · 616, ⛔ Q1 · Q5)

이 소절은 기본안 (가)를 적는다. Q1 의 답이 다르면 §4.11 에 적은 만큼 바뀐다.

- 쓰임: 메인 계정의 사람과 에이전트가 `ssh <기기 이름>` 이나 `ssh rcm-<기기 이름>` 으로 서브에 들어간다. 비밀번호도 호스트 키 질문도 없다.
- rcm 자신은 SSH 로 아무것도 보내지 않는다. 서버 프로세스는 `ssh` 를 실행하지 않는다(결정 404 그대로).
- 키의 힘(결정 616): 서브의 `authorized_keys` 줄에 `restrict,pty` 를 단다. 셸과 명령은 되고 포트 · 에이전트 · X11 포워딩은 막힌다. 근거는 F4 다. 신뢰가 넓어지지 않는다.

켜는 곳은 둘이다(결정 619).

- 메인: 서버 설정 `[server] device_ssh` 로 켠다. bool 이고 코드의 기본값은 `false` 다. 기존 설치는 운영자가 켜기 전까지 바뀌지 않는다. 새 설치 템플릿(`templates/server.toml` = `examples/server.toml`)에는 `device_ssh = true` 를 적는다. 템플릿의 값은 Q5 의 기본안이고 F33 의 순서에 주의해야 한다.
- 서브: 짝짓는 `rcm setup`(`--pair` · `--knock`, 역할 worker)이 끝에서 한 번 묻는다. 질문은 `Let <server>'s account <user?> open an SSH session on this computer as <me>? [y/N]` 이다. 거절해도 짝짓기는 성공한다. 비대화형에서는 `--ssh` 가 있을 때만 켠다. `--no-ssh` 는 묻지 않고 끈다.

setup 에 새 플래그 넷이 생긴다.

- `--ssh`
- `--no-ssh`
- `--ssh-port N`: 서브의 sshd 포트다. 기본은 22 다.
- `--ssh-authorized-keys PATH`: 기본은 `<passwd 홈>/.ssh/authorized_keys` 다. sshd 의 `AuthorizedKeysFile` 이 다른 기계와 실기 하네스가 쓴다.

### 4.7 교환(결정 618)

서브는 `POST /worker/ssh` 로 제안을 보내고 메인은 그 기기용 공개키로 답한다. 이 왕복을 교환이라고 적는다. 라우트는 워커 토큰을 받는다. `_worker_route` 안에서 `_WORKER_JOB_RE` 앞에 자기 블록으로 둔다.

요청 본문과 `mac` 은 아래와 같다.

```
{"v": 1, "user", "port", "host_keys": [한 줄씩], "nonce": hex64, "mac": hex64}

mac = pair_mac(K, "rcm-ssh-offer-v1", <토큰 이름>, user, str(port), "\n".join(host_keys), nonce)
```

서버는 아래 순서로 검사하고 답한다. 표의 정규식에 적힌 `\|` 는 표 칸을 깨지 않으려는 이스케이프이고 실제 정규식에서는 `|` 다.

| 순서 | 실패 | 응답 |
|---|---|---|
| 1 | `device_ssh` 꺼짐 | 409 `device_ssh_off` |
| 2 | 토큰에 `pair_id` 없음 | 403 `pair_required` |
| 3 | 본문 꼴: 키 집합 · `v` · user 는 `^[a-z_][a-z0-9._-]{0,31}$` · port 1~65535 · host_keys 1~3개, 각 `^(ssh-ed25519\|ecdsa-sha2-nistp256\|ecdsa-sha2-nistp384\|ecdsa-sha2-nistp521\|ssh-rsa) [A-Za-z0-9+/=]{1,1024}$`(옵션 · 주석 · 줄바꿈 없음), 본문 ≤ 8 KiB | 400 `bad_ssh_offer` |
| 4 | `mac` 틀림 | 403 `ssh_offer_bad_mac` |
| 5 | `ssh-keygen` 없음 · 파일 쓰기 실패 | 503 `ssh_unavailable`(아무것도 남기지 않음: 임시 파일 → 이름 바꾸기) |
| — | 성공 | 200 `{"v": 1, "public_key": "ssh-ed25519 AAAA… rcm@<server name>:<기기>", "options": "restrict,pty", "aliases": [..], "ssh_mac"}`. `ssh_mac = pair_mac(K, "rcm-ssh-accept-v1", nonce, public_key, options)` |

성공하면 서버는 세 가지를 한다. 우선 그 기기용 키 쌍을 새로 만든다. 이미 있으면 갈아 끼운다. 교체 연결과 다시 제안이 그런 경우다. 다음으로 managed `config` · `known_hosts` · `state.json` 을 고친다(§4.8). 마지막으로 `~/.ssh/config` 의 Include 묶음을 맞춘다(§4.9).

`HostName` 은 이 요청의 출발 주소다(F14). 그 뒤 등록 주소가 바뀌면 `note_register_addr` 가 부르는 훅이 고친다.

응답의 `aliases` 에 드는 값은 재료에 없음. §4.8 의 `Host` 줄이 쓰는 이름은 `<기기>` 와 `rcm-<기기>` 다.

버린 안은 넷이다.

- 서버가 `ssh-keyscan` 으로 호스트 키를 받는 안: 결정 404 를 어기고 LAN 위장에 속는다.
- 메인 키 하나를 모든 기기에 쓰는 안: 한 기기만 지울 때 메인 쪽 접근을 끊을 수 없다. 서브가 꺼져 있으면 줄이 남고 키는 살아 있다.
- 서브에서 메인으로 여는 역방향 통로: 시나리오 작성자가 (다)로 적은 안이고 다른 세션이 추천한 안이다. 서브 쪽 셸을 받으려면 결국 서브에 sshd 가 있어야 한다. 오래 사는 `ssh -R` 프로세스와 메인 sshd 가 더 든다. 같은 망이라 NAT 를 넘는 이점도 없다.
- SSH 를 짝짓기 교환(`/pair/exchange`) 본문에 싣는 안: M5t-c 가 얼린 교환 모양을 바꾼다.

### 4.8 파일 배치(결정 617 · 622)

메인(서버 계정)의 파일은 아래와 같다.

| 경로 | 모드 | 내용 |
|---|---|---|
| `<data_dir>/ssh/` | 0700 | rcm 만 쓴다 |
| `<data_dir>/ssh/keys/<기기>` · `.pub` | 0600 · 0644 | 기기마다 ed25519 |
| `<data_dir>/ssh/config` | 0600 | 기기마다 `# rcm device <기기> <connected_at>` … `# end rcm device <기기>` 사이에 `Host <기기> rcm-<기기>`(사용자 config 가 `<기기>` 를 쓰면 `Host rcm-<기기>` 만) · `HostName` · `User` · `Port` · `IdentityFile <data_dir>/ssh/keys/<기기>` · `IdentitiesOnly yes` · `UserKnownHostsFile <data_dir>/ssh/known_hosts` · `HostKeyAlias rcm-<기기>` · `StrictHostKeyChecking yes` |
| `<data_dir>/ssh/known_hosts` | 0600 | `rcm-<기기> <호스트 키>` 줄들 |
| `<data_dir>/ssh/state.json` | 0600 | `{"v": 1, "devices": {"<기기>": {"connected_at", "user", "port", "addr", "host_keys", "key_fp", "aliases"}}}` |
| `<passwd 홈>/.ssh/config` | 있던 모드 유지, 새로 만들면 0600(폴더 0700) | 맨 위 세 줄: `# >>> rcm <data_dir> >>>` · `Include "<data_dir>/ssh/config"` · `# <<< rcm <data_dir> <<<`. 서버 둘(운영 · 시험)이 한 계정에 있어도 묶음이 `data_dir` 로 갈린다 |

서브(워커 계정)의 파일은 아래와 같다.

| 경로 | 내용 |
|---|---|
| `--ssh-authorized-keys`(기본 `<passwd 홈>/.ssh/authorized_keys`) | 한 줄 `restrict,pty ssh-ed25519 AAAA… rcm-managed pair:<pair_id>`. 파일 없으면 0600(폴더 0700)으로 만든다 |
| `<워커 data_path>/ssh/state.json`(0600) | `{"v": 1, "pair_id", "server", "path", "line", "host_keys", "consented": true, "at"}` — 지울 때 이 `line` 과 바이트가 같은 줄만 지운다 |

쓰기 규칙은 아래와 같다(결정 622).

- rcm 은 자기 표식이 있는 묶음과 줄만 더하고 뺀다. 그 밖의 바이트는 그대로 둔다. 파일의 마지막 줄에 줄바꿈이 없으면 rcm 줄 앞에 줄바꿈 하나를 더한다. 뺄 때는 그 하나도 뺀다.
- 쓰기는 원자적이다. 같은 폴더의 임시 파일에 쓰고 fsync 한 뒤 `rename` 한다. 파일이 심볼릭 링크면 링크를 풀어 그 대상이 있는 곳에서 같은 방법으로 쓴다. 링크는 링크로 남는다.
- `Path.home()` 과 passwd 홈(F8 · F9)이 다르면 `~/.ssh` 아래에 쓰지 않는다. 상태는 `home_mismatch` 다. 서버의 `<data_dir>/ssh/` 와 서브의 명시 경로(`--ssh-authorized-keys`)는 이 규칙과 무관하다. 그래서 시험이 `HOME` 을 임시 폴더로 바꾸면 진짜 `~/.ssh` 에 닿지 않는다.
- 경로에 `"`, 줄바꿈, 제어문자가 있으면 그 단계만 건너뛴다. 상태는 `unsafe_path` 다.
- 별칭이 충돌하면 사용자의 설정을 이기지 않는다. 사용자 `~/.ssh/config` 의 `Host` 줄 토큰 가운데 `<기기>` 와 글자가 같은 것이 있으면 `<기기>` 를 managed 쪽에 쓰지 않는다(F10). 그 파일 자신만 읽고 그 파일이 Include 하는 파일은 읽지 않는다. 와일드카드 패턴은 충돌로 보지 않는다.

### 4.9 회수(결정 621)

메인에서는 janitor 고리(F31)의 새 블록 `reconcile_device_ssh` 가 5초마다 대조한다. `state.json` 의 기기마다 「같은 이름 · 같은 `connected_at` · `revoked_at` 없음」인 토큰이 있는지 본다. 없으면 그 기기의 키 파일, config 묶음, known_hosts 줄, state 항목을 지운다. 이 방법 하나가 네 경우를 모두 덮는다. M5z 의 마무리(토큰 폐기), `rcm token revoke`(F32), 교체 연결(`connected_at` 이 바뀜), 재시작 중의 폐기(기동 뒤 첫 차례)다.

`device_ssh` 가 꺼지면 모든 항목과 Include 묶음을 지운다. 항목이 하나라도 있으면 Include 묶음이 있도록 맞춘다. M9 로 옮겨진 `data_dir` 도 첫 차례에 묶음이 생긴다.

지우는 때는 토큰이 폐기된 다음 차례다. 길어야 5초에 한 차례의 일이 더해진 시간이다. 「삭제 중」 동안은 남긴다. 까닭은 §1.4 의 Q8 에 있다.

서브는 두 곳에서 자기 줄을 지운다. 하나는 `rcm leave` 의 로컬 정리다. 다른 하나는 짝지은 워커가 검증된 401 을 받는 `_pair_terminal`(F22)이고 종료하기 전에 지운다. 관리자가 기기를 지운 경우가 여기에 든다. 지우는 줄은 `state.json` 의 `line` 과 바이트가 같은 것뿐이다.

서브의 호스트 키가 바뀌는 경우도 있다. OS 를 다시 설치하거나 sshd 키를 다시 만들 때다. 워커는 기동할 때 지금 호스트 키와 `state.json` 의 `host_keys` 를 견준다. 다르면 동의가 기록된 경우(`consented: true`)에만 `POST /worker/ssh` 를 한 번 다시 보낸다. 그러면 메인의 known_hosts 가 새 키로 바뀐다(LV65).

### 4.10 상태를 보이는 곳(결정 620)

`rcm doctor` 에 `ssh` 행이 새로 생긴다. 서브에서는 아래 가운데 하나를 적는다.

- `ok — <server> can open a session as <user> (port N)`
- `skipped (no sshd on port 22: macOS — turn on System Settings › General › Sharing › Remote Login; Linux — sudo systemctl enable --now ssh)`
- `skipped (WSL)`
- `skipped (Windows)`
- `skipped (home_mismatch)`
- `skipped (no ssh-keygen)`
- `off (declined)`
- `—`: 짝짓지 않은 기계다.

메인에서는 `device_ssh` 가 꺼졌는지 켜졌는지, 기기 수, Include 묶음의 상태(`ok` · `home_mismatch` · `unsafe_path`)를 적는다.

위 상태의 수준은 모두 `info` 다. 이미 있는 수준이다(`core/doctor.py:534` `REQ_MARK` 의 `ok` · `fail` · `warn` · `info` · `unknown`). SSH 는 고를 수 있는 기능이라 종료 코드에 영향이 없다. 다만 `device_ssh = true` 인데 Include 묶음을 쓸 수 없으면 `warn` 이다. 이때도 종료 코드는 그대로다.

setup 의 마지막 줄도 같은 문구를 쓴다(LV58).

sshd 가 있는지는 다음과 같이 확인한다. `127.0.0.1:<port>` 에 TCP 로 연결하고 2초 안에 `SSH-2.0-` 으로 시작하는 줄이 오는지 본다. 오지 않으면 `no sshd` 다.

### 4.11 Q1 의 답이 다르면

| 답 | 더해지는 것 | 바뀌는 결정 |
|---|---|---|
| (나) 양쪽 | 서브가 자기 키를 만들어 메인 `authorized_keys` 에 넣는다(메인 계정 파일의 표식 줄). 메인의 호스트 키를 서브 known_hosts 로. 메인 sshd 가 있어야 한다. 서브 기계가 메인에서 셸을 얻는다 — 워커 토큰보다 큰 힘(F4 · F16) | 615 · 616 · 617 · 621(메인 `authorized_keys` 줄도 대조로 지움). PR3 · PR4 가 커진다. 새 plan-lead 라운드 |
| (다) rcm 이 SSH 로 비밀 파일을 보낸다 | `PLAN.md:41` · 결정 2 를 뒤집는다 | 이 명세 밖. 새 마일스톤 |
| SSH 안 함 | PR3 · PR4 빠짐 | 614~623 삭제 |

### 4.12 얼리는 계약(결정 624)

| 계약 | 바뀌는 것 |
|---|---|
| `/api/status` `schema_version` | 1 그대로. 키 없음 |
| `/api/health` | 그대로 |
| DB | v27 그대로. 열 · 표 없음. `server_state` 키도 새로 쓰지 않는다(M5z 의 `device_removal:<이름>` 만 그대로 쓰인다) |
| 워커 프로토콜 | 2 그대로. 새 라우트는 더하기만 하고 옛 워커는 부르지 않는다 |
| HTTP(새 라우트) | `GET /worker/device` · `POST /worker/leave {v, jobs}` · `POST /worker/ssh {v, user, port, host_keys, nonce, mac}` |
| 새 응답 키 · 코드 | `leave_mac` · `ssh_mac` · `public_key` · `options` · `aliases`. 400 `bad_ssh_offer` · 403 `pair_required` · 403 `ssh_offer_bad_mac` · 409 `device_ssh_off` · 503 `ssh_unavailable`. 재사용: `bad_device_request` · `device_changed` · `removed` · `removing` |
| 작업 필드 | `cancelled_by` 의 값에 기기 이름이 올 수 있다(뜻은 그대로) |
| CLI | 새 명령 `rcm leave` · 플래그 `--config` `--yes` `--local-only` `--json` · 종료 0/1/2/3(§4.2). `rcm setup` 플래그 `--ssh` `--no-ssh` `--ssh-port` `--ssh-authorized-keys`. `rcm doctor` 의 `ssh` 행 |
| 설정 키 | `[server] device_ssh`(bool, 기본 false) |
| 파일 | 메인 `<data_dir>/ssh/*`, 메인 계정 `~/.ssh/config` 의 표식 묶음, 서브 `<워커 data_path>/left.json` · `ssh/state.json`, 서브 `authorized_keys` 의 표식 줄 |

## 5. 작업 분할과 병렬

PR0 은 이 명세 PR 이다. PR0 은 `PLAN.md` 의 아래 줄을 고친다.

| # | 파일:줄 | 지금 | 바꿀 것 |
|---|---|---|---|
| E1 | `PLAN.md:1` · 머리 인용(`:20` 다음) | 「(v2.19, 2026-12-03)」 | 머지 순서로 다음 판 · 날짜, 머리 인용에 M10 한 줄(명세 `docs/m10-workplan.md` · 결정 600~625 · DB v27 그대로) |
| E2 | `PLAN.md:648`(M5z 줄) 다음 | 없음 | 「M10 — 서브 쪽 끊기 · SSH 자동 연결(계획 2026-12-03, 명세 `docs/m10-workplan.md` · 결정 600~625)」 한 줄 |
| E3 | `PLAN.md:772` 결정 번호 안내 | 「… 옛 번호는 다시 쓰지 않는다.」 | 그 앞에 「600~625 는 M10 명세 `docs/m10-workplan.md` §11 에 있다.」 |
| E4 | `PLAN.md:40` | 「세션 쪽은 SSH·rsync 데몬 같은 두 번째 접속 경로를 요구하지 않는다. …」 | 끝에 「짝지은 워커에 사람이 쓰는 SSH 접속을 동의를 받아 준비할 수는 있다(M10, 결정 614) — rcm 의 전달 경로는 아니다.」 |

M7 · M8 · M9 · M11 · M12 명세도 같은 날 `PLAN.md` 의 E1~E3 줄을 고친다. 나중에 머지되는 쪽이 dev 를 받아 양쪽 줄을 모두 남기고 제목에는 큰 판 번호를 적는다. M5z §5 와 같은 규칙이다(`docs/m5z-workplan.md:528`).

「서버 API」 표(`PLAN.md:257` 부터)의 새 행은 라우트를 만드는 PR1 과 PR3 이 넣는다. 「CLI」 표(`PLAN.md:467` 부터)의 `rcm leave` 행은 PR2 가 넣는다. 「설정」 절의 `device_ssh` 는 PR3 이 넣는다.

구현은 PR 넷으로 나눈다. 레인 칸에는 추천과 그 이유를 적었다. 넷 다 `full` 이 추천이고 오너의 답이 필요하다(⛔ 레인, 결정 625).

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 함께 도는 PR | owns | shared | 머지 순서 | lane(추천 · 이유) |
|---|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m10-leave-and-auto-ssh-workplan`(이 PR) | 이 명세 + E1~E4 | — | 0 | — | `docs/m10-workplan.md` | `PLAN.md` | 1 | — (명세 PR) |
| PR1 | `feat/worker-leave-routes` | `GET /worker/device` · `POST /worker/leave` · `leave_mac`, PLAN API 두 행 | PR0 머지 · **M5z PR1 머지** | 1 | PR3 · (PR2 는 대체 서버로) | `src/remote_ci_monitor/leave.py`(새), `tests/test_worker_leave_m10.py`(새) | `server.py`(`_worker_route` 안, 인증 줄 바로 뒤 블록 하나), `core/pairing.py`(라벨 하나 · 함수 하나 더하기), `store.py`(M5z 의 `begin_device_removal` 이 `by` 를 받지 않을 때만 인자 하나), `PLAN.md`(API 두 행), `CHANGELOG.md`, `scripts/mutcheck.py` | 2 | full — 보안(토큰 · 인증 · 위조 응답)과 동시성(claim · janitor · 삭제 마무리) |
| PR2 | `feat/cli-leave-command` | `rcm leave`, 로컬 정리 · `left.json`, Python 워커의 표식 검사, 문서(명령 · 사용 · 운영) | PR0 머지(대체 서버로 짓는다). 머지는 PR1 뒤 | 1 | PR1 · PR3 | `src/remote_ci_monitor/leave_cli.py`(새), `tests/test_leave_cli_m10.py`(새), `tests/test_e2e_leave_m10.py`(새), `tests/test_docs_m10_leave.py`(새), `docs/commands.md`, `docs/commands.ko.md` | `cli.py`(파서 하나 · `cmd_worker` 앞머리 검사 한 블록), `remote_worker.py`(heartbeat 고리의 표식 검사 한 블록), `docs/usage.md`, `docs/usage.ko.md`, `docs/operating.md`(「A worker leaves」 절), `PLAN.md`(CLI 한 행), `CHANGELOG.md`, `scripts/mutcheck.py` | 3 | full — 신호 · 재시작(Ctrl-C 떼어 놓기 · 서버 재시작 중 기다림 · 워커 끝내기)과 보안(로컬 비밀 · 위조 응답) |
| PR3 | `feat/device-ssh-coordinator-keys` | `[server] device_ssh`, `POST /worker/ssh`, 기기별 키 · managed config · known_hosts · Include 묶음, janitor 대조, 메인 `rcm doctor` 행, 문서(설정 · 운영) | PR0 머지 | 1 | PR1 · PR2 | `src/remote_ci_monitor/device_ssh.py`(새), `src/remote_ci_monitor/core/sshfiles.py`(새, 순수: 묶음 · 줄 넣기 빼기, 꼴 검사, 별칭 충돌), `tests/test_device_ssh_m10.py`(새), `tests/test_sshfiles_m10.py`(새), `tests/test_docs_m10_ssh.py`(새), `docs/configuration.md` | `server.py`(`_worker_route` 안 `_WORKER_JOB_RE` 바로 앞 블록 하나 · `_janitor_loop` 블록 하나), `remote_workers.py`(`note_register_addr` 끝의 훅 한 줄), `config.py`(`ServerSection.device_ssh`), `core/pairing.py`(라벨 둘), `templates/server.toml` · `examples/server.toml`(한 줄, 두 파일 바이트 같게), `doctor.py`(메인 행), `docs/operating.md`(「SSH to workers」 절), `PLAN.md`(API 한 행 · 설정 한 줄), `CHANGELOG.md`, `scripts/mutcheck.py` | PR1 과 아무 순서 | full — 보안(키 · 사용자 파일 · 인증)과 전송 형식(새 워커 라우트) |
| PR4 | `feat/device-ssh-on-pairing` | setup 의 동의 · 교환 · `authorized_keys` 줄, 워커 기동의 다시 제안, 검증된 401 · `rcm leave` 의 줄 지우기, 서브 `rcm doctor` 행, 실기 하네스, 사용 문서 | PR0 머지(대체 서버로). 머지는 PR2 · PR3 뒤 | 2 | — | `src/remote_ci_monitor/ssh_offer.py`(새), `tests/test_ssh_offer_m10.py`(새), `scripts/acceptance/m10_ssh_live.sh`(새) | `setup.py`(짝짓기 끝 한 단계 · 플래그 넷), `remote_worker.py`(`_pair_terminal` 앞 훅 · 기동 다시 제안), `leave_cli.py`(PR2 의 로컬 정리 훅 한 줄), `doctor.py`(서브 행), `docs/usage.md`, `docs/usage.ko.md`, `docs/operating.md`, `tests/test_docs_m10_ssh.py`(더하기만), `CHANGELOG.md`, `scripts/mutcheck.py` | 4 | full — 보안(사용자 `authorized_keys` · 위조 키 · 동의)과 재시작(검증된 401 의 끝내기) |
| 릴리스 | — | 버전은 메인 세션 → dev → main(§8) → 태그. 운영 반영 · 운영 `device_ssh` 켜기는 오너 | PR1~PR4 머지 | — | — | — | — | 5 | — |

머지 순서는 다음과 같다. PR0 이 먼저다. M5z PR1 이 dev 에 들어온 뒤 PR1 을 머지하고 그다음이 PR2 다. PR3 은 PR0 뒤 아무 때나 머지할 수 있고 PR1 과는 순서가 없다. PR4 는 PR2 와 PR3 뒤다. 릴리스가 마지막이다.

여러 PR 이 함께 고치는 파일은 아래와 같다.

| 파일 | PR1 | PR2 | PR3 | PR4 | 규칙 |
|---|---|---|---|---|---|
| `server.py` | `_worker_route`(`:6613`) 인증 줄(`:6615`) 바로 뒤 블록 | — | `_worker_route` 의 `_WORKER_JOB_RE` 줄(`:6644`) 바로 앞 블록 · `_janitor_loop`(`:883`) 끝 블록(M5z 의 블록 뒤) | — | 서로 다른 덩어리. 나중 PR 이 dev 를 받는다 |
| `remote_worker.py` | — | heartbeat 고리의 표식 검사 | — | `_pair_terminal`(`:1876`) 앞 훅 · 기동 다시 제안 | 다른 함수. PR2 먼저 |
| `core/pairing.py` | `LABEL_LEAVE` · `leave_mac()` | — | `rcm-ssh-offer-v1` · `rcm-ssh-accept-v1` 라벨 · 함수 | — | 더하기만 |
| `doctor.py` | — | — | 메인 `ssh` 행 | 서브 `ssh` 행 | 같은 행 이름, 다른 역할 분기. PR3 먼저 |
| `leave_cli.py` | — | 만든다 | — | 정리 훅 한 줄 | PR2 먼저 |
| `docs/operating.md` · `docs/usage*.md` | — | 「A worker leaves」 | 「SSH to workers」(운영) | 「SSH to workers」(사용) | 절이 다르다 |
| `PLAN.md` · `CHANGELOG.md` · `scripts/mutcheck.py` | 더하기 | 더하기 | 더하기 | 더하기 | registry · add-only. M5z §5 의 부딪침 규칙(`docs/m5z-workplan.md:530-536`) 그대로 |

다른 묶음과 함께 고치는 파일도 있다. `setup.py` 는 M8 이 setup 순서와 서비스 등록을 바꾼다. PR4 와 M8 가운데 나중에 머지되는 쪽이 dev 를 받는다. `server.py` 의 `_janitor_loop` 에서는 M5z PR1 의 `tick_device_removals` 블록 뒤에 PR3 의 블록을 둔다. `remote_worker.py` 는 M8 과 M9 가 따라가기와 주소 변경을 고친다. 이 파일들은 M8 · M9 명세의 §5 와 맞춰야 한다(questions E3).

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 1판 · `tools/scenario_trace.py docs/m10-workplan.md` | PR0 | — | [ ] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 반영 | PR0 | 0 | [ ] |
| 2 | 결정 페이지: Q1 · Q2 · Q3 · Q5 · Q6 · 레인 → §11 | PR0 | 1 | [ ] |
| 3 | 마지막 라운드 · 머지(E1~E4 같은 커밋) | PR0 | 1 · 2 | [ ] |
| 4 | PR1 시험 먼저(LV1~LV11) · 구현 · 변이 · PLAN API 두 행 · CHANGELOG | PR1 | 3 · M5z PR1 머지 | [ ] |
| 5 | PR3 시험 먼저(LV39~LV55 · LV69) · 구현 · 변이 · 설정 · 운영 문서 · PLAN 한 행 · CHANGELOG | PR3 | 3 | [ ] |
| 6 | PR2 시험 먼저(LV12~LV38, 대체 서버) · 구현 · 변이 · 명령 · 사용 · 운영 문서 · PLAN CLI 행 · CHANGELOG | PR2 | 3 | [ ] |
| 7 | PR2 live lane LV22 · LV23 (dev 에 PR1 이 들어온 뒤) | PR2 | 4 · 6 | [ ] |
| 8 | PR1 · PR3 머지(아무 순서) | PR1 · PR3 | 4 · 5 | [ ] |
| 9 | PR2 머지 | PR2 | 7 · 8 | [ ] |
| 10 | PR4 시험 먼저(LV56~LV65 · LV70 · LV71) · 구현 · 변이 · 사용 문서 · CHANGELOG | PR4 | 3 | [ ] |
| 11 | PR4 실기 LV66~LV68(테스트 sshd · 높은 포트 · HOME 샌드박스) · 머지 | PR4 | 9 · 10 | [ ] |
| 12 | 릴리스 여부(메인 세션) · dev→main 개인정보 점검(§8) · 태그 | 릴리스 | 9 · 11 | [ ] |
| 13 | 운영 반영 · 운영 `device_ssh` 켜기(오너, 큐가 빌 때) | — | 12 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 시나리오 작성자가 쓴 표(`P1-1-scenarios.md`, LV1~LV30)를 바탕으로 만들었다. 한 줄에 관찰 하나가 되도록 나누고 번호를 다시 매겼다. 입력만 바꿔 같은 관찰을 보는 줄은 한 줄로 둔다. M5z 의 관례다. 그 줄의 시험은 적힌 입력을 모두 단언해야 그 줄을 덮은 것이다. 옛 번호와 새 번호의 대응, 뺀 행은 §12 에 있다.

워커의 이름은 `build-01` · `build-02`, client 의 이름은 `mbp`, 풀의 이름은 `linux` 다. H 는 heartbeat 주기이고 기본 5초다. 「어디서」 칸의 「단위」는 가짜 시계, 가짜 서버, 주입한 경로를 쓰는 시험이다. 「e2e」는 실제 서버와 워커 프로세스를 띄우는 시험이다. `(live)` 는 실기로 증명하는 행이다.

SSH 시험은 진짜 `~/.ssh` 에 닿지 않는다. 쓰는 쪽은 주입한 루트를 쓰고 읽는 쪽은 `ssh -F` 를 쓴다(F8). 키는 시험 안에서 `ssh-keygen` 으로 만든다. 키 글자는 커밋하지 않는다(gitleaks, §9 R9).

<!-- scenario-prefix: LV -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| LV1 | `build-01` 이 #N 을 돌리고 #M 이 `build-01` 을 지정해 대기한다. 그 토큰으로 `GET /worker/device` | 200 이고 `device.jobs` 의 번호가 [N], `device.targeted` 의 번호가 [M], `device` 의 키 집합이 M5z §4.2 의 줄과 같다 | 단위 | PR1 |
| LV2 | LV1 상태에서 `POST /worker/leave {"v": 1, "jobs": [N, M]}` | 202 `removing`, `cancelling` 이 [N], `cancelled` 가 [M] 이고 #M 의 요약이 `cancelled_before_start` | 단위 | PR1 |
| LV3 | LV2 뒤 워커가 #N 이 멈췄다고 보고하고 janitor 한 차례 | #N 은 `cancelled` 이고 `cancelled_by` 는 `build-01`, 토큰 `revoked_at` 이 차 있고 #N 의 `finished_at` 보다 이르지 않다 | 단위 | PR1 |
| LV4 | GET 과 POST 사이에 그 워커가 #K 를 claim 했고 요청의 `jobs` 에 #K 가 없다 | 409 `device_changed` 이고 `device.jobs` 에 K 가 있으며, #K 는 `running`, `revoked_at` 은 null, `device_removal:build-01` 행이 없다 | 단위 | PR1 |
| LV5 | 본문에 `name` 키가 있음 · `jobs` 없음 · `jobs: ["1"]` · `v: 2` | 넷 모두 400 `bad_device_request` 이고 작업 상태 · `revoked_at` · `server_state` 가 그대로다 | 단위 | PR1 |
| LV6 | `build-01` 이 보낸 `jobs` 에 `build-02` 가 돌리는 #X 가 들어 있다 | 호출 뒤 #X 의 상태와 `cancel` 이 호출 전과 같다 | 단위 | PR1 |
| LV7 | 두 라우트를 client 토큰 · 관리자 토큰 · `store-driver:` client 토큰으로 부른다 | 모두 403 이고 작업 · 토큰 · `server_state` 가 그대로다 | 단위 | PR1 |
| LV8 | 두 라우트를 토큰 없이, 본문 없음 · 엉터리 본문으로 부른다 | 401 이고 400 이 아니다. PLAN 표에 두 행을 넣은 뒤에도 `test_pi20_the_anonymous_writes_are_exactly_the_spec_table` 의 허용 집합이 그대로다 | 단위 | PR1 |
| LV9 | 짝지은 워커가 `X-RCM-Pair-Nonce` 를 싣고 200 · 202 · 409 를 받는다. 같은 요청을 nonce 없이도 보낸다 | nonce 가 있으면 세 응답 모두 `leave_mac` 이 K 와 (메서드, 경로, 상태, state 또는 code, nonce, 본문 sha256)로 맞고, nonce 가 없으면 `leave_mac` 키가 없다 | 단위 | PR1 |
| LV10 | 관리자가 같은 토큰의 삭제를 이미 시작했고(M5z) 워커가 끊기를 보낸다 | 202 이고 작업마다 취소 사건이 1건이다 | 단위 | PR1 |
| LV11 | 작업 · 지정 작업이 없는 워커가 `jobs: []` 로 끊는다 | 200 `removed` 이고 다음 heartbeat 는 `pair_reject_mac` 이 맞는 401 이다 | 단위 | PR1 |
| LV12 | TTY, `build-01` 이 #N(`gate`, 요청자 `mbp`)을 돌리는 중에 `rcm leave` | 질문 전에 stderr 에 `#N` · `gate` · `running` · `mbp` 가 나오고, 답하기 전 `POST /worker/leave` 는 0건이다 | 단위 | PR2 |
| LV13 | 줄에 `irreversible: true` 작업, `holds: [{job_id: 790}]`, `pool_waiting: 2`, `closes_in_seconds: 540` 이 있다 | 질문 앞 글에 그 작업의 「irreversible」 표시, `rcm release-hold 790`, 기다리는 2개는 취소하지 않는다는 말, 9분이 모두 있다 | 단위 | PR2 |
| LV14 | 질문에 `n` · 질문 중 Ctrl-C · TTY 가 아닌데 `--yes` 없음 | 셋 모두 종료 2 이고 `POST /worker/leave` 는 0건(TTY 아님은 요청 0건), #N 은 `running` 이다 | 단위 | PR2 |
| LV15 | LV14 의 세 경우 뒤 | `worker.toml` · `authorized_keys` 의 해시가 같고 `left.json` 이 없다 | 단위 | PR2 |
| LV16 | 서버가 409 `device_changed` 와 새 #M 이 든 줄로 답한다. TTY 와 `--yes` 둘 다 | TTY 는 #M 이 든 새 목록을 보이고 다시 묻되 두 번째 「y」 전까지 POST 가 1건이다. `--yes` 는 종료 1 이고 POST 가 1건이다 | 단위 | PR2 |
| LV17 | 작업도 지정 작업도 없는 워커에서 `rcm leave` | 질문 글에 작업 줄과 「cancel」 낱말이 없고 POST 본문의 `jobs` 가 `[]` 이다 | 단위 | PR2 |
| LV18 | `build-01` 에 도는 작업 셋 · 지정 대기 하나가 있고, `linux` 풀에 지정 없는 대기 작업 하나가 있다. `rcm leave --yes` | 출력에 보인 번호 집합 = POST 의 `jobs` = `cancelled` 로 끝난 집합이고, 지정 없는 대기 작업은 `queued` 그대로다 | e2e | PR2 |
| LV19 | 다른 세션이 `rcm wait --job N` 으로 기다리는 중에 `rcm leave --yes` 가 #N 을 취소한다 | 그 `rcm wait` 가 종료 2 로 끝난다 | e2e | PR2 |
| LV20 | LV18 의 끊기가 끝난다 | `rcm leave` 가 종료 0 이고 관리자의 `GET /api/devices` 에 `build-01` 줄이 없다 | e2e | PR2 |
| LV21 | 202 뒤 줄의 `closes_in_seconds` 가 줄어들다가 거절 MAC 이 맞는 401 이 온다 | 401 전에는 남은 시간을 찍고 종료하지 않으며 `left.json` 이 없다. 401 뒤에 `left.json`(`confirmed: true`)을 쓰고 종료 0 이다 | 단위 | PR2 |
| LV22 | 202 뒤 기다리는 `rcm leave` 에 SIGINT 를 보내고 다시 `rcm leave` 를 친다 | 첫 실행은 종료 3 이고 stderr 에 끊기가 메인에서 계속된다는 말이 있으며 `Traceback` 이 없다. 다시 친 실행은 끊기가 끝나면 종료 0 이고 작업마다 취소 사건이 1건이다 | live lane · SIGINT to the client's recorded pid (live) | PR2 |
| LV23 | 202 뒤 `rcm leave` 가 기다리는 동안 시험 서버를 SIGTERM 으로 멈추고 60초 안에 다시 띄운다 | `rcm leave` 가 종료 0 으로 끝나고 #N 은 `cancelled` 다(`failed` · `queued` 가 아니다) | live lane · stop and start the test server (live) | PR2 |
| LV24 | 기다림 중 서버 연결 실패가 60초 넘게 이어진다(가짜 시계) | 59초에는 아직 기다리고 61초에 종료 3 이며 `left.json` 이 없다 | 단위 | PR2 |
| LV25 | `rcm leave` 를 칠 때 서버가 닿지 않는다(`--local-only` 없음) | 종료 3 이고 토큰을 실은 요청이 0건이며 `worker.toml` · `authorized_keys` 해시가 같다 | 단위 | PR2 |
| LV26 | 서버가 닿지 않을 때 `rcm leave --local-only --yes` | 종료 0 이고 `left.json` 의 `confirmed` 가 false 이며 stderr 에 메인이 아직 이 기계를 목록에 둔다는 말이 있다 | 단위 | PR2 |
| LV27 | hello 가 답하는 서버에 `rcm leave --local-only --yes` | 종료 2 이고 `POST /worker/leave` 0건, `left.json` 이 없다 | 단위 | PR2 |
| LV28 | 짝지은 워커에 가짜 서버가 200 `removed` 를 `leave_mac` 없이 · 틀린 `leave_mac` 으로 답한다 | 둘 다 종료 3 이고 `left.json` 이 없으며 `authorized_keys` 해시가 같다 | 단위 | PR2 |
| LV29 | 관리자가 먼저 지워서 `GET /worker/device` 가 거절 MAC 이 맞는 401 을 준다 | 종료 0 이고 stderr 에 메인이 이미 이 기계를 지웠다는 말이 있으며 `left.json` 이 있다 | 단위 | PR2 |
| LV30 | 옛 메인이 `GET /worker/device` 에 `code` 없는 404 로 답한다 | 종료 1 이고 stderr 에 메인을 올리라는 말이 있으며 POST 0건, 로컬 파일 해시가 같다 | 단위 | PR2 |
| LV31 | 서버 설정만 있고 `worker.toml` 이 없는 기계에서 `rcm leave` | 종료 2 이고 `rcm.sqlite3` 의 바이트와 mtime 이 같다 | 단위 | PR2 |
| LV32 | LV20 처럼 끊기가 끝날 때 그 기계에 짝지은 Python 워커가 돌고 있다 | 워커 프로세스가 2H 안에 종료 0 으로 끝나고, 그 뒤 2H 동안 서버가 그 토큰의 요청을 0건 받는다 | e2e | PR2 |
| LV33 | 자기 토큰과 맞는 `left.json` 이 있을 때 Python 워커를 띄운다 | 종료 0 이고 HTTP 요청이 0건이다 | 단위 | PR2 |
| LV34 | `left.json` 은 옛 토큰의 것이고 `worker.toml` 에는 새 토큰이 있다 | 워커가 평소대로 등록한다 | 단위 | PR2 |
| LV35 | `--local-only` 를 마친 뒤 도는 Python 워커, 그 뒤 서버가 돌아온다 | 표식이 생긴 뒤 1H 안에 그 토큰의 claim · heartbeat 가 멈추고 서버가 돌아온 뒤에도 0건이다 | e2e | PR2 |
| LV36 | `worker.toml` 과 `client.toml`(같은 메인)이 있는 기계에서 `rcm leave --yes` | 워커 토큰만 폐기되고 client 토큰의 `GET /api/whoami` 는 200, 그 client 가 요청한 작업의 상태는 그대로다 | e2e | PR2 |
| LV37 | 서비스 관리자 대역이 rcm 워커 서비스 하나를 찾아 주는 기계에서 `rcm leave --yes` | 대역이 받은 launchctl · systemctl 호출이 0건이고 출력에 그 서비스 이름과 제거 명령이 있다 | 단위 | PR2 |
| LV38 | `rcm leave`(`--json` 포함)의 stdout · stderr 와 시험 서버 로그 | 토큰 값과 `pair_secret` 값을 문자열로 찾으면 0건이다 | 단위 | PR2 |
| LV39 | `device_ssh` 가 없거나 false 인 서버에 맞는 제안을 보낸다 | 409 `device_ssh_off` 이고 `<data_dir>/ssh/` 가 없다 | 단위 | PR3 |
| LV40 | 짝짓지 않은 워커 토큰으로 제안한다 | 403 `pair_required` 이고 아무 파일도 생기지 않는다 | 단위 | PR3 |
| LV41 | 제안의 `mac` 이 틀렸다 | 403 `ssh_offer_bad_mac` 이고 아무 파일도 생기지 않는다 | 단위 | PR3 |
| LV42 | 호스트 키에 줄바꿈 · `command="…"` 접두 · 키 둘 · 모르는 종류, user 에 공백, port 0 | 모두 400 `bad_ssh_offer` 이고 아무 파일도 생기지 않는다 | 단위 | PR3 |
| LV43 | 맞는 제안 | 200 이고 `public_key` 가 `ssh-ed25519` 한 줄이며 `ssh_mac` 이 K 로 맞고, `keys/build-01` 은 0600, `<data_dir>/ssh/` 는 0700 이다 | 단위 | PR3 |
| LV44 | LV43 뒤 `ssh -F <data_dir>/ssh/config -G build-01` | hostname 은 제안의 출발 주소, user · port 는 제안 값, identityfile 은 `keys/build-01`, hostkeyalias 는 `rcm-build-01`, stricthostkeychecking 은 true 다 | 단위 | PR3 |
| LV45 | LV43 뒤 `known_hosts` | 줄이 제안한 호스트 키와 같은 수이고 모두 `rcm-build-01` 별칭이며 다른 줄이 없다 | 단위 | PR3 |
| LV46 | `Path.home()` 과 passwd 홈이 같다(주입한 루트). 사용자 `~/.ssh/config` 가 이미 있다 | 파일 맨 위에 rcm 표식 묶음이 하나 있고 그 뒤 바이트가 전과 같다. 두 번째 제안은 파일을 바꾸지 않는다 | 단위 | PR3 |
| LV47 | `Path.home()` 과 passwd 홈이 다르다 | `~/.ssh` 아래에 파일이 생기지도 바뀌지도 않고 상태가 `home_mismatch` 다 | 단위 | PR3 |
| LV48 | 사용자 config 에 이미 `Host build-01` 이 있다 | managed 묶음은 `rcm-build-01` 만 쓰고, 사용자 config 로 `ssh -G build-01` 한 hostname 이 사용자 값이다 | 단위 | PR3 |
| LV49 | `~/.ssh/config` 가 dotfiles 폴더를 가리키는 심볼릭 링크다 | 넣은 뒤와 뺀 뒤 모두 링크이고, 대상의 바이트가 넣은 뒤에는 전 + 묶음, 뺀 뒤에는 전과 같다 | 단위 | PR3 |
| LV50 | 임시 파일을 쓴 뒤 이름을 바꾸기 전에 SIGKILL(주입) | `~/.ssh/config` 와 `<data_dir>/ssh/config` 의 바이트가 통째로 옛것이거나 통째로 새것이다 | 단위 | PR3 |
| LV51 | M5z 삭제 마무리 · `rcm token revoke` · 교체 연결로 `build-01` 의 토큰이 바뀐다(가짜 시계) | 폐기 전 차례에는 그대로이고 폐기 뒤 첫 차례가 끝나면 `keys/build-01`, 그 config 묶음, 그 known_hosts 줄이 없으며 `build-02` 항목의 바이트가 같다 | 단위 | PR3 |
| LV52 | `build-01` 이 다른 주소에서 다시 등록한다 | 그 등록 뒤 managed `HostName` 이 새 주소다 | 단위 | PR3 |
| LV53 | 교환 응답 · 서버 로그 · DB 사본 | 비밀키 파일의 base64 본문을 찾으면 0건이다 | 단위 | PR3 |
| LV54 | 서버가 꺼진 사이 `rcm token revoke build-01` 을 하고 서버를 다시 띄운다 | 기동 뒤 첫 차례가 끝나면 `build-01` 항목이 없다 | 단위 | PR3 |
| LV55 | `device_ssh` 를 false 로 바꾸고 서버를 다시 띄운다 | 첫 차례 뒤 모든 기기 항목과 `~/.ssh/config` 의 rcm 묶음이 없다 | 단위 | PR3 |
| LV56 | TTY 로 `rcm setup --pair` 하며 SSH 질문에 「y」, 22번 포트에 sshd 배너가 있다 | `authorized_keys` 에 `restrict,pty ssh-ed25519 … rcm-managed pair:<pair_id>` 한 줄이 생기고 나머지 바이트가 전과 같다 | 단위 | PR4 |
| LV57 | 질문에 「n」 · TTY 아님에 `--ssh` 없음 · `--no-ssh` | 셋 모두 짝짓기는 성공(`worker.toml` 이 쓰임)하고 `POST /worker/ssh` 0건, `authorized_keys` 해시가 같다 | 단위 | PR4 |
| LV58 | 포트에 sshd 가 없다(연결 거절) | 짝짓기는 성공하고 마지막 줄에 까닭과 이 OS 의 한 줄 명령이 있으며 `POST /worker/ssh` 0건이다 | 단위 | PR4 |
| LV59 | WSL · 네이티브 Windows | SSH 를 건너뛰고 까닭을 말하며 `POST /worker/ssh` 0건이다 | 단위 | PR4 |
| LV60 | 응답의 `ssh_mac` 이 없거나 틀렸다 | `authorized_keys` 해시가 같고 setup 은 SSH 가 준비되지 않았다고 말하며 종료는 짝짓기 성공과 같다 | 단위 | PR4 |
| LV61 | `authorized_keys` 의 마지막 줄에 줄바꿈이 없음 · 심볼릭 링크임 · 파일도 `~/.ssh` 도 없음 | 옛 바이트가 그대로이고 rcm 줄은 자기 줄에 있으며, 링크는 링크로 남고, 새로 만든 파일은 0600 · 폴더는 0700 이다 | 단위 | PR4 |
| LV62 | `rcm leave` 가 끝난다 | `authorized_keys` 의 바이트가 짝짓기 전과 같다 | 단위 | PR4 |
| LV63 | 짝지은 워커가 거절 MAC 이 맞는 401 을 받는다(관리자가 지움) | 워커가 종료 0 하기 전에 rcm 줄이 지워져 있다 | 단위 | PR4 |
| LV64 | 같은 이름으로 교체 연결을 두 번 더 한다 | 이 메인의 rcm 줄이 하나다 | 단위 | PR4 |
| LV65 | 서브의 호스트 키가 바뀐 뒤 워커를 다시 띄운다 | `POST /worker/ssh` 가 1건이고 메인 known_hosts 의 `rcm-build-01` 줄이 새 키뿐이다 | 단위 | PR4 |
| LV66 | 시험 서버(`device_ssh = true`)와 높은 포트의 시험 sshd 에 `rcm setup --pair --ssh --ssh-port <포트> --ssh-authorized-keys <샌드박스>` | `ssh -F <data_dir>/ssh/config -o BatchMode=yes build-01 true` 가 종료 0 이고 비밀번호 · 호스트 키 질문이 0번이다 (live) | 실기 · 시험 sshd · HOME 샌드박스 | PR4 |
| LV67 | 같은 주소 · 포트에서 다른 호스트 키의 시험 sshd 가 답한다 | `ssh … build-01 true` 가 종료 255(호스트 키 불일치)이고 질문이 없다 (live) | 실기 · 시험 sshd 둘 | PR4 |
| LV68 | LV66 뒤 관리자가 M5z 로 `build-01` 을 지우고 삭제가 끝난다 | 삭제가 끝난 뒤 첫 차례가 지나면 `ssh … build-01 true` 가 종료 255 다 (live) | 실기 · 시험 sshd | PR4 |
| LV69 | 메인의 `rcm doctor` 를 `device_ssh` 꺼짐 · 켜짐(기기 둘) · `home_mismatch` 로 | `ssh` 행이 차례로 꺼짐 · 켜짐과 기기 2 · Include 묶음 `home_mismatch` 를 말하고 종료 코드는 셋 모두 `ssh` 행 때문에 바뀌지 않는다 | 단위 | PR3 |
| LV70 | 서브의 `rcm doctor` 를 SSH 켬 · 거절함 · sshd 없음(macOS 대역 · Linux 대역)으로 | `ssh` 행이 차례로 `ok` · `off (declined)` · `skipped` 와 그 OS 의 한 줄 명령이다 | 단위 | PR4 |
| LV71 | setup · 워커 로그 · `rcm doctor --json` 출력 | 토큰 · `pair_secret` · 비밀키 본문을 문자열로 찾으면 0건이다 | 단위 | PR4 |

Excluded (rare): `authorized_keys` 를 쓰는 중 디스크가 차고 같은 순간 메인이 재시작한다 · ① · `git log --grep=authorized_keys` · CHANGELOG · `docs/acceptance/reports/` 0건. 쓰기 중단은 LV50 이 따로 잠근다.

Excluded (rare): OpenSSH 가 `Include` · `restrict` 를 ssh_config(5) · sshd(8) 와 다르게 해석한다 · ③ · 같은 검색 0건. 이 Mac 의 10.5p1 에서 `Include` 는 잼(F10 · F11). `restrict` 는 실기 LV66 이 본다.

Excluded (rare): 끊기 확정과 같은 순간 같은 이름으로 교체 연결 · ② · M5z 의 `connected_at` 대조(DV112~DV115)가 잠근다.

Excluded (rare): 한 기계에서 두 터미널이 동시에 `rcm leave` · ② · 서버의 202 반복(M5z §4.3 3)이 같은 결과를 내고 되돌릴 수 있다.

Live lane: PR2 둘(LV22 · LV23). PR4 의 LV66~LV68 은 live lane 수단 표에 없는 시험 sshd 가 있어야 하므로 lane 이 아니라 P4 실기다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

변이 이름은 `git grep` 으로 기존 1464개와 겹치지 않는 것을 확인했다. 기존의 `leave-binding-removed` 와 `left-*` 와도 다르다.

| 이름 | 바꾸는 것 | 빨개질 행 | PR |
|---|---|---|---|
| `worker-leave-takes-other-jobs` | 끊기가 본문의 모든 번호를 취소한다 | LV6 | PR1 |
| `worker-leave-ignores-unshown-job` | 보이지 않은 작업 검사를 뺀다 | LV4 | PR1 |
| `worker-leave-body-before-auth` | 본문을 인증보다 먼저 본다 | LV8 | PR1 |
| `worker-leave-any-token-kind` | 워커 토큰 검사를 뺀다 | LV7 | PR1 |
| `worker-leave-mac-without-state` | `leave_mac` 에서 state 칸을 뺀다 | LV9 | PR1 |
| `leave-cleans-on-unproven-200` | MAC 없는 200 에도 로컬 정리를 한다 | LV28 | PR2 |
| `leave-unknown-as-failure` | 닿지 않음을 종료 1 로 낸다 | LV25 | PR2 |
| `leave-asks-without-tty` | TTY 검사를 뺀다 | LV14 | PR2 |
| `leave-resends-after-change` | 409 뒤 저절로 다시 보낸다 | LV16 | PR2 |
| `leave-marker-before-removal` | 202 에서 표식을 쓴다 | LV21 | PR2 |
| `leave-local-only-while-reachable` | `--local-only` 를 메인이 답해도 받는다 | LV27 | PR2 |
| `worker-ignores-leave-marker` | 기동 표식 검사를 뺀다 | LV33 | PR2 |
| `worker-leave-marker-any-token` | 표식의 토큰 sha256 비교를 뺀다 | LV34 | PR2 |
| `leave-revokes-client-too` | client 토큰도 폐기한다 | LV36 | PR2 |
| `device-ssh-ignores-switch` | `device_ssh` 검사를 뺀다 | LV39 | PR3 |
| `device-ssh-unpaired-accepted` | `pair_id` 검사를 뺀다 | LV40 | PR3 |
| `device-ssh-offer-mac-skipped` | 제안 MAC 검사를 뺀다 | LV41 | PR3 |
| `device-ssh-key-options-accepted` | 호스트 키 꼴 검사를 느슨하게(앞 옵션 허용) | LV42 | PR3 |
| `device-ssh-writes-foreign-home` | 홈 비교를 뺀다 | LV47 | PR3 |
| `device-ssh-shadows-user-alias` | 별칭 충돌 검사를 뺀다 | LV48 | PR3 |
| `device-ssh-writes-in-place` | 임시 파일 + 이름 바꾸기 대신 제자리 쓰기 | LV50 | PR3 |
| `device-ssh-keeps-revoked` | 대조가 `revoked_at` 을 보지 않는다 | LV51 | PR3 |
| `device-ssh-reconcile-wipes-all` | 대조가 맞는 기기 항목까지 지운다 | LV51 | PR3 |
| `ssh-offer-without-consent` | 비대화형에서 `--ssh` 없이 켠다 | LV57 | PR4 |
| `ssh-offer-trusts-unsigned-key` | `ssh_mac` 검사를 뺀다 | LV60 | PR4 |
| `ssh-offer-joins-last-line` | 줄바꿈 없는 마지막 줄 처리를 뺀다 | LV61 | PR4 |
| `ssh-line-kept-after-leave` | 끊기 정리에서 줄 지우기를 뺀다 | LV62 | PR4 |
| `ssh-line-kept-after-revoked` | `_pair_terminal` 훅을 뺀다 | LV63 | PR4 |

### 7.3 고치지 않고 초록이어야 하는 기존 시험

아래 시험은 고치지 않은 채로 통과해야 한다.

- `tests/test_pairing_server.py:1550` 의 `test_pi20_the_anonymous_writes_are_exactly_the_spec_table`. PLAN 표에 새 `/worker/*` 행 셋이 들어가면 이 시험이 그 셋도 토큰 없이 두드린다. 그래도 답은 401 이다(F17). 허용 집합(`:1535-1546`)은 그대로다(LV8).
- M5z PR1 의 DV 시험 전부. 이 계획은 저장소 함수를 바꾸지 않는다. `by` 인자를 더하더라도 기본값이 오늘의 동작이다.
- 검증된 401, 문장 J6, 끝내기를 보는 M5t-c 의 시험. PR4 는 `_pair_terminal` 에 줄 지우기를 더할 뿐이고 종료 0 과 상태 파일 쓰기는 그대로다.
- `tests/test_examples.py` 에서 템플릿과 예시의 바이트가 같은지 보는 시험. PR3 이 두 파일에 같은 줄을 넣는다.
- 설정의 모르는 키를 거절하는 시험. `device_ssh` 는 `ServerSection` 의 알려진 키가 된다.

문서를 읽는 새 시험은 이름이 `tests/test_docs_m10_*.py` 라서 `tests/doc_readers.txt` 에 적지 않아도 된다(AGENTS 「What `rcm/ci` runs」).

## 8. 개인정보 점검

이 마일스톤은 main 릴리스로 끝난다. 다른 레포에서 가져온 내용은 없다.

- 이 명세와 시험, 문서에는 `build-01` · `build-02` · `mbp` · `linux` · `coordinator` 라는 이름만 쓴다. 운영의 기기 이름, 주소, 계정 이름, 프리셋 이름은 쓰지 않는다.
- 문서 예시의 공개키와 지문은 `ssh-ed25519 AAAA…` 처럼 잘린 자리표시로 쓴다. 진짜 키 글자는 커밋하지 않는다. gitleaks 는 커밋 이력을 훑는다(AGENTS 의 함정).
- 실기(LV66~LV68) 보고서에는 시험 계정의 사용자 이름과 홈 경로가 나올 수 있다. 보고서에서 가린다.
- dev 에서 main 으로 가는 PR 을 열기 전의 점검은 메인 세션의 절차대로 한다. 레포 밖 패턴 파일, 비밀 검사, 커밋 이메일을 본다.

## 9. 위험

| # | 위험 | 막는 것 |
|---|---|---|
| R1 | 시험 · 실기가 이 Mac(운영 빌드 머신)의 진짜 `~/.ssh/config` · `authorized_keys` 를 고친다 | 홈 비교(결정 622, LV47): `HOME` 을 바꾼 시험은 쓰지 않는다. 쓰기 시험은 주입한 루트, 읽기는 `ssh -F`(F8). 실기 하네스는 HOME 샌드박스와 `--ssh-authorized-keys <샌드박스>` 만 쓴다(LV66). 워크트리에서 진짜 HOME 으로 띄운 개발 서버가 `device_ssh = true` 면 진짜 `~/.ssh/config` 에 그 `data_dir` 의 묶음이 생길 수 있다 — 없는 `data_dir` 의 Include 는 무해하고(F11) `device_ssh` 를 끄면 지워진다(LV55). 문서에 적는다 |
| R2 | 위장 메인이 자기 공개키를 서브 `authorized_keys` 에 넣는다 | 응답 `ssh_mac`(K) 검증 뒤에만 쓴다(LV60). 짝짓지 않은 기계는 SSH 를 받지 않는다(LV40) |
| R3 | 위장 서브 · LAN 위장자가 메인 known_hosts 에 가짜 호스트 키를 넣는다 | 제안 `mac`(K)(LV41). 서버는 `ssh-keyscan` 을 하지 않는다(결정 404). 첫 접속 「yes」 없음 · `StrictHostKeyChecking yes`(LV67) |
| R4 | 사용자의 `~/.ssh/config` · `authorized_keys` 를 망가뜨려 사람이 자기 기계에 못 들어간다 | 표식 묶음 · 줄만, 원자적 쓰기, 링크 유지, 마지막 줄 처리(LV46 · LV49 · LV50 · LV61). 별칭 충돌 때 사용자 설정을 이기지 않는다(LV48) |
| R5 | 지운 기기에 메인이 계속 들어갈 수 있다 | 기기별 키, 폐기 뒤 첫 차례에 메인 쪽 키 파일 삭제(LV51 · LV68). 서브가 꺼져 있어도 메인 쪽만으로 끝난다 |
| R6 | 끊은 서브의 서비스가 0 아닌 종료로 다시 뜨는 고리 | 설정을 지우지 않고 표식으로 기동 종료 0(F23 · LV33) |
| R7 | 위조된 「끊김 완료」에 서브가 로컬을 지워 메인에는 살아 있는 토큰이 남는다 | `leave_mac` · 거절 MAC 이 맞을 때만 정리(LV28 · LV29) |
| R8 | 메인이 꺼진 사이 로컬만 끊은 뒤 메인이 돌아오자 그 워커가 다시 작업을 받는다 | 도는 워커가 표식을 heartbeat 고리에서 본다(LV35) |
| R9 | 시험 픽스처의 키 글자가 gitleaks 에 걸리고 이력에 남는다 | 시험 안에서 `ssh-keygen` 으로 만든다. 키 글자를 커밋하지 않는다(§8) |
| R10 | 짝짓지 않은 Rust 워커는 끊은 뒤에도 401 을 받으며 다시 시도한다 | 고치지 않는다(§2). `rcm leave` 출력이 서비스 제거 명령을 보인다(LV37). M5z F44 와 같은 한계 |
| R11 | 운영자가 서버를 올리기 전에 템플릿의 `device_ssh` 를 넣으면 옛 서버가 설정을 거절한다 | CHANGELOG · `docs/configuration.md` 에 「서버를 먼저 올린다」(F33) |
| R12 | M8(setup · 서비스) · M5z PR1(janitor) 과 같은 파일에서 부딪친다 | §5 의 구역과 순서. 나중 PR 이 dev 를 받는다 |
| R13 | 메인 교체(M9) 뒤 옛 메인에 기기별 비밀키 사본이 남는다 | M9 이 `data_dir` 를 옮길 때 옛 자리의 `ssh/` 를 지우게 한다(questions E3). 새 메인은 대조가 Include 를 맞춘다 |
| R14 | 서버를 전용 OS 사용자로 돌리면 사람의 계정에는 `ssh build-01` 이 안 된다 | 문서에 「그 계정으로」라고 적는다. `ssh -F <data_dir>/ssh/config build-01` 로도 된다 |

## 10. 요청서에 돌려줄 것

돌려줄 것은 없다. 이 요청은 오너의 말이다.

## 11. 결정 표

「오너 확인」 칸의 ⛔ 는 오너가 답해야 머지할 수 있는 결정이다. 답은 결정 페이지로 받는다. 「추천」은 이 명세가 머지되면 승인되는 결정이다. 오너가 이미 정한 것은 M5z 의 결정(503 · 506 · 512)이고 이 표는 그 번호를 그대로 가리킨다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 600 | 범위 | M10 = 요구 7 · 9. 요구 8 의 메인 쪽은 M5z. 웹 단추는 M12, 서비스 해제는 M8, 메인 교체의 키는 M9 | 추천 | — |
| 601 | 서브의 입구 | `GET /worker/device` · `POST /worker/leave`. 워커 토큰만, 이름은 토큰에서. 줄 모양은 M5z §4.2. 버린 안: `/api/devices/leave` 에 워커 토큰 · 본문의 이름 · 미리보기 모드 · 즉시 폐기 | 추천 | — |
| 602 | M5z 「CLI 명령을 더하지 않는다」와의 관계 | M5z 의 범위 문장으로 본다. M10 이 요구 9 로 `rcm leave` 를 더한다. M5z 의 명령 · 출력은 그대로 | 추천 | 앞 명세의 「하지 않는 것」을 이 명세가 더함 |
| 603 | 끊기의 의미 | M5z 의 `begin_device_removal` 을 `by` = 기기 이름으로 부른다. 409 · 202 · 200 · 되돌릴 수 없음 · 끊김 유예 기다림은 M5z 그대로 | 확정(취소 뒤 삭제 · 되돌릴 수 없음: 요구 9, M5z 말 3 · 4) · 추천(모양) | — |
| 604 | 응답의 증명 | 짝지은 토큰이 nonce 를 보내면 200 · 202 · 409 에 `leave_mac`. 로컬 정리는 맞는 `leave_mac` 의 200 이나 거절 MAC 이 맞는 401 뒤에만 | 추천 | — |
| 605 | `rcm leave` 와 종료 코드 | §4.2 의 흐름. 0 끊음 · 1 거절됨 · 2 사용법 · 안 물음 · 「아니오」 · 3 모름. `--json` 의 state 는 `removed` 등, `left` 키 없음. 버린 안: 그만두기 0(작성자 추천) · 409 자동 재전송 | 추천 | — |
| 606 | 기다림 | 202 뒤 5초마다 줄을 읽고 남은 시간을 그린다. 끝은 401. 60초 넘는 연결 실패 · Ctrl-C 는 3(`rcm wait` 와 같음). 버린 안: `--no-wait` | 추천 | — |
| 607 | 메인이 꺼져 있을 때 | 기본 거절(3). `--local-only` 는 메인이 답하지 않을 때만, 표식 `confirmed: false`. 메인에 자동 통지 없음 | ⛔ Q2 | 요구 9 「서브워커에서도 삭제하면」을 메인이 꺼져 있을 때는 거절로 좁힌다(기본안) |
| 608 | 끊은 뒤 남는 것 | §4.4 표: `worker.toml` · 데이터 · 캐시 · 서비스 파일은 그대로, 표식 파일을 쓰고, 서브 SSH 줄은 지운다. 서비스 관리자 호출 0 | ⛔ Q3 | — |
| 609 | 표식을 지키는 워커 | Python 워커가 기동(따라가기 앞)과 heartbeat 고리에서 표식과 토큰 sha256 을 견주고 맞으면 종료 0. Rust 워커는 그대로 | 추천 | — |
| 610 | 메인 기계에서의 `rcm leave` | `worker.toml` 이 없으면 종료 2. 서버 DB 를 열지 않는다 | 추천 | — |
| 611 | 같은 기계의 client 토큰 | 그대로 둔다. 출력이 그 이름과 관리자가 지우는 곳을 말한다 | 추천 | — |
| 612 | 끊은 이름 | M5z 509 그대로(폐기된 행이 쥔다. 다시 붙으려면 교체) | 추천 | — |
| 613 | 웹의 끊기 단추 | M10 은 API · CLI 만. 서브에서 여는 화면의 단추는 M12(브라우저는 기기 토큰이 없다) | 추천 | 요구 9 의 「서브워커에서」를 CLI 로 먼저 덮고 화면은 M12 로 미룬다 |
| 614 | 뒤집는 것의 범위 | 결정 2 · 404 · `PLAN.md:40` · `:41` · `:85` 는 지킨다(§1.3). 새것은 rcm 이 동의를 받아 `~/.ssh` 에 표식 묶음 · 줄을 쓰는 것. `PLAN.md:40` 에 단서(E4) | 추천(Q1 이 (다)면 `:41` · 결정 2 를 뒤집는 새 마일스톤) | in file 은 「결정 2 · 404 를 뒤집는다」고 했으나 기본안에서는 뒤집지 않는다 |
| 615 | SSH 의 쓰임과 방향 | (가) 메인 계정 → 서브. 사람 · 에이전트의 셸, `ssh <기기>`. rcm 은 SSH 로 보내지 않는다. 버린 안: (나) 양쪽 · (다) 비밀 파일 전달 · 역방향 통로 | ⛔ Q1 | 요구 7 「주고받을」을 한 방향 셸로 좁힌다(기본안) |
| 616 | 키의 힘 | `restrict,pty`. (가)에서 신뢰가 넓어지지 않음(F4) | 추천 | — |
| 617 | 메인의 파일 | 기기별 ed25519 키 · managed config · known_hosts · state 를 `<data_dir>/ssh/` 에. 계정 `~/.ssh/config` 맨 위에 `data_dir` 별 표식 Include 묶음. 사용자가 쓰는 별칭은 피하고 `rcm-<기기>` 만. 버린 안: 메인 키 하나 · 끝에 `Match all` | 추천 | — |
| 618 | 교환 | `POST /worker/ssh`. 양방향 K MAC, 짝지은 토큰만, 호스트 키는 서브가 보낸 것(서버는 `ssh-keyscan` 안 함), `HostName` 은 출발 주소 → 등록 주소. 버린 안: 짝짓기 교환에 싣기 · keyscan | 추천 | — |
| 619 | 동의와 켜기 | 서브: 짝짓는 setup 에서 한 번 묻고 거절해도 연결됨, 비대화형은 `--ssh` 일 때만. 메인: `[server] device_ssh`(코드 기본 false, 새 설치 템플릿 true) | ⛔ Q5 | 요구 7 「연결하는순간 연결이 되어서」에 동의 질문 한 번을 더한다 |
| 620 | sshd 없는 기계 · OS | 연결은 성공하고 SSH 만 건너뛰며 까닭과 OS 별 한 줄 명령을 setup 끝 줄 · `rcm doctor` 에 보인다. rcm 은 sshd 를 켜지 않는다. WSL · 네이티브 Windows 는 건너뜀 | ⛔ Q6 | 앞선 말 「손 단계 없음」(요약)과 달리 sshd 를 켜는 손 단계가 남을 수 있다 |
| 621 | 회수 | 메인: janitor 대조가 토큰이 폐기 · 교체되면 다음 차례에 키 · 묶음 · 줄을 지운다(「삭제 중」 동안은 남김). 서브: `rcm leave` · 검증된 401 에서 자기 줄을 지운다. 호스트 키가 바뀌면 워커 기동이 다시 제안 | 추천 | — |
| 622 | 파일 안전 | 표식만 더하고 뺌 · 원자적 · 링크 유지 · 모드 · 홈이 passwd 홈과 다르면 `~/.ssh` 에 쓰지 않음 · 위험한 경로는 그 단계만 건너뜀 | 추천 | — |
| 623 | 메인 교체(M9) | `<data_dir>/ssh/` 는 `data_dir` 와 함께 옮겨진다. 남은 Include 는 무해(F11). 옛 자리의 사본 삭제는 M9 이 정한다 | 추천 | — |
| 624 | 얼리는 계약 | §4.12. DB v27 · `schema_version` 1 · 워커 프로토콜 2 그대로 | 추천 | — |
| 625 | PR 분할 · 레인 | PR1 서버 끊기 · PR2 CLI 끊기 · PR3 메인 SSH · PR4 서브 SSH. 넷 다 full | ⛔ 레인 | — |

## 12. 격리 반박에서 바뀐 것

1판에는 반박 행이 없다. 아래 표는 시나리오 작성자의 표(`P1-1-scenarios.md`)에서 바뀐 것이다. 「작성자」 칸은 작성자의 번호이고 「이 표」 칸은 §7.1 의 번호다.

| 작성자 | 이 표 | 까닭 |
|---|---|---|
| LV1 | LV12 · LV18 · LV19 · LV20 | 관찰 하나씩으로 나눔 |
| LV2 | LV14 · LV15 | 서버 요청 수와 로컬 파일을 나눔. 「그만두기」 종료 코드는 2(결정 605) |
| LV3 | LV17 · LV18 | 0개 · 여러 개를 나눔 |
| LV4 | LV4(서버) · LV16(CLI) | 서버 판정과 CLI 다시 묻기를 나눔 |
| LV5 | LV37 로 바꿈 | M10 은 서비스 관리자를 부르지 않는다(결정 608). 「호출 순서」 대신 「호출 0」. 끝난 뒤의 고아 프로세스는 M5z 가 잠근다(작업이 닫힌 뒤 폐기) |
| LV6 | LV13 | 홀드 · irreversible 표시. 홀드가 남는 것은 M5z 510 · DV 행이 잠근다 |
| LV7 | 뺌 | 교체 연결 뒤 옛 작업이 `cancelled` 그대로 · 되돌리는 길 없음은 M5z(503 · DV43 등)가 잠근다. M10 은 같은 저장소 함수를 쓴다 |
| LV8 | LV23 으로 바꿈 | M5z 에서 `cancelling` 은 DB 에 남아 재시작 뒤 전해진다(F30) → 결과는 `cancelled`(`failed` · `queued` 아님). 작성자의 「`lost` 일 수 있음」은 워커가 유예 안에 못 돌아올 때이고 M5z 행이 잠근다 |
| LV9 | LV25 · LV26 · LV27 | Q2 기본안으로 채움 |
| LV10 | LV22 | live lane 유지 |
| LV11 | LV24 · LV25 · LV28 | 「응답을 못 받음」 = 3, 로컬 그대로 |
| LV12 | LV6 · LV7 · LV5 | 이름이 본문에 없으므로 「남의 이름」은 불가능. 남의 작업 번호(LV6), 다른 토큰 종류(LV7), `name` 키(LV5) |
| LV13 | LV8 | 그대로 |
| LV14 | LV28 | 그대로 |
| LV15 | LV31 | 메인 기계는 `worker.toml` 이 없으면 거절 |
| LV16 | LV38 · LV53 · LV71 | (가)에서는 메인이 기기별 비밀키를 쥔다 — 「서버는 공개키만」이 아니라 「비밀키는 파일에만, 응답 · 로그 · DB 에 없음」 |
| LV17 | LV32 | Python 워커만. Rust 는 고치지 않는다(§2 · R10) |
| LV18 | LV37 | 서비스 관리자 호출 0 |
| LV19 | LV15 · LV21 · LV26 · LV33 · LV62 | Q3 기본안으로 채움 |
| LV20 | LV30 | 그대로 |
| LV21 | 뺌 → M12 | 웹 화면은 M12(결정 613) |
| LV22 | LV66 | 그대로(접속 방향 (가)) |
| LV23 | LV57 | Q5 기본안으로 채움 |
| LV24 | LV67 · LV44 · LV45 | 호스트 키는 MAC 교환에서 |
| LV25 | LV43 | 키는 메인의 `<data_dir>/ssh/keys/` (가). 「다른 OS 사용자로 읽기」 실기는 뺌 — 모드 0600 · 폴더 0700 확인으로 충분 |
| LV26 | LV42 · LV60 | 서버로 오는 것은 호스트 키(LV42). 서브 `authorized_keys` 에 쓰는 줄은 MAC 검증(LV60) |
| LV27 | LV46 · LV48 · LV49 · LV50 · LV61 | 관찰 하나씩 |
| LV28 | LV51 · LV62 · LV63 · LV68 | 메인 쪽 · 서브 쪽 · 실기를 나눔 |
| LV29 | 뺌 → M9 | 결정 623. M9 명세가 정한다 |
| LV30 | LV58 · LV59 · LV70 | Q6 기본안. Windows 는 건너뜀이라 실기 행 없음 |
| 잘린 후보 「같은 이름 재연결 반복 → 한 줄」 | LV64 | 행으로 |
| 잘린 후보 「메인 주소가 바뀌어도 이름 접속」 | LV52 | 행으로(메인이 본 등록 주소) |
| 잘린 후보 「서버가 공개키를 DB 에 → DB 버전」 | 없음 | DB 를 쓰지 않는다(결정 624) |

## 13. 구현하며 바뀐 것 (Changed while implementing)

비워 둔다. 승인 뒤 메인 세션만 채운다.
