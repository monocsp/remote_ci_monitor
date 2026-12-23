# M19 작업 명세: golive 출시 권한을 admin 과 나눈다 (이슈 #402)

> 이 문서는 M19 의 작업 명세 4판이다. 3판(`6b664dd8`)을 검증자 둘이 다시 검증했고 이 판은 그 명세 검증 3라운드의 지적을 반영했다. 3라운드의 지적은 심각 0, 중간 2, 낮음 8, 확인 못 함 4 다. 지적과 처리는 §12.4 에 있다. 3판은 2라운드의 지적을 반영한 판이다. 2라운드에서는 2판(`cdf212f8`)을 두 격리 검증자가 다시 반박했다. 그 지적은 심각 2, 중간 6, 낮음 6, 확인 못 함 2 다. 심각 가운데 하나는 두 검증자가 같은 것을 하나씩 낸 것이다. 1라운드와 원인이 같은 지적이 다시 나왔다. 1판과 2판은 PR 이 바꾸는 겉모습(출력, 응답, 표 구조, 문서 문장)을 읽는 기존 시험과 그 PR 의 변이를 죽일 시험을 사람이 하나씩 찾아 그 PR 의 파일 목록(owns)에 적었다. 그래서 찾지 못한 자리가 라운드마다 남았다. 3판은 자리를 하나씩 더하지 않고 그 원인에서 다시 설계했다(§5 · §7, 결정 826). 2라운드의 지적과 처리는 §12.3 에 있고 1라운드의 기록(§12.2)은 그대로 둔다.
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
> 결정 번호는 790 부터 829 까지다. 816~821 은 2판에서, 822~828 은 3판에서, 829 는 4판에서 더했다. M16 §11 은 772 에서 끝나고 열린 명세 PR #401 의 M18 이 773~786 을 쓴다. 787~789 는 M18 의 여유로 비워 둔다. `git grep` 으로 `결정 79x` 와 `| 79x |` 를 찾으면 0건이다. 3판에서 더한 `결정 822`~`결정 828` 과 `| 822 |`~`| 828 |` 도 `git grep -n -F` 로 찾으면 0건이다. 마일스톤 코드 M17 은 쓰지 않고 비워 둔다. `M19` 라는 글자는 `docs/m5y-workplan.md:131`, `:235`, `:545`, `:1330` 에도 있다. 그 글자는 M5y 의 측정 행 ID(M10~M19)이고 마일스톤이 아니다. 시나리오 접두어는 `GL` 이다. 기준 커밋에서 `tools/scenario_trace.py --prefix-usage GL` 은 `no test uses it — free` 라고 답했다. `RG` 는 이미 쓰인다.
>
> 기준 커밋은 `fea2d63bb2d15c38af22c5063592c665356e1c3f` 다. 2026-12-23 의 `origin/dev` 와 같다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. 다만 `PLAN.md` 의 줄은 이 명세 PR 브랜치에 있는 지금 파일의 줄이다. 명세 PR 이 머리에 한 줄을 더해서 25행 뒤의 줄은 `fea2d63b` 보다 한 줄씩 밀렸다. `src/remote_ci_monitor/` 아래의 파일은 `server.py` 처럼 그 폴더부터의 경로만 적는다. 명세 PR 의 브랜치는 `docs/m19-golive-release-grant-workplan` 이다.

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
- 권한을 거두거나 토큰을 폐기하면 그 토큰이 건 시작 전 출시 잡을 같은 DB 트랜잭션에서 취소한다. admin 토큰의 폐기도 같다. 그 토큰에서 나온 브라우저 토큰이 건 잡도 함께 취소한다. 도는 잡은 두고 알린다. 거둔 뒤 75 로 끝난 시도는 다음 시도를 만들지 않는다. 잡에 적는 권한 출처(`release_auth`)는 서버 안의 값이고 잡 JSON, SSE, 알림에는 나가지 않는다(결정 820).
- DB 는 v27 에서 v28 로 오른다. 판을 올리는 그 트랜잭션에서 옛 출시 예약에 권한 출처를 채운다(결정 807 · 817). `/api/status` 의 `schema_version` 은 1, 워커 프로토콜은 2 그대로다. 판은 1.1.0 을 추천한다(결정 812).

## 1. 출처와 오너 결정

### 1.1 이슈의 「바라는 것」 넷

이슈가 바란 것을 좁히지 않고 옮기고 이 계획이 정한 것을 나란히 둔다. 이슈의 원문은 핸드오프 폴더의 `issue-402.md` 에 있다.

| # | 이슈가 말한 것 (요지, 원문은 issue-402.md) | 이 계획이 정하는 것 | 결정 |
|---|---|---|---|
| 1 | 클라이언트 토큰에 «이 저장소의 golive 출시를 걸 수 있다» 권한만 따로. 안: `rcm token add NAME --release REPO` · `rcm token grant NAME release --repo REPO` · `rcm token revoke-grant NAME release --repo REPO` · `rcm token list` 에 `release:REPO`. 문은 «admin 이거나 이 저장소의 출시 권한». 저장소 단위. 이 권한은 golive 출시 요청 하나만 연다(pause · reload · gc · release-hold · 우선순위 · 버전 초안 만들기와 지우기는 admin). 이미 있는 토큰에 붙이는 길. 웹 «Schedule go-live» 도 같은 기준 | 그대로 받는다. 명령 모양은 이슈 안 그대로 | 790 · 795 · 796 · 798 · 803 · 809 |
| 2 | 보내기 전에 안다: whoami 에 `"release": [...]`(admin 은 전부), `rcm release golive --plan` 출력과 `--json` 에 `can_release`, 사람 출력 «this token cannot go live: …» 한 줄, `rcm check` token 행에 권한 | 그대로 받는다 | 799 · 800 · 801 · 802 |
| 3 | 거절 문구가 다음 행동: 403 출시 전용 코드(예 `release_grant_required`), CLI 힌트 한 줄(`_GOLIVE_PLAN_FIRST` 처럼). 예시 두 줄(실패 줄 → `hint:` 줄) | 코드 이름은 이슈 예 그대로. 힌트 줄은 집안 모양 `rcm: hint: …`(실패 줄보다 **먼저**, `cli.py:4121-4126` 과 같다) — 이슈 예와 줄 순서 · 접두어가 다르다 → workplan_diff | 798 · 801 |
| 4 | 누가 걸었는지: 출시 잡에 요청자 이름 · 라벨은 이미 남는다. `[[notify]]` 가 예약 · 시작 · 끝을 다른 잡과 구분해 들을 수 있으면 좋겠다. 이미 구분되면 문서 예시 한 줄 | 끝은 이미 구분된다(§3 F30) → 문서 예시. **예약 · 시작 알림은 이번에 넣지 않는다** — 새 사건을 만들지 않고 문서가 지원하지 않는다고 말한다 → workplan_diff. 오너가 글자로 답한 것이 아니다(결정 797 은 「추천 — 선 조치, 사후 확인」) | 797 |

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
| 5 거두면 그 뒤 403, 예약 잡 처리를 오너가 정하고 문서에 | GL6 · GL10 · GL11 · GL13 · GL31 · GL34 · GL41 |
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

다만 이슈의 요청을 좁히거나 바꾼 결정이 둘 있고 둘 다 오너가 글자로 답한 것이 아니다. 797 은 예약 · 시작 알림을 넣지 않고 801 은 힌트 줄의 순서와 접두어를 바꾼다. §11 의 「오너 확인」 칸에서 797 은 「추천 — 아스트라와 논의해 선 조치, 오너 사후 확인」이고 801 은 「추천」이다. 메인 세션이 최종 보고에서 오너에게 다시 말한다(§12.2 의 A8).

결정 817 도 오너가 글자로 답한 것이 아니다. 817 은 판을 올릴 때 주인을 모르는 옛 출시 예약을 취소하는 결정이다(§4.6). 메인 세션은 2026-12-23 의 채팅 보고에서 오너에게 이렇게 알렸다. «v28 로 올릴 때, 이미 폐기됐거나 없어진 토큰이 걸어 둔 시작 전 출시 예약은 업그레이드 과정에서 취소됩니다 … 운영에 반영하기 전에 운영 DB 를 읽기 전용으로 열어 해당하는 예약이 있는지 확인하고 결과를 먼저 보고드리겠습니다» 오너의 답은 아직 없다. 그래서 §11 의 「오너 확인」 칸은 「추천 — 선 조치, 운영 반영 전 보고 후 진행」이다. ⛔ 로 올리지 않은 이유는 §12.3 의 A7 행에 있다.

### 1.5 이 계획이 하지 않는 것

- 드라이버 라우트(`start` · `confirm` · `abort` · `retry`), `review mode=submit`, `upload mode=upload`, 버전 초안 쓰기는 지금처럼 admin 만 한다(`server.py:2383-2386`, `:2466-2468`, `:2631-2633`, 라우트 `:8070-8077`). 이 권한은 golive `mode=release` 만 연다.
- `[[notify]]` 에 예약 · 시작 사건을 더하지 않는다(결정 797).
- `rcm-ci-connect` 감시기의 `rcm token` 행은 바꾸지 않는다(`src/remote_ci_monitor/skills/rcm-ci-connect/templates/rcm_ci_watch.py:1317-1341`). 그 행은 admin 토큰만 경고한다(§12.1).
- 설정 변경(저장소 url 이나 역할의 변경, `rcm reload`)은 이미 건 시작 전 출시 잡을 훑지 않고 그 잡이 75 로 끝난 뒤의 다음 시도도 막지 않는다. url 비교는 서버가 설정을 아는 두 곳, 곧 문과 `_create_job_tx` 재확인에서만 한다(결정 818). 이 동작은 GL31 (c) 가 잠근다.
- 기기 삭제 확인 창(`_device_jobs`, `store.py:7000`)에는 취소될 출시 예약을 보이지 않는다. 기기 삭제는 M5z 의 확인 계약을 따른다. 보인 잡과 지금 잡이 같아야 한다는 계약이고(`store.py:7007-7010`) 이번에 바꾸지 않는다. 취소된 예약은 큐와 알림에 남는다(§9).
- `rcm pair --replace` 로 창을 여는 명령의 출력은 바꾸지 않는다. 교체는 나중에 기기가 코드를 쓸 때 서버에서 일어난다(`pairing.py:769`, `:995`). 그때 grant 가 지워지고 예약이 취소된다는 것은 문서가 말한다(§4.11).
- 옛 백업으로 DB 를 복원하는 일은 코드로 막지 않는다. 마이그레이션 전의 `.bak` 를 포함해 옛 백업을 복원하면 거둔 grant 와 훑기가 취소한 예약이 백업 때 모습 그대로 돌아온다. store 는 복원을 알지 못한다. 대신 운영 문서의 복원 절이 복원 뒤에 볼 것을 말한다(결정 825, §4.11 의 PR B).
- 권한을 거둬서 `cancelled` 로 닫힌 마지막 시도의 산출물은 고치지 않고 문서에 적는다(결정 828). 그 시도는 로컬 레인에서 산출물 묶음이 없다. 다음 시도가 있을 줄 알고 묶음을 모으지 않았기 때문이다.
- 운영 데이터는 읽지 않았다. 필요한 운영 숫자가 없다.

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 레포) | PR A · B · C(§5). 명세 PR 이 `PLAN.md` 에 더한 것은 셋이다: 머리의 v2.24 문단(`PLAN.md:25`), 마일스톤 목록의 M19 줄(`:692`), 결정 번호 안내 문장의 「790~829 는 …」 구절(`:815`). 머리 판 번호(`:1`)도 바꿨다. 구현 PR 이 고치는 줄은 셋이다: API 표의 `GET /api/whoami` 행(`PLAN.md:273`)과 보안 절의 토큰 문장(`:254`)은 PR A, 웹 UI 절의 「401/403 만 저장값 삭제」 구절(`:554`)은 PR C 다(§4.9) |
| 하류 프로젝트 | 자기 출시 스킬이 plan `--json` 의 `can_release` 를 먼저 읽게 고친다. 그 레포의 일이고 이 계획은 템플릿과 문서의 예만 준다 |
| 오너 | 레인을 확인했다(결정 813, 2026-12-23). 배포한 뒤 빌드 머신에서 `rcm token grant <다른 컴퓨터 토큰> release --repo <repo>` 를 한 번 돌린다. 서비스 venv 의 rcm 으로 돌리고 `--config` 는 하위 명령 앞에 둔다. 그 밖에 사람 손은 들지 않는다. 다른 컴퓨터의 `client.toml` 은 그대로다 |

이 명세는 M5s 명세의 한 문장을 넓힌다. 그 문장이 적힌 곳은 `docs/m5s-workplan.md:130`(「릴리스 경로의 되돌릴 수 없는 모드는 admin 토큰」)과 `:209`(「admin 이 아니면 403 `admin_required`」)다. 조용히 뒤집지 않고 결정 790 · 798 로 적는다. 얼린 M5s 명세는 고치지 않는다.

## 3. 실측과 코드 제약

기준 커밋은 `fea2d63b` 다. 1판부터 4판까지 쓰면서 운영 데이터는 읽지 않았고 시험도 돌리지 않았다. 이 단계는 코드를 쓰지 않는다. 오른쪽 칸은 그 사실이 설계에 미치는 것이다. 본문은 「F4」처럼 번호로 가리킨다.

### 출시 문과 그 앞뒤

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F1 | `release_golive` 는 `server.py:2490-2552` 다. 검사 순서는 이렇다. 본문이 dict 인가(400) → `_release_gate`(프로파일이 없으면 404 `:1956-1965`, 409 `setup_incomplete` `:2138-2151`) → `_role_preset`(409 `role_not_configured` · `unsafe_preset` `:2153-2176`) → `_version_for_body` · build_name · ref · mode · platform(400) → schedule 모음 `:2514-2516` → plan 모드이면 시각의 400 검사 뒤에 제출 `:2517-2526` → 문 `:2527-2528` → `_check_golive_plan` `:2529-2533`(409 표 `:2555-2626`) → `_golive_lock` 안에서 `golive_running` `:2534-2549` → `_release_submit` `:2550-2552`. 문의 코드는 `if not token.admin: raise ApiError(403, "going live needs an admin token", code="admin_required")` 다 | 새 문은 같은 곳에 둔다. 그래서 권한 없는 토큰은 plan 상태(409)를 알 수 없다(GL1). 400 · 404 · `setup_incomplete` 는 지금도 문 앞이라 그대로 둔다. admin 이 아닌 토큰도 오늘 그 답을 받는다 |
| F2 | 라우트 `server.py:8058-8068` 은 `require_client_token` 뒤에 `release_golive` 를 부른다. `require_client_token` 은 Bearer 만 받고 워커 토큰을 403 `worker tokens cannot use the client API` 로 거절한다(`:1885-1890`). Basic 은 쓰기에 없다(`:1858-1861`) | 워커 토큰은 문 이전에 막힌다(GL9) |
| F3 | 같은 `admin_required` 를 내는 곳이 더 있다. review `mode=submit` `server.py:2382-2386`, upload `mode=upload` `:2466-2468`, 버전 초안 `_need_admin` `:2630-2633`(라우트 `:8080-8100`), 드라이버 `:8070-8077`(`require_admin`, 문구 `admin token required`)이다 | 이번에 건드리지 않는다. 이슈 요청 1 이 「golive 출시 요청 하나만」이라고 범위를 정했다 |
| F4 | `_release_submit`(`server.py:2248-2284`)은 `requester_label = f"store:{token.name}"`(`:2269`)로 `submit(…, via_release_route=True)` 를 부른다. 응답은 지금 보내면 202, 예약이면 201(`not_before` · `start_deadline` · `timezone`)이다 | 요청자 이름과 라벨은 이미 남는다(이슈 요청 4) |
| F5 | `POST /jobs` 를 막는 `_refuse_golive_release` 는 `server.py:5264-5283` 이다. 누가 보내든 409 `release_route_required` 다 | 그대로 둔다 |
| F6 | `_role_preset`(`server.py:2153-2176`)은 프로파일이 적은 이름으로 프리셋을 찾을 뿐 `preset.repo == repo.name` 을 보지 않는다. git_ref 제출은 `self.config.repo(preset.repo)`(`server.py:6062`)로 프리셋의 저장소를 쓴다. 설정 검증(`config.py:1823-1841` 등)도 역할 프리셋의 `repo` 를 보지 않는다. 아스트라 지적 3 이 말한 대로다 | A 의 grant 가 프로파일 A 의 golive 역할이 가리키는 B 의 프리셋을 돌릴 수 있다. 결정 808 이 막는다 |
| F7 | golive 역할은 선택이다. `RELEASE_REQUIRED_ROLES = ("plan", "upload", "review")`(`config.py:252`)이고 역할 목록 `RELEASE_ROLES` 는 `:251` 이다. 아스트라 지적 3 의 둘째 문장이 말한 대로다 | grant 대상은 「프로파일에 golive 역할이 있다」(`RepoConfig.release.preset_for("golive")`, `config.py:321`)로 검증해야 한다. 「릴리스 프로파일이 있다」로는 모자란다 |

### 토큰 저장

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F8 | `DB_VERSION = 27` 이다(`store.py:102`). `tokens` DDL 은 `store.py:389-400` 이고 열은 name(PK), sha256(UNIQUE), admin, created_at, revoked_at, kind, pool, pair_id, paired_host, paired_addr 다. `tokens_pair_id` 는 `:401` 에 있다. `_TOKEN_COLS` 는 `:1080-1082`, `TokenInfo` 는 `:1085-1099` 다(frozen dataclass, `sha256` 은 compare 와 repr 에서 빠진다). 종류는 client · admin · worker 셋이고 권한 목록은 없다 | 권한을 담을 표를 v28 이 새로 만든다(§4.1) |
| F9 | `_MIGRATIONS` 는 `store.py:588-808` 이고 27 이 마지막이다(`:801-807`). `migrate`(`:1552-1595`)는 `1 ≤ version < DB_VERSION` 이면 먼저 `backup/rcm.sqlite3.v<old>.bak` 를 만든다(`:1560-1561`, `_backup_before_migration` `:1597-`). 그다음 번호마다 BEGIN IMMEDIATE 를 열고 `_already_added` 로 이미 있는 열을 건너뛰고(`:1585-1586`, `:1180-1193`) `user_version` 을 갱신한다. 새 DB 는 `_SCHEMA_V1` 를 한 번에 만든다(`:1564-1579`). 옛 빌드가 새 DB 를 열면 `StoreError(newer_database_message(...))` 다(`:1594-1595`). 그 문장은 `:912-931` 에 있고 backup 의 가장 높은 파일을 가리킨다 | v28 은 `_MIGRATIONS[28]` 에 CREATE TABLE IF NOT EXISTS 와 ALTER ADD COLUMN 을 넣고 `_SCHEMA_V1` 에 같은 것을 넣는다. 둘 다 멱등이다 |
| F10 | 토큰을 읽는 함수는 `add_token` `store.py:5066-5086`, `verify_token` `:5103-5116`, `_token_is` `:5118-5129`, `token_is_current` `:5131-5138`, `_parent_alive` `:5140-5163`, `list_tokens` `:5175-5177`, `token_row` `:5179-5183` 이다. `verify_token` 은 폐기되지 않은 행 전부를 compare_digest 로 견주고 브라우저 토큰이면 `_parent_alive` 를 본다. `_parent_alive` 는 `login_parent:<name>` 행의 `{name, sha256}` 를 깊이 `LOGIN_PARENT_DEPTH = 8`(`:113`)까지 따라간다. 짝지은 토큰은 브라우저 토큰이 아니다(`:5149-5153`) | 실효 권한 판정(§4.2)이 `_token_is` 와 `_parent_alive` 를 쓴다 |
| F11 | `revoke_token`(`store.py:5254-5258`)은 `revoked_at` 만 적고 잡은 건드리지 않는다. 부르는 곳은 CLI `cli.py:6511-6515`, 기기 삭제 `store.py:7011-7014`(client, 같은 트랜잭션)와 `:7066`, 드라이버 토큰 `release_driver.py:328` 이다. 행을 지우는 `delete_token_row` 는 `store.py:7199-7201` 이다(교체의 자기 토큰). `add_paired_token(replace=True)`(`store.py:5232-5240`)은 폐기 여부와 무관하게 같은 이름 · 같은 kind 행의 sha256 · created_at 을 바꾸고 `revoked_at=NULL` 로 둔다. 아스트라 판정 6 이 말한 대로다. 브라우저 토큰을 다시 내는 `add_browser_token`(`store.py:5462-5466`)도 같은 이름 행을 UPDATE 로 되살린다 | 이름에 묶인 grant 는 폐기 · replace · 행 삭제에서 지워야 한다(결정 795). 브라우저 토큰 행에는 grant 가 없다(결정 791 · 814) |
| F12 | 이름은 폐기 뒤에도 행이 점유한다(`TokenNameTaken`, `store.py:1102-1103`). 같은 이름에 새 비밀이 드는 길은 F11 의 `add_paired_token(replace=True)` 와 `add_browser_token` 둘뿐이다 | 잡의 권한 출처는 holder 를 이름으로 적는다. 이름으로 충분하다(결정 804, §4.1) |
| F13 | 브라우저 로그인 토큰은 `login_ticket_issue`(`server.py:1900-1920`)가 낸다. 부모가 admin 이면 admin, 아니면 client 다. 부모가 워커여도 client 다. 이름은 `<부모>-web` 이고 `parent_sha = asker.sha256` 이다. 교환은 `redeem_login_ticket`(`store.py:5359-5400`)과 `add_browser_token`(`:5419-5482`)이 하고 `login_parent:` 행에 부모 이름과 sha 를 적는다. 표를 청하는 라우트는 `POST /api/login-tickets`(`PLAN.md:304`)와 워커의 `POST /worker/login-ticket`(`PLAN.md:306`)이다 | 「부모를 따른다」(결정 791)는 요청마다 `login_parent:` 사슬의 뿌리 토큰(브라우저 토큰이 아닌 토큰)의 grant 를 본다는 뜻이다. `-web` 접미사는 보지 않는다(아스트라 판정 2). 워커가 뿌리면 grant 가 없다. 워커에는 grant 를 줄 수 없다 |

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
| F22 | whoami 의 답을 실서버로 받아 사전째로 견주는 시험은 **열한 곳**이다. `tests/test_client.py:181`, `tests/test_here_route_m12.py:171`, `:316`, `:318`, `tests/test_login_link_m8.py:98`, `:147`, `tests/test_pairing_server.py:1604`, `:1703`, `tests/test_server.py:188`, `tests/test_server_m3.py:378`, `:450-454` 다. `:1703` 은 `assert seen["while"] == (200, {"name": name, "admin": False, "kind": "client"})` 로 드라이버 client 토큰의 200 답을 잠근다. 2판이 「401 확인」이라 한 것은 틀렸다(검증 r2 A2). 문서 잠금도 하나 더 있다. `tests/test_docs_m12_summary.py:61-62` 는 `PLAN.md` 의 `GET /api/whoami` 행에 `{name, admin, kind}` 글자가 있어야 한다. 실서버의 whoami 를 상태 코드나 비밀만 보는 시험은 그대로 통한다. `tests/test_cancel_capability.py:447`, `tests/test_e2e_handover.py:1020`, `tests/test_e2e_leave_m10.py:145`, `tests/test_install_m8.py:759`, `tests/test_worker_api.py:669-670`, `tests/test_here_route_m12.py:262-280`, `tests/test_devices_m5z.py:952`, `:956`, `tests/test_knock_server.py:277` 다. 가짜 서버 route 로 답을 넣는 시험(`tests/test_doctor_cli.py:137`, `tests/test_cli_check_m14.py:110` 등)도 그대로 통한다. `tests/test_here_route_m12.py:163-173` 은 `store.list_tokens` 가 터져도 whoami 가 200 이어야 한다 | PR A 가 열한 곳과 문서 잠금 하나를 새 키에 맞게 고친다. 여섯 시험 파일과 문서 잠금 시험 하나는 모두 A 의 owns 다. whoami 의 `release` 계산은 `list_tokens` 를 부르지 않는다 |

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
| F33 | 문서에서 golive 출시를 admin 이라고 말하는 문장은 아래와 같다. `docs/configuration.md:541`(라우트 표의 `POST …/release/golive` 행, `client token; **admin for `mode = release`**`), `:606`(`admin_required` 목록), `:639`(`release` (admin)), `docs/release-contract.md:439`(6절 «Schedule go-live» area (`golive`, `mode = release`, admin token)), `docs/commands.md:39`(«(admin)»), `:59`(`rcm token` 행), `docs/commands.ko.md:38`(«(관리자)»), `:58`(`rcm token` 행), `docs/usage.md:1539-1540`(«and only with an admin token»), `docs/usage.ko.md:1446-1447`(«admin 토큰이 있을 때만 열린다»). `docs/configuration.md:604` 의 `release_route_required`(«admin included»)는 M19 뒤에도 참이라 그대로 둔다. 문서 잠금 `tests/test_docs_m5s.py:388`, `:462`, `:514` 는 6절의 첫 두 문장만 잠근다. 라우트 문서 잠금 `tests/test_server_release_versions.py:1456-1458` 의 패턴에는 golive 행이 없다. 위 문장들을 글자로 잠근 시험은 없다 | 잠긴 두 문장은 바뀌지 않는다. 나머지 문장은 §4.11 이 고친다. `:541` 은 A 가 고친다(GL41) |
| F34 | `src/remote_ci_monitor/skills/rcm-store-connect/SKILL.md:56`, `:395-408`, `:450-458` 에는 golive plan 을 프로젝트 쪽에서 읽는 예가 없다. `can_release` 를 읽을 곳이 템플릿에 없다. `skills/rcm-store-connect/templates/` 의 파일(`release_golive.sh` 등)은 잡 스크립트이고 세션 스킬이 아니다 | 「plan 의 `can_release` 를 읽는 예」는 SKILL.md 에 한 절로 둔다(§4.11) |
| F35 | 교체(M9)에서는 `handover.py:1319` 가 `db_version` 을 실어 보내고 `:1068` 이 사본을 `DB_VERSION` 으로 검증한다. 설정도 함께 간다. `handover.py:1418` 이 `server.toml` 을 싣고 새 메인의 `become.py:966-996` 이 그것으로 자기 `server.toml` 을 쓴다. 합치기(merge)는 예약된 잡이 있으면 409 `merge_has_scheduled` 이고(`coordinators.py:533-541`) 기다리는 쪽도 `scheduled == 0` 일 때만 진행한다(`:584-594`) | grant 표, 잡의 `release_auth`, 저장소 url 이 함께 옮겨 가므로 새 메인의 판정은 옛 메인과 같다. 새 메인에서 나중에 설정을 바꾸면 reload 와 같다(결정 818). 합치기는 시작 전 출시 예약이 남은 채로 일어나지 않는다. grant 는 받는 메인으로 옮겨 가지 않으므로 그쪽에서는 권한이 없다(닫힌 쪽). 결정 825 |
| F36 | 기록 검색(edge-scope)을 했다. `git log --grep="database is locked"` 는 1dea3ce3 · 2d9f8c7c · 64b4f81d 를 찾는다. `docs/acceptance/reports/2026-09-13-m5l-verify-l5.md:21` 의 L5.8 이 `rcm token add` 를 다른 프로세스의 쓰기 잠금 아래에서 돌려 `rcm: database is locked` 와 종료 2 를 확인했다. `LOGIN_PARENT_DEPTH` 와 「캐시된 app.js 와 되돌린 서버」는 git log 와 CHANGELOG 에서 0건이다 | 쓰기 잠금은 한 번 다룬 일이라 「흔함」으로 보고 행(GL22)에 넣는다 |
| F37 | 새로 쓸 이름을 grep 으로 확인했고 모두 0건이다. `token_grants` · `release_auth` · `release_grant_required` · `can_release` · `revoke-grant` · `ReleaseRightGone` · `release_right_withdrawn` · `closed_by_cli:` · `golive.why.grant` · `grant_release` · `revoke_release_grant` · `withdraw_release_rights` · `backfill_release_auth` 다. `release_grants` 는 `tests/test_ci_release_workflow.py:119` 의 함수 이름 `test_tag_release_grants_contents_…` 안에만 있고 다른 식별자다. 2판의 새 이름 `ReleaseRight` · `ReleaseGrant` · `Withdrawal` · `GrantRefused` · `GrantNotFound` · `grant_release` · `revoke_release_grant` · `list_release_grants` · `revoke_token_report` · `_release_right_tx` · `_release_auth_valid_tx` · `_withdraw_release_rights_tx` · `_backfill_release_auth_tx` · `_golive_release_allowed` 와 `add_token` 의 인자 `grants=` 도 `src` · `tests` · `scripts` · `tools` 에서 0건이다. 1판의 `withdraw_release_rights` · `backfill_release_auth` 는 `_…_tx` 이름으로 바꿨다 | — |
| F38 | 운영 숫자는 쓰지 않는다. 필요한 측정값이 없다(—) | — |

### 2판에서 더한 사실

2판을 쓰면서 더한 행이다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F39 | DB 판 27 을 글자로 잠근 시험은 열다섯 자리다. `tests/test_frozen_m13.py:24`, `:32`, `tests/test_here_route_m12.py:323`, `tests/test_irreversible_hold_m5tb.py:144`, `:145`, `tests/test_job_link.py:239`, `tests/test_pairing_server.py:100`, `tests/test_reuse_submit_m11.py:511`, `tests/test_routing_m7.py:1096`, `tests/test_schedule_m5s.py:192`, `:246`, `tests/test_store_m5n.py:199`, `tests/test_store_m5p.py:357`, `tests/test_store_migration_releases.py:80`, `tests/test_store_versions.py:86`. `tests/test_docs_m5tc.py:136` 의 「Database v27」 는 CHANGELOG `[0.13.0]` 절을 읽는다(`_m5tc_section` `:511-516`) — M19 가 건드리지 않는다 | PR A 가 `DB_VERSION` 을 28 로 올리면 열다섯 자리가 A 의 head 에서 빨개진다. PR A 의 owns 다(§5) |
| F40 | 잡 JSON 은 손으로 키를 적는 세 함수가 만든다. `queue_row_json`(`core/status.py:314`), `recent_json`(`:408`), `scheduled_json`(`:482`). `GET /jobs/N` 은 `job_view`(`server.py:4749-4777`)가 이 셋을 부르고 알림의 `url` 본문도 `recent_json`(`notify.py:259`, `:297`)이다. `Job` 을 통째로 직렬화하는 곳은 없다(`asdict` 는 `shelf_server.py:340` · `worker_launch.py:416` 뿐). 큐 행과 최근 행의 키 집합은 `tests/test_compat_m5e.py:161`, `:168` 이 잠근다 | `release_auth` 를 `Job` 에 넣지 않고 세 함수에도 넣지 않으면 wire 는 그대로다(결정 820). `core/model.py` 는 고치지 않는다 |
| F41 | `finish(RETRIED)` 를 부르는 곳은 둘이다. 로컬 레인 `worker.py:790-816` 은 `finish` 가 참이면 넘긴 `oc.state` 로 워크스페이스 보존을 정한다(`:816`). 거절이면 `_close_cancelled_before_start`(`worker.py:568-591`)가 `cancelling` 인 잡만 `exit_code=None` 과 `cancel_outcome` 으로 닫는다. 원격 `remote_workers.py:1819-1859` 는 참이면 넘긴 `state` 를 `{"job_id", "state"}` 로 답한다(`:1859`). 거절이면 `cancelling` 일 때만 `cancelled` 로 다시 닫고 아니면 409 다(`:1833-1853`). 원격 답의 `state` 는 이미 `cancelled` 일 수 있다(`:1838`). Python 워커는 이 답을 버리고(`remote_worker.py:1023-1025`) Rust 워커는 409 `job_closed` 의 `state` 만 읽는다(`rust/rcmw/src/worker.rs:3623`). Rust 의 `finish`(`rust/rcmw/src/client.rs:550`)는 답 본문을 `Option<Value>` 로 돌려줄 뿐이다. 상태를 읽는 곳은 409 `job_closed` 갈래뿐이고(`rust/rcmw/src/sender.rs:871-874`, `:984`, `rust/rcmw/src/worker.rs:3623`) 200 답의 `state` 값은 읽지 않는다 | 기존 「finish 거절」 길은 결정 810 의 요약 코드와 exit 75 를 잃는다. 그래서 닫기는 store 안에서 하고 부르는 둘이 실제 끝 상태를 다시 읽는다(결정 816). 답의 키와 값의 집합은 그대로다. Rust 워커는 고칠 것이 없다(§4.4 「부르는 쪽」) |
| F42 | `Store._write()`(`store.py:5262-5275`)는 이미 열린 트랜잭션이면 그 안에서 같이 가고 아니면 BEGIN IMMEDIATE 를 연다. `revoke_token` 을 부르는 곳 가운데 기기 삭제 둘(`store.py:7012`, `:7066`)은 BEGIN IMMEDIATE 안이고 CLI(`cli.py:6512`)와 드라이버(`release_driver.py:328`)는 밖이다. `add_paired_token(replace=True)` 는 한 UPDATE 다(`store.py:5232-5240`). 시험 `tests/test_pairing_server.py:197-219` 가 그 호출의 쓰기 문장(UPDATE · INSERT · DELETE)이 정확히 하나인지 본다. 변이 `pair-replace-two-statements`(`scripts/mutcheck.py:10854-10868`)의 앵커는 12칸 들여쓴 `cur = conn.execute(` 다. `finish` 의 `if state == RETRIED:` 두 줄(`store.py:4626-4627`)은 변이 `m5s-retry-overrides-cancel`(`scripts/mutcheck.py:3699-3702`)의 앵커다 | 토큰 쓰기와 훑기는 `_write()` 하나로 묶는다(결정 819). replace 를 `with` 로 감싸면 앵커 들여쓰기가 바뀌므로 A 가 다시 건다. 훑기는 찾은 행이 있을 때만 쓴다 — grant 도 잡도 없는 교체는 쓰기 문장이 하나 그대로다 |
| F43 | golive 출시 잡을 설정 없이 가르는 근거: 역할별 mode 표 `RELEASE_MODES`(`server.py:375-379`)에서 `"release"` 는 golive 하나뿐이다. 릴리스 라우트의 잡은 `requester_label = "store:<토큰 이름>"`(`server.py:2269`)이다. `POST /jobs` 는 label 을 본문에서 받으므로(`server.py:5011`) label 만으로는 가를 수 없다. golive 출시는 v28 전까지 admin 만 걸 수 있었다(`server.py:2527-2528`). git_ref 잡의 `source_json` 에 저장소 이름이 든다(`store.py:1644-1647`) | 옛 잡 채우기를 설정 없이 마이그레이션 안에서 한다(결정 807 · 817): mode `release` · label `store:<요청자>` · 요청자 행이 admin. 3판에서 결정 823 이 조건을 더했다(§4.6 · F55) |
| F44 | `migrate`(`store.py:1552-1595`)는 판마다 BEGIN IMMEDIATE 하나에서 `_MIGRATIONS[target]` 를 돌린다(`:1581-1592`). 새 DB 갈래는 같은 트랜잭션에서 Python 함수(`_write_seed`, `:1574`)도 부른다 | v28 의 채우기를 그 판의 트랜잭션 안에서 Python 으로 한다. 따로 부르는 곳(serve · `rcm token`)이 없다 |
| F45 | 웹이 토큰을 잊거나 바꾸는 자리는 다섯이다. 링크 교환 `app.js:6212`, 거절 `tokenRejected` `:6314`, whoami 401 · 403 `:6361`, 「잊기」 `:6405`, 다른 탭 `:6419` 다. 넷은 `state.admin = false` 를 두고 `:6361` 은 두지 않는다. `verifyToken` 의 `.catch`(`:6366-6371`, 네트워크 오류)는 `state.token = tok` 로 토큰을 받아들이면서 `state.admin` 을 그대로 둔다. 그 토큰이 앞의 토큰과 다르면 앞 토큰의 admin 이 남는다. 설정은 `:6363` 하나다. 서버는 어느 경우든 권한을 다시 판정해 403 을 낸다 | 2판은 다섯 자리에서 `state.release = null` 을 두면 틈이 없다고 했는데 `.catch` 갈래가 빠졌다. 결정 827 이 `.catch` 의 토큰 바뀜 갈래와 `:6361` 을 닫는다. 효과는 화면뿐이다 |
| F46 | `PLAN.md:554` 의 「`GET /api/whoami` 로 확인, 401/403 만 저장값 삭제」는 whoami 확인의 답을 말한다(`verifyToken` `app.js:6356`, `:6361`). golive 쓰기의 403 은 그 문장 밖이다. 그래도 같은 절이 「403 은 지운다」로 읽힌다. `PLAN.md:273` 도 「401 이면 UI 가 저장 토큰을 지운다」다 | PR C 가 `:554` 에 golive 403 예외 한 구절을 더한다(§4.9). 결정 809 와 PLAN 이 어긋나지 않는다 |
| F47 | Rust 워커는 whoami 를 `Value` 로 읽고(`rust/rcmw/src/client.rs:496-497`) `name` 만 쓴다(`worker.rs:3032-3044`). `rcm-ci` 는 `rust/` 가 그대로인 full 판에서 `RCM_SKIP_RUST=1` 로 Rust 시험을 건너뛴다(`scripts/ci/rcm-ci.sh:672-676`). Rust 시험 모듈은 `pytestmark = skipif(not rust_tool.AVAILABLE …)` 꼴이다(`tests/test_e2e_pair_rust_m13.py:28`) | PR A 는 `rust/` 를 건드리지 않으므로 GL30 의 Rust 부분은 A 의 CI 에서 건너뛴다(약한 행). 행에서 Rust 를 뺀다(§12) |
| F48 | 1판이 열어 보지 않은 줄을 열었다. `handover.py:1319`(`"db_version": store_mod.DB_VERSION`), `:1068`(`_verify_copy(dst, store_mod.DB_VERSION)`), `cli.py:5316-5331`(`_print_check_json`, `check_version` 1), `store.py:7199-7201`(`delete_token_row`), `docs/operating.md:2310`(「Removing a device or revoking its token?」), `:2055`(「After `rcm pair --replace`」), `cli.py:4084-4091`(golive plan `--json` · 「left no golive-plan.json」), `server.py:528`(`_redact_url`) 모두 1판의 말과 같거나 이 판에서 고쳤다 | — |

### 3판에서 더한 사실

3판을 쓰면서 더한 행이다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F49 | `rcm token list` 의 머리줄과 행 꼬리를 글자 그대로 잠근 시험이 있다. 출력은 `cli.py:6494-6510` 이다. `tests/test_cli_pair.py:793` 은 머리줄이 `[name, kind, created, revoked, pool, paired, from]` 와 같아야 하고 `:795-797` 은 `split()[3:]` 꼬리가 옛 꼴과 같아야 한다. `tests/test_cli_m5b2.py:181` 은 머리줄이 `[*HEADER, "pool", "paired", "from"]` 와 같아야 하고 `:210` 은 `row[header.index("pool"):] == [DASH, DASH]` 다. `:209`(`len(row) == len(header) - 1`)는 머리줄과 행이 한 칸씩 함께 늘어서 그대로 통한다. 포함 여부만 보는 읽기(`tests/test_token_list_dead_browser.py:71-73`, `tests/test_cli_m5b2.py:194-201`, `:229-231`, `tests/test_follow_cli.py:809`, `tests/test_follow_rules.py:173`, `tests/test_docs_m5tc.py:474`, `:545`, `:742`)는 그대로 통한다. `scripts/acceptance/m5tc_live.sh:1601` 은 CI 밖이다 | `grants` 칸을 더하면 PR B 의 head 에서 다섯 단언이 빨개진다. 두 파일을 B 의 owns 에 넣는다(§5). 칸은 이슈가 바란 대로 `list` 에 둔다. `list --grants` 같은 따로 된 출력은 버렸다(이슈 요청 1 은 `rcm token list` 에 `release:REPO`) |
| F50 | 명령 문서 잠금. `tests/test_docs_front_door.py:178-198`(`rcm_tree`)이 파서를 걷고 `:235-250` 이 하위 명령마다 `docs/commands.md` · `docs/commands.ko.md` 의 행이 있는지, 그 행의 첫 두 칸이 옵션을 모두 대는지 본다. `:254-262` 는 거꾸로 첫 칸의 옵션이 정말 있는지, `:159-171` 은 두 언어의 첫 칸이 같은지 본다. `named_options` 는 백틱 안의 `--옵션` 만 센다(`:201-205`). 위치 인자 `release` 는 옵션이 아니다. 파서를 걷는 다른 시험(`tests/test_follow_rules.py:45-69`, `tests/test_guard_production.py:842-845`, `tests/test_acceptance_m5tb_live.py:563`, `tests/test_docs_m5s.py:282-286`)은 파서에서 바로 읽어서 그대로 통한다 | PR B 는 `docs/commands.md:59` 와 `docs/commands.ko.md:58` 의 첫 칸에 `rcm token add NAME [--admin\|--worker] [--release REPO]`, `rcm token grant NAME release --repo REPO`, `rcm token revoke-grant NAME release --repo REPO` 를 **두 언어에 글자 그대로 같게** 적는다. `--repo` 가 빠지면 B 의 head 가 빨갛다(검증 r2 B4) |
| F51 | `jobs` 표의 열을 끝에서부터 자리로 잠근 시험이 넷이다. `tests/test_irreversible_hold_m5tb.py:173`(`tuple(cols[-len(V26_JOB_COLUMNS):]) == V26_JOB_COLUMNS`), `tests/test_job_link.py:242`(`[-27:-18]`), `:243`(`[-18] == "keep"`), `tests/test_schedule_m5s.py:215`, `tests/test_store_m5n.py:209`(`[-25:-18]`) 다. `git grep -l -e 'table_info(jobs)' -- tests` 가 찾은 열한 파일 가운데 나머지는 이름이나 집합으로 본다. 판을 내렸다가 다시 올리는 시험(`tests/test_store_m5n.py:248`, `tests/test_store_m5p.py:379-380`, `tests/test_irreversible_hold_m5tb.py:137-145`)은 다시 붙인 열이 끝에 오므로 그대로 통한다 | `release_auth` 를 끝에 붙이면 넷이 A 의 head 에서 빨개진다. 네 파일은 이미 A 의 owns 다(F39). 자리 숫자를 한 칸씩 옮긴다 |
| F52 | `tests/test_routing_m7.py:1540-1584` 의 `test_r2_6` 은 `tests/fixtures/db_v0_16_0_schema.sql` 로 DB 를 만들고 `PRAGMA user_version = DB_VERSION` 을 찍는다. 그래서 마이그레이션이 돌지 않는다. 그다음 `create_job` 과 `record_routing` 을 부르고 `sqlite_master` 전체가 그대로인지 본다(`:1559`, `:1579`). 그 픽스처에는 `jobs.release_auth` 도 `token_grants` 도 없다. `_create_job_tx` 의 INSERT 는 열 28개를 글자로 적는다(`store.py:3139-3145`). 그 둘레에 변이 앵커 `job-for-gone-worker`(`store.py:3119`)가 있다. `INSERT INTO jobs` 는 이 함수와 `_next_attempt_tx`(`store.py:4733-4795`) 둘뿐이다 | INSERT 가 `release_auth` 를 늘 적으면 이 시험이 빨개지고 픽스처를 다시 만들어야 한다. 결정 822 는 INSERT 를 그대로 두고 값이 있을 때만 UPDATE 한다 |
| F53 | `_MIGRATIONS` 의 모양을 `tests/test_store_m5h.py:286-295` 가 잠근다(문자열 튜플). `tests/test_offline_gc.py:240` 은 `_MIGRATIONS[DB_VERSION]` 을 실패하는 문장으로 바꾼다. 새 스키마를 다 가진 DB 에 판 번호만 `DB_VERSION - 1` 로 찍고 여는 시험이 셋이다(`git grep -l -F 'DB_VERSION - 1' -- tests`): `tests/test_cli_serve_refusal.py:44-52`(쓰임 `:64-81`), `tests/test_setup_cli.py:277`, `:291`, `tests/test_store_m5i.py:179-195` | 채우기 훅은 `_MIGRATIONS` 밖, `migrate` 안의 `target == 28` 자리에 둔다(F44). 판 28 의 문장은 이미 v28 구조가 있는 DB 에서도 멱등이어야 한다(GL20 의 마지막 갈래). 훅은 그 판의 문장들 **뒤**에 돌아서 `test_offline_gc.py:240` 의 실패 주입과 어긋나지 않는다 |
| F54 | 요약 코드와 i18n 의 잠금. `tests/test_outcome.py:48` 의 `PLAUSIBLE` 은 `:259` 에서 `set(PLAUSIBLE) == set(CODES)` 로 잠긴다. `:590` 은 모든 코드가 `i18n.js` 의 두 언어에 한 번씩 있어야 한다. `tests/web/i18n.test.js:27-31` 은 두 언어의 키 집합이 같아야 하고, `:58-90` 은 모든 키를 `args`(`repo` `:69`, `code` · `attempt` · `max` `:76`)로 그려 `undefined` 가 없어야 한다. `:312-376` 은 한국어 문장을 `CATALOGUE_ARGS`(`:284-299`)로 그려 괄호 조사(`:324-330`), 「잡」(`:332-340`), 「스텝」 꼴(`:342-349`), 장식 기호(`:351-363`), 합쇼체 아닌 종결(`:365-376`)이 없어야 한다. `retries_exhausted` 는 `core/outcome.py`, `i18n.js`, `worker.py` 와 시험에만 있고 Rust 사본은 없다 | 새 요약 코드 `release_right_withdrawn` 은 `PLAUSIBLE` 항목과 두 언어 키를 함께 더한다(A). 문구는 `retrying` 과 같은 인자 이름 `code` · `attempt` · `max` 만 쓴다(`core/outcome.py:159-162`). `retries_exhausted` 는 `code` · `attempts` 다(`:164`). 새 한국어 문구(`outcome.release_right_withdrawn`, `golive.why.grant`)에는 「잡」이 없고 문장이면 합쇼체다 |
| F55 | 채우기가 잘못 집는 길(검증 r2 A4). `POST /jobs` 는 `requester_label` 을 본문에서 그대로 받는다(`server.py:5011`). `_refuse_golive_release`(`server.py:5264-5283`)는 golive 역할 프리셋만 막는다. 그래서 admin 이 다른 프리셋에 `inputs.mode = "release"` 와 label `store:<자기>` 를 달면 2판의 모양 넷에 모두 맞는다. golive 출시 라우트가 만드는 잡의 모양은 이렇다. 소스는 `git_ref`(`server.py:2268`, `MODE_GIT_REF` `core/model.py:89`, `source_json` 의 `mode`)이고, 입력은 `build_name` · `mode` · `platform`(`server.py:2510`)과 `confirm_build_number` 다. `confirm_build_number` 는 release 에서 사람이 친 숫자 글자(`:2531`)이고 plan 에서는 빈 글자(`:2525`)다. `"release"` 모드는 golive 하나뿐이다(`RELEASE_MODES` `server.py:375-379`) | 결정 823 이 채우기의 모양에 이 넷을 더한다. admin 이 이 모양까지 일부러 흉내 낸 잡은 여전히 집힌다. 그 결과는 취소나 다음 시도 없음이고 출시를 열지는 않으므로(닫힌 쪽) 받아들인다(§9) |
| F56 | admin 토큰은 교체되지 않는다(검증 r2 A5 의 전제). 짝짓기의 종류는 `PAIR_KINDS = ("worker", "client")`(`core/pairing.py:58`)이고 `pairing.py:521`, `:683`, `:718` 이 그 밖을 거절한다. `add_paired_token(replace=True)` 는 `WHERE name=? AND kind=?` 로 같은 종류의 행만 바꾸고 행이 없으면 `StoreError` 다(`store.py:5232-5240`). 부르는 곳은 `pairing.py:761`, `:987`, `handover.py:1046` 이다 | admin holder 가 교체되는 경우는 없다. client 를 교체하면 그 이름의 grant 가 지워지므로(§4.5) 도는 시도가 75 로 끝날 때 §4.4 판정의 둘째 경우(grant 행 없음)에 걸린다. 폐기와 결과가 같다. GL31 (e) 가 잠근다 |
| F57 | 로컬 레인은 다음 시도가 있을 시도의 산출물을 모으지 않는다(`worker.py:767-774`, `bundle = None if retrying else …`, 결정 228). 워크스페이스 보존은 `:816` 의 끝 상태로 정한다. 원격 워커는 반복을 모르고 끝을 알리기 전에 정책대로 묶음을 올린다. 다음 시도를 만들 때 `_next_attempt_tx` 가 그 묶음을 바로 만료시키고(`store.py:4791`) 보관 요청을 접는다(`:4786`) | 결정 816 으로 닫힌 마지막 시도는 로컬이면 묶음이 없고 워크스페이스는 `cancelled` 규칙대로 남는다. 원격이면 `_next_attempt_tx` 를 지나지 않으므로 올린 묶음이 그대로 남는다. 결정 828 |

## 4. 설계

### 4.1 권한의 모양과 저장 (결정 790 · 795 · 796 · 804)

권한은 v28 의 새 표에 담는다.

```
token_grants(token_name TEXT NOT NULL, grant_kind TEXT NOT NULL, repo TEXT NOT NULL, repo_url_sha256 TEXT NOT NULL,
  granted_at REAL NOT NULL, PRIMARY KEY (token_name, grant_kind, repo))
```

`grant_kind` 는 지금 `release` 하나다.

`repo_url_sha256` 는 grant 할 때 설정의 `[[repos]].url` 원문을 sha256 으로 해시한 값이다. url 원문은 남기지 않는다. 자격이 섞여 있을 수 있기 때문이고 `_redact_url`(`server.py:528`)이 있다는 것이 그 근거다. 요청 때 지금 설정의 url 해시와 다르면 grant 는 없는 것으로 본다. 모르면 거절하는 닫힌 쪽이다. 결정 796 이 이 안을 채택했다. 드는 값은 표 열 하나와 비교 한 번이다. 그 값으로 허점 하나가 막힌다. 같은 저장소 이름을 다른 프로젝트가 다시 쓸 때 옛 grant 가 새 프로젝트의 출시를 여는 허점이고 그 결과는 되돌릴 수 없다. 대가도 있다. url 글자만 바꿔도(https 에서 ssh 로) 다시 grant 해야 한다. 그때 `rcm token list` 가 `(url changed)` 로 보여 준다. 버린 안은 둘이다. 저장소 이름만 적는 안은 허점이 남는다. url 원문을 저장하는 안은 자격이 드러난다.

잡 행에는 권한 출처를 적는다. v28 의 `jobs.release_auth TEXT` 열이고 값은 JSON 이다.

```
{"repo": "<이름>", "url_sha256": "<해시>", "via": "grant"|"admin", "holder": "<뿌리 토큰 이름>"}
```

golive `mode=release` 잡에만 쓰고 나머지 잡은 NULL 이다. `_CARRIED_COLUMNS` 에 넣어 다음 시도로 넘긴다. v28 이전의 잡에 채우는 값은 `url_sha256` 이 `null` 이고 `repo` 는 `source_json` 의 저장소 이름이다. 저장소 이름이 없으면 `repo` 도 `null` 이다(§4.6). 결정 804 는 아스트라 지적 2(권한 출처 기록)를 부분 채택했다. 채택한 것은 저장소, 출처, 뿌리 토큰이다. 이 셋이 있으면 거두기 훑기와 재시도 판정이 설정 없이 store 안에서 끝난다(F19). 채택하지 않은 것은 토큰 비밀 해시와 grant 세대 번호다. 이름은 행이 영영 점유한다(F12). 같은 이름에 새 비밀이 드는 길은 둘뿐인데 replace 는 grant 를 지우고(결정 795) 브라우저 토큰 다시 내기는 부모를 따른다(결정 791). 그래서 이름으로 충분하다. 거둔 뒤 다시 준 grant 는 그때의 오너 뜻이므로 그 뒤의 재시도를 막지 않는다.

**권한 출처는 내보내지 않는다(결정 820).** `release_auth` 는 store 가 SQL 로만 읽는다. `Job`(`core/model.py`)에 필드를 더하지 않고 `_row_to_job`(`store.py:1643`)도 그대로 둔다. 잡 JSON 을 만드는 세 함수(F40)에도 넣지 않는다. 그래서 `GET /jobs/N`, `/api/status`, SSE, `[[notify]]` 의 env 와 `url` 본문, `rcm wait` 의 최종 JSON 은 키가 그대로다. `schema_version` 도 1 그대로다. 버린 안은 잡 문서에 싣는 것이다. 그러면 wire 가 바뀌고 키 집합 잠금(`tests/test_compat_m5e.py:161`, `:168`)이 깨진다. 실을 값인 holder 는 이미 `requester.name` 으로 보인다.

필터는 Python 에서 한다. 코드에 `json_extract` 를 쓰는 곳이 0건이라서 JSON1 가정을 새로 들이지 않는다.

결정 790 이 버린 안은 토큰 종류 `kind = release` 다. 종류로 두면 이미 있는 토큰에 붙일 수 없어서 다른 컴퓨터의 `client.toml` 을 바꿔야 한다. 저장소 범위도 따로 둬야 한다. 권한이 늘 때마다 종류가 는다(이슈 「오너가 정할 것」 1). 아스트라 판정 1 과 같다.

### 4.2 실효 권한 판정 (결정 790 · 791 · 794 · 796 · 818)

판정은 store 의 함수 둘이 하고 둘의 판정은 같다.

- `Store.release_right(name, *, repo, url_sha256, sha256=None) -> ReleaseRight | None` 은 공개 함수다. `_write()` 를 쓰지 않고 읽기만 한다.
- `Store._release_right_tx(conn, name, *, repo, url_sha256, sha256)` 는 받은 연결에서 같은 판정을 한다. `_create_job_tx` 가 부른다.

`ReleaseRight` 는 frozen dataclass `(via: str, holder: str)` 다. `via` 는 `"admin"` 이거나 `"grant"` 다. 판정이 거짓이면 `None` 을 돌려준다. 판정은 아래 순서로 한다.

1. 토큰 행이 폐기되지 않았고 `_parent_alive` 가 참이어야 한다. sha256 을 주면 그 비밀 그대로인지도 본다(`_token_is`, `store.py:5118-5129`).
2. 뿌리를 찾는다. 뿌리는 `login_parent:` 사슬을 `LOGIN_PARENT_DEPTH` 까지 따라가서 만나는, 브라우저 토큰이 아닌 토큰이다. 짝지은 토큰은 뿌리다(`:5149-5153`). 깊이를 넘거나 표시를 읽을 수 없으면 권한 없음이다.
3. 요청 토큰의 kind 가 admin 이면 `via=admin` 이고 참이다. admin 브라우저 토큰도 admin 이다(F13).
4. admin 이 아니면 `token_grants(뿌리, 'release', repo)` 행이 있고 `repo_url_sha256` 가 지금 해시와 같을 때 `via=grant` 이고 참이다.
5. 그 밖은 거짓이다. worker 가 뿌리면 grant 가 없으므로 거짓이다.

단계 4 의 「지금 해시」는 부르는 쪽이 넘긴 `url_sha256` 다. 문은 설정의 지금 url 해시를 넘긴다. `_create_job_tx` 는 `release_auth.url_sha256` 를 넘기는데 이 값은 문이 같은 요청에서 설정으로 계산한 것이다(결정 818).

결정 791 은 오너가 2026-12-23 에 「부모를 따른다 (Recommended)」로 확정했다. 브라우저 토큰은 자기 grant 를 갖지 않고 요청마다 뿌리의 grant 를 따른다. 결정 814 는 791 의 귀결이다. `rcm token grant` 를 브라우저 토큰(`login_parent:` 표시가 있는 행)에 주면 거절한다. 종료 2 이고 부모 이름을 말한다.

### 4.3 출시 문 (결정 798 · 808 · 793)

- **새 문.** `server.py:2527-2528` 에서 `release_right(...)` 가 거짓이면 403 이다. `code="release_grant_required"` 이고 문구는 `this token (<이름>) cannot go live for <repo>` 다. 본문에 `repo` 와 `token` 을 싣는다. `token` 은 요청자 자기 이름이고 비밀이 아니다. admin 은 오늘처럼 통과한다.
- **역할 프리셋의 저장소 확인.** 새 문 바로 앞에 둔다. mode=release 에서만 하고 모든 토큰에 건다. `preset.repo != repo.name` 이면 409 `role_not_configured` 다. 기존 코드이고 `role: golive` 를 싣는다. 문구는 「profile.presets.golive names a preset of another repository」 꼴이다. 결정 808 이고 아스트라 지적 3 을 채택했다. admin 에게도 거는 까닭은 이렇다. 잘못 적은 프로파일 때문에 다른 저장소의 출시 스크립트가 도는 것은 누가 걸어도 같은 사고다. 이미 그렇게 적힌 설정에서는 오늘 되던 admin 출시가 409 가 된다. 이 차이는 `workplan_diff` 로 알린다(not in spec). 버린 안은 둘이다. grant 토큰에만 검사하는 안은 같은 사고를 admin 에게 남긴다. 새 코드를 만드는 안은 이름만 는다.
- **plan 과 예약.** plan 모드는 지금처럼 어떤 클라이언트 토큰으로든 부를 수 있고 문이 없다. 예약(`start_at` · `start_in_seconds`)은 admin 과 같은 검사로 허용한다(결정 793).
- **뒤의 순서.** 그대로다. `_check_golive_plan`, `_golive_lock` 안의 `golive_running` 검사, `_release_submit` 차례다.
- **문과 미리 알기가 같은 함수를 쓴다(결정 821).** 서버 도우미 `_golive_release_allowed(token, repo)` 가 역할 프리셋의 저장소 확인(결정 808)과 `release_right` 를 차례로 본다. 문은 첫째 단계가 거짓이면 409 를, 둘째 단계가 거짓이면 403 을 낸다. whoami 의 `release` 와 plan 의 `can_release` 는 이 함수가 참인지를 그대로 옮긴다. 그래서 미리 알기가 된다고 한 출시를 문이 권한이나 역할 설정 때문에 거절하지 않는다. plan 의 상태, 승인, 번호 같은 409 는 권한이 아니라서 미리 알기에 넣지 않는다.
- **권한 출처 넘기기.** `_release_submit` 은 golive release 일 때 `release_auth` 와 인증한 토큰(이름 · sha256)을 넘긴다. `submit`, `_create_with_schedule`, `create_job_with_submission` 을 차례로 거친다. 예약이든 지금이든 `_create_job_tx` 하나를 지난다(`server.py:5318-5336`, `store.py:3041-3049`). 키워드 인자 이름은 `release_auth=`(사전 또는 `None`)와 `release_token=`((이름, sha256) 또는 `None`)이다. `_golive_release_allowed` 는 `(allowed, why)` 를 돌려주고 `why` 는 `None` · `"release_grant_required"` · `"role_not_configured"` 가운데 하나다. 문의 403 · 409, whoami, plan 의 `can_release_why` 가 이 값을 함께 쓴다. 잡 행에 쓰는 방법은 결정 822 가 정한다. `_create_job_tx` 의 INSERT(`store.py:3139-3145`)는 글자 그대로 둔다. `release_auth` 가 있을 때만 같은 트랜잭션에서 INSERT 뒤에 `UPDATE jobs SET release_auth=? WHERE id=?` 를 부른다. 다음 시도에는 `_CARRIED_COLUMNS`(`store.py:4704-4731`)에 더해서 넘긴다.

### 4.4 DB 쓰기 트랜잭션 안의 재확인 (결정 805 · 816 · 818 · 822)

아스트라 지적 1 을 반영한 절이다.

- **잡 생성.** `_create_job_tx` 의 BEGIN IMMEDIATE 안에 둔다. 위치는 `store.py:3113` 뒤, `_refuse_if_handing_over`(`:3115`) 옆이다. `release_auth` 가 있을 때만 `_release_right_tx`(§4.2)를 같은 연결, 같은 트랜잭션에서 다시 부른다. 인증한 sha256 까지 본다. 거짓이면 그 자리에서 ROLLBACK 한 뒤 `ReleaseRightGone(StoreError)` 를 던진다. `_create_job_tx` 의 예외 절에서는 `except ScheduleExists: raise` 가 `except Exception: conn.execute("ROLLBACK"); raise` 보다 앞에 있다(`store.py:3210-3214`). `ReleaseRightGone` 은 `ScheduleExists` 와 같은 이 통과 절(`store.py:3210-3211`)에 넣어 일반 절의 ROLLBACK 을 다시 지나지 않게 한다. 이미 끝난 트랜잭션에 ROLLBACK 이 한 번 더 나가면 403 이 500 이 된다. 서버는 이 예외를 403 `release_grant_required` 로 바꾼다. 참이면 INSERT 를 그대로 하고 같은 트랜잭션에서 `release_auth` 를 UPDATE 한다(결정 822). 그래서 문 통과와 삽입 사이에 끝난 거두기는 잡을 남기지 않는다(GL13). `release_auth` 가 없는 생성(출시가 아닌 모든 잡)은 오늘과 같은 문장만 돈다. `test_r2_6`(F52)은 고치지 않고 초록이다. 앵커 `job-for-gone-worker`(`store.py:3119`)는 건드리지 않는다.
- **재시도.** 다음 시도를 만들지 말지는 `finish(state=RETRIED)` 안에서 정한다.
  - **넣는 곳.** `only_from` 검사(`store.py:4641-4643`) 뒤, `_next_attempt_tx` 호출(`:4644-4645`) 앞이다. `:4626-4627` 의 두 줄은 변이 `m5s-retry-overrides-cancel` 의 앵커라서 그대로 둔다. `:4633-4637` 의 SELECT 에는 `release_auth`, `attempt`, `retry_max_attempts` 를 더한다.
  - **판정.** `_release_auth_valid_tx(conn, auth)` 가 한다. `release_auth` 가 NULL 인 잡은 판정하지 않고 유효로 본다. 출시가 아닌 잡, `POST /jobs` 로 건 잡, 채우기가 NULL 로 둔 옛 잡이 그렇다. 그런 잡의 반복은 지금과 같다(`tests/test_retry_m5s.py`, `tests/test_e2e_retry_m5s.py` 는 그대로 초록이다). 출처가 무효인 경우는 셋이다. 첫째, holder 행이 없거나 폐기됐거나 `_parent_alive(holder)` 가 거짓이다. 둘째, `via=grant` 인데 `token_grants(holder, 'release', repo)` 행이 없다. 셋째, `via=admin` 인데 holder 의 kind 가 admin 이 아니다. url 은 보지 않는다(결정 818). store 는 설정을 모르고(F19) 예약 뒤의 설정 변경은 예약을 막지 않기 때문이다(§1.5).
  - **닫기.** 무효면 다음 시도를 만들지 않고 이 시도를 같은 트랜잭션에서 `cancelled` 로 닫는다. `exit_code` 는 그 시도의 75 그대로다. `cancelled_by = "release-right-withdrawn"` 이고 요약은 `outcome.summary("release_right_withdrawn", code=…, attempt=…, max=…)` 다. 결정 810 이다. 요약 글은 `exit {code} on attempt {attempt} of {max}; no retry: the release right was withdrawn` 꼴이다. `rcm wait` 는 2 로 끝난다. 닫았으므로 `finish` 는 참을 돌려준다. 권한이 거둬져 닫을 때는 워커가 넘긴 `summary` · `summary_code` 대신 `release_right_withdrawn` 요약을 쓴다. `cancelled_by` 값 `release-right-withdrawn` 은 토큰 이름이 아니라 서버가 쓰는 표지다. 같은 이름의 토큰이 있을 수 있으므로 이 닫힘을 가리는 근거는 `cancelled_by` 가 아니라 요약 코드 `release_right_withdrawn` 이다. 토큰 이름을 따로 거절하지는 않는다(§12.5). 끝 상태로 버린 안은 셋이다. `exhausted` 는 시도를 다 쓴 것이 아니라서 맞지 않는다. `failed` 도 맞지 않는다. 잡을 멈춘 것은 사람의 철회다. 기존 `cancelled_by` 요약은 「exit 75」를 잃는다.
  - **부르는 쪽(결정 816).** 로컬 레인 `worker.py:790-816` 은 `closed` 가 참이고 `oc.state == RETRIED` 이면 `self.store.get_job(job.id)` 로 실제 끝 상태를 다시 읽는다. 워크스페이스 보존(`:816`)은 그 상태로 정한다. 원격 `remote_workers.py:1819-1859` 는 같은 경우에 다시 읽은 상태를 답에 싣는다(`:1859`). 끝난 잡은 상태가 다시 바뀌지 않으므로 다시 읽는 동안 상태가 달라지지 않는다. 두 파일은 PR A 의 owns 다. 두 파일의 `# mutcheck:` 표지(`race-closed` `:1832`, `race-closed-retry` `:1851`)는 그대로 둔다. 이렇게 닫힌 시도의 산출물은 결정 828 을 따른다. 로컬은 묶음이 없고 원격은 올린 묶음이 남는다(F57). Rust 워커는 고칠 것이 없다. `finish` 의 200 답 본문에서 상태를 읽지 않고(`rust/rcmw/src/client.rs:550`) 상태는 409 `job_closed` 갈래에서만 읽는다(`rust/rcmw/src/sender.rs:871-874`, `:984`, `rust/rcmw/src/worker.rs:3623`). 그래서 답의 값이 `cancelled` 여도 Rust 워커의 동작은 `retried` 를 받았을 때와 같다. 보고가 받아들여진 것이고 워커는 그 잡을 끝낸다.
  - **워커 프로토콜.** 워커 프로토콜 2 는 그대로다. `POST /worker/jobs/N/finish` 의 답은 지금처럼 `{"job_id", "state"}` 두 키다. `state` 가 `cancelled` 인 답은 이미 있다. 취소가 이긴 경우가 그렇다(`remote_workers.py:1838`). 두 워커 구현은 이 답의 `state` 값에 따라 동작을 바꾸지 않는다(F41).
  - **닫는 방법.** 버린 안은 셋이다. 기존 「finish 거절」 길을 쓰는 안에서는 `finish` 가 잡을 `cancelling` 으로 바꾸고 거짓을 돌려주면 부르는 쪽의 대체 경로가 닫는다. 그 길은 `exit_code=None` 과 일반 취소 요약으로 닫아서(`worker.py:576-588`) 결정 810 의 요약 코드와 exit 75 를 잃는다. `finish` 의 반환 형을 바꾸는 안은 부르는 곳이 많고 bool 을 믿는 시험이 많다. 닫은 뒤에도 넘긴 `retried` 를 답하는 안은 DB 와 답이 어긋난다.
- **claim.** 재확인하지 않는다. 거두기가 같은 트랜잭션에서 시작 전 잡을 `cancelled` 로 바꾸므로 claim 과 하나씩 차례로 실행된다(F16). claim 이 먼저면 잡은 RUNNING 이고 거두기는 그 잡을 「도는 중이라 두었다」로 알린다. 아스트라가 요구한 「두 순서를 프로세스를 넘어 시험」은 GL13 과 GL11 이 맡는다.
- **url 해시의 뜻(결정 818).** 「url 해시가 다르다」는 말의 뜻은 하나다. grant 행의 `repo_url_sha256` 가 비교 대상과 다른 경우다. 비교 대상은 문에서는 설정의 지금 url 해시이고 `_create_job_tx` 재확인에서는 `release_auth.url_sha256` 다. 뒤의 값은 문이 같은 요청에서 계산한 것이다. 재시도와 claim 은 url 을 보지 않는다. 버린 안은 재시도에서 grant 해시와 잡의 해시를 견주는 것이다. url 이 바뀐 뒤 오너가 다시 grant 하면 해시가 달라져서 그 전에 건 예약은 75 뒤에 다음 시도가 만들어지지 않는다. 그런데 예약 자체는 설정 변경을 따르지 않는다(§1.5). 둘이 어긋난다.

### 4.5 거두기와 폐기의 훑기 (결정 792 · 794 · 795 · 806 · 819)

훑기는 내부 함수 `_withdraw_release_rights_tx(conn, holder, *, repo=None, via=None, ts)` 가 한다. 열린 쓰기 트랜잭션 안에서만 부를 수 있고 `conn.in_transaction` 이 거짓이면 `StoreError` 를 낸다. 돌려주는 값은 `Withdrawal(cancelled: tuple[int, …], running: tuple[int, …])` 다. 잡은 `release_auth IS NOT NULL` 이고 상태가 맞는 행을 읽어 Python 에서 거른다. 하는 일은 넷이다. 1, 2, 4 는 먼저 SELECT 로 찾아서 찾은 행이 있을 때만 쓴다.

1. 그 holder 의 grant 행을 지운다.
2. `release_auth.holder == holder` 이고 저장소가 맞는 잡 가운데 UPLOADING · QUEUED · SCHEDULED 인 것을 `cancelled` 로 바꾼다. `cancelled_by = "release-right-withdrawn"`, 요약은 `cancelled_before_start` 다. 상태 사건도 같은 트랜잭션에서 적는다.
3. RUNNING · CANCELLING 잡은 건드리지 않고 번호를 모아 돌려준다.
4. 취소한 잡마다 `server_state` 에 `closed_by_cli:<잡 번호>` 행을 쓴다.

**트랜잭션 계약(결정 819).** 토큰 쓰기와 훑기는 `_write()`(F42) 하나에 든다. 이미 열린 트랜잭션 안에서 부르면 그 트랜잭션에서 같이 가고 밖에서 부르면 BEGIN IMMEDIATE 를 스스로 연다. 그래서 어디서 부르든 토큰은 못 쓰게 됐는데 그 토큰의 예약이 남아 있는 순간이 없다. 함수마다의 계약은 아래 표와 같다.

| 함수 | 계약 |
|---|---|
| `revoke_token(name, now) -> bool` | 이름 · 반환은 그대로. `_write()` 안에서 UPDATE 와 훑기(holder=name, 모든 저장소, via 가리지 않음). 기기 삭제 둘(`store.py:7012`, `:7066`)은 바깥 BEGIN IMMEDIATE 에 들고, CLI 와 드라이버(`cli.py:6512`, `release_driver.py:328`)는 스스로 연다 |
| `revoke_token_report(name, now) -> Withdrawal \| None` | 새 공개 함수. `revoke_token` 과 같은 일을 하고 훑기 결과를 돌려준다. 살아 있는 토큰이 없으면 `None`. `revoke_token` 은 이 함수가 `None` 이 아닌지를 돌려준다. `rcm token revoke` 가 쓴다 |
| `add_paired_token(..., replace=True)` | `_write()` 안에서 tokens 의 UPDATE 한 문장(그대로)과 그 이름의 grant 삭제 · 훑기. grant 도 출시 잡도 없으면 쓰기 문장은 그 UPDATE 하나라서 `tests/test_pairing_server.py:197-219` 는 고치지 않고 초록이어야 한다. `with` 로 감싸 들여쓰기가 바뀌므로 PR A 가 변이 `pair-replace-two-statements` 의 앵커를 새 들여쓰기로 다시 건다(이름 · 시험 그대로) |
| `delete_token_row(name) -> bool` | `_write()` 안에서 tokens 행과 그 이름의 grant 행을 지운다(훑기 없음 — 교체 자기 토큰은 예약을 걸지 않는다) |
| `grant_release(name, repo, url_sha256, now) -> str` | 새 공개 함수, `_write()` 하나. 돌려주는 값 `"granted"` · `"already"`(같은 해시) · `"renewed"`(해시만 갈았다). 거절은 `GrantRefused(StoreError)` 이고 `.reason` 은 `no_token` · `revoked` · `admin` · `worker` · `browser`(`.parent` 에 부모 이름) 가운데 하나. 저장소가 설정에 있는지 · golive 역할이 있는지는 store 가 모르므로 CLI 가 부르기 전에 본다 |
| `revoke_release_grant(name, repo, now) -> Withdrawal` | 새 공개 함수, `_write()` 하나에서 grant 삭제와 훑기(holder=name, repo, via=grant). 행이 없으면 `GrantNotFound(StoreError)` 이고 아무것도 쓰지 않는다 |
| `list_release_grants() -> list[ReleaseGrant]` | 새 공개 함수, 읽기만. `ReleaseGrant` 는 frozen dataclass `(token_name, repo, repo_url_sha256, granted_at)`. 이름 · 저장소 순 |
| `add_token(name, *, admin=False, now, kind=None, grants=())` | `grants` 는 `(repo, url_sha256)` 쌍들. 비어 있지 않으면 kind 는 client 여야 하고(아니면 `ValueError`) 토큰 INSERT 와 grant INSERT 가 `_write()` 하나에 든다. 하나라도 실패하면 토큰 행도 없다. `grants` 가 비면 지금 코드 그대로다 |

부르는 곳과 그 범위는 아래와 같다(결정 795).

- `rcm token revoke-grant NAME release --repo R`: holder=NAME, repo=R 이고 via=grant 인 잡만 훑는다.
- `revoke_token(name)` 안: 범위와 부르는 곳은 위 표와 같다. admin 이 건 잡도 든다(결정 794, 확정). 드라이버 토큰은 출시 잡이 없어서 훑기가 비어 있다.
- `add_paired_token(replace=True)`: 위 표와 같다. 폐기되지 않은 토큰을 직접 교체할 때도 같다(아스트라 판정 6). 교체되는 토큰은 worker 와 client 뿐이고 admin 은 교체되지 않는다(F56). client 를 교체하면 grant 가 지워지므로 그 토큰이 건 도는 시도는 75 뒤에 다음 시도가 없다. 폐기와 같다(GL31 (e)).
- `delete_token_row`: 위 표와 같다.
- 브라우저 토큰 폐기: 브라우저 토큰 이름을 holder 로 둔 잡은 없다. holder 는 뿌리다. 브라우저 토큰만 폐기하면 그 브라우저가 건 잡은 뿌리의 권한으로 남는다. 권한의 주인이 뿌리이기 때문이다(결정 791). 뿌리를 거두면 브라우저가 건 잡까지 같이 훑인다.

결정 792 는 묻지 않고 먼저 정한 다섯 가운데 ③ 이다. 시작 전 잡은 취소한다. 예약된 잡, 대기 중인 잡, 75 뒤에 기다리는 다음 시도(SCHEDULED)가 그 잡이다. 도는 잡은 두고 명령이 번호를 알린다. 거둔 뒤 75 로 끝난 시도는 다음 시도를 만들지 않는다(§4.4). plan 잡, 다른 저장소의 잡, 다른 holder 의 잡은 건드리지 않는다.

결정 806 은 CLI 처럼 서버 밖의 프로세스가 한 취소를 알리는 길이다. 서버의 janitor 루프(`server.py:1062`, 5초)가 `closed_by_cli:` 행을 읽어 잡마다 `_publish_job(None, id)` 를 부르고 행을 지운다. 그래서 `[[notify]]` 와 SSE `job_finished` 가 늦어도 5초에 한 바퀴를 더한 시간 안에 나간다. 서버 안에서 부른 훑기(기기 삭제, replace)도 같은 우편함을 쓴다. 마이그레이션의 채우기가 취소한 잡(결정 817)도 같은 우편함에 적는다. 길은 하나다. 선례도 있다. 기기 삭제 표시를 janitor 가 읽는다(`server.py:1077-1081`). 버린 안은 둘이다. CLI 가 HTTP admin 라우트로 서버에 묻는 안은 빌드 머신의 `rcm token` 에 admin 토큰이 필요해져서 사람 손이 든다. 틈을 둔 채 문서에만 적는 안은 알림이 조용히 빠지므로 fail-open 금지(`PLAN.md:562-574`)를 어긴다.

거두기와 폐기의 출력은 결정 803 이 정한다. 아래 두 줄을 stderr 에 찍는다.

```
cancelled go-live job(s) #N … (not started)
still running: #M — rcm cancel M stops it
```

도는 잡이 남아도 종료 0 이다. 명령은 자기 일을 했다. 비밀은 어디에도 찍지 않는다.

### 4.6 옛 잡 채우기 (결정 807 · 817)

v28 이전에 건 golive 출시 잡 가운데 시작 전이거나 도는 잡은 `release_auth` 가 NULL 이다. 그대로 두면 훑기와 재시도 판정이 그 잡을 보지 못한다.

- **채우는 곳(결정 807).** 마이그레이션 28 의 트랜잭션 안이다(F44). `migrate` 는 `target == 28` 일 때 `_MIGRATIONS[28]` 의 문장들을 돌린 뒤 `PRAGMA user_version=28` 앞에서 `_backfill_release_auth_tx(conn, ts)` 를 부른다. 새로 만드는 DB(`_SCHEMA_V1` 갈래)에는 옛 잡이 없어서 부르지 않는다. 그래서 새 빌드로 DB 를 처음 여는 프로세스가 `rcm serve` 든 `rcm token` 이든 DB 를 여는 다른 명령이든 판 올림과 채우기가 한 커밋이다. `rcm serve` 와 `cmd_token` 은 채우기를 따로 부르지 않는다. `rcm token list` 는 판 올림 말고는 DB 에 쓰지 않는다(GL44). 열면서 판을 올리는 것은 지금도 모든 명령의 계약이다(F23).
- **설정 없이 가른다(결정 823).** 대상은 아래를 모두 만족하는 잡이다(F43 · F55). 상태가 종료가 아니다. `release_auth IS NULL` 이다. `inputs_json` 의 `mode` 가 `"release"` 다. `requester_label == "store:" + requester_name` 이다. `source_json` 의 `mode` 가 `"git_ref"` 다. 입력에 `build_name` 과 `platform` 이 있다. `confirm_build_number` 가 비지 않은 숫자 글자다. 여기에 더해 요청자 행의 kind 가 admin 이어야 한다. v28 전의 문은 admin 에게만 열렸기 때문이다. 요청자 행이 있고 admin 이 아니면 golive 출시가 아니므로 건드리지 않고 NULL 그대로 둔다.
  - 버린 안은 둘이다. 설정의 golive 프리셋 이름으로 가르는 안은 결정 807 과 맞지 않는다. 807 은 채우기가 설정 없이 마이그레이션 안에서 돌게 정했다. 2판처럼 앞의 조건 넷만 보는 안은 다른 프리셋의 admin 잡을 잘못 집는다(F55).
  - 릴리스 라우트가 만드는 이 모양까지 일부러 흉내 낸 admin 잡은 여전히 집힌다. 그 결과는 그 admin 을 폐기했을 때의 취소와 75 뒤 다음 시도 없음뿐이다. 출시를 여는 쪽이 아니므로 받아들인다(§9). GL35 (f) 가 흉내 내지 않은 잡을 잠근다.
- **쓰는 값.** `{"repo": <source_json 의 repo 또는 null>, "url_sha256": null, "via": "admin", "holder": <뿌리>}` 다. 뿌리는 §4.2 단계 2 와 같은 규칙으로 찾는다.
- **holder 를 정하지 못할 때(결정 817).** 닫힌 쪽으로 둔다. 정하지 못하는 경우는 요청자 행이 없을 때, 요청자가 폐기됐을 때, `login_parent:` 사슬이 죽었거나 읽을 수 없거나 `LOGIN_PARENT_DEPTH` 를 넘을 때다. 이 잡을 건 토큰은 이미 401 로 거절된다. 결정 794 가 폐기에 바라는 결과가 이미 일어난 토큰이다.
  - 시작 전(UPLOADING · QUEUED · SCHEDULED) 잡이면 같은 트랜잭션에서 `cancelled` 로 닫는다. `cancelled_by = "release-right-withdrawn"` 이고 요약은 `cancelled_before_start` 다. 우편함에 `closed_by_cli:<id>` 행을 쓰고 서버의 janitor 가 알린다(결정 806).
  - 도는 중(RUNNING · CANCELLING)인 잡이면 `holder` 에 요청자 이름을 적는다. 그 시도가 75 로 끝나면 §4.4 판정의 첫째 경우에 걸려 다음 시도가 없다.
  - 버린 안은 둘이다. NULL 로 두는 안은 훑기와 재시도가 그 잡을 보지 못하므로 fail-open 이다(`PLAN.md:562`). `holder: null` 표지를 두고 아무 admin 의 폐기가 그 잡을 취소하게 하는 안은 관계없는 admin 의 폐기가 남의 예약을 취소한다. 그 전까지는 예약이 시각이 되면 나간다.
- **멱등.** `release_auth IS NULL` 인 행만 본다. 이미 v28 구조가 있는 번호 27 DB(GL20)에서도 같다.
- **1판의 안은 버렸다.** 1판은 `rcm serve` 기동과 `cmd_token` 이 설정의 golive 프리셋으로 채우게 했다. 그러면 읽기 명령(`rcm token list`)이 DB 를 쓴다. `--config` 없이 돈 CLI 에서는 가르지 못하고 설정에서 빠진 저장소도 가르지 못한다. 채우기 전에 돈 폐기는 옛 예약을 놓친다.
- GL35 와 GL44 가 확인한다.

### 4.7 미리 알기 (결정 799 · 800 · 801 · 802 · 811 · 821 · 829)

- **whoami.** `/api/whoami` 에 `release` 를 더한다. 저장소 이름의 문자열 배열이고 정렬한다. admin(브라우저 admin 포함)은 설정의 `[[repos]]` 가운데 프로파일에 golive 역할이 있고 그 역할의 프리셋이 그 저장소의 것(`preset.repo == repo.name`, 결정 808)인 것 전부다(결정 799). `*` 같은 표지는 버렸다. 읽는 쪽이 저장소 이름과 바로 비교하기 때문이다. client 는 `_golive_release_allowed` 가 참인 저장소만이다(결정 821). 설정에 없는 저장소와 url 이 바뀐 grant 는 빠진다. worker 는 `[]` 다. 배열은 언제나 있고 비면 `[]` 다. 계산에는 `list_tokens` 를 쓰지 않는다(`tests/test_here_route_m12.py:163-173`). 기존 세 키는 그대로다.
- **plan 응답.** `POST …/release/golive` `mode=plan` 의 202 응답에 `can_release`(bool)를 싣는다. 그 토큰과 그 저장소의 `_golive_release_allowed` 값이다(결정 800 · 821). 역할 프리셋이 다른 저장소의 것이면 admin 에게도 `false` 다. 그 출시는 409 `role_not_configured` 로 거절되기 때문이다. 같은 응답에 `can_release_why` 도 싣는다(결정 829). 값은 `can_release` 가 참이면 `null` 이다. 거짓이면 문이 낼 코드 그대로 `"release_grant_required"` 이거나 `"role_not_configured"` 다. `_golive_release_allowed` 가 어느 단계에서 거짓이었는지에 따라 정해진다(결정 821 의 같은 함수). 버린 안은 `GET …/release` 의 golive 블록에 싣는 것이다. 그 라우트는 `read_auth` 라서 익명일 수 있다. 토큰마다 답이 달라지면 캐시와 계약이 흐려진다.
- **CLI `--json`.** `rcm release golive --plan --json` 은 최상위에 `can_release` 를 싣는다. 서버 응답의 값이고 키가 없으면 `null` 이다. `null` 은 모름이고 옛 서버에서 나온다. `can_release_why` 도 최상위에 싣는다(결정 829). 서버가 준 값 그대로이고 키가 없으면 `null` 이다. 「left no golive-plan.json」 갈래(`cli.py:4086-4089`)에도 싣는다. 종료 코드는 plan 잡 그대로다.
- **사람 출력.** `can_release` 가 거짓이면 plan 줄 뒤 stdout 에 한 줄을 찍고 `next:` 줄은 찍지 않는다. `null`(옛 서버)이면 지금과 똑같다. `next:` 줄이 남고 새 줄은 없다. 결정 801 이다. 찍는 줄은 `can_release_why` 의 값마다 다르다(결정 829). `release_grant_required` 이면 3판의 문구 그대로 아래 줄을 찍는다.

  ```
  this token cannot go live: <이름> has no release grant for <repo> — on the server: rcm token grant <이름> release --repo <repo>
  ```

  `role_not_configured` 이면 아래 줄을 찍고 grant 안내는 붙이지 않는다. admin 토큰도 이 줄을 본다.

  ```
  this server cannot go live for <repo>: its golive role names a preset of another repository — fix the release profile on the server
  ```

  `can_release` 가 거짓인데 `can_release_why` 가 없거나 모르는 값이면 아래 줄만 찍고 다음 행동을 지어내지 않는다.

  ```
  this token cannot go live for <repo>
  ```

  줄에 넣을 토큰 이름은 `can_release` 가 거짓일 때만 `/api/whoami` 로 읽는다. 그 호출이 실패하면 이름 자리에 `this token` 을 쓰고 줄은 그대로 찍는다. 종료 코드는 바뀌지 않는다.

- **거절 힌트.** 403 `release_grant_required` 이면 아래 호출로 힌트를 찍는다. 본문의 `token` 과 `repo` 로 만든다. 실패 줄은 지금처럼 `rcm: release golive failed: …` 이고 종료 2 다. 옛 서버의 403 `admin_required` 에는 grant 힌트를 붙이지 않는다. 그 서버는 grant 를 모른다. 결정 801 이다.

  ```
  _err("hint: on the server, rcm token grant <token> release --repo <repo> — or go live from the version page with an admin sign-in")
  ```

- **`rcm check` token 행.** admin 은 `name (admin)` 그대로다. client 이고 `release` 가 비어 있지 않으면 `name · release: a, b` 다. 키가 없거나 빈 목록이면 `name` 그대로다. 상태 칸(ok)은 바뀌지 않는다. 결정 802 다.
- **doctor.** `"/api/whoami"` Shape 에 `"release": _NAMES` 를 선택 칸으로 더한다. 칸이 없으면 모름이다. 값이 문자열이거나 항목이 숫자면 알아볼 수 없는 답이다(GL18 의 (c) · (d)). 판정에는 쓰지 않는다. 결정 811 이다.

### 4.8 `rcm token` (결정 803 · 795 · 814)

- `rcm token add NAME --release REPO`: `--release` 는 여러 번 줄 수 있다. client 토큰과 grant 를 한 트랜잭션으로 만든다. `--admin` 이나 `--worker` 와 같이 주면 2 다. 실패하면 토큰 행도 남지 않는다. store 의 `add_token(…, kind="client", grants=…)` 호출 하나로 만든다(§4.5 의 표). url 해시는 CLI 가 설정에 있는 그 저장소의 url 로 계산한다.
- `rcm token grant NAME release --repo REPO` 와 `rcm token revoke-grant NAME release --repo REPO`: 이슈의 모양 그대로다. 두 번째 위치 인자는 지금 `release` 만 받는다. `grant` 는 CLI 가 설정에서 저장소와 golive 역할, 결정 808 의 저장소 확인을 본 뒤 `grant_release` 를 부른다.
- grant 거절: 종료 2 이고 stderr 에 이유 한 줄을 찍으며 행은 그대로다. 거절하는 경우는 없는 토큰, 폐기된 토큰, admin 토큰(「admin tokens can already go live」), worker 토큰, 브라우저 토큰(부모 이름을 말한다), 설정에 없는 저장소, 프로파일이 없거나 golive 역할이 없는 저장소, 교체 중, DB 잠김이다. golive 역할의 프리셋이 다른 저장소의 것이어서 결정 808 의 확인에 걸린 저장소도 golive 역할이 없는 저장소와 같이 종료 2 로 거절한다. store 가 거절한 이유는 `GrantRefused.reason` 마다 한 줄로 찍는다.
- 같은 grant 를 두 번 주면 종료 0 이고 `already granted` 를 찍으며 목록에는 한 번만 보인다. url 이 바뀐 grant 에 다시 grant 하면 해시를 지금 값으로 갈고 0 이다.
- revoke-grant: `revoke_release_grant` 를 부른다. 없는 grant 는 `GrantNotFound` 이고 종료 2 다. 설정에서 사라진 저장소의 grant 도 거둘 수 있다. 출력은 §4.5 대로다.
- `rcm token list`: 마지막 칸 `grants` 를 `paired from` 뒤에 더한다. 앞 네 열의 자리와 글자는 그대로다(PI27). 값은 `release:app` 꼴이고 여럿이면 쉼표로 잇는다. 설정에 없는 저장소는 `release:ghost (not configured)`, url 이 다르면 `release:app (url changed)`, grant 가 없으면 `—` 다. grant 는 `list_release_grants` 로 읽는다. 이 명령은 읽기만 하고 채우기를 부르지 않는다(§4.6). 설정은 `cmd_token` 이 이미 읽는다(`:6453`).
- `rcm token revoke`: `revoke_token_report` 의 결과를 §4.5 의 두 줄로 찍는다.

### 4.9 웹 (결정 809 · 824 · 827)

- `verifyToken` 이 `state.release = Array.isArray(me.release) ? me.release : null` 를 더 담는다(`web/app.js:6363` 옆). 토큰을 잊거나 바꾸는 다섯 자리는 모두 `state.release = null` 을 둔다(F45). 다섯 자리는 `:6212`(링크 교환), `:6314`(`tokenRejected`), `:6361`(whoami 401 · 403), `:6405`(잊기), `:6419`(다른 탭)이다. `null` 은 모름이고 닫힌 쪽이다. 그래서 다음 토큰의 확인이 끝나기 전에 옛 목록 때문에 보내기가 켜지는 일이 없다.
- `verifyToken` 의 두 갈래도 닫는다(결정 827). `me.bad` 갈래(`app.js:6361`)는 `state.admin = false` 와 `state.release = null` 을 둔다. `.catch` 갈래(`:6366-6371`)는 받아들이는 `tok` 이 지금 `state.token` 과 다를 때만 `state.admin = false` 와 `state.release = null` 을 둔다. 같은 토큰이면 앞서 확인한 값을 그대로 둔다. 변이 앵커가 걸린 줄(`:6325`, `:6354`, `:6218-6219`, `:6406`, `:6420`, `:6424`, `:6430`)은 고치지 않는다. 서버는 어느 경우든 권한을 다시 판정하므로 효과는 화면뿐이다.
- `goliveCtx` 에 `canRelease: state.admin === true || (state.release || []).indexOf(repo) >= 0` 를 더한다. `goliveModel` 의 첫 이유는 `if (!c.admin && !c.canRelease) why = T(lang, "golive.why.grant", {repo})` 로 바꾼다. `canOpen` 은 그대로다. 오늘도 admin 을 보지 않는다.
- 401 과 403 의 갈래는 순수 함수 `goliveRefusalAction(status)` 가 정한다(결정 824). 401 이면 `"forget"`, 403 이면 `"reread"`, 그 밖은 `"none"` 을 돌려준다.
  - `goliveGo`(`app.js:8780-8793`)는 `:8788` 에서 이 함수를 부른다. `"forget"` 이면 지금처럼 `tokenRejectedFor(res)` 를 부른다. `"reread"` 면 토큰을 지우지 않는다. 토스트를 띄우고 `verifyToken(state.token, true)` 로 권한을 다시 읽은 뒤 다시 그린다. `"none"` 이면 지금처럼 토스트만 띄운다.
  - 함수는 `storePure`(`app.js:4946`, 내보내는 자리 `:5847` 의 `store`)에 `goliveModel` 옆(`:4980`)으로 싣는다. node 시험은 `rcm.store.goliveRefusalAction` 으로 부른다(`tests/web/golive.test.js:11-12` 의 `S = rcm.store` 꼴).
  - 아스트라 지적 4 를 채택했고 변이 `m19-web-403-drops-token` 이 이 함수의 403 갈래를 바꾼다(§7).
- PR C 는 `PLAN.md:554` 의 「401/403 만 저장값 삭제」 뒤에 「(golive 출시의 403 `release_grant_required` 는 권한이 없다는 답이라 저장값을 지우지 않고 권한을 다시 읽는다 — M19 결정 809)」를 더한다(F46).
- i18n 에는 새 키 `golive.why.grant` 를 두 언어로 둔다. en 의 예는 「This token cannot go live for {repo} — ask for a release grant on the server.」다. `golive.why.admin` 은 쓰는 곳이 없어지면 지울 수 있다. 새 요약 코드의 키 `outcome.release_right_withdrawn` 두 언어는 PR A 가 더한다.
- 같은 페이지의 다른 admin 버튼(새 버전, 초안 버리기, 비밀, 심사 제출)은 그대로다.

### 4.10 알림 (결정 797)

새 사건은 만들지 않는다. 문서(`docs/configuration.md` 「Notifications」 근처)에 예 한 줄을 둔다. `presets = ["release-golive"]` 규칙의 훅이 `RCM_INPUTS` 를 JSON 으로 읽어 `mode == "release"` 인 것만 다루는 예다. plan 잡도 같은 프리셋이라 같이 불린다. `RCM_REQUESTER` 는 `store:<토큰 이름>` 이다. 「예약 · 시작 순간의 알림은 지원하지 않는다(`on` 은 종료 상태와 `irreversible_hold` 만)」는 문장도 하나 적는다.

### 4.11 문서

문서는 PR 마다 아래를 고친다.

- **PR A.**
  - `docs/release-contract.md`: 6절 첫 항목의 「admin token」을 「an admin token, or a client token granted release for that repository」로 바꾼다. 6절의 나머지 문장은 그대로다.
  - `docs/configuration.md`: 「### Release routes and the driver」 의 라우트 표에서 `POST …/release/golive` 행(`:541`)의 ``**admin for `mode = release`**`` 를 ``**admin or a release grant for `mode = release`**`` 꼴로 바꾼다(§12.3 의 B5). GL41 의 「golive 를 admin 만 한다는 문장이 없다」에는 이 행도 든다. 「### Release routes and the driver」 안의 `:606` 문단에서 golive 를 admin 목록에서 빼고 `release_grant_required` 403 문장을 더한다. 409 표에는 넣지 않는다. 403 이기 때문이다. 「### Going live (`golive`)」 안에서는 `release` 불릿(`:639`)의 (admin) 을 (admin or a release grant) 로 바꾸고 그 불릿 목록 바로 뒤에 문단 하나를 더한다. 새 문단은 누가 출시를 걸 수 있는지, grant 와 거두기, 폐기와 교체의 효과를 적는다.
  - `PLAN.md`: `:273` 의 whoami 행을 `{name, admin, kind, release}` 로 고치고 `:254` 의 토큰 문장에 `rcm token grant` 한 구절을 더한다.
- **PR B.**
  - `docs/commands.md`: `:39`, `:59`, `:56` 을 고친다. `:56` 은 `rcm pair` 행이고 여기에 「`--replace` 는 그 이름의 release grant 를 지우고 시작 전 출시 예약을 취소한다」를 더한다. `docs/commands.ko.md` 에서는 같은 세 행인 `:38`, `:58`, `:55` 를 고친다. `rcm token` 행(`:59`, ko 는 `:58`)의 첫 칸에는 F50 의 세 꼴을 두 언어에 글자 그대로 같게 적는다. `--repo` 와 `--release` 는 백틱 안에 적는다. 둘째 칸에는 grant 와 revoke-grant 가 하는 일을 적고 revoke 가 시작 전 출시 예약을 취소한다는 말도 적는다.
  - `docs/operating.md`: 「Removing a device or revoking its token?」(`:2310`)과 「### After `rcm pair --replace`」(`:2055`)에 문장을 더한다. 폐기와 교체가 출시 예약을 취소하고 교체는 grant 를 지운다는 문장이다. 「### Before you restore the database or revoke a token」(`:2041-2053`) 절에도 문장 하나를 더한다(결정 825). 옛 백업을 복원하면 출시 grant 와 출시 예약도 백업 때 모습으로 돌아온다는 문장이다. 복원 뒤에는 `rcm token list` 의 `grants` 칸과 예약된 출시를 보고 다시 정리하라고 적는다. 거뒀던 권한은 `rcm token revoke-grant` 로, 취소했던 예약은 `rcm cancel` 로 정리한다. 이 절을 읽는 잠금은 포함 여부만 보는 것(`tests/test_docs_m5tc.py:559-575`)뿐이라 문장을 더해도 된다.
  - `docs/configuration.md`: 「### Going live (`golive`)」 의 `sh` 예 블록(`:652-660`)에 grant 줄과 `this token cannot go live:` 줄을 더한다. 「## Priority, snapshot cache and notifications」 의 **Notifications** 불릿(`:1401-1441`) 뒤에는 notify 예를 둔다. 문장 하나도 더한다(결정 828). 권한이 거둬져 닫힌 마지막 시도는 로컬 레인이면 산출물 묶음이 없고 원격이면 올린 묶음이 남는다는 문장이다. 이 문장은 「### Going live (`golive`)」 에 A 가 둔 새 문단 바로 뒤가 아니라 B 의 `sh` 예 블록 뒤에 둔다. 그래서 A 구역과 줄이 겹치지 않는다.
  - 스킬 `rcm-store-connect/SKILL.md`: 예 한 절을 더한다. 프로젝트의 출시 스킬이 `rcm release golive … --plan --json` 의 `can_release` 를 먼저 읽는 예다. `false` 면 번호를 묻기 전에 「이 컴퓨터에서는 출시를 걸 수 없다」를 말한다. `null` 은 모름(옛 서버)이다. 그때는 보내 보고 거절을 그대로 보인다.
- **PR C.**
  - `docs/usage.md:1539-1540` 과 `docs/usage.ko.md:1446-1447`: 「admin 토큰이 있을 때만」을 「admin 토큰이거나 그 저장소의 출시 권한이 있는 토큰일 때」 꼴로 고친다.
  - `PLAN.md:554`: 한 구절을 더한다(§4.9).
- **문서 잠금.** 문서 잠금 시험은 `tests/test_docs_m19.py` 하나에 둔다. 결정 번호는 따로 두지 않는다. §5 의 shared 파일 규칙을 따르는 일이다. A 가 파일을 만들고 B 와 C 는 자기 머리글 아래에 함수만 더한다. 1판의 「문서 잠금이면」 조건은 없앤다. 짧은 검사는 `tests/test_docs_*.py` 만 돌리므로(CLAUDE.md) 문서만 바꾼 판에서도 이 시험이 돈다(B7). 시나리오 행은 GL41, GL42, GL43 이다. 문서를 읽는 단언은 모두 `tests/test_docs_m19.py` 에 둔다. GL27 의 「문서의 예가 이 시험과 같다」와 GL28 의 문서 문장도 이 파일의 B 절로 옮긴다. 그래서 새 시험 파일(`tests/test_release_grant_m19.py`, `tests/test_token_grant_cli_m19.py`, `tests/test_golive_web_m19.py`)은 문서를 읽지 않고 `tests/doc_readers.txt` 에 줄을 더하지 않는다. 줄을 더해야 하는 시험이 생기면 `tests/doc_readers.txt` 는 shared(더하기만) 파일로 다룬다.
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

PR 의 몫은 규칙 하나로 정한다(결정 826). 그 PR 의 변경이 빨갛게 만드는 기존 시험, 문서 잠금, 변이 앵커는 이 절의 표에 없어도 그 PR 의 몫이다. PR 을 구현하는 build-lead 는 표에 없는 자리를 찾으면 고치고 out.json 의 `scope_corrections` 에 적는다. 판정은 `rcm/ci` 가 그 PR 의 head 에서 초록인지로 한다.

B 와 C 는 A 의 브랜치 위에 쌓지만 A 의 head 는 A 의 변경만 담는다. A 의 head 에서 다른 PR 의 owns 에 든 파일이 빨개지면 그것은 A 의 몫이다. B 의 head 는 A 와 B 의 변경을, C 의 head 는 셋의 변경을 담는다. 그래서 B 의 변경이 A 의 owns 에 든 시험을 빨갛게 하면 그것은 B 의 몫이다. 그 파일은 B 가 고치고 `scope_corrections` 에 적는다.

`store.py` · `server.py` · `worker.py` · `remote_workers.py` · `cli.py` · `web/app.js` 에는 기존 변이의 앵커가 300개쯤 걸려 있다. 구현 담당은 첫 커밋 뒤와 마지막 커밋 뒤에 `./.venv/bin/python -m pytest tests/test_mutcheck_anchors.py -q` 를 돌려 앵커가 한 번씩만 맞는지 확인한다(`scripts/mutcheck.py:33687` 의 규칙, `tests/test_mutcheck_anchors.py:89`). 빨갛면 그 PR 이 앵커를 고친다(결정 826 의 규칙).

### PR 마다 바뀌는 겉모습

겉모습은 PR 이 바꾸는 출력, 응답, 표 구조, 문서 문장을 말한다. 아래 세 표는 PR 마다 바뀌는 겉모습, 그것을 읽는 것을 찾는 검색식, 찾은 자리 전부를 적는다. 검색식은 3판을 쓰며 레포 루트에서 `git grep -n` 으로 한 줄씩 실제로 돌렸다. 「판정」 칸은 그 PR 의 head 에서 빨강인지 초록인지를 적는다. 빨강이면 「고칠 파일」 칸의 파일이 그 PR 의 owns 나 shared 에 있다.

#### PR A 의 겉모습

| # | 바뀌는 겉모습 | 검색식 | 찾은 자리 전부 | 판정 | 고칠 파일 |
|---|---|---|---|---|---|
| A-1 | golive 문의 문구 · 코드(`going live needs an admin token`, `admin_required`) | `git grep -n -e 'going live needs' -e '"admin token" in err' -- tests scripts` · `git grep -n -F 'admin_required' -- tests` | `tests/test_release_golive.py:191`, `tests/test_cli_release_golive.py:194`, 변이 `scripts/mutcheck.py:2683-2691` / review · upload · 초안 · 버전 페이지의 것: `tests/test_server_release_routes.py:551`, `:667`, `tests/test_server_release_versions.py:399`, `:609`, `:752`, `:1261`, `tests/test_cli_release.py:179`, `tests/test_web_browser.py:2884`. 끝의 둘은 출시 문이 아니다. `tests/test_cli_release.py:179` 는 `release new` 의 시험이고 `tests/test_web_browser.py:2884` 는 버전 페이지의 읽기 전용 문구다. 둘 다 찾았지만 고칠 것이 없다(초록 그대로) | 앞 셋 빨강 / 나머지 초록(바꾸지 않는 문, 끝의 둘은 출시 문이 아님) | `tests/test_release_golive.py` · `tests/test_cli_release_golive.py`(A owns), `scripts/mutcheck.py`(shared, 앵커 고침) |
| A-2 | `/api/whoami` 사전에 `release` | `git grep -n -F '/api/whoami' -- tests` 에서 실서버 답을 `==` 로 견주는 줄 | 빨강 열한 곳(F22): `tests/test_client.py:181`, `tests/test_here_route_m12.py:171`, `:316`, `:318`, `tests/test_login_link_m8.py:98`, `:147`, `tests/test_pairing_server.py:1604`, `:1703`, `tests/test_server.py:188`, `tests/test_server_m3.py:378`, `:450-454` / 문서 잠금 `tests/test_docs_m12_summary.py:61-62`(`PLAN.md:273`) / 초록: 상태만 보는 실서버 아홉 곳(F22), 가짜 route(`tests/test_doctor_cli.py:137`, `:773`, `tests/test_cli_check_m14.py:110`, `:650`, `tests/test_ci_connect_watch.py:54` 등), doctor `Shape`(`doctor.py:1370-1389`, `:1466`, 모르는 키 무시) | 빨강 12 · 나머지 초록 | 여섯 시험 파일과 `tests/test_docs_m12_summary.py`(A owns), `PLAN.md`(shared, `:273`) |
| A-3 | DB 판 27 → 28 | `git grep -n -e 'DB_VERSION' -e 'user_version' -- tests` 에서 `27` 글자 · `git grep -l -F 'DB_VERSION - 1' -- tests` | 빨강 열다섯 곳(F39) / 초록 조건부: `tests/test_cli_serve_refusal.py:44-52`, `tests/test_setup_cli.py:277`, `:291`, `tests/test_store_m5i.py:179-195`(판 28 이 다 가진 스키마에서 멱등이면, F53 · GL20) | 빨강 15 · 조건부 3 | F39 의 열 파일(A owns) |
| A-4 | `jobs` 표 끝에 열 하나 | `git grep -l -e 'table_info(jobs)' -- tests` (열한 파일) | 빨강 넷(F51): `tests/test_irreversible_hold_m5tb.py:173`, `tests/test_job_link.py:242-243`, `tests/test_schedule_m5s.py:215`, `tests/test_store_m5n.py:209` / 초록: `tests/test_store_m5n.py:248`, `tests/test_store_m5p.py:379-380`, `tests/test_irreversible_hold_m5tb.py:137-145`(다시 붙인 열이 끝), 이름 · 집합으로 보는 `tests/test_outcome_store.py`, `tests/test_store.py`, `tests/test_store_m5.py`, `tests/test_store_m5b.py`, `tests/test_store_m5e.py:233`, `tests/test_store_m5h.py` | 빨강 4 | 네 파일(A owns, F39 로 이미 든다) |
| A-5 | `jobs` 삽입문 · 옛 스키마로 여는 생성 | `git grep -n -F 'INSERT INTO jobs' -- src` · `git grep -l -F 'db_v0_16_0_schema.sql' -- tests` · `git grep -n -F 'sqlite_master' -- tests` | 삽입문 둘(`store.py:3139-3145`, `_next_attempt_tx` `:4733-4795`) / `tests/test_routing_m7.py:1540-1584`(`test_r2_6`, 스키마 전체 비교 `:1559`, `:1579`) / 다른 `sqlite_master` 읽기 열여섯 줄은 표 · 색인 이름의 부분 집합이나 `in` 이다(`tests/test_store_m5.py:115`, `tests/test_store_m5b2.py:167`, `:228`, `tests/test_store_versions.py:123` 등) | 결정 822 로 초록. 픽스처 `tests/fixtures/db_v0_16_0_schema.sql` 은 고치지 않는다 | `tests/test_routing_m7.py` 는 A owns(F39 `:1096`) — `test_r2_6` 은 고치지 않는다 |
| A-6 | 새 표 `token_grants` · 판 28 의 Python 훅 | `git grep -n -e '_MIGRATIONS' -- tests` | `tests/test_store_m5h.py:286-295`(문자열 튜플), `tests/test_offline_gc.py:240`(실패 문장 주입) | 훅을 `_MIGRATIONS` 밖에 두고 문장 뒤에 돌리면 초록(F53) | 없음 |
| A-7 | `finish` 의 답 값(`retried` 대신 `cancelled`) | 2라운드에서 확인됨(§12.3) | 답의 키 그대로, 값 `cancelled` 는 이미 있다(`remote_workers.py:1838`) | 초록 | `worker.py` · `remote_workers.py`(A owns) |
| A-8 | 요약 코드 목록에 `release_right_withdrawn` | `git grep -n -e 'PLAUSIBLE' -- tests/test_outcome.py` · `git grep -n -F 'retries_exhausted' -- src tests` | `tests/test_outcome.py:48`, `:259`(집합 같음), `:590`(두 언어) / `tests/web/i18n.test.js:27-31`, `:58-90`, `:312-376`(F54) / 손 목록 `tests/web/i18n.test.js:176-190`(더하는 것은 선택) | `test_outcome.py:259` 는 항목을 더하지 않으면 빨강 | `tests/test_outcome.py`(A owns), `src/remote_ci_monitor/web/i18n.js` · `tests/web/i18n.test.js`(shared) |
| A-9 | 문서의 admin 문장(A 구역) | `git grep -n -e 'admin for' -e 'admin token' -e '(admin)' -- docs/configuration.md docs/release-contract.md PLAN.md` | `docs/configuration.md:541`, `:606`, `:639`, `docs/release-contract.md:439`, `PLAN.md:254`, `:273` / 잠금: `tests/test_docs_m5s.py:388-470`(6절 첫 두 문장, 그대로), `tests/test_docs_m12_summary.py:61-62`(A-2), `tests/test_server_release_versions.py:1456-1458`(golive 행 패턴 없음), `tests/test_examples.py`(서비스 예시, `tests/doc_readers.txt:13`) | 잠금은 초록 · GL41 이 새 문장을 잠근다 | `docs/release-contract.md`(A owns), `docs/configuration.md` · `PLAN.md`(shared, A 구역) |
| A-10 | 문서를 읽는 새 시험 | `git grep -n -e 'test_release_grant_m19' -- tests/doc_readers.txt` | 0건. A 의 새 시험은 문서를 읽지 않는다 | — | `tests/test_docs_m19.py`(shared, A 절) |

#### PR B 의 겉모습

| # | 바뀌는 겉모습 | 검색식 | 찾은 자리 전부 | 판정 | 고칠 파일 |
|---|---|---|---|---|---|
| B-1 | `rcm token list` 머리줄 · 행 꼬리에 `grants` | `git grep -n -e '"paired", "from"' -e 'header.index("pool")' -e 'split()\[3:\]' -- tests` 와 `git grep -n -e 'token", "list' -e 'list_rows(' -- tests` | 빨강(F49): `tests/test_cli_pair.py:793`, `:795-797`, `tests/test_cli_m5b2.py:181`, `:210` / 초록(포함 꼴 · 길이 함께 늘어남): `tests/test_cli_m5b2.py:194-201`, `:209`, `:229-231`, `tests/test_token_list_dead_browser.py:71-73`, `tests/test_follow_cli.py:809`, `tests/test_follow_rules.py:173`, `tests/test_docs_m5tc.py:474`, `:545`, `:742` / CI 밖 `scripts/acceptance/m5tc_live.sh:1601` | 빨강 5 | `tests/test_cli_pair.py` · `tests/test_cli_m5b2.py`(B owns 에 더한다) |
| B-2 | 파서에 `token grant` · `token revoke-grant` · `token add --release` · `--repo` | `git grep -n -e 'build_parser' -e '_SubParsersAction' -- tests` | `tests/test_docs_front_door.py:159-171`, `:178-198`, `:235-250`, `:254-262`(F50) / 파서에서 바로 읽는 것: `tests/test_follow_rules.py:45-69`, `tests/test_guard_production.py:842-845`, `tests/test_acceptance_m5tb_live.py:563`, `tests/test_docs_m5s.py:282-286`, `tests/test_docs_m5tb.py:171`(release-hold 행, 그대로) | `docs/commands.md:59` · `docs/commands.ko.md:58` 을 F50 대로 고치면 초록. 안 고치면 B 의 head 빨강 | `docs/commands.md` · `docs/commands.ko.md`(B owns). 시험 파일은 고치지 않는다 |
| B-3 | `rcm token revoke` 의 새 stderr 두 줄 | `git grep -n -E '"token", ?"revoke"\|"revoke", ' -- tests` · `git grep -n -e 'token revoke' -- 'tests/*.py'` | `tests/test_cli_m5b2.py:223-225`(포함), `:236-238`, `tests/test_e2e_leave_m10.py:211-212`(종료 코드), `tests/test_handover_retire.py:356`(종료 2), `tests/test_cli_serve_refusal.py:146`, `:182` / 안내 문구 읽기(`tests/test_setup_pair.py:732`, `tests/test_pairing_server.py:280` 등)는 다른 명령의 출력 | 초록 — 새 줄은 취소하거나 남긴 잡이 있을 때만 찍힌다 | 없음 |
| B-4 | `rcm release golive` 의 `--json` `can_release` · 사람 출력의 `next:` 생략 | `git grep -n -e 'next: rcm release golive' -e '_golive_plan_lines' -e '"can_release"' -- tests docs` · `git grep -n -e 'json.loads' -- tests/test_cli_release_golive.py` | `tests/test_cli_release_golive.py:86-106`(기본 토큰은 admin `tests/test_cli_release.py:51`, GOLIVE 프리셋의 저장소는 `app` `tests/test_server_release_routes.py:49-56` → `can_release` 참 → `next:` 줄 남음), `:108-117`, `:262-270`(키를 골라 읽음) / `docs/configuration.md:656`(B 가 고치는 예 블록) | 초록 | 시험 파일은 A owns. B 의 head 에서 빨개지면 규칙대로 B 가 고치고 `scope_corrections` 에 적는다 |
| B-5 | `rcm check` 의 token 행 | `git grep -n -F '"/api/whoami"' -- tests` · `git grep -n -F 'alice-laptop' -- tests/test_cli_check_config_server.py` | 실서버 `tests/test_cli_check_config_server.py:88`, `:251`(`alice`, grant 없음 → `alice` 그대로) / 가짜 route(키 없음 → `name` 그대로): `tests/test_cli_check_m14.py:110`, `:650`, `tests/test_cli_m5p_check.py:159`, `tests/test_docs_check_m14.py:61`, `tests/test_cli_schedule_m5s.py:67` 등 | 초록 | 없음 |
| B-6 | doctor 의 whoami `Shape` 에 선택 칸 | `git grep -n -F '/api/whoami' -- tests/test_doctor_cli.py` | `tests/test_doctor_cli.py:137`, `:322`, `:773`, `:815`, `:2088` | 초록(선택 칸) | `tests/test_doctor_cli.py`(B owns, GL18) |
| B-7 | 명령 · 운영 · 설정 문서(B 구역) | `git grep -n -e 'admin' -- docs/commands.md docs/commands.ko.md` · `git grep -n -e 'rcm token' -- tests/test_docs_m5tc.py tests/test_docs_m5z.py` · `git grep -n -e 'commands' -- tests/test_local_only.py tests/test_nowait_e2e.py` · `git grep -l -F '```toml' -- tests` | 고칠 줄: `docs/commands.md:39`, `:56`, `:59`, `docs/commands.ko.md:38`, `:55`, `:58`, `docs/operating.md:2041-2053`, `:2055`, `:2310`, `docs/configuration.md:652-660`, `:1401-1441` 뒤 / 잠금(모두 포함 꼴): `tests/test_docs_m5tc.py:474`, `:545`, `:559-575`, `:742`, `tests/test_docs_m5z.py:87-89`, `tests/test_local_only.py:1333-1346`(종료 코드 문단), `tests/test_nowait_e2e.py:440`(`rcm run` 행), `tests/test_tool_config_m8.py:217-226`(다른 절의 toml 블록) | 초록 · GL42 가 새 문장을 잠근다 | `docs/commands.md` · `docs/commands.ko.md` · `docs/operating.md`(B owns), `docs/configuration.md`(shared, B 구역) |
| B-8 | 스킬 `rcm-store-connect/SKILL.md` 의 새 절 | `git grep -l -e 'rcm-store-connect' -- tests` (훅 때문에 `store-connect` 로 찾았다) | `tests/test_skills_templates.py:214`, `:531`, `tests/test_skills_refresh_m15.py`(포함 · 파일 있음) | 초록 | `src/remote_ci_monitor/skills/rcm-store-connect/SKILL.md`(B owns) |
| B-9 | 문서를 읽는 새 시험 | `git grep -n -e 'test_token_grant_cli_m19' -- tests/doc_readers.txt` | 0건. GL27 의 문서 비교와 GL28 의 문서 문장은 `tests/test_docs_m19.py` B 절에 둔다(§4.11) | — | `tests/test_docs_m19.py`(shared, B 절) |

#### PR C 의 겉모습

| # | 바뀌는 겉모습 | 검색식 | 찾은 자리 전부 | 판정 | 고칠 파일 |
|---|---|---|---|---|---|
| C-1 | `goliveModel` 의 첫 이유(`golive.why.admin` → `golive.why.grant`) | `git grep -n -e 'golive.why' -e 'goliveCtx' -- tests scripts/mutcheck.py` | `tests/web/golive.test.js:75`(`{admin: false}` → `/admin/`) 빨강 / `:131-146`(다른 이유 키) 초록 / `tests/test_web_browser.py:3606`(admin 토큰, 번호 이유) 초록 | 빨강 1 | `tests/web/golive.test.js`(C owns) |
| C-2 | i18n 키 `golive.why.grant` | `git grep -n -e 'golive.why.admin' -- src tests` | `src/remote_ci_monitor/web/i18n.js:1822`, `:3544` / `tests/web/i18n.test.js:27-31`, `:58-90`(인자 `repo` `:69`), `:312-376`(한국어 규칙, F54) | 두 언어를 같이 더하면 초록 | `src/remote_ci_monitor/web/i18n.js`(shared, golive 키) |
| C-3 | `goliveGo` 의 403 · `verifyToken` 의 두 갈래 · 새 내보냄 | `git grep -n -e 'goliveGo' -e 'tokenRejectedFor' -e 'goliveModel' -- tests scripts/mutcheck.py` · `git grep -n -e 'mutcheck:' -- src/remote_ci_monitor/web/app.js` 의 `:6200-6440` 줄 | 변이 파일에 golive 웹 앵커는 없다. 고치는 줄 둘레의 앵커: `app.js:6218-6219`, `:6325`, `:6354`, `:6406`, `:6420`, `:6424`, `:6430`(고치지 않는다), 부팅 호출 근처 `scripts/mutcheck.py:21974` / 브라우저 `tests/test_web_browser.py:3546-3640`(admin 토큰) | 앵커 줄을 고치지 않으면 초록 | `src/remote_ci_monitor/web/app.js` · `tests/test_web_browser.py`(C owns) |
| C-4 | usage 문서 · `PLAN.md:554` | `git grep -n -e 'only with an admin token' -e 'admin 토큰이 있을 때만' -- tests docs` · `git grep -n -F '401/403' -- tests` | `docs/usage.md:1540`, `docs/usage.ko.md:1447` / 잠금 없음(`tests/web/m5n.test.js:288` 은 다른 문장) / `PLAN.md:554` 를 잠근 시험 없음 | 초록 · GL43 이 새 문장을 잠근다 | `docs/usage.md` · `docs/usage.ko.md`(C owns), `PLAN.md`(shared, `:554`) |
| C-5 | 변이 항목을 읽는 pytest · node 시험 | `git grep -n -e 'test_golive_web_m19' -- tests/doc_readers.txt` · 선례 `tests/test_hold_display_m5tb.py:516-521`(node 가 없으면 건너뜀) | 0건. 새 파일은 문서가 아니라 `scripts/mutcheck.py` 를 읽는다 | — | `tests/test_golive_web_m19.py`(새, C owns) |

### PR 표

표의 owns 는 그 PR 만 고치는 파일이고 shared 는 여러 PR 이 더하기만 하는 파일이다. 「레인」 칸은 PR 을 머지하기 전에 검증을 얼마나 깊게 하는지를 정한다(`workplan` 스킬 「Lane」). 세 PR 모두 full 이다. 오너가 2026-12-23 에 확인했다(결정 813).

| PR | 브랜치 | 내용 | 시작 조건 | 물결 | 함께 도는 것 | owns | shared (더하기만, 머지 순서) | 레인 |
|---|---|---|---|---|---|---|---|---|
| A | `feat/release-grant-store-server` | v28(`token_grants` · `jobs.release_auth`)과 그 트랜잭션 안의 옛 잡 채우기(모양 823), store 판정 · grant · 거두기 · 훑기 · 트랜잭션 계약 · 재확인 · 재시도 닫기, 잡 행 쓰기(822), 로컬 · 원격 finish 의 실제 끝 상태, 서버 문 · 역할 저장소 확인 · whoami `release` · plan `can_release` · `can_release_why`(829) · 우편함 janitor, 새 요약 코드, DB 판 · whoami · `jobs` 열 자리 잠금 고침, 계약 6절, configuration.md A 구역(`:541` 포함), PLAN.md A 줄 | 명세 머지 | 1 | B · C(겹쳐 쌓기) | `src/remote_ci_monitor/store.py` · `server.py` · `worker.py` · `remote_workers.py` · `core/outcome.py` · `release_state.py`(필요 시) · `docs/release-contract.md` · `tests/test_release_grant_m19.py`(새) · `tests/test_release_golive.py` · `tests/test_cli_release_golive.py` · `tests/test_server_release_routes.py` · `tests/test_outcome.py` · whoami 잠금 여섯 시험 파일과 문서 잠금 시험 하나(F22): `tests/test_client.py` · `tests/test_here_route_m12.py` · `tests/test_login_link_m8.py` · `tests/test_pairing_server.py` · `tests/test_server.py` · `tests/test_server_m3.py` · 문서 잠금 `tests/test_docs_m12_summary.py` · DB 판 · 열 자리 잠금(F39 · F51): `tests/test_frozen_m13.py` · `tests/test_irreversible_hold_m5tb.py` · `tests/test_job_link.py` · `tests/test_reuse_submit_m11.py` · `tests/test_routing_m7.py`(`test_r2_6` 은 고치지 않는다) · `tests/test_schedule_m5s.py` · `tests/test_store_m5n.py` · `tests/test_store_m5p.py` · `tests/test_store_migration_releases.py` · `tests/test_store_versions.py` | `CHANGELOG.md` · `scripts/mutcheck.py`(A 가 기존 변이 둘의 앵커를 고친다: `m5s-golive-release-without-admin`, `pair-replace-two-statements`) · `src/remote_ci_monitor/web/i18n.js`(outcome 키 둘만) · `tests/web/i18n.test.js`(목록 한 줄) · `docs/configuration.md`(A 구역) · `PLAN.md`(`:273` · `:254`) · `tests/test_docs_m19.py`(새로 만든다, A 머리글 아래 함수) · `tests/doc_readers.txt`(줄이 필요할 때만) — A 가 먼저 | full — DB 마이그레이션 · wire(whoami · golive 응답) · 동시성(거두기 · claim · 재시도) · 보안(토큰) |
| B | `feat/release-grant-cli` | `rcm token add --release` · `grant` · `revoke-grant` · `list` 칸 · `revoke` 출력, `rcm release golive` 의 `can_release` · cannot 줄 · 힌트, `rcm check` token 행, doctor Shape, notify 문서 예, commands(en · ko, F50 의 세 꼴) · operating(복원 절 포함) 문서, store-connect 스킬 절 | A 의 브랜치(겹쳐 쌓기), 머지는 A 뒤 | 1 | A · C | `src/remote_ci_monitor/cli.py` · `doctor.py` · `src/remote_ci_monitor/skills/rcm-store-connect/SKILL.md` · `docs/commands.md` · `docs/commands.ko.md` · `docs/operating.md` · `tests/test_token_grant_cli_m19.py`(새) · `tests/test_doctor_cli.py` · `tests/test_cli_pair.py` · `tests/test_cli_m5b2.py`(F49) | `CHANGELOG.md` · `scripts/mutcheck.py` · `docs/configuration.md`(B 구역) · `tests/test_docs_m19.py`(B 머리글 아래 함수) · `tests/doc_readers.txt`(줄이 필요할 때만) — A 뒤 | full — 보안(토큰 권한 명령) · 종료 코드 · 다른 프로세스와 서버의 경주(e2e) |
| C | `feat/release-grant-web` | `goliveModel` 의 grant 기준 · `state.release` 초기화 다섯 자리와 `verifyToken` 두 갈래(827) · `goliveRefusalAction`(824) · 403 토큰 보존 · `golive.why.grant`, usage 문서(en · ko), PLAN 웹 구절 | A 의 브랜치(겹쳐 쌓기), 머지는 B 뒤 | 1 | A · B | `src/remote_ci_monitor/web/app.js` · `tests/web/golive.test.js` · `tests/test_web_browser.py`(golive 절) · `tests/test_golive_web_m19.py`(새) · `docs/usage.md` · `docs/usage.ko.md` | `src/remote_ci_monitor/web/i18n.js`(golive 키만) · `CHANGELOG.md` · `scripts/mutcheck.py` · `PLAN.md`(`:554`) · `tests/test_docs_m19.py`(C 머리글 아래 함수) — B 뒤 | full — 웹 UI(390px 두 언어) · 보안(403 이 로그아웃) |

- owns 가 겹치지 않는지는 메인 세션이 `tools/dev_batch.py` 로 본다. 1판에서 B 의 owns 이던 `tests/test_cli_release_golive.py` 는 A 로 옮겼다. A 가 문의 문구를 바꾸면 `:194` 의 `"admin token" in err` 가 A 의 head 에서 빨개지기 때문이다(A1). B 의 새 CLI 시험은 그 파일이 아니라 새 파일에 둔다. 2라운드에서는 B 의 겉모습 표(B-1)가 `tests/test_cli_pair.py` 와 `tests/test_cli_m5b2.py` 를 찾았고 두 파일을 B 의 owns 에 넣었다.
- 공유 파일의 구역은 머리글 이름으로 나눈다(B8).
  - `docs/configuration.md`: A 는 「### Release routes and the driver」 의 라우트 표에 있는 `POST …/release/golive` 행(`:541`)과 `:606` 문단, 「### Going live (`golive`)」 의 불릿 목록, 그 바로 뒤의 새 문단을 고친다. B 는 「### Going live (`golive`)」 의 `sh` 예 블록과 「## Priority, snapshot cache and notifications」 의 **Notifications** 불릿 뒤를 고친다. 겹치는 줄이 없다.
  - `PLAN.md`: A 는 `:273` 과 `:254` 를, C 는 `:554` 를 고친다.
  - `tests/test_docs_m19.py`: 머리글은 `# ── PR A …`, `# ── PR B …`, `# ── PR C …` 셋이다. 각 PR 은 자기 머리글 아래에만 더한다.
  - `scripts/mutcheck.py`: 새 변이는 PR 마다 덩어리를 따로 둔다. 기존 변이 둘의 앵커를 고치는 일은 A 의 것이다.
- 판은 1.1.0 을 추천한다(결정 812). DB 마이그레이션(내리려면 백업을 복원해야 한다), 새 CLI 명령, 새 wire 키가 든다. 뒤로 맞는 기능 추가라서 SemVer 의 minor 다. 선례도 있다. 0.x 시절에 DB 를 올린 판은 minor 였다(v0.13.0 이 DB v27, CHANGELOG). 1.0.1 에는 기능도 있었지만 DB 는 그대로였다.

## 6. 진행 체크리스트

진행하면서 상태 칸을 채운다. 지금은 모두 ☐ 다.

| # | 할 일 | PR | 기대는 것 | 상태 |
|---|---|---|---|---|
| 1 | 명세 PR 머지(오너의 레인 확인은 2026-12-23 에 받았다) | — | — | 끝 (#403) |
| 2 | A: v28 마이그레이션 · `_SCHEMA_V1` · 마이그레이션 안의 옛 잡 채우기(`_backfill_release_auth_tx`, 모양은 결정 823) · DB 판 잠금 열다섯 자리 · `jobs` 열 자리 잠금 넷(F51) · 픽스처 시험(GL20 · GL35) | A | 1 | 끝 (#404) |
| 3 | A: store 함수와 단위 시험 — `release_right` · `_release_right_tx` · `_release_auth_valid_tx`(NULL 은 유효) · `grant_release` · `revoke_release_grant` · `list_release_grants` · `add_token(grants=)` · `revoke_token_report` · `_withdraw_release_rights_tx`, `revoke_token` · `add_paired_token(replace=True)` · `delete_token_row` 의 `_write()` 계약, 변이 `pair-replace-two-statements` 앵커 고침(GL13 · GL45 · GL46) | A | 2 | 끝 (#404) |
| 4 | A: 서버 문 · 역할 저장소 확인 · `_golive_release_allowed` · `_create_job_tx` 재확인과 UPDATE(결정 822, `test_r2_6` 초록) · `finish(RETRIED)` 닫기 · `worker.py` · `remote_workers.py` 의 실제 끝 상태 · 새 요약 코드(GL1~5 · 7~9 · 14 · 31~33 · 38) | A | 3 | 끝 (#404) |
| 5 | A: whoami `release` · plan `can_release` · `can_release_why`(808 · 829 반영) · 우편함 janitor · whoami 잠금 열한 곳과 문서 잠금 하나 고침(GL15 · GL30) | A | 4 | 끝 (#404) |
| 6 | A: 변이(GL29, §7 변이 표의 A 행) · 문서(계약 6절 · configuration A 구역과 `:541`) · PLAN.md `:273` · `:254` · `tests/test_docs_m19.py` A 절(GL41) · CHANGELOG · §5 A 겉모습 표의 자리를 A 의 head 에서 다시 돌려 확인 | A | 4 · 5 | 끝 (#404) |
| 7 | B: `rcm token` 하위 명령 · 목록 칸(`tests/test_cli_pair.py` · `tests/test_cli_m5b2.py` 고침) · 폐기 출력(GL6 · 10~12 · 21~23 · 34 · 44) | B | 3 (A 브랜치) | 끝 (#405) |
| 8 | B: `rcm release golive` · `rcm check` · doctor(GL16~19 · 36 · 37) | B | 5 | 끝 (#405) |
| 9 | B: notify 예 · 문서(commands en · ko 의 F50 꼴 · operating 의 복원 · 폐기 · 교체 절 · configuration B 구역) · 스킬 절 · `tests/test_docs_m19.py` B 절(GL27 의 문서 비교 · GL28 · GL42) · 변이(GL39) · CHANGELOG · §5 B 겉모습 표의 자리를 B 의 head 에서 다시 돌려 확인 | B | 7 · 8 | 끝 (#405) |
| 10 | C: 웹 모델 · `state.release` 초기화 다섯 자리와 `verifyToken` 두 갈래(827) · `goliveRefusalAction`(824) · i18n · usage en · ko · PLAN.md `:554` · `tests/test_docs_m19.py` C 절(GL43) · 브라우저 시험(GL24~26) · 변이와 node 시험(GL40) · CHANGELOG · §5 C 겉모습 표의 자리를 C 의 head 에서 다시 돌려 확인 | C | 5 (A 브랜치) | 끝 (#406) |
| 11 | A 머지 → B 머지 → C 머지(`tools/merge_pr.py`) | A · B · C | 6 · 9 · 10 | 끝. A(#404) → C(#406) → B(#405) 순서로 머지했다(§13) |
| 12 | 1.1.0 릴리스(dev → main) · 개인정보 점검(§8) · 운영 반영 전 결정 817 의 운영 DB 읽기 전용 확인과 보고 · 운영 반영 · 오너 grant 한 줄 | — | 11 | 진행 중. 판 올림은 `release/v1.1.0` |

## 7. 시험 계획

시나리오 표는 시나리오 작성자가 구현을 보기 전에 쓴 표(`scenarios-1.md`, 핸드오프 폴더)로 만들었다. 그 표에서 바꾼 것은 §12.1 에 있다. 표에 나오는 이름은 일반 낱말이다(§8). `macbook` 은 `app` 의 grant 를 가진 client 토큰, `alice` 는 grant 가 없는 client 토큰, `boss` 는 admin 토큰이다. `app` 과 `other` 는 설정에 있는 저장소이고 `ghost` 는 설정에 없는 저장소다. `macbook2` 는 grant 를 가진 또 하나의 client 토큰이다. GL46 에서는 `app` 의 grant 를, GL15 (e) 에서는 `ghost` 의 grant 를 가진다. 「회귀 잠금」 표시가 붙은 행은 이미 있는 동작을 잠근다. 고치기 전에도 초록이므로 redgreen 영수증에 넣지 않는다. GL7 · GL8 · GL9 · GL28 · GL30 · GL37 이 그 행이다.

<!-- scenario-prefix: GL -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| GL1 | `alice`(권한 없음)가 `app` 의 `mode=release` 를 본문이 모두 맞게(성공한 낡지 않은 plan · 승인 · 사람이 친 번호) 보내고, 같은 요청을 plan 이 아예 없는 상태에서도 보낸다 | 두 경우 모두 HTTP 403, 본문 `code` 는 `release_grant_required`(`admin_required` 아님) 이고 plan 이 없어도 409 가 아니며, 요청 전후 golive 프리셋 잡 수가 같다 | 단위 | A |
| GL2 | `macbook`(`app` grant)과 `boss`(admin)가 각각 `app` 의 `mode=release` 를 지금 보낸다(plan · 승인 · 번호 맞음) | 둘 다 202 이고 본문 키는 `job_id` · `joined` · `state` · `sha` · `submission` 그대로이며, `GET /jobs/N` 의 macbook 잡은 `requester.name` `macbook` · `requester.label` `store:macbook` · golive 프리셋 · `inputs.mode` `release` 이고, 그 문서의 키 집합은 `boss` 잡의 문서와 같으며 `release_auth` 라는 키가 어느 단계에도 없다(결정 820) | 단위 | A |
| GL3 | `macbook` 이 `start_in_seconds` 와 `start_at` 으로 `app` 출시를 각각 예약한다(결정 793) | 201, `state` `scheduled`, `not_before` 가 요청 시각 + 그 초(또는 그 시각), `submission` 이 있어 admin 의 같은 요청과 같은 모양이다 | 단위 | A |
| GL4 | `macbook`(grant 는 `app` 뿐)이 설정에 있는 `other` · 이름이 `app` 으로 시작하는 `app2` · 설정에서 `app` 을 `app2` 로 바꾸고 reload 한 뒤의 `app2` 로 `mode=release` 를 보내고, `other` 의 `mode=plan` 도 보낸다 | release 셋은 모두 403 `release_grant_required` 이고 잡이 없으며(이름은 글자 그대로), `other` 의 plan 은 202 로 plan 잡이 생긴다 | 단위 | A |
| GL5 | `macbook` 이 `app` 출시 조건이 어긋난 요청을 보낸다: plan 없음 · plan failed · plan 낡음 · 미승인 · 두 스토어 승인 빌드 다름 · 번호 다름 · `auto` · 같은 build_name 출시가 이미 예약됨 | 각각 `boss` 가 같은 본문으로 받는 상태 코드와 `code` 와 같고(409 `golive_plan_required` · `golive_plan_required` · `golive_plan_stale` · `golive_plan_blocked` · `build_number_mismatch` ×3 · `golive_running` + 기존 `job_id`), 새 잡이 없다 | 단위 | A |
| GL6 | 시험 서버를 켠 채, 다른 프로세스의 CLI 로 `macbook` 권한 없이 출시 요청 → `rcm token --config … grant macbook release --repo app` → 같은 토큰 값으로 요청 → `revoke-grant` → 같은 값으로 요청 | 응답이 403 → 202 → 403 이고 재시작 · reload 없이 토큰 값이 그대로이며 마지막 요청 전후 잡 수가 같다 | e2e | B |
| GL7 | `macbook` · `alice` · `boss` 가 `POST /jobs` 로 golive 프리셋 `mode=release` 를 보내고, `read_auth=basic` 서버에 Basic(`macbook:<토큰>`)만 단 `POST …/release/golive` mode=release 를 보낸다 | `POST /jobs` 는 셋 모두 409 `release_route_required`, Basic 만 단 쓰기는 401 이고, 어느 쪽도 잡이 없다 — 회귀 잠금: 고치기 전에도 초록, redgreen 영수증에 넣지 않는다 | 단위 | A |
| GL8 | `macbook` 이 admin 만 하는 일을 보낸다: pause · resume · reload · gc · release-hold · bump · 프리셋보다 높은 priority · golive 아닌 프리셋 `--machine` · recheck · repo-share · pair · handover · merge · 비밀 쓰기 · 지우기 · 버전 초안 만들기 · 지우기 · 목록 파일 쓰기 · review `mode=submit` · upload `mode=upload` · 드라이버 start · confirm · abort · retry | 각각 grant 없는 `alice` 의 같은 요청과 같은 403 상태 · 문구 · `code` 이고 큐 · 설정 · 홀드 · 우선순위 · 비밀 · 초안 행 · 잡이 그대로다 — 회귀 잠금: 고치기 전에도 초록(grant 가 없는 `macbook` 은 `alice` 와 같다), redgreen 영수증에 넣지 않는다 | 단위 | A |
| GL9 | worker 토큰과, grant 가 있었지만 폐기된 `macbook` 이 `app` 의 `mode=release` 를 보낸다 | worker 토큰은 403 `worker tokens cannot use the client API`, 폐기된 토큰은 401 이고 둘 다 잡이 없다 — 회귀 잠금: 고치기 전에도 초록, redgreen 영수증에 넣지 않는다 | 단위 | A |
| GL10 | `macbook` 의 `app` 출시 잡 셋(예약 · 대기 · 75 뒤 기다리는 다음 시도)이 있는 채 서버를 켜 두고 CLI 로 `revoke-grant macbook release --repo app` | 셋 모두 `cancelled` · `cancelled_by` `release-right-withdrawn` 이고, `tick_schedule` 을 시작 시각 뒤로 돌려도 승격 · 실행되지 않으며 `rcm wait --job N` 은 2 로 끝난다 | e2e | B |
| GL11 | 같은 `revoke-grant` 가 `running` 인 `macbook` 의 `app` 출시 잡 · `macbook` 의 `app` plan 잡 · `macbook` 의 `other` 출시 잡 · `boss` 와 다른 grant 토큰의 `app` 출시 잡 · 끝난 잡과 함께 있다 | 이 잡들의 상태와 `cancelled_by` 가 그대로이고 running 잡은 `cancelling` 도 되지 않으며, 명령 stderr 가 그 running 잡 번호를 `still running: #N` 으로 알리고 종료 0 이다 | e2e | B |
| GL12 | 시작 전 출시 잡을 가진 채 `rcm token revoke macbook`(grant 토큰)과 `rcm token revoke boss`(admin 이 건 예약 · `boss-web` 브라우저가 건 예약 포함)를 각각 돌린다(결정 794) | 두 경우 모두 그 토큰(과 그 토큰에서 나온 브라우저 토큰)이 건 시작 전 출시 잡이 `cancelled` 이고 grant 행이 사라지며, 다른 토큰의 출시 잡과 plan 잡은 그대로다 | e2e | B |
| GL13 | 주입한 지연으로 `macbook` 의 출시 요청이 문을 지난 직후 · 잡 삽입 직전에 다른 Store 연결의 거두기(grant 삭제 + 훑기)가 커밋되게 하고, 반대 순서(삽입 커밋 뒤 거두기)도 돌린다 | 앞 순서는 403 `release_grant_required` 로 잡이 없고, 뒤 순서는 그 잡이 `cancelled` 이며, 두 경우 모두 거두기가 끝난 뒤 (macbook · `app` · release) 의 시작 전 잡이 0 개다 | 단위 | A |
| GL14 | `macbook` 으로 받은 `macbook-web` 브라우저 토큰이 `app` 출시를 보낸다, `macbook` 의 grant 를 거둔 뒤 다시 보낸다(결정 791) | 처음은 202 이고 `macbook-web` 자기 grant 행은 없으며, 거둔 직후 같은 브라우저 토큰의 요청은 403 `release_grant_required` 이고 그 토큰은 여전히 whoami 200 이다 | 단위 | A |
| GL15 | `/api/whoami` 를 (a) `macbook` (b) `alice` (c) `boss` (d) worker 토큰 (e) 설정에 없는 `ghost` 의 grant 를 가진 `macbook2` (f) `boss-web` 로 부르고, (g) `app` 의 golive 역할이 `repo = "other"` 인 프리셋을 가리키게 설정을 바꿔 reload 한 뒤 `boss` 와 `macbook` 으로 부른다 | `name` · `admin` · `kind` 는 지금과 같고 `release` 는 (a) `["app"]` (b) `[]` (c) golive 역할이 있고 그 프리셋이 그 저장소의 것인 설정 저장소 전부 (d) `[]` (e) `ghost` 없음 (f) (c) 와 같음 (g) 둘 다 `app` 없음이며, `store.list_tokens` 가 예외를 던져도 whoami 는 200 이다 | 단위 | A |
| GL16 | 진짜 서버에 진짜 CLI 로 `rcm release golive app --build-name X --plan` 을 `macbook` · `alice` · `boss` 로 `--json` 있이와 없이 돌린다 | `--json` 의 `can_release` 가 `true` · `false` · `true` 이고 `job_id` · `state` · `plan` 은 그대로이며, 사람 출력은 `alice` 의 stdout 에만 `this token cannot go live:`(`alice` · `app` 포함) 줄이 있고 `next:` 줄이 없으며, 종료 코드는 셋 모두 plan 잡의 코드다. `can_release_why` 는 `alice` 가 `"release_grant_required"`, 나머지 둘이 `null` 이다. 역할 프리셋이 다른 저장소를 가리키게 한 설정에서는 `boss` 도 `can_release` 가 `false`, `can_release_why` 가 `"role_not_configured"` 이고 stdout 에 `rcm token grant` 가 없다 | e2e | B |
| GL17 | 옛 서버(whoami 에 `release` 없음 · plan 응답에 `can_release` 없음)에 새 CLI 로 같은 plan 과 `rcm check` 를 돌린다 | `--json` 의 `can_release` 는 `null` 이고 사람 출력에 `cannot go live` 줄이 없고 `next:` 줄은 지금처럼 있으며, plan · check 종료 코드와 token 행 글자(`name` · `(admin)`)가 지금과 같다 | 단위 | B |
| GL18 | doctor 가 whoami 답의 `release` 가 (a) 없음 (b) `["app"]` (c) `"app"` (d) `[1]` (e) worker 의 `[]` 인 서버를 읽는다 | (a)(b)(e) 는 읽을 수 있는 답이라 발견이 없고 종료 코드가 같으며, (c)(d) 는 `admin` 이 `"yes"` 일 때와 같은 「알아볼 수 없는 답」 결과다 | 단위 | B |
| GL19 | `alice` 가 `rcm release golive app --build-name 1.0.1 --confirm-build-number 185` 를 보낸다 | 종료 2 이고 stderr 에 `this token (alice) cannot go live for app` 와 `hint:` 줄의 `rcm token grant alice release --repo app` 가 있으며, 토큰 값은 어디에도 없고 `admin token` 이라는 말이 없다 | 단위 | B |
| GL20 | admin · client · worker · 짝지은 · `<이름>-web`(login_parent 행 포함) · 폐기된 토큰과 시작 전 golive 출시 잡이 든 v27 픽스처 DB 를 새 빌드가 연다(운영 DB 아님) | `user_version` 28 이고 `backup/rcm.sqlite3.v27.bak` 가 v27 로 열리며, 모든 토큰의 열이 올리기 전과 같고 grant 는 0 행이며, 새로 만든 DB 와 올린 DB 의 `token_grants` · `jobs.release_auth` 구조가 같고, 이미 v28 구조가 있는 번호 27 DB 도 오류 없이 오른다 | 단위 | A |
| GL21 | `rcm token add NAME --release app` 을 돌리고 `rcm token list` 를 본다 | 토큰 값이 stdout 에 한 번 · stderr 에 `created — shown once` 줄이 있고, `list` 의 그 행은 kind `client` · 마지막 칸 `release:app` 이며 앞 네 열의 자리와 글자는 지금과 같고, 새 토큰의 whoami `release` 가 `["app"]` 이다 | 단위 | B |
| GL22 | `rcm token` 거절: 없는 토큰 · 폐기된 토큰 · 브라우저 토큰에 grant · `add … --release app --admin` · `--worker` · 없는 grant 의 revoke-grant · 교체 중 · 다른 프로세스가 쓰기 잠금을 쥔 동안의 grant | 모두 종료 2 · stderr 이유 한 줄이고 토큰 표와 grant 표가 그대로이며(`add … --release` 가 실패하면 토큰 행도 없다) 트레이스백이 없다 | 단위 | B |
| GL23 | `rcm token` 의 가장자리(결정 795): (a) admin 에 grant (b) worker 에 grant (c) 설정에 없는 저장소 · golive 역할 없는 저장소 · golive 역할의 프리셋이 다른 저장소의 것인 저장소로 grant (d) 같은 grant 두 번 (e) 폐기 뒤 `rcm pair --replace` 로 되살린 토큰 (f) 폐기 안 된 짝 토큰(`app` 출시 예약을 가진)의 `--replace` | (a)(b)(c) 는 종료 2 · 행 그대로, (d) 는 종료 0 이고 `list` 에 `release:app` 한 번, (e)(f) 는 replace 뒤 그 이름의 grant 가 0 행이고 `app` 출시가 403 이며, (f) 의 예약은 `cancelled` · `cancelled_by` `release-right-withdrawn` 이다 | 단위 | B |
| GL24 | `macbook` 으로 로그인한 브라우저(admin 아님)가 `app` 의 승인된 버전 페이지를 열고 영역을 열어 승인 번호를 맞게 친다 | `[data-golive="open"]` · `[data-golive="go"]` 가 켜지고 `[data-golive-why]` 가 비며, 같은 페이지의 새 버전 · 초안 버리기 · 비밀 버튼은 꺼진 채다 | 브라우저 | C |
| GL25 | `alice` 로 같은 페이지를 열고 영역을 열어 번호를 맞게 친다(영어 · 한국어, 390px) | 보내기가 꺼지고 `[data-golive-why]` 가 grant 이유 문구이며(「Needs an admin token.」 · 「admin 토큰이 있어야 합니다.」 아님), 390px 에서 `scrollWidth ≤ clientWidth` 이고 토큰 값이 없다 | 브라우저 | C |
| GL26 | `macbook` 으로 영역을 연 채 (a) 서버에서 grant 를 거둔 뒤 보내기를 누르고, (b) 다른 탭에서 토큰을 `alice` 것으로 바꾸고 그 whoami 답을 붙잡아 둔 채 영역을 다시 그린다 | (a) 403 이유가 토스트로 보이고 `localStorage` 의 `rcm.token` 이 그대로이며 토큰 버튼이 로그인 상태이고, 다시 그린 영역의 보내기가 꺼지고 GL25 의 이유가 보인다. (b) 확인이 끝나기 전에도 보내기가 꺼져 있다(`state.release` 가 `null`) | 브라우저 | C |
| GL27 | `presets = [golive 프리셋]` 인 `[[notify]]` 에 env 를 파일로 쓰는 가짜 훅을 달고 `macbook` 의 출시 잡(성공)과 같은 프리셋의 plan 잡을 끝낸다 | 훅은 잡마다 한 번 불리고 출시 잡의 env 는 `RCM_REQUESTER=store:macbook` · `RCM_STATE=succeeded` · `RCM_EVENT=job_finished` · `RCM_INPUTS` 의 `mode` `release` 이며 plan 잡은 `mode` `plan` 이다(문서의 예와 같은지는 GL42 가 본다) | e2e | B |
| GL28 | `[[notify]]` 의 `on` 에 `scheduled` · `running` 을 적은 설정을 읽고, configuration.md 의 notify 절을 읽는다(결정 797) | 둘 다 지금처럼 설정 오류(`on must be terminal states or irreversible_hold`, `config.py:933`)이고 문서가 「예약 · 시작 알림은 지원하지 않는다」를 말한다. 시험은 문서를 읽으므로 `tests/test_docs_m19.py` 의 B 절에 둔다 — 회귀 잠금: 설정 오류는 고치기 전에도 초록이고 문장은 문서 잠금이다, redgreen 영수증에 넣지 않는다 | 단위 | B |
| GL29 | `scripts/mutcheck.py` 변이(PR A): (a) 출시 문의 권한 검사 제거 (b) grant 의 저장소 비교 제거 (c) `_create_job_tx` 재확인 제거 (d) 거두기 훑기가 holder · 저장소를 가리지 않음 (e) `finish(RETRIED)` 의 권한 확인 제거 (f) 문의 url 해시 비교 제거 (g) 마이그레이션 28 이 채우기를 건너뜀, 그리고 기존 `m5s-golive-release-without-admin` · `pair-replace-two-statements`(새 앵커) | 아홉 모두 앵커가 코드에 한 번 있어 적용되고, 각각 아래 변이 표의 죽이는 시험(모두 A 의 pytest)이 빨개진다. (d) 는 GL46 이 죽인다 | 단위 | A |
| GL30 | 바뀐 토큰 읽기를 쓰는 다른 길: 짝지은 client 토큰(`--replace` 포함) · `rcm web` 의 `<이름>-web` 표 · Python 원격 워커 기동(whoami 읽기) | 모두 지금처럼 되고 짝짓기 · 표는 grant 행을 만들지 않으며 로그인 표의 종류는 부모 admin 이면 admin 아니면 client 이고 Python 워커는 `release` 가 든 whoami 로 뜬다 — 회귀 잠금: grant 행 0 개라는 단언 말고는 고치기 전에도 초록, redgreen 영수증에 넣지 않는다 | e2e | A |
| GL31 | `macbook` 의 `app` 출시 잡이 `running` 인 채 (a) 로컬 레인에서 grant 를 거두고 그 시도가 75 로 끝난다 (b) 원격 워커가 집은 같은 잡에서 grant 를 거두고 워커가 75 로 finish 를 보낸다 (c) grant 는 그대로 두고 설정의 `app` url 을 바꿔 reload 한 뒤 그 시도가 75 로 끝난다 (d) `boss` 가 건 같은 잡에서 `boss` 를 폐기하고 그 시도가 75 로 끝난다 (e) 짝지은 `macbook` 을 `add_paired_token(replace=True)` 로 교체하고 그 시도가 75 로 끝난다(결정 810 · 816 · 818, F56) | (a)(b)(d)(e) 는 다음 시도 행이 생기지 않고 그 시도는 `cancelled` · `cancelled_by` `release-right-withdrawn` · `summary_code` `release_right_withdrawn` · `exit_code` 75 이며 `rcm wait` 는 2 이고, (a) 의 워크스페이스 보존은 `cancelled` 잡의 규칙을 따르고 그 시도의 산출물 묶음은 없으며(결정 828), (b) 의 finish 답은 키가 `job_id` · `state` 둘이고 `state` 가 `cancelled` 다. (c) 는 다음 시도가 `scheduled` 로 생긴다 | 단위 | A |
| GL32 | `macbook` 에 `app` grant 를 준 뒤 설정에서 `app` 의 url 을 바꾸고 reload 하고 `mode=release` 를 보낸다(결정 796) | 403 `release_grant_required` 이고 잡이 없다 | 단위 | A |
| GL33 | `app` 프로파일의 golive 역할이 `repo = "other"` 인 프리셋을 가리킨 설정에서 `boss` 와 `macbook` 이 `app` 의 `mode=release` 를 보내고 `mode=plan` 도 보낸다(결정 808 · 821). 역할이 맞는 설정에서도 `alice` 와 `macbook` 이 `mode=plan` 을 보낸다(결정 829) | release 는 둘 다 409 `role_not_configured`(본문 `role` `golive`)이고 잡이 없으며, plan 은 202 이고 응답의 `can_release` 가 둘 다 `false`, `can_release_why` 가 둘 다 `"role_not_configured"` 다. 역할이 맞는 설정의 plan 응답은 `alice` 가 `can_release` `false` · `can_release_why` `"release_grant_required"`, `macbook` 이 `true` · `null` 이다 | 단위 | A |
| GL34 | 시험 서버에 `on = ["cancelled"]` 가짜 훅 `[[notify]]` 를 달고, 다른 프로세스의 CLI `revoke-grant` 가 `macbook` 의 예약 출시 잡을 취소한다(결정 806) | 훅이 그 잡에 대해 정확히 한 번, 명령이 끝난 뒤 janitor 두 바퀴(10초) 안에 불리고 `/jobs/N/events` 가 `job_finished` 를 보낸다 | e2e | B |
| GL35 | `tests/fixtures/db_v0_16_0_schema.sql`(v27 스키마, `release_auth` 열과 `token_grants` 표가 없다)로 만들고 `user_version` 을 27 로 찍은 v27 픽스처 DB 를 새 빌드의 `Store` 로 연다. 든 잡: (a) `boss` 가 릴리스 라우트로 건 예약 golive 출시(`requester_label` `store:boss`, `mode` `release`, git_ref 소스, `build_name` · `platform` · 숫자 `confirm_build_number`) (b) `boss-web` 이 같은 모양으로 건 예약 출시 (c) 폐기된 admin `old` 가 건 예약 출시와, 부모가 폐기된 `old2-web` 이 건 예약 출시 (d) 폐기된 admin `old3` 이 건 `running` 출시 (e) `boss` 의 `mode` `plan` 잡과, label 이 `store:alice` 인 client `alice` 의 `mode` `release` 입력 잡 (f) `boss` 가 `POST /jobs` 로 golive 가 아닌 프리셋에 `inputs.mode` `release` · label `store:boss` 를 달고 tree 소스로 건 예약 잡과, git_ref 소스이지만 `platform` 과 `confirm_build_number` 가 없는 같은 꼴의 예약 잡(결정 807 · 817 · 823) | 여는 순간(판 올림과 같은 커밋) (a)(b) 의 `release_auth` 는 `via` `admin` · `holder` `boss` · `url_sha256` null 이고 그 뒤 `store.revoke_token("boss")` 가 둘을 `cancelled` · `release-right-withdrawn` 으로 닫으며, (c) 둘은 `cancelled` · `release-right-withdrawn` 이고 `closed_by_cli:<id>` 행이 있으며, (d) 는 `holder` `old3` 이고 75 로 끝나면 다음 시도가 없고, (e) 와 (f) 는 `release_auth` 가 NULL 그대로이고 `revoke_token("boss")` 뒤에도 (f) 둘은 `scheduled` 다 | 단위 | A |
| GL36 | 새 서버에 `macbook` · `boss` · `alice` 로 `rcm check` 를 돌린다 | token 행이 각각 `macbook · release: app` · `boss (admin)` · `alice` 이고 상태와 종료 코드는 지금과 같다 | 단위 | B |
| GL37 | 새 CLI 가 옛 서버의 403 `admin_required` 를 받는다 | 종료 2 이고 stderr 에 `rcm token grant` 힌트가 없다 — 회귀 잠금: 고치기 전에도 초록, redgreen 영수증에 넣지 않는다 | 단위 | B |
| GL38 | `macbook` 과 `boss` 가 같은 build_name 의 `app` 출시를 동시에 보낸다(장벽으로 맞춤) | 잡은 정확히 하나이고 다른 하나는 409 `golive_running` 이다 | 단위 | A |
| GL39 | `scripts/mutcheck.py` 변이(PR B): plan 응답에 `can_release` 가 없으면 CLI 가 `true` 로 읽는다 | 앵커가 코드에 한 번 있어 적용되고 GL17 의 pytest 가 빨개진다 | 단위 | B |
| GL40 | `scripts/mutcheck.py` 변이(PR C): `goliveRefusalAction(403)` 이 `"forget"` 을 돌려준다(`goliveGo` 가 403 에도 토큰을 지운다, 결정 824) | 앵커가 코드에 한 번 있어 적용되고 `runner="node"` 로 `tests/web/golive.test.js` 가 빨개지며, 변이 항목(이름 · `path` · `tests=` · `runner`)과 node 실행을 `tests/test_golive_web_m19.py` 의 pytest 가 본다(node 가 없으면 건너뛴다). `goliveGo` 가 이 함수를 부르는 배선은 GL26 (a) 의 Chrome 시험이 본다 | 단위(node) | C |
| GL41 | 문서 잠금(PR A, `tests/test_docs_m19.py`): `docs/release-contract.md` 6절 · `docs/configuration.md` 의 A 구역(라우트 표 `:541` 행 포함) · `PLAN.md` 의 whoami 행과 토큰 문장 · CHANGELOG `[Unreleased]` 를 읽는다 | 6절 첫 항목이 grant 를 받은 client 토큰을 말하고 잠긴 두 문장(`tests/test_docs_m5s.py`)이 그대로이며, configuration.md 에 `release_grant_required` 와 「`rcm token grant`」 · 거두기 · 폐기 · `--replace` 의 효과가 있고 golive 를 admin 만 한다는 문장(라우트 표의 `admin for mode = release` 포함)이 없으며, PLAN whoami 행이 `{name, admin, kind, release}` 이고, CHANGELOG 에 `Database v28` · `release_grant_required` · `role_not_configured` 의 바뀐 동작이 있다 | 단위 | A |
| GL42 | 문서 잠금(PR B): `docs/commands.md` · `docs/commands.ko.md` 의 `rcm token` · `rcm release golive` · `rcm pair` 행, `docs/operating.md` 의 복원 · 폐기 · `--replace` 절, configuration.md 의 notify 예와 마지막 시도 산출물 문장, `rcm-store-connect/SKILL.md` 를 읽는다 | 두 언어 표의 `rcm token` 행 첫 칸이 F50 의 세 꼴로 서로 같고(`grant` · `revoke-grant` · `--release` · `--repo`) golive 행에 「(admin)」 · 「(관리자)」만 남지 않으며, operating.md 가 복원이 grant 와 예약을 되살린다고 말하고 폐기와 교체가 시작 전 출시 예약을 취소하며 교체가 grant 를 지운다고 말하고, notify 예의 프리셋 · `RCM_INPUTS` 쓰임이 GL27 과 같으며, 스킬 절이 `can_release` 의 `true` · `false` · `null` 을 말한다 | 단위 | B |
| GL43 | 문서 잠금(PR C): `docs/usage.md` · `docs/usage.ko.md` 의 출시 예약 영역 문단과 `PLAN.md` 의 웹 UI 절을 읽는다 | 두 언어 모두 「admin 토큰이 있을 때만 열린다」 꼴이 없고 출시 권한이 있는 토큰을 말하며, PLAN 의 「401/403 만 저장값 삭제」 구절에 golive 403 예외가 붙어 있다 | 단위 | C |
| GL44 | 이미 v28 인 DB 에서 `rcm token --config … list` 를 돌린다 | 종료 0 이고 명령 전후에 다른 연결로 읽은 DB 의 `iterdump()` 내용이 같으며 `grants` 칸이 보인다 | 단위 | B |
| GL45 | `macbook`(client, 짝지은 기기) 의 `app` 예약 출시가 있는 채 (a) 기기 삭제의 client 갈래(`store.py:7011-7014`)와 (b) 마무리(`:7066`)로 토큰을 폐기하고, (c) `_withdraw_release_rights_tx` 가 예외를 던지게 주입하고 바깥 트랜잭션 없이 `revoke_token` 을 부른다(결정 819) | (a)(b) 는 같은 커밋에서 토큰이 폐기되고 예약이 `cancelled` · `release-right-withdrawn` 이며 우편함 행이 있고, (c) 는 토큰이 폐기되지 않고 예약 · grant 가 그대로다 | 단위 | A |
| GL46 | store 만으로: `macbook`(`app` · `other` grant)의 `app` 예약 출시 · `other` 예약 출시 · `app` plan 잡(`release_auth` NULL), `macbook2`(`app` grant)의 `app` 예약 출시, `boss` 의 `app` 예약 출시(`via` admin)를 두고 `store.revoke_release_grant("macbook", "app", now)` 를 부른다(결정 792 · 795, 변이 GL29 (d)) | `macbook` 의 `app` 예약 출시만 `cancelled` · `cancelled_by` `release-right-withdrawn` 이고 돌려준 `Withdrawal.cancelled` 가 그 번호 하나이며, 나머지 넷의 상태 · `cancelled_by` 가 그대로이고 `macbook` 의 `other` grant 행과 `macbook2` 의 `app` grant 행이 남는다 | 단위 | A |

**시간에 기대는 행의 주입 지점.** GL13 · GL34 · GL38 은 시간에 기대는 행이다. 시험이 순서를 맞추는 지점을 아래처럼 정한다.

- GL13: 시험이 `Store.create_job_with_submission` 을 감싸고(monkeypatch) 원래 함수를 부르기 직전에 `revoke_release_grant` 를 돌린다. 그 순간 문은 이미 지났고 삽입은 아직이다. 시험은 잠을 자지 않는다.
- GL38: `tests/test_release_golive.py:396` 의 기존 동시 제출 시험과 같은 장벽(`threading.Barrier`)을 쓴다.
- GL34: 우편함을 비우는 일을 janitor 루프에서 메서드 하나로 뗀다. 이름은 `_drain_closed_by_cli` 를 추천한다. 단위 시험은 그 메서드를 직접 부른다. e2e 한 건만 `JANITOR_SECONDS`(`server.py:328`, 루프는 `:1062`)를 시험에서 줄여 실제 루프를 본다. 어느 시험도 20초를 넘지 않는다.

GL35 와 GL20 의 v27 DB 는 픽스처 `tests/fixtures/db_v0_16_0_schema.sql` 로 만든다. 이 파일은 v27 의 열 `start_deadline` 과 `paired_addr` 를 이미 담은 v27 스키마이고(`:61`, `:151`) `release_auth` 열과 `token_grants` 표가 없다. 시험은 이 스키마로 DB 를 만들고 `user_version` 을 27 로 찍은 뒤 새 빌드로 연다. `DB_VERSION-1` 로 다시 찍는 방식(F53)은 열이 이미 있어서 채우기 시험에 쓰지 않는다. 픽스처 파일은 읽기만 하고 고치지 않는다.

4판에서 새로 쓰는 식별자 `can_release_why` 와 `_drain_closed_by_cli` 는 기준 커밋에서 `git grep` 으로 찾으면 0건이다.

4판이 더한 일의 PR 몫은 이렇다. 서버가 plan 응답에 `can_release_why` 를 싣는 일과 `_drain_closed_by_cli` 는 PR A 다. CLI 가 `--json` 에 그 값을 싣고 사람 출력의 줄을 가르는 일은 PR B 다. GL16 은 서버와 CLI 를 함께 보므로 PR B 에 그대로 있고, PR A 는 GL33 에서 plan 응답의 `can_release_why` 세 값을 확인한다.

표에 넣지 않은 드문 경우(Excluded)와 Live lane 표시는 아래와 같다. 형식은 `edge-scope.md` 를 따른다.

Excluded (rare): 새 `app.js` 를 캐시한 브라우저가 되돌린 옛 서버의 whoami(키 없음)를 받는다 · ① 배포 되돌림과 캐시된 페이지가 함께 · 결과는 영역이 닫힘(되돌릴 수 있음) · git log · CHANGELOG 검색 0건
Excluded (rare): 브라우저 토큰의 부모 사슬이 8단(`LOGIN_PARENT_DEPTH`)을 넘는다 · ① 같은 컴퓨터에서 브라우저 토큰으로 로그인 표를 거듭 청해야 한다 · 권한 없음(닫힌 쪽), 다시 로그인하면 된다 · 검색 0건

Live lane: 표시한 행 없음. 조건 3(`edge-scope.md` «Live lane» 표의 수단)에 맞는 행은 GL27 · GL34(가짜 알림 훅)와 GL25(390px 두 언어)인데, 셋 다 되돌릴 수 없는 결과나 HIGH 1 · 2 가 아니어서 조건 2 에 못 미친다. 되돌릴 수 없는 행(GL10 · GL12 · GL13 · GL31 · GL35 · GL45)은 표의 수단에 없는 순서(다른 프로세스의 거두기 · 주입한 지연)라 조건 3 에 못 미친다 — 단위 · e2e 가 맡는다.

### 더할 변이 (`scripts/mutcheck.py`)

`scripts/mutcheck.py` 는 shared 파일이고 더하기만 한다. 이름은 추천이다.

변이는 자기를 죽이는 시험과 같은 PR 에 있다. 그 PR 의 head 에서 그 시험이 변이를 죽여야 한다(결정 826).

| 변이 | 바꾸는 것 | 죽이는 시험(행) | 그 시험의 PR | 종류 |
|---|---|---|---|---|
| `m19-golive-release-without-right` | 문이 `_golive_release_allowed` 의 결과를 보지 않는다 | GL1 · GL4 (`tests/test_release_grant_m19.py`) | A | pytest |
| `m19-grant-any-repo` | grant 판정이 저장소를 견주지 않는다 | GL4 | A | pytest |
| `m19-create-skips-right-recheck` | `_create_job_tx` 의 재확인을 건너뛴다 | GL13 | A | pytest |
| `m19-withdraw-ignores-holder` | 훑기가 holder · 저장소를 가리지 않는다 | GL46 | A | pytest |
| `m19-retry-ignores-right` | `finish(RETRIED)` 가 `_release_auth_valid_tx` 를 부르지 않는다 | GL31 (a) | A | pytest |
| `m19-grant-ignores-url` | 문이 url 해시를 견주지 않는다 | GL32 | A | pytest |
| `m19-migration-skips-backfill` | 판 28 이 채우기를 부르지 않는다 | GL35 | A | pytest |
| `m5s-golive-release-without-admin`(새 앵커, 이름 그대로) | 문을 지운다 | `tests/test_release_golive.py::test_release_needs_an_admin_token`(이름을 바꾸면 `tests=` 도 고친다) · GL1 | A | pytest |
| `pair-replace-two-statements`(새 들여쓰기, 이름 · 시험 그대로) | 교체를 두 문장으로 쪼갠다 | `tests/test_pairing_server.py::test_pi19_b_replace_rewrites_the_row_in_one_update` | A | pytest |
| `m19-cli-missing-can-release-is-true` | CLI 가 없는 `can_release` 를 `true` 로 읽는다 | GL17 (`tests/test_token_grant_cli_m19.py`) | B | pytest |
| `m19-web-403-drops-token` | `goliveRefusalAction(403)` 이 `"forget"` | `tests/web/golive.test.js`(GL40) | C | node(`runner="node"`) |

- PR A: `m19-golive-release-without-right` · `m19-grant-any-repo` · `m19-create-skips-right-recheck` · `m19-withdraw-ignores-holder` · `m19-retry-ignores-right` · `m19-grant-ignores-url` · `m19-migration-skips-backfill`. 기존 `m5s-golive-release-without-admin` 은 새 앵커로 고치고 이름을 그대로 둔다. 이 변이가 가리키는 `tests/test_release_golive.py::test_release_needs_an_admin_token` 의 이름을 바꾸면 `tests=` 도 고친다. 이 변이와 `m19-golive-release-without-right` 는 같은 문을 다른 쪽에서 본다. m5s 쪽은 grant 없는 client 를 보고 m19 쪽은 grant 판정 자체를 본다. 기존 `pair-replace-two-statements` 는 `_write()` 때문에 들여쓰기가 바뀐 앵커로 고치고 이름과 시험(`tests/test_pairing_server.py::test_pi19_b_replace_rewrites_the_row_in_one_update`)을 그대로 둔다. 기존 `m5s-retry-overrides-cancel` 의 앵커(`store.py:4626-4627`)는 건드리지 않는다. 새 이름 `m19-migration-skips-backfill` 은 `scripts/mutcheck.py` 에 0건이다.
- PR B: `m19-cli-missing-can-release-is-true`.
- Chrome 변이는 버렸다(결정 824). `needs_chrome=True` 인 변이(선례 `late-401-erases-new-token`, `scripts/mutcheck.py:24348-24358`)는 Chrome 이 없으면 실패가 아니라 SKIP 이고(`:416`, `:33625`) 한 번에 하나만 돈다(`:352`). 그래서 죽였다는 증거가 남지 않을 수 있다. node 변이는 선례가 많고(`runner="node"`, 예 `:708-718`) 순수 함수(`handoverMovedDecision` 꼴)로 닿는다.
- 앵커는 파일에서 한 번만 나와야 한다(`scripts/mutcheck.py:33687`, `tests/test_mutcheck_anchors.py:89`). `goliveGo` 의 `:8788` 줄 글자는 `:8995`, `:9843` 등 다른 쓰기에도 있으므로 앵커로 쓰지 않는다. 앵커는 새 함수 안의 403 갈래 줄에 둔다.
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
| 거둔 권한으로 출시가 나간다(되돌릴 수 없음) | 거두기 = grant 삭제 + 시작 전 잡 취소 한 트랜잭션(792 · 819), 생성 · 재시도 재확인(805 · 810 · 816), 옛 잡 채우기는 판 올림과 한 커밋이고 주인을 모르는 예약은 닫는다(807 · 817), 변이 GL29 (c)(d)(e)(g), 변이 (d) 는 A 의 GL46 이 죽인다 |
| 한 저장소의 grant 가 다른 저장소의 출시를 연다 | 저장소 이름 글자 비교 + url 해시(796) + 역할 프리셋 저장소 확인(808), 변이 GL29 (b)(f) |
| 업그레이드가 토큰 동작을 바꾼다 | v28 은 표 · 열을 더하기만(GL20), 기존 토큰은 grant 0 이라 오늘과 같다 |
| 옛 빌드가 v28 DB 를 열어야 하는 되돌림 | 기존 계약(`store.py:912-931` · 결정 74 백업). 배포 절차는 반영 전 백업이 자동이라 그대로 |
| CLI 가 서버 몰래 잡을 닫아 알림이 빠진다 | 우편함 + janitor(806), GL34 |
| 403 이 웹 로그인을 지운다 | 809, GL26 · GL40 |
| PR 이 바꾸는 겉모습을 읽는 기존 시험 · 문서 잠금 · 변이가 다른 PR 의 owns 에 있거나 아무 owns 에도 없다(두 라운드에 걸쳐 같은 원인) | §5 의 PR 마다 겉모습 표(검색식과 찾은 자리 전부), 「빨개지는 것은 그 PR 의 몫」 규칙과 `scope_corrections`, §7 의 변이 표(결정 826). PR 마다 head 에서 표의 검색식을 다시 돌린다(§6 #6 · #9 · #10) |
| 설정 reload 로 url · 역할이 바뀌었을 때 이미 건 예약과 그 재시도는 그대로 간다 | 범위 밖(1.5) — store 는 설정을 모른다(결정 818). 새 요청은 GL32 · GL33 이 막고 재시도의 동작은 GL31 (c) 가 잠근다. 문서(configuration A 구역)에 한 줄 |
| `role_not_configured` 확인이 잘못 적힌 기존 설정의 admin 출시를 막는다 | workplan_diff 로 알리고 CHANGELOG `Changed` 에 적는다. `rcm check release <repo>` 가 이미 잡는지는 구현 때 본다(—) |
| 업그레이드가 옛 출시 예약을 취소한다 — 그 예약을 건 토큰이 이미 폐기됐거나 부모가 죽은 경우(결정 817) | 그 토큰은 이미 401 이고 결정 794 가 폐기에 바라는 결과다. 우편함으로 알림이 나가고 CHANGELOG `Changed` 와 workplan_diff 에 적는다. 다시 걸면 된다(되돌릴 수 있음). GL35 |
| `pair --replace` 가 grant 를 지우고 시작 전 출시 예약을 취소해 오너가 다시 grant 해야 한다(결정 795) | 문서 셋(commands en · ko 의 `rcm pair` 행, operating.md 「After `rcm pair --replace`」, configuration A 구역)이 말한다. 취소는 우편함으로 알린다. 창을 여는 명령 출력은 바꾸지 않는다(교체는 나중에 서버에서 일어난다, §1.5) |
| 기기 삭제 확인 창이 취소될 출시 예약을 보이지 않는다(B 의 제안) | 확인 창은 그 기기에서 도는 · 지정된 잡만 보이고(`_device_jobs`, `store.py:7000`) 보인 목록과 지금 목록을 견주는 M5z 계약(`:7007-7010`)이 있다. 바꾸면 그 계약이 바뀐다 — 이번 범위 밖. 취소된 예약은 큐 · `[[notify]]` · `rcm jobs` 에 `release-right-withdrawn` 으로 남는다. 다음 명세 후보로 §12 에 적는다 |
| `finish` 의 답이 `retried` 대신 `cancelled` 다 | 키와 값의 집합은 그대로이고 두 워커는 그 값으로 갈리지 않는다(F41). GL31 (b) |
| 옛 백업으로 DB 를 복원하면 거둔 grant 와 훑기가 취소한 출시 예약이 백업 때 모습으로 돌아온다 | 받아들인다(결정 825). 복원은 시각을 되돌리는 오너의 일이고 store 는 복원을 모른다. B 가 `docs/operating.md` 「Before you restore the database or revoke a token」(`:2041-2053`)에 복원 뒤 `rcm token list` 의 `grants` 칸과 예약된 출시를 보고 다시 거두거나 취소하라는 문장을 더한다. GL42 가 잠근다 |
| 메인 교체 · 합치기 뒤 권한 판정이 달라진다 | 교체는 DB 와 `server.toml` 을 함께 옮기므로(F35) 같은 판정이다. 새 메인에서 나중에 설정을 바꾸면 reload 와 같다(결정 818). 합치기는 예약이 있으면 거절하고(`coordinators.py:533-541`), grant 를 옮기지 않으므로 받는 메인에서는 권한이 없다(닫힌 쪽). 결정 825 |
| 저장소를 설정에서 뺐다가 다른 url 로 다시 넣는다 | url 해시가 달라 grant 는 없는 것이고(닫힌 쪽) 목록이 `(url changed)` 를 보인다. 같은 url 로 다시 넣으면 같은 신원이라 grant 가 다시 산다(결정 796 의 뜻 그대로). 결정 825 |
| 채우기가 golive 출시를 흉내 낸 admin 잡을 집는다 | 모양을 넓혀 좁혔다(결정 823, F55). 릴리스 라우트의 모양까지 일부러 흉내 낸 잡은 남는다. 그 결과는 그 admin 의 폐기 때 취소와 75 뒤 다음 시도 없음뿐이고 출시를 열지 않으므로(닫힌 쪽) 받아들인다. GL35 (f) |
| 권한이 거둬져 닫힌 마지막 시도의 산출물이 없다 | 로컬 레인은 묶음이 없고 워크스페이스는 `cancelled` 규칙대로 남는다. 원격은 올린 묶음이 남는다(F57). 고치지 않고 문서에 적는다(결정 828). GL31 (a) |
| 부모 표시가 없는 브라우저 토큰이 있다. `add_browser_token` 이 `parent=None` 으로 불려 `login_parent:` 행을 지운 토큰이다(`store.py:5470-5473`). `add_browser_token` 을 부르는 곳은 `redeem_login_ticket` 하나다(`store.py:5398`) | 그 토큰이 client 종류면 자기 자신이 뿌리이고 grant 가 없으므로 출시를 걸 수 없다(닫힌 쪽). admin 종류면 admin 토큰으로서 출시를 걸 수 있고 이는 지금과 같다. 결정 814 의 거절(브라우저 토큰에는 grant 를 주지 않는다)은 `login_parent:` 행으로 가린다. 그래서 이 토큰에는 운영자가 이름을 직접 쳐서 grant 를 줄 수 있다. 그 grant 는 운영자가 그 이름에 준 권한이라 받아들인다 |

## 10. 이슈에 돌려줄 답

답은 이슈 #402 의 댓글로 단다. 그 이슈가 요청자의 문서다. 다는 때는 1.1.0 이 main 에 머지되고 운영에 반영된 뒤다(§6 #12). 메인 세션이 이 명세의 §1 과 §4 를 요약해 쓴다. 아래 넷은 전부 1.1.0 에 들어간다(PR A · B · C).

1. 출시 권한: `rcm token grant <토큰> release --repo <repo>`(빌드 머신에서 돌리고 토큰 값은 그대로다), `rcm token add … --release`, `revoke-grant`, `list` 의 `grants` 칸.
2. 미리 알기: whoami 의 `release`, `rcm release golive --plan --json` 의 `can_release`(옛 서버는 `null`), 사람 출력의 `this token cannot go live:` 줄, `rcm check` 의 token 행.
3. 거절: 403 `release_grant_required` 와 `hint:` 줄. 힌트는 집안 모양이라 이슈의 예와 줄 순서가 다르다.
4. 기록: 요청자 라벨 `store:<토큰>` 과 끝 알림을 가르는 예(문서). 예약 · 시작 알림은 이번에 넣지 않았다. `[[notify]]` 의 `on` 은 지금처럼 종료 상태와 `irreversible_hold` 만 받는다.

답에는 아래 셋도 적는다.

- 오너 결정: 브라우저는 부모를 따른다. admin 토큰의 폐기도 시작 전 출시 잡을 취소한다. 원칙으로 먼저 정한 다섯은 §11 의 790 · 792 · 793 · 795 · 797 이다.
- 하류 쪽에서 할 일: 출시 스킬이 plan `--json` 의 `can_release` 를 먼저 읽는다. 스토어 연결 스킬의 새 절을 참고한다.
- 바뀌는 동작: 업그레이드하는 순간 옛 출시 예약 가운데 그 예약을 건 토큰이 이미 폐기된 것은 취소된다(결정 817). `rcm pair --replace` 는 그 이름의 출시 권한을 지운다.

## 11. 결정 표

결정 번호는 790 부터 829 까지다. 「오너 확인」 칸은 이렇게 읽는다. 확정은 오너가 글자로 답한 것이다. 추천은 이 명세가 권하는 대로 둔 것이고 명세 PR 의 머지가 승인이다. 「추천 — 아스트라와 논의해 선 조치, 오너 사후 확인」은 오너에게 묻지 않고 아스트라와 논의해 먼저 정한 것이고 오너가 나중에 확인한다. 「추천 — 선 조치, 운영 반영 전 보고 후 진행」은 메인 세션이 오너에게 알렸고 답은 아직 없는 것이다. 운영에 반영하기 전에 운영 DB 를 읽기 전용으로 열어 그 영향을 재고 결과를 먼저 보고한다. ⛔ 는 오너가 답해야 하는 것이고 명세를 머지하기 전에 확인받는다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다른가 |
|---|---|---|---|---|
| 790 | 권한의 모양 | 토큰 종류와 별개인 저장소 단위 권한 목록(`token_grants`), golive `mode=release` 하나만 연다. 버린 안: `kind = release` | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | 같다(이슈가 권한 쪽) |
| 791 | 브라우저 로그인 토큰 | 요청마다 `login_parent:` 사슬의 뿌리 토큰 권한을 따른다. 자기 grant 없음 | 확정 2026-12-23 — 오너: 「부모를 따른다 (Recommended)」 | — |
| 792 | 권한을 거둘 때 | 그 토큰(과 브라우저 후손)이 건 그 저장소의 시작 전 출시 잡(예약 · 대기 · 75 뒤 다음 시도) 취소, 도는 잡은 두고 번호를 알림, 거둔 뒤 75 로 끝난 시도는 다음 시도 없음. 한 트랜잭션 | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | — |
| 793 | grant 토큰의 예약 | `--at` · `--in` 허용, admin 과 같은 검사 | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | — |
| 794 | 토큰 전체 폐기 | `rcm token revoke`(admin 포함)와 기기 삭제의 폐기가 그 토큰(과 브라우저 후손)이 건 시작 전 출시 잡을 취소, 도는 잡은 두고 알림 | 확정 2026-12-23 — 오너: 「admin 도 취소한다 (Recommended)」 | 이슈 밖(새로 넓힘) |
| 795 | grant 가장자리 | admin · worker · 브라우저 토큰, 설정에 없거나 golive 역할 없는(역할의 프리셋이 다른 저장소의 것 포함) 저장소는 거절(2), 두 번은 0 · 한 번만 보임, 폐기 · `pair --replace`(폐기 안 된 토큰 포함) · 행 삭제에서 grant 삭제(교체는 시작 전 출시 예약도 취소, 문서에 적음), 설정에서 사라진 저장소의 grant 는 목록에 표시하고 거둘 수 있음 | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | 이슈 밖 — 교체가 grant 를 지우고 예약을 취소한다 |
| 796 | 저장소 신원 | grant 에 설정 url 원문의 sha256 을 적고 요청 때 다르면 권한 없음(닫힌 쪽), 목록 `(url changed)` | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」(아스트라와 논의해 선 조치. 드는 것은 열 하나와 비교 한 번) | 이슈 밖 |
| 797 | `[[notify]]` | 새 사건 없음. 끝 알림을 프리셋 필터 + `RCM_INPUTS.mode` 로 가르는 예를 문서에, 예약 · 시작 알림은 지원하지 않는다고 적음 | 추천 — 아스트라와 논의해 선 조치, 오너 사후 확인 | 다르다: 예약 · 시작 구분은 하지 않는다 |
| 798 | 거절 코드 · 자리 | golive release 문(`server.py:2527` 자리)에서 403 `release_grant_required`, 본문 `repo` · `token`, 문구 `this token (<이름>) cannot go live for <repo>`. review · upload · 초안 · 드라이버의 `admin_required` 는 그대로 | 추천 | 같다(이슈 예 이름) |
| 799 | whoami `release` | 문자열 배열, 언제나 있음. admin = golive 역할이 있고 그 프리셋이 그 저장소의 것인 설정 저장소 전부, client = `_golive_release_allowed` 가 참인 저장소, worker = `[]` | 추천 | 다르다: 이슈는 admin 에게 전부를 주지만 역할 프리셋이 다른 저장소의 것이면 admin 에게도 뺀다(결정 808) |
| 800 | `can_release` | golive plan 202 응답에 bool(`_golive_release_allowed`, 역할 프리셋이 다른 저장소면 admin 도 false), CLI `--json` 최상위에 복사, 키 없으면 `null`. 거짓인 이유는 결정 829 의 `can_release_why` | 추천 | 같다 |
| 801 | CLI 사람 출력 · 힌트 | 거짓이면 `this token cannot go live: …` 줄(원인마다 다른 줄은 결정 829), `next:` 줄 생략. 거절 힌트는 `rcm: hint: …`(실패 줄보다 먼저 — 기존 `cli.py:4121-4126` 모양) | 추천 | 다르다: 이슈 예는 실패 줄 → `hint:`(접두어 없음) |
| 802 | `rcm check` token 행 | `name · release: a, b`(client), `name (admin)` 그대로, 키 없으면 `name` | 추천 | 같다 |
| 803 | `rcm token` 명령 · 출력 | 이슈 모양 그대로(`add --release`(여러 번) · `grant NAME release --repo` · `revoke-grant` · `list` 의 마지막 칸 `grants`), revoke · revoke-grant 가 취소 · 도는 잡 번호를 stderr 에, 도는 잡이 남아도 0 | 추천 | 같다 |
| 804 | 권한 출처 기록 | `jobs.release_auth` JSON `{repo, url_sha256, via, holder}` 를 golive release 잡에만, 다음 시도로 넘김. 비밀 해시 · 세대는 두지 않는다 | 추천(아스트라 지적 2 부분 채택) | 이슈 밖 |
| 805 | 직렬화 | `_create_job_tx` · `finish(RETRIED)` 의 쓰기 트랜잭션 안에서 권한 재확인. claim 은 거두기가 같은 트랜잭션에서 취소해 직렬화 | 추천(아스트라 지적 1) | 이슈 밖 |
| 806 | CLI 취소의 알림 | `server_state` `closed_by_cli:<id>` 우편함을 janitor(5초)가 읽어 `_publish_job`. 버린 안: HTTP admin 라우트 · 틈 문서화 | 추천(아스트라 지적 2) | 이슈 밖 |
| 807 | 옛 잡 채우기 | 마이그레이션 28 의 트랜잭션 안에서 설정 없이: 종료 아님 · `release_auth` NULL · `mode` `release` · label `store:<요청자>` · 요청자 행 admin 인 잡에 `{repo: source 의 저장소, url_sha256: null, via: admin, holder: 뿌리}`. 멱등. serve · `rcm token` 은 따로 부르지 않고 `rcm token list` 는 쓰지 않는다. 버린 안: serve 기동 · `cmd_token` 이 설정으로 채움(1판). 3판에서 결정 823 이 가르는 조건을 더했다(§4.6) | 추천 | 이슈 밖 |
| 808 | 역할 프리셋의 저장소 | mode=release 에서 `preset.repo != repo.name` 이면 모든 토큰 409 `role_not_configured` | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」(아스트라 지적 3) | 이슈 밖 — 잘못 적은 기존 설정의 admin 출시가 막힌다 |
| 809 | 웹 | whoami `release` 로 보내기 기준, 토큰을 잊거나 바꾸는 다섯 자리에서 `state.release = null`, 403 은 토큰을 지우지 않고 권한을 다시 읽음(401 만 지움), `golive.why.grant`, `PLAN.md:554` 에 golive 403 예외 구절 | 추천(아스트라 지적 4) | 같다(요청 1 웹) |
| 810 | 거둔 뒤 75 | 다음 시도 없이 `cancelled` · 새 요약 코드 `release_right_withdrawn` · exit 75 유지 | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」 | 이슈 밖 |
| 811 | doctor | whoami Shape 에 선택 칸 `release: _NAMES`, 판정에는 안 씀 | 추천 | 같다 |
| 812 | 판 | 1.1.0 | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」 | — |
| 813 | 레인 | A · B · C 모두 full | 확정 2026-12-23 — 메인 세션의 보고에 오너 「그렇게해」 | — |
| 814 | 브라우저 토큰에 직접 grant | 거절(종료 2, 부모 이름을 말한다) — 791 의 귀결 | 추천 | — |
| 815 | 하류 이름 | 명세 머리 인용에서 하류 프로젝트 이름을 가린다, 원문은 레포 밖 | 추천 | — |
| 816 | 거둔 뒤 75 의 끝 상태를 부르는 쪽에 | `finish(RETRIED)` 가 store 안에서 `cancelled` 로 닫고 참을 돌려주면 로컬 레인(`worker.py`)과 원격(`remote_workers.py`)이 실제 끝 상태를 다시 읽어 워크스페이스 보존과 finish 답에 쓴다. 워커 프로토콜 2 · 답의 키 그대로. 버린 안: 기존 「finish 거절」 길(요약 코드 · exit 75 를 잃는다), `finish` 반환 형 바꾸기, 넘긴 `retried` 를 그대로 답하기 | 추천(검증 r1 A2) | — |
| 817 | 주인을 모르는 옛 예약 | 채우기 때 요청자 행이 없거나 폐기됐거나 사슬이 죽은 시작 전 출시 예약은 같은 트랜잭션에서 `cancelled`(`release-right-withdrawn`, 우편함), 도는 것은 holder = 요청자 이름으로 적어 75 뒤 다음 시도가 없다. 버린 안: NULL 로 둠(fail-open), `holder: null` 표지를 아무 admin 폐기가 취소 | 추천 — 선 조치, 운영 반영 전 보고 후 진행. 메인 세션이 2026-12-23 채팅 보고에서 «v28 로 올릴 때, 이미 폐기됐거나 없어진 토큰이 걸어 둔 시작 전 출시 예약은 업그레이드 과정에서 취소됩니다 … 운영에 반영하기 전에 운영 DB 를 읽기 전용으로 열어 해당하는 예약이 있는지 확인하고 결과를 먼저 보고드리겠습니다» 라고 알렸고 오너의 답은 아직 없다(검증 r1 A5 · B3, r2 A7, PLAN 「fail-open 금지」 · 결정 794) | 이슈 밖 — 업그레이드가 그런 예약을 취소한다 |
| 818 | url 해시를 보는 자리 | 문(설정의 지금 해시)과 `_create_job_tx` 재확인(`release_auth.url_sha256`)에서만 grant 행의 해시와 견준다. 재시도 · claim 은 url 을 보지 않는다. 예약 뒤 설정 변경은 예약과 재시도를 막지 않는다 | 추천(검증 r1 B2) | — |
| 819 | 토큰 쓰기의 트랜잭션 | `revoke_token` · `revoke_token_report` · `add_paired_token(replace=True)` · `delete_token_row` · `grant_release` · `revoke_release_grant` · `add_token(grants=)` 은 `_write()` 하나 — 열린 트랜잭션이면 그 안, 아니면 BEGIN IMMEDIATE. 훑기는 찾은 행이 있을 때만 쓴다. `revoke_token` 의 이름 · bool 그대로 | 추천(검증 r1 A3 · A4) | — |
| 820 | 권한 출처는 서버 안의 값 | `jobs.release_auth` 를 `Job` 에도 잡 JSON · SSE · notify · `rcm wait` 에도 싣지 않는다. 버린 안: 잡 문서에 싣기(wire 변경 · 키 집합 잠금) | 추천(검증 r1 A7) | — |
| 821 | 문과 미리 알기가 같은 판정 | 서버 도우미 `_golive_release_allowed(token, repo)` = 808 의 역할 저장소 확인 + `release_right`. 문 · whoami · plan `can_release` 가 모두 쓴다 | 추천(검증 r1 A10) | — |
| 822 | 권한 출처를 잡 행에 쓰는 법 | `_create_job_tx` 의 열 28개 INSERT(`store.py:3139-3145`)는 글자 그대로 두고, `release_auth` 가 있을 때만 같은 BEGIN IMMEDIATE 안에서 재확인한 뒤 INSERT 하고 `UPDATE jobs SET release_auth=? WHERE id=?`. 다음 시도는 `_CARRIED_COLUMNS` 로 넘긴다. `test_r2_6`(`tests/test_routing_m7.py:1540-1584`)과 픽스처 `tests/fixtures/db_v0_16_0_schema.sql` 은 고치지 않는다. 버린 안: INSERT 에 늘 열을 적기(`test_r2_6` 빨강, 픽스처를 다시 만들어야 한다), 픽스처 다시 만들기(「v0.16.0 스키마에서도 생성이 된다」는 시험의 뜻이 바뀐다), 열을 조건부로 INSERT 에 넣기(삽입문이 두 꼴이 되고 앵커 `job-for-gone-worker` `store.py:3119` 둘레가 바뀐다) | 추천(검증 r2 A3 · B3) | — |
| 823 | 채우기가 가르는 모양 | 807 의 조건에 더해 `source_json` 의 `mode` 가 `git_ref`, 입력에 `build_name` · `platform`, `confirm_build_number` 가 비지 않은 숫자 글자인 잡만. 릴리스 라우트의 golive release 만 만드는 모양이다(`server.py:2268`, `:2510`, `:2531`). 일부러 흉내 낸 admin 잡은 닫힌 쪽이라 받아들인다. 버린 안: 설정의 프리셋 이름으로 가르기(807 과 맞지 않음), 2판의 넷만 보기(F55) | 추천(검증 r2 A4) | — |
| 824 | 웹 403 의 판정 자리 | 순수 함수 `goliveRefusalAction(status)` → 401 `"forget"` · 403 `"reread"` · 그 밖 `"none"`. `storePure`(`app.js:4946`)에 싣고 `goliveGo` 가 부른다. 변이 `m19-web-403-drops-token` 은 이 함수의 403 갈래를 바꾸고 `runner="node"` 로 `tests/web/golive.test.js` 가 죽인다. 버린 안: Chrome 변이(`needs_chrome=True`) — Chrome 이 없으면 SKIP(`scripts/mutcheck.py:416`, `:33625`) | 추천(검증 r2 B6) | — |
| 825 | 복원 · 교체 · 다시 넣은 저장소 | 코드를 더하지 않고 받아들여 §9 와 문서에 적는다. 복원은 백업 때의 grant 와 예약을 되살린다(operating.md 복원 절에 문장, B). 교체는 DB 와 `server.toml` 을 함께 옮겨 같은 판정이다. 합치기는 grant 를 옮기지 않아 닫힌 쪽이다. 다른 url 로 다시 넣은 저장소는 닫힌 쪽이고 같은 url 이면 같은 신원이다 | 추천(검증 r2 B7) | — |
| 826 | PR 의 몫을 정하는 법 | §5 에 PR 마다 「바뀌는 겉모습 → 검색식 → 찾은 자리 전부」 표와 규칙 한 줄(빨개지는 기존 시험 · 문서 잠금 · 변이 앵커는 표에 없어도 그 PR 의 몫, build-lead 는 고치고 `scope_corrections` 에 적는다, 판정은 그 PR 의 head 에서 `rcm/ci` 초록), §7 에 변이 → 죽이는 시험 → PR → 종류 표. 겹쳐 쌓기에서 A 의 head 는 A 의 변경만 담는다 | 추천(검증 r1 A1 · r2 A1 · B1 · B2 · B3 · B4 · B6 의 같은 원인) | — |
| 827 | 웹 토큰 확인의 남은 두 갈래 | `verifyToken` 의 `me.bad` 갈래(`app.js:6361`)는 `state.admin = false` · `state.release = null`, `.catch` 갈래(`:6366-6371`)는 받아들이는 토큰이 지금 토큰과 다를 때만 둘을 비운다. 변이 앵커 줄은 고치지 않는다 | 추천(검증 r2 B8) | — |
| 828 | 권한이 거둬져 닫힌 마지막 시도의 산출물 | 고치지 않고 문서에 적는다. 로컬 레인은 묶음이 없고(`worker.py:767-774`, 결정 228) 워크스페이스는 `cancelled` 규칙(`:816`)대로 남는다. 원격은 올린 묶음이 남는다(`store.py:4791` 를 지나지 않는다). 버린 안: golive 시도마다 모으기(결정 228 을 어기고 반복마다 묶음이 쌓인다), 끝을 커밋한 뒤 다시 모으기(「종료를 커밋하기 전에 모은다」 순서 `worker.py:767` 를 바꾼다) | 추천(검증 r2 A6) | 이슈 밖 — 그 시도의 산출물이 없을 수 있다 |
| 829 | 거절 원인 미리 알기 | `mode=plan` 의 202 응답에 `can_release` 와 함께 `can_release_why` 를 싣는다. 값은 `can_release` 가 참이면 `null`, 거짓이면 문이 낼 코드 그대로 `"release_grant_required"` 또는 `"role_not_configured"` 다(`_golive_release_allowed` 가 거짓이 된 단계, 결정 821 의 같은 함수). CLI `--json` 최상위에도 서버 값 그대로 싣고 키가 없으면 `null`. 사람 출력의 줄은 원인마다 다르다. `release_grant_required` 는 3판의 문구 그대로, `role_not_configured` 는 `this server cannot go live for <repo>: its golive role names a preset of another repository — fix the release profile on the server` 이고 grant 안내를 붙이지 않는다(admin 토큰도 이 줄을 본다). `can_release` 가 거짓인데 `can_release_why` 가 없거나 모르는 값이면 `this token cannot go live for <repo>` 만 찍고 다음 행동을 지어내지 않는다 | 추천(검증 r3 B2) | 다르다: 이슈 요청 2 의 「this token cannot go live: …」 한 줄을 원인별 세 줄로 갈랐고 응답에 `can_release_why` 를 더했다 |

코드가 이미 답해서 오너에게 묻지 않은 것(RESOLVED)은 넷이다.

- 75 뒤 다음 시도의 요청자 이름은 사슬 머리에서 복사된다(`store.py:4704-4731`, `requester_name` 은 `:4710`).
- 토큰 폐기는 지금 잡을 건드리지 않는다(`store.py:5254-5258`). 결정 794 가 이것을 바꾼다.
- `rcm token` 은 교체 중 거절과 `database is locked` 를 이미 한 줄과 종료 2 로 처리한다(`cli.py:6456-6476`, `:6516-6518`).
- admin 토큰은 짝짓기로 교체되지 않는다(`core/pairing.py:58`, `store.py:5232-5240`). 그래서 검증 2라운드의 A5 가 말한 「admin 교체와 폐기가 다르다」는 일어나지 않는다. client 교체는 폐기와 같다(F56).

## 12. 격리 반박에서 바뀐 것

1판(`7da9deb6`)을 두 격리 검증자가 반박했다. 검증자 A 의 지적은 high 1, medium 6, low 5, unknown 2 이고 검증자 B 의 지적은 high 0, medium 4, low 4, unknown 1 이다. 지적마다 코드로 확인했고 철회한 것은 없다. 2판을 쓰며 스스로 찾은 것(S1~S4)도 함께 적는다. 표는 §12.2 에 있다. 2판(`cdf212f8`)도 두 격리 검증자가 다시 반박했고 그 표는 §12.3 에 있다. 3판(`6b664dd8`)은 검증자 둘이 다시 검증했고 그 표는 §12.4 에 있다.

### 12.1 시나리오 작성자 표에서 바꾼 것

§7 의 표는 시나리오 작성자의 표(`scenarios-1.md`)에서 아래를 바꿔 만들었다.

- GL3 · GL10 · GL11 · GL12 · GL14 · GL23: 「오너 답에 따라」 갈리던 결과를 정해진 답(결정 791~795)으로 고쳐 하나만 남겼다. GL12 와 GL23 의 undecided 는 결과로 바꿨다.
- GL28: undecided 를 「설정 오류 그대로이고 문서가 지원하지 않는다고 말한다」로 바꿨다(결정 797).
- GL29: 변이 (c) 「`release` 키 없는 답을 된다로 읽음」은 CLI 와 웹 쪽 일이라 GL39 와 GL40 으로 나눴다. A 에는 (c) 재확인, (e) 재시도, (f) url 변이를 더했다.
- GL22: 「다른 프로세스의 쓰기 잠금」을 더했다. 기록 검색에서 L5.8(`docs/acceptance/reports/2026-09-13-m5l-verify-l5.md:21`)이 나와 흔함으로 본다(F36). 그래서 시나리오 작성자의 셋째 Excluded 줄은 지웠다.
- GL13: 반대 순서(삽입 뒤 거두기)를 더했다. 아스트라 지적 1 의 「두 순서」다.
- 1판에서 더한 행은 열이다. GL31(거둔 뒤 75, 아스트라), GL32(url, 결정 796), GL33(역할 저장소, 결정 808), GL34(우편함, 결정 806), GL35(옛 잡 채우기, 결정 807), GL36(새 서버의 check 행. 시나리오 작성자의 「표에 넣지 않은 것」 1), GL37(옛 서버의 403. 같은 목록 2), GL38(동시 제출은 하나. 같은 목록 5), GL39, GL40 이다.
- 표의 뒤 두 열(출처 · 축)은 떼었다.
- GL30: 2판에서 Rust `rcmw` 기동을 뺐다. A 의 CI 는 Rust 시험을 건너뛰므로 그 부분은 행을 증명하지 못한다(A-u2).
- GL35: 2판에서 e2e(B)를 단위(A)로 옮기고 다섯 갈래로 넓혔다. CLI 가 읽기만 하는지는 GL44(B)로 나눴다.
- 2판에서 더한 행은 다섯이다. GL41 · GL42 · GL43 은 문서 잠금이다. GL44 는 `rcm token list` 가 DB 에 쓰지 않는지를 보고 GL45 는 토큰 쓰기의 트랜잭션 계약(결정 819)을 본다.
- 3판에서 더한 행은 GL46 하나다. store 만으로 거두기의 범위를 보는 A 의 시험이고 변이 GL29 (d) 를 죽인다(§12.3 의 B2).
- 4판에서 바꾼 행은 GL16 과 GL35 둘이다(§12.4 의 B2 · B4).
- 4라운드 뒤에 GL33 을 넓혔다(§12.5).
- 3판에서 바꾼 행은 열넷이다. GL7 · GL8 · GL9 · GL27 · GL28 · GL29 · GL30 · GL31 · GL35 · GL37 · GL39 · GL40 · GL41 · GL42 이고 처리는 §12.3 에 있다. GL35 는 (f) 를 더해 여섯 갈래가 됐다(결정 823).

시나리오 작성자의 「표에 넣지 않은 것」 가운데 올리지 않은 것은 다섯이다.

- 옛 빌드(v27)가 v28 DB 를 거절하고 backup 경로를 말한다. 기존 계약이고(`store.py:912-931`, 결정 74) 기존 시험이 잠근다.
- grant 토큰이 자기 예약은 `rcm cancel` 로 취소하고 남의 것은 403 을 받는다. 기존 규칙 `server.py:6648-6664` 그대로이고 바뀌는 코드가 없다.
- 권한이 있는 채 폐기된 토큰은 새 grant 로 되살아나지 않는다. GL9, GL22(폐기된 토큰의 grant 거절), GL23(e) 가 확인한다.
- 설정에서 저장소가 사라진 채 기동하고 `rcm token list` 가 grant 를 보인다. GL15(e) 와 §4.8 의 목록 표시가 확인한다. 목록 글자는 GL21 꼴의 B 단위 시험에서 같이 본다.
- `rcm-ci-connect` 감시기의 token 행은 grant 토큰을 경고하지 않는다. 범위 밖이다(§1.5). 감시용 토큰에 grant 를 주는 길은 막지 않는다. 필요하면 다음 명세에서 다룬다.

### 12.2 명세 검증 1라운드

검증자의 지적과 2판의 처리다. 지적 칸의 A 와 B 는 검증자다. `A-u1` 처럼 u 가 붙은 것은 검증자가 확인하지 못했다고 적은 것이고 `B-s` 는 검증자 B 의 제안이다. S1~S4 는 2판을 쓰며 스스로 찾은 것이고 §4.12 의 S1~S5(아스트라 지적)와는 다른 번호다.

| 지적 | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|
| A1 | high | `tests/test_cli_release_golive.py` 가 B 의 owns 인데 A 의 문 문구가 `:194` 를 빨갛게 한다 | 그 파일을 A 로 옮기고 옛 문구 · 옛 코드를 읽는 시험과 문서 잠금을 스냅샷 전체에서 찾아 §5 에 적었다 | §5 |
| A2 | medium | `finish(RETRIED)` 안에서 `cancelled` 로 바꾸지만 부르는 둘이 넘긴 상태를 믿는다 | 부르는 둘이 실제 끝 상태를 다시 읽는다. `worker.py` · `remote_workers.py` 를 A 의 owns 에. 프로토콜 · 답의 키 그대로 | 816 |
| A3 | medium | CLI 가 쓸 store 함수가 이름만 있고 계약이 없다 | §4.5 표에 이름 · 인자 · 반환 · 거절을 정하고 §6 #3 에 넣었다 | 819 |
| A4 | medium | `revoke_token` 이 CLI 에서 트랜잭션 밖이고 replace 의 한 문장 변이와의 관계가 없다 | `_write()` 계약, 찾은 행만 쓰기, `pair-replace-two-statements` 앵커 고침, `test_pi19_b` 는 그대로 초록 | 819 |
| A5 | medium | 채우기가 holder 를 못 정하는 경우가 없고 `rcm token list` 가 DB 를 쓴다 | 채우기를 마이그레이션 28 의 트랜잭션 안으로, 설정 없이. 주인을 모르는 시작 전 예약은 취소, 도는 것은 재시도 없음. `list` 는 쓰지 않는다 | 807 · 817 |
| A6 | medium | `state.release` 를 `verifyToken` 에서만 둔다 | 다섯 자리에서 `null`. GL26 (b) | 809 |
| A7 | medium | `release_auth` 가 잡 JSON 에 나가는지 없다(unknown) | 나가지 않는다. 잡 JSON 은 손으로 적는 세 함수가 만들고 키 집합은 `tests/test_compat_m5e.py:161`, `:168` 이 잠근다 — unknown 닫힘. `core/model.py` 를 owns 에서 뺐다. GL2 | 820 |
| A8 | low | 이슈 4번과 힌트 모양이 오너 답 없이 좁혀졌는데 「남은 ⛔ 없음」 | 결정 표 칸은 사실대로 두고 §1.1 · §1.4 · §10 에 「이번에 넣지 않았다 · 오너가 글자로 답하지 않았다」를 분명히. 메인 세션이 최종 보고에서 다시 말한다 | 797 · 801 |
| A9 | low | 줄 번호 틀림(`config.py` · PLAN.md) | F7 · F13 · §2 고침(PLAN 줄은 지금 파일) | — |
| A10 | low | whoami · `can_release` 가 808 을 반영하는지 없다 | `_golive_release_allowed` 하나를 문과 미리 알기가 쓴다. GL15 (g) · GL33 | 821 |
| A11 | low | `pair --replace` 의 grant 삭제 · 예약 취소를 어디에도 안 적는다 | 문서 셋에 적는다. 명령 출력은 바꾸지 않는다(교체는 나중에 서버에서) | 795 |
| A12 | low | §2 가 명세 PR 이 머리 한 줄만 고친다고 한다 | 머리 문단 · 마일스톤 줄 · 결정 번호 구절로 고침 | — |
| A-u1 | unknown | 잡 JSON 키 잠금 시험이 있는가 | 있다(`tests/test_compat_m5e.py:161`, `:168`). `release_auth` 를 내보내지 않아 그대로 | 820 |
| A-u2 | unknown | GL30 의 Rust 기동 확인이 pytest 에서 도는가 | A 는 `rust/` 를 건드리지 않아 `rcm-ci` 가 `RCM_SKIP_RUST=1` 로 건너뛴다(`scripts/ci/rcm-ci.sh:672-676`). 행에서 Rust 를 뺐다. Rust 는 whoami 를 `Value` 로 읽고 `name` 만 쓴다(`client.rs:496-497`, `worker.rs:3032-3044`) | — |
| B1 | medium | whoami 잠금이 아홉 곳이고 `:1703` 이 틀렸다 | 열 곳(`test_pairing_server.py:1604`, `test_server_m3.py:450-454` 더함)과 문서 잠금 `test_docs_m12_summary.py:62`. A 의 owns | — |
| B2 | medium | 「url 해시가 다르다」가 §4.4 와 Excluded 셋째 줄에서 뜻이 다르다 | 문과 생성 재확인에서만 견주고 재시도는 url 을 보지 않는다. Excluded 셋째 줄을 지우고 GL31 (c) 로 잠근다 | 818 |
| B3 | medium | 채우기의 holder 를 못 정할 때 규칙이 없다 | A5 와 같다 | 807 · 817 |
| B4 | medium | `PLAN.md:554` 「401/403 만 저장값 삭제」와 809 의 관계 | 그 구절은 whoami 확인의 답을 말한다(F46). 오해를 막으려 C 가 golive 403 예외 구절을 더한다. PLAN.md 를 shared 로 | 809 |
| B5 | low | `state.release` 초기화 | A6 과 같다 | 809 |
| B6 | low | 줄 번호(`_redact_url` · config · PLAN) | §4.1 · F7 · §2 고침 | — |
| B7 | low | 문서 잠금이 「문서 잠금이면」 조건부 | `tests/test_docs_m19.py` 를 조건 없이, A 가 만들고 B · C 가 머리글 아래 더함. GL41~GL43 | — |
| B8 | low | configuration.md 의 A · B 구역이 머리글로 갈리지 않는다 | 머리글 이름으로 갈랐다(§5) | — |
| B9 | unknown | 열지 않은 줄들 | 열었다(F48). `test_docs_m5tc.py:136` 은 `[0.13.0]` 절이라 M19 와 무관 | — |
| B-s | 제안 | 기기 삭제 확인에 취소될 출시 예약을 보이기 | 이번에 하지 않는다 — M5z 확인 계약이 바뀐다. §9 위험 행 · 다음 명세 후보 | — |
| S1 | (자체) high 급 | 언급 없음 | DB 판 27 잠금 열다섯 자리(F39)가 A 의 head 에서 빨개진다 — A 의 owns 에 넣었다 | — |
| S2 | (자체) | `test_pi19_b`(쓰기 문장 하나)와 replace 의 grant 삭제 · 훑기 | 찾은 행만 쓰기로 그 시험은 그대로 초록, 변이 앵커만 고침 | 819 |
| S3 | (자체) | `docs/commands.ko.md:38` · `docs/usage.md:1540` · `docs/usage.ko.md:1447` 의 admin 문장이 목록에 없다 | F33 · §4.11 에 더함(B · C) | — |
| S4 | (자체) | `PLAN.md` whoami 행을 `{name, admin, kind}` 글자로 잠근 `tests/test_docs_m12_summary.py:62` | A 가 그 잠금을 새 모양으로 고친다 | — |

### 12.3 명세 검증 2라운드

2판(`cdf212f8`)을 두 격리 검증자가 다시 반박했다. 1라운드의 A1 과 2라운드의 A1 · B1 · B2 · A3 · B3 · B4 · B6 은 원인이 하나다. PR 이 바꾸는 겉모습(출력, 응답, 표 구조, 문서 문장)을 읽는 기존 시험과 그 PR 의 변이를 죽일 시험을 사람이 하나씩 찾아 owns 에 적었다. 그래서 찾지 못한 자리가 라운드마다 남았다.

3판은 자리를 하나씩 더하지 않고 그 원인을 고쳤다(결정 826). §5 에 PR 마다 겉모습 표를 두었다. 표는 검색식과 찾은 자리 전부를 적는다. 규칙도 한 줄 두었다. 빨개지는 것은 표에 없어도 그 PR 의 몫이고 판정은 그 PR 의 head 에서 도는 `rcm/ci` 다. §7 에는 변이마다 죽이는 시험, PR, 종류를 적은 표를 두었다.

지적 칸의 A 와 B 는 검증자다. `-u` 가 붙은 것은 검증자가 확인하지 못했다고 적은 것이고 `B-s` 는 검증자 B 의 제안이다. S5~S9 는 3판을 쓰며 스스로 찾은 것이고 §12.2 의 S1~S4 다음 번호다. 철회한 지적은 둘이다. A5 는 전부를, A7 은 808 부분을 철회했고 근거는 표의 그 행에 있다.

| 지적 | 등급 | 2판 | 3판 | 결정 |
|---|---|---|---|---|
| A1 · B1 | high | `rcm token list` 의 `grants` 칸이 `tests/test_cli_pair.py:793-797` 과 `tests/test_cli_m5b2.py:181`, `:210` 을 빨갛게 하는데 어느 owns 에도 없다 | 사실. 두 파일을 B 의 owns 에 넣었다(F49). B 겉모습 표 B-1 이 같은 머리줄을 읽는 자리 전부를 적는다. `:209` 는 머리줄과 행이 함께 늘어 초록이다 | 826 |
| A2 | medium | F22 가 `tests/test_pairing_server.py:1703` 을 401 확인이라 하고 열 곳이라 한다 | 사실. `:1703` 은 드라이버 client 토큰의 200 사전 잠금이다. 열한 곳으로 고쳤다(F22, A-2) | — |
| A3 · B3 | medium | `release_auth` 가 `INSERT INTO jobs` 에 들어가는 법이 없다. `test_r2_6` 과 픽스처, 열 자리 잠금 | 사실. INSERT 는 그대로 두고 값이 있을 때만 UPDATE 한다. `test_r2_6` 과 픽스처는 고치지 않는다(F52). 열 자리 잠금 넷(F51)은 이미 A 의 owns 이고 자리를 옮긴다 | 822 |
| A4 | low | 채우기가 다른 프리셋의 `mode=release` · `store:<admin>` 잡을 golive 로 집는다 | 사실(`server.py:5011`). 모양에 git_ref · `platform` · 숫자 `confirm_build_number` 를 더했다(F55). 일부러 흉내 낸 잡은 닫힌 쪽이라 받아들인다. GL35 (f) | 823 |
| A5 | low | admin 을 `--replace` 로 교체하면 도는 시도가 75 뒤 다음 시도를 만든다(폐기와 다르다) | 철회: 전제가 일어나지 않는다. 짝짓기는 worker · client 만 하고(`core/pairing.py:58`) 교체는 같은 종류의 행만 바꾼다(`store.py:5232-5240`). client 교체는 grant 를 지워 §4.4 의 둘째 경우에 걸리므로 폐기와 같다. GL31 (e) 가 잠근다(F56) | — |
| A6 | low | 권한이 거둬져 닫힌 마지막 시도의 산출물이 없다는 말이 없다 | 사실(`worker.py:767-774`). 원격은 올린 묶음이 남는다는 것도 찾았다(F57, S9). 고치지 않고 문서 · §1.5 · §9 에 적는다 | 828 |
| A7 | low | 817 과 808 이 「추천」인데 이슈 밖이라 ⛔ 여야 한다 | 808 부분 철회: 2판에서 이미 확정(owner-answers-1.md C 「그렇게해」). 817 은 칸을 사실대로 고쳤다. ⛔ 로 올리지 않은 이유: 오너 답 B 「admin 도 취소한다」가 바라는 결과가 이미 일어난 토큰의 예약만 닫고, 다시 걸면 되돌릴 수 있으며, 반대 안(NULL 로 둠)은 fail-open 이고, 운영 반영 전에 운영 DB 를 읽기 전용으로 재서 먼저 보고한다(§6 #12) | 817 |
| A-u | unknown | `test_r2_6` 의 결과는 구현에 달렸다 | 822 로 닫았다. INSERT 글자가 그대로라 초록이다 | 822 |
| B2 | high | 변이 `m19-withdraw-ignores-holder` 를 죽일 시험이 B 에만 있다 | 사실. A 에 store 수준 GL46 을 더했다(다른 holder · 다른 저장소 · plan 잡 · admin 잡이 그대로). §7 변이 표 | 826 |
| B4 | medium | 명령 문서 잠금(`tests/test_docs_front_door.py`)을 말하지 않고 `--repo` 가 빠졌다 | 사실. F50, §4.11 B 의 세 꼴(두 언어 글자 같게), B 겉모습 표 B-2, GL42 | — |
| B5 | medium | `docs/configuration.md:541` 의 `admin for mode = release` 가 고칠 목록에 없고 GL41 과 어긋난다 | 사실. F33, §4.11 A, GL41 에 더했다 | — |
| B6 | medium | `m19-web-403-drops-token` 이 node 로 닿지 않는다 | 사실. 403 갈래를 순수 함수 `goliveRefusalAction` 으로 빼고 node 변이로 둔다. GL40 은 「단위(node)」, 배선은 GL26 (a) Chrome | 824 |
| B7 | medium | 복원 · 교체와 합치기 · 다른 url 로 다시 넣은 저장소가 §9 · §12 에 없다 | 사실. 셋 다 받아들이고 §9 행과 operating.md 복원 절 문장으로 적는다. 교체는 `server.toml` 도 옮긴다(F35) | 825 |
| B8 | low | `verifyToken` 의 `.catch` 와 `me.bad` 갈래에서 `state.admin` · `state.release` 가 남는다 | 사실(`app.js:6361`, `:6366-6371`). F45 를 사실대로 고치고 두 갈래를 닫았다 | 827 |
| B9 | low | `release_auth` 가 NULL 인 잡의 재시도 판정이 없다 | 사실. §4.4 에 「NULL 은 유효」 한 문장 | — |
| B-u | unknown | 검증자가 시험 · node · mutcheck 를 돌리지 못했다 | 이 재료도 시험을 돌리지 않았다. 겉모습 표는 `git grep` 으로 찾은 자리다. 표에 없는 자리는 826 의 규칙이 맡고 판정은 `rcm/ci` 다 | 826 |
| B-s | 제안 | GL28 은 이미 있는 동작이라 고치기 전에도 초록이다 | 받는다. GL28 을 회귀 잠금 · 문서 잠금으로 표시하고 `tests/test_docs_m19.py` 로 옮겼다. 같은 까닭으로 GL7 · GL8 · GL9 · GL30 · GL37 도 표시했다 | — |
| S5 | (자체) | 언급 없음 | `DB_VERSION - 1` 을 찍고 다시 여는 시험 셋(F53)은 판 28 이 다 가진 스키마에서 멱등이어야 초록이다. GL20 의 마지막 갈래가 잠근다 | — |
| S6 | (자체) | 언급 없음 | 새 한국어 문구는 `tests/web/i18n.test.js:312-376` 의 규칙(「잡」 없음 · 합쇼체 · 괄호 조사 없음)을 따라야 한다(F54) | — |
| S7 | (자체) | 언급 없음 | `goliveGo` 의 `:8788` 줄 글자는 다른 쓰기에도 있어 변이 앵커가 될 수 없다(앵커는 한 번만, `scripts/mutcheck.py:33687`). 새 함수 안에 앵커를 둔다 | 824 |
| S8 | (자체) | 언급 없음 | GL27 · GL28 의 문서 비교가 문서를 안 읽는 파일에 있으면 `tests/conftest.py` 가 실패시킨다. 문서 단언을 `tests/test_docs_m19.py` 로 모았다 | — |
| S9 | (자체) | 언급 없음 | 원격에서 닫힌 마지막 시도는 `_next_attempt_tx` 의 만료(`store.py:4791`)를 지나지 않아 올린 묶음이 남는다(F57) | 828 |

### 12.4 명세 검증 3라운드

3판(`6b664dd8`)을 검증자 둘이 다시 검증했다. 지적은 심각 0, 중간 2, 낮음 8, 확인 못 함 4 다. 메인 세션이 기준 커밋의 코드로 확인해 처리를 정했다. 검증 기록은 핸드오프 폴더의 `verify-r3-a.md` 와 `verify-r3-b.md` 에 있다.

지적 칸의 A 와 B 는 검증자다. 등급이 unknown 인 것은 검증자가 확인하지 못했다고 적은 것이다. A3 · A4 와 B-u1 · B-u2 가 그렇다.

| 지적 | 등급 | 3판 | 4판 | 결정 |
|---|---|---|---|---|
| A1 · A2 | low | §5 의 A-1 표가 `tests/test_web_browser.py:2884` 와 `tests/test_cli_release.py:179` 를 golive 문의 문구를 읽는 자리와 함께 적었다. 둘은 출시 문이 아니다 | 앞의 것은 버전 페이지의 읽기 전용 문구이고 뒤의 것은 `release new` 의 시험이다. A-1 표에서 두 자리를 「찾았지만 고칠 것이 없다(초록 그대로)」 로 표시했다 | — |
| A3 · B-u1 | unknown | 검증자 A 는 권한이 거둬져 `cancelled` 로 닫힌 `finish` 답을 Rust 워커가 어떻게 다루는지 명세에서 확인하지 못했다. 검증자 B 는 그 동작을 코드로만 읽고 돌려 보지 못했다 | Rust 워커는 고칠 것이 없다. `finish` 의 200 답 본문에서 상태를 읽지 않고(`rust/rcmw/src/client.rs:550`) 409 `job_closed` 갈래에서만 읽는다. 답의 값이 `cancelled` 여도 동작은 `retried` 를 받았을 때와 같다. §4.4 「부르는 쪽」 과 F41 에 적었다 | — |
| A4 | unknown | 고치는 파일에 걸린 기존 변이의 앵커가 고친 뒤에도 한 번씩만 맞는지 검증자가 하나씩 확인하지 못했다 | §5 의 규칙 문단 뒤에 문장을 더했다. 구현 담당이 첫 커밋 뒤와 마지막 커밋 뒤에 `tests/test_mutcheck_anchors.py` 를 돌리고 빨갛면 그 PR 이 앵커를 고친다 | 826 |
| B1 | medium | §4.4 가 `_create_job_tx` 에서 ROLLBACK 하고 `ReleaseRightGone` 을 던진다고만 했다. 일반 절의 ROLLBACK 을 지나지 않는 것은 `ScheduleExists` 뿐이라(`store.py:3210-3214`) 이미 끝난 트랜잭션에 ROLLBACK 이 한 번 더 나간다 | §4.4 「잡 생성」 불릿을 고쳤다. `ReleaseRightGone` 을 `ScheduleExists` 와 같은 통과 절(`store.py:3210-3211`)에 넣는다. 그러지 않으면 403 이 500 이 된다 | — |
| B2 | medium | `can_release` 가 거짓이면 사람 출력이 원인을 가리지 않고 grant 안내 줄을 찍는다. 역할 프리셋의 저장소가 달라서(409 `role_not_configured`) 거짓일 때는 틀린 다음 행동이다 | plan 응답과 CLI `--json` 에 `can_release_why` 를 싣고 사람 출력의 줄을 원인마다 가른다. §4.7, §11, GL16 을 고쳤다 | 829 |
| B3 | low | GL13 · GL34 · GL38 은 시간에 기대는데 주입 지점이 적혀 있지 않다 | §7 표 아래에 「시간에 기대는 행의 주입 지점」 문단을 더했다. GL34 는 우편함 비우기를 메서드 하나(`_drain_closed_by_cli`, 이름 추천)로 떼고 어느 시험도 20초를 넘지 않는다 | — |
| B4 | low | GL35 의 v27 픽스처 DB 를 만드는 법이 없다. F53 의 `DB_VERSION-1` 로 다시 찍는 방식은 열이 이미 있다 | `tests/fixtures/db_v0_16_0_schema.sql` 로 만들고 `user_version` 을 27 로 찍은 뒤 새 빌드로 연다. GL20 도 같은 픽스처를 쓴다. 픽스처 파일은 고치지 않는다. GL35 행과 §7 에 적었다 | — |
| B5 | low | F54 가 새 요약 코드의 문구에 `retries_exhausted` 와 같은 인자 이름을 쓴다고 했다. `attempt` · `max` 는 `retrying` 의 인자다 | F54 를 고쳤다. `retrying` 과 같은 인자 이름 `code` · `attempt` · `max` 를 쓴다(`core/outcome.py:159-162`). `retries_exhausted` 는 `code` · `attempts` 다(`:164`) | — |
| B6 | low | 부모 표시가 없는 브라우저 토큰(`add_browser_token` 의 `parent=None` 갈래, `store.py:5470-5473`)을 §9 와 §12 가 받아들인 위험으로 적지 않았다 | §9 에 행을 더했다. 그 토큰은 grant 가 없어 출시를 걸 수 없다(닫힌 쪽). 운영자가 이름을 직접 쳐서 준 grant 는 받아들인다 | — |
| B7 | low | 사람 출력의 줄에 넣을 이름을 읽는 `/api/whoami` 호출이 실패하면 무엇을 찍는지 없다 | §4.7 에 적었다. 이름 자리에 `this token` 을 쓰고 줄은 그대로 찍는다. 종료 코드는 바뀌지 않는다 | — |
| B8 | low | 권한이 거둬져 닫을 때 워커가 넘긴 `summary` · `summary_code` 를 `release_right_withdrawn` 요약으로 바꾼다는 것이 암시만 되어 있다. `cancelled_by` 값 `release-right-withdrawn` 이 같은 이름의 토큰과 겹칠 수 있다 | §4.4 「재시도」 불릿에 적었다. 워커가 넘긴 요약 대신 `release_right_withdrawn` 요약을 쓴다. `rcm token add` 가 그 이름을 거절한다(추천) | — |
| B-u2 | unknown | PR B · C 의 GL 행에 시험이 실제로 단언을 거는지 확인하지 못했다 | 시험이 아직 없어 지금 확인할 수 없다. 구현 끝의 계획 대 시험 검사(build-pr 단계)가 닫는다 | — |

### 12.5 명세 검증 4라운드

4라운드(검증자 둘)는 심각 0 · 중간 1 · 낮음 7 · 확인 못 함 1 이었다. 중간 하나는 두 검증자가 함께 냈다. 확인 못 함 하나는 열린 M18 명세 PR 의 결정 번호가 스냅샷에 없어 겹침을 볼 수 없었다는 것이다. 메인 세션이 그 PR 의 diff 를 읽어 결정 표의 번호가 773~786 뿐임을 확인했다. 이 명세의 790~829 와 겹치지 않는다.

| 지적 | 등급 | 4판 | 고친 것 |
|---|---|---|---|
| `can_release_why` 를 서버 PR 이 만드는데 A 의 행이 세 값을 확인하지 않는다 | medium | §7 의 문장이 「자기 서버 시험에서 확인한다」고만 했다 | GL33 을 넓혀 세 값을 확인한다. PR A 칸과 §6 5번에 829 를 적었다 |
| `rcm token add` 가 `release-right-withdrawn` 이름을 거절하는 규칙에 결정 번호 · 시험 행 · 종료 코드가 없다 | low | §4.4 와 §7 에 추천으로 적었다 | 뺐다. 그 닫힘은 요약 코드 `release_right_withdrawn` 로 가린다 |
| 부모 표시가 없는 브라우저 토큰의 설명이 admin 종류에는 맞지 않는다 | low | 「출시를 걸 수 없다」 | §9 행을 client 종류와 admin 종류로 갈랐다 |
| 결정 799 · 800 · 801 · 829 의 「이슈와 다른가」 칸과 서로 가리키는 말이 낡았다 | low | 799 「같다」, 829 「이슈 밖이 아니다」 | 799 와 829 를 「다르다」로 고치고 800 · 801 이 829 를 가리킨다 |
| whoami 잠금 파일 수가 자리마다 다르다 | low | 「일곱 파일」 | 여섯 시험 파일과 문서 잠금 시험 하나로 맞췄다 |
| §4.3 이 넘기는 인자의 이름과 `_golive_release_allowed` 의 돌려주는 꼴을 적지 않았다 | low | 이름 없음 | `release_auth=` · `release_token=` 과 `(allowed, why)` 를 적었다 |
| 결정 800 · 801 과 §0 · §1 · §10 의 요약이 한 줄만 말한다 | low | — | 800 · 801 만 고쳤다. 요약 절은 그대로 두고 829 가 덧붙는 것으로 읽는다 |
| 우편함 행의 값 형식, 훑기가 쓰는 사건 종류, 새 문구의 한국어 번역이 없다 | low | — | 고치지 않았다. 구현 담당이 정하고 PR 본문에 적는다. 얼리는 계약이 아니다 |

새 식별자 `release_token` 은 기준 커밋의 `src` 와 `tests` 에서 `git grep` 0건이다.

## 13. 구현하며 바뀐 것 (Changed while implementing)

명세가 승인된 뒤 메인 세션만 이 절을 채운다. 표의 행은 세 PR 본문의 「Differs from the spec」 표와 「Remaining findings」 표에서 옮겼다.

### PR A (#404)

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세와 다름 | admin 의 golive 출시 | 출시 역할의 프리셋이 다른 저장소의 것이어도 통과했다 | 모든 토큰에 409 `role_not_configured` | 한 저장소의 권한으로 다른 저장소의 출시가 도는 길을 닫는다 | 명세 §4.3, 결정 808(오너 확인 2026-12-23) |
| 명세와 다름 | `_withdraw_release_rights_tx` 의 시각 인자 | `ts` | `now: datetime` | 우편함 값과 상태 기록이 같은 시각을 쓴다 | 구현 판단(명세 §12.5 가 맡긴 범위) |
| 명세와 다름 | store 의 공개 이름 | §4.5 표의 이름 | 그보다 많다: `closed_by_cli_pending` · `clear_closed_by_cli` · `release_url_sha256` · `closed_by_cli_key` · `closed_by_cli_value` · `RELEASE_RIGHT_WITHDRAWN_CODE` | 우편함 형식을 한 곳에서만 만들게 했다 | 구현 판단(§12.5) |
| 명세와 다름 | 변이 `m5s-golive-release-without-admin` 의 앵커 | — | 새 문의 판정 호출 줄로 옮기고 GL1 을 죽이는 시험에 더했다 | 새 변이와 다른 줄에서 같은 문을 깬다 | 명세 §7 변이 표 |
| 명세와 다름 | 우편함 단위 시험의 이름 | — | GL34 표식을 붙이지 않았다 | GL34 는 CLI PR 의 e2e 행이다 | 명세 §7 |
| 명세와 다름 | 권한 없는 토큰이 받는 403 의 문구 | `…admin token` | `this token (<이름>) cannot go live for <저장소>` | 무엇이 모자란지와 어느 토큰인지 말한다 | 명세 §5 의 PR A 겉모습 표 |
| 명세와 다름 | GL30 · GL31 · GL4 시험의 방식 | 진짜 서버 프로세스와 CLI, 설정 파일 다시 쓰기 | 같은 프로세스의 HTTP 서버에 진짜 라우트(`/pair` · `/api/login` · `/reload`)로 보낸다. `rcm wait` 의 2 는 그 명령이 쓰는 사상 함수로 본다 | CLI 는 다음 PR 의 파일이다 | 구현 판단 |
| 명세에 없음 | `/api/whoami` 가 출시 권한을 읽다 실패할 때 | 정의 없음 | 200 이고 `release: []`, `last_error` 에 예외 종류를 남긴다 | 명세 §4.7 「배열은 언제나 있다」. 빈 배열이 닫힌 쪽이다 | P3 지적 |
| 명세에 없음 | 우편함 비우기에서 알리지 못한 잡 | 정의 없음 | 그 잡의 행만 남기고 다음 바퀴에 다시 알린다. 다른 잡은 알리고 행을 지운다 | 결정 806 「빠지지 않는다」 | P3 지적 |
| 명세에 없음 | 권한 출처(`release_auth`)를 읽을 수 없는 시작 전 출시 잡 | 정의 없음 | 권한을 거두는 훑기가 만나면 누구의 잡이든 취소한다. 75 뒤에도 다음 시도를 만들지 않는다 | 누구의 권한인지 알 수 없는 잡이 출시되면 안 된다(§4.4 「읽을 수 없는 출처는 무효」) | P3 지적, 오너 확인 전 |
| 명세에 없음 | `add_token(grants=…)` 에서 grant 행이 실패할 때의 문구 | 정의 없음 | `could not add the release grant for '<저장소>'` | 이름이 겹치지 않았는데 겹쳤다고 말하던 것을 고쳤다 | P3 지적 |
| 명세와 다름 | 토큰 폐기가 취소하는 잡(결정 794) | 권한 주인이 그 토큰인 시작 전 출시 잡 | 그 토큰과 그 브라우저 후손(로그인 사슬을 따라 몇 단계든)이 요청한 잡도 취소한다. 로그인 사슬을 따라갈 수 없는 시작 전 예약도 닫는다(판 28 채우기와 같은 닫힌 쪽 규칙) | 브라우저 토큰 하나만 폐기하면 아무것도 취소되지 않았다. 가운데 브라우저 토큰을 폐기하면 후손의 예약이 남았다. 결정 794 의 「그 토큰(과 브라우저 후손)이 건」 을 따른다 | P5 가장자리 점검 · P6 재확인 |
| 명세에 없음 | 미리 보기에서 권한 읽기가 실패했을 때 | 정의 없음(500) | 정상 코드, `can_release` · `can_release_why` 는 `null` | plan 잡은 이미 들어갔다. 모름을 거짓이나 참으로 말하지 않는다 | P5 가장자리 점검 · 오너 확인 전 |
| 명세에 없음 | 폐기된(또는 로그인 사슬이 죽은) 토큰이 요청한 도는 출시 잡의 75 | 정의 없음 | 다음 시도를 받지 않고 `cancelled`(`release_right_withdrawn`)로 끝난다. 뿌리 토큰을 폐기한 경우와 같다 | 폐기는 도는 시도를 건드리지 않지만 앞으로의 시작은 막는다. 정당한 출시가 일시 실패하면 다시 예약해야 할 수 있다 | P6 재확인 · 아스트라와 논의해 선 조치 · 오너 확인 전 |
| 명세와 다름 | `jobs.release_auth` 의 `via` 값 | `"grant"` · `"admin"`(§4.4) | 권한을 거두는 순간 걸리는 도는 잡은 `"withdrawn"` 으로 바뀐다(키 넷과 나머지 값은 그대로) | 거둔 뒤 다시 로그인하거나 권한을 다시 줘도 그 잡은 다음 시도를 받지 않아야 한다. 서버 안에서만 쓰는 값이고 표 · 열은 그대로다 | P6 재확인 · 오너 답 2026-12-23 「폐기 순간에 막는다 (Recommended)」 |

마지막 줄은 오너의 답을 따랐다. 오너는 2026-12-23 에 「폐기 순간에 막는다 (Recommended)」 를 골랐다. 권한을 거두는 순간 걸리는 도는 출시 잡은 `release_auth.via` 가 `"withdrawn"` 이 된다. 그 뒤 다시 로그인하거나 권한을 다시 줘도 그 잡은 75 로 끝난 뒤 다음 시도를 받지 않는다. §4.4 는 `via` 를 `"grant"|"admin"` 둘로만 적었으므로 이 값은 명세와 다르다. §4.4 의 본문은 고치지 않고 이 줄로 차이를 남긴다.

#### 남긴 지적

고치지 않고 남긴 것이다. 높음은 없다.

| # | 지적 | 등급 | 왜 남겼나 | 어디로 |
|---|---|---|---|---|
| 1 | 브라우저의 부모가 폐기가 아니라 다시 로그인해 비밀이 바뀌면 그 아래 브라우저가 건 시작 전 예약이 남는다. 도는 잡의 다음 시도는 막힌다(시험으로 잠금) | medium | 폐기가 아니어서 결정 794 의 범위 밖이다 | 후속 |
| 2 | 로그인 사슬을 따라갈 수 없는 도는 잡이 관계없는 토큰 폐기의 `running` 목록에 함께 나온다 | low | 닫힌 쪽 동작이고 정상 데이터에서는 생기지 않는다 | 후속 |
| 3 | 이미 거둠 표시가 된 도는 잡은 나중의 `revoke-grant` 보고에 다시 나오지 않는다 | low | 그 잡은 이미 다음 시도를 받지 않는다 | 후속 |
| 4 | 명세 §4.4 는 `via` 를 `grant` · `admin` 둘로만 적는다 | low | 명세는 머지 뒤 §13 에만 적는다 | 이 절. 위 표의 마지막 줄이 적는다 |
| 5 | `POST /jobs` 가 「지금 어느 프로파일의 golive 역할도 아닌 프리셋」 의 `mode=release` 를 막지 않는다 | low | 이 PR 전부터 있던 동작이고 명세 범위 밖이다 | 후속 |
| 6 | `docs/release-contract.md` 에 폐기 범위를 말하는 절이 없다. 한국어 거울에도 그 구역이 없다 | low | 정본은 `docs/configuration.md` 와 CHANGELOG 다 | 후속 |
| 7 | `delete_token_row` 뒤에 남는 `login_parent` 표식이 다시 쓰인 이름에 잘못 읽힐 수 있는지 | unknown | 그런 표식을 만드는 길을 찾지 못했다 | 후속 |

### PR B (#405)

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세에 없음 | `rcm token add --release` 의 출력 | 정의 없음 | stderr 에 `it can go live for: <repos>` 한 줄을 더 찍는다 | 무엇을 줬는지 바로 보인다 | 구현 판단(§4.8) |
| 명세에 없음 | 권한을 거둘 때의 줄 | 정의 없음 | `cancelled go-live job(s) #a #b (not started)`, 도는 잡마다 `still running: #N — rcm cancel N stops it`. 건드린 잡이 없으면 찍지 않는다 | 무엇이 취소됐고 무엇이 남았는지 알린다 | 구현 판단(§4.8) |
| 명세에 없음 | 이름을 모를 때의 명령 예 | 정의 없음 | plan 줄과 403 힌트 모두 이름 자리에 `<token>` 을 쓴다(whoami 가 실패했거나 이름이 규칙에 안 맞을 때). 문장의 주어는 `this token` 이다 | 지어낸 이름을 쓰지 않고 복사할 수 없는 명령도 만들지 않는다 | 구현 판단(§4.7) |
| 명세에 없음 | worker 토큰의 plan 줄 | 정의 없음 | grant 명령 없이 `this token cannot go live for <repo>` 만 찍는다 | store 가 거절할 명령을 권하지 않는다 | P3 지적 |
| 명세에 없음 | plan 파일이 없는 갈래 | 정의 없음 | 출시할 수 없으면 cannot 줄을 stderr 에 한 번 찍는다 | 그 갈래에는 stdout 의 plan 줄이 없다 | P3 지적 |
| 명세에 없음 | grant 거절 문구 | 정의 없음 | 브라우저 토큰 거절에 부모 토큰의 실제 이름을 넣고 없는 토큰 · 폐기된 토큰 거절에 `see rcm token list` 를 붙인다 | 다음에 할 일을 알린다 | P3 지적 |
| 명세에 없음 | 설정 파일 없이 돈 `rcm token list` | 정의 없음 | grant 에 `(not configured)` · `(url changed)` 를 붙이지 않고 `release:<repo>` 만 보인다 | 읽지 않은 설정에 대해 단정하지 않는다 | P3 지적 |
| 명세와 다름 | `revoke-grant` 의 도움말과 문서 | 「그 토큰의 출시 잡」 | 「그 저장소에서 그 grant 로 건, 시작 전 출시 잡」 | 실제 동작이 그렇다. 동작은 바뀌지 않았다 | P3 지적 |
| 명세와 다름 | 알림 예의 훅 | `echo` | `curl` 로 실제로 보내는 꼴 | 서버는 훅의 출력을 버린다 | P3 지적 |
| 명세에 없음 | 되풀이한 `--release REPO` | 정의 없음 | 한 번으로 친다 | 같은 권한을 두 번 적지 않는다 | 구현 판단 |
| 명세와 다름 | GL27 의 방식 | 훅 프로세스 | 진짜 `Notifier.deliver` 에 환경을 적는 `run` 을 넣었다 | 프로세스 없이 같은 환경을 본다 | 구현 판단 |
| 명세와 다름 | GL34 의 방식 | `JANITOR_SECONDS` 를 줄인 실제 루프 하나 | 시험이 둘이다. 하나는 주기를 줄인 진짜 `_janitor_loop` 를 스레드로 돌린다(서버 전체 기동은 아니다). 다른 하나는 `_drain_closed_by_cli()` 를 직접 두 번 부른다 | 루프의 배선과 두 바퀴째의 빈 결과를 따로 본다 | 구현 판단 |
| 명세와 다름 | `docs/configuration.md` 의 알림 예 자리 | 목록 뒤의 블록 | **Notifications** 불릿 안의 이어지는 문단 | 그 불릿의 설명에 붙는다 | 구현 판단 |
| 명세에 없음 | `already granted` · `renewed` 로 끝난 `grant` | 정의 없음 | 설정을 바꿨는데 서버가 여전히 거절하면 `rcm reload` 를 하라는 한 줄을 stderr 에 더한다. 처음 주는 `granted` 에는 없다 | 설정의 url 만 바꾸고 reload 하지 않으면 안내가 제자리를 돌았다 | P5 가장자리 점검 |
| 명세에 없음 | 설정 파일 없이 돈 `grant` · `add --release` | 「설정에 그 저장소가 없다」 | 설정 파일을 찾지 못했다는 것과 `--config` 를 말한다 | 읽지 않은 설정에 대해 단정하지 않는다 | P3 지적 |

#### 남긴 지적

고치지 않고 남긴 것이다. 높음과 중간은 없다.

| # | 지적 | 등급 | 왜 남겼나 | 어디로 |
|---|---|---|---|---|
| 1 | 설정의 url 을 바꾸고 reload 하지 않은 채 처음 주는 `grant` 는 `granted` 한 줄만 찍는다(reload 안내는 `already granted` · `renewed` 에만) | low | CLI 는 서버가 읽어 둔 url 을 알 길이 없다. 문서가 reload 를 먼저 하라고 말한다 | 후속 |
| 2 | reload 안내 줄은 거절의 여러 원인 가운데 하나만 말한다 | low | 조건문으로 쓰여 거짓은 아니다 | 후속 |
| 3 | 403 의 힌트가 브라우저 토큰에도 `grant` 를 권한다(브라우저 토큰은 부모의 권한을 따른다) | low | 서버가 주는 힌트 문구이고 명세의 문구 그대로다 | 후속 |
| 4 | `rcm token list` 의 `paired from` 칸이 길면 `grants` 칸이 밀린다 | low | 표 너비는 이 PR 의 범위 밖이다 | 후속 |
| 5 | plan `--json` 의 종료 코드를 권한 유무별로 견준 실기 확인이 없다 | unknown | 단위 시험은 있다 | 후속 |

### PR C (#406)

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세와 다름 | GL24 가 보는 버튼의 자리 | 같은 버전 페이지에서 새 버전 · 초안 버리기 · 비밀 버튼 | 새 버전과 초안 버리기는 버전 목록 화면에서 본다 | 버전 페이지에는 그 버튼들이 없다 | 구현 판단 |
| 명세와 다름 | `goliveCtx` 가 넘기는 값 | `canRelease` 하나 | `canRelease` 와 `repo` | 거절 이유 문구가 저장소 이름을 말한다 | 구현 판단 |
| 명세와 다름 | `verifyToken` 이 담는 `release` | 배열 그대로 | 문자열 항목만 거른 배열 | 저장소 이름과 바로 비교하는 값이다(닫힌 쪽) | 구현 판단 |
| 명세와 다름 | GL26 (a) 의 403 이 나오는 곳 | 진짜 출시 라우트 | 권한은 진짜 서버에서 거두고 403 은 스토어 탭 스텁이 서버와 같은 본문으로 낸다 | 브라우저 시험은 스토어 탭 호출을 스텁으로 갈아 끼운다 | 구현 판단 |
| 명세와 다름 | GL24 의 비밀 버튼 | 같은 버전 페이지 | 그 버튼이 있는 화면(설정이 덜 된 관문 화면)에서 본다 | 버전 페이지에는 그 버튼이 없다 | 구현 판단 |
| 명세에 없음 | 403 과 409 토스트의 문구 | §4.9 는 `golive.why.grant` 만 정했다 | `error.release_grant_required` 와 `error.role_not_configured` 를 두 언어로 더했다 | 한국어 화면에 서버의 영어 문장이 나오던 것을 고쳤다 | P3 지적 |
| 명세에 없음 | 권한이 지워지는 순간의 화면 | §4.9 는 지우는 자리만 정했다 | 지운 직후에 스토어 화면을 다시 그린다. 출시 403 을 받으면 권한을 다시 읽기 전에 보내기를 닫는다 | 새 토큰이 확인되기 전이나 다시 읽기가 실패했을 때 버튼이 켜진 채 보이던 것을 고쳤다 | P3 지적, 결정 827 |
| 명세와 다름 | i18n 키 `golive.why.admin` | 쓰는 곳이 없어지면 지울 수 있다 | 남겼다 | 다른 PR 과 같은 파일을 더하기만 하기로 했다 | 명세 §5 |
| 명세에 없음 | `#/moved/` 로 옮겨 온 토큰을 받을 때 · 401 로 토큰을 잊을 때 | 정의 없음 | 앞 토큰의 이름과 출시 권한을 먼저 지우고 거절된 그 토큰의 늦은 whoami 답만 버린다(다른 토큰의 확인은 버리지 않는다) | 확인하지 않은 토큰에 켜진 보내기 버튼을 보이지 않는다 | P5 가장자리 점검 |
| 명세에 없음 | 이유 줄의 긴 저장소 이름 | 정의 없음 | `style.css` 에 줄바꿈 규칙 한 줄 | 390px 에서 영역을 넘었다. 이 PR 의 범위 밖 파일이라 범위 정정을 받아들였다 | P3 지적 |

#### 남긴 지적

고치지 않고 남긴 것이다. 높음과 중간은 없다.

| # | 지적 | 등급 | 왜 남겼나 | 어디로 |
|---|---|---|---|---|
| 1 | 같은 토큰을 입력 창에 다시 넣었는데 그 토큰이 401 을 받으면 창이 「확인 중」 에 머문다 | low | 거절된 그 토큰의 확인을 버린다는 규칙의 결과이고 다시 누르면 풀린다 | 후속 |
| 2 | 다른 탭이 토큰을 지우면 입력 창에서 확인 중이던 새 토큰의 답이 버려진다 | low | 좁은 시간 창이고 출시 단추는 닫힌 채다 | 후속 |
| 3 | 새로 친 토큰의 확인이 네트워크 오류로 끝나면 그 토큰이 저장되지 않는다. 그래서 페이지를 다시 열면 앞 토큰으로 돌아간다 | low | 이 PR 전부터 있던 동작이다 | 후속 |
| 4 | 401 이 거절된 토큰의 확인만 버리게 하는 조건문과 `style.css` 한 줄에 변이가 없다(시험은 있다) | low | 시험이 그 규칙을 잠근다 | 후속 |
| 5 | CHANGELOG 의 #406 문장을 잠그는 문서 시험이 없다 | low | 동작은 Chrome 시험이 잠근다 | 후속 |

### 묶음 전체

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세와 다름 | 머지 순서 | A, B, C(§5 · §6 11번) | A(#404) → C(#406) → B(#405) | C 의 검사가 먼저 초록이 됐다. B 와 C 는 겹치는 레지스트리 파일만 공유한다 | 메인 세션(머지 단계) |

실기 확인(P4)에는 `scripts/acceptance` 스크립트와 `docs/acceptance/reports/` 보고서가 없다. 명세에 `(live)` 행이 없기 때문이다. 대신 검증자 둘이 각자의 시험 서버에서 CLI 행 아홉과 웹 행 여덟을 돌렸고 모두 PASS 였다. 기록은 각 PR 의 `verify-round: … stage=P4` 댓글에 있다.
