# M16 작업 명세: rcm-ci 를 [오너 기기](linux 풀)에서도 돌린다

> 이 문서는 M16 의 작업 명세 1판이다. 명세 검증을 거치기 전의 판이라 격리 반박은 아직 없다(§12). §11 에서 ⛔ 로 표시한 결정은 오너가 결정 페이지에서 답해야 한다. 이 판은 그 결정들을 기본값으로 두고 썼다.
>
> 출처는 in 파일 `.verify/handoff/m16/P1-1-in.md` 와 M15 명세(`docs/m15-workplan.md`)의 §3 F32~F35, §4.9, §12, §6 #17 이다. in 파일은 git 이 무시하는 폴더에 있어서 레포에 들어가지 않는다. M15 §12 가 이 명세로 넘긴 시나리오 RQ26~RQ29 는 LC 행으로 받았다(§12.2). M15 §6 #17 은 이 명세를 여는 일을 「대기」로 남겨 두었고 이 명세가 그 일을 연다.
>
> 오너의 말을 옮긴다. 오너의 말은 아래 셋뿐이다. 대괄호 안은 이 명세가 가린 기기 이름이다. 공개 레포이기 때문이다(§8).
>
> - 2026-12-16(M15 도중): 「아니면 이 ci 들을 윈도우에서 [오너 기기]에 맡겨서 진행해보는거는 어때?」 in 파일에 따르면 오너는 이 말에 앞서 CI 가 느리다고 했다. [빌드 머신]을 하류 프로젝트의 게이트 잡과 나눠 쓰기 때문이다.
> - 2026-12-16: M15 의 Q11 에 a 로 답했다. 요청 10 을 1.0.1 에 넣지 않고 1.0.1 뒤에 따로 M16 명세로 나눈다는 답이다.
> - 2026-12-20: 「M16 명세 진행해」
>
> 오너가 늘 지키라고 한 규칙도 이 명세에 걸린다. CI 는 최소로 돌리고 push 는 묶어서 한다. 사람 손이 되도록 적게 들게 한다. 공개 레포에는 오너의 기기 이름과 빌드 머신의 호스트 이름을 쓰지 않는다.
>
> 결정 번호는 748 부터 765 까지다. M15 §11 은 747 에서 끝나고 `docs` 와 `PLAN.md` 에서 `^| 74[5-9] ` 를 `git grep` 하면 M15 의 745~747 만 나온다. 시나리오 접두어는 `LC` 다. 기준 커밋에서 이 워크트리의 `./.venv/bin/python tools/scenario_trace.py --prefix-usage LC` 를 돌리자 `prefix LC: no test uses it — free for a new workplan` 이라고 답했다.
>
> 기준 커밋은 `3f4be5eb6804122253fe09081b2a095cf4b3ae5e` 다. 1.0.1 뒤의 origin/dev 이고 명세를 시작할 때 이 워크트리의 HEAD 와 같았다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 헷갈리지 않으면 `config.py` 처럼 파일 이름만 적는다. 감시기 템플릿은 `src/remote_ci_monitor/skills/rcm-ci-connect/templates/` 에 있고 `templates/` 로 줄여 적는다. 명세 PR 의 브랜치는 `docs/m16-rcm-ci-on-linux-pool-workplan` 이다.

본문과 표는 아래 말을 여기서 정한 뜻으로 쓴다.

- **[빌드 머신]** = `rcm serve` 와 감시기를 돌리고 `rcm/ci` 를 올리는 오너의 Mac(`CONTRIBUTING.md:16`).
- **[오너 기기]** = 오너의 Windows 기기. rcm 에서는 풀 `linux` 에 속한 원격 워커이고 Ubuntu 24.04 위에서 루트 없이 돈다.
- **중계** = 스스로 상태를 올리지 못한 잡의 결과를 감시기가 대신 올리는 일. 잡이 끝나고 120초가 지난 뒤에 올린다(`templates/rcm_ci_watch.py:74`, `:1089-1108`).
- **조상 초록** = `tools/ci_plan.py` 가 이미 검사한 파일을 건너뛰려면 있어야 하는 초록 조상 커밋(`tools/ci_plan.py:15-24`).
- **계획** = `rcm-ci.sh` 가 잡마다 정하는 실행 범위. `reuse` 는 초록이던 조상과 파일이 같을 때, `docs` 는 문서만 바뀌었을 때의 짧은 검사이고 `full` 은 모든 단계다(`CONTRIBUTING.md` 「What `rcm/ci` runs」).
- **1단계 · 2단계** = §4.1 의 두 단계. 1단계에서는 사람이 `--pool linux` 로 낸 `rcm-ci` 만 [오너 기기]로 간다. 2단계에서는 rcm 이 빈 기기를 고른다.

## 0. 한 줄

M16 은 `rcm-ci` 잡이 [오너 기기](풀 `linux`)에서도 돌 수 있게 한다. 그러면 필수 상태 `rcm/ci` 가 [빌드 머신] 하나에만 기대지 않는다. [빌드 머신]은 하류 프로젝트의 게이트 잡도 돌린다. in 파일의 측정으로는 그 게이트 잡이 [빌드 머신]의 전체 잡 시간 가운데 67% 를 쓴다. 바꾸는 것은 스크립트와 그 둘레의 프리셋이고 서버와 감시기와 `.rcm/ci.toml` 은 바꾸지 않는다. 사용자에게 바뀌는 것은 아래와 같다.

- 오너가 새 `rcm-ci.sh` 를 두 기기에 설치하고 예시 프리셋을 적용하면 PR 의 `rcm/ci` 가 [오너 기기]에서 올 수 있다. PR 화면은 지금처럼 `queued · #N`, `running · #N`, `passed · #N · …` 차례로 보인다. 결과는 잡이 끝나고 2~3분 뒤에 오른다. 감시기가 중계하기 때문이다.
- [오너 기기]가 꺼져 있으면 잡은 오늘처럼 [빌드 머신]으로 간다. 도는 도중에 [오너 기기]가 죽으면 PR 에 `unavailable · #N · lost` 가 오른다. 그때는 사람이 다시 push 하거나 `rcm run rcm-ci --pool mac2` 로 낸다.
- [빌드 머신]의 도구를 갖추지 못한 기기에서 스크립트는 초록을 내지 않는다. 종료 75 로 끝나고 상태는 `unavailable` 이다.
- GitHub 로그인이 없는 기기는 공개 상태를 읽어 계획을 세운다(`tools/ci_plan.py --anonymous`).

얼린 계약은 바뀌지 않는다(§4.6). DB 는 v27, `/api/status` 의 `schema_version` 은 1, 워커 프로토콜은 2 그대로다. `rcm` 의 종료 코드와 CLI 플래그, `.rcm/ci.toml` 의 키도 그대로다. 새로 생기는 것은 셋이다. `tools/ci_plan.py` 의 깃발 하나, `scripts/ci/rcm-ci.sh` 의 새 종료 코드 75, 예시 프리셋 파일 하나다.

이 명세는 네이티브 Windows 워커(#354)와 Flutter 속도 작업을 하지 않는다. 하류 프로젝트도, `~/.config/rcm` 이나 운영 설정도 고치지 않는다. 운영 설정에는 오너가 패치를 적용한다.

## 1. 출처와 오너 결정

요청마다 이 명세가 정한 것을 나란히 둔다.

| # | 요청이 말하는 것 | 이 명세가 정한 것 |
|---|---|---|
| 1 | 「아니면 이 ci 들을 윈도우에서 [오너 기기]에 맡겨서 진행해보는거는 어때?」: 하류 프로젝트의 게이트와 빌드 머신을 나눠 쓰느라 CI 가 느리다. 함축: `rcm-ci` 가 [오너 기기]에서도 돌아 빌드 머신의 부담이 준다 | `rcm-ci` 가 [오너 기기](풀 `linux`)에서도 돌 수 있게 스크립트와 프리셋 예시를 고친다. 두 단계로 켠다: 1단계는 사람이 `--pool linux` 로 보낸 증명 실행뿐이고, 2단계는 `placement = "any-capable"` 로 rcm 이 빈 기기를 고른다(§4.1, 결정 749). 서버 · 감시기 · `.rcm/ci.toml` 은 바꾸지 않는다(결정 758) |
| 2 | M15 Q11 = a: 1.0.1 에 넣지 않고 M16 명세로 나눈다(2026-12-16) | 이 명세가 그 M16 이다. M15 §12 가 옮긴 시나리오 RQ26~RQ29 는 LC 행으로 받았다(§12.2의 표) |
| 3 | M15 §4.9 의 뼈대 네 가지: 프리셋에 풀을 더함 · 토큰이 없는 기기의 상태는 중계 · 인터프리터는 기기마다 · 조상 이어짐은 중계 글을 어떻게 쓰느냐에 달림 | 1번은 결정 749 · 759. 2번은 결정 751 · 752(중계 그대로, 조상으로는 안 침). 3번은 프리셋 env 가 아니라 스크립트가 기기에서 고른다(결정 753). 4번은 결정 752 · 757 |
| 4 | 「M16 명세 진행해」(2026-12-20) | 명세만 쓴다. 코드와 운영 설정은 이 PR 에 없다 |

오너가 글자로 확정한 것은 M15 Q11 에 한 답 a(2026-12-16)와 방향을 정한 「M16 명세 진행해」(2026-12-20) 둘이다. 그 밖의 결정은 추천이거나 오너의 답을 기다리는 ⛔ 다(§11).

요청이나 앞선 명세와 이 명세가 다른 곳은 아래 여섯이다. 어느 것도 오너가 아직 확정하지 않았다.

| 무엇 | 요청 · 앞선 명세 | 이 명세 | 까닭 | 결정 |
|---|---|---|---|---|
| `rcm-ci` 를 [오너 기기]로 보내는 방식 | 「아니면 이 ci 들을 윈도우에서 [오너 기기]에 맡겨서 진행해보는거는 어때?」(맡긴다) | 두 단계로 나눈다. 1단계는 사람이 `--pool linux` 로 낸 증명 실행뿐이고 2단계 `any-capable` 은 같은 결과 열 번과 #353 뒤에 켠다 | 한 번도 초록을 낸 적이 없는 기기(그 잡 실패)가 증명 없이 머지를 열면 안 된다. 감시기와 `.rcm/ci.toml` 을 바꾸지 않아야 옛 설치본이 안전하다 | 749, Q1 |
| [오너 기기]의 초록을 이미 검사한 파일의 조상으로 치나 | M15 RQ29: [빌드 머신]의 초록과 [오너 기기]의 초록을 서로의 조상으로 쓴다 | [오너 기기]의 초록은 머지를 열지만 조상은 되지 않는다 | 중계 글 `passed · #N · …` 은 `tools/ci_plan.py` 가 받는 두 꼴에 맞지 않는다. 잡이 그 글을 쓰게 하는 것은 안전하지 않다 | 752, Q3 |
| [오너 기기]가 갖춰야 할 도구 | 정의가 없다 | Python 3.11 과 3.14, Chrome, node, git, gitleaks(Rust 가 도는 실행은 cargo 도)가 없으면 `rcm-ci.sh` 가 종료 75(`unavailable · infra at tools`)로 끝난다. 3.12 는 받지 않는다 | 다른 도구로 낸 초록은 [빌드 머신]의 초록보다 덜 증명한다 | 753, Q4 |
| `rcm-ci.sh` 의 종료 코드 75 | 정의가 없다. 모든 단계가 1 로 끝난다 | 도구 검사와, 상태만 올리는 실행(`mutcheck=only`)이 상태를 못 올릴 때 75 다 | 없는 도구가 코드의 실패처럼 보이면 안 된다. 상태만 올리는 실행이 아무것도 올리지 않고 초록으로 끝나도 안 된다 | 753 · 756 |
| `tools/ci_plan.py --anonymous` | 정의가 없다 | 토큰이 없는 기기도 공개 상태를 읽는다 | 이것이 없으면 문서만 바뀐 PR 도 느린 기기에서 모든 단계를 돈다 | 757, Q5 |
| `CONTRIBUTING.md:167-168` 의 `only the Mac's job may post it` | [빌드 머신]의 잡만 `rcm/ci` 를 올린다 | [빌드 머신]의 감시기가 [오너 기기] 잡의 결과를 필수 `rcm/ci` 로 중계할 수 있다 | 오너의 요청이 바로 그것이다 | 752, Q3 |

## 2. 범위

| 누가 | 하는 일 |
|---|---|
| rcm(이 레포) | PR1~PR3(§5): `scripts/ci/rcm-ci.sh` 가 Linux 에서 틀린 초록 없이 돌게 하고, `tools/ci_plan.py` 가 토큰 없이 공개 상태를 읽게 하고, 예시 프리셋 · 설치 절차 · 문서를 둔다. 감시기 · 알림 훅 · `.rcm/ci.toml` · 서버는 안 바뀐다 |
| 오너 | 두 기기에 새 `rcm-ci.sh` 를 설치하고(`CONTRIBUTING.md:131-140` 의 명령 그대로), [오너 기기]에 도구를 깔고, 예시 프리셋을 운영 설정에 적용해 `rcm reload`, 2단계를 켜는 일. 운영 설정은 세션이 고치지 않는다 |
| 메인 세션 | 운영 읽기(E1~E8, 읽기 전용), 증명 열 번을 [오너 기기]에서 돌리고 결과를 견주는 일, 결정 페이지, 머지 |
| 하류 프로젝트 | 없다. 그쪽 레포 · 게이트 · 프리셋은 건드리지 않는다 |

## 3. 실측과 코드 제약

이 판에서 명세를 쓴 쪽(plan-lead)은 운영을 읽지 않았다. 운영 수치는 메인 세션이 2026-12-20 에 읽기 전용으로 읽어 넘긴 것뿐이다. 대부분 in 파일에서 왔고 F37 은 메인 세션이 따로 넘겼다. 나머지 운영 값은 `—` 로 두고 무엇이 그 값을 재는지 E 번호(§11.1)로 적었다. `rcm-ci.sh` 가 Linux 에서 도는지는 읽어서 확인했고 실행하지는 않았다. 첫 실제 증명은 LC20 이다. 오른쪽 칸은 그 사실이 설계에 미치는 것이다. 본문은 「F4」처럼 번호로 가리킨다.

### 운영에서 읽은 것(2026-12-20)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F1 | 운영의 `rcm machines --json` 에서 [오너 기기]는 원격 워커이고 풀 `linux`, 레인 1, 살아 있음이다. Ubuntu 24.04, x86_64, 컨테이너 안, 루트 아님이고 `apt-get` 이 있다. Python 3.12.3 이고 파이썬 워커다(Rust 워커가 아니다). 프리셋 판정은 `linux-checks` 가 eligible(그래서 PATH 에 `cargo` 가 있다), `rcm-ci` 가 `other_pool`, 게이트 계열이 `tool_missing`(`fvm`), demo 가 `script_missing` 이다 | `other_pool` 은 프리셋이 `any-capable` 이 아니고 워커의 풀이 프리셋의 `pool` 에도 `pools` 에도 없을 때만 나온다(`docs/configuration.md:2497-2502`). 그러니 오늘의 `rcm-ci` 는 풀이 `mac2` 인 보통 풀 프리셋이다. 프리셋이 그렇다고 말하기 전에는 [오너 기기]가 `rcm-ci` 를 하나도 집지 않는다(결정 749) |
| F2 | [빌드 머신]에는 `@local`(풀 default, 레인 2)과 `mac2-worker`(풀 mac2, Rust 워커)가 있고 둘은 물리적으로 한 Mac 이다(`host_key` 가 같다). `rcm check` 는 `rcm-ci (ok · pool mac2)` 라고 답한다 | `rcm-ci` 의 자리는 풀 `mac2` 다. `@local` 레인은 하류 프로젝트의 게이트 잡 몫이다(M5r 의 결정 188, `docs/m5r-workplan.md:571-612`) |
| F3 | 2026-11-20 부터 `rcm-ci` 잡은 559개였다. 463개가 `mac2-worker` 에서, 96개가 `@local` 에서 돌았다. 중앙값은 12.8분, p90 은 43.9분이고 114개가 실패했다. 하류 프로젝트의 게이트 잡은 같은 Mac 에서 전체 잡 시간의 67% 를 쓴다(2754번, 중앙값 13.3분) | 목표가 실제로 있다. `rcm-ci` 를 함께 쓰는 CPU 에서 떼어 내는 일이다. 559개를 계획(reuse · docs · full)별로 나눈 비율은 `—` 다. 계획을 세우지 못하는 기기가 얼마나 손해를 보는지가 이 값에 달렸다(E4, 결정 757) |
| F37 | 메인 세션이 2026-12-20 에 운영 DB 를 읽기 전용으로 읽어 11월~12월을 쟀다. 하류 프로젝트의 게이트 잡 가운데 성공한 705번에서 104번이 `rcm-ci` 잡과 시간이 겹쳤다. 게이트 잡의 중앙값은 혼자 돌 때 9.8분, `rcm-ci` 하고만 겹칠 때 19.3분, 다른 게이트 잡과 `rcm-ci` 둘 다와 겹칠 때 23.0분이었다. `rcm-ci` 자신은 거의 느려지지 않았다(15.2분 → 16.3분). 되찾을 수 있는 시간은 많아야 14.7시간이다. 벽시계 시간만 쟀고 CPU 초는 기록되지 않았으므로 이 숫자는 상관을 보일 뿐 인과를 보이지 않는다 | `rcm-ci` 를 [빌드 머신]에서 옮기는 일이 중요한 까닭이 이 숫자다. 겹칠 때 느려지는 쪽은 게이트 잡이다. 잡마다 CPU 시간을 재면 이 설명을 확인할 수 있다. 지금은 재지 않는다(`—`) |
| F4 | [오너 기기]에서 돈 잡은 `linux-checks` 그 잡 하나뿐이다. 약 7.7분 만에 실패했다(`test (exit 1) · not run: web mutcheck smoke secrets`). `scripts/ci/linux_checks.sh:83-88` 의 주석은 워커 서비스의 umask 가 0002 라서 시험 일곱이 실패했다고 적었다. 같은 주석은 스크립트의 `umask 022` 가 고치는 법이라고 적었다 | 이 기기는 초록을 한 번도 내지 않았다. `rcm-ci.sh` 에는 `umask` 가 없다(grep 0건). PR1 이 더한다(결정 755). 증명 실행(결정 760)은 건너뛸 수 없다 |
| F5 | PR #353(Linux 에서 못 잡던 변이 11개)은 2026-12-03 부터 열려 있고 head 는 `150a63dd5b80a5db7a553633f86cdef20e1feafa` 다. PR #354(네이티브 Windows 워커)도 열려 있다. 기준 커밋의 `scripts/mutcheck.py` 에는 `--portable` 깃발이 없고(`grep -n portable scripts/mutcheck.py` 0건) `examples/preset/rcm-ci-mutants.toml` 도 없다 | M7 의 PR6 은 지어지지 않았고 M16 은 그것에 기대지 않는다. #353 이 머지되기 전에는 Linux 의 `mutcheck` 가 [빌드 머신]에서는 죽는 변이를 살려 둘 수 있다. 코드 탓이 아닌 빨강이다. 결정 761 이 #353 을 2단계의 시작 조건으로 둔다. 코드 PR 의 시작 조건은 아니다 |
| F6 | `CONTRIBUTING.md:16` 은 「The required check is the commit status `rcm/ci`, posted by the build machine's rcm job `rcm-ci`」, `:167-168` 은 「The required check is `rcm/ci`, the Mac's, and only the Mac's job may post it」, `:162` 는 「The required check runs on a Mac」이라고 적었다. `AGENTS.md:61` 과 `CLAUDE.md:9` · `:47` 도 Mac 을 짧게 되풀이한다 | M16 이 바꾸는 규칙이 이 문장들이다(PR3) |
| F7 | 설치된 `rcm-ci.sh` 는 오너의 사본이다. 설치 명령은 `CONTRIBUTING.md:131-140` 이다(`D=~/.config/rcm/scripts … mv -f "$D/rcm-ci.sh.new" "$D/rcm-ci.sh"`). `~` 로 적혀 있어서 [오너 기기]에서도 그대로 돈다. 세션은 `~/.config/rcm` 을 고치지 않는다(in 파일) | 결정 759 |
| F8 | 운영 `rcm-ci` 프리셋의 글(argv, env, requires, pool, pools, placement, timeout, concurrency, 알림 규칙)은 `—` 다. `docs/m5r-workplan.md:571-612` 에 2026-11-20 의 모습이 있다. `pool = "mac2"`, `requires = ["/usr/bin/nice","git","node","gitleaks"]` 이고 `[presets.env]` 의 `RCM_CI_PYTHON` 과 `RCM_CHROME` 이 macOS 경로였다. 그 뒤의 변경은 레포에 없다 | E1 이 잰다. 예시 프리셋(§4.5)은 PR3 전에 E1 과 맞춰 본다 |

### 스크립트 `scripts/ci/rcm-ci.sh`(기준 커밋)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F9 | `:41-42` 의 기본값은 `PY="${RCM_CI_PYTHON:-/opt/homebrew/bin/python3.11}"` 과 `SMOKE_PY="${RCM_CI_SMOKE_PYTHON:-/opt/homebrew/bin/python3.14}"` 다. `tests/test_rcm_ci_script.py:1165-1170` 이 그 두 문자열을 글자 그대로 잠근다 | 기본값은 글자 그대로 둔다. PATH 에서 찾는 길(`python3.11`, `python3.14`)은 그 뒤에 더하고 사람이 변수를 주지 않았을 때만 쓴다(결정 753) |
| F10 | `:53-57` 은 `cargo` 가 있으면 `$HOME/.cargo/bin` 을 PATH 맨 앞에 두고 `RCM_REQUIRE_RUST=1` 은 늘 켠다. 계획이 Rust 시험을 건너도 된다고 증명하지 못하면 Rust 시험이 돈다(`:66-85`, `:372-421`) | Rust 를 시험하는 실행에서 `cargo` 가 없는 기기는 초록일 수 없다. 새 검사는 그 일을 수집 오류(1)가 아니라 빠진 이름(75)으로 말한다 |
| F11 | `:109` 의 `token()` 은 `gh auth token --user monocsp` 로 토큰을 읽는다. `:111-120` 의 `post()` 는 토큰이 없거나 `RCM_TRIAL=1` 이면 `rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다` 를 찍고 0 을 돌려준다. 아무것도 올리지 않고 종료 코드도 건드리지 않는다 | 토큰이 없는 [오너 기기]에서 스크립트는 이미 조용하다(결정 751). 그런데 `:460-464` 를 보면 `mutcheck=only` 실행은 이때 아무것도 올리지 않고 0 으로 끝난다(결정 756) |
| F12 | `:122-123` 의 `fail()` 은 어느 단계에서든 `failure` 를 올리고 1 로 끝난다. 75 로 끝나는 단계는 없다. 「75 = 이 머신이 못 돌렸다」는 약속은 `scripts/ci/linux_checks.sh:6-9`, `CONTRIBUTING.md:179-183`, 감시기의 표(`templates/rcm_ci_config.py:313-314`)에만 있다 | [오너 기기]에 도구 하나가 없어도 `failure` 로 보인다. 코드 탓처럼 보이는 틀린 빨강이다. 결정 753 · 754 |
| F13 | `:169-190` 의 `ask_plan` 은 토큰이 있어야 한다. `tok=$(token)` 이 실패하면 계획은 `full` 이고 이유는 「monocsp 의 gh 토큰을 못 읽어 어느 조상이 초록인지 물을 수 없다」다. `:363-370` 의 `rust_clock` 도 토큰이 있어야 하고 없으면 Rust 시험이 돈다 | 토큰이 없는 기기는 늘 모든 단계를 돈다. 안전하지만 느리다. 결정 757 |
| F14 | `:440-443` 에서 `post pending` 다음에 `venv` 와 `deps` 가 돈다. 계획이 무엇이든 계획을 묻기 전이다. 그래서 `reuse` 실행에도 Python 과 `pip` 가 있어야 한다. `:472` 는 pytest-xdist 를 `-n 6` 으로 돌리고 `:495-496` 은 smoke 를 `$SMOKE_PY` 로 돈다. 스크립트에는 `umask` 도 Linux 전용 코드도 없다. `date`, `mktemp -d /tmp/rcmci.XXXXXX`, `pgrep -P`, `cmp`, `tr` 은 Linux 에서도 같게 돈다(읽어서 확인했고 Linux 에서 돌리지는 않았다) | 스크립트는 거의 그대로 Linux 에서 돈다. 빈 곳은 인터프리터, umask, 종료 75 경우, Chrome, 토큰이다 |
| F15 | `scripts/ci/linux_checks.sh`(206줄)에는 격리, 75 약속, 도구 확인(`need`, `:50`, 확인 `:121-137`)이 이미 있다. 그러나 `mutcheck` 를 전부 돌리고(`:162`, `run_mutcheck`), 계획도 흔들리는 시험의 재실행도 없으며 아무것도 올리지 않는다 | `rcm/ci` 의 바탕으로는 쓰지 않는다(결정 753). 오너가 2026-12-10 에 없앤 전체 mutcheck 비용이 돌아오기 때문이다(`CONTRIBUTING.md:95-101`) |
| F16 | `RCM_CHROME` 이 있으면 브라우저 시험은 반드시 돌아야 하고 Chrome 이 없으면 대조 실행이 빨개진다(`scripts/mutcheck.py:208`, `:398`). 2026-11-20 의 프리셋은 이 값을 macOS 경로로 두었다(`docs/m5r-workplan.md:571-612`, 오늘 값은 E1) | [오너 기기]에서 macOS 경로를 「건너뜀」으로 읽으면 안 된다. 결정 753 이 Chrome 을 검사 목록에 넣는다 |

### 중계와 건너뛰기(감시기 · 계획 도구)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F17 | 감시기는 `rcm run <preset> --source git_ref --ref <branch> --no-wait --by <label>` 로 잡을 낸다(`templates/rcm_ci_watch.py:979-980`). 풀은 적지 않는다 | 잡이 어디서 도는지는 프리셋이 정한다. 두 단계 모두 감시기를 바꿀 필요가 없다(결정 758) |
| F18 | 감시기는 자기가 낸 잡만 따라간다(`state["shas"]`, `:1045-1060`). 끝났는데 결과가 아직 오르지 않은 잡은 `HOOK_GRACE_SECONDS = 120`(`:74`, `:1089-1093`)만큼 기다린 뒤 `cc.terminal_status(...)` 를 올린다(`:1094-1108`, 로그 줄 `hook missed #N, posted it`). 다른 무엇도 상태를 올리지 않은 동안에는 `pending queued · #N` 과 `running · #N` 을 직접 올린다(`:1109-1117`). 한 바퀴는 50초다(`:69`) | 스스로 아무것도 올리지 않는 잡의 결과는 잡이 끝나고 120초에서 170초쯤 사이에 GitHub 에 닿는다. 운영에서 `[[notify]]` 훅(`templates/rcm_ci_status.py`)도 올리는지는 `—` 다(E2) |
| F19 | `templates/rcm_ci_config.py:299-334` 의 `terminal_status` 는 끝 상태를 이렇게 옮긴다. `succeeded` 는 `success` 와 `passed · #N · <요약>`, 종료 75 인 `failed` 는 `error` 와 `unavailable · #N · infra at <단계>`(`:313-314`), 그 밖의 종료로 끝난 `failed` 는 `failure` 와 `failed · #N · <단계 또는 요약>` 이다. `timed_out` 과 `lost` 는 `error` 이고 superseded 로 `cancelled` 된 잡은 `error` 와 `superseded · #N · by #M` 이다. 설명은 140자에서 자른다(`:32`, `describe`) | 토큰이 없는 기기에서는 중계가 이미 상태를 올리는 길의 전부다. M16 은 길을 더하지 않는다(결정 751) |
| F20 | `tools/ci_plan.py:99-108` 은 `rcm job N passed[…]`, `same files as …`, `documents only since …` 꼴의 설명만 초록으로 친다. `full_run_at` 은 `fullmatch` 를 쓴다(`:300-309`). 중계 글 `passed · #N · …` 은 어느 꼴에도 맞지 않는다(`:26-29` 가 그렇게 적었다) | [오너 기기]의 초록은 조상이 되지 않는다. 안전한 쪽이고 시간만 더 든다(결정 752) |
| F21 | `tools/ci_plan.py:513-541` 의 `gh_statuses` 는 `gh api` 를 부른다. 실패하면 `Unknown` 이 되고 계획은 `full` 이다(`:602-628`). 상태를 올린 계정(`creator`)은 `monocsp` 여야 한다(`:261-297`) | `gh` 가 없는 기기는 `full` 로 계획한다. 익명으로 읽는 길은 작은 추가이고 올린 계정 확인은 그대로 둔다(결정 757) |
| F22 | `.rcm/ci.toml`(13줄)은 `mode = "rcm"`, `fallback = "none"`, 그리고 `[rcm]` 의 `preset`, `context`, `push`, `creators` 다. 파서는 `[rcm]` 의 모르는 키를 거절한다(`templates/rcm_ci_config.py:98-101`, `:124`). 파일이 잘못되면 감시기는 `skip <sha12> mode=github why=bad_file` 을 남기고 아무것도 올리지 않는다(`:926-934`). `fallback = "none"` 이라 GitHub 가 대신 나서지도 않는다 | 새 키를 하나 더하면, 설치본이 레포보다 옛것인 [빌드 머신]에서 모든 PR 의 `rcm/ci` 가 멈춘다. 결정 758 은 키를 더하지 않는다 |
| F23 | 워커가 없는 잡은 `worker_down` 으로 기다린다. `fallback = "none"` 이면 감시기는 `#N worker_down but no fallback, waiting` 을 한 번 남기고 `queued · #N` 밖에는 아무것도 올리지 않는다(`:1118-1123`) | `rcm-ci` 를 풀 `linux` 에 묶으면 기기가 꺼진 동안 PR 이 끝없이 기다린다. 결정 749 가 그 안을 버린 까닭이다 |

### rcm 의 배치(서버, 설정)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F24 | `placement = "any-capable"` 이면 판정이 `eligible` 인 워커는 어느 풀에 있든 잡을 집을 수 있고 먼저 묻는 레인이 가져간다(`first-free`). `rcm run --pool X` 는 잡 하나를 풀 X 에 묶는다(`docs/configuration.md:2402-2426`). 프리셋의 `pools` 는 세션이 `--pool` 로 고를 수 있는 풀을 더 적는다(`:49`, `:1386`, `config.py:998-1001`) | 1단계는 `pools = ["linux"]`(손으로 낸다), 2단계는 `any-capable` 이다 |
| F25 | `sample = false` 인 프리셋은 시운전 대상이 되지 않는다. 명시한 `any-capable` 은 증명되지 않은 기기에도 그 잡을 준다(`docs/configuration.md:2617-2630`). `rcm-ci` 는 `sample = false` 다(`CONTRIBUTING.md:141-146`) | rcm 은 [오너 기기]가 `rcm-ci` 를 돌릴 수 있는지 스스로 증명하지 않는다. 증명은 손으로 한다(결정 760, LC20). M7 이 쓴 규칙과 같다(`docs/m7-workplan.md:1018`) |
| F26 | `machine_choice = "auto"` 는 중앙값이 있어야 고른다. `rcm-ci` 는 `sample = false` 라서 중앙값에 들지 않으므로 이 규칙은 first-free 를 벗어나지 않는다(`docs/configuration.md:2809-2822`, `:2891-2913`) | `any-capable` 에서는 먼저 묻는 기기가 잡을 가져간다. 빠른 기기를 고르는 규칙은 없다. [빌드 머신]에 미치는 효과는 `—` 이고 2단계 뒤에 본다(E4) |
| F27 | `[server] local_accept_any`(기본 true, `config.py:164`)는 서버 자신의 레인이 `any-capable` 잡을 집게 한다(`docs/configuration.md:2464`) | `rcm-ci` 가 `any-capable` 이 되면 `@local` 레인(하류 게이트 잡의 레인)도 스크립트만 있으면 `rcm-ci` 를 집을 수 있다. 스크립트가 있는지는 `—` 다(E6). 결정 759 가 이 확인을 설치 단계에 넣는다. 이 값을 false 로 두면 다른 `any-capable` 프리셋에도 영향이 간다(E5) |
| F28 | supersede(새 잡이 같은 조건의 옛 잡을 치우는 일)는 프리셋 · 브랜치 · 입력 · 요청자가 같고 같은 풀에서 기다리는 옛 잡을 치운다. `--pool linux` 와 기본 풀은 서로 다른 물음이다(`docs/configuration.md:3095-3114`, 규칙 8) | `any-capable` 잡은 한 풀의 물음이고 손으로 낸 `--pool linux` 실행은 다른 물음이다. LC9(live) 가 본다 |
| F29 | 종료 75 는 프리셋이 `[presets.retry]` 를 선언하지 않으면 보통의 `failed` 다(`docs/configuration.md:3328-3331`) | 예시 프리셋은 그것을 선언하면 안 된다. 재시도가 이어지면 기기의 결함이 가려진다. LC36 |
| F30 | 조용해진 워커의 잡은 `disconnect_grace_seconds`(기본 `max(600, L + 35)`) 동안 `running` 으로 남고 그 뒤 `lost`(`worker_unreachable`, `rcm wait` 종료 3)가 된다(`docs/configuration.md:1991-2005`). 나중에 돌아온 결과는 그것을 바꾸지 않는다 | 결정 750, LC4 |
| F31 | `concurrency_group = "rcm-ci"` 의 범위가 `pool` 이면 같은 풀의 잡만 막는다(`docs/configuration.md:2793-2807`) | 2단계에서는 풀마다 한 잡씩 동시에 돌 수 있다. 빨라지는 곳이 여기다. LC18 이 보인다 |
| F32 | 프리셋 명령은 절대 경로를 검사받는다. `script_paths` 는 `argv[0]` 이 절대 경로면 그것을, 뒤의 절대 경로 인자는 서버에 있을 때 그것을 잡는다(`core/capability.py:368-390`). 워커에 그 경로가 없으면 `script_missing` 이다 | 설치된 스크립트의 절대 경로는 Mac 에는 있고 루트 없는 Linux 계정에는 있을 수 없다(`/Users/<name>/…`). 결정 759 는 워커 자기 홈 아래에서 스크립트를 찾는 런처를 쓴다(`~/.config/rcm/scripts/rcm-ci.sh`, 설치 명령이 쓰는 폴더와 같다) |
| F33 | `linux-checks` 를 내는 것은 없고 그 잡은 상태를 올리지 않는다(`CONTRIBUTING.md:163-168`). 예시 파일 `examples/preset/linux-checks.toml` 은 `pool = "linux"` 이고 `requires` 에 `cargo` 와 `/usr/bin/nice` 가 있다(`:30-34`) | [오너 기기]의 PATH 는 이미 그 요구를 채운다. `examples/preset/rcm-ci-linux.toml` 은 같은 짜임을 따른다 |

### 시험 장치

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F34 | `tests/test_rcm_ci_script.py` 는 가짜 `gh`, `git`, 인터프리터, 가짜 `rcm` 으로 실제 스크립트를 돌린다(클래스 `Checkout` `:329`, 단계 표 `DOCS` · `PYTEST`, 로그 읽개 `Result` `:276`). `tests/test_linux_checks_job.py` 는 줄인 PATH 와 가짜 도구로 같은 일을 한다(`BASICS`, `FAKE`, `:30-60`). `tests/test_ci_connect_watch.py` 에는 감시기 시험대(가짜 GitHub, 가짜 `rcm`, 주입한 시계)가 있다. `tests/test_ci_plan.py` 는 `main(statuses=…, now=…)` 를 부른다 | LC 행마다 쓸 장치가 있다. 이 장치로 도는 행에는 Linux 기기가 필요 없다 |
| F35 | `scripts/mutcheck.py` 의 변이는 `Mutant(name, path, old, new, tests)` 이고 대상 줄 끝에 `# mutcheck: <name>` 닻이 붙는다(`:430` 부터, 예 `m15-ci-watch-taken-over-marked-after-failed-cancel`). `scripts/ci/rcm-ci.sh` 에는 이미 변이가 있다(`m7-trial-posts-status`, `m7-dev-fetch-failure-not-full`) | §7.2 |
| F36 | `rcm-ci.sh` 는 `::rcm::summary::…` 를 찍지만 `::rcm::step::` 표지는 찍지 않는다. 그래서 실패한 단계의 이름은 요약 안의 `FAIL at <STEP>` 으로만 상태에 닿는다. `::rcm::fail::<name>` 을 찍으면 서버가 `failed_step` 을 기록하고(`core/progress.py:8`, `:415-421`) 중계는 그것을 `infra at <name>` 으로 보인다 | 새 검사는 `::rcm::fail::tools` 를 찍는다 |

## 4. 설계

### 4.1 어디로 보내나 · 꺼졌을 때(결정 749 · 750, Q1 · Q2)

1단계는 오너가 적용한다. 운영 `rcm-ci` 에 `pools = ["linux"]` 와 §4.5 의 런처 argv 를 더한다. 그 줄을 지우고 `rcm reload` 하면 되돌아간다. PR 에는 바뀌는 것이 없다. 감시기가 내는 잡에는 `--pool` 이 없어서 그 잡은 `mac2` 에서 돈다. [오너 기기]에서 돌리려면 사람이 `rcm run rcm-ci --pool linux --source git_ref --ref <sha>` 를 낸다. 토큰이 없으니 상태는 올라가지 않는다. 증거는 잡의 끝 상태와 로그다(LC20).

2단계는 결정 760 의 증명과 #353(결정 761)이 끝난 뒤에 켠다. 프리셋에 `placement = "any-capable"` 을 둔다. 그러면 rcm 은 `mac2-worker`, [오너 기기], 그리고 빼지 않았다면(E6) `@local` 가운데 먼저 묻는 eligible 레인에 잡을 준다. 감시기는 그대로이고 어느 기기에서 돌았든 그 잡의 결과를 중계한다.

제출할 때 [오너 기기]가 꺼져 있으면 잡은 그 기기를 기다리지 않고 `mac2-worker` 가 집는다(LC17). 도는 도중에 죽으면 `disconnect_grace_seconds` 뒤에 잡이 `lost` 가 되고 상태는 `error · unavailable · #N · lost` 다(LC4). 되살리려면 새로 push 하거나 `rcm run rcm-ci --pool mac2 --source git_ref --ref <branch>` 를 낸다. 이 방법은 `CONTRIBUTING.md` 에 적는다. M16 에서는 잃은 잡을 자동으로 다시 내지 않는다.

버린 안과 까닭은 아래와 같다.

- (b) 기기가 살아 있는 동안 감시기가 `--pool linux` 로 고정한다. `.rcm/ci.toml` 에 새 키가 필요한데 옛 설치본은 그 키를 거절해 모든 PR 을 막는다(F22). 감시기를 다시 설치해야 하고 기기가 살아 있는지 보는 시험도 필요하다. 기기가 꺼지면 잡은 끝없이 기다린다(F23).
- (c) [빌드 머신]의 상태에 더해 필수가 아닌 두 번째 Linux 상태를 둔다. `linux-checks` 가 그렇게 될 수 있다. 안전하지만 부담을 옮기지 않고 더하며 새 context 와 중계가 필요하다. 오너는 CI 를 맡기자고 했지 검사를 더하자고 하지 않았다. Q1 에 「안 맡긴다」고 답하면 이 안을 대신 쓸 수 있게 남겨 둔다.
- (d) 모든 `rcm-ci` 를 [오너 기기]에 고정한다. 기기가 잠들면 모든 머지가 막힌다(F23).
- `lost` 뒤에 자동으로 다시 낸다. 같은 커밋이 두 기기에서 돌고 상태가 두 계열로 섞인다. 첫 물결은 손으로 한다(Q2).

### 4.2 상태를 올리는 길 · 초록의 쓰임(결정 751 · 752 · 758, Q3)

토큰은 [빌드 머신]에만 둔다. [오너 기기]에는 토큰이 없고 스크립트의 `post()` 는 이미 로그 한 줄을 남기고 0 을 돌려준다(F11). 결과는 감시기가 중계한다(F18 · F19). 새 코드도 새 키도 새 토큰도 없고 감시기와 훅 템플릿도 바뀌지 않는다.

[오너 기기]에서 온 `success` 의 설명은 `passed · #N · <요약>` 이다. 다른 `rcm/ci` 의 `success` 처럼 머지를 연다(`tools/merge_pr.py` 는 상태의 state 를 읽는다). 그러나 건너뛰기의 조상은 되지 않는다(F20). 그 브랜치의 다음 push 는 더 오래된 [빌드 머신]의 초록에서 계획하거나 모든 단계를 돈다.

버린 안은 둘이다. 첫째는 중계가 잡이 찍은 글을 `rcm job N passed…` 로 옮겨 쓰는 안이다. 그러면 잡이 계획 도구가 믿는 상태 글을 지어낼 수 있다. LC14 가 이 불변식을 시험한다. 둘째는 [오너 기기]에 쓰기 토큰을 두는 안이다. 오너는 토큰을 [빌드 머신]에만 두라고 늘 정해 두었다(「No secrets」, `AGENTS.md:19`).

`.rcm/ci.toml` 은 바이트까지 그대로다(LC5).

### 4.3 같은 검사만 초록이 된다(결정 753 · 754 · 755 · 756, Q4)

바뀌는 파일은 `scripts/ci/rcm-ci.sh` 하나다. 도구가 다 있는 [빌드 머신]에서는 달라 보이는 것이 없다.

새 검사 `tools` 를 더한다. 통과하면 `== tools` 줄을 찍지 않는 조용한 검사라서 `tests/test_rcm_ci_script.py` 의 단계 목록이 움직이지 않는다. 도구가 하나라도 빠졌으면 `::rcm::fail::tools` 와 `::rcm::summary::cannot run rcm-ci here: <names>` 를 찍고 75 로 끝난다. 감시기는 `error · unavailable · #N · infra at tools` 를 보인다. 빠진 이름은 한 번에 모두 댄다. 무엇을 요구하는지는 계획에 따라 다르다. 쓰지도 않을 도구 때문에 `reuse` 실행이 거절되면 안 되기 때문이다.

| 계획 | 검사하는 도구 |
|---|---|
| 어느 계획이든 | `$PY` 가 Python 3.11.x 인가([빌드 머신]의 최저 판), `git`, `gitleaks` |
| `docs` · `full` | 위에 더해 `node`, `$SMOKE_PY` 가 Python 3.14.x 인가 |
| `full` | 위에 더해 Rust 시험이 돌면 `cargo`, 그리고 Chrome. full 실행에서 브라우저 시험은 [빌드 머신]에서처럼 필수이고 스크립트는 `RCM_CHROME` 을 정해 내보낸다 |

어느 계획에나 드는 부분은 `venv` 전에 먼저 돈다. 계획에 따라 달라지는 부분은 `ask_plan` 바로 뒤에 돈다. 계획은 그때에야 정해지기 때문이다.

기기마다 다른 도구인 인터프리터 둘과 Chrome 은 한 규칙을 따른다. `PY`, `SMOKE_PY`, Chrome 은 [빌드 머신]의 경로를 글자 그대로 기본값으로 지닌다(F9). `tests/test_rcm_ci_script.py:1165-1170` 이 두 Python 문자열을 잠그고 있고 Chrome 의 기본값은 2026-11-20 의 macOS 경로다(E1 로 확인한다). 변수를 주지 않았고 그 기본 파일도 없을 때만 스크립트가 PATH 에서 이름을 찾는다. 찾는 이름은 `python3.11`, `python3.14`, 그리고 `google-chrome`, `google-chrome-stable`, `chromium` 이다. 변수를 줬는데 그 파일이 이 기기에 없으면 75 다. 사람이 준 값을 조용히 다른 것으로 바꾸지 않는다(LC25). PATH 에서 무엇을 가져왔는지는 판과 함께 로그 한 줄로 남긴다(`rcm-ci: … from PATH`, LC24). [빌드 머신]에서는 새 줄이 찍히지 않는다.

판의 둘째 숫자가 다르면 75 다. 3.11 자리에 3.12 가 오거나 3.14 자리에 3.13 이 오는 경우다(LC26). 오너는 워커의 사용자 영역에 3.11 과 3.14 를 깐다. 3.12 로 낸 초록은 3.11 도 3.14 도 증명하지 않는다. `pyproject.toml:13` 은 `requires-python >=3.11.4` 이고 smoke 는 [빌드 머신]에서 3.14 로 돈다.

프리셋 하나가 두 기기를 맡으므로 예시는 `[presets.env]` 에서 `RCM_CI_PYTHON`, `RCM_CI_SMOKE_PYTHON`, `RCM_CHROME` 을 뺀다. 셋 모두 [빌드 머신]의 경로를 담고 있다. 이 변수들은 새 `rcm-ci.sh` 를 [빌드 머신]에 설치한 뒤에만 뺀다. 옛 스크립트에는 Chrome 기본값이 없어서 변수를 먼저 빼면 [빌드 머신]에서 브라우저 시험이 선택 사항이 되기 때문이다(§9, S1 다음에 S3).

종료 코드 75 는 `tools` 와 아래의 `mutcheck=only` 경우에서만 나온다. 기존 단계는 모두 지금처럼 1 로 끝나고 `failure` 를 올린다(LC22, LC33). [빌드 머신]이 올리는 상태 글도 그대로다(LC33).

스크립트는 시작할 때 `umask 022` 를 건다(F4). Mac 의 기본값이 이미 022 라서 [빌드 머신]에는 해가 없다.

토큰이 없어 상태를 올리지 못하는 `mutcheck=only` 실행은 「cannot post rcm/mutcheck」를 남기고 75 로 끝난다. 0 으로 끝나는 일은 없다(F11). 토큰이 있으면 오늘과 똑같다(LC7). 이런 실행은 `--pool mac2` 로 내라고 문서에 적는다.

버린 안은 셋이다. `linux_checks.sh` 를 `rcm/ci` 에 쓰는 안은 전체 mutcheck 를 돌고 계획과 재실행이 없다(F15). Python 3.12 를 받고 요약에 그렇다고 적는 안은 오너가 고를 수 있게 Q4 의 b 로 남겼다. `venv` 와 `deps` 의 실패를 75 로 바꾸는 안은 [빌드 머신]의 상태 글을 바꾼다. 「없는 도구는 코드의 실패가 아니다」라는 주장에도 필요하지 않다.

### 4.4 토큰 없는 계획(결정 757, Q5)

`tools/ci_plan.py --anonymous` 는 `gh` 도 토큰도 없이 공개 커밋의 상태를 읽는다(`urllib`, `https://api.github.com/repos/<slug>/commits/<sha>/statuses?per_page=100`). `verdict` 와 올린 계정(`monocsp`) 확인은 같다. 어떤 실패든(403 속도 제한, 네트워크, 해석) `Unknown` 이 되고 계획은 `full` 이다. 로그인하지 않은 GitHub 읽기는 주소마다 시간당 60번까지다. 계획은 파일이 같거나 문서만 다른 조상만 묻기 때문에(`tools/ci_plan.py:15-24`, `:333-351`) 부르는 횟수가 몇 번에 그친다. 한도에 걸리면 계획은 로그에 이유를 남기고 `full` 이 된다. `reuse` 가 되는 일은 없다.

`rcm-ci.sh` 는 `token()` 이 실패할 때만 `--anonymous` 를 붙인다. 토큰과 `gh api` 를 쓰는 [빌드 머신]의 길은 그대로다(LC34). 계획 도구는 실행할 때마다 `origin/dev` 에서 가져오므로(`rcm-ci.sh:179`) 이 깃발 때문에 다시 설치할 필요는 없다. 깃발을 모르는 옛 도구는 2 로 끝나고 계획은 `full` 이다(`:187-189`).

`rust_clock`(`:363-370`)도 dev 끝의 상태를 같은 방법으로 익명으로 읽는다. 읽기에 실패하면 Rust 시험이 돈다.

버린 안은 둘이다. [오너 기기]에 읽기 전용 GitHub 토큰을 두면 지키고 바꾸고 설명할 비밀이 하나 더 생긴다. 그 기기에서 늘 `full` 을 돌면 문서만 바뀐 PR 도 느린 기기에서 전체 시간을 쓴다. 계획별 비율은 `—` 다(E4).

Q5 의 기본값은 a(익명으로 읽는다)다. 오너가 b 로 답하면 PR2 를 빼고 LC30~LC32, LC34, 결정 757 도 함께 뺀다. 그러면 이 명세는 [오너 기기]가 늘 모든 단계를 돈다고 적는다.

### 4.5 예시 프리셋 · 설치 순서(결정 759 · 760 · 761 · 762, Q6 · Q7 · Q8)

레포에 두는 것은 넷이다. 새 파일 `examples/preset/rcm-ci-linux.toml`, `CONTRIBUTING.md` 의 새 절 「rcm-ci on a Linux worker」, F6 의 고친 문장, `CHANGELOG.md` 다. 예시 파일은 프리셋 전체가 아니라 오너의 `rcm-ci` 에 더할 변경을 담는다. 머리에는 오너가 할 일과 그 차례를 적고 `rcm reload --dry-run` 을 먼저 하라고 적는다.

예시에 드는 것은 아래와 같다. 경로는 `~` 로 적는다.

- 1단계는 `pools = ["linux"]` 다.
- 2단계는 `placement = "any-capable"` 이다.
- 런처 argv 는 두 기기에 같다: `["/usr/bin/nice", "-n", "10", "/bin/bash", "-c", '<script>']`. `<script>` 는 `$HOME/.config/rcm/scripts/rcm-ci.sh` 를 찾는다. 없으면 `::rcm::summary::rcm-ci.sh is not installed on this machine` 을 찍고 75 로 끝난다. 있으면 `exec /bin/bash "$f"` 를 한다. 스크립트의 절대 경로가 argv 에 없으므로 `script_missing`(F32)이 기기를 빼는 일이 없다. 스크립트가 없는 기기는 127(`failure`)이 아니라 75 를 낸다(LC37).
- `[presets.env]` 에서 `RCM_CI_PYTHON`, `RCM_CI_SMOKE_PYTHON`, `RCM_CHROME` 을 빼고 차례에 관한 경고를 함께 적는다. 기본값은 스크립트에 있고 나머지는 스크립트가 찾는다(§4.3). `requires` 는 바꾸지 않는다. 들어 있는 `/usr/bin/nice`, `git`, `node`, `gitleaks` 는 S2 를 마치면 두 기기에 다 있다.
- `[presets.retry]` 는 두지 않는다(F29). `sample = false` 는 그대로다(F25). `concurrency_group`, `supersede`, `timeout_seconds` 도 그대로 둔다. 느린 기기에 맞는 `timeout_seconds` 는 증명을 돌리기 전까지 `—` 이고 LC20 이 걸린 시간을 기록한다.

오너가 할 일의 차례는 §5 의 운영 순서 표에 있다. 두 기기에 설치하고 [오너 기기]에 도구를 깔고 1단계 패치를 적용한다. 그다음 `rcm check` 와 `rcm machines --json` 으로 [오너 기기]에서 `rcm-ci` 가 `ok` 인지 본다. 메인 세션이 증명 N = 10 번을 돌린다(결정 760). #353 이 머지되면(결정 761) 2단계를 켜고 한 주 동안 지켜본다. 되돌리려면 그 줄을 지우고 `rcm reload` 한다.

증명(결정 760)에서는 [빌드 머신]에서 초록이던 서로 다른 커밋 열 개를 [오너 기기]에서 하나씩 돌린다.

```sh
rcm run rcm-ci --pool linux --source git_ref --ref <sha> -f plan=full --no-wait
```

열 개 모두 `succeeded` 와 종료 0 으로 끝나야 한다. 다른 결과가 하나라도 나오면 개수를 처음부터 다시 센다. 75 는 예외로, 까닭을 고치고 다시 돌린다(M7 의 규칙, `docs/m7-workplan.md:1018`). 걸린 시간은 보고에 넣고 그것으로 `timeout_seconds` 를 정한다.

PR 코드를 따로 격리하는 장치는 더하지 않는다(결정 762, Q8). [오너 기기]의 워커는 루트 없는 컨테이너에서 돈다. 같은 저장소의 PR 만 제출되고(포크 가드, LC10), [빌드 머신]도 같은 코드를 자기 실제 홈에서 돌린다.

### 4.6 이 명세가 건드리는 얼린 계약(결정 765)

| 계약 | 바뀌나 | 까닭 |
|---|---|---|
| `schema_version`(`/api/status`) · DB 버전 · 마이그레이션 | 안 바뀐다 | 서버 코드를 안 고친다 |
| 와이어(요청 · 응답 본문, 워커 프로토콜, `/api/health` 기능 키) | 안 바뀐다 | 같다 |
| `rcm` 종료 코드 · 명령 · 플래그 | 안 바뀐다 | 같다 |
| `.rcm/ci.toml` 키 · 템플릿 세 스크립트 | 안 바뀐다 | 결정 758 |
| 커밋 상태 글(`rcm job N running`, `rcm job N passed…`, `same files as …`, `documents only since …`) | 안 바뀐다 | [빌드 머신] 길의 바이트가 그대로다(LC33). 조상 판정은 이 글을 읽는다 |
| `scripts/ci/rcm-ci.sh` 의 종료 코드 | 더한다: 75 = 이 머신이 못 돌렸다 | 새 단계 `tools` 와 상태만 올리는 실행이 못 올릴 때. 1 과 0 의 뜻은 그대로. 설치된 사본은 오너가 갱신한다 |
| `scripts/ci/rcm-ci.sh` 의 환경 변수 | 안 바뀐다 | `RCM_CI_PYTHON` · `RCM_CI_SMOKE_PYTHON` 의 글자 기본값 그대로 |
| `tools/ci_plan.py` 의 CLI | 더한다: `--anonymous` | 옛 도구는 모르는 깃발이라 2 로 끝나고 계획은 full 이다 |
| 프리셋 예시 · 운영 프리셋 | 예시 파일을 더한다 | 운영 설정은 오너가 적용한다 |

### 4.7 설치된 사본이 둘이 된다

M16 뒤에는 두 기기가 각자 설치한 `rcm-ci.sh` 사본을 돌린다. 둘 다 같은 명령(`CONTRIBUTING.md:131-140`)으로 설치한다. [오너 기기]의 사본이 옛것이어도 닫힌 쪽으로 실패한다. 옛 `fail()` 은 1 과 `failure` 로 끝나므로 얻지 못한 초록을 내지 않는다. 판이 어긋나서 치르는 값은 틀린 빨강이고 틀린 초록은 생기지 않는다. 스크립트의 첫 로그 줄은 그대로 두고 사본의 판을 찍는 줄은 범위 밖이라 더하지 않는다.

## 5. 작업 분할과 병렬

「검사 레인」 칸은 PR 을 머지하기 전에 검증을 얼마나 깊게 하는지를 정한다(`workplan` 스킬 「Lane」).

동시에 짓는 PR 은 셋까지다. PR0 이 머지되면 PR1 이 시작한다. PR2 와 PR3 은 PR1 이 머지된 뒤 함께 시작한다(셋 이하). 머지 차례는 PR0, PR1, PR2, PR3 이다. 머지하기 전에 지금의 `origin/dev` 를 자기 브랜치에 합치고 그 head 에서 `rcm/ci` 를 다시 받는다(합치는 일은 메인 세션, rebase 없음).

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 겹치는 파일과 머지 순서 | 검사 레인(추천 · 까닭) |
|---|---|---|---|---|---|---|---|
| PR0 | `docs/m16-rcm-ci-on-linux-pool-workplan`(이 명세 PR) | 이 명세 + `PLAN.md`: 머리 줄 v2.24, v2.24 문단, M16 마일스톤 항목(M15 항목 `PLAN.md:690` 뒤), 결정 범위 줄(`PLAN.md:813` 에 「748~765 는 M16 명세 §11」). 결정 페이지의 답이 기본값과 다르면 글은 답을 따른다 | 결정 페이지 답 | 0 | — | `PLAN.md` 를 여는 다른 명세 PR 과 → 늦게 머지하는 쪽이 dev 를 받는다 | —(명세 PR) |
| PR1 | `feat/rcm-ci-script-runs-on-linux` | §4.3: 새 조용한 검사 `tools`(종료 75), 인터프리터 PATH 대체와 판 번호 검사, Chrome 이름, `umask 022`, 상태만 올리는 실행의 75. 감시기 중계가 풀 `linux` 잡에 그대로 맞는지 잠그는 시험(코드 변경 없음) | PR0 머지 | 1 | — | `scripts/ci/rcm-ci.sh` · `tests/test_rcm_ci_script.py`(PR2 도 연다) · `scripts/mutcheck.py` · `CHANGELOG.md`. PR1 이 먼저 머지된다 | **full** · 머지를 여는 판정 스크립트를 고친다(틀린 초록 = 되돌릴 수 없는 머지, edge-scope) · 토큰을 다룬다(보안 조건) · 프로세스 · 시그널(`umask` · 워커 끊김, LC4 · LC9 실기) |
| PR2 | `feat/ci-plan-reads-public-statuses` | §4.4: `tools/ci_plan.py --anonymous`, `rcm-ci.sh` 의 `ask_plan` · `rust_clock` 이 토큰이 없을 때만 그 깃발을 쓴다 | PR1 머지 | 2 | PR3 | `scripts/ci/rcm-ci.sh` · `tests/test_rcm_ci_script.py` 를 PR1 다음에. `tools/ci_plan.py` · `tests/test_ci_plan.py` 는 이 명세에서 PR2 만 | **full** · 틀린 건너뛰기는 틀린 초록이다 · 밖(GitHub)에서 읽은 글을 믿는다(보안 조건) |
| PR3 | `docs/rcm-ci-linux-preset-and-install` | §4.5: `examples/preset/rcm-ci-linux.toml`, `CONTRIBUTING.md` 의 새 절과 고친 문장(F6), `AGENTS.md` · `CLAUDE.md` 의 한 문장, `CHANGELOG.md`, 예시의 시험(읽힘 · 런처 · 두 단계의 배치) | PR1 머지 | 2 | PR2 | `CONTRIBUTING.md` · `AGENTS.md` · `CLAUDE.md` · `CHANGELOG.md` · `scripts/mutcheck.py` 는 더하기만이어도 글자가 겹친다 → PR2 와 먼저 머지되는 쪽이 이기고 다른 쪽은 dev 를 합친다 | **short** · 문서와 예시 파일과 시험뿐, `src/` 변경 없음, 다섯 조건에 안 걸린다. 두 풀의 배치 시험은 가짜 워커의 e2e 로 잠그고, 진짜 기기의 확인(LC18 · LC20 · LC27 · LC28)은 운영 순서의 몫이다 |

PR 마다 고치는 파일은 아래와 같다.

| PR | owns | shared(더하기만) |
|---|---|---|
| PR0 | `docs/m16-workplan.md`(새) | `PLAN.md`(머리 줄, v2.24 문단, `:690` 뒤 M16 항목, `:813` 결정 범위 줄) |
| PR1 | `tests/test_rcm_ci_linux_m16.py`(새) · `tests/test_ci_relay_linux_m16.py`(새) · `tests/test_e2e_rcm_ci_linux_m16.py`(새, 시험 서버의 풀 `linux` 시험 워커) | `scripts/ci/rcm-ci.sh` · `tests/test_rcm_ci_script.py`(기존 시험은 한 줄도 안 바꾼다. 필요한 도우미만 더한다) · `scripts/mutcheck.py` · `CHANGELOG.md` |
| PR2 | `tests/test_ci_plan_anonymous_m16.py`(새) | `tools/ci_plan.py`(`gh_statuses` 곁에 읽기 함수, `_parser` 의 깃발, `main`) · `tests/test_ci_plan.py`(더하기만) · `scripts/ci/rcm-ci.sh`(`ask_plan` · `rust_clock`, PR1 다음) · `tests/test_rcm_ci_script.py`(PR1 다음) · `scripts/mutcheck.py` · `CHANGELOG.md` |
| PR3 | `examples/preset/rcm-ci-linux.toml`(새) · `tests/test_docs_rcm_ci_linux_m16.py`(새) · `tests/test_e2e_rcm_ci_pools_m16.py`(새) | `CONTRIBUTING.md` · `AGENTS.md` · `CLAUDE.md` · `CHANGELOG.md` · `scripts/mutcheck.py`(해당 없으면 안 건드림) |

문서를 읽는 시험 파일은 `tests/test_docs_*.py` 꼴이라 `tests/doc_readers.txt` 에 줄을 더하지 않는다. `tests/test_e2e_rcm_ci_pools_m16.py` 가 `examples/preset/rcm-ci-linux.toml` 을 읽어도 문서가 아니라 설정 파일이다(`tests/test_linux_checks_job.py` 가 `linux-checks.toml` 을 읽는 것과 같다). 시험이 `CONTRIBUTING.md` 를 읽으면 그 시험은 `tests/test_docs_rcm_ci_linux_m16.py` 안에 둔다.

운영 순서는 PR 이 아니다. 오너와 메인 세션이 아래 차례로 한다.

| 순서 | 일 | 누가 | 앞서야 하는 것 |
|---|---|---|---|
| S1 | 새 `rcm-ci.sh` 를 [빌드 머신]과 [오너 기기]에 설치(같은 명령) | 오너 | PR1 · PR2 머지 |
| S2 | [오너 기기]에 Python 3.11 · 3.14, Chrome, gitleaks, node 22 를 깔고 서비스의 PATH 에 둠(cargo 는 이미 있다) | 오너 | S1 |
| S3 | 1단계 예시를 운영 `rcm-ci` 에 적용(`rcm reload --dry-run` 뒤 `rcm reload`), `@local` 레인이 `rcm-ci` 를 집을 수 있는지 확인 | 오너 | PR3 머지, S2 |
| S4 | `rcm check` · `rcm machines --json` 로 [오너 기기]에서 `rcm-ci` 가 `ok` 인지 확인 | 메인 세션 | S3 |
| S5 | 증명 열 번(LC20), 시간 기록 | 메인 세션 | S4 |
| S6 | #353 머지(LC27 · LC28) | 오너 · 메인 세션 | — |
| S7 | 2단계 켜기(`placement = "any-capable"`), LC18 확인, 한 주 보기 | 오너 | S5 · S6 |
| S8 | 되돌리기: 그 줄을 지우고 `rcm reload` | 오너 | 언제든 |

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 1 | 결정 페이지 답을 §11 에 옮김 · 명세 PR 머지 · PLAN.md 머리 줄 v2.24, M16 항목, 결정 범위 줄 | PR0 | — | 대기 |
| 2 | 새 검사 `tools`: Python 3.11 · 3.14 판 번호, PATH 대체, 명시한 변수가 없으면 75, node · git · gitleaks · cargo · Chrome, 종료 75 와 `::rcm::fail::tools`, 계획별 범위 (LC21 · LC24 · LC25 · LC26) | PR1 | 1 | 대기 |
| 3 | 시험이 실패하면 두 기기 다 1, `umask 022`, [빌드 머신] 길 바이트 그대로 (LC22 · LC23 · LC33) | PR1 | 2 | 대기 |
| 4 | 상태만 올리는 실행: 토큰 없으면 75, 있으면 오늘대로, 감시기가 안 낸 잡은 0건 (LC6 · LC7 · LC8) | PR1 | 2 | 대기 |
| 5 | 감시기 중계가 풀 `linux` 잡에 맞음: 행복 경로 · 상태 순서 · 끝 상태 표 · 지연 두 한계 · 새 키 없음 · 포크 가드 · 비밀 (LC1 · LC2 · LC3 · LC5 · LC10 · LC11 · LC12 · LC35) | PR1 | 1 | 대기 |
| 6 | 시험 서버 실기(풀 `linux` 시험 워커): 도는 도중에 끊긴 워커, 새 push 가 도는 잡을 치우는 일 (LC4 · LC9) | PR1 | 5 | 대기 |
| 7 | `tools/ci_plan.py --anonymous` · 읽기 실패는 full · 만든 이 계정만 · 조상 판정 불변식 (LC13 · LC14 · LC15 · LC30 · LC31 · LC32) | PR2 | PR1 머지 | 대기 |
| 8 | `rcm-ci.sh` 가 토큰이 없을 때만 깃발을 쓴다, [빌드 머신] 길은 그대로 (LC34) | PR2 | 7 | 대기 |
| 9 | 예시 프리셋 `rcm-ci-linux.toml`: 읽힘 · 재시도 없음 · 런처 · 두 단계의 배치 · 판정표 (LC16 · LC17 · LC19 · LC29 · LC36 · LC37) | PR3 | PR1 머지 | 대기 |
| 10 | `CONTRIBUTING.md` 의 새 절과 고친 문장, `AGENTS.md` · `CLAUDE.md`, `CHANGELOG.md` (LC38) | PR3 | 9 | 대기 |
| 11 | S1~S4: 설치 · 도구 · 1단계 적용 · 판정 확인 | — (오너 · 메인 세션) | PR1 · PR2 · PR3 머지 | 대기 |
| 12 | S5: 증명 열 번과 시간 기록 (LC20) | — (메인 세션) | 11 | 대기 |
| 13 | S6: #353 머지 뒤 Linux 의 mutcheck (LC27 · LC28) | — | #353 머지 | 대기 |
| 14 | S7: 2단계 켜기 · 두 기기가 다 놀 때 한 잡 (LC18) · 한 주 보기 | — (오너) | 12 · 13 | 대기 |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 `scenario-author` 의 표(`.verify/handoff/m16/scenarios-LC.md`)로 만들었다. 그 표는 LC1~LC25 와 뺀 줄 셋, 오너에게 물을 질문 아홉으로 되어 있었다. 바뀐 것은 §12.2 에 있다. 한 행은 관찰할 수 있는 결과 하나다.

시나리오 칸 끝의 `(live)` 는 pytest 가 아니라 실기로 증명하는 행이다. 실기는 시험 워커를 띄운 시험 서버이거나 오너의 기기다. `(live)` 행은 여섯이다. LC4 와 LC9 는 PR1 이 시험 서버에서 증명한다. LC18 · LC20 · LC27 · LC28 은 PR 칸이 「운영」인 행이고 오너와 메인 세션이 실제 기기에서 증명한다. PR3 은 short 레인이지만 두 풀의 배치 행(LC16 · LC17 · LC19 · LC29)은 가짜 워커를 쓰는 e2e 로 잠근다. 실제 두 기기가 잡을 다투는 경우(LC18)는 2단계를 켠 뒤의 운영 확인이다.

기준 커밋에서 `./.venv/bin/python tools/scenario_trace.py .verify/handoff/m16/P1-1-material.md --tests tests/` 는 38개 ID(live 6개) 가운데 시험이 태그한 것이 0개라고 답했다. 문제 32건은 모두 `missing` 이었고 live 가 아닌 32개 행에 아직 시험이 없다는 뜻이다. 형식 · 중복 · 고아 · 충돌 문제는 없었다. `tests/test_scenario_trace.py` 는 `docs/` 를 읽으므로 이 문서의 행은 PR1~PR3 이 시험에 태그를 달 때까지 `missing` 으로 보인다. 앞서 승인된 명세들도 PR 전에는 그랬다.

<!-- scenario-prefix: LC -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| LC1 | [행복 경로] [오너 기기](풀 `linux`)가 같은 저장소 PR 의 head 를 받아 `succeeded` 로 끝낸다. `.rcm/ci.toml` 은 `fallback = "none"` 이다 | 잡이 끝나고 120초를 넘긴 첫 바퀴 뒤 그 sha 의 최신 `rcm/ci` 는 `success` 이고, 올린 계정은 `monocsp` 이며, 설명은 `passed · #<잡 번호> · …` 로 140자 이하다 | 단위: `tests/test_ci_connect_watch.py` 의 rig(가짜 GitHub · 가짜 rcm)에 풀 `linux` 잡 문서를 준다 | PR1 |
| LC2 | [상태 순서] 같은 잡이 `queued` 에서 `running` 을 거쳐 끝나기 전까지 | 잡이 `succeeded` 가 되기 전에 올라간 `rcm/ci` 는 `queued · #N` 과 `running · #N` 둘이고 둘 다 `pending` 이다. `success` 는 하나도 없다 | 단위(같은 rig) | PR1 |
| LC3 | [끝 상태 → 상태 표] [오너 기기]에서 끝난 잡이 `succeeded`, `failed`(종료 1), `failed`(종료 75), `timed_out`, `lost`, `cancelled`(superseded)다. 감시기가 120초 뒤 중계한다 | `success` 는 `succeeded` 에서만 나온다. 나머지는 차례로 `failure` + `failed · #N · <단계>`, `error` + `unavailable · #N · infra at <단계>`, `error` + `unavailable · #N · timed out`, `error` + `unavailable · #N · lost`, `error` + `superseded · #N · by #M` 이다 | 단위(같은 rig, 잡 문서 여섯 종) | PR1 |
| LC4 | [끊긴 워커] [오너 기기]의 워커 프로세스가 `running` 인 잡의 도중에 죽는다(시험 서버의 풀 `linux` 시험 워커에 `kill -9`, 서버의 `disconnect_grace_seconds` 는 하한으로) (live) | 시한이 지난 뒤 잡은 `lost`(`rcm wait` 종료 3)이고 그 sha 의 `rcm/ci` 는 `error` + `unavailable · #N · lost` 이다. 워커가 돌아와도 `success` 는 올라가지 않는다 | live: 시험 서버 · 풀 `linux` 시험 워커 · 가짜 GitHub. `rcm jobs --json` 의 state, `rcm wait --job N` 종료 코드, 가짜 GitHub 의 상태 목록 | PR1 |
| LC5 | [옛 설치본] 이 마일스톤이 끝난 레포의 `.rcm/ci.toml` 을 기준 커밋(`3f4be5eb`)의 `rcm_ci_config.parse()` 로 읽는다 | 오류 없이 읽힌다. `.rcm/ci.toml` 은 한 글자도 안 바뀌고 `RCM_KEYS` · `TOP_KEYS` 도 그대로다. 그래서 옛 설치본이 `unknown key(s) in [rcm]` 로 모든 PR 의 상태를 막는 길이 없다 | 단위: 기준 커밋의 파서 사본과 레포의 파일 | PR1 |
| LC6 | [상태만 올리는 실행 · 토큰 없음] `-f mutcheck=only` 로 낸 잡이 `gh` 로그인이 없는 머신에서 돈다 | 모든 단계가 초록이어도 종료 75 이고 `rcm/mutcheck` 의 `success` 를 올리는 호출은 0건이다. 로그는 상태를 못 올린다고 말한다 | 단위: `tests/test_rcm_ci_linux_m16.py`(가짜 도구, `gh` 없음) | PR1 |
| LC7 | [상태만 올리는 실행 · 토큰 있음] 같은 `-f mutcheck=only` 가 토큰이 있는 머신에서 돈다 | 오늘처럼 `rcm/mutcheck` 에 `success` 와 `rcm job N mutcheck passed` 를 올리고 종료 0 이다 | 단위(같은 파일) | PR1 |
| LC8 | [감시기가 낸 적 없는 잡] 사람이 `rcm run rcm-ci` 로 낸 잡(감시기의 `state["shas"]` 에 없다)이 [오너 기기]에서 끝난다 | 감시기는 그 잡의 상태를 0건 올린다(오늘 동작을 잠근다). 문서가 `--pool mac2` 로 내라고 적는다는 것은 LC38 이 본다 | 단위(감시기 rig) | PR1 |
| LC9 | [새 push · 낡은 head] 첫 push 의 잡이 [오너 기기]에서 `running` 인데 같은 브랜치에 두 번째 push 가 온다. 프리셋은 `supersede = "all"` 이다 (live) | 옛 잡은 `cancelled`, `cancelled_by = "superseded"`, `superseded_by = <새 잡>` 으로 끝나고 옛 sha 에는 `error` + `superseded · #N · by #M` 만 올라간다. 새 잡이 [오너 기기]의 비어진 레인에서 `running` 이 된다 | live: 두 `rcm run … --no-wait` 를 이어서(시험 서버, 풀 `mac2` 와 `linux` 시험 워커). `rcm jobs --json` 의 state · `superseded_by` · pool, 시험 워커의 `ps` | PR1 |
| LC10 | [포크 가드] 같은 저장소가 아닌 PR(포크, 지워진 포크, `dependabot[bot]`)의 head | 어느 풀에도 제출되지 않는다: `rcm run` 호출 0건. [오너 기기]가 개인 기기여도 이 가드는 그대로다 | 단위(감시기 rig, `cc.is_fork` 표) | PR1 |
| LC11 | [비밀 · 잡 환경] [오너 기기]에서 도는 `rcm-ci` 잡 | 잡의 환경에 `GH_TOKEN` · `GITHUB_TOKEN` 이 없고, 로그에 `rcm-ci: gh 토큰을 못 읽어 상태를 못 올린다` 가 남고, 가짜 `gh` 의 호출 기록에 GitHub 요청이 0건이다 | 단위: `tests/test_rcm_ci_linux_m16.py`(`gh` 없음) | PR1 |
| LC12 | [비밀 · 어디에도 없음] 감시기 쪽에만 가짜 토큰 문자열을 둔 시험 서버에서 [오너 기기] 잡이 한 번 돈다 | 잡 폴더, `GET /jobs/N`, `rcm jobs --json`, 이벤트, 워커 로그 어디에도 그 문자열이 0건이다(`grep -rF`) | e2e: `tests/test_e2e_rcm_ci_linux_m16.py`(풀 `linux` 시험 워커) | PR1 |
| LC13 | [중계 초록은 조상이 아니다] 어느 커밋의 최신 `rcm/ci` 가 `success` 이고 `monocsp` 가 올렸고 설명이 `passed · #4801 · ALL GREEN abc1234` 다 | `ci_plan.verdict()` 는 초록이 아니라 「전체 실행의 시각을 말하지 않음」을 낸다. 그 커밋과 파일이 같거나 문서만 다른 자식의 계획은 `plan=full` 이고 이유에 그 말이 든다 | 단위: `tests/test_ci_plan_anonymous_m16.py`(`main(statuses=가짜, now=…)`) | PR2 |
| LC14 | [위조한 요약] 잡이 `::rcm::summary::rcm job 9 passed` 를 찍고 `succeeded` 로 끝난다 | 중계된 설명은 `passed · #N · rcm job 9 passed` 이고 `verdict()` 는 이것을 초록으로 치지 않는다. 설명은 140자 이하다 | 단위(같은 파일, 설명 네 종: 맞는 꼴 · 한 글자 다른 꼴 · 140자 넘는 꼴 · 위조 꼴) | PR2 |
| LC15 | [다른 계정의 초록] 최신 `rcm/ci` 가 `success` 인데 `monocsp` 가 아닌 계정이 올렸다 | 조상으로 안 치고 `plan=full`, 이유에 「다른 사람이 올림」이 든다 | 단위(같은 파일) | PR2 |
| LC16 | [오너 기기만 지정 · 꺼짐] 1단계 설정에서 사람이 `rcm run rcm-ci --pool linux` 로 냈는데 풀 `linux` 에 살아 있는 워커가 없다 | 잡은 `queued` 에 남고 사유는 `worker_down` 이며, `rcm run` 이 그렇다고 말한다. 어떤 상태도 `success` 가 아니다 | e2e: `tests/test_e2e_rcm_ci_pools_m16.py`(풀 `mac2` 가짜 워커만 띄움) | PR3 |
| LC17 | [기본 길 · 꺼짐] 2단계 설정에서 풀 `linux` 의 워커가 없고 풀 `mac2` 의 레인이 비어 있다 | 감시기처럼 `--pool` 없이 낸 잡을 `mac2` 워커가 기다림 없이 집어 `running` 이 된다. `worker_down` 사유는 한 번도 안 나온다 | e2e(같은 파일) | PR3 |
| LC18 | [둘 다 비어 있음] 2단계 설정에서 한 PR 을 push 했을 때 [빌드 머신]의 `mac2` 레인과 [오너 기기]가 둘 다 놀고 있다 (live) | 그 sha 의 잡은 정확히 한 개이고 기기도 하나다. 그 sha 의 `rcm/ci` 설명은 한 계열뿐이다(Mac 잡이 올린 `rcm job N …` 이거나 감시기가 올린 `queued/running/passed · #N …`). 같은 sha 를 PR head 와 `dev` push 가 함께 내도 합류한다 | live: 운영 2단계 켠 뒤 오너의 초안 PR 두 개. `rcm jobs --json` 의 sha 별 잡 수 · worker, 상태 목록의 설명 접두사 | 운영 |
| LC19 | [1단계 배치] 1단계 예시를 얹은 설정에서 `--pool` 없는 잡과 `--pool linux` 잡을 차례로 낸다 | `--pool` 없는 잡은 풀 `mac2` 워커만 집고 `--pool linux` 잡은 풀 `linux` 워커만 집는다(잡 문서의 pool · worker) | e2e: `tests/test_e2e_rcm_ci_pools_m16.py`(풀이 다른 가짜 워커 둘) | PR3 |
| LC20 | [증명 · 같은 결과] [빌드 머신]에서 초록이던 서로 다른 커밋 열 개를 [오너 기기]에서 `rcm run rcm-ci --pool linux … -f plan=full` 로 돌린다 (live) | 열 개 모두 `succeeded` · 종료 0 이다. 하나라도 다르면 개수를 0 부터 다시 센다(75 는 세지 않고 까닭을 고쳐 다시 돈다). 실행 시간은 기록한다 | live: 오너의 [오너 기기]. 메인 세션이 `rcm jobs --json` 으로 모은다 | 운영 |
| LC21 | [환경 탓의 이름] 도구 하나가 이 머신에 없다: `python3.11` · `python3.14` · `node` · `gitleaks` · `git` · `cargo`(Rust 가 도는 판) · Chrome(`full` 판) | 종료 75 이고 `::rcm::fail::tools` 가 찍히고 요약이 빠진 이름을 모두 댄다. 같은 일이 종료 1 로 끝나지 않는다. 계획이 `reuse` 면 `node` · `python3.14` · `cargo` · Chrome 이 없어도 이 검사는 통과한다 | 단위: `tests/test_rcm_ci_linux_m16.py`(PATH 에서 도구를 뺌, 계획별 표) | PR1 |
| LC22 | [코드의 실패는 1] 두 기기 어느 쪽에서든 `pytest` 가 빨갛다 | 종료 1 이고 `failure` + `rcm job N failed at pytest` 를 올리려 한다(토큰이 있을 때). 75 가 아니다 | 단위(같은 파일) | PR1 |
| LC23 | [umask] 워커 서비스의 umask 가 0002 다 | 스크립트가 띄우는 모든 자식(`pytest` 대역 포함)이 umask 022 로 돈다 | 단위: 대역이 `umask` 를 적는다 | PR1 |
| LC24 | [인터프리터 · 이름으로 찾기] `RCM_CI_PYTHON` 을 안 줬고 `/opt/homebrew/bin/python3.11` 이 이 머신에 없다. PATH 에는 3.11 판의 `python3.11` 이 있다 | `venv` 는 PATH 의 `python3.11` 로 만들어지고 `smoke` 는 `python3.14` 로 돈다. 로그에 PATH 에서 찾았다는 줄(`rcm-ci: … from PATH`)과 그 판 번호가 남는다. 같은 판이 [빌드 머신]이면 새 줄이 없다 | 단위(같은 파일, 대역 인터프리터가 어느 경로로 불렸는지 적는다) | PR1 |
| LC25 | [인터프리터 · 준 값이 없음] `RCM_CI_PYTHON` 에 Mac 경로를 줬는데 이 머신에 그 파일이 없다. PATH 에는 `python3.11` 이 있다 | 대신 찾지 않고 종료 75 다. 사람이 준 값은 조용히 바뀌지 않는다 | 단위(같은 파일) | PR1 |
| LC26 | [인터프리터 · 판 번호] PATH 의 `python3.11` 이 사실은 3.12 를 가리키거나 `python3.14` 가 3.13 이다 | 종료 75 이고 요약이 찾은 판과 필요한 판을 댄다. 3.12 로 대신 돌지 않는다 | 단위(같은 파일) | PR1 |
| LC27 | [#353 이전] #353 이 머지되지 않은 `dev` 에서 그 변이들의 대상 파일을 건드린 PR 을 [오너 기기]에서 `mutcheck` 한다 (live) | 못 죽인 변이의 이름이 나오고 종료 1 이며, 같은 커밋이 [빌드 머신]에서는 초록이다. 이것은 코드의 빨강이 아니므로 2단계를 켜지 않는다(결정 761) | live: 오너의 [오너 기기]에서 `scripts/mutcheck.py --changed-since <base> -j 0`. 종료 코드와 살아남은 변이 | 운영 |
| LC28 | [#353 이후] #353 이 머지된 `dev` 에서 같은 PR 을 두 기기에서 `mutcheck` 한다 (live) | 두 기기 다 `mutcheck` 가 초록이고 같은 변이들이 죽는다 | live: 두 기기에서 `scripts/mutcheck.py --list` 와 종료 코드를 견준다 | 운영 |
| LC29 | [판정표] 예시 프리셋(1단계)을 얹은 시험 서버에서 `rcm machines --json` | 풀 `linux` 의 시험 워커에서 `rcm-ci` 는 `eligible`(`other_pool` 은 더 안 나온다)이고, `rcm-ci` 가 `sample = false` 라 시운전 증명(`trial_needed`)을 요구하지 않는다 | e2e: `tests/test_e2e_rcm_ci_pools_m16.py`(`rcm machines --json` 의 프리셋 × 워커) | PR3 |
| LC30 | [토큰 없는 계획 · 익명] 토큰이 없는 머신에서 문서만 바뀐 PR 의 잡이 돈다. 조상의 초록은 [빌드 머신]이 올린 `rcm job N passed` 다 | 로그에 `== plan docs` 가 찍히고 문서 단계만 돈다. `tools/ci_plan.py` 는 `--anonymous` 로 불렸고 `gh` 는 한 번도 불리지 않았다 | 단위: `tests/test_rcm_ci_script.py` 꼴(가짜 `gh` 없음, 대역 공개 상태 읽기) | PR2 |
| LC31 | [익명 읽기 실패] 같은 머신에서 공개 상태 읽기가 거절(HTTP 403)되거나 닿지 않는다 | 계획은 `full` 이고 이유가 읽지 못했음을 말한다. `reuse` 나 `docs` 가 되지 않는다. Rust 시험도 돈다(`== rust runs · …`) | 단위(같은 파일 + `tests/test_ci_plan_anonymous_m16.py`) | PR2 |
| LC32 | [dev push 가 오너 기기로 간 뒤] `push = ["dev"]` 잡이 [오너 기기]에서 돌아 `dev` 끝의 `rcm/ci` 가 중계된 초록이다. 그다음 PR 의 잡을 돌린다 | 그 PR 의 계획은 `dev` 끝을 조상으로 못 치고 더 오래된 초록을 찾거나 `plan=full` 이다. `rust_clock` 은 못 읽고 Rust 시험이 돈다. 틀린 건너뛰기는 없다 | 단위: 가짜 상태에 `passed · #N · …` 를 둔다 | PR2 |
| LC33 | [Mac 경로 보존 · 글] 토큰이 있는 머신에서 한 PR 의 `reuse` · `docs` · `full` · 실패 판 | 상태가 오늘과 바이트까지 같다: `pending rcm job N running`, `success rcm job N passed[ · rust skipped: no rust change · rust last <시각>][ · reran N flaky: …]`, `documents only since <sha8> · full <시각> · rcm job N`, `same files as <sha8> · full <시각> · rcm job N`, 실패는 `failure rcm job N failed at <STEP>`. `RCM_TRIAL=1` 이면 아무것도 안 올린다. 기존 시험 전부가 그대로 초록이다 | 단위: `tests/test_rcm_ci_script.py` 의 기존 시험 + `tests/test_rcm_ci_linux_m16.py` | PR1 |
| LC34 | [Mac 경로 보존 · 계획] 토큰이 있는 머신의 계획 | `ci_plan.py` 가 `--anonymous` 없이 불리고 `gh api` 로 읽는다. `rust_clock` 도 같다 | 단위: 가짜 `gh` 의 호출 기록 | PR2 |
| LC35 | [중계 지연의 위아래] 잡이 [오너 기기]에서 끝났는데 알림 훅이 안 올렸다 | 끝난 뒤 120초까지는 아무 상태도 안 올라가고 그동안 `running · #N` 이 최신이다. 120초를 넘긴 첫 바퀴에 `success` 나 `failure` 가 한 번 올라가고 그다음 바퀴에는 더 안 올라간다 | 단위: 주입한 시계로 `finished_at + 120` 초와 `+121` 초 바퀴(`HOOK_GRACE_SECONDS`) | PR1 |
| LC36 | [예시 프리셋] `examples/preset/rcm-ci-linux.toml` 을 시험 서버 설정에 합친다 | `load_server_config` 가 경고 없이 읽고, 합친 프리셋은 `[presets.retry]` 를 갖지 않으며 `sample = false` 와 `supersede = "all"` 을 그대로 지닌다 | 단위: `tests/test_e2e_rcm_ci_pools_m16.py`(`tests/test_linux_checks_job.py` 가 `linux-checks.toml` 을 읽는 꼴) | PR3 |
| LC37 | [런처 · 스크립트가 없는 기기] 예시의 argv 런처를 `$HOME/.config/rcm/scripts/rcm-ci.sh` 가 없는 홈에서 돌린다 | 종료 75 이고 `::rcm::summary::` 가 설치되지 않았다고 말한다. 127 이 아니다. 스크립트가 있는 홈에서는 그 스크립트를 `exec` 한다 | 단위: 임시 홈 둘로 런처 문자열을 `bash -c` 로 | PR3 |
| LC38 | [문서 · 이름] M16 의 문서 · 예시 · 상태 글 | `CONTRIBUTING.md:166-168` 의 「only the Mac's job may post it」이 고른 답과 모순이 없게 바뀌고, 손으로 낼 때는 `--pool mac2` 로 내라고 적힌다. 공개 저장소의 문서 · 예시 · 상태 글에 [오너 기기]의 워커 이름이나 호스트 이름이 없다. 예시 머리에 오너가 적용할 단계와 `rcm reload --dry-run` 이 적히고, 새 `rcm-ci.sh` 설치가 프리셋 적용보다 먼저라는 순서도 적힌다 | 단위: `tests/test_docs_rcm_ci_linux_m16.py`(문서 잠금) + 메인 세션의 개인정보 패턴 grep | PR3 |

표 아래의 줄은 뺀 경계다.

Excluded (rare): [오너 기기]의 재부팅과 서버 재시작이 같은 순간에 겹친다 · ① · 잃은 잡은 다시 낼 수 있어 되돌릴 수 있고 잃은 잡 자체는 LC4 가 본다. `git log -i --grep=reboot` 에 이 일은 없다
Excluded (rare): [빌드 머신]의 잡과 [오너 기기]의 잡이 같은 sha 에 서로 다른 결과를 같은 초에 올린다 · ② · `ci_plan` 은 같은 초면 `id` 로 가른다(`tools/ci_plan.py:282`)
Excluded (rare): 한 sha 의 상태가 100개를 넘어 중계가 한 쪽 밖으로 밀린다 · ① · 재시도가 폭주하고 중계가 늦어지는 일이 함께 와야 하고 읽는 쪽이 100개 한 쪽만 읽는다는 것은 이미 적혀 있다(`tools/ci_plan.py:264-267`). `git log --grep=per_page` 0건
Excluded (rare): 같은 스크립트를 [빌드 머신]은 옛 판으로, [오너 기기]는 새 판으로 도는 사이에 같은 PR 을 받는다 · ① · 옛 판은 틀린 초록이 아니라 빨강(종료 1)으로 닫히고 되돌릴 수 있다(§4.7)

### 7.2 더할 변이(`scripts/mutcheck.py`)

이름은 `m16-` 으로 시작한다. 변이마다 `# mutcheck: <name>` 닻이 붙은 줄 하나를 바꾼다. 이 레포의 관례이고 예는 `scripts/mutcheck.py:32731` 이다. 적힌 행의 시험이 빨개져야 한다. 정확한 `old` 와 `new` 는 구현 단계(P2)가 쓴다.

| 이름 | 경로 | 망가뜨리는 것 | 빨개져야 하는 행 |
|---|---|---|---|
| `m16-ci-tools-missing-exits-1` | `scripts/ci/rcm-ci.sh` | `tools` 검사가 75 대신 1 로 끝난다 | LC21 |
| `m16-ci-tools-names-not-listed` | `scripts/ci/rcm-ci.sh` | 요약이 첫 번째로 빠진 이름에서 멈춘다 | LC21 |
| `m16-ci-set-python-falls-back` | `scripts/ci/rcm-ci.sh` | 사람이 준 `RCM_CI_PYTHON` 이 없으면 `python3.11` 로 바꿔 쓴다 | LC25 |
| `m16-ci-python-minor-unchecked` | `scripts/ci/rcm-ci.sh` | 3.11 자리에 Python 3.12 를 받는다 | LC26 |
| `m16-ci-umask-022-removed` | `scripts/ci/rcm-ci.sh` | `umask 022` 줄이 빠진다 | LC23 |
| `m16-ci-mutcheck-only-silent-green` | `scripts/ci/rcm-ci.sh` | 상태를 올리지 못하는 `mutcheck=only` 실행이 0 으로 끝난다 | LC6 |
| `m16-ci-tools-checks-docs-run-fully` | `scripts/ci/rcm-ci.sh` | `full` 만 쓰는 도구 때문에 `reuse` 실행이 거절된다 | LC21 |
| `m16-ci-token-run-uses-anonymous` | `scripts/ci/rcm-ci.sh` | 토큰이 있는데도 `--anonymous` 를 붙인다 | LC34 |
| `m16-plan-anonymous-error-not-full` | `tools/ci_plan.py` | 실패한 익명 읽기를 `Unknown` 이 아니라 빈 목록으로 읽는다 | LC31 |
| `m16-plan-anonymous-skips-creator` | `tools/ci_plan.py` | 익명 길이 `creator` 확인을 건너뛴다 | LC15 |
| `m16-plan-anonymous-accepts-relay-text` | `tools/ci_plan.py` | `full_run_at` 이 `passed · #N · …` 를 받는다 | LC13 · LC14 |

## 8. 개인정보 점검

- M16 은 `dev` 에서 끝난다. `main` 릴리스는 이 마일스톤에 들지 않고 다음 릴리스와 함께 나중에 정한다.
- 그래도 PR 마다 하는 점검이 있다. 공개 파일에는 오너의 기기 이름, 호스트 이름, 사용자 이름, 홈 폴더, 오너 기기의 잡 번호가 없어야 한다. 시험이 단언하는 상태 글에도 기기 이름이 없어야 한다.
- 메인 세션이 레포 밖에 있는 오너의 패턴 파일(`~/.config/rcm-privacy/patterns.txt`)로 아래 파일을 grep 한다(E8): `docs/m16-workplan.md`, `examples/preset/rcm-ci-linux.toml`, `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`, `CHANGELOG.md`, 시험 파일, 커밋 메시지, PR 본문.
- 이 명세는 기기를 [오너 기기]와 [빌드 머신]으로만 부른다. [오너 기기]의 워커 id, 호스트 이름, 경로는 적지 않았다.
- GitHub 계정 `monocsp` 는 `.rcm/ci.toml:13` 과 `scripts/ci/rcm-ci.sh:109` 에 이미 공개되어 있어서 그대로 적었다.
- 하류 프로젝트의 이름, 경로, 프리셋 이름, 잡 번호는 이 명세에 없다. in 파일의 측정과 F37 은 그것들 없이 옮겼다.

## 9. 위험

| 위험 | 어떻게 막나 |
|---|---|
| [오너 기기]가 꺼지거나 잠든다 | 제출 때 꺼져 있으면 빈 `mac2` 가 집는다(2단계, LC17). 도는 중에 끊기면 서버의 시한 뒤 `lost` → `error`, 사람이 다시 push 하거나 `--pool mac2` 로 낸다(LC4). 자동 재제출은 이 마일스톤 밖이다 |
| 3.12 만으로 낸 초록이 3.11 이나 3.14 에서 깨질 코드를 통과시킨다 | 새 검사 `tools` 가 3.11 과 3.14 가 아니면 75 로 멈춘다(LC26). 오너가 두 판을 깐다. 3.12 로 가는 길은 오너가 Q4 에서 따로 열어야 한다 |
| [오너 기기]에서 환경 탓 실패가 코드의 빨강으로 보인다 | 없는 도구 · 없는 스크립트는 75(LC21 · LC37). 시험이 빨간 것은 1(LC22) |
| 문서만 바뀐 PR 도 [오너 기기]에서 전체를 돌아 느려진다 | 익명 계획(PR2, LC30). 못 읽으면 full 이라 느릴 수는 있어도 틀린 건너뛰기는 없다(LC31). 계획별 비율은 `—`(E4)이며 2단계 뒤 한 주 보고 오너가 본다 |
| 빌드 머신의 감시기가 죽으면 중계도 죽는다 | 이미 있는 위험이다: 감시기가 없으면 제출도 없다. 새 위험이 아니다. 중계 지연은 120~170초다(LC35) |
| 익명 읽기가 시간당 60번 제한에 걸린다 | 걸리면 `full` 이다(LC31). 계획이 부르는 횟수는 몇 번이다 |
| 설치된 사본이 두 기기에서 어긋난다 | 같은 명령으로 둘 다 갱신한다. 옛 판은 빨강으로 닫힌다(§4.7). 새 판 안 깔린 기기는 런처가 75 로 막는다(LC37) |
| #353 이 머지되기 전에 켠다 | 2단계의 선행 조건이다(결정 761, LC27 · LC28). 안 되면 mutcheck 에 걸리는 PR 만 `--pool mac2` |
| 오너의 개인 컴퓨터에서 PR 코드가 돈다 | 같은 저장소의 PR 만 낸다(포크 가드, LC10). 워커는 컨테이너 · 루트 아님(F1). [빌드 머신]과 같은 신뢰이며 추가 격리는 안 한다(결정 762, Q8) |
| `@local` 레인이 `rcm-ci` 를 집어 하류 게이트와 다시 겹친다 | S3 에서 판정표로 확인하고(E6), 집으면 `local_accept_any = false` 의 부작용(E5)을 오너가 정한다 |
| 한 번 켠 것을 못 되돌린다 | 2단계는 프리셋 한 줄이다. 그 줄을 지우고 `rcm reload`(S8) |
| 새 `rcm-ci.sh` 를 깔기 전에 프리셋의 `RCM_CHROME` 등을 지운다 | 옛 스크립트에는 Chrome 기본값이 없어 [빌드 머신]의 브라우저 시험이 조용히 선택이 된다. 그래서 설치(S1)가 프리셋 적용(S3)보다 먼저고, 예시 머리에 그 순서가 적힌다(LC38) |
| 운영 프리셋을 틀리게 적용한다 | 예시 머리에 순서와 `rcm reload --dry-run` 을 적고, 예시를 읽는 시험이 있다(LC36). 적용은 오너다 |

## 10. 요청서에 돌려줄 것

없다. 요청자가 오너 자신이고 따로 요청서가 없다. M15 §6 #17 의 「대기」를 이 명세가 열었다는 사실은 M15 §13 이 아니라 이 명세의 머리에 적었다.

## 11. 결정 표

「오너 확인」: 확정 = 오너가 글자로 답함, 추천 = 이 명세가 권하는 대로 둠(머지로 승인), ⛔ = 오너가 보고 답해야 함(답 없이 머지할 수 없다). ⛔ 줄의 「정한 것」은 기본값이다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 748 | 범위 | M16 = `rcm-ci` 가 [오너 기기](풀 `linux`)에서도 돌 수 있게 한다. 하지 않는 것: 네이티브 Windows 워커(#354), Flutter 속도, 하류 프로젝트 변경, 운영 설정 · `~/.config/rcm` 편집 | 확정 2026-12-16 (M15 Q11 a) · 방향 확정 2026-12-20 「M16 명세 진행해」 | — |
| 749 | 어떤 실행이 [오너 기기]로 가나 | 두 단계. 1단계: 운영 `rcm-ci` 에 `pools = ["linux"]` 만 더한다(사람이 `--pool linux` 로 낸 증명 실행만 거기 간다). 2단계(증명과 #353 뒤): `placement = "any-capable"`. 감시기 · `.rcm/ci.toml` 은 안 바뀐다. 버린 안: (b) 감시기가 `--pool linux` 로 고정(새 키 · 감시기 재설치 · 꺼지면 영영 기다림), (c) 필수 아닌 두 번째 Linux 상태만(부담을 안 덜고 새 context 와 중계가 필요), (d) 모든 `rcm-ci` 를 고정(꺼지면 머지가 막힘) | ⛔ Q1 | 요청의 「맡겨서 진행해보는」을 두 단계로 나눈다 |
| 750 | 꺼졌을 때 · 끊겼을 때 | 제출 때 꺼져 있으면 기다리지 않고 `mac2` 가 집는다(2단계, 새 코드 없음). 도는 중에 끊기면 서버의 `disconnect_grace_seconds` 뒤 `lost` → `error` · `unavailable · #N · lost`, 자동으로 다시 내지 않는다(새 push 나 `--pool mac2`). 버린 안: 자동 재제출 | ⛔ Q2 | 요청에 없음 |
| 751 | 상태를 올리는 길 | 토큰은 [빌드 머신]에만 둔다. [오너 기기] 잡은 아무것도 못 올리고(오늘의 `post()`), 감시기가 끝난 뒤 120초를 넘기면 중계한다. 새 코드 없음. 버린 안: [오너 기기]에 쓰기 토큰, 새 알림 훅 | 추천 | — |
| 752 | 초록의 쓰임 | [오너 기기]의 초록(중계된 `success`)은 머지를 여는 필수 `rcm/ci` 로 센다. 「이미 검사한 파일」의 조상으로는 안 센다(`tools/ci_plan.py:99-108`). 코드를 안 바꾼다. 버린 안: 중계 글을 `rcm job N passed…` 로 바꾸기(잡이 찍은 글이 계획 도구가 믿는 글이 된다) | ⛔ Q3 | 요청에 없음 |
| 753 | 같은 검사만 초록 | 새 조용한 검사 `tools`: 계획별로 Python 3.11 · 3.14(판 번호까지), git · gitleaks · node, Rust 가 도는 판은 cargo, `full` 판이면 Chrome(브라우저 시험이 필수). 하나라도 없으면 종료 75 와 `::rcm::fail::tools`, 이름을 모두 댄다. 사람이 준 `RCM_CI_PYTHON` · `RCM_CI_SMOKE_PYTHON` · `RCM_CHROME` 이 이 머신에 없으면 대신 찾지 않고 75. 글자 기본값(`/opt/homebrew/bin/python3.11` · `…3.14`, 맥의 Chrome 경로)은 그대로이고 변수가 없고 기본 파일도 없을 때만 PATH 의 `python3.11` · `python3.14` · `google-chrome` 계열. 버린 안: 3.12 로 대신 돌고 요약에 적기, `linux_checks.sh` 를 `rcm/ci` 로 쓰기 | ⛔ Q4 | 요청에 없음 |
| 754 | 종료 코드 | 75 는 `tools` 와 상태만 올리는 실행(결정 756)에서만 나온다. 기존 단계의 실패는 두 기기 다 종료 1 · `failure` 그대로 | 추천 | — |
| 755 | umask | 스크립트가 시작에서 `umask 022`. 워커 서비스의 0002 가 [오너 기기]의 시험 일곱을 깼다 | 추천 | — |
| 756 | 상태만 올리는 실행 | `-f mutcheck=only` 가 상태를 못 올리면(토큰 없음) 종료 75. 토큰이 있으면 오늘 그대로. 손으로 낼 때는 `--pool mac2` 를 문서에 적는다 | 추천 | — |
| 757 | 토큰 없는 계획 | `tools/ci_plan.py --anonymous`: 토큰 없이 공개 저장소의 상태를 읽는다. `rcm-ci.sh` 는 토큰이 없을 때만 그 깃발을 쓴다. 읽기가 막히면 full, `creator` 확인은 그대로. 버린 안: [오너 기기]에 읽기 토큰, 늘 full | ⛔ Q5 | 요청에 없음 |
| 758 | 감시기 · `.rcm/ci.toml` · 알림 훅 | 안 바꾼다. 새 키 없음. 옛 설치본이 새 키에 걸려 모든 PR 의 상태가 안 오는 길(`rcm_ci_config.py:98-101`)이 없다 | 추천 | — |
| 759 | 운영 프리셋 | 레포는 예시 `examples/preset/rcm-ci-linux.toml` 와 설치 절차만 둔다. 적용은 오너. 내용: 단계별 키, 스크립트를 각 기기의 `~/.config/rcm/scripts/` 에서 찾는 런처 argv(없으면 75), `[presets.env]` 에서 Mac 경로 제거, `[presets.retry]` 없음, `@local` 레인 점검 | 추천 | — |
| 760 | 증명 | 2단계 전에 [오너 기기]에서 `--pool linux` 로 열 번: [빌드 머신]에서 초록이던 서로 다른 커밋 열 개가 모두 `succeeded` · 종료 0. 하나라도 다르면 처음부터. 75 는 세지 않고 고쳐 다시. 시간 기록 | ⛔ Q6 | 요청에 없음 |
| 761 | #353 | 2단계의 선행 조건이다. 코드 PR(PR1~PR3)은 기다리지 않는다. 안 되면 mutcheck 에 걸리는 PR 만 `--pool mac2` | ⛔ Q7 | 요청에 없음 |
| 762 | PR 코드의 격리 | 더하지 않는다. [오너 기기]의 워커는 컨테이너 · 루트 아님이고 같은 저장소 PR 만 간다. [빌드 머신]과 같은 신뢰 | ⛔ Q8 | 요청에 없음 |
| 763 | 검사 레인 | PR1 full · PR2 full · PR3 short | ⛔ LANE | — |
| 764 | PR 분할과 차례 | §5: PR0 → PR1 → (PR2, PR3) 순으로 머지, 동시에 셋까지, 머지 전에 dev 를 합친다. 운영 순서 S1~S8 은 PR 이 아니다 | 추천 | — |
| 765 | 얼린 계약 | §4.6 의 표: 바뀌는 것은 `rcm-ci.sh` 의 종료 75 하나와 `tools/ci_plan.py` 의 `--anonymous` 하나뿐이다 | 추천 | — |

### 11.1 오너에게 물을 것

결정 페이지에 올릴 질문이다. 위의 계획은 기본값으로 썼다. 답이 기본값과 다르면 §4 의 각 절이 적은 대로 고쳐 넣는다. 검사 레인(LANE) 질문은 다른 질문이 없어도 늘 페이지에 오른다.

| id | 질문 | 선택지 | 기본값 | 까닭 |
|---|---|---|---|---|
| Q1 | 어떤 실행을 [오너 기기]로 보내나 | a: 두 단계. 1단계는 사람이 `--pool linux` 로 보낸 증명뿐, 2단계는 `any-capable` 로 rcm 이 빈 기기를 고른다 · b: 감시기가 살아 있을 때 `--pool linux` 로 고정(새 키 + 감시기 재설치) · c: 필수 아닌 두 번째 Linux 상태만 더한다(부담은 그대로) · d: 아무것도 안 맡긴다 | a | 감시기와 `.rcm/ci.toml` 을 안 건드린다(옛 설치본이 새 키에 막히는 길이 없다), 꺼져도 `mac2` 가 집는다. b 는 꺼지면 PR 이 영영 기다린다 |
| Q2 | [오너 기기]가 꺼졌거나 도중에 끊기면 | a: 꺼져 있으면 `mac2` 가 집고, 도중에 끊기면 `lost` → `error`, 사람이 다시 push · `--pool mac2` · b: 도중에 끊긴 잡도 자동으로 `mac2` 에 다시 낸다 | a | b 는 같은 커밋을 두 기기가 돌고 상태 두 계열이 섞이는 새 경로다. 첫 물결에는 손으로 |
| Q3 | [오너 기기]의 초록을 | a: 필수 `rcm/ci` 로는 치되 「이미 검사한 파일」의 조상으로는 안 친다 · b: 조상으로도 친다(중계 글을 `rcm job N passed…` 로 바꿈) · c: 필수로도 안 친다(참고용) | a | 오늘 중계의 동작 그대로이고 코드를 안 바꾼다. b 는 잡이 찍은 글이 계획 도구가 믿는 글이 되고 3.11 · 3.14 를 거치지 않은 초록이 조상이 될 수 있다 |
| Q4 | [오너 기기]에 [빌드 머신]과 같은 도구(Python 3.11 · 3.14, Chrome 등)가 없으면 | a: 같은 도구가 없으면 종료 75 로 멈춘다(오너가 3.11 · 3.14 · Chrome 을 깐다) · b: 3.12 로 돌고 요약에 적는다(Chrome 은 있으면 쓰고 없으면 브라우저 시험을 건너뛴다) | a | 3.12 초록은 최저 판(`requires-python >=3.11.4`)과 smoke 의 3.14 를 안 거친다. 사용자 영역에 깔면 루트 없이도 된다 |
| Q5 | 토큰 없는 [오너 기기]의 계획 | a: 공개 상태를 익명으로 읽어 문서만 · 같은 파일 PR 을 짧게 돈다(PR2) · b: 늘 전체를 돈다(PR2 없음) | a | 문서만 바뀐 PR 이 느린 기기에서 전체를 돌면 느려진다. 읽기가 막히면 full 이라 틀린 건너뛰기는 없다 |
| Q6 | 2단계 전의 증명 | a: [빌드 머신]에서 초록이던 서로 다른 커밋 열 개가 모두 같다(`succeeded` · 0), 하나라도 다르면 처음부터, 75 는 고쳐 다시 · b: 다섯 · c: 증명 없이 | a | M7 이 정한 「열 번 같으면 맡긴다」(결정 542)와 같은 규칙이고, 이 기기는 한 번도 초록을 낸 적이 없다(F4) |
| Q7 | #353(Linux 에서 못 잡던 변이 11개)은 | a: 2단계를 켜기 전에 머지한다. 코드 PR 은 기다리지 않는다 · b: 머지 안 하고 mutcheck 에 걸리는 PR 만 `--pool mac2` | a | 안 머지하면 [오너 기기]에서 코드 탓이 아닌 빨강이 난다(LC27) |
| Q8 | [오너 기기]에서 도는 PR 코드의 격리 | a: 더하지 않는다(컨테이너 · 루트 아님 · 같은 저장소 PR 만) · b: 잡의 홈을 임시 폴더로(`linux_checks.sh` 의 `isolate` 꼴) | a | [빌드 머신]도 같은 코드를 자기 홈에서 돈다. b 는 cargo · 도구 자리를 따로 챙겨야 한다 |
| LANE | PR 마다 검사 레인 | PR1 full · PR2 full · PR3 short | 추천대로 | 판정 스크립트와 읽는 도구는 틀린 초록과 틀린 건너뛰기가 머지를 연다. PR3 은 문서와 예시뿐이다 |

E1~E8 은 오너가 아니라 메인 세션이 읽기 전용으로 채울 바깥 사실이다. 지금 값은 모두 `—` 다.

| id | 무엇을 어떻게 읽나 | 지금 값 | 이 값에 기대는 것 |
|---|---|---|---|
| E1 | 운영 `rcm-ci` 프리셋의 글. 경로는 파일 이름으로 줄인다. argv(스크립트 경로가 절대 경로인가), env 키(`RCM_CI_PYTHON` · `RCM_CI_SMOKE_PYTHON` · `RCM_CHROME` 이 있는가, 있으면 어느 파일 이름인가), requires, pool, pools, placement, timeout_seconds, concurrency_group 과 범위, supersede, sample, expected_seconds, `[presets.retry]` 가 있는가 | `—` | F8 과 예시 프리셋(§4.5). 레포에는 2026-11-20 의 모습만 있다(`docs/m5r-workplan.md:571-612`). 메인 세션이 읽기 전용으로 읽는다 |
| E2 | 운영의 `rcm-ci` 에 `[[notify]]` 규칙 `rcm-ci-status`(`templates/rcm_ci_status.py`)가 걸려 있는가. 아무것도 올리지 않은 잡의 중계가 정말 끝나고 120~170초 뒤에 오르는가. 토큰 없는 기기에서 돈 지난 잡이 있으면 그 잡으로 본다. 이름만 적는다 | `—`. 이 명세는 감시기 혼자 중계한다고 보았다(`templates/rcm_ci_watch.py:1089-1108`) | 그 훅이 있었다면 [빌드 머신] 스크립트가 올린 `rcm job N passed` 위에 `passed · #N · …` 를 올려 이미 조상 판정을 깨뜨렸을 것이다. 그래서 아마 없을 것이다 |
| E3 | [오너 기기]의 목록. 이름과 판만 적고 경로와 호스트는 적지 않는다. CPU 코어, RAM, 남은 디스크, node, gitleaks, cargo, python3.11, python3.14, google-chrome 이나 chromium 이 있는가. `worker.toml` 에 이 저장소의 `[[repos]]` 항목이 있는가(`linux-checks` 를 돌린 적이 있다). 오너의 PC 가 밤에 잠들거나 꺼지는가 | `—` | in 파일에는 Python 3.12.3, apt-get, 컨테이너, 루트 아님만 있다. xdist 의 `-n 6`(`rcm-ci.sh:472`)과 설치 단계 S2 가 이 값에 기댄다 |
| E4 | `rcm-ci` 잡 559개를 계획(reuse · docs · full)별로 나눈 비율과 각각의 중앙값 시간. 잡 요약이나 상태에서 읽는다 | `—` | Q5(익명 계획)가 얼마나 값어치가 있는지, 느린 기기에서 full 한 번이 얼마나 걸리는지가 이 값으로 정해진다. 여기서 지어내지 않는다 |
| E5 | 운영에서 `placement = "any-capable"` 인 다른 프리셋의 개수(이름 없이 개수만). `[server] local_accept_any` 를 두었는가 | `—` | `@local` 레인이 `rcm-ci` 를 집지 못하게 `local_accept_any = false`(`docs/configuration.md:2464`, `config.py:164`)로 두면 다른 any-capable 프리셋도 모두 집지 못한다 |
| E6 | `rcm-ci` 가 any-capable 이라면 오늘의 `rcm machines --json` 에서 `@local`(기본 풀의 서버 레인)에 eligible 로 보이는가. 곧 그 레인에서 스크립트 경로와 도구가 있는가. `@local` 과 `mac2-worker` 는 한 호스트다 | `—`. 같은 기기라서 그렇다고 가정한다 | 2단계가 하류 게이트 잡의 레인에 `rcm-ci` 를 주면 안 된다. S3 가 확인한다 |
| E7 | 운영의 `[server] disconnect_grace_seconds` 값과 `rcm-ci` 의 `timeout_seconds` | `—`. 기본값은 `max(600, L+35)` | [오너 기기]가 죽은 뒤 PR 이 얼마나 기다리는지(LC4), 느린 기기가 시간 초과에 걸리는지가 이 값으로 정해진다 |
| E8 | 개인정보. push 할 때마다 오너의 패턴 파일로 `docs/m16-workplan.md`, `examples/preset/rcm-ci-linux.toml`, `CONTRIBUTING.md` · `AGENTS.md` · `CLAUDE.md` 의 고친 곳, PR 글을 본다. 메인 세션이 하고 패턴은 레포 밖에 있다 | `—` | §8. 레포가 공개이고 허락된 기기 이름은 [오너 기기]와 [빌드 머신]뿐이다 |

## 12. 격리 반박에서 바뀐 것

1판이라 격리 반박이 아직 없다. 이 절은 아래 두 소절로 시작하고 검증 라운드가 소절을 더한다.

### 12.1 명세 검증

아직 비어 있다. 라운드마다 채운다.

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

RQ26~RQ29 의 원문은 `.verify/handoff/m15/scenarios-RQ.md` 에 있고 레포 밖이다. 명세를 쓴 쪽이 읽을 수 있던 곳에는 그 파일이 없었다. 대신 `~/.local/state/rcm-dev-batch/m15/spec-handoff/m15/scenarios-RQ.md:76-79` 에서 찾아 위 표와 맞췄다. 원문 RQ29 는 [빌드 머신]이 올린 초록과 [오너 기기]가 올린 초록을 서로의 조상으로 쓰자고 했다. 결정 752 가 [오너 기기]의 초록을 조상으로 치지 않으므로 뒤쪽 절반은 하지 않는다. 그 차이는 §1 의 「다른 곳」 표 둘째 줄에 있다.

## 13. 구현하며 바뀐 것 (Changed while implementing)

명세가 승인된 뒤 메인 세션만 이 절을 채운다. 아직 비어 있다.
