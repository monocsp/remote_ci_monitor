# M16 작업 명세: rcm-ci 를 [오너 기기](linux 풀)에서도 돌린다

> 이 문서는 M16 의 작업 명세 4판이다. 1판은 격리 검증 1라운드에서 검증자 둘에게 반박 HIGH 2건, MED 7건, LOW 5건을 받았고 2판이 그것을 고쳤다. 2판은 2라운드에서 검증자 둘에게 HIGH 1건, MED 8건, LOW 7건(두 검증자의 합)을 받았고 3판이 그것을 고쳤다(§12.1 의 2라운드 표). 3판은 3라운드에서 검증자 둘에게 HIGH 0건, MED 4건, LOW 9건(두 검증자의 합)을 받았고 이 판이 그것을 고쳤다(§12.1 의 3라운드 표). 오너는 2026-12-20 에 결정 페이지의 질문에 모두 답했고 답은 모두 기본값과 같았다. 그래서 질문이 걸린 결정은 확정 2026-12-20 이다(§1, §11). 그 뒤 마지막 라운드의 검증이 MED 2건과 LOW 5건을 냈고 이 판이 그것도 고쳤다(§12.1 의 마지막 라운드 표).
>
> 출처는 in 파일 `.verify/handoff/m16/P1-1-in.md` 와 M15 명세(`docs/m15-workplan.md`)의 §3 F32~F35, §4.9, §12, §6 #17 이다. in 파일은 git 이 무시하는 폴더에 있어서 레포에 들어가지 않는다. M15 §12 가 이 명세로 넘긴 시나리오 RQ26~RQ29 는 LC 행으로 받았다(§12.2). M15 §6 #17 은 이 명세를 여는 일을 「대기」로 남겨 두었고 이 명세가 그 일을 연다.
>
> 오너의 말을 옮긴다. 오너의 말은 아래 넷뿐이다. 대괄호 안은 이 명세가 가린 기기 이름이다. 공개 레포이기 때문이다(§8).
>
> - 2026-12-16(M15 도중): 「아니면 이 ci 들을 윈도우에서 [오너 기기]에 맡겨서 진행해보는거는 어때?」 in 파일에 따르면 오너는 이 말에 앞서 CI 가 느리다고 했다. [빌드 머신]을 하류 프로젝트의 게이트 잡과 나눠 쓰기 때문이다.
> - 2026-12-16: M15 의 Q11 에 a 로 답했다. 요청 10 을 1.0.1 에 넣지 않고 1.0.1 뒤에 따로 M16 명세로 나눈다는 답이다.
> - 2026-12-20: 「M16 명세 진행해」
> - 2026-12-20: 결정 페이지에 답했다. Q1~Q8 · Q10 · 레인에는 「추천대로」, Q9 에는 「a: 막지 않음」이다.
>
> 오너가 늘 지키라고 한 규칙도 이 명세에 걸린다. CI 는 최소로 돌리고 push 는 묶어서 한다. 사람 손이 되도록 적게 들게 한다. 공개 레포에는 오너의 기기 이름과 빌드 머신의 호스트 이름을 쓰지 않는다.
>
> 결정 번호는 748 부터 772 까지다. 1판은 765 까지였고 2판이 766~770 을, 3판이 771 을, 4판이 772 를 더했고 771 을 ⛔ 로 바꿨다. ⛔ 였던 결정은 2026-12-20 오너의 답으로 모두 확정됐다(§11). M15 §11 은 747 에서 끝나고 `docs` 와 `PLAN.md` 에서 `^| 74[5-9] ` 를 `git grep` 하면 M15 의 745~747 만 나온다. 2026-12-20 에 받아 온 `origin/dev`(기준 커밋과 같다)에서 `git grep -n -E '^[|] ?(76[6-9]|77[0-9]) ' origin/dev -- docs PLAN.md` 를 돌리면 아무 줄도 나오지 않는다. 시나리오 접두어는 `LC` 다. 기준 커밋에서 이 워크트리의 `./.venv/bin/python tools/scenario_trace.py --prefix-usage LC` 를 돌리자 `prefix LC: no test uses it — free for a new workplan` 이라고 답했다.
>
> 기준 커밋은 `3f4be5eb6804122253fe09081b2a095cf4b3ae5e` 다. 1.0.1 뒤의 origin/dev 이고 명세를 시작할 때 이 워크트리의 HEAD 와 같았다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 헷갈리지 않으면 `config.py` 처럼 파일 이름만 적는다. 감시기 템플릿은 `src/remote_ci_monitor/skills/rcm-ci-connect/templates/` 에 있고 `templates/` 로 줄여 적는다. 명세 PR 의 브랜치는 `docs/m16-rcm-ci-on-linux-pool-workplan` 이다.

본문과 표는 아래 말을 여기서 정한 뜻으로 쓴다.

- **[빌드 머신]** = `rcm serve` 와 감시기를 돌리고 `rcm/ci` 를 올리는 오너의 Mac(`CONTRIBUTING.md:16`).
- **[오너 기기]** = 오너의 Windows 기기. rcm 에서는 풀 `linux` 에 속한 원격 워커이고 Ubuntu 24.04 위에서 루트 없이 돈다.
- **중계** = 스스로 상태를 올리지 못한 잡의 결과를 감시기가 대신 올리는 일. 잡이 끝나고 120초가 지난 뒤에 올린다(`templates/rcm_ci_watch.py:74`, `:1089-1108`).
- **조상 초록** = `tools/ci_plan.py` 가 이미 검사한 파일을 건너뛰려면 있어야 하는 초록 조상 커밋(`tools/ci_plan.py:15-24`).
- **계획** = `rcm-ci.sh` 가 잡마다 정하는 실행 범위. `reuse` 는 초록이던 조상과 파일이 같을 때, `docs` 는 문서만 바뀌었을 때의 짧은 검사이고 `full` 은 모든 단계다(`CONTRIBUTING.md` 「What `rcm/ci` runs」).
- **1단계 · 2단계** = §4.1 의 두 단계. 1단계에서는 사람이 `--pool linux` 로 낸 `rcm-ci` 만 [오너 기기]로 간다. 2단계에서는 rcm 이 빈 기기를 고른다.
- **Linux 길** = `uname -s` 가 정확히 `Linux` 이고 `RCM_CI_PYTHON` 이 비어 있는 `rcm-ci.sh` 실행. 이때만 새 도구 검사와 PATH 앞에 `$HOME/.local/bin` 을 두는 일과 `umask 022` 가 돈다. 스크립트 안에서 이 길을 나타내는 변수의 이름은 `PORTABLE` 이다.
- **Mac 길** = 그 밖의 모든 `rcm-ci.sh` 실행. macOS 의 [빌드 머신]과 `RCM_CI_PYTHON` 을 준 모든 시험이 여기에 든다. 오늘과 같되 넷만 다르다(§4.3 「Mac 길에서 바뀌는 넷」).

## 0. 한 줄

M16 은 `rcm-ci` 잡이 [오너 기기](풀 `linux`)에서도 돌 수 있게 한다. 그러면 필수 상태 `rcm/ci` 가 [빌드 머신] 하나에만 기대지 않는다. [빌드 머신]은 하류 프로젝트의 게이트 잡도 돌린다. in 파일의 측정으로는 그 게이트 잡이 [빌드 머신]의 전체 잡 시간 가운데 67% 를 쓴다. 바꾸는 것은 스크립트와 그 둘레의 프리셋이고 서버와 감시기와 `.rcm/ci.toml` 은 바꾸지 않는다. 사용자에게 바뀌는 것은 아래와 같다.

- 오너가 새 `rcm-ci.sh` 를 두 기기에 설치하고 [오너 기기]에 도구를 깔고 예시 프리셋을 적용하면 PR 의 `rcm/ci` 가 [오너 기기]에서 올 수 있다. PR 화면은 지금처럼 `queued · #N`, `running · #N`, `passed · #N · …` 차례로 보인다. 결과는 잡이 끝나고 2~3분 뒤에 오른다. 감시기가 중계하기 때문이다.
- 켜는 일은 두 단계다. 1단계는 실제 PR 의 부담을 옮기지 않는다. 사람이 `--pool linux` 로 낸 증명 실행만 [오너 기기]로 간다. 2단계는 증명 열 번과 #353 이 끝난 뒤에 켜고 그때부터 rcm 이 빈 기기를 고른다.
- 2단계가 약속하는 것은 하나다. 같은 컴퓨터에서 `rcm-ci` 가 한 번에 하나만 돈다(`concurrency_scope = "host"`). 이 약속에 들지 않는 것이 둘 있다. 하나는 `@local` 레인이다. 하류 프로젝트의 게이트 잡이 쓰는 이 레인도 `rcm-ci` 를 집을 수 있게 되므로 2단계는 M5r 의 결정 188 이 정한 「[하류 프로젝트]의 레인 둘을 건드리지 않는다」를 뒤집는다(Q9). 다른 하나는 [빌드 머신]의 `full` 계획이다. [오너 기기]의 초록은 조상이 되지 않으므로 `full` 계획이 늘 수 있다(E12, Q3). [오너 기기]가 실제로 얼마나 덜어 주는지는 2단계를 켠 뒤 한 주 동안 재고 지금 값은 모두 `—` 다(결정 766).
- [빌드 머신](macOS)에서는 새 도구 검사, PATH 앞에 `$HOME/.local/bin` 을 두는 일, `umask 022` 가 돌지 않는다. 그것들은 Linux 길에만 걸린다. 도구가 하나라도 빠졌거나 판이 모자라면(Python 3.11 · 3.14, node 22 계열, gitleaks 8.19 이상, 그리고 Rust 시험이나 `mutcheck` 가 도는 판의 cargo 와 cc) 종료 75 이고 상태는 `unavailable` 이다. 토큰이 있는 기기는 `error` 를 올려 `pending` 을 남기지 않는다. 토큰이 없는 기기는 아무것도 올리지 않는다(결정 767 · 772). [빌드 머신]에서 바뀌는 것은 넷이고 단계와 상태 글과 종료 1 은 그대로다. 넷은 `uname` 한 번, `--preflight` 인자, 토큰을 못 읽는 `mutcheck=only` 의 75, 런처가 설치된 스크립트를 못 찾을 때의 75 다(§4.3, 결정 754).
- [오너 기기]가 꺼져 있으면 잡은 [빌드 머신]으로 간다(2단계). 도는 도중에 죽으면 PR 에 `unavailable · #N · lost` 가 오른다. 그때는 사람이 다시 push 하거나 `rcm run rcm-ci --pool mac2` 로 낸다.
- 2단계에서 [오너 기기]가 도구를 잃거나 판이 어긋나면 그 기기가 집은 PR 에 `error · unavailable · #N · infra at tools` 가 오른다. 틀린 초록은 아니다. 그때 사람은 그 PR 을 `rcm run rcm-ci --pool mac2 …` 로 다시 낸다. 누가 언제 보고 어떻게 멈추는지는 오너가 Q10 에서 기본인 a 로 정했다(확정 2026-12-20). 첫 한 주만 메인 세션이 읽고 그 뒤로는 읽지 않는다. 멈추는 첫 걸음은 프리셋의 2단계 키를 지우고 `rcm reload` 하는 일이다(결정 771).
- 오너가 [오너 기기]를 다 갖췄는지는 `rcm machines` 가 아니라 스크립트 자신이 알려 준다. `rcm-ci.sh --preflight` 가 도구와 판을 한 줄씩 찍고 모자라면 75 로 끝난다(결정 768).
- GitHub 로그인이 없는 Linux 길의 기기는 공개 상태를 읽어 계획을 세운다(`tools/ci_plan.py --anonymous`). Rust 시험을 건너뛸 수 있는지 볼 때 쓰는 `rust_clock` 도 같은 길로 읽는다. Mac 길은 토큰이 없을 때도 오늘 그대로이고 계획은 `full` 이다(결정 757).

얼린 계약은 바뀌지 않는다(§4.6). DB 는 v27, `/api/status` 의 `schema_version` 은 1, 워커 프로토콜은 2 그대로다. `rcm` 의 종료 코드와 CLI 플래그, `.rcm/ci.toml` 의 키도 그대로다. 새로 생기는 것은 넷이다. `tools/ci_plan.py` 의 깃발 하나(`--anonymous`), `scripts/ci/rcm-ci.sh` 의 새 종료 코드 75 와 인자 하나(`--preflight`), 예시 프리셋 파일 하나다. 기존 시험은 한 줄도 고치지 않는다(§5).

이 명세는 네이티브 Windows 워커(#354)와 Flutter 속도 작업을 하지 않는다. 하류 프로젝트도, `~/.config/rcm` 이나 운영 설정도 고치지 않는다. 운영 설정에는 오너가 패치를 적용한다.

## 1. 출처와 오너 결정

요청마다 이 명세가 정한 것을 나란히 둔다.

| # | 요청이 말하는 것 | 이 명세가 정한 것 |
|---|---|---|
| 1 | 「아니면 이 ci 들을 윈도우에서 [오너 기기]에 맡겨서 진행해보는거는 어때?」: 하류 프로젝트의 게이트와 빌드 머신을 나눠 쓰느라 CI 가 느리다. 함축: `rcm-ci` 가 [오너 기기]에서도 돌아 빌드 머신의 부담이 준다 | `rcm-ci` 가 [오너 기기](풀 `linux`)에서도 돌 수 있게 스크립트와 프리셋 예시를 고친다. 두 단계로 켠다: 1단계는 사람이 `--pool linux` 로 보낸 증명 실행뿐이라 실제 PR 의 부담은 옮기지 않는다. 2단계는 `placement = "any-capable"` 에 `concurrency_scope = "host"` 를 더해 rcm 이 빈 기기를 고른다(결정 749 · 766). 서버 · 감시기 · `.rcm/ci.toml` 은 바꾸지 않는다(결정 758) |
| 2 | M15 Q11 = a: 1.0.1 에 넣지 않고 M16 명세로 나눈다(2026-12-16) | 이 명세가 그 M16 이다. M15 §12 가 옮긴 시나리오 RQ26~RQ29 는 LC 행으로 받았다(§12.2의 표) |
| 3 | M15 §4.9 의 뼈대 네 가지: 프리셋에 풀을 더함 · 토큰이 없는 기기의 상태는 중계 · 인터프리터는 기기마다 · 조상 이어짐은 중계 글을 어떻게 쓰느냐에 달림 | 1번은 결정 749 · 759. 2번은 결정 751 · 752(중계 그대로, 조상으로는 안 침). 3번은 프리셋 env 가 아니라 스크립트가 기기에서 고른다(결정 753). 4번은 결정 752 · 757 |
| 4 | 「M16 명세 진행해」(2026-12-20) | 명세만 쓴다. 코드와 운영 설정은 이 PR 에 없다 |

오너가 글자로 확정한 것은 셋이다. M15 Q11 에 한 답 a(2026-12-16), 방향을 정한 「M16 명세 진행해」(2026-12-20), 그리고 2026-12-20 의 결정 페이지 답이다. 결정 페이지에서 오너는 Q1~Q8 · Q10 · 레인에 「추천대로」, Q9 에 「a: 막지 않음」이라고 답했다. 답이 모두 기본값과 같아서 설계는 바뀌지 않았다. 질문이 걸린 결정은 확정 2026-12-20 이다(§11). 질문이 걸리지 않은 결정은 추천 그대로이고 머지로 승인된다.

요청이나 앞선 명세와 이 명세가 다른 곳은 아래 일곱이다. 질문이 걸린 여섯 줄은 2026-12-20 오너의 답으로 확정됐다. 종료 코드 75 의 줄은 질문이 걸리지 않은 결정 754 · 756 · 759 에도 기대므로 그 부분은 머지로 승인된다.

| 무엇 | 요청 · 앞선 명세 | 이 명세 | 까닭 | 결정 |
|---|---|---|---|---|
| `rcm-ci` 를 [오너 기기]로 보내는 방식 | 「아니면 이 ci 들을 윈도우에서 [오너 기기]에 맡겨서 진행해보는거는 어때?」(맡긴다) | 두 단계로 나눈다. 1단계는 사람이 `--pool linux` 로 낸 증명 실행뿐이라 실제 PR 의 부담을 옮기지 않는다. 2단계 `any-capable` 은 같은 결과 열 번과 #353 뒤에 켜고, 같은 컴퓨터에서 `rcm-ci` 가 한 번에 하나만 돌게 묶는다 | 한 번도 초록을 낸 적이 없는 기기(그 잡 실패)가 증명 없이 머지를 열면 안 된다. 감시기와 `.rcm/ci.toml` 을 바꾸지 않아야 옛 설치본이 안전하다. 묶지 않으면 [빌드 머신]의 두 풀에서 `rcm-ci` 가 둘 돌 수 있다 | 749 · 766, Q1 · Q9 |
| [오너 기기]의 초록을 이미 검사한 파일의 조상으로 치나 | M15 RQ29: [빌드 머신]의 초록과 [오너 기기]의 초록을 서로의 조상으로 쓴다 | [오너 기기]의 초록은 머지를 열지만 조상은 되지 않는다 | 중계 글 `passed · #N · …` 은 `tools/ci_plan.py` 가 받는 두 꼴에 맞지 않는다. 잡이 그 글을 쓰게 하는 것은 안전하지 않다 | 752, Q3 |
| [오너 기기]가 갖춰야 할 도구 | 정의가 없다 | Linux 길의 실행은 Python 3.11 과 3.14, git, gitleaks 8.19 이상, node 22 계열, Chrome(`full`), cargo 와 cc(Rust 시험이 돌거나 `mutcheck` 가 도는 `full`)가 없거나 판이 모자라면 종료 75(`unavailable · infra at tools`)로 끝난다. 판을 읽지 못해도 같다. 3.12 는 받지 않는다. 이 도구들은 `$HOME/.local/bin` 을 앞세운 PATH 에서 찾는다. [빌드 머신](macOS)에서는 이 검사를 하지 않는다 | 다른 도구나 낡은 판으로 낸 초록은 [빌드 머신]의 초록보다 덜 증명한다. 이름만 보면 판이 어긋난 기기가 75 가 아니라 1 로 끝나 코드 탓처럼 보인다. [빌드 머신]의 길은 §4.3 의 넷 말고는 그대로여야 한다 | 753 · 754 · 772, Q4 |
| `rcm-ci.sh` 의 종료 코드 75 | 정의가 없다. 모든 단계가 1 로 끝난다 | 75 는 넷이다: 도구 검사(Linux 길), `--preflight` 가 도구를 못 찾을 때, 상태만 올리는 실행(`mutcheck=only`)이 상태를 못 올릴 때(토큰을 읽지 못함, `RCM_TRIAL=1` 아님), 런처가 설치된 스크립트를 못 찾을 때. 첫째는 [빌드 머신]에서 돌지 않는다. 둘째는 사람이 `--preflight` 로 부를 때만 나온다. 셋째와 넷째는 [빌드 머신]에서도 나올 수 있다(토큰을 못 읽을 때 · 스크립트가 없을 때) | 없는 도구가 코드의 실패처럼 보이면 안 된다. 상태만 올리는 실행이 아무것도 올리지 않고 초록으로 끝나도 안 된다 | 753 · 754 · 756 · 759 |
| `tools/ci_plan.py --anonymous` | 정의가 없다 | 토큰이 없는 기기도 공개 상태를 읽는다 | 이것이 없으면 문서만 바뀐 PR 도 느린 기기에서 모든 단계를 돈다 | 757, Q5 |
| `CONTRIBUTING.md:167-168` 의 `only the Mac's job may post it` | [빌드 머신]의 잡만 `rcm/ci` 를 올린다 | [빌드 머신]의 감시기가 [오너 기기] 잡의 결과를 필수 `rcm/ci` 로 중계할 수 있다 | 오너의 요청이 바로 그것이다 | 752, Q3 |
| `rcm-ci` 가 쓰는 레인(M5r 결정 188, `docs/m5r-workplan.md:571-612`, `:696-705`, `:1175`) | M5r 결정 188(오너 확정 2026-11-20): `pool = "mac2"` 로 두어 「[하류 프로젝트]의 레인 둘을 건드리지 않는다. 이 표에서 가장 큰 장치다」 | 1단계는 188 을 그대로 둔다. 2단계(`placement = "any-capable"`)는 `@local`(하류 게이트 잡이 쓰는 레인)도 `rcm-ci` 를 집을 수 있게 하므로 **188 의 그 장치를 뒤집는다**. 같은 컴퓨터에서 `rcm-ci` 는 하나(`host` 범위)이고 그동안 게이트 잡이 `@local` 의 레인 하나를 못 쓸 수 있다. 188 의 보장을 지키려면 Q9 의 b(서버 전체 `local_accept_any = false`)다 | 프리셋 단위로 `@local` 만 빼는 길이 없다(F27). 오늘도 `rcm-ci` 559개 가운데 96개가 `@local` 에서 돌았으므로(F3) 188 이 지금 지켜지고 있는지부터 읽어야 한다(E13) | 766, Q9 |

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 레포) | PR1~PR3(§5): `scripts/ci/rcm-ci.sh` 가 Linux 에서 틀린 초록 없이 돌게 하고, `tools/ci_plan.py` 가 토큰 없이 공개 상태를 읽게 하고, 예시 프리셋 · 설치 절차 · 문서를 둔다. 감시기 · 알림 훅 · `.rcm/ci.toml` · 서버는 안 바뀐다 |
| 오너 | 두 기기에 새 `rcm-ci.sh` 를 설치하고(§4.5 의 명령), [오너 기기]에 Python 3.11 · 3.14, 판을 고정한 node 22 · gitleaks 와 cargo 를 루트 없이 깔고, 고정한 판의 Chrome 을 깔고(§4.5.3 의 순서. 이미 있는 도구는 건너뛰고 `~/.local/bin` 에 이미 있던 항목은 `.pre-m16` 으로 옮겨 둔다) `worker.toml` 에 `[[repos]]` 를 확인하고(고치기 전에 사본을 만든다), 예시 프리셋을 운영 설정에 적용해 `rcm reload`, 2단계를 켜는 일. 멈춤 규칙(S7w)이 말하면 운영 프리셋에서 2단계 키를 지우고 `rcm reload` 하는 일(Q10 의 a. 운영 설정은 세션이 고치지 않는다). [오너 기기]에 닿을 수 있으면 `worker.toml` 에 `accept_any = false` 를 적고 워커를 다시 시작해도 된다 |
| 메인 세션 | 운영 읽기(E1~E14, E16, 읽기 전용. E12 의 기준선은 로그가 지워지기 전에 S0 에서, E14 는 S6b 의 (5) 와 S7w 에서, E16 은 PR3 를 push 하기 전에 읽는다. E15 는 4판에서 없어졌다. Q10 의 c 를 고르면 E17), 설치 직후 [빌드 머신]의 첫 잡을 보는 문 G1 · G2, 증명 열 번을 [오너 기기]에서 돌리고 결과를 견주는 일, 2단계 직전의 문 S6b 와 2단계 뒤의 문 S7w, 첫 한 주의 매 영업일 읽기(Q10 의 a. b 면 그 뒤에도), 결정 페이지, 머지 |
| 하류 프로젝트 | 없다. 그쪽 레포 · 게이트 · 프리셋은 건드리지 않는다 |

## 3. 실측과 코드 제약

이 판에서 명세를 쓴 쪽(plan-lead)은 운영을 읽지 않았다. 운영 수치는 메인 세션이 2026-12-20 에 읽기 전용으로 읽어 넘긴 것뿐이다. 대부분 in 파일에서 왔고 F37 은 메인 세션이 따로 넘겼다. 나머지 운영 값은 `—` 로 두고 무엇이 그 값을 재는지 E 번호(§11.1)로 적었다. `rcm-ci.sh` 가 Linux 에서 도는지는 읽어서 확인했고 실행하지는 않았다. 첫 실제 증명은 LC20 이다. 오른쪽 칸은 그 사실이 설계에 미치는 것이다. 본문은 「F4」처럼 번호로 가리킨다.

### 운영에서 읽은 것(2026-12-20)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F1 | 운영의 `rcm machines --json` 에서 [오너 기기]는 원격 워커이고 풀 `linux`, 레인 1, 살아 있음이다. Ubuntu 24.04, x86_64, 컨테이너 안, 루트 아님이고 `apt-get` 이 있다. Python 3.12.3 이고 파이썬 워커다(Rust 워커가 아니다). 프리셋 판정은 `linux-checks` 가 eligible(그래서 PATH 에 `cargo` 가 있다), `rcm-ci` 가 `other_pool`, 게이트 계열이 `tool_missing`(`fvm`), demo 가 `script_missing` 이다 | `other_pool` 은 프리셋이 `any-capable` 이 아니고 워커의 풀이 프리셋의 `pool` 에도 `pools` 에도 없을 때만 나온다(`docs/configuration.md:2497-2502`). 그러니 오늘의 `rcm-ci` 는 풀이 `mac2` 인 보통 풀 프리셋이다. 프리셋이 그렇다고 말하기 전에는 [오너 기기]가 `rcm-ci` 를 하나도 집지 않는다(결정 749) |
| F2 | [빌드 머신]에는 `@local`(풀 default, 레인 2)과 `mac2-worker`(풀 mac2, Rust 워커)가 있고 둘은 물리적으로 한 Mac 이다(`host_key` 가 같다). `rcm check` 는 `rcm-ci (ok · pool mac2)` 라고 답한다 | `rcm-ci` 의 자리는 풀 `mac2` 다. `@local` 레인은 하류 프로젝트의 게이트 잡 몫이다(M5r 의 결정 188, `docs/m5r-workplan.md:571-612`) |
| F3 | 2026-11-20 부터 `rcm-ci` 잡은 559개였다. 463개가 `mac2-worker` 에서, 96개가 `@local` 에서 돌았다. 중앙값은 12.8분, p90 은 43.9분이고 114개가 실패했다. 하류 프로젝트의 게이트 잡은 같은 Mac 에서 전체 잡 시간의 67% 를 쓴다(2754번, 중앙값 13.3분). 96개가 `@local`(워커 이름 없음)에서 돈 시기는 `—` 다. `pool = "mac2"`(결정 188)가 그 기간 내내 있었다면 `@local` 은 풀 `mac2` 프리셋을 이미 집은 것이고, 그 전이었다면 188 은 적용 뒤로는 지켜진 것이다 | 목표가 실제로 있다. `rcm-ci` 를 함께 쓰는 CPU 에서 떼어 내는 일이다. 559개를 계획(reuse · docs · full)별로 나눈 비율은 `—` 다. 계획을 세우지 못하는 기기가 얼마나 손해를 보는지가 이 값에 달렸다(E4, 결정 757). E13 이 96개의 `created_at` 범위를 읽어 가른다. 2단계가 `@local` 노출을 새로 만드는지, 이미 있는 것을 키우는지가 이 값에 달렸다 |
| F37 | 메인 세션이 2026-12-20 에 운영 DB 를 읽기 전용으로 읽어 11월~12월을 쟀다. 하류 프로젝트의 게이트 잡 가운데 성공한 705번에서 104번이 `rcm-ci` 잡과 시간이 겹쳤다. 게이트 잡의 중앙값은 혼자 돌 때 9.8분, `rcm-ci` 하고만 겹칠 때 19.3분, 다른 게이트 잡과 `rcm-ci` 둘 다와 겹칠 때 23.0분이었다. `rcm-ci` 자신은 거의 느려지지 않았다(15.2분 → 16.3분). 되찾을 수 있는 시간은 많아야 14.7시간이다. 벽시계 시간만 쟀고 CPU 초는 기록되지 않았으므로 이 숫자는 상관을 보일 뿐 인과를 보이지 않는다 | `rcm-ci` 를 [빌드 머신]에서 옮기는 일이 중요한 까닭이 이 숫자다. 겹칠 때 느려지는 쪽은 게이트 잡이다. 잡마다 CPU 시간을 재면 이 설명을 확인할 수 있다. 지금은 재지 않는다(`—`) |
| F4 | [오너 기기]에서 돈 잡은 `linux-checks` 그 잡 하나뿐이다. 약 7.7분 만에 실패했다(`test (exit 1) · not run: web mutcheck smoke secrets`). `scripts/ci/linux_checks.sh:83-88` 의 주석은 워커 서비스의 umask 가 0002 라서 시험 일곱이 실패했다고 적었다. 같은 주석은 스크립트의 `umask 022` 가 고치는 법이라고 적었다 | 이 기기는 초록을 한 번도 내지 않았다. `rcm-ci.sh` 에는 `umask` 가 없다(grep 0건). PR1 이 더한다(결정 755). 증명 실행(결정 760)은 건너뛸 수 없다 |
| F5 | PR #353(Linux 에서 못 잡던 변이 11개)은 2026-12-03 부터 열려 있고 head 는 `150a63dd5b80a5db7a553633f86cdef20e1feafa` 다. PR #354(네이티브 Windows 워커)도 열려 있다. 기준 커밋의 `scripts/mutcheck.py` 에는 `--portable` 깃발이 없고(`grep -n portable scripts/mutcheck.py` 0건) `examples/preset/rcm-ci-mutants.toml` 도 없다 | M7 의 PR6 은 지어지지 않았고 M16 은 그것에 기대지 않는다. #353 이 머지되기 전에는 Linux 의 `mutcheck` 가 [빌드 머신]에서는 죽는 변이를 살려 둘 수 있다. 코드 탓이 아닌 빨강이다. 증명의 `-f plan=full` 은 `mutcheck` 를 끄지 않는다(기본값이 `changed`: `scripts/ci/rcm-ci.sh:36`). 그래서 증명 열 개 가운데 그 변이들의 대상 파일을 건드린 커밋이 있으면 #353 전에는 [오너 기기]에서만 빨갛고 개수를 처음부터 다시 세게 된다. 결정 761 이 #353 을 2단계의 시작 조건으로 두고, 이 판은 S6(머지)를 S5(증명)보다 앞에 둔다(R3A5). 코드 PR 의 시작 조건은 아니다 |
| F6 | `CONTRIBUTING.md:16` 은 「The required check is the commit status `rcm/ci`, posted by the build machine's rcm job `rcm-ci`」, `:162` 는 「The required check runs on a Mac」, `:167-168` 은 「…`rcm/ci`, the Mac's, and only the Mac's job may post it」이라고 적었다. `CLAUDE.md:9` 와 `:47` 은 「[빌드 머신] rcm 잡 `rcm-ci`」라고 적었다. `AGENTS.md:60-61` 은 「the build machine's rcm job `rcm-ci` posts」라고 적었고 「Mac」이라는 말은 없다 | M16 이 바꾸는 문장은 `CONTRIBUTING.md` 세 곳과 `CLAUDE.md` 두 곳이다. `AGENTS.md:60-61` 은 Mac 이라는 말 때문이 아니라 「그 잡이 올린다」가 [오너 기기]에서 돈 잡의 중계 글에는 맞지 않게 되기 때문에 한 문장을 고친다(상태는 여전히 [빌드 머신]이 올리지만 잡이 아니라 감시기가 올릴 수 있다). (격리 반박 A7) |
| F7 | 설치된 `rcm-ci.sh` 는 오너의 사본이다. 설치 명령은 `CONTRIBUTING.md:131-140` 이다(`D=~/.config/rcm/scripts … mv -f "$D/rcm-ci.sh.new" "$D/rcm-ci.sh"`). `~` 로 적혀 있어서 [오너 기기]에서도 그대로 돈다. 세션은 `~/.config/rcm` 을 고치지 않는다(in 파일) | 결정 759 |
| F8 | 운영 `rcm-ci` 프리셋의 글(argv, env, requires, pool, pools, placement, timeout, concurrency, 알림 규칙)은 `—` 다. `docs/m5r-workplan.md:571-612` 에 2026-11-20 의 모습이 있다. `pool = "mac2"`, `requires = ["/usr/bin/nice","git","node","gitleaks"]` 이고 `[presets.env]` 의 `RCM_CI_PYTHON` 과 `RCM_CHROME` 이 macOS 경로였다. 그 뒤의 변경은 레포에 없다 | E1 이 잰다. 예시 프리셋(§4.5)은 PR3 전에 E1 과 맞춰 본다 |

### 스크립트 `scripts/ci/rcm-ci.sh`(기준 커밋)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F9 | `:41-42` 의 기본값은 `PY="${RCM_CI_PYTHON:-/opt/homebrew/bin/python3.11}"` 과 `SMOKE_PY="${RCM_CI_SMOKE_PYTHON:-/opt/homebrew/bin/python3.14}"` 다. `tests/test_rcm_ci_script.py:1165-1170` 이 그 두 문자열을 글자 그대로 잠근다 | 기본값은 글자 그대로 둔다. PATH 에서 찾는 길(`python3.11`, `python3.14`)은 그 뒤에 더하고 사람이 변수를 주지 않았을 때만 쓴다(결정 753) |
| F10 | `scripts/ci/rcm-ci.sh:49-57` 은 `$HOME/.cargo/bin/cargo` 가 있으면 PATH 맨 앞에 두고(주석: rustup 은 `~/.cargo` 에 있고 셸 설정을 안 건드렸으므로 스크립트가 붙인다) `RCM_REQUIRE_RUST=1` 은 늘 켠다. cargo 가 없는 Mac 에서 Rust 가 도는 판은 오늘 수집 오류(종료 1)다. `tests/test_rcm_ci_script.py:1151-1162` 이 이 길을 잠근다(`cargo=False` 는 `RCM_REQUIRE_RUST` 가 1 로 남는 것을 본다) | 새 cargo 검사가 Mac 길에 들어가면 Mac 의 1 이 75 가 되고 그 시험이 깨진다(A1 의 (c)). 그래서 cargo 검사는 Linux 길에만 건다. cargo 가 [빌드 머신]의 PATH 에 없다는 것(스크립트가 따로 붙이는 까닭)이 `requires` 에 cargo 를 못 넣는 까닭이기도 하다(F41) |
| F11 | `:109` 의 `token()` 은 `gh auth token --user monocsp` 로 토큰을 읽는다. `:111-120` 의 `post()` 는 토큰이 없거나 `RCM_TRIAL=1` 이면 `rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다` 를 찍고 0 을 돌려준다. 아무것도 올리지 않고 종료 코드도 건드리지 않는다 | 토큰이 없는 [오너 기기]에서 스크립트는 이미 조용하다(결정 751). 그런데 `:460-464` 를 보면 `mutcheck=only` 실행은 이때 아무것도 올리지 않고 0 으로 끝난다(결정 756) |
| F12 | `:122-123` 의 `fail()` 은 어느 단계에서든 `failure` 를 올리고 1 로 끝난다. 75 로 끝나는 단계는 없다. 「75 = 이 머신이 못 돌렸다」는 약속은 `scripts/ci/linux_checks.sh:6-9`, `CONTRIBUTING.md:179-183`, 감시기의 표(`templates/rcm_ci_config.py:313-314`)에만 있다 | [오너 기기]에 도구 하나가 없어도 `failure` 로 보인다. 코드 탓처럼 보이는 틀린 빨강이다. 결정 753 · 754 |
| F13 | `:169-190` 의 `ask_plan` 은 토큰이 있어야 한다. `tok=$(token)` 이 실패하면 계획은 `full` 이고 이유는 「monocsp 의 gh 토큰을 못 읽어 어느 조상이 초록인지 물을 수 없다」다. `:363-370` 의 `rust_clock` 도 토큰이 있어야 하고 없으면 Rust 시험이 돈다 | 토큰이 없는 기기는 늘 모든 단계를 돈다. 안전하지만 느리다. 결정 757 |
| F14 | `:440-443` 에서 `post pending` 다음에 `venv` 와 `deps` 가 돈다. 계획이 무엇이든 계획을 묻기 전이다. 그래서 `reuse` 실행에도 Python 과 `pip` 가 있어야 한다. `:472` 는 pytest-xdist 를 `-n 6` 으로 돌리고 `:495-496` 은 smoke 를 `$SMOKE_PY` 로 돈다. 스크립트에는 `umask` 도 Linux 전용 코드도 없다. `date`, `mktemp -d /tmp/rcmci.XXXXXX`, `pgrep -P`, `cmp`, `tr` 은 Linux 에서도 같게 돈다(읽어서 확인했고 Linux 에서 돌리지는 않았다) | 스크립트는 거의 그대로 Linux 에서 돈다. 빈 곳은 인터프리터, umask, 종료 75 경우, Chrome, 토큰이다 |
| F15 | `scripts/ci/linux_checks.sh`(206줄)에는 격리, 75 약속, 도구 확인(`need`, `:50`, 확인 `:121-137`)이 이미 있다. 그러나 `mutcheck` 를 전부 돌리고(`:162`, `run_mutcheck`), 계획도 흔들리는 시험의 재실행도 없으며 아무것도 올리지 않는다 | `rcm/ci` 의 바탕으로는 쓰지 않는다(결정 753). 오너가 2026-12-10 에 없앤 전체 mutcheck 비용이 돌아오기 때문이다(`CONTRIBUTING.md:95-101`) |
| F16 | 브라우저 시험이 Chrome 을 찾는 길은 `tests/test_web_browser.py:69-86` 의 `find_chrome` 이다: `RCM_CHROME`(설정했으면 **그 값만** 본다) → macOS 번들 `CHROME_PATHS`(`:44`, 한 줄) → PATH 의 `CHROME_NAMES`(`:65`: `google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`). `RCM_CHROME` 이 설정돼 있어야 Chrome 이 필수가 된다(`:90`, `:96-104`). `scripts/mutcheck.py:208`, `:398` 도 같은 약속이다. `scripts/ci/rcm-ci.sh` 는 `RCM_CHROME` 을 읽지도 정하지도 않는다(`grep -n RCM_CHROME scripts/ci/rcm-ci.sh` 0건). 2026-11-20 의 프리셋은 `[presets.env]` 로 macOS 경로를 넣었다(`docs/m5r-workplan.md:571-612`, 오늘 값은 E1) | 스크립트에는 Chrome 의 기본 경로가 없다 — 만들어 넣지 않는다(B3). [빌드 머신]은 오늘처럼 프리셋 env 로 받는다. Linux 길은 시험과 같은 이름 목록에서 찾아 `RCM_CHROME` 을 내보내 브라우저 시험을 필수로 만든다(LC46). 이름 목록이 시험의 것과 같은지는 시험이 잠근다(LC47) |

### 중계와 건너뛰기(감시기 · 계획 도구)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F17 | 감시기는 `rcm run <preset> --source git_ref --ref <branch> --no-wait --by <label>` 로 잡을 낸다(`templates/rcm_ci_watch.py:979-980`). 풀은 적지 않는다 | 잡이 어디서 도는지는 프리셋이 정한다. 두 단계 모두 감시기를 바꿀 필요가 없다(결정 758) |
| F18 | 감시기는 자기가 낸 잡만 따라간다(`state["shas"]`, `:1045-1060`). 끝났는데 결과가 아직 오르지 않은 잡은 `HOOK_GRACE_SECONDS = 120`(`:74`, `:1089-1093`)만큼 기다린 뒤 `cc.terminal_status(...)` 를 올린다(`:1094-1108`, 로그 줄 `hook missed #N, posted it`). 다른 무엇도 상태를 올리지 않은 동안에는 `pending queued · #N` 과 `running · #N` 을 직접 올린다(`:1109-1117`). 한 바퀴는 50초다(`:69`) | 스스로 아무것도 올리지 않는 잡의 결과는 잡이 끝나고 120초에서 170초쯤 사이에 GitHub 에 닿는다. 운영에서 `[[notify]]` 훅(`templates/rcm_ci_status.py`)도 올리는지는 `—` 다(E2) |
| F19 | `templates/rcm_ci_config.py:299-334` 의 `terminal_status` 는 끝 상태를 이렇게 옮긴다. `succeeded` 는 `success` 와 `passed · #N · <요약>`, 종료 75 인 `failed` 는 `error` 와 `unavailable · #N · infra at <단계>`(`:313-314`), 그 밖의 종료로 끝난 `failed` 는 `failure` 와 `failed · #N · <단계 또는 요약>` 이다. `timed_out` 과 `lost` 는 `error` 이고 superseded 로 `cancelled` 된 잡은 `error` 와 `superseded · #N · by #M` 이다. 설명은 140자에서 자른다(`:32`, `describe`) | 토큰이 없는 기기에서는 중계가 이미 상태를 올리는 길의 전부다. M16 은 길을 더하지 않는다(결정 751) |
| F20 | `tools/ci_plan.py:99-108` 은 `rcm job N passed[…]`, `same files as …`, `documents only since …` 꼴의 설명만 초록으로 친다. `full_run_at` 은 `fullmatch` 를 쓴다(`:300-309`). 중계 글 `passed · #N · …` 은 어느 꼴에도 맞지 않는다(`:26-29` 가 그렇게 적었다). `decide` 는 가까운 조상부터 차례로 `look` 을 부르고(`tools/ci_plan.py:330-351`) 중계 초록은 `verdict` 가 「전체 실행의 시각을 말하지 않음」으로 돌려(`:290`) 그 후보를 건너뛴다. 사유는 `asked` 에 쌓여 `파일이 같거나 문서만 다른 조상 가운데 초록이 없다: <sha8> 전체 실행의 시각을 말하지 않음` 으로 계획 줄에 찍힌다(`:349`, 120자까지) | [오너 기기]의 초록은 조상이 되지 않는다. 안전한 쪽이고 시간만 더 든다(결정 752). 중계 초록 하나가 건너뛰기를 막는 것은 **그것이 유일한 후보일 때뿐**이다. 후보가 여럿이면 더 오래된 [빌드 머신] 초록이 쓰인다. 그 비용은 F49 와 E12 가 다룬다 |
| F21 | `tools/ci_plan.py:513-541` 의 `gh_statuses` 는 `gh api` 를 부른다. 실패하면 `Unknown` 이 되고 계획은 `full` 이다(`:602-628`). 상태를 올린 계정(`creator`)은 `monocsp` 여야 한다(`:261-297`) | `gh` 가 없는 기기는 `full` 로 계획한다. 익명으로 읽는 길은 작은 추가이고 올린 계정 확인은 그대로 둔다(결정 757) |
| F22 | `.rcm/ci.toml`(13줄)은 `mode = "rcm"`, `fallback = "none"`, 그리고 `[rcm]` 의 `preset`, `context`, `push`, `creators` 다. 파서는 `[rcm]` 의 모르는 키를 거절한다(`templates/rcm_ci_config.py:98-101`, `:124`). 파일이 잘못되면 감시기는 `skip <sha12> mode=github why=bad_file` 을 남기고 아무것도 올리지 않는다(`:926-934`). `fallback = "none"` 이라 GitHub 가 대신 나서지도 않는다 | 새 키를 하나 더하면, 설치본이 레포보다 옛것인 [빌드 머신]에서 모든 PR 의 `rcm/ci` 가 멈춘다. 결정 758 은 키를 더하지 않는다 |
| F23 | 워커가 없는 잡은 `worker_down` 으로 기다린다. `fallback = "none"` 이면 감시기는 `#N worker_down but no fallback, waiting` 을 한 번 남기고 `queued · #N` 밖에는 아무것도 올리지 않는다(`:1118-1123`) | `rcm-ci` 를 풀 `linux` 에 묶으면 기기가 꺼진 동안 PR 이 끝없이 기다린다. 결정 749 가 그 안을 버린 까닭이다 |

### rcm 의 배치(서버, 설정)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F24 | `placement = "any-capable"` 이면 판정이 `eligible` 인 워커는 어느 풀에 있든 잡을 집을 수 있고 먼저 묻는 레인이 가져간다(`first-free`). `rcm run --pool X` 는 잡 하나를 풀 X 에 묶는다(`docs/configuration.md:2402-2426`). 프리셋의 `pools` 는 세션이 `--pool` 로 고를 수 있는 풀을 더 적는다(`:49`, `:1386`, `config.py:998-1001`) | 1단계는 `pools = ["linux"]`(손으로 낸다), 2단계는 `any-capable` 이다 |
| F25 | `sample = false` 인 프리셋은 시운전 대상이 되지 않는다. 명시한 `any-capable` 은 증명되지 않은 기기에도 그 잡을 준다(`docs/configuration.md:2617-2630`). `rcm-ci` 는 `sample = false` 다(`CONTRIBUTING.md:141-146`) | rcm 은 [오너 기기]가 `rcm-ci` 를 돌릴 수 있는지 스스로 증명하지 않는다. 증명은 손으로 한다(결정 760, LC20). M7 이 쓴 규칙과 같다(`docs/m7-workplan.md:1018`) |
| F26 | `machine_choice = "auto"` 는 중앙값이 있어야 고른다. `rcm-ci` 는 `sample = false` 라서 중앙값에 들지 않으므로 이 규칙은 first-free 를 벗어나지 않는다(`docs/configuration.md:2809-2822`, `:2891-2913`) | `any-capable` 에서는 먼저 묻는 기기가 잡을 가져간다. 빠른 기기를 고르는 규칙은 없다. [빌드 머신]에 미치는 효과는 `—` 이고 2단계 뒤에 본다(E4) |
| F27 | `[server] local_accept_any`(기본 true, `config.py:164`)는 서버 자신의 레인이 `any-capable` 잡을 집게 한다(`docs/configuration.md:2464`). 프리셋 단위로 `@local` 을 빼는 키는 없다: 워커의 `accept_any`(`config.py:567`)는 워커 단위이고 `local_only` 는 반대로 「`@local` 에서만」이다(`docs/configuration.md:2731-2775`). `[server]` 는 다시 시작해야 바뀐다(`docs/operating.md:752-757`) | `rcm-ci` 를 `any-capable` 로 두면 `@local` 레인(하류 게이트 잡의 레인)이 스크립트만 있으면 집을 수 있고 프리셋 쪽에서 막을 방법이 없다. 막는 방법은 서버 전체의 `local_accept_any = false` 뿐이고 다른 `any-capable` 프리셋 모두에 미친다(E5). 그래서 같은 컴퓨터의 동시 실행을 하나로 묶어 상한을 두고(F31, 결정 766) 나머지는 오너에게 묻는다(Q9) |
| F28 | supersede(새 잡이 같은 조건의 옛 잡을 치우는 일)는 프리셋 · 브랜치 · 입력 · 요청자가 같고 같은 풀에서 기다리는 옛 잡을 치운다. `--pool linux` 와 기본 풀은 서로 다른 물음이다(`docs/configuration.md:3095-3114`, 규칙 8) | `any-capable` 잡은 한 풀의 물음이고 손으로 낸 `--pool linux` 실행은 다른 물음이다. LC9(live) 가 본다 |
| F29 | 종료 75 는 프리셋이 `[presets.retry]` 를 선언하지 않으면 보통의 `failed` 다(`docs/configuration.md:3328-3331`) | 예시 프리셋은 그것을 선언하면 안 된다. 재시도가 이어지면 기기의 결함이 가려진다. LC36 |
| F30 | 조용해진 워커의 잡은 `disconnect_grace_seconds`(기본 `max(600, L + 35)`) 동안 `running` 으로 남고 그 뒤 `lost`(`worker_unreachable`, `rcm wait` 종료 3)가 된다(`docs/configuration.md:1991-2005`). 나중에 돌아온 결과는 그것을 바꾸지 않는다 | 결정 750, LC4 |
| F31 | `concurrency_group` 의 범위가 `pool`(기본)이면 같은 풀의 잡만 막는다. `host` 는 같은 물리 컴퓨터, `global` 은 어디서든이다(`docs/configuration.md:2793-2807`; 같은 문서가 서버와 워커가 한 Mac 을 나눠 쓸 때 `host` 가 그 경우를 막는다고 적었다). 운영 모양(`@local` 과 `mac2-worker` 가 한 호스트)을 닫은 시험이 있다: `tests/test_queue_m5n.py:427-478`(큐 계산), `tests/test_store_m5n.py:475-530`(claim). 결정 188 의 프리셋에는 이미 `concurrency_group = "rcm-ci"` 가 있었다(`docs/m5r-workplan.md:584`, `:702`, 범위는 기본 `pool`). 오늘의 운영 값은 `—` 다(E1) | 2단계에서 범위가 `pool` 이면 `@local`(풀 default), `mac2-worker`(풀 mac2), [오너 기기](풀 linux)가 각각 하나씩, 곧 [빌드 머신]에서 둘이 돌 수 있다. `host` 면 [빌드 머신]에서 하나, [오너 기기]에서 하나다. 오늘 운영의 그룹과 범위는 `—` 다(E1). 오늘 그룹이 없다면 예시가 그룹을 더하는 것은 [빌드 머신]의 병렬을 줄이는 변화이고 Q9 가 그 말을 한다. 2단계가 새로 더하는 것은 그룹이 아니라 범위(`host`)와 `placement` 일 수 있다. E1 이 읽는다 |
| F32 | 프리셋 명령의 절대 경로는 `argv[0]` 과, 서버 디스크에 **실제로 있는** 뒤 인자만 검사한다(`core/capability.py:368-390`). `bash -c` 로 넘기는 글은 경로가 아니다. 그래서 `script_missing`(`docs/configuration.md:2475`, `:2525`)은 런처 방식에서 스크립트가 있는지를 보지 못한다 | 판정표의 `ok` 는 스크립트도 도구의 판도 보증하지 않는다(B2). 스크립트와 도구는 `rcm-ci.sh --preflight` 가 본다(결정 768, LC44). 기기의 판정표를 믿는다는 말은 명세 어디에도 쓰지 않는다 |
| F33 | `linux-checks` 를 내는 것은 없고 그 잡은 상태를 올리지 않는다(`CONTRIBUTING.md:163-168`). 예시 파일 `examples/preset/linux-checks.toml` 은 `pool = "linux"` 이고 `requires` 에 `cargo` 와 `/usr/bin/nice` 가 있다(`:30-34`) | [오너 기기]의 PATH 는 이미 그 요구를 채운다. `examples/preset/rcm-ci-linux.toml` 은 같은 짜임을 따른다 |

### 시험 장치

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F34 | `tests/test_rcm_ci_script.py` 는 가짜 `gh`, `git`, 인터프리터, 가짜 `rcm` 으로 실제 스크립트를 돌린다(클래스 `Checkout` `:329`, 단계 표 `DOCS` · `PYTEST`, 로그 읽개 `Result` `:276`). `tests/test_linux_checks_job.py` 는 줄인 PATH 와 가짜 도구로 같은 일을 한다(`BASICS`, `FAKE`, `:30-60`). `tests/test_ci_connect_watch.py` 에는 감시기 시험대(가짜 GitHub, 가짜 `rcm`, 주입한 시계)가 있다. `tests/test_ci_plan.py` 는 `main(statuses=…, now=…)` 를 부른다 | LC 행마다 쓸 장치가 있다. 이 장치로 도는 행에는 Linux 기기가 필요 없다 |
| F35 | `scripts/mutcheck.py` 의 변이는 `Mutant(name, path, old, new, tests)` 이고 파이썬 대상 줄 끝에는 `# mutcheck: <name>` 닻이 붙고 `rcm-ci.sh` 변이에는 닻이 없다(F45)(`:430` 부터, 예 `m15-ci-watch-taken-over-marked-after-failed-cancel`). `scripts/ci/rcm-ci.sh` 에는 이미 변이가 있다(`m7-trial-posts-status`, `m7-dev-fetch-failure-not-full`) | §7.2 |
| F36 | `rcm-ci.sh` 는 `::rcm::summary::…` 를 찍지만 `::rcm::step::` 표지는 찍지 않는다. 그래서 실패한 단계의 이름은 요약 안의 `FAIL at <STEP>` 으로만 상태에 닿는다. `::rcm::fail::<name>` 을 찍으면 서버가 `failed_step` 을 기록하고(`core/progress.py:8`, `:415-421`) 중계는 그것을 `infra at <name>` 으로 보인다 | 새 검사는 `::rcm::fail::tools` 를 찍는다 |

### 2판에서 더한 사실

F38~F46 은 1라운드 격리 반박(§12.1)을 확인하려고 기준 커밋에서 다시 읽고 더한 사실이다. 위의 F6 · F10 · F16 · F27 · F31 · F32 도 2판에서 다시 읽고 고쳤다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F38 | 기존 시험 장치가 새 도구 검사를 받으면 어떻게 되는지(A1): (a) `PYTHON` 대역(`tests/test_rcm_ci_script.py:125-136`)은 `-c` 가 들어간 호출을 진짜 파이썬으로 넘기므로 판 번호를 물으면 시험을 돌리는 호스트의 판이 나온다. (b) `Checkout.run` 의 환경(`:390-396`)은 `RCM_CI_PYTHON` 과 `RCM_CI_SMOKE_PYTHON` 을 대역으로 주고 `RCM_CHROME` 은 없다. (c) `template` 의 `bin`(`:484-489`)은 python3.11 · python3.14 · gh · node · gitleaks 대역뿐이고 cargo 도 Chrome 도 없다. (d) `:1151-1162` 의 `cargo=False` 는 cargo 가 없어도 pytest 까지 가야 통과한다. (e) `:1165-1170` 은 기본 경로 글자를 잠근다. (f) `ci` 는 시험마다 `bin` 을 복사한다(`:496-502`의 `shutil.copytree`) | 새 검사가 이 장치 위에서 모든 실행에 걸리면 (a)(b)(c)(d)가 모두 깨지고 고쳐야 할 장치가 늘어난다. 검사를 `RCM_CI_PYTHON` 이 비어 있는 Linux 실행에만 걸면 (b)에서 모든 기존 시험이 Mac 길이라 한 줄도 안 고쳐도 된다. 새 시험은 `ci.bin` 의 복사본 안에서 `python3.11` · `python3.14` 대역을 덮어쓰고 `uname` · `cargo` · `google-chrome` 대역을 더하고 `ci.env["RCM_CI_PYTHON"] = ""` 을 준다. 대역이 `bin` 안에 있으므로 단계 이름이 같다(`STUB_HEAD` 는 `STUB_BIN` 을 뗀 이름을 적는다) |
| F39 | `post pending` 은 `scripts/ci/rcm-ci.sh:440`(`venv` 바로 앞)이고, `fail()` 은 어느 단계에서든 `failure` 를 올리고 1 로 끝난다(`:122-123`). `post()` 는 토큰이 없으면 아무것도 올리지 않고 0(`:111-120`). 감시기는 가장 새 상태가 `pending` 이 아니면 그 위에 아무것도 올리지 않고(`templates/rcm_ci_watch.py:1084-1088`), 끝난 잡의 상태가 120초 지나도 `pending` 이면 중계한다(`:1089-1108`). 중계는 감시기가 낸 잡에만 있다 | 75 가 `post pending` 뒤에서 나는데 아무것도 닫지 않으면, 토큰이 있는 기기가 손으로 낸 잡은 `pending rcm job N running` 에 영영 머문다(A5). 닫는 쪽은 스크립트다: 토큰이 있으면 `error` 를 올린다(결정 767). 그러면 감시기가 그 위에 덮지 않는다(`:1084`). 토큰이 없으면 아무것도 올리지 않으므로 `pending` 도 남지 않는다 |
| F40 | `examples/preset/linux-checks.toml:32-34` 의 `requires` 에 `git`, `node`, `gitleaks`, `cargo`, `cc` 가 있고 운영의 [오너 기기]에서 `linux-checks` 는 eligible 이었다. 그러나 `requires` 는 **서비스 PATH 에서 이름을 찾는** 확인일 뿐 판 번호를 보지 않고(`core/capability.py:368-390`), 그 잡은 7.7분 만에 `test` 단계에서 실패해 `secrets`(gitleaks) 단계까지 가지 못했다(F4) | 「오너가 깔 것은 Python 3.11 · 3.14 와 Chrome 뿐이다」를 **지운다**. node 22 · cargo · gitleaks 8.19+ 도 설치 순서에 넣는다(판이 맞으면 건너뛴다, §4.5.3). eligible 이었다는 것은 서비스 PATH 에 `node` 라는 **이름**이 있었다는 뜻일 뿐이고 그 판은 `—` 이다(시스템 node 의 판은 E3 가 읽는다). 최종 판정은 `--preflight` 의 한 줄씩이다 |
| F41 | `requires` 는 프리셋 하나에 하나의 목록이고 항목은 도구 이름이거나 절대 경로다(`config.py:771-788`). 기기마다 다른 항목을 줄 수 없다. [빌드 머신]에서는 `python3.11` · `python3.14` 를 절대 경로로 쓰고(`scripts/ci/rcm-ci.sh:41-42`), cargo 는 서비스 PATH 가 아니라 스크립트가 붙이며(F10), Chrome 은 macOS 앱 번들이다(F16) | 어려운 도구를 `requires` 에 넣어 [오너 기기]를 거르려면 같은 이름이 [빌드 머신]의 서비스 PATH 에도 있어야 한다. 없으면 [빌드 머신]이 `tool_missing` 이 되어 풀 job 이 즉시 실패한다(`docs/configuration.md:2423`). 지금은 `—` 이므로(E9) 기본값은 「더하지 않는다」이고, E9 가 두 이름을 [빌드 머신]에도 있다고 보이면 그 이름만 더할 수 있다(결정 770). 나머지는 스크립트의 75 와 `--preflight` 가 막는다(A4) |
| F42 | `rcm reload --dry-run` 은 바뀐 프리셋의 이름과 바뀐 **키**만 보여 준다(`docs/operating.md:774-790`). `rcm check` 의 `--config` 는 데이터 폴더를 찾는 인자이고 `--preset` 은 그 프리셋의 필요만 본다(`rcm check --help`). 후보 설정을 적용하기 전에 `@local` 이 그 잡을 집을 수 있는지 묻는 길은 없다 | 2단계 직전의 문(S6b)이 보는 것은 바뀌는 키와 [오너 기기]의 `--preflight` 이고, `@local` 이 집는지는 적용한 직후 `rcm machines --json` 으로 읽는다. 상한은 호스트 범위가 정한다(F31). 적용 전에 알 수 있다고 쓰지 않는다(A3 · B1) |
| F43 | `rust_clock`(`scripts/ci/rcm-ci.sh:363-370`)은 `token()` 과 `gh api repos/<slug>/commits/<dev>/statuses?per_page=100` 으로 dev 끝의 상태 목록을 읽고, 그 글을 `DEV_CLOCK`(`:351-361`)의 파이썬 조각에 넣어 `ci_plan.verdict` 로 시각을 뽑는다. `tools/ci_plan.py:513-541` 의 `gh_statuses(slug)` 는 `read(sha)` 함수를 돌려주고 실패하면 `Unknown` 을 던진다 | 익명 읽기는 같은 모양의 함수 `public_statuses(slug)` 를 `tools/ci_plan.py` 에 더하고(`grep -rn public_statuses scripts tools src tests docs examples` 0건), `rust_clock` 은 토큰이 없을 때 그 함수를 같은 조각 안에서 부른다(§4.4). 읽기가 실패하면 `rust_clock` 은 1 을 돌려주고 Rust 시험이 돈다 |
| F44 | 시험 파일끼리 가져다 쓰는 일은 이 레포의 관례다: `tests/e2e_leave_support.py:25`(`from test_e2e_worker import …`), `tests/shelfkit.py:29`. `put`, `git`, `Checkout`, `PYTHON`, `STUB_HEAD`, `GH`, `GH_PY`, `PLAN_CALL`, `FULL`, `DOCS`, `REUSE`, `template`, `ci` 는 모두 `tests/test_rcm_ci_script.py` 의 이름이다(`grep -n` 으로 확인) | 새 시험 파일은 이 이름들을 가져다 쓴다. `tests/test_rcm_ci_script.py` 는 어느 PR 도 고치지 않는다 |
| F45 | `scripts/mutcheck.py` 의 감시기 템플릿 변이는 대상 줄에 `# mutcheck: <name>` 닻이 있다(예: `scripts/mutcheck.py:32733` 의 항목과 `templates/rcm_ci_watch.py:1080` 의 닻). `scripts/ci/rcm-ci.sh` 의 변이에는 닻이 없고 `old` · `new` 본문으로 건다(`m7-trial-posts-status`, `scripts/mutcheck.py:24950-24953`; `grep -n 'mutcheck: ' scripts/ci/rcm-ci.sh` 0건) | §7.2 의 `rcm-ci.sh` · `tools/ci_plan.py` 변이는 닻 없이 `old` · `new` 로 건다. 1판의 「변이마다 닻」 문장과 `:32731` 인용을 고친다(B6) |
| F46 | `scripts/ci/linux_checks.sh:109` 는 `RCM_CI_STEPS`, `RCM_CI_PYTHON`, `RCM_CHROME` 만 남기고 `RCM_*` 를 지운다. `CONTRIBUTING.md:174-177` 이 「What the worker needs」를 적는다(Python 3.11.4+, git, node 22, cargo, cc, curl, jq, gitleaks 8.19+) | 새 절의 도구 목록은 같은 기준에서 시작한다. `rcm-ci.sh` 는 `linux_checks.sh` 를 쓰지 않는다(F15) |

### 3판에서 더한 사실

F47~F52 는 2라운드 격리 반박(§12.1 의 2라운드 표)을 확인하려고 기준 커밋에서 다시 읽고 더한 사실이다. 위의 F3 · F20 · F31 은 3판에서 덧붙였고 F40 은 고쳤다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F47 | [빌드 머신](Mac 길)에서 M16 이 바꾸는 것의 전체 목록(R2B1, 4판에서 넷으로 줄었다 R3A3): (1) `uname -s` 를 한 번 부른다(PR1). (2) `--preflight` 인자를 받는다(잡은 인자 없이 돈다). (3) 토큰을 못 읽는 `-f mutcheck=only` 가 오늘의 조용한 0 대신 75 로 끝난다(`scripts/ci/rcm-ci.sh:460-465`, 결정 756). 이 변화를 잠그는 기존 시험은 없다(`tests/test_rcm_ci_script.py:1453-1469` 는 토큰이 있는 실행만 돌린다). (4) 오너가 S4 에서 적용하는 런처 argv 가 설치된 스크립트를 못 찾으면 75 로 끝난다(결정 759). 새 로그 줄은 (3) 에서만 생긴다. `umask 022` 는 3판까지 이 목록의 둘째였으나 Linux 길로 옮겼다(F56, 결정 755) | 「바이트까지 같다」는 말은 거짓이었다. 이 넷이 전부이고 상태 글 · 계획 · 단계 이름 · 종료 1 은 안 바뀐다. 이 목록이 결정 754 · §4.6 · LC6 · LC23 · LC33 · LC37 의 근거다 |
| F48 | 토큰이 없을 때 Mac 길의 오늘 동작(R2A1): `ask_plan` 은 `tok=$(token)` 이 실패하면 계획 도구를 부르지 않고 `REASON="monocsp 의 gh 토큰을 못 읽어 …"` 로 돌아 나간다(`scripts/ci/rcm-ci.sh:183-185`). `rust_clock` 은 `tok=$(token) \|\| return 1`(`:366`). 기존 시험 `test_a_gh_that_cannot_post_does_not_change_the_exit_code` 의 `no-token` · `empty-token` 두 매개변수가 그것을 잠근다: `PLAN_CALL not in result.steps`, `result.steps == FULL`, `result.reads == 0`, `"monocsp" in result.plan_lines[0]`(`tests/test_rcm_ci_script.py:981-1001`; `PLAN_CALL` 은 `:211`; 대역 `gh` 의 호출 기록은 `:47`) | 「토큰이 없을 때 `--anonymous`」를 조건 없이 걸면 이 시험이 깨진다. **조건은 `PORTABLE=1`(Linux 길)이다.** Mac 길은 토큰이 없으면 오늘의 돌아 나감 그대로이고 PR2 는 기존 시험 케이스를 하나도 안 고친다. 새 행 LC53 이 Mac 길의 그 동작을 새 시험 파일에서 다시 잠근다 |
| F49 | 중계 초록의 비용(R2A3 · R2B2): (a) 중계 초록은 조상이 아니다(F20). (b) `push = ["dev"]` 잡이 [오너 기기]로 가면 `dev` 끝의 `rcm/ci` 가 중계 초록이 되고, `rust_clock` 은 그 끝의 상태에서 시각을 읽으므로(`scripts/ci/rcm-ci.sh:363-370`, `DEV_CLOCK` `:351-361`) 읽지 못해 1 이고 Rust 시험이 돈다(결정 757 이전부터 있던 보수적 동작). (c) 한 PR 의 앞 push 가 [오너 기기]에서 돌았으면 그 PR 의 다음 push 는 그 초록을 조상으로 못 쓴다 | 이것이 [빌드 머신]에서 `reuse` · `docs` 로 끝났을 일을 `full` 로 만들 수 있다. 크기는 **측정한 적이 없고 `—` 이다**. 잰다: 성공한 잡의 요약이 계획의 종류를 적는다(`SAME FILES AS` `scripts/ci/rcm-ci.sh:504`, `DOCS ONLY GREEN` `:508`, `ALL GREEN` `:514`; `rcm jobs --json` 의 `summary`, `core/status.py:438`). 잡 행은 `metadata_retention_days`(기본 180일, `config.py:134-135`)만큼 남는다. 사유는 로그의 `== plan` 줄(`:467`)이 적는데 로그는 성공한 잡이 14일, 실패한 잡이 30일 남으므로(`retention_days_success` · `retention_days_failure` 의 기본값 `config.py:112-113`, 운영 값은 `—`) 4주 전의 사유는 이미 없을 수 있다(R3A7). E12 가 켜기 전 4주(기준선)와 켠 뒤 한 주를 센다. 설계는 이것을 막지 않는다(결정 752 의 대가). 줄이는 안은 Q3 의 d |
| F50 | 도구가 사라진 [오너 기기]는 PR 을 모은다(R2A4 · R2B5): 레인이 하나이고(F1) 75 는 몇 초 안에 난다. 레인이 곧 비므로 `first-free`(F26)는 다음 PR 도 그 기기에 준다. 75 는 재시도하지 않는다(`[presets.retry]` 없음 F29; 있어도 같은 풀에 다시 내므로 막지 못한다). `requires` 는 기기마다 다를 수 없다(F41). 워커 쪽의 한 줄 멈춤은 이미 있다: `worker.toml` 의 `accept_any = false` 는 그 워커를 「자기 풀의 잡과 자기에게 온 점검」에만 남긴다(`config.py:567`; `docs/configuration.md:2462-2464`; 워커가 서버에 보고한다 `capabilities.py:292`). `--pool linux` 로 낸 증명 실행은 그대로 집는다. 서버 쪽에도 같은 멈춤이 있다: 프리셋에서 2단계 키(`placement`, `concurrency_group`, `concurrency_scope`)를 지우고 `rcm reload` 하면 1단계로 돌아가 `--pool` 없는 잡은 풀 `mac2` 만 집는다(`docs/configuration.md:2983` 의 「`rcm reload` picks up … the preset keys」, F42) | 잡 쪽의 앞 단계(`--preflight` 를 먼저 돌려 실패하면 레인을 쥐기)는 집어 가는 것을 막지 못하고 PR 만 더 기다리게 한다. 막는 것은 **멈춤 규칙**(결정 771, Q10): 트리거는 3판의 「`failed_step = tools` 의 수」에서 넓어졌다. [오너 기기]에서 돈 `rcm-ci` 잡 가운데 종료 75 인 것 모두, 그리고 `failed` 이고 같은 sha 를 `--pool mac2` 로 다시 내 초록이 나온 것(F53: 판이 어긋나 1 로 끝나는 길). 첫 걸음은 **서버 쪽 되돌림**이다([오너 기기]에 접속하지 않는다). `accept_any = false` 는 [오너 기기]에 닿을 수 있을 때의 둘째 걸음이다. `accept_any` 가 워커 설정을 다시 읽어 바뀌는 시점(다시 시작해야 하는지)은 `—` 이고 LC57 이 e2e 로 보인다 |
| F51 | [오너 기기]의 `host_key`(R2B7): 원격 워커가 보낸 `host_key` 는 `[A-Za-z0-9:._-]{1,80}` 꼴이면 그대로 쓰이고 아니면 `worker:<이름>` 으로 바뀐다(`capabilities.py:80`, `:289-291`). 그래서 [오너 기기]의 값은 NULL 이 아니다. claim 의 그룹 확인은 **쓰려는 잡의 `host_key` 가 NULL 이거나 도는 잡의 `host_key` 가 NULL 이면 막는다**(`store.py:4395`: `(? IS NULL OR b.host_key IS NULL OR b.host_key = ?)`). 같은 컴퓨터 판단은 `host_key` 일치뿐이다 | [오너 기기]의 `host_key` 가 [빌드 머신]과 다르면 두 기기가 같은 그룹 `rcm-ci` 를 동시에 돌 수 있다(오프로드의 본질). 같거나 NULL 인 오래된 행이 끼면 [오너 기기]는 한 번도 동시에 못 돈다(안전하지만 덜어 주지 못한다). 지금 값은 `—` 이다(E14). LC18 이 한 컴퓨터에 하나를, LC56 이 [오너 기기]가 [빌드 머신]과 **함께** 돌았음을 본다 |
| F52 | 설치 순서가 건드리는 것들(R2B3): `curl … astral.sh/uv/install.sh \| sh` 는 기본으로 셸 프로필(`~/.profile`, `~/.bashrc` 등)에 PATH 줄을 더하고 설치 폴더에 `env` 를 쓴다(이 순서는 `UV_INSTALL_DIR` 로 그 폴더를 `~/.local/share/uv/bin` 으로 옮긴다, F55)(환경 변수 `UV_NO_MODIFY_PATH=1` 이 그것을 막는다고 알려져 있으나 **이 명세는 실행해 보지 못했다**). uv 는 `~/.cache/uv`, 받은 파이썬은 `~/.local/share/uv`, npm 은 `~/.npm` 에 캐시를 둔다. rustup 은 `~/.cargo` 와 `~/.rustup` 에 깔고 `--no-modify-path` 로 셸 설정을 안 건드린다. `scripts/ci/rcm-ci.sh:53-56` 은 `$HOME/.cargo/bin/cargo` 가 있으면 PATH 맨 앞에 붙인다(3판의 `:49-52` 인용은 주석 줄이었다). 2판의 Chrome 줄 `chrome@stable` 은 움직이는 이름이었고 3판의 node(`latest-v22.x`)와 gitleaks(`releases/latest`)의 주소도 움직이는 이름이다 | 되돌림 목록(§4.5.4)이 이것들을 다 적어야 한다. Chrome · node · gitleaks 는 정확한 판 하나를 문서에 글자로 적는다(E16 이 쓴다) — 두 기기와 시간이 지나도 같은 판이어야 초록이 같은 뜻이다(F54 · 결정 772) |

### 4판에서 더한 사실

F53~F57 은 3라운드 격리 반박을 확인하려고 기준 커밋에서 다시 읽고 더한 사실이다. 위의 F5 · F40 · F47 · F49 · F50 · F52 는 4판에서 고쳤다.

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F53 | 도구가 있는데 판이 어긋난 [오너 기기]는 75 가 아니라 1 로 끝난다(R3B1). `fail()` 은 1 로 끝난다(`scripts/ci/rcm-ci.sh:122-123`). node 는 `:488` 의 `step node`, gitleaks 는 `:498` 의 `step secrets`(`gitleaks git . --no-banner --redact`)에서 쓰이고 둘 다 도구 검사 뒤다. `CONTRIBUTING.md:174-177` 이 node 22, cc, gitleaks 8.19 이상(그보다 옛것에는 `gitleaks git` 이 없다)을 요구한다. 3판의 검사는 이름만 보았다. [오너 기기]의 유일한 지난 잡은 `test` 에서 죽어 `secrets` 까지 못 갔으므로 그 gitleaks 의 판은 한 번도 쓰이지 않았다(F4). cc 가 없으면 cargo 가 링크하지 못해 Rust 시험이 1 로 끝난다(F40 의 `requires` 는 cc 의 이름만 본다) | 검사가 판까지 본다: node 22 계열, gitleaks 8.19 이상, cargo 가 필요한 판에서는 cc 도(결정 772). 판이 어긋나거나 읽을 수 없으면 1 이 아니라 75 와 `infra at tools` 라서 멈춤 규칙의 75 갈래가 본다. `--preflight` 도 같은 함수를 쓴다. 그래도 75 로 안 잡히는 어긋남(예: 뜨지 않는 Chrome 의 시험 실패)은 남는다. 그것은 멈춤 규칙의 둘째 갈래(같은 sha 가 [빌드 머신]에서는 초록)가 본다(F50, Q10). gitleaks 의 `version` 출력 꼴은 이 명세가 실행해 보지 못했다. E16 이 고정한 판으로 읽어 §4.3 에 한 줄로 적는다 |
| F54 | PATH 에서 시스템 도구가 설치한 도구를 가릴 수 있다(R3B2). 3판의 Linux 길은 `$HOME/.local/bin` 을 PATH **끝에** 붙였고, 3번 설치 단계는 `node` 가 22 가 아닐 때만 `~/.local/bin` 에 22 를 깐다. 그런데 [오너 기기]의 서비스 PATH 에는 이미 `node` 라는 이름이 있다(F40: `linux-checks` eligible). 그 시스템 node 의 판은 `—` 이다(E3). Ubuntu 24.04 의 `nodejs` 패키지가 18 계열이라고 알려져 있으나 이 명세는 확인하지 못했다. 같은 레포에 사용자 영역 폴더를 PATH **앞에** 붙인 선례가 있다: `scripts/ci/rcm-ci.sh:53-56` 의 `$HOME/.cargo/bin` | `$HOME/.local/bin` 을 PATH 맨 앞에 둔다(결정 772). 대가: 오너가 `~/.local/bin` 에 둔 다른 실행 파일도 시스템의 같은 이름보다 앞선다. `--preflight` 가 도구마다 찾은 경로를 찍는다. 이 순서가 깐 이름은 일곱뿐이다(F55). LC60 이 순서를, 변이 `m16-ci-local-bin-appended-last` 가 그것을 잠근다. 설치도 node 와 gitleaks 를 판 하나로 고정한다(Chrome 처럼) |
| F55 | 설치 순서가 `~/.local/bin` 에 쓰는 이름: `python3.11`, `python3.14`(`ln -sf`), `node`, `npm`, `npx`(`ln -sf`), `gitleaks`(`tar -x`), `google-chrome`(`printf >`). uv 설치 스크립트는 기본으로 같은 폴더에 `uv`, `uvx`, `env` 를 더 쓴다. Linux 길이 그 폴더를 PATH 맨 앞에 두므로 `scripts/ci/rcm-ci.sh:457` 의 맨 `env`(`step mutcheck env -u RCM_SKIP_RUST …`)가 그 `env` 로 풀릴 수 있다(RF1). 3판의 순서는 어느 것도 미리 있는지 보지 않고 덮어썼고, 3판의 되돌림 2(a)는 그 이름을 지웠다. 오너가 같은 이름의 파일을 이미 갖고 있었다면 오너 자신의 파일이 사라진다(R3B3). 3판의 되돌림 2(d)는 「5 번에서 더한 `[[repos]]`」라고 적었으나 `[[repos]]` 는 7번 단계다 | 순서가 쓰기 전에 `save` 로 옛 항목을 `<이름>.pre-m16` 으로 옮기고(이 순서가 만든 것이면 건너뛴다) 되돌림이 그것을 원래 이름으로 되돌린다. uv · rustup 은 이 순서가 깔았을 때만 표지 파일을 남기고 되돌림은 표지가 있을 때만 지운다. `worker.toml` 은 고치기 전에 `.bak-` 사본을 만든다. 번호는 7번으로 고친다. uv 는 2번이 `UV_INSTALL_DIR="$HOME/.local/share/uv/bin"` 으로 `~/.local/bin` 밖에 깔고 그 전체 경로로 부른다. 그래서 `~/.local/bin` 에는 이 순서가 까는 일곱 이름만 있다(F54). 그래도 그 폴더에 다른 `env` 가 있으면 도구 검사가 75 로 멈춘다(LC64) |
| F56 | `umask 022` 를 Mac 길에도 걸면 서비스의 umask 가 022 보다 엄격할 때(예: 077) 새 파일이 더 열린다. 지금 값은 읽은 적이 없다(3판의 E15). `scripts/ci/linux_checks.sh:86-88` 의 `umask 022` 는 Linux 워커 서비스의 0002 를 고치려는 것이다(F4). Mac 길의 자식은 서비스의 umask 를 그대로 물려받는다 | `umask 022` 는 Linux 길에서만 건다(결정 755). Mac 길은 오늘과 같다. E15 는 읽을 것이 없어져 지운다. Mac 길에서 바뀌는 것은 넷이다(F47) |
| F57 | 이 레포의 코드에는 실패가 이어진 워커를 스스로 빼는 장치가 없다. 찾은 것: `admission_cooldown_seconds`(`config.py:106`)는 CPU 게이트 뒤의 쉬는 시간이지 실패를 세지 않는다. 자동으로 워커마다 거는 문은 점검 장치 하나다(`docs/configuration.md:2666-2712`): 프리셋의 `checks = [...]` 가 이름 붙인 점검 프리셋이 그 워커에서 **현재 지문으로** 통과해야 그 워커가 프리셋을 집고(`:2666-2692`), 점검은 `[[probes]]` 가 만드는 지문이 바뀔 때 rcm 이 스스로 한 번 다시 건다(워커·점검·지문마다 한 번, 하루 세 번까지 `:2695-2701`). 프로브가 없으면 지문이 늘 같아서 도구가 바뀐 것을 알 수 없다(`:2385`). `checks` 는 풀 프리셋에도 걸리므로(`:2692`) [빌드 머신]의 레인도 점검이 통과해야 `rcm-ci` 를 집는다. 프로브는 워커의 **서비스 환경**(잡과 같은 PATH 규칙)에서 돈다(`:2366`; `hostsample.py:234`) | 이 장치가 사람이 읽지 않는 유일한 자동 멈춤이다. 그러나 (1) 점검이 `lost` 이면 그 레인의 `rcm-ci` 가 `check failed` 로 기다린다(`:2708-2712`, 복구는 사람이 하는 `rcm recheck`)는 [빌드 머신]에 새 멈춤 길을 내고 (2) 프로브가 서비스 PATH 로 돌아 스크립트가 쓰는 `$HOME/.local/bin` 의 node 와 다른 것을 볼 수 있으며 (3) 새 프리셋 · 프로브 · 점검 시험이 M16 의 시험 범위 밖이다. 그래서 Q10 의 c 로 두고 기본으로 하지 않는다. 운영에 프로브와 `checks` 가 이미 있는지는 `—` 이다(E17) |

## 4. 설계

### 4.1 어디로 보내나 · 꺼졌을 때(결정 749 · 750 · 766, Q1 · Q2 · Q9)

1단계는 오너가 적용한다. 운영 `rcm-ci` 에 `pools = ["linux"]` 와 §4.5 의 런처 argv 를 더한다. 그 줄을 지우고 `rcm reload` 하면 되돌아간다. PR 에는 바뀌는 것이 없다. 감시기가 내는 잡에는 `--pool` 이 없어서 그 잡은 `mac2` 에서 돈다. 1단계는 실제 PR 의 부담을 옮기지 않는다. [오너 기기]로 가는 것은 사람이 `--pool linux` 로 낸 증명 실행뿐이다. [오너 기기]에서 돌리려면 사람이 `rcm run rcm-ci --pool linux --source git_ref --ref <sha>` 를 낸다. 토큰이 없으니 상태는 올라가지 않는다. 증거는 잡의 끝 상태와 로그다(LC20).

2단계는 결정 760 의 증명과 #353(결정 761)이 끝나고 2단계 직전의 확인인 문 S6b(§4.5.6)를 지난 뒤에 켠다. 프리셋에 `placement = "any-capable"`, `concurrency_group = "rcm-ci"`, `concurrency_scope = "host"` 를 둔다(결정 766). 그러면 rcm 은 `mac2-worker`, [오너 기기], `@local` 가운데 먼저 묻는 eligible 레인에 잡을 준다(`first-free`, F26). 같은 컴퓨터에서 `rcm-ci` 는 한 번에 하나만 돌므로 `@local` 이 잡을 집어도 `mac2-worker` 의 잡과 합쳐 하나다. 그래서 [빌드 머신]에서 동시에 도는 `rcm-ci` 는 오늘의 풀 `mac2` 한 줄을 넘지 않는다. 이 비교는 오늘의 그룹과 범위가 같다는 전제에 선다(E1). 이 약속은 동시 실행의 수에 대한 것뿐이다. `@local` 이 잡을 집으면 그동안 하류 게이트 잡이 `@local` 의 레인 하나를 쓰지 못할 수 있다. 이것은 결정 188 의 장치를 뒤집는 일이다(Q9). 감시기는 그대로이고 어느 기기에서 돌았든 그 잡의 결과를 중계한다.

이 배치는 [오너 기기]가 일을 가져가는 것까지 보장하지 않는다. 먼저 묻는 레인이 잡을 가져가므로 [빌드 머신]이 놀고 있으면 [빌드 머신]이 집을 수 있다(F26). 약속은 [빌드 머신]에서 동시에 도는 `rcm-ci` 의 수가 늘지 않는다는 데까지다(결정 766). 얼마나 덜어 주는지는 2단계를 켠 뒤 한 주 동안 `rcm jobs --json` 에서 `rcm-ci` 잡을 워커별로 세어 잰다. 지금 값은 `—` 다(LC18, E4). 더 덜어야 한다면 빠른 기기를 고르는 규칙이 있어야 한다. 그런데 `rcm-ci` 는 `sample = false` 라서 그 규칙이 보는 중앙값에 들지 않는다(F26). 그 일은 M16 밖이다.

프리셋 쪽에서 `@local` 만 빼는 길은 없다(F27). 188 의 보장을 지키는 길은 서버 전체의 `local_accept_any = false` 하나다. 그 키는 다른 `any-capable` 프리셋 모두에 걸리고 서버를 다시 시작해야 바뀐다(Q9 의 b). Q9 의 a 는 188 을 2단계에서 뒤집는 것이라 오너가 직접 답해야 했다. 오너는 2026-12-20 에 a 를 골랐다(「a: 막지 않음」). 2단계를 켠 직후 `rcm machines --json` 으로 `@local` 의 `rcm-ci` 판정을 읽는다. 한 주 뒤에는 `@local` 이 집은 `rcm-ci` 잡, 곧 워커 이름이 없는 잡의 개수를 오너에게 보인다(E5, E13). 많으면 오너가 Q9 의 b 를 고른다.

제출할 때 [오너 기기]가 꺼져 있으면 잡은 그 기기를 기다리지 않고 `mac2-worker` 가 집는다(LC17). 도는 도중에 죽으면 `disconnect_grace_seconds` 뒤에 잡이 `lost` 가 되고 상태는 `error · unavailable · #N · lost` 다(LC4). 되살리려면 새로 push 하거나 `rcm run rcm-ci --pool mac2 --source git_ref --ref <branch>` 를 낸다. 이 방법은 `CONTRIBUTING.md` 에 적는다. M16 에서는 잃은 잡을 자동으로 다시 내지 않는다.

버린 안과 까닭은 아래와 같다.

- (b) 기기가 살아 있는 동안 감시기가 `--pool linux` 로 고정한다. `.rcm/ci.toml` 에 새 키가 필요한데 옛 설치본은 그 키를 거절해 모든 PR 을 막는다(F22). 감시기를 다시 설치해야 하고 기기가 살아 있는지 보는 시험도 필요하다. 기기가 꺼지면 잡은 끝없이 기다린다(F23).
- (c) [빌드 머신]의 상태에 더해 필수가 아닌 두 번째 Linux 상태를 둔다. `linux-checks` 가 그렇게 될 수 있다. 안전하지만 부담을 옮기지 않고 더하며 새 context 와 중계가 필요하다. 오너는 CI 를 맡기자고 했지 검사를 더하자고 하지 않았다. Q1 에 「안 맡긴다」고 답하면 이 안을 대신 쓸 수 있게 남겨 둔다.
- (d) 모든 `rcm-ci` 를 [오너 기기]에 고정한다. 기기가 잠들면 모든 머지가 막힌다(F23).
- `lost` 뒤에 자동으로 다시 낸다. 같은 커밋이 두 기기에서 돌고 상태가 두 계열로 섞인다. 첫 물결은 손으로 한다(Q2).
- `@local` 을 빼려고 `rcm-ci` 의 `requires` 에 `@local` 의 서비스 PATH 에만 없는 도구를 둔다. 서버의 PATH 와 워커의 PATH 가 어떻게 다른지는 `—` 다. 이 안은 깨지기 쉬운 우연에 기댄다.
- (g) `--preflight` 를 잡의 앞 단계로 돌려 실패하면 레인을 오래 쥐는 안. 집어 가는 것은 막지 못하고 PR 이 그만큼 더 기다린다(F50).
- (h) [오너 기기]의 cron 이 `--preflight` 를 돌려 `accept_any` 를 자동으로 바꾸는 안. 서비스 설정을 고치는 새 장치이고 이 명세 밖이다. 대신 멈춤 규칙(결정 771, Q10)을 따른다.
- (i) rcm 의 점검 장치(`checks` 와 `[[probes]]`)로 멈춤을 자동화하는 안. 사람이 읽을 일이 없지만 [빌드 머신]의 `rcm-ci` 도 점검에 걸려 새 멈춤 길이 생기고 프로브가 서비스 PATH 로 돈다(F57). 이 명세가 시험하지 않은 길이라 별도 명세로 한다. Q10 의 c.

### 4.2 상태를 올리는 길 · 초록의 쓰임(결정 751 · 752 · 758, Q3)

토큰은 [빌드 머신]에만 둔다. [오너 기기]에는 토큰이 없고 스크립트의 `post()` 는 이미 로그 한 줄을 남기고 0 을 돌려준다(F11). 결과는 감시기가 중계한다(F18 · F19). 새 코드도 새 키도 새 토큰도 없고 감시기와 훅 템플릿도 바뀌지 않는다.

[오너 기기]에서 온 `success` 의 설명은 `passed · #N · <요약>` 이다. 다른 `rcm/ci` 의 `success` 처럼 머지를 연다(`tools/merge_pr.py` 는 상태의 state 를 읽는다). 그러나 건너뛰기의 조상은 되지 않는다(F20). 그 브랜치의 다음 push 는 더 오래된 [빌드 머신]의 초록에서 계획하거나 모든 단계를 돈다. 그래서 [빌드 머신]에서 더 도는 일이 두 가지 생긴다(F49). 하나는 후보 조상이 중계 초록 하나뿐인 PR 이다. 그 PR 은 `reuse` 나 `docs` 대신 `full` 로 돈다. 다른 하나는 `dev` push 잡이 [오너 기기]로 간 경우다. 그러면 `dev` 끝이 중계 초록이어서 그 위의 PR 은 `rust_clock` 을 못 읽고 Rust 시험을 돈다. 후보가 여럿이면 더 오래된 [빌드 머신] 초록이 쓰이므로 손해가 가장 크지는 않다. 크기는 지금 `—` 이고 E12 가 켜기 전 4주(읽을 수 있는 만큼)와 켠 뒤 한 주를 같은 방법으로 센다(LC55). 켠 뒤 한 주의 [빌드 머신] 잡당 시간이 기준선 이상이면 덜어 준 것이 없다. 그때 보고는 (a) · (b)가 올랐으면 Q3 의 d 를, 아니면 S8 을 권하고 고르는 것은 오너다.

이 비용은 결정 752 의 대가다. 결정 766 이 약속하는 것은 동시 실행의 수이고 이 비용은 그 약속에 들지 않는다(§0, §4.1, §9).

Q3 의 d 를 고르면(기본은 아니다) 바뀌는 것은 이렇다. [오너 기기](Linux 길)의 스크립트가 성공할 때 `::rcm::summary::` 의 끝 줄로 자기 상태 글을 찍는다. 그 글은 `rcm job N passed…`(`FULL_RUN_RE`, `tools/ci_plan.py:99-104`)이거나 `same files as … · rcm job N` · `documents only since … · rcm job N`(`SKIPPED_RUN_RE`, `:105-108`)이다. 그러면 중계 글이 `passed · #N · rcm job N passed…` 꼴로 그 글을 담는다. M16 에서 바뀌는 것은 그 줄을 찍는 데까지이고 `tools/ci_plan.py` 는 그대로다. 그래서 위조한 요약은 초록이 아니라는 LC13 · LC14 는 d 에서도 그대로 참이다. 담은 글을 조상의 근거로 읽게 하는 일은 별도 명세다. `tools/ci_plan.py` 가 믿는 글의 범위를 넓히는 일이라 full 레인이다. 그리고 잡이 요약 줄을 위조할 수 없다는 증명이 먼저 있어야 한다. d 를 고르면 §7.1 에 행 LC59 가, §7.2 에 변이 하나가 는다(§7.1 의 「Q3 의 d 를 고를 때만 더하는 것」).

버린 안은 둘이다. 첫째는 중계가 잡이 찍은 글을 `rcm job N passed…` 로 옮겨 쓰는 안이다. 그러면 잡이 계획 도구가 믿는 상태 글을 지어낼 수 있다. LC14 가 이 불변식을 시험한다. 둘째는 [오너 기기]에 쓰기 토큰을 두는 안이다. 오너는 토큰을 [빌드 머신]에만 두라고 늘 정해 두었다(「No secrets」, `AGENTS.md:19`).

`.rcm/ci.toml` 은 바이트까지 그대로다(LC5).

### 4.3 같은 검사만 초록이 된다(결정 753 · 754 · 755 · 756 · 767 · 769, Q4)

**누가 검사받나.** 바뀌는 파일은 `scripts/ci/rcm-ci.sh` 하나이고 새 검사를 받는 것은 Linux 길뿐이다. Linux 길은 `[ "$(uname -s 2>/dev/null)" = Linux ]` 이면서 `[ -z "${RCM_CI_PYTHON:-}" ]` 인 실행이다. `uname` 이 없거나 실패하면 Mac 길이다. 판정을 `!= Darwin` 으로 쓰지 않는 까닭이 이것이다. `uname` 이 실패한 [빌드 머신]이 Linux 길로 가면 안 된다. 그 밖의 모든 실행은 Mac 길이고 [빌드 머신]의 실행과 `RCM_CI_PYTHON` 을 준 모든 시험이 여기에 든다. Mac 길은 아래 「Mac 길에서 바뀌는 넷」을 뺀 모든 것이 오늘과 같다. 단계와 상태 글과 종료 1 과 계획과 로그가 그렇다(LC33, LC39). 기존 시험은 모두 Mac 길에서 돌므로 `tests/test_rcm_ci_script.py` 는 한 줄도 고치지 않는다(F38, F48).

**Mac 길에서 바뀌는 넷.** [빌드 머신]에서 M16 이 바꾸는 것은 아래 넷이 전부다(F47). `umask 022`, PATH 앞의 `$HOME/.local/bin`, 도구 검사는 Linux 길에만 있고 Mac 길은 서비스의 umask 와 PATH 를 오늘처럼 그대로 쓴다(결정 755 · 772).

| # | 바뀌는 것 | 눈에 보이나 | 결정 · 행 |
|---|---|---|---|
| 1 | `uname -s` 를 한 번 부른다 | 아니다 | 753 · LC39 |
| 2 | `--preflight` 인자를 받는다(`uname` 이 `Linux` 가 아니면 한 줄을 찍고 0). 잡은 인자 없이 돈다 | 잡에서는 아니다 | 768 · LC45 |
| 3 | 토큰을 읽지 못하는 `-f mutcheck=only` 가 75 로 끝난다(오늘은 아무것도 안 올리고 0). 「cannot post rcm/mutcheck」 한 줄이 새로 찍힌다 | [빌드 머신]이 토큰을 못 읽을 때만 | 754 · 756 · LC6 · LC52 |
| 4 | 오너가 적용하는 런처 argv 가 설치된 스크립트를 못 찾으면 75 로 끝난다(스크립트가 시작하기 전) | 스크립트가 없는 홈에서만 | 754 · 759 · LC37 · G2 |

그 밖에 새 로그 줄이나 새 상태 글이나 새 종료 코드는 Mac 길에 없다(LC33).

**Linux 길이 하는 일.** PATH 맨 앞에 `$HOME/.local/bin` 을 붙인다(결정 772). 오너가 사용자 영역에 깐 도구를 서비스 PATH 를 고치지 않고 찾으면서 시스템에 있는 옛 도구(예: 18 계열 node)가 22 를 가리지 못하게 하려는 것이다. 3판은 끝에 붙였고 3라운드가 그러면 시스템의 옛 도구가 먼저 불린다고 반박했다(R3B2). 대가는 `$HOME/.local/bin` 에 오너가 둔 다른 실행 파일도 시스템의 같은 이름보다 앞선다는 것이다. uv 설치 스크립트가 기본으로 그 폴더에 쓰는 `env` 가 한 예다. 그 `env` 가 있으면 `scripts/ci/rcm-ci.sh:457` 의 맨 `env`(`step mutcheck env -u RCM_SKIP_RUST …`)가 uv 의 것으로 풀릴 수 있다. 그래서 설치 2번은 uv 를 `~/.local/bin` 밖에 깔고(F55) 도구 검사는 `env` 의 경로를 본다(LC64). `rcm-ci.sh --preflight` 가 도구마다 찾은 경로를 찍으므로 가려진 도구가 보이고 이 순서가 깐 이름은 일곱뿐이다(F55). `$HOME/.cargo/bin` 은 오늘처럼 스크립트가 따로 앞에 붙인다(`scripts/ci/rcm-ci.sh:53-56`). 이 명세가 잠그는 것은 `$HOME/.local/bin` 이 시스템 PATH 보다 앞이라는 것뿐이다(LC60). 또 Linux 길은 시작할 때 `umask 022` 를 건다(결정 755, F56). `PY` 는 PATH 의 `python3.11` 이다. `SMOKE_PY` 는 사람이 `RCM_CI_SMOKE_PYTHON` 을 주지 않았으면 PATH 의 `python3.14` 다. `RCM_CI_PYTHON` · `RCM_CI_SMOKE_PYTHON` 의 글자 기본값(`scripts/ci/rcm-ci.sh:41-42`)은 그대로 둔다. `tests/test_rcm_ci_script.py:1165-1170` 이 그 글자를 잠그기 때문이다. 무엇을 어디서 가져왔는지는 도구마다 `rcm-ci: python3.11 from PATH: <경로> (3.11)` 꼴의 로그 한 줄로 남긴다(node · gitleaks 도 같은 꼴이고 Mac 길에는 이 줄이 없다). 판 번호는 각 도구가 답한 글에서 처음 나오는 `숫자.숫자.숫자` 로 읽고 Python 은 `"$PY" -I -c` 로 묻는다. 묻는 글에 `sys.version_info` 가 들어 있어서 시험 대역이 그 글을 알아본다. 판을 읽지 못하면 없는 것과 같다. 견주는 방법(문자열이 아니라 숫자)은 P2 가 정한다.

**무엇을 검사하나.** 검사하는 도구는 계획과 때에 따라 다르다.

| 때 | 검사하는 것 |
|---|---|
| 어느 계획이든, `post pending` 앞 | `python3.11` 이 3.11.x 인가, `git`, `gitleaks` 가 8.19 이상인가, `command -v env` 가 `/usr/bin/env` 나 `/bin/env` 인가(아니면 `env` 를 빠진 도구로 본다) |
| `docs` · `full`, `ask_plan` 뒤 | 위에 더해 `node` 가 22 계열인가, `python3.14` 가 3.14.x 인가 |
| `full` 이고 Rust 시험이 도는 판(`== rust runs` 뒤), **또는 `full` 이고 `mutcheck` 가 도는 판**(`MUTCHECK_MODE` 가 `changed` · `on`, 계획이 `docs` · `reuse` 가 아닌 것) | 위에 더해 `cargo`(스크립트가 붙이는 `$HOME/.cargo/bin` 을 포함한 PATH 에서)와 `cc`. `mutcheck` 는 Rust 시험을 건너뛰지 않으므로(`env -u RCM_SKIP_RUST`, `scripts/ci/rcm-ci.sh:456-457`) Rust 시험을 건너뛴 `full` 도 cargo 와 cc 가 필요하다(R2A6 · R3B1) |
| `full`, 같은 자리 | 위에 더해 Chrome(이름 목록에서 PATH 의 첫 것을 `RCM_CHROME` 으로 내보낸다. 없으면 빠진 이름은 `chrome`) |
| `mutcheck=only`, `venv` 앞 | 첫 줄의 도구와 Chrome 과 **cargo 와 cc**(변이 가운데 브라우저와 Rust 가 필요한 것이 있다. `scripts/mutcheck.py:398`) |

빠진 이름과 모자란 판은 한 번에 모두 댄다. 쓰지도 않을 도구 때문에 `reuse` 실행이 거절되면 안 된다.

**`--preflight`.** `rcm-ci.sh --preflight` 는 체크아웃도 GitHub 도 쓰지 않는다. 같은 검사 함수를 가장 넓은 계획, 곧 Rust 시험과 `mutcheck` 가 모두 도는 `full` 로 돌려 도구마다 한 줄을 찍는다. 줄의 꼴은 `rcm-ci preflight: <이름> ok <경로> <판>` 이거나 `… missing`(판이 모자라면 찾은 판과 필요한 판)이다. 판은 정보가 아니라 검사의 일부다(node 22 계열, gitleaks 8.19 이상, Python 3.11 · 3.14). `env` 는 판이 아니라 경로가 `/usr/bin/env` 나 `/bin/env` 인지를 본다. 모자라면 75, 다 있으면 0 으로 끝난다. `--preflight` 는 `uname` 만 본다. 그래서 Linux 에서는 `RCM_CI_PYTHON` 이 설정돼 있어도 Linux 길의 검사를 한다. `uname` 이 `Linux` 가 아니면 「build machine path: nothing to check here」 한 줄을 찍고 0 으로 끝난다(LC45). 런처를 거쳐 부르면 런처가 스크립트를 `exec` 하므로 런처와 스크립트가 있는지, 도구가 있는지, 판이 맞는지를 한 번에 본다(결정 768, LC44). 판정표(`rcm machines`)의 `ok` 는 이 확인을 대신하지 않는다(F32). 런처를 거쳐 부르는 명령은 §4.5.3 의 8번에 있다.

**75 가 올리는 것**(결정 767). 도구 검사가 막으면 스크립트는 `::rcm::fail::tools` 와 `::rcm::summary::cannot run rcm-ci here: <빠진 이름들>` 을 찍고 `post error "rcm job N unavailable at tools"` 를 한 번 하고 75 로 끝난다. 토큰이 있는 기기는 `error` 가 그 커밋의 마지막 `rcm/ci` 가 되므로 `pending` 이 남지 않는다. `post pending` 앞에서 막혀도 뒤에서 막혀도 같다. 토큰이 없는 기기의 `post()` 는 아무것도 올리지 않으므로(F11, F39) 올라가는 것이 없고, 감시기가 낸 잡은 끝나고 120초 뒤 감시기가 `error · unavailable · #N · infra at tools` 로 중계한다(`rcm_ci_config.py:313-314`). 손으로 낸 토큰 없는 잡은 아무 상태도 안 남는다(문서가 `--pool mac2` 로 내라고 적는다). `error` 의 글(`rcm job N unavailable at tools`)은 `tools/ci_plan.py` 가 받는 두 꼴에 맞지 않고 state 가 `success` 가 아니라서 조상도 머지도 열지 않는다. 이 75 는 다시 시도하지 않는다(F29: 예시에 `[presets.retry]` 가 없다).

**상태만 올리는 실행.** `-f mutcheck=only` 실행이 `RCM_TRIAL=1` 이 아닌데 `token()` 이 실패하면 스크립트는 「cannot post rcm/mutcheck」를 찍고 `venv` 앞에서 75 로 끝난다. 오늘은 아무것도 올리지 않고 0 으로 끝나는데 이 판이 그 틈을 닫는다(F11). 토큰이 있으면 오늘과 같다(LC7). `RCM_TRIAL=1` 이면 오늘처럼 시운전이라 아무것도 올리지 않고 75 로 끝나지도 않는다(LC52). 이 75 는 Mac 길에서도 난다. Mac 길에서 바뀌는 넷 가운데 하나다(위 표의 3번). [빌드 머신]에서는 토큰을 못 읽을 때만 보인다.

**Chrome.** 스크립트에는 Chrome 의 기본 경로가 없다. [빌드 머신]은 지금처럼 프리셋 env 의 `RCM_CHROME` 을 받고 스크립트는 Mac 길에서 그 값을 읽지 않는다. Linux 길의 이름 목록은 `tests/test_web_browser.py:65` 의 `CHROME_NAMES` 와 같아야 하고 둘이 같은지는 시험이 본다(LC47). 시험이 Chrome 을 찾는 순서는 F16 에 있다. Linux 길은 `RCM_CHROME` 을 내보내므로 시험은 그 값만 보고 브라우저 시험을 필수로 센다.

**판 번호.** 3.11 자리에 3.12 가 오거나 3.14 자리에 3.13 이 오면 75 이고 요약이 찾은 판과 필요한 판을 댄다(LC26). 오너는 사용자 영역에 3.11 과 3.14 를 깐다. `pyproject.toml:13` 은 `requires-python >=3.11.4` 이고 smoke 는 3.14 로 돈다.

**사람이 준 값은 바꾸지 않는다.** `RCM_CI_PYTHON` 을 준 실행은 Linux 길이 아니다. 그 값이 가리키는 파일이 없으면 오늘처럼 `venv` 단계가 1 로 끝나고 PATH 의 `python3.11` 로 대신 돌지 않는다(LC25). [오너 기기]에서 이런 일이 생기지 않도록 런처가 [빌드 머신]의 변수를 지운다(§4.5.2, 결정 769).

**umask.** 스크립트는 **Linux 길에서만** 시작할 때 `umask 022` 를 건다(F4, 결정 755). Mac 길은 서비스의 umask 를 그대로 물려받아 오늘과 같다. 서비스의 umask 가 022 보다 엄격하면 3판의 방식은 [빌드 머신]의 새 파일을 더 열었을 것이다(R3A3, F56).

**버린 안.**

- (a) 모든 기기에 도구 검사를 거는 안. [빌드 머신]의 1 이 75 가 되고 기존 시험 장치 넷이 깨진다(F38).
- (b) `RCM_CI_TOOLS` 같은 새 환경 변수로 켜는 안. 한 프리셋을 두 기기가 나눠 쓰므로 같은 env 가 [빌드 머신]에도 간다. 기기마다 다른 것은 기기가 스스로 아는 사실(`uname`)뿐이다.
- (c) `uname != Darwin` 으로 켜는 안. `uname` 이 실패한 [빌드 머신]이 Linux 길로 간다.
- (d) Chrome 의 기본 경로를 스크립트에 쓰는 안. 오늘 값을 모르므로(E1) 지어낸 값이 된다.
- (e) 프리셋 env 에서 [빌드 머신]의 세 변수를 빼는 안. 옛 스크립트가 Chrome 을 못 찾는 동안 [빌드 머신]의 브라우저 시험이 조용히 선택이 되는 설치 순서의 함정이 생기고 Chrome 의 기본값도 필요해진다. 대신 런처가 [오너 기기]에서만 그 변수를 지운다(결정 769).
- (f) 3.12 로 돌고 요약에 적는 안. 오너가 고를 수 있게 Q4 의 b 로 남겼다.
- (g) `linux_checks.sh` 를 `rcm/ci` 로 쓰는 안. 전체 mutcheck 를 돌고 계획과 재실행이 없다(F15).
- (h) `venv` · `deps` 의 실패를 75 로 바꾸는 안. [빌드 머신]의 상태 글이 바뀐다.
- (i) `umask 022` 를 두 길에 거는 안(3판). 서비스의 지금 umask 를 읽지 않은 채 [빌드 머신]의 새 파일 모드를 바꿀 수 있고 되돌리는 근거가 없다(F56).
- (j) `$HOME/.local/bin` 을 PATH 끝에 붙이는 안(3판). 시스템의 옛 node 가 오너가 깐 22 를 가린다(F54).

### 4.4 토큰 없는 계획(결정 757, Q5)

`tools/ci_plan.py --anonymous` 는 `gh` 도 토큰도 없이 공개 커밋의 상태를 읽는다(`urllib`, `https://api.github.com/repos/<slug>/commits/<sha>/statuses?per_page=100`). `verdict` 와 올린 계정(`monocsp`) 확인은 같다. 어떤 실패든(403 속도 제한, 네트워크, 해석) `Unknown` 이 되고 계획은 `full` 이다. 로그인하지 않은 GitHub 읽기는 주소마다 시간당 60번까지다. 계획은 파일이 같거나 문서만 다른 조상만 묻기 때문에(`tools/ci_plan.py:15-24`, `:333-351`) 부르는 횟수가 몇 번에 그친다. 한도에 걸리면 계획은 로그에 이유를 남기고 `full` 이 된다. `reuse` 가 되는 일은 없다.

`rcm-ci.sh` 는 Linux 길(`PORTABLE=1`)이면서 `token()` 이 실패할 때만 `--anonymous` 를 붙이고 `GH_TOKEN` 도 주지 않는다. `PORTABLE` 은 PR1 이 정의한다. Mac 길은 토큰이 없어도 오늘과 같다. `ask_plan` 은 계획 도구를 부르지 않고 `monocsp 의 gh 토큰을 못 읽어 …` 로 돌아 나가며 계획은 `full` 이다(`scripts/ci/rcm-ci.sh:183-185`, F48). 토큰이 있으면 두 길 모두 `gh api` 로 읽는다(LC34). PR2 는 기존 시험 케이스를 하나도 고치지 않는다. `tests/test_rcm_ci_script.py::test_a_gh_that_cannot_post_does_not_change_the_exit_code` 의 `no-token` · `empty-token` 매개변수(`:981-1001`)는 PR2 를 머지할 때 그대로 초록이어야 한다. 같은 동작을 새 시험 파일이 LC53 에서 다시 잠근다. 계획 도구는 실행할 때마다 `origin/dev` 에서 가져오므로(`rcm-ci.sh:179`) 이 깃발 때문에 다시 설치할 필요는 없다. 깃발을 모르는 옛 도구는 2 로 끝나고 계획은 `full` 이다(`:187-189`).

`rust_clock`(`scripts/ci/rcm-ci.sh:363-370`)은 Linux 길이면서 `token()` 이 실패할 때만 다른 길을 탄다. Mac 길은 토큰이 없으면 오늘처럼 1 을 돌려주고(`:366`) Rust 시험이 돈다. Linux 길의 익명 읽기는 dev 끝의 상태 목록을 `gh api` 대신 `tools/ci_plan.py` 의 새 함수 `public_statuses(slug)` 로 읽는다. 이 호출은 `DEV_CLOCK` 과 같은 파이썬 조각 안에서 `"$PY" -I -X utf8 -c` 로 한다. 조각은 `tools/ci_plan.py` 를 `$TMPDIR/plan` 에서 가져다 쓴다. 그래서 새 함수가 없는 옛 도구에서는 `AttributeError` 로 1 이 되고 Rust 시험이 돈다. 읽기가 어떻게 실패하든(403 속도 제한, 네트워크, 해석) `rust_clock` 은 1 이고 Rust 시험이 돈다. 토큰이 있는 [빌드 머신]의 `gh api` 길은 그대로다(LC34). 익명 읽기에 성공하면 오늘처럼 dev 끝의 시각을 읽어 Rust 시험을 건너뛸 수 있다(LC51).

버린 안은 둘이다. [오너 기기]에 읽기 전용 GitHub 토큰을 두면 지키고 바꾸고 설명할 비밀이 하나 더 생긴다. 그 기기에서 늘 `full` 을 돌면 문서만 바뀐 PR 도 느린 기기에서 전체 시간을 쓴다. 계획별 비율은 `—` 다(E4).

Q5 의 기본값은 a(익명으로 읽는다)다. 오너가 b 로 답하면 PR2 를 빼고 LC30~LC32, LC34, LC51, 결정 757 도 함께 뺀다. 그러면 이 명세는 [오너 기기]가 늘 모든 단계를 돈다고 적는다.

### 4.5 예시 프리셋 · 설치 순서(결정 759 · 760 · 761 · 762 · 768 · 769 · 770, Q6 · Q7 · Q8)

#### 4.5.1 레포에 두는 것

레포에 두는 것은 넷이다. 새 파일 `examples/preset/rcm-ci-linux.toml`, `CONTRIBUTING.md` 의 새 절 「rcm-ci on a Linux worker」, F6 의 고친 문장, `CHANGELOG.md` 다. 새 절에는 설치 순서와 되돌림 목록과 문(§4.5.6)을 담는다. 예시 파일은 프리셋 전체가 아니라 오너의 `rcm-ci` 에 더할 변경을 담는다. 머리에는 할 일의 차례를 적고 `rcm reload --dry-run` 을 먼저 하라고 적는다. 오너와 메인 세션이 하는 일의 전체 차례는 §5 의 운영 순서 표에 있다.

#### 4.5.2 예시에 드는 것

- 1단계는 `pools = ["linux"]` 와 런처 argv 다. `[presets.env]` 는 건드리지 않는다. [빌드 머신]의 세 변수(`RCM_CI_PYTHON`, `RCM_CI_SMOKE_PYTHON`, `RCM_CHROME`)가 있으면 그대로 두고 런처가 [오너 기기]에서만 지운다. 그래서 새 스크립트를 먼저 깔아야 하는 순서의 함정이 없다(결정 769).
- 2단계는 `placement = "any-capable"`, `concurrency_group = "rcm-ci"`, `concurrency_scope = "host"` 다(결정 766). 오늘의 그룹이 다른 이름이면 E1 로 알아내 같은 이름을 쓴다.
- `requires` 는 바꾸지 않는다(F41, 결정 770). `[presets.retry]` 는 두지 않는다(F29). `sample = false`, `supersede`, `timeout_seconds` 는 그대로다. 느린 기기에 맞는 `timeout_seconds` 는 증명 전까지 `—` 이고 LC20 이 걸린 시간을 적는다.
- 런처는 두 기기에 같은 argv 다. 꼴은 `["/usr/bin/nice", "-n", "10", "/bin/bash", "-c", '''<아래 글>''', "rcm-ci"]` 이다. TOML 의 여러 줄 literal 문자열(`'''`)로 쓰고 `<아래 글>` 자리에 아래 글을 줄 그대로 넣는다. 여는 `'''` 바로 뒤의 줄바꿈은 TOML 이 버린다. 아래 글에는 `'''` 가 들어가면 안 된다. LC36 과 LC37 이 예시를 `tomllib` 으로 읽고 읽은 argv 를 그대로 돌린다. 세 변수를 지우는 줄은 §4.3 의 Linux 길 판정과 같은 규칙을 따른다. `uname` 이 `Linux` 라고 답할 때만 지우므로 `uname` 이 실패한 Mac 에서 `RCM_CHROME` 이 지워지지 않는다.

```sh
f="$HOME/.config/rcm/scripts/rcm-ci.sh"
[ -f "$f" ] || { echo "::rcm::summary::rcm-ci.sh is not installed on this machine"; exit 75; }
[ "$(uname -s 2>/dev/null)" = Linux ] && unset RCM_CI_PYTHON RCM_CI_SMOKE_PYTHON RCM_CHROME
exec /bin/bash "$f" "$@"
```

`$0` 자리의 `rcm-ci` 는 `bash -c` 의 관례를 따른 것이고 `"$@"` 는 비어 있다. 손으로 확인할 때는 같은 글에 `--preflight` 를 붙여 부른다(§4.5.3 의 8번). 스크립트의 절대 경로가 argv 에 없으므로 `script_missing` 은 기기를 빼지 못한다(F32). 그 대신 `--preflight` 가 스크립트와 도구를 본다. 첫 줄의 `exit 75` 는 §4.3 표의 4번 변경이고 [빌드 머신]에서도 날 수 있다.

#### 4.5.3 [오너 기기]에 까는 순서

오너가 [오너 기기]에서 할 일을 글자 그대로 적는다(운영 순서 S2, 결정 768). 루트 없이, 워커 서비스가 도는 사용자로, 차례대로 한 번 한다. `CONTRIBUTING.md` 의 새 절에도 같은 글이 들어간다. 각 단계는 이미 있으면 건너뛴다. 아래 주소는 plan-lead 가 열어 보지 못했다. 메인 세션이 push 하기 전에 모두 직접 열어 본다(E16). 마지막 8번이 틀린 것을 잡는다. node 와 gitleaks 는 Chrome 처럼 판을 하나로 고정한다. 이미 그 판이면 건너뛴다.

```sh
# 0. 서비스가 보는 PATH 는 E10 이 읽는다. 아래 8번이 쓴다. 폴더를 만들고 덮어쓰기 전에 옛 항목을 옮겨 두는 함수를 정의한다
SVC_PATH=/usr/local/bin:/usr/bin:/bin      # E10 이 읽은 값으로 바꾼다
mkdir -p ~/.local/bin ~/.local/share ~/.config/rcm/scripts
save() {   # $1 = ~/.local/bin 의 이름. 이 순서가 만든 것이 아니면 한 번만 .pre-m16 으로 옮긴다(두 번째 실행에서는 건너뛴다)
  p="$HOME/.local/bin/$1"
  { [ -e "$p" ] || [ -L "$p" ]; } || return 0
  { [ -e "$p.pre-m16" ] || [ -L "$p.pre-m16" ]; } && return 0
  case "$(readlink "$p" 2>/dev/null)" in "$HOME"/.local/share/*) return 0 ;; esac
  grep -qs chrome-for-testing "$p" && return 0
  mv "$p" "$p.pre-m16"
}

# 1. 스크립트: 체크아웃이 필요 없다(저장소는 공개다). 설치 명령은 [빌드 머신]의 것과 같은 모양이다(옛 사본은 .bak- 으로 남는다)
D=~/.config/rcm/scripts
curl -fsSL https://raw.githubusercontent.com/monocsp/remote_ci_monitor/dev/scripts/ci/rcm-ci.sh -o "$D/rcm-ci.sh.new" \
  && bash -n "$D/rcm-ci.sh.new" && chmod 755 "$D/rcm-ci.sh.new" \
  && { [ ! -f "$D/rcm-ci.sh" ] || cp -p "$D/rcm-ci.sh" "$D/rcm-ci.sh.bak-$(date +%Y%m%d-%H%M%S)"; } \
  && mv -f "$D/rcm-ci.sh.new" "$D/rcm-ci.sh"

# 2. Python 3.11 과 3.14: uv 가 자기 빌드를 ~/.local/share/uv 에 깐다. 셸 프로필은 건드리지 않게 한다.
#    uv 자신은 ~/.local/bin 밖(~/.local/share/uv/bin)에 깔고 그 전체 경로로 부른다. 그래야 uv 의 env 가 ~/.local/bin 에 생기지 않는다.
#    그 자리에 uv 가 이미 있으면 깔지 않는다. 이 순서가 깔았으면 표지 파일을 남긴다(되돌림이 그것을 본다)
UV="$HOME/.local/share/uv/bin/uv"
[ -e ~/.local/share/uv ] || : > ~/.local/share/rcm-m16-made-uv   # 표지는 그 폴더가 이 순서 전에 없었을 때만 남긴다
[ -x "$UV" ] || curl -LsSf https://astral.sh/uv/install.sh | UV_INSTALL_DIR="$HOME/.local/share/uv/bin" UV_NO_MODIFY_PATH=1 sh
export PATH="$HOME/.local/bin:$PATH"
"$UV" python install 3.11 3.14
save python3.11; ln -sf "$("$UV" python find 3.11)" ~/.local/bin/python3.11
save python3.14; ln -sf "$("$UV" python find 3.14)" ~/.local/bin/python3.14

# 3. node: 판 하나로 고정한다. 이미 그 판이면 건너뛴다. 위 2번이 PATH 앞에 ~/.local/bin 을 두었으므로 시스템의 옛 node 가 앞서지 않는다
NV=<E16 이 쓴 판: 22 로 시작하는 점으로 이은 숫자 셋>
[ "$(node --version 2>/dev/null)" = "v$NV" ] || {
  mkdir -p ~/.local/share/node
  curl -fsSL "https://nodejs.org/dist/v$NV/node-v$NV-linux-x64.tar.gz" | tar -xz -C ~/.local/share/node --strip-components=1
  for b in node npm npx; do save $b; ln -sf ~/.local/share/node/bin/$b ~/.local/bin/$b; done
}
node --version                      # v$NV 이어야 한다. 시스템의 옛 node 가 앞서면 이 줄이 알려 준다

# 4. cargo: rustup 을 사용자 영역에 깐다. 셸 설정은 건드리지 않는다(스크립트가 ~/.cargo/bin 을 PATH 앞에 붙인다). 이 순서가 깔았으면 표지 파일을 남긴다
[ -x ~/.cargo/bin/cargo ] || { curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --no-modify-path && : > ~/.local/share/rcm-m16-made-rust; }
~/.cargo/bin/cargo --version
command -v cc                       # C 컴파일러. 없으면 루트가 필요하다(E3) — 그때는 [오너 기기]가 Rust 시험을 못 돈다

# 5. gitleaks: 판 하나로 고정한다(8.19 이상, `gitleaks git`). 이미 그 판이면 건너뛴다
GV=<E16 이 쓴 판: 8.19 이상인 점으로 이은 숫자 셋>
gitleaks version 2>/dev/null | grep -q "$GV" || {
  save gitleaks
  curl -fsSL "https://github.com/gitleaks/gitleaks/releases/download/v$GV/gitleaks_${GV}_linux_x64.tar.gz" | tar -xz -C ~/.local/bin gitleaks
}
gitleaks version

# 6. Chrome: Chrome for Testing 의 **정확한 판 하나**를 받는다. stable · latest 같은 움직이는 이름은 쓰지 않는다
CFT=<E16 이 쓴 판: 점으로 이은 숫자 넷>
npx --yes @puppeteer/browsers install chrome@$CFT --path ~/.local/share/chrome-for-testing
C=~/.local/share/chrome-for-testing/chrome/linux-$CFT/chrome-linux64/chrome
[ -x "$C" ] || { echo "chrome 이 $C 에 없다"; false; }
ldd "$C" | grep 'not found'          # 아무것도 안 나와야 한다. 나오면 이 길로는 안 된다(아래 「안 될 때」)
save google-chrome
printf '#!/bin/sh\nexec "%s" "$@"\n' "$C" > ~/.local/bin/google-chrome && chmod 755 ~/.local/bin/google-chrome
google-chrome --headless=new --no-sandbox --disable-gpu --dump-dom about:blank > /dev/null && echo chrome ok

# 7. worker.toml 에 이 저장소의 [[repos]] 가 있는지(이름은 rcm-ci 프리셋의 `repo` 와 같아야 한다, E1)
W="${XDG_CONFIG_HOME:-$HOME/.config}/rcm/worker.toml"
grep -n -B1 -A3 '^\[\[repos\]\]' "$W"
#   없으면 고치기 전에 cp -p "$W" "$W.bak-$(date +%Y%m%d-%H%M%S)" 로 사본을 만들고, examples/preset/linux-checks.toml 머리의
#   [[repos]] 석 줄을 그 파일 끝에 더하고 워커 서비스를 다시 시작한다

# 8. 확인: §4.5.2 의 런처 글 그대로에 --preflight 를 붙여, 워커 서비스가 보는 PATH 로 돌린다.
#    모든 줄이 ok(경로와 판이 적힌다)이고 끝이 `exit 0` 이어야 한다
L=$(cat <<'EOF'
f="$HOME/.config/rcm/scripts/rcm-ci.sh"
[ -f "$f" ] || { echo "::rcm::summary::rcm-ci.sh is not installed on this machine"; exit 75; }
[ "$(uname -s 2>/dev/null)" = Linux ] && unset RCM_CI_PYTHON RCM_CI_SMOKE_PYTHON RCM_CHROME
exec /bin/bash "$f" "$@"
EOF
)
env -i HOME="$HOME" PATH="$SVC_PATH" /usr/bin/nice -n 10 /bin/bash -c "$L" rcm-ci --preflight; echo "exit $?"
```

- 이 순서에는 서비스 PATH 를 고치는 단계가 없다. Linux 길이 PATH 맨 앞에 `~/.local/bin` 을 붙이고 `~/.cargo/bin` 은 스크립트가 앞에 붙인다. 8번이 `env -i` 와 서비스 PATH 로 돌므로 오너의 로그인 셸에만 있는 도구는 여기서 잡힌다. 서비스의 형태와 HOME 은 `—`(E10).
- 운영 `requires` 는 서비스 PATH 에서 **이름**을 찾는다. 그 이름(예: `node`, `gitleaks`)이 서비스 PATH 에 없고 `~/.local/bin` 에만 있으면 판정표가 `tool_missing` 이다. 그것은 S5 의 (3)이 보인다(R3A6). 판은 판정표가 아니라 8번의 `--preflight` 가 보증한다.
- 시스템에 옛 node 가 있어도 3번이 22 를 `~/.local/bin` 에 깔고 Linux 길이 그것을 앞세워 쓴다(LC60). 3번의 마지막 줄 `node --version` 이 `v$NV` 를 보여야 한다.
- `save` 는 이미 있던 `~/.local/bin` 의 항목을 `<이름>.pre-m16` 으로 옮겨 둔다. 이 순서가 만든 링크와 Chrome 실행 글은 건너뛴다. 이 글은 실행해 보지 못했다. E16 이 돌려 본다. `save` 는 이 순서가 앞서 깐 파일을 옮기지 않아야 하고 그 파일은 표지로 알아본다. 위 글의 `save` 는 링크 대상과 Chrome 실행 글만 보므로 5번이 `tar` 로 푼 `gitleaks` 는 알아보지 못한다. 오너에게 원래 `gitleaks` 가 없었다면 `GV` 를 바꿔 순서를 다시 돌릴 때 이 순서의 옛 `gitleaks` 가 `.pre-m16` 으로 옮겨지고 되돌림이 그것을 오너의 것처럼 되살린다. 표지를 보는 줄은 E16 이 임시 홈에서 `save` 를 돌려 볼 때 함께 확인한다(RF7).
- 8번의 글(런처 글)은 §4.5.2 와 **글자까지 같아야** 한다(LC38 의 문서 잠금).
- **안 될 때.** 6번의 `ldd` 가 모자란 라이브러리를 보이면 루트 없이 띄울 수 있는 Chrome 이 없다. 그때 [오너 기기]는 `full` 을 낼 수 없으므로 증명과 2단계를 하지 않고 오너에게 알린다(§9). 2 · 3 · 4 · 5 · 6번의 주소가 컨테이너 밖으로 막혀 있어도 같다(E10).
- 4번의 `cc` 가 없으면 cargo 가 링크하지 못한다(루트 없이는 해결되지 않을 수 있다). 그때도 [오너 기기]는 `full` 을 낼 수 없다. 스크립트도 `cc` 가 없으면 75 로 멈춘다(LC62).
- 이 순서의 주소, `uv python find` 의 동작, `UV_NO_MODIFY_PATH`, `UV_INSTALL_DIR`, `gitleaks version` 의 출력 꼴, Chrome 의 폴더 모양은 plan-lead 가 실행해 보지 못했다. 첫 증명(LC44 · LC20)이 확인한다.

#### 4.5.4 되돌리는 순서

오너가 한 일을 거꾸로 되돌린다(운영 순서 S8). 손대는 곳은 사용자 영역뿐이다.

1. 프리셋: 더한 키(`pools`, 런처 argv, 2단계 키)를 지우고 `rcm reload --dry-run` 뒤 `rcm reload`.
2. [오너 기기]: (a) 이 순서가 만든 링크와 실행 글: `~/.local/bin` 의 `google-chrome`, `python3.11`, `python3.14`, `node`, `npm`, `npx`, `gitleaks` 를 지운 **뒤에**, 같은 이름의 `<이름>.pre-m16` 이 있으면 `mv` 로 원래 이름으로 되돌린다(오너가 이미 갖고 있던 것을 되살린다). (b) 받은 것: `~/.local/share/node`, `~/.local/share/chrome-for-testing`, `~/.config/rcm/scripts/rcm-ci.sh` 와 `.bak-` 사본. uv 와 rustup 은 표지 파일이 있을 때만: `~/.local/share/rcm-m16-made-uv` 가 있으면 `~/.local/share/uv` 를 지우고 표지도 지운다. 2번이 uv 를 그 안의 `bin` 에 깔았으므로 `uv` · `uvx` · `env` 도 함께 지워진다. `~/.local/share/rcm-m16-made-rust` 가 있으면 `~/.cargo` 와 `~/.rustup` 을 지우고 표지도 지운다. 표지가 없으면 그 도구는 이 순서 전에 있던 것이라 건드리지 않는다. (c) 캐시 `~/.cache/uv`, `~/.npm` 은 지워도 두어도 된다. (d) uv 설치 스크립트가 만들었을 수 있는 셸 프로필 줄(`~/.profile` · `~/.bashrc` · `~/.zshrc` 에 더해진 PATH 줄. `UV_NO_MODIFY_PATH=1` 로 막았지만 생겼으면 지운다)은 uv 의 표지가 있을 때만 지운다. 7번에서 더한 `[[repos]]` 는 이 순서가 더한 것일 때만 되돌린다: 7번이 만든 `worker.toml.bak-…` 사본으로 `worker.toml` 을 되돌리고 워커 서비스를 다시 시작한다. 멈춤 규칙이 적은 `accept_any = false` 는 지운다.
3. [빌드 머신]: `.bak-` 사본을 설치와 같은 `mv` 로 되돌린다(`CONTRIBUTING.md` 의 설치 글, 「Never copy over」).

되돌려도 잃는 데이터는 없다(상태는 GitHub 에 있고 새 push 가 새 상태를 올린다).

#### 4.5.5 증명

증명(결정 760)에서는 [빌드 머신]에서 초록이던 서로 다른 커밋 열 개를 [오너 기기]에서 하나씩 돌린다.

```sh
rcm run rcm-ci --pool linux --source git_ref --ref <sha> -f plan=full --no-wait
```

열 개 모두 `succeeded` 와 종료 0 으로 끝나야 한다. 다른 결과가 하나라도 나오면 개수를 처음부터 다시 센다. 75 는 예외로, 까닭을 고치고 다시 돌린다(M7 의 규칙, `docs/m7-workplan.md:1018`). 걸린 시간은 보고에 넣고 그것으로 `timeout_seconds` 를 정한다.

증명은 #353 이 머지된 `dev`(S6) 뒤에 돌린다. 그렇지 않으면 열 개 가운데 #353 이 다루는 변이의 대상 파일을 건드린 커밋이 [오너 기기]에서만 `mutcheck` 로 빨개져 코드 탓이 아닌 이유로 개수를 처음부터 다시 세게 된다(LC27). Q7 에서 #353 을 머지하지 않기로 했으면(b) 열 개를 #353 의 변경 목록(`gh pr diff 353 --name-only`)에 든 파일을 건드리지 않은 커밋에서 고른다.

#### 4.5.6 문(gate)

문은 다음 단계로 넘어가기 전에 멈춰서 보는 확인이다. 각 문은 바뀐 것이 모든 PR 에 미치기 전에 [빌드 머신]의 실제 잡 하나를 보거나 `rcm reload --dry-run` 과 `--preflight` 의 출력을 본다(결정 770, §12.1 의 A2).

| 문 | 언제 | 무엇을 보나 | 어긋나면 |
|---|---|---|---|
| G1 | S1 직후(새 `rcm-ci.sh` 설치, 프리셋은 그대로) | 감시기가 낸 [빌드 머신]의 첫 잡이 끝났을 때 상태 글이 설치 전과 같은 꼴(`rcm job N running` → `rcm job N passed…` · `same files as …` · `documents only since …`)이고 로그에 `tools` · `from PATH` · `preflight` 줄이 없다(LC40) | `.bak-` 를 `mv` 로 되돌린다(S8 의 3번) |
| G2 | S4 직후(런처 argv 를 [빌드 머신]도 쓴다) | 그다음 첫 잡이 풀 `mac2`, 워커 `mac2-worker` 에서 돌고 로그에 `== venv` 가 있다(런처가 스크립트를 찾았다). 잡이 시작 몇 초 안에 75 로 끝나면 안 된다(LC43) | 프리셋의 argv 를 원래대로 되돌리고 `rcm reload`. 그사이 낸 PR 은 다시 push 한다 |
| S6b | 2단계를 켜기 직전(증명 · #353 뒤) | (1) `rcm reload --dry-run` 이 2단계 키(`placement`, `concurrency_group`, `concurrency_scope`, `pools` 를 지웠으면 그것)만 바뀐다고 말한다(LC42). (2) [오너 기기]의 `--preflight` 가 24시간 안에 0 이다(판까지: node 22 계열 · gitleaks 8.19 이상 · cc). (3) `rcm machines --json` 에서 [오너 기기]가 지금 `rcm-ci` 를 `other_pool` 이 아니라 `ok` 로 본다. (4) Q9 와 Q10 의 답이 있다. (5) E12 의 기준선(켜기 전 4주 가운데 읽을 수 있는 만큼)과 E13 · E14 가 읽혀 보고에 있다 | 하나라도 아니면 2단계를 켜지 않는다 |
| S7w | 2단계를 켠 직후와 한 주 동안(매 영업일 한 번. Q10 의 a. b 면 그 뒤에도 계속) | 직후 `rcm machines --json` 에서 `@local` · `mac2-worker` · [오너 기기]의 `rcm-ci` 판정을 읽는다. 첫 시간에 같은 컴퓨터(`host_key` 가 같음)에서 `rcm-ci` 가 둘 동시에 `running` 이 아니고(LC18) [오너 기기]의 `host_key` 가 [빌드 머신]과 다르다(E14). **매 영업일** `rcm jobs --json` 에서 지난 24시간의 `rcm-ci` 잡 가운데 `ran_on` 이 [오너 기기]의 워커인 것(`core/status.py:377`)을 모두 읽는다: (가) `exit_code` 가 75 인 것(`:432`). (나) `failed` 인 것은 같은 sha 를 `--pool mac2` 로 다시 내 견준다(첫 주만. 그 뒤로는 사람이 이미 다시 냈고 초록이 나온 것만 센다). 한 주 뒤 워커별 개수, E12 의 (a)~(d), `@local` 이 집은 개수, [오너 기기]와 [빌드 머신]의 `running` 이 겹친 쌍의 수를 오너에게 보인다(LC55 · LC56 · LC58). **덜어 준 것이 없으면**(켠 뒤 한 주의 E12 (d)가 기준선의 (d) 이상) 보고가 (a) · (b)가 올랐으면 Q3 의 d 를, 아니면 S8 을 권한다. 한 주는 표본이 작다고 보고에 적는다 | **멈춤 규칙(결정 771, Q10 의 a)**: (가) 나 (나) 가 하나라도 있으면 같은 날 안에 (1) **서버 쪽 되돌림**: 오너가 운영 프리셋에서 S7 이 더한 2단계 키만 지우고 `rcm reload --dry-run` 뒤 `rcm reload` 한다 — [오너 기기]에 접속하지 않고 1단계로 돌아간다 (2) 그 잡이 걸린 PR 은 `rcm run rcm-ci --pool mac2 --source git_ref --ref <branch>` 로 다시 낸다 (3) [오너 기기]에서 `--preflight` 를 돌려 까닭을 고친다 (4) `--preflight` 가 0 이 되고 `--pool linux` 로 낸 한 번이 [빌드 머신]의 초록과 같으면 2단계 키를 되돌린다. [오너 기기]에 닿을 수 있으면 (1) 대신 `worker.toml` 에 `accept_any = false` 를 적고 워커를 다시 시작해도 된다. 두 번 되풀이되면 S8 의 1번 |

#### 4.5.7 PR 코드의 격리

PR 코드를 따로 격리하는 장치는 더하지 않는다(결정 762, Q8). [오너 기기]의 워커는 루트 없는 컨테이너에서 돈다. 같은 저장소의 PR 만 제출되고(포크 가드, LC10), [빌드 머신]도 같은 코드를 자기 실제 홈에서 돌린다.

### 4.6 이 명세가 건드리는 얼린 계약(결정 765)

| 계약 | 바뀌나 | 까닭 |
|---|---|---|
| `schema_version`(`/api/status`) · DB 버전 · 마이그레이션 | 안 바뀐다 | 서버 코드를 안 고친다 |
| 와이어(요청 · 응답 본문, 워커 프로토콜, `/api/health` 기능 키) | 안 바뀐다 | 같다 |
| `rcm` 종료 코드 · 명령 · 플래그 | 안 바뀐다 | 같다 |
| `.rcm/ci.toml` 키 · 템플릿 세 스크립트 | 안 바뀐다 | 결정 758 |
| 커밋 상태 글(`rcm job N running`, `rcm job N passed…`, `same files as …`, `documents only since …`) | 안 바뀐다 | [빌드 머신] 길의 바이트가 그대로다(LC33). 조상 판정은 이 글을 읽는다 |
| 새 상태 글 `rcm job N unavailable at tools`(state `error`) | 더한다 | Linux 길의 75 에서 토큰이 있을 때만 올라간다. 조상 판정의 두 꼴에 맞지 않고 `success` 가 아니다(LC48) |
| `scripts/ci/rcm-ci.sh` 의 종료 코드 | 더한다: 75 = 이 머신이 못 돌렸다 | 넷이다: 새 도구 검사(Linux 길), `--preflight` 가 도구나 판이 모자라다고 볼 때(Linux 에서만), 상태만 올리는 실행이 토큰을 못 읽을 때, 런처가 설치된 스크립트를 못 찾을 때. 그 밖의 모든 실패는 두 기기 다 1 이다. [빌드 머신]에서 75 가 나올 수 있는 것은 뒤의 둘이다(결정 754) |
| [빌드 머신](Mac 길)에서 바뀌는 것 | 넷(§4.3 의 표): `uname` 한 번 · `--preflight` 인자 · 토큰 없는 `mutcheck=only` 의 75 · 런처의 75 | 상태 글 · 계획 · 단계 이름 · 종료 1 은 안 바뀐다(LC33). `umask 022` · PATH 앞의 `$HOME/.local/bin` · 도구 검사는 Linux 길에만 있다 |
| `scripts/ci/rcm-ci.sh` 의 인자 | 더한다: `--preflight` | 체크아웃 없이 도구만 본다. 잡은 인자 없이 돈다 |
| `scripts/ci/rcm-ci.sh` 의 환경 변수 | 안 바뀐다 | `RCM_CI_PYTHON` · `RCM_CI_SMOKE_PYTHON` 의 글자 기본값 그대로, 새 변수 없음. `RCM_CHROME` 은 Linux 길이 내보낸다(읽는 것은 시험) |
| `tools/ci_plan.py` 의 CLI | 더한다: `--anonymous`, 함수 `public_statuses` | 옛 도구는 모르는 깃발이라 2 로 끝나고 계획은 full 이다 |
| 프리셋 예시 · 운영 프리셋 | 예시 파일을 더한다 | 운영 설정은 오너가 적용한다 |

### 4.7 설치된 사본이 둘이 된다

M16 뒤에는 두 기기가 각자 설치한 `rcm-ci.sh` 사본을 돌린다. 둘 다 같은 명령(`CONTRIBUTING.md:131-140`)으로 설치한다. [오너 기기]의 사본이 옛것이어도 닫힌 쪽으로 실패한다. 옛 `fail()` 은 1 과 `failure` 로 끝나므로 얻지 못한 초록을 내지 않는다. 판이 어긋나서 치르는 값은 틀린 빨강이고 틀린 초록은 생기지 않는다. 스크립트의 첫 로그 줄은 그대로 두고 사본의 판을 찍는 줄은 범위 밖이라 더하지 않는다.

## 5. 작업 분할과 병렬

「검사 레인」 칸은 PR 을 머지하기 전에 검증을 얼마나 깊게 하는지를 정한다(`workplan` 스킬 「Lane」).

동시에 짓는 PR 은 셋까지다. PR0 이 머지되면 PR1 이 시작한다. PR2 와 PR3 은 PR1 이 머지된 뒤 함께 시작한다(셋 이하). 머지 차례는 PR0, PR1, PR2, PR3 이다. 머지하기 전에 지금의 `origin/dev` 를 자기 브랜치에 합치고 그 head 에서 `rcm/ci` 를 다시 받는다(합치는 일은 메인 세션, rebase 없음).

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 겹치는 파일과 머지 순서 | 검사 레인(추천 · 까닭) |
|---|---|---|---|---|---|---|---|
| PR0 | `docs/m16-rcm-ci-on-linux-pool-workplan`(이 명세 PR) | 이 명세 + `PLAN.md`: 머리 줄 v2.24, v2.24 문단, M16 마일스톤 항목(M15 항목 `PLAN.md:690` 뒤), 결정 범위 줄(`PLAN.md:813` 에 「748~772 는 M16 명세 §11」). 결정 페이지의 답이 기본값과 다르면 글은 답을 따른다 | 결정 페이지 답 | 0 | — | `PLAN.md` 를 여는 다른 명세 PR 과 → 늦게 머지하는 쪽이 dev 를 받는다 | —(명세 PR) |
| PR1 | `feat/rcm-ci-script-runs-on-linux` | §4.3: Linux 길(`uname` · `RCM_CI_PYTHON` 으로 가른다; 변수 `PORTABLE`), PATH 맨 앞의 `$HOME/.local/bin`(결정 772), 새 조용한 검사 `tools`(종료 75, 토큰이 있으면 `error`; 판까지: Python 3.11 · 3.14, node 22 계열, gitleaks 8.19 이상; `env` 는 경로가 `/usr/bin/env` · `/bin/env` 인가; cargo 와 cc 는 Rust 시험이 돌거나 `mutcheck` 가 도는 `full`), PATH 에서 인터프리터와 Chrome 찾기, `--preflight`, Linux 길에서만 `umask 022`, 상태만 올리는 실행의 75. Mac 길에서 바뀌는 것은 넷(§4.3)뿐이다. 기존 시험은 한 줄도 안 고친다. 감시기 중계가 풀 `linux` 잡에 그대로 맞는지 잠그는 시험(코드 변경 없음) | PR0 머지 | 1 | — | `scripts/ci/rcm-ci.sh` · `scripts/mutcheck.py` · `CHANGELOG.md`. PR1 이 먼저 머지된다. `tests/test_rcm_ci_script.py` 는 아무도 안 고친다 | **full** · 머지를 여는 판정 스크립트를 고친다(틀린 초록 = 되돌릴 수 없는 머지, edge-scope) · 토큰을 다룬다(보안 조건) · 프로세스 · 시그널(워커 끊김, LC4 · LC9 실기) |
| PR2 | `feat/ci-plan-reads-public-statuses` | §4.4: `tools/ci_plan.py --anonymous` 와 `public_statuses`, `rcm-ci.sh` 의 `ask_plan` · `rust_clock` 이 **`PORTABLE=1` 이면서 토큰이 없을 때만** 그 길을 쓴다(Mac 길은 오늘 그대로) | PR1 머지 | 2 | PR3 | `scripts/ci/rcm-ci.sh`(PR1 다음) · `scripts/mutcheck.py` · `CHANGELOG.md`. `tools/ci_plan.py` · `tests/test_ci_plan.py` 는 이 명세에서 PR2 만. PR2 가 고치는 기존 시험 케이스는 없다. `tests/test_rcm_ci_script.py::test_a_gh_that_cannot_post_does_not_change_the_exit_code` 의 `no-token` · `empty-token` 은 그대로 초록이어야 한다(LC53) | **full** · 틀린 건너뛰기는 틀린 초록이다 · 밖(GitHub)에서 읽은 글을 믿는다(보안 조건) |
| PR3 | `docs/rcm-ci-linux-preset-and-install` | §4.5: `examples/preset/rcm-ci-linux.toml`(두 단계 · 런처), `CONTRIBUTING.md` 의 새 절(설치 순서 · 되돌림 · 문 · `rcm machines` 의 `ok` 가 말하지 않는 것)과 고친 문장(F6), `CLAUDE.md` · `AGENTS.md` 의 한 문장씩, `CHANGELOG.md`, 예시의 시험(읽힘 · 런처 · 두 단계의 배치 · 호스트 범위 · `accept_any = false` 워커의 배치, LC57 · 서버 쪽 되돌림의 효과, LC63) | PR1 머지 | 2 | PR2 | `CONTRIBUTING.md` · `AGENTS.md` · `CLAUDE.md` · `CHANGELOG.md` · `scripts/mutcheck.py` 는 더하기만이어도 글자가 겹친다 → PR2 와 먼저 머지되는 쪽이 이기고 다른 쪽은 dev 를 합친다 | **short** · 문서와 예시 파일과 시험뿐, `src/` 변경 없음, 다섯 조건에 안 걸린다. 운영의 안전은 레인이 아니라 오너와 메인 세션이 하는 문 G1 · G2 · S6b 가 진다(§4.5.6). 두 풀의 배치 시험은 가짜 워커의 e2e 로 잠그고, 진짜 기기의 확인은 운영 순서의 몫이다. 런처 argv 는 S4 에서 [빌드 머신]의 모든 PR 실행의 argv 가 된다. 틀리면 모든 PR 이 75 로 멈추므로(G2 가 적용 직후 한 번 본다) 오너가 full 을 고를 수 있다(LANE) |

PR 마다 고치는 파일은 아래와 같다.

| PR | owns | shared(더하기만) |
|---|---|---|
| PR0 | `docs/m16-workplan.md`(새) | `PLAN.md`(머리 줄, v2.24 문단, `:690` 뒤 M16 항목, `:813` 결정 범위 줄) |
| PR1 | `tests/test_rcm_ci_linux_m16.py`(새) · `tests/test_ci_relay_linux_m16.py`(새) · `tests/test_e2e_rcm_ci_linux_m16.py`(새, 시험 서버의 풀 `linux` 시험 워커) | `scripts/ci/rcm-ci.sh` · `scripts/mutcheck.py` · `CHANGELOG.md`. **`tests/test_rcm_ci_script.py` 와 그 장치(대역 · `template` · `ci` · `Checkout`)는 한 줄도 고치지 않는다.** 새 시험은 그 이름을 가져다 쓰고(F44) 시험마다 복사된 `ci.bin` 안에서 대역을 덮어쓴다 |
| PR2 | `tests/test_ci_plan_anonymous_m16.py`(새) · `tests/test_rcm_ci_anonymous_m16.py`(새, 셸 시험; Linux 길의 익명 읽기와 Mac 길의 토큰 없음 둘 다 — LC30 · LC31 · LC51 · LC53) | `tools/ci_plan.py`(`gh_statuses` 곁에 `public_statuses`, `_parser` 의 깃발, `main`) · `tests/test_ci_plan.py`(더하기만) · `scripts/ci/rcm-ci.sh`(`ask_plan` · `rust_clock`, PR1 다음) · `scripts/mutcheck.py` · `CHANGELOG.md`. `tests/test_rcm_ci_script.py` 는 고치지 않는다 |
| PR3 | `examples/preset/rcm-ci-linux.toml`(새) · `tests/test_docs_rcm_ci_linux_m16.py`(새) · `tests/test_e2e_rcm_ci_pools_m16.py`(새; LC16 · LC17 · LC19 · LC29 · LC36 · LC41 · LC50 · LC57 · LC63) | `CONTRIBUTING.md` · `AGENTS.md` · `CLAUDE.md` · `CHANGELOG.md` · `scripts/mutcheck.py`(해당 없으면 안 건드림) |

문서를 읽는 시험 파일은 `tests/test_docs_*.py` 꼴이라 `tests/doc_readers.txt` 에 줄을 더하지 않는다. `tests/test_e2e_rcm_ci_pools_m16.py` 가 `examples/preset/rcm-ci-linux.toml` 을 읽어도 문서가 아니라 설정 파일이다(`tests/test_linux_checks_job.py` 가 `linux-checks.toml` 을 읽는 것과 같다). 시험이 `CONTRIBUTING.md` 를 읽으면 그 시험은 `tests/test_docs_rcm_ci_linux_m16.py` 안에 둔다. `tests/test_rcm_ci_linux_m16.py` 의 Chrome 이름 시험은 `tests/test_web_browser.py` 를 읽지만 그것은 문서가 아니라 시험 소스라서 `doc_readers.txt` 와 상관이 없다.

운영 순서는 PR 이 아니다. 오너와 메인 세션이 아래 차례로 한다.

| 순서 | 일 | 누가 | 앞서야 하는 것 |
|---|---|---|---|
| S0 | 운영 읽기 E1 · E3 · E5 · E9 · E10 · E11 · E13(읽기 전용). **E12 의 기준선도 지금 읽는다**: 성공한 잡의 로그는 14일 뒤 지워지므로(F49) 미룰수록 읽을 수 있는 기간이 짧아진다 | 메인 세션 | — |
| S1 | 새 `rcm-ci.sh` 를 [빌드 머신]에 설치(`CONTRIBUTING.md` 의 명령, `.bak-` 가 남는다) | 오너 | PR1 · PR2 머지 |
| G1 | 설치 직후 [빌드 머신]의 첫 잡을 본다(§4.5.6, LC40) | 메인 세션 | S1 |
| S2 | [오너 기기]에 §4.5.3 의 순서(스크립트 · Python 3.11 · 3.14 · node 22 · cargo · gitleaks 8.19+ · 고정한 판의 Chrome · `[[repos]]`) | 오너 | PR1 · PR2 머지 |
| S3 | [오너 기기]에서 §4.5.3 의 8번 명령(런처 글 + `--preflight`, 서비스 PATH)을 돌리고 [빌드 머신]에서 같은 런처 글에 `--preflight` 를 붙여 부른다. [빌드 머신]은 오너의 셸이 아니라 `env -i` 와 **서비스의 `HOME` 과 PATH**(E11 · E9 가 읽은 값; 값은 보고에만 적고 레포에는 쓰지 않는다)로 돌린다(R3B4). [오너 기기]는 모든 줄이 `ok` · `exit 0`, [빌드 머신]은 「nothing to check here」(LC44 · LC45) | 오너 | G1 · S2 · PR3 머지 |
| S4 | 1단계 예시(런처 argv 와 `pools`, env 는 그대로)를 운영 `rcm-ci` 에 적용(`rcm reload --dry-run` 이 `argv` · `pools` 만 바뀌었다고 말하는지 보고 `rcm reload`) | 오너 | S3 |
| G2 | 적용 직후 [빌드 머신]의 첫 잡을 본다(§4.5.6, LC43) | 메인 세션 | S4 |
| S5 | `rcm check` · `rcm machines --json` 으로 [오너 기기]의 `rcm-ci` 판정이 `ok` 인지 보고(도구는 이것이 아니라 S3 가 보증한다), 증명 열 번(LC20, **S6 뒤**), 시간 기록 | 메인 세션 | G2 · S6 |
| S6 | #353 머지. 머지하기 **전에** LC27 을 한 번 재고, 머지한 **뒤에** LC28 을 잰다. S5 보다 먼저 한다 | 오너 · 메인 세션 | S2(LC27 은 [오너 기기]에서 잰다) |
| S6b | 2단계 직전의 문(§4.5.6, LC42): E12 기준선 · E13 · E14 가 읽혀 있어야 한다 | 메인 세션 | S5 · S6 · Q9 와 Q10 의 답 |
| S7 | 2단계 켜기(`placement`, `concurrency_group`, `concurrency_scope`), 직후와 한 주 보기(S7w: 첫 한 주의 매 영업일 멈춤 규칙, LC18 · LC55 · LC56 · LC58 · LC63) | 오너 · 메인 세션 | S6b |
| S8 | 되돌리기(§4.5.4): 프리셋 줄을 지우고 `rcm reload`, 필요하면 [오너 기기]의 사용자 영역 설치(`.pre-m16` 복원 포함)와 [빌드 머신]의 `.bak-`. 멈춤 규칙이 적은 `accept_any = false` 도 되돌린다 | 오너 | 언제든 |

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 1 | 결정 페이지 답을 §11 에 옮김 · 명세 PR 머지 · PLAN.md 머리 줄 v2.24, M16 항목, 결정 범위 줄(748~772) | PR0 | — | 대기 |
| 2 | Linux 길 판정과 새 검사 `tools`: Python 3.11 · 3.14 판 번호, node 22 계열 · gitleaks 8.19 이상 · git, `env` 의 경로, cargo 와 cc(Rust 시험이 돌거나 `mutcheck` 가 도는 `full`), Chrome, PATH 맨 앞의 `$HOME/.local/bin`, 종료 75 와 `::rcm::fail::tools`, 계획별 범위, 토큰이 있으면 `error`(LC21 · LC24 · LC25 · LC26 · LC46 · LC47 · LC48 · LC49 · LC54 · LC60 · LC61 · LC62 · LC64) | PR1 | 1 | 대기 |
| 3 | Mac 길은 넷(§4.3)만 빼고 그대로: 기존 시험 한 줄도 안 고침, 도구가 없으면 1, 상태 글 바이트 그대로, `--preflight` 의 Mac 한 줄, `umask 022` 는 Linux 길에서만(LC22 · LC23 · LC33 · LC39 · LC45) | PR1 | 2 | 대기 |
| 4 | 상태만 올리는 실행: 토큰 없으면 75, 있으면 오늘대로, 시운전은 오늘대로, 감시기가 안 낸 잡은 0건(LC6 · LC7 · LC8 · LC52) | PR1 | 2 | 대기 |
| 5 | `--preflight`: Linux 길의 표와 Mac 길의 한 줄(LC44 · LC45) | PR1 | 2 | 대기 |
| 6 | 감시기 중계가 풀 `linux` 잡에 맞음: 행복 경로 · 상태 순서 · 끝 상태 표 · 지연 두 한계 · 새 키 없음 · 포크 가드 · 비밀(LC1 · LC2 · LC3 · LC5 · LC10 · LC11 · LC12 · LC35) | PR1 | 1 | 대기 |
| 7 | 시험 서버 실기(풀 `linux` 시험 워커): 도는 도중에 끊긴 워커의 잡 상태, 새 push 가 도는 잡을 치우는 일(LC4 · LC9. 그 잡이 PR 에 어떤 상태로 보이는지는 LC3) | PR1 | 6 | 대기 |
| 8 | `tools/ci_plan.py --anonymous` · 읽기 실패는 full · 만든 이 계정만 · 조상 판정 불변식(LC13 · LC14 · LC15 · LC30 · LC31 · LC32) | PR2 | PR1 머지 | 대기 |
| 9 | `rcm-ci.sh` 가 **Linux 길이면서** 토큰이 없을 때만 깃발을 쓴다, `rust_clock` 도. Mac 길은 토큰이 없어도 오늘 그대로(LC34 · LC51 · LC53) | PR2 | 8 | 대기 |
| 10 | 예시 프리셋 `rcm-ci-linux.toml`: 읽힘 · 재시도 없음 · 두 단계의 배치 · 호스트 범위 · 판정표 · `accept_any = false` 워커의 배치 · 서버 쪽 되돌림의 효과(LC16 · LC17 · LC19 · LC29 · LC36 · LC41 · LC57 · LC63) | PR3 | PR1 머지 | 대기 |
| 11 | 런처: 스크립트 없는 홈은 75(두 길), 있는 홈은 `exec` 와 인자 전달, 양의 `Linux` 일 때만 세 변수를 지움(LC37 · LC50) | PR3 | 10 | 대기 |
| 12 | `CONTRIBUTING.md` 의 새 절(설치 순서 · 되돌림 · 문 · 판정표가 말하지 않는 것 · `.pre-m16` · 표지 파일 · 서버 쪽 되돌림)과 고친 문장, `AGENTS.md` · `CLAUDE.md`, `CHANGELOG.md`(LC38) | PR3 | 11 | 대기 |
| 13 | S0~S1 과 문 G1(LC40) | — (오너 · 메인 세션) | PR1 · PR2 머지 | 대기 |
| 14 | S2~S4 와 문 G2: [오너 기기] 설치 · `--preflight` · 1단계 적용(LC43) | — (오너 · 메인 세션) | 13 · PR3 머지 | 대기 |
| 15 | S5: 증명 열 번과 시간 기록(LC20; S6 뒤) | — (메인 세션) | 14 · 16 | 대기 |
| 16 | S6: #353 머지, 그 전에 LC27 을 한 번, 뒤에 LC28(S5 보다 먼저) | — | #353 머지 · S2 | 대기 |
| 17 | S6b · S7 · S7w: 2단계 직전의 문 · 켜기 · 첫 한 주 보기와 멈춤 규칙(LC42 · LC18 · LC55 · LC56 · LC58 · LC63) | — (메인 세션 · 오너) | 15 · 16 · Q9 · Q10 | 대기 |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 `scenario-author` 의 표(`.verify/handoff/m16/scenarios-LC.md`)로 만들었다. 그 표는 LC1~LC25 와 뺀 줄 셋, 오너에게 물을 질문 아홉으로 되어 있었다. 4판의 표는 LC1~LC58 과 LC60~LC64 다. LC59 는 Q3 의 d 를 고를 때만 표에 든다(아래 「Q3 의 d 를 고를 때만 더하는 것」). 번호를 비워 둔 까닭이다. 작성자의 표에서 온 것은 LC1~LC38 이고 LC39~LC52 는 1라운드 격리 반박(§12.1)에서 생긴 행이라 작성자 표에 없다. LC53~LC58 은 2라운드 격리 반박(§12.1 의 2라운드 표)에서 생긴 행이다. LC60~LC63 은 3라운드 격리 반박(§12.1 의 3라운드 표)에서 생겼다. LC60 은 R3A8 · R3B2, LC61 · LC62 는 R3B1, LC63 은 R3A4 · R3B1 에서 왔다. LC64 는 마지막 라운드의 RF1 에서 생겼고 같은 라운드에서 LC38 이 바뀌었다. 2라운드에서 바뀐 행은 LC6 · LC9 · LC18 · LC23 · LC30 · LC31 · LC33 · LC34 · LC37 · LC38 · LC50 · LC51 이다. 3라운드에서 바뀐 행은 LC3 · LC4 · LC6 · LC9 · LC18 · LC20 · LC21 · LC23 · LC27 · LC33 · LC38 · LC44 · LC55 · LC56 · LC58 이다. 바뀐 것은 §12.2 에 있다. 한 행은 관찰할 수 있는 결과 하나다.

시나리오 칸 끝의 `(live)` 는 pytest 가 아니라 실기로 증명하는 행이다. 실기는 시험 워커를 띄운 시험 서버이거나 오너의 기기다. `(live)` 행은 LC4, LC9, LC18, LC20, LC27, LC28, LC40, LC42, LC43, LC55, LC56, LC58 열둘이다. LC4 와 LC9 는 PR1 이 시험 서버에서 증명한다. LC18 · LC20 · LC27 · LC28 · LC40 · LC42 · LC43 · LC55 · LC56 · LC58 은 PR 칸이 「운영」인 행이고 오너와 메인 세션이 실제 기기에서 증명한다. PR3 은 short 레인이지만 두 풀의 배치 행(LC16 · LC17 · LC19 · LC29)은 가짜 워커를 쓰는 e2e 로 잠근다. 실제 두 기기가 잡을 다투는 경우(LC18)는 2단계를 켠 뒤의 운영 확인이다.

<!-- scenario-prefix: LC -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| LC1 | [행복 경로] [오너 기기](풀 `linux`)가 같은 저장소 PR 의 head 를 받아 `succeeded` 로 끝낸다. `.rcm/ci.toml` 은 `fallback = "none"` 이다 | 잡이 끝나고 120초를 넘긴 첫 바퀴 뒤 그 sha 의 최신 `rcm/ci` 는 `success` 이고, 올린 계정은 `monocsp` 이며, 설명은 `passed · #<잡 번호> · …` 로 140자 이하다 | 단위: `tests/test_ci_connect_watch.py` 의 rig(가짜 GitHub · 가짜 rcm)에 풀 `linux` 잡 문서를 준다 | PR1 |
| LC2 | [상태 순서] 같은 잡이 `queued` 에서 `running` 을 거쳐 끝나기 전까지 | 잡이 `succeeded` 가 되기 전에 올라간 `rcm/ci` 는 `queued · #N` 과 `running · #N` 둘이고 둘 다 `pending` 이다. `success` 는 하나도 없다 | 단위(같은 rig) | PR1 |
| LC3 | [끝 상태 → 상태 표] [오너 기기]에서 끝난 잡이 `succeeded`, `failed`(종료 1), `failed`(종료 75), `timed_out`, `lost`, `cancelled`(superseded)다. 감시기가 120초 뒤 중계한다 | `success` 는 `succeeded` 에서만 나온다. 나머지는 차례로 `failure` + `failed · #N · <단계>`, `error` + `unavailable · #N · infra at <단계>`, `error` + `unavailable · #N · timed out`, `error` + `unavailable · #N · lost`, `error` + `superseded · #N · by #M` 이다 | 단위(같은 rig, 잡 문서 여섯 종). LC4 · LC9 가 서버 쪽에서 만든 `lost` · superseded 잡이 PR 에서 어떤 상태로 보이는지는 감시기가 낸 잡만 중계되므로 이 행만 본다 | PR1 |
| LC4 | [끊긴 워커] [오너 기기]의 워커 프로세스가 `running` 인 잡의 도중에 죽는다(시험 서버의 풀 `linux` 시험 워커에 `kill -9`, 서버의 `disconnect_grace_seconds` 는 하한으로) (live) | 시한이 지난 뒤 잡의 state 는 `lost` 이고 `rcm wait --job N` 은 종료 3 이다. 시험 워커를 다시 띄워도 그 잡은 `lost` 로 남고 `succeeded` 가 되지 않는다(늦게 온 결과는 `late_result` 로만 보인다) | live: 시험 서버 · 풀 `linux` 시험 워커. `rcm jobs --json` 의 state, `rcm wait --job N` 종료 코드. 감시기도 가짜 GitHub 도 쓰지 않는다 | PR1 |
| LC5 | [옛 설치본] 이 마일스톤이 끝난 레포의 `.rcm/ci.toml` 을 기준 커밋(`3f4be5eb`)의 `rcm_ci_config.parse()` 로 읽는다 | 오류 없이 읽힌다. `.rcm/ci.toml` 은 한 글자도 안 바뀌고 `RCM_KEYS` · `TOP_KEYS` 도 그대로다. 그래서 옛 설치본이 `unknown key(s) in [rcm]` 로 모든 PR 의 상태를 막는 길이 없다 | 단위: 기준 커밋의 파서 사본과 레포의 파일 | PR1 |
| LC6 | [상태만 올리는 실행 · 토큰 없음] `-f mutcheck=only` 로 낸 잡이 `gh` 로그인이 없는 머신에서 돈다. Linux 길(`uname` 대역 `Linux`, `RCM_CI_PYTHON` 비움)과 Mac 길(`RCM_CI_PYTHON` 을 줌) 둘 다 | 두 길 모두 모든 단계가 초록이어도 종료 75 이고 `rcm/mutcheck` 의 `success` 를 올리는 호출은 0건이다. 로그는 상태를 못 올린다고 말한다. Mac 길의 오늘의 0 이 75 로 바뀌는 것은 §4.3 의 넷 가운데 하나이고 이 행이 그것을 잠근다 | 단위: `tests/test_rcm_ci_linux_m16.py`(가짜 도구, `gh` 없음) | PR1 |
| LC7 | [상태만 올리는 실행 · 토큰 있음] 같은 `-f mutcheck=only` 가 토큰이 있는 머신에서 돈다 | 오늘처럼 `rcm/mutcheck` 에 `success` 와 `rcm job N mutcheck passed` 를 올리고 종료 0 이다 | 단위(같은 파일) | PR1 |
| LC8 | [감시기가 낸 적 없는 잡] 사람이 `rcm run rcm-ci` 로 낸 잡(감시기의 `state["shas"]` 에 없다)이 [오너 기기]에서 끝난다 | 감시기는 그 잡의 상태를 0건 올린다(오늘 동작을 잠근다). 문서가 `--pool mac2` 로 내라고 적는다는 것은 LC38 이 본다 | 단위(감시기 rig) | PR1 |
| LC9 | [새 push · 낡은 head] 시험 서버에 2단계 설정(`placement = "any-capable"`, `concurrency_group` 과 `concurrency_scope = "host"`, `supersede = "all"`)을 두고 **풀 `linux` 시험 워커 하나만** 띄운다(풀 `mac2` 워커는 없다). 감시기가 내는 모양대로 `--pool` 없이 첫 잡을 내 그 워커에서 `running` 이 된 뒤 같은 브랜치의 새 커밋으로 둘째 잡을 `--pool` 없이 낸다 (live) | 두 제출이 모두 기본 풀이라 같은 물음이다(`docs/configuration.md` 규칙 8). 옛 잡은 `cancelled`, `cancelled_by = "superseded"`, `superseded_by = <둘째 잡>` 으로 끝난다. 둘째 잡은 그 워커의 비어진 레인에서 `running` 이 된다(살아 있는 워커가 하나뿐이라 정해진 결과다). 옛 sha 에 `error` + `superseded · #N · by #M` 이 오르는 일은 감시기를 거치므로 LC3 가 본다 | live: 시험 서버 · 풀 `linux` 시험 워커 하나. 두 `rcm run … --no-wait` 를 이어서. `rcm jobs --json` 의 state · `cancelled_by` · `superseded_by` · `ran_on`, 시험 워커의 `ps`. 감시기도 가짜 GitHub 도 쓰지 않는다 | PR1 |
| LC10 | [포크 가드] 같은 저장소가 아닌 PR(포크, 지워진 포크, `dependabot[bot]`)의 head | 어느 풀에도 제출되지 않는다: `rcm run` 호출 0건. [오너 기기]가 개인 기기여도 이 가드는 그대로다 | 단위(감시기 rig, `cc.is_fork` 표) | PR1 |
| LC11 | [비밀 · 잡 환경] [오너 기기]에서 도는 `rcm-ci` 잡 | 잡의 환경에 `GH_TOKEN` · `GITHUB_TOKEN` 이 없고, 로그에 `rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다` 가 남고, 가짜 `gh` 의 호출 기록에 GitHub 요청이 0건이다 | 단위: `tests/test_rcm_ci_linux_m16.py`(`gh` 없음) | PR1 |
| LC12 | [비밀 · 어디에도 없음] 감시기 쪽에만 가짜 토큰 문자열을 둔 시험 서버에서 [오너 기기] 잡이 한 번 돈다 | 잡 폴더, `GET /jobs/N`, `rcm jobs --json`, 이벤트, 워커 로그 어디에도 그 문자열이 0건이다(`grep -rF`) | e2e: `tests/test_e2e_rcm_ci_linux_m16.py`(풀 `linux` 시험 워커) | PR1 |
| LC13 | [중계 초록은 조상이 아니다] 어느 커밋의 최신 `rcm/ci` 가 `success` 이고 `monocsp` 가 올렸고 설명이 `passed · #4801 · ALL GREEN abc1234` 다 | `ci_plan.verdict()` 는 초록이 아니라 「전체 실행의 시각을 말하지 않음」을 낸다. 그 커밋과 파일이 같거나 문서만 다른 자식의 계획은 `plan=full` 이고 이유에 그 말이 든다 | 단위: `tests/test_ci_plan_anonymous_m16.py`(`main(statuses=가짜, now=…)`) | PR2 |
| LC14 | [위조한 요약] 잡이 `::rcm::summary::rcm job 9 passed` 를 찍고 `succeeded` 로 끝난다 | 중계된 설명은 `passed · #N · rcm job 9 passed` 이고 `verdict()` 는 이것을 초록으로 치지 않는다. 설명은 140자 이하다 | 단위(같은 파일, 설명 네 종: 맞는 꼴 · 한 글자 다른 꼴 · 140자 넘는 꼴 · 위조 꼴) | PR2 |
| LC15 | [다른 계정의 초록] 최신 `rcm/ci` 가 `success` 인데 `monocsp` 가 아닌 계정이 올렸다 | 조상으로 안 치고 `plan=full`, 이유에 「다른 사람이 올림」이 든다 | 단위(같은 파일) | PR2 |
| LC16 | [오너 기기만 지정 · 꺼짐] 1단계 설정에서 사람이 `rcm run rcm-ci --pool linux` 로 냈는데 풀 `linux` 에 살아 있는 워커가 없다 | 잡은 `queued` 에 남고 사유는 `worker_down` 이며, `rcm run` 이 그렇다고 말한다. 어떤 상태도 `success` 가 아니다 | e2e: `tests/test_e2e_rcm_ci_pools_m16.py`(풀 `mac2` 가짜 워커만 띄움) | PR3 |
| LC17 | [기본 길 · 꺼짐] 2단계 설정에서 풀 `linux` 의 워커가 없고 풀 `mac2` 의 레인이 비어 있다 | 감시기처럼 `--pool` 없이 낸 잡을 `mac2` 워커가 기다림 없이 집어 `running` 이 된다. `worker_down` 사유는 한 번도 안 나온다 | e2e(같은 파일) | PR3 |
| LC18 | [둘 다 비어 있음 · 한 컴퓨터에 하나 · 함께 돈다] 2단계 설정에서 한 PR 을 push 했을 때 [빌드 머신]의 `mac2` 레인과 [오너 기기]가 둘 다 놀고 있다. 그 잡이 도는 동안 다른 PR 을 push 한다 (live) | 첫 sha 의 잡은 정확히 한 개이고 기기도 하나다. 그 sha 의 **마지막** `rcm/ci` 는 Mac 잡이면 `rcm job N …` 꼴, [오너 기기]의 잡이면 `passed · #N · …` 꼴 중 하나뿐이고 N 은 그 한 잡의 번호다(감시기의 `queued · #N` 은 어느 쪽에서나 먼저 올라가는 정상이고 Mac 잡은 `rcm job N running` 을 그 뒤에 올린다). 둘째 PR 의 잡은 같은 컴퓨터(같은 `host_key`)의 첫 잡과 동시에 `running` 이 되지 않고 **다른 컴퓨터가 비어 있으면 그쪽에서 첫 잡과 동시에 `running` 이 된다** | live: 운영 2단계를 켠 뒤 오너의 초안 PR 두 개. `rcm jobs --json` 의 sha 별 잡 수 · `ran_on` · `host_key` · `started_at`/`finished_at`, 상태 목록의 설명 | 운영 |
| LC19 | [1단계 배치] 1단계 예시를 얹은 설정에서 `--pool` 없는 잡과 `--pool linux` 잡을 차례로 낸다 | `--pool` 없는 잡은 풀 `mac2` 워커만 집고 `--pool linux` 잡은 풀 `linux` 워커만 집는다(잡 문서의 pool · worker) | e2e: `tests/test_e2e_rcm_ci_pools_m16.py`(풀이 다른 가짜 워커 둘) | PR3 |
| LC20 | [증명 · 같은 결과] #353 이 머지된 `dev`(S6)에서, [빌드 머신]에서 초록이던 서로 다른 커밋 열 개를 [오너 기기]에서 `rcm run rcm-ci --pool linux … -f plan=full` 로 돌린다. Q7 이 b 이면 열 개는 #353 의 변경 목록에 든 파일을 건드리지 않은 커밋에서 고른다 (live) | 열 개 모두 `succeeded` · 종료 0 이다. 하나라도 다르면 개수를 0 부터 다시 센다(75 는 세지 않고 까닭을 고쳐 다시 돈다). 실행 시간은 기록한다 | live: 오너의 [오너 기기]. 메인 세션이 `rcm jobs --json` 으로 모은다 | 운영 |
| LC21 | [환경 탓의 이름 · Linux 길] `uname` 이 `Linux` 이고 `RCM_CI_PYTHON` 이 비어 있는 실행에서 도구 하나가 이 머신에 없다: `python3.11` · `python3.14` · `node` · `gitleaks` · `git` · `cargo`(Rust 시험이 돌거나 `mutcheck` 가 도는 `full`) · Chrome(`full` 판) | 종료 75 이고 `::rcm::fail::tools` 가 찍히고 요약이 빠진 이름을 모두 댄다. 같은 일이 종료 1 로 끝나지 않는다. 계획이 `reuse` 면 `node` · `python3.14` · `cargo` · Chrome 이 없어도 통과하고, `docs` 면 `cargo` · Chrome 이 없어도 통과한다. 판이 어긋난 경우는 LC61, `cc` 는 LC62 | 단위: `tests/test_rcm_ci_linux_m16.py`(`ci.bin` 의 복사본에서 대역을 지우고 `uname` 대역이 `Linux` 를 답한다, 계획별 표. 시험 호스트의 `/usr/bin` 에 같은 이름의 도구가 있어도 안 보이게 줄인 PATH 로 돈다) | PR1 |
| LC22 | [코드의 실패는 1] 두 기기 어느 쪽에서든 `pytest` 가 빨갛다 | 종료 1 이고 `failure` + `rcm job N failed at pytest` 를 올리려 한다(토큰이 있을 때). 75 가 아니다 | 단위(같은 파일) | PR1 |
| LC23 | [umask] 워커 서비스의 umask 가 0002 다. Linux 길과 Mac 길을 각각 돌린다 | Linux 길은 스크립트가 띄우는 모든 자식(`pytest` 대역 포함)이 umask 022 로 돈다. Mac 길은 자식이 물려받은 0002 그대로 돈다(바뀌지 않는다) | 단위: 대역이 `umask` 를 적는다 | PR1 |
| LC24 | [인터프리터 · 이름으로 찾기] Linux 길에서 `/opt/homebrew/bin/python3.11` 같은 기본 경로를 보지 않고 PATH 의 `python3.11`(3.11)과 `python3.14`(3.14)를 쓴다 | `venv` 는 PATH 의 `python3.11` 로 만들어지고 `smoke` 는 `python3.14` 로 돈다. 로그에 `rcm-ci: python3.11 from PATH: …` 줄과 그 판 번호가 남는다 | 단위(같은 파일, 대역 인터프리터가 어느 경로로 불렸는지 적고 판 번호를 파일 이름에서 답한다) | PR1 |
| LC25 | [사람이 준 값은 안 바뀐다] Linux 에서 `RCM_CI_PYTHON` 에 없는 파일을 줬다(Linux 길이 아니다). PATH 에는 `python3.11` 이 있다 | 도구 검사가 돌지 않고 `venv` 단계가 오늘처럼 1 로 끝나며(`failure at venv`) PATH 의 `python3.11` 은 한 번도 불리지 않는다 | 단위(같은 파일) | PR1 |
| LC26 | [인터프리터 · 판 번호] PATH 의 `python3.11` 이 사실은 3.12 를 가리키거나 `python3.14` 가 3.13 이다 | 종료 75 이고 요약이 찾은 판과 필요한 판을 댄다. 3.12 로 대신 돌지 않는다 | 단위(같은 파일) | PR1 |
| LC27 | [#353 이전] #353 이 머지되지 않은 `dev` 에서 그 변이들의 대상 파일을 건드린 PR 을 [오너 기기]에서 `mutcheck` 한다. S6 에서 머지하기 전에 한 번 잰다 (live) | 못 죽인 변이의 이름이 나오고 종료 1 이며, 같은 커밋이 [빌드 머신]에서는 초록이다. 이것은 코드의 빨강이 아니므로 2단계를 켜지 않는다(결정 761) | live: 오너의 [오너 기기]에서 `scripts/mutcheck.py --changed-since <base> -j 0`. 종료 코드와 살아남은 변이 | 운영 |
| LC28 | [#353 이후] #353 이 머지된 `dev` 에서 같은 PR 을 두 기기에서 `mutcheck` 한다 (live) | 두 기기 다 `mutcheck` 가 초록이고 같은 변이들이 죽는다 | live: 두 기기에서 `scripts/mutcheck.py --list` 와 종료 코드를 견준다 | 운영 |
| LC29 | [판정표] 예시 프리셋(1단계)을 얹은 시험 서버에서 `rcm machines --json` | 풀 `linux` 의 시험 워커에서 `rcm-ci` 는 `eligible`(`other_pool` 은 더 안 나온다)이고, `rcm-ci` 가 `sample = false` 라 시운전 증명(`trial_needed`)을 요구하지 않는다 | e2e: `tests/test_e2e_rcm_ci_pools_m16.py`(`rcm machines --json` 의 프리셋 × 워커) | PR3 |
| LC30 | [토큰 없는 계획 · 익명] **Linux 길**(`uname` 대역 `Linux`, `RCM_CI_PYTHON` 비움)이고 토큰이 없는 머신에서 문서만 바뀐 PR 의 잡이 돈다. 조상의 초록은 [빌드 머신]이 올린 `rcm job N passed` 다 | 로그에 `== plan docs` 가 찍히고 문서 단계만 돈다. `tools/ci_plan.py` 는 `--anonymous` 로 불렸고 `gh` 는 한 번도 불리지 않았다 | 단위: `tests/test_rcm_ci_anonymous_m16.py`(가짜 `gh` 없음, 대역 공개 상태 읽기) | PR2 |
| LC31 | [익명 읽기 실패] 같은 Linux 길 머신에서 공개 상태 읽기가 거절(HTTP 403)되거나 닿지 않는다 | 계획은 `full` 이고 이유가 읽지 못했음을 말한다. `reuse` 나 `docs` 가 되지 않는다. Rust 시험도 돈다(`== rust runs · …`) | 단위(`tests/test_rcm_ci_anonymous_m16.py` + `tests/test_ci_plan_anonymous_m16.py`) | PR2 |
| LC32 | [dev push 가 오너 기기로 간 뒤] `push = ["dev"]` 잡이 [오너 기기]에서 돌아 `dev` 끝의 `rcm/ci` 가 중계된 초록이다. 그다음 PR 의 잡을 돌린다 | 그 PR 의 계획은 `dev` 끝을 조상으로 못 치고 더 오래된 초록을 찾거나 `plan=full` 이다. `rust_clock` 은 못 읽고 Rust 시험이 돈다. 틀린 건너뛰기는 없다 | 단위: 가짜 상태에 `passed · #N · …` 를 둔다 | PR2 |
| LC33 | [Mac 길 보존 · 글] `uname` 이 `Darwin` 이거나 `RCM_CI_PYTHON` 을 준 **토큰 있는** 실행의 `reuse` · `docs` · `full` · 실패 판 | 상태가 오늘과 바이트까지 같다: `pending rcm job N running`, `success rcm job N passed[ · rust skipped: no rust change · rust last <시각>][ · reran N flaky: …]`, `documents only since <sha8> · full <시각> · rcm job N`, `same files as <sha8> · full <시각> · rcm job N`, 실패는 `failure rcm job N failed at <STEP>`. `RCM_TRIAL=1` 이면 아무것도 안 올린다. 새 로그 줄(`tools` · `from PATH` · `preflight`)이 하나도 없다. Mac 길에서 바뀌는 넷(§4.3)은 상태 글에 닿지 않는다. `tests/test_rcm_ci_script.py` 는 한 줄도 안 바뀌고 그대로 초록이다 | 단위: 고치지 않은 `tests/test_rcm_ci_script.py` + `tests/test_rcm_ci_linux_m16.py`(`uname` 대역이 `Darwin`) | PR1 |
| LC34 | [토큰 있는 계획] 토큰이 있는 머신의 계획(Linux 길과 Mac 길 둘 다) | `ci_plan.py` 가 `--anonymous` 없이 불리고 `gh api` 로 읽는다. `rust_clock` 도 같다 | 단위: 가짜 `gh` 의 호출 기록 | PR2 |
| LC35 | [중계 지연의 위아래] 잡이 [오너 기기]에서 끝났는데 알림 훅이 안 올렸다 | 끝난 뒤 120초까지는 아무 상태도 안 올라가고 그동안 `running · #N` 이 최신이다. 120초를 넘긴 첫 바퀴에 `success` 나 `failure` 가 한 번 올라가고 그다음 바퀴에는 더 안 올라간다 | 단위: 주입한 시계로 `finished_at + 120` 초와 `+121` 초 바퀴(`HOOK_GRACE_SECONDS`) | PR1 |
| LC36 | [예시 프리셋] `examples/preset/rcm-ci-linux.toml` 의 1단계와 2단계를 차례로 시험 서버 설정에 합친다 | `load_server_config` 가 경고 없이 읽고, 합친 프리셋은 `[presets.retry]` 를 갖지 않으며 `sample = false` 와 `supersede = "all"` 을 그대로 지니고 `[presets.env]` 와 `requires` 를 바꾸지 않는다 | 단위: `tests/test_e2e_rcm_ci_pools_m16.py`(`tests/test_linux_checks_job.py` 가 `linux-checks.toml` 을 읽는 꼴) | PR3 |
| LC37 | [런처 · 스크립트가 없는 기기] 예시의 argv 런처(TOML 의 `'''` 글을 `tomllib` 으로 읽어 꺼낸다)를 `$HOME/.config/rcm/scripts/rcm-ci.sh` 가 없는 홈에서 돌린다. `uname` 대역이 `Linux` 인 곳과 `Darwin` 인 곳 둘 다 | 두 곳 모두 종료 75 이고 `::rcm::summary::` 가 설치되지 않았다고 말한다. 127 이 아니다. 스크립트가 있는 홈에서는 그 스크립트를 인자(`--preflight`)와 함께 `exec` 한다 | 단위: 임시 홈 둘로 런처 글을 `bash -c` 로(argv 의 끝 `rcm-ci` 가 `$0` 이다) | PR3 |
| LC38 | [문서 · 이름] M16 의 문서 · 예시 · 상태 글 | `CONTRIBUTING.md` 의 「only the Mac's job may post it」이 고른 답과 모순이 없게 바뀌고, 손으로 낼 때는 `--pool mac2` 로 내라고 적힌다. 새 절에 설치 순서 **여덟** 단계와 되돌림 목록과 문(G1 · G2 · S6b · S7w)이 있다. 설치 순서에는 node · cargo · gitleaks 의 명령이 있고, node(`NV=`)와 gitleaks(`GV=`)와 6번의 Chrome(`chrome@`)은 판이 점으로 이은 숫자로 글자로 적혀 있다(`stable` · `latest` · `latest-v22.x` · `releases/latest` 가 아니다). 쓰기 전에 옛 항목을 `.pre-m16` 으로 옮기는 `save` 와 7번의 `worker.toml` 사본이 있고, uv 와 rustup 은 표지 파일이 있을 때만 지운다고 적힌다. 2번은 `UV_INSTALL_DIR` 로 uv 를 `~/.local/bin` 밖에 깐다. 8번은 명령이다(런처 글 + `--preflight`, `env -i`). 되돌림 목록에 `.pre-m16` 복원과 uv 설치 스크립트가 더했을 수 있는 셸 프로필 줄과 `~/.local/share/uv`, `~/.cache/uv`, `~/.npm`, `~/.cargo`, `~/.rustup` 이 있고 `[[repos]]` 의 번호는 7번이다. 「`rcm machines` 의 `ok` 는 스크립트와 도구를 보증하지 않는다 · `--preflight` 로 본다」, 「한 PR 에 `infra at tools` 가 보이면 `--pool mac2` 로 다시 내고 `--preflight` 를 돌린다」, 멈춤 규칙(첫 걸음은 서버 쪽 되돌림, 둘째는 `accept_any = false`)이 적힌다. 새 절의 런처 글이 예시 파일의 것과 글자까지 같다. 공개 저장소의 문서 · 예시 · 상태 글에 [오너 기기]의 워커 이름이나 호스트 이름이 없다 | 단위: `tests/test_docs_rcm_ci_linux_m16.py`(문서 잠금) + 메인 세션의 개인정보 패턴 grep | PR3 |
| LC39 | [Mac 길 · 없는 도구는 1] `uname` 대역이 `Darwin` 이고 `node` 가 없다. 같은 시험을 `uname` 이 실패하는 대역으로도 돈다 | 종료 1 이고 `failure rcm job 77 failed at node` 를 올리려 한다. 75 가 아니고 `::rcm::fail::tools` 도 `from PATH` 줄도 없다(결정 754) | 단위: `tests/test_rcm_ci_linux_m16.py` | PR1 |
| LC40 | [S1 뒤 첫 잡] 새 `rcm-ci.sh` 를 [빌드 머신]에 설치한 직후(프리셋은 그대로) 감시기가 낸 첫 잡 (live) | 그 sha 의 상태 글이 설치 전과 같은 꼴이고(`rcm job N running` → `rcm job N passed…` · `same files as …` · `documents only since …`) 로그에 `tools` · `from PATH` · `preflight` 줄이 없다. 어긋나면 `.bak-` 로 되돌린다 | live: 운영, 메인 세션이 `rcm jobs --json` 과 상태 목록으로 | 운영 |
| LC41 | [2단계 예시 · 호스트 범위] 예시의 2단계를 시험 서버 설정에 합친다 | 합친 `rcm-ci` 는 `placement = "any-capable"`, `concurrency_group = "rcm-ci"`, `concurrency_scope = "host"` 이다. 호스트 범위가 한 컴퓨터 위의 두 풀을 막는다는 것은 기존 시험이 이미 본다(`tests/test_store_m5n.py:475`, `tests/test_queue_m5n.py:456`) | 단위: `tests/test_e2e_rcm_ci_pools_m16.py` | PR3 |
| LC42 | [2단계 직전의 `reload --dry-run`] 운영에 2단계 예시를 얹기 전에 `rcm reload --dry-run` 을 한다 (live) | 바뀐 키가 2단계 키(`placement` · `concurrency_group` · `concurrency_scope`, 1단계의 `pools` 를 지웠으면 그것)뿐이고 아무것도 적용되지 않았다고 나온다 | live: 운영, 메인 세션이 출력을 읽는다 | 운영 |
| LC43 | [런처 뒤 첫 잡] 런처 argv 를 [빌드 머신]도 쓰게 한 직후(S4) 첫 잡 (live) | 그 잡은 풀 `mac2`, 워커 `mac2-worker` 에서 돌고 로그에 `== venv` 가 있다. 시작 몇 초 안에 75 로 끝나지 않는다. 어긋나면 argv 를 되돌린다 | live: 운영, `rcm jobs --json` 의 pool · worker 와 로그 | 운영 |
| LC44 | [`--preflight` · Linux 길] 대역 도구가 다 있는 곳, 하나씩 없는 곳, 3.12 가 `python3.11` 이름으로 있는 곳, node 가 20 이거나 gitleaks 가 8.18 인 곳에서 `rcm-ci.sh --preflight` 를 체크아웃 밖에서 돌린다 | 다 있으면 도구마다 한 줄이 `ok`(찾은 경로와 판이 적힌다)이고 종료 0. 모자라면 빠진 줄이 `missing`(판이 틀리면 찾은 판과 필요한 판)이고 종료 75. 어느 경우에도 `git` · `gh` · 네트워크 호출이 없고 GitHub 에 올라가는 것이 없다 | 단위: `tests/test_rcm_ci_linux_m16.py`(`uname` 대역 `Linux`, 작은 폴더에서) | PR1 |
| LC45 | [`--preflight` · Mac 길] `uname` 대역이 `Darwin` 인 곳에서 `--preflight` | 「build machine path: nothing to check here」 한 줄과 종료 0. 도구 검사 줄이 없다 | 단위(같은 파일) | PR1 |
| LC46 | [Chrome 찾기] Linux 길 `full` 에서 PATH 에 `google-chrome` 대역이 있다 / 네 이름이 모두 없다 | 있으면 pytest 대역이 받은 환경에 `RCM_CHROME` 이 그 대역의 경로로 들어 있다. 없으면 종료 75 이고 요약이 `chrome` 을 댄다. `docs` 판에서는 Chrome 이 없어도 통과한다 | 단위: `tests/test_rcm_ci_linux_m16.py`(pytest 대역이 `RCM_CHROME` 을 적는다) | PR1 |
| LC47 | [Chrome 이름이 시험과 같다] 스크립트의 이름 목록 | `tests/test_web_browser.py` 의 `CHROME_NAMES` 와 순서까지 같다 | 단위: `tests/test_rcm_ci_linux_m16.py`(스크립트와 시험 소스를 읽는다) | PR1 |
| LC48 | [75 가 올리는 것 · 토큰 있음] LC21 의 실행이 토큰이 있는 기기(`gh` 대역에 토큰)에서 돈다. 막히는 곳이 `post pending` 앞인 경우와 뒤인 경우(`node` 가 없는 `docs` 판) 둘 | 그 sha 의 마지막 `rcm/ci` 상태는 `error` 와 `rcm job 77 unavailable at tools` 이고 `pending` 으로 끝난 줄이 없다. 종료 75 | 단위: `tests/test_rcm_ci_linux_m16.py`(`Result.posts`) | PR1 |
| LC49 | [75 가 올리는 것 · 토큰 없음] 같은 실행이 토큰이 없는 기기에서 돈다 | 올라간 상태가 0건이고 종료 75 이며 로그에 `rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다` 가 있다. 감시기가 낸 잡이면 중계가 `error · unavailable · #N · infra at tools` 를 올린다는 것은 LC3 가 본다 | 단위(같은 파일) | PR1 |
| LC50 | [런처 · 변수 지우기] 런처를 `uname` 대역이 `Linux` 인 곳, `Darwin` 인 곳, **`uname` 이 실패하는 곳** 에서 `RCM_CI_PYTHON` · `RCM_CI_SMOKE_PYTHON` · `RCM_CHROME` 이 설정된 환경으로 돌린다 | `Linux` 에서만 `exec` 된 스크립트(대역)가 받은 환경에 세 변수가 없다. `Darwin` 과 `uname` 이 실패하는 곳에서는 세 변수가 그대로 있다(스크립트의 Linux 길 판정과 같은 규칙이다) | 단위: `tests/test_e2e_rcm_ci_pools_m16.py`(런처 글을 `bash -c`, 대역 스크립트가 환경을 적는다) | PR3 |
| LC51 | [익명 `rust_clock` 성공] **Linux 길**이고 토큰이 없는 기기에서 `full` 이고 판정이 「코드가 바뀌었다」이고 바뀐 파일에 Rust 가 기대는 것이 없고, dev 끝의 공개 상태에 7일 안의 전체 실행 초록이 있다 | `== rust skipped · …` 가 찍히고 `rust last <시각>` 이 dev 끝의 시각이다. 읽기가 실패하면(LC31) 돈다 | 단위: `tests/test_rcm_ci_anonymous_m16.py`(공개 읽기 대역) | PR2 |
| LC52 | [시운전 · 토큰 없음 · 상태만 올리는 실행] `RCM_TRIAL=1` 이고 `-f mutcheck=only` 이고 토큰이 없다 | 오늘처럼 아무것도 안 올리고 종료 0 이다(시운전은 올리지 않는 것이 정상이다). 75 가 아니다 | 단위: `tests/test_rcm_ci_linux_m16.py` | PR1 |
| LC53 | [Mac 길 · 토큰 없음 보존] **Mac 길**(`RCM_CI_PYTHON` 을 줌, `uname` 대역 `Darwin`)에서 `gh` 가 `no-token` 이거나 `empty-token` 이다. `plan` 은 `reuse` · `docs` · `full` 셋 | 계획 도구 호출 0건(`PLAN_CALL` 이 단계에 없다)과 `--anonymous` 0건이고 단계는 `FULL` 이며 계획 줄은 `monocsp` 를 말하고(`monocsp 의 gh 토큰을 못 읽어 …`) `reads == 0` 이다. `rust_clock` 도 GitHub 를 읽지 않아 Rust 시험이 돈다. 같은 일을 하는 기존 시험 `tests/test_rcm_ci_script.py::test_a_gh_that_cannot_post_does_not_change_the_exit_code` 의 `no-token` · `empty-token` 은 고치지 않은 채 초록이다 | 단위: `tests/test_rcm_ci_anonymous_m16.py`(`Checkout` 을 가져다 쓴다, F44) + 고치지 않은 기존 시험 | PR2 |
| LC54 | [cargo · 변이 시험] Linux 길 `full` 에서 Rust 시험은 건너뛰어지지만(`RCM_SKIP_RUST`) `MUTCHECK_MODE` 가 `changed` 이고 cargo 가 PATH 에 없다. 같은 일을 `mutcheck=off` 와 `mutcheck=only` 로도 | `changed` 는 종료 75 이고 요약이 `cargo` 를 댄다(`mutcheck` 단계에 가서 1 로 끝나지 않는다). `off` 는 통과한다. `only` 는 `venv` 앞에서 75 이고 `cargo` 와 `chrome` 이 이름에 든다 | 단위: `tests/test_rcm_ci_linux_m16.py`(`cargo` 대역을 지운다) | PR1 |
| LC55 | [중계 초록의 비용 · 빌드 머신] 2단계를 켠 뒤 한 주 동안과 켜기 전 4주(기준선, 읽을 수 있는 만큼)의 `rcm-ci` 잡을 기기별로 센다 (live) | 각 기간에 대해 아래가 보고에 있다: (a) 성공한 잡의 계획 종류별 개수와 비율(`summary` 가 `SAME FILES AS` · `DOCS ONLY GREEN` · `ALL GREEN`), (b) 계획 줄이 `== plan full · 파일이 같거나 문서만 다른 조상 가운데 초록이 없다` 로 시작하는 잡의 수와 그 가운데 사유 첫 항목이 `전체 실행의 시각을 말하지 않음` 인 잡의 수(중계 초록 때문임이 확실한 하한. 로그가 남은 기간만), (c) `Rust 시험이 돈 full` 의 비율, (d) [빌드 머신]이 돈 `rcm-ci` 잡의 시간 합을 그 기간의 전체 `rcm-ci` 잡 수로 나눈 값. 켠 뒤의 (d)가 기준선의 (d) 이상이면 덜어 준 것이 없다: 보고는 (a) · (b)가 올랐으면 Q3 의 d 를, 아니면 S8 을 오너에게 권한다. 한 주는 표본이 작다고 보고에 적는다 | live: 운영, 메인 세션이 `rcm jobs --json`(`summary` · `started_at` · `finished_at`)과 잡 로그의 `== plan` 줄을 읽는다(읽기 전용) | 운영 |
| LC56 | [오너 기기가 함께 돈다] 2단계를 켠 한 주 안에, `rcm-ci` 잡 하나가 `running` 인 동안 다른 `rcm-ci` 잡이 제출된 일(겹칠 기회)이 있다 (live) | 그런 일이 있으면 그 둘은 서로 다른 컴퓨터에서 같이 `running` 이 된다: 한 잡의 `ran_on` 은 [오너 기기]의 워커이고 다른 잡은 [빌드 머신]의 레인이며 두 잡의 `host_key` 가 서로 다르다. 한 주 동안 그런 일이 없었으면 이 행은 「해당 없음」으로 보고하고 LC18 의 초안 PR 둘이 그 기회를 만든다. 기회가 있었는데 같이 돌지 않았으면 보고가 `host_key`(E14)를 원인 후보로 적는다 | live: 운영, `rcm jobs --json` 의 `ran_on` · `host_key` · `created_at` · `started_at` · `finished_at` | 운영 |
| LC57 | [멈춤 규칙 · 효과] 시험 서버에 `any-capable` 프리셋과 풀 `linux` 시험 워커(`accept_any = false` 로 시작)와 풀 `mac2` 시험 워커가 있다. `--pool` 없는 잡과 `--pool linux` 잡을 차례로 낸다 | `--pool` 없는 잡은 풀 `mac2` 워커가 집고 풀 `linux` 워커는 한 번도 집지 않는다. `--pool linux` 잡은 풀 `linux` 워커가 집는다 | e2e: `tests/test_e2e_rcm_ci_pools_m16.py`(풀이 다른 가짜 워커 둘, 워커 설정 `accept_any = false`) | PR3 |
| LC58 | [멈춤 규칙 · 지켰나] 2단계를 켠 첫 한 주의 매 영업일(Q10 의 a. b 면 그 뒤에도) (live) | 그날 읽은 [오너 기기]의 `rcm-ci` 잡에 종료 75 인 것이 없고, 같은 sha 를 `--pool mac2` 로 다시 냈을 때 초록이 나온 실패 잡도 없다. 있었으면 같은 날 안에 (1) 프리셋에서 2단계 키가 지워지고 `rcm reload` 가 됐고 그 뒤 `--pool` 없이 낸 `rcm-ci` 가 [오너 기기]에서 돈 적이 없으며 (2) 그 PR 이 `--pool mac2` 로 다시 나갔다. 보고에 매일의 수가 있다 | live: 운영, `rcm jobs --json` 의 `ran_on` · `exit_code` · `failed_step` · `created_at`(메인 세션 · 읽기 전용) | 운영 |
| LC60 | [PATH 순서 · 옛 시스템 node] Linux 길 `docs` 판에서 시스템 쪽 PATH(`ci.bin`)의 `node` 대역이 18 계열을 답하고 `$HOME/.local/bin/node` 대역이 22 계열을 답한다. 둘째 실행은 `$HOME/.local/bin` 에 `node` 가 없고 시스템의 18 계열뿐이다 | 첫째는 `node` 단계가 `$HOME/.local/bin` 의 것으로 불리고(대역이 자기 경로를 적는다) 도구 검사가 통과하며 로그의 `node from PATH` 줄이 그 경로와 22 계열을 댄다. 둘째는 종료 75 이고 요약이 `node` 와 찾은 판 18 과 필요한 판 22 를 댄다 | 단위: `tests/test_rcm_ci_linux_m16.py`(시험마다 임시 `HOME`: `tests/test_rcm_ci_script.py:387-391`) | PR1 |
| LC61 | [도구의 판 · node · gitleaks] Linux 길에서 `node` 대역이 20 계열을 답한다 / `gitleaks` 대역이 8.18 을 답한다 / `gitleaks` 대역이 판을 읽을 수 없는 글을 찍는다 / 둘 다 맞는 판(22 계열 · 8.19)이다 | 앞의 셋은 종료 75 이고 `::rcm::fail::tools` 가 찍히고 요약이 도구 이름과 찾은 판(읽지 못했으면 「판을 못 읽음」)과 필요한 판을 댄다. 맞는 판은 통과한다. `reuse` 판에서는 node 가 20 계열이어도 통과하고 gitleaks 8.18 은 `reuse` 에서도 75 이다 | 단위: `tests/test_rcm_ci_linux_m16.py`(판을 답하는 대역) | PR1 |
| LC62 | [cc] Linux 길 `full` 에서 Rust 시험이 도는 판(또는 `mutcheck` 가 도는 판)인데 PATH 에 `cc` 가 없다. 같은 일을 `docs` 판과 `reuse` 판으로도 | Rust 시험이 도는 판은 종료 75 이고 요약이 `cc` 를 댄다(`cargo` 대역이 있어도). `docs` 와 `reuse` 는 `cc` 가 없어도 통과한다 | 단위: `tests/test_rcm_ci_linux_m16.py`(시험 호스트의 `/usr/bin/cc` 가 안 보이게 줄인 PATH: `tests/test_linux_checks_job.py:37` 의 `BASICS` 꼴) | PR1 |
| LC63 | [멈춤 규칙 · 서버 쪽 되돌림] 시험 서버가 2단계 설정(`placement = "any-capable"`, `concurrency_group` 과 `concurrency_scope = "host"`, `pools = ["linux"]`)으로 떠 있고 풀 `linux` 시험 워커와 풀 `mac2` 시험 워커가 있다. 설정에서 2단계 키 셋만 지우고 서버를 다시 시작하지 않은 채 reload 한다(`POST /reload`) | reload 뒤 `--pool` 없이 낸 잡은 풀 `mac2` 워커가 집고 풀 `linux` 워커는 집지 않는다. `--pool linux` 로 낸 잡은 풀 `linux` 워커가 그대로 집는다. 두 워커를 다시 띄우지 않았다 | e2e: `tests/test_e2e_rcm_ci_pools_m16.py`(`POST /reload`, 가짜 워커 둘. 앞선 예 `tests/test_e2e_m5n.py:391`) | PR3 |
| LC64 | [uv 의 env 가 가림] Linux 길에서 `$HOME/.local/bin/env` 에 가짜 `env` 가 있다. 나머지 도구는 다 맞는 판이다 | 종료 75 이고 `::rcm::fail::tools` 가 찍히며 요약이 빠진 이름에 `env` 를 넣는다. 어느 계획에서도 초록으로 끝나지 않는다 | 단위: `tests/test_rcm_ci_linux_m16.py`(시험마다 임시 `HOME`, `$HOME/.local/bin/env` 대역) | PR1 |

표 아래의 줄은 뺀 경계다.

Excluded (rare): [오너 기기]의 재부팅과 서버 재시작이 같은 순간에 겹친다 · ① · 잃은 잡은 다시 낼 수 있어 되돌릴 수 있고 잃은 잡 자체는 LC4 가 본다. `git log -i --grep=reboot` 에 이 일은 없다
Excluded (rare): [빌드 머신]의 잡과 [오너 기기]의 잡이 같은 sha 에 서로 다른 결과를 같은 초에 올린다 · ② · `ci_plan` 은 같은 초면 `id` 로 가른다(`tools/ci_plan.py:282`)
Excluded (rare): 한 sha 의 상태가 100개를 넘어 중계가 한 쪽 밖으로 밀린다 · ① · 재시도가 폭주하고 중계가 늦어지는 일이 함께 와야 하고 읽는 쪽이 100개 한 쪽만 읽는다는 것은 이미 적혀 있다(`tools/ci_plan.py:264-267`). `git log --grep=per_page` 0건
Excluded (rare): 같은 스크립트를 [빌드 머신]은 옛 판으로, [오너 기기]는 새 판으로 도는 사이에 같은 PR 을 받는다 · ① · 옛 판은 틀린 초록이 아니라 빨강(종료 1)으로 닫히고 되돌릴 수 있다(§4.7)

**Q3 의 d 를 고를 때만 더하는 것.** 아래 둘은 표에 넣지 않았다. 오너가 Q3 에 d 로 답하면 그대로 §7.1 의 표와 §7.2 의 표에 넣는다.

- 행 LC59(PR1, 단위, `tests/test_rcm_ci_linux_m16.py`). 시나리오는 「[오너 기기]의 성공 요약」이고 Linux 길의 `full` 성공 실행을 돌린다. `reuse` · `docs` 도 같은 모양이다. 확인할 결과는 `::rcm::summary::` 의 마지막 줄이 `FULL_RUN_RE`(또는 `SKIPPED_RUN_RE`)에 `fullmatch` 하고 올리려던 상태 글과 같다는 것이다. `tools/ci_plan.py` 는 중계 글 `passed · #N · <그 줄>` 을 여전히 초록으로 치지 않는다(LC13 · LC14).
- 변이 `m16-ci-summary-not-full-run-line`(`scripts/ci/rcm-ci.sh`). 끝 줄이 상태 글이 아니라 옛 `ALL GREEN …` 이 되게 망가뜨린다. 그러면 LC59 가 빨개져야 한다.

이 선택이 닫지 않는 것이 있다. 중계 글을 조상의 근거로 읽는 일은 별도 명세다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

이름은 `m16-` 으로 시작한다. `scripts/ci/rcm-ci.sh` 와 `tools/ci_plan.py` 의 변이는 줄 끝의 닻 없이 `old` · `new` 본문으로 건다. 이미 있는 `m7-trial-posts-status` 가 그렇게 걸려 있다(`scripts/mutcheck.py:24950-24953`). 닻이 붙는 것은 감시기 템플릿의 변이뿐이고 이 명세는 템플릿을 고치지 않는다. `scripts/mutcheck.py:32733` 의 항목과 `templates/rcm_ci_watch.py:1080` 의 닻이 그 예다. 적힌 행의 시험이 빨개져야 한다. 정확한 `old` 와 `new` 는 구현 단계(P2)가 쓴다.

| 이름 | 경로 | 망가뜨리는 것 | 빨개져야 하는 행 |
|---|---|---|---|
| `m16-ci-tools-missing-exits-1` | `scripts/ci/rcm-ci.sh` | `tools` 검사가 75 대신 1 로 끝난다 | LC21 |
| `m16-ci-tools-names-not-listed` | `scripts/ci/rcm-ci.sh` | 요약이 첫 번째로 빠진 이름에서 멈춘다 | LC21 |
| `m16-ci-tools-reuse-needs-full-tools` | `scripts/ci/rcm-ci.sh` | `full` 에만 쓰는 도구 때문에 `reuse` 실행이 거절된다 | LC21 |
| `m16-ci-set-python-falls-back` | `scripts/ci/rcm-ci.sh` | 사람이 준 `RCM_CI_PYTHON` 이 없는 파일이면 PATH 의 `python3.11` 로 바꿔 쓴다 | LC25 |
| `m16-ci-python-minor-unchecked` | `scripts/ci/rcm-ci.sh` | 3.11 자리에 Python 3.12 를 받는다 | LC26 · LC44 |
| `m16-ci-linux-path-also-on-darwin` | `scripts/ci/rcm-ci.sh` | Linux 길 판정이 `uname` 을 안 본다(Mac 길에도 도구 검사) | LC33 · LC39 |
| `m16-ci-linux-path-when-uname-fails` | `scripts/ci/rcm-ci.sh` | `uname` 이 실패해도 Linux 길로 본다(`!= Darwin`) | LC39 |
| `m16-ci-tools-error-not-posted` | `scripts/ci/rcm-ci.sh` | 75 에서 `error` 를 올리지 않는다(`pending` 이 남는다) | LC48 |
| `m16-ci-chrome-not-exported` | `scripts/ci/rcm-ci.sh` | 찾은 Chrome 을 `RCM_CHROME` 으로 내보내지 않는다(브라우저 시험이 선택이 된다) | LC46 |
| `m16-ci-preflight-checks-nothing` | `scripts/ci/rcm-ci.sh` | `--preflight` 가 검사 없이 0 으로 끝난다 | LC44 |
| `m16-ci-umask-022-removed` | `scripts/ci/rcm-ci.sh` | Linux 길에서 `umask 022` 줄이 빠진다 | LC23 |
| `m16-ci-mutcheck-only-silent-green` | `scripts/ci/rcm-ci.sh` | 상태를 올리지 못하는 `mutcheck=only` 실행이 0 으로 끝난다 | LC6 |
| `m16-ci-token-run-uses-anonymous` | `scripts/ci/rcm-ci.sh` | 토큰이 있는데도 `--anonymous` 를 붙인다 | LC34 |
| `m16-ci-rust-clock-anonymous-trusts-failure` | `scripts/ci/rcm-ci.sh` | 익명 `rust_clock` 이 읽기 실패를 시계로 읽는다 | LC31 · LC51 |
| `m16-plan-anonymous-error-not-full` | `tools/ci_plan.py` | 실패한 익명 읽기를 `Unknown` 이 아니라 빈 목록으로 읽는다 | LC31 |
| `m16-plan-anonymous-skips-creator` | `tools/ci_plan.py` | 익명 길이 `creator` 확인을 건너뛴다 | LC15 |
| `m16-plan-anonymous-accepts-relay-text` | `tools/ci_plan.py` | `full_run_at` 이 `passed · #N · …` 를 받는다 | LC13 · LC14 |
| `m16-ci-anonymous-flag-on-mac-path` | `scripts/ci/rcm-ci.sh` | 토큰이 없으면 Linux 길인지 보지 않고 `--anonymous` 를 붙인다(Mac 길도) | LC53 |
| `m16-ci-rust-clock-anonymous-on-mac-path` | `scripts/ci/rcm-ci.sh` | Mac 길의 `rust_clock` 이 토큰이 없어도 공개 상태를 읽는다 | LC53 |
| `m16-ci-tools-cargo-unchecked-when-mutcheck-runs` | `scripts/ci/rcm-ci.sh` | Rust 시험을 건너뛴 `full` 에서 `mutcheck` 가 도는데 cargo 를 보지 않는다 | LC54 |
| `m16-ci-preflight-mac-line-missing` | `scripts/ci/rcm-ci.sh` | Mac 길의 `--preflight` 가 「nothing to check here」 줄 없이 0 으로 끝난다 | LC45 |
| `m16-ci-chrome-names-drift` | `scripts/ci/rcm-ci.sh` | Chrome 이름 목록에서 `chromium-browser` 를 뺀다 | LC47 |
| `m16-ci-trial-mutcheck-only-exits-75` | `scripts/ci/rcm-ci.sh` | `RCM_TRIAL=1` 인 토큰 없는 `mutcheck=only` 도 75 로 끝난다 | LC52 |
| `m16-launcher-missing-script-not-75` | `examples/preset/rcm-ci-linux.toml` | 스크립트가 없을 때 75 대신 127 로 끝난다(`exit 75` 를 `exit 127` 로) | LC37 |
| `m16-launcher-drops-args` | `examples/preset/rcm-ci-linux.toml` | `exec` 줄에서 `"$@"` 를 뺀다(`--preflight` 가 전해지지 않는다) | LC37 |
| `m16-launcher-keeps-vars-on-linux` | `examples/preset/rcm-ci-linux.toml` | 세 변수를 지우는 `unset` 줄이 빠진다 | LC50 |
| `m16-launcher-unsets-unless-darwin` | `examples/preset/rcm-ci-linux.toml` | `= Linux` 를 `!= Darwin` 으로 바꾼다(`uname` 이 실패하면 세 변수를 지운다) | LC50 |
| `m16-example-adds-retry` | `examples/preset/rcm-ci-linux.toml` | 예시에 `[presets.retry]` 가 들어온다 | LC36 |
| `m16-ci-umask-on-mac-path` | `scripts/ci/rcm-ci.sh` | `umask 022` 를 Mac 길에도 건다 | LC23 |
| `m16-ci-local-bin-appended-last` | `scripts/ci/rcm-ci.sh` | `$HOME/.local/bin` 을 PATH 맨 앞이 아니라 끝에 붙인다 | LC60 |
| `m16-ci-node-major-unchecked` | `scripts/ci/rcm-ci.sh` | node 의 판을 보지 않고 이름만 본다 | LC61 · LC44 |
| `m16-ci-gitleaks-min-unchecked` | `scripts/ci/rcm-ci.sh` | gitleaks 의 판을 보지 않고 이름만 본다 | LC61 · LC44 |
| `m16-ci-version-unreadable-passes` | `scripts/ci/rcm-ci.sh` | 판 글을 읽지 못하면 통과한다 | LC61 |
| `m16-ci-cc-unchecked` | `scripts/ci/rcm-ci.sh` | Rust 시험이 도는 판에서 `cc` 를 보지 않는다 | LC62 |
| `m16-ci-env-shadow-unchecked` | `scripts/ci/rcm-ci.sh` | Linux 길의 도구 검사에서 `env` 의 경로를 보는 줄을 뺀다 | LC64 |

1판의 `m16-ci-tools-checks-docs-run-fully` 는 이름이 망가뜨리는 것과 반대를 말해서 `m16-ci-tools-reuse-needs-full-tools` 로 바꿨다(§12.1 의 A8).

`examples/preset/rcm-ci-linux.toml` 의 변이도 닻 없이 글 파일에 `old` · `new` 로 건다. `examples/install/rcm-install.sh` 의 변이가 앞선 예다(`scripts/mutcheck.py:22814`).

## 8. 개인정보 점검

- M16 은 `dev` 에서 끝난다. `main` 릴리스는 이 마일스톤에 들지 않고 다음 릴리스와 함께 나중에 정한다.
- 그래도 PR 마다 하는 점검이 있다. 공개 파일에는 오너의 기기 이름, 호스트 이름, 사용자 이름, 홈 폴더, 오너 기기의 잡 번호가 없어야 한다. 시험이 단언하는 상태 글에도 기기 이름이 없어야 한다.
- 메인 세션이 레포 밖에 있는 오너의 패턴 파일(`~/.config/rcm-privacy/patterns.txt`)로 아래 파일을 grep 한다(E8): `docs/m16-workplan.md`, `examples/preset/rcm-ci-linux.toml`, `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`, `CHANGELOG.md`, 시험 파일, 커밋 메시지, PR 본문.
- 메인 세션의 grep 대상에 `scripts/ci/rcm-ci.sh` 와 `scripts/mutcheck.py` 에서 더한 줄도 넣는다. 새 설치 순서의 글(`CONTRIBUTING.md`)에는 공개 저장소의 주소(`monocsp/remote_ci_monitor`)와 외부 도구의 공개 주소만 들어 있다. [오너 기기]의 호스트, 사용자, 홈 폴더, 워커 이름은 없다.
- 이 명세는 기기를 [오너 기기]와 [빌드 머신]으로만 부른다. [오너 기기]의 워커 id, 호스트 이름, 경로는 적지 않았다.
- GitHub 계정 `monocsp` 는 `.rcm/ci.toml:13` 과 `scripts/ci/rcm-ci.sh:109` 에 이미 공개되어 있어서 그대로 적었다.
- 하류 프로젝트의 이름, 경로, 프리셋 이름, 잡 번호는 이 명세에 없다. in 파일의 측정과 F37 은 그것들 없이 옮겼다.
- E14 는 [오너 기기]의 `host_key` 가 [빌드 머신]과 같은지(예 · 아니오)와 꼴(해시 · `worker:<이름>`)만 적는다. 값은 쓰지 않는다. E3 가 읽는 `~/.local/bin` 의 기존 항목은 이름만 적고 경로와 사용자 이름은 적지 않는다. E16 의 Chrome · node · gitleaks 판 번호와 설치 명령의 주소는 공개된 것이라 적어도 된다. 서비스의 `HOME` 과 PATH 값은 보고에만 적고 레포의 문서 · 시험에는 쓰지 않는다.
- 결정 188 을 말하는 글에는 하류 프로젝트의 이름을 쓰지 않는다(「[하류 프로젝트]의 레인 둘」).

## 9. 위험

| 위험 | 어떻게 막나 |
|---|---|
| [오너 기기]가 꺼지거나 잠든다 | 제출 때 꺼져 있으면 빈 `mac2` 가 집는다(2단계, LC17). 도는 중에 끊기면 서버의 시한 뒤 `lost` → `error`, 사람이 다시 push 하거나 `--pool mac2` 로 낸다(LC4). 자동 재제출은 이 마일스톤 밖이다 |
| 3.12 만으로 낸 초록이 3.11 이나 3.14 에서 깨질 코드를 통과시킨다 | 새 검사 `tools` 가 3.11 과 3.14 가 아니면 75 로 멈춘다(LC26). 오너가 두 판을 깐다. 3.12 로 가는 길은 오너가 Q4 에서 따로 열어야 한다 |
| [오너 기기]에서 도구가 사라지거나 판이 어긋난 뒤 그 기기가 집는 모든 PR 이 `error · unavailable · infra at tools` 로 멈춘다 | 검사가 판까지 보므로(node 22 계열 · gitleaks 8.19 이상 · cc, 결정 772) 낡은 도구도 몇 초 안에 75 가 된다. 75 는 레인을 곧 비워 먼저 묻는 레인이 다음 PR 도 그 기기에 준다(F50). 스크립트의 75 는 닫힌 실패이고 다시 시도하지 않는다(F29). `requires` 는 기기마다 다른 도구를 못 건다(F41). 막는 것은 `--preflight`(S3, S6b)와 멈춤 규칙(결정 771, Q10)이다. 기본(Q10 의 a)은 첫 한 주 매 영업일 읽고 같은 날 서버 쪽 되돌림(프리셋의 2단계 키 삭제와 `rcm reload`, [오너 기기]에 닿지 않아도 됨)을 하는 것이다. 그 뒤로는 읽는 일이 없고 신호는 PR 의 그 줄이다. 75 가 아닌 1 로 끝나는 어긋남은 스크립트가 못 본다. 첫 주에는 실패한 잡을 [빌드 머신]에서 다시 돌려 견주고(LC58) 그 뒤로는 사람이 의심할 때 본다. 틀린 초록은 생기지 않는다(LC21 · LC61 · LC62 · LC63) |
| 시스템의 옛 node 가 오너가 깐 22 를 가린다 | Linux 길이 `$HOME/.local/bin` 을 PATH 맨 앞에 둔다(결정 772, LC60). 설치 3번이 `node --version` 으로 `v$NV` 를 보인다. `--preflight` 가 찾은 경로와 판을 찍고 판이 22 계열이 아니면 75 다(LC44 · LC61). 변이 `m16-ci-local-bin-appended-last` 가 순서를 잠근다. 대가: `~/.local/bin` 의 다른 실행 파일도 시스템의 같은 이름보다 앞선다(경로가 `--preflight` 에 보인다). uv 의 `env` 는 설치 2번이 `~/.local/bin` 밖에 깔아 그 폴더에 생기지 않는다. 그 폴더에 다른 `env` 가 있으면 도구 검사가 75 로 멈춘다(LC64) |
| [오너 기기]가 반쯤 갖춰졌는데 판정표는 `ok` 라서 PR 을 집는다 | `rcm machines` 의 `ok` 는 스크립트도 도구의 판도 보증하지 않는다(F32). `rcm-ci.sh --preflight` 가 런처와 스크립트와 도구와 판을 한 번에 본다(S3, S6b, LC44) |
| 루트 없이는 [오너 기기]에 Chrome 이 안 뜬다(라이브러리가 모자라거나 컨테이너가 받기를 막는다) | §4.5.3 의 6번이 `ldd` 와 headless 로 확인한다. 안 되면 [오너 기기]는 `full` 을 낼 수 없으므로 증명과 2단계를 하지 않는다. Chrome 이 빠진 채 초록이 되는 길은 없다(LC21 · LC46) |
| 문서만 바뀐 PR 도 [오너 기기]에서 전체를 돌아 느려진다 | 익명 계획(PR2, LC30). 못 읽으면 full 이라 느릴 수는 있어도 틀린 건너뛰기는 없다(LC31). 계획별 비율은 `—`(E4)이며 2단계 뒤 한 주 보고 오너가 본다 |
| 빌드 머신의 감시기가 죽으면 중계도 죽는다 | 이미 있는 위험이다: 감시기가 없으면 제출도 없다. 새 위험이 아니다. 중계 지연은 120~170초다(LC35) |
| 익명 읽기가 시간당 60번 제한에 걸린다 | 걸리면 `full` 이다(LC31). 계획이 부르는 횟수는 몇 번이다 |
| 설치된 사본이 두 기기에서 어긋난다 | 같은 명령으로 둘 다 갱신한다. 옛 판은 빨강으로 닫힌다(§4.7). 새 판 안 깔린 기기는 런처가 75 로 막는다(LC37) |
| #353 이 머지되기 전에 켠다 | 2단계의 선행 조건이다(결정 761, LC27 · LC28). 안 되면 mutcheck 에 걸리는 PR 만 `--pool mac2` |
| 오너의 개인 컴퓨터에서 PR 코드가 돈다 | 같은 저장소의 PR 만 낸다(포크 가드, LC10). 워커는 컨테이너 · 루트 아님(F1). [빌드 머신]과 같은 신뢰이며 추가 격리는 안 한다(결정 762, Q8) |
| 2단계에서 `@local` 레인이 `rcm-ci` 를 집어 하류 게이트의 레인을 쓰거나 [빌드 머신]에서 `rcm-ci` 가 둘 돈다 | `concurrency_scope = "host"` 로 한 컴퓨터에 하나다(결정 766, LC41, 기존 시험 F31). 이것이 막는 것은 **동시 실행의 수**뿐이다. `@local` 이 레인 하나를 쓰는 것 자체는 결정 188 의 장치를 뒤집는 일이고 오너가 Q9 에서 a 로 받아들였다(확정 2026-12-20). b 로 바꾸면 `local_accept_any = false` 다. 프리셋 쪽에서 `@local` 만 빼는 길은 없다(F27). 켠 직후 판정표를 읽고(S7w) 한 주 뒤 `@local` 이 집은 개수를 오너에게 보인다(E5 · E13) |
| 2단계가 [빌드 머신]을 덜어 주지 못한다(먼저 묻는 레인이 가져간다) | 약속은 동시 실행이 늘지 않는 것까지다. 덜어 준 정도는 한 주 뒤 워커별 개수와 [오너 기기]와 [빌드 머신]이 겹쳐 돈 쌍의 수로 잰다(LC56). 안 덜어지면 오너가 알고 2단계를 되돌린다(S8) |
| [오너 기기]의 초록이 조상이 아니라 [빌드 머신]의 `full` 계획이 는다 | 틀린 건너뛰기는 없다(안전한 쪽). 시간만 든다. 크기는 `—` 이고 E12 가 켜기 전 4주(읽을 수 있는 만큼)와 켠 뒤 한 주를 센다(LC55). 켠 뒤 한 주의 [빌드 머신] 잡당 시간이 기준선 이상이면 덜어 준 것이 없으니 오너가 Q3 의 d 를 먼저 고르거나 S8 로 되돌린다. 한 주는 표본이 작다 |
| 한 번 켠 것을 못 되돌린다 | 2단계는 프리셋 한 줄이다. 그 줄을 지우고 `rcm reload`(S8) |
| 런처가 지운 변수를 [오너 기기]에서 쓰려 했다 | 지우는 것은 [빌드 머신]의 세 변수(`RCM_CI_PYTHON`, `RCM_CI_SMOKE_PYTHON`, `RCM_CHROME`)뿐이고 `uname -s` 가 `Linux` 라고 답할 때만이다(LC50). [오너 기기]에서 이것을 따로 주려면 새 명세다 |
| 런처가 [빌드 머신]의 워커 서비스에서 스크립트를 못 찾는다(워커의 HOME 이 설치한 사용자의 HOME 과 다르다) | S3 가 손으로 [빌드 머신]에서 런처를 부르고, G2 가 S4 직후의 첫 실제 잡을 본다(LC43). 어긋나면 argv 를 되돌린다. 읽는 것은 E11 이다 |
| 새 `rcm-ci.sh` 가 [빌드 머신]에서 어긋난다 | Mac 길은 넷의 변경(§4.3) 말고는 그대로다(LC33 · LC39). `umask 022` · PATH 앞의 `$HOME/.local/bin` · 도구 검사는 Linux 길에만 있으므로 서비스의 umask 를 읽을 일이 없다(F56). G1 이 S1 직후의 첫 실제 잡을 본다(LC40). `.bak-` 로 되돌린다 |
| 오너가 [오너 기기]에 까는 순서의 주소가 바뀌었거나 틀렸다 | 메인 세션이 push 전에 모든 주소(uv · nodejs.org · rustup · gitleaks 릴리스 · Chrome for Testing)를 열어 보고 node · gitleaks · Chrome 의 판 번호를 글자로 적는다(E16). 순서의 끝(8번 `--preflight`)이 틀린 것을 잡는다. 이 순서는 plan-lead 가 실행해 보지 못했다 |
| 설치 순서가 오너의 `~/.local/bin` 항목을 덮어쓰거나 되돌림이 그것을 지운다 | 쓰기 전에 `save` 가 옛 항목을 `<이름>.pre-m16` 으로 옮기고 되돌림이 복원한다. uv · rustup 은 이 순서가 깔았을 때만 표지 파일이 있고 되돌림이 표지가 있을 때만 지운다. `worker.toml` 은 사본을 만든 뒤 고친다(§4.5.3 · §4.5.4, LC38). 이 글은 실행해 보지 못했고 E16 이 돌려 본다 |
| uv 설치 스크립트가 셸 프로필을 바꾼다 | `UV_NO_MODIFY_PATH=1` 로 막는다(실행해 보지 못했다). 생겼으면 되돌림 목록이 그 줄들을 적고, uv 가 이 순서 전에 있었으면(표지가 없으면) 건드리지 않는다(§4.5.4) |
| 운영 프리셋을 틀리게 적용한다 | 예시 머리에 순서와 `rcm reload --dry-run` 을 적고, 예시를 읽는 시험이 있다(LC36). 적용은 오너다 |

## 10. 요청서에 돌려줄 것

없다. 요청자가 오너 자신이고 따로 요청서가 없다. M15 §6 #17 의 「대기」를 이 명세가 열었다는 사실은 M15 §13 이 아니라 이 명세의 머리에 적었다.

## 11. 결정 표

결정 번호는 748 부터 772 까지이고 766~770 은 2판에서, 771 은 3판에서, 772 는 4판에서 더했고 4판이 771 의 오너 확인을 ⛔ 로 바꿨다. 「오너 확인」: 확정 = 오너가 글자로 답함, 추천 = 이 명세가 권하는 대로 둠(머지로 승인), ⛔ = 오너가 보고 답해야 함(답 없이 머지할 수 없다). ⛔ 줄의 「정한 것」은 기본값이다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 748 | 범위 | M16 = `rcm-ci` 가 [오너 기기](풀 `linux`)에서도 돌 수 있게 한다. 하지 않는 것: 네이티브 Windows 워커(#354), Flutter 속도, 하류 프로젝트 변경, 운영 설정 · `~/.config/rcm` 편집 | 확정 2026-12-16 (M15 Q11 a) · 방향 확정 2026-12-20 「M16 명세 진행해」 | — |
| 749 | 어떤 실행이 [오너 기기]로 가나 | 두 단계. 1단계: 운영 `rcm-ci` 에 `pools = ["linux"]` 와 런처 argv 를 더한다(사람이 `--pool linux` 로 낸 증명 실행만 거기 간다. **실제 PR 의 부담은 안 옮긴다**). 2단계(증명과 #353 과 S6b 뒤): `placement = "any-capable"`, `concurrency_group = "rcm-ci"`, `concurrency_scope = "host"`(결정 766). 감시기 · `.rcm/ci.toml` 은 안 바뀐다. 버린 안: (b) 감시기가 `--pool linux` 로 고정(새 키 · 감시기 재설치 · 꺼지면 영영 기다림), (c) 필수 아닌 두 번째 Linux 상태만(부담을 안 덜고 새 context 와 중계가 필요), (d) 모든 `rcm-ci` 를 고정(꺼지면 머지가 막힘) | 확정 2026-12-20 (Q1 추천안) | 요청의 「맡겨서 진행해보는」을 두 단계로 나눈다 |
| 750 | 꺼졌을 때 · 끊겼을 때 | 제출 때 꺼져 있으면 기다리지 않고 `mac2` 가 집는다(2단계, 새 코드 없음). 도는 중에 끊기면 서버의 `disconnect_grace_seconds` 뒤 `lost` → `error` · `unavailable · #N · lost`, 자동으로 다시 내지 않는다(새 push 나 `--pool mac2`). 버린 안: 자동 재제출 | 확정 2026-12-20 (Q2 추천안) | 요청에 없음 |
| 751 | 상태를 올리는 길 | 토큰은 [빌드 머신]에만 둔다. [오너 기기] 잡은 아무것도 못 올리고(오늘의 `post()`), 감시기가 끝난 뒤 120초를 넘기면 중계한다. 새 코드 없음. 버린 안: [오너 기기]에 쓰기 토큰, 새 알림 훅 | 추천 | — |
| 752 | 초록의 쓰임 | [오너 기기]의 초록(중계된 `success`)은 머지를 여는 필수 `rcm/ci` 로 센다. 「이미 검사한 파일」의 조상으로는 안 센다(`tools/ci_plan.py:99-108`). 코드를 안 바꾼다. **대가: [빌드 머신]의 `full` 계획이 늘 수 있다(F49, E12 가 잰다).** 버린 안: 중계 글을 `rcm job N passed…` 로 바꾸기(잡이 찍은 글이 계획 도구가 믿는 글이 된다). 줄이는 안은 Q3 의 d(스크립트가 자기 상태 글을 요약의 끝 줄로 찍는다; 읽게 하는 일은 별도 명세) | 확정 2026-12-20 (Q3 추천안) | 요청에 없음 |
| 753 | 같은 검사만 초록 | Linux 길(`uname -s` 가 `Linux` 이고 `RCM_CI_PYTHON` 이 비어 있음)에서만 새 조용한 검사 `tools`: Python 3.11 · 3.14(판 번호까지), git, gitleaks 8.19 이상, `env`(`command -v env` 가 `/usr/bin/env` 나 `/bin/env` 가 아니면 빠진 것으로 본다), node 22 계열, Rust 시험이 돌거나 `mutcheck` 가 도는 `full` 과 `mutcheck=only` 는 cargo 와 cc, `full` 판이면 Chrome(시험이 쓰는 이름 목록에서 PATH 의 첫 것을 `RCM_CHROME` 으로 내보낸다. 스크립트에 Chrome 의 기본 경로는 없다). 판을 읽지 못하면 없는 것과 같다. 하나라도 없거나 판이 모자라면 종료 75 와 `::rcm::fail::tools`, 이름과 찾은 판을 모두 댄다. 찾는 PATH 의 순서는 결정 772. Mac 길은 오늘과 같다. 글자 기본값(`/opt/homebrew/bin/python3.11` · `…3.14`)은 그대로. 사람이 준 `RCM_CI_PYTHON` 은 바꾸지 않는다. 버린 안: 모든 기기에 검사, `RCM_CI_TOOLS` 같은 새 변수, `uname != Darwin`, Chrome 기본 경로, 3.12 로 대신 돌기, `linux_checks.sh` 를 `rcm/ci` 로 쓰기, 이름만 보는 검사(3판) | 확정 2026-12-20 (Q4 추천안) | 요청에 없음 |
| 754 | 종료 코드 | 75 는 넷에서만 나온다: Linux 길의 `tools`, `--preflight` 가 도구나 판이 모자라다고 볼 때(결정 768; Linux 에서만, 잡이 아니라 사람이 부른다), 상태만 올리는 실행이 토큰을 못 읽을 때(결정 756; 두 길 모두), 런처가 설치된 스크립트를 못 찾을 때(결정 759; 두 길 모두). [빌드 머신]에서 75 가 나올 수 있는 것은 뒤의 둘이다. 기존 단계의 실패와 Mac 길의 모든 실패는 종료 1 · `failure` 그대로다. Mac 길에서 바뀌는 것은 넷이고 §4.3 이 전부를 적었다. 기존 시험은 한 줄도 안 고친다 | 추천 | — |
| 755 | umask | 스크립트가 **Linux 길에서만** 시작에서 `umask 022`. 워커 서비스의 0002 가 [오너 기기]의 시험 일곱을 깼다(F4). Mac 길은 서비스의 umask 를 그대로 물려받는다. 버린 안: 두 길 모두에 거는 안(3판. 서비스의 지금 umask 를 읽지 않은 채 [빌드 머신]의 새 파일 모드를 바꾼다, F56) | 추천 | — |
| 756 | 상태만 올리는 실행 | `-f mutcheck=only` 가 상태를 못 올리면(토큰 없음) 종료 75. 토큰이 있으면 오늘 그대로. 손으로 낼 때는 `--pool mac2` 를 문서에 적는다 | 추천 | — |
| 757 | 토큰 없는 계획 | `tools/ci_plan.py --anonymous`: 토큰 없이 공개 저장소의 상태를 읽는다. `rcm-ci.sh` 는 **Linux 길이면서 토큰이 없을 때만** 그 깃발을 쓴다. Mac 길은 토큰이 없어도 오늘 그대로(계획 `full`, `rust_clock` 1)다. 읽기가 막히면 full, `creator` 확인은 그대로. 버린 안: [오너 기기]에 읽기 토큰, 늘 full, 조건 없이 토큰이 없을 때(기존 시험 `no-token` · `empty-token` 이 깨진다) | 확정 2026-12-20 (Q5 추천안) | 요청에 없음 |
| 758 | 감시기 · `.rcm/ci.toml` · 알림 훅 | 안 바꾼다. 새 키 없음. 옛 설치본이 새 키에 걸려 모든 PR 의 상태가 안 오는 길(`rcm_ci_config.py:98-101`)이 없다 | 추천 | — |
| 759 | 운영 프리셋 | 레포는 예시 `examples/preset/rcm-ci-linux.toml` 와 설치 절차(CONTRIBUTING 새 절)만 둔다. 적용은 오너. 내용: 단계별 키, 스크립트를 각 기기의 `~/.config/rcm/scripts/` 에서 찾는 런처 argv(없으면 75, `uname -s` 가 `Linux` 라고 답할 때만 [빌드 머신]의 세 변수를 지우고 인자를 넘긴다), `[presets.env]` 와 `requires` 는 바꾸지 않는다, `[presets.retry]` 없음 | 추천 | — |
| 760 | 증명 | 2단계 전에 [오너 기기]에서 `--pool linux` 로 열 번: [빌드 머신]에서 초록이던 서로 다른 커밋 열 개가 모두 `succeeded` · 종료 0. 하나라도 다르면 처음부터. 75 는 세지 않고 고쳐 다시. 시간 기록 | 확정 2026-12-20 (Q6 추천안) | 요청에 없음 |
| 761 | #353 | 2단계의 선행 조건이다. 코드 PR(PR1~PR3)은 기다리지 않는다. 안 되면 mutcheck 에 걸리는 PR 만 `--pool mac2` | 확정 2026-12-20 (Q7 추천안) | 요청에 없음 |
| 762 | PR 코드의 격리 | 더하지 않는다. [오너 기기]의 워커는 컨테이너 · 루트 아님이고 같은 저장소 PR 만 간다. [빌드 머신]과 같은 신뢰 | 확정 2026-12-20 (Q8 추천안) | 요청에 없음 |
| 763 | 검사 레인 | PR1 full · PR2 full · PR3 short | 확정 2026-12-20 (LANE 추천안) | — |
| 764 | PR 분할과 차례 | §5: PR0 → PR1 → (PR2, PR3) 순으로 머지, 동시에 셋까지, 머지 전에 dev 를 합친다. 운영 순서 S1~S8 은 PR 이 아니다 | 추천 | — |
| 765 | 얼린 계약 | §4.6 의 표: 바뀌는 것은 `rcm-ci.sh` 의 종료 75 · 인자 `--preflight` · 새 상태 글 하나(`unavailable at tools`)와 `tools/ci_plan.py` 의 `--anonymous` · `public_statuses` 뿐이다 | 추천 | — |
| 766 | 2단계의 동시 실행 | `concurrency_group = "rcm-ci"` 에 `concurrency_scope = "host"`: 한 컴퓨터에서 `rcm-ci` 는 한 번에 하나다. [빌드 머신]의 **동시 실행**은 오늘의 풀 `mac2` 한 줄(오늘 그룹이 같다면; E1)보다 늘지 않는다. **이 약속이 말하지 않는 것**: (1) `@local` 이 집으면 하류 게이트 잡의 레인 하나가 그동안 막힌다 — 결정 188(`pool = "mac2"`, 오너 확정 2026-11-20)의 장치를 2단계에서 뒤집는다. (2) [빌드 머신]의 `full` 계획 비율(F49). `@local` 을 프리셋에서 빼는 길은 없으므로 서버 전체의 `local_accept_any = false` 를 더할지는 Q9. 덜어 주는 정도는 한 주 뒤 잰다. 버린 안: 범위 `pool`(기본, [빌드 머신]에서 둘이 돈다), `global`(두 컴퓨터가 서로를 막아 병렬이 사라진다), 서버 `local_accept_any = false` 를 기본으로(서버 재시작 · 다른 any-capable 프리셋에도 걸림) | 확정 2026-12-20 (Q9 추천안) | 요청에 없음. **결정 188 을 뒤집는다**(Q9 a 일 때) |
| 767 | 75 가 올리는 것 | 도구 검사가 막으면 토큰이 있는 기기는 `error` + `rcm job N unavailable at tools` 를 올려 `pending` 을 남기지 않고, 토큰이 없는 기기는 아무것도 올리지 않는다(감시기가 낸 잡은 120초 뒤 중계가 `error · unavailable · #N · infra at tools`). 다시 시도하지 않는다. 조상도 머지도 열지 않는다 | 추천 | — |
| 768 | [오너 기기]가 갖춰졌는지 | `rcm machines` 의 판정표를 믿지 않는다. `rcm-ci.sh --preflight` 가 런처 · 스크립트 · 도구 · 판을 본다(S3, S6b). 오너의 설치 순서는 사용자 영역뿐이고(루트 없음) Python 3.11 · 3.14, 판을 고정한 node 22 와 gitleaks 8.19+, cargo, 고정한 판의 Chrome 을 다 깐다(이미 그 판이면 건너뛴다). 쓰기 전에 `~/.local/bin` 의 옛 항목을 `<이름>.pre-m16` 으로 옮기고 `worker.toml` 은 사본을 만들며 uv · rustup 은 이 순서가 깔았을 때만 되돌림이 지운다. 마지막 8번이 서비스 PATH 로 `--preflight` 를 돌리는 명령이다. 되돌림 목록이 uv 설치 스크립트의 셸 프로필 줄과 캐시까지 적는다. 버린 안: 판정표만 믿기, 새 `rcm` 명령, `chrome@stable` · `latest-v22.x` · `releases/latest` | 추천 | — |
| 769 | 프리셋 env 와 런처 | 프리셋의 `[presets.env]` 는 바꾸지 않는다. 런처는 `uname -s` 가 `Linux` 라고 답할 때만 [빌드 머신]의 세 변수(`RCM_CI_PYTHON`, `RCM_CI_SMOKE_PYTHON`, `RCM_CHROME`)를 지운다. 그래서 새 스크립트를 깔기 전에 env 를 지우는 순서의 함정이 없고 Chrome 의 기본값이 필요 없다. 버린 안: env 에서 세 변수 빼기(§9 의 옛 행) | 추천 | — |
| 770 | 문(gate)과 `requires` | G1(S1 직후) · G2(S4 직후) · S6b(2단계 직전)는 [빌드 머신]의 실제 잡 또는 `rcm reload --dry-run` 과 `--preflight` 를 본다. `requires` 는 기본으로 더하지 않는다(기기마다 다른 도구를 못 건다). E9 가 `python3.11` · `python3.14` 가 [빌드 머신]의 서비스 PATH 에도 있다고 보이면 그 이름만 더할 수 있다(그때는 §11 에 쓴다) | 추천 | — |
| 771 | [오너 기기]가 도구를 잃었을 때의 멈춤 | 2단계에서 [오너 기기]가 도구를 잃거나 판이 어긋나면 그 잡은 몇 초 만에 75 로 끝나 레인이 곧 비므로 먼저 묻는 레인이 다음 PR 도 그 기기에 준다(다시 시도 없음 F29, 기기마다 다른 `requires` 불가 F41). 코드에 워커를 스스로 빼는 장치는 없다(F57). 멈춤 규칙(S7w)의 기본 a: **첫 한 주만** 매 영업일 [오너 기기]에서 돈 `rcm-ci` 잡 가운데 종료 75 인 것과, `failed` 인데 같은 sha 를 `--pool mac2` 로 다시 내 초록이 나온 것을 읽는다. 하나라도 있으면 같은 날 서버 쪽 되돌림(오너가 운영 프리셋에서 2단계 키를 지우고 `rcm reload`; [오너 기기]에 접속하지 않는다), 그 PR 을 `--pool mac2` 로 다시 냄, [오너 기기]를 `--preflight` 로 고침, `--preflight` 0 과 `--pool linux` 한 번이 [빌드 머신]과 같으면 키를 되돌림. [오너 기기]에 닿을 수 있으면 `worker.toml` 의 `accept_any = false` 도 된다. 첫 주 뒤에는 읽지 않고 신호는 PR 에 뜨는 `unavailable · infra at tools` 한 줄이다. 대안은 Q10 의 b(계속 읽기) · c(점검 장치로 자동화, 별도 명세) · d(2단계를 안 켬). 버린 안: `--preflight` 를 잡의 앞 단계로 돌려 실패하면 레인을 쥐는 안(집어 가는 것을 못 막고 PR 이 더 기다린다), [오너 기기]의 cron 이 `accept_any` 를 고치는 자동화(서비스 설정을 고치는 새 장치), `[presets.retry]`(같은 풀에 다시 내고 결함이 가려진다), `failed_step = tools` 만 세기(3판. 판이 어긋나 1 로 끝나는 길을 못 본다) | 확정 2026-12-20 (Q10 추천안) | 오너의 「사람 손 최소」와 부딪힌다. 기본은 첫 주 뒤의 읽기를 없앤다 |
| 772 | Linux 길의 PATH 순서와 도구의 판 | Linux 길은 `$HOME/.local/bin` 을 PATH **맨 앞**에 둔다(시스템의 옛 도구가 설치한 도구를 가리지 못하게. `$HOME/.cargo/bin` 은 오늘처럼 스크립트가 따로 앞에 붙인다). 검사는 판까지 본다: node 22 계열, gitleaks 8.19 이상, Python 3.11 · 3.14, cargo 가 필요한 판에서는 cc 도. 같은 검사 함수를 `--preflight` 가 쓴다. 판을 읽지 못하면 없는 것과 같다. 설치는 node 와 gitleaks 를 판 하나로 고정하고(`NV` · `GV`, E16 이 쓴다) 이미 그 판이면 건너뛴다. 버린 안: PATH 끝에 붙이기(3판), 이름만 보는 검사(3판), `latest-v22.x` · `releases/latest` 처럼 움직이는 주소 | 추천 | — |

### 11.1 오너에게 물을 것

결정 페이지에 올린 질문이다. 위의 계획은 기본값으로 썼다. 답이 기본값과 다르면 §4 의 각 절이 적은 대로 고쳐 넣는다. 검사 레인(LANE) 질문은 다른 질문이 없어도 늘 페이지에 오른다. 오너는 2026-12-20 에 답했다. Q1~Q8 · Q10 · LANE 에는 「추천대로」, Q9 에는 「a: 막지 않음」이고 모두 기본값과 같다.

| id | 질문 | 선택지 | 기본값 | 까닭 |
|---|---|---|---|---|
| Q1 | 어떤 실행을 [오너 기기]로 보내나 | a: 두 단계. 1단계는 사람이 `--pool linux` 로 보낸 증명뿐, 2단계는 `any-capable` 로 rcm 이 빈 기기를 고른다 · b: 감시기가 살아 있을 때 `--pool linux` 로 고정(새 키 + 감시기 재설치) · c: 필수 아닌 두 번째 Linux 상태만 더한다(부담은 그대로) · d: 아무것도 안 맡긴다 | a | 감시기와 `.rcm/ci.toml` 을 안 건드린다(옛 설치본이 새 키에 막히는 길이 없다), 꺼져도 `mac2` 가 집는다. b 는 꺼지면 PR 이 영영 기다린다 |
| Q2 | [오너 기기]가 꺼졌거나 도중에 끊기면 | a: 꺼져 있으면 `mac2` 가 집고, 도중에 끊기면 `lost` → `error`, 사람이 다시 push · `--pool mac2` · b: 도중에 끊긴 잡도 자동으로 `mac2` 에 다시 낸다 | a | b 는 같은 커밋을 두 기기가 돌고 상태 두 계열이 섞이는 새 경로다. 첫 물결에는 손으로 |
| Q3 | [오너 기기]의 초록을 | a: 필수 `rcm/ci` 로는 치되 「이미 검사한 파일」의 조상으로는 안 친다 · b: 조상으로도 친다(중계 글을 `rcm job N passed…` 로 바꿈) · c: 필수로도 안 친다(참고용) · d: a 와 같되 [오너 기기]의 스크립트가 성공할 때 자기 상태 글(`rcm job N passed…` · `same files as …` · `documents only since …`)을 `::rcm::summary::` 의 끝 줄로 찍어 중계 글이 그 글을 담게 한다. `tools/ci_plan.py` 는 그대로이므로 아직 조상이 되지 않고, 읽게 하는 일은 별도 명세(full 레인)다. 행 LC59 와 변이 하나가 PR1 에 는다 | a | 오늘 중계의 동작 그대로이고 코드를 안 바꾼다. 그 대가로 [빌드 머신]의 `full` 계획이 늘 수 있다(F49 · E12 가 잰다). b 는 잡이 찍은 글이 계획 도구가 믿는 글이 되고 3.11 · 3.14 를 거치지 않은 초록이 조상이 될 수 있다. d 는 그 대가를 줄이는 길을 열어 두지만 그것만으로는 아무것도 줄이지 않는다. 한 주 뒤 E12 의 (d)(켠 뒤의 잡당 [빌드 머신] 시간)가 기준선 이상이면 덜어 준 것이 없다는 뜻이고, 보고는 (a) · (b)가 올랐으면 d 를, 아니면 2단계를 되돌리라고 권한다. 고르는 것은 오너다 |
| Q4 | [오너 기기]에 [빌드 머신]과 같은 도구(Python 3.11 · 3.14, node 22, gitleaks 8.19+, cargo 와 cc, Chrome 등)가 없거나 판이 모자라면 | a: 같은 도구가 없거나 판이 모자라면 종료 75 로 멈춘다(오너가 사용자 영역에 깐다. node 와 gitleaks 는 판을 고정한다) · b: 3.12 로 돌고 요약에 적는다(Chrome 은 있으면 쓰고 없으면 브라우저 시험을 건너뛴다) | a | 3.12 초록은 최저 판(`requires-python >=3.11.4`)과 smoke 의 3.14 를 안 거친다. 사용자 영역에 깔면 루트 없이도 된다. 이름만 보면 판이 어긋난 기기가 1 로 끝나 코드 탓처럼 보인다(결정 772) |
| Q5 | 토큰 없는 [오너 기기]의 계획 | a: 공개 상태를 익명으로 읽어 문서만 · 같은 파일 PR 을 짧게 돈다(PR2) · b: 늘 전체를 돈다(PR2 없음) | a | 문서만 바뀐 PR 이 느린 기기에서 전체를 돌면 느려진다. 읽기가 막히면 full 이라 틀린 건너뛰기는 없다 |
| Q6 | 2단계 전의 증명 | a: [빌드 머신]에서 초록이던 서로 다른 커밋 열 개가 모두 같다(`succeeded` · 0), 하나라도 다르면 처음부터, 75 는 고쳐 다시 · b: 다섯 · c: 증명 없이 | a | M7 이 정한 「열 번 같으면 맡긴다」(결정 542)와 같은 규칙이고, 이 기기는 한 번도 초록을 낸 적이 없다(F4) |
| Q7 | #353(Linux 에서 못 잡던 변이 11개)은 | a: 증명(S5)과 2단계를 켜기 전에 머지한다. 증명이 mutcheck 로 빨개지지 않도록 S6 이 S5 보다 먼저다. 코드 PR 은 기다리지 않는다 · b: 머지 안 하고 mutcheck 에 걸리는 PR 만 `--pool mac2`. 증명의 열 개는 #353 의 대상 파일을 건드리지 않은 커밋에서 고른다 | a | 안 머지하면 [오너 기기]에서 코드 탓이 아닌 빨강이 난다(LC27) |
| Q8 | [오너 기기]에서 도는 PR 코드의 격리 | a: 더하지 않는다(컨테이너 · 루트 아님 · 같은 저장소 PR 만) · b: 잡의 홈을 임시 폴더로(`linux_checks.sh` 의 `isolate` 꼴) | a | [빌드 머신]도 같은 코드를 자기 홈에서 돈다. b 는 cargo · 도구 자리를 따로 챙겨야 한다 |
| Q9 | 2단계에서 [빌드 머신] 안의 `@local` 레인(하류 프로젝트의 게이트 잡이 쓰는 레인)이 `rcm-ci` 를 집을 수 있는 것을. 결정 188(M5r, 오너 확정 2026-11-20)은 `pool = "mac2"` 로 「[하류 프로젝트]의 레인 둘을 건드리지 않는다」고 했다. a 는 그것을 뒤집는다 | a: 막지 않는다. 같은 컴퓨터에서 `rcm-ci` 가 한 번에 하나만 돌게 묶는다(`concurrency_scope = "host"`). 188 을 2단계에서 뒤집는 것이고 `rcm-ci` 가 `@local` 에서 도는 동안 게이트 잡이 그 레인을 기다릴 수 있다 · b: **`@local` 을 뺀다**: 서버 설정 `[server] local_accept_any = false` 도 더한다. 188 의 보장을 지키고 `mac2-worker` 와 [오너 기기]만 `rcm-ci` 를 집는다. 서버를 다시 시작해야 하고 다른 `any-capable` 프리셋 전부가 `@local` 에서 안 돈다(E5) · c: 이 질문에 답하기 전에는 2단계를 켜지 않는다 | a | 프리셋 단위로 `@local` 만 빼는 길이 없다(`config.py:164`, `:567`). a 는 오너가 확정한 결정을 뒤집으므로 오너의 답이 있어야 했다. 오너는 2026-12-20 에 「a: 막지 않음」으로 답했다. 오늘도 `rcm-ci` 559개 가운데 96개가 `@local` 에서 돌았다(F3). 그 시기가 `pool = "mac2"` 가 있던 때인지는 `—` 이고(E13) 있던 때라면 188 은 이미 지켜지지 않은 것이다. 켠 뒤 한 주 동안 `@local` 이 집은 개수를 재고(E5) 많으면 b 를 고른다 |
| Q10 | 2단계에서 [오너 기기]가 도구를 잃거나 판이 어긋나 PR 을 잘못 막기 시작하면 누가 어떻게 알아채고 멈추나. 오너가 늘 정해 둔 「사람 손 최소」와 3판의 멈춤 규칙(매 영업일 읽기)이 부딪힌다 | a: **첫 한 주만** 메인 세션이 매 영업일 읽는다(종료 75 로 끝난 잡 · 같은 sha 가 [빌드 머신]에서는 초록인 실패 잡). 그 뒤로는 읽지 않고 PR 에 뜨는 `error · unavailable · #N · infra at tools` 한 줄이 신호다. 멈추는 첫 걸음은 서버 쪽 되돌림(운영 프리셋에서 2단계 키를 지우고 `rcm reload`)이라 [오너 기기]에 닿지 않아도 된다. 둘째 걸음은 닿을 수 있을 때 `accept_any = false` · b: 계속 매 영업일 읽는다(3판의 규칙을 넓힌 것) · c: rcm 의 점검 장치(`checks` 와 `[[probes]]`)로 자동화한다. 사람이 읽지 않는다. 별도 명세가 필요하고 그 명세가 머지되기 전에는 2단계를 켜지 않는다 · d: 2단계를 켜지 않고 1단계에서 멈춘다 | a | 코드에는 워커를 스스로 빼는 장치가 없다(F57). 검사가 판까지 보므로(결정 772) 낡은 node · gitleaks 와 빠진 cc 는 몇 초 안에 75 가 되어 신호가 분명하다. 그러나 75 가 아닌 1 로 끝나는 어긋남(예: 뜨지 않는 Chrome 의 시험 실패)은 스크립트가 못 본다. **a 의 값**: 첫 주 닷새의 읽기와, 그 주에 [오너 기기]에서 실패한 잡마다 [빌드 머신]에서 한 번 더 도는 일이 든다(첫 주만). 오너는 한 일이 없다. 그 뒤에는 어긋남이 생겨도 알려 주는 것이 없다. 오너가 PR 의 그 줄을 볼 때까지 [오너 기기]는 레인이 빌 때마다 먼저 묻는 레인이 될 수 있어서 다음 PR 도 집을 수 있다. 그래서 이미 집은 PR 만이 아니라 그동안 들어오는 PR 도 하나씩 빨갛게 멈출 수 있다(틀린 초록은 아니다). 되돌릴 때 오너가 운영 설정을 고치는 일이 한 번 든다. **b 의 값**: 읽기가 끝없이 든다. **c 의 값**: 새 명세 한 건과 [빌드 머신]의 새 멈춤 길(`checks` 는 풀 프리셋에도 걸려 점검이 `lost` 이면 그 레인의 `rcm-ci` 가 `check failed` 로 기다린다, `docs/configuration.md:2692`, `:2708-2712`)이다. 프로브는 서비스 PATH 로 돈다(`:2366`). 운영에 프로브가 있는지는 `—` 이다(E17). **d 의 값**: [빌드 머신]의 부담이 줄지 않는다 |
| LANE | PR 마다 검사 레인 | PR1 full · PR2 full · PR3 short(대안: PR3 full) | 추천대로 | 판정 스크립트와 읽는 도구는 틀린 초록과 틀린 건너뛰기가 머지를 연다. PR3 은 문서와 예시 파일과 시험뿐이다. 그러나 PR3 의 런처 argv 는 S4 에서 [빌드 머신]의 모든 PR 실행의 argv 가 되어 틀리면 모든 PR 이 75 로 멈춘다. G2 가 적용 직후 한 번 보고 `.bak-` 와 argv 되돌림이 있으므로 short 를 추천하지만 오너가 full 을 고를 수 있다 |

E1~E17 은 오너가 아니라 메인 세션이 읽기 전용으로 채울 바깥 사실이다. 지금 값은 모두 `—` 다. E15 는 4판에서 없어졌다.

| id | 무엇을 어떻게 읽나 | 지금 값 | 이 값에 기대는 것 |
|---|---|---|---|
| E1 | 운영 `rcm-ci` 프리셋의 글. 경로는 파일 이름으로 줄인다. argv(스크립트 경로가 절대 경로인가), env 키(`RCM_CI_PYTHON` · `RCM_CI_SMOKE_PYTHON` · `RCM_CHROME` 이 있는가, 있으면 어느 파일 이름인가), requires, pool, pools, placement, timeout_seconds, concurrency_group 과 범위, supersede, sample, expected_seconds, `[presets.retry]` 가 있는가 | `—` | F8 과 예시 프리셋(§4.5). 레포에는 2026-11-20 의 모습만 있다(`docs/m5r-workplan.md:571-612`). 메인 세션이 읽기 전용으로 읽는다 |
| E1(더함) | E1 이 읽는 것에 더한다: 오늘 `rcm-ci` 에 `concurrency_group` 이 있는가, 있으면 이름과 범위. `mac2-worker` 의 레인 수. `requires` 의 항목들 | `—` | 2단계가 [빌드 머신]의 병렬을 줄이는지(F31), 그룹 이름 |
| E2 | 운영의 `rcm-ci` 에 `[[notify]]` 규칙 `rcm-ci-status`(`templates/rcm_ci_status.py`)가 걸려 있는가. 아무것도 올리지 않은 잡의 중계가 정말 끝나고 120~170초 뒤에 오르는가. 토큰 없는 기기에서 돈 지난 잡이 있으면 그 잡으로 본다. 이름만 적는다 | `—`. 이 명세는 감시기 혼자 중계한다고 보았다(`templates/rcm_ci_watch.py:1089-1108`) | 그 훅이 있었다면 [빌드 머신] 스크립트가 올린 `rcm job N passed` 위에 `passed · #N · …` 를 올려 이미 조상 판정을 깨뜨렸을 것이다. 그래서 아마 없을 것이다 |
| E3 | [오너 기기]의 목록. 이름과 판만 적고 경로와 호스트는 적지 않는다. CPU 코어, RAM, 남은 디스크, node, gitleaks, cargo, python3.11, python3.14, google-chrome 이나 chromium 이 있는가. node · cargo · gitleaks 의 판과 `cc` 가 있는가. **서비스 PATH 의 시스템 node 가 몇 판인가**(R3B2). **`~/.local/bin` 에 이미 있는 항목의 이름**(`save` 가 옮길 것). `worker.toml` 에 이 저장소의 `[[repos]]` 항목이 있는가(`linux-checks` 를 돌린 적이 있다). 오너의 PC 가 밤에 잠들거나 꺼지는가 | `—` | in 파일에는 Python 3.12.3, apt-get, 컨테이너, 루트 아님만 있다. xdist 의 `-n 6`(`rcm-ci.sh:472`)과 설치 단계 S2 가 이 값에 기댄다 |
| E4 | `rcm-ci` 잡 559개를 계획(reuse · docs · full)별로 나눈 비율과 각각의 중앙값 시간. 잡 요약이나 상태에서 읽는다 | `—` | Q5(익명 계획)가 얼마나 값어치가 있는지, 느린 기기에서 full 한 번이 얼마나 걸리는지가 이 값으로 정해진다. 여기서 지어내지 않는다 |
| E5(고침) | 운영에서 `placement = "any-capable"` 인 다른 프리셋의 개수(이름 없이 개수만). `[server] local_accept_any` 를 두었는가. 2단계를 켠 뒤 한 주 동안 워커 이름이 없는(`@local`) `rcm-ci` 잡의 개수 | `—` | Q9 b 가 다른 프리셋에 미치는 일. 한 주 뒤 a 를 유지할지 |
| E6(고침) | 2단계를 켠 **직후** `rcm machines --json` 에서 `@local` · `mac2-worker` · [오너 기기]가 `rcm-ci` 를 `ok` 로 보는가. 1단계에서는 `@local` 이 `other_pool` 이라 알 수 없다 | `—` | S7w. 적용 전에 알 수 없다(F42) |
| E7 | 운영의 `[server] disconnect_grace_seconds` 값과 `rcm-ci` 의 `timeout_seconds` | `—`. 기본값은 `max(600, L+35)` | [오너 기기]가 죽은 뒤 PR 이 얼마나 기다리는지(LC4), 느린 기기가 시간 초과에 걸리는지가 이 값으로 정해진다 |
| E8 | 개인정보. push 할 때마다 오너의 패턴 파일로 `docs/m16-workplan.md`, `examples/preset/rcm-ci-linux.toml`, `CONTRIBUTING.md` · `AGENTS.md` · `CLAUDE.md` 의 고친 곳, PR 글을 본다. 메인 세션이 하고 패턴은 레포 밖에 있다 | `—` | §8. 레포가 공개이고 허락된 기기 이름은 [오너 기기]와 [빌드 머신]뿐이다 |
| E9 | [빌드 머신]의 서버와 `mac2-worker` 의 서비스 PATH 에 `python3.11` · `python3.14` · `google-chrome` 이 이름으로 있는가(`rcm doctor` 의 서비스 PATH 와 도구 줄). 이름만 | `—`. cargo 는 스크립트가 붙이므로 PATH 에 없을 수 있다(F10), Chrome 은 앱 번들이다(F16) | `requires` 에 더할 수 있는 이름(F41, 결정 770). 없으면 더하지 않는다 |
| E10 | [오너 기기]의 워커 서비스 형태(systemd 사용자 유닛인지 다른 것인지), 서비스가 도는 사용자의 홈이 `~` 인가, 컨테이너가 `astral.sh` · `nodejs.org` · `sh.rustup.rs` · `static.rust-lang.org` · `api.github.com` · `github.com`(릴리스) · Chrome for Testing 받는 곳에 나갈 수 있는가, 받은 Chrome 의 `ldd` 에 `not found` 가 없는가. 이름과 예 · 아니오만 적는다 | `—` | §4.5.3 이 루트 없이 끝나는지. 안 되면 [오너 기기]는 `full` 을 못 낸다(§9) |
| E11 | `mac2-worker` 가 잡을 돌릴 때의 `HOME` 이 오너가 `rcm-ci.sh` 를 설치하는 사용자의 홈과 같은가(설치된 스크립트의 위치 `~/.config/rcm/scripts`) | `—` | 런처가 [빌드 머신]에서 스크립트를 찾는가(S3 가 손으로, G2 가 잡으로 확인) |
| E12 | 중계 초록이 [빌드 머신]의 `full` 계획을 늘리는가. 켜기 전(기준선)과 켠 뒤 한 주를 같은 방법으로, 기기별로 읽는다. (a) 성공한 `rcm-ci` 잡의 `summary` 로 계획 종류별 개수와 전체 대비 비율(`SAME FILES AS` · `DOCS ONLY GREEN` · `ALL GREEN`; 잡 행은 `metadata_retention_days`, 기본 180일). (b) 로그의 `== plan` 줄에서 `full · 파일이 같거나 문서만 다른 조상 가운데 초록이 없다` 로 시작하는 잡의 수와 그 가운데 사유의 첫 항목이 `전체 실행의 시각을 말하지 않음` 인 잡의 수(하한). 로그는 성공한 잡이 14일, 실패한 잡이 30일 남으므로(`retention_days_success` · `retention_days_failure` 의 기본값이고 운영 값은 `—`) 기준선은 4주 가운데 읽을 수 있는 만큼만 읽고 보고에 그 기간을 적는다. 기준선의 (b)는 **지금**(S0) 읽어 두지 않으면 지워진다. (c) `Rust 시험이 돈 full` 의 비율(`== rust runs`, 같은 한계). (d) [빌드 머신]이 돈 `rcm-ci` 잡의 시간 합(`started_at` · `finished_at`, 상태가 `succeeded` 나 `failed` 인 잡만)을 그 기간의 전체 `rcm-ci` 잡 수([오너 기기]가 돈 것도 포함)로 나눈 값 | `—` | LC55 · S7w 의 기준: 켠 뒤 한 주의 (d)가 기준선의 (d) 이상이면 덜어 준 것이 없다. Q3 의 d, §4.2 · §9 의 「늘 수 있다」가 얼마인지 |
| E13 | 오늘 `rcm-ci` 559개 가운데 `@local`(워커 이름 없음)에서 돈 96개의 `created_at` 범위와 서버 설정에서 `pool = "mac2"` 가 적용된 때(`rcm reload` 기록이나 설정 파일의 이력; 파일 이름만) | `—` | F3 · Q9: 188 이 지금 지켜지고 있는가, 2단계가 `@local` 노출을 새로 만드는가 |
| E14 | `rcm machines --json` 에서 [오너 기기]의 `host_key` 가 [빌드 머신](`@local` 과 `mac2-worker`)의 것과 같은가(예 · 아니오)와 그 꼴(해시 · `worker:<이름>`). 값은 적지 않는다 | `—` (in 파일에서 `@local` 과 `mac2-worker` 는 같다) | F51, LC18 · LC56: 다르지 않으면 [오너 기기]는 [빌드 머신]과 한 번에 하나만 돌아 덜어 주지 못한다(`store.py:4395`) |
| E15 | (4판에서 없어졌다) `umask 022` 를 Linux 길로 옮겨서(결정 755, F56) [빌드 머신]의 서비스 umask 를 읽을 일이 없다 | — | — |
| E16 | 설치 순서를 push 하기 전에 메인 세션이 모든 주소를 직접 연다: uv · nodejs.org · rustup · gitleaks 릴리스 · Chrome for Testing 의 `last-known-good-versions.json`. Chrome 은 거기서 읽은 Stable 판 번호를 §4.5.3 의 6번 `CFT` 에 글자로 적고 `@puppeteer/browsers` 의 폴더 모양(`chrome/linux-<판>/chrome-linux64/chrome`)이 맞는지 확인한다. **node 는 22 계열 한 판을 골라 3번의 `NV` 에 적고 `node-v$NV-linux-x64.tar.gz` 가 그 판의 `dist` 폴더에 있는지 연다. gitleaks 는 8.19 이상의 릴리스 한 판을 골라 5번의 `GV` 에 적고 `gitleaks_${GV}_linux_x64.tar.gz` 가 있는지 연다. 그 판의 `node --version` 과 `gitleaks version` 이 찍는 한 줄을 §4.3 에 적는다(검사가 읽는 글이 그것이다). `save` 와 표지 파일의 글은 임시 홈에서 한 번 돌려 본다** | `—` | §4.5.3 · LC38 · LC61. 움직이는 이름(`stable` · `latest` · `latest-v22.x` · `releases/latest`)을 문서에 두지 않는다 |
| E17 | (Q10 의 c 를 고를 때만) 운영에 `[[probes]]` 가 이미 있는가(개수만), `checks` 를 쓰는 프리셋이 이미 있는가(개수만), `rcm machines --json` 에서 `@local` 레인의 점검 칸이 어떻게 보이는가 | `—` | Q10 c: `checks` 가 [빌드 머신]의 `rcm-ci` 를 얼마나 건드리는지(F57) |

## 12. 격리 반박에서 바뀐 것

이 절은 두 소절이다. 12.1 은 명세 검증이 낸 반박과 이 판이 그에 맞춰 한 일을 담고 12.2 는 시나리오 작성자의 표에서 바뀐 것을 담는다. 12.1 은 1라운드, 2라운드, 3라운드, 마지막 라운드를 나눠 적는다. 1라운드 검증은 `3582b13efb7c1c6cd756cfac892f02ba0cc8a1ee` 에서 검증자 둘이 했다. 2라운드 검증은 `ef1c1db72983c06e7eb31469dfc2fcea94d1cd3f` 에서 검증자 둘이 했고 HIGH 1건, MED 8건, LOW 7건을 냈다. 3라운드 검증은 `d78c736ca41c551c5add15d14de360ff896bcad8` 에서 검증자 둘이 했고 HIGH 0건, MED 4건, LOW 9건을 냈다(두 검증자의 합). 마지막 라운드의 검증은 MED 2건, LOW 5건을 냈다. 그 커밋과 검증자 수는 `—` 다.

### 12.1 명세 검증

표의 「결정」 칸은 결정 번호이거나 「본문」이다. 「본문」은 결정을 바꾸지 않고 글만 고쳤다는 뜻이다. 반박의 번호 A1~A8 과 B1~B6 은 두 검증자가 낸 발견의 번호다.

| 반박 | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|
| A1 새 `tools` 검사가 기존 시험 장치를 깨고(대역 `python3.11` 의 판 · Chrome 없음 · `cargo=False`) [빌드 머신]의 cargo 없음을 1 에서 75 로 바꿔 결정 754 · LC33 과 어긋난다. 「기존 시험은 한 줄도 안 바꾼다」가 거짓이다 | HIGH | 모든 기기에 검사. PR1 이 「도우미만 더한다」 | 검사는 Linux 길(`uname` 이 `Linux` 이고 `RCM_CI_PYTHON` 이 빔)에만 건다. 기존 시험은 모두 Mac 길이라 한 줄도 안 고친다. 새 시험은 시험마다 복사된 `ci.bin` 안에서 대역을 덮어쓴다(F38 · F44). LC39 가 Mac 길의 1 을 잠근다 | 753 · 754 |
| B1 2단계 `any-capable` 이 [빌드 머신]의 부담을 늘릴 수 있고(범위 `pool`, 두 풀에서 둘이 돈다) 그 부담을 보는 확인(E6 · S3)이 1단계에서는 답할 수 없어 순서가 틀렸다 | HIGH | 그룹을 그대로. `@local` 점검이 S3 | 같은 컴퓨터 하나로 묶는다(`concurrency_scope = "host"`, 결정 766). `@local` 을 프리셋에서 빼는 길이 없음을 적고(F27) 서버 전체 키는 Q9 로 묻는다. 확인은 적용 직후(S7w)와 한 주 뒤로 옮겼고 적용 전에는 알 수 없다고 쓴다(F42). 직전의 문 S6b 를 더했다. 약속은 「늘지 않는다」까지로 낮췄다 | 749 · 766 · 770, Q9 |
| A2 새 스크립트와 런처를 [빌드 머신]에서 실제로 돌려 보는 문이 없다 | MED | S4 는 `rcm check` 뿐 | G1(S1 직후)과 G2(S4 직후)가 실제 첫 잡을 본다(LC40 · LC43). 런처는 S3 에서 손으로 먼저 부른다. env 를 건드리지 않아(결정 769) 설치 순서의 함정도 없다 | 770 |
| A3 S3 의 「`@local` 이 집을 수 있나」는 1단계에서 관찰할 수 없다(`other_pool`) | MED | S3 · E6 · §9 가 약속 | 그 확인을 지웠다. 2단계 직후에 읽는다(E6 고침) | 770 |
| A4 어려운 도구(Python 3.11 · 3.14 · Chrome · cargo)가 `requires` 에 없어 [오너 기기]가 도구가 사라진 뒤에도 PR 을 집고 `infra at tools` 로 멈춘다. 행도 §9 도 없다 | MED | 없음 | `requires` 는 기기마다 다른 항목을 못 가진다(F41)고 적고 기본은 더하지 않는다. E9 가 보이면 이름만 더할 수 있다. 막는 것은 `--preflight`, 한 PR 을 `--pool mac2` 로 다시 내는 일, 되풀이되면 S8 이다. §9 에 행을 더했다 | 768 · 770 |
| A5 75 가 `post pending` 뒤에서 나면 토큰이 있는 기기가 손으로 낸 잡이 `pending` 에 영영 머문다. LC21 은 상태를 안 본다 | MED | 말하지 않음 | 토큰이 있으면 `error` + `unavailable at tools` 를 올리고 없으면 아무것도 안 올린다(결정 767). LC48 · LC49 와 변이 `m16-ci-tools-error-not-posted` | 767 |
| B2 런처가 [오너 기기]의 스크립트를 판정표에서 가려 S4 의 확인이 스크립트도 도구도 보증하지 않는다 | MED | S4 가 `rcm machines` | `rcm-ci.sh --preflight` 와 S3. 판정표가 말하지 않는 것을 문서에 적는다(LC38, LC44) | 768 |
| B3 Chrome 의 「기본값」이 지어낸 것이다(스크립트에 `RCM_CHROME` 이 없고 E1 이 `—`). 브라우저 시험을 `full` 에서 필수로 만드는 것은 [빌드 머신]에 새 동작이다 | MED | 2026-11-20 의 macOS 경로가 기본 | 기본 경로가 없다. [빌드 머신]은 오늘처럼 프리셋 env 를 받고 Linux 길만 시험의 이름 목록에서 찾아 내보낸다(F16, LC46 · LC47). env 에서 세 변수를 빼지 않는다(결정 769) | 753 · 769 |
| B4 오너의 설치 순서가 한 줄이고 루트 없는 방법 · `[[repos]]` · 되돌림이 없다 | MED | S2 한 줄 | §4.5.3 의 글자 그대로의 순서(사용자 영역, `[[repos]]` 확인 포함)와 §4.5.4 의 되돌림 목록. 서비스 PATH 를 고치는 단계는 없다(Linux 길이 `~/.local/bin` 을 붙인다). 주소와 `uv python find` 는 실행해 보지 못했다고 적고 E10 이 읽는다 | 768 |
| A6 `rust_clock` 의 익명 읽기 길이 없다 | LOW | 「같은 방법으로」 | `public_statuses` 를 쓰는 조각, 실패는 Rust 시험이 돈다(F43, §4.4, LC51) | 757 |
| A7 F6 이 `AGENTS.md:61` 이 Mac 을 되풀이한다고 적었다(적지 않았다) | LOW | 틀린 인용 | `CONTRIBUTING.md` 세 곳 · `CLAUDE.md:9` · `:47` 이 Mac 을 말하고 `AGENTS.md:60-61` 은 「그 잡이 올린다」가 부정확해지는 문장이다 | 본문 |
| A8 변이 이름 `m16-ci-tools-checks-docs-run-fully` 가 뜻과 다르고 LC33 의 추적이 「기존 시험」이다 | LOW | 이름 · 어디서 | `m16-ci-tools-reuse-needs-full-tools` 로 고치고 LC33 이 새 시험 파일도 가리킨다 | 본문 |
| B5 1단계는 실제 PR 부담을 하나도 옮기지 않는다 | LOW | 질문 Q1 에 있었으나 §0 에 없음 | §0 · §1 · §4.1 에 한 문장씩 적었다 | 본문 |
| B6 `scripts/mutcheck.py:32731` 인용이 틀렸다(닻은 `:32733`). 그리고 `rcm-ci.sh` 의 변이는 닻이 없다 | LOW | 인용 · 「변이마다 닻」 | `:32733` 과 `templates/rcm_ci_watch.py:1080` 로 고치고 `rcm-ci.sh` · `ci_plan.py` 의 변이는 `old` · `new` 로 건다(F45) | 본문 |

1라운드의 반박 가운데 고치지 않고 남긴 것은 없다. 오너의 답이 필요한 것은 1판과 같은 Q1(⛔)과 새로 생긴 Q9 둘이다.

2라운드의 반박은 아래 표다. 반박 번호 R2A1~R2A8 과 R2B1~R2B8 은 2라운드의 두 검증자가 낸 발견의 번호다. 고치지 않고 남긴 것은 없다. 오너의 답이 필요한 것은 Q1 · Q9(둘 다 ⛔)이고 Q3 에는 d 가 더해졌다.

| 반박 | 등급 | 2판 | 3판 | 결정 |
|---|---|---|---|---|
| R2A1 PR2 의 `--anonymous` 와 익명 `rust_clock` 이 「토큰이 없을 때」에만 걸려 Mac 길의 기존 시험(`no-token` · `empty-token`)을 깨고 「기존 시험은 한 줄도 안 고친다」가 PR2 에서 거짓이다 | HIGH | 토큰이 없을 때만 | **Linux 길(`PORTABLE=1`)이면서 토큰이 없을 때만** 쓴다. Mac 길은 토큰이 없어도 오늘의 돌아 나감 그대로이고 PR2 는 기존 시험 케이스를 하나도 안 고친다(F48). 새 행 LC53 · 변이 둘 | 757 |
| R2A2 2단계가 하류 게이트의 레인을 훔칠 수 있고 결정 188 을 뒤집는다는 말이 없다 | MED | Q9 에 효과만 | §1 의 차이 표에 일곱째 줄, 결정 766 · Q9 에 188 을 이름으로 적음. Q9 의 b 를 「`@local` 을 뺀다」로 분명히 하고 기본 a 가 오너 확정 결정을 뒤집으므로 답 없이 머지할 수 없다고 적음. 오늘도 96개가 `@local` 에서 돌았다는 사실과 E13 | 766, Q9 |
| R2A3 · R2B2 중계 초록이 건너뛰기 사슬을 끊어 [빌드 머신]의 `full` 이 늘 수 있고 재지 않는다 | MED | 부담이 늘지 않는다고만 | 약속의 범위를 동시 실행의 수로 줄여 적고(§0 · §4.1 · §9), 비용의 기전을 F49 에, 측정을 E12 · LC55 에, 줄이는 길을 Q3 의 d 로 더함 | 752, Q3 |
| R2A4 · R2B5 도구가 사라진 [오너 기기]가 빨리 실패해 모든 PR 을 모은다 | MED | 사람이 첫 `infra at tools` 를 알아챔 | 포획의 기전을 F50 · §9 에 적고 멈춤 규칙(S7w: 매 영업일 수 읽기 · `--pool mac2` 재제출 · `accept_any = false`)을 결정 771 로. 새 행 LC57(효과, e2e) · LC58(지켰나, live) | 771 |
| R2A5 런처의 `uname` 규칙이 §4.3 (c) 와 어긋난다(`!= Darwin` 이면 `uname` 이 실패한 Mac 에서 `RCM_CHROME` 을 지운다) | LOW | `= Darwin \|\| unset` | `= Linux && unset`. LC50 에 `uname` 이 실패하는 곳을 더하고 변이 `m16-launcher-unsets-unless-darwin` | 759 · 769 |
| R2A6 cargo 검사가 Rust 시험이 돌 때만이라 Rust 시험을 건너뛴 `full` 이 `mutcheck` 에서 1 로 끝날 수 있다 | LOW | Rust 가 도는 판 | `mutcheck` 가 도는 `full` 과 `mutcheck=only` 에도 cargo. LC54 · 변이 | 753 |
| R2A7 TOML 한 줄 글에 여러 줄 런처를 넣을 수 없다 | LOW | `'<아래 글>'` | 여러 줄 literal `'''…'''`. LC36 · LC37 이 `tomllib` 으로 읽는다 | 본문 |
| R2A8 지키는 규칙 일부에 `m16-*` 변이가 없다 | LOW | 열일곱 | 열한 개 더함(§7.2): 런처 · `--preflight` Mac 줄 · Chrome 이름 · 시운전 경계 · 익명의 Mac 길 · cargo | 본문 |
| R2B1 Mac 길이 「바이트까지 같다」가 아니다(`umask` · `uname` · `--preflight` · 토큰 없는 `mutcheck=only` 의 75 · 런처의 75), 결정 754 와 런처의 75 가 어긋나고 Mac 의 서비스 umask 는 읽지 않는다 | MED | 「오늘과 바이트까지 같다」 | 「다섯만 다르다」로 고치고 전부를 적음(§4.3 의 표, F47). 결정 754 와 §4.6 · §1 의 표가 셋의 75 로 맞는다. E15 가 umask 를 읽는다. LC6 · LC23 · LC33 · LC37 을 두 길로 | 754 · 755 · 756 · 759 |
| R2B3 설치 순서가 node · cargo · gitleaks 의 명령이 없고 6번이 주석이며 되돌림에 uv 의 셸 프로필 줄과 캐시가 없고 Chrome 판이 고정이 아니다 | MED | 4번이 「같은 방식으로 둔다」 | 1~8번 전부를 명령으로 적고(8번은 `env -i` 와 서비스 PATH 로 런처 글 + `--preflight`), `UV_NO_MODIFY_PATH=1`, `--no-modify-path`, 정확한 판의 Chrome(E16), 되돌림에 셸 프로필 줄 · `~/.local/bin/env` · `~/.cache/uv` · `~/.npm` · `~/.cargo` · `~/.rustup` 을 더함. 「오너가 깔 것은 Python 과 Chrome 뿐」(F40)을 지움 | 768 |
| R2B4 LC9 의 준비가 배치와 풀을 정하지 않아 결과가 정해지지 않는다 | MED | 두 제출만 적음 | 2단계 설정 · 풀 `linux` 시험 워커 하나만 · 두 제출 모두 `--pool` 없음(같은 물음)으로 못박음 | 본문 |
| R2B6 LC18 의 「한 계열뿐」이 올바른 동작에서도 어긋난다(감시기의 `queued · #N` 과 잡의 `rcm job N …` 가 함께 오른다) | LOW | 한 계열뿐 | 마지막 상태가 두 꼴 중 하나이고 N 이 한 잡의 번호라고 고침 | 본문 |
| R2B7 [오너 기기]의 `host_key` 를 아무도 읽지 않고 함께 돌았음을 보는 행이 없다 | LOW | LC18 이 같은 컴퓨터만 | F51 · E14 · LC56 · LC18 의 「다른 컴퓨터가 비면 동시에」 | 766 |
| R2B8 PR3 의 레인이 short 다 | LOW | short | 추천은 그대로 두고 LANE 질문에 PR3 full 이라는 대안과 까닭(런처 argv 가 모든 PR 의 argv 가 된다)을 적음. 정하는 것은 오너다 | LANE |

3라운드의 반박은 아래 표다. 반박 번호 R3A1~R3A8 과 R3B1~R3B5 는 3라운드의 두 검증자가 낸 발견의 번호다. 고치지 않고 남긴 것은 하나다(R3B5 의 둘째). 오너의 답이 필요했던 것은 Q1 · Q9 · Q10(⛔)이고 오너는 2026-12-20 에 모두 답했다(§11.1).

| 반박 | 등급 | 3판 | 4판 | 결정 |
|---|---|---|---|---|
| R3A1 LC9 와 LC4 가 sha 의 상태(`error` + `superseded · #N · by #M`, `error` + `unavailable · #N · lost`)를 기대하는데 그 틀은 손으로 잡을 낸다. 중계는 감시기가 낸 잡에만 있다(F39 · LC8) | MED | 상태를 두 행에서 기대 | LC4 · LC9 는 서버 쪽 잡 상태(`lost` · 종료 3 · `cancelled_by` · `superseded_by` · `ran_on`)만 본다. 그 잡이 PR 에서 어떤 상태로 보이는지는 감시기 틀의 LC3 가 본다 | 본문 |
| R3A2 LC18 이 PR head 와 `dev` push 가 같은 sha 를 함께 내도 합류한다고 기대하는데 초안 PR 둘로는 `dev` push 를 만들 수 없다 | LOW | 그 절이 있음 | 그 절을 뺐다 | 본문 |
| R3A3 `umask 022` 를 Mac 길에 걸면 서비스의 umask 가 더 엄격할 때 새 파일이 더 열리고 E15 에 되돌림이 묶여 있지 않다 | LOW | 두 길 모두 | Linux 길에서만 건다. Mac 길에서 바뀌는 것은 넷이 되고 E15 는 없어졌다. LC23 은 Linux 는 022, Mac 은 물려받은 값 그대로를 본다. 변이 `m16-ci-umask-on-mac-path` | 755 |
| R3A4 · R3B1(둘째 절) 도구를 잃은 [오너 기기]의 멈춤이 매 영업일 사람이 읽는 상설 규칙이고 오너의 「사람 손 최소」와 부딪히는데 결정 페이지에 없다 | MED | 추천 | ⛔ Q10(기본 a: 첫 한 주만 읽고 그 뒤로는 안 읽음, 첫 걸음은 [오너 기기]에 닿지 않는 서버 쪽 되돌림). 대안 b 계속 읽기 · c 점검 장치로 자동화(별도 명세) · d 1단계에서 멈춤. 코드에 워커를 스스로 빼는 장치가 없음을 F57 이 적었다 | 771 |
| R3A5 증명(S5)이 #353(S6)보다 먼저라서 `mutcheck=changed` 가 #353 이 다루는 파일을 건드린 커밋에서 코드 탓이 아닌 이유로 빨개지고 개수를 처음부터 다시 센다 | LOW | S5 → S6 | S6 이 S5 보다 먼저(LC27 은 머지 전에 한 번). Q7 이 b 이면 열 개를 #353 의 대상 파일을 건드리지 않은 커밋에서 고른다. F5 · §4.5.5 · LC20 | 본문 |
| R3A6 §4.3 의 설치 행은 `~/.local/bin` 에 깔지만 프리셋의 `requires` 는 서비스 PATH 에서 이름을 본다 | LOW | 말하지 않음 | §4.5.3 의 끝에 한 문장: 이름이 서비스 PATH 에 없으면 판정표가 `tool_missing` 이고 S5 의 (3)이 본다. 판은 판정표가 아니라 `--preflight` 가 보증한다. F40 은 `linux-checks` 가 eligible 이었으므로 이름이 이미 서비스 PATH 에 있다고 본다 | 본문 |
| R3A7 E12 와 Q3 에 문턱이 없고 4주 기준선이 지워진 로그에 기댈 수 있다 | LOW | 비율이 높으면 d 를 권한다 | 문턱을 정했다: 켠 뒤 한 주의 [빌드 머신] 잡당 시간 합(E12 (d))이 기준선 이상이면 덜어 준 것이 없다. 보고는 (a) · (b)가 올랐으면 Q3 의 d 를, 아니면 S8 을 권한다(오너가 고른다). 계획 종류는 성공한 잡의 `summary` 로 읽어 로그 보관(성공 14일 · 실패 30일, `config.py:112-113`)에 기대지 않고, 기준선의 사유 (b)는 S0 에서 지금 읽는다. F49 · E12 · LC55 | 본문 |
| R3A8 PATH 끝에 붙인다는 규칙을 잠그는 변이가 없다 | LOW | 없음 | 규칙이 「맨 앞」으로 바뀌었다(결정 772). LC60 과 변이 `m16-ci-local-bin-appended-last` | 772 |
| R3B1(첫 절) 멈춤 규칙이 `failed_step = tools` 만 세어서 판이 어긋나 1 로 끝나는 길을 못 보고 `--preflight` 는 gitleaks · node 의 판과 cc 를 안 본다 | MED | 이름만 검사 | 검사가 판까지 본다(node 22 계열 · gitleaks 8.19 이상 · cargo 와 함께 cc). `--preflight` 가 같은 함수를 쓴다. 판을 못 읽으면 없는 것과 같다. 규칙의 트리거는 75 모두와 [빌드 머신]이 초록인 실패 잡으로 넓혔다. F53 · LC61 · LC62 · LC44 · 변이 넷 | 771 · 772 |
| R3B2 [오너 기기]의 시스템 node(18)가 `~/.local/bin` 의 22 를 가린다(PATH 끝). node 와 gitleaks 가 움직이는 주소다 | MED | PATH 끝, `latest-v22.x`, `releases/latest` | `~/.local/bin` 을 PATH 맨 앞에. 설치는 `NV` · `GV` 로 판을 고정하고(E16) 이미 그 판이면 건너뛴다. 3번의 `node --version` 이 확인한다. F54 · LC60 · 변이 | 772 |
| R3B3 설치 순서가 `~/.local/bin` 의 기존 항목을 덮어쓰고 되돌림이 오너의 파일을 지우며 「5 번」이 7번이다 | LOW | 덮어쓰기 | `save` 가 `<이름>.pre-m16` 으로 옮기고 되돌림이 복원한다. uv · rustup 은 표지 파일이 있을 때만 지운다. `worker.toml` 은 사본을 만든 뒤 고친다. 번호를 7번으로 고쳤다. F55 · LC38 | 768 |
| R3B4 S4 의 런처 argv 가 [빌드 머신]의 서비스 HOME 에서 도는지 읽지 않았고 S3 의 Mac 확인은 오너의 셸 HOME 에서 돈다 | LOW | S3 가 셸에서 | S3 의 [빌드 머신] 확인을 `env -i` 와 서비스의 HOME · PATH(E11 · E9)로 돌린다. G2 가 적용 직후 첫 실제 잡을 보는 것은 그대로다 | 770 |
| R3B5(첫째) LC56 이 일주일 안에 겹침이 있어야만 통과한다 | LOW | 겹침이 있어야 함 | 겹칠 기회(한 잡이 도는 동안 다른 잡이 제출됨)가 있을 때만 판정한다. 없으면 「해당 없음」으로 보고하고 LC18 의 초안 PR 둘이 기회를 만든다 | 본문 |
| R3B5(둘째) LC4 · LC9 는 가짜 워커의 시험 서버를 쓰니 pytest 로 옮길 수 있다 | LOW | live | **고치지 않았다.** `(live)` 는 돌아가는 서버와 워커가 필요한 것에 쓴다(`scenario-trace.md`). LC4 는 `kill -9` 와 서버의 `disconnect_grace_seconds` 대기를, LC9 는 두 제출 사이의 `running` 을 본다. 이 둘이 시험 서버에서 돈다는 점은 그대로다 | — |

마지막 라운드의 반박은 아래 표다. 반박 번호 RF1~RF7 은 이 라운드의 발견 번호이고 RF8 은 그 뒤 확인에서 나온 것이다. 고치지 않고 남긴 것은 없다.

| 반박 | 등급 | 고치기 전 | 고친 뒤 | 결정 |
|---|---|---|---|---|
| RF1 uv 설치 스크립트가 `~/.local/bin` 에 `uv` · `uvx` · `env` 를 쓰고 Linux 길이 그 폴더를 PATH 맨 앞에 두므로 `scripts/ci/rcm-ci.sh:457` 의 맨 `env`(`step mutcheck env -u RCM_SKIP_RUST …`)가 uv 의 `env` 로 풀릴 수 있다 | MED | uv 를 기본 자리에 깔고 `env` 의 경로를 보지 않음 | 설치 2번이 `UV_INSTALL_DIR="$HOME/.local/share/uv/bin"` 으로 uv 를 `~/.local/bin` 밖에 깔고 그 전체 경로로 부른다. `~/.local/bin` 에는 이 순서가 까는 일곱 이름만 남는다(F54 는 그대로이고 F55 를 고쳤다). 도구 검사와 `--preflight` 는 Linux 길에서 `command -v env` 가 `/usr/bin/env` 나 `/bin/env` 가 아니면 빠진 도구로 보고 75 로 끝낸다(§4.3). 되돌림 목록과 LC38 의 uv 항목을 고쳤다. LC64 · 변이 `m16-ci-env-shadow-unchecked` | 753 |
| RF2 오너가 2026-12-20 에 답했는데 머리 · §0 · §1 · §4.1 · §9 · Q9 · §12.1 에 아직 답이 없다는 글이 남았다 | MED | 「오너가 아직 확정하지 않았다」 · 「답 없이는 머지할 수 없다」 | 확정 2026-12-20 으로 고쳤다. 오너의 말(Q1~Q8 · Q10 · 레인 「추천대로」, Q9 「a: 막지 않음」)을 머리와 §1 과 §11.1 에 옮겼다 | 본문 |
| RF3 S6 의 「앞서야 하는 것」이 비어 있는데 S6 의 LC27 은 [오너 기기]에서 잰다 | LOW | 앞서야 하는 것 없음 | S2 를 더했다(§5 의 운영 순서 표, §6 의 16) | 본문 |
| RF4 §2 가 E14 를 S7w 에서 읽는다고만 적었는데 S6b 의 (5)도 E14 를 읽는다 | LOW | S7w | S6b 의 (5) 와 S7w | 본문 |
| RF5 결정 754 와 §4.6 이 75 가 나오는 곳을 셋으로 적었는데 `--preflight` 도 모자라면 75 로 끝난다 | LOW | 셋 | 넷. `--preflight` 의 75 는 Linux 에서만 나고 잡이 아니라 사람이 부를 때 난다 | 754 |
| RF6 Q10 의 a 의 값이 [오너 기기]가 이미 집은 PR 만 말한다. 그 기기는 먼저 묻는 레인인 동안 다음 PR 도 집을 수 있다 | LOW | 이미 집은 PR 이 멈춘다 | 그동안 들어오는 PR 도 하나씩 멈출 수 있다 | 771 |
| RF7 `save` 가 이 순서가 앞서 깐 파일을 오너의 것으로 보고 옮길 수 있다 | LOW | 링크 대상과 Chrome 실행 글만 봄 | §4.5.3 에 `save` 는 이 순서가 앞서 깐 파일을 옮기지 않아야 하고 그 파일은 표지로 알아본다고 적었다. 표지를 보는 줄은 E16 이 임시 홈에서 돌려 볼 때 함께 확인한다 | 768 |
| RF8 uv 가 이미 다른 자리에 있는 기기에서 2번이 uv 를 하나 더 깔고 표지를 남겨, 되돌림이 이 순서 전부터 있던 `~/.local/share/uv`(오너의 파이썬 · 도구)를 지울 수 있다 | MED | 표지를 uv 를 깔 때 남김 | 표지는 `~/.local/share/uv` 가 2번 전에 없었을 때만 남긴다. 있었으면 되돌림이 그 폴더를 건드리지 않는다(§4.5.4 의 「표지가 없으면 건드리지 않는다」) | 받아들임 |

### 12.2 시나리오 작성자 표에서 바뀐 것

작성자의 표는 LC1~LC25 와 뺀 줄 셋이었다. 한 행이 관찰할 수 있는 결과 하나만 갖도록 행을 쪼갰고(`_shared/scenario-trace.md`: 「A row holds one observable result」), 이 명세의 설계 결정에 맞춰 기대를 고쳤다. 그래서 작성자 표의 번호와 이 명세의 번호는 같지 않다.

| 작성자 행 | 처리 | 이 판 | 까닭 |
|---|---|---|---|
| LC1 행복 경로 | 쪼갬 | LC1 · LC2 | 상태의 순서와 마지막 `success` 는 두 결과다. 실제 GitHub 는 LIVE_FORBIDDEN 이라 rig 로 한다 |
| LC2 끝 상태 → 상태 | 그대로 | LC3 | — |
| LC3 잃은 잡 | 고침 | LC4 | `rcm wait` 와 `lost` 만 본다. Mac 으로 자동 재제출은 결정 750 이 하지 않는다 |
| LC4 옛 설치본과 새 키 | 고침 | LC5 | 작성자는 둘 중 하나가 `undecided (owner)` 였다. 결정 758 이 새 키를 안 더하므로 「안 바뀜」을 잠근다 |
| LC5 손으로 낸 잡 | 쪼갬 | LC6 · LC7 · LC8 | 「상태만 올리는 실행 · 토큰 없음」(결정 756), 「토큰 있음」, 「감시기가 낸 적 없는 잡」 |
| LC6 새 push · 낡은 head | 그대로 | LC9 | — |
| LC7 비밀 노출 | 쪼갬 | LC11 · LC12 | 작성자 표의 환경 확인과 RQ28 의 「어디에도 없음」 두 결과 |
| LC8 포크 가드 | 그대로 | LC10 | — |
| LC9 건너뛰기 조상 | 그대로 | LC13 | — |
| LC10 중계 설명을 조상으로 칠 때 | 고침 | LC14 · LC15 | 결정 752 는 안 친다. 그 답에서 남는 불변식 둘(위조한 요약 · 다른 계정)을 잠근다 |
| LC11 오너 기기 전용 경로 + 꺼짐 | 고침 | LC16 | 고정 경로는 안 만든다(결정 749). 1단계의 손으로 낸 `--pool linux` 가 꺼진 기기를 만났을 때를 본다 |
| LC12 꺼짐 + Mac 도 가능 | 그대로 | LC17 | 풀 `linux` 를 안 띄운 e2e 로 바꿨다(작성자는 live) |
| LC13 둘 다 비어 있음 | 그대로 | LC18 | 운영 2단계의 live 로 옮김 |
| LC14 같은 커밋 같은 결과 | 그대로 | LC20 | 운영 live. N 은 Q6 의 기본 10 |
| LC15 환경 탓 실패의 이름 | 쪼갬 | LC21 · LC22 | 75 와 「진짜 실패는 1」 |
| LC16 #353 이전 | 그대로 | LC27 | 운영 live |
| LC17 #353 이후 | 그대로 | LC28 | 운영 live |
| LC18 판정표 · 다른 프리셋 보존 | 쪼갬 | LC19 · LC29 | 1단계 배치와 판정표 |
| LC19 기기마다 다른 인터프리터 | 쪼갬 | LC24 · LC25 · LC26 | 이름으로 찾기 · 준 값이 없음 · 판 번호 |
| LC20 토큰 없는 계획 | 고침 | LC30 · LC31 | 결정 757 이 익명 읽기를 더한다 |
| LC21 dev push 가 오너 기기로 감 | 그대로 | LC32 | — |
| LC22 Mac 경로 보존 | 쪼갬 | LC33 · LC34 | 글과 계획 도구 호출. 「`scripts/ci/rcm_ci_config.py` 와 템플릿이 바이트로 같다」는 뺐다: 이 레포 `scripts/ci/` 에는 그 사본이 없다(그 사본은 연결한 하류 레포 몫이다) |
| LC23 중계 지연의 위아래 | 그대로 | LC35 | — |
| LC24 오너 설치 단계 | 쪼갬 | LC36 · LC37 | 예시 읽힘(재시도 없음 포함)과 런처. 설치 순서 자체는 운영 순서 S1~S8 이고 문서 행 LC38 이 본다 |
| LC25 문서 · 이름 | 그대로 | LC38 | — |
| RQ26 (M15 §12) | 받음 | LC19 · LC29 · LC36 | 예시 파일 읽힘, `--pool linux` 와 `--pool` 없는 잡의 갈림 |
| RQ27 | 받음 | LC21 | 도구 하나가 없을 때 종료 75 와 이름. `success` 0건 |
| RQ28 | 받음 | LC11 · LC12 · LC3 | 토큰이 올리는 쪽에만, 올리지 못하면 `error` 로 닫힘(LC3 · LC4) |
| RQ29 | 받음(고쳐서) | LC13 · LC14 · LC15 · LC30 | 서로의 조상으로 쓰는 것은 결정 752 가 안 한다. [오너 기기]가 [빌드 머신]의 초록을 조상으로 쓰는 쪽(LC30)과 `creators` 에 없는 계정을 안 치는 것(LC15)만 남는다 |

작성자가 오너에게 물을 것으로 낸 질문 아홉은 아래처럼 받았다. 새로 더한 질문은 Q5(익명 계획)와 Q8(격리)이다.

| 작성자의 질문 | 이 명세 |
|---|---|
| 어떤 실행을 보내나 | Q1 |
| 꺼졌을 때와 자동 재제출 | Q2 |
| 초록의 쓰임 | Q3 |
| [오너 기기] 전용 경로의 꺼짐 시한 | 전용 경로를 만들지 않아서 질문이 없어졌다(결정 749, Q2 에 합침) |
| #353 | Q7 |
| 증명 N | Q6 |
| 인터프리터를 한 프리셋에서 고를지 | 스크립트가 기기에서 고른다(결정 753, Q4 에 합침) |
| `.rcm/ci.toml` 의 새 키 | 더하지 않는다(결정 758, 추천) |
| 레인 | LANE |

1라운드 격리 반박이 낳은 행은 LC39~LC52 다. 작성자의 표에서 뺀 행은 없다. 바꾼 행은 LC18 · LC21 · LC24 · LC25 · LC30 · LC31 · LC33 · LC36 · LC37 · LC38 이고 까닭은 §12.1 의 A1 · B1 · A5 · B2 · B3 · A8 · A6 이다. LC30 은 시험 파일 이름만 바뀌었다. 새 행은 이렇게 생겼다. LC39 는 A1, LC40 · LC43 은 A2, LC41 · LC42 는 B1, LC44 · LC45 는 B2, LC46 · LC47 은 B3, LC48 · LC49 는 A5 에서 왔다. LC50 은 B3 과 결정 769, LC51 은 A6 에서 왔고 LC52 는 결정 756 의 시운전 경계를 잠근다.

RQ26~RQ29 의 원문은 `.verify/handoff/m15/scenarios-RQ.md` 에 있고 레포 밖이다. 명세를 쓴 쪽이 읽을 수 있던 곳에는 그 파일이 없었다. 대신 `~/.local/state/rcm-dev-batch/m15/spec-handoff/m15/scenarios-RQ.md:76-79` 에서 찾아 위 표와 맞췄다. 원문 RQ29 는 [빌드 머신]이 올린 초록과 [오너 기기]가 올린 초록을 서로의 조상으로 쓰자고 했다. 결정 752 가 [오너 기기]의 초록을 조상으로 치지 않으므로 뒤쪽 절반은 하지 않는다. 그 차이는 §1 의 「다른 곳」 표 둘째 줄에 있다.

2라운드 격리 반박이 낳은 행은 LC53~LC58 이다. 작성자의 표에서 뺀 행은 없다. 2라운드에서 바뀐 행은 LC6 · LC9 · LC18 · LC23 · LC30 · LC31 · LC33 · LC34 · LC37 · LC38 · LC50 · LC51 이고 까닭은 §12.1 의 R2A1 · R2A5 · R2B1 · R2B4 · R2B6 · R2B7 · R2B3 이다. LC53 은 R2A1, LC54 는 R2A6, LC55 는 R2A3 · R2B2, LC56 은 R2B7, LC57 · LC58 은 R2A4 · R2B5 에서 왔다. `(live)` 행은 열둘이다(LC4, LC9, LC18, LC20, LC27, LC28, LC40, LC42, LC43, LC55, LC56, LC58).

3라운드 격리 반박이 낳은 행은 LC60~LC63 이다. 작성자의 표에서 뺀 행은 없다. 3라운드에서 바뀐 행은 LC3 · LC4 · LC6 · LC9 · LC18 · LC20 · LC21 · LC23 · LC27 · LC33 · LC38 · LC44 · LC55 · LC56 · LC58 이고 까닭은 §12.1 의 R3A1 · R3A2 · R3A3 · R3A4 · R3A5 · R3A7 · R3B1 · R3B2 · R3B3 · R3B5 다. LC60 은 R3A8 · R3B2, LC61 · LC62 는 R3B1, LC63 은 R3A4 · R3B1 에서 왔다. LC59 는 Q3 의 d 를 고를 때만 표에 든다. `(live)` 행은 열둘로 그대로다(LC4, LC9, LC18, LC20, LC27, LC28, LC40, LC42, LC43, LC55, LC56, LC58).

마지막 라운드가 낳은 행은 LC64 다(RF1). 작성자의 표에서 뺀 행은 없다. 마지막 라운드에서 바뀐 행은 LC38 이고 까닭은 RF1 이다. `(live)` 행은 열둘로 그대로다.

## 13. 구현하며 바뀐 것 (Changed while implementing)

명세가 승인된 뒤 메인 세션만 이 절을 채운다.

### PR1

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세와 다름 | `tools` 검사가 `env` 를 보는 법 | `command -v env` 의 글자가 `/usr/bin/env` 나 `/bin/env` 인가 | 그 경로가 `/usr/bin/env` 나 `/bin/env` 와 같은 파일인가(`-ef`) | LC21 · LC62 는 `cc` 와 `git` 을 숨기려고 `/usr/bin` 을 뺀 PATH 로 시험하는데, 글자를 보면 그 PATH 에서 `env` 가 늘 틀린다. 사용자 영역에 깔린 다른 `env` 는 여전히 걸린다(LC64) | 구현 판단(P2), 오너 확인 전 |
| 명세에 없음 | `scripts/acceptance/m16_live.sh` | §5 의 PR1 파일 목록에 없다 | PR1 이 이 파일을 더한다 | LC4 · LC9 가 PR1 의 `(live)` 행이고 실기 스크립트는 그 PR 이 쓴다(`build-pr` 스킬) | 구현 판단(P2), 오너 확인 전 |
| 명세에 없음 | LC9 실기에서 서버 자신의 레인 | 정의 없음(「살아 있는 워커가 하나뿐」) | 실기 설정에 `[server] lanes = 0` | 2단계 프리셋을 글자 그대로 두고도 잡이 워커로만 간다 | 구현 판단(P2), 오너 확인 전 |
| 명세에 없음 | `tools` 요약과 `--preflight` 의 글 | 꼴만 말하고 글자는 없다 | `<이름>`, `<이름> <찾은 판> (needs <바라는 판>)`, `<이름> version unreadable (needs <바라는 판>)`; `from PATH` 줄은 판 번호 세 마디를 다 적는다; Mac 길의 한 줄은 `rcm-ci preflight: ` 로 시작한다 | 다른 `::rcm::summary::` 처럼 영어로 맞췄다 | 구현 판단(P2), 오너 확인 전 |
| 명세와 다름 | `mutcheck=only` 실행의 node | 표의 그 줄에 node 가 없다 | Linux 길의 `mutcheck=only` 실행도 node 22 를 미리 본다. 없거나 판이 다르면 75로 끝난다 | `scripts/mutcheck.py` 에 node 로 도는 변이가 있다. 미리 보지 않으면 node 가 없는 기기가 `mutcheck` 에서 1로 끝나 기기의 문제가 코드 실패로 보인다(엣지 점검 E15) | 구현 판단(P6), 오너 확인 전 |
| 명세에 없음 | `--preflight` 가 3.14 인터프리터를 보는 법 | 정의 없음 | 잡과 같은 명령을 본다: `RCM_CI_SMOKE_PYTHON` 을 줬으면 그 값, 아니면 `python3.14` | `--preflight` 와 잡의 판정이 어긋나면 안 된다(엣지 점검 E34) | 구현 판단(P6), 오너 확인 전 |
| 명세에 없음 | Python 3.11 의 끝자리 | 「3.11.x 인가」 | 3.11.0~3.11.3 도 `tools` 를 지난다. `pyproject.toml` 이 3.11.4 이상을 바라므로 그 판은 `deps` 에서 1로 끝난다 | 명세의 글을 따랐다 | 구현 판단(P2), 오너 확인 전 |
| 명세에 없음 | Linux 길에서 `RCM_CI_SMOKE_PYTHON` 을 준 경우 | 정의 없음 | 준 값을 쓰고, `python3.14` 검사는 그 명령의 판이 3.14.x 인지 본다 | 실제로 돌 명령을 봐야 검사가 뜻이 있다 | 구현 판단(P2), 오너 확인 전 |
| 명세에 없음 | Linux 길에 `HOME` 이 없거나 빈 경우 | 정의 없음 | 75로 끝난다. 잡은 `::rcm::fail::tools` 와 `::rcm::summary::cannot run rcm-ci here: HOME` 을 적고 상태는 올리지 않는다. `--preflight` 는 `rcm-ci preflight: HOME missing` 한 줄을 적는다 | `set -u` 때문에 1로 죽었다. 기기의 문제는 75여야 한다(격리 검토 1라운드) | 구현 판단(P3), 오너 확인 전 |
| 명세에 없음 | git 이 없고 토큰은 있는 Linux 길 | 정의 없음 | 75로 끝나지만 `error` 상태는 올라가지 않는다. 커밋 sha 를 git 으로 읽기 때문이다 | 명세가 말하지 않은 경우라 따로 다루지 않았다 | 구현 판단(P3), 오너 확인 전 |
| 명세에 없음 | Chrome 을 찾았을 때의 로그 | `from PATH` 줄은 Python · node · gitleaks 만 말한다 | `rcm-ci: chrome from PATH: <경로>` 도 적는다(LC46 이 이 줄을 본다) | 어느 Chrome 을 골랐는지 로그에서 읽을 수 있어야 한다 | 구현 판단(P2), 오너 확인 전 |
| 명세와 다름 | LC5 가 `.rcm/ci.toml` 을 읽는 법 | 기준 커밋의 `parse()` 사본으로 읽는다 | 파일의 sha-256 과 키 묶음 둘을 시험에 고정하고 지금의 `parse()` 로 읽는다 | 잡 작업 폴더에서는 `git show` 를 믿을 수 없고 파서 사본은 PR1 의 파일 목록 밖이다. 두 커밋 사이에 그 파일과 틀은 바뀌지 않았다 | 구현 판단(P2), 오너 확인 전 |
| 명세에 없음 | LC4 실기가 늦은 결과를 보는 법 | 「늦은 결과는 `late_result` 로만 보인다」 | 워커가 돌아온 뒤 잡 프로세스가 끝나기를 기다렸다가 상태 `lost`, 빈 `exit_code`, 그대로인 `finished_at` 을 단언하고 `late_result` 는 찍기만 한다 | 서버는 같은 워커 세션의 늦은 결과만 `late_result` 로 적는다. 다시 뜬 워커는 보통 아무것도 남기지 않는다 | 구현 판단(P3), 오너 확인 전 |

### PR2

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세에 없음 | 익명 읽기 한 번의 꼴 | 「몇 번의 요청」 말고는 정의 없음 | `api.github.com` 에 GET 한 번(`per_page=100`). 인증 헤더와 토큰을 싣지 않고, 주소는 코드의 상수이며, 리다이렉트를 따라가지 않는다. 답은 4 MiB 까지만 읽는다 | 밖에서 읽은 글을 TLS 하나로 믿으므로 다른 곳으로 새거나 바뀔 길을 닫았다 | 구현 판단(P2), 오너 확인 전 |
| 명세에 없음 | 익명 읽기의 시간 | 정의 없음 | 읽기 한 번은 연결부터 본문까지 60초, 도구 프로세스 하나의 익명 읽기 전체는 120초 안에 끝나야 한다. 넘으면 `full`. 읽기는 따로 띄운 스레드에서 돌고 마감이 지나면 그 답을 버린다. 판정과 Rust 시계는 서로 다른 프로세스라 한 실행은 240초까지 쓸 수 있다 | 소켓 동작마다 다시 세는 제한만 있으면 조금씩 보내는 상대가 잡을 몇 시간 붙잡는다(격리 검토 1라운드) | 구현 판단(P6), 오너 확인 전 |
| 명세에 없음 | 상태가 100개 이상인 커밋 | 정의 없음 | 익명 읽기는 한 쪽만 읽고, 100개가 꽉 차면 다 못 읽은 것으로 보아 `full` 이 된다 | 잘린 목록으로 판정하지 않는다(엣지 점검 E5) | 구현 판단(P6), 오너 확인 전 |
| 명세에 없음 | 익명 읽기의 레포 이름 | 정의 없음 | 영문 · 숫자 · `-` · `_` · `.` 만 받고 점뿐인 마디는 거절한다 | 주소를 검증한 글로만 만든다(격리 검토 1라운드) | 구현 판단(P6), 오너 확인 전 |
| 명세에 없음 | 익명으로 읽은 답의 나이 | 정의 없음 | GitHub 은 토큰 없는 답을 60초까지 캐시해 준다(`Cache-Control: public, max-age=60`, 2026-12-22 에 읽음). 요청에 `Cache-Control: no-cache` 를 싣지만, 조상의 상태가 방금 바뀐 1분 안에는 옛 답을 읽을 수 있다 | 막을 수단이 요청 헤더뿐이다. 한계를 적어 둔다(엣지 점검 E17) | 구현 판단(P6), 오너 확인 전 |
| 명세에 없음 | 한도에 걸렸을 때 | 「한도에 걸리면 `full`」 | 그대로다. 요청 수의 상한은 두지 않았다. 판정 한 번이 조상을 30개쯤 물을 수 있고 한도는 주소당 한 시간 60번이다 | 걸려도 `full` 이라 안전하다. 상한은 [오너 기기]의 실제 횟수를 본 뒤에 정한다 | 구현 판단(P2), 오너 확인 전 |
| 명세와 다름 | LC51 이 보는 것 | 상태 글의 `rust last <시각>` | 로그의 `== rust skipped · …` 줄과 `RCM_SKIP_RUST=1` | 토큰 없는 기기는 상태를 올리지 않는다 | 구현 판단(P2), 오너 확인 전 |
| 명세와 다름 | LC53 의 `rust_clock` 절반 | 토큰 없는 Mac 길의 실행이 `rust_clock` 에 닿는다 | 닿지 않는다(`ask_plan` 이 먼저 돌아선다). 토큰이 처음 두 번만 읽히는 장치로 그 줄을 시험한다 | 코드의 순서가 그렇다 | 구현 판단(P2), 오너 확인 전 |
| 명세에 없음 | 변이 | §7.2 의 일곱 | 아홉을 더했다: 토큰을 싣는 경우, 리다이렉트를 따라가는 경우, 토큰이 있는 Linux 실행이 익명으로 가는 경우, 마감 둘, 읽기끼리 답을 섞는 경우, 느슨한 이름, 꽉 찬 쪽, 캐시된 답 | 지키는 규칙마다 변이를 건다 | 구현 판단(P2 · P6), 오너 확인 전 |

### PR3

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세와 다름 | 설치 순서의 꼴 | §4.5.3 은 한 줄씩 치는 명령의 순서다 | `bash` 로 돌리는 파일 하나다. 내려받기는 임시 폴더에 먼저 받고, 실패하면 그 자리에서 멈춰 `m16 install stopped: line N: <명령>` 한 줄을 적는다 | 한 줄씩 붙여 넣으면 실패한 줄 뒤의 줄이 그대로 돈다(격리 검토 1 · 2라운드) | 구현 판단(P3), 오너 확인 전 |
| 명세와 다름 | 이 순서가 만든 것의 표지 | uv 와 rust 의 표지 둘 | `~/.local/bin` 의 이름마다 표지 하나(`had` 또는 `new`)와 node 폴더 · Chrome 폴더 · uv · rust · 스크립트의 표지. 이름에 손대기 전에 표지를 먼저 적고, 있던 것은 `.pre-m16` 사본으로 남긴다. rust 표지는 `~/.cargo` 와 `~/.rustup` 이 둘 다 없었을 때만 적는다 | 이미 같은 판이 깔린 기기에서 되돌림이 오너의 것을 지우면 안 된다. 중간에 끊긴 설치도 되돌릴 수 있어야 한다(격리 검토 1 · 2라운드) | 구현 판단(P3), 오너 확인 전 |
| 명세에 없음 | 끊긴 설치 뒤의 재실행 | 정의 없음 | 설치가 도는 동안 `~/.local/share/rcm-m16-running` 이 있다. 이 파일이 남아 있으면 설치는 시작하지 않고 되돌림을 먼저 돌리라고 말한다 | 반쯤 된 상태 위에 다시 설치하지 않는다 | 구현 판단(P3), 오너 확인 전 |
| 명세와 다름 | 되돌림 2번 | §4.5.4 b 는 지울 것의 목록이고 `.bak-` 사본도 지운다 | 표지가 있는 것만 다룬다: `new` 는 지우고 `had` 는 `.pre-m16` 사본을 되돌린다. 스크립트는 설치가 옮겨 둔 사본을 제자리로 되돌리고 그보다 오래된 `.bak-` 사본은 남긴다. 두 번 돌려도, 설치가 어디서 멈췄어도 된다. 지우지 못한 것이 있으면 그것을 말하고 1로 끝나며 표시 파일을 남긴다. 일부러 남기는 것의 목록을 문서에 적었다 | 표지 없는 것은 오너의 것이다 | 구현 판단(P3), 오너 확인 전 |
| 명세와 다름 | 되돌림 1번 | 프리셋에서 `pools` 와 `argv` 를 지운다 | `pools` 줄을 지우고 `argv` 는 전의 값으로 되돌린다. 1단계 전에 `[[presets]]` 블록을 복사해 두라고 적었다 | `argv` 는 프리셋의 필수 키다(격리 검토 1라운드) | 구현 판단(P3), 오너 확인 전 |
| 명세에 없음 | 1단계에서 프리셋에 하는 일 | `pools` 와 `argv` 를 더한다 | `pool` 은 그대로 두고 `pools` 줄을 더하고 `argv` 를 통째로 바꾼다. 세 환경 변수는 `[presets.env]` 에서 오든 `env_passthrough` 로 오든 같다고 적었다 | `pool` 과 `pools` 는 서로 다른 키이고 함께 쓸 수 있다(`config.py`). 프리셋에 `[presets.env]` 표가 없을 수 있다 | 구현 판단(P3), 오너 확인 전 |
| 명세와 다름 | [빌드 머신]의 `--preflight` 확인 | S3 의 한 줄 | 파일로 저장해 돌리는 묶음이다. 서비스의 `HOME` 과 `PATH` 를 절대 경로로 채워야 돌고(설치 파일의 `SVC_PATH` 도 같다), 기대하는 두 줄과 「첫 줄이 없으면 통과가 아니다」를 적었다 | 다른 계정의 셸에서 돌리면 엉뚱한 `HOME` 을 증명한다(격리 검토 1 · 2라운드) | 구현 판단(P3), 오너 확인 전 |
| 명세에 없음 | 설치 · 되돌림 묶음의 시험 | §7 은 문서의 글을 잠그는 시험만 말한다 | 문서에서 묶음을 뽑아 가짜 홈과 가짜 도구로 실제로 실행하는 시험(`test_x1`~`test_x11`): 깨끗한 계정, 같은 판이 있는 계정, 다른 판이 있는 계정, 오너의 끊어진 링크가 있는 계정, 단계마다의 실패, 두 번 설치, 되돌림 두 번, 표에서 고른 지점에서 끊긴 설치(모든 호출은 아니다). 진짜 uv · rustup · 내려받기와 bash 5 · GNU 도구는 돌려 보지 못했다 | 글을 잠그는 시험은 순서와 `set -e` 의 결함을 보지 못했다(격리 검토 2라운드) | 구현 판단(P3), 오너 확인 전 |
| 명세에 없음 | 워커의 풀 | §4.5.3 의 순서에 없다 | 설치 순서의 7단계와 본문이 워커의 `pool = "linux"` 와 `rcm machines` 로 확인하는 법을 말한다 | 풀이 다르면 `--pool linux` 잡이 가지 않는다(격리 검토 1라운드) | 구현 판단(P3), 오너 확인 전 |
| 명세에 없음 | 시험이 띄운 서버의 정리 | 정의 없음 | `tests/test_e2e_rcm_ci_pools_m16.py` 의 장치는 시작이 실패해도, 멈춤 하나가 실패해도 띄운 것을 모두 멈춘다 | 시험이 프로세스를 남기면 다음 시험이 흔들린다(격리 검토 1라운드) | 구현 판단(P3), 오너 확인 전 |

### PR1 뒤의 고침 (#396)

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세와 다름 | 토큰이 읽히는 `mutcheck=only` 실행이 마지막 `rcm/mutcheck` 상태를 못 올린 경우 | 「토큰이 있으면 지금과 같다」(0 으로 끝난다) | 두 길 모두 75 로 끝나고 `cannot post rcm/mutcheck: the final status was not posted` 한 줄을 적는다. 다시 올리지는 않는다. 변이 시험이 빨간 판의 1, 시운전 판, 일반 실행은 그대로다 | 결과가 아무 데도 남지 않는데 잡이 성공으로 끝났다(엣지 점검 E19). 코드가 아니라 기기 · 망의 문제라 75다 | 오너 지시(2026-12-22 「다 진행해」) |

### 1단계 뒤의 고침 (#399)

| 표시 | 무엇 | 명세가 말한 것 | 지은 것 | 까닭 | 어디서 정했나 |
|---|---|---|---|---|---|
| 명세에 없던 것 | Linux 워커의 설치 순서와 `gh` | 설치 순서는 `gh` 를 깔지 않는다. `requires` 는 바꾸지 않는다(결정 770) | 5번 단계가 `gh` 도 사용자 영역에 깐다(로그인 없음). 8번 단계는 프리셋이 요구하는 네 이름(`git` · `node` · `gitleaks` · `gh`)이 서비스 PATH 에서 찾아지는지 먼저 보고, `~/.local/bin` 에만 있으면 멈추고 할 일을 말한다 | 1단계를 켠 뒤 `--pool linux` 로 보낸 첫 실행이 런처에 닿기 전에 `required tool gh is missing` 으로 끝났다. 프리셋의 `requires` 에 `gh` 가 있고 그 확인은 워커가 잡을 시작하기 직전에 잡의 PATH(보통 서비스 PATH)에서 이름을 찾는다(`runner.py` 의 `missing_tools`). Linux 길은 `gh` 를 부르지 않으므로 이름만 있으면 된다. 그 실행은 상태를 올리지 않았다 | 오너 지시(2026-12-22, 설치 때 `gh` 도 깐다) |
