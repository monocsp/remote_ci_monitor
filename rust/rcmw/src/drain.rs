//! 드레인(M5u PR5, Python `RemoteWorker` 의 「드레인 (M5q §3.3 · §14.9)」 절의 짝).
//!
//! 서버 버전이 바뀐 것을 들으면(heartbeat 의 `server_version` ③, 레인 재등록의 버전 409 ④) 새 claim
//! 을 멈춘다. 받은 잡은 끝까지 돌려 보고한다. 살아 있는 레인이 모두 잡 없이 기다리면 드레인을
//! 마치고, 워커는 넘기기 문서의 `restart` 로 같은 PID 에서 다시 실행한다(PR4 의 `restart.rs`).
//!
//! 규칙은 Python 과 같다.
//!
//! - `--once` 는 ③ 을 무시한다. 따라가지 않는 워커(고정 · installed)는 드레인하지 않고 ③ 에서 이유
//!   꼬리를 프로세스당 한 번 쓴다.
//! - 다시 실행한 지 300초 안이면 ③ 에서 드레인하지 않는다(고리 막기, 한 줄). ④ 는 창과 상관없다.
//! - 서버가 지금 버전으로 돌아오면 드레인을 취소하고 레인이 다시 claim 한다. 세 번째 버전이면
//!   목표를 마지막 값으로 바꾼다.
//! - 멈춤(신호 · `--once`)이 드레인을 이긴다 — 멈추는 중이면 드레인을 마치지 않는다.
//!
//! 이 모듈은 상태 기계만 가진다. 시계와 로그는 부르는 쪽이 넘긴다(시험이 손으로 민다).

use std::collections::BTreeSet;
use std::sync::Mutex;

use crate::outbox::json::Value;
use crate::restart::RESTART_WINDOW_SECONDS;
use crate::sender::lock;

/// 드레인 중인 레인이 제 잡의 보고 큐가 비기를 기다리는 상한(Python `DRAIN_REPORT_SECONDS`)
pub const DRAIN_REPORT_SECONDS: f64 = 60.0;
/// 드레인 중인 레인이 claim 없이 한 번 기다리는 시간(Python `DRAIN_WAIT_SECONDS`)
pub const DRAIN_WAIT_SECONDS: f64 = 1.0;
/// Python `DRAINING`
pub const DRAINING: &str = "draining: no new claims, restarting when running jobs finish";
/// 드레인 끝의 줄 머리(Python `cmd_worker`)
pub const DRAINED: &str = "drained — restarting through the installed rcm for v";

/// Python `follow.clean` — 제어 문자(C0 · DEL · C1)를 지우고 64자로 자른다
pub fn clean(value: &str) -> String {
    value.chars().filter(|c| !(*c < '\u{20}' || ('\u{7f}'..='\u{9f}').contains(c))).take(64).collect()
}

/// `_heard_server_version` · `_begin_drain` 이 보는 워커의 설정
#[derive(Debug, Clone, Default)]
pub struct Policy {
    pub once: bool,
    /// 버전이 바뀌면 드레인하고 다시 실행하나(넘기기 문서의 `following`)
    pub following: bool,
    pub follow_tail: Option<String>,
}

#[derive(Debug, Default)]
struct State {
    draining: bool,
    done: bool,
    follow_to: Option<String>,
    idle: BTreeSet<u32>,
    window_said: bool,
    tail_said: bool,
    malformed_said: bool,
    restart_for: Option<String>,
    /// 옛 메인이 알린 새 메인의 주소 — 드레인을 마치면 앞단으로 다시 실행해 그 주소로 간다(M9 PR2)
    moved_to: Option<String>,
}

/// 드레인 상태(Python `draining` · `_drain_lock` · `_drain_done` · `follow_to` · `_idle_lanes` ·
/// `restart_for`)
#[derive(Debug)]
pub struct Drain {
    policy: Policy,
    /// 다시 실행한 시각(epoch 초) — 프로세스가 시작할 때 한 번 읽는다(§14 B질문9)
    restarted_at: Option<f64>,
    st: Mutex<State>,
}

impl Drain {
    pub fn new(policy: Policy, restarted_at: Option<f64>) -> Drain {
        Drain { policy, restarted_at, st: Mutex::new(State::default()) }
    }

    pub fn draining(&self) -> bool {
        lock(&self.st).draining
    }

    /// 드레인을 마쳤고 다시 실행할 버전(`--once` 면 없음)
    pub fn restart_for(&self) -> Option<String> {
        lock(&self.st).restart_for.clone()
    }

    /// 옛 메인이 새 메인으로 옮겨 갔다고 알렸다(503 `handed_over` 의 `to_url`, M9 PR2). 드레인을 시작하고
    /// 처음 알림이면 참이다 — 버전 따라가기와 달리 `--once` · 300초 창 · 따라가지 않는 설정과 상관없이
    /// 옮긴 곳으로 다시 시작한다(서버가 사라진 것은 옮긴 것이다). 둘째 알림은 처음 것을 바꾸지 않는다
    pub fn moved(&self, to: &str) -> bool {
        let mut st = lock(&self.st);
        if st.done || st.moved_to.is_some() {
            return false;
        }
        st.moved_to = Some(to.to_string());
        st.draining = true;
        true
    }

    /// 옮겨 갈 새 메인의 주소(알림을 받았으면)
    pub fn moved_to(&self) -> Option<String> {
        lock(&self.st).moved_to.clone()
    }

    /// 재실행한 지 `RESTART_WINDOW_SECONDS` 안이면 지난 초
    fn restarted_ago(&self, now: f64) -> Option<f64> {
        let at = self.restarted_at?;
        let ago = now - at;
        (ago < RESTART_WINDOW_SECONDS).then_some(ago.max(0.0)) // mutcheck: rs-m5q-worker-drain-window-removed
    }

    /// heartbeat 응답의 `server_version`(③). 없거나 `null` 이면 옛 서버 — 아무것도 하지 않는다
    pub fn heard(&self, version: Option<&Value>, mine: &str, now: f64, log: &dyn Fn(&str)) {
        let Some(v) = version.filter(|v| **v != Value::Null) else { return };
        let Some(version) = v.as_str().filter(|s| crate::worker::valid_version(s)) else {
            let mut st = lock(&self.st);
            if !st.malformed_said {
                st.malformed_said = true;
                drop(st);
                log("ignoring a malformed server_version from the server");
            }
            return;
        };
        if self.policy.once {
            return; // `--once` 는 ③ 을 무시한다(§14 B질문4)
        }
        if !self.policy.following {
            let mut st = lock(&self.st);
            if let Some(tail) = self.policy.follow_tail.as_deref().filter(|t| !t.is_empty()) {
                if version != mine && !st.tail_said {
                    st.tail_said = true;
                    drop(st);
                    log(&format!("server v{} — {tail}", clean(version)));
                }
            }
            return;
        }
        let mut st = lock(&self.st);
        if st.done {
            return;
        }
        if version == mine {
            if st.draining {
                // 서버가 지금 도는 버전으로 돌아왔다 — 레인은 다시 claim 한다(§14 B질문8)
                st.draining = false;
                st.follow_to = None;
                drop(st);
                log(&format!("server runs v{} again — drain cancelled", clean(version)));
            }
            return;
        }
        if st.draining {
            Self::retarget(&mut st, version, log);
            return;
        }
        if let Some(ago) = self.restarted_ago(now) {
            // 재실행한 지 300초 안이다 — 고리를 막는다. 창이 끝나면 다음 heartbeat 에서 드레인한다
            if !st.window_said {
                st.window_said = true;
                drop(st);
                log(&format!("server runs v{} — not draining: restarted {}s ago", clean(version), ago as i64));
            }
            return;
        }
        Self::begin(&mut st, version, None, log);
    }

    /// 레인의 재등록이 버전 409 다(④). 300초 창과 상관없이 드레인한다 — 등록이 막힌 레인은 어차피
    /// 일을 못 한다(§3.3)
    pub fn from_lane(&self, lane: u32, version: &str, log: &dyn Fn(&str)) {
        let mut st = lock(&self.st);
        if st.done {
            return;
        }
        if st.draining {
            Self::retarget(&mut st, version, log);
            return;
        }
        Self::begin(&mut st, version, Some(lane), log);
    }

    fn begin(st: &mut State, version: &str, lane: Option<u32>, log: &dyn Fn(&str)) {
        st.follow_to = Some(version.to_string());
        st.draining = true;
        let head = lane.map(|l| format!("lane {l}: ")).unwrap_or_default();
        log(&format!("{head}server runs v{} — {DRAINING}", clean(version)));
    }

    fn retarget(st: &mut State, version: &str, log: &dyn Fn(&str)) {
        // 세 번째 버전이면 목표를 마지막 값으로 바꾼다(§14 B질문8)
        if st.follow_to.as_deref() != Some(version) {
            st.follow_to = Some(version.to_string());
            log(&format!("server now runs v{} — still draining", clean(version)));
        }
    }

    /// 드레인 중이면 이 레인을 「잡 없이 기다림」으로 적고 참. 아니면 그 표시를 지운다
    pub fn lane_waits(&self, lane: u32) -> bool {
        let mut st = lock(&self.st);
        if st.draining {
            st.idle.insert(lane);
            return true;
        }
        st.idle.remove(&lane);
        false
    }

    /// 드레인 중이고 살아 있는 레인이 모두 잡 없이 기다리면 드레인을 마친다(§3.3 의 4). 멈추는
    /// 중이면 마치지 않는다 — 멈춤(신호 · `--once`)이 드레인을 이긴다
    pub fn drained(&self, alive: &BTreeSet<u32>, stopping: bool) -> bool {
        let mut st = lock(&self.st);
        if !st.draining || st.done || stopping {
            return false;
        }
        if !alive.is_subset(&st.idle) { // mutcheck: rs-m5q-worker-drain-does-not-wait
            return false;
        }
        st.done = true;
        if !self.policy.once {
            st.restart_for = st.follow_to.clone();
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;

    fn following() -> Policy {
        Policy { once: false, following: true, follow_tail: None }
    }

    struct Lines(RefCell<Vec<String>>);

    impl Lines {
        fn new() -> Lines {
            Lines(RefCell::new(Vec::new()))
        }
        fn f(&self) -> impl Fn(&str) + '_ {
            |l: &str| self.0.borrow_mut().push(l.to_string())
        }
        fn all(&self) -> Vec<String> {
            self.0.borrow().clone()
        }
    }

    fn v(s: &str) -> Value {
        Value::Str(s.into())
    }

    fn alive(lanes: &[u32]) -> BTreeSet<u32> {
        lanes.iter().copied().collect()
    }

    #[test]
    fn rw21_a_a_new_server_version_drains_and_waits_for_every_lane() {
        let d = Drain::new(following(), None);
        let lines = Lines::new();
        d.heard(Some(&v("9.9.9")), "0.13.0", 1000.0, &lines.f());
        assert!(d.draining());
        assert_eq!(lines.all(), vec![format!("server runs v9.9.9 — {DRAINING}")]);
        // 레인 1 은 잡 없이 기다리고 레인 2 는 아직 잡을 돈다 — 끝내지 않는다
        assert!(d.lane_waits(1));
        assert!(!d.drained(&alive(&[1, 2]), false));
        assert_eq!(d.restart_for(), None);
        assert!(d.lane_waits(2));
        assert!(d.drained(&alive(&[1, 2]), false));
        assert_eq!(d.restart_for().as_deref(), Some("9.9.9"));
        // 한 번만 마친다
        assert!(!d.drained(&alive(&[1, 2]), false));
    }

    #[test]
    fn rw21_a_a_dead_lane_does_not_hold_the_drain() {
        let d = Drain::new(following(), None);
        d.heard(Some(&v("9.9.9")), "0.13.0", 1000.0, &|_| {});
        assert!(d.lane_waits(2));
        // 레인 1 의 스레드는 죽었다 — 살아 있는 레인만 센다
        assert!(d.drained(&alive(&[2]), false));
    }

    #[test]
    fn rw21_c_a_restart_within_300s_does_not_drain_on_the_heartbeat() {
        let d = Drain::new(following(), Some(1000.0));
        let lines = Lines::new();
        d.heard(Some(&v("9.9.9")), "0.13.0", 1120.0, &lines.f());
        d.heard(Some(&v("9.9.9")), "0.13.0", 1130.0, &lines.f());
        assert!(!d.draining());
        assert_eq!(lines.all(), vec!["server runs v9.9.9 — not draining: restarted 120s ago".to_string()]);
        // 창이 닫히면 다음 heartbeat 에서 드레인한다
        d.heard(Some(&v("9.9.9")), "0.13.0", 1300.0, &lines.f());
        assert!(d.draining());
    }

    #[test]
    fn rw21_c_the_lane_409_drains_inside_the_window() {
        let d = Drain::new(following(), Some(1000.0));
        let lines = Lines::new();
        d.from_lane(1, "9.9.9", &lines.f());
        assert!(d.draining());
        assert_eq!(lines.all(), vec![format!("lane 1: server runs v9.9.9 — {DRAINING}")]);
    }

    #[test]
    fn rw21_d_the_server_coming_back_cancels_the_drain() {
        let d = Drain::new(following(), None);
        let lines = Lines::new();
        d.heard(Some(&v("9.9.9")), "0.13.0", 1000.0, &lines.f());
        assert!(d.lane_waits(1));
        d.heard(Some(&v("0.13.0")), "0.13.0", 1001.0, &lines.f());
        assert!(!d.draining());
        assert!(!d.lane_waits(1));
        assert!(!d.drained(&alive(&[1]), false));
        assert_eq!(lines.all()[1], "server runs v0.13.0 again — drain cancelled");
        // 셋째 버전은 목표를 바꾼다
        d.heard(Some(&v("9.9.9")), "0.13.0", 1002.0, &lines.f());
        d.heard(Some(&v("9.9.10")), "0.13.0", 1003.0, &lines.f());
        assert_eq!(lines.all()[3], "server now runs v9.9.10 — still draining");
        assert!(d.lane_waits(1));
        assert!(d.drained(&alive(&[1]), false));
        assert_eq!(d.restart_for().as_deref(), Some("9.9.10"));
    }

    #[test]
    fn rw21_e_once_ignores_the_heartbeat_and_does_not_restart_after_a_lane_409() {
        let d = Drain::new(Policy { once: true, following: true, follow_tail: None }, None);
        d.heard(Some(&v("9.9.9")), "0.13.0", 1000.0, &|_| {});
        assert!(!d.draining());
        // ④ 는 --once 에서도 드레인한다 — 그러나 다시 실행하지 않는다(종료 2 는 워커가 정한다)
        d.from_lane(1, "9.9.9", &|_| {});
        assert!(d.draining());
        assert!(d.lane_waits(1));
        assert!(d.drained(&alive(&[1]), false));
        assert_eq!(d.restart_for(), None);
    }

    #[test]
    fn rw21_e_a_pinned_worker_does_not_drain_and_says_its_tail_once() {
        let tail = "not following: pinned to 0.13.0".to_string();
        let d = Drain::new(Policy { once: false, following: false, follow_tail: Some(tail.clone()) }, None);
        let lines = Lines::new();
        d.heard(Some(&v("9.9.9")), "0.13.0", 1000.0, &lines.f());
        d.heard(Some(&v("9.9.9")), "0.13.0", 1001.0, &lines.f());
        assert!(!d.draining());
        assert_eq!(lines.all(), vec![format!("server v9.9.9 — {tail}")]);
    }

    #[test]
    fn rw21_e_a_signal_wins_over_the_drain() {
        let d = Drain::new(following(), None);
        d.heard(Some(&v("9.9.9")), "0.13.0", 1000.0, &|_| {});
        assert!(d.lane_waits(1));
        assert!(!d.drained(&alive(&[1]), true));
        assert_eq!(d.restart_for(), None);
    }

    #[test]
    fn rw21_an_old_or_malformed_server_version_changes_nothing() {
        let d = Drain::new(following(), None);
        let lines = Lines::new();
        d.heard(None, "0.13.0", 1000.0, &lines.f());
        d.heard(Some(&Value::Null), "0.13.0", 1000.0, &lines.f());
        d.heard(Some(&v("9.9.9\nx")), "0.13.0", 1000.0, &lines.f());
        d.heard(Some(&Value::Int(9)), "0.13.0", 1000.0, &lines.f());
        assert!(!d.draining());
        assert_eq!(lines.all(), vec!["ignoring a malformed server_version from the server".to_string()]);
    }

    #[test]
    fn rw34_the_drain_lines_are_the_log_contract_bytes() {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/log_contract.json");
        let doc = crate::outbox::json::parse(&std::fs::read_to_string(path).unwrap()).unwrap();
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        let expect = |id: &str| {
            let case = cases.iter().find(|c| c.get("id").and_then(Value::as_str) == Some(id)).unwrap();
            case.get("expect").and_then(Value::as_str).unwrap().to_string()
        };
        let lines = Lines::new();
        Drain::new(following(), None).heard(Some(&v("9.9.9")), "0.13.0", 1000.0, &lines.f());
        Drain::new(following(), Some(990.0)).heard(Some(&v("9.9.9")), "0.13.0", 1000.0, &lines.f());
        let got = lines.all();
        assert_eq!(got[0], expect("draining").replace("<version>", "9.9.9"));
        assert_eq!(got[1], expect("not_draining_restarted").replace("<version>", "9.9.9").replace("<seconds>", "10"));
        assert_eq!(format!("{DRAINED}9.9.9"), expect("drained_restart").replace("<version>", "9.9.9"));
    }
}
