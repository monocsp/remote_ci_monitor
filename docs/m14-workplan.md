# M14 작업 명세: `rcm check` 의 `--preset` 과 `--json`

> 이 문서는 M14 의 작업 명세 1판이다. 격리 검증은 아직 거치지 않았다(§12).
>
> 문제는 하류 프로젝트의 세션이 알려 왔다. 이 레포는 공개 레포라서 그 프로젝트의 이름, 경로, 프리셋 이름은 옮기지 않는다(`workplan` §0). 일반화한 꼴은 이렇다. 하류 게이트는 잡을 내기 전에 `rcm check` 를 돌린다. 공유 서버에서는 다른 레포와 다른 풀에 속한 FAIL 줄이 종료 1 을 만들어 게이트를 막는다. 유일한 머신이 꺼진 `linux` 풀과, 머신에 `cargo` 가 없는 `linux-checks` 프리셋이 그런 줄을 냈다. 게이트는 사람이 읽는 글도 긁어서 읽는다.
>
> 오너의 말을 글자 그대로 옮긴다.
>
> - 「그대로 가」. CI 를 줄이는 PR 다음에 `rcm check` 를 고치는 계획을 승인한 말이다. 그 계획은 `--json` 출력과 프리셋마다 하는 검사를 넣고 다른 레포의 실패를 경고로 보여 준다. 계획에 대한 이 설명은 메인 세션이 in 파일에 쓴 것이고 오너의 글자가 아니다.
> - 「ci 사용하는거 이외에는 작업을 이어서 해봐」. 이 단계에 준 지시다. CI 를 쓰지 않으므로 push 도, `rcm run` 도, 전체 pytest 도 하지 않는다.
>
> 오너가 「그대로 가」로 승인한 계획의 글 자체는 재료에 없음. in 파일에는 그 계획을 영어로 설명한 글만 있다. 메인 세션이 승인된 계획의 글을 이 머리말에 그대로 붙인다(§11.1 의 E1). 그때까지 머리말은 위 두 줄만 인용한다.
>
> 결정 번호는 707 부터다. 701 ~ 705 는 `docs/m13-workplan.md:13` 이 맡아 두었고 706 이 M13 의 마지막 번호다(같은 문서 §11). 시나리오 접두어는 `CJ` 다. 기준 커밋에서 `tools/scenario_trace.py --prefix-usage CJ` 를 돌리자 `no test uses it — free for a new workplan` 이라고 답했다. `docs/m14-*` 는 아직 없고 가장 새 명세는 `docs/m13-workplan.md` 다.
>
> 기준 커밋은 `8d0857d92e18458bb1fd286af41e6f8d64c7e37e` 다. 명세를 시작할 때의 origin/dev 이고 `git rev-parse HEAD origin/dev` 로 확인했다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 `cli.py` 처럼 적기도 한다.

본문과 표는 아래 말을 여기서 정한 뜻으로 쓴다.

- **줄**은 `rcm check` 가 찍는 한 줄이다. 줄마다 이름과 등급과 설명 글이 있고 등급은 `ok`, `warn`, `FAIL` 셋이다.
- **글 출력**은 지금처럼 사람이 읽는 출력이다. **플래그 없는 `rcm check`** 는 새 플래그를 하나도 주지 않은 실행이다.
- **지목한 프리셋**은 `--preset` 으로 이름을 준 프리셋이다. `--preset` 을 준 실행을 **`--preset` 모드**라고 부른다.
- **귀속**은 FAIL 줄마다 그 FAIL 을 만든 대상의 집합이다. 대상은 프리셋 이름이고 `release <repo>` 줄에서는 레포 이름이다. rcm 이 대상을 가릴 수 없으면 귀속은 **모름**이다.
- **필요 대상**은 지목한 프리셋이 필요로 하는 대상이다. 줄마다 §4.1 의 표가 정한다.
- **낮추기**는 `--preset` 모드에서 FAIL 줄을 `warn` 으로 바꾸는 것이다. 설명 글은 그대로 두고 끝에 **덧붙임** ` · not needed by --preset <names>` 를 붙인다.
- **공통 줄**은 프리셋도 레포도 대상으로 갖지 않는 줄이다(§3 사실 11). 모든 프리셋이 이 줄을 필요로 한다.
- **따라가기**는 클라이언트가 서버의 판에 맞춰 그 판의 클라이언트로 같은 인자를 다시 실행하는 것이다(사실 13).
- **코디네이터**는 rcm 서버를 돌리는 컴퓨터다. **로컬 레인**은 서버가 자기 컴퓨터에서 잡을 돌리는 레인이다. `lanes = 0` 인 서버는 로컬 레인이 없고 잡을 나눠 주기만 한다.
- **하류 게이트**는 하류 프로젝트가 잡을 내기 전에 `rcm check` 를 돌리는 단계다.

## 0. 한 줄

`rcm check` 에 플래그 둘이 생긴다. `--preset NAME` 은 여러 번 줄 수 있다. 이 플래그를 주면 rcm 은 지목한 프리셋에 필요한 것만 따져 서버를 검사한다. 어떤 FAIL 줄의 원인이 모두 지목하지 않은 프리셋이나 레포에 속하면 그 줄은 `warn` 이 된다. 설명 글은 남기고 짧은 덧붙임을 단다. 그 줄은 이제 종료 1 을 만들지 않는다. rcm 이 원인을 가리지 못한 줄과 모든 프리셋이 필요로 하는 줄(python, server, token, presets, storage 등)은 FAIL 로 남는다.

`--json` 은 같은 줄을 JSON 문서 하나로 찍고(`check_version` 1) 종료 코드도 같다. 플래그가 없으면 `rcm check` 는 지금과 똑같이 찍고 끝난다. 서버와 DB 와 와이어는 바뀌지 않는다. 둘째 PR 은 오너가 고를 선택지다(Q9). 그 PR 은 서버의 로컬 레인이 돌리지 않는 풀의 프리셋 때문에 `service preset tools` 와 `local preset tools` 가 실패하는 일을 없앤다.

## 1. 출처와 오너 결정

원하는 것은 in 파일이 승인된 계획을 설명한 글(10줄과 14줄)에서 가져왔다. 아래 표는 요청마다 이 명세가 정한 것을 나란히 둔다.

| # | 요청 | 이 명세가 정한 것 |
|---|---|---|
| W1 | `--json` 출력. 게이트가 사람용 글을 긁어 읽는다 | `rcm check --json`. stdout 에 JSON 문서 하나를 찍는다. 줄의 차례, 등급, 글은 글 출력과 같고 `check_version` 은 1 이다(§4.3, 결정 713, Q1) |
| W2 | 프리셋마다 하는 검사 | `rcm check --preset NAME`. 여러 번 줄 수 있다(§4.1, 결정 708 ~ 712) |
| W3 | 다른 레포의 실패는 경고로 보여 준다 | `--preset` 모드에서 지목하지 않은 프리셋이나 레포에만 귀속된 FAIL 줄은 글을 그대로 둔 채 `warn` 으로 보인다. 범위는 프리셋 단위라서 같은 레포의 다른 프리셋도 「다른 것」이다(Q10) |
| W4 | W2 와 W3 에서 따라 나온다. 지목한 프리셋 자신의 실패는 여전히 실패다 | 그 프리셋의 풀, 도구, `checks`, 릴리스 프로필과 모든 공통 줄은 FAIL 로 남는다. 모름도 FAIL 로 남는다(PLAN.md 「fail-open 금지」, `PLAN.md:559-571`) |

이미 확정된 결정은 「그대로 가」 하나이고 계획의 방향을 승인한 것이다. 이 명세의 §11 행은 모두 추천이거나 질문이다.

이 명세가 하지 않는 것은 아래와 같다.

- in 파일 25줄이 1.0.1 로 미룬 것: 프리셋 입력 256자, `--mine` 의 신원, 후보 템플릿의 `include`.
- `--repo` 플래그.
- `rcm worker --check` 를 바꾸는 것. 이 명령은 `python_row` 와 `_git_tool_row` 를 `rcm check` 와 함께 쓴다(`cli.py:5835`, `cli.py:5929`).
- `rcm doctor` 를 바꾸는 것.

## 2. 범위

| 누가 | 무엇을 하나 |
|---|---|
| rcm(이 레포) | PR1: 플래그 둘, 순수 귀속 모듈, 두 언어의 문서, CHANGELOG, 변이. PR2(Q9 의 답이 「넣는다」일 때만): 도구 줄 둘의 다른 풀 규칙 |
| 하류 프로젝트(그 세션이 그 레포의 규칙대로) | 서버가 PR1 이 든 릴리스를 돌린 뒤 게이트를 `rcm check` 에서 `rcm check --preset <그 게이트 프리셋>` 으로 바꾼다. 출력을 파싱한다면 `--json` 도 붙인다. 서버가 그 릴리스를 돌리기 전에는 따라간 클라이언트가 두 플래그를 종료 2 로 거절한다(§4.6) |
| 오너 | 결정 페이지(Q1 ~ Q10, 검사 레인)에 답한다. 늘 하던 대로 릴리스를 빌드 머신에 반영한다 |
| 메인 세션 | E1(승인된 계획의 글을 붙인다), E2(하류의 `linux-checks` 실패가 어느 줄에서 났는지 하류 게이트 로그로 확인한다), 결정 페이지, §13 |

## 3. 실측과 코드 제약

이 절의 사실은 모두 `8d0857d92e18458bb1fd286af41e6f8d64c7e37e` 에서 코드를 읽고 적었다. 운영의 수치는 하나도 쓰지 않았고 필요하지도 않다. 오른쪽 칸은 그 사실이 설계에 미치는 것이다. 본문은 「사실 9」처럼 번호로 가리킨다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| 1 | 지금 `rcm check` 의 자기 옵션은 `--config` 하나다(`src/remote_ci_monitor/cli.py:7403-7406`). 여기에 클라이언트 공통 옵션 넷 `--server` · `--token` · `--client-config` · `--no-follow` 가 붙는다(`cli.py:6997-7010`) | `--preset` 과 `--json` 은 새 CLI 계약이다. 줄임 `--p` 는 `--preset` 으로, `--j` 는 `--json` 으로 하나씩만 풀린다. `--c` 는 이미 `--config` 와 `--client-config` 사이에서 모호하다 |
| 2 | `cmd_check`(`cli.py:5063-5229`)는 `(name, ok, detail)` 줄을 모은다. `ok` 가 True 면 ok, False 면 FAIL, None 이면 warn 이다(`cli.py:5064-5065`). 모은 줄은 `f"{label}  {name:<13} {detail}"` 꼴로 찍는다. 라벨은 `"ok "` · `"warn"` · `"FAIL"` 이고 FAIL 줄이 하나라도 있으면 1 을 돌려준다(`cli.py:5225-5229`) | 범위를 좁히는 일은 다 만든 줄의 등급을 다시 매기는 일이다. 줄 목록과 이름과 차례는 그대로다. JSON 은 같은 목록을 찍는 둘째 출력이다 |
| 3 | `--config` 가 없어도 `cmd_check` 는 `load_server_config(named, check_tools=False)` 로 서버 설정을 읽는다(`cli.py:5074`). `find_server_config(None)` 은 `$RCM_CONFIG`, `./rcm.toml`, `$XDG_CONFIG_HOME/rcm/server.toml`, `~/.config/rcm/server.toml` 로 물러나 찾는다(`src/remote_ci_monitor/config.py:688-705`). 그 설정에 경로가 있으면 로컬 줄을 찍는다. 로컬 줄은 `local data dir`, `public url`, `local presets`, `local shelf`, `local rcmw`, `local preset tools`, `service preset tools`, `git`, `release <repo>` 다(`cli.py:5197-5222`) | 빌드 머신의 세션은 플래그 없는 `rcm check` 에서도 서버의 로컬 줄을 받는다. 공유 머신의 하류 게이트는 이 길로 다른 레포의 `release <repo>` 줄과 다른 프리셋의 도구 줄을 본다. 범위를 좁히는 규칙은 이 줄들도 덮어야 한다 |
| 4 | `pools` 줄(`cli.py:4573-4631`)은 `/api/health.pools_without_workers` 가 비어 있지 않으면 FAIL 이다(`cli.py:4627-4628`). 그 값이 목록이 아니어도 FAIL 이다. null 은 서버가 알 수 없었거나 health 가 실패했다는 뜻이다(`cli.py:4615-4621`, 닻 `mutcheck: check-pools-null-as-ok`). 서버는 등록된 워커가 모두 내려간 풀과, 등록된 워커 없이 잡이 기다리는 풀을 이 목록에 넣는다. 기본 풀은 서버에 로컬 레인이 없을 때만 넣는다(`src/remote_ci_monitor/remote_workers.py:745-766`) | 실패의 대상은 풀 이름이다. 지목한 프리셋의 필요 대상은 그 프리셋의 `pool` 이다. null 은 FAIL 로 남는다 |
| 5 | `capacity` 줄(`cli.py:4647-4681`)은 `reachable == 0` 이면 FAIL 이다. 머신이 없는 프리셋이 일부만 있으면 `capacity.unreachable` 을 적은 warn 이다. 값이 null 이거나 꼴이 틀리면 `lanes = 0` 에서는 FAIL 이고 그 밖에서는 warn 이다. 키가 없는 옛 서버에서는 줄이 없다. `capacity()` 는 지금 살아 있는 머신이 없는 프리셋을 모두 적는다(`src/remote_ci_monitor/capabilities.py:1744-1755`). `checks` 가 없는 `pool` 프리셋에게 이것은 그 풀에 살아 있는 머신이 없다는 뜻이다(`capabilities.py:1715-1717`) | `unreachable` 에 지목한 프리셋이 있으면 그것은 지목한 프리셋에 관한 사실이다(Q3) |
| 6 | `machines` 줄(`cli.py:3455-3503`)은 어떤 머신의 검사가 `failed` 상태이거나 `needed` 검사에 `recheck_needed` 가 있으면 FAIL 이다(`cli.py:3479-3495`, `cli.py:3503`). 항목마다 검사 프리셋의 이름이 있다(`c.get('preset')`) | 대상은 검사 프리셋의 이름이다. 지목한 프리셋의 필요 대상은 그 프리셋 자신과 그 프리셋의 `checks` 목록이다 |
| 7 | `placement` 줄(`cli.py:3529-3571`)은 FAIL 이 되지 않는다. capable 프리셋이나 checked 프리셋에 맞는 머신이 없으면 `None`, 곧 warn 이다(`cli.py:3571`). `irreversible hold` 줄은 늘 warn 이다(`cli.py:896-912`). `supersede`(`cli.py:877-889`)와 `notify`(`cli.py:4976-4993`)도 그렇다 | 낮추기는 FAIL 줄만 다시 매기므로 이 줄들은 건드리지 않는다. 예외는 Q3 이다 |
| 8 | `local preset tools`(`cli.py:4684-4718`)와 `service preset tools`(`cli.py:4721-4756`)는 모든 프리셋을 한 줄에 담는다. `any-capable` 이 아닌 프리셋 하나라도 도구가 없으면 FAIL 이다. service 줄은 `env_passthrough` 이름이 없어도 FAIL 이다(`cli.py:4713`, `cli.py:4752`). `any-capable` 프리셋은 `· any machine` 을 붙여 적고 줄을 실패시키지 않는다(`cli.py:4709-4712`, `cli.py:4748-4751`). `lanes = 0` 이면 두 줄 모두 `NO_LOCAL_LANES_TEXT` 를 적고 ok 다(`cli.py:4695-4697`, `cli.py:4737-4739`) | 한 줄에 여러 프리셋이 섞이므로 `--preset` 모드에서는 줄을 통째로 매길 수 없다. 대상은 프리셋 이름이다 |
| 9 | 서버는 `requires` 나 `env_passthrough` 를 선언한 모든 프리셋의 `preset_env` 를 잰다. 풀은 따지지 않는다(`src/remote_ci_monitor/server.py:6980-7014`). 그런데 서버의 로컬 레인은 기본 풀만 돌린다(`server.py:1719-1721`. `pool_lanes` 에서 로컬 레인은 `DEFAULT_POOL` 에만 센다). 이 레포의 예시 `examples/preset/linux-checks.toml:20-31` 은 `pool = "linux"` 이고 `requires` 에 `cargo` 가 들어 있다 | `lanes` 가 1 이상이고 `cargo` 가 없는 코디네이터에서는 플래그 없는 `rcm check` 가 `service preset tools` 를 실패시킨다. 그 프리셋의 잡은 거기서 돌지 않는다. 범위와 상관없는 거짓 FAIL 이다(Q9, PR2) |
| 10 | `release <repo>` 줄(`cli.py:4801-4887`)은 프로필에 문제가 있으면 FAIL 이다. 필수 역할이 없거나, 프리셋을 찾지 못했거나, 프리셋에 rcm 이 보내는 입력이 없거나, 기본 모드가 irreversible 인 경우 등이다. `RELEASE_ROLES` 에는 `gate` 가 있다(`config.py:247`) | 릴리스 줄은 레포에 속한다. 지목한 프리셋이 프로필의 역할에 있거나 그 프리셋의 `repo` 가 그 레포면 그 줄은 지목한 프리셋의 것이 된다(Q5) |
| 11 | 프리셋 대상이 없는 줄은 이렇다. `python`(`cli.py:4527-4533`), `client config`(`cli.py:5081`), `server`(`cli.py:5092`, `5099`, `5107`, `5132-5138`, `5154`), `server identity`(`cli.py:695-706`), `client`(`min_client_version` 아래면 FAIL, `cli.py:846-849`), `token`(`cli.py:5155-5164`), `presets`(`cli.py:5166-5168`, `5191`), `timezone`, `storage`(`src/remote_ci_monitor/core/render_text.py:194-233`), `shelf`(`render_text.py:387-423`), `server config`(`cli.py:5034-5060`, `5224`), `local data dir`(`cli.py:5204`), `local shelf`, `local rcmw`(`src/remote_ci_monitor/worker_binaries.py:289-312`), `git`(`cli.py:5674-5692`) | 이 줄들은 어느 모드에서나 지금 등급을 지킨다(Q4) |
| 12 | `/api/status` 는 이미 프리셋마다 `repo`, `pool`, `pools`, `placement`(`"any-capable"` / `"pool"`), `checks` 를 싣는다(`src/remote_ci_monitor/core/status.py:521-535`). `/api/health` 는 `pools_without_workers`, `capacity`, `preset_env` 를 싣는다(`server.py:7096-7148`). `/api/machines` 는 머신마다 `preset` 이 든 `checks[]` 를 싣는다 | 서버에 새 필드가 필요 없다. 와이어, 스키마, DB 가 바뀌지 않는다 |
| 13 | `rcm check` 는 서버의 판을 따라간다. `check` 는 `NO_FOLLOW_COMMANDS` 에 없고(`src/remote_ci_monitor/follow.py:83-99`) 「fresh」로 따라간다(`cli.py:7665-7676`). 따라간 프로세스는 같은 argv 를 서버의 클라이언트로 다시 실행한다 | M14 보다 옛 서버에서는 따라간 옛 클라이언트의 argparse 가 `--preset` 과 `--json` 을 종료 2(사용법)로 거절한다. 종료 0 이 되는 일은 없다(§4.6, Q7). `--no-follow` 나 `RCM_CLIENT_VERSION=installed` 를 주면 설치된 클라이언트가 돈다(`docs/commands.md:105-109`) |
| 14 | `follow.prescan` 은 설치된 파서의 긴 옵션을 읽는다(`cli.py:7600-7609`, `follow.py:372-459`). 값을 받지 않는 옵션 가운데 추적하지 않는 것은 건너뛴다. 그 뒤의 값 토큰도 `--` 로 시작하지 않으면 건너뛴다 | `--preset NAME` 과 `--json` 을 더해도 따라가기에서 고칠 것이 없다 |
| 15 | `_main` 은 밖으로 새어 나온 `ClientError` 를 stderr 출력과 종료 3 으로 바꾸고 `SystemExit` 는 그 코드로 바꾼다(`cli.py:7713-7725`) | `--json` 에서 오류가 새어 나오면 stdout 이 빈다. CJ17 은 그래도 문서 하나를 찍어야 하는 상태를 나열한다 |
| 16 | JSON 의 집안 꼴은 이렇다. `_print_json` 은 `ensure_ascii=False` 로 압축한 JSON 을 찍는다(`cli.py:733-734`). `rcm doctor --json` 은 판 키 `doctor_version` = 1 과 `exit` 키를 쓰고 줄의 `state` 값은 소문자 `ok` `warn` `fail` 이다. 키는 늘 모두 싣고 모르는 값은 `null` 이며 「a later version only adds keys」라고 적었다(`src/remote_ci_monitor/doctor.py:2236-2252`, `src/remote_ci_monitor/core/doctor.py:26`, `docs/operating.md:621-627`) | Q1 의 기본값은 이 꼴을 따른다 |
| 17 | 문서에 적힌 `rcm check` 의 종료 코드는 「any `FAIL` exits 1」이다(`docs/commands.md:26`, `docs/commands.ko.md:25`). 사용법 오류는 종료 2 다(`docs/commands.md:80`). `rcm eta` · `jobs` · `top` 은 서버에 닿지 않으면 종료 3 이다(`docs/commands.md:88-89`) | Q8 은 1 을 지킨다 |
| 18 | 문서 잠금이 있다. 모든 명령의 모든 옵션이 `docs/commands.md` 와 `docs/commands.ko.md` 두 명령 표에 있어야 한다(`tests/test_docs_front_door.py:234-249`). 두 표의 첫 칸은 서로 같아야 한다(`tests/test_docs_front_door.py:159-171`) | PR1 은 같은 PR 에서 두 안내서의 `rcm check` 행을 고친다 |
| 19 | 플래그 없는 `rcm check` 의 글을 읽는 쪽이 셋 있다. 스토어 연결 후보 스크립트가 줄을 파싱한다(`src/remote_ci_monitor/skills/rcm-store-connect/templates/rcm_candidate.py:605-616`, 골든 `tests/fixtures/rcm_candidate/golden.check.txt`). 릴리스 드라이버는 종료 코드만 쓴다(`src/remote_ci_monitor/skills/rcm-release-driver/templates/release_driver.sh:155`). `scripts/acceptance/` 아래의 인수 시험 스크립트는 그 글을 grep 한다 | 플래그 없는 출력은 바이트까지 같아야 한다(CJ15, CJ16) |
| 20 | 변이 도구 `scripts/mutcheck.py:32260` 은 `old` 글이 정확히 한 번 나오지 않는 변이를 거절한다. `cmd_check` 안의 닻(anchor)은 `check-config-discovers`(`cli.py:5085`, `scripts/mutcheck.py:17962-17964`)와 `check-config-port-row-silent`(`cli.py:5192`, `scripts/mutcheck.py:17988-17990`)다. `_pools_row` 에는 `check-pools-null-as-ok`(`cli.py:4620`, `scripts/mutcheck.py:20130-20132`)가 있고 `_capacity_row` 에는 `m5t-lanes-zero-capacity-null-hidden`(`scripts/mutcheck.py:5899-5912`)이 있다 | PR1 은 지금의 줄 만드는 함수와 그 줄들을 그대로 두고 귀속을 옆에 더한다(§4.2). `scripts/mutcheck.py` 에는 더하기만 한다 |
| 21 | `rcm check` 는 읽기만 한다. GET 만 보내고(`health`, `whoami`, `status`, `/api/machines`) 로컬 DB 는 `mode=ro` 로 연다(`cli.py:4916-4937`, 결정 61 `PLAN.md:757`) | 새 플래그는 요청을 더하지 않는다. CJ22 와 CJ27 이 이것을 잠근다 |
| 22 | §7 에서 뺀 경계를 역사에서 찾았다. `git log -i --grep="rcm check"`(커밋 110개)를 보았고 `CHANGELOG.md` 와 `docs/acceptance/reports/` 에서 `rcm check` 와 함께 나오는 reload · snapshot · read-only 를 grep 했다. 관련된 것은 0건이다 | — |

재지 않은 것도 적어 둔다. 운영의 수치는 재지 않았고 필요하지 않다. 하류의 `linux-checks` 실패가 어느 줄에서 났는지는 이 명세가 모른다. 후보는 사실 3 · 8 · 9 에 따른 `service preset tools` 와 사실 6 에 따른 `machines` 다. 메인 세션이 하류 게이트 로그에서 읽을 수 있다(E2). 설계는 두 경우를 다 덮는다.

## 4. 설계

### 4.1 `--preset NAME`(결정 707 · 708 · 709 ~ 712)

파서는 `check` 하위 파서(`cli.py:7403-7406`)에 아래 두 인자를 더한다.

```python
check.add_argument("--preset", action="append", metavar="NAME", help=…)
check.add_argument("--json", action="store_true", help=…)
```

같은 이름을 두 번 주면 차례를 지키며 하나로 접는다. `--preset app --preset app` 은 하나다. argparse 라서 `--preset=app` 도 된다. 값 없는 `--preset` 은 argparse 가 종료 2 로 끝내고 stderr 에 사용법을 찍으며 stdout 은 빈다. `--json` 을 함께 줘도 같다.

범위 집합은 지목한 프리셋을 준 그대로 쓴다. `/api/status.presets[].name` 에 없는 이름이 오면 이름마다 `preset` 이라는 FAIL 줄을 하나씩 더한다. 그 줄의 설명 글은 `'<name>' is not on this server — it has: a, b, c` 다. 서버 설정의 프리셋에 그 이름이 있으면 설명 글에 ` · it is in <config path>: run rcm reload` 를 붙인다(CJ5 c). 빈 이름이나 띄어쓰기가 든 이름도 모르는 이름으로 다룬다. `/api/status` 를 읽지 못했으면 `preset` 줄을 더하지 않는다. `presets` 줄이 이미 FAIL 이고 rcm 은 그 이름을 모른다고 말할 근거가 없기 때문이다(CJ6). 결정 712 와 Q2 가 이것을 정한다.

다시 매기는 규칙은 결정 708 이다. 줄은 지금과 똑같이 만들고 FAIL 줄마다 귀속을 붙인다. `--preset` 모드에서 FAIL 줄은 귀속을 알고 비어 있지 않으며 지목한 프리셋의 필요 대상을 하나도 담지 않을 때만 `warn` 이 된다. 귀속이 모름이거나 공통 줄이거나 지목한 대상이 하나라도 들었으면 FAIL 로 남는다. warn 줄과 ok 줄은 바꾸지 않는다. 예외는 Q3 의 `capacity` 하나다.

낮춘 줄의 글은 지금의 설명 글에 덧붙임 ` · not needed by --preset <names>` 를 단 것이다. 이름은 준 그대로 쉼표로 잇는다. 글 출력의 라벨은 `warn` 이다. 버린 안은 셋이다. 줄을 지우면 실패가 숨는다(CJ2 의 「사라지는 줄이 없다」). 섞인 줄을 지목한 쪽과 다른 쪽으로 나누면 줄 수가 플래그 없는 출력과 달라진다(CJ20 의 대응). 레포마다 거는 플래그는 버렸다. 승인된 계획이 프리셋마다 하는 검사이기 때문이다.

줄마다의 필요 대상은 결정 709 ~ 711 이다. 귀속은 새 순수 모듈이 셈한다. 이 모듈은 줄 만드는 함수가 읽는 것과 같은 문서를 읽는다. 줄 만드는 함수 자체는 고치지 않는다(사실 20).

| 줄 | FAIL 의 대상 | 지목한 프리셋의 필요 대상 | 모름이라서 FAIL 로 남는 때 |
|---|---|---|---|
| `pools` | `pools_without_workers` 의 이름 | `placement` 가 `"pool"` 인 지목한 프리셋마다 그 `pool`. 덧붙은 `pools` 는 필요 대상이 아니다(Q6). `any-capable` 인 지목한 프리셋은 `pools` 대신 `capacity` 로 판정한다(Q3 a) | `pools_without_workers` 가 목록이 아닐 때. 지목한 프리셋의 status 항목에 `pool` 이나 `placement` 가 없을 때 |
| `capacity` | 낮추지 않는다. FAIL 은 `reachable == 0` 이거나 `lanes = 0` 에서 모를 때뿐이다. Q3 a: 지목한 프리셋이 `capacity.unreachable` 에 있으면 일부만 막힌 warn 이 FAIL 이 된다 | 지목한 프리셋 | — |
| `machines` | `failed` 인 검사와 다시 검사가 필요한 검사의 검사 프리셋 이름 | 지목한 프리셋 각각과 그 `checks` 의 모든 이름 | `preset` 이 없는 항목이 있을 때 |
| `local preset tools` | 이 셸에서 도구가 없는 프리셋(`any-capable` 이 아닌 것) | 지목한 프리셋 | — |
| `service preset tools` | 도구가 없거나 `env_passthrough` 이름이 설정되지 않은 프리셋(`any-capable` 이 아닌 것) | 지목한 프리셋 | — |
| `release <repo>` | 레포 이름 | 지목한 프리셋이 그 레포의 릴리스 프로필 역할(`profile.presets` 의 값, `config.py:247` 의 역할)에 있거나 지목한 프리셋의 `repo` 가 그 레포면 그 레포는 지목한 프리셋의 것이다(Q5) | — |
| 그 밖의 모든 줄(사실 11) | 없음(공통 줄) | — | 늘 지금 그대로다(Q4) |

범위의 단위는 Q10 이 묻는다. 기본값에서 귀속은 프리셋 단위라서 같은 레포의 다른 프리셋이 낸 FAIL 도 낮춘다. 이것은 요청의 글(「다른 레포」)과 다르다.

`lanes = 0` 인 서버는 잡을 나눠 주기만 한다. 이 서버에서는 기본 풀도 다른 풀처럼 `pools_without_workers` 에 오른다(사실 4). 그래서 살아 있는 기본 풀 워커가 없으면 기본 풀의 지목한 프리셋은 FAIL 로 남는다(CJ11).

### 4.2 코드를 두는 곳(결정 717)

- 새 순수 모듈 `src/remote_ci_monitor/core/check_scope.py` 를 둔다. 이 모듈은 입출력을 하지 않고 시계도 읽지 않는다. 입력은 다 만든 줄, 줄마다의 귀속, 지목한 프리셋, status 의 프리셋 항목이다. 출력은 줄마다의 `state`(`ok`/`warn`/`fail`)와 `downgraded`, 그리고 더할 `preset` 줄이다. 순수 시험이 고정 데이터로 이 모듈을 돌린다. PLAN.md 「fail-open 금지」의 마지막 항목이 순수 모듈에 고정 데이터 시험을 두라고 한다.
- `cmd_check` 는 지금처럼 `rows` 를 만들고 귀속 목록을 나란히 만든다. 이름이 겹칠 수 있으므로 둘은 번호로 짝짓는다(사실 7, CJ20). `--preset` 과 `--json` 이 없으면 `cli.py:5225-5229` 의 찍는 고리가 그대로 돈다(CJ15).
- 지금의 줄 만드는 함수 `_pools_row`, `_capacity_row`, `_machines_check_row`, `_local_preset_tools_row`, `_service_preset_env_row`, `_release_row` 는 서명과 줄을 그대로 지킨다(변이 닻, 사실 20). 이 함수들이 대상을 함께 돌려주게 바꾸는 안은 버렸다. 지금의 직접 시험과 변이의 `old` 글이 모두 깨지기 때문이다.

### 4.3 `--json`(결정 713 · 714, Q1)

stdout 에는 `_print_json`(`cli.py:733-734`)으로 찍은 JSON 문서 하나만 나간다. 지금 stderr 로 가는 알림은 그대로 stderr 로 간다. `rcm: …`, `server moved: …`, 그리고 `_info` 가 찍는 망에서 찾았다는 줄(`cli.py:194-195`)이 그렇다.

꼴은 Q1 의 기본값이다. 키는 늘 모두 싣고 모르는 값은 `null` 이며 다음 판은 키를 더하기만 한다.

```json
{"check_version": 1, "ok": false, "exit": 1, "presets": ["app"],
 "rows": [{"name": "python", "state": "ok", "detail": "3.11.9 · tarfile data filter", "downgraded": false},
          {"name": "pools", "state": "warn", "detail": "default (1 lane) · linux (build-02 down) · not needed by --preset app", "downgraded": true}]}
```

- `check_version` 은 1 이다. `ok` 는 `exit` 가 0 일 때만 참이다. `exit` 는 프로세스의 종료 코드이고 0 이나 1 이다. `presets` 는 겹친 이름을 접은 뒤의 지목 목록이고 `--preset` 이 없으면 `null` 이다.
- `rows` 는 차례가 있는 목록이다. 줄 이름이 겹치므로 이름을 키로 한 객체로 만들지 않는다. 줄과 차례와 설명 글은 글 출력과 같다. `state` 는 소문자 `ok` / `warn` / `fail` 이다. `downgraded` 는 §4.1 이 FAIL 을 warn 으로 바꾼 줄에서만 참이다.
- 버린 안은 셋이다. 줄 이름을 키로 한 객체는 겹친 줄을 잃고 FAIL 을 뒤의 ok 로 덮어 숨길 수 있다(CJ20). 대문자 `FAIL` 은 doctor 가 소문자를 쓰기 때문에 버렸다(사실 16). 줄마다 참거짓 하나만 두면 warn 이 사라진다.

종료 코드는 바뀌지 않는다(결정 714). 0 은 FAIL 없음이고 1 은 FAIL 이 하나 이상인 것이다. 서버에 닿지 않을 때, 401, 설정된 서버가 없을 때도 1 이다(Q8 의 기본값). 2 는 사용법 오류다. `--json` 은 종료 코드를 바꾸지 않는다.

문서는 글 출력의 줄이 찍는 것만 싣는다. 토큰도, `pair_secret` 도 싣지 않고 argv 를 되풀이하지도 않는다(CJ14).

### 4.4 글 출력(결정 716)

플래그가 없으면 출력은 기준 커밋과 바이트까지 같다(CJ15). `--json` 없이 `--preset` 만 주면 줄은 같고 낮춘 줄만 라벨이 바뀌며 덧붙임이 붙는다. 더한 `preset` 줄은 `presets` 줄 뒤에 나온다. 머리 줄은 따로 없다.

### 4.5 도구 줄 둘의 다른 풀 프리셋(결정 718, Q9 · PR2)

이 절은 오너가 Q9 에 「넣는다」고 답할 때만 PR2 로 짓는다.

- `local preset tools` 와 `service preset tools` 는 `placement` 가 `pool` 이고 `pool` 이 `default` 가 아닌 프리셋을 `<name> (<verdicts> · pool <pool>)` 로 적고 줄을 실패시키지 않는다. `any-capable` 을 빼 주는 방식(`cli.py:4709-4712`, `cli.py:4748-4751`)과 똑같다. 기본 풀 프리셋은 지금처럼 매기고 `lanes = 0` 도 지금 그대로다. 플래그 없는 모드도 바뀐다. 다른 풀의 머신만 필요로 하는 도구가 없는 코디네이터는 더 이상 종료 1 로 끝나지 않는다(사실 9).
- `docs/configuration.md:964-966` 의 문단에 다른 풀에 관해서도 같은 문장을 더한다.
- 버린 안은 둘이다. 그대로 두면 그런 프리셋이 있는 코디네이터는 모두 `rcm check` 에서 영영 실패한다. 서버가 그 프리셋을 재지 않게 하는 안도 버렸다. `preset_env` 는 `rcm doctor` 도 읽고 와이어를 바꾸지 않는 쪽이 낫다.

### 4.6 판이 섞일 때(결정 715, Q7)

- 새 클라이언트와 옛 서버: `rcm check` 는 서버를 따라간다(사실 13). 따라간 옛 클라이언트는 새 플래그를 argparse 메시지와 함께 종료 2 로 거절한다. 종료 0 은 나오지 않고 글이 JSON 으로 잘못 읽히는 일도 없다. 기본값은 코드를 고치지 않는 것이다. 문서는 스크립트가 이 릴리스를 돌리는 서버에서만 이 플래그를 쓰라고 말한다. 그보다 앞서 써야 하면 `--no-follow` 나 `RCM_CLIENT_VERSION=installed` 로 클라이언트를 고정하라고 말한다. 그러면 설치된 클라이언트가 옛 서버가 보내는 키만으로 돈다(CJ13).
- 옛 클라이언트와 새 서버: 옛 클라이언트가 새 판으로 따라가고 플래그가 돈다(CJ25 b).

### 4.7 이 명세가 건드리는 얼린 계약(결정 719)

| 계약 | 바뀌는 것 |
|---|---|
| CLI | `rcm check --preset NAME`(여러 번)과 `rcm check --json` 을 더한다. 문서에 적는 출력은 낮춘 줄의 덧붙임 ` · not needed by --preset <names>` 와 `preset` 줄의 글이다 |
| JSON 문서 | 새로 생긴다. `rcm check --json`, `check_version` 1, §4.3 의 키 |
| 종료 코드 | 그대로(0 / 1 / 2) |
| `/api/status` `schema_version` | 그대로(1, `src/remote_ci_monitor/__init__.py:8`) |
| DB 판 / 마이그레이션 | 그대로(27, `src/remote_ci_monitor/store.py:102`), 마이그레이션 없음 |
| 와이어 / 워커 프로토콜 / health 키 | 그대로 |
| 설정 키 | 그대로 |
| 플래그 없는 `rcm check` | 그대로(바이트까지 같다) |
| PR2 에만(Q9) | 다른 풀 프리셋을 두고 `local preset tools` / `service preset tools` 가 플래그 없는 모드에서 매기는 등급 |

## 5. 작업 분할과 병렬

검사 레인은 PR 하나가 거치는 검사 절차(full 또는 short)이고 `workplan` 스킬 «Lane» 이 정한다. 서버의 로컬 레인과는 다른 말이다. 물결은 함께 지을 수 있는 PR 의 묶음이다.

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 겹치는 파일과 머지 순서 | 검사 레인(추천 · 까닭) |
|---|---|---|---|---|---|---|---|
| PR0 | `docs/m14-check-json-preset-workplan`(이 명세 PR) | 이 명세 + `PLAN.md` 의 머리 줄 v2.22 와 M14 마일스톤 항목 | — | 0 | — | `PLAN.md` 를 열린 다른 명세 PR 과 → 늦게 머지하는 쪽이 dev 를 받는다 | —(명세 PR) |
| PR1 | `feat/check-json-and-preset-scope` | §4.1 ~ §4.4 와 §4.6 의 문서: `--preset`, `--json`, `core/check_scope.py`, 명령 안내서 둘, CHANGELOG, 변이 | PR0 머지 | 1 | — | `src/remote_ci_monitor/cli.py` 를 `cmd_check` 나 파서를 고치는 열린 PR 과 → `rcm/ci` 초록과 격리 검증을 먼저 마친 쪽이 먼저 머지한다 | **full** · 이 PR 은 하류 게이트의 `rcm check` 가 언제 종료 0 인지를 정한다. 틀린 0 은 게이트를 통과시킨다. 이 결과는 `edge-scope.md` 의 되돌릴 수 없는 목록에 있다. CJ25 와 CJ29 는 실기가 필요하다. 다섯 조건 가운데 맞는 것은 없어서 「망설여지면 full」 규칙을 따랐다 |
| PR2 | `fix/check-other-pool-tools-not-failed`(Q9 = 넣는다일 때만) | §4.5: `local preset tools` 와 `service preset tools` 의 다른 풀 면제, 문서 문단, CHANGELOG, 변이 | PR1 머지 | 2 | — | `cli.py`(`_local_preset_tools_row`, `_service_preset_env_row`, 둘을 부르는 곳)를 PR1 다음에 | **short** · `src/` 파일 하나의 함수 둘이다. 레인 조건에 걸리지 않고 실기 행이 없다 |

PR 마다 고치는 파일은 아래와 같다.

| PR | owns | shared(더하기) |
|---|---|---|
| PR0 | `docs/m14-workplan.md`(새) | `PLAN.md` |
| PR1 | `src/remote_ci_monitor/core/check_scope.py`(새) · `tests/test_check_scope_m14.py`(새) · `tests/test_cli_check_m14.py`(새) · `tests/test_docs_check_m14.py`(새) | `src/remote_ci_monitor/cli.py`(`check` 의 파서와 `cmd_check`. 지금의 줄 만드는 함수와 변이 닻 줄은 건드리지 않는다) · `docs/commands.md` · `docs/commands.ko.md` · `CHANGELOG.md` · `scripts/mutcheck.py` |
| PR2 | `tests/test_check_pool_tools_m14.py`(새) | `src/remote_ci_monitor/cli.py`(`_local_preset_tools_row`, `_service_preset_env_row`, `cli.py:5212-5215` 에서 둘을 부르는 곳) · `docs/configuration.md` · `CHANGELOG.md` · `scripts/mutcheck.py` |

머지 순서는 PR0, PR1, PR2 차례다. 한 줄로 이어지므로 이 명세의 PR 둘이 같은 파일을 동시에 고치는 일은 없다.

## 6. 진행 체크리스트

상태 칸은 PR 이 머지될 때마다 메인 세션이 고친다.

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 1 | 명세 PR 머지 · PLAN.md 의 v2.22 줄과 M14 항목 | PR0 | — | 대기 |
| 2 | 순수 모듈 `core/check_scope.py`: 귀속, 다시 매기기, `preset` 줄 (CJ1 · CJ2 · CJ3 · CJ4 · CJ8 · CJ9 · CJ10 · CJ11 · CJ12 · CJ24) | PR1 | 1 | 대기 |
| 3 | 파서와 `cmd_check` 의 `--preset`, 모르는 이름, 글 출력의 덧붙임 (CJ5 · CJ6 · CJ7 · CJ13 · CJ23 · CJ26) | PR1 | 2 | 대기 |
| 4 | `--json` 문서 (CJ14 · CJ17 · CJ18 · CJ19 · CJ20 · CJ21 · CJ22) | PR1 | 3 | 대기 |
| 5 | 회귀 없음: 플래그 없는 출력의 바이트, 글을 읽는 쪽, 읽기 전용 (CJ15 · CJ16 · CJ27) | PR1 | 4 | 대기 |
| 6 | 두 언어 문서, 도움말, CHANGELOG, 변이 (CJ28) | PR1 | 5 | 대기 |
| 7 | 시험 서버 실기 (CJ25 · CJ29) | PR1 | 6 | 대기 |
| 8 | 도구 줄 둘의 다른 풀 면제, 문서, 변이 (CJ31 · CJ32 · CJ33). Q9 = 넣는다일 때만 | PR2 | PR1 머지 | 대기 |

## 7. 시험 계획

이 표는 `scenario-author` 의 표(`.verify/handoff/m14/scenario-table.md`)로 만들었다. 작성자의 행에서 바꾼 것은 §12 에 있다. 하류 이름을 뺐고 Q 의 기본값을 결과에 채웠다. CJ3 · CJ4 · CJ23 · CJ29 는 기본 풀 프리셋을 쓴다. 그래야 행이 Q9 의 답에 기대지 않는다. CJ30 은 뺐고 PR2 를 위해 CJ31 ~ CJ33 을 더했다.

「어디서」 칸의 「단위」는 pytest 단위 시험이다. 「대역」은 `/api/health` 같은 서버 응답을 흉내 내는 시험용 서버다. `(live)` 가 붙은 행은 pytest 가 아니라 실기로 증명한다.

<!-- scenario-prefix: CJ -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| CJ1 | 프리셋 `gate`(풀 `linux`, placement pool)와 `app`(기본 풀, 로컬 레인 살아 있음)이 있다. 풀 `linux` 의 유일한 워커가 내려갔다(등록은 되어 있고 heartbeat 가 만료됨). 또는 등록된 워커 없이 잡이 `linux` 에서 기다린다. `rcm check --preset gate` 를 돌린다. | 종료 1. `pools` 줄이 `FAIL` 이고 `linux` 를 적는다. 같은 서버에서 플래그 없는 `rcm check` 도 종료 1 이다. | 단위(`/api/health` · `/api/status` 대역) | PR1 |
| CJ2 | CJ1 과 같은 서버에서 `rcm check --preset app` 을 돌린다. 하류의 경우가 이것이다. | 종료 0. `pools` 줄은 여전히 찍히고 라벨은 `warn` 이다. 그 줄은 `linux` 를 적고 ` · not needed by --preset app` 으로 끝난다. 사라지는 줄은 없다. 플래그 없는 `rcm check` 는 여전히 같은 줄을 `FAIL` 로 찍고 종료 1 이다. | 단위 | PR1 |
| CJ3 | 프리셋 `app`(도구 있음)과 `b`(기본 풀, placement pool, `requires = ["cargo"]`, 서비스 환경에 cargo 없음)가 있다. 지금은 `service preset tools` 줄 하나가 둘을 함께 매긴다. `rcm check --preset app` 을 돌린다. | 종료 0. 줄은 `b (missing cargo)` 를 보여 주고 덧붙임을 단 `warn` 이다. 플래그 없는 `rcm check` 는 그 줄을 `FAIL` 로 찍고 종료 1 이다. | 단위(`preset_env` 를 싣는 `/api/health` 대역) | PR1 |
| CJ4 | CJ3 과 같은 상태에서 `rcm check --preset app --preset b` 를 돌리고 이어서 `--preset b` 만 돌린다. | 둘 다 종료 1 이고 `service preset tools` 줄은 `FAIL` 로 남는다. 멀쩡한 지목 프리셋이 멀쩡하지 않은 지목 프리셋을 가리지 않는다. | 단위 | PR1 |
| CJ5 | 모르는 프리셋 이름이 온다. (a) `--preset nope`. (b) `app` 이 멀쩡할 때 `--preset app --preset nope`. (c) `b` 가 `--config` 서버 설정에는 있지만 서버가 아직 다시 읽지 않았을 때 `--preset b`. | 셋 다 종료 1 이다(Q2 의 기본값). `preset` 줄이 `FAIL` 이고 모르는 이름을 적으며 서버의 프리셋 이름을 나열한다. (c) 에서는 그 줄에 ` · it is in <config path>: run rcm reload` 가 붙는다. | 단위 | PR1 |
| CJ6 | 서버에 닿지 않는다. (a) 연결 거부. (b) 설정된 서버도 찾은 서버도 없음. (c) `/api/health` 는 답했지만 `whoami` 앞에서 서버가 사라짐. `rcm check --preset app` 을 돌린다. | 종료 1 이다(Q8 의 기본값). `server` / `token` / `presets` 줄은 `FAIL` 로 남고 (b) 에서는 `client config` 와 `server` 줄이 그렇다. 낮춘 줄은 하나도 없다. `app` 을 모르는 이름이라고 하는 `preset` 줄은 없다. | 단위(닫혔거나 띄우지 않은 대역) | PR1 |
| CJ7 | 서버는 떠 있고 `--token wrong` 으로 401 을 받는다. `rcm check --preset app` 을 돌린다. | 종료 1. `token` 줄은 서버의 401 글을 담은 `FAIL` 이고 낮추지 않는다. `server` 줄은 ok 다. | 단위 | PR1 |
| CJ8 | 서버가 모름을 알린다. (a) `pools_without_workers: null`. (b) `lanes = 0` 서버의 `capacity: null`. (c) `lanes ≥ 1` 서버의 `capacity: null`. `rcm check --preset app` 을 돌린다. | (a) `pools` 는 `FAIL` 로 남고 종료 1. (b) `capacity` 는 `FAIL` 로 남고 종료 1. (c) `capacity` 는 `warn` 으로 남고 종료 0 이며 플래그 없는 실행과 같다. 모름은 ok 도, 낮춘 warn 도 되지 않는다. | 단위 | PR1 |
| CJ9 | 지목한 any-capable 프리셋 `cap` 은 돌 곳이 없고 다른 프리셋은 돈다. `capacity.unreachable` 에 `cap` 이 있고 `reachable > 0` 이다. `rcm check --preset cap` 을 돌리고 이어서 플래그 없는 `rcm check` 를 돌린다. | `--preset cap` 에서는 `capacity` 줄이 `FAIL` 이고 `cap` 을 적으며 종료 1 이다(Q3 의 기본값). 플래그 없는 실행에서는 같은 줄이 지금처럼 `warn` 이다. | 단위(`/api/health` · `/api/machines` 대역) | PR1 |
| CJ10 | 프리셋 `m` 은 `pool = "linux"` 이고 `pools = ["mac2"]` 다. 경우 A 는 `linux` 가 죽고 `mac2` 가 살아 있다. 경우 B 는 `mac2` 가 죽고 `linux` 가 살아 있다. `rcm check --preset m` 을 돌린다. | 경우 A: `pools` 가 `FAIL` 이고 종료 1. 경우 B: `pools` 가 덧붙임을 단 `warn` 이고 종료 0(Q6 의 기본값은 `pool` 만 판정한다). 플래그 없는 실행은 두 경우 모두 종료 1. | 단위 | PR1 |
| CJ11 | 잡을 나눠 주기만 하는 서버(`lanes = 0`)다. `app` 은 기본 풀이고 살아 있는 원격 워커가 있다. 풀 `linux` 는 죽었다. 이어서 기본 풀 워커를 모두 내린다. | 첫 실행에서 `--preset app` 은 `pools` 가 `warn` 이고 종료 0 이다. 둘째 실행에서는 `default` 를 적은 `pools` `FAIL` 로 종료 1 이다. 플래그 없는 실행은 둘 다 종료 1. | 단위(`lanes = 0` 인 `/api/health` 대역) | PR1 |
| CJ12 | 어느 프리셋의 것도 아닌 실패를 `--preset app` 으로 본다. (a) `/api/health` 503(`server` FAIL). (b) `storage` FAIL. (c) 클라이언트가 `min_client_version` 아래. (d) Python 이 3.11.4 보다 옛것. | 경우마다 종료 1 이고 줄은 `FAIL` 로 남으며 낮추지 않는다(Q4 의 기본값). | 단위 | PR1 |
| CJ13 | `capacity`, `preset_env`, `irreversible_holds` 가 없고 `/api/machines` 가 404 인 옛 서버다. 멀쩡할 때와 풀 하나가 죽었을 때 `rcm check --preset app` 을 돌린다. | traceback 이 없다. 없는 기능의 줄은 지금처럼 없다. 멀쩡하면 종료 0 이다. 다른 프리셋의 풀이 죽었으면 `pools` 가 `warn` 이고 종료 0 이다. 지목한 프리셋의 status 항목에 `pool` 이 없으면 `pools` 는 `FAIL` 로 남는다. | 단위(옛 문서 꼴을 내주는 대역) | PR1 |
| CJ14 | `--token <marker>` 를 준 `--json` 과, `pair_secret` 을 가진 짝지은 클라이언트의 `--json` 을 돌린다. 멀쩡한 서버, 401, 닿지 않음에서 돌린다. | 토큰 표지 글, `pair_secret`, 어떤 `Authorization` 글도 stdout 과 stderr 어디에도 나오지 않는다. | 단위(잡은 출력에 `grep -F`) | PR1 |
| CJ15 | 새 플래그 없는 `rcm check` 를 멀쩡함, FAIL 하나, warn 만, 닿지 않음, 401 에서 돌린다. | 같은 고정 데이터에서 stdout 이 기준 빌드 `8d0857d9` 의 것과 바이트까지 같다. 종료 코드는 0, 1, 0, 1, 1 이다. stderr 에 새로 나오는 것이 없다. | 단위(기대 글은 기준 동작에서 잡은 것) | PR1 |
| CJ16 | 글 출력을 쓰는 다른 쪽을 돌린다. `rcm_candidate.py --selftest` 와 `--check`, 릴리스 드라이버의 사전 점검 `rcm check >/dev/null`, `python` 과 `git` 줄을 함께 쓰는 `rcm worker --check` 다. | 모두 글과 종료 코드가 그대로다. 지금의 `tests/test_rcm_candidate.py` 와 `tests/test_release_driver.py` 가 고치지 않은 채 통과한다. | 단위(지금 있는 시험) | PR1 |
| CJ17 | 모든 상태에서 `rcm check --json` 을 돌린다. 멀쩡함, FAIL 하나, warn 만, 닿지 않음, 설정된 서버 없음, 401, 모르는 프리셋, 옛 서버(CJ13 꼴), `--config` 를 준 경우다. | stdout 은 정확히 JSON 문서 하나다. 맨 위 키 집합(`check_version`, `ok`, `exit`, `presets`, `rows`)이 모든 상태에서 같다. `rows` 는 늘 목록이고 적어도 `python` 줄을 담는다. stderr 알림은 stderr 에 남는다. | 단위(`json.loads(stdout)`) | PR1 |
| CJ18 | warn 만인 서버, FAIL 하나인 서버, 멀쩡한 서버에서 JSON 판정과 종료 코드를 견준다. | `ok` 는 종료 코드가 0 일 때만 참이고 `exit` 는 종료 코드와 같다. warn 줄의 `state` 는 `warn` 이고 `ok` 와도 `fail` 과도 구별된다. warn 만이면 종료 0, FAIL 하나면 종료 1 이다. | 단위 | PR1 |
| CJ19 | 한 서버와 한 설정에서 `--json` 과 글 출력을 견준다. `--server auto` 로 찾은 서버(`(found on this network)`)도 넣는다. | 줄이 같고 차례가 같다. `state`(라벨을 소문자로 바꾼 것)와 설명 글도 같다. 한 줄씩 견준다. | 단위 | PR1 |
| CJ20 | 이름이 같은 줄이 여럿 나온다. 열린 그룹 홀드 둘이 `irreversible hold` 줄 둘을 만든다. | JSON 의 `rows` 항목 수가 글 출력의 줄 수와 같다. | 단위 | PR1 |
| CJ21 | CJ2 상태에서 `rcm check --json --preset app` 을 돌린다. | 종료 0. `presets` 는 `["app"]` 이다. `pools` 항목은 `state` 가 `warn`, `downgraded` 가 true 이고 설명 글은 원래 글에 덧붙임을 단 것이다. 본래 warn 인 줄은 `downgraded` 가 false 다. `ok` 는 참이다. | 단위 | PR1 |
| CJ22 | 로컬 줄이 나오는 `--json --config server.toml` 을 돌린다. 이어서 설정이 없거나 읽을 수 없는 경우를 돌린다. | 로컬 줄이 글 출력과 같은 등급으로 나온다. 읽을 수 없는 설정은 `server config` 줄 `fail` 과 종료 1 을 낸다. 데이터 폴더와 DB 는 바뀌지 않는다(앞뒤의 mtime 과 `PRAGMA user_version`). | 단위 | PR1 |
| CJ23 | `--preset app --config server.toml` 을 돌린다. 다른 레포의 `release <repo>` 줄이 FAIL 이다(그 프로필의 프리셋에 rcm 이 보내는 입력이 없음). 기본 풀 프리셋 `b` 의 `local preset tools` 항목이 이 셸에 없다. | 종료 0. 두 줄 모두 원래 글에 덧붙임을 단 `warn` 이다. 플래그 없는 `rcm check --config` 는 종료 1 이다. | 단위(후보 스크립트 꼴의 설정) | PR1 |
| CJ24 | 같은 설정이지만 FAIL 이 지목한 프리셋 자신의 것이다. 릴리스 프로필의 역할이 `app` 을 적거나, `app` 이 `repo = <그 레포>` 이거나, `app` 의 `local preset tools` 항목이 없다. | 종료 1 이고 줄은 `FAIL` 로 남는다(Q5 의 기본값). | 단위 | PR1 |
| CJ25 | 판이 섞인다. (a) 이 PR 의 클라이언트가 기준 빌드(v1.0.0)를 돌리는 시험 서버에 `rcm check --json --preset app` 을 돌린다. 클라이언트는 서버를 따라간다. (b) 기준 클라이언트가 이 PR 의 시험 서버에 `rcm check --preset app` 을 돌린다. | (a) stderr 에 argparse 메시지가 나오고 stdout 은 비며 종료 2 다(Q7 의 기본값). 종료 0 은 없다. `RCM_CLIENT_VERSION=installed` 를 주면 CJ13 처럼 돈다. (b) 기준 클라이언트가 이 판으로 따라가고 플래그가 돌며 멀쩡한 서버에서 종료 0 이다. (live) | 실기 · 시험 서버 둘, 기준 판과 이 PR 판의 wheel (live) | PR1 |
| CJ26 | 플래그 처리를 본다. `--preset app --preset app`, `--preset=app`, 값 없는 `--preset`(`--json` 과 함께도), `--preset ""`, `--preset "a b"` 를 돌린다. | 겹친 이름은 하나만 준 것과 출력도 종료도 같다. `=` 꼴이 돈다. 값이 없으면 stderr 에 사용법이 나오고 stdout 은 비며 종료 2 다. 빈 이름이나 띄어쓰기가 든 이름은 CJ5 의 `preset` 줄과 종료 1 을 낸다. | 단위 | PR1 |
| CJ27 | `rcm check --preset app --json` 이 읽기만 하는지 본다. | 잡이 생기지 않는다. `recheck` 도, GET 이 아닌 다른 요청도 서버에 닿지 않는다(대역이나 시험 서버의 요청 기록). | 단위(대역 서버의 요청 기록) | PR1 |
| CJ28 | 도움말과 문서를 본다. `rcm check --help`, `docs/commands.md` 와 `docs/commands.ko.md` 의 `rcm check` 행, 문서 잠금 시험이다. | `--help` 가 `--json` 과 `--preset`(여러 번)을 적는다. 두 안내서는 두 플래그를 적는다. 또 `--preset` 이 다른 프리셋의 실패를 `warn` 으로 보여 준다는 것과 종료 코드가 그대로라는 것을 말한다. `tests/test_docs_front_door.py` 가 통과한다. | 단위(문서 시험) | PR1 |
| CJ29 | 하류의 꼴을 처음부터 끝까지 돌린다. 시험 서버는 자기 설정과 포트와 `/tmp` 밖의 `data_dir` 을 쓴다. 풀 `linux` 의 진짜 `rcm worker` 를 `kill -9` 로 죽여 `down` 이 되게 한다. 서비스에 없는 `requires` 를 가진 기본 풀 프리셋 `b` 와 기본 풀 `gate` 를 둔다. `rcm check`, `--preset gate`, `--preset gate --json`, `--preset b` 를 돌린다. | 플래그 없음은 종료 1. `--preset gate` 는 `pools` 와 `service preset tools` 가 `warn` 이고 종료 0. `--json` 은 종료 0 과 올바른 문서 하나. `--preset b` 는 종료 1. (live) | 실기 · 시험 서버와 진짜 워커, kill -9 (live) | PR1 |
| CJ31 | 서버는 `lanes ≥ 1` 이다. 프리셋 `lx` 는 `pool = "linux"`, placement pool, `requires = ["cargo"]` 이고 서비스 환경에 cargo 가 없다. 그 밖의 실패는 없다. 플래그 없는 `rcm check --config server.toml` 을 돌린다. | `service preset tools` 줄이 `lx (missing cargo · pool linux)` 를 적고 `ok` 다. 종료 0. | 단위(`preset_env` 대역) | PR2 |
| CJ32 | 같은 서버에서 기본 풀 프리셋 `b` 에 cargo 가 없다. | `service preset tools` 줄은 지금처럼 `FAIL` 이고 종료 1 이다. | 단위 | PR2 |
| CJ33 | 프리셋 `lx`(`pool = "linux"`)의 도구가 이 셸에 없고 그 밖에 없는 것은 없을 때 `local preset tools` 를 본다. | 줄이 `lx (… missing · pool linux)` 를 적고 `ok` 다. 종료 0. | 단위 | PR2 |

Excluded (rare): `rcm check` 가 차례로 보내는 요청 사이에 서버가 프리셋을 다시 읽어 health · status · machines 의 답이 서로 어긋남 · ② · `git log -i --grep="rcm check"`(커밋 110개), CHANGELOG, `docs/acceptance/reports/` 검색 0건
Excluded (rare): 설정의 데이터 폴더가 읽기 전용 파일 시스템에 있고 서버에도 닿지 않을 때의 `--json --config` · ① · 같은 검색 0건

P5 의 실기 줄(live lane)에 표시한 행은 없다. CJ25 와 CJ29 는 PR1 의 P4(`live-verify`) 행이다. `(live)` 행은 32개 가운데 2개다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

`scripts/mutcheck.py` 에는 더하기만 한다. 이름을 확인했고 `m14-` 로 시작하는 변이는 아직 없다.

| 이름 | 경로 | 망가뜨리는 것 | 빨개져야 하는 행 |
|---|---|---|---|
| `m14-scope-unknown-downgraded` | `src/remote_ci_monitor/core/check_scope.py` | 귀속이 모름인 줄을 FAIL 로 두지 않고 낮춘다 | CJ8, CJ13 |
| `m14-scope-named-pool-ignored` | `core/check_scope.py` | 지목한 프리셋의 풀 필요 대상이 빈다 | CJ1, CJ10 |
| `m14-scope-named-tools-ignored` | `core/check_scope.py` | 도구 줄에서 지목한 대상을 필요 대상으로 보지 않는다 | CJ4, CJ24 |
| `m14-scope-global-row-downgraded` | `core/check_scope.py` | 대상이 없는 줄을 낮춘다 | CJ6, CJ7, CJ12 |
| `m14-scope-release-own-repo-downgraded` | `core/check_scope.py` | 레포 필요 대상을 셀 때 프로필 역할을 읽지 않는다 | CJ24 |
| `m14-unknown-preset-no-row` | `src/remote_ci_monitor/cli.py` | 모르는 이름이 와도 `preset` 줄을 더하지 않는다 | CJ5, CJ26 |
| `m14-capacity-named-unreachable-warn` | `core/check_scope.py` | `capacity.unreachable` 에 있는 지목한 프리셋이 warn 으로 남는다 | CJ9 |
| `m14-json-ok-ignores-fail` | `src/remote_ci_monitor/cli.py` | `ok` 를 warn 이 없는 줄만으로 셈하거나 늘 참으로 둔다 | CJ18 |
| `m14-other-pool-tools-still-fail`(PR2) | `src/remote_ci_monitor/cli.py` | 다른 풀 면제를 뺀다 | CJ31, CJ33 |
| `m14-default-pool-tools-exempt`(PR2) | `src/remote_ci_monitor/cli.py` | 면제가 기본 풀까지 덮는다 | CJ32 |

## 8. 개인정보 점검

- M14 는 `main` 릴리스로 끝난다. main PR 은 오너의 개인정보 점검을 거친다. 패턴은 레포 밖에 있고 메인 세션이 점검을 돌린다.
- 이 명세는 하류 프로젝트의 이름, 경로, 호스트, 프리셋 이름을 옮기지 않는다. 쓴 프리셋 이름은 일반 이름 `gate`, `app`, `b`, `cap`, `m`, `lx`, `nope` 와 이 레포의 예시 `linux-checks`(`examples/preset/linux-checks.toml`)다. 풀은 `default`, `linux`, `mac2` 다.
- CJ14 가 `--json` 이 토큰도 `pair_secret` 도 찍지 않는다는 것을 잠근다.

## 9. 위험

| 위험 | 막는 것 |
|---|---|
| `--preset` 모드가 지목한 프리셋에 필요한 실패를 낮춘다. 그러면 깨진 설정에서 게이트가 통과한다(틀린 종료 0) | 귀속을 알고 지목한 대상이 없을 때만 낮춘다. 모름과 공통 줄은 FAIL 로 남는다(§4.1). CJ1, CJ4, CJ8, CJ12, CJ13, CJ24 와 §7.2 의 변이 |
| 글 출력이 바뀌어 그 글을 읽는 쪽(후보 스크립트, 릴리스 드라이버, 인수 시험 스크립트)이 깨진다 | 플래그가 없으면 바이트까지 같다(§4.4). CJ15, CJ16 |
| 따라간 옛 클라이언트가 새 플래그를 받는다 | 종료 2(사용법)로 끝나고 0 은 없다(§4.6). CJ25(실기). 문서도 그렇게 말한다 |
| JSON 키가 머지 때 얼어붙는다 | `check_version` 1 을 두고 `doctor_version` 처럼 키를 더하기만 한다(§4.3) |
| PR1 이 변이 닻이 있는 `cmd_check` 를 고친다 | 줄 만드는 함수와 닻 줄은 그대로 둔다. `old` 글은 여전히 한 번만 나와야 한다(`scripts/mutcheck.py:32260`) |
| `--json` 의 stdout 이 엉뚱한 print 로 더러워지거나 새어 나온 오류로 빈다 | CJ17 이 나열한 모든 상태를 `json.loads` 로 돌린다 |
| PR2 가 진짜로 없는 도구를 숨긴다 | 로컬 레인이 돌리지 않는 풀의 프리셋만 면제한다(사실 9). CJ32 가 기본 풀의 FAIL 을 지킨다 |

## 10. 요청서에 돌려줄 것

PR1 이 릴리스되고 오너가 빌드 머신에 반영한 뒤에 하류 세션에 알린다. 알리는 글은 메인 세션이 그 프로젝트의 문서에 쓰고 여기서는 일반화해서 적는다. 알릴 내용은 넷이다.

- 게이트는 `rcm check --preset <그 게이트 프리셋>` 을 부를 수 있다.
- 글을 긁어 읽는 일을 멈추려면 `--json` 을 쓴다.
- 종료 코드는 「지목한 프리셋이 필요로 하는 것」을 뜻한다.
- 서버가 이 릴리스를 돌리기 전에는 두 플래그가 종료 2 로 끝난다.

근거는 §4.1, §4.3, §4.6 이다. 알리는 때는 반영 뒤이고 그 앞에는 알리지 않는다.

## 11. 결정 표

「오너 확인」 칸의 ⛔ 는 오너가 답해야 하는 결정이고 그 답 없이는 명세를 머지할 수 없다. 「추천」은 명세의 머지로 승인된다. 오너의 글자가 있는 것은 방향을 승인한 「그대로 가」 하나다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 707 | 범위 | `rcm check --preset NAME`(여러 번)과 `rcm check --json`. 플래그가 없으면 아무것도 바뀌지 않는다. 서버, DB, 와이어도 바뀌지 않는다 | 추천(방향은 승인됨: 「그대로 가」) | — |
| 708 | 다시 매기는 규칙 | 줄은 지금처럼 만든다. `--preset` 모드에서 FAIL 줄은 귀속을 알고 지목한 프리셋의 필요 대상을 담지 않을 때만 `warn` 이 된다. 글은 그대로 두고 ` · not needed by --preset <names>` 를 붙인다. 버린 안: 줄 지우기, 섞인 줄 나누기, `--repo` 플래그 | 추천 | 범위의 단위가 프리셋이다(Q10) |
| 709 | 그대로 두는 줄 | 프리셋 대상이 없는 모든 줄(사실 11)은 어느 모드에서나 지금 등급을 지킨다 | ⛔ Q4 | — |
| 710 | pools | `pool` placement 인 지목한 프리셋의 `pool` 이 필요 대상이다. 덧붙은 `pools` 는 아니다. `any-capable` 프리셋은 `capacity` 로 판정한다. null 은 FAIL 로 남는다 | ⛔ Q6 | — |
| 711 | 돌 곳이 없는 지목 프리셋 | 지목한 프리셋이 `capacity.unreachable` 에 있으면 `capacity` 줄이 FAIL 이다. `placement` 줄은 warn 으로 남는다 | ⛔ Q3 | 플래그 없는 모드보다 엄하다 |
| 712 | 모르는 프리셋 이름 | 모르는 이름마다 서버의 프리셋을 나열한 `preset` FAIL 줄 하나, 종료 1. `/api/status` 를 읽지 못했으면 그 줄은 없다 | ⛔ Q2 | — |
| 713 | JSON 꼴 | §4.3: `check_version` 1, `ok`, `exit`, `presets`, `rows[{name, state, detail, downgraded}]`, 소문자 state, 차례 있는 목록 | ⛔ Q1 | — |
| 714 | 종료 코드 | 그대로 0 / 1 / 2. 닿지 않음, 401, 서버 없음은 `--json` 에서도 1 | ⛔ Q8 | — |
| 715 | 판이 섞일 때 | 코드는 고치지 않는다. 따라간 옛 클라이언트는 종료 2 다. 문서는 서버가 이 릴리스를 돌린 뒤에 플래그를 쓰거나 클라이언트를 고정하라고 말한다 | ⛔ Q7 | — |
| 716 | 글 출력 | 플래그가 없으면 바이트까지 같다. `--preset` 에서는 낮춘 줄에 라벨과 덧붙임이 바뀌고 붙으며 `preset` 줄은 `presets` 뒤에 나온다 | 추천 | — |
| 717 | 두는 곳 | 순수 모듈 `core/check_scope.py`. 지금의 줄 만드는 함수는 그대로다. 버린 안: 그 함수들이 대상을 돌려주게 하기 | 추천 | — |
| 718 | 도구 줄 둘의 다른 풀 프리셋 | PR2: `· pool <name>` 을 붙여 적고 줄을 실패시키지 않는다(플래그 없는 모드도) | ⛔ Q9 | 요청에 없음 |
| 719 | 얼린 계약 | §4.7 | 추천 | — |
| 720 | 릴리스 귀속 | 지목한 프리셋이 그 레포의 프로필 역할에 있거나 `repo = <repo>` 이면 `release <repo>` 줄은 지목한 프리셋의 것이다 | ⛔ Q5 | — |
| 721 | 범위의 단위 | 프리셋 단위다. 같은 레포의 다른 프리셋도 「다른 것」이다 | ⛔ Q10 | 요청은 「다른 레포」라고 한다 |
| 722 | PR 분할과 순서 | §5: PR0, PR1, PR2 차례(PR2 는 Q9 = 넣는다일 때만) | 추천 | — |
| 723 | 검사 레인 | PR1 full, PR2 short | ⛔ 레인 질문 | — |

### 11.1 오너에게 물을 것

결정 페이지에 올릴 질문이다. 기본값은 이 명세가 권하는 답이다. E1 과 E2 는 오너가 아니라 메인 세션이 채울 바깥 사실이다.

| id | 종류 | 질문 | 선택지 | 기본값 | 까닭 |
|---|---|---|---|---|---|
| Q1 | POLICY | `rcm check --json` 은 어떤 꼴을 찍나? | a: §4.3 의 꼴(`check_version`, `ok`, `exit`, `presets`, `name` `state` `detail` `downgraded` 로 된 차례 있는 `rows`, 소문자) · b: 같되 글 출력 라벨에 맞춘 대문자 `FAIL`/`OK`/`WARN` · c: 줄 이름을 키로 한 객체 | a | doctor 의 JSON 이 이미 `doctor_version`, `exit`, 소문자 state 를 쓴다(`docs/operating.md:621-627`). 줄 이름이 겹치므로(`irreversible hold`) c 는 줄을 잃는다. 머지 때 얼어붙는다 |
| Q2 | POLICY | 모르는 `--preset` 이름의 종료 코드는? | a: `preset` FAIL 줄과 1 · b: 2(사용법) | a | rcm 은 서버에 물은 뒤에야 이름을 모른다는 것을 안다. 2 는 서버에 닿지도 않는 경우의 코드다(`docs/commands.md:80`). `check` 의 계약은 0/1 이다 |
| Q3 | POLICY | `--preset` 모드에서 지금 돌릴 머신이 없는 지목 프리셋은 FAIL 인가? | a: 서버의 `capacity.unreachable` 이 그 이름을 적으면 FAIL(placement 줄은 warn 으로 남음) · b: 지금의 warn 을 지킨다 | a | 플래그 없는 모드에서는 다른 프리셋이 아직 돌 수 있어서 warn 으로 보인다(`cli.py:4680-4681`). 그 프리셋을 지목한 게이트에서 b 는 잡이 시작할 수 없는 프리셋을 통과시킨다. 참고: checked 프리셋에서는 아직 기다리는 검사도 unreachable 로 센다(`capabilities.py:1718-1722`) |
| Q4 | POLICY | `--preset` 모드에서 지금 등급을 지키는 줄은? | a: 프리셋이나 레포 대상이 없는 모든 줄(python, client config, server, server identity, client, token, presets, timezone, storage, shelf, server config, local data dir, local presets, local shelf, local rcmw, git) · b: `storage` 와 `shelf` 도 낮춘다 | a | 모든 프리셋이 이 줄들을 필요로 한다. 요청은 다른 레포나 프리셋의 실패만 경고로 옮긴다 |
| Q5 | POLICY | `release <repo>` 줄은 언제 지목한 프리셋의 것인가? | a: 지목한 프리셋이 그 레포의 릴리스 프로필 역할에 있거나 지목한 프리셋이 `repo = <repo>` 일 때 · b: `repo = <repo>` 일 때만 | a | 게이트 같은 트리 프리셋은 흔히 `repo` 가 없지만 프로필은 그 프리셋을 `gate` 역할에 적는다(`config.py:247`) |
| Q6 | POLICY | `pool` 과 덧붙은 `pools` 가 있는 지목 프리셋은 어느 풀이 살아 있어야 하나? | a: `pool` 만(보통의 `rcm run` 이 쓰는 것). 죽은 덧붙은 풀은 warn 으로 보인다 · b: 모두 | a | `pools` 는 「extra pools a session may choose with --pool」이다(`docs/configuration.md:49`) |
| Q7 | POLICY | 새 클라이언트가 옛 서버에 이 플래그를 쓰면 어떻게 되나? | a: 코드는 그대로다. 따라간 옛 클라이언트가 종료 2 로 끝난다. 문서는 서버가 이 릴리스를 돌린 뒤 플래그를 쓰거나 `--no-follow` / `RCM_CLIENT_VERSION=installed` 로 고정하라고 말한다 · b: 이 플래그를 준 `check` 는 서버를 따라가지 않는다 | a | b 는 명령 하나를 위해 따라가기 표(`follow.py:83-99`)를 바꾼다. 종료 2 는 통과로 잘못 읽히지 않는다 |
| Q8 | POLICY | `--json` 에서도 닿지 않는 서버는 종료 1 인가? | a: 플래그 없는 `rcm check` 처럼 1 · b: `rcm eta`/`jobs`/`top` 처럼 3(모름) | a | `rcm check` 는 「any FAIL exits 1」을 문서에 적었다(`docs/commands.md:26`). b 는 한 모드를 위해 얼린 종료 코드를 바꾼다 |
| Q9 | POLICY | 서버의 로컬 레인이 돌리지 않는 풀의 프리셋 때문에 `service preset tools` 와 `local preset tools` 가 실패하는 일을 없앨까(플래그 없는 모드도)? | a: PR2 로 넣는다(`· pool <name>` 을 붙여 적고 줄을 실패시키지 않음) · b: M14 에 넣지 않는다(후속 메모를 남김) | a | 서버는 모든 프리셋의 도구를 재지만(`server.py:6996-7013`) 로컬 레인은 기본 풀만 돌린다(`server.py:1719-1721`). 이 레포의 `linux-checks` 예시 때문에 `cargo` 가 없는 코디네이터는 모두 `rcm check` 에서 실패한다. 요청에 없고 플래그 없는 모드를 바꾼다 |
| Q10 | POLICY | `--preset` 에서 같은 레포의 다른 프리셋은 「다른 것」인가? | a: 그렇다. 프리셋 단위 · b: 아니다. 다른 레포의 실패만 경고가 된다 | a | 오너는 프리셋마다 하는 검사를 요청했다. b 는 실패하는 모든 프리셋의 레포를 알아야 하는데 `repo` 는 선택 키라서 레포가 없는 프리셋이 많다 |
| LANE | POLICY | PR 마다의 검사 레인 | PR1 full · PR2 short(§5 대로) | PR1 full, PR2 short | §5 의 검사 레인 칸 |
| E1 | EXTERNAL | 오너가 「그대로 가」로 승인한 계획의 글 그대로. 머리말에 쓴다 | 메인 세션이 붙인다 | — | in 파일에는 영어 설명만 있다(10 ~ 11줄). 이 명세의 재료를 막지는 않는다 |
| E2 | EXTERNAL | 하류의 `linux-checks` FAIL 은 어느 줄에서 났나(`service preset tools` 인가 `machines` 인가)? | 메인 세션이 하류 게이트 로그를 읽는다 | — | 설계는 둘 다 덮는다(사실 6, 8, 9). 이 답에 따라 Q9 하나로 플래그 없는 모드의 하류 경우가 풀리는지가 정해진다. 막지는 않는다 |

## 12. 격리 반박에서 바뀐 것

1판이라서 검증 라운드는 아직 없다. 아래는 `scenario-author` 의 표(`.verify/handoff/m14/scenario-table.md`)에서 바꾼 행이다.

| 행 | 바꾼 것 | 까닭 |
|---|---|---|
| CJ2, CJ29 | 하류 프로젝트의 이름을 「하류의 경우」와 「하류의 꼴」로 바꿨다 | 공개 레포다(`workplan` §0) |
| CJ3, CJ4, CJ23, CJ29 | 실패하는 도구 프리셋을 `linux` 풀의 `linux-checks` 대신 기본 풀 프리셋 `b` 로 바꿨다 | Q9 = 넣는다(PR2)이면 `linux` 풀 프리셋은 이제 플래그 없는 모드를 실패시키지 않는다. 행은 어느 답에서나 맞아야 한다 |
| CJ5, CJ6, CJ7, CJ13 | 「`--json` 과 함께」 구절을 CJ17 로 옮겼다. CJ17 은 이제 옛 서버 상태도 적는다 | 행 하나에 관찰할 결과 하나다. 「늘 문서 하나」라는 결과는 CJ17 이 맡는다 |
| CJ9, CJ10, CJ25, CJ17, CJ21 | `undecided (owner)` 를 Q3, Q6, Q7, Q1 의 기본값에서 나오는 결과로 바꿨다 | 행에는 관찰할 결과가 있어야 한다. 결정 페이지의 답이 다르면 승인 전에 행을 바꾼다 |
| CJ15 | 「golden.check.txt still passes」를 CJ16 으로 옮겼다 | 지금 글을 읽는 쪽은 CJ16 이 맡는다 |
| CJ30 | 뺐다. ID 는 쓰지 않은 채 두고 번호를 다시 매기지 않는다 | 행의 글 자체가 LIVE_FORBIDDEN 이다. 하류의 진짜 게이트를 운영에 대고 돌리는 일은 하지 않는다. 대신 CJ29 가 시험 서버에서 같은 꼴을 본다(`edge-scope.md` «Live lane»: 실기 줄은 시험 서버에서만 돈다) |
| CJ31 ~ CJ33 | plan-lead 가 더했다 | PR2(Q9)에는 작성자의 행이 없다. Q9 는 작성자의 표가 나온 뒤에 사실 9 에서 나왔다 |

뺀 경계의 줄에서는 작성자가 적은 「reports not searched」를 plan-lead 의 검색(사실 22)으로 바꿨다.

## 13. 구현하며 바뀐 것 (Changed while implementing)

비어 있다. 명세가 승인된 뒤 메인 세션만 이 절을 채운다.
