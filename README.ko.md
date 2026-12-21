<h1 align="center">remote_ci_monitor</h1>

<p align="center">
  <b>팀에 이미 있는 빌드 머신을 CI 큐로 만듭니다.</b><br>
  노트북에서 작업 트리를 보내고 큐를 지켜보다가 종료 코드로 결과를 받습니다.
</p>

<p align="center">
  <a href="https://github.com/monocsp/remote_ci_monitor/releases/latest"><img alt="최신 릴리스" src="https://img.shields.io/github/v/release/monocsp/remote_ci_monitor?sort=semver"></a>
  <img alt="Python 3.11.4+" src="https://img.shields.io/badge/python-3.11.4%2B-blue">
  <img alt="런타임 의존성 없음" src="https://img.shields.io/badge/runtime%20deps-0-success">
  <a href="LICENSE"><img alt="MIT 라이선스" src="https://img.shields.io/github/license/monocsp/remote_ci_monitor"></a>
</p>

<p align="center">
  <a href="#설치">설치</a> ·
  <a href="#5분-만에-써-보기">5분 만에 써 보기</a> ·
  <a href="#팀에서-쓰도록-설정하기">팀 설정</a> ·
  <a href="#자주-쓰는-명령">명령</a> ·
  <a href="#문제-해결">문제 해결</a> ·
  <a href="#문서">문서</a><br>
  <a href="README.md">English</a> · <b>한국어</b>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/ui/hero-queue.png" alt="웹 큐 화면. 도는 작업 하나와 그 단계, 예상 종료 시각이 붙은 대기 작업 하나, 그 위에 빌드 머신의 부하가 나옵니다" width="820">
</p>

## 왜 rcm 인가

여러 사람이 빌드 머신 한 대를 나눠 쓰면 사람이 직접 순서를 맞추게 됩니다. 지금 누가 무엇을
돌리는지, 멈춘 것인지 그저 느린 것인지, 통과했는지를 그때마다 알아봐야 합니다. `rcm` 은 명령
하나와 웹 화면 하나로 여기에 답합니다.

- **지금 디스크에 있는 파일을 시험합니다.** `rcm run` 은 커밋하지 않은 변경까지 포함해 작업 트리를
  보냅니다. 커밋도 push 도 필요 없습니다.
- **결과는 종료 코드 하나로 나옵니다.** 스크립트는 통과하면 0, 실패하면 1 을 받습니다. rcm 이 결과를
  알 수 없을 때는 추측하지 않고 *모름*(3)이라고 답합니다.
- **큐에 끝나는 시각이 나옵니다.** 무엇이 돌고 무엇이 기다리는지, 언제 끝날 예정인지 모두가 볼 수
  있습니다.
- **따로 띄울 것이 없습니다.** 의존성이 없는 Python 패키지 하나가 서버이자 클라이언트입니다. GitHub,
  Docker, 데이터베이스 서버가 없어도 됩니다.
- **필요할 때 머신을 늘립니다.** 두 번째 머신을 붙이면 같은 큐에서 작업을 가져갑니다.

빌드 머신은 macOS, Linux, Windows 11 에서 돕니다. Windows 11 컴퓨터는 작업을 보내고, 워커로 작업을 돌리고,
메인이 될 수도 있습니다([Windows 에 바로](docs/usage.ko.md#windows)). 워커로만 붙을 때는
[WSL 안에](docs/usage.ko.md#windows-wsl) 깔 수도 있습니다.

Status: **v1.0.1**. 바뀐 내용은 [변경 이력](CHANGELOG.md)에 있습니다.

## 동작 방식

```mermaid
flowchart LR
  subgraph M["빌드 머신: rcm serve"]
    Q["큐"] --> L["레인: 프리셋을 실행"]
  end
  A["내 노트북: rcm run test"] -- 작업 트리 --> Q
  B["팀 동료: rcm run test"] -- 작업 트리 --> Q
  P["브라우저"] -. 지켜봄 .-> Q
  W["추가 머신: rcm worker"] -- 작업을 가져감 --> Q
```

1. 빌드 머신에서 `rcm serve` 를 실행합니다. 설정 파일에는 서버가 실행해도 되는 명령이 이름과 함께
   적혀 있습니다. 이런 명령을 **프리셋**이라고 부릅니다.
2. 프로젝트 폴더에서 `rcm run <프리셋>` 을 실행합니다. rcm 은 서버에 아직 없는 파일만 올리고 큐에
   **작업**을 하나 넣습니다.
3. 비어 있는 **레인**이 올라온 파일로 프리셋을 실행합니다. 레인 하나는 한 번에 작업 하나만 돌립니다.
   폴더는 작업마다 따로 씁니다.
4. 진행 단계가 그때그때 보입니다. 작업이 끝나면 결과를 종료 코드로 받습니다.

### 그림으로 보는 구조

`rcm serve` 를 실행한 컴퓨터 한 대가 **메인**입니다. 메인은 큐를 SQLite 에 저장하고 웹 화면을
보여 주며 같은 망에 자기를 알립니다. 노트북은 메인에 작업을 보내고, 메인과 짝지은 워커는 메인에서
작업을 가져갑니다. 워커는 macOS, Linux, WSL, Windows 에서 돌며 Python 판(`rcm worker`)과 Rust 판(`rcmw`)이
있습니다.

![메인 컴퓨터가 rcm serve 로 HTTP API, 웹 화면, SQLite 저장소, mDNS 알림을 맡습니다. 노트북과 브라우저가 메인에 연결하고, 짝지은 워커가 메인에서 작업을 가져갑니다](https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/architecture/overview.png)

같은 프리셋이 같은 소스로 이미 통과했으면 작업은 큐에 들어가지 않습니다. 그렇지 않으면 메인이 어느
컴퓨터가 먼저 끝낼지 정하고, 그 컴퓨터가 작업을 가져가 실행합니다.

![작업은 rcm run 에서 시작해 업로드, 재사용 확인, 큐, 배치, 레인이나 워커의 가져가기, 실행을 거쳐 종료 코드 0, 1, 3 으로 끝납니다](https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/architecture/job-life.png)

새 컴퓨터는 한 줄 설치를 실행하고 메인의 웹 화면에 코드를 입력하면 합류합니다. 짝지은 워커는
나중에 같은 화면에서 메인이 될 수 있습니다. 그러면 옛 메인은 워커가 됩니다.

![새 컴퓨터가 설치하고 같은 망에서 메인을 찾아 코드로 짝을 짓습니다. 메인으로 바꾸기를 누르면 데이터가 새 메인으로 옮겨 가고, 옛 메인은 워커가 되며, 다른 기기는 새 주소를 따라갑니다](https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/architecture/handover.png)

그림은 코드로 그립니다. 다시 그리는 법은 [Diagrams](docs/documentation.md#diagrams)에 있습니다.

## 설치

빌드 머신과 작업을 보낼 모든 컴퓨터에 같은 패키지를 설치합니다. Python **3.11.4 이상**과 git 이
필요합니다.

```sh
pipx install git+https://github.com/monocsp/remote_ci_monitor
rcm version
```

메인에 합류하는 컴퓨터에서 [한 줄 설치](docs/usage.ko.md#한-줄-설치-macos--linux)를 쓰면 관리자 암호를 한 번 묻고, 그 컴퓨터의 SSH 서버가 꺼져 있으면 키로만 접속을 받도록 켭니다. 그래서 메인에서 `ssh rcm-<이름>` 으로 그 컴퓨터에 들어갈 수 있습니다.

<details>
<summary><code>pipx</code> 가 없거나 <code>rcm: command not found</code> 가 나올 때</summary>

- macOS: `brew install pipx && pipx ensurepath`
- Ubuntu 24.04 이상(WSL 포함): `sudo apt install pipx && pipx ensurepath`
- Windows 11: [Windows 절](docs/usage.ko.md#windows)을 따라 하십시오. 아래의 5분 체험은 macOS 와 Linux
  명령으로 적었습니다. Windows 에서는 설치기가 이 컴퓨터를 메인이나 워커로 설정합니다.

그다음 새 셸을 여십시오. 설치한 직후에 `rcm: command not found` 가 나올 때도 해결 방법은 같습니다.
`pipx ensurepath` 를 실행하고 새 셸을 여십시오.

시스템의 Python 이 3.11.4 보다 낮으면(Debian 12, Ubuntu 22.04) [uv](https://docs.astral.sh/uv/)를
설치하십시오. uv 는 Python 을 직접 받아 옵니다.
`uv tool install --python 3.12 git+https://github.com/monocsp/remote_ci_monitor` 를 실행하면 됩니다.

</details>

## 5분 만에 써 보기

먼저 컴퓨터 한 대에서 써 보십시오. 터미널 두 개로 5분이면 됩니다. Ctrl-C 로 멈추면 뒤에서 계속 도는
프로그램은 남지 않습니다.

> [!WARNING]
> **이 컴퓨터에서 rcm 이 이미 서비스로 돌고 있다면 아래 명령을 실행하지 마십시오.**
> 아래 명령은 그 서비스와 같은 설정 파일과 데이터베이스를 씁니다. 대신
> [도는 설치 옆의 시험 설치](docs/usage.ko.md#도는-설치-옆의-시험-설치)를 따르십시오.

**터미널 1: 서버**

```sh
rcm init server            # ~/.config/rcm/server.toml 을 씁니다
rcm token add laptop       # 토큰을 한 번만 보여 줍니다. 복사해 두십시오
rcm serve                  # http://127.0.0.1:8787 · Ctrl-C 로 멈춥니다
```

**터미널 2: 작업 보내기**

```sh
mkdir -p ~/rcm-try && cd ~/rcm-try                # rcm run 은 지금 있는 폴더를 올립니다
rcm init client --server http://127.0.0.1:8787    # ~/.config/rcm/client.toml 을 씁니다
export RCM_TOKEN=<터미널 1 에서 받은 토큰>
rcm check                                         # FAIL 이 없으면 됩니다
rcm run ok                                        # 첫 작업
rcm top                                           # 터미널에서 보는 큐
```

`ok` 는 설정 파일에 처음부터 들어 있는 무해한 프리셋입니다. `rcm run` 은 진행 상황과 결과를
차례로 보여 주고 종료 코드 0 으로 끝납니다.

```text
submitted job #1 · http://127.0.0.1:8787/#/jobs/1
#1 succeeded
```

마지막으로 결과 전체를 스크립트가 읽을 수 있는 JSON 한 줄로 출력합니다. 이제
<http://127.0.0.1:8787> 을 열면 브라우저에서도 같은 작업이 보입니다. 화면은 기본이 한국어이고 위쪽의
**EN** 을 누르면 영어로 바뀝니다. 다음에는 [내 프리셋을 만들거나](#내-프리셋-만들기)
[팀에서 쓰도록 설정](#팀에서-쓰도록-설정하기)해 보십시오.

## 팀에서 쓰도록 설정하기

`rcm setup` 은 머신의 역할에 맞는 설정 파일을 씁니다. `client` 가 아닌 역할이면 서비스 파일도 씁니다.
프로그램을 스스로 띄우지는 않습니다. 대신 직접 실행할 명령을 출력합니다.

> [!NOTE]
> 「5분 만에 써 보기」를 해 본 컴퓨터라면 그때 띄운 `rcm serve` 를 멈추고 새 터미널을 연 다음,
> `rcm setup` 줄에 `--force config` 를 덧붙이십시오. 이 옵션은 써 볼 때 만든 설정 파일을
> 덮어쓰므로 직접 만든 프리셋은 먼저 복사해 두십시오. 빌드 머신에서는 `--reuse-data-dir` 도 덧붙이십시오.

**1. 빌드 머신.** 큐를 맡고 작업을 돌립니다.

```sh
rcm setup --role coordinator-worker --bind 0.0.0.0 --yes
```

`next —` 아래에 출력된 줄을 실행하십시오. 그 줄이 서비스를 설치하고 띄웁니다. `--bind 0.0.0.0` 을
주면 다른 컴퓨터가 접속할 수 있습니다. 그러면 그 네트워크의 누구나 큐를 읽을 수 있습니다.
Tailscale 을 쓴다면 그 대신 이 머신의 Tailscale 주소를 주십시오. 아래 명령의 `127.0.0.1` 도 그 주소로
바꿉니다.

**2. 각자의 노트북.** `rcm pair` 로 연결하면 토큰이 함께 넘어가므로 아무도 토큰을 복사하지 않습니다.

```sh
# 빌드 머신에서: 관리자 토큰을 만든 다음 한 번만 쓰는 코드를 받습니다
export RCM_TOKEN=$(rcm token add ops --admin)
rcm pair --client --server http://127.0.0.1:8787

# 노트북에서: 위 명령이 출력한 줄을 실행하고 코드를 물으면 입력합니다
rcm setup --role client --pair --server <출력된 URL>
rcm check
```

**3. 한 대로 부족할 때 더하는 빌드 머신.** 같은 큐에 붙습니다.

```sh
# 빌드 머신에서: 관리자 토큰이 있는 그 터미널에서 실행합니다
rcm pair --worker --server http://127.0.0.1:8787

# 새 머신에서: 코드를 입력한 다음 `next —` 아래의 줄을 실행합니다
rcm setup --role worker --pair --lanes 1 --server <출력된 URL>
```

| 역할 | 그 머신이 하는 일 |
|---|---|
| `client` | 작업을 보내고 결과를 읽습니다 |
| `worker` | 다른 머신의 큐에서 작업을 받아 돌립니다 |
| `coordinator-worker` | 큐를 맡고 작업도 돌립니다 |
| `coordinator` | 큐만 맡고 직접 돌리는 작업은 없습니다 |

각 단계의 설명과 되돌리는 방법은
[처음 설정](docs/usage.ko.md#처음-설정-역할을-고르고-설정한다)에 있습니다. `rcm doctor` 는 그 머신이
무엇을 빌드할 수 있고 무엇이 빠져 있는지 알려 줍니다.

## 자주 쓰는 명령

프로젝트 폴더에서 실행하십시오. `test` 자리에는 프리셋 이름을, `12` 자리에는 작업 번호를 넣습니다.

| 하려는 일 | 명령 |
|---|---|
| 실행할 수 있는 프리셋 보기 | `rcm presets` |
| 보내지 않고 얼마나 걸릴지 알아보기 | `rcm eta test` |
| 실행하고 결과를 기다리기 | `rcm run test` |
| 입력값 주기 | `rcm run test -f scope=fast` |
| 보내 놓고 기다리지 않기 | `rcm run test --no-wait` |
| 보내 놓은 작업을 다시 기다리기 | `rcm wait --job 12` |
| 큐 전체를 지켜보기 | `rcm top --watch 5` |
| 내 작업 목록 보기 | `rcm jobs --mine` |
| 로그 읽기 | `rcm logs 12`(도는 중이면 `--follow`) |
| 작업 멈추기 | `rcm cancel 12` |
| 작업이 만든 파일 받기 | `rcm run test --fetch-artifacts`(프리셋의 [`artifacts`](docs/configuration.md#getting-files-back-out-of-a-job)에 그 파일이 적혀 있어야 합니다) |
| 오늘 나중에 실행하기 | `rcm run test --at 23:00` 또는 `--in 90m` |

- **Ctrl-C 를 눌러도 작업은 멈추지 않습니다.** 기다리는 것만 그만둡니다. `rcm wait --job 12` 로 다시
  이어서 기다릴 수 있습니다.
- **올라가는 파일**은 git 이 추적하는 파일과, 새로 만든 파일 가운데 무시 대상이 아닌 것입니다. 더
  빼고 싶으면 `.rcmignore` 에 패턴을 추가하십시오. 빌드 머신에 생기는 사본에는 `.git` 이 없습니다.
- **두 사람이 같은 파일을 같은 프리셋과 입력으로 보내면** 작업을 두 번 돌리지 않습니다. 첫 작업이
  기다리거나 도는 동안에는 두 번째 사람이 그 작업에 합류합니다.

모든 명령과 옵션은 [명령 안내](docs/commands.ko.md)에 있습니다.

## 내 프리셋 만들기

프리셋은 서버가 실행해도 되는 명령입니다. 빌드 머신의 `~/.config/rcm/server.toml` 에 하나
추가하십시오.

```toml
[[presets]]
name = "test"
argv = ["bash", "scripts/ci.sh"]   # 올라온 폴더의 맨 위에서 실행됩니다
timeout_seconds = 1200             # 20분이 지나면 멈춥니다
expected_seconds = 300             # 첫 예상 시간. 실제로 돌고 나면 그 기록으로 바뀝니다

[[presets.inputs]]                 # 선택 사항: rcm run test -f scope=fast
name = "scope"
type = "choice"
choices = ["full", "fast"]
default = "full"
```

그다음 `rcm serve` 를 멈추고 다시 시작하십시오. 도는 작업이 있으면 다시 시작하지 말고 `rcm reload` 를
실행하십시오. 다시 시작하면 그 머신에서 돌던 작업을 잃기 때문입니다. `rcm reload` 에는 관리자 토큰이
필요합니다. 관리자 토큰은 빌드 머신에서 `rcm token add ops --admin` 으로 만듭니다.

스크립트는 프로젝트 안에 저장하십시오. 이 예에서는 `scripts/ci.sh` 입니다. 평소에 쓰는 것과 같은
스크립트이고 입력값은 환경 변수로 읽습니다. 스크립트가 `::rcm::` 으로 시작하는 줄(마커)을 출력하면
지켜보는 사람에게 진행 단계가 보입니다.

```sh
#!/usr/bin/env bash
set -e
echo "::rcm::steps::2"             # 전체 단계 수
echo "::rcm::step::lint"           # 단계 하나를 시작합니다
make lint
echo "::rcm::step::unit tests"
make test SCOPE="$RCM_INPUT_SCOPE" # 이름이 scope 인 입력값
echo "::rcm::summary::all green"   # 결과 옆에 보이는 한 줄
```

작업이 도는 동안 `rcm run test` 에 그 단계가 나옵니다.

```text
#2 running · step 2/2 unit tests · elapsed 2s · eta 07:42
#2 succeeded · all green
```

push 한 브랜치로 배포하기, 돌려받을 파일, 우선순위, 알림을 비롯해 프리셋으로 할 수 있는 나머지 일은
모두 [설정 문서](docs/configuration.md)에 있습니다.

## 웹 화면

브라우저에서 `http://<빌드머신>:8787` 을 여십시오. 휴대폰에서도 열립니다. 설치할 것은 없습니다. 화면은
기본이 한국어이고 위쪽의 **EN** 을 누르면 영어로 바뀝니다. 고른 언어는 브라우저가 기억합니다.

- **큐**: 도는 작업과 기다리는 작업, 그 단계와 끝나는 시각, 작업이 나아가지 않는 이유가 나옵니다.
- **내 작업**: **토큰 넣기**를 눌러 자기 토큰을 붙여 넣으면 자기 작업의 로그를 보고 작업을 취소할 수
  있습니다.
- **확인이 필요한 작업**: 누군가 조치해야 하는 것만 심각한 순서로 나옵니다.
- **호스트**: 머신마다 CPU, 메모리, 디스크, GPU 상태를 보여 줍니다.
- **근처 기기**: 연결된 기기를 보고 삭제하며, 브라우저에서 새 머신을 연결합니다. 관리자 토큰을 넣으면
  나타납니다.

서버와 연결이 끊기면 화면은 그 사실을 알리고 숫자가 지난 값이라고 표시합니다. 다른 컴퓨터에서 화면이
열리지 않으면 [문제 해결](#문제-해결)을 보십시오. 화면마다 그림과 함께 설명한 글은
[웹 화면](docs/usage.ko.md#10-웹-화면)에 있습니다. 프로젝트의 앱 스토어 출시 작업도
[스토어 탭](docs/usage.ko.md#스토어-탭-프로젝트-연결)에서 할 수 있습니다.

## 종료 코드

`rcm run` 과 `rcm wait` 은 작업의 결과를 종료 코드로 냅니다. 스크립트는 그 값을 보고 다음 일을
정하면 됩니다.

| 코드 | 뜻 | 할 일 |
|---|---|---|
| 0 | 통과 | — |
| 1 | 실패 | `rcm logs 12` |
| 2 | 취소됨, 제한 시간을 넘김, 또는 처음부터 받아들여지지 않음 | 메시지를 읽습니다 |
| 3 | **모름**: rcm 이 연결을 잃었거나 기다리기를 그만둠 | 실패가 아닙니다. `rcm jobs` 로 확인합니다 |

```sh
rcm run test
case $? in
  0) echo "safe to merge" ;;
  1) echo "tests failed"; exit 1 ;;
  *) echo "no verdict — look before you retry"; exit 1 ;;
esac
```

따로 요청할 때만 나오는 코드가 둘 더 있습니다. `rcm run --fetch-artifacts` 는 작업이 통과했는데 파일이
다 도착하지 않았을 때 5 로 끝납니다. `rcm wait --return-on-action` 은 작업에 사람의 손이 필요할 때 4 로
끝납니다. 정확한 규칙은 [종료 코드](docs/commands.ko.md#종료-코드)에 있습니다.
[`ci-gate.sh`](examples/session/ci-gate.sh)는 완성된 래퍼 스크립트입니다.

## 문제 해결

`rcm check` 부터 실행하십시오. 연결을 하나씩 차례로 시험하고 어디가 끊겼는지 알려 줍니다.

| 보이는 것 | 이유와 할 일 |
|---|---|
| `rcm check` 의 `FAIL  token` | 이 컴퓨터에 유효한 토큰이 없습니다. `rcm pair` 로 연결하거나([2단계](#팀에서-쓰도록-설정하기)) `RCM_TOKEN` 을 설정하십시오. |
| `cannot reach http://…` | 서버가 꺼져 있거나 자기 머신 안에서만 접속을 받습니다. `server.toml` 에 `bind = "0.0.0.0"` 을 설정하고 서버를 다시 시작하십시오. macOS 에서는 방화벽에서 Python 을 허용하십시오. |
| `rcm pair` 의 `this server listens on 127.0.0.1 only` | 원인은 바로 위와 같습니다. 다른 컴퓨터가 아직 서버에 접속할 수 없습니다. `bind` 를 먼저 설정하십시오. |
| `rcm check` 의 `FAIL  storage` | 빌드 머신의 디스크 공간이 모자라는데 rcm 이 스스로 충분히 비우지 못했습니다. 이유는 그 행에 나옵니다. |
| `several rcm servers on this network` | 서버 하나를 골라 그 주소를 `~/.config/rcm/client.toml` 에 `server = "http://…"` 로 적으십시오. |
| 작업이 `no capable machine` 으로 기다림 | 그 프리셋을 돌릴 수 있는 머신이 없습니다. 도구가 없거나 점검에 실패한 것입니다. 어느 쪽인지는 `rcm machines` 가 알려 줍니다. |
| rcm 이 스크립트를 실행할 때만 도구를 못 찾음 | 서비스는 짧은 `PATH` 로 시작합니다. 프리셋의 [`[presets.env]`](docs/configuration.md#required-tools)에 `PATH` 를 설정하십시오. |
| 종료 코드 3 | rcm 이 연결을 잃었습니다. 작업은 아직 돌고 있을 수도 있습니다. `rcm jobs` 로 확인한 다음 `rcm wait --job 12` 를 실행하십시오. |

## 보안

- **토큰은 빌드 머신의 로그인 정보처럼 다루십시오.** 서버는 등록된 프리셋만 실행하지만 프리셋은 대개
  보낸 폴더에 든 스크립트를 실행합니다. 그래서 토큰이 있는 사람은 누구든 빌드 머신에서 코드를 실행할
  수 있습니다. 그 머신을 맡길 만큼 믿는 사람에게만 토큰을 주십시오. rcm 은 sudo 권한이 없는 별도의 OS
  사용자로 실행하십시오.
- **토큰을 폐기하려면** 빌드 머신에서 `rcm token revoke laptop` 을 실행하십시오. 서버는 토큰의 해시만
  저장합니다.
- **읽기는 기본으로 열려 있습니다.** 포트에 접속할 수 있는 사람은 누구나 큐(이름, 브랜치, 입력값,
  한 줄 요약)와 `--keep` 으로 보낸 작업의 파일을 볼 수 있습니다. 작업의 로그를 보려면 그 작업을
  보냈거나 그 작업에 합류한 사람의 토큰, 또는 관리자 토큰이 필요합니다.
- **TLS 는 없습니다.** 서버는 설정을 바꾸기 전까지 `127.0.0.1` 에서만 접속을 받습니다. 머신 사이에는
  Tailscale 이나 TLS 프록시를 쓰고 공개 인터넷에는 열지 마십시오. TLS 뒤에 둔 서버에서
  `read_auth = "basic"` 을 설정하면 읽을 때도 토큰이 필요합니다.
- **비밀 값은 빌드 머신의 파일에 두십시오.** 보내는 폴더에는 절대 넣지 마십시오.

전체 목록은 [보안 문서](docs/operating.md#security-notes)에 있습니다.

## 문서

| 하려는 일 | 읽을 문서 |
|---|---|
| 화면 그림을 보며 한 단계씩 따라 하기 | [사용법 가이드](docs/usage.ko.md) |
| 명령, 옵션, 종료 코드 찾아보기 | [명령 안내](docs/commands.ko.md) |
| 프리셋을 쓰고 설정 바꾸기 | [설정 문서](docs/configuration.md) |
| 서비스로 돌리기, 업그레이드, 백업, Docker 사용 | [빌드 머신 운영](docs/operating.md) |
| 앱의 스토어 출시 연결하기 | [릴리스 계약](docs/release-contract.md) |
| 바뀐 내용 보기 | [변경 이력](CHANGELOG.md) |

## 기여하기

버그 제보와 PR 을 환영합니다. `dev` 에서 브랜치를 만들고 `dev` 로 PR 을 보내십시오. 돌려야 할 검사와
프로젝트 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md)에 있습니다.

## 라이선스

[MIT](LICENSE)
