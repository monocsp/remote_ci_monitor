# M11 작업 명세: 통과한 일 · 캐시 공유

> 이 문서는 M11 의 작업 명세 1판이다. 격리 반박 라운드는 아직 돌지 않았다(§12). 오너에게 물을 것은 넷(Q1~Q4)과 PR 의 레인이고 아직 답을 받지 않았다(§1.4). §11 에서 「⛔」로 적은 결정이 오너의 답을 받아야 하는 결정이다. 「추천」이라고 적은 결정은 이 명세가 권하는 값이며 오너가 정한 것이 아니다.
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
> 오너의 말 전체는 핸드오프 폴더의 `P1-1-owner.md` 에 있다. 그 폴더는 레포 밖이다.
>
> 메인 세션은 2026-12-03 에 1.0.0 의 요구를 묶음으로 나눴다. M11 은 요구 12 를 맡는다. 시나리오 접두어는 `SH` 이고 결정 번호는 630 부터 649 까지 받았다. 첫 결정 번호는 630 이고 이 판은 646 까지 쓴다. 요구 3 · 6 은 M7, 요구 13 · 14 는 M12, 요구 8 은 M5z 가 맡는다. 셋 다 M11 과 다른 묶음이다.
>
> 기준 커밋은 `276b2355f447b1bef8c95e6f8ad196b8ad25da33` 이다. origin/dev 이고 이 명세를 쓴 워크트리의 HEAD 다. 이 문서에 적은 `파일:줄` 은 모두 이 커밋에서 다시 확인한 줄이다. `tests/` · `tools/` · `scripts/` · `rust/` 로 시작하지 않는 `.py` 경로와 `web/` 로 시작하는 경로는 `src/remote_ci_monitor/` 아래의 파일이다. 운영에서 잰 수치는 하나도 없다. 재지 않은 값은 `—` 로 둔다.

## 0. 한 줄

이 명세는 요구 12 를 세 가지로 읽고 그 가운데 둘을 만든다. 이미 통과한 같은 일은 다시 돌리지 않고 그 결과로 답한다. 원격 워커는 이미 가진 파일을 다시 받지 않는다. 셋째인 정보 공유에는 새 저장소를 만들지 않는다.

**(a) 통과한 일의 재사용.** 같은 프리셋에 같은 입력과 같은 소스 내용으로 낸 제출이 이미 통과했으면 서버는 새 잡을 돌리지 않는다. 그 대신 통과한 잡을 가리키는 끝난 잡으로 답한다. 실행 정의와 환경이 같고 유효 기간 안일 때만 그렇게 한다. 실행 정의는 프리셋의 `argv` 와 `env` 같은 값이고 환경은 그 잡이 돈 머신의 지문이다(§4.1 · §4.2). 판정할 수 없으면 돌린다. 프리셋이 `[presets.reuse]` 로 켤 때만 동작한다.

**(b) 워커 캐시.** 원격 워커는 잡의 파일 목록(manifest)을 받고 자기 캐시에 없는 파일 내용(blob)만 받는다. 지금은 같은 트리를 같은 워커가 두 번 받으면 두 번 다 전체를 받는다(F27). 워커가 `tree_cache_max_bytes` 로 켤 때만 동작한다.

**(c) 정보 공유.** 요구 12 의 「그런 정보들까지 주고받아서」에 쓸 새 사실 저장소는 M11 에서 만들지 않는다. 호스트별 소요 중앙값, 단계 중앙값, 실패 이름 판정은 이미 메인(서버)의 DB 에 있는 잡 행에서 나온다(§3.3 의 F20~F22). 그 값을 배치에 쓰는 일은 M7 이 맡는다. 요청을 좁힌 것이라서 오너의 확인이 필요하다(⛔ Q3).

기존 설치는 운영자가 설정을 바꾸기 전까지 지금과 똑같이 동작한다. 재사용도 워커 캐시도 기본은 꺼져 있다. 이 기본값도 오너에게 묻는다(Q1 · Q4).

얼리는 계약은 그대로다. DB 버전은 27 이다. `schema_version` 은 1 이고 키만 더한다. 워커 프로토콜은 2 이고 기능 키 하나와 라우트 둘을 더한다. 종료 코드도 그대로다. 재사용된 제출은 `succeeded` 이므로 0 으로 끝난다.

구현은 PR 여섯으로 나누고 이 명세가 PR0 이다. 여섯 모두 전체 레인(full)을 추천한다(§5).

## 1. 출처와 오너 결정

### 1.1 원하는 것 셋

이 명세는 요구 12 의 문장을 세 부분으로 읽는다. 아래 표는 부분마다 요구의 말과 이 명세가 정하는 것을 나란히 둔다. W1 · W2 · W3 은 차례로 §0 의 (a) · (b) · (c) 다. W3 은 요청보다 좁다.

| # | 요구의 말 | 이 명세가 정하는 것 | 결정 |
|---|---|---|---|
| W1 | 「ci 가 중복되는 내용들」 | 같은 프리셋 · 같은 입력 · 같은 소스(내용) · 같은 실행 정의 · 같은 환경으로 유효 기간 안에 `succeeded` 가 있으면 새 잡을 돌리지 않고 그 결과를 가리키는 끝난 잡으로 답한다. 프리셋이 `[presets.reuse]` 로 켤 때만 | 630~637 |
| W2 | 「데이터를 유기적으로 받을 수 있게」 | 원격 워커는 그 잡의 manifest 를 받고 자기 캐시에 없는 blob 만 받는다. 워커가 `tree_cache_max_bytes` 로 켤 때만 | 638~643 |
| W3 | 「그런 정보들까지 주고받아서 ci 최적화에도 공유」 | 새 저장소를 만들지 않는다 — 호스트별 소요 중앙값 · 단계 중앙값 · 실패 이름 판정은 이미 메인 DB 의 잡 행에서 나온다(§3 F20~F22). 배치에 쓰는 것은 M7 이다 | 644 (⛔ Q3, 요청과 다름: 좁힘) |

### 1.2 이미 확정된 것

아래는 앞선 문서와 결정에서 이미 정해진 것이다. 인용만 하고 다시 정하지 않는다.

| 근거 | 이미 정해진 것 | 이 명세가 따르는 방식 |
|---|---|---|
| PLAN 「fail-open 금지」(`PLAN.md:531-543`) | 「수집·조회에 실패한 칸은 「실패」로 그린다」 · 「`rcm wait` 의 「모른다」는 3 이지 1 이 아니다」 · 「큐에서 조용히 사라지는 잡은 없다」 | 재사용은 판정할 수 없으면 돌린다(fail-closed) |
| PLAN 「합류」(`PLAN.md:136`) | 「활성 잡(`uploading`·`queued`·`running`) 중 같은 `preset` · 같은 `inputs` · 같은 소스 신원 … 이 있으면 새 잡을 만들지 않고 그 잡 id 를 돌려준다(`joined: true`)」 | 합류는 그대로 둔다. 합류할 활성 잡이 없을 때 재사용을 본다 |
| M5n 결정 107(`core/capability.py:239-242` 주석) | 「판정 없이 끝난 잡(취소 · 유실)은 아무것도 증명하지 않으므로 앞선 판정을 지우지 않는다」 · 「다른 지문의 기록은 아무것도 증명하지 않는다」 | 재사용 후보를 고르는 규칙의 본으로 삼는다 |
| M5n 결정 103(`core/queue.py:136`) | 점검 · 예열 잡은 표본에서 뺀다(`sample`) | 재사용 잡도 표본에서 뺀다 |
| M5o 결정 114(`core/supersede.py:108-117`) | 밀려난 잡의 새 잡 id 를 `summary_code` · `summary_args` 로 가리킨다(열 없음) | 재사용 잡이 원본을 가리키는 방식의 본으로 삼는다 |
| M5t-b 결정 257 | 표식 값은 claim 때 얼린다 | 실행 정의도 「실제로 넘긴 프리셋」으로 기록한다(§4.2) |
| M5a(`PLAN.md:612`) | 내용 주소 스냅샷 캐시(manifest → 빠진 blob 만) | 같은 manifest · blob 키를 워커 쪽으로 연장한다 |
| 2026-12-03 오너 결정(CLAUDE.md 「rcm/ci 는 이미 검사한 파일을 다시 검사하지 않는다」, `tools/ci_plan.py:1-46`) | 이 레포의 CI 에만 쓰는 규칙이다. 제품 기능이 아니다 | `rcm-ci` 는 재사용을 켜지 않고 ci_plan 은 그대로 둔다(§2.2 · F25) |

메인 세션이 준 in 파일은 범위를 두 문장으로 적었다. 「기존 설정으로 도는 설치의 동작은 운영자가 켜기 전까지 바뀌지 않는다」와 「DB … 올리지 않고 되는 길이 있으면 그쪽이 먼저다」다. 이 둘은 오너의 말이 아니라 세션의 규칙이다. 그래서 Q1 과 Q4 의 기본값을 정한 근거로만 쓴다.

### 1.3 이 명세가 뒤집는 기존 결정

뒤집는 결정은 없다. 뒤집는 것으로 읽힐 수 있는 두 곳을 확인했다.

- `PLAN.md:537` 의 「같은 트리를 다시 넣는 건 세션의 결정」은 `lost` 잡을 두고 한 말이다. 재사용은 `lost` 를 쓰지 않으므로(결정 633) 이 문장은 그대로다.
- `docs/m5g-workplan.md:638` 은 「`tree_hash`·`base_sha` 는 신원이지 내용이 아니고」라고 적었다. 그래서 재사용은 클라이언트가 주장한 해시를 믿지 않고 manifest 로 다시 계산한다(결정 632). 이 문장도 뒤집지 않는다.

요청과 다른 곳은 둘이고 모두 오너에게 묻는다.

- W3 을 M11 에서 만들지 않는다. 요청을 좁힌 것이다(⛔ Q3).
- W1 과 W2 를 기본 끔으로 둔다. 요청 문장에는 켜고 끄는 말이 없다(⛔ Q1 · Q4).

### 1.4 시나리오 작성자의 질문과 이 명세의 답

시나리오 작성자(scenario-author)가 낸 질문 열넷에 이 명세가 기본값과 이유를 정했다. 표의 첫 칸에 있는 Q 번호는 작성자의 질문 번호다. 마지막 칸 「오너에게?」의 Q 번호는 그것과 다른 번호이고 오너에게 물을 질문을 가리킨다.

| 작성자 Q | 답(기본값) | 이유 | 결정 | 오너에게? |
|---|---|---|---|---|
| Q1 기본값 | 프리셋마다 켠다(`[presets.reuse]`). `irreversible` · `local_only` · `keep` · 성공 때 산출물을 모으는 프리셋 · 점검 프리셋 · 릴리스 역할 프리셋에 켜면 설정 오류 | rcm 은 프리셋에 부수효과(상태 올리기 · 배포)가 있는지 모른다. `scripts/ci/rcm-ci.sh:42-47` 는 상태 올리기가 실패해도 0 으로 끝난다 | 630 · 631 | ⛔ Q1 |
| Q2 표현 | 제출마다 새 잡 행(`succeeded`, 원본을 가리킴) | 알림 · 요청자 · 취소 capability · 최근 완료 · `rcm wait` 가 제출마다 있다 | 634 | 아니오(추천) |
| Q3 유효 기간 | 원본이 끝난 때부터 168시간(7일), 서버 시계. 상한 = `retention_days_success` × 24 | ci_plan.py 와 같은 7일. 원본 로그가 지워진 뒤의 초록은 증거가 없다 | 636 | ⛔ Q2 |
| Q4 지문 · 정의 범위 | 원본이 돈 머신의 **지금** 지문(메모리 보고)과 원본의 지문이 같아야 한다. 머신이 없거나 보고가 없으면 돌린다. 정의 = argv · env · env_passthrough · requires · timeout_seconds · repo 이름과 url | 다른 지문의 기록은 아무것도 증명하지 않는다(결정 107) | 633 · 635 | 아니오(추천) |
| Q5 강제 재실행 | `rcm run --no-reuse`(본문 `"reuse": false`). `--no-join` 도 재사용을 끈다. 서버 `join_duplicates` 와는 별개 | `--no-join` 을 쓰는 세션은 「내 실행」을 원한다 — 업그레이드로 그 뜻이 깨지면 안 된다 | 637 | 아니오(추천) |
| Q6 알림 | 재사용 잡도 `[[notify]]` 가 정확히 한 번 불린다. env `RCM_REUSED_FROM` = 원본 잡 번호(아니면 빈 값) | 필수 상태를 알림 훅에 거는 설치가 있다(core/notify.py:201-205 「훅이 커밋 status 를 남기려면」) | 634 | 아니오(추천) |
| Q7 supersede · 예약 · 반복 · 풀 | 재사용 잡은 아무것도 치우지 않는다. 예약(`--at`) · 지정 머신(`--machine`) · 반복의 다음 시도 · 릴리스 라우트 · `--keep` 제출은 재사용하지 않는다. 다른 풀의 통과는 쓰지 않는다 | supersede 는 잡이 `queued` 가 되는 순간에 부른다(server.py:5034-5040) — 재사용 잡은 큐에 들지 않는다. 남의 잡 취소는 되돌릴 수 없다 | 637 | 아니오(추천). 작성자 추천(치운다)과 다름 |
| Q8 트리 신원 | 서버가 manifest 로 `tree_hash` 를 다시 계산해 주장과 같을 때만 재사용 후보를 본다. tar 업로드(`--no-cache`, `snapshot_cache = false`)는 재사용하지 않는다 | server.py:4294-4296 은 모양만 본다 | 632 | 아니오(추천) |
| Q9 워커 캐시 | `<worker data_dir>/tree-cache/`, 기본 끔(`tree_cache_max_bytes = 0`), 켜면 오래 안 쓴 것부터 지움, 디스크 부족 · 쓰기 실패는 전체 tar 로 되돌아가 잡을 계속 | 캐시는 최적화일 뿐 결과를 바꾸면 안 된다 | 640 · 641 | ⛔ Q4(기본값만) |
| Q10 산출물 · 로그 | 성공 때 산출물을 모으는 프리셋은 재사용을 켤 수 없다(설정 오류). 재사용 잡의 `rcm logs N` 은 원본 번호를 말한다 | 산출물을 가리키게 하면 janitor 보호 규칙이 새로 필요하다 | 631 · 634 | 아니오(추천) |
| Q11 (c) 모양 | M11 은 (c) 를 만들지 않는다 | §3 F20~F22 | 644 | ⛔ Q3 |
| Q12 버전 혼용 | 옛 클라이언트 제출도 재사용된다(서버가 판정). 워커 캐시는 서버가 `tree_blobs: true` 를 말할 때만 | 판정이 서버에만 있다 | 632 · 639 | 아니오(추천) |
| Q13 git_ref 신원 | sha 만(합류와 같음). tree 와 git_ref 사이는 없음 | 서버가 `git ls-remote` 로 정한 sha 는 믿을 수 있다 | 632 | 아니오(추천) |
| Q14 토큰 범위 | `snapshot_cache_scope = "token"` 서버에서는 같은 요청자(토큰 이름)의 통과만 | 아니면 「이 트리가 통과했나」를 묻는 존재 오라클 | 637 | 아니오(추천) |

아래 표는 오너에게 물을 것만 따로 모았다. 결정 페이지로 묻고 받은 답을 §11 에 적는다(§6 의 2번). 「판단에 쓸 측정」 칸의 M 번호는 §3.5 의 측정값이다.

| 오너에게 물을 것 | 이 명세의 기본값 | 결정 | 판단에 쓸 측정 |
|---|---|---|---|
| Q1 재사용을 켜는 곳 | 프리셋의 `[presets.reuse]` 가 있을 때만 켠다. 서버 전체 스위치는 없다 | 630 | M2 |
| Q2 유효 기간 | `max_age_hours` 기본 168. 원본의 `finished_at` 부터 서버 시계로 센다. 상한은 `retention_days_success × 24` | 636 | M2 |
| Q3 요구 12 의 정보 공유 | M11 은 새 사실 저장소를 만들지 않는다 | 644 | — |
| Q4 워커 캐시의 기본값 | `tree_cache_max_bytes` 기본 0(끔) | 640 | M1 |
| 레인 | PR1~PR6 모두 full | 645 | — |

## 2. 범위

### 2.1 rcm 이 하는 것

rcm(이 레포)은 W1 과 W2 를 만든다. W1 재사용은 서버 판정, 클라이언트 표시, 웹 표시까지다. W2 워커 캐시는 서버 라우트, Python 워커, Rust 워커까지다.

### 2.2 하지 않는 것

- 워커끼리 빌드 캐시(DerivedData · gradle · pub · cargo)를 공유하지 않는다. 빌드 캐시는 프로젝트마다 다르고 맞는지를 rcm 이 판정할 수 없다. 프리셋 스크립트가 워커 머신의 자기 캐시 폴더(워크스페이스 밖, HOME 아래)를 쓰면 그 캐시는 잡 사이에 이미 남는다.
- 워커에서 워커로 blob 을 직접 주고받지 않는다. 모든 전송은 메인을 거친다(`PLAN.md:40` 「같은 HTTP·같은 토큰」).
- (c) 의 새 사실 저장소를 만들지 않는다. 워커가 잰 단계 시각(`timing: "as_received"`)도 고치지 않는다. 오너에게 묻는 것이고(⛔ Q3) M7 과 만나는 곳이다(§10).
- 이 레포의 `rcm-ci` 를 제품 재사용으로 옮기지 않는다(§3.3 의 F25).
- 합류의 `tree_hash` 검증은 바꾸지 않는다. 지금의 합류도 주장한 해시를 믿는다. 합류는 실제로 돌 잡에 붙는 것이라 거짓 초록을 만들지 않는다. 위험 표에 기록만 한다(§9 의 R7).
- `rcm eta` 의 가상 잡이 「이미 통과」를 말하게 하는 일과 웹 큐의 워커별 화면은 M12 가 맡는다.
- 재사용 잡에는 산출물과 보관함이 없다(결정 631).
- Windows 워커의 캐시 경로는 M5y 명세가 정한다. M11 의 시험 행은 macOS 와 Linux 다.

### 2.3 오너가 하는 것

오너는 Q1~Q4 와 레인에 답한다. 운영 설정에서 프리셋별 `[presets.reuse]` 와 워커별 `tree_cache_max_bytes` 를 켜는 일도 오너가 한다.

## 3. 실측과 코드 제약

운영에서 잰 값은 없다. 아래 표의 사실은 모두 기준 커밋(`276b2355`)의 코드를 읽어 확인했다. 다른 절은 F 번호로 이 사실을 가리킨다. 「설계에 미치는 것」 칸의 `—` 는 따로 적을 것이 없다는 표시다.

이 명세가 쓰는 말을 먼저 풀어 둔다.

| 말 | 뜻 |
|---|---|
| 합류 | 활성 잡 가운데 프리셋, 입력, 소스 신원이 같은 잡이 있으면 새 잡을 만들지 않고 그 잡의 번호를 돌려주는 기능(§1.2) |
| 재사용 | 이 명세가 더하는 기능. 끝난 잡의 통과를 쓴다 |
| 원본 | 재사용되는 통과 잡. 표에서는 #A 로 적는다 |
| 소스 신원 | tree 제출의 `tree_hash`, git_ref 제출의 sha |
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

### 3.1 합류 · 제출

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F1 | 합류 키는 `[preset, 정렬한 inputs, 소스 신원]` 의 JSON 이다 | `core/queue.py:112-115` | 재사용도 같은 `join_key` 열로 찾는다. 새 키를 계산하지 않는다 |
| F2 | 합류는 활성 상태만 본다. `JOINABLE_STATES = ACTIVE_STATES - {CANCELLING}` 이고 `_join_tx` 는 `BEGIN IMMEDIATE` 다. 끝난 잡은 아무도 쓰지 않는다 | `store.py:1289` · `store.py:3054-3104` | W1 이 채우는 빈 곳이다 |
| F3 | tree 제출의 `tree_hash` 는 64 hex 모양만 본다. 합류 판정은 `POST /jobs` 에서 주장한 해시로 한다 | `server.py:4294-4296` · `server.py:4316-4334` | 재사용을 `POST /jobs` 에서 하면 내용을 안 올린 클라이언트가 남의 초록을 받는다. manifest 를 받은 뒤로 옮긴다(결정 632) |
| F4 | `want_join` 의 조건은 `join_duplicates` · 본문 `join` · 지정 머신 없음 · 예약 없음이다 | `server.py:4317-4321`(git_ref 는 `4968-4971`) | 재사용 제외 조건의 본이다 |
| F5 | git_ref 제출의 sha 는 서버가 `resolve_ref` 로 정한다. 합류 키의 신원은 그 sha 다 | `server.py:4951-4963` · `server.py:4967` | git_ref 재사용은 `POST /jobs` 에서 바로 판정해도 된다 |
| F6 | manifest 를 받았을 때 빠진 blob 이 없으면 바로 `mark_uploaded` → `_after_upload` → `queued` 로 간다 | `server.py:4702-4790` · `_after_upload` `server.py:5156-5168` | 재사용 판정을 여기에 둔다 |
| F7 | 클라이언트는 manifest 응답의 `state` 를 그대로 쓴다(「상태는 서버가 말한 것만」). 그 뒤에 `rcm wait` 로 간다 | `client.py:1772-1777` · `cli.py:1188-1199` | 옛 클라이언트도 재사용 잡을 받으면 0 으로 끝난다(SH19) |
| F8 | manifest 로 `tree_hash` 를 다시 계산할 수 있다. `tree_hash = sha256(path\0mode\0digest\n …)` 이고 모드는 100644/100755/120000 이다. 링크의 digest 는 sha256(target) 이다. manifest 에는 path · mode · size · sha256 과 links(path · target)가 있다. 서버 검증은 모드를 0o644/0o755 로 접는다 | `core/snapshot.py:154-158` · `core/snapshot.py:161-165` · `client.py:1035-1046` · `client.py:980-991` · `core/manifest.py:68-70` | 순수 함수 `manifest_tree_hash` 하나로 같은 값이 나온다(SH3) |
| F9 | rcm-ci 의 git_ref 제출 `rcm run rcm-ci --source git_ref --ref <브랜치>` 는 같은 커밋이면 합류한다 | AGENTS.md 「Branches」 | — |

### 3.2 잡 행 · 기록

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F10 | `DB_VERSION = 27` 이다. jobs 에는 이미 `join_key` · `summary_code` · `summary_args` · `host_key` · `fingerprint_hash` · `sample` · `worker_name` · `display_pool` · `target_worker` · `not_before` 열이 있다 | `store.py:88` · `store.py:191-264` | 재사용은 열을 더하지 않는다(결정 634 · 635) |
| F11 | claim 은 집는 쪽의 `host_key` · `fingerprint_hash` 를 잡 행에 쓰고 RUNNING 사건을 남긴다. 로컬 레인도 claimant 가 있다 | `store.py:3572-3574` · `store.py:3599`(RUNNING 사건) · `worker.py:331` · `server.py:760` | — |
| F12 | 지문은 프로브의 (이름, 상태, 값)을 정렬한 JSON 의 sha256 앞 16자다. 앞 값이 없는 timeout 이면 None 이다. **프로브가 0개면 모든 머신의 지문이 같은 상수다**(빈 목록의 해시) | `core/capability.py:165-175` · `core/capability.py:178-202` | 프로브 없는 서버에서는 지문이 환경을 말하지 않는다. 그런 서버에서 재사용을 켜면 설정 오류다(결정 631) |
| F13 | 지금 지문은 메모리의 능력 보고에 있다(`claimant_for` 의 `report.fingerprint.hash`, `report_of`, `machine_views`). 서버가 다시 뜨면 워커가 다시 보고할 때까지 없다 | `capabilities.py:751-784` · `capabilities.py:574` · `capabilities.py:823-848` | 재시작 직후에는 재사용하지 않는다(fail-closed, SH39) |
| F14 | `check_state` 가 본이다. 지문이 None 이면 아무것과도 맞추지 않는다. 판정 난 가장 새 잡이 답이고 취소와 유실은 무시한다. `_FAILED_JOB_STATES = {failed, timed_out}` | `core/capability.py:230-258` · `core/capability.py:68` | 재사용 판정이 같은 규칙을 따른다(§4.1) |
| F15 | 사건 표의 종류는 스키마 변경 없이 늘어 왔다(`EVENT_HOLD` · `EVENT_LATE_RESULT`). `transitions[]` 는 `kind = 'state'` 만 읽는다 | `store.py:134-138` · `store.py:1472-1478` | 실행 정의를 새 사건 종류 `definition` 으로 남길 수 있다(결정 635) |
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
| F25 | 이 레포의 `rcm-ci` 와 제품 재사용의 관계다. ci_plan 은 **다른 sha** 끼리 파일 목록을 견준다. 제품 재사용의 git_ref 신원은 sha 라서 그 규칙을 표현하지 못한다. 그리고 `post` 는 실패해도 0 이라서 재사용하면 상태가 안 올라간 sha 가 초록으로 남을 수 있다 | `tools/ci_plan.py:13-23` · `scripts/ci/rcm-ci.sh:42-47` | `rcm-ci` 는 재사용을 켜지 않는다. ci_plan 은 그대로 둔다(§2.2) |
| F26 | 표시용 잡 JSON 의 키 집합을 잠그는 시험이 있다(`RECENT_KEYS`) | `tests/test_status_schema.py:93` | PR2 가 같은 커밋에서 고친다 |

### 3.4 워커 전송

| F | 사실 | 파일:줄 | 설계에 미치는 것 |
|---|---|---|---|
| F27 | 원격 워커의 스냅샷은 `worker_tree_path` 가 만든다. 캐시 잡이면 매번 manifest 와 blob 으로 **전체 tar.gz 를 서버에서 조립**하고(`assemble_tar_from_manifest`) 워커는 그 전체를 받는다 | `remote_workers.py:1153-1167` · `materialize.py:236-266` | 같은 트리를 같은 워커가 두 번 받으면 두 번 다 전부 받는다 |
| F28 | Python 워커는 `RemoteWorker._materialize` → `download_tree` → `extract_tree` 순서로 받는다. `download_tree` 는 `.part` 에 쓴 뒤 이름을 바꾸고 길이를 확인한다 | `remote_worker.py:3398-3414` · `client.py:814-844` | 워커 캐시가 바꾸는 길이다(§4.7) |
| F29 | Rust 워커는 `materialize_tree` 와 `download_tree` 로 받는다. sha256 구현은 이미 있다. 크레이트 허용 목록이 있다(결정 368) | `rust/rcmw/src/tree.rs:30-58` · `rust/rcmw/src/client.rs:345-360` · `rust/rcmw/src/collect.rs:443-450` · `rust/rcmw/Cargo.toml:25` | 워커 캐시가 바꾸는 길이다(§4.7) |
| F30 | 로컬 레인은 이미 blob 에서 바로 자재화한다(`assemble_from_manifest`). blob 경로는 `blob_path` 가 정한다(`<prefix>/aa/<sha>`) | `materialize.py:189` · `materialize.py:166-170` | — |
| F31 | janitor 는 활성 잡과 예약 잡의 manifest 가 참조하는 blob 을 지우지 않는다 | `janitor.py:779-800` | 워커가 받는 동안 서버의 blob 은 남는다 |
| F32 | 서버의 blob 표와 파일이 어긋난 사고가 있었다(행 6,579개, 2026-09-13) | `CHANGELOG.md:2155-2162` · 커밋 `3f118098` | 워커 캐시는 표를 두지 않고 파일이 정본이다. 읽을 때 sha256 을 다시 본다(결정 641) |
| F33 | 워커 프로토콜은 판 2 다. 등록 응답의 키는 `_register_answer` 가 만든다(`worker_protocol` 포함). 워커 라우트의 정규식은 `tree\|phase\|log\|finish\|artifacts` 를 받는다. 남의 잡에는 403, 끝난 잡에는 409 로 답한다(`_session_job` · `_owned_active`) | `remote_workers.py:94` · `remote_workers.py:893-907` · `server.py:298` · `remote_workers.py:1134-1151` | 새 키와 새 라우트를 여기에 더한다(§4.6) |
| F34 | Rust 워커 `rcmw` 는 넘기기 문서에 모르는 키(`KEYS` 밖)가 있으면 종료 2 로 끝난다. 앞단은 `rcmw --version` 이 자기 판과 같아야 띄운다. 키 벡터와 잠금 시험이 있다 | `rust/rcmw/src/handoff.rs:6-8` · `handoff.rs:15` · `src/remote_ci_monitor/worker_launch.py:211-214` · `tests/vectors/worker/handoff_keys.json` · `tests/test_worker_launch_m5u.py:380-384` | 새 워커 설정 키는 Python 과 Rust 가 같은 PR 에서 받아야 한다(PR5) |
| F35 | 워커 설정은 `WorkerConfig` 다. `data_dir` 의 기본은 `~/.local/share/rcm-worker` 다 | `config.py:525-551` | 캐시를 `<data_dir>/tree-cache/` 에 둔다(§4.7) |
| F36 | 서버 쪽 스냅샷 캐시 설정은 `snapshot_cache` · `_days` · `_max_bytes`(4 GiB) · `_scope` 다 | `config.py:128-131` | 재사용 판정이 `snapshot_cache` 와 `snapshot_cache_scope` 를 본다(§4.1) |

### 3.5 측정값

두 값 모두 아직 재지 않았다.

| M | 잴 것 | 값 | 재는 법 | 쓰는 곳 |
|---|---|---|---|---|
| M1 | 원격 tree 잡의 평균 크기, 같은 워커가 같은 트리를 다시 받는 비율 | `—` | 메인 세션이 운영 DB 의 읽기 사본에서 잰다. `jobs` 가운데 `worker_name IS NOT NULL AND source_json LIKE '%"mode":"tree"%'` 인 행의 `source_json.bytes` 와 같은 `tree_hash` 의 반복 수다(`.claude/skills/_shared/test-server.md` 의 읽기 전용 길) | 설계는 이 값에 기대지 않는다. 워커 캐시를 켤지(Q4) 판단하는 데만 쓴다 |
| M2 | 같은 `join_key` 가 성공 뒤 7일 안에 다시 제출되는 비율 | `—` | 같은 길로 `join_key` 별 `succeeded` 뒤의 재제출 수를 잰다 | Q1 · Q2 를 판단하는 재료다 |

## 4. 설계

소절 제목의 괄호에 그 소절이 따르는 결정 번호를 적었다. 결정마다 오너의 답이 필요한지 추천인지는 §11 에 있다.

### 4.1 재사용 판정 순서(결정 630 · 632 · 637)

제출을 처리하는 순서는 이렇다. 검증과 합류 시도까지는 지금과 같다. 합류하지 못하면 재사용 자격을 본다. 자격이 있으면 후보를 판정한다. 판정이 REUSE 면 재사용 잡으로 답하고 아니면 지금처럼 새 잡을 만든다.

판정하는 곳은 소스 모드마다 다르다.

- tree: `POST /jobs` 는 지금 그대로 `uploading` 잡을 만든다. 판정은 `receive_manifest` 가 한다. manifest 를 검증한 뒤 `manifest_tree_hash(manifest) == job.source.tree_hash` 일 때만 후보를 본다. 다르면 재사용하지 않고 지금처럼 진행하며 서버 로그에 한 줄을 남긴다. 제출을 거절하지는 않는다. 지금의 동작을 바꾸지 않기 위해서다.
- tar 업로드(blob 없이 `PUT /jobs/{id}/tree`)와 `snapshot_cache = false`: 재사용하지 않는다. 내용을 풀지 않고는 해시를 낼 수 없다.
- git_ref: `_submit_git_ref` 가 합류에 실패한 뒤 바로 판정한다. sha 는 서버가 정한 값이다.

재사용 자격은 제출 쪽의 조건이다. 아래 가운데 하나라도 거짓이면 판정하지 않고 돌린다.

- 프리셋에 `[presets.reuse]` 가 있다.
- 본문의 `reuse` 가 거짓이 아니다.
- 본문의 `join` 이 거짓이 아니다.
- 지정 머신이 없다.
- 예약이 없다.
- `keep` 요청이 없다.
- 릴리스 라우트(`via_release_route`)가 아니다.

후보는 저장소에서 찾는다. 아래 조건에 맞는 잡 가운데 `id` 가 가장 큰 것 하나와 그 잡의 `definition` 사건을 읽는다.

- `join_key` 가 같다.
- `COALESCE(display_pool, pool)` 이 요청한 풀과 같다.
- `state IN (succeeded, failed, timed_out, exhausted)` 이다.
- `summary_code` 가 `reused_result` 가 아니다.
- `snapshot_cache_scope = "token"` 인 서버에서는 `requester_name` 이 토큰 이름과 같다.

판정은 순수 함수 `core/reuse.py::reuse_verdict` 가 한다. 아래 표에서 위부터 먼저 맞는 줄이 답이다.

| 순서 | 조건 | 판정 |
|---|---|---|
| 1 | 후보가 없다 | RUN `no_pass` |
| 2 | 후보의 상태가 `succeeded` 가 아니다(판정 난 가장 새 잡이 답, 결정 107 의 본) | RUN `last_verdict_not_passed` |
| 3 | 후보의 `definition` 이 없거나, 충돌이거나, 지금 정의와 다르다 | RUN `definition_changed` |
| 4 | `finished_at < now − max_age_hours`(서버 시계, 원본이 끝난 시각) | RUN `too_old` |
| 5 | 후보의 `fingerprint_hash` 가 None 이다. 또는 원본 머신(`worker_name`, NULL 이면 `@local`)의 지금 보고가 없거나, 그 지문이 None 이거나, 다르다 | RUN `environment_changed` |
| 6 | 그 밖 | REUSE |

판정 코드는 서버 로그에만 남긴다. 재사용하지 않은 이유를 사용자에게 보이는 곳에 새로 내지 않으며 키도 늘리지 않는다. 판정하다가 예외가 나면 RUN 으로 처리하고(fail-closed) 로그를 남긴다.

판정은 트랜잭션 밖에서 하고 재사용 잡은 한 트랜잭션으로 쓴다. 그 사이에 다른 잡이 끝나서 「가장 새 판정」이 바뀔 수 있다. 이 경우는 시험에서 뺐다(§7.1 의 제외 줄, 조건 ②). 그때도 재사용한 결과는 같은 내용 · 정의 · 환경의 진짜 통과다.

### 4.2 실행 정의(결정 635)

`definition_hash(preset, repo_url)` 은 정렬한 JSON `{argv, env, env_passthrough, requires, timeout_seconds, repo, repo_url}` 의 sha256 hex(64자)다. 아래 값은 해시에 넣지 않는다.

- `description` · `expected_seconds` · `concurrency_group` · `priority` · `pool(s)` · `duration_key_inputs` · `retry` · `supersede` · `sample` · `placement`
- `inputs` 스키마. 입력 값은 `join_key` 에 이미 있다.

정의는 프로세스에 넘긴 바로 그 프리셋 객체에서 계산해 기록한다. 로컬은 `Worker.execute` 의 `preset`(`worker.py:672` 뒤)이고 원격은 `_claim_payload`(`remote_workers.py:933`)다. 새 사건 종류 `definition` 으로 남기며 payload 는 `{"hash": "<64 hex>"}` 다.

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

git_ref 제출은 새 저장소 메서드가 `succeeded` 인 잡 행을 바로 넣는다. 요청자의 `cancel_job` 을 담은 `submission` capability 도 같은 트랜잭션에서 넣는다. M5l S8 과 같은 방식이다. 전이는 `succeeded` 하나다.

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

### 4.4 보이는 것(결정 634 · 637)

잡 문서에 키 `reused_from` 을 더한다. `GET /jobs/{id}`, 최근 완료 행, `rcm wait` 와 `rcm run` 의 최종 JSON 이 잡 문서를 싣는다. 값은 `{job_id, requester, ran_on, finished_at}` 이거나 null 이다. 재사용 잡 자신의 `ran_on` 은 null 이다. 돌지 않았기 때문이다(F24).

git_ref 의 `POST /jobs` 응답과 tree 의 manifest 응답은 `state: "succeeded"` 와 `reused_from` 을 싣는다. `joined` 는 `false` 다.

`rcm run` 은 stderr 에 영어 한 줄을 낸다. `--no-wait` 일 때도 같은 줄을 내고 JSON 에 `reused_from` 을 싣는다.

```
reused job #<A>: passed on <ran_on> at <HH:MM>, requested by <label> — run again with --no-reuse
```

`rcm jobs` 와 `rcm top` 의 최근 줄은 `reused #<A>` 를 보인다(render_text).

`rcm logs N` 은 지금 프로세스가 시작하기 전에 끝난 잡에 404 「no log — the job ended before its process started」로 답한다(`server.py:5440-5441`). 같은 분기에서 재사용 잡이면 404 `log_reused` 와 `reused_from` 을 준다. CLI 는 아래 한 줄을 낸다. 종료 코드는 지금의 「로그 없음」과 같다.

```
job #N reused #A's result; its log is job #A's (rcm logs A)
```

알림 훅은 env `RCM_REUSED_FROM` 을 받는다. 값은 원본 잡 번호이고 재사용이 아니면 빈 값이다. 재사용 잡의 알림에서 `RCM_STATE` 는 `succeeded`, `RCM_EXIT_CODE` 는 `0`, `RCM_MACHINE` 은 빈 값이다.

웹은 PR3 에서 최근 완료 행과 잡 상세에 「재사용 · #A」 배지를 단다(EN 「reused · #A」). 배지는 #A 로 가는 링크다. 서버가 문장을 내려보내지 않고 페이지가 `summary_code` 와 `summary_args` 로 그린다(결정 37).

재사용 잡은 `sample = 0` 이라서 표본에 들지 않는다. 실패 창에서도 빠지도록 `WINDOW_EXCLUDED_CODES` 에 `reused_result` 를 더한다.

### 4.5 설정(결정 631 · 636)

프리셋에 `[presets.reuse]` 표를 더한다. 이 표가 없으면 재사용하지 않으며 지금과 같다.

```toml
[[presets]]
name = "gate"
# …
[presets.reuse]          # M11 — 없으면 재사용 안 함(오늘 그대로)
max_age_hours = 168      # 원본이 끝난 때부터. 1 ≤ 값 ≤ retention_days_success × 24
```

아래 경우는 설정 오류다. 서버 시작과 reload 가 프리셋 이름과 키 이름을 찍고 실패한다.

- `reuse` 와 `irreversible` 을 함께 썼다.
- `reuse` 와 `local_only` 를 함께 썼다.
- `reuse` 와 `keep = true` 를 함께 썼다.
- `reuse` 가 있는데 `artifacts` 가 있고 `artifacts_on != "failure"` 다.
- 다른 프리셋의 `checks` 에 그 프리셋의 이름이 있다.
- `[[repos]]` 릴리스 프로파일의 역할 프리셋이다.
- 서버의 `[[probes]]` 가 0개다.
- `max_age_hours` 가 범위 밖이다.

`include` 로 들인 프리셋도 병합한 뒤에 같은 검사를 받는다.

### 4.6 워커 캐시의 서버 쪽(결정 638 · 639)

등록 응답에 `tree_blobs: true` 를 더한다. 키만 더하므로 `worker_protocol` 은 2 그대로다.

새 라우트는 둘이다.

`GET /worker/jobs/{id}/manifest` 는 세션이 있고 자기 활성 잡일 때만 답한다(`_owned_active`). 200 의 본문은 `{files:[{path,mode,size,sha256}], links:[{path,target}]}` 이다. 서버 내부 값인 `missing` 과 `blob_prefix` 는 싣지 않는다. tar 로 올린 잡에는 404 `no_manifest` 로 답한다. git_ref 잡에도 404 로 답하며 문장은 지금의 `/tree` 와 같다.

`POST /worker/jobs/{id}/blobs` 는 본문 `{"sha256": [..]}` 를 받아 200 `application/gzip` tar 로 답한다. 멤버 이름은 sha256 이다. 클라이언트의 `upload_blobs` 가 올리는 tar 와 같은 모양이다. 한도는 둘이다. 요청한 해시의 개수는 manifest 의 고유 해시 수 이하, 합계는 `max_snapshot_bytes` 이하다. 한도를 넘은 요청에 무엇으로 답하는지는 「재료에 없음」이다. 오류는 아래와 같이 답한다.

| 경우 | 답 |
|---|---|
| 요청한 해시가 하나라도 그 잡의 manifest 에 없다 | 400 `blob_not_in_manifest`. 서버에 그 blob 이 있는지와 상관없이 같은 답이다(존재 오라클 없음) |
| 서버에 그 파일이 없다 | 409 `blob_missing`. 지금의 조립 길과 같은 코드다(`materialize.py:261`) |

라우트 정규식(`server.py:298`)에 `manifest|blobs` 를 더한다. `GET /worker/jobs/{id}/tree` 는 그대로 둔다. 옛 워커와 되돌아가기(§4.7)가 이 라우트를 쓴다.

서버는 잡마다 로그 한 줄을 남긴다. 새 JSON 키는 없다.

```
worker tree #N: X of Y bytes sent
```

버린 안은 워커가 가진 해시 목록을 서버에 보내고 서버가 빠진 것만 tar 로 주는 방식이다. 이 방식에서는 서버가 워커의 캐시 목록을 큰 본문으로 받는다. 워커가 manifest 를 받아 스스로 빼는 쪽이 본문이 작고 서버에 상태가 없다.

### 4.7 워커 캐시의 워커 쪽(결정 640 · 641 · 642 · 643)

설정 키는 `tree_cache_max_bytes` 다. worker.toml 에 적거나 env `RCM_WORKER_TREE_CACHE_MAX_BYTES` 로 준다. 기본은 0 이고 0 은 끔이다. 이 기본값은 오너에게 묻는다(⛔ Q4). 0 이 아니면 하한은 64 MiB 다.

캐시는 `<data_dir>/tree-cache/aa/<sha256>` 에 둔다. 표는 두지 않으며 파일이 정본이다(F32).

캐시를 켠 워커가 `tree_blobs: true` 를 말하는 서버에서 tree 잡을 받는 순서는 아래와 같다.

1. manifest 를 받는다.
2. 캐시에 없는 해시를 `POST …/blobs` 로 받는다. 멤버마다 `.part` 에 쓰면서 sha256 을 계산한다. 맞으면 `rename` 하고 다르면 버린다.
3. blob 을 워크스페이스에 복사하면서 sha256 을 다시 계산한다. 다르면 그 blob 을 지우고 한 번 다시 받는다. 하드링크는 쓰지 않는다. 잡이 파일을 고치면 캐시가 깨지기 때문이다.
4. 링크와 모드는 `assemble_plan`(`core/manifest.py:164-181`)과 같은 규칙으로 만든다.

아래 경우에 워커는 지금의 `GET /tree` 로 전체 tar 를 한 번 받는다. 이것이 되돌아가기다. 잡은 실패하지 않는다.

- 서버의 등록 응답에 `tree_blobs` 가 없다.
- manifest 요청이 404 다.
- blobs 요청이 4xx 다(409 `blob_missing` 포함).
- 받은 blob 의 해시가 맞지 않는다.
- 캐시에 쓰다가 OSError 가 난다(디스크 부족 포함).

전체 tar 도 실패하면 지금의 오류(`snapshot_download_failed` · `snapshot_unreachable`)와 같다.

끊김(상태 0 · 503)은 되돌아가기보다 먼저 본다. 지금처럼 `snapshot_unreachable` 이고 잡은 `lost` 가 된다(결정 259).

한도는 자재화가 끝날 때마다 본다. 합계가 한도를 넘으면 mtime 이 오래된 것부터 지워 한도의 90% 로 줄인다. 캐시의 blob 을 쓸 때마다 mtime 을 갱신한다. 레인이 여럿이면 프로세스 안의 잠금 하나로 지우기와 쓰기가 겹치지 않게 한다. 복사가 끝난 blob 은 워크스페이스에 이미 있으므로 캐시에서 지워져도 도는 잡은 안전하다.

`kill -9` 로 반쯤 쓴 파일은 `.part` 로만 남는다. 워커는 시작할 때 `.part` 를 지운다.

Python 워커와 Rust 워커는 같은 곳에 같은 모양으로 캐시를 둔다. 그래서 구현을 바꿔도 캐시를 이어 쓴다. 새 벡터 `tests/vectors/worker/tree_cache.json` 이 두 구현을 잠근다.

넘기기 문서의 키 `tree_cache_max_bytes` 는 Python `worker_launch.HANDOFF_KEYS` 와 Rust `handoff::KEYS` 에 같은 PR(PR5)에서 더한다(F34).

### 4.8 얼리는 계약

아래 계약은 명세가 머지되면 얼린다.

| 종류 | 무엇 | 바뀜 |
|---|---|---|
| `schema_version` | 1 | 그대로. 키 추가: 잡 문서 · 최근 행 `reused_from` |
| DB | v27 | 그대로. 새 사건 종류 `definition`(events 스키마 그대로), 새 요약 코드 `reused_result` |
| `POST /jobs` 요청 | `reuse` (bool, 기본 true) | 추가 |
| `POST /jobs`(git_ref) · `POST /jobs/{id}/tree/manifest` 응답 | `reused_from`, `state: "succeeded"` | 추가 |
| `GET /jobs/{id}/log` | 재사용 잡에 404 `log_reused` + `reused_from` | 추가 |
| 워커 프로토콜 | 2 | 그대로. 등록 응답 `tree_blobs`, 라우트 `GET /worker/jobs/{id}/manifest` · `POST /worker/jobs/{id}/blobs` 추가 |
| 종료 코드 | `rcm wait`/`rcm run` | 그대로(재사용 = `succeeded` = 0) |
| CLI | `rcm run --no-reuse` | 추가. stderr 재사용 줄 |
| 서버 설정 | `[presets.reuse] max_age_hours` | 추가 |
| 워커 설정 | `tree_cache_max_bytes`, env `RCM_WORKER_TREE_CACHE_MAX_BYTES` | 추가 |
| 알림 env | `RCM_REUSED_FROM` | 추가(키는 늘 있고 아니면 빈 값) |
| Rust 넘기기 | `tree_cache_max_bytes` | `handoff::KEYS` 18 → 19 |

## 5. 작업 분할과 병렬

PR0 은 이 명세 PR 이다. `docs/m11-workplan.md` 를 더하고 `PLAN.md` 의 네 곳을 고친다. 머리 인용, 판 번호, 마일스톤 한 줄, 결정 번호 안내다. 같은 날 열린 다른 명세 PR 들도 같은 네 곳을 고친다. 그래서 나중에 머지되는 쪽이 dev 를 받아 양쪽 줄을 모두 남긴다. `docs/m5z-workplan.md` §5 의 규칙이다.

구현은 PR 여섯으로 나눈다. 물결은 함께 짓는 PR 의 묶음이다. lane 칸의 `full` 은 전체 레인이다. 이 레인은 PR 하나가 거치는 검사 절차이고 워커의 레인과는 다른 말이다(`docs/m5z-workplan.md` §1.3). 여섯 모두 full 을 추천하며 오너에게 묻는다(⛔ 레인, 결정 645).

| PR | 브랜치(제안) | 내용 | 시작 조건 | 물결 | 함께 도는 PR | owns | shared | 머지 순서 | lane(추천 · 이유) |
|---|---|---|---|---|---|---|---|---|---|
| PR0 | `docs/m11-share-passed-work-workplan`(이 PR) | 명세 + PLAN.md 네 곳 | — | 0 | — | `docs/m11-workplan.md` | `PLAN.md` | 1 | — (명세 PR) |
| PR1 | `feat/reuse-record-run-definition` | 실행 정의 기록(로컬 · 원격, 사건 `definition`) · 순수 `core/reuse.py`(`definition_hash` · `reuse_verdict` · `reused_from`) · `core/manifest.py` 의 `manifest_tree_hash` | PR0 머지 | 1 | PR4 | `src/remote_ci_monitor/core/reuse.py`(새), `src/remote_ci_monitor/core/manifest.py`, `src/remote_ci_monitor/worker.py`, `tests/test_reuse_definition_m11.py`(새) | `store.py`(사건 상수 · 기록 · 읽기 메서드만), `remote_workers.py`(`_claim_payload` 한 줄), `scripts/mutcheck.py` | 2 | full — claim 과 같은 순간의 쓰기(동시성 · reload) |
| PR2 | `feat/reuse-answer-with-passed-result` | `[presets.reuse]` 설정 · 검사, 후보 질의 · 재사용 잡 트랜잭션, tree(manifest) · git_ref 판정, 잡 JSON `reused_from`, `rcm run --no-reuse` · stderr 줄, `rcm logs` 안내, `rcm jobs` · `top` 표시, 알림 env, 표본 · 실패 창 제외, 문서(설정 · 명령 EN/KO) | PR1 머지 | 2 | PR5 | `src/remote_ci_monitor/config.py`, `src/remote_ci_monitor/core/model.py`, `src/remote_ci_monitor/core/outcome.py`, `src/remote_ci_monitor/core/status.py`, `src/remote_ci_monitor/core/notify.py`, `src/remote_ci_monitor/core/render_text.py`, `src/remote_ci_monitor/client.py`, `src/remote_ci_monitor/cli.py`, `docs/configuration.md`, `docs/commands.md`, `docs/commands.ko.md`, `tests/test_reuse_submit_m11.py`(새), `tests/test_e2e_reuse_m11.py`(새), `tests/test_docs_m11.py`(새), `tests/test_status_schema.py`(`RECENT_KEYS`) | `server.py`(`submit` · `_submit_git_ref` · `receive_manifest` · 로그 라우트), `store.py`(후보 질의 · 재사용 잡 메서드 · `WINDOW_EXCLUDED_CODES`), `PLAN.md`(API 표 · 프리셋 절 · 합류 절 뒤 한 줄), `CHANGELOG.md`, `scripts/mutcheck.py` | 4 | full — 전송 형식(`POST /jobs` · 잡 JSON · 알림 env)과 게이트를 통과시키는 종료 코드 |
| PR3 | `feat/web-reused-badge` | 웹 최근 완료 · 잡 상세의 재사용 배지 · 원본 링크, KO/EN | PR2 머지(키가 dev 에 있어야 한다) | 3 | PR6 | `tests/web/reuse_m11.test.js`(새), `tests/test_web_browser_reuse_m11.py`(새) | `src/remote_ci_monitor/web/app.js`(최근 완료 · 잡 상세 부분), `web/i18n.js`, `web/style.css`, `docs/wireframes/web-queue.html`(재사용 배지 한 줄), `CHANGELOG.md`, `scripts/mutcheck.py` | 6 | full — 웹 화면 |
| PR4 | `feat/worker-tree-routes-for-cached-blobs` | 등록 응답 `tree_blobs`, `GET …/manifest` · `POST …/blobs` 라우트, 보안 검사 | PR0 머지 | 1 | PR1 | `tests/test_worker_tree_routes_m11.py`(새) | `src/remote_ci_monitor/remote_workers.py`(`_register_answer` · 새 메서드 둘), `server.py`(`_WORKER_JOB_RE` server.py:298 와 디스패치), `PLAN.md`(API 표 두 행), `CHANGELOG.md`, `scripts/mutcheck.py` | 3 | full — 워커 프로토콜과 보안(해시로 내용을 읽는 라우트) |
| PR5 | `feat/python-worker-tree-cache` | Python 워커 캐시 · 되돌아가기 · 한도, 워커 설정 키, 넘기기 키(Python + Rust `KEYS`), 공용 벡터, 운영 문서 | PR4 머지 | 2 | PR2 | `src/remote_ci_monitor/remote_worker.py`, `src/remote_ci_monitor/tree_cache.py`(새), `src/remote_ci_monitor/worker_launch.py`, `tests/vectors/worker/tree_cache.json`(새), `tests/test_tree_cache_m11.py`(새), `tests/test_e2e_tree_cache_m11.py`(새), `docs/operating.md` | `config.py`(`WorkerConfig` 한 필드), `client.py`(워커 클라이언트 메서드 둘), `rust/rcmw/src/handoff.rs`(`KEYS` 한 줄 · 받기만), `tests/vectors/worker/handoff_keys.json`, `CHANGELOG.md`, `scripts/mutcheck.py` | 5 | full — 워커 프로토콜 소비 · tar/경로 처리 · `kill -9` |
| PR6 | `feat/rust-worker-tree-cache` | rcmw 캐시(같은 자리 · 같은 규칙), 공용 벡터 통과 | PR5 머지 | 3 | PR3 | `rust/rcmw/src/tree.rs`, `rust/rcmw/src/tree_cache.rs`(새), `rust/rcmw/src/client.rs`, `tests/test_e2e_tree_cache_rust_m11.py`(새) | `rust/rcmw/src/lib.rs`(모듈 한 줄), `CHANGELOG.md`, `scripts/mutcheck.py` | 7 | full — 워커 프로토콜 소비 · tar/경로 처리 · `kill -9` |
| 릴리스 | — | 메인 세션 → dev → main(§8) → 태그. 운영 반영은 오너 | PR1~PR6 머지 | — | — | — | — | 8 | — |

물결 1 은 PR1 과 PR4, 물결 2 는 PR2 와 PR5, 물결 3 은 PR3 과 PR6 이다.

`CHANGELOG.md` 와 `scripts/mutcheck.py` 는 여러 PR 이 더하기만 하는 파일이다(registry · add-only). 부딪치면 나중 PR 이 `git merge origin/dev` 로 dev 를 받아 양쪽을 모두 남긴다. `docs/m5z-workplan.md` §5 의 규칙을 그대로 따른다.

아래 표는 여러 PR 이 함께 고치는 다른 파일이다.

| 파일 | PR1 | PR2 | PR4 | PR5 | 규칙 |
|---|---|---|---|---|---|
| `server.py` | — | `submit`(server.py:4201) · `_submit_git_ref`(:4914) · `receive_manifest`(:4702) · 로그 라우트(:5440-5441) | `_WORKER_JOB_RE`(:298) · 워커 디스패치 | — | 함수가 다르다. PR2 가 PR4 뒤에 머지되며 dev 를 받는다 |
| `store.py` | 사건 상수(:132-138 옆) · 정의 쓰기/읽기 메서드 | 후보 질의 · 재사용 잡 메서드 · `WINDOW_EXCLUDED_CODES`(:86) | — | — | PR2 는 PR1 뒤 |
| `remote_workers.py` | `_claim_payload`(:933) 한 줄 | — | `_register_answer`(:893) · 새 메서드 | — | 함수가 다르다 |
| `config.py` | — | 프리셋 `reuse` 파싱 · 검사(`_PRESET_KEYS` :680) | — | `WorkerConfig`(:525) 한 필드 | 구역이 다르다 |
| `client.py` | — | `submit` 본문 `reuse` | — | 워커 클라이언트 `manifest` · `blobs` 받기 | 구역이 다르다 |
| `PLAN.md` | — | API 표 · 프리셋 · 합류 | API 표 두 행 | — | 줄이 다르다 |

## 6. 진행 체크리스트

의존 칸의 번호는 먼저 끝나야 하는 할 일의 번호다.

| # | 할 일 | PR | 의존 | 상태 |
|---|---|---|---|---|
| 0 | 명세 1판 · `tools/scenario_trace.py docs/m11-workplan.md` | PR0 | — | [ ] |
| 1 | 격리 반박 라운드(HIGH 없을 때까지) · §12 | PR0 | 0 | [ ] |
| 2 | 결정 페이지 Q1~Q4 · 레인 · 답을 §11 에 | PR0 | 1 | [ ] |
| 3 | 마지막 라운드 · 머지 | PR0 | 2 | [ ] |
| 4 | PR1 시험 먼저(SH3 · SH13 · SH31 · SH32 · SH33) · 구현 · 변이 | PR1 | 3 | [ ] |
| 5 | PR4 시험 먼저(SH26 · SH27 · SH44 · SH45 · SH46) · 구현 · 변이 · PLAN API 행 · CHANGELOG | PR4 | 3 | [ ] |
| 6 | PR1 · PR4 머지(아무 순서) | PR1 · PR4 | 4 · 5 | [ ] |
| 7 | PR2 시험 먼저(SH1 · SH2 · SH4~SH12 · SH14~SH23 · SH34~SH41) · 구현 · 변이 · 문서 · CHANGELOG | PR2 | 6 | [ ] |
| 8 | PR2 live lane SH53 · SH54 | PR2 | 7 | [ ] |
| 9 | PR5 시험 먼저(SH24 · SH25 · SH47~SH52) · 구현 · 변이 · 운영 문서 · CHANGELOG | PR5 | 6 | [ ] |
| 10 | PR5 live lane SH55 | PR5 | 9 | [ ] |
| 11 | PR2 · PR5 머지(아무 순서, 나중 것이 dev 를 받는다) | PR2 · PR5 | 8 · 10 | [ ] |
| 12 | PR3 시험 먼저(SH42 · SH43) · 구현 · 변이 · CHANGELOG · 머지 | PR3 | 11 | [ ] |
| 13 | PR6 시험 먼저(SH56 · SH57) · 구현 · 변이 · live lane SH58 · 머지 | PR6 | 11 | [ ] |
| 14 | 릴리스 여부(메인 세션) · dev→main 개인정보 점검(§8) · 태그 | 릴리스 | 12 · 13 | [ ] |
| 15 | 운영 반영(오너, 큐가 빌 때) · 프리셋 · 워커 켜기는 오너 | — | 14 | [ ] |

## 7. 시험 계획

### 7.1 시나리오 표

이 표는 시나리오 작성자가 쓴 표(`P1-1-scenarios.md`, SH1~SH30, `f147530a` 에서 씀)를 바탕으로 만들었다. 설계에 맞춰 SH10 · SH11 · SH20 · SH24 · SH25 · SH27 의 내용을 바꾸거나 나눴고 SH28~SH30 은 뺐다(§12). SH31 부터는 이 명세가 더한 행이다.

워커의 이름은 `build-01` · `build-02`, 요청자의 이름은 `alice@laptop` · `bob@desk`, 풀의 이름은 `linux` 다. A 는 원본 잡이고 B 는 새 제출이다.

<!-- scenario-prefix: SH -->
| ID | 시나리오 | 확인할 결과 | 어디서 | PR |
|---|---|---|---|---|
| SH1 | `[presets.reuse]` 를 켠 프리셋이 같은 입력 · 같은 트리로 #A `succeeded` 이고 유효 기간 안이다. 다른 세션(`bob@desk`)이 같은 것을 `rcm run` 한다 | 종료 0 이고 새 잡 #B 의 `transitions[]` 는 `uploading → succeeded` 뿐이다(`running` 없음, `worker` null) | 통합 | PR2 |
| SH2 | 클라이언트가 #A 의 `tree_hash` 를 주장하고 manifest 는 다른 내용을 보낸다 | #B 는 재사용되지 않고 `queued` 가 되며 응답에 `reused_from` 이 없다 | 통합(서버 라우트) | PR2 |
| SH3 | 같은 작업 트리의 manifest 와 클라이언트 `tree_hash`, 그리고 한 바이트 · 실행 비트 · 파일 이름 · 링크 대상 중 하나만 바꾼 트리 | 같은 트리는 `manifest_tree_hash` 가 클라이언트 값과 같고, 바꾼 넷은 모두 다르다 | 단위 | PR1 |
| SH4 | #A 와 입력 하나만 다르다(`-f scope=fast`) | 재사용되지 않고 새 잡이 `running` 을 거친다 | 통합 | PR2 |
| SH5 | #A 뒤 reload 로 `argv` · `env` · `env_passthrough` · `requires` · `timeout_seconds` · `repo` 중 하나가 바뀐다 / `description` 만 바뀐다 | 앞의 여섯은 새 잡이 돌고, `description` 만 바뀐 경우는 재사용된다 | 통합(reload) | PR2 |
| SH6 | #A 를 낸 머신의 지금 지문이 #A 의 지문과 다르다 / 그 머신의 보고가 없다 / #A 의 지문이 null 이다 | 셋 다 새 잡이 돈다 | 통합 | PR2 |
| SH7 | 같은 키의 실제 실행이 `failed` · `timed_out` · `exhausted` · `cancelled` · `lost` · `expired` 뿐이다 | 새 잡이 돌고 종료 코드는 새 잡의 결과다(앞 실패를 되풀이하지 않는다) | 통합 | PR2 |
| SH8 | #A `succeeded` 뒤에 같은 키의 더 새 `cancelled` 와 `lost` 잡이 있다 | #A 가 재사용된다(`reused_from.job_id` = A) | 통합 | PR2 |
| SH9 | #A 뒤 `--no-reuse` 로 돈 같은 키의 #C 가 `failed` 로 끝났다 | 다음 보통 제출은 재사용되지 않고 새 잡이 돈다 | 통합 | PR2 |
| SH10 | `[presets.reuse]` 를 `irreversible` · `local_only` · `keep = true` · 성공 때 산출물(`artifacts_on = "always"`) · 다른 프리셋의 `checks` 대상 · 릴리스 역할 프리셋에 붙이거나, `[[probes]]` 가 없거나, `max_age_hours` 가 0 또는 `retention_days_success × 24` 초과다 | 서버 시작과 reload 가 프리셋 이름과 키 이름을 찍고 실패한다 | 단위(설정) | PR2 |
| SH11 | `[presets.reuse]` 가 없는 프리셋이 #A `succeeded` 뒤 같은 것을 다시 받는다 | 오늘처럼 새 잡이 `running` 을 거친다 | 통합 | PR2 |
| SH12 | #A 가 재사용 가능한데 `rcm run --no-reuse` 로 낸다 | 새 잡이 돌고 그 결과가 종료 코드이며 #A 는 바뀌지 않는다 | CLI e2e | PR2 |
| SH13 | `max_age_hours = 1` 이고 서버 시계로 #A 의 `finished_at` 이 3599초 전 / 3601초 전이다. 워커 시계는 1시간 틀렸다 | 3599초는 REUSE, 3601초는 RUN `too_old` 이고 워커 시계는 판정에 안 들어간다 | 단위(주입 시계) | PR1 |
| SH14 | #A 실행 뒤 6일에 #B 가 #A 를 재사용했고, #A 뒤 8일에 같은 키를 또 낸다(`max_age_hours = 168`) | 새 잡이 돈다 — #B 는 후보가 아니고 유효 기간은 #A 의 `finished_at` 부터다 | 통합 | PR2 |
| SH15 | 이 판 이전에 끝난 `succeeded` 잡(`definition` 사건 없음)만 있는 DB 에서 같은 것을 낸다 | 새 잡이 돌고 DB 의 `user_version` 은 27, `/api/status` 의 `schema_version` 은 1 이다 | 통합(옛 DB 사본) | PR2 |
| SH16 | `alice@laptop` 의 #A 가 `build-01` 에서 10:00 에 끝났고 `bob@desk` 가 재사용한다 | `rcm run` stderr 한 줄, `--no-wait` JSON, `GET /jobs/B` 셋 모두에 `reused_from` = {job_id A, requester `alice@laptop`, ran_on `build-01`, finished_at}이고 #A 행을 지운 뒤에도 `GET /jobs/B` 의 값은 같다 | CLI · API | PR2 |
| SH17 | `[[notify]]` 훅(환경을 파일로 쓰는 가짜)이 있고 재사용 잡 #B 가 끝난다 | 1초(`POLL_SECONDS`) 안에 훅이 정확히 한 번 불리고 env 는 `RCM_JOB_ID=B` · `RCM_STATE=succeeded` · `RCM_REUSED_FROM=A` 이다 | 통합 + 가짜 훅 | PR2 |
| SH18 | 재사용 잡을 `rcm run --no-wait` 로 만들고 나중에 `rcm wait --job B` 한다 | 첫 조회에서 종료 0 이고 `--json` 의 `state` 는 `succeeded` 다 | CLI e2e | PR2 |
| SH19 | `reuse` 키를 모르는 옛 클라이언트 요청 모양(본문에 `reuse` 없음, manifest 응답의 새 키를 읽지 않음)이 재사용 가능한 트리를 낸다 | `upload failed` 없이 종료 0 으로 끝난다 | 통합(옛 요청 재생) | PR2 |
| SH20 | 재사용 가능한 프리셋에 `rcm run --keep` 로 낸다 | 재사용하지 않고 새 잡이 돈다 | 통합 | PR2 |
| SH21 | 두 세션이 같은 키를 동시에 낸다 — 통과 이력이 없을 때 / 있을 때 | 없으면 잡 하나에 둘째가 `joined: true`(오늘 그대로), 있으면 `running` 을 거친 잡이 0 개이고 두 제출 모두 종료 0 이다 | 통합(스레드 둘, 순서 주입) | PR2 |
| SH22 | 재사용 잡 50개가 쌓인 뒤 그 프리셋의 추정을 본다 | `/api/status` 의 `estimate.expected_seconds` 와 `sample_count` 가 재사용 전과 같다 | 단위 · 통합 | PR2 |
| SH23 | 재사용 잡에 `rcm jobs` · `rcm top` · `rcm logs B` · `rcm cancel B` · `rcm bump B` · `rcm keep B` · `rcm artifacts B` · `/api/status` 최근 완료를 부른다 | 500 · traceback 이 없고, `rcm logs B` 는 `#A` 를 말하며 cancel · bump · keep 은 오늘의 끝난 잡 답과 같다 | CLI · API | PR2 |
| SH24 | Python 워커(캐시 켬)가 같은 트리의 두 번째 잡 / 파일 하나만 바뀐 트리의 잡을 집는다 | 서버가 그 잡에 보낸 본문 바이트가 둘째는 manifest 크기 + 1 KiB 이하, 바뀐 쪽은 manifest + 바뀐 파일 크기 + 1 KiB 이하이고, 워크스페이스 모든 파일의 sha256 이 manifest 와 같다 | e2e 두 프로세스 | PR5 |
| SH25 | 캐시의 blob 하나를 비트 하나 바꿔 두고 그 blob 을 쓰는 잡이 온다 | 워크스페이스의 그 파일 sha256 이 manifest 와 같고(다시 받음) 잡은 `succeeded` 다 | 단위 + e2e | PR5 |
| SH26 | 워커가 자기 잡 manifest 에 없는 해시를 `POST …/blobs` 로 묻는다(서버에 있는 해시 / 없는 해시), 그리고 남의 세션 · 남의 잡 번호로 묻는다 | 앞의 둘은 같은 400 `blob_not_in_manifest`, 뒤의 둘은 403 이고 어느 쪽도 본문에 blob 바이트가 없다 | 통합(라우트) | PR4 |
| SH27 | 새 서버에 오늘의 워커(`tree_blobs` 를 모름)가 붙어 tree 잡을 돈다 | `GET /worker/jobs/{id}/tree` 로 오늘과 같은 tar 를 받아 `succeeded` 다 | e2e | PR4 |
| SH31 | 로컬 레인이 잡을 claim 한 뒤 `execute` 가 프리셋을 읽기 전에 reload 가 `argv` 를 바꾼다 | 그 잡의 `definition` 사건 값은 실제로 띄운 `argv` 의 정의 해시다 | 단위(주입 reload) | PR1 |
| SH32 | 같은 원격 잡의 claim 응답이 두 번 만들어지고 그 사이 reload 가 `argv` 를 바꾼다 | 그 잡의 정의 읽기는 None(충돌)이고 `reuse_verdict` 는 RUN `definition_changed` 다 | 단위 | PR1 |
| SH33 | `definition_hash` 에 `description` · `expected_seconds` · `concurrency_group` 만 다른 프리셋 / `argv` · `env` · `env_passthrough` · `requires` · `timeout_seconds` · `repo` · repo url 중 하나만 다른 프리셋 | 앞은 같은 해시, 뒤의 일곱은 모두 다른 해시다 | 단위 | PR1 |
| SH34 | `snapshot_cache_scope = "token"` 서버에서 `bob@desk` 가 `alice@laptop` 의 통과 #A 와 같은 것을 낸다 | 새 잡이 돈다(같은 요청자의 통과만 쓴다) | 통합 | PR2 |
| SH35 | 재사용 가능한데 `--machine build-01` · `--at` 예약 · 릴리스 라우트 · `--no-join` 으로 낸다 | 넷 다 재사용하지 않는다(새 잡 또는 예약 잡이 선다) | 통합 | PR2 |
| SH36 | `supersede = "all"` 프리셋에서 같은 브랜치의 대기 잡 #W 가 있고 새 제출이 재사용된다 | #W 는 `queued` 그대로다 | 통합 | PR2 |
| SH37 | git_ref 프리셋이 같은 sha 로 #A `succeeded` 이고 다른 ref 이름(같은 커밋)으로 다시 낸다 | `POST /jobs` 응답이 `state: "succeeded"` 와 `reused_from.job_id` = A 이고 종료 0 이다 | 통합(로컬 bare 레포) | PR2 |
| SH38 | 재사용 가능한 트리를 `rcm run --no-cache`(tar 업로드)로 낸다 | 재사용하지 않고 새 잡이 돈다 | CLI e2e | PR2 |
| SH39 | 서버를 다시 띄운 직후, #A 를 낸 워커가 아직 능력 보고를 다시 하지 않았을 때 같은 것을 낸다 | 새 잡이 돈다(지문을 모르면 맞추지 않는다) | 통합(재시작) | PR2 |
| SH40 | #A 와 같은 풀 `default` 의 통과만 있고 `--pool linux` 로 낸다 | 새 잡이 돈다 | 통합 | PR2 |
| SH41 | 같은 키에 `failed` 잡 3개(이름 `t1`)가 있고 재사용 잡 20개가 그 뒤에 쌓인 다음 또 `failed` 잡이 `t1` 을 지목한다 | 그 잡의 `failures[]` 의 `window` 에 재사용 잡이 세지 않는다(`verdict` 가 재사용 전과 같다) | 통합 | PR2 |
| SH42 | 웹 최근 완료에 재사용 잡 #B(원본 #A)가 있다 — 한국어 · 영어, 390px | 그 행에 「재사용 · #A」(EN `reused · #A`) 배지가 보이고 #A 의 잡 화면으로 가는 링크다 | 브라우저(CDP) | PR3 |
| SH43 | 웹 순수 함수에 `summary_code` 가 `reused_result` 가 아닌 끝난 잡(`superseded` 포함)을 넣는다 | 배지 HTML 이 빈 문자열이다 | 웹 단위 | PR3 |
| SH44 | tar 로 올린 잡(manifest 없음)에 워커가 `GET …/manifest` 를 부른다 | 404 `no_manifest` 이고 같은 잡의 `GET …/tree` 는 200 이다 | 통합(라우트) | PR4 |
| SH45 | 워커가 등록한다 | 응답에 `tree_blobs: true` 와 `worker_protocol: 2` 가 있다 | 통합 | PR4 |
| SH46 | 서버 blob 파일이 사라진 해시를 `POST …/blobs` 로 묻는다 | 409 `blob_missing` 이고 서버 로그에 그 잡 번호가 남는다 | 통합(라우트) | PR4 |
| SH47 | 캐시 합계가 한도를 넘게 되는 잡이 끝난다 | 캐시 합계가 한도의 90% 이하가 되고 지워진 것은 mtime 이 가장 오래된 것부터다 | 단위 | PR5 |
| SH48 | 캐시에 쓰다 `OSError(ENOSPC)` 가 난다(주입) | 워커가 `GET …/tree` 전체로 되돌아가 잡이 `succeeded` 이고 워크스페이스가 manifest 와 같다 | 단위 + e2e | PR5 |
| SH49 | 캐시를 켠 새 Python 워커가 `tree_blobs` 를 말하지 않는 서버(옛 판 대역)에 붙는다 | `GET …/tree` 로 받아 `succeeded` 이고 `…/manifest` 요청이 0 번이다 | e2e(대역 서버) | PR5 |
| SH50 | `tree_cache_max_bytes` 를 안 적은 워커(기본) | `tree-cache/` 폴더가 생기지 않고 `…/manifest` 요청이 0 번이다 | 단위 | PR5 |
| SH51 | `POST …/blobs` 응답의 멤버 하나가 이름(sha256)과 내용이 다르다(대역 서버) | 그 blob 은 캐시에 남지 않고 워커는 전체 tar 로 되돌아가 `succeeded` 다 | 단위(대역) | PR5 |
| SH52 | `tree_cache_max_bytes` 가 든 넘기기 문서로 `rcmw run` 을 띄운다 | 종료 2(모르는 키)가 아니고 워커가 등록한다 | 통합(cargo 있을 때) | PR5 |
| SH53 | 실패하는 가짜 프리셋(`sh -c 'exit 1'`, 재사용 켬)으로 #A 가 `failed` 인 뒤 같은 것을 다시 낸다 | 새 잡이 돌고 `rcm run` 종료 1 이다 | live lane · a job's exit code (live) | PR2 |
| SH54 | 성공하는 가짜 프리셋으로 #A 뒤 같은 트리를 `rcm run --no-wait` 로 내고 `rcm wait --job B` 한다 | `rcm wait` 종료 0, `state` `succeeded`, `reused_from.job_id` = A | live lane · `--no-wait`, then `rcm wait` (live) | PR2 |
| SH55 | Python 워커가 blob 을 받는 도중 `kill -9` 하고 다시 띄워 같은 트리의 잡을 돈다 | 잡이 `succeeded` 이고 워크스페이스 모든 파일의 sha256 이 manifest 와 같다 | live lane · kill -9 the worker (live) | PR5 |
| SH56 | Rust 워커(캐시 켬)가 SH24 와 같은 두 잡을 집는다 | SH24 와 같은 바이트 상한을 지키고 워크스페이스 sha256 이 manifest 와 같다 | e2e(cargo) | PR6 |
| SH57 | Python 워커가 채운 `tree-cache/` 를 그대로 두고 같은 `data_dir` 의 워커를 Rust 로 바꿔 같은 트리를 돈다(공용 벡터 포함) | Rust 가 그 캐시를 써서 둘째 잡의 바이트가 manifest + 1 KiB 이하이고 벡터의 모든 경우가 Python 과 같은 판정이다 | 단위(벡터) + e2e | PR6 |
| SH58 | Rust 워커가 blob 을 받는 도중 `kill -9` 하고 다시 띄워 같은 트리의 잡을 돈다 | 잡이 `succeeded` 이고 워크스페이스 모든 파일의 sha256 이 manifest 와 같다 | live lane · kill -9 the worker (live) | PR6 |

Excluded (rare): 서버 재시작과 워커 디스크 가득이 같은 순간 · ① · `git log --grep` 「disk full · ENOSPC」 4건은 모두 다른 자리(pairing 키 쓰기 · outbox · rcmw 캐시 쓰기), 이 조합 0건

Excluded (rare): 재사용 판정(트랜잭션 밖)과 쓰기 사이에 같은 키의 다른 잡이 `failed` 로 끝나 「가장 새 판정」이 바뀜 · ② · 결과는 같은 내용 · 정의 · 환경의 진짜 통과라 거짓 초록이 아니다 · 보고 0건

Excluded (rare): 워커가 blob 을 받는 사이 janitor 가 그 blob 을 지움 · ③ · 활성 잡 manifest 의 blob 은 지우지 않는다(janitor.py:779-800); 갈라짐 사고(CHANGELOG.md:2155)는 표와 파일 사이의 일이고 SH46 이 그 결과(409 → 되돌아가기)를 덮는다

Live lane cut (limit): 없음(PR2 둘 · PR5 하나 · PR6 하나).

### 7.2 더할 변이(`scripts/mutcheck.py`)

| 이름 | 바꾸는 것 | 빨개질 행 | PR |
|---|---|---|---|
| `reuse-ignores-newest-failure` | `reuse_verdict` 가 실패 판정을 건너뛰고 더 오래된 통과를 고른다 | SH9 | PR1 |
| `reuse-age-unchecked` | `too_old` 검사를 뺀다 | SH13 | PR1 |
| `reuse-definition-from-claim-table` | 정의를 실제 프리셋이 아니라 claim 때 표에서 쓴다 | SH31 | PR1 |
| `manifest-hash-ignores-mode` | `manifest_tree_hash` 가 실행 비트를 버린다 | SH3 | PR1 |
| `reuse-trusts-claimed-hash` | `receive_manifest` 가 다시 계산한 해시를 견주지 않는다 | SH2 | PR2 |
| `reuse-fingerprint-unchecked` | 지금 지문 비교를 뺀다 | SH6 | PR2 |
| `reuse-candidates-include-reused` | 후보 질의에서 `reused_result` 제외를 뺀다 | SH14 | PR2 |
| `reused-job-counted-as-sample` | 재사용 잡을 `sample = 1` 로 쓴다 | SH22 | PR2 |
| `reused-job-in-failure-window` | `WINDOW_EXCLUDED_CODES` 에서 `reused_result` 를 뺀다 | SH41 | PR2 |
| `reuse-supersedes` | 재사용 뒤 `_supersede_after_queue` 를 부른다 | SH36 | PR2 |
| `reuse-token-scope-ignored` | token 범위에서 요청자 조건을 뺀다 | SH34 | PR2 |
| `blobs-route-skips-manifest-check` | `…/blobs` 가 manifest 소속을 보지 않는다 | SH26 | PR4 |
| `tree-cache-no-verify-on-write` | 받은 blob 의 sha256 을 보지 않고 넣는다 | SH51 | PR5 |
| `tree-cache-no-verify-on-copy` | 워크스페이스로 복사할 때 sha256 을 보지 않는다 | SH25 | PR5 |
| `tree-cache-evicts-newest` | 지우기 순서를 뒤집는다 | SH47 | PR5 |
| `rs-tree-cache-no-verify` | Rust 캐시가 복사할 때 sha256 을 보지 않는다 | SH57 | PR6 |

### 7.3 원칙

- 워커 라우트는 실제 서버와 실제 워커, 곧 두 프로세스로 잠근다(SH24 · SH27 · SH49 · SH56). 메모리 「Locked key sets hide bugs」를 따른 것이다. 키 집합 잠금(`RECENT_KEYS`)은 PR2 가 고친다. 다만 그것만으로 덮었다고 하지 않는다.
- 운영 빌드 머신에서 도는 e2e 는 자기 `data_dir` 과 빈 포트를 쓰고 mDNS 광고를 끈다. `data_dir` 은 지금 시험이 쓰는 `tmp_path` 그대로다. 메모리 「Test server data_dir must not be under /tmp」는 다른 프로젝트의 프리셋에 해당하는 이야기라서 rcm 시험에는 적용하지 않는다.

## 8. 개인정보 점검

이 마일스톤은 main 릴리스로 끝난다. 다른 레포에서 가져온 내용은 없다.

- 이 명세와 시험, 문서에는 `build-01` · `build-02` · `alice@laptop` · `bob@desk` · `linux` · `gate` 라는 이름만 쓴다. 이미 레포에 있는 `rcm-ci` 는 이 레포 자신의 CI 를 말할 때만 쓴다(F25).
- dev 에서 main 으로 가는 PR 을 열기 전의 점검은 메인 세션의 절차대로 한다. 레포 밖 패턴 파일, gitleaks, 커밋 이메일을 본다.

## 9. 위험

| # | 위험 | 막는 것 |
|---|---|---|
| R1 | 거짓 초록: 내용이 다른데 재사용 | 서버가 manifest 로 해시를 다시 계산(결정 632, SH2) · tar 업로드는 재사용 없음(SH38) |
| R2 | 거짓 초록: 정의가 바뀌었는데 재사용 | 실제로 넘긴 프리셋에서 정의를 기록, 충돌이면 후보 아님(결정 635, SH5 · SH31 · SH32) |
| R3 | 거짓 초록: 도구가 바뀌었는데 재사용 | 원본 머신의 지금 지문과 같을 때만, 모르면 돌림(결정 633, SH6 · SH39). 프로브 0개 서버는 켤 수 없음(SH10) |
| R4 | 부수효과 있는 프리셋이 건너뛰어짐(상태 올리기 · 배포) | 프리셋이 켤 때만 · 표식 · 원격 금지 · 보관 · 릴리스 역할은 설정 오류(결정 631, SH10 · SH11). `rcm-ci` 는 켜지 않는다(F25) |
| R5 | 재사용 잡이 추정 · 실패 판정을 흐림 | `sample = 0` · `started_at NULL` · 실패 창 제외(SH22 · SH41) |
| R6 | 재사용이 존재 오라클이 됨 | token 범위 서버는 같은 요청자만(SH34) · blobs 라우트는 manifest 안만, 같은 답(SH26) |
| R7 | 합류는 여전히 주장한 해시를 믿는다 | 바꾸지 않는다 — 합류는 실제로 돌 잡에 붙어 거짓 초록을 만들지 않는다(§2.2). 기록만 |
| R8 | 워커 캐시가 깨져 틀린 워크스페이스로 돈다(거짓 초록 · 거짓 빨강) | 쓸 때 · 복사할 때 sha256(SH25 · SH51) · `.part` + rename · 복사(하드링크 아님) · `kill -9` live(SH55 · SH58) |
| R9 | 워커 디스크가 캐시로 찬다 | 기본 끔(Q4) · 한도와 오래된 것부터 지우기(SH47) · 쓰기 실패는 되돌아가기(SH48) |
| R10 | 새 Python 앞단 + 옛 rcmw 가 넘기기 키로 종료 2 | 앞단은 같은 판 rcmw 만 띄운다(worker_launch.py:211-214) · 키는 PR5 에서 두 쪽 함께(SH52) |
| R11 | 원본 행이 metadata 보존으로 지워져 `reused_from` 이 빈다 | 값을 재사용 잡의 `summary_args` 에 복사(SH16) |
| R12 | 두 명세 PR(M7 · M8~M12)과 `PLAN.md` 같은 줄 충돌 | m5z §5 의 규칙: 나중 머지가 dev 를 받아 둘 다 남긴다 |

## 10. 요청서에 돌려줄 것 · 다른 묶음과 만나는 곳

돌려줄 것은 없다. 이 요청은 오너의 말이고 요청 문서가 따로 없다.

다른 묶음과 만나는 곳은 넷이다.

- M7(결정 520~545): 이 명세를 쓴 리드는 M7 의 재료를 읽지 않았다. M11 쪽에서 말할 수 있는 것은 셋이다. 첫째로 M11 은 배치 입력을 더하지 않는다. 둘째로 재사용 제출은 큐에 들지 않으므로 M7 의 판정 기록에 남지 않는다. 셋째는 워커가 잰 단계 시각이다. 재전송 뒤에 `as_received` 가 틀어지는 것을 고치는 일이고 이것이 M7 에 필요한지는 M7 이 정한다. 이 질문은 questions 의 EXTERNAL 로 넘긴다.
- M12: 재사용 배지는 M11 의 PR3 이 최근 완료와 잡 상세에만 단다. 워커별 큐 화면에서 재사용을 어떻게 보일지는 M12 가 정한다.
- M5z: 지운 머신의 통과는 그 머신의 보고가 없으므로 따로 손대지 않아도 재사용되지 않는다(결정 633).
- M9(메인 교체): 복원한 DB 의 통과는 새 메인에서 원본 머신이 다시 보고하고 지문이 같을 때만 재사용된다(결정 633 그대로). 로컬 레인의 통과(`@local`)는 새 메인의 로컬 지문과 견준다. 프로브 결과가 같으면 재사용된다. M9 가 다르게 원하면 그쪽 명세가 정한다.

## 11. 결정 표

「오너 확인」 칸의 「⛔」는 오너의 답이 필요한데 아직 받지 못한 결정이다. 옆의 Q 번호는 §1.4 에 모은 오너 질문의 번호다. 「추천」은 오너에게 묻지 않고 이 명세가 권하는 값이며 오너가 정한 것이 아니다. 답을 받으면 이 표에 적는다(§6 의 2번).

| # | 항목 | 정한 것 | 오너 확인 | 요청과 다름 |
|---|---|---|---|---|
| 630 | 재사용을 켜는 자리 | 프리셋의 `[presets.reuse]` 가 있을 때만. 서버 전체 스위치 없음. 버린 안: 서버 기본 켬 · 클라이언트가 켬 | ⛔ Q1 | 요청에 켜고 끄는 말 없음 — 기본 끔 |
| 631 | 켤 수 없는 프리셋 | `irreversible` · `local_only` · `keep` · 성공 때 산출물 · 점검 대상 · 릴리스 역할 · 프로브 0개 서버 → 설정 오류. 버린 안: 조용히 무시 | 추천 | — |
| 632 | 같은 내용의 판정 | tree 는 서버가 manifest 로 `tree_hash` 를 다시 계산해 주장과 같을 때만, tar 업로드는 없음, git_ref 는 서버가 정한 sha. 합류는 바꾸지 않음. 버린 안: `POST /jobs` 에서 주장 해시로 판정 | 추천 | — |
| 633 | 같은 환경의 판정 | 원본 잡의 `fingerprint_hash` 가 원본 머신의 지금 보고 지문과 같을 때만. 모르면 돌림. 버린 안: 지금 가능한 아무 머신과 견줌 · 지문 무시 | 추천 | — |
| 634 | 재사용의 모양 | 제출마다 새 잡 행 `succeeded`, `summary_code = reused_result`, `summary_args` 에 원본 사실 복사, `started_at` null, `sample = 0`, 알림 한 번, `reused_from` 키, `RCM_REUSED_FROM`, 로그는 원본 안내. DB v27 그대로. 버린 안: 원본 번호 돌려주기 · 새 열 | 추천 | — |
| 635 | 실행 정의 | argv · env · env_passthrough · requires · timeout_seconds · repo · repo url 의 해시를, 실제로 넘긴 프리셋에서 사건 `definition` 으로. 충돌이면 후보 아님. 버린 안: claim 때 표 · 새 열 · 워커 보고 | 추천 | — |
| 636 | 유효 기간 | `max_age_hours` 기본 168, 원본 `finished_at` 부터 서버 시계, 상한 `retention_days_success × 24`. 재사용은 기간을 늘리지 않는다 | ⛔ Q2 | 요청에 정의 없음 |
| 637 | 제외 · 강제 재실행 · 범위 | `--no-reuse` · `--no-join` · `--machine` · `--at` · `--keep` · 릴리스 라우트 · 반복 다음 시도는 재사용 안 함. 다른 풀 안 씀. token 범위는 같은 요청자만. 재사용 잡은 supersede 안 함. 판정 난 가장 새 실제 실행이 답 | 추천 | 작성자 추천(supersede 함)과 다름 |
| 638 | 워커 캐시 라우트 | `GET /worker/jobs/{id}/manifest` · `POST /worker/jobs/{id}/blobs`, manifest 안의 해시만, 같은 400. `/tree` 유지 | 추천 | — |
| 639 | 프로토콜 | 판 2 그대로, 등록 응답 `tree_blobs: true` 로 알림. 옛 워커 · 옛 서버는 `/tree` | 추천 | — |
| 640 | 워커 캐시 켜기 | `tree_cache_max_bytes` 기본 0(끔), 하한 64 MiB | ⛔ Q4 | 요청은 「유기적으로」 — 기본 끔 |
| 641 | 캐시 무결성 | 표 없이 파일이 정본, 쓸 때 · 복사할 때 sha256, `.part` + rename, 복사(하드링크 아님), 시작 때 `.part` 정리 | 추천 | — |
| 642 | 되돌아가기 | 캐시 길의 어떤 실패도 `/tree` 한 번으로, 끊김은 오늘처럼 `lost` | 추천 | — |
| 643 | 두 구현 | Python · Rust 같은 자리 · 같은 모양 · 공용 벡터, 넘기기 키는 PR5 에서 두 쪽 | 추천 | — |
| 644 | (c) 정보 공유 | M11 은 새 사실 저장소를 만들지 않는다. 이미 있는 것: 호스트별 소요 · 단계 중앙값, 실패 이름 판정. 배치에 쓰는 것은 M7 | ⛔ Q3 | 좁힘 — 요구 12 의 「그런 정보들까지 주고받아서」 |
| 645 | PR 분할 · 레인 | PR1~PR6, 물결 1(PR1 · PR4) · 2(PR2 · PR5) · 3(PR3 · PR6), 모두 full | ⛔ 레인 | — |
| 646 | 이 레포 rcm-ci | 재사용을 켜지 않는다. ci_plan 은 그대로 | 추천 | — |

## 12. 격리 반박에서 바뀐 것

격리 반박 라운드는 아직 돌지 않았다. 라운드를 돌면 바뀐 것을 이 절에 적는다. 아래는 라운드 전에 시나리오 작성자의 표에서 빼거나 바꾼 행이다.

뺀 행은 셋이다.

| 작성자 행 | 내용 | 뺀 까닭 |
|---|---|---|
| SH28 | 워커가 잰 단계 시간(재전송 뒤) | (c) 를 M11 에서 만들지 않는다(결정 644, ⛔ Q3). Q3 의 답이 「만든다」면 되살린다 |
| SH29 | 흔들린 시험 후보를 모아 둠 | 실패 이름 판정 `intermittent` 가 이미 있다(`core/failures.py:38-49`). 새로 보이는 곳을 만들지 않는 까닭은 Q3 과 같다 |
| SH30 | 사실을 못 보내는 옛 워커의 null | 같은 이유 |

바꾼 행은 여섯이다.

| 작성자 행 | 바꾼 것 |
|---|---|
| SH10 | 설정 오류로 바꿨다 |
| SH11 | 기본 끔으로 바꿨다(가짜 gh 대신) |
| SH20 | `--keep` 제출로 바꿨다 |
| SH24 | SH24 · SH56 으로 나눴다 |
| SH25 | SH25 · SH47 · SH48 로 나눴다 |
| SH27 | SH27 · SH49 로 나눴다 |

## 13. 구현하며 바뀐 것 (Changed while implementing)
