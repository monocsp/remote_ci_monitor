# M5u 실기 확인 (Rust 워커로 다시 돈 m5tb 실기 · launchd 전환)

- 날짜: 2026-11-30
- 대상: 브랜치 `test/m5u-live-acceptance`. 하네스는 `scripts/acceptance/m5u_live.sh` 와
  `scripts/acceptance/m5tb_live.sh` 다. 판정마다 그 판정을 낸 하네스의 커밋이 다르다. BUILD · M5TB-RUST ·
  M5TB-IMPL 은 전체 실행의 커밋 `ee64216fae501b399adc2e7a2c6f23f354ced383` 에서 나왔다. SERVED ·
  SERVED-XATTR 과 RW29 의 모든 줄은 검증 1라운드의 고침을 담은 커밋
  `d462a15ee391171980be207b16a0f5d5b0f8d280` 에서 다시 돈 판의 것이다(아래 「판정 표」). 이 브랜치의
  `src/` 와 `rust/` 는 base 인 `dev` 의 `8e2ce6123bc134912e75630f6d6874d845b2f984` 와 같다. M5u 의
  PR1(#298), PR2(#297), PR3(#302), PR4(#311), PR5(#314), PR6(#316), PR7(#315)이 모두 머지된 판이다. 이 PR 은 하네스와 이 보고서를 더하고
  `docs/operating.md` 의 Local Network 문단과 그 잠금 시험을 이 실기의 측정으로 바꾼다(F3). `src/` 는
  바꾸지 않는다.
- 명세: `docs/m5u-workplan.md` 의 §5 PR8 행, §7.1 의 RW29 · RW30 · RL29 행이다. 문장과 종료 코드가 명세와
  다른 곳은 §13 의 PR1~PR7 표대로 구현을 기준으로 본다.
- 다시 돌리는 법: 워크트리에서 `bash scripts/acceptance/m5u_live.sh` 를 돌린다. 약 22분 걸린다. 대부분은
  m5tb 실기가 G 만료를 실제로 기다리는 시간이다. m5tb 를 `--self-test` 로만 돌리려면 `--m5tb-self-test`,
  판을 고르려면 `--only m5tb,served,launchd`, 판정 ID 표는 `--list` 다. 포트는 `M5U_PORT`(기본 8811)와
  `M5TB_PORT`(기본 8812)로 정한다.
- 종료 코드는 m5tb 하네스와 같다. FAIL 이 하나라도 있으면 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 하나라도
  있으면 3 이다. 모두 PASS 나 SKIP 이어야 0 이다. SKIP 은 사람 손이 있어야 하는 몫 하나(RW29-a-allow)뿐이다.

## 무엇을 어디서 어떻게 돌렸나

시험은 Apple Silicon Mac 한 대(macOS 27.2.1, Python 3.11.15, rcm 0.13.0, rustc 1.100.1)에서 했다. 이 Mac
에서는 운영 rcm 이 서비스로 돌며 포트 8787 을 쓴다. 하네스는 그 옆에 시험 서버를 따로 띄운다.

- 빌드: 하네스가 이 체크아웃의 `rust/` 에서 `cargo build --release --locked` 를 돌리고 나온 `rcmw` 를 시험
  폴더의 `bin/rcmw` 로 복사해 쓴다. 시험용 손잡이는 쓰지 않는다. 워커는 제품 설정 키 `implementation` ·
  `rust_binary` 와 서버 키 `worker_binaries_dir` 로만 고른다.
- 시험 폴더: `<HOME>/.local/share/rcm-devtest-m5u/live-<무작위>` 이고 m5tb 판은
  `<HOME>/.local/share/rcm-devtest-m5tb/m5u-<무작위>` 다. 둘 다 실행마다 새로 만든다. `/tmp` 아래, 운영
  경로, 이미 있는 폴더는 아무것도 만들기 전에 거절한다.
- 환경: rcm 명령은 시험 폴더 안의 `HOME` 과 XDG 폴더 넷으로, 셸의 `RCM_*` 를 비운 채 돈다(m5tb 의
  `isolate_env`). m5tb 판은 m5tb 하네스가 같은 격리를 스스로 한다.
- served 판과 launchd 판의 서버: 워크트리의 `.venv/bin/rcm serve`, `advertise = false`, `lanes = 0`,
  `worker_claim_wait_seconds = 2`. 프리셋은 `sh -c` 로 표식만 찍는 가짜 둘(`m5u-ok`, 6초 자는
  `m5u-drain`)이다. served 판은 `127.0.0.1` 에 bind 하고 `worker_binaries_dir` 에 이 빌드의 `rcmw` 와
  `SHA256SUMS` 를 둔다. launchd 판은 이 Mac 의 LAN 주소(`<lan-ip>`)에 bind 한다.
- launchd: 라벨은 `local.rcm-m5u-live.worker.<무작위>` 다. `com.remote-ci-monitor` 로 시작하면 하네스가
  멈춘다. plist 는 제품의 `cli.worker_plist` 가 만든 것에서 `Label` 만 바꾸었고 `~/Library/LaunchAgents`
  가 아니라 시험 폴더에 둔다. `launchctl bootstrap gui/<uid> <plist>` 로 올리고 `launchctl bootout` 으로
  내린다. 서비스 파일은 `rcm worker --config <worker.toml>` 을 띄우고 구현은 그 설정 파일 한 줄로만
  바꾼다(형태 A). 서비스의 `HOME` 은 시험 폴더 안이고 로그도 그 아래 `Library/Logs/rcm/worker.log` 다.
- 신호: 하네스가 띄운 서버와 워커에만, 띄울 때 적은 pid 와 시작 시각이 지금도 같을 때만 보낸다.
  launchd 워커는 `bootout` 으로만 멈춘다.
- 네트워크에 드러나는 것: launchd 판의 시험 서버는 이 Mac 의 LAN 주소(`<lan-ip>`)에 bind 한다. 그래서
  판이 도는 2~3분 동안은 같은 LAN 의 다른 기기도 그 시험 포트에 닿을 수 있다. 게이트웨이 탐침
  (RW29-a-probe)은 launchd 워커가 기본 게이트웨이(`<gateway-ip>`)의 시험 포트로 등록 요청을 보내게 한다.
  등록 요청에는 이 판의 시험 워커 토큰이 실리므로, 연결이 맺어지면 그 토큰이 게이트웨이로 나간다. 이
  토큰은 그 판의 시험 서버에만 있고 판이 끝나면 쓰지 않는다. 이 보고서의 실행들에서는 게이트웨이가 그
  포트를 받지 않아 연결이 맺어지지 않았다(Python 은 시간 초과, `rcmw` 는 `No route to host`).

운영 서버 · 운영 설정 · 운영 data_dir · 운영 launchd 라벨은 읽지도 열지도 않았다.

## 판정 표

리드가 돌린 실행은 넷이다. 시각은 모두 2026-11-30 의 UTC 다.

| 실행 | 하네스 커밋 | 판 | 시작 | 걸린 시간 | 종료 | 이 표에 쓴 줄 |
|---|---|---|---|---|---|---|
| `live-fc8ba5c1` | `ee64216fae501b399adc2e7a2c6f23f354ced383` | 전부 | 14:08:40 | 21분 41초 | 0 | BUILD · M5TB-RUST · M5TB-IMPL |
| `live-31700d1f` | `a6f567919b59be33c23246154bd906c89b03016c` | launchd | 14:33:15 | 2분 39초 | 0 | 없음(아래 고침 전의 판정) |
| `live-ac84b97c` | `d462a15ee391171980be207b16a0f5d5b0f8d280` | served | 15:10:08 | 6초 | 0 | SERVED · SERVED-XATTR |
| `live-0b89cfaa` | `d462a15ee391171980be207b16a0f5d5b0f8d280` | launchd | 15:10:36 | 2분 44초 | 3 | RW29 의 모든 줄 |

`ee64216` 과 `a6f5679` 사이에는 `m5u_live.sh` 의 시스템 로그 조회 55줄이 다르다. 첫 실행에서는 그 조회가
하네스 결함으로 돌지 않아 `a6f5679` 에서 launchd 판을 다시 돌렸다. 격리 검증 1라운드는 그 하네스의 판정
다섯이 확인한 것보다 세게 말한다고 짚었다. SERVED-XATTR 이 받은 캐시 파일이 아니라 프로세스의 파일을
읽었고, RW29-a-entry 가 시스템 로그 줄을 이 판의 `rcmw` 에 묶지 않았고, RW29-clean 이 남은 프로세스를
판정하지 않았고, RW29-c 가 Python 서비스가 썼는지 보지 않았다. 판이 중간에 돌아오면 빠진 ID 가 요약에
남지 않는 것도 있었다. 그것을 고친 `d462a15` 에서 served 판과 launchd 판만 다시 돌렸다. m5tb 판(약
20분)은 다시 돌리지 않았다. `d462a15` 이후 `scripts/` 에 바뀐 것은 `m5tb_live.sh` 의 주석 한 곳
(`e8f8f272f3c5a51aadc9a2ad1e446082a77614d3`)뿐이다.

마지막 launchd 판은 종료 3 이었다. RW29-a-entry 가 UNKNOWN 이기 때문이다(아래 표와 F6).

| 판정 ID | 행 | 확인할 결과 | 결과 | 근거 |
|---|---|---|---|---|
| BUILD | RW30 | `cargo build --release --locked` 의 `rcmw` 가 `--version` 0.13.0, arm64, ad-hoc(linker-signed), 격리 속성 없음 | PASS | `build.txt` |
| M5TB-RUST | RL29 · RW10 | Rust 워커로 돈 m5tb 실기가 FAIL 0 · UNKNOWN 0 | PASS | m5tb 실기 22 PASS, 종료 0(`m5tb-summary.txt`) |
| M5TB-IMPL | RW10 · RW35 | 그 실기의 워커가 정말 Rust 였다 | PASS | 워커 시작 28번 모두 `impl rust` · 이름 `rcmw`(`m5tb-worker-impl.tsv`) |
| SERVED | RW22 | `rust_binary` 없이 서버가 내준 `rcmw` 로 돈다 | PASS | `--check` 종료 0, `worker impl` 행이 `rust · <캐시>/rcmw · v0.13.0 · aarch64-apple-darwin · sha256 <SHA256SUMS 의 값>`, 등록 · `impl rust` · 프로세스가 캐시의 `rcmw`, 잡 #1 succeeded(`served.txt`) |
| SERVED-XATTR | RW29 · §4.5 | 앞단이 받은 파일에 격리 속성이 붙지 않는다 | PASS | 워커가 캐시에서 돌았고, 앞단이 받은 캐시 파일 `<캐시>/rcm/workers/<sha256 앞 16자>/rcmw`(sha256 이 `SHA256SUMS` 와 같음)에 `com.apple.quarantine` 없음(`served.txt`의 `cache_file` 줄) |
| RW29-d | RW29 (d) | Python 에서 Rust 로 바꾸는 사이에 `lost` 가 없다 | PASS | Python 이 잡 #1 · #2(6초 잡, 끝나기를 기다림) → 설정만 `implementation = "rust"` → bootout · bootstrap → 같은 라벨이 `rcmw` 로 등록 · `impl rust` · 잡 #3 succeeded · 서버의 lost 0(`lw-switch.txt`) |
| RW29-c | RW29 (c) | data_dir 이 `~/Documents` · `~/Desktop` · `~/Downloads` 밖이다 | PASS | `<HOME>/.local/share/rcm-devtest-m5u/…/lw/worker-data`. 처음에 빈 그 폴더에 Python 서비스가 경로 12개를 남겼고, Python 서비스가 멈춘 뒤의 표지보다 새로운 경로 10개를 `rcmw` 서비스가 썼다(`lw-switch.txt`) |
| RW29-b-quarantine | RW29 (b) | 격리 속성 사본이 조용히 멈추지 않는다 | PASS | `--check` 종료 1 · `worker impl` 행이 속성과 `xattr -d` 를 말함, doctor 종료 1 · install 칸도 같음, 서비스 로그에 줄 2개(원인은 말하지 않음, F2), AppleSystemPolicy 거부 6번(`lw-syslog.txt`) |
| RW29-b-unsigned | RW29 (b) | 서명 없는 사본이 조용히 멈추지 않는다 | PASS | `--version` 이 SIGKILL(-9), `--check` · doctor 종료 1 과 FAIL, 서비스 로그에 줄 3개(원인은 말하지 않음, F1), AppleSystemPolicy 거부 6번 |
| RW29-a-lan | RW29 (a) | LAN 주소로 연 서버에 두 구현이 등록한다 | PASS | 같은 Mac 의 `<lan-ip>` 로 가는 연결은 `lo0` 를 지난다 |
| RW29-a-probe | RW29 (a) | 다른 LAN 호스트로 가는 연결이 어떻게 끝나는가 | PASS | Python: `timed out`(나감) · `rcmw`: `No route to host (os error 65)`(막힘, F3) |
| RW29-a-entry | RW29 (a) | 권한이 누구 이름으로 매겨지는가 | UNKNOWN | 이 판의 서비스 PID 가 `reason: NECP` 로 떨어뜨린 연결 5번, 탐침 시간 안의 `LocalNetwork: found bundle id rcmw by PID` 5번. 그러나 탐침 동안 이 판 밖의 `rcmw` 프로세스 3개가 살아 있었다(F6). LocalNetwork 줄에는 PID 가 없어 이 판의 것으로 묶을 수 없다(`lw-entry.txt`) |
| RW29-a-allow | RW29 (a) | 한 번 허용하고 다시 시작하면 등록된다 | SKIP | — (사람 손 필요, 잰 것: 위 세 줄) |
| RW29-clean | RW29 | 시험 라벨 · plist · 프로세스가 남지 않는다 | PASS | `launchctl print gui/<uid>/<라벨>` 이 not found, plist 없음, `~/Library/LaunchAgents` 에 `rcm-m5u-live` 0개, 시험 서버를 멈춘 뒤 명령줄이나 작업 폴더가 시험 폴더 안인 프로세스 0개(`lw-clean.txt`) |

RW29-b 두 줄의 PASS 는 「조용한 중단 0」 만 판정한다. 명세 RW29 (b) 는 「같은 방식으로 드러난다」 를
요구하는데 서비스 로그 줄은 두 경우 모두 원인을 말하지 않고, 서명 없는 경우는 점검과 doctor 도 다른
버전의 문제처럼 말한다. 그래서 문장의 정확성은 모자라고 그 몫은 F1 · F2 로 따로 적었다.

RW29 의 (d) 에서 「전환 전 마지막 heartbeat 와 전환 후 첫 등록 사이」 는 `live-31700d1f` 에서 3초 안팎,
`live-0b89cfaa` 에서 5초쯤이었다(`lw-switch.txt` 의 두 시각). 뒤 실행은 (c) 의 표지를 두려고 Python 서비스가
멈춘 뒤 2초를 더 기다린다. 그 사이에 도는 잡은 없었고 드레인은 도는 잡이 끝나기를 기다리는 것으로 했다
(`docs/operating.md` 「Switching a worker to Rust」 1단계).

## m5tb 실기를 Rust 워커로

m5tb 하네스는 `RCM_LIVE_WORKER_IMPL=rust` 와 `RCM_LIVE_RUST_BINARY=<시험 폴더>/bin/rcmw` 를 받으면 워커
설정마다 `implementation = "rust"` 와 `rust_binary` 를 쓴다. 나머지는 2026-11-27 의 M5t-b 실기와 같다
(`docs/acceptance/reports/2026-11-27-m5tb-acceptance.md`). 워커가 등록할 때마다 `rcm machines --machine` 의
`impl` 칸과 프로세스 이름을 적는다. 이 실행에서 워커는 28번 시작했고 28번 모두 `impl rust` 와 이름 `rcmw`
였다.

m5tb 의 실기 판정 22개가 모두 PASS 였고 FAIL 과 UNKNOWN 은 없었으며 종료 코드는 0 이었다. 하네스가 일부러
돌리지 않는 몫(단위 시험 몫과 Linux 몫)은 SKIP 이고 2026-11-27 보고서의 SKIP 표와 같다. 시작 14:08:41,
끝 14:27:38(UTC)으로 18분 57초 걸렸다. 2026-11-27 의 Python 워커 실기는 18분 46초였다.

| m5tb 판정 | 결과 | 이 실행의 하네스 줄 |
|---|---|---|
| RL50 | PASS | the late heartbeat closed nothing; the second same-group job waited |
| RL10 | PASS | the first process stopped its job, reported lost (worker_replaced) and exited 0, 2 sessions, no hold |
| RL51 | PASS | ignoring child gone: alive worker 3.801s, killed worker 3.094s, slow exit 3.643s (grace_J 3) |
| RL18 | PASS | no secret in log.txt, rcm logs, SSE, the web log route or the job document |
| RL28 | PASS | running with reason worker_unreachable_grace, no ETA, health fixed, rcm wait lines after 13.157s / 1.695s, --timeout exit 3 |
| RL28-web | PASS | 390px, en and ko, 0 page errors, banner 75px / 76px |
| RL28-cancel | PASS | top, eta and wait promise a cancel on the return; cancelled after the return |
| RL34 | PASS | default grace: gone 63.190s after the cut (threshold 62s); big grace: 52.045s (grace_J 13) |
| RL40 | PASS | finished while refused, reported after the return: succeeded, exit 0, same log |
| RL15 | PASS | identity by ps: the orphan was stopped before the next claim; a leaderless group was left alone and held |
| RL1 | PASS | command gone 62.345s after the cut (server still running), lost worker_unreachable once, rcm wait 3, hold 1 |
| RL5 | PASS | lost worker_unreachable, exit 3, process kept running and logging, no hold, one late_result (succeeded) |
| RL42 | PASS | one hold row and one hold event; the same group waited through a server restart while another group ran |
| RL8 | PASS | both cancelling, both lost worker_unreachable (exit 3); the returning worker released the hold |
| RL2 | PASS | self-stop while the server was down, lost worker_self_stopped once, rcm wait 3 |
| RL43 | PASS | (a) 0.188s (b) 3.150s (grace_J 3) (d) 0.920s, plain job alive, holds after G, released by rcm release-hold |
| RL45 | PASS | held job needs_action with no ETA; both holds in status and health; --return-on-action 4 |
| RL45-web | PASS | both holds shown, 3 lines and 'and 1 more' for at least 4 |
| RL45-empty | PASS | empty queue with an open hold: the page says the held group does not start |
| F78 | PASS | detect 0.188s · ignoring 3.150s − grace_J 3 · CPU 0.010s/30s |
| RL29 | PASS | 5 lost endings: exit 3, their sentence, one notify call each |
| RL29-web | PASS | 390px, en and ko, 0 page errors |

RL29 는 명세 §7.4 에서 「요청자 쪽(Python), 실기는 PR8 이 Rust 워커로 다시」 로 남긴 행이다. 다섯 lost 끝이
Rust 워커에서도 종료 3, `core/outcome.py` 가 그린 문장, 잡마다 알림 한 번으로 끝났다.

## RW29 launchd 전환에서 잰 것

명세 F45 는 형태 A 에서 exec 뒤 Local Network 권한이 누구 이름으로 매겨지는지를 「—」 로 남겼다. 이 실기는
그것을 두 가지 길로 쟀다.

첫째 길은 연결의 결과다. 같은 시험 라벨을 기본 게이트웨이의 시험 포트(받는 쪽이 없다)로 향하게 두고 두
구현을 차례로 띄웠다. Python 워커는 `timed out` 을 받았다. 연결 시도가 네트워크로 나갔다는 뜻이다. `rcmw` 는
`No route to host (os error 65)` 를 받았고 커널 기록은 그 연결을 `reason: NECP` 로 떨어뜨렸다고 적었다.
`EHOSTUNREACH` 는 Local Network 권한이 없는 프로세스가 받는 값이다.

둘째 길은 macOS 자신의 기록이다. 커널은 떨어뜨린 연결마다 `process: rcmw:<pid>` 와 `reason: NECP` 를 적었고,
그 pid 는 탐침 동안 `launchctl print` 가 보인 이 시험 서비스의 PID 였다(`live-0b89cfaa` 에서 5번 모두). 서비스
파일의 `ProgramArguments` 는 그대로 `rcm worker` 였지만 커널은 이 프로세스를 `rcmw` 로 적었다. 같은 탐침
시간 안에 `UserEventAgent` 가 `LocalNetwork: found bundle id rcmw by PID` 를 다섯 번 적었다. 이 줄에는 PID 가
없다. 그리고 탐침 동안 이 판 밖의 `rcmw` 프로세스 3개가 살아 있었다(F6). 그래서 하네스는 이 다섯 줄을 이
판의 것으로 묶지 않고 RW29-a-entry 를 UNKNOWN 으로 두었다. 이 프로세스들은 `live-31700d1f` 때도 이미 떠
있었으므로 그 실행의 PASS 도 같은 까닭으로 묶이지 않은 판정이었다. 권한 항목이 서비스 파일에 적힌
인터프리터가 아니라 exec 된 `rcmw` 의 것이라는 판단은 NECP 줄과 RW29-a-probe 의 결과에서 나온다.
허용 창이 떴는지, 설정 화면에 어떤 이름으로 나오는지, 허용한 뒤 등록되는지는 GUI 라 보지 못했다(RW29-a-allow
SKIP).

같은 Mac 의 LAN 주소로 연 서버에는 두 구현 모두 등록했다. `route -n get <lan-ip>` 가 `interface: lo0` 를
내므로 이 연결은 LAN 으로 나가지 않는다. 운영처럼 서버와 워커가 한 Mac 에 있으면 이 권한이 등록을 막지 않는
까닭이 이것으로 보인다.

격리 속성과 서명은 이렇게 드러났다. 커널의 AppleSystemPolicy 가 두 사본의 실행을 모두 막았다(`Security
policy would not allow process`). 서명 없는 사본은 바로 SIGKILL 로 끝났고 격리 속성 사본은 10초 안에
돌아오지 않았다. 두 경우 모두 앞단의 `--version` 확인에서 걸려 `rcmw` 로 exec 하지 않았다. 서비스는 종료 2
로 끝났고 launchd 가 10초마다 다시 띄우며 같은 한 줄을 남겼다. `rcm worker --check` 와 `rcm doctor --role
worker` 는 둘 다 종료 1 이었다. 다만 서비스 로그의 줄은 두 경우 모두 원인을 말하지 않는다. 서명 없는 경우는
점검과 doctor 의 문장도 다른 버전을 쓰라고 권한다(F1 · F2).

## RW30 증거 표

필수 체크 `rcm/ci` 는 맥미니(macOS arm64) 한 대에서 도는 rcm 잡 `rcm-ci` 가 올린다. 그래서 실행 증거가 있는
target 은 macOS arm64 하나다. Linux 와 x86_64 는 Q8 (d) 대로 「미검증」이고 서버가 내주는 목록
`SERVED_TARGETS` 에도 `aarch64-apple-darwin` 하나만 있다(§13 PR6 4번). x86_64 macOS 는 Rosetta 아래의 arm64
빌드로 갈음하지 않고 따로 적었다.

| target | 빌드 | RW1 | RW2 | RW8 | RW10 |
|---|---|---|---|---|---|
| `aarch64-apple-darwin` (macOS arm64) | rcm-ci #4538 · #4539 의 `rcmw build` 줄(아래), 이 실기의 BUILD | #4538 · #4539 의 pytest 단계 통과(ALL GREEN), 이름별 줄 없음 | #4538 · #4539 의 pytest 단계 통과(ALL GREEN), 이름별 줄 없음 | #4538 · #4539 의 pytest 단계 통과(ALL GREEN), 이름별 줄 없음 | #4538 · #4539 의 pytest 단계 통과(ALL GREEN), 이름별 줄 없음, 이 실기의 M5TB-IMPL · SERVED |
| `x86_64-apple-darwin` (macOS Intel) | 미검증 | 미검증 | 미검증 | 미검증 | 미검증 |
| `x86_64-unknown-linux-gnu` | 미검증 | 미검증 | 미검증 | 미검증 | 미검증 |
| `aarch64-unknown-linux-gnu` | 미검증 | 미검증 | 미검증 | 미검증 | 미검증 |

macOS arm64 칸의 출처는 rcm-ci 잡 4538 · 4539 로그(메인 세션이 읽음)다. 잡 로그는 운영 data_dir 에
있으므로 리드는 열지 않았다. 메인 세션이 읽기 전용 `rcm logs` 로 읽은 값을 받아 적었다. #4538 은 PR7 의
마지막 head(`c3819aa`)에서 돌았고 ALL GREEN 이었으며 2527초 걸렸다. #4539 는 PR7 을 머지한 뒤의
`dev`(`8e2ce61`)에서 돌았고 로그 끝 줄이 `::rcm::summary::ALL GREEN 8e2ce61` 이었으며 2627.5초 걸렸다.
이 PR 의 base 가 그 커밋이다. 두 잡은 `RCM_REQUIRE_RUST=1` 로 전체 시험을 돌리므로 아래 시험이 그 잡
안에서 돈다. pytest 단계는 `-q` 출력이라 시험 이름별 줄이 로그에 없다. 그래서 RW1 · RW2 · RW8 · RW10 칸에는
그 시험들을 포함한 pytest 단계가 통과했다는 것만 적었다. 앞 라운드가 받은 #4534 는 로그를 읽지 않았으므로
칸에서 뺐다.

| 잡 | 로그의 Rust 빌드 줄 |
|---|---|
| #4538 | `rcmw build: release 0.0s, test-knobs 2.3s, test 14.6s, release binary 1284384 bytes, cargo tests 324 passed` |
| #4539 | `rcmw build: release 0.1s, test-knobs 3.3s, test 19.7s, … cargo tests 324 passed` |

| 행 | 그 잡 안에서 도는 시험 |
|---|---|
| 빌드 | `tests/test_rust_build_m5u.py`(cargo build · `RCM_REQUIRE_RUST` 판정) |
| RW1 | `tests/test_rust_session_m5u.py::test_rw1_rw31_process_identity_matches_the_vector_and_the_live_process`, `tests/test_e2e_worker_impl_m5u.py::test_rw1_rw25_b_d_kill_9_and_the_other_implementation_takes_the_folder`, cargo `rw1_*`(ident.rs · worker.rs) |
| RW2 | `tests/test_rust_session_m5u.py::test_rw2_session_locks_owners_and_the_sweep` · `test_rw2_a_python_flock_and_the_rust_flock_see_each_other`, `tests/test_e2e_worker_impl_m5u.py::test_rw2_a_a_live_folder_is_left_byte_for_byte_and_its_session_id_is_never_sent`, cargo `rw2_*` |
| RW8 | `tests/test_rust_runner_m5u.py::test_rw8_the_exit_rules_codes_signals_and_clocks_are_pythons`, cargo `rw8_*`(runner.rs) |
| RW10 | `tests/test_worker_golden_m5u.py` 의 `test_rw10_*`, `tests/test_e2e_worker_impl_m5u.py::test_rw10_the_rust_worker_matches_the_golden`, `tests/test_rust_worker_m5u.py::test_rw10_rw11_the_worker_client_speaks_pythons_wire` |

예산은 이렇다. 명세가 적은 `rcm-ci` 예산은 전체 16분 안팎(960초)이고 시험 하나는 20초다. 이 예산은
지금 잡과 맞지 않는다. #4538 은 2527초(42분 7초) 걸렸다(F5). 운영 `rcm-ci` 의 시한은 오너가 2026-11-30 에
5400초로 올렸다. 아래 숫자의 출처도 rcm-ci 잡 4538 · 4539 로그(메인 세션이 읽음)다. 단계의 걸린 시간은 다음
단계가 시작한 시각까지로 셈했다.

| 단계 시작 | #4538 | #4539 |
|---|---|---|
| venv | 22:01:37 | 22:44:31 |
| pytest | 22:01:41 | 22:44:35 |
| node | 22:14:24 | 22:57:29 |
| mutcheck | 22:14:25 | 22:57:30 |
| wheel | 22:43:17 | 23:27:51 |
| smoke | 22:43:18 | 23:27:52 |
| secrets | 22:43:23 | 23:27:57 |
| pytest 단계(pytest → node) | 약 12분 43초 | 약 12분 54초 |
| mutcheck 단계(mutcheck → wheel) | 약 28분 52초 | 약 30분 21초 |
| 잡 전체 | 2527초 | 2627.5초 |
| 결과 | ALL GREEN | ALL GREEN(`::rcm::summary::ALL GREEN 8e2ce61`) |

mutcheck 는 변이 1329개를 한 번에 5개씩 돌린다. 아래는 변이마다 로그에 적힌 시간의 합이다. 5개가 함께 돌므로
이 합은 단계의 걸린 시간과 같은 값이 아니다.

| 변이 | 개수 | #4538 시간 합 | #4539 시간 합 |
|---|---|---|---|
| 전체 | 1329 | 2694초 | 2741초 |
| `rs-*`(Rust) | 239 | 776초(약 29%) | 785초 |
| `m5u-*` | 145 | 146초 | — |
| 나머지 | 945 | 1772초 | — |

#4538 의 42분 가운데 대부분은 mutcheck 전체(약 29분)다. Rust 의 몫은 cargo 빌드와 cargo 시험(#4538 에서
16.9초, #4539 에서 23.1초로 약 20초)과 Rust 변이가 변이 시간 합에서 차지하는 약 29% 다. 이 숫자를 예산과 견준
평가는 이 보고서에 적지 않는다.

이 Mac 에서 리드가 잰 값은 아래와 같다.

| 무엇 | 값 |
|---|---|
| 이 워크트리에서 처음 돈 `cargo build --release --locked`(의존성까지) | 14.5초 |
| 같은 명령을 다시 돌린 것(하네스의 BUILD) | 1초 안쪽 |
| 전체 시험 한 번(`-n 8`, `RCM_REQUIRE_RUST=1`, `PATH` 앞에 `~/.cargo/bin`) | 551초, 13018 passed · 3 skipped · 0 failed |
| 그 실행의 `Rust build` 요약 줄 | `rcmw build: release 0.2s, test-knobs 3.3s, test 16.1s, release binary 1284384 bytes, cargo tests 324 passed` |
| 그 실행에서 `tests/test_rust_*` 모듈의 시험 시간 합(8개 워커에 나뉨) | 596.8초 |
| 시험 하나로 가장 긴 것 | `tests/test_rust_build_m5u.py::test_rw27_the_build_report_reaches_the_job_log_without_s` 28.6초(`slow` 표시) |
| RW1 · RW2 · RW8 · RW10 시험 | 모두 passed. 가장 긴 것은 RW10 골든 비교 `partition` 11.6초 |

이 Mac 의 전체 시험 551초는 리드가 같은 머신에서 다른 잡과 겹쳐 돌린 값이다. rcm-ci 잡과 견줄 수 있는 값은
아니다. skipped 셋은 macOS APFS 가 이름을 접는 경우 둘과 Linux `/proc` 하나로, Rust 와 관계가 없다.

## 발견

이 PR 은 `src/` 를 바꾸지 않으므로 아래 발견은 고치지 않고 적기만 했다. F3 의 문서만 이 PR 이 고쳤다.
어디서 고칠지는 끝의 「찾은 것 · 후속」 표에 있다. 심각도는 `isolated-verifier` 의
정의를 따른 리드의 판단이고 격리 검증이 다시 매길 수 있다.

- **F1** (MED) 서명을 뗀 `rcmw` 는 실행하자마자 커널이 SIGKILL 로 끝낸다(AppleSystemPolicy 거부). 앞단은
  이것을 `rust_binary <path> reports version (none), this rcm is 0.13.0` 으로 적는다. `rcm worker --check` 의
  `worker impl` 행과 doctor 의 install 칸은 `use the rcmw of v0.13.0 (the release assets or cargo build at that
  tag), or use implementation = "python"` 이라고 권한다. 서비스는 조용히 멈추지 않고 이 줄을 재시작마다 남긴다.
  그러나 어느 줄도 서명이 없다는 것과 프로세스가 죽었다는 것을 말하지 않는다. 그래서 다른 버전의 문제처럼 읽힌다.
  RW29 (b) 는 「같은 방식으로 드러난다」를 요구하므로 문장의 정확성은 모자란다. 재현:
  `rcmw` 를 복사하고 `codesign --remove-signature <사본>` 을 한 뒤 `rust_binary = "<사본>"` 으로
  `rcm worker --check --config <worker.toml>` 을 돌린다.
- **F2** (LOW) 격리 속성(`com.apple.quarantine`)을 붙인 `rcmw` 는 실행하면 돌아오지 않는다. 하네스의 직접
  실행은 10초에 끊었다. 앞단은 `--version` 을 `VERSION_TIMEOUT_SECONDS`(10초)에 끊고 F1 과 같은
  `reports version (none)` 줄을 쓴다. `rcm worker --check` 의 `worker impl` 행과 doctor 의 install 칸은
  속성과 `xattr -d com.apple.quarantine <path>` 를 정확히 말한다. 서비스 로그만 원인을 말하지 않는다. launchd
  가 재시작할 때마다 앞단이 10초를 기다린다. 재현: 사본에 `xattr -w com.apple.quarantine
  "0081;<16진 시각>;Safari;" <사본>` 을 붙이고 F1 처럼 돌린다.
- **F3** (MED) 형태 A 로 바꾼 뒤에는 Local Network 권한을 `rcmw` 가 따로 받는다. 같은 launchd 라벨에서
  Python 워커는 기본 게이트웨이의 시험 포트로 연결이 나갔다(`timed out`). 설정만 `implementation = "rust"`
  로 바꾼 `rcmw` 는 같은 주소에 `No route to host (os error 65)` 를 받았다. 이 값은 `EHOSTUNREACH` 이고 권한이
  없는 프로세스가 받는 값이다(`docs/operating.md` 「run as a service」). 서비스 파일에 적힌 실행 파일은 그대로
  `rcm` 이다. 그런데 커널은 그 연결을 떨어뜨리며 이 서비스의 PID 를 `process: rcmw:<pid> … reason: NECP` 로
  적었다. 그래서 권한 항목은 서비스 파일의 인터프리터가 아니라 exec 된 `rcmw` 의 것으로 판단한다. 같은 시간의
  `LocalNetwork: found bundle id rcmw by PID` 다섯 줄은 PID 가 없고 다른 `rcmw` 프로세스가 함께 떠 있어 이
  판의 것으로 묶지 않았다(RW29-a-entry UNKNOWN, F6). 같은 Mac 의
  LAN 주소로 연 서버에는 두 구현 모두 등록했다. 그 주소로 가는 연결은 `lo0` 를 지나기 때문이다(`route get`).
  그래서 다른 머신의 서버를 쓰는 워커는 전환한 뒤 `rcmw` 를 허용해야 등록할 것으로 보인다. 허용한 뒤 등록하는
  것은 사람 손이 필요해 보지 못했다. 그동안 워커 로그에는 5초마다
  `register: cannot reach <server>: No route to host (os error 65) — retrying in 5s` 가 남는다.
  `docs/operating.md` 「Local Network permission」 은 어느 항목인지 아직 재지 않았다고 적고 있었다. 이 PR 이
  그 문단을 이 측정으로 바꾸었다. 명세 F45 의 「—」 칸은 얼린 명세라 메인 세션이 채운다. 허용 창의 이름과 설정
  화면의 항목은 GUI 라 보지 못했다(RW29-a-allow SKIP). 문서도 그렇게 적는다. 재현은 `--only launchd` 의
  RW29-a-probe 다.
- **F4** (LOW, 가설) 워커의 `data_dir` 을 서버의 `data_dir` 과 같은 폴더로 준 실행(`live-21e9b325`, 하네스
  결함으로 생긴 설정)에서 Python 워커는 잡 둘을 끝냈다. 같은 폴더를 이어받은 `rcmw` 는 잡 #3 을
  `the worker could not reach the server for the snapshot` 으로 끝냈고 서버에는 `lost` 로 남았다. 서버도 같은
  폴더의 `jobs/<n>/` 에 스냅숏을 두므로 두 쪽의 잡 폴더가 겹친 것으로 보인다. 원인은 증명하지 않았다. 잘못된
  설정이지만 두 구현이 다르게 행동한 경우다. 하네스는 고쳐 두 폴더를 나누었다.
- **F5** (MED, 운영) rcm-ci #4538 이 2527초 걸렸다. 명세가 적은 예산 16분 안팎과 맞지 않는다. 운영 시한은
  오너가 2026-11-30 에 5400초로 올렸다. 42분의 대부분은 mutcheck 전체(약 29분)다. Rust 의 몫은 cargo 빌드와
  시험 약 20초, 그리고 변이 시간 합의 약 29% 인 Rust 변이다. 숫자는 위 「RW30 증거 표」 에 있다.
- **F6** (LOW, 운영 관찰) 이 Mac 에는 이 실기와 상관없는 `rcmw` 프로세스 3개가 떠 있다. 실행 파일은 운영
  워커의 rcm-ci 잡 4527 작업 폴더 안의 `rcmw-runner-tests/held/<pid>/rcmw` 다. 세 프로세스의 부모는 같은
  작업 폴더의 cargo 시험 바이너리(`rust/target/debug/build/rcmw/…/out/rcmw-<해시>`)이고, 그 시험 바이너리의
  부모는 launchd(PID 1)다. 시험 바이너리의 시작 시각은 2026-11-30 07:42(UTC)다. 잡이 끝난 뒤에도 시험 바이너리와 그 자식이 남은 것으로 보인다. 원인은
  보지 않았고 운영 쪽이라 건드리지 않았다. 이 실기에서는 이 프로세스들 때문에 RW29-a-entry 의 LocalNetwork
  줄을 이 판에 묶지 못했다. 재현이 아니라 확인 명령: `ps -axo pid=,ppid=,lstart=,comm=` 에서 이름이 `rcmw` 로
  끝나는 줄.

관찰 하나를 더 적는다. 한가한 워커는 SIGTERM 을 받은 뒤 진행 중인 claim long-poll(서버의
`worker_claim_wait_seconds`, 기본 20초)이 끝나야 멈춘다. 두 구현 모두 17초쯤 걸렸으므로(리드의 따로 돌린
측정) M5u 의 차이는 아니다. 그래서 하네스의 시험 서버는 이 값을 2초로 둔다.

## 남긴 것

하네스가 띄운 것은 끝에 모두 거두었다. launchd 판을 돈 세 실행 모두 RW29-clean 이 PASS 였다. 마지막
launchd 실행(`live-0b89cfaa`)의 RW29-clean 은 시험 서버를 멈춘 뒤 명령줄이나 작업 폴더가 시험 폴더 안인
프로세스가 0개인 것까지 판정했다. 실행이 끝난 뒤 리드가 따로 확인한 명령은 아래와 같다.

```sh
launchctl print gui/$(id -u)/local.rcm-m5u-live.worker.<무작위>   # Could not find service
launchctl list | grep -c rcm-m5u                                  # 0
ls ~/Library/LaunchAgents | grep -c rcm-m5u-live                  # 0 (하네스는 여기에 쓰지 않는다)
lsof -nP -iTCP:8811 -sTCP:LISTEN; lsof -nP -iTCP:8813 -sTCP:LISTEN # 출력 없음
ps -axww -o pid=,command= | P1=live-ac84b97c P2=live-0b89cfaa \
  awk 'index($0, ENVIRON["P1"]) || index($0, ENVIRON["P2"])'      # 출력 없음
```

마지막 launchd 실행은 포트 8813 에서 돌았다. 바로 앞의 served 실행이 끝나고 10초 뒤 8811 로 시작하자
하네스의 포트 검사(`port_free`, 127.0.0.1 에 bind 해 본다)가 시작 전에 거절했기 때문이다(종료 2, 아무것도
만들지 않음). 그때 8811 에 듣는 프로세스는 없었고 `netstat` 에는 그 포트의 연결 35개가 남아 있었다. 연결의
상태는 적어 두지 않았다.

남은 것은 셋이다.

- 시험 폴더. `<HOME>/.local/share/rcm-devtest-m5u/live-*` 와 `<HOME>/.local/share/rcm-devtest-m5tb/m5u-*` 는
  증거를 담고 있어 지우지 않았다. 이 보고서의 판정이 나온 폴더는 `rcm-devtest-m5u/live-fc8ba5c1` ·
  `live-31700d1f` · `live-ac84b97c` · `live-0b89cfaa` 와 `rcm-devtest-m5tb/m5u-fc8ba5c1` 이다. 보고서가 머지된 뒤 정확한 경로로 지운다. 서버와 워커의 토큰도 이 폴더 안의
  0600 파일에 있으므로 폴더를 통째로 레포에 넣으면 안 된다.
- Local Network 의 기록. RW29-a-probe 가 `rcmw` 의 연결을 일으킬 때마다 macOS 가 허용 창을 띄웠을 수 있다.
  리드는 화면을 보지 못했다. 시스템 설정 ▸ 개인정보 보호 및 보안 ▸ 로컬 네트워크에 `rcmw` 항목이 남았다면
  사람이 지운다.
- 격리 속성 · 서명 시험이 남긴 시스템 로그. AppleSystemPolicy 기록은 macOS 가 스스로 지운다.

개인정보: 이 보고서는 홈 경로를 `<HOME>`, LAN 주소를 `<lan-ip>`, 게이트웨이를 `<gateway-ip>`, 사용자 번호를
`<uid>` 로 적었다. 사용자 이름과 호스트 이름은 적지 않았다. 증거 파일 가운데 `server.log`, `submit.err`,
`served-check.txt`, `lw-check-rust.txt`, `lw-q-*`·`lw-u-*` 의 점검 · doctor · codesign 출력에는 홈 경로(곧
사용자 이름)나 LAN 주소가 그대로 있다. 하네스의 판정 줄, `lw-*.log`, `lw-plist.xml`, `lw-syslog.txt` 는 그것을
가린다. 증거 파일은 레포에 넣지 않고 이 보고서에 해시만 적는다.

## 보지 않은 것

- Local Network 허용 창과 설정 화면의 항목, 허용한 뒤의 등록. 하네스는 GUI 를 누르지 않는다. 권한이
  누구 이름으로 매겨지는지는 연결의 결과와 시스템 로그로만 쟀고, LocalNetwork 줄은 이 판에 묶지
  못했다(RW29-a-entry UNKNOWN).
- 다른 머신에서 도는 서버. 이 실기의 서버는 모두 같은 Mac 에 있었다. 다른 LAN 호스트로 가는 길은 게이트웨이
  연결 시도 하나로만 쟀다(F3).
- Linux 와 x86_64 target. 이 Mac 에는 그 머신이 없고 명세 Q8 (d) 가 그 target 을 미검증으로 둔다.
- 브라우저로 받은 `rcmw`. 격리 속성은 하네스가 `xattr -w` 로 붙였다. 서버가 내준 파일에는 속성이 붙지
  않았다(SERVED-XATTR).
- 옛 서버에 Rust 워커를 붙이는 RW35 (f). §13 PR7 8번은 이 실기에서 볼 수 있다고 적었다. 그러나 이 하네스는 이
  빌드의 서버만 띄운다.
- TCC 의 거부. launchd 워커는 `~/Documents` 아래 워크트리의 `.venv/bin/rcm` 을 실행했고 막히지 않았다. 이
  Mac 의 Python 에 이미 허용이 있었던 것으로 보인다. 따라서 RW29-c 는 data_dir 의 자리만 본다.

## 증거 파일

전체 실행(`live-fc8ba5c1`)의 `out/` 에는 파일 43개가 있다. 파일마다 sha256 은 `out/sha256.txt` 에 있고 그
파일의 sha256 은 `aa9ff54d9ae1bf597e90dbd3ad122c100443ec3c7a858516bb8a26bd4ff2f006` 다. `--only launchd`
실행(`live-31700d1f`)의 `out/` 에는 36개가 있고 `out/sha256.txt` 의 sha256 은
`cfe020279f33b1d54ec48c861e05680786f925e031476225afc988bb1b99a9fd` 다. 고친 하네스로 다시 돈 served
실행(`live-ac84b97c`)의 `out/` 에는 14개가 있고 `out/sha256.txt` 의 sha256 은
`aaf3f031389aa6a66d85220bdd4031f6d712b1e2a694533b9353a9ae45f7cf12` 다. 같은 하네스의 launchd
실행(`live-0b89cfaa`)의 `out/` 에는 50개가 있고 `out/sha256.txt` 의 sha256 은
`62e8fec1cdedbe2f73559b3845845a3ab952f5f799ab940c7f1e997a0621e5b5` 다. m5tb 판의 `out/` 은
`<HOME>/.local/share/rcm-devtest-m5tb/m5u-fc8ba5c1/out` 에 있다. 판정을 읽을 때 여는 파일은 아래와 같다.
표의 「launchd(앞)」 은 `live-31700d1f`, 「served」 와 「launchd」 는 고친 하네스의 실행이다.

| 실행 | 파일 | 담은 것 | sha256 |
|---|---|---|---|
| 전체 | `summary.txt` | 판정 줄 13개 | `541be473867bc3d9972d281e3848a0875d75d7d33749a313a411446c5f7b2c91` |
| 전체 | `timeline.txt` | 시작 · 끝 시각 | `5d11c5400aef54401681ae20f9c1cba5048d7d5d3f1d5c2547a8c721d0c9f7f2` |
| 전체 | `build.txt` | 빌드 초 · `--version` · arch · 서명 · 격리 속성 | `eac0ae4030b1cae9f5d5186b9ddd9259822d24cb42bf457652c58b81de29dfec` |
| 전체 | `m5tb-summary.txt` | m5tb 판정 줄(실기 22 PASS, 나머지 SKIP) | `464a1fcb4357dfd6b4cc002982102f6ce2e1f9dac058c48158c2c9cc8cc681f8` |
| 전체 | `m5tb-worker-impl.tsv` | 워커 시작 28번의 이름 · pid · impl · 프로세스 이름 | `b37f9e852393800b00b84ab261fb5a9f89d2d8d7727f5f0eb319e9e0eb2a0385` |
| 전체 | `served.txt` | served 판의 `--check` 행 · 등록 · impl · 캐시 경로 · sha256 · 격리 속성 · 잡 | `1e099c4f1258313f5945ebe82213c9f3993bff6839384aa0dcef8f29118d5afd` |
| 전체 | `served-check.txt` | served 판의 `rcm worker --check` 전체 | `80a3a660bc00a81183a7acc7939e0ff2d830873eeca7ebbbb8f1413ca57761d5` |
| m5tb | `jobs.json` | m5tb 실기 잡들의 마지막 행 | `e06eda8ce3f9982602931a21d6f0f45be9035582f412501b68ccaa82f8d7ad04` |
| m5tb | `lost.tsv` | lost 로 끝난 잡마다 요약 코드와 잡 번호 | `e844ee9873e40815c6e00a20a80b5c1f30fc94b7f08414d027a09b1ad270855e` |
| launchd(앞) | `summary.txt` | 판정 줄 10개 | `c77cb6442dd793c0b24351b7ea5aef178a54969899b37c8d7fe0ed194089c431` |
| launchd(앞) | `lw-check-rust.txt` | 전환 직전 `rcm worker --check` | `2f62d707a2020a77cda14a62728bf8ccf46d039523d62d1ed77c11f4a2d99041` |
| launchd(앞) | `lw-q-doctor.txt` | 격리 속성 사본의 doctor | `33f93549daabe2743e1626f14926b6d84aaa5653ca6a638646794148d3300306` |
| launchd(앞) | `lw-u-doctor.txt` | 서명 없는 사본의 doctor | `2d6cd48b91c2bafce5b6c7a7867c34c397cf173637c3a87512d0c598c92b4060` |
| served | `summary.txt` | 판정 줄 3개(BUILD · SERVED · SERVED-XATTR) | `3cd98fbc84211b2c5c8dbc2099036e2f6bb9979027fccd0be2c7cc7fc21bdaa9` |
| served | `served.txt` | `--check` 행 · 등록 · impl · 프로세스 경로 · 받은 캐시 파일 · 그 sha256 · 격리 속성 · 잡 | `24ac4162843edbf8514be9991458dd2d8063231f010c3fed620ad74fb59ee6ca` |
| launchd | `summary.txt` | 판정 줄 10개 | `90a1d6768d08823c0dc3aff85678638ddce1abb34cb058110a2c3e5de9510263` |
| launchd | `timeline.txt` | 시작 · 끝 시각과 종료 3 | `c990bac9dbb0c5fc08d6b4ad002c3eb1fda5fabecec0ef311cf5f59adb657bf3` |
| launchd | `lw-switch.txt` | 전환 전후 등록 · pid · 프로세스 이름 · impl · 잡 · 서버의 lost 수 · data_dir 에 쓴 경로 수 | `724fd210df9784e8d6a1394a5bf61ab132867c5bce553ced1b1e3779e56e8345` |
| launchd | `lw-q-check.txt` | 격리 속성 사본의 `--check` | `1110818cc05d43b81a8c6b5e710110ddbe02f4da003b21452f1691a468bf28da` |
| launchd | `lw-u-check.txt` | 서명 없는 사본의 `--check` | `9d97ced9235211493350bbc9b655acc530d3b1d26c6ad7c604f461ed78bdf865` |
| launchd | `lw-probe-python.log` | 게이트웨이로 간 Python 워커의 로그 | `c9ed0547b39fd8076dcf0a0b325724b90e0f8bf0c7b9307eecbc2b04d0cc63b3` |
| launchd | `lw-probe-rust.log` | 게이트웨이로 간 `rcmw` 의 로그 | `982b7d2c34f0966cdb5c774c588aa0f6d1286a2889fba3600e1e6acc431ed3e9` |
| launchd | `lw-probe-rust.pids` | 탐침 동안 본 서비스 PID | `550acee1b7b96f541f4d70753ba2ee2210a2783338d2e81e5f956b714f5be868` |
| launchd | `lw-probe-rust.rcmw-pids` | 탐침 동안 이름이 `rcmw` 인 모든 프로세스의 PID | `90e915bbdf52bd531aa4488f85565e40c6d698a0b830ca5b9ba16b10fec46e7d` |
| launchd | `lw-syslog.txt` | AppleSystemPolicy · LocalNetwork · NECP 줄 22개 | `08c9ffbc976a71379b9c69a1153457effeb2980295b9803ccd76b7852c8734fd` |
| launchd | `lw-entry.txt` | 탐침 시간 · 서비스 PID · 다른 `rcmw` 수 · 묶은 줄과 묶지 않은 줄의 수 | `99709d8275ce239c809b0aaf7068e6f5c345c0582dea89b4e3b08f4177df6303` |
| launchd | `lw-clean.txt` | 라벨 · plist · LaunchAgents · 남은 프로세스 · 본 서비스 PID | `65324d6c6b2e3521b3f1555b216b8df4b0f02c073403dfdc91eaa766da1b856f` |

## 찾은 것 · 후속

위 「발견」 의 여섯을 어디서 고칠지로 모았다. 심각도는 리드의 판단이고 격리 검증이 다시 매길 수 있다.

| ID | 심각도 | 무엇 | 재현 | 어디서 고치나 |
|---|---|---|---|---|
| F1 | MED | 서명 없는 사본은 SIGKILL 로 끝나는데 앞단 · 점검 · doctor 가 다른 버전의 문제처럼 말한다 | 사본에 `codesign --remove-signature` 를 하고 `rust_binary` 로 준 뒤 `rcm worker --check --config <worker.toml>` | `src/` 문구의 후속 PR(`worker_launch.py:214` 의 버전 줄, `doctor.py:571` 의 고치는 법) |
| F2 | LOW | 격리 속성 사본은 서비스 로그가 원인을 말하지 않고 재시작마다 10초를 기다린다 | 사본에 `xattr -w com.apple.quarantine "0081;<16진 시각>;Safari;"` 를 붙이고 F1 처럼 돌린다 | `src/` 문구의 후속 PR(같은 버전 줄) |
| F3 | MED | 형태 A 로 바꾼 뒤 Local Network 권한은 `rcmw` 가 따로 받는다 | `bash scripts/acceptance/m5u_live.sh --only launchd` 의 RW29-a-probe · RW29-a-entry | 이 PR 의 문서(`docs/operating.md` 「Local Network permission」 · 「Run as a service」, 커밋 `18da69cb7ca641ecc440f7f2a6a0032dc685384f`). 검증 1라운드 뒤 잰 만큼으로 낮춘 커밋은 `21d9b878f023cdb8beee90673457e16e9de6dfc0` · `1cb1f3cee36a46c4472c29bb2fc5283f7b9c0770` 이다. 명세 F45 칸은 메인 세션 |
| F4 | LOW, 가설 | 워커와 서버의 data_dir 이 같을 때 Python 과 `rcmw` 가 다르게 끝난다 | 서버 data_dir 과 워커 data_dir 을 같은 폴더로 둔 launchd 판(`live-21e9b325`) | 원인 증명부터 하는 후속 |
| F5 | MED, 운영 | rcm-ci #4538 이 2527초로 명세의 예산 16분 안팎과 맞지 않는다 | rcm-ci 잡 4538 · 4539 로그 | 숫자는 「RW30 증거 표」. 운영 시한은 오너가 5400초로 올렸다(2026-11-30). 명세의 예산 문구는 메인 세션 |
| F6 | LOW, 운영 관찰 | rcm-ci 잡 4527 의 cargo 시험 바이너리와 `rcmw` 자식 셋이 부모 launchd 로 남아 있다. RW29-a-entry 가 UNKNOWN 인 까닭이다 | `ps -axo pid=,ppid=,lstart=,comm=` 에서 이름이 `rcmw` 로 끝나는 줄 | 원인을 보는 후속(운영 워커 쪽). 그 프로세스가 없을 때 `--only launchd` 를 다시 돌리면 RW29-a-entry 를 다시 판정할 수 있다 |

검증 1라운드가 짚었지만 이번 라운드에서 미룬 하네스 쪽 셋도 적는다. 셋 다 판정을 PASS 쪽으로 기울이지
않는다.

| ID | 무엇 | 어디서 고치나 |
|---|---|---|
| H1 | 하네스가 SIGTERM 만 받으면 m5tb 자식 하네스가 끝날 때까지 정리가 늦는다(B4 · A9) | 하네스 후속 |
| H2 | `port_free` 가 127.0.0.1 만 보고 LAN 주소의 같은 포트는 보지 않는다(B5). 그 포트가 쓰이고 있으면 서버가 뜨지 않아 FAIL 쪽으로 끝난다 | 하네스 후속 |
| H3 | `m5tb_live.sh` 의 Rust 갈래(`RCM_LIVE_WORKER_IMPL=rust`)를 잠그는 pytest 가 없다(A11) | 하네스 후속 |
