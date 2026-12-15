# M14 작업 명세: `rcm check` 의 `--preset` 과 `--json`

> 이 문서는 M14 의 작업 명세 4판이다. 1라운드부터 3라운드까지 격리 검증의 지적을 반영했다(§12). 결정의 기본값은 바꾸지 않았다.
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
> 기준 커밋은 `8d0857d92e18458bb1fd286af41e6f8d64c7e37e` 다. 명세를 시작할 때의 origin/dev 이고 `git rev-parse HEAD origin/dev` 로 확인했다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. 명세 PR 의 head `25552563` 도 코드가 같다. 두 커밋 사이의 `git diff --stat` 에는 `docs/m14-workplan.md` 하나만 나온다. 사실 15 와 27 은 그 head 에서 다시 확인했고 사실 28 은 거기서 쟀다. 4판에서 새로 적은 `파일:줄` 은 `cd520a6d` 에서 읽었다. `config.py:767-785`, `config.py:991`, `config.py:1098-1104`, `core/status.py:534`, `cli.py:4709`, `cli.py:4748`, `cli.py:5065`, `cli.py:5198`, `docs/configuration.md:965-967` 이 그렇다. 이 커밋도 코드가 `8d0857d9` 와 같다. `8d0857d9` 와 `cd520a6d` 사이의 `git diff --stat` 에도 `docs/m14-workplan.md` 만 나온다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 `cli.py` 처럼 적기도 한다.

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

`--json` 은 같은 줄을 JSON 문서 하나로 찍는다(`check_version` 1). `cmd_check` 밖으로 오류가 새어 나오지 않는 실행이면 종료 코드는 두 모드 모두 지금과 같다. 0 은 FAIL 없음, 1 은 FAIL 이 하나 이상, 2 는 사용법 오류다. 지금 `cmd_check` 밖으로 오류가 새어 나오면 세 가지로 끝난다(사실 15). rcm 이 받지 않는 예외는 traceback 과 종료 1 로 끝난다. 새어 나온 `ClientError` 나 `sqlite3.Error` 는 종료 3 이다. 다만 기준 커밋에서 그 길에 닿는 입력은 찾지 못했다. Ctrl-C 는 종료 130 이다. `--json` 을 주면 새어 나온 오류를 받아 문서를 찍는 처리(catch-all, 결정 725, 확정 Q11)가 대신 `check` `fail` 줄로 끝나는 문서 하나를 찍고 종료 1 로 끝낸다. Ctrl-C 는 130 그대로다. 플래그가 없으면 `rcm check` 가 찍는 글, 종료 코드, 보내는 요청이 모두 지금과 같다(PR1). 예외는 PR2(결정 718) 하나이고 오너가 Q9 에 「넣는다」고 답할 때만 생긴다. 그러면 플래그 없는 `rcm check` 도 서버의 로컬 레인이 돌리지 않는 풀의 프리셋 때문에 `local preset tools` 와 `service preset tools` 를 실패시키지 않는다. 서버와 DB 와 와이어는 바뀌지 않는다.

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
| 오너 | 결정 페이지(Q1 ~ Q11, 검사 레인)에 답한다. 늘 하던 대로 릴리스를 빌드 머신에 반영한다 |
| 메인 세션 | E1(승인된 계획의 글을 붙인다), E2(하류의 `linux-checks` 실패가 어느 줄에서 났는지 하류 게이트 로그로 확인한다), 결정 페이지, §13 |

## 3. 실측과 코드 제약

이 절의 사실은 모두 `8d0857d92e18458bb1fd286af41e6f8d64c7e37e` 에서 코드를 읽고 적었다. 사실 15 · 27 · 28 은 코드가 같은 명세 PR head `25552563` 에서 다시 읽거나 쟀다. 운영의 수치는 하나도 쓰지 않았고 필요하지도 않다. 오른쪽 칸은 그 사실이 설계에 미치는 것이다. 본문은 「사실 9」처럼 번호로 가리킨다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| 1 | 지금 `rcm check` 의 자기 옵션은 `--config` 하나다(`src/remote_ci_monitor/cli.py:7403-7406`). 여기에 클라이언트 공통 옵션 넷 `--server` · `--token` · `--client-config` · `--no-follow` 가 붙는다(`cli.py:6997-7010`) | `--preset` 과 `--json` 은 새 CLI 계약이다. 줄임 `--p` 는 `--preset` 으로, `--j` 는 `--json` 으로 하나씩만 풀린다. `--c` 는 이미 `--config` 와 `--client-config` 사이에서 모호하다 |
| 2 | `cmd_check`(`cli.py:5063-5229`)는 `(name, ok, detail)` 줄을 모은다. `ok` 가 True 면 ok, False 면 FAIL, None 이면 warn 이다(`cli.py:5064-5065`). 모은 줄은 `f"{label}  {name:<13} {detail}"` 꼴로 찍는다. 라벨은 `"ok "` · `"warn"` · `"FAIL"` 이고 FAIL 줄이 하나라도 있으면 1 을 돌려준다(`cli.py:5225-5229`) | 범위를 좁히는 일은 다 만든 줄의 등급을 다시 매기는 일이다. 줄 목록과 이름과 차례는 그대로다. JSON 은 같은 목록을 찍는 둘째 출력이다 |
| 3 | `--config` 가 없어도 `cmd_check` 는 `load_server_config(named, check_tools=False)` 로 서버 설정을 읽는다(`cli.py:5074`). `find_server_config(None)` 은 `$RCM_CONFIG`, `./rcm.toml`, `$XDG_CONFIG_HOME/rcm/server.toml`, `~/.config/rcm/server.toml` 로 물러나 찾는다(`src/remote_ci_monitor/config.py:688-705`). 그 설정에 경로가 있으면 로컬 줄을 찍는다. 로컬 줄은 `local data dir`, `public url`, `local presets`, `local shelf`, `local rcmw`, `local preset tools`, `service preset tools`, `git`, `release <repo>` 다(`cli.py:5197-5222`) | 빌드 머신의 세션은 플래그 없는 `rcm check` 에서도 서버의 로컬 줄을 받는다. 공유 머신의 하류 게이트는 이 길로 다른 레포의 `release <repo>` 줄과 다른 프리셋의 도구 줄을 본다. 범위를 좁히는 규칙은 이 줄들도 덮어야 한다 |
| 4 | `pools` 줄(`_pools_row`, `src/remote_ci_monitor/cli.py:4573-4631`)은 `/api/health.pools_without_workers` 가 비어 있지 않으면 FAIL 이다(`cli.py:4627-4628`). 그 값이 목록이 아니어도 FAIL 이다. null 은 서버가 알 수 없었거나 요청이 실패했다는 뜻이다(`cli.py:4615-4621`, 닻 `mutcheck: check-pools-null-as-ok` 는 `cli.py:4620`). `_pools_row` 는 `/api/health` 를 스스로 한 번 더 가져온다(`cli.py:4617`, `dead = client.health().get("pools_without_workers", [])`). `cmd_check` 가 먼저 받아 `health_body` 로 둔 답(`cli.py:5129-5130`)과는 따로다. 서버는 등록된 워커가 모두 내려간 풀과, 등록된 워커 없이 잡이 기다리는 풀을 이 목록에 넣는다. 기본 풀은 서버에 로컬 레인이 없을 때만 넣는다(`src/remote_ci_monitor/remote_workers.py:745-766`) | 실패의 대상은 풀 이름이고 null 은 FAIL 로 남는다. 귀속은 그 줄이 등급을 매긴 바로 그 답을 읽어야 한다. 그래서 `--preset` 모드에서는 받아 둔 답을 넘겨준다(§4.1, 결정 724) |
| 5 | `capacity` 줄(`cli.py:4647-4681`)은 `reachable == 0` 이면 FAIL 이다. 머신이 없는 프리셋이 일부만 있으면 `capacity.unreachable` 을 적은 warn 이다. 값이 null 이거나 꼴이 틀리면 `lanes = 0` 에서는 FAIL 이고 그 밖에서는 warn 이다. 키가 없는 옛 서버에서는 줄이 없다. `capacity()` 는 지금 살아 있는 머신이 없는 프리셋을 모두 적는다(`src/remote_ci_monitor/capabilities.py:1744-1755`). `checks` 가 없는 `pool` 프리셋에게 이것은 그 풀에 살아 있는 머신이 없다는 뜻이다(`capabilities.py:1715-1717`) | `unreachable` 에 지목한 프리셋이 있으면 그것은 지목한 프리셋에 관한 사실이다(Q3) |
| 6 | `machines` 줄(`_machines_check_row`, `cli.py:3454-3503`)은 어떤 머신의 검사가 `failed` 상태이거나 `needed` 검사에 `recheck_needed` 가 있으면 FAIL 이다(`cli.py:3479-3495`, `cli.py:3503`). 항목마다 `c.get('preset')` 으로 이름을 붙인다. 그 전에 `lanes = 0` 인 `@local` 을 뺀다(`cli.py:3461`). 목록은 `_machine_check_rows`(`cli.py:3506-3523`)가 안에서 `/api/machines` 를 가져와 만든다(`cli.py:3512`, `_machines_doc` 를 거친다, `cli.py:3224-3231`). 404 면 줄이 없고(`cli.py:3514-3515`) 그 밖의 오류면 `machines` warn 이다(`cli.py:3516`). `cmd_check` 는 그 목록을 받아 두지 않는다(`cli.py:5174`) | 대상은 검사 프리셋의 이름이다. 지목한 프리셋의 필요 대상은 그 프리셋 자신과 그 `checks` 다. 목록은 GET 을 한 번 더 하지 않고 귀속까지 가야 한다(§4.2, 결정 724) |
| 7 | `placement` 줄(`cli.py:3529-3571`)은 FAIL 이 되지 않는다. capable 프리셋이나 checked 프리셋에 맞는 머신이 없으면 `None`, 곧 warn 이다(`cli.py:3571`). `irreversible hold` 줄은 늘 warn 이다(`cli.py:896-912`). `supersede`(`cli.py:877-889`)와 `notify`(`cli.py:4976-4993`)도 그렇다 | 낮추기는 FAIL 줄만 다시 매기므로 이 줄들은 어느 모드에서나 지금 등급을 지킨다. Q3 도 이 줄들을 바꾸지 않는다. Q3 a 는 지목한 프리셋이 `capacity.unreachable` 에 있을 때 `capacity` 줄(사실 5)을 FAIL 로 바꾸고 `placement` 줄은 warn 으로 남긴다(결정 711) |
| 8 | `local preset tools`(`cli.py:4684-4718`)와 `service preset tools`(`cli.py:4721-4756`)는 모든 프리셋을 한 줄에 담는다. `any-capable` 이 아닌 프리셋 하나라도 도구가 없으면 FAIL 이다. service 줄은 `env_passthrough` 이름이 없어도 FAIL 이다(`cli.py:4713`, `cli.py:4752`). `any-capable` 프리셋은 `· any machine` 을 붙여 적고 줄을 실패시키지 않는다(`cli.py:4709-4712`, `cli.py:4748-4751`). `lanes = 0` 이면 두 줄 모두 `NO_LOCAL_LANES_TEXT` 를 적고 ok 다(`cli.py:4695-4697`, `cli.py:4737-4739`) | 한 줄에 여러 프리셋이 섞이므로 `--preset` 모드에서는 줄을 통째로 매길 수 없다. 대상은 프리셋 이름이다 |
| 9 | 서버는 `requires` 나 `env_passthrough` 를 선언한 모든 프리셋의 `preset_env` 를 잰다. 풀은 따지지 않는다(`src/remote_ci_monitor/server.py:6980-7014`). 항목마다 `missing_passthrough`, `missing_tools`, `digest` 만 있고 풀은 없다(`server.py:7003-7013`). 서버의 로컬 레인은 기본 풀의 레인으로만 센다(`server.py:1719-1721`, `pool_lanes`). `/api/status` 의 프리셋은 `pool`, `pools`, `placement` 를 싣는다(`src/remote_ci_monitor/core/status.py:528-534`). `_service_preset_env_row` 가 건너뛰는 `capable` 집합은 로컬 서버 설정으로 만든다(`cli.py:5212-5215`). 이 레포의 예시 `examples/preset/linux-checks.toml:20-31` 은 `pool = "linux"` 이고 `requires` 에 `cargo` 가 들어 있다. `rcm doctor` 는 이미 `pool` 도 `pools` 도 그 머신의 풀과 맞지 않는 프리셋을 `other_pool` 로 분류한다. 서버가 `pool` 이나 `pools` 를 보내지 않으면 모름으로 분류한다(`src/remote_ci_monitor/core/doctor.py:407-417`) | `lanes` 가 1 이상이고 `cargo` 가 없는 코디네이터에서는 플래그 없는 `rcm check` 가 `service preset tools` 를 실패시킨다. 그 프리셋의 잡은 거기서 돌지 않는다(Q9, PR2). PR2 는 풀을 `/api/status` 의 답, 곧 서버가 보는 값에서 가져오고 doctor 의 규칙을 베낀다(§4.5) |
| 10 | `release <repo>` 줄(`cli.py:4801-4887`)은 프로필에 문제가 있으면 FAIL 이다. 필수 역할이 없거나, 프리셋을 찾지 못했거나, 프리셋에 rcm 이 보내는 입력이 없거나, 기본 모드가 irreversible 인 경우 등이다. `RELEASE_ROLES` 에는 `gate` 가 있다(`config.py:247`) | 릴리스 줄은 레포에 속한다. 지목한 프리셋이 프로필의 역할에 있거나 그 프리셋의 `repo` 가 그 레포면 그 줄은 지목한 프리셋의 것이 된다(Q5) |
| 11 | 프리셋이나 레포 대상이 없는 줄이다. §4.1 의 여섯 줄(`pools`, `capacity`, `machines`, `local preset tools`, `service preset tools`, `release <repo>`)을 뺀 `rcm check` 의 모든 줄이 여기에 든다. `python`(`cli.py:4527-4533`), `client config`(`cli.py:5081`), `server`(`cli.py:5092`, `5099`, `5107`, `5132-5138`, `5154`), `server identity`(`cli.py:695-706`), `token`(`cli.py:5155-5164`), `presets`(`cli.py:5166-5168`, `5191`), `client`(`min_client_version` 아래면 FAIL, `cli.py:846-856`), `cancel`(ok 만, `cli.py:859-874`), `supersede`(warn 만, `cli.py:877-890`), `irreversible hold`(warn 만, `cli.py:893-912`), `advertise`(warn 만, `cli.py:5149-5152`), `timezone`(`cli.py:5173`), `placement`(ok 나 warn 만, `cli.py:3529-3571`), `storage`(`src/remote_ci_monitor/core/render_text.py:194-258`), `notify`(warn 만, `cli.py:4976-4993`), `shelf`(`render_text.py:387-423`), `server config`(포트 줄은 warn, `_config_port_row`, `cli.py:5034-5060`, 붙이는 곳 `cli.py:5192-5193`. 설정 오류 줄은 FAIL, `cli.py:5223-5224`), `local data dir`(`cli.py:5204`), `public url`(ok 나 warn, `cli.py:4890-4896`), `local presets`(ok 나 warn, `cli.py:4899-4913`), `local shelf`(`cli.py:4940-4973`), `local rcmw`(`src/remote_ci_monitor/worker_binaries.py:289-312`), `git`(`cli.py:5674-5692`) | 이 줄들은 어느 모드에서나 지금 등급을 지킨다(Q4, 결정 709) |
| 12 | `/api/status` 는 이미 프리셋마다 `repo`, `pool`, `pools`, `placement`(`"any-capable"` / `"pool"`), `checks` 를 싣는다(`src/remote_ci_monitor/core/status.py:521-535`). `/api/health` 는 `pools_without_workers`, `capacity`, `preset_env` 를 싣는다(`server.py:7096-7148`). `/api/machines` 는 머신마다 `preset` 이 든 `checks[]` 를 싣는다 | 서버에 새 필드가 필요 없다. 와이어, 스키마, DB 가 바뀌지 않는다 |
| 13 | `rcm check` 는 서버의 판을 따라간다. `check` 는 `NO_FOLLOW_COMMANDS` 에 없고(`src/remote_ci_monitor/follow.py:83-99`) 「fresh」로 따라간다(`cli.py:7665-7676`). 따라간 프로세스는 같은 argv 를 서버의 클라이언트로 다시 실행한다 | M14 보다 옛 서버에서는 따라간 옛 클라이언트의 argparse 가 `--preset` 과 `--json` 을 종료 2(사용법)로 거절한다. 종료 0 이 되는 일은 없다(§4.6, Q7). `--no-follow` 나 `RCM_CLIENT_VERSION=installed` 를 주면 설치된 클라이언트가 돈다(`docs/commands.md:105-109`) |
| 14 | `follow.prescan` 은 설치된 파서의 긴 옵션을 읽는다(`cli.py:7600-7609`, `follow.py:372-459`). 값을 받지 않는 옵션 가운데 추적하지 않는 것은 건너뛴다. 그 뒤의 값 토큰도 `--` 로 시작하지 않으면 건너뛴다 | `--preset NAME` 과 `--json` 을 더해도 따라가기에서 고칠 것이 없다 |
| 15 | `_main`(`cli.py:7713-7730`)은 명령 밖으로 새어 나온 예외를 이렇게 바꾼다. `SystemExit` 는 그 코드로 끝난다(`cli.py:7715-7716`). `KeyboardInterrupt` 는 stderr 의 `interrupted` 와 종료 130 이다(`cli.py:7717-7719`). `ClientError` 는 먼저 `_pair_client_fail`(`cli.py:674-692`)을 거친다. 짝지은 클라이언트의 J2/J3 이면 2 나 3 이고 그 밖에는 stderr 의 `e.message` 와 종료 3 이다(`cli.py:7720-7725`). `sqlite3.Error` 는 stderr 한 줄과 종료 3 이다(`cli.py:7726-7730`). 그 밖의 예외는 받지 않는다. Python 이 traceback 을 찍고 콘솔 스크립트 `rcm = "remote_ci_monitor.cli:main"`(`pyproject.toml:40`)은 종료 1 로 끝난다. `cli.py:7727-7728` 의 주석이 이 결과를 적어 두었다. `cmd_check` 는 요청마다 `ClientError` 를 그 자리에서 받는다. `client.health()` 는 `cli.py:5153`, `whoami` 는 `cli.py:5161`, status 묶음(`status`, `_pools_row`, `_capacity_row`, `_machine_check_rows`, storage, notify, shelf)은 `cli.py:5190` 에서 받는다. `_pools_row` 는 자기 `health()` 오류를 스스로 삼키고(`cli.py:4615-4619`) `_machine_check_rows` 도 그렇다(`cli.py:3511-3516`). 짝지은 클라이언트의 hello 는 예외가 아니라 줄이 된다(`_identity_row`, `cli.py:5114`, `695-706`). `PairUnverified` 는 `ClientError` 이므로(`src/remote_ci_monitor/client.py:414`) 이 처리기들에서 FAIL 줄이 되고 `rcm check` 에서는 `_pair_client_fail` 에 닿지 않는다. `_shelf_rows_ro` 는 자기 `sqlite3.Error` 를 받는다(`cli.py:4936`). 그래서 `25552563` 에서 찾은 어떤 입력도 `ClientError` 나 `sqlite3.Error` 를 `cmd_check` 밖으로 내보내지 않는다. `_main` 의 3 과 짝지은 클라이언트의 2/3 에 `rcm check` 는 닿지 않는다. 모든 처리기 밖에 있으면서 시험이 `ClientError` 를 던지게 할 수 있는 호출은 `client = _client_for(cfg)`(`cli.py:5105`) 하나이고 monkeypatch 로만 된다. `ClientError` 가 아닌 예외는 새어 나온다. `/api/health` 가 200 과 객체가 아닌 본문으로 답하면 `h.get("ok")`(`cli.py:5131`)에서 `AttributeError` 가 난다. `health_body` 는 그 앞의 `cli.py:5130` 에서 이미 `{}` 로 정해졌다. `whoami` 답에 `name` 이 없으면 `cli.py:5159` 에서, status 프리셋에 `name` 이 없으면 `cli.py:5167` 에서 `KeyError` 가 난다. `/api/machines` 로는 새어 나오지 않는다. `_machines_doc` 가 틀린 꼴을 빈 목록으로 바꾸기 때문이다(`cli.py:3224-3231`) | `--json` 의 catch-all(결정 725, 확정 Q11)은 실제로 새는 자리에서 시험하고(CJ41 a) `ClientError` 갈래는 바꿔 끼운 `_client_for` 로 시험한다(CJ41 b). 짝지은 클라이언트를 따로 다루지 않는다. Ctrl-C 는 받지 않는다(CJ41 c) |
| 16 | JSON 의 집안 꼴은 이렇다. `_print_json` 은 `ensure_ascii=False` 로 압축한 JSON 을 찍는다(`cli.py:733-734`). `rcm doctor --json` 은 판 키 `doctor_version` = 1 과 `exit` 키를 쓰고 줄의 `state` 값은 소문자 `ok` `warn` `fail` 이다. 키는 늘 모두 싣고 모르는 값은 `null` 이며 「a later version only adds keys」라고 적었다(`src/remote_ci_monitor/doctor.py:2236-2252`, `src/remote_ci_monitor/core/doctor.py:26`, `docs/operating.md:621-627`) | Q1 의 기본값은 이 꼴을 따른다 |
| 17 | 문서에 적힌 `rcm check` 의 종료 코드는 「any `FAIL` exits 1」이다(`docs/commands.md:26`, `docs/commands.ko.md:25`). 사용법 오류는 종료 2 다(`docs/commands.md:80`). `rcm eta` · `jobs` · `top` 은 서버에 닿지 않으면 종료 3 이다(`docs/commands.md:88-89`) | Q8 은 1 을 지킨다 |
| 18 | 문서 잠금이 있다. 모든 명령의 모든 옵션이 `docs/commands.md` 와 `docs/commands.ko.md` 두 명령 표에 있어야 한다(`tests/test_docs_front_door.py:234-249`). 두 표의 첫 칸은 서로 같아야 한다(`tests/test_docs_front_door.py:159-171`) | PR1 은 같은 PR 에서 두 안내서의 `rcm check` 행을 고친다 |
| 19 | 플래그 없는 `rcm check` 의 글을 읽는 쪽이 셋 있다. 스토어 연결 후보 스크립트가 줄을 파싱한다(`src/remote_ci_monitor/skills/rcm-store-connect/templates/rcm_candidate.py:605-616`, 골든 `tests/fixtures/rcm_candidate/golden.check.txt`). 릴리스 드라이버는 종료 코드만 쓴다(`src/remote_ci_monitor/skills/rcm-release-driver/templates/release_driver.sh:155`). `scripts/acceptance/` 아래의 인수 시험 스크립트는 그 글을 grep 한다 | 플래그 없는 출력은 바이트까지 같아야 한다(CJ15, CJ16) |
| 20 | 변이 도구 `scripts/mutcheck.py:32260` 은 `old` 글이 정확히 한 번 나오지 않는 변이를 거절한다. `cmd_check` 안의 닻(anchor)은 `check-config-discovers`(`cli.py:5085`, `scripts/mutcheck.py:17962-17964`)와 `check-config-port-row-silent`(`cli.py:5192`, `scripts/mutcheck.py:17988-17990`)다. `_pools_row` 에는 `check-pools-null-as-ok`(`cli.py:4620`, `scripts/mutcheck.py:20130-20132`)가 있고 `_capacity_row` 에는 `m5t-lanes-zero-capacity-null-hidden`(`scripts/mutcheck.py:5899-5912`)이 있다 | PR1 은 지금의 줄 만드는 함수와 그 줄들을 그대로 두고 귀속을 옆에 더한다(§4.2). `scripts/mutcheck.py` 에는 더하기만 한다 |
| 21 | `rcm check` 는 읽기만 한다. GET 만 보내고(`health`, `whoami`, `status`, `/api/machines`) 로컬 DB 는 `mode=ro` 로 연다(`cli.py:4916-4937`, 결정 61 `PLAN.md:757`) | 새 플래그는 요청을 더하지 않는다. CJ22 와 CJ27 이 이것을 잠근다 |
| 22 | §7 에서 뺀 경계를 역사에서 찾았다. `git log -i --grep="rcm check"`(커밋 110개)를 보았고 `CHANGELOG.md` 와 `docs/acceptance/reports/` 에서 `rcm check` 와 함께 나오는 reload · snapshot · read-only 를 grep 했다. 관련된 것은 0건이다 | — |
| 23 | PR1 과 PR2 가 건드리는 코드에 있는 변이 닻을 찾았다. `scripts/mutcheck.py` 의 `MUTANTS` 가운데 경로가 `cli.py` 이고 `old` 글이 `cli.py:3224-3232`, `3454-3571`, `4572-4760`, `4801-4890`, `5034-5230`, `7400-7410` 안에 있는 항목을 모두 훑었다. 모듈을 import 해서 `old` 마다 자리를 찾는 스크립트를 썼다. 나온 것은 `m5t-lanes-zero-machines-row-counts-local`(`cli.py:3461-3462`), `check-pools-null-as-ok`(`cli.py:4620-4621`), `m5t-lanes-zero-capacity-null-hidden`(`cli.py:4667-4668`), `m5t-lanes-zero-capacity-malformed-hidden`(`cli.py:4675-4676`), `check-config-discovers`(`cli.py:5085-5086`), `check-config-port-row-silent`(`cli.py:5192-5193`), `hold-check-row-missing`(`cli.py:5148-5149`)이다. `_machine_check_rows`, `_local_preset_tools_row`, `_service_preset_env_row` 와 `cli.py:4617` 에는 닻이 없다 | `_pools_row` 에 키워드 전용 매개변수를 더하고 `_machine_check_rows` 를 나눠도(§4.2) 닻을 건드리지 않는다. `scripts/mutcheck.py` 에는 더하기만 한다 |
| 24 | JSON 키를 적을 문서를 살폈다. `docs/commands.md` / `docs/commands.ko.md` 는 표가 잠겨 있다. `table_rows` 는 한 절의 `\|` 줄을 모두 표 하나로 읽는다(`tests/test_docs_front_door.py:63-66`). 네 `##` 머리는 고정이다(`tests/test_docs_m5.py:33-42`, `tests/test_docs_front_door.py:154-156`). 명령 표와 종료 코드 표는 칸마다 견준다(`tests/test_docs_front_door.py:159-171`). 그래서 거기에 표를 하나 더 두면 이 시험들이 깨진다. `docs/operating.md` 에는 doctor 의 키 표가 있지만(`docs/operating.md:621-641`) 한국어 짝이 없다(`ls docs/*.ko.md` 는 `commands.ko.md`, `usage.ko.md` 뿐이다). 게이트의 검사 단계는 `docs/usage.md:720-730`(«A gate from start to finish» 의 1단계 `rcm check`)이고 그 짝은 `docs/usage.ko.md:687-697`(«게이트 한 바퀴»)이다. 두 사용 안내서의 머리를 견주는 시험은 없다(`tests/test_docs_*.py` 에서 `USAGE`/`USAGE_KO` 의 머리 일치 잠금을 grep 했고 0건이다). `docs/usage.md` 는 이미 `####` 를 쓴다(`docs/usage.md:513`) | 키 표는 두 사용 안내서의 게이트 절 아래 `####` 소절에 둔다(PR1, §4.3, CJ42). 명령 안내서의 `rcm check` 행은 그 소절로 링크한다 |
| 25 | 기다리는 검사는 닿을 수 없는 것으로 센다. `checks` 가 있는 `pool` 프리셋에서 `reachable_machines` 는 판정이 `eligible` 이거나 도구 코드인 머신만 남긴다(`capabilities.py:1715-1722`). 그래서 `check_needed` / `check_running` 이면 그 프리셋은 `capacity.unreachable` 에 남는다(`capabilities.py:1744-1755`) | Q3 a 에서는 X 의 검사가 기다리는 동안 `--preset X` 가 실패한다(CJ40) |
| 26 | `PLAN.md` 는 플래그 없는 `rcm check` 를 두 곳에 적는다. `PLAN.md:414`(`rcm check` 항목)와 `PLAN.md:504`(CLI 표의 `… · rcm check · …` 행)다. 마일스톤마다의 결정 번호 범위는 `PLAN.md:809` 에 적는다 | PR0 이 세 곳을 고친다(§5) |
| 27 | `status_presets`, `_machine_check_rows_with_list`, `check_scope`, `held_health`, `other_pool_of`, `_runs_on_other_pool` 과 §7.2 의 변이 이름은 새 이름이다. 명세 PR 의 head 에서 `git grep -nF -f <패턴 파일> 255525635a0913ca1b7b1c1e19a2926d94288ec1 -- src tests scripts tools docs PLAN.md ':!docs/m14-workplan.md'` 를 돌렸다. 패턴은 `held_health`, `m14-`, `check_scope`, `_machine_check_rows_with_list`, `other_pool_of`, `status_presets`, `test_docs_check_m14`, `test_cli_check_m14`, `test_check_scope_m14`, `test_check_pool_tools_m14`, `stopped early`, `not needed by --preset` 이다. 따로 `git grep -nwF _runs_on_other_pool 25552563` 와 `git grep -nwF held_health 25552563` 도 돌렸다. `held_health`, `_runs_on_other_pool`, §7.2 의 모든 `m14-*` 변이 이름, `check_scope`, `_machine_check_rows_with_list`, `other_pool_of`, 새 시험 파일 이름 넷, `not needed by --preset` 은 0건이다. `status_presets` 는 시험 함수 이름 둘 안에만 있고(`tests/test_cli_m5b.py:336`, `tests/test_server_m3.py:322`) `src/` 에는 없다. `stopped early` 는 `scripts/acceptance/m5tb_live.sh:3595` 의 로그 글과 `:3599` 의 주석에만 있고 `rcm check` 의 줄이 아니다 | 버린 이름이 있다. `health_answer` 는 이미 `tests/test_e2e_handover.py:102`(그리고 139, 141, 541, 1771, 1938)에서 시험대의 속성이므로 받아 둔 값의 이름은 `held_health` 다. `other_pool` 만으로는 이미 doctor 의 `applies` 값을 뜻하므로(`core/doctor.py:46`) PR2 의 이름은 `other_pool_of` 와 `_runs_on_other_pool` 이다 |
| 28 | 이것은 잰 값이다. `127.0.0.1` 에 대역을 띄웠다. 이 대역은 `GET /api/health` 에 200 과 본문 `[]` 로, 그 밖의 GET 에는 `{}` 로 답한다. 여기에 `cli.main(["check", "--server", <stub>, "--token", "t"])` 를 프로세스 안에서 돌렸고 같은 argv 를 프로세스로도 돌렸다(`python -c "import sys; from remote_ci_monitor.cli import main; sys.exit(main(argv))"`). `25552563` 의 워크트리 `.venv` 를 썼다. `HOME` 과 `XDG_CONFIG_HOME` 은 새 scratch 폴더를 가리키게 했고 `RCM_CONFIG` / `RCM_SERVER` / `RCM_TOKEN` 은 환경에서 뺐으며 cwd 도 그 폴더로 두었다. 그래서 사용자 설정도 운영 설정도 읽지 않는다. 스크립트는 레포가 아니라 세션 scratchpad 에 있다. 프로세스 안에서는 `AttributeError: 'list' object has no attribute 'get'` 이 났다. 프로세스는 종료 1 이고 stdout 은 `''` 이며 stderr 는 그 traceback 줄로 끝난다 | CJ41 (a) 의 기준선은 가정이 아니라 잰 값이다. 지금 `rcm check` 는 여기서 stdout 에 아무것도 찍지 않고(줄은 마지막에 한꺼번에 찍는다, `cli.py:5225-5229`) traceback 과 함께 종료 1 로 끝난다 |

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

줄은 나누지 않는다. FAIL 줄의 대상에 지목한 프리셋의 필요 대상이 하나라도 들었으면 그 줄은 찍힌 그대로 덧붙임 없이 FAIL 로 남는다. 나머지 대상을 어느 지목 프리셋도 필요로 하지 않아도 그렇다(`service preset tools` 는 CJ4, `pools` 는 CJ46).

낮춘 줄의 글은 지금의 설명 글에 덧붙임 ` · not needed by --preset <names>` 를 단 것이다. 이름은 준 그대로 쉼표로 잇는다. 글 출력의 라벨은 `warn` 이다. 버린 안은 셋이다. 줄을 지우면 실패가 숨는다(CJ2 의 「사라지는 줄이 없다」). 섞인 줄을 지목한 쪽과 다른 쪽으로 나누면 줄 수가 플래그 없는 출력과 달라진다(CJ20 의 대응). 레포마다 거는 플래그는 버렸다. 승인된 계획이 프리셋마다 하는 검사이기 때문이다.

줄마다의 필요 대상은 결정 709 ~ 711 이다. 귀속이 무엇을 읽는지는 결정 716 과 724 가 정한다.

- 귀속은 `--preset` 을 줄 때만 셈한다. 주지 않으면 귀속을 셈하지 않고 요청도 더하지 않으며 출력은 바이트까지 같다(결정 716).
- 귀속은 저마다 자기 줄이 등급을 매긴 바로 그 답을 읽고 같은 것을 다시 가져오지 않는다(결정 724). `cmd_check` 는 `cli.py:5166` 에서 읽은 `/api/status` 의 프리셋을 `status_presets` 에 둔다. 값은 status 프리셋 객체의 목록이고 `/api/status` 를 읽지 못했으면 `None` 이다. `status_presets` 가 `None` 이면 지목한 프리셋의 필요 대상을 하나도 알 수 없다. 서버 설정도 함께 읽는 줄(`local preset tools`, `release <repo>`)과 `/api/health` 를 읽는 줄(`service preset tools`)도 마찬가지다. 그래서 여섯 줄의 FAIL 은 모두 덧붙임 없이 FAIL 로 남는다(CJ45, 변이 `m14-scope-status-none-downgraded`).
- 요청은 늘지 않는다. 플래그 없는 `rcm check` 와 `--json` 만 준 실행은 지금과 똑같은 요청을 보낸다. `--preset` 모드는 첫 `/api/health` 가 답했으면 `/api/health` 를 두 번이 아니라 한 번 보낸다. `pools` 줄이 받아 둔 답을 읽기 때문이다. 첫 요청이 답하지 않았으면 `_pools_row` 가 지금처럼 가져오므로 플래그 없는 모드처럼 두 번 보낸다(§4.2, CJ8 d). `/api/machines` 는 지금처럼 한 번 보낸다. 더하는 요청은 없다(CJ43).

| 줄 | FAIL 의 대상 | 읽는 것(그 줄이 등급을 매긴 답) | 지목한 프리셋의 필요 대상 | 모름이라서 FAIL 로 남는 때 |
|---|---|---|---|---|
| `pools` | `pools_without_workers` 의 이름 | 첫 `/api/health` 답. `held_health` 로 받아 두고(§4.2) `--preset` 모드에서 `_pools_row(doc, client, health=held_health)` 로 넘긴다. `held_health` 가 `None` 이면(첫 `/api/health` 가 예외를 던졌거나 객체를 돌려주지 않았으면) `_pools_row` 는 지금처럼 가져오고 귀속은 모름이다 | `status_presets` 항목의 `placement` 가 `"pool"` 인 지목한 프리셋마다 그 `pool`. 덧붙은 `pools` 는 필요 대상이 아니다(Q6). `any-capable` 인 지목한 프리셋은 `pools` 대신 `capacity` 로 판정한다(Q3 a) | `pools_without_workers` 가 목록이 아닐 때. `held_health` 가 `None` 일 때. 지목한 프리셋의 status 항목에 `pool` 이나 `placement` 가 없을 때. `status_presets` 가 `None` 일 때 |
| `capacity` | 낮추지 않는다. FAIL 은 `reachable == 0` 이거나 `lanes = 0` 에서 모를 때뿐이다. Q3 a: 지목한 프리셋이 `capacity.unreachable` 에 있으면 일부만 막힌 warn 이 FAIL 이 된다. 기다리는 검사도 여기에 든다(사실 25, CJ40) | `_capacity_row` 가 읽는, 받아 둔 같은 `/api/health` 답의 `capacity`(`cli.py:5170`) | 지목한 프리셋 | — |
| `machines` | `failed` 인 검사와 `recheck_needed` 가 있는 `needed` 검사의 `preset` 이름. `@local` 의 `lanes = 0` 거르기를 똑같이 거친 뒤다(`cli.py:3461`, `3479-3492`) | `/api/machines` 를 한 번 GET 한 목록. `_machine_check_rows_with_list(client, status)` 가 줄과 함께 돌려준다(§4.2) | 지목한 프리셋 각각과 그 `status_presets` 의 `checks` 에 있는 모든 이름 | 세는 항목에 `preset` 이 없을 때. 지목한 프리셋의 status 항목에 `checks` 가 없을 때 |
| `local preset tools` | 서버 설정의 프리셋 가운데 `any-capable` 이 아니고 이 셸에서 도구가 없는 것 | 서버 설정의 `presets` 와 이 프로세스의 환경. `cli.py:4699-4716` 이 읽는 입력이다. 파일 시스템에서 `missing_tools` 를 한 번 더 찾지만 요청은 없다(§9) | 지목한 프리셋 | — |
| `service preset tools` | `preset_env` 에서 `missing_tools` 나 `missing_passthrough`(설정되지 않은 `env_passthrough`)가 비어 있지 않은 이름. 줄이 건너뛰는 `capable` 이름은 뺀다(`cli.py:4743-4752`) | `_service_preset_env_row` 가 읽는, 받아 둔 같은 `/api/health` 답의 `preset_env`(`cli.py:5212-5215`) | 지목한 프리셋 | — |
| `release <repo>` | 레포 이름 | 서버 설정의 `repos[].release.presets`(역할 → 프리셋 이름, `config.py:305`. 역할은 `config.py:247`). 그리고 서버 설정과 `status_presets` 에 있는 지목한 프리셋의 `repo` | 지목한 프리셋이 그 프로필에서 어느 역할의 프리셋이거나 지목한 프리셋의 `repo`(어느 출처든)가 그 레포와 같으면 그 레포는 지목한 프리셋의 것이다(Q5) | — |
| 그 밖의 모든 줄(사실 11) | 없음(공통 줄) | — | — | 늘 지금 그대로다(Q4) |

범위의 단위는 Q10 이 묻는다. 기본값에서 귀속은 프리셋 단위라서 같은 레포의 다른 프리셋이 낸 FAIL 도 낮춘다. 이것은 요청의 글(「다른 레포」)과 다르다.

`lanes = 0` 인 서버는 잡을 나눠 주기만 한다. 이 서버에서는 기본 풀도 다른 풀처럼 `pools_without_workers` 에 오른다(사실 4). 그래서 살아 있는 기본 풀 워커가 없으면 기본 풀의 지목한 프리셋은 FAIL 로 남는다(CJ11).

### 4.2 코드를 두는 곳(결정 717 · 724)

- 새 순수 모듈 `src/remote_ci_monitor/core/check_scope.py` 를 둔다. 이 모듈은 입출력을 하지 않고 시계도 읽지 않는다. 입력은 다 만든 줄, 줄마다의 귀속(대상이나 모름), 지목한 프리셋, `status_presets`, 그리고 `run rcm reload` 안내에 쓸 서버 설정의 프리셋 이름이다. 출력은 줄마다의 `state`(`ok`/`warn`/`fail`)와 `downgraded`, 그리고 모르는 이름에 더할 `preset` 줄이다. `preset` 줄은 이 모듈이 만들고 그 변이도 이 모듈에 건다(§7.2). 순수 시험이 고정 데이터로 이 모듈을 돌린다. PLAN.md 「fail-open 금지」의 마지막 항목이 순수 모듈에 고정 데이터 시험을 두라고 한다.
- `cmd_check` 는 지금처럼 `rows` 를 만든다. `--preset` 을 줄 때만 귀속 목록을 나란히 만들고 둘은 번호로 짝짓는다. 이름이 겹칠 수 있기 때문이다(CJ20). `--preset` 과 `--json` 이 없으면 `cli.py:5225-5229` 의 찍는 고리가 그대로 돈다(CJ15).
- `held_health` 는 `cmd_check` 의 새 지역 변수다. `client.health()` 가 객체를 돌려줄 때까지 `None` 이다. 503 본문도 객체로 친다. `Client.health` 가 그 본문을 돌려주기 때문이다(`client.py:2167-2176`). `client.health()` 가 예외를 던졌거나 객체가 아닌 것을 돌려줬으면 `None` 으로 남는다. `health_body`(`cli.py:5110`, `5130`)는 그 값을 읽는 줄(`_capacity_row`, `_hold_rows`, shelf, `_service_preset_env_row`)을 위해 지금 그대로 둔다. 그 줄들에서 `{}` 는 「키 없음」이고 그 줄들은 이미 그것을 옛 서버로 읽으므로 지금 출력을 지킨다.
- 줄 만드는 함수 둘은 답을 얻는 길만 바꾸고 찍는 것은 바꾸지 않는다(결정 724).
  - `_pools_row(doc, client, *, health=None)` 에 키워드 전용 매개변수를 더한다. `None` 이면 지금처럼 가져오고(`cli.py:4617`) dict 면 거기서 `pools_without_workers` 를 읽는다. 플래그 없는 모드는 지금처럼 `health=` 없이 부르므로 요청이 같다. `--preset` 모드는 `health=held_health` 를 넘긴다. 첫 `/api/health` 가 답하지 않았으면 그 값은 `None` 이고 그때 `_pools_row` 는 지금처럼 가져오며 귀속은 모름이다(CJ8 d). `held_health` 대신 `health_body` 를 넘기면 답하지 않은 `/api/health` 가 `{}` 로 들어간다. 그러면 「워커 없는 풀이 없다」로 읽혀 `pools` 가 ok 가 되는데 이것은 fail-open 이다(변이 `m14-pools-unanswered-health-as-empty`). 닻 줄 `cli.py:4620` 은 건드리지 않는다(사실 23).
  - `_machine_check_rows_with_list(client, status) -> (rows, machines | None)` 를 새로 둔다. 본문은 지금의 `_machine_check_rows`(`cli.py:3506-3523`)이고 가져온 목록도 함께 돌려준다. 404 나 오류면 목록은 `None` 이다. `_machine_check_rows(client, status)` 는 줄만 돌려주는 감싸개로 남는다. `cmd_check` 는 두 모드 모두 새 함수를 부르므로 `/api/machines` GET 은 지금처럼 한 번이다. 목록은 `--preset` 에서만 쓴다.
- 그 밖의 줄 만드는 함수 `_capacity_row`, `_machines_check_row`, `_placement_check_row`, `_local_preset_tools_row`, `_service_preset_env_row`, `_release_row` 는 PR1 에서 서명과 줄을 그대로 지킨다. 버린 안은 둘이다. 줄 만드는 함수가 대상을 함께 돌려주게 하면 지금의 직접 시험과 변이의 `old` 글이 모두 깨진다. 귀속을 위해 한 번 더 가져오면 줄과 귀속이 서로 다른 답을 읽을 수 있다. 두 `/api/health` 답 사이에 죽은 풀이 생기면 그 줄이 낮춰지는데 이것은 fail-open 이다.

### 4.3 `--json`(결정 713 · 714 · 719 · 725, Q1)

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

종료 코드는 결정 714(확정 Q8)가 정한다. `cmd_check` 밖으로 오류가 새어 나오지 않는 실행이면 두 모드 모두 지금과 같다. 0 은 FAIL 없음, 1 은 FAIL 이 하나 이상, 2 는 사용법 오류다. 서버에 닿지 않을 때, 401, 설정된 서버가 없을 때는 `--json` 에서도 1 이다(Q8 의 기본값). 서버 신원을 확인하지 못한 짝지은 클라이언트는 지금처럼 `server identity` FAIL 줄과 종료 1 을 받는다(`cli.py:5114-5119`, `695-706`). `cmd_check` 밖으로 새어 나온 오류는 결정 725(확정 Q11 a)가 정하고 아래에 적는다.

문서는 글 출력의 줄이 찍는 것만 싣는다. 토큰도, `pair_secret` 도 싣지 않고 argv 를 되풀이하지도 않는다(CJ14).

`--json` 에서 오류가 새어 나올 때는 결정 725(확정 Q11 a)가 정한다. catch-all 은 `cmd_check` 안에 둔다. `rows` 가 `cmd_check` 의 지역 변수라서(`cli.py:5065`, `rows: list[tuple[str, bool | None, str]] = [python_row()]`) `cmd_check` 밖의 처리기(`_main`, `cli.py:7713-7730`)는 그때까지 만든 줄을 볼 수 없기 때문이다. 꼴은 그 줄(`cli.py:5065`) 뒤의 `cmd_check` 본문 전체를 감싸는 `try` / `except Exception` 이다. 본문을 그 자리에 그대로 두어도 된다. `cmd_check` 가 `rows` 를 만든 뒤 `try` 안에서 본문 도우미 하나에 `rows` 를 넘겨 불러도 된다. 정한 것은 `cmd_check` 안에서 `rows` 가 생긴 뒤의 모든 것을 감싼다는 것 하나다. 이 처리기는 지금 `cmd_check` 밖으로 새어 나갈 예외를 받는다. `rows` 가 생긴 뒤에 나는 모든 예외가 그렇다. `python_row()` 는 `try` 앞에서 돌지만 서버도 설정도 읽지 않는다. `--json` 이 없으면 `except` 는 같은 예외를 다시 던진다(`raise`). 그래서 `--json` 이 없는 실행은 지금과 똑같이 `_main` 에 닿고 traceback 과 1, 3, 130 이 그대로다(CJ41 의 「`--json` 이 없으면」). `--json` 을 주면 그때까지 만든 줄은 남기고 `{"name": "check", "state": "fail", "detail": …, "downgraded": false}` 줄 하나를 붙인 뒤 문서 하나를 찍고 종료 1 로 끝난다.

- `detail` 은 `ClientError` 면 `stopped early: <message>` 다. 이 메시지는 지금 `_main` 이 stderr 에 찍는 글이다(`cli.py:7724`). 그 밖의 예외면 `stopped early: internal error (<TypeName>)` 이고 traceback 은 stderr 로 간다.
- `--json` 을 주면 catch-all 은 `check` `fail` 줄을 붙이고 `exit` 가 1 인 문서 하나를 찍은 뒤 1 을 돌려준다. `except Exception` 줄과 1 을 돌려주는 문장은 서로 다른 줄이다. 두 줄은 저마다 `m14-json-catchall-missing` 과 `m14-json-catchall-exit-zero` 의 닻이다(§7.2).
- `KeyboardInterrupt` 와 `SystemExit` 는 `BaseException` 이라서 받지 않는다. Ctrl-C 는 지금처럼 `_main` 을 거쳐 `interrupted` 와 130 으로 끝나고 stdout 은 빈다(`cli.py:7717-7719`, CJ41 c).
- 짝지은 클라이언트를 따로 다루지 않는다. `PairUnverified` 는 `ClientError` 이고(`client.py:414`) `cmd_check` 의 모든 요청이 이미 그것을 FAIL 줄로 바꾼다(사실 15). 그래서 두 모드 모두 `rcm check` 에서는 `_pair_client_fail`(`cli.py:674-692`)에 닿지 않는다. 뒤의 변경으로 그 오류가 새어 나오게 되더라도 `--json` 은 문서를 찍고 종료 1 로 끝난다. 0 이 되는 일은 없다.
- catch-all 에 실제로 닿는 것은 `ClientError` 가 아닌 예외다(사실 15, 28). 예를 들어 `/api/health` 가 200 과 객체가 아닌 본문으로 답할 때다(`cli.py:5131`). 지금 이 경우는 stdout 이 비고 traceback 과 종료 1 로 끝난다. CJ41 (a) 가 이 길을 본다. `ClientError` 나 `sqlite3.Error` 로 닿는 입력은 찾지 못했다. 그래서 CJ41 (b) 는 모든 처리기 밖에 있는 `_client_for`(`cli.py:5105`)를 monkeypatch 로 바꿔 `ClientError` 갈래에 닿는다.
- `--json` 이 종료 코드에서 바꾸는 것은 Q11 a 의 경우 이렇다. traceback 과 1 은 문서와 1 이 되어 코드가 같다. 새어 나온 `ClientError` / `sqlite3.Error` 의 3 은 1 이 된다. 지금 그 3 에 닿는 입력은 찾지 못했다. 2 와 130 은 그대로다. Q11 b 를 고르면 문서의 `exit` 에 3 을 남긴다. 그때는 키 표의 `exit` 행과 「`exit` 는 … 0 이나 1 이다」 항목에 `3` 을 더한다.
- `--json` 이 없으면 `--preset` 을 주든 주지 않든 아무것도 바뀌지 않는다. 줄 이름 `check` 는 `rcm check` 의 어느 줄도 쓰지 않는다. `src/` 에서 `("check",` 를 grep 하면 `cli.py:7403` 의 하위 파서 `sub.add_parser("check", …)` 하나만 나온다.

키는 언어마다 한 곳에 적는다(결정 719). `docs/usage.md` 의 «A gate from start to finish» 아래와 `docs/usage.ko.md` 의 «게이트 한 바퀴» 아래에 새 `####` 소절을 둔다(사실 24). 두 표의 첫 칸은 아래 차례 그대로 같다. 영어 안내서에는 아래 표를 글자 그대로 넣고 한국어 안내서는 둘째 칸만 한국어로 바꾼다.

| key | what it holds |
|---|---|
| `check_version` | `1`; a later version only adds keys |
| `ok` | `true` exactly when `exit` is `0` |
| `exit` | the process exit code: `0` no `fail` row, `1` any `fail` row |
| `presets` | the `--preset` names after folding duplicates, or `null` without `--preset` |
| `rows` | the rows in the plain output's order, each an object with `name`, `state`, `detail`, `downgraded` |
| `rows[].name` | the row name as printed (names repeat, e.g. `irreversible hold`) |
| `rows[].state` | `ok`, `warn` or `fail` |
| `rows[].detail` | the row text as printed, with ` · not needed by --preset <names>` on a downgraded row |
| `rows[].downgraded` | `true` only for a `fail` row that `--preset` turned into `warn` |

명령 안내서 두 곳(`docs/commands.md`, `docs/commands.ko.md`)의 `rcm check` 행은 두 플래그를 적고 그 소절로 링크한다. `tests/test_docs_check_m14.py` 는 대역에 진짜 `rcm check --json` 을 돌린다. 그리고 두 사용 안내서 표의 첫 칸이 그 명령이 내는 키와 같은지, `check_version` 이 `1` 인지 본다(CJ42).

### 4.4 글 출력(결정 716)

PR1 에서는 플래그가 없으면 출력이 기준 커밋과 바이트까지 같고 보내는 요청도 같다(CJ15, CJ43). `--json` 없이 `--preset` 만 주면 줄은 같고 낮춘 줄만 라벨이 바뀌며 덧붙임이 붙는다. 더한 `preset` 줄은 `presets` 줄 뒤에 나온다. 머리 줄은 따로 없다.

PR2 는 Q9 의 답이 「넣는다」일 때만 짓고 플래그 없는 모드를 바꾸는 유일한 변경이다. `local preset tools` 와 `service preset tools` 는 다른 풀 프리셋에 `· pool <name>` 을 붙여 적고 그 프리셋 때문에 실패하지 않는다(§4.5). CJ15 의 고정 데이터에는 기본 풀 프리셋만 있으므로 PR2 뒤에도 CJ15 는 맞다.

### 4.5 도구 줄 둘의 다른 풀 프리셋(결정 718, Q9 · PR2)

이 절은 오너가 Q9 에 「넣는다」고 답할 때만 PR2 로 짓는다.

- 규칙은 doctor 의 `other_pool`(`core/doctor.py:407-417`)을 베낀다. 프리셋의 placement 가 `pool` 이고 그 `pool` 이 `default` 가 아니며 `pools` 에 `default` 가 없으면 그 프리셋은 서버의 로컬 레인이 보기에 「다른 풀」이다. 다른 풀 프리셋은 `<name> (<verdicts> · pool <pool>)` 로 적고 줄을 실패시키지 않는다. `any-capable` 을 빼 주는 방식(`cli.py:4709-4712`, `cli.py:4748-4751`)과 같다. 그 밖의 프리셋은 지금처럼 매기고 `lanes = 0` 도 지금 그대로다(`NO_LOCAL_LANES_TEXT`).
- 풀을 가져오는 곳은 줄마다 다르다.
  - `service preset tools` 는 서버가 보는 값을 쓴다. 같은 이름의 `status_presets` 항목에 있는 `pool`, `pools`, `placement` 다(`/api/status`, `core/status.py:528-534`). `preset_env` 에는 풀이 없기 때문이다(사실 9). `cmd_check` 는 이름에서 풀로 가는 대응표를 `_service_preset_env_row` 의 새 키워드 `other_pool_of` 로 넘긴다. 다음 셋 가운데 하나면 면제하지 않고 지금처럼 매긴다. `status_presets` 가 `None` 일 때, 그 이름이 거기에 없을 때, 항목에 `pool` · `pools` · `placement` 가운데 하나라도 없을 때다. doctor 는 마지막 경우를 모름이라고 부른다.
  - `local preset tools` 는 서버 설정의 `Preset.pool`, `Preset.pools`, `Preset.placement`(`core/model.py:236-237`, `core/model.py:251`)를 쓴다. 이 줄이 이미 읽는 객체다.
- 규칙은 `cli.py` 의 도우미 함수 하나 `_runs_on_other_pool(placement, pool, pools) -> bool` 에 둔다. 두 도구 줄이 이 함수를 함께 쓰므로 PR2 의 변이는 저마다 닻 줄이 하나다(§7.2). 이 함수는 `placement` 가 `"pool"` 이고 `pool` 이 `"default"` 가 아닌 문자열이며 `pools` 가 `"default"` 를 담지 않은 list 나 tuple 일 때만 참이다. 값이 하나라도 없으면 거짓이고 그 프리셋은 지금처럼 매긴다(CJ44 b, c). service 줄은 `status_presets` 항목의 값으로 이 함수를 부르고 local 줄은 `Preset.placement`, `Preset.pool`, `Preset.pools`(`core/model.py:236-237`, `251`)로 부른다. 두 출처 모두 풀 placement 를 `"pool"` 로 적는다. `25552563` 에서 이 이름은 0건이다(사실 27).
- 플래그 없는 모드도 바뀐다(Q9). 다른 풀의 머신만 필요로 하는 도구가 없는 코디네이터는 이제 종료 1 로 끝나지 않는다(사실 9).
- PR2 는 귀속을 그대로 두고 `core/check_scope.py` 를 고치지 않는다. `--preset` 모드에서 도구 줄 둘의 귀속은 PR1 이 정한 그대로다. local 줄은 `missing_tools` 가 있는 모든 이름이고 service 줄은 `missing_tools` 나 `missing_passthrough` 가 있는 모든 이름이다(`capable` 이름은 뺀다, `cli.py:4748`). 다른 풀 프리셋도 여기에 든다. 경우마다 결과는 아래와 같고 PR2 때문에 PR1 이 FAIL 로 지켰을 줄이 낮춘 warn 이 되는 일은 없다.
  - PR2 뒤에 줄이 ok 이면 다시 매길 것이 없다. 도구가 없던 것이 다른 풀 프리셋뿐이었던 경우다.
  - 기본 풀 프리셋 때문에 줄이 FAIL 이고 귀속에 지목한 프리셋이 없으면 PR2 앞과 똑같이 낮춘다.
  - 기본 풀 프리셋 때문에 줄이 FAIL 이고 지목한 프리셋이 도구가 없는 다른 풀 프리셋이면 줄은 FAIL 로 남는다. 서버의 로컬 레인은 그 프리셋을 돌리지 않으므로 필요보다 엄하다. 그러나 느슨해지는 일은 없고 이것은 받아들인다.
- `docs/configuration.md:965-967` 의 문단에 다른 풀에 관해서도 같은 문장을 더한다.
- 버린 안은 넷이다. 그대로 두면 그런 프리셋이 있는 코디네이터는 모두 `rcm check` 에서 영영 실패한다. 서버가 그 프리셋을 재지 않게 하는 안은 `preset_env` 를 `rcm doctor` 도 읽고 와이어를 바꾸지 않는 쪽이 나아서 버렸다. service 줄의 풀을 로컬 설정에서 가져오는 안도 버렸다. service 줄은 서버의 프리셋을 보고하는데 `rcm reload` 전까지는 그것이 로컬 파일과 다를 수 있다. `pool` 만 보고 면제하는 안도 버렸다. `pools` 가 `default` 를 적으면 세션이 `--pool` 로 그 프리셋을 `default` 에 보낼 수 있다.

### 4.6 판이 섞일 때(결정 715, Q7)

- 새 클라이언트와 옛 서버: `rcm check` 는 서버를 따라간다(사실 13). 따라간 옛 클라이언트는 새 플래그를 argparse 메시지와 함께 종료 2 로 거절한다. 종료 0 은 나오지 않고 글이 JSON 으로 잘못 읽히는 일도 없다. 기본값은 코드를 고치지 않는 것이다. 문서는 스크립트가 이 릴리스를 돌리는 서버에서만 이 플래그를 쓰라고 말한다. 그보다 앞서 써야 하면 `--no-follow` 나 `RCM_CLIENT_VERSION=installed` 로 클라이언트를 고정하라고 말한다. 그러면 설치된 클라이언트가 옛 서버가 보내는 키만으로 돈다(CJ13).
- 옛 클라이언트와 새 서버: 옛 클라이언트가 새 판으로 따라가고 플래그가 돈다(CJ25 b).

### 4.7 이 명세가 건드리는 얼린 계약(결정 719)

| 계약 | 바뀌는 것 |
|---|---|
| CLI | `rcm check --preset NAME`(여러 번)과 `rcm check --json` 을 더한다. 문서에 적는 출력은 낮춘 줄의 덧붙임 ` · not needed by --preset <names>` 와 `preset` 줄의 글이다 |
| JSON 문서 | 새로 생긴다. `rcm check --json`, `check_version` 1, §4.3 의 키. 키는 `docs/usage.md` 와 `docs/usage.ko.md` 의 키 표에 적고 CJ42 가 잠근다. catch-all 이 붙이는 `check` 줄(결정 725)도 여기에 든다 |
| 종료 코드 | `--json` 이 없으면 지금 그대로다. 0 / 1 / 2 이고 오류가 새어 나오면 traceback 과 종료 1, 종료 3, 종료 130 가운데 하나로 끝난다(사실 15). `--json` 을 주면 오류가 새어 나오지 않는 실행은 0 / 1 / 2 다. `cmd_check` 밖으로 새어 나온 `Exception` 은 `check` `fail` 줄과 종료 1 이 된다(결정 725, 확정 Q11). 그래서 새어 나온 `ClientError` / `sqlite3.Error` 의 3 은 `--json` 에서 1 이 된다. 기준 커밋에서 그 3 에 닿는 입력은 찾지 못했다. Ctrl-C 는 130 그대로다 |
| `/api/status` `schema_version` | 그대로(1, `src/remote_ci_monitor/__init__.py:8`) |
| DB 판 / 마이그레이션 | 그대로(27, `src/remote_ci_monitor/store.py:102`), 마이그레이션 없음 |
| 와이어 / 워커 프로토콜 / health 키 | 그대로 |
| 설정 키 | 그대로 |
| 플래그 없는 `rcm check` | PR1 에서는 그대로다(바이트까지 같고 요청도 같다). PR2(Q9 = 넣는다일 때만)는 다른 풀 프리셋을 두고 `local preset tools` / `service preset tools` 가 매기는 등급과 글을 바꾼다(§4.5). 결정 707 의 「플래그가 없으면 아무것도 바뀌지 않는다」에 대한 유일한 예외다 |
| PR2 에만(Q9) | 다른 풀 프리셋을 두고 `local preset tools` / `service preset tools` 가 플래그 없는 모드에서 매기는 등급 |
| 줄 만드는 함수의 서명(내부, 얼리지 않음) | PR1: `_pools_row` 에 키워드 전용 `health` 가 생기고 `_machine_check_rows_with_list` 를 더하며 `cmd_check` 에 지역 변수 `held_health` 가 생긴다. PR2: `_service_preset_env_row` 에 키워드 `other_pool_of` 가 생기고 도우미 `_runs_on_other_pool` 을 새로 둔다 |

## 5. 작업 분할과 병렬

검사 레인은 PR 하나가 거치는 검사 절차(full 또는 short)이고 `workplan` 스킬 «Lane» 이 정한다. 서버의 로컬 레인과는 다른 말이다. 물결은 함께 지을 수 있는 PR 의 묶음이다.

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 겹치는 파일과 머지 순서 | 검사 레인(추천 · 까닭) |
|---|---|---|---|---|---|---|---|
| PR0 | `docs/m14-check-json-preset-workplan`(이 명세 PR) | 이 명세 + `PLAN.md`. 머리 줄 v2.22 와 M14 마일스톤 항목을 고친다. `PLAN.md:414` 의 `rcm check` 항목과 `PLAN.md:504` 의 CLI 표 칸에는 `[--preset NAME]… [--json]` 을 더한다. `PLAN.md:809` 의 결정 범위 줄에는 「707~725 는 M14 명세 `docs/m14-workplan.md` §11 에 있다」를 더한다 | — | 0 | — | `PLAN.md` 를 열린 다른 명세 PR 과 → 늦게 머지하는 쪽이 dev 를 받는다 | —(명세 PR) |
| PR1 | `feat/check-json-and-preset-scope` | §4.1 ~ §4.4 와 §4.6 의 문서: `--preset`, `--json`, `core/check_scope.py`, `_pools_row` 의 `health` 키워드와 `_machine_check_rows_with_list`(§4.2), `--json` 의 catch-all, 두 사용 안내서의 키 표, 명령 안내서 둘, CHANGELOG, 변이 | PR0 머지 | 1 | — | `src/remote_ci_monitor/cli.py` 를 `cmd_check` 나 §4.2 의 줄 만드는 함수나 파서를 고치는 열린 PR 과 → `rcm/ci` 초록과 격리 검증을 먼저 마친 쪽이 먼저 머지한다. `docs/usage.md` · `docs/usage.ko.md` 도 같다 | **full** · 이 PR 은 하류 게이트의 `rcm check` 가 언제 종료 0 인지를 정한다. 틀린 0 은 게이트를 통과시킨다. 이 결과는 `edge-scope.md` 의 되돌릴 수 없는 목록에 있다. CJ25 와 CJ29 는 실기가 필요하다. 다섯 조건 가운데 맞는 것은 없어서 「망설여지면 full」 규칙을 따랐다 |
| PR2 | `fix/check-other-pool-tools-not-failed`(Q9 = 넣는다일 때만) | §4.5: 도우미 `_runs_on_other_pool` 과 `local preset tools` · `service preset tools` 의 다른 풀 면제(service 줄의 풀은 `status_presets` 에서), 문서 문단, CHANGELOG, 닻 주석을 단 변이 | PR1 머지 | 2 | — | `cli.py`(`_local_preset_tools_row`, `_service_preset_env_row`, 새 도우미, `cli.py:5209-5216` 에서 둘을 부르는 곳, PR1 의 `status_presets`)를 PR1 다음에 | **short** · `src/` 파일 하나의 도우미 하나, 함수 둘, 부르는 곳 하나다. 레인 조건에 걸리지 않고 실기 행이 없다 |

PR 마다 고치는 파일은 아래와 같다.

| PR | owns | shared(더하기) |
|---|---|---|
| PR0 | `docs/m14-workplan.md`(새) | `PLAN.md`(머리 줄, M14 항목, 414 · 504 · 809 줄) |
| PR1 | `src/remote_ci_monitor/core/check_scope.py`(새) · `tests/test_check_scope_m14.py`(새) · `tests/test_cli_check_m14.py`(새) · `tests/test_docs_check_m14.py`(새) | `src/remote_ci_monitor/cli.py`(`check` 의 파서, `cmd_check`, `_pools_row` 의 서명과 `cli.py:4617`, `_machine_check_rows` 나누기. 사실 23 의 변이 닻 줄은 건드리지 않는다) · `docs/usage.md` · `docs/usage.ko.md`(키 표 소절) · `docs/commands.md` · `docs/commands.ko.md` · `CHANGELOG.md` · `scripts/mutcheck.py` |
| PR2 | `tests/test_check_pool_tools_m14.py`(새) | `src/remote_ci_monitor/cli.py`(`_runs_on_other_pool` 새로, `_local_preset_tools_row`, `_service_preset_env_row`, `cli.py:5209-5216` 에서 둘을 부르는 곳) · `docs/configuration.md` · `CHANGELOG.md` · `scripts/mutcheck.py`. `core/check_scope.py` 는 고치지 않는다(PR2 는 귀속을 그대로 둔다, §4.5) |

`tests/test_docs_check_m14.py` 는 문서를 읽고 이름이 `tests/test_docs_*.py` 꼴이다. 그래서 `rcm/ci` 의 짧은 검사가 이 시험을 돌리고 `tests/doc_readers.txt` 에 적을 필요가 없다(CLAUDE.md). 머지 순서는 PR0, PR1, PR2 차례다. 한 줄로 이어지므로 이 명세의 PR 둘이 같은 파일을 동시에 고치는 일은 없다.

## 6. 진행 체크리스트

상태 칸은 PR 이 머지될 때마다 메인 세션이 고친다.

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 1 | 명세 PR 머지 · PLAN.md 의 v2.22 줄, M14 항목, 414 · 504 · 809 줄 | PR0 | — | 끝 (#382 · 이 PR) |
| 2 | 순수 모듈 `core/check_scope.py`(귀속, 다시 매기기, `preset` 줄)와 그 고정 데이터 시험 `tests/test_check_scope_m14.py`(PLAN.md 「fail-open 금지」). §7 의 행은 모두 `cmd_check` 를 거쳐 돌므로 이 할 일에는 행이 없다 | PR1 | 1 | 끝 (#383) |
| 3 | 파서와 `cmd_check` 의 `--preset`, `status_presets`, `held_health` 와 `_pools_row` 의 `health`, `_machine_check_rows_with_list`, 모르는 이름, 글 출력의 덧붙임 (CJ1 · CJ2 · CJ3 · CJ4 · CJ5 · CJ6 · CJ7 · CJ8 · CJ9 · CJ10 · CJ11 · CJ12 · CJ13 · CJ23 · CJ24 · CJ26 · CJ34 · CJ35 · CJ36 · CJ37 · CJ38 · CJ39 · CJ40 · CJ43 · CJ45 · CJ46) | PR1 | 2 | 끝 (#383) |
| 4 | `--json` 문서와 catch-all (CJ14 · CJ17 · CJ18 · CJ19 · CJ20 · CJ21 · CJ22 · CJ41) | PR1 | 3 | 끝 (#383) |
| 5 | 회귀 없음: 플래그 없는 출력의 바이트, 글을 읽는 쪽, 읽기 전용 (CJ15 · CJ16 · CJ27) | PR1 | 4 | 끝 (#383) |
| 6 | 두 언어 문서(명령 안내서, 사용 안내서의 키 표), 도움말, CHANGELOG, 변이 (CJ28 · CJ42) | PR1 | 5 | 끝 (#383) |
| 7 | 시험 서버 실기 (CJ25 · CJ29) | PR1 | 6 | 끝 (#383) |
| 8 | 도구 줄 둘의 다른 풀 면제, 문서, 변이 (CJ31 · CJ32 · CJ33 · CJ44). Q9 = 넣는다일 때만 | PR2 | PR1 머지 | 끝 (#384) |

## 7. 시험 계획

이 표는 `scenario-author` 의 표(`.verify/handoff/m14/scenario-table.md`)로 만들었다. 작성자의 행에서 바꾼 것은 §12 에 있다. 하류 이름을 뺐고 Q 의 기본값을 결과에 채웠다. CJ3 · CJ4 · CJ23 · CJ29 는 기본 풀 프리셋을 쓴다. 그래야 행이 Q9 의 답에 기대지 않는다. CJ30 은 뺐고 PR2 를 위해 CJ31 ~ CJ33 을 더했다. 2판에서는 1라운드 검증의 지적에 따라 CJ13 을 멀쩡한 옛 서버 하나로 좁혔다. CJ15 에는 고정 데이터에 관한 메모를, CJ28 에는 키 표로 가는 링크를 넣었고 CJ31 은 지을 수 있는 고정 데이터로 고쳤다. CJ34 ~ CJ44 는 새로 더했다(§12 의 1라운드 표). CJ30 은 여전히 쓰지 않는다. 3판에서는 2라운드 지적에 따라 CJ8 에 (d) 를 더했고 CJ24 를 세 고정 데이터로 나눴으며 CJ41 을 실제로 닿는 자리로 다시 지었다. CJ45 · CJ46 은 새로 더했다(§12 의 2라운드 표). 4판에서는 3라운드 지적에 따라 CJ36 (a) 에 다른 프리셋의 실패 항목을 더했다. 기본 풀 프리셋을 쓰는 행에는 `pool` 과 `placement` 를 적었고 실기 행 CJ25 · CJ29 에는 시험 서버의 명령 꼴을 적었다(§12 의 3라운드 표).

「어디서」 칸의 「단위」는 pytest 단위 시험이다. 「대역」은 `/api/health` 같은 서버 응답을 흉내 내는 시험용 서버다. `(live)` 가 붙은 행은 pytest 가 아니라 실기로 증명한다.

고정 데이터는 모든 행에서 아래 규칙을 따른다.

- 고정 데이터의 프리셋은 모두 자기 placement 를 적는다. `/api/status` 대역의 항목은 `placement`, `pool`, `pools` 를 싣고 기본 풀 프리셋은 `{"placement": "pool", "pool": "default", "pools": []}` 다. 서버 설정 TOML 의 프리셋은 `pool = "default"` 나 그 행이 적은 풀을 쓴다. `local_only` 도 `irreversible` 도 아니면서 `placement`, `pool`, `pools` 를 하나도 적지 않은 프리셋은 any-capable 이 되기 때문이다(`config.py:991`, `config.py:1098-1104`). `/api/status` 도 그 프리셋을 `"any-capable"` 로 보인다(`core/status.py:534`). any-capable 프리셋은 `· any machine` 을 붙여 적히고 어느 도구 줄도 실패시키지 않으므로(`cli.py:4709-4712`, `cli.py:4748-4751`) 행이 기대하는 FAIL 이 생기지 않는다. 예외는 키가 없는 것이 요점인 행(CJ39, CJ44 c)이다.
- 도구 줄 둘은 서버 설정이 있을 때만 나온다(`if cfg.path is not None:`, `cli.py:5198`). 그래서 `local preset tools` 나 `service preset tools` 의 등급을 기대하는 행은 모두 `--config server.toml` 로 돈다.
- 없어야 하는 도구의 이름은 `rcm-m14-absent-tool` 이고 어느 PATH 에도 없다. `requires` 는 아무 이름이나 받는다(`config.py:767-785`). `cd520a6d` 에서 이 이름은 레포에 0건이다.

<!-- scenario-prefix: CJ -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| CJ1 | `/api/status` 대역의 프리셋은 `gate` `{"placement": "pool", "pool": "linux", "pools": []}` 와 `app` `{"placement": "pool", "pool": "default", "pools": []}` 다(로컬 레인은 살아 있다). 풀 `linux` 의 유일한 워커가 내려갔다(등록은 되어 있고 heartbeat 가 만료됨). 또는 등록된 워커 없이 잡이 `linux` 에서 기다린다. 그래서 `pools_without_workers: ["linux"]` 다. `rcm check --preset gate` 를 돌린다. | 종료 1. `pools` 줄이 `FAIL` 이고 `linux` 를 적는다. 같은 서버에서 플래그 없는 `rcm check` 도 종료 1 이다. | 단위(`/api/health` · `/api/status` 대역) | PR1 |
| CJ2 | CJ1 과 같은 서버에서 `rcm check --preset app` 을 돌린다. 하류의 경우가 이것이다. | 종료 0. `pools` 줄은 여전히 찍히고 라벨은 `warn` 이다. 그 줄은 `linux` 를 적고 ` · not needed by --preset app` 으로 끝난다. 사라지는 줄은 없다. 플래그 없는 `rcm check` 는 여전히 같은 줄을 `FAIL` 로 찍고 종료 1 이다. | 단위 | PR1 |
| CJ3 | `/api/status` 대역에 `app` 과 `b` 가 있고 둘 다 `{"placement": "pool", "pool": "default", "pools": []}` 다. `/api/health.preset_env` 대역에서 `app` 은 없는 것이 없고 `b` 는 `{"missing_tools": ["cargo"], "missing_passthrough": []}` 다. `--config server.toml` 로 돌린다. 그 파일에는 `pool = "default"` 이고 `requires` 가 없는 `app` 만 있다. 그래서 `capable` 집합은 비어 있고 `local preset tools` 줄은 나오지 않는다. `service preset tools` 줄 하나가 둘을 함께 매긴다. `rcm check --preset app --config server.toml` 을 돌린다. | 종료 0. 줄은 `b (missing cargo)` 를 보여 주고 덧붙임을 단 `warn` 이다. 플래그 없는 `rcm check --config server.toml` 은 그 줄을 `FAIL` 로 찍고 종료 1 이다. | 단위(`preset_env` 를 싣는 `/api/health` 대역, `--config`) | PR1 |
| CJ4 | CJ3 과 같은 상태에서 `rcm check --preset app --preset b` 를 돌리고 이어서 `--preset b` 만 돌린다. | 둘 다 종료 1 이고 `service preset tools` 줄은 `FAIL` 로 남는다. 멀쩡한 지목 프리셋이 멀쩡하지 않은 지목 프리셋을 가리지 않는다. | 단위 | PR1 |
| CJ5 | 모르는 프리셋 이름이 온다. (a) `--preset nope`. (b) `app` 이 멀쩡할 때 `--preset app --preset nope`. (c) `b` 가 `--config` 서버 설정에는 있지만 서버가 아직 다시 읽지 않았을 때 `--preset b`. | 셋 다 종료 1 이다(Q2 의 기본값). `preset` 줄이 `FAIL` 이고 모르는 이름을 적으며 서버의 프리셋 이름을 나열한다. (c) 에서는 그 줄에 ` · it is in <config path>: run rcm reload` 가 붙는다. | 단위 | PR1 |
| CJ6 | 서버에 닿지 않는다. (a) 연결 거부. (b) 설정된 서버도 찾은 서버도 없음. (c) `/api/health` 는 답했지만 `whoami` 앞에서 서버가 사라짐. `rcm check --preset app` 을 돌린다. | 종료 1 이다(Q8 의 기본값). `server` / `token` / `presets` 줄은 `FAIL` 로 남고 (b) 에서는 `client config` 와 `server` 줄이 그렇다. 낮춘 줄은 하나도 없다. `app` 을 모르는 이름이라고 하는 `preset` 줄은 없다. | 단위(닫혔거나 띄우지 않은 대역) | PR1 |
| CJ7 | 서버는 떠 있고 `--token wrong` 으로 401 을 받는다. `rcm check --preset app` 을 돌린다. | 종료 1. `token` 줄은 서버의 401 글을 담은 `FAIL` 이고 낮추지 않는다. `server` 줄은 ok 다. | 단위 | PR1 |
| CJ8 | 서버가 모름을 알린다. (a) `pools_without_workers: null`. (b) `lanes = 0` 서버의 `capacity: null`. (c) `lanes ≥ 1` 서버의 `capacity: null`. (d) `/api/status` 는 답하는데 `/api/health` 가 `version` 없는 본문과 함께 500 으로 답한다. 그래서 `Client.health` 가 예외를 던진다(`client.py:2172-2176`). `rcm check --preset app` 을 돌린다. | (a) `pools` 는 `FAIL` 로 남고 종료 1. (b) `capacity` 는 `FAIL` 로 남고 종료 1. (c) `capacity` 는 `warn` 으로 남고 종료 0 이며 플래그 없는 실행과 같다. (d) `pools` 는 `could not tell which pools have no worker`(`POOLS_UNKNOWN_TEXT`, `cli.py:4570`)를 적은 `FAIL` 이고 덧붙임이 없으며 종료 1 이다. `ok` 가 되는 일은 없다. 모름은 ok 도, 낮춘 warn 도 되지 않는다. | 단위(`/api/health` · `/api/status` 대역) | PR1 |
| CJ9 | 지목한 any-capable 프리셋 `cap` 은 돌 곳이 없고 다른 프리셋은 돈다. `capacity.unreachable` 에 `cap` 이 있고 `reachable > 0` 이다. `rcm check --preset cap` 을 돌리고 이어서 플래그 없는 `rcm check` 를 돌린다. | `--preset cap` 에서는 `capacity` 줄이 `FAIL` 이고 `cap` 을 적으며 종료 1 이다(Q3 의 기본값). 플래그 없는 실행에서는 같은 줄이 지금처럼 `warn` 이다. | 단위(`/api/health` · `/api/machines` 대역) | PR1 |
| CJ10 | 프리셋 `m` 은 `pool = "linux"` 이고 `pools = ["mac2"]` 다. 경우 A 는 `linux` 가 죽고 `mac2` 가 살아 있다. 경우 B 는 `mac2` 가 죽고 `linux` 가 살아 있다. `rcm check --preset m` 을 돌린다. | 경우 A: `pools` 가 `FAIL` 이고 종료 1. 경우 B: `pools` 가 덧붙임을 단 `warn` 이고 종료 0(Q6 의 기본값은 `pool` 만 판정한다). 플래그 없는 실행은 두 경우 모두 종료 1. | 단위 | PR1 |
| CJ11 | 잡을 나눠 주기만 하는 서버(`lanes = 0`)다. `/api/status` 대역의 `app` 은 `{"placement": "pool", "pool": "default", "pools": []}` 이고 살아 있는 원격 워커가 그 잡을 받는다. 풀 `linux` 는 죽었고 `pools_without_workers` 는 `["linux"]` 다. 이어서 기본 풀 워커도 모두 내려 `pools_without_workers` 가 `["default", "linux"]` 가 된다. | 첫 실행에서 `--preset app` 은 `pools` 가 `warn` 이고 종료 0 이다. 둘째 실행에서는 `default` 를 적은 `pools` `FAIL` 로 종료 1 이다. 플래그 없는 실행은 둘 다 종료 1. | 단위(`lanes = 0` 인 `/api/health` 대역) | PR1 |
| CJ12 | 어느 프리셋의 것도 아닌 실패를 `--preset app` 으로 본다. (a) `/api/health` 503(`server` FAIL). (b) `storage` FAIL. (c) 클라이언트가 `min_client_version` 아래. (d) Python 이 3.11.4 보다 옛것. | 경우마다 종료 1 이고 줄은 `FAIL` 로 남으며 낮추지 않는다(Q4 의 기본값). | 단위 | PR1 |
| CJ13 | 멀쩡한 옛 서버다. status 프리셋은 `pool`, `pools`, `placement` 를 싣는다. `/api/health` 에는 `capacity`, `preset_env`, `irreversible_holds` 가 없고 `/api/machines` 는 404 다. `rcm check --preset app` 을 돌린다. | traceback 이 없다. `capacity`, `service preset tools`, `irreversible hold`, `machines`, `placement` 줄은 플래그 없는 출력처럼 없다. 종료 0. | 단위(옛 문서 꼴을 내주는 대역) | PR1 |
| CJ14 | `--token <marker>` 를 준 `--json` 과, `pair_secret` 을 가진 짝지은 클라이언트의 `--json` 을 돌린다. 멀쩡한 서버, 401, 닿지 않음에서 돌린다. | 토큰 표지 글, `pair_secret`, 어떤 `Authorization` 글도 stdout 과 stderr 어디에도 나오지 않는다. | 단위(잡은 출력에 `grep -F`) | PR1 |
| CJ15 | 새 플래그 없는 `rcm check` 를 멀쩡함, FAIL 하나, warn 만, 닿지 않음, 401 에서 돌린다. 고정 데이터의 프리셋은 모두 기본 풀이다. 그래서 PR2 뒤에도 이 행이 맞다. | 같은 고정 데이터에서 stdout 이 기준 빌드 `8d0857d9` 의 것과 바이트까지 같다. 종료 코드는 0, 1, 0, 1, 1 이다. stderr 에 새로 나오는 것이 없다. | 단위(기대 글은 기준 동작에서 잡은 것) | PR1 |
| CJ16 | 글 출력을 쓰는 다른 쪽을 돌린다. `rcm_candidate.py --selftest` 와 `--check`, 릴리스 드라이버의 사전 점검 `rcm check >/dev/null`, `python` 과 `git` 줄을 함께 쓰는 `rcm worker --check` 다. | 모두 글과 종료 코드가 그대로다. 지금의 `tests/test_rcm_candidate.py` 와 `tests/test_release_driver.py` 가 고치지 않은 채 통과한다. | 단위(지금 있는 시험) | PR1 |
| CJ17 | 모든 상태에서 `rcm check --json` 을 돌린다. 멀쩡함, FAIL 하나, warn 만, 닿지 않음, 설정된 서버 없음, 401, 모르는 프리셋, 옛 서버(CJ13 꼴), `--config` 를 준 경우다. | stdout 은 정확히 JSON 문서 하나다. 맨 위 키 집합(`check_version`, `ok`, `exit`, `presets`, `rows`)이 모든 상태에서 같다. `rows` 는 늘 목록이고 적어도 `python` 줄을 담는다. stderr 알림은 stderr 에 남는다. | 단위(`json.loads(stdout)`) | PR1 |
| CJ18 | warn 만인 서버, FAIL 하나인 서버, 멀쩡한 서버에서 JSON 판정과 종료 코드를 견준다. | `ok` 는 종료 코드가 0 일 때만 참이고 `exit` 는 종료 코드와 같다. warn 줄의 `state` 는 `warn` 이고 `ok` 와도 `fail` 과도 구별된다. warn 만이면 종료 0, FAIL 하나면 종료 1 이다. | 단위 | PR1 |
| CJ19 | 한 서버와 한 설정에서 `--json` 과 글 출력을 견준다. `--server auto` 로 찾은 서버(`(found on this network)`)도 넣는다. | 줄이 같고 차례가 같다. `state`(라벨을 소문자로 바꾼 것)와 설명 글도 같다. 한 줄씩 견준다. | 단위 | PR1 |
| CJ20 | 이름이 같은 줄이 여럿 나온다. 열린 그룹 홀드 둘이 `irreversible hold` 줄 둘을 만든다. | JSON 의 `rows` 항목 수가 글 출력의 줄 수와 같다. | 단위 | PR1 |
| CJ21 | CJ2 상태에서 `rcm check --json --preset app` 을 돌린다. | 종료 0. `presets` 는 `["app"]` 이다. `pools` 항목은 `state` 가 `warn`, `downgraded` 가 true 이고 설명 글은 원래 글에 덧붙임을 단 것이다. 본래 warn 인 줄은 `downgraded` 가 false 다. `ok` 는 참이다. | 단위 | PR1 |
| CJ22 | 로컬 줄이 나오는 `--json --config server.toml` 을 돌린다. 이어서 설정이 없거나 읽을 수 없는 경우를 돌린다. | 로컬 줄이 글 출력과 같은 등급으로 나온다. 읽을 수 없는 설정은 `server config` 줄 `fail` 과 종료 1 을 낸다. 데이터 폴더와 DB 는 바뀌지 않는다(앞뒤의 mtime 과 `PRAGMA user_version`). | 단위 | PR1 |
| CJ23 | `rcm check --preset app --config server.toml` 을 돌린다. `/api/status` 대역에 `app` 과 `b` 가 있고 둘 다 `{"placement": "pool", "pool": "default", "pools": []}` 다. `server.toml` 에는 셋이 있다. `app`(`pool = "default"`, `requires` 없음)과 `b`(`pool = "default"`, `requires = ["rcm-m14-absent-tool"]`)다. 그래서 `local preset tools` 에서 `b` 의 항목이 이 셸에 없다. 셋째는 레포 `other` 다. 그 릴리스 프로필의 프리셋(`app` 이 아니고 역시 `pool = "default"`)에는 rcm 이 보내는 입력이 없어서 `release other` 가 `FAIL` 이다. | 종료 0. 두 줄 모두 원래 글에 덧붙임을 단 `warn` 이다. 플래그 없는 `rcm check --config server.toml` 은 종료 1 이다. | 단위(후보 스크립트 꼴의 설정) | PR1 |
| CJ24 | CJ23 과 같은 설정이지만 FAIL 이 지목한 프리셋 자신의 것이다. 고정 데이터 셋을 따로 두고 저마다 `--preset app` 으로 돌린다. (a) 실패하는 릴리스 프로필이 어느 역할에 `app` 을 적고 `app` 에는 `repo` 가 없다. (b) 서버 설정과 `/api/status` 모두에서 `app` 이 `repo = <그 레포>` 이고 그 프로필의 어느 역할도 `app` 을 적지 않는다. (c) `app` 자신의 도구가 `local preset tools` 에서 없다. | 셋 다 종료 1 이고 줄은 덧붙임 없는 `FAIL` 로 남는다(Q5 의 기본값). | 단위 | PR1 |
| CJ25 | 판이 섞인다. 시험 서버 둘을 쓴다(`.claude/skills/_shared/test-server.md`. 한 번에 둘까지다). 기준 쪽은 `D1=$HOME/.local/share/rcm-devtest-m14-base` 와 비어 있는 포트 `P1` 이다. 포트는 8790–8899 에서 `lsof -iTCP:<port> -sTCP:LISTEN` 이 아무것도 찍지 않는 것을 고른다. 이 서버는 `$D1` 안의 venv 에 깐 기준 빌드 `8d0857d9`(v1.0.0)가 돌린다. 새 쪽은 `D2=$HOME/.local/share/rcm-devtest-m14-new` 와 포트 `P2` 이고 워크트리의 `./.venv/bin/rcm` 이 돌린다. `$Dn/server.toml` 은 저마다 Write 도구로 쓰고 절대 경로 `data_dir`, `bind = "127.0.0.1"`, `advertise = false` 를 적는다. 프리셋은 `pool = "default"` 이고 가짜 argv 를 가진 `app` 이다. 서버는 `tools/live_proc.py start --name server` 로 띄우고 클라이언트 토큰은 `rcm token --config $Dn/server.toml add verifier > $Dn/client.token` 으로 받는다. 클라이언트 명령은 모두 `env \| grep -E '^(RCM_\|XDG_)'` 가 우리가 넣지 않은 것을 하나도 찍지 않는 것을 본 뒤에 돌린다. 꼴은 `HOME=$Dn/home XDG_CONFIG_HOME=$Dn/home/.config RCM_SERVER=http://127.0.0.1:<Pn> RCM_TOKEN=$(cat $Dn/client.token) <rcm> check --server http://127.0.0.1:<Pn> --config $Dn/server.toml …` 이다. (a) 워크트리의 `./.venv/bin/rcm` 이 기준 서버에 `check … --json --preset app` 을 돌린다(n = 1). 클라이언트는 서버를 따라간다. (b) 기준 venv 의 `rcm` 이 새 서버에 `check … --preset app` 을 돌린다(n = 2). 끝나면 두 쪽 모두 `tools/live_proc.py stop-all --dir $Dn` 을 돌린다. | (a) stderr 에 argparse 메시지가 나오고 stdout 은 비며 종료 2 다(Q7 의 기본값). 종료 0 은 없다. `RCM_CLIENT_VERSION=installed` 를 더하면 CJ13 처럼 돈다. (b) 기준 클라이언트가 이 판으로 따라가고 플래그가 돌며 멀쩡한 서버에서 종료 0 이다. (live) | 실기 · 시험 서버 둘, 기준 빌드와 이 PR 의 빌드 (live) | PR1 |
| CJ26 | 플래그 처리를 본다. `--preset app --preset app`, `--preset=app`, 값 없는 `--preset`(`--json` 과 함께도), `--preset ""`, `--preset "a b"` 를 돌린다. | 겹친 이름은 하나만 준 것과 출력도 종료도 같다. `=` 꼴이 돈다. 값이 없으면 stderr 에 사용법이 나오고 stdout 은 비며 종료 2 다. 빈 이름이나 띄어쓰기가 든 이름은 CJ5 의 `preset` 줄과 종료 1 을 낸다. | 단위 | PR1 |
| CJ27 | `rcm check --preset app --json` 이 읽기만 하는지 본다. | 잡이 생기지 않는다. `recheck` 도, GET 이 아닌 다른 요청도 서버에 닿지 않는다(대역이나 시험 서버의 요청 기록). | 단위(대역 서버의 요청 기록) | PR1 |
| CJ28 | 도움말과 문서를 본다. `rcm check --help`, `docs/commands.md` 와 `docs/commands.ko.md` 의 `rcm check` 행, 문서 잠금 시험이다. | `--help` 가 `--json` 과 `--preset`(여러 번)을 적는다. 두 안내서는 두 플래그를 적는다. 또 `--preset` 이 다른 프리셋의 실패를 `warn` 으로 보여 준다는 것과 종료 코드가 그대로라는 것을 말하고 CJ42 의 키 표로 링크한다. `tests/test_docs_front_door.py` 가 통과한다. | 단위(문서 시험) | PR1 |
| CJ29 | 하류의 꼴을 시험 서버 하나에서 처음부터 끝까지 돌린다(`.claude/skills/_shared/test-server.md`). `D=$HOME/.local/share/rcm-devtest-m14` 는 새로 만들고 8790–8899 에서 비어 있는 포트 `P` 를 고른다. `$D/server.toml` 은 Write 도구로 쓴다. `[server]` 에는 `bind = "127.0.0.1"`, `port = P`, 절대 경로 `data_dir = <$D>`, `advertise = false` 를 적는다. 프리셋은 `gate`(`pool = "default"`, 가짜 argv)와 `b`(`pool = "default"`, `requires = ["rcm-m14-absent-tool"]`, 가짜 argv)다. `$D/worker.toml` 은 `server = "http://127.0.0.1:P"`, `pool = "linux"`, `data_dir = <$D>/worker` 다. 토큰은 `rcm token --config $D/server.toml add verifier` 와 `add --worker w1` 로 받아 `$D` 안의 파일에 둔다. 서버와 워커는 `tools/live_proc.py start --dir $D --name server` 와 `--name worker` 로 띄우고 모두 `HOME=$D/home` 을 준다. `/api/health.pools_without_workers` 에서 `linux` 가 빠지면 워커에 `kill -9` 를 보낸다. 이때는 `tools/live_proc.py signal --dir $D --name worker --sig KILL --expect-config $D/worker.toml` 만 쓴다. 그다음 `pools_without_workers` 가 `linux` 를 적을 때까지 기다린다. 검사마다 먼저 `env \| grep -E '^(RCM_\|XDG_)'` 가 우리가 넣지 않은 것을 찍지 않는지 본다. 그 뒤 `cd <wt> && HOME=$D/home XDG_CONFIG_HOME=$D/home/.config RCM_SERVER=http://127.0.0.1:P RCM_TOKEN=$(cat $D/client.token) ./.venv/bin/rcm check --server http://127.0.0.1:P --config $D/server.toml` 을 돌리고 같은 것을 `--preset gate`, `--preset gate --json`, `--preset b` 로 돌린다. 끝나면 `tools/live_proc.py stop-all --dir $D` 를 돌린다. | 플래그 없음은 종료 1 이다(`pools`, `service preset tools`, `local preset tools` 가 `FAIL`). `--preset gate` 는 그 세 줄이 덧붙임을 단 `warn` 이고 종료 0 이다. `--preset gate --json` 은 종료 0 과 올바른 문서 하나이고 그 줄들은 `downgraded: true` 다. `--preset b` 는 종료 1 이다(`service preset tools` 와 `local preset tools` 가 덧붙임 없는 `FAIL` 로 남는다). (live) | 실기 · 시험 서버와 진짜 워커, `tools/live_proc.py` 로 보내는 kill -9 (live) | PR1 |
| CJ31 | 서버는 `lanes ≥ 1` 이다. `/api/status` 의 프리셋에 `{"name": "lx", "pool": "linux", "pools": [], "placement": "pool"}` 이 있다. `/api/health.preset_env` 에는 `lx: {"missing_tools": ["cargo"], "missing_passthrough": []}` 가 있다. 그 밖의 실패는 없다. 플래그 없는 `rcm check --config server.toml` 을 돌린다. 도구 줄은 서버 설정이 있어야 나온다(`cli.py:5197-5222`). | `service preset tools` 줄이 `lx (missing cargo · pool linux)` 를 적고 `ok` 다. 종료 0. | 단위(`/api/status` · `preset_env` 대역) | PR2 |
| CJ32 | 같은 서버에서 기본 풀 프리셋 `b` 에 cargo 가 없다. | `service preset tools` 줄은 지금처럼 `FAIL` 이고 종료 1 이다. | 단위 | PR2 |
| CJ33 | 프리셋 `lx`(`pool = "linux"`)의 도구가 이 셸에 없고 그 밖에 없는 것은 없을 때 `local preset tools` 를 본다. | 줄이 `lx (… missing · pool linux)` 를 적고 `ok` 다. 종료 0. | 단위 | PR2 |
| CJ34 | `/api/machines` 에서 머신 `m1` 의 검사 `chk-x` 가 `failed` 상태다. `app` 은 검사 프리셋이 아니고 `checks` 가 비어 있다. `rcm check --preset app` 을 돌린다. | 종료 0. `machines` 줄은 `chk-x` 를 적은 `warn` 이고 ` · not needed by --preset app` 으로 끝난다. 플래그 없는 `rcm check` 는 그 줄을 `FAIL` 로 찍고 종료 1 이다. | 단위(`/api/machines` · `/api/status` 대역) | PR1 |
| CJ35 | 실패한 검사가 지목한 프리셋의 것이다. (a) `app.checks = ["chk-x"]` 이고 `m1` 에서 `chk-x` 가 실패했다. (b) 검사 프리셋 자신을 `--preset chk-x` 로 지목했고 `chk-x` 가 실패했다. (c) `app.checks = ["chk-x"]` 이고 `chk-x` 가 `recheck_needed` 가 있는 `needed` 다. (a) 와 (c) 는 `--preset app` 으로, (b) 는 `--preset chk-x` 로 돌린다. | 모두 종료 1 이고 `machines` 줄은 낮추지 않은 `FAIL` 로 남는다. | 단위 | PR1 |
| CJ36 | `machines` 줄이 FAIL 인데 rcm 이 누구의 것인지 가리지 못한다. `/api/status` 대역의 `app` 은 `{"placement": "pool", "pool": "default", "pools": []}` 다. (a) `app.checks = []` 다. 머신 `m1` 에 `failed` 검사 항목이 둘 있다. 하나는 `preset` 키가 없고 다른 하나는 `preset: "chk-y"` 다(`chk-y` 는 `app` 도 아니고 `app.checks` 에도 없다). (b) `m1` 의 검사 `chk-x` 가 `failed` 이고(CJ34 와 같다) `app` 의 `/api/status` 항목에 `checks` 키가 없다. `rcm check --preset app` 을 돌린다. | 둘 다 종료 1 이고 `machines` 줄은 덧붙임 없는 `FAIL` 로 남는다. 모름을 지킨다. `preset` 이 없는 항목이 없으면 (a) 는 CJ34 가 되어 줄이 낮춰진다. `checks` 키가 빠지지 않았으면 (b) 도 CJ34 가 된다. | 단위(`/api/machines` · `/api/status` 대역) | PR1 |
| CJ37 | `service preset tools` 가 설정되지 않은 passthrough 때문에만 FAIL 이다. 대역과 `--config server.toml` 은 CJ3 과 같고 `preset_env` 만 다르다. `b` 는 `{"missing_tools": [], "missing_passthrough": ["JAVA_HOME"]}` 이고 `app` 은 멀쩡하다. `--preset app --config server.toml` 을 돌리고 이어서 `--preset b --config server.toml` 을 돌린다. | `--preset app` 은 종료 0 이다. 줄은 `b (JAVA_HOME unset)` 을 보여 주고 덧붙임을 단 `warn` 이다. `--preset b` 는 종료 1 이고 줄은 `FAIL` 이다. | 단위(`preset_env` 대역, `--config`) | PR1 |
| CJ38 | CJ13 과 같은 옛 서버인데 풀 `linux` 가 죽었고(`pools_without_workers: ["linux"]`) `app` 은 기본 풀이다. `rcm check --preset app` 을 돌린다. | 종료 0. `pools` 는 덧붙임을 단 `warn` 이다. 플래그 없는 실행은 종료 1 이다. | 단위(옛 문서 꼴) | PR1 |
| CJ39 | CJ38 과 같은 옛 서버인데 `app` 의 `/api/status` 항목에 `placement` 가 없거나(placement 이전의 서버) `pool` 이 없다. `rcm check --preset app` 을 돌린다. | 종료 1. 지목한 프리셋의 필요 대상이 모름이므로 `pools` 는 `FAIL` 로 남는다. | 단위(옛 문서 꼴) | PR1 |
| CJ40 | 지목한 프리셋 `app` 은 `checks = ["chk"]` 다. 그 풀의 유일한 머신에서 `chk` 가 기다리는 중이다(`recheck_needed` 없는 `needed` 이거나 도는 중). 그래서 `capacity.unreachable` 에 `app` 이 있고 `reachable > 0` 이다. `rcm check --preset app` 을 돌리고 이어서 플래그 없이 돌린다. | `--preset app` 에서는 `capacity` 가 `app` 을 적은 `FAIL` 이고 종료 1 이다(Q3 의 기본값. 기다리는 검사도 센다, 사실 25). 플래그 없는 실행에서는 `capacity` 가 `warn`, `machines` 가 ok 이고 종료 0 이다. | 단위(`/api/health` · `/api/machines` 대역) | PR1 |
| CJ41 | `cmd_check` 가 줄을 만드는 중에 오류가 새어 나온다. (a) 대역이 `/api/health` 에 200 과 본문 `[]` 로 답한다. 기준 커밋에서는 `h.get("ok")`(`cli.py:5131`)가 모든 처리기 밖에서 `AttributeError` 를 던진다(사실 28). (b) 모든 처리기 밖에서 불리는 `cli._client_for`(`cli.py:5105`)를 monkeypatch 로 바꿔 `ClientError(0, "cannot reach <stub>: refused")` 를 던지게 한다. 기준 커밋에서는 `cmd_check` 의 어떤 요청도 `ClientError` 를 밖으로 내보내지 않기 때문이다(사실 15). (c) 같은 바꿔 끼우기로 `KeyboardInterrupt` 를 던진다. 셋을 `--json` 으로 돌리고 이어서 `--json` 없이 돌린다. | `--json` 을 주면 이렇다. (a) stdout 은 문서 하나다. 오류 앞에 만든 줄이 남고(적어도 `python`) 마지막 줄은 `stopped early: internal error (AttributeError)` 를 적은 `check` `fail` 이다. traceback 은 stderr 에 있고 종료 1 이다. (b) 문서 하나이고 마지막 줄은 `stopped early: cannot reach <stub>: refused` 를 적은 `check` `fail` 이며 종료 1 이다(Q11 a). (c) stdout 은 비고 stderr 는 `interrupted` 이며 종료 130 이다. `--json` 이 없으면 기준 커밋과 같다. (a) `cli.main` 이 `AttributeError` 를 던진다. 프로세스로 돌리면 stdout 이 비고 traceback 과 종료 1 이다(사실 28). (b) stderr 에 메시지가 나오고 종료 3 이다(`cli.py:7720-7725`). (c) `interrupted` 와 종료 130 이다. | 단위(대역 · monkeypatch 로 바꾼 `_client_for`) | PR1 |
| CJ42 | `docs/usage.md` 와 `docs/usage.ko.md` 의 게이트 절 아래 `####` 소절에 있는 키 표를 본다. | 두 표의 첫 칸이 진짜 `rcm check --json` 이 내는 키(맨 위와 `rows[]`)와 차례까지 같다. 두 표 모두 `check_version` 을 `1` 로 적는다. 두 표의 첫 칸은 서로 같다. | 단위(대역에 진짜 명령을 돌리는 문서 시험) | PR1 |
| CJ43 | 한 대역에서 모드마다 보내는 요청을 본다. 플래그 없는 `rcm check`, `--json`, `--preset app`, `--preset app --json` 이다. | 플래그 없는 실행과 `--json` 은 기준 빌드 `8d0857d9` 와 같은 요청 차례를 보낸다. `--preset` 모드는 `/api/health` 를 한 번, `/api/machines` 를 한 번 보내고 플래그 없는 실행이 보내지 않는 경로는 보내지 않는다. | 단위(대역 서버의 요청 기록) | PR1 |
| CJ44 | 다른 풀이 아니라서 지금처럼 매기는 경우다. (a) `lx2` 는 `pool = "linux"`, `pools = ["default"]` 이고 `preset_env` 에서 cargo 가 없다. (b) CJ31 의 `lx` 인데 `/api/health` 가 답한 뒤 `/api/status` 가 실패한다. (c) `lx` 의 status 항목에 `pools` 가 없다. (d) 서버 설정의 `lx2`(`pools = ["default"]`)가 `local preset tools` 에서 도구가 없다. | 도구 줄은 `· pool` 이 없는 `FAIL` 이고 종료 1 이다. 지금과 같다. | 단위 | PR2 |
| CJ45 | `rcm check --preset app --config server.toml` 을 돌린다. 대역은 `/api/health` 와 `whoami` 에 답하지만 `/api/status` 는 500 으로 답한다. `/api/health` 의 `preset_env` 에는 `b: {"missing_tools": ["cargo"], "missing_passthrough": []}` 가 있다. `server.toml` 에는 `app`(`pool = "default"`, `requires` 없음)과 `b`(`pool = "default"`, `requires = ["rcm-m14-absent-tool"]`)가 있다. 레포 `other` 도 있고 그 릴리스 프로필의 프리셋(`pool = "default"`)에는 rcm 이 보내는 입력이 없다. 이어서 `/api/status` 가 답하게 하고 같은 것을 돌린다. 그 답의 항목 `app` 과 `b` 는 둘 다 `{"placement": "pool", "pool": "default", "pools": []}` 다(CJ23 의 꼴). | `/api/status` 가 실패하면 `local preset tools`, `service preset tools`, `release other` 가 모두 ` · not needed by` 덧붙임이 없는 `FAIL` 이다. `preset` 줄은 없고 종료 1 이다. `presets` 줄도 `FAIL` 이므로 시험은 종료 코드만 보지 않고 줄마다 라벨을 읽는다. `/api/status` 가 답하면 같은 세 줄이 덧붙임을 단 `warn` 이다. | 단위(대역, `--config`) | PR1 |
| CJ46 | 프리셋 `gate`(풀 `linux`)와 `m2`(풀 `mac2`)가 있고 둘 다 placement pool 이다. `pools_without_workers` 는 `["linux", "mac2"]` 다. `rcm check --preset gate` 를 돌린다. | 종료 1. `pools` 줄은 `FAIL` 이고 `linux` 와 `mac2` 를 모두 적으며 ` · not needed by` 덧붙임이 없다. 줄은 나누지 않으므로 지목한 대상 하나가 줄 전체를 FAIL 로 지킨다. | 단위(`/api/health` · `/api/status` 대역) | PR1 |

Excluded (rare): `rcm check` 가 차례로 보내는 요청 사이에 서버가 프리셋을 다시 읽어 health · status · machines 의 답이 서로 어긋남 · ② · `git log -i --grep="rcm check"`(커밋 110개), CHANGELOG, `docs/acceptance/reports/` 검색 0건
Excluded (rare): 설정의 데이터 폴더가 읽기 전용 파일 시스템에 있고 서버에도 닿지 않을 때의 `--json --config` · ① · 같은 검색 0건

P5 의 실기 줄(live lane)에 표시한 행은 없다. CJ25 와 CJ29 는 PR1 의 P4(`live-verify`) 행이다. `(live)` 행은 45개 가운데 2개다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

`scripts/mutcheck.py` 에는 더하기만 한다. 닻은 아래 규칙으로 둔다.

- 아래 변이는 모두 PR1 이나 PR2 가 쓰는 코드를 겨눈다. 그 PR 은 닻 줄 끝에 주석 `# mutcheck: <변이 이름>` 을 달고 같은 커밋에서 `scripts/mutcheck.py` 에 `Mutant` 항목을 더한다. 그 항목의 `old` 는 주석까지 포함한 그 줄 전체를 글자 그대로 옮긴 것이고 `new` 는 망가뜨린 줄이다. 지금 있는 꼴은 `check-pools-null-as-ok`(`scripts/mutcheck.py:20128-20135`)다. 주석이 있어서 `old` 는 파일에서 정확히 한 번 나온다.
- 지을 때 확인한다. PR 자신의 시험 실행에서 `tests/test_mutcheck_anchors.py::test_mz1_every_mutant_finds_its_anchor_exactly_once`(`tests/test_mutcheck_anchors.py:89-91`, 규칙은 `scripts/mutcheck.py:32260-32261`)가 닻을 보고 `test_mz2_mutant_names_are_unique`(`:118`)가 이름을 본다. 그다음 변이마다 `./.venv/bin/python scripts/mutcheck.py --only <name>` 을 한 번씩 돌린다(lead 규칙 6). 항목마다의 `tests=` 는 「빨개져야 하는 행」 칸에 있는 CJ 표지를 단 시험이다.
- 변이마다 닻 줄은 하나이고 두 변이가 한 줄을 함께 쓰지 않는다. 아래 닻 칸은 그 문장이 무엇을 하는지 적을 뿐 최종 글을 적지 않는다. PR 이 쓴 그 줄이 `old` 다.
- 모르는 FAIL 을 지키는 가드는 독립된 조건으로 두고 빈 집합을 보는 어느 조건보다 앞에 둔다. 그러지 않으면 그 가드의 변이가 빈 집합 조건 뒤에 숨는다. R3-1 은 `m14-scope-machines-no-preset-downgraded` 에서 같은 꼴을 찾았다. 그리고 변이를 빨갛게 만들어야 하는 행은 모르는 대상 말고 알려진 다른 대상도 하나 싣는다. 그래야 모름을 버렸을 때 줄이 낮춰진다(CJ36 a).

| 이름 | 경로 | 닻(`# mutcheck: <name>` 을 단 줄) | 망가뜨리는 것 | 빨개져야 하는 행 |
|---|---|---|---|---|
| `m14-scope-unknown-downgraded` | `src/remote_ci_monitor/core/check_scope.py` | 다시 매기기에서 귀속이 모름(`None`)인 FAIL 줄을 `fail` 로 지키는 조건 | 그 조건이 늘 거짓이 되어 모르는 귀속이 낮추기 조건까지 간다 | CJ8 (a), (d), CJ36 (a) |
| `m14-scope-status-none-downgraded` | `core/check_scope.py` | `status_presets` 가 `None` 이면 모든 줄을 매긴 그대로 돌려주는 가드 | 가드를 지운다(`None` 을 빈 목록으로 읽는다) | CJ45 |
| `m14-scope-named-pool-ignored` | `core/check_scope.py` | 지목한 `pool` 프리셋의 필요 풀을 `pools` 필요 대상에 더하는 문장 | 아무것도 더하지 않는다 | CJ1, CJ10 (A), CJ46 |
| `m14-scope-pool-extras-required` | `core/check_scope.py` | 지목한 프리셋 하나의 필요 풀을 그 `pool` 에서만 가져오는 문장 | 그 `pools` 도 더한다 | CJ10 (B) |
| `m14-scope-named-tools-ignored` | `core/check_scope.py` | 도구 줄의 대상이 지목한 프리셋인지 보는 조건 | 늘 거짓 | CJ4, CJ24 (c) |
| `m14-scope-global-row-downgraded` | `core/check_scope.py` | 대상이 없는 줄(사실 11)을 매긴 그대로 지키는 조건 | 지운다 | CJ6, CJ7, CJ12 |
| `m14-scope-release-own-repo-downgraded` | `core/check_scope.py` | 릴리스 프로필이 어느 역할에 지목한 프리셋을 적은 레포를 레포 필요 대상에 더하는 문장 | 더하지 않는다 | CJ24 (a) |
| `m14-scope-release-repo-key-ignored` | `core/check_scope.py` | 지목한 프리셋의 `repo`(서버 설정이나 `status_presets`)를 레포 필요 대상에 더하는 문장 | 더하지 않는다 | CJ24 (b) |
| `m14-unknown-preset-no-row` | `core/check_scope.py` | 모르는 이름에 `preset` 줄을 붙이는 문장 | 건너뛴다 | CJ5, CJ26 |
| `m14-capacity-named-unreachable-warn` | `core/check_scope.py` | 지목한 프리셋이 `capacity.unreachable` 에 있으면 `capacity` 를 `fail` 로 바꾸는 문장 | 지운다 | CJ9, CJ40 |
| `m14-scope-machines-checks-ignored` | `core/check_scope.py` | 지목한 프리셋의 `checks` 를 `machines` 필요 대상에 더하는 문장 | 더하지 않는다 | CJ35 (a), (c) |
| `m14-scope-machines-no-preset-downgraded` | `core/check_scope.py` | 세는 항목에 `preset` 이 없으면 `machines` 의 귀속을 모름으로 만드는 문장 | 그 항목을 건너뛴다(`continue`) | CJ36 (a) |
| `m14-scope-required-unknown-downgraded` | `core/check_scope.py` | `pools` 줄과 `machines` 줄을 위해 지목한 프리셋의 필요 대상을 만드는 도우미 하나에서, 지목한 프리셋의 `status_presets` 항목에 그 줄이 읽는 키(`pools` 는 `placement` 나 `pool`, `machines` 는 `checks`)가 없으면 모름(`None`)을 돌려주는 문장. 두 줄이 이 도우미를 부르므로 닻은 한 줄이다 | 그 문장을 건너뛴다. 빠진 키를 `.get` 으로 없음이나 빈 값으로 읽으므로 필요 대상이 알려진 것이 되고 실패한 대상을 담지 않는다 | CJ36 (b), CJ39 |
| `m14-scope-service-unset-ignored` | `core/check_scope.py` | `missing_passthrough` 의 이름을 `service preset tools` 의 대상에 모으는 문장 | 모으지 않는다 | CJ37 |
| `m14-pools-attribution-refetch` | `src/remote_ci_monitor/cli.py` | `--preset` 모드에서 `held_health` 를 넘기는 `cmd_check` 안의 `_pools_row(doc, client, health=…)` 호출 | 늘 `health=None` | CJ43 |
| `m14-pools-unanswered-health-as-empty` | `src/remote_ci_monitor/cli.py` | `cmd_check` 안에서 `held_health` 의 처음 값 `None` | 처음 값을 `{}` 로 둔다 | CJ8 (d) |
| `m14-json-catchall-missing` | `src/remote_ci_monitor/cli.py` | `--json` catch-all 의 `except Exception` 줄 | `except ()`(아무것도 받지 않는다) | CJ41 (a), (b) |
| `m14-json-catchall-exit-zero` | `src/remote_ci_monitor/cli.py` | catch-all 이 문서를 찍은 뒤 `1` 을 돌려주는 문장(§4.3). `except Exception` 줄은 `m14-json-catchall-missing` 의 닻이므로 이 닻이 아니다 | `0` 을 돌려준다 | CJ41 (a), (b) |
| `m14-json-ok-ignores-fail` | `src/remote_ci_monitor/cli.py` | 문서의 `ok` 를 종료 코드에서 셈하는 문장 | `ok` 가 늘 참 | CJ18 |
| `m14-other-pool-tools-still-fail`(PR2) | `src/remote_ci_monitor/cli.py` | `_runs_on_other_pool` 이 참을 돌려주는 `return` | 거짓을 돌려준다 | CJ31, CJ33 |
| `m14-default-pool-tools-exempt`(PR2) | `src/remote_ci_monitor/cli.py` | `_runs_on_other_pool` 에서 `pool` 이 `"default"` 가 아닌지 보는 조건 | 지운다 | CJ32 |
| `m14-other-pool-extra-default-exempt`(PR2) | `src/remote_ci_monitor/cli.py` | `_runs_on_other_pool` 에서 `pools` 에 `"default"` 가 없는지 보는 조건 | 지운다 | CJ44 (a), (d) |

이름은 `git grep -nF m14- 25552563 -- src tests scripts tools docs PLAN.md ':!docs/m14-workplan.md'` 로 확인했고 0건이다(사실 27). 4판에서 더한 이름은 `git grep -nF -e m14-scope-required-unknown-downgraded -e m14-json-catchall-exit-zero -e rcm-m14-absent-tool -e chk-y cd520a6d -- src tests scripts tools docs PLAN.md` 로 따로 확인했고 0건이다.

## 8. 개인정보 점검

- M14 는 `main` 릴리스로 끝난다. main PR 은 오너의 개인정보 점검을 거친다. 패턴은 레포 밖에 있고 메인 세션이 점검을 돌린다.
- 이 명세는 하류 프로젝트의 이름, 경로, 호스트, 프리셋 이름을 옮기지 않는다. 쓴 프리셋 이름은 일반 이름 `gate`, `app`, `b`, `cap`, `m`, `m2`, `lx`, `nope` 와 이 레포의 예시 `linux-checks`(`examples/preset/linux-checks.toml`)다. 풀은 `default`, `linux`, `mac2` 다.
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
| 귀속이 자기 줄과 다른 답을 읽는다. 두 `/api/health` 답 사이에 풀이 죽으면 그 줄이 낮춰진다 | 답 하나를 넘겨주고 다시 가져오지 않는다(결정 724, §4.2). `--preset` 은 첫 `/api/health` 가 답했으면 `/api/health` 를 한 번만 보낸다(CJ43, 변이 `m14-pools-attribution-refetch`) |
| `local preset tools` 의 귀속이 파일 시스템 찾기를 한 번 더 한다 | 요청은 없다. 두 찾기가 낮추는 쪽으로 어긋나는 경우는 지목한 프리셋의 도구가 둘째 찾기에서 있을 때뿐이다. 그때 귀속은 지금의 셸 상태를 적는다. 이 위험은 받아들인다 |
| `--json` 의 stdout 이 새어 나온 오류로 비어서 스크립트가 「답 없음」으로 읽는다 | catch-all 이 `check` `fail` 줄을 담은 문서 하나를 찍고 종료 1 로 끝난다(결정 725, 확정 Q11). 실제로 새는 자리에서 시험하고(CJ41 a) `ClientError` 갈래는 바꿔 끼운 `_client_for` 로 시험한다(CJ41 b). Ctrl-C 는 받지 않는다(CJ41 c). 변이는 `m14-json-catchall-missing` 과 `m14-json-catchall-exit-zero` 다. 어느 결과도 종료 0 이 아니다 |
| 답하지 않은 첫 `/api/health` 가 `{}` 로 `_pools_row` 에 넘어가 `pools` 가 ok 가 된다 | `held_health` 는 `client.health()` 가 객체를 돌려줬을 때만 `None` 이 아니다. `None` 이면 `_pools_row` 가 지금처럼 가져오고 귀속은 모름이다(§4.2, CJ8 d, 변이 `m14-pools-unanswered-health-as-empty`) |
| `/api/status` 를 읽지 못했는데 argv 의 이름만으로 로컬 줄을 낮춘다 | `status_presets` 가 `None` 이면 여섯 줄의 FAIL 은 모두 FAIL 로 남는다(§4.1, CJ45, 변이 `m14-scope-status-none-downgraded`) |
| PR2 가 세션이 아직 서버의 로컬 레인에 보낼 수 있는 프리셋을 면제한다 | doctor 의 규칙대로 `pool` 이 `default` 가 아니고 `pools` 에도 `default` 가 없어야 면제한다. 풀 정보를 모르면 면제하지 않는다(§4.5, CJ44) |

## 10. 요청서에 돌려줄 것

PR1 이 릴리스되고 오너가 빌드 머신에 반영한 뒤에 하류 세션에 알린다. 알리는 글은 메인 세션이 그 프로젝트의 문서에 쓰고 여기서는 일반화해서 적는다. 알릴 내용은 넷이다.

- 게이트는 `rcm check --preset <그 게이트 프리셋>` 을 부를 수 있다.
- 글을 긁어 읽는 일을 멈추려면 `--json` 을 쓴다.
- 종료 코드는 「지목한 프리셋이 필요로 하는 것」을 뜻한다.
- 서버가 이 릴리스를 돌리기 전에는 두 플래그가 종료 2 로 끝난다.

근거는 §4.1, §4.3, §4.6 이다. 알리는 때는 반영 뒤이고 그 앞에는 알리지 않는다.

## 11. 결정 표

「오너 확인」 칸의 ⛔ 는 오너가 답해야 하는 결정이고 그 답 없이는 명세를 머지할 수 없다. 「추천」은 명세의 머지로 승인된다. 오너의 글자가 있는 것은 방향을 승인한 「그대로 가」 하나다. 2026-12-15 오너가 결정 페이지의 질문 전부에 「추천대로 진행해」라고 답해 ⛔ 행은 모두 추천안으로 확정됐다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 707 | 범위 | `rcm check --preset NAME`(여러 번)과 `rcm check --json`. 플래그가 없으면 출력, 종료 코드, 요청 어느 것도 바뀌지 않는다. 예외는 결정 718(PR2) 하나이고 오너가 Q9 에 「넣는다」고 답할 때만이다. 서버, DB, 와이어는 바뀌지 않는다 | 추천(방향은 승인됨: 「그대로 가」). 예외는 확정 2026-12-15 (Q9 추천안) | — |
| 708 | 다시 매기는 규칙 | 줄은 지금처럼 만든다. `--preset` 모드에서 FAIL 줄은 귀속을 알고 지목한 프리셋의 필요 대상을 담지 않을 때만 `warn` 이 된다. 글은 그대로 두고 ` · not needed by --preset <names>` 를 붙인다. 버린 안: 줄 지우기, 섞인 줄 나누기, `--repo` 플래그 | 추천 | 범위의 단위가 프리셋이다(Q10) |
| 709 | 그대로 두는 줄 | `pools`, `capacity`, `machines`, `local preset tools`, `service preset tools`, `release <repo>` 를 뺀 모든 줄은 어느 모드에서나 지금 등급을 지킨다(전체 목록은 사실 11) | 확정 2026-12-15 (Q4 추천안) | — |
| 710 | pools | `pool` placement 인 지목한 프리셋의 `pool` 이 필요 대상이다. 덧붙은 `pools` 는 아니다. `any-capable` 프리셋은 `capacity` 로 판정한다. null 은 FAIL 로 남는다 | 확정 2026-12-15 (Q6 추천안) | — |
| 711 | 돌 곳이 없는 지목 프리셋 | 지목한 프리셋이 `capacity.unreachable` 에 있으면 `capacity` 줄이 FAIL 이다. 기다리는 검사도 여기에 든다(사실 25, CJ40). `placement` 줄은 warn 으로 남는다 | 확정 2026-12-15 (Q3 추천안) | 플래그 없는 모드보다 엄하다 |
| 712 | 모르는 프리셋 이름 | 모르는 이름마다 서버의 프리셋을 나열한 `preset` FAIL 줄 하나, 종료 1. `/api/status` 를 읽지 못했으면 그 줄은 없다 | 확정 2026-12-15 (Q2 추천안) | — |
| 713 | JSON 꼴 | §4.3: `check_version` 1, `ok`, `exit`, `presets`, `rows[{name, state, detail, downgraded}]`, 소문자 state, 차례 있는 목록 | 확정 2026-12-15 (Q1 추천안) | — |
| 714 | 종료 코드 | `cmd_check` 밖으로 오류가 새어 나오지 않는 실행이면 두 모드 모두 0 / 1 / 2 그대로다. 닿지 않음, 401, 서버 없음은 `--json` 에서도 1 이다. 서버 신원을 확인하지 못한 짝지은 클라이언트는 지금처럼 `server identity` FAIL 줄과 1 을 받는다(`cli.py:5114-5119`). 새어 나온 오류는 결정 725 가 정한다 | 확정 2026-12-15 (Q8 추천안) | — |
| 715 | 판이 섞일 때 | 코드는 고치지 않는다. 따라간 옛 클라이언트는 종료 2 다. 문서는 서버가 이 릴리스를 돌린 뒤에 플래그를 쓰거나 클라이언트를 고정하라고 말한다 | 확정 2026-12-15 (Q7 추천안) | — |
| 716 | 글 출력 | PR1: 플래그가 없으면 바이트까지 같고 요청도 같다. `--preset` 에서는 낮춘 줄의 라벨이 바뀌고 덧붙임이 붙으며 `preset` 줄은 `presets` 뒤에 나온다. PR2(Q9)가 플래그 없는 모드를 바꾸는 유일한 변경이다 | 추천 | — |
| 717 | 두는 곳 | 순수 모듈 `core/check_scope.py`(귀속, 다시 매기기, `preset` 줄). `_pools_row` 에 키워드 전용 `health` 를 더하고 `_machine_check_rows_with_list` 를 새로 둔다. 그 밖의 줄 만드는 함수는 그대로다. 버린 안: 그 함수들이 대상을 돌려주게 하기, 귀속을 위해 한 번 더 가져오기 | 추천 | — |
| 718 | 도구 줄 둘의 다른 풀 프리셋 | PR2: `pool` 프리셋의 `pool` 이 `default` 가 아니고 `pools` 에도 `default` 가 없으면 `· pool <name>` 을 붙여 적고 줄을 실패시키지 않는다(플래그 없는 모드도). 규칙은 도우미 하나 `_runs_on_other_pool` 에 둔다. service 줄은 풀 정보를 `/api/status`(`status_presets`)에서, local 줄은 서버 설정에서 가져온다. 풀 정보가 없으면 지금처럼 매긴다. PR2 는 `core/check_scope.py` 의 귀속을 바꾸지 않는다. 다른 풀 프리셋도 귀속에 남으므로 PR2 가 낮추는 경우를 늘리지는 않는다(§4.5) | 확정 2026-12-15 (Q9 추천안) | 요청에 없음 |
| 719 | 얼린 계약 | §4.7. JSON 키는 `docs/usage.md` 와 `docs/usage.ko.md` 에 적고 CJ42 가 잠근다 | 추천 | — |
| 720 | 릴리스 귀속 | 지목한 프리셋이 그 레포의 프로필 역할에 있거나 `repo = <repo>` 이면 `release <repo>` 줄은 지목한 프리셋의 것이다 | 확정 2026-12-15 (Q5 추천안) | — |
| 721 | 범위의 단위 | 프리셋 단위다. 같은 레포의 다른 프리셋도 「다른 것」이다 | 확정 2026-12-15 (Q10 추천안) | 요청은 「다른 레포」라고 한다 |
| 722 | PR 분할과 순서 | §5: PR0, PR1, PR2 차례(PR2 는 Q9 = 넣는다일 때만) | 추천 | — |
| 723 | 검사 레인 | PR1 full, PR2 short | 확정 2026-12-15 (레인 질문 추천안) | — |
| 724 | 귀속이 읽는 것 | `--preset` 을 줄 때만 셈하고 자기 줄이 등급을 매긴 답을 읽는다. `pools` 는 받아 둔 첫 `/api/health`(`held_health`. 답하지 않았으면 `None` 이고 귀속은 모름)를, `capacity` 와 `service preset tools` 는 `health_body` 를, `machines` 는 한 번 받은 `/api/machines` 목록을 읽는다. 그 밖에 `/api/status` 의 프리셋(`status_presets`. `None` 이면 여섯 줄이 FAIL 로 남는다)과 서버 설정을 읽는다. 요청을 더하지 않는다 | 추천 | — |
| 725 | `--json` 에서 `cmd_check` 밖으로 오류가 새어 나올 때 | Q11 a: 그때까지의 줄과 `check` `fail` 줄을 담은 문서 하나를 찍고 종료 1. `KeyboardInterrupt` / `SystemExit` 는 받지 않는다(130 / 2 그대로). 짝지은 클라이언트를 따로 다루지 않는다(그 길에 닿지 않는다, 사실 15). 플래그 없는 모드는 그대로다 | 확정 2026-12-15 (Q11 추천안) | 요청에 없음. `--json` 에서 새어 나온 `ClientError` / `sqlite3.Error` 는 3 이 아니라 1 로 끝난다 |

### 11.1 오너에게 물을 것

결정 페이지에 올릴 질문이다. 기본값은 이 명세가 권하는 답이다. E1 과 E2 는 오너가 아니라 메인 세션이 채울 바깥 사실이다.

| id | 종류 | 질문 | 선택지 | 기본값 | 까닭 |
|---|---|---|---|---|---|
| Q1 | POLICY | `rcm check --json` 은 어떤 꼴을 찍나? | a: §4.3 의 꼴(`check_version`, `ok`, `exit`, `presets`, `name` `state` `detail` `downgraded` 로 된 차례 있는 `rows`, 소문자) · b: 같되 글 출력 라벨에 맞춘 대문자 `FAIL`/`OK`/`WARN` · c: 줄 이름을 키로 한 객체 | a | doctor 의 JSON 이 이미 `doctor_version`, `exit`, 소문자 state 를 쓴다(`docs/operating.md:621-627`). 줄 이름이 겹치므로(`irreversible hold`) c 는 줄을 잃는다. 머지 때 얼어붙는다 |
| Q2 | POLICY | 모르는 `--preset` 이름의 종료 코드는? | a: `preset` FAIL 줄과 1 · b: 2(사용법) | a | rcm 은 서버에 물은 뒤에야 이름을 모른다는 것을 안다. 2 는 서버에 닿지도 않는 경우의 코드다(`docs/commands.md:80`). `check` 의 계약은 0/1 이다 |
| Q3 | POLICY | `--preset` 모드에서 지금 돌릴 머신이 없는 지목 프리셋은 FAIL 인가? | a: 서버의 `capacity.unreachable` 이 그 이름을 적으면 FAIL(placement 줄은 warn 으로 남음) · b: 지금의 warn 을 지킨다 | a | 플래그 없는 모드에서는 다른 프리셋이 아직 돌 수 있어서 warn 으로 보인다(`cli.py:4680-4681`). 그 프리셋을 지목한 게이트에서 b 는 잡이 시작할 수 없는 프리셋을 통과시킨다. a 를 고르면 지목한 프리셋의 검사가 아직 기다리는 동안에도 게이트가 실패한다. 서버가 기다리는 검사를 닿을 수 없는 것으로 세기 때문이다(`capabilities.py:1715-1722`, CJ40). 그동안 그 프리셋의 잡은 기다리기만 한다. 그때도 게이트가 통과해야 한다면 b 를 고른다 |
| Q4 | POLICY | `--preset` 모드에서 지금 등급을 지키는 줄은? | a: `pools`, `capacity`, `machines`, `local preset tools`, `service preset tools`, `release <repo>` 를 뺀 모든 줄. 곧 python, client config, server, server identity, token, presets, client, cancel, supersede, irreversible hold, advertise, timezone, placement, storage, notify, shelf, server config(포트 줄과 설정 오류 줄), local data dir, public url, local presets, local shelf, local rcmw, git · b: `storage` 와 `shelf` 도 낮춘다 | a | 모든 프리셋이 이 줄들을 필요로 한다. 요청은 다른 레포나 프리셋의 실패만 경고로 옮긴다(사실 11) |
| Q5 | POLICY | `release <repo>` 줄은 언제 지목한 프리셋의 것인가? | a: 지목한 프리셋이 그 레포의 릴리스 프로필 역할에 있거나 지목한 프리셋이 `repo = <repo>` 일 때 · b: `repo = <repo>` 일 때만 | a | 게이트 같은 트리 프리셋은 흔히 `repo` 가 없지만 프로필은 그 프리셋을 `gate` 역할에 적는다(`config.py:247`) |
| Q6 | POLICY | `pool` 과 덧붙은 `pools` 가 있는 지목 프리셋은 어느 풀이 살아 있어야 하나? | a: `pool` 만(보통의 `rcm run` 이 쓰는 것). 죽은 덧붙은 풀은 warn 으로 보인다 · b: 모두 | a | `pools` 는 「extra pools a session may choose with --pool」이다(`docs/configuration.md:49`) |
| Q7 | POLICY | 새 클라이언트가 옛 서버에 이 플래그를 쓰면 어떻게 되나? | a: 코드는 그대로다. 따라간 옛 클라이언트가 종료 2 로 끝난다. 문서는 서버가 이 릴리스를 돌린 뒤 플래그를 쓰거나 `--no-follow` / `RCM_CLIENT_VERSION=installed` 로 고정하라고 말한다 · b: 이 플래그를 준 `check` 는 서버를 따라가지 않는다 | a | b 는 명령 하나를 위해 따라가기 표(`follow.py:83-99`)를 바꾼다. 종료 2 는 통과로 잘못 읽히지 않는다 |
| Q8 | POLICY | `--json` 에서도 닿지 않는 서버는 종료 1 인가? | a: 플래그 없는 `rcm check` 처럼 1 · b: `rcm eta`/`jobs`/`top` 처럼 3(모름) | a | `rcm check` 는 「any FAIL exits 1」을 문서에 적었다(`docs/commands.md:26`). b 는 한 모드를 위해 얼린 종료 코드를 바꾼다 |
| Q9 | POLICY | 서버의 로컬 레인이 돌리지 않는 풀의 프리셋 때문에 `service preset tools` 와 `local preset tools` 가 실패하는 일을 없앨까(플래그 없는 모드도)? | a: PR2 로 넣는다. `pool` 프리셋의 `pool` 이 `default` 가 아니고 `pools` 에도 `default` 가 없으면 `· pool <name>` 을 붙여 적고 줄을 실패시키지 않는다. service 줄의 풀 정보는 `/api/status` 에서, local 줄의 풀 정보는 서버 설정에서 가져온다. 풀 정보가 없으면 지금처럼 매긴다 · b: M14 에 넣지 않는다(후속 메모를 남김) | a | 서버는 모든 프리셋의 도구를 재지만(`server.py:6996-7013`) 로컬 레인은 기본 풀만 돌린다(`server.py:1719-1721`). doctor 는 이미 그런 프리셋을 `other_pool` 로 다룬다(`core/doctor.py:407-417`). 이 레포의 `linux-checks` 예시 때문에 `cargo` 가 없는 코디네이터는 모두 `rcm check` 에서 실패한다. 요청에 없고 플래그 없는 모드를 바꾸는 유일한 변경이다(결정 707) |
| Q10 | POLICY | `--preset` 에서 같은 레포의 다른 프리셋은 「다른 것」인가? | a: 그렇다. 프리셋 단위 · b: 아니다. 다른 레포의 실패만 경고가 된다 | a | 오너는 프리셋마다 하는 검사를 요청했다. b 는 실패하는 모든 프리셋의 레포를 알아야 하는데 `repo` 는 선택 키라서 레포가 없는 프리셋이 많다 |
| Q11 | POLICY | `--json` 을 주었을 때 `rcm check` 가 줄을 만드는 중에 오류가 새어 나오면 어떻게 하나? | a: catch-all. 그때까지의 줄과 `check` `fail` 줄을 담은 문서 하나를 찍고 종료 1 로 끝난다. 지금 3 인 새어 나온 `ClientError` 나 `sqlite3.Error` 는 `--json` 에서 1 이 된다 · b: 같은 문서를 찍되 종료 코드는 지금 길이 주는 값을 지킨다(`ClientError` / `sqlite3.Error` 는 3, 그 밖에는 1). 그러면 `exit` 키가 3 일 수 있고 키 표가 그렇게 적는다 · c: catch-all 을 두지 않는다. stdout 은 비고 종료 코드는 지금과 같다 | a | `rcm check` 는 「any `FAIL` exits 1」을 문서에 적었고(`docs/commands.md:26`) 0 / 1 / 2 만 적는다. 문서 하나를 읽는 게이트는 어느 경우에나 문서를 하나 받아야 한다. 기준 커밋에서 찾은 어떤 입력도 3 에 닿지 않으므로(사실 15) a 가 바꾸는 코드는 지금 닿는 길이 없다. b 는 3 의 뜻 「unknown, never treated as a failure」(`docs/commands.md:73`)를 지키지만 `exit` 값이 셋이 된다. c 에서는 게이트가 빈 stdout 을 파싱해야 한다. 어느 선택지도 0 을 내지 않는다 |
| LANE | POLICY | PR 마다의 검사 레인 | PR1 full · PR2 short(§5 대로) | PR1 full, PR2 short | §5 의 검사 레인 칸 |
| E1 | EXTERNAL | 오너가 「그대로 가」로 승인한 계획의 글 그대로. 머리말에 쓴다 | 메인 세션이 붙인다 | — | in 파일에는 영어 설명만 있다(10 ~ 11줄). 이 명세의 재료를 막지는 않는다 |
| E2 | EXTERNAL | 하류의 `linux-checks` FAIL 은 어느 줄에서 났나(`service preset tools` 인가 `machines` 인가)? | 메인 세션이 하류 게이트 로그를 읽는다 | — | 설계는 둘 다 덮는다(사실 6, 8, 9). 이 답에 따라 Q9 하나로 플래그 없는 모드의 하류 경우가 풀리는지가 정해진다. 막지는 않는다 |

## 12. 격리 반박에서 바뀐 것

첫 표는 `scenario-author` 의 표(`.verify/handoff/m14/scenario-table.md`)에서 바꾼 행이다. 둘째 표는 1라운드 격리 검증의 지적과 2판에서 바꾼 것이고 셋째 표는 2라운드 격리 검증의 지적과 3판에서 바꾼 것이다. 넷째 표는 3라운드 격리 검증의 지적과 4판에서 바꾼 것이다.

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

1라운드에서 격리 검증 에이전트는 1판을 보고 high 0 건, medium 5 건, low 6 건을 지적했다(`P1-2-in.md`). 열한 건 모두 2판에 반영했고 그 밖에는 바꾸지 않았다.

| id | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|
| R1-1 | MED | `machines` 필요 대상 규칙과 `service preset tools` 의 설정되지 않은 passthrough 갈래에 §7 행도 변이도 없었다 | CJ34(다른 프리셋의 실패한 검사 → warn), CJ35(자기 것 / `checks` / 재검사 → FAIL), CJ36(`preset` 이나 `checks` 가 없음 → FAIL), CJ37(설정되지 않은 passthrough). 변이 `m14-scope-machines-checks-ignored`, `m14-scope-machines-no-preset-downgraded`, `m14-scope-service-unset-ignored` | 708 · 709 |
| R1-2 | MED | 귀속이 어떤 데이터를 읽는지 적지 않았다. `_machine_check_rows` 는 안에서 `/api/machines` 를 가져오고(`cli.py:3512`) `_pools_row` 는 `/api/health` 를 다시 가져온다(`cli.py:4617`) | 귀속은 `--preset` 에서만 셈하고 저마다 자기 줄이 등급을 매긴 답을 읽는다. 받아 둔 `/api/health` 는 `_pools_row(…, health=…)` 로 넘기고 목록은 `_machine_check_rows_with_list` 에서 받는다. 플래그 없는 모드는 요청을 지킨다. §4.1 표에 「읽는 것」 칸을 더했다. CJ43, 변이 `m14-pools-attribution-refetch` | 717 고침, 724 새로 |
| R1-3 | MED | 707 은 「플래그가 없으면 바뀌지 않는다」고 했는데 PR2 는 플래그 없는 모드의 등급을 바꾼다 | 707 이 결정 718 을 유일한 예외로 적는다. Q9 가 「넣는다」일 때만이다. §0, §4.4, §4.7 도 같게 말한다 | 707 · 716 |
| R1-4 | MED | PR2 가 service 줄에서 프리셋의 풀을 어디서 가져오는지 말하지 않았다. `preset_env` 에는 풀이 없다(`server.py:7003-7013`) | service 줄은 `/api/status` 프리셋의 `pool` / `pools` / `placement`(서버가 보는 값)를, local 줄은 서버 설정을 쓴다. 규칙은 doctor 것이다(`pool` 도 `pools` 도 `default` 를 담지 않음). 정보가 없으면 지금처럼 매긴다. CJ31 의 고정 데이터를 드러내 적었고 CJ44 와 변이 `m14-other-pool-extra-default-exempt` 를 더했다 | 718 |
| R1-5 | MED | JSON 문서의 키를 잠그는 문서가 없었다 | `docs/usage.md` 와 `docs/usage.ko.md` 의 게이트 절 아래 `####` 소절에 키 표를 둔다. 명령 안내서는 표를 하나 더 받을 수 없다(사실 24). 두 파일을 PR1 의 겹치는 파일에 넣었다. CJ42 가 진짜 명령을 표에 대어 본다 | 719 |
| R1-6 | LOW | `preset` 줄은 `core/check_scope.py` 가 만드는데 그 변이는 `cli.py` 를 가리켰다 | 변이 `m14-unknown-preset-no-row` 의 경로를 `core/check_scope.py` 로 바꿨다. §4.2 는 그 줄을 모듈이 만든다고 적는다 | 717 |
| R1-7 | LOW | CJ13 이 결과가 다른 고정 데이터 셋을 한 행에 묶었다 | CJ13 은 멀쩡한 옛 서버(종료 0), CJ38 은 다른 프리셋의 풀이 죽은 옛 서버(종료 0), CJ39 는 지목한 항목에 `placement` / `pool` 이 없는 경우(종료 1)다 | — |
| R1-8 | LOW | Q3 의 기본값에서는 검사가 기다리는 지목 프리셋이 FAIL 이 된다. 서버가 기다리는 검사를 닿을 수 없는 것으로 세기 때문이다 | 기본값은 지킨다. 경계 행 CJ40 이 그 결과를 적고 사실 25 를 더했다. Q3 의 까닭 칸에 그 결과를 적어 오너가 b 를 고를 수 있게 했다 | 711 |
| R1-9 | LOW | 사실 11 과 Q4 가 서로 다른 줄을 나열했다 | 사실 11 이 여섯 줄 밖의 모든 줄을 나열하고 Q4 의 a 가 그 목록을 되풀이한다. `public url`, `advertise`, `cancel`, `supersede`, `irreversible hold`, `notify`, `placement`, `server config` 줄 둘을 더했다 | 709 |
| R1-10 | LOW | `--json` 에서 `cmd_check` 밖으로 새어 나온 예외가 stdout 을 비우고 종료 3 으로 끝났다 | `--json` 의 catch-all 은 `check` `fail` 줄을 담은 문서 하나를 찍고 종료 1 로 끝난다. 짝지은 클라이언트의 2/3 길은 지킨다. CJ41, 변이 `m14-json-catchall-missing` | 714 · 725 새로 |
| R1-11 | LOW | PR0 이 `PLAN.md:414` 와 `PLAN.md:504` 를 고치지 않았다 | PR0 이 둘 다 고치고 결정 범위 줄 `PLAN.md:809`(707~725)도 고친다 | 722 |

고치지 않은 MED/LOW 지적은 없다.

2라운드에서 격리 검증 에이전트는 2판을 보고 high 1 건, medium 3 건, low 4 건과 제안 하나를 냈다(`P1-3-in.md`). 모두 3판에 반영했고 그 밖에는 바꾸지 않았다.

| id | 등급 | 2판 | 3판 | 결정 |
|---|---|---|---|---|
| R2-1 | HIGH | CJ41 (a) 는 `_pools_row` 를 바꿔 `ClientError` 를 던지게 했다. `cmd_check` 는 그것을 `cli.py:5190` 에서 받아 `presets` FAIL 과 종료 1 로 끝내므로 catch-all 에 닿지 않았다. §4.3, §9, 714, 725 는 기준선 3 과, stdout 이 비는 짝지은 클라이언트의 2/3 길을 적었다. 그러나 그 길에 닿는 입력은 없다. `PairUnverified` 는 `ClientError` 이고(`client.py:414`) `cmd_check` 가 `cli.py:5153`, `5161`, `5190` 에서 받는다 | 사실 15 를 다시 쓰고 사실 28 을 쟀다. CJ41 을 다시 지었다. (a) 는 실제로 새는 자리다. `/api/health` 가 200 `[]` 이면 `cli.py:5131` 에서 `AttributeError` 가 난다(지금은 빈 stdout, traceback, 종료 1). (b) 는 모든 처리기 밖의 `_client_for`(`cli.py:5105`)를 바꿔 `ClientError` 를 던지게 한다(지금은 stderr, 종료 3). (c) 는 같은 바꿔 끼우기로 `KeyboardInterrupt` 를 던진다(두 모드 모두 130). 짝지은 클라이언트를 따로 다루는 처리를 §4.3, §9, 714, 725 에서 뺐다 | 714 · 725 |
| R2-2 | MED | `status_presets` 가 `None` 이면 여섯 줄이 모두 FAIL 로 남는다는 규칙에 로컬 줄을 보는 행이 없었다(CJ6 에는 `--config` 가 없다) | CJ45 를 더했다. `--config` 를 주고 `/api/status` 가 500 이면 `local preset tools`, `service preset tools`, `release other` 가 덧붙임 없는 `FAIL` 로 남는다. `/api/status` 가 답하면 세 줄을 낮춘다. 변이 `m14-scope-status-none-downgraded` | 724 |
| R2-3 | MED | §7.2 가 아직 쓰지 않은 코드의 `old` 글도 닻 계획도 적지 않았다 | §7.2 에 닻 칸과 규칙을 더했다. 변이마다 `old` 는 `# mutcheck: <name>` 을 단 PR1/PR2 코드 한 줄이고 그 `Mutant` 항목과 같은 PR 에서 더한다. 정확히 한 번 나오는지는 `tests/test_mutcheck_anchors.py:89-91` 이 본다(규칙은 `scripts/mutcheck.py:32260-32261`). PR2 의 규칙은 도우미 하나 `_runs_on_other_pool` 에 있으므로 PR2 의 변이는 저마다 닻이 하나다(§4.5, §5) | 717 · 718 |
| R2-4 | MED | 725 는 종료 코드를 바꾸는데도(`--json` 에서 3 → 1) 추천이었다. 그런데 §0 과 §4.7 은 종료 코드가 바뀌지 않는다고 했다 | 725 를 새 Q11(a / b / c, 기본값 a)과 함께 ⛔ 로 올렸다. §0 과 §4.7 은 지금 새어 나온 오류가 끝나는 코드(traceback 과 1, 3, 130)와 `--json` 이 하는 일을 적는다 | 714 · 725 |
| R2-5 | LOW | `health_body` 의 `{}`(`cli.py:5110`, `5129-5130`)로는 답하지 않은 `/api/health` 와 답한 `/api/health` 를 가리지 못한다 | `_pools_row` 는 따로 둔 `held_health` 를 받는다. 이 값은 `client.health()` 가 객체를 돌려줬을 때만 `None` 이 아니다. 다른 줄이 읽는 `health_body` 는 그대로다. CJ8 (d), 변이 `m14-pools-unanswered-health-as-empty` | 724 |
| R2-6 | LOW | 덧붙은 풀(Q6, CJ10 B), Q5 의 `repo` 갈래, `status_presets` 가 `None` 인 경우에 변이가 없었다 | `m14-scope-pool-extras-required`(CJ10 B)를 더했다. `m14-scope-release-repo-key-ignored`(CJ24 b)를 더했고 CJ24 를 고정 데이터 셋으로 나눴다. (b) 는 어느 역할에도 `app` 을 적지 않으므로 역할 변이가 그 결과를 가리지 못한다. `m14-scope-status-none-downgraded`(CJ45)도 더했다 | 710 · 720 · 724 |
| R2-7 | LOW | §6 은 CJ34 ~ CJ37 을 할 일 2(순수 모듈)에 두었지만 그 행들은 할 일 3 의 연결이 있어야 돈다 | CJ34 ~ CJ37 을 할 일 3 으로 옮겼다. CJ8 도 옮겼다. 새 (d) 에 `held_health` 가 필요하기 때문이다. CJ45 도 할 일 3 에 넣었고 CJ46 은 할 일 2 에 넣었다 | — |
| R2-8 | LOW | §0 이 PR2 예외를 두 번 말했다. 사실 27 의 grep 은 이 문서가 고정한 커밋이 아니라 `bc159ba4` 에서 돌렸다 | §0 의 둘째 문단을 다시 써서 예외를 한 번만 말한다. 사실 27 은 `25552563` 에서 다시 돌렸고 그 커밋의 코드는 `8d0857d9` 와 같다(`git diff --stat` 에는 `docs/m14-workplan.md` 만 나온다) | — |
| R2-9 | 제안 | 섞인 줄(지목한 대상과 지목하지 않은 대상이 함께 든 줄)이 FAIL 로 남는다는 것은 708 에서 따라 나온다. 그러나 문서에 적지 않았고 `pools` 로 보이지도 않았다 | §4.1 에 한 줄을 더했다. CJ46 을 더했다(`pools_without_workers: ["linux", "mac2"]` 에서 `--preset gate` 는 덧붙임 없는 `FAIL`). `m14-scope-named-pool-ignored` 는 CJ46 도 빨갛게 만들어야 한다 | 708 |

2라운드에서도 고치지 않은 MED/LOW 지적은 없다.

3라운드에서 격리 검증 에이전트는 3판을 보고 high 0 건, medium 5 건, low 5 건을 냈다(`P1-4-in.md`). R3-10 은 그대로 두었고 나머지 아홉 건은 4판에 반영했다. 그 밖에는 바꾸지 않았다.

| id | 등급 | 3판 | 4판 | 결정 |
|---|---|---|---|---|
| R3-1 | MED | `m14-scope-machines-no-preset-downgraded` 가 CJ36 (a) 에서 살아남았다. 이름 없는 실패 항목이 하나뿐이면 그 항목을 건너뛰어도 귀속이 빈 집합이 되고 빈 귀속은 어차피 FAIL 로 남는다 | CJ36 (a) 에 둘째 실패 항목 `preset: "chk-y"` 를 더했다. 이제 이름 없는 항목을 건너뛰면 `{chk-y}` 가 남고 줄이 낮춰진다. §7.2 에 규칙을 더했다. 모름을 지키는 가드는 독립된 조건으로 빈 집합 조건보다 앞에 두고 그 변이를 잡는 행은 알려진 다른 대상을 싣는다 | 708 |
| R3-2 | MED | §6 의 할 일 2(순수 모듈)가 CJ1 CJ2 CJ3 CJ4 CJ9 CJ10 CJ11 CJ12 CJ24 CJ40 CJ46 을 적었는데 이 행들은 `cmd_check` 를 거쳐 돈다 | 할 일 2 에는 모듈과 `tests/test_check_scope_m14.py` 만 남기고 CJ 행은 두지 않는다. 열한 행은 할 일 3 으로 옮겼다 | — |
| R3-3 | MED | 「기본 풀 프리셋」 고정 데이터(CJ1 `app`, CJ11 `app`, CJ23 `b`, CJ29 `b` / `gate`, CJ45 `b`)가 `pool` 도 `placement` 도 적지 않았다. 아무것도 적지 않은 프리셋은 any-capable 이 되고(`config.py:991`, `1098-1104`, `core/status.py:534`) 도구 줄을 실패시키지 않는다(`cli.py:4709`, `4748`) | 그 행들은 대역에 `{"placement": "pool", "pool": "default", "pools": []}` 를, TOML 에 `pool = "default"` 를 적는다. §7 머리에 모든 행에 걸리는 규칙을 더했다. CJ3 과 CJ37 은 이제 `--config server.toml` 을 적는다. 도구 줄은 서버 설정이 있을 때만 나오기 때문이다(`cli.py:5198`) | — |
| R3-4 | MED | CJ25 와 CJ29 는 맨 명령만 적었다. 빌드 머신의 `~/.config/rcm` 은 운영이다 | 두 행 모두 시험 서버의 꼴을 적는다. `--server http://127.0.0.1:<port>`, `--config $D/server.toml`, `HOME=$D/home`, `XDG_CONFIG_HOME=$D/home/.config`, `RCM_SERVER`, `$D` 안의 파일에서 읽은 `RCM_TOKEN`, 환경 확인, 그리고 띄우기와 `kill -9` 와 멈추기에 쓰는 `tools/live_proc.py` 다 | 715 |
| R3-5 | MED | 모르는 필요 대상(CJ36 b, CJ39)과 종료 0 으로 끝나는 catch-all(CJ41 a, b)에 변이가 없었다 | `m14-scope-required-unknown-downgraded` 와 `m14-json-catchall-exit-zero` 를 더했다. 앞의 것은 `pools` 와 `machines` 가 도우미 하나를 쓰므로 닻이 하나다. 뒤의 것은 catch-all 의 `return 1` 이고 `except Exception` 과 다른 줄이다. `m14-scope-unknown-downgraded` 는 이제 CJ8 (a), (d), CJ36 (a) 를 적는다 | 710 · 725 |
| R3-6 | LOW | PR2 는 도구 줄을 바꾸는데 `core/check_scope.py` 의 귀속에 대해서는 말하지 않았다 | PR2 는 귀속을 그대로 두고 `core/check_scope.py` 를 고치지 않는다(§4.5, §5, 718). 다른 풀 프리셋은 귀속에 남는다. 지목한 프리셋이 그런 프리셋일 때 FAIL 이 더 엄해지는 것이 유일한 결과다 | 718 |
| R3-7 | LOW | §4.3 은 catch-all 을 `cmd_check` 밖에 두는 것으로 적었다. 그러나 catch-all 에는 `cmd_check` 의 지역 변수 `rows` 가 필요하다(`cli.py:5065`) | catch-all 은 `cmd_check` 안에서 `rows` 가 생긴 뒤의 모든 것을 감싸는 `try` / `except Exception` 이다. `--json` 이 없으면 같은 예외를 다시 던진다 | 725 |
| R3-8 | LOW | 사실 7 이 「예외는 Q3」이라고 적어 Q3 가 `placement` 를 바꾸는 것처럼 읽혔다 | 사실 7 은 이 줄들이 바뀌지 않는다고 적는다. Q3 는 `capacity` 줄을 바꾸고 `placement` 는 warn 으로 남는다 | 711 |
| R3-9 | LOW | §4.5 가 `docs/configuration.md:964-966` 을 가리켰다 | `docs/configuration.md:965-967` | — |
| R3-10 | LOW | E1(승인된 계획의 글 자체)이 아직 없다 | 그대로 두었다. 막는 것이 없고 메인 세션이 붙인다(§11.1 E1) | — |

3라운드에서도 고치지 않은 MED 지적은 없다. LOW 하나(R3-10)는 지적대로 그대로 두었다.

## 13. 구현하며 바뀐 것 (Changed while implementing)

| PR | 바뀐 것 | 이유 |
|---|---|---|
| PR0 | 명세 PR(#382)이 `PLAN.md` 를 고치지 않았다. 머리 줄 v2.22, M14 항목, `rcm check` 항목, CLI 표, 결정 범위 줄은 이 기록 PR 이 고친다 | 명세 PR 에서 빠뜨렸다(§5 PR0 행) |
| PR1 | 귀속(`attribute`)은 `--preset` 을 줄 때만 센다. 플래그 없는 점검에서는 귀속을 셈하지 않는다 | 엣지 감사 GAP-1: 꼴이 틀린 `capacity` 가 플래그 없는 점검을 traceback 으로 멈췄다. 플래그 없는 출력이 1.0.0 과 같아야 한다(§4) |
| PR1 | CJ25(옛 클라이언트가 새 플래그를 거절)는 실기에서 판정하지 못했다 | 두 빌드가 모두 1.0.0 이라 클라이언트가 따라가지 않았다. 다음 판 올림 뒤에 다시 본다 |
| PR2 | `_runs_on_other_pool` 의 조건을 `placement` 와 `pool` 두 줄로 나누고 변이 둘을 더했다. 동작은 같다 | P3 LOW: 값이 없을 때 면제하지 않는 것을 시험(CJ44 e · f)으로 잠갔다 |
