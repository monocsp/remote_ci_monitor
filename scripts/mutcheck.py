#!/usr/bin/env python3
"""뮤테이션 확인 — 테스트가 실제로 빨개지는지 본다(PLAN.md 「테스트·품질」).

`src/` · `tests/` · `tools/` · `examples/` · `pyproject.toml` 등(`_run_in_copy`)을 임시 디렉터리에
복사하고 변이 하나를 넣은 뒤 그 복사본에서 pytest 를 돌린다. **pytest 가 실패해야 통과**다. 원본은
건드리지 않는다. 변이 패턴을 못 찾으면 그 자체로 실패다(코드가 바뀌어 감시가 풀린 것).

Rust 변이(M5u 결정 372)는 같은 사본에 `rust/`(대상 폴더 `target/` 은 빼고)를 넣는다.
`runner="cargo"` 면 `cargo test --locked -- <tests…>`(필터)를 돌리고, 대조군에서 고른 시험이
0개면 실패다. `.rs` 를 바꾸는 변이는 먼저 사본이 컴파일되는지 본다 — 컴파일 오류로 빨간 것은
감지가 아니다. 컴파일 확인은 `cargo test --locked --no-run` 이고, 이어지는 `cargo test` 는 그
산출물을 다시 컴파일하지 않고 쓴다. 릴리스 빌드는 pytest 러너의 `.rs` 변이만 본다. 그 시험들이
릴리스 바이너리를 쓰기 때문이다(`rust_compile_problem`).

cargo 의 대상 폴더(`CARGO_TARGET_DIR`)는 동시에 도는 자리(`-j` 의 일꾼)마다 하나이고 사본 밖에
있다(`CargoSlots`). 한 자리의 다음 변이가 그 폴더를 다시 쓰므로 의존 크레이트는 자리마다 한 번만
컴파일한다. 두 변이가 한 폴더를 동시에 쓰지는 않는다: 병렬 변이가 한 폴더의
`release/rcmw` 를 서로 덮어쓰면 다른 변이의 바이너리를 시험하게 된다. 사본은 원본의 mtime 을
가져오므로 cargo 가 앞 변이의 빌드를 「새것」으로 읽지 않게 사본의 `rust/` mtime 을 지금으로
바꾼다(`fresh_rust_sources`). 터진 변이의 폴더는 다시 쓰지 않는다. 자리 폴더는 실행이 끝나면
(실패 · 예외 · Ctrl-C 포함) 지운다. `--keep` 이 남기는 사본에는 대상 폴더가 없다.

변이 목록(개수는 `MUTANTS` 가 정본이다 — 문서의 숫자는 머지마다 썩는다):
  M5z PR2 — 셋: 못 센 프리셋 수를 0 으로 실음(`server.py`) · 웹이 null 과 없는 키를 0 처럼 그림 ·
     빈 풀의 줄을 「다른 그룹에서 작업이 기다립니다」의 근거로 씀(`web/app.js`, 뒤의 것은 Chrome 이
     있어야 돈다)
  dev-lite CS — `mc-*` 여덟. 다섯은 cargo 대상 폴더를 자리마다 하나 두는 규칙을 하나씩 깬다(사본의
     mtime 을 그대로 둠 · 한 폴더를 동시에 둘이 씀 · 터진 변이의 폴더를 다시 씀 · 자리 폴더를
     안 지움 · Ctrl-C 뒤 줄 선 변이를 돌림, `tests/test_mutcheck_cargo_slots.py`). 셋은 `.rs`
     변이의 컴파일 확인을 깬다(cargo 러너도 릴리스 빌드 · pytest 러너가 릴리스 빌드를 안 봄 ·
     컴파일 오류를 「잡힘」으로 셈)
  dev-lite OP — `op-machines-*` 넷: 다른 풀 프리셋을 다시 「보고 없음」으로 보임 · 옛 보고의
     판정까지 other_pool 로 덮음 · `pools` 를 안 봄 · 짧은 글이 코드 그대로
     (`capabilities.py` · `core/render_text.py`, 2026-11-29 운영 mac2-worker 31개 중 21개)
  M5u PR1 — `m5u-golden-allows-any-key`: 워커 골든 대조가 키 모양을 안 봄 ·
     `m5u-recorder-keeps-large-body`: 요청 녹화기가 64 KiB 넘는 본문도 든다
     (`tests/worker_golden.py` · `tests/request_recorder.py`, `docs/m5u-workplan.md` §7.6).
     P3 지적의 열하나 —녹화기가 바이트를 바꿈 · 비 ASCII 길이, 개인정보 검사의 고정 낱말, 로그
     단언 스캐너, `--check` 의 디스크 · 자리표 꼴, finish 수 · 세션 차례, 안쪽 dict · 큰 본문 줄,
     `--record` 의 개인정보 검사(`m5u-recorder-*` · `m5u-private-*` · `m5u-log-scan-*` ·
     `m5u-check-*` · `m5u-disk-*` · `m5u-golden-*` · `m5u-record-*`)
  M5u PR2 —`rs-supervisor-*` 다섯: Python 감독자 변이 다섯(`supervisor-*`)의 Rust 짝
     (`rust/rcmw/src/supervise.rs`, `docs/m5u-workplan.md` §7.5) +
     `m5u-version-lock-skips-cargo-lock`(버전 글 잠금이 `Cargo.lock` 을 안 봄) ·
     `m5u-require-rust-ignored`(`RCM_REQUIRE_RUST=1` 인데 cargo 없음을 skip 으로,
     `tests/rust_tool.py`) (§7.6)
  M5u PR2 P6-1 — 엣지 감사 G1~G5 와 P3 1라운드 지적: `rs-supervisor-*` 열셋(SIGCHLD · 그룹
     우두머리 · 유예 하한 둘 · 취소의 SIGTERM · `ps` 실패 셋 · `terminated` 가지 · 빠진 cargo
     시험 · 모르는 상태 · fd 목록 · 시계)과 `m5u-*` 넷(cargo 대상 폴더 · 고정 툴체인 밖의
     cargo · 빌드 보고 · `slow` 표식)
  M5u PR3 — `rs-*` 마흔셋: Python 러너 변이 18개와 세션 · 신원 · 디스크 파일 변이 24개의 Rust
     짝, 그리고 `supervisor-not-isolated`(n/a) 자리의 `rs-supervisor-env-leaks`
     (`rust/rcmw/src/runner.rs` · `tools.rs` · `ident.rs` · `session.rs` · `outbox.rs` ·
     `chunk.rs`, `docs/m5u-workplan.md` §7.5 · `tests/test_rust_runner_m5u.py` RW27)
  M5t-c PR1 —`pair-*` · `reject-mac-*` 스물일곱: hello · 교환 · 짝짓기 창 · `pair.key` 수명 주기 ·
     거절 MAC 의 검사를 하나씩 지운다(`core/pairing.py` · `pairing.py` · `server.py` · `store.py`,
     `docs/m5tc-workplan.md` §7 「변이」 · `tests/test_pairing_*.py`)
  M5t-c PR2 — 열둘: `register-*` 여섯(`register-pool-check-skipped` · `register-proof-skipped` ·
     `register-proof-unbound-session` · `register-challenge-mac-skipped` ·
     `register-challenge-burned-before-mac` · `register-addr-first-compared`), `spec-*` 셋
     (`spec-null-pool-unfiltered` · `spec-bound-pool-follows-query` ·
     `spec-query-before-registered-pool`), `pair-challenge-reusable` ·
     `pair-challenge-burn-unlocked`, `worker-spec-pool-query-dropped`: 등록 증명 · 쓴 챌린지(동시
     등록 포함) · 묶인 풀 검사 · `/worker/spec` 풀 거르기와 그 순서 · 클라이언트의 `?pool=` ·
     재시작 뒤 첫 등록의 주소 줄을 하나씩 깬다(`remote_workers.py` · `server.py` ·
     `capabilities.py` · `pairing.py` · `core/pairing.py` · `client.py`,
     `docs/m5tc-workplan.md` §7 「변이」 · P6-1 GAP G1~G3 · `tests/test_pairing_pool.py`)
  M5t-c PR3 — 관문 · 판정 표 · auto 표 · 상태 파일의 검사를 하나씩 지운다(`client.py` ·
     `remote_worker.py` · `cli.py` · `pair_state.py`, §7 「변이」 · `tests/test_pairing_*.py`)
  M5t-c PR4 — `rcm pair` 넷(`cli.py`, `tests/test_cli_pair.py`)과 `rcm setup --pair` 여섯:
     응답 MAC 을 안 봄 · 코드를 보냄 · 형식 검사 없음 · 409 에 씀 · 옛 서버 404 를 틀린 코드로 ·
     scrypt 검사 없음(`setup.py`, §7 「변이」 · `tests/test_setup_pair.py`)
  WW (Windows · WSL 안내) — `ww1-native-windows-not-refused`: 네이티브 Windows 에서 traceback
     으로 죽음 · `ww2-none-found-without-the-address-hint`: 서버를 못 찾았을 때 `--server` 길을
     말하지 않음 · `ww3-wsl-hint-never-added`: WSL 안에서 NAT 망을 말하지 않음
     (`cli.py`, `tests/test_windows_wsl_hints.py`)
  WI (Windows 워커 설치) — `wi-service-ignores-the-pool`: 다른 풀로 짝지은 워커를 켬 ·
     `wi-aside-under-a-running-worker`: 도는 워커의 설정을 치움
     (`examples/windows/rcm-wsl-setup.sh`, `tests/test_windows_wsl_install.py` WI5)
  M5t-a PR7 — `m5t-live-port-check-takes-8787` · `m5t-live-plist-home-unchecked`: 실기 하네스의
     bootstrap 전 검사가 운영 포트를 받음 · plist 의 HOME 을 안 봄
     (`scripts/acceptance/m5t_live.sh`, `docs/m5t-workplan.md` §7 · TR16);
     `m5t-live-home-not-isolated` · `m5t-live-rcm-env-kept` · `m5t-live-bootout-label-unchecked`:
     격리가 HOME 을 안 바꿈 · RCM_* 를 안 지움 · bootout 직전 라벨 재검사 없음(PR #276 P3)
  M5t-a PR6 — `m5t-core-names-a-catalog-tool`: 코어가 툴체인 카탈로그의 도구 이름을 상수로 가짐
     (`hostsample.py`, `docs/m5t-workplan.md` §4.5 · TD23)
  M5t-a PR5 — `m5t-ran-on-*` 둘(시작 전 잡 · 다른 머신의 로컬 잡에 이름을 지음) ·
     `m5t-terminal-view-without-local` · `m5t-notify-machine-from-worker` ·
     `m5t-wait-end-line-without-machine` · `m5t-wait-artifact-unknown-silent` ·
     `m5t-wait-notify-*` 둘(플래그 없이 알림 · 도구가 없으면 죽음)
     (`docs/m5t-workplan.md` §4.6 · TN1~TN11) + P6-1 의 다섯: 받기 실패를 「succeeded」로 알림 ·
     알림 중 Ctrl-C 가 새어 나감 · 도구의 0 아닌 종료를 넘김 · notify-send 에 `--` 없음 ·
     시작 못 한 잡에 산출물 경고(`cli.py` · `core/render_text.py`, PR #273 검토)
  M5t-a PR1 — `m5t-local-only-remote-kept`: 후보 함수가 `local_only` 프리셋의 원격 머신을 안 뺌
     (`capabilities.py`, `docs/m5t-workplan.md` §4.3 · TO15 — 진입점 17 경우가 모두 빨개진다)
     + `m5t-cli-local-only-refusal-is-unknown`: `rcm run` 이 원격 금지 409 를 3 으로 끝냄(`cli.py`)
     + `m5t-check-local-only-needed-only`: 원격에서 못 도는 점검의 대기 · 실패 기록이 판정에 남음
     (`capabilities.py`, P6 GAP X1)
     + `m5t-check-local-only-claimed-ignored`: 그 머신이 집은 점검도 check_local_only 로 냄
     (`capabilities.py`, batch 7 T3)
     + `m5t-claim-excluded-sql-dropped`: claim SQL 이 제외 목록을 안 씀(`store.py`, batch 7 T5)
  M5t-a PR2 — `doctor-unknown-exits-0`: 판정 못 함을 0 으로 끝냄(`core/doctor.py`, 결정 246) +
     `doctor-spec-unreachable-checks-empty`: `/worker/spec` 의 `unreachable_checks` 가 늘 빔
     (`capabilities.py`, TO18) + P3 1라운드의 넷: 잘린 XML plist 를 안 잡음(`doctor.py`) ·
     `rcm check` 의 git 행이 shim 규칙을 건너뜀(`cli.py`) · 서버가 재지 않은 로컬 레인 프리셋이
     ready(`doctor.py`) · 호스트 사실의 제어문자를 안 지움(`capabilities.py`) + P3 2라운드의 둘:
     doctor 의 맨 바깥 경계가 없음 · 서버 답의 모양을 안 봄(`doctor.py`)
  M5s C — `action-*` 다섯: 도는 행의 표식을 이유가 무시 · code 어휘 검사 제거 · note 제어문자를
     안 지움 · 플래그 없이 4 · 취소 중에도 4 + `clean-line-keeps-bidi`(note · 실패 이름이 bidi 를
     남김) (`docs/m5s-workplan.md` §4.3 · 결정 213 · 234 · #251 격리 검증)
  M5p P2 — `shelf-*` 넷: 파일 응답에서 `sandbox` CSP 를 뺌 · 퍼센트 디코딩 뒤의 경로 검사를 뺌 ·
     보관함 zip 이 M5e 전송 슬롯을 같이 씀 · Host 허용 목록을 건너뜀
     (`docs/m5p-workplan.md` §10 · `docs/m5p-test-scenarios-b.md`)
  M5p P1 — `shelf-*` 넷: 보관 항목을 지우기 **전에** deleted 로 표시 · 1시간 쓰기 규칙 제거 · 보관
     중인 묶음의 ack 를 미루지 않음 · keep 을 켤 때 ready 묶음의 보관 행을 안 세움
     (`docs/m5p-workplan.md` §10 · `docs/m5p-test-scenarios-a.md`)
  M5p P3 — `shelf-health-detection-removed`(옛 서버에 `--keep` 을 그냥 보냄) ·
     `notify-shelf-url-dropped`(알림 env 에서 `RCM_SHELF_URL` 이 빠짐) · `shelf-wait-skipped`(보관
     대기 0초) · `web-shelf-link-absolute`(SPA 보관함 링크가 행의 절대 URL 을 씀) ·
     `shelf-get-skips-sha256`(`rcm shelf get` 이 해시를 안 봄, §16)
     (`docs/m5p-workplan.md` §10 · `docs/m5p-test-scenarios-c.md`)
  M5p 뒤 — `shelf-expand-keeps-apple-double`: 펼침이 macOS 메타데이터 멤버(`._*`)를 거르지 않음
     (`shelf_copier.py`, 2026-11-20 운영 잡 #3821 — 깨진 그림 23개)
  M5w PR4 — `nearby-*` 일곱: 근처 기기 탭의 nav 가 admin 을 안 봄 · 평문 경고가 늘 꺼짐 · 검색
     실패를 0대로 · 광고 꺼짐을 조회자 0명으로 · null 칸이 대시가 아님 · 광고가 꺼져도 「최대
     30초」 · 바뀜 표지와 경고를 안 그림 (`web/app.js`, `docs/m5w-workplan.md` §7, node --test)
     + 2라운드 넷: 보낼 때 코드 칸을 안 비움(Chrome) · 사라진 창을 기다리는 중으로 · 만료가 지난
     창을 기다리는 중으로 · 실패한 검색에 「기기 없음」 (P3 1라운드 MED)
     + 3라운드 둘: 401 · 403 을 토큰 거절로 안 봄 · 끝난 창을 늦은 「열림」 이 되돌림 (P5 MED)
     + 4라운드 하나: 답 없는 연결을 창 목록을 읽지 않고 실패로 단정함 (P6 MED)
     + 5라운드 하나: 답 없는 연결 뒤 같은 기기의 옛 창을 방금 연 창으로 읽음 (라운드 4 확인 MED)
  M5z PR3 — `web-device*` 일곱: 목록을 못 읽어도 삭제 확인이 켜짐 · 두 번 눌러 두 번 보냄 · 못 읽은
     목록을 빈 목록으로 · 「삭제 중」의 이유가 늘 취소 확인 · 그린 줄이 아니라 나중 값을 보냄 ·
     답도 목록도 잃었는데 지워졌다고 함 · 답을 잃으면 늘 「삭제 중」 (`web/app.js`,
     `docs/m5z-workplan.md` §7, Chrome 과 node)
     + 올리기 전 넷: 줄이 모자란 것을 목록을 못 읽었다고 함 · 다시 연결돼 거절된 것을 토스트가,
     또 열린 다이얼로그가 앞 연결의 작업 이야기 없이 말함 · 기기가 빠져도 「삭제 중」 토스트가 남음
  M5s A — `m5s-*` 넷: 승격이 `not_before` 를 무시함 · 만료가 시작 마감을 무시함 · 합류 쿼리가
     예약에서 온 잡을 거르지 않음(즉시 실행이 예약에 합류함) · 시각을 준 제출이 합류함
     (`docs/m5s-workplan.md` §4.1 · §7)
  M5s D — `m5s-retry-*` 둘: 반복 선언 없이 75 를 반복함 · 취소 뒤에도 retried 로 닫고 다음
     시도를 만듦 (`docs/m5s-workplan.md` §4.2 · §7) + #256 격리 검증의 셋: 다음 시도가 더 새
     커밋을 supersede 함(판정 · 승격 두 자리) · 합류가 얼린 반복 정책을 안 봄 + 시험 구멍 넷
     (로컬 취소 경주 · 로컬 묶음 · finish 의 묶음 · 원격 묶음 만료)
  M5s F — `m5s-golive-release-without-admin`: golive release 의 admin 검사를 뺌 ·
     `m5s-golive-retries-not-approved`: 2(미승인)에도 반복함
     (`docs/m5s-workplan.md` §4.5 · §7)
  M5o A — `m5o-*` 셋: 합류자 이름 검사 제거 · 업로드 중 치움 · 취소를 닫는 길이 새 잡 번호를
     잊음 (`docs/m5o-workplan.md` §7.2 · `docs/m5o-test-scenarios-a.md`)
  M5o B — `failure-summary-remote-old-text`(원격 finish 만 옛 `exit 1`) ·
     `notify-link-zero-address`(링크에 `0.0.0.0`) · `failure-summary-full-path`(요약에 경로 전체)
  M5o C — `include-*` 둘: 들인 파일의 권한 검사 제거 · 들인 파일의 `[[repos]]` 허용 +
     `reload-dry-run-assigns`: dry-run 이 대입까지 감 (`docs/m5o-workplan.md` §4)
  M5n — `m5n-*` 여섯: 낡은 세대 · 자동 점검 반복 · timeout 지문 · host 범위 · 단계 중앙값
     물러남 · capable claim 의 풀 (`docs/m5n-workplan.md` §15) + 엣지 검증의 둘: 모르는
     호스트가 host 범위를 지나침 · 점검 기록 읽기의 전체 스캔
  ① remaining-floor  — 잔여 하한 제거 (`core/queue.py`)
  ② join-key-inputs  — 합류 키에서 inputs 제외 (`core/queue.py`)
  ③ restart-lost     — 재시작 정리에서 running → lost 를 succeeded 로 (`store.py`)
  ④ stale-threshold  — 호스트 표본 stale 판정의 3×interval 을 0 으로 (`core/hostparse.py`, M1)
  ⑤ top-first-sample — macOS top 의 마지막 표본 대신 첫 표본 사용 (`core/hostparse.py`, M1)
  ⑥ web-not-moving-unknown — 웹 UI 「Not moving」이 queue null 을 「Nothing is stuck」으로
     (`web/app.js`, M2, node --test)
  ⑪ admission-fail-open — 부하 게이트가 「표본 없음」에 열림 (`core/admission.py`, M5f)
  ⑫ admission-samples-any — 창의 **전부**가 아니라 **하나라도** 기준 아래면 열림 (같은 파일)
  ⑬ web-progress-partial-total — 전체 진행 막대가 「지금까지 본」 스텝 총계를 확정 총계처럼 씀
     (`web/app.js`, node --test)
  ⑭ web-progress-default-estimate — 표본도 프리셋 값도 없는 설치 기본값(600초)으로 눈금을 그림
     (같은 파일 · Codex 리뷰 1)
  ⑮ web-progress-full-bar — 도는 잡의 예측 막대가 100% 까지 차오름 (같은 파일 · Codex 리뷰 2)
  ⑯ nowait-view-trusted — `--no-wait` 의 표시용 조회가 문서를 곧이곧대로 믿음 (`cli.py`)
  ⑰ retention-budget-active — 부피 회수가 **도는 잡과 고아**까지 후보로 삼음
     (`core/retention.py`, M5g — 이 기능의 최대 사고)
  ⑱ retention-measure-fail-open — 못 잰 크기를 None 이 아니라 0 으로 세어 예산을 지키는 척함
     (같은 파일)
  ⑲ retention-budget-unreachable — 못 이룰 목표(지울 수 없는 바이트가 이미 상한 초과)에도
     종료 잡을 전부 태움 (같은 파일 · Codex 2차 리뷰 E)
  ⑳ failed-step-fallback — 실패 스텝이 다시 「마지막으로 시작한 스텝」으로 추론됨
     (`core/progress.py`, M5h 결정 63 — 운영 잡 #162 가 이 폴백으로 성공한 스텝을 지목했다)
  ㉑ failure-window-cancelled — 이력 창이 취소·유실 잡을 분모에 넣음 (`store.py`, M5h 결정 66)
  ㉒ ledger-outside-tx — 실패 이름 대장을 finish 커밋 **뒤에** 씀 (`store.py`, M5h §2.1)
  ㉓ retention-shared-any-inode — 공유 블록 판정에서 `S_ISREG` 를 뺌: 디렉터리의 `nlink > 1`
     (하위 디렉터리 때문에 정상)까지 「지워도 안 는다」로 셈 (`janitor.py`, M5i 결정 76)
  ㉔ offline-gc-opens-original — 오프라인 dry-run 이 임시 사본이 아니라 **살아 있는 DB** 를 열어
     마이그레이션함 (`cli.py`, M5i 결정 73 — 2026-09-10 운영 DB 7→15 사고)
  ㉕ v16-without-ledger-check — v16 복구가 대장 행이 있는 **선언 라벨까지** 옮김
     (`store.py`, 결정 78)
  ㉖ client-wheel-any-name — `/client/*.whl` 이 이름이 달라도 200 (정확한 파일명 검사 제거 —
     `server.py`, M5i I8 결정 81. pip 는 URL 의 파일명으로 버전을 믿는다)
  ㉗ serve-store-before-bind — `serve()` 가 포트를 잡기 **전에** DB 를 열어 마이그레이션함
     (`server.py`, M5l L5 · 리뷰 pr-94 B-1 — 도는 서비스 곁에서 다른 빌드로 치면 DB 가 먼저 바뀐다)
  ㉗ offline-gc-ignores-sqlite-error — 오프라인 dry-run 이 사본 마이그레이션의 `sqlite3.Error`
     를 안 잡음: 트레이스백 + exit 1 (`cli.py`, M5l L1 — 리뷰 #87 B P1)
  ㉗ retention-unknown-deleted-as-zero — 크기를 못 잰 항목을 지웠을 때 `unknown_count` 로 세지
     않고 0 B 로 더함 — 영수증이 「freed 0 B」를 확정 표시 (`janitor.py`, M5l L2 · 리뷰 #88 B1)
  ㉗ web-page-error-collector-removed — Chrome 테스트 하네스가 페이지 예외 수집기를 설치하지
     않음 (`tests/test_web_browser.py`, M5l L7 · pr-82 리뷰 P2). **Chrome 이 있어야 돈다** —
     없으면 그 테스트가 skip(exit 0)이라 「못 잡음」과 구별이 안 되므로 SKIP 으로 보고하고
     실패로 세지 않는다. `RCM_CHROME` 이 설정돼 있으면 무조건 돈다(못 찾으면 대조군이 빨강).
  ㉗ cancel-capability-skipped — 강제 모드(`cancel_requires_submission_token`)에서 capability
     검사를 건너뛰어 옛 공유 토큰 규칙으로 물러남 (`server.py`, M5j G5 결정 87 — 같은 토큰의
     다른 세션이 남의 잡을 지운다)
  ㉘ leave-binding-removed — `leave_submission` 비밀을 받은 참여자 확인을 뺌: 남의 leave 비밀로
     자기 joiner 행을 지운다 (`server.py`, M5l S6 — Bob 비밀 + Charlie bearer 가 Charlie 를 뺐다)
  ㉗ requires-check-skipped — 프리셋 `requires` 검사를 건너뜀: 없는 도구로도 프로세스가 뜬다
     (`runner.py`, M5j G4 결정 85 — 그게 「옛 SDK 로 초록」이었다)
  ㉘ requires-path-server-cwd — PATH 의 상대 항목을 워크스페이스가 아니라 검사 프로세스의 cwd
     기준으로 푼다: 서버 폴더에만 있는 도구로 통과한다(`runner.py`, M5l S1 — PR #109 리뷰 B)
  ㉙ requires-cancel-ignored — preflight 직전의 취소 확인 제거: 취소한 잡이 `tool_missing` 으로
     끝난다(`runner.py`, M5l S4)
  ㉚ web-host-panel-follows-load — 호스트 절의 열림을 다시 압력 판정으로 매 렌더 덮어씀:
     CPU 가 85 를 스칠 때마다 절이 여닫히며 그 아래가 315px 뛴다 (`web/app.js`, 2026-09-14 실측).
     **Chrome 이 있어야 돈다**
  ㉚ web-host-busy-no-history — 「바쁨」 판정에서 이력을 뺌(경계 하나로 되돌림): 같은 표본 열 개에
     판정이 여덟 번 뒤집힌다 (`web/app.js`, node --test)
  ㉛ step-stuck-ignores-step-median — 단계 판정이 다시 침묵으로 돌아감: 단계 실측을 재 놓고
     쓰지 않는다 (`core/queue.py`, 2026-09-15 사고 — 정상으로 도는 `gate` 가 매 실행 빨개졌다)
  ㉜ web-quiet-is-actionable — 「조용함」을 「확인이 필요한 작업」 패널에 올림: 빨간 소음이
     이름만 바꿔 그대로 남는다 (`web/app.js`, node --test)
  ㉝ web-progress-sub-full-bar — 스텝 안의 세부 진행(`::rcm::progress::`)이 `done == total` 에서
     막대를 100% 로 채움: 아직 도는 잡이 「끝났다」로 읽힌다 (`web/app.js`, node --test)
  ㉞ progress-sub-not-reset-by-step — 새 `::rcm::step::` 이 앞 스텝의 세부 진행을 안 비움: 다음
     스텝이 지난 스텝의 41/68 을 달고 돈다 (`core/progress.py`)
  M5q A0 — `client-wheel-drops-skills`: 서버가 조립하는 클라이언트 wheel 의 `ASSET_DIRS` 에서
     `skills` 를 뺌 — `SKILL.md` · 셸 템플릿 15개가 빠진다 (`clientwheel.py`, 결정 167 ·
     0.6.1 의 결함)
  ㉟ version-settle-ignores-what-is-still-running — 버전 행을 내려놓을 때 **무엇이 아직 도는지**
     안 봄: 회차가 스토어에 올리는 중인데 손으로 낸 잡이 먼저 끝나면 행이 `editing` 이 되어
     «버리기» 가 열린다 (`server.py`, 워크플랜 §14-2 — 그 버리기는 App Store 버전을 지운다)
  ㊱ claim-ignores-pause — claim 트랜잭션 안의 정지 검사를 뺌: `get_paused` 확인 뒤 · claim 전에
     걸린 정지를 놓쳐 정지 중에 잡을 집는다 (`store.py`, 2026-11-19 — 배포의 「정지 → 도는 잡 0
     확인 → 재시작」 직후 잡이 시작돼 lost 가 된다)
  ㊲ events-offer-outside-lock · events-replay-outside-lock — 이벤트 버스가 offer 와 replay 를
     잠금 밖에서 함: 동시 발행의 id 가 큐에서 뒤집혀, 뒤의 id 로 다시 붙은 SSE 클라이언트가 앞의
     id 를 영영 못 받는다 (`events.py`, 2026-11-20 PR #238 의 CI — 243 · 244)

  M5q A — `m5q-*` 열다섯(격리 검증이 더한 넷 — 받기 전체 제한 · rename 에 진 쪽의 검사 · 캐시
     뿌리의 부모 · `rcm check` 의 version 정리 — 을 포함): 받은 wheel 의 sha256 을 안 봄 ·
     editable 기본값 뒤집기 · 따라간 자식이 다시 따라감 · 임시 폴더 없이 대상에 바로 풂 ·
     `serve` 가 따라감 · health 의 wheel 경로를 믿음 ·
     서버의 클라이언트 버전 줄을 인증 전에 씀 · 쌍을 안 기억함 · User-Agent 형식을 안 봄 ·
     `rcm version` 둘째 줄을 늘 씀 · `rcm check` 의 꼬리를 버림 (`docs/m5q-workplan.md` §6 ·
     `docs/m5q-test-scenarios-c.md` 「변이」)
  M5q B1 — `m5q-worker-*` 다섯: 버전 409 전에 도는 잡을 닫음 · 409 본문에 `server_version`
     을 안 실음 · 기동 ① 이 10분 기록을 씀 · 레인 재등록이 막혀도 종료 0 · `WorkerFollow` 가
     `WorkerExit` 가 아님 (`docs/m5q-workplan.md` §6 · `docs/m5q-test-scenarios-b.md`)
  M5r A — `m5r-*` 아홉: 포크 검사 제거 · 틀린 설정을 파일의 mode 로 · rcm-only 갈래를 late 에 ·
     대기 잡이 failure 를 fallback 으로 · creators 거르기 제거 · verdict 가 ran 을 안 봄 · 훅이
     taken-over 를 덮음 · 훅이 종료 75 를 failure 로 · 감시가 포크 PR 을 받음
     (`skills/rcm-ci-connect/templates/`, `docs/m5r-workplan.md` §6 「mutcheck 에 더할 변이」)
  M5q B2 — 다섯: 드레인이 도는 잡을 기다리지 않음 · 레인이 드레인 중에 claim 함 · 300초 창을
     지움 · 설치본 재실행이 따라가기 변수를 남김 · heartbeat 에 `server_version` 을 안 실음
     (`docs/m5q-workplan.md` §6 · `docs/m5q-test-scenarios-b.md`)

  작업이 길어진 원인을 막는 장치 — `guard-*` · `merge-pr-*` 다섯: `guard_naming` 이 셸 치환
     값(`--title "$T"`)을 다시 글자로 잼 · PR 본문 파일 이름 검사 제거 · `guard_merge` 의 REST
     머지(`gh api -X PUT …/pulls/N/merge`) 패턴 제거 · `merge_pr` 가 pending 체크를 안 봄 ·
     `merge_pr` 가 룰셋의 필수 context 를 안 봄 · `merge_pr` 가 필수가 아닌 체크도 셈 ·
     `guard_production` 의 옛 DB 판 비교 제거 (`tools/`, 2026-11-20 사건 6d · 6e · 6c · 2 · 6f)
  #237 격리 검증의 지적과 mutcheck 병렬 · CI 부하 — 여섯: `guard_merge` 가 `pr` 뒤의 `-R` 을 못 봄 ·
     `guard_naming` 이 앞의 `VAR=$(…)` 대입에 명령 이름을 놓침 · `merge_pr` 가 4xx 를 모름으로 셈 ·
     mutcheck 가 결과를 끝난 순서로 찍음 · 변이 사본에서 바이트코드를 씀 · `-n` 에서 Chrome 파일을
     한 워커로 안 묶음(`tests/conftest.py`, rcm-ci 잡 #3861)
  #245 격리 검증이 남긴 후속 — 여섯: 감시가 서버 재시작 순간의 제출을 다시 내지 않음 · `--check` 가
     서비스 venv 의 rcm 을 못 알아봄 · 닫힌 PR 의 합류한 잡을 취소함 · `guard_merge` 가 붙여 쓴
     `-Ro/r` 를 못 봄 · `-n` 에서 `--dist` 를 loadgroup 으로 안 정함 · timeout 이 하네스의 새 세션
     자식을 남김 (`docs/m5r-workplan.md` §13.8)
  M5s E — `m5s-*` 여덟: 역할 프리셋을 다시 한 창으로 읽음 · status 행이 jobs[] 의 50 자리를 같이
     씀 · 필요 없는 묶음 목록까지 읽음 · 도는 status 잡이 「지금 하는 일」이 됨 · 목록에 없는
     상태 값을 믿음 · 행이 차면 문서 찾기도 건너뜀 · 합친 잡을 새것부터 안 세움 · 실패한 조회를
     모른 척함 (`docs/m5s-workplan.md` §4.4 · §3 #11, #254 격리 검증)
  개발 루프 도구 — `scenario-trace-zero-ids-pass`: 표지는 있고 ID 가 없는 표를 통과시킴
     (`tools/scenario_trace.py`, 2026-11-25) + `dev-batch-*` 셋: 보고 없는 rcm/ci 를 초록으로 ·
     낡은 `verified:` 를 yes 로 · porcelain 첫 줄의 앞 공백을 잃음 (`tools/dev_batch.py`, 격리 검증)
     + 2라운드 셋: `@` 로 시작하는 커밋 경로를 버림 · 상태 파일의 꼴 검사를 건너뜀
     (`tools/dev_batch.py`) · 영수증에 집 경로를 남김 (`tools/redgreen.py`)
     + 3라운드 넷: 댓글을 읽기 전에 verified 를 "no" 로 둠(`tools/dev_batch.py`) · 안 닫힌 펜스를
     문제로 안 셈(`tools/scenario_trace.py`) · pytest 만 죽이고 그 그룹은 남김 · 잠긴 워크트리를
     `--force` 하나로 지우려 함(`tools/redgreen.py`)
     + 4라운드 여섯: 404 아닌 브랜치 읽기 실패를 「not pushed」로 · 끝난 check-run 의 모르는 결론을
     통과로 · PR diff 를 안 봄(`merge -s ours`)(`tools/dev_batch.py`) · xfail 을 돈 시험으로 셈 ·
     건너뛴 시험의 요약 줄을 안 읽음(`tools/redgreen.py`) · 앞 `|` 없는 행을 안 봄
     (`tools/scenario_trace.py`)
     + 5라운드 둘: xfail 시험의 태그를 증명으로 셈(`tools/scenario_trace.py`) · add 의 잠금을 뺌
     (`tools/dev_batch.py`)
  #246 격리 검증 — 넷: 새 커밋으로 풀린 제출을 닫힌 PR 잡으로 취소함 · 다시 열린 PR 을 건너뜀 · PR
     목록의 첫 쪽만 읽음 · `guard_merge` 가 저장소 옵션을 한 번만 봄

  qa-1 mdns — `md-responder-skips-the-loopback-join` · `md-querier-skips-the-loopback-send`: 같은
     호스트의 서버가 루프백으로 듣지 · 묻지 않음
     (`mdns.py`, `tests/test_mdns_servers_on_one_host.py`)
  M5t-b PR1 — 워커 세션 · 펜싱 · 끊김 유예 · 감시 스레드 · 감독자 · 그룹 홀드 · 홀드 알림의
     변이(`docs/m5tb-workplan.md` §7.4 의 PR1 행 + P2 가 더한 것). 이름 목록은 `--list`
  qa-2 mdns — `md-responder-counts-the-loopback-join`: 루프백 가입만 되어도 광고가 켜진 것으로 침
     (`mdns.py`, `tests/test_mdns_servers_on_one_host.py`)
  시험 서버 도구 — `live-proc-*` 열여덟: 신원 확인(시작 시각 · 빈 기록 · pid 1 이하 · 좀비 ·
     설정 경로) · 운영 거부(폴더 · 설정 · 포트 · `[server]` 없음 · data_dir · 줄임말 · 훅 판정) ·
     모름(ps 실패 · 기다리는 중 ps 실패 · 못 읽는 기록) · 띄우기(곧바로 죽음 · 기록 못 한 자식 ·
     신호 마스크) (`tools/live_proc.py`, `tests/test_live_proc.py`, PR #287 batch-6)
     batch-7 이 여덟을 더했다: 따옴표 포트 · 설정의 8787 · 워커와 클라이언트의 서버 찾기 · 확인
     못 한 옛 기록 덮기 · ps 의 이상한 종료 · `RCM_SERVER_BIND` · `RCM_SERVER_PORT`
  M5w PR1 — 여덟: ready MAC 이 kind 를 안 덮음 · knock id 를 파생하지 않음 · TXT 에 키를 더함 ·
     `_rcm._tcp` 답을 knock 으로 읽음 · 이름을 정리하지 않음(`core/knock.py` · `core/mdns.py`),
     서버 응답기가 knock 규칙으로 답함 · 조회자 훅이 모든 질문에 불림 · 검색이 수집 상한을 무시
     (`mdns.py`, `docs/m5w-workplan.md` §7 「변이」 · `tests/test_knock_wire.py` ·
     `tests/test_mdns_knock.py`)
  M5w PR3 — 서른: knock 창(신청이 scrypt · 교환이 knock 창을 집음 · 남의 창 ready · 비밀 없는
     mismatch · 남의 창 claim · 틀린 증명 안 셈 · 201 에 코드 · 사라진 기기 창 · 로그에 기기 비밀,
     `pairing.py`), 근처 목록 · 조회자 · 검색 · 속도 상한(`nearby.py`), 근처 라우트의 admin
     (`server.py`) (`docs/m5w-workplan.md` §7 「변이」 · `tests/test_knock_server.py` ·
     `tests/test_nearby_server.py`)
     2 · 3라운드가 열을 더했다(모두 마흔): 429 본문 · 응답기 소켓 실패 · 기존 행 주소 상한,
     한 기기의 둘째 창 · 창에 묶인 행 지움 · 벽시계 나이 · claim 잠금 · 검색 시작 실패 ·
     replace claim · 이름 읽기 실패
  M5w PR2 — 열하나: ready 증명 없이 claim · 응답 MAC 없이 저장 · kind 가 달라도 다시 계획하지
     않음 · goodbye 없음 · 60분 상한 없음 · 3xx 를 따라감 · Local Network 거부를 무시 · 기기 비밀을
     찍음 · WSL 경고 없음 · 찾은 0 줄 없음 · 429 뒤 바로 다시 신청(`knock_client.py` · `setup.py`,
     `tests/test_setup_knock.py` · `tests/test_knock_client.py`)
  M5w PR2 2라운드 — 다섯: 아주 긴 Retry-After 로 멈춤 · claim 뒤 답을 잃어도 토큰 안내 없음 ·
     claim 중 Ctrl-C 의 토큰 안내 없음 · 다시 계획 뒤 Ctrl-C 가 옛 계획을 봄 · LAN 평문 경고가
     첫 신청 뒤(`core/setup.py` · `knock_client.py` · `setup.py`)
  M5x PR2 — 여섯: 레인 2..N 의 첫 claim 을 흩지 않음 · 흩기 대기가 정지로 끊기지 않음 · 레인 1 도
     기다림, 셋 다 Python 과 Rust 짝(`remote_worker.py` · `rust/rcmw/src/worker.rs`,
     `tests/test_worker_first_claim_m5x.py` · cargo `worker::tests::xr`)
  M5z PR1 — 마흔넷: 기기 목록(열넷) · 삭제 요청(여덟) · 삭제 중 claim(셋) · 마무리(넷) · 워커 없는
     풀의 경보와 `rcm check`(일곱) · 삭제와 겹친 제출 · 점검 · 등록 · claim · 응답(여덟,
     `capabilities.py` 도). `devices.py` · `core/devices.py` · `store.py` ·
     `remote_workers.py` · `server.py` · `cli.py`, `tests/test_devices_m5z.py`

사용: python scripts/mutcheck.py [--keep] [--only NAME] [--list] [-j N]

`-j N` 은 변이 N 개를 동시에 돌린다(기본 1 — 직렬, `0` 이면 CPU 수의 절반). 변이마다 이미 자기
임시 사본에서 대조군과 변이 pytest 를 돌리므로 사본끼리는 부딪히지 않는다. cargo 대상 폴더는
자리마다 하나라 동시에 도는 변이끼리 나누지 않는다(위). 같이 쓰는 것은 셋이다.
  - 임시 폴더: 변이마다 자기 `TMPDIR` 을 준다. pytest 의 `pytest-of-<user>` 번호 폴더 정리와 시스템
    임시 폴더를 세는 시험(`rcm-gc-dryrun-*`, `tests/test_offline_gc.py`)이 남의 것을 보지 않게.
  - Chrome: `needs_chrome` 변이는 한 번에 하나만 돈다. 부하 속에 Chrome 을 여럿 띄우면 CDP 가
    마감을 넘겨 대조군이 빨개진다. 그 pytest 는 직렬이어도 시간 예산은 병렬 값
    (`CHROME_SLOW_SECONDS`)을 받는다 — 찬 Chrome 기동이 부하 속에서 20초를 넘는다(rcm-ci 잡 4541).
  - 고정 포트: `tests/test_mdns_loopback.py` 는 15353 을 나눠 듣는다. 그 파일을 쓰는 변이는 두지
    않는다(`tests/test_mutcheck_parallel.py` 가 지킨다).
결과는 끝난 순서가 아니라 `MUTANTS` 순서로 찍는다 — 직렬과 같은 출력이고 종료 코드 규칙도 같다.
부하가 시간 문턱 시험을 밀 수 있으니 `-j` 를 CPU 수보다 크게 주지 않는다.
"""

from __future__ import annotations

import argparse
import ast
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTEST_TIMEOUT_SECONDS = 300
#: e2e 하네스가 새 세션으로 띄운 자식의 pid 를 남기는 폴더(tests/test_e2e_worker.py 와 같은 이름)
SESSION_PIDS_ENV = "RCM_TEST_SESSION_PIDS"
#: 한 시험의 시간 예산을 정하는 env(`tests/conftest.py` 의 `slow_budget`)와 Chrome 변이에 주는 값.
#: conftest 의 `PARALLEL_SLOW_SECONDS` 와 같다(시험이 맞춰 본다). 변이의 pytest 는 직렬이라 예산이
#: 20초인데, 다른 변이(`-j`)와 CI 의 부하 속에서 띄우는 찬 Chrome 이 그것을 넘는다 — 혼자
#: 1.5초인 시험이 27.2초가 됐다(rcm-ci 잡 4541). conftest 가 병렬 예산 60초를 둔 근거(잡 #3849)와
#: 같은 비용이다
SLOW_SECONDS_ENV = "RCM_TEST_SLOW_SECONDS"
CHROME_SLOW_SECONDS = "60"
# tests/test_web_browser.py 의 `find_chrome()` 과 같은 후보(그 모듈을 import 하면 서버 픽스처까지
# 끌려오므로 여기서 다시 적는다).
CHROME_PATHS = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",)
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")


def chrome_available() -> bool:
    """Chrome 을 찾을 수 있으면 True. `RCM_CHROME` 이 설정돼 있으면 「있어야 한다」는 약속이므로
    찾든 못 찾든 True — 못 찾으면 대조군이 빨개져 실패로 드러난다."""
    if os.environ.get("RCM_CHROME"):
        return True
    return any(Path(p).is_file() for p in CHROME_PATHS) or any(
        shutil.which(n) for n in CHROME_NAMES
    )


@dataclass(frozen=True)
class Mutant:
    name: str
    path: str
    old: str
    new: str
    tests: tuple[str, ...]
    runner: str = "pytest"  # "pytest" | "node" (tests 는 node --test 에 넘길 경로) | "cargo"
    # ("cargo" 면 tests 는 `cargo test --locked -- <필터…>` 의 필터, M5u 결정 372)
    needs_chrome: bool = False  # True 면 Chrome 이 없을 때 실패가 아니라 SKIP


#: M5r 변이가 겨누는 스킬 템플릿 폴더
T = "src/remote_ci_monitor/skills/rcm-ci-connect/templates/"

RD = "tests/test_reuse_definition_m11.py::"
RS = "tests/test_reuse_submit_m11.py::"
RU = "tests/test_reuse_upload_paths_m11.py::"
WR = "tests/test_worker_tree_routes_m11.py::"
TC = "tests/test_tree_cache_m11.py::"

MUTANTS = (
    # ── M11 PR1 — 통과한 일의 재사용 (docs/m11-workplan.md §7.2). 판정 · 정의 · 해시 ──
    Mutant(
        # 실패한 가장 새 판정을 통과로 본다 — 실패 위에 옛 통과로 답한다(결정 107 의 본)
        name="reuse-ignores-newest-failure",
        path="src/remote_ci_monitor/core/reuse.py",
        old=(
            "    if c.state != SUCCEEDED:\n"
            '        return Verdict(False, "last_verdict_not_passed")\n'
        ),
        new="",
        tests=(RD + "test_sh60_a_failing_newest_verdict_is_never_a_pass",),
    ),
    Mutant(
        # 서버가 확인하지 않은 잡(`source_verified` 없음)을 원본으로 쓴다 — 주장만 한 해시의 통과
        name="reuse-verdict-ignores-unverified",
        path="src/remote_ci_monitor/core/reuse.py",
        old=('    if not c.source_verified:\n        return Verdict(False, "source_unverified")\n'),
        new="",
        tests=(
            RD + "test_sh61_unverified_source_and_frozen_irreversible_mark_block_the_candidate",
        ),
    ),
    Mutant(
        # 유효 기간을 안 본다 — 한 달 전 통과가 오늘의 답이 된다
        name="reuse-age-unchecked",
        path="src/remote_ci_monitor/core/reuse.py",
        old=(
            "    if c.finished_at is None or "
            "c.finished_at < now - timedelta(hours=max_age_hours):\n"
            '        return Verdict(False, "too_old")\n'
        ),
        new="",
        tests=(RD + "test_sh13_the_age_limit_runs_on_the_server_clock_of_the_finish",),
    ),
    Mutant(
        # 정의 해시가 실제로 띄운 argv 를 보지 않는다 — claim 때 얼려 둔 값처럼 reload 가 바꾼 argv
        # 를
        # 모른다(거짓 초록 쪽으로 틀린다)
        name="reuse-definition-from-claim-table",
        path="src/remote_ci_monitor/worker.py",
        old="job.id, definition_hash(ran, repo.url if repo else None), self.now_fn()",
        new=(
            "job.id, definition_hash(replace(ran, argv=()), repo.url if repo else None), "
            "self.now_fn()"
        ),
        tests=(
            RD + "test_sh31_the_local_lane_records_the_definition_of_the_preset_it_really_runs",
        ),
    ),
    # ── M11 PR1 라운드 2 — 격리 검토 1라운드의 지적 ──
    Mutant(
        # 낡은 보고의 나이를 안 본다 — 꺼진 워커의 옛 지문이 지금 환경으로 쳐진다
        name="reuse-report-age-unchecked",
        path="src/remote_ci_monitor/core/capability.py",
        old=(
            "    if age > max_age_seconds:\n"
            '        return {"reason": "age", "age_seconds": int(age)}\n'
        ),
        new="",
        tests=(RS + "test_sh6_a_report_older_than_three_probe_intervals_is_not_the_environment",),
    ),
    Mutant(
        # 보고의 세대를 안 본다 — reload 로 프로브가 바뀐 뒤 다시 보고하기 전의 옛 지문을 쓴다
        name="reuse-report-generation-unchecked",
        path="src/remote_ci_monitor/core/capability.py",
        old=('    if report.generation != generation:\n        return {"reason": "generation"}\n'),
        new="",
        tests=(RS + "test_sh6_a_report_of_an_older_generation_is_not_the_environment",),
    ),
    Mutant(
        # 정의가 잡이 제출 때 얼린 시간 제한이 아니라 프리셋의 지금 값을 쓴다
        name="definition-uses-preset-timeout",
        path="src/remote_ci_monitor/core/reuse.py",
        old=(
            "    if job.timeout_seconds:\n"
            '        changes["timeout_seconds"] = job.timeout_seconds\n'
        ),
        new="",
        tests=(
            RD + "test_ran_preset_is_the_preset_with_what_the_job_froze_at_submission",
            RS + "test_the_recorded_definition_of_a_remote_job_uses_the_timeout_it_was_frozen_with",
        ),
    ),
    Mutant(
        # git_ref 잡의 정의가 그 잡이 체크아웃한 저장소가 아니라 프리셋의 지금 저장소를 쓴다
        name="definition-uses-preset-repo",
        path="src/remote_ci_monitor/core/reuse.py",
        old=(
            "    if job.source.mode == MODE_GIT_REF and job.source.repo:\n"
            '        changes["repo"] = job.source.repo\n'
        ),
        new="",
        tests=(RD + "test_ran_preset_is_the_preset_with_what_the_job_froze_at_submission",),
    ),
    Mutant(
        # blob 마감이 올리는 사이 manifest 가 바뀐 것을 보지 않는다 — X 위에 H 의 확인이 남는다
        name="blob-finish-ignores-manifest-change",
        path="src/remote_ci_monitor/server.py",
        old="            if manifest_path.read_bytes() != manifest_bytes:\n",
        new="            if False:\n",
        tests=(RU + "test_the_blob_finish_refuses_when_the_manifest_changed_during_the_upload",),
    ),
    Mutant(
        # 형이 틀린 `reuse`(0 · "false" · null)를 「켬」으로 읽는다
        name="reuse-key-type-unchecked",
        path="src/remote_ci_monitor/server.py",
        old=(
            '        if not isinstance(body.get("reuse", True), bool):\n'
            '            raise ApiError(400, "reuse must be true or false")\n'
        ),
        new="",
        tests=(RS + "test_the_reuse_key_of_a_submission_must_be_a_bool",),
    ),
    Mutant(
        # blob 마감이 manifest 를 줄어든 지금 한도로 다시 잰다 — 이미 올린 업로드가 500 으로 죽는다
        name="blob-finish-remeasures-with-the-current-limit",
        path="src/remote_ci_monitor/server.py",
        old="validate_manifest(doc, max_bytes=total)",
        new="validate_manifest(doc, max_bytes=self.config.server.max_snapshot_bytes)",
        tests=(
            RU + "test_a_lowered_snapshot_limit_does_not_break_a_blob_upload_already_under_way",
        ),
    ),
    # ── M11 PR1 라운드 3 — 이어 쓴 프로브 값 · 설정을 다시 읽는 틈 ──
    Mutant(
        # 시간 초과로 앞 값을 이어 쓴 보고를 지금 환경으로 본다 — 해시가 그대로라 옛 통과로 답한다
        name="reuse-report-probe-carry-used",
        path="src/remote_ci_monitor/server.py",
        old="        if report.fingerprint.stale:\n            return None\n",
        new="",
        tests=(RS + "test_sh6_a_report_that_carries_an_old_probe_value_is_not_the_environment",),
    ),
    Mutant(
        # 이어 쓴 값으로 집은 통과를 원본으로 쓴다(판정 쪽)
        name="reuse-origin-carried-env-used",
        path="src/remote_ci_monitor/core/reuse.py",
        old="    if c.fingerprint_hash is None or not c.environment_known:\n",
        new="    if c.fingerprint_hash is None:\n",
        tests=(
            RD + "test_a_candidate_that_ran_under_a_carried_probe_value_is_never_reused",
            RS + "test_sh6_a_pass_recorded_under_a_carried_probe_value_is_never_an_origin",
        ),
    ),
    Mutant(
        # claim 이 이어 쓴 지문으로 집었다는 사건을 남기지 않는다(기록 쪽)
        name="claim-forgets-the-carried-fingerprint",
        path="src/remote_ci_monitor/store.py",
        old="            if claimant is not None and claimant.fingerprint_stale:\n",
        new="            if False:\n",
        tests=(RS + "test_sh6_a_pass_recorded_under_a_carried_probe_value_is_never_an_origin",),
    ),
    Mutant(
        # reload 의 틈(설정은 새것 · 세대는 옛것)을 모른다고 답하지 않는다
        name="reuse-reload-gap-open",
        path="src/remote_ci_monitor/server.py",
        old="        self._config_settling = True\n",
        new="        self._config_settling = False\n",
        tests=(RS + "test_n3_a_manifest_finishing_inside_the_reload_gap_is_not_reused",),
    ),
    Mutant(
        # 틈에서 예외가 나면 세대를 올리지 않는다 — 새 프로브가 꽂힌 채 옛 보고가 지금 것으로 남는다
        name="reload-error-skips-the-bump",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            try:\n"
            "                self.bump_generation()\n"
            "            finally:\n"
            "                self._config_settling = False\n"
        ),
        new=(
            "            try:\n"
            "                if sys.exc_info()[0] is None:\n"
            "                    self.bump_generation()\n"
            "            finally:\n"
            "                self._config_settling = False\n"
        ),
        tests=(
            RS + "test_r2_a_reload_that_fails_in_the_gap_still_moves_the_generation_exactly_once",
        ),
    ),
    Mutant(
        # 로컬 측정이 세대를 끝에서 읽는다 — 도는 사이 reload 가 지나가도 새 세대로 둔갑한다
        name="local-measure-reads-generation-late",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "                generation=generation,\n"
            "                host_key=self.local_host_key(),\n"
        ),
        new=(
            "                generation=self.generation,\n"
            "                host_key=self.local_host_key(),\n"
        ),
        tests=(
            RS + "test_n3_a_local_measurement_that_a_reload_overtakes_keeps_the_old_generation",
        ),
    ),
    Mutant(
        # 나이가 음수인(시계가 뒤로 간) 보고를 신선하다고 본다
        name="reuse-report-clock-skew-unchecked",
        path="src/remote_ci_monitor/core/capability.py",
        old="    if age < -CLOCK_SKEW_SECONDS:\n",
        new="    if False:\n",
        tests=(RD + "test_a_report_dated_in_the_future_is_stale_beyond_a_small_margin",),
    ),
    Mutant(
        # 실행 비트를 해시에서 버린다 — 권한만 바뀐 트리가 같은 트리가 된다
        name="manifest-hash-ignores-mode",
        path="src/remote_ci_monitor/core/manifest.py",
        old="    entries = [(f.path, _FILE_TYPE | f.mode, f.sha256) for f in manifest.files]\n",
        new="    entries = [(f.path, _FILE_TYPE | 0o644, f.sha256) for f in manifest.files]\n",
        tests=(RD + "test_sh3_the_server_side_hash_is_the_client_hash_and_any_change_moves_it",),
    ),
    Mutant(
        # 링크를 `120000` 이 아닌 파일 모드로 센다 — 클라이언트의 해시와 어긋나 늘 「확인 못
        # 함」이다
        name="manifest-hash-link-mode",
        path="src/remote_ci_monitor/core/manifest.py",
        old="        (link.path, _LINK_MODE, hashlib.sha256(link.target.encode()).hexdigest())\n",
        new=(
            "        (link.path, _FILE_TYPE | 0o644, "
            "hashlib.sha256(link.target.encode()).hexdigest())\n"
        ),
        tests=(RD + "test_sh3_the_server_side_hash_is_the_client_hash_and_any_change_moves_it",),
    ),
    Mutant(
        # 다시 계산한 해시를 주장한 해시와 견주지 않고 주장을 믿는다 — 거짓 manifest 가 통과를
        # 훔친다
        name="reuse-trusts-claimed-hash",
        path="src/remote_ci_monitor/server.py",
        old="        verified: str | None = tree if tree == job.source.tree_hash else None\n",
        new="        verified: str | None = job.source.tree_hash\n",
        tests=(RS + "test_sh2_a_claimed_hash_that_the_manifest_does_not_prove_never_reuses",),
    ),
    Mutant(
        # 해시가 달라도 `source_verified` 를 쓴다 — 다른 내용으로 돈 잡이 다음 정직한 제출의 원본이
        # 된다
        name="source-verified-without-compare",
        path="src/remote_ci_monitor/server.py",
        old="        verified: str | None = tree if tree == job.source.tree_hash else None\n",
        new="        verified: str | None = tree\n",
        tests=(
            "tests/test_reuse_upload_paths_m11.py::"
            "test_sh59_a_job_that_never_proved_its_hash_is_never_the_source_of_a_reuse",
        ),
    ),
    Mutant(
        # 후보 질의가 통과(`succeeded`)만 본다 — 더 새 실패를 못 보고 옛 통과로 답한다
        name="reuse-candidates-only-succeeded",
        path="src/remote_ci_monitor/core/reuse.py",
        old="VERDICT_STATES: tuple[str, ...] = (SUCCEEDED, FAILED, TIMED_OUT, EXHAUSTED)\n",
        new="VERDICT_STATES: tuple[str, ...] = (SUCCEEDED,)\n",
        tests=(RS + "test_sh9_a_newer_failure_of_a_no_reuse_run_stops_the_reuse",),
    ),
    Mutant(
        # `missing` 이 비지 않아도 재사용 판정을 한다 — 재사용으로 답한 뒤 클라이언트가 blob 을
        # 올리면
        # 409 로 종료 3 이 된다
        name="reuse-with-missing-blobs",
        path="src/remote_ci_monitor/server.py",
        old=(
            "                if not missing:\n"
            "                    # `source.bytes` 는 세션이 선언한 트리 크기 그대로\n"
        ),
        new=(
            "                if True:\n"
            "                    # `source.bytes` 는 세션이 선언한 트리 크기 그대로\n"
        ),
        tests=(
            "tests/test_reuse_upload_paths_m11.py::"
            "test_sh62_a_pass_whose_blob_is_gone_makes_the_job_upload_and_run_with_either_request",
        ),
    ),
    Mutant(
        # 재사용 잡을 쓰는 트랜잭션이 열린 그룹 홀드를 보지 않는다 — 확인 없이 그룹이
        # 열린다(fail-open)
        name="reuse-ignores-hold",
        path="src/remote_ci_monitor/store.py",
        old="        return row is None  # mutcheck: reuse-ignores-hold\n",
        new="        return False\n",
        tests=(
            RS + "test_sh63_an_open_hold_on_the_group_makes_the_reused_submission_wait_behind_it",
        ),
    ),
    Mutant(
        # 지금 머신의 지문을 견주지 않는다 — 도구가 바뀐 머신에서 거짓 초록이다
        name="reuse-fingerprint-unchecked",
        path="src/remote_ci_monitor/core/reuse.py",
        old=(
            "    if current is None or current != c.fingerprint_hash:\n"
            '        return Verdict(False, "environment_changed")\n'
        ),
        new="",
        tests=(RS + "test_sh6_an_environment_that_cannot_be_matched_runs_the_job",),
    ),
    Mutant(
        # 후보 질의가 재사용 잡을 거르지 않는다 — #B 가 후보가 되어 7일 유효 기간이 끝없이 이어진다
        name="reuse-candidates-include-reused",
        path="src/remote_ci_monitor/store.py",
        old=(
            '            f"AND state IN ({marks}) AND '
            '(summary_code IS NULL OR summary_code != ?) "\n'
        ),
        new='            f"AND state IN ({marks}) AND ? IS NOT NULL "\n',
        tests=(
            RS + "test_sh14_the_age_runs_from_the_original_finish_and_a_reused_job_is_no_candidate",
        ),
    ),
    Mutant(
        # 재사용 잡을 표본(`sample = 1`)으로 쓴다 — 돌지 않은 잡이 추정을 흔든다
        name="reused-job-counted-as-sample",
        path="src/remote_ci_monitor/store.py",
        old="                exit_code=0,\n                sample=0,\n",
        new="                exit_code=0,\n                sample=1,\n",
        tests=(RS + "test_sh22_fifty_reused_jobs_do_not_move_the_estimate",),
    ),
    Mutant(
        # 실패 창에서 `reused_result` 를 뺀 제외를 지운다 — 재사용 잡이 분모에 들어 「4 중 3」 이
        # 묽어진다
        name="reused-job-in-failure-window",
        path="src/remote_ci_monitor/store.py",
        old='WINDOW_EXCLUDED_CODES: tuple[str, ...] = ("tool_missing", REUSED_CODE)\n',
        new='WINDOW_EXCLUDED_CODES: tuple[str, ...] = ("tool_missing",)\n',
        tests=(RS + "test_sh41_reused_jobs_are_not_counted_in_the_failure_window",),
    ),
    Mutant(
        # 재사용으로 쓰기 전에 supersede 를 부른다(`uploading` 인 새 잡은 아직 활성이라 치운다) —
        # 큐에 들어온 적 없는 제출이 같은 브랜치의 대기 잡을 치운다. 끝난 잡은 아무것도 못 치우므로
        # 쓴 뒤에 부르는 변이는 같은 동작이다(Store.supersede 가 막는다)
        name="reuse-supersedes",
        path="src/remote_ci_monitor/server.py",
        old=("                got = self.store.reuse_uploading_job(job.id, now, args, tree)\n"),
        new=(
            "                self._supersede_after_queue(job.id)\n"
            "                got = self.store.reuse_uploading_job(job.id, now, args, tree)\n"
        ),
        tests=(RS + "test_sh36_a_reused_submission_leaves_the_queued_job_of_its_branch_alone",),
    ),
    Mutant(
        # token 범위 서버에서 요청자 조건을 뺀다 — 남의 토큰의 통과로 답한다
        name="reuse-token-scope-ignored",
        path="src/remote_ci_monitor/server.py",
        old='            join_key, pool, requester=requester if scope == "token" else None\n',
        new="            join_key, pool, requester=None\n",
        tests=(RS + "test_sh34_a_token_scope_server_reuses_only_the_same_requesters_pass",),
    ),
    Mutant(
        # 되돌릴 수 없는 프리셋을 재사용에서 빼지 않는다 — reload 로 표식을 단 프리셋이 계속
        # 건너뛰어진다
        name="reuse-exclusion-misses-irreversible",
        path="src/remote_ci_monitor/core/reuse.py",
        old='    if preset.irreversible:\n        return "irreversible"\n',
        new="",
        tests=(
            RS + "test_sh10_the_frozen_mark_of_the_candidate_is_zero_and_only_the_exclusion_blocks",
        ),
    ),
    Mutant(
        # 프로브가 0개인 서버도 재사용한다 — 모든 머신의 지문이 같은 상수라 환경을 판정할 수 없다
        name="reuse-without-probes",
        path="src/remote_ci_monitor/core/reuse.py",
        old='    if not config.probes:\n        return "probes_empty"\n',
        new="",
        tests=(RS + "test_sh70_a_server_that_cannot_tell_environments_runs_without_a_warning",),
    ),
    Mutant(
        # git_ref 재사용 잡 행의 `source` 에서 sha 를 뺀다 — 알림 env `RCM_SOURCE_SHA` 가 비어 훅이
        # 상태를 못 올린다
        name="reused-git-ref-without-sha",
        path="src/remote_ci_monitor/server.py",
        old=(
            "                    source=source,\n"
            "                    requester=Requester(name=token.name, label=label),\n"
            "                    timeout_seconds=preset.timeout_seconds,\n"
            "                    join_key=jk,\n"
            "                    now=now,\n"
            "                    state=QUEUED,\n"
        ),
        new=(
            "                    source=replace(source, sha=None),\n"
            "                    requester=Requester(name=token.name, label=label),\n"
            "                    timeout_seconds=preset.timeout_seconds,\n"
            "                    join_key=jk,\n"
            "                    now=now,\n"
            "                    state=QUEUED,\n"
        ),
        tests=(
            RS + "test_sh71_a_reused_git_ref_job_posts_its_commit_status_through_the_real_hook",
        ),
    ),
    # ── M11 PR1 — 올리기 길: 한 잡에 올린 내용은 하나 · 사건은 마감 때 돌 내용으로 ──
    Mutant(
        # 마감 잠금 안에서 manifest 가 있는 잡의 tar 를 거절하지 않는다 — 두 내용이 한 잡 폴더에
        # 놓인다
        name="tar-upload-after-manifest",
        path="src/remote_ci_monitor/server.py",
        old=(
            '            if (job_dir / "manifest.json").exists():\n'
            "                part.unlink(missing_ok=True)\n"
        ),
        new="            if False:\n                part.unlink(missing_ok=True)\n",
        tests=(
            RU + "test_sh82_a_tar_that_meets_a_manifest_with_missing_blobs_is_refused_in_the_lock",
        ),
    ),
    Mutant(
        # `source_verified` 를 마감 트랜잭션이 아니라 manifest 를 받을 때 쓴다(3판의 자리) —
        # 마감 때의 내용이 아닌 첫 manifest 의 해시가 사건이 된다
        name="source-verified-before-upload-ends",
        path="src/remote_ci_monitor/server.py",
        old="                self.store.update_received(job_id, 0, now)  # PUT",
        new=(
            "                self.store._event(\n"
            "                    self.store._conn(), job_id, 'source_verified', "
            "{'tree_hash': tree}, 0.0\n"
            "                )\n"
            "                self.store.update_received(job_id, 0, now)  # PUT"
        ),
        tests=(RU + "test_sh81_the_last_manifest_is_the_content_and_the_event_follows_it",),
    ),
    Mutant(
        # 업로드 마감을 잠금 밖에서 한다 — 같은 잡에 겹친 두 마감이 서로를 못 본다
        name="upload-finish-unlocked",
        path="src/remote_ci_monitor/server.py",
        old="        self._upload_finish_lock = threading.Lock()\n",
        new=(
            '        self._upload_finish_lock = type("NoLock", (), {"acquire": lambda s: True, '
            '"release": lambda s: None, "locked": lambda s: False, "__enter__": lambda s: None, '
            '"__exit__": lambda s, *a: None})()\n'
        ),
        tests=(RU + "test_sh82_the_finish_steps_of_each_path_run_inside_the_lock",),
    ),
    Mutant(
        # tree 판정이 자격 사건을 보지 않고 모든 tree 잡을 자격 있음으로 본다 — `--no-reuse` 가
        # 무시된다
        name="reuse-eligibility-lost-on-tree",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            if not self.store.has_event(job.id, EVENT_REUSE_ELIGIBLE):\n"
            "                return None\n"
        ),
        new="",
        tests=(RS + "test_sh84_the_eligibility_survives_a_restart_between_submit_and_manifest",),
    ),
    Mutant(
        # git_ref 를 기본으로 재사용한다 — 표식 없는 배포를 손 없이 건너뛴다
        name="reuse-git-ref-by-default",
        path="src/remote_ci_monitor/core/reuse.py",
        old=(
            "    if mode == MODE_GIT_REF and preset.reuse is not True:\n"
            '        return "git_ref_unmarked"\n'
        ),
        new="",
        tests=(RS + "test_sh85_an_unmarked_git_ref_preset_runs_until_it_writes_reuse_true",),
    ),
    Mutant(
        # 공유 자원 그룹을 기본으로 재사용한다 — 함께 쓰는 기기의 상태는 지문 밖이다
        name="reuse-shared-group-by-default",
        path="src/remote_ci_monitor/core/reuse.py",
        old=(
            "    if preset.concurrency_group and preset.concurrency_scope != "
            '"host" and preset.reuse is not True:\n'
            '        return "shared_group"\n'
        ),
        new="",
        tests=(
            RS + "test_sh86_a_shared_resource_group_reuses_only_when_it_is_host_scoped_or_marked",
        ),
    ),
    Mutant(
        # 후보 질의에서 점검 · 시운전 요청자 제외를 뺀다 — 시운전의 실패가 「가장 새 판정」이
        # 된다(약속 G②)
        name="reuse-candidates-include-trial",
        path="src/remote_ci_monitor/store.py",
        old='            f"AND requester_name NOT IN ({skip})"\n',
        new='            f"AND (requester_name NOT IN ({skip}) OR 1)"\n',
        tests=(
            RS + "test_sh88_check_and_trial_jobs_are_neither_candidates_nor_the_newest_verdict",
        ),
    ),
    Mutant(
        # manifest 길의 마감이 잡 폴더에 남은 tar 를 보지 않는다 — 죽은 업로드의 tar 위에 manifest
        # 가 놓인다
        name="manifest-ignores-leftover-tar",
        path="src/remote_ci_monitor/server.py",
        old='                if (job_dir / "tree.tar.gz").exists():\n',
        new="                if False:\n",
        tests=(
            RU + "test_sh90_a_manifest_on_a_job_that_holds_a_dead_tar_is_refused_without_a_trace",
        ),
    ),
    Mutant(
        # 합류를 끈 서버도 재사용한다 — 운영자가 고른 「같은 제출을 합치지 않는다」를 뒤집는다
        name="reuse-ignores-join-duplicates-off",
        path="src/remote_ci_monitor/core/reuse.py",
        old=('    if not server.join_duplicates:\n        return "join_duplicates_off"\n'),
        new="",
        tests=(
            RS + "test_sh91_a_server_that_does_not_join_never_reuses_and_says_so_only_when_asked",
        ),
    ),
    Mutant(
        # `manifest_sent` 검사를 크기 검사 뒤에 둔다(앞의 검사를 끈다) — 큰 tar 의 413 이 manifest
        # 를
        # 올려 둔 잡을 취소한다
        name="manifest-sent-after-size-check",
        path="src/remote_ci_monitor/server.py",
        old='        if not blobs and (self.job_dir(job_id) / "manifest.json").is_file():\n',
        new="        if False:\n",
        tests=(RU + "test_sh80_a_tar_after_a_manifest_is_refused_and_leaves_the_job_alone",),
    ),
    Mutant(
        # 얼린 `irreversible` 의 NULL(claim 전 · 옛 잡)을 0 으로 본다 — 모르면 돌린다는 규칙이
        # 뒤집힌다
        name="reuse-null-irreversible-passes",
        path="src/remote_ci_monitor/core/reuse.py",
        old="    if c.irreversible is not False:  # 1 이거나 NULL — 모르면 돌린다(`IS NOT 0`)\n",
        new="    if c.irreversible:  # 1 이거나 NULL — 모르면 돌린다(`IS NOT 0`)\n",
        tests=(
            RD + "test_sh61_unverified_source_and_frozen_irreversible_mark_block_the_candidate",
        ),
    ),
    Mutant(
        # manifest 길이 잡 행을 거절 판정 앞에서 쓴다(5판까지의 자리) — 409 로 거절된 manifest 도
        # 버림
        # 시계를 되감는다
        name="manifest-refusal-after-row-writes",
        path="src/remote_ci_monitor/server.py",
        old=(
            '            tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")\n'
            "            with self._upload_finish_lock:\n"
        ),
        new=(
            '            tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")\n'
            "            self.store.update_source_fields(\n"
            "                job_id, cached_bytes=cached_bytes, uploaded_bytes=0\n"
            "            )\n"
            "            self.store.update_received(job_id, 0, now)\n"
            "            with self._upload_finish_lock:\n"
        ),
        tests=(
            RU + "test_sh90_a_manifest_on_a_job_that_holds_a_dead_tar_is_refused_without_a_trace",
        ),
    ),
    Mutant(
        # manifest 임시 파일을 지우는 `finally` 를 뺀다 — 409 뒤에 `.manifest.*.json.tmp` 가 남는다
        name="manifest-tmp-kept-on-refusal",
        path="src/remote_ci_monitor/server.py",
        old="            tmp.unlink(missing_ok=True)  # 성공이 아닌 모든 끝에서 지운다",
        new="            pass  # 성공이 아닌 모든 끝에서 지운다",
        tests=(
            RU + "test_sh90_a_manifest_on_a_job_that_holds_a_dead_tar_is_refused_without_a_trace",
        ),
    ),
    # ── M11 PR2 — 워커 파일 캐시 (docs/m11-workplan.md §7.2). 서버 라우트 ──
    Mutant(
        # `…/blobs` 가 요청한 해시가 그 잡 manifest 에 있는지 보지 않는다 — 남의 잡의 blob 이 새고,
        # 서버에 있는 해시와 없는 해시의 답이 갈린다(존재 오라클)
        name="blobs-route-skips-manifest-check",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        if not all(h in inside for h in asked):\n",
        new="        if False:\n",
        tests=(
            WR + "test_sh26_a_hash_outside_the_jobs_manifest_is_the_same_400_"
            "whether_the_server_has_it",
        ),
    ),
    Mutant(
        # `…/blobs` 가 한 요청 512개 한도를 보지 않는다 — 한 요청이 manifest 의 blob 을 다 읽는다
        name="blobs-route-no-count-cap",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        if len(asked) > WORKER_BLOBS_PER_REQUEST:\n",
        new="        if False:\n",
        tests=(WR + "test_sh64_a_request_may_ask_for_512_blobs_and_not_513",),
    ),
    Mutant(
        # token 범위 서버도 `tree_blobs: true` 를 알린다 — 워커 디스크에 여러 토큰의 내용이 남는다
        name="tree-blobs-in-token-scope",
        path="src/remote_ci_monitor/remote_workers.py",
        old='        return bool(s.snapshot_cache and s.snapshot_cache_scope == "global")\n',
        new="        return bool(s.snapshot_cache)\n",
        tests=(WR + "test_sh79_a_token_scope_server_does_not_offer_the_blob_routes",),
    ),
    Mutant(
        # 디스패치의 `manifest` 갈래가 메서드를 보지 않는다 — 틀린 메서드(POST)가 끝의
        # `worker_finish` 로 흘러간다(잡을 끝내는 길이 manifest 주소로 열린다)
        name="blobs-route-falls-to-finish",
        path="src/remote_ci_monitor/server.py",
        old='        if what == "manifest":\n            self._only(method, "GET")\n',
        new='        if what == "manifest" and method == "GET":\n',
        tests=(WR + "test_sh89_a_wrong_method_is_405_and_never_reaches_finish",),
    ),
    # ── M11 PR2 — 워커 파일 캐시. Python 워커 ──
    Mutant(
        # 받은 blob 의 sha256 을 보지 않고 캐시에 넣는다 — 이름과 내용이 다른 멤버가 캐시에 앉는다
        name="tree-cache-no-verify-on-write",
        path="src/remote_ci_monitor/tree_cache.py",
        old="            intact = written == size and digest.hexdigest() == sha\n",
        new="            intact = written == size\n",
        tests=(TC + "test_sh51_a_blob_whose_content_is_not_its_name_is_never_cached",),
    ),
    Mutant(
        # 캐시에서 워크스페이스로 복사할 때 sha256 을 다시 보지 않는다 — 비트 하나 바뀐 blob 이 잡에
        # 들어간다
        name="tree-cache-no-verify-on-copy",
        path="src/remote_ci_monitor/tree_cache.py",
        old="        intact = copied == size and digest.hexdigest() == sha\n",
        new="        intact = copied == size\n",
        tests=(TC + "test_sh25_a_cache_blob_with_one_bit_flipped_is_downloaded_again",),
    ),
    Mutant(
        # 한도를 넘으면 가장 새 것부터 지운다 — 방금 쓴 blob 이 먼저 사라진다
        name="tree-cache-evicts-newest",
        path="src/remote_ci_monitor/tree_cache.py",
        old="    oldest_first = sorted(rows, key=lambda e: (e[2], e[0]))\n",
        new="    oldest_first = sorted(rows, key=lambda e: (-e[2], e[0]))\n",
        tests=(TC + "test_sh47_eviction_removes_the_oldest_first_down_to_ninety_percent",),
    ),
    Mutant(
        # 서버가 준 manifest 를 검증하지 않고 읽는다 — `..` · 절대 경로 · `.git/` · 링크 사슬이
        # 그대로 워크스페이스에 만들어진다
        name="tree-cache-skips-manifest-check",
        path="src/remote_ci_monitor/tree_cache.py",
        old=(
            "    manifest = _validated(doc)\n"
            "    if links_escape(manifest):\n"
            '        raise CacheFallback("a link points outside the workspace")\n'
        ),
        new=(
            "    from remote_ci_monitor.core.manifest import ManifestFile, ManifestLink\n"
            "\n"
            "    files = tuple(\n"
            '        ManifestFile(f["path"], f["mode"], f["size"], f["sha256"])\n'
            '        for f in doc["files"]\n'
            "    )\n"
            '    links = tuple(ManifestLink(x["path"], x["target"]) for x in doc["links"])\n'
            "    manifest = Manifest(files=files, links=links, total_bytes=0)\n"
        ),
        tests=(
            TC + "test_sh66_a_bad_manifest_falls_back_and_writes_nothing_outside_the_workspace",
        ),
    ),
    Mutant(
        # 만든 링크의 실제 경로를 보지 않는다 — 글자 검사가 놓친 사슬이 워크스페이스 밖을 가리킨다
        name="tree-cache-skips-link-realpath",
        path="src/remote_ci_monitor/tree_cache.py",
        old="            real = os.path.realpath(workspace / path)\n",
        new="            real = root\n",
        tests=(
            TC + "test_sh66_a_link_chain_leaves_no_link_and_no_workspace_behind_"
            "when_checked_after_the_fact",
        ),
    ),
    Mutant(
        # `.part` 이름에서 pid · 스레드를 뺀다 — 같은 blob 을 쓰는 두 레인이 한 파일을 다툰다
        name="tree-cache-shared-part-name",
        path="src/remote_ci_monitor/tree_cache.py",
        old='        part_name = f".{sha}.{os.getpid()}.{threading.get_ident()}.part"',
        new='        part_name = f".{sha}.part"',
        tests=(
            TC + "test_sh67_two_lanes_writing_the_same_blob_both_succeed_with_one_file_and_no_part",
        ),
    ),
    Mutant(
        # 캐시 길의 OSError(`ENOENT` · 복사 중 ENOSPC)를 되돌아가기 대신 잡 실패로 올린다
        name="tree-cache-copy-enoent-fails",
        path="src/remote_ci_monitor/tree_cache.py",
        old="            if isinstance(e, OSError):\n",
        new="            if False:\n",
        tests=(
            TC + "test_sh67_a_blob_that_vanishes_before_it_is_opened_falls_back",
            TC + "test_sh68_a_full_disk_while_copying_falls_back_and_the_whole_tar_is_used",
        ),
    ),
    Mutant(
        # 쓸 한도 계산에서 여유 바닥(10 GiB)을 뺀다 — 설정 한도만 보고 디스크를 다 쓴다
        name="tree-cache-ignores-disk-floor",
        path="src/remote_ci_monitor/tree_cache.py",
        old="    raw = min(max_bytes, cache_bytes + free_bytes - TREE_CACHE_MIN_FREE_BYTES)\n",
        new="    raw = max_bytes\n",
        tests=(
            TC + "test_sh78_less_than_64_mib_of_room_skips_the_cache_and_downloads_the_whole_tar",
        ),
    ),
    Mutant(
        # 모자란 blob 의 합이 쓸 한도보다 커도 받는다 — 서버가 말한 크기만큼 디스크를 쓴다
        name="tree-cache-downloads-past-the-limit",
        path="src/remote_ci_monitor/tree_cache.py",
        old="        if sum(declared[sha] for sha in missing) > limit:\n",
        new="        if False:\n",
        tests=(TC + "test_sh78_blobs_bigger_than_the_usable_limit_are_not_downloaded",),
    ),
    Mutant(
        # 캐시 폴더 · 파일을 0700 · 0600 이 아니게 만든다 — 같은 머신의 다른 사용자가 소스를 읽는다
        name="tree-cache-world-readable",
        path="src/remote_ci_monitor/tree_cache.py",
        old="FILE_MODE = 0o600\nDIR_MODE = 0o700\n",
        new="FILE_MODE = 0o666\nDIR_MODE = 0o777\n",
        tests=(TC + "test_sh77_the_cache_is_private_to_the_worker_user",),
    ),
    Mutant(
        # 7일 넘게 안 쓴 blob 을 지우지 않는다 — 소스가 서브의 디스크에 오래 남는다
        name="tree-cache-keeps-idle-blobs",
        path="src/remote_ci_monitor/tree_cache.py",
        old="    idle = [(mtime, name) for name, mtime in entries if now - mtime > limit]\n",
        new="    idle = []\n",
        tests=(
            TC + "test_sh77_blobs_idle_for_more_than_seven_days_are_removed_at_start",
            TC + "test_sh77_blobs_idle_for_more_than_seven_days_are_removed_after_a_job_too",
        ),
    ),
    Mutant(
        # 워커 클라이언트가 blob 답의 상한을 보지 않는다 — 서버가 말한 `Content-Length` 만 믿고
        # 끝없이 읽는다
        name="worker-client-ignores-the-blob-bound",
        path="src/remote_ci_monitor/client.py",
        old="        if self._max is not None and self._seen > self._max:\n",
        new="        if False:\n",
        tests=(WR + "test_sh26_the_worker_client_refuses_an_answer_bigger_than_the_bound",),
    ),
    # ── M11 PR2 검토 1라운드 ──
    Mutant(
        # manifest · blob 전송이 자리를 잡지 않는다 — 읽지 않는 받는 쪽이 서버의 요청 자리를 다 쓴다
        name="blob-transfer-slots-skipped",
        path="src/remote_ci_monitor/server.py",
        old="        if not self.app.blob_slots.acquire(blocking=False):\n",
        new="        if False:\n",
        tests=(WR + "test_sh89_manifest_and_blob_answers_take_a_limited_transfer_slot",),
    ),
    Mutant(
        # 목록 답을 10초 요청 시한으로 보낸다 — 느린 회선에서 반쯤 보내다 끊겨 매 잡이 tar 로 간다
        name="manifest-sent-under-request-timeout",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            self.connection.settimeout(UPLOAD_TIMEOUT)\n"
            "            try:\n"
            "                self.wfile.write(body)\n"
        ),
        new="            try:\n                self.wfile.write(body)\n",
        tests=(WR + "test_sh89_the_manifest_answer_is_sent_under_the_upload_timeout",),
    ),
    Mutant(
        # 읽은 manifest 를 잡마다 들어 두지 않는다 — 요청마다 20만 항목을 다시 읽는다
        name="manifest-parse-not-kept",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        if kept is not None and kept[0] == stamp:\n",
        new="        if False:\n",
        tests=(WR + "test_sh64_the_parsed_manifest_is_kept_for_a_moment_per_job",),
    ),
    Mutant(
        # 정리되지 않은 링크도 캐시 길로 받는다 — 같은 잡이 길에 따라 다른 링크를 본다
        name="cache-takes-unnormalized-links",
        path="src/remote_ci_monitor/tree_cache.py",
        old="        if posixpath.normpath(link.target) != link.target:\n",
        new="        if False:\n",
        tests=(TC + "test_sh66_a_link_target_not_in_normal_form_uses_the_tar_path",),
    ),
    Mutant(
        # 캐시 자리의 보통 파일이 아닌 것(폴더)을 치우지 않는다 — 그 blob 이 영영 tar 로 간다
        name="cache-leaves-odd-blob-slot",
        path="src/remote_ci_monitor/tree_cache.py",
        old="        self._clear(path)\n        return False\n",
        new="        return False\n",
        tests=(TC + "test_sh25_a_blob_place_taken_by_something_else_is_cleared_and_fetched_again",),
    ),
    Mutant(
        # 503 에 다시 묻지 않는다 — 전송 자리가 잠깐 찬 것만으로 캐시 길을 버린다
        name="cache-busy-not-retried",
        path="src/remote_ci_monitor/tree_cache.py",
        old="                if e.status != 503 or delay is None:\n",
        new="                if True:\n",
        tests=(TC + "test_sh51_a_busy_server_is_asked_again_shortly_and_the_cache_path_goes_on",),
    ),
    Mutant(
        # 끝내 안 풀리는 503 을 끊김으로 올린다 — 다른 워커의 전송 때문에 이 잡이 lost 가 된다
        name="cache-busy-is-unreachable",
        path="src/remote_ci_monitor/tree_cache.py",
        old=(
            "                if e.status == 0:  # 끊김은 되돌아가기보다 먼저 본다(lost, 결정 259)\n"
        ),
        new="                if e.status in (0, 503):\n",
        tests=(TC + "test_sh51_a_server_that_stays_busy_ends_in_the_whole_tar_not_in_lost",),
    ),
    Mutant(
        # 잘린 목록 본문을 끊김으로 올리지 않는다
        name="manifest-cutoff-not-a-drop",
        path="src/remote_ci_monitor/client.py",
        old="        if said and said.isdigit() and len(raw) < int(said):\n",
        new="        if False:\n",
        tests=(WR + "test_sh64_a_cut_off_manifest_body_is_a_dropped_connection",),
    ),
    Mutant(
        # 압축을 푼 목록의 크기를 보지 않는다 — 작은 gzip 이 메모리를 채운다
        name="manifest-gzip-bomb-unbounded",
        path="src/remote_ci_monitor/client.py",
        old="            if len(raw) > MAX_MANIFEST_ANSWER or inflate.unconsumed_tail:\n",
        new="            if False:\n",
        tests=(
            WR + "test_sh44_an_older_server_answers_a_plain_manifest_and_a_gzip_bomb_is_refused",
        ),
    ),
    Mutant(
        # 등록할 때 캐시 폴더를 정리하지 않는다
        name="cache-tidy-skipped-at-register",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            self._tree_cache_tidy()  # 캐시 폴더의 낡은 것 · ",
        new="            pass  # ",
        tests=(TC + "test_registering_tidies_the_cache_folder",),
    ),
    Mutant(
        # 캐시를 끄고도 남은 폴더(소스 조각)를 치우지 않는다
        name="cache-off-keeps-the-folder",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                elif root.is_dir():\n"
            "                    shutil.rmtree(root, ignore_errors=True)\n"
        ),
        new="                elif root.is_dir():\n                    pass\n",
        tests=(TC + "test_turning_the_cache_off_removes_the_folder_it_left_behind",),
    ),
    # ── M5p P2 — 보관함의 서버 · HTTP · 보안 (docs/m5p-workplan.md §10) ──
    Mutant(
        # 잡이 만든 파일이 웹 UI 와 같은 출처의 진짜 문서가 된다 — `.html` 하나가 토큰을 읽는다
        # (결정 139)
        name="shelf-file-csp-no-sandbox",
        path="src/remote_ci_monitor/shelf_server.py",
        old="""FILE_CSP = "sandbox; default-src 'none'; """,
        new="""FILE_CSP = "default-src 'none'; """,
        tests=(
            "tests/test_server_m5p_security.py::test_e15_e16_active_documents_are_downloads",
            "tests/test_server_m5p.py::test_b3_an_image_is_served_inline_inside_a_sandbox",
        ),
    ),
    Mutant(
        # 디코딩 뒤 검사 제거 — 라우터의 `..` 검사는 디코딩 전 글자를 보므로 `%2e%2e` 가 지나간다.
        # manifest 가 마지막 문이지만 「안전하지 않은 경로는 400」이 사라진다(§4.6 · E1)
        name="shelf-path-check-before-decode",
        path="src/remote_ci_monitor/shelf_server.py",
        old=(
            "        if not shelf_rules.safe_member(rel):\n"
            '            raise ApiError(400, "bad path")\n'
        ),
        new="",
        tests=(
            "tests/test_server_m5p_security.py::test_e1_to_e7_unsafe_paths_after_decoding_are_400",
        ),
    ),
    Mutant(
        # 보관함 zip 이 M5e 전송 슬롯(2)을 같이 쓴다 — 내려받기 둘이 원격 keep 잡의 묶음 업로드를
        # 503 으로 막고, 워커는 그 503 을 다시 시도하지 않는다(결정 148 · 검토 P0-4)
        name="shelf-zip-uses-m5e-slots",
        path="src/remote_ci_monitor/shelf_server.py",
        old="        self.shelf_slots = threading.BoundedSemaphore(SHELF_TRANSFER_SLOTS)\n",
        new="        self.shelf_slots = self.transfer_slots  # type: ignore[attr-defined]\n",
        tests=("tests/test_server_m5p_remote.py::test_b9_shelf_zips_never_take_the_upload_slots",),
    ),
    Mutant(
        # Host 허용 목록을 건너뜀 — DNS 재바인딩으로 외부 웹페이지가 보관 파일을 읽는다(결정 148)
        name="shelf-host-allowlist-skipped",
        path="src/remote_ci_monitor/shelf_server.py",
        old="        if self._token() is None and not app.shelf_host_ok(host):",
        new="        if False:",
        tests=(
            "tests/test_server_m5p_security.py::test_e22_a_foreign_host_gets_421_on_every_shelf_route",
        ),
    ),
    # ── M5q A0 — 서버 wheel 이 릴리스 wheel 과 같은 파일을 싣는다 (`docs/m5q-workplan.md` §6 S1) ──
    Mutant(
        # skills 를 다시 뺀다 — 서버 wheel 로 깐 클라이언트의 `rcm skills` 가 SKILL.md 를 못 쓴다
        name="client-wheel-drops-skills",
        path="src/remote_ci_monitor/clientwheel.py",
        old='ASSET_DIRS = ("web", "templates", "skills")',
        new='ASSET_DIRS = ("web", "templates")',
        tests=(
            "tests/test_client_wheel.py::"
            "test_s1_the_wheel_carries_every_file_of_the_package_folder",
        ),
    ),
    # ── M5p P1 — 보관함의 규칙 · 저장 · 청소 (docs/m5p-workplan.md §10) ──
    Mutant(
        # 행을 먼저 deleted 로 — 지우다 실패하면 폴더는 남았는데 색인은 「지웠다」(결정 134)
        name="shelf-mark-before-delete",
        path="src/remote_ci_monitor/janitor.py",
        old="""        try:
            remove_under_root(folder, root)
        except OSError as e:
            code = f"delete_{_errname(e)}"
""",
        new="""        self.store.mark_shelf(
            job_id, shelf_rules.STATE_DELETED, now, only_from=live, total_bytes=0
        )
        try:
            remove_under_root(folder, root)
        except OSError as e:
            code = f"delete_{_errname(e)}"
""",
        tests=("tests/test_janitor_m5p.py",),
    ),
    Mutant(
        # 1시간 규칙 제거 — 그림 격자 한 장마다 DB 쓰기가 나간다(§4.3 · 결정 132)
        name="shelf-touch-every-time",
        path="src/remote_ci_monitor/core/shelf.py",
        old="    return float(now) - float(prev_last_used) >= TOUCH_INTERVAL_SECONDS\n",
        new="    return True\n",
        tests=("tests/test_shelf_rules.py", "tests/test_store_m5p.py"),
    ),
    Mutant(
        # ack 미루기 제거 — 소유자가 받자마자 ack 하면 보관이 빈손이 된다(결정 130)
        name="shelf-ack-not-deferred",
        path="src/remote_ci_monitor/store.py",
        old="            if decision.purge and self._shelving(conn, job_id):\n",
        new="            if False:\n",
        tests=("tests/test_store_m5p.py",),
    ),
    Mutant(
        # keep 을 켤 때 ready 묶음을 안 본다 — 원격 잡의 ready 와 finish 사이에 켠 keep 은 행이
        # 영영 안 선다(§15.1 · A102 · A103)
        name="shelf-keep-on-skips-ready-bundle",
        path="src/remote_ci_monitor/store.py",
        old="        if _ready_bundle(conn, job_id):\n",
        new="        if False:\n",
        tests=("tests/test_store_m5p.py",),
    ),
    # ── M5p P3 — CLI · 웹 SPA · 알림 (docs/m5p-workplan.md §10) ──
    Mutant(
        # 옛 서버는 모르는 `keep` 을 거절하지 않고 무시한다 — 감지를 빼면 세션은 오지 않을 링크를
        # 기다린다(결정 143 · 검토 P0-3)
        name="shelf-health-detection-removed",
        path="src/remote_ci_monitor/cli.py",
        old='    if not isinstance(h, dict) or "shelf" not in h:\n'
        '        return f"server does not support --keep ({SHELF_SINCE})"\n',
        new='    if False:\n        return f"server does not support --keep ({SHELF_SINCE})"\n',
        tests=("tests/test_cli_m5p.py",),
    ),
    Mutant(
        # 알림 훅이 보관함 링크를 못 받는다(결정 144)
        name="notify-shelf-url-dropped",
        path="src/remote_ci_monitor/core/notify.py",
        old='        "RCM_SHELF_URL": sanitize_text(shelf_url),\n',
        new="",
        tests=("tests/test_notify_shelf_m5p.py", "tests/test_notify_rules.py"),
    ),
    Mutant(
        # 보관 대기를 0초로 — 복사가 몇 초 걸리는 평범한 잡이 늘 「still copying」 이 된다(결정 143)
        name="shelf-wait-skipped",
        path="src/remote_ci_monitor/cli.py",
        old="    deadline = time.monotonic() + SHELF_WAIT_SECONDS\n",
        new="    deadline = time.monotonic()\n",
        tests=("tests/test_cli_m5p.py",),
    ),
    Mutant(
        # SPA 링크가 public_url 로 만든 절대 주소를 쓴다 — 브라우저가 연 호스트와 다르면 다른
        # 출처로 간다(CG30 · 결정 148)
        name="web-shelf-link-absolute",
        path="src/remote_ci_monitor/web/app.js",
        old='return { text: text, href: shelfHref("/shelf/" + id + "/", lang), cls: s.state };',
        new="return { text: text, href: s.url, cls: s.state };",
        tests=("tests/web/shelf.test.js",),
        runner="node",
    ),
    Mutant(
        # `rcm shelf get` 이 받은 파일의 sha256 을 안 본다 — 잘리거나 바뀐 파일이 그대로 쓰인다(§16)
        name="shelf-get-skips-sha256",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "            if not isinstance(want, str) or "
            "_sha256_file(files / path) != want.lower():\n"
        ),
        new="            if not isinstance(want, str):\n",
        tests=("tests/test_cli_m5p_get.py",),
    ),
    Mutant(
        # 펼침이 macOS tar 의 AppleDouble 멤버를 그대로 만든다 — `._intro.png` 가 깨진 그림으로
        # 항목 페이지에 뜬다(2026-11-20 운영 잡 #3821)
        name="shelf-expand-keeps-apple-double",
        path="src/remote_ci_monitor/shelf_copier.py",
        old=(
            "            if reason is None and shelf_rules.apple_double_member(name):\n"
            "                reason = shelf_rules.SKIP_APPLE_DOUBLE\n"
        ),
        new="",
        tests=("tests/test_shelf_apple_double.py",),
    ),
    # ── M5o A — 같은 브랜치의 옛 잡을 치운다(supersede) ──
    Mutant(
        # 합류자 이름 검사 제거 — 다른 사람이 기다리는 잡을 내 push 가 죽인다(결정 113)
        name="m5o-supersede-ignores-joiners",
        path="src/remote_ci_monitor/core/supersede.py",
        old="if old.requester.name != owner or any(j.name != owner for j in old.joiners):",
        new="if old.requester.name != owner:",
        tests=("tests/test_supersede.py",),
    ),
    Mutant(
        # 업로드 중에 치움 — 새 잡의 업로드가 깨지거나 서버가 다시 뜨면 옛 잡도 새 잡도 없다
        # (결정 111 · A10 · A11)
        name="m5o-supersede-while-uploading",
        path="src/remote_ci_monitor/server.py",
        old="                self._no_supersede.add(job.id)\n",
        new=(
            "                self._no_supersede.add(job.id)\n"
            "        else:\n"
            "            self._supersede_after_queue(job.id)\n"
        ),
        tests=("tests/test_server_supersede.py",),
    ),
    Mutant(
        # 취소를 닫는 길이 N 을 잊는다 — 원격 워커가 `cancelled` 를 보고하면 요약이
        # `cancelled by superseded` 가 되고 `rcm wait` 는 따라갈 번호를 잃는다(결정 114)
        name="m5o-cancel-forgets-successor",
        path="src/remote_ci_monitor/worker.py",
        old="    if successor is not None:\n",
        new="    if False:\n",
        tests=("tests/test_server_supersede.py",),
    ),
    # ── M5o B — 실패를 이름으로 말한다 · 링크에 0.0.0.0 이 없다 (`docs/m5o-workplan.md` §3) ──
    Mutant(
        # 원격 finish 만 옛 요약으로 돌아간다 — 어느 레인이 집었나가 요약 글자를 바꾼다(B7)
        name="failure-summary-remote-old-text",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            code, args = oc.code, oc.args\n",
        new=(
            "            code, args = oc.code, oc.args\n"
            '            if code == "exit_code":\n'
            '                summary, code, args = outcome.summary("exit_code", code=rc)\n'
        ),
        tests=(
            "tests/test_failure_summaries_m5o.py::"
            "test_b7_local_lane_and_remote_worker_write_the_same_summary",
        ),
    ),
    Mutant(
        # `bind` 를 그대로 링크에 넣는다 — 운영 알림 3,721건의 `http://0.0.0.0:8787/...`
        name="notify-link-zero-address",
        path="src/remote_ci_monitor/config.py",
        old="    if bind not in ANY_BINDS:\n",
        new="    if True:\n",
        tests=("tests/test_notify_links_m5o.py",),
    ),
    Mutant(
        # 요약의 첫 이름이 경로 전체다 — 공개 문서에 작업 공간 구조가 실리고 80자가 경로로 찬다
        name="failure-summary-full-path",
        path="src/remote_ci_monitor/core/outcome.py",
        old='    name = parts[-1].strip()[:MAX_FAIL_ARG].strip() if parts else ""',
        new='    name = "/".join(parts)[:MAX_FAIL_ARG].strip() if parts else ""',
        tests=("tests/test_failure_summaries_m5o.py",),
    ),
    # ── M5o C — 프리셋을 파일에서 읽는다 · reload --dry-run (docs/m5o-workplan.md §4) ──
    Mutant(
        # 권한 검사가 없다 — 그룹 · 남이 쓸 수 있는 파일이 서버가 실행할 argv 를 정한다(결정 122)
        name="include-permission-check-removed",
        path="src/remote_ci_monitor/config.py",
        old="    if stat.S_IMODE(st.st_mode) & 0o022:",
        new="    if stat.S_IMODE(st.st_mode) & 0o000:",
        tests=("tests/test_config_include.py",),
    ),
    Mutant(
        # 들인 파일이 `[[repos]]` 를 가질 수 있다 — 토큰 파일 경로가 server.toml 밖으로
        # 샌다(결정 121)
        name="include-allows-repos",
        path="src/remote_ci_monitor/config.py",
        old='_INCLUDE_KEYS = frozenset({"presets"})',
        new='_INCLUDE_KEYS = frozenset({"presets", "repos"})',
        tests=("tests/test_config_include.py",),
    ),
    Mutant(
        # dry-run 이 미리 보기에서 멈추지 않고 대입까지 간다 — 「아무것도 안 바꿈」이
        # 거짓말이 된다(결정 124)
        name="reload-dry-run-assigns",
        path="src/remote_ci_monitor/server.py",
        old='            return {"dry_run": True, **files, **changed}\n',
        new="",
        tests=("tests/test_reload_dry_run.py",),
    ),
    # ── heartbeat 이 방금 넘긴 잡을 봐준다(2026-11-18, CI e2e 의 거짓 lost) ──
    # (옛 `heartbeat-spare-removed` 도 지웠다 — 봐줄 잡을 적던 집합에 쓰는 줄이 없어 늘 비어
    # 있었다. 그 규칙은 `t5-ignores-claims-settled` · `hb-stale-seq-judged` ·
    # `claim-settled-before-running` 이 감시한다)
    # (옛 `heartbeat-spare-claim-outside-lock` 은 지웠다 — 워커 프로토콜 2 에서 레거시 claim 이
    # 없어져 잠금 밖 claim 이 생길 코드가 없다. 그 규칙은 claim 트랜잭션이 얼리는 `claim_seq` 와
    # T5 판정이 지키고 `t5-ignores-claims-settled` · `hb-stale-seq-judged` ·
    # `claim-settled-before-running` 이 감시한다)
    # ── claim 이 정지를 같은 트랜잭션에서 다시 본다(2026-11-19, 정지 중 집기) ──
    Mutant(
        # 정지 검사가 없다 — 호출자의 `get_paused` 뒤에 걸린 정지를 놓치고 잡을 집는다
        name="claim-ignores-pause",
        path="src/remote_ci_monitor/store.py",
        old="            if conn.execute(_PAUSED_SQL).fetchone() is not None:\n",
        new="            if False:\n",
        tests=("tests/test_store.py",),
    ),
    # ── 이벤트 버스가 id 순서대로 큐에 넣는다(2026-11-20, PR #238 의 CI 에서 뒤집힘) ──
    Mutant(
        # offer 를 버스 잠금 밖으로 되돌린다 — 두 발행 스레드의 id 가 큐에서 뒤집히고, 뒤의 id 로
        # 다시 붙은 SSE 클라이언트는 앞의 id 를 못 받는다
        name="events-offer-outside-lock",
        path="src/remote_ci_monitor/events.py",
        old=(
            "            for sub in self._subs:\n"
            "                sub._offer(event)\n"
            "        return event\n"
        ),
        new=(
            "            subs = list(self._subs)\n"
            "        for sub in subs:\n"
            "            sub._offer(event)\n"
            "        return event\n"
        ),
        tests=("tests/test_events.py",),
    ),
    Mutant(
        # replay 를 버스 잠금 밖에서 넣는다 — 그 사이 발행된 새 이벤트가 replay 보다 먼저 온다
        name="events-replay-outside-lock",
        path="src/remote_ci_monitor/events.py",
        old=(
            "            for e in replay:\n"
            "                sub._offer(e)\n"
            "            self._subs.append(sub)\n"
            "        return sub\n"
        ),
        new=(
            "            self._subs.append(sub)\n"
            "        for e in replay:\n"
            "            sub._offer(e)\n"
            "        return sub\n"
        ),
        tests=("tests/test_events.py",),
    ),
    # ── M5n — 머신의 능력과 배치(docs/m5n-workplan.md §15) ──
    Mutant(
        # 세대가 다른 보고를 믿는다 — reload 로 바뀐 프리셋을 옛 보고로 판정해 집는다(결정 91)
        name="m5n-stale-generation-trusted",
        path="src/remote_ci_monitor/core/capability.py",
        old="    if report.generation != generation:",
        new="    if False:",
        tests=("tests/test_capability.py", "tests/test_server_m5n.py"),
    ),
    Mutant(
        # 자동 점검의 한 번 제한이 없다 — 실패한 점검이 스위퍼 주기마다 다시 걸린다(결정 95)
        name="m5n-auto-check-repeats",
        path="src/remote_ci_monitor/capabilities.py",
        old="                if self.store.auto_check_done(view.id, name, fp):\n",
        new="                if False:\n",
        tests=("tests/test_checks_sweeper.py",),
    ),
    Mutant(
        # 느린 프로브(timeout)가 지문에 들어간다 — 한 번 느렸을 뿐인데 「환경 바뀜」(결정 90)
        name="m5n-timeout-in-fingerprint",
        path="src/remote_ci_monitor/core/capability.py",
        old="for name, p in probes.items() if p.state != PROBE_TIMEOUT",
        new="for name, p in probes.items() if True",
        tests=("tests/test_capability.py",),
    ),
    Mutant(
        # `host` 범위를 다른 호스트까지 막는 것으로 — 같은 호스트의 두 워커는 그대로 동시에 돈다
        name="m5n-host-scope-wrong-host",
        path="src/remote_ci_monitor/store.py",
        old="(? IS NULL OR b.host_key IS NULL OR b.host_key = ?)",
        new="(? IS NULL OR b.host_key IS NULL OR b.host_key != ?)",
        tests=("tests/test_store_m5n.py",),
    ),
    Mutant(
        # 호스트를 모르면 `host` 범위를 지나친다 — 보고 없는 워커가 같은 컴퓨터의 시뮬레이터 잡과
        # 함께 돈다(§12 fail-open 금지 · 엣지 검증). 자리표시자 수는 그대로 둔다
        name="m5n-host-scope-unknown-passes",
        path="src/remote_ci_monitor/store.py",
        old="(? IS NULL OR b.host_key IS NULL OR b.host_key = ?)",
        new="((0 AND ? IS NULL) OR (b.host_key IS NOT NULL AND b.host_key = ?))",
        tests=("tests/test_m5n_edge.py",),
    ),
    Mutant(
        # 점검 기록 읽기가 다시 jobs 를 통째로 훑는다 — status · claim 이 보존 잡 수에 끌려간다
        # (M5f 결정 49 · 엣지 검증 실측 5만 행에서 628 ms)
        name="m5n-check-records-scan",
        path="src/remote_ci_monitor/store.py",
        old='f"{cols} WHERE worker_name = ? AND preset IN ({marks}){fp_sql} AND {shown} "',
        new='f"{cols} WHERE +worker_name = ? AND preset IN ({marks}){fp_sql} AND {shown} "',
        tests=("tests/test_m5n_edge.py",),
    ),
    Mutant(
        # 단계 중앙값이 다른 호스트로 물러난다 — 느린 호스트에서 「멈춘 듯」을 지어낸다(결정 102)
        name="m5n-step-median-other-host",
        path="src/remote_ci_monitor/core/queue.py",
        old="(host_step_medians.get((host, job.key)) if host is not None else None)",
        new="next((t for (_h, k), t in host_step_medians.items() if k == job.key), None)",
        tests=("tests/test_queue_m5n.py",),
    ),
    Mutant(
        # any-capable 잡을 집어도 풀이 안 바뀐다 — 표본 · 알림 · 풀 표시가 집지 않은 풀로 간다
        name="m5n-capable-claim-keeps-pool",
        path="src/remote_ci_monitor/store.py",
        old=(
            'sets += ", display_pool=COALESCE(display_pool, pool), pool=?"\n'
            "                params.append(pool)"
        ),
        new="pass",
        tests=("tests/test_store_m5n.py", "tests/test_server_m5n.py"),
    ),
    Mutant(
        # 빈 값이 전역 헬퍼(gh 활성 계정)를 비운다. 없으면 git 은 먼저 오는 전역 헬퍼의 토큰을 쓰고
        # 저장소 토큰 파일은 영영 안 읽힌다 — 2026-10-14 사고가 그대로 남는다
        name="repo-token-keeps-global-helper",
        path="src/remote_ci_monitor/gitops.py",
        old='env["GIT_CONFIG_VALUE_0"] = ""',
        new='env["GIT_CONFIG_VALUE_0"] = _credential_helper(credential)',
        tests=("tests/test_gitops_repo_token.py",),
    ),
    Mutant(
        # 제출 경로가 저장소 자격을 안 넘기면 단위 테스트는 다 초록인데 운영은 그대로 깨진다
        name="repo-token-not-passed-on-fetch",
        path="src/remote_ci_monitor/gitops.py",
        old=(
            'what="git fetch",\n        timeout=timeout,\n        log=log,\n'
            "        credential=credential,\n"
        ),
        new='what="git fetch",\n        timeout=timeout,\n        log=log,\n',
        tests=("tests/test_gitops_repo_token.py",),
    ),
    Mutant(
        name="remaining-floor",
        path="src/remote_ci_monitor/core/queue.py",
        old="return max(expected - elapsed, float(cfg.floor_remaining_seconds))",
        new="return expected - elapsed",
        tests=("tests/test_queue.py", "tests/test_progress.py"),
    ),
    Mutant(
        name="join-key-inputs",
        path="src/remote_ci_monitor/core/queue.py",
        old="canonical = [preset, dict(sorted(inputs.items())), source_identity]",
        new="canonical = [preset, source_identity]",
        tests=("tests/test_queue.py",),
    ),
    Mutant(
        name="restart-lost",
        path="src/remote_ci_monitor/store.py",
        old="recover_state = LOST",
        new='recover_state = "succeeded"',
        tests=("tests/test_store.py",),
    ),
    Mutant(
        name="stale-threshold",
        path="src/remote_ci_monitor/core/hostparse.py",
        old="return age > STALE_MULTIPLIER * interval_seconds",
        new="return age > 0 * interval_seconds",
        tests=("tests/test_hostparse.py", "tests/test_status_schema.py"),
    ),
    Mutant(
        name="top-first-sample",
        path="src/remote_ci_monitor/core/hostparse.py",
        old="user_s, sys_s, idle_s = matches[-1]",
        new="user_s, sys_s, idle_s = matches[0]",
        tests=("tests/test_hostparse.py",),
    ),
    Mutant(
        name="web-progress-partial-total",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "if (isNum(total) && total > 0 && isNum(done) && !(prog && prog.steps_total_partial)) {"
        ),
        new="if (isNum(total) && total > 0 && isNum(done)) {",
        tests=("tests/web/progress_overall.test.js",),
        runner="node",
    ),
    Mutant(
        name="web-progress-default-estimate",
        path="src/remote_ci_monitor/web/app.js",
        old='&& est.source !== "default"',
        new="",
        tests=("tests/web/progress_overall.test.js",),
        runner="node",
    ),
    Mutant(
        name="web-progress-full-bar",
        path="src/remote_ci_monitor/web/app.js",
        old="Math.max(0, Math.min(99, Math.floor(elapsed / expected * 100)))",
        new="Math.max(0, Math.min(100, Math.round(elapsed / expected * 100)))",
        tests=("tests/web/progress_overall.test.js",),
        runner="node",
    ),
    Mutant(
        name="web-not-moving-unknown",
        path="src/remote_ci_monitor/web/app.js",
        old='if (!Array.isArray(q)) return { kind: "unknown", lines: [] };\n    var lines = [];',
        new='if (!Array.isArray(q)) return { kind: "ok", lines: [] };\n    var lines = [];',
        tests=("tests/web/summary.test.js",),
        runner="node",
    ),
    Mutant(
        name="retention-active-guard",
        path="src/remote_ci_monitor/core/retention.py",
        old=(
            "    if state in TERMINAL_STATES:\n"
            "        return policy.failure_days * DAY_SECONDS\n"
            "    return None\n"
        ),
        new="    return policy.failure_days * DAY_SECONDS\n",
        tests=("tests/test_retention.py",),
    ),
    Mutant(
        name="gitref-leading-dash",
        path="src/remote_ci_monitor/core/gitref.py",
        old=(
            '    if ref.startswith("-"):\n'
            "        raise ValueError(\"ref must not start with '-'\")\n"
        ),
        new="",
        tests=("tests/test_gitref.py",),
    ),
    Mutant(
        name="priority-order",
        path="src/remote_ci_monitor/core/queue.py",
        old="key=lambda j: (-j.priority, j.id)",
        new="key=lambda j: j.id",
        tests=("tests/test_priority.py",),
    ),
    Mutant(
        name="admission-fail-open",
        path="src/remote_ci_monitor/core/admission.py",
        old=(
            "    if sample is None or (now - sample.sampled_at).total_seconds()"
            " > cfg.stale_seconds:"
        ),
        new="    if False:",
        tests=("tests/test_admission.py",),
    ),
    Mutant(
        name="admission-samples-any",
        path="src/remote_ci_monitor/core/admission.py",
        old="    if any(v is None for v in values):",
        new="    if all(v is None for v in values):",
        tests=("tests/test_admission.py",),
    ),
    Mutant(
        name="retention-budget-active",
        path="src/remote_ci_monitor/core/retention.py",
        old="        (i for i in inventory if i.evictable),",
        new="        (i for i in inventory),",
        tests=("tests/test_retention_workspace.py",),
    ),
    Mutant(
        name="retention-measure-fail-open",
        path="src/remote_ci_monitor/core/retention.py",
        old="        if v is None:\n            return None\n",
        new="        if v is None:\n            continue\n",
        tests=("tests/test_retention_workspace.py",),
    ),
    Mutant(
        name="retention-budget-unreachable",
        path="src/remote_ci_monitor/core/retention.py",
        old="        if not unreachable:\n",
        new="        if True:\n",
        tests=("tests/test_retention_workspace.py",),
    ),
    Mutant(
        name="manifest-link-escape",
        path="src/remote_ci_monitor/core/manifest.py",
        old=(
            '    if resolved == ".." or resolved.startswith("../") or resolved.startswith("/"):\n'
            '        raise ManifestError(f"link {path!r}: target escapes the workspace")\n'
        ),
        new="",
        tests=("tests/test_manifest.py",),
    ),
    Mutant(
        name="nowait-view-trusted",
        path="src/remote_ci_monitor/cli.py",
        old=(
            '    if not isinstance(view, dict) or not view.get("state"):\n'
            "        return None\n"
            "    try:\n"
            "        describe(view)  # 그려지는 문서만 쓴다(진짜 줄은 head 만 바꿔 다시 그린다)\n"
            "    except Exception:\n"
            "        return None\n"
            "    return view"
        ),
        new="    return view if isinstance(view, dict) else None",
        tests=("tests/test_nowait_resilience.py",),
    ),
    # ⑰ M5h 결정 63 — 이 폴백이 운영 잡 #162 에서 **성공한 스텝**을 범인으로 지목했다.
    Mutant(
        name="failed-step-fallback",
        path="src/remote_ci_monitor/core/progress.py",
        old="""    failed = next((s.name for s in steps if s.ok is False), None)
""",
        new="""    failed = next((s.name for s in steps if s.ok is False), None)
    if failed is None and exit_code not in (None, 0) and steps:
        failed = steps[-1].name
""",
        tests=("tests/test_progress_m5h.py", "tests/test_progress.py"),
    ),
    # ⑱ M5h 결정 66 — 취소·유실 잡은 아무 말도 안 한다. 분모에 넣으면 간헐 판정이 흐려진다.
    Mutant(
        name="failure-window-cancelled",
        path="src/remote_ci_monitor/store.py",
        old="""        states = (SUCCEEDED, FAILED, TIMED_OUT)
""",
        new="""        states = (SUCCEEDED, FAILED, TIMED_OUT, CANCELLED, LOST)
""",
        tests=("tests/test_store_m5h.py",),
    ),
    # ⑲ M5h §2.1 — 증거와 결과는 같은 커밋이다. 대장을 커밋 **뒤로** 옮기면(= 실패한 대장
    # 쓰기가 finish 를 되돌리지 못하면) 빨개져야 한다.
    # ㉔ 결정 73 — 사본 대신 원본을 열면 원본이 마이그레이션된다(user_version 7 → 16). 사고 그 자체.
    Mutant(
        name="offline-gc-opens-original",
        path="src/remote_ci_monitor/cli.py",
        old="        store = Store(copy, log=_err)",
        new="        store = Store(db, log=_err)",
        tests=("tests/test_offline_gc.py",),
    ),
    # ㉕ 결정 78 — 「대장 행이 하나도 없다」 조건을 빼면 새 코드의 선언 라벨도 옮겨진다.
    Mutant(
        name="v16-without-ledger-check",
        path="src/remote_ci_monitor/store.py",
        old=""""WHERE state IN ('failed','timed_out') AND failed_step IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM job_failures WHERE job_failures.job_id=jobs.id)",""",
        new=""""WHERE state IN ('failed','timed_out') AND failed_step IS NOT NULL",""",
        tests=("tests/test_store_m5i.py",),
    ),
    # ㉗ M5l L1 — `_MIGRATIONS` 의 SQL 이 죽으면 `StoreError` 가 아니라 `sqlite3.Error` 다.
    # 그걸 안 잡으면 업그레이드 전에 잡으라던 바로 그 실패가 트레이스백이 된다(리뷰 #87 B P1).
    Mutant(
        name="offline-gc-ignores-sqlite-error",
        path="src/remote_ci_monitor/cli.py",
        old="""임시 디렉터리 안
    except (StoreError, sqlite3.Error) as e:
""",
        new="""임시 디렉터리 안
    except StoreError as e:
""",
        tests=("tests/test_offline_gc.py",),
    ),
    # ㉖ M5i I8 결정 81 — 정확한 파일명 검사를 빼면 이름이 달라도 200.
    Mutant(
        name="client-wheel-any-name",
        path="src/remote_ci_monitor/server.py",
        old="        if name != expected:\n            raise ApiError(\n                404,",
        new="        if False:\n            raise ApiError(\n                404,",
        tests=("tests/test_client_wheel.py",),
    ),
    Mutant(
        name="cancel-capability-skipped",
        path="src/remote_ci_monitor/server.py",
        old="if self.config.server.cancel_requires_submission_token and not token.admin:",
        new="if False and not token.admin:",
        tests=("tests/test_cancel_capability.py",),
    ),
    # ㉘ M5l S6 — leave 비밀은 그것을 받은 토큰 이름만 쓸 수 있다. 확인을 빼면 남의 비밀로 남을
    # 뺀다(리뷰 pr-110 B P1).
    Mutant(
        name="leave-binding-removed",
        path="src/remote_ci_monitor/server.py",
        old="                if participant != token.name:",
        new="                if False:",
        tests=("tests/test_cancel_capability_m5l.py",),
    ),
    Mutant(
        name="ledger-outside-tx",
        path="src/remote_ci_monitor/store.py",
        old="""            for seq, name in enumerate(fail_names, start=1):
                conn.execute(
                    "INSERT OR IGNORE INTO job_failures(job_id, name, seq) VALUES (?,?,?)",
                    (job_id, name, seq),
                )
            # 원격 잡의 보관 행은 묶음이 ready 일 때(잡이 아직 running 일 때) 섰다 — 잡 상태와 끝난
            # 시각은 위의 `_set_state` 가 같은 트랜잭션에서 채웠다(M5p §15.1).
            if bundle is not None:
                _upsert_bundle(
                    conn,
                    job_id,
                    bundle,
                    now=now,
                    ttl_hours=ttl_hours,
                    shelf_enabled=self.shelf_enabled,
                    shelf_available=self.shelf_available,
                )
            conn.execute("COMMIT")
""",
        new="""            if bundle is not None:
                _upsert_bundle(
                    conn,
                    job_id,
                    bundle,
                    now=now,
                    ttl_hours=ttl_hours,
                    shelf_enabled=self.shelf_enabled,
                    shelf_available=self.shelf_available,
                )
            conn.execute("COMMIT")
            for seq, name in enumerate(fail_names, start=1):
                conn.execute(
                    "INSERT OR IGNORE INTO job_failures(job_id, name, seq) VALUES (?,?,?)",
                    (job_id, name, seq),
                )
""",
        tests=("tests/test_store_m5h.py",),
    ),
    # ㉓ M5i 결정 76 — 공유 블록은 **일반 파일**의 `nlink > 1` 만이다. 디렉터리를 세면 ext4 에서
    # 모든 워크스페이스가 「지워도 안 는다」 쪽으로 새고, 바닥 규칙이 필요 이상 지운다.
    Mutant(
        name="retention-shared-any-inode",
        path="src/remote_ci_monitor/janitor.py",
        old="    if st.st_nlink > 1 and stat.S_ISREG(st.st_mode):\n",
        new="    if st.st_nlink > 1:\n",
        tests=("tests/test_janitor_m5i.py",),
    ),
    # ㉗ M5l L5 · 리뷰 pr-94 B-1 — 포트를 못 잡으면 DB 를 열지도 않는다. 순서를 되돌리면(먼저
    # Store, 그 다음 bind) 「Address already in use」 뒤에 DB 는 이미 새 버전이다.
    Mutant(
        name="serve-store-before-bind",
        path="src/remote_ci_monitor/server.py",
        old="""    began = time.monotonic()
    httpd = RcmHTTPServer((config.server.bind, config.server.port))
    bound_at = time.monotonic()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        store = Store(data_dir / "rcm.sqlite3")
    except BaseException:
        httpd.server_close()
        raise
""",
        # 시각 변수는 남긴다 — 변이본이 NameError 로 죽으면 엉뚱한 이유로 빨개진다
        new="""    began = time.monotonic()
    data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(data_dir / "rcm.sqlite3")
    httpd = RcmHTTPServer((config.server.bind, config.server.port))
    bound_at = time.monotonic()
""",
        tests=("tests/test_cli_serve_refusal.py",),
        # ㉗ M5l L2 — 크기를 모르는 채 지운 항목은 **개수로** 따로 센다. 0 으로 섞으면 영수증이
        # 「freed 0 B from 1 jobs」라고 확정한다(리뷰 #88 B1 — 실제 호출에서 그렇게 찍혔다).
    ),
    Mutant(
        name="retention-unknown-deleted-as-zero",
        path="src/remote_ci_monitor/janitor.py",
        old=(
            "            if item.bytes is None:\n"
            "                unknown += 1\n"
            "            else:\n"
            "                charged += item.bytes\n"
        ),
        new="            charged += item.bytes or 0\n",
        tests=("tests/test_janitor_m5l.py",),
        # ㉗ M5l L7 · pr-82 리뷰 P2 — 수집기 설치를 지우면 `page_errors()` 가 「page error collector
        # missing」으로 빨개져야 한다. 예전에는 `[]` 를 돌려줘 I5 의 0건 단언이 그대로 초록이었다.
    ),
    Mutant(
        name="web-page-error-collector-removed",
        path="tests/test_web_browser.py",
        old="""        self.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": PAGE_ERROR_COLLECTOR_JS},
            timeout=COLD_START_SECONDS,
        )
""",
        new="",
        tests=(
            "tests/test_web_browser.py::"
            "test_local_host_card_draws_the_disk_and_the_rcm_data_line_without_page_errors",
            "tests/test_web_browser.py::"
            "test_remote_worker_sample_is_a_host_card_and_recent_has_no_pool_host_header",
        ),
        needs_chrome=True,
        # ㉔ M5j G1 결정 84 — 마커 조회가 깨지면 `step_timeline` 은 `null` + 코드다. 빈 타임라인으로
        # 뭉개면 「스텝을 안 찍은 잡」과 「못 읽은 잡」이 같은 모양이 된다(fail-open 금지).
    ),
    Mutant(
        name="step-timeline-db-error-empty",
        path="src/remote_ci_monitor/server.py",
        old="""        except Exception as e:  # noqa: BLE001 — 깨진 payload 행도 DB 오류다
            doc["step_timeline"] = None
            doc["step_timeline_error_code"] = _error_code(e)
            return set()
""",
        new="""        except Exception:  # noqa: BLE001
            doc["step_timeline"] = step_timeline_json(None)
            return set()
""",
        tests=("tests/test_step_timeline.py",),
    ),
    # ㉗ M5j G4 결정 85 — 검사가 아무것도 「없다」고 하지 않으면 없는 도구로도 프로세스가 뜬다.
    Mutant(
        name="requires-check-skipped",
        path="src/remote_ci_monitor/runner.py",
        old="    return [name for name in requires if find_tool(name, path) is None]\n",
        new="    return []  # noqa: mutant\n",
        tests=("tests/test_requires.py",),
    ),
    # ㉘ M5l S1 — 상대 PATH 항목은 프로세스가 뜨는 워크스페이스 기준이다. 검사 프로세스의 cwd 로
    # 풀면 서버 폴더의 `tools/fvm` 으로 통과하고 워크스페이스의 것은 못 찾는다(fail-open).
    Mutant(
        name="requires-path-server-cwd",
        path="src/remote_ci_monitor/runner.py",
        old="    base = os.fspath(cwd) if cwd is not None else os.getcwd()\n",
        new="    base = os.getcwd()  # noqa: mutant\n",
        tests=("tests/test_requires_m5l.py",),
    ),
    # ㉙ M5l S4 — preflight 직전의 취소 확인이 없으면 자재화 중 취소한 잡이 `tool_missing` 이 된다.
    Mutant(
        name="requires-cancel-ignored",
        path="src/remote_ci_monitor/runner.py",
        old="            if observer.should_cancel():\n                at = now_fn()\n",
        new="            if False:  # noqa: mutant\n                at = now_fn()\n",
        tests=("tests/test_requires_m5l.py",),
    ),
    Mutant(
        name="web-host-panel-follows-load",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            'var want = choice === "open" ? true : choice === "closed" ? false '
            ": (d.alert || det.open);"
        ),
        new='var want = choice === "open" ? true : choice === "closed" ? false : d.warn;',
        tests=(
            "tests/test_web_browser.py::"
            "test_a_busy_host_does_not_open_the_host_panel_and_flipping_the_verdict_moves_nothing",
            "tests/test_web_browser.py::"
            "test_a_stale_sample_opens_the_host_panel_once_and_nothing_closes_it_again",
        ),
        needs_chrome=True,
    ),
    Mutant(
        name="web-host-busy-no-history",
        path="src/remote_ci_monitor/web/app.js",
        old='var limit = prev === "busy" ? BUSY_OFF : BUSY_ON;',
        new="var limit = BUSY_ON;",
        tests=("tests/web/host_hysteresis.test.js",),
        runner="node",
    ),
    Mutant(
        name="step-stuck-ignores-step-median",
        path="src/remote_ci_monitor/core/queue.py",
        old="        step_stuck = current_seconds > threshold",
        new="        step_stuck = silent",
        tests=("tests/test_queue.py",),
    ),
    Mutant(
        name="web-quiet-is-actionable",
        path="src/remote_ci_monitor/web/app.js",
        old='"blocked_by_group", "overdue", "paused"];',
        new='"blocked_by_group", "overdue", "paused", "quiet"];',
        tests=("tests/web/summary.test.js",),
        runner="node",
    ),
    Mutant(
        name="web-progress-sub-full-bar",
        path="src/remote_ci_monitor/web/app.js",
        old="out.pct = Math.min(99, pctOf(sub.done, sub.total));",
        new="out.pct = pctOf(sub.done, sub.total);",
        tests=("tests/web/progress_sub.test.js",),
        runner="node",
    ),
    Mutant(
        name="progress-sub-not-reset-by-step",
        path="src/remote_ci_monitor/core/progress.py",
        old="            sub, units, unit_pos, units_truncated = None, [], {}, False\n",
        new="",
        tests=("tests/test_progress_sub.py",),
    ),
    Mutant(
        name="version-settle-ignores-what-is-still-running",
        path="src/remote_ci_monitor/server.py",
        old="        busy = self._version_busy(row)",
        new="        busy = None",
        # 파일 전체가 아니라 이 둘 — 그 파일의 문서 잠금 절은 `docs/` 가 없는 사본에서 빨갛다
        tests=(
            "tests/test_server_release_versions.py::"
            "test_a_job_that_ends_during_a_round_leaves_the_row_running",
            "tests/test_server_release_versions.py::"
            "test_a_round_that_ends_first_waits_for_the_job_that_is_still_running",
        ),
    ),
    # ── M5s PR B — status · golive 역할 (docs/m5s-workplan.md §4.4 · §4.6) ──
    Mutant(
        # golive 의 release 를 되돌릴 수 없는 모드에서 뺀다 — 기본값이 release 인 프리셋을
        # rcm check 가 통과시켜, 손으로 한 번 돌린 golive 가 출시가 된다
        name="m5s-golive-release-not-irreversible",
        path="src/remote_ci_monitor/cli.py",
        old='"review": "submit", "golive": "release"}',
        new='"review": "submit"}',
        tests=(
            "tests/test_skills_templates.py::"
            "test_a_golive_preset_defaulting_to_release_fails_the_release_row",
        ),
    ),
    Mutant(
        # status.json 을 checked_at 이 아니라 measured_at 으로 잰다 — 늘 잡이 끝난 시각이 되어
        # 오래된 상태가 새것처럼 보인다
        name="m5s-status-age-ignores-checked-at",
        path="src/remote_ci_monitor/release_state.py",
        old='MEASURED_KEY: dict[str, str] = {"status.json": "checked_at"}',
        new="MEASURED_KEY: dict[str, str] = {}",
        tests=(
            "tests/test_release_state.py::"
            "test_status_is_the_latest_status_json_aged_from_checked_at",
        ),
    ),
    # ── M5s PR F — golive 라우트 (docs/m5s-workplan.md §4.5 · §7) ──
    Mutant(
        # golive release 의 admin 검사를 없앤다 — 클라이언트 토큰 하나로 출시를 걸 수 있다
        name="m5s-golive-release-without-admin",
        path="src/remote_ci_monitor/server.py",
        old='        if not token.admin:\n            raise ApiError(403, "going live',
        new='        if False:\n            raise ApiError(403, "going live',
        tests=("tests/test_release_golive.py::test_release_needs_an_admin_token",),
    ),
    Mutant(
        # 2(미승인)에도 반복한다 — golive 가 75 대신 2 로 승인을 기다리게 되고, 승인을 감시하는
        # 자동 출시가 된다(결정 201 · 236, #255 재검증 P2)
        name="m5s-golive-retries-not-approved",
        path="src/remote_ci_monitor/core/model.py",
        old="            and rc == self.retry_on_exit\n",
        new="            and rc in (self.retry_on_exit, 2)\n",
        tests=(
            "tests/test_release_golive.py::test_a_golive_release_that_ends_1_2_or_3_is_never_retried",
        ),
    ),
    # ── M5s PR E — status 라우트 · 역할별 창 · 검토 패널 (docs/m5s-workplan.md §4.4 · §3 #11) ──
    Mutant(
        # 역할 프리셋 잡 500개를 다시 한 창으로 읽는다 — 자주 도는 status 잡이 그 창을 채우면
        # plan · review 의 최신 문서가 null 이 되고 되돌릴 수 없는 문이 닫힌다
        name="m5s-release-view-one-shared-window",
        path="src/remote_ci_monitor/server.py",
        old="self.store.list_jobs_by_preset([preset_name], window)",
        new="self.store.list_jobs_by_preset([n for n in presets.values() if n], 500)",
        tests=(
            "tests/test_release_status_panel.py::"
            "test_release_status_panel_frequent_status_jobs_do_not_push_the_plan_out",
        ),
    ),
    Mutant(
        # status 행이 jobs[] 의 50 자리를 같이 쓴다 — 다른 역할의 행과 그 끝난 시각이 사라진다
        name="m5s-status-rows-crowd-jobs",
        path="src/remote_ci_monitor/release_state.py",
        old="            wants_row = status_rows < STATUS_ROWS_LIMIT\n",
        new="            wants_row = len(rows) < JOBS_LIMIT\n",
        tests=(
            "tests/test_release_status_panel.py::test_release_status_panel_status_rows_do_not_crowd_jobs",
        ),
    ),
    Mutant(
        # 필요 없는 잡의 묶음 목록까지 읽는다 — 5분마다 도는 status 잡 500개를 매 조회마다 다 연다
        name="m5s-release-view-reads-every-bundle",
        path="src/remote_ci_monitor/release_state.py",
        old="        if not wants_row and not missing:\n",
        new="        if False:\n",
        tests=(
            "tests/test_release_status_panel.py::"
            "test_release_status_panel_unneeded_status_bundles_are_not_read",
        ),
    ),
    Mutant(
        # 도는 status 잡이 Build·upload 행의 「지금 하는 일」이 된다
        name="m5s-web-status-job-is-what-runs-now",
        path="src/remote_ci_monitor/web/app.js",
        old='return j && isNum(j.id) && j.role !== "status"; })',
        new="return j && isNum(j.id); })",
        tests=("tests/web/store_status.test.js",),
        runner="node",
    ),
    Mutant(
        # 목록에 없는 상태 값을 그대로 믿는다 — `APPROVED` 같은 원문이 승인처럼 그려질 수 있다
        name="m5s-web-store-state-outside-the-list",
        path="src/remote_ci_monitor/web/app.js",
        old='var st = d && STORE_CHECK_STATES.indexOf(d.state) >= 0 ? d.state : "unknown";',
        new='var st = d && d.state ? String(d.state).toLowerCase() : "unknown";',
        tests=("tests/web/store_status.test.js",),
        runner="node",
    ),
    Mutant(
        # 행이 찼으면 문서 찾기까지 건너뛴다 — 묶음 없는 status 잡 셋이나 새 다른 역할 잡 50개
        # 뒤의 status.json · plan.json 을 잃는다(#254 격리 검증 P1)
        name="m5s-release-view-skips-documents-when-rows-are-full",
        path="src/remote_ci_monitor/release_state.py",
        old="        if not wants_row and not missing:\n",
        new="        if not wants_row:\n",
        tests=(
            "tests/test_release_status_panel.py::"
            "test_release_status_panel_full_status_rows_still_find_an_older_status_document",
            "tests/test_release_status_panel.py::"
            "test_release_status_panel_full_rows_still_find_an_older_plan_document",
        ),
    ),
    Mutant(
        # 프리셋마다 읽은 잡을 합친 뒤 새것부터 다시 세우지 않는다 — jobs[] 가 프리셋 순서가 되고
        # 「역할의 최신」이 옛 잡이 된다(#254 격리 검증 P2)
        name="m5s-release-view-merged-jobs-unsorted",
        path="src/remote_ci_monitor/server.py",
        old="        jobs = [by_id[i] for i in sorted(by_id, reverse=True)]\n",
        new="        jobs = list(by_id.values())\n",
        tests=(
            "tests/test_release_status_panel.py::"
            "test_release_status_panel_jobs_from_several_presets_are_newest_first",
        ),
    ),
    Mutant(
        # 실패한 「새로 조회」를 모른 척한다 — 예전 상태가 아무 말 없이 그려진다
        name="m5s-web-failed-check-silent",
        path="src/remote_ci_monitor/web/app.js",
        old="var lastFailed = newest && STORE_CHECK_FAILED[newest.state] &&",
        new="var lastFailed = false && newest && STORE_CHECK_FAILED[newest.state] &&",
        tests=("tests/web/store_status.test.js",),
        runner="node",
    ),
    # ── M5q PR A — 클라이언트가 서버 버전을 따라간다 (docs/m5q-workplan.md §6) ──
    Mutant(
        # 받은 바이트의 해시를 안 본다 — 깨지거나 바뀐 wheel 이 캐시에 들어가 실행된다(결정 157)
        name="m5q-follow-sha-unchecked",
        path="src/remote_ci_monitor/follow.py",
        old="    if digest.hexdigest() != info.sha256:\n",
        new="    if False:\n",
        tests=("tests/test_follow_cache.py",),
    ),
    Mutant(
        # 기본값의 설치 종류 판정을 뒤집는다 — 개발 체크아웃이 운영 버전으로 바꿔치인다(결정 156)
        name="m5q-follow-editable-default-flipped",
        path="src/remote_ci_monitor/follow.py",
        old='MODE_FOLLOW if kind == "wheel" else MODE_INSTALLED',
        new='MODE_FOLLOW if kind != "wheel" else MODE_INSTALLED',
        tests=("tests/test_follow_rules.py",),
    ),
    Mutant(
        # 따라간 자식이 다시 따라간다 — 버전이 어긋나면 exec 고리가 된다(결정 161)
        name="m5q-follow-boot-loop",
        path="src/remote_ci_monitor/cli.py",
        old="    if follow.booted() is not None:\n",
        new="    if False:\n",
        tests=("tests/test_follow_cli.py",),
    ),
    Mutant(
        # 임시 폴더 없이 대상 폴더에 바로 푼다 — 풀다 실패하면 반쯤 푼 폴더가 남는다(§2.5)
        name="m5q-follow-unpack-in-place",
        path="src/remote_ci_monitor/follow.py",
        old='        tree = tmp / "tree"\n',
        new="        tree = clients / info.sha256[:16]\n",
        tests=("tests/test_follow_cache.py",),
    ),
    Mutant(
        # `rcm serve` 가 따라간다 — 서버가 정본이다(§2.3)
        name="m5q-follow-serve-follows",
        path="src/remote_ci_monitor/follow.py",
        old=(
            '    {"serve", "worker", "token", "init", "discover", "version", "skills", "doctor", '
            '"setup", "pair"}'
        ),
        new=(
            '    {"worker", "token", "init", "discover", "version", "skills", "doctor", "setup", '
            '"pair"}'
        ),
        tests=("tests/test_follow_rules.py",),
    ),
    Mutant(
        # health 의 wheel 경로를 그대로 믿는다 — 다른 경로 · 다른 버전의 파일을 받는다(R ② · ⑦)
        name="m5q-follow-health-path-unchecked",
        path="src/remote_ci_monitor/follow.py",
        old='    if path != "/client/" + wheel_filename(version):\n',
        new="    if False:\n",
        tests=("tests/test_follow_rules.py",),
    ),
    Mutant(
        # 받기 전체 제한을 버린다 — 응답 머리를 조금씩 흘리는 서버가 명령을 붙잡는다(#226 D1)
        name="m5q-follow-fetch-no-deadline",
        path="src/remote_ci_monitor/follow.py",
        old='    if got is _TIMEOUT:\n        raise FollowError("unreachable")\n',
        new="    if False:\n        pass\n",
        tests=("tests/test_follow_cache.py",),
    ),
    Mutant(
        # rename 에 진 쪽이 `.bad` 폴더를 받아들인다 — 남이 둔 폴더의 코드가 돈다(#226 D2)
        name="m5q-follow-race-loser-unchecked",
        path="src/remote_ci_monitor/follow.py",
        old="        entry = _entry_at(target, include_bad=False)\n",
        new="        entry = _entry_at(target, include_bad=True)\n",
        tests=("tests/test_follow_cache.py",),
    ),
    Mutant(
        # 캐시 뿌리의 부모가 남에게 열려 있어도 쓴다 — 남이 뿌리를 바꿔칠 수 있다
        name="m5q-follow-cache-parent-unchecked",
        path="src/remote_ci_monitor/follow.py",
        old="    if st is not None and st.st_mode & stat.S_IWOTH and",
        new="    if False and st is not None and st.st_mode & stat.S_IWOTH and",
        tests=("tests/test_follow_cache.py",),
    ),
    Mutant(
        # `rcm check` 의 client 행이 서버가 보낸 version 을 그대로 찍는다(#226 D3)
        name="m5q-check-row-unclean-version",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "    server_v = follow.clean(raw)\n"
            "    mine, theirs = _version_key(__version__), _version_key(server_v)\n"
        ),
        new=(
            "    server_v = raw\n"
            "    mine, theirs = _version_key(__version__), _version_key(server_v)\n"
        ),
        tests=("tests/test_follow_cli.py",),
    ),
    Mutant(
        # 클라이언트 버전 한 줄을 인증 전에 쓴다 — 토큰 없는 요청이 서버 로그를 채운다(결정 168)
        name="m5q-client-log-before-auth",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            t = self.app.require_client_token(self._token())\n"
            "            status, body = self.app.submit(self._json_body(), t, "
            'host=self.headers.get("Host"))\n'
            '            self.app.note_client(t.name, self.headers.get("User-Agent"))\n'
        ),
        new=(
            '            self.app.note_client("anonymous", self.headers.get("User-Agent"))\n'
            "            t = self.app.require_client_token(self._token())\n"
            "            status, body = self.app.submit(self._json_body(), t, "
            'host=self.headers.get("Host"))\n'
        ),
        tests=("tests/test_server_client_version_log.py",),
    ),
    Mutant(
        # 본 쌍을 기억하지 않는다 — 제출마다 한 줄이 남는다
        name="m5q-client-log-every-submit",
        path="src/remote_ci_monitor/server.py",
        old="            if pair in self._client_pairs:\n",
        new="            if False:\n",
        tests=("tests/test_server_client_version_log.py",),
    ),
    Mutant(
        # User-Agent 의 버전 형식을 안 본다 — 제어 문자 · 긴 값이 서버 로그에 그대로 찍힌다
        name="m5q-client-log-unchecked-agent",
        path="src/remote_ci_monitor/server.py",
        old="        if m is None or not valid_version(m.group(1)):\n",
        new="        if m is None:\n",
        tests=("tests/test_server_client_version_log.py",),
    ),
    Mutant(
        # 정보가 없어도 `rcm version` 둘째 줄을 쓴다 — 한 줄을 읽는 스크립트가 깨진다(결정 166)
        name="m5q-version-second-line-always",
        path="src/remote_ci_monitor/cli.py",
        old='    if setting.source == "default" and not (',
        new="    if False and not (",
        tests=("tests/test_cli_m5q_display.py",),
    ),
    Mutant(
        # `rcm check` 의 `client` 행이 따라가기 상태를 버린다
        name="m5q-check-row-drops-follow-tail",
        path="src/remote_ci_monitor/cli.py",
        old="    tail, hint_ok = _follow_tail(state)\n",
        new="    tail, hint_ok = _follow_tail(None)\n",
        tests=("tests/test_cli_m5q_display.py",),
    ),
    # ── M5q PR B1 — 원격 워커가 기동과 기동 등록 409 에서 따라간다 (docs/m5q-workplan.md §6) ──
    Mutant(
        # 등록이 버전을 보기 **전에** 그 워커의 도는 잡을 lost 로 닫는다 — 따라가기 전의 409 가
        # 잡을 잃게 한다(시나리오 b B17)
        name="m5q-worker-409-after-lost",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        if version != self.version:\n            # 이 검사는",
        new=(
            # 그 워커의 도는 잡을 lost 로 닫는다(옛 `mark_lost_for_worker` 는 지웠다)
            "        for _j in self.store.jobs_of_worker(token.name):\n"
            '            self.store.finish(_j.id, "lost", now=self.now_fn(), summary="lost")\n'
            "        if version != self.version:\n            # 이 검사는"
        ),
        tests=("tests/test_server_m5q_worker.py",),
    ),
    Mutant(
        # 409 본문에 `server_version` 을 싣지 않는다 — 워커가 ② 에서 따라갈 버전을 모른다(§5.3)
        name="m5q-worker-409-no-server-version",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                server_version=self.version,\n",
        new="",
        tests=("tests/test_server_m5q_worker.py", "tests/test_cli_worker_m5q.py"),
    ),
    Mutant(
        # 기동 ① 이 10분 기록을 쓴다 — 서버가 올라간 뒤 재시작한 워커가 옛 기록을 믿는다(§13 P2-7)
        name="m5q-worker-start-uses-the-record",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "        fresh=True,\n        environ=os.environ,\n"
            "        execve=args.follow_execve,\n        kind=kind,\n"
        ),
        new=(
            "        fresh=False,\n        environ=os.environ,\n"
            "        execve=args.follow_execve,\n        kind=kind,\n"
        ),
        tests=("tests/test_cli_worker_m5q.py",),
    ),
    Mutant(
        # 레인 재등록이 막혀도 종료 0 — 감독자가 다시 띄우지 않아 워커가 조용히 멈춘다(§14 B질문1)
        name="m5q-worker-lane-exit-zero",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                            self.exit_code = x.code\n",
        new="                            pass\n",
        tests=("tests/test_cli_worker_m5q.py",),
    ),
    Mutant(
        # `WorkerFollow` 가 `WorkerExit` 가 아니다 — B2 이전 빌드에서 레인 재등록 409 가 레인
        # 스레드를 예외로 죽인다(§14 B질문2)
        name="m5q-worker-follow-not-a-worker-exit",
        path="src/remote_ci_monitor/remote_worker.py",
        old="class WorkerFollow(WorkerExit):\n",
        new="class WorkerFollow(Exception):\n",
        tests=("tests/test_cli_worker_m5q.py",),
    ),
    # ── M5r PR A — rcm-ci-connect 스킬 템플릿 (docs/m5r-workplan.md §6) ──
    Mutant(
        # 포크 PR 을 rcm 모드로 둔다 — 남의 코드가 빌드 머신에서 돈다(결정 186)
        name="m5r-resolve-trusts-forks",
        path=T + "rcm_ci_config.py",
        old="    if fork:\n",
        new="    if False:\n",
        tests=("tests/test_ci_connect_config.py",),
    ),
    Mutant(
        # 틀린 설정을 「파일 없음」처럼 지나간다 — bad_file 이 경고 없이 사라진다
        name="m5r-bad-file-not-github",
        path=T + "rcm_ci_config.py",
        old="    if error is not None:\n",
        new="    if False:\n",
        tests=("tests/test_ci_connect_config.py",),
    ),
    Mutant(
        # rcm-only 갈래를 대체 갈래에 넣는다 — macOS 러너 부족이 dev 머지를 다시 막는다(결정 195)
        name="m5r-rcm-only-leg-in-late",
        path=T + "rcm_ci_config.py",
        old='if where(leg) == "rcm") if cfg.fallback',
        new='if where(leg) in ("rcm", "rcm-only")) if cfg.fallback',
        tests=("tests/test_ci_connect_config.py",),
    ),
    Mutant(
        # 대기 잡이 rcm 의 failure 를 대체로 읽는다 — 빨간 코드가 ubuntu 갈래로 통과한다(결정 180)
        name="m5r-wait-failure-falls-back",
        path=T + "rcm_ci_wait.py",
        old='return Waited("fail", "failed", job)',
        new='return Waited("fallback", "failed", job)',
        tests=("tests/test_ci_connect_wait.py",),
    ),
    Mutant(
        # creators 거르기를 지운다 — 아무 계정이 올린 success 로 통과한다(결정 179)
        name="m5r-creators-not-filtered",
        path=T + "rcm_ci_config.py",
        old="        elif creators and login not in creators:\n            continue\n",
        new="",
        tests=("tests/test_ci_connect_wait.py",),
    ),
    Mutant(
        # verdict 가 `ran` 을 보지 않는다 — 아무것도 안 돈 대체가 success 로 보인다(검토 P0-2)
        name="m5r-verdict-ignores-ran",
        path=T + "rcm_ci_wait.py",
        old='if job(name).get("result") == "success" and expected and ran == expected:',
        new='if job(name).get("result") == "success":',
        tests=("tests/test_ci_connect_wait.py",),
    ),
    Mutant(
        # 훅이 GitHub 이 넘겨받은 커밋을 덮는다(결정 185)
        name="m5r-hook-overwrites-taken-over",
        path=T + "rcm_ci_status.py",
        old='    if top is not None and cc.read_word(top.get("description"))[0] == "taken-over":\n',
        new="    if False:\n",
        tests=("tests/test_ci_connect_status.py",),
    ),
    Mutant(
        # 환경 탓 실패(종료 75)를 코드의 실패로 올린다 — 빨강 하나가 dev 머지를 막는다(결정 189)
        name="m5r-exit-75-is-failure",
        path=T + "rcm_ci_config.py",
        old="        if exit_code == EX_TEMPFAIL:\n",
        new="        if False:\n",
        tests=("tests/test_ci_connect_config.py", "tests/test_ci_connect_status.py"),
    ),
    Mutant(
        # 감시가 포크 PR 을 받는다 — 남의 코드를 rcm 에 낸다(결정 186)
        name="m5r-watch-takes-fork-prs",
        path=T + "rcm_ci_watch.py",
        old='            if cc.is_fork(self.repo.github, p.get("head_repo"), p.get("author")):\n',
        new="            if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    # ── M5r R15 — 대체 없이 rcm 만 쓰는 레포 (docs/m5r-workplan.md §13) ──
    Mutant(
        # 잡 스크립트가 올린 결과 위에 감시가 running 을 올린다. 결과가 가려진다(결정 198)
        name="m5r-watch-pending-over-a-result",
        path=T + "rcm_ci_watch.py",
        old='        if top is not None and top.get("state") != "pending":\n',
        new="        if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 잡 스크립트의 pending 을 감시의 running 으로 덮는다(결정 198)
        name="m5r-watch-overwrites-the-job-pending",
        path=T + "rcm_ci_watch.py",
        old="        ours = top is None or word in OWN_PENDING\n",
        new="        ours = True\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 대체 없는 레포에서도 멈춘 잡을 취소한다. 배포 때 큐를 멈추면 PR 이 error 다(결정 197)
        name="m5r-watch-no-fallback-still-cancels",
        path=T + "rcm_ci_watch.py",
        old='        if reason in STUCK_REASONS and entry.get("fallback") == "none":\n',
        new="        if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    # ── #245 격리 검증이 남긴 후속 (docs/m5r-workplan.md §13.8) ──
    Mutant(
        # 서버 재시작 순간의 제출 실패를 다시 내지 않고 곧바로 error 로 둔다. 다음 push 까지 머지가
        # 막힌다
        name="m5r-watch-no-submit-retry",
        path=T + "rcm_ci_watch.py",
        old="            if reason in RETRY_REASONS and tries < SUBMIT_RETRIES:\n",
        new="            if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # `--check` 가 서비스 venv 의 rcm 을 알아보지 못한다. 배포 중 checkout 이 바뀌는 사이 제출이
        # 실패할 수 있다
        name="m5r-watch-check-misses-service-venv",
        path=T + "rcm_ci_watch.py",
        old="    if found and os.access(found, os.X_OK) and in_service_venv(found):\n",
        new="    if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 닫힌 PR 의 잡을 남이 합류했어도 취소한다. 합류한 남의 검사가 같이 죽는다
        name="m5r-watch-cancels-a-joined-job",
        path=T + "rcm_ci_watch.py",
        old='            alone = requester.get("label") == by_label() and not doc.get("joiners")\n',
        new="            alone = True\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    # ── #246 격리 검증이 찾은 것 ──
    Mutant(
        # 서버가 더 새 커밋으로 풀어 받은 제출을 닫힌 PR 의 잡으로 보고 취소한다. 그 커밋은 이미 본
        # sha 라 다시 내지 않아 머지가 막힌다
        name="m5r-watch-cancels-a-moved-submission",
        path=T + "rcm_ci_watch.py",
        old="            heads |= {\n",
        new="            heads |= set() and {\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 다시 열린 PR 의 head 가 취소한 커밋이면 이미 본 sha 로 건너뛴다. 그 PR 은 끝내 막힌다
        name="m5r-watch-reopened-pr-stays-gone",
        path=T + "rcm_ci_watch.py",
        old='        reopened = shas[sha] if word == "gone" else None\n',
        new="        reopened = None\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 다시 열린 PR 에서 취소한 그 잡의 끝 상태(알림 훅의 `unavailable · #N · cancelled`)를
        # 남이 다룬 것으로 본다. 다시 내지 않아 PR 이 error 로 막힌다(#246 재검증)
        name="m5r-watch-reopened-hook-status-blocks",
        path=T + "rcm_ci_watch.py",
        old="            mine = same_job or at is None",
        new="            mine = at is None",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 열린 PR 목록의 첫 쪽만 읽는다. 100개 너머의 PR 은 내지 않고 닫힌 것으로 본다
        name="m5r-watch-reads-one-page-of-pulls",
        path=T + "rcm_ci_watch.py",
        old="""            while 'rel="next"' in reply.headers.get("link", ""):\n""",
        new="            while False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    # ── 짝지은 client.toml 의 감시는 서버를 확인한 뒤에만 토큰을 싣는다 (dev-lite CW1 · CW4) ──
    Mutant(
        # 감시가 client.toml 의 pair_secret 을 읽지 않는다. 짝지은 머신의 토큰이 확인 없이 나간다
        name="ci-watch-ignores-pair-secret",
        path=T + "rcm_ci_watch.py",
        old='    if "pair_secret" not in raw:\n',
        new="    if True:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 바퀴 앞의 확인을 건너뛴다. 확인이 안 된 바퀴에도 GitHub 을 읽고 다닌다
        name="ci-watch-round-skips-pair-check",
        path=T + "rcm_ci_watch.py",
        old="            gate.ensure()  # mutcheck: ci-watch-round-skips-pair-check\n",
        new="            pass\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # `rcm` 하위 프로세스(토큰을 env 로 싣는다) 앞에서 확인을 다시 보지 않는다
        name="ci-watch-rcm-skips-pair-check",
        path=T + "rcm_ci_watch.py",
        old="            self.gate.ensure()  # mutcheck: ci-watch-rcm-skips-pair-check\n",
        new="            pass\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # `GET /jobs/<n>` 앞에서 확인을 다시 보지 않는다. 끝난 확인으로 토큰이 나간다
        name="ci-watch-job-skips-pair-check",
        path=T + "rcm_ci_watch.py",
        old="            self.gate.ensure()  # mutcheck: ci-watch-job-skips-pair-check\n",
        new="            pass\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # `--check` 가 확인 없이 whoami 에 토큰을 싣는다
        name="ci-watch-check-skips-pair-check",
        path=T + "rcm_ci_watch.py",
        old="        gate.ensure()  # mutcheck: ci-watch-check-skips-pair-check\n",
        new="        pass\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # hello 의 판정을 보지 않는다. 위장 서버의 답도 확인으로 친다
        name="ci-watch-pair-verdict-ignored",
        path=T + "rcm_ci_watch.py",
        old='        if answer.get("verdict") != "ok":\n',
        new="        if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 10분이 지나도 다시 hello 하지 않는다(rcm 클라이언트의 rehello 규칙과 달라진다)
        name="ci-watch-rehello-timer-ignored",
        path=T + "rcm_ci_watch.py",
        old="        if now - self._verified_at >= PAIR_REHELLO_SECONDS:\n",
        new="        if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 이름 URL 뒤의 주소가 바뀌어도 확인을 그대로 쓴다
        name="ci-watch-moved-address-kept",
        path=T + "rcm_ci_watch.py",
        old="        return got == self._addresses\n",
        new="        return True\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 꼴이 틀린 pair_secret 을 받아 들인다. rcm 클라이언트는 종료 2 로 멈춘다
        name="ci-watch-malformed-pair-secret-accepted",
        path=T + "rcm_ci_watch.py",
        old="    if not isinstance(value, str) or PAIR_SECRET_RE.fullmatch(value) is None:\n",
        new="    if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 짝지은 감시가 토큰을 실은 요청의 3xx 를 따라간다. 확인한 서버가 가리킨 다른 호스트로
        # Authorization 이 그대로 간다(rcm 클라이언트는 따르지 않는다)
        name="ci-watch-paired-follows-redirect",
        path=T + "rcm_ci_watch.py",
        old="    if paired:  # mutcheck: ci-watch-paired-follows-redirect\n",
        new="    if False:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # 이름 URL 의 주소 기준을 못 재도 확인으로 친다. 뒤에 처음 잰 주소가 기준이 되어 그 사이의
        # 이동이 숨는다
        name="ci-watch-unresolved-baseline-accepted",
        path=T + "rcm_ci_watch.py",
        old=(
            "            raise Unverified(  # mutcheck: ci-watch-unresolved-baseline-accepted\n"
            '                f"cannot resolve {self._name} to check the server at {self.dialed} "\n'
            '                f"({type(e).__name__}) — {UNVERIFIED_TAIL}"\n'
            "            ) from None\n"
        ),
        new="            return None\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # rcm 의 #! 에 적힌 상대 이름의 python 을 받는다. 감시의 PATH 에서 찾은 python 은 그 rcm 의
        # python 이라는 보장이 없다
        name="ci-watch-python-from-path",
        path=T + "rcm_ci_watch.py",
        old=(
            "    if python is None or not os.path.isabs(python):"
            "  # mutcheck: ci-watch-python-from-path\n"
        ),
        new="    if python is None:\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    Mutant(
        # hello 하위 프로세스 시한이 바퀴의 남은 시간을 보지 않는다. 바퀴 가운데 다시 확인하면 50초
        # 바퀴를 넘긴다
        name="ci-watch-hello-outlives-round",
        path=T + "rcm_ci_watch.py",
        old="        return min(HELLO_TIMEOUT, left)  # mutcheck: ci-watch-hello-outlives-round\n",
        new="        return HELLO_TIMEOUT\n",
        tests=("tests/test_ci_connect_watch.py",),
    ),
    # ── M5q PR B2 — 돌던 워커가 드레인하고 다시 실행한다 (docs/m5q-workplan.md §6) ──
    Mutant(
        # 드레인이 도는 잡을 기다리지 않는다 — 레인이 잡을 도는 중에 `stopping` 이 켜져 그 잡이
        # lost `worker stopped` 가 된다(§6 W6 · 시나리오 b B9)
        name="m5q-worker-drain-does-not-wait",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if not alive <= self._idle_lanes:\n",
        new="            if False:\n",
        tests=("tests/test_worker_m5q_drain.py",),
    ),
    Mutant(
        # 레인 맨 위의 드레인 검사를 지운다 — 드레인 중에도 새 claim 을 한다(시나리오 b B7)
        name="m5q-worker-lane-claims-while-draining",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if self._lane_waits(lane):\n",
        new="            if False and self._lane_waits(lane):\n",
        tests=("tests/test_worker_m5q_drain.py",),
    ),
    Mutant(
        # 300초 창을 지운다 — 버전이 오락가락하면 heartbeat 마다 재실행한다(시나리오 b E7 · G9)
        name="m5q-worker-drain-window-removed",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            ago = self._restarted_ago()\n",
        new="            ago = None\n",
        tests=("tests/test_worker_m5q_drain.py",),
    ),
    Mutant(
        # 설치본으로 다시 실행할 때 따라가기 변수를 지우지 않는다 — 옛 캐시 경로가 다음 프로세스로
        # 샌다(시나리오 b B8)
        name="m5q-worker-restart-keeps-follow-env",
        path="src/remote_ci_monitor/follow.py",
        old=(
            "    env = {k: v for k, v in environ.items() if k not in BOOT_ENV}\n"
            "    env[ENV_WORKER_RESTARTED_AT]"
        ),
        new="    env = dict(environ)\n    env[ENV_WORKER_RESTARTED_AT]",
        tests=("tests/test_cli_worker_m5q.py",),
    ),
    Mutant(
        # heartbeat 응답에 `server_version` 을 싣지 않는다 — 돌던 워커가 서버가 바뀐 것을
        # 모른다(B16)
        name="m5q-heartbeat-no-server-version",
        path="src/remote_ci_monitor/remote_workers.py",
        old='            "server_version": self.version,\n        }\n',
        new="        }\n",
        tests=("tests/test_server_m5q_worker.py",),
    ),
    # ── 작업이 길어진 원인을 막는 장치 (2026-11-20 사건 2 · 6c · 6d · 6e · 6f) ──
    Mutant(
        # 셸 치환을 「모르는 값」으로 보지 않는다 — `--title "$T"` 를 글자 그대로 재서 같은 명령의
        # 앞 `git commit` 까지 막는다(사건 6d)
        name="guard-naming-judges-shell-values",
        path="tools/guard_naming.py",
        old="    return SHELL_SUBST_RE.search(text) is not None\n",
        new="    return False\n",
        tests=("tests/test_guard_naming.py",),
    ),
    Mutant(
        # PR 본문 파일 이름을 안 본다 — 병렬 세션이 `pr.md` 를 서로 덮는다(사건 6e)
        name="guard-naming-any-body-file",
        path="tools/guard_naming.py",
        old="    if stem in SHARED_BODY_STEMS:\n",
        new="    if False:\n",
        tests=("tests/test_guard_naming.py",),
    ),
    Mutant(
        # REST 머지(`gh api -X PUT …/pulls/N/merge` · curl)를 못 알아본다 — 감시 스크립트가 pending
        # 체크를 두고 머지했다(사건 6c)
        name="guard-merge-misses-rest-merge",
        path="tools/guard_merge.py",
        old="    if rest and PUT_RE.search(flat) and url:\n",
        new="    if False:\n",
        tests=("tests/test_guard_merge.py",),
    ),
    Mutant(
        # 관문이 끝나지 않은 체크를 안 본다 — 「아직 도는데 머지」가 그대로 돌아온다(사건 6c)
        name="merge-pr-ignores-pending",
        path="tools/merge_pr.py",
        old='        if run.get("status") != "completed":\n            states[name] = "pending"\n',
        new='        if False:\n            states[name] = "pending"\n',
        tests=("tests/test_merge_pr.py",),
    ),
    Mutant(
        # 필수가 아닌 check-run 도 센다 — pending 이거나 실패한 GitHub Actions 잡이 머지를 막는다
        # (2026-11-20 오너 결정: GitHub CI 는 머지 조건이 아니다)
        name="merge-pr-counts-unrequired-checks",
        path="tools/merge_pr.py",
        old='        name = str(run.get("name", "?"))\n        if name not in required:\n',
        new='        name = str(run.get("name", "?"))\n        if False:\n',
        tests=("tests/test_merge_pr.py",),
    ),
    Mutant(
        # 룰셋의 필수 context 를 안 본다 — GitHub Actions 만 초록이고 `rcm/ci` 가 아직 없는데
        # 머지한다(2026-11-20 오너 결정: 필수 체크가 `rcm/ci` 로 바뀐다)
        name="merge-pr-ignores-required-contexts",
        path="tools/merge_pr.py",
        old="    missing = tuple(context for context in required if context not in states)\n",
        new="    missing = ()\n",
        tests=("tests/test_merge_pr.py",),
    ),
    Mutant(
        # 옛 DB 판과 빌드 판을 비교하지 않는다 — 같은 판 DB 도 막거나(오탐) 비교 없이 지나간다
        # (사건 6f: 개발 DB v7 → v24)
        name="guard-production-no-version-compare",
        path="tools/guard_production.py",
        old="    if have is None or want is None or have >= want:\n",
        new="    if have is None or want is None:\n",
        tests=("tests/test_guard_production_migration.py",),
    ),
    # ── #237 격리 검증이 찾은 가드의 구멍과 mutcheck 병렬 (2026-11-20) ──
    Mutant(
        # `-R o/r` 를 `pr` 앞에서만 본다 — `gh pr -R o/r merge 7` 이 관문을 돌아간다
        name="guard-merge-repo-after-pr",
        path="tools/guard_merge.py",
        old='r"pr\\s+" + REPO_OPT + r"merge\\b")',
        new='r"pr\\s+merge\\b")',
        tests=("tests/test_guard_merge.py",),
    ),
    Mutant(
        # 앞의 `GH_TOKEN=$(gh auth token …)` 대입을 shlex 에 맡긴다 — 명령 이름이 `auth` 가 되어 PR
        # 제목 · 본문 파일 검사가 꺼진다
        name="guard-naming-assignment-hides-command",
        path="tools/guard_naming.py",
        old="    rest = _drop_prefix(segment)\n",
        new="    rest = segment\n",
        tests=("tests/test_guard_naming.py",),
    ),
    Mutant(
        # GitHub 의 4xx 답(룰셋 API 403 · 404)을 「모름(3)」으로 센다 — 설명과 코드가 어긋난다
        name="merge-pr-4xx-is-unknown",
        path="tools/merge_pr.py",
        old="        return self.status is None or self.status >= 500\n",
        new="        return self.status is None or self.status >= 400\n",
        tests=("tests/test_merge_pr.py",),
    ),
    Mutant(
        # 결과를 끝난 순서대로 바로 찍는다 — 병렬 출력이 실행마다 달라지고 직렬과 어긋난다
        name="mutcheck-reports-in-finish-order",
        path="scripts/mutcheck.py",
        old="            results[index] = outcome\n            done.notify_all()\n",
        new=(
            "            results[index] = outcome\n"
            "            report(mutants[index], *outcome)\n"
            "            done.notify_all()\n"
        ),
        tests=("tests/test_mutcheck_parallel.py",),
    ),
    Mutant(
        # 변이 사본에서 바이트코드를 쓴다 — 원본이 변이와 같은 초에 쓰였고 변이가 같은 길이면 옛
        # `.pyc` 를 읽어 잡혀야 할 변이가 「초록」으로 보인다
        name="mutcheck-writes-bytecode",
        path="scripts/mutcheck.py",
        old=', "PYTHONDONTWRITEBYTECODE": "1"}\n',
        new="}\n",
        tests=("tests/test_mutcheck_parallel.py",),
    ),
    Mutant(
        # Chrome 파일을 그룹으로 묶지 않는다 — `-n` 에서 여러 워커가 동시에 Chrome 을 띄워 CDP 가
        # 마감을 넘긴다(rcm-ci 잡 #3861)
        name="conftest-chrome-not-grouped",
        path="tests/conftest.py",
        old='            return "chrome" if uses_chrome(',
        new='            return nodeid if True else "chrome" if uses_chrome(',
        tests=("tests/test_conftest_hygiene.py::test_chrome_modules_run_on_one_xdist_worker",),
    ),
    # ── #245 격리 검증이 남긴 후속 — 가드 · 시험 하네스 ──
    Mutant(
        # 옵션과 값을 붙여 쓴 `-Ro/r` 를 못 본다 — `gh pr -Ro/r merge 7` 이 관문을 돌아간다
        name="guard-merge-glued-repo-option",
        path="tools/guard_merge.py",
        old='REPO_OPT = r"(?:(?:-R\\s*|--repo[\\s=]+)\\S+\\s+)*"\n',
        new='REPO_OPT = r"(?:(?:-R|--repo)[\\s=]+\\S+\\s+)*"\n',
        tests=("tests/test_guard_merge.py",),
    ),
    Mutant(
        # 저장소 옵션을 한 번만 본다 — `gh -Ro/r -R x/y pr merge 1` 이 관문을 돌아간다(#246)
        name="guard-merge-one-repo-option",
        path="tools/guard_merge.py",
        old='REPO_OPT = r"(?:(?:-R\\s*|--repo[\\s=]+)\\S+\\s+)*"\n',
        new='REPO_OPT = r"(?:(?:-R\\s*|--repo[\\s=]+)\\S+\\s+)?"\n',
        tests=("tests/test_guard_merge.py",),
    ),
    Mutant(
        # `-n` 에서 `--dist` 를 loadgroup 으로 정하지 않는다 — addopts 에서 뺀 뒤로 Chrome 시험이
        # 여러 워커에 흩어진다
        name="conftest-dist-not-defaulted",
        path="tests/conftest.py",
        old='        config.option.dist = "loadgroup"\n',
        new="        pass\n",
        tests=("tests/test_conftest_hygiene.py::test_chrome_modules_run_on_one_xdist_worker",),
    ),
    Mutant(
        # timeout 때 e2e 하네스가 새 세션으로 띄운 서버 · 워커를 죽이지 않는다 — 다른 변이의 CPU 를
        # 먹으며 남는다
        name="mutcheck-timeout-spares-session-children",
        path="scripts/mutcheck.py",
        old="        _kill_sessions(env)\n",
        new="        pass\n",
        tests=("tests/test_mutcheck_parallel.py",),
    ),
    Mutant(
        # M5s C — 도는 잡의 「사람이 할 일」 표식을 이유가 무시한다: 로그인을 기다리는 출시 잡이
        # 「Needs a look」에 안 오르고 그냥 running(또는 stuck)으로 보인다(결정 213)
        name="action-needs-action-dropped",
        path="src/remote_ci_monitor/core/queue.py",
        old="    if progress is not None and progress.action is not None:\n",
        new="    if False:\n",
        tests=("tests/test_action_marker_m5s.py",),
    ),
    Mutant(
        # M5s C — code 어휘 검사를 뺀다: ESC 가 든 code 가 마커로 저장돼 stderr · 알림 env 로 흐른다
        name="action-code-any",
        path="src/remote_ci_monitor/core/progress.py",
        old="    if not ACTION_CODE_RE.fullmatch(code):\n",
        new="    if not code:\n",
        tests=("tests/test_action_marker_m5s.py",),
    ),
    Mutant(
        # M5s C — note 의 제어문자를 안 지운다: `\\r` 하나로 `rcm wait` 의 앞 줄을 지운다
        name="action-note-raw",
        path="src/remote_ci_monitor/core/progress.py",
        old='    text = clean_line(note)[:MAX_ACTION_NOTE].strip() if sep else ""\n',
        new='    text = note[:MAX_ACTION_NOTE].strip() if sep else ""\n',
        tests=("tests/test_action_marker_m5s.py",),
    ),
    Mutant(
        # M5s C — 플래그 없이도 4 로 돌아온다: 결정 234 는 4 를 `--return-on-action` 에만 묶었다.
        # 지금 `rcm wait` 를 쓰는 CI 가 표식 하나로 「끝났다」고 읽는다
        name="action-exit-4-without-flag",
        path="src/remote_ci_monitor/cli.py",
        old="        if not self.return_on_action or self._stopped(job):\n",
        new="        if self._stopped(job):\n",
        tests=("tests/test_action_marker_m5s.py",),
    ),
    Mutant(
        # M5s C(#251 격리 검증 P2) — 취소 중인 잡에서도 4 와 「needs action」 줄이 나온다. 그 잡은
        # 더 돌지 않으므로 「잡은 계속 돈다」는 약속이 거짓이 된다
        name="action-4-while-cancelling",
        path="src/remote_ci_monitor/cli.py",
        old="        return state in TERMINAL_STATES or state == CANCELLING\n",
        new="        return state in TERMINAL_STATES\n",
        tests=("tests/test_action_marker_m5s.py", "tests/test_web_schedule_m5s.py"),
    ),
    Mutant(
        # M5s G(#251 재검증 P3) — 실패 · 성공 · 만료로 끝난 잡에도 「needs action」 줄을 찍는다.
        # 받을 잡이 없는데 사람에게 할 일을 시킨다
        name="action-line-on-a-finished-job",
        path="src/remote_ci_monitor/cli.py",
        old="        return state in TERMINAL_STATES or state == CANCELLING\n",
        new="        return state in (CANCELLING, CANCELLED)\n",
        tests=("tests/test_web_schedule_m5s.py",),
    ),
    Mutant(
        # M5s C(#251 격리 검증 P2) — 한 줄 정리가 bidi 덮어쓰기를 남긴다: note 와 훅의 실패 이름이
        # 터미널 · 알림에서 거꾸로 보인다
        name="clean-line-keeps-bidi",
        path="src/remote_ci_monitor/core/progress.py",
        old="        and not 0x2028 <= cp <= 0x202E  # ",
        new="        and not 0x2028 <= cp <= 0x2029  # ",
        tests=("tests/test_action_marker_m5s.py", "tests/test_failure_summaries_m5o.py"),
    ),
    # ── M5s A — 예약 실행 (`docs/m5s-workplan.md` §4.1 · §7) ──
    Mutant(
        # 승격이 `not_before` 를 보지 않는다 — 15:00 예약이 건 즉시 돈다
        name="m5s-promote-ignores-not-before",
        path="src/remote_ci_monitor/store.py",
        old='"SELECT id FROM jobs WHERE state=? AND not_before IS NOT NULL AND not_before <= ? "',
        new='"SELECT id FROM jobs WHERE state=? AND not_before IS NOT NULL AND ? IS NOT NULL "',
        tests=(
            "tests/test_schedule_m5s.py::test_s1_promotion_waits_for_not_before_then_sets_queued_at",
            "tests/test_server_schedule_m5s.py::test_s1_the_tick_promotes_at_the_time_and_not_before",
        ),
    ),
    Mutant(
        # 만료가 시작 마감을 보지 않는다 — 마감이 있는 예약 · 대기 잡이 다음 주기에 전부 닫힌다
        name="m5s-expire-ignores-deadline",
        path="src/remote_ci_monitor/store.py",
        old='"AND start_deadline IS NOT NULL AND start_deadline < ? ORDER BY id",',
        new='"AND start_deadline IS NOT NULL AND ? IS NOT NULL ORDER BY id",',
        tests=(
            "tests/test_schedule_m5s.py::test_expiry_closes_a_promoted_job_only_after_its_deadline",
            "tests/test_server_schedule_m5s.py::"
            "test_s4_a_promoted_job_no_lane_takes_expires_at_the_deadline",
        ),
    ),
    # `m5s-immediate-run-joins-a-schedule`(`JOINABLE_STATES` 에 `scheduled` 를 넣는다)는 PR D 에서
    # 뺐다 — 합류 쿼리가 `not_before IS NULL` 로 예약에서 온 잡을 전부 거르므로(넘어온 P2) 그
    # 변이는 같은 동작의 변이가 됐다. 예약 행은 언제나 `not_before` 가 있다(`_create_job_tx` 가
    # 막는다). 「예약에 즉시 실행이 합류한다」는 아래 변이가 지킨다.
    Mutant(
        # 합류 쿼리가 예약에서 온 잡을 거르지 않는다 — 즉시 실행이 승격된 예약에 붙어 그 마감을
        # 물려받고 레인이 늦으면 `expired` 로 끝난다(#253 격리 검증 P1). 마감 없는 예약(반복의
        # 다음 시도, 결정 231)에 붙으면 `interval` 뒤로 밀린다 — 그래서 필터는 `not_before` 다(PR D)
        name="m5s-join-ignores-not-before",
        path="src/remote_ci_monitor/store.py",
        old='+ f"AND state IN ({marks}) AND not_before IS NULL ORDER BY id LIMIT 1",',
        new='+ f"AND state IN ({marks}) ORDER BY id LIMIT 1",',
        tests=(
            "tests/test_server_schedule_m5s.py::"
            "test_s8_an_immediate_run_does_not_join_a_promoted_schedule",
            "tests/test_retry_m5s.py::test_nothing_joins_a_promoted_retry_attempt",
        ),
    ),
    Mutant(
        # 시각을 준 제출이 합류한다 — 지금 도는 같은 입력의 잡에 붙어 「그 시각에」가 사라진다
        # (결정 226 · S19)
        name="m5s-scheduled-submission-joins",
        path="src/remote_ci_monitor/server.py",
        old="        want_join = want_join and schedule is None  # 예약은 합류 안 함(결정 226)\n",
        new="",
        tests=(
            "tests/test_server_schedule_m5s.py::"
            "test_s19_a_schedule_does_not_join_an_active_identical_job",
        ),
    ),
    # ── M5s G — 화면의 예약 · 표식 (`docs/m5s-workplan.md` §4.1 「표시」 · §4.3 · §4.7) ──
    Mutant(
        # 웹이 `needs_action` 을 모른다 — 로그인을 기다리는 출시 잡이 「Needs a look」에 안 오른다
        name="m5s-web-needs-action-not-actionable",
        path="src/remote_ci_monitor/web/app.js",
        old='var ACTIONABLE = ["needs_action", "worker_down",',
        new='var ACTIONABLE = ["worker_down",',
        tests=("tests/web/schedule_m5s.test.js",),
        runner="node",
    ),
    Mutant(
        # 예약을 못 읽은 풀을 건너뛴다 — 조회 실패가 「예약 없음」으로 그려진다(fail-open)
        name="m5s-web-scheduled-error-reads-as-empty",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            'return { kind: "error", rows: [], pools: {}, error: pl.scheduled_error || null, '
            "code: pl.scheduled_error_code || null };"
        ),
        new="continue;",
        tests=("tests/web/schedule_m5s.test.js",),
        runner="node",
    ),
    Mutant(
        # `rcm top` 이 예약 조회 실패를 빈 목록처럼 그린다(줄이 사라진다)
        name="m5s-top-scheduled-error-reads-as-empty",
        path="src/remote_ci_monitor/core/render_text.py",
        old='    if not isinstance(rows, list) or pool.get("scheduled_error"):\n',
        new="    if not isinstance(rows, list):\n        return []\n    if False:\n",
        tests=("tests/test_web_schedule_m5s.py",),
    ),
    Mutant(
        # 알림 실패가 0 이어도 배지를 그린다 — 늘 떠 있는 경고는 아무도 안 본다
        name="m5s-web-notify-badge-at-zero",
        path="src/remote_ci_monitor/web/app.js",
        old="if (!isNum(n) || n <= 0) return null;",
        new="if (!isNum(n)) return null;",
        tests=("tests/web/schedule_m5s.test.js",),
        runner="node",
    ),
    Mutant(
        # #257 검증 P1 — 예약을 못 읽었는데 「Nothing needs a look」(초록)을 그린다(fail-open)
        name="m5s-web-needs-a-look-ok-without-schedules",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "if (schedUnknown && !lines.length) "
            'return { kind: "unknown", lines: [], why: "scheduled" };'
        ),
        new="",
        tests=("tests/web/schedule_m5s.test.js",),
        runner="node",
    ),
    Mutant(
        # 예약 행 이유 칸이 note 를 escape 하지 않는다 — 잡이 찍은 `<img onerror>` 가 페이지에서
        # 돈다
        name="m5s-web-scheduled-note-unescaped",
        path="src/remote_ci_monitor/web/app.js",
        old="""title="' + esc(m.reason.text) + '">' + esc(m.reason.text) + "</span>\"""",
        new="""title="' + esc(m.reason.text) + '">' + m.reason.text + "</span>\"""",
        tests=(
            "tests/test_web_browser.py::"
            "test_scheduled_section_lists_my_schedule_with_cancel_and_the_header_counts_notify_failures",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 위쪽 요약의 표본 나이를 초마다 세지 않는다 — 값이 새로 와도 「1s 전」에 멈춘 듯 보인다
        name="web-host-summary-age-frozen",
        path="src/remote_ci_monitor/web/app.js",
        old='lab.setAttribute("data-tick", "pressure");',
        new="",
        tests=(
            "tests/test_web_browser.py::"
            "test_the_host_summary_counts_the_age_of_its_sample_every_second",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # #254 검증 P3 — 예약된 status 조회를 「가장 새 조회」로 친다: 앞선 실패 줄이 사라진다
        name="m5s-web-store-check-scheduled-hides-failure",
        path="src/remote_ci_monitor/web/app.js",
        old="if (!STORE_CHECK_NOT_A_RESULT[j.state] && (!newest || j.id > newest.id)) newest = j;",
        new="if (!newest || j.id > newest.id) newest = j;",
        tests=("tests/web/store_status.test.js",),
        runner="node",
    ),
    Mutant(
        # #257 재검증 P2 — 반복을 다 쓴 조회를 실패로 보지 않는다: 예전 문서를 아무 말 없이 그린다
        name="m5s-web-store-check-exhausted-not-failed",
        path="src/remote_ci_monitor/web/app.js",
        old="lost: 1, exhausted: 1, expired: 1 };",
        new="lost: 1, expired: 1 };",
        tests=("tests/web/store_status.test.js",),
        runner="node",
    ),
    Mutant(
        # H 실기 — 409 `schedule_exists` 가 「결과 모름」(3)이 된다: 같은 예약을 두 번 건 세션이
        # 잡이 생겼는지 몰라 다시 묻거나 기다린다
        name="m5s-cli-schedule-exists-is-unknown",
        path="src/remote_ci_monitor/cli.py",
        old='_REFUSED_CODES = ("release_route_required", "schedule_exists", "golive_running")',
        new='_REFUSED_CODES = ("release_route_required",)',
        tests=("tests/test_cli_schedule_m5s.py",),
    ),
    # ── M5s D — 종료코드 반복 (`docs/m5s-workplan.md` §4.2 · §7) ──
    Mutant(
        # 반복 선언이 없어도 75 를 반복한다 — rcm-ci 의 75(인프라 실패)가 10분마다 다시 돌아
        # 커밋 상태가 늦는다(§3 #1 · 결정 210 · S7)
        name="m5s-retry-without-declaration",
        path="src/remote_ci_monitor/core/model.py",
        old=(
            "            and self.retry_on_exit is not None\n"
            "            and not self.retry_disabled\n"
            "            and rc == self.retry_on_exit\n"
        ),
        new=(
            "            and not self.retry_disabled\n"
            "            and rc == (self.retry_on_exit or 75)\n"
        ),
        tests=(
            "tests/test_retry_m5s.py::"
            "test_s7_exit_75_without_a_retry_declaration_is_a_plain_failure",
        ),
    ),
    Mutant(
        # `retried` 가 `running` 에서만 가지 않는다 — 75 로 끝난 순간 들어온 사람의 취소를 덮고
        # 다음 시도까지 만든다(결정 225 · S20)
        name="m5s-retry-overrides-cancel",
        path="src/remote_ci_monitor/store.py",
        old="        if state == RETRIED:\n            only_from = (RUNNING,)\n",
        new="        if state == RETRIED:\n            only_from = None\n",
        tests=(
            "tests/test_retry_m5s.py::"
            "test_retried_only_leaves_running_and_a_cancel_in_between_makes_no_next_attempt",
            "tests/test_retry_m5s.py::"
            "test_s20_a_remote_75_after_a_cancel_closes_cancelled_with_no_next_attempt",
        ),
    ),
    Mutant(
        # 다음 시도를 supersede 의 「새 잡」으로 본다 — 옛 sha 를 물려받은 시도가 그 사이 같은
        # 브랜치에 들어온 더 새 커밋의 잡을 치운다(#256 격리 검증 P1)
        name="m5s-retry-attempt-supersedes-newer",
        path="src/remote_ci_monitor/core/supersede.py",
        old="    if new.retry_of is not None:\n        return []\n",
        new="",
        tests=(
            "tests/test_retry_m5s.py::test_a_retry_attempt_is_never_the_new_job_of_a_supersede",
        ),
    ),
    Mutant(
        # 승격된 다음 시도가 supersede 판정에 간다 — 위 변이의 방어가 없으면 더 새 커밋을 치운다
        name="m5s-promoted-retry-runs-supersede",
        path="src/remote_ci_monitor/server.py",
        old="            if job is not None and job.retry_of is not None:\n",
        new="            if False:\n",
        tests=(
            "tests/test_retry_m5s.py::"
            "test_a_promoted_retry_attempt_does_not_supersede_a_newer_commit",
        ),
    ),
    Mutant(
        # 로컬 레인이 `retried` 판정과 finish 사이의 취소를 닫지 않는다 — 잡이 `cancelling` 으로
        # 영영 남는다(#256 격리 검증 P2a)
        name="m5s-local-retry-race-left-cancelling",
        path="src/remote_ci_monitor/worker.py",
        old=(
            "        if not closed and oc.state == RETRIED:\n"
            "            # `retried` 는 `running` 에서만 간다"
        ),
        new="        if False:\n            # `retried` 는 `running` 에서만 간다",
        tests=(
            "tests/test_e2e_retry_m5s.py::"
            "test_a_cancel_between_the_verdict_and_the_finish_closes_cancelled",
        ),
    ),
    Mutant(
        # 로컬 레인이 반복할 시도의 묶음도 모은다 — 시도마다 묶음 파일이 쌓인다(#256 P2b)
        name="m5s-local-retry-collects-artifacts",
        path="src/remote_ci_monitor/worker.py",
        old="        bundle = None if retrying else self._collect_artifacts(",
        new="        bundle = None if False else self._collect_artifacts(",
        tests=(
            "tests/test_e2e_retry_m5s.py::"
            "test_a_local_keep_attempt_that_exits_75_leaves_no_bundle_and_no_shelf_row",
        ),
    ),
    Mutant(
        # `retried` finish 가 받은 묶음을 쓴다 — 중간 시도가 묶음 행과 보관 행을 남긴다(#256 P2b)
        name="m5s-retried-finish-writes-bundle",
        path="src/remote_ci_monitor/store.py",
        old="            only_from = (RUNNING,)\n            bundle = None\n",
        new="            only_from = (RUNNING,)\n",
        tests=(
            "tests/test_retry_m5s.py::test_a_retried_finish_writes_no_bundle_even_when_given_one",
        ),
    ),
    Mutant(
        # 원격 시도의 묶음을 `retried` 에서 만료시키지 않는다 — TTL 내내 남는다(#256 P2c)
        name="m5s-retried-remote-bundle-kept",
        path="src/remote_ci_monitor/store.py",
        old='WHERE job_id=? AND state=? AND expires_at > ?",',
        new='WHERE job_id=? AND state=? AND expires_at < ?",',
        tests=(
            "tests/test_retry_m5s.py::test_a_remote_bundle_of_a_retried_attempt_expires_at_once",
        ),
    ),
    Mutant(
        # 합류가 얼린 반복 정책을 보지 않는다 — 반복을 원하는 제출이 `retry: false` 잡에 붙어
        # 반복을 잃는다(#256 격리 검증 P2)
        name="m5s-join-ignores-retry-policy",
        path="src/remote_ci_monitor/store.py",
        old=(
            '    "AND retry_on_exit IS ? AND retry_interval_seconds IS ? '
            'AND retry_max_attempts IS ? "\n'
            '    "AND retry_disabled=? "\n'
        ),
        new=(
            '    "AND (retry_on_exit IS ? OR 1) AND (retry_interval_seconds IS ? OR 1) "\n'
            '    "AND (retry_max_attempts IS ? OR 1) AND (retry_disabled=? OR 1) "\n'
        ),
        tests=(
            "tests/test_retry_m5s.py::"
            "test_a_retry_wanting_submission_does_not_join_a_retry_false_job",
            "tests/test_retry_m5s.py::"
            "test_a_submission_after_a_reload_changed_max_attempts_does_not_join",
        ),
    ),
    # ── 개발 루프 도구 (2026-11-25) ──
    Mutant(
        # 시나리오 표지가 있는데 ID 가 하나도 없는 표를 통과시킨다 — 대조할 것이 없는데 「ok」라서
        # 검사하지 않은 명세가 검사한 것처럼 보인다(fail-open)
        name="scenario-trace-zero-ids-pass",
        path="tools/scenario_trace.py",
        old='        if not group["ids"]:\n',
        new="        if False:\n",
        tests=("tests/test_scenario_trace.py",),
    ),
    Mutant(
        # 아직 보고가 없는 rcm/ci 를 초록으로 읽는다 — status 가 「merge」를 권한다(격리 검증 F2)
        name="dev-batch-unreported-ci-success",
        path="tools/dev_batch.py",
        old='    found = ((c.pending, "pending"), (c.missing, "not reported"))\n',
        new='    found = ((c.pending, "pending"),)\n',
        tests=(
            "tests/test_dev_batch.py::"
            "test_status_never_reads_an_unfinished_check_or_an_old_marker_as_done",
        ),
    ),
    Mutant(
        # 다른 sha 에 단 `verified:` 표식을 지금 head 의 검증으로 센다(격리 검증 F2)
        name="dev-batch-stale-verified-yes",
        path="tools/dev_batch.py",
        old='    return "yes" if sha in marks else "stale" if marks else "no"',
        new='    return "yes" if marks else "no"',
        tests=(
            "tests/test_dev_batch.py::"
            "test_status_never_reads_an_unfinished_check_or_an_old_marker_as_done",
        ),
    ),
    Mutant(
        # porcelain 출력을 strip 한다 — 첫 줄 ` M docs/a.md` 가 `ocs/a.md` 가 되어 범위 밖으로
        # 보인다(격리 검증 F1)
        name="dev-batch-porcelain-first-line",
        path="tools/dev_batch.py",
        old="for entry in _git(*status, cwd=wt, strip=False).split",
        new="for entry in _git(*status, cwd=wt, strip=True).split",
        tests=(
            "tests/test_dev_batch.py::test_scope_reads_the_worktree_status_without_losing_characters",
        ),
    ),
    Mutant(
        # `@` 로 시작하는 커밋 경로를 버린다 — `git log --format=@%H` 를 한 줄기로 나누던 때의
        # 버그 꼴: `@src-config.py` 를 커밋 머리로 읽어 범위 밖인데 「scope ok」(2라운드 F1)
        name="dev-batch-scope-drops-at-paths",
        path="tools/dev_batch.py",
        old="touched += [(sha[:12], name) for name in names if name]",
        new='touched += [(sha[:12], name) for name in names if name and name[0] != "@"]',
        tests=(
            "tests/test_dev_batch.py::test_scope_sees_a_committed_path_that_looks_like_a_log_header",
        ),
    ),
    Mutant(
        # 상태 파일의 꼴 검사를 건너뛴다 — 문자열 owns · 없는 묶음을 가리키는 after 가 종료 3 이
        # 아니라 트레이스백 · 엉뚱한 범위가 된다(2라운드 F2 · F12)
        name="dev-batch-shape-check-skipped",
        path="tools/dev_batch.py",
        old="        if not all(shapes):\n",
        new="        if False:\n",
        tests=("tests/test_dev_batch.py::test_a_state_file_with_a_wrong_shape_is_corrupt",),
    ),
    Mutant(
        # 시험 출력의 집 경로를 `~` 로 바꾸지 않는다 — 영수증(PR 본문에 붙는다)에 개인 경로가
        # 남는다(2라운드 F13)
        name="redgreen-home-path-kept",
        path="tools/redgreen.py",
        old='[(Path(p), "<tmp>") for p in _temp_dirs()] + [(Path.home(), "~")]',
        new='[(Path(p), "<tmp>") for p in _temp_dirs()]',
        tests=("tests/test_redgreen.py::test_the_receipt_hides_a_path_under_the_home_folder",),
    ),
    Mutant(
        # 댓글을 읽기 **전에** verified 를 "no" 로 둔다 — 댓글 읽기가 실패해도 「no · verify ·
        # 종료 0」이 된다. 모르는 것을 아는 값으로 남기는 꼴(3라운드 H2)
        name="dev-batch-verified-default-before-read",
        path="tools/dev_batch.py",
        old="    cells: dict[str, str] = {}\n",
        new='    cells: dict[str, str] = {}\n    row["verified"] = "no"\n',
        tests=(
            "tests/test_dev_batch.py::"
            "test_a_read_that_did_not_answer_leaves_a_dash_never_a_known_value",
        ),
    ),
    Mutant(
        # 문서 끝까지 안 닫힌 펜스를 문제로 세지 않는다 — 펜스 뒤의 표지를 조용히 못 읽고
        # 통과한다(3라운드 H3)
        name="scenario-trace-unclosed-fence-ignored",
        path="tools/scenario_trace.py",
        old='    if fence:\n        message = f"the {fence} fence opened here never closes',
        new='    if False:\n        message = f"the {fence} fence opened here never closes',
        tests=(
            "tests/test_scenario_trace.py::"
            "test_an_unclosed_fence_is_a_format_problem_at_the_line_it_opened",
        ),
    ),
    Mutant(
        # 끊길 때 pytest 하나만 죽인다 — 시험이 띄운 자식이 남는다(3라운드 L1)
        name="redgreen-kills-only-pytest",
        path="tools/redgreen.py",
        old="                os.killpg(proc.pid, signal.SIGKILL)\n",
        new="                os.kill(proc.pid, signal.SIGKILL)\n",
        tests=(
            "tests/test_redgreen.py::"
            "test_a_signal_removes_the_worktrees_and_stops_the_whole_pytest_group",
        ),
    ),
    Mutant(
        # 잠긴(끊긴 add 의 initializing) 워크트리를 `--force` 하나로 지우려 한다 — 못 지우고,
        # 폴더를 지운 뒤의 prune 도 잠긴 등록은 남긴다(3라운드 M3)
        name="redgreen-locked-worktree-single-force",
        path="tools/redgreen.py",
        old='_git(root, "worktree", "remove", "-f", "-f", str(path))',
        new='_git(root, "worktree", "remove", "--force", str(path))',
        tests=("tests/test_redgreen.py::test_a_locked_worktree_left_by_a_cut_add_is_removed",),
    ),
    Mutant(
        # 404 가 아닌 브랜치 읽기 실패(502 …)도 「not pushed」로 읽는다 — 못 읽은 것을 「없다」로
        # 센다(4라운드 M4)
        name="dev-batch-branch-error-not-pushed",
        path="tools/dev_batch.py",
        old="            if error.status != 404:\n                raise\n",
        new="            if False:\n                raise\n",
        tests=(
            "tests/test_dev_batch.py::"
            "test_a_read_that_did_not_answer_leaves_a_dash_never_a_known_value",
        ),
    ),
    Mutant(
        # 끝난 check-run 의 모르는 결론(`weird`)을 거르지 않는다 — merge_pr 는 그것을 「ok」로
        # 센다(4라운드 M4)
        name="dev-batch-unknown-conclusion-ok",
        path="tools/dev_batch.py",
        old='                _need(done, path, f"unknown check-run conclusion {end!r}")\n',
        new='                _need(True, path, f"unknown check-run conclusion {end!r}")\n',
        tests=(
            "tests/test_dev_batch.py::"
            "test_a_read_that_did_not_answer_leaves_a_dash_never_a_known_value",
        ),
    ),
    Mutant(
        # scope 가 PR 의 diff 를 안 본다 — `merge -s ours` 가 dev 의 변경을 버려도 `--cc` 에는
        # 아무것도 없어 「scope ok」(4라운드 H2)
        name="dev-batch-scope-skips-pr-diff",
        path="tools/dev_batch.py",
        old='    touched += [("merge-result", name)',
        new='    touched += [] and [("merge-result", name)',
        tests=(
            "tests/test_dev_batch.py::"
            "test_scope_sees_paths_a_merge_that_kept_only_our_side_carries",
        ),
    ),
    Mutant(
        # xfail 을 돈 시험으로 센다 — 통과 하나와 xfail 하나인 파일 nodeid 가 「passed」(4라운드 M4)
        name="redgreen-xfail-counts-as-run",
        path="tools/redgreen.py",
        old='NOT_RUN = frozenset({"SKIPPED", "XFAIL", "XPASS"})',
        new='NOT_RUN = frozenset({"SKIPPED", "XPASS"})',
        tests=("tests/test_redgreen.py::test_an_xfail_next_to_a_passing_test_is_not_passed",),
    ),
    Mutant(
        # 건너뛴 시험의 요약 줄을 읽지 않는다 — 파일 · 클래스 · 매개변수 nodeid 의 건너뛴 시험이
        # 안 보여 영수증이 red-then-green(4라운드 H3)
        name="redgreen-skipped-lines-unread",
        path="tools/redgreen.py",
        old="(PASSED|FAILED|ERROR|XPASS|XFAIL|SKIPPED)",
        new="(PASSED|FAILED|ERROR|XPASS|XFAIL)",
        tests=("tests/test_redgreen.py::test_a_skipped_test_inside_a_requested_node_is_undecided",),
    ),
    Mutant(
        # 신호 막기를 try 밖에서 건다 — 막기 호출 안에서 처리기가 SystemExit 를 던지면 SIGTERM ·
        # SIGINT 가 막힌 채 남아 같은 pytest 워커의 다음 자식이 SIGTERM 을 못 받는다(rc -9,
        # 2026-11-25 dev rcm/ci #4136 · #4137 · #4165)
        name="redgreen-block-outside-try",
        path="tools/redgreen.py",
        old="    try:\n        signal.pthread_sigmask(signal.SIG_BLOCK, HELD)\n        yield\n",
        new="    signal.pthread_sigmask(signal.SIG_BLOCK, HELD)\n    try:\n        yield\n",
        tests=(
            "tests/test_redgreen.py::"
            "test_sm1_a_handler_that_fires_as_the_block_lands_leaves_no_mask",
        ),
    ),
    Mutant(
        # mkdtemp 를 신호 미룸 밖에서 부른다 — 만든 바로 뒤에 끊기면 tmp 를 몰라 임시 폴더가 남는다.
        # 시험은 신호를 주 스레드로 보내야 이것을 늘 잡는다(dev rcm-ci 4351, 프로세스로 보낸
        # 신호는 막지 않은 다른 스레드가 받아 마스크를 건너뛰었다)
        name="redgreen-mkdtemp-not-held",
        path="tools/redgreen.py",
        old="        with _held():  # 만든 바로 뒤에 끊겨도 tmp 를 안다 — finally 가 치운다\n",
        new="        if True:\n",
        tests=(
            "tests/test_redgreen.py::test_a_signal_right_after_mkdtemp_still_removes_the_folder",
        ),
    ),
    Mutant(
        # 표 바로 뒤의 앞 `|` 없는 행을 보지 않는다 — GFM 은 행으로 그리는데 대조하지 않고
        # 통과한다(4라운드 H1)
        name="scenario-trace-unpiped-row-ignored",
        path="tools/scenario_trace.py",
        old="        if after < len(lines) and after not in code and _row_like(lines[after]):\n",
        new="        if False:\n",
        tests=(
            "tests/test_scenario_trace.py::"
            "test_a_row_without_a_leading_pipe_right_after_the_table_is_a_format_problem",
        ),
    ),
    Mutant(
        # xfail 을 단 시험의 태그를 행의 증명으로 센다 — 실패해도 초록인 시험이 행을 채운다
        # (5라운드 H1)
        name="scenario-trace-xfail-counts-as-proof",
        path="tools/scenario_trace.py",
        old='    kind = "xfail" if name in ("xfail", "expectedfailure") else kind\n',
        new="    kind = kind\n",
        tests=(
            "tests/test_scenario_trace.py::"
            "test_a_tag_on_an_xfail_test_is_reported_like_a_skipped_one",
        ),
    ),
    Mutant(
        # add 의 잠금을 뺀다 — 동시에 add 한 세션들이 서로의 묶음을 덮어 하나만 남는다
        # (5라운드 M4)
        name="dev-batch-no-lock",
        path="tools/dev_batch.py",
        old="        fcntl.flock(handle, fcntl.LOCK_EX)\n",
        new="        pass\n",
        tests=("tests/test_dev_batch.py::test_concurrent_adds_keep_every_bundle",),
    ),
    # ── M5t-a PR2 — 환경 진단 rcm doctor (docs/m5t-workplan.md §7 「변이 검사」) ──
    Mutant(
        # doctor 가 판정 못 함(서버 불통 · 시한 초과 · 옛 서버)을 0 으로 끝낸다 — 「다 갖춤」과
        # 「알 수 없음」이 같은 0 이 되어 자동화가 모르는 머신을 준비됐다고 읽는다(결정 246)
        name="doctor-unknown-exits-0",
        path="src/remote_ci_monitor/core/doctor.py",
        old="    if undecided:\n        return EXIT_UNKNOWN\n",
        new="    if undecided:\n        return EXIT_OK\n",
        tests=(
            "tests/test_doctor.py::test_td34_exit_priority_is_problem_then_unknown_then_ok",
            "tests/test_doctor_cli.py::test_td3_a_probe_timeout_is_unknown_and_exits_3",
            "tests/test_doctor_cli.py::test_td4_an_unreachable_server_exits_3_not_0",
            "tests/test_doctor_cli.py::test_td5_an_older_server_without_the_new_keys_exits_3",
        ),
    ),
    Mutant(
        # `/worker/spec` 의 `unreachable_checks` 를 늘 빈 목록으로 낸다 — 원격 워커의 doctor 가
        # 영영 안 오는 `local_only` 점검을 「점검 필요」로 읽는다(TO18, 위임 결정 2)
        name="doctor-spec-unreachable-checks-empty",
        path="src/remote_ci_monitor/capabilities.py",
        old="                        if not self.check_reachable(remote, c)\n",
        new="                        if False\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_to18_worker_spec_names_the_checks_a_remote_worker_cannot_reach",
            "tests/test_doctor_cli.py::test_to18_doctor_reads_the_real_servers_unreachable_checks",
        ),
    ),
    Mutant(
        # 잘린 XML 의 plist(ExpatError — ValueError 가 아니다)를 잡지 않는다 — 설치 자리에 깨진
        # plist 하나만 있어도 `--service-file` 없는 doctor 가 traceback 으로 끝난다(P3 1라운드 HIGH)
        name="doctor-service-file-expat-uncaught",
        path="src/remote_ci_monitor/doctor.py",
        old=(
            "    except (ValueError, plistlib.InvalidFileException, xml.parsers.expat.ExpatError)"
            " as e:\n"
        ),
        new="    except (ValueError, plistlib.InvalidFileException) as e:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_an_unreadable_plist_in_launch_agents_is_named_and_exits_3",
            "tests/test_doctor_cli.py::"
            "test_an_unreadable_explicit_service_file_is_unknown_not_a_crash",
        ),
    ),
    Mutant(
        # `rcm check` · `rcm worker --check` 의 git 행이 shim 규칙 없이 `shutil.which` 를 쓴다 — CLT
        # 없는 Mac 에서 shim 을 「있음」으로 세고 그것으로 `git ls-remote` 를 돌려 설치 창을 띄운다
        # (P3 1라운드 MED, 검증자 1 #2)
        name="check-git-row-skips-shim-rule",
        path="src/remote_ci_monitor/cli.py",
        old='    git = runner.find_tool("git", path)\n',
        new='    git = shutil.which("git", path=path)\n',
        tests=(
            "tests/test_doctor_cli.py::test_worker_check_git_row_follows_the_shim_rule",
            "tests/test_doctor_cli.py::test_rcm_check_git_row_follows_the_shim_rule",
        ),
    ),
    Mutant(
        # 서버가 재지 않은 로컬 레인 프리셋(`preset_env` 에 없음)을 빈 「빠진 도구」로 읽어 ready 라
        # 부른다(P3 1라운드 MED, 검증자 1 #3)
        name="doctor-local-lane-unmeasured-ready",
        path="src/remote_ci_monitor/doctor.py",
        old="            if got is None and p.requires and row.counts:\n",
        new="            if False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_a_local_lane_preset_the_server_did_not_measure_is_unknown",
        ),
    ),
    Mutant(
        # 워커가 보낸 호스트 사실의 제어문자를 지우지 않는다 — ESC 가 `rcm machines` 의 터미널과
        # 웹에 그대로 나간다(P3 1라운드 MED, 검증자 2 #3)
        name="host-facts-control-chars-kept",
        path="src/remote_ci_monitor/capabilities.py",
        old="            out[key] = clean_line(value)[:HOST_FACT_MAX] or None\n",
        new="            out[key] = value[:HOST_FACT_MAX] or None\n",
        tests=(
            "tests/test_doctor_cli.py::test_host_facts_lose_control_characters_and_stop_at_64",
            "tests/test_doctor_cli.py::test_host_facts_lose_line_separators_and_bidi_controls",
        ),
    ),
    Mutant(
        # doctor 의 맨 바깥 경계가 없다 — 읽는 자리가 모르는 예외가 「판정 못 함」(종료 3)이 아니라
        # traceback 과 종료 1 로 끝난다(P3 2라운드 HIGH)
        name="doctor-boundary-removed",
        path="src/remote_ci_monitor/doctor.py",
        old="    except Exception as e:  # noqa: BLE001 — doctor 의 맨 바깥 경계\n",
        new="    except ZeroDivisionError as e:  # 변이: 경계가 없다\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_an_unexpected_error_is_could_not_decide_not_a_traceback",
        ),
    ),
    Mutant(
        # `reach` 가 서버 답의 모양을 보지 않는다 — HTML 200 · 빈 200 · [] · null · 칸 타입이 틀린
        # 답을 dict 로 믿고 쓰다 경계에 닿는다. 경계가 있어도 망가진 입력 표가 빨개진다(P3 2라운드)
        name="doctor-answer-shape-unchecked",
        path="src/remote_ci_monitor/doctor.py",
        old="            why = shape_problem(answer, ANSWER_SHAPES[route])\n",
        new="            why = None\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_a_server_answer_of_the_wrong_shape_is_named_and_exits_3",
        ),
    ),
    Mutant(
        # 필수 칸 검사를 끈다 — `{}` · 남의 서비스의 `{"status":"ok"}` · `version` 없는 health 를
        # rcm 서버의 답으로 믿고 0 이나 1 로 끝낸다. 생성형 표가 빨개진다(P3 3라운드 근본 원인)
        name="doctor-required-key-unchecked",
        path="src/remote_ci_monitor/doctor.py",
        old="                if sub.required:\n",
        new="                if False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_a_required_fact_the_server_did_not_give_is_never_exit_0_or_1",
        ),
    ),
    Mutant(
        # 서비스 파일 후보를 못 읽어 고른 파일이 없는데도 기본 PATH 를 짐작해 잰다 — 빠진 도구가
        # 종료 1 이 된다. 순서 표가 빨개진다(P3 3라운드 HIGH)
        name="doctor-unreadable-candidate-path-guessed",
        path="src/remote_ci_monitor/doctor.py",
        old="        elif skipped:\n",
        new="        elif False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_an_unreadable_service_file_leaves_the_path_unknown_in_every_order",
        ),
    ),
    Mutant(
        # `placement` 없는 옛 서버의 프리셋을 `pool` 로 짐작한다 — 빠진 도구가 종료 1 이 된다(TD5,
        # 메인 세션 결정: 모름 · 종료 3)
        name="doctor-older-server-read-as-pool",
        path="src/remote_ci_monitor/core/doctor.py",
        old="    if placement is None:\n",
        new='    if placement is None:\n        placement = "pool"\n    if False:\n',
        tests=(
            "tests/test_doctor_cli.py::test_td5_an_older_server_with_a_missing_tool_exits_3_not_1",
        ),
    ),
    Mutant(
        # 설정 파일이 어디에도 없는 coordinator 를 기본값(프리셋 없음 · 8787)으로 잰다 — 그 포트의
        # 아무 서버에 묻고 0 이나 「프리셋 없음」(1)으로 끝난다(P3 4라운드 HIGH)
        name="doctor-coordinator-defaults-trusted",
        path="src/remote_ci_monitor/doctor.py",
        old="        if path is None:  # 서버 설정 파일이 어디에도 없다\n",
        new="        if False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_a_coordinator_role_without_a_server_config_is_a_usage_error",
            "tests/test_doctor_cli.py::test_every_input_doctor_did_not_read_ends_in_2_or_3",
        ),
    ),
    Mutant(
        # 서비스 파일의 실행 인자(`--config` · `--port`)를 읽지 않는다 — 서비스가 X 로 떠도 표준
        # 자리나 기본값으로 잰다(P3 4라운드 HIGH)
        name="doctor-service-launch-ignored",
        path="src/remote_ci_monitor/doctor.py",
        old="        if sf.launch is None or sf.command != ROLE_COMMANDS.get(self.role):\n",
        new="        if True:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_the_service_files_config_argument_is_the_config_doctor_reads",
            "tests/test_doctor_cli.py::"
            "test_the_servers_service_arguments_and_environment_choose_the_port",
        ),
    ),
    Mutant(
        # 같은 자리에 못 읽은 형제 파일이 있어도 읽히는 파일로 잰다(P3 4라운드 LOW)
        name="doctor-unreadable-sibling-ignored",
        path="src/remote_ci_monitor/doctor.py",
        old="        if len(skipped) > before:\n",
        new="        if False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_a_readable_file_next_to_an_unreadable_one_is_not_chosen",
        ),
    ),
    Mutant(
        # 실행 명령을 rcm 의 하위 명령으로 풀지 못한 서비스 파일을 조용히 뺀다(P3 4라운드 LOW)
        name="doctor-unresolved-command-dropped",
        path="src/remote_ci_monitor/doctor.py",
        old="        if sf.launch is None:\n",
        new="        if False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_a_service_file_whose_rcm_command_rcm_cannot_tell_is_named",
        ),
    ),
    Mutant(
        # `git ls-remote` 의 시한 초과 · 실행 실패를 「닿지 않음」(FAIL, 종료 1)으로 단정한다
        # (P3 4라운드 MED)
        name="doctor-ls-remote-unsure-is-unreachable",
        path="src/remote_ci_monitor/doctor.py",
        old="    if isinstance(result, dc.Unsure):\n",
        new="    if False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_a_git_ls_remote_that_times_out_or_cannot_run_is_unknown_not_unreachable",
        ),
    ),
    Mutant(
        # 모름인 프리셋 행이 「판정 못 함」 줄을 내지 않는다 — 옛 서버의 프리셋이 종료 0 이 된다
        # (3라운드에 생긴 규칙, P3 4라운드 검증자 1 #9)
        name="doctor-unknown-rows-not-undecided",
        path="src/remote_ci_monitor/doctor.py",
        old="        undecided += dc.unknown_rows(rows)\n",
        new="        undecided += []\n",
        tests=(
            "tests/test_doctor_cli.py::test_td5_an_older_server_with_a_missing_tool_exits_3_not_1",
        ),
    ),
    Mutant(
        # 읽지 못한 git 버전을 「낮다」(FAIL)로 단정한다(3라운드에 생긴 규칙, 검증자 1 #9)
        name="doctor-git-version-unknown-fails",
        path="src/remote_ci_monitor/doctor.py",
        old='            return requirement("git", "unknown", detail, needed)\n',
        new='            return requirement("git", "fail", detail, needed)\n',
        tests=(
            "tests/test_doctor_cli.py::test_a_git_version_rcm_cannot_read_is_unknown_not_a_fail",
        ),
    ),
    Mutant(
        # 오는지 모르는 프리셋이 있어도 「아무것도 오지 않는다」(종료 1)로 단정한다(3라운드에 생긴
        # 규칙, 검증자 1 #9)
        name="doctor-no-jobs-ignores-unknown",
        path="src/remote_ci_monitor/core/doctor.py",
        old="    if any(r.counts or r.applies == APPLIES_UNKNOWN for r in rows):\n",
        new="    if any(r.counts for r in rows):\n",
        tests=("tests/test_doctor.py::test_no_jobs_reason_does_not_fire_while_a_preset_may_come",),
    ),
    Mutant(
        # 후보 함수가 `local_only` 프리셋에서 원격 머신을 빼지 않는다 — 배치 · ETA · 제출 · 점검 ·
        # `/worker/spec` · claim · `/api/machines` 가 모두 원격을 후보로 본다(M5t-a 결정 254, TO15)
        name="m5t-local-only-remote-kept",
        path="src/remote_ci_monitor/capabilities.py",
        old='        views = [v for v in views if v.kind == "local"]  # 원격 제외',
        new="        pass  # 원격 제외",
        tests=(
            "tests/test_local_only.py::"
            "test_to15_no_entry_point_offers_a_local_only_preset_to_a_remote_machine",
            "tests/test_local_only.py::"
            "test_to18_a_remote_machine_does_not_wait_for_a_check_that_runs_only_locally",
            "tests/test_local_only.py::"
            "test_e1_a_remote_run_finishes_after_the_mark_and_its_retry_stays_off_remote",
            "tests/test_local_only.py::test_e3_a_local_only_retry_chain_is_never_claimed_remotely",
        ),
    ),
    Mutant(
        # `local_only` 거절 409(`no_capable_machine` · `tool_missing`)가 `rcm run` 에서
        # 「결과 모름」(3)이 된다 — 잡이 안 생긴 확실한 거절인데 세션이 다시 묻거나 기다린다
        # (M5t-a P3 2라운드 HIGH)
        name="m5t-cli-local-only-refusal-is-unknown",
        path="src/remote_ci_monitor/cli.py",
        old='_REFUSED_CODES += ("no_capable_machine", "tool_missing")',
        new="_REFUSED_CODES += ()",
        tests=("tests/test_local_only.py::test_to10_to16_rcm_run_exits_2_on_a_local_only_refusal",),
    ),
    Mutant(
        # 원격에서 다시 못 도는 점검(`local_only`)의 재매핑이 `check_needed` 에만 걸린다 — 표식을 단
        # 순간 그 머신을 겨눈 대기 점검 잡은 「점검 중」으로 끝없이 기다리고, 실패 기록은 409 로
        # 끝나는 다시 점검을 권한다(M5t-a P6 GAP X1)
        name="m5t-check-local-only-needed-only",
        path="src/remote_ci_monitor/capabilities.py",
        old="        if v.code not in _CHECK_CODES_GATED or report is None:",
        new="        if v.code != cap.CODE_CHECK_NEEDED or report is None:",
        tests=(
            "tests/test_local_only.py::"
            "test_x1_a_remote_check_record_follows_the_mark_unless_that_machine_is_running_it",
        ),
    ),
    Mutant(
        # 원격에서 다시 못 도는 점검(`local_only`)의 기록 가운데 그 머신이 이미 집은 잡의 예외를
        # 지운다 — 돌고 있는 점검이 끝나기도 전에 check_local_only 로 보이고, 그 결과가 오면 다시
        # 통과로 돌아온다(M5t-a P6 재확인, batch 7 T3)
        name="m5t-check-local-only-claimed-ignored",
        path="src/remote_ci_monitor/capabilities.py",
        old="    return state == cap.CHECK_RUNNING and claimed\n",
        new="    return False\n",
        tests=(
            "tests/test_local_only.py::"
            "test_x1_a_remote_check_record_follows_the_mark_unless_that_machine_is_running_it",
            "tests/test_local_only.py::"
            "test_t4_a_remote_check_being_cancelled_stays_running_until_it_ends",
        ),
    ),
    Mutant(
        # claim SQL 의 제외 조건만 지운다(바인딩 값도 함께 빼 SQL 은 그대로 돈다) — 후보 함수가
        # 뺀 `local_only` 프리셋을 원격 claim 이 네 갈래 어디서든 집는다(M5t-a P3, batch 7 T5)
        name="m5t-claim-excluded-sql-dropped",
        path="src/remote_ci_monitor/store.py",
        old=(
            """        excluded_sql = f" AND c.preset NOT IN ({','.join('?' * len(excluded))})" """
            """if excluded else ""\n"""
        ),
        new='        excluded, excluded_sql = (), ""\n',
        tests=(
            "tests/test_local_only.py::"
            "test_to15_the_claim_sql_drops_excluded_presets_on_every_branch",
        ),
    ),
    # ── #268 검증 사이클 2 의 1라운드 — 확정을 모름으로 · 셸이 서비스를 대신한다 ──
    Mutant(
        # rcm 의 서비스가 아님이 확실한 파일(ci-watch plist)도 「못 읽음」으로 적는다 — 모든 입력을
        # 읽은 실행이 종료 3 이 된다(HIGH 1)
        name="doctor-foreign-service-file-unreadable",
        path="src/remote_ci_monitor/doctor.py",
        old="        if sf.launch is None and not looks_like_rcm(sf):\n",
        new="        if False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_the_ci_watch_plist_next_to_the_service_is_not_a_candidate",
            "tests/test_doctor_cli.py::test_only_files_that_look_like_rcm_are_named_unreadable",
        ),
    ),
    Mutant(
        # 서비스 인자에 --config 가 없으면 doctor 셸의 RCM_CONFIG 를 읽는다(HIGH 2)
        name="doctor-shell-rcm-config-leaks",
        path="src/remote_ci_monitor/doctor.py",
        old='        raw = launch.get("config") or env.get("RCM_CONFIG")\n',
        new='        raw = launch.get("config") or os.environ.get("RCM_CONFIG")\n',
        tests=(
            "tests/test_doctor_cli.py::"
            "test_the_doctor_shells_rcm_config_and_folder_never_choose_the_servers_config",
        ),
    ),
    Mutant(
        # 작업 폴더가 적혀 있지 않은 launchd 서비스의 `./rcm.toml` 을 doctor 가 선 폴더에서 찾는다
        # (HIGH 2)
        name="doctor-cwd-is-the-services-folder",
        path="src/remote_ci_monitor/doctor.py",
        old="            return [LAUNCHD_DEFAULT_WORKDIR]\n",
        new="            return [os.getcwd()]\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_the_doctor_shells_rcm_config_and_folder_never_choose_the_servers_config",
        ),
    ),
    Mutant(
        # 사람이 준 서비스 파일의 명령을 풀지 못해도 그 파일의 PATH 로 잰다(MED 3)
        name="doctor-explicit-unresolved-path-trusted",
        path="src/remote_ci_monitor/doctor.py",
        old=(
            "        unresolved = bool(self.opts.service_file) and sf is not None "
            "and sf.launch is None\n"
        ),
        new="        unresolved = False\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_an_explicit_service_file_whose_command_rcm_cannot_resolve_is_unknown",
        ),
    ),
    Mutant(
        # 사용자 유닛 자리의 `%h` 를 풀지 않는다 — rcm 이 아는 홈을 모름으로 만든다(MED 4)
        name="doctor-user-unit-home-unexpanded",
        path="src/remote_ci_monitor/doctor.py",
        old="        found = _matching(stage, role, skipped, user_home)\n",
        new="        found = _matching(stage, role, skipped, None)\n",
        tests=("tests/test_doctor_cli.py::test_h_in_a_user_unit_is_the_home_doctor_knows",),
    ),
    Mutant(
        # 출력 뒤 stdout 을 flush 하지 않는다 — 닫힌 파이프를 파이썬 종료 때 알아 종료 120 과
        # `Exception ignored … BrokenPipeError` 가 난다(P6 GAP E3)
        name="doctor-closed-pipe-at-exit",
        path="src/remote_ci_monitor/doctor.py",
        old="        sys.stdout.flush()\n",
        new="        pass\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_e3_a_closed_pipe_keeps_the_verdict_and_prints_no_traceback",
        ),
    ),
    Mutant(
        # git_ref 잡의 git 이 shim 규칙을 건너뛴다 — CLT 없는 Mac 에서 잡마다 설치 창이 뜬다
        # (P6 GAP R2)
        name="gitops-git-shim-runs",
        path="src/remote_ci_monitor/gitops.py",
        old='    return shutil.which("git", path=path) is not None and '
        'runner.find_tool("git", path) is None\n',
        new="    return False\n",
        tests=("tests/test_tool_shim.py::test_r2_git_ref_jobs_never_run_a_blocked_git_shim",),
    ),
    Mutant(
        # 서버가 잰 정의와 디스크의 정의를 견주지 않는다 — reload 전 서버의 옛 측정으로 ready 를
        # 낸다(P6 GAP E4)
        name="doctor-lane-generation-unchecked",
        path="src/remote_ci_monitor/doctor.py",
        old="            stale = got is not None and got.digest != mine\n",
        new="            stale = False\n",
        tests=(
            "tests/test_doctor_cli.py::test_e4_a_server_that_has_not_reloaded_the_config_is_unknown",
        ),
    ),
    Mutant(
        # 시스템 자리(`/etc/systemd/system` · `/Library/LaunchDaemons`)를 보지 않는다 — 문서의
        # Linux 서버 설치를 못 찾고 워커의 PATH 로 짐작한다(P3 사이클 2 r2 검증자 1 #1)
        name="doctor-system-service-place-ignored",
        path="src/remote_ci_monitor/doctor.py",
        old="    for stage in (launch_agents + user_units + system_files, staged):\n",
        new="    for stage in (launch_agents + user_units, staged):\n",
        # LaunchDaemons 칸으로 본다
        tests=(
            "tests/test_doctor_cli.py::"
            "test_p3_the_documented_system_server_service_is_found[LaunchDaemons]",
        ),
    ),
    Mutant(
        # 시험의 운영 보호 가드가 운영 폴더의 조상인 허용 뿌리(홈에서 시작한 pytest 의 cwd)를 그대로
        # 둔다 — 그 실행에서는 가드가 아무것도 막지 않는다(P3 사이클 2 r2 두 명)
        name="test-guard-ancestor-root-kept",
        path="tests/conftest.py",
        old="    return tuple(sorted(r for r in roots if not any(_under(d, r) for d in "
        "PRODUCTION_DIRS)))\n",
        new="    return tuple(sorted(roots))\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_the_production_guard_fails_a_test_that_reaches_production[home]",
        ),
    ),
    Mutant(
        # `[[tools]]` 의 글자 검사가 `str.strip()` 한 값과 견준다 — 앞뒤의 `\r` · `\n` · U+2028 이
        # 거절되지 않고 그대로 저장된다(batch 10 재확인 X-bidi)
        name="config-tool-text-ends-unchecked",
        path="src/remote_ci_monitor/config.py",
        old='    fenced = f"|{value}|"\n',
        new="    fenced = value.strip()\n",
        tests=("tests/test_doctor.py::test_x_bidi_tools_refuse_controls_at_either_end_too",),
    ),
    Mutant(
        # 자기 세션의 git · 서비스 Python 을 Ctrl-C 때 거두지 않는다 — `Popen.__exit__` 가 0.25초
        # 뒤 두고 가서 그 손자가 doctor 뒤에 남는다(batch 10 재확인 Ctrl-C 자식)
        name="gitops-run-process-ctrl-c-leaves-group",
        path="src/remote_ci_monitor/gitops.py",
        old="        except BaseException:\n",
        new="        except subprocess.TimeoutExpired:\n",
        tests=(
            "tests/test_doctor_cli.py::test_x_ctrlc_run_process_takes_its_group_down_on_ctrl_c",
            "tests/test_doctor_cli.py::"
            "test_x_ctrlc_interrupting_doctor_leaves_no_git_or_service_python_behind",
        ),
    ),
    Mutant(
        # 서비스의 Python 이 CLT shim 인지 보지 않고 돌린다 — CLT 없는 Mac 에서 doctor 가 설치 창을
        # 띄운다(batch 10 재확인 X-python shim)
        name="doctor-service-python-shim-runs",
        path="src/remote_ci_monitor/doctor.py",
        old="        if runner.tool_blocked(python):\n",
        new="        if False:\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_x_python_a_service_python_that_is_a_clt_shim_is_never_run",
        ),
    ),
    Mutant(
        # 시험의 운영 보호 가드가 루프백 이름으로 가는 8787 만 막는다(옛 규칙) — 운영 서버는
        # 0.0.0.0 에 묶여 LAN 주소 · `.local` 이름으로도 닿는다(P6 GAP E7, batch 10 재확인 5)
        name="test-guard-port-on-loopback-only",
        path="tests/conftest.py",
        old="    return isinstance(address, tuple) and len(address) >= 2 and address[1] == "
        "PRODUCTION_PORT\n",
        new="    return (\n"
        "        isinstance(address, tuple)\n"
        "        and len(address) >= 2\n"
        "        and address[1] == PRODUCTION_PORT\n"
        '        and address[0] in ("127.0.0.1", "::1", "localhost")\n'
        "    )\n",
        tests=(
            "tests/test_doctor_cli.py::"
            "test_the_production_guard_blocks_port_8787_on_any_address[192.168.0.10]",
        ),
    ),
    Mutant(
        # `rcm serve` 의 기동 점검이 git 을 `shutil.which` 로 찾는다 — CLT 없는 Mac 의 shim 을
        # 있음으로 센다(P6 GAP R2, batch 10 재확인 6)
        name="config-startup-git-shim-counted",
        path="src/remote_ci_monitor/config.py",
        old='        if runner.find_tool("git", path) is None:\n',
        new='        if __import__("shutil").which("git", path=path) is None:\n',
        tests=(
            "tests/test_tool_shim.py::test_r2_server_startup_counts_a_blocked_git_shim_as_missing",
        ),
    ),
    # ── M5t-a PR5 — 요청자에게 알리기 (docs/m5t-workplan.md §4.6, 결정 248 e · f, TN1~TN11) ──
    Mutant(
        # 시작하지 못한 잡에도 `ran_on` 을 계산한다 — 대기 · 시작 전 취소 잡이 이 머신에서 돈 것처럼
        # 보이고 훅의 RCM_MACHINE 이 찬다(TN11)
        name="m5t-ran-on-unstarted-named",
        path="src/remote_ci_monitor/core/status.py",
        old="    if job.started_at is None:\n        return None\n    if job.worker_name:\n",
        new="    if job.worker_name:\n",
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn11_ran_on_is_null_for_a_job_that_never_started",
            "tests/test_requester_notify_m5t.py::"
            "test_tn2_tn9_every_job_document_builder_carries_ran_on",
        ),
    ),
    Mutant(
        # 다른 물리 머신에서 돈 로컬 레인 잡을 이 머신 이름으로 부른다 — 모르는 이름을 지어낸다(TN9)
        name="m5t-ran-on-foreign-host-named",
        path="src/remote_ci_monitor/core/status.py",
        old=(
            "    if job.host_key is not None and job.host_key != local.host_key:\n"
            "        return None\n"
        ),
        new="",
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn9_ran_on_is_null_when_the_name_is_unknown_and_never_comes_from_host_key",
        ),
    ),
    Mutant(
        # 끝난 잡의 문서(`GET /jobs/<id>`)가 이 서버 머신을 모른다 — 로컬 레인 잡의 `ran_on` 이
        # null 이 된다(TN2)
        name="m5t-terminal-view-without-local",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            action=self._last_action(job.id),\n"
            "            local=self.local_machine(),\n"
        ),
        new="            action=self._last_action(job.id),\n",
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn2_a_local_lane_job_names_this_machine_and_keeps_worker_null",
        ),
    ),
    Mutant(
        # 훅의 RCM_MACHINE 을 `worker` 칸에서 읽는다 — 로컬 레인 잡(worker null)의 훅이 빈 값을
        # 받는다(TN5)
        name="m5t-notify-machine-from-worker",
        path="src/remote_ci_monitor/core/notify.py",
        old='        "RCM_MACHINE": sanitize_text(job_row.get("ran_on")),',
        new='        "RCM_MACHINE": sanitize_text(job_row.get("worker")),',
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn5_notify_env_carries_rcm_machine_and_keeps_rcm_requester",
            "tests/test_requester_notify_m5t.py::"
            "test_tn5_the_server_hook_gets_this_machine_for_a_local_lane_job",
        ),
    ),
    Mutant(
        # `rcm wait` 끝줄이 머신을 빼먹는다(TN1 · TN2)
        name="m5t-wait-end-line-without-machine",
        path="src/remote_ci_monitor/core/render_text.py",
        old='    if name:\n        head += f" on {name}"\n',
        new='    if False:\n        head += f" on {name}"\n',
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn1_the_end_line_names_the_machine_and_the_time",
            "tests/test_requester_notify_m5t.py::"
            "test_tn2_a_local_lane_job_names_its_machine_on_the_end_line",
        ),
    ),
    Mutant(
        # 산출물 상태 `unknown`(보고하지 않은 옛 워커 · M5e 이전 잡)을 경고하지 않는다(TN10)
        name="m5t-wait-artifact-unknown-silent",
        path="src/remote_ci_monitor/core/render_text.py",
        old="ARTIFACT_WARN_STATES = (_art.FAILED, _art.DROPPED, _art.UNAVAILABLE, _art.UNKNOWN)",
        new="ARTIFACT_WARN_STATES = (_art.FAILED, _art.DROPPED, _art.UNAVAILABLE)",
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn10_four_artifact_states_warn_and_two_say_still_collecting",
        ),
    ),
    Mutant(
        # `--notify` 없이도 OS 알림을 부른다 — 기본 꺼짐(⛔ Q3)이 깨진다(TN7)
        name="m5t-wait-notify-always",
        path="src/remote_ci_monitor/cli.py",
        old="    if notify:\n        try:\n            warning = os_notify(",
        new="    if True:\n        try:\n            warning = os_notify(",
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn7_wait_without_notify_never_calls_the_os_notifier",
        ),
    ),
    Mutant(
        # 알림 도구가 없으면 예외로 죽는다 — 경고 한 줄 + 정상 종료가 아니다(TN6)
        name="m5t-wait-notify-missing-tool-raises",
        path="src/remote_ci_monitor/cli.py",
        old='        return f"warning: --notify: {tool} not found — no notification sent"\n',
        new="        raise FileNotFoundError(tool)\n",
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn6_wait_notify_without_the_tool_warns_once_and_exits_normally",
        ),
    ),
    # ── M5t-a PR5 P6-1 — 알림의 끝 · 문구 · 실패 갈래(PR #273 검토 LOW 1~5) ──
    Mutant(
        # 받기 실패로 종료 코드가 5 가 됐는데 알림은 잡의 「succeeded」 끝 줄을 그대로 보낸다(LOW 1)
        name="m5t-wait-notify-delivery-says-succeeded",
        path="src/remote_ci_monitor/cli.py",
        old="    if code == EXIT_DELIVERY:\n        said = ",
        new="    if False:\n        said = ",
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn7_a_delivery_failure_is_what_the_notification_says",
        ),
    ),
    Mutant(
        # 알림 도구를 기다리다 온 Ctrl-C 가 rcm wait 밖으로 나가 종료 코드를 잃는다(LOW 2)
        name="m5t-wait-notify-ctrl-c-escapes",
        path="src/remote_ci_monitor/cli.py",
        old='        except KeyboardInterrupt:\n            warning = "warning: --notify: ',
        new='        except OSError:\n            warning = "warning: --notify: ',
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn7_ctrl_c_during_the_notification_keeps_the_exit_code_and_the_json",
        ),
    ),
    Mutant(
        # 0 이 아닌 알림 도구 종료를 조용히 넘긴다 — 알림이 안 갔는데 아무 말도 없다(LOW 3)
        name="m5t-os-notify-nonzero-silent",
        path="src/remote_ci_monitor/cli.py",
        old='    if proc.returncode != 0:\n        return f"warning: --notify: {tool} exited',
        new='    if proc.returncode < 0:\n        return f"warning: --notify: {tool} exited',
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn6_os_notify_failures_warn_once_and_never_raise",
        ),
    ),
    Mutant(
        # notify-send 인자 앞의 `--` 가 빠진다 — `-` 로 시작하는 본문이 옵션으로 읽힌다(LOW 4)
        name="m5t-notify-send-without-end-of-options",
        path="src/remote_ci_monitor/cli.py",
        old='        return "notify-send", ["--", title, message]\n',
        new='        return "notify-send", [title, message]\n',
        tests=(
            "tests/test_requester_notify_m5t.py::test_tn7_notify_send_reads_a_dash_message_as_text",
        ),
    ),
    Mutant(
        # 시작하지 못한 잡에도 산출물 경고를 낸다 — 돌지 않았으니 올릴 것이 없다(LOW 5)
        name="m5t-wait-unstarted-artifacts-told",
        path="src/remote_ci_monitor/core/render_text.py",
        old="    if _never_started(job):\n        return None\n",
        new="    if False:\n        return None\n",
        tests=(
            "tests/test_requester_notify_m5t.py::"
            "test_tn11_a_job_that_never_started_says_nothing_about_artifacts",
        ),
    ),
    # ── M5t-a PR4 — rcm setup (docs/m5t-workplan.md §4.1, TR31 · TR33) ──
    Mutant(
        # `rcm setup` 이 rcm.sqlite3 가 이미 있는 data_dir 을 거절하지 않는다 — 그 서비스가
        # setup 을 돌린 빌드로 남의 DB 를 열어 마이그레이션한다(TR31)
        name="setup-existing-data-dir-accepted",
        path="src/remote_ci_monitor/setup.py",
        old="        if not args.reuse_data_dir:\n",
        new="        if False:\n",
        tests=(
            "tests/test_setup.py::"
            "test_tr31_a_data_dir_that_already_holds_a_database_is_refused_unless_reused",
        ),
    ),
    Mutant(
        # guard 가 운영 data_dir(그 안 포함)을 고르는 `rcm setup` 을 막지 않는다(TR33)
        name="guard-setup-production-data-dir-allowed",
        path="tools/guard_production.py",
        old=(
            "            if inside(data, prod.data_dir) or inside(_real(data), "
            "real_prod.data_dir):\n"
        ),
        new="            if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::test_tr33_setup_on_the_production_data_dir_is_denied",
            "tests/test_guard_production_setup.py::"
            "test_tr33_the_template_default_resolves_with_the_commands_home",
        ),
    ),
    Mutant(
        # 인자 없는 `rcm` 이 설정이 있는 머신에서도 첫 실행 질문을 띄운다 — 이미 설정한
        # 머신(환경변수만 쓰는 클라이언트 · 워커 포함)에 setup 을 다시 권한다(TR2 · TR19 · TR29)
        name="setup-first-run-asks-with-config",
        path="src/remote_ci_monitor/setup.py",
        old="    if roles:\n        return None\n",
        new="    if False:\n        return None\n",
        tests=(
            "tests/test_setup_cli.py::test_tr2_a_terminal_with_any_config_does_not_ask",
            "tests/test_setup_cli.py::test_tr19_an_env_only_client_counts_as_configured",
            "tests/test_setup_cli.py::test_tr29_an_env_only_worker_counts_as_configured",
        ),
    ),
    Mutant(
        # doctor 가 `rcm setup --label` 로 설치한 서비스의 설치 자리를 보지 않는다 — 서비스 관리자가
        # 읽는 파일 대신 setup 자리의 사본을 잰다(6-B-V1 · 6-B-V2)
        name="doctor-custom-label-install-place-ignored",
        path="src/remote_ci_monitor/doctor.py",
        old="        if there.is_file() and there not in place:\n",
        new="        if False:\n",
        tests=(
            "tests/test_setup.py::"
            "test_tr24_doctor_finds_the_installed_copy_of_a_custom_label_service",
        ),
    ),
    # ── M5t-a PR4 P3 1라운드 — guard · setup 의 규칙마다 하나(v2-5 · v1-4) ──
    Mutant(
        # guard 가 운영 설정 폴더에 쓰는 `rcm setup` 을 막지 않는다(TR20 규칙 1)
        name="guard-setup-production-config-allowed",
        path="tools/guard_production.py",
        old=(
            "            hit = production_root(target, prod) or production_root(_real(target), "
            "real_prod)\n"
        ),
        new="            hit = None\n",
        tests=(
            "tests/test_guard_production_setup.py::test_tr20_setup_that_would_write_the_production_config_folder_is_denied",
            "tests/test_guard_production_setup.py::test_tr20_a_config_written_with_a_shell_variable_is_denied",
        ),
    ),
    Mutant(
        # guard 가 운영 라벨의 서비스 파일을 쓰는 `rcm setup` 을 막지 않는다(TR20 규칙 2)
        name="guard-setup-production-label-allowed",
        path="tools/guard_production.py",
        old="            if label in SETUP_STANDARD_LABELS or unit_name(label) in units:\n",
        new="            if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::test_tr20_setup_that_would_write_a_production_label_is_denied",
            "tests/test_guard_production_setup.py::test_tr20_no_label_means_the_standard_one_and_is_denied_but_a_client_has_none",
        ),
    ),
    Mutant(
        # guard 가 운영 서비스 파일 자리를 가리키는 `--service-file` 을 막지 않는다(P3 v1-2)
        name="guard-setup-service-place-allowed",
        path="tools/guard_production.py",
        old="            place = _service_place(target, session_home)\n",
        new="            place = None\n",
        tests=(
            "tests/test_guard_production_setup.py::test_tr20_a_service_file_on_a_production_service_place_is_denied",
            "tests/test_guard_production_setup.py::test_tr20_every_production_service_unit_is_a_place_setup_may_not_write",
            "tests/test_guard_production_setup.py::test_tr20_setup_may_not_write_its_config_into_any_production_root",
        ),
    ),
    Mutant(
        # setup 이 줄인 옵션을 받는다 — guard 가 못 본 경로에 쓴다(P3 v1-1 · v2-2)
        name="setup-abbreviated-options-accepted",
        path="src/remote_ci_monitor/core/setup.py",
        old='PARSER_OPTIONS: dict[str, Any] = {"allow_abbrev": False}\n',
        new='PARSER_OPTIONS: dict[str, Any] = {"allow_abbrev": True}\n',
        tests=("tests/test_setup.py::test_tr20_setup_takes_no_abbreviated_option",),
    ),
    Mutant(
        # setup 이 설치 자리(~/Library/LaunchAgents …)에 서비스 파일을 쓴다(§4.1, P3 v1-2)
        name="setup-install-place-written",
        path="src/remote_ci_monitor/setup.py",
        old="    if place is not None:\n        # 설치 자리에 쓰지 않는다(§4.1, ⛔ Q9)",
        new="    if False:\n        # 설치 자리에 쓰지 않는다(§4.1, ⛔ Q9)",
        tests=("tests/test_setup.py::test_tr24_setup_refuses_a_service_file_on_an_install_place",),
    ),
    Mutant(
        # setup 이 있는 파일을 `--force` 없이 덮는다(TR6)
        name="setup-existing-file-overwritten",
        path="src/remote_ci_monitor/setup.py",
        old="    blocked = [f for f in plan.files if f.path.exists() and f.kind not in forced]\n",
        new="    blocked = []\n",
        tests=(
            "tests/test_setup.py::test_tr6_an_existing_file_is_kept_and_only_the_forced_kind_is_replaced",
            "tests/test_setup.py::test_tr6_an_existing_service_file_is_kept_without_force_and_nothing_else_is_written",
        ),
    ),
    Mutant(
        # setup 이 쓰다 멈춘 뒤 이미 쓴 파일을 되돌리지 않는다 — 반쪽 설정이 남는다(TR7)
        name="setup-partial-write-not-rolled-back",
        path="src/remote_ci_monitor/setup.py",
        old="        for written, old, mode in reversed(done):\n",
        new="        for written, old, mode in []:\n",
        tests=("tests/test_setup.py::test_tr7_a_failure_part_way_leaves_no_half_written_config",),
    ),
    Mutant(
        # 인자 없는 `rcm` 이 터미널이 아닌데도 첫 실행 질문을 띄운다(TR1, 결정 240)
        name="setup-first-run-asks-without-a-terminal",
        path="src/remote_ci_monitor/setup.py",
        old="    if not world.interactive():\n        return None\n",
        new="    if False:\n        return None\n",
        tests=("tests/test_setup_cli.py::test_tr1_without_a_terminal_bare_rcm_never_asks",),
    ),
    Mutant(
        # 대화형 숫자를 `isdigit()` 로 받는다 — `²` 에서 traceback(P3 v2-3)
        name="setup-non-ascii-digit-accepted",
        path="src/remote_ci_monitor/setup.py",
        old="    if answer.isascii() and answer.isdecimal():\n",
        new="    if answer.isdigit():\n",
        tests=("tests/test_setup.py::test_tr22_a_digit_that_is_not_ascii_is_asked_again",),
    ),
    Mutant(
        # setup 의 맨 바깥 경계가 없다 — 예상 못 한 예외가 traceback 으로 나온다(P3 v2-3)
        name="setup-boundary-missing",
        path="src/remote_ci_monitor/setup.py",
        old="    except Exception as e:  # noqa: BLE001 — setup 의 맨 바깥 경계\n",
        new="    except ZeroDivisionError as e:  # noqa: BLE001 — setup 의 맨 바깥 경계\n",
        tests=("tests/test_setup.py::test_tr28_an_unexpected_error_is_one_line_and_exit_one",),
    ),
    Mutant(
        # systemd 유닛의 `%` 를 지정자로 둔다 — `%h` 가 든 경로가 다른 경로로 읽힌다(P3 v2-4)
        name="setup-unit-percent-unescaped",
        path="src/remote_ci_monitor/core/setup.py",
        old='    return value.replace("%", "%%")\n',
        new="    return value\n",
        tests=("tests/test_setup.py::test_tr11_a_systemd_unit_keeps_odd_paths_whole",),
    ),
    Mutant(
        # 서버 서비스 파일의 PATH 맨 앞에 rcm 의 venv bin 을 둔다 — 프리셋의 `python` 이 rcm 의
        # 것으로 바뀐다(TR11)
        name="setup-service-path-starts-with-the-venv",
        path="src/remote_ci_monitor/setup.py",
        old="            path=cli.WORKER_SERVICE_PATH,\n",
        new='            path=f"{rcm.parent}:{cli.WORKER_SERVICE_PATH}",\n',
        tests=(
            "tests/test_setup.py::test_tr11_the_written_service_file_path_does_not_start_with_the_venv",
        ),
    ),
    Mutant(
        # LAN bind 의 경고가 없는 읽기 인증 모드(`read_auth`)를 권한다(TR10, Q14)
        name="setup-bind-warning-offers-read-auth",
        path="src/remote_ci_monitor/core/setup.py",
        old="        return [READ_OPEN, DHCP_NOTE]\n",
        new='        return [READ_OPEN, DHCP_NOTE, "set read_auth = token to close reads"]\n',
        tests=("tests/test_setup.py::test_tr10_the_interactive_run_never_offers_a_read_auth_mode",),
    ),
    # ── M5t-a PR4 P3 2라운드 — guard 와 setup 이 같은 해석기를 쓴다(batch-4) ──
    Mutant(
        # 빈 `--config` · `--data-dir` 을 받는다 — 빈 `--config` 는 기본 자리(운영 설정 폴더일 수
        # 있다)로 떨어진다(P3 2라운드 v2-1). setup 과 guard 가 같은 `blank_flags` 를 쓴다
        name="setup-blank-value-accepted",
        path="src/remote_ci_monitor/core/setup.py",
        old="        if isinstance(values.get(name), str) and not values[name].strip()\n",
        new="        if False\n",
        tests=(
            "tests/test_setup.py::test_tr20_an_empty_path_or_label_is_a_usage_error",
            "tests/test_guard_production_setup.py::test_tr20_an_empty_value_is_denied",
        ),
    ),
    Mutant(
        # client 에도 서비스 파일 자리를 준다 — guard 가 client 가 쓰지 않는 `--service-file` 을
        # 막고, 해석기의 답이 setup 이 쓴 자리와 달라진다(P3 2라운드 LOW)
        name="setup-client-gets-a-service-file",
        path="src/remote_ci_monitor/core/setup.py",
        old="    if chosen is not None and manager is not None:\n",
        new="    if manager is not None:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_a_client_writes_no_service_file_so_its_service_file_flag_is_free",
            "tests/test_setup.py::test_tr20_setup_writes_exactly_where_the_shared_resolver_says",
        ),
    ),
    Mutant(
        # setup 이 설치 자리를 대소문자를 가려 견준다 — macOS 에서 `~/library/launchagents` 에
        # 쓴다(P3 2라운드)
        name="setup-install-place-case-not-folded",
        path="src/remote_ci_monitor/core/setup.py",
        old="    if fold_case:\n",
        new="    if False:\n",
        tests=("tests/test_setup.py::test_tr24_an_install_place_in_another_case_is_refused",),
    ),
    Mutant(
        # 라벨 정규식을 앞에서만 맞춘다 — 끝 줄바꿈이 든 라벨이 plist 에 들어간다(P3 2라운드 v1-5)
        name="setup-label-trailing-newline-accepted",
        path="src/remote_ci_monitor/core/setup.py",
        old="    if _LABEL_RE.fullmatch(label):\n",
        new="    if _LABEL_RE.match(label):\n",
        tests=(
            "tests/test_setup.py::test_tr20_a_label_with_a_trailing_line_break_is_a_usage_error",
        ),
    ),
    Mutant(
        # 파일을 다 쓴 뒤 보고가 터지면 종료 1 이다 — 쓴 설정을 실패로 알린다(§4.1, P3 2라운드)
        name="setup-report-failure-exit-one",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '        _say(world, f"rcm: files written; the report failed: {_one_line(e)}")\n'
            "        return done\n"
        ),
        new=(
            '        _say(world, f"rcm: files written; the report failed: {_one_line(e)}")\n'
            "        return EXIT_FAILED\n"
        ),
        tests=("tests/test_setup.py::test_tr28_a_report_that_fails_after_writing_is_exit_zero",),
    ),
    Mutant(
        # guard 가 경로를 대소문자를 가려 견준다 — macOS 에서 `~/.config/RCM` 이 운영 설정 폴더인데
        # 지나간다(P3 2라운드)
        name="guard-setup-case-not-folded",
        path="tools/guard_production.py",
        old="    if FOLD_CASE:\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_a_production_path_in_another_case_is_denied_on_a_case_insensitive_disk",
        ),
    ),
    Mutant(
        # guard 가 setup 의 해석기를 못 들여오면 setup 을 허용한다(fail open, P3 2라운드)
        name="guard-setup-resolver-import-fails-open",
        path="tools/guard_production.py",
        old=(
            "    except Exception as e:  # noqa: BLE001 — 해석기를 못 들여오면 setup 을 막는다"
            "(fail closed)\n"
        ),
        new=(
            "    except Exception as e:  # noqa: BLE001 — 해석기를 못 들여오면 setup 을 막는다"
            "(fail closed)\n        return None\n"
        ),
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_the_hook_refuses_setup_when_the_resolver_does_not_load",
        ),
    ),
    Mutant(
        # guard 가 python 의 인터프리터 플래그를 건너뛰지 않는다 — `python -u -m remote_ci_monitor
        # setup` 이 setup 규칙을 지난다(P3 2라운드)
        name="guard-python-flags-not-skipped",
        path="tools/guard_production.py",
        old=(
            '        elif token.startswith("-") and token not in ("-", "--") and not '
            'token.startswith("-c"):\n'
        ),
        new="        elif False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_a_wrapper_path_or_interpreter_flag_still_reaches_setup",
            # P3 4라운드: 그물이 막는 쪽을 덮으므로 허용 칸이 본다
            "tests/test_guard_production_setup.py::"
            "test_tr20_python_flags_with_a_test_home_are_read_not_caught_by_the_net",
        ),
    ),
    # P3 2라운드 v2-2 가 짚은, 변이가 없던 규칙 가운데 싼 것
    Mutant(
        # 역할이 쓰지 않는 플래그를 조용히 버린다(P3 v1-7)
        name="setup-unused-flag-silent",
        path="src/remote_ci_monitor/setup.py",
        old="    if unused:\n",
        new="    if False:\n",
        tests=("tests/test_setup.py::test_tr22_a_flag_the_role_does_not_use_is_a_warning",),
    ),
    Mutant(
        # 포트가 비었는지 모를 때 아무 말도 하지 않는다(P3 v1-5)
        name="setup-unknown-port-silent",
        path="src/remote_ci_monitor/setup.py",
        old="    elif held is None:  # 모름은 모름이라고 쓴다(P3 v1-5)\n",
        new="    elif False:  # 모름은 모름이라고 쓴다(P3 v1-5)\n",
        tests=("tests/test_setup.py::test_tr22_an_unknown_answer_from_the_system_is_said",),
    ),
    Mutant(
        # 호스트 없는 URL(`http://`)을 설정에 쓴다(P3 v2-12)
        name="setup-url-without-host-accepted",
        path="src/remote_ci_monitor/setup.py",
        old="    if not host:  # `http://` · `http:///x` · `http://:8787`",
        new="    if False:  # `http://` · `http:///x` · `http://:8787`",
        tests=("tests/test_setup.py::test_tr26_a_url_without_a_host_is_a_usage_error",),
    ),
    Mutant(
        # UTF-8 이 아닌 인자를 쓰기 전에 거르지 않는다(P3 v2-10)
        name="setup-not-utf8-accepted",
        path="src/remote_ci_monitor/setup.py",
        old='            value.encode("utf-8")\n',
        new='            value.encode("utf-8", "surrogateescape")\n',
        tests=("tests/test_setup.py::test_tr28_a_path_that_is_not_utf8_is_a_usage_error",),
    ),
    Mutant(
        # 되돌리지 못한 파일을 삼킨다 — 「nothing was written」이라고 거짓말한다(P3 v1-6)
        name="setup-rollback-failure-swallowed",
        path="src/remote_ci_monitor/setup.py",
        old="                plan.unrestored.append(written.path)\n",
        new="                pass\n",
        tests=("tests/test_setup.py::test_tr7_a_rollback_that_fails_is_named",),
    ),
    Mutant(
        # 시작하지 않았을 때 조용히 끝난다 — `|| echo "not started …"` 가 없다(P3 v1-9)
        name="setup-not-started-silent",
        path="src/remote_ci_monitor/core/setup.py",
        old="    return [folders, copy, same + start + said]\n",
        new="    return [folders, copy, same + start]\n",
        tests=("tests/test_setup.py::test_tr36_the_start_line_says_when_it_did_not_start",),
    ),
    Mutant(
        # systemd ExecStart 의 `$` 를 `$$` 로 쓰지 않는다 — `$HOME` 이 든 경로를 systemd 가
        # 펼친다(P3 v2-4)
        name="setup-unit-dollar-unescaped",
        path="src/remote_ci_monitor/core/setup.py",
        old='        text = text.replace("$", "$$")\n',
        new="        text = text\n",
        tests=("tests/test_setup.py::test_tr11_execstart_writes_a_dollar_twice",),
    ),
    # ── M5t-a PR4 P3 3라운드 — setup 규칙의 「운영」을 집의 정의 하나로(batch-5) ──
    Mutant(
        # setup 규칙이 운영 설정 폴더만 「운영」으로 본다 — 체크아웃 · 서비스 venv · data_dir 에
        # 쓰는 setup 이 지나간다(P3 3라운드 v1-1, 근본 원인)
        name="guard-setup-narrow-production-list",
        path="tools/guard_production.py",
        old=(
            "            hit = production_root(target, prod) or production_root(_real(target), "
            "real_prod)\n"
        ),
        new="            hit = production_root(target, Production(config_dir=prod.config_dir))\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_setup_may_not_write_its_config_into_any_production_root",
            "tests/test_guard_production_setup.py::"
            "test_tr20_the_setup_rule_and_the_edit_rule_share_one_production_list",
        ),
    ),
    Mutant(
        # setup 이 서비스 관리자가 읽는 자리 안의 `--config` 를 쓴다 — 운영 서비스 파일을
        # `--force config` 로 덮는다(P3 3라운드 v1-1)
        name="setup-config-in-install-place-written",
        path="src/remote_ci_monitor/setup.py",
        old="    place = _install_place(found.config, world)\n",
        new="    place = None\n",
        tests=("tests/test_setup.py::test_tr24_setup_refuses_a_config_inside_an_install_place",),
    ),
    Mutant(
        # 닫는 쪽의 그물이 없다 — `sudo -u` · `if …; then` · `python -Im` 뒤의 setup 이 setup 규칙을
        # 거치지 않는다(P3 3라운드 v1-2 · v1-3 · v2-3). P3 4라운드부터 그물은 `_setup_net` 하나다
        name="guard-setup-unread-call-allowed",
        path="tools/guard_production.py",
        old="    if prod.known and _setup_net(command):\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_a_setup_the_hook_cannot_read_as_a_plain_call_is_denied",
        ),
    ),
    Mutant(
        # mutcheck 가 문법 오류인 변이를 「잡혔다」로 센다 — 들여쓰기를 잃은 변이가 시험 없이
        # 통과했다(P3 3라운드 v2-1)
        name="mutcheck-syntax-error-counted-as-caught",
        path="scripts/mutcheck.py",
        old="    problem = syntax_problem(m.path, changed)\n",
        new="    problem = None\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_mutcheck_reports_a_mutant_that_does_not_parse_as_a_failure",
        ),
    ),
    Mutant(
        # 파일을 다 쓴 뒤 보고 중의 Ctrl-C 가 130 이다 — 쓴 설정을 실패로 알린다(§4.1, P3
        # 3라운드 v2-2)
        name="setup-report-interrupt-exit-130",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "        return done\n"
            "    except Exception as e:  # noqa: BLE001 — 파일은 이미 다 썼다\n"
        ),
        new=(
            "        return EXIT_INTERRUPTED\n"
            "    except Exception as e:  # noqa: BLE001 — 파일은 이미 다 썼다\n"
        ),
        tests=("tests/test_setup.py::test_tr28_ctrl_c_while_reporting_after_writing_is_exit_zero",),
    ),
    Mutant(
        # 해석기가 `~user` 를 제 손으로 passwd 에서 읽는다 — core 의 순수성이 깨진다(P3 3라운드
        # v1-5)
        name="setup-resolver-reads-passwd",
        path="src/remote_ci_monitor/core/setup.py",
        old="        text = expand_user(raw)\n",
        new="        text = os.path.expanduser(raw)\n",
        tests=(
            "tests/test_setup.py::test_tr20_the_resolver_reads_nothing_from_the_machine",
            "tests/test_setup.py::"
            "test_tr20_where_takes_the_user_lookup_and_the_case_rule_from_its_caller",
        ),
    ),
    Mutant(
        # setup 판정 중 훅이 터지면 허용한다(fail open, P3 3라운드)
        name="guard-setup-crash-allowed",
        path="tools/guard_production.py",
        old="        if not _about_setup(payload):\n",
        new="        if True:\n",
        tests=(
            "tests/test_guard_production_setup.py::test_tr20_a_crash_while_judging_setup_is_a_deny",
        ),
    ),
    # ── M5t-a PR4 P3 4라운드 — setup 판정은 허용 목록이다(batch-6) ──
    Mutant(
        # 허용 모양 검사가 메타 문자 하나(`&`)를 놓친다 — `rcm setup --help & rcm setup …` 이
        # 도움말로 읽혀 지나간다(P3 4라운드)
        name="guard-setup-plain-misses-a-metachar",
        path="tools/guard_production.py",
        old='_PLAIN_FORBIDDEN = frozenset(";&|$`(){}<>\\\\*?[]#!^")\n',
        new='_PLAIN_FORBIDDEN = frozenset(";|$`(){}<>\\\\*?[]#!^")\n',
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_round4_shell_tricks_around_setup_are_denied",
            "tests/test_guard_production_setup.py::"
            "test_tr20_setup_help_passes_only_in_the_plain_shape",
        ),
    ),
    Mutant(
        # setup 의 상대 경로를 받는다 — 훅이 짐작한 cwd 로 풀어 시험 폴더로 본다(P3 4라운드)
        name="guard-setup-relative-path-allowed",
        path="tools/guard_production.py",
        old="                if value is not None and not _anchored(value):\n",
        new="                if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr33_a_relative_path_is_denied_wherever_the_session_stands",
            "tests/test_guard_production_setup.py::"
            "test_tr33_a_relative_data_dir_is_denied_in_any_working_folder",
        ),
    ),
    Mutant(
        # 심볼릭 링크를 풀지 않는다 — 운영 뿌리를 가리키는 링크 아래 경로가 지나간다(P3 4라운드
        # LOW 6)
        name="guard-setup-realpath-skipped",
        path="tools/guard_production.py",
        old="    return Path(_realpath(str(path)))\n",
        new="    return path\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_a_symlink_into_a_production_root_is_denied",
        ),
    ),
    Mutant(
        # 그물이 rcm 다음 하위 명령 자리를 보지 않는다 — `rcm ${S}tup` · `$R ${S}tup` 이 낱말 setup
        # 없이 지나간다(P3 4라운드)
        name="guard-setup-subcommand-place-unchecked",
        path="tools/guard_production.py",
        old="    for position in range(index + 1, len(tokens)):\n",
        new="    return False\n    for position in range(index + 1, len(tokens)):\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_a_subcommand_the_shell_makes_after_rcm_is_denied",
            "tests/test_guard_production_setup.py::"
            "test_tr20_round4_shell_tricks_around_setup_are_denied",
        ),
    ),
    # ── M5t-a PR4 P3 5라운드 · P6 (batch 7) — guard 의 남은 길과 변이 없던 규칙 ──
    Mutant(
        # 인자를 넘기는 런처(xargs · parallel · find -exec · fd -x …) 낱말을 그물이 보지 않는다 —
        # `… | xargs rcm` 이 낱말 setup 없이 setup 에 닿는다(P3 5라운드 v1-1, P6 재확인 1)
        name="guard-setup-xargs-feeder-allowed",
        path="tools/guard_production.py",
        old="    if names & _FEEDERS or _FEEDER_FLAGS.intersection(words):\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_b8_1_a_launcher_word_anywhere_with_an_rcm_word_is_denied",
        ),
    ),
    Mutant(
        # 터미널을 주는 런처(script · unbuffer · expect · tmux …) 낱말을 그물이 보지 않는다 —
        # `script -q /dev/null rcm` 의 첫 실행 질문이 setup 을 돌린다(P3 5라운드 v1-2, P6 재확인 1)
        name="guard-setup-pty-bare-rcm-allowed",
        path="tools/guard_production.py",
        old="    if names & _PTY_LAUNCHERS:\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_b8_1_a_launcher_word_anywhere_with_an_rcm_word_is_denied",
        ),
    ),
    Mutant(
        # 펼쳐 rcm 이 되는 글롭(`r?m`)을 rcm 낱말로 보지 않는다 — 리다이렉션이 앞에 붙어 명령 자리
        # 규칙이 못 보는 `<f xargs ./.venv/bin/r?m` 이 지나간다(P6 재확인 1)
        name="guard-launcher-glob-rcm-missed",
        path="tools/guard_production.py",
        old='    if any(c in name for c in "*?[") and any(\n',
        new="    if False and any(\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_b8_1_a_launcher_word_anywhere_with_an_rcm_word_is_denied",
        ),
    ),
    Mutant(
        # 셸이 바꾸는 글자(리다이렉션 `<` 포함)가 든 낱말을 모두 rcm 으로 본다 — rcm 이 없는
        # `xargs python3 x.py < /tmp/a` 를 막는다(과잉 차단, P6 재확인 1 · v2-5)
        name="guard-launcher-any-shaped-word-counts",
        path="tools/guard_production.py",
        old='    if "$" in token or "`" in token:\n',
        new="    if any(c in _SHAPING for c in token):\n        return True\n    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::test_b8_1_a_launcher_without_an_rcm_word_passes",
        ),
    ),
    Mutant(
        # 서비스가 실행하는 venv 의 원본이 링크된 워크트리면 운영에서 뺀다 — 워크트리에서 도는
        # 운영 서비스의 체크아웃 · venv 를 편집 · setup 규칙이 모른다(P3 5라운드 v1-3)
        name="guard-linked-worktree-service-dropped",
        path="tools/guard_production.py",
        old="        if _is_linked_worktree(checkout) and not runs:\n",
        new="        if _is_linked_worktree(checkout):\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_g3_a_service_venv_that_installs_a_linked_worktree_is_production",
        ),
    ),
    Mutant(
        # 체크아웃 안의 venv 는 서비스가 실행해도 운영에서 뺀다 — 서비스가 워크트리의 `.venv` 를
        # 실행하는 머신에서 운영 보호가 꺼진다(P6 재확인 2 · v2-2)
        name="guard-service-venv-inside-checkout-dropped",
        path="tools/guard_production.py",
        old="        if checkout is None or (inside(venv, checkout) and not runs):\n",
        new="        if checkout is None or inside(venv, checkout):\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_b8_2_a_service_that_runs_the_venv_inside_its_checkout_is_production",
        ),
    ),
    Mutant(
        # `nice` 를 떼지 않는다 — `nice -n 5 rcm token --config <운영>` 이 지나간다(P6 재확인 7)
        name="guard-nice-not-stripped",
        path="tools/guard_production.py",
        old='        if _name(head) == "nice":\n',
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::test_b8_7_nice_timeout_and_env_split_do_not_hide_rcm",
        ),
    ),
    Mutant(
        # timeout 의 시간 낱말을 남긴다 — `timeout 30 rcm serve` 의 명령이 `30` 이 된다(P6 재확인 7)
        name="guard-timeout-duration-kept",
        path="tools/guard_production.py",
        old="            if index < len(tokens) and _DURATION.fullmatch(tokens[index]):\n",
        new="            if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::test_b8_7_nice_timeout_and_env_split_do_not_hide_rcm",
        ),
    ),
    Mutant(
        # `env -S '…'` 의 글을 나누지 않는다 — 그 안의 rcm 을 보지 못한다(P6 재확인 7)
        name="guard-env-split-string-ignored",
        path="tools/guard_production.py",
        old="            if split is not None:\n",
        new="            if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::test_b8_7_nice_timeout_and_env_split_do_not_hide_rcm",
        ),
    ),
    Mutant(
        # `remote_ci_monitor` 경로 조각(`src/remote_ci_monitor/…`)을 rcm 낱말로 센다 — 그 폴더를
        # 읽는 `find … -exec ruff` · `git ls-files … | xargs` 가 막힌다(P6 재확인 354 · v2-1)
        name="guard-rcm-word-path-fragment-counts",
        path="tools/guard_production.py",
        old='    r"|(?:(?<![\\w/-])|(?<![\\w])-[A-Za-z]*m)remote_ci_monitor(?![\\w/-])",\n',
        new='    r"|(?:(?<![\\w-])|(?<![\\w])-[A-Za-z]*m)remote_ci_monitor(?![\\w-])",\n',
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_b9_354_a_path_fragment_or_an_argument_variable_beside_a_launcher_passes",
        ),
    ),
    Mutant(
        # 펼친 끝 조각을 보지 않는다 — `xargs ruff check "$PWD/x"` 가 막힌다(P6 재확인 354 · v2-2)
        name="guard-launcher-variable-tail-ignored",
        path="tools/guard_production.py",
        old="        return after and _open_tail(token)\n",
        new="        return after\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_b9_354_a_path_fragment_or_an_argument_variable_beside_a_launcher_passes",
        ),
    ),
    Mutant(
        # 런처 앞의 변수도 센다 — `echo $HOME | xargs ls` 가 막힌다(P6 재확인 354)
        name="guard-launcher-variable-before-counts",
        path="tools/guard_production.py",
        old="        return after and _open_tail(token)\n",
        new="        return _open_tail(token)\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_b9_354_a_path_fragment_or_an_argument_variable_beside_a_launcher_passes",
        ),
    ),
    Mutant(
        # 런처 규칙의 거절이 원인과 나누는 법을 말하지 않는다(P6 재확인 354)
        name="guard-launcher-deny-cause-dropped",
        path="tools/guard_production.py",
        old="        return _not_plain(_launcher_cause(command))\n",
        new="        return _not_plain()\n",
        tests=(
            "tests/test_guard_production_setup.py::test_b9_354_the_launcher_deny_names_its_cause_and_says_split",
        ),
    ),
    Mutant(
        # timeout 의 시간을 `\d+(.\d+)?` 로만 읽는다 — `timeout .5 rcm serve` 의 명령이 `.5` 가
        # 된다(P6 재확인 v1-6 · v2-5)
        name="guard-timeout-strtod-duration-missed",
        path="tools/guard_production.py",
        old=(
            '    r"(?:(?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:e[+-]?\\d+)?|inf(?:inity)?)[smhd]?", '
            "re.IGNORECASE\n"
        ),
        new='    r"\\d+(?:\\.\\d+)?[smhd]?"\n',
        tests=(
            "tests/test_guard_production_setup.py::test_b9_timeout_durations_that_strtod_reads_are_stripped",
        ),
    ),
    Mutant(
        # 감싸기를 이름(basename)이 아니라 글자로 본다 — `/usr/bin/env rcm token --config <운영>`
        # · `/usr/bin/nohup rcm serve` 가 지나간다(P3 5라운드 v2-1)
        name="guard-wrapper-path-missed",
        path="tools/guard_production.py",
        old="        if _name(head) in WRAPPERS:\n",
        new="        if head in WRAPPERS:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_g4_a_wrapper_named_by_its_path_does_not_hide_rcm",
        ),
    ),
    Mutant(
        # 반복한 값 플래그의 앞 값을 보지 않는다 — `--data-dir <운영> --data-dir /tmp/d` 처럼 앞에
        # 둔 운영 값이 빠진다(P3 5라운드 v2-3)
        name="guard-setup-earlier-values-skipped",
        path="tools/guard_production.py",
        old="    for flag in _SETUP_VALUE_FLAGS:\n",
        new="    return out\n    for flag in _SETUP_VALUE_FLAGS:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_g6_an_earlier_value_of_a_repeated_flag_is_judged_too",
        ),
    ),
    Mutant(
        # 앞머리의 상대 HOME · XDG_CONFIG_HOME 을 받는다 — 작업 폴더에 기댄 자리를 훅이 믿는다
        # (P3 5라운드 v2-3)
        name="guard-setup-relative-home-allowed",
        path="tools/guard_production.py",
        old=(
            '        if value and not (value.startswith("/") or (name in _ENV_TILDE_OK and '
            "_anchored(value))):\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr33_a_relative_home_or_config_home_in_front_is_denied",
        ),
    ),
    Mutant(
        # 앞머리 값의 맨 앞이 아닌 `~`(`a:~/b`)를 받는다 — 셸은 펼치고 훅은 글자로 본다(P3 5라운드
        # v2-3)
        name="guard-setup-inner-tilde-allowed",
        path="tools/guard_production.py",
        old='        if "~" in value[1:]:\n',
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_g6_a_tilde_past_the_start_of_a_prefix_value_is_not_the_plain_shape",
        ),
    ),
    Mutant(
        # 경로 값의 `~` 를 셸(세션의 HOME)로 푸는 갈래를 뺀다 — `HOME=<시험> rcm setup --data-dir
        # ~/.local/share/rcm` 이 운영 data_dir 을 겨눠도 지나간다(P3 5라운드 v2-3)
        name="guard-setup-session-tilde-skipped",
        path="tools/guard_production.py",
        old="            options.append(_home_joined(session_home, value))\n",
        new="            pass\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr33_the_shell_expands_tilde_and_variables_with_its_own_home_not_the_prefix",
        ),
    ),
    Mutant(
        # 허용 모양의 `--help` 도 해석기에 넘긴다 — 해석기가 거절해 평범한 `rcm setup --help` 가
        # 막힌다(P3 5라운드 v2-3)
        name="guard-setup-help-judged",
        path="tools/guard_production.py",
        old="    if _wants_help(list(plain.args)):\n        return None\n",
        new="",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_tr20_the_plain_shapes_reach_the_resolver_and_pass",
        ),
    ),
    # ── M5t-a PR4 P5 GAP (batch 7) — setup 의 출력 · 조회 · 스캔 ──
    Mutant(
        # launchctl 의 0 아닌 종료를 모두 「올라가지 않음」으로 읽는다 — 도메인이 없는 머신에서
        # 「모름」 경고 없이 시작 명령을 찍는다(P5 A-E2)
        name="setup-launchd-unknown-read-as-absent",
        path="src/remote_ci_monitor/setup.py",
        old="        return False if LAUNCHD_NO_SERVICE in text else None\n",
        new="        return False\n",
        tests=("tests/test_setup.py::test_s7_launchd_only_a_missing_service_is_not_loaded",),
    ),
    Mutant(
        # systemctl 의 버스 실패(1)도 「올라가지 않음」으로 읽는다(P5 A-E2)
        name="setup-systemd-unknown-read-as-absent",
        path="src/remote_ci_monitor/setup.py",
        old="    if active is None or active[0] != SYSTEMD_INACTIVE:\n",
        new="    if active is None:\n",
        tests=("tests/test_setup.py::test_s7_systemd_only_an_inactive_unit_is_not_loaded",),
    ),
    Mutant(
        # is-active 의 3 을 stdout 과 상관없이 「없음」으로 읽는다 — activating · reloading 인
        # 유닛이 「올라가지 않음」이 된다(P6 재확인 4 · v1-2)
        name="setup-systemd-activating-read-as-absent",
        path="src/remote_ci_monitor/setup.py",
        old="    return False if state in SYSTEMD_ABSENT_STATES else None\n",
        new="    return False\n",
        tests=("tests/test_setup.py::test_b8_4_systemd_exit_3_is_absent_only_for_an_absent_state",),
    ),
    Mutant(
        # `--bind` 의 이름을 받는다 — 묶어 보는 자리에서 DNS · mDNS 로 이름을 푼다(P5 A-E7)
        name="setup-bind-name-resolved",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "        problem = core.address_problem(bind)  "
            "# 이름은 풀지 않는다 — DNS · mDNS 를 묻지 않는다\n"
        ),
        new=(
            "        problem = None if world.is_local_address(bind) else "
            "core.address_problem(bind)\n"
        ),
        tests=("tests/test_setup.py::test_s10_bind_takes_an_address_not_a_name",),
    ),
    Mutant(
        # 괄호를 친 IPv6 주소(`[::1]`)를 이름이라고 거절한다 — 무엇을 고칠지 틀리게 말한다
        # (P6 재확인 6)
        name="setup-bind-brackets-called-a-name",
        path="src/remote_ci_monitor/core/setup.py",
        old="        return BRACKETED_ADDRESS\n",
        new="        return NAME_NOT_ADDRESS\n",
        tests=("tests/test_setup.py::test_b8_6_a_bracketed_bind_is_told_to_drop_the_brackets",),
    ),
    Mutant(
        # 모두 0 인 IPv6(`0:0:0:0:0:0:0:0`)를 그대로 적는다 — `::` 과 다른 글자라 「모든 주소」
        # 규칙이 보지 못한다(P6 재확인 6)
        name="setup-bind-ipv6-not-normalized",
        path="src/remote_ci_monitor/setup.py",
        old="        bind = core.normal_address(bind)\n",
        new="        pass\n",
        tests=(
            "tests/test_setup.py::test_b8_6_an_all_zero_ipv6_bind_is_written_as_the_all_address",
        ),
    ),
    Mutant(
        # 역할 스캔이 읽지 못한 설정으로 setup 을 멈춘다 — TOML · UTF-8 이 아닌 server.toml 하나가
        # 워커 setup 도, `--force config` 로 고치는 길도 막는다(P5 A-E5)
        name="setup-unreadable-config-blocks",
        path="src/remote_ci_monitor/setup.py",
        old="    roles_here, unread = scan_roles(os.environ)\n",
        new="    roles_here, unread = existing_roles(os.environ), None\n",
        tests=("tests/test_setup.py::test_s9_an_unreadable_existing_config_is_a_warning",),
    ),
    Mutant(
        # 읽지 못한 서버 설정의 길에서 클라이언트 역할을 찾지 않는다 — client.toml · RCM_SERVER 가
        # 있어도 역할 목록에서 빠진다(P6 재확인 5 · v1-3)
        name="setup-unreadable-config-drops-the-client",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '        if client is not None or environ.get("RCM_SERVER") or '
            'environ.get("RCM_TOKEN"):\n'
        ),
        new="        if False:\n",
        tests=(
            "tests/test_setup.py::"
            "test_b8_5_an_unreadable_server_config_still_finds_the_client_role",
        ),
    ),
    Mutant(
        # setup 의 systemd 워커 유닛이 `init worker` 의 것으로 돌아간다 — 라벨 로그 · HOME 이 없고
        # 머리 주석이 `rcm init worker` 를 말한다(P5 B-E13 · A-E9)
        name="setup-worker-unit-without-log-and-home",
        path="src/remote_ci_monitor/setup.py",
        old="    return core.worker_unit(\n",
        new="    return cli.worker_unit(rcm, plan.config, home)\n    return core.worker_unit(\n",
        tests=(
            "tests/test_setup.py::test_s6_the_systemd_worker_unit_logs_to_its_label_and_sets_home",
        ),
    ),
    Mutant(
        # 서비스 관리자가 없는 OS 에서 토큰 명령을 찍지 않는다 — 코디네이터를 손으로 띄운 사람이
        # 같은 빌드로 토큰을 만드는 길을 모른다(P5 A-E3)
        name="setup-tokens-dropped-without-a-manager",
        path="src/remote_ci_monitor/setup.py",
        old='            plan.tokens = core.token_commands(rcm or Path("rcm"), plan.config)\n',
        new="            pass\n",
        tests=("tests/test_setup.py::test_s8_tokens_are_printed_without_a_service_manager",),
    ),
    Mutant(
        # 바꿔 끼우는 순서를 찍지 않는다 — `--force service` 로 다시 쓴 파일이나 이미 올라간 라벨을
        # `cp -n` 과 bootstrap 만으로는 바꿀 수 없다(P5 B-E2)
        name="setup-swap-order-not-printed",
        path="src/remote_ci_monitor/setup.py",
        old="    plan.replacing = bool(loaded) or (bool(forced) and staged.exists())\n",
        new="    plan.replacing = False\n",
        tests=(
            "tests/test_setup.py::test_s1_a_loaded_label_prints_the_launchd_swap_order",
            "tests/test_setup.py::test_s1_force_service_prints_the_systemd_swap_order",
        ),
    ),
    Mutant(
        # linger 줄을 시작 명령 뒤로 돌린다 — 헤드리스 Linux 에서 user manager 없이 시작 명령이 먼저
        # 실패한다(P5 B-E5)
        name="setup-linger-after-the-start",
        path="src/remote_ci_monitor/setup.py",
        old='            err.write(f"  {LINGER_LINE}\\n")\n',
        new="            pass\n",
        tests=("tests/test_setup.py::test_s3_on_linux_linger_comes_before_the_start",),
    ),
    Mutant(
        # 워커도 서비스 시작 명령을 토큰보다 먼저 찍는다 — 토큰 없이 시작한 워커는 거절당하며
        # 재시작을 되풀이한다(P5 B-E9)
        name="setup-worker-starts-before-its-token",
        path="src/remote_ci_monitor/setup.py",
        old="    token_first = plan.role == dc.ROLE_WORKER\n",
        new="    token_first = False\n",
        tests=(
            "tests/test_setup.py::test_s5_a_worker_puts_the_token_in_before_starting_the_service",
        ),
    ),
    Mutant(
        # 제거하는 한 줄을 찍지 않는다 — 되돌리는 길(bootout · disable, 설치한 파일)을 모른다
        # (P5 B-E3)
        name="setup-remove-line-dropped",
        path="src/remote_ci_monitor/setup.py",
        old='    err.write(f"{removal}\\n")\n',
        new="    pass\n",
        tests=(
            "tests/test_setup.py::test_s2_the_output_says_how_to_remove_it",
            "tests/test_setup.py::test_s2_a_client_is_told_which_file_to_remove",
        ),
    ),
    Mutant(
        # 제거 줄이 설치 자리의 파일을 cmp 없이 지운다 — setup 이 쓰지 않은 같은 이름의 서비스를
        # 내리고 지우라고 한다(P6 재확인 3 · v2-3)
        name="setup-remove-line-without-cmp",
        path="src/remote_ci_monitor/core/setup.py",
        old=(
            '            service = f"{same} && {{ launchctl bootout {gui_domain(uid)}/{q(label)}; '
            '{gone}; }}; "\n'
        ),
        new=(
            '            service = f"{{ launchctl bootout {gui_domain(uid)}/{q(label)}; '
            '{gone}; }}; "\n'
        ),
        tests=(
            "tests/test_setup.py::"
            "test_b8_3_the_remove_line_takes_the_installed_file_only_when_setup_wrote_it",
        ),
    ),
    Mutant(
        # 이미 올라간 라벨이어도 제거 줄이 아무 말을 하지 않는다 — setup 이 「건드리지 않는다」고
        # 한 서비스를 setup 의 것처럼 지우라고 읽힌다(P6 재확인 3)
        name="setup-remove-line-silent-on-a-preloaded-label",
        path="src/remote_ci_monitor/core/setup.py",
        old="    if service and preloaded:\n",
        new="    if False:\n",
        tests=("tests/test_setup.py::test_b8_3_a_label_already_loaded_may_not_be_setups",),
    ),
    Mutant(
        # 제거 줄이 내리기의 성공에 지우기를 건다 — 이미 내려간 서비스면 설치 자리의 파일이
        # 남는다(P6 재확인 v1-5 · v2-4)
        name="setup-remove-line-unload-gates-the-rm",
        path="src/remote_ci_monitor/core/setup.py",
        old=(
            '            service = f"{same} && {{ launchctl bootout {gui_domain(uid)}/{q(label)}; '
            '{gone}; }}; "\n'
        ),
        new=(
            '            service = f"{same} && launchctl bootout {gui_domain(uid)}/{q(label)} && '
            '{gone}; "\n'
        ),
        tests=(
            "tests/test_setup.py::"
            "test_b9_the_remove_line_removes_setups_file_even_when_the_unload_fails",
        ),
    ),
    Mutant(
        # is-active 의 `failed` 를 「없음」으로 읽는다 — 실패한 채 올라가 있는 같은 라벨을 setup 이
        # 모른다(P6 재확인 v1-7)
        name="setup-systemd-failed-read-as-absent",
        path="src/remote_ci_monitor/setup.py",
        old="    if state == SYSTEMD_FAILED:\n",
        new="    if False:\n",
        tests=("tests/test_setup.py::test_b9_systemd_failed_means_the_unit_is_there",),
    ),
    Mutant(
        # 운영 data_dir 「안」을 보지 않는다 — `--data-dir <운영>/x` 가 지나간다(결정 352)
        name="setup-production-inside-missed",
        path="src/remote_ci_monitor/core/setup.py",
        old='    return text == top or text.startswith(top.rstrip("/") + "/")\n',
        new="    return text == top\n",
        tests=(
            "tests/test_setup.py::test_b9_352_setup_refuses_a_production_target_whatever_shell_built_it",
        ),
    ),
    Mutant(
        # 읽지 못한 rcm 서비스를 건너뛴다 — 무엇을 쓰는지 모르는데 쓴다(결정 352, 닫는 쪽)
        name="setup-production-unreadable-ignored",
        path="src/remote_ci_monitor/core/setup.py",
        old="        if svc.problem is not None:\n",
        new="        if False:\n",
        tests=("tests/test_setup.py::test_b9_352_an_rcm_service_setup_cannot_read_closes",),
    ),
    Mutant(
        # 운영 라벨을 보지 않는다 — 운영 서비스와 같은 라벨의 서비스 파일을 쓴다(결정 352)
        name="setup-production-label-ignored",
        path="src/remote_ci_monitor/core/setup.py",
        old="        if mine.intersection(names(svc.names)) and not own(svc):\n",
        new="        if False:\n",
        tests=(
            "tests/test_setup.py::test_b9_352_the_production_label_needs_force_service_and_the_same_file",
        ),
    ),
    Mutant(
        # `--force service` 만으로 운영 라벨을 받는다 — 설치 파일이 setup 이 쓴 것인지(cmp) 보지
        # 않는다(결정 352)
        name="setup-production-own-without-cmp",
        path="src/remote_ci_monitor/core/setup.py",
        old="        return named and placed and svc.data is not None and svc.data in written\n",
        new="        return named and placed\n",
        tests=(
            "tests/test_setup.py::test_b9_352_the_production_label_needs_force_service_and_the_same_file",
            "tests/test_setup.py::test_b9_352_setups_own_installed_service_still_guards_its_config",
        ),
    ),
    Mutant(
        # setup 자신의 서비스(라벨 · `--force service` · 같은 바이트)면 설정 · data_dir · venv ·
        # 체크아웃도 견주지 않는다 — 같은 인자에 `--force all` 이면 그 서비스의 설정을 덮는다
        # (batch 10 H1)
        name="setup-production-own-skips-every-piece",
        path="src/remote_ci_monitor/core/setup.py",
        old="        for svc in services:\n            for attr, what in PRODUCTION_PIECES:\n",
        new=(
            "        for svc in services:\n            if own(svc):\n                continue\n"
            "            for attr, what in PRODUCTION_PIECES:\n"
        ),
        tests=(
            "tests/test_setup.py::test_b9_352_setups_own_installed_service_still_guards_its_config",
            "tests/test_setup.py::test_b10_h1_setups_own_service_is_free_of_the_label_check_only",
        ),
    ),
    Mutant(
        # 쓰기 직전의 두 번째 확인이 없다 — 스캔 뒤에 생긴 유닛을 못 본다(결정 352)
        name="setup-production-second-check-dropped",
        path="src/remote_ci_monitor/setup.py",
        old="        _check_production(args, plan, world)  # 쓰기 직전에 한 번 더(결정 352)\n",
        new="        pass  # 쓰기 직전에 한 번 더(결정 352)\n",
        tests=(
            "tests/test_setup.py::test_b9_352_a_unit_that_appears_after_the_scan_is_seen_before_writing",
        ),
    ),
    Mutant(
        # 대상의 심볼릭 링크를 풀지 않는다 — 운영 data_dir 을 가리키는 링크가 지나간다(결정 352)
        name="setup-production-symlink-not-resolved",
        path="src/remote_ci_monitor/setup.py",
        old="        {flag: real_path(path) for flag, path in targets.items()},\n",
        new="        dict(targets),\n",
        tests=("tests/test_setup.py::test_b9_352_a_symlink_to_the_production_data_dir_is_refused",),
    ),
    Mutant(
        # darwin 에서도 대소문자를 가린다 — 대소문자만 다른 운영 경로가 지나간다(결정 352)
        name="setup-production-case-not-folded",
        path="src/remote_ci_monitor/setup.py",
        old="        fold_case=fold,\n        installed=",
        new="        fold_case=False,\n        installed=",
        tests=("tests/test_setup.py::test_b9_352_darwin_compares_paths_without_case",),
    ),
    Mutant(
        # `$XDG_CONFIG_HOME/systemd/user` 를 찾지 않는다(결정 352)
        name="setup-scan-xdg-units-missed",
        path="src/remote_ci_monitor/setup.py",
        old='        found.append((Path(xdg) / "systemd" / "user", False, first))\n',
        new="        pass\n",
        tests=("tests/test_setup.py::test_b9_352_systemd_units_in_every_supported_place_are_seen",),
    ),
    Mutant(
        # 시스템 자리(`/Library/LaunchDaemons` · `/etc/systemd/system` …)를 찾지 않는다(결정 352)
        name="setup-scan-system-places-missed",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    found += [(place, place.name in _ROOT_PLACES, first) for place in "
            "SYSTEM_SERVICE_PLACES]\n"
        ),
        new="    found += []\n",
        tests=("tests/test_setup.py::test_b9_352_systemd_units_in_every_supported_place_are_seen",),
    ),
    Mutant(
        # 스캔이 `$HOME` 만 본다 — `HOME=/tmp/x rcm setup --config <진짜 홈>/…` 가 진짜 홈의
        # 운영 설정을 덮는다(batch 10 H3)
        name="setup-scan-account-home-missed",
        path="src/remote_ci_monitor/setup.py",
        old="    return [Path.home(), account]\n",
        new="    return [Path.home()]\n",
        tests=("tests/test_setup.py::test_b10_h3_the_scan_reads_the_account_home_not_only_home",),
    ),
    Mutant(
        # `--service-file` 이 가리키는 아무 파일의 바이트가 `written` 에 든다 — 운영 plist 의
        # 사본을 주면 운영 라벨이 setup 의 것이 된다(batch 10 H2)
        name="setup-production-written-reads-any-service-file",
        path="src/remote_ci_monitor/setup.py",
        old="        real_path(plan.service), real_path(plan.config.parent), fold_case=fold\n",
        new="        real_path(plan.service), real_path(plan.service), fold_case=fold\n",
        tests=(
            "tests/test_setup.py::"
            "test_b10_h2_a_copy_outside_the_config_folder_does_not_make_the_label_setups",
        ),
    ),
    Mutant(
        # own 이 서비스 파일이 그 라벨의 설치 자리인지 보지 않는다(batch 10 H2)
        name="setup-production-own-anywhere",
        path="src/remote_ci_monitor/core/setup.py",
        old=(
            "        placed = installed is not None and same_or_inside(svc.file, installed, "
            "fold_case=fold_case)\n"
        ),
        new="        placed = True\n",
        tests=(
            "tests/test_setup.py::"
            "test_b10_h2_own_needs_the_install_place_and_the_service_file_is_refused_first",
        ),
    ),
    Mutant(
        # 설치 자리를 글자로만 견준다 — LaunchAgents 를 가리키는 폴더 링크 안에 쓴다(batch 10 H2)
        name="setup-install-place-links-not-resolved",
        path="src/remote_ci_monitor/core/setup.py",
        old="        if resolve is not None and same_or_inside(\n",
        new="        if False and same_or_inside(\n",
        tests=("tests/test_setup.py::test_b10_h2_an_install_place_is_found_through_links_and_xdg",),
    ),
    Mutant(
        # `$XDG_CONFIG_HOME/systemd/user` 가 설치 자리가 아니다 — setup 이 그 안에 쓴다(batch 10 H2)
        name="setup-install-place-xdg-missed",
        path="src/remote_ci_monitor/core/setup.py",
        old='        user += (xdg / "systemd" / "user",)\n',
        new="        pass\n",
        tests=("tests/test_setup.py::test_b10_h2_an_install_place_is_found_through_links_and_xdg",),
    ),
    Mutant(
        # 유닛의 `--data-dir` 플래그와 env 값을 data_dir 로 보지 않는다(batch 10 M1)
        name="setup-scan-flag-and-env-data-dirs-missed",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "        raws += [raw for raw in (sf.env.get(env_name), "
            'launch.get("data_dir")) if raw]\n'
        ),
        new="        raws += []\n",
        tests=("tests/test_setup.py::test_b10_m1_every_data_dir_a_unit_can_use_is_protected",),
    ),
    Mutant(
        # 다른 data_dir 들을 모아도 견주지 않는다(batch 10 M1)
        name="setup-production-other-data-dirs-unchecked",
        path="src/remote_ci_monitor/core/setup.py",
        old='    ("data_dirs", "data_dir"),\n',
        new="",
        tests=("tests/test_setup.py::test_b10_m1_every_data_dir_a_unit_can_use_is_protected",),
    ),
    Mutant(
        # `bin/python` 의 심볼릭 링크를 따라간다 — `python -m` 유닛의 venv 를 놓친다(batch 10 M2)
        name="setup-scan-python-symlink-followed",
        path="src/remote_ci_monitor/setup.py",
        old="    for exe in (Path(os.path.abspath(found)), Path(os.path.realpath(found))):\n",
        new="    for exe in (Path(os.path.realpath(found)),):\n",
        tests=(
            "tests/test_setup.py::test_b10_m2_a_python_m_unit_names_the_venv_its_python_sits_in",
        ),
    ),
    Mutant(
        # `python -m remote_ci_monitor` 꼴을 rcm 의 하위 명령으로 풀지 않는다(batch 10 M2)
        name="setup-scan-package-module-unread",
        path="src/remote_ci_monitor/setup.py",
        old="        if argv[1:3] == _PACKAGE_MODULE:\n",
        new="        if False:\n",
        tests=(
            "tests/test_setup.py::test_b10_m2_a_python_m_unit_names_the_venv_its_python_sits_in",
        ),
    ),
    Mutant(
        # `EnvironmentFile=` · 펼치지 않은 지정자 · 읽지 못한 줄이 있는 rcm 유닛을 그대로 믿는다
        # (batch 10 M3)
        name="setup-scan-unfollowed-lines-trusted",
        path="src/remote_ci_monitor/setup.py",
        old="    skipped = [*sf.unfollowed, *sf.unreadable_lines]\n",
        new="    skipped = []\n",
        tests=("tests/test_setup.py::test_b10_m3_a_unit_with_lines_setup_does_not_follow_closes",),
    ),
    Mutant(
        # stat 의 PermissionError 가 「unexpected error」로 새어 나간다 — 파일 이름이 없다
        # (batch 10 L1)
        name="setup-scan-stat-error-escapes",
        path="src/remote_ci_monitor/setup.py",
        old="            except OSError as e:  # stat 할 권한이 없다",
        new="            except ArithmeticError as e:  # stat 할 권한이 없다",
        tests=(
            "tests/test_setup.py::"
            "test_b10_l1_a_service_file_setup_may_not_read_closes_without_a_traceback",
        ),
    ),
    Mutant(
        # 제거 줄이 내리기의 실패와 상관없이 설치 파일을 지운다는 안내가 없다(batch 10 L2)
        name="setup-remove-note-dropped",
        path="src/remote_ci_monitor/setup.py",
        old='        err.write(f"{core.REMOVE_NOTE}\\n")\n',
        new="        pass\n",
        tests=(
            "tests/test_setup.py::"
            "test_b10_l2_the_remove_line_says_it_deletes_even_when_the_unload_fails",
        ),
    ),
    Mutant(
        # 읽지 못한 rcm 같은 파일을 rcm 이 아닌 것으로 본다(결정 352, 닫는 쪽)
        name="setup-scan-unreadable-rcm-skipped",
        path="src/remote_ci_monitor/setup.py",
        old="            return core.RcmService(stem, file, (stem,), problem=reason)\n",
        new="            return None\n",
        tests=("tests/test_setup.py::test_b9_352_an_rcm_service_setup_cannot_read_closes",),
    ),
    Mutant(
        # `--config` 없는 rcm 서비스를 건너뛴다 — 어느 설정 · data_dir 인지 모르는데 쓴다(결정 352)
        name="setup-scan-no-config-allowed",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '            return problem("it names no --config, so setup cannot tell which config '
            'it reads")\n'
        ),
        new="            return None\n",
        tests=("tests/test_setup.py::test_b9_352_an_rcm_service_setup_cannot_read_closes",),
    ),
    Mutant(
        # 서비스 venv 의 editable 소스(체크아웃)를 모른다(결정 352)
        name="setup-scan-checkout-missed",
        path="src/remote_ci_monitor/setup.py",
        old="    checkout = _editable_checkout(venv) if venv is not None else None\n",
        new="    checkout = None\n",
        tests=(
            "tests/test_setup.py::test_b9_352_setup_refuses_a_production_target_whatever_shell_built_it",
        ),
    ),
    Mutant(
        # 서비스가 실행하는 venv 를 모른다(결정 352)
        name="setup-scan-venv-missed",
        path="src/remote_ci_monitor/setup.py",
        old="    venv = _venv_of(sf.program, sf.env)\n",
        new="    venv = None\n",
        tests=(
            "tests/test_setup.py::test_b9_352_setup_refuses_a_production_target_whatever_shell_built_it",
        ),
    ),
    Mutant(
        # 마지막 doctor 줄이 맨 이름 rcm 이다 — PATH 의 다른 빌드가 그 머신을 잰다(P5 B-E7)
        name="setup-doctor-line-bare-rcm",
        path="src/remote_ci_monitor/core/setup.py",
        old='    words = [q(str(rcm)) if rcm is not None else "rcm", "doctor", "--role", role]\n',
        new='    words = ["rcm", "doctor", "--role", role]\n',
        tests=(
            "tests/test_setup.py::test_s4_the_last_doctor_line_names_the_rcm_and_the_paths_given",
        ),
    ),
    Mutant(
        # 사용자가 준 `--config` 를 마지막 doctor 줄에 붙이지 않는다 — doctor 가 기본 자리의 다른
        # 설정을 잰다(P5 B-E7)
        name="setup-doctor-line-drops-the-config",
        path="src/remote_ci_monitor/setup.py",
        old="    plan.doctor_config = plan.config if args.config is not None else None\n",
        new="    plan.doctor_config = None\n",
        tests=(
            "tests/test_setup.py::test_s4_the_last_doctor_line_names_the_rcm_and_the_paths_given",
        ),
    ),
    # ── batch 11 (PR #272): 유닛을 systemd 처럼 읽기 · 읽지 못한 파일의 이름 · 남은 LOW ──
    Mutant(
        # 줄 끝 역슬래시로 이어진 ExecStart= 를 잇지 않는다 — argv 가 비어 이름이 rcm 같지 않은
        # 유닛을 건너뛴다(batch 11 HIGH)
        name="doctor-unit-lines-not-continued",
        path="src/remote_ci_monitor/doctor.py",
        old='        if (len(raw) - len(raw.rstrip("\\\\"))) % 2:\n',
        new="        if False:\n",
        tests=(
            "tests/test_setup.py::"
            "test_b11_h_a_continued_execstart_unit_is_read_as_systemd_reads_it",
        ),
    ),
    Mutant(
        # 주석 줄을 버리지 않는다 — 잇는 중의 주석이 argv 에 섞이고, 역슬래시로 끝나는 주석이
        # 다음 ExecStart= 를 삼킨다(batch 11 HIGH)
        name="doctor-unit-comments-joined",
        path="src/remote_ci_monitor/doctor.py",
        old='        if raw.lstrip()[:1] in ("#", ";"):\n            continue\n',
        new="        if False:\n            continue\n",
        tests=(
            "tests/test_setup.py::"
            "test_b11_h_a_continued_execstart_unit_is_read_as_systemd_reads_it",
            "tests/test_setup.py::"
            "test_b11_h_a_comment_ending_in_a_backslash_does_not_swallow_the_next_line",
        ),
    ),
    Mutant(
        # `ExecStart = …` 의 `=` 앞 빈칸을 남긴다 — 키가 ExecStart 가 아니게 된다(batch 11 HIGH)
        name="doctor-unit-key-spaces-kept",
        path="src/remote_ci_monitor/doctor.py",
        old="        key, value = key.strip(), value.strip()\n",
        new="        pass\n",
        tests=(
            "tests/test_setup.py::"
            "test_b11_h_a_continued_execstart_unit_is_read_as_systemd_reads_it",
        ),
    ),
    Mutant(
        # 끝내 읽지 못한 ExecStart= 에 rcm 바이트가 있어도 이름만 보고 건너뛴다(batch 11 HIGH)
        name="setup-scan-unread-execstart-rcm-bytes-skipped",
        path="src/remote_ci_monitor/setup.py",
        old="        if exec_unread and data is not None and _RCM_BYTES.search(data):\n",
        new="        if False:\n",
        tests=(
            "tests/test_setup.py::test_b11_h_an_execstart_setup_cannot_read_with_rcm_bytes_closes",
        ),
    ),
    Mutant(
        # 읽지 못한 파일을 이름과 상관없이 경고만 하고 건너뛴다 — rcm 이름의 파일도 지나간다
        # (batch 11 MED)
        name="setup-scan-unread-rcm-name-warned",
        path="src/remote_ci_monitor/setup.py",
        old="    if unread_may_be_rcm(path):\n",
        new="    if False:\n",
        tests=("tests/test_setup.py::test_b11_m_an_unreadable_file_with_an_rcm_name_still_closes",),
    ),
    Mutant(
        # 읽지 못한 파일을 이름과 상관없이 거절한다 — 다른 프로그램의 파일 하나가 setup 전체를
        # 막는다(batch 11 MED)
        name="setup-scan-unread-other-name-refused",
        path="src/remote_ci_monitor/setup.py",
        old="    if unread_may_be_rcm(path):\n",
        new="    if True:\n",
        tests=(
            "tests/test_setup.py::test_b11_m_an_unreadable_file_another_program_names_only_warns",
        ),
    ),
    Mutant(
        # 링크가 가리키는 파일의 이름을 보지 않는다 — `ci-hub.service` → rcm-server.service 가
        # 경고만 받는다(batch 11 MED)
        name="setup-scan-unread-link-target-name-missed",
        path="src/remote_ci_monitor/setup.py",
        old="        names = dict.fromkeys((path.name, real_path(path).name))\n",
        new="        names = dict.fromkeys((path.name,))\n",
        tests=("tests/test_setup.py::test_b11_m_an_unreadable_file_with_an_rcm_name_still_closes",),
    ),
    Mutant(
        # UTF-8 이 아닌 이름을 다른 프로그램의 이름으로 본다 — 판단할 수 없는 이름이 지나간다
        # (batch 11 MED)
        name="setup-scan-unread-undecodable-name-trusted",
        path="src/remote_ci_monitor/setup.py",
        old="        except UnicodeDecodeError:\n            return True\n",
        new="        except UnicodeDecodeError:\n            return False\n",
        tests=("tests/test_setup.py::test_b11_m_a_name_setup_cannot_judge_closes",),
    ),
    Mutant(
        # 자기 서비스의 조각을 지키는 거절이 다음 할 일을 말하지 않는다(batch 11 L1)
        name="setup-production-own-hint-dropped",
        path="src/remote_ci_monitor/core/setup.py",
        old='                        hint = f"; {OWN_SERVICE_NEXT}" if ours(svc) else ""\n',
        new='                        hint = ""\n',
        tests=(
            "tests/test_setup.py::test_b11_l1_the_own_service_refusal_says_to_remove_it_first",
            "tests/test_setup.py::test_b11_l1_the_hint_is_only_for_the_service_setup_wrote",
            "tests/test_setup.py::"
            "test_b11_l2_force_service_alone_on_the_installed_service_is_refused",
        ),
    ),
    Mutant(
        # passwd 에서 홈을 찾지 못해도 거절하지 않는다 — `$HOME` 만 믿는다(batch 11 L3)
        name="setup-scan-missing-account-home-trusted",
        path="src/remote_ci_monitor/setup.py",
        old="    if account is None:\n        raise SetupFailed(\n",
        new="    if account is None:\n        return [Path.home()]\n        raise SetupFailed(\n",
        tests=("tests/test_setup.py::test_b11_l3_no_account_home_refuses",),
    ),
    Mutant(
        # ExecStart 의 `$VAR` · `${VAR}` 를 글자 그대로 믿는다(batch 11 L4)
        name="setup-scan-exec-variables-trusted",
        path="src/remote_ci_monitor/setup.py",
        old="    if sf.launch_vars:  # systemd 는 펼치고 setup 은 펼치지 않는다(batch 11 L4)\n",
        new="    if False:\n",
        tests=(
            "tests/test_setup.py::"
            "test_b11_l4_an_execstart_with_variables_setup_cannot_expand_closes",
        ),
    ),
    Mutant(
        # `$$`(글자 `$`)도 변수로 본다 — 변수가 없는 유닛을 거절한다(batch 11 L4)
        name="doctor-exec-variable-dollar-dollar-counted",
        path="src/remote_ci_monitor/doctor.py",
        old='        if word.startswith("$$", i):\n',
        new="        if False:\n",
        tests=(
            "tests/test_setup.py::"
            "test_b11_l4_an_execstart_with_variables_setup_cannot_expand_closes",
        ),
    ),
    Mutant(
        # darwin 에서 라벨을 대소문자 그대로 견준다(batch 11 L5)
        name="setup-production-label-case-not-folded",
        path="src/remote_ci_monitor/core/setup.py",
        old=(
            '        return {unicodedata.normalize("NFC", n).casefold() if fold_case else n '
            "for n in of}\n"
        ),
        new="        return set(of)\n",
        tests=("tests/test_setup.py::test_b11_l5_darwin_compares_labels_without_case",),
    ),
    Mutant(
        # 다른 이름의 링크가 가리키는 rcm 을 rcm 으로 보지 않는다(batch 12 MED)
        name="setup-scan-rcm-program-link-missed",
        path="src/remote_ci_monitor/setup.py",
        old='    if real.name == "rcm":\n        return True\n',
        new='    if real.name == "rcm":\n        return False\n',
        tests=("tests/test_setup.py::test_b12_m_a_program_that_is_rcm_under_another_name_is_read",),
    ),
    Mutant(
        # rcm 이 설치된 venv 의 다른 이름 실행 파일을 rcm 으로 보지 않는다(batch 12 MED)
        name="setup-scan-rcm-venv-script-missed",
        path="src/remote_ci_monitor/setup.py",
        old='    return (venv / "pyvenv.cfg").is_file() and any(installed)\n',
        new="    return False\n",
        tests=("tests/test_setup.py::test_b12_m_a_program_that_is_rcm_under_another_name_is_read",),
    ),
    Mutant(
        # rcm 이 설치된 venv 의 파이썬도 rcm 으로 본다 — 다른 스크립트를 띄우는 서비스를
        # 거절한다(batch 12 MED)
        name="setup-scan-rcm-venv-python-counted",
        path="src/remote_ci_monitor/setup.py",
        old='    if real.name.startswith("python") or real.parent.name != "bin":\n',
        new='    if real.parent.name != "bin":\n',
        tests=("tests/test_setup.py::test_b12_m_a_program_in_a_venv_that_is_not_rcm_passes",),
    ),
    Mutant(
        # rcm 이 설치되지 않은 venv 의 실행 파일도 rcm 으로 본다(batch 12 MED)
        name="setup-scan-rcm-venv-not-installed-counted",
        path="src/remote_ci_monitor/setup.py",
        old='    return (venv / "pyvenv.cfg").is_file() and any(installed)\n',
        new='    return (venv / "pyvenv.cfg").is_file()\n',
        tests=("tests/test_setup.py::test_b12_m_a_program_in_a_venv_that_is_not_rcm_passes",),
    ),
    Mutant(
        # 다른 이름의 rcm 의 인자를 rcm 의 파서로 읽지 않는다 — 그 서비스의 config 를
        # 모른다(batch 12 MED)
        name="setup-launch-rcm-program-not-parsed",
        path="src/remote_ci_monitor/setup.py",
        old='        return doctor.rcm_launch("rcm", ["rcm", *argv[1:]])\n',
        new="        return None\n",
        tests=("tests/test_setup.py::test_b12_m_a_program_that_is_rcm_under_another_name_is_read",),
    ),
    Mutant(
        # 명령 줄의 rcm 낱말을 보지 않는다 — `sh -c "cd x;rcm …"` 를 건너뛴다(batch 12 MED)
        name="setup-scan-rcm-command-words-skipped",
        path="src/remote_ci_monitor/setup.py",
        old="        if any(_RCM_COMMAND.search(word) for argv in commands for word in argv):\n",
        new="        if False:\n",
        tests=("tests/test_setup.py::test_b12_m_a_shell_command_line_that_runs_rcm_closes",),
    ),
    Mutant(
        # 경로 마디 `/rcm/` 도 rcm 으로 센다 — ci-watch plist 를 거절한다(batch 12 MED)
        name="setup-scan-rcm-command-path-segment-counted",
        path="src/remote_ci_monitor/setup.py",
        old="rcm(?![\\w./-])|",
        new="rcm(?![\\w.-])|",
        tests=("tests/test_setup.py::test_b12_m_a_command_line_without_rcm_passes",),
    ),
    Mutant(
        # `[Service]` 밖의 줄도 서비스의 것으로 읽는다(batch 12 L1)
        name="doctor-unit-other-section-read",
        path="src/remote_ci_monitor/doctor.py",
        old='        if section not in (None, "Service"):\n',
        new="        if False:\n",
        tests=("tests/test_setup.py::test_b12_l1_the_parser_knows_the_section_and_the_reset",),
    ),
    Mutant(
        # 빈 `ExecStart=` 가 앞의 명령을 지우지 않는다(batch 12 L1)
        name="doctor-unit-execstart-reset-ignored",
        path="src/remote_ci_monitor/doctor.py",
        old="                    execs.clear()\n",
        new="                    pass\n",
        tests=("tests/test_setup.py::test_b12_l1_the_parser_knows_the_section_and_the_reset",),
    ),
    Mutant(
        # ExecStart= 가 여럿이면 마지막 줄만 읽는다 — 앞줄의 rcm 을 놓친다(batch 12 L1)
        name="doctor-unit-first-rcm-execstart-not-chosen",
        path="src/remote_ci_monitor/doctor.py",
        old="        (e for e in execs if e[2] is not None), last\n",
        new="        (e for e in execs if False), last\n",
        tests=("tests/test_setup.py::test_b12_l1_every_execstart_of_the_service_section_is_read",),
    ),
    Mutant(
        # rcm 을 띄우는 ExecStart= 가 둘이어도 하나만 읽고 지나간다(batch 12 L1)
        name="setup-scan-several-rcm-execstarts-allowed",
        path="src/remote_ci_monitor/setup.py",
        old="    if sum(_runs_rcm(argv, sf.env) for argv in sf.exec_argvs) > 1:\n",
        new="    if sum(_runs_rcm(argv, sf.env) for argv in sf.exec_argvs) > 2:\n",
        tests=("tests/test_setup.py::test_b12_l1_several_execstarts_close_when_setup_cannot_tell",),
    ),
    Mutant(
        # 권한이 아닌 이유로 읽지 못한 파일을 조용히 건너뛴다(batch 12 L2)
        name="setup-scan-unread-oserror-skipped",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '            return _unread(path, f"setup cannot read it '
            '({why or type(e).__name__})")\n'
        ),
        new="            return None\n",
        tests=(
            "tests/test_setup.py::"
            "test_b12_l2_a_file_another_error_kept_from_setup_is_not_skipped_quietly",
        ),
    ),
    Mutant(
        # `~/.local/share/systemd/user` 를 보지 않는다(batch 12 L3)
        name="setup-scan-data-home-missed",
        path="src/remote_ci_monitor/setup.py",
        old='        found.append((home / ".local" / "share" / "systemd" / "user", False, home))\n',
        new="",
        tests=("tests/test_setup.py::test_b12_l3_units_in_the_data_home_are_seen",),
    ),
    Mutant(
        # `$XDG_DATA_HOME/systemd/user` 를 보지 않는다(batch 12 L3)
        name="setup-scan-xdg-data-missed",
        path="src/remote_ci_monitor/setup.py",
        old='    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME"):\n',
        new='    for name in ("XDG_CONFIG_HOME",):\n',
        tests=("tests/test_setup.py::test_b12_l3_units_in_the_data_home_are_seen",),
    ),
    Mutant(
        # `/usr/local/lib/systemd/system` 를 보지 않는다(batch 12 L3)
        name="setup-scan-usr-local-places-missed",
        path="src/remote_ci_monitor/setup.py",
        old='    Path("/usr/local/lib/systemd/system"),\n',
        new="",
        tests=("tests/test_setup.py::test_b12_l3_the_system_places_include_xdg_and_usr_local",),
    ),
    # ── M5t-a PR3 — 분배 전용 코디네이터 `lanes = 0` (docs/m5t-workplan.md §7 변이 검사) ──
    Mutant(
        # `lanes = 0` 에서 `@local` 을 살아 있다고 본다 — 레인이 없는 서버의 머신 목록이 로컬
        # 머신을 받을 수 있는 자리로 보이고 머신 탭 · 점검 스위퍼가 그것을 믿는다(TL7)
        name="m5t-lanes-zero-local-alive",
        path="src/remote_ci_monitor/capabilities.py",
        old="                alive=self._has_local_lanes(),\n",
        new="                alive=True,\n",
        tests=("tests/test_lanes_zero.py::test_tl7_at_local_is_not_alive",),
    ),
    Mutant(
        # 기본 풀을 늘 뺀다 — 분배 전용 서버에서 기본 풀 워커가 다 죽어도 `pools_without_workers`
        # 가 비어 `rcm check` 의 pools 경보가 꺼진다(TL13, batch 2 항목 3)
        name="m5t-lanes-zero-default-pool-skipped",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            if row.pool == DEFAULT_POOL and local_lanes:\n",
        new="            if row.pool == DEFAULT_POOL:\n",
        tests=(
            "tests/test_lanes_zero.py::"
            "test_tl13_pools_without_workers_counts_the_default_pool_only_without_local_lanes",
        ),
    ),
    Mutant(
        # 후보 함수가 `lanes = 0` 에서도 `@local` 을 남긴다 — 대기 잡이 로컬 레인을 기다리고
        # 재시작 뒤에도 그렇다(TL4 · TL9, P5 G7)
        name="m5t-lanes-zero-candidates-keep-local",
        path="src/remote_ci_monitor/capabilities.py",
        old='            views = [v for v in views if v.kind != "local"]  # 분배 전용',
        new="            views = list(views)  # 분배 전용",
        tests=(
            "tests/test_lanes_zero.py::test_tl4_a_waiting_job_goes_to_the_worker_that_attaches",
            "tests/test_lanes_zero.py::test_tl9_the_queue_survives_a_restart",
        ),
    ),
    Mutant(
        # `--machine @local` 을 분배 전용 서버에서도 받는다 — 409 대신 「machine @local is down
        # — start rcm worker there」라는 엉뚱한 조언이 간다(TL2, P5 G7)
        name="m5t-lanes-zero-machine-local-accepted",
        path="src/remote_ci_monitor/server.py",
        old="            if view.id == LOCAL_WORKER and not self._has_local_lanes():\n",
        new="            if view.id == LOCAL_WORKER and False:\n",
        tests=(
            "tests/test_lanes_zero.py::"
            "test_tl2_without_workers_a_job_waits_without_an_eta_and_at_local_is_409",
        ),
    ),
    Mutant(
        # 로컬 레인이 없어도 `@local` 의 프로브를 잰다 — 잰 보고가 있으면 `@local` 이 「받을 수
        # 있다」로 보인다(TL8, P5 G7)
        name="m5t-lanes-zero-local-probes-run",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "        if not self._has_local_lanes():\n"
            "            return\n"
            "        with self._measure_lock:\n"
        ),
        new="        with self._measure_lock:\n",
        tests=("tests/test_lanes_zero.py::test_tl8_the_local_probes_do_not_run",),
    ),
    Mutant(
        # 서버가 capacity 를 못 센(null) 답을 옛 서버처럼 읽어 행을 빼다 — 분배 전용 서버에서
        # 갈 곳을 셀 수 없는데 `rcm check` 가 0 으로 끝난다(batch 2 항목 1, PLAN.md 「rcm check」)
        name="m5t-lanes-zero-capacity-null-hidden",
        path="src/remote_ci_monitor/cli.py",
        old=(
            '        return ("capacity", False if health.get("lanes") == 0 else None, '
            "CAPACITY_UNKNOWN_TEXT)\n"
        ),
        new="        return None\n",
        tests=(
            "tests/test_lanes_zero.py::"
            "test_tl3_rcm_check_draws_capacity_unknown_when_the_server_could_not_count",
        ),
    ),
    Mutant(
        # 분배 전용 서버의 `@local` 다시 점검이 MachineDown 으로 떨어진다 — 「start rcm worker
        # there」라는 엉뚱한 조언(batch 2 항목 6 · P5 G6)
        name="m5t-lanes-zero-recheck-local-down",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "        if view.id == LOCAL and not self._has_local_lanes():\n"
            "            raise NoLocalLanes(view.id)\n"
        ),
        new="",
        tests=(
            "tests/test_lanes_zero.py::"
            "test_tl7_recheck_on_at_local_says_this_server_has_no_local_lanes",
        ),
    ),
    Mutant(
        # `rcm check` 의 machines 행이 레인 없는 `@local` 을 센다 — 워커가 없는데 「1 machine」
        # (batch 2 항목 6)
        name="m5t-lanes-zero-machines-row-counts-local",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "    machines = [m for m in machines "
            'if not (m.get("kind") == "local" and m.get("lanes") == 0)]\n'
        ),
        new="",
        tests=(
            "tests/test_lanes_zero.py::test_tl7_rcm_check_does_not_count_at_local_as_a_machine",
        ),
    ),
    Mutant(
        # 갈 곳 잃은 잡이 이유 메모 없이 돌아간다 — 화면이 「no capable machine · unknown」(P5 G5)
        name="m5t-lanes-zero-no-local-lanes-note-dropped",
        path="src/remote_ci_monitor/capabilities.py",
        old="                if local is not None and not self._has_local_lanes():\n",
        new="                if False:\n",
        tests=("tests/test_lanes_zero.py::test_tl15_a_job_with_nowhere_to_go_says_no_local_lanes",),
    ),
    Mutant(
        # 꼴이 깨진 capacity(문자열 · 빠진 키 · total 0 · reachable > total)를 옛 서버처럼 읽어
        # 행을 빼다 — 분배 전용 서버의 `rcm check` 가 0 으로 끝난다(batch 3 항목 1, fail-open)
        name="m5t-lanes-zero-capacity-malformed-hidden",
        path="src/remote_ci_monitor/cli.py",
        old='        return ("capacity", unknown_grade, CAPACITY_UNKNOWN_TEXT)\n',
        new="        return None\n",
        tests=(
            "tests/test_lanes_zero.py::"
            "test_tl3_rcm_check_fails_on_a_malformed_capacity_from_a_dispatch_only_server",
            "tests/test_lanes_zero.py::test_tl3_a_malformed_capacity_draws_the_same_unknown_row_as_null",
        ),
    ),
    Mutant(
        # `/api/health` 가 불릴 때마다 같은 capacity 예외를 다시 남긴다 — `last_error` 의 다른
        # 오류를 덮고 로그가 찬다(batch 3 항목 2)
        name="m5t-lanes-zero-capacity-error-every-call",
        path="src/remote_ci_monitor/server.py",
        old="            if fresh:\n                self.record_error(err[0], detail=err[1])\n",
        new="            if True:\n                self.record_error(err[0], detail=err[1])\n",
        tests=(
            "tests/test_lanes_zero.py::"
            "test_tl3_a_capacity_error_is_logged_once_not_on_every_health_call",
        ),
    ),
    Mutant(
        # 코어가 카탈로그의 도구 이름(node)을 상수로 갖는다 — 이식성 규칙(명세 §4.5, TD23)
        name="m5t-core-names-a-catalog-tool",
        path="src/remote_ci_monitor/hostsample.py",
        old='PACKAGE_MANAGERS = ("brew", "apt-get", "dnf", "pacman")\n',
        new='PACKAGE_MANAGERS = ("brew", "apt-get", "dnf", "pacman", "node")\n',
        tests=("tests/test_toolchain_catalog.py::test_td23_core_code_names_no_catalog_tool",),
    ),
    Mutant(
        # setup 그물이 터지면 setup 이 아니라고 본다 — main() 이 경고만 남기고 그 명령을 허용한다
        # (PR #274 P3 LOW, fail-open)
        name="guard-net-crash-not-setup",
        path="tools/guard_production.py",
        old=(
            "    except Exception:  # noqa: BLE001 — 그물이 터지면 setup 이 어디에 쓸지 모른다\n"
            "        return True\n"
        ),
        new=(
            "    except Exception:  # noqa: BLE001 — 그물이 터지면 setup 이 어디에 쓸지 모른다\n"
            "        return False\n"
        ),
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_pr274_a_crash_inside_the_net_counts_as_reaching_setup",
            "tests/test_guard_production_setup.py::"
            "test_pr274_a_crash_inside_the_net_is_a_deny_from_the_hook",
        ),
    ),
    Mutant(
        # 실기 하네스의 포트 검사가 8787(운영) · 8788 을 받는다 — 시험 서버가 운영 포트에 뜬다
        # (M5t-a PR7, 명세 §7 · TR16)
        name="m5t-live-port-check-takes-8787",
        path="scripts/acceptance/m5t_live.sh",
        old='  [ "$1" -ge 8790 ] && [ "$1" -le 8899 ]\n',
        new='  [ "$1" -ge 8787 ] && [ "$1" -le 8899 ]\n',
        tests=(
            "tests/test_acceptance_m5t_live.py::"
            "test_tr16_port_check_refuses_production_and_out_of_range_ports",
        ),
    ),
    Mutant(
        # 실기 하네스가 plist 의 HOME 을 보지 않는다 — 진짜 홈으로 도는 시험 서비스를 bootstrap 한다
        # (M5t-a PR7, 명세 §7 · TR16)
        name="m5t-live-plist-home-unchecked",
        path="scripts/acceptance/m5t_live.sh",
        old='  { [ "$v" = "$th" ] && is_test_path "$v" "$base" "$home"; } || {\n',
        new="  true || {\n",
        tests=("tests/test_acceptance_m5t_live.py::test_tr16_plist_check_takes_test_values_only",),
    ),
    Mutant(
        # 실기 하네스가 HOME 을 시험 폴더로 바꾸지 않는다 — setup 이 진짜 홈의 LaunchAgents · 로그
        # 자리를 고른다 (PR #276 P3 MED 3, 명세 §7)
        name="m5t-live-home-not-isolated",
        path="scripts/acceptance/m5t_live.sh",
        old='  export HOME="$b/home"\n',
        new="  :\n",
        tests=(
            "tests/test_acceptance_m5t_live.py::"
            "test_tr16_isolate_env_drops_rcm_and_points_home_and_xdg_into_the_base",
        ),
    ),
    Mutant(
        # 실기 하네스가 셸의 RCM_* 를 지우지 않는다 — RCM_SERVER · RCM_TOKEN 이 운영 서버로 이끈다
        # (PR #276 P3 MED 3, 명세 §7)
        name="m5t-live-rcm-env-kept",
        path="scripts/acceptance/m5t_live.sh",
        old=r"""  for v in $(env | sed -n 's/^\(RCM_[A-Za-z0-9_]*\)=.*/\1/p'); """
        + 'do unset "$v"; done\n',
        new="  :\n",
        tests=(
            "tests/test_acceptance_m5t_live.py::"
            "test_tr16_isolate_env_drops_rcm_and_points_home_and_xdg_into_the_base",
        ),
    ),
    Mutant(
        # 실기 하네스가 bootout 직전에 라벨을 다시 보지 않는다 — 바뀐 LABEL 이면 운영 서비스를
        # 내린다 (PR #276 P3 MED 3, 명세 §7 · TR16)
        name="m5t-live-bootout-label-unchecked",
        path="scripts/acceptance/m5t_live.sh",
        old='  if is_test_label "$LABEL"; then\n',
        new="  if true; then\n",
        tests=(
            "tests/test_acceptance_m5t_live.py::"
            "test_tr16_bootout_checks_the_label_again_and_removes_only_a_test_file",
        ),
    ),
    Mutant(
        # 시험 설치의 setup 이 기본 자리의 worker.toml(운영 설치의 것)을 「이 머신에 이미 있다」고
        # 제 것처럼 말한다(온보딩 시험 OB1)
        name="ob1-setup-worker-toml-of-another-install-as-own",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    if worker.is_file() and core.place_key(real_path(worker.parent), "
            "fold_case=fold) != here:\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_onboarding_findings.py::"
            "test_ob1_a_worker_toml_outside_this_configs_folder_is_another_installs",
        ),
    ),
    Mutant(
        # doctor 가 찾은 서비스가 다른 설정으로 떠도 「the service starts rcm with …」 만 말한다 —
        # 시험 설치에서 그 서비스가 남의 것인지 알 수 없다(온보딩 시험 OB2)
        name="ob2-doctor-another-installs-service-unnamed",
        path="src/remote_ci_monitor/doctor.py",
        old='                f"no service starts rcm with --config {shown} — {label} "\n',
        new='                f"the service starts rcm with --config {shown} — {label} "\n',
        tests=(
            "tests/test_onboarding_findings.py::"
            "test_ob2_doctor_says_the_service_it_found_runs_another_config",
        ),
    ),
    Mutant(
        # setup 이 찍는 launchctl 줄이 셸 치환 `gui/$(id -u)` 로 돌아간다 — 사람이 붙여 넣는 줄에
        # 치환이 있고, 안전 훅이 그 줄을 막는다(온보딩 시험 OB3)
        name="ob3-setup-gui-domain-command-substitution",
        path="src/remote_ci_monitor/core/setup.py",
        old='    return f"gui/{os.getuid() if uid is None else uid}"\n',
        new='    return "gui/$(id -u)"\n',
        tests=(
            "tests/test_onboarding_findings.py::"
            "test_ob3_setup_prints_the_numeric_uid_not_a_command_substitution",
            "tests/test_onboarding_findings.py::test_ob3_core_commands_take_the_uid_they_are_given",
        ),
    ),
    Mutant(
        # 네이티브 Windows 를 알아보지 못한다 — `rcm version` 부터 `submissions` 의 `import fcntl`
        # 에서 traceback 으로 죽는다(WW1, 2026-11-26 격리 검사)
        name="ww1-native-windows-not-refused",
        path="src/remote_ci_monitor/cli.py",
        old='if sys.platform == "win32":\n    sys.stderr.write(\n',
        new='if sys.platform == "win32-never":\n    sys.stderr.write(\n',
        tests=(
            "tests/test_windows_wsl_hints.py::"
            "test_ww1_native_windows_says_one_line_and_exits_2_without_a_traceback",
        ),
    ),
    Mutant(
        # 서버를 못 찾았을 때 「같은 Wi-Fi?」 만 묻고 `--server` 로 주는 길을 말하지 않는다(WW2)
        name="ww2-none-found-without-the-address-hint",
        path="src/remote_ci_monitor/cli.py",
        old="    parts = [DISCOVER_NONE_HINT, DISCOVER_ADDRESS_HINT]\n",
        new="    parts = [DISCOVER_NONE_HINT]\n",
        tests=(
            "tests/test_windows_wsl_hints.py::"
            "test_ww2_discover_with_none_found_names_the_server_flag",
            "tests/test_windows_wsl_hints.py::"
            "test_ww2_a_worker_with_none_found_names_the_server_flag",
        ),
    ),
    Mutant(
        # WSL 안에서 못 찾아도 기본 NAT 망이 멀티캐스트를 넘기지 않는다는 말을 하지 않는다(WW3)
        name="ww3-wsl-hint-never-added",
        path="src/remote_ci_monitor/cli.py",
        old="    if _in_wsl():\n        parts.append(WSL_MULTICAST_HINT)\n",
        new="    if False:\n        parts.append(WSL_MULTICAST_HINT)\n",
        tests=(
            "tests/test_windows_wsl_hints.py::"
            "test_ww3_discover_inside_wsl_says_the_nat_network_drops_multicast",
            "tests/test_windows_wsl_hints.py::test_ww3_a_worker_inside_wsl_says_it_too",
        ),
    ),
    Mutant(
        # 다른 풀로 짝지은 워커를 켠다 — 다른 프로젝트의 잡(배포도)이 이 컴퓨터로 온다(WI5, PR #350)
        name="wi-service-ignores-the-pool",
        path="examples/windows/rcm-wsl-setup.sh",
        old='  [ "$(worker_pool)" = "$1" ] || fail ',
        new="  true || fail ",
        tests=(
            "tests/test_windows_wsl_install.py::"
            "test_wi5_another_pool_does_not_start_and_is_moved_aside_unread",
        ),
    ),
    Mutant(
        # 도는 워커의 설정을 치운다 — 이어지는 stop 이 도는 잡을 죽인다(WI5, PR #350)
        name="wi-aside-under-a-running-worker",
        path="examples/windows/rcm-wsl-setup.sh",
        old="""  if systemctl --user is-active --quiet $UNIT; then
    fail "a worker is running with those settings""",
        new="""  if false; then
    fail "a worker is running with those settings""",
        tests=(
            "tests/test_windows_wsl_install.py::"
            "test_wi5_another_pool_does_not_start_and_is_moved_aside_unread",
        ),
    ),
    Mutant(
        # doctor 가 `--config` 옆 `service/` 의 서비스 파일을 보지 않는다 — 시험 설치가 자기
        # 서비스 파일을 못 찾고 도는 설치의 서비스로 잰다(온보딩 시험 OB2 의 근본 원인)
        name="ob2-doctor-skips-this-configs-service-file",
        path="src/remote_ci_monitor/doctor.py",
        old="    if config_file is not None:\n        own = _own_service_file(\n",
        new="    if False:\n        own = _own_service_file(\n",
        tests=(
            "tests/test_onboarding_findings.py::"
            "test_ob2_doctor_measures_the_service_file_setup_put_next_to_this_config",
            "tests/test_onboarding_findings.py::"
            "test_ob2_doctor_prefers_the_installed_copy_of_this_configs_service_file",
        ),
    ),
    Mutant(
        # 같은 라벨의 설치본이 setup 사본을 이기지 않고 늘 setup 사본을 고른다 — 설치본 우선
        # (6-B-V2)이 깨져 손으로 고친 설치본 대신 설치하지 않은 사본으로 잰다
        name="ob2-doctor-staged-copy-beats-the-installed-copy",
        path="src/remote_ci_monitor/doctor.py",
        old="        out.append(there if there is not None and there.is_file() else p)\n",
        new="        out.append(p)\n",
        tests=(
            "tests/test_onboarding_findings.py::"
            "test_ob2_trial_config_measures_the_installed_copy_of_the_same_label",
            "tests/test_onboarding_findings.py::"
            "test_ob2_doctor_prefers_the_installed_copy_of_this_configs_service_file",
        ),
    ),
    Mutant(
        # 기본 설정 폴더의 `--config` 에서도 새 단계가 돈다 — 설치하지 않은 setup 사본이 표준
        # 라벨의 설치된 서비스를 이겨 예전 결과가 바뀐다(PR #277 검토 MED 1)
        name="ob2-doctor-new-stage-runs-for-the-default-config",
        path="src/remote_ci_monitor/doctor.py",
        old="    if _default_config_dir(config, home, config_dir):\n        return None\n",
        new="    if False:\n        return None\n",
        tests=(
            "tests/test_onboarding_findings.py::"
            "test_ob2_default_config_keeps_the_old_order_over_a_staged_only_file",
        ),
    ),
    Mutant(
        # 설정 옆 `service/` 에 이 역할의 파일이 여럿이어도 새 단계가 하나를 고른다 — 예전
        # 순서로 넘기지 않는다(PR #277 검토 MED 2)
        name="ob2-doctor-picks-one-of-several-next-to-the-config",
        path="src/remote_ci_monitor/doctor.py",
        old="    if skipped or len(found) != 1:\n        return None\n    return found[0]\n",
        new="    if skipped or not found:\n        return None\n    return found[0]\n",
        tests=(
            "tests/test_onboarding_findings.py::"
            "test_ob2_several_files_next_to_the_config_fall_back_to_the_old_order",
        ),
    ),
    Mutant(
        # `rcm init worker --service-file` 의 `next:` 줄이 셸 치환 `gui/$(id -u)` 로 돌아간다
        # (온보딩 시험 OB3 의 남은 한 곳)
        name="ob3-init-worker-gui-domain-command-substitution",
        path="src/remote_ci_monitor/cli.py",
        old='            f"launchctl bootstrap {gui_domain()} {target}"\n',
        new='            f"launchctl bootstrap gui/$(id -u) {target}"\n',
        tests=(
            "tests/test_onboarding_findings.py::"
            "test_ob3_init_worker_service_file_hint_prints_the_numeric_uid",
        ),
    ),
    Mutant(
        # 응답기가 루프백에 가입하지 않는다 — LAN 멀티캐스트를 못 받는 서버 프로세스가 같은
        # 호스트의 질의를 하나도 못 듣는다(qa-1 2026-11-26, `rcm discover` 가 운영 서버만 봄)
        name="md-responder-skips-the-loopback-join",
        path="src/remote_ci_monitor/mdns.py",
        old='        for iface in ("0.0.0.0", *local_ipv4s(), LOOPBACK_IF):\n',
        new='        for iface in ("0.0.0.0", *local_ipv4s()):\n',
        tests=(
            "tests/test_mdns_servers_on_one_host.py::"
            "test_md2_the_responder_socket_also_listens_on_the_loopback",
        ),
    ),
    Mutant(
        # 질의기가 루프백으로 다시 묻지 않는다 — 같은 호스트의 서버 셋 중 LAN 을 듣는 것만 보인다
        # (qa-1 2026-11-26)
        name="md-querier-skips-the-loopback-send",
        path="src/remote_ci_monitor/mdns.py",
        old="    if before == loopback:\n        return sent\n",
        new="    if True:\n        return sent\n",
        tests=(
            "tests/test_mdns_servers_on_one_host.py::test_md1_three_servers_on_one_host_are_all_found",
            "tests/test_mdns_servers_on_one_host.py::"
            "test_md7_each_round_asks_the_lan_then_the_loopback_and_restores_the_interface",
        ),
    ),
    Mutant(
        # 응답기가 루프백 가입도 센다 — 실제 인터페이스 가입이 모두 실패해도(오프라인 Mac) 광고가
        # 켜진 것으로 찍히고 /health 에 error 가 없다(qa-2 2026-11-26, PLAN 「fail-open 금지」)
        name="md-responder-counts-the-loopback-join",
        path="src/remote_ci_monitor/mdns.py",
        old="            joined += iface != LOOPBACK_IF\n",
        new="            joined += 1\n",
        tests=(
            "tests/test_mdns_servers_on_one_host.py::"
            "test_md8_only_the_loopback_joined_means_advertise_is_off",
        ),
    ),
    # ── M5t-b PR1 — 워커 세션 · 펜싱 · 끊김 유예 · 감독자 · 그룹 홀드(m5tb §7.4) ──
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="popen-check-only-with-requires",
        path="src/remote_ci_monitor/runner.py",
        old=(
            "        if observer.should_stop():  # mutcheck: popen-check-only-with-requires\n"
            "            return RunResult(rc=None, started=started, finis"
            "hed=started, lost=True, group_gone=True)\n"
            "        if observer.should_cancel():"
        ),
        new=(
            "        if spec.requires and observer.should_stop():\n"
            "            return RunResult(rc=None, started=started, finis"
            "hed=started, lost=True, group_gone=True)\n"
            "        if spec.requires and observer.should_cancel():"
        ),
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl41_a_flag_raised_while_preparing_starts_no_process_even_without_requires",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="m5tb-first-check-waits-a-second",
        path="src/remote_ci_monitor/runner.py",
        old="    check(now_fn())  # 첫 점검은 곧바로",
        new="    pass  # 첫 점검은 곧바로",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl41_a_flag_between_the_check_and_popen_is_caught_by_the_first_immediate_check",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="runner-grace-wall-clock",
        path="src/remote_ci_monitor/runner.py",
        old="        if term_mono and not result.kill_sent and mono_fn() - term_mono[0] >= grace:",
        new=(
            "        if term_mono and not result.kill_sent and (now - res"
            "ult.term_sent_at).total_seconds() >= grace:"
        ),
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl34_f_sigkill_follows_the_monotonic_clock_when_the_wall_clock_goes_back",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="m5tb-no-supervisor-wrap",
        path="src/remote_ci_monitor/runner.py",
        old="        argv = supervised_argv(spec) if spec.irreversible else list(spec.argv)",
        new="        argv = list(spec.argv)",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl43_the_supervisor_wraps_only_an_irreversible_job",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="reap-grace-from-leader-end",
        path="src/remote_ci_monitor/runner.py",
        old="    kill_at = term_mono[0] + grace  # mutcheck: reap-grace-from-leader-end",
        new="    kill_at = leader_end + grace",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl51_c_the_runner_reaps_from_its_first_sigterm_not_from_the_leader_end",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="m5tb-no-s7-reap",
        path="src/remote_ci_monitor/runner.py",
        old="        result.group_gone = _reap_group(proc, result, term_mono, grace, mono_fn)",
        new="        result.group_gone = True",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl43_d_a_killed_supervisor_is_reaped_by_the_runner",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="supervisor-no-parent-check",
        path="src/remote_ci_monitor/job_supervisor.py",
        old="        if os.getppid() != parent:  # mutcheck: supervisor-no-parent-check",
        new="        if False:",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl52_a_wrong_parent_starts_nothing_and_exits_125_with_the_marker",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="supervisor-ignores-parent-death",
        path="src/remote_ci_monitor/job_supervisor.py",
        old=(
            "        if parent_changed or os.getppid() == parent:  # mutc"
            "heck: supervisor-ignores-parent-death"
        ),
        new="        if True:",
        tests=(
            "tests/test_job_supervisor_m5tb.py::test_rl43_the_worker_dying_ends_the_command_group",
            "tests/test_e2e_worker_grace_m5tb.py::"
            "test_rl43_killing_the_worker_ends_the_irreversible_command_but_not_a_plain_one",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="supervisor-no-post-command-sweep",
        path="src/remote_ci_monitor/job_supervisor.py",
        old="    while _members_left(pgid):  # mutcheck: supervisor-no-post-command-sweep",
        new="    while False:",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl51_the_supervisor_sweeps_a_term_ignoring_child_after_the_command_ends",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="supervisor-popen-window-term-dropped",
        path="src/remote_ci_monitor/job_supervisor.py",
        old=(
            "    if term and term[0] < popen_done:  # mutcheck: superviso"
            "r-popen-window-term-dropped"
        ),
        new="    if False:",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl51_a_sigterm_in_the_popen_window_reaches_the_command",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="supervisor-failure-exit-one",
        path="src/remote_ci_monitor/job_supervisor.py",
        old="    return SUPERVISOR_NOT_STARTED_EXIT  # mutcheck: supervisor-failure-exit-one",
        new="    return 1",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl52_a_wrong_parent_starts_nothing_and_exits_125_with_the_marker",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="supervisor-not-isolated",
        path="src/remote_ci_monitor/runner.py",
        old='        "-I",  # mutcheck: supervisor-not-isolated\n',
        new="",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl52_fake_modules_on_pythonpath_and_in_the_workspace_are_not_read",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="adopt-foreign-session",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '            if _read_json(entry / "owner.json") != owner:  #'
            " mutcheck: adopt-foreign-session\n"
            "                continue"
        ),
        new="            if False:\n                continue",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl38_a_foreign_or_ownerless_folder_is_not_locked_judged_or_touched",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="orphan-kill-no-lstart",
        path="src/remote_ci_monitor/remote_worker.py",
        old="    if recorded != now:  # mutcheck: orphan-kill-no-lstart\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::test_rl15_a_reused_pid_is_left_alone_and_confirmed",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="ps-lstart-locale",
        path="src/remote_ci_monitor/remote_worker.py",
        old='    env = dict(os.environ, LC_ALL="C", TZ="UTC")  # mutcheck: ps-lstart-locale',
        new="    env = dict(os.environ)",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl15_ps_is_read_in_the_c_locale_and_utc_and_a_locale_answer_is_unknown",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="m5tb-no-previous-sessions",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                if self.previous_sessions or self.unverified_sessions:\n",
        new="                if False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl14_dead_sessions_go_to_previous_or_unverified_in_the_first_register",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="m5tb-leaderless-group-confirmed",
        path="src/remote_ci_monitor/remote_worker.py",
        old='        if _group_alive(pgid):\n            log(f"orphan #{job_dir.name}: leader gone',
        new='        if False:\n            log(f"orphan #{job_dir.name}: leader gone',
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl31_a_leaderless_group_is_unknown_and_left_alone",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="m5tb-recheck-never-sends",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        client = copy.copy(self.client)\n"
            "        try:\n"
            "            client.session_id = dead.session_id\n"
            "            client.finish("
        ),
        new=(
            "        client = copy.copy(self.client)\n"
            "        try:\n"
            "            client.session_id = dead.session_id\n"
            "            return verdict\n"
            "            client.finish("
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl31_the_recheck_confirms_and_sends_one_narrow_finish_as_the_dead_session",
        ),
    ),
    Mutant(
        # M5t-b PR1 (P2-2 사례)
        name="m5tb-sweep-deletes-locked",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '        fd = try_lock(entry / "lock")\n'
            "        if fd is None:\n"
            "            continue\n"
            "        try:\n"
            "            shutil.rmtree"
        ),
        new=(
            "        fd = os.open(os.devnull, os.O_RDONLY)\n"
            "        if fd is None:\n"
            "            continue\n"
            "        try:\n"
            "            shutil.rmtree"
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl38_the_sweep_deletes_only_old_and_lockable_folders",
        ),
    ),
    Mutant(
        # 세션 판정이 펜싱을 보지 않는다 — 이름만 맞으면 펜싱된 옛 프로세스의 요청도 받는다(RL10)
        name="session-fence-by-name",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        if row.fenced_at is not None:\n"
            '            raise _api_error(409, SESSION_FENCED, code="session_fenced")\n'
            "        self._hear(session_id)\n"
        ),
        new=(
            "        if False:\n"
            '            raise _api_error(409, SESSION_FENCED, code="session_fenced")\n'
            "        self._hear(session_id)\n"
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl10_a_second_process_fences_the_first_and_the_first_can_only_confirm",
            "tests/test_e2e_worker_grace_m5tb.py::"
            "test_rl10_a_second_process_fences_the_first_which_stops_its_job_and_exits_zero",
        ),
    ),
    Mutant(
        # 세션 판정에서 이름 대조를 지운다 — 남의 이름의 세션으로 보고할 수 있다(RL11 · RL44)
        name="session-name-unchecked",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        if row.worker_name != token.name:  # mutcheck: session-name-unchecked\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::test_rl11_unknown_foreign_and_malformed_sessions",
        ),
    ),
    Mutant(
        # 같은 세션의 재등록이 그 이름의 busy 잡을 닫는다(RL12)
        name="reregister-closes-own-jobs",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            row = self.store.register_worker(  # mutcheck: r"
            "eregister-closes-own-jobs\n"
        ),
        new=(
            # 그 이름의 busy 잡을 닫는다(옛 `mark_lost_for_worker` 는 지웠다)
            "            for _j in self.store.jobs_of_worker(token.name):\n"
            '                self.store.finish(_j.id, "lost", now=self.now_fn(), summary="x")\n'
            "            row = self.store.register_worker(\n"
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl12_reregistering_the_same_session_is_idempotent",
        ),
    ),
    Mutant(
        # register 가 버전 검사보다 먼저 세션을 연다 — 따라가기 전의 409 가 도는 잡을
        # 펜싱한다(RL13)
        name="register-session-before-version",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        # mutcheck: register-session-before-version\n"
            "        if version != self.version:\n"
        ),
        new=(
            "        if session is not None and version != self.version:\n"
            "            self.store.open_session(\n"
            "                token.name, session, previous=previous, unverified=unverified,\n"
            "                now=self.now_fn(), pool=pool, lanes=lanes, h"
            "ost_name=host_name, version=version,\n"
            "            )\n"
            "        if version != self.version:\n"
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl13_a_version_mismatch_answers_first_with_no_side_effect",
        ),
    ),
    Mutant(
        # 첫 등록이 세션 없는(레거시) busy 잡을 닫지 않는다(RL47)
        name="first-register-keeps-legacy",
        path="src/remote_ci_monitor/store.py",
        old=(
            '                f"SELECT id FROM jobs WHERE worker_name=? AN'
            'D worker_session_id IS NULL "\n'
        ),
        new=(
            '                f"SELECT id FROM jobs WHERE 0 AND worker_nam'
            'e=? AND worker_session_id IS NULL "\n'
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl47_the_first_session_closes_legacy_jobs_and_holds_irreversible_ones",
        ),
    ),
    Mutant(
        # heartbeat 응답에서 closed_jobs 를 뺀다 — 워커가 서버가 닫은 잡을 모른다(RL35 · RL8)
        name="closed-jobs-omitted",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            closed = self.store.closed_jobs_of(\n"
            "                session, known or []\n"
            "            )  # mutcheck: closed-jobs-omitted\n"
        ),
        new="            closed = []\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl35_heartbeat_reports_this_sessions_closed_jobs_with_had_cancel",
        ),
    ),
    Mutant(
        # 받아들인 seq 이하인 heartbeat 의 jobs 로도 「없음」을 판정한다(RL50)
        name="hb-stale-seq-judged",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                fresh = seq > accepted  # mutcheck: hb-stale-seq-judged\n",
        new="                fresh = True\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl50_stale_or_unsettled_heartbeats_do_not_close_a_running_job",
            "tests/test_hb_order_m5tb.py::"
            "test_rl50_a_held_heartbeat_that_lands_after_the_next_one_does_not_close_the_job",
        ),
    ),
    Mutant(
        # 「없음」 판정에서 claims_settled ≥ claim_seq 조건을 지운다(RL50 · RL9)
        name="t5-ignores-claims-settled",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                    and j.claim_seq <= settled  # mutcheck: "
            "t5-ignores-claims-settled\n"
        ),
        new="                    and True\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl50_stale_or_unsettled_heartbeats_do_not_close_a_running_job",
        ),
    ),
    Mutant(
        # T5 닫기가 표식 잡의 홀드를 만들지 않는다(RL9 · RL50)
        name="t5-confirms-irreversible",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                            # mutcheck: t5-confirms-irreversible\n"
            '                            hold_cause="worker_restarted_without_job",\n'
        ),
        new="                            hold_cause=None,\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl9_a_lost_claim_answer_closes_after_the_claim_settled_and_holds_if_irreversible",
        ),
    ),
    Mutant(
        # 취소 미확인 닫기가 현재 · 들리는 세션 조건 없이 그 이름의 모든 잡에 걸린다(RL33)
        name="cancel-unconfirmed-any-session",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                    jobs = self.store.jobs_of_session(current)\n",
        new=(
            "                    jobs = [j for j in self.store.busy_remote_jobs("
            ") if j.worker_name == row.name]\n"
        ),
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl33_a_fenced_sessions_cancelling_job_is_not_closed_as_unconfirmed",
        ),
    ),
    Mutant(
        # 유예 gap 을 단조 시계 대신 벽시계 last_seen_at 으로 잰다(RL27 · RL7)
        name="grace-wall-clock",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                if mono - self.heard_at(key) <= grace:  # mutcheck: grace-wall-clock\n"
            "                    continue\n"
            "                if budget <= 0:\n"
            "                    break\n"
            "                with self._session_lock(key):\n"
            "                    gap = self.mono_fn() - self.heard_at(key)  #"
            " type: ignore[attr-defined]\n"
        ),
        new=(
            "                seen = self.store.get_worker(job.worker_name).last_seen_at\n"
            "                if (now - seen).total_seconds() <= grace:\n"
            "                    continue\n"
            "                if budget <= 0:\n"
            "                    break\n"
            "                with self._session_lock(key):\n"
            "                    gap = (now - seen).total_seconds()\n"
        ),
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl27_a_wall_clock_jump_does_not_close_a_heard_job",
        ),
    ),
    Mutant(
        # 유예의 바닥(서버 기동 시각)을 지운다 — 재시작 직후 틱이 원격 잡을 한꺼번에 닫는다(RL7 ·
        # RL2)
        name="grace-no-start-floor",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        return floor if heard is None else max(heard, floor)\n",
        new="        return 0.0 if heard is None else heard\n",
        tests=(
            "tests/test_worker_lost.py::test_server_restart_keeps_remote_jobs_and_loses_local_ones",
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl4_the_grace_boundary_rechecks_heard_and_closes_exactly_once",
        ),
    ),
    Mutant(
        # 유예 판정이 잡에 얼린 값 대신 지금 설정값을 읽는다(RL30)
        name="grace-read-at-judgement",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            grace = job.disconnect_grace_seconds or default_grace\n",
        new="            grace = default_grace\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl30_the_janitor_closes_by_the_frozen_grace_not_the_current_one",
        ),
    ),
    Mutant(
        # 유예 만료 닫기가 orphan_unverified 대신 늘 worker_unreachable 이다(RL31 · RL29)
        name="orphan-unverified-code-dropped",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            '                        code = "orphan_unverified"  # mutche'
            "ck: orphan-unverified-code-dropped\n"
        ),
        new='                        code = "worker_unreachable"\n',
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl31_an_unverified_dead_session_closes_at_grace_as_orphan_unverified",
        ),
    ),
    Mutant(
        # 세션별 판정 잠금을 전역 잠금 하나로 — 한 세션의 닫기가 다른 세션의 heartbeat 을
        # 막는다(RL56)
        name="grace-close-global-lock",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            lock = self._session_locks.get(key)\n"
            "            if lock is None:\n"
            "                lock = self._session_locks[key] = threading.Lock()\n"
        ),
        new=(
            '            lock = self._session_locks.get("*")\n'
            "            if lock is None:\n"
            '                lock = self._session_locks["*"] = threading.Lock()\n'
        ),
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl56_a_tick_closes_at_most_twenty_and_other_sessions_are_not_blocked",
        ),
    ),
    Mutant(
        # group_gone 이 거짓이어도 홀드를 푼다(RL44)
        name="hold-released-without-group-gone",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            gone is True  # mutcheck: hold-released-without-group-gone\n",
        new="            True\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl44_a_late_finish_with_group_gone_releases_the_hold",
            # M5t-b PR2: `lost` 잡의 홀드는 late_result 트랜잭션이 풀어 위 시험은 이 줄에 닿지
            # 않는다 — `lost` 아닌 닫힘(cancel_unconfirmed)이 닿는다(rcm-ci 4343)
            "tests/test_worker_session_m5tb.py::"
            "test_rl44_a_b_late_finish_after_an_unconfirmed_cancel_releases_the_hold_only_with_group_gone",
        ),
    ),
    Mutant(
        # previous_sessions 의 이름 대조 없이 홀드를 푼다 — 남의 이름의 세션을 넘겨도 403 이
        # 아니다(RL44)
        name="hold-release-any-name",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        if any(n != token.name for n in names.values()):\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl44_previous_sessions_release_a_hold_and_a_foreign_name_cannot",
        ),
    ),
    Mutant(
        # 확인 없는 닫힘에 홀드를 만들지 않는다(RL42 · RL31 · RL2)
        name="hold-not-created",
        path="src/remote_ci_monitor/store.py",
        old=(
            "        if row is None or not self._is_irreversible_row(row)"
            ":  # mutcheck: hold-not-created\n"
        ),
        new="        if True:\n",
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl42_an_unconfirmed_close_holds_the_group_across_pools_restarts_and_gc",
        ),
    ),
    Mutant(
        # 오래된 잡 지우기가 열린 홀드의 잡도 지운다(RL42)
        name="hold-row-deleted-by-gc",
        path="src/remote_ci_monitor/store.py",
        old=(
            "                    # mutcheck: hold-row-deleted-by-gc\n"
            '                    "AND id NOT IN (SELECT job_id FROM irreversible_holds "\n'
            '                    "WHERE released_at IS NULL)",\n'
        ),
        new='                    "",\n',
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl42_an_unconfirmed_close_holds_the_group_across_pools_restarts_and_gc",
        ),
    ),
    Mutant(
        # 홀드의 그룹을 잡 행 대신 지금 프리셋 설정에서 읽는다(RL53)
        name="hold-group-from-current-preset",
        path="src/remote_ci_monitor/store.py",
        old=(
            '        group, scope = row["concurrency_group"], row["concur'
            'rency_scope"] or SCOPE_POOL\n'
        ),
        new=(
            "        group, scope = self.irreversible.get(\n"
            '            row["preset"], (row["concurrency_group"], row["c'
            'oncurrency_scope"] or SCOPE_POOL)\n'
            "        )\n"
        ),
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl53_hold_group_comes_from_the_job_row_not_the_current_config",
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl53_a_renamed_group_in_the_config_does_not_move_the_hold",
        ),
    ),
    Mutant(
        # 레거시 잡의 X 를 「프리셋 없음 → 0」으로 — 사라진 프리셋의 잡이 홀드 없이 닫힌다(RL53)
        name="legacy-hold-open-when-preset-gone",
        path="src/remote_ci_monitor/store.py",
        old=(
            '        return self.known_presets is not None and row["prese'
            't"] not in self.known_presets\n'
        ),
        new="        return False\n",
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl53_a_legacy_job_holds_when_its_preset_is_irreversible_or_gone",
        ),
    ),
    Mutant(
        # 그룹 NULL 인 표식 잡의 claim 이 유효 그룹을 적지도 배제에 쓰지도 않는다(RL48)
        name="irreversible-null-group-unbound",
        path="src/remote_ci_monitor/store.py",
        old="        irr = sorted(self.irreversible.items())\n",
        new="        irr = []\n",
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl48_a_queued_job_without_group_gets_the_synthetic_group_at_claim",
            "tests/test_irreversible_hold_m5tb.py::test_rl48_the_other_order_blocks_too",
        ),
    ),
    Mutant(
        # 그룹 없는 표식 프리셋에 합성 그룹을 만들지 않는다(RL48)
        name="synthetic-group-missing",
        path="src/remote_ci_monitor/config.py",
        old="    if irreversible and not group:  # mutcheck: synthetic-group-missing\n",
        new="    if False:\n",
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl48_config_fills_a_synthetic_global_group_for_an_irreversible_preset",
        ),
    ),
    Mutant(
        # 설정 검증의 하한을 1판의 「worker_timeout_seconds 보다 큼」으로(RL30 · RL34)
        name="grace-lower-bound-dropped",
        path="src/remote_ci_monitor/config.py",
        old=(
            "    return floor + DISCONNECT_GRACE_MARGIN_SECONDS  # mutche"
            "ck: grace-lower-bound-dropped\n"
        ),
        new="    return s.worker_timeout_seconds + 1\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl30_the_floor_is_l_plus_35_and_the_floor_itself_passes",
        ),
    ),
    Mutant(
        # 관찰자 should_cancel 에 closed_by_server 를 되돌린다 — 일반 lost 잡이 409 하나에
        # 죽는다(RL5)
        name="closed-by-server-cancels",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        return self.job_id in self.proc.cancel_requested or "
            "self.closed_stop.is_set()\n"
        ),
        new=(
            "        return (\n"
            "            self.job_id in self.proc.cancel_requested\n"
            "            or self.closed_stop.is_set()\n"
            "            or self.closed_by_server\n"
            "        )\n"
        ),
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl5_a_409_job_closed_on_a_log_chunk_kills_only_an_irreversible_job",
        ),
    ),
    Mutant(
        # 409 job_closed(state=lost)에 일반 잡도 죽인다(RL5)
        name="job-closed-kills-running",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if self.irreversible or had_cancel:\n"
            "                self.closed_stop.set()\n"
        ),
        new="            if True:\n                self.closed_stop.set()\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl5_a_409_job_closed_on_a_log_chunk_kills_only_an_irreversible_job",
            "tests/test_worker_selfstop_m5tb.py::test_rl35_closed_jobs_follow_the_w4_table",
        ),
    ),
    Mutant(
        # 워커가 had_cancel 을 무시하고 일반 lost 잡을 계속 돌린다(RL8 · RL35)
        name="lost-cancel-keeps-running",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if self.irreversible or had_cancel:\n"
            "                self.closed_stop.set()\n"
        ),
        new="            if self.irreversible:\n                self.closed_stop.set()\n",
        tests=("tests/test_worker_selfstop_m5tb.py::test_rl35_closed_jobs_follow_the_w4_table",),
    ),
    Mutant(
        # heartbeat 응답의 closed_jobs 를 워커가 무시한다 — 기록된 finish 를 다시 보낸다(RL35)
        name="closed-jobs-ignored",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '        self._apply_closed_jobs(out.get("closed_jobs"))  # m'
            "utcheck: closed-jobs-ignored\n"
        ),
        new="        pass\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl35_a_recorded_finish_drops_the_parked_report_and_is_not_sent_again",
        ),
    ),
    Mutant(
        # L 을 2판 공식 2H + 15 로(RL34 · RL30)
        name="lower-bound-one-timeout",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            t, 2 * h + 3 * HEARTBEAT_DEADLINE_SECONDS + 5\n"
            "        )  # mutcheck: lower-bound-one-timeout\n"
        ),
        new="            t, 2 * h + 15\n        )\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl34_the_connected_age_floor_is_the_third_edition_formula",
        ),
    ),
    Mutant(
        # m 에서 요청 시한 항과 여유를 뺀다(1판 공식)(RL34)
        name="self-stop-ignores-request-timeout",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        return grace_seconds - (HEARTBEAT_DEADLINE_SECONDS +"
            " grace_j + SELF_STOP_SLACK_SECONDS)\n"
        ),
        new="        return grace_seconds - grace_j\n",
        tests=("tests/test_worker_selfstop_m5tb.py::test_rl34_grace_j_and_the_threshold",),
    ),
    Mutant(
        # 워커 wgap 을 단조 시계만으로 — 잠에서 깨어난 맥이 멈추지 않는다(RL26)
        name="self-stop-monotonic-only",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        wgap = max(wall - ok[0], mono - ok[1])  # mutcheck: self-stop-monotonic-only\n"
        ),
        new="        wgap = mono - ok[1]\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl26_waking_from_sleep_stops_on_the_first_tick_by_the_wall_clock",
        ),
    ),
    Mutant(
        # 자기 멈춤이 표식 없는 잡에도 걸린다(RL5 · RL26)
        name="self-stop-all-jobs",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if not o.irreversible or o.self_stop.is_set():  "
            "# mutcheck: self-stop-all-jobs\n"
        ),
        new="            if o.self_stop.is_set():\n",
        tests=("tests/test_worker_selfstop_m5tb.py::test_rl26_a_plain_job_is_never_self_stopped",),
    ),
    Mutant(
        # 감시가 self_stop 대신 취소 깃발을 세운다 — 잡이 cancelled 로 보고된다(RL1 · RL41)
        name="self-stop-reports-cancelled",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                o.self_stop.set()  # mutcheck: self-stop-reports-cancelled\n",
        new="                o.closed_stop.set()\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl41_every_lost_path_reports_worker_self_stopped",
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl34_the_watchdog_stops_an_irreversible_job_exactly_at_g_minus_m",
        ),
    ),
    Mutant(
        # 감시 스레드를 없앤다 — 판정이 매달린 heartbeat 뒤에 묶인다(1판 꼴)(RL34 · RL1)
        name="self-stop-in-heartbeat-loop",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        while not self.stopping.wait(WATCHDOG_TICK_SECONDS):\n",
        new="        while False:\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl34_the_watchdog_judges_while_heartbeat_hangs",
        ),
    ),
    Mutant(
        # heartbeat 전체 기한을 지운다 — 소켓 시한만 남는다(RL34)
        name="heartbeat-no-deadline",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if not done.wait(HEARTBEAT_DEADLINE_SECONDS):  # mut"
            "check: heartbeat-no-deadline\n"
        ),
        new="        if not done.wait(None):\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl34_a_hanging_heartbeat_is_cut_at_its_deadline_and_a_late_2xx_moves_ok_at",
        ),
    ),
    Mutant(
        # 늦게 온 heartbeat 응답의 cancel 을 seq 와 상관없이 적용한다(RL50)
        name="stale-hb-response-applied",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if seq > self._hb_applied:  # mutcheck: stale-hb-response-applied\n",
        new="            if True:\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl50_a_late_heartbeat_answer_does_not_undo_a_newer_cancel",
        ),
    ),
    Mutant(
        # claim 번호를 닫은 뒤 다른 잠금 구간에서 running 을 넣는다(RL50, R20)
        name="claim-settled-before-running",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                with self._lock:  # mutcheck: claim-settled-before-running\n"
            "                    if isinstance(claimed, dict):\n"
        ),
        new=(
            "                with self._lock:\n"
            "                    self._open_claims.discard(claim_seq)\n"
            "                with self._lock:\n"
            "                    if isinstance(claimed, dict):\n"
        ),
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl50_the_claimed_job_is_running_in_the_lock_section_that_settles_its_claim",
        ),
    ),
    Mutant(
        # 홀드에 막힌 대기 잡의 사유가 blocked_by_group 이다(RL45)
        name="hold-reason-not-needs-action",
        path="src/remote_ci_monitor/core/queue.py",
        old="        elif held_by is not None:  # mutcheck: hold-reason-not-needs-action\n",
        new="        elif False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl45_a_job_waiting_on_a_held_group_needs_action_with_the_hold_as_blocker",
        ),
    ),
    Mutant(
        # 홀드 사건을 버스에 내지 않는다 — opt-in 규칙이 불리지 않는다(RL54)
        name="hold-notify-missing",
        path="src/remote_ci_monitor/server.py",
        old=(
            "        # mutcheck: hold-notify-missing\n"
            '        self.publish(KIND_IRREVERSIBLE_HOLD, {"job_id": int(job_id)})\n'
        ),
        new="        pass\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_the_server_publishes_the_hold_event_after_it_holds",
        ),
    ),
    Mutant(
        # 기동 스캔이 hold: 행을 잡 끝 알림 행으로 센다(RL54)
        name="hold-notify-blocks-job-scan",
        path="src/remote_ci_monitor/store.py",
        old=(
            "            \"WHERE notify_name NOT LIKE 'hold:%'\"  # mutchec"
            "k: hold-notify-blocks-job-scan\n"
        ),
        new='            ""\n',
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_hold_row_does_not_hide_the_job_from_the_job_end_scan",
        ),
    ),
    Mutant(
        # on 을 안 적은 규칙의 기본에 irreversible_hold 를 넣는다(4판 재료 꼴, 6차에서 버림)(RL54)
        name="hold-notify-default-on",
        path="src/remote_ci_monitor/config.py",
        old="        on = frozenset(NOTIFY_DEFAULT_STATES)  # mutcheck: hold-notify-default-on\n",
        new="        on = frozenset(NOTIFY_DEFAULT_STATES | {NOTIFY_ON_HOLD})\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_on_accepts_irreversible_hold_and_the_default_leaves_it_out",
        ),
    ),
    Mutant(
        # notify_env 가 그 잡의 열린 홀드를 보지 않는다 — 홀드를 만든 잡의 잡 끝 알림이
        # RCM_HOLD=0(RL54)
        name="job-end-hold-env-missing",
        path="src/remote_ci_monitor/core/notify.py",
        old="    held = hold is not None  # mutcheck: job-end-hold-env-missing\n",
        new="    held = False\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_the_job_end_notification_of_a_held_job_carries_the_hold",
        ),
    ),
    # ── M5t-b PR1 (P2-5: 계획↔시험 대조가 약하다고 한 행) ──
    Mutant(
        # 로그 배치를 러너의 펌프 스레드에서 보낸다 — 분단 중 전송 하나가 시한까지 매달려 펌프가
        # 멈춘다(로컬 log.txt · 취소 · 자기 멈춤 점검이 멈춤, RL5 에서 찾은 결함)
        name="log-sent-in-the-pump",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            self._send_later()\n",
        new="            self.flush()\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl5_a_hanging_log_post_does_not_stall_the_runner_pump",
        ),
    ),
    Mutant(
        # 유예 닫기가 잠금 안에서 heard 를 다시 보지 않는다 — 판정 뒤에 든 heartbeat 를 무시하고
        # 닫는다(RL56 · RL4)
        name="grace-close-no-recheck",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                    if gap <= grace:\n"
            "                        continue  # 판정 뒤에 들었다 — 닫지 않는다\n"
        ),
        new="                    if False:\n                        continue\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl56_a_heard_that_rises_between_the_judgement_and_the_lock_keeps_the_job_open",
        ),
    ),
    Mutant(
        # 유예 닫기가 세션 잠금 밖이다 — 같은 세션의 heartbeat 가 닫기와 줄을 서지 않는다(RL56)
        name="grace-close-outside-the-session-lock",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                with self._session_lock(key):\n"
            "                    gap = self.mono_fn() - self.heard_at(key)  #"
            " type: ignore[attr-defined]\n"
        ),
        new=(
            "                with threading.Lock():\n"
            "                    gap = self.mono_fn() - self.heard_at(key)  #"
            " type: ignore[attr-defined]\n"
        ),
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl56_the_same_sessions_heartbeat_waits_for_the_close_and_sees_it",
        ),
    ),
    Mutant(
        # 취소 미확인 닫기가 홀드를 걸지 않는다 — 들리는 워커가 확인하지 않은 표식 잡의 그룹이
        # 풀린다(RL8 · 결정 330)
        name="cancel-unconfirmed-no-hold",
        path="src/remote_ci_monitor/remote_workers.py",
        old='                    hold_cause="cancel_unconfirmed",\n',
        new="                    hold_cause=None,\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl8_a_live_session_that_never_confirms_an_irreversible_cancel_holds",
        ),
    ),
    Mutant(
        # 홀드 풀기가 사건 hold(released)를 남기지 않는다(RL44)
        name="hold-release-no-event",
        path="src/remote_ci_monitor/store.py",
        old=(
            '            {"action": "released", "release_kind": kind, '
            '"released_by": by, "reason": reason},\n'
            "            ts,\n"
            "        )\n"
            "        return True\n"
        ),
        new=(
            '            {"action": "released", "release_kind": kind, '
            '"released_by": by, "reason": reason},\n'
            "            ts,\n"
            "        ) if False else None\n"
            "        return True\n"
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl44_hold_release_events_are_one_for_a_b_c_and_zero_for_d",
        ),
    ),
    Mutant(
        # 조용했던 시간도 취소 미확인 창에 센다 — 분단 중 취소된 표식 잡을 돌아온 첫 heartbeat 가
        # 워커의 확인을 기다리지 않고 `cancel_unconfirmed` + 홀드로 닫는다(T4 · RL8 (a))
        name="t4-quiet-time-counted",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                if gap > missed:  # mutcheck: t4-quiet-time-counted\n",
        new="                if False:\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl8_a_irreversible_cancel_during_the_partition_is_confirmed_inside_the_new_window",
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl8_a_irreversible_cancel_unconfirmed_in_the_new_window_closes_and_holds",
        ),
    ),
    Mutant(
        # 펜싱된 프로세스가 0 이 아닌 코드로 끝난다 — 감독자가 되살려 새 세션을 되펜싱하는
        # 핑퐁이 된다(RL10 · 결정 258)
        name="fenced-exit-nonzero",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            return 0  # 펜싱 — 감독자가 되살리지 않는다(결정 258)\n",
        new="            return 1\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl10_a_fake_supervisor_does_not_bring_back_a_fenced_process",
        ),
    ),
    Mutant(
        # 유예를 잡의 세션이 아니라 그 이름의 현재 세션의 들음으로 잰다 — 펜싱된 A 가 확인을
        # 못 보내면 X 가 살아 있는 B 때문에 영영 닫히지 않는다(RL10)
        name="grace-heard-of-the-current-session",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            for job in self.store.busy_remote_jobs():\n"
            '                key = job.worker_session_id or f"legacy:{job.worker_name}"\n'
        ),
        new=(
            "            for job in self.store.busy_remote_jobs():\n"
            "                key = self.store.current_session(job.worker_name)"
            ' or f"legacy:{job.worker_name}"\n'
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl10_an_unconfirmed_fenced_process_keeps_the_job_until_its_last_heard_plus_g",
        ),
    ),
    Mutant(
        # `[server]` 가 바뀐 reload 를 거절하지 않는다 — 긴 수명 스레드는 옛 G 로 돌고 claim 은
        # 새 G 를 얼린다(RL30)
        name="reload-takes-a-changed-server-section",
        path="src/remote_ci_monitor/server.py",
        old="            if getattr(fresh, section) != getattr(self.config, section)\n",
        new="            if False\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl30_a_reload_that_changes_the_grace_is_refused_whole_and_keeps_the_old_values",
        ),
    ),
    Mutant(
        # 홀드 판정이 claim 때 얼린 `irreversible` 대신 지금 설정의 표를 본다 — reload 로 표식을
        # 뗀 프리셋의 도는 잡이 닫힐 때 그룹이 풀린다(RL30 · 결정 257)
        name="hold-reads-the-reloaded-preset",
        path="src/remote_ci_monitor/store.py",
        old=(
            '        if row["irreversible"] is not None:\n'
            '            return bool(row["irreversible"])\n'
        ),
        new='        if False:\n            return bool(row["irreversible"])\n',
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl30_irreversible_changed_by_a_reload_while_a_job_runs_reaches_only_the_next_claim",
        ),
    ),
    Mutant(
        # 워커 grace 가 커도 표식 잡의 grace_J 를 줄이지 않는다 — 문턱 `G − m` 이 L 아래로
        # 내려간다(RL30 · §4.3)
        name="irreversible-grace-not-lowered",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        grace = max(1, min(conf, cap))\n",
        new="        grace = conf\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl30_the_worker_grace_seconds_keeps_its_meaning_and_shrinks_only_for_an_irreversible_job",
        ),
    ),
    Mutant(
        # 신원을 모르는 죽은 세션을 워커 로그에 남기지 않는다 — 운영자가 왜 그룹이 G 까지
        # 잡혀 있는지 모른다(RL31)
        name="unverified-session-not-logged",
        path="src/remote_ci_monitor/remote_worker.py",
        old=("            if not dead.verified:\n                self.log(\n"),
        new=("            if not dead.verified:\n                (lambda m: None)(\n"),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl31_unknown_identity_warns_then_the_recheck_stops_the_same_group",
        ),
    ),
    Mutant(
        # 그룹 없는 표식 프리셋의 합성 그룹을 기동 로그에 남기지 않는다(RL48 · 결정 330)
        name="synthetic-group-not-logged",
        path="src/remote_ci_monitor/remote_workers.py",
        old=("                self._synthetic_said.add(p.name)\n                self.log(\n"),
        new=(
            "                self._synthetic_said.add(p.name)\n                (lambda m: None)(\n"
        ),
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl48_the_server_logs_one_startup_line_per_synthetic_group",
        ),
    ),
    Mutant(
        # 합성 그룹 줄을 reload 마다 다시 쓴다 — 프리셋마다 한 번이 아니다(RL48)
        name="synthetic-group-logged-every-reload",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                self._synthetic_said.add(p.name)\n",
        new="                pass\n",
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_rl48_the_server_logs_one_startup_line_per_synthetic_group",
        ),
    ),
    Mutant(
        # 감독자의 미시작(parent_gone · terminated)이 러너 플래그를 이긴다 — 멈춤 · 취소한 잡이
        # launch_failed 로 보인다(RL52 (a))
        name="supervisor-not-started-beats-the-flag",
        path="src/remote_ci_monitor/runner.py",
        old=(
            "    if result.lost or result.cancelled or result.timed_out:\n"
            "        return None\n"
            '    return RunnerError("launch_failed", error="SupervisorNotStarted", log=reason)\n'
        ),
        new='    return RunnerError("launch_failed", error="SupervisorNotStarted", log=reason)\n',
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl52_a_a_supervisor_that_sees_the_wrong_parent_logs_the_marker_and_the_flag_wins",
        ),
    ),
    Mutant(
        # 자기 멈춤 문턱이 `G − m` 이 아니라 G 다 — 1판의 「G 뒤에 죽음」, 서버가 먼저 닫을 수
        # 있다(RL34 (a)(b))
        name="self-stop-at-g",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        return grace_seconds - (HEARTBEAT_DEADLINE_SECONDS + grace_j + "
            "SELF_STOP_SLACK_SECONDS)\n"
        ),
        new="        return grace_seconds\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl34_a_b_the_group_is_gone_before_the_server_may_close",
        ),
    ),
    Mutant(
        # heartbeat 의 답을 받기 전에 `ok_at` 을 올린다 — 5xx 만 받는 워커가 자기 멈춤을
        # 하지 않는다(RL34 (d))
        name="ok-at-before-the-answer",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '                box["out"] = self.client.heartbeat('
            "jobs, host, seq=seq, claims_settled=settled)\n"
            "                self.mark_ok(*sent)\n"
        ),
        new=(
            "                self.mark_ok(*sent)\n"
            '                box["out"] = self.client.heartbeat('
            "jobs, host, seq=seq, claims_settled=settled)\n"
        ),
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl34_d_heartbeats_that_keep_getting_5xx_stop_the_job_at_g_minus_m",
        ),
    ),
    Mutant(
        # requires 프리셋의 준비 중 멈춤이 `group_gone` 을 싣지 않는다 — 프로세스를 띄운 적
        # 없는 표식 잡의 그룹이 홀드된다(RL41 (c))
        name="requires-early-stop-group-unknown",
        path="src/remote_ci_monitor/runner.py",
        old=(
            "                # mutcheck: requires-early-stop-group-unknown\n"
            "                return RunResult(rc=None, started=at, finished=at, lost=True, "
            "group_gone=True)\n"
        ),
        new="                return RunResult(rc=None, started=at, finished=at, lost=True)\n",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl41_c_a_preset_with_requires_and_a_flag_while_preparing_starts_no_process",
        ),
    ),
    Mutant(
        # requires 프리셋의 준비 중 취소가 `group_gone` 을 싣지 않는다 — 명령이 뜨지 않은 표식
        # 잡의 그룹이 홀드된다(RL41 (c) 취소 갈래). e2e 의 느린 스냅샷 시험도 잡는다(손으로 확인)
        name="requires-early-cancel-group-unknown",
        path="src/remote_ci_monitor/runner.py",
        old=(
            "                # mutcheck: requires-early-cancel-group-unknown\n"
            "                return RunResult(rc=None, started=at, finished=at, cancelled=True, "
            "group_gone=True)\n"
        ),
        new="                return RunResult(rc=None, started=at, finished=at, cancelled=True)\n",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl41_c_a_preset_with_requires_and_a_flag_while_preparing_starts_no_process",
        ),
    ),
    Mutant(
        # 이어받기 등록이 previous_sessions 의 표식 잡을 닫으며 홀드를 만든다 — 확인인데
        # 「없음」처럼 다룬다(RL9)
        name="restart-confirm-holds",
        path="src/remote_ci_monitor/store.py",
        old='                    closed.append(int(row["id"]))\n',
        new=(
            '                    closed.append(int(row["id"]))\n'
            '                    self._hold_tx(conn, int(row["id"]), '
            '"worker_restarted_without_job", ts)\n'
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl9_a_restarted_process_closes_its_dead_sessions_irreversible_job_without_a_hold",
        ),
    ),
    Mutant(
        # 표에 없는 세션을 그냥 통과시킨다 — log · phase · finish 가 not_registered 대신 403(RL11)
        name="unknown-session-passes",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        row = self.store.get_session(session_id)\n        if row is None:\n",
        new=(
            "        row = self.store.get_session(session_id)\n"
            "        if row is None:\n"
            "            return\n"
            "        if row is None:\n"
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl11_an_unknown_session_gets_not_registered_on_log_phase_and_finish",
        ),
    ),
    Mutant(
        # closed_jobs 가 heartbeat 목록과 상관없이 그 세션의 닫힌 잡을 모두 싣는다(RL35)
        name="closed-jobs-beyond-the-list",
        path="src/remote_ci_monitor/store.py",
        old=(
            '                f"SELECT id, state, cancel_requested_at FROM jobs WHERE id IN '
            '({marks}) "\n'
        ),
        new=(
            '                f"SELECT id, state, cancel_requested_at FROM jobs WHERE (1 OR id IN '
            '({marks})) "\n'
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl35_a_closed_job_missing_from_the_heartbeat_list_is_not_reported",
        ),
    ),
    Mutant(
        # 늦게 돌아온 heartbeat 응답의 paused 를 seq 와 상관없이 적용한다(RL50)
        name="stale-hb-paused-applied",
        path="src/remote_ci_monitor/remote_worker.py",
        old='                self.paused = bool(out.get("paused"))\n',
        new='            self.paused = bool(out.get("paused"))\n',
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl50_a_late_heartbeat_answer_does_not_undo_a_newer_paused",
        ),
    ),
    Mutant(
        # 감독자가 알린 권한 거부를 러너가 launch_permission_denied 로 읽지 않는다(RL52 b)
        name="supervisor-permission-denied-unmapped",
        path="src/remote_ci_monitor/runner.py",
        old='    if reason == "launch_permission_denied":\n',
        new="    if False:\n",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl52_b_a_non_executable_command_under_the_supervisor_has_the_same_code",
        ),
    ),
    # ── M5t-b P3 1라운드 HIGH — 관찰자의 기록 실패가 띄운 프로세스를 버린다 ──
    Mutant(
        # 러너가 `spawned` 의 예외를 올린다 — 펌프가 시작하지 않고 잡이 `running` 에 멈춘다
        name="runner-spawned-error-escapes",
        path="src/remote_ci_monitor/runner.py",
        old=(
            "            except Exception as e:  # noqa: BLE001  # mutcheck: "
            "runner-spawned-error-escapes\n"
        ),
        new=("            except Exception as e:  # noqa: BLE001\n                raise\n"),
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl43_an_observer_failing_right_after_popen_does_not_abandon_the_process",
        ),
    ),
    Mutant(
        # 관찰자가 `proc.json` 쓰기 실패를 로그 없이 올린다 — 무엇이 빠졌는지 아무 데도 안 남는다
        name="spawned-record-error-escapes",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        except OSError as e:  # mutcheck: spawned-record-error-escapes\n"
            '            self.proc.log(f"#{self.job_id} session folder: {type(e).__name__}")\n'
        ),
        new=(
            "        except OSError as e:  # mutcheck: spawned-record-error-escapes\n"
            "            raise\n"
        ),
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl31_c_a_proc_record_that_cannot_be_written_after_popen_keeps_the_job_watched",
        ),
    ),
    Mutant(
        # 「띄우는 중」 기록 없이 표식 잡을 띄운다 — 다음 프로세스가 도는 그룹을 CONFIRMED 로 읽는다
        name="spawning-record-missing-still-spawns",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if self.irreversible:  # mutcheck: spawning-record-missing-still-spawns\n",
        new="            if False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl31_c_an_irreversible_job_whose_spawning_record_fails_starts_nothing",
        ),
    ),
    Mutant(
        # 바깥 안전망이 예외를 그대로 올린다 — 레인 루프가 로그만 남기고 잡이 `running` 에 멈춘다
        name="run-claimed-error-leaves-job-running",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if observer.finish_sent:  # mutcheck: "
            "run-claimed-error-leaves-job-running\n"
        ),
        new="            if True:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl43_any_observer_error_after_popen_stops_the_job_and_reports_it",
        ),
    ),
    Mutant(
        # 펌프가 터졌을 때 그룹을 끝내지 않는다 — 명령이 감시 없이 계속 돈다
        name="runner-abandon-leaves-group",
        path="src/remote_ci_monitor/runner.py",
        old="    # mutcheck: runner-abandon-leaves-group\n    signal_group(proc, signal.SIGTERM)\n",
        new="    # mutcheck: runner-abandon-leaves-group\n    return False\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl43_any_observer_error_after_popen_stops_the_job_and_reports_it",
        ),
    ),
    # ── M5t-b P3 1라운드 MED — 긴 대기 claim 이 펜싱을 다시 보지 않는다 ──
    Mutant(
        # claim 트랜잭션이 세션의 펜싱을 보지 않는다 — 펜싱된 세션의 긴 대기가 새 잡을 집는다
        name="claim-ignores-fencing",
        path="src/remote_ci_monitor/store.py",
        old='if fenced is not None and fenced["fenced_at"] is not None:  # mutcheck: claim-fenced',
        new="if False:",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl10_a_long_poll_claim_fenced_while_it_waits_takes_no_job",
        ),
    ),
    # ── M5t-b P3 1라운드 MED — 알림 없는 홀드 두 길 ──
    Mutant(
        # 옛 워커가 잊은 표식 잡의 홀드를 알리지 않는다 — 로그 · 버스 사건 · 알림이 없다
        name="legacy-hold-silent",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            if closed and self.store.has_open_hold(job.id):  # mutcheck: "
            "legacy-hold-silent\n"
            "                self._hold_created(job.id)\n"
        ),
        new="            if False:\n                self._hold_created(job.id)\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_legacy_worker_forgetting_its_irreversible_job_announces_the_hold",
        ),
    ),
    Mutant(
        # 취소 미확인 닫기의 홀드를 알리지 않는다(heartbeat · janitor 두 길 모두)
        name="cancel-unconfirmed-hold-silent",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                    if self.store.has_open_hold(job.id):  # mutcheck: "
            "cancel-unconfirmed-hold-silent\n"
        ),
        new="                    if False:\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::test_rl54_a_cancel_unconfirmed_hold_is_announced_once",
        ),
    ),
    # ── M5t-b P3 1라운드 MED — group_gone: false 뒤 잡 폴더 삭제 ──
    Mutant(
        # 그룹 소멸을 확인하지 못한 표식 잡의 폴더를 지운다 — 다음 프로세스가 다시 판정할 수 없다
        name="unconfirmed-group-folder-dropped",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            self._group_unconfirmed.add(job_id)  # mutcheck: "
            "unconfirmed-group-folder-dropped"
        ),
        new="            pass",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl44_a_finish_without_group_gone_keeps_the_folder_for_the_next_process",
        ),
    ),
    # ── M5t-b P3 1라운드 LOW — release-hold 의 5xx ──
    Mutant(
        # 서버 오류(5xx)를 거절(2)로 읽는다 — 풀렸는지 모르는데 「고칠 것이 있다」고 말한다
        name="release-hold-5xx-is-usage",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "        return USAGE_EXIT if 0 < e.status < 500 else EXIT_UNKNOWN  # mutcheck: "
            "release-hold-5xx"
        ),
        new="        return USAGE_EXIT if e.status else EXIT_UNKNOWN",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl45_rcm_release_hold_reads_a_server_error_as_unknown",
            "tests/test_worker_session_m5tb.py::test_rl45_rcm_release_hold_exit_codes",
        ),
    ),
    # ── M5t-b P3 1라운드 LOW — 서버 재시작 뒤 취소 미확인 창 ──
    Mutant(
        # 기동 뒤 처음 들린 세션의 창을 새로 재지 않는다 — 돌아온 첫 heartbeat 가 곧바로 닫는다
        name="restart-not-quiet",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                if key not in self._heard:  # mutcheck: restart-not-quiet\n",
        new="                if False:\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl7_a_cancel_window_that_ran_out_while_the_server_was_down_starts_again",
        ),
    ),
    Mutant(
        # 기동 뒤 아직 안 들린 세션의 취소 중 잡을 janitor 의 첫 틱이 닫는다
        name="restart-unheard-cancel-closed",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            if unheard:  # mutcheck: restart-unheard-cancel-closed\n",
        new="            if False:\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl7_a_cancel_window_that_ran_out_while_the_server_was_down_starts_again",
        ),
    ),
    # ── M5t-b P3 1라운드 LOW — 못 읽은 홀드를 [] 로 ──
    Mutant(
        # `/api/status` 가 홀드를 못 읽고도 「열린 홀드 없음」([])이라고 말한다
        name="status-holds-unknown-as-empty",
        path="src/remote_ci_monitor/core/status.py",
        old="            None  # mutcheck: status-holds-unknown-as-empty\n",
        new="            []\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl45_status_says_null_not_empty_when_the_holds_cannot_be_read",
        ),
    ),
    # ── M5t-b P3 1라운드 LOW — 확인과 닫기 사이 janitor ──
    Mutant(
        # 확인과 store.finish 사이에 닫힌 잡에 job_closed 없는 409 를 주고 홀드를 풀지 않는다
        name="finish-race-not-job-closed",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                raise self._closed_answer(token, current, session, gone)  # mutcheck: "
            "race-closed\n"
        ),
        new='                raise _api_error(409, f"job #{job.id} is {st}", state=st)\n',
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl44_c_a_finish_racing_the_janitor_close_gets_job_closed_and_releases",
        ),
    ),
    # ── M5t-b P3 1라운드 LOW — 같은 새 세션의 동시 등록 ──
    Mutant(
        # 같은 새 세션 id 의 늦은 등록이 PK 충돌로 500 이 된다
        name="register-race-500",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            if self.store.get_session(session) is None:  # mutcheck: "
            "register-race-500\n"
        ),
        new="            if True:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl12_two_registers_of_one_new_session_racing_both_succeed",
        ),
    ),
    # ── M5t-b P3 1라운드 LOW — 워커의 단조 시계가 러너에 안 닿는다 ──
    Mutant(
        # 원격 워커가 run_job 에 제 단조 시계를 넘기지 않는다 — 러너는 제 시계를 쓴다
        name="runner-own-monotonic-clock",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                mono_fn=self.mono_fn,  # mutcheck: runner-own-monotonic-clock\n",
        new="",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl34_f_the_worker_hands_its_monotonic_clock_to_the_runner",
        ),
    ),
    # ── M5t-b P3 2라운드 LOW — 있는데 못 읽는 proc.json ──
    Mutant(
        # 깨진 proc.json(JSON 아님 · 객체 아님)을 「띄운 적 없음」으로 읽는다
        name="orphan-broken-proc-confirmed",
        path="src/remote_ci_monitor/remote_worker.py",
        old="    if not isinstance(proc, dict):  # mutcheck: orphan-broken-proc-confirmed\n",
        new="    if not isinstance(proc, dict):\n        return CONFIRMED\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl31_a_proc_record_that_exists_but_cannot_be_read_is_unknown",
        ),
    ),
    Mutant(
        # 읽을 수 없는 proc.json(OSError)을 「띄운 적 없음」으로 읽는다
        name="orphan-unreadable-proc-confirmed",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        return UNKNOWN  # mutcheck: orphan-unreadable-proc-confirmed\n",
        new="        return CONFIRMED\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl31_a_proc_record_that_exists_but_cannot_be_read_is_unknown",
        ),
    ),
    # ── M5t-b P3 2라운드 HIGH — 로컬 레인이 러너의 group_gone 을 읽지 않는다 ──
    Mutant(
        # 로컬 레인이 그룹이 사라졌다는 확인 없이 표식 잡을 닫고 그룹을 연다(§4.12 확인 표 4행)
        name="local-lane-group-unchecked",
        path="src/remote_ci_monitor/worker.py",
        old=(
            "        if irreversible and gone is not True:  # mutcheck: "
            "local-lane-group-unchecked\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_local_lane_irreversible_job_holds_unless_its_group_is_gone",
        ),
    ),
    # ── M5t-b P3 2라운드 LOW — 바깥 안전망 · Popen 의 OSError 아닌 실패 · spawned 로그 ──
    Mutant(
        # argv 의 NUL(ValueError)이 러너 밖으로 그대로 샌다 — 그룹을 모르는 채로 닫힌다
        name="popen-error-not-launch-failed",
        path="src/remote_ci_monitor/runner.py",
        old=(
            "        except Exception as e:  # noqa: BLE001  # mutcheck: "
            "popen-error-not-launch-failed\n"
        ),
        new="        except ZeroDivisionError as e:\n",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl43_a_popen_error_that_is_not_an_oserror_launches_nothing_and_says_so",
        ),
    ),
    Mutant(
        # 바깥 안전망이 러너가 이미 낸 결과를 버리고 늘 failed 를 보낸다
        name="safety-net-drops-the-result",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if result is not None:  # mutcheck: safety-net-drops-the-result\n",
        new="            if False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl43_a_worker_error_after_the_runner_returned_reports_that_result",
        ),
    ),
    Mutant(
        # 띄우기 전의 예외에도 바깥 안전망이 group_gone 을 싣지 않는다 — 서버가 홀드한다
        name="safety-net-unlaunched-group-unknown",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                group_gone=gone,  # mutcheck: safety-net-unlaunched-group-unknown\n",
        new='                group_gone=getattr(e, "group_gone", None),\n',
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl43_a_worker_error_before_anything_was_launched_says_the_group_is_gone",
        ),
    ),
    Mutant(
        # 러너가 `spawned` 의 예외를 아무 흔적 없이 삼킨다
        name="spawned-error-not-logged",
        path="src/remote_ci_monitor/runner.py",
        old='                _note(log, f"[rcm] observer: spawned: {type(e).__name__}")\n',
        new="                pass\n",
        tests=(
            "tests/test_job_supervisor_m5tb.py::"
            "test_rl43_a_swallowed_spawned_error_leaves_a_line_in_the_job_log",
        ),
    ),
    # ── M5t-b P3 2라운드 LOW — worker_timeout 보다 짧은 분단의 취소 창 ──
    Mutant(
        # 요청을 걸친 침묵이 worker_timeout 보다 짧으면 창을 새로 재지 않는다
        name="t4-short-quiet-counted",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            # mutcheck: t4-short-quiet-counted\n"
            "            spans = began is None or began <= cancel.requested_at\n"
        ),
        new="            spans = gap > self.config.server.worker_timeout_seconds\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl8_a_a_partition_shorter_than_worker_timeout_starts_the_cancel_window_again",
        ),
    ),
    Mutant(
        # 분단 중(요청 뒤로 못 들은 세션)의 취소 중 잡을 janitor 가 닫는다 — 워커는 취소를 모른다
        name="t4-unheard-since-cancel-closed",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        if last_heard <= cancel.requested_at:  # mutcheck: "
            "t4-unheard-since-cancel-closed\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl8_a_a_partition_shorter_than_worker_timeout_starts_the_cancel_window_again",
        ),
    ),
    # ── M5t-b P3 2라운드 LOW — 두 번째 경합 닫기 자리 · 상태 문서의 빈 절 ──
    Mutant(
        # 취소에 진 시작 전 실패의 재시도 직전에 janitor 가 닫으면 409 에 job_closed 가 없다
        name="race-closed-retry",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                    # 재시도 직전에 janitor 가 닫았다 — 위와 같은 답 · mutcheck: "
            "race-closed-retry\n"
            "                    raise self._closed_answer(token, current, session, gone)\n"
        ),
        new='                    raise _api_error(409, f"job #{job.id} is {st}", state=st)\n',
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl44_c_a_preflight_finish_racing_a_cancel_and_then_the_janitor_gets_job_closed",
        ),
    ),
    Mutant(
        # 큐 절이 실패해 null 인 풀에서 /api/status 가 500 이 된다
        name="status-null-queue-500",
        path="src/remote_ci_monitor/server.py",
        old='            for row in [*(pool.get("queue") or []), *(pool.get("recent") or [])]:\n',
        new='            for row in [*pool.get("queue"), *(pool.get("recent") or [])]:\n',
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_rl45_status_says_null_not_empty_when_the_holds_cannot_be_read",
        ),
    ),
    # ── M5t-b P3 3라운드 LOW — 로컬 레인의 바깥 처리기 · 닫기 경합 · 홀드 배선 ──
    Mutant(
        # 러너가 결과를 낸 뒤 레인이 터지면 그 결과와 group_gone 을 버리고 실패 · 홀드로 닫는다
        name="local-safety-net-drops-the-result",
        path="src/remote_ci_monitor/worker.py",
        old=(
            "                    if result is not None:  # mutcheck: "
            "local-safety-net-drops-the-result\n"
        ),
        new="                    if False:\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_local_lane_error_after_the_runner_returned_keeps_that_result",
        ),
    ),
    Mutant(
        # 바깥 처리기가 홀드 판단을 버린다 — 그룹이 남았을 수 있는 표식 잡이 그룹을 연다
        name="local-safety-net-hold-dropped",
        path="src/remote_ci_monitor/worker.py",
        old=(
            "                        hold_cause=cause,  # mutcheck: local-safety-net-hold-dropped\n"
        ),
        new="                        hold_cause=None,\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_local_lane_irreversible_job_holds_unless_its_group_is_gone",
        ),
    ),
    Mutant(
        # 띄운 뒤의 RunnerError 닫기가 취소에 지면 홀드 판단 없이 cancelled 로 닫는다
        name="local-fail-race-hold-dropped",
        path="src/remote_ci_monitor/worker.py",
        old=(
            "            # mutcheck: local-fail-race-hold-dropped\n"
            "            self._close_cancelled_before_start(job, hold_cause=hold_cause)\n"
        ),
        new="            self._close_cancelled_before_start(job, hold_cause=None)\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_local_lane_close_that_loses_to_a_cancel_keeps_the_hold_decision",
        ),
    ),
    Mutant(
        # 로컬 레인이 「띄우는 중」을 모른다 — 띄운 뒤의 예외도 「띄운 적 없음」(확인됨)으로 읽는다
        name="local-launch-not-marked",
        path="src/remote_ci_monitor/worker.py",
        old="        self.worker._launched = True  # mutcheck: local-launch-not-marked\n",
        new="        pass\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_local_lane_irreversible_job_holds_unless_its_group_is_gone",
        ),
    ),
    Mutant(
        # 서버가 로컬 레인에 홀드 알림을 넘기지 않는다 — 로컬 레인의 홀드가 알림 없이 남는다
        name="local-lanes-hold-unannounced",
        path="src/remote_ci_monitor/server.py",
        old="            on_hold=self._hold_created,\n",
        new="            on_hold=None,\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_the_server_hands_its_hold_announcer_to_the_local_lanes",
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_local_lane_irreversible_job_holds_unless_its_group_is_gone",
        ),
    ),
    Mutant(
        # 홀드 판단 자리에 상수 None — 정적 잠금이 이것을 판단으로 세면 판단을 건너뛴 닫기가 숨는다
        name="hold-decision-constant-none",
        path="src/remote_ci_monitor/worker.py",
        old=(
            '                job, "preset_missing", hold_cause=self._hold_cause(job, gone), '
            "preset=job.preset\n"
        ),
        new='                job, "preset_missing", hold_cause=None, preset=job.preset\n',
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_every_finish_outside_the_store_decides_the_hold",
        ),
    ),
    Mutant(
        # 「다시 들림」 기록을 열린 취소와 상관없이 지운다 — 창의 시작이 사라져 일찍 닫힌다
        name="resumed-pruned-past-request",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                floor = min(floor, job.cancel.requested_at)  # mutcheck: "
            "resumed-pruned-past-request\n"
        ),
        new="                floor = floor\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl8_a_many_short_silences_after_the_cancel_do_not_drop_where_its_window_began",
        ),
    ),
    Mutant(
        # janitor 한 틱이 끝까지 가야만 알린다 — 중간에 터지면 이미 커밋한 홀드의 알림이 빠진다
        name="janitor-announce-only-on-success",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        finally:\n"
            "            # 알림 · 발행 · 로그는 잠금을 놓은 뒤에(§4.2). 틱이 중간에 예외로 끊겨도"
        ),
        new=(
            "        except Exception:\n"
            "            raise\n"
            "        else:\n"
            "            # 알림 · 발행 · 로그는 잠금을 놓은 뒤에(§4.2). 틱이 중간에 예외로 끊겨도"
        ),
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_janitor_tick_that_breaks_after_a_commit_still_announces_that_hold",
        ),
    ),
    Mutant(
        # T5 닫기 한 무리가 끝까지 가야만 알린다 — 중간에 터지면 커밋한 홀드의 알림이 빠진다
        name="t5-announce-only-on-success",
        path="src/remote_ci_monitor/remote_workers.py",
        old=("        finally:\n            # 알림 · 발행은 잠금을 놓은 뒤에(§4.2). 중간에 터져도"),
        new=(
            "        except Exception:\n"
            "            raise\n"
            "        else:\n"
            "            # 알림 · 발행은 잠금을 놓은 뒤에(§4.2). 중간에 터져도"
        ),
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_heartbeat_that_breaks_after_a_commit_still_announces_that_hold",
        ),
    ),
    Mutant(
        # 홀드 알림 하나의 오류가 그 틱의 나머지 알림 · 발행 · 깨우기를 막는다
        name="hold-announce-error-escapes",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        except Exception as e:  # noqa: BLE001  # mutcheck: "
            "hold-announce-error-escapes\n"
        ),
        new="        except ZeroDivisionError as e:\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_failing_hold_announcement_does_not_stop_the_rest_of_the_tick",
        ),
    ),
    Mutant(
        # claim 이 커밋한 뒤 잡을 읽지 못하면 집힌 id 를 잃는다 — 잡이 running 으로 남는다
        name="claim-id-lost",
        path="src/remote_ci_monitor/store.py",
        old=(
            "            e.claimed_job_id = job_id  # type: ignore[attr-defined]  # mutcheck: "
            "claim-id-lost\n"
        ),
        new="            pass\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_local_claim_that_commits_and_then_cannot_read_the_job_closes_it_unheld",
        ),
    ),
    Mutant(
        # 레인이 예외에 실린 집힌 잡 id 를 보지 않는다 — 잡이 running 으로 남는다
        name="unread-claim-left-running",
        path="src/remote_ci_monitor/worker.py",
        old="                if claimed is not None:  # mutcheck: unread-claim-left-running\n",
        new="                if False:\n",
        tests=(
            "tests/test_hold_notify_m5tb.py::"
            "test_rl54_a_local_claim_that_commits_and_then_cannot_read_the_job_closes_it_unheld",
        ),
    ),
    # ── M5t-b P6 엣지 감사 GAP ──
    Mutant(
        # GAP1 등록하지 못한 시작이 제 폴더를 남긴다 — 재시작 루프가 죽은 세션을 쌓는다
        name="failed-start-keeps-its-folder",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            shutil.rmtree(own, ignore_errors=True)  # mutcheck: "
            "failed-start-keeps-its-folder\n"
        ),
        new="            pass\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap1_seventy_failed_starts_leave_no_folder_and_the_next_register_succeeds",
        ),
    ),
    Mutant(
        # GAP1 등록 목록에 상한이 없다 — 65개째부터 서버가 400 이고 워커는 종료 2 를 되풀이한다
        name="session-list-uncapped",
        path="src/remote_ci_monitor/remote_worker.py",
        old='"previous_sessions": self.previous_sessions[:SESSION_LIST_MAX],\n',
        new='"previous_sessions": list(self.previous_sessions),\n',
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap1_more_than_64_dead_sessions_go_oldest_first_and_the_rest_wait_on_disk",
        ),
    ),
    Mutant(
        # GAP1 등록이 받은 확인된 죽은 세션의 폴더를 남긴다 — 다음 시작마다 다시 싣는다
        name="reported-dead-folder-kept",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                shutil.rmtree(dead.path, ignore_errors=True)  # mutcheck: "
            "reported-dead-folder-kept\n"
        ),
        new="                pass\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap1_more_than_64_dead_sessions_go_oldest_first_and_the_rest_wait_on_disk",
        ),
    ),
    Mutant(
        # GAP2 펜싱된 세션의 성공 · 실패 finish 를 결과 그대로 보낸다 — 409 로 거절되고 잡은 G 뒤
        # worker_unreachable 로 닫혀 그룹이 홀드된다
        name="fenced-finish-keeps-its-outcome",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                fenced = self.fenced.is_set()  # mutcheck: "
            "fenced-finish-keeps-its-outcome\n"
        ),
        new="                fenced = False\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap2_a_fenced_sessions_natural_end_goes_as_the_narrow_confirm",
        ),
    ),
    Mutant(
        # GAP3 후보 길이 도는 잡의 저장된 그룹만 본다 — 표식 전에 claim 된 그룹 NULL 잡과 겹친다
        name="busy-group-raw",
        path="src/remote_ci_monitor/store.py",
        old='AND b.eg = c.eg AND ("  # mutcheck: busy-group-raw\n',
        new='AND b.concurrency_group = c.eg AND ("\n',
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_gap3_a_job_running_before_the_mark_blocks_the_synthetic_group",
        ),
    ),
    Mutant(
        # GAP3 옛 풀 길도 같다
        name="busy-group-raw-pool",
        path="src/remote_ci_monitor/store.py",
        old='AND b.eg = c.eg "  # mutcheck: busy-group-raw-pool\n',
        new='AND b.concurrency_group = c.eg "\n',
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_gap3_a_job_running_before_the_mark_blocks_the_synthetic_group",
        ),
    ),
    Mutant(
        # GAP4 표식 프리셋의 [retry] 를 받는다 — 재시도가 명령을 두 번 돌린다
        name="irreversible-retry-accepted",
        path="src/remote_ci_monitor/config.py",
        old="    if irreversible and retry is not None:  # mutcheck: irreversible-retry-accepted\n",
        new="    if False:\n",
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_gap4_an_irreversible_preset_cannot_have_retry",
        ),
    ),
    Mutant(
        # GAP5 열린 홀드가 있는 워커를 잊는다 — 세션 행이 지워져 돌아온 워커가 홀드를 못 푼다
        name="forget-held-worker",
        path="src/remote_ci_monitor/store.py",
        old='WHERE h.released_at IS NULL "  # mutcheck: forget-held-worker\n',
        new='WHERE 0 "\n',
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_gap5_a_worker_with_an_open_hold_is_not_forgotten",
        ),
    ),
    Mutant(
        # GAP6 산출물 PUT 이 바이트를 받은 뒤 세션을 다시 보지 않는다 — 펜싱된 세션의 묶음이 남는다
        name="artifact-stream-not-rechecked",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            self._owned_active(token, job_id, session)  # mutcheck: "
            "artifact-stream-not-rechecked\n"
        ),
        new="            pass\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap6_an_artifact_upload_fenced_while_it_streams_publishes_nothing",
        ),
    ),
    Mutant(
        # GAP7 세션 id 를 `match` 로 본다 — `<32 hex>\n` 이 지나간다
        name="session-re-tail",
        path="src/remote_ci_monitor/remote_workers.py",
        old="_SESSION_RE.fullmatch(raw):  # mutcheck: session-re-tail\n",
        new="_SESSION_RE.match(raw):\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap7_a_session_id_with_a_trailing_newline_is_400",
        ),
    ),
    Mutant(
        # GAP7 등록 목록의 세션 id 도 같다
        name="session-list-tail",
        path="src/remote_ci_monitor/remote_workers.py",
        old="_SESSION_RE.fullmatch(x):  # mutcheck: list-tail\n",
        new="_SESSION_RE.match(x):\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap7_a_session_id_with_a_trailing_newline_is_400",
        ),
    ),
    Mutant(
        # GAP8 워커가 죽었다고 넘긴 세션도 「대신한 살아 있던 프로세스」로 센다 — 재시작마다 거짓 줄
        name="replaced-counts-listed",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                if sid not in listed  # mutcheck: replaced-counts-listed\n",
        new="                if True\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap8_register_says_how_many_live_processes_it_replaced",
        ),
    ),
    Mutant(
        # GAP8 둘째 프로세스가 서비스 워커를 대신했다고 말하지 않는다
        name="replaced-service-silent",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                self.log(  # mutcheck: replaced-service-silent\n",
        new="                (lambda m: None)(  # 변이\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_gap8_the_worker_logs_one_line_when_it_replaced_a_live_process",
        ),
    ),
    Mutant(
        # P6-2 #1 표식 전에 반복 정책을 얼린 잡이 표식 뒤 claim 되면 75 에서 다시 돈다 — 명령 두 번.
        # 이 변이가 대신한 local-retried-race-hold-dropped 는 이 고침 뒤 동등 변이다(표식 잡은
        # `retried` 로 가지 않아 그 자리의 hold_cause 가 언제나 None)
        name="irreversible-job-retried",
        path="src/remote_ci_monitor/core/model.py",
        old="            and self.irreversible is not True  # mutcheck: irreversible-job-retried\n",
        new="",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_p62_1_a_remote_job_with_a_retry_frozen_before_the_mark_is_not_retried",
            "tests/test_hold_notify_m5tb.py::"
            "test_p62_1_a_local_job_with_a_retry_frozen_before_the_mark_is_not_retried",
        ),
    ),
    Mutant(
        # P6-2 #2 재시작한 서버가 아직 안 들린 세션을 「조용했다」(0)로 단정한다 — 모름이 아니다
        name="replaced-unknown-as-zero",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        if recent and len(heard) < len(others):"
            "  # mutcheck: replaced-unknown-as-zero\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_p62_2_fenced_sessions_is_null_while_a_restarted_server_cannot_know",
        ),
    ),
    Mutant(
        # P6-2 #2 서버가 모른다(null)고 답해도 워커가 아무 말도 하지 않는다
        name="replaced-unknown-silent",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                self.log(  # mutcheck: replaced-unknown-silent\n",
        new="                (lambda m: None)(  # 변이\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_p62_2_the_worker_says_it_cannot_tell_when_fenced_sessions_is_null",
        ),
    ),
    Mutant(
        # P6-2 #3 보내지 못한 finish 의 잡 폴더를 멈추는 중에 지운다 — 다음 프로세스의 확인이 없다
        name="unsent-finish-folder-dropped",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if gave_up:  # mutcheck: unsent-finish-folder-dropped\n",
        new="            if False:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_p62_3_a_narrow_confirm_that_cannot_be_sent_is_retried_and_keeps_the_job_folder",
            "tests/test_worker_session_m5tb.py::"
            "test_p63_1_an_unsent_finish_while_stopping_keeps_the_job_folder_and_parks_nothing",
        ),
    ),
    # P6-2 #3 의 narrow-confirm-without-keep 은 M5t-b PR2 에서 report() 가 사라져 지웠다.
    # 같은 규칙(펜싱 뒤 좁은 확인이 보내질 때까지 폴더 유지)은
    # unsent-finish-folder-dropped 가 잡는다
    Mutant(
        # P6-3 #2 반복하지 않는 표식 잡의 잡 문서가 얼린 반복 상한을 그대로 보인다
        name="irreversible-retry-limit-shown",
        path="src/remote_ci_monitor/core/status.py",
        old=(
            "            and job.irreversible is not True"
            "  # mutcheck: irreversible-retry-limit-shown\n"
        ),
        new="",
        tests=(
            "tests/test_irreversible_hold_m5tb.py::"
            "test_p63_2_a_job_claimed_as_irreversible_shows_no_retry_limit",
        ),
    ),
    # ── M5t-b PR3: 끊긴 워커 · 그룹 홀드의 사람용 화면(docs/m5tb-workplan.md §4.8) ─────────
    Mutant(
        # down 워커의 도는 잡에 오늘의 사유(running · stuck …)를 준다(RL28, §7.4)
        name="unreachable-reason-dropped",
        path="src/remote_ci_monitor/core/queue.py",
        old="    if unreachable:  # mutcheck: unreachable-reason-dropped\n",
        new="    if False:\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl28_a_running_job_on_a_down_worker_is_worker_unreachable_grace_without_an_eta",
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl28_unreachable_comes_before_cancelling_stuck_and_needs_action",
        ),
    ),
    Mutant(
        # `rcm wait` 가 홀드를 원문 코드(`irreversible_hold`)로 말한다(RL45)
        name="hold-wait-line-raw-code",
        path="src/remote_ci_monitor/cli.py",
        old="    held = held_group(action, blocked_by)\n",
        new="    held = None\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_rcm_wait_says_in_words_that_the_group_is_held",
            "tests/test_hold_display_m5tb.py::test_rl45_rcm_run_prints_the_hold_line_while_it_waits",
        ),
    ),
    Mutant(
        # `rcm check` 가 홀드 경고 줄을 내지 않는다(RL45)
        name="hold-check-row-missing",
        path="src/remote_ci_monitor/cli.py",
        old="            rows.extend(_hold_rows(health_body))\n",
        new="",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_rcm_check_warns_once_per_hold_and_keeps_its_exit_code",
        ),
    ),
    Mutant(
        # `rcm doctor` 가 다른 머신의 홀드까지 이 머신의 할 일로 보인다(RL45)
        name="doctor-holds-not-this-machine",
        path="src/remote_ci_monitor/doctor.py",
        old='            self.holds = [h for h in health.holds if h["worker"] == me.name]\n',
        new="            self.holds = list(health.holds)\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_doctor_json_has_the_key_and_lists_only_this_machines_holds",
        ),
    ),
    Mutant(
        # 불완전한 로그를 사람용 줄로 말하지 않는다(RL20)
        name="log-incomplete-line-dropped",
        path="src/remote_ci_monitor/core/render_text.py",
        old='    if job.get("log_complete") is not False:\n',
        new="    if True:\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl20_rcm_wait_says_the_log_is_incomplete_when_the_job_says_false",
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl20_rcm_logs_ends_with_a_line_on_stderr_when_the_log_is_incomplete",
        ),
    ),
    Mutant(
        # 끊긴 워커 띠가 M5t-b 전의 「결과를 잃는다」로 돌아간다(RL28, 유예 동안 잡은 이어 간다)
        name="unreachable-banner-old-sentence",
        path="src/remote_ci_monitor/web/i18n.js",
        old=(
            '" workers unreachable — their jobs go on if back within the grace period,'
            ' else end as lost";'
        ),
        new='" workers unreachable — the results of their running jobs are lost";',
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # 라틴 낱말 끝 「모음 + r」의 예외를 뺀다 — 「워커 mac2-worker과」가 돌아온다
        name="josa-vowel-r-exception-dropped",
        path="src/remote_ci_monitor/web/i18n.js",
        old='        if (low === "r" && latinWordEndsInVowelR(s, i)) return "none";',
        new="",
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # 끊긴 잡이 쥔 그룹의 끝을 아는 것처럼 센다 — 그 뒤 대기 잡이 ETA 를 지어낸다(RL28, P3 r1)
        name="group-hold-unknown-end-counted",
        path="src/remote_ci_monitor/core/queue.py",
        old=(
            "            if any(t is None for t in times):"
            "  # mutcheck: group-hold-unknown-end-counted\n"
        ),
        new="            if False:\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl28_a_job_waiting_behind_an_unreachable_job_in_its_group_has_no_eta",
        ),
    ),
    Mutant(
        # 끊긴 잡에 막힌 대기 잡의 `blocked_by.remaining_seconds` 가 숫자를 보인다(RL28, P3 r1)
        name="blocked-by-unknown-end-counted",
        path="src/remote_ci_monitor/core/queue.py",
        old=(
            "                    if holder.free_at is not None"
            "  # mutcheck: blocked-by-unknown-end-counted\n"
        ),
        new="                    if True\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl28_a_job_waiting_behind_an_unreachable_job_in_its_group_has_no_eta",
        ),
    ),
    Mutant(
        # `rcm check` 가 읽을 수 없는 홀드 항목을 조용히 빼고 짧은 목록을 보인다(RL45, P3 r1)
        name="hold-check-unreadable-dropped",
        path="src/remote_ci_monitor/cli.py",
        old="    if any(t is None for t in texts):  # mutcheck: hold-check-unreadable-dropped\n",
        new="    if False:\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_rcm_check_says_unknown_when_one_hold_cannot_be_read",
        ),
    ),
    Mutant(
        # 웹이 읽을 수 없는 홀드 항목을 조용히 빼고 짧은 목록을 보인다(RL45, P3 r1)
        name="holds-unreadable-entry-dropped",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    return ok.length === h.length ? ok : null;"
            "   // mutcheck: holds-unreadable-entry-dropped"
        ),
        new="    return ok;",
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # worker · coordinator-worker 의 doctor 텍스트가 모르는 홀드(null)를 「없음」처럼 침묵한다
        # (RL45, P3 r1)
        name="doctor-holds-unknown-silent",
        path="src/remote_ci_monitor/core/doctor.py",
        old=(
            '    if holds is None and doc.get("role") in HOLD_ROLES:'
            "  # mutcheck: doctor-holds-unknown-silent\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_doctor_text_says_the_holds_are_unknown_on_a_worker",
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_doctor_text_says_unknown_on_a_coordinator_worker",
        ),
    ),
    Mutant(
        # 한국어 홀드 문장이 그룹 이름 바로 뒤에 조사를 다시 붙인다 — 「irreversible:ship가」(P3 r1)
        name="hold-group-name-takes-particle",
        path="src/remote_ci_monitor/web/i18n.js",
        old='      return "그룹 " + a.group + " 막힘: 작업 #" + a.id',
        new='      return "그룹 " + withJosa(a.group, "이/가") + " 막혀 있음: 작업 #" + a.id',
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # `rcm wait` · `rcm run` 이 워커가 돌아온 것을 말하지 않는다 — 「연락이 끊김」이 마지막
        # 말로 남아 잡이 아직 끊긴 것으로 읽힌다(RL28, P3 r1)
        name="grace-back-line-dropped",
        path="src/remote_ci_monitor/cli.py",
        old='        return f"#{jid} {who} is back — {then}"\n',
        new="        return None\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::test_rl28_rcm_wait_says_when_the_worker_is_back",
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl28_rcm_run_prints_the_same_lines_while_it_waits",
        ),
    ),
    Mutant(
        # 끊김 줄을 한 번이 아니라 폴링마다 찍는다(RL28, P3 r1)
        name="grace-lost-line-every-poll",
        path="src/remote_ci_monitor/cli.py",
        old=(
            '                    return f"#{jid} " + unreachable_cancel_text()\n'
            "                return None\n"
            "            self.away = True\n"
        ),
        new=(
            '                    return f"#{jid} " + unreachable_cancel_text()\n'
            "            self.away = True\n"
        ),
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl28_rcm_wait_says_once_that_the_worker_is_unreachable_and_keeps_waiting",
        ),
    ),
    Mutant(
        # 늦게 온 결과를 사람용 줄로 말하지 않는다(RL29 · §4.6, P3 r1)
        name="late-result-line-dropped",
        path="src/remote_ci_monitor/core/render_text.py",
        old='    late = job.get("late_result")\n',
        new="    late = None\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl29_rcm_wait_shows_a_late_result_as_one_line_that_does_not_count",
        ),
    ),
    Mutant(
        # 웹이 서버가 못 읽은 홀드 목록(null)을 「홀드 없음」으로 읽는다(RL45, P3 r1)
        name="holds-null-read-as-none",
        path="src/remote_ci_monitor/web/app.js",
        old="    if (!Array.isArray(h)) return null;   // mutcheck: holds-null-read-as-none",
        new="    if (!Array.isArray(h)) return [];",
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # doctor 가 키 없는(옛 서버) · null 인 홀드 목록을 「없음」으로 읽는다(RL45, P3 r1)
        name="doctor-holds-missing-read-as-none",
        path="src/remote_ci_monitor/doctor.py",
        old="    if not isinstance(raw, list):\n        return None\n    out = []\n",
        new="    if not isinstance(raw, list):\n        return ()\n    out = []\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_doctor_json_has_the_key_and_lists_only_this_machines_holds",
        ),
    ),
    Mutant(
        # doctor 가 못 읽는 홀드 항목을 빼고 나머지만 보인다(RL45, P3 r1)
        name="doctor-hold-unreadable-entry-dropped",
        path="src/remote_ci_monitor/doctor.py",
        old=(
            "        if not isinstance(job_id, int) or isinstance(job_id, bool):\n"
            "            return None\n"
        ),
        new=(
            "        if not isinstance(job_id, int) or isinstance(job_id, bool):\n"
            "            continue\n"
        ),
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_doctor_json_is_null_when_one_hold_cannot_be_read",
        ),
    ),
    Mutant(
        # coordinator-worker 의 doctor 가 원격 워커의 홀드까지 이 머신의 할 일로 보인다(RL45, P3 r1)
        name="coordinator-worker-holds-not-local",
        path="src/remote_ci_monitor/doctor.py",
        old='                self.holds = [h for h in health.holds if h["worker"] is None]\n',
        new="                self.holds = list(health.holds)\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_rl45_coordinator_worker_sees_the_local_lane_holds",
        ),
    ),
    Mutant(
        # 끊긴 잡 뒤 그룹 대기 잡이 레인을 차지해 같은 레인의 다음 잡이 밀린다(RL28, P3 r2)
        name="group-waiter-takes-a-lane",
        path="src/remote_ci_monitor/core/queue.py",
        old="                    continue  # mutcheck: group-waiter-takes-a-lane\n",
        new="                    pass\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_rl28_a_waiter_behind_an_unreachable_job_leaves_its_lane_to_the_next_job",
        ),
    ),
    Mutant(
        # 「확인이 필요한 작업」 띠가 넷째 줄부터 잘라 버리고도 「그 밖에 없음」이라고 한다(P6-1 G1)
        name="stuck-band-overflow-all-clear",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    else if (more <= 0) tail.push(T(lang, "summary.nothing_else_stuck"));'
            "   // mutcheck: stuck-band-overflow-all-clear"
        ),
        new='    else tail.push(T(lang, "summary.nothing_else_stuck"));',
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # `rcm eta <preset>` 이 열린 홀드를 넘기지 않아 홀드된 그룹의 새 잡이 곧 시작할 것처럼
        # 유한한 wait · finish 를 받는다(P6-1 G2)
        name="eta-open-holds-dropped",
        path="src/remote_ci_monitor/server.py",
        old="            open_holds=snap.open_holds or [],  # mutcheck: eta-open-holds-dropped\n",
        new="",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_g2_rl45_eta_for_a_preset_in_a_held_group_has_no_wait_finish_or_ahead",
        ),
    ),
    Mutant(
        # 홀드된 그룹의 가상 잡에 오지 않을 순번(앞선 잡 수)을 센다(P6-1 G2)
        name="eta-held-ahead-counted",
        path="src/remote_ci_monitor/core/queue.py",
        old="        return row, None  # mutcheck: eta-held-ahead-counted\n",
        new="        pass\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_g2_rl45_eta_for_a_preset_in_a_held_group_has_no_wait_finish_or_ahead",
        ),
    ),
    Mutant(
        # `rcm eta` 이 끊김 · 끊긴 잡 뒤 대기 · 홀드에 「eta —」만 찍고 까닭을 말하지 않는다
        # (P6-1 G2 · G4)
        name="eta-unknown-reason-dropped",
        path="src/remote_ci_monitor/cli.py",
        old="        if said:  # mutcheck: eta-unknown-reason-dropped\n",
        new="        if False:\n",
        tests=(
            "tests/test_hold_display_m5tb.py::test_g2_g4_rl45_rcm_eta_preset_says_the_group_is_held",
            "tests/test_queue_unreachable_m5tb.py::"
            "test_g4_rl28_rcm_eta_job_says_lost_contact_for_a_job_in_the_grace",
            "tests/test_queue_unreachable_m5tb.py::"
            "test_g4_rl28_rcm_eta_job_says_why_a_waiter_behind_an_unreachable_job_has_no_eta",
        ),
    ),
    Mutant(
        # 홀드가 열려 있어도 빈 큐의 `rcm top` 이 「바로 시작한다」고 약속한다(P6-1 G3)
        name="top-held-empty-promises-start",
        path="src/remote_ci_monitor/core/render_text.py",
        old="        elif held != []:  # mutcheck: top-held-empty-promises-start\n",
        new="        elif False:\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_g3_rl45_rcm_top_does_not_promise_an_immediate_start_while_a_group_is_held",
        ),
    ),
    Mutant(
        # `rcm eta --job N` 이 홀드에 막힌 대기 잡에 오지 않을 순번(`N ahead`)을 보인다(P6-1 G4)
        name="eta-job-held-ahead-counted",
        path="src/remote_ci_monitor/cli.py",
        old="                ahead = None  # mutcheck: eta-job-held-ahead-counted\n",
        new="                pass\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_g4_rl45_rcm_eta_job_of_a_held_waiter_says_held_and_does_not_count_ahead",
        ),
    ),
    Mutant(
        # 끊긴 워커의 취소 중인 잡에 「돌아오면 이어진다」고 말한다 — 다시 붙은 워커는 멈춘다
        # (결정 322, P6-1 G5). `rcm top` 과 `rcm wait` 이 같은 함수를 쓴다
        name="grace-cancel-says-goes-on",
        path="src/remote_ci_monitor/core/render_text.py",
        old=(
            "    tail = _GRACE_CANCEL_TAIL if cancelling else _GRACE_TAIL"
            "  # mutcheck: grace-cancel-says-goes-on\n"
        ),
        new="    tail = _GRACE_TAIL\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_g5_rl28_rcm_top_does_not_promise_a_cancelling_job_goes_on",
            "tests/test_queue_unreachable_m5tb.py::"
            "test_g5_rl28_rcm_wait_on_a_cancelling_job_says_it_is_cancelled_when_the_worker_is_back",
        ),
    ),
    Mutant(
        # 웹이 끊긴 워커의 취소 중인 잡에 「이어서 진행」이라고 쓴다(결정 322, P6-1 G5)
        name="web-grace-cancel-says-goes-on",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            'row.state === "cancelling" ? "reason.unreachable_cancelling" : '
            '"reason.unreachable_grace"'
        ),
        new='"reason.unreachable_grace"',
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # 끊긴 잡의 마지막으로 들은 경과로 초과 · 멈춤을 판정해 「lost contact」 옆에 「overdue」가
        # 붙는다(P6-1 G6)
        name="unreachable-overdue-kept",
        path="src/remote_ci_monitor/core/queue.py",
        old=(
            "            est = replace(est, finish_at=None, overdue=False, stuck=False, "
            "stuck_code=None)\n"
        ),
        new="            est = replace(est, finish_at=None)\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_g6_rl28_an_unreachable_job_is_never_overdue_or_stuck",
        ),
    ),
    Mutant(
        # 웹이 끊긴 잡의 단계 · 경과 초를 스스로 세고 레인을 「도는 중」으로 칠한다(P6-1 G6)
        name="web-unreachable-row-ticks",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    return !(row && row.reason === "worker_unreachable_grace");'
            "   // mutcheck: web-unreachable-row-ticks"
        ),
        new="    return true;",
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # doctor 가 `worker` 키 없는 홀드를 로컬 레인(null)으로 읽는다(P6-1 G7)
        name="doctor-hold-missing-worker-read-as-local",
        path="src/remote_ci_monitor/doctor.py",
        old=(
            '    return "worker" in item and (  '
            "# mutcheck: doctor-hold-missing-worker-read-as-local\n"
        ),
        new="    return True or (\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_g7_rl45_a_hold_without_a_readable_worker_is_unknown_not_local",
        ),
    ),
    Mutant(
        # rcm check 가 `worker` 키 없는 홀드를 「서버의 로컬 레인」으로 읽는다(P6-1 G7)
        name="check-hold-missing-worker-read-as-local",
        path="src/remote_ci_monitor/core/render_text.py",
        old=(
            '    if "worker" not in hold or not (  '
            "# mutcheck: check-hold-missing-worker-read-as-local\n"
        ),
        new="    if False and (\n",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_g7_rl45_a_hold_without_a_readable_worker_is_unknown_not_local",
        ),
    ),
    Mutant(
        # 웹이 `worker` 키 없는 홀드를 로컬 레인 홀드로 그린다(P6-1 G7)
        name="web-hold-missing-worker-read-as-local",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '        && "worker" in x && (x.worker === null || typeof x.worker === "string");'
            "   // mutcheck: web-hold-missing-worker-read-as-local"
        ),
        new="        ;",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_g7_rl45_a_hold_without_a_readable_worker_is_unknown_not_local",
        ),
    ),
    Mutant(
        # 목록 밖 잡의 로그 서랍이 잡 문서의 `log_complete` 를 보지 않아 「로그 불완전」이 없다
        # (P6-1 G8)
        name="drawer-log-note-ignores-job-doc",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    return logCompleteNote(row || doc, lang);"
            "   // mutcheck: drawer-log-note-ignores-job-doc"
        ),
        new="    return logCompleteNote(row, lang);",
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # 그룹을 막은 잡의 `rcm wait` 이 lost 와 3 만 보이고 홀드와 푸는 명령을 말하지 않는다
        # (P6-1 G9)
        name="hold-owner-line-dropped",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "            hold_owner_line(job, job_id=job_id),"
            "  # mutcheck: hold-owner-line-dropped\n"
        ),
        new="",
        tests=(
            "tests/test_hold_display_m5tb.py::"
            "test_g9_rl45_rcm_wait_on_the_job_that_holds_its_group_says_so",
        ),
    ),
    Mutant(
        # 한국어 홀드 줄이 명령에 조사를 붙인다 — `rcm release-hold 812를` 은 복사하면 종료 2
        # (P6-1 G11)
        name="ko-hold-command-with-particle",
        path="src/remote_ci_monitor/web/i18n.js",
        old='"에 남은 프로세스가 있는지 확인한 뒤 푸는 명령: rcm release-hold " +\n        a.id;',
        new=(
            '"에 남은 프로세스가 있는지 확인한 뒤 rcm release-hold " +\n'
            '        withJosa(String(a.id), "을/를") + " 실행하세요.";'
        ),
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # 끊긴 잡의 마지막으로 들은 출력 시각으로 「조용함」을 판정한다 — 웹 막대가 「조용함」이
        # 된다(P6-2 G6)
        name="unreachable-quiet-kept",
        path="src/remote_ci_monitor/core/queue.py",
        old="            est = replace(est, quiet=False)  # mutcheck: unreachable-quiet-kept\n",
        new="",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_p6_2_g6_rl28_an_unreachable_job_is_never_quiet",
        ),
    ),
    Mutant(
        # 끊긴 잡의 전체 진행 막대가 마지막으로 들은 경과로 「예상 초과」를 다시 계산한다(P6-2 G6)
        name="web-unreachable-bar-over",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    if (expected == null || elapsed == null || !heard) {"
            "   // mutcheck: web-unreachable-bar-over"
        ),
        new="    if (expected == null || elapsed == null) {",
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # 잡 문서가 첫 로그 답보다 늦게 오면 끝난 잡의 서랍에 「로그 불완전」이 끝내 나오지 않는다
        # (P6-2 G8)
        name="drawer-late-doc-not-redrawn",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "      if (drawerTakeDoc(state.drawer, id, job)) renderDrawerSub();"
            "   // mutcheck: drawer-late-doc-not-redrawn"
        ),
        new="      drawerTakeDoc(state.drawer, id, job);",
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # 그룹이 홀드돼 있어도 웹 빈 대기열이 「rcm run <preset> 하면 바로 시작」을 약속한다(P6-2)
        name="web-held-empty-promises-start",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    if (holds.length) return "queue.empty_held";'
            "   // mutcheck: web-held-empty-promises-start"
        ),
        new="",
        tests=("tests/web/unreachable_m5tb.test.js",),
        runner="node",
    ),
    Mutant(
        # `rcm eta` 의 가상 잡이 프리셋의 그룹 범위를 잃고 기본 `pool` 로 읽힌다 — `host` 범위
        # 그룹의 새 잡이 다른 호스트의 빈 레인을 두고도 쥔 잡을 기다린다고 말한다(P6-2)
        name="eta-ghost-scope-dropped",
        path="src/remote_ci_monitor/core/queue.py",
        old=(
            "        concurrency_scope=preset.concurrency_scope,"
            "  # mutcheck: eta-ghost-scope-dropped\n"
        ),
        new="",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_p6_2_rl45_eta_for_new_carries_the_presets_group_scope",
        ),
    ),
    Mutant(
        # 행의 사유 문장이 state 를 보지 않아 `rcm eta --job` · `rcm top` 이 취소 중인 끊긴 잡에
        # 「이어진다」고 쓴다(결정 322, P6-2)
        name="row-grace-cancel-ignores-state",
        path="src/remote_ci_monitor/core/render_text.py",
        old=(
            '        cancelling = row.get("state") == CANCELLING'
            "  # mutcheck: row-grace-cancel-ignores-state\n"
        ),
        new="        cancelling = False\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_p6_2_rl28_rcm_eta_job_of_a_cancelling_job_in_the_grace_says_it_is_cancelled",
        ),
    ),
    Mutant(
        # 「잡이 이어진다」를 찍은 뒤 끊긴 동안 온 취소를 `rcm wait` 이 워커가 돌아올 때까지
        # 말하지 않는다(P6-2)
        name="grace-late-cancel-silent",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "                if cancelling and not self.said_cancel:"
            "  # mutcheck: grace-late-cancel-silent\n"
        ),
        new="                if False:\n",
        tests=(
            "tests/test_queue_unreachable_m5tb.py::"
            "test_p6_2_rl28_rcm_wait_says_once_more_when_a_cancel_comes_during_the_grace",
        ),
    ),
    # ── M5t-b PR2 로그 오프셋 · 디스크 큐 · 늦은 결과(docs/m5tb-workplan.md §7.4) ──
    Mutant(
        # 서버가 오프셋을 보지 않고 덧붙인다 — 재전송이 겹치고 빈틈이 숨는다(RL16 · RL6)
        name="log-offset-ignored",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        if offset > committed:  # step 5 · mutcheck: log-offset-ignored\n"
            "            raise _api_error(\n"
            "                409,\n"
            '                f"log gap: the server has {committed} bytes of job #{job.id}",\n'
            '                code="log_gap",\n'
            "                expected_offset=committed,\n"
            "            )\n"
            "        rest = data[committed - offset :]\n"
        ),
        new="        rest = data\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl16_a_resent_chunk_is_ignored_and_the_file_stays_byte_equal",
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl16_b_offset_ahead_of_the_server_is_409_log_gap_with_expected_offset",
        ),
    ),
    Mutant(
        # 로그 라우트에서 잡별 잠금을 뺀다 — 같은 오프셋의 두 요청이 서로의 파일을 되자른다(RL36 b)
        name="log-write-unlocked",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        with self._job_log_lock(job.id):  # step 3 · mutcheck: log-write-unlocked\n",
        new="        with threading.Lock():\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl36_b_two_requests_at_the_same_offset_queue_and_the_second_writes_nothing",
        ),
    ),
    Mutant(
        # 커밋된 길이 자리에 쓰고 자르는 대신 덧붙인다(1판 꼴) — 미커밋 꼬리가 남는다(RL36 · RL37)
        name="log-append-not-positioned",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "    fh.seek(pos)  # mutcheck: log-append-not-positioned\n"
            "    fh.write(data)\n"
            "    fh.truncate(pos + len(data))\n"
        ),
        new="    fh.seek(0, 2)\n    fh.write(data)\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl36_an_uncommitted_tail_left_in_the_file_is_overwritten_not_kept",
        ),
    ),
    Mutant(
        # 로그 커밋 UPDATE 에서 「세션이 아직 현재」를 지운다 — 펜스 뒤에 커밋된다(RL36 e · R17)
        name="log-commit-ignores-fence",
        path="src/remote_ci_monitor/store.py",
        old=(
            "                # mutcheck: log-commit-ignores-fence\n"
            '                "AND EXISTS (SELECT 1 FROM worker_sessions WHERE id=? '
            'AND fenced_at IS NULL)",\n'
        ),
        new='                "AND ?=?",\n',
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl36_e_fence_between_write_and_commit_is_409_session_fenced",
        ),
    ),
    Mutant(
        # 기동 정리가 끝난 잡의 파일 길이를 보지 않는다 — 잘린 로그가 완전하다고 남는다(RL37 c)
        name="finished-log-not-checked",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            '            if not busy and row["log_complete"] != 1:'
            "  # mutcheck: finished-log-not-checked\n"
        ),
        new="            if not busy:\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl37_c_start_checks_finished_remote_jobs_and_leaves_missing_files",
        ),
    ),
    Mutant(
        # 로그 읽기가 `log_file_bytes` 를 보지 않는다 — 커밋 전 바이트가 보인다(RL55)
        name="log-read-past-committed",
        path="src/remote_ci_monitor/server.py",
        old="        if committed is not None:  # mutcheck: log-read-past-committed\n",
        new="        if False:\n",
        tests=(
            "tests/test_log_read_cap_m5tb.py::"
            "test_rl55_log_route_stops_at_the_committed_length_until_the_commit",
            "tests/test_log_read_cap_m5tb.py::test_rl55_a_failed_commit_never_shows_its_bytes",
        ),
    ),
    Mutant(
        # 늦은 finish 가 `lost` 를 결과로 바꾼다(RL21 · RL4)
        name="late-result-changes-state",
        path="src/remote_ci_monitor/store.py",
        old=(
            "                # mutcheck: late-result-changes-state\n"
            '                conn.execute("UPDATE jobs SET log_complete=? WHERE id=?", '
            "(complete, job_id))\n"
        ),
        new=(
            "                conn.execute(\n"
            "                    \"UPDATE jobs SET log_complete=?, state='succeeded' \"\n"
            '                    "WHERE id=?",\n'
            "                    (complete, job_id),\n"
            "                )\n"
        ),
        tests=("tests/test_worker_outbox_m5tb.py::test_rl4_late_finish_never_flips_lost",),
    ),
    Mutant(
        # 펜싱된 세션의 늦은 finish 를 `late_result` 로 남긴다(RL11 · 2차 Q-B)
        name="fenced-late-result-recorded",
        path="src/remote_ci_monitor/store.py",
        old=(
            '                or srow["fenced_at"] is not None'
            "  # mutcheck: fenced-late-result-recorded\n"
        ),
        new="                or False\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl11_the_store_refuses_a_late_result_from_a_fenced_session",
        ),
    ),
    Mutant(
        # `late_result` 의 「아직 없으면」 확인을 지운다 — 같은 잡에 두 건(RL21 · R4)
        name="late-result-twice",
        path="src/remote_ci_monitor/store.py",
        old="            if seen is None:  # mutcheck: late-result-twice\n",
        new="            if True:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl21_b_late_finish_after_lost_is_recorded_once_and_changes_nothing",
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl21_c_two_concurrent_late_finishes_record_exactly_one",
        ),
    ),
    Mutant(
        # 워커 `finished_at` 자르기(결정 277)를 지운다 — `job_seconds` 가 음수가 된다(RL27 b)
        name="finished-at-unclamped",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "    if at > received:  # mutcheck: finished-at-unclamped\n"
            "        return received\n"
            "    if started is not None and at < started:\n"
            "        return started\n"
        ),
        new="",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl27_b_worker_finished_at_is_clamped_into_started_and_received",
        ),
    ),
    Mutant(
        # 묶음 행 · 파일이 없어도 처분 `ready` 를 받는다(RL22 d · e · F63)
        name="artifact-ready-without-bundle",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "            if not stored or not on_disk:  # mutcheck: artifact-ready-without-bundle\n"
        ),
        new="            if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl22_d_ready_without_an_upload_is_upload_failed",
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl22_e_ready_with_the_row_but_no_file_is_upload_failed",
        ),
    ),
    Mutant(
        # 24시간 뒤에도 못 보낸 finish 를 버리지 않는다 — 보내는 스레드와 레인이 끝없이 묶인다(RL19)
        name="finish-kept-past-24h",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '                if step == "finish" and self._window_over():'
            "  # mutcheck: finish-kept-past-24h\n"
        ),
        new="                if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl19_b_a_finish_not_sent_in_24h_is_dropped_with_one_line",
        ),
    ),
    Mutant(
        # 로그 조각을 줄 끝에서 자르지 않는다 — 한 줄(비밀 값)이 두 요청에 걸친다(RL17 c · RL18)
        name="log-chunk-splits-a-line",
        path="src/remote_ci_monitor/remote_worker.py",
        old='        cut = data.rfind(b"\\n")\n',
        new="        cut = -1\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::test_rl17_c_chunks_end_at_a_line_end",
            # 긴 줄 갈래(P3 1라운드)가 생긴 뒤 위 시험은 이 변이에도 줄 끝에서 끝난다 — 줄 여럿을
            # 한 조각으로 보내는지를 이 시험이 본다(rcm-ci 4343)
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl17_c_f_a_running_job_sends_every_whole_line_up_to_the_last_line_end",
        ),
    ),
    Mutant(
        # `acked` 를 서버가 준 오프셋이 아니라 보낸 길이로 올린다 — 이어 보내기가 어긋난다(RL16 d)
        name="log-acked-own-count",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                    ob.acked = min(max(got, 0), ob.written)"
            "  # 2xx 의 `offset` 으로만 오른다\n"
        ),
        new="                    ob.acked += len(chunk)\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl16_d_a_restarted_worker_asks_the_offset_and_sends_only_the_rest",
        ),
    ),
    Mutant(
        # 다시 시작한 프로세스가 빈 본문 오프셋 질의 없이 디스크의 `acked` 부터 보낸다(RL16 d · 329)
        name="log-offset-query-skipped",
        path="src/remote_ci_monitor/remote_worker.py",
        old='            return "query" if self.query_first else "log"\n',
        new='            return "log"\n',
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl16_d_a_restarted_worker_asks_the_offset_and_sends_only_the_rest",
        ),
    ),
    Mutant(
        # 409 log_gap 의 expected_offset 을 따르지 않는다 — 같은 앞선 조각을 끝없이 보낸다(RL16 b)
        name="log-gap-not-followed",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                self.ob.acked = max(0, min(expected, self.ob.written))\n",
        new="                pass\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl16_b_a_log_gap_makes_the_worker_resend_from_the_expected_offset",
        ),
    ),
    Mutant(
        # 연결 실패에도 300초 뒤 finish 를 앞당긴다 — 서버에 닿지 않아 로그만 잃는다(RL40 · 324)
        name="finish-first-on-connection-failure",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        return age >= FINISH_HOLD_SECONDS and self.last_5xx"
            "  # mutcheck: finish-waits-forever\n"
        ),
        new="        return age >= FINISH_HOLD_SECONDS\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl40_connection_failures_keep_the_order_and_send_the_log_first",
        ),
    ),
    Mutant(
        # 24시간 창을 지운다 — 연결이 안 되는 동안 끝난 잡의 finish 가 로그 뒤에 영원히 선다(RL19 b)
        name="retransmit-window-ignored",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        if age >= RETRANSMIT_SECONDS:\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::test_rl19_b_after_24h_the_finish_goes_without_the_log",
        ),
    ),
    Mutant(
        # 죽은 세션 큐의 등록 대기 300초에 연결 실패 시간도 센다(RL46 b · 결정 337)
        name="dead-session-counts-connection-failures",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if answering:\n",
        new="            if True:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl46_b_connection_failures_do_not_count_toward_the_300s",
        ),
    ),
    Mutant(
        # 등록 전에 죽은 세션의 큐를 보내지 않는다 — 등록이 그 잡을 lost 로 먼저 닫는다(RL14 a)
        name="dead-queue-after-register",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        self.send_dead_queues()\n",
        new="        pass\n",
        tests=(
            "tests/test_e2e_worker_outbox_m5tb.py::"
            "test_rl14_a_a_finish_left_on_disk_by_kill_9_is_sent_before_the_restart_registers",
        ),
    ),
    Mutant(
        # 드레인이 보고 큐를 60초 상한 없이 기다린다 — 버전 따라가기가 멈춘다(RL12 b · §4.4)
        name="drain-waits-for-the-queue-forever",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                if now - waited_since >= DRAIN_REPORT_SECONDS"
            " and not sender.ob.done:\n"
        ),
        new="                if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl12_b_drain_gives_up_after_the_limit_and_leaves_the_queue_on_disk",
        ),
    ),
    Mutant(
        # 서버가 이미 기록한 finish(W4 첫 행)를 큐에서 지우지 않는다 — 같은 결과를 또 보낸다(RL35 a)
        name="recorded-finish-sent-again",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if state in FINISH_RECORDED and sender is not None"
            " and sender.ob.finish is not None:\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_worker_selfstop_m5tb.py::"
            "test_rl35_a_recorded_finish_drops_the_parked_report_and_is_not_sent_again",
        ),
    ),
    Mutant(
        # finish 상한(300초)을 지운다 — 5xx 로 막힌 끝난 잡이 24시간 running 이다(RL40 · RL19)
        name="finish-waits-forever",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        return age >= FINISH_HOLD_SECONDS and self.last_5xx"
            "  # mutcheck: finish-waits-forever\n"
        ),
        new="        return False\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl40_finish_goes_first_after_300s_of_5xx_on_the_log",
        ),
    ),
    Mutant(
        # 죽은 세션 큐의 409 session_fenced 에 W5(모든 잡 멈춤 · 종료 0)를 부른다(RL39 a)
        name="dead-session-fenced-exits",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if dead is None:\n"
            "                proc._on_fenced(what)  # W5 — 모든 레인이 멈춘다. "
            "finish 는 좁은 확인으로 간다\n"
        ),
        new="            if True:\n                proc._on_fenced(what)\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl39_a_dead_queue_fenced_sends_only_the_narrow_confirm_and_keeps_running",
        ),
    ),
    Mutant(
        # 등록 대기 300초 상한을 지운다 — 5xx 가 이어지는 죽은 세션 큐가 claim 을 막는다(RL46)
        name="dead-session-wait-forever",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if answered >= DEAD_SESSION_WAIT_SECONDS:"
            "  # mutcheck: dead-session-wait-forever\n"
        ),
        new="            if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl46_a_dead_queue_with_server_errors_registers_after_300s_answered",
        ),
    ),
    # ── M5t-b PR2 · P3 1라운드 (batch-3) ──
    Mutant(
        # 프로토콜 2 claim 이 커밋된 길이를 0 으로 두지 않는다 — 첫 조각이 커밋 전에 읽는 쪽에
        # 보이고 기동 정리도 건너뛴다(RL55 · 결정 339-f)
        name="first-piece-uncapped",
        path="src/remote_ci_monitor/store.py",
        old=(
            '                    sets += ", log_offset=0, log_file_bytes=0"'
            "  # mutcheck: first-piece-uncapped\n"
        ),
        new="                    pass\n",
        tests=(
            "tests/test_log_read_cap_m5tb.py::test_rl55_b_the_first_piece_is_hidden_until_its_commit",
            "tests/test_log_read_cap_m5tb.py::"
            "test_rl55_b_a_failed_first_commit_never_shows_its_bytes",
            "tests/test_log_read_cap_m5tb.py::"
            "test_rl55_b_b_start_up_trims_a_first_piece_written_before_its_commit",
        ),
    ),
    Mutant(
        # 드레인 한도가 지난 큐의 잡을 보내기 전에 heartbeat 목록에서 뺀다 — exec 전의 heartbeat
        # 하나로 서버가 T5 로 닫는다(RL12 b · rcm-ci 4341)
        name="queued-job-left-the-heartbeat",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        sender.when_ended(ended)  # mutcheck: queued-job-left-the-heartbeat\n",
        new="        ended()\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl12_b_b_a_queue_past_the_drain_limit_stays_in_the_heartbeat_until_it_is_sent",
        ),
    ),
    Mutant(
        # 닫힌 잡의 잡별 로그 잠금을 버리지 않는다 — lost 로 닫힌 잡마다 남는다
        name="closed-job-log-lock-kept",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                self._job_log_locks.pop(job_id, None)\n",
        new="                pass\n",
        tests=(
            "tests/test_worker_api.py::test_job_log_memory_is_dropped_when_the_job_is_closed_as_lost",
        ),
    ),
    Mutant(
        # 닫힌 레거시 잡의 잘린 줄(`_log_partial`)을 버리지 않는다
        name="closed-job-partial-line-kept",
        path="src/remote_ci_monitor/remote_workers.py",
        old="                self._log_partial.pop(job_id, None)\n",
        new="                pass\n",
        tests=(
            "tests/test_worker_api.py::test_job_log_memory_is_dropped_when_the_job_is_closed_as_lost",
        ),
    ),
    Mutant(
        # outbox 저장이 스냅숏 · 쓰기 · 이름 바꾸기를 줄 세우지 않는다 — 옛 스냅숏이 finish 를
        # 덮는다
        name="outbox-save-out-of-order",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        with self._save_lock:  # mutcheck: outbox-save-out-of-order\n",
        new="        if True:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl14_a_b_an_older_outbox_snapshot_never_lands_after_a_newer_one",
        ),
    ),
    Mutant(
        # 못 읽은 스풀을 빈 조각처럼 보낸다 — 2xx 로 성공해 쉬지 않고 돈다
        name="unreadable-spool-sent-empty",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                if chunk is None:  # mutcheck: unreadable-spool-sent-empty\n",
        new="                if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl20_b_a_spool_that_cannot_be_read_backs_off_and_says_so_once",
        ),
    ),
    Mutant(
        # 256 KiB 안에 줄 끝이 없으면 그 줄 끝까지 보지 않는다 — 긴 줄이 조각 사이에서 끊긴다(F34)
        name="long-line-cut-mid-line",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if cut < 0 and len(data) >= LOG_BATCH_BYTES:"
            "  # mutcheck: long-line-cut-mid-line\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl17_c_a_a_line_longer_than_a_piece_goes_whole_while_the_job_runs",
        ),
    ),
    Mutant(
        # 두 조각에 걸친 값을 가리지 않는다 — 조각마다만 가린다(RL18 · F14)
        name="straddling-secret-unmasked",
        path="src/remote_ci_monitor/remote_workers.py",
        old="    return MASK + masked if cut else masked  # mutcheck: straddling-secret-unmasked\n",
        new="    return mask_bytes(rest, vals)\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl18_e_a_secret_split_across_two_mid_line_pieces_never_reaches_the_log",
        ),
    ),
    Mutant(
        # D 큐의 응답 깃발을 성공에 내리지 않는다 — 옛 503 이 연결 실패 시간까지 센다(RL46)
        name="dead-answer-kept-after-success",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        self.last_5xx = False\n"
            "        self.answered = False\n"
            "        self.answered_local = False\n"
            "        self.failures = 0\n"
            "        return True\n"
        ),
        new=(
            "        self.last_5xx = False\n"
            "        self.answered_local = False\n"
            "        self.failures = 0\n"
            "        return True\n"
        ),
        tests=(
            "tests/test_worker_outbox_m5tb.py::test_rl46_c_a_dead_queue_answers_do_not_go_stale",
        ),
    ),
    Mutant(
        # 끝난 D 큐의 응답 깃발까지 본다 — 503 을 받은 채 끝난 큐가 남은 시간을 센다(RL46)
        name="dead-answer-of-ended-queue-counted",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            answering = any(s.alive() and s.answered for s in senders)\n",
        new="            answering = any(s.answered for s in senders)\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::test_rl46_c_a_dead_queue_answers_do_not_go_stale",
        ),
    ),
    Mutant(
        # 쓰기 실패(ENOSPC) 뒤 되자르지 않는다 — 부분 쓰기가 커밋된 길이 뒤에 남는다(T15 · RL36 c)
        name="write-failure-not-truncated",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                _truncate_quietly(fh, pos)\n"
            "                raise _api_error(\n"
            '                    503, f"cannot write the log'
        ),
        new='                raise _api_error(\n                    503, f"cannot write the log',
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl36_c_write_error_is_503_log_write_failed_and_truncates",
        ),
    ),
    Mutant(
        # DB 바쁨으로 커밋이 실패해도 되자르지 않는다(RL36 a)
        name="busy-commit-not-truncated",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "                _truncate_quietly(fh, pos)\n"
            "                if not _is_busy_error(e):\n"
        ),
        new="                if not _is_busy_error(e):\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl36_a_database_busy_truncates_and_the_resend_fills_once",
        ),
    ),
    Mutant(
        # 커밋이 다른 오류로 터져도 되자르지 않는다(§4.5 step 8)
        name="failed-commit-not-truncated",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            except BaseException:\n                _truncate_quietly(fh, pos)\n",
        new="            except BaseException:\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl36_f_an_unexpected_commit_error_truncates_too",
        ),
    ),
    Mutant(
        # 커밋이 0행(닫힘 · 펜싱)이어도 되자르지 않는다(RL36 d · e)
        name="refused-commit-not-truncated",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            if not ok:\n                _truncate_quietly(fh, pos)\n",
        new="            if not ok:\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl36_d_job_closed_between_write_and_commit_is_409_and_leaves_no_bytes",
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl36_e_fence_between_write_and_commit_is_409_session_fenced",
        ),
    ),
    Mutant(
        # 기동 정리가 커밋 안 된 꼬리를 자르지 않는다(RL16 c)
        name="start-trim-skipped",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            elif size > committed and busy:\n",
        new="            elif False:\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl16_c_start_trims_an_uncommitted_tail_and_the_resend_fills_it",
            "tests/test_log_read_cap_m5tb.py::"
            "test_rl55_b_b_start_up_trims_a_first_piece_written_before_its_commit",
        ),
    ),
    Mutant(
        # 기동 정리가 끝난 잡의 더 긴 파일도 자른다 — 끝난 잡의 파일에는 커밋 뒤 쓰기가 없다(RL37 c)
        name="start-trim-finished-jobs",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            elif size > committed and busy:\n",
        new="            elif size > committed:\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl37_c_start_checks_finished_remote_jobs_and_leaves_missing_files",
        ),
    ),
    Mutant(
        # 오프셋 헤더 형식 검사를 지운다 — `+3` 을 받고 `abc` 는 500 이다(RL16 · §4.5 step 1)
        name="offset-header-not-checked",
        path="src/remote_ci_monitor/remote_workers.py",
        old="    if not _OFFSET_RE.fullmatch(raw):\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl16_offset_header_not_a_non_negative_integer_is_400",
        ),
    ),
    Mutant(
        # 짧은 파일에서 고정한 log_complete = 0 을 finish 가 되돌린다(T16 · RL37 a)
        name="pinned-log-incomplete-overturned",
        path="src/remote_ci_monitor/store.py",
        old='    if row["log_complete"] == 0:\n',
        new="    if False:\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl37_a_short_file_continues_at_its_end_and_pins_log_incomplete",
        ),
    ),
    Mutant(
        # 로컬 레인 잡의 log_complete 가 참이 아니다(§4.6)
        name="local-log-not-complete",
        path="src/remote_ci_monitor/store.py",
        old='    if row["worker_name"] is None:\n        return 1  # 로컬 레인',
        new="    if False:\n        return 1  # 로컬 레인",
        tests=("tests/test_worker_outbox_m5tb.py::test_rl20_a_a_local_lane_job_is_log_complete",),
    ),
    Mutant(
        # 받은 바이트가 낸 바이트보다 적어도 log_complete 가 참이다(RL20)
        name="short-log-called-complete",
        path="src/remote_ci_monitor/store.py",
        old='    return 1 if int(row["log_offset"] or 0) >= log_bytes else 0\n',
        new="    return 1\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl20_finish_with_fewer_bytes_received_than_produced_is_log_incomplete",
        ),
    ),
    # ── M5t-b PR2 P3 2라운드 ──
    Mutant(
        # 못 읽는 스풀이 끝난 잡의 finish 를 24시간 묶는다 — 서버에서 잡이 running 이다(RL40)
        name="unreadable-spool-holds-finish",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        unreadable = self.spool_unreadable"
            "  # mutcheck: unreadable-spool-holds-finish\n"
        ),
        new="        unreadable = False\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl40_b_finished_job_whose_spool_cannot_be_read_sends_the_finish_after_300s",
        ),
    ),
    Mutant(
        # `written` 보다 짧은 스풀의 짧은 읽기를 조각으로 보낸다 — 쉬지 않고 돈다(RL20)
        name="short-spool-read-sent",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        if len(data) < end - start:  # mutcheck: short-spool-read-sent\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl20_b_b_spool_shorter_than_written_is_unreadable_not_an_empty_piece",
        ),
    ),
    Mutant(
        # 잡이 끝났는지를 읽은 뒤에 본다 — 그 사이 끝난 잡의 조각이 줄 가운데서 끊긴다(F34)
        name="chunk-end-seen-after-read",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if len(data) >= LOG_PIECE_MAX_BYTES or final:"
            "  # mutcheck: chunk-end-seen-after-read\n"
        ),
        new=(
            "        if len(data) >= LOG_PIECE_MAX_BYTES or ob.finish is not None"
            " or self.dead is not None:\n"
        ),
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl17_c_d_a_job_that_ends_while_its_piece_is_read_is_not_cut_mid_line",
        ),
    ),
    Mutant(
        # 상한(4 MiB)보다 긴 줄을 자르지 않는다 — 도는 잡의 그 줄이 끝날 때까지 로그가 멈춘다
        name="long-line-never-cut",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if len(data) >= LOG_PIECE_MAX_BYTES or final:"
            "  # mutcheck: chunk-end-seen-after-read\n"
        ),
        new="        if final:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl17_c_e_a_line_longer_than_the_piece_limit_is_cut_at_the_limit",
        ),
    ),
    Mutant(
        # 긴 줄을 상한 너머까지 읽는다 — 서버 본문 상한보다 긴 조각이 413 을 받는다
        name="long-line-read-past-the-limit",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            data = ob.read(ob.acked, LOG_PIECE_MAX_BYTES)\n",
        new="            data = ob.read(ob.acked, 2 * LOG_PIECE_MAX_BYTES)\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl17_c_e_a_line_longer_than_the_piece_limit_is_cut_at_the_limit",
        ),
    ),
    Mutant(
        # 창 안에 줄 끝이 없으면 머리를 비운다 — 4 KiB 보다 긴 줄 끝에서 걸친 비밀이 남는다(RL18)
        name="open-line-tail-dropped",
        path="src/remote_ci_monitor/remote_workers.py",
        old="    return head, start == 0  # mutcheck: open-line-tail-dropped\n",
        new='    return (head if start == 0 else b""), start == 0\n',
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl18_e_b_a_straddling_secret_after_a_line_longer_than_4_kib_is_masked",
        ),
    ),
    Mutant(
        # 창을 4 KiB 로 고정한다 — 그보다 긴 릴리스 값이 두 조각에 걸치면 남는다(RL18)
        name="open-line-window-fixed",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            window = max(OPEN_LINE_BYTES, max((len(v) for v in values), default=0))\n",
        new="            window = OPEN_LINE_BYTES\n",
        tests=(
            "tests/test_worker_log_offset_m5tb.py::"
            "test_rl18_e_c_a_value_longer_than_4_kib_that_straddles_is_masked",
        ),
    ),
    Mutant(
        # 드레인이 취소된 레인이 아직 안 끝난 앞 잡의 큐 위로 claim 한다 — 409 LaneBusy 가 쏟아진다
        name="lane-claims-over-its-open-queue",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if self._lane_held(lane):  # mutcheck: lane-claims-over-its-open-queue\n",
        new="            if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl12_b_c_a_lane_freed_by_the_drain_limit_waits_for_its_queue_after_a_cancel",
        ),
    ),
    Mutant(
        # done 없이 끝난 큐의 잡을 도는 워커가 heartbeat 목록에서 뺀다 — 서버가 T5 로 닫는다
        name="halted-queue-left-the-heartbeat",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if unsent and not self.stopping.is_set():"
            "  # mutcheck: halted-queue-left-the-heartbeat\n"
        ),
        new="            if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_rl14_a_c_a_queue_that_ends_unsent_while_the_worker_runs_stays_in_the_heartbeat",
        ),
    ),
    Mutant(
        # 멈추는 프로세스도 못 보낸 잡을 메모리 목록에 남긴다(§4.4 의 7 — 다음 프로세스가 보낸다)
        name="stopped-queue-kept-in-the-heartbeat",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if unsent and not self.stopping.is_set():"
            "  # mutcheck: halted-queue-left-the-heartbeat\n"
        ),
        new="            if unsent:\n",
        tests=(
            "tests/test_worker_session_m5tb.py::"
            "test_p63_1_an_unsent_finish_while_stopping_keeps_the_job_folder_and_parks_nothing",
        ),
    ),
    Mutant(
        # 임시 파일을 fsync 하지 않고 이름을 바꾼다 — OS 충돌 뒤 빈 outbox.json(P6-1 G1)
        name="json-not-synced-before-rename",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            os.fsync(fh.fileno())  # mutcheck: json-not-synced-before-rename\n",
        new="            pass\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g1_c_the_outbox_is_synced_to_disk_before_and_after_the_rename",
        ),
    ),
    Mutant(
        # 이름 바꾸기 뒤 폴더를 fsync 하지 않는다 — 충돌 뒤 옛 outbox.json(P6-1 G1)
        name="json-folder-not-synced",
        path="src/remote_ci_monitor/remote_worker.py",
        old="    return _fsync_dir(path.parent)\n",
        new="    return None\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g1_c_the_outbox_is_synced_to_disk_before_and_after_the_rename",
        ),
    ),
    Mutant(
        # 죽은 세션의 못 읽는 outbox 를 말없이 건너뛴다 — 잡이 lost 인 이유가 없다(P6-1 G1)
        name="unreadable-outbox-silent",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                    self._set_aside(dead, job_dir)"
            "  # mutcheck: unreadable-outbox-silent\n"
        ),
        new="                    pass\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g1_a_dead_queue_whose_outbox_cannot_be_read_says_so_and_keeps_the_spool",
        ),
    ),
    Mutant(
        # 저장 실패를 삼킨다 — finish 가 메모리에만 있는 줄 모른다(P6-1 G2)
        name="outbox-save-failure-silent",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                if not self._save_failed_said:"
            "  # mutcheck: outbox-save-failure-silent\n"
        ),
        new="                if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g2_a_failed_outbox_save_says_so_once_and_leaves_no_temp_file",
        ),
    ),
    Mutant(
        # 실패한 저장의 임시 파일을 남긴다 — 가득 찬 디스크에 쌓인다(P6-1 G2)
        name="failed-save-leaves-temp",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            tmp.unlink(missing_ok=True)  # mutcheck: failed-save-leaves-temp\n",
        new="            pass\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g2_a_failed_outbox_save_says_so_once_and_leaves_no_temp_file",
        ),
    ),
    Mutant(
        # 워커가 스스로 보고한 lost finish 의 다시 보낸 사본을 늦은 결과로 남긴다(P6-1 G3)
        name="own-lost-finish-recorded-late",
        path="src/remote_ci_monitor/store.py",
        old="            if closer == session:  # mutcheck: own-lost-finish-recorded-late\n",
        new="            if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g3_a_resent_copy_of_the_workers_own_lost_finish_is_not_a_late_result",
        ),
    ),
    Mutant(
        # 2xx 의 JSON 이 아닌 본문이 json.loads 예외로 나가 보내는 스레드를 죽인다(P6-1 G4)
        name="worker-2xx-not-json-escapes",
        path="src/remote_ci_monitor/client.py",
        old=(
            "        return json.loads(raw)"
            "  # mutcheck: worker-2xx-not-json-escapes\n    except ValueError as e:\n"
        ),
        new="        return json.loads(raw)\n    except ZeroDivisionError as e:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g4_b_a_2xx_answer_that_is_not_json_is_a_client_error",
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g4_c_a_sender_retries_a_2xx_answer_that_is_not_json",
        ),
    ),
    Mutant(
        # 한 단계의 예상 못 한 예외가 보내는 스레드를 끝낸다 — 레인과 잡이 잡힌다(P6-1 G4)
        name="unexpected-error-kills-the-sender",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                    ok = self._unexpected(step, e)"
            "  # mutcheck: unexpected-error-kills-the-sender\n"
        ),
        new="                    raise\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g4_d_an_unexpected_error_backs_off_and_retries_saying_so_once",
        ),
    ),
    Mutant(
        # 없는 번들 파일을 upload_failed 로 넘기지 않는다 — finish 가 가지 않는다(P6-1 G4)
        name="missing-bundle-kills-the-sender",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                    return self._bundle_unreadable(e)"
            "  # mutcheck: missing-bundle-kills-the-sender\n"
        ),
        new="                    raise\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g4_a_a_missing_bundle_file_finishes_with_upload_failed",
        ),
    ),
    Mutant(
        # 예상 못 한 예외에 막힌 끝난 잡의 finish 가 24시간 기다린다(P6-1 G4)
        name="unexpected-error-holds-finish",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        stuck = self.local_error  # mutcheck: unexpected-error-holds-finish\n",
        new="        stuck = False\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g4_e_a_finished_job_stuck_on_an_unexpected_error_sends_the_finish_after_300s",
        ),
    ),
    Mutant(
        # 409 job_closed 의 late_result_recorded · hold_released 를 읽지 않는다(P6-1 G6)
        name="late-answer-keys-ignored",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                self._late_answer(e.body)  # mutcheck: late-answer-keys-ignored\n",
        new="                pass\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g6_the_worker_reads_late_result_recorded_and_hold_released",
        ),
    ),
    Mutant(
        # 러너가 줄 끝 없는 긴 출력을 끊지 않는다 — 워커가 줄 가운데서 자른다(P6-1 G5)
        name="runner-long-line-never-cut",
        path="src/remote_ci_monitor/runner.py",
        old="            if len(buf) > MAX_LINE_BYTES:  # 개행 없는 긴 출력은 잘라서 흘린다\n",
        new="            if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_p6_1_g5_runner_output_never_makes_the_worker_cut_a_line",
            "tests/test_runner.py::"
            "test_a_line_longer_than_max_line_bytes_is_delivered_without_waiting_for_eof",
        ),
    ),
    Mutant(
        # ok_at.json 을 heartbeat 경로에서 fsync 한다 — 느린 디스크가 회차를 늦춘다(batch-5 #1)
        name="ok-at-synced-on-heartbeat",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '                _write_json_unsynced(self.session_dir / "ok_at.json",'
            ' {"wall": _iso_exact(best)})\n'
        ),
        new=(
            '                _write_json(self.session_dir / "ok_at.json",'
            ' {"wall": _iso_exact(best)})\n'
        ),
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b5_1_ok_at_is_replaced_without_fsync_while_the_report_queue_is_synced",
        ),
    ),
    Mutant(
        # 4xx 버림 · 409 job_closed 뒤 로컬 오류 표식을 남긴다 — 산출물을 건너뛴다(batch-5 #3)
        name="local-error-kept-after-a-drop",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                self.local_error = False  # mutcheck: local-error-kept-after-a-drop\n",
        new="                pass\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::test_b5_3_a_dropped_item_clears_the_local_error_mark",
        ),
    ),
    Mutant(
        # 죽은 세션 큐의 저장 실패 줄에 `dead session` 접두사가 없다(batch-5 #5)
        name="dead-save-unlabelled",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '                        who = self.label or f"#{self.folder.name}"'
            "  # mutcheck: dead-save-unlabelled\n"
        ),
        new='                        who = f"#{self.folder.name}"\n',
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b5_5_a_a_failed_save_of_a_dead_queue_names_the_dead_session",
        ),
    ),
    Mutant(
        # 폴더 fsync 실패를 조용히 삼킨다(batch-5 #5)
        name="dir-sync-error-swallowed",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        return e  # mutcheck: dir-sync-error-swallowed\n",
        new="        return None\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b5_5_b_a_folder_that_cannot_be_synced_is_said_once",
        ),
    ),
    Mutant(
        # 예상 못 한 예외가 재전송 창 점검을 건너뛴다 — finish 를 24시간 넘게 다시 한다(batch-5 #6)
        name="unexpected-finish-skips-the-24h-window",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                    ok = self._unexpected(step, e)"
            "  # mutcheck: unexpected-error-kills-the-sender\n"
        ),
        new=(
            "                    self._unexpected(step, e)\n"
            "                    self.halt.wait(0.001)\n"
            "                    continue\n"
        ),
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b5_6_a_a_finish_stuck_on_an_unexpected_error_is_dropped_after_24h",
        ),
    ),
    Mutant(
        # 읽히는 outbox 까지 격리 폴더로 옮긴다 — 보낼 큐가 사라진다(batch-5 #6)
        name="readable-outbox-set-aside",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                if ob is None:\n"
            "                    self._set_aside(dead, job_dir)"
            "  # mutcheck: unreadable-outbox-silent\n"
        ),
        new=("                self._set_aside(dead, job_dir)\n                if ob is None:\n"),
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b5_6_b_a_readable_outbox_of_a_dead_session_is_not_set_aside",
        ),
    ),
    # ── M5t-b PR2 · batch-6 ──
    Mutant(
        # 끝난 잡의 밀린 phase 가 finish 를 영원히 막는다 — 서버의 잡이 running 으로 남는다(batch-6)
        name="phase-holds-finish",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        phase = ob.phase is not None and not self.fenced.is_set()"
            "  # mutcheck: phase-holds-finish\n"
        ),
        new="        phase = False\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b6_1_a_a_finished_job_whose_phase_keeps_getting_5xx_sends_the_finish_after_300s",
        ),
    ),
    # ── M5t-b PR2 · batch-7 ──
    Mutant(
        # 죽은 세션 큐의 로컬 오류를 300초에 세지 않는다 — finish 가 로컬 오류로 막힌 큐를 등록이
        # 끝없이 기다린다(batch-7 · batch-5 #2 를 되돌린 것)
        name="dead-local-error-not-counted",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        self.answered = True  # mutcheck: dead-local-error-not-counted\n",
        new="        self.answered = False\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b5_2_a_a_dead_queue_stuck_on_a_local_error_says_local_errors_after_300s",
        ),
    ),
    Mutant(
        # 상한의 줄이 섞인 로컬 오류를 서버 탓으로 말한다(batch-7)
        name="local-errors-blamed-on-the-server",
        path="src/remote_ci_monitor/remote_worker.py",
        old='                why = "server errors or local errors" if local else "server errors"\n',
        new='                why = "server errors"\n',
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b7_1_a_a_dead_queue_whose_query_and_finish_fail_locally_registers_after_300s",
        ),
    ),
    Mutant(
        # 오프셋 질의를 막힌 로그로 보지 않는다 — 질의만 막힌 끝난 잡의 finish 가 안
        # 간다(batch-7 #1)
        name="stuck-query-holds-finish",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        log_left = ob.pending() > 0 or self.query_first"
            "  # mutcheck: stuck-query-holds-finish\n"
        ),
        new="        log_left = ob.pending() > 0\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b7_1_b_a_finished_job_whose_offset_query_fails_unexpectedly_sends_the_finish_after_300s",
        ),
    ),
    Mutant(
        # 로컬 오류 뒤의 연결 실패 시간까지 센다(결정 337 · batch-7 #2)
        name="local-answer-kept-on-connection-failure",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        self.answered = bool(e.status)"
            "  # mutcheck: local-answer-kept-on-connection-failure\n"
        ),
        new="        self.answered = self.answered or bool(e.status)\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b7_2_b_a_connection_failure_after_a_local_error_still_does_not_count",
        ),
    ),
    Mutant(
        # 등록 대기 상한이 한 번도 가 보지 않은 끝난 잡의 finish 를 끊는다 — 결과를
        # 잃는다(batch-7 #2)
        name="untried-finish-cut-off",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                    if s.alive() and s.owes_finish():"
            "  # mutcheck: untried-finish-cut-off\n"
        ),
        new="                    if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b7_2_c_the_300s_cap_does_not_cut_off_a_finish_that_has_not_been_tried",
        ),
    ),
    Mutant(
        # finish 가 먼저 가며 남긴 로그 · 산출물을 말하지 않는다(batch-7 #3)
        name="left-behind-unsaid",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            self._say_left_behind()  # mutcheck: left-behind-unsaid\n",
        new="            pass\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b7_3_a_finish_sent_first_says_what_it_leaves_behind",
        ),
    ),
    # ── M5t-b PR2 · batch-8 ──
    Mutant(
        # 벽시계가 뒤로 가 `ended_at` 이 미래인 잡을 빚진 finish 로 본다 — 등록이 시계가 따라잡을
        # 때까지 기다린다(batch-8 #1)
        name="future-end-owes-finish",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        if self.proc._epoch() < ob.ended_at:  # mutcheck: future-end-owes-finish\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b8_1_a_registration_does_not_wait_on_a_finish_whose_end_is_ahead_of_the_clock",
        ),
    ),
    Mutant(
        # 빚진 finish 를 기다리는 데 상한이 없다 — 끝난 지 300초가 오지 않으면 등록이 끝없이
        # 기다린다(batch-8 #1)
        name="owed-finish-waits-forever",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                late = waited >= OWED_FINISH_WAIT_SECONDS"
            "  # mutcheck: owed-finish-waits-forever\n"
        ),
        new="                late = False\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b8_1_b_the_wait_for_an_owed_finish_has_a_fixed_cap",
        ),
    ),
    Mutant(
        # phase 만 막힌 끝난 잡에서 로컬 오류를 보지 않는다 — finish 가 먼저 가지 않아 D 의 잡이
        # restarted-without-job 으로 닫힌다(batch-8 #2)
        name="phase-local-error-holds-finish",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            # mutcheck: phase-local-error-holds-finish\n"
            "            if not (self.last_5xx or self.local_error) or age < FINISH_HOLD_SECONDS:\n"
        ),
        new="            if not self.last_5xx or age < FINISH_HOLD_SECONDS:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b6_3_a_dead_queue_whose_phase_fails_locally_still_sends_the_finish_first",
        ),
    ),
    Mutant(
        # finish 가 먼저 가며 남긴 로그 꼬리의 크기와 `log_complete` 를 말하지 않는다(batch-8 #3)
        name="left-log-unsaid",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if not ob.log_stopped and pending > 0:  # mutcheck: left-log-unsaid\n"
            '            parts.append(f"the last {pending} bytes of the log'
            ' (log_complete is false)")\n'
        ),
        new=(
            '        if not ob.log_stopped and pending > 0:\n            parts.append("the log")\n'
        ),
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b8_3_a_finish_sent_first_behind_the_log_names_only_the_log",
        ),
    ),
    Mutant(
        # finish 가 먼저 가며 남긴 묶음의 처분(`upload_failed`)을 말하지 않는다(batch-8 #3)
        name="left-bundle-unsaid",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if self._art_due():  # mutcheck: left-bundle-unsaid\n"
            '            parts.append("the bundle (upload_failed)")\n'
        ),
        new=('        if self._art_due():\n            parts.append("the bundle")\n'),
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b8_3_b_finish_sent_first_behind_the_bundle_names_only_the_bundle",
        ),
    ),
    # ── M5t-b PR2 · batch-9 ──
    Mutant(
        # D 큐 등록 대기를 벽시계로 잰다 — 벽시계가 앞으로 뛰면 일찍 등록하고, 서 있으면 끝없이
        # 기다린다(§4.1.3 「D 큐 등록 대기(3판)」, batch-9 #3)
        name="dead-session-wall-clock",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        clock = self.mono_fn  # mutcheck: dead-session-wall-clock\n",
        new="        clock = self._epoch\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_b9_3_a_a_wall_clock_step_forward_does_not_shorten_the_dead_session_wait",
            "tests/test_worker_outbox_m5tb.py::"
            "test_b9_3_b_a_wall_clock_that_went_back_and_stands_does_not_stall_the_dead_session_wait",
            "tests/test_worker_outbox_m5tb.py::"
            "test_b8_1_b_the_wait_for_an_owed_finish_has_a_fixed_cap",
        ),
    ),
    # ── 시험 서버 도구 tools/live_proc.py (PR #287 batch-6) ──
    Mutant(
        # 시작 시각이 달라도 보낸다 — 재사용된 pid 의 남의 프로세스가 신호를 받는다
        name="live-proc-start-mismatch-sent",
        path="tools/live_proc.py",
        old="    elif current != recorded:\n",
        new="    elif False:\n",
        tests=(
            "tests/test_live_proc.py::test_a_changed_start_time_is_another_process",
            "tests/test_live_proc.py::test_stop_all_reaps_only_what_this_folder_recorded",
        ),
    ),
    Mutant(
        # 좁은 화면에서 ps 가 명령줄을 자른다 — 자기 서버를 남의 프로세스로 읽고 신호를 안 보낸다
        name="live-proc-command-line-cut",
        path="tools/live_proc.py",
        old='[PS_COMMAND, "-ww", "-p", str(pid)',
        new='[PS_COMMAND, "-p", str(pid)',
        tests=("tests/test_live_proc.py::test_ps_is_asked_for_the_whole_command_line",),
    ),
    Mutant(
        # 빈 start 파일을 「지금 도는 것」으로 채운다 — 기록 없는 신원을 믿는다
        name="live-proc-empty-start-accepted",
        path="tools/live_proc.py",
        old='    if not recorded:\n        problem = f"{start_path} is missing or empty"\n',
        new=(
            "    if not recorded:\n        recorded = current\n"
            '    if False:\n        problem = f"{start_path} is missing or empty"\n'
        ),
        tests=("tests/test_live_proc.py::test_an_empty_start_file_is_refused",),
    ),
    Mutant(
        # pid 1 을 받는다 — 시작 시각까지 맞춘 기록이면 launchd 에 신호가 간다
        name="live-proc-low-pid-accepted",
        path="tools/live_proc.py",
        old="    if pid <= 1:\n",
        new="    if pid < 0:\n",
        tests=(
            "tests/test_live_proc.py::test_b6_5_pid_one_is_refused_even_with_its_own_start_time",
        ),
    ),
    Mutant(
        # 좀비를 산 것으로 본다 — 거두지 않은 자식에 신호를 보내고 「보냈다」고 한다
        name="live-proc-zombie-running",
        path="tools/live_proc.py",
        old='    if not stat or stat.startswith("Z"):\n',
        new="    if not stat:\n",
        tests=(
            "tests/test_live_proc.py::test_b6_5_an_unreaped_child_is_a_zombie_and_counts_as_gone",
        ),
    ),
    Mutant(
        # --expect-config 를 보지 않는다 — 시작 시각만 맞으면 운영 워커일 수도 있는 것에 보낸다
        name="live-proc-expect-config-ignored",
        path="tools/live_proc.py",
        old="    elif expect_config is not None and not _holds(command, expect_config):\n",
        new="    elif False:\n",
        tests=(
            "tests/test_live_proc.py::test_expect_config_must_be_on_the_command_line",
            "tests/test_live_proc.py::test_expect_config_is_a_whole_word_not_a_prefix",
        ),
    ),
    Mutant(
        # --dir 가 운영 폴더 · /tmp 여도 띄운다
        name="live-proc-production-dir-accepted",
        path="tools/live_proc.py",
        old="    place = _production_place(target, places)\n    if place is not None:\n",
        new="    place = _production_place(target, places)\n    if False:\n",
        tests=(
            "tests/test_live_proc.py::test_production_folders_are_refused",
            "tests/test_live_proc.py::test_tmp_is_refused",
        ),
    ),
    Mutant(
        # 운영 설정 폴더의 파일도 포트 · data_dir 만 맞으면 받는다
        name="live-proc-production-config-accepted",
        path="tools/live_proc.py",
        old=("    place = _production_place(path, places, tmp=False)\n    if place is not None:\n"),
        new="    place = _production_place(path, places, tmp=False)\n    if False:\n",
        tests=(
            "tests/test_live_proc.py::"
            "test_b6_5_a_readable_production_config_is_refused_for_its_place",
            "tests/test_live_proc.py::test_b6_5_environment_cases_are_refused",
        ),
    ),
    Mutant(
        # CLI 의 --port 8787 을 보지 않는다 — 설정 위에 얹혀 운영 포트로 뜬다(HIGH 1)
        name="live-proc-port-flag-accepted",
        path="tools/live_proc.py",
        old=(
            "        if _int_or_none(value) == PRODUCTION_PORT:\n"
            '            return f"--port {value}'
        ),
        new='        if False:\n            return f"--port {value}',
        tests=(
            "tests/test_live_proc.py::test_b6_1_port_8787_on_the_command_line_is_refused",
            "tests/test_live_proc.py::test_b6_3_an_abbreviated_option_is_read_as_the_whole_option",
            # batch-7 부터 이긴 `--port` 는 설정 검사도 본다 — 이 규칙만 잡는 사례(감싼 스크립트,
            # 뒤의 플래그가 이기는 명령)
            "tests/test_live_proc.py::"
            "test_b7_4_an_explicit_8787_is_refused_even_when_it_does_not_win",
        ),
    ),
    Mutant(
        # `[server]` 없는 설정을 포트 없음으로 본다 — 기본값 8787 로 뜬다
        name="live-proc-config-without-server-accepted",
        path="tools/live_proc.py",
        old="            port = PRODUCTION_PORT\n    except ValueError",
        new="            port = None\n    except ValueError",
        tests=("tests/test_live_proc.py::test_b6_2_a_config_without_a_server_table_is_port_8787",),
    ),
    Mutant(
        # --data-dir · RCM_SERVER_DATA_DIR 의 운영 data_dir 를 받는다
        name="live-proc-data-dir-accepted",
        path="tools/live_proc.py",
        old='            return f"data_dir {value} is inside {place}"\n',
        new="            pass\n",
        tests=(
            "tests/test_live_proc.py::test_b6_5_environment_cases_are_refused",
            "tests/test_live_proc.py::test_b6_3_an_abbreviated_option_is_read_as_the_whole_option",
        ),
    ),
    Mutant(
        # 줄임말(--por · --conf · --data-d)을 그 옵션으로 읽지 않는다
        name="live-proc-abbreviation-ignored",
        path="tools/live_proc.py",
        old='        and any(name.startswith("--") and name.startswith(word) for name in names)\n',
        new="        and False\n",
        tests=(
            "tests/test_live_proc.py::test_b6_3_an_abbreviated_option_is_read_as_the_whole_option",
        ),
    ),
    Mutant(
        # 운영 가드 훅의 판정을 묻지 않는다 — 이 도구가 훅을 돌아가는 길이 된다
        name="live-proc-decide-not-asked",
        path="tools/live_proc.py",
        old="    verdict = gp.decide(\n",
        new="    verdict = None and gp.decide(\n",
        tests=(
            "tests/test_live_proc.py::test_b6_5_only_the_guard_hook_refuses_these",
            "tests/test_live_proc.py::test_b6_5_the_guard_hook_is_called_with_the_inner_command",
        ),
    ),
    Mutant(
        # ps 를 못 돌리면 빈 글 — 「not running」 · 「stopped by SIGTERM」 · 종료 0 이 된다(MED 4)
        name="live-proc-ps-failure-not-running",
        path="tools/live_proc.py",
        old=(
            '        raise PsFailed(f"cannot run {PS_COMMAND} for pid {pid} ({error})")'
            " from error\n"
        ),
        new='        return ""\n',
        tests=(
            "tests/test_live_proc.py::test_b6_4_a_failing_ps_blocks_signal",
            "tests/test_live_proc.py::test_b6_4_a_ps_that_hangs_blocks_stop_all",
        ),
    ),
    Mutant(
        # SIGTERM 뒤 기다리는 중의 ps 실패를 「끝남」으로 센다
        name="live-proc-stop-all-ps-failure-stopped",
        path="tools/live_proc.py",
        old="        return None  # mutcheck: live-proc-stop-all-ps-failure-stopped\n",
        new="        return False\n",
        tests=(
            "tests/test_live_proc.py::test_b6_4_ps_failing_after_sigterm_keeps_the_process_pending",
        ),
    ),
    Mutant(
        # 못 읽는 기록이 traceback 으로 올라간다 — stop-all 이 중간에 멈춘다
        name="live-proc-unreadable-record-raises",
        path="tools/live_proc.py",
        old="        return None\n    except (OSError, UnicodeDecodeError) as error:\n",
        new="        return None\n    except ZeroDivisionError as error:\n",
        tests=(
            "tests/test_live_proc.py::"
            "test_b6_8_an_unreadable_record_is_blocked_and_stop_all_goes_on",
            "tests/test_live_proc.py::test_b6_8_a_record_that_cannot_be_read_blocks_signal",
        ),
    ),
    Mutant(
        # 곧바로 죽은 자식을 「started」로 말한다(로그 꼬리 없이)
        name="live-proc-dead-child-started",
        path="tools/live_proc.py",
        old="        if proc.poll() is not None:  # mutcheck: live-proc-dead-child-started\n",
        new="        if False:\n",
        tests=(
            "tests/test_live_proc.py::test_b6_7_a_child_that_ends_at_once_is_exit_1_with_its_log",
        ),
    ),
    Mutant(
        # 기록하지 못한 자식을 거두지 않는다 — 신원 없이 산다
        name="live-proc-unrecorded-child-kept",
        path="tools/live_proc.py",
        old="  # mutcheck: live-proc-unrecorded-child-kept\n        _reap(proc)\n",
        new="\n        pass\n",
        tests=(
            "tests/test_live_proc.py::test_b6_10_a_failed_record_write_reaps_the_child",
            "tests/test_live_proc.py::test_b6_7_ps_failing_right_after_the_start_reaps_the_child",
        ),
    ),
    Mutant(
        # 부모의 막힌 신호 마스크를 자식에게 넘긴다(#267) — SIGINT · SIGTERM 이 닿지 않는다
        name="live-proc-sigmask-kept",
        path="tools/live_proc.py",
        old=(
            "        signal.pthread_sigmask(signal.SIG_SETMASK, [])"
            "  # mutcheck: live-proc-sigmask-kept\n"
        ),
        new="        pass\n",
        tests=(
            "tests/test_live_proc.py::test_b6_9_interactive_sigint_also_clears_a_blocked_mask",
            "tests/test_live_proc.py::test_b6_9_a_blocked_sigterm_is_not_inherited",
        ),
    ),
    # ── tools/live_proc.py 의 남은 지킴 규칙 (PR #287 batch-7) ──
    Mutant(
        # 글로 적힌 포트를 날 값으로 둔다 — `port = "8787"` 이 정수 8787 과 달라 통과한다(MED 1)
        name="live-proc-quoted-port-unread",
        path="tools/live_proc.py",
        old="        return int(value.strip())  # mutcheck: live-proc-quoted-port-unread\n",
        new="        return value  # type: ignore[return-value]\n",
        tests=("tests/test_live_proc.py::test_b7_1_a_quoted_port_8787_is_refused",),
    ),
    Mutant(
        # 설정의 포트 8787 을 보지 않는다 — 플래그 · 환경이 없으면 운영 포트로 뜬다
        name="live-proc-config-port-accepted",
        path="tools/live_proc.py",
        old="    if port == PRODUCTION_PORT:  # mutcheck: live-proc-config-port-accepted\n",
        new="    if False:\n",
        tests=(
            "tests/test_live_proc.py::test_b7_1_a_quoted_port_8787_is_refused",
            "tests/test_live_proc.py::test_a_config_that_reaches_production_is_refused",
        ),
    ),
    Mutant(
        # 주소 없는 · `auto` 워커를 받는다 — mDNS 로 운영 서버를 찾을 수 있다(MED 2)
        name="live-proc-worker-discovery-accepted",
        path="tools/live_proc.py",
        old="            if _discovers(url):  # mutcheck: live-proc-worker-discovery-accepted\n",
        new="            if False:\n",
        tests=(
            "tests/test_live_proc.py::test_b7_2_a_worker_without_a_server_url_is_refused",
            "tests/test_live_proc.py::"
            "test_b7_2_a_worker_told_to_discover_on_the_command_line_is_refused",
        ),
    ),
    Mutant(
        # `RCM_SERVER=auto` · `--server auto` 클라이언트를 받는다 — 같은 망에서 서버를 찾는다
        name="live-proc-client-discovery-accepted",
        path="tools/live_proc.py",
        old=(
            "    if client and chosen is not None and _discovers(chosen):"
            "  # mutcheck: live-proc-client-discovery\n"
        ),
        new="    if False:\n",
        tests=("tests/test_live_proc.py::test_b7_2_a_client_told_to_discover_is_refused",),
    ),
    Mutant(
        # 확인하지 못한 옛 기록 위에 새로 띄운다 — 살아 있을지 모르는 것의 신원을 잃는다
        name="live-proc-stale-record-overwritten",
        path="tools/live_proc.py",
        old="        if earlier.unknown:  # 그 기록을 덮으면",
        new="        if False:  # 그 기록을 덮으면",
        tests=(
            "tests/test_live_proc.py::test_b7_4_an_unconfirmed_earlier_record_is_not_written_over",
        ),
    ),
    Mutant(
        # ps 의 이상한 종료(0 · 1 이 아님, 1 에 stderr)를 「없는 pid」로 읽는다
        name="live-proc-ps-odd-exit-gone",
        path="tools/live_proc.py",
        old=(
            "    if out.returncode not in (0, 1) or (out.returncode == 1 and out.stderr.strip()):\n"
        ),
        new="    if False:\n",
        tests=("tests/test_live_proc.py::test_b7_4_an_odd_ps_exit_is_unknown_not_gone",),
    ),
    Mutant(
        # RCM_SERVER_BIND 를 보지 않는다 — `127.0.0.1:8787` 이 통과한다
        name="live-proc-bind-env-ignored",
        path="tools/live_proc.py",
        old='        binds.append(environ["RCM_SERVER_BIND"])\n',
        new="        pass\n",
        tests=("tests/test_live_proc.py::test_b7_4_rcm_server_bind_on_8787_is_refused",),
    ),
    Mutant(
        # RCM_SERVER_PORT=8787 을 보지 않는다 — 설정이 없는 명령 · 플래그가 이기는 명령에서 통과한다
        name="live-proc-server-port-env-accepted",
        path="tools/live_proc.py",
        old='    if _int_or_none(environ.get("RCM_SERVER_PORT", "")) == PRODUCTION_PORT:\n',
        new="    if False:\n",
        tests=(
            "tests/test_live_proc.py::"
            "test_b7_4_an_explicit_8787_is_refused_even_when_it_does_not_win",
        ),
    ),
    Mutant(
        # 감싼 명령 · `rcm token` 의 `--port` · `RCM_SERVER_PORT` 도 설정을 이긴다고 본다 — 그
        # 플래그를 넘기지 않는 스크립트 안의 rcm 이 설정대로 8787 로 뜬다(batch-8 MED 1)
        name="live-proc-wrapper-port-credited",
        path="tools/live_proc.py",
        old='    takes_port = subcommand == "serve"  # mutcheck: live-proc-wrapper-port-credited\n',
        new="    takes_port = True\n",
        tests=(
            "tests/test_live_proc.py::"
            "test_b8_1_an_override_counts_only_for_the_rcm_command_that_reads_it",
        ),
    ),
    Mutant(
        # 감싼 명령 · `rcm serve` 의 `--server` 도 설정의 주소를 이긴다고 본다(batch-8 MED 1)
        name="live-proc-wrapper-server-credited",
        path="tools/live_proc.py",
        old=(
            '    takes_server = subcommand == "worker" or client'
            "  # mutcheck: live-proc-wrapper-server-credited\n"
        ),
        new="    takes_server = True\n",
        tests=(
            "tests/test_live_proc.py::"
            "test_b8_1_an_override_counts_only_for_the_rcm_command_that_reads_it",
        ),
    ),
    Mutant(
        # 포트의 타입을 보지 않는다 — `true` · `8790.0` · `[8790]` 이 8787 이 아니라서 통과한다
        name="live-proc-port-type-unchecked",
        path="tools/live_proc.py",
        old="    if isinstance(value, bool) or not isinstance(value, int | str):\n",
        new="    if False:\n",
        tests=(
            "tests/test_live_proc.py::"
            "test_b8_2_a_port_of_the_wrong_type_is_refused_even_when_it_is_not_8787",
        ),
    ),
    Mutant(
        # 표도 주소도 아닌 `server = 8790` 을 포트로 읽는다 — rcm 이 거부하는 설정이 통과한다
        name="live-proc-odd-server-key-read-as-port",
        path="tools/live_proc.py",
        old=(
            "            raise ValueError("
            'f"[server] is neither a table nor a URL, but {section!r}")\n'
        ),
        new="            port = section\n",
        tests=(
            "tests/test_live_proc.py::"
            "test_b8_2_a_server_key_that_is_neither_table_nor_url_is_refused",
        ),
    ),
    Mutant(
        # 읽을 수 없는 덮어쓰기(`--port abc` · `RCM_SERVER_PORT=""`)를 「포트 없음」으로 넘긴다
        name="live-proc-unreadable-override-accepted",
        path="tools/live_proc.py",
        old="            port = int(port_override)\n",
        new="            port = _int_or_none(port_override)\n",
        tests=("tests/test_live_proc.py::test_b8_3_an_override_rcm_cannot_read_is_refused",),
    ),
    Mutant(
        # 진짜 홈의 시험 폴더를 못 지워도 조용히 넘어간다 — `rcm-devtest-livep-*` 가 쌓인다
        name="conftest-outside-tmp-ignores-cleanup",
        path="tests/conftest.py",
        old="        shutil.rmtree(folder)  # mutcheck: conftest-outside-tmp-ignores-cleanup\n",
        new="        shutil.rmtree(folder, ignore_errors=True)\n",
        tests=(
            "tests/test_live_proc.py::"
            "test_b8_4_a_test_folder_that_cannot_be_removed_fails_the_test",
        ),
    ),
    # ── M5t-c PR1 — 서버 신원 · 짝짓기 창 · 거절 MAC(docs/m5tc-workplan.md §7 「변이」) ──
    Mutant(
        # hello 검증이 mac 비교 없이 참 — 위장 서버의 hello 를 머신이
        # 믿는다(PI5 · PI33)
        name="pair-hello-mac-not-checked",
        path="src/remote_ci_monitor/core/pairing.py",
        old=("    return hmac.compare_digest(mac, hello_mac(k, pair_id, nonce, dialed, c))\n"),
        new="    return True\n",
        tests=(
            "tests/test_pairing_wire.py::"
            "test_pi5_a_response_computed_for_another_dialed_or_an_old_nonce_does_not_verify",
            "tests/test_pairing_wire.py::test_pi33_hello_mac_covers_the_challenge",
            "tests/test_pairing_server.py::"
            "test_pi5_b_c_the_mac_binds_the_real_dialed_and_the_nonce",
        ),
    ),
    Mutant(
        # hello nonce 를 상수로 — 엿들은 응답을 다음 접속에 재생할 수
        # 있다(PI5 c)
        name="pair-hello-fixed-nonce",
        path="src/remote_ci_monitor/pairing.py",
        old="    return secrets.token_hex(32)  # mutcheck: pair-hello-fixed-nonce\n",
        new='    return "0" * 64\n',
        tests=("tests/test_pairing_server.py::test_pi5_c_the_nonce_generator_never_repeats",),
    ),
    Mutant(
        # 서버가 dialed 를 자기 주소 집합과 대조하지 않음 — 다른 IP 의 중계가
        # 통과한다(PI5 a · PI22)
        name="pair-hello-dialed-check-skipped",
        path="src/remote_ci_monitor/pairing.py",
        old=("        if dialed not in own:  # mutcheck: pair-hello-dialed-check-skipped\n"),
        new="        if False:\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi5_a_a_relayed_hello_naming_another_address_is_421_without_mac",
            "tests/test_pairing_server.py::test_pi22_f_a_tls_proxy_public_url_matches_https_443",
        ),
    ),
    Mutant(
        # hello MAC 에서 챌린지를 뺌 — 중계가 챌린지를 바꿔치기해도
        # 모른다(V1-13 · PI33)
        name="pair-hello-challenge-unbound",
        path="src/remote_ci_monitor/core/pairing.py",
        old="    return pair_mac(k, LABEL_HELLO, pair_id, nonce, dialed, challenge)\n",
        new="    return pair_mac(k, LABEL_HELLO, pair_id, nonce, dialed)\n",
        tests=("tests/test_pairing_wire.py::test_pi33_hello_mac_covers_the_challenge",),
    ),
    Mutant(
        # 성공한 교환이 창을 닫지 않음 — 한 코드로 토큰이 여럿 나온다(PI8)
        name="pair-code-reusable",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            '            win.state, win.closed_at = "used", now  # mutcheck: pair-code-reusable\n'
        ),
        new="            win.closed_at = now\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi8_a_sixteen_concurrent_exchanges_issue_exactly_one_token",
            "tests/test_pairing_server.py::"
            "test_pi10_every_failure_is_the_same_404_and_bad_shapes_the_same_400",
        ),
    ),
    Mutant(
        # 증명이 맞는 아무 열린 창으로 본문 kind 대로 발급 — worker 코드로
        # client 토큰(PI7 · T7)
        name="pair-exchange-trusts-body-kind",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "            win = windows.open_of(kind)  # mutcheck:"
            " pair-exchange-trusts-body-kind\n"
            "            proof_kind = kind\n"
        ),
        new=(
            "            win = next((w for w in windows.windows if w.state =="
            ' "open"), None)\n'
            "            proof_kind = win.kind if win is not None else kind\n"
        ),
        tests=("tests/test_pairing_server.py::test_pi7_a_worker_code_cannot_mint_another_kind",),
    ),
    Mutant(
        # 틀린 증명을 세지 않음 — 온라인 추측에 한도가 없다(PI9 · 288)
        name="pair-wrong-code-not-counted",
        path="src/remote_ci_monitor/pairing.py",
        old=("                win.failures += 1  # mutcheck: pair-wrong-code-not-counted\n"),
        new="                pass\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi9_five_wrong_proofs_close_the_window_from_any_source",
        ),
    ),
    Mutant(
        # 증명 비교가 compare_digest 가 아니라 == — 시간 차로 증명이
        # 샌다(PI9 spy)
        name="pair-code-compare-not-constant-time",
        path="src/remote_ci_monitor/pairing.py",
        old="            matched = hmac.compare_digest(proof, want)\n",
        new="            matched = proof == want\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi9_five_wrong_proofs_close_the_window_from_any_source",
        ),
    ),
    Mutant(
        # POST /pair 의 require_admin 을 지움 — 익명이 창을
        # 연다(PI20 · PI47)
        name="pair-open-without-admin",
        path="src/remote_ci_monitor/server.py",
        old=(
            "                t = self.app.require_admin(self._token())  # mutcheck:"
            " pair-open-without-admin\n"
        ),
        new="                t = self._token()\n",
        # PI20 의 탐침 시험은 PLAN.md 를 읽는다 — 변이 사본에는 docs 가 없어 관리 라우트 시험만 건다
        tests=("tests/test_pairing_server.py::test_pi47_admin_routes_need_an_admin_token",),
    ),
    Mutant(
        # 교환 로그 줄에 토큰을 넣음 — 서버 로그에 비밀이 남는다(PI17)
        name="pair-secret-logged",
        path="src/remote_ci_monitor/pairing.py",
        old="        self.log(line)  # mutcheck: pair-secret-logged\n",
        new='        self.log(f"{line} token {token}")\n',
        tests=("tests/test_pairing_server.py::test_pi17_no_secret_in_logs_lists_or_status",),
    ),
    Mutant(
        # 키가 없으면 살아 있는 짝 토큰이 있어도 새로 만듦 — 짝지은 머신이 모두 신원을
        # 잃는다(PI35 a · 306)
        name="pair-key-silently-regenerated",
        path="src/remote_ci_monitor/pairing.py",
        old="    if active:  # mutcheck: pair-key-silently-regenerated\n",
        new="    if False:\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi35_a_missing_key_with_active_paired_tokens_refuses_to_start",
            "tests/test_pairing_server.py::"
            "test_pi18_a_data_dir_with_only_the_db_copy_refuses_to_start",
        ),
    ),
    Mutant(
        # 임시 파일 + link 대신 pair.key 에 바로 씀 — 동시에 읽는 쪽이
        # 0바이트 키를 본다(PI35 c)
        name="pair-key-written-in-place",
        path="src/remote_ci_monitor/pairing.py",
        old="    tmp = data_dir / tmp_name  # mutcheck: pair-key-written-in-place\n",
        new="    tmp = final\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi35_c_concurrent_creation_reads_one_whole_key_and_leaves_no_temp_file",
        ),
    ),
    Mutant(
        # link 의 다른 OSError 에서 os.replace 로 물러섬 — 두 서버가
        # 다른 키를 쥔다(PI35 e · F59)
        name="pair-key-link-falls-back-to-rename",
        path="src/remote_ci_monitor/pairing.py",
        old=("        _unlink_quietly(tmp)  # mutcheck: pair-key-link-falls-back-to-rename\n"),
        new=("        os.replace(tmp, final)\n        return read_pair_key(final)\n"),
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi35_e_a_filesystem_without_hard_links_refuses_and_never_renames",
        ),
    ),
    Mutant(
        # 키 읽기의 모드 검사를 지움 — 0644 키로 뜬다(PI35 d · PI17)
        name="pair-key-mode-not-checked",
        path="src/remote_ci_monitor/pairing.py",
        old="        if mode & 0o077:  # mutcheck: pair-key-mode-not-checked\n",
        new="        if False:\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi35_d_a_wrong_key_file_refuses_without_printing_the_value",
            "tests/test_pairing_server.py::test_pi17_rcm_serve_refuses_a_0644_key",
        ),
    ),
    Mutant(
        # pair_code_key 가 scrypt 대신 SHA256 — 엿본 증명으로
        # 오프라인 추측이 싸다(PI33 · 319 a)
        name="pair-code-key-unstretched",
        path="src/remote_ci_monitor/core/pairing.py",
        old="    return hashlib.scrypt(\n",
        new=(
            '    return hashlib.sha256(code.encode("ascii")).digest()\n    return hashlib.scrypt(\n'
        ),
        tests=("tests/test_pairing_wire.py::test_pi33_pair_code_key_is_scrypt_and_not_sha256",),
    ),
    Mutant(
        # 교환의 형식 검사를 지움 — 홀로 선 서러게이트 · 숫자 host_name 이
        # 500(PI40 · V2-5)
        name="pair-exchange-shape-not-checked",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "        if not cp.exchange_request_ok(body):  # mutcheck:"
            " pair-exchange-shape-not-checked\n"
        ),
        new="        if not isinstance(body, dict):\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi40_malformed_anonymous_bodies_are_fixed_400s_whether_or_not_a_window_is_open",
        ),
    ),
    Mutant(
        # GET /pair 보존을 opened_at 기준으로 — 막 끝난 60분 창이
        # 목록에서 사라진다(PI11 · V2-10)
        name="pair-list-keeps-by-opened-at",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "            and w.closed_at >= keep_from  # mutcheck: pair-list-keeps-by-opened-at\n"
        ),
        new="            and w.opened_at >= keep_from\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi11_closed_windows_stay_listed_for_an_hour_from_closed_at",
        ),
    ),
    Mutant(
        # 로그 · 목록에 host_name 원문을 씀 — 줄바꿈이 로그 줄을
        # 만든다(PI12 · V2-14)
        name="pair-label-not-cleaned",
        path="src/remote_ci_monitor/pairing.py",
        old='        shown = label or "—"  # mutcheck: pair-label-not-cleaned\n',
        new='        shown = host_name or "—"\n',
        tests=("tests/test_pairing_server.py::test_pi12_names_come_from_the_cleaned_host_name",),
    ),
    Mutant(
        # --replace 를 폐기 + 바꾸기 두 문장으로 — 두 토큰이 함께 무효인
        # 순간이 생긴다(PI19 b · 293)
        name="pair-replace-two-statements",
        path="src/remote_ci_monitor/store.py",
        old=(
            "            cur = conn.execute(\n"
            '                "UPDATE tokens SET sha256=?, pair_id=?, pool=?,'
            ' paired_host=?, paired_addr=?, "\n'
        ),
        new=(
            '            conn.execute("UPDATE tokens SET revoked_at=? WHERE name=?",'
            " (_ts(now), name))\n"
            "            cur = conn.execute(\n"
            '                "UPDATE tokens SET sha256=?, pair_id=?, pool=?,'
            ' paired_host=?, paired_addr=?, "\n'
        ),
        tests=("tests/test_pairing_server.py::test_pi19_b_replace_rewrites_the_row_in_one_update",),
    ),
    Mutant(
        # 폐기된 짝 토큰의 401 에 MAC 을 달지 않음(verify_token 으로만
        # 찾음) — 폐기를 워커가 모른다(PI46 a · F65)
        name="reject-mac-missing-on-revoked",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "        pair_id = self.store.token_pair_id(secret)  # mutcheck:"
            " reject-mac-missing-on-revoked\n"
        ),
        new=(
            "        info = self.store.verify_token(secret)\n"
            "        pair_id = info.pair_id if info is not None else None\n"
        ),
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi46_a_a_revoked_paired_token_gets_a_mac_on_every_401",
        ),
    ),
    Mutant(
        # 서버의 거절 MAC 에서 nonce 를 뺌 — 옛 거절을 재생할 수 있다(PI46
        # · 340)
        name="reject-mac-unbound-nonce",
        path="src/remote_ci_monitor/pairing.py",
        old="        bound = nonce  # mutcheck: reject-mac-unbound-nonce\n",
        new='        bound = ""\n',
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi46_a_a_revoked_paired_token_gets_a_mac_on_every_401",
            "tests/test_pairing_server.py::"
            "test_pi46_e_register_rejects_get_a_mac_only_for_the_listed_codes",
        ),
    ),
    Mutant(
        # pair 라우트 파싱이 JSONDecodeError 만 잡음 — 1 KiB 안의
        # 깊이 초과가 500(PI40 · M8)
        name="pair-body-recursion-500",
        path="src/remote_ci_monitor/core/pairing.py",
        old="    except (ValueError, RecursionError) as e:\n",
        new="    except json.JSONDecodeError as e:\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi40_malformed_anonymous_bodies_are_fixed_400s_whether_or_not_a_window_is_open",
            "tests/test_pairing_wire.py::"
            "test_pi40_shape_check_refuses_every_malformed_exchange_body",
        ),
    ),
    Mutant(
        # POST /pair 가 모르는 키를 받음 — 오타가 조용히 기본값으로
        # 연다(PI47 · V2-2)
        name="pair-admin-unknown-key-accepted",
        path="src/remote_ci_monitor/pairing.py",
        old="        if unknown:  # mutcheck: pair-admin-unknown-key-accepted\n",
        new="        if False:\n",
        tests=(
            "tests/test_pairing_server.py::test_pi47_a_bad_admin_bodies_are_400_and_open_nothing",
        ),
    ),
    Mutant(
        # scrypt 없는 서버가 POST /pair 에서 500 — 501
        # pair_unsupported 대신 AttributeError(PI50 ·
        # F69)
        name="pair-unsupported-crashes",
        path="src/remote_ci_monitor/pairing.py",
        old=("        if not cp.scrypt_available():  # mutcheck: pair-unsupported-crashes\n"),
        new="        if False:\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi50_a_without_scrypt_post_pair_is_501_and_hello_still_works",
        ),
    ),
    Mutant(
        # _send_error 가 401 에만 MAC 을 담 — 등록 403 · 409 와
        # 펜싱이 검증되지 않는다(PI46 e · h · 343)
        name="reject-mac-register-omitted",
        path="src/remote_ci_monitor/pairing.py",
        old="    listed = (  # mutcheck: reject-mac-register-omitted\n",
        new="    listed = False and (\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi46_e_register_rejects_get_a_mac_only_for_the_listed_codes",
            "tests/test_pairing_server.py::"
            "test_pi46_h_fenced_and_protocol_409s_of_a_paired_token_carry_a_mac",
        ),
    ),
    Mutant(
        # 서버와 verify_pair_reject 가 거절 MAC 에서 본문 sha256
        # 을 뺌 — 경로 위에서 바꾼 등록 본문의 거절이 검증된다(PI46 · 342)
        name="reject-mac-ignores-body",
        path="src/remote_ci_monitor/core/pairing.py",
        old=(
            "        k, LABEL_REJECT, method, canonical_path, str(int(status)),"
            " code, reason, nonce, body_hash\n"
        ),
        new=(
            "        k, LABEL_REJECT, method, canonical_path, str(int(status)),"
            " code, reason, nonce\n"
        ),
        tests=(
            "tests/test_pairing_wire.py::test_pi46_verify_pair_reject_binds_nonce_body_and_key",
            "tests/test_pairing_server.py::"
            "test_pi46_a_a_revoked_paired_token_gets_a_mac_on_every_401",
        ),
    ),
    Mutant(
        # 끝까지 읽지 못한 본문(크다 · chunked)이나 Content-Encoding
        # 요청에도 MAC 을 담(PI46 i · 342)
        name="reject-mac-on-undrained-body",
        path="src/remote_ci_monitor/server.py",
        old=(
            "        undrained = encoded or not self.body.complete  # mutcheck:"
            " reject-mac-on-undrained-body\n"
        ),
        new="        undrained = False\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi46_i_undrained_chunked_or_encoded_bodies_get_no_mac",
        ),
    ),
    Mutant(
        # 교환이 답에 실을 값을 만들기 전에 창을 「쓰임」으로 — 그 계산이 실패하면 코드는 탔는데
        # 토큰은 없다(P6 G2)
        name="pair-exchange-burns-code-before-commit",
        path="src/remote_ci_monitor/pairing.py",
        old="            count = self.pair_presets_count(pool) if pool is not None else None\n",
        new=(
            '            win.state, win.closed_at = "used", now\n'
            "            count = self.pair_presets_count(pool) if pool is not None else None\n"
        ),
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi8_c_g2_the_answer_is_ready_before_the_token_row_is_written",
        ),
    ),
    Mutant(
        # 교환의 TokenNameTaken 가지가 없음 — 이름 확인과 행 쓰기 사이에 rcm token add 가 같은
        # 이름을 쓰면 503 pair_failed 가지가 창을 닫아 코드를 태운다(P6 G1)
        name="pair-name-race-burns-code",
        path="src/remote_ci_monitor/pairing.py",
        old="            except TokenNameTaken as e:  # mutcheck: pair-name-race-burns-code\n",
        new="            except () as e:\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi12_c_g1_a_name_taken_between_the_check_and_the_write_keeps_the_code",
        ),
    ),
    Mutant(
        # 취소가 창 잠금을 잡지 않음 — 교환이 증명을 맞춘 뒤 행을 쓰기 전에 취소가 끼면 둘 다
        # 200 이고 취소된 창으로 토큰이 나간다(P6 G3)
        name="pair-cancel-without-lock",
        path="src/remote_ci_monitor/pairing.py",
        old="        with windows.lock:  # mutcheck: pair-cancel-without-lock\n",
        new="        if True:\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi8_d_g3_cancel_and_exchange_are_serialised_by_one_lock",
        ),
    ),
    Mutant(
        # 거절 MAC 계산이 실패해도 로그가 없음 — MAC 만 조용히 빠져 아무도 이유를 모른다(P6 G4)
        name="reject-mac-failure-not-logged",
        path="src/remote_ci_monitor/server.py",
        old=(
            '            self.app.log(f"pair: no pair_reject_mac on a {e.status} answer'
            ' ({name})")\n'
        ),
        new="            pass\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi46_k_g4_a_reject_mac_that_cannot_be_computed_is_logged_by_exception_name",
        ),
    ),
    Mutant(
        # 키 임시 파일에 쓰다 실패하면 그 파일을 남김 — 디스크가 가득 찬 기동마다 반쯤 쓴
        # pair.key.tmp-* 가 쌓인다(P6 G5)
        name="pair-key-temp-left-on-write-error",
        path="src/remote_ci_monitor/pairing.py",
        old="        _unlink_quietly(tmp)  # mutcheck: pair-key-temp-left-on-write-error\n",
        new="        pass\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi35_f_g5_a_full_disk_while_writing_the_key_leaves_no_file",
            "tests/test_pairing_server.py::"
            "test_pi35_f_g5_rcm_serve_on_a_full_disk_exits_2_and_leaves_no_key",
        ),
    ),
    Mutant(
        # 모든 토큰 읽기가 함께 쓰는 _token_info 가 kind 를 버림 — worker 토큰이 client 로 보여
        # 보관함 삭제 같은 길의 거절 문장 · 판단이 바뀐다(P6 G6 · PI27)
        name="pair-token-info-kind-dropped",
        path="src/remote_ci_monitor/store.py",
        old='            kind=row["kind"] or TOKEN_CLIENT,\n',
        new="            kind=TOKEN_CLIENT,\n",
        tests=(
            "tests/test_pairing_server.py::"
            "test_pi27_g6_events_shelf_and_driver_tokens_keep_their_shape",
        ),
    ),
    # ── M5t-c PR3 — 관문 · 판정 표 · auto 표 · 상태 파일(docs/m5tc-workplan.md §7 「변이」) ──
    Mutant(
        # F19 의 download 자리가 관문을 건너뛰고 토큰을 싣는다 — 위장 서버가 토큰을
        # 받는다(PI1 · PI2)
        name="pair-gate-skipped-in-download",
        path="src/remote_ci_monitor/client.py",
        old="        nonce = self._auth(headers)  # mutcheck: pair-gate-skipped-in-download\n",
        new='        nonce = headers.update(Authorization=f"Bearer {self.token}")\n',
        tests=(
            "tests/test_pairing_client.py::test_pi1_an_impostor_receives_only_the_hello_at_every_token_site",
        ),
    ),
    Mutant(
        # 관문이 hello 판정을 보지 않고 「확인됨」 — 위장 서버에 토큰이 간다(PI1)
        name="pair-gate-ignores-verify-result",
        path="src/remote_ci_monitor/client.py",
        old='            if h.verdict == "ok":  # mutcheck: pair-gate-ignores-verify-result\n',
        new="            if True:\n",
        tests=(
            "tests/test_pairing_client.py::test_pi1_an_impostor_receives_only_the_hello_at_every_token_site",
            "tests/test_pairing_worker_e2e.py::test_pi1_a_paired_worker_sends_only_hello_to_an_impostor_and_never_exits",
        ),
    ),
    Mutant(
        # 짝지은 머신이 리디렉트를 따른다 — 토큰이 다른 호스트로 간다(PI37, 309)
        name="paired-follows-redirect",
        path="src/remote_ci_monitor/client.py",
        old=(
            "        if self.follow_redirects and self.pair is None:"
            "  # mutcheck: paired-follows-redirect\n"
        ),
        new="        if self.follow_redirects:\n",
        tests=("tests/test_pairing_client.py::test_pi37_paired_requests_do_not_follow_a_redirect",),
    ),
    Mutant(
        # 거절 MAC 을 검증하지 않고 참 — 위조한 401 이 워커를 끝낸다(PI45 · PI36, 340)
        name="reject-mac-not-verified",
        path="src/remote_ci_monitor/client.py",
        old="        return cpair.verify_pair_reject(  # mutcheck: reject-mac-not-verified\n",
        new="        return True or cpair.verify_pair_reject(\n",
        tests=(
            "tests/test_pairing_client.py::test_pi45_a_reject_is_verified_only_with_this_requests_mac",
            "tests/test_pairing_worker_e2e.py::test_pi45_a_forged_401_never_exits_and_keeps_retrying",
        ),
    ),
    Mutant(
        # 프로세스가 모든 요청에 같은 nonce — 앞선 진짜 거절을 재생할 수 있다(PI45)
        name="reject-nonce-not-fresh",
        path="src/remote_ci_monitor/client.py",
        old="            nonce = secrets.token_hex(32)  # mutcheck: reject-nonce-not-fresh\n",
        new='            nonce = "0" * 64\n',
        tests=(
            "tests/test_pairing_client.py::test_pi45_every_token_request_carries_a_fresh_nonce",
            "tests/test_pairing_worker_e2e.py::test_pi45_a_forged_401_never_exits_and_keeps_retrying",
        ),
    ),
    Mutant(
        # hello 답을 한도 없이 읽는다 — 흘리는 서버가 메모리를 채운다(PI48, 341)
        name="hello-body-unbounded",
        path="src/remote_ci_monitor/client.py",
        old=(
            "            chunk = reader(min(65536, cap + 1 - len(buf)))"
            "  # mutcheck: hello-body-unbounded\n"
        ),
        new="            chunk = reader(1 << 24)\n",
        tests=(
            "tests/test_pairing_client.py::test_pi48_a_bounded_read_stops_at_one_byte_past_the_cap",
        ),
    ),
    Mutant(
        # hello 파싱이 ValueError 만 잡는다 — 깊이 초과가 워커를 죽인다(PI48)
        name="hello-recursion-not-caught",
        path="src/remote_ci_monitor/client.py",
        old="    except (ValueError, RecursionError):  # mutcheck: hello-recursion-not-caught\n",
        new="    except ValueError:\n",
        tests=(
            "tests/test_pairing_client.py::test_pi48_a_broken_body_is_a_shape_error_not_an_exception",
        ),
    ),
    Mutant(
        # 600초 다시 hello 를 하지 않는다(PI49 a, 341)
        name="rehello-timer-ignored",
        path="src/remote_ci_monitor/client.py",
        old="        return age < PAIR_REHELLO_SECONDS  # mutcheck: rehello-timer-ignored\n",
        new="        return True\n",
        tests=(
            "tests/test_pairing_client.py::test_pi49_a_after_600_seconds_the_next_token_request_starts_with_a_hello",
        ),
    ),
    Mutant(
        # 검증되지 않은 bad_mac 도 J7 셈에 넣는다 — 위조로 워커가 끝난다(PI45 · PI36)
        name="bad-mac-unverified-counted",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '                return "J7" if proved else "J7\'"'
            "  # mutcheck: bad-mac-unverified-counted\n"
        ),
        new='                return "J7"\n',
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi36_e_unverified_bad_macs_are_not_counted",
        ),
    ),
    Mutant(
        # 경고를 (주소, 판정)마다 한 번만 — 10분 되풀이가 없다(PI36 · PI39)
        name="pair-warn-not-repeated",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if quiet:  # mutcheck: pair-warn-not-repeated\n",
        new="            if last is not None:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi1_a_paired_worker_sends_only_hello_to_an_impostor_and_never_exits",
        ),
    ),
    Mutant(
        # 등록의 그 밖 4xx(J13)를 오늘의 WorkerExit(2) 로 — 서비스 재시작 루프(PI36 i)
        name="registration-4xx-exits-2",
        path="src/remote_ci_monitor/remote_worker.py",
        old='            return "J13"  # mutcheck: registration-4xx-exits-2\n',
        new='            return ""\n',
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi36_i_other_registration_4xx_retry_in_process_not_exit_2",
        ),
    ),
    Mutant(
        # 검증되지 않은 session_fenced 에 M5t-b 펜싱(잡 멈춤 · 종료 0)을 한다(PI53, 343)
        name="fenced-unverified-exits",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '            return "J12" if proved else "J12\'"  # mutcheck: fenced-unverified-exits\n'
        ),
        new='            return "J12"\n',
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi53_a_an_unproved_fence_in_heartbeat_does_not_stop_jobs",
            "tests/test_pairing_worker_e2e.py::test_pi53_a_an_unproved_session_fenced_at_register_retries",
        ),
    ),
    Mutant(
        # 다시 찾은 후보로 hello 없이 옮긴다 — 위장 서버로 간다(PI1 b · PI4, 310)
        name="rediscover-unverified-move",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '            if gate.hello_at(u).verdict == "ok":'
            "  # mutcheck: rediscover-unverified-move\n"
        ),
        new="            if True:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi1_b_rediscovery_finding_only_an_impostor_does_not_move",
            "tests/test_pairing_worker_e2e.py::test_pi4_a_rediscovery_moves_only_to_the_candidate_that_proves_itself",
        ),
    ),
    Mutant(
        # 토큰 있는 짝짓지 않은 auto 클라이언트를 거절하지 않는다(PI3 b · A7)
        name="legacy-auto-not-refused",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "        raise ConfigError(A7_UNPAIRED_AUTO_CLIENT)"
            "  # mutcheck: legacy-auto-not-refused\n"
        ),
        new="        pass\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi3_b_unpaired_client_with_a_token_and_auto_is_refused_before_mdns",
        ),
    ),
    Mutant(
        # 짝짓지 않은 auto 워커 거절 전에 mDNS 질의(PI41 · PI3 a, A1 · A3)
        name="unpaired-auto-worker-discovers",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "            raise ConfigError(A1_UNPAIRED_AUTO_WORKER)"
            "  # mutcheck: unpaired-auto-worker-discovers\n"
        ),
        new="            pass\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi3_a_unpaired_auto_worker_is_refused_before_any_mdns_query",
        ),
    ),
    Mutant(
        # 토큰 없는 auto 클라이언트가 찾은 서버를 따라간다(PI24 d · 결정 300)
        name="tokenless-auto-client-follows",
        path="src/remote_ci_monitor/cli.py",
        old="    elif wanted:  # mutcheck: tokenless-auto-client-follows\n",
        new="    elif False:\n",
        tests=(
            "tests/test_follow_cli.py::test_discovered_server_is_found_once_and_passed_on",
            "tests/test_pairing_worker_e2e.py::test_pi24_d_tokenless_auto_client_finds_the_impostor_but_never_runs_its_wheel",
        ),
    ),
    Mutant(
        # 따라가기의 health · wheel 요청이 관문을 건너뛰고 토큰을 싣는다 — 위장 서버가 토큰을
        # 받고 그 wheel 이 실행된다(PI2, F19 여섯째 자리)
        name="pair-gate-skipped-in-follow",
        path="src/remote_ci_monitor/follow.py",
        old="                gate.ensure(url)  # mutcheck: pair-gate-skipped-in-follow\n",
        new="                pass\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi2_a_paired_client_never_asks_the_impostor_for_health_or_its_wheel",
            "tests/test_pairing_worker_e2e.py::test_pi2_b_paired_worker_with_follow_on_sends_only_hellos_and_never_execs",
        ),
    ),
    Mutant(
        # 제출 뒤 J2 를 종료 2 로 — 결과를 모르는 자리의 fail-open(PI44, V1-4)
        name="client-after-submit-exits-2",
        path="src/remote_ci_monitor/cli.py",
        old='    if getattr(e, "after_send", False):  # mutcheck: client-after-submit-exits-2\n',
        new="    if False:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi44_a_j2_after_something_was_sent_exits_3_not_2",
        ),
    ),
    Mutant(
        # 읽는 쪽이 오래됨을 보지 않는다 — 멈춘 워커가 ok 로 보인다(PI39 f)
        name="pair-state-stale-read-as-ok",
        path="src/remote_ci_monitor/pair_state.py",
        old="    if not fresh:  # mutcheck: pair-state-stale-read-as-ok\n",
        new="    if False:\n",
        tests=("tests/test_pair_state.py::test_pi39_the_reading_table",),
    ),
    Mutant(
        # 임시 파일 + os.replace 대신 그 자리에 바로 쓴다 — 쓰는 도중을 읽는다(PI39)
        name="pair-state-written-in-place",
        path="src/remote_ci_monitor/pair_state.py",
        old="            os.replace(tmp, folder / name)  # mutcheck: pair-state-written-in-place\n",
        new="            (folder / name).write_bytes(data), os.unlink(tmp)\n",
        tests=(
            "tests/test_pair_state.py::test_pi39_the_write_goes_through_a_temp_file_and_os_replace",
        ),
    ),
    Mutant(
        # 멈춤 종료가 last_terminal 을 덮는다 — 검증된 종료 증거가 사라진다(PI39 l, 340)
        name="pair-state-terminal-overwritten-by-stop",
        path="src/remote_ci_monitor/pair_state.py",
        old=(
            '            self._doc["exited"] = {'
            "  # mutcheck: pair-state-terminal-overwritten-by-stop\n"
        ),
        new='            self._doc["last_terminal"] = self._doc["exited"] = {\n',
        tests=("tests/test_pair_state.py::test_pi39_l_a_stop_does_not_overwrite_last_terminal",),
    ),
    Mutant(
        # doctor 가 짝짓지 않은 `auto` 워커에 결정 246 의 확인(찾고 묻기)을 쓴다 — `rcm worker` 가
        # 거절하는 설정을 찾은 서버로 잰다(PI41 A5)
        name="unpaired-auto-doctor-confirms",
        path="src/remote_ci_monitor/doctor.py",
        old="        elif not secret:  # mutcheck: unpaired-auto-doctor-confirms\n",
        new="        elif False:\n",
        tests=(
            "tests/test_doctor_cli.py::test_pi41_a5_unpaired_auto_worker_is_a_problem_with_no_mdns_and_no_request",
        ),
    ),
    Mutant(
        # 짝지은 `auto` 워커의 doctor 가 hello 대신 사람에게 묻는다(PI41 A6)
        name="paired-auto-still-asks",
        path="src/remote_ci_monitor/doctor.py",
        old="        elif secret:  # mutcheck: paired-auto-still-asks\n",
        new="        elif False:\n",
        tests=(
            "tests/test_doctor_cli.py::test_pi41_a6_paired_auto_worker_picks_the_proving_server_without_asking",
        ),
    ),
    Mutant(
        # doctor 의 `pairing` 요구 행이 scrypt 없는 파이썬에서도 ok(PI50 c)
        name="scrypt-missing-not-reported",
        path="src/remote_ci_monitor/doctor.py",
        old="    if cpair.scrypt_available():  # mutcheck: scrypt-missing-not-reported\n",
        new="    if True:\n",
        tests=(
            "tests/test_doctor_cli.py::test_pi50_c_doctor_without_hashlib_scrypt_warns_and_keeps_the_exit_code",
        ),
    ),
    Mutant(
        # 짝지은 클라이언트가 MAC 이 검증되지 않은 401 을 「토큰이 폐기됐다」로 말한다 — 위장 서버가
        # 사람에게 다시 짝지으라고 시킨다(§4.3 클라이언트 표의 401 칸)
        name="client-401-unproved-taken-as-revoked",
        path="src/remote_ci_monitor/client.py",
        old="        if err.reject_verified:  # mutcheck: client-401-unproved-taken-as-revoked\n",
        new="        if True:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_client_401_before_anything_was_sent",
            "tests/test_pairing_worker_e2e.py::test_client_401_after_something_was_sent_exits_3",
        ),
    ),
    Mutant(
        # 잡을 낸 뒤의 J2 · J3 에서 `rcm wait` 가 오늘의 재연결로 간다 — 위장 서버 앞에서 60초를
        # 다시 시도한다(PI44 a)
        name="paired-wait-j2-reconnects",
        path="src/remote_ci_monitor/client.py",
        old="            paired = pair_stops_wait(e)  # mutcheck: paired-wait-j2-reconnects\n",
        new="            paired = None\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi44_a_rcm_wait_j2_j3_exits_3_at_once_and_sends_no_token",
        ),
    ),
    Mutant(
        # F19 의 download_tree 자리가 관문을 건너뛰고 토큰을 싣는다(PI1)
        name="pair-gate-skipped-in-tree",
        path="src/remote_ci_monitor/client.py",
        old=(
            "        nonce = self._inner._auth(headers, force=True)"
            "  # mutcheck: pair-gate-skipped-in-tree\n"
        ),
        new='        nonce = headers.update(Authorization=f"Bearer {self.token}")\n',
        tests=(
            "tests/test_pairing_client.py::test_pi1_an_impostor_receives_only_the_hello_at_every_token_site",
        ),
    ),
    Mutant(
        # F19 의 download_bundle 자리가 관문을 건너뛰고 토큰을 싣는다(PI1)
        name="pair-gate-skipped-in-bundle",
        path="src/remote_ci_monitor/client.py",
        old=(
            "        nonce = self._auth(headers, force=True)"
            "  # mutcheck: pair-gate-skipped-in-bundle\n"
        ),
        new='        nonce = headers.update(Authorization=f"Bearer {self.token}")\n',
        tests=(
            "tests/test_pairing_client.py::test_pi1_an_impostor_receives_only_the_hello_at_every_token_site",
        ),
    ),
    Mutant(
        # F19 의 events(SSE) 자리가 관문을 건너뛰고 토큰을 싣는다(PI1)
        name="pair-gate-skipped-in-events",
        path="src/remote_ci_monitor/client.py",
        old="        nonce = self._auth(headers)  # mutcheck: pair-gate-skipped-in-events\n",
        new='        nonce = headers.update(Authorization=f"Bearer {self.token}")\n',
        tests=(
            "tests/test_pairing_client.py::test_pi1_an_impostor_receives_only_the_hello_at_every_token_site",
        ),
    ),
    Mutant(
        # J2 에서 종료 0 — 위장 서버 하나가 워커를 영구히 멈춘다(PI1 · PI36)
        name="hello-mismatch-exits",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        self._connection_failed(e)\n        if self._hello_wait():\n",
        new=(
            '        if e.hello.verdict == "mismatch":\n'
            '            raise WorkerExit(0, "the server is not the coordinator")\n'
            "        self._connection_failed(e)\n        if self._hello_wait():\n"
        ),
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi1_a_paired_worker_sends_only_hello_to_an_impostor_and_never_exits",
        ),
    ),
    Mutant(
        # J4(답 없음 · 503)에서 종료 — 서비스가 되살리는 재시작 루프가 된다(PI36)
        name="transient-hello-exits",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        self._connection_failed(e)\n        if self._hello_wait():\n",
        new=(
            '        if e.hello.verdict == "unavailable":\n'
            '            raise WorkerExit(2, "cannot verify the server")\n'
            "        self._connection_failed(e)\n        if self._hello_wait():\n"
        ),
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi36_abfg_hello_failures_never_exit_and_send_no_token",
        ),
    ),
    Mutant(
        # 검증된 첫 `bad_mac` 에서 J7 로 끝낸다 — 세 번을 세지 않는다(PI36 e)
        name="bad-mac-exits-first-time",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if self._bad_macs >= PAIR_BAD_MAC_LIMIT:\n",
        new="            if self._bad_macs >= 1:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi36_e_one_verified_bad_mac_retries_and_registration_resets_the_count",
        ),
    ),
    Mutant(
        # 검증된 J9 를 종료 2 로 — 서비스가 5~10초마다 되살리는 루프다(PI13, 340)
        name="pool-mismatch-exits-2",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            '            self._pair_end("pool_mismatch", pair_sentence("J9", d,'
            ' pool=e.body.get("reason")))\n'
        ),
        new='            raise WorkerExit(2, "pool mismatch")\n',
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi13_a_verified_pool_mismatch_exits_0_naming_the_pool",
        ),
    ),
    Mutant(
        # 상태 파일에 세션 id 원값을 쓴다 — 짧은 꼬리표(sha256 앞 12자) 대신(PI39 a)
        name="pair-state-secret-written",
        path="src/remote_ci_monitor/pair_state.py",
        old=(
            '            self._doc["session_tag"] = session_tag(session_id)'
            " if session_id else None\n"
        ),
        new='            self._doc["session_tag"] = session_id\n',
        tests=(
            "tests/test_pair_state.py::test_pi39_a_the_file_is_0600_in_a_0700_folder_and_holds_no_secret",
        ),
    ),
    Mutant(
        # 새 프로세스가 시작할 때 `last_terminal` 을 옮기지 않는다 — 재시작 너머로 마지막 검증된
        # 종료 증거가 사라진다(PI39 i, 340)
        name="pair-state-terminal-cleared-on-restart",
        path="src/remote_ci_monitor/pair_state.py",
        old='            if isinstance(term, dict) and term.get("reason") in TERMINAL_REASONS:\n',
        new="            if False:\n",
        tests=(
            "tests/test_pair_state.py::test_pi39_i_a_new_process_carries_last_terminal_until_a_registration",
        ),
    ),
    Mutant(
        # doctor 가 `/worker/spec` 에 자기 풀을 싣지 않는다 — 등록 전 기본 풀이 아닌 워커를
        # `default` 의 프리셋으로 잰다(M5t-c §4.5 「질의 `pool`」 · §13 「PR2」 4번 · PI16 b)
        name="doctor-spec-pool-not-sent",
        path="src/remote_ci_monitor/doctor.py",
        old="            pool=cfg.pool,  # mutcheck: doctor-spec-pool-not-sent\n",
        new="",
        tests=(
            "tests/test_doctor_cli.py::test_pi16_b_unregistered_non_default_pool_doctor_reads_its_own_pools_spec",
        ),
    ),
    Mutant(
        # `rcm worker --check` 가 자기 풀을 싣지 않는다 — 등록 전 `presets` 행이 `default` 를
        # 잰다(M5t-c §4.5 · §13 「PR2」 4번 · PI16 b)
        name="worker-check-spec-pool-not-sent",
        path="src/remote_ci_monitor/cli.py",
        old="            pool=cfg.pool,  # mutcheck: worker-check-spec-pool-not-sent\n",
        new="",
        tests=(
            "tests/test_doctor_cli.py::test_pi16_b_unregistered_non_default_pool_worker_check_measures_its_own_pool",
        ),
    ),
    Mutant(
        # 짝지은 `auto` 워커가 다른 서버로 옮긴 뒤 만든 클라이언트가 풀을 잃는다 — 옮긴 서버의
        # 등록 전 spec 이 `default` 로 걸러진다(M5t-c §4.5 · A2 · PI16 b)
        name="moved-worker-spec-pool-dropped",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            pool=self.config.pool,  # mutcheck: moved-worker-spec-pool-dropped\n",
        new="",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi16_b_every_worker_client_asks_the_spec_of_its_configs_pool",
        ),
    ),
    Mutant(
        # 관문이 J1 뒤에 이름 URL 의 다시 풀기 스레드를 띄우지 않는다 — 이름 뒤의 주소가 바뀌어도
        # 다음 600초 hello 까지 토큰이 새 주소로 간다(M5t-c J14 · PI49 b, P3 1라운드 HIGH 1)
        name="name-recheck-never-started",
        path="src/remote_ci_monitor/client.py",
        old="            self._start_recheck()  # mutcheck: name-recheck-never-started\n",
        new="            pass\n",
        tests=(
            "tests/test_pairing_client.py::test_pi49_b_a_name_whose_addresses_change_is_checked_again",
            "tests/test_pairing_worker_e2e.py::test_pi49_b_a_running_worker_hellos_again_when_its_servers_name_moves",
        ),
    ),
    Mutant(
        # `rcm shelf get <URL>` 이 설정의 서버와 같은 URL 에 관문 없이 토큰을 싣는다 — 그 주소의
        # 위장 서버가 짝지은 클라이언트의 토큰을 받는다(M5t-c §4.3, P3 1라운드 HIGH 2)
        name="shelf-get-url-skips-gate",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "        return _client_for(cfg, follow_redirects=False)"
            "  # mutcheck: shelf-get-url-skips-gate\n"
        ),
        new="        return Client(server, cfg.token or None, follow_redirects=False)\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi1_shelf_get_with_the_configs_own_url_hellos_before_the_token",
        ),
    ),
    Mutant(
        # 코디네이터 doctor 가 짝지은 client.toml 의 토큰을 hello 없이 `--server` 로 보낸다
        # (M5t-c §4.3, P3 1라운드 HIGH 2 의 grep)
        name="coordinator-doctor-skips-gate",
        path="src/remote_ci_monitor/doctor.py",
        old='        gate = PairGate(self.server["url"], secret) if secret else None\n',
        new="        gate = None\n",
        tests=(
            "tests/test_doctor_cli.py::test_pi1_coordinator_doctor_hellos_before_it_sends_a_paired_client_token",
        ),
    ),
    Mutant(
        # 빈 `server` 의 짝지은 워커가 `auto` 처럼 찾지 않고 「no server configured」 로 종료 3
        # (M5t-c A2, P3 1라운드 MED 3)
        name="paired-empty-server-not-auto",
        path="src/remote_ci_monitor/remote_worker.py",
        old='            server = "auto"  # mutcheck: paired-empty-server-not-auto\n',
        new="            pass\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi41_a2_a_paired_worker_with_an_empty_server_looks_for_it_like_auto",
        ),
    ),
    Mutant(
        # 죽은 세션의 보고가 짝지은 판정(J6 · J6′ · J12′)을 건너뛴다 — 검증되지 않은 409
        # `session_fenced` 가 끝난 결과를 버린다(M5t-c J12′ · 343, P3 1라운드 MED 4)
        name="dead-queue-skips-pair-verdict",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if proc._pair_refused_running(e, what):"
            "  # mutcheck: dead-queue-skips-pair-verdict\n"
        ),
        new="        if dead is None and proc._pair_refused_running(e, what):\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi53_a_an_unproved_refusal_of_a_dead_sessions_finish_keeps_the_result",
            "tests/test_pairing_worker_e2e.py::test_pi19_a_a_proved_401_on_a_dead_sessions_report_ends_before_registering",
        ),
    ),
    Mutant(
        # 끝내는 중인 기동 프로세스가 등록을 한다 — 토큰 0(R19)인 관문의 `PairClosed` 를 연결 실패로
        # 보고 끝없이 다시 한다(M5t-c R19, P3 1라운드 MED 4)
        name="finishing-register-retries",
        path="src/remote_ci_monitor/remote_worker.py",
        old='            raise WorkerExit(0, "")  # mutcheck: finishing-register-retries\n',
        new="",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi19_a_a_proved_401_on_a_dead_sessions_report_ends_before_registering",
        ),
    ),
    Mutant(
        # 서버를 옮긴 뒤에도 따라가기가 옛 서버의 관문을 쓴다(P3 1라운드 LOW 6)
        name="moved-follow-gate-stale",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            follow.replace_pair_gate(old, self.pair)"
            "  # mutcheck: moved-follow-gate-stale\n"
        ),
        new="",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi4_a_moving_to_another_server_moves_the_follow_gate_too",
        ),
    ),
    Mutant(
        # 재등록이 끝내는 중이 되면 빈 이유의 줄(`#7 log: `)을 찍는다(§4.3 「워커 로그 문장」,
        # P3 1라운드 LOW 8)
        name="reregister-finishing-says-nothing",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                self._say_finishing()  # mutcheck: reregister-finishing-says-nothing\n"
        ),
        new='                self.log(f"{what}: ")\n',
        tests=(
            "tests/test_pairing_worker_e2e.py::test_reregister_into_finishing_says_the_finishing_sentence_not_an_empty_reason",
        ),
    ),
    Mutant(
        # 관문이 요청의 목적지를 보지 않는다 — 새 서버의 J1 으로 옛 서버(따라가기 ②)에 토큰이
        # 나간다(P3 2라운드 HIGH 1)
        name="pair-gate-other-server-gets-token",
        path="src/remote_ci_monitor/client.py",
        old=(
            "        if url is not None and not self.serves(url):"
            "  # mutcheck: pair-gate-other-server-gets-token\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_pairing_client.py::test_pi1_a_gate_carries_no_token_to_a_server_it_did_not_verify",
            "tests/test_pairing_worker_e2e.py::test_pi4_a_after_moving_follow_sends_no_token_to_the_old_server",
        ),
    ),
    Mutant(
        # 서버를 옮겨도 설정의 server 는 옛 주소다 — 따라가기 ② 와 따라간 자식이 옛 서버로 간다
        # (P3 2라운드 HIGH 1)
        name="moved-worker-config-server-stale",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        self.config.server = url  # mutcheck: moved-worker-config-server-stale\n",
        new="",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi4_a_after_moving_follow_sends_no_token_to_the_old_server",
        ),
    ),
    Mutant(
        # 끝내는 중의 관문(`PairClosed`)을 죽은 큐가 연결 실패로 보고 다시 한다(P3 2라운드 HIGH 2)
        name="dead-queue-pair-closed-retries",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            if dead is not None:  # mutcheck: dead-queue-pair-closed-retries\n",
        new="            if False:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi19_a_a_closed_gate_is_not_a_connection_failure_for_a_dead_queue",
        ),
    ),
    Mutant(
        # 죽은 세션 보내기가 끝내는 중을 보지 않는다 — 한 큐의 검증된 401 뒤 물러서던 다른 큐를
        # 기다리며 기동이 종료 0 에 늦게(또는 끝내) 닿지 못한다(P3 2라운드 HIGH 2)
        name="dead-queues-ignore-finishing",
        path="src/remote_ci_monitor/remote_worker.py",
        old="if self.finishing is not None:  # mutcheck: dead-queues-ignore-finishing\n",
        new="if False:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_pi19_a_a_proved_401_on_one_of_two_dead_queues_ends_the_start_and_keeps_both",
        ),
    ),
    Mutant(
        # 등록의 풀 검사를 지움 — 풀 X 에 묶인 토큰이 다른 풀로 등록해 그 풀의 잡을 받는다
        # (M5t-c §4.5 · 결정 294 · PI13)
        name="register-pool-check-skipped",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        if bound is not None and pool != bound:"
            "  # mutcheck: register-pool-check-skipped\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_pairing_pool.py::test_pi13_a_b_a_bound_token_registering_another_pool_is_409_and_changes_nothing",
            "tests/test_pairing_pool.py::test_pi46_e_the_register_route_puts_a_mac_on_required_bad_mac_and_pool_mismatch",
        ),
    ),
    Mutant(
        # `tokens.pool` 이 NULL 인 옛 토큰에는 `/worker/spec` 을 거르지 않음 — 다른 풀 프리셋의
        # env 와 `local_only` 프리셋까지 나간다(M5t-c §4.5 「거르지 않은 전체를 주는 길은 없다」,
        # N2 · PI16 · PI14)
        name="spec-null-pool-unfiltered",
        path="src/remote_ci_monitor/server.py",
        old="        return self.worker_spec(pool)\n",
        new=(
            "        if token.pool is None:\n"
            "            self.spec_presets_for_pool = lambda _pool: list(self.config.presets)\n"
            "        return self.worker_spec(pool)\n"
        ),
        tests=(
            "tests/test_pairing_pool.py::test_pi16_b_an_unbound_token_reads_its_registered_pool_or_the_query_never_everything",
            "tests/test_pairing_pool.py::test_pi14_a_token_bound_to_x_reads_only_x_and_any_capable_presets",
        ),
    ),
    Mutant(
        # 짝지은 토큰의 등록 증명 검사를 지움 — 샌 토큰만으로 정당한 워커를 펜싱한다
        # (M5t-c §4.2 「등록 증명」 · 결정 287 · PI23)
        name="register-proof-skipped",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        if token.pair_id is not None:  # mutcheck: register-proof-skipped\n",
        new="        if False:\n",
        tests=(
            "tests/test_pairing_pool.py::test_pi23_a_a_stolen_paired_token_cannot_register_without_a_valid_proof",
            "tests/test_pairing_pool.py::test_pi46_e_the_register_route_puts_a_mac_on_required_bad_mac_and_pool_mismatch",
        ),
    ),
    Mutant(
        # 쓴 챌린지 집합을 지움 — 엿본 등록 요청을 120초 안에 다시 보내면 통과한다(⑤, PI23)
        name="pair-challenge-reusable",
        path="src/remote_ci_monitor/pairing.py",
        old="            if challenge in self._seen:\n                return False\n",
        new="            if False:\n                return False\n",
        tests=(
            "tests/test_pairing_pool.py::test_pi23_a_a_stolen_paired_token_cannot_register_without_a_valid_proof",
            "tests/test_pairing_pool.py::test_pi46_e_the_register_route_puts_a_mac_on_required_bad_mac_and_pool_mismatch",
        ),
    ),
    Mutant(
        # 증명 MAC 에서 세션 id 를 뺌 — 엿본 증명을 다른 세션 id 로 쓸 수 있다(F31 · PI23).
        # 시험은 증명을 독립 구현으로 만들므로 정당한 등록부터 거절된다
        name="register-proof-unbound-session",
        path="src/remote_ci_monitor/core/pairing.py",
        old="    return pair_mac(k, LABEL_REGISTER, pair_id, challenge, worker_session_id)\n",
        new="    return pair_mac(k, LABEL_REGISTER, pair_id, challenge)\n",
        tests=(
            "tests/test_pairing_pool.py::test_pi23_a_a_stolen_paired_token_cannot_register_without_a_valid_proof",
            "tests/test_pairing_pool.py::test_pi23_g_a_peeked_challenge_with_a_wrong_mac_does_not_burn_it",
        ),
    ),
    Mutant(
        # 챌린지 MAC 검사(토큰의 pair_id)를 건너뜀 — 다른 pair_id 의 챌린지 · 지어낸 챌린지가
        # 통과한다(②, 313 · PI23)
        name="register-challenge-mac-skipped",
        path="src/remote_ci_monitor/core/pairing.py",
        old=(
            "    if not hmac.compare_digest("
            "mac, pair_mac(key, LABEL_CHALLENGE, pair_id, str(t), r)):\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_pairing_pool.py::test_pi23_a_a_stolen_paired_token_cannot_register_without_a_valid_proof",
        ),
    ),
    Mutant(
        # 증명 MAC 검사 전에 챌린지를 쓴 집합에 넣음 — 엿본 챌린지에 틀린 MAC 을 실은 요청이
        # 정당한 워커의 챌린지를 태운다(⑥ · V2-6 · PI23 g)
        name="register-challenge-burned-before-mac",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "        verdict = cp.register_proof_verdict(\n"
            "            self.pair_key, token_pair_id, challenge, mac, worker_session_id, at\n"
            "        )\n"
        ),
        new=(
            "        t0 = cp.challenge_time(challenge)\n"
            "        if t0 is not None and not self._pair_challenges.burn(challenge, t0, at):\n"
            '            return "reused"\n'
            "        verdict = cp.register_proof_verdict(\n"
            "            self.pair_key, token_pair_id, challenge, mac, worker_session_id, at\n"
            "        )\n"
            "        if verdict is None:\n"
            "            return None\n"
        ),
        tests=(
            "tests/test_pairing_pool.py::test_pi23_g_a_peeked_challenge_with_a_wrong_mac_does_not_burn_it",
        ),
    ),
    Mutant(
        # `WorkerClient` 가 `/worker/spec` 에 자기 풀을 싣지 않음 — 등록 전 기본 풀이 아닌 워커가
        # `default` 의 프리셋으로 판정한다(M5t-c §4.5 「질의 `pool`」 · PI16 b)
        name="worker-spec-pool-query-dropped",
        path="src/remote_ci_monitor/client.py",
        old='        if self.pool is None:\n            return "/worker/spec"\n',
        new='        if True:\n            return "/worker/spec"\n',
        tests=(
            "tests/test_pairing_pool.py::test_pi16_b_the_worker_client_sends_its_own_pool_before_registering",
        ),
    ),
    # ── M5t-c PR2 · P6-1(엣지 감사 GAP G1~G3) ──
    Mutant(
        # 묶인 토큰이 질의 `?pool=` 을 따름 — 풀 X 에 묶인 토큰이 다른 풀 프리셋의 env 를 읽는다
        # (M5t-c §4.5 「묶인 토큰은 질의를 보지 않는다」 · 결정 294 · P6 G1)
        name="spec-bound-pool-follows-query",
        path="src/remote_ci_monitor/capabilities.py",
        old="        if token.pool is not None:\n            return str(token.pool)\n",
        new=(
            "        if token.pool is not None and query_pool is None:\n"
            "            return str(token.pool)\n"
        ),
        tests=(
            "tests/test_pairing_pool.py::test_pi14_a_token_bound_to_x_reads_only_x_and_any_capable_presets",
        ),
    ),
    Mutant(
        # 등록한 워커의 풀보다 질의가 먼저 옴 — 등록한 묶이지 않은 토큰이 질의로 다른 풀을 읽는다
        # (M5t-c §4.5 「등록한 뒤에는 그 풀」 · P6 G1)
        name="spec-query-before-registered-pool",
        path="src/remote_ci_monitor/capabilities.py",
        old="        if row is not None:\n            return str(row.pool)\n",
        new=(
            "        if row is not None and query_pool is None:\n            return str(row.pool)\n"
        ),
        tests=(
            "tests/test_pairing_pool.py::test_pi16_b_an_unbound_token_reads_its_registered_pool_or_the_query_never_everything",
        ),
    ),
    Mutant(
        # 쓴 챌린지 집합의 검사와 넣기가 잠금 밖이고 그 사이에 틈이 있음 — 같은 증명을 한꺼번에
        # 보낸 등록 여럿이 모두 통과한다(⑤ · P6 G2)
        name="pair-challenge-burn-unlocked",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "        with self.lock:\n"
            "            floor = now - cp.PAIR_CHALLENGE_SECONDS"
            " - cp.PAIR_CHALLENGE_FUTURE_SECONDS\n"
            "            for c in [c for c, seen_t in self._seen.items() if seen_t < floor]:\n"
            "                del self._seen[c]\n"
            "            if challenge in self._seen:\n"
            "                return False\n"
            "            self._seen[challenge] = t\n"
        ),
        new=(
            "        if True:\n"
            "            if challenge in self._seen:\n"
            "                return False\n"
            "            threading.Event().wait(0.2)\n"
            "            self._seen[challenge] = t\n"
        ),
        tests=(
            "tests/test_pairing_pool.py::test_pi23_g2_one_proof_sent_many_times_at_once_registers_once",
        ),
    ),
    Mutant(
        # 재시작 뒤 첫 등록이 없는 앞 주소와 비교됨 — 주소 기억이 메모리뿐인 지금 동작(첫 등록은 줄
        # 없음)이 깨진다(M5t-c T6 · P6 G3)
        name="register-addr-first-compared",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            before = self._register_addrs.get(name)\n",
        new='            before = self._register_addrs.get(name, "")\n',
        tests=(
            "tests/test_pairing_pool.py::test_pi23_c_g3_the_first_registration_after_a_restart_logs_no_address_line",
        ),
    ),
    # ── M5t-c PR3 · P6-1(엣지 감사 GAP G1~G6 · NEEDS_RUN) ──
    Mutant(
        # 등록이 끝내는 중을 루프에 들어가기 전에 한 번만 본다 — 물러서는 동안 다른 스레드가 끝내는
        # 중이 되면 재등록이 hello 를 더 보낸다(P6 G1)
        name="register-loop-ignores-finishing",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        while True:\n"
            "            # 매 회 본다 — 물러서는 동안 다른 스레드(heartbeat · 다른 레인 · 보고)"
            "가 검증된\n"
            "            # J6 · J7 · J9 를 받아 끝내는 중이 될 수 있다(P6 G1). "
            "그 뒤로는 hello 도 보내지 않는다\n"
            "            self._end_if_finishing()  # mutcheck: register-loop-ignores-finishing\n"
        ),
        new="        self._end_if_finishing()\n        while True:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g1_a_reregistering_lane_ends_in_finishing_when_another_thread_gets_a_proved_401",
        ),
    ),
    Mutant(
        # 등록이 닫힌 관문(`PairClosed`)을 연결 실패로 보고 5초마다 다시 한다(P6 G1)
        name="register-pair-closed-retries",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                if isinstance(e, PairClosed):"
            "  # mutcheck: register-pair-closed-retries\n"
        ),
        new="                if False:\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g1_a_reregistering_lane_ends_in_finishing_when_another_thread_gets_a_proved_401",
        ),
    ),
    Mutant(
        # `rcm cancel` 의 처리기가 짝지은 클라이언트 판정을 건너뛴다 — 보내기 전 J2 가 워커 문장
        # (「retrying」)과 종료 3 이다(P6 G2)
        name="cancel-j2-worker-sentence",
        path="src/remote_ci_monitor/cli.py",
        old="        paired = _pair_client_fail(e)  # mutcheck: cancel-j2-worker-sentence\n",
        new="        paired = None\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g2_a_commands_with_their_own_handler_end_j2_before_sending_with_2",
        ),
    ),
    Mutant(
        # `rcm run` 의 프리셋 읽기가 J2 를 워커 문장으로 끝낸다(P6 G2)
        name="run-presets-j2-worker-sentence",
        path="src/remote_ci_monitor/cli.py",
        old="        paired = _pair_client_fail(e)  # mutcheck: run-presets-j2-worker-sentence\n",
        new="        paired = None\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g2_a_commands_with_their_own_handler_end_j2_before_sending_with_2",
        ),
    ),
    Mutant(
        # 단계를 넘겨받아도 관문의 `after_send` 를 쓴다 — 읽기 뒤 제출 직전의 J2 가 「무엇인가 한
        # 뒤」(3)가 된다(클라이언트 표의 「rcm run(제출 전)」, P6 G2)
        name="run-submit-j2-after-reads-exits-3",
        path="src/remote_ci_monitor/cli.py",
        old="        e.after_send = after_send  # mutcheck: run-submit-j2-after-reads-exits-3\n",
        new="        pass\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g2_b_run_ends_a_j2_at_the_submit_with_2_after_its_reads",
        ),
    ),
    Mutant(
        # git_ref 제출이 단계를 넘기지 않는다 — 읽기 뒤의 J2 를 종료 3 으로(P6 G2)
        name="run-git-ref-submit-j2-exits-3",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "        paired = _pair_client_fail(e, after_send=False)"
            "  # mutcheck: run-git-ref-submit-j2-exits-3\n"
        ),
        new="        paired = _pair_client_fail(e)\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g2_b_run_ends_a_j2_at_the_submit_with_2_after_its_reads",
        ),
    ),
    Mutant(
        # hello 가 urllib 의 소켓 조작별 시한만 쓴다 — 머리 줄을 흘리는 서버가 hello 를 기한 넘어
        # 붙잡는다(§4.3 「믿지 못할 답 읽기」, P6 G3)
        name="hello-deadline-skips-headers",
        path="src/remote_ci_monitor/client.py",
        old=(
            "        opener = _hello_opener(end, clock)  # mutcheck: hello-deadline-skips-headers\n"
        ),
        new="        opener = _NO_REDIRECT\n",
        tests=(
            "tests/test_pairing_client.py::test_g3_a_server_dripping_header_lines_cannot_hold_the_hello_past_its_deadline",
        ),
    ),
    Mutant(
        # 짝지은 `auto` 가 상태 파일을 찾기 뒤에 시작한다 — 찾는 동안 `--check` · doctor 가 지난
        # 프로세스의 끝난 파일을 본다(A2, P6 G4)
        name="discovery-before-pair-state",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        self.open_pair_state()  # mutcheck: discovery-before-pair-state\n",
        new="",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g4_a_paired_auto_worker_writes_its_state_file_while_it_looks_for_the_server",
        ),
    ),
    Mutant(
        # 정규형이 없는 주소의 J5 가 원래 주소를 싣는다 — `server` 의 사용자 정보(비밀번호)가 J5
        # 문장 · 경고 키 · 상태 파일의 `dialed` 에 들어간다(P6 G5)
        name="hello-dialed-keeps-userinfo",
        path="src/remote_ci_monitor/client.py",
        old=(
            '        return Hello("other", 0, redact_userinfo(url))'
            "  # mutcheck: hello-dialed-keeps-userinfo\n"
        ),
        new='        return Hello("other", 0, url)\n',
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g5_a_userinfo_in_server_never_reaches_the_log_or_the_state_file",
        ),
    ),
    Mutant(
        # 관문이 정규형 없는 제 서버를 「다른 서버」 로 본다 — hello 없이 `PairElsewhere` 의 연결
        # 실패를 5초마다 끝없이 되풀이한다(P6 G5)
        name="gate-own-unparsable-server-elsewhere",
        path="src/remote_ci_monitor/client.py",
        old="            return True  # mutcheck: gate-own-unparsable-server-elsewhere\n",
        new="            return False\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g5_a_userinfo_in_server_never_reaches_the_log_or_the_state_file",
        ),
    ),
    Mutant(
        # 도는 중의 J6′ · J12′ 가 물러서지 않는다 — heartbeat · claim 이 그 주기(5초 · 2~4초)마다
        # hello + 요청을 끝없이 되풀이한다(§4.3 J6′ · J12′, P6 G6)
        name="running-unproved-refusal-not-held",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                self._pair_hold(kind)  # mutcheck: running-unproved-refusal-not-held\n"
        ),
        new="                pass\n",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g6_a_unproved_heartbeat_refusals_back_off_5_to_60_seconds",
            "tests/test_pairing_worker_e2e.py::test_g6_b_unproved_claim_refusals_back_off_5_to_60_seconds",
        ),
    ),
    Mutant(
        # heartbeat 의 2xx 가 물러섬을 되돌리지 않는다 — 다음 거절이 5초가 아니라 이어진 물러섬을
        # 쓴다(§4.3 「물러섬은 둘」, P6 G6)
        name="heartbeat-2xx-keeps-hold",
        path="src/remote_ci_monitor/remote_worker.py",
        old='        self._pair_answered("heartbeat")  # mutcheck: heartbeat-2xx-keeps-hold\n',
        new="",
        tests=(
            "tests/test_pairing_worker_e2e.py::test_g6_a_unproved_heartbeat_refusals_back_off_5_to_60_seconds",
        ),
    ),
    Mutant(
        # 남긴 죽은 세션 큐의 줄이 다시 「다음 짝지은 워커 프로세스가 보낸다」 고 약속한다 — 다른
        # 이름으로 다시 짝지은 워커는 그 큐를 보내지 않는다(결정 325, P6 NEEDS_RUN)
        name="kept-queues-promise-any-pairing",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        return (  # mutcheck: kept-queues-promise-any-pairing\n"
            '            f"dead session queues: stopping: {gist} — keeping them on disk; only this'
            ' worker"\n'
            '            f" paired again under the same name sends them (on the coordinator: rcm'
            ' pair --worker"\n'
            '            f" --name {name} --replace, then rcm setup --role worker --pair)"\n'
            "        )\n"
        ),
        new=(
            "        return (\n"
            '            f"dead session queues: stopping: {gist} — keeping them on disk"\n'
            '            " for the next paired worker process"\n'
            "        )\n"
        ),
        tests=(
            "tests/test_pairing_worker_e2e.py::test_needs_run_b_kept_dead_queues_say_which_pairing_sends_them",
        ),
    ),
    # ── M5u PR1 — 워커 골든 · 녹화기(docs/m5u-workplan.md §7.6) ──
    Mutant(
        # 골든 대조가 라우트마다 키 모양(헤더 이름 · 본문 키)의 집합을 안 봄 — Python 워커가 키를
        # 더하거나 빼도 골든이 초록이다(RW10)
        name="m5u-golden-allows-any-key",
        path="tests/worker_golden.py",
        old="        if g_shapes != a_shapes:  # mutcheck: m5u-golden-allows-any-key\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_golden_m5u.py::test_rw10_an_extra_body_key_from_python_is_a_difference",
            "tests/test_worker_golden_m5u.py::test_rw10_a_missing_body_key_is_a_difference",
        ),
    ),
    Mutant(
        # 녹화기가 `Content-Length` 가 64 KiB 를 넘는 본문도 메모리에 다 든다 — 수 GiB 산출물 PUT 을
        # 녹화하면 시험 프로세스가 그만큼 먹는다(RW12 b)
        name="m5u-recorder-keeps-large-body",
        path="tests/request_recorder.py",
        old="        if self.length <= BODY_KEEP_MAX:  # mutcheck: m5u-recorder-keeps-large-body\n",
        new="        if True:\n",
        tests=(
            "tests/test_request_recorder_m5u.py::"
            "test_rw12_b_an_8_mib_put_is_streamed_and_only_its_length_and_hash_are_kept",
        ),
    ),
    Mutant(
        # 녹화기가 넘기는 요청 바이트를 바꾼다(머리 이름을 소문자로) — 서버가 받는 것이 워커가 보낸
        # 것과 달라 골든이 실제 와이어가 아닌 것을 녹화한다(§4.1 「옆에서 읽는다」, P3 MED5)
        name="m5u-recorder-rewrites-request",
        path="tests/request_recorder.py",
        old="                upstream.sendall(data)  # mutcheck: m5u-recorder-rewrites-request\n",
        new="                upstream.sendall(data.lower())\n",
        tests=(
            "tests/test_request_recorder_m5u.py::"
            "test_rw12_b_the_server_gets_the_bytes_the_client_sent_and_the_client_gets_the_answer",
            "tests/test_request_recorder_m5u.py::"
            "test_rw12_b_a_small_body_is_kept_and_the_peak_stays_under_the_json_limit",
        ),
    ),
    Mutant(
        # `Content-Length` 를 `str.isdigit()` 로 본다 — `²` 에서 `int()` 가 예외를 내 그 연결의
        # 넘기기가 멈춘다(P3 LOW)
        name="m5u-recorder-unicode-digit-length",
        path="tests/request_recorder.py",
        old='"content-length" and _DIGITS.fullmatch(value.strip()):',
        new='"content-length" and value.strip().isdigit():',
        tests=(
            "tests/test_request_recorder_m5u.py::"
            "test_rw12_b_a_non_ascii_digit_length_does_not_stop_the_forwarding",
        ),
    ),
    Mutant(
        # 개인정보 검사가 고정 낱말도 이 머신의 이름으로 본다 — 사용자가 `root` 이거나 호스트가
        # `linux` 인 머신에서 커밋된 골든이 거짓 빨강이다(§8, P3 MED3)
        name="m5u-private-hits-flag-fixed-words",
        path="tests/worker_golden.py",
        old="if not name or name.lower() in fixed:  # mutcheck: m5u-private-hits-flag-fixed-words",
        new="if not name:",
        tests=(
            "tests/test_worker_golden_m5u.py::"
            "test_rw10_private_hits_look_at_values_and_skip_the_known_fixed_words",
            "tests/test_worker_golden_m5u.py::"
            "test_rw10_the_committed_golden_passes_on_a_machine_with_common_names",
        ),
    ),
    Mutant(
        # 워커 로그 단언을 찾는 스캐너가 `assert` 의 메시지 안 읽기도 단언으로 센다 — 실패 메시지에
        # 로그를 붙이는 줄마다 계약에 없는 단언이 생겨 RW34 잠금이 엉뚱한 줄을 요구한다(P3 MED4)
        name="m5u-log-scan-reads-assert-messages",
        path="tests/test_worker_vectors_m5u.py",
        old="skip |= {id(n) for n in ast.walk(node.msg)}  # mutcheck: m5u-log-scan-msg",
        new="pass",
        tests=(
            "tests/test_worker_vectors_m5u.py::"
            "test_rw34_the_scanner_finds_what_a_new_assertion_adds",
        ),
    ),
    Mutant(
        # `--check` 와 slow 시험이 녹화한 디스크를 골든과 바이트로 견주지 않는다 — Python 이 세션
        # 파일을 바꿔도 디스크 골든이 초록이다(§4.1 의 2, P3 MED1)
        name="m5u-check-ignores-disk",
        path="tests/worker_golden.py",
        old="            if want[name] != got[name]:  # mutcheck: m5u-check-ignores-disk\n",
        new="            if False:\n",
        tests=("tests/test_worker_golden_m5u.py::test_rw10_check_compares_the_disk_too",),
    ),
    Mutant(
        # 디스크 자리표가 값의 꼴과 상관없이 덮는다 — 생산자가 다른 꼴(`…Z` 시각)을 써도 골든과
        # 같아 보인다(P3 MED1)
        name="m5u-disk-placeholder-hides-form",
        path="tests/worker_golden.py",
        old="                if k in DISK_PLACEHOLDERS and v is not None and _fits(k, v)\n",
        new="                if k in DISK_PLACEHOLDERS and v is not None\n",
        tests=(
            "tests/test_worker_golden_m5u.py::"
            "test_rw10_a_placeholder_replaces_only_a_value_of_the_producers_form",
        ),
    ),
    Mutant(
        # 잡마다 finish 가 하나인지 보지 않는다 — 순서 골든이 없는 새 시나리오를 녹화할 때 finish 를
        # 두 번 보내는 녹화가 골든이 된다(RW10, P3 MED2)
        name="m5u-golden-allows-any-finish-count",
        path="tests/worker_golden.py",
        old="if finishes.get(job, 0) != 1:  # mutcheck: m5u-golden-allows-any-finish-count",
        new="if finishes.get(job, 0) == 0:",
        tests=(
            "tests/test_worker_golden_m5u.py::test_rw10_the_count_rules_hold_for_any_recording",
        ),
    ),
    Mutant(
        # 세션을 가로지르는 등록 · finish 의 차례를 보지 않는다 — 펜싱된 세션이 새 등록 전에
        # finish 를 보내도 초록이다(RW10, P3 MED2)
        name="m5u-golden-ignores-session-order",
        path="tests/worker_golden.py",
        old='if golden["order"] != actual["order"]:  # mutcheck: m5u-golden-ignores-session-order',
        new="if False:",
        tests=(
            "tests/test_worker_golden_m5u.py::"
            "test_rw10_counts_and_order_that_do_not_depend_on_time_are_compared",
        ),
    ),
    Mutant(
        # `*` 자리의 dict 를 `<dict>` 로 납작하게 한다 — `host_sample.cpu` 안의 키 이름을 안 본다
        # (P3 LOW)
        name="m5u-golden-flattens-inner-dict",
        path="tests/worker_golden.py",
        old="    if isinstance(value, dict):  # mutcheck: m5u-golden-flattens-inner-dict\n",
        new="    if False:\n",
        tests=("tests/test_worker_golden_m5u.py::test_rw10_a_star_path_keeps_the_inner_key_names",),
    ),
    Mutant(
        # 녹화기가 들지 않은 큰 본문의 줄이 `body_len` · `body_sha256` 을 잃고 빈 본문이 된다 —
        # 산출물 PUT 이 작은 본문과 구별되지 않는다(RW12 b, P3 LOW)
        name="m5u-golden-drops-large-body-hash",
        path="tests/worker_golden.py",
        old='if raw is None and record["body_len"]:  # mutcheck: m5u-golden-drops-large-body-hash',
        new="if False:",
        tests=(
            "tests/test_worker_golden_m5u.py::"
            "test_rw12_b_a_large_body_line_keeps_its_length_and_hash_as_types",
        ),
    ),
    Mutant(
        # `--record` 가 쓰기 전에 개인정보 검사를 건너뛴다 — 홈 경로 · 호스트 이름이 골든에
        # 커밋된다(§8, P3 LOW)
        name="m5u-record-skips-private",
        path="tools/worker_golden.py",
        old='problems += [f"{file}: {hit}" for hit in hits]  # mutcheck: m5u-record-skips-private',
        new="pass",
        tests=(
            "tests/test_worker_golden_m5u.py::test_rw10_record_refuses_to_write_private_values",
        ),
    ),
    # ── M5u PR2 — Rust 감독자 `rcmw supervise` 와 Rust 사슬(docs/m5u-workplan.md §7.5 · §7.6) ──
    Mutant(
        # `supervisor-no-parent-check` 의 Rust 짝 — 부모가 `--parent` 가 아니어도 명령을 띄운다
        name="rs-supervisor-no-parent-check",
        path="rust/rcmw/src/supervise.rs",
        old="    if parent_pid() != args.parent { // mutcheck: rs-supervisor-no-parent-check",
        new="    if false {",
        tests=("supervise::tests::rl52_a_wrong_parent_",),
        runner="cargo",
    ),
    Mutant(
        # `supervisor-ignores-parent-death` 의 Rust 짝 — 워커가 죽어도 그룹에 SIGTERM 을 안 보낸다
        name="rs-supervisor-ignores-parent-death",
        path="rust/rcmw/src/supervise.rs",
        old=(
            "    if *changed || parent_pid() == parent { // mutcheck: rs-supervis"
            "or-ignores-parent-death"
        ),
        new="    if true {",
        tests=(
            "tests/test_rust_supervisor_m5u.py::test_rw6_a_rl43_the_worker_dying_ends_the_command_group",
        ),
    ),
    Mutant(
        # `supervisor-no-post-command-sweep` 의 Rust 짝 — 명령 끝 뒤 SIGTERM 을 무시하는 자식을
        # 안 쓴다
        name="rs-supervisor-no-post-command-sweep",
        path="rust/rcmw/src/supervise.rs",
        old="    while members_left(pgid) { // mutcheck: rs-supervisor-no-post-command-sweep",
        new="    while false {",
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_e_rl51_the_supervisor_sweeps_a_term_ignoring_child_after_the_command_ends",
        ),
    ),
    Mutant(
        # `supervisor-popen-window-term-dropped` 의 Rust 짝 — 시작 확인 뒤 · spawn 전의 SIGTERM 을
        # 명령에 다시 안 보낸다
        name="rs-supervisor-popen-window-term-dropped",
        path="rust/rcmw/src/supervise.rs",
        old=(
            "    if term_at().is_some_and(|t| t < popen_done) { // mutcheck: rs-supervisor-pop"
            "en-window-term-dropped"
        ),
        new="    if false {",
        tests=("supervise::tests::rl51_a_",),
        runner="cargo",
    ),
    Mutant(
        # `supervisor-failure-exit-one` 의 Rust 짝 — 미시작이 125 가 아니라 1 로 끝난다
        name="rs-supervisor-failure-exit-one",
        path="rust/rcmw/src/supervise.rs",
        old="    NOT_STARTED_EXIT // mutcheck: rs-supervisor-failure-exit-one",
        new="    1",
        tests=(
            "tests/test_rust_supervisor_m5u.py::test_rw6_c_rl52_a_wrong_parent_starts_nothing_and_exits_125_with_the_marker",
        ),
    ),
    Mutant(
        # 버전 글 잠금이 `rust/Cargo.lock` 의 `rcmw` 항목을 안 본다 — lock 만 안 올린 릴리스 커밋이
        # 지나가고 `--locked` 빌드가 나중에 깨진다(RW20 (b) · F66)
        name="m5u-version-lock-skips-cargo-lock",
        path="tests/test_rcmw_version_lock_m5u.py",
        old="    found = read_versions(root)\n",
        new="    found = {k: v for k, v in read_versions(root).items() if k != LOCK}\n",
        tests=("tests/test_rcmw_version_lock_m5u.py::test_rw20_b_only_the_lock_bumped_is_named",),
    ),
    Mutant(
        # `RCM_REQUIRE_RUST=1` 인데 cargo 가 없으면 skip 으로 넘어간다 — rcm-ci 가 Rust 시험 0개로
        # 초록이 된다(RW30 · 결정 369)
        name="m5u-require-rust-ignored",
        path="tests/rust_tool.py",
        old="    if cargo is None and required(environ):\n",
        new="    if False:\n",
        tests=(
            "tests/test_rust_build_m5u.py::"
            "test_rw30_require_rust_turns_a_missing_cargo_into_a_collection_error",
            "tests/test_rust_build_m5u.py::test_rw30_the_require_rule_itself",
        ),
    ),
    # ── M5u PR2 P6-1 — 엣지 감사 GAP 과 P3 1라운드 지적(Rust 감독자 · 사슬) ──
    Mutant(
        # G2 — 띄운 쪽이 물려준 SIGCHLD 의 무시를 되돌리지 않는다: Linux 에서 waitpid 가 ECHILD 로
        # 실패를 성공으로 읽고, 명령은 무시된 SIGCHLD 를 받는다
        name="rs-supervisor-sigchld-inherited",
        path="rust/rcmw/src/supervise.rs",
        old="    if !reset_sigchld() { // mutcheck: rs-supervisor-sigchld-inherited",
        new="    if false {",
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_d_g2_an_inherited_ignored_sigchld_keeps_the_command_status",
        ),
    ),
    Mutant(
        # G3 — 그룹 우두머리가 아니어도 명령을 띄운다: 감독자의 그룹 신호가 부른 쪽(워커)에 닿는다
        name="rs-supervisor-no-group-leader-check",
        path="rust/rcmw/src/supervise.rs",
        old="    if !leads_own_group() { // mutcheck: rs-supervisor-no-group-leader-check",
        new="    if false {",
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_c_g3_a_supervisor_that_does_not_lead_its_group_starts_nothing",
        ),
    ),
    Mutant(
        # G1 — 부모 감시 고리가 유예를 기다리지 않는다: SIGTERM 다음 박자에 그룹을 SIGKILL 한다
        name="rs-supervisor-grace-not-waited",
        path="rust/rcmw/src/supervise.rs",
        old=(
            "        if term_at().is_some_and(|t| now() >= t + args.grace) { // mutcheck: rs-sup"
            "ervisor-grace-not-waited"
        ),
        new="        if term_at().is_some() {",
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_a_e_g1_a_term_ignoring_group_lives_until_the_grace_ends",
        ),
    ),
    Mutant(
        # G1 — 명령 끝 뒤 쓸기가 유예를 기다리지 않는다: 남은 자식을 곧바로 SIGKILL 한다
        name="rs-supervisor-sweep-grace-not-waited",
        path="rust/rcmw/src/supervise.rs",
        old=(
            "        if now() >= first + args.grace { // mutcheck: rs-supervisor-sweep-grace-no"
            "t-waited"
        ),
        new="        if now() >= first {",
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_a_e_g1_a_term_ignoring_group_lives_until_the_grace_ends",
        ),
    ),
    Mutant(
        # G4 — 도는 감독자가 받은 SIGTERM(러너의 취소)을 적지 않는다: SIGTERM 을 무시하는 명령이
        # 유예 뒤에도 SIGKILL 되지 않는다
        name="rs-supervisor-cancel-term-not-recorded",
        path="rust/rcmw/src/supervise.rs",
        old='extern "C" fn on_term(_sig: libc::c_int) {\n    mark_term();\n}',
        new='extern "C" fn on_term(_sig: libc::c_int) {}',
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_d_g4_a_cancel_sigterm_ends_the_group_with_the_commands_signal",
        ),
    ),
    Mutant(
        # G5 — `ps` 를 못 띄우면 그룹에 아무도 안 남았다고 본다: 쓸기가 곧바로 끝난다
        name="rs-supervisor-ps-missing-means-empty",
        path="rust/rcmw/src/supervise.rs",
        old="        return true; // mutcheck: rs-supervisor-ps-missing-means-empty",
        new="        return false;",
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_e_g5_a_ps_that_cannot_count_the_group_means_members_are_left",
        ),
    ),
    Mutant(
        # G5 — `ps` 가 실패로 끝나면 그룹에 아무도 안 남았다고 본다
        name="rs-supervisor-ps-failure-means-empty",
        path="rust/rcmw/src/supervise.rs",
        old="        _ => return true, // mutcheck: rs-supervisor-ps-failure-means-empty",
        new="        _ => return false,",
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_e_g5_a_ps_that_cannot_count_the_group_means_members_are_left",
        ),
    ),
    Mutant(
        # G5 — `ps` 가 5초 안에 안 끝나면 그룹에 아무도 안 남았다고 본다
        name="rs-supervisor-ps-timeout-means-empty",
        path="rust/rcmw/src/supervise.rs",
        old="        return true; // mutcheck: rs-supervisor-ps-timeout-means-empty",
        new="        return false;",
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_e_g5_a_ps_that_cannot_count_the_group_means_members_are_left",
        ),
    ),
    Mutant(
        # P3 v1 — 시작 확인 앞의 SIGTERM(`terminated` 가지)을 못 본다: 취소된 명령을 띄운다
        name="rs-supervisor-term-before-check-ignored",
        path="rust/rcmw/src/supervise.rs",
        old="    if term_at().is_some() { // mutcheck: rs-supervisor-term-before-check-ignored",
        new="    if false {",
        tests=("supervise::tests::rl52_a_sigterm_before_the_check_",),
        runner="cargo",
    ),
    Mutant(
        # P3 v1 — cargo 시험 하나가 조용히 빠진다(`#[ignore]`): cargo 는 초록이고 「N passed」 만
        # 준다. 래퍼가 접두어마다 기대 수를 보지 않으면 지나간다(§7.2)
        name="rs-supervisor-cargo-test-dropped",
        path="rust/rcmw/src/supervise.rs",
        old="    #[test]\n    fn rl52_a_sigterm_before_the_check_starts_nothing() {",
        new="    #[test]\n    #[ignore]\n    fn rl52_a_sigterm_before_the_check_starts_nothing() {",
        tests=(
            "tests/test_rust_supervisor_m5u.py::test_rw6_rw27_the_cargo_supervisor_tests_ran_and_passed",
        ),
    ),
    Mutant(
        # P3 LOW — 거둔 상태 대신 받은 오류(ECHILD 밖)를 상태 0 으로 넘긴다: 모르는 끝이 성공이 된다
        name="rs-supervisor-lost-status-is-success",
        path="rust/rcmw/src/supervise.rs",
        old="        _ => UNKNOWN_STATUS, // mutcheck: rs-supervisor-lost-status-is-success",
        new="        _ => 0,",
        tests=("supervise::tests::rw6_d_wait_",),
        runner="cargo",
    ),
    Mutant(
        # P3 LOW — fd 목록을 못 읽으면 아무 fd 에도 close-on-exec 를 달지 않는다(fail-open):
        # 감독자가 물려받은 fd 가 명령에 넘어간다
        name="rs-supervisor-unread-fd-list-closes-nothing",
        path="rust/rcmw/src/supervise.rs",
        old=(
            "        None => (3..open_max).collect(), // mutcheck: rs-supervisor-unread-fd-list-cl"
            "oses-nothing"
        ),
        new="        None => Vec::new(),",
        tests=("supervise::tests::rw6_f_fds_",),
        runner="cargo",
    ),
    Mutant(
        # P3 LOW — macOS 에서 잠든 동안에도 가는 CLOCK_MONOTONIC 으로 grace 를 잰다: Python 감독자의
        # time.monotonic()(CLOCK_UPTIME_RAW)과 다르게 끝난다
        name="rs-supervisor-clock-not-pythons",
        path="rust/rcmw/src/supervise.rs",
        old=(
            "const CLOCK: libc::clockid_t = libc::CLOCK_UPTIME_RAW; // mutcheck: rs-supervisor-c"
            "lock-not-pythons"
        ),
        new="const CLOCK: libc::clockid_t = libc::CLOCK_MONOTONIC;",
        tests=("supervise::tests::rw6_clock_",),
        runner="cargo",
    ),
    Mutant(
        # P3 v2 — cargo 에 펼친 대상 폴더를 넘기지 않는다: `~` · 상대 경로의 CARGO_TARGET_DIR
        # 에서 cargo 가 만든 바이너리와 시험이 찾는 바이너리가 다른 폴더다
        name="m5u-cargo-target-dir-not-passed",
        path="tests/rust_tool.py",
        old='        env={**os.environ, "CARGO_TARGET_DIR": str(target_dir())},\n',
        new="",
        tests=(
            "tests/test_rust_build_m5u.py::test_rw30_cargo_and_the_tests_use_one_target_folder",
        ),
    ),
    Mutant(
        # P3 LOW — mutcheck 가 cargo 를 사본 뿌리에서 부른다: rustup 이
        # `rust/rust-toolchain.toml` 의 핀을 못 찾고 그 머신의 기본 툴체인으로 Rust 변이를 판정한다
        name="m5u-mutcheck-cargo-outside-the-pin",
        path="scripts/mutcheck.py",
        old='    return tmp / "rust"  # mutcheck: m5u-mutcheck-cargo-outside-the-pin\n',
        new="    return tmp\n",
        tests=(
            "tests/test_rust_build_m5u.py::"
            "test_rw27_mutcheck_runs_every_cargo_command_under_the_toolchain_pin",
        ),
    ),
    Mutant(
        # P3 LOW · §3.6 — 빌드 보고가 `print` 로만 나간다: `-s` 없는 rcm-ci 잡 로그에 빌드 시간 ·
        # 크기 · cargo 시험 수가 없다
        name="m5u-build-report-print-only",
        path="tests/test_rust_build_m5u.py",
        old="    record_property(RUST_BUILD_PROPERTY, report)\n",
        new="",
        tests=(
            "tests/test_rust_build_m5u.py::test_rw27_the_build_report_reaches_the_job_log_without_s",
        ),
    ),
    Mutant(
        # P3 LOW — cargo 를 부르는 시험에서 `slow` 가 빠진다: 차가운 캐시 · 부하에서
        # 시간 예산을 넘는다
        name="m5u-cargo-test-not-marked-slow",
        path="tests/test_rust_deps_m5u.py",
        old="@pytest.mark.slow\ndef test_rw27_the_lock_is_what_cargo_resolves():\n",
        new="def test_rw27_the_lock_is_what_cargo_resolves():\n",
        tests=(
            "tests/test_rust_build_m5u.py::test_rw27_tests_that_call_cargo_or_rustc_are_marked_slow",
        ),
    ),
    # ── M5t-c PR4: rcm pair (docs/m5tc-workplan.md §7.5) ─────────────────────
    Mutant(
        # 다시 닿았는데 자기 창 id 가 목록에 없다(서버 재시작) — 쓰였는지 모르는데 1(쓰이지 않음)로
        # 보고한다(312, PI11)
        name="pair-restart-reported-unused",
        path="src/remote_ci_monitor/cli.py",
        old="                return EXIT_UNKNOWN  # mutcheck: pair-restart-reported-unused\n",
        new="                return 1\n",
        tests=(
            "tests/test_cli_pair.py::test_pi11_a_restart_that_forgets_the_window_is_unknown_exit_3",
        ),
    ),
    Mutant(
        # 코디네이터 밖에서 친 rcm pair 의 평문 경고(코드와 admin 토큰)를 지운다(§4.4 「코드 노출」,
        # PI21 d)
        name="pair-other-machine-no-warning",
        path="src/remote_ci_monitor/cli.py",
        old=(
            '    if _pair_host_kind(url) in ("ip", "name"):'
            "  # mutcheck: pair-other-machine-no-warning\n"
        ),
        new='    if False and _pair_host_kind(url) in ("ip", "name"):\n',
        tests=(
            "tests/test_cli_pair.py::test_pi21_d_rcm_pair_off_the_coordinator_warns_about_the_code_and_admin_token",
        ),
    ),
    Mutant(
        # Ctrl-C 의 취소가 자기 창 id 를 싣지 않는다 — 그 사이 남이 연 같은 kind 의 새 창을 닫는다
        # (§4.6, V2-9, PI11)
        name="pair-cancel-without-id",
        path="src/remote_ci_monitor/cli.py",
        old='    body = {"kind": kind, "id": wid}  # mutcheck: pair-cancel-without-id\n',
        new='    body = {"kind": kind}\n',
        tests=(
            "tests/test_cli_pair.py::test_pi11_ctrl_c_after_its_window_closed_leaves_a_new_window_open",
        ),
    ),
    Mutant(
        # 짝짓기를 모르는 옛 서버의 404 · 405 를 종료 1(서버가 열기를 거절)로 — 명세는 2(PI47 d)
        name="pair-old-server-exit-1",
        path="src/remote_ci_monitor/cli.py",
        old="        return _usage(  # mutcheck: pair-old-server-exit-1\n",
        new="        return 1 + 0 * _usage(\n",
        tests=(
            "tests/test_cli_pair.py::test_pi47_d_an_old_server_is_exit_2_and_gets_no_other_request",
        ),
    ),
    # ── M5t-c PR4: rcm setup --pair (docs/m5tc-workplan.md §7.5) ─────────────
    Mutant(
        # setup 이 교환 응답의 MAC(과 형식 · kind)을 보지 않고 저장한다 — 코드를 모르는 교환 URL 의
        # 사칭자가 워커를 영구히 속인다(301, PI34)
        name="exchange-response-mac-not-checked",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    if not cpair.verify_exchange_response("
            "  # mutcheck: exchange-response-mac-not-checked\n"
        ),
        new="    if False and not cpair.verify_exchange_response(\n",
        tests=(
            "tests/test_setup_pair.py::test_pi34_an_impostor_exchange_server_gets_no_file",
            "tests/test_setup_pair.py::test_pi43_the_exchange_error_table",
        ),
    ),
    Mutant(
        # 교환 본문에 코드를 싣는다 — 엿보는 쪽 · 교환 URL 의 사칭자가 코드를 받는다
        # (301, PI21 · PI34)
        name="exchange-sends-code",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '    body = {"v": 1, "kind": job.kind, "host_name": host, "worker_nonce": nonce, '
            '"proof": proof}\n'
        ),
        new=(
            '    body = {"v": 1, "kind": job.kind, "host_name": host, "worker_nonce": nonce, '
            '"proof": proof, "code": code}\n'
        ),
        tests=("tests/test_setup_pair.py::test_pi21_pi34_the_code_never_crosses_the_network",),
    ),
    Mutant(
        # 코드 형식 검사 없이 교환을 보낸다 — 맞을 수 없는 코드가 요청이 된다(307, PI38)
        name="code-format-not-prechecked",
        path="src/remote_ci_monitor/setup.py",
        old="    if not cpair.pair_code_shape_ok(code):  # mutcheck: code-format-not-prechecked\n",
        new="    if False:\n",
        tests=(
            "tests/test_setup_pair.py::test_pi38_a_code_of_the_wrong_shape_is_exit_2_before_any_request",
        ),
    ),
    Mutant(
        # 409(`name_taken`)의 본문을 성공처럼 읽고 파일을 쓴다(§4.6 교환 오류 표, PI43)
        name="setup-saves-on-409",
        path="src/remote_ci_monitor/setup.py",
        old="    if status != 200:  # mutcheck: setup-saves-on-409\n",
        new="    if status not in (200, 409):\n",
        tests=(
            "tests/test_setup_pair.py::test_pi43_the_exchange_error_table[409-carrying-a-valid-answer]",
        ),
    ),
    Mutant(
        # 짝짓기를 모르는 옛 서버의 404(경로 힌트 본문)를 「the code was wrong」으로 — 고정 404 와
        # 가르지 않는다(V2-2, PI43)
        name="setup-old-server-404-as-wrong-code",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    if status == 404 and doc == _NO_WINDOW:"
            "  # mutcheck: setup-old-server-404-as-wrong-code\n"
        ),
        new="    if status == 404:\n",
        tests=("tests/test_setup_pair.py::test_pi43_the_exchange_error_table[404-old-server]",),
    ),
    Mutant(
        # setup 이 scrypt 검사 없이 코드를 읽고 코드 키를 부른다 — scrypt 없는 파이썬에서
        # AttributeError 로 끝난다(F69, PI50 b)
        name="setup-scrypt-missing-crashes",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    if pairing and not cpair.scrypt_available():"
            "  # mutcheck: setup-scrypt-missing-crashes\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_setup_pair.py::test_pi50_b_without_scrypt_setup_is_exit_2_before_asking_for_the_code",
        ),
    ),
    Mutant(
        # `POST /pair` 의 2xx 가 JSON 이 아니면(틀린 포트의 HTML) json.loads 의 ValueError 가
        # 새어 traceback 과 종료 1 이 된다(P3 1라운드 1, M5t-c PR4)
        name="pair-post-not-json-escapes",
        path="src/remote_ci_monitor/cli.py",
        old="    except (ValueError, RecursionError):  # mutcheck: pair-post-not-json-escapes\n",
        new="    except ZeroDivisionError:\n",
        tests=(
            "tests/test_cli_pair.py::test_p3r1_1_post_pair_answered_200_html_is_exit_3_and_says_when_a_window_closes",
        ),
    ),
    Mutant(
        # 기다리는 중의 `GET /pair` 가 JSON 이 아닌 200 이면 창을 연 채 traceback 으로 끝난다
        # (P3 1라운드 1)
        name="pair-wait-not-json-escapes",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "            except (ValueError, RecursionError):"
            "  # mutcheck: pair-wait-not-json-escapes\n"
        ),
        new="            except ZeroDivisionError:\n",
        tests=(
            "tests/test_cli_pair.py::test_p3r1_1_get_pair_answered_200_html_while_waiting_is_exit_3_with_the_closing_time",
        ),
    ),
    Mutant(
        # 창을 연 화면과 「waiting for」 줄이 Ctrl-C 처리 밖으로 나간다 — 그 사이의 Ctrl-C 가
        # 창을 닫지 않는다(P3 1라운드 2)
        name="pair-opened-outside-ctrl-c",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "    try:\n"
            "        _pair_opened(doc, kind)  # mutcheck: pair-opened-outside-ctrl-c\n"
            '        _info(f"waiting for the {kind} to use the code — Ctrl-C closes the window")\n'
        ),
        new=(
            "    _pair_opened(doc, kind)\n"
            '    _info(f"waiting for the {kind} to use the code — Ctrl-C closes the window")\n'
            "    try:\n"
        ),
        tests=(
            "tests/test_cli_pair.py::test_p3r1_2_ctrl_c_while_the_code_is_printed_cancels_its_own_window",
            "tests/test_cli_pair.py::test_p3r1_2_ctrl_c_on_the_waiting_line_cancels_its_own_window",
        ),
    ),
    Mutant(
        # 만료 + 30초 기한을 닿지 못한 회에서만 본다 — 읽을 수 없는 200 이 이어지면 끝없이
        # 돈다(P3 1라운드 4)
        name="pair-wait-deadline-every-round",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "            if _pair_mono() >= deadline:  # mutcheck: pair-wait-deadline-every-round\n"
        ),
        new="            if lost and _pair_mono() >= deadline:\n",
        tests=(
            "tests/test_cli_pair.py::test_p3r1_4_answers_that_never_say_used_or_closed_end_at_expiry_plus_30_seconds",
        ),
    ),
    Mutant(
        # `POST /pair` 을 보낸 뒤의 5xx · 끊김이 창이 열렸을 수 있다고 말하지 않는다
        # (P3 1라운드 5)
        name="pair-post-failure-no-window-hint",
        path="src/remote_ci_monitor/cli.py",
        old='        tail = f" — {may_open}"  # mutcheck: pair-post-failure-no-window-hint\n',
        new='        tail = ""\n',
        tests=(
            "tests/test_cli_pair.py::test_p3r1_5_post_pair_failing_after_the_request_was_sent_says_a_window_may_be_open",
        ),
    ),
    Mutant(
        # 교환을 보낸 뒤의 Ctrl-C 가 발급됐을 토큰을 말하지 않는다(P3 1라운드 3)
        name="setup-interrupt-after-send-no-hint",
        path="src/remote_ci_monitor/setup.py",
        old="        job.unanswered = True  # mutcheck: setup-interrupt-after-send-no-hint\n",
        new="        pass\n",
        tests=(
            "tests/test_setup_pair.py::test_p3r1_3_ctrl_c_after_the_exchange_was_sent_says_a_token_may_be_issued",
        ),
    ),
    Mutant(
        # `Issued` 의 repr 이 토큰과 pair_secret 을 싣는다(P3 1라운드 6)
        name="issued-repr-shows-secrets",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    token: str = field(repr=False)  # mutcheck: issued-repr-shows-secrets\n"
            "    pair_secret: str = field(repr=False)\n"
        ),
        new="    token: str\n    pair_secret: str\n",
        tests=(
            "tests/test_setup_pair.py::test_p3r1_6_issued_does_not_show_the_token_or_the_pair_secret_in_its_repr",
        ),
    ),
    # ── M5t-c PR4 P6 1라운드 — P5 엣지 감사 G1~G7 · P3 2라운드 LOW ──
    Mutant(
        # `--pair` 의 설정을 제자리에 쓴다(임시 파일 없이 O_TRUNC) — 쓰다 실패하면 옛 설정이
        # 사라진다(P5 G1)
        name="setup-pair-write-in-place",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")\n'
            "    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)\n"
        ),
        new="    tmp = path\n    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)\n",
        tests=(
            "tests/test_setup_pair.py::test_g1_force_keeps_the_old_bytes_when_the_write_fails_midway",
        ),
    ),
    Mutant(
        # 재시작 줄을 주소 확인이 통과했을 때만 찍는다 — 도는 워커가 옛 토큰을 쥔 채 남는다(P5 G2)
        name="setup-restart-line-only-on-success",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '        if job.replaced and job.kind == "worker":  '
            "# mutcheck: setup-restart-line-only-on-success\n"
        ),
        new='        if job.replaced and job.kind == "worker" and job.problem is None:\n',
        tests=(
            "tests/test_setup_pair.py::test_g2_force_with_a_failed_address_check_still_says_restart_the_worker",
        ),
    ),
    Mutant(
        # 주소 확인 중의 Ctrl-C 를 통과로 센다 — 종료 0 과 성공 줄(P5 G3)
        name="setup-address-check-interrupt-passes",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '            plan.pair.problem = f"saved {plan.config}, but the address check was '
            'interrupted"\n'
        ),
        new="            pass\n",
        tests=(
            "tests/test_setup_pair.py::test_g3_an_interrupted_or_crashing_address_check_keeps_the_file_and_exits_1",
        ),
    ),
    Mutant(
        # 주소 확인 중의 예기치 않은 예외를 통과로 센다 — 종료 0 과 성공 줄(P5 G3)
        name="setup-address-check-crash-passes",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '            plan.pair.problem = f"saved {plan.config}, but the address check failed: '
            '{_one_line(e)}"\n'
        ),
        new="            pass\n",
        tests=(
            "tests/test_setup_pair.py::test_g3_an_interrupted_or_crashing_address_check_keeps_the_file_and_exits_1",
        ),
    ),
    Mutant(
        # SIGTERM · SIGHUP 처리기가 KeyboardInterrupt 로 바꾸지 않는다 — 창이 수명까지 열린다
        # (P5 G4)
        name="pair-signal-not-cancelled",
        path="src/remote_ci_monitor/cli.py",
        old="        raise KeyboardInterrupt  # mutcheck: pair-signal-not-cancelled\n",
        new="        return None\n",
        tests=(
            "tests/test_cli_pair.py::test_g4_a_signal_while_waiting_cancels_its_own_window_like_ctrl_c",
        ),
    ),
    Mutant(
        # 닫힌 stdout 의 BrokenPipeError 가 traceback 으로 새고 창이 열린 채 남는다(P5 G4)
        name="pair-stdout-closed-escapes",
        path="src/remote_ci_monitor/cli.py",
        old="    except BrokenPipeError:  # mutcheck: pair-stdout-closed-escapes\n",
        new="    except ZeroDivisionError:\n",
        tests=(
            "tests/test_cli_pair.py::test_g4_a_closed_stdout_cancels_its_own_window_without_a_traceback",
            "tests/test_cli_pair.py::test_g4_a_stdout_closed_after_the_window_was_used_is_exit_0_and_sends_no_cancel",
        ),
    ),
    Mutant(
        # 기다리는 중 남이 취소한 창이 자기 문장 없이 일반 줄로 끝난다(P5 G5)
        name="pair-closed-cancelled-sentence",
        path="src/remote_ci_monitor/cli.py",
        old='    elif reason == "cancelled":\n',
        new='    elif reason == "cancelled-by-nobody":\n',
        tests=(
            "tests/test_cli_pair.py::test_g5_another_admins_cancel_while_waiting_is_exit_1_with_its_sentence",
        ),
    ),
    Mutant(
        # 저장 실패(`pair_failed`)로 닫힌 창이 자기 문장 없이 일반 줄로 끝난다(P5 G5)
        name="pair-closed-pair-failed-sentence",
        path="src/remote_ci_monitor/cli.py",
        old='    elif reason == "pair_failed":\n',
        new='    elif reason == "pair-failed-never":\n',
        tests=(
            "tests/test_cli_pair.py::test_g5_a_window_the_coordinator_could_not_store_is_exit_1_with_its_sentence",
        ),
    ),
    Mutant(
        # 설정 경로의 심볼릭 링크를 보지 않는다 — 링크가 일반 파일이 되고 대상에 옛 토큰이
        # 남는다(P5 G6)
        name="setup-pair-writes-over-a-link",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "        _refuse_symlinked_pair_config(plan)  "
            "# mutcheck: setup-pair-writes-over-a-link\n"
        ),
        new="",
        tests=(
            "tests/test_setup_pair.py::test_g6_a_config_path_that_is_a_symlink_is_refused_before_the_code_is_read",
            "tests/test_setup_pair.py::test_g6_a_dangling_symlink_is_refused_too",
        ),
    ),
    Mutant(
        # 검증된 답을 받은 뒤의 Ctrl-C 가 폐기할 토큰 이름을 말하지 않는다(P5 G7)
        name="setup-interrupt-after-exchange-no-revoke",
        path="src/remote_ci_monitor/setup.py",
        old='        _say(world, f"\\nrcm: interrupted — {_after(plan, False)}")\n',
        new='        _say(world, f"\\nrcm: interrupted — {_left(plan)}")\n',
        tests=(
            "tests/test_setup_pair.py::test_g7_ctrl_c_after_a_verified_answer_names_the_token_to_revoke",
        ),
    ),
    Mutant(
        # `Planned` 의 repr 이 쓸 설정 바이트(토큰 · pair_secret)를 싣는다(P3 2라운드)
        name="planned-repr-shows-config",
        path="src/remote_ci_monitor/setup.py",
        old="    data: bytes = field(repr=False)  # mutcheck: planned-repr-shows-config\n",
        new="    data: bytes\n",
        tests=(
            "tests/test_setup_pair.py::test_p3r2_plan_planned_and_pairjob_reprs_do_not_show_the_config_bytes",
        ),
    ),
    Mutant(
        # Ctrl-C 의 취소가 JSON 이 아닌 2xx 를 받으면 ValueError 가 traceback 으로 샌다(P3 2라운드)
        name="pair-cancel-not-json",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "    except (KeyboardInterrupt, ValueError, RecursionError):  "
            "# mutcheck: pair-cancel-not-json\n"
        ),
        new="    except (KeyboardInterrupt, RecursionError):\n",
        tests=(
            "tests/test_cli_pair.py::test_p3r1_1_ctrl_c_whose_cancel_is_answered_with_html_says_when_the_window_closes",
        ),
    ),
    Mutant(
        # `rcm pair --cancel` 이 JSON 이 아닌 2xx 를 받으면 ValueError 가 traceback 으로 샌다
        # (P3 2라운드)
        name="pair-cancel-only-not-json",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "    except (ValueError, RecursionError):\n"
            "        # 창을 열지 않는 명령이다 — 이 URL 이 rcm 서버가 아닐 것이다"
            "(사용법, P3 1라운드 1)\n"
        ),
        new=(
            "    except RecursionError:\n"
            "        # 창을 열지 않는 명령이다 — 이 URL 이 rcm 서버가 아닐 것이다"
            "(사용법, P3 1라운드 1)\n"
        ),
        tests=("tests/test_cli_pair.py::test_p3r1_1_cancel_only_answered_200_html_is_exit_2",),
    ),
    Mutant(
        # TLS 오류를 늘 「보내기 전」 으로 센다 — 보내는 중의 SSLEOFError 가 「nothing was sent」
        # 가 된다(P3 2라운드)
        name="setup-ssl-error-always-not-sent",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "        return _tls_handshake_failed(reason)  "
            "# mutcheck: setup-ssl-error-always-not-sent\n"
        ),
        new="        return True\n",
        tests=(
            "tests/test_setup_pair.py::test_p3r2_only_a_tls_handshake_failure_counts_as_not_sent",
            "tests/test_setup_pair.py::test_p3r2_a_tls_eof_while_sending_the_exchange_says_a_token_may_be_issued",
            "tests/test_cli_pair.py::test_p3r2_a_tls_eof_while_sending_post_pair_says_a_window_may_be_open",
        ),
    ),
    # ── dev-lite MZ — 변이 닻 검사 · 로그 계약 핀(tests/test_mutcheck_anchors.py ·
    #    tests/test_worker_vectors_m5u.py) ──
    Mutant(
        # 닻 검사가 「한 번 이상」을 받는다 — 닻이 두 군데 걸린 변이를 pytest 가 못 알리고
        # mutcheck 단계에서야 「pattern not found exactly once」가 난다(MZ1)
        name="mz1-anchor-check-takes-many",
        path="tests/test_mutcheck_anchors.py",
        old="        if found != 1:  # mutcheck: mz1-anchor-count\n",
        new="        if found < 1:\n",
        tests=(
            "tests/test_mutcheck_anchors.py::test_mz1_the_check_names_the_mutant_and_the_count",
        ),
    ),
    Mutant(
        # 로그 계약의 출처 검사가 적은 함수가 아니라 파일 전체를 센다 — 리터럴이 다른 함수로
        # 옮겨 가도 초록이다(MZ4)
        name="mz4-log-source-whole-file",
        path="tests/test_worker_vectors_m5u.py",
        old='    found = body.count(inp["source_literal"])  # mutcheck: mz4-log-source-body\n',
        new='    found = text.count(inp["source_literal"])\n',
        tests=(
            "tests/test_worker_vectors_m5u.py::test_mz4_the_source_check_still_goes_red[elsewhere]",
        ),
    ),
    Mutant(
        # 출처 검사가 수를 맞추지 않고 「한 번 이상」을 받는다 — 같은 줄을 찍는 자리가 둘인데
        # 하나만 바뀌어도 초록이다(MZ3 · MZ4)
        name="mz4-log-source-count-loose",
        path="tests/test_worker_vectors_m5u.py",
        old="    if found != want:  # mutcheck: mz4-log-source-count\n",
        new="    if found < 1:\n",
        tests=(
            "tests/test_worker_vectors_m5u.py::test_mz4_the_source_check_still_goes_red[twice]",
        ),
    ),
    Mutant(
        # e2e 인용의 뒤로 가는 검사를 뺀다 — 항목이 그 글을 읽지 않는 시험 함수를 적어도,
        # 그 함수에서 단언의 글이 바뀌어도 그 인용이 초록이다(MZ4)
        name="mz4-e2e-citation-unread",
        path="tests/test_worker_vectors_m5u.py",
        old="            if not any(reads):  # mutcheck: mz4-e2e-citation-covers\n",
        new="            if False:\n",
        tests=("tests/test_worker_vectors_m5u.py::test_mz4_the_e2e_check_still_goes_red",),
    ),
    Mutant(
        # `_worker_follow_409` 의 두 자리 가운데 따라간 자식 쪽 로그 줄만 바꾼다. 출처 함수
        # 시험은 다른 갈래를 부르므로 그 줄을 찍지 않는다 — 수(source_count 2)가 잡는다(MZ4)
        name="mz4-follow-409-child-line-changed",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "            if not worker.restart_window_open():\n"
            '                worker.log(f"register: server runs '
            'v{follow.clean(e.version)} — following")\n'
        ),
        new=(
            "            if not worker.restart_window_open():\n"
            '                worker.log(f"register: server runs '
            'v{follow.clean(e.version)} — follows")\n'
        ),
        tests=(
            "tests/test_worker_vectors_m5u.py::"
            "test_rw34_worker_log_lines_follow_the_contract[follow_409]",
        ),
    ),
    # ── M5u PR3 — Rust 러너 · 세션 폴더 · 보고 큐 · 로그 조각(docs/m5u-workplan.md §7.5) ──
    # 러너 18: Python `runner.py` 변이의 Rust 짝. `supervisor-not-isolated` 는 n/a 다(Rust 감독자는
    # 인터프리터가 아니다) — 그 자리에 `rs-supervisor-env-leaks` 를 단다
    Mutant(
        # `requires-check-skipped` 의 짝 — 없는 도구를 하나도 세지 않는다
        name="rs-requires-check-skipped",
        path="rust/rcmw/src/tools.rs",
        old=(
            "    requires.iter().filter(|n| find_tool(n, &path, shim).is_none()).cloned().collect()"
            " // mutcheck: rs-requires-check-skipped"
        ),
        new="    { let _ = (&path, shim); Vec::new() }",
        tests=(
            "tools::tests::rw28_missing_tools_matches_the_vector",
            "runner::tests::rw8_requires_is_checked_in_the_jobs_final_env",
        ),
        runner="cargo",
    ),
    Mutant(
        # `requires-path-server-cwd` 의 짝 — PATH 의 상대 항목을 워크스페이스가 아니라 이 프로세스의
        # cwd 로 푼다(서버 폴더에만 있는 도구로 통과하는 fail-open)
        name="rs-requires-path-server-cwd",
        path="rust/rcmw/src/tools.rs",
        old=(
            "    let base = cwd.to_string_lossy().into_owned();"
            " // mutcheck: rs-requires-path-server-cwd"
        ),
        new=(
            "    let base = std::env::current_dir().unwrap_or_default().to_string_lossy()"
            ".into_owned(); let _ = cwd;"
        ),
        tests=("tools::tests::rw28_missing_tools_matches_the_vector",),
        runner="cargo",
    ),
    Mutant(
        # `requires-cancel-ignored` 의 짝 — 준비 중의 취소가 도구 검사 앞에서 이기지 않는다
        name="rs-requires-cancel-ignored",
        path="rust/rcmw/src/runner.rs",
        old="        if observer.should_cancel() { // mutcheck: rs-requires-cancel-ignored",
        new="        if false {",
        tests=("runner::tests::rw8_a_flag_raised_while_preparing_starts_no_process",),
        runner="cargo",
    ),
    Mutant(
        # `popen-check-only-with-requires` 의 짝 — 띄우기 직전 확인을 requires 가 있을 때만 한다
        name="rs-popen-check-only-with-requires",
        path="rust/rcmw/src/runner.rs",
        old=(
            "    if observer.should_stop() { // mutcheck: rs-popen-check-only-with-requires\n"
            "        let mut r = RunResult::at(started);\n"
            "        r.lost = true;\n"
            "        r.group_gone = Some(true);\n"
            "        return Ok(r);\n"
            "    }\n"
            "    if observer.should_cancel() {\n"
        ),
        new=(
            "    if !spec.requires.is_empty() && observer.should_stop() {\n"
            "        let mut r = RunResult::at(started);\n"
            "        r.lost = true;\n"
            "        r.group_gone = Some(true);\n"
            "        return Ok(r);\n"
            "    }\n"
            "    if !spec.requires.is_empty() && observer.should_cancel() {\n"
        ),
        tests=("runner::tests::rw8_a_flag_raised_while_preparing_starts_no_process",),
        runner="cargo",
    ),
    Mutant(
        # `m5tb-first-check-waits-a-second` 의 짝 — 첫 점검이 띄운 직후가 아니라 한 박자 뒤
        name="rs-m5tb-first-check-waits-a-second",
        path="rust/rcmw/src/runner.rs",
        old="    p.check(child, now()); // 첫 점검은 곧바로(결정 333 — 1초 기다리지 않는다)",
        new="    let _ = &p;",
        tests=("runner::tests::rw8_the_first_check_comes_right_after_the_spawn",),
        runner="cargo",
    ),
    Mutant(
        # `runner-grace-wall-clock` 의 짝 — SIGTERM 에서 SIGKILL 까지를 벽시계로 잰다
        name="rs-runner-grace-wall-clock",
        path="rust/rcmw/src/runner.rs",
        old=(
            "        let kill_due = self.term_mono.is_some_and(|t0| !self.result.kill_sent"
            " && (self.mono)() - t0 >= self.grace); // mutcheck: rs-runner-grace-wall-clock"
        ),
        new=(
            "        let kill_due = self.result.term_sent_at"
            ".is_some_and(|t0| !self.result.kill_sent && now - t0 >= self.grace);"
        ),
        tests=(
            "runner::tests::rw8_sigkill_follows_the_monotonic_clock_when_the_wall_clock_goes_back",
        ),
        runner="cargo",
    ),
    Mutant(
        # `m5tb-no-supervisor-wrap` 의 짝 — 표식 잡을 `rcmw supervise` 로 감싸지 않는다
        name="rs-m5tb-no-supervisor-wrap",
        path="rust/rcmw/src/runner.rs",
        old=(
            "    let argv = if spec.irreversible { supervised_argv(spec, opts)? } else"
            " { spec.argv.clone() }; // mutcheck: rs-m5tb-no-supervisor-wrap"
        ),
        new="    let argv = spec.argv.clone();",
        tests=("runner::tests::rw6_the_supervisor_wraps_only_an_irreversible_job",),
        runner="cargo",
    ),
    Mutant(
        # `reap-grace-from-leader-end` 의 짝 — S7 의 SIGKILL 시한을 리더 끝부터 잰다(2·grace)
        name="rs-reap-grace-from-leader-end",
        path="rust/rcmw/src/runner.rs",
        old=(
            "    let kill_at = p.term_mono.unwrap_or(leader_end) + p.grace;"
            " // mutcheck: rs-reap-grace-from-leader-end"
        ),
        new="    let kill_at = leader_end + p.grace;",
        tests=(
            "runner::tests::rw6_b_the_runner_reaps_from_its_first_sigterm_not_from_the_leader_end",
        ),
        runner="cargo",
    ),
    Mutant(
        # `m5tb-no-s7-reap` 의 짝 — 리더가 끝난 뒤 남은 그룹을 거두지 않고 「사라짐」으로 적는다
        name="rs-m5tb-no-s7-reap",
        path="rust/rcmw/src/runner.rs",
        old="        let gone = reap_group(child, &mut p); // mutcheck: rs-m5tb-no-s7-reap",
        new="        let gone = true;",
        tests=("runner::tests::rw6_b_a_killed_supervisor_is_reaped_by_the_runner",),
        runner="cargo",
    ),
    Mutant(
        # `supervisor-not-started-beats-the-flag` 의 짝 — 러너 플래그가 있어도 감독자 미시작이
        # 이긴다
        name="rs-supervisor-not-started-beats-the-flag",
        path="rust/rcmw/src/runner.rs",
        old=(
            "    if result.lost || result.cancelled || result.timed_out {"
            " // mutcheck: rs-supervisor-not-started-beats-the-flag\n"
            "        return None;\n"
            "    }\n"
        ),
        new="",
        tests=(
            "runner::tests::rw6_c_a_supervisor_that_sees_the_wrong_parent_logs_the_marker_and_the_flag_wins",
        ),
        runner="cargo",
    ),
    Mutant(
        # `requires-early-stop-group-unknown` 의 짝 — 준비 중 멈춤의 결과에 `group_gone` 이 없다
        name="rs-requires-early-stop-group-unknown",
        path="rust/rcmw/src/runner.rs",
        old=(
            "            r.group_gone = Some(true);"
            " // mutcheck: rs-requires-early-stop-group-unknown"
        ),
        new="            r.group_gone = None;",
        tests=("runner::tests::rw8_a_flag_raised_while_preparing_starts_no_process",),
        runner="cargo",
    ),
    Mutant(
        # `requires-early-cancel-group-unknown` 의 짝 — 준비 중 취소의 결과에 `group_gone` 이 없다
        name="rs-requires-early-cancel-group-unknown",
        path="rust/rcmw/src/runner.rs",
        old=(
            "            r.group_gone = Some(true);"
            " // mutcheck: rs-requires-early-cancel-group-unknown"
        ),
        new="            r.group_gone = None;",
        tests=("runner::tests::rw8_a_flag_raised_while_preparing_starts_no_process",),
        runner="cargo",
    ),
    Mutant(
        # `supervisor-permission-denied-unmapped` 의 짝 — 감독자 아래의 권한 오류가 launch_failed 로
        name="rs-supervisor-permission-denied-unmapped",
        path="rust/rcmw/src/runner.rs",
        old=(
            '    if reason == "launch_permission_denied" {'
            " // mutcheck: rs-supervisor-permission-denied-unmapped"
        ),
        new="    if false {",
        tests=(
            "runner::tests::rw6_c_commands_that_cannot_start_under_the_supervisor_keep_their_codes",
        ),
        runner="cargo",
    ),
    Mutant(
        # `runner-spawned-error-escapes` 의 짝 — 띄운 직후 관찰자 실패가 펌프 없이 새어 나간다
        name="rs-runner-spawned-error-escapes",
        path="rust/rcmw/src/runner.rs",
        old="        Err(class) => { // mutcheck: rs-runner-spawned-error-escapes\n",
        new=(
            "        Err(class) => {\n"
            "            return Err(RunFailure::Observer"
            " { error: class.clone(), group_gone: None });\n"
        ),
        tests=(
            "runner::tests::rw6_an_observer_failing_right_after_the_spawn_does_not_abandon_the_job",
        ),
        runner="cargo",
    ),
    Mutant(
        # `runner-abandon-leaves-group` 의 짝 — 펌프 안 관찰자 실패 뒤 그룹을 끝내지 않는다
        name="rs-runner-abandon-leaves-group",
        path="rust/rcmw/src/runner.rs",
        old=(
            "    // mutcheck: rs-runner-abandon-leaves-group\n"
            "    signal_group(child, libc::SIGTERM);\n"
        ),
        new="    // mutcheck: rs-runner-abandon-leaves-group\n    return false;\n",
        tests=(
            "runner::tests::rw6_an_observer_failing_in_the_pump_ends_the_group_and_says_it_is_gone",
        ),
        runner="cargo",
    ),
    Mutant(
        # `popen-error-not-launch-failed` 의 짝 — argv 의 NUL 이 `launch_failed`(ValueError)가
        # 아니다
        name="rs-popen-error-not-launch-failed",
        path="rust/rcmw/src/runner.rs",
        old=(
            '    CString::new(s).map_err(|_| RunnerError::new("launch_failed", "embedded null byte"'
            '.into()).arg("error", "ValueError")) // mutcheck: rs-popen-error-not-launch-failed'
        ),
        new=(
            '    CString::new(s).map_err(|_| RunnerError::new("launch_failed", "embedded null byte"'
            ".into()))"
        ),
        tests=("runner::tests::rw8_d_commands_that_cannot_start_say_why_with_a_code",),
        runner="cargo",
    ),
    Mutant(
        # `spawned-error-not-logged` 의 짝 — 삼킨 `spawned` 실패가 잡 로그에 한 줄도 없다
        name="rs-spawned-error-not-logged",
        path="rust/rcmw/src/runner.rs",
        old=(
            '            note(&mut log, &format!("[rcm] observer: spawned: {class}"));'
            " // mutcheck: rs-spawned-error-not-logged"
        ),
        new="            let _ = class;",
        tests=(
            "runner::tests::rw6_an_observer_failing_right_after_the_spawn_does_not_abandon_the_job",
        ),
        runner="cargo",
    ),
    Mutant(
        # `runner-long-line-never-cut` 의 짝 — 개행 없는 64 KiB 넘는 출력을 EOF 까지 쥔다
        name="rs-runner-long-line-never-cut",
        path="rust/rcmw/src/runner.rs",
        old=(
            "            if buf.len() > MAX_LINE_BYTES { // mutcheck: rs-runner-long-line-never-cut"
        ),
        new="            if false {",
        tests=(
            "runner::tests::rw9_a_line_longer_than_max_line_bytes_is_delivered_without_waiting_for_eof",
        ),
        runner="cargo",
    ),
    Mutant(
        # `supervisor-not-isolated` 의 n/a 자리(RW6 (f)) — 감독자가 잡 env 를 읽어 제 박자를 바꾼다
        # (`RCM_SUPERVISOR_POLL_SECONDS=60` 이면 워커가 죽어도 60초 동안 그룹을 끝내지 않는다)
        name="rs-supervisor-env-leaks",
        path="rust/rcmw/src/supervise.rs",
        old="    let poll = Duration::from_secs_f64(POLL_SECONDS);",
        new=(
            '    let poll = Duration::from_secs_f64(std::env::var("RCM_SUPERVISOR_POLL_SECONDS")'
            ".ok().and_then(|v| v.parse().ok()).unwrap_or(POLL_SECONDS));"
        ),
        tests=(
            "tests/test_rust_supervisor_m5u.py::"
            "test_rw6_f_a_hostile_job_env_does_not_change_the_supervisors_timing",
        ),
    ),
    # 세션 · 신원 · 디스크 파일 24: Python `remote_worker.py` 변이의 Rust 짝
    Mutant(
        # `adopt-foreign-session` 의 짝 — 주인이 다른 · 없는 폴더를 잠가 판정한다
        name="rs-adopt-foreign-session",
        path="rust/rcmw/src/session.rs",
        old=(
            '            if !outbox::read_json(&entry.join("owner.json"))'
            ".is_some_and(|o| o.same(&owner)) { // mutcheck: rs-adopt-foreign-session"
        ),
        new="            if false {",
        tests=(
            "session::tests::rl38_a_foreign_or_ownerless_folder_is_not_locked_judged_or_touched",
        ),
        runner="cargo",
    ),
    Mutant(
        # `orphan-kill-no-lstart` 의 짝 — 시작 문자열이 달라도(재사용 pid) 그룹에 신호를 보낸다
        name="rs-orphan-kill-no-lstart",
        path="rust/rcmw/src/session.rs",
        old="    if recorded.as_str() != now.as_deref() { // mutcheck: rs-orphan-kill-no-lstart",
        new="    if false {",
        tests=("session::tests::rl15_a_reused_pid_is_left_alone_and_confirmed",),
        runner="cargo",
    ),
    Mutant(
        # `ps-lstart-locale` 의 짝 — `ps` 를 C 로케일 · UTC 로 읽지 않는다
        name="rs-ps-lstart-locale",
        path="rust/rcmw/src/ident.rs",
        old='    cmd.env("LC_ALL", "C").env("TZ", "UTC"); // mutcheck: rs-ps-lstart-locale',
        new="",
        tests=(
            "ident::tests::rw1_ps_is_read_in_the_c_locale_and_utc_and_a_locale_answer_is_unknown",
        ),
        runner="cargo",
    ),
    Mutant(
        # `m5tb-no-previous-sessions` 의 짝 — 등록이 죽은 세션 목록을 싣지 않는다
        name="rs-m5tb-no-previous-sessions",
        path="rust/rcmw/src/session.rs",
        old=(
            "        if self.previous.is_empty() && self.unverified.is_empty() {"
            " // mutcheck: rs-m5tb-no-previous-sessions"
        ),
        new="        if true {",
        tests=(
            "session::tests::rl14_dead_sessions_go_to_previous_or_unverified_in_the_first_register",
        ),
        runner="cargo",
    ),
    Mutant(
        # `m5tb-leaderless-group-confirmed` 의 짝 — 리더만 죽고 멤버가 산 그룹을 확인됨으로 읽는다
        name="rs-m5tb-leaderless-group-confirmed",
        path="rust/rcmw/src/session.rs",
        old="        if ident::group_alive(pgid) { // mutcheck: rs-m5tb-leaderless-group-confirmed",
        new="        if false {",
        tests=("session::tests::rl31_a_leaderless_group_is_unknown_and_left_alone",),
        runner="cargo",
    ),
    Mutant(
        # `m5tb-sweep-deletes-locked` 의 짝 — 청소가 산 세션(잠긴 폴더)도 지운다
        name="rs-m5tb-sweep-deletes-locked",
        path="rust/rcmw/src/session.rs",
        old=(
            '        let Some(lock) = try_lock(&entry.join("lock")) else {'
            " // mutcheck: rs-m5tb-sweep-deletes-locked"
        ),
        new='        let Some(lock) = std::fs::File::open("/dev/null").ok() else {',
        tests=("session::tests::rl38_the_sweep_deletes_only_old_and_lockable_folders",),
        runner="cargo",
    ),
    Mutant(
        # `orphan-broken-proc-confirmed` 의 짝 — 레코드가 아닌 proc.json 을 확인됨으로 읽는다
        name="rs-orphan-broken-proc-confirmed",
        path="rust/rcmw/src/session.rs",
        old=(
            "    if !proc.as_ref().is_some_and(Value::is_object) {"
            " // mutcheck: rs-orphan-broken-proc-confirmed\n"
        ),
        new=(
            "    if !proc.as_ref().is_some_and(Value::is_object) {\n"
            "        return Verdict::Confirmed;\n"
        ),
        tests=("session::tests::rl31_a_proc_record_that_exists_but_cannot_be_read_is_unknown",),
        runner="cargo",
    ),
    Mutant(
        # `orphan-unreadable-proc-confirmed` 의 짝 — 있는데 못 읽는 proc.json 을 확인됨으로 읽는다
        name="rs-orphan-unreadable-proc-confirmed",
        path="rust/rcmw/src/session.rs",
        old="            return Verdict::Unknown; // mutcheck: rs-orphan-unreadable-proc-confirmed",
        new="            return Verdict::Confirmed;",
        tests=("session::tests::rl31_a_proc_record_that_exists_but_cannot_be_read_is_unknown",),
        runner="cargo",
    ),
    Mutant(
        # `unconfirmed-group-folder-dropped` 의 짝 — 그룹을 모르는 표식 잡의 폴더를 지운다
        name="rs-unconfirmed-group-folder-dropped",
        path="rust/rcmw/src/session.rs",
        old=(
            "            self.group_unconfirmed.lock().unwrap_or_else(|e| e.into_inner())"
            ".insert(job_id); // mutcheck: rs-unconfirmed-group-folder-dropped"
        ),
        new="            let _ = job_id;",
        tests=(
            "session::tests::rl44_a_finish_without_group_gone_keeps_the_folder_for_the_next_process",
        ),
        runner="cargo",
    ),
    Mutant(
        # `session-list-uncapped` 의 짝 — 등록의 죽은 세션 목록이 64개를 넘는다
        name="rs-session-list-uncapped",
        path="rust/rcmw/src/session.rs",
        old=(
            "            self.previous[..self.previous.len().min(SESSION_LIST_MAX)].to_vec(),"
            " // mutcheck: rs-session-list-uncapped"
        ),
        new="            self.previous.clone(),",
        tests=(
            "session::tests::gap1_more_than_64_dead_sessions_go_oldest_first_and_the_rest_wait_on_disk",
        ),
        runner="cargo",
    ),
    Mutant(
        # `json-not-synced-before-rename` 의 짝 — 임시 파일을 fsync 하지 않고 이름을 바꾼다
        name="rs-json-not-synced-before-rename",
        path="rust/rcmw/src/outbox.rs",
        old="        sync_file(&fh)?; // mutcheck: rs-json-not-synced-before-rename",
        new="",
        tests=("outbox::tests::rw3_the_outbox_is_synced_before_and_after_the_rename",),
        runner="cargo",
    ),
    Mutant(
        # `json-folder-not-synced` 의 짝 — 이름 바꾸기 뒤 폴더를 fsync 하지 않는다
        name="rs-json-folder-not-synced",
        path="rust/rcmw/src/outbox.rs",
        old=(
            '    Ok(fsync_dir(path.parent().unwrap_or(Path::new("."))))'
            " // mutcheck: rs-json-folder-not-synced"
        ),
        new="    Ok(None)",
        tests=("outbox::tests::rw3_the_outbox_is_synced_before_and_after_the_rename",),
        runner="cargo",
    ),
    Mutant(
        # `failed-save-leaves-temp` 의 짝 — 실패한 저장의 임시 파일을 남긴다
        name="rs-failed-save-leaves-temp",
        path="rust/rcmw/src/outbox.rs",
        old="        let _ = std::fs::remove_file(&tmp); // mutcheck: rs-failed-save-leaves-temp",
        new="",
        tests=("outbox::tests::rw3_a_failed_save_says_so_once_and_leaves_no_temp_file",),
        runner="cargo",
    ),
    Mutant(
        # `dir-sync-error-swallowed` 의 짝 — 폴더 fsync 실패를 삼킨다
        name="rs-dir-sync-error-swallowed",
        path="rust/rcmw/src/outbox.rs",
        old="        Err(e) => Some(e), // mutcheck: rs-dir-sync-error-swallowed",
        new="        Err(_) => None,",
        tests=(
            "outbox::tests::rw3_a_folder_that_cannot_be_synced_is_reported_not_swallowed",
            "session::tests::rw3_a_folder_that_cannot_be_synced_is_said_once_per_process",
        ),
        runner="cargo",
    ),
    Mutant(
        # `outbox-save-out-of-order` 의 짝 — 저장을 줄 세우지 않아 옛 스냅숏이 새 것을 덮는다
        name="rs-outbox-save-out-of-order",
        path="rust/rcmw/src/outbox.rs",
        old=(
            "            let _order = lock(&self.save_lock);"
            " // mutcheck: rs-outbox-save-out-of-order"
        ),
        new="            let _order = ();",
        tests=("outbox::tests::rl14_an_older_outbox_snapshot_never_lands_after_a_newer_one",),
        runner="cargo",
    ),
    Mutant(
        # `unreadable-outbox-silent` 의 짝 — 못 읽는 죽은 세션 큐를 말없이 건너뛴다(격리도 한 줄도
        # 없다)
        name="rs-unreadable-outbox-silent",
        path="rust/rcmw/src/session.rs",
        old=(
            "                    self.set_aside(dead, &job_dir);"
            " // mutcheck: rs-unreadable-outbox-silent"
        ),
        new="                    let _ = dead;",
        tests=(
            "session::tests::rw3_an_unreadable_dead_queue_is_set_aside_with_one_line_and_its_spool_kept",
        ),
        runner="cargo",
    ),
    Mutant(
        # `outbox-save-failure-silent` 의 짝 — 저장 실패를 매번 말한다(한 번이 아니다)
        name="rs-outbox-save-failure-silent",
        path="rust/rcmw/src/outbox.rs",
        old="                    if !*said { // mutcheck: rs-outbox-save-failure-silent",
        new="                    if true {",
        tests=("outbox::tests::rw3_a_failed_save_says_so_once_and_leaves_no_temp_file",),
        runner="cargo",
    ),
    Mutant(
        # `readable-outbox-set-aside` 의 짝 — 읽히는 죽은 세션 큐까지 격리 폴더로 옮긴다
        name="rs-readable-outbox-set-aside",
        path="rust/rcmw/src/session.rs",
        old="                if loaded.is_none() { // mutcheck: rs-readable-outbox-set-aside\n",
        new=(
            "                self.set_aside(dead, &job_dir);\n"
            "                if loaded.is_none() {\n"
        ),
        tests=(
            "session::tests::rw3_a_readable_dead_queue_is_not_set_aside_and_a_done_one_is_skipped",
        ),
        runner="cargo",
    ),
    Mutant(
        # `long-line-cut-mid-line` 의 짝 — 배치보다 긴 줄을 그 줄 끝까지 읽지 않는다
        name="rs-long-line-cut-mid-line",
        path="rust/rcmw/src/chunk.rs",
        old=(
            "    if cut.is_none() && data.len() as u64 >= batch {"
            " // mutcheck: rs-long-line-cut-mid-line"
        ),
        new="    if false {",
        tests=("chunk::tests::rw9_chunks_match_the_vector",),
        runner="cargo",
    ),
    Mutant(
        # `long-line-never-cut` 의 짝 — 상한보다 긴 줄을 도는 잡에서 자르지 않는다
        name="rs-long-line-never-cut",
        path="rust/rcmw/src/chunk.rs",
        old=(
            "    if data.len() as u64 >= piece_max || final_ {"
            " // mutcheck: rs-chunk-end-seen-after-read"
        ),
        new="    if final_ {",
        tests=(
            "chunk::tests::rw9_chunks_match_the_vector",
            "chunk::tests::rw9_a_line_longer_than_the_piece_limit_is_cut_at_the_limit",
        ),
        runner="cargo",
    ),
    Mutant(
        # `long-line-read-past-the-limit` 의 짝 — 상한의 두 배를 읽어 상한보다 긴 조각을 만든다
        name="rs-long-line-read-past-the-limit",
        path="rust/rcmw/src/chunk.rs",
        old=(
            "        data = spool.read(spool.acked(), piece_max)?;"
            " // mutcheck: rs-long-line-read-past-the-limit"
        ),
        new="        data = spool.read(spool.acked(), 2 * piece_max)?;",
        tests=(
            "chunk::tests::rw9_chunks_match_the_vector",
            "chunk::tests::rw9_a_line_longer_than_the_piece_limit_is_cut_at_the_limit",
        ),
        runner="cargo",
    ),
    Mutant(
        # `chunk-end-seen-after-read` 의 짝 — 잡이 끝났는지를 조각을 읽은 뒤에 본다
        name="rs-chunk-end-seen-after-read",
        path="rust/rcmw/src/chunk.rs",
        old=(
            "    if data.len() as u64 >= piece_max || final_ {"
            " // mutcheck: rs-chunk-end-seen-after-read"
        ),
        new="    if data.len() as u64 >= piece_max || dead || spool.finished() {",
        tests=("chunk::tests::rw9_a_job_that_ends_while_its_piece_is_read_is_not_cut_mid_line",),
        runner="cargo",
    ),
    Mutant(
        # `short-spool-read-sent` 의 짝 — `written` 보다 짧은 스풀의 앞부분을 조각으로 낸다
        name="rs-short-spool-read-sent",
        path="rust/rcmw/src/outbox.rs",
        old="        if data.len() < want { // mutcheck: rs-short-spool-read-sent",
        new="        if false {",
        tests=("outbox::tests::rw9_a_spool_shorter_than_written_is_unreadable_not_a_short_piece",),
        runner="cargo",
    ),
    Mutant(
        # `log-chunk-splits-a-line` 의 짝 — 마지막 줄 끝에서 자르지 않는다
        name="rs-log-chunk-splits-a-line",
        path="rust/rcmw/src/chunk.rs",
        old=(
            "    let mut cut = data.iter().rposition(|b| *b == b'\\n');"
            " // mutcheck: rs-log-chunk-splits-a-line"
        ),
        new="    let mut cut: Option<usize> = None;",
        tests=("chunk::tests::rw9_chunks_match_the_vector",),
        runner="cargo",
    ),
    # ── M5u PR3 P2-2 — 계획 ↔ 시험 대조가 찾은 빈 곳(§7 RW1 · RW2 (b) · RW8 (c), §7.2) ──
    Mutant(
        # RW1 — 기록된 `start` 는 맞는데 지금의 `ps` 가 시작 시각을 못 읽으면 기록을 그대로 믿는다:
        # 「모름」이 「같은 프로세스」가 되어 산 그룹에 신호가 간다
        name="rs-orphan-ps-failure-same-process",
        path="rust/rcmw/src/session.rs",
        old="    let now = start_of(pgid); // mutcheck: rs-orphan-ps-failure-same-process",
        new="    let now = start_of(pgid).or_else(|| recorded.as_str().map(str::to_string));",
        tests=("session::tests::rl31_a_live_group_whose_start_ps_cannot_read_is_unknown",),
        runner="cargo",
    ),
    Mutant(
        # RW1 — SIGTERM 을 무시하는 고아 그룹에 grace 뒤 SIGKILL 을 보내지 않는다: 그룹이 남아
        # 「모름」이 되고 홀드가 풀리지 않는다
        name="rs-orphan-term-ignoring-group-left",
        path="rust/rcmw/src/session.rs",
        old=(
            "        unsafe { libc::killpg(pg, libc::SIGKILL) };"
            " // mutcheck: rs-orphan-term-ignoring-group-left"
        ),
        new="",
        tests=("session::tests::rl15_a_group_that_ignores_sigterm_gets_sigkill_after_the_grace",),
        runner="cargo",
    ),
    Mutant(
        # RW8 (c) — 펌프가 조각을 기다리며 막힌다: 개행 없는 출력 뒤 멈춘 잡은 EOF 전까지 점검을
        # 받지 않아 시한이 지나도 끝나지 않는다
        name="rs-runner-pump-blocks-on-read",
        path="rust/rcmw/src/runner.rs",
        old="        let data = match chunks.recv_timeout(poll) {",
        new=(
            "        let _ = poll;\n"
            "        let data = match chunks.recv()"
            ".map_err(|_| mpsc::RecvTimeoutError::Disconnected) {"
        ),
        tests=(
            "runner::tests::rw8_c_a_job_stuck_after_output_without_a_newline_times_out_and_keeps_the_partial_line",
        ),
        runner="cargo",
    ),
    Mutant(
        # RW2 (b) — `stream.log` 의 fd 가 close-on-exec 가 아니다: 잡 프로세스와 그 자손이 스풀을
        # 쥔 채 남는다
        name="rs-stream-log-fd-inherited",
        path="rust/rcmw/src/outbox.rs",
        old=(
            "                        OpenOptions::new().create(true).append(true)"
            ".open(folder.join(STREAM_FILE))?, // mutcheck: rs-stream-log-fd-inherited"
        ),
        new=(
            "                        { let f = OpenOptions::new().create(true).append(true)"
            ".open(folder.join(STREAM_FILE))?;"
            " unsafe { libc::fcntl(f.as_raw_fd(), libc::F_SETFD, 0) }; f },"
        ),
        tests=("outbox::tests::rw2_b_the_stream_log_fd_is_close_on_exec",),
        runner="cargo",
    ),
    Mutant(
        # RW2 (b) — `outbox.json` · 세션 파일을 쓰는 임시 파일의 fd 가 close-on-exec 가 아니다
        name="rs-outbox-json-fd-inherited",
        path="rust/rcmw/src/outbox.rs",
        old="    File::create(path) // mutcheck: rs-outbox-json-fd-inherited",
        new=(
            "    let f = File::create(path)?;\n"
            "    unsafe { libc::fcntl(f.as_raw_fd(), libc::F_SETFD, 0) };\n"
            "    Ok(f)"
        ),
        tests=("outbox::tests::rw2_b_the_outbox_json_fd_is_close_on_exec",),
        runner="cargo",
    ),
    Mutant(
        # §7.2 — 러너의 rw6_ cargo 시험 하나가 조용히 빠진다(`#[ignore]`). 래퍼의 기대 수가 실제보다
        # 적으면 지나간다(옛 기대 수 11, 시험 12)
        name="rs-runner-cargo-test-dropped",
        path="rust/rcmw/src/runner.rs",
        old="    #[test]\n    fn rw6_a_refused_spawning_starts_nothing() {",
        new="    #[test]\n    #[ignore]\n    fn rw6_a_refused_spawning_starts_nothing() {",
        tests=(
            "tests/test_rust_runner_m5u.py::test_rw6_the_runner_side_of_the_supervisor_is_pythons",
        ),
    ),
    Mutant(
        # §7.2 — 세션 시험 하나가 이름이 바뀌어 다른 접두어로 옮겨 간다: rl31_ 은 하나 모자라고
        # rl15_ 는 하나 넘친다. 합만 세는 래퍼는 지나간다
        name="rs-session-cargo-test-dropped",
        path="rust/rcmw/src/session.rs",
        old="    fn rl31_a_leaderless_group_is_unknown_and_left_alone() {",
        new="    fn rl15_a_leaderless_group_is_unknown_and_left_alone() {",
        tests=(
            "tests/test_rust_session_m5u.py::"
            "test_rw1_rw31_process_identity_matches_the_vector_and_the_live_process",
        ),
    ),
    # ── M5u PR3 P6-1 — 엣지 감사 GAP · P3 1라운드 지적의 Rust 변이(Python 짝 없음) ──
    Mutant(
        # G1 — 못 읽은 죽은 세션의 `jobs/` 를 빈 목록으로 읽는다: 판정이 비어 「확인됨」이
        # 되고, 등록 뒤 그 폴더가 지워지며 서버는 보류를 푼다
        name="rs-dead-session-unlisted-jobs-confirmed",
        path="rust/rcmw/src/session.rs",
        old=(
            "                for job_dir in listed(&jobs)? {"
            " // mutcheck: rs-dead-session-unlisted-jobs-confirmed"
        ),
        new="                for job_dir in listed(&jobs).unwrap_or_default() {",
        tests=(
            "session::tests::g1_a_dead_session_whose_jobs_folder_cannot_be_listed_stops_the_start",
        ),
        runner="cargo",
    ),
    Mutant(
        # G1 — 폴더 목록의 항목 오류를 건너뛴다: 그 잡의 판정이 빠진 채 죽은 세션이
        # 「확인됨」이 된다
        name="rs-dead-session-entry-error-skipped",
        path="rust/rcmw/src/session.rs",
        old=(
            "    let mut out = items.collect::<io::Result<Vec<PathBuf>>>()?;"
            " // mutcheck: rs-dead-session-entry-error-skipped"
        ),
        new="    let mut out: Vec<PathBuf> = items.filter_map(Result::ok).collect();",
        tests=("session::tests::g1_one_entry_that_cannot_be_read_fails_the_whole_listing",),
        runner="cargo",
    ),
    Mutant(
        # G1 과 같은 원인(LOW) — u64 로 못 읽는 숫자 이름의 잡 폴더를 판정 없이 건너뛴다: 그 세션이
        # 「확인됨」이 되어 지워진다
        name="rs-unjudgeable-job-name-skipped",
        path="rust/rcmw/src/session.rs",
        old=(
            "                        unjudged.push(name);"
            " // mutcheck: rs-unjudgeable-job-name-skipped"
        ),
        new="                        let _ = name;",
        tests=(
            "session::tests::"
            "g1_a_job_folder_named_like_a_number_rust_cannot_hold_leaves_the_session_unknown",
        ),
        runner="cargo",
    ),
    Mutant(
        # G2 — 시작 때 `owner.json` 쓰기 실패를 삼키고 이어 간다: 크래시 뒤 다음 시작이 그
        # 폴더를 남의 것으로 보고 판정하지 않는다
        name="rs-owner-file-failure-swallowed",
        path="rust/rcmw/src/session.rs",
        old=(
            "        if let Err(e) = s.try_save_json(&owner_file, &owner) {"
            " // mutcheck: rs-owner-file-failure-swallowed"
        ),
        new=(
            "        if let Some(e) ="
            " s.try_save_json(&owner_file, &owner).err().filter(|_| false) {"
        ),
        tests=("session::tests::g2_an_owner_file_that_cannot_be_written_stops_the_start",),
        runner="cargo",
    ),
    Mutant(
        # P1 — 펌프의 잡 로그 쓰기 실패를 삼킨다: 디스크가 차도 잡이 succeeded 로 끝난다
        name="rs-runner-log-write-failure-swallowed",
        path="rust/rcmw/src/runner.rs",
        old=(
            "        log.write_all(&batch).and_then(|_| log.flush()).map_err(Broke::Log)?;"
            " // mutcheck: rs-runner-log-write-failure-swallowed"
        ),
        new="        let _ = log.write_all(&batch).and_then(|_| log.flush());",
        tests=(
            "runner::tests::p1_a_job_log_that_cannot_be_written_fails_the_job_and_ends_its_group",
        ),
        runner="cargo",
    ),
    Mutant(
        # P1 — `requires` 판정 줄의 잡 로그 쓰기 실패를 삼킨다: 로그 없이 잡이 뜬다
        name="rs-requires-log-write-failure-swallowed",
        path="rust/rcmw/src/runner.rs",
        old=(
            "        wrote.map_err(|error| RunFailure::Log { error, group_gone: Some(true) })?;"
            " // mutcheck: rs-requires-log-write-failure-swallowed"
        ),
        new="        let _ = wrote;",
        tests=("runner::tests::p1_a_requires_line_that_cannot_be_logged_fails_before_the_spawn",),
        runner="cargo",
    ),
    Mutant(
        # P2 — JSON 중첩 상한을 지운다: 깊은 `[` · `{` 가 스택을 넘쳐 프로세스가 죽는다(abort)
        name="rs-json-depth-unlimited",
        path="rust/rcmw/src/outbox.rs",
        old="            if depth > MAX_DEPTH { // mutcheck: rs-json-depth-unlimited",
        new="            if false && depth > MAX_DEPTH {",
        tests=(
            "outbox::tests::p2_deep_nesting_and_odd_numbers_are_refused_like_python_not_a_crash",
        ),
        runner="cargo",
    ),
    Mutant(
        # P2 — 4300 자리를 넘는 정수를 받는다: Python `json.loads` 가 거절하는 파일을 다르게 읽는다
        name="rs-json-int-digit-limit",
        path="rust/rcmw/src/outbox.rs",
        old=(
            "            if text.trim_start_matches('-').len() > INT_MAX_STR_DIGITS {"
            " // mutcheck: rs-json-int-digit-limit"
        ),
        new="            if false {",
        tests=(
            "outbox::tests::p2_deep_nesting_and_odd_numbers_are_refused_like_python_not_a_crash",
            "session::tests::p2_a_proc_record_python_cannot_parse_is_unknown_and_not_a_crash",
        ),
        runner="cargo",
    ),
    Mutant(
        # LOW L2 — 그 달에 없는 날(2월 30일)을 받는다: Python 은 거절하고 lock 의 mtime
        # 으로 물러난다
        name="rs-ok-at-impossible-date",
        path="rust/rcmw/src/session.rs",
        old=(
            "    if !(1..=month_days[(mo - 1) as usize]).contains(&d) {"
            " // mutcheck: rs-ok-at-impossible-date"
        ),
        new="    if !(1..=31).contains(&d) {",
        tests=("session::tests::l2_parse_iso_refuses_what_fromisoformat_refuses",),
        runner="cargo",
    ),
    Mutant(
        # LOW L2 — 오프셋 뒤 군더더기를 받는다
        name="rs-ok-at-offset-trailing-junk",
        path="rust/rcmw/src/session.rs",
        old=(
            "            if j != b.len() || om > 59 || os > 59 {"
            " // mutcheck: rs-ok-at-offset-trailing-junk"
        ),
        new="            if om > 59 || os > 59 {",
        tests=("session::tests::l2_parse_iso_refuses_what_fromisoformat_refuses",),
        runner="cargo",
    ),
    Mutant(
        # LOW L7 — 맨 `/` 도 `<path>` 로 바꾼다(Python `_PATH_RE` 는 한 글자 이상)
        name="rs-safe-error-bare-slash",
        path="rust/rcmw/src/runner.rs",
        old=(
            "        if c == '/' && chars.peek().is_some_and(path_char) {"
            " // mutcheck: rs-safe-error-bare-slash"
        ),
        new="        if c == '/' {",
        tests=("runner::tests::l7_safe_error_keeps_a_bare_slash_like_python",),
        runner="cargo",
    ),
    Mutant(
        # LOW L8 — CLT 답의 `\x0b` 를 글자로 읽는다(Python `bytes.strip()` 은 벗긴다)
        name="rs-clt-answer-vertical-tab",
        path="rust/rcmw/src/tools.rs",
        old=(
            "    out.iter().any(|b| !matches!(b, b' ' | b'\\t' | b'\\n' | b'\\r' | 0x0b | 0x0c))"
            " // mutcheck: rs-clt-answer-vertical-tab"
        ),
        new="    out.iter().any(|b| !b.is_ascii_whitespace())",
        tests=("tools::tests::l8_the_xcode_select_answer_is_stripped_like_python_bytes",),
        runner="cargo",
    ),
    # ── M5u PR3 P2-3 — rcm-ci 에서만 빨갛던 감독자 경쟁(#4458 · #4460) ──
    Mutant(
        # 확인 뒤 사라진 감독자의 ENOENT 를 프리셋 명령의 `launch_executable_missing` 으로 남긴다
        # — 잡 로그가 「cannot start 'touch'」 로 멀쩡한 명령을 탓한다
        name="rs-supervisor-gone-at-spawn-blames-the-command",
        path="rust/rcmw/src/runner.rs",
        old=(
            "                && !Path::new(&argv[0]).is_file() =>"
            " // mutcheck: rs-supervisor-gone-at-spawn-blames-the-command"
        ),
        new="                && argv.is_empty() =>",
        tests=(
            "runner::tests::"
            "rw6_a_supervisor_gone_at_the_spawn_is_a_broken_install_not_a_missing_command",
        ),
        runner="cargo",
    ),
    Mutant(
        # 시험이 cargo 가 내놓은 `debug/rcmw` 를 그대로 띄운다 — 다른 시험 프로세스의 빌드가 그
        # 파일을 지우고 다시 놓는 순간과 겹치면 감독자가 없다
        name="rs-runner-tests-supervisor-not-held",
        path="rust/rcmw/src/runner.rs",
        old="            hold_rcmw(&built) // mutcheck: rs-runner-tests-supervisor-not-held",
        new="            { let _ = hold_rcmw; built }",
        tests=(
            "runner::tests::"
            "rw6_the_supervisor_a_test_runs_is_not_replaced_by_another_test_processs_build",
        ),
        runner="cargo",
    ),
    # ── M5u PR3 P2-4 — pytest 쪽의 같은 경쟁(release/rcmw 바꿔 끼우기) ──
    Mutant(
        # `release_binary()` 가 cargo 가 다시 놓는 `release/rcmw` 를 그대로 준다 — 다른 워커의
        # 빌드가 그 파일을 지우는 순간 감독자 시험이 띄우는 rcmw 가 없다
        name="m5u-release-binary-not-held",
        path="tests/rust_tool.py",
        old=(
            '            _HELD["release"] = _hold(built)  # mutcheck: m5u-release-binary-not-held\n'
        ),
        new='            _HELD["release"] = built\n',
        tests=(
            "tests/test_rust_build_m5u.py::"
            "test_rw27_the_release_binary_a_test_runs_is_not_replaced_by_another_build",
        ),
    ),
    Mutant(
        # test_rw27_rw30 의 세 명령이 빌드 잠금 밖에서 돈다 — 그 `cargo build --release` 가 다른
        # 워커의 `release_binary()` 가 확인하거나 링크를 뜨는 `release/rcmw` 를 지운다
        name="m5u-three-cargo-commands-unlocked",
        path="tests/test_rust_build_m5u.py",
        old="    with rust_tool.build_lock():  # mutcheck: m5u-three-cargo-commands-unlocked\n",
        new="    if True:\n",
        tests=(
            "tests/test_rust_build_m5u.py::"
            "test_rw27_the_three_cargo_commands_run_under_the_build_lock",
        ),
    ),
    # ── dev-lite GP — 운영 가드가 운영 포트와 줄인 옵션을 본다 (진행표 T16) ──
    Mutant(
        # `rcm serve --port 8787` 이 시험 설정 위에서 운영 포트에 뜬다(GP1)
        name="guard-production-port-8787-allowed",
        path="tools/guard_production.py",
        old="        if port == PRODUCTION_PORT:\n            return Verdict(\n",
        new="        if False:\n            return Verdict(\n",
        tests=(
            "tests/test_guard_production.py::test_gp1_a_test_server_on_the_production_port_is_denied",
        ),
    ),
    Mutant(
        # `RCM_SERVER_PORT=8787` 을 안 본다 — 환경 변수도 설정 위에 얹힌다(GP1)
        name="guard-production-port-env-unread",
        path="tools/guard_production.py",
        old="    value = env.get(PORT_ENV)\n",
        new="    value = None\n",
        tests=("tests/test_guard_production.py::test_gp1_the_session_port_variable_is_read_too",),
    ),
    Mutant(
        # 줄인 옵션(`--conf` · `--data-d` · `--por`)을 정식 이름으로 읽지 않는다(GP2)
        name="guard-production-abbreviation-unread",
        path="tools/guard_production.py",
        old="    return any(name in names for name in pool if name.startswith(word))\n",
        new="    return False\n",
        tests=(
            "tests/test_guard_production.py::test_gp2_an_abbreviated_option_reads_like_the_full_one",
        ),
    ),
    Mutant(
        # 두 옵션에 걸치는 줄임(`--d` 는 `--data-dir` · `--debug`)을 지키는 옵션으로 읽지
        # 않는다(GP4)
        name="guard-production-ambiguous-abbreviation-allowed",
        path="tools/guard_production.py",
        old="    return any(name in names for name in pool if name.startswith(word))\n",
        new="    return all(name in names for name in pool if name.startswith(word))\n",
        tests=(
            "tests/test_guard_production.py::"
            "test_gp4_an_ambiguous_abbreviation_is_read_as_the_guarded_option",
        ),
    ),
    Mutant(
        # 파서에 글자 그대로 있는 다른 옵션도 지키는 옵션의 줄임으로 읽는다 — argparse 와
        # 다르다(GP2)
        name="guard-production-exact-option-taken-as-abbreviation",
        path="tools/guard_production.py",
        old="    if options is not None and word in options:\n        return False\n",
        new="    if False:\n        return False\n",
        tests=(
            "tests/test_guard_production.py::"
            "test_gp2_an_option_the_parser_names_exactly_is_not_an_abbreviation",
        ),
    ),
    Mutant(
        # 옵션 목록을 rcm 의 파서에서 읽지 않는다(GP2)
        name="guard-production-parser-options-unread",
        path="tools/guard_production.py",
        old="                return frozenset(action.choices[subcommand]._option_string_actions)\n",
        new="                return None\n",
        tests=("tests/test_guard_production.py::test_gp2_the_option_list_is_the_rcm_parsers",),
    ),
    Mutant(
        # 셸이 만드는 포트 값(`--port $P`)을 지나보낸다 — 운영 포트일 수 있다(GP4)
        name="guard-production-shell-port-allowed",
        path="tools/guard_production.py",
        old="        if port is None and _shaped(value):\n",
        new="        if False:\n",
        tests=(
            "tests/test_guard_production.py::test_gp4_a_port_the_shell_builds_is_denied_with_one_line",
        ),
    ),
    Mutant(
        # 되풀이한 옵션을 첫 값으로 읽는다 — rcm(argparse)은 마지막 값을 쓰니 시험 설정 뒤에
        # 적은 운영 설정이 지나간다(GP5)
        name="guard-production-repeated-option-first-value",
        path="tools/guard_production.py",
        old="    return hits[-1][1]\n",
        new="    return hits[0][1]\n",
        tests=(
            "tests/test_guard_production.py::test_gp5_a_repeated_option_is_read_by_its_last_value",
        ),
    ),
    Mutant(
        # 하위 명령 뒤 `--` 다음의 낱말도 옵션으로 읽는다 — `revoke -- --config=<시험>` 이 앞의
        # 운영 설정을 덮은 것처럼 보여 지나간다(GP6)
        name="guard-production-double-dash-read-as-option",
        path="tools/guard_production.py",
        old="    end = len(argv) if past_end else _options_end(argv)\n",
        new="    end = len(argv)\n",
        tests=(
            "tests/test_guard_production.py::test_gp6_an_option_after_a_double_dash_is_not_read",
        ),
    ),
    Mutant(
        # `--` 뒤의 `-h` 를 도움말로 보고 검사를 건너뛴다 — `add -- -h` 가 운영 DB 에 토큰을
        # 만든다(GP6)
        name="guard-production-help-after-double-dash",
        path="tools/guard_production.py",
        old="    head = argv[: _options_end(argv)]\n",
        new="    head = argv\n",
        tests=("tests/test_guard_production.py::test_gp6_help_after_a_double_dash_is_not_help",),
    ),
    Mutant(
        # 안쪽 하위 명령 이름 앞의 `--` 에서도 옵션을 끊는다 — Python 3.14 는 그 `--` 를 지우고
        # 뒤의 옵션을 읽는다(GP6)
        name="guard-production-nested-double-dash-cut",
        path="tools/guard_production.py",
        old="        if not nested:\n            return index\n",
        new="        if True:\n            return index\n",
        tests=("tests/test_guard_production.py::test_gp6_a_double_dash_is_read_as_rcm_reads_it",),
    ),
    Mutant(
        # `--port` 도 `RCM_SERVER_PORT` 도 없으면 설정의 포트를 보지 않는다 — 포트를 안 적은
        # 시험 설정이 8787 로 뜬다(GP7)
        name="guard-production-config-port-unread",
        path="tools/guard_production.py",
        old="    return _config_port_verdict(argv, cwd, prod, local_config, env)\n",
        new="    return None\n",
        tests=(
            "tests/test_guard_production.py::test_gp7_a_test_config_on_the_production_port_is_denied",
        ),
    ),
    Mutant(
        # 설정에 `port` 가 없을 때의 기본값 8787 을 모른다(GP7)
        name="guard-production-config-port-default-allowed",
        path="tools/guard_production.py",
        old='    value = section.get("port", PRODUCTION_PORT)\n',
        new='    value = section.get("port", 0)\n',
        tests=(
            "tests/test_guard_production.py::test_gp7_a_test_config_on_the_production_port_is_denied",
        ),
    ),
    Mutant(
        # 포트를 읽지 못한 설정을 지나보낸다 — 막는 쪽이어야 한다(GP7)
        name="guard-production-unreadable-config-port-allowed",
        path="tools/guard_production.py",
        old="            return _unread_port(str(chosen))\n",
        new="            return None\n",
        tests=(
            "tests/test_guard_production.py::test_gp7_a_config_whose_port_cannot_be_read_is_denied",
        ),
    ),
    Mutant(
        # 셸이 이름을 만드는 옵션 낱말(`--port$E`)을 지나보낸다(GP8)
        name="guard-production-shell-option-name-allowed",
        path="tools/guard_production.py",
        old="        if shaped is not None:\n",
        new="        if False:\n",
        tests=(
            "tests/test_guard_production.py::test_gp8_an_option_name_the_shell_builds_is_denied",
        ),
    ),
    Mutant(
        # 값이 갈리는 되풀이에서 rcm 이 어느 값을 쓰는지 몰라도 마지막 값을 믿는다 — 두 옵션에
        # 걸치는 `--d` 뒤의 시험 값이 앞의 운영 값을 덮은 것처럼 보인다(GP5 `UnsureOption`)
        name="guard-production-unsure-repeat-trusted",
        path="tools/guard_production.py",
        old="    if len({value for _, value in hits}) > 1 and not all(\n",
        new="    if False and not all(\n",
        tests=(
            "tests/test_guard_production.py::"
            "test_gp5_a_repeated_option_the_hook_cannot_read_surely_is_denied",
        ),
    ),
    Mutant(
        # 빈 `--config=` 를 경로로 읽는다 — rcm 에게는 `--config` 가 없는 것이라 탐색이 운영
        # 설정까지 내려간다(GP5)
        name="guard-production-empty-config-read-as-a-path",
        path="tools/guard_production.py",
        old=(
            "    # 빈 `--config=` 는 CLI 에게 `--config` 가 없는 것이다"
            "(`find_server_config` 의 `if explicit`)\n"
            '    config = _option_value(argv, ("--config", "-c"), subcommand) or None\n'
        ),
        new=(
            "    # 빈 `--config=` 는 CLI 에게 `--config` 가 없는 것이다"
            "(`find_server_config` 의 `if explicit`)\n"
            '    config = _option_value(argv, ("--config", "-c"), subcommand)\n'
        ),
        tests=("tests/test_guard_production.py::test_gp5_an_empty_value_is_read_as_rcm_reads_it",),
    ),
    Mutant(
        # 빈 `--data-dir ""` 를 경로가 아닌 것으로 본다 — rcm 은 작업 폴더를 연다(GP5)
        name="guard-production-empty-data-dir-not-the-working-folder",
        path="tools/guard_production.py",
        old=(
            '    if data is not None:  # 빈 `--data-dir ""` 도 값이다 — CLI 는 작업 폴더를 연다\n'
            '        return _norm(cwd) if data == "" else _as_path(data, cwd)\n'
        ),
        new=(
            '    if data is not None:  # 빈 `--data-dir ""` 도 값이다 — CLI 는 작업 폴더를 연다\n'
            "        return _as_path(data, cwd)\n"
        ),
        tests=("tests/test_guard_production.py::test_gp5_an_empty_value_is_read_as_rcm_reads_it",),
    ),
    Mutant(
        # 두 옵션 이상의 앞부분(`--d`)도 틀림없이 지키는 옵션이라고 본다(GP5 `_surely_reads_as`)
        name="guard-production-ambiguous-prefix-taken-as-sure",
        path="tools/guard_production.py",
        old="    return len(matches) == 1 and matches[0] in names\n",
        new="    return any(name in names for name in matches)\n",
        tests=(
            "tests/test_guard_production.py::"
            "test_gp5_a_repeated_option_the_hook_cannot_read_surely_is_denied",
        ),
    ),
    Mutant(
        # 훅이 찾지 못한 설정 파일을 읽지 못한 것으로 보고 막는다 — rcm 은 그 파일이 없으면
        # 뜨지 않고, test-server.md 의 `--config $D/server.toml` 띄우기 줄이 막힌다(GP7)
        name="guard-production-missing-config-port-denied",
        path="tools/guard_production.py",
        old="    elif not chosen.is_file():\n",
        new="    elif False:\n",
        tests=(
            "tests/test_guard_production.py::test_gp7_a_config_file_the_hook_cannot_find_passes",
        ),
    ),
    Mutant(
        # 맨 앞이 셸 글자라 펼친 뒤 옵션이 될 수 있는 낱말(`$E--port` · `{--port,8787}` ·
        # `add $NAME`)을 보지 않는다 — `-` 로 시작하는 낱말만 본다(GP9, P3 2라운드 F1)
        name="guard-production-shell-word-start-allowed",
        path="tools/guard_production.py",
        old="        elif token[:1] in _SHAPED_START:\n",
        new="        elif False:\n",
        tests=(
            "tests/test_guard_production.py::"
            "test_gp9_a_word_the_shell_can_turn_into_an_option_is_denied",
        ),
    ),
    Mutant(
        # 값을 받는 옵션의 다음 낱말도 옵션이 될 수 있다고 본다 — test-server.md 의
        # `--config $D/server.toml` 이 막힌다(GP9)
        name="guard-production-option-value-read-as-a-word",
        path="tools/guard_production.py",
        old="                index += 2  # 값 자리",
        new="                index += 1  # 값 자리",
        tests=(
            "tests/test_guard_production.py::"
            "test_gp9_a_value_a_redirection_or_a_plain_start_still_passes",
        ),
    ),
    Mutant(
        # 글자 그대로의 설정 경로가 없어도 지나보낸다 — 앞 조각이 운영 설정을 그 자리에
        # 복사할 수 있다(GP10, P3 2라운드 F2)
        name="guard-production-missing-plain-config-allowed",
        path="tools/guard_production.py",
        old="    if path is None or inside(path, prod_config_dir) or path.is_file():\n",
        new="    if True:\n",
        tests=(
            "tests/test_guard_production.py::"
            "test_gp10_a_plain_config_path_that_is_not_there_is_denied",
        ),
    ),
    Mutant(
        # 폴더인 `./rcm.toml` 을 설정으로 센다 — rcm 은 건너뛰고 운영 설정까지 간다(GP11, F3)
        name="guard-production-local-config-folder-counted",
        path="tools/guard_production.py",
        old='    return (cwd / "rcm.toml").is_file()\n',
        new='    return (cwd / "rcm.toml").exists()\n',
        tests=(
            "tests/test_guard_production.py::"
            "test_gp11_a_local_rcm_toml_folder_is_skipped_as_rcm_skips_it",
            "tests/test_guard_production.py::"
            "test_gp11_the_hook_entry_counts_a_local_rcm_toml_folder_as_absent",
        ),
    ),
    Mutant(
        # 폴더인 XDG 후보에서 `data_dir` 을 찾는다 — rcm 은 건너뛰고 운영 설정까지 간다(GP11)
        name="guard-production-xdg-config-folder-counted",
        path="tools/guard_production.py",
        old="        if candidate.is_file():  # rcm 은 폴더인 후보를",
        new="        if candidate.exists():  # rcm 은 폴더인 후보를",
        tests=("tests/test_guard_production.py::test_gp11_an_xdg_candidate_folder_is_skipped",),
    ),
    Mutant(
        # 폴더인 XDG 후보에서 포트를 찾는다 — 찾지 못한 파일로 보고 포트를 판정하지 않는다(GP11)
        name="guard-production-xdg-port-folder-counted",
        path="tools/guard_production.py",
        old="            if candidate.is_file() or inside(candidate, prod.config_dir):\n",
        new="            if candidate.exists() or inside(candidate, prod.config_dir):\n",
        tests=("tests/test_guard_production.py::test_gp11_an_xdg_candidate_folder_is_skipped",),
    ),
    Mutant(
        # 폴더인 `~/.config/rcm/server.toml` 을 설정으로 센다 — rcm 은 설정 없이 8787 로 뜬다
        # (GP11)
        name="guard-production-legacy-config-folder-counted",
        path="tools/guard_production.py",
        old="        chosen = legacy if legacy.is_file() else None",
        new="        chosen = legacy if legacy.exists() else None",
        tests=(
            "tests/test_guard_production.py::"
            "test_gp11_a_legacy_config_folder_means_no_config_and_the_default_port",
        ),
    ),
    # ── dev-lite OP — 머신 목록이 다른 풀의 프리셋을 「보고 없음」으로 보이던 것(2026-11-29) ──
    Mutant(
        # 다른 풀 프리셋의 `report_missing` 을 그대로 둔다 — 0.13 워커의 머신 행이 다시
        # 「21 no report」가 된다
        name="op-machines-other-pool-dropped",
        path="src/remote_ci_monitor/capabilities.py",
        old="            and not pool_takes(preset, view.pool)\n",
        new="            and False\n",
        tests=(
            "tests/test_machines_other_pool.py::test_op1_a_preset_of_another_pool_is_other_pool_not_report_missing",
            "tests/test_machines_other_pool.py::test_op1_before_any_report_another_pools_preset_is_other_pool",
        ),
    ),
    Mutant(
        # 보고가 판정한 프리셋까지 other_pool 로 덮는다 — `/api/status` 의 `eligible_count` 와
        # doctor 의 any-capable 힌트(TD20)가 옛 워커의 eligible 을 잃는다
        name="op-machines-other-pool-overrides-report",
        path="src/remote_ci_monitor/capabilities.py",
        old="            v.code == cap.CODE_REPORT_MISSING\n            and view.kind",
        new="            v.code is not None\n            and view.kind",
        tests=(
            "tests/test_machines_other_pool.py::test_op1_a_report_that_judged_the_other_pools_preset_keeps_its_verdict",
            "tests/test_server_m5n.py::test_status_carries_the_generation_and_a_summary_per_machine",
        ),
    ),
    Mutant(
        # 받는 풀 판정이 `pools` 를 안 본다 — `pools` 로 그 풀도 받는 프리셋이 other_pool 로 보이고
        # `/worker/spec` 에서도 빠진다
        name="op-machines-pools-ignored",
        path="src/remote_ci_monitor/capabilities.py",
        old="or preset.pool == pool or pool in preset.pools\n",
        new="or preset.pool == pool\n",
        tests=(
            "tests/test_machines_other_pool.py::test_op2_presets_the_pool_takes_keep_report_missing_without_a_report",
            "tests/test_machines_other_pool.py::test_op2_presets_the_pool_takes_are_judged_from_the_report",
        ),
    ),
    Mutant(
        # 짧은 글이 코드 그대로다 — 표가 `21 other_pool` 을 보인다
        name="op-machines-other-pool-text-is-the-code",
        path="src/remote_ci_monitor/core/render_text.py",
        old='        return "other pool"\n',
        new='        return "other_pool"\n',
        tests=(
            "tests/test_machines_other_pool.py::test_op4_the_text_of_other_pool_is_short",
            "tests/test_machines_other_pool.py::test_op1_op4_the_summary_does_not_count_other_pool_as_no_report",
        ),
    ),
    # ── setup 그물 밖: 글만 다루는 명령 (2026-11-29, SN 카드) ──
    Mutant(
        # 그물이 글만 다루는 명령도 본다 — `echo "… rcm setup …" > note.txt` 가 다시 막힌다(SN1)
        name="guard-setup-net-text-only-ignored",
        path="tools/guard_production.py",
        old="    if _only_text(command):\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::test_sn1_text_that_only_mentions_rcm_setup_passes",
            "tests/test_guard_production_setup.py::test_sn3_the_verdict_follows_where_the_words_stand",
        ),
    ),
    Mutant(
        # 명령 자리의 이름을 보지 않는다 — `echo 'rcm setup' | sh` 가 글로 지나간다(SN2 · SN3)
        name="guard-setup-net-text-only-any-command",
        path="tools/guard_production.py",
        old="        if value not in _TEXT_COMMANDS:\n",
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
            "tests/test_guard_production_setup.py::test_sn3_the_verdict_follows_where_the_words_stand",
        ),
    ),
    Mutant(
        # 명령 치환 · `${` 를 글로 본다 — `echo "$(rcm setup)"` 이 지나간다(SN2)
        name="guard-setup-net-text-only-substitution-trusted",
        path="tools/guard_production.py",
        old="    if any(piece in command for piece in _TEXT_UNSAFE):\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
        ),
    ),
    Mutant(
        # 따옴표 없는 heredoc 몸의 역슬래시를 믿는다 — 셸이 이은 끝 낱말 줄 뒤의 명령을 몸으로
        # 본다(SN2)
        name="guard-setup-net-heredoc-backslash-trusted",
        path="tools/guard_production.py",
        old='        if not quoted and "\\\\" in line:\n',
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
        ),
    ),
    Mutant(
        # 리다이렉션이 쓰는 자리를 보지 않는다 — `echo 'rcm setup' > ~/.zshenv` 가 지나간다(SN2)
        name="guard-setup-net-text-write-target-trusted",
        path="tools/guard_production.py",
        old="            if value not in _TEXT_WRITES or not _text_target_ok(target):\n",
        new="            if value not in _TEXT_WRITES:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
        ),
    ),
    Mutant(
        # 명령 없는 리다이렉션을 글로 본다 — zsh 는 거기에 NULLCMD · READNULLCMD 를 돌린다(SN2)
        name="guard-setup-net-null-command-allowed",
        path="tools/guard_production.py",
        old="            if redirected and not has_command:  # zsh",
        new="            if False:  # zsh",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
        ),
    ),
    Mutant(
        # 따옴표 밖 역슬래시를 글자로 읽는다 — `\'` 가 따옴표를 열어 둘째 줄의 명령을 숨긴다(SN2)
        name="guard-setup-net-backslash-read-as-a-letter",
        path="tools/guard_production.py",
        old='        if char == "\\\\" or char == "#":\n',
        new='        if char == "#":\n',
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
        ),
    ),
    Mutant(
        # 따옴표 밖 `#` 를 글자로 읽는다 — 주석 속 따옴표가 다음 줄의 명령을 숨긴다(SN2)
        name="guard-setup-net-comment-read-as-a-letter",
        path="tools/guard_production.py",
        old='        if char == "\\\\" or char == "#":\n',
        new='        if char == "\\\\":\n',
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
        ),
    ),
    Mutant(
        # 겹따옴표 안 역슬래시를 믿는다 — `\"` 로 짝이 어긋난 따옴표가 둘째 줄을 숨긴다(SN2)
        name="guard-setup-net-escaped-quote-trusted",
        path="tools/guard_production.py",
        old='            if char == \'"\' and "\\\\" in quoted:\n',
        new="            if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
        ),
    ),
    # ── setup 그물 밖의 우회 닫기 (2026-11-29, P2-2 · 검증자 둘) ──
    Mutant(
        # `$'` · `$"` · `$~` 를 글로 본다 — ANSI-C 따옴표의 `\'` 로 짝이 어긋난 줄이 지나간다
        name="guard-setup-net-ansi-c-quote-trusted",
        path="tools/guard_production.py",
        old='_TEXT_UNSAFE = ("`", "$(", "${", "$[", "$\'", \'$"\', "$~")\n',
        new='_TEXT_UNSAFE = ("`", "$(", "${", "$[")\n',
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_quotes_the_shell_may_read_otherwise_go_to_the_net",
        ),
    ),
    Mutant(
        # 홑따옴표 안 역슬래시를 믿는다 — 셸과 같게 읽는다고 확신하지 못하는 꼴이 글로 지나간다
        name="guard-setup-net-single-quote-backslash-trusted",
        path="tools/guard_production.py",
        old='            if char == "\'" and "\\\\" in quoted:\n',
        new="            if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_quotes_the_shell_may_read_otherwise_go_to_the_net",
        ),
    ),
    Mutant(
        # `uniq` 를 글만 다루는 명령으로 센다 — `uniq IN ~/.zshenv` 가 둘째 인자 파일을 쓴다
        name="guard-setup-net-uniq-trusted",
        path="tools/guard_production.py",
        old='        "cat", "cd", "cut", "echo", "false", "grep", "head", "ls", "tail", "tr", '
        '"true",\n',
        new='        "cat", "cd", "cut", "echo", "false", "grep", "head", "ls", "tail", "tr", '
        '"true", "uniq",\n',
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_writes_the_guard_cannot_place_go_to_the_net",
        ),
    ),
    Mutant(
        # `cd` 뒤의 상대 경로 쓰기를 믿는다 — `cd .git/hooks && … > post-commit` 이 지나간다
        name="guard-setup-net-cd-relative-write-trusted",
        path="tools/guard_production.py",
        old="    if changes_dir and relative_write:\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_writes_the_guard_cannot_place_go_to_the_net",
        ),
    ),
    Mutant(
        # 서비스 폴더를 글자 그대로 견준다 — APFS 에서 같은 `~/library/launchagents` 가 지나간다
        name="guard-setup-net-run-place-case-trusted",
        path="tools/guard_production.py",
        old="        if part.casefold() in _TEXT_RUN_PLACES or (\n",
        new="        if part in _TEXT_RUN_PLACES or (\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_writes_the_guard_cannot_place_go_to_the_net",
            "tests/test_guard_production_setup.py::"
            "test_sn2_text_next_to_something_that_can_run_it_is_denied",
        ),
    ),
    Mutant(
        # 쓰는 자리의 ASCII 밖 글자를 믿는다 — 파일 시스템이 무시하는 U+200C 가 서비스 폴더를 숨긴다
        name="guard-setup-net-non-ascii-target-trusted",
        path="tools/guard_production.py",
        old="    if not target.isascii():\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_writes_the_guard_cannot_place_go_to_the_net",
        ),
    ),
    Mutant(
        # 쓰는 자리의 zsh `^` 부정 글롭을 믿는다 — EXTENDED_GLOB 에서 `> ~/Library/^zzz/x.plist` 가
        # MULTIOS 로 LaunchAgents 를 포함한 맞는 폴더마다 쓴다(PR #309 P3 2라운드)
        name="guard-setup-net-caret-glob-target-trusted",
        path="tools/guard_production.py",
        old='any(c in path for c in "$*?[]{}~!^")',
        new='any(c in path for c in "$*?[]{}~!")',
        tests=(
            "tests/test_guard_production_setup.py::"
            "test_sn2_writes_the_guard_cannot_place_go_to_the_net",
        ),
    ),
    Mutant(
        # FT1 finish 를 답을 받기 전에 「가 봤다」 로 친다 — 첫 finish 가 떠 있는 동안 D 의 등록
        # 대기 상한이 큐를 끊어 끝난 잡의 결과를 잃는다
        name="finish-tried-before-the-answer",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                try:  # mutcheck: finish-tried-before-the-answer\n",
        new="                self.finish_tried = True\n                try:\n",
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_ft1_the_300s_cap_does_not_cut_off_a_finish_whose_answer_is_on_the_way",
            "tests/test_worker_outbox_m5tb.py::"
            "test_ft2_a_finish_whose_answer_never_comes_is_cut_off_after_the_owed_finish_cap",
        ),
    ),
    Mutant(
        # FT3 성공한 finish 만 「가 봤다」 로 친다 — 상한 뒤 떠 있던 finish 가 503 을 받아도 빚이
        # 남아 등록 대기가 큐를 끊지 않고, 같은 finish 를 한 번 더 보낸다
        name="finish-tried-only-on-success",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                finally:  # mutcheck: finish-tried-only-on-success\n",
        new=(
            "                except BaseException:\n"
            "                    raise\n"
            "                else:\n"
        ),
        tests=(
            "tests/test_worker_outbox_m5tb.py::"
            "test_ft3_a_finish_answered_by_a_timeout_counts_as_tried_in_the_registration_wait"
            "[server_error]",
        ),
    ),
    # ── 심볼릭 링크를 거친 링크 (fix/materialize-hardlink-through-symlink) ──
    Mutant(
        # 줄인 글자 검사를 뺀다 — 3.11 의 filter="data" 만 남아 심볼릭 링크를 거쳐 워크스페이스
        # 밖을 가리키는 하드 링크 · 심볼릭 링크가 풀린다
        name="hl-link-filter-skips-the-created-path",
        path="src/remote_ci_monitor/materialize.py",
        old="    if not (lexical_ok and _inside(resolved, dest)):\n",
        new="    if False:\n",
        tests=(
            "tests/test_materialize_link_escape.py",
            "tests/test_worker_vectors_m5u.py::test_the_snapshot_tar_filter_matches_the_vector",
        ),
    ),
    Mutant(
        # 대상이 없는 하드 링크의 KeyError 를 거절로 바꾸지 않는다 — 맨 KeyError 가 워커 밖으로
        # 나가고 만들다 만 워크스페이스가 남는다
        name="hl-missing-link-target-leaks-keyerror",
        path="src/remote_ci_monitor/materialize.py",
        old="                except KeyError as e:\n"
        "                    raise LinkTargetMissingError(",
        new="                except NotImplementedError as e:\n"
        "                    raise LinkTargetMissingError(",
        tests=(
            "tests/test_materialize_link_escape.py",
            "tests/test_worker_vectors_m5u.py::test_the_snapshot_tar_filter_matches_the_vector",
        ),
    ),
    Mutant(
        # 자기 경로가 대상 폴더인 링크를 통과시킨다 — 3.11 은 그 링크를 풀거나 다른 갈래로
        # 거절하고, 3.14 와 답이 갈린다
        name="hl-link-at-destination-allowed",
        path="src/remote_ci_monitor/materialize.py",
        old="    if own == dest:\n        raise tarfile.OutsideDestinationError(member, own)\n",
        new="    if False:\n        raise tarfile.OutsideDestinationError(member, own)\n",
        tests=(
            "tests/test_materialize_link_escape.py",
            "tests/test_worker_vectors_m5u.py::test_the_snapshot_tar_filter_matches_the_vector",
        ),
    ),
    # ── M5u PR4 — Python 앞단(worker_launch · 관문, docs/m5u-workplan.md §7.6) ──
    Mutant(
        # 관문 한 줄을 서버 찾기 갈래 뒤로 — auto 머신이 A1(또는 mDNS)부터 타고 M5u 줄이 안 나온다
        name="m5u-gate-after-discovery",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "    worker_launch.refuse_unsupported(cfg)  # mutcheck: m5u-gate-after-discovery\n"
            "    if cfg.wants_discovery:\n"
            "        if not cfg.pair_secret:\n"
            "            # A1 · A3 — mDNS 질의 전에 거절한다(M5t-c 결정 283 · 315)\n"
            "            raise ConfigError(A1_UNPAIRED_AUTO_WORKER)"
            "  # mutcheck: unpaired-auto-worker-discovers\n"
            "        handed = _found_server_from_boot()\n"
            "        if handed:\n"
            "            cfg.server = handed\n"
            "        cfg.discovered_server = True  # type: ignore[attr-defined]\n"
            "    return cfg\n"
        ),
        new=(
            "    if cfg.wants_discovery:\n"
            "        if not cfg.pair_secret:\n"
            "            raise ConfigError(A1_UNPAIRED_AUTO_WORKER)\n"
            "        handed = _found_server_from_boot()\n"
            "        if handed:\n"
            "            cfg.server = handed\n"
            "        cfg.discovered_server = True  # type: ignore[attr-defined]\n"
            "    worker_launch.refuse_unsupported(cfg)\n"
            "    return cfg\n"
        ),
        tests=(
            "tests/test_worker_launch_m5u.py::"
            "test_rw32_b_auto_or_empty_server_is_refused_before_discovery",
        ),
    ),
    Mutant(
        # 관문의 셋째 조건(`https://`)이 빠진다 — TLS 없는 Rust 워커가 그 서버로 exec 된다
        name="m5u-gate-allows-https",
        path="src/remote_ci_monitor/worker_launch.py",
        old=(
            '    if cfg.server.strip().lower().startswith("https://"):'
            "  # mutcheck: m5u-gate-allows-https\n"
        ),
        new="    if False:\n",
        tests=("tests/test_worker_launch_m5u.py::test_rw32_e_https_server_is_refused",),
    ),
    Mutant(
        # 관문이 아무것도 보지 않는다 — 짝지은(`pair_secret`) 설정이 Rust 로 exec 된다
        name="m5u-paired-config-runs-rust",
        path="src/remote_ci_monitor/worker_launch.py",
        old=(
            '    if getattr(cfg, "implementation", "python") != "rust":'
            "  # mutcheck: m5u-paired-config-runs-rust\n"
        ),
        new="    if True:\n",
        tests=(
            "tests/test_worker_launch_m5u.py::test_rw32_a_a_field_rust_does_not_know_is_refused",
        ),
    ),
    Mutant(
        # 쓸 수 없는 바이너리에서 Python 워커로 물러난다(결정 362 위반)
        name="m5u-impl-falls-back-to-python",
        path="src/remote_ci_monitor/worker_launch.py",
        old="        return 2  # mutcheck: m5u-impl-falls-back-to-python\n",
        new="        return None\n",
        tests=(
            "tests/test_worker_launch_m5u.py::"
            "test_rw23_a_bad_binary_stops_before_start_and_never_falls_back_to_python",
        ),
    ),
    Mutant(
        # 토큰이 넘기기 fd 대신 exec argv 로 간다 — `ps` · `/proc/<pid>/cmdline` 에 보인다
        name="m5u-handoff-token-in-argv",
        path="src/remote_ci_monitor/worker_launch.py",
        old="    fd = handoff_fd(doc)  # mutcheck: m5u-handoff-token-in-argv\n",
        new=(
            "    fd = handoff_fd(doc)\n"
            '    follow_argv = [*follow_argv, "--token", str(doc["token"])]\n'
        ),
        tests=(
            "tests/test_worker_launch_m5u.py::"
            "test_rw23_exec_argv_tail_is_the_original_argv_and_the_token_is_only_in_the_fd",
        ),
    ),
    # ── M5u PR4 — Rust 워커 기동(넘기기 · HTTP · 등록 · 다시 실행, §7.5) ──
    Mutant(
        # §7.5 덧붙임 — HTTP 클라이언트가 3xx 의 `Location` 으로 다시 보낸다: Bearer 토큰이 다른
        # 호스트로 간다(Q11 (a) + (a1))
        name="rs-follows-redirect",
        path="rust/rcmw/src/http.rs",
        old=(
            '    read_response(&mut r, req.method == "HEAD", sink) // mutcheck: rs-follows-redirect'
        ),
        new=(
            '    let resp = read_response(&mut r, req.method == "HEAD", None)?;\n'
            "    if (300..400).contains(&resp.status) {\n"
            '        if let Some(b) = resp.header("location").and_then(|l| Base::parse(l).ok()) {\n'
            "            let again = Request {\n"
            '                method: "GET",\n'
            '                path: "/",\n'
            "                headers: req.headers.clone(),\n"
            "                body: Body::Empty,\n"
            "                timeout: req.timeout,\n"
            "            };\n"
            "            return send(&b, again, sink);\n"
            "        }\n"
            "    }\n"
            "    Ok(resp)"
        ),
        tests=("http::tests::rw11_a_redirect_is_returned_not_followed",),
        runner="cargo",
    ),
    Mutant(
        # §7.5 덧붙임 — 넘기기 문서의 모르는 키를 무시한다: 더 새 rcm 이 넘긴 설정(예:
        # `pair_secret`)을 Rust 가 모르는 채 돈다
        name="rs-handoff-unknown-key-ignored",
        path="rust/rcmw/src/handoff.rs",
        old="    if !extra.is_empty() { // mutcheck: rs-handoff-unknown-key-ignored",
        new="    if false {",
        tests=("handoff::tests::rw32_d_an_unknown_key_is_refused_not_ignored",),
        runner="cargo",
    ),
    Mutant(
        # §7.5 덧붙임(`m5q-worker-restart-keeps-follow-env` 의 짝) — 다시 실행 때 따라가기 변수를
        # 지우지 않는다: 설치본 부트로더가 옛 따라가기 상태를 물려받는다
        name="rs-restart-keeps-follow-env",
        path="rust/rcmw/src/restart.rs",
        old=(
            "        .filter(|(k, _)| !restart.drop_env.iter()"
            ".any(|d| k.as_bytes() == d.as_bytes()))"
            " // mutcheck: rs-restart-keeps-follow-env"
        ),
        new="        .filter(|_| true)",
        tests=(
            "restart::tests::rw21_",
            "worker::tests::rl13_version_409_while_following_execs_the_restart",
        ),
        runner="cargo",
    ),
    Mutant(
        # `m5q-worker-follow-not-a-worker-exit` 의 Rust 짝(§7.5 의 PR4 몫) — 기동 등록의 버전 409 가
        # 따라가는데도 앞단 exec 가 아니라 종료로 끝난다
        name="rs-m5q-worker-follow-not-a-worker-exit",
        path="rust/rcmw/src/worker.rs",
        old=(
            "    let err = restart::exec(&h.restart, &env.environ, env.now as u64, env.execve);"
            " // mutcheck: rs-m5q-worker-follow-not-a-worker-exit"
        ),
        new=(
            '    let err = std::io::Error::other("not followed");\n'
            "    return Exit::new(2, e.message.clone());"
        ),
        tests=("worker::tests::rl13_version_409_while_following_execs_the_restart",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 늦게 온 heartbeat
        # 답(이미 적용한 seq 이하)의 취소 · 멈춤도 적용한다
        name="rs-stale-hb-response-applied",
        path="rust/rcmw/src/worker.rs",
        old=("        if seq > st.hb_applied { // mutcheck: rs-stale-hb-response-applied"),
        new="        if seq > 0 {",
        tests=("worker::tests::rw13_rl50_a_stale_heartbeat_answer_does_not_apply_cancel_or_pause",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — heartbeat 답의
        # closed_jobs 를 W4 표로 읽지 않는다
        name="rs-closed-jobs-ignored",
        path="rust/rcmw/src/worker.rs",
        old=(
            '        self.apply_closed_jobs(out.get("closed_jobs"));'
            " // mutcheck: rs-closed-jobs-ignored"
        ),
        new='        let _ = out.get("closed_jobs");',
        tests=(
            "worker::tests::rw15_rl21_rl35_the_heartbeat_answer_closes_jobs_through_the_w4_table",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 서버가 lost 로
        # 닫은 일반 잡(취소 요청 없음)도 멈춘다
        name="rs-job-closed-kills-running",
        path="rust/rcmw/src/worker.rs",
        old=(
            '        } else if state == "lost" && (self.irreversible || had_cancel) {'
            " // mutcheck: rs-job-closed-kills-running"
        ),
        new='        } else if state == "lost" {',
        tests=("worker::tests::rw15_rl10_rl35_the_w4_table_stops_only_what_it_must",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 서버가 기록한 끝
        # 상태 · cancelled 로 닫은 잡을 멈추지 않는다
        name="rs-closed-by-server-cancels",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            self.closed_stop.store(true, Ordering::SeqCst);"
            " // mutcheck: rs-closed-by-server-cancels"
        ),
        new="            let _ = &self.closed_stop;",
        tests=("worker::tests::rw15_rl10_rl35_the_w4_table_stops_only_what_it_must",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 펜싱된 프로세스가
        # 앞의 종료 코드를 그대로 둔다(종료 0 이 아니다 — 감독자가
        # 되살려 핑퐁)
        name="rs-fenced-exit-nonzero",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        self.exit_code.store(0, Ordering::SeqCst); // mutcheck: rs-fenced-exit-nonzero"
        ),
        new="        let _ = &self.exit_code;",
        tests=("worker::tests::rw15_a_fenced_heartbeat_stops_every_lane_with_exit_zero",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 등록하지 못한
        # 시작이 제 세션 폴더를 남긴다(재시작 루프마다 등록 목록이
        # 는다)
        name="rs-failed-start-keeps-its-folder",
        path="rust/rcmw/src/worker.rs",
        old=("                    dir.drop_own(); // mutcheck: rs-failed-start-keeps-its-folder"),
        new="                    std::mem::forget(dir);",
        tests=(
            "worker::tests::rw25_p6_gap1_a_start_that_cannot_register_leaves_no_session_folder",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 끝난 잡의 로그가
        # 5xx 로 막혀도 300초 뒤 finish 를 먼저 보내지 않는다
        name="rs-finish-waits-forever",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        age >= FINISH_HOLD_SECONDS && f.last_5xx // mutcheck: rs-finish-waits-forever"
        ),
        new="        false",
        tests=("sender::tests::rw14_rl40_rl46_the_finish_goes_first_after_300s_of_5xx",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — finish 가 먼저 갈
        # 때 남은 로그를 말하지 않는다
        name="rs-left-behind-unsaid",
        path="rust/rcmw/src/sender.rs",
        old=("            self.say_left_behind(); // mutcheck: rs-left-behind-unsaid"),
        new="            let _ = ();",
        tests=("sender::tests::rw14_rl40_rl46_the_finish_goes_first_after_300s_of_5xx",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 2xx 의 offset 대신
        # 제가 보낸 바이트 수로 acked 를 올린다(오프셋 질의가 아무것도
        # 못 바꾼다)
        name="rs-log-acked-own-count",
        path="rust/rcmw/src/sender.rs",
        old=(
            "                            Some(n) => s.acked = (n.max(0) as u64).min(s.written),"
            " // mutcheck: rs-log-acked-own-count"
        ),
        new="                            Some(_) => s.acked += piece.len() as u64,",
        tests=(
            "sender::tests::rw3_a_resumed_queue_asks_for_the_offset_first",
            "sender::tests::rw11_rl16_rl36_the_steps_go_phase_log_finish_with_offsets",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 펜싱된 프로세스가
        # 좁은 확인 대신 원래 결과를 보낸다
        name="rs-fenced-finish-keeps-its-outcome",
        path="rust/rcmw/src/sender.rs",
        old=(
            "                let fenced = self.fenced();"
            " // mutcheck: rs-fenced-finish-keeps-its-outcome"
        ),
        new="                let fenced = false;",
        tests=("sender::tests::rw15_a_fenced_process_sends_only_the_narrow_finish",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 409 log_gap 의
        # expected_offset 을 따르지 않는다
        name="rs-log-gap-not-followed",
        path="rust/rcmw/src/sender.rs",
        old=(
            "                s.acked = ((*expected).max(0) as u64).min(s.written);"
            " // mutcheck: rs-log-gap-not-followed"
        ),
        new="                let _ = (expected, &mut s);",
        tests=("sender::tests::rw11_rl16_rl37_log_gap_resends_from_the_expected_offset",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 닫힌 잡의 finish
        # 409 가 실은 late_result_recorded · hold_released 를 말하지
        # 않는다
        name="rs-late-answer-keys-ignored",
        path="rust/rcmw/src/sender.rs",
        old=("                self.late_answer(&e.body); // mutcheck: rs-late-answer-keys-ignored"),
        new="                let _ = &e.body;",
        tests=("sender::tests::rw11_the_refused_table_for_a_running_session",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 연결 실패도
        # 「서버가 답했다」로 세어 죽은 세션의 등록 대기 300초가
        # 흐른다
        name="rs-local-answer-kept-on-connection-failure",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        f.answered = e.status != 0;"
            " // mutcheck: rs-local-answer-kept-on-connection-failure"
        ),
        new="        f.answered = true;",
        tests=("sender::tests::rw14_rl40_a_connection_failure_keeps_the_order",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 연결 상한 L 이
        # 요청 기한을 한 번만 센다
        name="rs-lower-bound-one-timeout",
        path="rust/rcmw/src/watchdog.rs",
        old=(
            "    timeout_seconds.max(2 * heartbeat_seconds + 3 * HEARTBEAT_DEADLINE_SECONDS + 5)"
            " // mutcheck: rs-lower-bound-one-timeout"
        ),
        new="    timeout_seconds.max(2 * heartbeat_seconds + HEARTBEAT_DEADLINE_SECONDS + 5)",
        tests=("watchdog::tests::rl33_the_connected_floor_is_the_larger_of_t_and_2h_3treq_5",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 자기 멈춤 문턱에서
        # 요청 기한 T_req 를 빼지 않는다
        name="rs-self-stop-ignores-request-timeout",
        path="rust/rcmw/src/watchdog.rs",
        old=(
            "    grace_seconds - (HEARTBEAT_DEADLINE_SECONDS + grace_j + SELF_STOP_SLACK_SECONDS)"
            " // mutcheck: rs-self-stop-ignores-request-timeout"
        ),
        new="    grace_seconds - (grace_j + SELF_STOP_SLACK_SECONDS)",
        tests=(
            "watchdog::tests::rl30_the_threshold_is_g_minus_request_grace_and_slack",
            "watchdog::tests::rl1_rw5_an_irreversible_job_stops_at_g_minus_m_and_not_before",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 표식 잡의 grace_J
        # 를 G 에 맞게 줄이지 않는다
        name="rs-irreversible-grace-not-lowered",
        path="rust/rcmw/src/watchdog.rs",
        old=(
            "    let grace = conf.min(cap).max(1); // mutcheck: rs-irreversible-grace-not-lowered"
        ),
        new="    let grace = conf.max(cap.min(conf));",
        tests=("watchdog::tests::rl56_the_irreversible_grace_is_lowered_to_fit",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 자기 멈춤 경과를
        # 단조 시계로만 잰다(잠든 시간을 못 센다)
        name="rs-self-stop-monotonic-only",
        path="rust/rcmw/src/watchdog.rs",
        old=(
            "    let wgap = (now.0 - ok_wall).max(now.1 - ok_mono);"
            " // mutcheck: rs-self-stop-monotonic-only"
        ),
        new="    let wgap = { let _ = ok_wall; now.1 - ok_mono };",
        tests=(
            "watchdog::tests::rl26_rl27_b_rw5_c_a_sleep_counts_by_the_wall_clock_and_a_wall_step_back_by_the_monotonic",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 표식 잡의
        # proc.json 「띄우는 중」 기록을 못 써도 띄운다(다음
        # 프로세스가 그룹을 「띄운 적 없음」으로 읽는다)
        name="rs-spawning-record-missing-still-spawns",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            if self.irreversible {"
            " // mutcheck: rs-spawning-record-missing-still-spawns"
        ),
        new="            if false {",
        tests=(
            "worker::tests::rw4_c_an_irreversible_job_whose_proc_record_cannot_be_written_is_not_started",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 둘째 라운드(§7.5 프로토콜 고리) — 일반 잡도 자기
        # 멈춤으로 멈춘다
        name="rs-self-stop-all-jobs",
        path="rust/rcmw/src/watchdog.rs",
        old=("        if !j.irreversible || j.stopped { // mutcheck: rs-self-stop-all-jobs"),
        new="        if j.stopped {",
        tests=("watchdog::tests::rl1_rw5_an_irreversible_job_stops_at_g_minus_m_and_not_before",),
        runner="cargo",
    ),
    # ── M5u PR4 셋째 라운드 — 시험 선택기(§7.6) ──
    Mutant(
        # 선택기가 쓸 수 없는 Rust 바이너리를 세션 오류로 만들지 않는다 — 워커가 시작하지 못하거나
        # 엉뚱한 바이너리로 도는데도 세션이 시작한다
        name="m5u-selector-skips-missing-binary",
        path="tests/conftest.py",
        old="    if problem is not None:  # mutcheck: m5u-selector-skips-missing-binary\n",
        new="    if False:\n",
        tests=(
            "tests/test_e2e_worker_impl_m5u.py::"
            "test_rw26_b_the_selector_refuses_a_binary_it_cannot_run",
            "tests/test_worker_golden_m5u.py::"
            "test_the_selector_ends_the_session_with_an_error_instead_of_skipping",
        ),
    ),
    Mutant(
        # 선택기가 모든 시험에 `test-knobs` 빌드를 준다 — 배포와 다른 바이너리로 매트릭스가 돈다
        name="m5u-knob-binary-everywhere",
        path="tests/conftest.py",
        old=(
            '    if nodeid.split("[", 1)[0] in RUST_KNOB_TESTS:'
            "  # mutcheck: m5u-knob-binary-everywhere\n"
        ),
        new="    if True:\n",
        tests=(
            "tests/test_e2e_worker_impl_m5u.py::"
            "test_rw26_d_only_the_knob_tests_get_the_test_knobs_build",
        ),
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — finish 먼저의 줄이 남은 로그 바이트 수를
        # 말하지 않는다
        name="rs-left-log-unsaid",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        if !log_stopped && pending > 0 { // mutcheck: rs-left-log-unsaid\n"
            '            parts.push(format!("the last {pending} bytes of '
            'the log (log_complete is false)"));'
        ),
        new=(
            "        if !log_stopped && pending > 0 {\n            parts.push("
            '"the log".to_string());'
        ),
        tests=("sender::tests::rw14_rl40_rl46_the_finish_goes_first_after_300s_of_5xx",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 연결 실패만 받은 큐도 300초 뒤 finish 를 먼저
        # 보낸다
        name="rs-finish-first-on-connection-failure",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        age >= FINISH_HOLD_SECONDS && f.last_5xx // mutcheck: rs-finish-waits-forever"
        ),
        new="        age >= FINISH_HOLD_SECONDS",
        tests=("sender::tests::rw14_rl40_a_connection_failure_keeps_the_order",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 이어 보내는 큐가 빈 본문 오프셋 질의를
        # 건너뛴다
        name="rs-log-offset-query-skipped",
        path="rust/rcmw/src/sender.rs",
        old=(
            "            return Some(if self.lock_flags().query_first { Step::Query "
            "} else { Step::Log });"
        ),
        new="            return Some(Step::Log);",
        tests=("sender::tests::rw3_a_resumed_queue_asks_for_the_offset_first",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 취소 요청이 있던 일반 잡이 lost 로 닫혀도 계속
        # 돈다
        name="rs-lost-cancel-keeps-running",
        path="rust/rcmw/src/worker.rs",
        old=(
            '        } else if state == "lost" && (self.irreversible || had_cancel) '
            "{ // mutcheck: rs-job-closed-kills-running"
        ),
        new='        } else if state == "lost" && self.irreversible {',
        tests=("worker::tests::rw15_rl10_rl35_the_w4_table_stops_only_what_it_must",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 자기 멈춤 문턱이 G − m 이 아니라 G 다
        name="rs-self-stop-at-g",
        path="rust/rcmw/src/watchdog.rs",
        old=(
            "        if wgap >= self_stop_threshold(g, j.grace_j) as f64 "
            "{ // mutcheck: rs-self-stop-at-g"
        ),
        new="        if wgap >= g as f64 {",
        tests=(
            "watchdog::tests::rl1_rw5_an_irreversible_job_stops_at_g_minus_m_and_not_before",
            "worker::tests::rw5_rl1_the_watchdog_tick_stops_only_irreversible_jobs",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 늦게 온 heartbeat 답의 paused 도 적용한다
        name="rs-stale-hb-paused-applied",
        path="rust/rcmw/src/worker.rs",
        old=("            st.paused = paused; // mutcheck: rs-stale-hb-paused-applied\n        }"),
        new="        }\n        st.paused = paused;",
        tests=("worker::tests::rw13_rl50_a_stale_heartbeat_answer_does_not_apply_cancel_or_pause",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 자기 멈춤이 서버가 닫은 멈춤(closed_stop)으로
        # 보고된다
        name="rs-self-stop-reports-cancelled",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                o.self_stop.store(true, Ordering::SeqCst); // "
            "mutcheck: rs-self-stop-reports-cancelled"
        ),
        new="                o.closed_stop.store(true, Ordering::SeqCst);",
        tests=("worker::tests::rw5_rl1_the_watchdog_tick_stops_only_irreversible_jobs",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 서버가 이미 기록한 finish 를 큐에서 지우지
        # 않고 다시 보낸다
        name="rs-recorded-finish-sent-again",
        path="rust/rcmw/src/worker.rs",
        old=("            if FINISH_RECORDED.contains(&state) && s.ob.state().finish.is_some() {"),
        new="            if false {",
        tests=("worker::tests::rw15_rl10_rl35_the_w4_table_stops_only_what_it_must",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 이어 보내는 큐의 오프셋 질의가 막혀 있으면
        # finish 를 영영 붙잡는다
        name="rs-stuck-query-holds-finish",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        let log_left = self.ob.pending() > 0 || self.lock_flags("
            ").query_first; // mutcheck: rs-stuck-query-holds-finish"
        ),
        new="        let log_left = self.ob.pending() > 0;",
        tests=(
            "sender::tests::rw14_rl46_a_resumed_queue_stuck_on_its_offset_query_sends_the_finish_first",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 끝난 잡의 밀린 phase 가 300초 · 24시간 규칙
        # 밖이라 finish 를 붙잡는다
        name="rs-phase-holds-finish",
        path="rust/rcmw/src/sender.rs",
        old="        let phase = phase && !self.fenced(); // mutcheck: rs-phase-holds-finish",
        new="        let phase = false && phase;",
        tests=(
            "sender::tests::rw14_rl46_a_phase_stuck_on_5xx_lets_the_finish_go_first_after_300s",
            "sender::tests::rw14_d_rl19_b_a_phase_unsent_for_24h_lets_the_finish_go_without_it",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 24시간 창이 지나도 막힌 phase · 로그를 두고
        # finish 를 보내지 않는다
        name="rs-retransmit-window-ignored",
        path="rust/rcmw/src/sender.rs",
        old=("        if age >= RETRANSMIT_SECONDS {\n            if !f.abandon_said {"),
        new="        if false {\n            if !f.abandon_said {",
        tests=(
            "sender::tests::rw14_d_rl19_b_a_phase_unsent_for_24h_lets_the_finish_go_without_it",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 24시간 안에 못 보낸 finish 를 버리지 않고 영영
        # 다시 보낸다
        name="rs-finish-kept-past-24h",
        path="rust/rcmw/src/sender.rs",
        old=(
            "            if step == Step::Finish && self.window_over() { "
            "// mutcheck: rs-finish-kept-past-24h"
        ),
        new="            if false {",
        tests=(
            "sender::tests::rw14_d_rl19_b_a_finish_still_refused_24h_after_the_end_is_dropped_by_the_thread",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 벽시계가 잡의 끝보다 앞인데도 빚진 finish 로
        # 센다
        name="rs-future-end-owes-finish",
        path="rust/rcmw/src/sender.rs",
        old="        if self.proc.epoch() < ended { // mutcheck: rs-future-end-owes-finish",
        new="        if false && self.proc.epoch() < ended {",
        tests=(
            "sender::tests::rw14_e_a_finish_is_not_owed_while_the_wall_clock_is_before_the_end",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 2xx 를 받은 큐가 「서버가 응답하는 중」으로
        # 남는다
        name="rs-dead-answer-kept-after-success",
        path="rust/rcmw/src/sender.rs",
        old=(
            "                f.last_5xx = false;\n                f.answered "
            "= false;\n                f.answered_local = false;\n         "
            "       f.failures = 0;\n                true"
        ),
        new=(
            "                f.last_5xx = false;\n                f.answered_local "
            "= false;\n                f.failures = 0;\n                true"
        ),
        tests=("sender::tests::rw14_a_a_dead_queue_that_got_a_2xx_is_no_longer_answering",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 죽은 세션 D 의 펜싱 답이 이 프로세스를
        # 펜싱한다(W5)
        name="rs-dead-session-fenced-exits",
        path="rust/rcmw/src/sender.rs",
        old=(
            "            match &self.dead {\n                None => self.proc.on_fenced("
            "&what),\n                Some(_) => self.dead_fenced.store(true,"
            " Ordering::SeqCst),\n            }"
        ),
        new=(
            "            self.proc.on_fenced(&what);\n            if self.dead.is_some("
            ") {\n                self.dead_fenced.store(true, Ordering::SeqCst);\n"
            "            }"
        ),
        tests=("sender::tests::rw14_rw15_rl39_a_a_fenced_dead_queue_does_not_fence_this_process",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 못 읽는 스풀을 빈 조각으로 보낸다
        name="rs-unreadable-spool-sent-empty",
        path="rust/rcmw/src/sender.rs",
        old=(
            "                let Some(piece) = piece else {\n             "
            "       return self.spool_unreadable(); // mutcheck: rs-unreadable-spool-sent-empty\n"
            "                };"
        ),
        new="                let piece = piece.unwrap_or_default();",
        tests=(
            "sender::tests::rw9_a_rw14_rl20_b_an_unreadable_spool_is_not_sent_and_the_finish_goes_first_after_300s",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 못 읽는 스풀이 300초 뒤에도 finish 를 붙잡는다
        name="rs-unreadable-spool-holds-finish",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        if f.spool_unreadable && age >= FINISH_HOLD_SECONDS "
            "{ // mutcheck: rs-unreadable-spool-holds-finish"
        ),
        new="        if false && f.spool_unreadable {",
        tests=(
            "sender::tests::rw9_a_rw14_rl20_b_an_unreadable_spool_is_not_sent_and_the_finish_goes_first_after_300s",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 안전망이 finish 를 보내지 않아 잡이 running 에
        # 남는다
        name="rs-run-claimed-error-leaves-job-running",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        if o.finish_sent.load(Ordering::SeqCst) { // mutcheck: "
            "rs-run-claimed-error-leaves-job-running"
        ),
        new="        if true {",
        tests=("worker::tests::rw4_the_safety_net_closes_a_job_whose_workspace_cannot_be_made",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 서버가 펜싱 여부를 모른다는 등록 답에 줄을
        # 남기지 않는다
        name="rs-replaced-unknown-silent",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            Some(Value::Null) => self.log(&format!( // mutcheck: "
            "rs-replaced-unknown-silent"
        ),
        new="            Some(Value::Null) => (|_: String| ())(format!(",
        tests=("worker::tests::rw15_rl12_the_register_answer_says_a_service_worker_was_replaced",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 다른 프로세스를 펜싱했다는 등록 답에 줄을
        # 남기지 않는다
        name="rs-replaced-service-silent",
        path="rust/rcmw/src/worker.rs",
        old="                self.log(&format!( // mutcheck: rs-replaced-service-silent",
        new="                (|_: String| ())(format!(",
        tests=("worker::tests::rw15_rl12_the_register_answer_says_a_service_worker_was_replaced",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 레인이 다시 등록하지 못해 멈출 때 그 종료
        # 코드를 버리고 0 으로 끝난다
        name="rs-m5q-worker-lane-exit-zero",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                            if x.code != 0 {\n               "
            "                 self.exit_code.store(x.code, Ordering::SeqCst);\n"
            "                            }"
        ),
        new="                            if x.code != 0 {}",
        tests=(
            "worker::tests::rl32_a_lane_that_cannot_register_again_ends_the_worker_with_its_exit_code",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 등록이 받은 확인된 D 의 폴더를 지우지 않는다
        name="rs-reported-dead-folder-kept",
        path="rust/rcmw/src/worker.rs",
        old="            s.settle_reported(&previous); // mutcheck: rs-reported-dead-folder-kept",
        new="            let _ = (&s, &previous);",
        tests=(
            "worker::tests::rw14_a_e_rl46_a_dead_queue_answered_5xx_for_300s_is_left_on_disk_and_the_worker_registers",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 죽은 세션 큐를 보내지 않고 등록한다
        name="rs-dead-queue-after-register",
        path="rust/rcmw/src/worker.rs",
        old=("        let registered = self.send_dead_queues().and_then(|_| {"),
        new="        let registered = Ok::<(), Exit>(()).and_then(|_| {",
        tests=(
            "worker::tests::rw14_a_e_rl46_a_dead_queue_answered_5xx_for_300s_is_left_on_disk_and_the_worker_registers",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 서버가 5xx 만 주는 D 의 큐를 300초 뒤에도
        # 기다려 등록하지 않는다
        name="rs-dead-session-wait-forever",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            if answered >= DEAD_SESSION_WAIT_SECONDS { // mutcheck: "
            "rs-dead-session-wait-forever"
        ),
        new="            if false {",
        tests=(
            "worker::tests::rw14_a_e_rl46_a_dead_queue_answered_5xx_for_300s_is_left_on_disk_and_the_worker_registers",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 빚진 finish 를 60초 상한 없이 기다린다
        name="rs-owed-finish-waits-forever",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                let late = now - at >= OWED_FINISH_WAIT_SECONDS; "
            "// mutcheck: rs-owed-finish-waits-forever"
        ),
        new="                let late = false && now - at >= OWED_FINISH_WAIT_SECONDS;",
        tests=(
            "worker::tests::rw14_a_e_rl46_a_dead_queue_answered_5xx_for_300s_is_left_on_disk_and_the_worker_registers",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 죽은 세션의 300초를 벽시계로 잰다(서 있거나
        # 뒤로 가는 벽시계에서 끝나지 않는다)
        name="rs-dead-session-wall-clock",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let mut last = self.mono(); // mutcheck: rs-dead-session-wall-clock\n"
            "        while senders.iter().any(|s| s.alive()) {\n          "
            "  if self.stopping.wait(0.05) {\n                break;\n     "
            "       }\n            let now = self.mono();"
        ),
        new=(
            "        let mut last = self.epoch();\n        while senders.iter("
            ").any(|s| s.alive()) {\n            if self.stopping.wait(0.05) "
            "{\n                break;\n            }\n            let now = "
            "self.epoch();"
        ),
        tests=(
            "worker::tests::rw14_a_e_rl46_a_dead_queue_answered_5xx_for_300s_is_left_on_disk_and_the_worker_registers",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 연결 실패 시간도 300초 창에 센다
        name="rs-dead-session-counts-connection-failures",
        path="rust/rcmw/src/worker.rs",
        old=("            if answering {\n                answered += (now - last).max(0.0);"),
        new=("            if true {\n                answered += (now - last).max(0.0);"),
        tests=(
            "worker::tests::rw14_b_connection_failures_do_not_count_toward_the_dead_queue_window",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 상한의 줄이 로컬 오류(못 읽는 스풀)를 서버
        # 오류로 말한다
        name="rs-local-errors-blamed-on-the-server",
        path="rust/rcmw/src/worker.rs",
        old=(
            '                let why = if local { "server errors or local '
            'errors" } else { "server errors" };'
        ),
        new=(
            '                let why = if false && local { "server errors '
            'or local errors" } else { "server errors" };'
        ),
        tests=(
            "worker::tests::rw14_a_rw9_a_dead_queue_stuck_on_an_unreadable_spool_names_local_errors_too",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 신원을 모르는 D 를 줄 없이 넘긴다
        name="rs-unverified-session-not-logged",
        path="rust/rcmw/src/session.rs",
        old=(
            "            if !dead.verified() {\n                notes.log("
            '&format!(\n                    "dead session {}: process identity '
            "unknown"
        ),
        new=(
            "            if !dead.verified() {\n                (|_: String| "
            '())(format!(\n                    "dead session {}: process identity '
            "unknown"
        ),
        tests=(
            "worker::tests::rw1_rl31_a_dead_session_whose_identity_is_unknown_is_logged_and_listed_unverified",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 멈춘 보고 스레드의 남은 큐를 heartbeat
        # 목록에서 뺀다
        name="rs-halted-queue-left-the-heartbeat",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            if unsent && !self.stopping.is_set() { // mutcheck: "
            "rs-halted-queue-left-the-heartbeat"
        ),
        new="            if false {",
        tests=(
            "worker::tests::rw14_rl14_a_halted_queue_stays_in_the_heartbeat_and_a_stopped_one_leaves_its_folder",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 멈추는 중인데도 남은 큐를 heartbeat 목록에
        # 둔다
        name="rs-stopped-queue-kept-in-the-heartbeat",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            if unsent && !self.stopping.is_set() { // mutcheck: "
            "rs-halted-queue-left-the-heartbeat"
        ),
        new="            if unsent {",
        tests=(
            "worker::tests::rw14_rl14_a_halted_queue_stays_in_the_heartbeat_and_a_stopped_one_leaves_its_folder",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 보내지 못한 보고의 폴더를 지운다(다음
        # 프로세스가 이어 보낼 것이 사라진다)
        name="rs-unsent-finish-folder-dropped",
        path="rust/rcmw/src/worker.rs",
        old="            if unsent { // mutcheck: rs-unsent-finish-folder-dropped",
        new="            if false {",
        tests=(
            "worker::tests::rw14_rl14_a_halted_queue_stays_in_the_heartbeat_and_a_stopped_one_leaves_its_folder",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — 재확인이 그룹이 사라졌다고 확인하고도 좁은
        # 확인 finish 를 보내지 않는다
        name="rs-m5tb-recheck-never-sends",
        path="rust/rcmw/src/worker.rs",
        old=('        match client.finish(job_id, "lost", Value::Null, Value::Null, extra) {'),
        new=(
            "        if true {\n            return verdict;\n        }\n    "
            '    match client.finish(job_id, "lost", Value::Null, Value::Null,'
            " extra) {"
        ),
        tests=(
            "worker::tests::rw1_m5tb_rl45_a_recheck_that_confirms_the_group_gone_sends_the_narrow_finish_for_the_dead_session",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 셋째 라운드(§7.5 프로토콜 고리) — heartbeat 의 답을 보기 전에 ok_at 을
        # 올린다(거절돼도 오른다)
        name="rs-ok-at-before-the-answer",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            if out.is_ok() {\n                me.mark_ok(sent.0,"
            " sent.1);\n            }"
        ),
        new="            me.mark_ok(sent.0, sent.1);",
        tests=("worker::tests::rw13_rl26_a_refused_heartbeat_does_not_move_ok_at_and_a_2xx_does",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — claim 번호를 닫은 뒤 다른 잠금 구간에서
        # running 에 넣는다: 그 사이의 heartbeat 이 「끝난 claim」의 잡을 「없음」으로 센다(R20)
        name="rs-claim-settled-before-running",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                let mut st = self.st(); // mutcheck: rs-claim-settled-before-running\n"
        ),
        new=(
            "                self.st().open_claims.remove(&claim_seq);\n"
            "                let mut st = self.st();\n"
        ),
        tests=(
            "worker::tests::rw13_rl50_r20_the_claimed_job_is_running_in_the_lock_section_that_settles_its_claim",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 끝난 D 큐의 응답 깃발까지 본다: 503 을 받은 채
        # 끝난 큐가 남은 큐의 연결 실패 시간을 300초 창에 센다(RL46)
        name="rs-dead-answer-of-ended-queue-counted",
        path="rust/rcmw/src/worker.rs",
        old="            let answering = senders.iter().any(|s| s.alive() && s.answered().0);",
        new="            let answering = senders.iter().any(|s| s.answered().0);",
        tests=(
            "worker::tests::rw14_rl46_c_the_answer_of_an_ended_dead_queue_does_not_count_toward_the_window",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 죽은 세션 큐의 저장 실패 줄에 `dead session`
        # 머리가 없다(batch-5 #5). 머리는 `session.rs` 가 붙인다 — 그 글을 겨눌 뿐 고치지 않는다
        name="rs-dead-save-unlabelled",
        path="rust/rcmw/src/outbox.rs",
        old="                            let who = self.label.clone().unwrap_or_else(|| {",
        new="                            let who = None::<String>.unwrap_or_else(|| {",
        tests=(
            "session::tests::rw3_a_readable_dead_queue_is_not_set_aside_and_a_done_one_is_skipped",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — heartbeat 하나의 상한을 지운다: 소켓 시한만
        # 남아 매달린 heartbeat 뒤에 회차가 묶인다(RL34)
        name="rs-heartbeat-no-deadline",
        path="rust/rcmw/src/worker.rs",
        old="        match rx.recv_timeout(deadline) { // mutcheck: rs-heartbeat-no-deadline",
        new=(
            "        let _ = deadline;\n"
            "        match rx.recv().map_err(|_| std::sync::mpsc::RecvTimeoutError::Disconnected) {"
        ),
        tests=(
            "worker::tests::rw13_rl34_a_hanging_heartbeat_is_cut_at_its_deadline_and_a_late_2xx_moves_ok_at",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 레인이 아직 안 끝난 앞 잡의 큐 위로 claim 한다
        # (409 LaneBusy, RL12 b c)
        name="rs-lane-claims-over-its-open-queue",
        path="rust/rcmw/src/worker.rs",
        old="            if self.lane_held(lane) { // mutcheck: rs-lane-claims-over-its-open-queue",
        new="            if false && self.lane_held(lane) {",
        tests=(
            "worker::tests::rw14_rl12_b_c_a_lane_waits_for_its_open_queue_before_it_claims_again",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 로그 조각을 러너의 펌프 스레드에서 보낸다:
        # 분단 중 전송 하나가 펌프를 멈춘다(RL5)
        name="rs-log-sent-in-the-pump",
        path="rust/rcmw/src/worker.rs",
        old="        self.outbox.append(data); // mutcheck: rs-log-sent-in-the-pump",
        new=(
            "        self.outbox.append(data);\n"
            "        let _ = self.sender.attempt(sender::Step::Log);"
        ),
        tests=(
            "worker::tests::rw14_rl5_the_runner_pump_hands_output_to_the_spool_and_sends_nothing_itself",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — ok_at.json 을 heartbeat 길에서 fsync
        # 한다(batch-5 #1). 쓰는 곳은 `session.rs` 다 — 그 글을 겨눌 뿐 고치지 않는다
        name="rs-ok-at-synced-on-heartbeat",
        path="rust/rcmw/src/session.rs",
        old=(
            "            if let Err(e) = outbox::write_json_unsynced("
            '&self.dir.join("ok_at.json"), &data) {'
        ),
        new=(
            "            if let Err(e) = outbox::write_json("
            '&self.dir.join("ok_at.json"), &data).map(|_| ()) {'
        ),
        tests=(
            "worker::tests::rw13_b5_1_ok_at_is_replaced_without_fsync_while_the_report_queue_is_synced",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 끝난 잡을 큐를 보내기 전에 heartbeat 목록에서
        # 뺀다: 서버가 그 잡을 「잊힌 잡」으로 닫는다(RL12 b · F10)
        name="rs-queued-job-left-the-heartbeat",
        path="rust/rcmw/src/worker.rs",
        old="        if !self.await_queue(&sender) { // mutcheck: rs-queued-job-left-the-heartbeat",
        new=("        self.st().running.remove(&job_id);\n        if !self.await_queue(&sender) {"),
        tests=(
            "worker::tests::rw14_rl12_b_f10_a_finished_job_stays_in_the_heartbeat_until_its_queue_is_sent",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 워커가 러너에 제 단조 시계를 넘기지 않는다:
        # 러너가 제 시계로 유예를 잰다(RL34 f)
        name="rs-runner-own-monotonic-clock",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let opts = RunOptions { now: &now, mono: &mono,"
            " materialize: Some(&materialize), ..RunOptions::default() };"
            " // mutcheck: rs-runner-own-monotonic-clock"
        ),
        new=(
            "        let _ = &mono;\n"
            "        let opts = RunOptions { now: &now, materialize: Some(&materialize),"
            " ..RunOptions::default() };"
        ),
        tests=("worker::tests::rw13_rl34_f_the_worker_hands_its_monotonic_clock_to_the_runner",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 띄우기 전의 실패에도 바깥 안전망이 그룹이
        # 없다고 싣지 않는다: 서버가 홀드한다(RL43)
        name="rs-safety-net-unlaunched-group-unknown",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let gone = if o.launching.load(Ordering::SeqCst) { group_gone } else"
            " { Some(true) }; // mutcheck: rs-safety-net-unlaunched-group-unknown"
        ),
        new="        let gone = group_gone;",
        tests=(
            "worker::tests::rw4_rl43_a_worker_error_before_anything_was_launched_says_the_group_is_gone",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 감시 스레드가 돌지 않는다: 판정이 매달린
        # heartbeat 뒤에 묶인다(RL34 · RL1)
        name="rs-self-stop-in-heartbeat-loop",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        while !self.stopping.wait(watchdog::WATCHDOG_TICK_SECONDS) {"
            " // mutcheck: rs-self-stop-in-heartbeat-loop"
        ),
        new="        while false && !self.stopping.wait(watchdog::WATCHDOG_TICK_SECONDS) {",
        tests=(
            "worker::tests::rw5_rl34_the_watchdog_judges_on_its_own_thread_while_the_heartbeat_hangs",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 관찰자가 띄운 뒤의 `proc.json` 쓰기 실패를 워커
        # 로그 없이 올린다(RL31 c)
        name="rs-spawned-record-error-escapes",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        if let Err(e) = self.worker.write_proc(self.job_id, Some(i64::from(pid))) {"
            " // mutcheck: rs-spawned-record-error-escapes"
        ),
        new=(
            "        if let Err(e) = self.worker.write_proc(self.job_id, Some(i64::from(pid))) {\n"
            "            return Err(runner::error_class(e.raw_os_error()).to_string());"
        ),
        tests=(
            "worker::tests::rw4_rl31_c_a_proc_record_that_cannot_be_written_after_spawn_is_logged_and_the_job_stays_watched",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 넷째 라운드(§7.5 프로토콜 고리) — 등록 대기 상한이 한 번도 가 보지 않은 끝난
        # 잡의 finish 를 끊는다: 결과를 잃는다(batch-7 #2)
        name="rs-untried-finish-cut-off",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                    if s.alive() && s.owes_finish() && !late {"
            " // mutcheck: rs-untried-finish-cut-off"
        ),
        new="                    if false && s.alive() && s.owes_finish() && !late {",
        tests=(
            "worker::tests::rw14_b7_2_c_the_300s_cap_does_not_cut_off_a_finish_that_has_not_been_tried",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 다섯째 라운드(RW10 Rust 대조) — claim 본문의 키 순서가 Python 과 다르다. 진짜 Rust
        # 워커를 녹화기 앞에 둔 골든 대조가 잡는다(cargo 시험은 claim 본문을 보지 않는다)
        name="rs-golden-claim-key-order",
        path="rust/rcmw/src/client.rs",
        old=(
            '            ("lane", Value::Int(i128::from(lane))),'
            " // mutcheck: rs-golden-claim-key-order\n"
            '            ("wait_seconds", Value::Int(i128::from(wait_seconds))),\n'
        ),
        new=(
            '            ("wait_seconds", Value::Int(i128::from(wait_seconds))),\n'
            '            ("lane", Value::Int(i128::from(lane))),\n'
        ),
        tests=(
            "tests/test_e2e_worker_impl_m5u.py::test_rw10_the_rust_worker_matches_the_golden[success]",
        ),
    ),
    Mutant(
        # M5u PR4 다섯째 라운드(RW11 공유 벡터) — 죽은 세션 큐가 403 을 다른 4xx 처럼 버린다: 다른
        # 프로세스의 진짜 결과를 지운다(V1-5). 벡터의 `dead_403_keeps_the_queue` 행이 잡는다
        name="rs-dead-403-drops-the-queue",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        if self.dead.is_some() && matches!(e.status, 401 | 403) {"
            " // mutcheck: rs-dead-403-drops-the-queue"
        ),
        new="        if self.dead.is_some() && e.status == 401 {",
        tests=("sender::tests::rw11_rl4_rl11_rl24_rl39_the_refused_vector_step_rows_match_python",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 다섯째 라운드(P2-5 확인 7) — 보내는 스레드의 panic 을 받고도 스레드를
        # 끝내지 않는다: 레인이 그 큐를 기다리며 영영 묶인다(Python `run` 의 바깥 except 짝)
        name="rs-sender-panic-holds-the-lane",
        path="rust/rcmw/src/sender.rs",
        old="            if ran.is_err() { // mutcheck: rs-sender-panic-holds-the-lane",
        new="            if false && ran.is_err() {",
        tests=(
            "sender::tests::rw14_a_panic_in_the_sender_thread_ends_it_and_keeps_the_result_on_disk",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 다섯째 라운드(RL9) — 답을 잃은 claim 을 끝난 것으로 세지 않는다: heartbeat 의
        # `claims_settled` 가 오르지 않아 서버가 그 잡을 G 까지 못 닫는다(결정 339-a)
        name="rs-lost-claim-never-settled",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                st.open_claims.remove(&claim_seq);"
            " // mutcheck: rs-lost-claim-never-settled"
        ),
        new=(
            "                if got.is_ok() {\n"
            "                    st.open_claims.remove(&claim_seq);\n"
            "                }"
        ),
        tests=(
            "worker::tests::rl9_a_claim_whose_answer_is_lost_is_settled_and_the_next_heartbeat_has_no_job",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 다섯째 라운드(RW2 (a)) — Rust 가 산 세션 폴더의 잠금을 못 본다: Python
        # 워커가 쥔 폴더를 고아로 읽고 그 세션을 등록에 싣는다. PR3 의 session.rs 를 글로
        # 겨눈다(그 파일은 고치지 않는다)
        name="rs-live-session-lock-not-seen",
        path="rust/rcmw/src/session.rs",
        old="    if unsafe { libc::flock(fd.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } != 0 {",
        new=(
            "    if unsafe { libc::flock(fd.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } != 0"
            " && false {"
        ),
        tests=(
            "tests/test_e2e_worker_impl_m5u.py::"
            "test_rw2_a_a_live_folder_is_left_byte_for_byte_and_its_session_id_is_never_sent"
            "[py-rust]",
        ),
    ),
    Mutant(
        # M5u PR4 다섯째 라운드(RW23) — 토큰 없는 Rust 설정이 사용법 줄을 지나 바이너리 검사로
        # 간다: Python 과 다른 문장(`rust_binary … does not exist`)이 나온다
        name="m5u-rust-skips-the-token-usage",
        path="src/remote_ci_monitor/cli.py",
        old="    if not cfg.token:\n",
        new='    if not cfg.token and getattr(cfg, "implementation", "python") != "rust":\n',
        tests=(
            "tests/test_worker_launch_m5u.py::"
            "test_rw23_no_token_or_no_config_says_the_same_usage_line_as_python[no_token]",
        ),
    ),
    Mutant(
        # M5u PR4 여섯째 라운드(rcm-ci 4482) — finish 를 보내기 전에 「가 봤다」 를 세운다: 첫
        # 요청이 떠 있는 동안 owes_finish 가 거짓이라 등록 대기의 상한이 그 큐를 끊는다
        name="rs-finish-in-flight-not-owed",
        path="rust/rcmw/src/sender.rs",
        old=(
            "                let sent = self.send_finish(fenced).map(|_| {"
            " // mutcheck: rs-finish-in-flight-not-owed"
        ),
        new=(
            "                self.lock_flags().finish_tried = true;\n"
            "                let sent = self.send_finish(fenced).map(|_| {"
        ),
        tests=(
            "worker::tests::rw14_b7_2_d_the_300s_cap_does_not_cut_off_the_first_finish"
            "_while_its_answer_is_on_the_way",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 여섯째 라운드(RW26 (c)) — 「진짜 Rust」 확인이 다시 lsof 의 이름을 따라간다:
        # 같은 inode 의 다른 링크를 쓰고 지우면 이름이 없는 경로라 산 Rust 워커를 거절한다
        name="m5u-real-rust-check-by-name",
        path="tests/test_e2e_worker.py",
        old="    dev = ino = None\n    for line in out.splitlines():\n",
        new=(
            "    name = worker_executable(pid)\n"
            "    if name is None or not name.exists():\n"
            "        return None\n"
            "    return os.stat(name).st_dev, os.stat(name).st_ino\n"
            "    dev = ino = None\n"
            "    for line in out.splitlines():\n"
        ),
        tests=(
            "tests/test_e2e_worker_impl_m5u.py::"
            "test_rw26_c_the_real_rust_check_reads_the_inode_not_the_name_lsof_remembers",
        ),
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #1 — 잡 고리의 panic 을 삼키기만 한다: finish 도 안전망도 없이 잡이
        # running 에 남아 heartbeat 이 영영 싣는다(Python `run_claimed` 의 바깥 except 의 짝)
        name="rs-job-panic-leaves-job-running",
        path="rust/rcmw/src/worker.rs",
        old="        if ran.is_err() { // mutcheck: rs-job-panic-leaves-job-running",
        new="        if false && ran.is_err() {",
        tests=(
            "worker::tests::rw4_p3r1_1_a_panic_before_the_launch_closes_the_job_as_a_worker_error",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #3 — 레인 고리의 panic 을 그냥 둔다: 레인이 조용히 죽고 레인이 모두
        # 죽으면 워커가 `stopped` 를 남기고 0 으로 끝나 감독자가 다시 띄우지 않는다
        name="rs-lane-panic-exits-0",
        path="rust/rcmw/src/worker.rs",
        old="        if ran.is_err() { // mutcheck: rs-lane-panic-exits-0",
        new="        if false && ran.is_err() {",
        tests=("worker::tests::rw4_p3r1_3_a_lane_thread_panic_stops_the_worker_with_exit_1",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #7 — claim 답의 음수 잡 id 를 `as u64` 로 running 에 넣는다: 그 답은
        # 「잡 id 없음」으로 버려져 빼는 쪽이 없고 heartbeat 이 u64::MAX 를 영영 싣는다
        name="rs-negative-claim-id-kept",
        path="rust/rcmw/src/worker.rs",
        old=(
            '                    if let Some(id) = c.get("job").and_then(claim_job_id) {'
            " // mutcheck: rs-negative-claim-id-kept"
        ),
        new=(
            '                    if let Some(id) = c.get("job").and_then(|j| j.get("id"))'
            ".and_then(Value::as_strict_int).map(|n| n as u64) {"
        ),
        tests=("worker::tests::rw4_p3r1_7_a_negative_job_id_never_enters_running",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #4 — 링크 거르기가 다시 링크 이름 그대로를 본다(Python 3.11 의 꼴):
        # `a -> d1/d2/d3` 뒤의 `a/../../../x` 가 거르기에서는 안쪽이라 지나간다. 3.14 는 거절한다
        name="rs-tar-link-checked-by-raw-name",
        path="rust/rcmw/src/tar.rs",
        old=(
            "        let normalized = normpath(&m.linkname);"
            " // mutcheck: rs-tar-link-checked-by-raw-name"
        ),
        new="        let normalized = m.linkname.clone();",
        tests=("tar::tests::rw16_the_tar_filter_vector",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #5 — 크기 칸의 i128 을 다시 `as u64` 로 자른다: base-256 의 2^64
        # 바이트 멤버가 0 바이트 파일로 풀린다. 깨진 아카이브로 거절해야 한다
        name="rs-tar-size-cut-to-u64",
        path="rust/rcmw/src/tar.rs",
        old=(
            "            let size = nti(&block[124..136]).and_then(|n| u64::try_from(n).ok())"
            ".ok_or_else(|| issue(Issue::BadTar))?; // mutcheck: rs-tar-size-cut-to-u64"
        ),
        new=(
            "            let size = nti(&block[124..136]).filter(|n| *n >= 0)"
            ".ok_or_else(|| issue(Issue::BadTar))? as u64;"
        ),
        tests=("tar::tests::rw16_p3r1_5_a_size_past_u64_or_its_blocks_is_rejected_not_cut",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #6 — 넘기기 문서의 `{:?}` 가 다시 토큰을 찍는다(derive 와 같다)
        name="rs-handoff-debug-shows-token",
        path="rust/rcmw/src/handoff.rs",
        old=(
            '            .field("token", &format_args!("<redacted>"))'
            " // mutcheck: rs-handoff-debug-shows-token"
        ),
        new='            .field("token", &self.token)',
        tests=("handoff::tests::rw23_p3r1_6_debug_never_prints_the_token",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #8 — 길이 없는 2xx 본문이 상한을 넘어도 오류를 내지 않는다
        name="rs-unsized-answer-cut-silently",
        path="rust/rcmw/src/http.rs",
        old="        if got > limit { // mutcheck: rs-unsized-answer-cut-silently",
        new="        if false && got > limit {",
        tests=("http::tests::rw12_p3r1_8_a_2xx_without_a_length_past_the_cap_is_an_error_not_cut",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #2 — `rcm worker --check` 가 Rust 구현에서도 바이너리를 보지 않는다:
        # 없는 · 다른 판 · 다른 아키텍처 `rcmw` 가 점검을 지나고 실제 시작에서 종료 2
        name="m5u-check-skips-rcmw",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "        binary = worker_launch.binary_row(cfg) if rust else None"
            "  # mutcheck: m5u-check-skips-rcmw\n"
        ),
        new="        binary = None\n",
        tests=(
            "tests/test_worker_launch_m5u.py::"
            "test_rw23_p3r1_2_worker_check_fails_on_the_binary_the_start_would_refuse",
        ),
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #4(Python 수정 브랜치와 맞춤) — 자기 경로가 목적지 폴더인 링크 멤버를
        # 거르지 않는다(3.11 의 꼴). 3.14.6 은 escapes_workspace 로 거절한다
        name="rs-tar-link-at-destination",
        path="rust/rcmw/src/tar.rs",
        old="        if target == dest { // mutcheck: rs-tar-link-at-destination",
        new="        if false && target == dest {",
        tests=("tar::tests::rw16_the_tar_filter_vector",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P3 1라운드 #4(Python 수정 브랜치와 맞춤) — 대상 없는 하드 링크를 멤버 이름 없는
        # OS 오류로 닫는다. Python 은 LinkTargetMissingError 로 그 멤버 이름을 싣는다
        name="rs-tar-missing-link-target-unnamed",
        path="rust/rcmw/src/tar.rs",
        old=(
            "        if passed.link_source.as_deref()"
            ".is_some_and(|s| fs::symlink_metadata(s).is_err())"
            " { // mutcheck: rs-tar-missing-link-target-unnamed"
        ),
        new=(
            "        if false && passed.link_source.as_deref()"
            ".is_some_and(|s| fs::symlink_metadata(s).is_err()) {"
        ),
        tests=("tar::tests::rw16_the_tar_filter_vector",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 G1 — heartbeat 한 회차의 panic 을 받지 않는다: 그 스레드가 죽어 서버는
        # heartbeat 를 못 받고 워커는 claim 하며 잡을 돌린다(Python `_heartbeat_loop` 의 except)
        name="rs-heartbeat-panic-ends-the-loop",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let ran = std::panic::catch_unwind("
            "std::panic::AssertUnwindSafe(|| self.heartbeat_once()));"
            " // mutcheck: rs-heartbeat-panic-ends-the-loop"
        ),
        new="        let ran: Result<bool, ()> = Ok(self.heartbeat_once());",
        tests=(
            "worker::tests::rw13_p6_g1_a_a_panic_in_one_heartbeat_does_not_end_the_heartbeat_loop",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 G1 — 감시 틱 하나의 panic 을 받지 않는다: 감시 스레드가 죽어 서버와 끊긴
        # 표식 잡이 스스로 멈추지 않는다(Python `_watchdog_loop` 의 except 의 짝)
        name="rs-watchdog-panic-ends-the-loop",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            let ticked = std::panic::catch_unwind("
            "std::panic::AssertUnwindSafe(|| self.watchdog_tick()));"
            " // mutcheck: rs-watchdog-panic-ends-the-loop"
        ),
        new="            let ticked: Result<(), ()> = Ok(self.watchdog_tick());",
        tests=(
            "worker::tests::"
            "rw5_p6_g1_b_a_panic_in_one_watchdog_tick_does_not_end_the_watchdog_loop",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 G1 — heartbeat 도우미가 panic 하면 「보내는 중」 칸을 돌려주지 않는다
        # (고치기 전의 꼴: 정상 길에서만 줄였다). 네 번 뒤에는 heartbeat 를 모두 건너뛴다
        name="rs-heartbeat-helper-panic-keeps-its-slot",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        lock(self.0).inflight -= 1;"
            " // mutcheck: rs-heartbeat-helper-panic-keeps-its-slot"
        ),
        new=(
            "        if !std::thread::panicking() {\n"
            "            lock(self.0).inflight -= 1;\n"
            "        }"
        ),
        tests=("worker::tests::rw13_p6_g1_c_a_panicking_heartbeat_helper_gives_its_slot_back",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 G2 — 버전 409 를 따라 exec 할 때 세션 폴더를 지우지 않고 잠금만 놓는다:
        # exec 가 성공하면 돌아오지 않아 그 폴더가 남는다(Python 은 WorkerFollow 에서 먼저 지운다)
        name="rs-follow-exec-keeps-its-folder",
        path="rust/rcmw/src/worker.rs",
        old="                    dir.drop_own(); // mutcheck: rs-follow-exec-keeps-its-folder",
        new="                    drop(dir);",
        tests=(
            "worker::tests::"
            "rw25_p6_g2_a_following_version_409_removes_the_session_folder_before_the_exec",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 G3 — 세션 폴더를 만들고 잠근 뒤 owner.json 을 못 써 종료 2 로 멈춘 시작이
        # 그 폴더를 남긴다: 재시작 고리 + 가득 찬 디스크면 시작마다 하나씩 쌓인다
        name="rs-unprepared-session-folder-kept",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                let _ = std::fs::remove_dir_all(own);"
            " // mutcheck: rs-unprepared-session-folder-kept"
        ),
        new="                let _ = own;",
        tests=(
            "worker::tests::"
            "rw25_p6_g3_a_start_whose_owner_file_cannot_be_written_leaves_no_session_folder",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 L1 — 잡을 닫는 길 자체(머리말 · finish)의 panic 을 받지 않는다: 보내는
        # 스레드가 이미 있어 레인 고리가 빼지 않으니 잡이 running 에 남아 heartbeat 이 영영 싣는다
        name="rs-panic-while-closing-stays-running",
        path="rust/rcmw/src/worker.rs",
        old="            if closed.is_err() { // mutcheck: rs-panic-while-closing-stays-running",
        new="            if false && closed.is_err() {",
        tests=(
            "worker::tests::rw4_p6_l1_b_panic_while_closing_a_panicked_job_drops_it_from_the_heartbeat",
            "worker::tests::rw4_p6_l1_c_panic_at_the_start_of_closing_drops_the_job_too",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 L1 — finish 를 큐에 적은 뒤의 panic 에서 「큐가 끝나면 뺀다」 고리를 다시
        # 걸지 않는다: panic 이 그 고리를 걸기 전이면 잡이 running 에 남는다
        name="rs-panic-after-record-stays-running",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            sender.when_ended(Box::new(move || me.queue_ended(job_id, &s2)));"
            " // mutcheck: rs-panic-after-record-stays-running"
        ),
        new="            let _ = (me, s2);",
        tests=(
            "worker::tests::"
            "rw4_p6_l1_a_panic_after_the_finish_is_recorded_sends_it_once_and_leaves_running",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 L1 — claim 답을 읽기 전의 panic(보고 큐 없음)에서 레인 고리가 잡을 running 에서
        # 빼지 않는다: 닫을 큐가 없으니 heartbeat 이 영영 싣는다
        name="rs-pre-queue-panic-stays-running",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                    if !self.st().senders.contains_key(&id) {"
            " // mutcheck: rs-pre-queue-panic-stays-running"
        ),
        new="                    if false && !self.st().senders.contains_key(&id) {",
        tests=(
            "worker::tests::"
            "rw4_p6_l1_d_panic_before_the_claim_answer_is_read_drops_the_claimed_job",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 L5 — 폴더를 가리키는 하드 링크를 미리 거르지 않는다: 복사 대체 길의 OS 오류로
        # 닫혀 거절에 멤버 이름이 없다
        name="rs-tar-dir-hardlink-unnamed",
        path="rust/rcmw/src/tar.rs",
        old=(
            "        if passed.link_source.as_deref()"
            ".is_some_and(|s| fs::symlink_metadata(s).is_ok_and(|md| md.is_dir()))"
            " { // mutcheck: rs-tar-dir-hardlink-unnamed"
        ),
        new=(
            "        if false && passed.link_source.as_deref()"
            ".is_some_and(|s| fs::symlink_metadata(s).is_ok_and(|md| md.is_dir())) {"
        ),
        tests=("tar::tests::rw16_p6_l5_a_hard_link_to_a_folder_is_refused_with_its_member_name",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 L5(P3 1라운드 #5 의 고침) — 블록 올림의 넘침을 감싼다: u64 끝 가까운 크기의
        # 건너뛰기 멤버가 건너뛰기 0 이 되어 그 데이터를 다음 머리로 읽는다
        name="rs-tar-blocks-wrap",
        path="rust/rcmw/src/tar.rs",
        old=(
            "    n.div_ceil(BLOCK as u64).checked_mul(BLOCK as u64)"
            ".ok_or_else(|| issue(Issue::BadTar))"
        ),
        new="    Ok(n.div_ceil(BLOCK as u64).wrapping_mul(BLOCK as u64))",
        tests=("tar::tests::rw16_p6_l5_b_a_skipped_member_whose_blocks_pass_u64_is_not_a_tarball",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 L5(P3 1라운드 #4 의 고침) — 하드 링크를 거르기가 본 realpath 가 아니라 링크
        # 이름으로 만든다: 안쪽 심볼릭 링크를 가리키면 그 링크 자체에 걸려 얕은 자리에서 바깥을
        # 가리킨다
        name="rs-tar-hardlink-made-from-raw-name",
        path="rust/rcmw/src/tar.rs",
        old=(
            "        let Some(source) = passed.link_source.as_deref()"
            ".filter(|s| within(s, dest)) else {"
        ),
        new=(
            "        let raw = join(dest, &normpath(&m.linkname));\n"
            "        let Some(source) = Some(raw.as_path()).filter(|s| within(s, dest)) else {"
        ),
        tests=("tar::tests::rw16_p3r1_4_a_hard_link_to_an_inside_symlink_links_the_file_it_names",),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 L5 — 러너가 낸 결과를 잡 관찰자에 두지 않는다: 그 뒤의 panic 이 끝난 잡을
        # `worker error` 실패로 닫는다(Python 은 observer.result 를 보낸다)
        name="rs-panic-after-run-drops-the-result",
        path="rust/rcmw/src/worker.rs",
        old="                *lock(&o.ran) = Some((result.clone(), started));",
        new="                let _ = started;",
        tests=(
            "worker::tests::rw4_p3r1_1_b_a_panic_after_the_run_sends_the_result_the_runner_had",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 G5 — 멈출 때 레인을 끝까지 기다린다(grace + 10초 상한 없음): claim 답이나 잡에
        # 묶인 레인 하나가 SIGTERM 받은 워커를 끝나지 않게 한다(Python `t.join(timeout=grace + 10)`)
        name="rs-stop-waits-for-a-stuck-lane",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            while !t.is_finished() && self.mono() < until {"
            " // mutcheck: rs-stop-waits-for-a-stuck-lane"
        ),
        new="            while !t.is_finished() {",
        tests=(
            "worker::tests::"
            "rw23_p6_g5_a_the_stop_waits_for_a_stuck_lane_at_most_grace_plus_ten_seconds",
        ),
        runner="cargo",
    ),
    Mutant(
        # M5u PR4 P6 G4 — 진짜 execve 의 OSError 를 받지 않는다: 앞단이 「cannot start …」 와 종료
        # 1 대신 예외로 죽는다
        name="m5u-exec-oserror-crashes-the-front",
        path="src/remote_ci_monitor/worker_launch.py",
        old=(
            '    except OSError as e:\n        err(f"cannot start {binary}: {e.strerror or e}")\n'
        ),
        new=(
            "    except LookupError as e:\n"
            '        err(f"cannot start {binary}: {e.strerror or e}")\n'
        ),
        tests=(
            "tests/test_worker_launch_m5u.py::"
            "test_rw23_p6_g4_an_exec_that_fails_closes_the_fd_and_exits_one",
        ),
    ),
    Mutant(
        # M5u PR4 P6 L4 — 짝지은 auto 의 `--check` 가 서버를 고르지 못해 일찍 돌아갈 때 바이너리
        # 행을 싣지 않는다: 그 길의 점검표에 시작이 거절할 바이너리가 보이지 않는다
        name="m5u-early-check-drops-rcmw",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "                # mutcheck: m5u-early-check-drops-rcmw\n"
            "                return _worker_check(cfg, None, identity_fail=how, binary=binary)\n"
        ),
        new="                return _worker_check(cfg, None, identity_fail=how)\n",
        tests=(
            "tests/test_worker_launch_m5u.py::"
            "test_rw23_p6_l4_the_early_check_return_keeps_the_rust_binary_row",
        ),
    ),
    # ── M5u PR5 — Rust 워커의 드레인 (docs/m5u-workplan.md §7.5 「드레인 · 산출물」) ──
    Mutant(
        # 드레인이 도는 잡을 기다리지 않는다 — 레인 하나가 잡을 도는 중에 드레인을 마친다
        name="rs-m5q-worker-drain-does-not-wait",
        path="rust/rcmw/src/drain.rs",
        old=(
            "        if !alive.is_subset(&st.idle) {"
            " // mutcheck: rs-m5q-worker-drain-does-not-wait\n"
        ),
        new="        if false {\n",
        tests=("drain::tests::rw21_a_a_new_server_version_drains_and_waits_for_every_lane",),
        runner="cargo",
    ),
    Mutant(
        # 레인 맨 위의 드레인 검사를 지운다 — 드레인 중에도 새 claim 을 하고 드레인이 끝나지 않는다
        name="rs-m5q-worker-lane-claims-while-draining",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            if self.drain.lane_waits(lane) {"
            " // mutcheck: rs-m5q-worker-lane-claims-while-draining\n"
        ),
        new="            if false && self.drain.lane_waits(lane) {\n",
        tests=(
            "worker::tests::rw21_drain_a_the_running_job_is_reported_then_the_worker_execs_restart",
        ),
        runner="cargo",
    ),
    Mutant(
        # 300초 창을 지운다 — 다시 실행한 직후의 heartbeat 이 또 드레인한다(고리)
        name="rs-m5q-worker-drain-window-removed",
        path="rust/rcmw/src/drain.rs",
        old=(
            "        (ago < RESTART_WINDOW_SECONDS).then_some(ago.max(0.0))"
            " // mutcheck: rs-m5q-worker-drain-window-removed\n"
        ),
        new="        (ago < 0.0).then_some(ago)\n",
        tests=("drain::tests::rw21_c_a_restart_within_300s_does_not_drain_on_the_heartbeat",),
        runner="cargo",
    ),
    Mutant(
        # 드레인 중 레인이 보고 큐를 60초 상한 없이 기다린다 — 버전 따라가기가 멈춘다(RL12 b)
        name="rs-drain-waits-for-the-queue-forever",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                if now - s >= drain::DRAIN_REPORT_SECONDS && !sender.ob.state().done {"
            " // mutcheck: rs-drain-waits-for-the-queue-forever\n"
        ),
        new="                if now - s < 0.0 {\n",
        tests=("worker::tests::rw21_drain_rl12_b_a_queue_not_delivered_in_60s_releases_the_lane",),
        runner="cargo",
    ),
    Mutant(
        # 따라가는 워커의 레인 재등록 버전 409 를 드레인 대신 종료로 끝낸다(M5q ④) — 다른
        # 레인의 잡이 버전이 바뀔 때마다 끊긴다
        name="rs-lane-409-ends-a-following-worker",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                            if let Some(version)"
            " = follow.filter(|_| self.h.following) {"
            " // mutcheck: rs-lane-409-ends-a-following-worker\n"
        ),
        new="                            if let Some(version) = follow.filter(|_| false) {\n",
        tests=(
            "worker::tests::rw21_drain_m5q_a_lane_409_drains_a_following_worker_instead_of_exiting",
        ),
        runner="cargo",
    ),
    # ── M5u PR5 — Rust 워커의 호스트 사실 · 능력 보고 · 표본 (RW19) ──
    Mutant(
        # 표본 값의 반올림이 Python `round` 와 다르다(이진 값을 무시하고 ×10 반올림)
        name="rs-host-round-not-pythons",
        path="rust/rcmw/src/host.rs",
        old=(
            '    format!("{:.*}", digits.max(0) as usize, v).parse().unwrap_or(v)'
            " // mutcheck: rs-host-round-not-pythons\n"
        ),
        new="    (v * 10f64.powi(digits)).round() / 10f64.powi(digits)\n",
        tests=("host::tests::rw19_b_the_parsers_answer_what_python_answers",),
        runner="cargo",
    ),
    Mutant(
        # 낡은 표본도 heartbeat 에 싣는다 — 서버가 굳은 표본을 새것으로 보고 부하 게이트가 열린다
        name="rs-stale-host-sample-sent",
        path="rust/rcmw/src/host.rs",
        old=(
            "        if age > STALE_MULTIPLIER * self.cfg.interval_seconds as f64 {"
            " // mutcheck: rs-stale-host-sample-sent\n"
        ),
        new="        if age < 0.0 {\n",
        tests=("host::tests::rw19_d_a_stale_sample_is_not_sent",),
        runner="cargo",
    ),
    Mutant(
        # 시한을 넘긴 프로브의 우두머리만 끝낸다 — 손자가 남는다
        name="rs-probe-timeout-leaves-the-group",
        path="rust/rcmw/src/probe.rs",
        old="        kill_group(child); // mutcheck: rs-probe-timeout-leaves-the-group\n",
        new="        let _ = child.kill();\n",
        tests=("probe::tests::rw19_c_a_probe_past_its_timeout_is_killed_with_its_grandchildren",),
        runner="cargo",
    ),
    Mutant(
        # 프리셋의 env 가 주는 이름도 「서비스 환경에 없음」으로 센다(운영 ipf-verify 거짓 FAIL)
        name="rs-missing-passthrough-ignores-preset-env",
        path="rust/rcmw/src/probe.rs",
        old=(
            "                .filter(|n| !has(env, n) && !has(&fixed, n))"
            " // mutcheck: rs-missing-passthrough-ignores-preset-env\n"
        ),
        new="                .filter(|n| !has(env, n))\n",
        tests=("probe::tests::rw19_c_measure_reports_the_presets_on_the_job_environment",),
        runner="cargo",
    ),
    Mutant(
        # 재등록 뒤에도 세대를 기억한다 — 서버가 지운 보고를 주기(10분)까지 다시 보내지 않는다
        name="rs-register-keeps-the-generation",
        path="rust/rcmw/src/probe.rs",
        old=(
            "        *lock(&self.generation) = None;"
            " // mutcheck: rs-register-keeps-the-generation\n"
        ),
        new="        let _ = &self.generation;\n",
        tests=(
            "worker::tests::"
            "rw19_worker_a_a_re_registration_sends_the_host_facts_and_forgets_the_generation",
        ),
        runner="cargo",
    ),
    Mutant(
        # 다시 실행 직전에 grace 를 넘긴 프로브를 끝내지 않는다 — exec 뒤에 고아 프로브가 남는다
        name="rs-exec-leaves-the-probes",
        path="rust/rcmw/src/probe.rs",
        old="            self.live.kill_probes(); // mutcheck: rs-exec-leaves-the-probes\n",
        new="            let _ = &self.live;\n",
        tests=("probe::tests::rw19_c_rw21_the_exec_ends_a_probe_still_running_after_grace",),
        runner="cargo",
    ),
    Mutant(
        # 재등록 본문에 호스트 사실을 싣지 않는다 — 서버 재시작 뒤 그 워커의 호스트 칸이 빈다
        name="rs-reregister-without-host-facts",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            let host = Some(self.host_facts());"
            " // mutcheck: rs-reregister-without-host-facts\n"
        ),
        new="            let host = None;\n",
        tests=(
            "worker::tests::"
            "rw19_worker_a_a_re_registration_sends_the_host_facts_and_forgets_the_generation",
        ),
        runner="cargo",
    ),
    Mutant(
        # 기동 등록 본문에 호스트 사실을 싣지 않는다(PR4 의 빈 자리로 돌아간다)
        name="rs-register-without-host-facts",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            let host = Some(self.host_facts());"
            " // mutcheck: rs-register-without-host-facts\n"
        ),
        new="            let host = None;\n",
        tests=(
            "worker::tests::"
            "rw19_worker_a_register_and_the_report_carry_the_host_facts_before_the_first_claim",
        ),
        runner="cargo",
    ),
    Mutant(
        # heartbeat 에 표본을 싣지 않는다 — 서버의 호스트 부하 게이트가 이 워커를 못 본다
        name="rs-heartbeat-without-host-sample",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let sample = self.host_sample();"
            " // mutcheck: rs-heartbeat-without-host-sample\n"
        ),
        new="        let sample: Option<Value> = None;\n",
        tests=(
            "worker::tests::"
            "rw19_worker_d_the_heartbeat_carries_a_fresh_host_sample_and_drops_a_stale_one",
        ),
        runner="cargo",
    ),
    Mutant(
        # heartbeat 의 새 세대를 듣고도 다시 재지 않는다 — 바뀐 서버 설정을 any-capable 배치가
        # 못 본다
        name="rs-generation-change-not-measured",
        path="rust/rcmw/src/worker.rs",
        old=(
            '        if self.reporter.due(out.get("generation"), self.mono()) {'
            " // mutcheck: rs-generation-change-not-measured\n"
        ),
        new='        if false && self.reporter.due(out.get("generation"), self.mono()) {\n',
        tests=(
            "worker::tests::"
            "rw19_worker_c_a_new_generation_in_the_heartbeat_measures_again_off_the_heartbeat_thread",
        ),
        runner="cargo",
    ),
    Mutant(
        # 레인이 뜨기 전에 재서 보내지 않는다 — 첫 claim 때 서버가 이 워커의 능력을 모른다
        name="rs-lanes-start-before-the-report",
        path="rust/rcmw/src/worker.rs",
        old="        self.measure_and_report(); // mutcheck: rs-lanes-start-before-the-report\n",
        new="",
        tests=(
            "worker::tests::"
            "rw19_worker_a_register_and_the_report_carry_the_host_facts_before_the_first_claim",
        ),
        runner="cargo",
    ),
    # ── M5u PR5 — Rust 워커의 git_ref 자재화 (RW17) ──
    Mutant(
        # git 이 자격 프롬프트를 띄울 수 있다 — 서비스에서 fetch 가 답 없는 프롬프트에 멈춘다
        name="rs-git-may-prompt",
        path="rust/rcmw/src/git.rs",
        old=(
            '    env.push(("GIT_TERMINAL_PROMPT".into(), "0".into()));'
            " // mutcheck: rs-git-may-prompt\n"
        ),
        new='    env.push(("GIT_TERMINAL_PROMPT".into(), "1".into()));\n',
        tests=("git::tests::rw17_c_a_token_file_reaches_git_only_as_a_helper_path",),
        runner="cargo",
    ),
    Mutant(
        # 시한을 넘긴 git 의 우두머리만 끝낸다 — git-remote-https · 자격 헬퍼 같은 손자가 남는다
        name="rs-git-timeout-leaves-the-group",
        path="rust/rcmw/src/git.rs",
        old=(
            "                if unsafe { libc::killpg(pid, libc::SIGKILL) } != 0 {"
            " // mutcheck: rs-git-timeout-leaves-the-group\n"
        ),
        new="                if true {\n",
        tests=("git::tests::rw17_d_a_fetch_past_its_timeout_reaps_its_grandchildren",),
        runner="cargo",
    ),
    Mutant(
        # CLT 없는 Mac 의 git shim 을 그대로 띄운다 — 잡마다 설치 대화상자가 뜬다
        name="rs-git-shim-runs",
        path="rust/rcmw/src/git.rs",
        old="    if git_blocked(&env, shim) { // mutcheck: rs-git-shim-runs\n",
        new="    if false {\n",
        tests=("git::tests::rw17_e_f_a_clt_shim_or_no_git_on_path_is_no_git_without_running_it",),
        runner="cargo",
    ),
    Mutant(
        # 미러에 이미 있는 40 hex ref 도 원격에서 다시 받는다 — 원격이 멈추면 재현 가능한 잡이
        # 실패한다
        name="rs-git-full-sha-ref-fetched-again",
        path="rust/rcmw/src/git.rs",
        old=(
            "        if !(is_full_sha(r) && g.has_commit(&job.mirror, sha)) {"
            " // mutcheck: rs-git-full-sha-ref-fetched-again\n"
        ),
        new="        if true {\n",
        tests=("git::tests::rw17_a_an_existing_mirror_is_reused_without_a_new_init",),
        runner="cargo",
    ),
    Mutant(
        # fetch 뒤 커밋이 있는지 보지 않는다 — 강제 push 로 사라진 커밋이 commit_missing 이
        # 아니게 된다
        name="rs-git-missing-commit-checked-out",
        path="rust/rcmw/src/git.rs",
        old=(
            "        if !g.has_commit(&job.mirror, sha) {"
            " // mutcheck: rs-git-missing-commit-checked-out\n"
        ),
        new="        if false {\n",
        tests=(
            "git::tests::rw17_b_a_force_pushed_away_commit_is_commit_missing_with_the_short_sha",
        ),
        runner="cargo",
    ),
    Mutant(
        # 서버가 준 저장소 이름과 다른 저장소로 돈다 — 다른 저장소의 코드를 그 잡의 이름으로 돌린다
        name="rs-git-repo-from-the-server",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let Some(repo) = self.h.repos.iter()"
            ".find(|r| Some(&r.name) == wanted.as_ref())"
            " else { // mutcheck: rs-git-repo-from-the-server\n"
        ),
        new="        let Some(repo) = self.h.repos.first() else {\n",
        tests=(
            "worker::tests::"
            "rw16_c_rw17_worker_a_repo_this_worker_does_not_have_is_repo_missing_where_worker",
        ),
        runner="cargo",
    ),
    Mutant(
        # git_failed 의 kind 를 닫힌 목록으로 거르지 않는다 — 서버가 strict 로 거절할 값이
        # finish 에 실린다
        name="rs-git-kind-not-closed",
        path="rust/rcmw/src/worker.rs",
        old=(
            '                ["timeout", "exit", "no_git", "spawn"].contains(&s.as_str())'
            ".then(|| Value::Str(s.clone())) // mutcheck: rs-git-kind-not-closed\n"
        ),
        new="                Some(Value::Str(s.clone()))\n",
        tests=("worker::tests::rw17_worker_c_a_token_file_never_reaches_the_server",),
        runner="cargo",
    ),
    # ── M5u PR5 — Rust 워커의 산출물 수집 (RW18 · F50) ──
    Mutant(
        # `collect_on = "failure"` 를 무시한다 — 초록 잡마다 무거운 묶음을 모아 24시간 든다
        name="rs-artifacts-collected-on-green",
        path="rust/rcmw/src/collect.rs",
        old=(
            '        self.collect_on != "failure" || state != "succeeded"'
            " // mutcheck: rs-artifacts-collected-on-green\n"
        ),
        new="        let _ = state;\n        true\n",
        tests=(
            "worker::tests::rw18_worker_a_a_green_job_with_collect_on_failure_sends_no_disposition",
        ),
        runner="cargo",
    ),
    Mutant(
        # 폴더 접두 충돌을 보지 않는다 — 접는 파일 시스템에서 `A` 파일과 `a/` 폴더가 겹친다
        name="rs-artifact-collision-missed",
        path="rust/rcmw/src/collect.rs",
        old="    a == b || under(a, b) || under(b, a) // mutcheck: rs-artifact-collision-missed\n",
        new="    let _ = under;\n    a == b\n",
        tests=("collect::tests::rw18_b_collisions_and_paths_are_pythons",),
        runner="cargo",
    ),
    Mutant(
        # 마지막 조각을 링크를 따라 연다 — 걷기와 열기 사이에 바뀐 링크로 워크스페이스 밖을 읽는다
        name="rs-artifact-open-follows-links",
        path="rust/rcmw/src/collect.rs",
        old=(
            "    let fd = unsafe { libc::openat(dir.as_raw_fd(), c.as_ptr(),"
            " libc::O_RDONLY | libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC) };"
            " // mutcheck: rs-artifact-open-follows-links\n"
        ),
        new=(
            "    let fd = unsafe { libc::openat(dir.as_raw_fd(), c.as_ptr(),"
            " libc::O_RDONLY | libc::O_NONBLOCK | libc::O_CLOEXEC) };\n"
        ),
        tests=("collect::tests::rw18_b_the_anchored_open_never_follows_a_link",),
        runner="cargo",
    ),
    Mutant(
        # 걷는 동안 예산을 보지 않는다 — 큰 워크스페이스에서 취소된 잡의 수집이 끝없이 걷는다
        name="rs-artifact-budget-ignored",
        path="rust/rcmw/src/collect.rs",
        old="            if clock() > deadline { // mutcheck: rs-artifact-budget-ignored\n",
        new="            if clock() < 0.0 && deadline > 0.0 {\n",
        tests=("collect::tests::rw18_b_limits_budget_and_conflicts_drop_the_whole_bundle",),
        runner="cargo",
    ),
    Mutant(
        # 심볼릭 링크 · 하드 링크 여럿인 파일도 모은다 — 링크 너머(워크스페이스 밖)를 묶음에 담는다
        name="rs-artifact-collects-a-link",
        path="rust/rcmw/src/collect.rs",
        old=(
            "                Ok((true, nlink, _)) if nlink <= 1 => matched.push(rel),"
            " // mutcheck: rs-artifact-collects-a-link\n"
        ),
        new="                Ok(_) => matched.push(rel),\n",
        tests=("collect::tests::rw18_b_collect_skips_links_and_git_and_says_why",),
        runner="cargo",
    ),
    Mutant(
        # 바이트 상한을 넘겨도 묶는다 — 서버가 받지 못할 크기의 업로드가 시작된다
        name="rs-artifact-over-bytes-kept",
        path="rust/rcmw/src/collect.rs",
        old="        if seen > policy.max_bytes { // mutcheck: rs-artifact-over-bytes-kept\n",
        new="        if seen < 0 {\n",
        tests=("collect::tests::rw18_b_limits_budget_and_conflicts_drop_the_whole_bundle",),
        runner="cargo",
    ),
    Mutant(
        # 취소 · 시간초과 잡도 평소 예산(60초)으로 모은다 — 멈춘 잡의 finish 가 그만큼 늦는다
        name="rs-artifact-forced-budget-ignored",
        path="rust/rcmw/src/collect.rs",
        old=(
            "    let budget = forced.then_some(policy.cancel_timeout_seconds);"
            " // mutcheck: rs-artifact-forced-budget-ignored\n"
        ),
        new="    let budget = (forced && false).then_some(policy.cancel_timeout_seconds);\n",
        tests=(
            "worker::tests::"
            "rw18_worker_a_a_timed_out_or_cancelled_job_collects_within_the_cancel_budget",
        ),
        runner="cargo",
    ),
    # ── M5u PR5 둘째 라운드: 보고 큐의 산출물 단계(§7.5 드레인 · 산출물) ──
    Mutant(
        # 큐의 묶음 파일이 없으면 보내는 스레드가 죽는다 — 레인과 잡이 재시작까지 잡힌다(P6-1 G4)
        name="rs-missing-bundle-kills-the-sender",
        path="rust/rcmw/src/sender.rs",
        old=(
            '                        set_state(&mut self.ob.state().bundle, "failed");'
            " // mutcheck: rs-missing-bundle-kills-the-sender\n"
        ),
        new='                        panic!("{why}");\n',
        tests=("collect::tests::rw18_d_a_missing_bundle_file_finishes_with_upload_failed",),
        runner="cargo",
    ),
    Mutant(
        # finish 가 먼저 갈 때 남은 묶음이 upload_failed 로 나간다는 것을 말하지 않는다
        name="rs-left-bundle-unsaid",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        if self.art_due() {\n"
            '            parts.push("the bundle (upload_failed)".into());\n'
        ),
        new='        if self.art_due() {\n            parts.push("the bundle".into());\n',
        tests=(
            "collect::tests::"
            "rw18_c_b8_3_b_finish_sent_first_behind_the_bundle_names_only_the_bundle",
        ),
        runner="cargo",
    ),
    Mutant(
        # 올린 묶음의 처분에서 bundle_sha256 을 끝으로 옮긴다 — finish 본문이 Python 과 다르다
        name="rs-uploaded-sha-moved-to-the-end",
        path="rust/rcmw/src/sender.rs",
        old=(
            '                match d.iter_mut().find(|(k, _)| k == "bundle_sha256") {'
            " // mutcheck: rs-uploaded-sha-moved-to-the-end\n"
            "                    Some(slot) => slot.1 = sha,\n"
            '                    None => d.push(("bundle_sha256".into(), sha)),\n'
            "                }\n"
        ),
        new=(
            '                d.retain(|(k, _)| k != "bundle_sha256");\n'
            '                d.push(("bundle_sha256".into(), sha));\n'
        ),
        tests=("collect::tests::rl22_rw10_the_uploaded_disposition_keeps_pythons_key_order",),
        runner="cargo",
    ),
    # ── M5u PR5 셋째 라운드: 계획 ↔ 시험 대조가 찾은 빈 곳 ──
    # (RW12 b · RW21 b · RW19 · F50 · RW17 a)
    Mutant(
        # 산출물 PUT 이 묶음을 통째로 메모리에 읽어 보낸다 — 수 GiB 묶음이면 워커가 그만큼 먹는다
        name="rs-bundle-put-read-whole",
        path="rust/rcmw/src/client.rs",
        old=(
            '        let req = Request { method: "PUT", path: &path, headers,'
            " body: Body::Stream(file, size), timeout };"
            " // mutcheck: rs-bundle-put-read-whole\n"
        ),
        new=(
            "        let mut whole = Vec::new();\n"
            "        std::io::Read::read_to_end(file, &mut whole)"
            ".map_err(|e| self.unreachable(&e))?;\n"
            '        let req = Request { method: "PUT", path: &path, headers,'
            " body: Body::Bytes(&whole), timeout };\n"
        ),
        tests=("collect::tests::rw12_b_the_bundle_put_never_reads_the_bundle_whole",),
        runner="cargo",
    ),
    Mutant(
        # 드레인 중 큐 기다림을 30초에 끊는다 — 60초 안에 갈 보고를 버리고 다시 실행한다(RL12 b)
        name="rs-drain-queue-wait-cut-short",
        path="rust/rcmw/src/worker.rs",
        old=(
            "                if now - s >= drain::DRAIN_REPORT_SECONDS && !sender.ob.state().done {"
            " // mutcheck: rs-drain-waits-for-the-queue-forever\n"
        ),
        new=(
            "                if now - s >= drain::DRAIN_REPORT_SECONDS / 2.0"
            " && !sender.ob.state().done {\n"
        ),
        tests=("worker::tests::rw21_drain_rl12_b_the_queue_wait_does_not_end_before_60s",),
        runner="cargo",
    ),
    Mutant(
        # 60초 안에 전달된 큐를 「못 보냄」으로 돌려준다
        name="rs-drain-delivered-queue-said-unsent",
        path="rust/rcmw/src/worker.rs",
        old="        sender.ob.state().done // mutcheck: rs-drain-delivered-queue-said-unsent\n",
        new="        false\n",
        tests=(
            "worker::tests::"
            "rw21_drain_rl12_b_a_queue_delivered_within_60s_releases_the_lane_as_reported",
        ),
        runner="cargo",
    ),
    Mutant(
        # 다시 실행 env 의 `RCM_WORKER_RESTARTED_AT` 이 지금이 아니다 — 300초 창이 엉뚱하게
        # 열린다(F56)
        name="rs-drain-restart-stamp-not-now",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let err = restart::exec(&self.h.restart, &env.environ,"
            " self.epoch() as u64, env.execve);\n"
        ),
        new="        let err = restart::exec(&self.h.restart, &env.environ, 0, env.execve);\n",
        tests=(
            "worker::tests::rw21_drain_a_the_running_job_is_reported_then_the_worker_execs_restart",
        ),
        runner="cargo",
    ),
    Mutant(
        # Linux 의 빈 `/etc/machine-id` 를 신원으로 쓴다 — dbus 의 id 를 쓰는 Python 과
        # host_key 가 갈린다
        name="rs-machine-id-empty-file-wins",
        path="rust/rcmw/src/host.rs",
        old=(
            "    LINUX_MACHINE_ID.iter().find_map(|p| read(p)"
            ".map(|t| py_strip(&t).to_string()).filter(|t| !t.is_empty()))"
            " // mutcheck: rs-machine-id-empty-file-wins\n"
        ),
        new=(
            "    LINUX_MACHINE_ID.iter().find_map(|p| read(p).map(|t| py_strip(&t).to_string()))\n"
        ),
        tests=("host::tests::rw19_b_both_hardware_id_branches_answer_what_python_answers",),
        runner="cargo",
    ),
    Mutant(
        # 능력 보고가 하드웨어 신원 대신 `worker:<이름>` 을 보낸다 — 같은 머신이 Python 워커와 두
        # 호스트로 갈라진다(RW19 a)
        name="rs-host-key-falls-back-on-a-mac",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let key = host::host_key_from(host::hardware_id().as_deref(), &name);"
            " // mutcheck: rs-host-key-falls-back-on-a-mac\n"
        ),
        new="        let key = host::host_key_from(None, &name);\n",
        tests=(
            "worker::tests::"
            "rw19_worker_a_register_and_the_report_carry_the_host_facts_before_the_first_claim",
        ),
        runner="cargo",
    ),
    Mutant(
        # 프로브가 CLT 없는 맥의 shim 을 띄운다 — 설치 대화상자가 뜬다(결정 246)
        name="rs-probe-shim-runs",
        path="rust/rcmw/src/probe.rs",
        old="    if tools::tool_blocked(&resolved, shim) {\n",
        new="    if false && tools::tool_blocked(&resolved, shim) {\n",
        tests=("probe::tests::rw19_c_a_clt_shim_probe_is_missing_without_running_it",),
        runner="cargo",
    ),
    Mutant(
        # 수집기가 `.git` 폴더 안도 걷는다 — 저장소 내부가 글롭에 걸린다
        name="rs-artifact-walks-git",
        path="rust/rcmw/src/collect.rs",
        old='                if name != b".git" && !link {\n',
        new="                if !link {\n",
        tests=("collect::tests::rw18_f50_the_disposition_table_is_pythons",),
        runner="cargo",
    ),
    Mutant(
        # 수집 예외(스풀 폴더를 못 만듦)가 처분을 아예 지운다 — Python 은 failed +
        # upload_failed(F50)
        name="rs-collect-error-not-failed",
        path="rust/rcmw/src/collect.rs",
        old=(
            '        return Some(CollectResult::of(FAILED, Some("upload_failed")));'
            " // mutcheck: rs-collect-error-not-failed\n"
        ),
        new="        return None;\n",
        tests=("collect::tests::rw18_f50_the_disposition_table_is_pythons",),
        runner="cargo",
    ),
    Mutant(
        # 보내기 직전에 `pending` · `skipped` 묶음을 `ready` 로 보낸다 — 못 올린 묶음의 위장(F50)
        name="rs-unsent-bundle-reported-ready",
        path="rust/rcmw/src/sender.rs",
        old='            if b.get("state").and_then(Value::as_str) == Some("uploaded") {\n',
        new='            if b.get("state").and_then(Value::as_str) != Some("failed") {\n',
        tests=("collect::tests::rw18_f50_the_finish_dispositions_are_pythons",),
        runner="cargo",
    ),
    Mutant(
        # Rust 가 있는 미러를 다시 `git init` 한다 — Python 이 만든 미러를 이어 쓰지 않는다(RW17 a)
        name="rs-git-mirror-made-again",
        path="rust/rcmw/src/git.rs",
        old='        if mirror.join("HEAD").is_file() {\n',
        new='        if false && mirror.join("HEAD").is_file() {\n',
        tests=(
            "tests/test_rust_extras_m5u.py::test_rw17_a_python_and_rust_reuse_each_others_mirrors",
        ),
    ),
    Mutant(
        # 같은 이름의 프리셋이 두 번 오면 앞의 값을 남긴다 — Python 은 첫 자리에 뒤의 값(dict 대입,
        # RW19 c). 손으로 쓴 기대값 시험은 이름이 겹치지 않아 못 본다
        name="rs-caps-later-preset-dropped",
        path="rust/rcmw/src/probe.rs",
        old=(
            "                Some(slot) => slot.1 = entry,"
            " // mutcheck: rs-caps-later-preset-dropped\n"
        ),
        new="                Some(_) => {}\n",
        tests=("probe::tests::rw19_c_the_report_is_the_bytes_python_measures",),
        runner="cargo",
    ),
    Mutant(
        # 시한이 없는 프로브의 기본 10초를 0초로 — 그 프로브가 모두 timeout 이 된다(Python
        # `int(p.get("timeout_seconds") or 10)`, RW19 c)
        name="rs-probe-default-timeout-zero",
        path="rust/rcmw/src/probe.rs",
        old=(
            '            timeout_seconds: truthy_int(p.get("timeout_seconds")).unwrap_or(10).max(0)'
            " as u64, // mutcheck: rs-probe-default-timeout-zero\n"
        ),
        new=(
            '            timeout_seconds: truthy_int(p.get("timeout_seconds")).unwrap_or(0).max(0)'
            " as u64,\n"
        ),
        tests=("probe::tests::rw19_c_the_report_is_the_bytes_python_measures",),
        runner="cargo",
    ),
    Mutant(
        # Rust 워커가 자기 프로세스 env 에서 HOME 을 빼고 잰다 — 같은 맥의 Python 워커와 지문 ·
        # `missing_passthrough` 가 갈라진다(RW19 c, 같은 머신 e2e 만 본다)
        name="rs-caps-measured-without-home",
        path="rust/rcmw/src/worker.rs",
        old="        let env = probe::process_env(); // mutcheck: rs-caps-measured-without-home\n",
        new=(
            "        let env: Vec<(String, String)> = probe::process_env()"
            '.into_iter().filter(|(k, _)| k != "HOME").collect();\n'
        ),
        tests=(
            "tests/test_rust_extras_m5u.py::"
            "test_rw19_c_the_rust_worker_reports_what_the_python_worker_reports_here",
        ),
    ),
    Mutant(
        # 받은 ref 줄에 원격 URL 을 붙인다 — URL 에 박힌 자격이 잡 로그 파일로 간다(RW17 c)
        name="rs-git-fetched-line-names-the-url",
        path="rust/rcmw/src/git.rs",
        old=(
            '                (self.log)(&format!("[rcm] fetched {fetched}"));'
            " // mutcheck: rs-git-fetched-line-names-the-url\n"
        ),
        new='                (self.log)(&format!("[rcm] fetched {fetched} from {url}"));\n',
        tests=("worker::tests::rw17_worker_c_a_credential_in_the_url_never_leaves_git",),
        runner="cargo",
    ),
    # ── M5u PR5 P6-1 — 엣지 감사 GAP · P3 LOW 의 Rust 변이 ──
    Mutant(
        # 하위 폴더 경로를 손실 변환한 이름으로 잇는다 — UTF-8 이 아닌 폴더 아래가 통째로 빠지고
        # no_match 가 거짓이 된다(P6-1 G1 의 원래 결함)
        name="rs-artifact-dir-name-lossy",
        path="rust/rcmw/src/collect.rs",
        old=(
            "            stack.push((dir.join(OsStr::from_bytes(&name)), sub));"
            " // mutcheck: rs-artifact-dir-name-lossy\n"
        ),
        new="            stack.push((dir.join(String::from_utf8_lossy(&name).as_ref()), sub));\n",
        tests=("collect::tests::p6_g1_the_walk_vector_is_pythons",),
        runner="cargo",
    ),
    Mutant(
        # 이름을 바이트 순서로 줄 세운다 — Python 은 코드 포인트 순서라 먼저 여는 이름이
        # 달라진다(G1)
        name="rs-artifact-names-in-byte-order",
        path="rust/rcmw/src/collect.rs",
        old=(
            "    names.sort_by_cached_key(|n| py_chars(n));"
            " // mutcheck: rs-artifact-names-in-byte-order\n"
        ),
        new="    names.sort();\n",
        tests=("collect::tests::p6_g1_the_walk_vector_is_pythons",),
        runner="cargo",
    ),
    Mutant(
        # UTF-8 이 아닌 바이트를 U+FFFD 로 바꾼다 — 글롭 · 정렬 · 충돌이 Python 의
        # surrogateescape 글자와 갈라진다(G1)
        name="rs-artifact-name-escape-lossy",
        path="rust/rcmw/src/collect.rs",
        old=(
            "        out.extend(chunk.invalid().iter().map(|b| 0xDC00 + u32::from(*b)));"
            " // mutcheck: rs-artifact-name-escape-lossy\n"
        ),
        new="        out.extend(chunk.invalid().iter().map(|_| 0xFFFD));\n",
        tests=("collect::tests::p6_g1_the_walk_vector_is_pythons",),
        runner="cargo",
    ),
    Mutant(
        # 묶음에 쓸 수 없는 이름을 unsafe_path 로 버린다 — Python 은 UnicodeEncodeError 가 새어
        # failed + upload_failed 와 오류 이름 한 줄이다(G1)
        name="rs-artifact-unencodable-name-dropped",
        path="rust/rcmw/src/collect.rs",
        old=(
            "            return CollectResult { raised: Some(class),"
            ' ..CollectResult::of(FAILED, Some("upload_failed")) };'
            " // mutcheck: rs-artifact-unencodable-name-dropped\n"
        ),
        new=(
            "            let _ = class;\n"
            '            return CollectResult::of(DROPPED, Some("unsafe_path"));\n'
        ),
        tests=("collect::tests::p6_g1_the_walk_vector_is_pythons",),
        runner="cargo",
    ),
    Mutant(
        # check_path 를 어기는 이름을 열기 실패처럼 unsafe_path 로 버린다 — Python 은 PolicyError 가
        # collect 밖으로 새어 failed + upload_failed 와 오류 이름 한 줄이다(P6-2 G7)
        name="rs-artifact-policy-error-dropped",
        path="rust/rcmw/src/collect.rs",
        old=(
            '    let policy = || WriteError::Raised("PolicyError");'
            " // mutcheck: rs-artifact-policy-error-dropped\n"
        ),
        new=(
            "    let policy = || WriteError::Io(io::Error::new(io::ErrorKind::InvalidInput,"
            ' "artifact path breaks a path rule"));\n'
        ),
        tests=(
            "collect::tests::p6_g7_a_matched_name_that_breaks_check_path_fails_like_pythons_policy_error",
        ),
        runner="cargo",
    ),
    Mutant(
        # 산출물 PUT 의 4xx 처분을 뒤바꾼다 — 409 job_closed 가 failed, 그 밖의 4xx 가 skipped(G3)
        name="rs-artifact-4xx-bundle-states-swapped",
        path="rust/rcmw/src/sender.rs",
        old=(
            '            Step::Artifacts => set_state(&mut s.bundle, if failed { "failed" }'
            ' else { "skipped" }),\n'
        ),
        new=(
            '            Step::Artifacts => set_state(&mut s.bundle, if failed { "skipped" }'
            ' else { "failed" }),\n'
        ),
        tests=("collect::tests::p6_g3_",),
        runner="cargo",
    ),
    Mutant(
        # 시작 청소가 진짜 시계로 7일을 잰다 — 주입 시계와 갈라져 6일 된 폴더도 지운다(G4)
        name="rs-sweep-on-the-real-clock",
        path="rust/rcmw/src/worker.rs",
        old=(
            "        let cutoff = self.epoch() - (WORKSPACE_KEEP_DAYS * 86_400) as f64;"
            " // mutcheck: rs-sweep-on-the-real-clock\n"
        ),
        new="        let cutoff = epoch_now() - (WORKSPACE_KEEP_DAYS * 86_400) as f64;\n",
        tests=("worker::tests::p6_g4_",),
        runner="cargo",
    ),
    Mutant(
        # 죽은 세션의 큐가 finish 기록 없이도 산출물 · finish 단계로 간다 — 결과를 모르는 잡을
        # 다음 시작이 보고한다(G5)
        name="rs-dead-queue-reports-a-job-it-never-finished",
        path="rust/rcmw/src/sender.rs",
        old=(
            "        if !has_finish {\n            return None;\n        }\n"
            "        if self.art_due() {\n"
        ),
        new=(
            "        if !has_finish && self.dead.is_none() {\n            return None;\n        }\n"
            "        if self.art_due() {\n"
        ),
        tests=("worker::tests::p6_g5_",),
        runner="cargo",
    ),
    Mutant(
        # 호스트 명령이 끝난 뒤 stdout 을 시한 없이 기다린다 — 손자가 파이프를 쥐면 등록 길이
        # 멈춘다(T1)
        name="rs-host-command-waits-for-the-pipe",
        path="rust/rcmw/src/host.rs",
        old=(
            "        if Instant::now() >= until { // mutcheck: rs-host-command-waits-for-the-pipe\n"
        ),
        new="        if Instant::now() >= until + Duration::from_secs(86_400) {\n",
        tests=("host::tests::p6_t1_",),
        runner="cargo",
    ),
    Mutant(
        # 호스트 명령의 우두머리를 try_wait 로 거둔 뒤에 시한의 killpg 를 보낸다 — 그룹이
        # 비었으면 그 번호가 남의 그룹에 다시 쓰였을 수 있다(triage-1 L3)
        name="rs-host-command-reaps-before-killpg",
        path="rust/rcmw/src/host.rs",
        old=(
            "        let exited = crate::probe::leader_exited(pid);"
            " // mutcheck: rs-host-command-reaps-before-killpg\n"
        ),
        new="        let exited = matches!(child.try_wait(), Ok(Some(_)));\n",
        tests=("host::tests::triage1_l3_",),
        runner="cargo",
    ),
    Mutant(
        # 프로브 우두머리를 거둔 뒤에 목록에서 뺀다 — 그사이 kill_probes 가 재사용된 pgid 를
        # 죽일 수 있다(T4)
        name="rs-probe-reaped-while-listed",
        path="rust/rcmw/src/probe.rs",
        old=(
            "    lock(&live.st).1.retain(|g| *g != pid);\n"
            "    let status = child.wait().ok(); // mutcheck: rs-probe-reaped-while-listed\n"
            "    live.note_reaped(pid); // 거둔 바로 그때 — 시험 빌드가 목록을 본다\n"
        ),
        new=(
            "    let status = child.wait().ok();\n"
            "    live.note_reaped(pid);\n"
            "    lock(&live.st).1.retain(|g| *g != pid);\n"
        ),
        tests=("probe::tests::p6_t4_",),
        runner="cargo",
    ),
    # ── M5u PR6 — 서버가 내주는 rcmw 와 앞단의 받기(docs/m5u-workplan.md §4.5 · §7.6) ──
    Mutant(
        # 바이너리 받기가 리다이렉트를 따른다 — Bearer 토큰이 Location 의 호스트로 간다(F25 · RW22)
        name="m5u-binary-follow-takes-redirect",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    return no_redirect_opener()  # mutcheck: m5u-binary-follow-takes-redirect\n",
        new="    return urllib.request.build_opener()\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_redirect_is_not_followed_and_the_token_stays",
        ),
    ),
    Mutant(
        # sha256 대조를 건너뛴다 — 깨진 바이트가 캐시에 남고 exec 된다(RW22 (c))
        name="m5u-binary-sha-unchecked",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="        if actual != sha:  # mutcheck: m5u-binary-sha-unchecked\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_wrong_sha256_leaves_nothing_and_stops_with_exit_2",
        ),
    ),
    Mutant(
        # 서버가 준 바이너리의 sha256 이 틀리면 Python 으로 물러난다 — 그 길은 404
        # `no_worker_binary` 하나뿐이다(결정 362 · 365)
        name="m5u-fallback-on-bad-binary",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="            raise FetchError(  # mutcheck: m5u-fallback-on-bad-binary\n",
        new="            raise NoServedBinary(actual, sha) if True else FetchError(\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_wrong_sha256_leaves_nothing_and_stops_with_exit_2",
        ),
    ),
    Mutant(
        # 0700 이 아닌 캐시 폴더도 쓴다 — 남이 바꿔칠 수 있는 자리의 코드를 실행한다(RW22 (c))
        name="m5u-binary-cache-mode-unchecked",
        path="src/remote_ci_monitor/worker_binaries.py",
        old=(
            "    if stat.S_IMODE(st.st_mode) != 0o700:"
            "  # mutcheck: m5u-binary-cache-mode-unchecked\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_cache_folder_that_is_not_0700_is_refused",
        ),
    ),
    Mutant(
        # `local_rcmw_row` 가 바이너리가 없어도 ok 행을 낸다 — 라우트는 404 인데 `rcm check` 는
        # 말하지 않는다(결정 365 · RW20 (a))
        name="m5u-check-row-ignores-missing-rcmw",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    if missing:  # mutcheck: m5u-check-row-ignores-missing-rcmw\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw20_a_local_rcmw_row_is_absent_warn_or_ok",
            "tests/test_worker_binaries_m5u.py::test_rw20_a_rcm_check_warns_with_the_route_and_keeps_its_exit_code",
        ),
    ),
    Mutant(
        # `github-release` 가 `rcmw-smoke` 를 기다리지 않는다 — 스모크가 빨개도 Release 가 나간다
        # (결정 391 · RW33 · PLAN 「fail-open 금지」)
        name="m5u-release-ignores-rcmw-smoke",
        path=".github/workflows/release.yml",
        old="    needs: [smoke, rcmw-smoke]  # mutcheck: m5u-release-ignores-rcmw-smoke\n",
        new="    needs: smoke\n",
        tests=(
            "tests/test_ci_release_workflow.py::"
            "test_rw33_github_release_and_pypi_wait_for_the_rcmw_smoke",
        ),
    ),
    # ── M5u PR6 P2-2 — 대조 검증자의 빈 곳(캐시 뿌리 · 소유 · 흘림 상한 · 404 코드) ──
    Mutant(
        # 캐시 뿌리가 안전하지 않을 때 `FollowError.reason`(속성)을 불러 TypeError 로 죽는다 —
        # 앞단이 한 줄 · 종료 2 대신 트레이스백을 남긴다(P2-2 에서 고친 결함, RW22 (c))
        name="m5u-binary-cache-root-reason-crash",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="        reason = e.reason  # mutcheck: m5u-binary-cache-root-reason-crash\n",
        new="        reason = e.reason()\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_the_cache_root_and_the_sha_folder_are_checked_too",
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_cache_folder_of_another_user_is_refused",
        ),
    ),
    Mutant(
        # 남의 소유인 캐시 폴더도 쓴다 — 「0700 · 내 소유」 의 둘째 반(RW22 (c))
        name="m5u-binary-cache-owner-unchecked",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    if st.st_uid != os.geteuid():  # mutcheck: m5u-binary-cache-owner-unchecked\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_cache_folder_of_another_user_is_refused",
        ),
    ),
    Mutant(
        # 상한을 선언한 길이에만 건다 — 길이를 속이고 chunked 로 흘리는 서버가 상한을 넘긴다
        # (RW22 (c) · 64 MiB)
        name="m5u-binary-stream-past-length",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="                if got > size:  # mutcheck: m5u-binary-stream-past-length\n",
        new="                if False:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_stream_past_the_cap_is_refused_whatever_the_length_says",
            "tests/test_worker_binaries_m5u.py::test_rw22_c_the_read_loop_stops_past_the_declared_length",
        ),
    ),
    Mutant(
        # 코드를 보지 않고 404 면 모두 Python 으로 물러난다 — 라우트가 없는 서버 · 다른 코드의
        # 404 도 Python 워커가 된다(결정 362 · 365, 「Python 으로 도는 길은 하나뿐」)
        name="m5u-fallback-on-any-404",
        path="src/remote_ci_monitor/worker_binaries.py",
        old='            if isinstance(doc, dict) and doc.get("code") == NO_BINARY_CODE:\n',
        new="            if True:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::"
            "test_rw22_c_q4_a_only_404_no_worker_binary_falls_back_other_failures_stop_with_exit_2",
        ),
    ),
    Mutant(
        # `pypi` 가 `rcmw-smoke` 를 기다리지 않는다 — 스모크가 빨개도 wheel 이 나간다(결정 391)
        name="m5u-pypi-ignores-rcmw-smoke",
        path=".github/workflows/release.yml",
        old="    needs: [smoke, rcmw-smoke]  # mutcheck: m5u-pypi-ignores-rcmw-smoke\n",
        new="    needs: smoke\n",
        tests=(
            "tests/test_ci_release_workflow.py::"
            "test_rw33_github_release_and_pypi_wait_for_the_rcmw_smoke",
        ),
    ),
    Mutant(
        # `RUST_REPLACED` 의 대신하는 시험이 skip · xfail 이어도 받는다 — 이름은 맞는데 Rust 판에서
        # 아무것도 대신하지 않는다(RW26 (e))
        name="m5u-twin-skip-ok",
        path="tests/conftest.py",
        old=(
            "        elif node in twins and name in _skipped_tests(root / path):"
            "  # mutcheck: m5u-twin-skip-ok\n"
        ),
        new="        elif False:\n",
        tests=(
            "tests/test_e2e_worker_impl_m5u.py::"
            "test_rw26_e_a_twin_that_is_skipped_or_xfailed_does_not_replace_anything",
        ),
    ),
    # ── M5u PR6 P6-1 — 캐시 쓰기 실패 · 치우기 · 바뀐 캐시 · 동시 받기 · 못 여는 바이너리 ──
    Mutant(
        # 임시 파일을 만드는 mkstemp 가 try 밖이다 — 가득 찬 디스크 · 읽기 전용이면 OSError 가
        # 앞단과 `rcm worker --check` 를 트레이스백으로 뚫는다(G1)
        name="m5u-binary-mkstemp-escapes",
        path="src/remote_ci_monitor/worker_binaries.py",
        old=("    try:\n        fd, name = tempfile.mkstemp(prefix=TMP_PREFIX, dir=dest_folder)\n"),
        new=("    fd, name = tempfile.mkstemp(prefix=TMP_PREFIX, dir=dest_folder)\n    try:\n"),
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_full_or_read_only_cache_stops_with_one_line_and_exit_2",
            "tests/test_worker_binaries_m5u.py::test_rw22_worker_check_shows_a_full_cache_as_one_fail_row",
        ),
    ),
    Mutant(
        # 임시 파일을 지우다 난 오류가 앞의 사유(sha256 불일치)를 가린다(G1)
        name="m5u-binary-cleanup-hides-reason",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    with contextlib.suppress(OSError):  # mutcheck: m5u-binary-cleanup-hides-reason\n",
        new="    with contextlib.nullcontext():\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_cleanup_that_fails_does_not_hide_the_reason",
        ),
    ),
    Mutant(
        # `<sha16>/` 안의 받다 죽은 `.tmp-*` 를 보지 않는다 — 64 MiB 까지 영영 남는다(G2)
        name="m5u-binary-leftovers-stay",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="            inner = sorted(os.listdir(path)) if stat.S_ISDIR(st.st_mode) else []\n",
        new="            inner = []\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_downloads_left_by_a_killed_front_are_removed_after_an_hour",
        ),
    ),
    Mutant(
        # 앞단이 캐시를 치우지 않는다 — 서버 판마다 `<sha16>/` 가 쌓인다(G6)
        name="m5u-binary-cache-never-pruned",
        path="src/remote_ci_monitor/worker_binaries.py",
        old=(
            "    prune_cache(folder, protect=dest_folder)"
            "  # mutcheck: m5u-binary-cache-never-pruned\n"
        ),
        new="    pass\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_only_the_last_three_binaries_stay_and_the_one_it_runs_is_kept",
        ),
    ),
    Mutant(
        # 지금 exec 할 판도 오래됐으면 지운다(G6 「지금 도는 바이너리는 지우지 않는다」)
        name="m5u-binary-prune-drops-the-running-one",
        path="src/remote_ci_monitor/worker_binaries.py",
        old=(
            "        if i < keep or path == protect:"
            "  # mutcheck: m5u-binary-prune-drops-the-running-one\n"
        ),
        new="        if i < keep:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_prune_keeps_the_protected_folder_even_when_it_is_the_oldest",
        ),
    ),
    Mutant(
        # 고를 때 「방금 썼다」 를 찍지 않는다 — 쓰는 판이 디스크에서 오래됐다는 이유로 세 판에서
        # 밀려나고, 쓰지 않는 판이 남는다(G6)
        name="m5u-binary-use-not-stamped",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="        os.utime(path)  # mutcheck: m5u-binary-use-not-stamped\n",
        new="        pass\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_only_the_last_three_binaries_stay_and_the_one_it_runs_is_kept",
        ),
    ),
    Mutant(
        # 캐시에 파일이 있기만 하면 그 바이트를 exec 한다 — 나중에 바뀐 파일을 다시 받지 않는다(G3)
        name="m5u-binary-cache-hit-unchecked",
        path="src/remote_ci_monitor/worker_binaries.py",
        old=(
            "        if _sha_of(dest) != sha:"
            "  # 같으면 이미 받아 둔 같은 바이트 — 본문은 읽지 않고 닫는다\n"
        ),
        new="        if not dest.exists():\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_a_cached_binary_that_changed_on_disk_is_fetched_again",
        ),
    ),
    Mutant(
        # 동시에 받다 진 쪽이 「이미 있다」 며 옮기지 않고 임시 파일을 남긴다(G4)
        name="m5u-binary-loser-leaves-temp",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    if tmp is not None:\n        try:\n            os.replace(tmp, dest)\n",
        new=(
            "    if tmp is not None and not dest.exists():\n"
            "        try:\n"
            "            os.replace(tmp, dest)\n"
        ),
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_two_fronts_fetching_at_once_both_run_it_and_leave_no_temp_file",
        ),
    ),
    Mutant(
        # 있기만 하고 못 여는 바이너리(모드 000)를 「내준다」 로 본다 — 라우트는 일반 500, 행은
        # 트레이스백(G5)
        name="m5u-binary-served-unopenable",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    except OSError as e:  # mutcheck: m5u-binary-served-unopenable\n",
        new="    except FileNotFoundError as e:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw20_a_rw22_an_unreadable_served_binary_is_404_and_a_check_warning",
        ),
    ),
    Mutant(
        # `~모르는사용자` 의 RuntimeError 가 `rcm check` 와 라우트를 뚫는다(P3 LOW (a))
        name="m5u-binary-folder-name-crashes",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    except (RuntimeError, ValueError):  # mutcheck: m5u-binary-folder-name-crashes\n",
        new="    except ValueError:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw20_a_a_folder_that_cannot_be_named_is_a_warning_not_a_traceback",
        ),
    ),
    Mutant(
        # 받기 전체의 120초 상한이 지나도 끊지 않는다 — 조금씩 흘리는 서버에 앞단이 매달린다
        # (P3 LOW (b))
        name="m5u-binary-fetch-unbounded",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    if got is _TIMEOUT:\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::test_rw22_c_the_whole_fetch_is_bounded_by_120_seconds",
        ),
    ),
    Mutant(
        # `rcmw-build` 가 러너의 arch 를 찍기만 한다 — x86_64 바이너리가 aarch64 이름으로
        # 나간다(P3 LOW (c))
        name="m5u-rcmw-build-takes-any-arch",
        path=".github/workflows/release.yml",
        old=(
            '[ "$ARCH" = arm64 ] || { echo "::error::rcmw-build runs on $ARCH; the published '
            'target is arm64"; exit 1; }  # mutcheck: m5u-rcmw-build-takes-any-arch\n'
        ),
        new="true\n",
        tests=(
            "tests/test_ci_release_workflow.py::test_rw33_rcmw_build_refuses_a_runner_that_is_not_arm64",
        ),
    ),
    Mutant(
        # e2e 가 부를 때마다 같은 판을 다시 빌드한다 — 빌드 잠금 아래에서 다른 xdist 워커가
        # 기다린다(P3 LOW (e))
        name="m5u-versioned-rcmw-rebuilds",
        path="tests/test_e2e_rust_follow_m5u.py",
        old="    if version in _VERSIONED:\n        return _VERSIONED[version]\n",
        new="",
        tests=(
            "tests/test_e2e_rust_follow_m5u.py::"
            "test_rw21_versioned_rcmw_builds_each_version_once_and_clears_what_dead_runs_left",
        ),
    ),
    # ── M5u PR6 triage-1 — 못 여는 rcmw 의 까닭 · 판정한 그 파일을 보내기 ──
    Mutant(
        # 있는데 못 여는 바이너리에도 행이 「no rcmw … in <폴더>」 만 말한다 — 운영자가 모드 ·
        # 소유자를 볼 줄 모른다(triage-1 L1)
        name="m5u-check-row-hides-why-unopenable",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="        if why:  # mutcheck: m5u-check-row-hides-why-unopenable\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::"
            "test_rw20_a_l1_a_binary_there_but_unopenable_is_named_in_the_row_and_logged_once",
        ),
    ),
    Mutant(
        # 같은 까닭을 요청마다 서버 로그에 남긴다 — 워커마다 재시작마다 한 줄씩 쏟아진다
        # (triage-1 L1)
        name="m5u-route-logs-every-refusal",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="        if _REFUSALS.get(key) == why:  # mutcheck: m5u-route-logs-every-refusal\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_binaries_m5u.py::"
            "test_rw20_a_l1_a_binary_there_but_unopenable_is_named_in_the_row_and_logged_once",
            "tests/test_worker_binaries_m5u.py::"
            "test_rw20_a_l1_the_server_logs_the_reason_again_only_after_it_was_served_in_between",
        ),
    ),
    Mutant(
        # 보내기가 판정한 파일 대신 경로를 다시 연다 — 판정과 보내기 사이에 지워지면 500,
        # 바뀌면 판정하지 않은 바이트를 보낸다(triage-1 L2)
        name="m5u-send-binary-reopens-the-path",
        path="src/remote_ci_monitor/worker_binaries.py",
        old="    fh = served.fh  # mutcheck: m5u-send-binary-reopens-the-path\n",
        new='    fh = open(served.path, "rb")  # noqa: SIM115\n',
        tests=(
            "tests/test_worker_binaries_m5u.py::"
            "test_rw22_a_binary_removed_while_the_route_reads_its_sums_is_never_a_500",
        ),
    ),
    # ── mutcheck 의 cargo 대상 폴더를 자리마다 하나 (perf/mutcheck-cargo-target-per-slot) ──
    Mutant(
        # 사본의 `rust/` mtime 을 원본 값 그대로 둔다 — cargo 가 자리 폴더에 앞 변이가 남긴
        # 빌드를 「새것」으로 읽어 다음 변이가 남의 바이너리를 시험한다(CS4)
        name="mc-slot-keeps-the-copied-mtimes",
        path="scripts/mutcheck.py",
        old="    fresh_rust_sources(tmp)  # mutcheck: mc-slot-keeps-the-copied-mtimes\n",
        new="",
        tests=(
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs4_the_next_copy_in_a_slot_is_rebuilt_from_its_own_source",
        ),
    ),
    Mutant(
        # 돌려받은 폴더를 두 번 줄 세운다 — 두 변이가 한 대상 폴더를 동시에 쓴다(CS1)
        name="mc-slot-shared-at-once",
        path="scripts/mutcheck.py",
        old="            self._free.put(folder)  # mutcheck: mc-slot-shared-at-once\n",
        new="            self._free.put(folder)\n            self._free.put(folder)\n",
        tests=(
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs1_slots_are_reused_never_shared_at_once_and_live_outside_the_copy",
        ),
    ),
    Mutant(
        # 터진 변이의 폴더도 돌려받는다 — 시한을 넘긴 cargo 의 rustc 가 쓰는 폴더를 다음 변이가
        # 쓴다(CS3)
        name="mc-slot-of-a-crash-reused",
        path="scripts/mutcheck.py",
        old="        if reusable:  # mutcheck: mc-slot-of-a-crash-reused\n",
        new="        if True:\n",
        tests=(
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs3_a_slot_whose_mutant_crashed_is_not_reused",
        ),
    ),
    Mutant(
        # 실행이 끝나도 자리 폴더를 지우지 않는다 — 돌 때마다 임시 폴더에 빌드가 쌓인다(CS2)
        name="mc-slots-left-behind",
        path="scripts/mutcheck.py",
        old=(
            "        shutil.rmtree(self.root, ignore_errors=True)"
            "  # mutcheck: mc-slots-left-behind\n"
        ),
        new="        pass\n",
        tests=(
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs2_no_slot_folder_is_left_after_a_run_a_failure_or_a_crash",
        ),
    ),
    Mutant(
        # Ctrl-C 뒤에 줄 선 변이를 다 돌린다 — 자리 폴더도 그 뒤에야 지운다(CS2)
        name="mc-ctrl-c-runs-the-queue",
        path="scripts/mutcheck.py",
        old=(
            "                pool.shutdown(wait=False, cancel_futures=True)"
            "  # mutcheck: mc-ctrl-c-runs-the-queue\n"
        ),
        new="",
        tests=(
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs2_ctrl_c_removes_the_slots_and_runs_no_queued_mutant",
        ),
    ),
    Mutant(
        # cargo 러너의 `.rs` 변이도 컴파일 확인에서 릴리스 빌드를 한다 — 그 `cargo test` 가 쓰지
        # 않는 LTO 빌드에 변이마다 12초쯤 쓴다(CS5)
        name="mc-cargo-mutant-builds-release",
        path="scripts/mutcheck.py",
        old='    if runner != "cargo":  # mutcheck: mc-cargo-mutant-builds-release\n',
        new="    if True:\n",
        tests=(
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs5_a_cargo_mutant_checks_its_compile_with_the_test_build_only",
        ),
    ),
    Mutant(
        # pytest 러너의 `.rs` 변이가 릴리스 빌드를 확인하지 않는다 — 그 시험이 쓰는 릴리스
        # 바이너리만 컴파일되지 않는 변이를 「잡힘」으로 센다(CS5 · CS6)
        name="mc-rs-release-unchecked",
        path="scripts/mutcheck.py",
        old=(
            '        builds.append(("build", "--release", "--locked"))'
            "  # mutcheck: mc-rs-release-unchecked\n"
        ),
        new="        pass\n",
        tests=(
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs5_a_cargo_mutant_checks_its_compile_with_the_test_build_only",
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs6_a_mutant_that_does_not_compile_is_a_problem_not_a_catch",
        ),
    ),
    Mutant(
        # 컴파일 확인의 실패를 보지 않는다 — 컴파일 오류로 빨간 변이를 「잡힘」으로 센다(CS6)
        name="mc-compile-error-counted-as-caught",
        path="scripts/mutcheck.py",
        old="        if done.returncode != 0:  # mutcheck: mc-compile-error-counted-as-caught\n",
        new="        if False:\n",
        tests=(
            "tests/test_mutcheck_cargo_slots.py::"
            "test_cs6_a_mutant_that_does_not_compile_is_a_problem_not_a_catch",
        ),
    ),
    # ── M5u PR7 — 서버의 구현 표식 · 점검과 doctor 의 구현 행 · 가드의 rcmw ──
    Mutant(
        # 서버가 키 없는 워커(Python)를 python 으로 채운다 — 결정 374 는 「—」(§7.6)
        name="m5u-impl-marker-defaults-python",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "            impl = self.worker_impl_of(view.id)"
            "  # mutcheck: m5u-impl-marker-defaults-python\n"
        ),
        new='            impl = self.worker_impl_of(view.id) or "python"\n',
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw35_a_rust_worker_shows_rust_and_a_python_worker_has_no_key",
        ),
    ),
    Mutant(
        # 표식을 `_check_pairing` 앞에서 읽는다 — 짝짓기가 거절한 등록이 표식을 바꾼다(RW35)
        name="m5u-impl-marker-before-pairing",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        self._check_pairing(token, body, session, pool)\n",
        new=(
            '        self.remember_worker_impl(token.name, body.get("worker_impl"))\n'
            "        self._check_pairing(token, body, session, pool)\n"
        ),
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw35_d_a_registration_refused_by_pairing_leaves_no_marker",
        ),
    ),
    Mutant(
        # 새 세션(새 프로세스)이 표식을 바꾸지 않는다 — 앞 프로세스의 rust 를 물려받는다(RW35)
        name="m5u-impl-marker-inherited",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        # 구현 표식(M5u 결정 374) — 새 프로세스의 값이다."
            " 안 보낸 Python 워커면 지운다\n"
            '        self.remember_worker_impl(token.name, body.get("worker_impl"))'
            "  # type: ignore[attr-defined]\n"
        ),
        new="",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw35_b_every_registration_replaces_the_marker",
        ),
    ),
    Mutant(
        # `rcm worker --check` 가 격리 속성을 보지 않는다 — 브라우저로 받은 rcmw 가 ok(RW24)
        name="m5u-check-ignores-quarantine",
        path="src/remote_ci_monitor/cli.py",
        old="    if got.quarantine:  # mutcheck: m5u-check-ignores-quarantine\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_check_names_the_quarantine_attribute_and_how_to_clear_it",
        ),
    ),
    Mutant(
        # doctor 의 구현 행이 관문을 보지 않는다 — `rcm worker` 가 종료 2 로 거절할 설정이 ok(RW24)
        name="m5u-doctor-skips-the-gate",
        path="src/remote_ci_monitor/doctor.py",
        old="        wl.refuse_unsupported(cfg)\n",
        new="        pass\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_doctor_names_a_config_the_rust_gate_refuses",
        ),
    ),
    Mutant(
        # 가드가 `rcmw` 를 알아보지 못한다 — 운영 설정으로 부른 `rcmw run` 이 지나간다(§7.6)
        name="m5u-guard-misses-rcmw",
        path="tools/guard_production.py",
        old="    if head == RCMW:  # mutcheck: m5u-guard-misses-rcmw\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_rcmw_run_gets_the_same_refusal_as_rcm_worker",
        ),
    ),
    Mutant(
        # 가드가 넘기기 문서의 `data_dir` 을 보지 않는다 — 운영 data_dir 을 넘긴 rcmw 가 지나간다
        name="m5u-guard-ignores-the-handoff",
        path="tools/guard_production.py",
        old="    if inside(data, prod.data_dir):\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_a_handoff_file_that_names_the_production_data_dir_is_refused",
        ),
    ),
    Mutant(
        # PR7 P3 1라운드 H1 — 꼬리가 시험 설정이면 읽지 못한 넘기기를 믿는다(fail-open)
        name="m5u-guard-trusts-the-tail",
        path="tools/guard_production.py",
        old="    if last is None:  # mutcheck: m5u-guard-trusts-the-tail\n",
        new="    if last is None and tail:\n        return None\n    if last is None:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r1_h1_a_handoff_the_hook_cannot_read_is_refused_even_with_a_test_tail",
        ),
    ),
    Mutant(
        # PR7 P3 1라운드 H1 — 같은 fd 의 첫 리다이렉션을 쓴다. 셸은 마지막 것을 쓴다
        name="m5u-guard-first-redirect-wins",
        path="tools/guard_production.py",
        old="    last = next((r for r in reversed(redirects or []) if int(fd) in r.fds), None)\n",
        new="    last = next((r for r in (redirects or []) if int(fd) in r.fds), None)\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r1_h1_the_last_redirection_of_the_fd_is_the_one_the_shell_uses",
        ),
    ),
    Mutant(
        # PR7 P3 1라운드 M1 — 명령 앞의 리다이렉션이 argv[0] 에 남아 `rcmw` 를 가린다
        name="m5u-guard-prefix-redirect-hides",
        path="tools/guard_production.py",
        old=(
            "        skip = _redirection_width(tokens, index)"
            "  # mutcheck: m5u-guard-prefix-redirect-hides\n"
        ),
        new="        skip = 0\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r1_m1_a_redirection_before_the_command_does_not_hide_rcmw",
        ),
    ),
    Mutant(
        # PR7 P3 1라운드 M2 — `cargo run --bin rcmw -- run …` 을 보지 않는다
        name="m5u-guard-misses-cargo-rcmw",
        path="tools/guard_production.py",
        old="        inner = _cargo_rcmw(argv)  # mutcheck: m5u-guard-misses-cargo-rcmw\n",
        new="        inner = None\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r1_m2_rcmw_through_cargo_run_gets_the_same_judgement",
        ),
    ),
    Mutant(
        # PR7 P3 1라운드 L2 — `--check` 의 구현 행이 `rust binary` 행의 검사를 다시 한다
        name="m5u-check-runs-rcmw-twice",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "        checked = (binary[1] is True, binary[2])"
            "  # mutcheck: m5u-check-runs-rcmw-twice\n"
        ),
        new="        checked = None\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p3r1_l2_check_runs_rcmw_version_once_for_both_rows",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 원칙(3라운드에 허용 목록으로 다시 걸었다) — rcmw 그물에 든 명령이 평범한
        # rcmw 명령 하나가 아니어도 조각 판정의 답을 쓴다
        name="m5u-guard-rcmw-not-simple",
        path="tools/guard_production.py",
        old=(
            "    gate = _rcmw_plain(command) if net else None"
            "  # mutcheck: m5u-guard-rcmw-not-simple\n"
        ),
        new="    gate = None\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r2_the_hook_refuses_rcmw_text_it_cannot_read_as_bash_does",
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r2_5_a_command_substitution_is_refused",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 1 — `²` · `٣` 같은 ASCII 밖의 숫자를 fd 로 읽는다(`²` 는 훅을 터뜨린다)
        name="m5u-guard-unicode-digit-fd",
        path="tools/guard_production.py",
        old=(
            "        digits = prefix.isascii() and prefix.isdigit()"
            "  # mutcheck: m5u-guard-unicode-digit-fd\n"
        ),
        new="        digits = prefix.isdigit()\n",
        tests=(
            "tests/test_guard_production_rcmw.py::test_rw24_p3r2_1_only_ascii_digits_name_a_fd",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 2 — 조각 나누기가 줄 잇기와 따옴표 밖의 역슬래시를 모른다
        name="m5u-guard-split-ignores-backslashes",
        path="tools/guard_production.py",
        old='        if char == "\\\\":  # mutcheck: m5u-guard-split-ignores-backslashes\n',
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r2_2_the_split_reads_backslashes_as_bash_does",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 3 — 조각 나누기가 `$'…'` 를 평범한 작은따옴표로 읽는다
        name="m5u-guard-split-misses-ansi-quote",
        path="tools/guard_production.py",
        old=(
            '        if command.startswith("$\'", index):'
            "  # mutcheck: m5u-guard-split-misses-ansi-quote\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r2_3_the_split_reads_ansi_c_quotes_as_bash_does",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 4 — 한 개짜리 `&` 가 명령을 나누지 않는다
        name="m5u-guard-split-misses-ampersand",
        path="tools/guard_production.py",
        old=(
            "        # 한 개짜리 `&` 는 바탕 실행이라 명령을 나눈다"
            "  # mutcheck: m5u-guard-split-misses-ampersand\n"
            '        amp = char == "&" and prev not in ("<", ">") and not command.startswith'
            '(("&&", "&>"), index)\n'
        ),
        new="        amp = False\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r2_4_a_single_ampersand_does_not_hide_rcm_worker",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 — 대소문자를 가리지 않는 디스크에서 `RCMW` 를 rcmw 로 읽지 않는다
        name="m5u-guard-rcmw-case",
        path="tools/guard_production.py",
        old="    if FOLD_CASE and head.lower() == RCMW:  # mutcheck: m5u-guard-rcmw-case\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r2_rcmw_in_capitals_is_rcmw_on_a_case_folding_disk",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 6 — 대상을 고르지 않은(또는 다른 대상을 고른) `cargo run` 을 rcmw 로
        # 읽는다. 3라운드에 「rcmw 를 고를 때만」 규칙으로 다시 걸었다
        name="m5u-guard-cargo-run-any-project",
        path="tools/guard_production.py",
        old=(
            "    # 대상은 rcmw 로만  # mutcheck: m5u-guard-cargo-run-any-project\n"
            '    if not named or any(flag == "--example" or value != RCMW'
            " for flag, value in named):\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::test_rw24_p3r3_cargo_run_must_name_rcmw",
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_a_cargo_run_that_names_no_binary_never_passes",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 6 — 넘기기가 FIFO 여도 연다(쓰는 쪽이 올 때까지 훅이 멈춘다)
        name="m5u-guard-opens-a-fifo",
        path="tools/guard_production.py",
        old=(
            "        if not stat.S_ISREG(source.stat().st_mode):"
            "  # mutcheck: m5u-guard-opens-a-fifo\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::test_rw24_p3r2_6_a_fifo_handoff_is_not_opened",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 6 — NUL 이 든 넘기기 경로의 ValueError 가 훅을 터뜨린다
        name="m5u-guard-nul-path-crashes",
        path="tools/guard_production.py",
        old="    except (OSError, ValueError):  # mutcheck: m5u-guard-nul-path-crashes\n",
        new="    except OSError:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r2_6_a_nul_in_the_handoff_path_is_unreadable",
        ),
    ),
    Mutant(
        # PR7 P3 2라운드 — rcm · rcmw 를 판정하다 훅이 터지면 경고하고 허용한다
        name="m5u-guard-crash-allows-rcm",
        path="tools/guard_production.py",
        old="            if not _about_rcm(payload):  # mutcheck: m5u-guard-crash-allows-rcm\n",
        new="            if True:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r2_a_crash_while_judging_rcm_or_rcmw_is_a_deny",
        ),
    ),
    Mutant(
        # PR7 P3 3라운드 4 — 따옴표가 닫힌 뒤 앞 글자가 `>` 로 남아 `echo >'f'& rcm …` 의 `&` 를
        # `>&` 로 읽는다(rcm worker 가 숨는다)
        name="m5u-guard-split-quote-keeps-prev",
        path="tools/guard_production.py",
        old='            prev = "\'"  # mutcheck: m5u-guard-split-quote-keeps-prev\n',
        new="            pass\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_4_a_quoted_redirect_target_does_not_glue_the_next_ampersand",
        ),
    ),
    Mutant(
        # PR7 P3 3라운드 그물 — 글만 다루는 명령(`echo "… --handoff-fd …"`)도 그물에 든다
        name="m5u-guard-rcmw-net-reads-text",
        path="tools/guard_production.py",
        old="    if _only_text(command):  # mutcheck: m5u-guard-rcmw-net-reads-text\n",
        new="    if False:\n",
        tests=("tests/test_guard_production_rcmw.py::test_rw24_p3r3_ordinary_commands_pass",),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — 낱말 `--handoff-fd` 를 보지 않는다(이름을 바꾼 `/tmp/w run …`)
        name="m5u-guard-rcmw-net-misses-handoff",
        path="tools/guard_production.py",
        old=(
            "        # 낱말 `--handoff-fd`  # mutcheck: m5u-guard-rcmw-net-misses-handoff\n"
            '        if "--handoff-fd" in form:\n'
        ),
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_a_command_that_is_not_one_plain_rcmw_command_is_refused",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — `$` · 글롭으로 가린 `--handoff-f$X` 를 보지 않는다
        name="m5u-guard-rcmw-net-misses-hidden",
        path="tools/guard_production.py",
        old=(
            "        # 펼치기로 가린 `--h…`  # mutcheck: m5u-guard-rcmw-net-misses-hidden\n"
            "        if _HIDDEN_HANDOFF.search(form):\n"
        ),
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_a_command_that_is_not_one_plain_rcmw_command_is_refused",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — git · gh 의 메시지 값이면 명령 치환이 있어도 세지 않는다
        name="m5u-guard-rcmw-net-trusts-git",
        path="tools/guard_production.py",
        old="            if message and not runs:  # mutcheck: m5u-guard-rcmw-net-trusts-git\n",
        new="            if message:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_a_command_that_is_not_one_plain_rcmw_command_is_refused",
        ),
    ),
    Mutant(
        # PR7 P3 3라운드 평범한 꼴 — 명령 자리가 rcmw 가 아니어도(`./w run …`) 받는다
        name="m5u-guard-rcmw-plain-any-head",
        path="tools/guard_production.py",
        old="    if not _rcmw_name(head):  # mutcheck: m5u-guard-rcmw-plain-any-head\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_a_command_that_is_not_one_plain_rcmw_command_is_refused",
        ),
    ),
    Mutant(
        # PR7 P3 3라운드 평범한 꼴 — 넘기기 fd 를 두 번 채워도 마지막 것만 본다
        name="m5u-guard-rcmw-plain-duplicate-fd",
        path="tools/guard_production.py",
        old=(
            "    # 넘기기 fd 의 입력은 정확히 하나  # mutcheck: m5u-guard-rcmw-plain-duplicate-fd\n"
            "    if len(inputs) != 1 or fd not in inputs[0].fds:\n"
        ),
        new="    if not inputs or fd not in inputs[-1].fds:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_the_handoff_fd_has_exactly_one_plain_input_redirect",
        ),
    ),
    Mutant(
        # PR7 P3 3라운드 평범한 꼴 — `rcmw supervise … --` 안쪽의 할당 · 감싸기를 받는다
        name="m5u-guard-rcmw-plain-supervise-wrapper",
        path="tools/guard_production.py",
        old=(
            "        # 안쪽의 할당 · 감싸기 · 런처"
            "  # mutcheck: m5u-guard-rcmw-plain-supervise-wrapper\n"
            '        if _ASSIGNMENT.match(head) or _name(head) in _LAUNCHERS | {"cd", "pushd"}:\n'
        ),
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_supervise_judges_its_command_by_the_same_rule",
        ),
    ),
    Mutant(
        # PR7 P3 3라운드 평범한 꼴 — `run` 자리 밖의 `--handoff-fd`(이름 바꾼 안쪽 rcmw)를 받는다
        name="m5u-guard-rcmw-plain-extra-handoff",
        path="tools/guard_production.py",
        old=(
            "    if handoffs != (0 if fd is None else 1):"
            "  # mutcheck: m5u-guard-rcmw-plain-extra-handoff\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_supervise_judges_its_command_by_the_same_rule",
        ),
    ),
    Mutant(
        # PR7 P3 4라운드 1 — 조각 나누기가 here-document 몸을 모른다(몸 줄 `it's` 가 끝 낱말 뒤의
        # `rcm worker` 를 같은 조각에 붙인다)
        name="m5u-guard-split-misses-heredoc",
        path="tools/guard_production.py",
        old=(
            "        # here-document 를 여는 `<<`  # mutcheck: m5u-guard-split-misses-heredoc\n"
            '        if command.startswith("<<", index) and not command.startswith("<<<", index):\n'
        ),
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r4_1_a_body_apostrophe_does_not_hide_rcm_worker",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — git · gh 조각의 모든 낱말을 커밋 메시지로 본다(3라운드의 예외)
        name="m5u-guard-rcmw-net-trusts-any-git",
        path="tools/guard_production.py",
        old=(
            "        messages = _message_places(segment.plain())"
            "  # mutcheck: m5u-guard-rcmw-net-trusts-any-git\n"
        ),
        new=(
            "        words = segment.plain()\n"
            "        messages = (\n"
            "            set(range(len(words))) if words and _name(words[0]) in ('git', 'gh') "
            "else None\n"
            "        )\n"
        ),
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r4_3_text_that_git_or_gh_runs_is_under_the_net",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — here-document 몸의 낱말을 그물에 세지 않는다
        name="m5u-guard-rcmw-net-skips-bodies",
        path="tools/guard_production.py",
        old="        out += segment.bodies\n",
        new="        pass\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_a_command_that_is_not_one_plain_rcmw_command_is_refused",
        ),
    ),
    Mutant(
        # PR7 P3 4라운드 4b — `$(…)` 안의 here-document 몸을 셸 글로 읽는다(몸의 `don't`)
        name="m5u-guard-paren-ignores-heredoc",
        path="tools/guard_production.py",
        old='        if char == "\\n" and pending:  # mutcheck: m5u-guard-paren-ignores-heredoc\n',
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r4_4b_a_commit_message_from_a_quoted_here_document_passes",
        ),
    ),
    Mutant(
        # PR7 P3 4라운드 4b — 몸 안에 끝 낱말 줄이 먼저 와도 `"$(cat <<'EOF' …)"` 를 글로 본다
        name="m5u-guard-rcmw-quoted-cat-ends-early",
        path="tools/guard_production.py",
        old="    return word not in lines  # mutcheck: m5u-guard-rcmw-quoted-cat-ends-early\n",
        new="    return True\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r4_4b_a_here_document_that_ends_early_runs_the_rest",
        ),
    ),
    Mutant(
        # PR7 P3 4라운드 4a — 따옴표 안의 `~`(`3<'~/h.json'`)를 평범한 꼴로 받는다
        name="m5u-guard-rcmw-plain-quoted-tilde",
        path="tools/guard_production.py",
        old=(
            '    return any("~" in piece for piece in pieces)'
            "  # mutcheck: m5u-guard-rcmw-plain-quoted-tilde\n"
        ),
        new="    return False\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r4_4a_a_quoted_tilde_is_not_the_home_folder",
        ),
    ),
    Mutant(
        # PR7 P3 4라운드 4c — `=명령` · 가운데 `~` 처럼 셸이 펼칠 낱말을 평범한 꼴로 받는다
        name="m5u-guard-rcmw-plain-expands",
        path="tools/guard_production.py",
        old=(
            '    if text.startswith("="):  # mutcheck: m5u-guard-rcmw-plain-expands\n'
            "        return True\n"
        ),
        new="    return False\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r4_4c_a_word_the_shell_may_expand_is_not_plain",
        ),
    ),
    Mutant(
        # PR7 P3 4라운드 4c — 넘기기 fd 에 거는 다른 리다이렉션(`3<good 3>/tmp/x`)을 받는다
        name="m5u-guard-rcmw-plain-other-redirect",
        path="tools/guard_production.py",
        old=(
            "    # 넘기기 fd 에 거는 다른 리다이렉션"
            "  # mutcheck: m5u-guard-rcmw-plain-other-redirect\n"
            '    if any(fd in r.fds for r in redirects if r.op != "<"):\n'
        ),
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r3_the_handoff_fd_has_exactly_one_plain_input_redirect",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 나누기 — 셸이 실행하는 몸을 줄마다 나눈다(여러 줄 따옴표 뒤의 명령)
        name="m5u-guard-split-body-by-lines",
        path="tools/guard_production.py",
        old='                    out += _split_segments("\\n".join(lines))\n',
        new="                    out += [p for line in lines for p in _split_segments(line)]\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r5_3_a_quote_across_the_lines_of_a_run_body_is_split_with_the_body",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 나누기 — here-document 끝 낱말 줄을 조각으로 보지 않는다
        name="m5u-guard-split-drops-closing-line",
        path="tools/guard_production.py",
        old="                    out += _split_segments(command[closing:index])\n",
        new="                    pass\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r5_2_a_closing_word_line_is_still_a_command",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — 명령 자리가 아닌 rcmw 낱말을 세지 않는다(`then X=1 rcmw …`)
        name="m5u-guard-rcmw-net-misses-word",
        path="tools/guard_production.py",
        old="        if tail is None and _net_named(text):\n",
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r5_1_a_keyword_and_an_assignment_do_not_hide_rcmw",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — rcmw 에 맞을 수 있는 글롭(`*` · `r?mw`)을 세지 않는다
        name="m5u-guard-rcmw-net-misses-glob",
        path="tools/guard_production.py",
        old=(
            '    return glob and any(c in name for c in "*?[") and '
            "fnmatch.fnmatchcase(RCMW, name)\n"
        ),
        new="    return False\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r5_5_an_rcmw_word_anywhere_puts_the_text_under_the_net",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — 대소문자를 접는 디스크에서도 `RCMW` 를 접지 않는다
        name="m5u-guard-rcmw-net-case",
        path="tools/guard_production.py",
        old="    name = _name(word).lower() if FOLD_CASE else _name(word)\n",
        new="    name = _name(word)\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r5_rcmw_in_capitals_anywhere_on_a_case_folding_disk",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — 메시지 here-document 의 몸도 센다(`git commit -F - <<'EOF'` 막힘)
        name="m5u-guard-rcmw-net-message-body",
        path="tools/guard_production.py",
        old="    if line is not None:  # mutcheck: m5u-guard-rcmw-net-message-body\n",
        new="    if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_6_a_commit_message_here_document_body_is_outside_the_net",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — 메시지 here-document 첫 줄의 주석 · 수식 · 둘째 명령을 받는다
        name="m5u-guard-rcmw-message-heredoc-loose",
        path="tools/guard_production.py",
        old=(
            "        elif char in _MESSAGE_LINE_FORBIDDEN:"
            "  # mutcheck: m5u-guard-rcmw-message-heredoc-loose\n"
        ),
        new="        elif False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r5_6_each_way_out_is_exactly_its_shape",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — 평범한 cargo 도 그물에 든다(`cargo build -p rcmw` 막힘)
        name="m5u-guard-rcmw-net-trusts-cargo",
        path="tools/guard_production.py",
        old="    tail = _quiet_cargo(command)  # mutcheck: m5u-guard-rcmw-net-trusts-cargo\n",
        new="    tail = None\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_6_a_plain_cargo_build_of_rcmw_is_outside_the_net",
        ),
    ),
    Mutant(
        # PR7 P3 5라운드 그물 — 리다이렉션 · `cargo install` 이 든 cargo 도 그물 밖으로 본다
        name="m5u-guard-rcmw-quiet-cargo-loose",
        path="tools/guard_production.py",
        old=(
            '    if redirects or len(words) < 2 or words[0] != "cargo" or words[1] not in '
            "_CARGO_QUIET:\n"
        ),
        new='    if len(words) < 2 or words[0] != "cargo":\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r5_6_each_way_out_is_exactly_its_shape",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 4 — 그물이 할당 · 옵션 값의 `=` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-equals",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()<>`!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_4_each_cutting_letter_finds_rcmw_without_a_handoff_word",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 4 — 그물이 git 별칭의 `!` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-bang",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()<>`={},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_4_each_cutting_letter_finds_rcmw_without_a_handoff_word",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 4 — 그물이 중괄호 펼치기의 `,` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-comma",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{}:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_4_each_cutting_letter_finds_rcmw_without_a_handoff_word",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 4 — 그물이 경로 목록 · 원격 자리의 `:` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-colon",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_4_each_cutting_letter_finds_rcmw_without_a_handoff_word",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 4 — 그물이 중괄호 펼치기의 `{` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-lbrace",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_4_each_cutting_letter_finds_rcmw_without_a_handoff_word",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 4 — 그물이 중괄호 펼치기의 `}` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-rbrace",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{,:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_4_each_cutting_letter_finds_rcmw_without_a_handoff_word",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 1 — 그물이 `_shown` 글(풀린 이스케이프 · 치환 자리)을 보지 않는다
        name="m5u-guard-rcmw-net-ignores-shown",
        path="tools/guard_production.py",
        old="    pieces += _net_globs(letters) + _net_globs(_shown(text))\n",
        new="    pieces += _net_globs(letters)\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_1_a_name_wrapped_in_quotes_escapes_or_substitutions_is_rcmw",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 1 — `$'…'` 의 이스케이프를 풀지 않는다(`$'\\x72cmw'`)
        name="m5u-guard-rcmw-shown-keeps-escapes",
        path="tools/guard_production.py",
        old=(
            "            # `$'…'` 의 이스케이프를 푼다  "
            "# mutcheck: m5u-guard-rcmw-shown-keeps-escapes\n"
            "            out.append(_ansi_c(text[index + 2 : min(at, size)]))\n"
        ),
        new="            out.append(text[index + 2 : min(at, size)])\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_1_a_name_wrapped_in_quotes_escapes_or_substitutions_is_rcmw",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 1 — 낱말에 붙은 치환을 글자 그대로 두어 자른다(`r$(:)cmw`)
        name="m5u-guard-rcmw-shown-cuts-substitutions",
        path="tools/guard_production.py",
        old=(
            "            # 낱말에 붙은 치환  # mutcheck: m5u-guard-rcmw-shown-cuts-substitutions\n"
            "            out.append(char if end is None else _ANY)\n"
            "            index = index + 1 if end is None else end\n"
        ),
        new="            out.append(char)\n            index += 1\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_1_a_name_wrapped_in_quotes_escapes_or_substitutions_is_rcmw",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 1 — 치환뿐인 낱말(`"$HOME"`)도 이름 조각으로 센다
        name="m5u-guard-rcmw-net-substitution-alone",
        path="tools/guard_production.py",
        old="            if lettered:  # mutcheck: m5u-guard-rcmw-net-substitution-alone\n",
        new="            if True:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_1_a_word_that_is_only_a_substitution_is_not_a_name",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 2 — 괄호 식을 한 글자로 보지 않고 그 안에서 자른다(`rc[!x]w`)
        name="m5u-guard-rcmw-net-cuts-brackets",
        path="tools/guard_production.py",
        old='        if char == "[":  # mutcheck: m5u-guard-rcmw-net-cuts-brackets\n',
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_2_a_bracket_glob_is_one_letter_and_is_not_cut",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 3 — 평범한 cargo 가 정하지 않은 옵션(`--config`)도 받는다
        name="m5u-guard-rcmw-quiet-cargo-any-option",
        path="tools/guard_production.py",
        old=(
            "        else:  # 받지 않는 옵션 · 위치 인자  "
            "# mutcheck: m5u-guard-rcmw-quiet-cargo-any-option\n"
            "            return None\n"
        ),
        new="        else:\n            at += 1\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_3_the_cargo_way_out_takes_only_the_listed_options",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 3 — 평범한 cargo 의 `--` 뒤 꼬리를 세지 않는다(`-- rcmw`)
        name="m5u-guard-rcmw-net-trusts-cargo-tail",
        path="tools/guard_production.py",
        old=(
            "    # 평범한 cargo 의 `--` 뒤 꼬리  # mutcheck: m5u-guard-rcmw-net-trusts-cargo-tail\n"
            "    return tail is not None and any(_net_named(word) for word in tail)\n"
        ),
        new="    return False\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_3_the_cargo_way_out_takes_only_the_listed_options",
        ),
    ),
    Mutant(
        # PR7 P3 6라운드 5 — 훅이 터졌을 때 감싼 이름 · 괄호 글롭 · 가린 `--h…` 를 보지 않는다
        name="m5u-guard-crash-misses-hidden-rcmw",
        path="tools/guard_production.py",
        old="        return _net_hit(command)  # mutcheck: m5u-guard-crash-misses-hidden-rcmw\n",
        new="        return False\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p3r6_5_a_crash_on_a_hidden_name_is_a_deny",
        ),
    ),
    # ── M5u PR7 P6 — 엣지 감사 G1~G5 와 P3 7라운드 분류 몫 ──
    Mutant(
        # P6 G1 — 구현 행이 `rust binary` 행이 찾은 파일 대신 설정의 경로를 읽는다(서버가 내준
        # rcmw 면 빈 경로 → 현재 폴더)
        name="m5u-check-impl-reads-the-config-path",
        path="src/remote_ci_monitor/cli.py",
        old=(
            '        found = getattr(binary, "path", None)'
            "  # mutcheck: m5u-check-impl-reads-the-config-path\n"
        ),
        # 원래 결함 그대로 — 설정의 빈 경로를 바이너리로 읽어 현재 폴더가 된다(triage-1 2)
        new="        found = Path(cfg.rust_binary).expanduser().absolute()\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g1_check_shows_the_served_rcmw_it_fetched",
        ),
    ),
    Mutant(
        # P6 G1 — doctor 가 배포 target 이 아닌 머신에서도 서버의 rcmw 를 「확인 안 함」으로 둔다
        name="m5u-doctor-served-anywhere",
        path="src/remote_ci_monitor/doctor.py",
        old="            wl.served_target()  # mutcheck: m5u-doctor-served-anywhere\n",
        new="            pass\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g1_doctor_fails_where_no_rcmw_is_published_with_the_start_s_line",
        ),
    ),
    Mutant(
        # P6 G1 · G5 — doctor 가 확인하지 못한 구현 행을 ok 로 낸다
        name="m5u-doctor-unsure-is-ok",
        path="src/remote_ci_monitor/doctor.py",
        old="    if got.unsure:  # mutcheck: m5u-doctor-unsure-is-ok\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g1_doctor_says_the_served_rcmw_is_not_checked_rather_than_fail",
        ),
    ),
    Mutant(
        # P6 G2 — 바이너리 경로의 EACCES · EPERM 이 트레이스백으로 샌다
        name="m5u-binary-stat-raises",
        path="src/remote_ci_monitor/worker_launch.py",
        old="    except (OSError, ValueError) as e:  # mutcheck: m5u-binary-stat-raises\n",
        new="    except ValueError as e:\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g2_the_start_stops_with_exit_2_on_an_unreadable_binary",
        ),
    ),
    Mutant(
        # P6 G4 — 상대 경로 rust_binary 를 받는다
        name="m5u-relative-rust-binary",
        path="src/remote_ci_monitor/config.py",
        old=(
            "    # mutcheck: m5u-relative-rust-binary\n"
            "    if value and not Path(value).expanduser().is_absolute():\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g4_a_relative_rust_binary_is_a_config_error",
        ),
    ),
    Mutant(
        # P6 G5 — 격리 속성을 읽지 못한 실패를 「속성 없음」으로 읽는다(macOS)
        name="m5u-quarantine-error-is-clean",
        path="src/remote_ci_monitor/doctor.py",
        old=(
            "    # mutcheck: m5u-quarantine-error-is-clean\n"
            "    return False if ctypes.get_errno() in (errno.ENOATTR, errno.ENOENT) else None\n"
        ),
        new="    return False\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g5_an_attribute_that_cannot_be_read_is_unknown",
        ),
    ),
    Mutant(
        # P6 G5 — 읽지 못한 sha256 을 모르는 사실로 치지 않는다
        name="m5u-impl-unreadable-sha-is-ok",
        path="src/remote_ci_monitor/doctor.py",
        old="    if digest is None:  # mutcheck: m5u-impl-unreadable-sha-is-ok\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g5_check_warns_when_the_sha256_cannot_be_read",
        ),
    ),
    Mutant(
        # P6 G5 — 읽지 못한 격리 속성을 모르는 사실로 치지 않는다
        name="m5u-impl-unknown-quarantine-is-ok",
        path="src/remote_ci_monitor/doctor.py",
        old="    if marked is None:  # mutcheck: m5u-impl-unknown-quarantine-is-ok\n",
        new="    if False:\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g5_check_warns_when_the_quarantine_attribute_cannot_be_read",
        ),
    ),
    Mutant(
        # P6 G5 — `rcm worker --check` 가 확인하지 못한 구현 행을 ok 로 낸다
        name="m5u-check-unsure-is-ok",
        path="src/remote_ci_monitor/cli.py",
        old=(
            "    if got.unsure:  # 모르는 사실은 ok 가 아니다(P6 G5)"
            "  # mutcheck: m5u-check-unsure-is-ok\n"
        ),
        new="    if False:\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_rw24_p6_g5_check_warns_when_the_sha256_cannot_be_read",
        ),
    ),
    Mutant(
        # P6 6 — 그물이 `;` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-semicolon",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s&|()<>`=!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name",
        ),
    ),
    Mutant(
        # P6 6 — 그물이 `&` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-amp",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;|()<>`=!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name",
        ),
    ),
    Mutant(
        # P6 6 — 그물이 `|` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-pipe",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&()<>`=!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name",
        ),
    ),
    Mutant(
        # P6 6 — 그물이 `(` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-lparen",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|)<>`=!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name",
        ),
    ),
    Mutant(
        # P6 6 — 그물이 `)` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-rparen",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|(<>`=!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name",
        ),
    ),
    Mutant(
        # P6 6 — 그물이 `<` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-lt",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()>`=!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name",
        ),
    ),
    Mutant(
        # P6 6 — 그물이 `>` 에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-gt",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()<`=!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name",
        ),
    ),
    Mutant(
        # P6 6 — 그물이 백틱에서 낱말을 자르지 않는다
        name="m5u-guard-rcmw-net-keeps-backtick",
        path="tools/guard_production.py",
        old='_NET_BREAKS = re.compile(r"[\\s;&|()<>`=!{},:]+")\n',
        new='_NET_BREAKS = re.compile(r"[\\s;&|()<>=!{},:]+")\n',
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name",
        ),
    ),
    Mutant(
        # P6 7 — `_shown` 이 `$"…"` 의 `$` 를 떼지 않는다(`r$"c"mw`)
        name="m5u-guard-rcmw-shown-keeps-dollar-double",
        path="tools/guard_production.py",
        old="        elif text.startswith('$\"', index):\n            index += 1\n",
        new="        elif False:\n            index += 1\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_7_each_shown_and_bracket_branch_has_its_own_case[dollar-double]",
        ),
    ),
    Mutant(
        # P6 7 — `_shown` 이 `$'…'` 를 따로 읽지 않는다(`r$'c'mw`)
        name="m5u-guard-rcmw-shown-skips-dollar-single",
        path="tools/guard_production.py",
        old='        elif text.startswith("$\'", index):\n            at = index + 2\n',
        new="        elif False:\n            at = index + 2\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_7_each_shown_and_bracket_branch_has_its_own_case[dollar-single]",
        ),
    ),
    Mutant(
        # P6 7 — 괄호 식 안의 `[:` · `[=` · `[.` 클래스를 모른다(`rc[[.m.]]w`)
        name="m5u-guard-rcmw-bracket-ignores-classes",
        path="tools/guard_production.py",
        old='        if text.startswith(("[:", "[=", "[."), at):\n',
        new="        if False:\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_7_each_shown_and_bracket_branch_has_its_own_case[bracket-class]",
        ),
    ),
    Mutant(
        # P6 7 — `--handoff-fd` 를 `_shown` 글에서 찾지 않는다(`$'\\x2d\\x2dhandoff-fd'`)
        name="m5u-guard-rcmw-handoff-ignores-shown",
        path="tools/guard_production.py",
        old='    for form in (_letters(text), _shown(text).replace(_ANY, "$")):\n',
        new="    for form in (_letters(text),):\n",
        tests=(
            "tests/test_guard_production_rcmw.py::"
            "test_rw24_p6_7_each_shown_and_bracket_branch_has_its_own_case[handoff-shown]",
        ),
    ),
    Mutant(
        # triage-1 3 — 펼칠 수 없는 `~` 의 `RuntimeError` 가 설정 오류가 아니라 트레이스백으로 샌다
        name="m5u-rust-binary-home-unknown",
        path="src/remote_ci_monitor/config.py",
        old="    except RuntimeError:  # mutcheck: m5u-rust-binary-home-unknown\n",
        new="    except ArithmeticError:\n",
        tests=(
            "tests/test_worker_impl_marker_m5u.py::"
            "test_triage1_3_a_home_that_cannot_be_found_is_a_config_error",
            "tests/test_worker_impl_marker_m5u.py::"
            "test_triage1_3_check_stops_with_exit_2_on_a_home_that_cannot_be_found",
            "tests/test_worker_impl_marker_m5u.py::"
            "test_triage1_3_doctor_fails_on_a_home_that_cannot_be_found_in_the_service_env",
        ),
    ),
    Mutant(
        # dev-lite SG — 골든 대조가 `nullable_values` 자리의 `<null>` 을 다시 다른 타입으로 본다.
        # GPU 사용률을 못 읽는 러너에서 릴리스 스모크가 빨개진다(v0.14.0 `rcmw-smoke`)
        name="sg-golden-refuses-null-gpu-value",
        path="tests/worker_golden.py",
        old=(
            '        return kind if value == "<null>" else value'
            "  # mutcheck: sg-golden-refuses-null-gpu-value\n"
        ),
        new="        return value\n",
        tests=(
            "tests/test_worker_golden_gpu_null_sg.py::"
            "test_sg1_a_heartbeat_without_gpu_utilization_matches_the_golden",
            "tests/test_worker_golden_gpu_null_sg.py::"
            "test_sg1_a_raw_heartbeat_with_a_null_utilization_matches_one_with_a_number",
            "tests/test_worker_golden_gpu_null_sg.py::"
            "test_sg2_a_heartbeat_without_gpu_memory_matches_the_golden",
        ),
    ),
    Mutant(
        # 첫 Linux 전체 실행 — 골든 대조가 Linux 워커의 `platform_values` 자리를 아무 값이나 맞다고
        # 본다. Linux 에서 보고가 바뀌어도 골든이 초록이다
        name="linux-golden-accepts-any-form",
        path="tests/worker_golden.py",
        old="            if not (golden or same):  # mutcheck: linux-golden-accepts-any-form\n",
        new="            if False:\n",
        tests=(
            "tests/test_worker_golden_m5u.py::"
            "test_rw10_another_form_from_a_linux_worker_is_still_a_difference",
            "tests/test_worker_golden_m5u.py::"
            "test_rw10_a_linux_worker_that_sends_the_macos_forms_is_a_difference",
        ),
    ),
    Mutant(
        # dev-lite DP — doctor 가 pip 트램펄린의 따옴표 경로를 다시 빈칸에서 자른다. 새 Mac 의 pipx
        # 경로(`~/Library/Application Support/…`)에서 `service python` 이 모름, 종료 3 이 된다
        name="dp-trampoline-splits-on-spaces",
        path="src/remote_ci_monitor/doctor.py",
        old="                exec_words = shlex.split(m.group(1)) if m is not None else []\n",
        new=(
            "                exec_words = m.group(1).replace('\"', ' ').split()"
            " if m is not None else []\n"
        ),
        tests=(
            "tests/test_doctor.py::test_dp1_a_quoted_trampoline_path_with_spaces_is_read_whole",
            "tests/test_doctor_cli.py::"
            "test_dp1_doctor_measures_the_service_python_behind_a_spaced_trampoline",
            "tests/test_doctor_cli.py::test_dp3_a_pip_made_console_script_in_a_spaced_venv",
        ),
    ),
    Mutant(
        # dev-lite CK — 주소 없는 `rcm check --config <server.toml>` 이 다시 같은 망을 찾는다.
        # 설치 시험에서 시험 서버 대신 운영 서버를 점검했다(결정 2A, 2026-12-01)
        name="check-config-discovers",
        path="src/remote_ci_monitor/cli.py",
        old="    if own_server:  # mutcheck: check-config-discovers\n",
        new="    if False:\n",
        tests=(
            "tests/test_cli_check_config_server.py::"
            "test_ck1_check_config_checks_its_own_server_and_does_not_discover",
            "tests/test_cli_check_config_server.py::"
            "test_ck2_an_any_address_bind_is_checked_on_loopback",
        ),
    ),
    Mutant(
        # dev-lite CK — 따라가기(`_follow_first`)가 주소 없는 `check --config` 에서도 다시 같은
        # 망을 찾는다. 명령은 설정 서버를 보지만 따라가기는 운영 서버를 찾는다(P3 r1, 2026-12-01)
        name="check-config-follow-discovers",
        path="src/remote_ci_monitor/cli.py",
        old="        if wanted and own:  # mutcheck: check-config-follow-discovers\n",
        new="        if False:\n",
        tests=(
            "tests/test_cli_check_config_server.py::"
            "test_ck1_the_follow_step_does_not_discover_for_check_config",
        ),
    ),
    Mutant(
        # dev-lite CK3 — 준 주소의 포트가 `--config` 의 포트와 달라도 경고 행이 나오지 않는다
        # (P3 r1, 2026-12-01)
        name="check-config-port-row-silent",
        path="src/remote_ci_monitor/cli.py",
        old="    if port_row is not None:  # mutcheck: check-config-port-row-silent\n",
        new="    if False:\n",
        tests=(
            "tests/test_cli_check_config_server.py::"
            "test_ck3_a_given_server_wins_and_a_different_port_is_warned",
        ),
    ),
    # ── test/ci-flaky-load-tests — 부하에서 흔들린 rcm-ci 시험 셋(FL1 · FL2 · FL3) ──
    Mutant(
        # Chrome 변이의 pytest 가 다시 직렬 예산 20초로 잰다 — 부하 속 찬 Chrome 기동이 대조군을
        # 빨갛게 만든다(rcm-ci 잡 4541)
        name="fl1-chrome-mutant-serial-budget",
        path="scripts/mutcheck.py",
        old="            env.setdefault(SLOW_SECONDS_ENV, CHROME_SLOW_SECONDS)\n",
        new="            pass\n",
        tests=(
            "tests/test_mutcheck_parallel.py::"
            "test_fl1_a_chrome_mutant_runs_its_tests_with_the_parallel_budget",
        ),
    ),
    Mutant(
        # start 시험이 행 상태만 기다리고 회차 끝 로그 줄은 곧바로 본다 — 감시 스레드가 줄을
        # 상태보다 늦게 남기면 빨갛다(rcm-ci 잡 4557)
        name="fl2-round-line-not-waited",
        path="tests/test_server_release_versions.py",
        old='        return ended and srv.store.get_version(vid)["state"] != "running"\n',
        new='        return srv.store.get_version(vid)["state"] != "running"\n',
        tests=(
            "tests/test_server_release_versions.py::"
            "test_fl2_the_round_check_passes_when_the_log_line_lands_after_the_state",
        ),
    ),
    Mutant(
        # 자식 시험을 pytest 의 그룹에 둔다 — 자식이 끝난 뒤 부모 1 에 붙은 자손을 찾을 그룹이
        # 없어 남는다(rcm-ci 잡 4527 의 고아)
        name="fl3-tree-child-stays-in-the-pytest-group",
        path="tests/rust_tool.py",
        old="            start_new_session=True,\n",
        new="            start_new_session=False,\n",
        tests=(
            "tests/test_rust_tool_tree.py::"
            "test_fl3_b_a_finished_tree_sweeps_what_its_leader_left_in_its_group",
        ),
    ),
    Mutant(
        # FL2 시험의 대역을 서버의 로그 길에서 뺀다 — 줄이 붙잡히지 않아 순서를 강제하지 못한 채
        # 초록이 된다. 대역이 줄을 실제로 붙잡았다는 단언(held_reads)이 잡는다(P3 검증)
        name="fl2-double-out-of-the-log-path",
        path="tests/test_server_release_versions.py",
        old="    vsrv.app.log = late.log\n    vsrv.app.driver.log = late.log\n",
        new="    vsrv.app.log = late.append\n    vsrv.app.driver.log = late.append\n",
        tests=(
            "tests/test_server_release_versions.py::"
            "test_fl2_the_round_check_passes_when_the_log_line_lands_after_the_state",
        ),
    ),
    Mutant(
        # ps 가 실패해도 그 빈 결과를 「프로세스 없음」으로 읽는다 — survivors == [] 가 거짓으로
        # 통과한다(P3 검증)
        name="fl3-ps-failure-reads-as-no-process",
        path="tests/rust_tool.py",
        old="    if done.returncode != 0 or os.getpid() not in {row[0] for row in rows}:\n",
        new="    if False:\n",
        tests=(
            "tests/test_rust_tool_tree.py::"
            "test_fl3_c_a_failed_ps_is_an_error_not_an_empty_process_list",
        ),
    ),
    Mutant(
        # 거둔 자식의 pid 가 다시 쓰여 남의 그룹 우두머리가 됐어도 그 그룹을 우리 것으로 본다 —
        # 남의 프로세스에 SIGKILL 이 간다(P3 검증)
        name="fl3-reaped-tree-signals-a-reused-group",
        path="tests/rust_tool.py",
        old="    if reaped and root in pgid_of:\n        return {}\n",
        new="    pass\n",
        tests=(
            "tests/test_rust_tool_tree.py::test_fl3_d_a_reaped_child_s_reused_pid_gets_no_signal",
        ),
    ),
    Mutant(
        # 행위 스레드가 패닉해도 취소를 걸지 않는다 — SIGTERM 에만 끝나는 잡을 끝낼 쪽이 없어
        # run_job 이 돌아오지 않고 시험 바이너리가 멈춘다(rcm-ci 잡 4527 · 4566)
        name="rs-test-actor-panic-leaves-the-job-running",
        path="rust/rcmw/src/runner.rs",
        old="                self.0.cancel.store(true, Ordering::SeqCst);\n",
        new="                let _ = &self.0;\n",
        tests=("runner::tests::fl3_an_actor_that_fails_ends_the_job_instead_of_hanging_the_test",),
        runner="cargo",
    ),
    # ── M5w PR1 — knock 와이어 · mDNS knock 레코드 · 조회자 훅 · 검색(m5w §7 「변이」) ──
    Mutant(
        # ready proof 가 kind 를 덮지 않는다 — 관리자가 고른 kind 를 경로 위에서 바꿔도 기기가
        # 알아채지 못한다
        name="knock-ready-mac-skips-kind",
        path="src/remote_ci_monitor/core/knock.py",
        old=(
            "    return pair_mac(code_key, KNOCK_READY_LABEL, knock_id, nonce, window_id, kind,"
            " _opt_text(pool))\n"
        ),
        new=(
            "    return pair_mac(code_key, KNOCK_READY_LABEL, knock_id, nonce, window_id,"
            " _opt_text(pool))\n"
        ),
        tests=(
            "tests/test_knock_wire.py::test_lf85_fixed_vectors_for_the_knock_id_and_the_three_macs",
        ),
    ),
    Mutant(
        # knock id 가 기기 비밀의 앞 32자다 — 공개 TXT 가 비밀의 절반을 알린다(결정 420)
        name="knock-id-not-derived",
        path="src/remote_ci_monitor/core/knock.py",
        old=(
            "    return hashlib.sha256(enc(KNOCK_ID_LABEL, knock_secret))"
            ".hexdigest()[:KNOCK_ID_LENGTH]\n"
        ),
        new="    return knock_secret[:KNOCK_ID_LENGTH]\n",
        tests=(
            "tests/test_knock_wire.py::test_lf85_fixed_vectors_for_the_knock_id_and_the_three_macs",
        ),
    ),
    Mutant(
        # knock TXT 에 호스트 전체 이름이 실린다 — 키 여섯 밖의 값이 같은 망에 나간다
        name="knock-txt-extra-key",
        path="src/remote_ci_monitor/core/knock.py",
        old='        "role": role,\n    }\n',
        new='        "role": role,\n        "host": str(host_name),\n    }\n',
        tests=(
            "tests/test_knock_wire.py::test_lf43_knock_txt_has_exactly_the_six_keys_and_fits_a_packet",
        ),
    ),
    Mutant(
        # `_rcm._tcp` 서버 답도 knock 으로 읽는다 — 코디네이터가 대기 기기 목록에 섞인다
        name="knock-records-accept-rcm-service",
        path="src/remote_ci_monitor/core/mdns.py",
        old=(
            "        if r.rtype == TYPE_PTR and _norm(r.name) == KNOCK_SERVICE"
            " and isinstance(r.data, str):\n"
        ),
        new=(
            "        if r.rtype == TYPE_PTR and _norm(r.name) in (KNOCK_SERVICE, SERVICE)"
            " and isinstance(r.data, str):\n"
        ),
        tests=("tests/test_knock_wire.py::test_lf18_answers_of_other_services_are_never_knocks",),
    ),
    Mutant(
        # 서버 응답기가 knock 규칙으로 답한다 — `rcm discover` 에 서버가 안 보인다
        name="mdns-responder-answers-knock-service",
        path="src/remote_ci_monitor/mdns.py",
        old="        return should_answer(questions, self.instance, self.host)\n",
        new="        return should_answer_knock(questions, self.instance)\n",
        tests=(
            "tests/test_mdns_packets.py::"
            "test_lf55_server_answers_and_goodbye_are_the_base_golden_bytes",
        ),
    ),
    Mutant(
        # 조회자 훅이 서버 이름의 A · SRV · TXT 풀이에도 불린다 — 웹 주소를 연 브라우저가
        # 「조회자」 로 잡힌다(결정 394)
        name="viewer-hook-counts-any-question",
        path="src/remote_ci_monitor/mdns.py",
        old="        if self.on_query is not None and addr and asks_for_service(questions):\n",
        new=(
            "        if self.on_query is not None and addr"
            " and should_answer(questions, self.instance, self.host):\n"
        ),
        tests=(
            "tests/test_mdns_knock.py::"
            "test_lf84_on_query_fires_only_for_service_ptr_and_any_questions",
        ),
    ),
    Mutant(
        # 검색이 수집 상한을 무시한다 — 가짜 knock 홍수가 서버 메모리를 채운다(결정 419)
        name="knock-search-collect-uncapped",
        path="src/remote_ci_monitor/mdns.py",
        old="                elif len(found) < limit:\n",
        new="                elif True:\n",
        tests=(
            "tests/test_mdns_knock.py::"
            "test_lf101_search_keeps_128_distinct_ids_and_counts_the_372_it_dropped",
        ),
    ),
    Mutant(
        # 읽은 TXT 이름을 정리하지 않는다 — bidi · 제어 문자가 목록에 그대로 간다
        name="knock-name-not-cleaned",
        path="src/remote_ci_monitor/core/knock.py",
        old='        "name": clean_knock_name(kv.get("name", "")),\n',
        new='        "name": kv.get("name", ""),\n',
        tests=(
            "tests/test_knock_wire.py::"
            "test_lf31_hostile_names_are_cleaned_when_written_and_when_read",
        ),
    ),
    Mutant(
        # 루프백 송신이 나간 것을 같은 망 송신으로 친다 — Local Network 거부가 「0대」로 보인다
        # (결정 406, P3 1라운드 MED)
        name="knock-search-hides-a-refused-lan-send",
        path="src/remote_ci_monitor/mdns.py",
        old="    if error is None and lan_error is not None and not lan_ok:\n",
        new="    if error is None and lan_error is not None and not sent_any:\n",
        tests=(
            "tests/test_mdns_knock.py::"
            "test_search_reports_a_refused_same_network_send_even_when_loopback_went_out",
        ),
    ),
    Mutant(
        # knock 이름에서 보이지 않는 서식 문자 · 채움 문자를 지우지 않는다 — 「mac<U+00AD>mini」 가
        # 다른 기기 이름과 똑같아 보이고 채움 문자만인 이름이 빈칸처럼 보인다(P6 GAP E-f2, T15)
        name="knock-name-keeps-invisible",
        path="src/remote_ci_monitor/core/knock.py",
        old="    return _drop_invisible(clean_line(str(text)))[:KNOCK_NAME_MAX]\n",
        new="    return clean_line(str(text))[:KNOCK_NAME_MAX]\n",
        tests=(
            "tests/test_knock_wire.py::"
            "test_gap_e_f2_invisible_characters_leave_the_name_when_written_and_when_read",
            "tests/test_knock_wire.py::"
            "test_lf31_hostile_names_are_cleaned_when_written_and_when_read",
        ),
    ),
    # ── M5w PR3 — 서버 knock 창 · 근처 목록 · 조회자 · 속도 상한(m5w §7 「변이」) ──
    Mutant(
        # knock 신청이 코드 키를 다시 만든다 — 익명 신청마다 scrypt 가 돈다(T5)
        name="knock-poll-runs-scrypt",
        path="src/remote_ci_monitor/pairing.py",
        old="            code_key = win.code_key  # mutcheck: knock-poll-runs-scrypt\n",
        new='            code_key = cp.pair_code_key("A" * 10)\n',
        tests=(
            (
                "tests/test_knock_server.py::test_lf66_hundreds_of_anonymous_knocks_and_claims_run_no_scrypt"
            ),
        ),
    ),
    Mutant(
        # 교환이 knock 창도 집는다 — CLI 교환의 틀린 증명이 knock 창을 닫는다
        name="exchange-sees-knock-window",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "            if win is None or win.knock_id is not None:"
            "  # mutcheck: exchange-sees-knock-window\n"
        ),
        new="            if win is None:\n",
        tests=(
            ("tests/test_knock_server.py::test_lf65_a_cli_exchange_does_not_see_a_knock_window"),
        ),
    ),
    Mutant(
        # ready 를 파생 knock id 가 아니라 아무 열린 knock 창으로 준다
        name="knock-ready-any-window",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            '        bound = [w for w in self.windows if w.state == "open" and'
            " w.knock_id == knock_id]\n"
        ),
        new=('        bound = [w for w in self.windows if w.state == "open" and w.knock_id]\n'),
        tests=(
            (
                "tests/test_knock_server.py::test_lf86_a_stranger_who_copies_a_knock_id_gets_the_plain_waiting_bytes"
            ),
        ),
    ),
    Mutant(
        # mismatch 가 window_id 만 보고 창을 닫는다 — 남의 비밀로 창을 닫는 방해
        name="knock-mismatch-without-secret",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "                if win.knock_id != kid:  # mutcheck: knock-mismatch-without-secret\n"
        ),
        new="                if False:\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf87_another_secret_cannot_claim_or_close_the_window"
            ),
        ),
    ),
    Mutant(
        # claim 이 win.knock_id 를 비교하지 않는다 — 남의 창 · CLI 창의 실패 수가 오른다
        name="knock-claim-other-window",
        path="src/remote_ci_monitor/pairing.py",
        old=("                if win.knock_id != kid:  # mutcheck: knock-claim-other-window\n"),
        new="                if False:\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf88_a_right_secret_cannot_reach_another_knock_window_or_a_cli_window"
            ),
        ),
    ),
    Mutant(
        # claim 의 틀린 증명을 세지 않는다 — 온라인 추측에 한도가 없다
        name="knock-claim-wrong-proof-not-counted",
        path="src/remote_ci_monitor/pairing.py",
        old=("            win.failures += 1  # mutcheck: knock-claim-wrong-proof-not-counted\n"),
        new="            pass\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf10_a_replayed_claim_and_six_wrong_proofs_never_mint_a_second_token"
            ),
        ),
    ),
    Mutant(
        # knock 창 201 에 코드를 싣는다 — 관리자가 친 코드가 응답으로 되돌아간다
        name="knock-window-echoes-code",
        path="src/remote_ci_monitor/pairing.py",
        old=("        shown_code = cp.format_pair_code(code) if knock_id is None else None\n"),
        new="        shown_code = cp.format_pair_code(code)\n",
        tests=(
            ("tests/test_knock_server.py::test_lf4_the_code_is_nowhere_after_a_knock_window_opens"),
        ),
    ),
    Mutant(
        # 목록에 없는 knock id 도 창을 연다 — 사라진 기기에 창이 열린다
        name="knock-window-unknown-device-accepted",
        path="src/remote_ci_monitor/pairing.py",
        old=("            if not waiting:  # mutcheck: knock-window-unknown-device-accepted\n"),
        new="            if False:\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf68_a_knock_id_not_in_the_nearby_list_is_device_gone"
            ),
        ),
    ),
    Mutant(
        # 로그 줄에 기기 비밀을 싣는다
        name="knock-secret-logged",
        path="src/remote_ci_monitor/pairing.py",
        old='            + f" — knock {short}"  # mutcheck: knock-secret-logged\n',
        new="            + f\" — knock {body['knock_secret']}\"\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf102_the_device_secret_is_in_no_answer_list_or_log"
            ),
        ),
    ),
    Mutant(
        # KnockRateLimiter 가 언제나 받는다
        name="knock-rate-unlimited",
        path="src/remote_ci_monitor/nearby.py",
        old=("            if over_addr or over_total:  # mutcheck: knock-rate-unlimited\n"),
        new="            if False:\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf96_one_address_gets_40_answers_then_429_with_retry_after"
            ),
        ),
    ),
    Mutant(
        # 전체 상한을 보지 않는다 — 여러 주소의 홍수에 끝이 없다
        name="knock-rate-total-unlimited",
        path="src/remote_ci_monitor/nearby.py",
        old=(
            "            over_total = self._accepted >= self.total"
            "  # mutcheck: knock-rate-total-unlimited\n"
        ),
        new="            over_total = False\n",
        tests=(("tests/test_knock_server.py::test_lf97_fifty_addresses_share_the_total_of_400"),),
    ),
    Mutant(
        # claim 이 신청과 다른 칸을 센다 — 한 주소가 상한의 두 배를 보낸다
        name="knock-rate-claim-separate-bucket",
        path="src/remote_ci_monitor/nearby.py",
        old=("            slot_key = addr  # mutcheck: knock-rate-claim-separate-bucket\n"),
        new="            slot_key = (addr, route)\n",
        tests=(
            ("tests/test_knock_server.py::test_lf115_knock_and_claim_count_in_the_same_bucket"),
        ),
    ),
    Mutant(
        # 창이 바뀌어도 표를 비우지 않는다 — 첫 창의 상한이 영원히 남는다
        name="knock-rate-window-never-resets",
        path="src/remote_ci_monitor/nearby.py",
        old=("        if window != self._window:  # mutcheck: knock-rate-window-never-resets\n"),
        new="        if self._window is None:\n",
        tests=("tests/test_knock_server.py::test_lf116_a_new_window_empties_the_table",),
    ),
    Mutant(
        # 429 로 거절한 요청도 칸에 센다 — 한 주소의 홍수가 전체 칸을 채운다
        name="knock-rate-counts-refused",
        path="src/remote_ci_monitor/nearby.py",
        old=("                self._pending += 1  # mutcheck: knock-rate-counts-refused\n"),
        new="                self._pending += 1\n                self._accepted += 1\n",
        tests=(("tests/test_knock_server.py::test_lf117_refused_requests_do_not_fill_the_total"),),
    ),
    Mutant(
        # 목록 상한을 없앤다 — 가짜 knock 홍수가 메모리를 채운다
        name="nearby-list-uncapped",
        path="src/remote_ci_monitor/nearby.py",
        old=("        if len(self._rows) >= self.max_rows:  # mutcheck: nearby-list-uncapped\n"),
        new="        if False:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf14_a_flood_of_500_answers_keeps_32_rows_and_counts_468"
            ),
        ),
    ),
    Mutant(
        # 주소당 행 상한을 없앤다 — 한 주소가 목록을 다 차지한다
        name="nearby-rows-per-addr-uncapped",
        path="src/remote_ci_monitor/nearby.py",
        old=(
            "            if len(same) >= self.rows_per_addr:"
            "  # mutcheck: nearby-rows-per-addr-uncapped\n"
        ),
        new="            if False:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf98_one_address_holds_four_rows_and_the_rest_wait"
            ),
        ),
    ),
    Mutant(
        # 밀어낼 때 확인된 행을 먼저 고른다 — mDNS 가짜 행이 진짜 신청을 가린다
        name="nearby-evicts-verified-first",
        path="src/remote_ci_monitor/nearby.py",
        old="        unconfirmed = [r for r in free if not r.confirmed]\n",
        new="        unconfirmed = [r for r in free if r.confirmed]\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf99_a_direct_knock_pushes_out_an_mdns_only_row_when_the_list_is_full"
            ),
        ),
    ),
    Mutant(
        # 창이 열린 행도 밀어낸다 — 관리자가 연결하던 줄이 홍수에 사라진다
        name="nearby-evicts-open-window-row",
        path="src/remote_ci_monitor/nearby.py",
        old="        free = [r for r in candidates if r.id not in pinned]\n",
        new="        free = list(candidates)\n",
        tests=(
            ("tests/test_nearby_server.py::test_lf100_a_row_with_an_open_window_survives_a_flood"),
        ),
    ),
    Mutant(
        # mDNS 답이 확인된 행의 칸을 바꾼다(결정 422)
        name="nearby-mdns-overwrites-verified",
        path="src/remote_ci_monitor/nearby.py",
        old=(
            "        if row is not None and row.confirmed:"
            "  # mutcheck: nearby-mdns-overwrites-verified\n"
        ),
        new="        if False:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf89_mdns_never_rewrites_or_removes_a_directly_confirmed_row"
            ),
        ),
    ),
    Mutant(
        # 검색 실패를 ok: true · found: 0 으로 그린다(fail-open)
        name="nearby-search-error-as-empty",
        path="src/remote_ci_monitor/nearby.py",
        old="        ok = error is None  # mutcheck: nearby-search-error-as-empty\n",
        new="        ok = True\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf12_a_refused_search_is_a_failure_never_zero_machines"
            ),
        ),
    ),
    Mutant(
        # POST 마다 새 검색을 띄운다 — 클릭 스무 번이 질의 스무 묶음
        name="nearby-search-not-shared",
        path="src/remote_ci_monitor/nearby.py",
        old=(
            '            if self._doc is not None and self._doc["running"]:'
            "  # mutcheck: nearby-search-not-shared\n"
        ),
        new="            if False:\n",
        tests=(
            ("tests/test_nearby_server.py::test_lf50_twenty_searches_at_once_run_one_query_batch"),
        ),
    ),
    Mutant(
        # 120초가 지나도 행을 지우지 않는다
        name="nearby-stale-never-dropped",
        path="src/remote_ci_monitor/nearby.py",
        old="        for kid in gone:  # mutcheck: nearby-stale-never-dropped\n",
        new="        for kid in []:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf17_a_silent_machine_goes_stale_after_10_s_and_away_after_120_s"
            ),
        ),
    ),
    Mutant(
        # 조회자 상한을 없앤다 — 주소를 속인 폭주가 메모리를 채운다
        name="viewer-log-uncapped",
        path="src/remote_ci_monitor/nearby.py",
        old=("            if len(self._rows) >= self.max_rows:  # mutcheck: viewer-log-uncapped\n"),
        new="            if False:\n",
        tests=("tests/test_nearby_server.py::test_lf47_ten_thousand_viewers_keep_32_rows",),
    ),
    Mutant(
        # 자기 주소 · 루프백을 빼지 않는다
        name="viewer-self-not-excluded",
        path="src/remote_ci_monitor/nearby.py",
        old=(
            "        if parsed.is_loopback or self._own(ip, mono):"
            "  # mutcheck: viewer-self-not-excluded\n"
        ),
        new="        if False:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf71_the_server_itself_and_loopback_are_not_viewers"
            ),
        ),
    ),
    Mutant(
        # 2초 접기를 없앤다 — 한 번의 discover 가 여러 번으로 센다
        name="viewer-no-fold",
        path="src/remote_ci_monitor/nearby.py",
        old="                if not folded:  # mutcheck: viewer-no-fold\n",
        new="                if True:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf70_a_repeat_within_2_s_folds_and_after_2_s_counts"
            ),
        ),
    ),
    Mutant(
        # 응답기가 없어도 recorded: true — 광고가 꺼졌는데 0명으로 보인다
        name="viewer-off-reported-as-recorded",
        path="src/remote_ci_monitor/pairing.py",
        old="        recorded = responder is not None and responder.error is None\n",
        new="        recorded = True\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf59_with_advertising_off_viewers_are_not_recorded"
            ),
        ),
    ),
    Mutant(
        # 근처 라우트의 require_admin 을 뺀다 — 목록 · 조회자가 익명에게 보인다
        name="nearby-route-without-admin",
        path="src/remote_ci_monitor/server.py",
        old=(
            "              "
            "  # mutcheck: nearby-route-without-admin\n"
            "                self.app.require_admin(self._token())\n"
        ),
        new="                pass\n",
        tests=(
            ("tests/test_nearby_server.py::test_lf48_the_nearby_routes_need_an_admin_bearer_token"),
        ),
    ),
    Mutant(
        # 주소 상한에서 밀어내지 않고 언제나 거절한다(2판 동작, 결정 425)
        name="nearby-addr-cap-never-evicts",
        path="src/remote_ci_monitor/nearby.py",
        old=("                if victim is None:  # mutcheck: nearby-addr-cap-never-evicts\n"),
        new="                if True:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf111_a_direct_knock_pushes_out_the_oldest_mdns_row_of_its_address"
            ),
        ),
    ),
    Mutant(
        # 목록 상한에서 mDNS 답이 확인된 행을 밀어낸다(도착 종류를 가르지 않는 3판 첫 판 동작)
        name="nearby-list-cap-mdns-evicts-confirmed",
        path="src/remote_ci_monitor/nearby.py",
        old=(
            "        if not direct:"
            "  # mutcheck: nearby-list-cap-mdns-evicts-confirmed\n"
            "            return None\n"
        ),
        new=(
            "        if not direct:\n"
            "            return min(free, key=lambda r: r.last_seen) if free else"
            " None\n"
        ),
        tests=(
            (
                "tests/test_nearby_server.py::test_lf122_a_list_full_of_live_confirmed_rows_takes_no_newcomer_until_one_goes_quiet"
            ),
        ),
    ),
    Mutant(
        # 직접 신청이 처음 값과 달라도 changed_since_first 를 켜지 않는다(결정 427)
        name="nearby-changed-not-flagged",
        path="src/remote_ci_monitor/nearby.py",
        old=("                    if first != new:  # mutcheck: nearby-changed-not-flagged\n"),
        new="                    if False:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf120_a_secret_holder_rewrites_the_row_but_the_change_flag_stays"
            ),
        ),
    ),
    Mutant(
        # 429 가 본문을 버리지 않는다 — 선언된 본문을 1 MiB 까지 먹는다(결정 421)
        name="knock-429-drains-body",
        path="src/remote_ci_monitor/server.py",
        old="        if self.abandoned:  # mutcheck: knock-429-drains-body\n",
        new="        if False:\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf96_b_a_refused_knock_reads_no_byte_of_a_large_declared_body"
            ),
        ),
    ),
    Mutant(
        # 응답기 소켓이 실패해도 recorded: true — 질의를 못 듣는데 0명으로 보인다(§4.4)
        name="viewer-socket-error-reported-as-recorded",
        path="src/remote_ci_monitor/pairing.py",
        old="        recorded = responder is not None and responder.error is None\n",
        new="        recorded = responder is not None\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf59_b_a_responder_whose_socket_failed_is_not_recorded"
            ),
        ),
    ),
    Mutant(
        # 이미 있는 행에 붙는 주소는 주소 상한을 보지 않는다 — 한 주소를 가진 행이 다섯이 된다
        name="nearby-addr-cap-skips-known-rows",
        path="src/remote_ci_monitor/nearby.py",
        old=(
            "        if holders >= self.rows_per_addr:"
            "  # mutcheck: nearby-addr-cap-skips-known-rows\n"
        ),
        new="        if False:\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf98_b_an_address_already_in_four_rows_is_not_added_to_a_fifth"
            ),
        ),
    ),
    Mutant(
        # 한 기기에 kind 가 다른 둘째 창이 열린다 — 기기는 먼저 연 창, 목록은 나중 창을 본다
        name="knock-window-second-kind-for-one-machine",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "            if bound is not None:"
            "  # mutcheck: knock-window-second-kind-for-one-machine\n"
        ),
        new="            if False:\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf36_b_one_machine_has_one_open_window_whatever_the_kind"
            ),
        ),
    ),
    Mutant(
        # 열린 창에 묶인 행도 120초 낡음으로 지운다 — 창은 열린 채 목록에서 사라진다
        name="nearby-prunes-open-window-row",
        path="src/remote_ci_monitor/nearby.py",
        old="            and k not in pinned  # mutcheck: nearby-prunes-open-window-row\n",
        new="            and True\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf100_b_a_row_with_an_open_window_outlives_120_quiet_seconds"
            ),
        ),
    ),
    Mutant(
        # 근처 목록 · 조회자의 나이를 벽시계로 잰다 — 시계가 뒤로 가면 행이 낡지 않는다
        name="nearby-ages-on-wall-clock",
        path="src/remote_ci_monitor/pairing.py",
        old="        return self.mono_fn()  # mutcheck: nearby-ages-on-wall-clock\n",
        new="        return self.now_fn().timestamp()\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf17_b_row_ages_follow_the_monotonic_clock_when_the_wall_clock_jumps"
            ),
            (
                "tests/test_nearby_server.py::test_lf70_b_folding_follows_the_monotonic_clock_when_the_wall_clock_jumps"
            ),
        ),
    ),
    Mutant(
        # claim 이 창 잠금을 잡지 않는다 — 같은 비밀의 claim 둘 · 취소된 창이 토큰을 낸다
        name="knock-claim-without-lock",
        path="src/remote_ci_monitor/pairing.py",
        old="        with windows.lock:  # mutcheck: knock-claim-without-lock\n",
        new="        if True:\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf10_b_two_claims_with_one_secret_at_once_mint_one_token"
            ),
            (
                "tests/test_knock_server.py::test_lf10_c_a_claim_and_a_cancel_at_once_end_in_one_of_two_orders"
            ),
            (
                "tests/test_knock_server.py::test_lf63_b_a_claim_and_a_mismatch_report_at_once_end_in_one_of_two_orders"
            ),
        ),
    ),
    Mutant(
        # 검색 스레드를 못 띄워도 상태가 「도는 중」으로 남는다 — 다음 검색도 시작하지 않는다
        name="nearby-search-start-failure-left-running",
        path="src/remote_ci_monitor/nearby.py",
        old="                self._finish(None, type(e).__name__)\n",
        new="                pass\n",
        tests=(
            (
                "tests/test_nearby_server.py::test_lf12_c_a_search_whose_thread_fails_to_start_or_raises_is_a_failure"
            ),
        ),
    ),
    Mutant(
        # replace knock 창의 claim 이 토큰을 바꾸지 않고 새로 쓴다 — 같은 이름이라 409
        name="knock-claim-replace-ignored",
        path="src/remote_ci_monitor/pairing.py",
        old="                now=now,\n                replace=win.replace,\n",
        new="                now=now,\n                replace=False,\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf6_b_a_replace_knock_window_swaps_the_token_of_that_name"
            ),
        ),
    ),
    Mutant(
        # claim 전 이름 읽기의 저장소 실패를 받지 않는다 — 500 이 나가고 창은 열린 채
        name="knock-claim-name-read-unguarded",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "        except (StoreError, sqlite3.Error) as e:"
            "  # mutcheck: knock-claim-name-read-unguarded\n"
        ),
        new="        except ZeroDivisionError as e:\n",
        tests=(
            (
                "tests/test_knock_server.py::test_lf93_b_a_store_failure_reading_the_name_is_pair_failed_too"
            ),
        ),
    ),
    # ── M5w PR4 — 근처 기기 탭(docs/m5w-workplan.md §7 「변이」 PR4 행, `web/app.js`) ──
    Mutant(
        # nav 가 admin 을 안 본다 — 저장소 · 보관함 없는 서버에서 admin 에게도 「근처 기기」 가
        # 없다(LF51)
        name="nearby-nav-admin-ignored",
        path="src/remote_ci_monitor/web/app.js",
        old="    var nearby = ctx.admin === true;   // mutcheck: nearby-nav-admin-ignored\n",
        new="    var nearby = false;\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # 평문 경고 판정이 언제나 거짓 — LAN 주소로 연 페이지에서 코드와 admin 토큰이 평문으로
        # 지나는데 대화상자가 말하지 않는다(LF38)
        name="nearby-plain-warning-off",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    try { u = new URL(String(href)); } catch (e) { return true; }"
            "   // mutcheck: nearby-plain-warning-off\n"
        ),
        new="    return false;\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # 검색 실패를 「0대」로 그린다 — Local Network 거부가 「기기가 없다」로 보인다
        # (LF13, fail-open)
        name="nearby-failed-drawn-as-empty",
        path="src/remote_ci_monitor/web/app.js",
        old="    if (s.ok === false) {   // mutcheck: nearby-failed-drawn-as-empty\n",
        new=(
            "    if (s.ok === false) {\n"
            '      return { state: "done", text: T(lang, "nearby.search.found", { n: 0 }),'
            " hint: null, at: at };\n"
        ),
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # 광고가 꺼진 서버의 조회자 절을 「찾은 컴퓨터 없음」(0명)으로 그린다(LF77)
        name="nearby-viewers-off-as-zero",
        path="src/remote_ci_monitor/web/app.js",
        old="    if (viewers.recorded !== true) {   // mutcheck: nearby-viewers-off-as-zero\n",
        new='    if (viewers.recorded === "never") {\n',
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # null 칸을 `—` 로 바꾸지 않는다 — 줄에 「null」 이 그려진다(LF41)
        name="nearby-null-cell-not-dash",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    return v == null || v === "" ? DASH : String(v);'
            "   // mutcheck: nearby-null-cell-not-dash\n"
        ),
        new="    return String(v);\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # 광고가 꺼져도 「최대 30초」 문장을 보인다 — 기기는 스스로 못 찾는데 기다리라고 한다(LF106)
        name="nearby-via-hint-ignores-advertise",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "        hint = advertiseOn === false"
            "   // mutcheck: nearby-via-hint-ignores-advertise\n"
        ),
        new="        hint = false\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # `changed_since_first` 가 있어도 줄의 표지와 대화상자 경고를 그리지 않는다(LF121, 결정 427)
        name="nearby-changed-not-shown",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    if (!Array.isArray(list) || !list.length) return null;"
            "   // mutcheck: nearby-changed-not-shown\n"
        ),
        new="    return null;\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    # ── M5w PR4 2라운드 — P3 1라운드 MED(LF5 · 사라진 창 · 실패한 검색) ──
    Mutant(
        # 보낼 때 코드 칸을 비우지 않는다 — 409 · 503 으로 대화상자가 열린 채면 코드가 칸에 남고,
        # 보내는 동안에도 칸에 있다(LF5). 닫힘 처리기가 성공 길을 가려 1라운드 시험은 초록이었다
        name="nearby-code-kept-while-sending",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    codeInput.value = "";'
            "   // 보내자마자 비운다 — 코드는 아래 요청 본문에만 있다(LF5)\n"
        ),
        new="    void codeInput;\n",
        tests=(
            "tests/test_web_browser_nearby.py::"
            "test_lf5_the_code_field_is_empty_while_sending_and_stays_empty_after_a_refused_send",
            "tests/test_web_browser_nearby.py::"
            "test_lf35_lf5_connect_goes_once_and_the_code_is_nowhere_on_the_page",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # `GET /pair` 에 그 창이 없어도 지난 값(열림)을 그대로 둔다 — 서버가 다시 시작해 창이
        # 없어졌는데 「기다리는 중」 과 취소 단추가 남고 폴링이 멈추지 않는다
        name="nearby-window-gone-kept-waiting",
        path="src/remote_ci_monitor/web/app.js",
        old='      base.state = "gone";   // mutcheck: nearby-window-gone-kept-waiting\n',
        new="      return p;\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # 페이지 시계로 만료가 지나도 열림으로 그린다 — 끝난 창을 계속 기다린다
        name="nearby-window-expired-still-waiting",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    if (live && exp != null && isNum(nowMs) && exp <= nowMs) {"
            "   // mutcheck: nearby-window-expired-still-waiting\n"
        ),
        new="    if (false) {\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # 실패한 검색 + 빈 목록에 「기기 없음」 문장과 「망을 확인」 힌트를 같이 그린다(LF13)
        name="nearby-failed-search-says-empty",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    if (searchFailed === true || (s && s.ok === false)) return null;"
            "   // mutcheck: nearby-failed-search-says-empty\n"
        ),
        new="    if (false) return null;\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    # ── M5w PR4 3라운드 — P5 엣지 감사 MED(토큰 거절 · 창 읽기 순서) ──
    Mutant(
        # 근처 기기 호출의 401 · 403 을 토큰 거절로 보지 않는다 — 거절된 토큰으로 목록 5초 · 창 2초
        # 읽기가 멈추지 않고, 화면은 토큰 문제라고 말하지 않는다(P5 GAP 1)
        name="nearby-token-loss-ignored",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    return !!res && (res.status === 401 || res.status === 403);"
            "   // mutcheck: nearby-token-loss-ignored\n"
        ),
        new="    return false;\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # 끝난 창(쓰임 · 닫힘 · 사라짐)을 늦게 온 옛 「열림」 답이 되돌린다 — 연결된 기기를 다시
        # 「기다리는 중」 으로 그린다(P5 GAP 2)
        name="nearby-window-finished-reopened",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    if (nearbyWindowDone(p)) return p;"
            "   // mutcheck: nearby-window-finished-reopened\n"
        ),
        new="    if (false) return p;\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    # ── M5w PR4 4라운드 — P6 확인 지적(결과를 모르는 연결) ──
    Mutant(
        # 답이 없거나 이유 없는 5xx 로 끝난 연결을 바로 실패로 단정한다 — 서버에 열린 창이 있어도
        # 따라가지 않고 「연결하지 못했습니다」 라고 그린다(P6 지적 1)
        name="nearby-open-unsure-called-failed",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    return !res.ok && (res.status === 0 || (res.status >= 500 && !coded));"
            "   // mutcheck: nearby-open-unsure-called-failed\n"
        ),
        new="    return false;\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    Mutant(
        # 결과를 모르는 연결 뒤 같은 기기 · kind 의 옛 창(몇 분 전에 받아 간 창)도 이번 보내기의
        # 창으로 친다 — 열리지 않은 창을 「답이 늦었다」 로 따라간다(라운드 4 확인 MED)
        name="nearby-open-found-takes-old-window",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "      else if (at >= sinceMs - NEARBY_OPEN_SLACK_MS) fresh.push({ row: x, at: at });"
            "   // mutcheck: nearby-open-found-takes-old-window\n"
        ),
        new="      else fresh.push({ row: x, at: at });\n",
        tests=("tests/web/nearby.test.js",),
        runner="node",
    ),
    # ── M5z PR3 — 연결된 기기 절과 삭제 다이얼로그(m5z §4.8 · §7 「변이」) ──
    # DV74: 무엇이 취소될지 못 읽었는데 확인이 켜진다.
    Mutant(
        name="web-device-dialog-blind-confirm",
        path="src/remote_ci_monitor/web/app.js",
        old='    return phase === "ask" || phase === "notyet" || phase === "refused";'
        "   // mutcheck: web-device-dialog-blind-confirm\n",
        new='    return phase === "ask" || phase === "notyet" || phase === "refused"'
        ' || phase === "unread";   // mutcheck: web-device-dialog-blind-confirm\n',
        tests=(
            "tests/test_web_browser_devices.py::test_dv74_when_the_list_cannot_be_read_on_open_the_confirm_stays_off",
        ),
        needs_chrome=True,
    ),
    # DV75: 보내는 중인지 보지 않아 두 번째 확인도 나간다.
    Mutant(
        name="web-device-remove-twice",
        path="src/remote_ci_monitor/web/app.js",
        old="    if (!d || !deviceCanConfirm(d.phase)) return;"
        "   // mutcheck: web-device-remove-twice\n",
        new="    if (!d || !d.row) return;   // mutcheck: web-device-remove-twice\n",
        tests=("tests/test_web_browser_devices.py::test_dv75_two_fast_confirms_send_one_removal",),
        needs_chrome=True,
    ),
    # DV69: 못 읽은 목록을 「연결된 기기가 없습니다」로 그린다.
    Mutant(
        name="web-devices-failure-as-empty",
        path="src/remote_ci_monitor/web/app.js",
        old="        state.nearby.devices = doc; state.nearby.devicesError = doc ? null : res;"
        "   // mutcheck: web-devices-failure-as-empty\n",
        new="        state.nearby.devices = doc || { devices: [] };"
        " state.nearby.devicesError = null;"
        "   // mutcheck: web-devices-failure-as-empty\n",
        tests=(
            "tests/test_web_browser_devices.py::test_dv69_an_unread_list_is_one_failure_line_without_rows_or_an_empty_list",
        ),
        needs_chrome=True,
    ),
    # DV109: 취소가 닿지 않는 작업을 기다리는데도 취소 확인을 기다린다고 한다.
    Mutant(
        name="web-device-removing-wrong-reason",
        path="src/remote_ci_monitor/web/app.js",
        old="    if (isNum(d.closes_in_seconds)) {"
        "   // mutcheck: web-device-removing-wrong-reason\n",
        new="    if (false) {   // mutcheck: web-device-removing-wrong-reason\n",
        tests=(
            "tests/test_web_browser_devices.py::test_dv109_a_removing_row_that_waits_for_the_grace_says_that_and_the_time_left",
        ),
    ),
    # DV121: 관리자가 본 줄이 아니라 그 뒤에 읽은 줄의 값을 보낸다 — 새로 연결한 기기가 지워진다.
    Mutant(
        name="web-device-confirm-latest-row",
        path="src/remote_ci_monitor/web/app.js",
        old="    d.sent = deviceRemoveBody(d.row);   // mutcheck: web-device-confirm-latest-row\n",
        new="    d.sent = deviceRemoveBody((state.nearby.devices"
        " && deviceIn(state.nearby.devices, d.name)) || d.row);"
        "   // mutcheck: web-device-confirm-latest-row\n",
        tests=(
            "tests/test_web_browser_devices.py::test_dv121_the_confirm_sends_the_row_it_drew_and_not_the_one_read_later",
        ),
        needs_chrome=True,
    ),
    # DV123: 답도 목록도 잃었는데 지워졌다고 한다.
    Mutant(
        name="web-device-lost-answer-says-removed",
        path="src/remote_ci_monitor/web/app.js",
        old='    if (!doc) return "unknown";   // mutcheck: web-device-lost-answer-says-removed\n',
        new='    if (!doc) return "removed";   // mutcheck: web-device-lost-answer-says-removed\n',
        tests=(
            "tests/test_web_browser_devices.py::test_dv123_when_the_answer_and_the_list_are_both_lost_the_page_says_it_does_not_know",
        ),
        needs_chrome=True,
    ),
    # DV122: 서버가 지우기 시작하지 않았는데 「삭제 중」이라고 하고 확인을 끈다.
    Mutant(
        name="web-device-lost-answer-says-removing",
        path="src/remote_ci_monitor/web/app.js",
        old='    return deviceRemoving(d) ? "removing" : "notyet";'
        "   // mutcheck: web-device-lost-answer-says-removing\n",
        new='    return "removing";   // mutcheck: web-device-lost-answer-says-removing\n',
        tests=(
            "tests/test_web_browser_devices.py::test_dv122_a_lost_answer_with_the_same_row_says_not_removed_yet_and_can_be_pressed_again",
        ),
        needs_chrome=True,
    ),
    # 목록은 읽었는데 그 기기의 줄에 키가 모자라다. 그것을 목록을 읽지 못했다고 한다.
    Mutant(
        name="web-device-partial-row-called-unread",
        path="src/remote_ci_monitor/web/app.js",
        old='    if (!deviceUsable(row)) { d.phase = "partial"; d.res = res; return; }'
        "   // mutcheck: web-device-partial-row-called-unread\n",
        new='    if (!deviceUsable(row)) { d.phase = "unread"; d.res = res; return; }'
        "   // mutcheck: web-device-partial-row-called-unread\n",
        tests=(
            "tests/test_web_browser_devices.py::test_a_row_that_lacks_a_key_is_not_called_an_unread_list",
        ),
        needs_chrome=True,
    ),
    # 닫은 뒤의 토스트가 다시 연결돼 거절된 것을 「바뀐 것이 있어 삭제하지 않았습니다」로 끝낸다.
    # 앞 연결의 작업은 이미 취소됐을 수 있다.
    Mutant(
        name="web-device-reconnected-toast-says-nothing-changed",
        path="src/remote_ci_monitor/web/app.js",
        old="      say(false, !!row && reconnected(d.sent, row));"
        "   // mutcheck: web-device-reconnected-toast-says-nothing-changed\n",
        new="      say(false, false);"
        "   // mutcheck: web-device-reconnected-toast-says-nothing-changed\n",
        tests=(
            "tests/test_web_browser_devices.py::test_closing_while_the_removal_is_sent_says_the_result_in_words_for_a_closed_dialog",
        ),
        needs_chrome=True,
    ),
    # 열린 다이얼로그가 같은 409 를 받고 앞 연결의 작업을 말하지 않는다.
    Mutant(
        name="web-device-409-hides-cancelled-jobs",
        path="src/remote_ci_monitor/web/app.js",
        old='    return d.conflict ? "reconnected" : "repaired";'
        "   // mutcheck: web-device-409-hides-cancelled-jobs\n",
        new='    return "repaired";   // mutcheck: web-device-409-hides-cancelled-jobs\n',
        tests=(
            "tests/test_web_browser_devices.py::test_a_409_for_a_machine_connected_again_says_the_earlier_jobs_may_be_cancelled",
        ),
        needs_chrome=True,
    ),
    # 기기가 목록에서 빠져도 「삭제 중입니다」 토스트가 그대로 떠 있다.
    Mutant(
        name="web-device-stale-removing-toast",
        path="src/remote_ci_monitor/web/app.js",
        old="    if (!was || deviceIn(doc, was.name)) return;"
        "   // mutcheck: web-device-stale-removing-toast\n",
        new="    if (true) return;   // mutcheck: web-device-stale-removing-toast\n",
        tests=(
            "tests/test_web_browser_devices.py::test_the_removing_toast_follows_the_machine_out_of_the_list",
        ),
        needs_chrome=True,
    ),
    # 「삭제 중」 토스트 자리에 다른 화면의 토스트가 떠 있어도 덮어쓴다.
    Mutant(
        name="web-device-removed-toast-over-another",
        path="src/remote_ci_monitor/web/app.js",
        old="    if (!t.hidden && t.textContent === was.text) deviceToast(",
        new="    if (!t.hidden) deviceToast(",
        tests=(
            "tests/test_web_browser_devices.py::test_the_removing_toast_follows_the_machine_out_of_the_list",
        ),
        needs_chrome=True,
    ),
    # ── M5w PR2 — 기기 쪽 `rcm setup --knock`(m5w §7 「변이」 의 PR2 행) ──
    Mutant(
        # ready 증명을 보지 않고 claim 한다 — 위장 `_rcm._tcp` 서버가 기기의 코드 증명을 모은다
        # (T16, 결정 397)
        name="knock-claim-before-ready-proof",
        path="src/remote_ci_monitor/knock_client.py",
        old="        if ok:  # mutcheck: knock-claim-before-ready-proof\n",
        new="        if True:  # mutcheck: knock-claim-before-ready-proof\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_lf62_a_wrong_ready_proof_gets_one_mismatch_report_and_no_claim_proof",
        ),
    ),
    Mutant(
        # 응답 MAC 을 보지 않고 저장한다 — 코드를 모르는 서버의 토큰 · 서버 주소가 설정에 들어간다
        name="knock-saves-without-response-mac",
        path="src/remote_ci_monitor/knock_client.py",
        old="            if not ok:  # mutcheck: knock-saves-without-response-mac\n",
        new="            if False:  # mutcheck: knock-saves-without-response-mac\n",
        tests=(
            "tests/test_setup_knock.py::test_lf80_a_wrong_response_mac_saves_nothing_and_exits_1",
        ),
    ),
    Mutant(
        # 관리자가 고른 kind 가 달라도 다시 계획하지 않는다 — client 토큰이 worker.toml 로 간다
        # (결정 399)
        name="knock-replan-skipped",
        path="src/remote_ci_monitor/setup.py",
        old="            if ready.kind != plan.pair.kind:  # mutcheck: knock-replan-skipped\n",
        new="            if False:  # mutcheck: knock-replan-skipped\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_lf64_a_worker_knock_the_coordinator_opens_as_client_writes_client_toml_only",
            "tests/test_setup_knock.py::"
            "test_lf64_a_client_knock_the_coordinator_opens_as_worker_writes_worker_toml_only",
        ),
    ),
    Mutant(
        # 멈출 때 goodbye 를 보내지 않는다 — 떠난 기기가 서버 목록에 TTL 동안 남는다
        name="knock-no-goodbye",
        path="src/remote_ci_monitor/knock_client.py",
        old="        responder.stop()  # mutcheck: knock-no-goodbye\n",
        new="        pass  # mutcheck: knock-no-goodbye\n",
        tests=("tests/test_setup_knock.py::test_lf44_success_and_ctrl_c_both_send_the_goodbye",),
    ),
    Mutant(
        # 60분 상한이 없다 — 아무도 연결하지 않는 기기가 끝없이 신청한다
        name="knock-never-gives-up",
        path="src/remote_ci_monitor/knock_client.py",
        old="            if now >= self.give_up_at:  # mutcheck: knock-never-gives-up\n",
        new="            if False:  # mutcheck: knock-never-gives-up\n",
        tests=("tests/test_setup_knock.py::test_lf69_nobody_connects_within_60_minutes_is_exit_1",),
    ),
    Mutant(
        # 3xx 를 따라간다 — 서버가 기기 비밀이 든 본문을 다른 호스트로 보내게 할 수 있다(m5tc 309)
        name="knock-follows-redirect",
        path="src/remote_ci_monitor/knock_client.py",
        old="        opener = rc._hello_opener(end, clock)  # mutcheck: knock-follows-redirect\n",
        new="        opener = urllib.request.build_opener()  # mutcheck: knock-follows-redirect\n",
        tests=(
            "tests/test_knock_client.py::test_lf73_post_json_does_not_follow_a_redirect",
            "tests/test_setup_knock.py::test_lf73_a_redirect_on_knock_or_claim_is_never_followed",
        ),
    ),
    Mutant(
        # 알림 송신이 Local Network 거부로 막혀도 기다린다 — 아무도 못 듣는데 「알리는 중」
        name="knock-local-network-ignored",
        path="src/remote_ci_monitor/knock_client.py",
        old="    if code in BLOCKED_CODES:  # mutcheck: knock-local-network-ignored\n",
        new="    if False:  # mutcheck: knock-local-network-ignored\n",
        tests=(
            "tests/test_setup_knock.py::test_lf33_a_refused_announce_exits_1_before_the_waiting_line",
        ),
    ),
    Mutant(
        # 「waiting」 줄에 기기 비밀을 붙인다 — 화면 · 로그를 본 쪽이 그 기기인 척 신청한다
        # (결정 420)
        name="knock-secret-printed",
        path="src/remote_ci_monitor/knock_client.py",
        old=(
            '    return f"waiting for a coordinator to connect this machine (Ctrl-C to stop)'
            ' — {where}"\n'
        ),
        new=(
            '    return f"waiting for a coordinator to connect this machine (Ctrl-C to stop)'
            ' — {where} {device.secret}"\n'
        ),
        tests=(
            "tests/test_setup_knock.py::test_lf103_the_device_secret_is_in_no_output_file_or_packet",
        ),
    ),
    Mutant(
        # WSL 경고를 내지 않는다 — 멀티캐스트가 안 넘는 WSL2 에서 「알리는 중」 만 보인다(결정 424)
        name="knock-wsl-hint-missing",
        path="src/remote_ci_monitor/knock_client.py",
        old="    if server is None and in_wsl:  # mutcheck: knock-wsl-hint-missing\n",
        new="    if False:  # mutcheck: knock-wsl-hint-missing\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_lf104_under_wsl_the_lan_mode_warns_once_before_the_waiting_line",
        ),
    ),
    Mutant(
        # 찾은 코디네이터 0 줄을 내지 않는다 — 아무도 듣지 않는 기다림이 화면에 남는다(결정 424)
        name="knock-none-found-silent",
        path="src/remote_ci_monitor/knock_client.py",
        old="            if self.found_count != 0 or due:  # mutcheck: knock-none-found-silent\n",
        new="            if False:  # mutcheck: knock-none-found-silent\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_lf105_found_zero_coordinators_at_once_then_every_120_seconds",
        ),
    ),
    Mutant(
        # 429 뒤 바로 다시 신청한다 — 속도 상한에 걸린 서버를 2초마다 두드린다(결정 421)
        name="knock-ignores-retry-after",
        path="src/remote_ci_monitor/knock_client.py",
        old="            target.next_at = now + pause  # mutcheck: knock-ignores-retry-after\n",
        new=(
            "            target.next_at = now + KNOCK_POLL_SECONDS"
            "  # mutcheck: knock-ignores-retry-after\n"
        ),
        tests=(
            "tests/test_setup_knock.py::test_lf107_a_429_holds_that_server_until_retry_after",
            "tests/test_knock_e2e.py::test_lf119_a_full_rate_limit_holds_the_real_device_for_retry_after_then_it_connects",
        ),
    ),
    # ── M5w PR2 2라운드 — P3 1라운드 지적의 변이 ──
    Mutant(
        # 아주 긴 `Retry-After` 를 그대로 `int()` 에 넣는다 — 4301자리 값 하나가 `ValueError` 로
        # 기기의 기다림을 끝낸다(위장 응답기의 429 한 번)
        name="knock-retry-after-huge-crashes",
        path="src/remote_ci_monitor/core/setup.py",
        old=(
            "    if len(digits) > _RETRY_AFTER_MAX_DIGITS:"
            "  # mutcheck: knock-retry-after-huge-crashes\n"
        ),
        new="    if False:  # mutcheck: knock-retry-after-huge-crashes\n",
        tests=(
            "tests/test_knock_client.py::test_lf107_a_huge_retry_after_is_the_cap_not_a_crash",
            "tests/test_setup_knock.py::test_lf107_a_huge_retry_after_keeps_the_device_waiting",
        ),
    ),
    Mutant(
        # claim 을 보낸 뒤 답을 잃어도 「nothing was saved」 만 말한다 — 서버가 낸 토큰이 폐기되지
        # 않고 남는다(`--pair` 의 `PAIR_NO_ANSWER` 와 같은 길)
        name="knock-claim-lost-answer-no-hint",
        path="src/remote_ci_monitor/knock_client.py",
        old=(
            "        if status == 0 or status >= 500:"
            "  # mutcheck: knock-claim-lost-answer-no-hint\n"
        ),
        new="        if False:  # mutcheck: knock-claim-lost-answer-no-hint\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_claim_sent_but_unanswered_is_exit_1_and_says_a_token_may_have_been_issued",
        ),
    ),
    Mutant(
        # claim 중 Ctrl-C 가 발급됐을 토큰을 말하지 않는다(`setup-interrupt-after-send-no-hint` 의
        # `--knock` 판)
        name="knock-interrupt-after-claim-no-hint",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "                job.unanswered = True"
            "  # mutcheck: knock-interrupt-after-claim-no-hint\n"
        ),
        new="                pass  # mutcheck: knock-interrupt-after-claim-no-hint\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_ctrl_c_during_the_claim_is_130_and_says_a_token_may_have_been_issued",
        ),
    ),
    Mutant(
        # 경계가 다시 계획하기 전의 계획으로 보고한다 — 다시 계획한 뒤 claim 중 Ctrl-C 의 안내가
        # 사라진다
        name="knock-interrupt-forgets-the-replan",
        path="src/remote_ci_monitor/setup.py",
        old="            plan = e.plan  # mutcheck: knock-interrupt-forgets-the-replan\n",
        new="            pass  # mutcheck: knock-interrupt-forgets-the-replan\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_ctrl_c_during_the_claim_after_a_replan_still_says_a_token_may_have_been_issued",
        ),
    ),
    Mutant(
        # LAN 모드의 평문 URL 경고를 첫 신청 전에 내지 않는다 — 기기 비밀이 평문으로 먼저 나간다
        name="knock-plain-warning-after-the-secret",
        path="src/remote_ci_monitor/knock_client.py",
        old=(
            "            if self.first_contact is not None:"
            "  # mutcheck: knock-plain-warning-after-the-secret\n"
        ),
        new="            if False:  # mutcheck: knock-plain-warning-after-the-secret\n",
        tests=(
            "tests/test_setup_knock.py::test_lan_mode_warns_about_a_plain_url_before_its_first_knock",
        ),
    ),
    # ── M5w PR2 P6 — P5 1라운드 엣지 감사 GAP 1~3 ──
    Mutant(
        # claim 직전에 대상 파일을 다시 보지 않는다 — 60분 대기 중 생긴 설정을 덮으려고 토큰을
        # 받는다(P5 1라운드 GAP 1)
        name="knock-claims-over-a-file-that-appeared",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "            _knock_still_free(args, plan)"
            "  # mutcheck: knock-claims-over-a-file-that-appeared\n"
        ),
        new="            pass  # mutcheck: knock-claims-over-a-file-that-appeared\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_p5_gap1_a_config_that_appears_while_waiting_is_kept_and_no_claim_is_sent",
            "tests/test_setup_knock.py::"
            "test_p5_gap1_two_runs_on_one_path_the_later_one_does_not_claim",
        ),
    ),
    Mutant(
        # 「없을 때만 만들기」 링크 대신 이름 바꾸기 — 쓰기 직전 검사 뒤에 생긴 파일을 덮는다
        # (P5 1라운드 GAP 1 의 좁은 틈)
        name="knock-write-replaces-a-new-file",
        path="src/remote_ci_monitor/setup.py",
        old="        os.link(tmp, path)  # mutcheck: knock-write-replaces-a-new-file\n",
        new="        os.replace(tmp, path)  # mutcheck: knock-write-replaces-a-new-file\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_p5_gap1_a_config_that_appears_during_the_write_is_not_replaced",
        ),
    ),
    Mutant(
        # 기다리는 고리가 알림의 건강을 보지 않는다 — 죽은 알림을 두고 「announcing」 이 남는다
        # (P5 1라운드 GAP 2)
        name="knock-dead-announcement-unnoticed",
        path="src/remote_ci_monitor/knock_client.py",
        old=(
            "            if self.health is not None:"
            "  # mutcheck: knock-dead-announcement-unnoticed\n"
        ),
        new="            if False:  # mutcheck: knock-dead-announcement-unnoticed\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_p5_gap2_a_dead_announcement_is_restarted_once_then_reported",
            "tests/test_setup_knock.py::"
            "test_p5_gap2_a_dead_announcement_that_restarts_keeps_announcing",
        ),
    ),
    Mutant(
        # SIGTERM · SIGHUP 처리기가 기다림을 끊지 않는다 — goodbye · 발급 안내 없이 계속된다
        # (P5 1라운드 GAP 3, `pair-signal-not-cancelled` 의 `--knock` 판)
        name="knock-signal-not-interrupt",
        path="src/remote_ci_monitor/setup.py",
        old="        raise KeyboardInterrupt  # mutcheck: knock-signal-not-interrupt\n",
        new="        pass  # mutcheck: knock-signal-not-interrupt\n",
        tests=(
            "tests/test_setup_knock.py::test_p5_gap3_sigterm_while_waiting_is_like_ctrl_c",
            "tests/test_setup_knock.py::"
            "test_p5_gap3_sighup_during_the_claim_says_a_token_may_have_been_issued",
        ),
    ),
    Mutant(
        # 하드 링크가 없는 파일 시스템의 폴백이 있는지 보지 않고 바꾼다 — 그 사이 생긴 설정 파일을
        # 덮는다(P6 MED 1)
        name="knock-link-fallback-replaces-a-new-file",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "        if os.path.lexists(path):\n"
            "            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(path))"
            " from e\n"
        ),
        new="        pass\n",
        tests=(
            "tests/test_setup_knock.py::"
            "test_p6_med1_without_hard_links_a_file_that_appeared_is_not_replaced",
        ),
    ),
    # ── M5x PR2 — 레인들의 첫 claim 흩기(docs/m5x-workplan.md §4.4 · §7.2) ──
    Mutant(
        # 레인 2..N 도 첫 claim 앞에서 기다리지 않는다 — 레인 48 개의 첫 claim 이 다시 몰린다
        name="first-claim-not-spread",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        return self.rand_fn() * CLAIM_MIN_INTERVAL"
            "  # mutcheck: first-claim-not-spread\n"
        ),
        new="        return 0.0  # mutcheck: first-claim-not-spread\n",
        tests=(
            "tests/test_worker_first_claim_m5x.py::"
            "test_xr33_lanes_two_and_up_wait_r_times_the_claim_interval",
            "tests/test_worker_first_claim_m5x.py::test_xr33_lane_two_waits_once_then_claims",
        ),
    ),
    Mutant(
        # 흩기 대기가 정지로 끊기지 않는다 — 레인이 정지 뒤 최대 1 초 더 산다(3판의
        # `first-claim-ignores-stop` 은 고리 머리가 정지를 다시 봐 죽일 수 없었다, F39)
        name="first-claim-wait-not-interruptible",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        if delay > 0 and self.stopping.wait(delay):"
            "  # mutcheck: first-claim-wait-not-interruptible\n"
        ),
        new="        if delay > 0 and (time.sleep(delay) or False):\n",
        tests=(
            "tests/test_worker_first_claim_m5x.py::"
            "test_xr24_a_stop_during_the_first_claim_wait_ends_the_lane_without_a_claim",
        ),
    ),
    Mutant(
        # 레인 1 도 r 만큼 기다린다 — 레인 하나짜리 워커의 첫 잡이 늦어진다
        name="first-claim-lane1-waits",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        if lane < 2:  # mutcheck: first-claim-lane1-waits\n",
        new="        if lane < 1:  # mutcheck: first-claim-lane1-waits\n",
        tests=(
            "tests/test_worker_first_claim_m5x.py::test_xr22_lane_one_has_no_first_claim_delay",
            "tests/test_worker_first_claim_m5x.py::test_xr22_lane_one_claims_without_waiting_first",
        ),
    ),
    Mutant(
        # `first-claim-not-spread` 의 Rust 짝
        name="rs-first-claim-not-spread",
        path="rust/rcmw/src/worker.rs",
        old="    r * CLAIM_MIN_INTERVAL // mutcheck: rs-first-claim-not-spread",
        new="    0.0 * r // mutcheck: rs-first-claim-not-spread",
        tests=("worker::tests::xr33_",),
        runner="cargo",
    ),
    Mutant(
        # `first-claim-wait-not-interruptible` 의 Rust 짝 — 끊기지 않는 잠으로 기다린다
        name="rs-first-claim-wait-not-interruptible",
        path="rust/rcmw/src/worker.rs",
        old=(
            "            if self.stopping.wait(delay) {"
            " // mutcheck: rs-first-claim-wait-not-interruptible"
        ),
        new="            if { std::thread::sleep(Duration::from_secs_f64(delay)); false } {",
        tests=("worker::tests::xr24_",),
        runner="cargo",
    ),
    Mutant(
        # `first-claim-lane1-waits` 의 Rust 짝 — 순수 함수 값과 고리의 `reach` 기록 둘 다에서 빨갛다
        name="rs-first-claim-lane1-waits",
        path="rust/rcmw/src/worker.rs",
        old="    if lane < 2 { // mutcheck: rs-first-claim-lane1-waits",
        new="    if lane < 1 {",
        tests=("worker::tests::xr22_",),
        runner="cargo",
    ),
    Mutant(
        # 레인이 첫 claim 대기 전에 「잡 없이 기다림」에 든다 — 그 대기 중에 켜진 드레인이 레인 2 를
        # 기다리지 않고 끝난다(P5 1라운드 E1). 옛 XR25 드레인 시험은 대기 뒤의 idle 만 봐 초록이었다
        name="first-claim-wait-ends-the-drain",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        delay = self._first_claim_delay(lane)\n",
        new="        delay = self._first_claim_delay(lane)\n        self._idle_lanes.add(lane)\n",
        tests=(
            "tests/test_worker_first_claim_m5x.py::"
            "test_xr25_a_drain_during_the_first_claim_wait_holds_the_claim_until_it_ends",
        ),
    ),
    Mutant(
        # `first-claim-wait-ends-the-drain` 의 Rust 짝. `idle` 은 `drain.rs` 밖에서 무조건 넣을
        # 길이 없어 판정 쪽을 깬다: 아직 드레인을 본 레인이 없으면 살아 있는 레인을 idle 로
        # 친다 — 첫 claim 대기 중인 레인 2 만 살아 있어도 드레인이 끝난다. 닻 줄은 기존
        # `rs-m5q-worker-drain-does-not-wait` 와 같다(변이는 하나씩 돈다)
        name="rs-first-claim-wait-ends-the-drain",
        path="rust/rcmw/src/drain.rs",
        old=(
            "        if !alive.is_subset(&st.idle) {"
            " // mutcheck: rs-m5q-worker-drain-does-not-wait\n"
        ),
        new="        if !st.idle.is_empty() && !alive.is_subset(&st.idle) {\n",
        tests=(
            "worker::tests::"
            "xr25_a_drain_during_the_first_claim_wait_holds_the_claim_until_cancelled",
        ),
        runner="cargo",
    ),
    # ── M5x PR1 — 고아 판정의 세 창 · 기다림 몫(docs/m5x-workplan.md §7.2, 결정 443) ──
    Mutant(
        # 창 (a) 의 다시 보기를 지운다 — 신원을 읽는 사이 끝난 리더는 늘 「모름」
        name="orphan-exited-before-ps-unknown",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        if not _pid_alive(pgid):  # mutcheck: orphan-exited-before-ps-unknown\n",
        new="        if False:\n",
        tests=(
            "tests/test_worker_orphan_m5x.py::"
            "test_xr8_leader_gone_during_the_identity_read_and_the_group_empty_is_confirmed_at_once",
        ),
    ),
    Mutant(
        # 창 (a) 에서 리더만 보고 그룹을 보지 않는다 — 산 멤버가 남은 그룹을 확인됨으로 읽는다
        name="orphan-exited-before-ps-ignores-group",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "            if not _group_alive(pgid):"
            "  # mutcheck: orphan-exited-before-ps-ignores-group\n"
        ),
        new="            if True:\n",
        tests=(
            "tests/test_worker_orphan_m5x.py::"
            "test_xr1_leader_gone_during_the_identity_read_with_a_live_member_is_unknown_after_the_wait",
        ),
    ),
    Mutant(
        # 창 (a) 에서 기다리지 않고 한 번만 다시 본다(2판의 안) — 거두는 중인 좀비 멤버를
        # 「모름」으로 읽는다
        name="orphan-exited-before-ps-not-waited",
        path="src/remote_ci_monitor/remote_worker.py",
        old="            budget.wait(pgid)  # mutcheck: orphan-exited-before-ps-not-waited\n",
        new="            pass\n",
        tests=(
            "tests/test_worker_orphan_m5x.py::"
            "test_xr37_injected_leader_gone_during_the_read_and_a_member_that_ends_is_confirmed",
            "tests/test_worker_orphan_m5x.py::"
            "test_xr37_real_zombie_member_left_after_the_leader_ends_during_the_read_is_confirmed",
        ),
    ),
    Mutant(
        # 창 (b) 의 EPERM 에서 기다리지 않고 「모름」 — 좀비 리더만 남은 그룹이 63 초 running
        name="orphan-zombie-leader-unknown",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        gone = budget.wait(pgid)  # mutcheck: orphan-zombie-leader-unknown\n",
        new="        gone = False\n",
        tests=(
            "tests/test_worker_orphan_m5x.py::"
            "test_xr10_zombie_leader_alone_is_confirmed_once_it_is_reaped",
            "tests/test_worker_orphan_m5x.py::"
            "test_xr3_a_live_group_whose_sigterm_is_refused_is_unknown_after_the_wait",
        ),
    ),
    Mutant(
        # 창 (b) 의 EPERM 을 기다림 없이 확인됨으로 — 다른 uid 의 산 그룹이 풀린다(fail-open)
        name="orphan-eperm-confirmed-without-gone",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "        gone = budget.wait(pgid)  # mutcheck: orphan-zombie-leader-unknown\n"
            "        if gone:  # mutcheck: orphan-eperm-confirmed-without-gone\n"
        ),
        new="        if True:\n",
        tests=(
            "tests/test_worker_orphan_m5x.py::"
            "test_xr3_a_live_group_whose_sigterm_is_refused_is_unknown_after_the_wait",
            "tests/test_worker_orphan_m5x.py::"
            "test_xr31_a_zombie_leader_nobody_reaps_in_the_wait_is_unknown",
        ),
    ),
    Mutant(
        # 창 (c) 의 기다림을 지운다(고침 전) — 좀비 멤버만 남은 그룹을 바로 「모름」으로
        name="orphan-leaderless-group-not-waited",
        path="src/remote_ci_monitor/remote_worker.py",
        old="        budget.wait(pgid)  # mutcheck: orphan-leaderless-group-not-waited\n",
        new="        pass\n",
        tests=(
            "tests/test_worker_orphan_m5x.py::"
            "test_xr34_injected_leaderless_group_that_ends_in_the_wait_is_confirmed",
            "tests/test_worker_orphan_m5x.py::"
            "test_xr34_real_zombie_member_left_by_a_reaped_leader_is_confirmed",
        ),
    ),
    Mutant(
        # `_gone_within` 이 첫 검사 전에 다 잔다 — 그룹이 이미 없는 잡도 늘 2 초를 쓴다
        name="gone-within-sleeps-first",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "    deadline = time.monotonic() + max(0.0, seconds)"
            "  # mutcheck: gone-within-sleeps-first\n"
        ),
        new="    time.sleep(max(0.0, seconds))\n    deadline = time.monotonic()\n",
        tests=(
            "tests/test_worker_orphan_m5x.py::"
            "test_xr8_leader_gone_during_the_identity_read_and_the_group_empty_is_confirmed_at_once",
        ),
    ),
    Mutant(
        # 등록 전 판정이 몫을 넘기지 않는다(3판) — 그룹이 남는 잡마다 새 2 초, 셋이면 6 초
        name="orphan-gone-budget-per-job",
        path="src/remote_ci_monitor/remote_worker.py",
        old="                        budget,  # mutcheck: orphan-gone-budget-per-job\n",
        new="                        None,\n",
        tests=(
            "tests/test_worker_orphan_m5x.py::"
            "test_xr38_three_dead_sessions_with_leaderless_live_groups_share_one_two_second_wait",
        ),
    ),
    Mutant(
        # `orphan-exited-before-ps-unknown` 의 짝
        name="rs-orphan-exited-before-ps-unknown",
        path="rust/rcmw/src/session.rs",
        old="        if !ident::pid_alive(pgid) { // mutcheck: rs-orphan-exited-before-ps-unknown",
        new="        if false {",
        tests=(
            "session::tests::"
            "xr9_leader_gone_during_the_identity_read_and_the_group_empty_is_confirmed_at_once",
        ),
        runner="cargo",
    ),
    Mutant(
        # `orphan-exited-before-ps-ignores-group` 의 짝
        name="rs-orphan-exited-before-ps-ignores-group",
        path="rust/rcmw/src/session.rs",
        old=(
            "            if !ident::group_alive(pgid) {"
            " // mutcheck: rs-orphan-exited-before-ps-ignores-group"
        ),
        new="            if true {",
        tests=(
            "session::tests::"
            "xr2_leader_gone_during_the_identity_read_with_a_live_member_is_unknown_after_the_wait",
        ),
        runner="cargo",
    ),
    Mutant(
        # `orphan-exited-before-ps-not-waited` 의 짝
        name="rs-orphan-exited-before-ps-not-waited",
        path="rust/rcmw/src/session.rs",
        old="            budget.wait(pgid); // mutcheck: rs-orphan-exited-before-ps-not-waited",
        new="",
        tests=("session::tests::xr37_",),
        runner="cargo",
    ),
    Mutant(
        # `orphan-zombie-leader-unknown` 의 짝
        name="rs-orphan-zombie-leader-unknown",
        path="rust/rcmw/src/session.rs",
        old=(
            "                let gone = budget.wait(pgid);"
            " // mutcheck: rs-orphan-zombie-leader-unknown"
        ),
        new="                let gone = false;",
        tests=(
            "session::tests::xr11_zombie_leader_alone_is_confirmed_once_it_is_reaped",
            "session::tests::xr4_a_live_group_whose_sigterm_is_refused_is_unknown_after_the_wait",
        ),
        runner="cargo",
    ),
    Mutant(
        # `orphan-eperm-confirmed-without-gone` 의 짝
        name="rs-orphan-eperm-confirmed-without-gone",
        path="rust/rcmw/src/session.rs",
        old=(
            "                let gone = budget.wait(pgid);"
            " // mutcheck: rs-orphan-zombie-leader-unknown\n"
            "                if gone { // mutcheck: rs-orphan-eperm-confirmed-without-gone"
        ),
        new="                if true {",
        tests=(
            "session::tests::xr4_a_live_group_whose_sigterm_is_refused_is_unknown_after_the_wait",
            "session::tests::xr31_a_zombie_leader_nobody_reaps_in_the_wait_is_unknown",
        ),
        runner="cargo",
    ),
    Mutant(
        # `orphan-leaderless-group-not-waited` 의 짝
        name="rs-orphan-leaderless-group-not-waited",
        path="rust/rcmw/src/session.rs",
        old="        budget.wait(pgid); // mutcheck: rs-orphan-leaderless-group-not-waited",
        new="",
        tests=("session::tests::xr35_",),
        runner="cargo",
    ),
    Mutant(
        # `gone-within-sleeps-first` 의 짝
        name="rs-gone-within-sleeps-first",
        path="rust/rcmw/src/session.rs",
        old=(
            "    let until = std::time::Instant::now() + Duration::from_secs_f64(seconds.max(0.0));"
            " // mutcheck: rs-gone-within-sleeps-first"
        ),
        new=(
            "    std::thread::sleep(Duration::from_secs_f64(seconds.max(0.0)));\n"
            "    let until = std::time::Instant::now();"
        ),
        tests=(
            "session::tests::"
            "xr9_leader_gone_during_the_identity_read_and_the_group_empty_is_confirmed_at_once",
        ),
        runner="cargo",
    ),
    Mutant(
        # `orphan-gone-budget-per-job` 의 짝 — `SessionDir::prepare` 가 잡마다 새 몫을 넘긴다
        name="rs-orphan-gone-budget-per-job",
        path="rust/rcmw/src/session.rs",
        old="                            &budget, // mutcheck: rs-orphan-gone-budget-per-job",
        new="                            &GoneBudget::new(GONE_WAIT_SECONDS),",
        tests=(
            "session::tests::"
            "xr38_three_dead_sessions_with_leaderless_live_groups_share_one_two_second_wait",
        ),
        runner="cargo",
    ),
    Mutant(
        # HEAD 자신을 후보에 넣는다 — dev push 에서는 merge-base(HEAD, origin/dev) 가 HEAD 라서,
        # 전에 초록이던 커밋이 자기를 근거로 아무것도 돌리지 않는다
        name="ci-plan-head-proves-itself",
        path="tools/ci_plan.py",
        old="        ordered.pop(head, None)\n",
        new="",
        tests=("tests/test_ci_plan.py::test_cq1_the_head_itself_is_never_its_own_proof",),
    ),
    Mutant(
        # 파일 모드를 안 본다 — `docs/` 의 심볼릭 링크 · 실행 파일 · 서브모듈이 문서가 된다
        name="ci-plan-ignores-the-file-mode",
        path="tools/ci_plan.py",
        old=(
            "    if any(entry is not None and entry[0] != PLAIN_FILE "
            "for entry in (change.old, change.new)):\n"
        ),
        new="    if False:\n",
        tests=("tests/test_ci_plan.py::test_cq4_a_document_that_is_not_a_plain_file_is_code",),
    ),
    Mutant(
        # 7일을 마지막 전체 실행이 아니라 앞의 초록부터 잰다 — 건너뛴 초록이 다음 건너뛰기의 근거가
        # 되어 전체 시험 없이 몇 주가 간다
        name="ci-plan-age-from-the-last-green",
        path="tools/ci_plan.py",
        old="    age = (now - since).total_seconds()\n",
        new="    age = (now - at).total_seconds()\n",
        tests=("tests/test_ci_plan.py::test_cq5_the_age_is_counted_from_the_last_full_run",),
    ),
    Mutant(
        # 누가 올린 상태인지 안 본다 — 상태를 쓸 수 있는 앱이나 사람이 올린 초록이 근거가 된다
        name="ci-plan-ignores-the-creator",
        path="tools/ci_plan.py",
        old='    if not isinstance(who, dict) or who.get("login") != creator:\n',
        new="    if False:\n",
        tests=("tests/test_ci_plan.py::test_cq5_the_only_candidate_is_not_green",),
    ),
    Mutant(
        # 최신 상태가 아니라 초록이 하나라도 있으면 그것을 쓴다 — 나중에 빨개진 커밋이 근거가 된다
        name="ci-plan-any-green-decides",
        path="tools/ci_plan.py",
        old="    at, _, latest = max(mine, key=lambda entry: entry[:2])\n",
        new=(
            "    at, _, latest = max(\n"
            '        mine, key=lambda entry: (entry[2].get("state") == "success", *entry[:2])\n'
            "    )\n"
        ),
        tests=("tests/test_ci_plan.py::test_cq6_the_latest_status_of_the_context_decides",),
    ),
    Mutant(
        # 목록에 없는 시험이 문서를 읽어도 통과한다 — 문서만 바뀐 PR 의 짧은 검사가 그 시험을
        # 빼먹는다
        name="doc-readers-unlisted-passes",
        path="tests/conftest.py",
        old="    if runs_with_documents(rel) or _doc_line(node):\n",
        new="    if True:\n",
        tests=(
            "tests/test_doc_readers_guard.py::"
            "test_cq13_an_unlisted_test_that_reads_a_document_fails_and_names_the_list",
        ),
    ),
    Mutant(
        # 문서를 안 읽게 된 줄이 목록에 남아도 초록이다
        name="doc-readers-stale-passes",
        path="tests/conftest.py",
        old="    stale = _DOC_RAN - _DOC_READ - _DOC_SKIPPED\n",
        new="    stale: set[str] = set()\n",
        tests=(
            "tests/test_doc_readers_guard.py::"
            "test_cq15_a_listed_file_that_reads_no_document_is_red",
        ),
    ),
    # ── M5z PR2 — 작업 없는 풀의 한 줄(결정 513) ──
    Mutant(
        # 코디네이터와 맞는지 가르는 입력을 못 구한 일이 로그에도 `last_error` 에도 남지 않는다
        name="match-input-error-swallowed",
        path="src/remote_ci_monitor/capabilities.py",
        old="            if fresh:  # mutcheck: match-input-error-swallowed\n",
        new="            if False:\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in95_a_failing_applicability_makes_only_the_match_unknown_and_is_recorded_once",
        ),
    ),
    Mutant(
        # 프리셋 수를 못 셌는데 0 을 싣는다 — 화면이 갈 프리셋이 없다고 거짓으로 말한다(DV54)
        name="pool-presets-unknown-as-zero",
        path="src/remote_ci_monitor/server.py",
        old="            return None  # mutcheck: pool-presets-unknown-as-zero\n",
        new="            return 0\n",
        tests=(
            "tests/test_empty_pool_m5z.py::"
            "test_dv54_a_count_that_raises_is_null_and_the_status_still_answers",
        ),
    ),
    Mutant(
        # 웹이 못 센 수(null)와 옛 서버의 없는 키를 0 처럼 그린다(DV61)
        name="web-empty-pool-unknown-presets",
        path="src/remote_ci_monitor/web/app.js",
        old="      if (p.presets_count === 0) parts.push(",
        new="      if (!p.presets_count) parts.push(",
        tests=("tests/web/empty_pool.test.js",),
        runner="node",
    ),
    Mutant(
        # 빈 풀의 줄이 있기만 해도 「다른 그룹에서 작업이 기다립니다」라고 말한다(DV64)
        name="web-empty-pool-says-waiting",
        path="src/remote_ci_monitor/web/app.js",
        old="    if (!p.queue.length && otherPoolsHaveJobs(st)) {",
        new="    if (!p.queue.length && (idle || otherPoolsHaveJobs(st))) {",
        tests=(
            "tests/test_web_browser_empty_pool.py::"
            "test_dv64_empty_pools_do_not_say_that_jobs_wait_in_another_one",
        ),
        needs_chrome=True,
    ),
    # ── M5z PR1 — 연결된 기기 목록 · 삭제 · 워커 없는 풀의 경보(docs/m5z-workplan.md §7.2) ──
    Mutant(
        # 두 라우트가 관리자인지 보지 않는다
        name="devices-route-without-admin",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            t = self.app.require_admin(self._token())"
            "  # mutcheck: devices-route-without-admin\n"
        ),
        new="            t = self._token()\n",
        tests=(
            "tests/test_devices_m5z.py::test_dv13_the_list_needs_an_admin_bearer_token",
            "tests/test_devices_m5z.py::test_dv13_dv14_only_an_admin_bearer_token_removes_a_device",
        ),
    ),
    Mutant(
        # 관리자 토큰도 기기로 보인다
        name="devices-list-admin-tokens",
        path="src/remote_ci_monitor/devices.py",
        old="            if core.is_listed(\n",
        new="            if token.admin or core.is_listed(\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv1_workers_and_clients_are_listed_once_and_admin_tokens_are_not",
        ),
    ),
    Mutant(
        # 워커 표를 못 읽으면 「등록된 워커 없음」으로 그린다
        name="devices-read-failure-empty",
        path="src/remote_ci_monitor/devices.py",
        old="            rows = store.list_workers()  # mutcheck: devices-read-failure-empty\n",
        new="            rows = self._workers()\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv12_a_failed_read_of_the_worker_table_is_a_5xx_without_devices",
        ),
    ),
    Mutant(
        # 등록하지 않은 워커가 목록에서 빠진다
        name="device-unregistered-dropped",
        path="src/remote_ci_monitor/core/devices.py",
        old="    return not revoked or (kind == TOKEN_WORKER and registered)\n",
        new="    return registered or (kind == TOKEN_CLIENT and not revoked)\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv3_dv4_a_worker_without_a_registration_is_unregistered_then_idle",
            "tests/test_devices_m5z.py::"
            "test_dv88_a_worker_forgotten_after_a_week_stays_in_the_list",
        ),
    ),
    Mutant(
        # 기기가 들리기만 하면 앞 세션의 작업에도 취소가 닿는다고 본다
        name="device-old-session-grace-hidden",
        path="src/remote_ci_monitor/devices.py",
        old="            if reached is not None and job.worker_session_id == reached:\n",
        new="            if reached is not None:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv89_a_heard_device_counts_the_grace_of_the_earlier_session",
        ),
    ),
    Mutant(
        # 옛 토큰의 삭제 표시로 다시 연결한 기기를 「삭제 중」이라고 한다
        name="device-list-honours-stale-removal",
        path="src/remote_ci_monitor/devices.py",
        old=(
            "        mark = core.live_mark(snap.marks.get(name),"
            " token.created_at) if is_worker else None\n"
        ),
        new='        mark = {"by": None, "at": None} if name in snap.marks else None\n',
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv94_the_list_does_not_call_a_replaced_device_removing",
        ),
    ),
    Mutant(
        # 끝난 작업도 그 client 가 맡긴 작업으로 보인다
        name="device-requested-finished",
        path="src/remote_ci_monitor/devices.py",
        old="UNFINISHED_STATES = BUSY_STATES | WAITING_STATES | SCHEDULED_STATES\n",
        new=(
            'UNFINISHED_STATES = BUSY_STATES | WAITING_STATES | SCHEDULED_STATES | {"succeeded"}\n'
        ),
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv105_requested_lists_the_unfinished_jobs_of_that_client_only",
        ),
    ),
    Mutant(
        # 다른 기기를 지정한 작업도 이 기기에 싣는다
        name="device-targeted-any-worker",
        path="src/remote_ci_monitor/devices.py",
        old="            and j.target_worker == name  # mutcheck: device-targeted-any-worker\n",
        new="            and j.target_worker is not None\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv106_targeted_lists_the_waiting_jobs_that_name_that_device",
        ),
    ),
    Mutant(
        # 풀린 홀드도 열린 홀드로 싣는다
        name="device-holds-released",
        path="src/remote_ci_monitor/store.py",
        old='            "WHERE h.released_at IS NULL ORDER BY h.created_at, h.job_id"\n',
        new='            "WHERE 1 ORDER BY h.created_at, h.job_id"\n',
        tests=(
            "tests/test_devices_m5z.py::test_dv107_holds_lists_the_open_holds_that_device_left",
        ),
    ),
    Mutant(
        # 모르는 레인 수를 0 으로 적는다
        name="device-unknown-lanes-zero",
        path="src/remote_ci_monitor/devices.py",
        old='            "lanes": worker.lanes if worker is not None else None,\n',
        new='            "lanes": worker.lanes if worker is not None else 0,\n',
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv117_lanes_is_null_without_a_registration_and_for_a_client",
        ),
    ),
    Mutant(
        # 정각 초에 만든 토큰의 글에 소수가 없다
        name="device-connected-at-drops-zero-fraction",
        path="src/remote_ci_monitor/core/devices.py",
        old='    return utc.isoformat(timespec="microseconds") + "Z"\n',
        new='    return utc.isoformat() + "Z"\n',
        tests=(
            "tests/test_devices_m5z.py::test_dv124_connected_at_keeps_six_digits_on_a_whole_second",
            "tests/test_devices_m5z.py::"
            "test_dv124_a_device_connected_on_a_whole_second_can_be_removed",
        ),
    ),
    Mutant(
        # 다른 풀도 받을 수 있는 작업을 이 풀이 잃는 작업으로 센다
        name="device-pool-waiting-any-capable",
        path="src/remote_ci_monitor/store.py",
        old='            "AND placement != ? "  # mutcheck: pool-alarm-counts-any-capable\n',
        new="            \"AND ? != '' \"\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv102_dv103_pool_waiting_counts_only_for_the_last_worker_of_the_pool",
        ),
    ),
    Mutant(
        # 같은 풀에 다른 워커가 있어도 작업이 남겨진다고 한다
        name="device-pool-waiting-not-last",
        path="src/remote_ci_monitor/devices.py",
        old="        if sum(1 for w in workers if w.pool == worker.pool) != 1:\n",
        new="        if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv102_dv103_pool_waiting_counts_only_for_the_last_worker_of_the_pool",
        ),
    ),
    Mutant(
        # 로컬 레인이 받을 기본 풀의 작업도 남겨진다고 한다
        name="device-pool-waiting-default-pool",
        path="src/remote_ci_monitor/devices.py",
        old="        if worker.pool == DEFAULT_POOL and self._has_local_lanes():\n",
        new="        if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv104_pool_waiting_of_the_default_pool_needs_a_server_without_local_lanes",
        ),
    ),
    Mutant(
        # 관리자 토큰을 기기로 지울 수 있다
        name="device-removal-admin-name",
        path="src/remote_ci_monitor/store.py",
        old="            if token is None or not device_rules.is_listed(\n",
        new="            if token is None or not token.admin and not device_rules.is_listed(\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv42_admin_and_release_driver_tokens_cannot_be_removed",
        ),
    ),
    Mutant(
        # 다이얼로그가 보여 주지 않은 작업도 조용히 취소한다
        name="device-removal-ignores-new-job",
        path="src/remote_ci_monitor/store.py",
        old="            if unseen:  # mutcheck: device-removal-ignores-new-job\n",
        new="            if False:\n",
        tests=(
            "tests/test_devices_m5z.py::test_dv23_a_job_the_dialog_did_not_show_stops_the_removal",
        ),
    ),
    Mutant(
        # 옛 토큰의 표시를 이미 도는 삭제로 본다 — 새 기기는 지워지지 않는다
        name="device-removal-keeps-stale-mark",
        path="src/remote_ci_monitor/store.py",
        old="            if running:  # mutcheck: device-removal-keeps-stale-mark\n",
        new="            if raw is not None:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv95_a_removal_of_the_new_token_overwrites_the_old_mark",
        ),
    ),
    Mutant(
        # 관리자가 본 토큰인지 견주지 않는다 — 방금 다시 연결한 기기를 지운다
        name="device-removal-ignores-token",
        path="src/remote_ci_monitor/store.py",
        old="            if connected_at != seen:  # mutcheck: device-removal-ignores-token\n",
        new="            if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv112_dv114_a_removal_of_the_token_seen_before_a_replace_is_refused",
            "tests/test_devices_m5z.py::"
            "test_dv112_dv114_a_device_connected_again_by_a_real_exchange_is_not_removed",
        ),
    ),
    Mutant(
        # 연결한 때를 초까지만 견준다
        name="device-removal-token-seconds",
        path="src/remote_ci_monitor/store.py",
        old="            if connected_at != seen:  # mutcheck: device-removal-ignores-token\n",
        new="            if connected_at[:19] != seen[:19]:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv113_a_replace_within_the_same_second_is_another_device",
        ),
    ),
    Mutant(
        # `connected_at` 이 비어도 본문을 받는다
        name="device-removal-token-optional",
        path="src/remote_ci_monitor/devices.py",
        old=(
            "    if not core.is_connected_at(connected_at):"
            "  # mutcheck: device-removal-token-optional\n"
        ),
        new="    if connected_at is not None and not core.is_connected_at(connected_at):\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv115_connected_at_is_required_in_exactly_the_form_of_the_list",
        ),
    ),
    Mutant(
        # 취소한 작업을 알리지 않는다 — 화면은 다음 읽기까지 「진행 중」이다
        name="device-removal-not-published",
        path="src/remote_ci_monitor/devices.py",
        old=(
            "            self._publish_job(None, job_id)"
            "  # mutcheck: device-removal-not-published\n"
        ),
        new="            pass\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv116_the_answer_comes_after_the_changed_jobs_were_published",
        ),
    ),
    Mutant(
        # client 도 폐기하지 않고 삭제 표시를 쓴다(결정 512)
        name="device-removal-client-marked",
        path="src/remote_ci_monitor/store.py",
        old=(
            "            if token.kind == TOKEN_CLIENT:  # mutcheck: device-removal-client-marked\n"
        ),
        new="            if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv119_a_client_is_revoked_in_the_request_and_never_marked",
        ),
    ),
    Mutant(
        # 지우는 중인 기기가 새 작업을 받는다
        name="claim-ignores-removal",
        path="src/remote_ci_monitor/store.py",
        old="            if blocked:  # mutcheck: claim-ignores-removal\n",
        new="            if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv24_dv25_a_device_being_removed_gets_no_new_job_and_another_one_does",
        ),
    ),
    Mutant(
        # 인증을 지난 뒤에 지워진 기기가 작업을 받는다
        name="claim-without-worker-row",
        path="src/remote_ci_monitor/store.py",
        old="        return session_id is not None and self.get_worker(worker_name) is None\n",
        new="        return False\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge2_a_claim_in_flight_gets_no_job_once_its_worker_row_is_gone",
        ),
    ),
    Mutant(
        # 옛 토큰의 표시가 다시 연결한 기기의 claim 을 막는다
        name="claim-honours-stale-removal",
        path="src/remote_ci_monitor/store.py",
        old="            if blocked:  # mutcheck: claim-ignores-removal\n",
        new="            if True:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv93_a_replaced_device_gets_jobs_before_the_next_janitor_turn",
        ),
    ),
    Mutant(
        # 작업이 닫히기 전에 토큰을 폐기한다 — 워커가 취소를 못 듣는다
        name="device-removal-before-jobs-end",
        path="src/remote_ci_monitor/store.py",
        old="            if held:  # mutcheck: device-removal-before-jobs-end\n",
        new="            if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv19_dv20_a_running_job_is_cancelled_by_the_worker_before_the_token_is_revoked",
            "tests/test_devices_m5z.py::"
            "test_dv29_dv30_a_quiet_worker_is_removed_when_the_disconnect_grace_ends",
        ),
    ),
    Mutant(
        # 삭제 중에 들어온 지정 작업이 없는 기기를 영원히 기다린다
        name="device-removal-targeted-left",
        path="src/remote_ci_monitor/store.py",
        old='            self._cancel_targeted_tx(conn, named, mark.get("by"), _ts(now))\n',
        new="            pass\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv28_jobs_that_name_the_device_during_the_removal_are_closed_at_the_end",
        ),
    ),
    Mutant(
        # 옛 토큰의 표시가 다시 연결한 기기를 지운다
        name="device-removal-kills-new-token",
        path="src/remote_ci_monitor/store.py",
        old=(
            "            mark = device_rules.live_mark(raw, created)"
            "  # mutcheck: device-removal-kills-new-token\n"
        ),
        new="            mark = json.loads(raw)\n",
        tests=(
            "tests/test_devices_m5z.py::test_dv43_pairing_again_during_the_removal_voids_the_mark",
        ),
    ),
    Mutant(
        # 토큰 폐기와 행 삭제를 따로 커밋한다
        name="device-removal-two-transactions",
        path="src/remote_ci_monitor/store.py",
        old="            self.revoke_token(name, now)  # 이미 폐기됐으면 첫 시각을 지킨다\n",
        new=(
            "            self.revoke_token(name, now)\n"
            '            conn.execute("COMMIT")\n'
            '            conn.execute("BEGIN IMMEDIATE")\n'
        ),
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv39_a_database_error_in_the_middle_of_the_finish_undoes_all_of_it",
        ),
    ),
    Mutant(
        # 마지막 워커를 지우면 작업이 기다려도 경보가 꺼진다
        name="pool-alarm-quiet-after-removal",
        path="src/remote_ci_monitor/remote_workers.py",
        old="        for pool in waiting:  # mutcheck: pool-alarm-quiet-after-removal\n",
        new="        for pool in ():\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv34_removing_the_last_worker_of_a_pool_keeps_its_jobs_and_raises_the_alarm",
        ),
    ),
    Mutant(
        # 예약 작업만 남은 풀이 경보에서 빠진다
        name="pool-alarm-forgets-scheduled",
        path="src/remote_ci_monitor/store.py",
        old=(
            "        states = sorted(WAITING_STATES | SCHEDULED_STATES)"
            "  # mutcheck: pool-alarm-forgets-scheduled\n"
        ),
        new="        states = sorted(WAITING_STATES)\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv35_a_scheduled_or_uploading_job_is_enough_for_the_alarm",
        ),
    ),
    Mutant(
        # 못 읽은 경보를 「없음」으로 싣는다
        name="pool-alarm-unknown-as-none",
        path="src/remote_ci_monitor/server.py",
        old="            idle_pools = None  # mutcheck: pool-alarm-unknown-as-none\n",
        new="            idle_pools = []\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv96_an_unreadable_table_is_null_and_not_an_empty_list",
        ),
    ),
    Mutant(
        # `rcm check` 가 서버의 「모름」을 ok 로 그린다
        name="check-pools-null-as-ok",
        path="src/remote_ci_monitor/cli.py",
        old="    if not isinstance(dead, list):  # mutcheck: check-pools-null-as-ok\n",
        new=("    dead = dead or []\n    if not isinstance(dead, list):\n"),
        tests=("tests/test_devices_m5z.py::test_dv97_check_fails_when_the_server_could_not_tell",),
    ),
    Mutant(
        # 다른 풀의 워커도 받을 수 있는 작업으로 경보가 울린다
        name="pool-alarm-counts-any-capable",
        path="src/remote_ci_monitor/store.py",
        old='            "AND placement != ? "  # mutcheck: pool-alarm-counts-any-capable\n',
        new="            \"AND ? != '' \"\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv99_dv100_jobs_that_do_not_wait_for_the_pool_are_not_in_the_alarm",
        ),
    ),
    Mutant(
        # 풀이 아니라 한 기기를 기다리는 작업으로 경보가 울린다
        name="pool-alarm-counts-targeted",
        path="src/remote_ci_monitor/store.py",
        old='            "AND target_worker IS NULL "  # mutcheck: pool-alarm-counts-targeted\n',
        new='            "AND 1 "\n',
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv99_dv100_jobs_that_do_not_wait_for_the_pool_are_not_in_the_alarm",
        ),
    ),
    Mutant(
        # 로컬 레인이 받을 기본 풀로 경보가 울린다
        name="pool-alarm-counts-default-pool",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            if pool != DEFAULT_POOL or not local_lanes:\n",
        new="            if True:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_dv101_the_default_pool_is_in_the_alarm_only_without_local_lanes",
        ),
    ),
    # 삭제와 겹친 요청(PR #357 의 엣지 점검)
    Mutant(
        # 삭제가 끝난 기기를 지정한 작업을 만든다
        name="job-for-gone-worker",
        path="src/remote_ci_monitor/store.py",
        old=(
            "            if remote and self.get_worker(target_worker) is None:"
            "  # mutcheck: job-for-gone-worker\n"
        ),
        new="            if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge1_a_check_is_not_created_for_a_worker_removed_meanwhile",
            "tests/test_devices_m5z.py::"
            "test_edge1_a_submission_that_names_a_worker_removed_meanwhile_is_400",
        ),
    ),
    Mutant(
        # 지워진 기기의 점검 칸에 「ref 를 못 풀었다」를 남긴다
        name="gone-worker-blames-ref",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "            self._check_errors.pop((view.id, name), None)"
            "  # mutcheck: gone-worker-blames-ref\n"
        ),
        new='            self._check_errors[(view.id, name)] = "ref_unresolved"\n',
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge1_a_check_is_not_created_for_a_worker_removed_meanwhile",
            "tests/test_devices_m5z.py::"
            "test_edge1_the_wrong_cause_of_an_earlier_sweep_is_dropped_too",
        ),
    ),
    Mutant(
        # 인증을 지난 새 세션의 등록이 폐기된 토큰의 행을 되살린다
        name="register-with-gone-token",
        path="src/remote_ci_monitor/store.py",
        old="            if gone:  # mutcheck: register-with-gone-token\n",
        new="            if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge2_a_registration_that_lands_after_the_removal_brings_nothing_back",
        ),
    ),
    Mutant(
        # 같은 세션의 재등록이 폐기된 토큰의 행을 되살린다
        name="reregister-with-gone-token",
        path="src/remote_ci_monitor/store.py",
        old="            if gone:  # mutcheck: reregister-with-gone-token\n",
        new="            if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge2_a_registration_that_lands_after_the_removal_brings_nothing_back",
            "tests/test_devices_m5z.py::"
            "test_edge2_a_paired_worker_gets_the_proof_that_it_was_removed",
        ),
    ),
    Mutant(
        # 폐기 전에 인증한 claim 이 작업을 받는다
        name="claim-with-gone-token",
        path="src/remote_ci_monitor/store.py",
        old="        if self._token_gone(token, token_at):  # mutcheck: claim-with-gone-token\n",
        new="        if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge2_a_claim_in_flight_gets_no_job_once_its_token_is_gone",
        ),
    ),
    Mutant(
        # 이름만 본다 — 옛 토큰의 요청이 같은 이름으로 다시 연결한 기기의 것이 된다
        name="gone-token-by-name-only",
        path="src/remote_ci_monitor/store.py",
        old="        replaced = token_at is not None and token.created_at != token_at\n",
        new="        replaced = False\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge2_a_late_registration_does_not_fence_the_device_connected_again",
            "tests/test_devices_m5z.py::"
            "test_edge2_a_claim_in_flight_gets_no_job_once_its_token_is_gone",
        ),
    ),
    Mutant(
        # 다시 연결돼 버려진 삭제를 「지웠다」나 「지우는 중」으로 답한다
        name="device-removal-false-202",
        path="src/remote_ci_monitor/devices.py",
        old="        if replaced:  # mutcheck: device-removal-false-202\n",
        new="        if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge3_a_removal_overtaken_by_a_new_pairing_answers_with_the_new_device",
        ),
    ),
    Mutant(
        # janitor 가 먼저 끝낸 삭제를 「지우는 중」으로 답한다
        name="device-removal-done-as-202",
        path="src/remote_ci_monitor/devices.py",
        old="        if name not in marks:\n",
        new="        if False:\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge3_a_removal_the_janitor_finished_first_answers_removed",
            "tests/test_devices_m5z.py::"
            "test_edge3_a_failed_finish_of_a_device_already_gone_answers_removed",
        ),
    ),
    # ── M5z PR3 — 서로 어긋난 줄과 말없이 삼킨 실패(PR2 의 엣지 점검) ──
    Mutant(
        # 워커가 작업을 막 집었는데 같은 줄이 「작업 없음」이라고 한다
        name="web-empty-pool-busy-without-jobs",
        path="src/remote_ci_monitor/web/app.js",
        old='      if (!machines.some(function (m) { return m.state === "busy"; })) parts.push(',
        new="      if (true) parts.push(",
        tests=("tests/web/empty_pool.test.js",),
        runner="node",
    ),
    Mutant(
        # 워커 표를 못 읽은 일이 로그에도 `last_error` 에도 남지 않는다
        name="worker-table-error-swallowed",
        path="src/remote_ci_monitor/remote_workers.py",
        old="            if fresh:  # mutcheck: worker-table-error-swallowed\n",
        new="            if False:\n",
        tests=(
            "tests/test_status_read_errors.py::"
            "test_gap_worker_table_that_cannot_be_read_is_recorded_once_per_cause",
        ),
    ),
    Mutant(
        # 일시정지 여부를 못 읽은 일이 로그에도 `last_error` 에도 남지 않는다
        name="pause-state-error-swallowed",
        path="src/remote_ci_monitor/server.py",
        old="            if fresh:  # mutcheck: pause-state-error-swallowed\n",
        new="            if False:\n",
        tests=(
            "tests/test_status_read_errors.py::"
            "test_gap_pause_state_that_cannot_be_read_is_recorded_once_per_cause",
        ),
    ),
    Mutant(
        # 앞 연결의 작업을 취소해 놓고 「아무것도 바뀌지 않았다」고 답한다
        name="device-removal-overtaken-says-nothing",
        path="src/remote_ci_monitor/devices.py",
        old=(
            "            # mutcheck: device-removal-overtaken-says-nothing\n"
            "            raise self._device_changed(name, now, OVERTAKEN)\n"
        ),
        new="            raise self._device_changed(name, now)\n",
        tests=(
            "tests/test_devices_m5z.py::"
            "test_edge3_a_removal_overtaken_after_it_cancelled_jobs_does_not_say_nothing_changed",
        ),
    ),
    # ── M7 PR1b — rcm-ci.sh 가 계획 전에 dev 를 스스로 받는다(결정 543) ──
    Mutant(
        # dev 를 못 받으면(실패 · 시한) 미러의 것으로 가거나 전체를 도는 대신 잡이 빨갛게 멈춘다
        name="m7-dev-fetch-failure-not-full",
        path="scripts/ci/rcm-ci.sh",
        old='  fetch_dev || echo "rcm-ci: 미러에 있는 dev 를 쓴다(없으면 전체를 돈다)"\n',
        new="  fetch_dev || fail\n",
        tests=("tests/test_rcm_ci_script.py::test_pk84_a_fetch_that_fails_does_not_stop_the_job",),
    ),
    Mutant(
        # 시한이 지나 git 만 죽이고 그 자식은 남긴다 — 잠든 받기가 시한 뒤에도 남는다
        name="m7-dev-fetch-leaves-children",
        path="scripts/ci/rcm-ci.sh",
        old='    kids=$(pgrep -P "$pid" 2>/dev/null)\n',
        new="    kids=\n",
        tests=(
            "tests/test_rcm_ci_script.py::"
            "test_pk84_a_fetch_that_does_not_finish_is_killed_and_the_plan_is_full",
        ),
    ),
    # ── M8 PR1 — 역할 없는 setup 이 코디네이터를 찾아 고른다 (docs/m8-workplan.md §4.3 · §7.2) ──
    Mutant(
        # 코디네이터가 한 대뿐인데 답을 묻는다 — 「저절로」 가 아니라 한 번 더 누른다(원칙 3)
        name="m8-pick-asks-with-one",
        path="src/remote_ci_monitor/setup.py",
        old="    if kind == pick.ONE:  # mutcheck: m8-pick-asks-with-one\n",
        new="    if False:  # mutcheck: m8-pick-asks-with-one\n",
        tests=(
            "tests/test_setup_pick_m8.py::"
            "test_in1_one_coordinator_is_used_without_asking_and_the_screen_names_it",
        ),
    ),
    Mutant(
        # 코디네이터가 여럿인데 답 없이 첫 줄을 쓴다 — 기기 비밀이 사람이 고르지 않은 서버로 간다
        name="m8-pick-takes-first-of-many",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    return _pick_coordinator(ask, world, table, dropped)"
            "  # mutcheck: m8-pick-takes-first-of-many\n"
        ),
        new="    return Chosen(table[0].url, None)  # mutcheck: m8-pick-takes-first-of-many\n",
        tests=(
            "tests/test_setup_pick_m8.py::"
            "test_in2_several_coordinators_and_no_answer_is_exit_2_and_nothing_is_sent",
        ),
    ),
    Mutant(
        # 사람이 고르기 전에 목록의 서버마다 hello 를 보낸다 — 고르지 않은 서버에 먼저 말을 건다
        name="m8-pick-hello-before-choice",
        path="src/remote_ci_monitor/setup.py",
        old="    show = True  # mutcheck: m8-pick-hello-before-choice\n",
        new=(
            "    for _row in table:  # mutcheck: m8-pick-hello-before-choice\n"
            "        try:\n"
            "            hello = urllib.request.Request(_row.url + '/pair/hello', data=b'{}')\n"
            "            urllib.request.urlopen(hello, timeout=2)\n"
            "        except Exception:\n"
            "            pass\n"
            "    show = True\n"
        ),
        tests=(
            "tests/test_setup_pick_m8.py::"
            "test_in3_choosing_two_knocks_only_at_the_second_row_and_nothing_goes_out_before",
        ),
    ),
    Mutant(
        # 찾기의 오류를 무시한다 — 막힌 망이 「코디네이터가 없다」 나 목록으로 보인다
        name="m8-search-blocked-drawn-as-none",
        path="src/remote_ci_monitor/core/pick.py",
        old="    if search.error is not None:  # mutcheck: m8-search-blocked-drawn-as-none\n",
        new="    if False:  # mutcheck: m8-search-blocked-drawn-as-none\n",
        tests=(
            "tests/test_pick_m8.py::test_in7_blocked_wins_even_when_something_was_found",
            "tests/test_setup_pick_m8.py::"
            "test_in7_a_blocked_search_draws_no_list_and_falls_to_the_role_question",
        ),
    ),
    Mutant(
        # knock 대상을 고른 한 대가 아니라 찾은 모두로 한다(서버를 비워 LAN 모드로 보낸다)
        name="m8-pick-knocks-every-found",
        path="src/remote_ci_monitor/setup.py",
        old="    found.server = chosen.url  # mutcheck: m8-pick-knocks-every-found\n",
        new="    found.server = None  # mutcheck: m8-pick-knocks-every-found\n",
        tests=(
            "tests/test_setup_pick_m8.py::"
            "test_in3_choosing_two_knocks_only_at_the_second_row_and_nothing_goes_out_before",
            "tests/test_setup_pick_m8.py::"
            "test_in11_a_lone_impostor_gets_the_device_secret_and_nothing_is_written",
        ),
    ),
    Mutant(
        # 서버가 보낸 이름을 정리하지 않고 목록 · 기기 화면에 찍는다 — ESC · bidi 가 터미널로 간다
        name="m8-pick-row-not-cleaned",
        path="src/remote_ci_monitor/core/pick.py",
        old=(
            '                name=clean_text(name, NAME_MAX) or "(unnamed)",'
            "  # mutcheck: m8-pick-row-not-cleaned\n"
        ),
        new='                name=name or "(unnamed)",  # mutcheck: m8-pick-row-not-cleaned\n',
        tests=(
            "tests/test_pick_m8.py::"
            "test_in13_a_dirty_name_is_cleaned_in_the_row_and_in_the_coordinator_line",
            "tests/test_setup_pick_m8.py::"
            "test_in13_a_dirty_name_is_clean_in_the_list_and_on_the_device_screen",
        ),
    ),
    Mutant(
        # 시험의 LAN 질의 고정물을 뺀다 — 대역 없는 검색이 이 컴퓨터의 진짜 망에 묻는다
        name="m8-search-asks-the-real-lan",
        path="tests/conftest.py",
        old=(
            '    monkeypatch.setattr(mdns, "_querier_socket", stub)'
            "  # mutcheck: m8-search-asks-the-real-lan\n"
        ),
        new="    pass  # mutcheck: m8-search-asks-the-real-lan\n",
        tests=(
            "tests/test_pick_m8.py::"
            "test_in148_a_search_without_a_stand_in_gets_enetunreach_and_opens_no_real_socket",
        ),
    ),
    # ── M8 PR1 격리 검토 1라운드(batch-3) ──
    Mutant(
        # 찾은 뒤에도 레인 · 서비스 이름을 묻는다 — 「묻지 않고」 가 거짓이 된다(검토 Opus #1)
        name="m8-chosen-asks-lanes-and-label",
        path="src/remote_ci_monitor/setup.py",
        old="    found.yes = True  # mutcheck: m8-chosen-asks-lanes-and-label\n",
        new="    found.yes = False  # mutcheck: m8-chosen-asks-lanes-and-label\n",
        tests=(
            "tests/test_setup_pick_m8.py::"
            "test_in1_after_the_pick_no_other_question_is_asked_only_the_pair_code_remains",
        ),
    ),
    Mutant(
        # 이름 · 포트가 같으면 호스트가 달라도 한 서버로 합친다 — 먼저 답한 가짜가 「그 하나뿐」
        # 이 된다
        name="m8-same-name-other-host-merged",
        path="src/remote_ci_monitor/mdns.py",
        old=(
            "                key = (f.name, f.host, f.port)"
            "  # mutcheck: m8-same-name-other-host-merged\n"
        ),
        new="                key = (f.name, f.port)  # mutcheck: m8-same-name-other-host-merged\n",
        tests=(
            "tests/test_pick_m8.py::"
            "test_in4_the_same_name_and_port_from_two_hosts_are_two_servers_and_a_choice",
        ),
    ),
    Mutant(
        # 0.0.0.0 · 멀티캐스트 · 브로드캐스트와 남의 루프백을 코디네이터 주소로 받는다
        name="m8-odd-address-accepted",
        path="src/remote_ci_monitor/core/pick.py",
        old="    if nobody_there:  # mutcheck: m8-odd-address-accepted\n",
        new="    if False:  # mutcheck: m8-odd-address-accepted\n",
        tests=(
            "tests/test_pick_m8.py::test_in7_an_address_nobody_can_be_reached_at_is_not_accepted",
        ),
    ),
    Mutant(
        # 이미 코디네이터인 컴퓨터도 찾는다 — 자기 자신을 찾아 워커로 붙는다(검토 Sonnet 25)
        name="m8-main-computer-searches",
        path="src/remote_ci_monitor/setup.py",
        old="    if main_here:  # mutcheck: m8-main-computer-searches\n",
        new="    if False:  # mutcheck: m8-main-computer-searches\n",
        tests=(
            "tests/test_setup_pick_m8.py::"
            "test_in5_a_server_toml_on_this_machine_means_no_search_and_the_role_question",
            "tests/test_setup_pick_m8.py::"
            "test_in5_a_server_toml_that_cannot_be_read_still_means_no_search",
        ),
    ),
    # ── M8 PR1 격리 검토 3라운드(batch-5) ──
    Mutant(
        # `--config` 가 가리키는 파일을 서버 설정으로 본다 — 이미 있는 워커 설정을 갈아 쓰는 서브가
        # 메인으로 읽혀 찾지 않는다(3라운드 Opus #2)
        name="m8-config-flag-is-not-server-toml",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '    server_toml = user_config_dir() / "server.toml"'
            "  # mutcheck: m8-config-flag-is-not-server-toml\n"
        ),
        new=(
            "    server_toml = _where(args, world, dc.ROLE_COORDINATOR_WORKER).config"
            "  # mutcheck: m8-config-flag-is-not-server-toml\n"
        ),
        tests=(
            "tests/test_setup_pick_m8.py::"
            "test_in5_a_worker_config_named_with_config_does_not_make_a_sub_a_main",
            "tests/test_setup_pick_m8.py::"
            "test_in5_a_broken_default_server_toml_still_stops_the_search_when_config_points_elsewhere",
        ),
    ),
    # ── M8 PR1 격리 검토 2라운드(batch-4) ──
    Mutant(
        # 목록에 낼 수 없는 응답(포트 0 …)이 64대 상한을 차지한다 — 진짜 서버가 잘려 「없음」이 된다
        name="m8-unlistable-answer-takes-a-slot",
        path="src/remote_ci_monitor/mdns.py",
        old=(
            "                if not pick.rows([f]):"
            "  # mutcheck: m8-unlistable-answer-takes-a-slot\n"
        ),
        new="                if False:  # mutcheck: m8-unlistable-answer-takes-a-slot\n",
        tests=(
            "tests/test_pick_m8.py::test_in7_answers_that_cannot_be_listed_do_not_take_the_slots",
        ),
    ),
    Mutant(
        # rcm 응답을 보았는데 하나도 목록에 못 냈을 때 오류를 싣지 않는다 — 「오류 없고 0대」 는
        # 「아무도 없다」 이고 M9 는 그때 묻지 않고 메인이 된다(진짜 검색이 내는 상태다)
        name="m8-unlisted-answers-read-as-nobody",
        path="src/remote_ci_monitor/mdns.py",
        old=(
            "    if error is None and not found and unlisted:"
            "  # mutcheck: m8-unlisted-answers-read-as-nobody\n"
        ),
        new="    if False:  # mutcheck: m8-unlisted-answers-read-as-nobody\n",
        tests=(
            "tests/test_pick_m8.py::"
            "test_in7_answers_seen_but_none_listable_end_in_an_error_never_in_nobody",
        ),
    ),
    Mutant(
        # 다른 컴퓨터가 보낸 루프백 주소를 받는다 — 이 컴퓨터의 다른 포트로 신청이 돈다
        name="m8-loopback-from-another-computer",
        path="src/remote_ci_monitor/core/pick.py",
        old=(
            "    return from_loopback or not addr.is_loopback"
            "  # mutcheck: m8-loopback-from-another-computer\n"
        ),
        new="    return True  # mutcheck: m8-loopback-from-another-computer\n",
        tests=("tests/test_pick_m8.py::test_in7_loopback_is_accepted_only_from_a_loopback_sender",),
    ),
    # ── M8 PR2 — 코디네이터와 도구 버전 맞추기 · 이 컴퓨터에서 웹 열기(docs/m8-workplan.md §7.2) ──
    Mutant(
        # 설치 단계의 맨 앞에 sudo · 셸 · 해석기를 둘 수 있다
        name="m8-tools-argv-allows-sudo",
        path="src/remote_ci_monitor/config.py",
        old="        folded in STEP_REFUSED_PROGRAMS\n",
        new="        folded in ()\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_a_bad_install_method_stops_the_server_and_names_the_tool",
            "tests/test_tool_config_m8.py::"
            "test_in94_tool_argv_problem_refuses_each_rule_and_accepts_a_plain_step",
        ),
    ),
    Mutant(
        # 설정이 이미 기술하는 도구 · 프로브 프로그램을 설치 단계가 돌릴 수 있다
        name="m8-tools-argv-allows-described-tool",
        path="src/remote_ci_monitor/config.py",
        old="    if folded in {d.casefold() for d in described}:\n",
        new="    if False and folded in {d.casefold() for d in described}:\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_a_bad_install_method_stops_the_server_and_names_the_tool",
            "tests/test_tool_config_m8.py::"
            "test_in94_described_programs_are_refused_by_their_basename",
        ),
    ),
    Mutant(
        # 기준값을 코디네이터 자신이 아니라 아무 머신(마지막 보고)에서 가져온다
        name="m8-reference-from-any-machine",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "        if not self._has_local_lanes():\n"
            "            return {}\n"
            "        report = self.report_of(LOCAL)\n"
        ),
        new="        report = list(self._reports.values())[-1] if self._reports else None\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in16_the_reference_is_the_coordinators_own_local_value_not_a_workers",
            "tests/test_tool_versions_m8.py::"
            "test_in17_a_coordinator_without_local_lanes_has_no_reference",
        ),
    ),
    Mutant(
        # 기준값을 모르는데(null) 「같다」 로 낸다
        name="m8-match-uncompared-is-same",
        path="src/remote_ci_monitor/core/capability.py",
        old="    if not reference:\n        return MATCH_UNCOMPARED\n",
        new="    if not reference:\n        return MATCH_SAME\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in95_without_local_lanes_every_applying_machine_is_uncompared",
            "tests/test_tool_versions_m8.py::test_in95_the_match_is_the_pure_function_of_the_core",
        ),
    ),
    Mutant(
        # 이 컴퓨터의 프로브가 오류 · 시한 초과인데 「같다」 로 낸다
        name="m8-here-error-counts-same",
        path="src/remote_ci_monitor/core/capability.py",
        old="    if state != PROBE_OK or not value:\n        return MATCH_UNCOMPARED\n",
        new="    if state != PROBE_OK or not value:\n        return MATCH_SAME\n",
        tests=(
            "tests/test_tool_versions_m8.py::test_in95_each_machine_gets_one_of_five_words",
            "tests/test_tool_versions_m8.py::test_in95_the_match_is_the_pure_function_of_the_core",
        ),
    ),
    Mutant(
        # 도구를 `version_probe` 가 아니라 이름이 같은 프로브에만 잇는다
        name="m8-tool-probe-by-name-only",
        path="src/remote_ci_monitor/core/capability.py",
        old="            out.add(version_probes.get(tool, tool))\n",
        new="            out.add(tool)\n",
        tests=(
            "tests/test_tool_versions_m8.py::test_in95_each_machine_gets_one_of_five_words",
            "tests/test_tool_versions_m8.py::test_in95_the_match_is_the_pure_function_of_the_core",
        ),
    ),
    Mutant(
        # 적용 여부를 무시한다 — 모든 프로브가 적용된다
        name="m8-not-needed-drawn-as-missing",
        path="src/remote_ci_monitor/capabilities.py",
        old="                                    name in applies,\n",
        new="                                    True,\n",
        tests=(
            "tests/test_tool_versions_m8.py::test_in95_each_machine_gets_one_of_five_words",
            "tests/test_tool_versions_m8.py::"
            "test_in95_a_remote_probe_the_pool_does_not_need_is_not_needed_even_when_equal",
        ),
    ),
    Mutant(
        # doctor 가 적용 여부를 무시한다 — 이 컴퓨터가 안 받는 프리셋의 도구도 견준다
        name="m8-doctor-applies-ignored",
        path="src/remote_ci_monitor/doctor.py",
        old="        applying = capcore.applying_probes(wanted.values(), version_probe)\n",
        new="        applying = frozenset(self.probes)\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in139_a_probe_no_preset_of_this_computer_needs_does_not_apply",
        ),
    ),
    Mutant(
        # 기준값이 null 인 프로브가 「견주지 못함」 목록에서 빠진다
        name="m8-null-reference-not-listed",
        path="src/remote_ci_monitor/doctor.py",
        old="            if matches[name] == capcore.MATCH_UNCOMPARED and name in applying:\n",
        new=(
            "            if matches[name] == capcore.MATCH_UNCOMPARED and name in applying"
            " and ref is not None:\n"
        ),
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in63_the_unknown_list_names_a_missing_reference_and_a_probe_that_failed_here",
        ),
    ),
    Mutant(
        # 기준값을 모르면 이 컴퓨터의 값을 기준으로 삼아 「같다」 로 센다
        name="m8-unknown-reference-counts-same",
        path="src/remote_ci_monitor/doctor.py",
        old="            ref = refs.get(name) if refs else None\n",
        new="            ref = (refs.get(name) if refs else None) or entry['value']\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in23_an_unknown_reference_is_never_listed_as_a_difference_or_as_the_same",
            "tests/test_tool_versions_m8.py::"
            "test_in63_the_unknown_list_names_a_missing_reference_and_a_probe_that_failed_here",
        ),
    ),
    Mutant(
        # 「설치할 것」 이 있으면 doctor 가 종료 1 이다
        name="m8-to-install-changes-exit",
        path="src/remote_ci_monitor/doctor.py",
        old="        code = dc.decide_exit(problems, undecided)\n        # 키는 늘 있다",
        new=(
            "        code = 1 if self.to_install else dc.decide_exit(problems, undecided)\n"
            "        # 키는 늘 있다"
        ),
        tests=(
            "tests/test_tool_versions_m8.py::test_in25_the_exit_code_ignores_to_install_and_versions_unknown",
        ),
    ),
    Mutant(
        # 웹이 기준값을 모르는 프로브(null)를 「일치」 로 그린다
        name="m8-web-uncompared-drawn-as-match",
        path="src/remote_ci_monitor/web/app.js",
        old='uncompared: "probe.uncompared" };',
        new='uncompared: "probe.match" };',
        tests=(
            "tests/test_web_browser_tool_match_m8.py::"
            "test_in96_the_tag_words_and_the_two_values_in_the_title",
            "tests/test_web_browser_tool_match_m8.py::"
            "test_in96_nothing_but_same_is_drawn_as_a_match_in_either_language",
        ),
    ),
    Mutant(
        # 교환할 때 로그인 표의 행을 지우지 않는다 — 한 번 쓰는 표가 몇 번이고 쓰인다
        name="m8-login-ticket-reusable",
        path="src/remote_ci_monitor/store.py",
        old=(
            '            conn.execute("DELETE FROM server_state WHERE key=?", (key,))\n'
            "            return self.add_browser_token(\n"
        ),
        new="            return self.add_browser_token(\n",
        tests=(
            "tests/test_login_link_m8.py::test_in126_a_ticket_is_worth_one_token_and_only_once",
        ),
    ),
    Mutant(
        # `local` 항목이 어느 주소에서든 맞는다 — 이 컴퓨터가 아닌 곳에서 admin 표가 쓰인다
        name="m8-login-admin-from-anywhere",
        path="src/remote_ci_monitor/server.py",
        old='    if entry == "local":\n        return _is_this_computer(addr)\n',
        new='    if entry == "local":\n        return True\n',
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in126_a_local_only_ticket_is_refused_from_another_address_and_stays_valid",
        ),
    ),
    Mutant(
        # client 표의 주소 항목이 아무 주소에나 맞는다
        name="m8-login-client-any-address",
        path="src/remote_ci_monitor/server.py",
        old="    return _norm_addr(entry) == _norm_addr(addr)\n",
        new="    return True\n",
        tests=(
            "tests/test_login_link_m8.py::test_in126_a_client_ticket_is_for_the_address_that_asked",
            "tests/test_login_link_m8.py::"
            "test_in126_h_every_entry_of_from_counts_not_only_the_first",
        ),
    ),
    Mutant(
        # `from` 의 첫 항목만 본다
        name="m8-login-from-list-first-only",
        path="src/remote_ci_monitor/store.py",
        old="            if not any(allowed(entry, addr) for entry in sources):\n",
        new="            if not (sources and allowed(sources[0], addr)):\n",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in126_h_every_entry_of_from_counts_not_only_the_first",
        ),
    ),
    Mutant(
        # `/api/login-tickets` 가 워커 토큰도 받는다
        name="m8-login-ticket-for-worker-on-api",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            # 메서드, 인증, 본문 차례다\n"
            '            self._only(method, "POST")\n'
            "            t = self.app.require_client_token(self._token())\n"
        ),
        new=(
            "            # 메서드, 인증, 본문 차례다\n"
            '            self._only(method, "POST")\n'
            "            t = self.app.require_token(self._token())\n"
        ),
        tests=("tests/test_login_link_m8.py::test_in127_who_may_ask_for_a_ticket",),
    ),
    Mutant(
        # 토큰마다 다섯이라는 상한을 뺀다
        name="m8-login-tickets-unbounded",
        path="src/remote_ci_monitor/store.py",
        old=(
            "                for key in mine[: max(0, "
            "len(mine) - (LOGIN_TICKETS_PER_TOKEN - 1))]:\n"
        ),
        new="                for key in mine[:0]:\n",
        tests=("tests/test_login_link_m8.py::test_in127_a_token_has_at_most_five_live_tickets",),
    ),
    Mutant(
        # `add_browser_token` 이 늘 새 행을 넣는다 — 같은 컴퓨터에 브라우저 토큰이 쌓인다
        name="m8-browser-token-adds-not-swaps",
        path="src/remote_ci_monitor/store.py",
        old=(
            "        if row.kind != kind or row.paired_host != paired_host:\n"
            "            return False\n"
        ),
        new="        if True:\n            return False\n",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in150_one_browser_token_per_computer_the_second_exchange_replaces_the_first",
            "tests/test_login_link_m8.py::"
            "test_in150_a_worker_without_a_paired_host_still_keeps_one_browser_token",
        ),
    ),
    Mutant(
        # kind 나 `paired_host` 가 다른 같은 이름의 행이 새 비밀을 받는다(손으로 만든 토큰이 뒤집힘)
        name="m8-browser-token-takes-foreign-name",
        path="src/remote_ci_monitor/store.py",
        old=(
            "        if row.kind != kind or row.paired_host != paired_host:\n"
            "            return False\n"
        ),
        new="        return True\n",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in150_a_hand_made_token_with_the_same_name_is_never_touched",
            "tests/test_login_link_m8.py::"
            "test_in150_a_hand_made_token_of_another_kind_is_not_ours_either",
        ),
    ),
    Mutant(
        # `verify_token` 이 부모를 안 본다 — 부모가 폐기돼도 브라우저 토큰이 산다
        name="m8-browser-token-outlives-parent",
        path="src/remote_ci_monitor/store.py",
        old="                return info if self._parent_alive(info.name) else None\n",
        new="                return info\n",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in155_a_browser_token_dies_with_the_token_that_asked",
            "tests/test_login_link_m8.py::"
            "test_in155_a_browser_token_whose_parent_row_is_gone_is_dead",
        ),
    ),
    # ── M8 PR2 격리 검토 1라운드(batch-2) ──
    Mutant(
        # 부모를 그 토큰이 아니라 이름으로만 본다 — 다시 짝지으면 죽은 브라우저 토큰이 되살아난다
        name="m8-browser-token-bound-by-name-only",
        path="src/remote_ci_monitor/store.py",
        old='        return row is not None and hmac.compare_digest(row["sha256"], sha256)\n',
        new="        return row is not None\n",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in155_a_browser_token_does_not_come_back_when_its_parents_name_is_paired_again",
            "tests/test_login_link_m8.py::"
            "test_in155_replacing_the_parent_kills_the_browser_token_even_without_a_revoke",
            "tests/test_login_link_m8.py::"
            "test_in155_a_child_dies_when_its_browser_parent_is_issued_again",
            "tests/test_login_link_m8.py::"
            "test_in155_a_ticket_made_before_the_parent_was_replaced_makes_no_token",
        ),
    ),
    Mutant(
        # 깊이 상한이 표 교환에는 걸리지 않는다 — 나자마자 죽은 토큰을 돌려준다
        name="m8-login-exchange-skips-chain-depth",
        path="src/remote_ci_monitor/store.py",
        old="                and self._parent_alive(parent, 1)\n",
        new="",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in155_a_ticket_past_the_depth_limit_is_refused_not_given_dead",
        ),
    ),
    Mutant(
        # 이어 쓴 값(시한 초과)을 잰 값으로 센다 — 「일치」 가 나온다
        name="m8-stale-probe-counts-as-measured",
        path="src/remote_ci_monitor/capabilities.py",
        old="                                    cap.PROBE_TIMEOUT if p.stale else p.state,\n",
        new="                                    p.state,\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in140_a_timed_out_probe_carrying_its_old_value_is_not_a_match",
        ),
    ),
    Mutant(
        # 코디네이터 자신의 이어 쓴 값이 기준값이 된다
        name="m8-stale-local-value-is-reference",
        path="src/remote_ci_monitor/capabilities.py",
        old="            if p.state == cap.PROBE_OK and p.value and not p.stale\n",
        new="            if p.state == cap.PROBE_OK and p.value\n",
        tests=(
            "tests/test_tool_versions_m8.py::test_in16_a_carried_local_value_is_not_the_reference",
        ),
    ),
    Mutant(
        # 빈 글도 값으로 센다 — 둘 다 비면 「같다」
        name="m8-empty-output-counts-as-value",
        path="src/remote_ci_monitor/core/capability.py",
        old="    if not reference:\n        return MATCH_UNCOMPARED\n",
        new="    if reference is None:\n        return MATCH_UNCOMPARED\n",
        tests=("tests/test_tool_versions_m8.py::test_in140_an_empty_probe_output_is_no_value",),
    ),
    Mutant(
        # 이름의 대소문자를 가린다 — `/bin/BASH` 가 통과한다
        name="m8-refusal-case-sensitive",
        path="src/remote_ci_monitor/config.py",
        old="    folded = name.casefold()\n",
        new="    folded = name\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_the_refusal_ignores_case_and_covers_versioned_interpreters_and_wrappers",
        ),
    ),
    Mutant(
        # 되풀이 안의 되풀이를 거절하지 않는다 — 서브의 doctor 가 멈출 수 있다
        name="m8-capture-backtrack-allowed",
        path="src/remote_ci_monitor/config.py",
        old="    if problems:\n",
        new="    if False:\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_a_capture_that_can_backtrack_forever_is_refused",
        ),
    ),
    Mutant(
        # 짝짓기로 만든 토큰도 우리 브라우저 행으로 본다 — 교환이 덮어쓴다
        name="m8-paired-token-taken-as-browser",
        path="src/remote_ci_monitor/store.py",
        old=(
            "        if row.pair_id is not None:"
            "  # 짝짓기로 만든 토큰은 어느 컴퓨터의 것이든 우리 행이 아니다\n"
            "            return False\n"
        ),
        new="",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in150_a_paired_clients_own_token_is_never_taken_as_a_browser_row",
        ),
    ),
    Mutant(
        # 이 컴퓨터에 없는 프로브인데 도구는 있는 경우가 두 목록에서 사라진다
        name="m8-missing-probe-vanishes",
        path="src/remote_ci_monitor/doctor.py",
        old="            if word != capcore.MATCH_MISSING or name not in applying:\n",
        new="            if True:\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in63_an_applying_probe_missing_while_its_tool_is_present_is_listed",
        ),
    ),
    Mutant(
        # 메인의 기준값에는 홈 경로 가리기를 안 한다
        name="m8-doctor-reference-unmasked",
        path="src/remote_ci_monitor/doctor.py",
        old="            else {k: self.mask_ref(v) for k, v in spec.references.items()}\n",
        new="            else dict(spec.references)\n",
        tests=(
            "tests/test_tool_versions_m8.py::test_in22_the_main_value_is_masked_like_the_local_one",
        ),
    ),
    Mutant(
        # 깊이 중첩한 본문이 500 이 된다
        name="m8-login-nested-body-is-500",
        path="src/remote_ci_monitor/server.py",
        old="        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as e:\n",
        new="        except (UnicodeDecodeError, json.JSONDecodeError) as e:\n",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in126_a_deeply_nested_body_is_the_same_403_and_leaves_no_error",
        ),
    ),
    # ── M8 PR2 격리 검토 2라운드(batch-3) ──
    Mutant(
        # 표를 인증한 토큰이 아니라 이름으로 다시 찾은 토큰에 묶는다
        name="m8-ticket-binds-name-not-token",
        path="src/remote_ci_monitor/store.py",
        old="                if not self._token_is(parent, parent_sha):\n",
        new=(
            "                if not self._token_is(\n"
            "                    parent,\n"
            '                    (self._conn().execute("SELECT sha256 FROM tokens WHERE name=?",'
            " (parent,)).fetchone() or [None])[0],\n"
            "                ):\n"
        ),
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in155_a_ticket_is_refused_when_the_asking_token_was_replaced_after_it_authenticated",
            "tests/test_login_link_m8.py::"
            "test_in155_a_ticket_is_refused_when_a_browser_token_was_issued_again_meanwhile",
            "tests/test_login_link_m8.py::"
            "test_in155_a_worker_ticket_is_refused_when_the_worker_token_was_replaced_meanwhile",
            "tests/test_login_link_m8.py::"
            "test_in155_a_slow_body_cannot_outlive_the_replace_over_real_http",
        ),
    ),
    Mutant(
        # 짝지은 토큰도 낡은 브라우저 부모 표시로 판정한다
        name="m8-paired-row-judged-by-browser-mark",
        path="src/remote_ci_monitor/store.py",
        old='        if paired is not None and paired["pair_id"] is not None:\n',
        new="        if False:\n",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in150_pairing_over_a_browser_row_name_does_not_inherit_its_parent_mark",
        ),
    ),
    Mutant(
        # 부모가 죽은 브라우저 토큰이 기기 목록에 산 것처럼 나온다
        name="m8-dead-browser-token-listed",
        path="src/remote_ci_monitor/devices.py",
        old="                revoked=token.revoked_at is not None or token.name in snap.dead,\n",
        new="                revoked=token.revoked_at is not None,\n",
        tests=(
            "tests/test_login_link_m8.py::"
            "test_in155_a_browser_token_with_a_dead_parent_is_not_in_the_device_list",
        ),
    ),
    Mutant(
        # 화면이 늘 이 컴퓨터를 탓한다
        name="m8-web-blames-this-computer-for-a-stale-coordinator",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '      var here = p.state !== "ok" || p.stale === true || typeof p.value !== "string"'
            ' || p.value === "";\n'
        ),
        new="      var here = true;\n",
        runner="node",
        tests=("tests/web/tool_match_m8.test.js",),
    ),
    Mutant(
        # 이어 쓴 값이라는 표시를 문서에 싣지 않는다
        name="m8-stale-key-not-sent",
        path="src/remote_ci_monitor/capabilities.py",
        old='                        **({"stale": True} if p.stale else {}),\n',
        new="",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in140_a_held_over_probe_is_marked_stale_in_the_machines_document",
        ),
    ),
    Mutant(
        # 반복 안의 바뀌는 반복(`?` 포함)을 거절하지 않는다
        name="m8-capture-changing-repeat-allowed",
        path="src/remote_ci_monitor/config.py",
        old="                varying = lo != hi\n",
        new="                varying = False\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_a_capture_with_a_changing_repeat_inside_a_repeat_or_too_many_is_refused",
        ),
    ),
    Mutant(
        # 패턴 전체의 바뀌는 반복 수에 상한이 없다
        name="m8-capture-changing-count-unbounded",
        path="src/remote_ci_monitor/config.py",
        old="    if heavy > VERSION_CAPTURE_CHANGING_MAX:\n",
        new="    if False:\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_a_capture_with_a_changing_repeat_inside_a_repeat_or_too_many_is_refused",
        ),
    ),
    Mutant(
        # 큰 반복 횟수의 OverflowError 가 ConfigError 가 되지 못한다
        name="m8-huge-repeat-overflows",
        path="src/remote_ci_monitor/config.py",
        old="    except (re.error, OverflowError, RecursionError) as e:\n",
        new="    except re.error as e:\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_a_huge_repeat_count_is_a_config_error_naming_the_tool",
        ),
    ),
    Mutant(
        # 거절 목록의 새 이름들이 빠진다
        name="m8-more-launchers-allowed",
        path="src/remote_ci_monitor/config.py",
        old=(
            '    "arch xcrun caffeinate script ssh ash mksh pwsh php nodejs gtimeout gnice chroot'
            ' ionice".split()\n'
        ),
        new='    "".split()\n',
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_more_programs_that_start_other_programs_are_refused",
        ),
    ),
    Mutant(
        # `tar --to-command` 가 통과한다
        name="m8-tar-program-flags-allowed",
        path="src/remote_ci_monitor/config.py",
        old='    if folded == "tar" and any(',
        new='    if False and folded == "tar" and any(',
        tests=("tests/test_tool_config_m8.py::test_in94_tar_may_not_run_a_program",),
    ),
    Mutant(
        # `ruby-build` · `perlbrew` 같은 설치 도구까지 거절한다
        name="m8-installer-named-like-an-interpreter-refused",
        path="src/remote_ci_monitor/config.py",
        old='STEP_VERSIONED_INTERPRETERS = re.compile(r"^(perl|ruby|php)[0-9.]*$")\n',
        new='STEP_VERSIONED_INTERPRETERS = re.compile(r"^(perl|ruby|php)")\n',
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_installers_named_like_an_interpreter_pass_again",
        ),
    ),
    Mutant(
        # 서비스 PATH 를 몰라 일찍 돌아오는 길이 메인의 홈 경로를 가리지 않는다
        name="m8-early-return-reference-unmasked",
        path="src/remote_ci_monitor/doctor.py",
        old='                    "reference": self.mask_ref((spec.references or {}).get(name)),\n',
        new='                    "reference": (spec.references or {}).get(name),\n',
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in22_the_reference_is_masked_when_the_service_path_is_unknown_too",
        ),
    ),
    Mutant(
        # 폭 없는 글자만 찍은 프로브가 값으로 읽힌다
        name="m8-invisible-characters-count-as-value",
        path="src/remote_ci_monitor/core/capability.py",
        old='\\u180e\\u200b-\\u200f"\n',
        new='\\u180e"\n',
        tests=("tests/test_tool_versions_m8.py::test_in140_invisible_characters_are_not_a_value",),
    ),
    # ── M8 PR2 격리 검토 3라운드(batch-4) ──
    Mutant(
        # 모르는 구문(조건 묶음 · 되돌아보기)도 통과한다
        name="m8-capture-unknown-syntax-allowed",
        path="src/remote_ci_monitor/config.py",
        old="            if op not in known:\n",
        new="            if False:\n",
        tests=(
            "tests/test_tool_config_m8.py::test_in94_a_capture_uses_only_syntax_the_check_knows",
        ),
    ),
    Mutant(
        # 끝이 있는 반복의 위 값에 상한이 없다
        name="m8-capture-huge-finite-repeat-allowed",
        path="src/remote_ci_monitor/config.py",
        old=(
            "                    hi > VERSION_CAPTURE_REPEAT_MAX"
            " or inner > VERSION_CAPTURE_REPEAT_MAX\n"
        ),
        new="                    False\n",
        tests=("tests/test_tool_config_m8.py::test_in94_a_finite_repeat_above_300_is_refused",),
    ),
    Mutant(
        # `?` 도 많이 도는 반복으로 센다 — `v?` 가 붙은 평범한 버전이 거절된다
        name="m8-capture-optional-counted-as-heavy",
        path="src/remote_ci_monitor/config.py",
        old="                if lo == 0 and hi == 1:\n",
        new="                if False:\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_plain_semver_patterns_with_an_optional_part_load",
        ),
    ),
    Mutant(
        # `?` 의 수에 상한이 없다
        name="m8-capture-optional-uncapped",
        path="src/remote_ci_monitor/config.py",
        old="    if optional > VERSION_CAPTURE_OPTIONAL_MAX:\n",
        new="    if False:\n",
        tests=("tests/test_tool_config_m8.py::test_in94_the_two_caps_still_hold",),
    ),
    Mutant(
        # 서버가 받은 값의 앞뒤 빈칸을 안 뺀다
        name="m8-server-keeps-padding-of-a-worker-value",
        path="src/remote_ci_monitor/capabilities.py",
        old="cap.strip_control(value).strip() if value is not None else None",
        new="cap.strip_control(value) if value is not None else None",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in140_a_value_a_worker_sends_is_trimmed_and_cleaned_again_by_the_server",
        ),
    ),
    Mutant(
        # Rust 워커가 폭 없는 글자를 남긴다
        name="rs-invisible-format-chars-kept",
        path="rust/rcmw/src/probe.rs",
        old="                | '\\u{200b}'..='\\u{200f}'\n",
        new="",
        tests=("probe::tests::m8_invisible_format_characters_are_not_a_value_like_in_python",),
        runner="cargo",
    ),
    # ── M8 PR2 격리 검토 4라운드(batch-5) ──
    Mutant(
        # 겹친 고정 횟수의 곱을 보지 않는다 — 낱개만 300 이하면 통과한다
        name="m8-capture-nested-fixed-counts-not-multiplied",
        path="src/remote_ci_monitor/config.py",
        old="                inner = scale * hi if finite else scale\n",
        new="                inner = hi if finite else scale\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_the_product_of_nested_fixed_counts_is_limited_to_300",
        ),
    ),
    Mutant(
        # 파서 상수가 없을 때 이 키를 거절하지 않고 설정 읽기가 터진다
        name="m8-capture-missing-parser-constant-crashes",
        path="src/remote_ci_monitor/config.py",
        old="    except (ImportError, AttributeError) as e:\n",
        new="    except ImportError as e:\n",
        tests=(
            "tests/test_tool_config_m8.py::"
            "test_in94_a_missing_parser_constant_refuses_the_key_and_names_the_tool",
        ),
    ),
    Mutant(
        # 120 자로 자른 뒤에 다듬지 않는다(Python)
        name="m8-cut-at-120-not-trimmed",
        path="src/remote_ci_monitor/core/capability.py",
        old='    return ProbeResult(PROBE_OK, " · ".join(lines)[:PROBE_VALUE_MAX].strip())\n',
        new='    return ProbeResult(PROBE_OK, " · ".join(lines)[:PROBE_VALUE_MAX])\n',
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in95_a_cut_at_120_characters_is_trimmed_so_the_same_output_reads_same",
            "tests/test_tool_versions_m8.py::test_in95_normalize_trims_after_the_cut",
        ),
    ),
    Mutant(
        # 120 자로 자른 뒤에 다듬지 않는다(Rust)
        name="rs-cut-at-120-not-trimmed",
        path="rust/rcmw/src/probe.rs",
        old=(
            "    ProbeResult { state: PROBE_OK,"
            " value: Some(cut.trim_matches(char::is_whitespace).to_string()) }\n"
        ),
        new="    ProbeResult { state: PROBE_OK, value: Some(cut) }\n",
        tests=("probe::tests::m8_a_cut_at_120_characters_is_trimmed_like_in_python",),
        runner="cargo",
    ),
    Mutant(
        # 서브가 기준값 전체에서 버전을 찾는다
        name="m8-version-searched-beyond-120-characters",
        path="src/remote_ci_monitor/doctor.py",
        old="        found = re.search(capture, reference[: capcore.PROBE_VALUE_MAX])\n",
        new="        found = re.search(capture, reference)\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in91_the_version_is_searched_in_the_first_120_characters_only",
        ),
    ),
    Mutant(
        # 같은 호스트 이름을 쓰는 다른 컴퓨터 둘 가운데 하나를 고른다
        name="here-route-ambiguous-picks-first",
        path="src/remote_ci_monitor/core/computer.py",
        old=("    if len(keys) > 1:  # mutcheck: here-route-ambiguous-picks-first\n"),
        new=("    if False:  # mutcheck: here-route-ambiguous-picks-first\n"),
        tests=(
            "tests/test_here_route_m12.py::test_wb32_two_computers_with_one_host_name_are_not_guessed",
        ),
    ),
    Mutant(
        # 답을 만들다 난 예외가 200 null 답이 아니라 서버 오류가 된다
        name="here-route-error-propagates",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            except Exception as e:  # noqa: BLE001\n        "
            '        self.app.log(f"api/here: could not build the answer '
            '({type(e).__name__})")\n'
        ),
        new=(
            "            except ZeroDivisionError as e:  # noqa: BLE001\n"
            '                self.app.log(f"api/here: could not build the'
            ' answer ({type(e).__name__})")\n'
        ),
        tests=(
            "tests/test_here_route_m12.py::test_wb33_a_failure_building_the_answer_is_a_null_answer_and_whoami_still_works",
        ),
    ),
    Mutant(
        # 메인에서 짝지은 토큰의 컴퓨터가 로컬이 아니라고 답한다
        name="here-route-local-ignored",
        path="src/remote_ci_monitor/core/computer.py",
        old=('        "local": local,  # mutcheck: here-route-local-ignored\n'),
        new=('        "local": False,  # mutcheck: here-route-local-ignored\n'),
        tests=(
            "tests/test_here_route_m12.py::test_wb34_a_token_paired_on_the_main_computer_is_local",
        ),
    ),
    Mutant(
        # 한 주소에 컴퓨터 둘이 걸려도 하나를 고른다
        name="here-addr-ambiguous-picks-first",
        path="src/remote_ci_monitor/core/computer.py",
        old=("    if ambiguous:  # mutcheck: here-addr-ambiguous-picks-first\n"),
        new=("    if False:  # mutcheck: here-addr-ambiguous-picks-first\n"),
        tests=(
            "tests/test_here_route_m12.py::test_wb49_computer_by_addr_follows_the_heard_address_and_refuses_what_is_ambiguous",
        ),
    ),
    Mutant(
        # 루프백 요청을 서버 자신의 주소처럼 메인 컴퓨터로 답한다
        name="here-addr-loopback-is-main",
        path="src/remote_ci_monitor/core/computer.py",
        old=(
            "    if ipaddress.ip_address(ip).is_loopback:  # mutcheck: he"
            "re-addr-loopback-is-main\n        return None\n"
        ),
        new=(
            "    if ipaddress.ip_address(ip).is_loopback:  # mutcheck: he"
            're-addr-loopback-is-main\n        return {"label": local_lab'
            'el, "local": True, "workers": []}\n'
        ),
        tests=(
            "tests/test_here_route_m12.py::test_wb49_computer_by_addr_follows_the_heard_address_and_refuses_what_is_ambiguous",
        ),
    ),
    Mutant(
        # 고르기 줄이 추정을 보지 않고 늘 확실한 글을 쓴다
        name="here-guess-label-dropped",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '      else basis = T(lang, hc.guess ? "here.basis_guess" : "'
            'here.basis", { name: nm(hc.name) });   // mutcheck: here-gue'
            "ss-label-dropped\n"
        ),
        new=(
            '      else basis = T(lang, "here.basis", { name: nm(hc.name)'
            " });   // mutcheck: here-guess-label-dropped\n"
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 표본이 없는 원격 컴퓨터의 호스트 칸을 메인 숫자로 채운다
        name="here-host-falls-back-to-main",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    if (best) return { state: "ok", host: best, name: best.n'
            "ame || comp.name, server: false, pool: null };\n"
        ),
        new=(
            "    if (!best && p0 && Array.isArray(p0.hosts) && p0.hosts.l"
            'ength) best = p0.hosts[0];\n    if (best) return { state: "o'
            'k", host: best, name: best.name || comp.name, server: false,'
            " pool: null };\n"
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 표본 목록을 못 읽은 풀을 「아직 측정값 없음」으로 말한다
        name="here-host-null-reads-as-no-sample",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    if (nullPool) return { state: "unavailable", host: null,'
            " name: comp.name, server: false, pool: nullPool };\n"
        ),
        new=(
            '    if (nullPool) return { state: "none", host: null, name: '
            "comp.name, server: false, pool: nullPool };\n"
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 압력 판정의 이력 열쇠가 이름뿐이라 이름이 같은 로컬 · 워커 표본이 서로의 이력을 쓴다
        name="here-verdict-key-name-only",
        path="src/remote_ci_monitor/web/app.js",
        old=("    var key = hostKey(host);   // mutcheck: here-verdict-key-name-only\n"),
        new='    var key = host.name || "";\n',
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 이 컴퓨터가 깨끗하고 다른 컴퓨터에 일이 있어도 서버 전체의 긍정 문구를 쓴다
        name="here-needs-look-all-clear-with-others",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    if (!keep.length && !nm.partial) return { kind: "clear_h'
            'ere", lines: [], others: others.length, otherLines: others }'
            ";\n"
        ),
        new=('    if (!keep.length && !nm.partial) return { kind: "ok", lines: [] };\n'),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 「내 작업」 합집합에서 같은 잡을 거르지 않는다
        name="here-yours-counts-twice",
        path="src/remote_ci_monitor/web/app.js",
        old="      if (tag) { rows.push(row); tags[row.id] = tag; }\n",
        new=("      if (tag) { rows.push(row); rows.push(row); tags[row.id] = tag; }\n"),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 사람이 고른 컴퓨터가 토큰 답에 진다
        name="here-picked-loses-to-token",
        path="src/remote_ci_monitor/web/app.js",
        old=("    if (pk && pk.key) {   // mutcheck: here-picked-loses-to-token\n"),
        new=("    if (pk && pk.key && !tokenAns) {   // mutcheck: here-picked-loses-to-token\n"),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 고른 컴퓨터가 목록에 없으면 자동으로 찾지 않고 서버 기준으로 간다
        name="here-picked-missing-goes-server",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    if (pk && pk.missing) missing = pk.missing;   // mutchec"
            "k: here-picked-missing-goes-server\n"
        ),
        new=(
            "    if (pk && pk.missing) { missing = pk.missing; return out"
            "(null, null, false, list.local.name, missing); }   // mutche"
            "ck: here-picked-missing-goes-server\n"
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 1초 틱이 호스트 이름표의 주인 이름을 지운다
        name="here-host-label-tick-drops-owner",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '      else if (kind === "pressure") el.textContent = hostLab'
            'Text(fmtAgo(s, L()), el.getAttribute("data-owner"), L());   '
            "// mutcheck: here-host-label-tick-drops-owner\n"
        ),
        new=(
            '      else if (kind === "pressure") el.textContent = hostLab'
            "Text(fmtAgo(s, L()), null, L());   // mutcheck: here-host-la"
            "bel-tick-drops-owner\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb42_wb55_the_host_label_keeps_its_owner_every_second_and_a_long_name_is_cut",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 토큰을 잊어도 그 토큰으로 알아낸 컴퓨터를 이름표에 쓴다
        name="here-computer-kept-after-token-forget",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    if (state.here && state.here.how === "token") { state.he'
            "re = undefined; state.hereFor = undefined; }   // mutcheck: "
            "here-computer-kept-after-token-forget\n"
        ),
        new=(
            "    if (false) { state.here = undefined; state.hereFor = und"
            "efined; }   // mutcheck: here-computer-kept-after-token-forg"
            "et\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb46_wb54_losing_the_token_asks_again_and_never_says_unknown_while_asking",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 첫 `/api/here` 답을 기다리지 않고 첫 화면을 그린다
        name="here-first-render-before-answer",
        path="src/remote_ci_monitor/web/app.js",
        old="    showOthers: false, bootGate: true,\n",
        new="    showOthers: false, bootGate: false,\n",
        tests=(
            "tests/test_web_browser_computer.py::test_wb46_wb54_losing_the_token_asks_again_and_never_says_unknown_while_asking",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 아직 안 물은 상태를 「모름」과 같게 본다
        name="here-asking-reads-as-unknown",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    unknown.asking = here === undefined;   // mutcheck: here-asking-reads-as-unknown\n"
        ),
        new=("    unknown.asking = false;   // mutcheck: here-asking-reads-as-unknown\n"),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 긴 주인 이름을 줄이지 않고 이름표에 넣는다
        name="here-name-not-capped",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    var name = nameCap(owner, HERE_OWNER_MAX);   // mutcheck: here-name-not-capped\n"
        ),
        new=("    var name = owner;   // mutcheck: here-name-not-capped\n"),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 로그인 표를 받고도 주소창에서 지우지 않는다
        name="here-hash-token-left-in-url",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    if (hist && typeof hist.replaceState === "function") his'
            't.replaceState(null, "", (loc.pathname || "/") + (loc.search'
            ' || "") + "#/");   // mutcheck: here-hash-token-left-in-url'
            "\n"
        ),
        new=(
            '    if (false) hist.replaceState(null, "", (loc.pathname || '
            '"/") + (loc.search || "") + "#/");   // mutcheck: here-hash-'
            "token-left-in-url\n"
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 토큰 답을 접속한 주소와 대조하지 않고 늘 확실로 올린다
        name="here-token-trusted-without-address",
        path="src/remote_ci_monitor/server.py",
        old="            guess = not same_computer(by_token, by_addr)\n",
        new="            guess = False\n",
        tests=(
            "tests/test_here_route_m12.py::test_wb57_a_token_answer_the_address_does_not_confirm_is_a_guess",
        ),
    ),
    Mutant(
        # 워커 집합 열쇠에서 살아 있음을 빼서 돌아온 워커를 모른다
        name="here-refresh-misses-worker-return",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    return names.map(function (n) { return n + ":" + (alive['
            'n] ? 1 : 0); }).join(",");   // mutcheck: here-refresh-misse'
            "s-worker-return\n"
        ),
        new=(
            '    return names.map(function (n) { return n; }).join(","); '
            "  // mutcheck: here-refresh-misses-worker-return\n"
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 레인이 모두 끊긴 워커를 「끊김」이 아니라 「측정값 없음」으로 말한다
        name="here-host-down-reads-as-no-sample",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    return { state: allDown ? "down" : "none", host: null, n'
            "ame: comp.name, server: false, pool: null };   // mutcheck: "
            "here-host-down-reads-as-no-sample\n"
        ),
        new=(
            '    return { state: "none", host: null, name: comp.name, ser'
            "ver: false, pool: null };   // mutcheck: here-host-down-read"
            "s-as-no-sample\n"
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 조각의 값을 base64url 로 풀어 돌려준다(4판의 뿌리)
        name="here-hash-value-decoded",
        path="src/remote_ci_monitor/web/app.js",
        old="    return re.test(value) ? value : null;\n",
        new=(
            '    return re.test(value) ? atob(value.replace(/-/g, "+").re'
            'place(/_/g, "/")) : null;\n'
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 첫 답을 기다리는 시한을 뺀다
        name="here-wait-has-no-deadline",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "      set(function () { fin({ timedOut: true }); }, ms);   /"
            "/ mutcheck: here-wait-has-no-deadline\n"
        ),
        new="      void set;   // mutcheck: here-wait-has-no-deadline\n",
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 교환이 실패하면 있던 토큰을 지운다
        name="here-ticket-failure-drops-token",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '      if (!tok) { lsSet("rcm.token_via", null); return false'
            "; }   // 실패한 링크는 이 브라우저의 증거가 아니다\n"
        ),
        new=(
            '      if (!tok) { lsSet("rcm.token_via", null); lsSet("rcm.t'
            'oken", null); return false; }   // 실패한 링크는 이 브라우저'
            "의 증거가 아니다\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb61_a_login_ticket_is_exchanged_and_the_token_is_switched_once",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 토큰의 이름이 바뀌어도 알림을 띄우지 않는다
        name="here-ticket-switch-silent",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '          if (old && old !== state.me) toast(tr("here.token_'
            'switched", { who: old, name: state.me }));   // mutcheck: he'
            "re-ticket-switch-silent\n"
        ),
        new=(
            "          if (old && old !== state.me) 0;   // mutcheck: here-ticket-switch-silent\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb61_a_login_ticket_is_exchanged_and_the_token_is_switched_once",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # `/api/here` 의 본문에 요청 주소를 싣는다
        name="here-route-body-carries-address",
        path="src/remote_ci_monitor/server.py",
        old=(
            "                doc = self.app.here_answer(self._read_token("
            "), str(self.client_address[0]))\n"
        ),
        new=(
            "                doc = {**self.app.here_answer(self._read_tok"
            'en(), str(self.client_address[0])), "addr": str(self.client_'
            "address[0])}\n"
        ),
        tests=(
            "tests/test_here_route_m12.py::test_wb15_the_answers_carry_no_secrets_or_addresses",
        ),
    ),
    Mutant(
        # `read_auth = basic` 에서도 익명에게 답한다
        name="here-route-skips-read-auth",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            self._read_only_ok()\n            try:  # mutche"
            "ck: here-route-error-propagates\n"
        ),
        new=("            try:  # mutcheck: here-route-error-propagates\n"),
        tests=(
            "tests/test_here_route_m12.py::test_wb15_read_auth_basic_closes_all_three_to_anonymous",
        ),
    ),
    Mutant(
        # 고른 값 `main:<이름>` 을 이름과 무관하게 늘 로컬로 읽는다
        name="here-main-pick-ignores-name",
        path="src/remote_ci_monitor/web/app.js",
        old=('      if (m[2] === list.local.name) return { key: "local" };\n'),
        new='      if (true) return { key: "local" };\n',
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 관리자 토큰도 짝지은 호스트가 있으면 컴퓨터를 말한다
        name="here-admin-paired-host-has-computer",
        path="src/remote_ci_monitor/core/computer.py",
        old=("    if kind == _ADMIN:  # mutcheck: here-admin-paired-host-has-computer\n"),
        new=("    if False:  # mutcheck: here-admin-paired-host-has-computer\n"),
        tests=(
            "tests/test_here_route_m12.py::test_wb31_b_an_admin_token_is_never_this_computer_even_with_a_paired_host",
        ),
    ),
    Mutant(
        # `data-here-token-guess` 가 사람의 고름을 따라 바뀐다
        name="here-token-guess-follows-pick",
        path="src/remote_ci_monitor/web/app.js",
        old=("      var sameAsToken = tokenAns && tokenAns.key === pk.key;\n"),
        new=(
            "      var sameAsToken = tokenAns && tokenAns.key === pk.key;"
            "\n      if (sameAsToken) tokenGuess = false;\n"
        ),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 옛 이름을 모를 때 알림을 띄우지 않는다
        name="here-ticket-unknown-old-silent",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '          else if (!old) toast(tr("here.token_switched_unkno'
            'wn", { name: state.me }));   // mutcheck: here-ticket-unknow'
            "n-old-silent\n"
        ),
        new=("          else if (!old) 0;   // mutcheck: here-ticket-unknown-old-silent\n"),
        tests=(
            "tests/test_web_browser_computer.py::test_wb61_a_login_ticket_is_exchanged_and_the_token_is_switched_once",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 부팅이 옛 토큰의 확인을 기다리지 않고 바로 표를 바꾼다
        name="here-boot-ticket-races-old-verify",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    var first = (state.token ? verifyToken(state.token, true) : Promise.resolve())\n"
        ),
        new=(
            "    var first = (state.token ? (verifyToken(state.token, tru"
            "e), Promise.resolve()) : Promise.resolve())\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb61_a_login_ticket_is_exchanged_and_the_token_is_switched_once",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 다른 탭이 토큰을 바꿔도 옛 토큰의 컴퓨터를 확인이 끝날 때까지 이름표에 쓴다
        name="here-token-change-keeps-old-computer",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "          if (other) dropTokenAnswer();   // mutcheck: here-"
            "token-change-keeps-old-computer\n"
        ),
        new=(
            "          if (false) dropTokenAnswer();   // mutcheck: here-"
            "token-change-keeps-old-computer\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb46_a_token_changed_in_another_tab_drops_the_old_computer_at_once",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 시작 사슬의 한 갈래가 거절되면 화면이 영영 나오지 않는다
        name="here-boot-rejection-blanks-page",
        path="src/remote_ci_monitor/web/app.js",
        old="    first.catch(function () {\n",
        new="    first.then(function () {\n",
        tests=(
            "tests/test_web_browser_computer.py::"
            "test_wb61_a_throwing_exchange_does_not_blank_the_page",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 서버의 로컬 표본이 없을 때 워커 표본에 서버 이름을 단다
        name="here-worker-sample-labelled-server",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '      if (h0 && multiMachine(status) && h0.source !== "local'
            '") {   // mutcheck: here-worker-sample-labelled-server\n'
        ),
        new=("      if (false) {   // mutcheck: here-worker-sample-labelled-server\n"),
        tests=("tests/web/computer.test.js",),
        runner="node",
    ),
    Mutant(
        # 먼저 시작한 확인의 늦은 답이 방금 받은 토큰을 지우거나 되돌린다
        name="here-late-whoami-undoes-token",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    var stale = function () { return seq !== state.verifySeq"
            "; };   // mutcheck: here-late-whoami-undoes-token\n"
        ),
        new=(
            "    var stale = function () { return false; };   // mutcheck"
            ": here-late-whoami-undoes-token\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb61_a_late_whoami_for_the_old_token_does_not_undo_the_new_one",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 대화상자의 화살표가 초점만 옮기지 않고 고른 것을 저장한다
        name="here-dialog-arrow-saves",
        path="src/remote_ci_monitor/web/app.js",
        old=("      all[to].focus();   // mutcheck: here-dialog-arrow-saves\n"),
        new=("      all[to].focus(); all[to].click();   // mutcheck: here-dialog-arrow-saves\n"),
        tests=(
            "tests/test_web_browser_computer.py::test_wb35_the_dialog_arrows_only_move_and_enter_saves",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 멈춘 `/api/here` 요청을 끊지 않아 다시 묻기가 막힌다
        name="here-ask-never-abandoned",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "    var killer = ctrl ? setTimeout(function () { ctrl.abort("
            "); }, limit) : null;   // mutcheck: here-ask-never-abandoned"
            "\n"
        ),
        new=("    var killer = ctrl ? null : null;   // mutcheck: here-ask-never-abandoned\n"),
        tests=(
            "tests/test_web_browser_computer.py::test_wb60_a_hung_ask_is_abandoned_and_a_bad_body_is_an_http_failure",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 「토큰 잊기」 뒤 늦게 온 확인이 잊은 토큰을 되돌려 쓴다
        name="here-forget-keeps-late-whoami",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "      state.verifySeq++;   // 날고 있는 확인이 방금 잊은 토"
            "큰을 되돌려 쓰지 못하게 한다 — mutcheck: here-forget-keeps-"
            "late-whoami\n"
        ),
        new=(
            "         // 날고 있는 확인이 방금 잊은 토큰을 되돌려 쓰지 못"
            "하게 한다 — mutcheck: here-forget-keeps-late-whoami\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb46_a_late_whoami_does_not_bring_back_a_forgotten_token",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 다른 탭이 토큰을 잊어도 이 탭의 늦은 확인이 저장소에 되돌려 쓴다
        name="here-storage-forget-keeps-late-whoami",
        path="src/remote_ci_monitor/web/app.js",
        old=("          state.verifySeq++;   // mutcheck: here-storage-forget-keeps-late-whoami\n"),
        new=("             // mutcheck: here-storage-forget-keeps-late-whoami\n"),
        tests=(
            "tests/test_web_browser_computer.py::test_wb46_a_late_whoami_does_not_bring_back_a_forgotten_token",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 머리글 뒤 본문에서 멈추거나 끊긴 응답을 「JSON 아님」으로 읽어 알던 컴퓨터를 지운다
        name="here-stalled-body-reads-as-not-json",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '          if (e && e.name === "SyntaxError") return { http: '
            "r.status };   // mutcheck: here-stalled-body-reads-as-not-js"
            "on\n"
        ),
        new=(
            "          return { http: r.status };   // mutcheck: here-sta"
            "lled-body-reads-as-not-json\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb60_a_stalled_body_is_a_network_error_and_keeps_the_known_computer",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 옛 토큰으로 보낸 상태 요청의 늦은 401 이 새 토큰을 지운다
        name="here-late-status-401-cancels-new-token",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "        if (state.token !== sent) return null;   // mutcheck"
            ": here-late-status-401-cancels-new-token\n"
        ),
        new=("           // mutcheck: here-late-status-401-cancels-new-token\n"),
        tests=(
            "tests/test_web_browser_computer.py::test_wb46_an_old_tokens_late_401_does_not_cancel_the_check_of_a_new_one",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 시작이 거절된 뒤의 복구 길이 상태를 받지 않아 열 초 폴링을 기다린다
        name="here-boot-recovery-skips-status",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "      return Promise.all([refreshComputer(), fetchStatus()])"
            ";   // mutcheck: here-boot-recovery-skips-status\n"
        ),
        new=(
            "      return Promise.all([refreshComputer()]);   // mutcheck"
            ": here-boot-recovery-skips-status\n"
        ),
        tests=(
            "tests/test_web_browser_computer.py::test_wb61_a_rejected_start_still_gets_status_without_the_ten_second_poll",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 멈춘 뒤에도 켜진 `stopping.wait` 로 쉰다 — 감시 고리가 레인이 끝날 때까지 CPU 를 다 쓴다
        name="stop-loop-spins-after-stopping",
        path="src/remote_ci_monitor/remote_worker.py",
        old=(
            "                    self._idle_wait(0.2)  # mutcheck: stop-loop-spins-after-stopping\n"
        ),
        new="                    self.stopping.wait(0.2)\n",
        tests=(
            "tests/test_worker_stop_spin.py::"
            "test_stop_spin_the_supervision_loop_rests_while_a_lane_finishes_its_job",
        ),
    ),
    Mutant(
        # 창을 만드는 자리가 인증한 토큰이 아직 살아 있는지 다시 보지 않는다 — 본문을 붙잡은 사이
        # 폐기된 관리자 토큰으로도 짝짓기 창이 열린다
        name="pair-open-skips-opener-recheck",
        path="src/remote_ci_monitor/pairing.py",
        old=(
            "            if not self.store.token_is_current(opened_by, opener_sha):\n"
            "                # mutcheck: pair-open-skips-opener-recheck\n"
        ),
        new=("            if False:\n                # mutcheck: pair-open-skips-opener-recheck\n"),
        tests=(
            "tests/test_pairing_open_revoked.py::"
            "test_pair_open_revoked_a_token_revoked_while_the_body_is_held_opens_no_window",
            "tests/test_pairing_open_revoked.py::"
            "test_pair_open_revoked_a_token_replaced_while_the_body_is_held_opens_no_window",
        ),
    ),
    Mutant(
        # 잠금을 설정 파일을 읽은 뒤에야 쥔다 — 먼저 읽은 reload 의 옛 설정이 나중에 꽂힌다
        name="reload-lock-after-the-read",
        path="src/remote_ci_monitor/server.py",
        old=(
            "        with self._reload_lock:  # mutcheck: reload-lock-after-the-read\n"
            "            return self._reload_config(dry_run=dry_run)\n"
        ),
        new=(
            "        return self._reload_config(dry_run=dry_run)"
            "  # mutcheck: reload-lock-after-the-read\n"
        ),
        # 이 잠금이 꽂는 구간도 지킨다 — 두 reload 가 거기서 겹치지 못한다(M11 의 옛
        # `reload-swap-unlocked` 가 지키던 규칙, 안쪽 잠금을 없애고 이 변이가 맡는다)
        tests=(
            "tests/test_reload_overlap.py::"
            "test_reload_overlap_a_second_reload_waits_for_the_first_before_it_reads_the_file",
            RS + "test_r2_two_reloads_cannot_overlap_in_the_swap",
        ),
    ),
    Mutant(
        # SIGHUP 처리기가 주 스레드에서 reload 를 바로 돈다 — 겹친 신호의 안쪽이 바깥쪽 사이에 낀다
        name="sighup-reload-runs-inline",
        path="src/remote_ci_monitor/server.py",
        old=(
            "            threading.Thread(\n"
            "                target=_reload_now, args=(signum,),"
            ' name="rcm-sighup-reload", daemon=True\n'
            "            ).start()  # mutcheck: sighup-reload-runs-inline\n"
        ),
        new="            _reload_now(signum)  # mutcheck: sighup-reload-runs-inline\n",
        tests=(
            "tests/test_reload_overlap.py::"
            "test_reload_overlap_the_sighup_handler_hands_the_reload_to_a_short_thread",
        ),
    ),
    Mutant(
        # 세대가 지난 `@local` 보고의 값도 기준으로 내준다 — 설정을 바꾼 직후 옛 값이 기준이 된다
        name="local-ref-ignores-generation",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "        if report.generation != self.generation:"
            "  # mutcheck: local-ref-ignores-generation\n"
        ),
        new="        if False:  # mutcheck: local-ref-ignores-generation\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in16_a_local_report_of_an_older_generation_gives_no_reference",
        ),
    ),
    Mutant(
        # 목록이 부모가 죽은 브라우저 토큰을 표시하지 않는다 — 이미 401 인 토큰이 살아 있어 보인다
        name="token-list-dead-browser-live",
        path="src/remote_ci_monitor/cli.py",
        old=(
            '                    revoked = "parent-gone"'
            "  # mutcheck: token-list-dead-browser-live\n"
        ),
        new="                    pass  # mutcheck: token-list-dead-browser-live\n",
        tests=(
            "tests/test_token_list_dead_browser.py::"
            "test_token_list_dead_browser_a_browser_token_with_a_revoked_parent_is_marked",
        ),
    ),
    Mutant(
        # 브라우저 토큰의 부모가 죽었는지 보지 않는다 — 부모가 폐기돼도 창이 열린다
        name="token-current-ignores-parent",
        path="src/remote_ci_monitor/store.py",
        old="        return self._parent_alive(name)  # mutcheck: token-current-ignores-parent\n",
        new="        return True  # mutcheck: token-current-ignores-parent\n",
        tests=(
            "tests/test_pairing_open_revoked.py::"
            "test_pair_open_revoked_a_browser_token_whose_parent_is_revoked_opens_no_window",
        ),
    ),
    Mutant(
        # SIGHUP 스레드가 연 DB 연결을 닫지 않는다 — 신호마다 연결이 하나씩 쌓인다
        name="sighup-thread-keeps-connection",
        path="src/remote_ci_monitor/server.py",
        old="            store.close()  # mutcheck: sighup-thread-keeps-connection\n",
        new="            pass  # mutcheck: sighup-thread-keeps-connection\n",
        tests=(
            "tests/test_reload_overlap.py::"
            "test_reload_overlap_sighup_reloads_do_not_leave_database_connections_open",
        ),
    ),
    Mutant(
        # reload 뒤 다시 재는 스레드가 연 DB 연결을 닫지 않는다
        name="measure-thread-keeps-connection",
        path="src/remote_ci_monitor/capabilities.py",
        old="                self.store.close()  # mutcheck: measure-thread-keeps-connection\n",
        new="                pass  # mutcheck: measure-thread-keeps-connection\n",
        tests=(
            "tests/test_reload_overlap.py::"
            "test_reload_overlap_sighup_reloads_do_not_leave_database_connections_open",
        ),
    ),
    Mutant(
        # 스레드를 못 만든 오류가 처리기 밖(주 스레드)으로 나가 서버가 선다
        name="sighup-start-failure-escapes",
        path="src/remote_ci_monitor/server.py",
        old=(
            "        except Exception as e:  # noqa: BLE001"
            "  # mutcheck: sighup-start-failure-escapes\n"
        ),
        new=(
            "        except KeyError as e:  # noqa: BLE001"
            "  # mutcheck: sighup-start-failure-escapes\n"
        ),
        tests=(
            "tests/test_reload_overlap.py::"
            "test_reload_overlap_a_failed_thread_start_in_the_sighup_handler_does_not_stop_the_server",
        ),
    ),
    Mutant(
        # 설정을 꽂는 틈에도 옛 설정으로 잰 `@local` 값을 기준으로 내준다
        name="local-ref-ignores-settling",
        path="src/remote_ci_monitor/capabilities.py",
        old="        if self._config_settling:  # mutcheck: local-ref-ignores-settling\n",
        new="        if False:  # mutcheck: local-ref-ignores-settling\n",
        tests=(
            "tests/test_tool_versions_m8.py::"
            "test_in16_no_reference_while_the_new_config_is_being_settled",
        ),
    ),
    # ── M9 PR1 — 역할 없는 setup 이 찾고, 0대면 묻지 않고 메인이 된다 (docs/m9-workplan.md §7.2) ──
    Mutant(
        # 찾기의 오류를 읽지 않는다 — 막힌 망을 「아무도 없다」로 읽어 둘째 메인이 생긴다(fail-open)
        name="m9-search-error-read-as-none",
        path="src/remote_ci_monitor/core/setup.py",
        old=("    if error is not None:  # mutcheck: m9-search-error-read-as-none\n"),
        new="    if False:  # mutcheck: m9-search-error-read-as-none\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho20_a_blocked_search_three_times_asks_the_role_with_no_default",
            "tests/test_setup_first_install.py::test_ho20_the_error_with_a_listed_server_prints_the_blocked_line_not_a_list",
        ),
    ),
    Mutant(
        # 0대 길에서 역할을 묻는다 — 「설치하면 알아서 된다」 가 사람의 손이 된다
        name="m9-auto-main-asks",
        path="src/remote_ci_monitor/setup.py",
        old="    return _MAIN, _main_args(args)\n",
        new="    return _ASK, None\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho81_the_first_machine_is_never_asked_anything",
        ),
    ),
    Mutant(
        # 터미널이 없으면 메인이 되지 않는다 — 설치기(터미널 없음)가 첫 컴퓨터에서 멈춘다
        name="m9-auto-main-needs-tty",
        path="src/remote_ci_monitor/setup.py",
        old="    port = _default_port()\n",
        new=(
            "    if not world.interactive():\n"
            "        return _ASK, None\n"
            "    port = _default_port()\n"
        ),
        tests=(
            "tests/test_setup_first_install.py::test_ho82_without_a_terminal_the_first_machine_still_becomes_the_main",
        ),
    ),
    Mutant(
        # 막힘 뒤의 다시 찾기를 지운다 — 사람이 Local Network 창을 허용할 틈이 없다
        name="m9-blocked-no-retry",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "        if pick.classify(search) != pick.BLOCKED:  # mutcheck: m9-blocked-no-retry\n"
        ),
        new="        if True:  # mutcheck: m9-blocked-no-retry\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho83_a_block_that_clears_on_the_retry_and_stays_empty_makes_the_main",
        ),
    ),
    Mutant(
        # 쓰기 바로 앞의 다시 찾기를 지운다 — 계획하는 동안 뜬 메인을 못 본다
        name="m9-setup-second-search-skipped",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    search, saw = _search_settled(world)  # mutcheck: m9-setup-second-search-skipped\n"
        ),
        new=(
            "    from remote_ci_monitor import mdns as _m\n"
            "\n"
            "    search, saw = _m.ServerSearch(found=(), error=None), False\n"
        ),
        tests=(
            "tests/test_setup_first_install.py::test_ho22_the_coordinator_that_appeared_is_the_one_knocked_at",
            "tests/test_setup_first_install.py::test_ho22_the_second_search_is_the_last_thing_before_the_write",
        ),
    ),
    Mutant(
        # 자동 메인의 bind 를 LAN 주소로 박는다 — DHCP 가 주소를 바꾸면 서버가 뜨지 못한다
        name="m9-auto-main-bind-lan",
        path="src/remote_ci_monitor/setup.py",
        old='            "bind": "0.0.0.0",  # mutcheck: m9-auto-main-bind-lan\n',
        new=('            "bind": "192.0.2.10",  # mutcheck: m9-auto-main-bind-lan\n'),
        tests=(
            "tests/test_setup_first_install.py::test_ho31_the_auto_main_listens_on_every_address_and_advertises",
        ),
    ),
    Mutant(
        # WSL 안도 「없다」고 말한다 — NAT 의 WSL 2 는 mDNS 가 안 넘어가 이미 있는 메인을 못 본다
        name="m9-wsl-becomes-coordinator",
        path="src/remote_ci_monitor/core/setup.py",
        old="        if in_wsl:  # mutcheck: m9-wsl-becomes-coordinator\n",
        new="        if False:  # mutcheck: m9-wsl-becomes-coordinator\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho75_inside_wsl_a_search_that_finds_nobody_asks_the_role",
            "tests/test_setup_first_install.py::test_ho17_first_role_proposal_table",
        ),
    ),
    Mutant(
        # 쓰기 바로 앞의 찾기가 막혀도 그대로 쓴다 — 막힘을 0대로 읽는 fail-open
        name="m9-second-search-blocked-writes",
        path="src/remote_ci_monitor/setup.py",
        old="    nobody = proposal.kind == core.PROPOSAL_NONE_SEEN and not saw\n",
        new=(
            "    nobody = (\n"
            "        proposal.kind in (core.PROPOSAL_NONE_SEEN, core.PROPOSAL_BLOCK"
            "ED) and not saw\n"
            "    )\n"
        ),
        tests=(
            "tests/test_setup_first_install.py::test_ho166_a_second_search_blocked_three_times_never_writes_the_main",
            "tests/test_setup_first_install.py::test_ho166_a_second_search_blocked_without_a_terminal_is_exit_2",
        ),
    ),
    Mutant(
        # 터미널이 없으면 한 대도 종료 2 로 끝낸다 — 설치기가 있는 메인에 붙지 못한다
        name="m9-one-found-exits-2",
        path="src/remote_ci_monitor/setup.py",
        old=("    if not asking and kind == pick.SEVERAL:  # mutcheck: m9-one-found-exits-2\n"),
        new=(
            "    if not asking and kind == pick.ONE and not explicit:\n"
            '        raise SetupUsage("a coordinator answered, but there is no one '
            'to connect")\n'
            "    if not asking and kind == pick.SEVERAL:  # mutcheck: m9-one-found-"
            "exits-2\n"
        ),
        tests=(
            "tests/test_setup_first_install.py::test_ho174_without_a_terminal_one_coordinator_is_knocked_at_exactly_once",
            "tests/test_setup_first_install.py::test_ho174_yes_in_a_terminal_also_knocks_at_the_one_found",
        ),
    ),
    Mutant(
        # 역할 읽기가 찾은 클라이언트 설정(옛 `~/.config/rcm` 자리)이 있어도 메인이 된다
        name="m9-worker-config-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old="    if roles_here:  # mutcheck: m9-worker-config-becomes-main\n",
        new="    if False:  # mutcheck: m9-worker-config-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[legacy-home-client-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[env-token-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[env-worker-token-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_a_computer_with_a_worker_config_does_not_silently_become_a_main",
        ),
    ),
    Mutant(
        # `--config` 가 이미 있는 파일을 가리켜도 메인이 된다 — `--force` 로 남의 설정을 덮는다
        name="m9-config-target-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    if named is not None and os.path.lexists(named):  # mutcheck: m9-c"
            "onfig-target-becomes-main\n"
        ),
        new="    if False:  # mutcheck: m9-config-target-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[config-target-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[config-target-forced-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_force_config_never_replaces_another_roles_config_with_a_main",
        ),
    ),
    Mutant(
        # 설치된 워커 서비스가 이름표만 달라도 메인이 된다
        name="m9-installed-service-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old="    if installed:  # mutcheck: m9-installed-service-becomes-main\n",
        new="    if False:  # mutcheck: m9-installed-service-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[service-other-label-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[service-unreadable-nobody-asks]",
        ),
    ),
    Mutant(
        # 첫 시도가 본 메인을 뒤의 「아무도 없음」이 지운다
        name="m9-seen-then-nobody-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old="        if saw:  # mutcheck: m9-seen-then-nobody-becomes-main\n",
        new="        if False:  # mutcheck: m9-seen-then-nobody-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho83_a_coordinator_seen_with_an_error_is_not_forgotten_by_a_later_nobody",
            "tests/test_setup_first_install.py::test_ho83_answers_lost_to_the_cap_count_as_seen",
        ),
    ),
    Mutant(
        # darwin · linux 가 아닌 플랫폼(freebsd · sunos)도 묻지 않고 메인이 된다
        name="m9-other-platform-becomes-main",
        path="src/remote_ci_monitor/core/setup.py",
        old=(
            "        if platform not in AUTO_MAIN_PLATFORMS:  # mutcheck: m9-other-"
            "platform-becomes-main\n"
        ),
        new="        if False:  # mutcheck: m9-other-platform-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[platform-freebsd-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho23_only_darwin_and_linux_make_a_main_on_their_own",
        ),
    ),
    Mutant(
        # `--knock` · `--pair` 의 찾기가 막혀도 다시 찾지 않고 까닭도 말하지 않는다
        name="m9-knock-run-searches-once",
        path="src/remote_ci_monitor/setup.py",
        old=("        search, _ = _search_settled(world)\n        kind = pick.classify(search)\n"),
        new=("        search = _search_world(world)\n        kind = pick.classify(search)\n"),
        tests=(
            "tests/test_setup_first_install.py::test_ho20_a_knock_run_retries_a_blocked_search_and_says_why",
            "tests/test_setup_first_install.py::test_ho20_a_machine_with_settings_retries_a_blocked_search_too",
        ),
    ),
    Mutant(
        # WSL 환경 변수를 보지 않는다 — 커널 이름에 microsoft 가 없으면 WSL 이 아니다
        name="m9-wsl-variables-ignored",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '    return bool(cli._in_wsl() or os.environ.get("WSL_DISTRO_NAME") or '
            'os.environ.get("WSL_INTEROP"))\n'
        ),
        new="    return bool(cli._in_wsl())\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho75_a_wsl_environment_variable_means_wsl_even_without_the_kernel_word",
        ),
    ),
    Mutant(
        # `--knock` 만 준 사람이 묻지 않고 메인이 된다 — 연결되려는 사람의 뜻과 반대다
        name="m9-knock-flag-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old=("    if explicit or reason is not None:  # mutcheck: m9-knock-flag-becomes-main\n"),
        new=("    if reason is not None:  # mutcheck: m9-knock-flag-becomes-main\n"),
        tests=(
            "tests/test_setup_first_install.py::test_ho17_knock_without_a_role_is_never_turned_into_a_main",
        ),
    ),
    Mutant(
        # 기본 자리의 워커 · 클라이언트 설정(끊어진 링크 포함)이 있어도 메인이 된다
        name="m9-default-config-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old="    if seen:  # mutcheck: m9-default-config-becomes-main\n",
        new="    if False:  # mutcheck: m9-default-config-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[dangling-worker-toml-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[dangling-client-toml-nobody-asks]",
        ),
    ),
    Mutant(
        # `--pool` · `--lanes` · `--by` 를 준 실행이 묻지 않고 메인이 된다
        name="m9-worker-flag-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "        if getattr(args, name, None) is not None:  # mutcheck: m9-work"
            "er-flag-becomes-main\n"
        ),
        new="        if False:  # mutcheck: m9-worker-flag-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[flag-pool-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[flag-lanes-nobody-asks]",
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[flag-by-nobody-asks]",
        ),
    ),
    Mutant(
        # 이 컴퓨터의 8787 을 이미 누가 쓰는데도 묻지 않고 메인이 된다
        name="m9-port-held-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old="    if held is not False:  # mutcheck: m9-port-held-becomes-main\n",
        new="    if False:  # mutcheck: m9-port-held-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_decision_table_per_ground[port-held-nobody-asks]",
        ),
    ),
    Mutant(
        # 포트를 쓰는지 알 수 없어도(검사가 None) 묻지 않고 메인이 된다
        name="m9-port-unknown-becomes-main",
        path="src/remote_ci_monitor/setup.py",
        old="    if held is not False:  # mutcheck: m9-port-held-becomes-main\n",
        new="    if held:  # mutcheck: m9-port-held-becomes-main\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_a_port_check_that_cannot_tell_asks_instead_of_making_a_main",
        ),
    ),
    Mutant(
        # 메인이 되었다는 말을 쓰기 전에 한다 — 쓰기가 실패해도 메인이라고 말한다
        name="m9-announce-before-write",
        path="src/remote_ci_monitor/setup.py",
        old='        auto = bool(getattr(args, "auto_main", False))\n',
        new=(
            '        auto = bool(getattr(args, "auto_main", False))\n'
            "        if auto:\n"
            "            _announce_main(world, plan)\n"
        ),
        tests=(
            "tests/test_setup_first_install.py::test_ho21_a_write_that_fails_never_claims_a_main",
        ),
    ),
    Mutant(
        # 말을 쓰기와 같은 try 안에서 한다 — 쓴 뒤의 Ctrl-C 가 「아무것도 안 썼다」 가 된다
        name="m9-announce-inside-write-try",
        path="src/remote_ci_monitor/setup.py",
        old="        _write(plan)  # ⑤\n",
        new=(
            "        _write(plan)  # ⑤\n        if auto:\n            _announce_main(world, plan)\n"
        ),
        tests=(
            "tests/test_setup_first_install.py::test_ho21_ctrl_c_while_announcing_the_main_is_not_nothing_was_written",
        ),
    ),
    Mutant(
        # 메인이 되지 않는 까닭을 말하지 않는다 — 설치기는 「there is no one to ask」 만 본다
        name="m9-reason-not-told",
        path="src/remote_ci_monitor/setup.py",
        old=("                _say(world, _stays_line(reason))  # mutcheck: m9-reason-not-told\n"),
        new="                pass  # mutcheck: m9-reason-not-told\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_every_ground_that_stops_a_first_machine_says_why_and_how[config-target]",
            "tests/test_setup_first_install.py::test_ho17_every_ground_that_stops_a_first_machine_says_why_and_how[service-other-label]",
            "tests/test_setup_first_install.py::test_ho17_every_ground_that_stops_a_first_machine_says_why_and_how[flag-pool]",
        ),
    ),
    Mutant(
        # 쓰기 바로 앞의 찾기 동안 다른 실행이 만든 설정 파일을 덮는다
        name="m9-free-check-not-repeated-after-recheck",
        path="src/remote_ci_monitor/setup.py",
        old="            _check_free(args, plan)  # 그 찾기",
        new="            pass  # 그 찾기",
        tests=(
            "tests/test_setup_first_install.py::test_ho22_a_server_toml_that_appears_during_the_second_search_is_not_overwritten",
        ),
    ),
    Mutant(
        # 주소를 쓸 수 없던 응답을 본 것으로 치지 않는다 — 뒤의 「아무도 없음」이 지운다
        name="m9-unlistable-answer-not-seen",
        path="src/remote_ci_monitor/setup.py",
        old="    unlistable = search.error == mdns.UNLISTABLE_ERROR  # ",
        new="    unlistable = False  # ",
        tests=(
            "tests/test_setup_first_install.py::test_ho83_an_answer_that_could_not_be_listed_counts_as_seen",
        ),
    ),
    Mutant(
        # 되돌리는 안내가 설정만 지우라고 한다 — 서비스를 켠 뒤에는 다음 setup 이 거절한다
        name="m9-undo-deletes-only-the-config",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '        "to undo this: run the `to remove:` line setup prints at the e'
            'nd (it stops the service "\n'
        ),
        new=('        "to undo this: delete the config file (it stops the service "\n'),
        tests=(
            "tests/test_setup_first_install.py::test_ho21_the_undo_line_leads_back_and_a_second_run_joins_the_running_main",
        ),
    ),
    Mutant(
        # 이미 메인이라는 말이 실제로 본 파일이 아니라 기본 자리를 댄다
        name="m9-main-config-wrong-file",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "    return next((c for c in candidates if c is not None and os.path.le"
            "xists(c)), server_toml)\n"
        ),
        new="    return server_toml\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_already_a_main_line_names_the_file_it_really_saw",
        ),
    ),
    Mutant(
        # 바쁜 포트의 조언에 `--port N` 도 포트를 비우라는 말도 없다
        name="m9-port-advice-without-port",
        path="src/remote_ci_monitor/setup.py",
        old=('            step = f"stop whatever holds the port, or add --port N to {HOW_MAIN}"\n'),
        new="            step = _ANYWAY\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_advice_for_every_ground_is_a_step_that_works[port-held]",
        ),
    ),
    Mutant(
        # 읽지 못하는 서비스 파일의 조언이 그 파일을 고치라는 말 없이 메인 인자만 말한다
        name="m9-unreadable-service-advice-passes-the-main-flags",
        path="src/remote_ci_monitor/setup.py",
        old=('            fix = f"fix or remove that service file first, then pass {HOW_MAIN}"\n'),
        new="            fix = _ANYWAY\n",
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_advice_for_every_ground_is_a_step_that_works[service-unreadable]",
        ),
    ),
    Mutant(
        # 이미 있는 `--config` 대상의 조언이 다른 경로가 아니라 같은 경로로 다시 하라고 한다
        name="m9-config-target-advice-forces",
        path="src/remote_ci_monitor/setup.py",
        old=(
            '            f"use another --config path (an existing file is not repla'
            'ced without --force) with "\n'
        ),
        new='            f"use the same --config path with "\n',
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_advice_for_every_ground_is_a_step_that_works[config-target]",
        ),
    ),
    Mutant(
        # 워커 깃발 조언에 「메인을 켜고 다시 하라」 가 없다
        name="m9-worker-flag-advice-without-turning-the-main-on",
        path="src/remote_ci_monitor/setup.py",
        old='or turn the main on "\n',
        new='"\n',
        tests=(
            "tests/test_setup_first_install.py::test_ho17_the_advice_for_every_ground_is_a_step_that_works[flag-pool]",
            "tests/test_setup_first_install.py::test_ho17_the_advice_for_every_ground_is_a_step_that_works[flag-by]",
        ),
    ),
    Mutant(
        # `--knock` · `--pair` 인데 아무도 답하지 않아도 아무 말이 없다
        name="m9-knock-nobody-silent",
        path="src/remote_ci_monitor/setup.py",
        old=(
            "                _say(world, _nobody_to_join_line(args))  "
            "# mutcheck: m9-knock-nobody-silent\n"
        ),
        new="                pass  # mutcheck: m9-knock-nobody-silent\n",
        tests=(
            "tests/test_setup_first_install.py::"
            "test_ho17_a_knock_or_pair_run_that_finds_nobody_says_what_was_asked_and_what_to_do",
        ),
    ),
    # ── M7 PR1 — 돌 수 있나의 판정: OS · 스크립트 · 저장소 · 디스크 (docs/m7-workplan.md §7.2) ──
    Mutant(
        # 새 코드를 `_TOOL_CODES` 쪽 묶음에서 뺀다 — `checks` 가 있는 pool 프리셋이 새 이유로 막힌다
        name="m7-pool-jobs-gated-by-new-codes",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "_TOOL_CODES = frozenset({cap.CODE_TOOL_MISSING, cap.CODE_WORKSPACE_TOOL, "
            "*cap.PLACEMENT_CODES})\n"
        ),
        new="_TOOL_CODES = frozenset({cap.CODE_TOOL_MISSING, cap.CODE_WORKSPACE_TOOL})\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_pk62_a_pool_preset_with_checks_is_still_claimed_by_a_worker_the_new_lines_reject",
        ),
    ),
    Mutant(
        # 사실을 모를 때 모른다고 하지 않고 갈 수 있다고 한다 — 옛 워커가 못 하는 일을 받는다
        name="m7-missing-facts-eligible",
        path="src/remote_ci_monitor/core/capability.py",
        old='        return Verdict(UNKNOWN, CODE_FACTS_MISSING, {"facts": missing})\n',
        new="        return None\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_pk57_an_old_worker_without_the_new_columns_is_unknown_for_what_it_needs",
            "tests/test_verdict_m7.py::"
            "test_pk82_no_sample_or_a_stale_one_with_disk_gb_is_unknown_facts_missing",
        ),
    ),
    Mutant(
        # 판정의 `detail` 에 파일 이름 대신 전체 경로를 싣는다 — 토큰 없는 읽기에 홈 폴더가 나간다
        name="m7-script-path-public",
        path="src/remote_ci_monitor/core/capability.py",
        old=(
            "            names = list(dict.fromkeys(_file_name(m) "
            "for m in facts.missing_paths if m in wanted))\n"
        ),
        new="            names = list(facts.missing_paths)\n",
        tests=(
            "tests/test_verdict_m7.py::test_pk4_script_missing_carries_file_names_only",
            "tests/test_verdict_m7.py::test_pk2_public_reads_never_show_paths_urls_or_user_names",
        ),
    ),
    Mutant(
        # 분배기에도 없는 절대 경로(결과를 쓸 자리)까지 워커에 묻는다 — 거짓 「스크립트 없음」
        name="m7-output-path-required",
        path="src/remote_ci_monitor/core/capability.py",
        old="        if index > 0 and not exists(arg):\n            continue\n",
        new="        if False:\n            continue\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_pk81_script_paths_take_argv0_and_only_existing_absolute_arguments",
        ),
    ),
    Mutant(
        # 표본이 설정의 개수보다 적은데 한가하다고 한다 — 막 켠 머신이 「빈 컴퓨터」로 뽑힌다
        name="m7-short-cpu-window-is-ok",
        path="src/remote_ci_monitor/core/admission.py",
        old="    if len(history) < cfg.samples:\n        return CpuState(CPU_UNKNOWN)\n",
        new="    if len(history) < cfg.samples:\n        return CpuState(CPU_OK)\n",
        tests=(
            "tests/test_cpu_state_m7.py::"
            "test_pk97_cpu_state_answers_like_the_gate_for_every_sample_shape",
        ),
    ),
    # 명세 표에 없던 것을 지키는 변이 둘(PR1 이 더한 입력)
    Mutant(
        # 레인이 물은 시각을 적지 않는다 — PR2 · PR3 이 읽을 값이 없다
        name="m7-lane-asked-not-recorded",
        path="src/remote_ci_monitor/remote_workers.py",
        old=(
            "        self._lane_asked[(name, lane)] = self.mono_fn()"
            "  # type: ignore[attr-defined]\n"
        ),
        new="",
        tests=(
            "tests/test_verdict_m7.py::test_a_remote_lane_remembers_the_monotonic_time_it_last_asked",
        ),
    ),
    Mutant(
        # 메모리 · GPU 때문에만 선 잡을 `held_by_load` 가 아니라 「갈 머신 없음」으로 보인다
        name="m7-load-reasons-read-as-no-capable-machine",
        path="src/remote_ci_monitor/capabilities.py",
        old="        if frees:\n            return REASON_HELD_BY_LOAD\n",
        new="",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_pk79_a_job_blocked_only_by_memory_waits_as_held_by_load",
        ),
    ),
    # M7 PR1 2라운드 — 격리 검토 1라운드의 지적(batch-2-in.md §3)
    Mutant(
        # 풀로 낸 any-capable 잡의 점검 게이트를 프리셋의 차례로 본다 — 새 코드가 점검을 비켜 간다
        name="m7-pool-placed-job-judged-in-capable-order",
        path="src/remote_ci_monitor/capabilities.py",
        old=(
            "            for name, v in ((n, pool_verdicts.get(n, v0)) "
            "for n, v0 in verdicts.items())\n"
        ),
        new="            for name, v in verdicts.items()\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r2_1_an_any_capable_job_placed_by_pool_is_judged_in_pool_order_checks_first",
        ),
    ),
    Mutant(
        # 워커가 보낸 바이트 수의 범위를 보지 않는다 — 아주 큰 수가 판정의 계산에 들어간다
        name="m7-sample-bytes-unbounded",
        path="src/remote_ci_monitor/core/capability.py",
        old="    return value if 0 <= value < _MAX_BYTES else None\n",
        new="    return value\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r2_2_sample_facts_drops_a_number_that_makes_no_sense_instead_of_raising",
        ),
    ),
    Mutant(
        # 판정이 예외를 내도 잡지 않는다 — 한 프리셋이 문서 전체를 500 으로 만든다
        name="m7-verdict-failure-kills-document",
        path="src/remote_ci_monitor/capabilities.py",
        old="        if v is None:\n            # 한 워커의 한 프리셋 판정이 실패했다",
        new="        if False:\n            # 한 워커의 한 프리셋 판정이 실패했다",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r2_2_a_verdict_that_fails_makes_only_that_preset_unknown_and_the_document_goes_out",
        ),
    ),
    Mutant(
        # GPU 가 없음도 저절로 풀리는 부하로 센다 — 영영 못 도는 잡이 「바빠서 대기」로 보인다
        name="m7-no-gpu-reads-as-load",
        path="src/remote_ci_monitor/capabilities.py",
        old='        return note.detail.get("note") != "no_gpu"\n',
        new="        return True\n",
        tests=(
            "tests/test_verdict_m7.py::test_r2_6_only_reasons_that_free_themselves_read_as_held_by_load",
        ),
    ),
    Mutant(
        # 보고가 답하지 않은 경로를 있는 것으로 친다
        name="m7-unasked-path-reads-as-present",
        path="src/remote_ci_monitor/core/capability.py",
        old=(
            "            facts.asked_paths is not None and not wanted <= set(facts.asked_paths)\n"
        ),
        new="            False\n",
        tests=(
            "tests/test_verdict_m7.py::test_r2_8_a_path_the_report_never_answered_is_unknown_not_present",
        ),
    ),
    Mutant(
        # 워커가 보낸 `os` 의 제어 글자를 안 뺀다 — 터미널 조작이 `detail.have` 로 나간다
        name="m7-os-control-characters-kept",
        path="src/remote_ci_monitor/core/capability.py",
        old=(
            '    os_name = strip_control(sample.os).strip() if isinstance(sample.os, str) else ""\n'
        ),
        new='    os_name = sample.os if isinstance(sample.os, str) else ""\n',
        tests=(
            "tests/test_verdict_m7.py::test_r2_4_the_os_a_worker_sends_is_stripped_of_control_characters",
        ),
    ),
    Mutant(
        # 경로 목록을 쓸 때마다 파일 시스템으로 잰다 — 멈춘 네트워크 폴더가 claim · 상태를 막는다
        name="m7-paths-looked-up-on-every-request",
        path="src/remote_ci_monitor/capabilities.py",
        old="        got = self._path_cache.get(key)\n",
        new="        got = None\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r2_9_status_claim_and_machines_do_not_touch_the_file_system_for_paths",
        ),
    ),
    # M7 PR1 3라운드 — 격리 검토 2라운드의 남은 지적(batch-3-in.md §3)
    Mutant(
        # 판정이 실패하면 `_TOOL_CODES` 에 든 코드를 낸다 — 점검이 실패한 머신이 풀 잡을 집는다
        name="m7-failed-verdict-opens-the-check-gate",
        path="src/remote_ci_monitor/capabilities.py",
        old="            return Verdict(cap.UNKNOWN, cap.CODE_REPORT_MISSING)\n",
        new='            return Verdict(cap.UNKNOWN, cap.CODE_FACTS_MISSING, {"facts": []})\n',
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r3_1_a_failed_verdict_does_not_open_the_check_gate_of_a_pool_preset",
        ),
    ),
    Mutant(
        # 경로 목록이 바뀌어도 세대를 올리지 않는다 — 워커가 옛 목록의 답을 새 것으로 안다
        name="m7-path-list-change-keeps-the-generation",
        path="src/remote_ci_monitor/capabilities.py",
        old="                and not set(fresh[key]) <= set(old[key])\n",
        new="                and False\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r3_2_the_generation_moves_only_when_the_path_list_really_changed",
        ),
    ),
    Mutant(
        # 경로가 줄기만 해도 세대를 올린다 — 모든 워커의 보고가 낡아진다
        name="m7-removed-path-moves-the-generation",
        path="src/remote_ci_monitor/capabilities.py",
        old="                and not set(fresh[key]) <= set(old[key])\n",
        new="                and set(fresh[key]) != set(old[key])\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r3_2_the_generation_moves_only_when_the_path_list_really_changed",
        ),
    ),
    Mutant(
        # 목록에서 빠진 경로를 계속 막는다 — 바뀌지 않은 것을 바뀐 것으로 센다
        name="m7-removed-path-still-blocks",
        path="src/remote_ci_monitor/core/capability.py",
        old="            facts.asked_paths is not None and not wanted <= set(facts.asked_paths)\n",
        new="            facts.asked_paths is not None and wanted != set(facts.asked_paths)\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r3_2_a_path_that_left_the_list_does_not_block_and_is_not_reported",
        ),
    ),
    Mutant(
        # 부하 평균의 범위를 안 본다 — 아주 큰 수가 float 변환에서 heartbeat 를 500 으로 만든다
        name="m7-load-average-unbounded",
        path="src/remote_ci_monitor/core/hostparse.py",
        old="        if all(0 <= x < _MAX_LOAD for x in nums):  # type: ignore[operator]\n",
        new="        if True:\n",
        tests=(
            "tests/test_verdict_m7.py::test_r3_3_the_sample_reader_never_raises_on_a_huge_number",
        ),
    ),
    Mutant(
        # 게이트의 수 읽기가 아주 큰 정수에서 예외를 낸다
        name="m7-gate-number-overflows",
        path="src/remote_ci_monitor/core/admission.py",
        old="    except OverflowError:  # 아주 큰 정수 — 워커가 보낸 값이다\n        return None\n",
        new="    except ZeroDivisionError:\n        return None\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r3_3_cpu_state_and_the_gate_do_not_raise_on_a_huge_number",
        ),
    ),
    Mutant(
        # 제출 직후 한 줄이 점검 실패를 「갈 머신 없음」이라고 한다 — 큐와 다른 말이다
        name="m7-run-line-ignores-failed-check",
        path="src/remote_ci_monitor/core/render_text.py",
        old='        return "check failed"\n',
        new='        return "no capable machine"\n',
        tests=("tests/test_verdict_m7.py::test_r3_4_rcm_run_words_a_failed_check_as_check_failed",),
    ),
    Mutant(
        # 워커 doctor 가 서버가 거절하는 운영체제를 「준비됨」이라고 한다
        name="m7-doctor-ignores-needs-os",
        path="src/remote_ci_monitor/core/doctor.py",
        old="    if needs_os and os_name not in needs_os:\n",
        new="    if False:\n",
        tests=(
            "tests/test_verdict_m7.py::"
            "test_r3_4_doctor_marks_the_other_reasons_the_server_would_refuse",
        ),
    ),
    # ── M12 PR3 — 워커 절 · 늦은 401 (docs/m12-workplan.md §7.2) ──
    Mutant(
        # 붙일 곳 없는 도는 잡을 센 곳 없이 버린다
        name="board-unattributed-dropped",
        path="src/remote_ci_monitor/web/app.js",
        old="      if (!target || target.noLanes) { floor.unknownRunning.ids.push(r.id); return; }",
        new="      if (!target || target.noLanes) { return; }",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 끊김 유예 줄에도 1초 틱을 단다
        name="board-grace-row-ticks",
        path="src/remote_ci_monitor/web/app.js",
        old="(!grace && row.started_at ?",
        new="(row.started_at ?",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 지정 대기에서 target_worker 비교를 뺀다 — 모든 카드가 가져간다
        name="board-designated-on-every-card",
        path="src/remote_ci_monitor/web/app.js",
        old="if (c) c.assigned.ids.push(r.id);",
        new="if (c) cards.forEach(function (cc) { cc.assigned.ids.push(r.id); });",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 할 수 있는 워커가 여럿인 잡을 후보 카드의 지정 대기에도 넣는다
        name="board-capable-on-worker-card",
        path="src/remote_ci_monitor/web/app.js",
        old="        floor.any.ids.push(r.id);\n",
        new=(
            "        floor.any.ids.push(r.id);\n"
            "        (Array.isArray(r.placement_detail) ? r.placement_detail : [])"
            ".forEach(function (n) {\n"
            '          if (n && n.state === "eligible" && remoteNames[n.worker]) '
            "remoteNames[n.worker].assigned.ids.push(r.id);\n"
            "        });\n"
        ),
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 큐를 못 읽은 것을 빈 큐로 읽는다 — 0 을 지어낸다
        name="board-queue-null-reads-empty",
        path="src/remote_ci_monitor/web/app.js",
        old="    var known = Array.isArray(q);\n    var floor = boardEmptyFloor();",
        new="    var known = true;\n    var floor = boardEmptyFloor();",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 다른 탭에서도 워커 절이 보인다
        name="board-visible-on-other-views",
        path="src/remote_ci_monitor/web/app.js",
        old='return view === "queue" && (multiMachine(status)',
        new="return (multiMachine(status)",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 보드의 #id 단추를 data-goto 로 그려 갱신 뒤 초점이 요약으로 뛴다
        name="board-focus-uses-data-goto",
        path="src/remote_ci_monitor/web/app.js",
        old='class="jlink" data-board-goto="\' + id',
        new='class="jlink" data-goto="\' + id',
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 기다리는 잡의 마지막 줄(그 밖 전부)을 placement 가 pool 일 때만으로 좁힌다
        name="board-waiting-catch-all-dropped",
        path="src/remote_ci_monitor/web/app.js",
        old="      (poolShared[poolName] = poolShared[poolName] || []).push(r.id);",
        new=(
            '      if (r.placement === "pool") (poolShared[po'
            "olName] = poolShared[poolName] || []).push(r.id);"
        ),
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 목록에 없는 워커를 지정한 대기를 도는 작업에 센다
        name="board-absent-target-counted-as-running",
        path="src/remote_ci_monitor/web/app.js",
        old="else floor.targetAbsent.ids.push(r.id);",
        new="else floor.unknownRunning.ids.push(r.id);",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 스토어 동작의 늦은 401 이 보낸 토큰과 견주지 않고 지금 토큰을 지운다
        name="late-401-erases-new-token",
        path="src/remote_ci_monitor/web/app.js",
        old="if (res && res.sentToken !== undefined && res.sentToken !== state.token) return;",
        new="if (false) return;",
        tests=(
            "tests/test_web_browser_board.py::test_a_late_401_from_a_store_action_does_not_erase_the_token_another_tab_just_stored",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 보관함 지우기의 늦은 401 이 지금 토큰을 지운다
        name="late-401-shelf-erases-new-token",
        path="src/remote_ci_monitor/web/app.js",
        old="if (r.status === 401 && state.token === sent) tokenRejected();",
        new="if (r.status === 401) tokenRejected();",
        tests=(
            "tests/test_web_browser_board.py::test_a_late_401_from_a_shelf_delete_does_not_erase_the_token_another_tab_just_stored",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 다른 탭이 토큰을 바꿔도 확인이 끝날 때까지 머리에 옛 이름이 남는다
        name="storage-token-change-keeps-old-name",
        path="src/remote_ci_monitor/web/app.js",
        old="        renderTokenButton();   // 확인이 끝나기 전에도",
        new="        // 확인이 끝나기 전에도",
        tests=(
            "tests/test_web_browser_board.py::test_the_header_drops_the_old_name_the_moment_another_tab_changes_the_token",
        ),
        needs_chrome=True,
    ),
    # ── M12 PR3 2라운드 — 취소 · 근처 기기 · 접힌 카드 · 풀 · 바닥 ──
    Mutant(
        # 근처 기기 호출의 늦은 401 이 지금 토큰을 지운다
        name="late-401-nearby-erases-new-token",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "      if (state.token !== sent) { nearbyLostToken(true); return"
            " null; }   // mutcheck: late-401-nearby-erases-new-token"
        ),
        new=(
            "      if (false) { nearbyLostToken(true); return null;"
            " }   // mutcheck: late-401-nearby-erases-new-token"
        ),
        tests=(
            "tests/test_web_browser_board.py::test_a_late_401_from_the_nearby_tab_does_not_erase_the_token_another_tab_just_stored",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 근처 기기의 늦은 401 뒤에 찾기 단추 · 창 · 타이머를 풀지 않아 멈춰 있다
        name="late-401-nearby-stuck",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            '    if (stale) { if (state.view === "nearby") enterNearby();'
            " }   // mutcheck: late-401-nearby-stuck"
        ),
        new="    if (stale) { /* 풀지 않는다 */ }   // mutcheck: late-401-nearby-stuck",
        tests=(
            "tests/test_web_browser_board.py::test_a_late_401_on_the_nearby_search_does_not_leave_the_search_button_stuck",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 작업 취소의 늦은 401 이 보낸 토큰과 견주지 않고 지금 토큰을 지운다
        name="late-401-cancel-erases-new-token",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "if ((res.status === 401 || res.status === 403) &&"
            " state.token === sentCancel) tokenRejected();"
        ),
        new="if ((res.status === 401 || res.status === 403)) tokenRejected();",
        tests=(
            "tests/test_web_browser_board.py::test_wb24_a_late_401_from_cancelling_a_job_does_not_erase_the_token_another_tab_just_stored",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 관리 링크의 관리자 검사를 없앤다
        name="board-manage-link-for-everyone",
        path="src/remote_ci_monitor/web/app.js",
        old='manage.hidden = !(admin && m.kind === "ok"',
        new='manage.hidden = !(m.kind === "ok"',
        tests=(
            "tests/test_web_browser_board.py::test_wb20_wb51_wb52_the_cards_read_plainly_and_the_chips_and_links_follow_who_is_looking",
        ),
        needs_chrome=True,
    ),
    Mutant(
        # 로컬 이름과 같은 이름의 원격 워커가 있어도 도는 작업을 한쪽에 붙인다
        name="board-same-name-worker-is-local",
        path="src/remote_ci_monitor/web/app.js",
        old=(
            "      var ambiguous = !!r.ran_on && r.ran_on ==="
            " list.local.name && !!remoteNames[r.ran_on];"
        ),
        new="      var ambiguous = false;",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 워커가 없는 풀에도 「먼저 비는 워커가 가져갑니다」라고 말한다
        name="board-pool-without-worker-promises-one",
        path="src/remote_ci_monitor/web/app.js",
        old="    else if (!p.cards.length) {   // 이 풀에 연결된 워커가 없다",
        new="    else if (false) {   // 이 풀에 연결된 워커가 없다",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 없어진 워커의 접힘 기억을 지우지 않는다
        name="board-prune-keeps-gone-worker",
        path="src/remote_ci_monitor/web/app.js",
        old="if (!keep || keep[k]) out[k] = open[k];",
        new="out[k] = open[k];",
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 할 수 있는 워커가 없는 작업에 #id 를 붙이지 않는다
        name="board-foot-ids-dropped",
        path="src/remote_ci_monitor/web/app.js",
        old="boardIdsHtml(f.noMachine.ids, lang, BOARD_FOOT_IDS)",
        new='""',
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    Mutant(
        # 끊긴 접힌 카드가 끊기기 전 작업을 「도는 작업」처럼 보인다
        name="board-folded-says-running-when-down",
        path="src/remote_ci_monitor/web/app.js",
        old='      if (runCount) main = T(lang, "board.folded_down", { n: runCount });',
        new='      if (false) main = T(lang, "board.folded_down", { n: runCount });',
        tests=("tests/web/board.test.js",),
        runner="node",
    ),
    # ── M7 PR2 — 어디로 보냈을지를 적는다 (docs/m7-workplan.md §7.2) ──
    Mutant(
        # 다른 컴퓨터에서 빌려 온 예상(`measured_other`)이나 표본 하나로도 양보한다
        name="m7-borrowed-history-counts",
        path="src/remote_ci_monitor/core/routing.py",
        old="        if each.source != SOURCE_MEASURED or each.sample_count < MIN_SAMPLES:\n",
        new="        if each.sample_count < MIN_SAMPLES:\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk27_a_borrowed_history_never_counts_as_a_reason_to_yield",
            "tests/test_routing_m7.py::"
            "test_pk27_a_host_without_its_own_history_is_a_borrowed_estimate_in_the_options",
        ),
    ),
    Mutant(
        # 낡은 CPU 표본의 나이를 지금과 하루 어긋나게 재서 늘 신선하다고 한다 — 낡은 표본이 `ok`
        # 가 된다
        name="m7-stale-cpu-counts-as-idle",
        path="src/remote_ci_monitor/server.py",
        old=(
            "                    now=now,\n"
            "                    cfg=self.admission_config(remote=w.worker is not None),\n"
        ),
        new=(
            "                    now=now - timedelta(days=1),\n"
            "                    cfg=self.admission_config(remote=w.worker is not None),\n"
        ),
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk26_the_other_computers_sample_age_at_the_threshold_is_known_one_second_more_is_not",
        ),
    ),
    Mutant(
        # 예상을 넘긴 · 멈춘 · 끊긴 잡이 앞에 있는 레인이 비는 시각을 믿는다
        name="m7-overdue-lane-trusted",
        path="src/remote_ci_monitor/core/queue.py",
        old="        if holder_lane is not None and (est.overdue or est.stuck or unreachable):\n",
        new="        if False:\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk76_a_lane_behind_a_job_that_ran_over_is_not_trusted_and_nobody_yields_to_it",
        ),
    ),
    Mutant(
        # 끝을 모르는 후보의 남은 초를 0 으로 적는다 — 「이미 끝났다」로 읽힌다
        name="m7-unknown-finish-zero",
        path="src/remote_ci_monitor/core/routing.py",
        old=(
            "    if opt.end is None:\n"
            "        return None\n"
            "    return max(0, round(_seconds(now, opt.end)))\n"
        ),
        new=(
            "    if opt.end is None:\n"
            "        return 0\n"
            "    return max(0, round(_seconds(now, opt.end)))\n"
        ),
        tests=(
            "tests/test_routing_m7.py::test_pk38_an_unknown_second_is_null_in_the_record_not_zero",
        ),
    ),
    Mutant(
        # 노는 원격 레인이 10초 넘게 묻지 않았는데도 양보의 상대로 친다
        name="m7-silent-lane-is-a-target",
        path="src/remote_ci_monitor/core/routing.py",
        old="    if not _lane_is_heard(target, now, lanes):  # 8\n",
        new="    if False:  # 8\n",
        tests=("tests/test_routing_m7.py::test_pk105_a_silent_idle_remote_lane_is_not_a_target",),
    ),
    Mutant(
        # `expected_lane` 에 큐 계산이 놓은 레인이 아니라 마지막으로 훑은 레인을 싣는다
        name="m7-expected-lane-last-seen",
        path="src/remote_ci_monitor/core/queue.py",
        old="                chosen=chosen,\n",
        new="                chosen=key,\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk93_expected_lane_is_the_lane_the_queue_calculation_placed_the_job_on",
        ),
    ),
    Mutant(
        # 모르는 `cpu_pct` 를 0 으로 적는다 — 「한가하다」로 읽힌다
        name="m7-unknown-cpu-zero",
        path="src/remote_ci_monitor/core/routing.py",
        old="    if worst == CPU_UNKNOWN:\n        return CpuState(CPU_UNKNOWN, None)\n",
        new="    if worst == CPU_UNKNOWN:\n        return CpuState(CPU_UNKNOWN, 0.0)\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk95_the_cpu_number_is_the_window_maximum_and_unknown_is_null_not_zero",
        ),
    ),
    Mutant(
        # 같은 `concurrency_group` 의 다른 대기 잡이 있어도 양보한다(조건 9 를 뺀다)
        name="m7-yield-ignores-group-queue",
        path="src/remote_ci_monitor/core/routing.py",
        old="    if group_queued:  # 9\n",
        new="    if False:  # 9\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk98_a_job_whose_group_has_another_waiting_job_is_not_yielded",
            "tests/test_routing_m7.py::"
            "test_pk98_the_plan_sees_another_waiting_job_of_the_same_group",
        ),
    ),
    Mutant(
        # `error` 를 걸은 컴퓨터(`host`)가 아니라 걸은 워커의 이름으로 후보를 찾는다 — 같은
        # 컴퓨터의 다른
        # 워커가 집으면 후보를 못 찾아 `error` 가 비고 `net` 이 null 이 된다
        name="m7-error-uses-best-worker",
        path="src/remote_ci_monitor/core/routing.py",
        old='        took = next((o for o in options if o.get("host") == took_host), None)\n',
        new=(
            "        took = next(\n"
            '            (o for o in options if o.get("machine") == rec.get("took")), None\n'
            "        )\n"
        ),
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk100_error_is_measured_on_the_candidate_of_the_computer_that_took_the_job",
        ),
    ),
    # 명세 표에 없던 것을 지키는 변이(PR2 가 구현하며 정한 동작)
    Mutant(
        # 득실 숫자가 문턱을 한 칸 일찍 넘긴다 — `decided` 50 · `moved` 20 이 아직 모자란 것으로
        # 읽힌다
        name="m7-ready-boundary-off-by-one",
        path="src/remote_ci_monitor/core/routing.py",
        old="    if net is None or decided < READY_DECIDED or moved < READY_MOVED:\n",
        new="    if net is None or decided <= READY_DECIDED or moved <= READY_MOVED:\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk77_ready_needs_fifty_decided_and_twenty_moved_and_a_positive_net",
        ),
    ),
    Mutant(
        # `error` 를 못 쟀는데도 문턱만 넘으면 켜도 된다고 한다(`net` 이 null 인데 `yes`/`no`)
        name="m7-ready-ignores-an-unmeasured-error",
        path="src/remote_ci_monitor/core/routing.py",
        old="    if net is None or decided < READY_DECIDED or moved < READY_MOVED:\n",
        new=(
            "    if decided < READY_DECIDED or moved < READY_MOVED:\n"
            "        return READY_NOT_ENOUGH\n"
            "    if net is None:\n"
            "        return READY_YES\n"
            "    if False:\n"
        ),
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk77_a_non_positive_net_is_no_and_an_unmeasurable_error_is_not_enough",
        ),
    ),
    Mutant(
        # 60초 이득을 「60초 넘게」로 읽는다 — 정확히 60초 일찍 끝나는 컴퓨터에는 양보하지 않는다
        name="m7-gain-boundary-excludes-sixty",
        path="src/remote_ci_monitor/core/routing.py",
        old="    if here.state != CPU_BUSY and gain < MIN_GAIN_SECONDS:\n",
        new="    if here.state != CPU_BUSY and gain <= MIN_GAIN_SECONDS:\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk75_the_gain_boundary_is_sixty_seconds_when_the_asker_is_idle",
        ),
    ),
    Mutant(
        # 기록 한 줄을 못 써도 claim 이 500 으로 선다
        name="m7-record-failure-stops-the-claim",
        path="src/remote_ci_monitor/server.py",
        old=(
            "        except Exception as e:  # noqa: BLE001 — 위 docstring\n"
            '            self.log(f"job {job.id}: routing not recorded: {type(e).__name__}")\n'
        ),
        new=(
            "        except KeyError as e:  # noqa: BLE001 — 위 docstring\n"
            '            self.log(f"job {job.id}: routing not recorded: {type(e).__name__}")\n'
        ),
        tests=(
            "tests/test_routing_m7.py::"
            "test_pk78_a_failing_write_does_not_change_the_claim_and_logs_once",
        ),
    ),
    Mutant(
        # 계획을 못 만들면 claim 이 선다
        name="m7-plan-failure-stops-the-claim",
        path="src/remote_ci_monitor/server.py",
        old=(
            "        except Exception as e:  # noqa: BLE001 — 기록 때문에 claim 이 멈추면 안 된다\n"
        ),
        new="        except KeyError as e:  # noqa: BLE001 — 기록 때문에 claim 이 멈추면 안 된다\n",
        tests=(
            "tests/test_routing_m7.py::test_a_plan_that_cannot_be_built_does_not_stop_the_claim",
        ),
    ),
    Mutant(
        # 상태 문서의 선택을 못 만들면 문서 전체가 500 이 된다
        name="m7-choice-failure-breaks-the-status-document",
        path="src/remote_ci_monitor/server.py",
        old=(
            "        except Exception as e:  # noqa: BLE001\n"
            '            self._routing_failed("status", e)\n'
        ),
        new=(
            "        except KeyError as e:  # noqa: BLE001\n"
            '            self._routing_failed("status", e)\n'
        ),
        tests=(
            "tests/test_routing_m7.py::"
            "test_a_status_document_still_goes_out_when_the_choice_cannot_be_built",
        ),
    ),
    Mutant(
        # 프리셋 목록을 두 번 읽는다(두 읽기 사이에 reload 가 끼면 KeyError)
        name="m7-refresh-paths-reads-the-presets-twice",
        path="src/remote_ci_monitor/capabilities.py",
        old="        for p in presets:\n            key = (p.name, tuple(p.argv))\n",
        new="        for p in self.config.presets:\n            key = (p.name, tuple(p.argv))\n",
        tests=("tests/test_routing_m7.py::test_refresh_preset_paths_reads_the_preset_list_once",),
    ),
    Mutant(
        # 이 컴퓨터에 영영 오지 않는 프리셋의 도구도 「적용되는 프로브」로 센다
        name="m7-applying-counts-a-preset-that-never-comes",
        path="src/remote_ci_monitor/capabilities.py",
        old="            if not (view is not None and self._never_comes(p, os_name))\n",
        new="            if True\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_the_server_does_not_count_the_tools_of_a_preset_that_cannot_come_to_this_computer",
        ),
    ),
    Mutant(
        # 워커 doctor 가 오지 않는 프리셋의 도구도 「설치할 것」에 올린다
        name="m7-doctor-installs-for-a-preset-that-never-comes",
        path="src/remote_ci_monitor/doctor.py",
        old=(
            "            if row.applies != dc.APPLIES_OTHER_POOL and not never_comes(p, os_name):\n"
        ),
        new="            if row.applies != dc.APPLIES_OTHER_POOL:\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_doctor_does_not_ask_to_install_what_a_preset_that_cannot_come_needs",
        ),
    ),
    # ── M7 PR2 2라운드 — 검증 1라운드의 지적(review-1.md) ──
    Mutant(
        # 기록이 집은 레인이 아니라 계획이 짚은 레인으로 판정한다(계획 앞의 레인이 남는다)
        name="m7-record-ignores-the-taking-lane",
        path="src/remote_ci_monitor/server.py",
        old="            if entry is not None and job.lane is not None:\n",
        new="            if False:\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_r2_1_an_uploading_job_ahead_does_not_move_the_recorded_lane",
        ),
    ),
    Mutant(
        # 풀 잡을 집어도 계획이 스냅샷을 읽는다(claim 마다 상태 스냅샷을 읽던 것)
        name="m7-pool-claim-reads-the-snapshot",
        path="src/remote_ci_monitor/server.py",
        old=(
            "        if job.placement != PLACEMENT_CAPABLE or job.target_worker:\n"
            "            return {}\n"
            "        try:\n"
            "            if not self._plan_lock.acquire("
        ),
        new="        try:\n            if not self._plan_lock.acquire(",
        tests=(
            "tests/test_routing_m7.py::"
            "test_r2_2_without_a_waiting_any_capable_job_a_claim_never_reads_the_status_snapshot",
        ),
    ),
    Mutant(
        # 큐를 못 읽어 계획이 비어도 로그가 없다
        name="m7-unreadable-queue-is-silent",
        path="src/remote_ci_monitor/server.py",
        old=(
            '                    self._routing_failed("plan", RuntimeError(snap.queue_error))\n'
            "                    return {}\n"
        ),
        new="                    return {}\n",
        tests=("tests/test_routing_m7.py::test_r2_7_a_queue_that_cannot_be_read_is_logged_once",),
    ),
    Mutant(
        # 잡 하나의 계획에 뒤에 선 같은 그룹의 잡을 빼서 조건 9 가 늘 거짓이다
        name="m7-plan-drops-the-group-behind",
        path="src/remote_ci_monitor/server.py",
        old="            or (group is not None and group_of(j) == group)\n",
        new="",
        tests=(
            "tests/test_routing_m7.py::"
            "test_r2_2_the_plan_only_needs_the_jobs_ahead_and_the_ones_of_the_same_group",
        ),
    ),
    Mutant(
        # 뒤에 선 잡까지 모두 계산에 넣는다(대기 잡 수백 개를 잡 하나 때문에 다 계산한다)
        name="m7-plan-keeps-every-job-behind",
        path="src/remote_ci_monitor/server.py",
        old="            or (-j.priority, j.id) < key\n",
        new="            or True\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_r2_2_the_plan_only_needs_the_jobs_ahead_and_the_ones_of_the_same_group",
        ),
    ),
    Mutant(
        # `GET /api/routing` 의 질의가 다시 `events` 전체를 훑는다
        name="m7-routing-rows-scans-events",
        path="src/remote_ci_monitor/store.py",
        old='    "FROM jobs j CROSS JOIN events e ON e.job_id = j.id AND e.kind = ? "\n',
        new='    "FROM events e CROSS JOIN jobs j ON e.job_id = j.id AND e.kind = ? "\n',
        tests=(
            "tests/test_routing_m7.py::"
            "test_r2_3_the_routing_rows_query_starts_from_the_jobs_of_the_window",
        ),
    ),
    Mutant(
        # 방금 비었는지를 마지막 잡이 끝난 시각이 아니라 등록 시각(`since`)으로 본다
        name="m7-just-freed-from-registration",
        path="src/remote_ci_monitor/server.py",
        old="            done = finished.get(w.worker) if w.state == WORKER_IDLE else None\n",
        new="            done = w.since if w.state == WORKER_IDLE else None\n",
        tests=(
            "tests/test_routing_m7.py::"
            "test_r2_4_a_remote_lane_that_just_finished_a_job_counts_as_just_freed",
        ),
    ),
    Mutant(
        # 삭제 중인 기기의 레인도 양보의 상대로 친다
        name="m7-removed-device-is-a-target",
        path="src/remote_ci_monitor/core/routing.py",
        old="    if facts is not None and facts.removing:",
        new="    if False:",
        tests=("tests/test_routing_m7.py::test_r2_5_a_device_being_removed_is_not_a_target",),
    ),
    Mutant(
        # 같은 시각에 끝나는 동률이면 best 가 이름순으로 묻는 쪽이 된다
        name="m7-tie-names-the-asker-as-best",
        path="src/remote_ci_monitor/core/routing.py",
        old=(
            "        best_host = verdict.target if verdict.code == CODE_WOULD_YIELD "
            "else entry.best_host\n"
        ),
        new="        best_host = entry.best_host\n",
        tests=("tests/test_routing_m7.py::test_r2_6_a_tie_never_names_the_asker_as_the_best",),
    ),
)


def _pytest(
    cmd: list[str], cwd: Path, env: dict[str, str] | None = None
) -> tuple[int, float, str] | None:
    """(exit code, seconds, output tail) — timeout 이면 None.

    자기 프로세스 그룹에서 돌리고 timeout 이면 그룹째 죽인다 — 시험이 띄운 서버 · 워커가 남아
    다른 변이의 CPU 를 먹지 않게. 그룹이 잡는 것은 pytest 와 그 그룹에 남은 자식뿐이다. e2e
    하네스가 `start_new_session=True` 로 띄운 서버 · 워커는 제 세션에 있어 그룹 밖이다. 그래서
    하네스(`tests/test_e2e_worker.py` 의 `SessionProc`)가 `env` 의 `SESSION_PIDS_ENV` 폴더에 남긴
    pid 의 그룹도 죽인다. 하네스가 거둔 자식의 파일은 지워져 있으니 남은 것만 죽는다."""
    started = time.monotonic()
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=PYTEST_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        # 파이프를 비우기 전에 죽인다. 파이프를 물려받은 자식이 살아 있으면 communicate 가 안 끝난다
        _kill_sessions(env)
        proc.communicate()
        return None
    took = time.monotonic() - started
    lines = (out + err).strip().splitlines()
    return proc.returncode, took, "\n".join(lines[-6:])


def _kill_sessions(env: dict[str, str] | None) -> None:
    """하네스가 새 세션으로 띄우고 아직 거두지 않은 자식들의 그룹을 죽인다(`_pytest` 의 설명)."""
    folder = (env or {}).get(SESSION_PIDS_ENV)
    if not folder or not Path(folder).is_dir():
        return
    for mark in Path(folder).iterdir():
        if not mark.name.isdigit():
            continue
        try:
            os.killpg(int(mark.name), signal.SIGKILL)
        except OSError:
            pass
        mark.unlink(missing_ok=True)


def _descriptions() -> dict[str, str]:
    """변이마다 `Mutant(` 바로 아래 주석 — 이 파일이 정본이라 설명을 따로 적지 않고 읽는다."""
    text = Path(__file__).read_text(encoding="utf-8")
    out: dict[str, str] = {}
    pattern = r"Mutant\(\n((?:[ \t]+#[^\n]*\n)*)[ \t]+name=\"([^\"]+)\""
    for comment, name in re.findall(pattern, text):
        lines = [line.strip().lstrip("#").strip() for line in comment.splitlines()]
        out[name] = " ".join(line for line in lines if line)
    for m in MUTANTS:  # 주석이 없는 옛 변이는 이 docstring 의 「이름 — 설명」 줄을 쓴다
        if not out.get(m.name):
            found = re.search(re.escape(m.name) + r"\s+—\s+([^\n]+)", __doc__ or "")
            out[m.name] = found.group(1).strip() if found else ""
    return out


def list_mutants() -> int:
    """`--list` — 이름 · 파일 · 설명, 끝에 수. 문서는 수를 적지 않고 이것을 가리킨다."""
    about = _descriptions()
    for m in MUTANTS:
        print(f"{m.name}\t{m.path}\t{about.get(m.name, '')}")
    print(f"{len(MUTANTS)} mutants")
    return 0


def run_mutant(m: Mutant, keep: bool, cargo_target: Path | None = None) -> tuple[bool | None, str]:
    """복사본에 변이를 넣고 pytest 를 돌린다. (감지됨? — None 은 SKIP, 설명).

    `cargo_target` 은 이 변이의 자리 폴더(`CargoSlots`)다. 없으면 사본 안의 `rust/target` 이다.
    아무것도 직접 찍지 않는다. 병렬로 돌 때 줄이 섞이지 않게 `--keep` 의 사본 경로도 설명에
    싣는다."""
    if m.needs_chrome and not chrome_available():
        return None, "skipped: no Chrome binary found (set RCM_CHROME) — its tests would skip"
    tmp = Path(tempfile.mkdtemp(prefix=f"mutcheck-{m.name}-"))
    # 이 변이의 pytest 만 쓰는 임시 폴더 — 짧게 둔다(Chrome 등의 유닉스 소켓 경로 길이 제한)
    scratch = Path(tempfile.mkdtemp(prefix="mc-"))
    try:
        # 바이트코드를 쓰지 않는다. `.pyc` 는 원본의 (mtime 초, 크기) 로 낡았는지 본다. 사본은
        # mtime 을 그대로 가져오므로 원본이 변이를 쓴 그 초에 만들어졌고 변이가 같은 길이면 대조군이
        # 남긴 `.pyc` 를 그대로 읽어 잡혀야 할 변이가 「초록」으로 보인다(가짜 프로젝트 시험)
        env = {**os.environ, "TMPDIR": str(scratch), "PYTHONDONTWRITEBYTECODE": "1"}
        env[SESSION_PIDS_ENV] = str(scratch / "sessions")  # timeout 때 같이 죽일 자식들
        if m.needs_chrome:  # 바깥에서 정한 예산이 있으면 그것이 이긴다
            env.setdefault(SLOW_SECONDS_ENV, CHROME_SLOW_SECONDS)
        ok, info = _run_in_copy(m, tmp, env, cargo_target)
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(scratch, ignore_errors=True)
    if keep:
        info += f"\n  kept copy: {tmp}"
    return ok, info


def syntax_problem(path: str, text: str) -> str | None:
    """변이를 넣은 `.py` 가 파이썬으로 읽히지 않으면 그 까닭. 문법 오류인 변이는 시험을 빨갛게
    만들어도 감지가 아니다 — 들여쓰기를 잃은 `new` 가 「잡혔다」로 세어졌다(P3 3라운드 v2-1)."""
    if not path.endswith(".py"):
        return None
    try:
        ast.parse(text)
    except SyntaxError as e:
        return f"the mutant does not parse as Python ({e.msg}, line {e.lineno}) — fix its `new`"
    return None


def _run_in_copy(
    m: Mutant, tmp: Path, env: dict[str, str], cargo_target: Path | None = None
) -> tuple[bool, str]:
    # `.rcm` — 시험이 레포의 `.rcm/ci.toml` 을 읽는다(R15). `rust` — Rust 변이와 그 래퍼 시험(M5u).
    # `.github` — 릴리스 워크플로 변이(M5u PR6 `m5u-release-ignores-rcmw-smoke`)
    # `examples` — Windows 워커 설치 스크립트 변이(`wi-*`)
    for name in (
        "src",
        "tests",
        "tools",
        "scripts",
        "examples",
        ".rcm",
        "rust",
        ".github",
        "pyproject.toml",
    ):
        src = ROOT / name
        if src.is_dir():
            shutil.copytree(src, tmp / name, ignore=_copy_ignore)
        elif src.is_file():
            shutil.copy2(src, tmp / name)
    # cargo 의 대상 폴더는 자리마다 하나(모듈 docstring) — 데운 캐시 `CARGO_TARGET_DIR` 을 덮는다
    env["CARGO_TARGET_DIR"] = str(cargo_target or tmp / "rust" / "target")
    fresh_rust_sources(tmp)  # mutcheck: mc-slot-keeps-the-copied-mtimes
    target = tmp / m.path
    text = target.read_text(encoding="utf-8")
    if text.count(m.old) != 1:
        return False, f"pattern not found exactly once in {m.path}: {m.old!r}"
    changed = text.replace(m.old, m.new)
    problem = syntax_problem(m.path, changed)
    if problem is not None:
        return False, problem
    if m.runner == "node":
        node = shutil.which("node")
        if node is None:
            return False, "node is not installed (needed for the web mutant)"
        cmd = [node, "--test", *m.tests]
    elif m.runner == "cargo":
        cargo = shutil.which("cargo", path=env.get("PATH"))
        if cargo is None:
            return False, "cargo is not on PATH (needed for the Rust mutant)"
        cmd = [cargo, "test", "--locked", "--", *m.tests]
    else:
        cmd = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *m.tests]
    # cargo 는 `<사본>/rust` 에서 — rustup 이 cwd 에서 위로 `rust-toolchain.toml` 의 핀을 찾는다
    cwd = cargo_cwd(tmp) if m.runner == "cargo" else tmp
    # 대조군: 변이 없이 복사본에서 초록이어야 한다(환경 문제로 빨간 것을 감지로 착각하지 않게)
    control = _pytest(cmd, cwd, env)
    if control is None:
        return False, f"control run timed out: {' '.join(cmd)}"
    if control[0] != 0:
        return False, f"control run is RED without the mutant (exit {control[0]})\n{control[2]}"
    if m.runner == "cargo" and cargo_selected(cmd, cwd, env) < 1:
        return False, f"the cargo filters select no test: {' '.join(m.tests)}"
    _write_mutant(target, changed)
    if m.path.endswith(".rs"):
        problem = rust_compile_problem(tmp, env, m.runner)
        if problem is not None:
            return False, problem
    mutated = _pytest(cmd, cwd, env)
    if mutated is None:
        return False, f"mutant run timed out: {' '.join(cmd)}"
    code, took, tail = mutated
    if code == 0:
        return False, f"tests stayed GREEN with mutant applied ({took:.1f}s)\n{tail}"
    return True, f"control green, mutant red (exit {code}, {took:.1f}s)"


def _copy_ignore(folder: str, names: list[str]) -> set[str]:
    """`__pycache__` 는 어디서나, cargo 산출물 `rust/target` 은 그 자리만 뺀다."""
    skip = {n for n in names if n == "__pycache__"}
    if Path(folder) == ROOT / "rust" and "target" in names:
        skip.add("target")
    return skip


def fresh_rust_sources(tmp: Path) -> None:
    """사본의 `rust/` 파일 mtime 을 모두 지금으로 바꾼다. cargo 는 mtime 으로 낡음을 본다. 사본은
    원본의 mtime 을 가져오므로 그대로 두면 자리 폴더에 앞 변이가 바꾼 소스로 지은 빌드를 「새것」
    으로 읽는다(작업 공간의 크레이트는 사본 경로가 달라도 산출물 이름이 같다). 자리의 앞 변이는
    끝났으므로 그 빌드가 시작된 때보다 지금이 늦고, cargo 는 이 사본의 소스로 다시 짓는다. 의존
    크레이트는 레지스트리에 있어 그대로 쓴다."""
    rust = tmp / "rust"
    if not rust.is_dir():
        return
    now = time.time_ns()
    for path in rust.rglob("*"):
        if path.is_file():
            os.utime(path, ns=(now, now))


def cargo_cwd(tmp: Path) -> Path:
    """사본에서 cargo 를 부르는 자리. rustup 은 cwd 에서 위로 `rust-toolchain.toml` 을 찾으므로
    사본 뿌리에서 `--manifest-path` 로 부르면 핀을 지나쳐 기본 툴체인이 돈다(P3 1라운드 LOW)."""
    return tmp / "rust"  # mutcheck: m5u-mutcheck-cargo-outside-the-pin


def cargo_selected(cmd: list[str], cwd: Path, env: dict[str, str]) -> int:
    """`cargo test … -- <필터>` 가 고르는 시험 수(`--list`) — 아무것도 안 고른 필터를 「초록」으로
    세지 않는다. `cwd` 는 `cargo_cwd(사본)`."""
    done = subprocess.run(
        [*cmd, "--list"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=PYTEST_TIMEOUT_SECONDS,
        check=False,
    )
    return sum(1 for line in done.stdout.splitlines() if line.endswith(": test"))


def rust_compile_problem(tmp: Path, env: dict[str, str], runner: str) -> str | None:
    """`.rs` 변이를 넣은 사본이 컴파일되지 않으면 그 까닭(`syntax_problem` 의 Rust 짝).

    시험 빌드(`cargo test --no-run`)는 늘 본다. 릴리스 빌드는 `runner` 가 pytest 일 때만 본다.
    그 시험들은 릴리스 바이너리를 쓰고, `tests/rust_tool.py` 의 `release_binary` 가 같은 자리
    폴더에서 같은 명령을 불러 이 빌드를 다시 쓴다. cargo 러너의 `cargo test` 는 릴리스 바이너리를
    쓰지 않는다. 그 명령은 이 시험 빌드의 산출물을 다시 컴파일하지 않고 쓴다. LTO 를 켠 릴리스
    빌드는 변이 하나 20초 가운데 12초쯤이었다."""
    cargo = shutil.which("cargo", path=env.get("PATH"))
    if cargo is None:
        return "cargo is not on PATH (needed for the Rust mutant)"
    builds = [("test", "--locked", "--no-run")]
    if runner != "cargo":  # mutcheck: mc-cargo-mutant-builds-release
        builds.append(("build", "--release", "--locked"))  # mutcheck: mc-rs-release-unchecked
    for args in builds:
        done = subprocess.run(
            [cargo, *args],
            cwd=cargo_cwd(tmp),
            env=env,
            capture_output=True,
            text=True,
            timeout=PYTEST_TIMEOUT_SECONDS,
            check=False,
        )
        if done.returncode != 0:  # mutcheck: mc-compile-error-counted-as-caught
            tail = "\n".join(done.stderr.strip().splitlines()[-6:])
            return f"the mutant does not compile (cargo {args[0]}) — fix its `new`\n{tail}"
    return None


def _write_mutant(target: Path, text: str) -> None:
    """변이를 사본에 쓴다. 시험이 이것을 감싸 mtime 을 원본 값으로 되돌린다 — 옛 `.pyc` 가 읽히는
    조건(같은 초 · 같은 길이)을 시계에 기대지 않고 만든다."""
    target.write_text(text, encoding="utf-8")


def resolve_jobs(jobs: int) -> int:
    """`-j` 값 → 동시에 돌릴 변이 수. 0 은 CPU 수의 절반(최소 1) — 나머지 절반은 시험이 띄우는
    서버 · 워커 · Chrome 몫이다."""
    if jobs > 0:
        return jobs
    return max(1, (os.cpu_count() or 2) // 2)


#: Chrome 변이는 한 번에 하나 — 부하 속 여러 Chrome 은 CDP 마감을 넘긴다(모듈 docstring).
_CHROME_LOCK = threading.Lock()


class CargoSlots:
    """동시에 도는 자리마다 cargo 대상 폴더 하나(모듈 docstring). mutcheck 한 번의 실행 동안만 있다.

    `take` 는 쉬는 폴더를 주고, 쉬는 것이 없으면 새로 만든다. 일꾼 하나가 변이 하나씩 돌리므로
    동시에 쓰이는 폴더는 일꾼 수를 넘지 않고, 한 폴더를 두 변이가 함께 쥐지 않는다. 터진 변이의
    폴더는 돌려받지 않는다: 시한을 넘긴 `subprocess.run` 은 cargo 만 죽이고 그 rustc 는 아직 그
    폴더에 쓰고 있을 수 있다. `close` 가 모두 지운다."""

    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="mutcheck-cargo-"))
        self._free: queue.SimpleQueue[Path] = queue.SimpleQueue()
        self._made = 0
        self._lock = threading.Lock()

    def take(self) -> Path:
        try:
            return self._free.get_nowait()
        except queue.Empty:
            with self._lock:
                self._made += 1
                folder = self.root / f"slot-{self._made}"
            folder.mkdir()
            return folder

    def give_back(self, folder: Path, reusable: bool) -> None:
        if reusable:  # mutcheck: mc-slot-of-a-crash-reused
            self._free.put(folder)  # mutcheck: mc-slot-shared-at-once

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)  # mutcheck: mc-slots-left-behind


def _run_one(m: Mutant, keep: bool, cargo_target: Path) -> tuple[bool | None, str]:
    if m.needs_chrome:
        with _CHROME_LOCK:
            return run_mutant(m, keep, cargo_target)
    return run_mutant(m, keep, cargo_target)


def run_all(
    mutants: list[Mutant],
    jobs: int,
    keep: bool,
    report: Callable[[Mutant, bool | None, str], None],
) -> list[bool | None]:
    """변이를 `jobs` 개씩 동시에 돌리고, 결과는 끝난 순서가 아니라 `mutants` 순서로 `report` 에
    넘긴다. 앞의 것이 끝나는 대로 이어지는 만큼 바로 넘기므로 직렬(`jobs=1`)은 예전과 같다.

    cargo 대상 폴더는 자리마다 하나다(`CargoSlots`). 끝나면 지운다. Ctrl-C 나 `report` 가 터지면
    줄 선 변이는 돌리지 않고, 도는 변이가 끝나기를 기다린 뒤 지운다."""
    results: list[tuple[bool | None, str] | None] = [None] * len(mutants)
    done = threading.Condition()
    slots = CargoSlots()

    def work(index: int) -> None:
        folder: Path | None = None
        reusable = False
        try:
            # 폴더를 못 만들어도 이 변이의 결과는 남긴다 — 안 남기면 보고가 그 자리에서 멈춘다
            folder = slots.take()
            outcome = _run_one(mutants[index], keep, folder)
            reusable = True
        except Exception as error:  # 한 변이가 터져도 나머지는 끝난다 — 실패로 센다
            outcome = (False, f"mutcheck crashed on this mutant: {error!r}")
        finally:
            if folder is not None:
                slots.give_back(folder, reusable)
        with done:
            results[index] = outcome
            done.notify_all()

    try:
        with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            try:
                for index in range(len(mutants)):
                    pool.submit(work, index)
                for index, m in enumerate(mutants):
                    with done:
                        done.wait_for(lambda index=index: results[index] is not None)
                    ok, info = results[index]  # type: ignore[misc]
                    report(m, ok, info)
            except BaseException:
                # `with` 를 나가며 기다리는 것은 도는 변이뿐이다. 줄 선 변이까지 기다리면 Ctrl-C 가
                # 남은 변이를 다 돌린 뒤에야 돌아온다
                pool.shutdown(wait=False, cancel_futures=True)  # mutcheck: mc-ctrl-c-runs-the-queue
                raise
    finally:
        slots.close()
    return [r[0] for r in results]  # type: ignore[index]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check that tests catch known mutations.")
    ap.add_argument("--keep", action="store_true", help="keep the mutated copies")
    ap.add_argument("--only", help="run one mutant by name")
    ap.add_argument("--list", action="store_true", help="list the mutants and their count")
    ap.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=1,
        help="run N mutants at once (default 1; 0 = half the CPUs). Chrome mutants still run "
        "one at a time",
    )
    args = ap.parse_args(argv)
    if args.list:
        return list_mutants()
    if args.jobs < 0:
        print(f"--jobs must be 0 or more (got {args.jobs})", file=sys.stderr)
        return 2
    mutants = [m for m in MUTANTS if not args.only or m.name == args.only]
    if not mutants:
        print(f"no mutant named {args.only!r}", file=sys.stderr)
        return 2
    jobs = min(resolve_jobs(args.jobs), len(mutants))
    if jobs > 1:
        print(f"mutcheck: {len(mutants)} mutants, {jobs} at a time", flush=True)

    def report(m: Mutant, ok: bool | None, info: str) -> None:
        mark = "SKIP" if ok is None else "OK " if ok else "FAIL"
        print(f"[{mark}] {m.name}: {info}", flush=True)

    outcomes = run_all(mutants, jobs, args.keep, report)
    failures = sum(1 for ok in outcomes if ok is False)
    skipped = sum(1 for ok in outcomes if ok is None)
    if failures:
        print(f"mutcheck: {failures} of {len(mutants)} mutants NOT caught", file=sys.stderr)
        return 1
    note = f" ({skipped} skipped: no Chrome)" if skipped else ""
    print(f"mutcheck: all {len(mutants) - skipped} mutants caught{note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
