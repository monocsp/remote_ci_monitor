# M19 작업 명세: golive 출시 권한을 admin 과 나눈다 (이슈 #402)

> 이 문서는 M19 의 작업 명세 1판이다. 격리 반박을 받기 전의 판이라서 §12 에는 반박 기록이 아직 없다.
>
> 출처는 이 레포의 이슈 #402 다. 하류 프로젝트의 세션이 썼고 공개 레포의 이슈라서 프로젝트 이름과 경로 없이 쓰였다. 이슈 전문(`issue-402.md`), 오너의 말 원문(`P1-1-in.md`), 오너의 답(`owner-answers-1.md`), 아스트라와 논의한 기록(`astra-1-out.md`)은 핸드오프 폴더 `.verify/handoff/docs-m19-golive-release-grant-workplan/` 에 있다. 이 폴더는 git 이 무시하므로 레포에 들어가지 않는다.
>
> 오너의 말을 글자 그대로 옮긴다. 대괄호 안은 이 명세가 가린 하류 프로젝트의 이름이다. 공개 레포이기 때문이다(결정 815, §8). 가리지 않은 원문은 위의 `P1-1-in.md` 에 있다.
>
> - 2026-12-23: 「https://github.com/monocsp/remote_ci_monitor/issues/402 이 이슈 해결해보자 [하류 프로젝트]에 서 온거야」
> - 2026-12-23(작업 중): 「계획상세하게 세워서 다 작업하고 dev반영까지해 가능하면 메인까지올ㄹ리고 운영에올려」
> - 2026-12-23: 「아스트라와 논의해서 필수적인것만 물어보도록 해」
> - 2026-12-23: 물은 둘에 답했다. 브라우저 로그인 토큰에는 「부모를 따른다 (Recommended)」, admin 토큰 폐기와 예약된 출시에는 「admin 도 취소한다 (Recommended)」다(§1.4).
>
> 오너가 늘 지키라고 한 규칙도 이 명세에 걸린다. 사람 손이 드는 단계를 최소로 한다. 질문은 몇 개로 줄이고 원칙으로 정해 한 번에 확인받는다. fail-open(모를 때 여는 쪽으로 두는 것)은 금지다. 공개 레포에는 하류 프로젝트의 이름을 쓰지 않는다.
>
> 결정 번호는 790 부터 815 까지다. M16 §11 은 772 에서 끝나고 열린 명세 PR #401 의 M18 이 773~786 을 쓴다. 787~789 는 M18 의 여유로 비워 둔다. `git grep` 으로 `결정 79x` 와 `| 79x |` 를 찾으면 0건이다. 마일스톤 코드 M17 은 쓰지 않고 비워 둔다. `M19` 라는 글자는 `docs/m5y-workplan.md:131`, `:235`, `:545`, `:1330` 에도 있다. 그 글자는 M5y 의 측정 행 ID(M10~M19)이고 마일스톤이 아니다. 시나리오 접두어는 `GL` 이다. 기준 커밋에서 `tools/scenario_trace.py --prefix-usage GL` 은 `no test uses it — free` 라고 답했다. `RG` 는 이미 쓰인다.
>
> 기준 커밋은 `fea2d63bb2d15c38af22c5063592c665356e1c3f` 다. 2026-12-23 의 `origin/dev` 와 같다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 `server.py` 처럼 그 폴더부터의 경로만 적는다. 명세 PR 의 브랜치는 `docs/m19-golive-release-grant-workplan` 이다.

본문과 표는 아래 말을 여기서 정한 뜻으로 쓴다.

- **golive 출시** = `POST …/release/golive` 에 `mode=release` 로 보내는 요청. 지금 보내는 것과 예약하는 것이 모두 든다. 같은 라우트의 `mode=plan` 은 출시가 아니다.
- **grant** = 클라이언트 토큰에 저장소 단위로 붙이는 출시 권한. grant 가 있는 토큰은 그 저장소의 golive 출시를 걸 수 있다.
- **문** = 서버가 golive 출시 요청을 권한으로 가르는 곳(`server.py:2527-2528`).
- **거두기** = `rcm token revoke-grant` 로 grant 를 없애는 일. **폐기** = `rcm token revoke` 로 토큰 전체를 못 쓰게 하는 일.
- **75** = 종료 코드 75. 출시 잡이 75 로 끝나면 반복 사슬이 다음 시도를 만든다(F15).
- **시작 전 잡** = 상태가 UPLOADING · QUEUED · SCHEDULED 인 잡. 예약된 잡과 대기 중인 잡이 여기에 든다. 75 뒤에 기다리는 다음 시도도 SCHEDULED 라서 여기에 든다.
- **브라우저 토큰** = 브라우저 로그인으로 받은 토큰. 이름은 `<부모>-web` 이고 `login_parent:` 행이 부모를 적는다(F13).
- **뿌리 토큰** = `login_parent:` 사슬을 따라 올라가서 만나는, 브라우저 토큰이 아닌 토큰. 잡의 권한 출처에는 이 토큰의 이름이 **holder** 로 적힌다(§4.1).
- **훑기** = 거두기나 폐기가 그 holder 가 건 시작 전 출시 잡을 찾아 취소하는 일(§4.5).
- **우편함** = `server_state` 의 `closed_by_cli:<잡 번호>` 행. 훑기가 취소한 잡을 여기에 적어 두면 서버의 janitor 가 읽어 알림을 낸다(§4.5).
- **아스트라** = 오너의 지시로 설계를 함께 논의한 읽기 전용 모델(gpt-6.3-astra · medium). 답은 판정 일곱과 「Security and contract findings」 다섯으로 되어 있다. 이 문서에서 「아스트라 판정 N」은 앞의 것을, 「아스트라 지적 N」은 뒤의 것(§4.12 의 SN)을 가리킨다.
- **`workplan_diff`** = 요청과 다르게 정한 곳을 따로 알리는 보고 칸. 표의 「→ workplan_diff」는 그 차이를 거기에 적는다는 표시다.

## 0. 한 줄

M19 는 클라이언트 토큰에 「저장소 X 의 golive 출시를 걸 수 있다」는 권한(grant)을 저장소 단위로 붙인다. admin 이 아니어도 grant 가 있으면 `POST …/release/golive` 의 `mode=release` 가 admin 과 같은 문을 지난다. 지금 보내는 출시와 예약하는 출시가 모두 그렇다.

- 다른 admin 일은 그대로 admin 만 한다. pause, reload, gc, release-hold, 우선순위, 초안, 업로드, 심사 제출, 드라이버가 그 일이다.
- 권한은 보내기 전에 알 수 있다. `/api/whoami` 의 `release` 와 plan 응답의 `can_release` 가 알려 준다. 거절은 403 `release_grant_required` 이고 다음에 칠 명령을 힌트로 준다.
- 권한을 거두거나 토큰을 폐기하면 그 토큰이 건 시작 전 출시 잡을 같은 DB 트랜잭션에서 취소한다. admin 토큰의 폐기도 같다. 그 토큰에서 나온 브라우저 토큰이 건 잡도 함께 취소한다. 도는 잡은 두고 알린다. 거둔 뒤 75 로 끝난 시도는 다음 시도를 만들지 않는다.
- DB 는 v27 에서 v28 로 오른다. `/api/status` 의 `schema_version` 은 1, 워커 프로토콜은 2 그대로다. 판은 1.1.0 을 추천한다(결정 812).

## 1. 출처와 오너 결정

### 1.1 이슈의 「바라는 것」 넷

이슈가 바란 것을 좁히지 않고 옮기고 이 계획이 정한 것을 나란히 둔다. 이슈의 원문은 핸드오프 폴더의 `issue-402.md` 에 있다.

| # | 이슈가 말한 것 (요지, 원문은 issue-402.md) | 이 계획이 정하는 것 | 결정 |
|---|---|---|---|
| 1 | 클라이언트 토큰에 «이 저장소의 golive 출시를 걸 수 있다» 권한만 따로. 안: `rcm token add NAME --release REPO` · `rcm token grant NAME release --repo REPO` · `rcm token revoke-grant NAME release --repo REPO` · `rcm token list` 에 `release:REPO`. 문은 «admin 이거나 이 저장소의 출시 권한». 저장소 단위. 이 권한은 golive 출시 요청 하나만 연다(pause · reload · gc · release-hold · 우선순위 · 버전 초안 만들기와 지우기는 admin). 이미 있는 토큰에 붙이는 길. 웹 «Schedule go-live» 도 같은 기준 | 그대로 받는다. 명령 모양은 이슈 안 그대로 | 790 · 795 · 796 · 798 · 803 · 809 |
| 2 | 보내기 전에 안다: whoami 에 `"release": [...]`(admin 은 전부), `rcm release golive --plan` 출력과 `--json` 에 `can_release`, 사람 출력 «this token cannot go live: …» 한 줄, `rcm check` token 행에 권한 | 그대로 받는다 | 799 · 800 · 801 · 802 |
| 3 | 거절 문구가 다음 행동: 403 출시 전용 코드(예 `release_grant_required`), CLI 힌트 한 줄(`_GOLIVE_PLAN_FIRST` 처럼). 예시 두 줄(실패 줄 → `hint:` 줄) | 코드 이름은 이슈 예 그대로. 힌트 줄은 집안 모양 `rcm: hint: …`(실패 줄보다 **먼저**, `cli.py:4121-4126` 과 같다) — 이슈 예와 줄 순서 · 접두어가 다르다 → workplan_diff | 798 · 801 |
| 4 | 누가 걸었는지: 출시 잡에 요청자 이름 · 라벨은 이미 남는다. `[[notify]]` 가 예약 · 시작 · 끝을 다른 잡과 구분해 들을 수 있으면 좋겠다. 이미 구분되면 문서 예시 한 줄 | 끝은 이미 구분된다(§3 F30) → 문서 예시. 예약 · 시작 사건은 만들지 않고 지원하지 않는다고 적는다 → workplan_diff | 797 |

### 1.2 「바꾸지 않는 것」

이슈가 바꾸지 말라고 한 여섯은 전부 그대로 둔다. 릴리스 계약(`docs/release-contract.md`) 6절의 규칙이다.

- 승인됐다고 저절로 나가지 않는다. 승인을 기다렸다가 출시하는 길은 만들지 않는다.
- 번호는 사람이 친 숫자만 받는다. `auto` 는 거절한다.
- 같은 build_name 의 성공한 plan 이 있고 낡지 않아야 한다.
- 고른 플랫폼이 모두 승인 상태여야 한다. 두 스토어의 승인 빌드가 다르면 따로 낸다.
- `POST /jobs` 로 보낸 `mode=release` 는 409 `release_route_required` 다. admin 이 보내도 같고 grant 가 있어도 같다.
- 같은 build_name 의 출시가 예약됐거나 도는 중이면 409 `golive_running` 이다.

### 1.3 「수용 조건」 여덟과 시나리오 행

이슈의 수용 조건마다 §7 의 어느 행이 확인하는지 적는다.

| 수용 | 행 |
|---|---|
| 1 권한 없는 client 의 release 403, 출시 전용 코드, 잡 없음 | GL1 |
| 2 A 의 grant 로 A 출시 가능, plan 없음 · 낡음 · 승인 전 · 번호 틀림은 admin 과 같은 409 | GL2 · GL3 · GL5 |
| 3 같은 토큰으로 B 는 403 | GL4 |
| 4 pause · reload · gc · release-hold · 초안 지우기 등은 지금처럼 403 | GL8 |
| 5 거두면 그 뒤 403, 예약 잡 처리를 오너가 정하고 문서에 | GL6 · GL10 · GL11 · GL13 · GL31 · GL34 |
| 6 whoami · plan `--json` 이 사실대로, admin 은 전부 | GL15 · GL16 · GL17 |
| 7 권한 검사 빼는 변이 · 저장소 범위 빼는 변이가 빨강 | GL29 |
| 8 옛 DB 올려도 기존 토큰 종류 · 동작 그대로 | GL20 · GL35 |

### 1.4 「오너가 정할 것」의 처리

이슈의 「오너가 정할 것」은 넷이다. 시나리오 작성자(scenario-author)가 코드를 읽고 질문 셋을 더해 모두 일곱이 됐다. 오너는 2026-12-23 에 「아스트라와 논의해서 필수적인것만 물어보도록 해」라고 지시했다. 그래서 일곱 가운데 둘만 오너에게 물었고 다섯은 아스트라와 논의해 원칙으로 먼저 정했다. 먼저 정한 다섯은 §11 에 「추천 — 아스트라와 논의해 선 조치, 오너 사후 확인」으로 적었다.

| # | 질문 | 어디서 왔나 | 처리 | 결정 |
|---|---|---|---|---|
| ① | 권한을 토큰 종류(`kind = release`)로 둘지, 종류와 별개인 권한 목록으로 둘지 | 이슈 | 먼저 정함: 저장소 단위 권한 목록 | 790 |
| ② | 브라우저 로그인 토큰에도 권한을 줄 수 있게 할지 | 이슈 | 오너에게 물음(A) | 791 |
| ③ | 권한을 거둘 때 이미 예약된 출시 잡 | 이슈 | 먼저 정함: 시작 전 출시 잡은 취소하고 도는 잡은 두고 알림 | 792 |
| ④ | 예약(`--at`, `--in`)까지 허용할지 | 이슈 | 먼저 정함: 허용 | 793 |
| ⑤ | 토큰 전체를 폐기할 때 그 토큰이 건 시작 전 출시 잡 | 시나리오 작성자 | grant 를 받은 client 토큰의 폐기는 먼저 정했고 admin 토큰의 폐기는 오너에게 물음(B) | 794 |
| ⑥ | grant 의 가장자리 | 시나리오 작성자 | 먼저 정함 | 795 |
| ⑦ | `[[notify]]` 의 예약 · 시작 사건 | 시나리오 작성자 | 먼저 정함: 새 사건 없음 | 797 |

오너에게 물은 둘과 답은 아래와 같다. 질문, 선택지, 답은 글자 그대로다.

- **A. 브라우저 로그인 토큰.** 질문은 「출시 권한을 받은 토큰(예: 다른 컴퓨터의 클라이언트 토큰)으로 로그인한 브라우저도 그 권한을 자동으로 따라가게 할까요? 브라우저 로그인 토큰은 지금도 부모 토큰이 admin 인지를 따라갑니다.」였다. 선택지는 「부모를 따른다 (Recommended)」, 「브라우저에는 따로 준다」, 「브라우저는 admin 만」이었다. 오너의 답은 「부모를 따른다 (Recommended)」이고 추천과 같다. 결정 791 은 확정 2026-12-23 이다.
- **B. admin 토큰 폐기와 예약된 출시.** 질문은 「admin 토큰을 폐기(rcm token revoke)할 때, 그 토큰이 예약해 둔 아직 시작 안 한 출시 잡도 취소할까요? 지금은 어떤 토큰을 폐기해도 예약된 출시가 시각이 되면 그대로 나갑니다. 출시 권한을 받은 클라이언트 토큰을 폐기하면 취소하는 것까지는 원칙(되돌릴 수 없는 일은 조심하는 쪽)으로 정했습니다.」였다. 선택지는 「admin 도 취소한다 (Recommended)」와 「admin 은 지금대로 둔다」였다. 오너의 답은 「admin 도 취소한다 (Recommended)」이고 추천과 같다. 결정 794 는 확정 2026-12-23 이다.

남은 ⛔ 는 없다. 레인(결정 813)은 2026-12-23 에 오너가 확인했다. 메인 세션이 PR 셋의 분할, 이슈 밖에서 더한 셋(결정 796 · 808 · 810), 판 번호 1.1.0(결정 812), 세 PR 모두 full 레인을 보고했고 오너가 「그렇게해」 라고 답했다.

### 1.5 이 계획이 하지 않는 것

- 드라이버 라우트(`start` · `confirm` · `abort` · `retry`), `review mode=submit`, `upload mode=upload`, 버전 초안 쓰기는 지금처럼 admin 만 한다(`server.py:2383-2386`, `:2466-2468`, `:2631-2633`, 라우트 `:8070-8077`). 이 권한은 golive `mode=release` 만 연다.
- `[[notify]]` 에 예약 · 시작 사건을 더하지 않는다(결정 797).
- `rcm-ci-connect` 감시기의 `rcm token` 행은 바꾸지 않는다(`src/remote_ci_monitor/skills/rcm-ci-connect/templates/rcm_ci_watch.py:1317-1341`). 그 행은 admin 토큰만 경고한다(§12.1).
- 설정 변경(저장소 url 이나 역할의 변경, `rcm reload`)은 이미 건 시작 전 출시 잡을 훑지 않는다(§9, §7 의 Excluded 셋째 줄).
- 운영 데이터는 읽지 않았다. 필요한 운영 숫자가 없다.

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 레포) | PR A · B · C(§5). `PLAN.md` 는 명세 PR 이 머리의 v2.24 한 줄만 고치고 그 일은 메인 세션이 한다. API 표의 `/api/whoami` 행(`PLAN.md:272`)과 보안 절의 토큰 문장(`PLAN.md:253`)은 PR A 가 고친다 |
| 하류 프로젝트 | 자기 출시 스킬이 plan `--json` 의 `can_release` 를 먼저 읽게 고친다. 그 레포의 일이고 이 계획은 템플릿과 문서의 예만 준다 |
| 오너 | 레인을 확인했다(결정 813, 2026-12-23). 배포한 뒤 빌드 머신에서 `rcm token grant <다른 컴퓨터 토큰> release --repo <repo>` 를 한 번 돌린다. 서비스 venv 의 rcm 으로 돌리고 `--config` 는 하위 명령 앞에 둔다. 그 밖에 사람 손은 들지 않는다. 다른 컴퓨터의 `client.toml` 은 그대로다 |

이 명세는 M5s 명세의 한 문장을 넓힌다. 그 문장이 적힌 곳은 `docs/m5s-workplan.md:130`(「릴리스 경로의 되돌릴 수 없는 모드는 admin 토큰」)과 `:209`(「admin 이 아니면 403 `admin_required`」)다. 조용히 뒤집지 않고 결정 790 · 798 로 적는다. 얼린 M5s 명세는 고치지 않는다.

## 3. 실측과 코드 제약

기준 커밋은 `fea2d63b` 다. 이 판을 쓰면서 운영 데이터는 읽지 않았고 시험도 돌리지 않았다. 이 단계는 코드를 쓰지 않는다. 오른쪽 칸은 그 사실이 설계에 미치는 것이다. 본문은 「F4」처럼 번호로 가리킨다.

### 출시 문과 그 앞뒤

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F1 | `release_golive` 는 `server.py:2490-2552` 다. 검사 순서는 이렇다. 본문이 dict 인가(400) → `_release_gate`(프로파일이 없으면 404 `:1956-1965`, 409 `setup_incomplete` `:2138-2151`) → `_role_preset`(409 `role_not_configured` · `unsafe_preset` `:2153-2176`) → `_version_for_body` · build_name · ref · mode · platform(400) → schedule 모음 `:2514-2516` → plan 모드이면 시각의 400 검사 뒤에 제출 `:2517-2526` → 문 `:2527-2528` → `_check_golive_plan` `:2529-2533`(409 표 `:2555-2626`) → `_golive_lock` 안에서 `golive_running` `:2534-2549` → `_release_submit` `:2550-2552`. 문의 코드는 `if not token.admin: raise ApiError(403, "going live needs an admin token", code="admin_required")` 다 | 새 문은 같은 곳에 둔다. 그래서 권한 없는 토큰은 plan 상태(409)를 알 수 없다(GL1). 400 · 404 · `setup_incomplete` 는 지금도 문 앞이라 그대로 둔다. admin 이 아닌 토큰도 오늘 그 답을 받는다 |
| F2 | 라우트 `server.py:8058-8068` 은 `require_client_token` 뒤에 `release_golive` 를 부른다. `require_client_token` 은 Bearer 만 받고 워커 토큰을 403 `worker tokens cannot use the client API` 로 거절한다(`:1885-1890`). Basic 은 쓰기에 없다(`:1858-1861`) | 워커 토큰은 문 이전에 막힌다(GL9) |
| F3 | 같은 `admin_required` 를 내는 곳이 더 있다. review `mode=submit` `server.py:2382-2386`, upload `mode=upload` `:2466-2468`, 버전 초안 `_need_admin` `:2630-2633`(라우트 `:8080-8100`), 드라이버 `:8070-8077`(`require_admin`, 문구 `admin token required`)이다 | 이번에 건드리지 않는다. 이슈 요청 1 이 「golive 출시 요청 하나만」이라고 범위를 정했다 |
| F4 | `_release_submit`(`server.py:2248-2284`)은 `requester_label = f"store:{token.name}"`(`:2269`)로 `submit(…, via_release_route=True)` 를 부른다. 응답은 지금 보내면 202, 예약이면 201(`not_before` · `start_deadline` · `timezone`)이다 | 요청자 이름과 라벨은 이미 남는다(이슈 요청 4) |
| F5 | `POST /jobs` 를 막는 `_refuse_golive_release` 는 `server.py:5264-5283` 이다. 누가 보내든 409 `release_route_required` 다 | 그대로 둔다 |
| F6 | `_role_preset`(`server.py:2153-2176`)은 프로파일이 적은 이름으로 프리셋을 찾을 뿐 `preset.repo == repo.name` 을 보지 않는다. git_ref 제출은 `self.config.repo(preset.repo)`(`server.py:6062`)로 프리셋의 저장소를 쓴다. 설정 검증(`config.py:1823-1841` 등)도 역할 프리셋의 `repo` 를 보지 않는다. 아스트라 지적 3 이 말한 대로다 | A 의 grant 가 프로파일 A 의 golive 역할이 가리키는 B 의 프리셋을 돌릴 수 있다. 결정 808 이 막는다 |
| F7 | golive 역할은 선택이다. `RELEASE_REQUIRED_ROLES = ("plan", "upload", "review")`(`config.py:249-250`)이고 역할 목록은 `:248` 이다. 아스트라 지적 3 의 둘째 문장이 말한 대로다 | grant 대상은 「프로파일에 golive 역할이 있다」(`RepoConfig.release.preset_for("golive")`, `config.py:321`)로 검증해야 한다. 「릴리스 프로파일이 있다」로는 모자란다 |

### 토큰 저장

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F8 | `DB_VERSION = 27` 이다(`store.py:102`). `tokens` DDL 은 `store.py:389-400` 이고 열은 name(PK), sha256(UNIQUE), admin, created_at, revoked_at, kind, pool, pair_id, paired_host, paired_addr 다. `tokens_pair_id` 는 `:401` 에 있다. `_TOKEN_COLS` 는 `:1080-1082`, `TokenInfo` 는 `:1085-1099` 다(frozen dataclass, `sha256` 은 compare 와 repr 에서 빠진다). 종류는 client · admin · worker 셋이고 권한 목록은 없다 | 권한을 담을 표를 v28 이 새로 만든다(§4.1) |
| F9 | `_MIGRATIONS` 는 `store.py:588-808` 이고 27 이 마지막이다(`:801-807`). `migrate`(`:1552-1595`)는 `1 ≤ version < DB_VERSION` 이면 먼저 `backup/rcm.sqlite3.v<old>.bak` 를 만든다(`:1560-1561`, `_backup_before_migration` `:1597-`). 그다음 번호마다 BEGIN IMMEDIATE 를 열고 `_already_added` 로 이미 있는 열을 건너뛰고(`:1585-1586`, `:1180-1193`) `user_version` 을 갱신한다. 새 DB 는 `_SCHEMA_V1` 를 한 번에 만든다(`:1564-1579`). 옛 빌드가 새 DB 를 열면 `StoreError(newer_database_message(...))` 다(`:1594-1595`). 그 문장은 `:912-931` 에 있고 backup 의 가장 높은 파일을 가리킨다 | v28 은 `_MIGRATIONS[28]` 에 CREATE TABLE IF NOT EXISTS 와 ALTER ADD COLUMN 을 넣고 `_SCHEMA_V1` 에 같은 것을 넣는다. 둘 다 멱등이다 |
| F10 | 토큰을 읽는 함수는 `add_token` `store.py:5066-5086`, `verify_token` `:5103-5116`, `_token_is` `:5118-5129`, `token_is_current` `:5131-5138`, `_parent_alive` `:5140-5163`, `list_tokens` `:5175-5177`, `token_row` `:5179-5183` 이다. `verify_token` 은 폐기되지 않은 행 전부를 compare_digest 로 견주고 브라우저 토큰이면 `_parent_alive` 를 본다. `_parent_alive` 는 `login_parent:<name>` 행의 `{name, sha256}` 를 깊이 `LOGIN_PARENT_DEPTH = 8`(`:113`)까지 따라간다. 짝지은 토큰은 브라우저 토큰이 아니다(`:5149-5153`) | 실효 권한 판정(§4.2)이 `_token_is` 와 `_parent_alive` 를 쓴다 |
| F11 | `revoke_token`(`store.py:5254-5258`)은 `revoked_at` 만 적고 잡은 건드리지 않는다. 부르는 곳은 CLI `cli.py:6511-6515`, 기기 삭제 `store.py:7011-7014`(client, 같은 트랜잭션)와 `:7066`, 드라이버 토큰 `release_driver.py:328` 이다. 행을 지우는 `delete_token_row` 는 `store.py:7199-7201` 이다(교체의 자기 토큰). `add_paired_token(replace=True)`(`store.py:5232-5240`)은 폐기 여부와 무관하게 같은 이름 · 같은 kind 행의 sha256 · created_at 을 바꾸고 `revoked_at=NULL` 로 둔다. 아스트라 판정 6 이 말한 대로다. 브라우저 토큰을 다시 내는 `add_browser_token`(`store.py:5462-5466`)도 같은 이름 행을 UPDATE 로 되살린다 | 이름에 묶인 grant 는 폐기 · replace · 행 삭제에서 지워야 한다(결정 795). 브라우저 토큰 행에는 grant 가 없다(결정 791 · 814) |
| F12 | 이름은 폐기 뒤에도 행이 점유한다(`TokenNameTaken`, `store.py:1102-1103`). 같은 이름에 새 비밀이 드는 길은 F11 의 `add_paired_token(replace=True)` 와 `add_browser_token` 둘뿐이다 | 잡의 권한 출처는 holder 를 이름으로 적는다. 이름으로 충분하다(결정 804, §4.1) |
| F13 | 브라우저 로그인 토큰은 `login_ticket_issue`(`server.py:1900-1920`)가 낸다. 부모가 admin 이면 admin, 아니면 client 다. 부모가 워커여도 client 다. 이름은 `<부모>-web` 이고 `parent_sha = asker.sha256` 이다. 교환은 `redeem_login_ticket`(`store.py:5359-5400`)과 `add_browser_token`(`:5419-5482`)이 하고 `login_parent:` 행에 부모 이름과 sha 를 적는다. 워커는 `POST /worker/login-ticket` 으로 client 표를 청한다(`PLAN.md:305`) | 「부모를 따른다」(결정 791)는 요청마다 `login_parent:` 사슬의 뿌리 토큰(브라우저 토큰이 아닌 토큰)의 grant 를 본다는 뜻이다. `-web` 접미사는 보지 않는다(아스트라 판정 2). 워커가 뿌리면 grant 가 없다. 워커에는 grant 를 줄 수 없다 |

### 잡 · 취소 · 반복

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F14 | `request_cancel`(`store.py:4446-4491`)은 UPLOADING · QUEUED · SCHEDULED 잡을 즉시 `cancelled` 로 바꾸고 `cancelled_by` 와 요약 `cancelled_before_start` 를 적는다. RUNNING 잡은 `cancelling` 으로 바꾼다. 서버의 `_cancel_job`(`server.py:6666-6684`)이 그 뒤 `_publish_job` 과 `wake` 를 부른다. 취소 권한은 `server.py:6648-6664` 에 있고 admin · 요청자 · 합류자가 취소할 수 있다 | grant 토큰은 자기 출시 잡을 지금도 취소할 수 있다 |
| F15 | 반복 사슬의 다음 시도는 `finish(state=RETRIED)` 안(`store.py:4626-4645`)에서 같은 트랜잭션의 `_next_attempt_tx`(`:4733-4795`)가 만든다. 새 시도는 `scheduled` 이고 `not_before = now + interval` 이다. `requester_name` 과 `requester_label` 은 `_CARRIED_COLUMNS`(`:4704-4731`, `:4710-4711`)로 넘어간다. 시나리오 작성자의 「표가 정하지 않은 것」 5 는 이 코드로 답이 났다(RESOLVED). `retried` 는 RUNNING 에서만 된다(`:4626-4627`) | 지금 코드는 다음 시도를 만들 때 권한을 보지 않는다. 그래서 거둔 뒤에 도는 잡이 75 로 끝나면 다음 시도가 새로 생긴다. 아스트라 판정 3 이 말한 대로다. 결정 805 · 810 이 막는다 |
| F16 | claim 은 BEGIN IMMEDIATE 안에서 한다(`store.py:4145-4146`). 정지 확인도 같은 트랜잭션이다. 잡 생성 `_create_job_tx`(`store.py:3051-`)는 `:3113` 의 BEGIN IMMEDIATE 뒤에 `_refuse_if_handing_over(conn)`(`:3115`)을 부른다. HTTP 문을 지나지 않는 길도 막는 「스토어 관문」의 선례다. `TargetGone` 은 `:3118-3120`, 예약 중복 `ScheduleExists` 는 `:3125-3138` 이다 | 거두기(삭제와 취소)를 쓰기 트랜잭션 하나로 하면 거두기와 claim 이 SQLite 쓰기 잠금 때문에 하나씩 차례로 실행된다. claim 이 먼저면 잡은 RUNNING 이고 거두기는 그 잡을 두고 알린다. 거두기가 먼저면 잡이 `cancelled` 라서 claim 이 집지 못한다. 생성은 같은 트랜잭션 안에서 권한을 다시 확인해야 한다(F17) |
| F17 | `_golive_lock`(`server.py:759`, `:2534`)은 서버 프로세스 안의 잠금이다. `rcm token` 은 DB 를 직접 여는 별도 프로세스다(`cli.py:6449-6521`, `Store(cfg.data_dir / "rcm.sqlite3")` `:6463`) | 문 통과(`:2527`)와 잡 삽입(`:3113`) 사이에 CLI 가 grant 를 지우고 훑기를 끝내면 그 잡은 이미 거둔 권한으로 만들어진다. 아스트라 지적 1 이 말한 대로다. 결정 805 가 막는다 |
| F18 | 예약과 승격은 `tick_schedule`(`server.py:1107-1118`)이 맡는다. janitor 루프(`server.py:1062`, `JANITOR_SECONDS = 5.0` `:328`) 안의 `:1082-1085` 에서 돈다. `expire_overdue` 와 `promote_due` 는 `store.py:4874-4878` 이다 | 우편함(결정 806)을 이 janitor 루프가 읽는다 |
| F19 | `golive_live` 는 `release_state.py:161-183`, `GOLIVE_LIVE_STATES = ACTIVE_STATES \| SCHEDULED_STATES` 는 `:73`, `GOLIVE_RELEASE_MODE = "release"` 는 `:74` 다. 출시 잡인지는 프리셋 이름(설정의 golive 역할)과 `inputs.mode` 로만 안다. store 는 설정을 모른다 | 잡 행에 권한 출처를 적어야 store 혼자 판정할 수 있다(결정 804). 어느 저장소인지, 누구의 권한인지, admin 인지 grant 인지를 적는다 |

### 다른 프로세스가 바꾼 잡 상태를 서버가 아는가

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F20 | `job_finished` 를 버스에 내는 것은 `_publish_job`(`server.py:1742-1769`)뿐이다. 그 사건이 SSE, notify, `_version_job_finished` 로 간다. 상태 스냅샷은 `SNAPSHOT_MAX_AGE_SECONDS = 0.2`(`server.py:470`, `_snapshot` `:4456-4477`) 뒤에 DB 에서 다시 읽는다. `rcm wait` 는 SSE 가 조용해도 `SSE_TICK_SECONDS = 5.0`(`client.py:66`)마다 다시 조회한다(`wait_for_job` `client.py:2620-2724`). Notifier 는 버스 사건, 시작 스캔, lag/reset 재스캔만 본다(`notify.py:375-387`, `:399-431`) | CLI 가 DB 에서 직접 취소하면 큐 화면과 `rcm wait` 에는 그 취소가 반영된다. 그러나 `[[notify]]` 와 SSE 의 `job_finished` 는 서버가 다시 뜰 때까지 나가지 않는다. 아스트라 지적 2 의 둘째 문장이 말한 대로다. 결정 806 이 막는다 |

### whoami 와 읽는 곳

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F21 | `/api/whoami`(`server.py:7622-7626`)는 `_require_read_token()` 뒤에 `{"name", "admin", "kind"}` 를 돌려준다. 읽는 곳은 다섯 갈래다. CLI 는 `rcm check` 의 token 행 `cli.py:5442-5451`(`name` 에 `" (admin)"` 을 붙인다)과 `cli.py:1202`, `:3214`, `:6253`, `become.py:1419`, `install.py:2102-2106`, `:2224` 에서 읽고 이름과 admin 만 쓴다. doctor 는 `Shape` `doctor.py:1370-1389`, whoami 모양 `:1466`(`name` 은 str, `kind` 는 필수, `admin` 은 bool), `parse_whoami` `:1721-1724` 로 읽고 부르는 곳은 `:2746`, `:3148`, `:3390` 이다. 타입이 틀린 칸이 있으면 답 전체를 알아볼 수 없는 답으로 둔다(Shape docstring). 웹은 `verifyToken` `web/app.js:6347-6381` 이 읽고 `state.admin = me.admin === true` 로 둔다(`:6363`). 워커는 Python 원격 워커 `remote_worker.py:2450-2468`(`name`)과 Rust `rust/rcmw/src/client.rs:496-497`(`Value` 로 읽는다) · `worker.rs:3032-3044`(`name`)가 읽는다. 스킬은 `rcm-ci-connect` 감시기 `rcm_ci_watch.py:1285-1341` 이 읽는다 | `release` 키를 더해도 읽는 쪽은 모르는 키를 무시한다. 다만 실서버의 답을 dict 째로 잠근 시험이 깨진다(F22) |
| F22 | whoami 키 집합을 실서버로 잠근 시험은 아홉 곳이다. `tests/test_client.py:181`, `tests/test_here_route_m12.py:171`, `:316`, `:318`, `tests/test_login_link_m8.py:98`, `:147`, `tests/test_pairing_server.py:1703`, `tests/test_server.py:188`, `tests/test_server_m3.py:378` 이다. 가짜 서버 route 로 답을 넣는 시험(`tests/test_doctor_cli.py:137` 등)은 그대로 통한다 | PR A 가 이 아홉 곳을 새 키에 맞게 고친다. 시험을 약하게 하는 것이 아니라 계약을 따라가는 일이다 |

### CLI

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F23 | `rcm token` 은 `cmd_token`(`cli.py:6449-6521`)이다. `--config` 와 `--data-dir` 는 서브커맨드 앞에 온다(`server_opts(token)` `cli.py:7924-7925`, `AGENTS.md:156`). `cfg.data_dir` 의 DB 를 직접 열고 열면서 마이그레이션하기 때문이다(`:6463`). 교체 중에는 거절한다(`:6456-6476`, `token_refusal`). `add` 는 `:6479-6493` 이고 `--admin` 과 `--worker` 를 같이 주면 2 다. `list` 는 `:6494-6510` 이다. 앞 네 열의 자리와 문구는 고정이고(PI27) `pool` 과 `paired from` 이 뒤에 온다. 부모가 죽은 브라우저 토큰은 `parent-gone` 으로 보인다. `revoke` 는 `:6511-6515` 이고 없는 토큰이면 2 다. 오류는 한 줄을 찍고 종료 2 로 끝난다(`:6516-6518`, `database is locked` 포함). 서브파서는 `:7926-7940` 이다 | 새 서브커맨드도 같은 함수 안에 둔다. 그래서 교체 중 거절, 잠금 처리, `--config` 위치를 그대로 받는다 |
| F24 | `tools/guard_production.py:171`, `:175` 는 `token` 을 어떤 하위 명령이든 DB 를 여는 명령으로 본다 | 새 `grant` · `revoke-grant` 도 운영 DB 보호를 그대로 받는다. 운영에서는 서비스 venv 의 rcm 으로 돌린다 |
| F25 | `_release_golive` 는 `cli.py:4068-4138` 이다. `--plan` 이면 POST 한 뒤 `_role_wait` 로 기다린다. `--json` 출력은 `{"job_id", "state", "plan"}` 이고(`:4087-4091`) 사람 출력은 `_golive_plan_lines`(`:4037-4065`)가 만든다. `next:` 줄은 `:4059-4064` 다. 출시 요청이 실패했을 때 코드가 plan-first 코드면 `_err("hint: …")` 를 부른다(`:4120-4126`). `_err` 는 `rcm: ` 을 붙여 stderr 에 찍는다(`cli.py:192-193`). 실패 줄은 그 뒤에 `cmd_release` 가 `_client_fail` 로 찍는다(`:4229-4230`, `:747-763`). 상태가 있으면 `_usage` 로 가서 종료 2 다 | 그래서 힌트가 실패 줄보다 먼저 찍힌다. 새 힌트도 이 모양을 따른다(결정 801) |
| F26 | `rcm check --json` 은 `_print_check_json`(`cli.py:5316-5331`)이 찍는다. `check_version` 은 1 이고 키는 더하기만 한다. token 행의 detail 은 글자다 | token 행의 글자에 권한을 더한다(결정 802) |

### 웹

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F27 | `goliveModel` 은 `web/app.js:4015-4101` 이다. 영역 열기(`canOpen`)는 admin 을 보지 않는다(`:4026-4031`). 보내기 이유의 첫 줄은 `if (!c.admin) why = T(lang, "golive.why.admin")` 다(`:4083`). ctx 는 `goliveCtx`(`:8705-8709`)가 만들고 `admin: state.admin` 을 담는다. 영역을 열면 `goliveOpen`(`:8767-8779`)이 plan 잡을 보낸다. 보내기는 `goliveGo`(`:8780-8793`)다. 403 이면 `tokenRejectedFor(res)`(`:8788`)를 부르고 `tokenRejected`(`:6313-6319`)가 `localStorage` 의 토큰을 지운다. 아스트라 지적 4 와 시나리오 작성자의 함정 1 이 말한 대로다. 예약 취소 `goliveCancel`(`:8802-8810`)은 토큰을 지우지 않는다. 다른 store 쓰기도 403 에 토큰을 지운다(`:8995`, `:9843` 등) | 이번에는 golive 만 고친다(결정 809) |
| F28 | `golive.why.admin` 은 en 이 `web/i18n.js:1822` 의 「Needs an admin token.」, ko 가 `:3544` 의 「admin 토큰이 있어야 합니다.」다. 요약 코드의 i18n 짝은 `tests/web/i18n.test.js:176-179` 와 `tests/test_outcome.py` 가 잠근다 | 새 요약 코드는 두 언어 키가 있어야 한다 |
| F29 | 기기 목록과 근처 기기 화면은 이번 범위 밖이다 | — |

### 알림

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F30 | `[[notify]]` 의 env 는 `core/notify.py:172-241` 에 있다. `RCM_PRESET`, `RCM_REQUESTER`, `RCM_STATE`, `RCM_EVENT`, `RCM_INPUTS` 가 실린다. `RCM_REQUESTER` 는 라벨이고 출시 잡에서는 `store:<토큰>` 이다(F4). `RCM_INPUTS` 는 입력 JSON 이고 64 KiB 까지는 통째로 싣는다(`:20-22`). 사건은 `job_finished` 와 `irreversible_hold` 둘이다(`core/notify.py:27-30`). `on` 은 종료 상태와 `irreversible_hold` 만 받고 그 밖은 설정 오류다(`config.py:925-934`). 기본은 `NOTIFY_DEFAULT_STATES = TERMINAL_STATES - {RETRIED}`(`core/model.py:52`)다. 규칙 키는 `config.py:911` 에 있다 | 끝 알림은 `presets = [<golive 프리셋>]` 과 `RCM_INPUTS` 의 `mode == "release"` 로 이미 가를 수 있다. 예약 · 시작 사건은 없다 |

### 변이 · 시험 · 문서

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F31 | `scripts/mutcheck.py:2683-2691` 에 변이 `m5s-golive-release-without-admin` 이 있다. 앵커는 `'        if not token.admin:\n            raise ApiError(403, "going live'` 이고 빨개지는 시험은 `tests/test_release_golive.py::test_release_needs_an_admin_token`(`:189-192`)이다. 머리 주석은 `:154-156` 이다 | 새 문은 이 앵커를 지운다. PR A 가 이 변이를 새 앵커로 고치고(이름은 그대로 둔다) 새 변이를 더한다 |
| F32 | 문구가 바뀌어 깨질 기존 시험은 `tests/test_release_golive.py:191`(`(403, "admin_required")`)과 `tests/test_cli_release_golive.py:177-194`(`"admin token" in err`)다. review · upload 의 `admin_required` 시험인 `tests/test_server_release_routes.py:551`, `:667`, `tests/test_server_release_versions.py:399`, `:609`, `:752`, `:1261` 은 그대로 남아야 한다 | 그 동작이 남는지는 GL8 이 확인한다 |
| F33 | 문서에서 admin 을 말하는 문장은 `docs/release-contract.md:439`(6절, «Schedule go-live» area (`golive`, `mode = release`, admin token)), `docs/configuration.md:606`(`admin_required` 목록), `:643`(`release` (admin)), `docs/commands.md:39`(«(admin)»), `:59`(`rcm token` 행)다. 문서 잠금 시험 `tests/test_docs_m5s.py:388`, `:462`, `:514` 는 6절의 첫 두 문장만 잠근다 | 잠긴 두 문장은 바뀌지 않는다. 나머지 문장은 §4.11 이 고친다 |
| F34 | `src/remote_ci_monitor/skills/rcm-store-connect/SKILL.md:56`, `:395-408`, `:450-458` 에는 golive plan 을 프로젝트 쪽에서 읽는 예가 없다. `can_release` 를 읽을 곳이 템플릿에 없다. `skills/rcm-store-connect/templates/` 의 파일(`release_golive.sh` 등)은 잡 스크립트이고 세션 스킬이 아니다 | 「plan 의 `can_release` 를 읽는 예」는 SKILL.md 에 한 절로 둔다(§4.11) |
| F35 | 교체(M9)에서는 `handover.py:1319` 가 `db_version` 을 실어 보내고 `:1068` 이 사본을 `DB_VERSION` 으로 검증한다 | grant 표는 DB 와 함께 옮겨 간다. 양쪽이 같은 판이어야 하는 기존 계약 그대로다 |
| F36 | 기록 검색(edge-scope)을 했다. `git log --grep="database is locked"` 는 1dea3ce3 · 2d9f8c7c · 64b4f81d 를 찾는다. `docs/acceptance/reports/2026-09-13-m5l-verify-l5.md:21` 의 L5.8 이 `rcm token add` 를 다른 프로세스의 쓰기 잠금 아래에서 돌려 `rcm: database is locked` 와 종료 2 를 확인했다. `LOGIN_PARENT_DEPTH` 와 「캐시된 app.js 와 되돌린 서버」는 git log 와 CHANGELOG 에서 0건이다 | 쓰기 잠금은 한 번 다룬 일이라 「흔함」으로 보고 행(GL22)에 넣는다 |
| F37 | 새로 쓸 이름을 grep 으로 확인했고 모두 0건이다. `token_grants` · `release_auth` · `release_grant_required` · `can_release` · `revoke-grant` · `ReleaseRightGone` · `release_right_withdrawn` · `closed_by_cli:` · `golive.why.grant` · `grant_release` · `revoke_release_grant` · `withdraw_release_rights` · `backfill_release_auth` 다. `release_grants` 는 `tests/test_ci_release_workflow.py:119` 의 함수 이름 `test_tag_release_grants_contents_…` 안에만 있고 다른 식별자다 | — |
| F38 | 운영 숫자는 쓰지 않는다. 필요한 측정값이 없다(—) | — |

## 4. 설계

### 4.1 권한의 모양과 저장 (결정 790 · 795 · 796 · 804)

권한은 v28 의 새 표에 담는다.

```
token_grants(token_name TEXT NOT NULL, grant_kind TEXT NOT NULL, repo TEXT NOT NULL, repo_url_sha256 TEXT NOT NULL,
  granted_at REAL NOT NULL, PRIMARY KEY (token_name, grant_kind, repo))
```

`grant_kind` 는 지금 `release` 하나다.

`repo_url_sha256` 는 grant 할 때 설정의 `[[repos]].url` 원문을 sha256 으로 해시한 값이다. url 원문은 남기지 않는다. 자격이 섞여 있을 수 있기 때문이고 `_redact_url`(`server.py:2000`)이 있다는 것이 그 근거다. 요청 때 지금 설정의 url 해시와 다르면 grant 는 없는 것으로 본다. 모르면 거절하는 닫힌 쪽이다. 결정 796 이 이 안을 채택했다. 드는 값은 표 열 하나와 비교 한 번이다. 그 값으로 허점 하나가 막힌다. 같은 저장소 이름을 다른 프로젝트가 다시 쓸 때 옛 grant 가 새 프로젝트의 출시를 여는 허점이고 그 결과는 되돌릴 수 없다. 대가도 있다. url 글자만 바꿔도(https 에서 ssh 로) 다시 grant 해야 한다. 그때 `rcm token list` 가 `(url changed)` 로 보여 준다. 버린 안은 둘이다. 저장소 이름만 적는 안은 허점이 남는다. url 원문을 저장하는 안은 자격이 드러난다.

잡 행에는 권한 출처를 적는다. v28 의 `jobs.release_auth TEXT` 열이고 값은 JSON 이다.

```
{"repo": "<이름>", "url_sha256": "<해시>", "via": "grant"|"admin", "holder": "<뿌리 토큰 이름>"}
```

golive `mode=release` 잡에만 쓰고 나머지 잡은 NULL 이다. `_CARRIED_COLUMNS` 에 넣어 다음 시도로 넘긴다. 결정 804 는 아스트라 지적 2(권한 출처 기록)를 부분 채택했다. 채택한 것은 저장소, 출처, 뿌리 토큰이다. 이 셋이 있으면 거두기 훑기와 재시도 판정이 설정 없이 store 안에서 끝난다(F19). 채택하지 않은 것은 토큰 비밀 해시와 grant 세대 번호다. 이름은 행이 영영 점유한다(F12). 같은 이름에 새 비밀이 드는 길은 둘뿐인데 replace 는 grant 를 지우고(결정 795) 브라우저 토큰 다시 내기는 부모를 따른다(결정 791). 그래서 이름으로 충분하다. 거둔 뒤 다시 준 grant 는 그때의 오너 뜻이므로 그 뒤의 재시도를 막지 않는다.

필터는 Python 에서 한다. 코드에 `json_extract` 를 쓰는 곳이 0건이라서 JSON1 가정을 새로 들이지 않는다.

결정 790 이 버린 안은 토큰 종류 `kind = release` 다. 종류로 두면 이미 있는 토큰에 붙일 수 없어서 다른 컴퓨터의 `client.toml` 을 바꿔야 한다. 저장소 범위도 따로 둬야 한다. 권한이 늘 때마다 종류가 는다(이슈 「오너가 정할 것」 1). 아스트라 판정 1 과 같다.

### 4.2 실효 권한 판정 (결정 790 · 791 · 794 · 796)

store 함수 하나가 판정한다. 이름은 `release_right` 를 추천한다. 입력은 요청 토큰 이름, 인증한 sha256(있으면), 저장소 이름, 지금 url 해시다. 판정은 아래 순서로 한다.

1. 토큰 행이 폐기되지 않았고 `_parent_alive` 가 참이어야 한다. sha256 을 주면 그 비밀 그대로인지도 본다(`_token_is`, `store.py:5118-5129`).
2. 뿌리를 찾는다. 뿌리는 `login_parent:` 사슬을 `LOGIN_PARENT_DEPTH` 까지 따라가서 만나는, 브라우저 토큰이 아닌 토큰이다. 짝지은 토큰은 뿌리다(`:5149-5153`). 깊이를 넘거나 표시를 읽을 수 없으면 권한 없음이다.
3. 요청 토큰의 kind 가 admin 이면 `via=admin` 이고 참이다. admin 브라우저 토큰도 admin 이다(F13).
4. admin 이 아니면 `token_grants(뿌리, 'release', repo)` 행이 있고 `repo_url_sha256` 가 지금 해시와 같을 때 `via=grant` 이고 참이다.
5. 그 밖은 거짓이다. worker 가 뿌리면 grant 가 없으므로 거짓이다.

결정 791 은 오너가 2026-12-23 에 「부모를 따른다 (Recommended)」로 확정했다. 브라우저 토큰은 자기 grant 를 갖지 않고 요청마다 뿌리의 grant 를 따른다. 결정 814 는 791 의 귀결이다. `rcm token grant` 를 브라우저 토큰(`login_parent:` 표시가 있는 행)에 주면 거절한다. 종료 2 이고 부모 이름을 말한다.

### 4.3 출시 문 (결정 798 · 808 · 793)

- **새 문.** `server.py:2527-2528` 에서 `release_right(...)` 가 거짓이면 403 이다. `code="release_grant_required"` 이고 문구는 `this token (<이름>) cannot go live for <repo>` 다. 본문에 `repo` 와 `token` 을 싣는다. `token` 은 요청자 자기 이름이고 비밀이 아니다. admin 은 오늘처럼 통과한다.
- **역할 프리셋의 저장소 확인.** 새 문 바로 앞에 둔다. mode=release 에서만 하고 모든 토큰에 건다. `preset.repo != repo.name` 이면 409 `role_not_configured` 다. 기존 코드이고 `role: golive` 를 싣는다. 문구는 「profile.presets.golive names a preset of another repository」 꼴이다. 결정 808 이고 아스트라 지적 3 을 채택했다. admin 에게도 거는 까닭은 이렇다. 잘못 적은 프로파일 때문에 다른 저장소의 출시 스크립트가 도는 것은 누가 걸어도 같은 사고다. 이미 그렇게 적힌 설정에서는 오늘 되던 admin 출시가 409 가 된다. 이 차이는 `workplan_diff` 로 알린다(not in spec). 버린 안은 둘이다. grant 토큰에만 검사하는 안은 같은 사고를 admin 에게 남긴다. 새 코드를 만드는 안은 이름만 는다.
- **plan 과 예약.** plan 모드는 지금처럼 어떤 클라이언트 토큰으로든 부를 수 있고 문이 없다. 예약(`start_at` · `start_in_seconds`)은 admin 과 같은 검사로 허용한다(결정 793).
- **뒤의 순서.** 그대로다. `_check_golive_plan`, `_golive_lock` 안의 `golive_running` 검사, `_release_submit` 차례다.
- **권한 출처 넘기기.** `_release_submit` 은 golive release 일 때 `release_auth` 와 인증한 토큰(이름 · sha256)을 넘긴다. `submit`, `_create_with_schedule`, `create_job_with_submission` 을 차례로 거친다. 예약이든 지금이든 `_create_job_tx` 하나를 지난다(`server.py:5318-5336`, `store.py:3041-3049`).

### 4.4 DB 쓰기 트랜잭션 안의 재확인 (결정 805)

아스트라 지적 1 을 반영한 절이다.

- **잡 생성.** `_create_job_tx` 의 BEGIN IMMEDIATE 안에 둔다. 위치는 `store.py:3113` 뒤, `_refuse_if_handing_over` 옆이다. `release_auth` 가 있으면 `release_right` 를 같은 연결, 같은 트랜잭션에서 다시 본다. 인증한 sha256 까지 본다. 거짓이면 ROLLBACK 하고 `ReleaseRightGone(StoreError)` 를 던지며 서버는 403 `release_grant_required` 로 답한다. 그래서 문 통과와 삽입 사이에 끝난 거두기는 잡을 남기지 않는다(GL13).
- **재시도.** `finish(state=RETRIED)` 안, `store.py:4644-4645` 앞에 둔다. 잡에 `release_auth` 가 있고 그 출처가 지금 유효하지 않으면 다음 시도를 만들지 않는다. 유효하지 않은 경우는 넷이다. holder 가 폐기됐다. via=grant 인데 grant 행이 없다. url 해시가 다르다. via=admin 인데 holder 가 admin 이 아니다. 이때 이 시도를 `cancelled` 로 닫는다. `cancelled_by = "release-right-withdrawn"` 이고 새 요약 코드는 `release_right_withdrawn` 이다. 요약 글은 `exit {code} on attempt {attempt} of {max}; no retry: the release right was withdrawn` 꼴이다. 결정 810 이다. 종료 코드 칸은 그 시도의 75 그대로 두고 `rcm wait` 는 2 로 끝난다. 버린 안은 셋이다. `exhausted` 는 시도를 다 쓴 것이 아니라서 맞지 않는다. `failed` 도 맞지 않는다. 잡을 멈춘 것은 사람의 철회다. 기존 `cancelled_by` 요약은 「exit 75」를 잃는다.
- **claim.** 재확인하지 않는다. 거두기가 같은 트랜잭션에서 시작 전 잡을 `cancelled` 로 바꾸므로 claim 과 하나씩 차례로 실행된다(F16). claim 이 먼저면 잡은 RUNNING 이고 거두기는 그 잡을 「도는 중이라 두었다」로 알린다. 아스트라가 요구한 「두 순서를 프로세스를 넘어 시험」은 GL13 과 GL11 이 맡는다.

### 4.5 거두기와 폐기의 훑기 (결정 792 · 794 · 795 · 806)

store 함수 하나를 열린 쓰기 트랜잭션 안에서 부른다. 이름은 `withdraw_release_rights` 를 추천한다. 입력은 holder, 저장소(없으면 전부), via 거르기다. 하는 일은 넷이다.

1. 그 holder 의 grant 행을 지운다.
2. `release_auth.holder == holder` 이고 저장소가 맞는 잡 가운데 UPLOADING · QUEUED · SCHEDULED 인 것을 `cancelled` 로 바꾼다. `cancelled_by = "release-right-withdrawn"`, 요약은 `cancelled_before_start` 다. 상태 사건도 같은 트랜잭션에서 적는다.
3. RUNNING · CANCELLING 잡은 건드리지 않고 번호를 모아 돌려준다.
4. 취소한 잡마다 `server_state` 에 `closed_by_cli:<잡 번호>` 행을 쓴다.

부르는 곳과 그 범위는 아래와 같다(결정 795).

- `rcm token revoke-grant NAME release --repo R`: holder=NAME, repo=R 이고 via=grant 인 잡만 훑는다.
- `revoke_token(name)` 안: holder=name 이고 모든 저장소를 훑으며 via 를 가리지 않는다. admin 이 건 잡도 든다(결정 794, 확정). CLI 폐기, 기기 삭제(`store.py:7012`, `:7066`), 드라이버 토큰(`release_driver.py:328`)이 모두 이 길을 탄다. 드라이버 토큰은 출시 잡이 없어서 훑기가 비어 있다.
- `add_paired_token(replace=True)`: 같은 이름의 grant 행을 지우고 훑는다. 폐기되지 않은 토큰을 직접 교체할 때도 같다(아스트라 판정 6).
- `delete_token_row`: grant 행을 지운다.
- 브라우저 토큰 폐기: 브라우저 토큰 이름을 holder 로 둔 잡은 없다. holder 는 뿌리다. 브라우저 토큰만 폐기하면 그 브라우저가 건 잡은 뿌리의 권한으로 남는다. 권한의 주인이 뿌리이기 때문이다(결정 791). 뿌리를 거두면 브라우저가 건 잡까지 같이 훑인다.

결정 792 는 묻지 않고 먼저 정한 다섯 가운데 ③ 이다. 시작 전 잡은 취소한다. 예약된 잡, 대기 중인 잡, 75 뒤에 기다리는 다음 시도(SCHEDULED)가 그 잡이다. 도는 잡은 두고 명령이 번호를 알린다. 거둔 뒤 75 로 끝난 시도는 다음 시도를 만들지 않는다(§4.4). plan 잡, 다른 저장소의 잡, 다른 holder 의 잡은 건드리지 않는다.

결정 806 은 CLI 처럼 서버 밖의 프로세스가 한 취소를 알리는 길이다. 서버의 janitor 루프(`server.py:1062`, 5초)가 `closed_by_cli:` 행을 읽어 잡마다 `_publish_job(None, id)` 를 부르고 행을 지운다. 그래서 `[[notify]]` 와 SSE `job_finished` 가 늦어도 5초에 한 바퀴를 더한 시간 안에 나간다. 서버 안에서 부른 훑기(기기 삭제, replace)도 같은 우편함을 쓴다. 길은 하나다. 선례도 있다. 기기 삭제 표시를 janitor 가 읽는다(`server.py:1077-1081`). 버린 안은 둘이다. CLI 가 HTTP admin 라우트로 서버에 묻는 안은 빌드 머신의 `rcm token` 에 admin 토큰이 필요해져서 사람 손이 든다. 틈을 둔 채 문서에만 적는 안은 알림이 조용히 빠지므로 fail-open 금지(`PLAN.md:561-573`)를 어긴다.

거두기와 폐기의 출력은 결정 803 이 정한다. 아래 두 줄을 stderr 에 찍는다.

```
cancelled go-live job(s) #N … (not started)
still running: #M — rcm cancel M stops it
```

도는 잡이 남아도 종료 0 이다. 명령은 자기 일을 했다. 비밀은 어디에도 찍지 않는다.

### 4.6 옛 잡 채우기 (결정 807)

v28 이전에 건 golive 출시 잡 가운데 시작 전이거나 도는 잡은 `release_auth` 가 NULL 이다. 그대로 두면 훑기와 재시도 판정이 그 잡을 보지 못한다. 마이그레이션은 설정을 모르므로 SQL 로 채울 수 없다.

그래서 `backfill_release_auth(golive_presets)`(이름 추천)가 채운다. 대상은 종료 상태가 아니고 `release_auth` 가 NULL 이고 프리셋이 golive 역할이고 입력이 `mode == "release"` 인 잡이다. 그 잡에 `{repo, url_sha256, via: "admin", holder: <요청자의 뿌리>}` 를 쓴다. 그때는 admin 만 걸 수 있었다(`server.py:2527-2528`). 이 함수는 멱등이다. 부르는 곳은 둘이다. `rcm serve` 는 기동할 때 DB 를 연 뒤 워커 레인 전에 부른다. `cmd_token` 은 DB 를 연 뒤 모든 하위 명령 앞에서 부른다. GL35 가 확인한다. 버린 안은 채우지 않는 것이다. 그러면 업그레이드 직후의 admin 폐기가 옛 예약을 취소하지 못하고 결정 794 에 허점이 남는다.

### 4.7 미리 알기 (결정 799 · 800 · 801 · 802 · 811)

- **whoami.** `/api/whoami` 에 `release` 를 더한다. 저장소 이름의 문자열 배열이고 정렬한다. admin(브라우저 admin 포함)은 설정의 `[[repos]]` 가운데 프로파일에 golive 역할이 있는 것 전부다(결정 799). `*` 같은 표지는 버렸다. 읽는 쪽이 저장소 이름과 바로 비교하기 때문이다. client 는 §4.2 의 판정이 참인 저장소만이다. 설정에 없는 저장소와 url 이 바뀐 grant 는 빠진다. worker 는 `[]` 다. 기존 세 키는 그대로다.
- **plan 응답.** `POST …/release/golive` `mode=plan` 의 202 응답에 `can_release`(bool)를 싣는다. 그 토큰과 그 저장소의 §4.2 판정이다(결정 800). 버린 안은 `GET …/release` 의 golive 블록에 싣는 것이다. 그 라우트는 `read_auth` 라서 익명일 수 있다. 토큰마다 답이 달라지면 캐시와 계약이 흐려진다.
- **CLI `--json`.** `rcm release golive --plan --json` 은 최상위에 `can_release` 를 싣는다. 서버 응답의 값이고 키가 없으면 `null` 이다. `null` 은 모름이고 옛 서버에서 나온다. 「left no golive-plan.json」 갈래(`cli.py:4086-4089`)에도 싣는다. 종료 코드는 plan 잡 그대로다.
- **사람 출력.** `can_release` 가 거짓이면 plan 줄 뒤 stdout 에 아래 한 줄을 찍고 `next:` 줄은 찍지 않는다. 이름은 그때만 `/api/whoami` 로 읽는다. `null`(옛 서버)이면 지금과 똑같다. `next:` 줄이 남고 새 줄은 없다. 결정 801 이다.

  ```
  this token cannot go live: <이름> has no release grant for <repo> — on the server: rcm token grant <이름> release --repo <repo>
  ```

- **거절 힌트.** 403 `release_grant_required` 이면 아래 호출로 힌트를 찍는다. 본문의 `token` 과 `repo` 로 만든다. 실패 줄은 지금처럼 `rcm: release golive failed: …` 이고 종료 2 다. 옛 서버의 403 `admin_required` 에는 grant 힌트를 붙이지 않는다. 그 서버는 grant 를 모른다. 결정 801 이다.

  ```
  _err("hint: on the server, rcm token grant <token> release --repo <repo> — or go live from the version page with an admin sign-in")
  ```

- **`rcm check` token 행.** admin 은 `name (admin)` 그대로다. client 이고 `release` 가 비어 있지 않으면 `name · release: a, b` 다. 키가 없거나 빈 목록이면 `name` 그대로다. 상태 칸(ok)은 바뀌지 않는다. 결정 802 다.
- **doctor.** `"/api/whoami"` Shape 에 `"release": _NAMES` 를 선택 칸으로 더한다. 칸이 없으면 모름이다. 값이 문자열이거나 항목이 숫자면 알아볼 수 없는 답이다(GL18 의 (c) · (d)). 판정에는 쓰지 않는다. 결정 811 이다.

### 4.8 `rcm token` (결정 803 · 795 · 814)

- `rcm token add NAME --release REPO`: `--release` 는 여러 번 줄 수 있다. client 토큰과 grant 를 한 트랜잭션으로 만든다. `--admin` 이나 `--worker` 와 같이 주면 2 다. 실패하면 토큰 행도 남지 않는다.
- `rcm token grant NAME release --repo REPO` 와 `rcm token revoke-grant NAME release --repo REPO`: 이슈의 모양 그대로다. 두 번째 위치 인자는 지금 `release` 만 받는다.
- grant 거절: 종료 2 이고 stderr 에 이유 한 줄을 찍으며 행은 그대로다. 거절하는 경우는 없는 토큰, 폐기된 토큰, admin 토큰(「admin tokens can already go live」), worker 토큰, 브라우저 토큰(부모 이름을 말한다), 설정에 없는 저장소, 프로파일이 없거나 golive 역할이 없는 저장소, 교체 중, DB 잠김이다.
- 같은 grant 를 두 번 주면 종료 0 이고 `already granted` 를 찍으며 목록에는 한 번만 보인다. url 이 바뀐 grant 에 다시 grant 하면 해시를 지금 값으로 갈고 0 이다.
- revoke-grant: 없는 grant 는 2 다. 설정에서 사라진 저장소의 grant 도 거둘 수 있다. 출력은 §4.5 대로다.
- `rcm token list`: 마지막 칸 `grants` 를 `paired from` 뒤에 더한다. 앞 네 열의 자리와 글자는 그대로다(PI27). 값은 `release:app` 꼴이고 여럿이면 쉼표로 잇는다. 설정에 없는 저장소는 `release:ghost (not configured)`, url 이 다르면 `release:app (url changed)`, grant 가 없으면 `—` 다. 설정은 `cmd_token` 이 이미 읽는다(`:6453`).
- `rcm token revoke`: §4.5 의 훑기 결과를 같은 꼴로 찍는다.

### 4.9 웹 (결정 809)

- `verifyToken` 이 `state.release = Array.isArray(me.release) ? me.release : null` 를 더 담는다(`web/app.js:6363` 옆). `null` 은 모름이고 닫힌 쪽으로 다룬다.
- `goliveCtx` 에 `canRelease: state.admin === true || (state.release || []).indexOf(repo) >= 0` 를 더한다. `goliveModel` 의 첫 이유는 `if (!c.admin && !c.canRelease) why = T(lang, "golive.why.grant", {repo})` 로 바꾼다. `canOpen` 은 그대로다. 오늘도 admin 을 보지 않는다.
- `goliveGo` 는 401 이면 지금처럼 `tokenRejectedFor` 를 부른다. 403 이면 토큰을 지우지 않는다. 토스트를 띄우고 `verifyToken(state.token, true)` 로 권한을 다시 읽은 뒤 다시 그린다. 아스트라 지적 4 를 채택했다.
- i18n 에는 새 키 `golive.why.grant` 를 두 언어로 둔다. en 의 예는 「This token cannot go live for {repo} — ask for a release grant on the server.」다. `golive.why.admin` 은 쓰는 곳이 없어지면 지울 수 있다. 새 요약 코드의 키 `outcome.release_right_withdrawn` 두 언어는 PR A 가 더한다.
- 같은 페이지의 다른 admin 버튼(새 버전, 초안 버리기, 비밀, 심사 제출)은 그대로다.

### 4.10 알림 (결정 797)

새 사건은 만들지 않는다. 문서(`docs/configuration.md` 「Notifications」 근처)에 예 한 줄을 둔다. `presets = ["release-golive"]` 규칙의 훅이 `RCM_INPUTS` 를 JSON 으로 읽어 `mode == "release"` 인 것만 다루는 예다. plan 잡도 같은 프리셋이라 같이 불린다. `RCM_REQUESTER` 는 `store:<토큰 이름>` 이다. 「예약 · 시작 순간의 알림은 지원하지 않는다(`on` 은 종료 상태와 `irreversible_hold` 만)」는 문장도 하나 적는다.

### 4.11 문서

- `docs/release-contract.md`: 6절 첫 항목의 「admin token」을 「an admin token, or a client token granted release for that repository」로 바꾼다. 6절의 나머지 문장은 그대로다.
- `docs/configuration.md`: 거절 코드 표에 `release_grant_required` 행을 더한다. `:606` 문장에서 golive 를 빼고 새 문장을 쓴다. 「Going live」의 `release` (admin) 을 (admin or a release grant) 로 바꾼다. grant 와 거두기의 효과, notify 예를 적는다.
- `docs/commands.md:39` 와 `:59` 를 고친다. `docs/operating.md` 의 토큰 절(`:2310-2318` 근처 「Removing a device or revoking its token?」)에 폐기가 출시 잡을 취소한다는 것을 적는다.
- 스킬 `rcm-store-connect/SKILL.md`: 예 한 절을 더한다. 프로젝트의 출시 스킬이 `rcm release golive … --plan --json` 의 `can_release` 를 먼저 읽는 예다. `false` 면 번호를 묻기 전에 「이 컴퓨터에서는 출시를 걸 수 없다」를 말한다. `null` 은 모름(옛 서버)이다. 그때는 보내 보고 거절을 그대로 보인다.
- CHANGELOG `[Unreleased]` 는 PR 마다 적는다.

### 4.12 아스트라의 「Security and contract findings」 다섯

지적마다 코드에서 사실인지 확인했고 받은 것과 받지 않은 것을 적는다.

| # | 지적 | 코드 사실 | 받음 |
|---|---|---|---|
| S1 | 거두기를 제출 · claim · 재시도 생성과 DB 쓰기 트랜잭션 안 재확인으로 직렬화 | 사실(F16 · F17 · F15) | 받음: 생성 · 재시도 재확인(805), 거두기 한 트랜잭션(792). claim 은 거두기가 같은 트랜잭션에서 취소해 직렬화되므로 재확인을 더하지 않음 |
| S2 | 권한 출처 기록 · CLI 우회에도 알림 · 큐 갱신 | 사실(F19 · F20) | 부분: 출처는 repo · via · holder · url 해시(804), 비밀 해시 · 세대는 안 둠. 알림은 우편함(806) |
| S3 | 역할 프리셋의 저장소 소속 확인 · golive 는 선택 역할 | 사실(F6 · F7) | 받음(808 · 795) |
| S4 | 403 에 브라우저 토큰 보존 | 사실(F27) | 받음(809) |
| S5 | 명세 승인 필요(DB · CLI · wire · 코드 교체 · 거두기) · 모르는 권한은 출시를 열지 않음 | 사실 — `workplan` §6 이 이 계약들을 얼린다 | 받음: 이 명세 PR 이 그 승인이다. 모름 → 닫힘(799 · 800 · 809) |

## 5. 작업 분할과 병렬

오너는 2026-12-16 에 묶음 PR 을 겹쳐 쌓아 CI 를 줄이라고 지시했다. 그래서 B 와 C 는 A 의 브랜치 위에서 시작해 A 와 함께 CI 를 돈다. 머지 순서는 A, B, C 다. 공유 파일은 더하기만 하고 절이 겹치지 않게 나눈다.

표의 owns 는 그 PR 만 고치는 파일이고 shared 는 여러 PR 이 더하기만 하는 파일이다. 「레인」 칸은 PR 을 머지하기 전에 검증을 얼마나 깊게 하는지를 정한다(`workplan` 스킬 「Lane」). 세 PR 모두 full 이다. 오너가 2026-12-23 에 확인했다(결정 813).

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 함께 도는 것 | owns | shared (더하기만, 머지 순서) | 레인 |
|---|---|---|---|---|---|---|---|---|
| A | `feat/release-grant-store-server` | v28(`token_grants` · `jobs.release_auth`), store 판정 · 거두기 · 재확인 · 재시도 닫기 · 채우기, 서버 문 · 역할 저장소 확인 · whoami `release` · plan `can_release` · 우편함 janitor, 새 요약 코드, PLAN.md API 행, 계약 6절, configuration.md 거절 표 · Going live 의 권한 문장 | 명세 머지 | 1 | B · C(겹쳐 쌓기) | `src/remote_ci_monitor/store.py` · `server.py` · `core/outcome.py` · `core/model.py`(Job 필드) · `release_state.py`(필요 시) · `docs/release-contract.md` · `PLAN.md` · `tests/test_release_grant_m19.py`(새) · `tests/test_release_golive.py` · `tests/test_server_release_routes.py` · 실서버 whoami 잠금 시험 아홉 자리(§3 F22) · `tests/test_outcome.py` | `CHANGELOG.md` · `scripts/mutcheck.py`(기존 `m5s-golive-release-without-admin` 앵커 고침은 A 의 것) · `src/remote_ci_monitor/web/i18n.js`(outcome 키 둘만) · `tests/web/i18n.test.js`(목록 한 줄) · `docs/configuration.md`(거절 표 · Going live 절) — A 가 먼저 | full — DB 마이그레이션 · wire(whoami · golive 응답) · 동시성(거두기 · claim · 재시도) · 보안(토큰) |
| B | `feat/release-grant-cli` | `rcm token add --release` · `grant` · `revoke-grant` · `list` 칸 · `revoke` 출력, `cmd_token` 채우기 호출, `rcm release golive` 의 `can_release` · cannot 줄 · 힌트, `rcm check` token 행, doctor Shape, notify 문서 예, commands · operating 문서, store-connect 스킬 절 | A 의 브랜치(겹쳐 쌓기), 머지는 A 뒤 | 1 | A · C | `src/remote_ci_monitor/cli.py` · `doctor.py` · `src/remote_ci_monitor/skills/rcm-store-connect/SKILL.md` · `docs/commands.md` · `docs/operating.md` · `tests/test_token_grant_cli_m19.py`(새) · `tests/test_cli_release_golive.py` · `tests/test_doctor_cli.py` · `tests/test_docs_m19.py`(새, 문서 잠금이면) | `CHANGELOG.md` · `scripts/mutcheck.py` · `docs/configuration.md`(notify 예 · `rcm release golive` 예 블록만) — A 뒤 | full — 보안(토큰 권한 명령) · 종료 코드 · 다른 프로세스와 서버의 경주(e2e) |
| C | `feat/release-grant-web` | `goliveModel` 의 grant 기준 · 403 토큰 보존 · `golive.why.grant` | A 의 브랜치(겹쳐 쌓기), 머지는 B 뒤 | 1 | A · B | `src/remote_ci_monitor/web/app.js` · `tests/web/golive.test.js` · `tests/test_web_browser.py`(golive 절) | `src/remote_ci_monitor/web/i18n.js`(golive 키만) · `CHANGELOG.md` · `scripts/mutcheck.py` — B 뒤 | full — 웹 UI(390px 두 언어) · 보안(403 이 로그아웃) |

- owns 가 겹치지 않는지는 메인 세션이 `tools/dev_batch.py` 로 본다. `docs/configuration.md` 는 A 와 B 가 다른 절을 고친다. A 는 거절 코드 표, 「Going live」 본문, `:606` 문장을 고친다. B 는 「Going live」 아래의 `sh` 예 블록과 Notifications 예를 고친다.
- 판은 1.1.0 을 추천한다(결정 812). DB 마이그레이션(내리려면 백업을 복원해야 한다), 새 CLI 명령, 새 wire 키가 든다. 뒤로 맞는 기능 추가라서 SemVer 의 minor 다. 선례도 있다. 0.x 시절에 DB 를 올린 판은 minor 였다(v0.13.0 이 DB v27, CHANGELOG). 1.0.1 에는 기능도 있었지만 DB 는 그대로였다.

## 6. 진행 체크리스트

진행하면서 상태 칸을 채운다. 지금은 모두 ☐ 다.

| # | 할 일 | PR | 기대는 것 | 상태 |
|---|---|---|---|---|
| 1 | 명세 PR 머지(오너의 레인 확인은 2026-12-23 에 받았다) | — | — | ☐ |
| 2 | A: v28 마이그레이션 · `_SCHEMA_V1` · 픽스처 시험(GL20) | A | 1 | ☐ |
| 3 | A: `release_right` · 거두기 · 채우기 store 함수와 단위 시험 | A | 2 | ☐ |
| 4 | A: 서버 문 · 역할 저장소 확인 · `_create_job_tx` 재확인 · `finish(RETRIED)` 닫기 · 새 요약 코드 | A | 3 | ☐ |
| 5 | A: whoami `release` · plan `can_release` · 우편함 janitor · 잠금 시험 아홉 자리 고침 | A | 3 | ☐ |
| 6 | A: 변이(GL29) · 문서(계약 6절 · configuration 거절 표) · PLAN.md · CHANGELOG | A | 4 · 5 | ☐ |
| 7 | B: `rcm token` 하위 명령 · 목록 칸 · 폐기 출력 · 채우기 호출(GL6 · 10~12 · 21~23 · 34 · 35) | B | 3 (A 브랜치) | ☐ |
| 8 | B: `rcm release golive` · `rcm check` · doctor(GL16~19 · 36 · 37) | B | 5 | ☐ |
| 9 | B: notify 예 · 문서 · 스킬 절 · 변이(GL39) · CHANGELOG | B | 7 · 8 | ☐ |
| 10 | C: 웹 모델 · 403 · i18n · 브라우저 시험(GL24~26) · 변이(GL40) · CHANGELOG | C | 5 (A 브랜치) | ☐ |
| 11 | A 머지 → B 머지 → C 머지(`tools/merge_pr.py`) | A · B · C | 6 · 9 · 10 | ☐ |
| 12 | 1.1.0 릴리스(dev → main) · 개인정보 점검(§8) · 운영 반영 · 오너 grant 한 줄 | — | 11 | ☐ |

## 7. 시험 계획

시나리오 표는 시나리오 작성자가 구현을 보기 전에 쓴 표(`scenarios-1.md`, 핸드오프 폴더)로 만들었다. 그 표에서 바꾼 것은 §12.1 에 있다. 표에 나오는 이름은 일반 낱말이다(§8). `macbook` 은 `app` 의 grant 를 가진 client 토큰, `alice` 는 grant 가 없는 client 토큰, `boss` 는 admin 토큰이다. `app` 과 `other` 는 설정에 있는 저장소이고 `ghost` 는 설정에 없는 저장소다.

<!-- scenario-prefix: GL -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| GL1 | `alice`(권한 없음)가 `app` 의 `mode=release` 를 본문이 모두 맞게(성공한 낡지 않은 plan · 승인 · 사람이 친 번호) 보내고, 같은 요청을 plan 이 아예 없는 상태에서도 보낸다 | 두 경우 모두 HTTP 403, 본문 `code` 는 `release_grant_required`(`admin_required` 아님) 이고 plan 이 없어도 409 가 아니며, 요청 전후 golive 프리셋 잡 수가 같다 | 단위 | A |
| GL2 | `macbook`(`app` grant)과 `boss`(admin)가 각각 `app` 의 `mode=release` 를 지금 보낸다(plan · 승인 · 번호 맞음) | 둘 다 202 이고 본문 키는 `job_id` · `joined` · `state` · `sha` · `submission` 그대로이며, `GET /jobs/N` 의 macbook 잡은 `requester.name` `macbook` · `requester.label` `store:macbook` · golive 프리셋 · `inputs.mode` `release` 다 | 단위 | A |
| GL3 | `macbook` 이 `start_in_seconds` 와 `start_at` 으로 `app` 출시를 각각 예약한다(결정 793) | 201, `state` `scheduled`, `not_before` 가 요청 시각 + 그 초(또는 그 시각), `submission` 이 있어 admin 의 같은 요청과 같은 모양이다 | 단위 | A |
| GL4 | `macbook`(grant 는 `app` 뿐)이 설정에 있는 `other` · 이름이 `app` 으로 시작하는 `app2` · 설정에서 `app` 을 `app2` 로 바꾸고 reload 한 뒤의 `app2` 로 `mode=release` 를 보내고, `other` 의 `mode=plan` 도 보낸다 | release 셋은 모두 403 `release_grant_required` 이고 잡이 없으며(이름은 글자 그대로), `other` 의 plan 은 202 로 plan 잡이 생긴다 | 단위 | A |
| GL5 | `macbook` 이 `app` 출시 조건이 어긋난 요청을 보낸다: plan 없음 · plan failed · plan 낡음 · 미승인 · 두 스토어 승인 빌드 다름 · 번호 다름 · `auto` · 같은 build_name 출시가 이미 예약됨 | 각각 `boss` 가 같은 본문으로 받는 상태 코드와 `code` 와 같고(409 `golive_plan_required` · `golive_plan_required` · `golive_plan_stale` · `golive_plan_blocked` · `build_number_mismatch` ×3 · `golive_running` + 기존 `job_id`), 새 잡이 없다 | 단위 | A |
| GL6 | 시험 서버를 켠 채, 다른 프로세스의 CLI 로 `macbook` 권한 없이 출시 요청 → `rcm token --config … grant macbook release --repo app` → 같은 토큰 값으로 요청 → `revoke-grant` → 같은 값으로 요청 | 응답이 403 → 202 → 403 이고 재시작 · reload 없이 토큰 값이 그대로이며 마지막 요청 전후 잡 수가 같다 | e2e | B |
| GL7 | `macbook` · `alice` · `boss` 가 `POST /jobs` 로 golive 프리셋 `mode=release` 를 보내고, `read_auth=basic` 서버에 Basic(`macbook:<토큰>`)만 단 `POST …/release/golive` mode=release 를 보낸다 | `POST /jobs` 는 셋 모두 409 `release_route_required`, Basic 만 단 쓰기는 401 이고, 어느 쪽도 잡이 없다 | 단위 | A |
| GL8 | `macbook` 이 admin 만 하는 일을 보낸다: pause · resume · reload · gc · release-hold · bump · 프리셋보다 높은 priority · golive 아닌 프리셋 `--machine` · recheck · repo-share · pair · handover · merge · 비밀 쓰기 · 지우기 · 버전 초안 만들기 · 지우기 · 목록 파일 쓰기 · review `mode=submit` · upload `mode=upload` · 드라이버 start · confirm · abort · retry | 각각 grant 없는 `alice` 의 같은 요청과 같은 403 상태 · 문구 · `code` 이고 큐 · 설정 · 홀드 · 우선순위 · 비밀 · 초안 행 · 잡이 그대로다 | 단위 | A |
| GL9 | worker 토큰과, grant 가 있었지만 폐기된 `macbook` 이 `app` 의 `mode=release` 를 보낸다 | worker 토큰은 403 `worker tokens cannot use the client API`, 폐기된 토큰은 401 이고 둘 다 잡이 없다 | 단위 | A |
| GL10 | `macbook` 의 `app` 출시 잡 셋(예약 · 대기 · 75 뒤 기다리는 다음 시도)이 있는 채 서버를 켜 두고 CLI 로 `revoke-grant macbook release --repo app` | 셋 모두 `cancelled` · `cancelled_by` `release-right-withdrawn` 이고, `tick_schedule` 을 시작 시각 뒤로 돌려도 승격 · 실행되지 않으며 `rcm wait --job N` 은 2 로 끝난다 | e2e | B |
| GL11 | 같은 `revoke-grant` 가 `running` 인 `macbook` 의 `app` 출시 잡 · `macbook` 의 `app` plan 잡 · `macbook` 의 `other` 출시 잡 · `boss` 와 다른 grant 토큰의 `app` 출시 잡 · 끝난 잡과 함께 있다 | 이 잡들의 상태와 `cancelled_by` 가 그대로이고 running 잡은 `cancelling` 도 되지 않으며, 명령 stderr 가 그 running 잡 번호를 `still running: #N` 으로 알리고 종료 0 이다 | e2e | B |
| GL12 | 시작 전 출시 잡을 가진 채 `rcm token revoke macbook`(grant 토큰)과 `rcm token revoke boss`(admin 이 건 예약 · `boss-web` 브라우저가 건 예약 포함)를 각각 돌린다(결정 794) | 두 경우 모두 그 토큰(과 그 토큰에서 나온 브라우저 토큰)이 건 시작 전 출시 잡이 `cancelled` 이고 grant 행이 사라지며, 다른 토큰의 출시 잡과 plan 잡은 그대로다 | e2e | B |
| GL13 | 주입한 지연으로 `macbook` 의 출시 요청이 문을 지난 직후 · 잡 삽입 직전에 다른 Store 연결의 거두기(grant 삭제 + 훑기)가 커밋되게 하고, 반대 순서(삽입 커밋 뒤 거두기)도 돌린다 | 앞 순서는 403 `release_grant_required` 로 잡이 없고, 뒤 순서는 그 잡이 `cancelled` 이며, 두 경우 모두 거두기가 끝난 뒤 (macbook · `app` · release) 의 시작 전 잡이 0 개다 | 단위 | A |
| GL14 | `macbook` 으로 받은 `macbook-web` 브라우저 토큰이 `app` 출시를 보낸다, `macbook` 의 grant 를 거둔 뒤 다시 보낸다(결정 791) | 처음은 202 이고 `macbook-web` 자기 grant 행은 없으며, 거둔 직후 같은 브라우저 토큰의 요청은 403 `release_grant_required` 이고 그 토큰은 여전히 whoami 200 이다 | 단위 | A |
| GL15 | `/api/whoami` 를 (a) `macbook` (b) `alice` (c) `boss` (d) worker 토큰 (e) 설정에 없는 `ghost` 의 grant 를 가진 `macbook2` (f) `boss-web` 로 부른다 | `name` · `admin` · `kind` 는 지금과 같고 `release` 는 (a) `["app"]` (b) `[]` (c) golive 역할이 있는 설정 저장소 전부 (d) `[]` (e) `ghost` 없음 (f) (c) 와 같다 | 단위 | A |
| GL16 | 진짜 서버에 진짜 CLI 로 `rcm release golive app --build-name X --plan` 을 `macbook` · `alice` · `boss` 로 `--json` 있이와 없이 돌린다 | `--json` 의 `can_release` 가 `true` · `false` · `true` 이고 `job_id` · `state` · `plan` 은 그대로이며, 사람 출력은 `alice` 의 stdout 에만 `this token cannot go live:`(`alice` · `app` 포함) 줄이 있고 `next:` 줄이 없으며, 종료 코드는 셋 모두 plan 잡의 코드다 | e2e | B |
| GL17 | 옛 서버(whoami 에 `release` 없음 · plan 응답에 `can_release` 없음)에 새 CLI 로 같은 plan 과 `rcm check` 를 돌린다 | `--json` 의 `can_release` 는 `null` 이고 사람 출력에 `cannot go live` 줄이 없고 `next:` 줄은 지금처럼 있으며, plan · check 종료 코드와 token 행 글자(`name` · `(admin)`)가 지금과 같다 | 단위 | B |
| GL18 | doctor 가 whoami 답의 `release` 가 (a) 없음 (b) `["app"]` (c) `"app"` (d) `[1]` (e) worker 의 `[]` 인 서버를 읽는다 | (a)(b)(e) 는 읽을 수 있는 답이라 발견이 없고 종료 코드가 같으며, (c)(d) 는 `admin` 이 `"yes"` 일 때와 같은 「알아볼 수 없는 답」 결과다 | 단위 | B |
| GL19 | `alice` 가 `rcm release golive app --build-name 1.0.1 --confirm-build-number 185` 를 보낸다 | 종료 2 이고 stderr 에 `this token (alice) cannot go live for app` 와 `hint:` 줄의 `rcm token grant alice release --repo app` 가 있으며, 토큰 값은 어디에도 없고 `admin token` 이라는 말이 없다 | 단위 | B |
| GL20 | admin · client · worker · 짝지은 · `<이름>-web`(login_parent 행 포함) · 폐기된 토큰과 시작 전 golive 출시 잡이 든 v27 픽스처 DB 를 새 빌드가 연다(운영 DB 아님) | `user_version` 28 이고 `backup/rcm.sqlite3.v27.bak` 가 v27 로 열리며, 모든 토큰의 열이 올리기 전과 같고 grant 는 0 행이며, 새로 만든 DB 와 올린 DB 의 `token_grants` · `jobs.release_auth` 구조가 같고, 이미 v28 구조가 있는 번호 27 DB 도 오류 없이 오른다 | 단위 | A |
| GL21 | `rcm token add NAME --release app` 을 돌리고 `rcm token list` 를 본다 | 토큰 값이 stdout 에 한 번 · stderr 에 `created — shown once` 줄이 있고, `list` 의 그 행은 kind `client` · 마지막 칸 `release:app` 이며 앞 네 열의 자리와 글자는 지금과 같고, 새 토큰의 whoami `release` 가 `["app"]` 이다 | 단위 | B |
| GL22 | `rcm token` 거절: 없는 토큰 · 폐기된 토큰 · 브라우저 토큰에 grant · `add … --release app --admin` · `--worker` · 없는 grant 의 revoke-grant · 교체 중 · 다른 프로세스가 쓰기 잠금을 쥔 동안의 grant | 모두 종료 2 · stderr 이유 한 줄이고 토큰 표와 grant 표가 그대로이며(`add … --release` 가 실패하면 토큰 행도 없다) 트레이스백이 없다 | 단위 | B |
| GL23 | `rcm token` 의 가장자리(결정 795): (a) admin 에 grant (b) worker 에 grant (c) 설정에 없는 저장소 · golive 역할 없는 저장소로 grant (d) 같은 grant 두 번 (e) 폐기 뒤 `rcm pair --replace` 로 되살린 토큰 (f) 폐기 안 된 짝 토큰의 `--replace` | (a)(b)(c) 는 종료 2 · 행 그대로, (d) 는 종료 0 이고 `list` 에 `release:app` 한 번, (e)(f) 는 replace 뒤 그 이름의 grant 가 0 행이고 `app` 출시가 403 이다 | 단위 | B |
| GL24 | `macbook` 으로 로그인한 브라우저(admin 아님)가 `app` 의 승인된 버전 페이지를 열고 영역을 열어 승인 번호를 맞게 친다 | `[data-golive="open"]` · `[data-golive="go"]` 가 켜지고 `[data-golive-why]` 가 비며, 같은 페이지의 새 버전 · 초안 버리기 · 비밀 버튼은 꺼진 채다 | 브라우저 | C |
| GL25 | `alice` 로 같은 페이지를 열고 영역을 열어 번호를 맞게 친다(영어 · 한국어, 390px) | 보내기가 꺼지고 `[data-golive-why]` 가 grant 이유 문구이며(「Needs an admin token.」 · 「admin 토큰이 있어야 합니다.」 아님), 390px 에서 `scrollWidth ≤ clientWidth` 이고 토큰 값이 없다 | 브라우저 | C |
| GL26 | `macbook` 으로 영역을 연 채 서버에서 grant 를 거둔 뒤 보내기를 누른다 | 403 이유가 토스트로 보이고 `localStorage` 의 `rcm.token` 이 그대로이며 토큰 버튼이 로그인 상태이고, 다시 그린 영역의 보내기가 꺼지고 GL25 의 이유가 보인다 | 브라우저 | C |
| GL27 | `presets = [golive 프리셋]` 인 `[[notify]]` 에 env 를 파일로 쓰는 가짜 훅을 달고 `macbook` 의 출시 잡(성공)과 같은 프리셋의 plan 잡을 끝낸다 | 훅은 잡마다 한 번 불리고 출시 잡의 env 는 `RCM_REQUESTER=store:macbook` · `RCM_STATE=succeeded` · `RCM_EVENT=job_finished` · `RCM_INPUTS` 의 `mode` `release` 이며 plan 잡은 `mode` `plan` 이고, 문서의 예가 이 시험과 같다 | e2e | B |
| GL28 | `[[notify]]` 의 `on` 에 `scheduled` · `running` 을 적은 설정을 읽는다(결정 797) | 둘 다 지금처럼 설정 오류(`on must be terminal states or irreversible_hold`)이고 문서가 「예약 · 시작 알림은 지원하지 않는다」를 말한다 | 단위 | B |
| GL29 | `scripts/mutcheck.py` 변이(PR A): (a) 출시 문의 권한 검사 제거 (b) grant 의 저장소 비교 제거 (c) `_create_job_tx` 재확인 제거 (d) 거두기 훑기가 holder · 저장소를 가리지 않음 (e) `finish(RETRIED)` 의 권한 확인 제거 (f) url 해시 비교 제거, 그리고 기존 `m5s-golive-release-without-admin` | 일곱 모두 앵커가 코드에 있어 적용되고 각각 이름 붙은 시험이 빨개진다 | 단위 | A |
| GL30 | 바뀐 토큰 읽기를 쓰는 다른 길: 짝지은 client 토큰(`--replace` 포함) · `rcm web` 의 `<이름>-web` 표 · Python 과 Rust `rcmw` 워커 기동(whoami 읽기) | 모두 지금처럼 되고 짝짓기 · 표는 grant 행을 만들지 않으며 로그인 표의 종류는 부모 admin 이면 admin 아니면 client 이고 워커는 `release` 가 든 whoami 로 뜬다 | e2e | A |
| GL31 | `macbook` 의 `app` 출시 잡이 `running` 인 채 grant 를 거두고, 그 시도가 75 로 끝난다(결정 810) | 다음 시도 행이 생기지 않고 그 시도는 `cancelled` · `summary_code` `release_right_withdrawn` · `exit_code` 75 이며 `rcm wait` 는 2 다 | 단위 | A |
| GL32 | `macbook` 에 `app` grant 를 준 뒤 설정에서 `app` 의 url 을 바꾸고 reload 하고 `mode=release` 를 보낸다(결정 796) | 403 `release_grant_required` 이고 잡이 없다 | 단위 | A |
| GL33 | `app` 프로파일의 golive 역할이 `repo = "other"` 인 프리셋을 가리킨 설정에서 `boss` 와 `macbook` 이 `app` 의 `mode=release` 를 보낸다(결정 808) | 둘 다 409 `role_not_configured`(본문 `role` `golive`)이고 잡이 없다 | 단위 | A |
| GL34 | 시험 서버에 `on = ["cancelled"]` 가짜 훅 `[[notify]]` 를 달고, 다른 프로세스의 CLI `revoke-grant` 가 `macbook` 의 예약 출시 잡을 취소한다(결정 806) | 훅이 그 잡에 대해 정확히 한 번, 명령이 끝난 뒤 janitor 두 바퀴(10초) 안에 불리고 `/jobs/N/events` 가 `job_finished` 를 보낸다 | e2e | B |
| GL35 | v27 에서 `boss` 가 건 예약 golive 출시 잡(`release_auth` 없음)이 있는 DB 를 새 빌드로 올리고 `rcm token revoke boss` 를 돌린다(결정 807) | 그 잡이 `cancelled` · `cancelled_by` `release-right-withdrawn` 이다 | e2e | B |
| GL36 | 새 서버에 `macbook` · `boss` · `alice` 로 `rcm check` 를 돌린다 | token 행이 각각 `macbook · release: app` · `boss (admin)` · `alice` 이고 상태와 종료 코드는 지금과 같다 | 단위 | B |
| GL37 | 새 CLI 가 옛 서버의 403 `admin_required` 를 받는다 | 종료 2 이고 stderr 에 `rcm token grant` 힌트가 없다 | 단위 | B |
| GL38 | `macbook` 과 `boss` 가 같은 build_name 의 `app` 출시를 동시에 보낸다(장벽으로 맞춤) | 잡은 정확히 하나이고 다른 하나는 409 `golive_running` 이다 | 단위 | A |
| GL39 | `scripts/mutcheck.py` 변이(PR B): plan 응답에 `can_release` 가 없으면 CLI 가 `true` 로 읽는다 | 앵커가 코드에 있어 적용되고 GL17 의 시험이 빨개진다 | 단위 | B |
| GL40 | `scripts/mutcheck.py` 변이(PR C): `goliveGo` 가 403 에도 `tokenRejectedFor` 를 부른다 | 앵커가 코드에 있어 적용되고 GL26 의 시험(또는 같은 행의 node 시험)이 빨개진다 | 단위 | C |

표에 넣지 않은 드문 경우(Excluded)와 Live lane 표시는 아래와 같다. 형식은 `edge-scope.md` 를 따른다.

Excluded (rare): 새 `app.js` 를 캐시한 브라우저가 되돌린 옛 서버의 whoami(키 없음)를 받는다 · ① 배포 되돌림과 캐시된 페이지가 함께 · 결과는 영역이 닫힘(되돌릴 수 있음) · git log · CHANGELOG 검색 0건
Excluded (rare): 브라우저 토큰의 부모 사슬이 8단(`LOGIN_PARENT_DEPTH`)을 넘는다 · ① 같은 컴퓨터에서 브라우저 토큰으로 로그인 표를 거듭 청해야 한다 · 권한 없음(닫힌 쪽), 다시 로그인하면 된다 · 검색 0건
Excluded (rare): 설정 reload 로 저장소 url 이 바뀌는 순간 이미 예약된 그 저장소의 출시 잡이 있다 · ① 설정 변경과 시작 전 출시 잡이 함께 · 예약은 그대로 돌고(오늘과 같다) 새 요청은 GL32 로 막힌다 · 검색 0건

Live lane: 표시한 행 없음. 조건 3(`edge-scope.md` «Live lane» 표의 수단)에 맞는 행은 GL27 · GL34(가짜 알림 훅)와 GL25(390px 두 언어)인데, 셋 다 되돌릴 수 없는 결과나 HIGH 1 · 2 가 아니어서 조건 2 에 못 미친다. 되돌릴 수 없는 행(GL10 · GL12 · GL13 · GL31)은 표의 수단에 없는 순서(다른 프로세스의 거두기 · 주입한 지연)라 조건 3 에 못 미친다 — 단위 · e2e 가 맡는다.

### 더할 변이 (`scripts/mutcheck.py`)

`scripts/mutcheck.py` 는 shared 파일이고 더하기만 한다. 이름은 추천이다.

- PR A: `m19-golive-release-without-right` · `m19-grant-any-repo` · `m19-create-skips-right-recheck` · `m19-withdraw-ignores-holder` · `m19-retry-ignores-right` · `m19-grant-ignores-url`. 기존 `m5s-golive-release-without-admin` 은 새 앵커로 고치고 이름을 그대로 둔다. 이 변이와 `m19-golive-release-without-right` 는 같은 문을 다른 쪽에서 본다. m5s 쪽은 grant 없는 client 를 보고 m19 쪽은 grant 판정 자체를 본다.
- PR B: `m19-cli-missing-can-release-is-true`.
- PR C: `m19-web-403-drops-token`. node 시험이 잡는다.
- 머리 주석(`scripts/mutcheck.py:154-156` 꼴)에 「M19 A/B/C — … (`docs/m19-workplan.md` §7)」을 적는다.

## 8. 개인정보 점검

이 마일스톤은 main 릴리스로 끝난다. 그래서 아래를 지킨다.

- 이슈와 오너의 첫 말에는 하류 프로젝트의 이름이 있다. 그 이름은 명세, 커밋, PR, CHANGELOG, 시험, 스크린샷에 쓰지 않는다. 머리 인용에서는 가렸다(결정 815).
- 시험과 문서에 쓰는 이름은 일반 낱말뿐이다. `app` · `other` · `ghost` · `macbook` · `alice` · `boss` 다. 기기 이름과 이슈에 얽힌 실제 잡 번호는 쓰지 않는다.
- main PR 전 점검에서 레포 밖의 패턴 파일로 diff 를 거르는 일은 메인 세션이 한다. gitleaks 는 rcm-ci 가 돌린다. 토큰 시험 값으로 상수 고엔트로피 문자열을 쓰지 않는다(`AGENTS.md:156-159`).
- 브라우저 시험(GL24~GL26)의 스크린샷은 토큰 값과 실제 저장소 url 을 담지 않는다.

## 9. 위험

| 위험 | 막는 법 |
|---|---|
| 거둔 권한으로 출시가 나간다(되돌릴 수 없음) | 거두기 = grant 삭제 + 시작 전 잡 취소 한 트랜잭션(792), 생성 · 재시도 재확인(805 · 810), 옛 잡 채우기(807), 변이 GL29 (c)(d)(e) |
| 한 저장소의 grant 가 다른 저장소의 출시를 연다 | 저장소 이름 글자 비교 + url 해시(796) + 역할 프리셋 저장소 확인(808), 변이 GL29 (b)(f) |
| 업그레이드가 토큰 동작을 바꾼다 | v28 은 표 · 열을 더하기만(GL20), 기존 토큰은 grant 0 이라 오늘과 같다 |
| 옛 빌드가 v28 DB 를 열어야 하는 되돌림 | 기존 계약(`store.py:912-931` · 결정 74 백업). 배포 절차는 반영 전 백업이 자동이라 그대로 |
| CLI 가 서버 몰래 잡을 닫아 알림이 빠진다 | 우편함 + janitor(806), GL34 |
| 403 이 웹 로그인을 지운다 | 809, GL26 · GL40 |
| whoami 키 집합 잠금 시험이 깨진다 | PR A 가 아홉 자리를 함께 고친다(F22) |
| 설정 reload 로 url · 역할이 바뀌었을 때 이미 건 예약은 훑지 않는다 | 범위 밖(1.5) — 문서에 한 줄, Excluded 셋째 줄 |
| `role_not_configured` 확인이 잘못 적힌 기존 설정의 admin 출시를 막는다 | workplan_diff 로 알리고 CHANGELOG `Changed` 에 적는다. `rcm check release <repo>` 가 이미 잡는지는 구현 때 본다(—) |

## 10. 이슈에 돌려줄 답

답은 이슈 #402 의 댓글로 단다. 그 이슈가 요청자의 문서다. 다는 때는 1.1.0 이 main 에 머지되고 운영에 반영된 뒤다(§6 #12). 메인 세션이 이 명세의 §1 과 §4 를 요약해 쓴다. 아래 넷은 전부 1.1.0 에 들어간다(PR A · B · C).

1. 출시 권한: `rcm token grant <토큰> release --repo <repo>`(빌드 머신에서 돌리고 토큰 값은 그대로다), `rcm token add … --release`, `revoke-grant`, `list` 의 `grants` 칸.
2. 미리 알기: whoami 의 `release`, `rcm release golive --plan --json` 의 `can_release`(옛 서버는 `null`), 사람 출력의 `this token cannot go live:` 줄, `rcm check` 의 token 행.
3. 거절: 403 `release_grant_required` 와 `hint:` 줄. 힌트는 집안 모양이라 이슈의 예와 줄 순서가 다르다.
4. 기록: 요청자 라벨 `store:<토큰>` 과 끝 알림을 가르는 예(문서). 예약 · 시작 알림은 지원하지 않는다.

답에는 아래 둘도 적는다.

- 오너 결정: 브라우저는 부모를 따른다. admin 토큰의 폐기도 시작 전 출시 잡을 취소한다. 원칙으로 먼저 정한 다섯은 §11 의 790 · 792 · 793 · 795 · 797 이다.
- 하류 쪽에서 할 일: 출시 스킬이 plan `--json` 의 `can_release` 를 먼저 읽는다. 스토어 연결 스킬의 새 절을 참고한다.

## 11. 결정 표

결정 번호는 790 부터 815 까지다. 「오너 확인」 칸은 이렇게 읽는다. 확정은 오너가 글자로 답한 것이다. 추천은 이 명세가 권하는 대로 둔 것이고 명세 PR 의 머지가 승인이다. 「추천 — 아스트라와 논의해 선 조치, 오너 사후 확인」은 오너에게 묻지 않고 아스트라와 논의해 먼저 정한 것이고 오너가 나중에 확인한다. ⛔ 는 오너가 답해야 하는 것이고 명세를 머지하기 전에 확인받는다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다른가 |
|---|---|---|---|---|
| 790 | 권한의 모양 | 토큰 종류와 별개인 저장소 단위 권한 목록(`token_grants`), golive `mode=release` 하나만 연다. 버린 안: `kind = release` | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | 같다(이슈가 권한 쪽) |
| 791 | 브라우저 로그인 토큰 | 요청마다 `login_parent:` 사슬의 뿌리 토큰 권한을 따른다. 자기 grant 없음 | 확정 2026-12-23 — 오너: 「부모를 따른다 (Recommended)」 | — |
| 792 | 권한을 거둘 때 | 그 토큰(과 브라우저 후손)이 건 그 저장소의 시작 전 출시 잡(예약 · 대기 · 75 뒤 다음 시도) 취소, 도는 잡은 두고 번호를 알림, 거둔 뒤 75 로 끝난 시도는 다음 시도 없음. 한 트랜잭션 | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | — |
| 793 | grant 토큰의 예약 | `--at` · `--in` 허용, admin 과 같은 검사 | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | — |
| 794 | 토큰 전체 폐기 | `rcm token revoke`(admin 포함)와 기기 삭제의 폐기가 그 토큰(과 브라우저 후손)이 건 시작 전 출시 잡을 취소, 도는 잡은 두고 알림 | 확정 2026-12-23 — 오너: 「admin 도 취소한다 (Recommended)」 | 이슈 밖(새로 넓힘) |
| 795 | grant 가장자리 | admin · worker · 브라우저 토큰, 설정에 없거나 golive 역할 없는 저장소는 거절(2), 두 번은 0 · 한 번만 보임, 폐기 · `pair --replace`(폐기 안 된 토큰 포함) · 행 삭제에서 grant 삭제, 설정에서 사라진 저장소의 grant 는 목록에 표시하고 거둘 수 있음 | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | — |
| 796 | 저장소 신원 | grant 에 설정 url 원문의 sha256 을 적고 요청 때 다르면 권한 없음(닫힌 쪽), 목록 `(url changed)` | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」(아스트라와 논의해 선 조치. 드는 것은 열 하나와 비교 한 번) | 이슈 밖 |
| 797 | `[[notify]]` | 새 사건 없음. 끝 알림을 프리셋 필터 + `RCM_INPUTS.mode` 로 가르는 예를 문서에, 예약 · 시작 알림은 지원하지 않는다고 적음 | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | 다르다: 예약 · 시작 구분은 하지 않는다 |
| 798 | 거절 코드 · 자리 | golive release 문(`server.py:2527` 자리)에서 403 `release_grant_required`, 본문 `repo` · `token`, 문구 `this token (<이름>) cannot go live for <repo>`. review · upload · 초안 · 드라이버의 `admin_required` 는 그대로 | 추천 | 같다(이슈 예 이름) |
| 799 | whoami `release` | 문자열 배열. admin = golive 역할이 있는 설정 저장소 전부, client = 실효 권한, worker = `[]` | 추천 | 같다 |
| 800 | `can_release` | golive plan 202 응답에 bool, CLI `--json` 최상위에 복사, 키 없으면 `null` | 추천 | 같다 |
| 801 | CLI 사람 출력 · 힌트 | 거짓이면 `this token cannot go live: …` 줄, `next:` 줄 생략. 거절 힌트는 `rcm: hint: …`(실패 줄보다 먼저 — 기존 `cli.py:4121-4126` 모양) | 추천 | 다르다: 이슈 예는 실패 줄 → `hint:`(접두어 없음) |
| 802 | `rcm check` token 행 | `name · release: a, b`(client), `name (admin)` 그대로, 키 없으면 `name` | 추천 | 같다 |
| 803 | `rcm token` 명령 · 출력 | 이슈 모양 그대로(`add --release`(여러 번) · `grant NAME release --repo` · `revoke-grant` · `list` 의 마지막 칸 `grants`), revoke · revoke-grant 가 취소 · 도는 잡 번호를 stderr 에, 도는 잡이 남아도 0 | 추천 | 같다 |
| 804 | 권한 출처 기록 | `jobs.release_auth` JSON `{repo, url_sha256, via, holder}` 를 golive release 잡에만, 다음 시도로 넘김. 비밀 해시 · 세대는 두지 않는다 | 추천(아스트라 지적 2 부분 채택) | 이슈 밖 |
| 805 | 직렬화 | `_create_job_tx` · `finish(RETRIED)` 의 쓰기 트랜잭션 안에서 권한 재확인. claim 은 거두기가 같은 트랜잭션에서 취소해 직렬화 | 추천(아스트라 지적 1) | 이슈 밖 |
| 806 | CLI 취소의 알림 | `server_state` `closed_by_cli:<id>` 우편함을 janitor(5초)가 읽어 `_publish_job`. 버린 안: HTTP admin 라우트 · 틈 문서화 | 추천(아스트라 지적 2) | 이슈 밖 |
| 807 | 옛 잡 채우기 | serve 기동 · `rcm token` 이 golive release 의 옛 시작 전 · 도는 잡에 `release_auth`(via admin)를 채운다, 멱등 | 추천 | 이슈 밖 |
| 808 | 역할 프리셋의 저장소 | mode=release 에서 `preset.repo != repo.name` 이면 모든 토큰 409 `role_not_configured` | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」(아스트라 지적 3) | 이슈 밖 — 잘못 적은 기존 설정의 admin 출시가 막힌다 |
| 809 | 웹 | whoami `release` 로 보내기 기준, 403 은 토큰을 지우지 않고 권한을 다시 읽음(401 만 지움), `golive.why.grant` | 추천(아스트라 지적 4) | 같다(요청 1 웹) |
| 810 | 거둔 뒤 75 | 다음 시도 없이 `cancelled` · 새 요약 코드 `release_right_withdrawn` · exit 75 유지 | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」 | 이슈 밖 |
| 811 | doctor | whoami Shape 에 선택 칸 `release: _NAMES`, 판정에는 안 씀 | 추천 | 같다 |
| 812 | 판 | 1.1.0 | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」 | — |
| 813 | 레인 | A · B · C 모두 full | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」 | — |
| 814 | 브라우저 토큰에 직접 grant | 거절(종료 2, 부모 이름을 말한다) — 791 의 귀결 | 추천 | — |
| 815 | 하류 이름 | 명세 머리 인용에서 하류 프로젝트 이름을 가린다, 원문은 레포 밖 | 추천 | — |

코드가 이미 답해서 오너에게 묻지 않은 것(RESOLVED)은 셋이다.

- 75 뒤 다음 시도의 요청자 이름은 사슬 머리에서 복사된다(`store.py:4704-4731`, `requester_name` 은 `:4710`).
- 토큰 폐기는 지금 잡을 건드리지 않는다(`store.py:5254-5258`). 결정 794 가 이것을 바꾼다.
- `rcm token` 은 교체 중 거절과 `database is locked` 를 이미 한 줄과 종료 2 로 처리한다(`cli.py:6456-6476`, `:6516-6518`).

## 12. 격리 반박에서 바뀐 것

1판이라 격리 반박 기록은 아직 없다.

### 12.1 시나리오 작성자 표에서 바꾼 것

§7 의 표는 시나리오 작성자의 표(`scenarios-1.md`)에서 아래를 바꿔 만들었다.

- GL3 · GL10 · GL11 · GL12 · GL14 · GL23: 「오너 답에 따라」 갈리던 결과를 정해진 답(결정 791~795)으로 고쳐 하나만 남겼다. GL12 와 GL23 의 undecided 는 결과로 바꿨다.
- GL28: undecided 를 「설정 오류 그대로이고 문서가 지원하지 않는다고 말한다」로 바꿨다(결정 797).
- GL29: 변이 (c) 「`release` 키 없는 답을 된다로 읽음」은 CLI 와 웹 쪽 일이라 GL39 와 GL40 으로 나눴다. A 에는 (c) 재확인, (e) 재시도, (f) url 변이를 더했다.
- GL22: 「다른 프로세스의 쓰기 잠금」을 더했다. 기록 검색에서 L5.8(`docs/acceptance/reports/2026-09-13-m5l-verify-l5.md:21`)이 나와 흔함으로 본다(F36). 그래서 시나리오 작성자의 셋째 Excluded 줄은 지웠다.
- GL13: 반대 순서(삽입 뒤 거두기)를 더했다. 아스트라 지적 1 의 「두 순서」다.
- 더한 행은 열이다. GL31(거둔 뒤 75, 아스트라), GL32(url, 결정 796), GL33(역할 저장소, 결정 808), GL34(우편함, 결정 806), GL35(옛 잡 채우기, 결정 807), GL36(새 서버의 check 행. 시나리오 작성자의 「표에 넣지 않은 것」 1), GL37(옛 서버의 403. 같은 목록 2), GL38(동시 제출은 하나. 같은 목록 5), GL39, GL40 이다.
- 표의 뒤 두 열(출처 · 축)은 떼었다.

시나리오 작성자의 「표에 넣지 않은 것」 가운데 올리지 않은 것은 다섯이다.

- 옛 빌드(v27)가 v28 DB 를 거절하고 backup 경로를 말한다. 기존 계약이고(`store.py:912-931`, 결정 74) 기존 시험이 잠근다.
- grant 토큰이 자기 예약은 `rcm cancel` 로 취소하고 남의 것은 403 을 받는다. 기존 규칙 `server.py:6648-6664` 그대로이고 바뀌는 코드가 없다.
- 권한이 있는 채 폐기된 토큰은 새 grant 로 되살아나지 않는다. GL9, GL22(폐기된 토큰의 grant 거절), GL23(e) 가 확인한다.
- 설정에서 저장소가 사라진 채 기동하고 `rcm token list` 가 grant 를 보인다. GL15(e) 와 §4.8 의 목록 표시가 확인한다. 목록 글자는 GL21 꼴의 B 단위 시험에서 같이 본다.
- `rcm-ci-connect` 감시기의 token 행은 grant 토큰을 경고하지 않는다. 범위 밖이다(§1.5). 감시용 토큰에 grant 를 주는 길은 막지 않는다. 필요하면 다음 명세에서 다룬다.

## 13. 구현하며 바뀐 것 (Changed while implementing)

아직 없다.
