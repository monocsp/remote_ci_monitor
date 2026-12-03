# M11 작업 명세: 통과한 일 · 캐시 공유

> 이 문서는 M11 의 작업 명세 3판(2판에 오너의 플러그 앤 플레이 원칙과 답을 반영)이다. 2판은 격리 반박 1라운드의 지적을 반영한 판이다(§12.1). 그 라운드에서는 검증자 둘이 서로의 표를 보지 않고 1판(커밋 `de276c6e`)을 보았다. 3판은 2판 위에 오너의 플러그 앤 플레이 원칙과 오너가 「진행해」로 승인한 값을 반영했다(§12.2). 오너에게 물을 것은 없다. 2판이 물은 일곱(Q1~Q7)과 PR 의 레인은 모두 2026-12-03 에 답이 났다(§1.4). §11 에서 「확정 2026-12-03」으로 적은 결정이 오너가 정한 결정이다. 「추천」이라고 적은 결정은 이 명세가 권하는 값이며 오너가 정한 것이 아니다.
>
> 출처는 2026-12-03 에 오너가 한 말이다. 오너는 그날 rcm 1.0.0 의 요구를 번호를 붙여 말했고 이 명세는 그 가운데 요구 12 를 맡는다. 글자 그대로 옮긴다.
>
> - 요구 12: 「메인워커 서브워커들은 데이터를 유기적으로 받을 수 있게하여 ci 가 중복되는 내용들이나 그런 정보들까지 주고받아서 ci 최적화에도 공유가 잘 될 수 있도록 한다」
>
> 같은 날 오너가 범위를 정한 말도 그대로 옮긴다.
>
> - 요구 3 의 앞부분: 「메인워커는 다른세션 다른컴퓨터 등등에서 이 컴퓨터로 gate나 ci 등 테스트를 보낼 수 있고 …」
> - 「이게 1.0.0으로 할 수 있도록 하려고 해」
> - 「dev에 현재 영향주지않는ㄴ선에서 다른 브랜치 워크트리들 최대한 활용해서 작업해서 완성할 수 있도록 해줘」
>
> 같은 날 오후에 오너는 결정 페이지의 질문 일곱에 답하고 멈춘 뒤 아래와 같이 말했다. 3판은 이 말을 반영한다. 글자 그대로 옮긴다.
>
> - 「아니 유저개입이 왜이리 많이하는걸 원하는거야? 추천이 죄다 유저가 직접하길 원하는내용이네? 결정페이지 답하는중인데 유저개입이 왜이리 심하도록 하는거야」
> - 「대답하는거 7까지했는데 다시 유저가 이해를 굳이 많이하지않고 알아서 다 할 수 있는 플러그앤플레이를 만들려고하는거야 뭐 서브에 이 명령어치고~ 이거맞추고 이게 아니야」
> - CI 를 두고 한 말: 「ci를 왜이리 많이 올렸지? ci 가 시간 오래걸리니까 적당히 합쳐서 올리는건 어때? … 이 메인세션네가 오케스트레이트 해서 조율해서 ci 를 최소화해서 올려 진짜 필요한것들만 하도록 해」
> - 메인 세션이 원칙과 값의 표를 보이고 확인을 청하자 한 답: 「1. 설치할때 누르는거니까 어쩔수없는거 당연히 알아 / 2. 좋아 그건 당연히 해야할거같긴해 보안때문에 / 그리고 진행해」
>
> 오너의 말 전체는 핸드오프 폴더의 `P1-1-owner.md` 와 `P1-owner-2.md` 에 있다. 그 폴더는 레포 밖이다.
>
> 메인 세션은 2026-12-03 에 1.0.0 의 요구를 묶음으로 나눴다. M11 은 요구 12 를 맡는다. 시나리오 접두어는 `SH` 이고 결정 번호는 630 부터 649 까지 받았다. 첫 결정 번호는 630 이고 이 판은 649 까지 다 쓴다. 649 는 「다시 돌리기」다. 요구 3 · 6 은 M7, 요구 13 · 14 는 M12, 요구 8 은 M5z 가 맡는다. 셋 다 M11 과 다른 묶음이다.
>
> 기준 커밋은 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 이다. origin/dev 이고 이 명세를 쓴 워크트리의 HEAD 다. 이 문서에 적은 `파일:줄` 은 모두 이 커밋에서 다시 확인한 줄이다. `tests/` · `tools/` · `scripts/` · `rust/` 로 시작하지 않는 `.py` 경로와 `web/` 로 시작하는 경로는 `src/remote_ci_monitor/` 아래의 파일이다. 운영에서 잰 수치는 하나도 없다. 재지 않은 값은 `—` 로 둔다.

## 0. 한 줄

이 명세는 요구 12 를 세 가지로 읽고 그 가운데 둘을 만든다. 이미 통과한 같은 일은 다시 돌리지 않고 그 결과로 답한다. 원격 워커는 이미 가진 파일을 다시 받지 않는다. 둘 다 설정 없이 기본으로 켜져 있다. 셋째인 정보 공유에는 새 저장소를 만들지 않는다.

**(a) 통과한 일의 재사용.** 같은 프리셋에 같은 입력과 서버가 직접 확인한 같은 소스로 낸 제출이 이미 통과했으면 서버는 새 잡을 돌리지 않는다. 그 대신 통과한 잡을 가리키는 끝난 잡으로 답한다. 실행 정의와 환경이 같고 유효 기간 안일 때만 그렇게 한다. 실행 정의는 프리셋의 `argv` 와 `env` 같은 값이고 환경은 그 잡이 돈 머신의 지문이다(§4.1 · §4.2). 서버는 새 제출의 소스만 확인하지 않고 재사용되는 통과 잡(원본)의 소스도 확인한다. tree 제출에서는 서버가 파일 목록(manifest)으로 다시 계산한 해시가 클라이언트가 주장한 해시와 같았던 잡만 원본이 될 수 있다. git_ref 제출에서는 서버가 정한 sha 의 잡만 원본이 될 수 있다. 서버는 이 확인을 사건 `source_verified` 로 남긴다(결정 632). 판정할 수 없으면 돌린다. 재사용은 설정 없이 기본으로 켜져 있다. 되돌릴 수 없는 일, 로컬 전용, 보관, 성공 때 산출물, 점검 대상, 릴리스 역할 프리셋은 rcm 이 조용히 재사용에서 뺀다. 설정 오류로 막지 않는다(§4.5).

**(b) 워커 캐시.** 원격 워커는 잡의 파일 목록(manifest)을 받고 자기 캐시에 없는 파일 내용(blob)만 받는다. 지금은 같은 트리를 같은 워커가 두 번 받으면 두 번 다 전체를 받는다(F27). 워커 캐시는 기본으로 켜져 있고 한도는 4 GiB 다. 디스크가 모자라면 워커가 스스로 캐시를 줄이고 전체 받기로 되돌아간다(§4.7).

**(c) 정보 공유.** 요구 12 의 「그런 정보들까지 주고받아서」에 쓸 새 사실 저장소는 M11 에서 만들지 않는다. 호스트별 소요 중앙값, 단계 중앙값, 실패 이름 판정은 이미 메인(서버)의 DB 에 있는 잡 행에서 나온다(§3.3 의 F20~F22). 그 값을 배치에 쓰는 일은 M7 이 맡는다. 요청을 좁힌 것이고 오너가 그렇게 확정했다(결정 644).

재사용됐다는 사실은 사람이 따로 알아보지 않아도 한 줄로 보인다. 보이는 곳은 셋이다. 웹은 최근 완료 행과 로그 서랍에 배지와 원본 링크를 단다. `rcm run` 과 `rcm wait` 는 stderr 에 한 줄을 낸다. 알림은 `RCM_SUMMARY` 와 `RCM_REUSED_FROM` 을 싣는다. 다시 돌리려면 웹의 「다시 돌리기」 버튼 하나를 누른다(결정 649). `rcm run --no-reuse` 로도 된다.

사람 손이 남는 곳은 §1.0 표의 셋이고 그 가운데 하나는 선택이다. 거짓 통과, 비밀 노출, 잡 유실은 사람 손이 아닌 장치로 막는다(§9).

얼리는 계약은 그대로다. DB 버전은 27 이다. `schema_version` 은 1 이고 키만 더한다. 워커 프로토콜은 2 이고 기능 키 하나와 라우트 둘을 더한다. 종료 코드도 그대로다. 재사용된 제출은 `succeeded` 이므로 0 으로 끝난다. 새로 생기는 쓰기 라우트는 `POST /jobs/{id}/run-again` 하나다. 사건 표에는 잡마다 두 줄(`definition` · `source_verified`)이 더 쌓인다. 사건 표를 읽는 곳은 모두 종류(`kind`)로 걸러 읽으므로 지금 보이는 출력은 바뀌지 않는다(F15).

구현은 PR 넷으로 나누고 이 명세가 PR0 이다. 2판은 여섯으로 나눴는데 CI 를 줄이려고 넷으로 합쳤다. 오너가 「ci 를 최소화해서」 올리라고 말했기 때문이다. 넷 모두 전체 레인(full)을 거친다. 오너가 승인한 「꼼꼼한 길」을 따른 것이다(§5).

## 1. 출처와 오너 결정

### 1.0 사람 손이 남는 곳

이 판에서 사람 손이 남는 곳은 아래 셋이다. H3 은 선택이다. 표의 F 번호는 §3 의 사실을 가리킨다.

| # | 남는 손 | 언제 · 얼마나 | 왜 자동이 아닌가 (근거) | 안 하면 어떻게 되나 |
|---|---|---|---|---|
| H1 | 잡 **안에서** 스크립트가 바깥 상태(커밋 상태 등)를 스스로 올리는 프리셋에 `reuse = false` 한 줄 | 그런 프리셋을 쓸 때 한 번. 드묾 | rcm 은 스크립트가 무엇을 하는지 볼 수 없다 — `scripts/ci/rcm-ci.sh:42-47` 은 잡 안에서 상태를 올리고 실패해도 0 이다(F25). 알림 훅으로 올리는 설치는 손이 필요 없다 — 재사용 잡에도 훅이 불리고 sha 가 실린다(F46) | 재사용된 잡은 그 스크립트를 돌리지 않는다. git_ref 재사용은 같은 sha 뿐이라 원본이 그 sha 에 이미 올렸고(결정 632), rcm-ci-connect 감시는 끝난 잡의 결과를 120초 뒤 대신 올린다(F47). 상태가 빠지면 머지가 막히는 쪽(fail-closed)이지 거짓 통과가 아니다 |
| H2 | 이 레포 운영의 `rcm-ci` 프리셋에 `reuse = false` 한 줄 | 이 릴리스를 운영에 반영할 때 한 번(§6 13번) | 운영 설정은 에이전트가 고칠 수 없다 — `tools/guard_production.py` 가 막는다(CLAUDE.md 「운영 설치」). 메인 세션이 고칠 줄을 만들고 오너가 `!` 로 넣는다 | H1 과 같다 — 감시가 결과를 올린다(F47). 순서가 어긋나도 거짓 초록이 되지 않는다 |
| H3 | (선택) 프로브가 하나도 없는 서버에서 재사용을 살리려면 `[[probes]]` | 그 서버에서 재사용을 원할 때 | 프로브가 0개면 모든 머신의 지문이 같은 상수라(F12) 「같은 환경」을 판정할 수 없다 — 어림으로 재사용하면 도구가 바뀐 머신에서 거짓 초록이다. 지금 템플릿의 프로브는 모두 주석이다(F51) | 그 서버는 재사용하지 않을 뿐이다(오류 없음, 오늘 그대로 돈다). M8 의 설치가 감지 · 설치한 도구의 프로브를 쓰면 이 손도 사라진다(§10, questions EXTERNAL) |

「다시 돌리기」는 사람이 원할 때 누르는 버튼이다(§1.5 의 (나)). 해야 하는 일이 아니라서 이 표에 넣지 않았다.

### 1.1 원하는 것 셋

이 명세는 요구 12 의 문장을 세 부분으로 읽는다. 아래 표는 부분마다 요구의 말과 이 명세가 정하는 것을 나란히 둔다. W1 · W2 · W3 은 차례로 §0 의 (a) · (b) · (c) 다. 요청보다 좁은 곳은 셋이다. W1 의 재사용 범위(결정 637), W2 의 빌드 캐시 부분(결정 647), W3(결정 644)이다. 셋 모두 오너가 확정했다(§1.3).

| # | 요구의 말 | 이 명세가 정하는 것 | 결정 |
|---|---|---|---|
| W1 | 「ci 가 중복되는 내용들」 | 같은 프리셋 · 같은 입력 · 서버가 확인한 같은 소스(내용) · 같은 실행 정의 · 같은 환경으로 7일 안에 `succeeded` 가 있으면 새 잡을 돌리지 않고 그 결과를 가리키는 끝난 잡으로 답한다. 기본 켜짐 — 안전상 뺄 프리셋만 rcm 이 조용히 뺀다 | 630~637 · 648 · 649 (확정 2026-12-03) |
| W2 | 「데이터를 유기적으로 받을 수 있게」 | 원격 워커는 그 잡의 manifest 를 받고 자기 캐시에 없는 blob 만 받는다. 기본 켜짐 4 GiB, 디스크가 모자라면 스스로 줄인다. 워커끼리 빌드 캐시(DerivedData · gradle · pub · cargo) 공유는 1.0.0 에 넣지 않는다 | 638~643 · 647 (확정 2026-12-03, 요청과 다름: 좁힘) |
| W3 | 「그런 정보들까지 주고받아서 ci 최적화에도 공유」 | 새 저장소를 만들지 않는다 — 호스트별 소요 중앙값 · 단계 중앙값 · 실패 이름 판정은 이미 메인 DB 의 잡 행에서 나온다(§3 F20~F22). 배치에 쓰는 것은 M7 이다 | 644 (확정 2026-12-03, 요청과 다름: 좁힘) |

### 1.2 이미 확정된 것

아래는 앞선 문서와 결정에서 이미 정해진 것이다. 인용만 하고 다시 정하지 않는다.

| 근거 | 이미 정해진 것 | 이 명세가 따르는 방식 |
|---|---|---|
| PLAN 「fail-open 금지」(`PLAN.md:531-543`) | 「수집·조회에 실패한 칸은 「실패」로 그린다」 · 「`rcm wait` 의 「모른다」는 3 이지 1 이 아니다」 · 「큐에서 조용히 사라지는 잡은 없다」 | 재사용은 판정할 수 없으면 돌린다(fail-closed) |
| PLAN 「합류」(`PLAN.md:136`) | 「활성 잡(`uploading`·`queued`·`running`) 중 같은 `preset` · 같은 `inputs` · 같은 소스 신원 … 이 있으면 새 잡을 만들지 않고 그 잡 id 를 돌려준다(`joined: true`)」 | 합류는 그대로 둔다. 합류할 활성 잡이 없을 때 재사용을 본다 |
| M5n 결정 107(`core/capability.py:239-242` 주석) | 「판정 없이 끝난 잡(취소 · 유실)은 아무것도 증명하지 않으므로 앞선 판정을 지우지 않는다」 · 「다른 지문의 기록은 아무것도 증명하지 않는다」 | 재사용 후보를 고르는 규칙의 본으로 삼는다 |
| M5n 결정 103(`core/queue.py:136`) | 점검 · 예열 잡은 표본에서 뺀다(`sample`) | 재사용 잡도 표본에서 뺀다 |
| M5o 결정 114(`core/supersede.py:108-117`) | 밀려난 잡의 새 잡 id 를 `summary_code` · `summary_args` 로 가리킨다(열 없음) | 재사용 잡이 원본을 가리키는 방식의 본으로 삼는다 |
| M5t-b 결정 257(`store.py:3579-3581`) | 표식 값은 claim 때 얼린다 | 실행 정의도 「실제로 넘긴 프리셋」으로 기록한다(§4.2). 얼린 `irreversible` 이 1 인 잡은 원본이 될 수 없다(§4.1 판정 4) |
| M5t-b 결정 330 · 339-d(`store.py:1292-1303` `_open_hold_sql` 주석) | 「좁게 봐서 놓치면 확인 없이 그룹이 열린다(fail-open)」 · 홀드는 그룹을 잡 행에서 읽는다 | 열린 홀드가 그 프리셋의 그룹을 막으면 재사용하지 않는다(§4.1 자격, 결정 648) |
| M5a(`PLAN.md:612`) | 내용 주소 스냅샷 캐시(manifest → 빠진 blob 만) | 같은 manifest · blob 키를 워커 쪽으로 연장한다 |
| 2026-12-03 오너 결정(CLAUDE.md 「rcm/ci 는 이미 검사한 파일을 다시 검사하지 않는다」, `tools/ci_plan.py:1-46`) | 이 레포의 CI 에만 쓰는 규칙이다. 제품 기능이 아니다 | 운영의 `rcm-ci` 프리셋은 `reuse = false` 로 재사용에서 빼고 ci_plan 은 그대로 둔다(§2.2 · F25 · H2) |

오너의 원칙도 이미 확정된 것이다. 메인 세션이 오너의 말에서 읽어 정리했고 오너가 2026-12-03 에 「진행해」로 승인했다(`P1-owner-2.md` 「메인 세션이 읽은 원칙」). 이 명세가 따르는 것은 넷이다.

- 원칙 ①: 「설치하면 알아서 된다. 기본값은 켜짐 · 자동이다」. 「기존 설치의 동작은 운영자가 켜기 전까지 바뀌지 않는다」는 앞선 지시는 거둔다. 「올릴 때 기존 설치가 깨지지 않는다」(호환)는 지킨다.
- 원칙 ③: 「서브에서는 명령을 치지 않는다 … CLI 는 같은 일을 하는 뒷길로 남긴다」.
- 원칙 ④: 사람에게 남기는 것은 되돌릴 수 없는 일의 확인 한 번, 운영체제가 강제로 띄우는 창, 새 기기의 승인 한 번이다.
- 원칙 ⑤: 「안전은 사용자에게 일을 시키지 않는 방식으로 지킨다: 거짓 통과 · 두 메인 · 비밀 노출 · 잡 유실을 막는 장치는 그대로 두되, 그것을 사람의 손 단계로 만들지 않는다」.

오너가 같은 「진행해」로 승인한 값은 아래와 같다. `P1-owner-2.md` 의 표에서 이 명세에 해당하는 줄을 글자 그대로 옮긴다.

- 「M11 | 통과 결과 재사용 | 기본 켜짐(되돌릴 수 없는 일 등 안전상 뺄 것만 제외), 7일」
- 「M11 | 서브의 파일 캐시 | 기본 켜짐(4 GiB)」
- 「M11 | 빌드 캐시 공유 | 1.0.0 에 넣지 않는다」
- 「전체 | 만드는 방식 | 꼼꼼한 길(조건에 안 걸리는 둘만 짧은 길)」

메인 세션이 준 in 파일(P1-3 §3.7)은 같은 승인으로 정해진 것을 이렇게 전했다. 「유효 기간 7일, M11 은 둘만 만든다(Q3 (a)), 빌드 캐시 공유는 1.0.0 에 넣지 않는다(Q5 (a)), 같은 풀의 통과만(Q7) — 승인됐다」.

### 1.3 이 명세가 뒤집는 기존 결정

머지된 결정 가운데 뒤집는 것은 없다. 뒤집는 것으로 읽힐 수 있는 다섯 곳을 확인했다.

- `PLAN.md:537` 의 「같은 트리를 다시 넣는 건 세션의 결정」은 `lost` 잡을 두고 한 말이다. 재사용은 `lost` 를 쓰지 않으므로(결정 633) 이 문장은 그대로다.
- `docs/m5g-workplan.md:638` 은 「`tree_hash`·`base_sha` 는 신원이지 내용이 아니고」라고 적었다. 그래서 재사용은 클라이언트가 주장한 해시를 믿지 않고 manifest 로 다시 계산한다(결정 632). 새 제출뿐 아니라 원본 후보도 다시 계산한 값이 맞았던 잡만 쓴다. 이 문장도 뒤집지 않는다.
- `PLAN.md:389` 는 「설정 오류는 시작 시 키 이름과 함께 실패한다. 조용히 기본값으로 떨어지지 않는다.」라고 적었다. 안전상 빼기는 오타를 기본값으로 덮는 것이 아니라 규칙이다. 다만 `reuse = true` 를 적었는데 빼게 되는 프리셋에는 서버가 시작과 reload 때 경고 한 줄을 낸다(결정 631). 경고를 내는 곳은 `tool_warnings`(`config.py:1194-1203`) · `supersede_warnings`(`config.py:488`)와 같다. 이 문장을 뒤집지 않는다.
- PLAN 결정 6(`PLAN.md:660`)은 「커밋 상태는 rcm 서버가 올리지 않는다. 잡의 스크립트가 올린다」다. 재사용 잡은 스크립트를 돌리지 않는다. 그렇다고 서버가 상태를 올리도록 바꾸지는 않는다. 같은 sha 에는 원본이 이미 상태를 올렸다. 알림 훅과 감시도 끝난 잡의 결과를 올린다(F46 · F47). 잡 안에서만 상태를 올리는 프리셋에는 `reuse = false` 를 적는다(H1). 이 결정을 뒤집지 않는다.
- PLAN 결정 60(`PLAN.md:718`)은 「데이터를 지우는 값은 설치할 때 파일에서 보여야 한다」다. 워커 캐시 한도는 증거가 아니라 캐시를 지우는 값이다. 그래도 같은 뜻에서 템플릿 `examples/worker.toml`(:20-22 옆)에 기본값을 주석으로 보인다. 이 결정을 지킨다.

2판은 머지되기 전의 판이다. 2판의 추천 가운데 아래 일곱을 오너의 원칙에 따라 뒤집는다. 조용히 뒤집지 않으려고 결정 번호와 근거를 적는다.

| 2판 | 3판 | 결정 | 근거 |
|---|---|---|---|
| 재사용은 프리셋이 `[presets.reuse]` 로 켤 때만(기본 끔) | 기본 켜짐, `reuse = false` 로만 끈다 | 630 | 오너 「기본 켜짐(되돌릴 수 없는 일 등 안전상 뺄 것만 제외), 7일」 |
| 안전상 뺄 프리셋 · 프로브 0개 · `retention_days_success = 0` 은 설정 오류(서버가 안 뜬다) | 조용히 재사용에서 빠진다(적었을 때만 경고 한 줄) | 631 | 오너 원칙 ⑤ · 「서브에 이 명령어치고~ 이거맞추고 이게 아니야」 |
| 프리셋마다 `max_age_hours`(기본 168, 범위 밖은 오류) | 키 없음. 7일 고정, 상한 `retention_days_success × 24` | 636 | 오너 「7일」 — 손볼 값을 줄인다 |
| 워커 캐시 `tree_cache_max_bytes` 기본 0(끔) + env `RCM_WORKER_TREE_CACHE_MAX_BYTES` | 기본 4 GiB, 0 이면 끔. 디스크 바닥을 스스로 지킨다. env 키는 만들지 않는다 | 640 | 오너 「기본 켜짐(4 GiB)」 |
| `rcm logs B` 가 「`rcm logs A`」를 치라고 말함, stderr 가 「--no-reuse 로 다시」 | 웹 서랍이 #A 로그로 가는 링크, 웹 「다시 돌리기」 버튼. CLI 는 뒷길 | 634 · 649 | 오너 원칙 ③ |
| PR 여섯(PR1~PR6) | PR 넷 | 645 | 오너 「ci 를 최소화해서 올려 진짜 필요한것들만」 |
| 메인 세션 규칙 「기존 설정으로 도는 설치의 동작은 운영자가 켜기 전까지 바뀌지 않는다」를 Q1 · Q4 의 근거로 씀 | 거둠 | 630 · 640 | 오너 원칙 ① |

요청과 다른 곳은 셋이고 모두 오너가 2026-12-03 에 확정했다.

- W3 을 M11 에서 만들지 않는다(결정 644).
- 워커끼리 빌드 캐시 공유를 1.0.0 에 넣지 않는다(결정 647). 빌드 캐시 공유는 「ci 가 중복되는 내용들 … 공유」를 가장 자연스럽게 읽는 방법 가운데 하나다.
- 같은 풀의 통과만 쓴다. `snapshot_cache_scope = "token"` 인 서버(token 범위 서버)에서는 같은 요청자의 통과만 쓴다(결정 637).

2판의 「기본 끔」과 「켤 수 없는 프리셋 목록(설정 오류)」은 요청과 다른 곳에서 빠졌다. 기본이 켜짐으로 바뀌었고 빼기가 설정 오류 없이 조용히 일어나기 때문이다.

### 1.4 시나리오 작성자의 질문과 이 명세의 답

시나리오 작성자(scenario-author)가 낸 질문 열넷에 이 명세가 답과 이유를 정했다. 표의 첫 칸에 있는 Q 번호는 작성자의 질문 번호다. 마지막 칸 「오너 확인」의 「확정 2026-12-03」은 오너가 그날 정한 답이고 「추천」은 이 명세가 권하는 값이다.

| 작성자 Q | 답 | 이유 | 결정 | 오너 확인 |
|---|---|---|---|---|
| Q1 기본값 | 기본 켜짐. `irreversible` · `local_only` · `keep = true` · 성공 때 산출물을 모으는 프리셋 · 다른 프리셋의 `checks` 대상 · 릴리스 역할 프리셋 · `reuse = false` 프리셋은 조용히 뺀다. 프로브 0개 서버 · `retention_days_success = 0` 서버는 재사용하지 않는다(오류 아님) | rcm 은 프리셋에 부수효과가 있는지 모른다 — 알 수 있는 표식(되돌릴 수 없음 · 보관 · 산출물 · 점검 · 릴리스)만 기계가 빼고, 모르는 것은 H1 | 630 · 631 | 확정 2026-12-03 |
| Q2 표현 | 제출마다 새 잡 행(`succeeded`, 원본을 가리킴) | 알림 · 요청자 · 취소 capability · 최근 완료 · `rcm wait` 가 제출마다 있다 | 634 | 추천 |
| Q3 유효 기간 | 원본이 끝난 때부터 168시간(7일), 서버 시계. 상한 = `retention_days_success` × 24 | 오너 「7일」. 원본 로그가 지워진 뒤의 초록은 증거가 없다 | 636 | 확정 2026-12-03 |
| Q4 지문 · 정의 범위 | 원본이 돈 머신의 **지금** 지문(메모리 보고)과 원본의 지문이 같아야 한다. 머신이 없거나 보고가 없으면 돌린다. 정의 = argv · env · env_passthrough · requires · timeout_seconds · repo 이름과 url | 다른 지문의 기록은 아무것도 증명하지 않는다(결정 107) | 633 · 635 | 추천 |
| Q5 강제 재실행 | 웹 「다시 돌리기」 버튼(결정 649) · `rcm run --no-reuse`(본문 `"reuse": false`). `--no-join` 도 재사용을 끈다 | `--no-join` 을 쓰는 세션은 「내 실행」을 원한다 — 업그레이드로 그 뜻이 깨지면 안 된다 | 637 · 649 | 추천 |
| Q6 알림 | 재사용 잡도 `[[notify]]` 가 정확히 한 번 불린다. env `RCM_REUSED_FROM` = 원본 잡 번호(아니면 빈 값), `RCM_SUMMARY` = 「passed in job #A — not run again」. git_ref 재사용 잡은 `RCM_SOURCE_SHA` 를 싣는다 — 상태를 올리는 훅이 그대로 올린다(F46) | 필수 상태를 알림 훅에 거는 설치가 있다(core/notify.py:201-205) | 634 | 추천 |
| Q7 supersede · 예약 · 반복 · 풀 | 재사용 잡은 아무것도 치우지 않는다. 예약(`--at`) · 지정 머신(`--machine`) · 반복의 다음 시도 · 릴리스 라우트 · `--keep` 제출은 재사용하지 않는다. 다른 풀의 통과는 쓰지 않는다 | supersede 는 잡이 `queued` 가 되는 순간에 부른다(server.py:5034-5040) — 재사용 잡은 큐에 들지 않는다 | 637 | 확정 2026-12-03(같은 풀만). 작성자 추천(치운다)과 다름 |
| Q8 트리 신원 | 서버가 manifest 로 `tree_hash` 를 다시 계산해 주장과 같을 때만 그 잡에 `source_verified` 를 남긴다. 새 제출도 원본 후보도 그 사건이 있어야 한다. tar 업로드(`--no-cache`, `snapshot_cache = false`)는 재사용하지 않고 원본도 되지 못한다 | server.py:4294-4296 은 모양만 보고, `join_key` 는 주장한 해시로 만든다(server.py:4316) | 632 | 추천 |
| Q9 워커 캐시 | `<worker data_dir>/tree-cache/`, 기본 4 GiB(0 = 끔), 파일 시스템 여유 10 GiB 바닥을 스스로 지킨다, 오래 안 쓴 것부터 지움, 7일 안 쓴 blob 은 지움, 폴더 0700 · 파일 0600. 캐시 길의 어떤 OSError 도 전체 tar 로 되돌아가 잡을 계속 | 캐시는 최적화일 뿐 결과를 바꾸면 안 된다 | 640 · 641 · 642 | 확정 2026-12-03(기본값) |
| Q10 산출물 · 로그 | 성공 때 산출물을 모으는 프리셋은 재사용에서 빠진다. 재사용 잡의 로그는 웹 서랍이 원본 #A 로그로 가는 링크를 준다(`rcm logs N` 도 같은 말) | 산출물을 가리키게 하면 janitor 보호 규칙이 새로 필요하다 | 631 · 634 | 확정 2026-12-03(빼는 목록) |
| Q11 (c) 모양 | M11 은 (c) 를 만들지 않는다 | §3 F20~F22 | 644 | 확정 2026-12-03 |
| Q12 버전 혼용 | 옛 클라이언트 제출도 재사용된다(서버가 판정). 워커 캐시는 서버가 `tree_blobs: true` 를 말할 때만 | 판정이 서버에만 있다 | 632 · 639 | 추천 |
| Q13 git_ref 신원 | sha 만(합류와 같음). tree 와 git_ref 사이는 없음 | 서버가 `git ls-remote` 로 정한 sha 는 믿을 수 있다 | 632 | 추천 |
| Q14 토큰 범위 | `snapshot_cache_scope = "token"` 서버에서는 같은 요청자(토큰 이름)의 통과만. 그 서버는 워커 캐시도 알리지 않는다(`tree_blobs: false`) | 아니면 「이 트리가 통과했나」를 묻는 존재 오라클 · 워커 디스크에 남의 토큰 내용이 오래 남는다 | 637 · 639 | 확정 2026-12-03(같은 요청자) · 추천(워커 캐시) |

아래 표는 2판이 결정 페이지로 오너에게 물은 질문 일곱(Q1~Q7)과 레인에 2026-12-03 에 난 답이다. 이 표의 Q 번호는 2판의 오너 질문 번호이고 위 표의 작성자 질문 번호와 다르다. 「근거」 칸은 글자 그대로 옮겼다.

| 2판의 질문 | 답 | 결정 | 근거(글자 그대로) |
|---|---|---|---|
| Q1 재사용을 켜는 곳 | 기본 켜짐, 안전상 뺄 것만 제외 | 630 | 「기본 켜짐(되돌릴 수 없는 일 등 안전상 뺄 것만 제외), 7일」 · 「진행해」 |
| Q2 유효 기간 | 7일(168시간), 상한 `retention_days_success × 24` | 636 | 「7일」 · 「진행해」 |
| Q3 요구 12 의 정보 공유 | M11 은 새 사실 저장소를 만들지 않는다 (a) | 644 | in 파일 §3.7 「M11 은 둘만 만든다(Q3 (a)) … 승인됐다」 |
| Q4 워커 캐시의 기본값 | 기본 켜짐 4 GiB | 640 | 「기본 켜짐(4 GiB)」 · 「진행해」 |
| Q5 워커끼리 빌드 캐시 공유 | 1.0.0 에 넣지 않는다 (a) | 647 | 「1.0.0 에 넣지 않는다」 · 「진행해」 |
| Q6 재사용을 켤 수 없는 프리셋 | 설정 오류가 아니라 조용히 빠진다(목록은 같다), 프로브 0개 · 로그 보존 0 서버는 재사용하지 않음 | 631 | 「안전상 뺄 것만 제외」 · in 파일 §3.7 |
| Q7 재사용 범위 | 같은 풀의 통과만. token 범위 서버는 같은 요청자만 | 637 | in 파일 §3.7 「같은 풀의 통과만(Q7) — 승인됐다」 |
| 레인 | PR1~PR4 모두 full | 645 | 「꼼꼼한 길(조건에 안 걸리는 둘만 짧은 길)」 — M11 의 PR 은 넷 모두 조건에 걸린다(§5 lane 칸) |

### 1.5 앞선 판이 사람에게 시키던 일과 이번 판의 처리

2판이 사람에게 시키던 일을 모두 모아 이번 판에서 어떻게 처리했는지 적는다. 「처리」 칸의 기호는 셋이다. (가)는 rcm 이 자동으로 한다. (나)는 화면의 버튼 하나로 한다. (다)는 그래도 사람 손이 남는다. (다)의 H 번호는 §1.0 의 번호다.

| 2판의 것 | 어디 | 이번 판 | 처리 |
|---|---|---|---|
| 프리셋마다 `[presets.reuse]` 를 적어야 재사용 | 2판 §4.5 · 결정 630 | 기본 켜짐 | (가) |
| 뺄 프리셋에 적으면 서버가 안 뜸 → 사람이 설정을 고침 | 2판 §4.5 · 결정 631 | 조용히 빠짐, 적었을 때만 경고 한 줄 | (가) |
| 프로브 0개 서버 · `retention_days_success = 0` 서버에서 적으면 오류 | 2판 §4.5 · F42 | 재사용하지 않음(오류 없음) | (가). 재사용을 살리는 프로브는 (다) 선택 H3 |
| 프리셋마다 `max_age_hours` | 2판 §4.5 · 결정 636 | 키 없음, 7일 | (가) |
| 워커마다 `tree_cache_max_bytes` 를 적어야 캐시 | 2판 §4.7 · 결정 640 | 기본 4 GiB | (가) |
| 캐시가 디스크를 채울까 봐 한도를 사람이 고름 | 2판 §4.7 · R9 | 여유 10 GiB 바닥을 워커가 스스로 지킴 | (가) |
| env `RCM_WORKER_TREE_CACHE_MAX_BYTES` | 2판 §4.7 · §4.8 | 만들지 않음 | (가) |
| `rcm logs B` → 「`rcm logs A` 를 쳐라」 | 2판 §4.4 | 웹 서랍의 #A 로그 링크. CLI 는 같은 404 본문으로 같은 말(뒷길) | (나) |
| stderr 「run again with --no-reuse」 → 명령을 다시 침 | 2판 §4.4 | 웹 「다시 돌리기」 버튼 `POST /jobs/{id}/run-again` | (나). CLI `--no-reuse` 는 뒷길 |
| 운영 설정에서 프리셋 · 워커를 오너가 켬 | 2판 §2.3 · §6 15번 | 없음 | (가) |
| 이 레포 `rcm-ci` 를 재사용에서 빼기 | 2판 결정 646(「켜지 않는다」 — 기본 끔이라 손이 없었다) | 운영 프리셋에 `reuse = false` 한 줄 | (다) H2 — 운영 설정은 가드가 막는다 |
| 결정 페이지 질문 Q1~Q7 · 레인 | 2판 §1.4 · §11 ⛔ | 모두 답이 났다 | — |
| M7 파일 목록 확인(§6 16번) | 2판 §5 · §6 | 그대로 — 메인 세션의 개발 절차이지 사용자 손이 아니다 | — |

## 2. 범위

### 2.1 rcm 이 하는 것

rcm(이 레포)은 W1 과 W2 를 만든다. W1 재사용은 서버 판정, 클라이언트 표시, 웹 배지와 「다시 돌리기」까지다. 서버 판정은 기본으로 켜져 있고 안전상 뺄 프리셋을 조용히 뺀다. W2 워커 캐시는 서버 라우트, Python 워커, Rust 워커까지이고 기본으로 켜져 있다.

### 2.2 하지 않는 것

- 워커끼리 빌드 캐시(DerivedData · gradle · pub · cargo)를 공유하지 않는다. 오너가 「1.0.0 에 넣지 않는다」로 확정했다(결정 647). 빌드 캐시가 맞는지(툴체인 · 경로 · 판)를 rcm 이 판정할 수 없다. 프리셋 스크립트가 워커 머신의 자기 캐시 폴더(워크스페이스 밖, HOME 아래)를 쓰면 그 캐시는 잡 사이에 이미 남는다.
- 워커에서 워커로 blob 을 직접 주고받지 않는다. 모든 전송은 메인을 거친다(`PLAN.md:40` 「같은 HTTP·같은 토큰」).
- (c) 의 새 사실 저장소를 만들지 않는다. 워커가 잰 단계 시각(`timing: "as_received"`)도 고치지 않는다. 오너가 확정했고(결정 644) M7 과 만나는 곳이다(§10).
- 이 레포의 `rcm-ci` 를 제품 재사용으로 옮기지 않는다(§3.3 의 F25). 운영의 `rcm-ci` 프리셋에는 `reuse = false` 를 적는다(H2).
- 합류의 `tree_hash` 검증은 바꾸지 않는다. 지금의 합류도 주장한 해시를 믿는다. 합류는 실제로 돌 잡에 붙는 것이라 거짓 초록을 만들지 않는다. 위험 표에 기록만 한다(§9 의 R7). 재사용은 이 신원을 원본에서도 다시 확인한다(결정 632). 그래서 주장만 한 잡의 통과는 다른 제출의 재사용에 쓰이지 않는다.
- `rcm eta` 의 가상 잡이 「이미 통과」를 말하게 하는 일과 웹 큐의 워커별 화면은 M12 가 맡는다. M12 의 화면이 끝난 잡을 그리면 PR3 의 순수 함수 `reusedFromHtml` · `runAgainButtonHtml` 을 부른다(§5 의 「다른 묶음」 표).
- 재사용 잡에는 산출물과 보관함이 없다(결정 631).
- Windows 워커의 캐시 경로는 M5y 명세가 정한다. M11 의 시험 행은 macOS 와 Linux 다.
- 서버가 커밋 상태를 직접 올리지 않는다(PLAN 결정 6, §1.3).
- 프로브를 rcm 이 스스로 만들지 않는다. M8 의 설치가 감지하거나 설치한 도구로 프로브를 채우도록 요청한다(§10, questions 의 EXTERNAL).

### 2.3 오너가 하는 것

오너가 할 일은 하나다. 이 릴리스를 운영에 반영할 때 이 레포 운영의 `rcm-ci` 프리셋에 `reuse = false` 를 한 번 넣는다(H2). 메인 세션이 넣을 줄을 만들고 오너가 `!` 로 넣는다. 그 밖에 켜고 끄는 일은 없다. 운영 반영 자체는 지금처럼 오너가 한다. 가드가 물어보는 배포다.

## 3. 실측과 코드 제약

운영에서 잰 값은 없다. 아래 표의 사실은 모두 기준 커밋(`276b2355`)의 코드를 읽어 확인했다. 다른 절은 F 번호로 이 사실을 가리킨다. 「설계에 미치는 것」 칸의 `—` 는 따로 적을 것이 없다는 표시다.

이 명세가 쓰는 말을 먼저 풀어 둔다.

| 말 | 뜻 |
|---|---|
| 합류 | 활성 잡 가운데 프리셋, 입력, 소스 신원이 같은 잡이 있으면 새 잡을 만들지 않고 그 잡의 번호를 돌려주는 기능(§1.2) |
| 재사용 | 이 명세가 더하는 기능. 끝난 잡의 통과를 쓴다 |
| 원본 | 재사용되는 통과 잡. 표에서는 #A 로 적는다 |
| 소스 신원 | tree 제출의 `tree_hash`, git_ref 제출의 sha |
| `source_verified` | 서버가 그 잡의 소스 신원을 직접 확인했다는 사건(§4.1) |
| manifest · blob | manifest 는 작업 트리의 파일마다 경로, 모드, 크기, sha256 을 적은 목록이다. blob 은 sha256 으로 찾는 파일 내용이다 |
| 지문 | 서버 설정의 프로브(`[[probes]]`) 결과로 만든 해시(F12) |
| claim | 레인이나 워커가 대기 잡을 집는 일 |
| reload | 서버가 설정을 갈아 끼우는 일 |
| supersede | 새 잡이 큐에 들 때 앞선 잡을 밀어내는 기능 |
| 자재화 | 워크스페이스에 트리의 파일을 만드는 일 |
| 넘기기 문서 | Python 앞단이 Rust 워커 `rcmw` 를 띄우면서 넘기는 문서 |
| 거짓 초록 | 통과하지 않은 것이 통과로 보이는 일 |
| 존재 오라클 | 「이 트리가 통과했나」를 물어서 알아낼 수 있는 길 |
| fail-closed | 판정할 수 없으면 재사용하지 않고 돌리는 것 |
| 메인 | 서버가 도는 컴퓨터 |
| 서브 | 오너의 말에서 메인이 아닌 컴퓨터. 이 명세에서는 원격 워커가 도는 컴퓨터다 |
| 빼기 | rcm 이 안전상 어떤 프리셋이나 서버를 재사용 대상에서 빼는 일(§4.5) |
| 쓸 한도 | 워커가 잡마다 디스크 여유를 보고 정하는 캐시 한도(§4.7) |
| 로그 서랍 | 웹에서 잡의 로그를 여는 화면(`#/jobs/N/log`, F53) |

### 3.1 합류 · 제출

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F1 | 합류 키는 `[preset, 정렬한 inputs, 소스 신원]` 의 JSON 이다 | `core/queue.py:112-115` | 재사용도 같은 `join_key` 열로 찾는다. 새 키를 계산하지 않는다 |
| F2 | 합류는 활성 상태만 본다. `JOINABLE_STATES = ACTIVE_STATES - {CANCELLING}` 이고 `_join_tx` 는 `BEGIN IMMEDIATE` 다. 끝난 잡은 아무도 쓰지 않는다 | `store.py:1289` · `store.py:3054-3104` | W1 이 채우는 빈 곳이다 |
| F3 | tree 제출의 `tree_hash` 는 64 hex 모양만 본다. 합류 판정은 `POST /jobs` 에서 주장한 해시로 하고 `join_key` 도 그 해시로 만든다. `join_key` 는 잡 행의 열이라 잡이 끝난 뒤에도 남는다. 합류는 그 열로 활성 잡만 찾는다(`find_joinable`) | `server.py:4294-4296` · `server.py:4316-4334` · `store.py:191-264` · `store.py:2982-2992` | (1) 재사용을 `POST /jobs` 에서 하면 내용을 안 올린 클라이언트가 남의 초록을 받는다. manifest 를 받은 뒤로 옮긴다. (2) 주장과 내용이 다른 잡도 같은 `join_key` 를 갖고 끝까지 돈다. 그 잡이 통과하면 그 키의 「가장 새 통과」가 된다. 그래서 후보에도 서버가 확인한 신원을 요구한다(결정 632, 사건 `source_verified`, SH59) |
| F4 | `want_join` 의 조건은 `join_duplicates` · 본문 `join` · 지정 머신 없음 · 예약 없음이다 | `server.py:4317-4321`(git_ref 는 `4968-4971`) | 재사용 제외 조건의 본이다 |
| F5 | git_ref 제출의 sha 는 서버가 `resolve_ref` 로 정한다. 합류 키의 신원은 그 sha 다 | `server.py:4951-4963` · `server.py:4967` | git_ref 재사용은 `POST /jobs` 에서 바로 판정해도 된다. git_ref 잡은 만들 때 `source_verified` 를 남긴다 |
| F6 | manifest 를 받았을 때 빠진 blob 이 없으면 바로 `mark_uploaded` → `_after_upload` → `queued` 로 간다 | `server.py:4702-4790`(`if not missing:` 은 `server.py:4777`) · `_after_upload` `server.py:5156-5168` | 재사용 판정을 여기에 둔다. 판정은 `missing` 이 빈 분기에서만 한다(F39) |
| F7 | 클라이언트는 manifest 응답의 `state` 를 그대로 쓴다(「상태는 서버가 말한 것만」). 그 뒤에 `rcm wait` 로 간다 | `client.py:1772-1777` · `cli.py:1188-1199` | 옛 클라이언트도 `missing` 이 빈 재사용 응답을 받으면 0 으로 끝난다(SH19) |
| F8 | manifest 로 `tree_hash` 를 다시 계산할 수 있다. `tree_hash = sha256(path\0mode\0digest\n …)` 이고 모드는 100644/100755/120000 이다. 링크의 digest 는 sha256(target 의 UTF-8 바이트) 다. manifest 에는 path · mode · size · sha256 과 links(path · target)가 있다. 서버 검증은 모드를 0o644/0o755 로 접는다 | `core/snapshot.py:154-159` · `core/snapshot.py:162-166` · `client.py:1035-1046` · `client.py:980-991` · `core/manifest.py:63-65` | 순수 함수 `manifest_tree_hash` 하나로 같은 값이 나온다. 그 함수는 접힌 모드를 다시 편다. 파일 0o755 는 `100755`, 0o644 는 `100644` 가 된다. `links[]` 의 각 항목은 모드 `120000` 과 digest sha256(target UTF-8) 이 된다(SH3) |
| F9 | rcm-ci 의 git_ref 제출 `rcm run rcm-ci --source git_ref --ref <브랜치>` 는 같은 커밋이면 합류한다 | AGENTS.md 「Branches」 | — |

### 3.2 잡 행 · 기록

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F10 | `DB_VERSION = 27` 이다. jobs 에는 이미 `join_key` · `summary_code` · `summary_args` · `host_key` · `fingerprint_hash` · `sample` · `worker_name` · `display_pool` · `target_worker` · `not_before` · `irreversible` 열이 있다 | `store.py:88` · `store.py:191-264` | 재사용은 열을 더하지 않는다(결정 634 · 635) |
| F11 | claim 은 집는 쪽의 `host_key` · `fingerprint_hash` 를 잡 행에 쓰고 RUNNING 사건을 남긴다. 로컬 레인도 claimant 가 있다 | `store.py:3572-3574` · `store.py:3599`(RUNNING 사건) · `worker.py:331` · `server.py:760` | — |
| F12 | 지문은 프로브의 (이름, 상태, 값)을 정렬한 JSON 의 sha256 앞 16자다. 앞 값이 없는 timeout 이면 None 이다. **프로브가 0개면 모든 머신의 지문이 같은 상수다**(빈 목록의 해시). 시험이 이 값을 잠근다 | `core/capability.py:165-175` · `core/capability.py:178-202` · `tests/test_capability.py:222` | 프로브 없는 서버에서는 지문이 환경을 말하지 않는다. 그 서버는 재사용하지 않는다. 오류는 아니다(결정 631, SH70) |
| F13 | 지금 지문은 메모리의 능력 보고에 있다(`claimant_for` 의 `report.fingerprint.hash`, `report_of`, `machine_views`). 서버가 다시 뜨면 워커가 다시 보고할 때까지 없다 | `capabilities.py:751-784` · `capabilities.py:574` · `capabilities.py:823-848` | 재시작 직후에는 재사용하지 않는다(fail-closed, SH39) |
| F14 | `check_state` 가 본이다. 지문이 None 이면 아무것과도 맞추지 않는다. 판정 난 가장 새 잡이 답이고 취소와 유실은 무시한다. `_FAILED_JOB_STATES = {failed, timed_out}` | `core/capability.py:230-258` · `core/capability.py:68` | 재사용 판정이 같은 규칙을 따른다(§4.1) |
| F15 | 사건 표의 종류는 스키마 변경 없이 늘어 왔다(`EVENT_STATE` · `EVENT_MARKER` · `EVENT_HOLD` · `EVENT_LATE_RESULT`). `transitions[]` 는 `kind = 'state'` 만 읽는다. events 를 읽는 질의는 모두 `kind=?` 로 거른다(`store.py:1475` · `4268` · `4282-4284` · `4304-4306` · `5598` · `5610` · `5633` · `5670`). `/jobs/{id}/events` 는 사건 표가 아니라 SSE 버스다(`server.py:5937-5940`) | `store.py:132-138` · `store.py:1472-1478` | 새 사건 종류 `definition`(결정 635) · `source_verified`(결정 632)를 더해도 지금 보이는 출력은 바뀌지 않는다 |
| F16 | 실행에 넘기는 프리셋을 읽는 곳은 둘이다. 로컬은 `Worker.execute` 가 claim 뒤에 `self.config.preset(job.preset)` 로 읽는다. 원격은 `_claim_payload` 가 argv · timeout · env · env_passthrough · requires · source_modes · repo 를 싣는다. 둘 다 claim 트랜잭션(`store.py:3599`)과 다른 순간이다 | `worker.py:672` · `remote_workers.py:933-988` | claim 때 설정 표(`store.irreversible` 같은)로 기록하면 그 사이에 reload 가 끼었을 때 기록과 실행이 어긋난다. 실제로 넘긴 프리셋에서 계산해 기록한다(SH31 · SH32) |
| F17 | 설정 표를 저장소에 미는 본은 `_sync_irreversible` 이다. reload 는 설정을 갈아 끼운 뒤에 이 함수를 부른다 | `remote_workers.py:438-449` · 부르는 곳 `server.py:696` · `server.py:5378` | — |
| F18 | 요약 코드 표는 `CODES` 다. 밀려난 잡의 새 잡을 가리키는 것은 `successor_of` 다 | `core/outcome.py:147` · `core/supersede.py:108-117` | `reused_result` 코드와 `reused_from(job)` 을 같은 모양으로 만든다 |

### 3.3 표본 · 실패 창 · 알림 · 잡 문서

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F19 | `medians_from` 은 `started_at` 이 없는 잡과 `sample = 0` 인 잡을 뺀다 | `core/queue.py:134` · `136` | 재사용 잡은 `started_at = NULL`, `sample = 0` 으로 쓴다(SH22) |
| F20 | 호스트별 소요 중앙값은 잡 행에서 만든다(`list_sample_rows` → `by_host` → `medians_from`). DB 에 있어서 재시작에도 남는다 | `server.py:3638-3648` | 이미 있는 값이다. 새 저장소를 만들지 않는다(결정 644) |
| F21 | 호스트별 단계 중앙값은 `host_step_medians` 가 낸다 | `core/queue.py:475` · `490` | F20 과 같다 |
| F22 | 실패 이름 판정은 `first_seen` · `intermittent` · `persistent` 다. 창은 같은 key 의 최근 종료 잡이다. 빼는 요약 코드는 `WINDOW_EXCLUDED_CODES = ("tool_missing",)` 다. **`succeeded` 는 창에 든다** | `core/failures.py:38-49` · `store.py:1798-1829` · `store.py:86` | 판정 자체는 F20 과 같이 이미 있는 값이다. 다만 재사용 잡이 창에 세어진다. 빼는 코드에 `reused_result` 를 더한다(SH41) |
| F23 | 알림은 `job_finished` 사건마다 `deliver` 를 부르고 `claim_notification` 으로 정확히 한 번 나간다. env 키 표가 있고 `RCM_MACHINE` 은 `ran_on` 이다. 종료 잡은 `_publish_job` 이 `job_finished` 를 낸다 | `notify.py:399-418` · `notify.py:262-266` · `core/notify.py:161-218` · `server.py:1078-1100` | 재사용 잡도 이 길로 알린다(§4.3) |
| F24 | `ran_on` 은 `started_at` 이 없으면 None 이다. 끝난 잡 행의 키는 추가만 해 온 곳이다(`superseded_by` · `ran_on` · `keep` …) | `core/status.py:277-297` · `core/status.py:387-445` | 재사용 잡 자신의 `ran_on` 은 null 이다. 키 `reused_from` 을 더한다(§4.4) |
| F25 | 이 레포의 `rcm-ci` 와 제품 재사용의 관계다. ci_plan 은 **다른 sha** 끼리 파일 목록을 견준다. 제품 재사용의 git_ref 신원은 sha 라서 그 규칙을 표현하지 못한다. 그리고 `post` 는 실패해도 0 이라서 재사용하면 상태가 안 올라간 sha 가 초록으로 남을 수 있다. 이 프리셋은 운영 설정에만 있다. 레포에는 감시 설정과 스크립트만 있다 | `tools/ci_plan.py:13-23` · `scripts/ci/rcm-ci.sh:42-47` · `.rcm/ci.toml:9-13` | 운영의 `rcm-ci` 프리셋에 `reuse = false` 를 적는다(H2). ci_plan 은 그대로 둔다(§2.2) |
| F26 | 표시용 잡 JSON 의 키 집합을 잠그는 시험이 있다(`RECENT_KEYS`) | `tests/test_status_schema.py:93` | PR1 이 같은 커밋에서 고친다 |

### 3.4 워커 전송

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F27 | 원격 워커의 스냅샷은 `worker_tree_path` 가 만든다. 캐시 잡이면 매번 manifest 와 blob 으로 **전체 tar.gz 를 서버에서 조립**하고(`assemble_tar_from_manifest`) 워커는 그 전체를 받는다 | `remote_workers.py:1153-1167` · `materialize.py:236-266` | 같은 트리를 같은 워커가 두 번 받으면 두 번 다 전부 받는다 |
| F28 | Python 워커는 `RemoteWorker._materialize` → `download_tree` → `extract_tree` 순서로 받는다. `download_tree` 는 `.part` 에 쓴 뒤 이름을 바꾸고 길이를 확인한다 | `remote_worker.py:3398-3414` · `client.py:814-844` | 워커 캐시가 바꾸는 길이다(§4.7) |
| F29 | Rust 워커는 `materialize_tree` 와 `download_tree` 로 받는다. sha256 구현은 이미 있다. 크레이트 허용 목록이 있다(결정 368). 파일 시스템 사용량을 읽는 함수도 이미 있다(`disk_usage` 의 `free_bytes`) | `rust/rcmw/src/tree.rs:30-58` · `rust/rcmw/src/client.rs:345-360` · `rust/rcmw/src/collect.rs:443-450` · `rust/rcmw/Cargo.toml:25` · `rust/rcmw/src/host.rs:751-766` | 워커 캐시가 바꾸는 길이다(§4.7) |
| F30 | 로컬 레인은 이미 blob 에서 바로 자재화한다(`assemble_from_manifest`). blob 경로는 `blob_path` 가 정한다(`<prefix>/aa/<sha>`) | `materialize.py:189` · `materialize.py:166-170` | — |
| F31 | janitor 는 활성 잡과 예약 잡의 manifest 가 참조하는 blob 을 지우지 않는다(`_referenced_blob_keys`) | `janitor.py:779-800` | 워커가 받는 동안 서버의 blob 은 남는다 |
| F32 | 서버의 blob 표와 파일이 어긋난 사고가 있었다(행 6,579개) | `CHANGELOG.md:2155-2162` · 커밋 `3f118098`(2026-09-17, `git show --no-patch` 로 확인) | 워커 캐시는 표를 두지 않고 파일이 정본이다. 읽을 때 sha256 을 다시 본다(결정 641) |
| F33 | 워커 프로토콜은 판 2 다. 등록 응답의 키는 `_register_answer` 가 만든다(`worker_protocol` 포함). 워커 라우트의 정규식은 `tree\|phase\|log\|finish\|artifacts` 를 받는다. 남의 잡에는 403, 끝난 잡에는 409 로 답한다(`_session_job` · `_owned_active`) | `remote_workers.py:94` · `remote_workers.py:893-907` · `server.py:298` · `remote_workers.py:1134-1151` | 새 키와 새 라우트를 여기에 더한다(§4.6) |
| F34 | Rust 워커 `rcmw` 는 넘기기 문서에 모르는 키(`KEYS` 밖)가 있으면 종료 2 로 끝난다. 앞단은 `rcmw --version` 이 자기 판과 같아야 띄운다. 키 벡터와 잠금 시험이 있다. `WorkerConfig` 의 모든 필드는 세 집합 `HANDOFF_KEYS` · `FRONT_KEYS` · `RUST_REFUSED_KEYS` 가운데 정확히 하나에 있어야 한다(`key_set_problems`) | `rust/rcmw/src/handoff.rs:6-8` · `handoff.rs:15` · `src/remote_ci_monitor/worker_launch.py:211-214` · `tests/vectors/worker/handoff_keys.json` · `tests/test_worker_launch_m5u.py:380-384` · `worker_launch.py:42` · `:60` · `:63` · `:80-87` · `:17` | 새 워커 설정 키는 Python 과 Rust 가 같은 PR 에서 받아야 한다(PR2). 그 키는 `HANDOFF_KEYS` 에 넣는다(SH52) |
| F35 | 워커 설정은 `WorkerConfig` 다. `data_dir` 의 기본은 `~/.local/share/rcm-worker` 다. 워커에는 여유 공간 바닥 키가 없다 | `config.py:525-551` | 캐시를 `<data_dir>/tree-cache/` 에 둔다(§4.7) |
| F36 | 서버 쪽 스냅샷 캐시 설정은 `snapshot_cache` · `_days`(30) · `_max_bytes`(4 GiB) · `_scope` 다 | `config.py:128-131` | 재사용 판정이 `snapshot_cache` 와 `snapshot_cache_scope` 를 본다(§4.1) |

### 3.5 측정값

세 값 모두 아직 재지 않았다.

| M | 잴 것 | 값 | 재는 법 | 쓰는 곳 |
|---|---|---|---|---|
| M1 | 원격 tree 잡의 평균 크기, 같은 워커가 같은 트리를 다시 받는 비율 | `—` | 메인 세션이 운영 DB 의 읽기 사본에서 잰다. `jobs` 가운데 `worker_name IS NOT NULL AND source_json LIKE '%"mode":"tree"%'` 인 행의 `source_json.bytes` 와 같은 `tree_hash` 의 반복 수다(`.claude/skills/_shared/test-server.md` 의 읽기 전용 길) | 설계는 이 값에 기대지 않는다 |
| M2 | 같은 `join_key` 가 성공 뒤 7일 안에 다시 제출되는 비율 | `—` | 같은 길로 `join_key` 별 `succeeded` 뒤의 재제출 수를 잰다 | 설계는 이 값에 기대지 않는다 |
| M3 | 운영 서버의 `[[probes]]` 개수 | `—` | 메인 세션이 운영에 반영하기 전에 읽기 전용으로 본다(§6 의 13번) | 0 이면 운영에서 재사용이 일어나지 않는다(F12). 설계는 바뀌지 않는다 |

### 3.6 1라운드가 더한 사실

1라운드를 거치며 더한 사실이다. 기준 커밋은 같다(`276b2355`).

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F37 | JSON 본문의 상한은 `MAX_JSON_BODY = 64 * 1024` 다. 넘으면 `_json_body` 가 413 「JSON body larger than … bytes」로 답한다. manifest 만 따로 `MAX_MANIFEST_BODY`(32 MiB)를 쓴다. manifest 의 항목은 200,000 개까지다(`MAX_MANIFEST_FILES`) | `server.py:273` · `server.py:6013-6016` · `server.py:274` · `core/manifest.py:16` | 해시 하나가 JSON 에서 약 67 바이트라 64 KiB 에는 약 900개만 든다. 워커는 `POST …/blobs` 를 한 번에 512개까지로 나눠 보낸다(결정 638, SH64 · SH65) |
| F38 | 서버는 blob 을 받을 때 내용의 sha256 과 크기를 다시 본다(`receive_blobs`). `.part` 이름은 쓰는 쪽마다 다르다(`.{sha}.{job}.{thread}.part`) | `server.py:4791-4852`(해시 불일치는 `server.py:4852`) · `server.py:4839` | manifest 해시가 맞으면 서버에 있는 내용도 그 해시다. 워커 캐시의 `.part` 이름도 같은 본으로 쓰는 쪽마다 다르게 한다(결정 641) |
| F39 | 클라이언트는 manifest 응답의 `missing` 이 비지 않았으면 `upload_blobs` 로 올린다. 그 업로드가 409 면 밀려난 경우가 아닌 한 `upload failed` 를 내고 종료 3(`EXIT_UNKNOWN`)으로 끝난다 | `client.py:1765-1781`(분기 `client.py:1772`, 올리기 `client.py:1778`) · `core/model.py:69` · `cli.py:1184-1201`(문장 `cli.py:1200`) | 재사용은 `missing` 이 빈 분기에서만 한다. 빠진 blob 이 있으면 지금처럼 올리고 돈다. 서버 캐시가 그 blob 을 지운 경우다(결정 632, SH62) |
| F40 | claim 은 그 순간의 표식을 잡 행 `irreversible` 에 얼린다. 열린 홀드는 같은 그룹의 claim 을 넓게 막는다(범위 · 호스트 · 풀, `_open_hold_sql`). 재사용 잡은 claim 하지 않으므로 그 막기를 거치지 않는다 | `store.py:3579-3581` · `store.py:1292-1303` | 재사용 자격에 「그 프리셋의 그룹에 열린 홀드가 없다」를 같은 넓은 조건으로 넣는다. 얼린 `irreversible = 1` 후보는 원본이 될 수 없다(결정 648, SH61 · SH63) |
| F41 | `validate_manifest` 의 링크 검사는 글자만 본다. `_check_link_target` 은 `posixpath.normpath` 로 푼다. `d/l -> ..` 다음의 `e -> d/l/..` 는 글자로는 안이지만 실제 링크를 따라가면 워크스페이스 밖이다. 지금 워커의 tar 길은 `tarfile.data_filter` 로 풀고 거절은 `snapshot_rejected` 다. 벡터는 `tests/vectors/worker/tar_filter.json` 이다. Rust 워커에는 manifest 검증이 없다(`rust/rcmw/src/tree.rs` 에는 tar 길만 있다) | `core/manifest.py:99-143` · `core/manifest.py:85-96` · `materialize.py:155` · `materialize.py:160-162` | 워커 캐시 길은 서버와 같은 `validate_manifest` 를 다시 돌린다. 링크를 만든 뒤에는 실제 경로(realpath)가 워크스페이스 안인지 본다. 어긋나면 캐시 길을 버리고 `/tree` 로 되돌아간다(결정 642, SH66) |
| F42 | `retention_days_success = 0` 은 합법이다. 업그레이드한 설치가 쓴다. 성공 잡의 로그를 끝나자마자 지우는 설정이다 | `config.py:461-463`(`retention_warning` 설명) · `config.py:1479-1481`(0 이상이면 통과) · `docs/configuration.md:1140` | 유효 기간의 상한이 0 이 되므로 그 서버는 재사용하지 않는다. 오류는 아니다(결정 631, SH70) |
| F43 | `/worker/jobs/{id}/…` 라우트는 디스패치에서 세션을 헤더 `X-RCM-Worker-Session`(`SESSION_HEADER`)으로 먼저 읽는다. 본문이 있는 `phase` · `finish` 만 본문의 `worker_session_id` 를 쓴다 | `remote_workers.py:107` · `server.py:6649-6650` · `remote_workers.py:1172-1174` | 새 `GET …/manifest` · `POST …/blobs` 는 헤더의 세션을 쓴다(결정 638) |
| F44 | 워커 세션 폴더 `<data>/worker-sessions/<S>/` 의 `lock` 은 세션마다 따로다. 같은 `data_dir` 을 두 프로세스가 동시에 쓸 수 있다(재시작이 겹칠 때 · 레인 여럿) | `remote_worker.py:1228` · `remote_worker.py:1384-1390` | 캐시는 시작할 때 1시간보다 오래된 `.part` 만 지운다. 지우기는 다른 프로세스가 그 파일을 열고 있을 수 있다고 전제한다. 열린 파일을 지워도 연 쪽은 계속 읽는다. 열기 전에 사라지면 `ENOENT` 이고 워커는 되돌아간다(결정 641 · 642, SH67 · SH69) |
| F45 | 다른 묶음과 겹치는 파일이 있다. M5z PR1 이 `store.py` · `remote_workers.py` · `cli.py` · `docs/operating.md` · `docs/configuration.md` 를 owns 로 가진다(머지 순서 2, 「claim 막기」 포함). M7 명세는 이 워크트리의 dev(`276b2355`)에 없다(`ls docs` 에 `m7*` 없음). 그래서 M7 의 파일 목록을 모른다(questions 의 EXTERNAL) | `docs/m5z-workplan.md:521` | §5 에 다른 묶음 표를 두고 §6 에 4번(시작 전 확인)을 둔다 |

### 3.7 오너 원칙을 반영하며 확인한 사실

오너의 원칙을 반영하면서 확인한 사실이다. 기준 커밋은 같다(`276b2355`).

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F46 | 알림 훅은 재사용 잡의 상태도 올린다. 알림 env 의 `RCM_SOURCE_MODE` · `RCM_SOURCE_SHA` 는 잡 행의 `source` 에서 온다. rcm-ci-connect 의 상태 훅은 git_ref 이고 sha 가 있으면 상태를 올린다. `succeeded` 는 `success` 로 올린다(`terminal_status`) | `core/notify.py:203` · `core/notify.py:205` · `src/remote_ci_monitor/skills/rcm-ci-connect/templates/rcm_ci_status.py:74-77` · `rcm_ci_config.py:310-311` | git_ref 재사용 잡 행은 `source.sha`(서버가 정한 sha)를 갖고 만들어져야 한다(§4.3, SH71). 상태를 알림 훅으로 올리는 설치에는 사람 손이 필요 없다 |
| F47 | rcm-ci-connect 의 감시는 자기가 낸 잡이 끝났는데 상태가 120초(`HOOK_GRACE_SECONDS = 120`) 동안 pending 이면 그 잡의 결과를 대신 올린다. 감시는 `rcm run <preset> --source git_ref --ref <브랜치> --no-wait` 로 잡을 낸다 | `rcm_ci_watch.py:74` · `rcm_ci_watch.py:1055-1075` · `rcm_ci_watch.py:960-961` | 감시가 낸 잡이 재사용돼도 `success` 가 올라간다. H1 · H2 를 빠뜨려도 거짓 초록이 되지 않는다 |
| F48 | PLAN 결정 6 은 「커밋 상태는 rcm 서버가 올리지 않는다. 잡의 스크립트가 올린다」다 | `PLAN.md:660` | 서버가 상태를 올리지 않는다는 결정을 지킨다. 재사용이 스크립트를 건너뛰는 경우는 F46 · F47 · H1 로 다룬다 |
| F49 | 시작과 reload 때 경고 줄을 내는 곳이 이미 있다. `tool_warnings`(「no preset requires it and no probe runs it」)와 `supersede_warnings` 다. PLAN 은 「설정 오류는 … 조용히 기본값으로 떨어지지 않는다」라고 적었다 | `config.py:1194-1203` · `config.py:488` · `PLAN.md:389` | `reuse = true` 를 적었는데 빼게 되는 프리셋에는 같은 곳에서 경고 한 줄을 낸다(`reuse_warnings`, 결정 631, SH10) |
| F50 | 프리셋 키 `reuse` 는 비어 있다. `_PRESET_KEYS` 에 없고 레포에 `\breuse\b` 를 키로 쓰는 곳이 없다. `--reuse-data-dir` 은 `rcm setup` 의 다른 플래그다. 빼는 표식은 이미 키다. `artifacts_on`(값 검사 포함) · `checks`(파싱 포함) · `keep` · `local_only` · `irreversible` 이다. 릴리스 역할은 `RELEASE_ROLES` 다(`parse_release_profile`) | `config.py:680-710` · `setup.py:1827` · `config.py:698` · `config.py:935-940` · `config.py:701` · `config.py:951` · `config.py:705` · `config.py:708` · `config.py:980` · `config.py:709` · `config.py:990` · `config.py:1963-1972` | — |
| F51 | 기본 템플릿의 프로브는 모두 주석이다(「a commented toolchain catalog … remove the `# `」, `# [[probes]]`). 문서는 「Without any `[[probes]]` the fingerprint is the same every time.」라고 적었다 | `docs/configuration.md:1022-1028` · `examples/server.toml:312` · `docs/configuration.md:2148` | 새로 설치한 서버는 프로브가 0개라서 재사용하지 않는다(H3, §10 의 M8) |
| F52 | 서버의 파일 시스템 여유 바닥은 기본 10 GiB 다(`min_free_bytes`). 워커에는 같은 키가 없다(F35) | `config.py:112` · `core/retention.py:341-355` | 워커 캐시는 같은 10 GiB 를 상수로 쓴다(`TREE_CACHE_MIN_FREE_BYTES`, 결정 640, SH78) |
| F53 | 웹의 지금 「다시 실행」은 명령 복사다. `recentLine` 이 `failed` · `timed_out` · `exhausted` 에만 `rerun` 을 준다. `rerunCommand` 가 `rcm run …` 글을 만들고 최근 행이 그것을 복사 버튼으로 그린다. 웹의 쓰기 동작은 취소가 본이다(`api("/jobs/" + id + "/cancel", {method: "POST", …})`). 서버의 `sub == "/cancel"` 은 `require_client_token` 을 거치며 Bearer 만 받는다. Bearer 만 받는 이유는 브라우저가 Basic 인증을 자동으로 붙이면 내부망 CSRF 가 되기 때문이다. 잡 「상세」는 로그 서랍(`#/jobs/N/log`)이고 `openDrawer` 가 연다. 최근 행은 `renderRecent` 가 그린다 | `web/app.js:1666` · `web/app.js:1701-1712` · `web/app.js:5383` · `web/app.js:5873-5887` · `server.py:6381-6384` · `server.py:1194-1199` · `web/app.js:5786-5806` · `web/app.js:5354` | 「다시 돌리기」는 복사가 아니라 버튼 하나가 서버 라우트를 부르는 방식으로 만든다(결정 649) |
| F54 | tree 잡의 manifest 는 `missing` 판정 전에 그 잡의 폴더에 쓰인다(`manifest.json`, `blob_prefix` 포함). 그래서 재사용된 잡 #B 도 manifest 를 갖는다. 남의 잡 manifest 는 요청자나 admin 에게만 허용된다. blob 이 있는지와 파일이 있는지를 확인하는 함수가 있다(`have_blobs` · `stale_blob_keys`) | `server.py:4764-4772` · `server.py:4709-4710` · `store.py:3132` · `materialize.py:173` | 서버가 #B 의 manifest 와 남은 blob 으로 새 잡을 만들 수 있다(결정 649). blob 이 지워졌으면 새 잡을 만들지 않는다. 서버 캐시의 설정은 30일 · 4 GiB 다(F36) |
| F55 | PLAN 결정 60 은 「데이터를 지우는 값은 설치할 때 파일에서 보여야 한다」다. 워커 템플릿은 키를 주석으로 보인다 | `PLAN.md:718` · `examples/worker.toml:20-22` | `tree_cache_max_bytes` 의 기본값을 같은 모양으로 보인다(PR2) |
| F56 | 다른 묶음이 가진 화면 파일이 있다. M5z PR2 는 `docs/wireframes/web-queue.html` 을 owns 로, `web/app.js` 큐 부분 · `web/i18n.js` · `web/style.css` 를 shared 로 가진다. M5z PR3 은 `web/app.js` 근처 기기 부분과 `docs/usage.md` · `docs/usage.ko.md` 를 가진다. M12 명세는 dev 에 없다(`ls docs` 에 `m12*` 없음) | `docs/m5z-workplan.md:522` · `docs/m5z-workplan.md:523` · `docs/m5z-workplan.md:547` | §5 의 「다른 묶음」 표에서 화면 몫을 나눈다 |

## 4. 설계

소절 제목의 괄호에 그 소절이 따르는 결정 번호를 적었다. 결정마다 오너가 확정했는지 추천인지는 §11 에 있다.

### 4.1 재사용 판정 순서(결정 630 · 631 · 632 · 637 · 648)

제출을 처리하는 순서는 이렇다. 검증과 합류 시도까지는 지금과 같다. 합류하지 못하면 재사용 자격을 본다. 자격이 있으면 후보를 판정한다. 판정이 REUSE 면 재사용 잡으로 답하고 아니면 지금처럼 새 잡을 만든다.

서버는 소스 신원을 직접 확인한 잡에만 사건 `source_verified` 를 남긴다(결정 632). 프리셋이 재사용에서 빠졌는지와 상관없이 모든 잡이 대상이다. 경우마다 아래와 같이 한다.

- tree: `receive_manifest` 가 manifest 를 검증한 뒤 `manifest_tree_hash(manifest) == job.source.tree_hash` 이면 payload `{"tree_hash": "<64 hex>"}` 로 쓴다. `missing` 이 비었든 아니든 쓴다. 빠진 blob 은 서버가 받을 때 sha256 을 다시 보기 때문이다(F38). 두 값이 다르면 쓰지 않고 서버 로그에 한 줄을 남긴다. 그 잡은 지금처럼 진행하며 서버는 제출을 거절하지 않는다.
- git_ref: `_submit_git_ref` 가 잡을 만드는 같은 트랜잭션에서 payload `{"sha": "<서버가 정한 sha>"}` 로 쓴다(F5).
- tar 업로드(blob 없이 `PUT /jobs/{id}/tree`)와 `snapshot_cache = false`: 쓰지 않는다. 그래서 재사용도 되지 않고 원본도 되지 못한다.
- 쓰기 실패: 그 잡은 그대로 돈다. 사건이 없으므로 원본이 되지 못한다(fail-closed).

판정하는 곳은 소스 모드마다 다르다.

- tree: `POST /jobs` 는 지금 그대로 `uploading` 잡을 만든다. 판정은 `receive_manifest` 가 한다. manifest 를 검증한 뒤 `manifest_tree_hash(manifest) == job.source.tree_hash` 이고 `missing` 이 비었을 때만 판정한다(`server.py:4777` 분기, `mark_uploaded` 앞). 해시가 다르면 재사용하지 않고 지금처럼 진행하며 서버 로그에 한 줄을 남긴다. 제출을 거절하지는 않는다. 지금의 동작을 바꾸지 않기 위해서다. 빠진 blob 이 있으면 재사용하지 않고 지금처럼 올린 뒤 돈다(F39). 재사용으로 답한 뒤에 클라이언트가 `upload_blobs` 를 부르면 409 를 받아 종료 3 이 되기 때문이다.
- tar 업로드(blob 없이 `PUT /jobs/{id}/tree`)와 `snapshot_cache = false`: 재사용하지 않고 원본도 되지 못한다. 내용을 풀지 않고는 해시를 낼 수 없다.
- git_ref: `_submit_git_ref` 가 합류에 실패한 뒤 바로 판정한다. sha 는 서버가 정한 값이다.

재사용 자격은 제출 쪽의 조건이다. 아래 가운데 하나라도 거짓이면 판정하지 않고 돌린다.

- 프리셋이 재사용에서 빠지지 않았다. 순수 함수 `reuse_exclusion(preset, config)`(`core/reuse.py`)의 답이 None 이다(§4.5).
- 본문의 `reuse` 가 거짓이 아니다.
- 본문의 `join` 이 거짓이 아니다.
- 지정 머신이 없다.
- 예약이 없다.
- `keep` 요청이 없다.
- 릴리스 라우트(`via_release_route`)가 아니다.
- 프리셋의 `concurrency_group` 에 열린 홀드가 없다(결정 648).

마지막 조건의 홀드는 사람이 확인할 때까지 그 그룹을 멈춘다는 약속이다. 열린 홀드가 있는지는 `_open_hold_sql`(`store.py:1292-1303`)과 같은 넓은 조건으로 본다. 호스트는 모르는 것(`NULL`)으로 둔다. 그룹이 없는 프리셋에는 막힐 그룹이 없다. 홀드 확인은 재사용 잡을 쓰는 같은 트랜잭션에서 한다. 열린 홀드가 있으면 재사용 잡을 쓰지 않고 지금처럼 새 잡을 만든다. 그 잡은 홀드 뒤에서 기다린다. 서버 로그의 코드는 `group_on_hold` 다.

후보는 저장소에서 찾는다. 아래 조건에 맞는 잡 가운데 `id` 가 가장 큰 것 하나를 고른다. 그 잡의 `definition` 사건, `source_verified` 사건이 있는지, 얼린 `irreversible` 을 함께 읽는다.

- `join_key` 가 같다.
- `COALESCE(display_pool, pool)` 이 요청한 풀과 같다.
- `state IN (succeeded, failed, timed_out, exhausted)` 이다.
- `summary_code` 가 `reused_result` 가 아니다.
- `snapshot_cache_scope = "token"` 인 서버에서는 `requester_name` 이 토큰 이름과 같다.

확인 사건이 없는 잡도 「판정 난 가장 새 잡」으로 센다. 그 잡이 가장 새로우면 답은 RUN 이다(fail-closed).

판정은 순수 함수 `core/reuse.py::reuse_verdict` 가 한다. 아래 표에서 위부터 먼저 맞는 줄이 답이다.

| 순서 | 조건 | 판정 |
|---|---|---|
| 1 | 후보가 없다 | RUN `no_pass` |
| 2 | 후보의 상태가 `succeeded` 가 아니다(판정 난 가장 새 잡이 답, 결정 107 의 본) | RUN `last_verdict_not_passed` |
| 3 | 후보에 `source_verified` 가 없다 | RUN `source_unverified` |
| 4 | 후보의 얼린 `irreversible` 이 1 이다(또는 NULL 이 아닌 참) | RUN `candidate_irreversible` |
| 5 | 후보의 `definition` 이 없거나, 충돌이거나, 지금 정의와 다르다 | RUN `definition_changed` |
| 6 | `finished_at < now − max_age`(서버 시계, 원본이 끝난 시각) | RUN `too_old` |
| 7 | 후보의 `fingerprint_hash` 가 None 이다. 또는 원본 머신(`worker_name`, NULL 이면 `@local`)의 지금 보고가 없거나, 그 지문이 None 이거나, 다르다 | RUN `environment_changed` |
| 8 | 그 밖 | REUSE |

6번의 `max_age` 는 min(`REUSE_MAX_AGE_HOURS` = 168, `retention_days_success × 24`) 시간이다. 판정을 부르는 쪽이 이 값을 넘긴다. 순수 함수는 값을 받기만 한다. SH13 은 이 값으로 1시간을 주입한다.

판정 코드는 서버 로그에만 남긴다. 재사용하지 않은 이유를 사용자에게 보이는 곳에 새로 내지 않으며 키도 늘리지 않는다. 판정하다가 예외가 나면 RUN 으로 처리하고(fail-closed) 로그를 남긴다.

판정은 트랜잭션 밖에서 한다. 재사용 잡 쓰기와 홀드 확인은 한 트랜잭션이다. 판정과 쓰기 사이에 다른 잡이 끝나서 「가장 새 판정」이 바뀔 수 있다. 이 경우는 시험에서 뺐다(§7.1 의 제외 줄, 조건 ②). 그때도 재사용한 결과는 서버가 확인한 같은 내용 · 정의 · 환경의 진짜 통과다.

`manifest_tree_hash(manifest)` 는 PR1 이 `core/manifest.py` 에 더하는 순수 함수다. 항목은 파일마다 (`path`, `0o100000 | mode`, `sha256`) 이고 링크마다 (`path`, `0o120000`, sha256(target UTF-8)) 다. 파일 모드 0o755 는 `100755` 가 되고 0o644 는 `100644` 가 된다. 이 항목을 `core/snapshot.py::tree_hash` 와 같은 줄 모양(경로순, `{mode:o}`)으로 합친다. 따로 구현하지 않고 그 함수를 그대로 부른다.

### 4.2 실행 정의(결정 635)

`definition_hash(preset, repo_url)` 은 정렬한 JSON `{argv, env, env_passthrough, requires, timeout_seconds, repo, repo_url}` 의 sha256 hex(64자)다. 아래 값은 해시에 넣지 않는다.

- `description` · `expected_seconds` · `concurrency_group` · `priority` · `pool(s)` · `duration_key_inputs` · `retry` · `supersede` · `sample` · `placement` · `reuse`
- `inputs` 스키마. 입력 값은 `join_key` 에 이미 있다.

정의는 프로세스에 넘긴 바로 그 프리셋 객체에서 계산해 기록한다. 로컬은 `Worker.execute` 의 `preset`(`worker.py:672` 뒤)이고 원격은 `_claim_payload`(`remote_workers.py:933`)다. 새 사건 종류 `definition` 으로 남기며 payload 는 `{"hash": "<64 hex>"}` 다. 프리셋이 재사용에서 빠졌는지와 상관없이 모든 잡에 쓴다.

한 잡에 정의 사건은 하나다. 이미 있는데 다른 값을 쓰려 하면 payload 를 `{"hash": null, "conflict": true}` 로 바꿔 쓴다. 그 잡은 재사용 후보가 되지 못한다(SH32). 쓰기가 실패하면 잡은 그대로 돈다. 정의가 없으므로 그 잡은 재사용되지 않는다.

버린 안은 셋이다.

- `jobs.definition_hash` 열을 더하는 안: DB 버전을 올린다.
- claim 트랜잭션에서 `store.definitions` 표로 기록하는 안: F16 의 reload 가 그 사이에 끼면 기록과 실행이 어긋난다. 거짓 초록 쪽으로 틀릴 수 있다. 「cannot be undone」 목록의 「wrong exit code that makes a gate pass」에 해당한다.
- 워커가 받은 프리셋의 해시를 finish 에 실어 보내는 안: 프로토콜을 바꾸고 워커의 말을 믿게 된다.

### 4.3 재사용 잡(결정 634)

tree 제출은 이미 있는 `uploading` 잡을 한 트랜잭션에서 `succeeded` 로 바꾼다(`only_from=(UPLOADING,)`). 전이는 `uploading → succeeded` 다. 그때 아래 표의 값을 쓴다.

| 칸 | 값 |
|---|---|
| `exit_code` | 0 |
| `started_at` | NULL |
| `finished_at` | now |
| `sample` | 0 |
| `summary_code` | `"reused_result"` |
| `summary_args` | `{job_id, requester, ran_on, finished_at}`. 원본에서 복사한다. 원본 행이 metadata 보존으로 지워져도 남는다 |
| `summary` | 코드 문장 |

이때 manifest 응답은 `missing: []` · `missing_bytes: 0` · `state: "succeeded"` · `reused_from` 을 싣는다.

git_ref 제출은 새 저장소 메서드가 `succeeded` 인 잡 행을 바로 넣는다. 요청자의 `cancel_job` 을 담은 `submission` capability 도 같은 트랜잭션에서 넣는다. M5l S8 과 같은 방식이다. 전이는 `succeeded` 하나다. 재사용 잡 행의 `source` 는 보통의 git_ref 잡과 같아서 `ref` 와 서버가 정한 `sha` 가 있다. 그래서 알림 env `RCM_SOURCE_SHA` 가 그 sha 다(F46, SH71). 재사용 잡 자신에게도 `source_verified` 를 쓴다. 다만 `summary_code = reused_result` 라서 후보 질의에서 빠진다.

두 경우 모두 `_publish_job` 이 `job_finished` 를 내고 알림과 SSE 가 나간다. 표본 표시도 같은 길을 따르지만 재사용 잡은 표본이 아니다.

재사용 잡은 supersede 를 부르지 않고 레인을 깨우지 않는다. `_publish_job` 이 `wake_copier` 를 부르기는 한다. keep 이 없어서 할 일은 없다.

원본 잡은 바뀌지 않는다. `join_count` 도 그대로다. 재사용 잡의 요청자는 제출한 토큰이다.

요약 코드 `reused_result` 의 문장은 아래와 같다.

```
passed in job #<job_id> — not run again
```

버린 안은 둘이다.

- 합류처럼 원본 번호를 그대로 돌려주는 안: 끝난 잡에 합류자를 붙이면 알림, 취소 capability, 「내 잡」이 제출마다 생기지 않는다.
- `reuse_of` 열을 더하는 안: DB 버전을 올린다. 열 없이 가리키는 본이 이미 있다(F10 · M5o 결정 114).

### 4.4 보이는 것(결정 634 · 637 · 649)

잡 문서에 키 `reused_from` 을 더한다. `GET /jobs/{id}`, 최근 완료 행, `rcm wait` 와 `rcm run` 의 최종 JSON 이 잡 문서를 싣는다. 값은 `{job_id, requester, ran_on, finished_at}` 이거나 null 이다. 재사용 잡 자신의 `ran_on` 은 null 이다. 돌지 않았기 때문이다(F24).

git_ref 의 `POST /jobs` 응답과 tree 의 manifest 응답은 `state: "succeeded"` 와 `reused_from` 을 싣는다. `joined` 는 `false` 다.

`rcm run` 과 `rcm wait`(`cmd_wait`, `cli.py:1847`)는 글 모드에서 잡 문서에 `reused_from` 이 있으면 stderr 에 같은 영어 한 줄을 낸다. `--json` 일 때는 줄을 내지 않고 `reused_from` 만 싣는다.

```
reused job #<A>: passed on <ran_on> at <HH:MM>, requested by <label> — not run again (--no-reuse runs it)
```

`rcm jobs` 와 `rcm top` 의 최근 줄은 `reused #<A>` 를 보인다(render_text).

`rcm logs N` 은 지금 프로세스가 시작하기 전에 끝난 잡에 404 「no log — the job ended before its process started」로 답한다(`server.py:5440-5441`). 같은 분기에서 재사용 잡이면 404 `log_reused` 와 `reused_from` 을 준다. 웹의 로그 서랍(PR3)은 그 본문으로 「#A 의 결과를 썼다 · #A 로그 열기」를 그린다. 링크는 `openDrawer(A)` 다. CLI 의 `rcm logs N` 은 같은 본문으로 아래 한 줄을 낸다. 종료 코드는 지금의 「로그 없음」과 같다.

```
job #N reused #A's result; its log is job #A's
```

알림 훅은 env `RCM_REUSED_FROM` 을 받는다. 값은 원본 잡 번호이고 재사용이 아니면 빈 값이다. 재사용 잡의 알림에서 `RCM_STATE` 는 `succeeded`, `RCM_EXIT_CODE` 는 `0`, `RCM_MACHINE` 은 빈 값이다. `RCM_SUMMARY` 는 요약 코드의 문장이고 알림에서 한 줄로 보인다.

웹은 PR3 에서 최근 완료 행과 로그 서랍에 「재사용 · #A」 배지를 단다(EN 「reused · #A」). 배지는 #A 로 가는 링크다(`data-goto`, F53 의 `jlink` 본). 같은 곳에 「다시 돌리기」 버튼도 단다(EN 「Run again」, §4.9). 서버가 문장을 내려보내지 않고 페이지가 `summary_code` 와 `summary_args` 로 그린다(결정 37).

재사용 잡은 `sample = 0` 이라서 표본에 들지 않는다. 실패 창에서도 빠지도록 `WINDOW_EXCLUDED_CODES` 에 `reused_result` 를 더한다.

### 4.5 설정(결정 630 · 631 · 636)

재사용은 적지 않아도 켜져 있다. 프리셋 키 `reuse` 는 끌 때만 적는다.

```toml
[[presets]]
name = "gate"
# …
# reuse = false          # M11 — 적지 않으면 재사용한다(기본). 잡 안에서 바깥 상태를 스스로 올리는 프리셋만 끈다
```

프리셋 키 `reuse` 는 bool 이고 기본은 true 다. 값이 bool 이 아니면 설정 오류이고 오류가 키 이름을 찍는다(`PLAN.md:389` 그대로). `true` 는 기본과 같으며 아래의 빼기를 이기지 못한다.

rcm 은 아래 표의 조건에 맞는 프리셋을 재사용에서 뺀다. 마지막 두 줄은 서버의 조건이라서 그 서버는 어느 프리셋도 재사용하지 않는다. 판정은 순수 함수 `reuse_exclusion(preset, config)` 가 한다. 표에서 위부터 먼저 맞는 줄의 낱말이 답이고 그 낱말이 서버 로그에 남는다.

| 낱말 | 조건 | 왜 |
|---|---|---|
| `reuse_false` | 프리셋 `reuse = false` | 사람이 끈 것(H1) |
| `irreversible` | 프리셋 `irreversible = true` | 되돌릴 수 없는 일은 「했다」가 매번의 사실이다 |
| `local_only` | 프리셋 `local_only = true` | 그 머신에서만의 일(M5t-a) |
| `keep` | 프리셋 `keep = true` | 보관함에 넣는 일은 그 잡의 산출물이 필요하다 |
| `artifacts_always` | `artifacts` 가 있고 `artifacts_on` 이 `"failure"` 가 아니다(F50 :935-940) | 재사용 잡에는 산출물이 없다 |
| `check_preset_target` | 다른 프리셋의 `checks` 에 이름이 있다 | 점검 상태는 「그 워커에서 돈 잡」이어야 한다(docs/configuration.md:2263-2272) |
| `release_preset` | `[[repos]]` 릴리스 프로파일의 역할 프리셋(`RELEASE_ROLES`) | 릴리스 단계는 매번의 사실이다 |
| `probes_empty` | 서버 `[[probes]]` 가 0개 | 환경을 판정할 수 없다(F12) |
| `success_logs_off` | 서버 `retention_days_success = 0` | 원본의 증거가 없다(F42) |

어느 것도 서버의 시작과 reload 를 막지 않는다. `reuse = true` 를 적은 프리셋이 빠지면 서버가 경고 한 줄을 낸다. 경고는 `reuse_warnings(cfg)` 가 만든다(`config.py`, `tool_warnings` 옆). 적지 않은 프리셋에는 경고도 없다. 재사용이 기본이기 때문이다.

```
preset '<name>': reuse = true has no effect (<낱말>)
```

`include` 로 들인 프리셋도 병합한 뒤에 같은 검사를 받는다.

유효 기간에는 설정 키가 없다. 상수 `REUSE_MAX_AGE_HOURS = 168`(`core/reuse.py`)을 쓰고 실제 값은 min(168, `retention_days_success × 24`) 시간이다.

버린 안은 넷이다.

- 2판의 설정 오류: 사람이 설정을 고쳐야 서버가 뜬다(오너 원칙 ⑤).
- 서버 전체 스위치 `[server] reuse`: 손볼 값이 늘어난다.
- 스크립트가 바깥 상태를 올리는지를 rcm 이 짐작하는 안(예: `env_passthrough` 에 토큰 이름이 있는지): 틀리면 잘못 빼는 것도 잘못 넣는 것도 조용히 일어난다.
- 빠진 프리셋을 화면에 보이는 안: 키가 늘어난다. 서버 로그 한 줄이면 된다.

### 4.6 워커 캐시의 서버 쪽(결정 638 · 639)

등록 응답에 `tree_blobs`(bool)를 더한다. 키만 더하므로 `worker_protocol` 은 2 그대로다. 값은 서버가 `snapshot_cache = true` 이고 `snapshot_cache_scope = "global"` 일 때 `true` 이고 그 밖에는 `false` 다. token 범위 서버는 워커 디스크에 여러 토큰의 내용이 오래 남지 않도록 이 기능을 알리지 않는다. 그 서버의 워커는 지금의 `/tree` 를 쓴다(SH79).

새 라우트는 둘이다. 두 라우트 모두 헤더 `X-RCM-Worker-Session` 의 세션을 쓴다. 디스패치가 그 헤더를 이미 읽는다(F43). 본문에는 `worker_session_id` 를 싣지 않는다.

`GET /worker/jobs/{id}/manifest` 는 세션이 있고 자기 활성 잡일 때만 답한다(`_owned_active`). 200 의 본문은 `{files:[{path,mode,size,sha256}], links:[{path,target}]}` 이다. 서버 내부 값인 `missing` 과 `blob_prefix` 는 싣지 않는다. tar 로 올린 잡에는 404 `no_manifest` 로 답한다. git_ref 잡에도 404 로 답하며 문장은 지금의 `/tree` 와 같다. `tree_blobs` 가 false 인 서버도 404 `no_manifest` 로 답한다. 워커가 잘못 불러도 되돌아간다.

`POST /worker/jobs/{id}/blobs` 는 본문 `{"sha256": [..]}` 를 받아 200 `application/gzip` tar 로 답한다. 멤버 이름은 sha256 이다. 클라이언트의 `upload_blobs` 가 올리는 tar 와 같은 모양이다. 서버는 manifest 의 `blob_prefix` 를 붙여 `blob_path` 로 파일을 찾는다. `blob_prefix` 는 job_dir 의 manifest.json 에 있고 `server.py:4764-4772` 가 쓴다. 한도와 오류에는 아래와 같이 답한다.

| 경우 | 답 |
|---|---|
| 본문이 64 KiB 를 넘는다 | 413(지금의 `_json_body`, F37) |
| 해시가 `WORKER_BLOBS_PER_REQUEST = 512` 개를 넘는다(중복은 한 번으로 센다) | 400 `too_many_blobs` |
| 해시 모양이 틀렸다 · 목록이 아니다 | 400 |
| 요청한 해시가 하나라도 그 잡의 manifest 에 없다 | 400 `blob_not_in_manifest`. 서버에 그 blob 이 있는지와 상관없이 같은 답이다(존재 오라클 없음) |
| 서버에 그 파일이 없다 | 409 `blob_missing`. 지금의 조립 길과 같은 코드다(`materialize.py:261`) |

응답의 합계 바이트는 따로 세지 않는다. 서버는 중복을 빼고 manifest 안의 해시만 받으므로 합계는 manifest 합계 이하다. manifest 합계는 `max_snapshot_bytes` 이하이고 이 상한은 `validate_manifest` 가 이미 막았다(`core/manifest.py:130`).

512 를 고른 이유는 64 KiB 안에 넉넉히 들기 때문이다. 해시 512개는 약 34 KiB 다(512 × 약 67 바이트). 이 상수는 서버와 두 워커(Python · Rust)가 같은 값을 쓰고 공용 벡터가 잠근다.

라우트 정규식(`server.py:298`)에 `manifest|blobs` 를 더한다. `GET /worker/jobs/{id}/tree` 는 그대로 둔다. 옛 워커와 되돌아가기(§4.7)가 이 라우트를 쓴다.

서버는 잡마다 로그 한 줄을 남긴다. 새 JSON 키는 없다.

```
worker tree #N: X of Y bytes sent
```

버린 안은 워커가 가진 해시 목록을 서버에 보내고 서버가 빠진 것만 tar 로 주는 방식이다. 이 방식에서는 서버가 워커의 캐시 목록을 큰 본문으로 받는다. 워커가 manifest 를 받아 스스로 빼는 쪽이 본문이 작고 서버에 상태가 없다.

이 라우트만 본문 상한(`_json_body`)을 32 MiB 로 올리는 안도 버렸다. 큰 본문 하나가 핸들러를 오래 잡는다. 요청을 나누는 쪽은 응답 tar 도 작게 끊는다.

token 범위 서버에서도 이 기능을 알리고 워커 캐시를 토큰별로 나누는 안도 버렸다. 워커가 토큰을 모르므로 서버가 키를 더 줘야 한다. 그 서버들은 지금처럼 받아도 결과가 같다.

### 4.7 워커 캐시의 워커 쪽(결정 640 · 641 · 642 · 643)

설정 키는 `tree_cache_max_bytes` 이고 worker.toml 에 적는다. 기본은 4 GiB(4 × 1024³)이고 `0` 은 끔이다. 0 이 아니면 하한은 64 MiB(`TREE_CACHE_MIN_BYTES`)다. 그보다 작으면 설정 오류이고 오류가 키 이름을 찍는다. env 키는 만들지 않는다. 템플릿 `examples/worker.toml` 에는 아래 주석 한 줄을 넣어 기본값을 보인다(F55).

```toml
# tree_cache_max_bytes = 4294967296   # files kept to skip re-downloads; 0 turns it off
```

캐시는 `<data_dir>/tree-cache/aa/<sha256>` 에 둔다. 표는 두지 않으며 파일이 정본이다(F32). 폴더는 0700, 파일은 0600 으로 만든다. 같은 머신의 다른 사용자가 소스를 읽지 못하게 하려는 것이다.

워커는 서버에 이 기능이 있는지를 마지막 등록 응답의 `tree_blobs` 로 정한다. 재등록할 때마다 그 값을 다시 읽는다. 서버가 옛 판으로 바뀌면 다음 잡부터 `/tree` 를 쓴다.

워커는 디스크 바닥을 스스로 지킨다(결정 640). 잡마다 캐시 길을 쓰기 전에 `<data_dir>` 가 있는 파일 시스템의 여유를 읽는다. Python 은 `shutil.disk_usage(<data_dir>)`, Rust 는 `host::disk_usage`(F29)를 쓴다. 그 값으로 이 잡에서 쓸 한도를 낸다.

```
쓸 한도 = min(tree_cache_max_bytes, 캐시 합계 + 여유 − TREE_CACHE_MIN_FREE_BYTES)
```

`TREE_CACHE_MIN_FREE_BYTES` 는 10 GiB 다. 서버의 `min_free_bytes` 기본값과 같다(F52). 쓸 한도에 따라 워커가 하는 일은 셋으로 나뉜다.

- 쓸 한도가 64 MiB 보다 작다: 이 잡은 캐시 길을 건너뛰고 지금처럼 `GET /tree` 로 전체를 받는다. 그리고 캐시를 오래 안 쓴 것부터 `max(0, 쓸 한도)` 까지 지운다.
- 여유를 읽지 못했다(OSError): 이 잡은 `GET /tree` 로 받는다. 모르면 캐시를 쓰지 않는다.
- 그 밖: 캐시 길로 받는다. 끝난 뒤의 지우기는 쓸 한도를 기준으로 한다(아래의 한도 문단).

캐시를 켠 워커가 `tree_blobs: true` 를 말하는 서버에서 tree 잡을 받았고 쓸 한도가 64 MiB 이상이면 순서는 아래와 같다.

1. manifest 를 받는다.
2. manifest 를 검증한다. 서버와 같은 `validate_manifest`(`core/manifest.py:99`)를 쓴다. 보는 것은 경로(절대 · `..` · 빈 조각 · NUL · 백슬래시 · `.git/`), 중복, 파일이면서 디렉터리인 경로, 링크 target 의 글자 검사다. 크기 상한은 서버가 이미 봤으므로 워커는 상한 없이 부른다. Rust 는 같은 규칙을 옮긴다(PR4). 공용 벡터가 두 구현을 잠근다.
3. 캐시에 없는 해시를 `WORKER_BLOBS_PER_REQUEST`(512)개씩 나눠 `POST …/blobs` 로 받는다. 멤버마다 `.part` 에 쓰면서 sha256 을 계산한다. 맞으면 `rename` 하고 다르면 버린다. `.part` 이름은 쓰는 쪽마다 다르다(`.<sha>.<pid>.<thread>.part`, F38 의 본). 최종 파일이 이미 있으면 `.part` 를 지운다. 다른 레인이나 프로세스가 먼저 쓴 것이고 내용이 같다.
4. 워크스페이스를 `assemble_plan`(`core/manifest.py:164-181`)의 순서대로 만든다. 디렉터리, 파일, 링크 순이다. 파일은 캐시에서 복사하면서 sha256 을 다시 계산한다. 다르면 그 blob 을 지우고 한 번 다시 받는다. 하드링크는 쓰지 않는다. 잡이 파일을 고치면 캐시가 깨지기 때문이다.
5. 링크를 모두 만든 뒤 링크마다 실제 경로가 워크스페이스 안인지 본다. Python 은 `os.path.realpath`, Rust 는 `canonicalize` 를 쓴다. 글자 검사가 놓치는 링크 사슬을 잡으려는 것이다(F41). 밖이면 워크스페이스를 지우고 되돌아간다.

아래 경우에 워커는 워크스페이스를 지우고 지금의 `GET /tree` 로 전체 tar 를 한 번 받는다. 이것이 되돌아가기다. 잡은 캐시 때문에 실패하지 않는다.

- 서버의 등록 응답에 `tree_blobs` 가 없거나 false 다.
- manifest 요청이 404 다.
- manifest 검증이 실패한다.
- 링크가 워크스페이스 밖을 가리킨다.
- blobs 요청이 4xx 다(409 `blob_missing` · 400 `too_many_blobs` · 413 포함).
- 받은 blob 의 해시가 맞지 않는다.
- 캐시 길에서 OSError 가 난다. 어떤 OSError 든 같다. 캐시 쓰기, 캐시 읽기, 캐시 파일이 열기 전에 사라진 `ENOENT`, 워크스페이스에 쓰기가 모두 여기에 든다. 디스크 부족도 든다.

전체 tar 도 실패하면 결과는 지금과 같다(`snapshot_download_failed` · `snapshot_unreachable` · `snapshot_rejected`). `snapshot_rejected` 는 tar 를 풀 때의 거절이다(`materialize.py:160-162`).

끊김(상태 0 · 503)은 되돌아가기보다 먼저 본다. 지금처럼 `snapshot_unreachable` 이고 잡은 `lost` 가 된다(결정 259).

한도는 자재화가 끝날 때마다 본다. 합계가 쓸 한도를 넘으면 mtime 이 오래된 것부터 지워 쓸 한도의 90% 로 줄인다. 캐시에 blob 을 쓸 때와 캐시에서 복사할 때마다 mtime 을 갱신한다. 같은 프로세스의 레인끼리는 잠금 하나로 지우기와 쓰기(rename)가 겹치지 않게 한다. 다른 프로세스가 같은 `data_dir` 을 쓸 수 있으므로(F44) 프로세스 사이는 잠그지 않는다. 열린 파일은 지워져도 연 쪽이 끝까지 읽는다. 열기 전에 사라지면 `ENOENT` 가 나고 워커는 되돌아간다. 복사가 끝난 blob 은 워크스페이스에 이미 있으므로 캐시에서 지워져도 도는 잡은 안전하다.

오래 안 쓴 blob 도 지운다. mtime 이 `TREE_CACHE_MAX_IDLE_DAYS = 7` 일보다 오래된 blob 은 워커가 시작할 때와 자재화가 끝날 때 지운다. 재사용의 유효 기간과 같은 7일이다. 한 주 동안 안 쓴 트리가 다시 올 일은 드물다. 이렇게 지우면 소스가 서브의 디스크에 오래 남지 않는다.

`kill -9` 로 반쯤 쓴 파일은 `.part` 로만 남는다. 워커는 시작할 때 mtime 이 1시간보다 오래된 `.part` 만 지운다. 다른 프로세스가 지금 쓰는 `.part` 는 남긴다(F44).

Python 워커와 Rust 워커는 같은 곳에 같은 모양으로 캐시를 두고 같은 검증, 같은 바닥, 같은 권한을 쓴다. 그래서 구현을 바꿔도 캐시를 이어 쓴다. 새 벡터 `tests/vectors/worker/tree_cache.json` 이 두 구현을 잠근다. 벡터에는 캐시 경로 계산, 한도 지우기 순서, `WORKER_BLOBS_PER_REQUEST` 나누기, 쓸 한도 계산, 7일 지우기, 잘못된 manifest 의 경우를 둔다. 쓸 한도 계산의 경우는 여유 · 캐시 합계 · 바닥을 넣으면 한도나 「건너뜀」이 나오는 꼴이다. 잘못된 manifest 의 경우는 여섯이다. `..` 조각 · 절대 경로 · 링크 사슬(`d/l -> ..` 와 `e -> d/l/..`) · 중복 경로 · 파일이면서 디렉터리 · `.git/` 이고 답은 모두 「되돌아가기」다.

넘기기 문서의 키 `tree_cache_max_bytes` 는 Python `worker_launch.HANDOFF_KEYS` 와 Rust `handoff::KEYS` 에 같은 PR(PR2)에서 더한다(F34). `FRONT_KEYS` 와 `RUST_REFUSED_KEYS` 에는 넣지 않는다. `key_set_problems`(`worker_launch.py:80-87`)가 빈 목록이어야 하기 때문이다. PR2 의 Rust 는 키를 받기만 하고 캐시 없이 지금처럼 `/tree` 를 쓴다. 캐시는 PR4 가 붙인다. `RUST_REFUSED_KEYS` 에 넣으면 기본 설정의 Rust 워커가 PR2 와 PR4 사이에 종료 2 로 끝나 시작조차 못 한다. 기본이 4 GiB 라서 모든 Rust 워커가 그렇게 된다. 캐시는 최적화일 뿐이라서 그렇게 두지 않는다.

버린 안은 셋이다.

- 기본 끔(2판): 오너가 승인한 값이 「기본 켜짐(4 GiB)」이다.
- 여유 바닥을 워커 설정 키로 두는 안: 손볼 값이 늘어난다. 서버의 기본값과 같은 상수를 쓴다.
- 한도를 디스크의 몇 % 로 정하는 안: 디스크가 작은 머신에서 4 GiB 를 넘게 쓸 수 있다. 상한은 오너가 정한 4 GiB 다.

### 4.8 얼리는 계약

아래 계약은 명세가 머지되면 얼린다.

| 종류 | 무엇 | 바뀜 |
|---|---|---|
| `schema_version` | 1 | 그대로. 키 추가: 잡 문서 · 최근 행 `reused_from` |
| DB | v27 | 그대로. 새 사건 종류 `definition` · `source_verified`(events 스키마 그대로), 새 요약 코드 `reused_result` |
| `POST /jobs` 요청 | `reuse` (bool, 기본 true) | 추가 |
| `POST /jobs`(git_ref) · `POST /jobs/{id}/tree/manifest` 응답 | `reused_from`, `state: "succeeded"` | 추가. 재사용 응답의 `missing` 은 늘 `[]` |
| `GET /jobs/{id}/log` | 재사용 잡에 404 `log_reused` + `reused_from` | 추가 |
| `POST /jobs/{id}/run-again` | 본문 `{}`, Bearer 만. 200 = `POST /jobs` 와 같은 모양(`job_id` · `url` · `state`). 409 `job_not_reused` · 409 `source_gone` · 403 · 401 · 404 | 추가(새 라우트) |
| 워커 프로토콜 | 2 | 그대로. 등록 응답 `tree_blobs`(bool), 라우트 `GET /worker/jobs/{id}/manifest` · `POST /worker/jobs/{id}/blobs` 추가. 세션은 헤더 `X-RCM-Worker-Session`, 요청당 해시 ≤ 512(`WORKER_BLOBS_PER_REQUEST`), 넘으면 400 `too_many_blobs`, 본문 64 KiB 초과 413 |
| 종료 코드 | `rcm wait`/`rcm run` | 그대로(재사용 = `succeeded` = 0) |
| CLI | `rcm run --no-reuse` | 추가. `rcm run` · `rcm wait` stderr 재사용 줄 |
| 서버 설정 | 프리셋 키 `reuse`(bool, 기본 true) | 추가. 2판의 `[presets.reuse] max_age_hours` 는 없다 |
| 워커 설정 | `tree_cache_max_bytes`(기본 4 GiB, 0 = 끔, 하한 64 MiB) | 추가. env 키 없음 |
| 알림 env | `RCM_REUSED_FROM` | 추가(키는 늘 있고 아니면 빈 값) |
| Rust 넘기기 | `tree_cache_max_bytes` | `handoff::KEYS` 18 → 19. Python 쪽은 `HANDOFF_KEYS` 에만 |

### 4.9 다시 돌리기(결정 649)

재사용 잡을 실제로 다시 돌리는 길이다. 웹의 버튼 하나가 새 라우트 `POST /jobs/{id}/run-again` 을 부른다.

이 라우트는 쓰기라서 `require_client_token` 을 거치며 Bearer 만 받는다. `/cancel`(`server.py:6381-6384`)과 같은 곳에 두고 이유도 같다(F53). 본문은 `{}` 이고 서버는 읽고 버린다.

대상은 재사용 잡뿐이다(`summary_code = reused_result`). 다른 잡에는 409 `job_not_reused` 로 답한다. 실패한 잡에는 지금의 복사 명령이 있다(F53). 대상을 넓히는 일은 M12 나 나중의 몫이다.

아무 클라이언트 토큰이나 이 라우트를 부를 수 있다. 다만 `snapshot_cache_scope = "token"` 서버의 tree 잡은 그 잡의 요청자나 admin 만 부를 수 있고 아니면 403 이다. blob 이 토큰별이기 때문이다(`server.py:4709-4710` 의 본).

서버는 원래 제출과 같은 프리셋, 입력, 우선순위, 링크로 새 제출을 만든다. 새 제출은 `reuse: false` 이고 요청자는 버튼을 누른 토큰이다. 합류는 지금 규칙을 따른다. 같은 키의 활성 실제 실행이 있으면 그 잡에 합류한다. 그 잡도 실제 실행이기 때문이다. 소스는 모드마다 아래와 같이 다룬다.

- git_ref: 같은 `ref` 와 같은 sha 를 쓴다. ref 를 다시 풀지 않는다. 그 커밋을 다시 돌리는 것이기 때문이다. 잡을 만들 때 `source_verified` 를 남긴다(§4.1).
- tree: 재사용 잡 #B 의 `manifest.json`(F54)을 새 잡 폴더로 복사해 쓴다. 다만 서버는 잡을 만들기 전에 그 manifest 의 모든 해시가 서버 blob 에 있는지 먼저 본다(`have_blobs` 와 `stale_blob_keys`). 하나라도 없으면 409 `source_gone` 으로 답하고 잡을 만들지 않는다. 다 있으면 새 잡을 `uploading` 으로 만들고 `receive_manifest` 와 같은 함수로 넘긴다. 그 함수가 `source_verified` 쓰기, `missing` 이 빈 분기, `mark_uploaded`, `_after_upload` 를 거치고 잡은 `queued` 가 된다.

`source_gone` 을 받으면 웹은 「원본 파일이 서버에 더 없습니다 — 작업 폴더에서 다시 내 주세요」라는 문구와 복사 명령을 보인다. 복사 명령은 `rerunCommand`(`web/app.js:1701-1712`)의 본에 `--no-reuse` 를 붙인 것이다.

성공하면 서버는 200 `{job_id, url, state}` 로 답한다. 웹은 토스트 「#C 다시 돌리는 중」을 띄우고 큐에서 #C 를 강조한다(`state.hl`, `web/app.js:5374` 의 본). 401 과 403 은 지금의 `tokenRejected` 절차를 따른다(`web/app.js:4332`, 취소가 부르는 곳은 `:5881`).

CLI 의 뒷길은 작업 폴더에서 치는 `rcm run … --no-reuse` 다. 같은 라우트를 부르는 새 CLI 명령은 만들지 않는다. CLI 사용자는 이미 소스 옆에 있기 때문이다.

버린 안은 셋이다.

- 복사 버튼(지금 실패 행의 본): 명령을 치게 한다(오너 원칙 ③).
- 모든 끝난 잡에 버튼을 다는 안: 범위가 넓어지고 실패 행의 복사 명령과 겹친다. M12 가 원하면 같은 라우트를 넓힌다.
- tree 잡에서 blob 이 없을 때 잡을 만든 뒤 `cancelled` 로 끝내는 안: 큐에 쓸모없는 잡이 남는다.

## 5. 작업 분할과 병렬

PR0 은 이 명세 PR 이다. `docs/m11-workplan.md` 를 더하고 `PLAN.md` 의 네 곳을 고친다. 머리 인용, 판 번호, 마일스톤 한 줄, 결정 번호 안내다. 같은 날 열린 다른 명세 PR 들도 같은 네 곳을 고친다. 그래서 나중에 머지되는 쪽이 dev 를 받아 양쪽 줄을 모두 남긴다. `docs/m5z-workplan.md` §5 의 규칙이다.

CI 를 줄이려고 2판의 PR 여섯을 넷으로 합쳤다. 오너가 「ci 가 시간 오래걸리니까 적당히 합쳐서 올리는건 어때? … ci 를 최소화해서 올려 진짜 필요한것들만」이라고 말했기 때문이다. 2판의 PR1 과 PR2 가 PR1 이 됐고 PR4 와 PR5 가 PR2 가 됐다. 2판의 PR3 은 그대로 PR3 이고 PR6 은 PR4 가 됐다. PR 마다 `rcm-ci` 의 전체 판이 한 번 이상 돈다. PR 이 여섯에서 넷으로 줄면 그 횟수도 준다. 각 PR 은 다 됐을 때 한 번만 push 한다. 중간에 push 할 때마다 감시가 `rcm-ci` 를 내기 때문이다(F47 의 감시, `.claude/skills/dev-batch/SKILL.md:126`).

구현은 PR 넷으로 나눈다. 물결은 함께 짓는 PR 의 묶음이다. lane 칸의 `full` 은 전체 레인이다. 이 레인은 PR 하나가 거치는 검사 절차이고 워커의 레인과는 다른 말이다(`docs/m5z-workplan.md` §1.3). 넷 모두 full 이다. 오너가 승인한 「꼼꼼한 길」을 따른 것이다(결정 645).

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 함께 도는 PR | owns | shared | 머지 순서 | lane(확정 「꼼꼼한 길」 · 이유) |
|---|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m11-share-passed-work-workplan`(이 PR) | 명세 + PLAN.md 네 곳 | — | 0 | — | `docs/m11-workplan.md` | `PLAN.md` | 1 | — (명세 PR) |
| PR1 | `feat/reuse-passed-result-by-default` | 실행 정의 기록(로컬 · 원격, 사건 `definition`) · 순수 `core/reuse.py`(`definition_hash` · `reuse_verdict` 8단계 · `reuse_exclusion` · `REUSE_MAX_AGE_HOURS` · `reused_from`) · `manifest_tree_hash` · 프리셋 키 `reuse` · `reuse_warnings` · `source_verified` 쓰기(tree · git_ref) · 후보 질의 · 재사용 잡 트랜잭션(열린 홀드 확인) · tree(`missing` 이 빌 때만) · git_ref 판정(재사용 잡에 sha) · 잡 JSON `reused_from` · `rcm run --no-reuse` · `rcm run` · `rcm wait` 재사용 줄 · `rcm logs` · `rcm jobs` · `top` 표시 · 알림 env · 표본 · 실패 창 제외 · 문서(설정 · 명령 EN/KO) | PR0 머지 · §6 4번 | 1 | PR2 | `src/remote_ci_monitor/core/reuse.py`(새), `src/remote_ci_monitor/core/manifest.py`, `src/remote_ci_monitor/worker.py`, `src/remote_ci_monitor/cli.py`, `src/remote_ci_monitor/core/model.py`, `src/remote_ci_monitor/core/outcome.py`, `src/remote_ci_monitor/core/status.py`, `src/remote_ci_monitor/core/notify.py`, `src/remote_ci_monitor/core/render_text.py`, `docs/commands.md`, `docs/commands.ko.md`, `tests/test_reuse_definition_m11.py`(새), `tests/test_reuse_submit_m11.py`(새), `tests/test_e2e_reuse_m11.py`(새), `tests/test_docs_m11.py`(새), `tests/test_status_schema.py`(`RECENT_KEYS`) | `server.py`(`submit` · `_submit_git_ref` · `receive_manifest` · 로그 라우트), `store.py`(사건 상수 둘 · 정의 쓰기/읽기 · 후보 질의 · 재사용 잡 메서드 · `WINDOW_EXCLUDED_CODES`), `remote_workers.py`(`_claim_payload` 한 줄), `config.py`(프리셋 `reuse` · `reuse_warnings`), `client.py`(`submit` 본문 `reuse`), `docs/configuration.md`(`reuse` 절), `PLAN.md`(API 표 · 프리셋 절 · 합류 절 뒤 한 줄), `CHANGELOG.md`, `scripts/mutcheck.py` | 2 | full — 전송 형식(`POST /jobs` · 잡 JSON · 알림 env), 게이트를 통과시키는 종료 코드, claim 과 같은 순간의 쓰기(동시성 · reload) |
| PR2 | `feat/worker-tree-cache-by-default` | 등록 응답 `tree_blobs`(global 범위만) · `GET …/manifest` · `POST …/blobs`(헤더 세션 · 512 한도 · `too_many_blobs`) · 보안 검사, Python 워커 캐시(기본 4 GiB · 디스크 바닥 · 0700/0600 · 7일 · manifest 검증 · 링크 실제 경로 · 512 나누기 · 쓰는 쪽마다 다른 `.part` · 되돌아가기 · 한도), 워커 설정 키 · 템플릿 줄, 넘기기 키(Python `HANDOFF_KEYS` + Rust `KEYS`, 받기만), 공용 벡터, 운영 문서 | PR0 머지 · §6 4번 | 1 | PR1 | `src/remote_ci_monitor/remote_worker.py`, `src/remote_ci_monitor/tree_cache.py`(새), `src/remote_ci_monitor/worker_launch.py`, `examples/worker.toml`, `tests/vectors/worker/tree_cache.json`(새), `tests/test_worker_tree_routes_m11.py`(새), `tests/test_tree_cache_m11.py`(새), `tests/test_e2e_tree_cache_m11.py`(새) | `server.py`(`_WORKER_JOB_RE` server.py:298 와 워커 디스패치), `remote_workers.py`(`_register_answer` · 새 메서드 둘), `config.py`(`WorkerConfig` 한 필드), `client.py`(워커 클라이언트 메서드 둘), `rust/rcmw/src/handoff.rs`(`KEYS` 한 줄 · 받기만), `tests/vectors/worker/handoff_keys.json`, `docs/operating.md`(워커 캐시 절), `docs/configuration.md`(워커 키 한 줄), `PLAN.md`(API 표 두 행), `CHANGELOG.md`, `scripts/mutcheck.py` | 3 | full — 워커 프로토콜 · 보안(해시로 내용을 읽는 라우트) · tar/경로 처리 · `kill -9` |
| PR3 | `feat/web-reused-badge-and-run-again` | `POST /jobs/{id}/run-again`(서버), 웹 최근 완료 · 로그 서랍의 재사용 배지 · 원본 링크 · 「다시 돌리기」 버튼 · 서랍의 「#A 로그 열기」, KO/EN, 사용 문서 문단 | PR1 머지(키 · 코드가 dev 에 있어야 한다) | 2 | PR4 | `tests/web/reuse_m11.test.js`(새), `tests/test_web_browser_reuse_m11.py`(새), `tests/test_run_again_m11.py`(새) | `server.py`(`/run-again` 라우트 · 앱 메서드), `web/app.js`(최근 완료 · 서랍 · 새 순수 함수 `reusedFromHtml` · `runAgainButtonHtml`), `web/i18n.js`, `web/style.css`, `docs/wireframes/web-queue.html`(배지 · 버튼 한 줄), `docs/usage.md` · `docs/usage.ko.md`(재사용 문단), `PLAN.md`(API 표 한 행), `CHANGELOG.md`, `scripts/mutcheck.py` | 4 | full — 웹 화면 · 새 쓰기 라우트(인증) |
| PR4 | `feat/rust-worker-tree-cache` | rcmw 캐시(같은 자리 · 같은 규칙 · 같은 바닥 · 같은 권한 · 같은 manifest 검증 · 링크 실제 경로 확인), 공용 벡터 통과 | PR2 머지 | 2 | PR3 | `rust/rcmw/src/tree.rs`, `rust/rcmw/src/tree_cache.rs`(새), `rust/rcmw/src/client.rs`, `tests/test_e2e_tree_cache_rust_m11.py`(새) | `rust/rcmw/src/lib.rs`(모듈 한 줄), `CHANGELOG.md`, `scripts/mutcheck.py` | 5 | full — 워커 프로토콜 소비 · tar/경로 처리 · `kill -9` |
| 릴리스 | — | 메인 세션 → dev → main(§8) → 태그. 운영 반영은 오너(+ H2) | PR1~PR4 머지 | — | — | — | — | 6 | — |

물결 1 은 PR1 과 PR2, 물결 2 는 PR3 과 PR4 다.

머지 순서 칸이 정본이고 §6 의 9번이 그 칸을 따른다. 같은 물결의 두 PR 은 겹치는 함수가 없어서 거꾸로 머지돼도 깨지지 않는다. 그때도 나중 쪽이 `git merge origin/dev` 로 dev 를 받고 자기 시험을 다시 돈다.

`CHANGELOG.md` 와 `scripts/mutcheck.py` 는 여러 PR 이 더하기만 하는 파일이다(registry · add-only). 부딪치면 나중 PR 이 `git merge origin/dev` 로 dev 를 받아 양쪽을 모두 남긴다. `docs/m5z-workplan.md` §5 의 규칙을 그대로 따른다.

아래 표는 여러 PR 이 함께 고치는 다른 파일이다.

| 파일 | PR1 | PR2 | PR3 | 규칙 |
|---|---|---|---|---|
| `server.py` | `submit`(server.py:4201) · `_submit_git_ref`(:4914) · `receive_manifest`(:4702) · 로그 라우트(:5440-5441) | `_WORKER_JOB_RE`(:298) · 워커 디스패치(:6644-6720) | `/jobs/{id}/…` 디스패치에 `/run-again` 한 갈래(:6381 옆) · 앱 메서드 `run_again` | 함수가 다르다. PR2 가 PR1 뒤에 머지되며 dev 를 받는다. PR3 은 PR1 뒤 |
| `store.py` | 사건 상수 둘(:132-138 옆) · 정의 쓰기/읽기 · 후보 질의 · 재사용 잡 메서드(홀드 확인 포함) · `WINDOW_EXCLUDED_CODES`(:86) | — | — | — |
| `remote_workers.py` | `_claim_payload`(:933) 한 줄 | `_register_answer`(:893) · 새 메서드 | — | 함수가 다르다 |
| `config.py` | 프리셋 `reuse` 파싱(`_PRESET_KEYS` :680) · `reuse_warnings`(:1194 옆) | `WorkerConfig`(:525) 한 필드 | — | 구역이 다르다 |
| `client.py` | `submit` 본문 `reuse` | 워커 클라이언트 `manifest` · `blobs` 받기 | — | 구역이 다르다 |
| `docs/configuration.md` | 프리셋 `reuse` 절 | 워커 키 한 줄 | — | 절이 다르다 |
| `PLAN.md` | API 표 · 프리셋 · 합류 | API 표 두 행 | API 표 한 행 | 줄이 다르다 |

아래 표는 다른 묶음과 겹치는 파일이다(F45 · F56). 이 문서의 다른 절은 이 표를 「다른 묶음」 표라고 부른다.

| 파일 | 다른 묶음 | M11 PR | 규칙 |
|---|---|---|---|
| `store.py` · `remote_workers.py` | M5z PR1 owns(docs/m5z-workplan.md:521, 「claim 막기」) | PR1 · PR2 | M5z 명세가 먼저 머지돼 그 PR1 이 먼저 시작한다. M11 PR 은 M5z PR1 의 머지를 기다리지 않는다(만지는 함수가 다르다 — M11 은 `Store.claim`(store.py:3452, 트랜잭션 3496-3600)을 고치지 않는다). 어느 쪽이 먼저 머지되든 나중 쪽이 `git merge origin/dev` 로 받고 자기 시험을 다시 돈다 |
| `cli.py` · `docs/configuration.md` | M5z PR1 owns | PR1 · PR2 | 같은 규칙. `docs/configuration.md` 는 서로 다른 절(M5z: `pools_without_workers`, M11: `reuse` · 워커 키) |
| `docs/operating.md` | M5z PR1 owns | PR2 | 같은 규칙. 서로 다른 절(M5z: 기기 삭제, M11: 워커 캐시) |
| `docs/wireframes/web-queue.html` | M5z PR2 owns(docs/m5z-workplan.md:522) | PR3 | 같은 규칙. M11 은 최근 완료 행의 배지 · 버튼 한 줄만 |
| `web/app.js` · `web/i18n.js` · `web/style.css` | M5z PR2(큐 부분 `renderQueue`) · PR3(근처 기기 부분) shared — docs/m5z-workplan.md:522-523 · 547 | PR3 | 구역이 다르다(M11: `renderRecent` web/app.js:5354 · `openDrawer` :5786 · 새 순수 함수). 나중 PR 이 dev 를 받는다 |
| `docs/usage.md` · `docs/usage.ko.md` | M5z PR3 owns(docs/m5z-workplan.md:523) | PR3 | 같은 규칙. 서로 다른 문단 |
| 워커별 큐 화면 · 「내 작업」 | M12(명세가 dev 에 없음) | PR3 | M11 PR3 이 그리는 곳은 최근 완료 행과 로그 서랍뿐이다. M12 의 화면이 끝난 잡을 그리면 PR3 의 `reusedFromHtml` · `runAgainButtonHtml` 을 부르고 라우트는 PR3 것을 쓴다(새로 그리지 않는다). M12 가 먼저 머지되면 PR3 이 그 화면에도 붙인다 — 메인 세션이 §6 4번에서 본다 |
| claim · 큐 · `_claim_payload` · `Worker.execute` | M7(명세가 dev 에 없음 — 파일 목록 모름) | PR1 | §6 4번: PR1 · PR2 를 시작하기 전에 메인 세션이 origin/dev 에 M7 · M12 명세가 머지됐는지 보고, 있으면 그 §5 와 이 표를 견줘 순서를 PR 본문에 적는다. 없으면 기본 규칙(나중 머지가 dev 를 받는다) |

## 6. 진행 체크리스트

의존 칸의 번호는 먼저 끝나야 하는 할 일의 번호다.

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 3판 · `tools/scenario_trace.py docs/m11-workplan.md` | PR0 | — | [ ] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 | PR0 | 0 | [ ] |
| 2 | 오너 답(2026-12-03)을 §11 에 「확정」으로 — 남은 ⛔ 없음. 새 ⛔ 가 생기면 결정 페이지 | PR0 | 1 | [ ] |
| 3 | 마지막 라운드 · 머지 | PR0 | 2 | [ ] |
| 4 | 다른 묶음과의 순서 확인 — origin/dev 의 M5z PR1 · M7 · M12 명세 상태를 보고 §5 「다른 묶음」 표대로 순서를 PR 본문에 적는다 | PR1 · PR2 | 3 | [ ] |
| 5 | PR1 시험 먼저(SH1~SH23 가운데 PR1 행 · SH31~SH41 · SH59~SH63 · SH70~SH72) · 구현 · 변이 · 문서 · CHANGELOG. 기존 시험 가운데 프로브를 둔 서버에서 같은 것을 두 번 내고 두 번 돌기를 기대하는 것은 `--no-reuse` · `reuse = false` 로 고친다(기본 켜짐) | PR1 | 3 · 4 | [ ] |
| 6 | PR1 live lane SH53 · SH54 | PR1 | 5 | [ ] |
| 7 | PR2 시험 먼저(SH24~SH27 · SH44~SH52 · SH64~SH69 · SH77~SH79) · 구현 · 변이 · 운영 문서 · CHANGELOG. 기존 원격 워커 시험 가운데 `GET …/tree` 를 세는 것은 캐시가 기본 켜짐인 것을 반영한다 | PR2 | 3 · 4 | [ ] |
| 8 | PR2 live lane SH55 | PR2 | 7 | [ ] |
| 9 | PR1 → PR2 머지(§5 머지 순서 2 · 3, 나중 것이 dev 를 받는다). 각 PR 은 다 된 뒤 한 번 push | PR1 · PR2 | 6 · 8 | [ ] |
| 10 | PR3 시험 먼저(SH42 · SH43 · SH73~SH76) · 구현 · 변이 · CHANGELOG · 머지 | PR3 | 9 | [ ] |
| 11 | PR4 시험 먼저(SH56 · SH57) · 구현 · 변이 · live lane SH58 · 머지 | PR4 | 9 | [ ] |
| 12 | 릴리스 여부(메인 세션) · dev→main 개인정보 점검(§8) · 태그 | 릴리스 | 10 · 11 | [ ] |
| 13 | 운영 반영(오너, 큐가 빌 때). 반영 전에 메인 세션이 ① 운영 `[[probes]]` 수를 읽기 전용으로 본다(M3 — 0 이면 운영에서 재사용이 일어나지 않음을 보고) ② 운영 `rcm-ci` 프리셋에 `reuse = false` 한 줄을 넣을 줄을 만들고 오너가 `!` 로 넣는다(H2). 빠뜨려도 감시가 결과를 올린다(F47) | — | 12 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 시나리오 작성자가 쓴 표(`P1-1-scenarios.md`, SH1~SH30, `f147530a` 에서 씀)를 바탕으로 만들었다. 설계에 맞춰 SH10 · SH11 · SH20 · SH24 · SH25 · SH27 의 내용을 바꾸거나 나눴고 SH28~SH30 은 뺐다(§12). SH31 부터는 이 명세가 더한 행이다. 1라운드 뒤에 SH3 · SH10 · SH52 · SH57 을 고쳤고 SH59~SH69 를 더했다(§12.1). 3판은 SH1 · SH10 · SH11 · SH13 · SH14 · SH24 · SH50 · SH53 · SH54 · SH56 의 전제를 기본 켜짐에 맞게 고쳤고 SH70~SH79 를 더했다. 그 밖에 SH17 · SH33 · SH42 · SH43 · SH45 · SH49 · SH57 · SH59 · SH63 · SH65 도 3판의 설계에 맞게 문구를 고쳤다. PR 칸은 넷으로 합친 분할에 맞췄다(§12.2).

워커의 이름은 `build-01` · `build-02`, 요청자의 이름은 `alice@laptop` · `bob@desk`, 풀의 이름은 `linux` 다. A 는 원본 잡이고 B 는 새 제출이다. 「프로브 하나」는 서버에 `[[probes]]` 가 하나 있다는 뜻이고 그 프로브의 이름은 `tool` 이다.

<!-- scenario-prefix: SH -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| SH1 | 재사용에 관한 설정을 하나도 적지 않은 프리셋(서버에 프로브 하나)이 같은 입력 · 같은 트리로 #A `succeeded` 이고 7일 안이다. 다른 세션(`bob@desk`)이 같은 것을 `rcm run` 한다 | 종료 0 이고 새 잡 #B 의 `transitions[]` 는 `uploading → succeeded` 뿐이다(`running` 없음, `worker` null) | 통합 | PR1 |
| SH2 | 클라이언트가 #A 의 `tree_hash` 를 주장하고 manifest 는 다른 내용을 보낸다 | #B 는 재사용되지 않고 `queued` 가 되며 응답에 `reused_from` 이 없다 | 통합(서버 라우트) | PR1 |
| SH3 | 같은 작업 트리(실행 파일 하나 · 보통 파일 하나 · 심볼릭 링크 하나 포함)의 manifest 와 클라이언트 `tree_hash`, 그리고 한 바이트 · 실행 비트 · 파일 이름 · 링크 대상 중 하나만 바꾼 트리 | 같은 트리는 `manifest_tree_hash` 가 클라이언트 값과 같고, 바꾼 넷은 모두 다르다 | 단위 | PR1 |
| SH4 | #A 와 입력 하나만 다르다(`-f scope=fast`) | 재사용되지 않고 새 잡이 `running` 을 거친다 | 통합 | PR1 |
| SH5 | #A 뒤 reload 로 `argv` · `env` · `env_passthrough` · `requires` · `timeout_seconds` · `repo` 중 하나가 바뀐다 / `description` 만 바뀐다 | 앞의 여섯은 새 잡이 돌고, `description` 만 바뀐 경우는 재사용된다 | 통합(reload) | PR1 |
| SH6 | #A 를 낸 머신의 지금 지문이 #A 의 지문과 다르다 / 그 머신의 보고가 없다 / #A 의 지문이 null 이다 | 셋 다 새 잡이 돈다 | 통합 | PR1 |
| SH7 | 같은 키의 실제 실행이 `failed` · `timed_out` · `exhausted` · `cancelled` · `lost` · `expired` 뿐이다 | 새 잡이 돌고 종료 코드는 새 잡의 결과다(앞 실패를 되풀이하지 않는다) | 통합 | PR1 |
| SH8 | #A `succeeded` 뒤에 같은 키의 더 새 `cancelled` 와 `lost` 잡이 있다 | #A 가 재사용된다(`reused_from.job_id` = A) | 통합 | PR1 |
| SH9 | #A 뒤 `--no-reuse` 로 돈 같은 키의 #C 가 `failed` 로 끝났다 | 다음 보통 제출은 재사용되지 않고 새 잡이 돈다 | 통합 | PR1 |
| SH10 | 같은 것을 두 번 낼 프리셋이 각각 `irreversible` · `local_only` · `keep = true` · 성공 때 산출물(`artifacts_on = "always"`) · 다른 프리셋의 `checks` 대상 · 릴리스 역할이고, 그 가운데 하나는 `reuse = true` 를 적었다 | 서버 시작과 reload 가 성공하고, 일곱 경우 모두 둘째 제출이 `running` 을 거치며, `reuse = true` 를 적은 프리셋에만 그 프리셋 이름과 빠진 이유를 말하는 경고가 한 줄 나온다 | 통합(설정 · 제출) | PR1 |
| SH11 | `reuse = false` 인 프리셋이 #A `succeeded` 뒤 같은 것을 다시 받는다 | 오늘처럼 새 잡이 `running` 을 거치고 경고는 없다 | 통합 | PR1 |
| SH12 | #A 가 재사용 가능한데 `rcm run --no-reuse` 로 낸다 | 새 잡이 돌고 그 결과가 종료 코드이며 #A 는 바뀌지 않는다 | CLI e2e | PR1 |
| SH13 | 유효 기간 1시간을 주입하고 서버 시계로 #A 의 `finished_at` 이 3599초 전 / 3601초 전이다. 워커 시계는 1시간 틀렸다 | 3599초는 REUSE, 3601초는 RUN `too_old` 이고 워커 시계는 판정에 안 들어간다 | 단위(주입 시계) | PR1 |
| SH14 | 기본 유효 기간에서 #A 실행 뒤 6일에 #B 가 #A 를 재사용했고, #A 뒤 8일에 같은 키를 또 낸다 | 새 잡이 돈다 — #B 는 후보가 아니고 유효 기간은 #A 의 `finished_at` 부터다 | 통합 | PR1 |
| SH15 | 이 판 이전에 끝난 `succeeded` 잡(`definition` 사건 없음)만 있는 DB 에서 같은 것을 낸다 | 새 잡이 돌고 DB 의 `user_version` 은 27, `/api/status` 의 `schema_version` 은 1 이다 | 통합(옛 DB 사본) | PR1 |
| SH16 | `alice@laptop` 의 #A 가 `build-01` 에서 10:00 에 끝났고 `bob@desk` 가 재사용한다 | `rcm run` stderr 한 줄, `--no-wait` JSON, `GET /jobs/B` 셋 모두에 `reused_from` = {job_id A, requester `alice@laptop`, ran_on `build-01`, finished_at}이고 #A 행을 지운 뒤에도 `GET /jobs/B` 의 값은 같다 | CLI · API | PR1 |
| SH17 | `[[notify]]` 훅(환경을 파일로 쓰는 가짜)이 있고 재사용 잡 #B 가 끝난다 | 1초(`POLL_SECONDS`) 안에 훅이 정확히 한 번 불리고 env 는 `RCM_JOB_ID=B` · `RCM_STATE=succeeded` · `RCM_REUSED_FROM=A` · `RCM_SUMMARY` 가 `passed in job #A — not run again` 이다 | 통합 + 가짜 훅 | PR1 |
| SH18 | 재사용 잡을 `rcm run --no-wait` 로 만들고 나중에 `rcm wait --job B` 한다 | 첫 조회에서 종료 0 이고 `--json` 의 `state` 는 `succeeded` 다 | CLI e2e | PR1 |
| SH19 | `reuse` 키를 모르는 옛 클라이언트 요청 모양(본문에 `reuse` 없음, manifest 응답의 새 키를 읽지 않음)이 재사용 가능한 트리를 낸다 | `upload failed` 없이 종료 0 으로 끝난다 | 통합(옛 요청 재생) | PR1 |
| SH20 | 재사용 가능한 프리셋에 `rcm run --keep` 로 낸다 | 재사용하지 않고 새 잡이 돈다 | 통합 | PR1 |
| SH21 | 두 세션이 같은 키를 동시에 낸다 — 통과 이력이 없을 때 / 있을 때 | 없으면 잡 하나에 둘째가 `joined: true`(오늘 그대로), 있으면 `running` 을 거친 잡이 0 개이고 두 제출 모두 종료 0 이다 | 통합(스레드 둘, 순서 주입) | PR1 |
| SH22 | 재사용 잡 50개가 쌓인 뒤 그 프리셋의 추정을 본다 | `/api/status` 의 `estimate.expected_seconds` 와 `sample_count` 가 재사용 전과 같다 | 단위 · 통합 | PR1 |
| SH23 | 재사용 잡에 `rcm jobs` · `rcm top` · `rcm logs B` · `rcm cancel B` · `rcm bump B` · `rcm keep B` · `rcm artifacts B` · `/api/status` 최근 완료를 부른다 | 500 · traceback 이 없고, `rcm logs B` 는 `#A` 를 말하며 cancel · bump · keep 은 오늘의 끝난 잡 답과 같다 | CLI · API | PR1 |
| SH24 | 기본 설정(`tree_cache_max_bytes` 를 적지 않음)의 Python 워커가 같은 트리의 두 번째 잡 / 파일 하나만 바뀐 트리의 잡을 집는다 | 서버가 그 잡에 보낸 본문 바이트가 둘째는 manifest 크기 + 1 KiB 이하, 바뀐 쪽은 manifest + 바뀐 파일 크기 + 1 KiB 이하이고, 워크스페이스 모든 파일의 sha256 이 manifest 와 같다 | e2e 두 프로세스 | PR2 |
| SH25 | 캐시의 blob 하나를 비트 하나 바꿔 두고 그 blob 을 쓰는 잡이 온다 | 워크스페이스의 그 파일 sha256 이 manifest 와 같고(다시 받음) 잡은 `succeeded` 다 | 단위 + e2e | PR2 |
| SH26 | 워커가 자기 잡 manifest 에 없는 해시를 `POST …/blobs` 로 묻는다(서버에 있는 해시 / 없는 해시), 그리고 남의 세션 · 남의 잡 번호로 묻는다 | 앞의 둘은 같은 400 `blob_not_in_manifest`, 뒤의 둘은 403 이고 어느 쪽도 본문에 blob 바이트가 없다 | 통합(라우트) | PR2 |
| SH27 | 새 서버에 오늘의 워커(`tree_blobs` 를 모름)가 붙어 tree 잡을 돈다 | `GET /worker/jobs/{id}/tree` 로 오늘과 같은 tar 를 받아 `succeeded` 다 | e2e | PR2 |
| SH31 | 로컬 레인이 잡을 claim 한 뒤 `execute` 가 프리셋을 읽기 전에 reload 가 `argv` 를 바꾼다 | 그 잡의 `definition` 사건 값은 실제로 띄운 `argv` 의 정의 해시다 | 단위(주입 reload) | PR1 |
| SH32 | 같은 원격 잡의 claim 응답이 두 번 만들어지고 그 사이 reload 가 `argv` 를 바꾼다 | 그 잡의 정의 읽기는 None(충돌)이고 `reuse_verdict` 는 RUN `definition_changed` 다 | 단위 | PR1 |
| SH33 | `definition_hash` 에 `description` · `expected_seconds` · `concurrency_group` · `reuse` 만 다른 프리셋 / `argv` · `env` · `env_passthrough` · `requires` · `timeout_seconds` · `repo` · repo url 중 하나만 다른 프리셋 | 앞은 같은 해시, 뒤의 일곱은 모두 다른 해시다 | 단위 | PR1 |
| SH34 | `snapshot_cache_scope = "token"` 서버에서 `bob@desk` 가 `alice@laptop` 의 통과 #A 와 같은 것을 낸다 | 새 잡이 돈다(같은 요청자의 통과만 쓴다) | 통합 | PR1 |
| SH35 | 재사용 가능한데 `--machine build-01` · `--at` 예약 · 릴리스 라우트 · `--no-join` 으로 낸다 | 넷 다 재사용하지 않는다(새 잡 또는 예약 잡이 선다) | 통합 | PR1 |
| SH36 | `supersede = "all"` 프리셋에서 같은 브랜치의 대기 잡 #W 가 있고 새 제출이 재사용된다 | #W 는 `queued` 그대로다 | 통합 | PR1 |
| SH37 | git_ref 프리셋이 같은 sha 로 #A `succeeded` 이고 다른 ref 이름(같은 커밋)으로 다시 낸다 | `POST /jobs` 응답이 `state: "succeeded"` 와 `reused_from.job_id` = A 이고 종료 0 이다 | 통합(로컬 bare 레포) | PR1 |
| SH38 | 재사용 가능한 트리를 `rcm run --no-cache`(tar 업로드)로 낸다 | 재사용하지 않고 새 잡이 돈다 | CLI e2e | PR1 |
| SH39 | 서버를 다시 띄운 직후, #A 를 낸 워커가 아직 능력 보고를 다시 하지 않았을 때 같은 것을 낸다 | 새 잡이 돈다(지문을 모르면 맞추지 않는다) | 통합(재시작) | PR1 |
| SH40 | #A 와 같은 풀 `default` 의 통과만 있고 `--pool linux` 로 낸다 | 새 잡이 돈다 | 통합 | PR1 |
| SH41 | 같은 키에 `failed` 잡 3개(이름 `t1`)가 있고 재사용 잡 20개가 그 뒤에 쌓인 다음 또 `failed` 잡이 `t1` 을 지목한다 | 그 잡의 `failures[]` 의 `window` 에 재사용 잡이 세지 않는다(`verdict` 가 재사용 전과 같다) | 통합 | PR1 |
| SH42 | 웹 최근 완료에 재사용 잡 #B(원본 #A)가 있다 — 한국어 · 영어, 390px | 그 행에 「재사용 · #A」(EN `reused · #A`) 배지와 「다시 돌리기」(EN `Run again`) 버튼이 보이고 배지는 #A 로 가는 링크다 | 브라우저(CDP) | PR3 |
| SH43 | 웹 순수 함수에 `summary_code` 가 `reused_result` 가 아닌 끝난 잡(`superseded` · `failed` 포함)을 넣는다 | 배지 HTML 과 「다시 돌리기」 버튼 HTML 이 빈 문자열이다 | 웹 단위 | PR3 |
| SH44 | tar 로 올린 잡(manifest 없음)에 워커가 `GET …/manifest` 를 부른다 | 404 `no_manifest` 이고 같은 잡의 `GET …/tree` 는 200 이다 | 통합(라우트) | PR2 |
| SH45 | 워커가 `snapshot_cache_scope = "global"` 서버에 등록한다 | 응답에 `tree_blobs: true` 와 `worker_protocol: 2` 가 있다 | 통합 | PR2 |
| SH46 | 서버 blob 파일이 사라진 해시를 `POST …/blobs` 로 묻는다 | 409 `blob_missing` 이고 서버 로그에 그 잡 번호가 남는다 | 통합(라우트) | PR2 |
| SH47 | 캐시 합계가 한도를 넘게 되는 잡이 끝난다 | 캐시 합계가 한도의 90% 이하가 되고 지워진 것은 mtime 이 가장 오래된 것부터다 | 단위 | PR2 |
| SH48 | 캐시에 쓰다 `OSError(ENOSPC)` 가 난다(주입) | 워커가 `GET …/tree` 전체로 되돌아가 잡이 `succeeded` 이고 워크스페이스가 manifest 와 같다 | 단위 + e2e | PR2 |
| SH49 | 기본 설정의 새 Python 워커가 `tree_blobs` 를 말하지 않는 서버(옛 판 대역)에 붙는다 | `GET …/tree` 로 받아 `succeeded` 이고 `…/manifest` 요청이 0 번이다 | e2e(대역 서버) | PR2 |
| SH50 | `tree_cache_max_bytes = 0` 을 적은 워커가 tree 잡을 돈다 | `tree-cache/` 폴더가 생기지 않고 `…/manifest` 요청이 0 번이며 잡은 `succeeded` 다 | 단위 | PR2 |
| SH51 | `POST …/blobs` 응답의 멤버 하나가 이름(sha256)과 내용이 다르다(대역 서버) | 그 blob 은 캐시에 남지 않고 워커는 전체 tar 로 되돌아가 `succeeded` 다 | 단위(대역) | PR2 |
| SH52 | `tree_cache_max_bytes` 가 든 넘기기 문서로 `rcmw run` 을 띄운다 | 종료 2(모르는 키)가 아니고 워커가 등록하며, `key_set_problems()` 가 빈 목록이다 | 통합(cargo 있을 때) | PR2 |
| SH53 | 실패하는 가짜 프리셋(`sh -c 'exit 1'`, 설정 없음, 서버 프로브 하나)으로 #A 가 `failed` 인 뒤 같은 것을 다시 낸다 | 새 잡이 돌고 `rcm run` 종료 1 이다 | live lane · a job's exit code (live) | PR1 |
| SH54 | 성공하는 가짜 프리셋(설정 없음, 서버 프로브 하나)으로 #A 뒤 같은 트리를 `rcm run --no-wait` 로 내고 `rcm wait --job B` 한다 | `rcm wait` 종료 0, `state` `succeeded`, `reused_from.job_id` = A, stderr 에 재사용 줄 하나 | live lane · `--no-wait`, then `rcm wait` (live) | PR1 |
| SH55 | Python 워커가 blob 을 받는 도중 `kill -9` 하고 다시 띄워 같은 트리의 잡을 돈다 | 잡이 `succeeded` 이고 워크스페이스 모든 파일의 sha256 이 manifest 와 같다 | live lane · kill -9 the worker (live) | PR2 |
| SH56 | 기본 설정의 Rust 워커가 SH24 와 같은 두 잡을 집는다 | SH24 와 같은 바이트 상한을 지키고 워크스페이스 sha256 이 manifest 와 같다 | e2e(cargo) | PR4 |
| SH57 | Python 워커가 채운 `tree-cache/` 를 그대로 두고 같은 `data_dir` 의 워커를 Rust 로 바꿔 같은 트리를 돈다(공용 벡터 포함 — 잘못된 manifest · 쓸 한도 · 7일 경우 포함) | Rust 가 그 캐시를 써서 둘째 잡의 바이트가 manifest + 1 KiB 이하이고 벡터의 모든 경우가 Python 과 같은 판정이다(잘못된 manifest 는 모두 「되돌아가기」) | 단위(벡터) + e2e | PR4 |
| SH58 | Rust 워커가 blob 을 받는 도중 `kill -9` 하고 다시 띄워 같은 트리의 잡을 돈다 | 잡이 `succeeded` 이고 워크스페이스 모든 파일의 sha256 이 manifest 와 같다 | live lane · kill -9 the worker (live) | PR4 |
| SH59 | 재사용될 프리셋에서 #A(진짜 트리 H)가 `succeeded` 다. 그 뒤 #B 가 H 를 주장하고 다른 내용의 manifest 를 보내 돌고 `succeeded` 로 끝난다 / 또는 #B 가 H 를 `--no-cache`(tar)로 내 `succeeded` 로 끝난다. 그다음 정직한 클라이언트가 진짜 H 를 낸다 | 두 경우 모두 마지막 제출은 재사용되지 않고 새 잡이 `running` 을 거치며 응답에 `reused_from` 이 없다. #B 에는 `source_verified` 사건이 없다 | 통합(서버 라우트) | PR1 |
| SH60 | `reuse_verdict` 에 상태가 `failed` · `timed_out` · `exhausted` 인 후보를 넣는다(확인 사건 · 정의 · 나이 · 지문은 모두 맞음) | 셋 다 RUN `last_verdict_not_passed` 다 | 단위 | PR1 |
| SH61 | `reuse_verdict` 에 `succeeded` 후보를 넣되 `source_verified` 가 없다 / 얼린 `irreversible` 이 1 이다(나머지는 모두 맞음) | 앞은 RUN `source_unverified`, 뒤는 RUN `candidate_irreversible` 이다 | 단위 | PR1 |
| SH62 | #A 가 재사용 가능하지만 서버 blob 캐시에서 #A 의 blob 하나가 지워졌다. 새 클라이언트와 옛 클라이언트 요청 모양이 같은 트리를 낸다 | manifest 응답의 `missing` 이 비지 않고 `reused_from` 이 없다. 두 클라이언트 모두 blob 을 올리고 새 잡이 `running` 을 거치며 종료 코드는 그 잡의 결과다(`upload failed` 없음) | 통합(옛 요청 재생) | PR1 |
| SH63 | 재사용될 프리셋(`concurrency_group = "store"`)의 그룹에 다른 잡이 만든 열린 홀드가 있고 같은 것을 낸다 | 재사용하지 않고 새 잡이 `queued` 로 홀드 뒤에서 기다린다(응답에 `reused_from` 없음). 홀드를 풀면 그 잡이 돈다 | 통합 | PR1 |
| SH64 | 워커가 자기 잡 manifest 안의 해시 512개 / 513개를 `POST …/blobs` 로 묻는다, 그리고 64 KiB 를 넘는 본문을 보낸다 | 512개는 200, 513개는 400 `too_many_blobs`, 64 KiB 초과는 413 이고 400 · 413 의 본문에는 blob 바이트가 없다 | 통합(라우트) | PR2 |
| SH65 | 기본 설정의 Python 워커(빈 캐시)가 서로 다른 내용의 파일 1,500개인 트리의 잡을 집는다 | `POST …/blobs` 가 3번 이상이고 각 요청의 해시가 512개 이하이며, 잡이 `succeeded` 이고 워크스페이스 모든 파일의 sha256 이 manifest 와 같다 | e2e 두 프로세스 | PR2 |
| SH66 | 대역 서버가 잘못된 manifest 를 준다 — `..` 조각 · 절대 경로 · 링크 사슬(`d/l -> ..` 와 `e -> d/l/..`) · 중복 경로 · `.git/` | 다섯 모두 캐시 길을 버리고 `GET …/tree` 로 되돌아가며, 워크스페이스 밖에 만들어진 파일 · 링크가 0 개이고 `tree-cache/` 에 그 manifest 의 blob 이 쓰이지 않는다. 벡터 `tree_cache.json` 의 같은 경우가 「되돌아가기」다 | 단위(대역) + 벡터 | PR2 |
| SH67 | 캐시를 켠 워커의 레인 둘이 같은 blob 을 쓰는 두 잡을 동시에 받는다(순서 주입: 둘 다 「캐시에 없음」을 본 뒤 쓰기) / 한 레인이 캐시를 열기 직전에 다른 레인의 지우기가 그 blob 을 지운다(`ENOENT` 주입) | 앞은 두 잡 모두 `succeeded` 이고 두 워크스페이스의 sha256 이 manifest 와 같으며 `tree-cache/` 에 그 blob 파일이 하나, `.part` 가 0 개다. 뒤는 그 레인이 `GET …/tree` 로 되돌아가 `succeeded` 다 | 단위(스레드 둘, 순서 주입) | PR2 |
| SH68 | 캐시에서 워크스페이스로 복사하다 `OSError(ENOSPC)` 가 난다(주입) — 되돌아간 `GET …/tree` 는 성공 / 그것도 같은 오류로 실패 | 앞은 `GET …/tree` 가 정확히 1번이고 잡이 `succeeded` 다. 뒤는 잡의 `summary_code` 가 캐시를 끈 워커에 같은 주입을 했을 때와 같다(`snapshot_rejected`) | 단위(주입) | PR2 |
| SH69 | 워커가 시작할 때 `tree-cache/` 에 mtime 2시간 전 `.part` 와 10초 전 `.part` 가 있다 | 2시간 전 것은 지워지고 10초 전 것은 남는다 | 단위 | PR2 |
| SH70 | 서버에 `[[probes]]` 가 없다 / 프로브는 있지만 `retention_days_success = 0` 이다. 설정 없는 프리셋의 #A `succeeded` 뒤 같은 것을 다시 낸다 | 두 서버 모두 시작 · reload 가 성공하고 경고가 없으며, 둘째 제출이 `running` 을 거친다(재사용하지 않음) | 통합 | PR1 |
| SH71 | git_ref 프리셋의 #A `succeeded` 뒤 같은 sha 가 재사용되고, `[[notify]]` 에 rcm-ci-connect 의 상태 훅(`templates/rcm_ci_status.py`, 가짜 GitHub API)이 걸려 있다 | 훅이 받은 env 의 `RCM_SOURCE_MODE` 는 `git_ref`, `RCM_SOURCE_SHA` 는 그 sha 이고, 가짜 GitHub 이 그 sha 에 `success` 상태 하나를 받는다 | 통합(실제 알림 env → 실제 훅) | PR1 |
| SH72 | 재사용 잡 #B 를 `rcm wait --job B`(글 모드)로 기다린다 / `rcm wait --job B --json` | 글 모드는 stderr 에 `reused job #A` 로 시작하는 줄이 정확히 하나이고 종료 0 이다. `--json` 은 그 줄 없이 `reused_from.job_id` = A 다 | CLI e2e | PR1 |
| SH73 | 재사용 잡 #B(tree, 서버 blob 이 다 있음)와 재사용 잡 #D(git_ref, sha S)에 `bob@desk` 토큰으로 `POST /jobs/{id}/run-again` 한다 | 둘 다 200 이고 새 잡 #C · #E 가 `running` 을 거쳐 끝나며 `reused_from` 이 null, 요청자는 `bob@desk` 다. #E 의 sha 는 S 다. #B · #D 는 바뀌지 않는다 | 통합(서버 라우트) | PR3 |
| SH74 | `run-again` 을 ① #B 의 blob 하나가 서버에서 지워진 뒤 ② 재사용 잡이 아닌 끝난 잡에 ③ token 범위 서버에서 요청자가 아닌 토큰으로 ④ 토큰 없이 부른다 | ① 409 `source_gone` 이고 잡 행이 늘지 않는다 ② 409 `job_not_reused` ③ 403 ④ 401. 어느 경우도 잡 행이 늘지 않는다 | 통합(서버 라우트) | PR3 |
| SH75 | 웹 최근 완료의 재사용 잡 #B 에서 「다시 돌리기」를 누른다 — 토큰이 있을 때 / 서버가 401 을 줄 때, 390px | 있을 때는 `POST /jobs/B/run-again` 이 한 번 가고 토스트가 새 번호 #C 를 말하며 큐에서 #C 가 강조된다. 401 이면 토큰 다시 넣기 흐름이 뜨고 잡이 늘지 않는다 | 브라우저(CDP) | PR3 |
| SH76 | 웹에서 재사용 잡 #B 의 로그 서랍(`#/jobs/B/log`)을 연다 | 서랍이 「no log」 대신 #A 의 결과를 썼다는 줄과 「#A 로그 열기」를 보이고, 누르면 `#/jobs/A/log` 가 열려 #A 의 로그가 보인다 | 브라우저(CDP) | PR3 |
| SH77 | 기본 설정의 워커가 tree 잡 하나를 끝낸 뒤 / `tree-cache/` 에 mtime 8일 전 blob 과 1일 전 blob 이 있는 채로 시작한다 | 앞은 `tree-cache/` 가 0700 이고 그 안의 blob 파일이 모두 0600 이다. 뒤는 8일 전 blob 이 지워지고 1일 전 blob 은 남는다 | 단위 | PR2 |
| SH78 | 기본 설정의 워커에서 파일 시스템 여유를 주입한다 — ① 여유가 10 GiB + 32 MiB 이고 캐시가 비어 있다 ② 캐시 2 GiB, 여유가 9 GiB ③ 여유 읽기가 `OSError` | ① `GET …/tree` 로 받아 `succeeded` 이고 `…/manifest` 요청 0 번, 캐시 파일 0 개 ② 캐시 길로 `succeeded` 이고 잡 뒤 캐시 합계가 1 GiB 의 90% 이하 ③ `GET …/tree` 로 `succeeded` | 단위(주입) | PR2 |
| SH79 | `snapshot_cache_scope = "token"` 서버에 기본 설정의 Python 워커가 등록하고 tree 잡을 돈다 | 등록 응답의 `tree_blobs` 가 `false` 이고 워커는 `GET …/tree` 로 받아 `succeeded` 이며 `…/manifest` 요청이 0 번, `tree-cache/` 에 blob 이 0 개다 | e2e 두 프로세스 | PR2 |

Excluded (rare): 서버 재시작과 워커 디스크 가득이 같은 순간 · ① · `git log --grep` 「disk full · ENOSPC」 4건은 모두 다른 자리(pairing 키 쓰기 · outbox · rcmw 캐시 쓰기), 이 조합 0건

Excluded (rare): 재사용 판정(트랜잭션 밖)과 쓰기 사이에 같은 키의 다른 잡이 `failed` 로 끝나 「가장 새 판정」이 바뀜 · ② · 결과는 서버가 확인한 같은 내용 · 정의 · 환경의 진짜 통과라 거짓 초록이 아니다 · 보고 0건

Excluded (rare): 워커가 blob 을 받는 사이 janitor 가 그 blob 을 지움 · ③ · 활성 잡 manifest 의 blob 은 지우지 않는다(janitor.py:779-800); 갈라짐 사고(CHANGELOG.md:2155)는 표와 파일 사이의 일이고 SH46 이 그 결과(409 → 되돌아가기)를 덮는다

Excluded (rare): 「다시 돌리기」의 blob 확인과 새 잡 manifest 쓰기 사이에 janitor 가 blob 을 지움 · ④ · 새 잡은 `uploading` 에서 오늘의 업로드 포기 길(`upload_abandon_seconds` config.py:118)로 끝나 최근 완료에 남는다(조용히 사라지지 않음); 창은 한 요청 안의 밀리초 · 보고 0건

Live lane cut (limit): 없음(PR1 둘 · PR2 하나 · PR4 하나).

### 7.2 더할 변이(`scripts/mutcheck.py`)

| 이름 | 바꾸는 것 | 빨개질 행 | PR |
|---|---|---|---|
| `reuse-ignores-newest-failure` | `reuse_verdict` 가 후보의 실패 판정(`failed` · `timed_out` · `exhausted`)을 통과로 본다 | SH60 | PR1 |
| `reuse-verdict-ignores-unverified` | `reuse_verdict` 가 `source_verified` 없음 갈래를 건너뛴다 | SH61 | PR1 |
| `reuse-age-unchecked` | `too_old` 검사를 뺀다 | SH13 | PR1 |
| `reuse-definition-from-claim-table` | 정의를 실제 프리셋이 아니라 claim 때 표에서 쓴다 | SH31 | PR1 |
| `manifest-hash-ignores-mode` | `manifest_tree_hash` 가 실행 비트를 버린다 | SH3 | PR1 |
| `manifest-hash-link-mode` | `manifest_tree_hash` 가 링크를 `120000` 대신 파일 모드로 센다 | SH3 | PR1 |
| `reuse-trusts-claimed-hash` | `receive_manifest` 가 다시 계산한 해시를 견주지 않고 재사용한다 | SH2 | PR1 |
| `source-verified-without-compare` | `receive_manifest` 가 해시가 달라도 `source_verified` 를 쓴다 | SH59 | PR1 |
| `reuse-candidates-only-succeeded` | 후보 질의가 `succeeded` 만 본다(더 새 실패를 못 본다) | SH9 | PR1 |
| `reuse-with-missing-blobs` | `missing` 이 비지 않아도 재사용 판정을 한다 | SH62 | PR1 |
| `reuse-ignores-hold` | 재사용 잡 쓰기가 열린 홀드를 보지 않는다 | SH63 | PR1 |
| `reuse-fingerprint-unchecked` | 지금 지문 비교를 뺀다 | SH6 | PR1 |
| `reuse-candidates-include-reused` | 후보 질의에서 `reused_result` 제외를 뺀다 | SH14 | PR1 |
| `reused-job-counted-as-sample` | 재사용 잡을 `sample = 1` 로 쓴다 | SH22 | PR1 |
| `reused-job-in-failure-window` | `WINDOW_EXCLUDED_CODES` 에서 `reused_result` 를 뺀다 | SH41 | PR1 |
| `reuse-supersedes` | 재사용 뒤 `_supersede_after_queue` 를 부른다 | SH36 | PR1 |
| `reuse-token-scope-ignored` | token 범위에서 요청자 조건을 뺀다 | SH34 | PR1 |
| `reuse-exclusion-misses-irreversible` | `reuse_exclusion` 이 `irreversible` 을 보지 않는다 | SH10 | PR1 |
| `reuse-without-probes` | `reuse_exclusion` 이 프로브 0개 서버를 빼지 않는다 | SH70 | PR1 |
| `reused-git-ref-without-sha` | git_ref 재사용 잡 행의 `source` 에서 `sha` 를 뺀다 | SH71 | PR1 |
| `blobs-route-skips-manifest-check` | `…/blobs` 가 manifest 소속을 보지 않는다 | SH26 | PR2 |
| `blobs-route-no-count-cap` | `…/blobs` 가 512개 한도를 보지 않는다 | SH64 | PR2 |
| `tree-blobs-in-token-scope` | 등록 응답이 token 범위에서도 `tree_blobs: true` 를 준다 | SH79 | PR2 |
| `tree-cache-no-verify-on-write` | 받은 blob 의 sha256 을 보지 않고 넣는다 | SH51 | PR2 |
| `tree-cache-no-verify-on-copy` | 워크스페이스로 복사할 때 sha256 을 보지 않는다 | SH25 | PR2 |
| `tree-cache-evicts-newest` | 지우기 순서를 뒤집는다 | SH47 | PR2 |
| `tree-cache-skips-manifest-check` | 워커가 받은 manifest 를 검증하지 않고 링크 실제 경로도 보지 않는다 | SH66 | PR2 |
| `tree-cache-shared-part-name` | `.part` 이름에서 pid · 스레드를 뺀다 | SH67 | PR2 |
| `tree-cache-copy-enoent-fails` | 캐시 읽기의 `ENOENT` · 워크스페이스 쓰기 OSError 를 되돌아가기 대신 잡 실패로 올린다 | SH67 · SH68 | PR2 |
| `tree-cache-ignores-disk-floor` | 쓸 한도 계산에서 여유 바닥을 뺀다(설정 한도만 쓴다) | SH78 | PR2 |
| `tree-cache-world-readable` | 캐시 폴더 · 파일을 기본 umask 로 만든다 | SH77 | PR2 |
| `tree-cache-keeps-idle-blobs` | 7일 지우기를 뺀다 | SH77 | PR2 |
| `run-again-keeps-reuse` | `run-again` 이 새 제출을 `reuse: false` 없이 만든다 | SH73 | PR3 |
| `run-again-makes-job-without-blobs` | `run-again` 이 blob 확인 전에 잡을 만든다 | SH74 | PR3 |
| `web-run-again-shown-for-plain-jobs` | 웹 순수 함수가 `reused_result` 가 아닌 끝난 잡에도 버튼을 그린다 | SH43 | PR3 |
| `rs-tree-cache-no-verify` | Rust 캐시가 복사할 때 sha256 을 보지 않는다 | SH57 | PR4 |
| `rs-tree-cache-skips-manifest-check` | Rust 캐시가 manifest 를 검증하지 않는다 | SH57 | PR4 |

### 7.3 원칙

- 워커 라우트는 실제 서버와 실제 워커, 곧 두 프로세스로 잠근다(SH24 · SH27 · SH49 · SH56 · SH65 · SH79). 메모리 「Locked key sets hide bugs」를 따른 것이다. 알림은 실제 `notify_env` 가 만든 env 를 실제 상태 훅 템플릿에 넘겨 잠근다(SH71). 키 집합 잠금(`RECENT_KEYS`)은 PR1 이 고친다. 다만 그것만으로 덮었다고 하지 않는다.
- 운영 빌드 머신에서 도는 e2e 는 자기 `data_dir` 과 빈 포트를 쓰고 mDNS 광고를 끈다. `data_dir` 은 지금 시험이 쓰는 `tmp_path` 그대로다. 메모리 「Test server data_dir must not be under /tmp」는 다른 프로젝트의 프리셋에 해당하는 이야기라서 rcm 시험에는 적용하지 않는다. 워커 캐시가 기본으로 켜져 있으므로 e2e 워커의 `tree-cache/` 도 그 `tmp_path` 안에 생긴다. 운영 워커의 `data_dir` 을 쓰는 시험은 없다.

## 8. 개인정보 점검

이 마일스톤은 main 릴리스로 끝난다. 다른 레포에서 가져온 내용은 없다.

- 이 명세와 시험, 문서에는 `build-01` · `build-02` · `alice@laptop` · `bob@desk` · `linux` · `gate` · `store` · `tool` 이라는 이름만 쓴다. `store` 는 SH63 의 그룹 이름이고 `tool` 은 시나리오의 프로브 이름이다. 이미 레포에 있는 `rcm-ci` 는 이 레포 자신의 CI 를 말할 때만 쓴다(F25 · H2).
- dev 에서 main 으로 가는 PR 을 열기 전의 점검은 메인 세션의 절차대로 한다. 레포 밖 패턴 파일, gitleaks, 커밋 이메일을 본다.

## 9. 위험

| # | 위험 | 막는 것 (사람 손이 아닌 장치) |
|---|---|---|
| R1 | 거짓 초록: 내용이 다른데 재사용 | 서버가 manifest 로 해시를 다시 계산하고(결정 632, SH2), 원본 후보도 그 확인(`source_verified`)이 있어야 하며 확인 없는 더 새 판정은 RUN(SH59 · SH61) · tar 업로드는 재사용도 원본도 아님(SH38 · SH59) |
| R2 | 거짓 초록: 정의가 바뀌었는데 재사용 | 실제로 넘긴 프리셋에서 정의를 기록, 충돌이면 후보 아님(결정 635, SH5 · SH31 · SH32) |
| R3 | 거짓 초록: 도구가 바뀌었는데 재사용 | 원본 머신의 지금 지문과 같을 때만, 모르면 돌림(결정 633, SH6 · SH39). 프로브 0개 서버는 재사용하지 않음(SH70) |
| R4 | 부수효과 있는 프리셋이 건너뛰어짐(상태 올리기 · 배포) | 기계가 아는 표식(되돌릴 수 없음 · 로컬 전용 · 보관 · 산출물 · 점검 대상 · 릴리스 역할)은 조용히 뺌(결정 631, SH10). 알림 훅으로 올리는 상태는 재사용 잡에도 올라감(F46, SH71). 감시가 끝난 잡의 결과를 대신 올림(F47). 잡 안에서만 올리는 프리셋은 H1 — 빠뜨려도 상태가 없는 쪽(머지 막힘)이지 거짓 초록이 아니다. 얼린 표식이 1 인 후보는 쓰지 않고(SH61), 그룹에 열린 홀드가 있으면 재사용하지 않는다(결정 648, SH63) |
| R5 | 재사용 잡이 추정 · 실패 판정을 흐림 | `sample = 0` · `started_at NULL` · 실패 창 제외(SH22 · SH41) |
| R6 | 재사용이 존재 오라클이 됨 | token 범위 서버는 같은 요청자만(SH34) · blobs 라우트는 manifest 안만, 같은 답(SH26 · SH64) · 「다시 돌리기」도 token 범위의 tree 잡은 요청자만(SH74) |
| R7 | 합류는 여전히 주장한 해시를 믿는다 | 바꾸지 않는다 — 합류는 실제로 돌 잡에 붙는다(§2.2). 기록만. 재사용은 이 약점을 물려받지 않는다(R1) |
| R8 | 워커 캐시가 깨져 틀린 워크스페이스로 돈다(거짓 초록 · 거짓 빨강) | 쓸 때 · 복사할 때 sha256(SH25 · SH51) · `.part` + rename · 쓰는 쪽마다 다른 `.part`(SH67) · 복사(하드링크 아님) · `kill -9` live(SH55 · SH58) |
| R9 | 워커 디스크가 캐시로 찬다 | 한도 4 GiB · 여유 10 GiB 바닥을 잡마다 스스로 지킴(SH78) · 오래된 것부터 지우기(SH47) · 7일 지우기(SH77) · 쓰기 실패는 되돌아가기(SH48 · SH68) |
| R10 | 새 Python 앞단 + 옛 rcmw 가 넘기기 키로 종료 2 | 앞단은 같은 판 rcmw 만 띄운다(worker_launch.py:211-214) · 키는 PR2 에서 두 쪽 함께(SH52) |
| R11 | 원본 행이 metadata 보존으로 지워져 `reused_from` 이 빈다 | 값을 재사용 잡의 `summary_args` 에 복사(SH16) |
| R12 | 두 명세 PR(M7 · M8~M12)과 `PLAN.md` 같은 줄 충돌 | m5z §5 의 규칙: 나중 머지가 dev 를 받아 둘 다 남긴다 |
| R13 | 워커 캐시 길이 tar 길보다 약해 워크스페이스 밖에 파일 · 링크를 만든다 | 서버와 같은 `validate_manifest` · 파일 먼저 링크 나중 · 링크 실제 경로 확인 · 어긋나면 `/tree` 로(SH66 · SH57) |
| R14 | 큰 트리에서 `…/blobs` 가 늘 413 이라 캐시가 아무 일도 안 한다 | 요청당 512개로 나눈다(SH64 · SH65) |
| R15 | 재사용 응답 뒤 클라이언트가 blob 을 올리다 409 → 종료 3 | `missing` 이 빌 때만 재사용(SH62 · SH19) |
| R16 | M5z PR1 · M7 · M12 와 같은 파일을 서로 모르고 고친다 | §5 「다른 묶음」 표 · §6 4번 |
| R17 | 비밀 노출: 기본 켜진 캐시로 소스가 서브 디스크에 오래 남는다 · 여러 토큰의 내용이 한 워커에 섞인다 | 폴더 0700 · 파일 0600, 7일 안 쓴 blob 지움(SH77), token 범위 서버는 캐시를 알리지 않음(SH79). 끊기 · 삭제 때 캐시를 치우는 것은 M10 몫(§10) |
| R18 | 거짓 초록: 프로브가 프리셋이 쓰는 도구를 덮지 못한다(예: 프로브는 Python 만, 잡은 Xcode 를 씀) — 같은 머신에서 7일 안에 도구가 바뀌면 재사용 | 같은 머신의 지금 지문 · 7일 · 판정 난 가장 새 잡(R3). 덮이지 않는 도구는 M8 이 설치 · 감지하는 도구의 프로브를 쓰면 줄어든다(§10). 남는 꼴은 「다시 돌리기」 · `--no-reuse` 로 바로 돌린다. 오너가 「기본 켜짐 … 7일」로 받아들인 범위다 |
| R19 | 업그레이드: 기존 설치의 프리셋이 반영 순간부터 재사용된다(호환) | 종료 코드 · 잡 JSON 은 같은 모양(옛 클라이언트 SH19), 재사용은 한 줄로 보이며(SH16 · SH72 · SH42) 되돌림은 버튼 하나 · 한 줄. 운영은 반영 전에 프로브 수를 본다(§6 13번) |
| R20 | 운영 빌드 머신을 건드림: 시험이 운영 워커의 캐시나 설정을 쓴다 · 운영 `rcm-ci` 가 재사용된다 | 시험은 `tmp_path` 만(§7.3). 운영 설정의 한 줄은 오너의 `!`(H2), 빠뜨려도 감시가 결과를 올린다(F47) |
| R21 | 잡 유실: 「다시 돌리기」가 소스 없는 잡을 큐에 남긴다 | blob 을 먼저 보고 없으면 잡을 만들지 않는다(SH74). 그 사이 창은 오늘의 업로드 포기 길로 끝나 최근 완료에 남는다(§7 제외 ④) |

## 10. 요청서에 돌려줄 것 · 다른 묶음과 만나는 곳

돌려줄 것은 없다. 이 요청은 오너의 말이고 요청 문서가 따로 없다.

다른 묶음과 만나는 곳은 여섯이다.

- M7(결정 520~545): 이 명세를 쓴 리드는 M7 의 재료를 읽지 않았다. M7 명세는 dev 에 아직 없다(F45). M11 쪽에서 말할 수 있는 것은 넷이다. 첫째로 M11 은 배치 입력을 더하지 않는다. 둘째로 재사용 제출은 큐에 들지 않으므로 M7 의 판정 기록에 남지 않는다. 셋째는 워커가 잰 단계 시각이다. 재전송 뒤에 `as_received` 가 틀어지는 것을 고치는 일이고 이것이 M7 에 필요한지는 M7 이 정한다. 이 질문은 questions 의 EXTERNAL 로 넘긴다. 넷째로 M11 의 PR1 은 `_claim_payload` 와 `Worker.execute` 에 한 줄씩 쓴다. M7 이 그 두 곳을 고치면 순서는 §6 의 4번이 정한다.
- M12: 재사용 배지와 「다시 돌리기」는 M11 의 PR3 이 최근 완료 행과 로그 서랍에 단다. 워커별 큐 화면과 「내 작업」에서는 M12 가 PR3 의 순수 함수와 라우트를 불러 그린다(§5).
- M5z: 지운 머신의 통과는 그 머신의 보고가 없으므로 따로 손대지 않아도 재사용되지 않는다(결정 633). M5z 의 PR1 과 겹치는 파일은 §5 의 「다른 묶음」 표에 있다.
- M9(메인 교체): 복원한 DB 의 통과는 새 메인에서 원본 머신이 다시 보고하고 지문이 같을 때만 재사용된다(결정 633 그대로). 로컬 레인의 통과(`@local`)는 새 메인의 로컬 지문과 견준다. 프로브 결과가 같으면 재사용된다. M9 가 다르게 원하면 그쪽 명세가 정한다.
- M8(설치): 새로 설치한 서버는 프로브가 0개라서 재사용하지 않는다(F51, H3). M8 의 설치가 감지하는 도구와 메인의 버전에 맞춰 설치하는 도구(`[[tools]]`)마다 버전을 찍는 `[[probes]]` 를 쓰면 재사용이 저절로 살아나고 R18 도 줄어든다. 이 요청은 questions 의 EXTERNAL 로 넘긴다. M11 의 진행을 막지 않는다.
- M10(서브에서 끊기): M10 은 「끊으면 설정과 서비스 등록까지 rcm 이 치운다」를 맡는다. 그 치우기에 워커 `data_dir` 의 `tree-cache/` 를 넣어 달라고 요청한다(R17).

## 11. 결정 표

「오너 확인」 칸의 「확정 2026-12-03」은 오너가 그날 정한 결정이고 옆에 근거가 된 말을 적었다. 「추천」은 오너에게 묻지 않고 이 명세가 권하는 값이며 오너가 정한 것이 아니다. 2판에서 「⛔」로 적었던 여덟(Q1~Q7 과 레인)은 모두 답이 났다(§1.4). 남은 「⛔」는 없다.

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 630 | 재사용을 켜는 자리 | 기본 켜짐 — 설정하지 않은 모든 프리셋이 재사용 대상. 끄는 길은 프리셋 `reuse = false` 하나. 서버 전체 스위치 없음. 버린 안: 프리셋이 켤 때만(2판) · 서버 스위치 | 확정 2026-12-03 — 오너: 「M11 \| 통과 결과 재사용 \| 기본 켜짐(되돌릴 수 없는 일 등 안전상 뺄 것만 제외), 7일」 · 「그리고 진행해」 | — |
| 631 | 빼는 프리셋 | `reuse = false` · `irreversible` · `local_only` · `keep` · 성공 때 산출물 · 다른 프리셋의 점검 대상 · 릴리스 역할 프리셋, 그리고 프로브 0개 서버 · `retention_days_success = 0` 서버 → **조용히** 재사용하지 않음(설정 오류 아님). `reuse = true` 를 적은 프리셋이 빠지면 시작 · reload 경고 한 줄. 버린 안: 설정 오류(2판) · 스크립트 부수효과를 짐작 | 확정 2026-12-03 — 오너: 「안전상 뺄 것만 제외」 · 「진행해」(목록은 in 파일 §3.7) | — |
| 632 | 같은 내용의 판정 | tree 는 서버가 manifest 로 `tree_hash` 를 다시 계산해 주장과 같을 때만 사건 `source_verified` 를 남기고, 새 제출과 **원본 후보 모두** 그 사건이 있어야 한다. 판정은 manifest 의 `missing` 이 빌 때만. tar 업로드는 재사용도 원본도 아님, git_ref 는 서버가 정한 sha(만들 때 `source_verified`). 합류는 바꾸지 않음. 버린 안: `POST /jobs` 에서 주장 해시로 판정 · 새 제출만 확인 · 주장과 다르면 거절(오늘 동작을 바꾼다) · `missing` 이 있어도 재사용하고 `missing: []` 로 답함(올라오지 않은 내용을 확인 없이 통과로 본다) | 추천 | — |
| 633 | 같은 환경의 판정 | 원본 잡의 `fingerprint_hash` 가 원본 머신의 지금 보고 지문과 같을 때만. 모르면 돌림. 버린 안: 지금 가능한 아무 머신과 견줌 · 지문 무시 | 추천 | — |
| 634 | 재사용의 모양 | 제출마다 새 잡 행 `succeeded`, `summary_code = reused_result`, `summary_args` 에 원본 사실 복사, `started_at` null, `sample = 0`, 알림 한 번, `reused_from` 키, `RCM_REUSED_FROM`. git_ref 재사용 잡은 sha 를 싣는다. `rcm run` · `rcm wait` 한 줄, 웹 서랍은 #A 로그 링크. DB v27 그대로. 버린 안: 원본 번호 돌려주기 · 새 열 | 추천 | — |
| 635 | 실행 정의 | argv · env · env_passthrough · requires · timeout_seconds · repo · repo url 의 해시를, 실제로 넘긴 프리셋에서 사건 `definition` 으로(모든 잡). 충돌이면 후보 아님. 버린 안: claim 때 표 · 새 열 · 워커 보고 | 추천 | — |
| 636 | 유효 기간 | 7일(`REUSE_MAX_AGE_HOURS = 168`) 고정, 원본 `finished_at` 부터 서버 시계, 상한 `retention_days_success × 24`. 설정 키 없음. 재사용은 기간을 늘리지 않는다 | 확정 2026-12-03 — 오너: 「7일」 · 「진행해」 | — |
| 637 | 제외 · 강제 재실행 · 범위 | `--no-reuse` · `--no-join` · `--machine` · `--at` · `--keep` · 릴리스 라우트 · 반복 다음 시도는 재사용 안 함. 다른 풀 안 씀. token 범위는 같은 요청자만. 재사용 잡은 supersede 안 함. 판정 난 가장 새 실제 실행이 답 | 확정 2026-12-03 — in 파일 §3.7 「같은 풀의 통과만(Q7) — 승인됐다」(오너 「진행해」) | 좁힘 — 같은 풀 · 같은 요청자(token 범위)만. 작성자 추천(supersede 함)과 다름 |
| 638 | 워커 캐시 라우트 | `GET /worker/jobs/{id}/manifest` · `POST /worker/jobs/{id}/blobs`, 세션은 헤더, manifest 안의 해시만, 같은 400, 요청당 512개(`too_many_blobs`) · 본문 64 KiB(413), 서버는 manifest 의 `blob_prefix` 로 찾는다. `/tree` 유지. 버린 안: 이 라우트만 본문 상한을 올림 | 추천 | — |
| 639 | 프로토콜 | 판 2 그대로, 등록 응답 `tree_blobs`(워커는 마지막 등록 응답으로 판단). `snapshot_cache = true` 이고 scope `global` 일 때만 true — token 범위 서버는 false. 옛 워커 · 옛 서버는 `/tree` | 추천 | — |
| 640 | 워커 캐시 켜기 | `tree_cache_max_bytes` 기본 4 GiB, 0 = 끔, 하한 64 MiB. 잡마다 여유 10 GiB 바닥(`TREE_CACHE_MIN_FREE_BYTES`)을 지켜 쓸 한도를 줄이고, 64 MiB 아래면 전체 받기. env 키 없음. 템플릿에 주석 한 줄. 버린 안: 기본 끔(2판) · 바닥을 키로 · 디스크의 % | 확정 2026-12-03 — 오너: 「M11 \| 서브의 파일 캐시 \| 기본 켜짐(4 GiB)」 · 「진행해」(바닥 10 GiB 는 추천) | — |
| 641 | 캐시 무결성 | 표 없이 파일이 정본, 쓸 때 · 복사할 때 sha256, 쓰는 쪽마다 다른 `.part` + rename, 복사(하드링크 아님), 시작 때 1시간 넘은 `.part` 만 정리, 같은 프로세스 레인끼리 잠금. 폴더 0700 · 파일 0600, 7일 안 쓴 blob 지움 | 추천 | — |
| 642 | 되돌아가기 | 캐시 길의 어떤 실패(manifest 검증 실패 · 링크가 밖 · 4xx · 해시 불일치 · 캐시나 워크스페이스의 어떤 OSError · 여유를 못 읽음 포함)도 워크스페이스를 지우고 `/tree` 한 번으로, 끊김은 오늘처럼 `lost` | 추천 | — |
| 643 | 두 구현 | Python · Rust 같은 자리 · 같은 모양 · 같은 manifest 검증 · 같은 바닥 · 같은 권한 · 공용 벡터, 넘기기 키는 PR2 에서 두 쪽(Python 은 `HANDOFF_KEYS` 만) | 추천 | — |
| 644 | (c) 정보 공유 | M11 은 새 사실 저장소를 만들지 않는다. 이미 있는 것: 호스트별 소요 · 단계 중앙값, 실패 이름 판정. 배치에 쓰는 것은 M7 | 확정 2026-12-03 — in 파일 §3.7 「M11 은 둘만 만든다(Q3 (a)) … 승인됐다」(오너 「진행해」) | 좁힘 — 요구 12 의 「그런 정보들까지 주고받아서」 |
| 645 | PR 분할 · 레인 | PR1~PR4(2판 여섯을 넷으로 — CI 를 줄인다), 물결 1(PR1 · PR2) · 2(PR3 · PR4), 모두 full. 머지 순서는 §5 칸이 정본. PR 마다 다 된 뒤 한 번 push | 확정 2026-12-03(레인) — 오너: 「전체 \| 만드는 방식 \| 꼼꼼한 길(조건에 안 걸리는 둘만 짧은 길)」. 추천(넷으로 합침) — 오너: 「ci 를 최소화해서 올려 진짜 필요한것들만 하도록 해」 | — |
| 646 | 이 레포 rcm-ci | 운영 `rcm-ci` 프리셋에 `reuse = false` 한 줄(운영 반영 때, 오너의 `!` — H2). ci_plan 은 그대로. 빠뜨려도 감시가 결과를 올린다(F47) | 추천 | — |
| 647 | 워커끼리 빌드 캐시 공유 | M11 은 만들지 않는다(DerivedData · gradle · pub · cargo 같은 빌드 캐시를 워커 사이에 옮기지 않음). 같은 워커 안에서는 프리셋 스크립트가 HOME 아래 캐시 폴더를 쓰면 잡 사이에 남는다. 버린 안: rcm 이 빌드 캐시 폴더를 tar 로 워커 사이에 옮김 — 맞는지(툴체인 · 경로 · 판)를 rcm 이 판정할 수 없어 거짓 초록 · 거짓 빨강의 길이 된다 | 확정 2026-12-03 — 오너: 「M11 \| 빌드 캐시 공유 \| 1.0.0 에 넣지 않는다」 · 「진행해」 | 좁힘 — 요구 12 의 「ci 가 중복되는 내용들 … 공유」 |
| 648 | 홀드 · 얼린 표식과 재사용 | 그 프리셋의 `concurrency_group` 에 열린 홀드가 있으면(claim 과 같은 넓은 조건, 호스트 모름) 재사용하지 않고 오늘처럼 새 잡 — 확인은 재사용 잡을 쓰는 같은 트랜잭션에서. 얼린 `irreversible` 이 1 인 후보는 원본이 될 수 없다. 버린 안: 재사용은 아무것도 돌리지 않으니 홀드를 무시 — 홀드는 「사람이 확인할 때까지 그 그룹을 멈춘다」는 약속이고, 좁게 봐서 놓치면 fail-open 이다(store.py:1295-1296 주석) | 추천 | — |
| 649 | 다시 돌리기 | 웹의 재사용 잡(최근 완료 · 로그 서랍)에 「다시 돌리기」 버튼 → `POST /jobs/{id}/run-again`(Bearer 만, 재사용 잡만, token 범위 tree 는 요청자 · admin 만). 같은 프리셋 · 입력 · 소스(git_ref 는 같은 sha, tree 는 #B 의 manifest — blob 이 없으면 잡을 만들지 않고 409 `source_gone`)로 `reuse: false` 새 제출. CLI 뒷길은 `rcm run --no-reuse`. 버린 안: 명령 복사 버튼 · 모든 끝난 잡에 버튼 · 잡을 만든 뒤 취소 | 추천 — 오너 원칙 ③ 「승인 · 메인 교체 · 기기 삭제 · 끊기는 화면 … 에서 누른다. CLI 는 같은 일을 하는 뒷길로 남긴다」 | — |

## 12. 격리 반박에서 바뀐 것

이 절은 셋으로 나눈다. 12.0 은 라운드 전에 시나리오 작성자의 표에서 빼거나 바꾼 행이다. 12.1 은 1라운드의 지적과 그 지적으로 바뀐 것이다. 12.2 는 오너의 플러그 앤 플레이 원칙으로 바뀐 것이고 격리 반박 라운드에서 나온 것이 아니다.

### 12.0 라운드 전

뺀 행은 셋이다.

| 작성자 행 | 내용 | 뺀 까닭 |
|---|---|---|
| SH28 | 워커가 잰 단계 시간(재전송 뒤) | (c) 를 M11 에서 만들지 않는다(결정 644). 결정 644 가 확정됐으므로 되살리지 않는다 |
| SH29 | 흔들린 시험 후보를 모아 둠 | 실패 이름 판정 `intermittent` 가 이미 있다(`core/failures.py:38-49`). 새로 보이는 곳을 만들지 않는 까닭은 결정 644 와 같다 |
| SH30 | 사실을 못 보내는 옛 워커의 null | 같은 이유 |

바꾼 행은 여섯이다.

| 작성자 행 | 바꾼 것 |
|---|---|
| SH10 | 설정 오류로 바꿨다. 3판에서 조용한 빼기로 다시 바꿨다 |
| SH11 | 기본 끔으로 바꿨다(가짜 gh 대신). 3판에서 `reuse = false` 인 프리셋으로 다시 바꿨다 |
| SH20 | `--keep` 제출로 바꿨다 |
| SH24 | SH24 · SH56 으로 나눴다 |
| SH25 | SH25 · SH47 · SH48 로 나눴다 |
| SH27 | SH27 · SH49 로 나눴다 |

### 12.1 1라운드

1라운드에서는 검증자 a 와 b 가 서로의 표를 보지 않고 1판(커밋 `de276c6e`)을 보았다. 아래 표는 열일곱 행이다. 두 검증자가 표로 낸 지적은 열여섯이고 열네 행에 적었다. 같은 지적 두 쌍(a1 · b1, a2 · b7)을 한 행씩으로 묶었기 때문이다. 나머지 세 행은 검증자 b 가 표 밖 본문에서 낸 지적 하나와 두 검증자가 「미확인」으로 남긴 둘이다. 이 표에 나오는 PR 번호와 §6 의 번호는 2판의 것이다. 3판의 번호는 §5 와 §6 에 있다.

| 지적 | 등급 | 처음 판(1판) | 2판 | 결정 |
|---|---|---|---|---|
| a1 · b1(같은 지적) 원본 후보의 소스 신원을 확인하지 않아 거짓 초록 | HIGH | 새 제출만 manifest 로 다시 계산. 후보는 `join_key` 만으로 고름. 주장과 다른 잡 · tar 업로드 잡도 같은 키로 돌고 통과하면 후보 | 사건 `source_verified`(tree: 다시 계산이 맞을 때, git_ref: 만들 때). 후보에 그 사건 필요, 없으면 RUN `source_unverified`(판정 3). SH59 · SH61, 변이 `source-verified-without-compare` · `reuse-verdict-ignores-unverified`. 근거 server.py:4294-4296 · 4316, store.py:2985-2990 다시 확인함 | 632 고침 |
| a2 · b7(같은 지적) 변이 `reuse-ignores-newest-failure` 가 PR1 인데 빨개질 행 SH9 는 PR2 | HIGH(a) · MED(b) | PR1 변이 → SH9(PR2 통합) | 변이는 PR1 그대로, 빨개질 행을 PR1 단위 SH60 으로. SH9 는 PR2 의 새 변이 `reuse-candidates-only-succeeded` 가 지킨다 | 645(분할 그대로) |
| b2 요구 12 를 조용히 좁힘 — 빌드 캐시 공유 제외 · 631 · 637 의 범위가 추천 | HIGH | §2.2 에 이유만, §11 에 ⛔ 없음. 631 · 637 은 추천 | 결정 647 새 ⛔ Q5. 631 → ⛔ Q6, 637 → ⛔ Q7, 셋 모두 「요청과 다름: 좁힘」. §1.3 · §1.4 · §2.2 · §2.3 · §6 2번 고침 | 631 · 637 · 647 |
| a3 재사용 잡은 claim 하지 않아 그룹 홀드를 건너뜀 · 얼린 `irreversible = 1` 후보를 빼지 않음 | MED | 홀드 언급 없음. 지금 `irreversible` 인 프리셋만 설정 오류 | 자격에 「그룹에 열린 홀드 없음」(같은 트랜잭션, `_open_hold_sql` 의 넓은 조건), 판정 4 `candidate_irreversible`. SH61 · SH63, 변이 `reuse-ignores-hold` | 648 새로 |
| a4 M5z PR1 · M7 과의 머지 순서가 없음 | MED | 「함수가 다르다」뿐, M7 은 읽지 않음 | §5 「다른 묶음」 표(F45, docs/m5z-workplan.md:521), §6 16번 「시작 전 확인」. M7 파일 목록은 questions EXTERNAL | 645 |
| a5 `manifest_tree_hash` 의 모드 펴기 · 링크 규칙이 명시 안 됨 | LOW | 「순수 함수 하나로 같은 값」 | §4.1 끝에 매핑(0o755 → 100755, 0o644 → 100644, 링크 → 120000 · sha256(target UTF-8)), SH3 에 실행 파일 · 링크 명시, 변이 `manifest-hash-link-mode` | 632 |
| a6 `WorkerConfig` 새 필드는 세 집합 중 정확히 하나에 | LOW | `HANDOFF_KEYS` 와 Rust `KEYS` 만 언급 | F34 에 세 집합 · `key_set_problems`(worker_launch.py:80-87), §4.7 에 `HANDOFF_KEYS` 만 · 이유, SH52 에 `key_set_problems()` 빈 목록 | 643 |
| b3 `missing` 이 남았을 때 재사용 응답이 정의되지 않음(클라이언트 409 → 종료 3) | MED | 판정 자리만 `receive_manifest` | `missing` 이 빌 때만 판정, 재사용 응답의 `missing` 은 늘 `[]`. F39 · SH62 · 변이 `reuse-with-missing-blobs` | 632 |
| b4 `POST …/blobs` 본문이 64 KiB 에 막혀 큰 트리에서 캐시가 무력 | MED | 개수 ≤ manifest 고유 해시 수, 넘을 때 답은 「재료에 없음」 | `WORKER_BLOBS_PER_REQUEST = 512` 나누기, 400 `too_many_blobs` · 413, 합계는 manifest 상한으로 묶임. F37 · SH64 · SH65 · 변이 `blobs-route-no-count-cap` | 638 |
| b5 워커가 manifest 를 검증하지 않음(tar 길의 `data_filter` 와 같은 강도가 아님) | MED | `assemble_plan` 규칙만 | 워커가 `validate_manifest` 를 다시 돌리고 링크 실제 경로를 확인, 어긋나면 `/tree`. Rust 는 같은 규칙(PR6). 벡터에 잘못된 manifest 여섯 경우. F41 · SH66 · SH57 · R13 · 변이 둘 | 642 · 643 |
| b6 같은 `data_dir` 의 두 레인 · 프로세스 동시성, `ENOENT` · 워크스페이스 OSError 가 되돌아가기 목록에 없음 | MED | 프로세스 안 잠금 하나, 되돌아가기는 캐시 쓰기 오류만 | 쓰는 쪽마다 다른 `.part`, 레인끼리 잠금 · 프로세스 사이는 잠그지 않고 `ENOENT` → 되돌아가기, 캐시 길의 어떤 OSError 도 되돌아가기, 시작 정리는 1시간 넘은 `.part` 만. F44 · SH67 · SH68 · SH69 · 변이 둘 | 641 · 642 |
| b8 `retention_days_success = 0` 이면 `max_age_hours` 상한이 0 | LOW | 언급 없음 | 그 서버에서 `[presets.reuse]` 는 설정 오류, 문장이 `retention_days_success` 를 말함. F42 · SH10 (3판: 재사용하지 않음으로 바뀜 — 안전은 같다) | 631 |
| b9 `…/blobs` 의 세션 · `tree_blobs` 재읽기 · `blob_prefix` 가 명시 안 됨 | LOW | 없음 | 세션은 헤더(F43), 워커는 마지막 등록 응답으로, 서버는 manifest 의 `blob_prefix` 로 찾음 | 638 · 639 |
| b10 §5 머지 순서(PR1 2 · PR4 3)와 §6 6번 「아무 순서」가 어긋남 | LOW | §6 6번 · 11번 「아무 순서」 | §5 칸이 정본, §6 6번 「PR1 → PR4」, 11번 「PR2 → PR5」 | 645 |
| b 본문(표 밖) F8 의 `core/manifest.py:68-70` 이 틀림(`normalize_mode` 는 63-65) | LOW | 68-70 | 63-65 | — |
| a 미확인: M5z PR1 · M7 의 파일 목록 | — | — | M5z 는 docs/m5z-workplan.md:521 로 확인(F45). M7 은 명세가 dev 에 없어 모름 → questions EXTERNAL | — |
| b 미확인: 커밋 `3f118098`(F32) | — | — | `git show --no-patch 3f118098` 로 확인: 2026-09-17 「fix(snapshot): blob rows without files no longer kill the job …」(F32) | — |

틀렸다고 본 지적은 없다. 모든 근거를 코드에서 다시 확인했고 맞았다. 고치지 않고 남긴 MED 등급 지적도 없다.

### 12.2 오너의 플러그 앤 플레이 원칙으로 바뀐 것

이 절의 바뀜은 격리 반박 라운드에서 나온 것이 아니다. 오너가 2026-12-03 에 말한 플러그 앤 플레이 원칙에 따라 2판에서 3판으로 바뀐 것이다. 마지막 칸에는 1라운드에서 고친 것이 3판에서도 그대로인지를 적었다.

| 바뀐 것 | 2판 | 3판 | 결정 | 1라운드 고침이 그대로인가 |
|---|---|---|---|---|
| 재사용 기본값 | 프리셋이 켤 때만 | 기본 켜짐, `reuse = false` 로만 끔 | 630 | 그대로 — 판정 8단계 · `source_verified` · 홀드 · `missing` 빈 갈래는 켜는 방식과 무관 |
| 뺄 프리셋 | 설정 오류 | 조용히 뺌 + 적었을 때 경고 | 631 | 그대로 — b8 의 「보존 0 서버에서 재사용 없음」은 오류 대신 빼기로 같은 결과 |
| 유효 기간 | 프리셋 `max_age_hours` | 7일 고정 | 636 | — |
| 워커 캐시 기본값 | 끔 | 4 GiB, 디스크 바닥, 0700/0600, 7일, token 범위는 안 알림 | 639 · 640 · 641 · 642 | 그대로 — b4 · b5 · b6 · b9 의 고침은 기본값과 무관, 되돌아가기 목록에 「여유를 못 읽음」만 더함 |
| 사람이 치던 명령 | `rcm logs A` · `--no-reuse` 안내 | 웹 서랍 링크 · 「다시 돌리기」 버튼, CLI 는 뒷길 | 634 · 649 | — |
| 이 레포 rcm-ci | 켜지 않으면 끝(기본 끔) | 운영 프리셋에 `reuse = false`(H2) | 646 | — |
| PR 분할 | 여섯 | 넷(CI 를 줄인다) | 645 | 그대로 — a2 의 변이 · 행은 같은 PR1 안으로 들어와 더 단단해졌다 |
| 시나리오 | SH1~SH69 | 전제 고침 열 행 · SH70~SH79 | — | 1라운드가 더한 SH59~SH69 는 모두 남긴다 |
| 변이 | 27 | 37(열 더함) | — | 1라운드 변이 모두 남김 |

## 13. 구현하며 바뀐 것 (Changed while implementing)
