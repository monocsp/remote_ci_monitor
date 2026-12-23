# 명령 안내

`rcm` 명령 전부와 옵션, 그리고 종료 코드의 정확한 규칙이다. 처음이면
[README](../README.ko.md)를, 화면 그림과 함께 따라 하려면 [사용법 가이드](usage.ko.md)를 읽는다.
`rcm <명령> --help` 는 설치된 판의 옵션을 찍는다.

영어판: [Command reference](commands.md).

**차례** — [명령](#명령) · [머신을 설정하고 돌리기](#머신을-설정하고-돌리기) ·
[종료 코드](#종료-코드) · [클라이언트를 최신으로](#클라이언트를-최신으로)

## 명령

| 명령 | 무엇을 보여 주나 |
|---|---|
| `rcm run PRESET [-f k=v] [--source tree\|git_ref] [--ref REF] [--priority P] [--pool NAME] [--machine ID] [--no-cache] [--by LABEL] [--link URL [--link-label TEXT]] [--no-join] [--no-reuse] [--no-supersede] [--keep] [--at TIME \| --in DURATION] [--no-wait] [--exclude PATTERN] [--dir DIR] [--fetch-artifacts [--output DIR] [--force] [--dry-run]] [--timeout S] [--poll]` | 스냅샷 → 제출(같은 작업이 이미 돌면 합류) → 업로드(캐시가 켜져 있으면 바뀐 파일만) → 대기. `--ref` 는 `git_ref` 프리셋용이다. 스냅샷 없이 서버가 ref 를 받아 온다. `--priority low\|normal\|high`, `--no-cache` 는 전체 tarball, `--link` 는 웹 화면의 작업 이름 옆에 http(s) 페이지(예: 그 PR) 링크를 단다([작업 링크](configuration.md#linking-a-job-to-a-page)), `--no-join` 은 절대 합류하지 않기, `--no-reuse` 는 7일 안에 같은 것이 통과했어도 이번엔 돌리기(기본은 이미 통과한 트리 업로드를 그 결과로 답하고 `reused job #N` 한 줄을 찍는다. [재사용](configuration.md#answering-from-a-job-that-already-passed)), `--no-supersede` 는 프리셋이 치우는 같은 브랜치의 내 옛 작업을 이번엔 남겨 두기([옛 작업 치우기](configuration.md#superseding-older-jobs-of-the-same-branch)), `--keep` 은 작업의 결과 파일을 [보관함](configuration.md#keeping-a-jobs-files-the-shelf)에 넣고 같은 네트워크의 브라우저가 여는 링크를 찍기, `--at 15:00` · `--in 90m` 은 지금 대신 시각을 서버에 넘기고 작업은 `scheduled` 로 기다리기([나중에 돌리기](configuration.md#running-a-job-later---at-and---in)), `--no-wait` 는 큐에 들어가자마자 순번과 ETA 를 찍고 돌아오기, `--exclude` 는 `.rcmignore` 패턴 하나 추가, `--dir` 은 다른 디렉터리 스냅샷, `--fetch-artifacts` 는 작업이 만든 파일을 보낸 폴더로 다시 가져오기(`--output DIR` 이면 그 폴더로. `--force` 는 내가 고친 파일도 덮어쓰고 `--dry-run` 은 무엇이 바뀔지만 보인다. `git_ref` 작업에는 `--output` 이 있어야 하고 `--no-wait` 과는 함께 쓰지 못한다. [파일을 돌려받기](usage.ko.md#8-파일을-돌려받기)), `--source` 는 업로드와 ref 를 다 받는 프리셋에서 하나를 고르기(`--ref` 만 주면 `git_ref` 다), `--machine ID` 는 잡을 한 머신에 고정(점검 프리셋은 아무 토큰, 그 밖은 관리자) |
| `rcm wait --job N [--timeout S] [--poll] [--return-on-action] [--notify]` | 이벤트 스트림으로 따라간다. 스트림이 막히면 2초 폴링. `--return-on-action` 은 작업에 사람의 손이 필요해지면 종료 코드 4 로 돌아오고, `--notify` 는 기다림이 끝날 때 데스크톱 알림을 띄운다 |
| `rcm eta PRESET [-f k=v] [--priority P] [--pool NAME] [--json]` / `rcm eta --job N` | 대기 순번 · 앞 작업 수 · 대기 시간 · 예상 소요 · 끝나는 시각 · 그 추정의 confidence. 이미 도는 작업은 대기 대신 상태와 경과 |
| `rcm top [--watch N] [--json]` | 한 화면: 이유와 ETA 가 붙은 큐 · 최근 결과 · 중앙값 · 호스트 부하(CPU · 메모리 · 디스크 · GPU · top 프로세스) |
| `rcm jobs [--mine] [--state S] [--pool NAME] [--ref REF] [--json]` | 대기 · 실행 · 최근 작업. `--mine` 은 토큰이 필요하고 합류한 작업도 포함한다. `RCM_LABEL` 이 있으면 `--mine` 은 이 세션의 작업만 보인다: 요청자나 합류자의 라벨이 그 이름이거나, 이 머신의 상태 파일이 그 세션이 냈거나 합류했다고 적은 작업이다. 브랜치나 ref 는 자르지 않고 다 찍는다(`rcm top` 은 여전히 32자에서 자른다) |
| `rcm logs N [--follow]` | 작업 로그(내 작업 · 내가 합류한 작업, 관리자 토큰이면 아무 작업). stdout 에는 작업의 로그 바이트만 나오고, 끝난 작업이면 4 MiB 를 넘어도 끝까지 읽은 로그 전체가 나온다. `server = "auto"` 의 `server: found … on this network` 줄 같은 나머지는 stderr 로 간다 |
| `rcm artifacts N [--fetch --output DIR] [--force] [--dry-run] [--resume]` | 작업이 만든 파일을 보고, 받는다. `rcm run --fetch-artifacts` 는 제출한 트리로 한 번에 가져온다 |
| `rcm keep N [--json]` | 묶음이 남아 있는 작업을 [보관함](configuration.md#keeping-a-jobs-files-the-shelf)에 넣고 링크를 찍는다(도는 작업은 끝나면 들어간다) |
| `rcm shelf [--state active\|stale\|all] [--preset P] [--json]` · `rcm shelf get N\|URL --output DIR` · `rcm shelf rm N` | 보관함 목록과 각 항목이 정리 대기로 넘어가는 날. `get` 은 보관한 파일을 어느 컴퓨터에서든 토큰 없이 다시 받는다(`--latest PRESET [--branch B]`, `--file PATH`). `rm` 은 그 자리에서 지운다(관리자) |
| `rcm check [--config PATH] [--preset NAME]… [--json]` | 서버, 이 컴퓨터의 토큰, 프리셋, 디스크가 준비됐는지 확인한다. `token` 행은 이 토큰으로 출시할 수 있는 저장소도 보인다. 행마다 `ok` · `warn` · `FAIL` 이고 `FAIL` 이 하나라도 있으면 종료 코드 1 이다. `--config server.toml` 이면 그 서버의 데이터 폴더도 본다. `--preset NAME`(여러 번)은 그 프리셋이 필요로 하는 것만 따진다. 다른 프리셋이나 레포에만 속한 `FAIL` 은 `warn` 으로 보이고 종료 코드의 규칙은 그대로다. `--json` 은 줄을 문서 하나로 찍는다([키](usage.ko.md#프리셋-하나만-json-으로)) |
| `rcm version [--json]` | 설치된 판과, 따라가는 서버의 판 |
| `rcm presets [--json \| --keys]` | 서버가 제공하는 프리셋과 입력. `--keys` 는 대신 이 rcm 이 받는 설정 키를 JSON 문서 하나로 찍는다(`keys_version` · `rcm_version` · `preset_keys` · `input_keys` · `input_types` · `needs_keys` · `retry_keys`). `--json` 과 함께 쓸 수 없다([자세히](#이-rcm-이-받는-키-rcm-presets---keys)) |
| `rcm discover [--json] [--timeout S]` | 이 네트워크의 rcm 서버들(mDNS). 발견으로 정해지면 `rcm check` 가 `(found on this network)` 를 붙인다 |
| `rcm machines [--json] [--machine ID] [--decisions [--days N]] [--repo-share NAME=on\|off]` | 잡을 돌리는 머신 전부: 호스트 · 풀 · 레인 · 환경 지문(`xcode 27.2 · flutter 3.47.8`) · 돌릴 수 있는 프리셋 수와 나머지의 사유. `--machine` 은 한 머신의 프리셋별 판정과 점검([머신](configuration.md#which-machine-runs-a-job)). `--decisions` 는 프리셋마다 `any-capable` 잡이 가장 빨리 끝날 머신으로 갔다면 어디로 갔을지를 센다. 기록만 하고 아무것도 옮기지 않는다(`--days` 1~45, 기본 14, [어디로 보냈을지](configuration.md#where-a-job-would-go-recorded-not-applied)). `--repo-share app=on`(또는 `off`)만 서버의 값을 바꾼다: 그 저장소의 코드를 다른 컴퓨터에도 보낼지의 스위치다(관리자 토큰, [배치를 적지 않은 프리셋](configuration.md#presets-with-no-placement-written)) |
| `rcm recheck MACHINE [CHECK…]` | 머신을 고친 뒤 그 머신의 점검 프리셋을 다시 건다(관리자) |
| `rcm cancel N [--any-requester]` · `rcm pause` · `rcm resume` | 취소(합류자는 합류만 취소된다) · 큐 일시정지·재개(관리자). `rcm cancel` 은 `rcm run` 이 저장해 둔 취소 토큰을 쓴다. `--cancel-token T` 나 `--submission-id ID` 로 다른 것을 고른다. `RCM_LABEL`(세션 이름, 받은 그대로 쓴다. 라벨이 120 글자를 넘는 제출은 서버가 거절한다)이 있으면 `rcm cancel N` 은 먼저 그 작업을 읽어, 이 세션의 작업이 아니면 아무것도 보내지 않고 종료 코드 2 로 끝난다. 이 머신의 상태 파일이 그 세션이 냈거나 합류했다고 적은 작업은 예외다. `--any-requester` 는 그 확인을 건너뛰고, `--cancel-token` 이나 `--submission-id` 로 비밀을 직접 주면 확인을 거치지 않는다. 확인 자체가 실패하면 아무것도 보내지 않는다: 서버가 거절하면(401 · 403 등 404 를 뺀 4xx) 종료 코드 2, 서버에 닿지 않거나 5xx 면 종료 코드 3 이다. 한 번 취소한 작업은 상태 파일에서 지워지므로 다시 보내려면 `--any-requester` 가 필요하다. 저장된 취소 토큰은 이 세션의 항목을 먼저 고른다. `RCM_LABEL` 이 없으면 아무것도 달라지지 않는다 |
| `rcm reload [--dry-run] [--json]` | 설정 파일과 `include` 파일 다시 읽기 — 프리셋·저장소만, 재시작 없이(관리자). `--dry-run` 은 바뀔 것의 이름만 보이고 아무것도 안 바꾼다 |
| `rcm gc [--dry-run] [--json] [--timeout S] [--config PATH]` | 서버의 디스크 공간을 지금 비운다(관리자). `--dry-run` 은 지울 것만 보인다. `--config server.toml` 을 함께 주면 서버가 돌지 않아도 된다 |
| `rcm bump N [--priority high]` | 대기 중인 작업의 우선순위 변경(관리자) |
| `rcm release-hold N [--reason TEXT] [--json]` | 그 머신을 확인한 뒤 `irreversible` 작업이 동시성 그룹에 남긴 홀드를 푼다(관리자). `--reason` 은 감사 기록에 남는다. 그 작업에 열린 홀드가 없으면 종료 코드 1 ([그룹이 잡혔을 때](operating.md#when-a-group-is-held-rcm-release-hold)) |
| `rcm release new [--repo R] [--ios X] [--android Y] [--yes\|-y] [--json]` · `list [--json]` · `delete N [--json]` · `open N [--json]` | 스토어 버전 드래프트(관리자). 버전 인자가 없으면 `new` 는 **이름만** 묻고 서버의 힌트를 기본값으로 준다 — 엔터는 힌트, `-` 는 그 스토어를 건너뛴다, `--yes` 는 둘 다 힌트로. `open` 은 버전 페이지의 주소를 찍는다 |
| `rcm release status [REPO\|--repo REPO] [--build-name X] [--json]` | 두 스토어의 심사 상태. 저장소의 `status` 역할을 돌리고 기다린 뒤 스토어마다 버전 · 빌드 · 상태 · 스토어의 원래 낱말을 찍는다(클라이언트 토큰) |
| `rcm release golive [REPO\|--repo REPO] --build-name X --platform ios\|android\|both --plan [--json]` · `… --confirm-build-number N [--at TIME \| --in DURATION]` | 승인된 빌드의 출시([출시하기](configuration.md#going-live-golive)). `--plan` 은 승인 여부와 승인된 빌드를 읽고 기다린다. 없으면 직접 친 승인 빌드 번호로 지금이나 정한 시각에 출시를 요청한다(관리자 토큰이나 그 저장소의 출시 권한을 받은 클라이언트 토큰). `--plan` 은 이 토큰으로 출시할 수 있는지도 알린다(`--json` 의 `can_release` 와 `can_release_why`). 옛 서버이거나 서버가 권한을 읽지 못했을 때는 둘 다 `null` 이고, 그때 plan 출력에는 이 일에 관한 줄이 붙지 않는다. 승인됐다고 저절로 출시되지 않는다 |

모든 추정에는 `confidence` 가 붙는다. `high`(실제 5회 이상의 중앙값) · `med`(그보다 적음) ·
`low`(프리셋이나 기본 추측) · `group wait`(동시성 그룹에 막힘) · `overdue`. 모르는 값은 `0` 이
아니라 `—` 로 찍힌다.

위 명령은 `rcm discover` 와 `rcm version` 을 빼면 모두 `--server URL` · `--token TOKEN` ·
`--client-config PATH` 도 받는다. 그 명령 한 번만 `RCM_SERVER` · `RCM_TOKEN` ·
`~/.config/rcm/client.toml` 대신 쓰인다. `--no-follow` 는 [서버의 판](#클라이언트를-최신으로) 대신
설치된 rcm 을 돌린다. 아래의 `rcm pair` 도 이 옵션을 받는다.

## 머신을 설정하고 돌리기

| 명령 | 하는 일 |
|---|---|
| `rcm setup --role ROLE [--yes\|-y]` | 설정 파일을 쓰고, `client` 가 아닌 역할이면 서비스 파일도 쓴 뒤 실행할 줄을 찍는다. 옵션은 모두 [머신 설정하기](operating.md#set-a-machine-up-rcm-setup)에 있다: `--bind` `--port` `--data-dir` `--reuse-data-dir` `--advertise` `--no-advertise`(코디네이터 역할), `--server` `--pair` `--knock`(워커와 클라이언트), `--pool` `--lanes`(워커), `--by`(클라이언트), `--label` `--service-file`(`client` 가 아닌 역할), `--config` `--force`(모든 역할) |
| `rcm doctor [--role ROLE] [--json] [--offline] [--server URL] [--config PATH] [--service-file PATH] [--shell-path]` | 이 머신이 무엇을 빌드하고 시험할 수 있는지, 먼저 무엇을 깔아야 하는지([rcm doctor](operating.md#check-a-machine-before-you-use-it-rcm-doctor)) |
| `rcm pair --worker\|--client [--pool P] [--name N] [--replace] [--ttl MINUTES] [--cancel]` | 코디네이터에서 관리자 토큰으로 짝짓기 창을 열고 한 번 쓰는 코드를 찍는다. `--replace` 는 그 이름의 출시 권한을 지우고 시작 전 출시 예약을 취소한다 |
| `rcm web [--config PATH]` | 코디네이터의 웹 화면을 이 컴퓨터로 로그인한 채 여는 링크를 찍는다. 링크에는 토큰이 아니라 10분 동안 한 번만 쓰이는 표가 실린다. 브라우저를 로그인시킬 컴퓨터에서 실행한다 |
| `rcm become-coordinator [--server URL] [--config PATH] [--yes] [--cancel] [--old-main-gone]` | 짝지은 워커의 컴퓨터에서 메인이 이쪽으로 옮겨 오게 한다(관리자 토큰은 `RCM_TOKEN` 이나 입력창). 점검 결과를 보이고 `[y/N]` 을 물은 뒤 진행을 따라간다. 주된 길은 메인의 웹 화면이고 이 명령은 같은 API 를 부른다. `--yes` 는 묻지 않으며 터미널이 없으면 꼭 있어야 한다(없으면 2), `--cancel` 은 옮기기를 취소하고, `--old-main-gone` 은 옛 메인이 영영 없을 때 이 컴퓨터를 메인으로 시작한다. 끝나면 0, 거절 · 취소 · 되돌림이면 1, 사용법 오류면 2, 알 수 없으면 3, Ctrl-C 면 130(먼저 취소를 한 번 보낸다)([메인 옮기기](operating.md#moving-the-coordinator-to-another-machine)) |
| `rcm token add NAME [--admin\|--worker] [--release REPO]` · `rcm token list` · `rcm token revoke NAME` · `rcm token grant NAME release --repo REPO` · `rcm token revoke-grant NAME release --repo REPO` | 서버에서 토큰을 만들고, 보고, 폐기한다. `grant` 는 클라이언트 토큰에 저장소 하나의 출시 권한을 주고(토큰을 만들 때는 `--release` 가 같은 일을 한다) `revoke-grant` 는 그 권한을 거둔다. `list` 의 `grants` 칸에 보인다. `revoke` 는 그 토큰이나 그 토큰으로 로그인한 브라우저가 건 시작 전 출시 예약을 모두 취소한다. `revoke-grant` 는 그 저장소에서 그 출시 권한으로 건 시작 전 출시 예약만 취소한다. 두 명령 모두 취소한 잡을 stderr 에 `cancelled go-live job(s) #N (not started)` 로 찍고, 남겨 둔 도는 잡마다 `still running: #N — rcm cancel N stops it` 한 줄을 찍은 뒤 **0** 으로 끝난다. 남겨 둔 도는 잡은 75 로 끝나도 다음 시도를 받지 않고 `cancelled` 로 끝난다. 설정에서 저장소의 `url` 을 바꿨으면 서버가 설정을 다시 읽게 한 뒤(`rcm reload`) 출시 권한을 준다. 서버는 자기가 읽어 둔 url 로 출시 권한을 확인한다. 토큰에 출시 권한이 이미 있었거나 그 저장소의 예전 `url` 로 받은 권한이 있었으면(`granted … again`) `grant` 는 한 줄을 더 찍는다. 설정을 바꿨는데도 서버가 출시를 거절한다면 서버가 그 설정을 아직 다시 읽지 않은 것이니 `rcm reload` 를 돌리라는 줄이다. `grants` 칸의 `(not configured)` 는 그 저장소가 설정에서 빠졌다는 표시다. `(url changed)` 는 설정에 적힌 그 저장소의 `url` 이 출시 권한을 줄 때와 다르다는 표시다. 서버가 설정을 다시 읽고 나면 그 권한으로는 출시할 수 없다. 서버가 설정을 다시 읽게 한 뒤(`rcm reload`) 출시 권한을 다시 준다. 설정 파일 없이 `list` 를 돌리면 두 표시 모두 붙지 않는다. 설정 파일 없이 돌린 `grant` 와 `add --release` 는 저장소를 확인할 수 없어서 `--config` 를 달라고 하고 **2** 로 끝난다. `--config PATH` 나 `--data-dir DIR` 은 `add` · `list` · `revoke` · `grant` · `revoke-grant` 앞에 적는다. DB 를 직접 열기 때문에 메인 교체가 비우는 · 봉인된 · 대기 중인 동안과 메인을 이미 넘긴 컴퓨터에서는 **2** 로 끝난다 |
| `rcm serve [--config PATH] [--data-dir DIR] [--bind ADDRESS] [--port N] [--debug]` | 이 터미널에서 서버를 돌린다. 메인이 다른 컴퓨터로 옮겨 간 컴퓨터(`handed-over.json` 이 있다)에서는 옮겨 갔다는 쪽만 보이고, 새 메인의 워커가 되지 못하면 서비스 관리자가 다시 띄우도록 1 로 끝난다([메인 옮기기](operating.md#moving-the-coordinator-to-another-machine)) |
| `rcm worker [--server URL] [--pool P] [--lanes N] [--name NAME] [--config PATH] [--data DIR] [--check] [--once] [--no-follow]` | 이 터미널에서 워커를 돌린다. `--check` 는 서버 · 토큰 · 풀 · 저장소만 확인하고, `--once` 는 작업 하나만 하고 끝난다 |
| `rcm leave [--config PATH] [--yes] [--json]` | 워커 컴퓨터에서: 이 워커가 연결된 코디네이터와의 연결을 끊고 이 컴퓨터의 워커 설정과 서비스를 지운다. 먼저 묻고, 취소할 작업을 이름으로 보여 준다(`--yes` 는 묻지 않는다. 터미널이 없고 `--yes` 도 없으면 묻지 못하므로 아무것도 하지 않고 종료 2). 종료 코드 **0** 은 코디네이터가 확인한 때, **1** 은 코디네이터가 거절해 이 컴퓨터에 바뀐 것이 없는 때, **2** 는 사용법 오류나 「아니오」, **3** 은 코디네이터에 닿지 못한 때다. 3 이면 이 컴퓨터는 이미 멈췄고, 코디네이터가 답할 때 알리미가 알린다. `--json` 은 키 열 개를 한 줄로 낸다. 자세한 것은 [워커가 떠날 때](operating.md#a-worker-leaves-rcm-leave) |
| `rcm init server\|client\|worker [--path PATH] [--force]` | 틀에서 설정 파일만 쓴다. `client` 에는 `--server URL` 이 있어야 한다. `worker` 는 `--server` `--pool` `--lanes` `--name` 도 받고, `--service-file` 을 주면 설정 대신 서비스 파일을 쓴다 |
| `rcm skills list` · `rcm skills install --into DIR [--force]` | [프로젝트를 연결](usage.ko.md#스토어-탭-프로젝트-연결)할 때 쓰는, rcm 이 싣고 있는 Claude Code 스킬. `install` 은 프로젝트에 있는 `scripts/rcm/rcm_candidate.py` 도 새로 쓴다([자세히](#후보-도우미-새로-쓰기-rcm-skills-install)) |

### 이 rcm 이 받는 키: `rcm presets --keys`

`rcm presets --keys` 는 이 rcm 의 설정 읽기가 받는 키를 JSON 한 줄로 찍는다. `server.toml` 이나 프리셋 파일을 쓰는 도구가 그 파일을 읽을 빌드의 키로 자기 키를 확인할 수 있다(여기서는 `preset_keys` 를 줄여 보인다).

```json
{"input_keys":["choices","default","description","max_length","name","pattern","type"],"input_types":["string","choice","bool","int"],"keys_version":1,"needs_keys":["disk_gb","gpu_max_percent","memory_gb","os"],"preset_keys":["argv","artifacts","artifacts_on","check_ref","checks","…"],"rcm_version":"1.0.0","retry_keys":["interval_seconds","max_attempts","on_exit"]}
```

`preset_keys` 는 `[[presets]]` 표의 키, `input_keys` 는 `[[presets.inputs]]` 표의 키(`input_types` 는 그 `type` 이 받는 값), `needs_keys` 는 `[presets.needs]` 의 키, `retry_keys` 는 `[presets.retry]` 의 키다. 키 목록은 정렬되어 있고 `keys_version` 은 1 이다.

이 목록은 서버가 읽는 목록일 때만 쓸모가 있다. 그래서 서버의 `/api/health` 에서 판만 물어보고(다른 것은 묻지 않는다), 아래 경우에는 종료 코드 2 로 거절하며 표준 출력에는 아무것도 내지 않는다.

- 이 rcm 의 판이 서버의 판과 다르다. `--no-follow` 없이 다시 돌려 설치된 `rcm` 이 서버의 판을 따라가게 한다.
- 이 rcm 이 같은 판 번호의 `editable` 이나 `source` 설치다. 개발 트리에는 서버 릴리스에 없는 키가 있을 수 있으므로 릴리스 설치를 쓴다.

서버에 닿지 못하면 종료 코드 3 이다. 릴리스 판 번호로 도는 개발 트리나 `pip install .` 로 설치한 개발 트리는 `wheel` 설치와 구별되지 않아 알아채지 못한다.

### 후보 도우미 새로 쓰기: `rcm skills install`

`rcm skills install --into DIR` 은 `.claude/skills/` 밖의 파일 하나도 본다. 프로젝트가 따로 들고 있는 후보 도우미 사본 `scripts/rcm/rcm_candidate.py` 다. 이 파일을 만들지는 않고, 있을 때만 새로 쓴다. 실행할 때마다 이 파일에 대해 한 줄을 찍는다.

- `kept     scripts/rcm/rcm_candidate.py`: 사본이 패키지 템플릿과 같다. 아무것도 쓰지 않는다
- `updated  scripts/rcm/rcm_candidate.py (generated copy; old bytes in scripts/rcm/rcm_candidate.py.bak)`: 처음 다섯 줄에 표식 `# generated by rcm-store-connect` 가 있어 새로 썼고 옛 바이트를 남겼다
- `skipped  scripts/rcm/rcm_candidate.py (differs; use --force to overwrite)`: 표식이 없다. 프로젝트가 손본 파일로 보고 두며, 종료 코드는 1 이다
- `updated  scripts/rcm/rcm_candidate.py (forced; old bytes in …)`: 같은 파일에 `--force` 를 준 경우다
- `skipped  scripts/rcm/rcm_candidate.py (not a regular file; left as is)`: 아래를 본다. 종료 코드는 1 이다

- 옛 바이트는 `scripts/rcm/rcm_candidate.py.bak` 에 둔다. 이미 있는 `.bak` 은 덮어쓰지 않고 다음 빈 이름 `.bak.1`, `.bak.2` … 를 쓰며, 그 이름이 줄에 나온다.
- 새 파일은 옛 파일의 권한 비트(`0o777` 부분)를 이어받는다. setuid · setgid · sticky 는 잇지 않는다. 옆에 임시 파일로 쓴 뒤 옮겨 놓으므로 쓰기가 실패하면 옛 파일은 그대로 남고 종료 코드는 2 다.
- 경로는 따라가지 않는다. `scripts/rcm/rcm_candidate.py` 가 심볼릭 링크(`symlink`)이거나 `scripts` · `scripts/rcm` 가 `symlink` 이거나 보통 파일이거나 파일 자리에 폴더가 있으면 `--force` 로도 쓰지 않고 그대로 둔다. 이때 표준 오류의 마지막 줄은 `rcm: skills: N path(s) are not regular files — left as is; --force does not write through them` 이다.
- 표식 줄을 지우면 그 사본은 지켜진다. `--force` 를 줄 때까지 `skipped` 로 남는다.
- `.claude/skills/` 아래 복사는 전과 같다. `written` · `kept`, `--force` 없이 다르면 `skipped` 다.

서버를 따라가는 rcm 으로 돌린다. 판을 고정했거나 `--no-follow` 로 돌린 옛 rcm 은 자기 옛 템플릿을 쓰므로 사본이 옛 도우미로 돌아간다(더 새 바이트는 `.bak` 에 남는다). `rcm-connect` 스킬이 템플릿의 위치 `rcm-store-connect/templates/rcm_candidate.py` 를 알려 준다.

## 종료 코드

| `rcm run` · `rcm wait` 종료 코드 | 뜻 |
|---|---|
| 0 | 성공 |
| 1 | 실패(JSON 의 `summary`, 그리고 스크립트가 선언했으면 `failed_step` · 아니면 `last_step`). [반복](configuration.md#trying-again-later-presetsretry)하는 프리셋이 마지막 시도에서도 「아직」이라고 답한 경우(`exhausted`)도 1 이다 |
| 2 | 취소되었거나 시간 초과, 또는 예약이 시작하지 못함(`expired`) |
| 3 | **모름**: 서버 재시작으로 작업을 잃음 · 서버에 못 닿음 · `--timeout` 경과. 절대 실패로 치지 않는다 |
| 4 | `--return-on-action` 을 줄 때만: 잡이 사람에게 할 일을 알렸다(`::rcm::action::`). 잡은 **계속 돈다**. 다시 기다리려면 `rcm wait --job N` |
| 5 | 파일을 달라고 했을 때만(`rcm run --fetch-artifacts`, `rcm artifacts N --fetch`): 파일이 다 오지 않았다. `rcm run` 은 작업 자체가 통과했을 때만 5 를 내고, `rcm artifacts` 는 작업의 결과와 상관없이 5 를 낸다([파일을 돌려받기](usage.ko.md#8-파일을-돌려받기)) |

`retried` 로 끝난 시도에서는 기다림이 끝나지 않는다. `rcm wait` 은 `retried_as` 가 가리키는 다음
시도를 따라가고 마지막 시도의 종료 코드로 끝난다([나중에 다시 돌리기](configuration.md#trying-again-later-presetsretry)).

서버까지 가지도 못한 사용법 오류·검증 실패도 2 다(제출 전에 서버에 못 닿은 `rcm run` 포함).
서버가 작업을 만들지 않았다고 확실히 말한 제출 거절도 2 다. 400 · 401 · 403 · 413 과, 코드가
`schedule_exists` · `release_route_required` 인 409 와,
[`local_only`](configuration.md#keeping-a-preset-on-the-server-local_only) 프리셋을
서버 레인이 받을 수 없을 때의 409 `no_capable_machine` · `tool_missing` 이 그렇다.
그 밖의 409 는 작업이 생겼는지 알 수 없으므로 3 이다.
2 가 되는 경우를 늘리는 옵션이 둘 있다. `--machine` 을 주면 404 와 409 가 모두 2 이고, `--ref` 를
주면 서버가 찾지 못하는 ref 도 2 다.
`rcm wait` 은 서버가 안 닿으면 60초 동안 기다렸다가(`reconnecting…`) 3 으로 나간다. `rcm eta` ·
`rcm jobs` · `rcm top` 은 곧바로 `cannot reach <url>` 과 함께 3 이다.

메인이 다른 컴퓨터로 옮겨 가면 명령이 따라간다([규칙](configuration.md#second-build-machine-remote-worker)).
옛 메인에게서 `503 handed_over` 를 받았을 때, 또는 루프백이 아닌 고정 주소의 짝지은 클라이언트가
신원을 증명하는 서버를 정확히 하나 찾았을 때 stderr 에 `server moved: <옛 주소> → <새 주소>` 를
적고, 같은 요청을 새 주소로 다시 보내며, `client.toml` 옆에 `server-moved.json` 을 쓴다.
`rcm run` 은 메인이 교체 중이면(`409 handing_over`) 2 로 끝내지 않고 기다린다. 5초마다 다시 보내고
`the coordinator is moving to another machine — waiting (Ctrl-C to stop)` 를 처음 한 번과 그 뒤
1분마다 적는다. Ctrl-C 는 종료 130 이다. 옮긴 뒤의 `rcm wait` 은 새 메인의 같은 번호 잡이 마지막으로
본 프리셋 · 만든 시각과 같을 때만 기다리기를 잇는다. 다르면 `job N on <url> is not the job this
command was waiting for` 와 함께 3 으로 끝난다. 워커가 옮긴 곳을 따라가는 동안 `rcm worker --check`
의 `server` 행에 `using <새 주소> (moved from <옛 주소> at <시각>)` 이 붙는다.

## 클라이언트를 최신으로

0.8.0 부터 설치한 `rcm` 은 서버 버전을 따라간다. 서버가 다른 버전을
돌리면 다음 명령이 서버의 클라이언트를 받아 sha256 을 확인하고 그 코드로 돈다.
`RCM_CLIENT_VERSION=installed` 를 두면 따라가지 않는다. 처음 설치할 때와 설치한 `rcm` 자체를
올릴 때는 `examples/session/update-client.sh` 를 쓴다
([클라이언트를 서버 판에 맞추기](operating.md#keeping-clients-on-the-servers-version)).

`rcm check` 의 `client` 줄은 클라이언트가 서버의 `min_client_version` 밑일 때만 실패한다. 기본
하한은 와이어 계약이 깨질 때만 오른다. 서버가 보내는 값은 그 기본 하한과, 서버가 켠 기능의 하한
가운데 가장 높은 것이다. 제출 토큰으로 취소하면 0.2.7, `[presets.retry]` 가 있는 프리셋이
하나라도 있으면 0.10.0 이다. 여러 판 뒤처졌어도 그 값 위면 실패가 아니라 `warn` 이고, 하한은 그
자리에 둔다. 실패한 줄은 서버가 클라이언트보다 새로우면 `older` 를, 아니면
`below min client v<F>`(`<F>` 는 하한)를 말한다. 서버 판을 따라가는
(`RCM_CLIENT_VERSION` 을 두지 않은) `rcm` 은 줄의 꼬리로 말한다. 따라갔으면 `following`,
따라가지 말라고 했거나 못 따라갔으면 `not following (...)`(`--no-follow` ·
`RCM_CLIENT_VERSION=installed`), 판을 고정했으면 `pinned by ...` 다.
