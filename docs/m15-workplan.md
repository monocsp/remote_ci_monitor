# M15 작업 명세: rcm 1.0.1

> 이 문서는 M15 의 작업 명세 5판이다. 명세 검증 1라운드(HIGH 2 · MED 7 · LOW 5), 2라운드(HIGH 1 · MED 9 · LOW 13), 3라운드(HIGH 1 · MED 7 · LOW 16), 4라운드(HIGH 0 · MED 4 · LOW 8)의 지적을 반영했다(§12).
>
> 요청자는 rcm 을 쓰는 하류 앱 프로젝트다. 이 레포는 공개 레포라서 그 프로젝트의 이름, 경로, 호스트, 잡 번호, 프리셋 이름, 스크립트 이름은 옮기지 않는다. 본문은 「하류 프로젝트」와 「하류 게이트 스크립트」라고만 쓴다. 출처는 in 파일 `.verify/handoff/m15/P1-1-in.md` 와 요청 정리 파일 `.verify/handoff/m15/requests.md` 다. 둘 다 git 이 무시하는 폴더에 있으므로 레포에 들어가지 않는다.
>
> 오너의 말을 옮긴다. 요청 정리 파일에서 오너의 말은 아래 셋뿐이고 나머지는 세션이 쓴 보고다. 대괄호 안은 이 명세가 가린 기기 이름이다. 공개 레포이기 때문이다(§8). 원문 그대로의 줄은 레포 밖, git 이 무시하는 `.verify/handoff/m15/requests.md` 에만 있다.
>
> - 2026-12-16: 「1.0.1 작업 진행해」
> - 2026-12-15: 「아니면 이 ci 들을 윈도우에서 [오너 기기]에 맡겨서 진행해보는거는 어때?」 오너의 Windows 기기(linux 풀)를 묻는 질문 뒤에 나온 말이고 메인 세션이 1.0.1 후보로 넣었다.
> - 요청 9 에서 rcm 세션이 인용한 말: 「[빌드 머신]에 왜 워커가 두개라고 뜨는거야?」
>
> 오너는 2026-12-16 에 §11.1 의 질문 Q1~Q15 와 검사 레인(LANE)에 「추천대로 진행 (Recommended)」이라고 답했다. 모든 질문이 기본값(추천안)으로 정해졌다.
>
> 요청 1(`rcm check --json` 과 `--preset`)은 M14 가 끝냈다(#382~#385, CHANGELOG `[Unreleased]` 의 11 · 12줄과 18줄). 이 명세에는 넣지 않는다.
>
> 결정 번호는 726 부터 747 까지다. M14 가 707~725 를 썼고(`PLAN.md:811`) `docs/m14-workplan.md` §11 은 725 에서 끝난다. 747 은 3판에서 더했다. 시나리오 접두어는 `RQ` 다. 기준 커밋에서 이 워크트리의 `./.venv/bin/python tools/scenario_trace.py --prefix-usage RQ` 를 돌리자 `prefix RQ: no test uses it — free for a new workplan` 이라고 답했다.
>
> 기준 커밋은 `1507f981623e7058ed3028f6ab37fe75e668eda9` 다. 명세를 시작할 때의 origin/dev 이고 `git fetch origin` 뒤 `git log origin/dev -1` 로 확인했다. 이 문서의 `파일:줄` 은 모두 이 커밋의 줄이다. `src/remote_ci_monitor/` 아래의 파일은 경로를 줄여 `cli.py` 처럼 적는다.

본문과 표는 아래 말을 여기서 정한 뜻으로 쓴다.

- **세션 이름표** = 세션 프로세스의 환경 변수 `RCM_LABEL` 값, 받은 그대로(앞뒤 공백도 자르지 않는다). 빈 값은 없는 것이다(§4.2).
- **세션 기록** = 이 머신의 rcm 상태 파일(`submissions.json`)에서 `session_label` 이 세션 이름표와 같은 항목. `rcm run` 이 제출마다 남긴다(§4.2).
- **자재화 줄** = git_ref 잡의 소스를 받아 체크아웃하면서 잡 로그에 쓰는 `[rcm] fetching …`, `[rcm] checked out <sha7>`, `[git] …` 줄(사실 F22).
- **입력 길이 합** = `max_length` 를 하나라도 선언한 프리셋에서 입력마다의 최대 길이를 더한 값. 선언한 string 입력은 그 값, 선언하지 않은 string 입력은 256(이름이 `listing_json` 이면 65536), choice 입력은 가장 긴 선택지의 길이, bool · int 는 0 으로 센다(§4.1).
- **빌드 머신** = `rcm/ci` 를 올리는 오너의 Mac(`CONTRIBUTING.md` 「What `rcm/ci` runs」).
- **오너의 Windows 기기(linux 풀)** = 요청 10 이 말하는 기기. rcm 의 linux 풀에 속한다.

## 0. 한 줄

1.0.1 은 요청 2~9 와 11 을 담는다. 요청 10 은 오너의 Windows 기기(linux 풀)에서 `rcm-ci` 를 돌리자는 것이다.

이 범위는 오너가 Q11 에 a 로 답할 때만 선다. Q11 은 a 로 확정되었다(2026-12-16). 그래서 요청 10 은 1.0.1 뒤 따로 M16 명세가 되고 §6 #17 이 그 명세를 연다. 사용자에게 바뀌는 것은 아래와 같다.

- 프리셋 입력이 `max_length` 를 4096자까지 선언할 수 있다. 선언하지 않으면 256 그대로다. 선언을 하나라도 둔 프리셋은 모든 입력의 길이를 합쳐 4096자 안에 둔다.
- `RCM_LABEL` 을 둔 세션은 `rcm jobs --mine` 에서 자기 잡만 본다. 그 세션은 `--any-requester` 없이 다른 세션의 잡을 번호로 취소하지 못한다. 자기 잡은 그 이름표가 실린 잡이거나 이 세션이 내거나 합류했다고 이 머신의 rcm 상태 파일에 기록된 잡이다. 기록 쪽이 `--by` 로 낸 잡과 같은 토큰으로 합류한 잡을 덮는다. `rcm jobs` 는 브랜치와 ref 를 자르지 않고 다 찍는다. `RCM_LABEL` 을 둔 세션의 `rcm cancel` 은 이 세션이 남긴 취소 비밀을 같은 토큰의 다른 세션이 남긴 것보다 먼저 고른다. `--cancel-token` 이나 `--submission-id` 로 비밀을 직접 주면 보호를 거치지 않는다.
- `rcm presets --keys` 가 프리셋에 쓸 수 있는 설정 키를 찍는다. 목록은 서버가 돌리는 rcm 빌드의 것이다.
- `rcm skills install` 이 프로젝트에 생성해 둔 후보 도우미 사본을 새로 쓴다. 옛 바이트는 이미 있는 `.bak` 를 덮지 않는 새 이름에 남고 파일 권한은 그대로다. 심볼릭 링크이거나 보통 파일이 아닌 사본은 건드리지 않는다.
- git_ref 잡의 로그에는 어느 머신이 잡을 돌렸든 `[rcm] fetching …` 줄과 `[rcm] checked out …` 줄이 똑같이 남는다. `rcm logs N` 은 로그 전체를 돌려준다. 지금은 4 MiB 에서 멈춘다. `rcm logs N` 은 서버가 더 줄 것이 없다고 할 때까지 읽는다.
- 웹의 머신 절은 워커 id 가 아니라 컴퓨터를 센다. 한 컴퓨터의 워커는 붙여서 보인다.
- 알림 훅의 `RCM_INPUTS` 는 입력 JSON 이 64 KiB 이하면 통째로 실린다. 지금은 4096 바이트에서 잘려 깨진 JSON 이 된다. 64 KiB 를 넘으면 잘린 값 대신 빈 값이 실린다.
- 영어 문서와 한국어 거울(영어 문서를 옮긴 한국어 판)이 세 가지를 더 말한다. 병렬 잡에서 고정 포트를 쓰면 생기는 일, 클라이언트 하한을 올리지 않는 까닭, 요청자 이름표의 120자 상한이다.

얼린 계약은 이렇다. DB 는 v27 그대로다. `/api/status` 의 `schema_version` 은 1 그대로이고 키 하나 `presets[].inputs[].max_length` 만 더한다. 길이 검사가 없는 bool 과 int 입력에서는 그 값이 null 이다. 워커 프로토콜 2 와 `/api/health` 는 바뀌지 않는다. 새 거절은 이미 있는 종료 코드 2 와 3 을 쓰고 `rcm skills install` 은 이미 있는 1 을 쓴다. CLI 에는 플래그 둘(`rcm presets --keys`, `rcm cancel --any-requester`)이 생긴다. 문서에 적힌 출력은 네 곳이 바뀐다. `rcm jobs` 의 ident 칸, `rcm skills install` 의 낱말 `updated` 와 `.claude/skills/` 밖의 파일 하나, 4 MiB 에서 더는 끊기지 않는 `rcm logs`, 알림 훅 환경의 `RCM_INPUTS` 다. `RCM_LABEL` 이 있을 때는 `--mine` 의 뜻과 `rcm cancel` 이 고르는 비밀이 바뀐다. 로컬 상태 파일은 항목마다 키 하나(`session_label`)가 는다. 1.0.1 릴리스는 맨 마지막에 한다.

## 1. 출처와 오너 결정

요청마다 이 명세가 정한 것을 나란히 둔다.

| # | 요청이 말하는 것 | 이 명세가 정한 것 |
|---|---|---|
| 2 | 프리셋 입력값이 256자로 묶여 있어 하류가 다시 돌리기 잡을 쪼갠다. 함축: 프리셋이 긴 입력을 선언하거나 파일에서 입력을 받는다 | `[[presets.inputs]]` 에 `max_length`(string 입력만, 1~4096). 선언이 하나라도 있는 프리셋은 입력 길이 합이 4096 이하(선언 없는 string 입력은 256 으로 센다). 선언하지 않으면 256 그대로. 파일 입력은 하지 않는다. 긴 입력이 알림 훅에서 깨지지 않게 `RCM_INPUTS` 를 64 KiB 까지 통째로 싣는다(§4.1, 결정 727~730 · 747, Q1 · Q13 · Q15) |
| 3 | 같은 Mac 의 세션이 요청자 이름을 같이 써서 `--mine` 이 남의 잡과 못 가른다. 세션마다 식별자, 잡 목록에 브랜치를 잘리지 않게 | 세션 식별자 = 환경 변수 `RCM_LABEL`(이미 있다). 설정돼 있으면 `rcm jobs --mine` 이 세션의 잡으로 좁히고 `rcm cancel` 이 세션의 것이 아닌 잡을 거절한다(`--any-requester` 로 통과). 세션의 잡 = 잡의 이름표가 같거나, 이 머신의 상태 파일에 이 세션이 내거나 합류한 기록이 있다(`--by` 로 낸 잡 · 같은 토큰의 합류). 취소 비밀도 이 세션의 기록을 먼저 고른다. `rcm jobs` 는 ref 를 자르지 않는다(§4.2, 결정 731~733, Q2~Q4) |
| 4 | 하류가 프리셋 키 목록을 손으로 베낀다. `rcm presets --json` 같은 데로 내달라 | `rcm presets --keys`: 서버가 돌리는 rcm 빌드의 키 목록을 JSON 하나로. 클라이언트 판이 서버 판과 다르거나, 판이 같아도 클라이언트가 개발 설치(editable · source)면 거절. `rcm presets --json` 배열은 그대로(§4.3, 결정 734, Q5) |
| 5 | 후보 파일 템플릿이 `include` 를 모른다. `rcm skills install` 로 와야 한다 | 기준 커밋의 템플릿은 v0.7.0 부터 `include` 를 안다(사실 F18~F20). 모자란 것은 배달이다: `rcm skills install` 이 프로젝트의 생성된 사본 `scripts/rcm/rcm_candidate.py` 도 새로 쓴다(생성 표식이 처음 다섯 줄에 있을 때만, `.bak` 를 남김)(§4.4, 결정 735 · 736, Q6 · Q7) |
| 6 | `rcm logs` 에 서버 찾기 줄과 `[rcm] checked out <sha>` 줄이 섞였다 빠졌다 한다. 함축: 찾기 잡음은 stderr, 또는 날 로그 모드 | 찾기 줄은 이미 stderr 에 한 번만 간다(F27). 결함 둘을 찾았다: 원격 워커(Python · Rust)가 돈 git_ref 잡은 서버 로그에 그 줄이 없다(F22~F24), `rcm logs N` 은 4 MiB 에서 끊는다(F26). 둘 다 고친다. 날 로그 모드는 두지 않는다(§4.5, 결정 737 · 738, Q8 · Q14) |
| 7 | 게이트가 「포트 충돌」로 실패했다. 판단거리: rcm 이 잡마다 빈 포트를 주나, 겹침을 막나, 하류가 고치나 | 원인은 하류 시험의 고정 포트(메인 세션이 운영 로그를 읽기 전용으로 읽음). rcm 은 문서만 쓴다(영어와 한국어 거울): 고정 포트 대신 포트 0, 또는 이미 있는 `concurrency_group` + `concurrency_scope = "host"`(§4.6, 결정 739, Q9) |
| 8 | 클라이언트가 많이 뒤처져도 `rcm check` 는 경고만. 함축: 하한을 올리거나 알린다 | 하한을 올리지 않는다(결정 83: 와이어 계약이 깨질 때만). 클라이언트는 기본으로 서버 판을 따라간다. 문서에 그 이유를 적는다(§4.6, 결정 740, Q10) |
| 9 | 같은 host_key 의 머신(서버의 `@local` 레인과 같은 Mac 의 원격 워커)을 화면에서 한 컴퓨터로. 오너 「[빌드 머신]에 왜 워커가 두개라고 뜨는거야?」 | 웹의 머신 절이 컴퓨터를 센다(`host_key`). 같은 컴퓨터의 줄은 붙어 있고 둘째 줄부터 「같은 컴퓨터」 표지. `/api/machines`, `rcm machines` 는 그대로(§4.7, 결정 741) |
| 10 | `rcm-ci` 를 오너의 Windows 기기(linux 풀)로도. 오너 「아니면 이 ci 들을 윈도우에서 [오너 기기]에 맡겨서 진행해보는거는 어때?」 | Q11 은 1.0.1 에 넣지 않고 M16 명세로 나누는 것으로 확정되었다(2026-12-16, 추천안). PR7 뒤 §6 #17 이 M16 명세를 연다. 이 명세는 그 설계의 뼈대만 적는다(§4.9, 결정 742, Q11) |
| 11 | M14 CJ25(옛 클라이언트가 새 플래그를 거절)는 판이 같아 실기 미판정 — 1.0.1 판 올림 뒤 다시 본다 | 마지막 PR(PR7)이 1.0.1 로 판을 올리고 릴리스한다. 그 뒤 시험 서버 둘로 CJ25 를 다시 본다(RQ30)(§4.10, 결정 743, Q12) |

오너가 글자로 확정한 것은 방향을 정한 「1.0.1 작업 진행해」와 질문 Q1~Q15 · 검사 레인에 한 답 「추천대로 진행」(2026-12-16) 둘이다. §11 의 행은 확정이거나 추천이다.

이 명세가 하지 않는 것은 아래와 같다.

- 요청 1. M14 에서 끝났다.
- 날 로그 모드.
- 파일에서 입력을 읽는 것(`-f name=@file`).
- 잡마다 빈 포트를 알려 주는 환경 변수.
- `MIN_CLIENT_VERSION` 을 올리는 것.
- `rcm machines` CLI 에서 머신을 묶는 것.
- 웹 「내 잡」 패널이 세션을 가리는 방식(`web/app.js` 의 `isMine`). 세션 이름표는 CLI 에만 들어간다.
- 요청 10 의 구현(Q11 의 답에 따른다).
- 운영 설정을 바꾸는 것. 그 일은 오너가 한다.

## 2. 범위

| 누가 | 무엇을 하나 |
|---|---|
| rcm(이 레포) | PR1~PR6(§5): 긴 입력과 알림 훅의 입력 값, 세션 이름표 · 취소 보호 · 전체 ref · 레포가 내주는 두 템플릿(감시기 · 릴리스 드라이버)의 취소, 키 목록 · 후보 도우미 갱신, 로그 동일성, 웹 머신 절, 문서. PR7: 1.0.1 릴리스. Q11 은 a 로 확정되었다(2026-12-16). 요청 10 은 PR7 뒤 별도 명세 M16(§6 #17)이다 |
| 하류 프로젝트(그 세션이 그 레포의 규칙대로) | 1.0.1 이 운영에 반영된 뒤: 다시 돌리기 입력에 `max_length` 를 선언(프리셋 파일)하고 잡 쪼개기를 없앤다(1.0.0 서버는 그 키를 거절하므로 반영 전에는 두지 않는다, §9) · 세션마다 `RCM_LABEL` 을 둔다 · 손으로 베낀 키 목록 대신 `rcm presets --keys` · `rcm skills install --into .` 로 후보 도우미를 받는다 · 시험의 고정 포트를 포트 0 으로(또는 그룹) · 릴리스 드라이버를 쓰면 `/rcm-release-driver` 를 다시 돌려 새 드라이버를 받는다. 그 전에도 드라이버를 돌리는 환경에 `RCM_LABEL` 이 없으면 취소는 오늘처럼 간다(F69) |
| 오너 | 결정 페이지(Q1~Q15, 검사 레인)에 답한다. 1.0.1 의 main 머지와 운영 반영을 승인한다(Q12). 하류 프리셋 파일의 운영 반영(`rcm reload`). 빌드 머신에 설치된 감시기 사본(`~/.config/rcm/scripts/rcm_ci_watch.py`, `skills/rcm-ci-connect/SKILL.md:36`)을 1.0.1 템플릿으로 다시 설치할지 정한다. 그 감시기의 환경에 `RCM_LABEL` 이 없으면 다시 설치하지 않아도 취소는 오늘처럼 간다(F61) |
| 메인 세션 | E1~E4(바깥 사실, 읽기 전용), 결정 페이지, 릴리스 PR 의 머지 · 반영 절차, RQ30 실기, §13, Q11 이 a 면 M16 명세 시작(§6 #17) |

## 3. 실측과 코드 제약

4판에서 잰 것은 셋이다. 첫째는 시나리오 접두어 확인이다. `./.venv/bin/python tools/scenario_trace.py --prefix-usage RQ` 는 `prefix RQ: no test uses it — free for a new workplan` 이라고 답했다. 둘째로 이 워크트리의 `.venv` 파이썬(3.11.15)에서 `python -c "import sys; print(sys.int_info.default_max_str_digits)"` 를 돌리자 `4300` 이 나왔다(F57). 셋째로 `cmp examples/server.toml src/remote_ci_monitor/templates/server.toml` 로 두 파일이 같음을 확인했다(F56). 5판에서 더 잰 것도 셋이다. 넷째로 `git grep -n -w cancel -- src/remote_ci_monitor/skills tools` 는 템플릿 두 곳을 보여 주었다(F61). 다섯째로 `git ls-files -s` 에서 `release_driver.sh` 는 `100755`, `rcm_candidate.py` 템플릿은 `100644` 였다. F64 를 다시 확인한 것이고 검토 R4-A 가 「unknown」으로 남긴 값이다. 여섯째로 이 워크트리 `.venv` 의 파이썬 3.11 에서 `tempfile._text_openflags` 에 `O_NOFOLLOW` 가 들어 있음을 보았다(`tempfile.py` 54-55줄, F72). 운영 수치는 4판처럼 모두 `—` 로 두었고 명세를 쓴 쪽(plan-lead)은 운영을 읽지 않았다. 오른쪽 칸은 그 사실이 설계에 미치는 것이다. 본문은 「F8」처럼 번호로 가리킨다.

사실 번호는 앞 판의 것을 지킨다. 1판의 F18a · F18b · F18c 는 F37 · F38 · F39 로 바꿨다. F40 ~ F47 은 2판에서, F48 ~ F55 는 3판에서, F56 ~ F68 은 4판에서, F69 ~ F74 는 5판에서 더한 사실이다. 4판에서 고친 사실은 F8, F15, F46 이고 5판에서 고친 사실은 F61, F63 이다.

### 긴 입력(요청 2)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F1 | `core/model.py:93-98` 에 `INPUT_TYPES`, `MAX_INPUT_LENGTH = 256`, `LONG_INPUTS = frozenset({"listing_json"})`, `MAX_LONG_INPUT_LENGTH = 64 * 1024` 가 있다. 긴 입력 규칙은 입력의 이름으로 정한다(버전 페이지 계약) | 입력마다 선언하는 길은 새로 생긴다. `listing_json` 의 이름 규칙은 그대로 남는다 |
| F2 | `core/inputs.py:56-58` 은 `limit = MAX_LONG_INPUT_LENGTH if spec.name in LONG_INPUTS else MAX_INPUT_LENGTH` 로 상한을 고른다. 오류 글은 `preset '<p>' input '<i>': value longer than <limit> characters` 다. 같은 길이 검사가 `string` 과 `choice` 에 돈다(`core/inputs.py:52-67`). `bool` 과 `int` 는 길이를 검사하지 않는다(`:31-51`) | 상한을 정하는 곳은 한 곳이다(RQ1). 길이 검사가 없는 bool · int 의 `max_length` 는 null 이다(§4.1) |
| F3 | `core/model.py:192-200` 은 `InputSpec(name, type, choices, default, pattern, description)` 이다 | 필드 `max_length: int \| None = None` 을 더한다 |
| F4 | `config.py:764` 는 `_INPUT_KEYS = {"name", "type", "choices", "default", "pattern", "description"}` 다. `config.py:804-806` 은 모르는 키를 `unknown key(s)` 로 거절한다. `config.py:796-846` 의 `_parse_input` 은 키마다 값을 검사하고 오류에 `preset '<p>' input '<i>'` 를 넣는다 | 새 설정 키 `max_length` 를 그곳에서 검사한다. 같은 거절 때문에 `max_length` 를 쓴 설정은 1.0.0 서버가 읽지 못한다(§9 되돌리기) |
| F5 | `core/status.py:551-560` 에서 `/api/status` 의 `presets[].inputs[]` 는 `name type choices default pattern description` 이다. `core/status.py:237-238` 의 주석은 「키만 더했다 — schema_version 은 그대로다(키를 빼거나 뜻을 바꿀 때만 올린다)」라고 적었다 | 키 하나 `max_length`(실효 상한, 길이 검사가 없으면 null)를 더한다. `schema_version` 은 1 로 남는다 |
| F6 | `client.py:2521-2531` 의 `preset_from_json` 은 상태 문서로 `InputSpec` 을 만들고 `max_length` 는 읽지 않는다. `cli.py:1080-1083` 과 `cli.py:1129-1132` 는 `rcm run -f` 를 보내기 전에 클라이언트에서 검사한다(`_usage`, 종료 2) | 클라이언트가 `max_length` 를 읽어야 한다. 키가 없는 옛 서버에서는 클라이언트가 256 을 지키므로 긴 값은 보내기 전에 거절된다(fail-closed, RQ2) |
| F7 | 서버도 다시 검사한다. 제출은 `server.py:4999`, eta 는 `server.py:4879` 다. 웹 「다시 돌리기」(`POST /jobs/{id}/run-again`, `server.py:6412-6415`)는 저장된 잡으로 본문을 만들고(`server.py:6449-6466`) 제출을 거친다(`server.py:4990`) | 검사는 하나를 함께 쓴다 |
| F8 | `server.py:318` 은 `MAX_JSON_BODY = 64 * 1024` 다. 넘으면 `server.py:7463-7466` 이 413 `JSON body larger than 65536 bytes` 로 답한다. 제출(`server.py:7664`)과 eta(`:7672`)는 기본 한도를 쓴다. `client.py:2038` 의 `json.dumps(json_body)` 는 기본값 `ensure_ascii=True` 라서 ASCII 밖의 글자 하나가 6바이트, astral 글자 하나가 12바이트가 된다. astral 글자도 Python 에서는 한 글자다. 오늘은 선언이 없는 string 이나 choice 입력 하나가 256자까지, 곧 JSON 으로 3 KiB 까지다. 그런 입력이 많은 프리셋은 이미 64 KiB 를 넘을 수 있다(오늘의 413) | 4096 상한은 `max_length` 를 선언한 프리셋에서 길이 검사가 있는 입력을 모두 센다. 선언한 입력은 선언값, 선언 없는 string 은 256(`listing_json` 은 65536), choice 는 가장 긴 선택지로 센다. bool 과 int 는 길이 검사가 없으므로(F2) 세지 않는다. 길이 검사가 있는 입력의 최악은 값만 4096 × 12 B = 48 KiB 다. int 값(F57)과 본문의 나머지(키, 소스 필드, 120자 이하의 `requester_label`)는 세지 않았다(`—`). 그래서 합 규칙은 64 KiB 에 닿지 않는다는 보장이 아니다. 닿으면 오늘처럼 413 이고 `rcm run` 은 종료 2 다(F54). RQ46 이 길이 검사가 있는 입력의 최악 본문을 잰다(검토 R3-B-6). `max_length` 가 하나도 없는 프리셋은 지금처럼 검사하지 않으므로 기존 설정이 새로 거절되지 않는다. 본문 한도는 바꾸지 않는다 |
| F9 | `runner.py:318-330` 의 `build_env` 는 입력마다 `RCM_INPUT_<NAME>` 에 값을 넣는다. Rust 의 `rust/rcmw/src/runner.rs:131-146`(`env_for_inputs`)도 같다. Linux 는 환경 문자열 하나를 128 KiB 로 묶는다(`MAX_ARG_STRLEN`. 커널 상수이고 여기서 재지 않았다). 4096자 × UTF-8 4바이트는 16 KiB 다 | 상한에서도 `E2BIG` 은 나지 않는다(RQ3) |
| F10 | `rust/rcmw/src/http.rs:18` 의 `MAX_BODY_BYTES = 16 MiB` 는 워커가 받는 응답의 한도다. claim 응답이 입력을 싣는다 | 워커 쪽에서 바꿀 한도는 없다 |
| F11 | `core/status.py:328`(큐 줄)과 `:426`(최근 줄)은 `inputs` 를 통째로 싣는다. 웹의 칩은 CSS 가 자른다(`web/style.css:635`, `:667`, `:680`). 입력 토스트는 JSON 전체를 보인다(`web/app.js:8219`). `rcm jobs` 와 `rcm top` 은 입력을 찍지 않는다(`cli.py:3210-3214`, `rcm jobs` 의 줄 찍기). 알림 훅은 입력을 환경 변수 하나에 싣는다(F48) | 상태 문서는 잡 하나에 입력 길이 합만큼까지 커진다. RQ6 · RQ60 · RQ61 이 그 한도와 390 px 화면을 본다. 알림 훅은 §4.1 의 결정 747 |
| F12 | `PLAN.md:178` 에 「길이 256」이 적혀 있다 | PR0 이 그 줄을 고친다 |
| F48 | (3판, 검토 R2-B-3) `core/notify.py:19` 는 `ENV_TEXT_LIMIT = 4096` 이다. `sanitize_text`(`core/notify.py:81-95`)는 값을 UTF-8 경계에서 limit 바이트로 자른다. `notify_env`(`core/notify.py:161`)의 `:212` 는 `"RCM_INPUTS": sanitize_text(json.dumps(job_row.get("inputs") or {}, sort_keys=True))` 다. `json.dumps` 의 기본값 `ensure_ascii=True` 라서 ASCII 밖의 글자는 이스케이프가 되고 잘린 값은 JSON 으로 읽히지 않는다. URL 규칙의 본문은 잡 행을 통째로 싣는다(`notify.py:207` 의 `"job": row`). 문서는 `RCM_INPUTS` (JSON) 이라고만 적었다(`docs/configuration.md:1373`) | 4096자 입력 하나가 JSON 으로 최대 48 KiB 라서 오늘 규칙으로는 훅이 깨진 JSON 을 받는다. 「fail-open 금지」(잘린 값을 통째인 척)에 걸린다 → 결정 747 |
| F54 | (3판, 검토 R2-B-5) `rcm run` 의 제출 실패는 `cli.py:1220-1227` 이 다룬다. `_submit_refused`(`cli.py:1376-1380`)의 목록 `(400, 401, 403, 413, 0)` 에 413 이 있으므로 413 은 종료 2(`USAGE_EXIT`)이고 stderr 는 `submit failed: <서버 글>` 이다. 클라이언트 검사(F6)는 입력마다의 상한만 본다. 선언이 없는 프리셋에는 합 검사가 없다(§4.1) | `rcm run` 이 64 KiB 넘는 본문을 실제로 보내는 길은 선언 없는 프리셋에 긴 입력이 많을 때다. 22개 × 256자 × 12 B = 67,584 B(RQ4 c) |
| F57 | (4판, 검토 R3-B-6) `core/inputs.py:41-51` 의 int 입력은 `int(raw.strip())` 으로 읽고 길이를 검사하지 않는다. 파이썬 3.11 의 int 문자열 변환 상한은 `sys.int_info.default_max_str_digits` = 4300 자리다(이 워크트리 `.venv` 3.11.15 에서 잼). 넘는 값은 `ValueError` 라서 `expected an int` 로 거절된다. 저장되는 값은 int 이고 JSON 에서 자리마다 1바이트다 | int 입력 하나가 JSON 으로 4300 바이트 남짓까지 든다. 합 규칙은 int 를 세지 않으므로(결정 728) F8 의 「한도에 닿지 않는다」는 길이 검사가 있는 입력에 대해서만 맞다. 닿으면 오늘의 413 → 종료 2 다 |
| F58 | (4판, 검토 R3-B-5) `sanitize_text`(`core/notify.py:81-95`)는 개행 · 탭(`_KEEP`, `:22`) 밖의 제어 문자, 0x7F(DEL), 홀로 남은 대리 값을 지운 뒤 자른다. `json.dumps` 의 기본 출력(`ensure_ascii=True`)은 ASCII 이고 0x20 밑의 제어 문자와 ASCII 밖의 글자는 `\uXXXX` 로 이스케이프하지만 0x7F 는 그대로 둔다. 입력 값에는 개행과 NUL 이 올 수 없다(`core/inputs.py:59`) | `sanitize_text` 가 `RCM_INPUTS` 에서 바꾸는 글자는 DEL 하나다. 결정 747 은 그 정리를 오늘처럼 두고 자르기만 뺀다(§4.1). 그래서 4096 바이트 이하의 값은 오늘과 바이트까지 같고, DEL 이 든 값은 오늘처럼 DEL 이 빠진 JSON 이다 |
| F59 | (4판, 검토 R3-B-7) `core/inputs.py:65` 는 `re.fullmatch(spec.pattern, value)` 를 서버의 요청 스레드에서 돈다. 패턴은 운영자가 설정에 쓴다 | 값이 256 에서 4096 자로 길어지면 되짚기가 많은 패턴은 더 오래 돈다. 코드는 바꾸지 않고 `docs/configuration.md` 가 긴 입력의 `pattern` 은 단순하게 두라고 적는다(RQ49, §9) |

### 세션 신원과 브랜치(요청 3)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F13 | `cli.py:3160-3166` 의 `--mine` 은 `requester.name` 이나 `joiners[].name` 가운데 하나가 `whoami().name` 과 같은 줄을 남긴다. 이 이름은 토큰의 이름이라서 토큰 하나를 함께 쓰는 세션은 모두 맞는다. 줄은 `requester{name,label}` 과 `joiners[{name,label,joined_at}]` 를 싣는다(`core/status.py:232-233`, `:244-245`). 줄은 `chain_id` 도 싣는다(`core/status.py:258-266`, `:387`, `:469`, `:511` 의 `**chain_json(job)`) | — |
| F14 | 지금 이름표는 `cli.py:1138` 의 `label = args.by or cfg_label or default_label(None)` 로 정해진다(`:1133` 은 주석, `:1134-1137` 은 `cfg_label` 을 읽는 `try`). 차례는 `--by` > `RCM_LABEL` / client.toml `label` > `"<user>@<host>"`(`client.py:2889-2892`)다. `config.py:2361-2362` 는 `RCM_LABEL` 을 받은 그대로 `cfg.label` 로 옮긴다. 앞뒤 공백을 자르지 않고 빈 값은 참거짓 판정에서 설정하지 않은 것이 된다. 서버는 `server.py:5011-5013` 에서 `requester_label` 을 받는다. 자르지 않고 120자보다 길면 400 `requester_label must be a string of at most 120 characters` 로 거절한다. 그래서 저장된 이름표가 클라이언트가 보낸 값과 다를 일은 없다 | 세션 이름표는 날것의 `RCM_LABEL` 과 견준다(RQ51). 빈 값은 없는 것이다(RQ52). `RCM_LABEL` 이 120자를 넘는 세션은 오늘 아예 제출하지 못한다(PR2 가 문서에 적는다, RQ39) |
| F15 | `PLAN.md:122` 는 「요청자와 합류자 모두 「내 잡」이다(… `rcm jobs --mine`)… `rcm jobs --mine` 은 그대로」라고 적었다(M12 결정 655). `PLAN.md:503` 의 CLI 칸과 `PLAN.md:876`(M1 지시 블록의 `rcm jobs [--mine] … (--mine 은 요청자+합류자)`)도 같은 뜻이다. M5h 는 `--mine` 을 세션 단위로 하는 일을 「안 만드는 것」에 넣었다. `docs/m5h-workplan.md:350`(§7)은 「`--mine` 을 세션 단위로 \| 토큰이 세션 신원이 아니다. 세션마다 토큰을 만들면 되고, 아니면 `--ref` 로 거른다(§4.5)」다. `:436-438`(§13-3)은 「한 기계의 모든 세션이 토큰을 공유하면 `rcm jobs --mine` 은 「이 기계의 잡」이 된다」고 적었다. `cli.py:3170-3171` 의 주석도 같은 말이다(검토 R3-B-12) | `RCM_LABEL` 이 있을 때 좁히면 그 경우의 `--mine` 뜻이 바뀌고 M5h §7 의 「안 만드는 것」 한 줄을 뒤집는다. 까닭: 하류는 한 Mac 의 세션들이 토큰 하나를 함께 쓰고(요청 3), 세션 신원은 이미 있는 `RCM_LABEL` 이 맡는다. 토큰 신원(F13)과 `--ref` 는 그대로 둔다. §11 결정 731 과 Q2 에 표시했다. PR0 이 PLAN.md 세 줄에 결정 731 을 적고(§5) PR2 가 `cli.py:3170-3171` 주석을 고친다 |
| F16 | `cli.py:2027-2081` 의 `cmd_cancel` 은 누구의 잡인지 보지 않고 취소를 보낸다. 파서는 `cli.py:7428-7443`(`--cancel-token`, `--submission-id`)이다. 오늘 보내는 요청은 이렇다. `--cancel-token` 이 있거나 상태 파일에 그 잡의 이 토큰 항목이 있으면 `POST /api/jobs/N/cancel` 하나만 보낸다. 항목이 없으면(`cli.py:2044`) `_chain_root`(`cli.py:2018-2024`, `:2047` 에서 부름)가 먼저 `GET /api/jobs/N?tail=0`(`client.py:2340-2341`)을 한다. 그래서 admin 이 다른 토큰의 잡을 취소할 때, `cancel_requires_submission_token` 서버에 저장한 비밀이 없을 때, 상태 파일에 없는 `--submission-id` 를 줄 때는 GET 하나 뒤에 POST 를 보낸다. 서버의 취소(`server.py:6586-6665`)에서 `leave_submission` 비밀은 그 참가자만 빼고(`:6610-6632`) `cancel_job` 비밀은 잡을 취소한다. 비밀이 없으면 오늘의 이름 규칙을 따른다 | 막는 장치는 클라이언트가 요청을 보내기 전에 하는 확인이다. `_chain_root` 는 비밀을 찾는 일이지 주인을 확인하는 일이 아니므로 그대로 둔다 |
| F17 | `core/render_text.py:1096-1097` 은 `MAX_IDENT = 32` 다. `:1163-1190` 의 `source_ident` 는 sha 를 남기고 32자에서 자른다. `source_ident(` 를 부르는 곳은 `rcm jobs`(`cli.py:3212`)와 `rcm top`(`core/render_text.py:1649`) 둘뿐이다. `rcm eta` 는 ident 칸이 없다. 결정 71(`PLAN.md:770`)은 「`rcm jobs`·`rcm top` 최근 줄에 `<ref\|branch> @<짧은 sha>`(32자에서 자른다)」다. 이름표 칸은 자르지 않는다(`cli.py:3211` 의 `{label:<20}`) | `rcm jobs` 에서 자르지 않으면 그 명령에서만 결정 71 을 벗어난다. 결정 71 은 `rcm top` 에 남는다. §11 에 표시했고 PR0 이 `PLAN.md:770` 에 적는다 |
| F40 | 같은 토큰으로 합류하면 합류자 행이 남지 않는다. `store.py:3327-3332` 는 `row["requester_name"] != name` 일 때만 `joiners` 에 넣는다. 서버 주석(`server.py:6614-6617`)도 「요청자 본인의 두 번째 세션은 이름 행이 없다」라고 적었다. `joiners` 의 기본 키는 `(job_id, name)` 이다(`store.py:365-371`) | 이름표만 보는 규칙으로는 세션 B(A 와 같은 토큰)가 A 의 잡에 합류한 것을 알 수 없다. 1판 RQ7 의 「합류한 잡은 두 목록에 모두 든다(합류자 이름표가 맞는다)」는 요청 3 이 말하는 바로 그 경우(같은 Mac, 같은 토큰)에서 거짓이었다 |
| F41 | rcm 상태 파일은 이 머신에서 이 사용자가 낸 제출을 이미 모두 적는다. `submissions.py:1-16` 에 따르면 파일은 `$XDG_STATE_HOME/rcm/submissions.json` 이고 권한은 0600, 항목은 `{server, job_id, submission_id, cancel_token, role, token_fingerprint}` 다. `remember`(`submissions.py:120-156`)는 `_keep_submission`(`cli.py:401-450`)이 부른다. `_keep_submission` 은 `submission` 을 받은 `rcm run` 마다 불리고 합류했으면 역할을 `leave_submission` 으로, 아니면 `cancel_job` 으로 둔다(`cli.py:415`). `forget`(`submissions.py:159-177`)은 비밀을 쓴 항목을 지운다. 항목이 `MAX_ENTRIES = 200`(`:40`)을 넘으면 끝난 잡의 항목만 지운다(`:101-117`). `_load`(`:61-68`)는 읽은 항목 dict 를 그대로 두고 `remember` 와 `forget` 은 같은 dict 를 다시 쓴다. 그래서 옛 클라이언트가 모르는 키도 그 클라이언트가 파일을 쓴 뒤에 남는다. 이 파일은 이 머신에서 이 사용자의 모든 세션이 함께 쓴다(`XDG_STATE_HOME` 하나) | 제출한 프로세스의 `RCM_LABEL` 을 항목에 적어 두면 세션이 `--by` 로 낸 잡과 같은 토큰으로 합류한 잡을 알아볼 수 있다. 와이어와 DB 는 바뀌지 않는다 |
| F51 | (3판, 검토 R2-B-2) 비밀을 고르는 `submissions._find`(`submissions.py:194-212`)는 같은 서버 · 같은 잡 · 같은 지문의 항목 가운데 **마지막** 항목을 고른다(`submission_id` 를 주면 그 항목). `find`(`:215-224`)가 그것을 돌려준다. 모듈 docstring(`:10-16`)은 「요청자 세션이 같은 토큰의 나중 합류 항목을 집으면 「나가기」로 끝나 아무 일도 없다 — 안전한 쪽」이라고 적었다. `cmd_cancel`(`cli.py:2027-2081`)은 `:2038-2043` 에서 잡으로, 없으면 `:2044-2054` 에서 사슬 뿌리로 `find` 를 부른다. 서버의 `leave_submission` 비밀은 그 참가자만 뺀다(F16) | 세션 A 의 잡에 같은 토큰 세션 B 가 나중에 합류하면, A 의 `rcm cancel N` 은 보호를 지나도 B 의 항목을 집어 `left: true`, 종료 0 으로 끝난다. 잡은 취소되지 않는다. 요청 3 의 바로 그 경우다 → §4.2 가 세션의 항목을 먼저 고른다(RQ50 · RQ56) |
| F53 | (3판, 검토 R2-A-10) `RCM_LABEL` 은 `docs/configuration.md:3360` 에 「`RCM_SERVER`, `RCM_TOKEN` and `RCM_LABEL` override the file」로 적혀 있다. `docs/commands.md` 에는 `RCM_LABEL` 이 없다 | PR2 가 `docs/configuration.md` 에도 세션 뜻과 120자 상한을 적는다(RQ39) |
| F60 | (4판, 검토 R3-A-3) `cmd_cancel` 의 POST 가 실패하면 `cli.py:2069` 의 `_pair_client_fail(e)` 판정을 먼저 지나고(짝지은 클라이언트, 보내기 전이면 2), 그 밖에는 `cli.py:2073` 의 `return USAGE_EXIT if e.status else EXIT_UNKNOWN` 이다. HTTP 상태가 있는 실패(401 · 403 · 404 · 5xx 모두)는 2, 상태가 없는 실패(닿지 않음)는 3 이다. `_pair_client_fail` 의 docstring(`cli.py:679-680`)은 자기 `except ClientError` 를 가진 명령이 모두 이 판정을 먼저 지난다고 적었다. `docs/commands.md:73` 은 3 을 「unknown: lost after a server restart, server unreachable, or `--timeout` elapsed」로 적었다 | 주인 확인 GET 의 401 · 403 은 분명한 거절이므로 POST 처럼 2 다. 닿지 않음과 5xx 는 주인을 모르는 것이므로 3 이다(§4.2). 5xx 에서 POST(2)와 GET(3)이 다른 까닭은 GET 이 보내기 전의 확인이고 모르는 것을 거절로 치지 않기 때문이다 |
| F61 | (4판, 5판에서 고침 — 검토 R4-A-1) 레포가 내주는 스킬 템플릿 가운데 `rcm cancel` 을 부르는 곳은 **둘**이다. 감시기 `skills/rcm-ci-connect/templates/rcm_ci_watch.py:779`(F70)와 릴리스 드라이버 `skills/rcm-release-driver/templates/release_driver.sh:215`, `:406`, `:407`(F69)이다(`git grep -n -w cancel -- src/remote_ci_monitor/skills tools`). 4판은 감시기 하나라고 적었는데 그 grep 이 드라이버도 보여 준다. `scripts/acceptance/*.sh` 는 시험 서버의 실기 하네스이고 스킬로 나가지 않는다. 감시기의 `cancel`(`:775-791`)은 `self.rcm("cancel", str(job_id))`(`:779`)를 부르고 종료 코드를 보지 않는다. stdout 의 `left` 가 참이 아니면 늘 `cancel #N <why>` 를 남긴다(`:791`). `rcm()`(`:709-729`)은 `env = {**os.environ, "RCM_SERVER": …, "RCM_TOKEN": …}`(`:712`)로 부른다. 감시기의 제출은 `--by ci-watch@<host>` 다. 시험 `tests/test_ci_connect_watch.py` 의 `:311`, `:330`, `:671`, `:1058`, `:1139` 가 argv 를 `[["cancel", "<N>"]]` 로 단언한다. 가짜 rcm(`tests/ci_fakes.py:370-379`)은 단계마다 stdout · stderr · 종료 코드(`rc`) · `sleep` 을 줄 수 있다. 빌드 머신의 설치 사본은 `~/.config/rcm/scripts/` 에 있다(`skills/rcm-ci-connect/SKILL.md:36`) | 두 템플릿 모두, 그 환경에 `RCM_LABEL` 이 있고 그 잡의 세션 기록이 없으면(재시작, 상태 파일 정리, 다른 세션) 새 보호가 취소를 거절하는데 템플릿은 그 실패를 삼킨다. PR2 가 두 템플릿을 고친다: `--any-requester` 를 붙이고 종료 코드를 본다. 옛 rcm 이 그 플래그를 모르면 플래그 없이 한 번 더 부른다(§4.2, RQ68 · RQ71 · RQ72) |
| F62 | (4판, 검토 R3-B-8) 취소가 성공하면 `cli.py:2074-2075` 가 쓴 항목을 `submissions.forget` 으로 지운다 | `--by` 로 낸 잡이나 같은 토큰으로 합류한 잡은 첫 취소 뒤 세션 기록이 사라진다. 같은 세션의 두 번째 `rcm cancel N` 은 「이 머신에 기록이 없다」로 거절된다(종료 2, `--any-requester` 안내). 이 동작을 문서에 적고 RQ43 이 잠근다 |
| F63 | (4판, 5판에서 고침 — 검토 R4-A-2) `tests/conftest.py:331-340` 의 autouse `_follow_isolation` 은 `XDG_*` 를 시험마다 새로 두고 `FOLLOW_ENV`(`:320-328`)를 지우지만 `RCM_LABEL` 은 지우지 않는다. 시험 파일 여럿이 스스로 지운다(`tests/test_cancel_capability.py:128`, `tests/test_cli_retry_m5s.py:49-50` 의 `fake` 픽스처 등). 지우지 않는 예: `tests/test_pairing_worker_e2e.py` 의 `home` 픽스처(`:1140-1148`)는 `:1145` 에서 `XDG_CONFIG_HOME`, `RCM_CONFIG`, `RCM_SERVER`, `RCM_TOKEN`, `RCM_WORKER_TOKEN` 만 지우고, 그 픽스처를 쓰는 `test_g2_a_commands_with_their_own_handler_end_j2_before_sending_with_2`(`:1597-1609`)가 `rcm cancel 5` 를 돈다. 4판이 예로 든 `tests/test_cli_retry_m5s.py:167` 은 틀렸다(그 시험은 `fake` 를 쓴다) | 개발자 셸에 `RCM_LABEL` 이 있으면 1.0.1 뒤 그런 시험이 주인 확인 GET 을 더 보내거나 거절된다. PR2 가 `_follow_isolation` 에서 `RCM_LABEL` 도 지운다. 그 값이 필요한 시험은 `monkeypatch.setenv` 로 둔다(4판과 같은 결론, 근거만 고침) |
| F69 | (5판, 검토 R4-A-1) 릴리스 드라이버 템플릿 `skills/rcm-release-driver/templates/release_driver.sh`(권한 `100755`)는 `set -euo pipefail`(`:19`)로 돈다. rcm 은 `RCM="${RELEASE_RCM:-rcm}"`(`:40`)이고 잡은 `--by "release-driver@$(hostname -s)"`(`:172`)로 낸다. 취소는 두 곳이다. `fail_red`(`:212-226`)는 게이트가 빨가면 `:215` 에서 QA 잡을 `${RCM} cancel "${QA_JID}" >/dev/null 2>&1 && note …` 로 취소한다. 실패하면 아무 말이 없고 `fail_red` 는 어차피 종료 1 이다. `do_abort`(`:403-409`)는 `:406` · `:407` 에서 캐시된 gate · qa 잡을 `>/dev/null 2>&1 \|\| true` 로 취소하고 캐시를 지운 뒤 `aborted` 를 찍는다(`:408`). `main` 은 `do_abort; exit 0`(`:429`)이다. 드라이버의 종료 코드는 0, 1(빨강 · 실패, `:12`), 2(번호가 필요함 · 환경 막힘, `:68` 의 `die` 기본값, `docs/release-contract.md:410-412`)다. 끝난 잡의 취소는 서버가 409 `job already finished (<state>)`(`server.py:6675`)로 답하고 `rcm cancel` 은 stderr `rcm: cancel failed: job already finished (<state>)` 와 종료 2 다(`cli.py:2072-2073`, `_err` `cli.py:186-187`). 스킬 문서는 「`--abort` closes an open PR, cancels the cached jobs, deletes the cache」라고 적었다(`skills/rcm-release-driver/SKILL.md:95`). 이 템플릿을 실제로 돌리는 시험은 `tests/test_skills_templates.py`(`:65` 의 `--selftest`, `:451`, `:468`, `:480`)다. `tests/test_release_driver.py` 는 러너 `release_driver.py` 를 가짜 드라이버(`FAKE`, `:35-47`)로 시험하고 이 템플릿을 돌리지 않는다(`:1-2`) | `RCM_LABEL` 이 있는 세션에서 `--abort` 하면, 그 세션에 기록이 없을 때 보호가 거절하는데 드라이버는 `aborted` 와 0 을 낸다. 게이트 · QA 잡은 돈다(「fail-open 금지」). 종료 코드를 보게 고치면 이미 끝난 잡(409)이 늘 실패가 되므로, 그것은 취소된 것으로 쳐야 한다. 드라이버 시험은 템플릿을 실제로 돌리는 새 파일에 둔다(§5, RQ71) |
| F70 | (5판, 검토 R4-B-2 · R4-A-4) 감시기의 `cancel` 은 None 을 돌려주고, 부르는 세 곳은 결과와 무관하게 상태를 적는다. (1) taken-over(`:1045-1049`): 잡이 끝나지 않았으면 취소하고 `entry["word"] = "taken-over"`. (2) unavailable(`:1093-1097`): `error` 를 먼저 올리고(`:1095`) `word = "unavailable"`(`:1096`) 뒤 취소(`:1097`). (3) `cancel_gone`(`:1125-1149`): `gone_at` 을 판정 **앞**에서 적고(`:1144`, 한 번만 판정) 큐에 있고 감시 혼자 낸 잡이면(`:1147`) 취소 뒤 `word = "gone"`(`:1149`). `:1134` 는 `gone_at` 이 있는 항목을 건너뛴다. `follow` 는 `word` 가 None · queued · running 이 아니면 `:1028` 에서 돌아가고, 가장 새 상태가 pending 이 아니면 `:1050-1054` 에서 `word` 를 그 상태의 낱말로 두고 돌아간다. `rcm()` 은 시한이 지나면(`:722-725`, 로그 `rcm cancel timeout after 60s, skipped`) 또는 실행하지 못하면(`:726-729`, 로그 `rcm cancel could not start: <예외 이름>`) None 이고, 그때 `cancel` 은 `:791` 의 `cancel #N <why>` 를 남긴다. 로그 줄은 `<시각> <repo> <사건>` 이다(`:206-208`). 시험 장치: 시한은 `RCM_TIMEOUT` 바꿔 끼우기와 `sleep` 단계(`tests/test_ci_connect_watch.py:490-493`), 없는 실행 파일은 설정의 rcm 경로 바꾸기(`:1184-1192`) | 실패를 실패로 남기는 것만으로는 아무도 다시 하지 않는다(검토 R4-B-2). (1) · (3) 은 `word` · `gone_at` 을 성공했을 때만 적으면 다음 바퀴가 다시 판정한다. (2) 는 `error` 를 이미 올렸으므로 다음 바퀴가 `:1050-1054` 에서 멈춘다. 그래서 (2) 에만 다시 할 표시(`cancel_retry`)가 필요하다(§4.2). None(시한 · 실행 못 함)도 실패다(검토 R4-A-4) |
| F74 | (5판, 검토 R4-B-1) `_pair_client_fail(e, *, after_send=None)`(`cli.py:675-693`)은 J2 가 「보내기 전」이면 2, 「무엇인가 한 뒤」면 3 이다. `after_send` 를 주지 않으면 관문이 단 값(이 클라이언트의 요청 하나가 답을 받았나, `client.py:1919` 의 `e.after_send = self.sent`)을 쓴다. 단계가 정해진 자리는 값을 넘긴다: `rcm run` 의 제출 `cli.py:1222`, `:1433` 의 `_pair_client_fail(e, after_send=False)`. 짝지은 클라이언트의 J2 시험 `test_g2_a_commands_with_their_own_handler_end_j2_before_sending_with_2`(`tests/test_pairing_worker_e2e.py:1597-1609`)의 `["cancel", "5"]` 는 `RCM_LABEL` 없이 돌므로 주인 확인 GET 에 닿지 않는다. 그 시험은 종료 2, `could not prove it is the coordinator`, `nothing was sent`, `retrying` 없음, 토큰 실린 요청 0개(`rec.with_authorization() == []`)를 단언한다 | 주인 확인 GET 은 `RCM_LABEL` 이 있을 때 `rcm cancel` 의 첫 요청이고 취소를 보내기 전이다. 그 자리에 `after_send=False` 를 적어 「보내기 전」을 코드에 남긴다. 그 길을 지키는 행이 없었으므로 RQ37 (f) 를 더한다 |

### 키 목록(요청 4)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F37 | (1판 F18a) `config.py:710-745` 의 `_PRESET_KEYS`(키 34개), `config.py:751` 의 `_NEEDS_KEYS`, `:759` 의 `_RETRY_KEYS`, `:764` 의 `_INPUT_KEYS`, 그리고 `core/model.py:93` 의 `INPUT_TYPES` 가 있다 | 내줄 목록은 이미 한 곳에 있다 |
| F38 | (1판 F18b) `cli.py:3686-3719` 의 `cmd_presets` 는 `--json` 이면 서버의 `presets` 배열을 그대로 찍고 평문이면 프리셋마다 한 줄을 찍는다 | 두 출력은 바이트까지 그대로 두고 새 플래그를 더한다 |
| F39 | (1판 F18c) 클라이언트는 기본으로 서버의 판을 따라간다(`cli.py:794-818` 의 `_follow_tail`, `cli.py:7189-7192` 의 `NO_FOLLOW_HELP`) | 따라갈 때는 클라이언트 자신의 키 집합이 곧 서버 빌드의 것이다. 따라가지 않을 때는 `__version__` 과 `/api/health.version` 을 견주면 알 수 있다. 다만 F47 이 말하는 한계가 있다 |
| F47 | 판 문자열이 같다고 코드가 같다는 증명은 아니다. `follow.install_kind()`(`follow.py:474-492`)는 `wheel`, `editable`, `source` 가운데 하나이고 메타데이터의 판이 돌고 있는 `__version__` 과 다르면 `source` 다. `FollowState.followed`(`follow.py:278`)는 프로세스가 캐시에서 서버의 wheel 을 돌리는지 말한다. `main(argv)` 에서는 `follow.current_state()`(`follow.py:293-295`)가 None 이다. `/api/health` 는 `client_wheel.sha256`(`server.py:7112`, `:6956-6963`)을 싣지만 키 목록은 싣지 않는다 | 개발 클라이언트(`editable`/`source`)는 서버와 판이 같아도 서버에 없는 키를 담을 수 있다. PR1 뒤에는 `__version__` 이 아직 1.0.0 인데 `max_length` 가 있다. 클라이언트는 이것을 자기에 대해서는 알 수 있다. 서버가 릴리스 판 번호로 개발 트리를 돌리는 경우와 개발 트리를 editable 이 아니게 `pip install .` 한 경우(`wheel` 로 보고된다)는 알 수 없다 |

### 후보 도우미(요청 5)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F18 | 템플릿은 `skills/rcm-store-connect/templates/rcm_candidate.py` 에 있고 `rcm-connect/` 아래가 아니다. 2줄이 `# generated by rcm-store-connect` 이고 24-33줄이 `include` 를 설명한다. `pick_target` 은 `:280-307` 이다. 이름이 맞지 않으면 프리셋을 `server.toml` 에 덧붙인다. 그 결과 `defined in both` 가 나면 `plan_include`(`:470-478`)가 그것을 `pass --into <entry> to merge them into an included file instead` 로 끝나는 메시지로 바꾸고 `SystemExit` 로 0 이 아닌 종료를 한다. 이 파일에 `grep -c "{{"` 를 돌리면 0 이다(자리표시자가 없다) | — |
| F19 | 이 템플릿은 `254fc45d feat(skills): 후보 도구가 include 를 따른다`(#213)로 들어왔다. CHANGELOG 의 `## [0.7.0] - 2026-11-19` 는 `CHANGELOG.md:1852` 이고 그 항목은 `:1894-1909` 다. `git tag --contains 254fc45d --sort=v:refname` 의 첫 태그는 `v0.7.0` 이다 | 템플릿은 v0.7.0 부터 `include` 를 알았다 |
| F20 | `cli.py:7136-7186` 의 `rcm skills install --into DIR` 은 `skills/<name>/…` 를 `DIR/.claude/skills/<name>/…` 로만 복사한다(`cli.py:7160-7162`). 찍는 말은 `kept` / `skipped … (differs; use --force to overwrite)` / `written` 이고 건너뛴 파일이 하나라도 있으면 종료 1 이다. 프로젝트 사본 `scripts/rcm/rcm_candidate.py` 는 스토어 스킬의 단계가 쓴다(`skills/rcm-store-connect/SKILL.md:198-212`). 그 단계의 `owned()`(`:198-200`)는 셋 가운데 하나면 스킬의 파일로 본다: 처음 다섯 줄에 `# generated by rcm-store-connect` 가 있다, `OWNED` 에 이름이 있다. `OWNED` 는 앞선 실행이 프로젝트 문서 `docs/rcm-connect.md` 의 `Created:` 아래에 적은 파일과 표식 grep 이 찾은 파일이다(`:158-159`, `:165`). 그런 파일은 `.bak` 를 남기고 새로 쓴다. 그렇지 않은 파일이 다르면 `differs … re-run with --force` 로 두고 넘어간다 | `rcm skills install` 은 프로젝트가 실제로 돌리는 사본을 새로 쓰지 않는다. §4.4 의 rcm 규칙은 표식만 본다 — `owned()` 보다 좁다(검토 R2-A-6). 하류 사본에 표식이 있는지는 E1 이다 |
| F21 | 하류의 에이전트는 템플릿을 `skills/rcm-connect/templates/` 아래에서 찾았다(요청 원문). 템플릿은 `rcm-store-connect` 아래에 있다 | `skills/rcm-connect/SKILL.md` 에 도우미 템플릿의 위치를 알리는 줄 하나를 더한다 |
| F43 | `cmd_skills` 의 docstring(`cli.py:7137-7142`)은 계약을 적었다. 「이미 있는 파일은 같으면 `kept`, 다르면 `--force` 없이는 `skipped` 로 두고 끝에 1 로 나간다 — 프로젝트가 손본 스킬을 조용히 되돌리지 않는다」 | §4.4 의 갱신도 이 계약을 지켜야 한다. 스스로 생성된 파일이라고 밝힌 파일(표식)만 쓴다. 쓸 때는 그 파일 이름을 담은 줄을 찍고 `.bak` 를 남긴다. 표식이 없는 사본은 `skipped` 와 종료 1 의 규칙을 따른다. 바뀐 점은 §4.11 에 적는다 |
| F64 | (4판, 검토 R3-B-1) 오늘 `cmd_skills` 는 `target.exists()` 뒤 `target.write_bytes(data)` 로 쓴다(`cli.py:7165-7180`). 둘 다 심볼릭 링크를 따라간다. 스토어 스킬은 `cp "$2" "$2.bak"`(`skills/rcm-store-connect/SKILL.md:207`)로 `.bak` 를 덮어쓰고, 쓴 뒤 `chmod +x … scripts/rcm/rcm_candidate.py`(`:215`)를 한다. 패키지 템플릿의 권한은 `100644` 다(`git ls-files -s`) | 새 갱신이 같은 쓰기를 쓰면 `--force` 가 `.claude/skills/` 밖에서 링크를 따라 프로젝트 밖 파일을 쓰고, 두 번째 갱신이 첫 `.bak` 를 덮고, 실행 권한을 잃는다. §4.4 가 셋을 막는다: 경로를 `lstat` 으로 보고, `.bak` 는 비어 있는 이름에만 만들고, 옛 권한을 새 사본에 건다. `.claude/skills/` 아래 복사(오늘 동작)는 이 명세가 바꾸지 않는다 |
| F65 | (4판, 검토 R3-B-10) 갱신은 바이트만 견준다. 쓰는 바이트는 돌고 있는 rcm 패키지의 템플릿이다. 클라이언트는 기본으로 서버 판을 따라간다(F39). `--no-follow` 이거나 판을 고정한 옛 클라이언트는 자기의 옛 템플릿을 쓴다. 스토어 스킬의 재개 grep(`skills/rcm-store-connect/SKILL.md:158`, `grep -rl '^# generated by rcm-store-connect' scripts docs`)은 표식이 든 `.bak` 도 찾는다. 그 이름은 `OWNED` 에 들지만 `install_file` 은 정해진 대상 경로에만 쓰고(`:214` 등) `.bak` 경로는 대상이 아니다 | 옛 클라이언트가 더 새 사본을 옛 템플릿으로 바꾸고 `updated` 를 찍을 수 있다. 옛 바이트는 `.bak` 에 남는다. 판을 견주지는 않는다(템플릿에 판이 없다). 문서가 「서버를 따라가는 rcm 으로 돌린다」고 적는다. `.bak` 가 `OWNED` 에 드는 것은 해가 없다 |
| F71 | (5판, 검토 R4-A-5) `cmd_skills` 는 건너뛴 파일이 하나라도 있으면 끝에 stderr 한 줄 `skills: <n> file(s) differ from the packaged copy — rerun with --force` 를 찍고 1 로 끝난다(`cli.py:7183-7185`) | 보통 파일이 아닌 경로는 `--force` 로도 쓰지 않으므로(§4.4) 그 줄의 「rerun with --force」는 틀린 안내다. 그런 경로는 따로 센다. 끝줄을 따로 하나 찍고 다른 파일 때문인 줄은 오늘 글 그대로 둔다(§4.4, RQ69) |
| F72 | (5판, 검토 R4-B-3) `cli.py:19-25` 는 `sys.platform == "win32"` 이면 import 전에 「native Windows is not supported — install and run rcm inside WSL」을 찍고 `SystemExit(2)` 로 끝난다. 그래서 오늘 `rcm skills install` 은 네이티브 Windows 에서 돌지 않는다(검토가 `cli.py:19` 를 「CLI 가 Windows 에서 돈다」로 읽었는데 반대다). 레포의 관례는 `getattr(os, "O_NOFOLLOW", 0)` 이다(`pair_state.py:179`, `:514`, `shelf_copier.py:125`, `pairing.py:94`, `shelf_server.py:799`, `remote_workers.py:148`, `tree_cache.py:65`). 이름을 그냥 쓰는 곳은 `become.py:890` 과 `collect.py:83` · `:89` 다. `tempfile.mkstemp` 는 `O_EXCL` 에 더해 있으면 `O_NOFOLLOW` 를 건다(파이썬 3.11 `tempfile.py:54-55`) | §4.4 는 관례대로 `getattr(os, "O_NOFOLLOW", 0)` 을 쓴다. 0 인 곳에서는 앞의 `lstat` 확인이 막는다. RQ69 · RQ70 은 POSIX 에서만 뜻이 있다(심볼릭 링크와 권한 비트) |
| F73 | (5판, 검토 R4-B-5) `collect.py:65-69` 의 `open_anchored` 는 「`O_NOFOLLOW` 는 마지막 조각만 지킨다 — 검사한 부모 디렉터리가 그사이 심링크로 바뀌면 못 막는다」고 적고, 그래서 뿌리 fd 에서 조각마다 `dir_fd` 로 닻을 내리며 내려간다. 그 함수는 잡 코드가 쓴 워커 워크스페이스(믿지 않는 쓰는 이)를 읽는다 | §4.4 의 「경로를 먼저 본다」는 그때의 모습이다. 확인 뒤 쓰기 전에 조상 폴더가 링크로 바뀌면 따라간다. 검토는 「레포가 이미 받아들인 한계」라고 했지만 `collect.py` 는 그 한계를 받아들이지 않고 `dir_fd` 로 막는다. 이 명세는 막지 않는다. 바꿔칠 수 있는 쓰는 이는 사용자 자신의 프로젝트 폴더에 쓸 수 있는 사람이고 그 사람은 이미 그 파일을 직접 고칠 수 있다. §9 와 §7 의 Excluded 줄(②)에 적는다 |

### 로그(요청 6)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F22 | 서버의 로컬 레인은 자재화 줄을 서버의 잡 로그에 쓴다. `worker.py:657-667` 의 `log=lambda line: self._append_log(log_path, line)`, `materialize.py:310` 의 `[rcm] fetching <ref> from <repo>`, `:332` 의 `[rcm] checked out <sha7>`, `gitops.py:232-234` 의 `[git] <stderr line>` 이다. `tests/test_worker_gitref.py:127-129` 가 로컬 레인에서 fetching → checked out → 스크립트 출력의 차례를 잠근다 | 아래 「결론」 행 |
| F23 | Python 원격 워커는 같은 줄을 자기 파일에만 쓴다. `remote_worker.py:3800-3805` 의 `_log` 는 `spec.log_path` 에 덧붙인다. 서버 쪽 사본은 `observer.output` 으로만 채워진다. `runner.py:427-433` 은 `requires` 사전 점검 줄을 두 곳에 다 쓰고 주석에 「같은 줄을 관찰자에게도 주어 원격 워커의 서버 로그에도 남는다」라고 적었다 | 아래 「결론」 행 |
| F24 | Rust 워커도 같다. `rust/rcmw/src/worker.rs:2688-2693` 의 닫개는 `s.log_path` 에만 덧붙인다. 시험 `rw17_worker_a_a_git_ref_job_runs_on_the_submitted_sha_from_this_workers_repos`(`worker.rs:7255-7275`)는 그 줄을 로컬 파일에서 확인하고 서버 로그에서는 스크립트 출력만 본다. Rust 의 `git.rs:492` 와 `:511` 이 같은 두 줄을 낸다 | 아래 「결론」 행 |
| F44 | 자재화할 때 잡의 출력 흐름에 닿는 길은 두 구현 모두 이미 있다. Python 에서는 `_materialize(self, spec, job)`(`remote_worker.py:3789`)가 `materialize=lambda s: self._materialize(s, job)`(`:3945`)로 불린다. 그 호출은 `observer`(`_RemoteObserver`, 클래스 `:1139`, `output(self, data: bytes)` `:1183`)가 보이는 실행 안에 있고 관찰자는 이미 쓰이고 있다(`:3939` 의 `observer.phase(PHASE_MATERIALIZING)`). 같은 메서드를 시험 도우미도 두 인자로 부른다(F50). Rust 에서는 `materialize_git(&self, s: &RunSpec, job_id: u64)`(`worker.rs:2667`)에 `Observed` 가 없다. 이 함수를 부르는 곳은 `run_one(…, o: &Arc<Observed>)`(`:2572`, 호출 `:2592`) 하나이고 거기에는 `o` 가 있다. `o` 는 실행 전에 `open_job`(`:2435-2448`)이 만든다. `Observed` 는 `runner::Observer::output`(`:857`, `:864-874`)을 구현하고 잡의 outbox 에 덧붙인다. 프로세스 출력이 가는 곳과 같다. `git::Git.log` 는 `&'a dyn Fn(&str)`(`git.rs:333-338`)이라서 닫개가 `Arc<Observed>` 를 빌리거나 그 복제본을 담을 수 있다. 시험 도우미 `observed(w, job_id, irreversible)`(`worker.rs:4715`)가 시험용 `Observed` 를 만든다 | 두 호출 자리에는 이미 관찰자가 있다. Python 의 새 인자는 기본값이 None 인 키워드 인자다(F50). 명세가 고칠 소스 파일은 `remote_worker.py` 와 `rust/rcmw/src/worker.rs` 둘뿐이다 |
| F25 | 실패 길은 이미 서버로 보낸다. `remote_worker.py:3990-3994` 는 `[rcm] {e.log}` 를 서버 로그로 보내고 주석에 「원문(경로·git stderr·argv[0])은 서버의 잡 로그로 — 거긴 토큰이 있어야 읽는다. 로컬 레인은 `_append_log` 로 같은 일을 한다」라고 적었다 | 성공 길의 줄을 보내는 일은 이미 있는 규칙을 따른다(M3: `docs/m3-workplan.md:74`) |
| 결론 | 코드를 읽고 내린 결론이고 재현하지는 않았다. git_ref 잡을 서버 자신의 레인이 돌렸으면 서버 로그에 `[rcm]`/`[git]` 줄이 있고 원격 워커가 돌렸으면 없다 | 운영에서는 메인 세션이 읽기 전용으로 E3 를 확인한다 |
| F26 | `server.py:6849` 는 `want = 4 * 1024 * 1024` 다. `:6878` 은 `more = not job.is_terminal` 을 돌려준다. `cli.py:3647-3656` 의 `rcm logs N` 은 `--follow` 가 없으면 `client.log(N, 0)` 을 한 번만 부른다. `client.py:2384-2392` 의 `log_follow` 는 데이터가 오는 동안 계속 읽는다 | 끝난 잡의 `rcm logs N` 은 4 MiB 까지만 찍고 종료 0 으로 끝난다. 조용한 잘림이고 PLAN 의 「fail-open 금지」에 걸린다. 클라이언트에서 고치고 `X-RCM-More` 는 그대로 둔다. 하류 로그가 4 MiB 를 넘는지는 E4 다 |
| F27 | `cli.py:195-196` 의 `_info` 는 stderr 로 찍는다. `cli.py:595-598` 은 `server: found … on this network` 줄을 프로세스마다 한 번 찍는다(`_FOUND_SAID`) | 찾기 줄은 이미 stderr 로 간다. 코드는 바꾸지 않고 문서 한 문장과 잠그는 행(RQ18)을 둔다 |
| F49 | (3판, 검토 R2-B-9) `client.log`(`client.py:2372-2374`)는 `int(headers.get("X-RCM-Next-Offset", offset))` 을 돌려준다. 머리글이 없으면 다음 offset 이 요청한 offset 과 같다. 기준 커밋의 서버는 그 머리글을 늘 보낸다(`server.py:7901`) | 「빈 읽기에서 멈춤」만으로는 머리글 없는 서버나 프록시 앞에서 같은 조각을 끝없이 찍는다. 다음 offset 이 앞으로 가지 않아도 멈춘다(§4.5, RQ65) |
| F50 | (3판, 검토 R2-B-1) 시험 도우미 `materialize()`(`tests/test_tree_cache_m11.py:180-185`)는 `worker._materialize(spec, job)` 을 두 인자로 부른다. spec 은 `SimpleNamespace(workspace, log_path)`, 잡은 tree 모드다. 기준 커밋에서 `_materialize(` 를 Python 원격 워커 밖에서 부르는 곳은 이것 하나다(`worker.py:644` 와 `tree_cache.py:399` 는 다른 클래스의 같은 이름 메서드) | 관찰자 인자를 필수로 두면 이 도우미를 쓰는 시험이 모두 `TypeError` 로 깨진다. `observer=None` 기본값을 두고 tree 갈래는 건드리지 않는다. 그 시험 파일은 고치지 않는다 |
| F52 | (3판, 검토 R2-B-10) Rust 시험 `rw17_worker_b_a_force_pushed_commit_and_a_failing_git_close_with_their_codes`(`worker.rs:7296`)는 `:7324` 에서 서버 로그가 `[rcm] git fetch failed (exit 128) — see the job log\n` 로 **시작한다**고 단언한다. 자격 시험 `rw17_worker_c_a_token_file_never_reaches_the_server`(`:7329`)와 `rw17_worker_c_a_credential_in_the_url_never_leaves_git`(`:7395`)는 워커가 보낸 모든 요청의 줄과 본문에서 비밀을 찾는다. `[rcm] fetching` 줄은 URL 이 아니라 저장소 이름을 싣는다(`git.rs:492`, `materialize.py:310`). Python 쪽 자격 시험(`tests/test_gitops_repo_token.py`)은 환경과 fetch 를 볼 뿐, 원격 워커가 서버로 보내는 로그는 보지 않는다 | 자재화 줄을 보내면 `:7324` 의 로그 첫 줄이 `[rcm] fetching …` 이 된다. PR4 가 그 단언을 「포함한다」로 고친다. 두 자격 시험은 새 전송에도 그대로 뜻이 있고, Python 에는 짝 시험이 없다 → RQ66 · RQ67 |
| F66 | (4판, 검토 R3-B-9) 자재화가 git 에서 실패하면 `gitops.py:232-234` 가 stderr 의 끝 `STDERR_TAIL_LINES`(= 20, `gitops.py:32`)줄을 `[git] …` 로 남기고, `materialize.py:329-330` 의 `MaterializeError(log=f"{e}\n{e.stderr}")` 가 stderr 전체를 다시 싣는다. 로컬 레인은 그 `e.log` 를 `[rcm] …` 로 서버 로그에 쓴다(`worker.py:757-758`). 그래서 오늘 로컬 레인의 서버 로그에는 같은 stderr 가 두 번 있다. `gitops.py:191` 은 `[git] credential file is not readable: <경로>` 를 남긴다. 원격 워커의 실패 길은 `e.log` 만 서버로 보낸다(`remote_worker.py:3990-3994`) | 자재화 줄을 보내면 원격 워커의 서버 로그도 로컬 레인과 같은 꼴이 된다. stderr 두 번과 워커의 경로도 같이 간다. 목표가 「어느 길에서나 같은 로그」이므로 중복을 빼지 않는다. 빼려면 로컬 레인(M3 계약)도 바꿔야 한다. 경로와 stderr 가 토큰이 있어야 읽는 잡 로그로 가는 것은 F25 가 이미 받아들인 규칙이다 |

### 포트(요청 7)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F28 | `runner.py:318-330` 이 만드는 잡 환경에는 `RCM_JOB_ID` … 가 있고 포트는 없다. `docs/configuration.md:2755-2769` 의 `concurrency_scope = "host"` 는 그룹을 "on the same physical computer" 에서 막는다 | 막는 길은 이미 설정으로 있다 |

### 클라이언트 하한(요청 8)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F29 | `clientwheel.py:33-35` 는 `MIN_CLIENT_VERSION = "0.2.0"` 이고 「와이어 계약이 깨질 때만 올린다」고 적었다. 결정 83 은 `PLAN.md:782` 다. `server.py:7037-7045` 의 실효 하한은 0.2.0, 취소의 0.2.7, 다시 시도의 0.10.0 가운데 가장 큰 값이다. 있는 시험은 `tests/test_server_client_version_log.py` 와 `tests/test_follow_cli.py` 다 | 하한을 올리면 결정 83 을 뒤집는다. 이 명세는 하한을 그대로 둔다 |
| F42 | `_client_row`(`cli.py:821-857`)에서 하한 밑이면 줄이 FAIL 이다(`cli.py:848-850`). 그 글은 `why = "older" if mine < theirs else f"below min client v{floor}"`(`cli.py:849`)로 정한다. 그래서 서버가 클라이언트보다 새로우면 FAIL 줄은 `older` 라고 말하고 `below min client v<F>` 는 서버 판이 클라이언트 판보다 높지 않을 때만 나온다. docstring 이 든 예가 그 경우다. 0.2.6 서버가 취소에 0.2.7 을 요구할 때다(`cli.py:826-828`). 하한 위에서는 `older`/`newer`/`different build` 가 warn 이다(`:851-857`) | 1판 RQ21 은 틀린 글을 단언했다. 2판의 RQ21 과 RQ47 은 코드가 말하는 대로 단언한다 |

### 같은 컴퓨터(요청 9)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F30 | `web/app.js:4977-5013` 의 `computerList` 는 이미 `host_key` 로 묶는다. 「내 작업」 패널과 부하 패널이 이 함수를 쓴다(`:5054`, `:5087`, `:5123`, `:6200`) | 아래 F31 |
| F31 | 머신 절은 묶지 않는다. `web/app.js:1554-1590` 의 `machineRows` 는 `/api/machines` 항목마다 한 줄을 만든다. `:7312-7350` 의 `renderMachines` 머리 글은 `tr("machines.count", {n: count})` 이고 `count = rows.length` 다(`:7321`, `:7329`). `i18n.js:751` 은 `"<n> machines"`, `i18n.js:2496` 은 `"머신 <n>대"` 다. `/api/machines` 항목은 `host_key` 를 싣는다(`capabilities.py:1339`) | 그 절을 고치고 웹만 고친다 |
| F67 | (4판, 검토 R3-A-4) 원격 워커가 올바른 `host_key` 를 보내지 않으면 서버가 `cap.host_key_from(None, worker)` 로 정한다(`capabilities.py:289-291`). 그 값은 `worker:<워커 이름>` 이다(`core/capability.py:631-639`). `/api/machines` 의 `host_key` 는 보고도 행도 없을 때만 null 이다(`capabilities.py:1326`) | 「`host_key` 없는 워커」는 실제로는 `worker:<이름>` 을 받아 혼자 센다. null 길은 node 시험 RQ35 만 본다. RQ24 · RQ62 의 준비 글을 고쳤다 |

### 오너의 Windows 기기(linux 풀)의 rcm-ci(요청 10, M16 뼈대용)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F32 | `scripts/ci/rcm-ci.sh:41-42` 의 인터프리터 기본값은 `/opt/homebrew/bin/python3.11` / `python3.14` 이고 환경 변수 `RCM_CI_PYTHON`, `RCM_CI_SMOKE_PYTHON` 이 그 값을 덮는다. `:108` 의 `token()` 은 레포 주인의 계정으로 `gh auth token` 을 불러 GitHub 토큰을 읽는다. `:114` 에서 토큰이 없으면 그렇다고 찍고 0 을 돌려준다. 아무것도 올리지 않는다 | §4.9 의 뼈대 2·3번 |
| F33 | `CONTRIBUTING.md:166-168`: 「The required check is `rcm/ci`, the Mac's, and only the Mac's job may post it.」 | 요청 10 은 문서에 적힌 규칙을 뒤집는다. 그래서 명세를 따로 둔다 |
| F34 | 감시기는 이미 놓친 결과를 중계한다. `skills/rcm-ci-connect/templates/rcm_ci_watch.py:74` 는 `HOOK_GRACE_SECONDS = 120` 이고 `:1054-1073` 은 끝났는데 상태가 아직 pending 인 잡에 `cc.terminal_status(...)` 를 올린다. 성공이면 `rcm_ci_config.py:310-311` 이 `passed · #N` 꼴의 설명을 쓴다. `tools/ci_plan.py:26-29` 는 이런 설명이 「무엇을 돌렸는지 말하지 않으므로 초록으로 치지 않는다」고 적었다. `:99-108` 은 `FULL_RUN_RE` 와 `SKIPPED_RUN_RE` 다 | 그 기기에서 온 결과를 중계한 초록은 안전하다. 건너뛰기의 조상이 되지 않기 때문이다. 대신 「이미 검사한 파일」 기록이 이어지지 않는다 |
| F35 | `.rcm/ci.toml:9-13` 은 프리셋 `rcm-ci` 와 그 `creators`(그 계정이 올린 `rcm/ci` 만 센다)를 적는다. `examples/preset/linux-checks.toml` 은 풀이 `linux` 이고 `requires` 에 `cargo` 가 있다. 열린 PR #353(Linux 에서 mutcheck)은 머지되지 않았다 | M16 은 #353 과 그 기기가 켜져 있는지에 기댄다 |

### 릴리스(요청 11)

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F36 | 판 숫자는 세 곳에 있다. `__init__.py:7` 의 `__version__ = "1.0.0"`, `rust/rcmw/Cargo.toml:5`, `rust/Cargo.lock` 의 rcmw 항목이다(`CONTRIBUTING.md:252-256`, `tests/test_rcmw_version_lock_m5u.py`). 설치 표식은 `@RCM_VERSION@` 이다(`CONTRIBUTING.md:273-277`, `tests/test_docs_m8_install_version.py`). DB 는 `store.py:102` 의 `DB_VERSION = 27` 이고 `__init__.py:8` 은 `SCHEMA_VERSION = 1`, `remote_worker.py:134` 는 `WORKER_PROTOCOL = 2` 다 | §4.10 의 판 올림 |

### 문서 · 예시 · 시험 장치

| # | 사실 | 설계에 미치는 것 |
|---|---|---|
| F45 | 한국어 거울에 대한 규칙이 있다. `docs/documentation.md:21-23` 은 「English is canonical. Korean exists for `README.ko.md`, `docs/usage.ko.md` and `docs/commands.ko.md` only, and they are updated **in the same pull request** as their English original」이라고 적었다. `.claude/skills/docs/SKILL.md:16-17` 과 `:23-24` 도 같다. 거울 둘(`docs/commands.ko.md`, `docs/usage.ko.md`)은 있다. `README.md:228` / `README.ko.md:228` 에 `rcm jobs --mine` 행이 있고 `docs/commands.md:21` / `docs/commands.ko.md:20` 에 `rcm jobs` 행이 있다 | `docs/commands.md`, `docs/usage.md`, `README.md` 를 고치는 PR 은 같은 PR 에서 거울도 고친다(§5). 문서 시험이 거울을 확인한다(RQ20, RQ39~RQ41) |
| F46 | `examples/server.toml:210-214`(`gate` 의 `scope`, `choice` 입력)와 `:230-234`(`qa-smoke` 의 `device`, `pattern` 과 `default = "default"` 가 있는 `string` 입력)가 예시 `[[presets.inputs]]` 다. `:174-175` 는 입력 키 설명 줄 「`# Input keys: name · type = "choice" \| "string" \| "int" \| "bool" · choices (choice) · pattern (string)` / `#   · default · description.`」이다. `tests/test_examples.py:149-156` 은 그 파일을 `load_server_config` 로 읽는다. `tests/test_examples.py` 는 `tests/doc_readers.txt` 에 적혀 있다 | PR1 이 예시에 `max_length` 줄과 설명 줄의 키를 더하고 `tests/test_examples.py` 에 단언 하나를 더한다(RQ38). 같은 바이트를 템플릿에도 쓴다(F56) |
| F55 | (3판, 검토 R2-B-4) pytest 로 닿는 장치가 이미 있다. 브라우저: `tests/test_web_browser.py` 는 Chrome 으로 390 px 를 재고(`:1451` 등 `scrollWidth <= 390`) 워커 프로토콜로 원격 워커를 등록한다(`:777-800`). Rust e2e: `tests/test_e2e_tree_cache_rust_m11.py:30` 은 `rust_tool.AVAILABLE` 이 거짓이면 건너뛰고, rcm-ci 는 `RCM_REQUIRE_RUST=1`(`scripts/ci/rcm-ci.sh:57`)이라 cargo 가 없으면 건너뛰지 않고 실패한다. node 결과를 행마다 확인하는 pytest 의 예가 `tests/test_here_route_m12.py:339-370` 이다(`tools/scenario_trace.py` 는 `test_*.py` 만 읽는다). 웹의 다시 점검 버튼은 admin 이고 점검이 있는 머신 줄에만 있다(`web/app.js:1551` 주석) | `(live)` 행마다 같은 장치를 pytest 로 잠그는 짝 행을 둔다(§7). node · cargo 행은 `tests/test_here_route_m12.py:339-370` 처럼 pytest 하나가 행 태그로 확인한다 |
| F56 | (4판, 검토 R3-A-1) `tests/test_packaging.py:57-63` 의 `test_template_matches_the_example_byte_for_byte` 는 `TEMPLATES = ("server.toml", "client.toml", "worker.toml")`(`:25`)마다 `src/remote_ci_monitor/templates/<이름>` 이 `examples/<이름>` 과 바이트까지 같은지 본다(「fix both together」). `:66-70` 의 `test_template_is_reachable_as_a_package_resource` 도 같은 바이트를 본다. 기준 커밋에서 두 `server.toml` 은 같다(`cmp`) | PR1 이 `examples/server.toml` 만 고치면 `test_template_matches_the_example_byte_for_byte[server.toml]` 이 빨개진다. PR1 은 `src/remote_ci_monitor/templates/server.toml` 을 같은 바이트로 고친다(§5, RQ38) |
| F68 | (4판, 검토 R3-A 「unknown」 · R3-B-4) Rust 워커 판으로 e2e 를 돌리는 길은 `RCM_TEST_WORKER_IMPL=rust`(`tests/conftest.py:939`)다. 그때 `RUST_REPLACED`(`:960`)와 `tests/rust_pending.txt` 의 시험은 빠진다(`:1196-1212`). 이 값을 두는 스크립트는 없다(`git grep -l RCM_TEST_WORKER_IMPL` → `docs/m5u-workplan.md` 와 `tests/` 셋뿐). 그래서 `rcm/ci` 는 이 판을 돌리지 않는다. Rust 워커는 claim 을 자기 JSON 읽개로 읽는다(`rust/rcmw/src/worker.rs:30` 의 `use crate::outbox::json`). 그 읽개는 `😀` 같은 대리 값 짝을 한 글자로 푼다(`rust/rcmw/src/outbox.rs:412-432`). 단위 시험 `rw3_json_reads_what_python_reads`(`outbox.rs:1000`)가 😀 하나를 본다 | 새 e2e 행(RQ58 · RQ64 · RQ66)은 서버가 받은 것으로 단언하면 Rust 판에서도 그대로 돈다. 그래서 `RUST_REPLACED` 나 `rust_pending.txt` 에 줄을 더하지 않는다. 파이썬 워커의 내부를 들여다보는 시험이 생기면 그때 `RUST_REPLACED` 에 Rust 짝(RQ59 · RQ67)과 함께 적는다. 대리 값 짝은 단위 시험이 있지만 claim 을 거쳐 환경 변수까지 가는 길은 RQ58 · RQ59 가 처음 본다 |

## 4. 설계

4.8 은 쓰지 않는다. 2판에서 4.6 에 합쳤다. 4.9~4.11 을 가리키는 곳이 많아서 번호는 당기지 않았다.

### 4.1 긴 입력(결정 727 · 728 · 729 · 730 · 747, Q1 · Q13 · Q15)

`[[presets.inputs]]` 에 설정 키 `max_length` 를 더한다. 값은 `1 ≤ n ≤ 4096` 인 정수이고 `type = "string"` 인 입력에만 둔다. choice 입력의 값은 `choices` 에서 오고 bool 과 int 는 길이를 검사하지 않기 때문이다(F2). 오류는 ConfigError 이고 프리셋과 입력의 이름을 담는다.

- 정수가 아니거나 bool 이면 `max_length must be an integer` 다.
- 범위 밖이면 `max_length must be between 1 and 4096` 이다.
- string 이 아닌 입력에 두면 `'max_length' is only valid for type 'string'` 이다.
- `default` 가 `max_length` 보다 길면 거절한다.

입력 길이 합은 `max_length` 를 하나라도 선언한 프리셋에서만 본다(2판, 검토 F-3). 그 프리셋의 입력마다 아래 값을 더한다.

- 선언한 string 입력은 그 `max_length` 다.
- 선언하지 않은 string 입력은 256 이다. 이름이 `LONG_INPUTS` 에 있으면 65536 이다.
- choice 입력은 가장 긴 선택지의 길이다.
- bool 과 int 는 0 이다.

합이 4096 을 넘으면 아래 오류다.

```
preset '<p>': its inputs may add up to <n> characters, more than 4096 (an input without max_length counts 256, listing_json 65536)
```

선언을 둔 프리셋에 선언 없는 `listing_json` 입력이 있으면 그 프리셋은 늘 거절된다. 그 입력 하나가 65536 으로 세어지기 때문이다. 이렇게 거절하는 것은 의도한 일이다. `listing_json` 하나가 이미 본문 한도 64 KiB 를 채울 수 있어서 다른 긴 입력과 같은 프리셋에 둘 수 없다. 오류 글이 `listing_json 65536` 을 말하므로 까닭이 보인다. `listing_json` 에 `max_length` 를 선언하면 그 값이 상한이고 합에도 그 값이 든다. RQ33 이 이 경우를 본다.

까닭은 F8 이다. 길이 검사가 있는 입력의 최악은 값만 48 KiB 다(4096 × 12 B). 이 합은 본문이 64 KiB 에 닿지 않는다는 보장이 아니다. int 입력(F57)과 본문의 나머지는 세지 않기 때문이다. 닿으면 오늘처럼 413 이고 `rcm run` 은 종료 2 다. RQ46 이 길이 검사가 있는 입력의 최악 본문을 잰다. 선언이 없는 프리셋은 검사하지 않으므로 기존 설정이 새로 거절되지 않는다. 버린 안은 둘이다. 1판처럼 선언만 세면 4096 에 선언 없는 입력 다섯이 더해져 64 KiB 를 넘는다(검토 F-3). 모든 프리셋을 검사하면 짧은 입력이 많은 기존 설정을 거절한다.

`duration_key_inputs` 가 `max_length` 가 256 보다 큰 입력을 가리키면 ConfigError 다(결정 730). 요청에 없는 새 거절이라 오너에게 묻는다(Q13). 소요 시간 키는 그 값을 그대로 이어 붙인다(`core/inputs.py:89-95` 의 `duration_key`). 값이 길면 값마다 버킷이 하나씩 생겨 추정이 쌓이지 않는다. 버린 안은 둘이다. 허락하고 그대로 쓰면 버킷이 흩어진다. 256 으로 잘라 쓰면 다른 값이 한 버킷에 조용히 섞인다.

상수 `MAX_DECLARED_INPUT_LENGTH = 4096` 을 `core/model.py` 에 둔다. 기준 커밋에서 이 이름을 grep 하면 0건이다.

검사는 `core/inputs.py` 의 `_coerce` 에서 한다. `spec.max_length` 가 있으면 그 값이 `limit` 이고 없으면 지금의 규칙(F2)을 쓴다. 메시지 꼴은 그대로다.

`/api/status` 의 `presets[].inputs[].max_length` 는 실효 상한이다. 선언했으면 그 값이고 `listing_json` 이면 65536, 그 밖의 string 과 choice 는 256 이다. 길이를 검사하지 않는 bool 과 int 는 null 이다(F2). 모르는 것은 숫자로 쓰지 않는다(검토 R2-B-11). 더하기만 하는 키라서 `schema_version` 은 1 이다.

클라이언트의 `preset_from_json` 은 `max_length` 가 양의 정수일 때만 읽고 null 이거나 없으면 오늘의 규칙(F2)을 쓴다. 옛 서버의 문서에는 키가 없으므로 상한은 256 이다. 그래서 긴 값은 보내기 전에 종료 2 로 거절된다(fail-closed).

`rcm presets` 의 평문 출력은 그대로다(RQ14). `--json` 은 서버의 배열을 그대로 찍으므로 새 키가 따라 나온다.

요청 본문 한도는 64 KiB 그대로다. 본문이 그보다 크면 지금의 413 `JSON body larger than 65536 bytes` 가 온다. `rcm run` 은 413 을 거절로 세어 종료 2 로 끝나고(`cli.py:1379`, F54) 잡은 생기지 않는다. 선언이 있는 프리셋에서 길이 검사가 있는 입력만으로는 48 KiB 를 넘지 않는다(RQ46 이 잰다). int 입력이 많거나 선언이 없는 프리셋은 오늘처럼 한도에 닿을 수 있다(RQ4 c).

예시도 고친다. `examples/server.toml` 의 `qa-smoke` 입력 `device` 에 `max_length = 64` 와 주석 `# string inputs only: 1–4096 characters (default 256)` 를 단다. 그 기본값 `"default"` 는 7자라서 상한 안에 든다. 입력 키 설명 줄(`:174-175`)에는 `max_length (string, 1–4096; default 256)` 를 더한다. 같은 바이트를 `src/remote_ci_monitor/templates/server.toml` 에도 쓴다. `tests/test_packaging.py::test_template_matches_the_example_byte_for_byte[server.toml]` 이 두 파일이 바이트까지 같기를 요구하기 때문이다(F56). 확인은 RQ38 이다.

`docs/configuration.md` 는 이 키와 합 규칙(`listing_json` 은 65536 으로 센다), 되돌리기 주의, 긴 입력의 `pattern` 주의를 적는다. 되돌리기 주의는 서버를 1.0.0 으로 되돌리기 전에 `max_length` 줄을 지우라는 것이다. 1.0.0 은 모르는 키를 거절하기 때문이다(F4). `pattern` 주의는 긴 입력에 되짚기가 적은 단순한 패턴을 쓰라는 것이다. `pattern` 은 서버에서 값 전체에 돌기 때문이다(F59). 알림 절의 `RCM_INPUTS` 설명도 고친다(아래 알림 훅 문단). 이 문서 글은 RQ49 가 확인한다.

Q1 에서 버린 안은 셋이다. (b) `chunks` 를 `LONG_INPUTS` 에 더하면 rcm 코드에 하류의 입력 이름이 들어간다. (c) `-f name=@file` 은 `@` 로 시작하는 모든 `-f` 값의 뜻을 바꾼다. 셸에서는 이미 `-f chunks="$(cat f)"` 로 같은 일을 한다. (d) `MAX_JSON_BODY` 를 올리면 기능 하나 때문에 서버 전체의 DoS 한도가 바뀐다.

합류(RQ5)는 고칠 것이 없다. `core/queue.py:114-117` 의 `join_key` 가 이미 입력 전체를 덮는다.

**알림 훅의 입력(결정 747, Q15).** 검토 R2-B-3 이 찾은 일이다. `core/notify.py` 에 상수 `INPUTS_ENV_LIMIT = 64 * 1024` 를 둔다. 기준 커밋에서 이 이름을 grep 하면 0건이다. 먼저 `text = json.dumps(inputs, sort_keys=True)` 를 만든다. 오늘과 같은 ASCII 바이트다. `text` 의 UTF-8 길이가 `INPUTS_ENV_LIMIT` 이하면 `RCM_INPUTS` 는 `sanitize_text(text, INPUTS_ENV_LIMIT)` 이고 넘으면 빈 문자열이다. 글자 정리는 오늘처럼 하고 자르기만 하지 않는다. 이 값에서 정리가 바꾸는 글자는 DEL(0x7F) 하나다(F58). 그래서 4096 바이트 이하의 값은 오늘과 바이트까지 같다. DEL 이 든 입력은 오늘처럼 DEL 이 빠진 JSON 을 받는다. URL 규칙의 본문(`job.inputs`)은 오늘처럼 통째다.

`docs/configuration.md:1373` 의 `RCM_INPUTS` (JSON) 곁에는 두 가지를 적는다. 64 KiB 를 넘으면 빈 값이 온다는 것과, 통째 값은 URL 본문과 `GET /jobs/N` 에 있다는 것이다. 값 안의 DEL 은 오늘처럼 빠진다는 것도 적는다. 64 KiB 는 요청 본문 한도(F8)와 같은 값이다. 선언이 있는 프리셋의 최악(48 KiB, F8)은 통째로 실린다. 그 값은 Linux 의 환경 문자열 하나의 상한 128 KiB 안이다(F9, 커널 상수이고 재지 않았다).

버린 안은 셋이다. (b) 오늘처럼 4096 바이트에서 자르면 깨진 JSON 을 값으로 준다. (c) 새 변수 `RCM_INPUTS_TRUNCATED` 를 두면 훅 계약에 변수가 하나 는다. 빈 값으로도 「없다」를 말할 수 있다. (d) DEL 을 `\u007f` 로 이스케이프해 값을 그대로 싣는 안은 그 글자가 있을 때 4096 바이트 이하의 값이 오늘과 바이트가 달라진다. 그래서 버렸다. 시험은 RQ57 이다.

### 4.2 세션 이름표 · 취소 보호 · 전체 ref(결정 731 · 732 · 733, Q2 · Q3 · Q4)

세션 이름표 `L` 은 프로세스의 `os.environ.get("RCM_LABEL")` 값이고 받은 그대로 쓴다(RQ51). `--by` 가 없을 때 `rcm run` 이 `requester_label` 로 보내는 값이 이것이다(`config.py:2361-2362`, `cli.py:1138`). 비었거나 없으면 설정하지 않은 것이다(`config.py:2361` 의 참거짓 판정과 같다, RQ52). client.toml 의 `label` 과 `user@host` 는 머신마다의 값이라서 쓰지 않는다. 1판은 앞뒤 공백을 뗀다고 적었다. 그러면 공백이 붙은 `RCM_LABEL` 은 자기 잡과 끝내 맞지 않으므로 2판에서 고쳤다.

세션 기록은 2판에서 더했다(검토 F-7, F40). `_keep_submission`(`cli.py:401-450`)이 `submissions.remember` 에 `session_label=L` 을 넘기고 `remember` 는 그 값을 항목에 적는다. `L` 이 없으면 키를 두지 않는다. 항목은 잡을 만든 제출(`cancel_job`)에도 합류한 제출(`leave_submission`)에도 남는다. `--by` 를 주었든 아니든 남는다. 새 도우미 `submissions.session_job_ids(server, token_fingerprint, session_label) -> set[int]` 는 이 서버의 항목 가운데 그 지문과 그 `session_label` 을 가진 항목의 잡 id 를 돌려준다. 기준 커밋에서 `session_label` 과 `session_job_ids` 를 grep 하면 0건이다.

`L` 이 설정돼 있고 아래 둘 가운데 하나를 만족하면 그 잡은 세션의 잡이다.

- (a) `requester.label == L` 이거나 `joiners[].label` 가운데 하나가 `L` 이다.
- (b) 잡의 `id` 나 `chain_id` 가 `session_job_ids(server, 내 지문, L)` 안에 있다.

원칙은 최소 놀람이다. 세션이 직접 낸 잡은 그 세션의 것이다(검토 F-7). `RCM_LABEL=a` 에서 `rcm run --by X` 로 낸 잡은 다른 모든 사람에게 `X` 라는 이름표로 보인다. 이것이 오늘 `--by` 의 뜻이고 그대로 둔다. 그 잡은 (b) 를 거쳐 세션 `a` 의 잡으로 남는다. 같은 토큰으로 합류한 잡은 합류자 행이 없지만(F40) (b) 를 거쳐 세션의 잡이 된다.

`--by` 에 대해 버린 안은 셋이다.

- (i) `--by` 이름표를 세션 이름표로 치는 안: `rcm jobs --mine` 과 `rcm cancel` 은 나중에 돌기 때문에 앞선 명령이 어떤 `--by` 를 썼는지 알 수 없다.
- (ii) `RCM_LABEL` 이 있으면 `--by` 를 거절하는 안: 남을 위해 잡에 이름표를 다는 지금의 쓰임이 깨진다.
- (iii) 1판대로 두고 문서에만 적는 안: 세션이 낸 잡이 `--mine` 에서 사라진다. 그 잡의 취소는 「이 세션의 것이 아니다」라고 탓하는 문구로 거절된다.

한계도 있다. 문서와 §9 에 적는다. (b) 는 제출한 머신과 사용자 계정에만 있다. 상태 파일에 있기 때문이다. 1.0.1 전에 낸 잡과 상태 파일을 쓰지 못한 잡(`cli.py:445-450` 의 경고)은 (a) 로 돌아간다. 비밀을 써서 지운 항목(`forget`)과 끝난 잡이 200개를 넘어 지운 항목은 남지 않는다. (b) 로 세션의 잡이 된 잡에서 기록이 사라지면(나가서 `forget` 됨, 상한으로 지워짐) 그 잡은 (a) 로만 본다(RQ55). 재시도 사슬의 뒤 시도는 `chain_id` 로 (b) 에 든다(RQ53). 취소가 성공하면 쓴 항목을 지우므로(`cli.py:2074-2075`) `--by` 로 낸 잡이나 같은 토큰으로 합류한 잡을 같은 세션이 두 번 취소하면 둘째는 「기록이 없다」로 거절된다. 첫 취소로 잡은 이미 `cancelling` 이므로 둘째는 보통 필요 없다. 그래도 다시 보내려면 `--any-requester` 를 준다. 문서에 적고 RQ43 이 잠근다.

이 결정은 M5h 가 「안 만드는 것」에 둔 「`--mine` 을 세션 단위로」(`docs/m5h-workplan.md:350`)를 뒤집는다. M5h 의 답은 세션마다 토큰을 만들거나 `--ref` 로 거르라는 것이었다(§13-3, `:436-438`). 요청 3 의 하류는 한 Mac 의 세션이 토큰 하나를 함께 쓰고 세션마다 `RCM_LABEL` 을 둘 수 있다. 그래서 이름표가 세션을 가르는 신원이 된다. `RCM_LABEL` 이 없으면 `--mine` 은 M5h 의 뜻 그대로다. `--ref` 도 그대로다. PR2 가 `cli.py:3170-3171` 주석에 이 뜻을 더한다.

`L` 이 있으면 `rcm jobs --mine` 은 두 조건을 다 만족하는 줄만 남긴다. 지금처럼 토큰이 맞아야 하고(`cli.py:3160-3166`) 그 잡이 세션의 잡이어야 한다. `L` 이 없으면 지금과 정확히 같은 줄을 남긴다. `--json` 도 같게 거른다. 새 플래그는 없다.

`L` 이 있고 `--any-requester` 도 `--cancel-token` 도 `--submission-id` 도 없으면 `rcm cancel N` 은 다른 무엇보다 먼저 `GET /api/jobs/N?tail=0` 을 한다.

- 세션의 잡이면 이어 간다. 비밀은 아래 「세션의 비밀 고르기」로 찾고 없으면 지금처럼 `_chain_root` 를 부른 뒤 POST 를 보낸다.
- 세션의 잡이 아니면 취소 요청을 보내지 않는다. stderr 에 아래 글을 찍고 종료 2 로 끝낸다.
- `GET` 이 404 로 답하면 지금처럼 보낸다. 서버의 404 가 지금의 답이기 때문이다.
- `GET` 이 실패하면 먼저 `_pair_client_fail(e, after_send=False)` 판정을 지난다(F60, F74). 주인 확인 GET 은 취소를 보내기 전이므로 「보내기 전」을 값으로 적는다. `rcm run` 의 제출(`cli.py:1222`, `:1433`)과 같은 꼴이다. 짝지은 클라이언트의 J2 는 종료 2 이고 stderr 는 짝짓기 문장(`nothing was sent`)이다. 이때 아래 「could not check who owns」 글은 찍지 않는다(RQ37 f).
- 그 밖에 404 가 아닌 4xx(401, 403 등)로 답하면 취소를 보내지 않고 종료 2 로 끝낸다. POST 가 같은 상태에 2 를 돌려주는 것(`cli.py:2073`)과 같다. 분명한 거절이기 때문이다.
- 닿지 않거나(상태 없음) 5xx 로 답하면 취소를 보내지 않고 종료 3(`EXIT_UNKNOWN`, `core/model.py:69`)으로 끝낸다. 주인을 모르는 경우다. 모르는 것은 성공이 아니다. 3 은 `docs/commands.md:73` 의 「unknown」이다.
- 두 실패 길 모두 stderr 에 `cancel: could not check who owns job #N (<상태 또는 이유>) — nothing was sent` 꼴의 글을 쓴다.

```
cancel: job #N is not this session's (RCM_LABEL=<L>; submitted by <requester label>) and this machine has no record that this session submitted or joined it — pass --any-requester to cancel it anyway
```

**비밀을 직접 준 취소.** `--cancel-token` 이나 `--submission-id` 를 주면 보호를 거치지 않는다(검토 R2-B-6 d). 호출하는 쪽이 특정 제출의 비밀을 이름으로 댔고 서버가 그 비밀을 검사하기 때문이다. 요청은 오늘과 같은 `POST` 하나다. RQ10 의 (2) · (3) 과 같은 목록이다(RQ54). 이 보호의 목적은 번호만 주는 실수를 막는 것이다.

**세션의 비밀 고르기.** 검토 R2-B-2 가 찾은 일이다(F51). `submissions.find` 와 `_find` 에 키워드 인자 `session_label: str | None = None` 을 더한다. `cmd_cancel` 은 잡으로 찾을 때와 사슬 뿌리로 찾을 때 둘 다 `L` 을 넘긴다. `session_label` 이 None 이면 지금과 똑같이 마지막 항목을 고른다. 값이 있고 `submission_id` 가 없으면 같은 서버 · 잡 · 지문의 항목 가운데 아래 차례로 고른다.

1. `session_label` 이 같은 마지막 항목.
2. 없으면 `session_label` 키가 없는 마지막 항목. 1.0.1 전에 쓴 항목이다.
3. 그것도 없으면 없음. 지금의 「항목 없음」 길을 따른다. `_chain_root` 를 부른 뒤 비밀 없이 POST 를 보내고 서버의 이름 규칙이 정한다.

다른 세션의 이름표가 붙은 항목은 고르지 않는다. `submission_id` 를 주면 지금처럼 그 항목이다. 그래서 세션 A 의 잡에 같은 토큰의 B 가 나중에 합류했어도 A 의 취소는 A 의 `cancel_job` 비밀을 싣고 잡을 취소한다(RQ50). B 의 취소는 B 의 `leave_submission` 비밀로 B 만 뺀다(RQ48). 1.0.0 이 쓴 항목만 있는 세션은 그 항목을 쓴다(RQ56). `submissions.py` 의 모듈 docstring 에 있는 「나가기로 끝나 아무 일도 없다」 문장은 `L` 이 없을 때의 일로 고친다.

새 플래그 `rcm cancel --any-requester` 는 이 보호를 건너뛴다. `L` 이 없으면 새 요청이 생기지 않고 동작은 바이트까지 지금과 같다. F16 의 요청 목록도 같다(RQ10). admin 토큰에도 같은 규칙을 적용한다.

**레포 안의 호출자.** `rcm cancel` 을 부르는 레포의 템플릿은 둘이다(F61). 감시기 `skills/rcm-ci-connect/templates/rcm_ci_watch.py` 와 릴리스 드라이버 `skills/rcm-release-driver/templates/release_driver.sh` 다. 둘 다 자기가 낸 잡을 취소한다. 그런데 그 환경에 `RCM_LABEL` 이 있어도 세션 기록이 없을 수 있다(재시작, 상태 파일 정리, 다른 세션에서 `--abort`). PR2 가 둘을 고친다. 공통 규칙은 셋이다.

- `--any-requester` 를 붙여 부른다.
- 옛 rcm(1.0.0)은 그 플래그를 모른다. 종료가 2 이고 stderr 에 `unrecognized arguments: --any-requester` 가 있으면 플래그 없이 한 번 더 부르고 그 결과를 쓴다. 옛 rcm 에는 보호가 없으므로 뜻은 같다.
- 종료 코드를 본다. 0 이 아니거나 답이 없으면 성공이라고 남기지 않는다.

**감시기(`rcm_ci_watch.py`).**

- `cancel` 의 꼴은 `cancel(job_id, why) -> bool` 이다. 취소가 받아들여졌으면 참을, 아니면 거짓을 돌려준다. 받아들여졌다는 것은 종료가 0 이라는 뜻이고 잡이 취소됐거나 합류에서 나간 경우다. `--dry-run` 은 오늘처럼 찍고 참을 돌려준다.
- 줄은 이렇게 남긴다. 종료가 0 이고 `left` 가 참이면 오늘 그대로 `left join of #N (job keeps running) <why>` 다. 그 밖에 종료가 0 이면 오늘 그대로 `cancel #N <why>` 다. 종료가 0 이 아니면 `cancel #N failed (exit <code>) <why>` 다. `rcm()` 이 None 이면(시한 · 실행 못 함, F70) `cancel #N failed (no answer from rcm) <why>` 다. 그 앞에는 `rcm()` 이 이미 `rcm cancel timeout after …` 이나 `rcm cancel could not start: …` 를 남긴다.
- 부르는 세 곳은 성공했을 때만 「끝났다」고 적는다(검토 R4-B-2).
  - taken-over(`:1045-1049`): 잡이 끝나지 않았는데 `cancel` 이 거짓이면 `word` 를 적지 않고 돌아간다. 다음 바퀴가 잡을 다시 읽고 다시 취소한다. 잡이 그사이 끝났으면 취소하지 않고 `word = "taken-over"` 를 적는다.
  - `cancel_gone`(`:1142-1149`): `gone_at` 을 판정 뒤로 옮긴다. 취소할 잡이 아니면(큐에 없음 · 감시 혼자 낸 잡이 아님) 오늘처럼 `gone_at` 을 적는다(한 번만 판정). 취소할 잡이면 `cancel` 이 참일 때만 `gone_at` 과 `word = "gone"` 을 적는다. 거짓이면 둘 다 적지 않고 다음 바퀴가 다시 판정한다. 그사이 잡이 돌기 시작했으면 오늘 규칙대로 도는 잡은 두고 `gone_at` 을 적는다.
  - unavailable(`:1093-1097`): `error` 를 먼저 올리는 차례와 `word = "unavailable"` 은 그대로다. `cancel` 이 거짓이면 항목에 `cancel_retry = <why>` 를 적는다. `follow` 는 맨 앞에서(`:1028` 의 낱말 거르기보다 먼저) 이 키를 본다. 잡을 읽지 못하면 다음 바퀴로 넘긴다. 잡이 끝났으면 키를 지운다. 끝나지 않았으면 다시 취소하고 참이면 키를 지운다. 어느 경우든 그 바퀴에는 나머지 따라가기를 하지 않는다.
- 409(읽은 뒤 취소 전에 잡이 끝남)는 실패 줄 하나를 남긴다. 다음 바퀴가 끝난 잡을 보고 멈춘다.
- 영영 거절되는 취소(예: 다른 토큰)는 잡이 끝나거나 항목이 `KEEP_SECONDS`(14일, `:76`) 뒤 지워질 때까지 바퀴마다 실패 줄 하나를 남긴다(§9).
- `tests/test_ci_connect_watch.py` 의 argv 단언 다섯(`:311`, `:330`, `:671`, `:1058`, `:1139`)을 새 argv 로 고치고 RQ68 · RQ72 를 더한다.
- `skills/rcm-ci-connect/SKILL.md` 의 취소 문단(`:100-104`)에 한 문장을 더한다. 실패한 취소는 `cancel #N failed (…)` 로 남고 다음 바퀴에 다시 한다는 문장이다.
- 버린 안은 넷이다.
  - (i) unavailable 에서 취소를 먼저 하고 `error` 를 나중에 올리는 안: 알림 훅이 올리는 끝 상태와 감시기의 `error` 가운데 무엇이 맨 위에 남는지가 바뀐다.
  - (ii) 세 곳 모두 `cancel_retry` 하나로 다시 하는 안: `cancel_gone` 이 일부러 두는 도는 잡(`:1125-1131` 의 docstring)까지 취소하게 된다.
  - (iii) 4판처럼 줄만 남기는 안: 큐의 잡이 남고 아무도 다시 하지 않는다(검토 R4-B-2).
  - (iv) 감시기 환경에서 `RCM_LABEL` 을 빼는 안: 4판에서 이미 버렸다.

**릴리스 드라이버(`release_driver.sh`, 검토 R4-A-1).**

- 새 셸 함수 `rcm_cancel <job_id>` 를 `rcm_submit` · `rcm_wait` 곁에 둔다. 이 함수는 `${RCM} cancel "$1" --any-requester` 의 stderr 를 받는다. 종료 코드는 `set -e`(`:19`) 아래에서 `|| rc=$?` 꼴로 잡는다. stderr 검사는 파이프의 `grep -q` 가 아니라 `<<<` 로 한다(`tests/test_shell_pipefail.py` 의 규칙).
- 옛 rcm 이면 위 공통 규칙대로 플래그 없이 다시 부른다.
- 종료가 0 이면 0 을 돌려준다. stderr 에 `job already finished` 가 있어도 0 이다(409, F69). 「그 잡이 돌지 않는다」는 목적은 이미 이뤄졌기 때문이다. 그 밖이면 stderr 에 `cancel #<N> failed (exit <code>): <rcm 의 stderr 마지막 줄>` 한 줄을 쓰고 그 종료 코드를 돌려준다.
- `fail_red`(`:215`): `rcm_cancel` 이 0 이면 오늘처럼 `cancelled qa job #N` 을 남긴다. 아니면 `could not cancel qa job #N — cancel it by hand: rcm cancel N --any-requester` 를 남긴다. `fail_red` 는 오늘처럼 종료 1 이다.
- `do_abort`(`:403-409`): PR 닫기(`:405`)는 그대로다. gate 잡과 qa 잡을 둘 다 `rcm_cancel` 로 시도한다. gate 잡은 `${GATE_JID:-<캐시의 gate_job>}` 한 값을 보고 그 값을 취소한다. 오늘 `:406` 은 그 값을 보고 캐시 값을 취소한다. 하나라도 실패하면 캐시를 지우지 않고 `aborted` 를 찍지 않는다. 그리고 `die "could not cancel <gate #N / qa #M> — cache kept (<STATE_FILE>); run --abort again, or rcm cancel <N> --any-requester" 3` 으로 끝낸다. 종료 3 은 드라이버의 「결과 모름」이다(`release_driver.sh:18`). 릴리스 화면은 이를 「빌드 머신에서 맞춘다」로 읽는다(`web/app.js:3455`). 1(「그 단계에서 실패 — main 은 그대로」)로 하면 아직 도는 잡을 숨긴다(5판 마지막 라운드). 캐시가 남으므로 `--abort` 를 다시 돌리면 같은 잡을 다시 시도한다. 이미 닫힌 PR 은 건너뛴다(`:405` 는 OPEN 일 때만 닫는다).
- 셀프테스트의 함수 목록(`:453`)에 `rcm_cancel` 을 더한다.
- `skills/rcm-release-driver/SKILL.md:95` 의 `--abort` 문장에 두 가지를 더한다. 끝난 잡은 취소된 것으로 친다는 것과 취소하지 못하면 캐시를 남기고 그 잡을 말하며 종료 3(결과 모름) 이라는 것이다. 릴리스 화면은 3 을 「결과 모름 — 빌드 머신에서 맞춘다」로 읽는다(`web/app.js:3455`, `web/i18n.js:1663`). 1 은 「그 단계에서 실패 — main 은 그대로」로 읽혀(`web/app.js:3453`) 아직 도는 잡을 숨긴다.
- 하류에 생성된 드라이버 사본은 `/rcm-release-driver` 를 다시 돌릴 때 바뀐다(§2). `rcm skills install` 이 새로 쓰는 프로젝트 사본(`SKILL_PROJECT_COPIES`, §4.4)에는 넣지 않는다. 드라이버는 프로젝트가 손보는 파일이기 때문이다(`TODO(project)` 줄들, `release_driver.sh:29`).
- 시험은 템플릿을 실제로 돌리는 새 파일 `tests/test_release_driver_cancel_m15.py` 에 둔다(RQ71). `tests/test_release_driver.py` 는 러너를 가짜 드라이버로 시험하는 파일이라(F69) 거기에 두지 않는다.
- 버린 안은 플래그만 붙이고 `|| true` 를 남기는 안이다. 검토 R4-A 의 둘째 제안 「§9 에 적기만」도 여기에 든다. 그 안으로는 거절이 여전히 조용히 사라진다.

**시험 격리.** PR2 는 `tests/conftest.py` 의 autouse `_follow_isolation`(`:331-340`)에서 `RCM_LABEL` 도 지운다. 개발자 셸의 값이 기존 취소 · `--mine` 시험의 요청 목록을 바꾸지 않게 하려는 것이다. 이름표가 필요한 새 시험은 `monkeypatch.setenv("RCM_LABEL", …)` 로 둔다.

120자를 넘는 이름표는 오늘 서버가 제출을 거절한다(F14). `docs/commands.md`, `docs/commands.ko.md`, `docs/configuration.md`(`RCM_LABEL` 이 적힌 `:3360` 곁)가 `RCM_LABEL` 곁에 그 사실을 적는다(RQ39). 클라이언트는 바꾸지 않는다.

`docs/commands.md` · `docs/commands.ko.md` 의 `rcm cancel` 문단은 종료 코드도 적는다. 세션의 잡이 아니거나 주인 확인이 401 · 403 등 404 밖의 4xx 면 2 이다. 닿지 않거나 5xx 면 3 이다. 한 번 취소한 `--by` · 합류 잡을 다시 보내려면 `--any-requester` 를 준다는 것도 적는다(RQ39).

`rcm jobs` 글 출력의 ident 칸은 자르지 않고 찍는다. `source_ident` 에 자르기를 끄는 매개변수(예 `limit=None`)를 두거나 같은 뜻의 길을 쓴다. 칸은 32자로 채우므로 짧은 줄은 바이트까지 같다. `rcm top` 은 32자 자르기를 지키고 결정 71 은 `rcm top` 에 남는다. `rcm eta` 에는 ident 칸이 없다. `source_ident(` 를 부르는 곳은 `cli.py:3212` 와 `core/render_text.py:1649` 둘뿐이다.

버린 안은 아래와 같다.

- Q2 (b) `rcm jobs --by LABEL` 만 더하는 안: 세션이 명령마다 이름표를 다시 줘야 하고 `--mine` 은 여전히 세션을 섞는다.
- Q2 (c) 워크트리 폴더 이름으로 기본 이름표를 만드는 안: 모든 사용자의 이름표와 `rcm jobs` 칸이 바뀐다.
- Q3 경고하고 보내는 안: 취소는 되돌릴 수 없다.
- Q4 `--wide` 플래그: 요청은 목록에 브랜치가 보이기를 원한다.
- Q3 비밀을 직접 줘도 보호를 거치게 하는 안: 비밀을 이름으로 대는 것은 번호를 잘못 치는 실수가 아니다. 그리고 오늘 그 길의 요청 목록(RQ10)이 바뀐다.
- Q3 주인 확인의 401 · 403 을 3 으로 두는 안(3판): 같은 거절에 POST 는 2, GET 은 3 을 주게 된다(검토 R3-A-3).

### 4.3 키 목록(결정 734, Q5)

`rcm presets --keys` 는 키를 정렬한 JSON 문서 하나를 찍는다.

```json
{"keys_version": 1, "rcm_version": "<__version__>", "preset_keys": [...], "input_keys": [...], "input_types": [...], "needs_keys": [...], "retry_keys": [...]}
```

값은 `_PRESET_KEYS`, `_INPUT_KEYS`, `INPUT_TYPES`, `_NEEDS_KEYS`, `_RETRY_KEYS` 에서 온다. PR1 이 들어간 뒤에는 `_INPUT_KEYS` 에 `max_length` 가 있다.

`--keys` 와 `--json` 은 함께 줄 수 없다. 파서가 둘을 서로 배타인 묶음(`add_mutually_exclusive_group`)에 넣는다. `cli.py:7278` 이 이미 쓰는 꼴이다. 같이 주면 argparse 가 `argument --keys: not allowed with argument --json` 꼴의 글을 찍고 종료 2 로 끝내며 요청은 가지 않는다. 버린 안은 `--keys` 가 이기게 하는 안이다. 그 안은 `--json` 을 조용히 무시하는데 두 출력의 모양이 달라서 어느 쪽을 바랐는지 알 수 없다. 오늘 `rcm presets` 의 파서에는 `--json` 과 클라이언트 옵션뿐이다(`cli.py:7535-7538`). RQ45 (e) 가 이 동작을 잠근다.

이 명령은 먼저 `/api/health` 를 읽고 아래 두 조건이 다 맞을 때만 문서를 찍는다.

1. `version` 이 `__version__` 과 같다. 다르면 stdout 을 비우고 stderr 에 아래 첫째 글을 찍은 뒤 종료 2 로 끝낸다. `version` 이 없어도 똑같이 거절한다. 모르는 것은 성공이 아니다.
2. 이 프로세스가 릴리스 코드를 돌린다(2판, 검토 F-9). `follow.current_state()` 가 None 이 아니고 `.followed` 가 참이면(서버의 wheel 을 돌린다) 맞고 `follow.install_kind() == "wheel"` 이어도 맞다. 그 밖(`editable`, `source`)이면 stdout 을 비우고 stderr 에 아래 둘째 글을 찍은 뒤 종료 2 로 끝낸다.

서버에 닿지 않으면 `_client_fail` 로 종료 3 이다.

```
presets --keys: this rcm is v<a> and the server runs v<b> — the list would be this build's; run it without --no-follow
presets --keys: this rcm is a <kind> install of v<a>; a development tree can carry keys the server's v<b> does not — use a release install of v<b>
```

이 확인에는 한계가 있고 §9 와 `docs/commands.md` 에 적는다. 서버 자신이 릴리스 판 번호로 개발 트리를 돌리는 경우와 개발 트리를 editable 이 아니게 `pip install .` 한 경우(`wheel` 로 보고된다, F47)는 알아채지 못한다. 릴리스 빌드는 릴리스 PR(PR7)에서 `__version__` 을 바꾼다. 그래서 릴리스와 릴리스 사이에서는 판이 같으면 키도 같다. 서버가 내준 키 목록이나 그 해시와 견주는 안은 버렸다. 따라간 클라이언트가 이미 가진 데이터 때문에 와이어를 바꾸게 된다(Q5 b).

옛 클라이언트(1.0.0)에는 `--keys` 가 없으므로 argparse 가 종료 2 로 끝낸다. M14 결정 715 와 같은 동작이다. `rcm presets --json` 은 서버의 배열 그대로다(RQ14). 형이나 범위 같은 값 규칙은 내주지 않는다. 요청이 말한 것은 키다.

Q5 에서 버린 안은 둘이다. (b) `/api/health` 에 `preset_keys` 키를 두면 와이어가 바뀐다. (c) `/api/status.presets` 안에 넣으면 요청이 읽는 배열이 배열로 남지 못한다.

### 4.4 후보 도우미 갱신(결정 735 · 736, Q6 · Q7)

`rcm skills install --into DIR` 은 스킬을 복사한 뒤 맵 `SKILL_PROJECT_COPIES` 의 항목마다 아래 일을 한다. 항목은 하나이고 `rcm-store-connect/templates/rcm_candidate.py` 를 `scripts/rcm/rcm_candidate.py` 에 잇는다.

**경로를 먼저 본다(4판, 검토 R3-B-1).** `DIR` 아래의 경로 성분을 `lstat` 으로 차례로 본다. 링크를 따라가지 않는다.

- `scripts`, `scripts/rcm` 가운데 없는 것이 있으면 아무것도 하지 않는다. 도우미를 처음 까는 일은 스킬의 단계로 남는다.
- 그 둘 가운데 진짜 폴더가 아닌 것(심볼릭 링크, 파일)이 있으면 `skipped  scripts/rcm/rcm_candidate.py (not a regular file; left as is)` 를 찍는다.
- `scripts/rcm/rcm_candidate.py` 가 없으면 아무것도 하지 않는다. 보통 파일이 아니면(심볼릭 링크, 폴더, FIFO 등) 위와 같은 `skipped … (not a regular file; left as is)` 를 찍는다.
- 이 `skipped` 는 이미 있는 종료 1 거절에 센다. `--force` 를 주어도 같다. 링크가 가리키는 곳은 프로젝트 밖일 수 있어서 rcm 이 판정하지 않는다.
- 이 확인은 그 순간의 모습이다. 확인한 뒤 쓰기 전에 누가 `scripts` 나 `scripts/rcm` 을 심볼릭 링크로 바꾸면 쓰기는 그 링크를 따라간다(F73). `collect.py` 처럼 `dir_fd` 로 닻을 내리지는 않는다. 바꿔칠 수 있는 사람은 그 프로젝트 폴더에 쓸 수 있는 사람이고 이미 그 파일을 직접 고칠 수 있다(§9, §7 Excluded ②).

보통 파일이면 지금의 규칙을 따른다.

- 바이트가 같으면 `kept     scripts/rcm/rcm_candidate.py` 를 찍는다. 권한도 건드리지 않는다.
- 다르고 처음 다섯 줄에 `# generated by rcm-store-connect` 가 있으면 아래 「쓰는 차례」로 새로 쓴다. 그리고 `updated  scripts/rcm/rcm_candidate.py (generated copy; old bytes in <bak 이름>)` 을 찍는다.
- 다르고 표식이 없으면 `skipped  scripts/rcm/rcm_candidate.py (differs; use --force to overwrite)` 를 찍는다. 이미 있는 종료 1 거절에 센다. `--force` 를 주면 같은 「쓰는 차례」로 쓰고 `updated … (forced; old bytes in <bak 이름>)` 를 찍는다.

**쓰는 차례(5판).**

1. `.bak` 이름을 고른다. `scripts/rcm/rcm_candidate.py.bak` 부터 `.bak.1`, `.bak.2` … 의 차례로 보고 `lstat` 이 「없음」이라고 하는 첫 이름을 쓴다. 이미 있는 `.bak` 는 덮지 않는다. 스토어 스킬은 `.bak` 를 덮어쓰지만(F64) rcm 은 손으로 고친 옛 사본을 지키는 쪽을 고른다.
2. 그 이름을 `os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)` 로 만든다(레포의 관례, F72). 옛 바이트를 쓰고 옛 파일의 권한 비트 `st_mode & 0o777` 을 건다. setuid · setgid · sticky 는 옮기지 않는다(검토 R4-B-6). 만드는 사이에 누가 그 이름을 만들었으면 다음 이름으로 간다.
3. 새 바이트는 `tempfile.mkstemp(dir=<scripts/rcm>, prefix=".rcm_candidate.py.", suffix=".tmp")` 로 만든 같은 폴더의 임시 파일에 쓴다. `mkstemp` 는 `O_EXCL` 로 열고 플랫폼에 `O_NOFOLLOW` 가 있으면 그것도 건다(F72). 옛 파일의 권한 비트(`& 0o777`)를 건 뒤 `os.replace` 로 대상 이름에 놓는다. 대상이 보통 파일인지는 앞의 「경로를 먼저 본다」에서 보았다.
4. 1~3 가운데 하나라도 실패하면 대상 파일은 바이트도 권한도 그대로다(5판, 검토 R4-B-4). 3 에서 실패하면 임시 파일을 지운다. 이미 없으면 그만이다. 2 에서 이미 쓴 `.bak` 는 지우지 않는다. 옛 바이트를 담은 사본이고 다음 실행은 다음 이름을 쓰기 때문이다. 끝은 지금의 `cannot write …` 와 같은 길(`_usage`, 종료 2)이다. 임시 파일에는 새 템플릿이 들어 있어 2줄에 표식이 있다. 남으면 스토어 스킬의 재개 grep(`skills/rcm-store-connect/SKILL.md:158`)이 그것을 집으므로 지운다. 이름에 표식이 들지 않게 해서는 막지 못한다. 그 grep 은 이름이 아니라 내용을 본다. 프로세스가 3 의 도중에 죽어 임시 파일이 남는 경우는 §7 의 Excluded 줄(②)에 적었다.

권한을 지키는 까닭은 이렇다. 스토어 스킬은 쓴 뒤 `chmod +x` 를 하고(F64) 패키지 템플릿은 `100644` 다. 새 바이트에 템플릿의 권한을 쓰면 실행 권한을 잃는다. 높은 비트(setuid 등)는 생성된 스크립트에 둘 까닭이 없어서 거른다.

**끝줄(5판, 검토 R4-A-5).** 보통 파일이 아니어서 건너뛴 경로는 「다른 파일」과 따로 센다(F71). 그런 경로가 하나라도 있으면 stderr 에 `skills: <m> path(s) are not regular files — left as is; --force does not write through them` 를 찍는다. 다른 파일 때문인 줄 `skills: <n> file(s) differ from the packaged copy — rerun with --force` 는 그런 파일이 있을 때만 오늘 글 그대로 찍는다. 둘 다 있으면 두 줄이다. 종료는 어느 쪽이든 1 이다.

**POSIX(5판, 검토 R4-B-3).** 이 갱신은 POSIX 에서 돈다. 네이티브 Windows 의 rcm 은 `cli.py:19-25` 가 import 전에 종료 2 로 멈춘다(F72). 그래도 `O_NOFOLLOW` 는 `getattr` 로 읽어서 그 이름이 없는 곳에서 `AttributeError` 가 나지 않게 한다. 그런 곳에서는 「경로를 먼저 본다」의 `lstat` 이 막는다. RQ69 · RQ70 은 POSIX 행이다.

rcm 의 판정은 처음 다섯 줄의 표식 하나만 본다. 스토어 스킬의 `owned()`(F20, `skills/rcm-store-connect/SKILL.md:198-200`)보다 좁다. `owned()` 는 표식 말고도 `OWNED` 에 든 파일, 곧 앞선 실행이 프로젝트 문서 `docs/rcm-connect.md` 의 `Created:` 아래에 적은 파일을 스킬의 것으로 본다. `rcm skills install` 은 그 문서를 읽지 않는다. 에이전트가 쓴 프로젝트 문서의 글을 rcm 이 해석하게 되기 때문이다. 그래서 두 길이 어긋나는 경우는 하나다. 표식 줄을 지웠지만 `Created:` 에는 남은 사본이다. 그 사본을 스킬은 새로 쓰고 rcm 은 `skipped` 와 종료 1 로 둔다. 어긋나는 쪽이 「쓰지 않음」이라 안전하다. 그 사본은 `--force` 한 번이나 스킬을 다시 돌려 받는다. 템플릿의 2줄이 표식이므로(F18) 스킬이 템플릿으로 쓴 사본은 표식을 지우지 않은 한 표식이 있다.

**쓰는 바이트의 판.** rcm 은 자기 패키지의 템플릿을 쓴다. 템플릿에 판 표시가 없으므로 판은 견주지 않는다. 기본으로 서버 판을 따라가는 클라이언트는 서버 릴리스의 템플릿을 쓴다. `--no-follow` 이거나 판을 고정한 옛 클라이언트는 자기의 옛 템플릿으로 더 새 사본을 바꾸고 `updated` 를 찍을 수 있다. 그때 더 새 바이트는 `.bak` 에 남는다. `docs/commands.md` 가 이 명령을 서버를 따라가는 rcm 으로 돌리라고 적는다(RQ40). 스토어 스킬의 재개 grep(`skills/rcm-store-connect/SKILL.md:158`)은 표식이 든 `.bak` 도 찾아 `OWNED` 에 넣는다. 그 스킬은 정해진 대상 경로에만 쓰므로 `.bak` 를 다시 쓰지 않는다. 해가 없고 의도한 일이다.

`cmd_skills` 의 계약(F43, `cli.py:7137-7142` 의 「프로젝트가 손본 스킬을 조용히 되돌리지 않는다」)은 지킨다. §4.11 에도 그 이름을 적었다.

- 조용하지 않다. 쓸 때마다 경로와 함께 `updated` 를 찍고 옛 바이트는 `.bak` 에 남는다.
- 프로젝트가 고친 것을 되돌리지 않는다. 아직 스스로 생성된 파일이라고 밝히는 파일만 새로 쓴다. 스토어 스킬을 다시 돌릴 때 적용하는 규칙과 같다(`skills/rcm-store-connect/SKILL.md:198-207`). 사본을 고쳐서 지키고 싶은 프로젝트는 표식 줄을 지운다. 그러면 그 파일은 오늘 다른 스킬 파일이 다를 때처럼 `skipped` 와 종료 1 로 끝난다.
- 계약에 새로 드는 것은 셋이다. 명령이 `DIR/.claude/skills/` 밖의 파일 하나를 쓴다. 출력에 낱말 `updated` 가 생긴다. 표식 없이 다른 프로젝트 사본이 종료 1 의 이유로 하나 더 생긴다. 종료 1 의 뜻은 「패키지 사본과 다른 파일이 있다」 그대로다. PR3 이 docstring 을 고쳐 셋을 다 적는다.
- 경로를 따라가지 않는다. 심볼릭 링크나 보통 파일이 아닌 사본은 `--force` 에도 쓰지 않고 `skipped` 와 종료 1 이다. `.claude/skills/` 아래 복사의 오늘 동작(F64)은 이 명세가 바꾸지 않는다. PR3 이 docstring 을 고쳐 이 점까지 적는다. 그 경우의 끝줄은 `--force` 를 권하지 않는다(위 「끝줄」).

`skills/rcm-connect/SKILL.md` 에 한 줄을 더한다. 도우미의 템플릿이 `rcm-store-connect/templates/rcm_candidate.py` 에 있고 `rcm skills install --into .` 가 프로젝트 사본을 새로 쓴다는 줄이다.

include 파일 이름이 맞지 않는 경우(RQ16, Q7 기본값 a)는 코드를 고치지 않는다. 템플릿이 이미 `--into` 를 안내하고 멈춘다(F18). 시험 하나가 이 동작을 잠근다.

Q6 b 는 문서만 고치는 안이다. 하류는 자기 사본을 고치지 않기로 했고 `rcm skills install` 로 받기를 기대하므로 이 안은 버렸다. Q7 b 는 프리셋 이름으로 포함 파일을 고르는 안이다. 추측에 기대므로 버렸다.

### 4.5 로그가 어느 길에서나 같다(결정 737 · 738, Q8 · Q14)

Python 원격 워커에서는 `_materialize(self, spec, job, observer=None)` 이 관찰자를 키워드 인자로 받는다. 기본값이 None 이라 두 인자로 부르는 시험 도우미(`tests/test_tree_cache_m11.py:180-185`, F50)는 그대로 돈다. `remote_worker.py:3945` 의 호출은 그 자리에 이미 있는 `observer` 를 넘긴다(F44). git_ref 갈래의 `_log` 는 줄을 지금처럼 `spec.log_path` 에 쓴다. `observer` 가 None 이 아니면 `observer.output((line + "\n").encode("utf-8", errors="replace"))` 로도 준다. `runner.py:427-433` 이 쓰는 꼴이다. tree 갈래는 바꾸지 않는다.

Rust 워커에서는 `materialize_git(&self, s: &RunSpec, o: &Arc<Observed>)` 가 `job_id: u64` 매개변수를 대신한다(2판, 검토 F-13). `job_id` 는 `o.job_id` 로 얻는다. `worker.rs:2592` 의 호출은 `run_one` 에 이미 있는 `o` 를 넘긴다(F44). 로그 닫개(`worker.rs:2688-2693`)는 지금처럼 `s.log_path` 에 덧붙이고 같은 바이트로 관찰자의 `runner::Observer::output` 도 부른다. 그 바이트는 프로세스 출력을 나르는 outbox 로 간다. `job_id` 로 찾는 일은 없다. `Observed` 는 자재화가 시작되기 전에 이미 있다(`:2435` 의 `open_job`). 고칠 파일은 `rust/rcmw/src/worker.rs` 하나다. `git.rs` 는 바꾸지 않는다. `Git.log` 가 이미 `&dyn Fn(&str)` 을 받기 때문이다. 자재화 줄이 서버 로그의 첫 줄이 되므로 `rw17_worker_b_a_force_pushed_commit_and_a_failing_git_close_with_their_codes` 의 `worker.rs:7324` 단언을 고친다. 지금은 로그가 `[rcm] git fetch failed` 로 「시작한다」고 단언하는데 그 줄을 「담는다」로 바꾼다(F52). 자격 시험 둘(`:7329`, `:7395`)은 고치지 않고 「서버가 받은 로그에 `[rcm] fetching` 이 있다」는 단언만 더한다. 그러면 새 전송을 지나는 요청에도 비밀이 없음을 그 시험이 확인한다(RQ67).

그러면 git_ref 잡의 서버 로그는 로컬 레인, Python 원격 워커, `rcmw` 가운데 어디서 돌든 같은 꼴이 된다. `[rcm] fetching …` 으로 시작하고 `[rcm] checked out <sha7>` 이 나온 뒤 스크립트 출력이 온다.

**같은 꼴에 드는 것.** 자재화가 git 에서 실패하면 오늘 로컬 레인의 서버 로그에는 `[git] …` 꼬리 줄(20줄까지)과 stderr 전체를 다시 싣는 `[rcm] …` 줄이 함께 있다. 같은 stderr 가 두 번 들어 있는 셈이다(F66). 전송 뒤에는 원격 워커의 서버 로그도 같아진다. `[git] credential file is not readable: <경로>` 처럼 워커 쪽 경로가 든 줄도 간다. 목표가 「어느 길에서나 같은 로그」이므로 중복은 빼지 않는다. 빼려면 로컬 레인의 줄(M3 계약)도 바꿔야 하고 그 일은 이 명세의 범위 밖이다. 경로와 stderr 가 토큰이 있어야 읽는 잡 로그로 가는 것은 F25 가 이미 받아들인 규칙이다. 공개 요약(`/api/status`)에는 싣지 않는다.

`--follow` 없는 `rcm logs N` 은 `client.log(N, offset)` 을 되풀이해 부르고 조각마다 쓴다(결정 738). 문서에 적힌 출력이 바뀌므로 오너에게 묻는다(Q14). 멈추는 조건은 둘이다. 읽기가 바이트를 하나도 돌려주지 않을 때, 그리고 돌려받은 다음 offset 이 요청한 offset 보다 크지 않을 때다. 머리글이 없으면 같은 offset 이 오기 때문이다(F49). 그래서 머리글이 없는 서버에서는 오늘처럼 한 번 읽고 끝난다. 도중의 읽기가 실패하면 받은 데까지 찍은 뒤 지금의 `_client_fail` 대로 2 나 3 으로 끝난다. 종료 0 은 끝까지 받았다는 뜻이다. 서버의 `X-RCM-More` 뜻은 그대로다.

찾기 줄은 바꾸지 않는다. 지금처럼 stderr 에 한 번 나간다. `docs/commands.md` 와 `docs/commands.ko.md` 의 `rcm logs` 에 문장 하나를 더한다. stdout 은 잡의 로그 바이트뿐이고 로그 전체라는 문장이다(RQ41).

버린 안은 둘이다. 하나는 날 로그 모드다. 다른 하나는 로컬 레인에서 줄을 빼는 안인데 M3 의 계약이라 버렸다(`docs/m3-workplan.md:74`).

### 4.6 포트와 클라이언트 하한은 문서만 고친다(결정 739 · 740, Q9 · Q10)

`docs/usage.md` 와 `docs/usage.ko.md` 에 짧은 절을 둔다. 한국어 거울은 같은 PR 에서 고친다(F45). 절이 말하는 것은 이렇다. 다른 프리셋의 잡은 한 컴퓨터에서 동시에 돈다. `lanes` 가 1 보다 크거나 서버와 워커가 한 Mac 에 있을 때 그렇다. 고정 포트에 bind 하는 스크립트는 `Address already in use` 로 실패한다. 포트 0 에 bind 하고 그 포트를 넘겨주거나 프리셋들을 `concurrency_group` 하나에 넣고 `concurrency_scope = "host"` 를 둔다.

`docs/commands.md` 와 `docs/commands.ko.md` 의 `rcm check` 에는 하한을 적는다. `client` 줄은 `min_client_version` 밑에서만 실패하고 그 값은 와이어가 깨질 때만 움직인다(결정 83). 실패하는 줄은 서버가 더 새로우면 `older` 라고 말하고 그렇지 않으면 `below min client v<F>` 라고 말한다(F42). rcm 은 판을 고정하지 않으면 서버의 판을 따라가고 줄의 꼬리가 어느 쪽인지 말한다.

PR6 은 `src/` 아래의 파일을 바꾸지 않는다. 이 점은 시험이 아니라 §6 에서 확인한다.

버린 안은 아래와 같다.

- Q9 b `RCM_` 빈 포트 변수: 구현이 세 곳이다. bind 했다가 놓은 포트는 남이 가져갈 수 있다. 하류는 어차피 스크립트를 고친다.
- Q9 c 겹치는 잡을 기본으로 막는 안: 병렬로 쓰는 모든 사용자가 느려진다.
- Q10 b 하한을 1.0.0 으로 올리는 안: 결정 83 을 뒤집는다.

### 4.7 웹 머신 절이 컴퓨터를 센다(결정 741)

순수 함수 `groupMachineRows(rows, machines)` 를 새로 두고 `node --test` 가 부를 수 있게 내보낸다. 이 함수는 null 이 아닌 같은 `host_key` 를 가진 줄을 붙여 놓는다. 묶음의 차례는 처음 나온 차례다. 묶음마다 첫 줄 다음 줄에는 `sameComputer: true` 를 단다. 함수는 `computers` 와 `workers` 도 돌려준다. `computers` 는 null 이 아닌 서로 다른 `host_key` 의 수에 `host_key` 가 null 인 줄의 수를 더한 값이고 `workers` 는 줄 수다.

`host_key` 가 null 인 줄은 드물다. 원격 워커가 `host_key` 를 보내지 않으면 서버가 `worker:<워커 이름>` 을 주기 때문이다(`capabilities.py:289-291`, F67). 그 워커는 다른 워커와 열쇠가 겹치지 않아 혼자 센다. null 은 보고도 행도 없는 머신뿐이다(`capabilities.py:1326`). 그 길은 node 시험 RQ35 가 본다. 라이브 행 RQ24 와 브라우저 행 RQ62 는 `worker:<이름>` 길을 본다.

머리 글은 `machines.computers`(`"<n> computers"` / `"컴퓨터 <n>대"`)다. 워커 수가 컴퓨터 수보다 크면 `· machines.workers`(`"<m> workers"` / `"워커 <m>개"`)를 붙인다. 기준 커밋에서 `groupMachineRows`, `machines.computers`, `machines.same_computer`, `machines.workers` 를 grep 하면 0건이다.

줄 표지 `machines.same_computer`(`"same computer"` / `"같은 컴퓨터"`)는 묶음의 첫 줄 다음 줄에 단다. 위치는 `machines.no_lanes` 처럼 이름 옆이다.

머신마다 자기 줄을 지킨다. 검사, 지문, 다시 점검 버튼, `down` 표지가 줄마다 남는다. 그래서 내려간 워커도 계속 보인다(RQ25).

`/api/machines`, `rcm machines` 표, `--machine <id>`, `rcm recheck <id>`, 홀드 키는 바뀌지 않는다.

### 4.9 오너의 Windows 기기(linux 풀)의 rcm-ci 는 M16 으로 나누기를 권한다(결정 742, Q11)

이 절은 Q11 의 답 a(2026-12-16 확정)를 적는다. PR7 이 머지된 뒤 메인 세션이 M16 명세를 연다(§6 #17, `workplan` 스킬, 새 브랜치).

나누는 까닭은 다섯이다.

- 문서에 적힌 규칙 F33 을 뒤집는다.
- 오너가 정할 것이 있다. 토큰을 어디에 둘지, 어떤 실행을 그 기기로 보낼지, 그 기기의 초록을 조상으로 칠지다.
- 그 기기가 켜져 있을지 모른다. in 파일에 따르면 그 기기가 꺼졌을 때 linux 풀이 FAIL 이었다.
- 머지되지 않은 #353 에 기댄다.
- 설치된 `rcm-ci.sh` 사본을 건드린다. 그 사본은 오너가 설치한다(`CONTRIBUTING.md:131-140`).

M16 의 뼈대는 아래와 같고 이 명세에서 정하지 않는다.

1. 프리셋: 운영의 `rcm-ci` 에 `pools = ["linux"]` 를 더한다. 레포에는 예시 파일을 두고 패치는 오너가 적용한다. 그 기기를 고르는 쪽은 감시기이거나(`.rcm/ci.toml` 에 선택 키 `pool` 을 더한다) `rcm` 의 배치다.
2. 상태: 그 기기에는 토큰이 없다. 잡의 `post()` 는 토큰이 없으면 이미 아무것도 올리지 않는다(F32). 빌드 머신의 감시기가 120초 뒤 결과를 중계한다(F34). 빈 곳은 중계한 설명에 계획의 자세한 내용이 없다는 것이다. 그래서 그런 초록은 조상이 되지 못하고 이것은 안전하다. 선택지 하나는 잡이 자기가 올렸을 설명을 `::rcm::summary::` 줄로 찍고 감시기가 그 글을 중계하는 것이다.
3. 인터프리터: 그 기기에서는 프리셋의 `[presets.env]` 로 `RCM_CI_PYTHON` / `RCM_CI_SMOKE_PYTHON` 을 준다.
4. `ci_plan.py` 의 이어짐: 2번의 선택지를 고를 때만 중계한 초록이 `rcm job N passed…` 를 싣는다. `creators` 는 그대로다. 감시기가 같은 계정으로 올리기 때문이다.

시나리오 행 RQ26~RQ29 는 M16 으로 옮긴다(§12).

### 4.10 1.0.1 릴리스(결정 743, Q12)

PR7 은 feature 브랜치에서 dev 로 가는 PR 이다. `__version__`, `rust/rcmw/Cargo.toml`, `rust/Cargo.lock` 을 `1.0.1` 로 올린다. CHANGELOG 의 `[Unreleased]` 를 `## [1.0.1] - <date>` 로 바꾸고 비교 링크를 단다. 설치 표식은 `CONTRIBUTING.md:273-277` 대로 고친다.

그다음 dev 에서 main 으로 PR 을 열고 `tools/merge_pr.py <N> --wait` 로 머지한다. `tag-release.yml` 이 `v1.0.1` 태그를 달고 `Release` 를 돌린다.

운영 반영은 오너가 승인하면(Q12) 메인 세션이 늘 하던 절차로 한다(`docs/operating.md` 「From a git checkout」). 재시작하기 전에 Rust 워커가 받을 1.0.1 `rcmw` 바이너리를 먼저 놓는다. 이 순서는 지난 릴리스들에서 나왔고 메인 세션이 단계를 안다.

RQ30 에서는 1.0.0 빌드와 1.0.1 빌드로 시험 서버 둘을 띄워 CJ25 를 다시 본다. 시험 서버는 `test-server.md` 의 규칙을 따른다.

dev 에서 main 으로 가는 PR 을 열기 전에 main PR 개인정보 점검(§8)을 한다.

### 4.11 이 명세가 건드리는 얼린 계약(결정 746)

| 계약 | 바뀌나 | 무엇 |
|---|---|---|
| DB 버전 · 열 | 아니다 | v27 그대로. 입력은 지금 열에 그대로 들어간다 |
| `/api/status` `schema_version` | 아니다(1) | 키 하나 더함: `presets[].inputs[].max_length`(PR1). 실효 상한, 길이 검사가 없는 bool · int 는 null |
| `/api/health` | 아니다 | — |
| 워커 프로토콜 | 아니다(2) | 로그 바이트의 내용만 늘어난다(PR4). 모양은 그대로 |
| 종료 코드 | 아니다(새 값 없음) | `rcm cancel`: 세션의 잡이 아님은 2, 주인 확인 GET 이 404 밖의 4xx(401 · 403 등)면 POST 처럼 2, 짝지은 클라이언트의 J2 는 2(보내기 전), 닿지 않거나 5xx 면 3. `rcm presets --keys` 는 0 · 2 · 3(`--json` 과 같이 주면 2). `rcm skills install` 은 0 · 1 · 2 그대로(1 에 「표식 없이 다른 프로젝트 사본」과 「보통 파일이 아닌 프로젝트 경로」가 더해진다, 뜻은 「패키지 사본과 다른 파일이 있다」 그대로). `rcm logs N` 은 도중 실패 때 오늘처럼 2 · 3 |
| CLI 플래그 | 더함 | `rcm presets --keys`(`--json` 과 배타), `rcm cancel --any-requester` |
| CLI 문서화된 출력 — `rcm jobs` | 바뀜 | ref 칸을 자르지 않는다(결정 71 을 `rcm jobs` 에서만 바꾼다. `rcm top` 은 그대로) |
| CLI 문서화된 출력 — `rcm skills install` | 바뀜 | `--into DIR` 이 `.claude/skills/` 밖의 파일 하나(`scripts/rcm/rcm_candidate.py`, 있을 때만)를 다룬다. 새 낱말 `updated`(옛 바이트를 둔 `.bak` 이름을 말한다). 이미 있는 `.bak` 는 덮지 않고 `.bak.1`, `.bak.2` … 를 쓴다. 새 사본은 옛 권한을 지닌다. 심볼릭 링크 · 보통 파일이 아닌 사본은 `--force` 에도 `skipped`. `cmd_skills` docstring 의 「프로젝트가 손본 스킬을 조용히 되돌리지 않는다」(`cli.py:7137-7142`)는 지킨다: 처음 다섯 줄에 생성 표식이 있는 파일만 새로 쓰고, 쓸 때마다 줄을 찍고 `.bak` 를 남긴다. 표식이 없으면 `skipped` 와 종료 1. 보통 파일이 아닌 경로가 있으면 끝줄 `skills: <m> path(s) are not regular files — left as is; --force does not write through them` 이 하나 더 생긴다(오늘의 `rerun with --force` 줄은 다른 파일이 있을 때만). 새 사본과 `.bak` 의 권한은 옛 권한의 `0o777` 부분이다 |
| CLI 문서화된 출력 — `rcm logs N` | 바뀜 | `--follow` 없이도 끝난 잡의 로그를 끝까지 낸다(지금은 4 MiB 에서 끊는다). 빈 읽기나 앞으로 가지 않는 offset 에서 멈춘다. 서버 응답 · `X-RCM-More` 그대로 |
| 알림 훅 환경 `RCM_INPUTS` | 바뀜 | 입력 JSON 이 64 KiB 이하면 통째(지금은 4096 바이트에서 잘린다), 넘으면 빈 값. 글자 정리(DEL 빼기)는 오늘 그대로. 4096 바이트 이하는 바이트 같다. URL 본문 그대로 |
| CLI 뜻 | 바뀜(조건부) | `RCM_LABEL` 이 있으면 `rcm jobs --mine` 이 세션의 잡(이름표 또는 세션 기록)으로 좁히고, `rcm cancel N` 이 세션의 것이 아닌 잡을 거절하며 세션의 비밀을 먼저 고른다. `--cancel-token` · `--submission-id` 를 주면 보호를 거치지 않는다(PLAN.md:122 의 「그대로」와 M5h §7 의 「`--mine` 을 세션 단위로」 안 만듦을 그 경우에만 바꾼다) |
| 설정 키 | 더함 | `[[presets.inputs]] max_length`. 이 키를 쓴 설정은 1.0.0 서버가 읽지 못한다(§9) |
| 환경 변수 | 뜻 더함 | `RCM_LABEL` 이 세션 이름표가 된다(값과 이름은 그대로, 120자 상한도 그대로) |
| 로컬 상태 파일 `submissions.json` | 키 더함 | 항목에 `session_label`(낸 프로세스의 `RCM_LABEL`, 없으면 키 없음). 옛 클라이언트는 그 키를 읽지 않고 지우지도 않는다(F41) |
| 감시기 템플릿(`rcm_ci_watch.py`) | 바뀜 | `rcm cancel N --any-requester` 로 부르고 종료 코드를 본다. 옛 rcm 이 플래그를 모르면 플래그 없이 다시 부른다. 실패(0 이 아닌 종료 · 답 없음)는 `cancel #N failed (…)` 로 남고 다음 바퀴에 다시 한다. 감시기 상태 파일의 항목에 키 `cancel_retry` 가 생길 수 있다(unavailable 뒤의 다시 하기). 템플릿의 로그 글과 상태 파일은 문서화된 계약이 아니다 |
| 릴리스 드라이버 템플릿(`release_driver.sh`) | 바뀜 | 취소에 `--any-requester`(옛 rcm 이면 플래그 없이 다시). 이미 끝난 잡(`job already finished`)은 취소된 것으로 친다. `--abort` 는 취소하지 못하면 캐시를 남기고 그 잡을 말하며 종료 3(드라이버의 「결과 모름」, `release_driver.sh:18` 에 있는 값이라 새 값이 아니다. 릴리스 화면 `web/app.js:3455` 와 서버 러너 `release_driver.py:99` · `:322` 가 이미 읽는다). 지금은 늘 `aborted` 와 0 이다. 하류의 생성된 사본은 `/rcm-release-driver` 를 다시 돌릴 때 바뀐다 |

## 5. 작업 분할과 병렬

동시에 짓는 PR 은 셋까지다. 짓는다는 것은 브랜치를 만든 때부터 머지까지다. 물결 1 의 셋(PR1, PR2, PR5)은 PR0 이 머지되면 함께 시작한다. 물결 2 의 PR 은 짓는 PR 이 셋보다 적을 때 시작한다. 시작 차례는 머지 차례와 같은 PR3, PR4, PR6 이고 그 가운데 시작 조건이 이미 머지된 첫 PR 이 시작한다. PR3 은 PR1 · PR2 를 기다리고 PR4 와 PR6 은 PR2 를 기다린다. 그래서 보통은 이렇게 간다. PR2 가 머지되면 PR4 가 시작한다. PR3 은 아직 PR1 을 기다린다. PR1 이 머지되면 PR3 이 시작하고 PR5 가 머지되면 PR6 이 시작한다. 4판의 차례(PR4, PR6, PR3)로는 가장 먼저 머지할 PR3 이 가장 늦게 시작했다(검토 R4-A-6). 머지 차례는 두 표 아래의 「머지 차례」 문단이 정한 그대로다.

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 같이 도는 것 | 겹치는 파일과 머지 순서 | 검사 레인(추천 · 까닭) |
|---|---|---|---|---|---|---|---|
| PR0 | `docs/m15-v101-requests-workplan`(이 명세 PR) | 이 명세 + `PLAN.md`: 머리 줄 v2.23, M15 마일스톤 항목(M14 항목 `PLAN.md:688` 뒤), `:122`(`--mine` 문장 뒤 「M15 결정 731: `RCM_LABEL` 이 있으면 그 세션의 잡으로 좁힌다」), `:178`(「길이 256」에 `max_length` 4096, 결정 727), `:503`(CLI 칸에 `--keys` · `--any-requester`, `--mine` 에 결정 731), `:770`(결정 71 에 「M15 결정 733 부터 `rcm jobs` 는 자르지 않고 `rcm top` 만 자른다」), `:811`(「726~747 은 M15 명세 §11」), `:876`(M1 지시 블록의 `--mine` 에 「M15 결정 731 이 `RCM_LABEL` 이 있을 때를 바꿨다」). 결정 페이지의 답이 기본값과 다르면 PLAN.md 의 글은 답을 따른다 | 결정 페이지 답 | 0 | — | `PLAN.md` 를 여는 다른 명세 PR 과 → 늦게 머지하는 쪽이 dev 를 받는다 | —(명세 PR) |
| PR1 | `feat/presets-declare-long-inputs` | §4.1(알림 훅 `RCM_INPUTS` 포함) | PR0 머지 | 1 | PR2, PR5 | 물결 1 의 머지 차례 PR2 → PR1 → PR5. `docs/configuration.md` 는 PR2 다음. `tests/test_web_browser.py` 는 PR5 보다 먼저. `CHANGELOG.md` · `scripts/mutcheck.py` 는 더하기만이어도 글자가 겹친다 → 앞 PR 이 머지되면 다음 PR 은 `origin/dev` 를 자기 브랜치에 합치고 `rcm/ci` 를 다시 받은 뒤 머지. `examples/server.toml` 과 `src/remote_ci_monitor/templates/server.toml` 은 이 명세에서 PR1 만 | **full** · `/api/status` 에 키를 더한다(와이어) · RQ6 · RQ61 이 390px 웹을 본다 |
| PR2 | `feat/cli-session-label-jobs-and-cancel` | §4.2 | PR0 머지 | 1 | PR1, PR5 | 물결 1 에서 먼저 머지. `cli.py`(`cmd_jobs`, `cmd_cancel`, `_keep_submission`, 파서) · `docs/commands.md` · `docs/commands.ko.md` · `docs/usage.md` · `docs/usage.ko.md` · `docs/configuration.md` 를 PR1 · PR3 · PR4 · PR6 보다 먼저 연다. 감시기 템플릿 `rcm_ci_watch.py` · 릴리스 드라이버 템플릿 `release_driver.sh` · 두 스킬의 `SKILL.md` · `tests/test_ci_connect_watch.py` · `tests/test_pairing_worker_e2e.py` · `tests/conftest.py` 는 이 명세에서 PR2 만 | **full** · 잘못된 취소는 되돌릴 수 없다(edge-scope 「cannot be undone」) · 취소 비밀을 두고 고르는 상태 파일(`submissions.py`)을 고친다(보안 조건) · 릴리스 드라이버의 `--abort` 와 감시기의 취소가 잡을 남기는지가 걸린다 |
| PR5 | `feat/web-machines-group-by-computer` | §4.7 | PR0 머지 | 1 | PR1, PR2 | `web/app.js` · `web/i18n.js` 는 이 명세에서 PR5 만. `tests/test_web_browser.py` · `CHANGELOG.md` · `scripts/mutcheck.py` 는 PR1 다음(같은 규칙: dev 를 합치고 `rcm/ci`) | **full** · 웹 UI |
| PR3 | `feat/cli-preset-keys-and-candidate-refresh` | §4.3 · §4.4 | PR1 · PR2 머지, 짓는 PR 셋 미만 | 2 | 물결 1 의 남은 PR, 물결 2 의 다른 PR(셋까지) | 물결 2 의 머지 차례 PR3 → PR4 → PR6. `cli.py`(`cmd_presets`, `cmd_skills`, 파서) · `docs/commands.md` · `docs/commands.ko.md` 를 PR2 다음에. `config.py` 는 읽기만(PR1 의 `_INPUT_KEYS` 가 먼저 들어가 있어야 목록에 `max_length` 가 보인다) | **full** · 경로 다루기(보안 조건): `rcm skills install` 이 `--into` 아래 `.claude/skills/` 밖의 파일을 덮어쓰고 그 곁에 `.bak` 를 쓴다(검토 R2-B-7) · 심볼릭 링크 · `.bak` 이름 고르기 · 권한(검토 R3-B-1) |
| PR4 | `fix/logs-same-bytes-on-every-worker` | §4.5 | PR2 머지, 짓는 PR 셋 미만 | 2 | 물결 1 의 남은 PR, 물결 2 의 다른 PR(셋까지) | PR3 다음 머지. `cli.py`(`cmd_logs`) · `docs/commands.md` · `docs/commands.ko.md` 를 PR3 다음에. `remote_worker.py` · `rust/rcmw/src/worker.rs` 는 이 명세에서 PR4 만 | **full** · 프로세스를 건넌다(원격 워커 · Rust 의 로그 전송, outbox 차례), RQ17 실기 |
| PR6 | `docs/usage-parallel-ports-and-client-floor` | §4.6 + RQ19 · RQ21 · RQ47 시험 | PR2 머지, 짓는 PR 셋 미만 | 2 | 물결 1 의 남은 PR, 물결 2 의 다른 PR(셋까지) | 물결 2 의 마지막. `docs/usage.md` · `docs/usage.ko.md` 를 PR2 다음에, `docs/commands.md` · `docs/commands.ko.md` 를 PR4 다음에 | **short** · 문서와 시험만, `src/` 변경 없음 |
| PR7 | `release/v1.0.1` | §4.10 판 올림 · CHANGELOG · 설치 표식. 그 뒤 dev → main PR · 태그 · 반영 · RQ30 | PR1~PR6 머지 | 3 | — | `CHANGELOG.md` 의 `[Unreleased]` 를 닫는다 → 마지막 | **short** · 판 숫자와 문서. RQ30 실기는 메인 세션 |

PR 마다 고치는 파일은 아래와 같다.

| PR | owns | shared(더하기만) |
|---|---|---|
| PR0 | `docs/m15-workplan.md`(새) | `PLAN.md`(머리 줄, M15 항목, 122 · 178 · 503 · 770 · 811 · 876 줄) |
| PR1 | `tests/test_inputs_long_m15.py`(새) · `tests/test_e2e_long_inputs_m15.py`(새) · `tests/test_e2e_long_inputs_rust_m15.py`(새) · `tests/test_notify_inputs_m15.py`(새) · `tests/test_docs_inputs_m15.py`(새) | `src/remote_ci_monitor/core/model.py`(`InputSpec.max_length`, `MAX_DECLARED_INPUT_LENGTH`) · `core/inputs.py`(`_coerce`) · `config.py`(`_INPUT_KEYS`, `_parse_input`, 입력 길이 합 검사, `duration_key_inputs` 검사) · `core/status.py`(`preset_json`) · `client.py`(`preset_from_json`) · `core/notify.py`(`INPUTS_ENV_LIMIT`, `RCM_INPUTS`) · `examples/server.toml`(`device` 의 `max_length`, `:174-175` 입력 키 설명 줄) · `src/remote_ci_monitor/templates/server.toml`(`examples/server.toml` 과 같은 바이트 — `tests/test_packaging.py::test_template_matches_the_example_byte_for_byte[server.toml]` 이 잠근다. 그 시험 파일은 고치지 않는다) · `tests/test_examples.py`(시험 하나 더함) · `tests/test_web_browser.py`(시험 하나 더함) · `docs/configuration.md`(입력 절 · 되돌리기 · `pattern` 주의 · `RCM_INPUTS`) · `CHANGELOG.md` · `scripts/mutcheck.py` |
| PR2 | `tests/test_cli_session_label_m15.py`(새) · `tests/test_docs_session_label_m15.py`(새) · `tests/test_release_driver_cancel_m15.py`(새) | `src/remote_ci_monitor/cli.py`(`cmd_jobs` 와 `:3170-3171` 주석, `cmd_cancel`, `_keep_submission`, 파서) · `submissions.py`(`remember` 의 `session_label`, `session_job_ids`, `find` · `_find` 의 `session_label`, 모듈 docstring) · `core/render_text.py`(`source_ident` 의 자르기 인자) · `src/remote_ci_monitor/skills/rcm-ci-connect/templates/rcm_ci_watch.py`(`cancel`, 부르는 세 곳, `follow` 의 `cancel_retry`) · `src/remote_ci_monitor/skills/rcm-ci-connect/SKILL.md`(취소 문단 한 문장) · `src/remote_ci_monitor/skills/rcm-release-driver/templates/release_driver.sh`(`rcm_cancel`, `fail_red`, `do_abort`, 셀프테스트 함수 목록) · `src/remote_ci_monitor/skills/rcm-release-driver/SKILL.md`(`:95` 의 `--abort` 문장) · `tests/test_ci_connect_watch.py`(argv 단언 다섯 `:311` `:330` `:671` `:1058` `:1139` 고침, RQ68 · RQ72 시험 더함) · `tests/test_pairing_worker_e2e.py`(RQ37 (f) 시험 하나 더함) · `tests/conftest.py`(`_follow_isolation` 이 `RCM_LABEL` 을 지운다) · `docs/commands.md` · `docs/commands.ko.md` · `docs/usage.md` · `docs/usage.ko.md`(취소 · 내 잡 문단) · `docs/configuration.md`(`:3360` 의 `RCM_LABEL`) · `README.md` · `README.ko.md`(표의 `rcm jobs --mine` 줄을 고칠 때만, 둘 같이) · `CHANGELOG.md` · `scripts/mutcheck.py` |
| PR3 | `tests/test_cli_preset_keys_m15.py`(새) · `tests/test_skills_refresh_m15.py`(새) · `tests/test_docs_keys_m15.py`(새) | `cli.py`(`cmd_presets`, `cmd_skills` 와 그 docstring · 끝줄, `SKILL_PROJECT_COPIES`, 파서의 `--keys` · `--json` 배타 묶음) · `skills/rcm-connect/SKILL.md` · `docs/commands.md` · `docs/commands.ko.md` · `CHANGELOG.md` · `scripts/mutcheck.py` |
| PR4 | `tests/test_logs_paths_m15.py`(새) · `tests/test_docs_logs_m15.py`(새) | `remote_worker.py`(`_materialize` 의 `observer=None` 인자와 그 호출) · `rust/rcmw/src/worker.rs`(`materialize_git` 의 `o: &Arc<Observed>` 인자, 그 호출, 로그 닫개, `rw17_worker_b_…` 의 `:7324` 단언, `rw17_worker_c_…` 둘의 단언 더함) · `cli.py`(`cmd_logs`) · `docs/commands.md` · `docs/commands.ko.md` · `CHANGELOG.md` · `scripts/mutcheck.py`. `tests/test_tree_cache_m11.py` 는 고치지 않는다(F50) |
| PR5 | `tests/web/machines_group_m15.test.js`(새) | `web/app.js`(`groupMachineRows`, `renderMachines`, 내보내기) · `web/i18n.js`(네 낱말 × 두 언어) · `web/style.css`(표지, 필요하면) · `tests/test_web_browser.py`(시험 둘 더함) · `CHANGELOG.md` · `scripts/mutcheck.py` |
| PR6 | `tests/test_docs_parallel_ports_m15.py`(새) · `tests/test_ports_and_floor_m15.py`(새) | `docs/usage.md` · `docs/usage.ko.md` · `docs/commands.md` · `docs/commands.ko.md` · `CHANGELOG.md` |
| PR7 | — | `src/remote_ci_monitor/__init__.py` · `rust/rcmw/Cargo.toml` · `rust/Cargo.lock` · `CHANGELOG.md` · `examples/install/rcm-install.sh`(표식, CONTRIBUTING 대로) |

문서를 읽는 시험 파일은 `tests/test_docs_*.py` 꼴로 이름을 지었다. 그래서 `tests/doc_readers.txt` 에 줄을 더하지 않는다. `tests/test_examples.py` 는 이미 `tests/doc_readers.txt` 에 있다(F46). `tests/test_ports_and_floor_m15.py`, `tests/test_notify_inputs_m15.py`, 그리고 `tests/test_web_browser.py` 에 더하는 시험은 문서를 읽지 않는다. `tests/test_release_driver_cancel_m15.py` 와 `tests/test_pairing_worker_e2e.py` 에 더하는 시험도 문서를 읽지 않는다(`src/…/SKILL.md` 는 `tests/conftest.py:515-524` 의 「문서」가 아니다).

`examples/` 의 `server.toml` · `client.toml` · `worker.toml` 을 고치는 PR 은 `src/remote_ci_monitor/templates/` 의 같은 이름 파일을 같은 바이트로 고친다(`tests/test_packaging.py:25`, `:57-63`). 이 명세에서는 PR1 의 `server.toml` 하나다.

머지 차례는 PR0, PR2, PR1, PR5, PR3, PR4, PR6, PR7 이다. 물결 2 의 시작 차례는 머지 차례와 같고 위 첫 문단의 규칙을 따른다. Q11 은 a 로 확정되었다(2026-12-16). PR0 은 Q11 을 포함한 결정 페이지의 답을 §11 에 옮긴 뒤 머지한다. 더하기만 하는 변경이라도 글자가 겹쳐 충돌할 수 있다. 그래서 PR 마다 머지하기 전에 지금의 `origin/dev` 를 자기 브랜치에 합치고 그 head 에서 `rcm/ci` 를 다시 받는다. 합치는 일은 메인 세션이 하고 rebase 는 하지 않는다.

PR4 는 `rust/` 를 고치므로 `rcm/ci` 가 Rust 시험을 돌린다. PR1 의 Rust e2e(RQ59)도 rcm-ci 에서는 건너뛰지 않는다(`RCM_REQUIRE_RUST=1`, F55). 둘 다 예상한 일이다.

## 6. 진행 체크리스트

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 1 | 결정 페이지 답(Q11 포함)을 §11 에 옮김 · 명세 PR 머지 · PLAN.md 머리 줄 v2.23, M15 항목, 122 · 178 · 503 · 770 · 811 · 876 줄 | PR0 | — | 끝 (#386) |
| 2 | `max_length` 설정 키와 검증, 입력 길이 합 검사(`listing_json` 65536), `duration_key_inputs` 검사, 예시 파일과 템플릿 `server.toml`(같은 바이트, 입력 키 설명 줄), `docs/configuration.md`(되돌리기 · `pattern` 주의 포함) (RQ33 · RQ38 · RQ49) | PR1 | 1 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 3 | 입력 검증 · `/api/status` 키(bool · int 는 null) · 클라이언트 읽기 · 판 섞임 · 본문 한도 (RQ1 · RQ2 · RQ4 · RQ5 · RQ34 · RQ46) | PR1 | 2 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 4 | 알림 훅 `RCM_INPUTS` 64 KiB · 빈 값 · 글자 정리 그대로 (RQ57) | PR1 | 2 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 5 | 세 실행 경로의 입력 환경(astral 글자 포함), 상태 문서 크기 · 줄 길이 · 390px (RQ3 · RQ6 · RQ58 · RQ59 · RQ60 · RQ61) | PR1 | 3 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 6 | 세션 기록(`session_label`), `RCM_LABEL` 의 `--mine`, 취소 보호, `--any-requester`, 주인 확인 실패(404 밖 4xx 는 2, 짝지은 클라이언트의 J2 는 2, 닿지 않음 · 5xx 는 3), 이름표 그대로 · 빈 값 · 사슬 · 기록이 사라진 잡 · 두 번째 취소, `tests/conftest.py` 의 `RCM_LABEL` 격리 (RQ7 · RQ8 · RQ9 · RQ10 · RQ37 · RQ42 · RQ43 · RQ44 · RQ48 · RQ51 · RQ52 · RQ53 · RQ55) | PR2 | 1 | 끝 (#387) |
| 7 | 세션의 비밀 먼저 고르기, 비밀을 직접 준 취소, 감시기 템플릿과 릴리스 드라이버 템플릿의 `--any-requester` · 종료 코드 · 옛 rcm 폴백, 감시기의 실패 줄과 다시 하기(세 자리), 드라이버의 끝난 잡 · `--abort` 실패 (RQ50 · RQ54 · RQ56 · RQ68 · RQ71 · RQ72) | PR2 | 6 | 끝 (#387) |
| 8 | `rcm jobs` 전체 ref, 문서와 한국어 거울(종료 코드 · 두 번째 취소 포함), `docs/configuration.md` 의 `RCM_LABEL` (RQ11 · RQ39) | PR2 | 1 | 끝 (#387) |
| 9 | 웹 머신 절 묶기 · 낱말 · node 시험 · 브라우저 시험 (RQ24 · RQ25 · RQ35 · RQ62 · RQ63) | PR5 | 1 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 10 | `rcm presets --keys`, 개발 설치 거절, `--json` 과 배타 (RQ12 · RQ13 · RQ14 · RQ45) | PR3 | PR1 · PR2 머지, 짓는 PR 셋 미만 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 11 | `rcm skills install` 의 사본 갱신(경로 `lstat` · `.bak` 이름 고르기 · 권한 `0o777` · 실패 때 임시 파일 지우기 · 보통 파일이 아닌 경로의 끝줄) · docstring · include 이름 불일치 잠금 · 한국어 거울 (RQ15 · RQ16 · RQ40 · RQ69 · RQ70) | PR3 | 10 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 12 | 원격 워커 두 구현의 자재화 줄 전송, Rust 시험 단언 고침 · 자격 시험, `rcm logs` 끝까지 읽기와 멈춤 조건, 찾기 줄 잠금, 한국어 거울 (RQ17 · RQ18 · RQ31 · RQ32 · RQ41 · RQ64 · RQ65 · RQ66 · RQ67) | PR4 | PR2 머지, 짓는 PR 셋 미만 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 13 | 병렬 포트 문서 · 하한 문서(영어 · 한국어) · 그 시험 (RQ19 · RQ20 · RQ21 · RQ47). `git diff --stat origin/dev...HEAD -- src/` 가 비어 있음을 P3 검토가 확인 | PR6 | PR2 머지, 짓는 PR 셋 미만 | 구현 · 격리 검증 끝, 통합 PR 의 rcm/ci 대기 |
| 14 | 1.0.1 판 올림 · CHANGELOG · 설치 표식 | PR7 | 2~13 | 대기 |
| 15 | dev → main · 태그 · 운영 반영(오너 승인 Q12) | PR7 | 14 | 대기 |
| 16 | CJ25 실기 (RQ30) | PR7 | 15 | 대기 |
| 17 | 요청 10: M16 명세를 연다(`workplan` 스킬, 새 브랜치 · 워크트리, §4.9 뼈대에서 시작). Q11 = a 확정 2026-12-16 | 별도 명세 PR(M16) | 15 뒤 | 대기 |

## 7. 시험 계획

이 표는 `scenario-author` 의 표(`.verify/handoff/m15/scenarios-RQ.md`)로 만들었다. 작성자가 `undecided (owner)` 로 둔 칸은 모두 §11.1 의 기본값으로 채웠다. 오너가 2026-12-16 에 모두 기본값으로 답했다. 뺀 행과 옮긴 행은 §12 에 있다(RQ22, RQ23, RQ26~RQ29). 1판에서 RQ31~RQ35 와 RQ37 을, 2판에서 RQ38~RQ48 을, 3판에서 RQ49~RQ67 을, 4판에서 RQ68~RQ70 을, 5판에서 RQ71 · RQ72 를 더했다. RQ36 은 쓰지 않는다.

「어디서」 칸의 「단위」는 pytest 단위 시험이다. 「단위(대역)」는 요청을 기록하는 대역 HTTP 서버를 상대로 도는 pytest 다. 「e2e」는 실제 서버를 띄우는 pytest 이고 `tests/test_e2e_worker.py` 의 `Stack` 을 쓴다. 「e2e(Rust)」는 Rust `rcmw` 를 쓰는 e2e pytest 다. `rust_tool.AVAILABLE` 이 거짓이면 건너뛰지만 rcm-ci 에서는 건너뛰지 않는다(F55). 「브라우저」는 `tests/test_web_browser.py` 의 Chrome 시험 장치다. 「node」는 `node --test tests/web/…`, 「cargo」는 `cargo test --locked` 다. node 와 cargo 행은 pytest 하나가 그 실행 결과를 행 태그로 확인한다. `tests/test_here_route_m12.py:339-370` 이 쓰는 방식이다(F55). e2e 행의 「요청 기록」은 시험이 클라이언트의 `_request`(`client.py:1983`)를 감싸 `/api/jobs/N…` 호출마다 메서드와 경로, 그리고 본문을 적는 것이다. 「단위(셸)」은 셸 템플릿을 `bash` 로 실제로 돌리는 pytest 다(가짜 `gh` · 가짜 rcm · 로컬 bare 저장소, 네트워크 없음). 「(POSIX)」는 심볼릭 링크와 권한 비트를 쓰는 행이라 POSIX 에서만 뜻이 있다는 표시다(F72). rcm-ci 는 POSIX 에서 돈다.

**「기준 커밋과 같다」의 뜻.** 그렇게 적힌 행(RQ8, RQ10, RQ11, RQ14, RQ21, RQ31, RQ34, RQ47, RQ52, RQ56, RQ57 a)의 기대값은 시험 파일 안에 상수로 적는다. 요청 목록이면 `(메서드, 경로)` 의 목록이고 출력이면 바이트다. 구현하는 쪽이 기준 커밋 `1507f981` 에서 같은 입력으로 한 번 얻어 적는다. 시험이 기준 커밋을 돌리지는 않는다. RQ25(live)는 1.0.0 빌드의 출력을 시험 서버에서 받아 `cmp` 한다.

e2e 행은 서버가 받은 것으로 단언한다. 그러면 `RCM_TEST_WORKER_IMPL=rust`(rcm-ci 가 돌리지 않는 판)에서도 같은 행이 돈다(F68). 파이썬 워커의 내부를 들여다보는 시험이 생기면 그 시험을 `tests/conftest.py` 의 `RUST_REPLACED` 에 Rust 짝(RQ59 · RQ67)과 함께 적는다.

`(live)` 가 붙은 행은 시험 서버에서 실기로 증명한다(`test-server.md`). `(live)` 행마다 같은 장치를 pytest 로 잠그는 짝 행이 있다. RQ3 은 RQ58 · RQ59, RQ6 은 RQ60 · RQ61, RQ17 은 RQ64 · RQ32, RQ24 는 RQ62 · RQ35, RQ25 는 RQ63 이 짝이다. 짝이 없는 행은 RQ30 하나다. 1.0.0 과 1.0.1 의 릴리스 빌드 두 개가 있어야 하는 행이고, 따라가기 동작 자체는 `tests/test_follow_cli.py` 가 잠근다.

하류의 이름은 쓰지 않는다. 시험의 프리셋 이름과 입력 이름은 `p`, `chunks`, `gate`, `sleepy` 다.

<!-- scenario-prefix: RQ -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| RQ1 | 프리셋 `p` 의 입력 `chunks` 가 `max_length = 4096` 을 선언했다. 쉼표로 이은 4096자 값을 `rcm run p -f chunks=<값>` 으로 내고, 4097자 값도 낸다. 같은 값을 `rcm eta p -f` 와 웹 「다시 돌리기」(`POST /jobs/{id}/run-again`)로도 낸다. | 4096자: 잡이 하나 생기고 잡이 받은 `RCM_INPUT_CHUNKS` 가 낸 값과 바이트까지 같다. 4097자: 종료 2, stderr 에 `preset 'p' input 'chunks': value longer than 4096 characters`, 잡 0개. eta 와 다시 돌리기도 4096자를 받는다. | e2e | PR1 |
| RQ2 | `max_length` 를 선언하지 않은 입력에 257자를 낸다. `listing_json` 의 상한도 본다. 판이 섞인다: `/api/status` 에 `max_length` 가 없는 문서(옛 서버)를 새 클라이언트가 읽고 긴 값을 낸다. | 선언 없는 입력은 종료 2 이고 문구는 `value longer than 256 characters` 그대로다. `listing_json` 은 65536 그대로다. 옛 서버 문서에서는 클라이언트가 256 으로 먼저 거절하고 요청을 보내지 않는다(대역 서버의 `POST /api/jobs` 0회). 입력 문서의 기존 키 여섯은 그대로 있다(포함 검사). | 단위 | PR1 |
| RQ3 | 4096자 값(한글과 astral 글자 섞음, 예 `😀`)으로 낸 잡을 서버 로컬 레인, Python 원격 워커, Rust `rcmw` 세 길로 돌린다. 프리셋은 `sh -c` 로 값의 바이트 수와 cksum 을 찍는다. | 세 길 모두 찍힌 바이트 수와 cksum 이 낸 값의 것과 같고 잡은 `succeeded` 다. `Argument list too long` 이 없고 `lost` 가 없다. | 시험 서버 · 워커 둘 (live) | PR1 |
| RQ4 | `max_length = 4096` 입력 하나뿐인 프리셋에 (a) 4바이트 UTF-8 글자(JSON 에서 12바이트) 4096개, (b) `"` 와 `\` 섞인 4096자를 `rcm run` 으로 낸다. (c) `max_length` 선언이 없고 string 입력이 22개인 프리셋에 입력마다 4바이트 UTF-8 글자 256개를 넣어 `rcm run` 으로 낸다(값만 22 × 256 × 12 = 67,584 바이트). (d) 본문이 64 KiB 를 넘는 요청을 `curl` 로 직접 보낸다. | (a) · (b) 잡이 생긴다(본문 한도에 걸리지 않는다). (c) `rcm run` 이 종료 2 이고 stderr 에 `submit failed:` 가 있으며 잡 0개다(413 은 `cli.py:1379` 의 거절 목록). (d) 413 `JSON body larger than 65536 bytes`, 잡 0개, 서버 로그에 traceback 이 없다. | e2e | PR1 |
| RQ5 | 4096자 값 둘이 256자 뒤에서만 다르다. 같은 프리셋 · 같은 소스로 `--no-wait` 두 번 낸다. 같은 값 둘도 낸다. | 다른 값 둘은 합류도 재사용도 없이 잡 둘이 서고 각 잡의 `inputs.chunks` 가 제 값이다. 같은 값 둘은 오늘처럼 합류한다(응답 `joined`). | e2e | PR1 |
| RQ6 | 4096자 입력을 가진 잡 20개가 큐와 최근 목록에 있다. | `GET /api/status` 가 200 이고 크기가 잡 20개 × 4096자에 오늘 크기를 더한 것 안이다. `rcm jobs` 와 `rcm top` 의 줄 길이는 입력 때문에 늘지 않는다. 웹이 390px 에서 `scrollWidth` 390 이하이고 오류 수집기가 비어 있다. | 시험 서버 · CDP (live) | PR1 |
| RQ7 | 같은 Mac · 같은 토큰 · 같은 상태 파일에서 세션 A(`RCM_LABEL=a`)와 B(`RCM_LABEL=b`)가 서로 다른 트리로 `rcm run … --no-wait` 를 한 번씩 낸다. 각 세션에서 `rcm jobs --mine --json` 을 본다. | A 의 목록에는 A 가 낸 잡만, B 의 목록에는 B 가 낸 잡만 있고 두 id 집합은 서로소다. | e2e | PR2 |
| RQ8 | `RCM_LABEL` 이 없는 세션이 `rcm jobs --mine` 과 `rcm jobs --mine --json` 을 쓴다. client.toml 에 `label` 이 있는 경우도 본다. | 오늘과 같다: 같은 토큰으로 낸 잡과 합류한 잡이 나오고 종료 0 이다. 같은 대역 입력의 출력이 시험에 적힌 기준 커밋의 출력과 바이트 같다. | 단위 | PR2 |
| RQ9 | (irreversible) 같은 토큰 · 같은 상태 파일. 세션 B(`RCM_LABEL=b`)가 낸 `running` 잡 #N 이 있다(상태 파일에 B 의 `cancel_job` 항목, `session_label = "b"`). 세션 A(`RCM_LABEL=a`)가 `rcm cancel N` 을 하고, 이어서 `rcm cancel N --any-requester` 를 한다. | 첫 명령: 종료 2, stderr 에 `#N` 과 두 이름표, `POST /api/jobs/N/cancel` 0회(요청 기록), 잡은 `running` 이고 `cancel` 키가 null 이다. 둘째 명령: 취소가 가고 잡이 `cancelling` 이 된다. | e2e | PR2 |
| RQ10 | `RCM_LABEL` 없이 다섯 길로 취소한다: (1) 상태 파일에 이 토큰의 비밀이 있는 자기 잡, (2) 상태 파일에 있는 `--submission-id`, (3) `--cancel-token`, (4) admin 토큰이 다른 토큰의 잡(상태 파일 항목 없음), (5) `cancel_requires_submission_token = true` 서버에 비밀 없이. 잡 경로 요청을 기록한다. | (1) · (2) · (3) 은 `POST /api/jobs/N/cancel` 하나뿐이다(`GET` 0회). (4) · (5) 는 기준 커밋의 `_chain_root`(`cli.py:2047`)가 하는 `GET /api/jobs/N?tail=0` 하나 뒤 `POST` 하나다. 다섯 모두 종료 코드 · stdout 의 응답 JSON 한 줄 · (5) 의 403 `cancel_token_required` · (1)(2) 의 상태 파일 항목 삭제가 시험에 적힌 기준 커밋의 값과 같다. | e2e | PR2 |
| RQ11 | 40자가 넘는 브랜치 · ref(한글 포함)로 낸 잡과 짧은 이름의 잡을 `rcm jobs` 로 보고 `rcm top` 도 본다. | `rcm jobs` 줄에 전체 ref 가 `…` 없이 있다(`grep -F` 1건). 짧은 이름 줄은 시험에 적힌 기준 커밋의 출력과 바이트 같다. `rcm top` 은 32자에서 자르는 오늘 출력 그대로다. | 단위 | PR2 |
| RQ12 | 시험은 `follow.install_kind` 를 `"wheel"` 로 바꿔 끼우고 `follow.current_state()` 는 None 으로 둔다(시험 프로세스는 editable 설치라서, §4.3). 서버와 같은 판에서 `rcm presets --keys` 를 돌린다. 낸 키마다 그 키를 쓴 프리셋 하나를 담은 설정을 만들어 `rcm check --config` 에 먹인다. 목록에 없는 키 하나도 먹인다. | 종료 0, stdout 은 JSON 하나이고 `preset_keys` 가 `config._PRESET_KEYS` 와, `input_keys` 가 `_INPUT_KEYS` 와 같다(집합 비교, `max_length` 포함). 낸 키를 쓴 설정의 출력에는 `unknown key(s)` 가 없다(값이 맞지 않아 나는 다른 오류는 이 행이 보지 않는다). 없는 키는 `unknown key(s)` 로 거절된다. | 단위 | PR3 |
| RQ13 | 클라이언트 판이 서버 판과 다르다(`--no-follow` 로 1.0.1 클라이언트가 1.0.0 서버에). `/api/health` 에 `version` 이 없는 서버도 본다. | 둘 다 종료 2, stdout 은 빈 문자열, stderr 가 두 판을 말한다(없으면 모른다고). 클라이언트 자기 목록을 찍지 않는다. | 단위(대역) | PR3 |
| RQ14 | 기존 `rcm presets --json` 과 평문 `rcm presets` 를 쓴다(non-regression). 프리셋이 없는 서버도 본다. | `--json` 최상위는 배열이고 원소의 기존 키 · 값이 같다(새 키 `max_length` 만 더해짐). 평문 줄은 시험에 적힌 기준 커밋 출력과 바이트 같고 종료 0. 프리셋이 없으면 `no presets configured on the server`. | 단위 | PR3 |
| RQ15 | 프로젝트에 `scripts/rcm/rcm_candidate.py` 가 (a) 없다, (b) 패키지 사본과 같다, (c) 표식 있는 옛 사본이다, (d) 표식 없이 다르다. 각각 `rcm skills install --into <폴더>` 를 하고 (d) 는 `--force` 도 한다. 갱신된 사본으로 `include` 가 있는 `server.toml` 과 같은 이름의 `--presets` 파일에 `--check` 를 돌린다. | (a) 파일이 생기지 않는다. (b) `kept` 줄. (c) `updated` 줄이 `scripts/rcm/rcm_candidate.py.bak` 를 말하고, 사본이 패키지 사본과 바이트 같고 그 `.bak` 가 옛 바이트다. (d) `skipped … (differs; use --force to overwrite)` 와 종료 1, `--force` 뒤 바이트 같고 `.bak` 가 옛 바이트다. 갱신된 사본의 `--check` 는 종료 0 이고 후보 폴더에 파일 둘, `--selftest` 종료 0. | 단위 | PR3 |
| RQ16 | `server.toml` 에 `include` 가 있고 프리셋 파일 이름이 포함 파일 이름과 다르며 같은 이름의 프리셋이 포함 파일에 이미 있다. `--into` 없이 도우미를 돌린다. | 0 이 아닌 종료, stderr 에 `defined in both` 와 `pass --into <entry>` 안내, 후보 파일은 쓰이지 않는다. `--into <entry>` 를 주면 종료 0 이고 만든 후보를 `rcm check --config` 가 받는다. | 단위 | PR3 |
| RQ17 | 끝난 git_ref 잡과 tree 잡의 로그를 모든 길로 받는다: `rcm run` 이 흘린 stdout, `rcm logs N --follow`, 끝난 뒤 `rcm logs N` 두 번, 서버 파일 `jobs/N/log.txt`. git_ref 잡은 서버 로컬 레인과 원격 워커(Python, Rust)가 각각 돈 것이다. | 길마다 넷이 바이트 같다. git_ref 잡은 세 실행 길 모두 첫 줄이 `[rcm] fetching` 이고 스크립트 출력 앞에 `[rcm] checked out <sha7>` 이 한 번 있다. tree 잡에는 `[rcm]` 줄이 생기지 않는다. | 시험 서버 · 워커 둘 (live) | PR4 |
| RQ18 | `server = "auto"` 로 서버를 찾는 클라이언트가 `rcm logs N`, `rcm run`, `rcm jobs` 를 돌린다. 로그가 불완전한 잡과 재사용 잡(`log_reused`)도 본다. | `server: found <이름> (<ip:port>) on this network` 는 stderr 에만, 프로세스당 한 번 나온다. `rcm logs N` 의 stdout 은 로그 바이트뿐이다. 불완전 안내 줄은 stderr 다. 재사용 잡은 종료 2 와 기존 문구 그대로다. | 단위(가짜 discover) | PR4 |
| RQ19 | lanes=2 서버에서 두 잡이 같은 고정 포트에 bind 하고 20초 잔다. | 먼저 bind 한 잡은 `succeeded`, 늦은 잡은 `failed` 이고 `exit_code` 가 프로그램의 종료 코드이며 `lost` 가 아니다. `Address already in use` 줄이 늦은 잡의 로그에 있다. 두 잡의 `RCM_JOB_ID` 가 서로 다르다. | e2e | PR6 |
| RQ20 | 문서를 읽는다. | `docs/usage.md` 와 `docs/usage.ko.md` 에 병렬 잡과 고정 포트 문단이 있고 둘 다 「포트 0」(영어 `port 0`)과 `concurrency_scope = "host"` 를 말한다. `docs/commands.md` 와 `docs/commands.ko.md` 의 `rcm check` 절이 둘 다 `min_client_version` 과 결정 83 의 까닭(와이어가 깨질 때만 오른다)을 말한다. | 단위(`tests/test_docs_*`) | PR6 |
| RQ21 | 대역 health 의 `min_client_version = F`, 서버 판은 클라이언트보다 높다. 클라이언트 판이 F 바로 아래 · F · F 위다. `rcm check --json` 의 `client` 줄과 종료를 본다. | F 아래: `client` 줄이 `fail` 이고 글이 `older` 를 담으며 `below min client` 는 없다, 종료 1. F 와 F 위: `client` 줄이 `warn` 이고 `older` 를 담으며 그 줄 때문에 종료 1 이 나지 않는다. 셋 다 기준 커밋의 `_client_row`(`cli.py:848-857`)와 같은 결과다(시험에 적힌 값). | 단위(대역) | PR6 |
| RQ24 | 같은 `host_key` 인 서버 `@local` 과 원격 워커 하나, 다른 `host_key` 의 워커 하나, `host_key` 를 보내지 않는 워커 하나(서버가 `worker:<이름>` 을 준다, F67)를 한 서버에 둔다. 웹 큐 화면의 머신 절을 연다. | 머리 글이 `컴퓨터 3대 · 워커 4개`(영어 `3 computers · 4 workers`)다. 같은 컴퓨터의 두 줄이 붙어 있고 둘째 줄에 「같은 컴퓨터」 표지가 있다. `host_key` 를 보내지 않은 워커는 혼자 센다. 오류 수집기가 비어 있다. | 시험 서버 · CDP (live) | PR5 |
| RQ25 | 묶인 워커 한쪽을 `kill -9` 로 `down` 으로 만든다. `GET /api/machines`, `rcm machines`, `rcm recheck <id>` 를 본다. | 묶인 줄 가운데 `down` 줄이 그대로 보이고 `down` 표지가 있다. `/api/machines` 문서와 `rcm machines` 출력은 1.0.0 빌드의 것과 같은 모양이다(포함 검사 · 표 `cmp`). 점검이 있는 머신 줄마다 다시 점검 버튼이 하나씩 있다(admin). | 시험 서버 · CDP (live) | PR5 |
| RQ30 | 1.0.0 빌드와 1.0.1 빌드로 시험 서버를 각각 띄운다. (a) 1.0.1 클라이언트가 1.0.0 서버에, (b) 1.0.0 클라이언트가 1.0.1 서버에 `rcm check --preset X --json` 을 낸다. 전제: `__version__`, `rust/rcmw/Cargo.toml`, `/api/health.version` 이 1.0.1. | (a) `rcm: following server v1.0.0` 한 번 뒤 argparse 오류로 종료 2, stdout 에 JSON 이 없다. `--no-follow` 면 플래그가 돈다. (b) 따라간 클라이언트에서 플래그가 돌고 `check_version: 1` 문서 하나, 종료 0 또는 1. | 시험 서버 둘 (live) | PR7 |
| RQ31 | 끝난 잡의 서버 로그가 4 MiB + 1 KiB 다. `rcm logs N`(`--follow` 없이)을 돌린다. 4 MiB 아래인 로그와 빈 로그도 본다. | stdout 바이트가 서버 파일과 같고(4 MiB 에서 끊기지 않는다) 종료 0 이다. 작은 로그는 요청 한 번 더(빈 읽기)로 끝나고 출력은 시험에 적힌 기준 커밋의 출력과 같다. | e2e | PR4 |
| RQ32 | git_ref 잡을 Python 원격 워커와 Rust `rcmw` 가 각각 돈다(대역 서버가 받은 로그 조각을 모은다). | 서버가 받은 로그가 `[rcm] fetching <ref> from <repo>` 로 시작하고 스크립트 출력 앞에 `[rcm] checked out <sha7>` 이 있다. 워커 쪽 파일 `jobs/<N>/log.txt` 에도 같은 줄이 있다(오늘처럼). | e2e(Python) · cargo(Rust) | PR4 |
| RQ33 | 설정의 `max_length`: 0, 4097, `true`, `"10"`, choice 입력에 둠, 기본값이 그보다 김, 한 프리셋에서 선언 둘의 합 4097, `max_length = 4096` 입력 하나와 선언 없는 string 입력 하나(256 으로 세어 4352), `max_length = 64` 입력 하나와 선언 없는 `listing_json` 입력 하나(65536 으로 세어 65600), `duration_key_inputs` 가 `max_length` 300 인 입력을 가리킴. 그리고 정상 값 1 과 4096, 선언이 하나도 없고 string 입력이 20개인 프리셋. | 잘못된 열 가지는 서버 시작과 `rcm check --config` 가 실패하고 오류에 프리셋 이름과 `max_length`(또는 `duration_key_inputs`)가 들어간다. `listing_json` 경우의 오류는 `65600` 과 `listing_json 65536` 을 담는다. 1 과 4096 은 받는다. 선언이 없는 프리셋은 입력 수와 무관하게 오늘처럼 받는다. | 단위 | PR1 |
| RQ34 | `max_length` 를 선언한 string 입력, 선언 없는 string 입력, choice 입력, `listing_json` 입력, bool 입력, int 입력을 가진 서버의 `/api/status` 를 읽고 그 문서로 `preset_from_json` 을 부른다. | 문서의 `max_length` 가 차례로 선언값 · 256 · 256 · 65536 · null · null 이고 `schema_version` 은 1 이다. `preset_from_json` 의 `InputSpec.max_length` 가 문서 값과 같고(null 은 None), bool · int 값의 검사 결과는 시험에 적힌 기준 커밋의 결과와 같다. 키가 없는 문서는 오늘의 규칙(256, `listing_json` 은 65536)이다. | 단위 | PR1 |
| RQ35 | 순수 함수 `groupMachineRows` 에 머신 넷(`host_key` 같은 둘, 다른 하나, null 하나)과 머신 하나 · 없음을 준다. | 같은 열쇠 둘이 붙고 둘째만 `sameComputer` 다. 컴퓨터 수 3 · 워커 수 4, 하나면 1 · 1, 없으면 0 · 0. null 열쇠 둘은 서로 묶이지 않는다. | node | PR5 |
| RQ37 | (irreversible) `RCM_LABEL=a` 인 세션이 `rcm cancel N` 을 하는데 주인 확인 GET 이 (a) 연결 거부, (b) 500, (c) 404, (d) 401, (e) 403 을 받는다. (f) 짝지은 클라이언트(`paired_client_toml`)가 위장 coordinator 의 `/pair/hello`(`impostor_hello`)를 만난다(`tests/test_pairing_worker_e2e.py` 의 장치). | (a) · (b) 종료 3. (d) · (e) 종료 2. 넷 모두 stderr 가 잡의 주인을 확인하지 못했다고 말하고 `nothing was sent` 를 담으며 취소 요청 0회다. (c) 취소 요청이 오늘처럼 가고 서버의 404 로 종료 2. (f) 종료 2, stderr 에 `could not prove it is the coordinator` 와 `nothing was sent` 가 있고 `retrying` 은 없다. 토큰이 실린 요청이 0개다(`rec.with_authorization() == []`). | 단위(대역) · (f) 는 `tests/test_pairing_worker_e2e.py` | PR2 |
| RQ38 | `examples/server.toml` 을 `load_server_config` 로 읽고, `src/remote_ci_monitor/templates/server.toml` 과 바이트를 견준다. | 프리셋 `qa-smoke` 의 입력 `device` 가 `max_length == 64` 이고, 예시 파일 전체가 오류 없이 읽힌다(입력 길이 합 검사 통과). 입력 키 설명 줄에 `max_length` 가 있다. 두 파일이 바이트 같다(`tests/test_packaging.py::test_template_matches_the_example_byte_for_byte[server.toml]` 이 초록). | 단위(`tests/test_examples.py`) | PR1 |
| RQ39 | `docs/commands.md`, `docs/commands.ko.md`, `docs/configuration.md` 를 읽는다. | 앞의 두 파일 모두 `rcm cancel` 의 `--any-requester` 와 `RCM_LABEL` 의 세션 뜻(이름표 또는 이 머신의 세션 기록)을 말하고, `RCM_LABEL` 이 120자를 넘으면 서버가 제출을 거절한다고 말한다. 두 파일 모두 `rcm cancel` 의 종료 코드(세션의 잡이 아님 · 주인 확인의 401 · 403 은 2, 닿지 않음 · 5xx 는 3)와, 한 번 취소한 잡을 다시 보내려면 `--any-requester` 를 준다는 것을 말한다. `docs/configuration.md` 의 `RCM_LABEL` 문단도 세션 뜻과 120자를 말한다. | 단위(`tests/test_docs_*`) | PR2 |
| RQ40 | `docs/commands.md` 와 `docs/commands.ko.md` 를 읽는다. | 두 파일 모두 `rcm presets --keys` 와 그 거절 둘(판이 다름 · 개발 설치), `rcm skills install` 의 `updated` 와 `scripts/rcm/rcm_candidate.py`, 심볼릭 링크 사본은 건너뛰고 `--force` 로도 쓰지 않는다는 것, 서버를 따라가는 rcm 으로 돌리라는 것을 말한다. | 단위(`tests/test_docs_*`) | PR3 |
| RQ41 | `docs/commands.md` 와 `docs/commands.ko.md` 를 읽는다. | 두 파일 모두 `rcm logs` 절에서 stdout 이 잡 로그 바이트 전체뿐이고 서버 찾기 줄은 stderr 라고 말한다. | 단위(`tests/test_docs_*`) | PR4 |
| RQ42 | 세션 A(`RCM_LABEL=a`)가 `rcm run p --by x --no-wait` 로 잡 #N 을 낸다. A 와 B(`RCM_LABEL=b`, 같은 토큰 · 같은 상태 파일)가 각각 `rcm jobs --mine --json` 을 본다. | 잡 #N 의 `requester.label` 은 `x` 다. A 의 목록에 #N 이 있고 B 의 목록에는 없다. 상태 파일의 #N 항목에 `session_label` 이 `a` 다. | e2e | PR2 |
| RQ43 | (irreversible) RQ42 의 세션 A 가 `rcm cancel N` 을 한다(`--any-requester` 없이). 이어서 같은 세션이 `rcm cancel N` 을 한 번 더 한다. | 첫 취소: 요청이 가고 종료 0, 잡이 `cancelling` 또는 `cancelled` 다. stderr 에 거절 문구가 없다. 둘째: 종료 2, stderr 에 `this machine has no record` 와 `--any-requester` 가 있고 `POST` 0회다(첫 취소가 항목을 썼다, F62). | e2e | PR2 |
| RQ44 | 같은 토큰 · 같은 상태 파일. 세션 A(`RCM_LABEL=a`)가 낸 `queued` 잡 #N 과 같은 트리 · 같은 프리셋으로 세션 B(`RCM_LABEL=b`)가 `rcm run --no-wait` 를 낸다. B 가 `rcm jobs --mine --json` 을 본다. | B 의 제출 응답이 `joined` 이고 잡 문서의 `joiners` 는 비어 있다(같은 토큰, `store.py:3327`). B 의 목록에 #N 이 있다. | e2e | PR2 |
| RQ45 | 서버와 같은 판에서 `rcm presets --keys` 를 돌린다. `follow.install_kind()` 가 (a) `editable`, (b) `source`, (c) `wheel` 이고 따라가지 않은 프로세스다. (d) 따라간 프로세스(`followed` 참)도 본다. (e) `rcm presets --keys --json` 을 준다. | (a) · (b) 종료 2, stdout 빈 문자열, stderr 가 설치 종류와 두 판을 말한다. (c) · (d) 종료 0, stdout 이 JSON 하나다. (e) 종료 2, stderr 에 `not allowed with argument`, stdout 빈 문자열, 요청 0회. | 단위(대역) | PR3 |
| RQ46 | 프리셋 `p` 에 `max_length = 3072` 인 `chunks` 와 선언 없는 string 입력 넷이 있다(입력 길이 합 4096). 다섯 입력을 모두 상한까지 4바이트 UTF-8 글자로 채워 `rcm run p` 로 낸다. | 잡이 하나 생기고(413 이 아니다) 시험이 잰 요청 본문이 65536 바이트 아래다. | e2e | PR1 |
| RQ47 | 대역 health 의 `min_client_version = F` 이고 서버 판과 클라이언트 판이 같고 둘 다 F 아래다. `rcm check --json` 의 `client` 줄과 종료를 본다. | `client` 줄이 `fail` 이고 글이 `below min client vF` 를 담는다, 종료 1. 시험에 적힌 기준 커밋의 결과와 같다. | 단위(대역) | PR6 |
| RQ48 | (irreversible) RQ44 의 세션 B 가 `rcm cancel N` 을 한다(`--any-requester` 없이). | 요청이 가고 응답이 `left: true` 이며 종료 0. 잡 #N 은 `cancelling` 이 아니고 제 상태 그대로다. B 의 상태 파일 항목이 지워진다. | e2e | PR2 |
| RQ49 | `docs/configuration.md` 를 읽는다. | 입력 절이 `max_length`, 상한 `4096`, 선언이 있는 프리셋의 입력 길이 합 규칙(선언 없는 string 입력은 `256`, `listing_json` 은 `65536` 으로 센다)을 말하고, 서버를 1.0.0 으로 되돌리기 전에 `max_length` 줄을 지우라고 말하며, 긴 입력의 `pattern` 은 단순하게 두라고 말한다. 알림 절이 `RCM_INPUTS` 는 64 KiB 를 넘으면 빈 값이라고 말한다. | 단위(`tests/test_docs_*`) | PR1 |
| RQ50 | (irreversible) 같은 토큰 · 같은 상태 파일. 세션 A(`RCM_LABEL=a`)가 낸 `running` 잡 #N 에 세션 B(`RCM_LABEL=b`)가 같은 트리로 합류했다(상태 파일에 A 의 `cancel_job` 항목, 그 뒤에 B 의 `leave_submission` 항목). A 가 `rcm cancel N` 을 한다. 잡 경로 요청과 본문을 기록한다. | `POST /api/jobs/N/cancel` 본문의 `cancel_token` 이 A 의 항목 값이다. 응답에 `left` 가 참이 아니고 잡이 `cancelling` 또는 `cancelled`, 종료 0. 상태 파일에서 A 의 항목은 지워지고 B 의 항목은 남는다. | e2e | PR2 |
| RQ51 | 세션이 `RCM_LABEL=" a"`(앞에 공백 하나)로 `--by` 없이 잡 #N 을 내고 같은 값으로 `rcm jobs --mine --json` 을 본다. 이어서 `RCM_LABEL="a"` 인 세션이 같은 토큰 · 같은 상태 파일로 본다. | 첫 목록에 #N 이 있고 잡의 `requester.label` 이 `" a"` 다. 둘째 목록에는 #N 이 없다. | e2e | PR2 |
| RQ52 | `RCM_LABEL=""`(빈 값)인 세션이 `rcm jobs --mine` 을 보고, 상태 파일에 이 토큰의 항목이 있는 자기 잡을 `rcm cancel N` 한다. 잡 경로 요청을 기록한다. | `--mine` 출력이 `RCM_LABEL` 이 없을 때의 출력과 바이트 같다. 취소의 잡 경로 요청은 `POST` 하나뿐이다(`GET` 0회, RQ10 (1) 과 같은 목록). | 단위(대역) | PR2 |
| RQ53 | 세션 A(`RCM_LABEL=a`)가 `retry` 가 있는 프리셋으로 `--by x` 를 붙여 잡 #N 을 낸다. #N 이 실패해 다시 시도 #M(`chain_id = N`)이 선다. A 의 상태 파일에는 #N 항목만 있다. A 가 `rcm jobs --mine --json` 을 보고 `rcm cancel M` 을 한다. | 목록에 #M 이 있다. 취소는 거절되지 않고 `POST /api/jobs/M/cancel` 본문이 #N 항목의 비밀을 싣는다, 종료 0. | e2e | PR2 |
| RQ54 | (irreversible) 같은 토큰 · 같은 상태 파일. `RCM_LABEL=a` 인 세션이 세션 B 가 낸 잡을 (1) `rcm cancel N --cancel-token <B 의 비밀>`, (2) `rcm cancel N2 --submission-id <B 의 제출 id>`(상태 파일에 있음)로 취소한다. 잡 경로 요청을 기록한다. | 두 경우 모두 거절 문구가 없고 잡 경로 요청은 `POST` 하나뿐이다(`GET` 0회, RQ10 (2) · (3) 과 같은 목록). 두 잡이 `cancelling` 이 된다. | e2e | PR2 |
| RQ55 | RQ48 뒤(세션 B 가 나가 B 의 항목이 지워졌다) B 가 `rcm jobs --mine --json` 을 보고 `rcm cancel N` 을 한다. | 목록에 #N 이 없다. 취소는 종료 2 이고 stderr 에 `this machine has no record` 가 있으며 `POST` 0회다. | e2e | PR2 |
| RQ56 | (irreversible) 상태 파일에 잡 #N 의 같은 지문 항목이 둘 있다: 먼저 쓴 `session_label` 키 없는 `cancel_job` 항목(1.0.0 이 쓴 꼴)과 나중에 쓴 `session_label = "b"` 인 `leave_submission` 항목. 잡의 `requester.label` 은 `a` 다. `RCM_LABEL=a` 인 세션과 `RCM_LABEL` 없는 세션이 각각 `rcm cancel N` 을 한다. | `RCM_LABEL=a`: `POST` 본문의 `cancel_token` 이 키 없는 항목의 값이다. `RCM_LABEL` 없음: 나중 항목(`b`)의 값이 간다(시험에 적힌 기준 커밋의 값과 같다). | 단위(대역) | PR2 |
| RQ57 | 알림 규칙(argv 와 URL)이 있는 서버에서 입력 JSON 이 (a) 4096 바이트 이하, (b) 4096 바이트 초과 64 KiB 이하(4바이트 UTF-8 글자 4096개), (c) 64 KiB 초과인 잡이 끝난다. (d) 값에 DEL(0x7F)이 든 짧은 입력의 잡도 끝난다. 훅이 받은 `RCM_INPUTS` 와 URL 본문을 본다. | (a) `RCM_INPUTS` 가 시험에 적힌 기준 커밋의 값과 바이트 같다. (b) `json.loads(RCM_INPUTS)` 가 잡의 `inputs` 와 같다. (c) `RCM_INPUTS` 가 빈 문자열이다. (d) `RCM_INPUTS` 가 기준 커밋의 값과 바이트 같고(DEL 이 빠진 JSON) `json.loads` 가 된다. 넷 모두 URL 본문의 `job.inputs` 는 잡의 입력 전체다. | 단위 | PR1 |
| RQ58 | 4096자 값(한글과 astral 글자 섞음, astral 글자는 claim JSON 에서 `😀` 같은 짝이 된다)으로 낸 잡을 서버 로컬 레인과 Python 원격 워커(`Stack`)에서 각각 돌린다. 프리셋은 `sh -c` 로 `RCM_INPUT_CHUNKS` 의 바이트 수와 cksum 을 찍는다. | 두 길 모두 찍힌 바이트 수와 cksum 이 낸 값의 UTF-8 바이트의 것과 같고 잡은 `succeeded` 다. | e2e | PR1 |
| RQ59 | RQ58 과 같은 잡(astral 글자 포함)을 Rust `rcmw` 워커가 돈다. | 찍힌 바이트 수와 cksum 이 낸 값의 UTF-8 바이트의 것과 같고(대리 값 짝이 한 글자로 풀렸다, `outbox.rs:412-432`) 잡은 `succeeded` 다. | e2e(Rust) | PR1 |
| RQ60 | e2e 서버의 큐와 최근 목록에 4096자 입력을 가진 잡 20개와, 입력만 짧은 같은 잡 20개가 있다. | `GET /api/status` 가 200 이고 응답 크기가 짧은 입력일 때의 크기에 20 × (4096자 값의 JSON 길이)를 더한 것 이하다. `rcm jobs` 와 `rcm top` 의 줄 길이가 짧은 입력의 같은 잡과 같다. | e2e | PR1 |
| RQ61 | RQ60 과 같은 잡이 있는 서버를 브라우저 시험 장치로 390 px 에서 연다. | `document.documentElement.scrollWidth` 가 390 이하이고 페이지 오류가 없다. | 브라우저 | PR1 |
| RQ62 | 서버 `@local` 과 같은 `host_key` 를 보고하는 원격 워커 하나, 다른 `host_key` 의 워커 하나, `host_key` 를 보내지 않는 워커 하나(서버가 `worker:<이름>` 을 준다)를 워커 프로토콜로 등록한 서버를 브라우저 시험 장치로 열고 머신 절을 본다(영어 · 한국어). | 머리 글이 `3 computers · 4 workers` / `컴퓨터 3대 · 워커 4개` 다. 같은 컴퓨터의 두 줄이 붙어 있고 둘째 줄에만 `same computer` / 「같은 컴퓨터」 표지가 있다. 페이지 오류가 없다. | 브라우저 | PR5 |
| RQ63 | RQ62 에서 묶인 원격 워커의 heartbeat 를 멈춰 `down` 이 되게 하고 admin 으로 머신 절을 본다. | 그 워커의 줄이 묶음 안에 그대로 있고 `down` 표지가 있다. 점검이 있는 머신 줄마다 다시 점검 버튼이 하나씩 있다. | 브라우저 | PR5 |
| RQ64 | git_ref 잡을 서버 로컬 레인과 Python 원격 워커(`Stack`)가 각각 끝까지 돈다. 각 잡의 로그를 `rcm logs N` 두 번, `rcm logs N --follow`, 서버 파일 `jobs/N/log.txt` 로 받는다. | 잡마다 넷이 바이트 같다. 두 잡 모두 첫 줄이 `[rcm] fetching` 이고 스크립트 출력 앞에 `[rcm] checked out <sha7>` 이 한 번 있다. | e2e | PR4 |
| RQ65 | 대역 서버가 `GET /jobs/N/log` 에 (a) `X-RCM-Next-Offset` 머리글 없이 비지 않은 조각을, (b) 첫 응답은 바르게, 두 번째 응답은 요청한 offset 과 같은 `X-RCM-Next-Offset` 으로 비지 않은 조각을 답한다. 그다음 요청부터는 500 을 답한다. `rcm logs N`(`--follow` 없이)을 돌린다. | (a) 요청 1번, (b) 요청 2번 뒤 멈추고 받은 조각을 한 번씩 찍으며 종료 0 이다(500 을 받지 않는다). | 단위(대역) | PR4 |
| RQ66 | Python 원격 워커가 git_ref 잡 둘을 돈다. 하나는 `[[repos]]` URL 에 자격이 박혀 있고(`file://user:<비밀>@localhost/…`, Rust 시험 `worker.rs:7405` 와 같은 꼴) 다른 하나는 `token_file` 의 토큰을 쓴다. 워커가 서버로 보낸 요청을 모두 기록한다. | 서버가 받은 로그에 `[rcm] fetching` 이 있고, 어떤 요청의 줄과 본문에도 두 비밀 값이 없다. | e2e | PR4 |
| RQ67 | Rust 자격 시험 `rw17_worker_c_a_token_file_never_reaches_the_server` 와 `rw17_worker_c_a_credential_in_the_url_never_leaves_git` 를 자재화 줄 전송 뒤에 돌린다. 두 시험에 「서버가 받은 로그에 `[rcm] fetching` 이 있다」는 단언을 더했다. | 두 시험이 통과한다: 서버가 받은 로그에 자재화 줄이 있고 어느 요청에도 비밀이 없다. | cargo | PR4 |
| RQ68 | (irreversible) 감시기 템플릿(`rcm_ci_watch.py`)이 큐에 있는 잡 #12 를 taken-over 로 취소한다(`tests/test_ci_connect_watch.py` 의 h11 준비). 가짜 rcm(`tests/ci_fakes.py`)이 `cancel` 에 (a) 0 과 `{"job_id": 12, "state": "cancelling"}`, (b) 2 와 stderr `rcm: cancel: job #12 is not this session's …`, (c) 처음에는 2 와 `rcm: error: unrecognized arguments: --any-requester`, 다음에는 0, (d) 0 과 `{"job_id": 12, "left": true}` 로 답한다. (e) `RCM_TIMEOUT` 을 0.5 초로 바꿔 끼우고 `cancel` 단계가 5 초 잔다. (f) 잡을 낸 뒤 설정의 rcm 경로를 없는 파일로 바꾼다. | 로그 줄의 사건 부분(`<시각> <repo> ` 뒤)을 통째로 견준다. (a) 가짜 rcm 이 받은 argv 가 `["cancel", "12", "--any-requester"]` 이고 사건이 정확히 `cancel #12 taken-over` 인 줄이 하나 있으며 `cancel #12 failed` 로 시작하는 사건은 없다. (b) 사건이 정확히 `cancel #12 failed (exit 2) taken-over` 인 줄이 하나 있고 사건이 정확히 `cancel #12 taken-over` 인 줄은 없다. (c) argv 가 차례로 `["cancel", "12", "--any-requester"]` 와 `["cancel", "12"]` 이고 사건이 정확히 `cancel #12 taken-over` 인 줄이 하나, `cancel #12 failed` 로 시작하는 사건은 없다. (d) 사건이 정확히 `left join of #12 (job keeps running) taken-over` 인 줄이 있고 `cancel #12` 로 시작하는 사건은 없다(오늘 그대로). (e) `rcm cancel timeout after` 로 시작하는 사건 뒤에 사건이 정확히 `cancel #12 failed (no answer from rcm) taken-over` 인 줄이 있고, 사건이 정확히 `cancel #12 taken-over` 인 줄은 없다. (f) `rcm cancel could not start` 로 시작하는 사건 뒤에 (e) 와 같은 실패 줄이 있고 성공 줄은 없다. | 단위 | PR2 |
| RQ69 | `--into` 폴더에서 (a) `scripts/rcm/rcm_candidate.py` 가 폴더 밖의 표식 있는 파일을 가리키는 심볼릭 링크다, (b) `scripts/rcm` 이 폴더 밖을 가리키는 심볼릭 링크이고 그 안에 표식 있는 옛 사본이 있다, (c) `scripts/rcm/rcm_candidate.py` 가 폴더다. 각각 `rcm skills install --into <폴더>` 와 `rcm skills install --into <폴더> --force` 를 한다. `.claude/skills/` 는 비어 있다. | 여섯 번 모두 `skipped  scripts/rcm/rcm_candidate.py (not a regular file; left as is)` 를 찍고 종료 1 이다. stderr 의 끝줄이 `skills: 1 path(s) are not regular files — left as is; --force does not write through them` 이고 `rerun with --force` 는 stderr 에 없다. 링크가 가리키는 파일과 폴더의 바이트 · 수정 시각이 그대로이고 어디에도 `.bak` 가 생기지 않는다. `.claude/skills/` 아래 복사는 오늘처럼 일어난다. | 단위(POSIX) | PR3 |
| RQ70 | 표식 있는 옛 사본이 권한 0755 이고 곁에 손으로 고친 `rcm_candidate.py.bak` 가 이미 있다. (a) `rcm skills install --into <폴더>` 를 한다. (b) 사본을 다시 옛 바이트(0755)로 되돌린 뒤 한 번 더 한다. (c) 사본을 다시 옛 바이트로 되돌리고, 시험이 `os.replace` 를 `OSError` 를 내는 함수로 바꿔 끼운 뒤 한 번 더 한다. (d) 새 폴더에서 표식 있는 옛 사본의 권한이 0o4755 이고 `.bak` 가 없을 때 한다. | (a) `rcm_candidate.py.bak` 의 바이트가 그대로이고 옛 바이트는 `rcm_candidate.py.bak.1` 에 있으며 `updated` 줄이 그 이름을 말한다. (b) `.bak.2` 가 생기고 `.bak` · `.bak.1` 은 그대로다. 새 사본과 `.bak.1` · `.bak.2` 의 권한이 0755 이고 새 사본은 패키지 사본과 바이트 같다. (c) 종료 2, stderr 에 `cannot write`. 사본의 바이트와 권한이 옛 그대로이고 `.bak.3` 에 옛 바이트가 있으며 `scripts/rcm/` 에 이름이 `.rcm_candidate.py.` 로 시작하는 파일이 없다. (d) 새 사본과 `.bak` 의 권한이 0o755 다(setuid 비트가 없다). | 단위(POSIX) | PR3 |
| RQ71 | (irreversible) 릴리스 드라이버 템플릿(`release_driver.sh`)을 `bash release_driver.sh --build-name 1.0.1 --abort` 로 돌린다. 캐시(`<git-dir>/release-driver/1.0.1.json`)에 `gate_job` 21 · `qa_job` 22 가 있다. 로컬 bare 저장소를 `origin` 으로 둔 git 폴더에서, PATH 의 가짜 `gh`(`auth status` 0), `RELEASE_RCM` 의 가짜 rcm(받은 argv 를 적고 `check` 0, `presets --json` 은 프로파일의 프리셋 이름), `RELEASE_PROFILE_FILE` · `RELEASE_PRESETS_FILE` · `RELEASE_GH_REPO` 로 돈다. 가짜 rcm 의 `cancel` 이 (a) 둘 다 0, (b) #21 에 2 와 stderr `rcm: cancel: job #21 is not this session's …`, #22 에 0, (c) `--any-requester` 가 있으면 2 와 `rcm: error: unrecognized arguments: --any-requester`, 없으면 0, (d) #21 에 2 와 `rcm: cancel failed: job already finished (succeeded)`, #22 에 0 으로 답한다. | (a) argv 에 `cancel 21 --any-requester` 와 `cancel 22 --any-requester` 가 있고, 종료 0, 출력에 `aborted`, 캐시 파일이 지워진다. (b) 종료 3, stderr 에 `could not cancel` 과 `#21` 이 있고 출력에 `aborted` 가 없다. `cancel 22 --any-requester` 도 불렸다. 캐시 파일이 남고 그 `gate_job` 이 21 이다. (c) 잡마다 플래그 있는 argv 뒤에 플래그 없는 argv 가 오고, 종료 0, `aborted`. (d) 종료 0, `aborted`, 캐시 파일이 지워진다. | 단위(셸) | PR2 |
| RQ72 | (irreversible) 가짜 rcm 의 `cancel` 이 처음에는 2(stderr `rcm: cancel: job #12 is not this session's …`), 그다음부터는 0 으로 답한다. 바퀴마다 `rig.run()` 뒤 60초를 넘긴다. 세 자리에서 본다: (a) taken-over(h11 준비), (b) 막힌 사유 `worker_down` 이 120초를 넘어 `unavailable` 을 올림(h10 준비), (c) PR 이 닫혔고 감시 혼자 낸 큐의 잡(`close_pr_after_queued` 준비). 세 경우 모두 잡은 둘째 바퀴까지 `queued` 다. (d) (a) 와 같되 첫 바퀴 뒤 잡이 `cancelled` 로 끝난다. (e) (c) 와 같되 첫 바퀴 뒤 잡이 `running` 이 된다. | (a) · (b) · (c): 첫 바퀴에 실패 줄 하나, 둘째 바퀴에 `cancel` 을 다시 부르고 성공 줄, 셋째 바퀴에는 부르지 않는다(`cancel` argv 둘). (b) 의 `error` `unavailable · #12 · worker_down` 은 한 번만 올라간다. (d) 둘째 바퀴에 `cancel` 을 부르지 않는다(argv 하나). (e) 둘째 바퀴에 `cancel` 을 부르지 않는다(argv 하나, 도는 잡은 둔다는 오늘 규칙). | 단위 | PR2 |

표 아래의 줄은 뺀 경계다. 이 워크트리에서 `git log --grep` 로 역사를 찾았다.

Excluded (rare): 긴 입력을 내는 도중 디스크가 차고 서버가 다시 시작됨 · ① · `git log --grep="disk full"` 0건
Excluded (rare): 두 세션이 같은 무작위 세션 id 를 동시에 뽑음 · ② · 해당 없음. 이름표는 세션이 고른다(`RCM_LABEL`). `git log --grep="label collision"` 0건
Excluded (rare): 한 세션 도중에 `RCM_LABEL` 이 바뀜 · ② · `git log --grep="RCM_LABEL"` 2건(`17a98fcc`, `e15d55b8`). 둘 다 문서와 이름표 설정이고 세션 도중에 바뀌는 일과는 관계가 없다
Excluded (rare): `rcm skills install` 이 경로를 `lstat` 으로 본 뒤 쓰기 전에 누가 `scripts` 나 `scripts/rcm` 을 심볼릭 링크로 바꿈 · ② · `git log -i --grep=symlink` 9건은 모두 잡 소스 tar 풀기와 링크 거절(materialize · Rust)이고, `git log -i --grep=TOCTOU` 2건은 설정 include 읽기(`69068d4c`)와 그 명세 기록(`3cc9774a`)이다. 프로젝트 폴더 안의 조상을 바꿔치는 일과는 관계가 없다
Excluded (rare): `rcm skills install` 이 임시 파일을 만든 뒤 `os.replace` 전에 프로세스가 죽어 표식이 든 임시 파일이 남음 · ② · `git log -i --grep="temp file"` 0건 · `--grep="stray tmp"` 0건. 남은 파일은 지우면 되돌아간다

릴리스 드라이버의 `fail_red` 취소(`release_driver.sh:215`)는 `--abort` 와 같은 `rcm_cancel` 을 부른다. 그 길은 gh 와 S4 전체를 흉내 내야 닿으므로 따로 행을 두지 않는다. `rcm_cancel` 의 판정은 RQ71 이 본다.

### 7.2 더할 변이(`scripts/mutcheck.py`)

`scripts/mutcheck.py` 에는 더하기만 한다. 닻 규칙은 M14 §7.2 와 같다. 닻 줄은 `# mutcheck: <name>` 으로 끝나고 `old` 는 그 줄 전체다. `tests/test_mutcheck_anchors.py` 가 이것을 확인한다. 셸 파일의 닻도 같은 규칙이다. 줄 끝의 `# mutcheck: <name>` 은 bash 의 주석이다. `scripts/acceptance/m5t_live.sh` 를 닻으로 쓰는 기존 변이처럼 `old` 는 그 줄 전체다.

| 이름 | 경로 | 닻 | 망가뜨리는 것 | 빨개져야 하는 행 |
|---|---|---|---|---|
| `m15-input-declared-limit-ignored` | `src/remote_ci_monitor/core/inputs.py` | `_coerce` 에서 선언한 `max_length` 를 상한으로 고르는 줄 | 선언을 무시하고 오늘의 규칙만 쓴다 | RQ1 |
| `m15-input-total-unchecked` | `src/remote_ci_monitor/config.py` | 프리셋의 입력 길이 합이 4096 을 넘는지 보는 조건 | 늘 거짓 | RQ33 |
| `m15-input-total-undeclared-uncounted` | `src/remote_ci_monitor/config.py` | 선언 없는 string 입력을 256 으로 세는 줄 | 0 으로 센다 | RQ33 |
| `m15-input-total-long-input-as-256` | `src/remote_ci_monitor/config.py` | 선언 없는 `LONG_INPUTS` 입력을 65536 으로 세는 줄 | 256 으로 센다 | RQ33 |
| `m15-duration-key-long-input-allowed` | `src/remote_ci_monitor/config.py` | `duration_key_inputs` 가 `max_length` > 256 인 입력을 가리키면 거절하는 조건 | 늘 거짓 | RQ33 |
| `m15-status-max-length-dropped` | `src/remote_ci_monitor/core/status.py` | `preset_json` 의 `max_length` 칸 | 칸을 뺀다 | RQ34 |
| `m15-status-max-length-bool-int-number` | `src/remote_ci_monitor/core/status.py` | bool · int 입력에 null 을 고르는 조건 | 256 을 싣는다 | RQ34 |
| `m15-client-max-length-ignored` | `src/remote_ci_monitor/client.py` | `preset_from_json` 이 `max_length` 를 읽는 줄 | 읽지 않는다 | RQ1, RQ34 |
| `m15-notify-inputs-cut` | `src/remote_ci_monitor/core/notify.py` | `RCM_INPUTS` 가 `INPUTS_ENV_LIMIT` 를 넘으면 빈 값을 고르는 줄 | 오늘처럼 `sanitize_text` 로 4096 바이트에서 자른다 | RQ57 |
| `m15-mine-label-ignored` | `src/remote_ci_monitor/cli.py` | `cmd_jobs` 가 세션의 잡으로 좁히는 조건 | 늘 참(좁히지 않음) | RQ7 |
| `m15-session-label-stripped` | `src/remote_ci_monitor/cli.py` | 세션 이름표 `L` 을 환경에서 읽는 줄 | 값에 `.strip()` 을 건다 | RQ51 |
| `m15-session-label-blank-set` | `src/remote_ci_monitor/cli.py` | 빈 `RCM_LABEL` 을 없는 것으로 보는 조건 | 빈 값도 있는 것으로 본다 | RQ52 |
| `m15-run-session-label-not-saved` | `src/remote_ci_monitor/cli.py` | `_keep_submission` 이 `session_label` 을 넘기는 줄 | 넘기지 않는다 | RQ42, RQ44 |
| `m15-session-record-ignored` | `src/remote_ci_monitor/cli.py` | 세션의 잡을 가릴 때 세션 기록(`session_job_ids`)을 보는 조건 | 늘 거짓(이름표만 본다) | RQ42, RQ43, RQ44 |
| `m15-cancel-guard-skipped` | `src/remote_ci_monitor/cli.py` | `cmd_cancel` 이 세션의 잡이 아니면 멈추는 조건 | 늘 거짓 | RQ9 |
| `m15-any-requester-ignored` | `src/remote_ci_monitor/cli.py` | `--any-requester` 면 보호를 건너뛰는 조건 | 늘 거짓 | RQ9 |
| `m15-cancel-unread-sends` | `src/remote_ci_monitor/cli.py` | 주인 확인 GET 이 404 밖으로 실패하면 멈추는 줄 | 그대로 취소를 보낸다 | RQ37 |
| `m15-cancel-auth-refusal-exits-3` | `src/remote_ci_monitor/cli.py` | 주인 확인 GET 의 404 밖 4xx 에 2 를 고르는 줄 | 3 을 돌려준다 | RQ37 |
| `m15-cancel-explicit-secret-guarded` | `src/remote_ci_monitor/cli.py` | `--cancel-token` · `--submission-id` 가 있으면 보호를 건너뛰는 조건 | 늘 거짓(보호를 거친다) | RQ54 |
| `m15-cancel-lookup-ignores-session` | `src/remote_ci_monitor/submissions.py` | `_find` 가 `session_label` 이 같은 항목을 먼저 고르는 조건 | 늘 거짓(마지막 항목) | RQ50 |
| `m15-ci-watch-no-any-requester` | `src/remote_ci_monitor/skills/rcm-ci-connect/templates/rcm_ci_watch.py` | `cancel` 이 `--any-requester` 를 붙여 rcm 을 부르는 줄 | 플래그 없이 부른다 | RQ68 |
| `m15-ci-watch-cancel-exit-ignored` | `src/remote_ci_monitor/skills/rcm-ci-connect/templates/rcm_ci_watch.py` | `cancel` 이 0 이 아닌 종료를 실패로 보는 조건 | 늘 거짓(성공으로 남긴다) | RQ68 |
| `m15-jobs-ident-cut` | `src/remote_ci_monitor/cli.py` | `cmd_jobs` 가 자르지 않는 ident 를 고르는 인자 | 32자 자르기로 돌린다 | RQ11 |
| `m15-keys-version-mismatch-passes` | `src/remote_ci_monitor/cli.py` | `--keys` 가 판이 다르면 거절하는 조건 | 늘 거짓 | RQ13 |
| `m15-keys-dev-install-passes` | `src/remote_ci_monitor/cli.py` | `--keys` 가 개발 설치를 거절하는 조건 | 늘 거짓 | RQ45 |
| `m15-skills-unmarked-copy-overwritten` | `src/remote_ci_monitor/cli.py` | 표식이 없으면 `skipped` 로 가는 조건 | 표식 검사를 지운다 | RQ15 |
| `m15-skills-symlink-followed` | `src/remote_ci_monitor/cli.py` | 경로 성분이 진짜 폴더이고 대상이 보통 파일인지 `lstat` 으로 보는 조건 | 늘 참 | RQ69 |
| `m15-skills-bak-not-written` | `src/remote_ci_monitor/cli.py` | 새로 쓰기 전에 옛 바이트를 `.bak` 이름에 쓰는 줄 | 그 줄을 지운다 | RQ15 |
| `m15-skills-bak-overwritten` | `src/remote_ci_monitor/cli.py` | 비어 있는 `.bak` 이름을 고르는 고리 | 늘 `.bak` 를 고른다 | RQ70 |
| `m15-skills-mode-dropped` | `src/remote_ci_monitor/cli.py` | 새 사본에 옛 권한 비트를 거는 줄 | 그 줄을 지운다 | RQ70 |
| `m15-logs-single-read` | `src/remote_ci_monitor/cli.py` | `cmd_logs` 의 빈 읽기까지 도는 고리 조건 | 한 번 읽고 끝낸다 | RQ31 |
| `m15-logs-no-progress-loops` | `src/remote_ci_monitor/cli.py` | `cmd_logs` 가 다음 offset 이 앞으로 가지 않으면 멈추는 조건 | 늘 거짓(같은 조각을 다시 읽는다) | RQ65 |
| `m15-remote-materialize-lines-local-only` | `src/remote_ci_monitor/remote_worker.py` | `_materialize` 의 `_log` 가 관찰자에게도 주는 줄 | 그 줄을 지운다 | RQ32 |
| `rs-m15-git-lines-local-only` (runner `cargo`) | `rust/rcmw/src/worker.rs` | `materialize_git` 의 로그 닫개가 관찰자 `output` 에도 쓰는 줄 | 그 줄을 지운다 | RQ32 |
| `m15-web-machines-count-per-id` (runner `node`) | `src/remote_ci_monitor/web/app.js` | `groupMachineRows` 가 컴퓨터를 `host_key` 로 세는 줄 | 줄 수로 센다 | RQ35 |
| `m15-cancel-guard-pair-verdict-skipped` | `src/remote_ci_monitor/cli.py` | 주인 확인 GET 의 실패에서 `_pair_client_fail(e, after_send=False)` 를 부르는 줄 | 그 판정을 건너뛴다(닿지 않음 길로 가서 3) | RQ37 |
| `m15-ci-watch-cancel-none-as-success` | `src/remote_ci_monitor/skills/rcm-ci-connect/templates/rcm_ci_watch.py` | `cancel` 이 `rcm()` 의 None 을 실패로 보는 조건 | 늘 거짓(성공 줄로 간다) | RQ68 |
| `m15-ci-watch-taken-over-marked-after-failed-cancel` | 같은 파일 | taken-over 에서 `cancel` 이 거짓이면 `word` 를 적지 않고 돌아가는 조건 | 늘 거짓(오늘처럼 적는다) | RQ72 |
| `m15-ci-watch-gone-marked-after-failed-cancel` | 같은 파일 | `cancel_gone` 에서 `cancel` 이 참일 때만 `gone_at` 을 적는 조건 | 늘 참(실패해도 적는다) | RQ72 |
| `m15-ci-watch-unavailable-cancel-not-retried` | 같은 파일 | unavailable 의 실패한 취소에 `cancel_retry` 를 적는 줄 | 그 줄을 지운다 | RQ72 |
| `m15-driver-cancel-no-any-requester` | `src/remote_ci_monitor/skills/rcm-release-driver/templates/release_driver.sh` | `rcm_cancel` 이 `--any-requester` 를 붙여 부르는 줄 | 플래그 없이 부른다 | RQ71 |
| `m15-driver-abort-cancel-failure-swallowed` | 같은 파일 | `do_abort` 가 실패한 취소가 있으면 `die … 1` 로 끝내는 줄 | 그 줄을 `true` 로 바꾼다(캐시를 지우고 `aborted`) | RQ71 |
| `m15-driver-finished-job-not-ok` | 같은 파일 | `rcm_cancel` 이 `job already finished` 를 0 으로 보는 줄 | 그 줄을 지운다(실패로 센다) | RQ71 |
| `m15-skills-nonregular-says-force` | `src/remote_ci_monitor/cli.py` | 보통 파일이 아닌 경로를 따로 세어 끝줄을 찍는 줄 | 그 경로를 「다른 파일」 목록에 넣는다(`rerun with --force` 줄) | RQ69 |
| `m15-skills-temp-left-on-failure` | `src/remote_ci_monitor/cli.py` | 쓰기가 실패하면 임시 파일을 지우는 줄 | 그 줄을 지운다 | RQ70 |
| `m15-skills-mode-high-bits-kept` | `src/remote_ci_monitor/cli.py` | 옛 권한을 `& 0o777` 로 거르는 줄 | `& 0o7777` 로 바꾼다 | RQ70 |

RQ65 의 대역 서버는 예상한 요청 뒤에 500 을 답하므로 변이 `m15-logs-no-progress-loops` 는 끝없이 돌지 않고 종료 2 로 끝난다.

변이가 없는 행과 그 까닭은 이렇다. RQ19 · RQ21 · RQ47 은 이 명세가 바꾸지 않는 오늘 동작을 잠그는 행이다(PR6 은 `src/` 를 바꾸지 않는다). 그래서 망가뜨릴 새 줄이 없다. `rcm presets --keys --json` 의 배타(RQ45 e)는 argparse 의 묶음 선언이라 닻을 둘 한 줄짜리 조건이 없다. 감시기의 옛 rcm 폴백(RQ68 c)은 `m15-ci-watch-cancel-exit-ignored` 와 같은 조건 곁에 있어서 따로 두지 않는다. 감시기와 드라이버의 옛 rcm 폴백(RQ68 c · RQ71 c)은 `--any-requester` 를 붙이는 줄 곁의 같은 조건이라 따로 두지 않는다. 드라이버의 `fail_red` 줄은 RQ71 의 `rcm_cancel` 변이가 같이 지킨다.

## 8. 개인정보 점검

- 이 마일스톤은 `main` 릴리스(PR7)로 끝난다. 그래서 지난 릴리스처럼 dev 에서 main 으로 가는 diff 전체에 main PR 개인정보 점검을 돌린다. 패턴 파일은 오너의 것이고 레포 밖에 있다.
- 이 명세에는 하류 프로젝트의 이름, 경로, 호스트, 잡 번호, 프리셋 이름, 스크립트 이름이 없다. 일반 이름만 쓴다. 「하류 프로젝트」, 「하류 게이트 스크립트」, 그리고 시험 이름 `p`, `chunks`, `gate`, `sleepy` 다.
- 요청 정리 파일은 실제 호스트 이름이 든 요청자 이름표, 실제 잡 번호, 하류의 파일 경로를 인용한다. 이 명세는 그 가운데 아무것도 옮기지 않았다.
- 이 명세 어디에도 기기 이름이 없다. 오너 말 인용 안에서는 대괄호로 가렸다(「[오너 기기]」, 「[빌드 머신]」). 원문 그대로의 줄은 레포 밖, git 이 무시하는 `.verify/handoff/m15/requests.md` 에만 있다. 인용 밖에서는 「오너의 Windows 기기(linux 풀)」와 「빌드 머신」이라고 쓴다. 2판은 인용을 원문 그대로 두었고 가릴지는 main PR 점검에 맡겼다. 이 PR 이 `dev` 에 들어가는 때부터 공개이므로 3판에서 가렸다(검토 R2-A-1 · R2-B-13).
- 이 명세에는 GitHub 로그인이 없다. §3 의 F32 와 F35 는 `scripts/ci/rcm-ci.sh:108` 과 `.rcm/ci.toml:13` 을 경로로만 가리킨다. 1판은 로그인을 인용했다.
- 새 로컬 상태 파일 키 `session_label` 은 세션 자신의 `RCM_LABEL` 을 담는다. 그 파일은 사용자가 이미 소유한 0600 파일이고(F41) 값을 새로 어디로 보내지 않는다.
- 알림 훅의 `RCM_INPUTS` 가 64 KiB 까지 길어진다. 같은 값은 이미 URL 본문과 `GET /jobs/N` 에 통째로 있다. 새로 드러나는 곳은 없다.

## 9. 위험

| 위험 | 막는 것 |
|---|---|
| 긴 입력이 요청 본문 64 KiB 에 걸린다 | 선언이 있는 프리셋은 길이 검사가 있는 입력의 합을 4096자로 묶는다(최악 12바이트/글자 = 48 KiB, F8) · RQ4 · RQ46 · RQ33. int 입력(F57)과 선언 없는 프리셋은 묶지 않으므로 닿으면 오늘처럼 413 · `rcm run` 종료 2(RQ4 c) |
| 긴 입력이 상태 문서를 키운다 | 합 상한으로 잡 하나에 4096자까지 · RQ6 · RQ60 · RQ61 이 크기와 390px 를 본다 |
| 옛 서버에 긴 값을 낸다 | 클라이언트가 문서에 `max_length` 가 없으면 256 으로 먼저 거절한다 · RQ2 |
| 합 검사가 지금 설정을 깨뜨린다 | 선언이 하나라도 있는 프리셋만 검사한다 · RQ33 의 선언 없는 20입력 프리셋 |
| `listing_json` 이 있는 프리셋에 `max_length` 를 두면 거절된다 | 의도다(§4.1). 오류 글이 `listing_json 65536` 을 말한다 · RQ33 |
| 긴 입력에서 운영자의 `pattern` 이 오래 돈다(F59) | 상한 4096 이 길이를 묶는다. `docs/configuration.md` 가 긴 입력의 `pattern` 을 단순하게 두라고 적는다 · RQ49 |
| 서버를 1.0.0 으로 되돌렸는데 프리셋 파일에 `max_length` 가 있어 설정을 못 읽고 서버가 서지 않는다(`config.py:804-806`) | 하류는 1.0.1 이 운영에 반영된 뒤에만 그 키를 둔다(§2 · §10). `docs/configuration.md` 와 CHANGELOG 가 되돌리기 전에 그 줄을 지우라고 적는다 · RQ49 |
| 알림 훅이 잘린 `RCM_INPUTS` 를 통째인 척 받는다(F48) | 64 KiB 까지 통째, 넘으면 빈 값. 글자 정리는 오늘 그대로(DEL 만 빠진다, F58) · RQ57 |
| `--mine` 의 뜻이 바뀐다 | `RCM_LABEL` 이 있을 때만, 없으면(빈 값 포함) 바이트 동일 · RQ8 · RQ52 · CHANGELOG `Changed`. M5h §7 의 「안 만드는 것」을 뒤집는 것은 §4.2 · §11 에 이름으로 적었다 |
| 세션이 `--by` 로 낸 잡을 자기 것으로 못 본다 · 그 취소가 거절된다 | 세션 기록(`session_label`)으로 세션의 잡에 든다 · RQ42 · RQ43 · 재시도 사슬 RQ53 |
| 같은 토큰으로 합류한 잡이 목록에서 빠진다(합류자 행이 없다, F40) | 세션 기록으로 든다. 그 세션의 취소는 「나가기」로 끝난다 · RQ44 · RQ48 |
| 요청자 세션의 취소가 같은 토큰의 나중 합류 항목을 집어 「나가기」로 끝나고 잡은 돈다(F51) | `RCM_LABEL` 이 있으면 세션의 항목을 먼저, 다음으로 1.0.0 항목을 고르고 다른 세션의 항목은 고르지 않는다 · RQ50 · RQ56 |
| 세션 기록이 없는 잡(1.0.1 전에 냄 · 다른 머신에서 냄 · 상태 파일 쓰기 실패 · 비밀을 써서 지워짐 · 상한으로 지워짐)이 세션의 것으로 안 보인다 | 이름표 규칙으로 돌아간다. 거절 문구가 「이 머신에 기록이 없다」고 말하고 `--any-requester` 를 안내한다 · RQ55 · 문서 RQ39 |
| 같은 세션이 `--by` · 합류 잡을 두 번 취소하면 둘째가 거절된다(F62) | 첫 취소로 잡은 이미 `cancelling` 이다. 문서가 `--any-requester` 를 안내한다 · RQ43 · RQ39 |
| `RCM_LABEL` 이 120자를 넘는다 | 서버가 오늘처럼 제출을 400 으로 거절한다(자르지 않으므로 이름표가 어긋날 일은 없다, F14) · 문서 RQ39 |
| 공백이 붙은 `RCM_LABEL` 이 자기 잡과 어긋난다 | 받은 그대로 견준다(`rcm run` 이 보낸 값과 같다) · RQ51 |
| 취소 보호가 필요한 취소를 막는다 | `--any-requester`, 비밀을 직접 주는 `--cancel-token` · `--submission-id` · `RCM_LABEL` 없으면 오늘 그대로(요청 목록까지) · RQ10 · RQ54 |
| 잡 문서를 못 읽어 보호가 열린다(fail-open) | 404 밖의 모든 실패는 취소를 보내지 않는다. 404 밖의 4xx 는 2, 닿지 않음 · 5xx 는 3 · RQ37 |
| 레포 템플릿(감시기 · 릴리스 드라이버)의 취소가 보호에 막히고도 취소했다고 남기거나 `aborted` 로 끝난다(F61 · F69 · F70) | 두 템플릿이 `--any-requester` 를 붙이고 종료 코드를 본다. 옛 rcm 이면 플래그 없이 다시 부른다. 감시기는 실패를 `cancel #N failed (…)` 로 남기고 다음 바퀴에 다시 한다. 드라이버의 `--abort` 는 캐시를 남기고 종료 3 · RQ68 · RQ71 · RQ72. 빌드 머신의 감시기 사본은 오너가 다시 설치할 때, 하류의 드라이버 사본은 `/rcm-release-driver` 를 다시 돌릴 때 바뀐다. 그 전에도 그 환경에 `RCM_LABEL` 이 없으면 오늘처럼 간다(§2) |
| 감시기가 영영 거절되는 취소를 바퀴마다 다시 한다 | 잡이 끝나면 멈추고(바퀴마다 잡을 다시 읽는다), 항목은 14일(`KEEP_SECONDS`) 뒤 지워진다. 그동안 바퀴마다 실패 줄 하나 — 조용히 성공이라 남기는 것보다 낫다(「fail-open 금지」) · RQ72 |
| 드라이버 `--abort` 가 이미 끝난 잡 때문에 늘 실패한다 | `job already finished`(409)는 취소된 것으로 친다 · RQ71 (d) |
| 감시기 · 드라이버의 답 없는 rcm(시한 · 실행 파일 없음)을 성공으로 남긴다(검토 R4-A-4) | None 은 실패다. 감시기는 `cancel #N failed (no answer from rcm)` 로 남기고 다시 한다 · RQ68 (e)(f) |
| 개발자 셸의 `RCM_LABEL` 이 기존 시험의 요청 목록을 바꾼다(F63) | `tests/conftest.py` 의 autouse 격리가 지운다(PR2) |
| 판이 같은데 키 목록이 다르다(개발 트리) | 클라이언트가 `editable` · `source` 설치면 거절 · RQ45. 남는 구멍: 서버가 개발 트리이거나 개발 트리를 editable 이 아니게 설치한 경우 — 릴리스는 PR7 처럼 판을 올리므로 운영(릴리스 판)에서는 같은 판이 같은 키다 |
| 원격 워커가 보내는 자재화 줄에 워커의 경로나 stderr 가 들고, 실패하면 stderr 가 두 번 간다(F66) | 로컬 레인이 오늘 쓰는 꼴과 같다. 경로와 stderr 가 잡 로그로 가는 것은 F25 가 받아들인 규칙이고, 잡 로그는 그 잡의 토큰과 admin 만 읽는다. 공개 요약(`/api/status`)에는 싣지 않는다. `[rcm] fetching` 줄은 URL 이 아니라 저장소 이름을 싣는다(F52). 자격 값이 요청에 없음을 RQ66(Python) · RQ67(Rust)이 본다 |
| 자재화 줄 전송이 기존 Rust 시험을 깨뜨린다(`worker.rs:7324` 의 「로그가 … 로 시작」) | PR4 가 그 단언을 「담는다」로 고친다(F52, §5) |
| Python `_materialize` 의 새 인자가 시험 도우미를 깨뜨린다(F50) | `observer=None` 기본값, tree 갈래 그대로, 그 시험 파일은 고치지 않는다 |
| 자재화 줄 전송이 outbox 차례를 흐트린다 | 프로세스 출력과 같은 관찰자 길로만 보낸다(F44) · RQ32 · RQ64 · RQ17 |
| `rcm logs` 가 끝없이 읽는다 | 빈 읽기나 앞으로 가지 않는 offset 에서 멈춘다(F49) · RQ31 · RQ65 |
| `rcm skills install` 이 프로젝트가 고친 도우미를 덮는다 | 처음 다섯 줄에 표식이 있을 때만, 줄을 찍고 `.bak` 를 남김, 표식 없으면 `skipped` 와 종료 1 · RQ15. 지키고 싶은 사본은 표식 줄을 지운다(문서 RQ40). 스킬의 `owned()` 보다 좁아 어긋나면 「쓰지 않음」 쪽이다(§4.4). 이미 있는 `.bak` 도 덮지 않는다(`.bak.N`) · RQ70 |
| `rcm skills install` 이 심볼릭 링크를 따라 프로젝트 밖을 쓴다 · 실행 권한을 잃는다(F64) | 경로 성분과 대상을 `lstat` 으로 보고 보통 파일이 아니면 `--force` 에도 `skipped` · 종료 1, 끝줄은 `--force` 를 권하지 않는다(F71). 새 사본과 `.bak` 는 옛 권한의 `0o777` 부분을 지닌다(setuid 등은 옮기지 않는다) · RQ69 · RQ70 |
| 확인한 뒤 쓰기 전에 조상 폴더가 링크로 바뀐다(F73, 검토 R4-B-5) | 막지 않는다. 확인은 그 순간의 모습이다. 바꿔칠 수 있는 사람은 그 프로젝트에 쓸 수 있고 파일을 직접 고칠 수 있다. `collect.py` 의 `dir_fd` 닻은 믿지 않는 잡 코드를 막는 장치라 여기 들이지 않았다 · §7 Excluded ② |
| 쓰다 실패해 표식이 든 임시 파일이 남고 스토어 스킬의 재개 grep 이 그것을 집는다(검토 R4-B-4) | 실패하면 임시 파일을 지운다 · RQ70 (c). 프로세스가 죽어 남는 경우는 §7 Excluded ② |
| `O_NOFOLLOW` 가 없는 플랫폼에서 `AttributeError`(검토 R4-B-3) | `getattr(os, "O_NOFOLLOW", 0)`(레포 관례). 네이티브 Windows 의 rcm 은 `cli.py:19-25` 에서 이미 멈춘다(F72) |
| 옛 클라이언트가 더 새 사본을 옛 템플릿으로 바꾼다(F65) | 더 새 바이트는 `.bak` 에 남는다. 문서가 서버를 따라가는 rcm 으로 돌리라고 적는다 · RQ40 |
| 한국어 거울이 영어 문서보다 늦는다 | 문서를 고치는 PR 이 거울도 같은 PR 에서 고친다(§5) · RQ20 · RQ39 · RQ40 · RQ41 |
| 같은 파일을 더하는 PR 끼리 글자가 겹친다 | §5 의 머지 차례, 머지 전에 `origin/dev` 를 합치고 `rcm/ci` 를 다시 받는다 |
| 예시만 고치고 템플릿을 잊어 `rcm/ci` 가 빨개진다(F56) | PR1 이 두 `server.toml` 을 같은 바이트로 고친다. §5 의 규칙 줄 · RQ38 |
| PLAN.md 가 머지된 명세와 어긋난다 | PR0 이 122 · 178 · 503 · 770 · 811 · 876 줄을 결정 페이지의 답대로 고친다(§5) |
| 웹 묶기가 죽은 워커를 가린다 | 머신마다 줄을 남긴다 · RQ25 · RQ63 |
| 1.0.1 반영 때 Rust 워커가 옛 판으로 남는다 | 반영 절차에서 1.0.1 `rcmw` 를 먼저 놓는다(메인 세션) · RQ30 전제 |
| 오너의 Windows 기기(linux 풀)의 rcm-ci 가 틀린 초록을 올린다 | 이 명세에 넣지 않는다(Q11 = a 확정). M16 명세가 다룬다(§6 #17) |
| Q11 에 답이 오기 전에 범위가 정해진 것처럼 진행된다(검토 R3-A-2) | 해소: Q11 은 2026-12-16 에 a 로 확정되었고 그 답이 §11 에 옮겨진 뒤 PR0 을 머지한다(§5) |

## 10. 요청서에 돌려줄 것

하류 세션에 돌려줄 내용이다. 메인 세션을 거쳐 전한다. 전하는 때는 PR7 의 릴리스가 운영에 반영된 뒤다(§6 #15).

- 요청 2: 1.0.1 이 반영되면 프로젝트의 프리셋 파일에서 다시 돌리기 입력에 `max_length`(4096 이하)를 선언하고 잡 쪼개기를 없앤다. 순서 있는 묶음은 한 잡에 남는다. 서버를 1.0.0 으로 되돌릴 일이 생기면 그 전에 `max_length` 줄을 지운다. 알림 훅은 64 KiB 까지의 입력 JSON 을 `RCM_INPUTS` 로 통째 받는다(§4.1).
- 요청 3: 세션마다 `RCM_LABEL` 을 둔다. 그러면 `rcm jobs --mine` 과 `rcm cancel` 이 그 값과 이 머신의 기록을 따른다. 같은 토큰의 다른 세션이 합류한 잡도 그 세션의 취소가 제대로 취소한다. `rcm jobs` 는 브랜치를 다 보인다. 릴리스 드라이버를 쓰면 `/rcm-release-driver` 를 다시 돌려 새 드라이버를 받는다. 새 드라이버는 다른 세션에서 `--abort` 해도 잡을 취소한다. 취소하지 못하면 `aborted` 대신 그 잡을 말한다(§4.2).
- 요청 4: 손으로 베낀 목록 대신 `rcm presets --keys` 를 쓴다. 서버를 따라가는 상태로 돌린다(§4.3).
- 요청 5: 템플릿은 0.7.0 부터 `include` 를 알았고 위치는 `rcm-store-connect/templates/rcm_candidate.py` 다. 1.0.1 부터는 `scripts/rcm/rcm_candidate.py` 에 생성 표식이 있으면 `rcm skills install --into .` 가 그 파일을 새로 쓴다(§4.4).
- 요청 6: 찾기 줄은 stderr 로 간다. `[rcm]` 줄은 git_ref 잡을 어느 머신이 돌렸느냐에 따라 달랐고 `rcm logs N` 은 4 MiB 에서 멈췄다. 1.0.1 이 둘 다 고친다(§4.5).
- 요청 7: 실패의 원인은 병렬 잡에서 프로젝트가 쓴 고정 포트였다. 포트 0 에 bind 하거나 프리셋들을 `concurrency_scope = "host"` 로 묶는다(§4.6).
- 요청 8: 하한은 움직이지 않는다. 계속 서버를 따라간다(§4.6).

## 11. 결정 표

「오너 확인」 칸의 「확정 2026-12-16 (Qn 추천안)」은 §11.1 의 질문으로 오너에게 물은 결정이다. 오너가 2026-12-16 에 「추천대로 진행」이라고 답해서 기본값(추천안)으로 확정되었다. 괄호 안은 그 질문의 id 다. 「추천」은 이 명세가 권하는 대로 둔 결정이다. 오너가 글자로 확정한 것은 방향 「1.0.1 작업 진행해」와 질문 Q1~Q15 · 검사 레인에 한 답 「추천대로 진행」 둘이다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 726 | 범위 | 1.0.1 = 요청 2~9 와 11. 요청 10 은 Q11 의 답을 따른다(기본값이면 M16 명세, §6 #17). 요청 1 은 M14 로 끝났다 | 확정 2026-12-16 (Q11 추천안) · 방향은 확정 2026-12-16 「1.0.1 작업 진행해」 | 요청 10 을 뺀다(Q11 = a 확정) |
| 727 | 긴 입력 선언 | `[[presets.inputs]] max_length`(string 만, 1~4096). 없으면 256, `listing_json` 은 65536 그대로. 버린 안: `LONG_INPUTS` 에 이름 더하기, `-f name=@file`, 본문 한도 올리기 | 확정 2026-12-16 (Q1 추천안) | 파일 입력은 하지 않는다 |
| 728 | 입력 길이 합 · 본문 | 선언이 하나라도 있는 프리셋은 입력 길이 합 4096 이하(설정 오류). 선언 없는 string 은 256(`listing_json` 은 65536), choice 는 가장 긴 선택지, bool · int 는 0 으로 센다. 오류 글은 `listing_json 65536` 을 말한다. 선언 없는 프리셋은 검사하지 않는다. 합은 본문 64 KiB 의 보장이 아니다(int 와 본문의 나머지는 세지 않음). 본문 한도 64 KiB 그대로, 넘으면 413 그대로, `rcm run` 종료 2 | 추천 | — |
| 729 | 상태 문서 키 | `/api/status` `presets[].inputs[].max_length` = 실효 상한(선언값 · `listing_json` 65536 · 그 밖의 string · choice 256), 길이 검사가 없는 bool · int 는 null. 키만 더함, `schema_version` 1. 클라이언트는 양의 정수면 읽고 아니면 오늘의 규칙 | 추천 | — |
| 730 | 소요 시간 키 | `duration_key_inputs` 가 `max_length` > 256 인 입력을 가리키면 설정 오류 | 확정 2026-12-16 (Q13 추천안) | 요청에 없음 |
| 731 | 세션 신원 | 프로세스의 `RCM_LABEL`(받은 그대로, 빈 값은 없음)이 세션 이름표다. `rcm run` 이 상태 파일 항목에 `session_label` 로 남긴다. 세션의 잡 = 이름표가 같거나(요청자 · 합류자) 세션 기록이 있다(`--by` 로 낸 잡, 같은 토큰의 합류, 그 사슬의 뒤 시도). 있으면 `rcm jobs --mine` 이 세션의 잡으로 좁힌다. 없으면 오늘 그대로. PLAN.md:122 의 「`--mine` 은 그대로」와 M5h §7 의 「`--mine` 을 세션 단위로」 안 만듦(`docs/m5h-workplan.md:350`)을 그 경우에만 바꾼다 | 확정 2026-12-16 (Q2 추천안) | M5h §7 「안 만드는 것」 한 줄을 뒤집는다 |
| 732 | 취소 보호 · 비밀 고르기 | `RCM_LABEL` 이 있고 세션의 잡이 아니면 보내지 않고 종료 2. `--any-requester` 로 통과. `--cancel-token` · `--submission-id` 를 주면 보호를 거치지 않는다(요청 목록 오늘 그대로). 주인 확인 GET 이 404 면 오늘처럼 보낸다. 짝지은 클라이언트의 J2 는 보내기 전이라 2(`after_send=False`). 404 밖의 4xx(401 · 403 등)면 보내지 않고 2(POST 와 같다), 닿지 않거나 5xx 면 보내지 않고 3. 비밀은 `session_label` 이 같은 항목 → 키 없는 항목 → 없음의 차례로 고르고 다른 세션의 항목은 고르지 않는다. 레포의 두 템플릿(감시기 · 릴리스 드라이버)은 `--any-requester` 를 붙이고 종료 코드를 보며 옛 rcm 이면 플래그 없이 다시 부른다. 감시기는 실패(0 이 아닌 종료 · 답 없음)를 `cancel #N failed (…)` 로 남기고 다음 바퀴에 다시 한다. 드라이버는 끝난 잡을 취소된 것으로 치고, `--abort` 에서 취소하지 못하면 캐시를 남기고 종료 1. `RCM_LABEL` 이 없으면 요청 목록과 고르기까지 오늘 그대로 | 확정 2026-12-16 (Q3 추천안) | — |
| 733 | 전체 ref | `rcm jobs` 의 ref 칸은 자르지 않는다(32칸으로 채움). `rcm top` 은 결정 71 그대로 자른다(`rcm eta` 에는 ident 칸이 없다) | 확정 2026-12-16 (Q4 추천안) | 결정 71 을 `rcm jobs` 에서 바꾼다 |
| 734 | 키 목록 | `rcm presets --keys` 가 `keys_version` 1 문서를 찍는다. 클라이언트 판 ≠ 서버 판이면 거절(2, stdout 빔). 판이 같아도 클라이언트가 `editable` · `source` 설치면 거절(2). `--json` 과 같이 줄 수 없다(argparse, 2). `--json` 배열은 그대로 | 확정 2026-12-16 (Q5 추천안) | 요청이 든 예 `rcm presets --json` 이 아니라 새 플래그 |
| 735 | 도우미 사본 갱신 | `rcm skills install --into` 가 `scripts/rcm/rcm_candidate.py` 를 처음 다섯 줄에 표식이 있으면 새로 쓰고 `updated` 를 찍는다. 옛 바이트는 비어 있는 첫 이름(`.bak`, `.bak.1` …)에 남고 이미 있는 `.bak` 는 덮지 않는다. 새 사본과 `.bak` 는 옛 권한의 `0o777` 부분을 지닌다. 새 바이트는 같은 폴더의 임시 파일과 `os.replace` 로 놓고, 실패하면 임시 파일을 지우고 대상은 그대로다. 경로 성분과 대상을 `lstat` 으로 보고(그 순간의 확인) 심볼릭 링크 · 보통 파일이 아니면 `--force` 에도 `skipped` · 종료 1, 끝줄은 `--force` 를 권하지 않는다. `O_NOFOLLOW` 는 `getattr` 로 읽는다. 표식 없으면 `skipped` · 종료 1, `--force` 로 덮음. 없으면 만들지 않는다. 판정은 스킬의 `owned()` 보다 좁다(`Created:` · `OWNED` 는 보지 않는다). 판은 견주지 않는다(옛 클라이언트면 옛 템플릿, 더 새 바이트는 `.bak`). `cmd_skills` 의 「조용히 되돌리지 않는다」는 지키고 docstring 을 고친다(§4.11). `rcm-connect` 스킬에 템플릿 자리 한 줄 | 확정 2026-12-16 (Q6 추천안) | 요청은 템플릿이 include 를 모른다고 했다 — 이미 안다(F18 · F19) |
| 736 | include 이름 불일치 | 그대로(멈추고 `--into` 안내). 시험으로 잠근다 | 확정 2026-12-16 (Q7 추천안) | — |
| 737 | 자재화 줄 | 원격 워커 두 구현이 자재화 줄을 서버 로그에도 보낸다(Python 은 `_materialize` 에 `observer=None` 키워드로, Rust 는 `materialize_git` 에 관찰자를 넘긴다). 로컬 레인 · 실패 길과 같은 규칙 | 확정 2026-12-16 (Q8 추천안) | 요청은 찾기 줄을 stderr 로 · 날 로그 모드를 말했다 — 찾기 줄은 이미 stderr, 날 로그 모드는 두지 않는다 |
| 738 | `rcm logs` 끝까지 | `--follow` 없는 `rcm logs N` 이 빈 읽기나 앞으로 가지 않는 offset 까지 읽는다. 서버 응답은 그대로 | 확정 2026-12-16 (Q14 추천안) | 요청에 없음(코드에서 찾음) |
| 739 | 포트 충돌 | 문서만(영어 · 한국어): 포트 0, 또는 `concurrency_group` + `concurrency_scope = "host"` | 확정 2026-12-16 (Q9 추천안) | 요청이 든 rcm 쪽 두 안을 하지 않는다 |
| 740 | 클라이언트 하한 | 그대로(결정 83). 문서에 이유 | 확정 2026-12-16 (Q10 추천안) | 요청의 「올리거나 알린다」를 하지 않는다 |
| 741 | 같은 컴퓨터 | 웹 머신 절이 `host_key` 로 컴퓨터를 세고 같은 컴퓨터의 줄을 붙이며 표지를 단다. API · `rcm machines` 그대로 | 추천 | CLI 는 묶지 않는다 |
| 742 | 오너의 Windows 기기(linux 풀)의 rcm-ci | 기본값: M16 명세로 나눈다(PR7 뒤 §6 #17). 이 명세는 뼈대만(§4.9) | 확정 2026-12-16 (Q11 추천안) | 1.0.1 에 넣지 않는다(Q11 = a 확정) |
| 743 | 릴리스 | PR7 이 1.0.1 로 올리고 dev → main · 태그 · 운영 반영(메인 세션, 큐가 빌 때) · RQ30 | 확정 2026-12-16 (Q12 추천안) | — |
| 744 | PR 분할과 차례 | §5: PR0, 물결 1(PR1 · PR2 · PR5), 물결 2(PR3 · PR4 · PR6), PR7. 동시에 짓는 PR 은 셋까지, 물결 2 는 자리가 나면 머지 차례와 같은 PR3 · PR4 · PR6 가운데 시작 조건이 머지된 첫 PR 부터 시작. 머지 차례 PR0 → PR2 → PR1 → PR5 → PR3 → PR4 → PR6 → PR7, 머지 전에 dev 를 합친다. PR0 이 PLAN.md 의 여섯 줄을 고치고 Q11 을 포함한 답 뒤에만 머지한다 | 추천 | — |
| 745 | 검사 레인 | PR1 full · PR2 full · PR3 full · PR4 full · PR5 full · PR6 short · PR7 short | 확정 2026-12-16 (LANE 추천안) | — |
| 746 | 얼린 계약 | §4.11 의 표 | 추천 | — |
| 747 | 알림 훅의 입력 | `RCM_INPUTS` 는 입력 JSON(오늘과 같은 바이트)이 64 KiB(`INPUTS_ENV_LIMIT`) 이하면 `sanitize_text` 로 글자만 정리해 통째, 넘으면 빈 값. 자르지 않는다. DEL 은 오늘처럼 빠진다. URL 본문 그대로 | 확정 2026-12-16 (Q15 추천안) | 요청에 없음(코드에서 찾음, 검토 R2-B-3) |

### 11.1 오너에게 물을 것

결정 페이지에 올릴 질문이다. 기본값은 이 명세가 권하는 답이다. E1~E4 는 오너가 아니라 메인 세션이 읽기 전용으로 채울 바깥 사실이다.

| id | 종류 | 질문 | 선택지 | 기본값 | 까닭 |
|---|---|---|---|---|---|
| Q1 | POLICY | 긴 입력을 어떻게 허락하나? | a: 입력마다 `max_length`(최대 4096, 선언이 있는 프리셋은 입력 길이 합 4096) · b: rcm 이 아는 이름 목록에 그 입력 이름을 더함 · c: `-f name=@파일` 로 파일에서 읽음 | a | b 는 하류 입력 이름을 rcm 에 박는다(이식성). c 는 `@` 로 시작하는 모든 값의 뜻을 바꾼다. 상한 4096 은 요청 본문 64 KiB 의 최악 경우에서 나왔다(F8). 4096 이 하류에 충분한지는 E2 |
| Q2 | POLICY | 세션의 식별자는 무엇이고 `--mine` 은 그것을 따르나? | a: 환경 변수 `RCM_LABEL` 이 식별자, 있으면 `--mine` 이 세션의 잡(이름표 또는 이 머신의 세션 기록 — `--by` 로 낸 잡과 같은 토큰의 합류를 포함)으로 좁힌다 · b: `rcm jobs --by LABEL` 플래그만 더하고 `--mine` 은 그대로 · c: 워크트리 폴더 이름으로 기본 이름표를 자동으로 만든다 | a | a 는 세션이 한 번 설정하면 `rcm run` · `jobs` · `cancel` 이 다 따른다(오너 원칙: 손 최소). 세션 기록은 「세션이 직접 낸 잡은 그 세션의 것」을 지킨다(`--by` 와 같은 토큰 합류, F40 · F41). a 는 M5h 가 「안 만드는 것」에 둔 「`--mine` 을 세션 단위로」(`docs/m5h-workplan.md:350`, 그때의 답은 세션마다 토큰 또는 `--ref`)를 `RCM_LABEL` 이 있을 때만 뒤집는다(F15). b 는 명령마다 이름표를 다시 줘야 하고 `--mine` 은 여전히 섞인다. c 는 모든 사용자의 이름표와 목록 칸을 바꾼다 |
| Q3 | POLICY | `RCM_LABEL` 이 있는 세션이 다른 세션의 잡을 번호로 취소하면? | a: 보내지 않고 종료 2, `--any-requester` 로 통과. 비밀을 직접 주면(`--cancel-token` · `--submission-id`) 보호를 거치지 않는다. 주인 확인이 404 밖의 4xx 면 보내지 않고 2(POST 와 같게), 짝지은 클라이언트의 J2 도 2, 닿지 않거나 5xx 면 보내지 않고 3. 비밀은 이 세션의 기록을 먼저 고른다. 레포의 감시기 · 릴리스 드라이버 템플릿은 `--any-requester` 를 붙이고 종료 코드를 본다. 감시기는 실패한 취소를 다음 바퀴에 다시 하고, 드라이버의 `--abort` 는 취소하지 못하면 종료 1 · b: 경고만 하고 보낸다 | a | 취소는 되돌릴 수 없다. 세션이 낸 잡과 합류한 잡은 세션의 것이라 막히지 않는다. 같은 토큰의 다른 세션이 나중에 합류했어도 요청자 세션의 취소가 「나가기」로 끝나지 않게 이 세션의 비밀을 먼저 고른다(F51). 비밀을 이름으로 대는 것은 번호 실수가 아니다. 401 · 403 은 분명한 거절이라 POST 와 같은 2 이고, 모르는 것만 3 이다(F60). 두 템플릿은 자기가 낸 잡을 취소하므로 플래그를 붙이고, 실패를 성공으로 남기지 않는다(F61 · F69 · F70). `RCM_LABEL` 이 없으면 둘 다 오늘과 같다 |
| Q4 | POLICY | 잡 목록의 브랜치를 어떻게 다 보이나? | a: `rcm jobs` 는 늘 자르지 않는다(결정 71 을 그 명령에서 바꿈, `rcm top` 은 그대로) · b: `rcm jobs --wide` 일 때만 | a | 요청은 목록에서 잘리지 않기를 원한다. 이름표 칸도 이미 자르지 않는다(`cli.py:3211`). 짧은 이름 줄은 바이트 같다 |
| Q5 | POLICY | 프리셋 키 목록을 어디로 내나? | a: `rcm presets --keys`(서버가 돌리는 판의 릴리스 클라이언트가 자기 목록을; 판이 다르거나 개발 설치면 거절) · b: `/api/health` 에 키 목록(와이어에 키 더함) · c: `rcm presets --json` 배열 안 | a | a 는 와이어를 바꾸지 않는다. 클라이언트는 기본으로 서버 판을 따라가므로 목록이 서버 빌드의 것이다(F39). 개발 트리는 판을 올리기 전에 키를 더할 수 있어 거절한다(F47). c 는 하류가 이미 읽는 배열 모양을 깬다 |
| Q6 | POLICY | 프로젝트의 후보 도우미 사본을 rcm 이 새로 쓰나? | a: `rcm skills install --into` 가 처음 다섯 줄에 생성 표식이 있는 사본을 새로 쓴다. 옛 바이트는 이미 있는 `.bak` 를 덮지 않는 새 이름에, 권한은 그대로(setuid 등은 빼고), 실패하면 대상과 폴더가 그대로(임시 파일 지움), 심볼릭 링크 · 보통 파일이 아닌 사본은 건드리지 않는다 · b: 문서만(세션이 `/rcm-store-connect` 를 다시 돌린다) | a | 하류는 자기 사본을 고치지 않고 `rcm skills install` 로 받기로 했다(요청 5). 판정은 표식만 봐서 스킬의 `owned()` 보다 좁고, 어긋나면 「쓰지 않음」 쪽이다(§4.4). 「조용히 되돌리지 않는다」는 줄 · `.bak` · 표식으로 지킨다(F43). 링크를 따라가지 않고 `.bak` 를 덮지 않는 것은 `.claude/skills/` 밖을 쓰는 일이라서다(F64). 확인과 쓰기 사이의 바꿔치기는 막지 않는다(F73) |
| Q7 | POLICY | include 파일 이름이 안 맞을 때 도우미는? | a: 지금처럼 멈추고 `--into` 를 안내 · b: 프리셋 이름으로 포함 파일을 골라 병합 | a | 지금도 거절할 후보를 만들지 않는다(F18). b 는 프리셋이 어느 파일에 속하는지 추측한다 |
| Q8 | POLICY | 자재화 줄을 어떻게 고치나? | a: 원격 워커 두 구현이 자재화 줄을 서버 로그에도 보낸다 · b: 이번에는 하지 않는다 | a | 줄이 들고 나는 까닭은 어느 머신이 잡을 돌렸나다(F22~F24). 실패 길은 이미 보낸다(F25). `rcm logs` 의 끝까지 읽기는 Q14 로 따로 묻는다 |
| Q9 | POLICY | 게이트 포트 충돌을 rcm 이 어떻게 다루나? | a: 문서만(포트 0, 또는 그룹 + `concurrency_scope = "host"`) · b: 잡마다 빈 포트를 `RCM_` 변수로 준다 · c: 겹치는 잡을 막는다 | a | 어느 안이든 하류 스크립트를 고쳐야 한다. b 는 세 구현에 넣어야 하고 bind 뒤 놓은 포트는 남이 가져갈 수 있다. 막는 기능은 이미 설정으로 있다(F28) |
| Q10 | POLICY | 클라이언트 최소 판을 올리나? | a: 올리지 않는다(결정 83), 문서에 이유 · b: 1.0.0 으로 올린다 | a | b 는 결정 83 을 뒤집고 오늘 잘 도는 고정된 옛 클라이언트의 `rcm check` 를 빨갛게 만든다. 따라가기가 기본이다 |
| Q11 | POLICY | 오너의 Windows 기기(linux 풀)에서 rcm-ci 를 돌리는 일은 언제 하나? | a: 1.0.1 뒤 M16 명세로(§6 #17 이 PR7 뒤에 연다) · b: 1.0.1 에 넣는다(이 명세를 다시 연다) | a | 「Mac 만 rcm/ci 를 올린다」(CONTRIBUTING.md:166-168)를 바꾸는 일이고, 토큰 자리와 초록의 이어짐을 정해야 하며, 그 기기의 가동과 열린 #353 에 기댄다(F32~F35) |
| Q12 | POLICY | 1.0.1 을 main 에 머지하고 운영에 반영하나? | a: PR7 머지 뒤 dev → main · 태그 · 큐가 빌 때 반영(메인 세션) · b: main 머지까지만, 반영은 오너가 따로 | a | 「1.0.1 작업 진행해」가 반영까지 승인하는지는 글에서 정해지지 않는다 |
| Q13 | POLICY | `duration_key_inputs` 가 긴 입력(`max_length` > 256)을 가리키면? | a: 설정 오류로 거절 · b: 허락하고 값을 그대로 키에 쓴다 · c: 허락하고 키에는 앞 256자만 쓴다 | a | 소요 시간 키는 값을 그대로 이어 붙인다(`core/inputs.py:89-95`). 긴 값이면 값마다 버킷이 생겨 추정이 쌓이지 않는다(b). c 는 다른 값이 한 버킷에 조용히 섞인다. a 는 요청에 없는 새 거절이지만 오늘 있는 설정은 거절되지 않는다(`max_length` 가 새 키) |
| Q14 | POLICY | `--follow` 없는 `rcm logs N` 이 4 MiB 에서 멈추는 것을 고치나? | a: 빈 읽기나 앞으로 가지 않는 offset 까지 읽는다(문서에 적힌 출력이 바뀜) · b: 그대로 두되 잘렸으면 stderr 한 줄과 0 이 아닌 종료 · c: 그대로 | a | 오늘은 조용한 잘림이고 종료 0 이다(F26, PLAN 「fail-open 금지」). a 는 서버를 바꾸지 않고, 머리글이 없는 서버에서는 오늘처럼 한 번 읽는다(F49). 하류 로그가 4 MiB 를 넘는지는 E4 |
| Q15 | POLICY | 알림 훅의 `RCM_INPUTS` 가 4096 바이트를 넘으면? | a: 64 KiB 까지 통째(글자 정리는 오늘처럼, DEL 만 빠진다), 넘으면 빈 값 · b: 오늘처럼 4096 바이트에서 자른다 · c: 자르되 새 변수 `RCM_INPUTS_TRUNCATED=1` 을 단다 | a | 오늘 잘린 값은 JSON 으로 읽히지 않는다(F48). 4096자 입력 하나가 JSON 으로 48 KiB 까지라 이 명세가 그 길을 연다. a 는 4096 바이트 이하를 바이트까지 그대로 두고(F58) 훅 계약에 변수를 더하지 않는다. 통째 값은 URL 본문과 `GET /jobs/N` 에 늘 있다 |
| LANE | POLICY | PR 마다의 검사 레인 | §5 대로: PR1 full · PR2 full · PR3 full · PR4 full · PR5 full · PR6 short · PR7 short | §5 대로 | §5 의 검사 레인 칸. PR3 은 2판의 short 에서 full 로 바꿨다(경로 다루기, 검토 R2-B-7) |
| E1 | EXTERNAL | 하류의 `scripts/rcm/rcm_candidate.py` 에 `# generated by rcm-store-connect` 표식이 있나, 그 내용에 `include_entries` 가 있나, 하류의 `.claude/skills/rcm-store-connect/templates/rcm_candidate.py` 는 어느 판인가 | 메인 세션이 하류를 읽기 전용으로 | — | 표식이 없으면 Q6 a 도 `skipped` 로 끝난다(그때는 하류가 `--force` 를 한 번). 막지는 않는다 |
| E2 | EXTERNAL | 하류가 다시 돌리기에 넘기는 값의 가장 긴 길이(지금 쪼개는 잡 수)와, 그 프리셋의 다른 string 입력 수 | 메인 세션이 하류 스크립트 · 운영 잡 입력을 읽기 전용으로 | — | 4096 이 모자라거나 다른 입력이 합을 많이 먹으면 Q1 의 상한을 다시 본다. 막지는 않는다 |
| E3 | EXTERNAL | 운영에서 `[rcm] checked out` 줄이 없는 git_ref 잡이 원격 워커가 돈 잡과 일치하나 | 메인 세션이 운영 DB 를 `sqlite3 -readonly` 로 · 잡 로그를 읽기 전용으로 | — | §4.5 의 원인을 실측으로 확인한다. 막지는 않는다 |
| E4 | EXTERNAL | 하류 잡 로그 가운데 4 MiB 를 넘는 것이 있나 | 메인 세션이 운영 `jobs/*/log.txt` 크기를 읽기 전용으로 | — | 결정 738(Q14)의 영향 범위. 막지는 않는다 |

2판의 Q8 은 자재화 줄과 끝까지 읽기를 한 질문으로 물었다(a: 자재화 줄과 끝까지 읽기 · b: 끝까지 읽기만 · c: 하지 않음). 3판은 결정 738 도 오너에게 묻는 결정이 되어서 둘을 따로 묻는다. Q8 은 결정 737 을, Q14 는 결정 738 을 묻는다(검토 R2-A-7).

## 12. 격리 반박에서 바뀐 것

### 12.1 명세 검증 1라운드(2판)

출처는 `.verify/handoff/m15/R1-A.md` 다. 격리 검증자 하나가 스냅숏 `snap1` 을 보고 썼다. 무엇을 바꾸기 전에 지적마다 기준 sha 의 코드와 대조했다.

| 반박 | 등급 | 1판 | 2판 | 결정 |
|---|---|---|---|---|
| R1-F1 | HIGH | RQ21: F 아래 클라이언트의 `client` 줄이 `below min client vF` 를 담는다 | 코드대로: 서버가 더 높으면 FAIL 줄의 글은 `older`(`cli.py:849`). `below min client vF` 는 서버 판이 클라이언트보다 높지 않을 때만 → RQ47 로 따로 | 지적이 맞다. RQ21 고침, RQ47 더함, 사실 F42 |
| R1-F2 | HIGH | RQ10: `RCM_LABEL` 없는 다섯 경우 모두 `GET /api/jobs/N` 0회 | 비밀이 없으면 `_chain_root` 가 이미 GET 한다(`cli.py:2044-2047`). (1)~(3) 은 GET 0회, (4)(5) 는 GET 하나 뒤 POST 하나로 경우마다 요청 목록을 적었다. `_chain_root` 는 비밀 찾기이지 새 주인 확인이 아니다 | 지적이 맞다. RQ10 · §4.2 · F16 고침 |
| R1-F3 | MED | 선언 합만 4096 이하 | 선언이 있는 프리셋은 입력 길이 합(선언 없는 string 256, choice 는 가장 긴 선택지)이 4096 이하. 선언 없는 프리셋은 검사하지 않는다 | 지적이 맞다. §4.1 · F8 · 결정 728 · RQ33 고침, RQ46 더함 |
| R1-F4 | MED | PR2 · PR3 · PR4 가 한국어 거울을 안 적음, PR6 은 「그 절이 있으면」 | `docs/commands.ko.md` · `docs/usage.ko.md`(필요하면 `README.ko.md`)를 영어 원문을 고치는 PR 의 shared 에 적고 거울 확인 행을 둔다 | 지적이 맞다. §5 · §4.6 · F45, RQ20 고침, RQ39 · RQ40 · RQ41 더함 |
| R1-F5 | MED | `examples/server.toml` 이 PR1 에 없음 | PR1 이 `qa-smoke` 의 `device` 에 `max_length = 64` 를 더하고 `tests/test_examples.py` 에 시험 하나 | 지적이 맞다. §4.1 · §5 · F46, RQ38 더함 |
| R1-F6 | MED | §4.11 에 `rcm skills install` · `rcm logs` 가 없음 | §4.11 에 두 행. `cmd_skills` docstring 의 계약을 이름으로 적고 왜 조용한 되돌림이 아닌지(줄 · `.bak` · 표식은 파일의 자기 선언)를 적었다 | 지적이 맞다. §4.4 · §4.11 · F43 고침 |
| R1-F7 | MED | `--by` 를 다루지 않음. 120자 「자름」 | 원칙(세션이 직접 낸 잡은 그 세션의 것)으로 정함: `rcm run` 이 상태 파일 항목에 `session_label` 을 남기고 세션의 잡 = 이름표 또는 세션 기록. 120자는 자르는 게 아니라 서버가 400 으로 거절한다(`server.py:5011-5013`) — 지적의 「자름」은 틀렸고 문서화만 받아들였다 | 일부 맞다. §4.2 · §4.11 · §9 · 결정 731 · Q2, RQ42 · RQ43 더함, RQ39 에 120자 |
| R1-F8 | MED | 오너 기기의 호스트 이름이 인용 밖 본문 곳곳에 | 인용 밖에서는 「오너의 Windows 기기(linux 풀)」 · 「빌드 머신」. §8 이 이 판에서 정함 | 지적이 맞다. 머리 인용 아래 용어 · §0 · §1 · §3 · §4.9 · §8 · §9 · §11 고침 |
| R1-F9 | MED | `--keys` 가 판 문자열만 비교 | 판이 같아도 클라이언트가 `editable` · `source` 설치면 거절. 서버가 개발 트리인 경우는 남는 구멍으로 §4.3 · §9 에 적었다 | 지적이 맞다. §4.3 · F47 · 결정 734 · Q5, RQ45 더함 |
| R1-F10 | LOW | `cli.py:3159-3165`, `cli.py:3209` | `cli.py:3160-3166`, 이름표 칸 `cli.py:3211`, 줄 찍기 `cli.py:3210-3214` | 지적이 맞다. F11 · F13 · F17 · Q4 고침 |
| R1-F11 | LOW | 사실 번호 F18 이 두 표에 | 키 목록 사실을 F37 · F38 · F39 로 바꿨다. F18 은 템플릿 사실 하나 | 지적이 맞다. §3 · Q5 고침 |
| R1-F12 | LOW | RQ20 이 「`src/` 변경 0」을 문서 시험으로 단언 | RQ20 은 문서 글만 본다. `src/` 변경 없음은 §6 #13 의 검토 항목(2판 번호로는 #11, 4판에서 바로잡음) | 지적이 맞다. RQ20 · §6 고침 |
| R1-F13 | LOW | Rust 호출 자리를 구현자에게 맡김 | `materialize_git` 이 `o: &Arc<Observed>` 를 받는다. `run_one` 이 이미 `o` 를 가지고 있어 `job_id` 로 찾을 필요가 없다. 파일은 `worker.rs` 하나 | 지적이 맞다. §4.5 · F44 · §5 고침 |
| R1-F14 | LOW | PR6 「차례 없음」, 「더하기만」으로 충돌이 없다고 봄 | 머지 차례 PR0 → PR2 → PR1 → PR5 → PR3 → PR4 → PR6 → PR7, 머지 전에 `origin/dev` 를 합치고 `rcm/ci` 를 다시 받는다 | 지적이 맞다. §5 · 결정 744 고침 |
| R1-S1 | HIGH(재료 작성자가 찾음) | RQ7: 같은 트리로 합류한 잡은 두 목록에 모두 든다(합류자 이름표가 맞는다) | 같은 토큰의 합류는 합류자 행을 남기지 않는다(`store.py:3327`) — 이름표 규칙으로는 안 보인다. 세션 기록으로 든다(R1-F7 과 같은 장치). RQ7 을 서로소만 보게 줄이고 RQ44 · RQ48 로 나눴다 | 시험이 코드가 하지 않는 일을 단언했다. F40 · §4.2 · RQ7 고침 |
| R1-S2 | MED(재료 작성자가 찾음) | 세션 이름표를 앞뒤 공백을 잘라 비교 | 받은 그대로 비교한다 — `rcm run` 이 보내는 값과 같아야 자기 잡이 맞는다(`config.py:2361-2362`) | §4.2 · 머리 용어 고침 |
| R1-S3 | LOW(재료 작성자가 찾음) | §3 F32 · F35 가 GitHub 로그인을 그대로 인용 | 경로만 적는다 | §3 · §8 고침 |
| R1-S4 | LOW(재료 작성자가 찾음) | §1 6행이 찾기 줄의 근거로 F25 를 듦 | F27(찾기 줄은 stderr). F25 는 실패 길 | §1 고침 |

고치지 않은 MED 와 LOW 는 없다. 검토가 지적이 아니라 제안으로 남긴 것은 둘이다. 한국어 거울을 §5 의 owns/shared 표에 적으라는 제안은 받아들였다. RQ19 의 20초 대기는 이번 라운드에서 바꾸지 않았다. 라운드 중에는 새 설계를 하지 않기 때문이다. 행의 결과가 지켜지는 한 구현하는 쪽이 더 짧은 대기나 bind 장벽을 써도 된다.

### 12.2 시나리오 작성자 표에서 바뀐 것

1판의 표를 그대로 두고 2판, 3판, 4판, 5판에서 더한 행을 끝에 적었다.

| 행 | 작성자 표 | 이 판 | 까닭 |
|---|---|---|---|
| RQ1 · RQ4 | 선언 방법 `undecided (owner)` | Q1 기본값(`max_length` 4096)으로 채움. RQ4 는 「본문 한도에 걸리지 않는다」 쪽으로 정함 | 결정 727 · 728 |
| RQ6 | `/api/status` 크기 「계획이 정한 상한」 | 잡 20개 × 4096자 + 오늘 크기 | 결정 728 |
| RQ7 · RQ9 | 식별자 · 막기/경고 `undecided` | `RCM_LABEL`, 막음 + `--any-requester` | Q2 · Q3 기본값 |
| RQ12 · RQ13 | 낼 자리 `undecided`, 옛 서버에 「서버가 안 준다」 | `rcm presets --keys`, 판이 다르면 거절(2) | Q5 기본값 |
| RQ16 | 택일 `undecided` | 지금 동작(멈춤 + `--into`)을 잠금 | Q7 기본값 |
| RQ19 | 처리 방식과 무관한 보존 행 | PR6 의 e2e 로 둠 | — |
| RQ20 | 세 안 (A) (B) (C) | (C) 문서만 | Q9 기본값. (A) · (B) 는 오너가 다르게 답하면 되살린다 |
| RQ21 | 하한 값 `undecided` | 하한을 바꾸지 않는 보존 행 | Q10 기본값 |
| RQ22 | 하한을 올린 서버가 옛 클라이언트를 받는다 | 뺐다 | 하한을 올리지 않는다(Q10). 오늘 동작은 `tests/test_server_client_version_log.py` 가 잠근다 |
| RQ23 | 새 하한 값과 알리는 방식 | 뺐다 | 같은 까닭. 바꿀 값이 없다 |
| RQ26 ~ RQ29 | 오너의 Windows 기기(linux 풀)의 rcm-ci | 뺐다 → M16 명세로 | Q11 기본값 |
| RQ24 | 「화면 목록은 계획이 정한다」 | 웹 큐 화면의 머신 절 하나 | 결정 741 |
| RQ31 ~ RQ35 · RQ37 | 없음 | 더함 | 코드에서 찾은 4 MiB 끊김(RQ31), 원격 전송의 단위 행(RQ32), 설정 검증(RQ33), 상태 문서 키(RQ34), 웹 순수 함수(RQ35), 취소 보호의 fail-closed(RQ37) |
| (뺀 행 목록) | 「웹 「내 잡」 패널과 새 세션 필드」 | 그대로 범위 밖 | 웹 패널은 바꾸지 않는다(§1) |
| RQ38 ~ RQ48 | 없음 | 2판에서 더함 | 명세 검증 1라운드(12.1): 예시 파일(RQ38), 한국어 거울(RQ39 ~ RQ41), `--by`(RQ42 · RQ43), 같은 토큰 합류(RQ44 · RQ48), 개발 설치(RQ45), 최악 본문(RQ46), 같은 판의 하한(RQ47) |
| RQ49 ~ RQ67 | 없음 | 3판에서 더함 | 명세 검증 2라운드(12.3): 문서 행(RQ49), 세션 비밀 고르기(RQ50 · RQ56), 이름표 규칙(RQ51 · RQ52), 사슬(RQ53), 비밀을 직접 준 취소(RQ54), 기록이 사라진 잡(RQ55), 알림 훅(RQ57), `(live)` 행의 pytest 짝(RQ58 ~ RQ64), `rcm logs` 멈춤(RQ65), 자격 시험(RQ66 · RQ67) |
| RQ4 · RQ12 · RQ25 · RQ34 · RQ37 · RQ39 | 2판 행 | 고침 | RQ4 에 `rcm run` 이 413 에 닿는 준비(c), RQ12 에 설치 종류 바꿔 끼우기, RQ25 의 다시 점검 버튼 조건, RQ34 에 bool · int 의 null, RQ37 에 401 · 403, RQ39 에 `docs/configuration.md` |
| RQ68 ~ RQ70 | 없음 | 4판에서 더함 | 명세 검증 3라운드(12.4): 감시기의 취소(RQ68), `rcm skills install` 의 심볼릭 링크 · 보통 파일이 아닌 사본(RQ69), `.bak` 이름과 권한(RQ70) |
| RQ3 · RQ8 · RQ12 · RQ15 · RQ24 · RQ33 · RQ37 · RQ38 · RQ39 · RQ40 · RQ43 · RQ45 · RQ49 · RQ57 · RQ58 · RQ59 · RQ62 · RQ66 | 3판 행 | 고침 | RQ3 · RQ58 · RQ59 에 astral 글자, RQ8 에서 닿지 않는 1.0.0 클라이언트 절을 뺌, RQ12 의 단언을 `unknown key(s)` 없음으로 좁힘, RQ15 (c) 가 `.bak` 이름을 말함, RQ24 · RQ62 의 「`host_key` 없는 워커」를 「보내지 않는 워커(`worker:<이름>`)」로, RQ33 에 `listing_json`, RQ37 의 401 · 403 은 2, RQ38 에 템플릿 `server.toml` · 설명 줄, RQ39 에 종료 코드와 두 번째 취소, RQ40 에 심볼릭 링크와 따라가기, RQ43 에 두 번째 취소, RQ45 에 `--keys --json`, RQ49 에 `listing_json` 과 `pattern`, RQ57 에 DEL, RQ66 에 Rust 시험과 같은 URL 꼴 |
| RQ10 · RQ11 · RQ14 · RQ21 · RQ25 · RQ31 · RQ34 · RQ47 · RQ52 · RQ56 · RQ57 | 3판 행 「기준 커밋과 같다」 | 「시험에 적힌 기준 커밋의 값」 | 기준 커밋을 시험이 돌리지 않는다. §7 머리의 golden 규칙(검토 R3-B-3) |
| RQ71 · RQ72 | 없음 | 5판에서 더함 | 명세 검증 4라운드(12.5): 릴리스 드라이버의 취소(RQ71), 감시기의 실패한 취소를 다시 하기(RQ72) |
| RQ37 · RQ40 · RQ68 · RQ69 · RQ70 | 4판 행 | 고침 | RQ37 에 (f) 짝지은 클라이언트, RQ40 에 「`--force` 로도 쓰지 않는다」, RQ68 은 사건 줄을 통째로 견주고 (e)(f) 답 없음을 더하고 아무것도 확인하지 않던 「`RCM_LABEL=w`」 절을 뺌, RQ69 에 끝줄과 POSIX, RQ70 에 (c) 실패 때 임시 파일 · (d) setuid 와 POSIX |

RQ36 은 쓰지 않는다.

### 12.3 명세 검증 2라운드(3판)

출처는 `.verify/handoff/m15/R2-A.md` 와 `.verify/handoff/m15/R2-B.md` 다. 격리 검증자 둘이 스냅숏 `snap2` 를 차례로 보고 썼다. 지적마다 기준 sha 의 코드와 대조했다. 틀린 지적은 없었다.

| 반박 | 등급 | 2판 | 3판 | 결정 |
|---|---|---|---|---|
| R2-B-1 | HIGH | §4.5 가 `_materialize(self, spec, job, observer)` 로 인자를 필수로 더함 | `observer=None` 키워드 기본값, tree 갈래 그대로. 두 인자로 부르는 `tests/test_tree_cache_m11.py:180-185` 는 고치지 않는다 | 지적이 맞다. F50 · F44 · §4.5 · §5 · §9 · 결정 737 고침 |
| R2-A-1 | MED | 오너 말 인용에 기기 이름이 남음(머리 인용, §1 10행, §8) | 인용 안은 「[오너 기기]」 「[빌드 머신]」, 원문은 레포 밖 `requests.md` 에만 | 지적이 맞다. 머리 인용 · §1 · §8 고침 |
| R2-A-2 | MED | PR0 이 PLAN.md 122 · 770 · 876 을 고치지 않음 | PR0 이 여섯 줄(122 · 178 · 503 · 770 · 811 · 876)을 결정 페이지의 답대로 고친다 | 지적이 맞다. §5 · §6 #1 · F15 · F17 · §9 고침 |
| R2-A-3 | MED | `tests/test_docs_inputs_m15.py` 와 `docs/configuration.md` 글에 행이 없음 | RQ49 | 지적이 맞다 |
| R2-A-4 | MED | M16 명세를 쓰는 일이 §5 · §6 에 없고 §0 · §2 가 나눔을 확정처럼 적음 | §6 #17(Q11 의 답이 계기), §0 · §1 · §2 · §4.9 는 「Q11 기본값이면」 | 지적이 맞다 |
| R2-B-2 | MED | `rcm cancel` 의 비밀 고르기가 세션을 모름 — 같은 토큰의 나중 합류 항목을 집어 `left: true` | `find` · `_find` 에 `session_label`: 같은 세션 → 키 없음 → 없음, 다른 세션 항목은 고르지 않는다 | 지적이 맞다. F51 · §4.2 · 결정 732 · Q3, RQ50 · RQ56, 변이 하나 |
| R2-B-3 | MED | 알림 훅 `RCM_INPUTS` 가 4096 바이트에서 잘린 JSON 이 됨을 다루지 않음 | 결정 747(⛔ Q15): 64 KiB 까지 통째, 넘으면 빈 값 | 지적이 맞다. F48 · §4.1 · §4.11 · §5 · §9, RQ57, 변이 하나 |
| R2-B-4 | MED | `(live)` 행 RQ3 · RQ6 · RQ17 · RQ24 · RQ25 에 pytest 짝이 없음 | 짝 행 RQ58 ~ RQ64(e2e · e2e(Rust) · 브라우저). RQ30 은 짝 없음과 그 까닭을 적음 | 지적이 맞다. F55 · §7 머리 |
| R2-B-5 | MED | RQ4 의 「`rcm run` 은 종료 2」에 닿는 준비가 없음 | RQ4 (c): 선언 없는 프리셋, 입력 22개 × 256 astral 글자. 413 → 2 는 `cli.py:1379` | 지적이 맞다. F54 · §4.1 |
| R2-B-6 | MED | §4.2 규칙 다섯에 행이 없음(그대로 비교, 빈 값, 사슬, 비밀을 직접 준 취소, 기록이 사라진 잡) | RQ51 · RQ52 · RQ53 · RQ55. (d) 는 정하지 않았었다 → 비밀을 직접 주면 보호를 거치지 않는다(RQ54, 결정 732, Q3) | 지적이 맞다 |
| R2-A-5 | LOW | `rcm top` 과 `rcm eta` 가 32자를 지킨다 | `rcm top` 만. `rcm eta` 에는 ident 칸이 없다 | 지적이 맞다. F17 · §4.2 · 결정 733 |
| R2-A-6 | LOW | 표식 규칙이 `owned()` 와 같다 | rcm 은 표식만 본다(`owned()` 보다 좁다). 어긋나면 「쓰지 않음」 쪽 | 지적이 맞다. 넓히지 않고 좁음을 적었다. F20 · §4.4 · 결정 735 · Q6 |
| R2-A-7 | LOW | 결정 730 · 738 이 추천 | ⛔ Q13 · Q14. 같은 까닭으로 새 결정 747 도 ⛔ Q15. Q8 은 자재화 줄만 묻는다 | 지적이 맞다 |
| R2-A-8 | LOW | 잡 문서 읽기의 401 · 403 에 종료 코드가 없음 | 404 밖의 모든 실패 → 보내지 않고 3 | 지적이 맞다. §4.2 · 결정 732 · RQ37 |
| R2-A-9 | LOW | RQ12 의 wheel 설치 준비가 없음 | 시험이 `follow.install_kind` 를 `"wheel"` 로 바꿔 끼운다 | 지적이 맞다 |
| R2-A-10 | LOW | `docs/configuration.md:3360` 의 `RCM_LABEL` 이 PR2 에 없음, `join_key` 줄 113-116 | PR2 shared 와 RQ39 에 더함, `core/queue.py:114-117` | 지적이 맞다. F53 · §4.1 |
| R2-B-7 | LOW | PR3 레인 short | full(경로 다루기: `.claude/skills/` 밖의 파일과 `.bak`) | 지적이 맞다. §5 · 결정 745 · LANE |
| R2-B-8 | LOW | 이름표 줄 `cli.py:1133-1137` | `cli.py:1138` | 지적이 맞다. F14 · §4.2 |
| R2-B-9 | LOW | `rcm logs` 가 빈 읽기에서만 멈춤 | 다음 offset 이 앞으로 가지 않아도 멈춤 | 지적이 맞다. F49 · §4.5 · RQ65, 변이 하나 |
| R2-B-10 | LOW | 기존 Rust 단언(`worker.rs:7324`)이 바뀌는 것과 자격 시험의 연결이 없음 | PR4 가 그 단언을 고치고, Rust 자격 시험에 단언 하나를 더하고(RQ67), Python 짝을 둔다(RQ66) | 지적이 맞다. F52 · §5 · §9 |
| R2-B-11 | LOW | bool · int 의 `max_length` 가 256 | null(길이 검사가 없다) | 지적이 맞다. §4.1 · 결정 729 · RQ34, 변이 하나 |
| R2-B-12 | LOW | 1.0.0 으로 되돌리기 위험이 없음 | §9 행, `docs/configuration.md` 와 CHANGELOG 의 주의(RQ49), §2 · §10 | 지적이 맞다 |
| R2-B-13 | LOW | 기기 이름이 공개 문서에 | R2-A-1 과 같이 고침 | 지적이 맞다 |
| R3-S1 | LOW(재료 작성자가 찾음) | RQ25 「다시 점검 버튼은 머신마다」 | 점검이 있는 머신 줄마다(admin) — `web/app.js:1551` | 행이 코드가 하지 않는 일을 단언했다. RQ25 고침, RQ63 도 같은 조건 |

고치지 않은 MED 와 LOW 는 없다. R2-A 가 열어 보지 않았다고 적은 인용(`server.py` 4879 등)은 2판에서 확인한 그대로다. R2-A 의 제안 네 가지(대괄호로 가리기, M16 행, PLAN.md 세 줄, 문서 행)는 받아들였다. R2-B 의 제안 넷(기본값 None, 세션 우선, 알림 표식 또는 사실, offset 멈춤)도 받아들였다. 알림은 표식 변수 대신 빈 값을 골랐다(Q15).

### 12.4 명세 검증 3라운드(4판)

출처는 `.verify/handoff/m15/R3-A.md` 와 `.verify/handoff/m15/R3-B.md` 다. 격리 검증자 둘이 스냅숏 `snap3` 을 차례로 보고 썼다. 지적마다 기준 sha 의 코드와 대조했다. in 파일이 R3-A-1 · R3-A-3 · R3-B-1 · R3-B-2 의 고침 방향을 정했고 이 판은 그대로 따랐다.

| 반박 | 등급 | 3판 | 4판 | 결정 |
|---|---|---|---|---|
| R3-A-1 | HIGH | PR1 이 `examples/server.toml` 만 고침. `tests/test_packaging.py:57-63` 이 템플릿과 바이트 같기를 요구 | PR1 이 `src/remote_ci_monitor/templates/server.toml` 도 같은 바이트로 고친다. 시험 `test_template_matches_the_example_byte_for_byte[server.toml]` 을 §5 · RQ38 에 이름으로 적음. §5 에 예시 · 템플릿 규칙 줄 | 지적이 맞다(`cmp` 로 두 파일이 같음을 확인). F56 · §4.1 · §5 · §6 #2 · §9 · RQ38 |
| R3-A-2 | MED | §0 · §2 가 Q11 기본값을 정한 것처럼 범위를 적음 | 범위는 Q11 이 a 일 때만 선다. Q11 의 답 전에는 PR0 을 머지하지 않는다 | 지적이 맞다. §0 · §2 · §5 · §6 #1 · §9 · 결정 744 |
| R3-A-3 | MED | 주인 확인 GET 의 401 · 403 → 3 | 404 밖의 4xx(401 · 403 등) → 2(POST 의 `cli.py:2073` 과 같게), 닿지 않음 · 5xx → 3. GET 도 `_pair_client_fail` 을 먼저 지난다. 문서에 종료 코드를 적음 | 지적이 맞다. F60 · §4.2 · §4.11 · 결정 732 · Q3 · RQ37 · RQ39, 변이 하나 |
| R3-A-4 | MED | RQ24 · RQ62 의 「`host_key` 없는 워커」 | 서버가 `worker:<이름>` 을 준다(`capabilities.py:289-291`). null 은 RQ35 만 본다 | 지적이 맞다. F67 · §4.7 · RQ24 · RQ62 |
| R3-A-5 | LOW | 용어 줄과 RQ33 에 `listing_json` 65536 이 없음 | 용어 줄에 더함. 선언을 둔 프리셋의 `listing_json` 은 늘 거절되고 의도다. RQ33 에 경우 하나, 오류 글에 `listing_json 65536` | 지적이 맞다. 머리 용어 · §4.1 · §9 · 결정 728 · RQ33, 변이 하나 |
| R3-A-6 | LOW | 「한 번에 셋까지」와 물결 2 의 이른 시작이 어긋남(넷이 돔) | 동시에 짓는 PR 셋까지, 물결 2 는 시작 조건이 머지되고 자리가 날 때 PR4 · PR6 · PR3 차례 | 지적이 맞다. 상한을 지키는 쪽을 골랐다. §5 · §6 · 결정 744 |
| R3-A-7 | LOW | §12.1 R1-F12 의 「§6 #11」 | 「§6 #13」 | 지적이 맞다 |
| R3-A-8 | LOW | 빈 머리 「4.8 (4.6 에 합쳤다)」 | 머리를 지우고 §4 첫 줄에 4.8 을 쓰지 않는다고 적음(뒤 번호를 가리키는 곳이 많아 당기지 않음) | 지적이 맞다 |
| R3-A-9 | LOW | M14 항목이 CHANGELOG 「10-11줄과 17줄」 | 11 · 12줄과 18줄 | 일부 맞다. 지적은 11 과 18 을 말했지만 12줄도 #383 의 둘째 항목이다(`grep -n "#38[2-5]" CHANGELOG.md`) |
| R3-A-10 | LOW | `--keys` 와 `--json` 을 같이 주면 무엇이 나는지 없음 | 서로 배타, argparse 종료 2 | 지적이 맞다. §4.3 · §4.11 · 결정 734 · RQ45 (e) |
| R3-A-11 | LOW | `duration_key_inputs`, 이름표 그대로 · 빈 값, `--any-requester`, `.bak` 쓰기에 변이가 없음 | 변이 다섯 더함(`m15-duration-key-long-input-allowed`, `m15-session-label-stripped`, `m15-session-label-blank-set`, `m15-any-requester-ignored`, `m15-skills-bak-not-written`). 변이가 없는 행과 까닭을 §7.2 에 적음 | 지적이 맞다 |
| R3-A-12 | LOW | 예시의 입력 키 설명 줄(`:174`)에 `max_length` 가 없음 | 설명 줄에 더하고 템플릿에도 같은 바이트 | 지적이 맞다. F46 · §4.1 · RQ38 |
| R3-B-1 | MED | `rcm skills install` 이 심볼릭 링크 · `.bak` 덮기 · 권한을 정하지 않음 | `lstat` 으로 성분과 대상을 보고 보통 파일이 아니면 `--force` 에도 `skipped` · 종료 1. `.bak` 는 비어 있는 첫 이름(`.bak`, `.bak.1` …)에 `O_EXCL` 로. 새 사본과 `.bak` 는 옛 권한 | 지적이 맞다(`cli.py:7165-7180`, 스킬 `SKILL.md:207` · `:215`). F64 · §0 · §4.4 · §4.11 · 결정 735 · Q6 · §9, RQ69 · RQ70, 변이 셋 |
| R3-B-2 | MED | 레포 안의 `rcm cancel` 호출자를 보지 않음 | 감시기 템플릿이 `--any-requester` 를 붙이고 종료 코드를 본다. 옛 rcm 이 플래그를 모르면 플래그 없이 다시 부른다(재료 작성자가 더함, 아래 R4-S2). 기존 argv 단언 다섯을 고침 | 지적이 맞다(`rcm_ci_watch.py:775-791`). F61 · §2 · §4.2 · §4.11 · §5 · §9 · 결정 732 · Q3, RQ68, 변이 둘 |
| R3-B-3 | MED | RQ8 의 1.0.0 클라이언트 절이 pytest 로 닿지 않음. 「기준 커밋과 같다」 행의 기대값 출처가 없음 | RQ8 에서 그 절을 뺌(PR2 는 서버의 잡 문서를 바꾸지 않는다, §4.11). §7 머리에 golden 규칙: 기대값은 시험 안의 상수이고 기준 커밋에서 한 번 얻는다 | 지적이 맞다 |
| R3-B-4 | MED | RQ58 · RQ59 가 BMP 글자만 | astral 글자를 넣음. Rust 읽개는 `outbox.rs:412-432` 에서 짝을 풀고 단위 시험 `rw3_json_reads_what_python_reads` 가 있다. claim 을 거친 길은 RQ58 · RQ59 가 처음 본다 | 지적이 맞다. 「unknown」은 풀렸다(F68). Rust 는 `serde_json` 이 아니라 자기 읽개다 |
| R3-B-5 | LOW | 4096 바이트 이하가 오늘과 바이트 같다는 말이 DEL 에서 틀림 | `sanitize_text` 의 글자 정리는 남기고 자르기만 뺀다. 그러면 DEL 도 오늘과 같다. RQ57 (d) | 지적이 맞다. F58 · §4.1 · §4.11 · 결정 747 · Q15 |
| R3-B-6 | LOW | 「선언이 있는 프리셋은 본문 한도에 닿지 않는다」가 int 와 본문의 나머지를 빼먹음. 오류 글이 `listing_json` 을 말하지 않음 | 「RQ46 이 잰다」로 약하게, int 입력(4300 자리까지, F57)은 세지 않음을 적음. 오류 글에 `listing_json 65536` | 지적이 맞다. F8 · F57 · §4.1 · §9 · 결정 728 |
| R3-B-7 | LOW | 긴 값에 운영자의 `pattern` 이 서버 스레드에서 도는 일을 말하지 않음 | `docs/configuration.md` 에 주의 한 줄, §9 행 | 지적이 맞다. F59 · RQ49 |
| R3-B-8 | LOW | 첫 취소 뒤 세션 기록이 지워져 두 번째 취소가 거절되는 일을 말하지 않음 | 문서에 적고 RQ43 이 잠근다. 기록을 남기는 안은 이 라운드에서 새 설계라 하지 않았다 | 지적이 맞다. F62 · §4.2 · §9 · RQ39 · RQ43 |
| R3-B-9 | LOW | 원격 로그로 가는 워커 경로와 두 번 가는 stderr 를 말하지 않음 | F25 가 받아들인 규칙이고 로컬 레인이 오늘 같은 꼴이다(`worker.py:757-758`). 중복은 「어느 길에서나 같은 로그」라서 그대로 | 지적이 맞다(사실). 고침은 문서만. F66 · §4.5 · §9 |
| R3-B-10 | LOW | 옛 클라이언트의 판 내림과 표식 있는 `.bak` 를 말하지 않음 | 판은 견주지 않고 더 새 바이트는 `.bak` 에, 문서가 따라가는 rcm 을 권함. `.bak` 가 `OWNED` 에 드는 것은 해가 없다 | 지적이 맞다. F65 · §4.4 · §9 · RQ40 |
| R3-B-11 | LOW | RQ12 가 키마다 값까지 맞는 설정을 요구 | 단언은 `unknown key(s)` 가 없다는 것뿐 | 지적이 맞다 |
| R3-B-12 | LOW | `--mine` 의 M5h 한계를 인용하지 않음 | 인용함. 다만 `docs/m5h-workplan.md:350` 은 한계가 아니라 §7 「안 만드는 것」의 한 줄이라 뒤집기로 적었다 | 지적이 맞고 무게는 더 크다. F15 · §4.2 · §4.11 · 결정 731 · Q2 |
| R4-S1 | LOW(재료 작성자가 찾음) | `tests/conftest.py` 의 autouse 격리가 `RCM_LABEL` 을 지우지 않음 | PR2 가 지운다 | F63 · §4.2 · §5 · §6 #6 · §9 |
| R4-S2 | LOW(재료 작성자가 찾음) | 감시기가 `--any-requester` 를 붙이면 옛 rcm(판 고정, 1.0.0 서버를 따라감)이 argparse 로 거절 | `unrecognized arguments: --any-requester` 면 플래그 없이 다시 부른다 | §4.2 · RQ68 (c) |

고치지 않은 MED 와 LOW 는 없다. R3-A 가 「unknown」으로 남긴 둘은 풀렸다. Rust 판 e2e(`RCM_TEST_WORKER_IMPL=rust`)는 `rcm/ci` 가 돌리지 않는다. 새 e2e 행은 서버가 받은 것으로 단언하므로 `RUST_REPLACED` 에 줄을 더하지 않는다(F68). RQ66 의 URL 꼴은 Rust 시험(`worker.rs:7405`)이 같은 git 으로 이미 쓰고 Python `gitops` 도 URL 을 그대로 git 에 넘긴다. R3-B 의 제안 셋 가운데 Q11 전 PR0 머지 금지는 받아들였다(R3-A-2). RQ19 · RQ21 · RQ47 의 변이는 §7.2 에 없는 까닭을 적었다. RQ63 의 `down` 을 빨리 만드는 방법은 구현하는 쪽이 고른다(heartbeat 시한을 줄인 시험 설정 등). 행의 결과는 바뀌지 않는다.

### 12.5 명세 검증 4라운드(5판)

출처는 `.verify/handoff/m15/R4-A.md` 와 `.verify/handoff/m15/R4-B.md` 다. 격리 검증자 둘이 스냅숏 `snap4` 를 차례로 보고 썼다. HIGH 는 없었다. 지적마다 기준 sha 의 코드와 대조했다. in 파일이 R4-A-1 · R4-B-1 · R4-B-2(R4-A-3 · R4-A-4 와 함께) · R4-B-3 의 고침 방향을 정했고 이 판은 그대로 따랐다. R4-B 의 지적 E4-1 … E4-6 을 여기서는 R4-B-1 … R4-B-6 이라 부른다.

| 반박 | 등급 | 4판 | 5판 | 결정 |
|---|---|---|---|---|
| R4-A-1 | MED | 레포 안의 `rcm cancel` 호출자는 감시기 하나(F61) | 릴리스 드라이버 템플릿도 부른다(`release_driver.sh:215`, `:406`, `:407`). PR2 가 `rcm_cancel` 로 고친다: `--any-requester`, 옛 rcm 이면 다시, 끝난 잡은 취소된 것, `--abort` 는 실패하면 캐시를 남기고 종료 3(5판 마지막 라운드에서 1 → 3). 시험은 템플릿을 실제로 돌리는 새 파일 | 지적이 맞다. F61 · F69 · §2 · §4.2 · §4.11 · §5 · §6 #7 · §9 · §10 · 결정 732 · Q3, RQ71, 변이 셋. 시험 파일은 in 파일이 든 `tests/test_release_driver.py` 가 아니라 새 파일이다 — 그 파일은 러너를 가짜 드라이버로 시험한다(F69) |
| R4-A-2 | LOW | F63 의 예 `tests/test_cli_retry_m5s.py:167` | 그 시험은 `fake` 픽스처가 `:49-50` 에서 지운다. 예를 `tests/test_pairing_worker_e2e.py` 의 `home` 픽스처(`:1145`)와 그 취소 시험(`:1597-1609`)으로 바꿈 | 지적이 맞다. 결론(PR2 가 `_follow_isolation` 에서 지운다)은 그대로 |
| R4-A-3 | LOW | RQ68 (b) 의 「`cancel #12 ` 이 없다」가 실패 줄 `cancel #12 failed …` 의 앞머리와 같음 | 로그 줄의 사건 부분을 통째로 견준다: 성공은 정확히 `cancel #12 taken-over`, 실패는 정확히 `cancel #12 failed (exit 2) taken-over` | 지적이 맞다. RQ68 |
| R4-A-4 | LOW | `rcm()` 이 None(시한 · OSError)일 때 무엇을 남기는지 없음 — 오늘은 성공 줄 | None 은 실패: `cancel #N failed (no answer from rcm) <why>`, 다시 한다 | 지적이 맞다. F70 · §4.2 · §9 · RQ68 (e)(f), 변이 하나 |
| R4-A-5 | LOW | 보통 파일이 아닌 사본도 끝줄 「rerun with --force」 | 따로 세어 끝줄 `skills: <m> path(s) are not regular files — left as is; --force does not write through them`. 다른 파일 줄은 그런 파일이 있을 때만 오늘 글 | 지적이 맞다. F71 · §4.4 · §4.11 · RQ69, 변이 하나 |
| R4-A-6 | LOW | 물결 2 의 시작 차례 PR4 · PR6 · PR3 — 가장 먼저 머지할 PR3 이 가장 늦게 시작 | 시작 차례를 머지 차례(PR3 · PR4 · PR6)와 같게, 시작 조건이 머지된 첫 PR 부터 | 지적이 맞다. §5 · 결정 744 |
| R4-B-1 | MED | 주인 확인 GET 의 짝짓기 실패(J2)에 행이 없음. `after_send` 를 넘기지 않음 | RQ37 (f): 짝지은 클라이언트 · 위장 hello → 종료 2 · `nothing was sent` · 토큰 0. GET 은 `_pair_client_fail(e, after_send=False)` 로 「보내기 전」을 적는다 | 지적이 맞다. F74 · §4.2 · §4.11 · 결정 732 · Q3 · RQ37, 변이 하나 |
| R4-B-2 | MED | 실패한 감시기 취소가 줄만 바뀌고 상태는 「끝남」 — 다시 하지 않음 | 성공했을 때만 `word` · `gone_at` 을 적는다. unavailable 은 이미 `error` 를 올려 다음 바퀴가 멈추므로 `cancel_retry` 로 다시 한다. None 도 실패 | 지적이 맞다. F70 · §4.2 · §4.11 · §9 · 결정 732 · RQ68 · RQ72, 변이 셋 |
| R4-B-3 | MED | `O_NOFOLLOW` 를 이름 그대로 씀 — Windows 에서 `AttributeError` | `getattr(os, "O_NOFOLLOW", 0)`, RQ69 · RQ70 은 POSIX 행 | 고침은 따랐다. 다만 근거는 반대다: `cli.py:19-25` 는 네이티브 Windows 에서 import 전에 종료 2 로 멈추므로 오늘 그 줄에 닿지 않는다(F72). 레포 관례에 맞추는 고침이다 |
| R4-B-4 | LOW | 3 단계가 실패하면 표식이 든 임시 파일이 남을 수 있음 | 실패하면 임시 파일을 지운다. 이미 쓴 `.bak` 는 남긴다. 대상은 바이트 · 권한 그대로. 이름에서 표식을 빼는 제안은 받지 않았다 — 재개 grep 은 내용을 본다 | 지적이 맞다. §4.4 · §9 · RQ70 (c), 변이 하나, Excluded 줄 하나(프로세스가 죽는 경우) |
| R4-B-5 | LOW | 조상 확인이 그 순간의 모습이라는 말이 없음 | §4.4 · §9 에 적고 §7 Excluded(②) | 지적이 맞다. 다만 「레포가 이미 받아들인 한계」는 틀렸다: `collect.py:65-69` 는 `dir_fd` 로 그 한계를 막는다(F73). 이 명세는 막지 않는 까닭을 적었다 |
| R4-B-6 | LOW | 권한 `st_mode & 0o7777` 가 setuid · setgid · sticky 도 옮김 | `& 0o777` | 지적이 맞다. §4.4 · §4.11 · §9 · 결정 735 · RQ70 (d), 변이 하나 |
| R5-S1 | MED(재료 작성자가 찾음) | (R4-A-1 의 고침에서) 드라이버가 종료 코드를 보게 되면 이미 끝난 잡의 취소(409, `server.py:6675`)가 늘 실패가 되어 `--abort` 가 거의 늘 실패 | `rcm_cancel` 이 stderr 의 `job already finished` 를 0 으로 본다 | §4.2 · §9 · RQ71 (d), 변이 하나 |
| R5-F1 | MED | `--abort` 가 취소하지 못하면 종료 1 — 릴리스 화면이 「그 단계에서 실패 — main 은 그대로」로 읽어 아직 도는 잡을 숨긴다(`web/app.js:3453`) | 종료 3(드라이버의 「결과 모름」, `release_driver.sh:18`, 화면 `web/app.js:3455`). §4.2 · §4.11 · §9 · RQ71 (b) · 스킬 문장 | 고침(5판 마지막 라운드) |
| R5-S2 | LOW(재료 작성자가 찾음) | (R4-B-2 의 고침에서) unavailable 자리는 `word` 를 적지 않아도 다시 하지 않음 — `:1096` 이 먼저 `word = "unavailable"` 을 적어 다음 바퀴가 `:1028` 에서 돌아간다 | 그 자리만 `cancel_retry` 키. 세 자리 모두 그 키로 하는 안은 `cancel_gone` 이 일부러 두는 도는 잡까지 취소해서 버림 | §4.2 · F70 · RQ72 (b) |
| R5-S3 | LOW(재료 작성자가 찾음) | `do_abort` 의 `:406` 이 `GATE_JID` 를 보고 캐시 값을 취소함 | 한 값을 보고 그 값을 취소한다 | §4.2 |

고치지 않은 MED 와 LOW 는 없다. R4-A 가 「unknown」으로 남긴 템플릿 권한 `100644` 는 이 판에서 `git ls-files -s` 로 다시 쟀다(§3 첫 문단). R4-A 의 제안 셋은 받아들였다(드라이버를 PR2 에, 시작 차례, `O_NOFOLLOW`). R4-B 의 제안 둘 가운데 RQ68 의 「`RCM_LABEL=w`」 절은 뺐다. 가짜 rcm 은 그 값을 적지 않기 때문이다(`tests/ci_fakes.py:367-368`). RQ43 의 두 번째 취소 거절 글이 `--any-requester` 를 말하는 것은 RQ43 이 이미 단언한다.

## 13. 구현하며 바뀐 것 (Changed while implementing)

명세가 승인된 뒤 메인 세션만 이 절을 채운다.

| PR | 바뀐 것 | 까닭 |
|---|---|---|
| PR2 (#387) | §7.2 의 `die … 1` 한 줄과 달리 `--abort` 의 취소 실패는 종료 3 이다 | §4.2 · §4.11 · RQ71 이 3 이고, 1 이면 릴리스 화면이 아직 도는 잡을 「그 단계에서 실패」로 가린다 |
| PR2 (#387) | 감시기는 잡이 `retried` 가 되어도 다시 하기 키를 지운다 | 검토에서 찾았다. `TERMINAL` 에 `retried` 가 없어 보관 기한까지 매 회차 취소를 다시 보냈다 |
| PR2 (#387) | 몇 변이의 닻을 짧은 줄로 옮기고 `--mine` 은 `_session_rows` 도우미를 거친다. `m15-cancel-unread-sends` 는 `return None` 으로 바꾼다 | 줄 길이 100 · `pass` 는 동작이 아니라 `UnboundLocalError` 로 실패한다 |
| PR1 | F58 의 「`json.dumps` 가 0x7F 를 그대로 두고 `sanitize_text` 가 지운다」는 틀렸다. `json.dumps` 는 `\u007f` 로 적고 아무것도 지우지 않는다. RQ57 (d) 는 그 바이트를 기대한다 | 원칙(상한 아래는 기준 커밋과 같은 바이트)을 따랐다 |
| PR1 | 비공개 도우미 둘 대신 `core/inputs.py` 의 `effective_max_length` 하나를 쓴다. 변이 `m15-status-max-length-bool-int-number` 는 `core/status.py` 가 아니라 `core/inputs.py` 에 걸린다 | 검증과 `/api/status` 가 한 곳에서 한도를 읽는다 |
| PR1 | `docs/configuration.md` 의 긴 입력 절은 프리셋 예시 아래로 옮기지 않고, 예시 아래에 안내 두 줄과 링크를 둔다 | 옮기면 `tests/test_docs_m5s.py` 의 마커 목록 범위가 깨진다 |
| PR5 | 머신 문서가 아직 오지 않았거나 실패했을 때 머리줄은 예전 「N machines」다 | 상태 요약에는 `host_key` 가 없어 컴퓨터 수를 모른다(검토 F1) |
| PR5 | node 결과를 잇는 pytest 를 `tests/test_web_machines_group_m15.py` 에 둔다 | 명세에 자리가 없었다 |
| PR3 | 짧은 쓰기를 실패로 다루고(종료 2) 바꿔 넣기 전에 `fsync` 한다. 변이 둘을 더했다 | 검토에서 찾았다. 디스크가 차면 잘린 사본이 들어갔다 |
| PR3 | `--keys` · `skills install` 문서의 줄 목록은 표가 아니라 목록이다 | `tests/test_docs_front_door.py` 가 commands 절의 표를 명령 줄로 읽는다 |
| PR4 | RQ65 가짜 서버는 같은 경로 · 위치를 두 번째로 받으면 500 을 준다 | 그래야 `m15-logs-no-progress-loops` 변이가 시험 시간 제한이 아니라 곧바로 종료 2로 죽는다 |
| PR6 | 하한 문단은 「통신 규약이 깨질 때만 오른다」를 기본 하한에만 말하고, 서버가 보내는 값은 기본 하한과 기능 하한(취소 0.2.7 · `[presets.retry]` 0.10.0) 가운데 가장 높은 값이라고 쓴다. §4.6 의 같은 문장도 이렇게 읽는다 | 검토에서 찾았다. `server.py` 의 `_min_client_version` 이 그렇게 고른다 |
| PR6 | RQ19 장치는 `Stack` 이 아니라 lanes 2 인 프로세스 안 서버다 | `Stack` 의 워커는 lanes 1 이다 |
| 묶음 | PR1 · PR5 · PR3 · PR4 · PR6 은 겹쳐 쌓아 통합 PR 하나로 `rcm/ci` 를 한 번 돌린다 | 오너 지시(2026-12-16): CI 가 너무 오래 걸린다. 덧붙임 충돌이 PR 마다 전체 검사를 다시 부르고 있었다 |
