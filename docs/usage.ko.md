# 사용법 가이드

빈 머신에서 시작해 초록 종료 코드까지, rcm 으로 첫 작업을 돌리는 과정. 화면마다 번호가 붙어 있고,
글의 번호가 바로 위 그림의 상자를 가리킨다.

영어판: [Usage guide](usage.md).

**차례** — [처음 설정](#처음-설정-역할을-고르고-설정한다) · [1. 준비물](#1-준비물) · [2. 빌드 머신](#2-빌드-머신) · [3. 내 컴퓨터](#3-내-컴퓨터) ·
[4. 첫 작업](#4-첫-작업) · [5. 기다리지 않기](#5-기다리지-않기) · [6. 실패했을 때](#6-실패했을-때) ·
[7. 같은 트리를 두 세션이 낼 때](#7-같은-트리를-두-세션이-낼-때) ·
[8. 파일을 돌려받기](#8-파일을-돌려받기) ·
[9. 한 화면으로 보는 큐](#9-한-화면으로-보는-큐) · [10. 웹 화면](#10-웹-화면) ·
[11. 두 번째 컴퓨터](#11-두-번째-컴퓨터) · [12. 그다음](#12-그다음)

## 처음 설정: 역할을 고르고 설정한다

가장 짧은 길은 이렇다. `rcm setup` 이 파일을 쓰고, 내가 setup 이 찍은 줄을 치고, 머신 한 대가
서비스로 첫 작업을 돌린다. 아래 1절에서 12절은 같은 길을 서비스 없이 손으로 가고, 단계마다 화면을
보인다.

rcm 을 쓰는 머신에는 저마다 역할이 있다. `rcm setup` 이 역할 하나에 필요한 파일을 쓴다.

| 역할 | 그 머신이 하는 일 | `rcm setup` 이 쓰는 것 |
|---|---|---|
| `client` | 작업을 보내고 결과를 읽는다. 내 노트북이 여기에 든다 | `client.toml` |
| `worker` | 서브 — 메인이 나눠 준 작업을 돌린다 | `worker.toml` 과 워커 서비스 파일 |
| `coordinator` | 큐를 맡고 작업을 워커에 나눠 준다. 자기는 돌리지 않는다(`lanes = 0`) | `server.toml` 과 서버 서비스 파일 |
| `coordinator-worker` | 메인 — 작업을 나눠 주고 이 머신에서도 돌린다. 머신 한 대가 전부 한다 | `server.toml`(`lanes = 1`)과 서버 서비스 파일 |

같은 망에서 처음 설정하는 머신은 고를 것이 없다. 옵션 없는 `rcm setup` 이 같은 망에서 메인을 찾고,
아무도 답하지 않으면 이 머신을 메인으로 만든다. 빌드할 머신에서 `coordinator-worker` 로 시작하고(`rcm setup`
이 알아서 해 주기도 한다), 그 머신을 `client` 로도 설정해 작업을 보낸다.
빌드를 더 맡길 컴퓨터마다 `worker` 를 하나씩 붙이고, 작업만 보낼 컴퓨터는 `client` 로 둔다. 한
머신이 역할을 여럿 가질 수 있다. rcm 은 있는 설정 파일에서 역할을 읽어 내고 역할을 따로 적어 두지
않는다.

### 한 머신에서

1. **설정을 쓴다.** rcm 설정이 아직 없는 머신의 터미널에서 인자 없이 `rcm` 을 치면
   `No rcm config on this machine yet. Set it up now? (y/n) [y]` 라고 묻고 `rcm setup` 을
   돌린다(그 명령은 먼저 같은 망을 찾는다. 아래 설명). 답을 한 번에 줄 수도 있다.

   ```sh
   rcm setup --role coordinator-worker --bind 127.0.0.1 --yes
   ```

   `--bind` 는 서버가 받을 주소다. `127.0.0.1` 이면 이 머신 안에서만 닿는다. 다른 컴퓨터에서도
   쓰려면 이 머신의 Tailscale 주소나 LAN 주소, 또는 `0.0.0.0` 을 주고, 그때 누가 큐를 읽을 수
   있는지 setup 이 찍는 경고를 읽는다. setup 은 `~/.config/rcm/server.toml` 과
   `~/.config/rcm/service/` 아래의 서비스 파일을 쓴 뒤 다음에 칠 줄을 찍는다. 서비스를 등록하지도
   띄우지도 않고, 토큰을 만들지 않고, DB 를 열지 않는다. 이미 있는 파일은 `--force` 를 주지 않으면
   그대로 두고 종료 1 로 끝난다. rcm 이 이미 서비스로 도는 머신이라면 이 차례 대신
   [도는 설치 옆의 시험 설치](#도는-설치-옆의-시험-설치)를 따른다.
2. **서비스를 설치하고 띄운다.** setup 이 `next —` 아래에 찍은 줄을 찍힌 그대로 친다. macOS 에서는
   `mkdir -p`, `~/Library/LaunchAgents/` 로 복사하는 `cp -n`,
   `cmp -s … && launchctl bootstrap gui/501 …` 이다(`501` 자리에는 내 사용자 id 가 찍힌다).
   Linux 에서는 `sudo loginctl enable-linger $USER`(로그아웃해도 서비스가 남게 한다)와
   `systemctl --user … enable --now` 다. 그러면 `curl http://127.0.0.1:8787/api/health` 가
   답한다. 로그는 macOS 에서 `~/Library/Logs/rcm/server.log`, Linux 에서
   `~/.local/state/rcm/server.log` 다.
3. **토큰을 만든다.** setup 이 `tokens —` 아래에 찍은 첫 줄
   `<rcm> token --config ~/.config/rcm/server.toml add CLIENT_NAME` 을 친다. `CLIENT_NAME` 자리에는
   원하는 이름을 쓴다. 토큰은 한 번만 찍힌다. 그 줄의 `rcm`, 곧 서비스가 띄우는 `rcm` 을 쓴다. 다른
   빌드의 rcm 은 DB 를 열면서 자기 판으로 마이그레이션한다.
4. **이 머신을 클라이언트로도 설정한다.**

   ```sh
   rcm setup --role client --server http://127.0.0.1:8787 --yes
   export RCM_TOKEN=<그 토큰>       # 또는 ~/.config/rcm/client.toml 에 token = "…" (모드 600)
   ```

5. **확인한다.** `rcm doctor --role coordinator-worker` 는 서비스가 도는 환경에서 이 머신이 무엇을
   빌드하고 시험할 수 있는지, 먼저 무엇을 깔아야 하는지 알려 준다. 종료 0 은 준비됨, 1 은 빠진
   것이 있음(설치 안내가 같이 찍힌다), 3 은 판정하지 못함(토큰 없음, 서버 꺼짐)이다. 역할을 꼭
   준다. 이 머신은 이제 역할이 둘이라 `--role` 없는 `rcm doctor` 는 종료 2 로 멈춘다. 그다음
   `rcm check` 의 행이 모두 `ok` 여야 한다(`warn` 행이 있어도 종료 0 이다).
6. **첫 작업을 보낸다.** `rcm run ok` 는 지금 있는 디렉터리를 올린다. 그러니 홈 폴더가 아니라
   작은 폴더에서 친다. 템플릿에 든 무해한 `ok` 프리셋을 돌리고 종료 0 으로 끝난다. 기다리는 동안
   `rcm run` 은 stderr 에 상태 줄(작업이 끝나면 `#1 succeeded` 로 시작한다)을 찍고 stdout 에 JSON
   한 줄을 찍는다. 돌려 두고 나중에 돌아오려면 이렇게 한다.

   ```sh
   rcm run ok --no-wait             # 작업 번호를 찍고 바로 돌아온다
   rcm wait --job N --notify        # 작업 N 을 따라간다. 끝나면 데스크톱 알림이 뜬다
   ```

   `rcm wait` 는 작업이 어디서 어떻게 돌았는지 말하는 한 줄, 예를 들면
   `#1 succeeded on macmini · 1s` 로 끝나고 머신 이름은 내 머신의 것이다. 이 줄은 `rcm run` 이
   찍지 않는다. 산출물을 선언한 프리셋이면 그 상태가 붙고, 산출물 수집이 실패했으면 경고 줄이
   붙는다. JSON 에는 같은 머신이 `ran_on` 으로 실린다. 종료 코드는 작업의 것이다. 0 성공, 1 실패,
   2 취소나 시간 초과, 3 모름이고 3 은 실패가 아니다([종료 코드](commands.ko.md#종료-코드)).
   `--notify` 는 알림을 보내는 데 성공하면 아무것도 찍지 않고 OS 알림만 띄운다. 보내지 못하면
   경고 한 줄을 찍는다. `ok` 작업은 1초 안에 끝나므로 알림을 보려면 늦게 시작하는 작업을
   기다려 본다. `rcm run ok --in 30s --no-wait` 로 보낸 뒤 `rcm wait --job N --notify` 를 친다.
7. **내 것으로 만든다.** `server.toml` 의 예시 프리셋을 팀이 실제로 돌리는 명령으로 바꾼다
   ([Configuration](configuration.md)). 프리셋을 바꾼 뒤에는 `rcm reload` 가 재시작 없이
   적용한다. 파일 끝에는 주석으로 단 툴체인 카탈로그가 있다. Flutter, Xcode, Android, Node,
   Python 의 프로브와 [설치 안내](configuration.md#install-hints-tools)다. 다른 컴퓨터에서
   돌면 안 되는 릴리스 · 배포 프리셋에는
   [`local_only = true`](configuration.md#keeping-a-preset-on-the-server-local_only) 를 단다.

`rcm setup` 이 쓰는 것, 거절하는 것, 찍는 것은
[Set a machine up](operating.md#set-a-machine-up-rcm-setup)에 있다. 진단표의 행과 종료
코드는 [rcm doctor](operating.md#check-a-machine-before-you-use-it-rcm-doctor)에 있다.

### 머신 더 붙이기

- **워커.** 짝짓는다. 코디네이터에서 `RCM_TOKEN` 에 관리자 토큰을 두고(`rcm token add ops --admin`
  이 만든다) `rcm pair --worker --pool default` 를 치면 한 번 쓰는 코드와 쓸 URL 을 찍고 기다린다.
  새 컴퓨터에서 `rcm setup --role worker --pair --server <rcm pair 가 찍은 URL>` 을 치면 코드를
  묻고, 토큰이 든 `worker.toml` 과 서비스 파일을 쓴다. 그다음 setup 이 찍은 시작 줄을 치고
  `rcm doctor --role worker` 를 돌린다. 이 머신에 올 프리셋이 하나도 없으면 doctor 가 종료 1 로
  알린다.

  짝짓지 않으려면 코디네이터에서 setup 이 찍은 둘째 줄
  `<rcm> token --config ~/.config/rcm/server.toml add mbp --worker` 로 워커 토큰을 만들고, 새
  컴퓨터에서는 이렇게 친다.

  ```sh
  rcm setup --role worker --server http://macmini.local:8787 --pool default --lanes 1 --yes
  ```

  서비스를 띄우기 전에 워커 토큰을 setup 이 쓴 `worker.toml` 에 `token = "…"` 으로 넣는다.
  서비스는 내 셸의 `RCM_WORKER_TOKEN` 을 보지 못한다. `--pool default` 면 코디네이터의 기본 풀
  프리셋을 받는다. 다른 풀이면 그 풀의 프리셋과 `placement = "any-capable"` 프리셋만 받는다.
  `local_only` 프리셋은 워커에 가지 않는다. `rcm machines` 가 머신 목록을 보여 준다. 나머지는
  [11. 두 번째 컴퓨터](#11-두-번째-컴퓨터)에 있다.
- **다른 클라이언트.** 코디네이터에서 `rcm pair --client` 를 치고, 그 컴퓨터에서
  `rcm setup --role client --pair --server <거기 찍힌 URL>` 을 친다. 짝짓지 않으려면 그 컴퓨터에서
  `rcm setup --role client --server http://macmini.local:8787 --yes` 를 치고 그 컴퓨터만의
  클라이언트 토큰을 쓴다.
- **아무것도 돌리지 않는 코디네이터.** `rcm setup --role coordinator --bind <address> --yes` 는
  [`lanes = 0`](configuration.md#a-server-that-only-hands-out-jobs-lanes--0) 을 쓴다. 워커가
  붙을 때까지 작업은 ETA 없이 기다리고, `local_only` 프리셋은 제출할 때 거절된다.

### 도는 설치 옆의 시험 설치

rcm 이 이미 서비스로 도는 머신에서 `rcm setup` 은 그 서비스의 설정 파일, 서비스 파일, 라벨에 쓰지
않는다. 그 서비스의 `data_dir`, venv, 체크아웃 안에도 쓰지 않는다. 그런 대상이면
`this is <label>'s config — refusing` 처럼 말하고 종료 1 로 멈추며, 이 거절을 넘기는 플래그는
없다. 시험용이나 잠깐 쓸 설치는 포트 · 라벨 · 설정 · 데이터 폴더를 따로 두고, 네트워크에 자기를
알리지 않고, 서비스 대신 터미널에서 띄운다. setup 이 `next —` 아래에 찍는 줄(서비스 설치)은
돌리지 않는다. 시험 서버는 터미널의 `rcm serve` 로 돌린다. launchd 에 들이거나 systemd 에서 켠
서비스는 로그인할 때마다 다시 뜬다.

먼저 셸의 `RCM_*` 를 지워서 도는 설치를 가리키는 값이 없게 한다. rcm 이 읽는 이름을 `unset` 으로
지운 뒤 `env | grep '^RCM_'` 이 아무것도 찍지 않아야 한다. 그래도 찍히는 이름이 있으면(예를 들어
`RCM_SERVER_PORT` 덮어쓰기) 그것도 지운다. `rcm serve` 를 띄울 터미널에서도 똑같이 한다. 토큰은
모드 600 파일에 받은 다음 그 파일에서 셸로 읽는다. 그래서 토큰이 명령 줄이나 셸 기록에 남지 않는다.

```sh
unset RCM_CONFIG RCM_SERVER RCM_TOKEN RCM_LABEL RCM_WORKER_TOKEN RCM_CLIENT_VERSION RCM_SERVER_DATA_DIR RCM_WORKER_DATA_DIR RCM_WORKER_IMPLEMENTATION RCM_WORKER_RUST_BINARY RCM_INSTALL_STANDALONE RCM_INSTALL_PY_VERSION RCM_INSTALL_PY_TARGET
env | grep '^RCM_'                             # 아무것도 찍지 않는다
rcm setup --role coordinator-worker --bind 127.0.0.1 --port 8790 --no-advertise --label com.example.rcm-test --config ~/rcm-test/server.toml --data-dir ~/rcm-test/data --yes
rcm serve --config ~/rcm-test/server.toml      # 따로 연 터미널에서. Ctrl-C 로 멈춘다
(umask 077 && rcm token --config ~/rcm-test/server.toml add test > ~/rcm-test/token) && chmod 600 ~/rcm-test/token
export RCM_TOKEN="$(cat ~/rcm-test/token)"
RCM_SERVER=http://127.0.0.1:8790 rcm check --config ~/rcm-test/server.toml
mkdir -p ~/rcm-test/job && cd ~/rcm-test/job   # 빈 폴더. rcm run 은 지금 있는 폴더를 올린다
RCM_SERVER=http://127.0.0.1:8790 rcm run ok
unset RCM_TOKEN                                # 시험 토큰이 export 된 채 남지 않게 한다
```

`umask 077` 은 서브셸 안에서만 적용된다. 그래서 토큰 파일은 `chmod` 가 돌기 전에도 셸의 umask 가
허락하는 만큼이 아니라 처음부터 본인만 읽을 수 있게 만들어진다. `rcm run` 은 지금 폴더를 올린다.
그래서 블록은 작은 빈 폴더를 만들고 거기서 작업을 보낸다(`--dir <폴더>` 를 줘도 된다). 홈 폴더에서
치면 홈 폴더를 통째로 올린다. `export RCM_TOKEN` 과 `unset RCM_TOKEN` 은 그 셸 안에서만 효력이
있으므로 블록의 줄은 같은 터미널에서 차례로 친다. `rcm serve` 만 따로 연 터미널에서 돌린다.

`rcm check --config ~/rcm-test/server.toml` 은 `RCM_SERVER` 가 없어도 시험 서버를 점검한다.
주소를 준 곳이 없으면 그 파일의 `bind` 와 `port` 를 쓴다. 도는 설치를 찾을 수도 있는 네트워크
탐색은 하지 않는다. `RCM_SERVER` 가 다른 포트를 가리키면 `warn  server config` 행이 두 포트를
적는다.

시험 설치에서도 `rcm version` · `rcm doctor` · `rcm setup` 은 도는 설치의 기본 설정 · 서비스 ·
캐시를 보여 줄 수 있다. 이 명령들은 기본 자리도 보기 때문이다. `rcm doctor --config
~/rcm-test/server.toml` 은 setup 이 `~/rcm-test/service/` 에 둔 서비스 파일로 재고, 그 파일을
설치했으면 설치한 사본으로 잰다. 그 폴더에 파일이 없거나 여럿일 때만 도는 설치의 서비스로 재고,
그 서비스가 다른 설치의 설정으로 rcm 을 띄운다고 말한다.
`rcm setup` 은 도는 설치의 `worker.toml` 이 이 설정과 별개라고 말한다. 시험 클라이언트를 시험 서버에 묶는 것은 위 블록처럼 `RCM_SERVER` 와
`RCM_TOKEN`(또는 `--server`)이다.

시험 빌드에 도는 설치의 `--config` 나 `--data-dir` 을 주지 않는다. DB 를 여는 rcm 은 그 DB 를 자기
판으로 마이그레이션한다.

### 되돌리기와 제거

setup 은 마지막 줄 바로 앞에 자기 경로가 든 `to remove: …` 줄을 찍는다. 이 줄은 남겨 둔다. 그대로
치면 서비스를 내리고, 설치된 서비스 파일이 setup 이 쓴 것일 때만 지우고, setup 이 쓴 설정 파일과
서비스 파일을 지운다. DB · 작업 로그 · 작업 공간이 든 `data_dir` 은 직접 지울 때까지 남는다. 토큰
하나는 `rcm token revoke NAME` 으로 폐기한다. rcm 자체는 `pipx uninstall remote-ci-monitor` 로
지운다.

## 한 줄 설치 (macOS · Linux)

`examples/install/rcm-install.sh` 는 한 사용자의 rcm 설치와 설정을 한 번에 한다. 릴리스 하나에 고정돼
있다. 그 릴리스의 wheel 을 받아 GitHub 가 알려 주는 지문(digest)과 견준 뒤에야 안의 Python 코드에
넘긴다. root 로는 돌지 않고 스스로 암호를 묻지 않는다. 관리자 권한이 필요한 단계는 뒤에 오고 한 번만
묻는다([관리자 단계](#관리자-단계와-코디네이터가-준-도구) 참고). rcm 을 쓸 사용자로 실행한다.

```sh
curl --proto '=https' --tlsv1.2 -fsSL <그 릴리스의 rcm-install.sh 주소> | sh
```

차례는 이렇다. Python 3.11.4 이상을 찾는다(macOS 의 Command Line Tools 껍데기는 실행하지 않는다.
쓸 만한 Python 이 없으면 python-build-standalone 에서 이 컴퓨터에 맞는 독립 Python 을 받아, 릴리스가
스크립트에 찍어 둔 SHA-256 과 맞을 때만 풀고 `~/.local/share/rcm-install/python/` 에 자기 사본을
둔다. 이 과정에 암호는 쓰이지 않는다). wheel 을 받아 확인한다. `~/.local/share/rcm-install/` 아래에 가상 환경을 만든다. 역할 없이 `rcm setup`
을 돌린다(같은 망의 코디네이터를 찾고, 아무도 답하지 않으면 이 컴퓨터가 메인이 된다). 서비스를 등록하고
워커가 등록될 때까지 기다린다. 로그인 링크를 찍고 셸의 시작 파일에 `~/.local/bin` 을 PATH 에 넣는 한
줄(`# added by rcm-install` 표시)을 더한다.

- 이 설치가 깔지 않은 서비스는 가져가지 않는다. 코디네이터 서비스, 소스 체크아웃에서 도는 서비스,
  서비스가 여럿인 컴퓨터는 아무것도 쓰기 전에 멈춘다(종료 1 또는 2). `pipx` 로 깐 표준 라벨의 워커
  서비스 하나는 넘겨받는다. 그 파일은 `~/.local/share/rcm-install/adopted-services/` 에 남고 설정은
  그대로 쓴다.
- 같은 줄을 다시 실행해도 안전하다. 멈춘 데서 이어 가고, 이미 깔린 워커에서는 서비스를 건드리지
  않는다(워커는 코디네이터의 버전을 스스로 따라간다). 설치는 한 번에 하나만 돌고 잠금은
  `~/.local/share/rcm-install.lock` 이다.
- 플래그는 `--role`, `--server`, `--pair`, `--pool`, `--lanes`, `--bind`, `--remove` 다. 스크립트는
  시험과 오프라인용으로 `--wheel FILE` 도 받는다(지문 확인을 건너뛰고 그렇다고 말한다). 코드 · 암호 ·
  토큰을 받는 플래그는 없다.
- `--remove` 는 서비스, `~/.local/bin/rcm` 링크, PATH 줄, 설치 폴더를 지운다. 설정과 데이터는 남는다.
  도는 잡이 있는 코디네이터는 거절한다. 먼저 멈춘다. 관리자 권한으로 바꾼 파일은 `--remove` 가 되돌리지
  않는다. 남겨 둔 사본의 위치를 `the earlier file … is kept at …` 줄로 알려 주고 그대로 둔다.

### 관리자 단계와 코디네이터가 준 도구

짝짓기가 끝나면 설치 프로그램은 **화면 하나**를 보이고 **질문 하나**를 한다. 화면에는 rcm 이 스스로
관리자 권한으로 할 일(예를 들어 Linux 에서 로그인하지 않아도 워커가 부팅 때 뜨게 하는
`loginctl enable-linger`, 방화벽이 켜진 macOS 에서 서비스 자신의 Python 을 미리 허용하는 일)이 먼저
나온다. 이어서 코디네이터가 보낸 설치 명령 가운데 이 컴퓨터에 없거나 버전이 다른 도구의 것이
`this machine needs, for the coordinator's presets:` 아래에 나오고, 이 컴퓨터에 해당하지 않는 도구도
적힌다. 질문은 `Run the coordinator's commands above? [y/N]` 이다. 관리자 권한이 필요한 명령이 하나도
없을 때만 `[Y/n]` 이 된다.

- 암호는 그 터미널에서 `sudo` 에게 한 번 친다. rcm 은 암호를 읽지도 넘기지도 저장하지도 않는다. 그
  뒤의 관리자 단계는 같은 sudo 표 위에서 `sudo -n -- <절대 경로 프로그램> …` 으로 돌고 셸을 거치지
  않는다. 사용자 권한 명령을 돌리기 전과 설치가 어떻게 끝나든 끝날 때 `sudo -k` 로 표를 버린다. 단계마다
  암호를 묻도록 설정된 컴퓨터는 그렇다고 알리고 단계마다 묻는다.
- 거절하거나 터미널이 없으면 관리자 권한이 필요한 일은 하나도 돌지 않는다. 워커는 그대로 등록되고
  요약에 `not done (administrator rights declined): … — run this line again to do them` 이 찍힌다. 도구
  명령은 「예」 라고 답한 뒤에만 돈다. 설치 방법이 없는 도구에 코디네이터가 보인 글 힌트는 돌리지 않는다.
- 코디네이터는 명령을 보내기만 한다. 설치 프로그램이 이 컴퓨터에서 한 번 더 검사하고(`sudo` · 셸 ·
  `env` · 해석기와 이상한 글자를 거른다) 거른 명령은 거절했다고 보인다.
- 단계는 첫 실패에서 멈추고, 그 단계에서 한 일을 나중 것부터 되돌린다(`undone: …`). 실패한 단계는
  종료 코드를 바꾸지 않는다. 관리자 단계 도중의 Ctrl-C(또는 `SIGTERM` · `SIGHUP`)는 돌던 동작을 마치게
  하고 그 단계를 되돌린 뒤 표를 버리고 128 에 신호 번호를 더한 값으로 끝낸다.
- 이미 있던 파일을 단계가 바꿀 때는 먼저 그 옆에 `.<이름>.rcm-install-before` 로 원래 파일을 복사해
  남긴다(줄이 위치를 알려 준다). 앞 실행이 죽으며 남긴 사본이 있으면 짐작하지 않고 쓰기를 멈춘다.
  그 사본을 치우고 같은 줄을 다시 실행한다.
- 관리자 권한이 필요 없는 도구는 표를 버린 뒤 터미널 없는 새 세션에서 사용자 권한으로 돈다.
  `~/fvm/default/bin` 같은 폴더는 워커 서비스 `PATH` 의 맨 앞에 들어가고, 워커를 한 번 다시 띄운 뒤
  도구마다 다시 재서 `same as coordinator`, `differs from coordinator: here X, coordinator Y`,
  `still missing` 중 하나를 찍는다. 코디네이터가 견주지 못한 버전은 까닭과 함께 나열한다.
  `nothing to install for the coordinator's presets` 는 빠진 것도 모르는 것도 없을 때만 나온다.

로그인 링크는 `http://<코디네이터>:<포트>/#/token/lt-…` 꼴이다. 토큰이 아니라 10분 동안 이 컴퓨터에서만
한 번 쓰이는 표가 실린다. 브라우저를 로그인시킬 컴퓨터에서 `rcm web` 을 실행하면 새 링크를 찍는다.
워커나 클라이언트에서는 `<이 컴퓨터>-web` 이라는 client 토큰이 들어가고, 이 컴퓨터 자신의 토큰이
폐기되면 같이 쓸 수 없게 된다.

## 1. 준비물

- 켜 둔 채로 두는 **빌드 머신** 한 대. Mac 이나 Linux, Python 3.11.4 이상.
- 일을 보낼 **세션 머신** 몇 대든. 같은 Python 조건, 그리고 빌드 머신까지 닿는 경로(같은 Wi-Fi 면
  충분하다).
- 5분.

두 쪽에 같은 패키지를 깐다. 런타임 의존성이 없다:

```sh
pipx install git+https://github.com/monocsp/remote_ci_monitor
```

## 2. 빌드 머신

**이 머신에서 rcm 이 이미 서비스로 돈다면 이 명령을 돌리지 않는다.** 이 명령은 기본
`~/.config/rcm/server.toml` 과 기본 데이터 폴더를 쓰고, 서비스가 아닌 rcm 은 여는 DB 를 자기
판으로 마이그레이션한다. 대신 [도는 설치 옆의 시험 설치](#도는-설치-옆의-시험-설치)를 따른다.

명령 셋이면 된다. 설정을 만들고, 토큰을 발급하고, 서버를 켠다.

![rcm init server 가 설정을 쓰고, rcm token add 가 토큰을 한 번 보여 주고, rcm token list 는 이름만 보여 준다](images/ui/cli-setup.png)

1. **`rcm init server`** 가 `~/.config/rcm/server.toml` 을 쓰고 그 경로를 찍는다. 열어서 예시
   프리셋을 팀이 실제로 돌리는 명령으로 바꾸고, 다른 컴퓨터의 세션을 받을 거면
   `bind = "0.0.0.0"` 으로 둔다.
2. **`rcm token add laptop`** 이 토큰을 **한 번만** 보여 준다. 바로 복사한다. 서버는 해시만
   갖고 있어서 다시 보여 줄 수 없다. 머신마다 하나씩 만들면 하나만 폐기할 수 있다.
3. **`rcm token list`** 는 이름 · 종류 · 날짜만 보여 준다. 비밀은 절대 안 나온다.
   `rcm token add ops --admin` 은 관리자 토큰, `rcm token revoke laptop` 은 폐기다.

이제 켠다:

```sh
rcm serve      # http://127.0.0.1:8787 · Ctrl-C 로 깨끗이 멈춘다
```

이 터미널은 그대로 둔다. 로그아웃해도 계속 돌게 하려면
[빌드 머신 운영](operating.md#run-as-a-service)의 서비스 파일을 쓴다.

**`rcm setup` 에 맡겨 서비스까지 쓰게 할 수도 있다.**
`rcm setup --role coordinator-worker --bind 127.0.0.1 --yes` 는 같은 템플릿으로 같은 `server.toml` 을
쓰고, `~/.config/rcm/service/` 아래에 launchd 나 systemd 파일도 쓴다. 그리고 그 서비스를 설치하고
띄우는 줄과 토큰을 만드는 줄을 찍는다. 그 줄은 setup 이 직접 실행하지 않는다. 서비스가 돌고 이
머신에 클라이언트 토큰이 있으면 `rcm doctor --role coordinator-worker` 가 이 머신이 무엇을 빌드하고
시험할 수 있는지, 먼저 무엇을 깔아야 하는지 알려 준다. 차례는
[처음 설정](#처음-설정-역할을-고르고-설정한다)에 있다.

### 다른 컴퓨터에 열기

새 서버는 `127.0.0.1` 에서만 접속을 받으므로 이 머신에서만 쓸 수 있다. 다른 컴퓨터도 쓰게 하려면
`server.toml` 의 `bind` 에 이 머신의 Tailscale 주소나 LAN 주소를 적는다. 이 머신의 모든 주소로
받으려면 `0.0.0.0` 을 적는다. 그다음 서버를 다시 띄운다. macOS 에서는 방화벽 창이 뜨면 Python 을
허용한다. 그러고 나서 다른 컴퓨터에서 확인한다.

```sh
curl http://<빌드머신>:8787/api/health
```

- **서버 찾기.** 루프백이 아닌 주소로 연 서버는 네트워크에 자기를 알리기도 한다(`_rcm._tcp`,
  mDNS/DNS-SD). `advertise = false` 로 끄고 `advertise_name` 으로 이름을 바꾼다. 이때 나가는 것은
  서버 이름 · 포트 · 버전 · 레인 수 · LAN 주소뿐이고 토큰 · 프리셋 · 경로는 나가지 않는다.
- **링크.** `0.0.0.0` 으로 열 때는 `public_url` 을 적는다. 그래야 `rcm run` 이 찍는 작업 URL 이 다른
  컴퓨터에서 열린다.
- **포트.** `rcm serve --port 8790` 을 치거나 설정에 `port = …` 를 적는다.
- **관리자 토큰.** `rcm token add ops --admin` 이 만든다. 이 토큰으로 큐를 일시정지하고 재개하고,
  아무 작업이나 취소하고, 아무 로그나 읽고, 짝짓기 창을 열 수 있다.
- **토큰 없이 되는 것.** `read_auth` 가 `"none"` 이면 큐와 보관함을 읽을 수 있다. 토큰 없이 받는
  쓰기도 몇 가지 있다. 예를 들어 `POST /pair/hello` 에서는 서버가 자기가 누구인지 증명하고 아무것도
  바꾸지 않는다. `POST /pair/exchange` 는 한 번 쓰는 코드를 토큰으로 바꾸고, 관리자가 `rcm pair` 로 연
  창 안에서만 된다. 나머지는 [보안 문서](operating.md#security-notes)에 있다.

## 3. 내 컴퓨터

세션이 알아야 하는 건 두 가지다. 서버가 **어디** 있는지, 그리고 **내가 누구**인지. 자동이 되는
건 앞의 하나뿐이고, 그 차이를 알고 시작하는 게 낫다.

같은 네트워크라면 첫 번째는 답하지 않아도 된다. 뭐가 있는지 물어보자:

![rcm discover 가 이 네트워크의 서버를 주소 · 버전 · lane 수와 함께 보여 준다](images/ui/cli-discover.png)

1. 머리줄이 칸 이름을 알려 준다. 서버 이름 · 주소 · 버전 · lane 수.
2. 서버 하나에 한 줄. 딱 하나만 나오면 토큰이 없는 클라이언트나 짝지은 클라이언트는 설정에서
   `server` 를 아예 빼도 된다. rcm 이 그걸 쓴다. 짝짓지 않고 토큰을 든 클라이언트는 주소가
   있어야 한다(아래). 아무것도 안 나오면 서버가 다른 네트워크에 있거나 `advertise` 가 꺼진
   것이다. 그럴 땐 주소를 직접 적는다.
3. 묻는 컴퓨터에서 도는 서버는 여럿이어도 다 나온다. rcm 이 루프백 인터페이스로도 묻고, 서버마다
   거기서 답하기 때문이다. 다른 컴퓨터의 서버는 네트워크로 온 질문을 들어야 한다. macOS 에서 그런
   서버가 빠지면 그 `rcm serve` 를 돌리는 프로세스에 로컬 네트워크 권한이 있는지 본다(시스템 설정 >
   개인정보 보호 및 보안 > 로컬 네트워크).

`server` 를 비우려면 **양쪽 머신 다 rcm 0.2.2 이상**이어야 하고, 토큰을 든 클라이언트는 짝지어
있어야 한다. 그 아래 클라이언트에는 발견
기능이 아예 없다. `no server configured` 로 멈추고, `rcm worker` 와 달리 서버와 버전을 맞춰
보지도 않아서 진짜 원인을 짚어 주는 것도 없다. 애매하면 주소를 적자
(`http://<빌드머신>.local:8787`). 비용도 없고 언제나 된다.

**네트워크에 서버가 여럿일 때.** 발견이 rcm 서버를 둘 이상 찾으면 클라이언트는 하나를 고르지
않는다. 서버마다 이름과 주소를 늘어놓고 `several rcm servers on this network: … — pick one with
--server or client.toml` 로 멈춘다. 그중 하나를 적는다. 명령 하나에만 쓰려면 `--server
http://192.0.2.10:8787` 을 붙이고, 계속 쓰려면 `client.toml` 에 `server = "http://192.0.2.10:8787"`
을 적는다. `server = "auto"` 인 워커는 짝지어 있어야 하고, 짝지은 코디네이터임을 증명하는 서버
하나를 쓴다. `server_name` 으로는 고르지 않는다. `rcm setup --role client` 는 네트워크를 뒤지지
않는다. `--server` 가 꼭 있어야 한다. 토큰이 없는 클라이언트나 짝지은 클라이언트는 나중에
`client.toml` 에서 `server` 줄을 지우거나 `server = "auto"` 로 바꿔 발견을 쓸 수 있다. 서버가
답하는 이름은 짧은 호스트 이름이고, 바꾸려면 그 서버의 `server.toml` 에 `advertise_name` 을 적는다.
`rcm setup` 에는 그 값을 받는 플래그가 없다.

**토큰은 발견되지 않는다.** 토큰을 얻는 길은 둘이다. **짝짓기**: 빌드 머신에서 관리자 토큰을 두고
`rcm pair --client` 를 치면 한 번 쓰는 코드와 쓸 URL 이 나온다. 이 컴퓨터에서
`rcm setup --role client --pair --server <거기 찍힌 URL>` 을 치면 코드를 묻고, 서버 주소와
클라이언트 토큰과 짝짓기 비밀을 `client.toml`(모드 600)에 쓴다. 그 뒤로 이 컴퓨터는 토큰을 보내기
전에 그 서버가 짝지은 코디네이터인지 확인하고, `server` 를 `"auto"` 로 둬도 된다. **손으로**:
빌드 머신에서 `rcm token add` 를 치면 서버의 DB 에 바로 쓰고 토큰을 한 번 찍는다. 그 토큰은
누군가 옮겨야 한다. 짝짓지 않은 채 토큰을 든 클라이언트는 `client.toml` 에 서버 URL 이 있어야 한다.
`server` 가 비었거나 `"auto"` 면 아무것도 보내기 전에 종료 2 로 멈춘다. 그래야 네트워크의 다른
머신이 먼저 답해서 토큰을 받아 가지 못한다. 그래서 새 머신의 첫 화면이 이런 모양인 건 정상이다:

```
ok    server    v0.2.3 (found on this network)
FAIL  token     no token
ok    presets   gate, gate-smoke, ...
ok    pools     default (1 lane)
```

초록 셋에 빨강 하나. 서버는 토큰 없이도 큐를 보여 줄 만큼 열려 있어서(`read_auth = "none"`) 다
된 것처럼 보인다. 아니다. 쓰기는 전부 토큰이 필요하고, 짝짓거나 토큰을 옮기는 것이 남은 유일한
단계다.

손으로 할 때는 `~/.config/rcm/client.toml` 을 쓴다. 토큰이 들어가니 남이 읽으면 안 된다:

```sh
mkdir -p ~/.config/rcm && cat > ~/.config/rcm/client.toml <<'EOF'
server = "http://macmini.local:8787"   # 짝짓지 않은 토큰에는 이 URL 이 있어야 한다
token = "<2번에서 받은 토큰>"
label = "alice@laptop"                 # 큐에 요청자로 보일 이름
EOF
chmod 600 ~/.config/rcm/client.toml
```

`rcm setup --role client --server http://macmini.local:8787 --yes` 는 토큰만 빼고 같은 파일을 쓴다.
토큰 줄은 직접 넣거나 `RCM_TOKEN` 으로 준다. 짝짓기로 하면 토큰은 setup 이 써 준다. 그때는
`RCM_TOKEN` 을 두지 않는다. 그 토큰을 덮어쓰기 때문이다.

진짜 작업을 맡기기 전에 경로 전체를 증명한다:

![rcm check 가 확인한 것마다 한 줄씩 찍는다 — server · client · token · presets · pools · timezone · storage](images/ui/cli-check.png)

1. **server** — 어떤 주소를 썼고 서버가 어떤 버전으로 답했는지. 버전이 많이 다르면 맞추는 게
   좋다(`rcm worker` 는 아예 거부한다). 내 `rcm` 은 서버 버전을 스스로 따라간다. 서버가 다른
   버전을 돌리면 다음 명령이 서버의 wheel(`/client/remote_ci_monitor-<version>-py3-none-any.whl`)을
   받아 `rcm: following server v…` 를 한 번 찍고 그 코드로 돈다. 바로 아래 `client` 행이 그것을
   `following (installed v…)` 로 보여 준다. 따라가지 못했으면 그 이유와 서버 wheel 을 손으로 까는
   명령 한 줄을 찍는다. 설치한 rcm 을 그대로 쓰려면 `RCM_CLIENT_VERSION=installed` 를 두거나 한
   번만 `--no-follow` 를 붙인다. `--help` 는 언제나 설치한 rcm 의 도움말을 보인다. 자세한 건
   [keeping clients on the server's version](operating.md#keeping-clients-on-the-servers-version).
2. **token** — 이 토큰이 어느 이름의 것인지, 관리자인지. 여기가 `FAIL` 이면 토큰이 틀렸거나
   폐기된 것이고, 나머지는 전부 안 된다.
3. **presets · pools** — 이 서버가 무엇을 제공하는지, 그리고 지금 실제로 돌 수 있는지. 살아 있는
   워커가 없는 풀이 바로 「작업이 영영 안 시작되는」 이유다.

모든 줄이 `ok` 여야 한다. `warn` 줄은 알림이지 실패가 아니다. `rcm check` 는 그래도 0 으로 끝난다.

### Windows

rcm 은 Windows 11 에서 바로 돈다. 작업을 보낼 수도 있고, 워커로 작업을 돌릴 수도 있고, 큐를 맡는
코디네이터가 될 수도 있다. 코디네이터의 명령은 Windows 에서도 쓴다: `rcm init server`, `rcm serve`,
`rcm token`, `rcm gc --dry-run --config`, `rcm check --config`, 코디네이터 역할의 `rcm doctor`. 코디네이터는
터미널에서 직접 띄워도 되고, `rcm setup` 으로 설치해도 된다:

```
rcm setup --role coordinator --bind 192.0.2.10 --yes
rcm setup --revert-network
```

**코디네이터 설치.** `rcm setup --role coordinator` 는 `server.toml` 과 작업 스케줄러 파일을 쓰고, Windows 에
**관리자 승인 창을 한 번** 요청한다. `coordinator-worker` 는 이 컴퓨터에서 작업도 돌리므로 `lanes` 가 있는
`server.toml` 하나와 작업 하나를 만든다. 승인 뒤의 단계는 세 가지를 차례로 하고, 하나가 실패하면 거기서 멈춘다.

- 부팅 작업 `com.remote-ci-monitor.server` 를 등록한다. 이 작업은 암호 없이, 관리자 권한 없이 내 계정으로 돈다.
  작업이 띄우는 지킴이가 `rcm serve` 를 시작하고, 죽으면 다시 시작하며, 로그는 rcm 의 로그 폴더에 있는
  `server.log` 에 쓴다. 같은 이름의 작업이 이미 있는데 setup 이 쓰는 작업과 다르면(다른 프로그램, 다른
  계정, 다른 설정 파일) 덮어쓰지 않는다. 종료 코드 1 로 멈추고 그 작업을 끝내고 지우는 두 줄,
  `schtasks /End /TN <이름>` 과 `schtasks /Delete /TN <이름>` 을 찍는다. 그 작업이 필요 없다면 관리자
  PowerShell 에서 그 두 줄을 치면 된다.
- 코디네이터를 위해 Windows 방화벽을 연다. 서버의 TCP 포트와 mDNS 검색용 규칙 각각 하나이고, 개인 네트워크와
  도메인 네트워크에만 적용된다. 규칙은 프로그램이 아니라 포트에 묶는다. Python 의 경로가 바뀌는 업그레이드를
  해도 규칙이 어긋나지 않는다. setup 은 자기가 만들었거나 받아들인 규칙만, 기록해 둔 이름으로 지운다. 같은 이름에
  같은 모양의 규칙이 이미 있으면 받아들여 `adopted` 로 기록하고, 모양이 다른 같은 이름의 규칙은 건드리지 않고
  멈춘다. 「만들려 한다」는 기록만 남은 항목은 아무것도 지우지 않는다. 먼저 규칙을 읽어 보고, rcm 이 만드는
  모양일 때만 만든 것으로 기록한다. 다른 포트로 setup 을 다시 실행하면 돌고 있는 작업을 다시 띄워 새 포트로 듣게
  하고, 다시 도는 것을 본 뒤에야 옛 포트의 규칙을 지운다(새 서버 작업이 전에 등록되어 있지 않았을 때도 같다). 다시 띄운 것을
  확인하지 못하면 `restart required` 라고 말하고 규칙 둘을 모두 둔다. 같은 설정으로 다음에 실행하면 그 작업을 다시 띄운다(관리자 단계가 첫 변경 앞에 그 쪽지를 기록에 적으므로 앞 단계가
  실패해도 쪽지는 남는다).
  setup 은 있는 설정의 `[server]` 표를 읽어 포트나 주소가 바뀌었는지 정한다. 읽을 수 없는 설정은 바뀐 것으로 센다.
- 서버가 쓰는 네트워크가 **공용(Public)** 이면 개인(Private)으로 바꿀지 묻는다. 기본 답은 아니오다. `--yes`
  를 주면 묻지도 않고 바꾸지도 않으며, 그 사실을 말해 준다. 서버가 쓰는 네트워크는 `--bind` 주소를 가진
  어댑터의 네트워크이고, 모든 주소에 묶었으면 기본 경로가 쓰는 어댑터의 네트워크다. 그 어댑터가 가상이거나 터널(예: Tailscale)이면 세지 않는다.
  그러면 setup 은 공용 네트워크에 있는, 세는 어댑터가 정확히 하나일 때 그 어댑터를 쓰고, 아니면 알 수
  없다고 본다. 공용 네트워크는 규칙이 있어도
  다른 컴퓨터의 접속을 막는다. 바꾸는 것은 그 네트워크 하나뿐이다. 다른 공용 네트워크는 한 줄로 이름만
  말하고 그대로 두며, 서버가 어느 네트워크를 쓰는지 알 수 없으면 묻지도 바꾸지도 않는다.
- 전에 코디네이터 역할에서 떠났고 되돌리기가 남아 있는데, 되돌리면 서버가 쓰는 네트워크가 다시 공용이 되면
  그 네트워크를 개인으로 둘지 한 번 묻는다. 예: 되돌리기가 그 네트워크를 건너뛰고 기록을 남긴다. 아니요:
  되돌리기를 하고, 다른 컴퓨터가 서버에 닿을 수 없다고 경고한다. `--yes` 이면 묻지 않고 개인으로 둔 뒤 그렇게
  말한다. 서버가 어느 네트워크를 쓰는지 알 수 없으면, 되돌리기가 다시 공용으로 만들 기록된 네트워크마다
  같은 질문을 한다(엔터는 개인으로 둔다. `--yes` 는 개인으로 두고 그렇게 말한다). 되돌리기가 묻지도
  않고 서버를 끊으면 안 되기 때문이다.

승인 창에서 「아니요」를 누르면 아무것도 바뀌지 않고 종료 코드 1 로 끝난다. 관리자 단계가 이번 실행의 결과를
남기지 않고 끝나면 setup 은 `result unknown` 이라고 말하고, 쓴 파일을 그대로 두고(작업과 규칙이 이미 있을 수
있다) 종료 코드 1 로 끝난다. `rcm doctor` 를 돌리거나 setup 을 다시 실행한다. 한 단계가 자기가 무엇을 했는지
알 수 없을 때(시간 초과나 다시 읽지 못한 변경)도 같다. setup 은 `result unknown: <단계 이름>` 과 까닭을 말하고,
파일과 기록을 모두 그대로 두며 종료 코드 1 로 끝난다. 모든 단계가 아무것도 바꾸지 않은 것을 본 경우에만 쓴 파일을
되돌리고 `nothing was changed` 라고 말한다. 되돌리지 못한 파일이 있으면 그 파일의 이름을 말한다. setup 은 작업의
상태를 도는 중으로 읽었을 때만 서버가 지금 돈다고 말하고, 아니면 시작을 요청했다고, 또는 다음 부팅에 시작한다고
말한다. 다른 관리자 단계(두 번째 setup 이나 되돌리기)가 돌고 있으면 이 단계는 잠깐 기다린 뒤 잠금의 이름을 말하며
아무것도 바꾸지 않고 멈춘다. 다른 setup 이 승인 창에서 기다리는 동안 시작한 setup 은 그것을 기다리지 않는다.
아무것도 쓰기 전에 `another setup is running` 이라고 말하고 멈춘다. 먼저 시작한 setup 이 첫 쓰기부터 쓴 파일을
되돌릴지 정할 때까지 설정 잠금을 쥐고 있기 때문이다. `--config` 와 `--service-file` 은 서로 다른 파일이어야 한다. 같은 파일이면 setup 은
아무것도 쓰기 전에 거절한다(어느 플랫폼에서나). 같은 이름의 작업은 프로그램, 인자(글자 그대로), 작업 폴더, 계정,
권한, 동작, 방아쇠(속성까지), 설정(우선순위와 실패 때 다시 시작도)이 모두 같을 때만 setup 이 쓰는 작업으로 센다(방아쇠를
꺼 둔 작업은 같은 작업이 아니다). 관리자 단계가 결과를 쓰지 못했거나 `installed.json` 에서 모양이 틀린 항목을
찾으면 setup 은 종료 코드 1 로 끝나고 기록을 그대로 둔다. 한 단계가 다른 단계가 바꾼 뒤에 실패하면 setup 은 쓴
파일을 두고 무엇을 남겼는지 말한다. 승인 창 뒤에 쓴 파일을 되돌릴 때는 쓴 뒤에 바뀌었거나 지워졌거나 읽을 수 없게 된
파일을 두고, 셋 중 어느 것인지 말한다. 관리자 단계의 줄은 `the administrator step changed nothing` 이라고 말하고,
`nothing was changed` 는 어느 단계도 바꾸지 않은 것을 본 setup 이 하는 말이다. 관리자 단계가 말하지 않은 작업 상태는 `unreported` 로 보인다. 관리자 단계는 아무것도 하기 전에 rcm
의 파이썬 파일을 모두 승인 창에서 본 것과 견준다. 이 검사는 승인 창이 보여 주는 명령 줄 안에 있다. rcm 은 검사한
바이트만 실행한다. 검사한 파이썬 파일을 메모리에 쥐고 거기서 모듈을 읽으며, 관리자 단계는 시작하기 전에 꾸러미를
한 번 더 검사한다. 그래서 rcm 곁에 둔 파일이 그 자리를 대신할 수 없다. 꾸러미 안에 컴파일된 파일이 있으면
`rcm cannot run its administrator step with compiled files inside the package` 를 찍고 종료 코드 2 로 멈춘다. 하나라도 바뀌었으면
`the rcm files changed between the prompt and the run; nothing was done` 를 찍고 종료 코드 2 로 멈추며,
setup 은 `result unknown` 이 아니라 아무것도 하지 않았다고 말한다. 파이썬 설치 자체(인터프리터와
표준 라이브러리)는 검사하지 않는다. setup 이 한 일은
`%ProgramData%\rcm\installed.json` 에 기록한다. 관리자만 쓸 수 있는 폴더이고, **관리자 단계가 믿는 것은 이
파일뿐이다.** `rcm setup --revert-network` 는 그 기록을 보고 방화벽 규칙과 네트워크 변경을 되돌린다. 승인 창을
한 번 더 띄우고, 워커를 돌리는 계정에서만 된다. 다른 관리자가 실행하면 그렇게 말하고 아무것도 바꾸지 않는다.
다른 옵션은 받지 않는다. 기록된 네트워크가 지금 연결돼 있지 않거나 그 어댑터가 지금 다른 네트워크에 있으면 되돌리지 않고
기록을 남기며, `not reverted` 줄을 찍고 종료 코드 1 로 끝난다. 그 네트워크에 연결한 뒤 다시 실행한다.
"Private 으로 바꾸려 한다" 는 기록만 남은 네트워크는 Private 으로 읽혀도 되돌리지 않는다. 사용자가 바꾼 것일 수 있으므로
네트워크를 그대로 두고 기록을 남기며 종료 코드 1 로 끝난다. rcm 이 바꾼 것이라면 Windows 네트워크 설정에서 직접 Public
으로 돌린 뒤 되돌리기를 다시 실행해 기록을 지운다. 보통의 setup 도 같다. Private 으로 읽히는 그런 기록은 그대로 두고
말만 하며, 그 네트워크를 바꾼 것으로 기록하지 않는다.
되돌리기가 남아 있는데 setup 이 `installed.json` 을 읽지 못하면 이번 실행에서는 어느 네트워크도 되돌리지 않고,
표시를 남기며, 나중에 `rcm setup --revert-network` 를 실행하라고 말한다. 되돌린 뒤 표시를 지우지 못하면 setup 은
그렇게 말하고 종료 코드 1 로 끝난다. setup 이 찍는 제거 안내의 끝은 방화벽 명령이 아니라 `rcm setup --revert-network`
이다.
막힌 네트워크 항목을 손으로 지우려면 관리자가 `%ProgramData%\rcm\installed.json` 을 열어
`network.profiles` 키(`network` 아래 `profiles`) 목록에서 그 항목을 지운다.
`rcm init worker --service-file` 도 작업 스케줄러 파일을 쓰고, 그 파일을 등록하는
`schtasks /Create … /XML` 줄을 찍는다.

**Windows 에 바로 깔까, WSL 안에 깔까?** 돌릴 작업에 무엇이 필요한지 보고 고른다.

| | Windows 에 바로 | [WSL 안에](#windows-wsl) |
|---|---|---|
| 작업 보내기 | 된다 | 된다 |
| 돌릴 수 있는 작업 | Windows 프로그램: `.exe`, `.cmd`, PowerShell, Python | Linux 프로그램과 `sh` · `bash` 스크립트 |
| 워커 설치 | [한 번 실행](#한-번-실행해서-워커로-만들기)하거나 [손으로](#손으로-깔기) 한다 | 스크립트가 한다 |

한 컴퓨터에 둘 다 두어도 된다. rcm 은 이 둘을 머신 둘로 본다. 그래서
[`concurrency_scope = "host"`](configuration.md#concurrency-groups-across-machines-concurrency_scope)
그룹의 작업도 양쪽에서 하나씩 함께 돌 수 있다.

Windows 에 바로 깔려면 이 컴퓨터와 코디네이터에 모두 v0.15.1 다음 판이 필요하다. v0.15.1 까지의 판은
Windows 에서 워커를 돌리지 못하고 설치 파일도 들어 있지 않다.

#### 한 번 실행해서 워커로 만들기

Windows 컴퓨터에서 파일 하나를 실행한다. 사람은 물음에 답하고, 코디네이터의 웹 페이지에서 이 컴퓨터를
연결하고, 관리자 승인 창을 한 번 승인한다.

1. **내려받아 두 번 누른다.** [`rcm-install-windows.cmd`](../examples/windows/rcm-install-windows.cmd) 를
   저장하고(그 페이지의 「Download raw file」) 워커를 맡길 계정으로 로그인해서 두 번 누른다. 이 파일은
   자기 릴리스의 [`rcm-install-windows.ps1`](../examples/windows/rcm-install-windows.ps1) 을 받아 실행한다.
   진짜 릴리스에서 받는 것은 아직 해 보지 않았다.

   관리자 권한으로 실행하지 않는다. 그러면 종료 코드 2 로 멈추고
   `run this in an ordinary window, not as administrator; it asks for the rights it needs` 를 찍는다.
   기본 Administrator 계정이나 사용자 계정 컨트롤을 끈 계정처럼 프로그램이 늘 관리자 권한으로 도는
   계정에서는 매번 종료 코드 2 로 멈춘다. 그런 컴퓨터에서는 보통 계정을 쓴다.
2. **Python, rcm, Git.** 스크립트가 rcm 을 이 계정에만 깐다. Python 3.12 와 Git 은 없을 때만 같은
   방식으로 깐다. 이 둘은 winget 을 불러 까는데 진짜 winget 으로는 아직 해 보지 않았다. winget 이
   실패하면 python.org 에서 Python 3.12(64비트)를, git-scm.com 에서 Git 을 받아 깔고 파일을 다시
   실행한다. Git 이 없어도 설치는 이어지지만 git 에서 파일을 받는 작업은 이 컴퓨터에서 돌지 못한다.
3. **어느 코디네이터인가.** 스크립트가 같은 네트워크에서 찾는다. 하나만 답하면 이름과 주소를 보이고
   `Is this your coordinator? [y/N]` 라고 묻는다. 이 네트워크의 어떤 기기든 답할 수 있으므로 주소를
   견주어 본 뒤 `y` 를 친다. 다른 답을 하면 아무 데도 연결하지 않고 종료 코드 2 로 멈춘다. 그때는 아래처럼
   `-Server` 를 주고 다시 실행한다. 답이 없거나 여럿이면 이 네트워크에
   있는 모든 코디네이터의 Nearby 페이지에 이 컴퓨터가 나타난다.

   주소를 직접 주어도 된다. 믿지 못하는 네트워크에서는 주소를 주는 편이 안전하다. PowerShell 로 파일이
   있는 폴더에 가서 친다:

   ```powershell
   .\rcm-install-windows.cmd -Server http://192.0.2.10:8787
   ```

4. **Nearby 페이지에서 연결한다.** 창에 짝짓기 코드가 나오고 스크립트는 60분까지 기다린다. 브라우저로
   코디네이터의 페이지를 열고 **Nearby**(근처 기기) 탭으로 간다(`http://192.0.2.10:8787/#/nearby`). 이
   컴퓨터의 이름과 표지 옆에 있는 **Connect**(연결)를 누른다. 열린 창의 풀 칸에는 `default` 가 들어
   있으므로 지우고 `windows` 라고 친다(`-Pool` 을 주었으면 그 풀). 그다음 코드를 친다. 다른 풀을 고르면 연결되지 않는다.
   그때는 페이지에서 **Cancel**(취소)을 누르고 스크립트가 새로 보인 코드를 쓴다.

   이 페이지에는 관리자 토큰이 필요하다. 브라우저에 이미 들어 있으면 묻지 않는다. 없으면 코디네이터에서
   `rcm token add <name> --admin` 으로 한 번 만든다.
5. **관리자 승인 창을 승인한다.** Windows 가 한 번 묻는다. 이 권한은 워커를 Windows 와 함께 띄우는
   예약 작업을 등록할 때만 쓴다. 워커와 작업은 관리자 권한 없이 돌고 암호는 저장하지 않는다. 거절하면
   종료 코드 1 로 끝나고 관리자 PowerShell 창에 칠 줄을 찍는다. 진짜 관리자 승인 창과 예약 작업은 아직
   해 보지 않았다. 대신하는 프로그램으로만 시험했다.
6. **끝.** 종료 코드 0 은 워커가 코디네이터에 등록된 것을 스크립트가 보았다는 뜻이다. 그때부터
   `rcm machines` 에 이 컴퓨터가 나온다. Windows 와 함께 켜지는 것도 아직 해 보지 않았다. 직접
   확인하려면 다시 시작하고 로그인하지 않은 채 5분을 기다린 뒤 다른 컴퓨터에서 `rcm machines` 를 친다.

   코디네이터에 `windows` 풀의 프리셋이 있어야 작업이 온다. [손으로 깔기](#손으로-깔기)의 6번에 예가
   있다.

**언제든 다시 실행해도 된다.** 실패한 뒤에도 같다. 있는 것은 그대로 두고 멈춘 곳부터 이어 간다. 도는
워커를 끝내지 않고, 워커가 도는 동안에는 rcm 과 그 폴더를 바꾸지 않는다. 예약 작업은 있는데 워커가
돌지 않으면 예약 작업을 시작하고, 이때 Windows 가 관리자 권한을 다시 물을 수 있다. 다른 코디네이터와
짝지은 워커나, 이름은 같은데 내용이 다른 예약 작업이 있으면 그대로 두고 할 일을 말한다.

| 옵션 | 하는 일 |
|---|---|
| `-Role NAME` | `worker`, `coordinator-worker`, `coordinator` 가운데 하나다. 주지 않으면 네트워크가 정한다 |
| `-Uninstall` | rcm 이 방화벽과 네트워크와 키에 바꾼 것을 되돌린다. OpenSSH 서버는 묻고 나서만 지운다 |
| `-Server URL` | 찾지 않고 이 주소의 코디네이터를 쓴다 |
| `-Pair` | Nearby 페이지를 쓰는 대신, 코디네이터에서 `rcm pair --worker --pool windows` 가 찍은 코드를 여기에 친다. `-Server` 가 필요하다 |
| `-Pool NAME` | 워커의 풀. 주지 않으면 `windows` 다. `-Pair` 를 주면 코디네이터가 정한다 |
| `-Lanes N` | 한꺼번에 돌릴 작업 수. 1 에서 64 까지이고 주지 않으면 1 이다. 이미 있는 `worker.toml` 은 바꾸지 않는다 |
| `-Wheel FILE` | 릴리스 대신 이 파일을 깐다. 지문을 견주지 않는다. 시험할 때 쓴다 |

종료 코드는 셋이다. 0 은 워커가 등록된 것을 보았다는 뜻이다. 1 은 어떤 단계가 실패한 것이고 다시
실행하면 거기서 이어 간다. 2 는 옵션이 틀렸거나 이 창 또는 이 컴퓨터에서는 할 수 없다는 뜻이다.

**워커만이 아니다.** 이 파일은 워커만이 아니라 rcm 의 Windows 설치기다. `-Role` 이 이 컴퓨터가 무엇이
될지 정한다. `worker`, `coordinator-worker`(작업도 도는 코디네이터), `coordinator` 가운데 하나다.
주지 않으면 설치기가 네트워크를 찾아본다. 코디네이터가 없으면 이 컴퓨터를 워커가 딸린 코디네이터로
만들고, 하나가 있으면 3 단계처럼 묻고 워커로 만든다. 관리자 권한은 모든 일에 한 번만 묻는다. 대상은
Windows 가 시작할 때 rcm 을 띄우는 작업, 코디네이터의 방화벽 규칙과 네트워크 범주(워커 설치도 대기
서버 작업을 등록하고 서버 포트를 개인 · 도메인 망에만 열어 나중에 승격할 수 있게 한다), 그리고 사용자가
예라고 할 때만 OpenSSH 서버다. 관리자 계정이면 같은 승인 창에서 코디네이터의 키도
`%ProgramData%\ssh\administrators_authorized_keys` 에 한 줄 넣고, 그 줄은 30일 뒤에 만료된다. 관리자
권한이 없는 계정은 키 때문에 승인 창을 따로 보지 않는다. Windows 나 사용자가 아니요라고 하면 아무것도
바뀌지 않고 스크립트는 종료 코드 1 로 끝나며, 다시 실행하면 처음부터 한다. 이 모두를 진짜 관리자 승인
창, 진짜 OpenSSH 서버, 진짜 작업으로는 아직 해 보지 않았고 대역으로만 시험했다.

**올리기.** rcm 의 판마다 `%LOCALAPPDATA%\Programs\rcm\versions\<판>\venv` 에 자기 폴더가 있다.
코디네이터에서 더 새 릴리스의 파일을 실행하면 도는 작업이 끝나기를 기다리고(그동안 코디네이터는 쉰다),
서버 작업을 멈추고, 같은 관리자 단계에서 새 판으로 바꾼 뒤 코디네이터에 판을 묻는다. 새 판이 답하지
않거나 데이터베이스가 열리지 않으면 사용자에게 물은 다음 옛 판과 옛 데이터베이스 사본을 되돌려 놓는다.
워커에게는 이런 일이 필요 없다. 워커는 코디네이터의 판을 스스로 따라간다. 옛 판 폴더는 사용자가 지울
때까지 남는다.

**파일 옮기기.** rcm 1.1.0 이전에 깐 컴퓨터는 파일이 `%USERPROFILE%` 아래에 있다. 설치기는 같은 관리자
단계에서 그 파일을 `%LOCALAPPDATA%\rcm` 으로 옮긴다. 먼저 워커를 끝내는데, 코디네이터와 프로세스
트리가 둘 다 다시 돌릴 수 없는 작업이 없다고 말할 때만 그렇게 한다. 30분까지 기다리고, 그렇게 말하지
않으면 아무것도 옮기지 않는다. 옮기다 멈췄으면 다시 실행한다. 남은 이름부터 이어 가고 짝짓기와 토큰은
그대로다. 그때까지 작업이 꺼져 있으면 다른 rcm 명령이 `rcm did not finish moving its files to
%LOCALAPPDATA%\rcm; run the Windows installer again to finish` 한 줄을 찍는다. `%USERPROFILE%` 과
`%LOCALAPPDATA%` 가 다른 볼륨에 있으면 옮기지 않고 한 줄로 그렇게 말한다. 코디네이터의 넘김이 데이터
폴더 곁에 `.before-<id>` 폴더를 남겨 두었을 때도 옮기지 않는다.

**`rcm setup --apply-ssh-key`.** 관리자 계정에서는 코디네이터가 내놓는 키를 승격된 창에서만 바꿀 수 있다.
`rcm setup --apply-ssh-key` 는 관리자 승인 창을 한 번 띄우고, 코디네이터의 지금 키를 받아 그 지문과
코디네이터와 계정을 보인 뒤 묻고, rcm 줄 하나만 바꾼다. 그 뒤 바꿀 것이 있다는 표시
`ssh-admin-wanted` 를 지운다. 워커를 돌리는 계정에서 실행한다. 다른 계정에서는 아무것도 바꾸지 않고
그렇다고 말하며, 어느 계정이 워커를 돌리는지 기록이 없으면 `run the Windows installer first` 라고 말한다.

**`-Uninstall`** 은 rcm 이 바꾼 방화벽 규칙과 네트워크 범주를 되돌리고, 관리자 키 파일에서 rcm 줄을
뺀다. rcm 이 깐 OpenSSH 서버는 사용자가 예라고 할 때만 지운다. 기본 답은 아니요다.

옛 이름 `rcm-native-worker.cmd` 와 `rcm-native-worker.ps1` 은 한 줄짜리 파일로 남아 모든 옵션을 새
파일에 그대로 넘긴다. 새 `rcm-install-windows.cmd` · `.ps1` 이 옆에 있어야 한다. 옛 `.cmd` 만 있으면
아무것도 받지 않고, 새 파일을 어디서 받는지만 말하고 끝난다.

**Windows 에서 rcm 의 파일이 있는 곳.** `%LOCALAPPDATA%\rcm` 아래에 있다. `config`(토큰이 든 `worker.toml` 과 `client.toml`),
`data`, `worker`(로그와 작업 폴더), `state`(보낸 작업의 기록이라 `rcm cancel` 이 찾는다), `cache`(서버에서 받은 rcm),
`logs` 다. 1.1.0 이전에 깐 컴퓨터는 `%USERPROFILE%\.config\rcm`, `%USERPROFILE%\.local\share\rcm-worker`, `%USERPROFILE%\.local\state\rcm`,
`%USERPROFILE%\.cache\rcm` 에 있다. rcm 은 그 자리를 그대로 쓰고, 그렇다는 한 줄을 찍고, 아무것도 옮기지 않는다. 옮기는 일은
설치기만 한다. 같은 파일이 두 곳에 다 있으면 새 자리를 쓰고, 읽지 않는 옛 경로를 말하는 경고를 한 줄 찍는다.
사람이 직접 준 자리(`--config`, `data_dir`, `XDG_CONFIG_HOME`, `XDG_STATE_HOME`, `XDG_CACHE_HOME`, `RCM_*` 변수)는 늘 이긴다. 설치기가 파일을
옮기는 동안에는 다른 rcm 명령이 아무것도 쓰지 않고 `rcm is moving its files to %LOCALAPPDATA%\rcm; run the Windows installer again to finish` 한 줄과 종료 1 로 끝난다.
`rcm doctor` 는 같은 줄을 찍고 계속한다.

**지우기.** 관리자 PowerShell 창에서 아래 두 줄을 친다. 첫 줄이 워커와 돌던 작업을 끝낸다. 이 두 줄도
진짜 예약 작업에는 아직 해 보지 않았다.

```powershell
schtasks /End /TN 'com.remote-ci-monitor.worker'
schtasks /Delete /TN 'com.remote-ci-monitor.worker'
```

그다음 `%LOCALAPPDATA%\Programs\rcm`(프로그램)과 `%LOCALAPPDATA%\rcm`(로그와 작업 폴더, 서버에서 받은 rcm, 토큰이 든
`config\worker.toml`)을 지운다. 1.1.0 이전에 깐 워커는 `%USERPROFILE%\.local\share\rcm-worker`(로그와 작업
폴더)와 `%USERPROFILE%\.config\rcm` 의 토큰이 든 `worker.toml` 이 다른 곳에 있으니 그것을 지운다.
`%USERPROFILE%\.cache\rcm` 에는 서버에서 받은 rcm 이 있다. 여기서 작업을 보내지 않는다면 함께 지운다. 계정의 `Path` 에서
`%LOCALAPPDATA%\Programs\rcm\bin` 을 뺀다. 토큰은 코디네이터에서 `rcm token revoke <name>` 을 칠 때까지
유효하다. Python 과 Git 은 남는다.

#### 손으로 깔기

워커를 까는 두 번째 방법이다. 작업을 보내기만 하는 컴퓨터도 이 순서로 깐다.

1. **Python 과 git.** PowerShell 에서 친다. Microsoft Store 에서 받은 Python 으로는 워커를 띄울 수
   없어서 setup 이 거절한다.

   ```powershell
   winget install --id Python.Python.3.12
   winget install --id Git.Git
   ```

2. **rcm.** 먼저 PowerShell 창을 새로 열고, `ensurepath` 뒤에 한 번 더 새로 연다:

   ```powershell
   py -m pip install --user pipx
   py -m pipx ensurepath
   pipx install git+https://github.com/monocsp/remote_ci_monitor
   ```

3. **작업을 보내려면.** 코디네이터에서 `rcm pair --client` 를 치면 한 번 쓰는 코드가 나온다. 그다음
   이 컴퓨터에서 친다:

   ```powershell
   rcm setup --role client --pair --server http://192.0.2.10:8787
   rcm check
   ```

4. **작업을 돌리려면.** 코디네이터에서 `rcm pair --worker --pool windows` 를 치고 아래 줄을 친다. 풀을
   따로 두면 다른 머신의 풀로 가는 작업이 이 컴퓨터로 오지 않는다. `placement = "any-capable"` 프리셋은
   필요한 도구가 여기 있으면 그래도 올 수 있다.

   ```powershell
   rcm setup --role worker --pair --lanes 1 --server http://192.0.2.10:8787
   rcm worker --check
   ```

   먼저 시험해 보려면 이 창에서 `rcm worker` 를 친다. Ctrl-C 로 멈춘다.
5. **Windows 와 함께 시작하기.** setup 은 작업 스케줄러에 넣을 파일을 쓰고 아래와 같은 줄을 찍는다.
   찍힌 줄을 관리자 PowerShell 창에 한 번 붙여 넣는다:

   ```powershell
   schtasks /Create /TN 'com.remote-ci-monitor.worker' /XML '<setup 이 쓴 파일>'
   ```

   이 예약 작업은 등록한 순간과 Windows 가 켜질 때마다 워커를 띄우도록 적혀 있다. 내 계정으로 돌고,
   암호를 저장하지 않고, 관리자 권한도 쓰지 않는 설정이다. 예약 작업은 아직 시험하지 못했다(아래
   「확인하지 못했다」). 상태를 보고 멈추고 시작하고 지우는 줄도 setup 이 함께
   찍는다. 예약 작업을 멈추면 돌던 작업도 강제로 끝난다. 로그는
   `%LOCALAPPDATA%\rcm\logs\worker.log` 에 있다(1.1.0 이전에 깐 워커는 `%USERPROFILE%\.local\share\rcm-worker\worker.log`).
6. **첫 작업.** 코디네이터의 `server.toml` 에 프리셋을 더하고 거기서 `rcm reload` 를 친다:

   ```toml
   [[presets]]
   name = "windows-test"
   pool = "windows"
   argv = ["python", "-m", "unittest"]
   requires = ["python"]
   timeout_seconds = 1200
   ```

   그다음 아무 컴퓨터에서나 프로젝트 폴더로 가서 `rcm run windows-test` 를 친다. 워커에서
   `rcm doctor --role worker` 를 치면 어떤 프리셋이 이 컴퓨터로 오고 어떤 도구가 없는지 나온다.

#### 서버 버전 따라가기

Windows 의 rcm 은 macOS 와 Linux 의 rcm 처럼 스스로 서버 버전을 따라간다. 워커도 클라이언트도 그렇다.
서버를 올린 뒤 이 컴퓨터에 새로 깔 것은 없다. 워커는 받아 둔 작업을 마친 다음 새 버전으로 다시
시작한다.

- **프로세스가 둘이다.** 따라가는 워커는 기다리기만 하는 설치한 rcm 과 그것이 띄운 워커로 이루어진다.
  설치한 rcm 과 예약 작업이 띄우는 프로그램은 설치한 버전 그대로 남는다. 이 둘을 올리려면 워커를 끝내고
  다시 설치한다.
- **버전이 잇따라 바뀔 때.** 워커는 버전을 바꾼 뒤 300초가 지나야 다음 버전을 따라간다. 그때까지는 돌던
  버전으로 계속 일한다.
- **오래된 서버.** Windows 에서는 v0.15.1 까지의 판을 따라갈 수 없다. rcm 은
  `not supported on this platform` 이라고 말하고 설치한 버전으로 돈다. 클라이언트는 그래도 작업을 보낼
  수 있다. 워커는 등록이 거절되고, 서버를 올릴 때까지 예약 작업이 되풀이해서 띄운다.
- **남이 바꿀 수 있는 캐시 폴더** 는 쓰지 않는다. 캐시 폴더가 링크일 때도 쓰지 않는다. 줄마다 무슨
  뜻이고 무엇을 하면 되는지는 [Following on Windows](operating.md#following-on-windows)에 있다.

#### Windows 메인: 설치, 업그레이드, 방화벽

Windows 11 컴퓨터도 Mac 이나 Linux 머신처럼 메인(코디네이터)이 될 수 있다. 파일은 `%LOCALAPPDATA%\rcm`
아래에 있다(`config\server.toml`, `data`, `worker`, `state`, `cache`, `logs`). `--config` 나 `data_dir` 로
직접 정한 자리가 언제나 이긴다.

- **설치.** `rcm setup --role coordinator`(또는 `coordinator-worker`)는 UAC 승인을 한 번 묻고 부팅 작업을
  등록하고 방화벽을 열고, 동의하면 서버가 쓰는 공용 네트워크를 개인 네트워크로 바꾼다(위에 적었다). 같은
  망에서 아무도 찾지 못하면 찾기에 답이 올 수 있었을 때만 Windows 컴퓨터가 첫 메인이 된다. 셈에 드는 모든
  네트워크가 개인이나 도메인이고 방화벽이 답을 들여보낼 때다. 아니면 setup 이 이유를 말하고 묻는다. 기본
  답은 `coordinator-worker` 이고 터미널이 없으면 종료 코드 2 로 멈춘다.
- **메인이 될 준비.** `rcm setup --prepare main` 은 UAC 승인 한 번으로 대기 서버 작업(스스로는 뜨지 않는다)과
  서버 포트와 mDNS 의 방화벽 규칙을 등록한다. 코디네이터용 `rcm setup` 은 대기 워커 작업도 함께 준비하므로
  Windows 메인은 더 준비하지 않고 물러날 수 있다. 그러면 이 컴퓨터로 오거나 이 컴퓨터에서 가는 교체는 UAC
  승인을 묻지 않는다. Windows 에 설치한 워커도 설치 때의 승인 한 번으로 같은 준비를 마치므로, 어느 Windows
  워커든 나중에 메인을 넘겨받을 수 있다.
- **물러나기.** 메인을 넘긴 Windows 메인은 서버 작업을 은퇴 모드로 남기고 워커를 시작한다. 방화벽 규칙과
  네트워크 변경을 되돌리는 `rcm setup --revert-network` 를 찍어 줄 뿐, 몰래 되돌리지 않는다.
- **업그레이드.** 새 버전의 설치기를 다시 돌리면 Windows 메인이 업그레이드된다. 관리자 승인은 한 번이다.
  설치기는 큐를 멈추고, 도는 잡이 끝나기를 기다리고, 작업을 멈춘 뒤 새 버전의 `versions\<버전>env` 로
  작업을 등록한다. 그리고 `/health` 가 새 버전을 말할 때까지 기다렸다가 큐를 다시 연다. 중간에 멈췄으면 같은
  줄을 다시 돌리면 이어서 한다. 방화벽 규칙은 프로그램이 아니라
  포트에 묶여 있어서 Python 경로가 바뀌는 업그레이드를 해도 그대로다.
- **방화벽.** 서버 포트의 들어오는 TCP 규칙 하나와 mDNS 규칙 하나이고, 개인 네트워크와 도메인 네트워크에만
  적용된다. 공용에는 열지 않는다. 규칙에 원격 주소 범위는 없다. Mac 이 Tailscale 로 닿아야 하므로
  개인 네트워크의 누구나 포트에 닿을 수 있고, 지키는 것은 토큰 인증이다.
- **네트워크 자격 증명.** 작업은 암호 없이 내 계정으로 돈다(S4U). 그래서 작업에 네트워크 자격 증명이 없다.
  SMB 공유나 Windows 자격 증명 저장소를 쓰는 프리셋은 실패한다. Windows 워커도 같은 한계다.

#### Windows 에서 작업이 도는 방식

- **`sh` 와 `bash` 가 있어야 한다.** `sh` 나 `bash` 로 시작하는 프리셋은 워커의 `PATH` 에 그 프로그램이
  있어야 돈다. 처음 설정에 든 `ok` 도 그렇다. WSL 을 여는 `bash.exe` 는 rcm 이 bash 로 치지 않는다.
  Windows 는 `.sh` 파일을 스스로 띄우지도 못한다. 이런 작업은 WSL 안의 워커에 맡긴다.
- **`.cmd` 와 `.bat` 도구는 인자를 두 번 읽는다.** `cmd.exe` 가 프리셋 `argv` 의 `& | < > ^ %` 를 다시
  읽으므로, 프로그램이 `.cmd` 나 `.bat` 이면 이 글자를 쓰지 않는다. 작업의 입력은 환경 변수로 가므로
  상관없다.
- **작업은 통째로 끝난다.** 명령이 끝나면 그 명령이 띄운 것도 모두 끝나고, 빌드 데몬도 남지 않는다.
  워커가 멈추거나 죽어도 같다. 작업을 취소하면 먼저 Ctrl-Break 를 보내고 워커의 `grace_seconds` 만큼
  기다린 뒤 강제로 끝낸다.
- **Windows 가 담지 못하는 이름.** `aux.txt`, `a:b`, 점으로 끝나는 이름, `Readme.md` 와 `readme.md` 가
  함께 있는 경우다. 이런 파일이 든 작업은 명령을 돌리기 전에 실패하고 로그에 그 파일의 이름이 나온다.
  Windows 의 긴 경로 설정이 꺼져 있는데 경로가 너무 길 때도 같다. 심링크는 계정에 만들 권한이 없으면
  같은 식으로 실패한다(개발자 모드를 켜면 만들 수 있다).
- **결과 파일의 모드는 0644 다.** 스크립트나 프로그램을 macOS 나 Linux 에서 받아 쓰려면 `chmod +x` 를
  친다.
- **줄 끝.** `git_ref` 작업은 git 에 든 그대로 받는다. `rcm run` 은 내 디스크에 있는 그대로 보내므로 git
  이 CRLF 로 바꿔 두었으면 CRLF 로 간다. `.gitattributes` 에 `*.sh text eol=lf` 를 적으면 셸 스크립트가
  깨지지 않는다.
- **도구를 새로 깔면 예약 작업을 다시 시작한다.** 나중에 깐 프로그램은 멈추는 줄과 시작하는 줄을 친
  뒤에야 찾는다.
- **예약 작업이 띄운 워커에는 화면이 없다.** 창을 여는 시험은 거기서 실패할 수 있다. 그런 시험은 내
  창에서 `rcm worker` 를 띄워 돌린다. 네트워크 드라이브나 Windows 가 저장해 둔 git 암호도 쓰지 못할 수
  있다. 비공개 저장소는 `[[repos]]` 에 `token_file` 을 적는다.

#### Windows 에서 다른 점

- **호스트 카드** 는 부하를 `—` 로 보인다. Windows 에는 load average 가 없다. 무거운 프로세스 목록도
  비어 있다. 워커가 뜬 뒤의 첫 표본에는 CPU 값이 없고 다음 표본부터 나온다.
- **토큰이 든 파일** 은 나와 SYSTEM 과 관리자만 열 수 있다. 다른 계정도 열 수 있는 파일이면 rcm 은 읽지
  않고, 고치는 `icacls` 줄을 찍는다.
- **Windows PowerShell 5.1 에서 글자가 깨질 때.** rcm 은 파이프에 UTF-8 로 쓰는데 그 PowerShell 은 다른
  인코딩으로 읽는다. 먼저 `[Console]::OutputEncoding = [Text.Encoding]::UTF8` 을 친다. 창에 바로 찍는
  글자는 깨지지 않는다.
- **`--notify`** 는 Windows 에서 알림을 띄우지 않고 경고 한 줄을 찍는다.

**확인하지 못했다.** Windows 11 컴퓨터(x64) 한 대의 터미널에서 워커와 클라이언트를 띄우고 시험용
코디네이터를 상대로 짝짓기, 작업, 결과 파일, 취소를 돌려 보았다. 서버를 다른 버전으로 바꾸었다가
되돌렸을 때 따라가는 것도 보았다. 설치 파일은 winget, GitHub 에서 받기, 관리자 승인 창, 예약 작업을
대신하는 프로그램으로만 시험했다. 예약 작업은 아직 실제로 등록해 보지 않았다. 그래서 로그인하지 않아도
켜지는 기능은 만들어 두었지만 Windows 를 재시작해서 확인하지 않았다. 로그아웃, 절전, 배터리도
마찬가지다. 코디네이터의 부팅 작업과 방화벽 규칙, 네트워크 변경도 같다. 관리자 승인 창, 작업 스케줄러,
방화벽을 대신하는 프로그램으로만 시험했고 실제로 돌려 보지 않았다. Windows 10, Windows Server, ARM 은 해 보지
않았다.

### Windows (WSL)

[Windows 에 바로 까는 길](#windows) 말고 Windows 컴퓨터를 쓰는 다른 길이다. rcm 은 WSL 안에서 평범한
Linux 프로그램으로 돌고, 네트워크에 있는 빌드 머신의 클라이언트가 된다. 같은 컴퓨터가
[WSL 안의 워커](#워커로-쓰는-windows-컴퓨터-한-번에-설치하기)로 작업을 돌릴 수도 있다. 작업이 `sh` 나
`bash` 스크립트이면 이쪽을 고른다.

1. **Windows 11 의 WSL2 에 Ubuntu.** WSL 안에 Python 3.11.4 이상이 있어야 한다. Ubuntu 24.04 는
   Python 3.12 를 담고 있어서 된다. Ubuntu 22.04 는 Python 3.10 이라 안 된다.
2. **pipx 는 apt 로.** Ubuntu 24.04 는 PEP 668 을 따른다. 그래서 `python3 -m pip install --user pipx`
   는 `externally-managed-environment` 로 거부된다. pipx 를 apt 로 깔고 새 셸을 연다:

   ```sh
   sudo apt install pipx && pipx ensurepath
   pipx install git+https://github.com/monocsp/remote_ci_monitor
   ```

3. **빌드 머신의 주소를 준다.** `.local` 이름보다 IP 주소를 쓴다. 그 이름은 mDNS 로 답하는데, WSL
   은 기본 설정에서 mDNS 를 보지 못한다. 토큰은 [2단계](#2-빌드-머신)처럼 빌드 머신에서
   `rcm token add` 로 만든다:

   ```sh
   rcm setup --role client --server http://192.0.2.10:8787 --yes
   export RCM_TOKEN=<받은 토큰>
   rcm check
   ```

4. **발견과 네트워크 방식.** WSL2 의 기본 네트워크는 NAT 이고, 멀티캐스트를 넘기지 않는다. 그래서
   그 안에서는 `server = "auto"` 와 `rcm discover` 가 아무것도 찾지 못하고, rcm 이 그렇다고 알린다:

   ```
   rcm: no rcm server found on this network (is the server's advertise on? same Wi-Fi?) — give its address with --server http://<address>:8787 — under WSL2 the default NAT network does not pass multicast, so use --server or WSL's mirrored networking
   ```

   mirrored 네트워크를 켜면 WSL 이 Windows 의 네트워크 인터페이스를 같이 쓴다. Windows 11 22H2
   이상에서 `%UserProfile%\.wslconfig` 의 `[wsl2]` 아래에 `networkingMode=mirrored` 를 적고
   `wsl --shutdown` 으로 다시 띄운다. 그러면 발견이 될 수도 있지만 rcm 으로는 확인하지 않았다.
   `--server` 는 언제나 된다. 자세한 건 Microsoft 의
   [WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking) 문서를 본다.

   코디네이터가 웹 화면에서 이 머신을 연결하게 할 때도 같다([두 번째 컴퓨터](#11-두-번째-컴퓨터)).
   WSL2 에서는 `--knock --server <URL>` 을 준다. 그러면 머신은 그 코디네이터에 직접 신청하고
   멀티캐스트로 자기를 알리지 않는다.

   ```sh
   rcm setup --role client --knock --server http://192.0.2.10:8787
   ```
5. **Tailscale.** Tailscale 은 WSL 안이 아니라 Windows 에 깐다. WSL 은 Windows 를 거쳐 tailnet 에
   닿는다. `--server` 에는 빌드 머신의 Tailscale 주소를 준다.
6. **저장소는 WSL 의 파일 시스템에 둔다.** `/mnt/c` 아래가 아니라 WSL 안의 `~/` 아래에 받는다.
   `/mnt/c` 에서는 스크립트의 실행 비트가 제대로 남지 않고 파일 읽기도 느리다. Git for Windows 가
   `core.autocrlf` 를 켠 채 받은 저장소는 줄 끝이 CRLF 이고, CRLF 셸 스크립트는 빌드 머신에서
   돌지 않는다. WSL 안의 git 으로 받거나, 저장소의 `.gitattributes` 에 `*.sh text eol=lf` 를 적는다.
7. **`--notify` 는 아무것도 띄우지 않을 수 있다.** Linux 에서 `--notify` 는 `notify-send` 를 부른다.
   WSL 에는 보통 이것이 깔려 있지 않고, 그러면 `rcm wait --notify` 는 대신 경고 한 줄을 찍는다.
   JSON 과 종료 코드는 바뀌지 않는다. `notify-send` 를 깔았을 때 알림이 뜨는지는 WSLg 에 달려
   있다(확인하지 못했다).

#### 워커로 쓰는 Windows 컴퓨터, 한 번에 설치하기

[`examples/windows/install-rcm-worker.ps1`](../examples/windows/install-rcm-worker.ps1) 은
[다음 절](#워커로-쓰는-windows-컴퓨터)의 일을 모두 스스로 한다. WSL2 와 Ubuntu 24.04 가 없으면 깔고,
패키지와 코디네이터와 같은 버전의 rcm 을 깔고, 코디네이터와 짝짓고, 서비스와 Windows 쪽 예약 작업을
등록한다. 워커의 주인이 될 사용자로 PowerShell 을 열고 아래 줄을 붙여 넣는다.

```powershell
iwr -UseBasicParsing https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/examples/windows/install-rcm-worker.ps1 -OutFile "$env:TEMP\install-rcm-worker.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\install-rcm-worker.ps1"
```

[`install-rcm-worker.cmd`](../examples/windows/install-rcm-worker.cmd) 를 저장해서 두 번 눌러도 된다.
코디네이터의 rcm 은 0.15.0 이상이어야 한다.

1. **관리자 권한을 한 번 준다.** WSL 을 깔 때와 Windows 와 함께 시작하는 작업을 등록할 때 쓴다. WSL 이
   없던 컴퓨터는 재시작도 해야 한다. 스크립트는 재시작하기 전에 묻고, 다시 로그인하면 이어서 진행한다.
2. **코디네이터를 정한다.** 스크립트가 멀티캐스트가 되는 Windows 쪽에서 코디네이터를 찾는다. 하나도
   답하지 않거나 여럿이 답하면 묻는다. `-Server http://192.0.2.10:8787` 처럼 주소를 바로 주어도 된다.
3. **컴퓨터를 연결한다.** 스크립트가 짝짓기 코드를 보여 주고 기다린다. 코디네이터의 화면
   `http://192.0.2.10:8787/#/nearby` 를 연다. 이 화면에는 관리자 토큰이 필요하고, 관리자 토큰은
   코디네이터에서 `rcm token add <name> --admin` 으로 만든다. 목록에서 이 컴퓨터 옆의 **연결**을 누르고,
   열린 창에 코드를 적는다. 코드는 토큰이 아니므로 화면의 토큰 칸에 넣으면 거절된다.
4. **풀을 고친다.** 그 창의 풀 칸에는 `default` 가 들어 있다. 지우고 `linux` 를 적는다. 토큰은 그 칸에
   적힌 풀에 묶인다. `default` 로 두면 다른 프로젝트의 작업이 이 컴퓨터로 올 수 있고, 배포 작업도
   마찬가지다. 풀이 다르면 스크립트는 워커를 켜지 않고 새 코드를 보여 준다. 다른 풀을 쓰려면
   `-Pool NAME` 을 준다. 다른 풀로 이미 나간 토큰은 그 창에서 바꾸거나 코디네이터에서
   `rcm token revoke <name>` 을 칠 때까지 쓸 수 있는 채로 남는다.
5. **결과를 본다.** 스크립트가 모든 것을 다시 읽고 실제로 본 것을 적어 준다. 그다음부터 `rcm machines`
   에 이 컴퓨터가 나온다.

언제든 다시 돌려도 된다. 이미 있는 것은 그대로 두고 멈춘 곳부터 이어서 한다. 있던 Ubuntu-24.04 를
초기화하지 않고, 다른 배포판을 건드리지 않고, 도는 워커를 다시 시작하지 않는다. Windows 암호는 묻지도
저장하지도 않는다. 워커가 이미 다른 코디네이터와 짝지어 있으면 아무것도 바꾸지 않고 멈춘 뒤, 그대로 쓰는
방법과 바꾸는 방법을 알려 준다. 두 주소가 같은 코디네이터인지 알 수 없으면 그렇다고 말하고 계속한다.

**준 답을 기억한다.** `-Server`, `-Pool`, `-LinuxChecks`, `-SignInOnly` 는 다음에 돌릴 때도 그대로 쓰이고,
돌릴 때마다 기억한 것을 화면에 보여 준다. 풀이나 주소는 `-Pool NAME` 이나 `-Server URL` 을 다시 주면
바뀐다. 스위치를 끄려면 PowerShell 에서 이렇게 친다.

```powershell
powershell -ExecutionPolicy Bypass -Command '& (Join-Path $env:LOCALAPPDATA rcm-wsl-worker\install-rcm-worker.ps1) -SignInOnly:$false'
```

| 옵션 | 하는 일 |
|---|---|
| `-Server URL` | 코디네이터를 찾지 않고 이 주소를 쓴다 |
| `-Pool NAME` | 워커의 풀이다. 기본은 `linux` 다 |
| `-LinuxChecks` | 이 저장소의 Linux 검사 작업에 필요한 Node.js 22, gitleaks, Rust, Chrome, jq, C 컴파일러도 깐다 |
| `-SignInOnly` | Windows 와 함께 시작하는 작업을 등록하지 않는다. 워커는 로그인할 때 시작한다 |
| `-Uninstall` | 워커를 멈추고 서비스와 예약 작업을 지운다. Ubuntu 와 설정은 남는다 |

**이미 쓰던 Ubuntu 에서 바뀌는 것.** 없는 패키지를 깔고, 기본 사용자에게 pipx 로 rcm 을 깔고, linger 를
켠다. 시계는 Windows 가 이미 맞추므로 `systemd-timesyncd` 를 끈다. 다시 켜려면
`sudo systemctl enable --now systemd-timesyncd` 를 친다.

**아무도 로그인하기 전.** 둘째 예약 작업 `rcm-wsl-startup-Ubuntu-24.04` 는 Windows 가 켜질 때 배포판을
띄운다. 내 사용자로 돌지만 암호를 저장하지 않는다. Ubuntu 가 이미 있으면 스크립트는 새 작업이 Ubuntu 를
띄우는지 확인한다. 띄우지 못하면 작업을 지우고 그렇다고 말하며, 로그인할 때 시작하는 작업은 그대로
남는다. Ubuntu 가 아직 없는 컴퓨터에서는 등록할 때 확인할 것이 없으므로 작업이 남는다. 마지막 단계에서
한 번 더 보고 무엇을 보았는지 말한다. 어느 쪽이든 그때는 사람이 로그인해 있으므로, 아무도 로그인하지
않았을 때 시작한다는 증거는 아니다. 그것을 확인하려면 Windows 를 재시작하고 로그인하지 않은 채 5분을
기다린 뒤 다른 컴퓨터에서 `rcm machines` 를 친다. 그 뒤 아래 명령은 작업이 Windows 가 켜지고 얼마 만에
시작했는지 보여 준다.

```powershell
powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\rcm-wsl-worker\rcm-wsl-worker.ps1" status -AtStartup -Distribution Ubuntu-24.04
```

**확인하지 못했다.** Ubuntu 안에서 하는 일과 짝짓기, 풀이 어긋나는 두 경우, `-LinuxChecks` 와
`-Uninstall` 은 Windows 11 의 새 Ubuntu 24.04 에서 시험용 코디네이터를 상대로 돌려 보았다. 짝짓기를
기다리다가 Ctrl-C 를 누르는 일은 가짜 `wsl.exe` 로 해 보았다. WSL 이 없는 컴퓨터에 WSL 을 까는 일,
관리자 권한을 묻는 창, 재시작한 뒤 이어서 하는 일, Windows 와 함께 시작하는 작업은 아직 가짜로만
확인했다.

#### 워커로 쓰는 Windows 컴퓨터

손으로 하는 순서다. [위의 스크립트](#워커로-쓰는-windows-컴퓨터-한-번에-설치하기)는 이 일을 한 번에 한다.

WSL 안의 워커는 평범한 Linux 워커다. Windows 에서 더 할 일은 WSL 을 켜 두는 것이다. WSL 은 Windows 와
함께 뜨지 않고, [systemd 서비스는 WSL 인스턴스를 살려 두지
않는다](https://learn.microsoft.com/en-us/windows/wsl/systemd). 놀고 있는 배포판은 기본으로 15초 뒤에
꺼지고([`instanceIdleTimeout`](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)), 돌던 작업도
같이 죽는다. 스크립트
[`examples/windows/rcm-wsl-worker.ps1`](../examples/windows/rcm-wsl-worker.ps1) 은 Windows 에 로그인할 때
배포판을 띄우고 계속 붙잡아 두는 작업을 작업 스케줄러에 등록한다.

1. **systemd 가 도는 Ubuntu 24.04.** Windows 의 PowerShell 에서 친다. WSL 자체를 처음 깔 때는 관리자
   PowerShell 과 재시작이 필요하다.

   ```powershell
   wsl --install -d Ubuntu-24.04
   ```

   그 안에서 `systemctl is-system-running` 이 `running` 이나 `degraded` 라고 답하면 된다. `offline`
   이면 `/etc/wsl.conf` 에 아래 줄을 적고 Windows 에서 `wsl --shutdown` 을 한 번 친다. 이 명령은 모든
   배포판을 멈춘다.

   ```ini
   [boot]
   systemd=true
   ```

   그다음 Ubuntu 의 시계 서비스를 끈다. WSL 의 시계는 Windows 가 이미 맞춘다. 한 컴퓨터에서 재 보니 둘이
   함께 맞출 때는 시계가 100초 동안 세 번, 약 2.5초씩 뒤로 갔고, `systemd-timesyncd` 를 끈 뒤에는 같은
   시간 동안 한 번도 뒤로 가지 않았다. 다시 켜려면 `sudo systemctl enable --now systemd-timesyncd` 를
   친다.

   ```sh
   sudo systemctl disable --now systemd-timesyncd
   ```

2. **WSL 안의 rcm.** 클라이언트와 같다. 깐 뒤 새 셸을 연다.

   ```sh
   sudo apt update && sudo apt install pipx && pipx ensurepath
   pipx install git+https://github.com/monocsp/remote_ci_monitor
   ```

3. **`--server` 를 주고 짝짓는다.** 기본 NAT 네트워크는 멀티캐스트를 넘기지 않아서 워커가 코디네이터를
   스스로 찾지 못한다. [두 번째 컴퓨터](#11-두-번째-컴퓨터)처럼 빌드 머신에서
   `rcm pair --worker --pool linux` 를 치고, WSL 안에서 아래를 친다.

   ```sh
   rcm setup --role worker --pair --server http://192.0.2.10:8787
   rcm worker --check
   ```

   토큰은 WSL 안의 `worker.toml` 에만 들어가고 Windows 쪽에는 남지 않는다.
4. **서비스를 띄운다.** setup 이 찍은 줄을 그대로 친다. 그 가운데 linger 는 배포판에 아무도 로그인하지
   않아도 배포판이 뜰 때 내 서비스를 같이 띄운다.

   ```sh
   sudo loginctl enable-linger $USER
   systemctl --user status rcm-worker
   ```

5. **Windows 에서 WSL 을 붙잡는다.** 배포판을 깐 사용자로 Windows 의 PowerShell 에서 친다. 관리자 권한을
   묻지 않는다. 스크립트는 받아 둔 저장소에서 복사하거나 아래처럼 내려받는다.

   ```powershell
   Invoke-WebRequest https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/examples/windows/rcm-wsl-worker.ps1 -OutFile rcm-wsl-worker.ps1
   powershell -ExecutionPolicy Bypass -File rcm-wsl-worker.ps1 register -Distribution Ubuntu-24.04
   ```

   스크립트는 배포판이 있고 그 안에서 systemd 가 도는지 본 뒤 작업을 등록한다. 그다음 등록한 작업을
   다시 읽고, 배포판을 붙잡은 프로세스가 있는지 찾는다. 빠진 것이 있으면 한 줄로 말하고 종료 코드 1 로
   끝난다. 다시 치면 작업을 새로 고치고, 돌던 CI 작업은 건드리지 않는다. 등록한 뒤에는 파일을 지워도
   된다.
6. **확인한다.** Windows 에서 지금 한 번, 재시작하고 로그인한 뒤 또 한 번 친다.

   ```powershell
   powershell -ExecutionPolicy Bypass -File rcm-wsl-worker.ps1 status -Distribution Ubuntu-24.04
   wsl -d Ubuntu-24.04 -- systemctl --user status rcm-worker
   ```

   `status` 는 작업이 돌고, 배포판이 붙잡혀 있고, 그 안에서 systemd 가 돌 때만 0 으로 끝난다. 워커는
   보지 않는다. 워커는 둘째 줄이나 아무 세션의 `rcm machines` 로 본다.
7. **지운다.** 지우면 WSL 이 꺼질 수 있으니 워커에 도는 작업이 없을 때 친다.

   ```powershell
   powershell -ExecutionPolicy Bypass -File rcm-wsl-worker.ps1 unregister -Distribution Ubuntu-24.04
   ```

**예약 작업이 버티는 것.** 작업 스케줄러는 기본으로 72시간 뒤에 작업을 멈추지만 이 작업에는 시간 제한이
없다. 노트북이 배터리로 돌 때도 시작하고, 도중에 전원을 뽑아도 멈추지 않는다. 배포판을 붙잡은 프로세스가
죽으면 5초 뒤에 다시 띄우고, 예약 작업이 통째로 멈추면 1분쯤 안에 다시 띄운다.

**그래도 CI 작업을 멈추는 것.** 절전과 최대 절전은 모든 것을 멈춰 세운다. 코디네이터는
[disconnect grace](configuration.md#a-lost-connection-disconnect_grace_seconds) 가 지나면 그 작업을
포기하므로, 컴퓨터가 절전에 들어가지 않게 설정한다. 로그아웃하거나 끄거나 재시작하면 예약 작업이 끝나고,
다시 로그인할 때까지 아무것도 돌지 않는다. 예약 작업은 로그인해 있는 동안에만 돌기 때문이다. 위의
스크립트는 [Windows 와 함께 시작하는 작업](#워커로-쓰는-windows-컴퓨터-한-번에-설치하기)도 등록할 수 있다.
`wsl --shutdown` 과 `wsl --terminate` 는 CI 작업을 바로 죽인다. 그 뒤 예약 작업이 몇 초 안에
배포판을 다시 띄우므로, 꺼 두려면 먼저 `unregister` 를 친다.

**확인하지 못했다.** 예약 작업을 등록하고 되살리는 동작은 Windows 11 에서 가짜 `wsl.exe` 로 확인했다.
진짜 배포판으로는 예약 작업을 등록하고 멈추고 되살렸고, 그동안 배포판은 같은 프로세스로 켜져 있었다.
시험용 배포판을 `wsl --terminate` 로 끄자 예약 작업이 6초 만에 다시 띄웠고, linger 가 워커를 띄웠다.
배포판을 긴 작업 내내 붙잡는지, `wsl --shutdown` 뒤에 다시 띄우는지는 아직 확인하지 못했다. Windows 를 재시작한 뒤, 화면을 잠갔을 때, 절전에서 돌아왔을 때, 배터리로
돌 때, Administrators 그룹에 없는 계정에서 어떻게 되는지도 마찬가지다. 로그인할 때 콘솔 창이 잠깐
보이는지도 모른다.

## 4. 첫 작업

`rcm run` 은 지금 서 있는 디렉터리를 보내고, 기다리고, 답을 준다.

![rcm run demo 가 스냅샷 크기 · 작업 번호와 URL · 단계마다 한 줄 · 결과 · JSON 요약을 찍는다](images/ui/cli-run.png)

1. **스냅샷.** git 이 추적하는 것 + 무시되지 않은 미추적 파일 − `.rcmignore` 패턴. 파일 수와
   크기, 그리고 실제로 올린 양을 말해 준다. 서버는 한 번 본 파일을 갖고 있어서, 거의 안 바뀐
   트리의 두 번째 실행은 거의 아무것도 안 보낸다.
2. **작업 번호와 URL.** 그 링크를 열면 웹 화면에서 이 작업을 보고 있게 된다.
3. **진행**, 단계마다 한 줄, 경과 시간과 예상 종료 시각과 함께. 단계 이름은 스크립트가
   `::rcm::step::…` 로 찍은 그대로다.
4. **판정**, 스크립트가 찍은 한 줄 요약과 함께.
5. **stdout 에 JSON 한 줄** — 작업에 대한 전부다. 상태 · 시간 · 단계 · 실패한 단계. 위의 것들은
   전부 stderr 였으니 `rcm run … | jq` 는 이 줄만 받는다.
6. **종료 코드.** 스크립트가 분기해야 하는 값이다. 0 이면 통과다.

### 게이트 한 바퀴

**게이트**는 머지 전에 빌드 머신이 돌리는 프리셋이다 — 분석 · 테스트 · 린트를 스크립트 하나로,
보통 전체와 빠른 통과를 고르는 `scope` 입력과 함께. 여기에는 그림이 없다. 아래가 내 머신의
프로젝트 디렉터리에서 도는 전체 흐름이고, 터미널 · CI 래퍼 · 에이전트 세션 어디서든 명령은 같다.

1. **한 번 확인.** `rcm check` — `python` · `server` · `token` · `presets` · `timezone` · `client` ·
   `cancel` 이 전부 `ok` 여야 한다. `presets` 에 `gate` 가 없으면 서버 쪽에서 아직 정의하지 않은
   것이다([Configuration](configuration.md)). `rcm presets` 가 프리셋과 입력을 전부 보여
   준다.
2. **줄 서기 전에 본다.** `rcm eta gate -f scope=full` 은 아무것도 제출하지 않고 내 순번 · 앞 작업
   수 · 대기 시간 · 예상 소요 · 끝나는 시각 · 그 추정의 `confidence` 를 찍는다.
3. **저장소 루트에서 제출.** `rcm run gate -f scope=full --by "$(whoami)@$(hostname -s)"` 은
   현재 디렉터리를 스냅샷하고(추적 파일 + 무시되지 않은 미추적 파일, `.rcmignore` 제외), 같은
   작업이 이미 대기·실행 중이면 합류하고, 서버에 없는 파일만 올리고, 기다린다. 진행은 stderr 로
   `::rcm::step::` 마다 한 줄, 결과는 stdout 에 JSON 한 줄. 입력은 `-f 이름=값`, `--by` 는
   큐에 보이는 이름(기본 `user@host`). git 이력이 필요한 게이트는 푸시된 ref 로 돈다 —
   `rcm run gate --source git_ref --ref my-branch` 는 아무것도 올리지 않으니 먼저 푸시한다.
4. **종료 코드로 분기.** 0 성공 · 1 실패 · 2 취소나 시간 초과 · 3 모름 — 3 은 실패가 아니다
   ([종료 코드](commands.ko.md#종료-코드)). JSON 에는 `job_id` · `url` · `state` · `exit_code` ·
   `summary` · `failed_step`(스크립트가 선언했을 때만) · `last_step` · `failures`(스크립트가 보고한
   이름마다 이 프리셋의 최근 실행에서 몇 번 빨갰는지) · `step_timeline` 이 실린다.
   `examples/session/ci-gate.sh` 가 완성된 래퍼다(`jq` 필요).
5. **빨갈 때.** `rcm logs N` 이 로그를 보여 준다(도는 중이면 `--follow`). 판정 줄은 스크립트가
   선언한 실패 단계를, 선언이 없으면 `last step …` 을 말한다. `rcm artifacts N --fetch` 는
   프리셋이 낸 보고서를 가져온다. 종료 3 은 rcm 이 모른다는 뜻이다 — 서버가 재시작됐거나 경로가
   끊긴 것 — 다시 돌리기 전에 `rcm jobs` 를 본다.
6. **떼어 놓고 나중에.** `--no-wait` 는 작업 번호 · 순번 · ETA 를 찍고 돌아온다. `rcm wait --job N`
   으로 다시 붙는다. `rcm run` 중 Ctrl-C 도 떼어 놓기다 — 작업은 계속 돈다.
7. **취소.** `rcm cancel N` 은 내 작업을 멈춘다(`rcm run` 이 제출의 취소 토큰을
   `~/.local/state/rcm/submissions.json` 에 저장해 둔다). 남의 작업에 합류만 했다면 목록에서
   나만 빠지고 작업은 계속 돈다. 관리자 토큰은 무엇이든 취소한다. 같은 토큰을 나눠 쓰는 세션들은
   `RCM_LABEL` 로 서로를 가를 수 있다: 이름표가 있으면 `rcm jobs --mine` 과 `rcm cancel N` 은 이
   세션의 작업만 다룬다(`--any-requester` 가 그 확인을 건너뛴다).
8. **두 세션, 한 커밋.** 같은 프리셋 · 입력 · 트리로 두 번째 `rcm run` 을 하면 첫 작업에 합류해
   같은 결과를 받는다. `--no-join` 은 따로 돌린다.
9. **빠른 통과.** 프리셋에 가벼운 scope(`-f scope=fast` · `commit`)가 있으면 반복할 땐 그걸
   쓰고 머지에는 `full` 을 쓴다. 지금 각각 얼마나 걸리는지는 `rcm eta` 가 말해 준다.
10. **클라이언트를 맞춘다.** 0.8.0 부터 설치한 `rcm` 은 서버 버전을 따라간다.
    [3. 내 컴퓨터](#3-내-컴퓨터)와
    [keeping clients on the server's version](operating.md#keeping-clients-on-the-servers-version)을
    본다.

#### 프리셋 하나만, JSON 으로

공유 서버에서 게이트에 필요한 것은 모든 프리셋이 아니라 자기 프리셋이 멀쩡한 것이다.
`rcm check --preset gate` 는 `gate` 가 필요로 하는 것만 따진다. 그 풀, 그 도구, 그 `checks`,
그 레포의 릴리스 프로필이다. 다른 프리셋이나 다른 레포에만 속한 `FAIL` 줄은 글을 그대로 둔 채
`warn` 으로 찍히고 끝에 ` · not needed by --preset gate` 가 붙는다. 그 줄은 종료 코드를 1 로
만들지 않는다. 모든 프리셋이 필요로 하는 줄(`python`, `server`, `token`, `presets`, `storage`
등)과 rcm 이 원인을 가리지 못한 줄은 `FAIL` 로 남는다. 서버에 없는 이름을 주면 `FAIL` 인
`preset` 줄이 더해진다. 프리셋 여럿을 보려면 `--preset` 을 여러 번 준다.

`rcm check --json` 은 같은 줄을 같은 차례로 stdout 에 JSON 문서 하나로 찍는다. `server moved`
같은 알림은 stderr 에 남는다. 종료 코드는 `--json` 이 없을 때와 같다. `fail` 줄이 없으면 `0`,
있으면 `1`, 사용법 오류는 `2` 다. 예상하지 못한 오류로 검사가 멈춰도 `--json` 은 마지막 줄이
`fail` 상태의 `check` 인 문서를 찍고 1 로 끝난다.

| 키 | 담는 것 |
|---|---|
| `check_version` | `1`. 다음 판은 키를 더하기만 한다 |
| `ok` | `exit` 가 `0` 일 때만 `true` |
| `exit` | 프로세스의 종료 코드. `fail` 줄이 없으면 `0`, 하나라도 있으면 `1` |
| `presets` | 겹친 이름을 접은 `--preset` 이름 목록. `--preset` 이 없으면 `null` |
| `rows` | 글 출력과 같은 차례의 줄 목록. 항목마다 `name`, `state`, `detail`, `downgraded` 가 있다 |
| `rows[].name` | 찍힌 줄 이름(이름은 겹칠 수 있다. 예: `irreversible hold`) |
| `rows[].state` | `ok`, `warn`, `fail` 가운데 하나 |
| `rows[].detail` | 찍힌 줄의 글. 낮춘 줄에는 ` · not needed by --preset <names>` 가 붙는다 |
| `rows[].downgraded` | `--preset` 이 `warn` 으로 바꾼 `fail` 줄에서만 `true` |

두 플래그는 이 릴리스를 돌리는 서버에서만 쓴다. 설치한 `rcm` 은 서버 버전을 따라가고, 옛
클라이언트는 두 플래그를 종료 코드 2(사용법 오류, 0 이 아니다)로 거절한다. 그보다 먼저 써야
하면 `--no-follow` 나 `RCM_CLIENT_VERSION=installed` 로 클라이언트를 고정한다.

## 5. 기다리지 않기

`--no-wait` 는 제출만 하고 바로 돌아온다. 나중에 아무 때나 다시 붙으면 된다.

![rcm run --no-wait 가 작업 번호와 순번과 ETA 를 찍고, rcm jobs 가 풀별로 큐를 보여 주고, rcm wait 이 끝까지 따라간다](images/ui/cli-nowait.png)

1. **내고 가기.** 줄 하나가 작업 번호와 상태, 몇 번째인지, 언제 끝날지를 말한다. JSON 은 같은
   것을 `position` · `reason` · `estimate` 로 싣는다. 이미 도는 작업은 순번이 없어서 그 조각이
   빠진다 — 지어내지 않는다. 아예 시작할 수 없는 큐(정지했거나 워커가 없는 풀)에는 끝날 시각도
   없다 — 시작할 수 없는 작업에 시각을 주지 않는다. 큐를 못 읽으면 순번만 빠지고
   종료 코드는 그대로 0 이다. `--no-wait` 의 0 은 「제출됐다」는 뜻이지 「조회됐다」가 아니다.
2. **메모리가 빠듯한 기계라면** 이 패턴을 기본으로 삼는다. `rcm run --no-wait` 이 작업 번호를
   찍고 돌아오고, `rcm wait --job N` 으로 아무 때나 다시 붙는다. 기다리는 클라이언트는
   작고(수십 MB — 기다리는 동안에는 트리 크기를 따라 늘지 않는다) 놀고 있지만 빌드 내내 떠
   있는 프로세스이고, 운영체제가 그걸 죽이면 셸은 137 을
   본다 — 그건 **작업의 실패가 아니다**. 작업은 빌드 머신에서 계속 돌고 있으니 다시 붙으면
   진짜 답이 나온다.
3. **`rcm jobs`** 는 대기 · 실행 · 최근 끝난 작업을 풀별로 보여 준다. 누가 냈고 얼마나 걸렸는지도.
4. **`rcm wait --job N`** 은 이미 있는 작업에 붙어 이벤트 스트림으로 따라가고 작업이 끝나면 끝난다.
   Ctrl-C 로 다시 떼어 놔도 작업은 계속 돈다.
5. 종료 코드는 처음부터 기다린 것과 똑같이 그 작업의 것이다.
6. 끝 줄은 작업이 어느 머신에서 얼마나 돌았는지 알려 준다.
   `#381 succeeded on build-02 · 6m 31s · artifacts ready` 처럼 찍힌다. 그 뒤에 경고 줄, 로그 줄,
   보관 줄이 올 수 있다. 실패한 작업이면 실패한 스텝을 덧붙인다(`· step test`). 프리셋이 산출물을
   선언하지 않았으면 산출물 상태는 빠진다. 시작하지 못한 작업은 산출물을 말하지 않는다.
   산출물이 `failed` · `dropped` · `unavailable` · `unknown` 이면 경고 줄이 하나 더 나온다.
   아직 `collecting` 이나 `uploading` 이면
   `#381 artifacts still collecting (uploading) — see them later with rcm artifacts 381` 이
   나온다. 두 줄 모두 종료 코드를 바꾸지 않는다. JSON 에는 같은 머신이 `ran_on` 으로 실린다.
   빌드 머신 자신의 레인에서 돈 작업의 `worker` 는 지금처럼 `null` 이다. 그 레인의 `ran_on` 은
   작업이 돌던 때가 아니라 지금 서버의 호스트 이름을 따른다.
7. **`rcm wait --job N --notify`** 는 기다림이 끝날 때 기다리던 컴퓨터에 데스크톱 알림도 띄운다.
   알림은 JSON 줄을 낸 뒤에 뜬다. macOS 는 `osascript`, Linux 는 `notify-send` 를 쓴다. 도구가
   없거나 알림을 띄우는 중에 Ctrl-C 를 누르면 경고 한 줄을 찍고 원래대로 끝난다. 이 플래그를
   줄 때만 켜지고 `rcm run` 에는 없다. 알림을 받으려면 `--no-wait` 로 낸 뒤 `--notify` 로
   기다린다.

**지금 대신 나중에.** `rcm run deploy --ref main --at 15:00` 은 서버에 시각을 넘긴다. 길이로
주려면 `--in 90m` 을 쓴다. 작업은 `scheduled` 상태로 기다리다가 그 시각에 큐에 들어간다.
`rcm jobs` 는 그 작업을 `at 15:00` 으로 보여 주고, `rcm wait --job N` 은
`scheduled for 15:00 · start by 15:15` 를 찍고 계속 기다린다. 그 시각부터 시작 마감까지 어느
레인도 그 작업을 집지 않으면 작업은 `expired` 로 끝나고 종료 코드는 2 다. 작업이 돌지 않았다는
뜻이다. 시작 마감은 프리셋이 따로 정하지 않으면 15분이다. 자세한 규칙은
[나중에 돌리기](configuration.md#running-a-job-later---at-and---in)에 있다.

**나중에 다시.** 프리셋에 `[presets.retry]` 표가 있으면 스크립트가 75(「아직」)로 끝날 때 rcm 이
`interval_seconds` 마다 다시 돌린다. 횟수는 `max_attempts` 까지다. 시도마다 새 작업이 생긴다.
`rcm wait --job N` 은 `#57 exit 75 · attempt 1 of 12 · retrying as #58 — waiting for it` 을
찍고 사슬의 끝까지 따라간다. 마지막 시도도 75 로 끝나면 `exhausted` 이고 종료 코드는 1 이다.
사슬에 속한 아무 작업 번호로 `rcm cancel` 을 보내도 사슬이 멈춘다. 자세한 규칙은
[나중에 다시 돌리기](configuration.md#trying-again-later-presetsretry)에 있다.

`rcm logs N` 은 로그를 찍고, `rcm logs N --follow` 는 끝날 때까지 계속 찍고, `rcm cancel N` 은
멈춘다.

**사람이 손대야 할 때.** 로그인이 풀린 것처럼 스크립트 혼자 더 나아갈 수 없으면 스크립트가
`::rcm::action::<code>::<note>` 를 찍는다. 그러면 `rcm wait` 는 stderr 에
`#412 needs action · login · Sign in on the build machine` 을 찍고 작업 행의 이유는
`needs action` 이 된다. `rcm wait --job N --return-on-action` 은 그 순간 `action` 이 든 JSON 을
찍고 종료 코드 4 로 돌아온다. 작업은 계속 돈다. 그래서 결과를 기다리던 세션이 차례를 돌려받아
사람에게 물을 수 있다. 사람이 손을 쓴 뒤에는 플래그 **없이** 다시 기다린다. 표식은 작업에 그대로
남아 있어서 플래그를 주면 곧바로 또 돌아오기 때문이다([자세히](configuration.md#when-a-person-has-to-act)).

`rcm cancel N` 은 제출할 때 함께 받은 cancel token 을 보낸다 — `rcm run` 이
`~/.local/state/rcm/submissions.json`(`$XDG_STATE_HOME` 이 있으면 그 아래 `rcm/submissions.json`,
권한 0600)에 남겨 둔 것이다. 그래서 제출한 세션은 취소할 수 있고, 다른 상태 디렉터리의
세션 — 다른 사용자나 다른 머신 — 은 같은 클라이언트 토큰이어도 못 한다. 같은 사용자의 두
세션은 그 파일을 나눠 쓴다: 그때 `rcm cancel N` 은 이 클라이언트 토큰으로 낸 그 작업의 **가장
최근** 제출의 token 을 보내고(다른 토큰이 남긴 항목은 절대 집지 않는다), 합류한 세션은 합류만
빠지고 작업을 취소하지 않는다. `RCM_LABEL` 이 있으면 이 세션의 가장 최근 항목을 먼저, 없으면
옛 rcm 이 쓴 항목(`session_label` 이 없는 것)을 고르고 다른 세션의 항목은 집지 않는다. 특정
제출을 고르려면 `--submission-id`(`--no-wait` JSON 의 `submission.id`)를 준다. 다른 머신에서, 또는 `--no-wait`
JSON(`submission.cancel_token` 이 들어 있다)을 간직한 래퍼에서는 `--cancel-token` 으로
넘긴다(`rcm cancel N --cancel-token …`). 둘 다 없으면 그렇다고 말하고 그래도 보낸다: 기본 설정의
서버는 전처럼 받고, `cancel_requires_submission_token = true` 인
서버([설정](configuration.md#who-may-cancel-a-job))는 관리자 토큰이 아니면 403 으로 거절한다.
쓴 token 은 파일에서 지워진다; 파일은 최근 200 개를 두고, 그 위로는 서버가 끝났다고 하는 작업만
버린다. 파일을 못 쓰면 `rcm run` 이 한 줄로 말하고 작업은 그대로 돈다 — 그 작업은 `--cancel-token`
으로 취소한다. cancel token 은 다른 어디에도 찍히지 않고, 상태 파일의 경로도 찍히지 않는다.

## 6. 실패했을 때

작업의 실패는 도구의 오류가 아니다. 그래서 출력이 조용하고 구체적이다.

![실패하는 프리셋을 돌리면 실패한 단계 · 로그 명령과 이름별 최근 이력 · failed_step 과 last_step 과 failures 가 든 JSON 이 나오고 1 로 끝난다](images/ui/cli-fail.png)

1. **판정 줄**이 실패한 단계 이름과 스크립트가 찍은 요약을 말한다. 단, 스크립트가
   `::rcm::step-end::fail` 이나 `::rcm::fail::<이름>` 으로 **밝혔을 때만**이다. 선언이 없으면
   rcm 은 짐작하지 않고 `last step <이름>` 만 보여 준다 — 끝났을 때 어디였는지를 말할 뿐 원인을
   주장하지 않는다. 여러 개를 병렬로 돌리고 로그를 나중에 되재생하는 스크립트에서는, 이 규칙이
   없으면 마지막으로 되재생된 머리말이 앞에서 난 실패를 뒤집어쓴다.
   스크립트가 자기 요약을 찍지 않았으면 요약은 종료 코드만 말하지 않고 스크립트가 밝힌 첫 이름을
   말한다: `test: x_test.dart +1 more (exit 1)`, 단계만 밝혔으면 `analyze failed (exit 1)`.
   같은 줄이 큐 · `rcm wait` · 알림 훅으로 간다
   ([무엇이 실패했는지 말하기](configuration.md#saying-what-failed)).
2. **다음에 볼 곳.** 0 이 아닌 종료는 항상 `log: rcm logs <N>` 과 작업 URL 을 찍는다. 3(모름)도
   마찬가지다 — 모를수록 로그가 필요하다. 그 아래에는 스크립트가 `::rcm::fail::<이름>` 으로
   찍은 이름마다 한 줄씩, 같은 프리셋의 최근 실행에서 몇 번 빨갰는지가 붙는다. 왔다 갔다 하면
   `2 of the last 8 gate runs · intermittent?`, 처음 보면 `first time in the last 8 gate runs`,
   계속 깨져 있으면 `every one of the last 8 gate runs`. 물음표는 일부러 붙인 것이다 — 판정이
   아니라 제안이고, 숫자가 바로 옆에 있다.
3. **JSON** 에는 `failed_step` · `last_step` · `failures` · `exit_code` · 단계별 시간이 들어
   있다. 래퍼 스크립트가 로그를 긁지 않고도 어느 단계가 깨졌는지 보고할 수 있다. 단계별
   시간은 `step_timeline` 이다 — 스크립트가 찍은 `::rcm::step::` 마다 한 항목씩
   `started_at` · `ended_at` · `seconds` · `ok` 가 있고, 작업이 도는 동안 큐가 보여 주던 바로
   그 숫자가 끝난 뒤에도 남는다. `steps: []` 는 스크립트가 단계 마커를 안 찍은 것이고,
   `step_timeline: null` 과 `step_timeline_error_code` 는 서버가 마커를 못 읽은 것이다.
   `concurrent_at_start` 는 이 작업이 시작할 때 돌던 작업 수 — 자기 포함이라 혼자 돌았으면 `1`,
   `null` 은 서버가 모르는 것 — 이고, 레인 둘을 시험할 때 볼 숫자다. 같은 문서가
   `GET /jobs/<N>` 이라 `rcm wait --job N` 도 그대로 찍는다.
4. **1 은 작업이 실패했다는 뜻이다.** 2 는 취소나 시간 초과. 3 은 *모름* — 서버가 재시작했거나
   못 닿았거나 — 이고 절대 실패로 보고되지 않는다. CI 가 3 을 빨강으로 치면 엉뚱한 이유로
   빨개진다. 5 는 **전달** 실패고 `--fetch-artifacts` 에서만 나온다 — 작업 자체의 결과는
   `wait_exit_code` 에 그대로 있고, 못 온 것은 파일이다([파일을 돌려받기](#8-파일을-돌려받기)).
   4 는 `rcm wait --return-on-action` 에서만 나온다. 작업이 사람에게 할 일을 알렸고 아직 돌고
   있다는 뜻이다([기다리지 않기](#5-기다리지-않기)).

5. **시작조차 못 한 작업은 그렇다고 말한다.** 스크립트가 돌기 전에 끝나는 실패들이 있고, 요약이
   그중 어느 것인지 말한다. 워크스페이스를 못 만들었다(`snapshot_missing` ·
   `snapshot_rejected` · `blob_missing` · `repo_missing` · `commit_missing` · `git_failed` ·
   `snapshot_download_failed`), 프로세스를 못 띄웠다(`launch_executable_missing` ·
   `launch_permission_denied` · `launch_failed` · `log_unavailable`), 큐에 있는 사이 프리셋이
   설정에서 사라졌다(`preset_missing`), `requires` 의 도구가 없다(`tool_missing`). 전부
   `summary_code` 를 달고 `exit_code` 는 `null` 이다 — 그래서 스크립트가 문장을 읽지 않고도
   「내 테스트가 깨졌다」와 「작업이 아예 안 돌았다」를 구분한다. 이 요약에는 자유 문구가 **하나도**
   실리지 않는다: 인자는 코드이거나, 작업에 이미 있는 이름이거나, 숫자다. 원문은 — 못 띄운 명령까지
   — 토큰이 있어야 보는 작업 로그에만 남는다. 거기에도 아무것도 없는 경우는 하나뿐이다:
   `log_unavailable` 은 그 로그 파일을 못 연 것이라 적을 곳이 없다.

취소한 작업에는 실패 단계도 마지막 단계도 없다. 사람이 세운 것이지 깨진 것이 아니다.

### 동시에 도는 잡

잡은 한 컴퓨터에서 동시에 돈다. 한 프리셋의 두 잡도 자리가 되면 같이 돈다. `lanes` 가 1 보다
크거나, 서버와 워커가 한 Mac 에 있을 때다. rcm 은 잡마다 포트를 나눠 주지 않는다. 그래서 고정 포트에 bind 하는 스크립트는 혼자
돌 때는 되다가 두 잡이 만나면 깨진다. 늦게 bind 한 쪽이 `Address already in use` 로 실패한다.
그 잡은 `failed` 이고 스크립트의 종료 코드를 그대로 갖는다. rcm 쪽에서 틀어진 것이 없으므로
`lost` 가 아니다.

고치는 길은 둘이다.

- 포트 0 에 bind 해서 운영체제가 빈 포트를 고르게 하고, 고른 번호를 그 포트가 필요한 쪽(시험
  클라이언트, 두 번째 프로세스)에 넘긴다.
- 같은 포트가 필요한 프리셋들을 `concurrency_group` 하나에 넣고 `concurrency_scope = "host"` 를
  둔다. 한 컴퓨터에서는 그중 하나만 돈다
  ([컴퓨터를 넘는 동시 실행 그룹](configuration.md#concurrency-groups-across-machines-concurrency_scope)).

## 7. 같은 트리를 두 세션이 낼 때

같은 커밋을 두 사람이 검사하는데 줄을 두 번 설 이유는 없다.

![두 번째 rcm run 이 새 작업을 만들지 않고 "joined job #10" 을 찍는다](images/ui/cli-join.png)

1. 첫 제출이 작업을 만든다.
2. 프리셋 · 입력 · 트리가 같은 두 번째 제출은 그 작업에 **합류**한다. 두 번 돌지 않고, 두 번
   기다리지 않고, 결과는 둘 다 받는다. `--no-join` 으로 끌 수 있고, 합류한 작업을 취소하면 합류만
   빠진다.

### 다시 push 했을 때

프리셋이 `supersede` 를 켜 두었으면([설정](configuration.md#superseding-older-jobs-of-the-same-branch)),
같은 브랜치 · 프리셋 · 입력의 새 작업이 큐에 들어오는 순간 내 옛 작업을 치운다 — 찾아서 직접
취소할 필요가 없다. 옛 작업은 `cancelled` 로 끝나고 요약은 `superseded by #57` 이다. 그 작업을
기다리던 세션은 종료 코드 2 와 함께 다음에 볼 곳을 말하는 한 줄을 받는다.

```
$ rcm wait --job 41
#41 superseded by #57 — rcm wait --job 57
```

치우는 것은 내 작업뿐이고, 다른 사람이 합류해 있으면 치우지 않는다. `rcm run --no-supersede` 는
이번 제출만 옛 작업을 그대로 둔다(흔들리는 테스트를 두 판 나란히 볼 때).

## 8. 파일을 돌려받기

파일을 다시 만드는 작업은 그 결과를 빌드 머신에 남긴다. `--fetch-artifacts` 는 그것을 **제출한 그
트리의 같은 경로**로 가져온다.

```sh
rcm run goldens --fetch-artifacts
```

```
artifacts: 64 files · 12.4 MB
artifacts: new 0 · changed 12 · unchanged 51 · conflicted 1
artifacts: wrote 12, unchanged 51, conflicted 1
```

1. 프리셋이 무엇을 모을지 먼저 선언해야 한다(`artifacts = ["test/**/goldens/*.png"]` —
   [설정](configuration.md#getting-files-back-out-of-a-job)). 선언이 없으면 아무것도 안 모으고
   아무것도 안 온다. 그건 실패가 아니다.
2. **기다리는 동안 내가 고친 파일은 절대 덮어쓰지 않는다.** `conflicted` 로 세고 그대로 둔다.
   `--force` 는 그것까지 덮고, `--dry-run` 은 표만 찍고 아무것도 안 쓴다.
3. 마지막 줄은 「비교한 것」과 「실제로 쓴 것」을 가른다. 골든 갱신에서는 `wrote` 가 곧 답이다.
4. 전부 쓰고 나면 세션이 서버에 알린다. 아무도 합류하지 않은 작업이면 그 자리에서 지워지고,
   합류한 사람이 있으면 그 사람도 받을 수 있게 24시간 남는다.
5. `git_ref` 프리셋은 제출한 트리가 없다. 그래서 `--output DIR` 로 쓸 곳을 말해야 하고, 기준이
   비어 있어 이미 다른 내용으로 있던 파일은 `conflicted` 라 `--force` 라야 덮는다.
6. **종료 코드가 「받았나」를 말한다.** 0 은 받았다는 뜻이거나, 애초에 받을 것이 없었다는
   뜻이다 — 프리셋이 `artifacts` 글롭을 선언하지 않았거나(`disabled`) 글롭에 맞는 파일이
   없었거나(`empty`). 그 밖은 전부 **5** 다: 작업이 아직 안 끝났거나(`pending`), 묶음이
   버려졌거나 깨졌거나 만료됐거나 이미 지워졌거나, 디스크의 파일을 덮어야 하는데 `--force`
   가 없었거나. 작업 자체가 실패했으면 그 작업의 종료 코드가 먼저다 — 깨진 테스트가 없는 파일보다
   중요하다.
7. `--dry-run` 은 「이거 깨끗하게 적용되나?」에 **그때 냈을 코드**로 답한다. 깨끗하면 0,
   `conflicted` 가 하나라도 있으면 5. 어느 쪽이든 아무것도 쓰지 않는다.

`--no-wait` 로 냈거나 다른 곳에 받고 싶다면:

```sh
rcm artifacts 412                          # 무엇이 있나
rcm artifacts 412 --fetch --output ./out   # 지정한 디렉터리에 쓴다
```

### 오래 두기: 보관함

묶음은 길어야 하루 산다. 다음 주에 그 파일을 다시 보거나 폰에서 열고 싶으면 그 작업을 서버의
보관함에 넣는다.

```sh
rcm run golden-update --keep
```

```
#412 succeeded · 12 goldens updated
shelf: http://macmini.local:8787/shelf/412/
```

1. 같은 네트워크(또는 Tailscale)의 아무 브라우저에서 링크를 연다. 작업 정보, 그림, 파일 표가
   보이고 *zip 으로 받기* 로 전부 받는다. 토큰은 필요 없다.
2. 프리셋에 `keep = true` 가 있으면 늘 보관한다. `--keep` 은 `artifacts` 를 선언한 프리셋이면
   그 작업 하나만 보관한다.
3. `rcm keep 412` 는 이미 끝난 작업을 보관한다. 묶음이 아직 남아 있을 때만 된다.
   `--fetch-artifacts` 로 받은 작업은 받는 순간 묶음이 지워지므로 처음부터 --keep 을 붙인다(두
   플래그를 같이 써도 된다).
4. `/shelf/latest/golden-update?branch=dev` 는 늘 `dev` 의 가장 최근 golden-update 보관 항목을
   연다. 북마크해 두면 된다.
5. 손으로 치울 것은 없다. 여섯 달 동안 아무도 열지 않은 항목은 *정리 대기* 로 옮겨 가고, 1년
   동안 쓰지 않으면 지워진다. 열거나 받거나 *되살리기* 를 누르면 시계가 다시 돈다. `rcm shelf` 는
   목록을 보이고, `rcm shelf rm 412`(관리자)는 그 자리에서 지운다.

서버에 닿는 사람은 누구나 보관함을 열 수 있다. 그러니 `artifacts` 에 비밀을 넣지 않는다
([누가 여나](configuration.md#keeping-a-jobs-files-the-shelf)).

스크립트에서는 `--keep --no-wait` 로 내고 출력에서 링크를 읽는다. 나중에 어느 컴퓨터에서든 토큰 없이
그 파일을 다시 받는다.

```sh
rcm run app-map-shots --keep --no-wait
# submitted job #412 queued · …
# fetch its artifacts later with `rcm artifacts 412 --fetch --output DIR`
# shelf: http://macmini.local:8787/shelf/412/ (after the job finishes)
rcm wait --job 412
rcm shelf get http://macmini.local:8787/shelf/412/ --output .
rcm shelf get --latest app-map-shots --branch dev --output .
curl "http://macmini.local:8787/api/shelf/latest/app-map-shots?branch=dev"   # 같은 내용을 JSON 으로
```

경로는 보관할 때 그대로 붙는다. 그래서 프로젝트 폴더에서 `--output .` 을 주면 작업이 만든 자리에
그대로 풀린다. `rcm shelf get` 은 파일마다 sha256 을 대조하고, 하나라도 다르면 아무것도 쓰지 않는다. 프리셋에
`keep = true` 를 넣는 일은 서버가 v0.7.0 으로 오른 뒤에만 한다. 옛 서버는 그 키를 거절한다
([스크립트에서 쓰기](configuration.md#using-the-shelf-from-a-script)).

## 9. 한 화면으로 보는 큐

`rcm top` 은 터미널 하나에 띄워 두는 명령이다.

![rcm top 의 머리줄 · 단계까지 보이는 큐 · 최근 결과와 중앙값 · 호스트 카드 · 다른 풀](images/ui/cli-top.png)

1. **머리줄**: 어느 서버인지, 거긴 몇 시인지, 워커가 뭘 하는지, 스냅샷 캐시가 얼마나 쌓였는지.
2. **큐**: 지금 도는 작업과 그 단계, 기다리는 작업과 순번과 ETA. 작업이 안 움직이는 이유는 추측이
   아니라 명시된다.
3. **최근 결과와 중앙값** — 이 프리셋이 보통 얼마나 걸리는지, 실제 실행에서 나온 값. ETA 가
   여기서 나온다.
4. **호스트**: load · CPU · 메모리 · 디스크 · GPU · 무거운 프로세스. 「응답 없음」과 「머신이
   바쁜 것」을 구분하는 자리다.
5. **다른 풀**은 자기 구역을 갖는다. 두 번째 빌드 머신도 같은 화면에서 보인다.

예약이 있는 풀에는 `scheduled — 2 · next 15:00 golive` 한 줄이 더 붙는다.

`rcm top --watch 5` 는 5초마다 새로 그리고, `rcm top --json` 은 기계용이다.

## 10. 웹 화면

`http://<빌드머신>:8787/` 을 연다. 설치할 게 없고 폰에서도 된다.

### 머리줄

![머리줄 — 로컬 워커 · 원격 워커 · 연결 상태 · 토큰 버튼](images/ui/web-header.png)

1. **로컬 워커** lane 과 지금 돌리는 작업.
2. **원격 워커**마다 풀과 작업. 응답이 끊긴 워커는 `down` 으로 보인다.
3. **연결 상태.** `live` 면 이벤트 스트림이 열려 있는 것이고, `polling` 이면 폴백이며 마지막
   성공 갱신이 얼마나 됐는지 함께 보여 준다.
4. **열쇠 버튼**에 토큰을 넣는다. 이 브라우저에만 남고 URL 에는 절대 들어가지 않는다.

갱신은 이벤트 스트림으로 온다. 스트림이 끊기면 화면은 10초마다 폴링한다. 30초 동안 성공한 응답이
없으면 **연결 끊김** 띠가 뜨고 마지막 갱신 뒤 지난 시간은 계속 늘어난다. 화면은 최신인 척하지 않는다. `#/jobs/N` 은 작업
하나로 바로 간다.

### 어느 컴퓨터인가

빌드 머신에 원격 워커가 있으면 큐 위의 세 가지 답은 화면을 연 컴퓨터를 따른다. 어느 컴퓨터인지 사람이
말하지 않아도 된다. 화면은 이 차례로 스스로 찾는다. **바꾸기**로 고른 컴퓨터, 토큰의 컴퓨터(컴퓨터에서
짝지은 토큰이나 워커 자신의 토큰), 화면 주소가 `localhost` 이면 서버 자신, 마지막으로 브라우저가 접속한
주소다. 접속한 주소만으로 찾은 컴퓨터에는 **(추정)** 을 붙인다. 접속한 주소가 받치지 않는 토큰의
컴퓨터에도 붙인다(휴대폰에 붙여 넣은 토큰이 그렇다). 아무것도 맞지 않으면 그렇게 말하고
서버 자신의 숫자를 서버 이름과 함께 보여 준다.

1. 요약 맨 위 줄이 누구의 답인지 말한다. `이 컴퓨터: build-01`, `이 컴퓨터: build-01(추정)`, `이 컴퓨터를
   찾는 중`, `이 컴퓨터를 모릅니다` 가운데 하나다.
2. **바꾸기**는 컴퓨터 목록과 **전체 보기**, **자동(추천)** 을 보여 준다. 고른 것은 이 브라우저에만
   남고 주소에는 들어가지 않는다. **자동**을 고르면 화면이 찾은 대로 돌아간다.
3. 토큰 없이도 접속한 주소로 컴퓨터를 찾는다. 그러면 **내 작업**에 그 컴퓨터에서 도는 작업이 보이고,
   토큰을 넣으면 내가 낸 작업도 보인다는 한 줄이 붙는다.
4. **호스트 부하**에는 늘 주인 이름이 붙는다(`호스트 부하 · build-01 · 3s 전 측정`). 아직 측정값이 없거나
   연결이 끊긴 컴퓨터는 그렇게 말하고 서버의 숫자로 채우지 않는다.
5. `#/token/…` 로그인 링크(이 컴퓨터에서 웹을 여는 링크이고, 아직 이것을 찍어 주는 곳은 없다)는 페이지가
   열리자마자 주소창에서 지워진다. 한 번 쓰는 표를 이 컴퓨터의 토큰으로 바꾸는 자리는 마련돼 있고, 나중에
   찍을 링크가 그 자리를 쓴다.

원격 워커가 없는 서버는 전과 똑같이 보인다.

### 이 컴퓨터 끊기

짝지은 워커가 있는 컴퓨터에서 그 줄의 끝에 **이 컴퓨터(build-01) 끊기** 단추가 있다. 토큰이 그
컴퓨터를 말하고(컴퓨터에서 짝지은 토큰이나 워커 자신의 토큰) 그 컴퓨터에 워커가 있을 때만 나온다.
접속한 주소로 찾은 컴퓨터, **바꾸기**로 고른 컴퓨터, 관리자 토큰, client 만 있는 컴퓨터에는 단추가
없다. 접속한 주소가 토큰의 컴퓨터를 받치지 않으면 단추는 **build-01 끊기** 로 읽히고 「이 컴퓨터」라고
말하지 않는다.

1. 단추를 누르면 서버에서 목록을 먼저 읽는 다이얼로그가 열린다. 읽기 전에는 확인이 꺼져 있다.
   다이얼로그는 무슨 일이 일어나는지 말한 다음, 그 컴퓨터의 워커가 돌리는 작업과 그 워커만 돌릴 수
   있어 기다리는 작업 가운데 취소될 것을 모두 보인다. 확인 단추는 **모두 취소하고 끊기** 다. 닫으면
   아무것도 보내지 않는다.
2. 이 화면이 그 컴퓨터에 있는지는 화면이 아니라 서버가 정한다. 토큰과 접속한 주소가 같은 워커를
   말해야 한다. 어긋나거나(VPN 같은 경우) 토큰이 어느 컴퓨터인지 말하지 못하면 다이얼로그가 그렇게
   말하고 확인을 꺼 둔 채 메인 화면의 **연결된 기기**와 그 컴퓨터의 `rcm leave` 를 알려 준다. 손으로
   만든 워커(`rcm token add`)는 스스로 정리할 수 없으므로 다이얼로그가 `rcm leave` 를
   말하고 확인을 꺼 둔다. 메인을 바꾸는 중이면 서버가 거절하고, 다이얼로그는 교체가 끝난 뒤 다시
   누르라고 한다.
3. 그사이 기기가 바뀌었으면 다이얼로그가 새 줄을 보이고 다시 묻는다. 저절로 보내지 않는다. 답을
   잃으면 화면이 목록을 읽고 본 대로 말한다. 아직 연결돼 있다(다시 누른다), 끊는 중이다, 목록에서
   빠졌다 가운데 하나다.
4. 서버가 받아들이면 **연결된 기기**에서 지울 때와 같이 그 컴퓨터의 작업을 취소하고, 모두 닫히면
   목록에서 빠진다. 그 컴퓨터의 rcm 워커는 그 뒤 5초 안에 연락이 닿고, 도는 작업이 끝나면 스스로
   설정과 서비스를 지운다. 이 컴퓨터의 브라우저 토큰은 워커 토큰과 함께 죽으므로 화면에
   **이 브라우저의 로그인도 함께 끝났습니다** 가 나온다. 정상적인 끝이고 오류가 아니다.

### 워커

빌드 머신에 원격 워커가 있으면 요약과 큐 사이에 **워커** 절이 생긴다. 워커마다 무엇을 돌리고 있고
무엇이 그 워커를 기다리는지 한 번에 답한다. 원격 워커가 없는 서버에는 이 절이 없다.

![워커 절 — 메인 컴퓨터 카드와 원격 워커 카드, 그 워커를 기다리는 작업, 어느 워커에도 맡겨지지 않은 작업을 세는 줄](images/ui/web-board.png)

1. 워커마다 카드가 하나다. 메인 컴퓨터의 로컬 레인은 카드 하나이고 **메인** 표지가 붙는다. 카드는
   상태를 낱말로 말한다. **작업 중**, **쉬는 중**, **바빠서 기다림**(컴퓨터에 부하가 커서 작업을 받지
   않는다), **연결 끊김**(얼마 전부터인지 함께)이다. 표지는 **이 컴퓨터**의 카드(접속한 주소로만
   찾았으면 **(추정)** 이 붙는다), 메인과 같은 컴퓨터에서 도는 워커(`같은 컴퓨터: main-01`), 일시정지한
   서버에 붙는다.
2. 가장 먼저 읽을 것은 상태 낱말이다. 연결이 끊긴 카드는 다시 켜지면 저절로 이어진다고 적는다. 사람이
   할 일은 없다. 바빠서 기다리는 카드는 작업을 막은 CPU 최댓값을 보인다. 두 문장은 카드가 늘 비워 두는
   한 줄에 들어가므로 워커가 끊기거나 바빠져도 카드 높이가 바뀌지 않는다. 큐를 읽지 못했을 때 끊긴
   카드는 작업이 없다고 말하지 않는다. 끊긴 동안 기다리는 작업은 큐에서만 알 수 있다.
3. 그 아래에 그 워커 컴퓨터의 **부하** 줄(`CPU 90% · 메모리 40% · GPU —`)이 있다. 값이 없으면 왜 없는지
   (`아직 측정 전`, `측정값을 읽지 못함`)를 적는다. 레인마다 한 줄이 있다. 그 레인에서 도는
   작업(`#812 gate · 1m 05s`, 번호를 누르면 큐의 그 작업으로 간다)이나 다음에 일어날 일(`쉬는 중 — 작업이
   오면 시작`)이다. 워커가 끊긴 작업은 앞에 `끊겨 기다림` 꼬리표가 붙는다. 레인이 여럿인 워커는 `레인
   1`, `레인 2` 로 구분한다.
4. **이 워커 대기 N개** 는 그 워커 하나만 지정해 보낸 작업이고 앞의 두 번호를 보인다. 없으면 이 워커만
   기다리는 작업이 없다고 적는다.
5. 카드 위에는 풀마다 한 줄이 있고 **함께 기다리는 작업**을 센다. 먼저 비는 워커가 가져가는 작업이다.
   작업을 맡을 워커가 없는 풀(워커가 없거나, 작업을 돌리지 않는 컴퓨터뿐이거나, 모두 끊긴 풀)에 작업이
   기다리면 그 풀에 연결된 워커가 없고 워커를 연결하면 시작한다고 적는다. 먼저 비는 워커가 가져간다는
   약속은 하지 않는다. 카드 아래에는 어느 카드의 것도 아닌 작업을 종류마다 한 줄로 센다. **아무 워커나 맡을 작업**(할
   수 있는 워커가 몇 대인지 함께), 아직 할 수 있는 워커가 없는 작업, 목록에 없는 워커를 기다리는
   작업(이 둘은 사람이 봐야 해서 번호를 셋까지 보인다), **어느 워커에서 도는지 모르는 작업**이다.
   기다리는 작업은 정확히 한 곳에서 한 번만 세므로 숫자를 더하면 큐 자신의 수가 된다.

펼친 카드에는 이 워커 대기 줄 아래에 **예상 대기** 줄이 하나 더 있다. 아무 워커나 맡을 작업 가운데 서버가
이 워커가 가져갈 것으로 예상하는 작업을 보여 준다(`예상 대기 2개 · 예상 #812 예상 #815 +1`, 없으면
`예상으로 이 워커에 갈 작업은 없습니다`). 이 줄은 예상일 뿐이다. 아무 워커나 맡을 작업은 카드 아래의 줄에서 그대로
한 번만 세고, **이 워커 대기 N개** 도 이 워커 하나만 지정한 작업만 센다. 그래서 예상 줄을 더해도 이미 읽은 숫자는
바뀌지 않는다. 다른 머신에 양보하기로 한 작업은 그 머신의 카드에 나온다([어디로 보내나](#어디로-보내나)). 폰에서
접힌 카드에는 이 줄이 없다.

큐를 읽지 못했을 때는 카드는 그대로 두고 작업 수를 모른다고 말한다. 0 으로 보이게 하지 않는다. 관리자
토큰이 있으면 절 머리에 근처 기기 탭으로 가는 **연결된 기기에서 관리** 링크가 하나 있다. 폰에서는 카드가
접힌다. [폰에서](#폰에서)를 본다.

### 큐

![큐 화면 — 세 가지 답 요약 · 진행 막대와 단계까지 보이는 실행 중 작업 · ETA 가 붙은 대기 작업 · 다른 풀](images/ui/web-queue.png)

1. **한눈에 세 가지 답**: 내 작업, 확인이 필요한 작업, 머신이 얼마나 힘든지.
2. **지금 도는 것과 기다리는 것**을 개수와 함께 나눠 놓는다. 빈 묶음도 「없다」고 말하고 사라지지
   않는다 — 「도는 게 없다」와 「화면이 안 떴다」가 같아 보이면 안 되기 때문이다.
3. **실행 중인 작업.** 누가 냈고 어떤 트리를 검사하는지. 행은 접힌 채로 뜨고, 지금 도는 단계는
   상태 칸에 남는다(`단계 2/4 build 2s`) — 접어 둔 행도 무슨 일이 벌어지는지 말한다.
4. **어디까지 왔나**를 **진행 시간** 칸 안의 짧은 막대 하나로. 그리고 **무엇으로 쟀는지**를 늘
   함께 적는다: 작업이 단계 수를 알리면 `50% · 단계 4/8`, 아니면 `70% · 지난 실행 기준` ·
   `70% · 설정한 예상 시간 기준` — 그 숫자가 얼마나 믿을 만한지 같이 보인다. 선언한 단계를 다
   끝냈는데 아직 안 끝난 작업은 `단계 4/4`, 아무 말도 할 수 없는 작업(표본 없음 · 준비 중 ·
   예상 시간 초과 · 응답 없음)은 `진행률을 알 수 없음`. 글자는 거기까지다 — 예상 시간을 넘겼는지,
   응답이 없는지, 그저 조용한지는 막대의 색과 빗금이 말하고 상태 칸이 이미 글자로 말한다. 막대에
   마우스를 올리거나 화면 낭독기로 읽으면 형편까지 그대로 나온다(`50% · 단계 4/8 · 응답 없음`).
   도는 작업의 막대는 절대 가득 차지 않는다 — 가득 찬 막대는 「끝났다」는 뜻이다.
5. **그 단계들.** **▸** 로 편다. 끝난 건 체크, 지금 것은 시간과 함께. 초는 보고 있는 동안 계속
   오른다. 멈춰 있다가 새로고침 때 한 번에 뛰지 않는다. 로그 꼬리와 **로그** 버튼도 같은 블록에
   있다. **취소**는 여기 숨지 않는다 — 접힌 행에 그대로 있어서 폭주하는 작업을 한 번에 세운다.
6. **기다리는 작업**과 큐에서의 순번.
7. **ETA 와 confidence.** `high` 는 실제 5회 이상의 중앙값이고 `n=12` 가 그 횟수다(배지에
   마우스를 올리면 문장으로 나온다). `low` 는 프리셋 기반 추측, `—` 는 모른다는 뜻이다. 아는 척하지
   않는다.
8. **다른 풀.** 자기 워커와 자기 큐를 갖는다. **코드 출처** 칸에는 커밋만 남는다 — 저장소 주소는
   행마다 같은 값이 되풀이되므로 펼친 블록에 있다.

아무 머신이나 맡을 수 있는 대기 작업은 이유 아래 한 줄에 서버가 어디로 보낼 것으로 보는지와 그 까닭을 적는다
(`linux-01 선택: 8분 뒤 완료 예상, build-01 은 41분`). 먼저 끝날 곳으로 보내는 규칙이 아직 꺼져 있으면 아직 아무것도
옮기지 않으므로 `linux-01 이 더 빠를 것으로 보임(적용 안 함)` 이라고 적는다. 행을 펼치면 머신마다 예상 시간과 CPU 를
한 줄씩 보인다. 다른 컴퓨터에서 같은 결과가 나오는지 증명하려고 서버가 시작한 **시운전** 작업에는 `시운전 · #812 와
견줌` 꼬리표가 붙고, 번호를 누르면 견주는 작업으로 간다. 이 값들을 보내지 않는 옛 서버의 문서는 전과 똑같이 그린다.

칸보다 긴 이름은 가운데를 줄인다(`android-integration-test-s… name-that-goes`) — 앞이 같은 이름들도
끝에서 갈린다. 잘린 이름을 누르면(키보드로는 Tab 으로 가서 Enter) 전문과 **복사** 단추가 뜬다. 다시
누르거나 바깥을 누르거나 Escape 면 닫힌다. hover 가 없는 폰에서도 된다.

### 어디로 보내나

**머신** 절의 끝에 **어디로 보내나** 블록이 있다. 아무 머신이나 맡을 수 있는 프리셋마다 한 줄이고, 지금 모드와
그렇게 된 까닭과 근거가 된 숫자를 적는다.

- `기록 중 — 50건 가운데 31건, 옮겼을 작업 20건 가운데 8건`: 서버는 작업이 어디로 갔을 것인지만 적어 둔다.
  끝난 작업이 50건, 그중 옮겼을 작업이 20건에 이르고 옮겼다면 시간이 줄었을 것으로 보이면 서버가 스스로 규칙을 켠다.
- `먼저 끝날 곳으로 보내는 중 — 12월 20일 스스로 켬: 52건 가운데 21건을 옮겼다면 37분 덜 걸림`: 서버가 규칙을
  켰다.
- `먼저 비는 머신이 맡음 — 12월 24일 스스로 끔: 켠 뒤 20건에서 9분 더 걸림`: 켠 뒤 오히려 느려져서 서버가
  다시 껐다. 이득을 잴 수 없으면 `켠 뒤 20건에서 예상이 맞는지 잴 수 없음` 이라고 적는다.
- `… — 설정에 사람이 적음`: 프리셋에 `machine_choice` 를 적어서 서버가 건드리지 않는다.

「옮겼다면」은 예상으로 한 셈이다. 옮긴 작업이 다른 컴퓨터에서 정말 얼마나 걸렸을지는 돌려 보기 전에는 모른다.
서버가 모르는 수는 0 이 아니라 `—` 로 보인다. 이 블록에는 버튼이 없고 화면에서 바꿀 수 있는 것도 없다.

아직 증명 중인 머신 아래에는 프리셋마다 진행과 마지막 차이를 적은 줄이 있다(`시운전 4/10 · 마지막 차이: #821 성공 →
#904 pytest 에서 실패`). 증명할 수 없는 프리셋은 적힌 그대로 받으며 그 까닭을 함께 적는다(`증명 없이 받음(되돌릴 수 없는
일)`). `GET /api/routing` 이 없는 서버에는 이 블록이 없다.

### 예약한 작업과 사람이 할 일

![머리의 알림 실패 배지, 사람이 할 일을 알린 작업을 짚는 확인 필요 카드, 그리고 예약 절. 로그인을 기다리는 반복 시도 하나와 나중으로 잡아 둔 작업 둘이 있고 내 예약에는 취소 버튼이 있다](images/ui/web-scheduled.png)

1. 머리의 **`notify failures N`**(한국어 화면에서는 `알림 실패 N`)은 서버가 켜진 뒤 알림 훅이
   실패한 횟수다. 이 수는 서버 메모리에 있어서 재시작하면 0 이 된다. 실패 하나하나는 서버 로그에
   남는다.
2. **확인 필요** 카드는 사람이 손대야 한다고 스스로 알린 작업을 짚는다.
   `needs action · login · Sign in on the build machine` 처럼 읽힌다(한국어 화면에서는
   `사람이 할 일 · login · …`). rcm 이 추론한 다른 이유보다 앞에 선다([자세히](configuration.md#when-a-person-has-to-act)).
3. **예약 (N)**: `rcm run --at` 이나 `--in` 으로 낸 작업이 큐 아래에 시각순으로 선다. 서버가 예약을
   읽지 못했으면 이 절은 빈 목록이 아니라 빨간 띠로 그려진다.
4. 차례를 기다리는 **반복 시도**다. `attempt 2/12` 와 함께, 앞 시도가 찍은 사람이 할 일을 그대로
   달고 있다. 그래서 시도와 시도 사이에도 사슬은 사람을 계속 찾는다
   ([나중에 다시 돌리기](configuration.md#trying-again-later-presetsretry)).
5. **시작 시각과 시작 마감.** 예약한 작업은 큐에 들어가기 전까지 ETA 가 없다. 마감까지 어느 lane
   도 집지 않으면 `expired` 로 끝난다. 반복 시도에는 마감이 없다(`start by —`)
   ([자세히](configuration.md#running-a-job-later---at-and---in)).
6. 내 예약에는 **취소** 버튼이 있다.

### 내 작업

![토큰을 넣은 뒤 — 버튼에 내 이름, 내 작업 표시, 로그 꼬리, 버튼들](images/ui/web-your-jobs.png)

1. **열쇠 버튼** 뒤에 토큰을 붙여 넣는다. 그러면 버튼이 토큰 이름을 보여 준다.
2. 요약의 **내 작업**이 내가 낸 작업(합류한 것 포함)을 센다. 원격 워커가 있는 서버에서는 이 컴퓨터에서 도는
   작업과 이 컴퓨터를 지정한 작업도 함께 보이고, 줄마다 표지(`내가 냄`, `합류`, `이 컴퓨터에서 도는 중`,
   `이 컴퓨터를 지정`)가 붙는다.
3. 내 줄에는 **you** 표시가 붙는다.
4. 도는 작업 아래에 **로그 꼬리**가 실시간으로 붙는다.
5. **Log** 는 전체 로그를, **Cancel** 은 중단을. 관리자 토큰이 아니라면 내 작업에만 보인다.

### 로그 서랍

![로그 서랍 — 제목 · 로그 본문 · 닫기](images/ui/web-log.png)

1. 어떤 작업을 보고 있는지.
2. 로그 본문. 도는 동안 계속 따라간다.
3. 닫기(Esc 도 된다).

### 최근 결과

![최근 완료에서 실패한 작업을 펼친 모습 — 단계 · 다시 돌리는 명령 · 풀 · Estimates](images/ui/web-recent.png)

1. 최근 작업들의 **작업 번호**와 **결과**. 큐에서 보던 그 `#412` 그대로다 — 끝난 작업도 로그와
   산출물을 받아 갈 때 같은 번호를 쓴다.
2. 실패한 것을 누르면 스크립트가 **실패로 선언한 단계**이, 선언이 없으면 **끝났을 때 어디였는지**가
   보이고, 그 작업이 지목한 이름들이 최근 몇 번 빨갰는지도 함께 보인다.
3. **그대로 다시 돌리는 명령.** 복사하면 된다.
4. 어느 **풀**에서 돌았는지.
5. **Estimates** 가 ETA 의 근거를 설명한다. 표본이 몇 개고 얼마나 오래된 것인지.

앞서 통과한 작업이 대신 답해서 돌지 않은 작업에는 **재사용 · #409** 배지가 붙는다([통과한 작업으로
답하기](configuration.md#answering-from-a-job-that-already-passed)). 배지는 링크라서 누르면 실제로 돈
작업 #409 로 간다. 그 옆에는 재사용된 작업을 낸 사람(과 admin)에게만 **다시 돌리기** 단추가 보인다.
한 번 누르면 재사용을 끄고 같은 작업을 다시 내므로 이번에는 정말로 돈다. 서버가 답할 때까지 단추는
꺼져 있고, 답이 오면 새 작업의 번호를 알리는 안내가 뜨며 큐에서 그 작업이 강조된다. 옛 작업의
파일이 서버에 더 없으면 페이지가 그 사실을 알리고, 작업 폴더에서 `--no-reuse` 로 다시 내는 명령을
보여 준다. 재사용된 작업의 로그 서랍에는 그 작업 자신의 로그가 없다. 어느 작업의 결과를 썼는지
알려 주고 **#409 로그 열기** 를 준다. #409 의 로그는 그 작업을 낸 사람과 admin 만 읽을 수 있으므로
자기 로그를 보려면 **다시 돌리기** 를 쓴다.

### 호스트 카드

![호스트 카드 — 표본 나이 · CPU · 메모리 · GPU 미터 · top 프로세스 · 원격 워커 카드](images/ui/web-host.png)

이 절은 평소 접혀 있고, 제목 옆 한 줄이 어떤 머신들이 보고 중이고 상태가 어떤지 — 「바쁨」까지 —
늘 말해 준다. 저절로 펼쳐지는 것은 **손을 대야 하는 일**뿐이다: 표본이 낡았거나, 호스트를 못
읽거나, 디스크가 10 GiB 밑으로 남았을 때. 바쁜 머신은 빌드 머신이 일하고 있다는 뜻이라 부하만으로는
펼치지 않고, 읽고 있는 중에 화면이 절을 도로 접지도 않는다 — 닫는 것은 사람의 일이다. 직접
여닫으면 그 선택을 기억한다.

1. 어떤 머신이고 **표본이 얼마나 오래됐는지**. 오래된 값은 그렇다고 적히지, 조용히 최신인 척하지
   않는다.
2. **CPU**, 3. **메모리**, 4. **디스크**, 5. **GPU**. CPU·메모리·GPU 에는 5분치 이력이 붙는다.
   GPU 를 못 읽는 머신은 0 이 아니라 「못 읽는다」고 말한다. 디스크는 작업이 실제로 쓰는 파일
   시스템이고, 얼마나 남았는지는 막대 옆에 글자로 적힌다. 빌드는 바쁜 디스크보다 **꽉 찬**
   디스크에서 먼저 죽는다.
6. **무거운 프로세스들.** 보통 이걸로 무엇이 자원을 뺏는지 알 수 있다.
7. **원격 워커**는 자기 풀 아래 자기 카드를 갖는다.

### 짝지은 워커에 SSH 로 들어가기

코드로 짝지은 워커는 메인 컴퓨터 계정을 위한 SSH 를 스스로 준비합니다. 묻는 것도 치는 명령도
없습니다. 메인 컴퓨터에서 이렇게 들어갑니다.

```sh
ssh rcm-build-01       # rcm- 에 워커 이름을 붙입니다. 다른 호스트가 쓰지 않는 이름이면 이름만으로도 됩니다
```

안 되면 두 컴퓨터의 `rcm doctor` 에 있는 `ssh` 행이 까닭을 말합니다. 흔한 까닭은 `sshd_off` 입니다.
그 컴퓨터의 sshd 가 꺼져 있는 것이고, 설치 줄을 다시 실행하면 켭니다(관리자 암호를 한 번 묻습니다).
워커에서 `rcm leave` 를 하면 `~/.ssh/authorized_keys` 에 더했던 줄 하나가 지워집니다. 전부 끄려면
`server.toml` 에 `device_ssh = false` 를 적습니다. 자세한 것은
[SSH to workers](operating.md#ssh-to-workers) 에 있습니다.

### 워커가 멈추면

![워커가 응답을 멈췄을 때 — 경고 띠 · down 필 · 풀 머리줄](images/ui/web-worker-down.png)

1. **띠**가 무슨 일인지 말한다. 유예가 몇 초인지는 적지 않는다. 한국어 화면에서는
   `워커 mac2-worker 연결 끊김 — 유예 시간 안에 돌아오면 작업이 이어지고 넘기면 결과를 잃음`, 영어
   화면에서는
   `Worker mac2-worker unreachable — its jobs go on if back within the grace period, else end as lost`
   이다.
2. 그 워커의 필이 **down** 으로 바뀐다.
3. 그 풀은 워커 없음으로 표시되고, 거기 작업들은 그 이유와 함께 **ETA 없이** 기다린다. 곧 시작할
   것처럼 굴지 않는다. 그 워커에서 돌던 작업은
   [끊김 유예](configuration.md#a-lost-connection-disconnect_grace_seconds) 동안 계속 돈다.
   이유 칸은 그 사정을 말로 적는다. 한국어 화면에서는 `워커 mac2-worker와 연락이 끊김 · 유예 시간
   안에 돌아오면 이어서 진행`, 영어 화면에서는 `lost contact with mac2-worker — the job goes on if the worker is
   back within the grace period` 이고 ETA 는 `—` 다. 워커가 제때 돌아오면 작업은 아무 일 없던
   것처럼 이어 간다. 유예가 먼저 끝나면 작업은 `lost` 로 끝나고 이유가 말로 남는다. 그때는
   워커가 돌아온 뒤 다시 내면 된다.

`rcm wait` 과 `rcm run` 은 유예 동안에도 계속 기다리고 일이 생길 때마다 한 줄씩 알린다.

```text
#11 lost contact with worker mac2-worker — the job goes on if the worker is back within the grace period
#11 worker mac2-worker is back — the job goes on
```

화면마다 무엇이 보이는지, 작업이 왜 `lost` 로 끝나는지는
[When a worker cannot be reached](operating.md#when-a-worker-cannot-be-reached) 에 있다.

### 폰에서

![폰 화면 — 한 열로 쌓인 워커 · 요약 · 작업 카드 · 단계 · 버튼](images/ui/web-phone.png)

1. 워커, 2. 요약, 3. 카드가 된 작업, 4. 그 단계, 5. 버튼. 한 열에, 같은 정보를, 가로 스크롤 없이.

폭이 720px 이하이면 워커 절의 카드가 두 줄로 접힌다(이 컴퓨터 같은 표지가 붙을 때만 한 줄이 는다). 첫
줄은 이름과 상태와 단추이고 둘째 줄은 지금 도는 작업과 기다리는 수다(`gate · 1m 05s · 대기 5개`). 끊긴 카드는 저절로 이어진다고 적고
그 워커를 기다리는 작업 수도 그대로 보인다. 단추를
누르면 카드가 펼쳐지고, 펼친 카드는 이 브라우저에 기억된다. 폰에서 단추와 링크는 높이가 44px 이상이다.

### 스토어 탭: 비밀 설정, 버전, 드래프트

`server.toml` 의 저장소에 `[repos.<name>.release]` 프로파일이 있으면 머리에 **Queue | Store**
전환이 생기고 `#/store/<name>` 이 스토어 탭을 연다. 프로파일이 없으면 탭도 없다. 스토어 앞에는
**설정 관문**이 있다: 필수 비밀이 전부 있고 검증되기 전에는 설정 화면이다 — 빨간 띠
`n of m secrets set · k verified`, 프로파일이 선언한 비밀마다 한 행(파일은 끌어다 놓고, 값은
password 칸에 한 번 입력), **Verify all**, 비활성 **Enter Store** — 그리고 브라우저는 값을 보지
않는다. `present` · 지문 · 검증 시각뿐이다.

관문을 지나면 탭은 **버전 목록**이다. 한 줄짜리 상태 띠가 «지금 이 앱을 올릴 수 있는가» 에만
답하고(자격 증명 · 소스 · 스토어 · 막힘) 하나라도 빨가면 띠가 빨개진다. 띠를 누르면
`#/store/<name>/status` 가 열리는데, 접히는 행 넷(Setup, Source, Build · upload, Store)과 심사
패널이 거기 그대로 있다 — 패널은 이제 **Validate listing** 과 **Plan review** 만 누를 수 있는
읽기 전용이다. `status` 프리셋이 있으면 패널에 두 스토어의 심사 상태도 나온다. 상태는 여덟 낱말
가운데 하나이고 그 밖의 값은 `unknown` 으로 그린다. 스토어의 원래 낱말을 옆에 두고 몇 분 전에
조회했는지와 그것이 `plan_max_age_minutes` 보다 오래됐는지를 보인다. **새로 조회**는 그 프리셋을
한 번 더 돌린다. 띠 아래에는 **+ 새 버전 만들기**, 그리고 열려 있는 드래프트마다 상태 · 만든 지 ·
바꾼 필드 수 · 빌드 유무 · 만료 여부가 한 행씩, 그 아래 라이브 버전과 제출한 지난 버전 20개가 있다.

**+ 새 버전 만들기**는 **이름만** 묻는다. 스토어마다 체크박스와 칸이 있고 칸에는 다음 이름이
미리 들어간다 — 플랜의 `next_version_hint`, 없으면 라이브 이름의 마지막 숫자 +1. 체크를 끄면 그
스토어는 요청에서 빠지고, 이름이 `major.minor.patch` 꼴이면서 라이브보다 커지기 전까지
**만들기**는 닫혀 있으며 이유가 칸 아래에 뜬다. 이미 열린 드래프트가 쓰는 이름이면 그 드래프트로
가는 링크가 돌아온다. 두 스토어는 **서로 다른** 이름을 가질 수 있고(App Store 1.1.1 ·
Google Play 1.0.1) rcm 은 둘을 끝까지 따로 옮긴다.

드래프트에는 자기 주소가 있다 — `#/store/<name>/v/<id>`. 두 스토어를 심사 패널과 같은 그룹
순서로 나란히 놓고, **문안 칸은 전부 편집할 수 있으며 이전 버전 값으로 채워져 있다**. 칸마다 그
값이 어디서 왔는지 적힌다(«이전 버전 그대로» · «내가 고친 것» · «파일에서»). 글자 수는 스토어
상한에 대고 세고, 달라지는 순간 «바뀜» 칩과 **되돌리기**가 붙고, 타이핑을 멈추고 800 ms 뒤 바뀐
키만 실어 저절로 저장한다. 배지는 «자동 저장 · 12s 전», 실패하면 사유와 **다시 저장**을 보이고,
어느 쪽이든 입력한 글은 화면에 남는다. 상한을 넘겨도 저장은 되고 카운터가 빨개진다 — 최종 판정은
스토어의 몫이다. 스크린샷 · 빌드 · 출시 설정 · 심사 정보는 보여 주기만 하고, rcm 은 스크린샷
파일을 건드리지 않는다. admin 토큰이 없거나 제출·폐기된 드래프트면 화면 전체가 읽기 전용이 되고
한 문장이 이유를 말한다.

그 페이지 맨 아래에는 **바텀시트**가 붙는다 — 제품에서 하나뿐이고, 진행과 남은 것과 **심사
제출** 버튼을 들고 있다. 접히면 한 줄이다: «심사 전에 남은 것 3 · 빌드 아직 없음», «S5 시나리오
QA · 10단계 중 7번째 · 66% · 경과 38m · 예상 21:40», «제출 준비됨 · 심사 플랜 4m 전 · 빌드 181»,
«제출됨 21:52 · 심사 대기». 펼치면 막대, 단계 칩(프로파일에 드라이버가 있으면 `V S0…S8`, 없으면
이번 회차의 작업들), 근거 문장, 그리고 두 열 — **심사 전에 남은 것** 과 **이전 버전과 달라진 것**
— 이 붙는다. 앞 열의 각 줄은 고치는 곳의 이름이고, 누르면 그리로 간다. 제출 조건도 여기 있다:
스토어 체크박스, 제출마다 새로 체크하고 기억하지 않는 관리형 게시 칸, 그리고 빌드 번호(**자동**
이면 플랜의 번호, **직접 입력**이면 그 번호와 정확히 같아야 한다). 퍼센트는 분모를 미리 선언한
경우에만 나오고, 아니면 막대에 빗금이 그어지고 그 사실을 적는다. 승인됐다고 저절로 출시되지
않는다. 출시는 사람이 버전과 빌드 번호와 시각을 적어 요청할 때만 돈다. 그 자리는 버전 페이지의
「출시 예약」이고, 그 스토어가 승인했다고 말한 뒤에만 열린다. `unsafe_release_type` 판정은 닫을 수
없는 빨간 띠가 된다.

드래프트는 쌓이지도, 모르는 새 사라지지도 않는다. 아무도 손대지 않은 것은 `version_ttl_hours`
(기본 24)가 지나면 버려진다 — 프로파일에 `version` 프리셋이 있으면 스토어까지, 없으면 rcm 안에서만.
반대로 **고친 적이 있는** 드래프트는 «만료»로 표시만 하고 사람이 정리할 때까지 기다린다. 그리고
심사 작업 · 업로드 작업 · 드라이버 회차 중 하나라도 살아 있으면 그 드래프트는 버릴 수 없고, 행이
무엇이 붙잡고 있는지 말한다.

상태 화면에서, 프로파일에 드라이버가 있으면 Build · upload 행에 회차의 스테퍼 S0~S8 이 드라이버의
상태 줄에서 읽혀 붙는다(도는 것이 없으면 버전 · Android 트랙 · dry-run 의 Start 폼, 도는 중엔
**Abort**, exit 1 뒤엔 **Retry same version**, exit 3 은 «결과 모름 — 다시 올리지 않음», exit 4 는
스토어 드리프트). S2 대화상자는 빌드 번호를 다시 타이핑해야 `confirm` 을 보내고(**빌드 번호:
자동** 이면 서버가 플랜의 번호로 스스로 확인해 회차가 멈추지 않는다), **Rehearsal (no upload)**
버튼은 업로드 프리셋을 예행으로만 돌린다 — 진짜 업로드는 드라이버의 S7 이고 업로드 버튼은 없다.
Source 행에는 미러의 최근 커밋 다섯 · 태그 · «PR list: next» 가 있다.

### 스토어 탭: 프로젝트 연결

큐 화면 옆에 저장소별 **스토어 탭**이 붙는다: fetch · 스토어 현황 · 게이트 · QA · 업로드 · 심사
제출 — 전부 프로젝트 *자신의* 릴리스 스크립트 위에 얹힌 버튼이다. rcm 은 그 스크립트가 쓴 JSON 을
그리고 선언된 프리셋을 돌릴 뿐, 빌드번호를 계산하거나 QA 를 판정하지 않는다. 프로젝트가 줘야 하는
것은 [docs/release-contract.md](release-contract.md)에 있고, 가장 빠른 길은 rcm 이 같이 싣는
Claude Code 스킬이다:

```sh
rcm skills list                                   # 이 rcm 에 실린 스킬
rcm skills install --into ~/src/app               # ~/src/app/.claude/skills/ 로 복사
# 그 프로젝트에서, Claude Code 안에서:
/rcm-connect                                      # 프로젝트 · 저장소 이름 · 플랫폼 · 선택 계층을 묻는다
```

스킬은 프로젝트 안에만 쓰고 라이브 서버 파일 · 비밀 · 스토어는 건드리지 않는다. 같은 설치로
**`rcm-ci-connect`** 도 들어온다. 이 스킬은 저장소의 CI 를 빌드 머신에서 돌리고 `rcm/ci` 커밋
상태를 올린다([Configuration](configuration.md#release-profile)).

### 스토어 탭: 심사 상태와 출시

프로젝트를 스토어 탭에 어떻게 잇는지는 위의 [프로젝트 연결](#스토어-탭-프로젝트-연결)과
[릴리스 계약](release-contract.md)에 있다. 빌드가 심사에 들어간 뒤에는 두 곳을 보면 된다. 아래
그림은 예시 데이터(앱 이름 `app`, 버전 1.0.x)로 그렸다.

![검토 패널. 스토어마다 심사 상태와 버전 · 빌드 · 스토어 원문, 새로 조회 버튼, 그 아래의 출시 원칙 문장](images/ui/store-review-status.png)

1. **스토어 심사 상태**는 읽기만 한다. 스토어마다 상태를 여덟 낱말 가운데 하나로 보이고(그 밖의
   값은 `unknown`), 버전과 빌드, 스토어가 쓴 원래 낱말을 옆에 둔다. 윗줄은 언제 읽었는지 말한다.
   그 나이가 `plan_max_age_minutes` 를 넘으면 움직이기 전에 다시 조회하라고 적는다.
2. **새로 조회**(Check again)는 프로젝트의 `status` 프리셋을 한 번 더 돌린다.
3. 패널 안의 **원칙 문장**이다. 승인됐다고 저절로 출시되지 않는다. 출시는 사람이 버전과 빌드
   번호와 시각을 적어 요청할 때만 돈다. Google Play 에는 보류한 출시를 게시하는 API 가 없어서,
   프로젝트의 출시 스크립트가 브라우저로 게시하거나 사람에게 맡긴다.
4. 같은 원칙 문장이 스토어 탭의 화면마다 맨 아래에 있다.

![버전 페이지의 출시 예약 영역. 두 스토어의 상태, plan, 플랫폼, 시각, 직접 친 빌드 번호, 출시 예약 버튼, 예약 목록, 그 아래의 원칙 문장](images/ui/store-golive.png)

1. 버전 페이지의 **출시 예약**(Schedule go-live)은 스토어가 이 버전을 승인했다고 말한 뒤에만,
   그리고 admin 토큰이 있을 때만 열린다. 머리에 두 스토어의 상태가 한 번 더 나온다.
2. 열면 읽기만 하는 **plan** 이 먼저 돈다. 어느 스토어가 어느 빌드를 승인했는지 읽는다. plan 으로는
   아무것도 출시되지 않는다.
3. **플랫폼**은 승인된 스토어만 고를 수 있다. **Both** 는 둘 다 승인됐을 때만 고른다.
4. **지금, 또는 정한 시각.** 시각은 서버 시간대로 읽는다. 예약한 시각이 되면 lane 을 시작 마감까지
   기다리고, 그때까지 못 집히면 만료된다.
5. **승인된 빌드 번호는 사람이 직접 친다.** 자동으로 채워지지 않고, plan 의 번호와 같아야 한다.
6. **출시 예약**(Book go-live, 지금이면 Go live now) 버튼이 요청을 보낸다. 서버가 plan 과 그 나이와
   번호를 다시 확인한다([출시](configuration.md#going-live-golive)).
7. **예약과 실행 중**(Booked and running)에 이 버전에 걸린 예약이 **취소** 버튼과 함께 나온다.
8. 영역 아래에 원칙 문장이 한 번 더 있다.

### 다른 기기를 메인으로 바꾸기

admin 토큰이 있으면 근처 기기 탭의 **연결된 기기** 목록에서 짝짓기 코드로 연결한 워커에게 메인을
넘길 수 있다. 워커 줄에는 둘 중 하나가 있다. **메인으로 바꾸기**는 교체를 시작한다. 이 단추가 없는
줄은 까닭을 말한다. *이 기기는 메인이 될 수 없습니다* 다음에 오는 까닭은 셋이다. 짝짓기 코드로 붙지
않았다(손으로 만든 토큰이라서 서버 신원 키를 받을 수 없다). 연결이 끊겼다(다시 붙으면
고를 수 있다). 다른 메인 교체나 합치기가 이미 진행 중이다. 읽기 전용 토큰에는 아무것도 보이지 않고
페이지는 서버에 묻지도 않는다.

- **대화상자**는 그 기기에 넘겨받을 수 있는지 묻고(*… 가 확인하는 중*), 찾은 것을 보인다. 옮길 크기,
  그쪽의 빈 공간, 그리고 시작 단추가 나오기 전에 새 메인에서 돌 수 없는 것을 모두 보인다(프리셋 · 알림 ·
  프로브의 이름과 경로, `public_url`). 옛 메인은 새 메인의 서브가 된다는 것, 복사하는 동안 이 메인은
  평소처럼 일한다는 것, 그 뒤 도는 작업이 끝나기를 기다리는 동안과 마지막 차이를 옮기는 동안은 새 작업이
  기다린다는 것도 적는다. 1시간 안에 시작할 예약 작업이 있으면 기다리는 동안 시작 마감(15분)을 넘기면
  만료된다고 알린다. **바꾸기 시작**은 몇 번을 눌러도 한 번만 간다. 시작하기 전에 **닫기**를 누르면
  제안을 거둔다. 시작한 뒤에는 단계(복사 중, 도는 작업을 기다리는 중, 봉인)와 진행 막대를 2초마다
  읽어 보인다.
- **띠**는 요약 위에 있고 누구에게나 보인다. 메인을 옮기는 중이면 *메인을 … 로 옮기는 중*, 새 메인에서는
  옛 메인이 확인할 때까지 *새 메인으로 바뀌는 중*이라고 한다. 옛 메인에 닿지 않으면 admin 에게는
  **옛 메인 없이 시작**도 있다. 옛 컴퓨터가 꺼졌거나 사라진 것을 확인했는지 먼저 묻는다. 옛 메인은 이
  메인이 시작한 것을 보면 스스로 서브가 되기 때문이다.
- **교체 취소**는 옛 메인이 DB 를 봉인한 뒤 새 메인이 120초 넘게 답하지 않거나 닿지 않을 때 나온다(방화벽이
  막고 있는 경우가 많다. 그 화면의 「허용」을 누르거나 포트를 연다). 먼저 묻는다. 새 메인이 이미 메인으로
  시작했다면 메인이 둘이 되기 때문이다.
- **옮겨 간 뒤**에 옛 주소는 새 주소로 가는 링크가 있는 짧은 쪽으로 답한다. 옛 주소로 열려 있던 페이지는
  *메인이 … 로 옮겨졌습니다 — 이동합니다*라고 말하고 그쪽으로 간다. admin 토큰은 주소의 `#/moved/` 뒤에
  실려 간다. 이 부분은 브라우저가 어느 서버에도 보내지 않고, 새 페이지가 곧바로 주소창에서 지운다. 이 브라우저가
  새 메인에서 이미 쓰던 토큰이 아직 받아들여지면 그대로 두고, 저장된 토큰이 없거나 새 메인이 거절할 때만
  옮겨 온 토큰을 쓴다.

### 같은 망의 다른 메인

요약 위의 띠에 「같은 망에 다른 메인 build-02 이 있습니다」가 뜨면 관리자는 **이 메인을 build-02 에 합치기**를
누를 수 있다. 대화상자는 이 메인이 자기 큐를 먼저 끝내고 그 뒤에 다른 메인의 워커가 된다고 알려 준다. 그동안
새 작업은 받지 않고, 예약된 작업이 있으면 합치기가 시작되지 않는다(돌고 난 뒤에 하거나 지운다). 다른 메인의
관리자가 승인하기 전에는 띠의 **합치기 취소**로 멈출 수 있다. 붉은 줄은 이 서버와 같은 신원의 서버가 망에
있다는 뜻이다(복사한 폴더). 이 서버는 스스로 멈췄고, 그 서버가 사라지면 **다시 시작**이 나타난다. 자세한 것은
[Two coordinators on one network](operating.md#two-coordinators-on-one-network)에 있다.

### 근처 기기 탭

admin 토큰이 있으면 머리에 **근처 기기**(`#/nearby`)가 생긴다. 스토어도 보관함도 없는 서버에서도
생긴다. 이 탭은 같은 망에서 연결을 기다리는 기기를 찾고 그 기기를 브라우저에서 연결한다. 연결을
기다리는 기기는 누군가 `rcm setup --role worker --knock`(또는 `--role client`)을 실행해 둔 새
기기다. 그 위에는 이미 연결된 기기의 목록이 있고 거기서 기기를 삭제한다. admin 토큰이 없으면 탭은
이유와 토큰 단추만 보이고 서버에 아무것도 묻지 않는다. 탭이 서버에
보낸 요청 가운데 하나라도 서버가 토큰을 거절하면(401 또는 403) 화면은 다른 탭처럼 그 토큰을 버린다.
탭은 그 이유 화면으로 돌아가고, 열린 대화상자는 닫히며, 더는 묻지 않는다. 답이 없는 요청은 목록과
창 읽기면 10초, 검색 · 연결 · 취소 · 삭제면 30초 뒤에 끝낸다. 읽기가 세 번 이어서 실패하면 다음 읽기까지
기다리는 시간을 두 배씩 늘린다. 상한은 목록이 1분, 창이 30초다.

- **연결된 기기**는 탭의 맨 위에 있다. 토큰이 있는 워커와 client 가 모두 나온다. 짝지은 기기도,
  `rcm token add` 로 만든 기기도 나온다. 화면은 목록을 5초마다 다시 읽는다. 줄에는 이름, 역할,
  풀, 상태, 돌리는 작업의 번호, 연결한 때, 마지막 소식이 있다. 토큰이 다른 풀에 묶였으면 그 풀도
  함께 적는다. 상태는 큐 화면의 낱말(대기, 진행 중, 끊김, 부하로 대기)에 셋이 더 있다. 「등록된
  서비스 없음」은 지금 서버에 이 기기의 워커가 없다는 말이다. 서비스를 켠 적이 없거나, 7일 넘게
  소식이 없거나, 서비스는 돌지만 서버가 등록을 거절했으면 이렇게 나온다. 서버는 이 셋을 가리지
  못하므로 그 기기에서 서비스를 확인한다. 나머지 둘은 「토큰 폐기됨」과 「삭제 중」이다. 서버는
  client 의 상태와 마지막 소식을 저장하지 않으므로 그 칸은 `—` 이고, client 줄에는 그 client 가
  맡긴 작업이 나온다. 관리자 토큰은 이 목록에 없다. 관리자 토큰은 서버에서 `rcm token revoke <이름>`
  으로 폐기한다. 목록을 읽지 못하면 그렇다는 줄 하나만 나오고 지난 목록과 단추는 사라진다. 아래의 검색은
  그대로 쓸 수 있다.
- 워커 줄에는 **SSH** 한 줄이 있다. 목록과 따로 읽으므로 이것을 못 읽어도 목록은 그대로다.
  `ssh rcm-build-01` 을 보이고, 그 컴퓨터 안에서 키를 확인했다고 말한다(메인에서 닿는지는 처음 접속할
  때 알 수 있다). 준비하지 않았으면 까닭을 말한다. SSH 서버가 꺼져 있다, SSH 서버가 rcm 의 키를 받지
  않는다(rcm 은 사람이 켠 SSH 서버의 설정을 바꾸지 않는다), WSL, Windows 의 관리자 계정(키를
  승격한 창에서만 바꿀 수 있다), 다른 계정이 쓸 수 있는 Windows 의 키 파일, 기본이 아닌 데이터 폴더,
  홈 폴더를 확인하지 못함, 쓸 수 없는 키 경로, ssh 도구 없음, 이미 쓰인 별칭 이름(그때는
  `ssh -F <data_dir>/ssh/config rcm-build-01`)이다. 짝짓지 않은 워커에는 이 줄이 없다고 말한다.
  상태를 읽지 못하면 **SSH 상태를 읽지 못했습니다** 라고 쓰고 「준비 안 됨」이라고 말하지 않는다.
- **삭제**를 누르면 다이얼로그가 열리고 목록을 먼저 새로 읽는다. 읽기 전에는 확인할 수 없다.
  다이얼로그는 취소될 작업을 모두 보인다. 그 기기가 돌리는 작업과, 그 기기만 돌릴 수 있어 기다리는
  작업이다. **모두 취소하고 삭제**를 누르면 서버가 그 작업을 취소하고, 모두 닫힐 때까지 기다린 다음
  토큰을 폐기한다. 그동안 줄에는 「삭제 중」과 무엇을 기다리는지가 나오고 그 기기에는 새 작업이 가지
  않는다. 시작한 삭제는 되돌릴 수 없다. 다이얼로그는 아래 경우도 알린다.
    - 취소를 전할 수 없는 작업이 있다. 기기가 응답하지 않거나, 토큰이 이미 폐기됐거나, 그 기기의 앞
      프로세스가 맡은 작업이다. 그 작업은 유예가 끝나면 「결과를 잃음」으로 닫히고 그때 기기가
      삭제된다. 유예는 서버 설정을 바꾸지 않았으면 10분이다. 그 머신에 프로세스가 남을 수 있다.
    - 그 기기가 남긴 그룹 홀드는 풀리지 않는다. 머신을 확인한 뒤 `rcm release-hold <작업 번호>` 로
      푼다.
    - 그 풀의 마지막 워커다. 그 풀에서 기다리는 작업은 취소하지 않고 워커가 다시 생길 때까지
      기다린다.
    - 끝나지 않은 작업을 맡긴 client 다. 그 작업은 그대로 돈다.

  같은 이름으로 다시 연결하려면 연결 대화상자에서 「같은 이름의 토큰을 바꿉니다」를 켠다. 다이얼로그가
  열린 사이에 그 이름으로 다시 연결됐거나 작업이 더 생겼으면 지금 있는 기기를 지우지 않는다.
  다이얼로그가 지금 값을 보이고 다시 묻는다. 삭제가 시작된 뒤에 다시 연결됐으면 앞 연결의 작업은
  이미 취소됐을 수 있고 다이얼로그가 그렇게 적는다. 삭제 요청의 답을 받지 못하면 화면은 목록을 다시
  읽고 거기서 본 대로 적는다. 지워졌거나, 삭제 중이거나, 아직 삭제되지 않은 것이다. 목록도 읽지 못하면
  모른다고 적는다.
- **검색**은 3초쯤 망에 묻는다. 도는 동안 단추가 잠기고 상태는 「검색 중…」이다. 끝나면 목록에 있는
  기기 수를 보인다. 검색 질의를 보내지 못했으면(예: macOS 가 Local Network 접근을 막음) 「검색 실패」와
  이유, 힌트를 보인다. 이때 0대로 그리지 않고, 목록이 비어 있어도 「기기 없음」 문장과 빈 목록 안내를
  붙이지 않는다. 서버의 목록 상한 때문에 넣지 못한 응답이 있으면 상태 옆에 그 수를 짧게 적는다. 이
  수는 기기 수가 아니라 응답 수다.
- **기기 한 줄**에는 이름(한 줄로 자르고 전문은 툴팁에 있다), 짧은 표지, 주소, OS, rcm 버전, 원하는
  역할, 본 경로, 처음 본 때와 마지막으로 본 때가 나온다. 본 경로는 기기가 이 서버에 직접 묻기 전까지
  「mDNS 만(확인 안 됨)」이다. 첫 신청 뒤 이름 · OS · 버전 · 역할 · 주소가 바뀐 적이 있으면 「처음 신청
  뒤 바뀜」 표지가 붙는다. 값이 없으면 `—` 다. **여기서 숨기기**는 이 브라우저에서만 줄을 숨긴다.
- **목록이 비면** 확인할 것을 적는다. 같은 망인지, 기기에서 `--knock` 이 도는지 본다. WSL2 의 기본
  NAT 망은 멀티캐스트를 넘기지 않으므로 그 기기는 `--server <이 서버 URL>` 을 줘야 한다. 이 서버가
  광고하지 않으면 그 안내가 맨 앞에 나온다.
- **연결**을 누르면 대화상자가 열린다. 역할, 풀(worker 만), 토큰 이름, 같은 이름의 토큰이 있을 때 쓰는
  replace, 그리고 **기기 화면에 뜬 코드**(`ABCDE-FGHJK`)를 넣는다. 꼴이 틀린 코드는 보내지 않는다.
  코드는 보내는 순간 입력칸에서 지워지고 화면 · 주소 · 브라우저 저장소 어디에도 남지 않는다. 화면을
  LAN 주소의 평문 HTTP 로 열었으면 대화상자가 코드와 admin 토큰이 평문으로 망을 지난다고 경고한다.
  코디네이터에서 열거나 Tailscale 주소로 연다. 그 줄이 첫 신청 뒤 바뀐 적이 있으면 대화상자 맨 위에
  경고가 뜬다. 기기 화면의 이름과 표지를 다시 확인한다. 이 경고 때문에 연결을 막지는 않는다.
  대화상자가 열린 동안 목록을 다시 읽으면 대화상자도 그 줄을 따라간다. 경고가 새 값으로 바뀌고, 기기가
  목록에서 빠졌으면 대화상자가 그렇다고 적는다. 탭을 떠나면(뒤로 가기, 다른 탭) 대화상자가 닫히고
  친 코드도 지워진다.
- **연 창**은 검색 줄 아래에 나온다. 기기가 받으러 오기를 기다리다가 「연결됨」이 되거나 닫힌 이유
  (취소, 만료, 틀린 코드가 너무 많음, 기기가 다른 코드라고 알림)를 보인다. **취소**로 닫는다. 화면이
  확인하지 못한 것은 「기다리는 중」으로 그리지 않는다. 서버 목록에 그 창이 없거나(서버가 다시 시작함)
  이 화면의 시계로 만료 시각이 지났으면 그렇다고 적고 더 묻지 않는다. 창을 읽지 못하면 상태를 모른다고
  적고 다시 읽는다. 화면이 모르는 상태가 오면 닫힘으로 그리지 않고 상태를 모른다고 적은 뒤 다시
  읽는다. 쓰임 · 닫힘 · 사라짐이 된 창은 늦게 온 답이 와도 「기다리는 중」으로 돌아가지 않는다.
  **취소** 단추는 창이 열려 있을 때만 있다. 서버가 거절해 대화상자가 열린 채여도 코드는 입력칸에서
  지워져 있으니 다시 보내려면 코드를 다시 넣는다. 연결 요청에 답이 없거나(30초 제한, 망 오류)
  서버가 이유 없이 오류로 답하거나, 성공 답인데 창 id 가 없으면(프록시 페이지) 창은 열렸을 수도 있다.
  그래서 화면은 무엇이라고 적기 전에 서버의 창 목록을 한 번 읽는다. 그 기기 · 그 kind 의 창 가운데 이
  요청 뒤에 열린 것만 센다(서버 시계로, 몇 초 여유를 둔다). 같은 기기의 옛 창은 세지 않는다. 그런 창이
  있으면 그 창을 따라가고 창 줄에 답이 늦었다고 적는다. 없으면 대화상자에 서버 목록에 그런 창이 아직
  없다고 적고, 늦게 열릴 때를 위해 `rcm pair --cancel --<kind>` 를 알려 준다. 목록을 읽지 못하거나 새
  창과 옛 창을 가를 수 없으면(서버와의 시계 차이를 모르면) 열렸는지 모른다고 적고
  `rcm pair --cancel --<kind>` 를 알려 준다. 그 사이 대화상자를 닫았으면 이 말은 창 목록 아래 한 줄로
  남는다. 대화상자를 닫았거나 다른 기기의 대화상자를 연 뒤에 온
  답은 지금 열린 대화상자를 건드리지 않는다. admin 토큰을 잃으면 화면은 따라가던 창을 잊으므로 새
  토큰을 넣어도 옛 창 줄이 되살아나지 않는다. worker 창과 client 창은 kind 마다 하나씩 함께 열 수
  있고, 창마다 줄과 **취소** 단추가 따로 있다. 화면은 이 탭이 보일 때만 2초마다 창을 읽는다. 브라우저
  탭이 숨었거나 갱신을 멈췄거나 페이지의 다른 탭에 있으면 읽지 않고, 돌아오면 다시 읽는다.
- **이 서버를 찾은 컴퓨터**에는 망에서 이 서버를 물은 주소(`rcm discover`, `server = "auto"`)와 물은
  횟수, 마지막 시각이 나온다. 메모리에만 두므로 서버를 다시 시작하면 비고, 출발 주소는 위조될 수
  있다. 기록하지 않을 때는 「기록하지 않는 중 — 광고가 꺼졌거나 응답기가 없습니다」라고 나온다.

## 11. 두 번째 컴퓨터

빌드 머신 한 대는 줄이 하나뿐인 큐다. 두 번째 컴퓨터(사무실의 MacBook, Linux 상자)는 **워커**로
붙는다. 같은 큐에서 작업을 가져가고, 세션 쪽은 아무것도 바뀌지 않는다.

토큰을 손으로 옮기지 않도록 짝짓는다. 빌드 머신에서 `RCM_TOKEN` 에 관리자 토큰을 두고
(`rcm token add ops --admin` 이 만든다) 짝짓기 창을 연다. 한 번 쓰는 코드와 쓸 URL, 코드가 끝나는
시각(10분 뒤)을 찍고, 코드가 쓰일 때까지 기다린다. 새 컴퓨터에 rcm 을 깐다. 0.8.0 이상은 세션처럼
서버 버전을 스스로 따라간다. 그보다 옛 버전이면 서버와 같은 릴리스여야 한다. 그다음 setup 이
코드를 물으면 그 코드를 친다.

```sh
rcm pair --worker --pool default                                 # 빌드 머신에서
rcm setup --role worker --pair --server <URL rcm pair printed>   # 새 컴퓨터에서
rcm worker --check               # 서버 신원 · 서버 · 토큰 · 돌릴 수 있는 프리셋 수
```

`rcm pair` 는 이 머신의 `client.toml` 로 서버를 찾는다. 빌드 머신에 그 파일이 없으면 종료 2 로
멈춘다. 그때는 `--server http://127.0.0.1:8787` 을 붙인다.

setup 은 토큰과 짝짓기 비밀과 창의 풀을 `worker.toml`(모드 600)에 쓰고, 그 옆에 서비스 파일을 쓴
뒤 서비스를 설치하고 띄우는 줄을 찍는다. 짝짓기가 끝나면 양쪽이 한 줄씩 말한다. `rcm pair` 는 누가
어디서 붙었는지 찍고, setup 은
`paired with <URL> as '<name>' · pool default · N presets can come here · …` 를 찍는다. 그 뒤로
워커는 토큰을 보내기 전에 그 서버가 짝지은 코디네이터인지 확인한다
([pairing and the server's identity](operating.md#pairing-and-the-servers-identity)).

방향을 바꿔 코디네이터가 웹 화면에서 새 컴퓨터를 연결하게 할 수도 있다. 새 컴퓨터에서 실행한다.

```sh
rcm setup --role worker --knock                                   # 같은 망에서
rcm setup --role worker --knock --server http://macmini.local:8787  # 다른 망이거나 WSL2 에서
```

새 컴퓨터는 한 번 쓰는 코드와 여섯 글자 표지를 찍고 기다린다. 코디네이터의 웹 화면에서 admin 토큰으로
**근처 기기** 탭을 열고 그 이름과 표지가 있는 줄을 찾는다. 줄이 아직 없으면 **검색**을 누른다.
**연결**을 누르고 역할과 풀과 이름을 고른 뒤 코드를 친다. 코드는 기기와 코디네이터 사이 망으로
나가지 않는다. 기기는 코드로 만든 증명만 보내고, 코디네이터의 답이 그 코드를 다시 증명할 때만
`worker.toml` 을 쓴다. 그다음 기기는 위와 같은 `paired with …` 줄을 찍는다. `--server` 가 없으면
기기는 같은 망에 자기를 알리고 거기서 찾은 코디네이터들에 신청한다. 그러니 믿지 못하는 망에서는
`--server` 를 준다. 자세한 건
[Letting the coordinator connect this machine](configuration.md#letting-the-coordinator-connect-this-machine---knock)
과 [근처 기기 탭](#근처-기기-탭)에 있다.

**역할과 서버를 빼면 기기가 코디네이터를 먼저 찾는다.** `--role` 과 `--server` 가 모두 없으면
(`rcm setup`, `rcm setup --knock`, `--pair`), setup 은 아무것도 묻기 전에 같은 망을 찾는다.

- **코디네이터 한 대가 답한다.** 묻지 않고 그 코디네이터를 쓴다. 기기 화면의 코드 위에 줄이 하나
  더 생긴다: `coordinator: <이름> <주소> (the only one that answered)`. 신청은 그 코디네이터에만
  간다. 기기는 워커가 되겠다고 청하고, 워커로 할지 클라이언트로 할지는 근처 기기 탭에서 고른다.
  다른 질문은 없다. 레인은 1이고(`--lanes` 는 그대로 쓴다) 서비스 이름은 기본값이다. 터미널에서
  옵션 없이 부른 `rcm setup` 도 `--knock` 과 같은 길로 간다. 터미널이 없어도(또는 `--yes` 를
  주어도) 같은 길이다. 코드는 stdout 으로 나가고 코디네이터의 웹 화면이 이 기기를 연결한다.
  `--pair` 는 보여 줄 코드가 없으므로, 터미널이 없으면 코디네이터가 찍은 코드(`rcm pair`)를
  stdin 에서 읽는다.
- **여러 대가 답한다.** 한 줄에 한 대씩(`1) <이름>  <주소>  rcm <판>`) 목록을 보이고
  `number, r to search again, or an address` 를 묻는다. 답하기 전에는 어느 쪽으로도 아무것도 보내지
  않는다. 이름과 포트가 같아도 호스트 이름이 다르면 다른 줄이다. `r` 은 다시 찾고, 친 주소는
  `--server` 처럼 쓴다. 64대를 넘게 답했으면 마지막 줄이 몇 대가 목록에 없는지 말한다. 터미널이
  없거나 `--yes` 를 주면 고를 사람이 없으므로 setup 은 아무것도 보내지 않고 종료 2 로 끝난다.
- **아무도 답하지 않는다.** 찾기가 막힘 없이 끝났는데 아무도 답하지 않으면 이 컴퓨터가 묻지 않고
  메인이 된다. 터미널이 없어도 같다. setup 은 `--role coordinator-worker --bind 0.0.0.0 --advertise`
  가 쓰는 것을 쓰고, 파일을 다 쓴 뒤에 꺼져 있거나 `advertise = false` 이거나 Tailscale 에서만
  듣거나 다른 서브넷 · VPN 뒤에 있는 코디네이터는 답하지 않는다는 말과 되돌리는 법(setup 이 끝에 찍는 `to remove:` 줄을 그대로 치면 서비스를 켰어도 설정과 서비스 파일이 지워진다)을 알려 준다.
  쓰기 바로 앞에 한 번 더 찾고, 그 사이에 코디네이터가 나타났으면 그 코디네이터를 따르며 아무것도
  쓰지 않는다.
- **찾기가 막혔다**(macOS 에서 Local Network 허용이 없을 때, 또는 앞서 답하던 코디네이터가 이번엔
  답하지 않을 때). 이것은 아무도 없다는 뜻이 아니다. setup 은 10초 기다려 두 번 더 찾고, 그래도
  막히면 까닭을 말한 뒤 기본 답 없이 역할을 묻는다(터미널이 없으면 종료 2). 이미 설정이 있는
  컴퓨터, WSL 안, Windows, macOS · Linux 가 아닌 시스템도 묻는다. `--knock` · `--pair` 는 같은
  방식으로 찾지만 메인이 되지는 않는다.

이미 있는 설정 파일이나 `hashlib.scrypt` 가 없는 Python 은 고르라고 묻기 전에 setup 을 멈춘다.
이 컴퓨터가 이미 코디네이터이거나(기본 설정 폴더에 `server.toml` 이 있다. 읽을 수 없는 파일이어도 같고
`--config` 는 이 폴더를 바꾸지 않는다) 코디네이터만
쓰는 깃발(`--port`, `--bind`, `--data-dir`, `--advertise`)을 주면 setup 은 찾지 않는다. 이미
워커 · 클라이언트 설정이 있는 컴퓨터(`--config` 가 가리키는 파일, 끊어진 링크, `RCM_TOKEN` 같은
환경 변수도 같다), rcm 서비스가 설치된 컴퓨터, 8787 포트가 쓰이는 컴퓨터, `--pool` · `--lanes` ·
`--by` 를 준 실행은 아무도 답하지 않아도 저절로 메인이 되지 않는다. 망의 다른
컴퓨터가 보낸 이름과 주소는 제어 글자와 보이지 않는 글자를 지우고 보인다. 아무도 닿을 수 없는
주소(`0.0.0.0`, 멀티캐스트 · 브로드캐스트, `localhost`, 다른 컴퓨터가 보낸 루프백)는 주소 레코드로
오든 서버의 호스트 이름으로 오든 무시한다. `--role` 이나 `--server` 를 주면 찾지 않는다.

짝짓지 않으려면 빌드 머신에서 워커 토큰을 만든다. 한 번만 찍히고, 그 다음 줄에 새 컴퓨터에서 칠
명령이 나온다.

```sh
rcm token add mbp --worker
```

그다음 `rcm setup --role worker --server http://macmini.local:8787 --pool default --lanes 1 --yes`
가 그 URL 로 `worker.toml` 과 서비스 파일을 쓰고, 그 서비스를 설치하고 띄우는 줄을 찍는다.
서비스를 띄우기 전에 토큰을 그 `worker.toml` 에 `token = "…"` 으로 넣는다. 서비스는 내 셸의
`RCM_WORKER_TOKEN` 을 보지 못한다. `rcm init worker` 만 치면 미완성 틀이 나온다. `server = "auto"`
에 짝짓기 비밀이 없어서 `rcm worker` 가 거절한다. 그 머신을 짝짓거나 URL 을 적는다.

`rcm doctor --role worker` 는 이 머신에 올 프리셋마다 `ready` · `needs check` · `missing` 을 붙이고,
코디네이터의 `[[tools]]` 에 있는 설치 안내를 함께 찍는다. 올 프리셋이 하나도 없으면 종료 1 이다.
풀을 잘 본다. `--pool` 없는 `rcm pair --worker` 는 토큰을 `default` 풀에 묶고, `--pool` 없는
`rcm init worker` 는 호스트 이름을 풀 이름으로 쓴다. 프리셋의 풀 밖에 있는 워커는
`placement = "any-capable"` 프리셋만 받는다.

서비스가 돌기 시작하면 워커는 자기 환경을 재서 보고한다. 서버를 올리면 돌고 있던 워커는 다음
heartbeat 에서 새 버전을 알아챈다. 새 작업은 받지 않고 받아 둔 작업을 끝까지 마친 뒤 같은
프로세스에서 서버 버전으로 다시 시작한다. 새로 뜨는 워커도 먼저 서버에 버전을 묻고, 다르면 같은
방식으로 서버 버전으로 다시 시작한다. 서버가 버전이 달라 등록을 거절할 때도 그때 따라간다.
따라가지 못하면 이유를 말하고 종료 2 로 끝나고, 서비스가 다시 띄운다. 설치한 버전을 그대로
쓰려면 `RCM_CLIENT_VERSION=installed` 를 두거나 `rcm worker --no-follow` 로
띄운다([remote workers](operating.md#remote-workers)). 아무 세션에서 `rcm machines` 를 치면
머신마다 찾은 도구 버전과 돌릴 수 있는 프리셋 수, 나머지는 왜 안 되는지(`18 fvm missing`)가 나온다.

워커는 Rust 로 만든 실험 단계의 워커 `rcmw` 로도 돌릴 수 있다(`worker.toml` 에
`implementation = "rust"`): [Rust 워커](operating.md#the-rust-worker-experimental).

어떤 작업을 가져가는지는 프리셋이 정한다. 풀에 묶인 프리셋은 그 풀에서만 돌고,
`placement = "any-capable"` 인 프리셋은 도구를 갖춘 아무 머신에서 돈다
([Which machine runs a job](configuration.md#which-machine-runs-a-job)). 배치를 적지 않은
프리셋은 머신 절의 「다른 컴퓨터에도 보내기」를 켜기 전에는 제 풀에서만 돌고, 켜면 증명된
컴퓨터도 받는다([자세히](configuration.md#presets-with-no-placement-written)). 대기 이유 두 가지가
새로 생겼다. 둘 다 코드가 아니라 머신 이야기다.

- **`no capable machine — mbp: fvm missing · mac2-worker: down`**(웹: `실행 가능한 머신 없음`) — 지금
  이 프리셋을 돌릴 수 있는 머신이 없다. 머신마다 이유를 단다. 제출할 때 `rcm run` 도 같은 줄을
  찍었다. 작업은 ETA 없이 큐에 남아 있다가 머신이 고쳐지면 스스로 시작한다. 도구를 깔면 워커가
  `probe_interval_seconds`(10분) 안에 다시 보고한다. 바로 보고하게 하려면 워커를 재시작한다.
- **`check failed — mbp: sim-check failed #3620`**(웹: `머신 점검 실패`) — 이 프리셋에는 점검(머신이
  제대로 도는지 증명하는 프로젝트 스크립트)이 필요한데, 그 머신의 환경이 바뀐 뒤 점검이 실패했다.
  `rcm machines --machine mbp` 가 무엇이 바뀌었는지(`xcode 26.5 → 27.2`), `rcm logs 3620` 이
  점검이 왜 실패했는지 보여 준다. 머신을 고친 뒤 `rcm recheck mbp sim-check`(관리자)를 치거나 웹
  화면 머신 표의 **다시 점검**을 누른다. 머신 이름은 워커 토큰 이름이고, 빌드 머신 자신의 레인은
  `@local` 이다. `check pending`(웹: `점검 중`)은 점검이
  지금 도는 중이라는 뜻이다. 기다리면 된다.

**도구가 메인의 버전과 같은가?** 웹 화면의 머신 표는 그 머신이 받을 수 있는 프리셋이 요구하는
도구의 값 옆에 작은 태그를 붙인다. `일치`(메인과 같다), `불일치`(마우스를 올리면 두 값이 보인다),
`견주지 못함`(올리면 까닭이 보인다: 메인에 자기 값이 없거나, 그 머신에서 도구가 실패했다) 셋이다.
도구가 없으면 지금처럼 `없음` 만 남고 태그는 없다. 그 머신의 어느 프리셋도 요구하지 않는 도구에도
태그가 없다. 그 머신에서 `rcm doctor --role worker --json` 을 치면 다른 것은 `to_install` 에,
견주지 못한 것은 `versions_unknown` 에 나온다. 둘 다 종료 코드를 바꾸지 않는다. 규칙은
[Matching the coordinator's versions](configuration.md#matching-the-coordinators-versions) 에 있다.

## 12. 그다음

- 팀에 진짜 필요한 프리셋을 쓴다: [Configuration](configuration.md). 프로젝트의 프리셋은
  `server.toml` 이 `include` 로 들이는 따로 된 파일에 둘 수 있다
  ([presets in their own file](configuration.md#presets-in-their-own-file-include)).
- 재시작 없이 프리셋을 바꾼다: 파일을 고치고 `rcm reload --dry-run` 으로 어느 프리셋의 어느 키가
  바뀔지 본 다음(이름만, 값은 안 나온다) `rcm reload` 로 적용한다
  ([change a preset without a restart](operating.md#change-a-preset-without-a-restart)).
- 작업을 둘씩 돌린다. `[server] lanes = 2` 로 두면 레인 2 는 머신에 CPU 여유가 있을 때만 작업으므로
  올려 봐도 안전하다. 큐가 `부하로 대기` 라고 하면 머신이 꽉 찼다는 뜻이다:
  [Parallel lanes](configuration.md#parallel-lanes-without-overloading-the-machine).
- 스크립트가 단계 마커를 찍게 한다. 그래야 큐가 「도는 중」 대신 진행을 보여 준다. 긴 단계
  안에서는 `::rcm::progress::<done>/<total>::<unit>::<state>` 가 막대를 그린다
  ([단계 안의 진행](configuration.md#progress-inside-a-step)).
- CI 스크립트에서 `rcm run` 을 감싸고 종료 코드로 분기한다. `examples/session/ci-gate.sh` 가
  동작하는 예시다.
- 재부팅을 넘겨 서버를 살려 두고, 네트워크에 열기 전에 보안 항목을 읽는다:
  [빌드 머신 운영](operating.md).
