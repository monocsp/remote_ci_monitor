# M8 작업 명세: 한 번 설치

> 이 문서는 M8 의 작업 명세 2판(1판에 격리 반박 1라운드를 반영)이다. 오너에게 물을 것 여섯(Q1~Q6, Q5 는 레인)은 아직 답을 받지 않았다. §11 에서 ⛔ 로 적은 결정은 오너의 답을 기다린다. 「추천」이라고 적은 결정은 이 계획이 권하는 값이며 오너가 정한 것이 아니다.
>
> 출처는 2026-12-03 에 오너가 한 「rcm 1.0.0」 요청이다. 요구는 1번부터 14번까지 있다. 이 명세가 덮는 넷과 맺는 말을 글자 그대로 옮긴다.
>
> - 요구 1: 「이 rcm 프로젝트를 맥 리눅스 윈도우 범용으로 만들어서 전부 다 다운로드받아서 실행하면 될 수 있도록 한다」
> - 요구 5: 「메인워커와 서버워커는 플러그앤플레이처럼 같은망 컴퓨터가 rcm 에 연결하면, 메인워커를 찾거나 메인워커에서 서브워커를 찾을 수 있도록 한다 (메인워커에서는 새로고침 같은걸로 검색할 수 있도록 하고, 서브워커에서는 메인워커를 찾는건 보통 rcm 처음 설치할때이므로 그때 자동으로 검색하는 시스템을 만들도록 한다. 마치 아이폰이나 맥에서 처음 설정할때 와이파이 찾듯이 구성하면 될듯)」
> - 요구 10: 「플러터나 파이썬같은 설치가 만약 서브워커에 되어있지않다면, 서브워커에서는 설치 마지막에 이런것들을 설치해야한다 라는 목록들을 전달해주도록 한다 (메인워커와 버전이 맞아야함)」
> - 요구 11: 「메인워커의 버전이 올라가면 서브워커들은 그에 맞게 따라서 올라가게된다」
> - 맺는 말: 「이게 1.0.0으로 할 수 있도록 하려고 해」
>
> 메인 세션은 같은 날 1.0.0 을 여러 묶음으로 나눴다. 그 표에서 M8 「한 번 설치」가 덮는 요구는 「1 · 5(설치 중 메인 찾아 고르기) · 10 · 11 의 남은 것」이다.
>
> 시나리오 접두어는 `IN` 이다. `python3 tools/scenario_trace.py --prefix-usage IN` 은 이 접두어를 쓰는 시험이 없다고 답했다. 결정 번호는 550 부터 578 까지 쓰고 579 는 비워 둔다.
>
> 이번 요구는 앞선 결정 몇을 뒤집는다. 이 명세가 건드리는 것은 셋이다. 결정 241(setup 은 서비스를 등록하지 않는다), M5t §4.5 와 M5n §13(버전을 비교하지 않는다), M5w 의 「대화형 질문 문장은 바꾸지 않는다」다. 뒤집는 결정은 §11 의 행에 「뒤집음」으로 표시했다. 결정 2 · 404(요구 7)는 M10 의 일이고 M8 은 다루지 않는다. 이 명세는 결정 30(`PLAN.md:685`)을 「실행 중」 에만 해당한다고 읽어 설치 프로그램이 설치할 때 GitHub 에서 파일을 받게 한다. 이 읽기는 정해진 것이 아니어서 오너에게 묻는다(⛔ Q6, 결정 578).
>
> 기준 커밋은 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 이다. origin/dev 이고 이 워크트리의 HEAD 와 같다. 이 문서에 적은 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 `setup.py`, `core/setup.py` 처럼 적는다. M9 명세는 머지되지 않은 커밋 `e749d38e` 에서 `git show` 로 읽었다.
>
> 이 문서가 쓰는 이름은 아래와 같다. 오너의 말 「메인워커」는 코디네이터이고 「서브워커」는 그 코디네이터에 붙는 워커다. 옮겨 온 표는 둘을 「메인」, 「서브」로도 적는다. 표에서 「판」은 rcm 의 버전을 가리킨다. 문서의 판 번호(1판)와는 다른 말이다. 「설치 프로그램」은 스크립트 `rcm-install.sh` 와 그 스크립트가 부르는 `python -m remote_ci_monitor.install` 을 합쳐 부르는 이름이며 표에서는 「설치」로도 적는다. 「고르기 목록」은 `rcm setup` 이 같은 망에서 찾은 코디네이터를 번호로 보여 주고 사람이 고르게 하는 화면이다. TTY 는 사람이 앉아 입력하는 터미널이다.

## 0. 한 줄

이 계획은 macOS 와 Linux 에서 README 의 한 줄로 rcm 을 설치하고 코디네이터에 연결해 서비스가 도는 데까지 가게 한다.

**워커와 클라이언트 설치.** 사람은 README 에 있는 한 줄(`curl … rcm-install.sh | sh`)을 실행한다. 그 줄은 릴리스 태그 하나에 고정돼 있다. 설치 프로그램은 그 릴리스의 wheel 을 개인 임시 폴더에 받아 GitHub 가 알려 주는 sha256 지문(digest)과 견준다. 그다음 그 wheel 위에서 도는 Python 이 다른 rcm 서비스가 이미 있는 컴퓨터를 거절한다. 이 거절은 임시 폴더 밖에 무엇을 쓰기 전에 한다. 거절하지 않았으면 그 릴리스의 Python venv 를 만든다. 이어서 `rcm setup` 이 같은 망을 검색하고 찾은 코디네이터를 번호 목록으로 보인다. 사람이 하나를 고르고 코드를 한 번 친다. 기본 방식은 knock 이다. 이 컴퓨터에 보이는 코드를 코디네이터의 웹 「근처 기기」 화면에서 치는 방식이다. 짝짓기가 끝나면 설치 프로그램이 서비스를 등록한다. macOS 에서는 launchd LaunchAgent 로, Linux 에서는 `systemctl --user` 로 등록한다. 설치 프로그램은 역할마다 그 역할이 하는 일을 본 뒤에만 종료 코드 0 으로 끝난다. 워커는 코디네이터에 등록된 것을, 코디네이터는 자기 `/api/health` 가 이 버전으로 답하는 것을, 클라이언트는 코디네이터에 닿은 것을 본다. 워커 역할이면 마지막에 이 컴퓨터에 설치할 것의 목록을 찍는다. 코디네이터의 프리셋이 요구하는 도구, 코디네이터와 버전이 다른 도구, 코디네이터와 견주지 못한 버전이 그 목록에 든다.

**코디네이터 설치.** 같은 한 줄을 쓴다. 설치 프로그램은 그 릴리스의 Rust 워커 바이너리 `rcmw` 와 `SHA256SUMS` 를 `worker_binaries_dir` 에도 둔다. 그 키는 setup 이 새 `server.toml` 에 적는다. 그래서 운영자가 파일을 복사하지 않아도 Rust 워커가 코디네이터의 버전을 따라간다.

**코디네이터 올리기.** 새 릴리스의 한 줄을 코디네이터에서 다시 실행한다. 설치 프로그램은 큐를 멈추고 도는 잡이 없어질 때까지 기다린다. 그다음 venv 를 바꾸고 서비스를 다시 시작한다. 버전을 확인한 뒤에 큐를 다시 연다. 작은 일지 파일이 있어 중간에 죽은 실행도 다시 실행하면 멈춘 곳에서 이어간다. 올리기는 자동으로 시작되지 않는다. editable 체크아웃 위에서도 하지 않는다. 이 레포의 운영 설치가 그 모양이다.

**Windows.** M8 의 PR 은 Windows 에 새로 더하는 것이 없다. 고르기 목록은 `rcm setup` 안에 있으므로 M5y PR9 의 스크립트가 `rcm setup` 을 부를 때 함께 온다.

사람 손에 남는 일이 있다. 코드를 한 번 치는 일, macOS 의 Local Network 허용 한 번(워커가 다른 컴퓨터로 붙을 때), Linux 에서 로그인 없이 시작하게 하는 `sudo loginctl enable-linger` 한 번, 컴퓨터에 Python 3.11.4 이상이 없을 때 그 설치다. 요구 1 의 「전부 다」와 다르므로 오너에게 묻는다(⛔ Q1).

DB, `/api/status`, 워커 프로토콜은 바뀌지 않는다. 전송 형식에는 `GET /worker/spec` 에 키 하나가 더해질 뿐이다. 설치할 때 GitHub 에서 받는 것은 결정 30 을 해석한 것이어서 오너에게 묻는다(⛔ Q6).

오너의 답을 기다리는 질문은 여섯이다(§11.1). 설치 중 사람 손으로 남겨도 되는 것(Q1), 고른 뒤 믿음을 세우는 방식(Q2), 「버전이 맞아야 함」의 규칙(Q3), 코디네이터 자신을 올리는 방법(Q4), PR 마다의 레인(Q5), 설치할 때 GitHub 에서 받아도 되는지(Q6)다. §11 에서 ⛔ 인 행의 「정한 것」 칸은 그 질문의 기본값이다.

## 1. 출처와 오너 결정

### 1.1 요구마다 이 계획이 정하는 것

| 요구(머리 인용의 번호) | 이 계획이 정하는 것 | 결정 |
|---|---|---|
| 1 「전부 다 다운로드받아서 실행하면」(macOS · Linux) | 한 줄 → 자기 태그에 고정된 스크립트 → 임시 폴더에서 검사한 wheel → 거절 검사 → venv → setup → 서비스 → 그 역할의 「됐다」 를 봄. 사람이 하는 일은 남는다: 코드 한 번, macOS Local Network 허용 한 번(워커가 다른 컴퓨터로 붙을 때), Linux 에서 로그인 없이 시작하게 하는 `sudo loginctl enable-linger` 한 번, 컴퓨터에 Python 3.11.4 이상이 없을 때 그 설치. **요청과 다름**(⛔ Q1). 설치할 때 GitHub 에서 받는 것은 ⛔ Q6 이다 | 550~555 · 559~562 · 571 · 575 · 578 |
| 1 (Windows) | M5y §4.12 와 PR9 가 네이티브 한 줄 설치를 이미 설계했다(`docs/m5y-workplan.md:674-750`). WSL 에서 한 번 실행으로 설치하는 스크립트는 이미 있다(#350, `examples/windows/install-rcm-worker.ps1`). M8 은 Windows 파일을 더하지 않는다. 목록(요구 5)은 `rcm setup` 을 거쳐 Windows 에 간다 | 574 |
| 5 서브워커 쪽 「처음 설치할때이므로 그때 자동으로 검색 … 와이파이 찾듯이」 | `rcm setup`(worker · client, TTY, `--server` 없음)이 검색해서 찾은 코디네이터를 모두 목록으로 보인다(이름 · 주소들 · 그 서버가 말한 버전). 혼자 고르지 않는다. `r` 은 다시 검색하고 주소를 직접 칠 수도 있다. 검색이 막혔으면 막혔다고 말하고 「0 곳 찾음」이라고 하지 않는다 | 556 · 557 |
| 5 메인워커 쪽 「새로고침 같은걸로 검색」 | 이미 있다: 웹 「근처 기기」 탭의 검색(M5w, `server.py` 의 Nearby 라우트, 결정 395 · 402). M8 은 바꾸지 않는다 | — (이미 풀림) |
| 5 「연결하면」(믿음) | 고른 뒤에는 **그** 서버에만 knock 한다(기본). `--pair` 도 된다. 코디네이터가 코드를 안다는 것을 증명하기 전에는 아무것도 쓰지 않는다(M5t-c · M5w 의 규칙 그대로) | 558 (⛔ Q2) |
| 10 「설치 마지막에 … 목록」 | 설치 프로그램(워커 역할)은 「설치할 것」 절로 끝난다. 그 절은 `rcm doctor --role worker` 의 새 `to_install` 과 `versions_unknown` 목록으로 만든다. 항목마다 도구 이름, 까닭(없음 / 다름), 코디네이터의 `[[tools]]` 가 이 OS 에 적어 둔 설치 문구가 있다(없으면 `any`, 그것도 없으면 `—`). 버전을 견주지 못한 프로브는 견주지 못했다고 이름을 댄다. 찍기만 하고 실행하지 않는다. 「nothing to install」 은 빠진 것이 없고 모든 버전을 견줬을 **때만** 낸다 | 563 |
| 10 「메인워커와 버전이 맞아야함」 | 코디네이터가 자기 프로브 값을 `/worker/spec` 에 싣는다(`probes[].reference`). doctor 가 문자열을 견줘 「다름」을 두 값과 함께 목록에 넣는다. 코디네이터에 값이 없으면 「견주지 못함」 으로 넣는다. 경고일 뿐이고 종료 코드는 그대로다(기본값). 「맞다」의 규칙은 ⛔ Q3 이다. **뒤집음(일부)**: M5t §4.5 와 M5n §13 은 버전을 비교하지 않는다고 했다. 이 계획은 프로브 출력이 같은지 다른지만 더하고 버전 문법은 넣지 않는다. **좁힘**: 로컬 레인이 없는 코디네이터는 프로브를 재지 않는다(`capabilities.py:451-457`). 그런 메인에서는 모든 버전이 「견주지 못함」 이다. 숨기지 않고 그렇게 말한다(Q3 에 적었다) | 563 · 564 (⛔ Q3) |
| 11 「메인워커의 버전이 올라가면 서브워커들은 … 따라서」 | 이미 있다: 클라이언트, Python 워커, Rust 워커는 코디네이터의 버전을 따라간다(M5q, M5u, `follow.py:1456-1538`, `docs/configuration.md:1749-1758`). 남은 것 둘을 여기서 한다. (a) Rust 바이너리를 설치 프로그램이 둔다(운영자가 복사하지 않는다). (b) M8 로 설치한 코디네이터는 새 줄을 다시 실행해 안전하게 올릴 수 있고 중간에 끊겨도 다시 실행하면 이어간다. Windows 가 따라가는 것은 M5y PR8 이다 | 565~568 (⛔ Q4) |

### 1.2 이미 정해진 것

아래는 앞선 결정과 오너의 말로 정해져 있으므로 다시 묻지 않는다.

- 결정 30(`PLAN.md:685`, 오너가 2026-09-07 에 확정): 「GitHub 은 커밋·푸시·PR 머지에만 쓴다」. 결정 382(`docs/m5u-workplan.md:1303`, 확정): 실행 중에는 GitHub 에서 받지 않는다. 설치 프로그램이 설치할 때 GitHub 에서 릴리스 파일을 받아도 되는지는 **정해지지 않았다**. M5y 의 결정 482(`docs/m5y-workplan.md:1238`)가 그렇게 했지만 482 도 추천일 뿐이고 결정 30 을 이름으로 대지 않았다. 그래서 이 계획은 482 를 선례로 들지 않고 오너에게 묻는다(⛔ Q6, 결정 578).
- 결정 370: 공개하는 `rcmw` 는 `aarch64-apple-darwin` 하나뿐이다. Linux 와 x86_64 는 Python 워커를 돌린다(`docs/m5u-workplan.md:1291`).
- 결정 378: 기본 워커 구현은 Python 그대로다(`docs/m5u-workplan.md:1299`). 그래서 설치 프로그램은 Python 워커로 설치한다.
- M5y 의 결정 475 · 481 · 485(`docs/m5y-workplan.md:1231` · `:1237` · `:1241`): setup 은 아무것도 등록하지 않고 설치 스크립트가 등록한다. 설치는 한 줄이고 다시 실행하면 이어진다. 종료 0 은 등록된 워커를 보았다는 뜻이다. 자기 태그의 wheel 을 API digest 로 검사한다는 482 는 추천이다(위 항목).
- M5w 의 결정 404: 서버는 기기 쪽으로 연결하지 않는다(`docs/m5w-workplan.md:725`). M8 은 이 결정을 지킨다.
- 오너(2026-12-01): PyPI 에 올리지 않고 Apple 서명도 하지 않는다.
- PLAN 「fail-open 금지」(`PLAN.md:531-543`): 실패한 검색, 알 수 없는 도구 목록, 견주지 못한 버전을 0 건이나 「다 있음」, 「같음」 으로 그리지 않는다.
- AGENTS: 로그에 비밀을 남기지 않는다. 런타임 의존성은 0 이다(`AGENTS.md` Rules). 주석과 docstring 은 한국어로 쓴다(`AGENTS.md:11`).
- 오너의 묶음 표: M9(첫 설치가 메인), M10(SSH), M5z(끊기), M7(배치), M5y(Windows)는 다른 마일스톤이다.

### 1.3 지금 동작을 넓히거나 좁히거나 뒤집는 곳

조용히 바뀌는 동작이 없도록 지금 동작과 이 계획이 하는 일을 나란히 적는다.

| 지금 동작 | 출처 | 이 계획 |
|---|---|---|
| `rcm setup` 은 아무것도 등록하거나 시작하지 않고 `next — …` 줄을 찍는다 | 결정 241(`docs/m5t-workplan.md:1034`), `setup.py:2182`, `core/setup.py:573` | **`rcm setup` 에서는 그대로 둔다.** 새 설치 층이 그 단계를 실행한다(M5y 475 와 같은 모양). 결정 241 은 한 줄 설치 길에서만 **뒤집음** |
| 대화형 setup 이 `coordinator URL` 을 자유 입력으로 묻는다 | `setup.py:1196-1202` | **뒤집음**: M5w 「대화형 `rcm setup` 의 질문 문장은 바꾸지 않는다」(`docs/m5w-workplan.md:96`). TTY 에서 `--server` 없이 도는 worker · client 는 검색 목록을 먼저 본다 |
| `--server` 없는 `--knock` 은 LAN 모드다: `_rcm-knock._tcp` 를 알리고 찾은 코디네이터 8 곳까지 knock 한다 | `knock_client.py:438-451`, `docs/m5w-workplan.md:300-318` | TTY 에서는 **좁힘**: 고른 서버에만 간다. 비TTY 는 LAN 모드 그대로다(IN14) |
| 실패한 검색을 코디네이터 0 곳으로 센다 | `knock_client.py:439-442`(주석 「실패는 0 곳과 같다」), `mdns.py:544-548`(`discover` 는 소켓을 못 열면 `[]` 를 돌려주고 보내기가 실패하면 멈춘다 `:557-558`) | 새 `search_servers` 가 막힘과 없음을 따로 말한다(fail-open 금지). `discover` 자체는 그대로다(M5w LF28) |
| `discover` 는 `(name, port)` 마다 `Found` 하나를 둔다. 첫 답을 두고 그 답에 `ips` 가 없을 때만 바꾼다. 주소를 합치지 **않는다** | `mdns.py:579-581` | `search_servers` 는 한 `(name, port)` 로 온 모든 답의 `ips` 를 한 줄에 **합친다**(새 동작, IN4) |
| 도구의 버전을 비교하지 않는다 | M5n §13(`docs/m5n-workplan.md:653`), M5t `docs/m5t-workplan.md:119` · `:507`, 결정 246 | **뒤집음(일부)**. 결정 564 참고 |
| 「설치만으로 기기를 알리지 않는다」 | `docs/m5w-workplan.md:89` | **그대로 둔다**: 고르기 목록은 검색만 한다. 고른 뒤의 knock 은 URL 하나로 바로 간다(mDNS 로 알리지 않는다) |
| M5y F46 「같은 망에서 찾는 것은 `--knock` 뿐」 | `docs/m5y-workplan.md:200` · `:683` | TTY 에서는 setup 의 목록도 찾는다. M5y PR9 가 이것을 물려받는다(574) |
| operating.md 「there is no `rcm self-update`」 | `docs/operating.md:1314-1316` | `rcm` 에서는 여전히 참이다. 설치 프로그램은 **자기가 만든** venv 배치만 올린다(566 · 567) |
| 결정 30 「GitHub 은 커밋·푸시·PR 머지에만」 | `PLAN.md:685` | 「실행 중」 으로 읽는다. 설치할 때 받는 것은 **⛔ Q6(578)** 이고 정해진 것으로 치지 않는다 |
| `/worker/spec` 에는 코디네이터가 잰 값이 없다. `/api/machines` 는 워커 토큰을 거절한다(그 주석: 호스트 사실은 워커가 읽을 것이 아니다) | `capabilities.py:375-425`, `server.py:6231-6236` | **넓힘**: 워커 토큰이 `/worker/spec` 의 `probes[].reference` 로 코디네이터의 프로브 값(도구 버전 글)을 읽게 된다. `/api/machines` 는 계속 워커 토큰을 거절한다. 결정 564 와 Q3 에 적었다 |

### 1.4 이 계획이 하지 않는 것

- 새 `rcm` 하위 명령이나 플래그를 만들지 않는다. 설치 프로그램은 `examples/install/rcm-install.sh` 와 `python -m remote_ci_monitor.install` 이다. M5y 의 `python -m remote_ci_monitor.worker_install` 과 같은 모양이다(`docs/m5y-workplan.md:119`).
- 코디네이터를 자동으로 올리지 않는다. GitHub 를 주기적으로 살피지 않는다(결정 30 · 382).
- 첫 설치가 코디네이터가 되는 규칙과 코디네이터 교체는 하지 않는다(M9). SSH 도 하지 않는다(M10). 끊기도 하지 않는다(M5z · M10). 배치 가중치도 하지 않는다(M7). 웹도 바꾸지 않는다(M12 · M5z).
- Windows 스크립트를 바꾸지 않는다. `examples/windows/rcm-native-worker.ps1` 은 M5y PR9 의 파일이다. WSL 스크립트도 바꾸지 않는다. `examples/windows/` 는 #350 의 것이다.
- Rust 를 기본 워커로 하지 않는다(결정 378). 공개하는 `rcmw` target 을 늘리지 않는다(결정 370).
- DB 버전, `/api/status`, 워커 프로토콜을 바꾸지 않는다. `release.yml` 도 바꾸지 않는다.
- Python, git, 코디네이터의 도구를 설치하지 않는다. `[[tools]]` 의 설치 문구를 실행하지 않는다. `sudo` 를 부르지 않는다.
- `--uninstall` 을 만들지 않는다. 대신 지우는 줄을 찍는다(결정 571). pipx 로 깐 옛 설치를 옮기지 않는다. 그런 설치가 있으면 지우는 줄과 함께 거절한다(결정 555).

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 계획, PR1~PR5) | `rcm setup` 의 고르기 목록, `mdns.search_servers`(M9 PR1 과 함께 쓴다, §5), `/worker/spec` 의 `probes[].reference`, doctor 의 `to_install` · `versions_unknown`, `examples/install/rcm-install.sh`, `remote_ci_monitor.install`(+ `core/install.py`, `core/pick.py`), `worker_binaries_dir` 에 두기(setup 을 거친다), 일지를 두고 다시 실행해 코디네이터 올리기, 가드 훅 규칙, 문서 |
| 다른 세션 | M5y PR6(`setup.py` · `core/setup.py` · `doctor.py` · `core/doctor.py`. 함께 고치는 파일이다), M5y PR9(네이티브 Windows 설치. `rcm setup` 을 부르고 목록을 물려받는다. `CONTRIBUTING.md` 「Releasing」 에도 더한다), M5z PR1(`cli.py` · `store.py` · `remote_workers.py`. M8 은 이 파일들을 고치지 않는다), M7(`capabilities.py` 를 건드릴 수 있다. 함께 고치는 파일이다), M9(PR1: 같은 `search_servers` · `ServerSearch` · `World.search` 와 역할 질문. PR4: 서비스 등록. 함께 고친다, §5), M10(등록 뒤의 단계) |
| 오너 | ⛔ Q1~Q6 에 답한다. 실기 행을 둘째 Mac 과 Linux 기기에서 돌린다(`rcm/ci` 는 macOS 에서만 돈다). 릴리스한다(버전, 릴리스 커밋이 넣는 README 한 줄, 결정 575). 운영은 지금 있는 손 절차 Upgrade 로 올린다(운영은 editable 체크아웃이다, 결정 567) |
| 릴리스 커밋(메인 세션) | `rcm-install.sh` 에 적힌 버전을 `__version__` 과 함께 올린다. README 와 README.ko 에 한 줄을 넣는다(결정 575). 릴리스 뒤에 IN67 을 돌린다 |

## 3. 실측과 코드 제약

아래 표는 모두 기준 커밋 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 의 코드와 문서를 읽어 확인한 사실이다. 이 판에서 잰 값은 없다. 재지 않은 수는 `—` 로 두고 재는 방법을 §3.2 에 적었다. 다른 절은 F 번호로 이 사실을 가리킨다. F1~F48 은 1판과 같고 **(2판)** 으로 표시한 칸만 바뀌었다. F49~F62 는 2판에서 더한 사실이다.

### 3.1 코드에서 확인한 사실

| # | 사실 | 자리 | 설계에 미치는 것 |
|---|---|---|---|
| F1 | `rcm setup` 의 종료 코드는 0 · 1 · 2 · 130 이다 | `setup.py:80` | 설치 프로그램은 같은 뜻을 다시 쓰고 자기 종료 코드도 0/1/2/130 으로 둔다(561) |
| F2 | setup 은 설치 줄을 찍기만 한다: `next — install and start the service yourself (setup registers nothing)`. 그 줄은 `core.install_commands` 가 만든다(`cp -n`, `cmp -s … &&` 뒤 시작) | `setup.py:2182`, `core/setup.py:564-596` | 등록은 설치 층에 두고 `install_commands` 의 논리를 다시 쓴다(559). setup 은 그대로이므로 `tools/guard_production.py` 의 setup 규칙도 그대로다 |
| F3 | 표준 라벨은 `com.remote-ci-monitor.server` / `.worker` 이고 systemd 는 `rcm-server` / `rcm-worker` 다 | `core/setup.py:36-45` | 설치 프로그램은 setup 의 라벨을 쓴다. 옛 설치(pipx)도 같은 라벨을 쓰므로 표지가 없으면 거절한다(555, IN71) |
| F4 | `setup._check_production` 은 이 컴퓨터의 rcm 서비스가 쓰는 곳에 쓰기를 거절한다(결정 352). 종료 1 이다 | `setup.py:1087-1122` | 설치 프로그램은 setup 을 부르므로 이 거절을 물려받는다. 그보다 앞서 도는, 컴퓨터 전체를 보는 거절을 하나 더 둔다. **(2판)** 이 거절은 wheel 을 임시 폴더에서 검사한 뒤, 그 폴더 밖에 무엇을 쓰기 전에 돈다(555) |
| F5 | `World` 가 바꿔 끼우는 지점이다: `interactive` `:596`, `find_rcm` `:602`, `services` `:603`, `discover` `:613`, `in_wsl` `:617` | `setup.py:588-617` | 고르기 목록은 주입할 수 있는 `search` 필드를 받는다(M9 PR1 과 같은 이름, F58). 설치 프로그램은 `find_rcm` 에 `<root>/current/bin/rcm` 을 주입해 서비스 파일이 올리기 뒤에도 맞게 한다(553). **(2판)** 코디네이터 역할에서는 `worker_binaries_dir` 도 주입한다(565, F56) |
| F6 | `find_rcm` 은 실행 중인 실행 파일, 없으면 Python 옆의 `rcm`, 없으면 PATH(경고와 함께) 순으로 찾는다 | `setup.py:101-116` | 주입하지 않으면 서비스 파일이 버전이 든 경로를 적게 되고, `current` 를 바꾼 뒤에 깨진다 |
| F7 | 대화형 URL 질문은 `coordinator URL` 이다. `--server` 없는 `--knock` 은 None 을 돌려준다(LAN 모드) | `setup.py:1196-1202` | TTY 에서는 고르기 목록이 이 자유 입력 질문을 대신한다(556) |
| F8 | knock 의 LAN 모드: 30 초마다 `discover()` 를 부르고, 찾은 코디네이터 8 곳까지 `knock_secret` 을 실은 `POST /pair/knock` 을 보낸다. 검색에서 난 예외는 0 곳으로 센다 | `knock_client.py:438-451`, `:42-56` 상수, `:498-520` | 기기 비밀이 답한 모든 곳에 간다. 가짜 `_rcm._tcp` 도 받는다. M8 은 TTY 에서 고른 한 곳으로 좁힌다(558) |
| F9 | `mdns.discover` 는 소켓을 못 열면 `[]` 를 돌려주고 보내기가 실패하면 보내기를 멈춘다. **(2판)** `(name, port)` 마다 첫 `Found` 를 두고 그 답에 `ips` 가 없을 때만 바꾼다. 주소를 합치지는 않는다 | `mdns.py:536-588`(`:546-548`, `:557-558`, `:579-581`) | 막힘과 없음이 똑같이 보인다. 그래서 새 `search_servers` 를 둔다(557). `(name, port)` 마다 한 줄인 것은 이미 그렇다. **여러 답의 주소를 그 줄에 합치는 것은 `search_servers` 의 새 동작이다**(IN4) |
| F10 | `search_knocks` 는 이미 `KnockSearch(found, error, dropped)` 를 돌려주고 LAN 구간의 errno 를 기록한다 | `mdns.py:422-535` | `search_servers` 는 그 오류 규칙을 그대로 따른다(같은 `_send_query` `legs`, `mdns.py:590-636`) |
| F11 | `BLOCKED_CODES = {EHOSTUNREACH, ENETUNREACH, EPERM, EACCES}`, `LOCAL_NETWORK_HINT` | `mdns.py:62-66` | 막힘 줄과 macOS 안내는 이 상수들을 다시 쓴다 |
| F12 | 안내 문구 `DISCOVER_NONE_HINT` · `DISCOVER_ADDRESS_HINT` · `WSL_MULTICAST_HINT`, `_in_wsl()` | `cli.py:447-467` | 고르기 목록은 이것들을 읽기만 하려고 가져다 쓴다(M8 은 `cli.py` 를 고치지 않는다) |
| F13 | `rcm discover --json` 의 키는 `name host port ips address version lanes` 이고, 찾은 것이 없으면 종료 1 이다 | `cli.py:4988-5011` | 바이트 하나까지 그대로여야 한다(IN14) |
| F14 | WSL 설치 스크립트는 코디네이터가 정확히 한 대 답하면 저절로 고른다. 없으면 `no coordinator answered on this network` 라고 말한다 | `examples/windows/install-rcm-worker.ps1:336-358` | M8 은 저절로 고르지 **않는다**(오너의 「와이파이 찾듯이」는 사람이 고르는 목록이다). 「no coordinator answered」 문구는 같은 것을 쓴다 |
| F15 | WSL 설치 스크립트는 `pipx install --force git+…@v<ver>` 로 rcm 을 설치하고 0.15.0 보다 옛 코디네이터를 거절한다(knock) | `examples/windows/rcm-wsl-setup.sh:275-286`, `install-rcm-worker.ps1:361-374` | M8 에서는 버린 안이다(git 이 필요하고 digest 가 없다) |
| F16 | 코드는 플래그로 받지 않는다: TTY 에서는 글자가 보이지 않는 입력으로, 아니면 stdin 한 줄로 받는다 | `setup.py:1252-1266` | `curl … \| sh` 로 돌 때 스크립트는 `/dev/tty` 를 열 수 있으면 그것을 Python 에 넘기고 코드를 스스로 읽는 일은 절대 없다 **(2판 번호)**(IN28 · IN29 · IN73) |
| F17 | 토큰은 발급됐는데 파일을 쓰지 못했을 때의 문구: `issued as '<name>' but not saved — on the coordinator: rcm token revoke <name>, then open a new window` | `setup.py:1699-1704` | 설치 프로그램은 이 문구를 그대로 둔다 **(2판)**(scenario-author 의 질문 AQ-13 의 기본값: 관리자가 폐기한다) |
| F18 | 워커가 등록됐다는 판정은 `the worker is registered with the verified coordinator` 다. `proof_expired` / `proof_reused` 는 `registering again`(경고)이다 | `pair_state.py:293-294`, `:101-102`, `:301-305` | 워커 역할에서 설치 프로그램의 「됐다」는 60 초 안에 그 ok 행이 나오는 것이다(560). 아니면 이유를 댄다 |
| F19 | 짝짓기 챌린지는 서버의 시계로 만들고 서버의 시계로 **검사도** 한다(hello 의 `make_challenge(… now …)`, 등록 때의 `register_proof_verdict(… now)`) | `pairing.py:468-469`, `pairing.py:1117-1120`, `core/pairing.py:156-158` | 컴퓨터 사이의 시계 차이로는 증명이 만료되지 않는다. 그래서 scenario-author 의 IN16(시계) 행을 뺐다(§12) |
| F20 | 서버는 자기 클라이언트 wheel 을 지어 익명으로 내준다(`/client/<name>`, 읽기 규칙은 `/api/status` 와 같다). `/api/health` 에 `client_wheel` `{path, sha256, bytes}` 가 있다 | `server.py:5472-5543`, `:5665-5666`, `:6397-6401`, `:6721-6745` | GitHub 없이 설치 프로그램에 wheel 을 줄 수 있는 길이지만 버렸다. 짝짓기 전에는 서버가 누구인지 증명되지 않았는데 설치 프로그램이 그 서버의 코드를 실행하게 된다(551) |
| F21 | 따라가기는 서버의 코드를 실행한다. sha256 은 전송 검사이고 위조를 막는 증명이 아니다. 토큰은 hello 로 확인한 서버에만 보낸다 | `follow.py:12-15`, `:677-710` | 첫 설치는 확인되지 않은 서버에서 코드를 받으면 안 된다(551). 짝지은 뒤의 따라가기는 M5q 의 길이다 |
| F22 | editable 설치는 따라가지 않는다(`install_kind` → `editable`) | `follow.py:460-477`(`:475-476`), `docs/configuration.md:1755` | 설치 프로그램은 editable 설치를 관리하기를 거절한다(567, IN60) |
| F23 | `/worker/spec` 은 worker_protocol, generation, probes `{name, argv, timeout_seconds}`, presets, tools `{name, docs, install}` 를 싣는다. 코디네이터가 잰 값은 없다 | `capabilities.py:375-425` | `probes[].reference` 를 더한다(564) |
| F24 | `/api/machines` 는 워커 토큰을 거절한다 | `server.py:6231-6236` | 지금은 워커가 코디네이터의 프로브 값을 읽을 수 없다. 그래서 그 값은 `/worker/spec` 으로 가야 한다. **(2판)** 그러면 워커 토큰이 읽을 수 있는 것이 넓어진다(564 와 Q3 에 적었다) |
| F25 | 코디네이터는 로컬 레인이 있을 때만 `@local` 프로브를 잰다 | `capabilities.py:451-457` | `coordinator` 역할만 하는 서버(레인 0)에서는 `reference` 가 `null` 이다 **(2판 번호)**(IN17). 거기서는 모든 버전이 「견주지 못함」 이다(IN62 · IN63) |
| F26 | 프로브 값은 정규화한 문자열이다. 120 자 이하, 처음 2 줄, 제어 글자 제거 | `core/capability.py:58-63` | 「같다 / 다르다」는 이 문자열을 글자 그대로 견준 결과다(Q3 의 기본값). **(2판)** 처음 두 줄에 든 제작사 · 빌드 · OS 글 때문에 같은 버전이 「다름」 이 될 수 있다. 그 줄은 두 값을 모두 보인다 |
| F27 | 머신 문서에는 프로브마다 `value` 가 있다(`@local` 포함) | `capabilities.py:911-923` | `reference` 의 출처는 `@local` 보고의 값이다 |
| F28 | doctor 의 도구 안내는 OS 키, 없으면 `any`, 없으면 빈 값이다. `[[tools]]` 의 키는 `name docs install` 이고 OS 키는 `TOOL_OS_KEYS` 다 | `core/doctor.py:202-222`, `config.py:1120-1185` | 「설치할 것」은 `hint_for` 를 고치지 않고 쓴다(IN19 · IN20). Windows 는 `any` 만 받는다(M5y 470) |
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
| F39 | `LINGER_LINE`(`sudo loginctl enable-linger $USER`) | `setup.py:74-77` | 설치 프로그램은 이 줄을 찍고 sudo 는 실행하지 않는다(559) |
| F40 | `rcm pause` / `resume` 에는 admin 토큰이 필요하다 | `server.py:6291-6295` | 코디네이터 올리기에는 admin 토큰이 필요하다(566, IN56) |
| F41 | 마이그레이션은 `<data_dir>/backup/rcm.sqlite3.v<old>.bak` 를 쓴다. 쓰지 못하면 기동을 거절한다 | `store.py:830-836`, `docs/operating.md:680-686`. 기존 시험은 `tests/test_store_m5i.py`, `tests/test_store_m5p.py` | 백업은 서버가 이미 하는 동작이고 시험도 이미 있다. M8 은 그것을 다시 단언하지 않는다(§12 의 r1b-12) |
| F42 | `DB_VERSION = 27` | `store.py:88` | 바꾸지 않는다. 1.0.0 의 다른 묶음이 올릴 수는 있지만 M8 은 올릴 일이 없다. 그래서 M8 의 시험은 실제 스키마 올림에 기댈 수 없다 |
| F43 | setup 은 DB 에 연결하지 않고 헤더를 읽는다(`db_header_version`) | `setup.py:725-741` | 설치 프로그램은 되돌리기 판정에 이것을 다시 쓴다(연결하지 않으므로 마이그레이션도 없다). **(2판)** None 을 돌려줄 수 있다(F49) |
| F44 | operating 의 Upgrade 단계: 미리 보기, `rcm pause`, running · cancelling · uploading 이 없는지 확인, 정지, 사본, 코드 옮기기, 시작(백업), 확인, resume | `docs/operating.md:645-689` | 결정 566 이 설치 프로그램 자신의 배치에서 3~8 단계를 자동으로 한다. 2 단계(`gc --dry-run`)는 줄로 권하기만 하고 필수로 두지 않는다. 5 단계(따로 뜨는 사본)는 하지 않는다. 서버의 백업(F41)이 그 사본이다 |
| F45 | 가드는 `rcm setup` 을 `core.setup.where` 로 읽고, 단순한 꼴이 아닌 setup 명령을 거절한다 | `tools/guard_production.py:20-28`, `:2664-2680`, `_plain_setup` `:3219` | 설치 프로그램은 `rcm setup` 이 아니다. 그래서 가드에 자기 규칙이 필요하다(572) |
| F46 | 코디네이터를 올린 뒤 워커의 따라가기: 잡을 끝내고 새 버전으로 다시 시작한다 | `docs/configuration.md:1749-1758`, `docs/operating.md:1082` 절 | IN61 은 비회귀 행일 뿐이다 |
| F47 | WSL 에서 한 번 실행으로 설치하는 스크립트가 있다(#350) | `CHANGELOG.md` origin/dev `[Unreleased]` 28-41 줄, `examples/windows/install-rcm-worker.ps1` | WSL 안에서 돈 sh 설치 스크립트는 그쪽을 가리킨다(573) |
| F48 | M5y PR9(네이티브 Windows 설치)는 아직 짓지 않았다: `worker_install` / `winhop` 이 `src` `tests` `examples` 에 0 건이다 | 기준 커밋에서 grep | M8 은 거기에 기대면 안 된다. M5y PR9 가 고르기 목록을 물려받는다(574) |
| F49 | `db_header_version` 은 파일이 없거나, sqlite 가 아니거나, **`-wal` 이 비어 있지 않으면** None 을 돌려준다. 스토어는 WAL 로 돈다 | `setup.py:725-741`(`:736-739`), `store.py:1341` | 되돌리기는 헤더를 **읽을 수 있고 그대로일** 때만 한다. None 은 모른다는 뜻이다. 모르면 되돌리지 않고 «Going back» 의 줄을 찍는다(566, IN57) |
| F50 | 큐 멈춤은 DB 에 저장된다(`server_state` 의 키 `paused`, `{by, at}`). `/api/status` 에 보이고 재시작 뒤에도 남는다 | `store.py:5688-5701`, `server.py:5400-5405`, `server.py:1132` | 올리기 일지는 자기가 건 멈춤의 `paused.at` 을 적는다. 다시 실행한 설치 프로그램은 그 값으로 자기가 건 멈춤과 운영자가 건 멈춤을 가린다(566, IN64) |
| F51 | `/api/whoami` 는 요청한 쪽의 토큰에 `{name, admin, kind}` 로 답한다 | `server.py:6164-6167` | 큐를 멈추기 전에 admin 인지 확인한다(IN56) |
| F52 | `/api/health` 는 토큰이 필요 없다 | `server.py:6156-6160` | 코디네이터 역할의 「됐다」 는 자기 주소의 `/api/health` 가 `version == <ver>` 로 답하는 것이다(560, IN66) |
| F53 | `scan_homes()` 는 `[Path.home(), account_home]` 이다. passwd 의 홈은 임시 `HOME` 아래에서도 늘 살핀다. `World.services = scan_services` 다 | `setup.py:267-278`, `setup.py:543-578`, `setup.py:603` | 설치 시험은 서비스 스캔을 주입해야 한다. 임시 `HOME` 만으로는 빌드 머신의 운영 LaunchAgent 가 보인다(§7.3) |
| F54 | 찾은 서비스에는 `venv` 와 `checkout`(editable 의 원본)이 있다 | `core/setup.py:982-998` | 올리기 관문은 돌고 있는 프로세스가 아니라 **설치된 서비스 파일**을 읽는다(venv 가 `<root>/versions/` 아래이고 checkout 이 없다). 정지한 서비스도 통과한다(566) |
| F55 | `version`, `doctor`, `setup` 은 서버를 따라가지 않는다 | `follow.py:83-85`(`NO_FOLLOW_COMMANDS`) | 설치 프로그램의 버전 확인과 doctor 실행은 설치된 venv 를 잰다(지적 r1b-7 은 받아들이지 않았다) |
| F56 | setup 은 `core.setup.server_toml` 로 `server.toml` 을 만든다. 이 함수는 `set_value` 로 템플릿의 줄을 고친다(`commented=True` 면 `# key = …` 줄을 살린다). 템플릿에는 `# worker_binaries_dir = …` 줄이 정확히 하나 있다. 부르는 곳은 `setup.py:1810` 이다 | `core/setup.py:307-327`, `src/remote_ci_monitor/templates/server.toml:74`, `setup.py:1810` | PR4 는 `worker_binaries_dir` 을 setup 을 거쳐 넘긴다(새 `World` 필드와 `server_toml` 의 키워드 인자). 그래서 첫 기동 전에 **setup** 이 쓰는 파일에 키가 든다. `setup.py` 와 `core/setup.py` 는 PR4 의 shared 파일이 된다(565) |
| F57 | 릴리스 잡은 릴리스가 이미 있으면 `--clobber` 로 자산을 다시 올린다 | `.github/workflows/release.yml:205-206` | API digest 는 GitHub 가 지금 내주는 파일이 무엇인지를 증명한다. 자산과 같은 계정에서 나오는 값이고 서명이 아니다(§9) |
| F58 | M9 명세(머지 전, 커밋 `e749d38e`)는 PR1 에서 같은 `mdns.search_servers(timeout=1.5, *, sock_factory=None, clock=time.monotonic, mdns_port=MDNS_PORT) -> ServerSearch(found, error)` 와 `World.search` 를 정의하고 「M8 의 setup PR 과 `setup.py` · `core/setup.py` · `mdns.py` 가 겹친다 → PR1 먼저」 라고 적는다. M9 의 PR4 는 M8 이 먼저 머지되면 M8 의 서비스 등록을 다시 쓴다 | `docs/m9-workplan.md:205-206`, `:571`, `:589`(`e749d38e` 에서) | 머지 순서를 정하고 서명을 하나로 둔다(§5) |
| F59 | M5y PR9 의 시작 조건은 「PR7 머지, PR #345 머지, `feat/wsl-worker-one-command-install` 머지」 다. M8 PR1 은 들어 있지 않다. PR9 도 `CONTRIBUTING.md` 「Releasing」 에 더한다 | `docs/m5y-workplan.md:771` | 순서는 M8 쪽만 묶는다. 늦게 머지하는 쪽이 맞춘다(§5) |
| F60 | 집안 규칙: 주석은 한국어다. 지금 있는 WSL 셸 스크립트의 주석도 한국어다 | `AGENTS.md:11`, `examples/windows/rcm-wsl-setup.sh:2-10` | `rcm-install.sh` 는 주석을 한국어로, 출력을 영어로 쓴다. 「ASCII 만」 규칙은 없다(1판의 규칙을 버렸다) |
| F61 | operating 의 Upgrade 3 단계: 큐를 멈춰도 제출은 막히지 않는다. 확인과 정지 사이에 올리기 시작한 잡은 정지가 취소한다. 그 사이에 시각이 닿는 예약 잡은 `expired` 로 끝난다 | `docs/operating.md:667-673` | 설치 프로그램은 마지막 확인 바로 뒤에 정지하고 큐를 멈추기 전에 두 위험을 말한다(566) |
| F62 | WSL 설치 스크립트에는 잠금이 없다. setup 의 스캔은 읽을 수 없는 폴더를 거절한다(닫힌 쪽) | `examples/windows/rcm-wsl-setup.sh`(`flock` 없음), `setup.py:557-560` | 설치 프로그램은 자기 잠금을 잡는다(553, IN78) |

### 3.2 잰 값

이 판에서 잰 값은 없다. 아래는 재야 할 값과 재는 방법이다.

| 값 | 잰 값 | 재는 방법 |
|---|---|---|
| 깨끗한 macOS 의 Python(CLT `python3 --version`) | — | 새 Mac 사용자에서 `/usr/bin/python3 --version`. macOS 에 Python 을 손으로 설치하는 단계가 필요한지를 정한다(Q1) |
| 「Install Certificates」 를 하기 전 python.org macOS Python 의 HTTPS | — | 새로 설치한 python.org Python 에서 `python3 -c 'import urllib.request; urllib.request.urlopen("https://api.github.com")'`. 부트스트랩이 `curl` 로 받는 까닭이다(551) |
| SSH 세션에서 `launchctl bootstrap gui/<uid>` 가 내는 오류 문구 | — | 시험용 Mac 에서 시험 라벨로 SSH 너머로 실행한다. 문구는 결정 562 의 줄에 넣는다 |
| LaunchAgent 로 뜬 Python 워커가 다른 컴퓨터로 갈 때 Local Network 창이 뜨는가 | — (operating.md `:1465-1490` 은 확인하지 않았다고 적는다) | 실기 행 IN37/IN26 을 사람이 화면 앞에서 돌린다 |
| 부트스트랩이 보는 GitHub API 익명 요청 한도 | — | `curl -sI https://api.github.com/repos/monocsp/remote_ci_monitor/releases/tags/v<ver>` 의 `x-ratelimit-limit` 헤더 |
| `enable --now` / `bootstrap` 뒤 등록(워커)이나 `/api/health`(코디네이터)까지 60 초면 충분한가 | — | PR3 · PR4 실기: 시작부터 `worker state` 가 ok 가 될 때까지, 그리고 `/api/health.version` 이 답할 때까지의 시간을 macOS 와 Linux 에서 잰다 |
| `remote_ci_monitor.install.bootstrap` 이 시스템 Python 에서 `sys.path` 에 올린 wheel 로 도는가(zipimport) | — | PR3 단위: 헤드의 wheel 을 짓고 그 wheel 을 `sys.path` 맨 앞에 둔 `"$PY" -I -c` 로 사전 검사를 부른다 |
| curl 로 받은 파일의 격리 속성 | — | PR4: 받은 `rcmw` 에 `xattr -l` 을 돌린다 |

## 4. 설계

소절 제목의 괄호에 그 소절이 따르는 결정 번호를 적었다. 결정마다 오너의 답을 기다리는지(⛔) 추천인지는 §11 에 있다. 괄호 안의 `IN` 번호는 그 동작을 보는 §7.1 의 행이다.

### 4.1 층과 파일(결정 550 · 553)

설치 프로그램은 sh 스크립트 하나와 Python 모듈로 이루어진다. `rcm setup` 은 지금처럼 아무것도 등록하지 않고 그 위의 설치 층이 등록한다.

| 층 | 파일(따로 적지 않으면 새 파일) | 하는 일 |
|---|---|---|
| 부트스트랩 | `examples/install/rcm-install.sh`(POSIX sh. 주석은 `AGENTS.md:11` 대로 한국어, 출력은 영어) | 본문 전체가 함수이고 마지막 줄이 `main "$@"` 다(받다가 잘린 스크립트는 아무것도 실행하지 않는다, IN74). root 를 거절한다(554). scrypt, venv, ensurepip 가 있는 Python 3.11.4 이상을 찾는다(552). 개인 임시 폴더를 만든다(`mktemp -d`, 모드 0700). **자기 태그**의 릴리스 JSON 과 wheel 을 그 폴더에 받는다(버전은 스크립트에 적혀 있다, 575). https 로만 받는다. wheel 의 sha256 을 API `digest` 와 견준다(551). **그 wheel 위에서** 도는 Python 에 넘긴다(wheel 을 `sys.path` 맨 앞에 둔 `"$PY" -I -c …`, 진입점은 `remote_ci_monitor.install.bootstrap`). stdin 은 `/dev/tty` 를 열 수 있으면 `/dev/tty` 이고 아니면 `/dev/null` 이다(IN73) |
| 부트스트랩(py, wheel 위에서) | `src/remote_ci_monitor/install.py` 의 `bootstrap()` | 인자를 먼저 해석한다. 임시 폴더 밖에 무엇을 쓰기 전에 사전 거절을 한다(555 · 567). 잠금을 잡고 표지를 쓴다. `versions/<ver>` 의 venv 를 짓는다. 임시 폴더를 지운다. `versions/<ver>/venv/bin/python -m remote_ci_monitor.install` 을 `exec` 한다(`current` 로는 절대 하지 않는다) |
| 설치 흐름 | `src/remote_ci_monitor/install.py`(`python -m remote_ci_monitor.install`) | 나머지를 모두 한다: `current`, setup(주입한 `World` 로 같은 프로세스 안에서 `setup.run`), 서비스 등록, 그 역할의 「됐다」 확인, 도구 목록, 코디네이터 역할에서 더 하는 일, 일지를 두는 올리기 |
| 순수 규칙 | `src/remote_ci_monitor/core/install.py` | 단계 표, 종료 판정, 실패를 줄로 바꾸는 대응, 표지와 일지의 모양, `to_install` 합치기, 도구 목록의 세 결과 |
| 고르기 규칙 | `src/remote_ci_monitor/core/pick.py` | `ServerSearch` 로 줄 만들기, 글 정리, 답 읽기(번호, `r`, 주소, 빈 답), 세 결과의 문장 |
| 검색 | `mdns.search_servers()` → `ServerSearch(found, error)`(`src/remote_ci_monitor/mdns.py` 에 더한다. 서명은 M9 PR1 의 것과 같다, F58) | `discover` 와 같은 보내기 · 받기에 `search_knocks` 와 같은 오류 보고를 더하고 한 `(name, port)` 의 `ips` 를 합친다 |

설치 프로그램의 플래그는 아래가 전부이고 머지할 때 얼린다. sh 스크립트가 받는 플래그는 하나다.

```
--wheel FILE
```

`--wheel` 은 스크립트가 받아서 쓰고 시험과 오프라인에만 쓴다. 받지 않고 digest 검사도 하지 않으며 `test wheel <file>: digest not checked` 라고 말한다. M5y 의 `-Wheel` 과 같다(`docs/m5y-workplan.md:686`). 그 밖의 인자는 모두 그대로 Python 에 넘긴다. Python 이 받는 플래그는 여섯이다.

```
--role {client,worker,coordinator-worker,coordinator}
--server URL
--pair
--pool NAME
--lanes N
--bind ADDR
```

`--bind` 는 코디네이터 역할에 쓴다. 인자 해석은 `allow_abbrev=False` 로 한다. 코드나 토큰을 싣는 플래그는 없다(IN29).

- 읽는 환경 변수는 `RCM_TOKEN` 이다. admin 토큰이고 코디네이터 올리기에만 쓴다(566). 문서에는 `RCM_TOKEN="$(cat <파일>)"` 로 쓰게 적는다. 토큰을 직접 치면 셸 기록에 남기 때문이다. 그 밖에 새로 읽는 것은 없다.
- 설치 자리는 `~/.local/share/rcm-install/` 이다. 아래에서는 `<root>` 로도 적는다. 그 안에는 아래의 것들이 있다.
  - 표지 `rcm-install.json`. 모양은 `{"v": 1, "root": …, "versions": [...], "label": …, "role": …}` 이고 비밀은 들지 않는다. 설치 자리를 만들 때 **맨 먼저** 쓴다. 설치 자리가 없거나 비어 있으면 만들고 표지를 쓴다. 비어 있지 않은데 표지가 없으면 종료 2 이고 아무것도 건드리지 않는다(IN70).
  - `versions/<ver>/venv` 와 다 지었다는 표 `versions/<ver>/.rcm-install-ok`. 이 파일은 `<venv>/bin/python -I -c` 가 `__version__ == <ver>` 라고 답한 뒤 맨 마지막에 쓴다. 이 파일이 없는 `versions/<ver>` 는 짓다 만 것이므로 지우고 다시 짓는다. 표지가 있는 설치 자리 안에서만 그렇게 한다(IN69).
  - `current`. `versions/<ver>` 를 가리키는 심링크다. Python 흐름만 바꾸고(§4.2 의 8 단계, §4.6) 스크립트는 절대 바꾸지 않는다.
  - 잠금 `rcm-install.lock`. 기다리지 않는 `fcntl.flock` 이고 Python 으로 도는 부분마다 잡는다. 다른 실행이 잡고 있으면 `another rcm-install is running here` 와 함께 종료 1 이다(IN78).
  - 올리기 일지 `upgrade.json`(§4.6). 올리는 동안에만 있다.
  - `worker-binaries/`. 코디네이터 역할에서 쓴다(565).
  - 실행이 성공으로 끝나면 `current` 가 가리키는 버전과 그 앞 버전을 뺀 나머지 `versions/*` 를 지운다. 표지가 있는 설치 자리의 것만 지운다.
- `~/.local/bin/rcm` 은 `…/current/bin/rcm` 을 가리키는 심링크다. 없으면 만들고 이 설치 자리를 가리키는 심링크일 때만 바꾼다. 그 경로에 다른 것(pipx 의 심링크, 파일)이 있으면 그대로 두고 두 경로를 댄 한 줄로 알린다(IN72). `~/.local/bin` 이 `PATH` 에 없으면 `export PATH=…` 한 줄을 찍고 rc 파일은 고치지 않는다.

버린 안은 다섯이다.

- `rcm install` 하위 명령: CLI 계약이 바뀐다. M5y 도 `python -m` 을 골랐다.
- pipx: 올리기에서 바꿔 끼우는 규칙이 없다(operating.md `:1314-1316`).
- `~/.local/share/rcm` 아래에 두기: 서버의 기본 `data_dir` 이고 빌드 머신에서는 운영이며 가드의 대상이다.
- sh 에서 사전 검사 돌리기(`launchctl list | grep`): `scan_services` 의 규칙(F53 · F54)을 한 벌 더 두는 일이고 두 벌은 어긋나게 된다.
- sh 에서 `current` 바꾸기: 설치 프로그램이 만든 서비스가 그 `current` 에서 도는지 sh 는 볼 수 없다(r1a-3).

### 4.2 단계 표

설치 프로그램의 단계다. 단계마다 먼저 상태를 보고 이미 된 것은 건너뛴다. 그래서 다시 실행하면 이어진다. 「누가」 칸의 sh 는 부트스트랩 스크립트이고 py 는 `remote_ci_monitor.install` 이다.

| # | 누가 | 단계 | 실패하면 |
|---|---|---|---|
| 1 | sh | root 가 아니다(`id -u` ≠ 0) | 한 줄, 종료 2, 만든 것 없음(IN32) |
| 2 | sh | `hashlib.scrypt`, `venv`, `ensurepip` 가 있는 Python 3.11.4 이상. `"$PY" -I -c` 로 확인한다(`python3.13 python3.12 python3.11 python3`, `/opt/homebrew/bin`, `/usr/local/bin`, `/Library/Frameworks/Python.framework/Versions/*/bin` 에서 찾는다) | OS 에 맞는 줄(`brew install python@3.12` / python.org 링크 / `sudo apt install python3-venv`), 종료 1, 만든 것 없음(IN44) |
| 3 | sh | WSL 안(`/proc/version` 에 `microsoft`)이고 `--server` 가 없으면 `examples/windows/install-rcm-worker.ps1` 를 가리키는 줄을 찍는다 | `--server` 가 있을 때만 이어 가고 없으면 종료 2(IN46) |
| 4 | sh | `<root>/versions/<ver>/.rcm-install-ok` 가 있으면 그 venv 의 Python 으로 5 단계로 건너뛴다. 없으면 `mktemp -d`(0700)로 폴더를 만들고 `curl --proto '=https' --tlsv1.2 -fsSL` 로 릴리스 JSON `https://api.github.com/repos/monocsp/remote_ci_monitor/releases/tags/v<ver>` 를 받아 `"$PY" -I -c`(json)로 읽는다. 받을 자산은 이름이 정확히 `remote_ci_monitor-<ver>-py3-none-any.whl` 이고 `browser_download_url` 이 `https://github.com/monocsp/remote_ci_monitor/releases/download/v<ver>/` 로 시작하는 것이다. 그 자산을 임시 폴더에 받고 sha256 이 자산의 `digest`(`sha256:<hex>`)와 같은지 본다. 검사한 파일과 설치하는 파일은 같은 파일이다. `--wheel FILE` 이면 받기와 digest 를 건너뛰고 그렇게 말한다 | 자산이 없거나, 주소가 다르거나, digest 가 없거나 다르면 종료 1 이고 임시 폴더 밖에는 아무것도 없다(IN30 · IN75) |
| 5 | py(wheel 위에서, 시스템 Python `-I`) | 인자를 해석한다(모르는 인자는 종료 2, IN29). 임시 폴더 밖에 무엇을 쓰기 전에 사전 검사를 한다. `scan_services` 가 찾은 rcm 서비스 가운데 이 표지의 라벨이 아닌 것이 있으면 종료 1 이고 그 서비스를 지우는 줄을 찍는다(555, IN31 · IN71). 표지가 없으면 **모든** rcm 서비스가 여기에 든다(pipx 로 깐 옛 설치 포함). 이 배치의 서비스 venv 가 editable 이면 종료 2 다(567, IN60). 잠금을 잡는다(IN78). 설치 자리가 없거나 비어 있으면 만들고 표지를 쓴다. 비어 있지 않은데 표지가 없으면 종료 2 다(IN70). 이 단계에서 끝날 때는 언제나 임시 폴더를 지운다 | |
| 6 | py(wheel 위에서) | `versions/<ver>` 에 `.rcm-install-ok` 가 없으면 그 폴더를 지우고 venv 를 만든다. `pip install --no-deps --no-index <wheel>` 을 하고 `__version__` 을 확인한 뒤 `.rcm-install-ok` 를 쓴다. 임시 폴더를 지운다(IN69) | 종료 1, 다시 실행하면 이어진다 |
| 7 | py | `exec <root>/versions/<ver>/venv/bin/python -m remote_ci_monitor.install <args>`. 나머지는 **이** 버전의 모듈이 하고 올리기에서도 그렇다(IN77) | |
| 8 | py | 일지 `upgrade.json` 이 있으면 §4.6 의 다시 실행으로 간다. 표지의 역할이 coordinator 나 coordinator-worker 이고 설치 프로그램이 만든 서비스 파일이 있으면 §4.6 의 올리기로 간다. 표지의 역할이 worker 이고 그 서비스 파일이 있으면 `current` 와 서비스를 그대로 두고 한 줄을 찍는다(568, IN45). 그 밖은 첫 설치다. `current` 를 `versions/<ver>` 로 두고 `~/.local/bin/rcm` 규칙을 따른다(IN72) | |
| 9 | py | 역할: `--role`, 없으면 setup 의 질문(M9 가 들어올 자리, 569) | |
| 10 | py | `World.find_rcm` 에 `current/bin/rcm` 을 주입해 `setup.run` 을 부른다. 코디네이터 역할이면 `World.worker_binaries_dir` 도 주입한다(565). worker · client 가 TTY 에서 `--server` 없이 돌면 고르기 목록이 나온다(556). 믿음은 knock(기본) 또는 `--pair` 로 세운다(558). 짝지은 `worker.toml` 이 이미 있고 hello 가 ok 면 건너뛴다(IN33) | setup 자신의 문구와 종료 코드. 토큰이 발급됐는데 저장하지 못했으면 `_unsaved` 문구, 종료 1(IN35) |
| 11 | py | 코디네이터 역할: `rcmw` 와 `SHA256SUMS` 를 둔다(565, PR4) | 경고 줄을 찍고 계속한다(IN48) |
| 12 | py | 서비스 등록(559): macOS 는 `cp -n` 과 `cmp` 뒤에 `launchctl bootstrap gui/<uid> <plist>`. Linux 는 `systemctl --user daemon-reload`, `enable --now <unit>`. 같은 파일로 이미 로드돼 있으면 건너뛴다 | 종료 1, 칠 줄을 그대로 찍고 파일은 남긴다(IN36) |
| 13 | py | 「됐다」(560). 워커: `pair_state` 판정을 60 초까지 살펴 `the worker is registered with the verified coordinator` 를 기다린다(IN27 · IN37). coordinator · coordinator-worker: 자기 주소(모든 주소에 묶였으면 루프백)의 `GET /api/health` 가 60 초 안에 `version == <ver>` 로 답한다(IN66). client: setup 의 ⑥ 주소 확인을 통과한다 | 종료 1 + 결정 562 의 진단 한 줄 + 로그 경로 |
| 14 | py | M10 이 들어올 자리: M8 에서는 아무것도 하지 않는다(570, IN42) | |
| 15 | py | 워커 역할: 도구 목록(563 · 564, IN39~IN41 · IN62) | 종료 코드를 바꾸지 않는다 |
| 16 | py | 요약: 관찰한 것, 시작 시점(LaunchAgent 이거나 linger 없는 사용자 systemd 면 「starts after you log in」), 옛 `versions/*` 지우기, 지우는 줄(571) | |

### 4.3 `rcm setup` 의 고르기 목록(결정 556 · 557 · 558)

고르기 목록은 역할이 worker 나 client 이고 `World.interactive()` 가 참이며 `--server` 가 없을 때 나온다. TTY 에서 `--knock` 을 줬을 때와 `--pair` 를 줬을 때도 나온다.

검색은 `search_servers(timeout=1.5)` 로 하고 `World.search` 를 거친다. `rcm discover` 와 같은 1.5 초다(`cli.py:4990`). 목록의 한 줄은 아래 모양이다.

```
<n>) <name>  <addresses>  rcm <version it says>
```

`(name, port)` 마다 한 줄이고 그 이름 · 포트로 온 모든 답의 IPv4 를 그 줄에 합친다. `discover` 는 합치지 않으므로 새 동작이다(F9). 이름은 `doctor_core.clean_text` 로 정리한다. `cli._found_where` 가 하는 것과 같다(`cli.py:484-488`). 버전은 TXT 의 `v` 값이며 그 서버가 말한 값이라고 표시한다.

결과는 셋이고 문장은 `core/pick.py` 에 둔다.

- **찾음(한 대 이상).** 목록 뒤에 `number, r to search again, or an address` 를 보인다. Enter 가 1 번을 뜻하는 것은 줄이 하나일 **때만**이다. 그때도 답은 쳐야 한다. Enter 는 사람이 고른 것이다. EOF 는 답이 없는 것이라 종료 2 다(IN2).
- **없음.** `no coordinator answered on this network`(WSL 설치 스크립트와 같은 문구, F14)와 `DISCOVER_ADDRESS_HINT` 를 보이고 WSL 이면 `WSL_MULTICAST_HINT` 도 보인다. 선택지는 `r`, 주소, 빈 답이다. 빈 답은 멈춤이고 종료 2 이며 쓴 것이 없다. M9 가 여기에 선택지를 더한다(569).
- **막힘.** `could not search this network: <ERRNO>` 를 보이고 darwin 이면 `LOCAL_NETWORK_HINT` 도 보인다. 「no coordinator answered」 줄은 절대 내지 않는다. 선택지는 없음과 같다.

고르기 전에는 목록에 있는 어느 서버에도 아무것도 보내지 않는다. hello 도 health 도 knock 도 보내지 않는다. M5t §4.5 의 「첫 실행 안전」이다(`docs/m5t-workplan.md:513`)(IN1).

고른 뒤에는 그 주소가 `args.server` 가 된다. 그다음에는 지금 있는 `--knock --server`(기본) 또는 `--pair --server` 의 절차를 그대로 따른다. knock 은 그 URL 에만 간다. F8 의 동작을 좁힌 것이다(IN11).

바뀌지 않는 것은 아래와 같다.

- 비TTY 는 그대로다. `--server` 가 필요하던 곳은 여전히 필요하고 `--server` 없는 `--knock` 은 LAN 모드다(IN10 · IN14).
- `discover()` 와 `rcm discover` 는 그대로다(LF28). `server = "auto"` 도 그대로다.

M9 PR1 이 머지된 뒤에는 달라지는 것이 하나 있다. 같은 setup 실행에서 M9 의 첫 설치 검색이 이미 돌았으면 목록은 그 결과로 시작하고 `r` 이 다시 찾는다.

Windows 는 M5y PR7 이 Windows 를 연 뒤에 같은 코드 길을 탄다. `World.platform = "win32"` 로 시험한다(IN15).

버린 안은 둘이다.

- 정확히 한 대가 답할 때 저절로 고르기: WSL 설치 스크립트가 그렇게 한다(F14). 그러나 오너의 「와이파이 찾듯이」는 사람이 고르는 목록이고 M5t 의 첫 실행 안전은 확인을 요구한다.
- 찾은 모두에게 knock 하기(F8): 기기 비밀이 답한 모든 곳에 간다.

### 4.4 도구 목록과 코디네이터의 버전(결정 563 · 564)

**서버.** `worker_spec()`(`capabilities.py:375-425`)이 프로브마다 `"reference"` 를 더한다. 값은 `@local` 보고의 값이거나 `null` 이다. 레인이 0 일 때(F25), 보고가 아직 없을 때, 프로브 상태가 ok 가 아닐 때, 보고가 오래됐을 때 `null` 이다. 키를 더하기만 하고 `worker_protocol` 은 2 그대로다. 이 키로 워커 토큰이 코디네이터의 프로브 값(도구 버전 글)을 읽게 된다. `/api/machines` 는 계속 워커 토큰을 거절한다(F24). 이 넓힘은 결정 564 와 Q3 에 적었다.

**doctor(워커 역할).** 프로브마다 `reference` 를 `probes[name]` 에 옮긴다. 최상위에는 새 키 둘을 둔다. 첫째는 `to_install` 이다.

```
to_install: [{"tool", "reason": "missing" or "differs", "presets": [...], "install": str or null, "docs": str or null, "here": str or null, "coordinator": str or null}]
```

항목은 도구로 중복을 접고 이름순으로 정렬한다. `missing` 은 지금 있는 `presets[].missing` 에서 온다. `differs` 는 `reference` 가 null 이 아니면서 이 컴퓨터의 값과 다른 프로브에서 온다. 도구 이름은 프로브 `argv[0]` 의 basename 이다(결정 246). 글은 `clean_text` 로 정리한다.

둘째는 `versions_unknown` 이다.

```
versions_unknown: [{"probe", "why": "old_server" or "no_coordinator_value"}]
```

버전을 견주지 못한 프로브가 모두 여기에 들고 프로브 이름순으로 정렬한다. 명세에 `reference` 키가 없으면 `why` 는 `old_server` 다(IN24). 값이 null 이면 `no_coordinator_value` 다(IN23 · IN63). 두 키 모두 더하기만 하고 `doctor_version` 은 그대로다.

**「다름」 의 뜻.** 「다름」 은 정규화한 프로브 출력이 다르다는 뜻이다(F26). 버전이 같아도 제작사 · 빌드 · OS 글은 다를 수 있다. 그래서 그 줄은 늘 두 값을 보이고 판단은 사람이 한다. 경고일 뿐이다.

**종료 코드.** 그대로다(F30)(IN25).

**설치 프로그램이 찍는 것.** 워커 역할에서 찍는다. 경우는 넷이고 머리 줄은 그 가운데 정확히 하나가 나온다.

`to_install` 에 항목이 있으면 아래 머리 줄 뒤에 항목마다 한 줄을 찍는다(IN39).

```
to install on this machine (from the coordinator's presets):
<tool> — <missing or differs: here <v>, coordinator <v>> — <install text or —>
```

이때 `versions_unknown` 에도 항목이 있으면 아래 줄을 이어서 찍는다.

```
versions not compared with the coordinator: <probes> (<why>)
```

`to_install` 은 비었는데 `versions_unknown` 에 항목이 있고 doctor 가 종료 0 이면 아래 줄을 찍는다. 이때 「nothing to install」 은 절대 내지 않는다(IN62).

```
nothing missing for the coordinator's presets; versions not compared with the coordinator: <probes> (<why>)
```

둘 다 비었고 doctor 가 종료 0 이면 아래 줄을 찍는다(IN41). 빠진 것이 없고 모든 버전을 견줬을 때만 나오는 줄이다.

```
nothing to install for the coordinator's presets
```

doctor 가 종료 3 이거나 명세를 읽지 못했으면 아래 줄을 찍는다(IN40).

```
could not tell what to install (<reason>) — run rcm doctor --role worker
```

`<why>` 에 들어가는 글은 둘이다. `old_server` 면 아래 글이다.

```
the coordinator is older than this rcm — run rcm doctor --role worker after it is upgraded
```

`no_coordinator_value` 면 아래 글이다.

```
the coordinator has no measured value — it has no local lanes, or its probe failed or has not run yet
```

버린 안은 넷이다.

- `/api/machines` 읽기: 워커 토큰을 거절한다(F24).
- 버전 문법(`>=`, 주 버전): 오너가 고르지 않는 한 M5n §13 을 지킨다(Q3).
- 다르면 실패(종료 1): 도구는 관리자의 일이다. 그 워커는 다른 프리셋을 받을 수 있다.
- 레인이 0 인 코디네이터에서 `reference` 만을 위해 프로브 재기: `@local` 보고가 생기면 `@local` 이 일을 받을 수 있는 것처럼 보인다(`capabilities.py:451-454` 의 docstring, M5t-a §3 C6). 그것을 바꾸는 일은 M8 의 범위 밖이다.

### 4.5 운영자 손 없이 Rust 바이너리 두기(결정 565)

코디네이터 역할을 설치할 때만 한다. 코디네이터의 OS 는 가리지 않는다. 이 자산은 `aarch64-apple-darwin` 워커에게 내줄 것이기 때문이다(F33).

- **받기.** 설치 프로그램 자기 태그의 `rcmw-aarch64-apple-darwin` 과 `SHA256SUMS` 를 curl 로 받는다. 자산 규칙은 wheel 과 같다(정확한 이름, https, 주소 앞부분). 받는 때가 설치할 때이고 실행 중이 아니므로 결정 382 는 지켜진다. 설치할 때 GitHub 에서 받아도 되는지는 ⛔ Q6 이다. `SHA256SUMS` 는 API `digest` 로 검사하고 바이너리는 `SHA256SUMS` 의 `aarch64-apple-darwin/rcmw` 줄로 검사한다.
- **키.** `worker_binaries_dir = "~/.local/share/rcm-install/worker-binaries"` 는 setup 이 쓰는 **새** `server.toml` 에 들어간다. 새 `World.worker_binaries_dir` 필드와 `core.setup.server_toml` 의 `worker_binaries_dir` 키워드 인자를 거친다. 필드의 기본값은 None 이고 그때 setup 은 지금 쓰는 그대로 쓴다. `server_toml` 은 `set_value(…, commented=True)` 로 템플릿에 하나 있는 `# worker_binaries_dir = …` 줄을 살린다(F56). 그래서 `setup.py` 와 `core/setup.py` 는 PR4 의 shared 파일이다. 기존 `server.toml` 에 자기 `worker_binaries_dir` 이 있으면 그 폴더를 쓴다. 키가 없는 기존 파일은 고치지 않고 더할 줄을 찍는다(IN52).
- **두기.** `<worker_binaries_dir>/<ver>/aarch64-apple-darwin/rcmw`(0755, 사용자 소유)와 `<ver>/SHA256SUMS` 에 둔다. 파일마다 같은 폴더에 새 임시 이름으로 쓴 뒤(`O_EXCL`) 이름을 바꾼다. 설치 자리 아래 그 경로의 폴더 가운데 하나라도 심링크이거나 사용자 소유가 아니면 두지 않고 경고한다. 코디네이터를 시작하거나 다시 시작하기 전에 둔다. 서버가 기동 때 그 폴더를 읽기 때문이다(F35).
- **macOS 격리 속성.** curl 로 받은 파일에는 격리 속성이 붙지 않을 것으로 본다(브라우저로 받은 파일에는 붙는다, `docs/configuration.md:1701-1703`). 재 본 값은 아니다: `—`. PR4 가 `xattr -l` 로 확인하고 `com.apple.quarantine` 이 있으면 지운다.
- **실패.** digest, 합, 쓰기, 경로 규칙 가운데 하나가 실패하면 아무것도 두지 않고 `Rust workers will run the Python worker until …` 줄을 찍는다. 설치는 계속되고 종료 코드는 그대로다. rcmw 는 선택 사항이다: 404 면 Python 워커로 간다(F33)(IN48).
- **이 바이너리는 무엇인가.** 코디네이터는 이 바이너리를 모든 macOS arm64 Rust 워커에게 내준다. 그래서 그 워커 모두에서 돈다. 신뢰의 뿌리는 wheel 과 같다(GitHub 계정, §9).

버린 안은 넷이다.

- wheel 에 `rcmw` 를 싣기: wheel 은 `py3-none-any` 이고 서버가 다시 지어 모든 세션에 내준다(`clientwheel.py`). target 도 하나뿐이다.
- 서버가 기동 때 GitHub 에서 받기: 결정 382 에 어긋난다.
- 워커가 GitHub 에서 받기: 결정 382 에 어긋난다. 그리고 결정 370 은 다른 target 을 Python 에 둔다.
- setup 이 `server.toml` 을 쓴 뒤에 설치 프로그램이 그 파일을 고치기: 알리지 않고 설정을 고치는 일이다.

### 4.6 줄을 다시 실행해 코디네이터 올리기(결정 566 · 567)

올리기는 §4.2 의 8 단계에서 두 조건이 모두 맞을 때 적용한다. 표지의 역할이 coordinator 나 coordinator-worker 여야 한다. 그리고 `scan_services` 가 찾은 설치된 서비스 파일이 `<root>/versions/` 아래의 venv 를 돌리고 editable 체크아웃이 없어야 한다(F54). 돌고 있는 프로세스가 아니라 서비스 파일을 읽으므로 정지한 서비스도 통과한다. editable 이거나 다른 배치면 아래 줄과 함께 종료 2 다(IN60).

```
this coordinator was not installed by rcm-install — follow docs/operating.md «Upgrade»
```

순서는 아래와 같다. 새 버전의 모듈이 이 순서를 실행한다(§4.2 의 7 단계, IN77). 큐를 멈추는 것(pause)과 서비스를 정지하는 것(stop)은 다른 일이다.

1. 새 wheel 을 받아 검사하고 `versions/<new>` 를 짓는다(§4.2 의 4~6 단계). 아직 아무것도 멈추거나 정지하지 않았다. 실패하면 종료 1 이고 옛 버전이 계속 돈다(IN59).
2. admin 토큰을 `RCM_TOKEN` 에서 얻는다. 없으면 `client.toml` 의 토큰을 쓴다. `GET /api/whoami` 가 `admin: true` 라고 답해야 한다(F51). 아니면 큐를 멈추기 전에 종료 1 이다(IN56).
3. `scheduled` 잡을 시각과 함께 한 번 나열한다. 마지막 확인과 정지 사이에 올리기 시작한 잡은 정지가 취소한다는 것도 말한다(F61).
4. 일지 `upgrade.json` 을 쓴다. 모양은 `{"v": 1, "from", "to", "stage", "paused_by_installer", "paused_at", "db_user_version"}` 이다. 임시 파일에 쓰고 fsync 한 뒤 이름을 바꾼다. 아래에서 `stage` 가 바뀔 때마다 그 전에 이렇게 쓴다. 이어서 `/api/status.paused` 를 읽는다. null 이면 `POST /pause` 를 보내고 `paused_by_installer = true` 와 돌려받은 `paused.at` 을 적는다(F50). null 이 아니면 `false` 를 적는다.
5. `stage` 는 `waiting` 이다. `running`, `cancelling`, `uploading` 인 잡이 없을 때까지 `/api/status` 를 살핀다. 기본은 시한이 없다. Ctrl-C 를 받으면 자기가 멈춘 큐일 때 resume 하고 일지를 지운 뒤 종료 130 이다.
6. `stage` 는 `stopping` 이다. 마지막 확인 바로 뒤에 서비스를 정지한다. 여기서부터 9 번까지 받은 SIGINT 는 서비스를 시작할 때까지 보류한다. 프로세스가 죽는 경우는 일지가 맡는다.
7. `db_header_version`(F43 · F49)의 값을 `db_user_version` 으로 적는다. 정수이거나 null 이다.
8. `stage` 는 `switched` 다. `current` 를 `versions/<new>` 로 바꾼다.
9. `stage` 는 `started` 다. 서비스를 시작하고 `/api/health.version == <new>` 를 60 초까지 기다린다.
10. ok 면 resume 한다. `paused_by_installer` 이고 `/api/status.paused.at` 이 여전히 `paused_at` 과 같을 때만 한다(IN55). 그 사이 다른 사람이 다시 건 멈춤은 그대로 둔다. 그다음 일지를 지우고 종료 0 이다.

시작이 실패했을 때, 곧 60 초 안에 `/api/health` 가 `<new>` 로 답하지 않았을 때는 DB 헤더를 보고 셋으로 가른다.

- 적어 둔 `db_user_version` 이 정수이고 `db_header_version` 이 지금도 같은 정수를 돌려주면 `current` 를 `<from>` 으로 되돌리고 옛 빌드를 시작한다. 옛 빌드의 `/api/health` 를 기다리고 자기가 멈춘 큐면 resume 하고 일지를 지운다. 서버 로그의 끝부분과 함께 종료 1 이다(IN58). 스키마 번호가 같으면 옛 빌드가 그 DB 를 연다.
- 두 값 가운데 하나라도 None 이면 모르는 것이다. `-wal` 이 비어 있지 않을 때가 그 예다(F49). 되돌리지 않고 종료 1 이며 일지를 남긴다. operating.md «Going back» 의 줄을 찍는다(IN57).
- 번호가 바뀌었으면 새 빌드가 마이그레이션한 것이다. 옛 빌드가 그 DB 를 거절하므로 되돌리지 않는다. 종료 1 이고 일지를 남기며 «Going back» 의 줄을 찍는다(IN76).

일지가 남아 있는 채로 다시 실행할 때가 있다. 실행이 죽었거나 실패한 뒤다. 그때는 아래 셋으로 가른다.

- `to` 가 이 스크립트의 버전과 다르면 종료 2 이고 아무것도 바꾸지 않는다(IN79). 이때 찍는 줄은 `an upgrade to <to> was interrupted here — run the v<to> line again` 이다.
- `stage` 가 `waiting` 이거나 그 앞이면 큐의 멈춤부터 본다. `paused_by_installer` 이고 `paused.at == paused_at` 이면 여전히 자기가 건 멈춤이다. 큐가 이제 멈춰 있지 않으면 다시 멈추고 자기 것으로 적는다. 그다음 5 번부터 이어간다(IN64).
- `stage` 가 `stopping`, `switched`, `started` 가운데 하나면 `current` 가 아직 `versions/<to>` 가 아닐 때 바꾸고 서비스가 로드돼 있지 않으면 시작한다. 그다음 9 번부터 이어간다(IN65).

설치 프로그램은 홀드를 풀지 않는다. 도는 잡이 0 이 될 때까지 기다리므로 돌고 있는 irreversible 잡도 그 기다림에 든다(IN54). 새 버전의 Rust 바이너리는 재시작 전에 둔다(§4.2 의 11 단계).

버린 안은 여섯이다.

- 새 릴리스가 나오면 자동으로 올리기: 결정 30 · 382 에 어긋나고 사람의 잡 밑에서 재시작하게 된다.
- 큐를 멈추지 않고 정지하기: 확인과 정지 사이에 잡이 시작될 수 있고 그러면 `lost` 다(operating.md 3 단계).
- `rcm gc --dry-run` 을 반드시 거치게 하기: 따로 된 venv 와 운영 설정이 필요하다. 줄로 권하기만 한다.
- 「내가 멈췄다」 를 메모리에만 두기: 프로세스가 죽으면 큐가 멈춘 채 남고 서비스도 내려가 있을 수 있다(r1b-2).
- 돌고 있는 프로세스로 관문을 판정하기: 정지한 서비스가 관문을 통과하지 못한다(r1b-2).
- 헤더를 읽을 수 없는데 되돌리기: 모르는 것은 「그대로」 가 아니다(PLAN 「fail-open 금지」).

### 4.7 워커에서 더 새 태그의 줄을 실행할 때(결정 568)

설치 프로그램이 만든 워커 서비스 파일이 있으면 `versions/<new>` 는 설치할 수 있지만 `current` 와 서비스는 바꾸지 않는다. `the worker follows the coordinator's version by itself` 줄을 찍는다. M5y §4.12 의 규칙이다(`docs/m5y-workplan.md:719-724`)(IN45).

### 4.8 실패 진단 줄(결정 562)

「됐다」 확인(§4.2 의 13 단계)이 실패하면 본 것에 따라 서로 다른 한 줄을 낸다. 줄은 영어 초안이다.

| 본 것 | 줄(초안, 영어) |
|---|---|
| darwin 에서 워커 로그에 `EHOSTUNREACH` / `No route to host` 가 있다 | `macOS blocks this worker's network access: allow <program> in System Settings > Privacy & Security > Local Network, then run this again`(program 은 `current` 의 인터프리터 또는 `rcmw`) |
| `launchctl bootstrap` 이 실패하고 GUI 세션이 없다 | `launchd did not load the service (no login session here?): log in on this Mac and run: <line>` |
| `systemctl --user` 에 버스가 없다 | `no user service manager here: <LINGER_LINE>, then run this again` |
| `pair_state` 의 이유 | `pair_state.py:92-111` 의 `reason_text` 를 그대로 |
| 워커: 60 초 동안 아무것도 없다 | `the worker did not register within 60 seconds — log: <path>; last lines: …`(비밀 없음: AGENTS 규칙대로 로그에는 이미 비밀이 없다) |
| 코디네이터: 60 초 안에 `/api/health` 가 `<ver>` 로 답하지 않는다 | `the coordinator did not answer on <url> within 60 seconds — log: <path>; last lines: …` |

### 4.9 가드(결정 572)

`tools/guard_production.py` 에 규칙을 더한다. 운영 설치가 있는 컴퓨터에서 설치 프로그램을 **실행하는** 명령을 거절한다. 거절하는 모양은 넷이다.

- 셸 낱말(`sh`, `bash`, `zsh`, `dash`, `ksh`) 뒤에 `rcm-install.sh` 로 끝나는 경로가 오는 명령. 옵션이 `-n`(문법 검사) 하나뿐이면 거절하지 않는다.
- `rcm-install.sh` 로 끝나는 경로가 명령 낱말인 명령.
- `rcm-install.sh` 로 끝나는 URL 을 받아(`curl`, `wget`) 셸 낱말로 넘기는 명령.
- `python…` 에 `-m remote_ci_monitor.install` 을 준 명령.

이름을 대거나 읽기만 하는 명령은 통과한다. `cat`, `less`, `grep`, `shellcheck`, `sh -n`, 그 파일의 `git diff` 와 `git show` 가 그렇다(IN68). 허용하는 길은 없다. 에이전트는 그 컴퓨터에서 설치 프로그램을 실행하지 않는다. 시험은 가짜 서비스 관리자와 임시 `HOME` 을 쓰고 서비스 스캔을 주입한다(§7.3).

### 4.10 M9 · M10 이 들어올 자리(결정 569 · 570)

- M9: §4.2 의 9 단계(역할)와 §4.3 「없음」 화면의 선택지다. M8 의 동작은 `--role` 또는 setup 의 기존 질문이다. 선택지는 `r`, 주소, 멈춤이다.
- M10: §4.2 의 14 단계다. M8 은 `~/.ssh` 아래의 어느 것도 바꾸지 않고 원격 로그인(Remote Login)이나 sshd 를 켜지 않는다(IN42).

### 4.11 얼리는 계약

| 계약 | 바뀌는 것 |
|---|---|
| `/api/status` `schema_version` | 없음 |
| DB 버전 · 마이그레이션 | 없음(`DB_VERSION = 27`, F42) |
| 워커 프로토콜 | 없음(2) |
| 전송 형식 | `GET /worker/spec` 의 `probes[].reference`(문자열 또는 null). 더하기만 한다 |
| doctor JSON | `to_install`, `versions_unknown`(새 최상위 키), `probes[name].reference`. 더하기만 하고 `doctor_version` 은 그대로다 |
| CLI | `rcm` 의 명령과 플래그: 없음. `rcm setup` 의 대화형 문구: 고르기 목록(뒤집음, 556). 설치 프로그램의 플래그(§4.1: sh 의 `--wheel`, py 의 플래그 여섯)와 종료 코드 0 · 1 · 2 · 130(561)은 새 계약이다 |
| 설정 키 | 새 키 없음. `worker_binaries_dir` 은 설치 프로그램이 요청하면 setup 이 새 `server.toml` 에 적는다 |
| 설치 프로그램의 상태 파일 | `rcm-install.json`, `upgrade.json`, `rcm-install.lock`, `.rcm-install-ok`. 설치 프로그램 안에서만 쓰고 공개 계약이 아니다 |
| 릴리스 | `release.yml` 은 바꾸지 않는다. 릴리스 커밋이 스크립트의 버전을 찍는다(575) |

## 5. 작업 분할과 병렬

PR0 은 이 명세 PR 이고 구현은 PR 다섯으로 나눈다. 「owns」 는 그 PR 만 고치는 파일이고 「shared」 는 다른 PR 이나 다른 세션과 함께 고치는 파일이다. 레인 칸의 `full` 은 실기와 엣지 점검까지 하는 전체 레인이다. 레인은 추천이며 오너의 답을 기다린다(⛔ Q5, 결정 577).

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 같이 도는 것 | owns | shared · 머지 순서 | 레인 추천 |
|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m8-one-step-install-workplan` | 이 명세 + PLAN E1~E4 | — | 0 | — | `docs/m8-workplan.md` | `PLAN.md` | — |
| PR1 | `feat/setup-pick-coordinator-from-list` | `mdns.search_servers`(M9 PR1 과 같은 서명) · `core/pick.py` · setup 의 고르기 목록(§4.3) · 문서 | PR0 머지 | 1 | PR2 | `src/remote_ci_monitor/core/pick.py`(새) · `tests/test_pick_m8.py`(새) · `tests/test_setup_pick_m8.py`(새) | `src/remote_ci_monitor/mdns.py`(더하기만 — `search_servers` · `ServerSearch` 는 M9 PR1 과 같다: M9 PR1 이 먼저 머지됐으면 그것을 쓰고 주소 합치기만 더한다, 아니면 같은 서명으로 만들고 M9 PR1 이 맞춘다) · `src/remote_ci_monitor/setup.py`(`World.search` 는 M9 PR1 과 같은 필드. M5y PR6 · M9 PR1 과 겹침 — 늦게 머지하는 쪽이 dev 를 받아 맞춘다) · `docs/usage.md` · `docs/usage.ko.md` · `docs/operating.md`(「Set a machine up」) · `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만 | full — 보안: 기기 비밀과 코드 증명이 어느 서버로 가는지 정한다 · 첫 실행 안전 |
| PR2 | `feat/doctor-lists-tools-to-install` | `/worker/spec` `probes[].reference` · doctor `to_install` · `versions_unknown` · 비교(§4.4) | PR0 머지 | 1 | PR1 | `tests/test_tool_versions_m8.py`(새) | `src/remote_ci_monitor/capabilities.py`(`worker_spec` 만, M7 과 겹칠 수 있음) · `src/remote_ci_monitor/doctor.py` · `src/remote_ci_monitor/core/doctor.py`(둘 다 M5y PR6 와 겹침 — 늦게 머지하는 쪽이 맞춘다) · `rust/rcmw/src/client.rs`(시험 하나 더하기만) · `docs/configuration.md`(`[[tools]]` · 프로브) · `docs/operating.md`(「rcm doctor」) · `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만 | full — wire: `/worker/spec` 키 |
| PR3 | `feat/install-script-for-worker-and-client` | `rcm-install.sh` · `install.py`(`bootstrap` 포함) · `core/install.py` · 거절 · 표지 · 잠금 · 등록 · 「됐다」 · 도구 목록 · 가드(§4.1 · 4.2 · 4.7~4.10) · 사용 문서 · 판 맞춤 시험 | PR1 · PR2 머지 | 2 | — | `examples/install/rcm-install.sh`(새) · `src/remote_ci_monitor/install.py`(새) · `src/remote_ci_monitor/core/install.py`(새) · `tests/test_install_m8.py`(새) · `tests/test_install_script_m8.py`(새) · `tests/test_guard_install_m8.py`(새) · `tests/test_docs_m8_install_version.py`(새) | `tools/guard_production.py`(더하기만) · `README.md` · `README.ko.md` · `docs/usage.md` · `docs/usage.ko.md` · `docs/operating.md` · `docs/commands.md` · `docs/commands.ko.md` · `CONTRIBUTING.md`(「Releasing」 에 스크립트 판 — M5y PR9 도 같은 절에 ps1 판을 더한다, 더하기만 · 순서 없음) · `PLAN.md`(E5) · `CHANGELOG.md` · `scripts/mutcheck.py` · `tests/doc_readers.txt` 더하기만 | full — 보안: 받은 파일 설치 · 서비스 등록 · 가드 훅 · 짝짓기 |
| PR4 | `feat/install-places-rust-worker-binaries` | 코디네이터 역할 설치 · 「됐다」 health 확인 · setup 이 `worker_binaries_dir` 을 새 `server.toml` 에 적기 · `rcmw` 두기(§4.5) | PR3 머지 | 3 | — | `tests/test_install_coordinator_m8.py`(새) | `src/remote_ci_monitor/install.py` · `src/remote_ci_monitor/core/install.py`(PR3 다음, 이어서) · `src/remote_ci_monitor/setup.py`(`World.worker_binaries_dir`) · `src/remote_ci_monitor/core/setup.py`(`server_toml` 의 `worker_binaries_dir` 인자)(둘 다 M5y PR6 · M9 PR1 · M9 PR4 와 겹침 — 늦게 머지하는 쪽이 맞춘다) · `docs/configuration.md`(「worker_binaries_dir」) · `docs/operating.md` · `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만 | full — 보안: 워커에게 내줄 바이너리를 둔다 |
| PR5 | `feat/install-upgrades-the-coordinator` | 메인 다시 실행 = 올리기 · 일지(`upgrade.json`) · 되돌리기(§4.6) · 실기 스크립트 | PR4 머지 | 4 | — | `tests/test_install_upgrade_m8.py`(새) · `tests/test_e2e_install_upgrade_m8.py`(새) · `tests/m8_release_fixture.py`(새, 시험 도우미) · `scripts/acceptance/m8_live.py`(새) | `src/remote_ci_monitor/install.py` · `src/remote_ci_monitor/core/install.py`(PR4 다음) · `docs/operating.md`(「Upgrade」) · `CHANGELOG.md` · `scripts/mutcheck.py` 더하기만 | full — 재시작 · 신호 · DB 헤더로 되돌리기 판단 |

머지 순서는 PR0, PR1 과 PR2(둘은 서로 아무 순서), PR3, PR4, PR5 다. PR3~PR5 는 `install.py` 와 `core/install.py` 를 함께 고치므로 차례로 간다.

PR 하나만 머지된 상태에서 바뀌는 것은 아래와 같다.

- PR1 은 setup 의 대화형 문구만 바꾼다. `--server` 없이 도는 worker · client 가 대상이다.
- PR2 는 키만 더한다.
- PR3 은 새 파일을 더한다. README 에 한 줄이 들어가기 전에는 그 파일을 부르는 것이 없다(결정 575).
- PR4 는 setup 에 필드를 하나 더하는데 그 기본값은 아무것도 바꾸지 않는다. 설치 프로그램이 코디네이터 역할로 돌 때만 움직인다.
- PR5 는 설치 프로그램을 코디네이터에서 다시 실행할 때만 움직인다.

다른 세션과 함께 고치는 파일은 아래와 같다. 메인 세션이 M9 세션과 M5y 세션에 이 내용을 알린다.

- M9(명세는 커밋 `e749d38e`, 머지 전, F58): M9 의 PR1 이 `mdns.search_servers` · `ServerSearch` · `World.search` 를 §4.1 의 서명(F58)으로 정의하고 「PR1 먼저」 라고 적는다. 기본은 **M9 PR1 이 M8 PR1 보다 먼저 머지되는 것**이다. 그러면 M8 PR1 은 그것들을 다시 쓰고 주소 합치기만 더한다. M9 의 명세가 아직 머지되지 않았는데 M8 PR1 이 준비되면 M8 PR1 이 정확히 그 서명으로 정의하고 M9 PR1 이 그 위에 맞춘다. M9 PR4(`become-coordinator`)는 M8 PR3 이 먼저 머지됐으면 PR3 의 서비스 등록을 다시 쓴다(`docs/m9-workplan.md:589`).
- M5y: `setup.py` · `doctor.py` · `core/doctor.py` 는 M5y PR6 와 겹친다. M5y PR9 의 시작 조건에는 M8 PR1 이 들어 있지 않다(F59). 늦게 머지하는 쪽이 맞춘다. 둘 다 머지되면 고르기 목록이 PR9 의 setup 호출에 이른다. `CONTRIBUTING.md` 「Releasing」 은 M5y PR9 와 함께 고치고 서로 더하기만 한다.
- M7: `capabilities.py` 는 M7 이 `worker_spec` 을 건드리면 겹친다. `cli.py` 는 M5z PR1 과 M5y PR7 이 맡고 M8 은 고치지 않는다.

`PLAN.md` 는 아래 줄을 고친다.

| # | 자리 | 고침 | PR |
|---|---|---|---|
| E1 | `PLAN.md:1` | 판 줄을 머지 순서로 다음 번호로 | PR0 |
| E2 | `PLAN.md:20` 뒤(v2.19 문단 다음, 다른 1.0.0 명세가 먼저 들어왔으면 그 뒤) | M8 문단: 명세, 결정 550~578, DB 그대로 | PR0 |
| E3 | M5z 마일스톤 줄(`PLAN.md:648`) 뒤 | M8 마일스톤 줄 | PR0 |
| E4 | 결정 번호 문단(`PLAN.md:772` 근처) | 550~578 은 `docs/m8-workplan.md` §11 | PR0 |
| E5 | 「패키지·모듈 구조」(`PLAN.md:545`) | `install.py` · `core/install.py` · `core/pick.py` · `examples/install/` | PR3 |

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 · `tools/scenario_trace.py docs/m8-workplan.md` | PR0 | — | [ ] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 | PR0 | 0 | [ ] |
| 2 | 결정 페이지: Q1~Q4 · Q6 + 레인(Q5) · 답을 §11 에 | — | 1 | [ ] |
| 3 | PLAN E1~E4 · 마지막 라운드 · PR0 머지 | PR0 | 2 | [ ] |
| 4 | `search_servers`(M9 PR1 과 순서 맞춤) · `core/pick.py` · setup 고르기 목록 | PR1 | 3 | [ ] |
| 5 | 고르기 목록 문서(영 · 한) | PR1 | 4 | [ ] |
| 6 | `/worker/spec` `reference` · Rust 무시 시험 | PR2 | 3 | [ ] |
| 7 | doctor `to_install` · `versions_unknown` · 비교 · 문서 | PR2 | 6 | [ ] |
| 8 | `rcm-install.sh` · 임시 폴더 · digest · root · Python 찾기 · `bootstrap` 거절 · 표지 · 잠금 · venv | PR3 | 4 · 7 | [ ] |
| 9 | `install.py` setup 호출 · 등록 · 60초 확인 · 진단 줄 | PR3 | 8 | [ ] |
| 10 | 도구 목록 절 · M9 · M10 자리 · 지우는 줄 | PR3 | 9 | [ ] |
| 11 | 가드 규칙 · README 한 줄 자리 · CONTRIBUTING 「Releasing」 · 판 맞춤 시험 · PLAN E5 | PR3 | 9 | [ ] |
| 12 | 실기: macOS 와 Linux 각 한 대, 헤드에서 지은 wheel 을 `--wheel` 로(IN26 · IN37) | PR3 | 10 · 11 | [ ] |
| 13 | 코디네이터 역할 설치 · health 확인 · setup 의 `worker_binaries_dir` · `rcmw` 두기 · 문서 | PR4 | 12 | [ ] |
| 14 | 메인 올리기 · 일지 · 되돌리기 · 문서 | PR5 | 13 | [ ] |
| 15 | 실기: 도는 잡 · 홀드 · Python 서브 따라감 · Rust 서브 따라감(IN49 · IN53 · IN54 · IN61) | PR5 | 14 | [ ] |
| 16 | PR 마다: 변이(§7.2)가 들어갔고 빨개진다 | PR1~PR5 | — | [ ] |
| 17 | PR 마다: 기존 시험의 단언이 약해지지 않았다(뒤집는 결정의 단언만 고친다) | PR1~PR5 | — | [ ] |
| 18 | 릴리스(메인 세션): 스크립트 판 · README 한 줄 · dev→main 개인정보 점검(§8) | 릴리스 | 12~15 | [ ] |
| 19 | 릴리스 뒤 실기: README 의 한 줄 그대로, digest 길(IN67) | 릴리스 | 18 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 scenario-author 가 쓴 표를 바탕으로 만들었다. 거기서 바뀐 것은 §12 에 있다. 「확인할 결과」 나 「어디서」 칸이 `(live)` 로 끝나는 행은 실기로 증명한다.

<!-- scenario-prefix: IN -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| IN1 | [목록 · 한 대] TTY 에서 `rcm setup --role worker`(`--server` 없음), mDNS 에 코디네이터 한 대가 답한다 | 목록에 그 한 줄(이름 · 주소 · 그 서버가 말한 판)이 나오고, 사람이 답하기 전까지 그 주소로 간 HTTP 요청(hello · health · knock)이 0 건이다 | 단위(가짜 응답기 · 가짜 서버 요청 기록) | PR1 |
| IN2 | [혼자 고르지 않음] 한 대만 보이는데 답이 EOF 다 | 종료 2 이고 쓴 파일이 0 이다(한 대여도 저절로 고르지 않는다) | 단위 | PR1 |
| IN3 | [여러 대] 세 대가 답하고 2 를 고른다 | 세 줄이 나오고, knock 신청이 간 URL 이 2 번 줄의 주소 하나뿐이다 | 단위 | PR1 |
| IN4 | [한 대가 두 번] 같은 `(이름, 포트)` 가 두 인터페이스에서 서로 다른 주소로 답한다 | 한 줄로 나오고 그 줄에 주소 둘이 적힌다(`discover` 는 합치지 않으므로 `search_servers` 가 합친다) | 단위 | PR1 |
| IN5 | [아무도 없음] 검색이 성공했고 답이 0 건이다 | `no coordinator answered on this network` 와 `--server http://<address>:8787` 안내가 나오고, 「검색이 막혔다」 문장은 나오지 않는다 | 단위 | PR1 |
| IN6 | [다시 찾기] 0 건 화면에서 `r` 을 치고, 그 사이 응답기 하나가 뜬다 | 같은 화면에 그 서버 한 줄이 나온다 | 단위 | PR1 |
| IN7 | [검색이 막힘] 소켓이 `EHOSTUNREACH` 로 실패한다(darwin) | `could not search this network: EHOSTUNREACH` 와 Local Network 안내가 나오고 `no coordinator answered` 는 나오지 않는다 | 단위(가짜 소켓 errno) | PR1 |
| IN8 | [막힘 뒤 주소] 막힌 화면에서 주소를 친다 | knock 신청이 그 주소로 가고 설정의 `server` 가 그 주소다 | 단위 | PR1 |
| IN9 | [WSL] `in_wsl` 이 참이고 0 건이다 | `WSL_MULTICAST_HINT` 문장이 나온다 | 단위(가짜 `/proc/version`) | PR1 |
| IN10 | [비TTY] TTY 가 아니고 `--pair` 에 `--server` 가 없다 | mDNS 질의 0 번, 종료 2, 쓴 파일 0 이다 | 단위 | PR1 |
| IN11 | [가짜를 고름 · knock] 고른 서버가 코드를 모르는 가짜다(다른 응답기도 목록에 있다) | 기기 비밀이 실린 요청이 고른 가짜 하나에만 가고, `worker.toml` 쓰기가 0 이다 | 단위 · e2e(시험 서버, 포트 8790~8899, `advertise = false`) | PR1 |
| IN12 | [가짜를 고름 · pair] `--pair` 로 고른 서버가 다른 `pair.key` 를 가진다 | 종료 1, 설정 쓰기 0, 가짜가 받은 요청에 토큰 · `pair_secret` 이 0 번이다 | 단위 | PR1 |
| IN13 | [목록 글 정리] TXT 이름에 ESC · 줄바꿈 · bidi 제어 글자가 있다 | 목록 줄에 그 글자들이 없다(`clean_text` 로 정리) | 단위 | PR1 |
| IN14 | [비회귀] PR1 뒤 `rcm discover`(JSON 키 `name host port ips address version lanes`, 없으면 종료 1), `server = "auto"`, 비TTY `--knock` LAN 모드, `--role … --yes` | 기존 시험(`tests/test_cli_discover.py` · `tests/test_mdns_knock.py` · `tests/test_knock_client.py` · `tests/test_setup.py` · `tests/test_setup_knock.py` · `tests/test_follow_cli.py`)의 단언이 바뀌지 않고 초록이다 | 기존 시험 · 단언 diff | PR1 |
| IN15 | [Windows 흐름] `World.platform = "win32"`, TTY, `--knock`, `--server` 없음 | IN1 과 같은 목록이 나온다 | 단위 | PR1 |
| IN16 | [기준값] 로컬 레인이 있는 코디네이터의 `@local` 프로브 값이 `Flutter 3.47.8` 이다 | `GET /worker/spec` 의 그 프로브 `reference` 가 `Flutter 3.47.8` 이다 | 단위 | PR2 |
| IN17 | [기준값 없음] 로컬 레인이 0 인 코디네이터 | 모든 프로브의 `reference` 가 null 이다 | 단위 | PR2 |
| IN18 | [옛 워커] `reference` 가 든 명세를 옛 doctor 파서와 `rcmw` 가 읽는다 | 둘 다 오류 없이 읽는다(Python `parse_spec`, cargo 시험) | 단위 | PR2 |
| IN19 | [빠진 도구] 프리셋이 `flutter` · `java` 를 요구하고 `[[tools]]` 에 `darwin` 문구가 있다. 이 머신(darwin)에 둘 다 없다 | `to_install` 에 두 항목이 `reason: missing` 과 그 `darwin` 문구로 있다 | 단위 | PR2 |
| IN20 | [문구 없음] `[[tools]]` 에 없는 도구가 빠졌다 | 그 항목의 `install` 이 null 이다(지어내지 않는다) | 단위 | PR2 |
| IN21 | [다른 OS 문구] Windows 워커이고 그 도구의 문구가 `darwin` 뿐이다 | `install` 이 null 이다(`any` 가 있으면 `any`) | 단위 | PR2 |
| IN22 | [판이 다름] 이 머신의 프로브 값이 `reference` 와 다르다 | 그 도구가 `reason: differs` 로, `here` 와 `coordinator` 두 값과 함께 있다 | 단위 | PR2 |
| IN23 | [기준을 모름] `reference` 가 null 이다 | 그 프로브는 `to_install` 에 `differs` 로 들지 않고 「같다」 로도 세지 않는다 | 단위 | PR2 |
| IN24 | [옛 서버] 명세에 `reference` 키가 없다 | 모든 프로브가 `versions_unknown` 에 `why: old_server` 로 있다 | 단위 | PR2 |
| IN25 | [종료 코드 그대로] 같은 머신 · 같은 명세에서 `to_install` · `versions_unknown` 이 있을 때와 없을 때 | doctor 의 종료 코드가 같다 | 단위 | PR2 |
| IN26 | [한 줄 설치 · macOS · Linux] 빈 새 기기에서 PR 헤드의 `rcm-install.sh` 를 헤드에서 지은 wheel 과 `--wheel` 로 실행하고, 목록에서 고르고 코드를 친다 | 서비스가 로드되고 `rcm machines` 에 그 레인이 보이고 그 서브로 보낸 잡이 `succeeded` 다 (live) | 실기(macOS 한 대 · Linux 한 대) | PR3 |
| IN27 | [「됐다」 · 워커] 가짜 서비스 관리자 · 가짜 코디네이터, `pair_state` 가 60 초 동안 registered 가 아니다 | 종료 1 이다. registered 가 되는 경우에만 종료 0 이다 | 단위(주입 시계) | PR3 |
| IN28 | [비밀] 설치를 끝까지 돈다(워커 · 클라이언트) | stdout · stderr · 설치 로그 · 띄운 프로세스의 argv 에 토큰 · `pair_secret` · `knock_secret` · 코드가 0 번 나온다 | 단위 | PR3 |
| IN29 | [코드 플래그 없음] `--code ABCDE-FGHJK` 를 준다 | 종료 2, 설치 자리가 생기지 않고 임시 폴더가 지워진다 | 단위 | PR3 |
| IN30 | [wheel 지문] 받은 wheel 의 sha256 이 API `digest` 와 다르다 | 종료 1, 설치 자리가 생기지 않는다(있던 `current` 는 그대로) | 단위(sh, PATH 의 가짜 `curl`) | PR3 |
| IN31 | [다른 rcm 서비스] 이 컴퓨터에 다른 라벨의 rcm 서비스가 있다(운영 빌드 머신 모양) | 종료 1, 그 서비스 파일 · 설정 · `data_dir` 의 바이트가 그대로이고 `~/.local/share/rcm-install` 이 생기지 않는다 | 단위(주입한 서비스 스캔) | PR3 |
| IN32 | [root] `id -u` 가 0 이다 | 종료 2, 만든 파일 0 이다 | 단위(sh, 가짜 `id`) | PR3 |
| IN33 | [다시 실행 · 다 됨] 다 끝난 기기에서 같은 줄을 다시 실행한다 | 종료 0, `worker.toml` · 서비스 파일 바이트가 그대로, 짝짓기 요청 0 이다 | 단위 | PR3 |
| IN34 | [단계마다 끊김] 받기 · venv · 설정 쓰기 · 등록 · 확인 단계마다 죽이고 다시 실행한다 | 최종 파일 목록이 끊김 없는 설치와 같고, 토큰은 있는데 `pair_secret` 이 없는 설정이 남은 적이 없다 | 단위 | PR3 |
| IN35 | [발급 뒤 끊김] 토큰 발급 뒤 설정을 쓰기 전에 실패한다 | 종료 1, `issued as '<이름>' but not saved — … rcm token revoke <이름>` 줄이 나오고 토큰 값은 0 번 나온다 | 단위 | PR3 |
| IN36 | [등록 실패] macOS `launchctl bootstrap` 이 실패한다 / Linux `systemctl --user` 에 버스가 없다 | 종료 1, 칠 줄(`launchctl bootstrap gui/<uid> …` 또는 linger 줄과 `systemctl --user enable --now …`)이 나오고 설정 · 서비스 파일은 남는다 | 단위(가짜 서비스 관리자) | PR3 |
| IN37 | [Local Network] darwin 워커 로그에 `No route to host` 가 있고 60 초 동안 registered 가 아니다 | 종료 1, Local Network · 허용할 프로그램 · System Settings 경로를 댄 한 줄이 나온다(일반 시간 초과 문장이 아니다) | 단위(가짜 로그) · 실기 한 번 (live) | PR3 |
| IN38 | [클라이언트] 클라이언트 역할로 설치한다 | `client.toml` 만 쓰고 서비스 파일과 로드된 서비스가 0 이다 | 단위 | PR3 |
| IN39 | [도구 목록] `to_install` 에 두 항목이 있다 | 설치 끝 절에 둘이 나오고 가짜 `brew` · `apt` 호출이 0 번이다 | 단위 | PR3 |
| IN40 | [목록 모름] doctor 가 종료 3(또는 명세를 못 읽음) | `could not tell what to install` 줄이 나오고 `nothing to install` 은 나오지 않으며 설치의 종료 코드는 그대로다 | 단위 | PR3 |
| IN41 | [다 있음] `to_install` 과 `versions_unknown` 이 둘 다 비었고 doctor 종료 0 | `nothing to install for the coordinator's presets` 가 나온다 | 단위 | PR3 |
| IN42 | [SSH 그대로] 모든 역할로 끝까지 돈다 | `~/.ssh` 아래 파일 해시가 설치 전과 같다 | 단위(임시 HOME) | PR3 |
| IN43 | [가드 · 실행] 운영 설치가 있는 머신에서 `sh examples/install/rcm-install.sh` · `curl … rcm-install.sh \| sh` · `python -m remote_ci_monitor.install` | 가드 훅이 셋 다 거절한다 | 단위 | PR3 |
| IN44 | [Python 없음] PATH 에 3.11.4 미만 Python 만 있다 | 종료 1, OS 에 맞는 설치 줄이 나오고 만든 파일 0 이다 | 단위(sh, 가짜 PATH) | PR3 |
| IN45 | [워커에서 새 판 줄] 설치가 만든 워커 서비스가 있는데 새 태그의 줄을 실행한다 | `current` 와 서비스 파일이 그대로이고 `follows the coordinator's version by itself` 줄이 나온다 | 단위 | PR3 |
| IN46 | [WSL 안] `/proc/version` 에 `microsoft` 가 있고 `--server` 가 없다 | `install-rcm-worker.ps1` 를 가리키는 줄과 종료 2 다 | 단위(sh) | PR3 |
| IN47 | [rcmw 두기] 코디네이터 역할 설치, 가짜 릴리스에 맞는 `rcmw` 와 `SHA256SUMS` | setup 이 쓴 새 `server.toml` 에 `worker_binaries_dir` 이 있고, `<그 폴더>/<판>/aarch64-apple-darwin/rcmw` 와 `SHA256SUMS` 가 생기며 `rcm check --config` 의 `local rcmw` 가 ok 다 | 단위 · e2e | PR4 |
| IN48 | [rcmw 지문] `rcmw` 의 sha256 이 `SHA256SUMS` 줄과 다르다 | 파일을 두지 않고 `Rust workers will run the Python worker` 줄이 나오며 설치의 종료 코드는 그대로다 | 단위 | PR4 |
| IN49 | [Rust 서브 따라감] macOS arm64 Rust 서브(`rust_binary` 없음), 운영자 손 0, 코디네이터를 새 판 줄로 올린다 | 드레인 뒤 `rcm machines` 에서 그 서브가 `rust` 이고 판이 코디네이터와 같다 (live) | 실기(macOS arm64) | PR5 |
| IN50 | [공개 target 없음 · 비회귀] Linux x86_64 워커가 `implementation = "rust"` 이고 `rust_binary` 가 없다 | 지금처럼 종료 2 와 `no rcmw is published for …` 한 줄이다(설치는 Rust 를 켜지 않는다) | 기존 시험 · 단위 | PR4 |
| IN51 | [코디네이터 비TTY] TTY 가 아니고 코디네이터 역할에 `--bind` 가 없다 | 종료 2, 만든 파일 0 이다 | 단위 | PR4 |
| IN52 | [기존 server.toml] `worker_binaries_dir` 키가 없는 기존 `server.toml` | 파일을 고치지 않고 더할 줄을 찍는다 | 단위 | PR4 |
| IN53 | [올리기 · 도는 잡] 메인 올리기 때 잡 하나가 `running`, 하나가 `queued` | 도는 잡이 끝나기 전에는 서버 pid 가 그대로이고 `lost` 가 0 이다 | e2e(시험 서버 · `tests/m8_release_fixture.py` 의 가짜 릴리스) · 실기 (live) | PR5 |
| IN54 | [되돌릴 수 없는 잡] `irreversible` 잡이 돌거나 그 그룹이 홀드 중이다 | 그 잡 밑에서 재시작하지 않고, 홀드가 올리기 뒤에도 그대로다 | e2e | PR5 |
| IN55 | [운영자가 멈춘 큐] 올리기 전에 이미 `paused` 다 | 올린 뒤에도 `paused` 다 | 단위 | PR5 |
| IN56 | [admin 토큰 없음] `RCM_TOKEN` 도 `client.toml` 의 토큰도 `/api/whoami` 에서 admin 이 아니다 | `/pause` 요청 0 번, 서비스 정지 0 번, 종료 1 이다 | 단위 | PR5 |
| IN57 | [DB 판 모름] 새 판이 60 초 안에 답하지 않았고 `rcm.sqlite3-wal` 이 비어 있지 않다(헤더를 읽을 수 없음) | `current` 가 새 판에 남고 «Going back» 줄과 함께 종료 1 이며 `upgrade.json` 이 남는다 | 단위(가짜 서비스 관리자 · 시험 DB 파일) | PR5 |
| IN58 | [새 판이 못 뜸 · 되돌림] 새 판이 60 초 안에 `/api/health` 에 답하지 않고 DB 헤더 `user_version` 이 올리기 전과 같다 | `current` 가 옛 판으로 돌아가고 옛 판의 health 가 답하며, 설치가 멈춘 큐가 resume 되고 종료 1 이다 | 단위(가짜 서비스 관리자 · 가짜 health · 시험 DB 파일) | PR5 |
| IN59 | [새 wheel 지문] 올리기의 새 wheel sha256 이 다르다 | `/pause` 요청 0 번, 서버 pid 그대로, 종료 1 이다 | 단위 | PR5 |
| IN60 | [editable 메인] 서비스 venv 가 체크아웃을 editable 로 가리킨다(이 레포 운영 모양) | 종료 2, 체크아웃 파일 해시 그대로, 재시작 0 이다 | 단위 | PR5 |
| IN61 | [Python 서브 따라감 · 비회귀] 메인 올리기 중 Python 서브가 잡을 돌린다 | 그 잡이 자기 결과로 끝나고 뒤에 `rcm machines` 의 서브 판이 메인과 같다 (live) | 실기 | PR5 |
| IN62 | [빠진 것 없음 · 판 비교 못 함] 로컬 레인이 0 인 메인에 붙은 워커, 빠진 도구가 없다 | `nothing missing for the coordinator's presets; versions not compared with the coordinator:` 줄이 프로브 이름과 함께 나오고 `nothing to install` 은 나오지 않는다 | 단위 | PR3 |
| IN63 | [판 비교 못 함 목록] `reference` 가 null 인 프로브 둘, 값이 있는 프로브 하나 | doctor JSON `versions_unknown` 에 그 둘이 `why: no_coordinator_value` 로 있고 셋째는 없다 | 단위 | PR2 |
| IN64 | [올리기 · 기다리다 죽음] 설치가 큐를 멈추고 도는 잡을 기다리는 중에 `kill -9` 된 뒤 같은 줄을 다시 실행한다 | 다시 실행이 새 판으로 올리기를 끝내고 큐가 `paused` 가 아니며 `upgrade.json` 이 없고 종료 0 이다 | 단위(가짜 서버 · 가짜 서비스 관리자) | PR5 |
| IN65 | [올리기 · 멈춘 뒤 죽음] 서비스를 멈춘 뒤 시작하기 전에 `kill -9` 된 뒤 다시 실행한다 | 서비스가 새 판으로 떠 health 가 새 판을 답하고, 설치가 멈춘 큐가 resume 되며 종료 0 이다 | 단위(가짜 서비스 관리자) | PR5 |
| IN66 | [「됐다」 · 코디네이터] 코디네이터 역할 설치, 서비스가 떴지만 `/api/health` 가 60 초 동안 이 판으로 답하지 않는다 | 종료 1 과 코디네이터 진단 줄이다. 이 판으로 답하는 경우에만 종료 0 이다 | 단위(주입 시계 · 가짜 health) | PR4 |
| IN67 | [릴리스 뒤 한 줄] 릴리스 뒤 빈 새 기기에서 README 의 한 줄을 그대로 실행한다 | wheel 이 API `digest` 로 검사됐다는 줄이 나오고 서비스가 로드되며 `rcm machines` 에 그 레인이 보인다 (live) | 실기(macOS 한 대 · Linux 한 대) | 릴리스 |
| IN68 | [가드 · 읽기] 운영 설치가 있는 머신에서 `cat`, `sh -n`, `shellcheck`, `git diff` 로 `examples/install/rcm-install.sh` 를 읽는다 | 가드 훅이 넷 다 통과시킨다 | 단위 | PR3 |
| IN69 | [반쯤 지은 판] `versions/<판>` 은 있는데 `.rcm-install-ok` 가 없다 | 그 폴더를 지우고 다시 지어 끝에 `.rcm-install-ok` 가 있고 그 venv 의 `__version__` 이 그 판이다 | 단위 | PR3 |
| IN70 | [표지 없는 폴더] `~/.local/share/rcm-install` 에 파일이 있는데 `rcm-install.json` 이 없다 | 종료 2, 그 폴더의 파일 해시가 그대로다 | 단위 | PR3 |
| IN71 | [pipx 로 깐 옛 rcm] 표지가 없고 표준 라벨의 rcm 워커 서비스(pipx venv)가 있다 | 종료 1, 그 서비스를 지우는 줄이 나오고 그 서비스 파일 바이트와 설치 자리 없음이 그대로다 | 단위(주입한 서비스 스캔) | PR3 |
| IN72 | [PATH 의 다른 rcm] `~/.local/bin/rcm` 이 pipx venv 를 가리키는 심링크다 | 그 심링크가 그대로이고 두 경로를 댄 한 줄이 나온다 | 단위 | PR3 |
| IN73 | [TTY 없음] `/dev/tty` 를 열 수 없는 환경에서 `--role worker` 에 `--server` 없이 실행한다 | Python 의 stdin 이 `/dev/null` 이고 종료 2, 쓴 설정 0 이다 | 단위(sh) | PR3 |
| IN74 | [잘린 스크립트] `rcm-install.sh` 의 앞 절반만 `sh` 에 들어간다 | 아무 명령도 돌지 않고(가짜 `curl` · `mktemp` 호출 0) 만든 파일 0 이다 | 단위(sh) | PR3 |
| IN75 | [다른 주소의 자산] 릴리스 JSON 의 wheel `browser_download_url` 이 `https://github.com/monocsp/remote_ci_monitor/releases/download/v<판>/` 로 시작하지 않는다(또는 `http://`) | 그 주소로 받는 요청 0 번, 종료 1 이다 | 단위(sh, 가짜 `curl`) | PR3 |
| IN76 | [DB 가 올라감] 새 판이 60 초 안에 답하지 않았고 DB 헤더 `user_version` 이 올리기 전보다 크다 | `current` 를 되돌리지 않고 «Going back» 줄과 함께 종료 1 이다 | 단위(가짜 서비스 관리자 · 시험 DB 파일) | PR5 |
| IN77 | [새 모듈이 올린다] 메인에서 새 태그의 줄을 실행한다 | 올리기를 수행한 Python 이 `versions/<새 판>/venv/bin/python` 이고 그 모듈의 `__version__` 이 새 판이다 | 단위 | PR5 |
| IN78 | [동시에 둘] 설치 하나가 잠금을 쥔 동안 같은 컴퓨터에서 둘째를 실행한다 | 둘째가 `another rcm-install is running here` 와 종료 1 이고 쓴 파일 0 이다 | 단위 | PR3 |
| IN79 | [다른 판의 일지] `upgrade.json` 의 `to` 가 이번 줄의 판과 다르다 | 종료 2, 그 판의 줄을 다시 실행하라는 줄이 나오고 큐 · 서비스 · `current` 가 그대로다 | 단위 | PR5 |

Excluded (rare): 설치 중 디스크가 가득 차는 동시에 코디네이터가 재시작 · ① · reports searched(`git log --grep=디스크가 가득` 2 hits: 66359f8e 키 쓰기 · f0f471b6 outbox. 둘 다 설치와 재시작이 겹친 경우가 아니다)

Excluded (rare): 같은 순간 두 컴퓨터가 서로를 메인으로 고르는 경우 · ① · M9 의 범위다. `git log --grep=코디네이터 둘` 1 hit(38bb4d38 m5w 실기. 코디네이터 둘이 knock 하나에 답한 경우이고 M5w Q7 이 덮는다. 이 경우가 아니다)

Excluded (rare): 프로브가 시한을 넘김 · ③ 은 아니다. 기존 규칙이 있다: doctor 의 `unknown`(`doctor.py:2725`). 그래서 새 행을 두지 않는다. `git log --grep=프로브 시한` 2 hits(f7823e65 · 93eb1563. 둘 다 그 기존 규칙이다)

Live lane (P5): 표시한 행이 없다. 설치 프로그램과 올리기는 `.claude/skills/_shared/edge-scope.md` «Live lane» 의 수단이 아니다. `(live)` 여섯 행(IN26 · IN37 · IN49 · IN53 · IN61 · IN67)은 오너가 다른 컴퓨터에서 돌리는 P4 실기이고 P5 레인의 행이 아니다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

`m8-` 로 시작하는 변이 이름은 지금 0 건이다.

| PR | 이름 | 바꾸는 것 | 빨개질 행 |
|---|---|---|---|
| PR1 | `m8-pick-takes-the-only-row` | 줄이 하나면 답 없이 고른다 | IN2 |
| PR1 | `m8-pick-hello-before-choice` | 답을 받기 전에 목록의 서버마다 hello 를 보낸다 | IN1 |
| PR1 | `m8-search-blocked-drawn-as-none` | `ServerSearch.error` 를 무시한다 | IN7 |
| PR1 | `m8-pick-knocks-every-found` | knock 대상을 찾은 모두로 한다 | IN3 · IN11 |
| PR1 | `m8-pick-row-not-cleaned` | `clean_text` 를 건너뛴다 | IN13 |
| PR2 | `m8-reference-from-any-machine` | `reference` 를 원격 머신에서 가져온다 | IN16 · IN17 |
| PR2 | `m8-unknown-reference-counts-same` | null 인 reference 를 「같다」로 센다 | IN23 |
| PR2 | `m8-null-reference-not-listed` | null 인 reference 를 `versions_unknown` 에서 뺀다 | IN63 |
| PR2 | `m8-to-install-changes-exit` | `to_install` 이 비어 있지 않으면 종료 1 | IN25 |
| PR3 | `m8-install-exit-0-before-registered` | 「됐다」를 서비스가 로드된 것으로 본다 | IN27 |
| PR3 | `m8-install-skips-digest` | digest 비교를 뺀다 | IN30 |
| PR3 | `m8-install-takes-any-asset-url` | 주소 앞부분 검사를 뺀다 | IN75 |
| PR3 | `m8-install-takes-a-code-flag` | `--code` 를 받아 코드 질문에 넣는다 | IN29 |
| PR3 | `m8-install-over-another-service` | 컴퓨터 전체를 보는 거절을 뺀다 | IN31 · IN71 |
| PR3 | `m8-install-writes-before-refusal` | 사전 검사보다 먼저 표지와 설치 자리를 만든다 | IN31 |
| PR3 | `m8-install-adopts-unmarked-root` | 비어 있지 않고 표지가 없는 설치 자리를 그대로 쓴다 | IN70 |
| PR3 | `m8-install-runs-the-hint` | 설치 문구를 실행한다 | IN39 |
| PR3 | `m8-install-unknown-says-nothing-to-install` | doctor 종료 3 을 「nothing to install」 로 낸다 | IN40 |
| PR3 | `m8-install-null-reference-says-nothing` | `to_install` 이 비었을 때 `versions_unknown` 을 무시한다 | IN62 |
| PR3 | `m8-install-swaps-a-running-worker` | 워커 서비스 파일이 있는데 `current` 를 바꾼다 | IN45 |
| PR3 | `m8-guard-lets-the-installer-run` | 가드 규칙을 뺀다 | IN43 |
| PR3 | `m8-guard-blocks-reading` | `rcm-install.sh` 의 이름을 댄 명령이면 모두 규칙에 걸린다 | IN68 |
| PR4 | `m8-rcmw-placed-without-sum` | SHA256SUMS 줄과 견주지 않는다 | IN48 |
| PR4 | `m8-install-coordinator-done-without-health` | 코디네이터의 「됐다」를 서비스가 로드된 것으로 본다 | IN66 |
| PR5 | `m8-upgrade-stops-with-a-running-job` | 기다리는 반복을 뺀다 | IN53 |
| PR5 | `m8-upgrade-resumes-an-operator-pause` | 늘 resume 한다 | IN55 |
| PR5 | `m8-upgrade-pauses-without-admin` | `/api/whoami` 확인을 뺀다 | IN56 |
| PR5 | `m8-upgrade-pauses-before-digest` | 새 wheel 을 검사하기 전에 pause 한다 | IN59 |
| PR5 | `m8-upgrade-no-rollback` | 되돌리기를 뺀다 | IN58 |
| PR5 | `m8-upgrade-rolls-back-unknown-header` | None 인 헤더를 그대로인 것으로 본다 | IN57 |
| PR5 | `m8-upgrade-rerun-forgets-its-pause` | 다시 실행할 때 일지의 `paused_by_installer` 를 무시한다 | IN64 |
| PR5 | `m8-upgrade-runs-the-old-module` | 스크립트가 `versions/<ver>` 대신 `current` 를 exec 한다 | IN77 |
| PR5 | `m8-upgrade-allows-editable` | editable 검사를 뺀다 | IN60 |

### 7.3 `rcm/ci` 가 증명하지 못하는 것, 그리고 시험이 운영을 건드리지 않는 법

- `rcm/ci` 는 macOS 에서만 돈다. Linux 의 서비스 등록(IN26 의 Linux, IN36 의 Linux 길)은 가짜 `systemctl` 을 쓴 단위 시험과 실기 Linux 한 대로 본다.
- 빌드 머신에서는 실제 LAN 검색을 하면 안 된다. 운영이 같은 망에 자기를 알리고 있기 때문이다. 고르기 목록의 시험은 가짜 응답기(`World.search`, `search_servers(sock_factory=…, mdns_port=…)`)와 `advertise = false` 인 시험 서버를 쓰고 포트는 8790~8899 다.
- 설치 프로그램이 빌드 머신에 실제 launchd/systemd 서비스를 등록하는 일이 있어서는 안 된다. 시험은 가짜 서비스 관리자와 임시 `HOME` 을 쓰고 **서비스 스캔도 주입한다**. `setup.World.services` 와 설치 프로그램 자신의 스캔 주입 지점이 그 대상이다. `scan_homes()` 는 passwd 의 홈을 늘 더한다(F53). 그래서 임시 `HOME` 만으로는 빌드 머신의 운영 LaunchAgent 가 보이고 모든 설치 시험에서 IN31 과 같은 거절이 켜진다. 설치 시험 모듈은 `setup.scan_homes` 를 불리면 시험을 실패시키는 함수로 바꿔 둔다.
- sh 행은 임시 `HOME` 과 가짜 `PATH`(`id`, `curl`, `mktemp`) 아래에서 `sh` 로 스크립트를 돌리고 네트워크는 절대 쓰지 않는다.
- 올리기 e2e 행은 `tests/m8_release_fixture.py` 를 쓴다. 헤드에서 지은 wheel 하나를 두 버전으로 설치하고(둘째는 `__version__` 줄을 시험 버전으로 고쳐 쓴다) 가짜 `curl` 이 그 wheel 을 내준다. 「서비스 관리자」 는 `rcm serve` 를 시험 포트에서 자식 프로세스로 띄운다. M8 에는 실제 스키마 올림이 없다(F42). 그래서 DB 헤더로 갈리는 경우(IN57 · IN58 · IN76)는 시험 DB 파일을 쓰는 단위 행이다.
- 실기 행은 다른 Mac 과 Linux 기기에서 돌린다(오너).

## 8. 개인정보 점검

1.0.0 은 공개 브랜치인 `main` 으로 가는 릴리스로 끝난다.

- dev 에서 main 으로 가는 PR 을 열기 전에 main PR 개인정보 점검을 한다. 레포 밖에 있는 오너의 패턴 파일로 본다.
- 예와 시험에는 `build-01`, `linux-01`, 「다른 프로젝트」를 쓴다. 레포에 이미 있는 이름(`rcm-ci`, `linux-checks`)은 써도 된다.
- M8 에는 스크린샷이 없다. 웹을 바꾸지 않기 때문이다.
- 설치 프로그램의 출력과 로그에는 토큰, `pair_secret`, `knock_secret`, 코드가 나오지 않는다(IN28). 홈 경로는 사용자 자신의 터미널에만 나올 수 있다. 문서는 토큰을 직접 치게 하지 않고 `RCM_TOKEN="$(cat <파일>)"` 을 보인다. 토큰이 셸 기록에 남지 않게 하려는 것이다.

## 9. 위험

| 위험 | 막는 것 |
|---|---|
| `curl … \| sh` 가 서명 없는 스크립트를 실행한다 | 릴리스 태그에 고정한다. 본문은 함수이고 마지막 줄이 `main` 이다(받다가 잘린 스크립트는 아무것도 실행하지 않는다, IN74). https 로만 받고 자산 이름과 주소 앞부분이 정확해야 한다(IN75). 개인 `mktemp -d` 폴더를 쓴다. wheel 은 GitHub 의 digest 로 검사한다. M5y 처럼 문서에 적는다(오너 2026-12-01: 서명하지 않는다) |
| 태그와 릴리스 자산은 바뀔 수 있다(`--clobber`, F57). API digest 는 자산과 같은 GitHub 계정에서 온다 | 문서에 숨기지 않고 적는다: digest 는 그 파일이 GitHub 가 지금 내주는 파일임을 증명하고 누가 만들었는지는 증명하지 않는다. 신뢰의 뿌리는 GitHub 계정이다(M5y 와 같다). 설치할 때 GitHub 를 쓰는 것 자체는 ⛔ Q6 이다 |
| 코디네이터에 둔 `rcmw` 가 모든 macOS arm64 워커에서 돈다 | 신뢰의 뿌리가 wheel 과 같고 `SHA256SUMS` 줄로도 검사한다. 사용자 소유 0755 로 두고 임시 이름에 쓴 뒤 이름을 바꾼다. 심링크이거나 남의 소유인 폴더 아래면 두지 않는다(§4.5, IN48) |
| 목록에 가짜 `_rcm._tcp` 응답기가 있다 | 고르기 전에는 아무것도 보내지 않는다(IN1). knock 은 고른 곳에만 간다(IN11). 코드 증명 없이는 아무것도 쓰지 않는다(IN11 · IN12) |
| 운영 빌드 머신에서 설치 프로그램을 실행한다 | 가드 규칙(IN43), 임시 폴더 밖에 무엇을 쓰기 전에 하는 컴퓨터 전체 거절(IN31), 운영이 editable 이라는 점(IN60) |
| 설치 시험이 빌드 머신의 운영을 건드린다 | 주입한 서비스 스캔, `scan_homes` 덫, 가짜 서비스 관리자, 임시 `HOME`(§7.3) |
| 올리기가 도는 잡을 죽인다 | 큐를 멈추고 running · cancelling · uploading 이 0 이 되기를 기다린다(IN53 · IN54). 마지막 확인 바로 뒤에 정지한다. 올리는 중인 잡과 예약 잡의 위험은 큐를 멈추기 전에 말한다(F61) |
| 올리기 실행이 죽는다(SIGKILL, 닫힌 SSH, 전원) | 일지 `upgrade.json`. 다시 실행하면 기다리기를 이어가거나 서비스를 시작하고 자기가 건 멈춤만 resume 한다(IN64 · IN65) |
| 마이그레이션 뒤 새 빌드가 뜨지 못한다 | 서버가 백업한다(F41). 헤더를 읽을 수 있고 그대로일 때만 되돌린다(IN58). 모르거나 바뀌었으면 «Going back» 의 줄을 찍는다(IN57 · IN76) |
| 설치 프로그램 둘이 동시에 돈다 | 잠금 파일(IN78) |
| 같은 컴퓨터에 pipx 로 깐 옛 설치가 있다 | 지우는 줄과 함께 거절한다(IN71). `~/.local/bin/rcm` 을 뺏지 않는다(IN72) |
| M5y PR6 · M7 · M9 와 함께 고치는 파일 | 늦게 머지하는 쪽이 맞춘다. 양쪽의 시험이 초록으로 남는다(IN14, §6 의 17). M9 와는 `search_servers` 의 서명을 하나로 둔다(§5) |
| Python 3.11 이 없는 macOS, venv 가 없는 Debian | OS 에 맞는 줄, 종료 1, 다시 실행하면 이어진다(IN44). ⛔ Q1 |
| LaunchAgent 와 사용자 systemd 는 로그인한 뒤에만 시작한다 | 요약에서 그렇게 말하고 linger 줄을 찍는다(⛔ Q1) |
| 고정해 둔 코디네이터 URL 이 바뀐다(DHCP) | setup 이 코디네이터에게 이미 하는 조언(DHCP 예약, 결정 241). 짝지은 워커는 다시 짝지을 수 있다 |
| 설치 중 GitHub API 요청 한도 | `—`(§3.2). 실패하면 API 응답의 상태를 적고 종료 1 이며 다시 실행하면 이어진다 |
| 로컬 레인이 없는 코디네이터는 견줄 버전을 주지 못한다 | 모든 서브에서 「versions not compared」 라고 말한다(IN62). Q3 에 적었다 |

## 10. 요청서에 돌려줄 것

돌려줄 것은 없다. 이 요청은 오너 자신의 말이다.

## 11. 결정 표

「오너 확인」 칸의 ⛔ 는 오너의 답을 기다리는 결정이고 뒤에 적은 Q 번호는 §11.1 의 질문이다. 「추천」은 이 계획이 권하는 값이며 오너가 정한 것이 아니다. 「요청과 다름」 칸의 「뒤집음」은 앞선 결정을 뒤집는다는 표시다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 550 | 설치의 층 | 태그에 고정한 `examples/install/rcm-install.sh` + `python -m remote_ci_monitor.install`(받은 wheel 위에서 먼저 도는 `bootstrap` 포함). `rcm setup` 은 지금처럼 등록하지 않고 설치 층이 등록한다(M5y 475 와 같은 모양). 결정 241 을 한 줄 설치 길에서 뒤집음. 버린 안: setup 이 등록(가드 · `--yes` 스크립트 · setup 계약이 바뀐다), 새 `rcm install` 명령(CLI 계약) | 추천 | 뒤집음: 241(설치 길에서만) |
| 551 | 받는 것 | 스크립트 자기 태그의 wheel 을 curl 로 `mktemp -d` 폴더에 받고 GitHub API `digest` 로 검사. https 만, 자산 이름과 주소 앞부분이 정확해야 한다. 버린 안: 코디네이터의 `/client/` wheel(짝짓기 전, 확인 안 된 서버의 코드를 실행), `pip install git+…`(git 필요 · digest 없음), `SHA256SUMS`(wheel 줄 없음), Python urllib 로 받기(macOS python.org 빌드 인증서 — 재지 않음) | 추천 | 결정 30 의 해석(578, ⛔ Q6) |
| 552 | Python | 3.11.4 이상 + `hashlib.scrypt` + venv + ensurepip. 없으면 OS 줄 · 종료 1. 설치가 Python 을 깔지 않는다 | ⛔ Q1 | 「전부 다」 가운데 Python 설치는 사람이 할 수 있다 |
| 553 | 설치 자리 | `~/.local/share/rcm-install/` 에 표지(폴더를 만들 때 맨 먼저) · `versions/<판>/venv` 와 다 지었다는 표 `.rcm-install-ok`(없으면 그 판을 다시 짓는다) · `current`(Python 흐름만 바꾼다) · 잠금 · 끝나면 지금 판과 그 앞 판만 남김. `~/.local/bin/rcm` 은 없거나 이 자리를 가리키는 심링크일 때만 만든다. 서비스 파일은 `current/bin/rcm`. 표지 없는 비지 않은 폴더는 종료 2. 버린 안: pipx, `~/.local/share/rcm` 아래, sh 가 `current` 를 바꿈 | 추천 | — |
| 554 | root | 파일을 만들기 전 종료 2 | 추천 | — |
| 555 | 다른 rcm 서비스 | 받은 wheel 을 임시 폴더에서 검사한 뒤, 그 밖에 무엇을 쓰기 전에 그 wheel 위에서 도는 Python 이 본다: 표지의 라벨이 아닌 rcm 서비스가 있으면 종료 1. 표지가 없으면 모든 rcm 서비스가 「다른」 서비스다(pipx 로 깐 옛 rcm 포함) — 지우는 줄을 찍는다. 1판의 「받기 전에」 를 고침 | 추천 | — |
| 556 | 고르기 목록 | worker · client, TTY, `--server` 없음 → setup 이 찾아 번호 목록을 보이고 사람이 고른다. 한 대여도 답을 받는다. `r` 다시 찾기, 주소 직접. 한 `(이름, 포트)` 의 주소는 한 줄에 합친다. 비TTY 는 그대로. 버린 안: 한 대면 저절로(WSL 설치의 동작), LAN 모드 그대로 | 추천 | 뒤집음: M5w 「대화형 질문 문장은 바꾸지 않는다」 |
| 557 | 찾기 결과 셋 | 찾음 · 없음 · 막힘(errno). `mdns.search_servers` 새 함수(M9 PR1 과 같은 서명, 먼저 머지하는 쪽이 만든다), `discover` 는 그대로 | 추천 | — |
| 558 | 고른 뒤 믿음 | knock 를 고른 서버에만(기본), `--pair` 면 pair | ⛔ Q2 | — |
| 559 | 서비스 등록 | 설치가 `launchctl bootstrap gui/<uid>` · `systemctl --user enable --now` 를 셸 없이 부른다. sudo 를 부르지 않고 linger 는 줄만 찍는다. Windows 는 M5y PR9 | ⛔ Q1 | 「전부 다」 가운데 linger 는 사람이 한다 |
| 560 | 「됐다」 | 역할마다 본 것이 있을 때만 0: 워커는 60 초 안에 `worker state` 가 등록됨(M5y 485 와 같음), 코디네이터 · 코디네이터-워커는 60 초 안에 자기 주소의 `/api/health` 가 이 판으로 답함, 클라이언트는 setup 의 주소 확인 통과 | 추천 | — |
| 561 | 종료 코드 | 0 됐다 · 1 덜 됐고 다시 실행하면 이어짐 · 2 이 컴퓨터나 이 창에서 안 됨 · 130 Ctrl-C. 도구 목록은 종료 코드에 안 듦 | 추천 | — |
| 562 | 실패 진단 줄 | Local Network · 로그인 세션 없음 · 사용자 systemd 없음 · `pair_state` 이유 · 워커 60 초 시간 초과 · 코디네이터 60 초 무응답을 서로 다른 한 줄로 | 추천 | — |
| 563 | 도구 목록 | doctor `to_install`(missing · differs) 와 `versions_unknown`(old_server · no_coordinator_value), OS 키 → `any` → `—`, 실행 안 함. 「nothing to install」 은 빠진 것이 없고 모든 판을 견줬을 때만. 모르면 「모름」, 못 견줬으면 「견주지 못함」 | 추천 | — |
| 564 | 메인과 판 맞추기 | `/worker/spec` `probes[].reference` = 코디네이터 `@local` 의 정규화 값(없으면 null). doctor 가 문자열로 견줘 「다름」 을 두 값과 함께 보이고 경고만. 워커 토큰이 코디네이터의 프로브 값을 읽게 된다(`/api/machines` 는 계속 거절). 같은 판이어도 제작사 · 빌드 글이 달라 「다름」 이 될 수 있다. 로컬 레인이 0 인 메인은 값이 없어 늘 「견주지 못함」. 버린 안: 판 문법(`>=`, 주 버전), 다르면 실패, 레인 0 메인에서 기준값만 재기 | ⛔ Q3 | 뒤집음(일부): M5n §13 · M5t §4.5 「버전 비교 없음」. 좁힘: 레인 0 메인에서는 판을 맞출 수 없다 |
| 565 | Rust 바이너리 | 코디네이터 역할 설치가 자기 태그의 `rcmw-aarch64-apple-darwin` · `SHA256SUMS` 를 검사해 `worker_binaries_dir/<판>/` 에 둔다. 키는 setup 이 새 `server.toml` 을 쓸 때 넣는다(`World.worker_binaries_dir`, `server_toml` 인자 — PR4 가 `setup.py` · `core/setup.py` 를 함께 고친다). 기존 파일은 고치지 않는다. 사용자 소유 0755, 임시 이름 뒤 이름 바꾸기, 심링크 · 남의 폴더 아래면 두지 않음. 버린 안: wheel 에 싣기, 서버가 기동 때 GitHub 에서(382), 서브가 GitHub 에서, setup 뒤에 설치가 설정을 고침 | 추천 | 결정 30 의 해석(578, ⛔ Q6) |
| 566 | 메인 올리기 | 새 판 줄을 메인에서 다시 실행: 새 판 받기 · 검사 → admin 확인(`/api/whoami`) → 예약 잡 · 올리는 중 잡의 위험을 말함 → 일지 `upgrade.json` → pause(자기가 멈춘 `paused.at` 을 적음) → 도는 잡 0 → 바로 멈춤 → DB 헤더 적음 → `current` 바꿈 → 시작 → 판 확인 → 자기가 멈춘 큐만 resume. 못 뜨면 헤더를 읽을 수 있고 그대로일 때만 되돌림, 모르거나 올라갔으면 «Going back» 줄. 죽은 뒤 다시 실행하면 일지에서 이어간다. 관문은 돌고 있는 프로세스가 아니라 설치된 서비스 파일을 본다. 자동 올리기 없음 | ⛔ Q4 | 「올라가면」 의 시작은 사람이 한다 |
| 567 | editable · 다른 설치의 메인 | 올리기 거절 종료 2, operating.md 「Upgrade」 를 가리킴 | 추천 | — |
| 568 | 워커에서 새 판 줄 | 설치가 만든 워커 서비스 파일이 있으면 `current` · 서비스를 안 바꾸고 「스스로 따라간다」 한 줄 | 추천 | — |
| 569 | M9 자리 | 역할 단계와 「아무도 없음」 화면의 선택지. M8 은 내용을 정하지 않는다 | 추천 | — |
| 570 | M10 자리 | 등록 확인 뒤 단계. M8 은 `~/.ssh` · 원격 로그인을 건드리지 않는다 | 추천 | — |
| 571 | 지우는 길 | 끝에 지우는 줄을 찍는다. `--uninstall` 은 만들지 않는다 | 추천 | — |
| 572 | 가드 | 운영 설치가 있는 머신에서 설치 스크립트를 **실행하는** 명령(셸 낱말 + 경로, 경로가 명령, 받아서 셸로 넘김)과 `python -m remote_ci_monitor.install` 을 거절. 읽기(`cat` · `sh -n` · `shellcheck` · `git diff`)는 통과 | 추천 | — |
| 573 | WSL | sh 설치는 WSL 이면 `install-rcm-worker.ps1` 를 가리키고 `--server` 가 있을 때만 이어간다 | 추천 | — |
| 574 | Windows 네이티브 | M8 은 ps1 을 고치지 않는다. 목록은 setup 에 있어 M5y PR9 의 6 단계가 받는다. M5y F46 을 TTY 에서 바꾼다 | 추천 | 요구 1 의 Windows 는 M5y PR9 가 한다 |
| 575 | 판 찍기 · README | 릴리스 커밋이 스크립트의 판을 `__version__` 과 함께 올리고 README 에 한 줄을 넣는다. `tests/test_docs_m8_install_version.py` 가 스크립트의 판 = `__version__`, README 에 줄이 있으면 그 태그도 같음을 본다 | 추천 | — |
| 576 | 얼리는 계약 | DB · `/api/status` · 워커 프로토콜 그대로. `/worker/spec` 키 하나, doctor JSON 키 셋(`to_install` · `versions_unknown` · `probes[].reference`) 더하기. 설치의 sh 플래그 하나 · py 플래그 여섯 · 종료 코드 | 추천 | — |
| 577 | 레인 | PR1~PR5 모두 full | ⛔ Q5 | — |
| 578 | 설치할 때 GitHub 에서 받기 | 결정 30(「GitHub 은 커밋·푸시·PR 머지에만」, `PLAN.md:685`)을 「실행 중」 으로 읽어, 설치 프로그램만 설치할 때만 자기 태그의 wheel · `SHA256SUMS` · `rcmw` 를 GitHub 릴리스에서 받는다. 실행 중에는 받지 않는다(382 그대로). M5y 482 도 같은 읽기지만 추천이고 30 을 이름으로 대지 않았다 | ⛔ Q6 | 결정 30 의 해석(오너 미확인) |

### 11.1 오너에게 물을 것

결정 페이지에 올릴 질문이다. 질문 다섯(Q1~Q4 · Q6)과 레인(Q5)이다.

| Q | 질문 | 선택지 | 기본값 | 달라지는 것 |
|---|---|---|---|---|
| Q1 | 설치 중 사람 손으로 남겨도 되는 것은? | (a) 코드 1회, macOS Local Network 허용 1회(다른 컴퓨터로 붙는 워커), Linux `sudo loginctl enable-linger` 1회(로그인 없이 켜지게), Python 3.11.4+ 가 없을 때 그 설치 — 설치는 sudo · 관리자 암호를 묻지 않고 칠 줄을 찍는다 (b) 설치가 sudo · 관리자 암호를 물어 linger 와 Python 까지 한다 (c) (a) 에서 Python 만 설치가 받는다(공식 배포가 아닌 독립 Python 을 받아 설치 도구 하나가 는다) | a | (a) 「전부 다」 보다 손이 남는다(요청과 다름). (b) 설치가 루트로 시스템을 바꾼다(M5y 475 와 반대). (c) 받는 것이 하나 는다 |
| Q2 | 목록에서 메인을 고른 뒤 무엇으로 믿음을 세울까요? | (a) knock: 이 컴퓨터가 코드를 보이고 메인의 웹 「근처 기기」 에서 친다(코드가 망에 안 나감) (b) pair: 메인에서 `rcm pair` 로 연 코드를 이 컴퓨터에 친다 (c) 둘 다 묻는다 | a(pair 는 `--pair`) | (b) 는 메인 관리자가 터미널에서 창을 열어야 한다 |
| Q3 | 「메인과 버전이 맞아야 함」 의 규칙은? | (a) 메인이 잰 프로브 값과 글자가 같으면 맞음, 다르면 목록에 「다름」 경고(두 값을 보임), 메인에 값이 없으면 「견주지 못함」, 종료 코드 그대로 (b) 주 버전만 견줌(판 문법을 코어에 넣는다 — M5n §13 를 더 뒤집음) (c) 다르면 설치가 종료 1 | a | 셋 모두: 워커 토큰이 메인의 프로브 값(도구 버전 글)을 읽게 된다. 로컬 레인이 0 인 메인은 잰 값이 없어 늘 「견주지 못함」 이다. (a) 는 제작사 · 빌드 글만 달라도 「다름」 이 될 수 있다(경고일 뿐). (b) · (c) 는 결정 246 · M5n §13 을 뒤집는다. (c) 는 다른 프리셋을 받을 수 있는 서브도 「실패」 가 된다 |
| Q4 | 메인 자신은 어떻게 올릴까요? | (a) 새 판의 설치 줄을 메인에서 다시 실행: 큐를 멈추고, 도는 잡이 끝나기를 기다리고, 바꾸고, 확인하고, 다시 연다. 운영자가 미리 멈춘 큐는 멈춘 채 둔다. 중간에 죽으면 다시 실행해 이어간다. 못 뜨면 DB 가 그대로임을 확인할 수 있을 때만 되돌린다. admin 토큰이 필요하다 (b) 메인이 새 릴리스를 스스로 보고 올린다(실행 중 GitHub 금지 — 결정 30 · 382 를 뒤집는다) (c) M8 에서 안 하고 문서의 손 절차만 | a | (b) 는 결정 30 · 382 를 뒤집고 사람의 잡 밑에서 재시작할 수 있다. (c) 는 설치가 만든 메인에 올리는 길이 없다 |
| Q5 | PR 마다 검증 깊이(레인)는? | (a) PR1~PR5 모두 full (b) PR2 만 short | a | §5 의 레인 칸 |
| Q6 | 설치 프로그램이 설치할 때 GitHub 릴리스에서 파일을 받아도 되나요? (결정 30: 「GitHub 은 커밋·푸시·PR 머지에만 쓴다」) | (a) 된다 — 설치 프로그램만, 설치할 때만, 자기 태그의 wheel · `SHA256SUMS` · `rcmw` 를 받고 digest 로 검사한다. 실행 중에는 받지 않는다(382 그대로) (b) 안 된다 — 사람이 릴리스 파일을 손으로 받아 `--wheel` 로 준다(digest 는 사람이 본다), `rcmw` 는 지금처럼 운영자가 둔다 | a | (a) 결정 30 을 「실행 중」 으로 읽는다(M5y 482 와 같은 읽기). (b) 한 줄 설치가 아니게 되고(요구 1 과 다름) 요구 11 의 Rust 서브 자동 따라가기가 운영자 손으로 돌아간다 |

### 11.2 scenario-author 의 질문과 기본값

scenario-author 의 질문이다. 질문마다 기본값이나 답과 그 까닭을 적는다. §11.1 에 올린 것 말고는 오너에게 묻지 않는다. scenario-author 의 질문 번호는 AQ-1 ~ AQ-17 로 적어 §11.1 의 Q 와 겹치지 않게 한다. 「→ ⛔ Qn」 의 Qn 은 §11.1 의 번호다.

| scenario-author 의 질문 | 기본값 / 답 | 까닭(출처) |
|---|---|---|
| AQ-1 무엇을 받아 실행 | macOS · Linux 는 태그에 고정한 sh 한 줄 + wheel digest(⛔ Q6); Windows 는 M5y ps1 | M5y 481 · 482(`docs/m5y-workplan.md:1237-1238`). 오너: PyPI 와 서명 없음(2026-12-01) |
| AQ-2 종료 코드 | 0 · 1 · 2 · 130, 도구 목록은 안 듦; 메인을 못 찾은 비대화 = 2 | M5y §4.12(`docs/m5y-workplan.md:731-733`), 561 |
| AQ-3 믿음 | → ⛔ Q2 | — |
| AQ-4 판 맞춤 | → ⛔ Q3 | — |
| AQ-5 메인 올리기 | → ⛔ Q4 | — |
| AQ-6 Rust 바이너리 | 설치 때만 GitHub(382 는 실행 중; 설치 때는 ⛔ Q6), 공개 target 은 macOS arm64 하나, 나머지는 Python | `docs/m5u-workplan.md:1291`(370), `:1303`(382) |
| AQ-7 부팅 시작 | → ⛔ Q1(묻지 않고 줄 + 시작 시점을 정직하게) | Windows 는 M5y 468 |
| AQ-8 손 단계 목록 | → ⛔ Q1 | — |
| AQ-9 메인 역할 동의 | 풀림: M9 범위. M8 은 지금 규칙(`--yes` 면 `--bind` 필수)만 지킨다 | 묶음 표(`P1-1-owner.md`), 결정 241(`docs/m5t-workplan.md:1034`) |
| AQ-10 한 대가 두 번 | `(이름, 포트)` 로 한 줄, 주소는 `search_servers` 가 그 줄에 합친다(`discover` 는 합치지 않는다) | `mdns.py:579-581` |
| AQ-11 WSL | WSL 은 #350 의 ps1 이 정본, sh 설치는 그쪽을 가리킨다; systemd · 로그오프 약속은 #350 문서 | CHANGELOG origin/dev `[Unreleased]`(#350), 573 |
| AQ-12 이미 있는 rcm | 서비스가 있으면 지우는 줄과 함께 거절(555); 서비스 없이 PATH 에만 있으면 자기 자리에 따로 깔고 `~/.local/bin/rcm` 을 뺏지 않으며 두 경로를 찍는다 | 553 · 555. follow 는 설치본을 안 바꾼다(`docs/operating.md:1314`) |
| AQ-13 발급 뒤 끊김 | 관리자 손(지금 문장) | `setup.py:1699-1704`. 스스로 `--replace` 하면 토큰 없는 쪽이 이름을 덮는다 |
| AQ-14 SSH | 풀림: M10 | 묶음 표 |
| AQ-15 Windows 방화벽 | M5y 의 범위(EXTERNAL, 재지 않음). 막히면 주소 입력 길이 같다 | 556 |
| AQ-16 지우기 | 지우는 줄만 찍는다 | 571. setup 의 `remove_line`(`core/setup.py:632`) |
| AQ-17 241 뒤집는 자리 | 설치 층 | 550, M5y 475 |

## 12. 격리 반박에서 바뀐 것

12.1 은 1판에서 scenario-author 의 표를 §7 로 옮기며 바뀐 것이고 12.2 는 격리 반박 1라운드에서 바뀐 것이다. 1라운드는 검증자 둘이 했고 서로의 표를 보지 않았다.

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

## 13. 구현하며 바뀐 것 (Changed while implementing)

비어 있다. 승인된 뒤에 메인 세션만 채운다.
