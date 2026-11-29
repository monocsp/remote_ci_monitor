//! 자기 멈춤 시계(M5u PR4 · RW5 · RL1 · RL2 · RL26 · RL30 · RL33 · RL56, Python
//! `RemoteWorker.watchdog_tick` · `connected_age_floor` · `self_stop_threshold` · `_grace_for` 의 짝).
//!
//! 판정은 감시 스레드의 1초 틱이 한다 — heartbeat 루프가 막혀도 돈다. 경과는
//! `wgap = max(벽 경과, 단조 경과)` 다: 잠든 시간을 안 세는 단조 시계와 뒤로 가는 벽시계 어느 쪽이든
//! 하나는 실제 경과 이상이다(RL26). 표식 잡만 멈춘다 — 일반 잡은 서버가 닫아도 계속 돈다.

/// 감시 틱(초)
pub const WATCHDOG_TICK_SECONDS: f64 = 1.0;
/// heartbeat 요청 하나의 전체 기한 T_req
pub const HEARTBEAT_DEADLINE_SECONDS: i64 = 15;
/// 동시에 매달린 heartbeat 도우미의 상한
pub const HEARTBEAT_INFLIGHT_MAX: u32 = 4;
/// m = T_req + grace_J + 이 여유(결정 320)
pub const SELF_STOP_SLACK_SECONDS: i64 = 10;
/// `config.DISCONNECT_GRACE_MARGIN_SECONDS` — 얼린 G 가 없을 때 서버가 받을 수 있는 가장 짧은 G
pub const DISCONNECT_GRACE_MARGIN_SECONDS: i64 = 35;

/// L = max(T, 2H + 3·T_req + 5)(결정 335) — 연결된 워커의 `ok_at` 나이 상한
pub fn connected_age_floor(timeout_seconds: i64, heartbeat_seconds: i64) -> i64 {
    timeout_seconds.max(2 * heartbeat_seconds + 3 * HEARTBEAT_DEADLINE_SECONDS + 5) // mutcheck: rs-lower-bound-one-timeout
}

/// 문턱 G_J − m_J, m_J = T_req + grace_J + 여유(결정 320)
pub fn self_stop_threshold(grace_seconds: i64, grace_j: i64) -> i64 {
    grace_seconds - (HEARTBEAT_DEADLINE_SECONDS + grace_j + SELF_STOP_SLACK_SECONDS) // mutcheck: rs-self-stop-ignores-request-timeout
}

/// 러너의 `grace_J`. 표식 잡이면 `G_J − L − T_req − 여유` 로 자른다(§4.3). 줄였으면 (값, 참)
pub fn grace_for(conf: i64, irreversible: bool, grace_seconds: Option<i64>, floor: i64) -> (i64, bool) {
    let Some(g) = grace_seconds.filter(|_| irreversible) else { return (conf, false) };
    let cap = g - floor - HEARTBEAT_DEADLINE_SECONDS - SELF_STOP_SLACK_SECONDS;
    let grace = conf.min(cap).max(1); // mutcheck: rs-irreversible-grace-not-lowered
    (grace, grace != conf)
}

/// 감시가 보는 잡 하나
#[derive(Debug, Clone)]
pub struct Watched {
    pub job_id: u64,
    pub irreversible: bool,
    /// 얼린 G_J(없으면 서버 버그 — 가장 짧은 G 로 본다)
    pub grace_seconds: Option<i64>,
    pub grace_j: i64,
    pub stopped: bool,
}

/// 감시 한 틱(W3). 멈출 잡과 그때의 `wgap`(정수 초)
pub fn tick(ok_at: Option<(f64, f64)>, now: (f64, f64), floor: i64, jobs: &[Watched]) -> Vec<(u64, i64)> {
    let Some((ok_wall, ok_mono)) = ok_at else { return Vec::new() };
    let wgap = (now.0 - ok_wall).max(now.1 - ok_mono); // mutcheck: rs-self-stop-monotonic-only
    let mut out = Vec::new();
    for j in jobs {
        if !j.irreversible || j.stopped { // mutcheck: rs-self-stop-all-jobs
            continue;
        }
        let g = j.grace_seconds.unwrap_or(floor + DISCONNECT_GRACE_MARGIN_SECONDS);
        if wgap >= self_stop_threshold(g, j.grace_j) as f64 { // mutcheck: rs-self-stop-at-g
            out.push((j.job_id, wgap as i64));
        }
    }
    out
}

/// 감시 줄(벡터 `log_contract` 의 `self_stop_no_answer`)
pub fn no_answer_line(job_id: u64, seconds: i64) -> String {
    format!("#{job_id}: no answer from the server for {seconds}s — stopping this irreversible job before the server gives it up")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn job(irreversible: bool, grace: Option<i64>) -> Watched {
        Watched { job_id: 9, irreversible, grace_seconds: grace, grace_j: 10, stopped: false }
    }

    #[test]
    fn rl30_the_threshold_is_g_minus_request_grace_and_slack() {
        assert_eq!(self_stop_threshold(300, 10), 265);
        assert_eq!(self_stop_threshold(120, 3), 92);
    }

    #[test]
    fn rl33_the_connected_floor_is_the_larger_of_t_and_2h_3treq_5() {
        assert_eq!(connected_age_floor(60, 5), 60);
        assert_eq!(connected_age_floor(30, 5), 60);
        assert_eq!(connected_age_floor(30, 20), 90);
        assert_eq!(connected_age_floor(200, 5), 200);
    }

    #[test]
    fn rl56_the_irreversible_grace_is_lowered_to_fit() {
        assert_eq!(grace_for(10, false, Some(80), 60), (10, false));
        assert_eq!(grace_for(10, true, None, 60), (10, false));
        assert_eq!(grace_for(10, true, Some(300), 60), (10, false));
        assert_eq!(grace_for(10, true, Some(90), 60), (5, true));
        assert_eq!(grace_for(10, true, Some(70), 60), (1, true));
    }

    #[test]
    fn rl1_rw5_an_irreversible_job_stops_at_g_minus_m_and_not_before() {
        let jobs = [job(true, Some(300)), Watched { job_id: 10, ..job(false, Some(300)) }];
        let ok = Some((1000.0, 50.0));
        assert!(tick(ok, (1264.9, 314.9), 60, &jobs).is_empty());
        assert_eq!(tick(ok, (1265.0, 315.0), 60, &jobs), vec![(9, 265)]);
        assert!(tick(None, (9e9, 9e9), 60, &jobs).is_empty());
    }

    #[test]
    fn rl26_rl27_b_rw5_c_a_sleep_counts_by_the_wall_clock_and_a_wall_step_back_by_the_monotonic() {
        let jobs = [job(true, Some(300))];
        let ok = Some((1000.0, 50.0));
        // 잠들었다 깼다: 단조는 거의 그대로, 벽은 G 넘게
        assert_eq!(tick(ok, (1400.0, 51.0), 60, &jobs), vec![(9, 400)]);
        // 벽시계가 뒤로 갔다: 단조가 센다
        assert_eq!(tick(ok, (500.0, 400.0), 60, &jobs), vec![(9, 350)]);
    }

    #[test]
    fn rl2_a_stopped_job_is_not_stopped_twice_and_no_g_means_the_shortest_g() {
        let mut j = job(true, None);
        let ok = Some((0.0, 0.0));
        // G 없음 → L + 35 = 95, 문턱 95 − 35 = 60
        assert_eq!(tick(ok, (60.0, 60.0), 60, std::slice::from_ref(&j)), vec![(9, 60)]);
        j.stopped = true;
        assert!(tick(ok, (600.0, 600.0), 60, &[j]).is_empty());
        assert_eq!(
            no_answer_line(9, 265),
            "#9: no answer from the server for 265s — stopping this irreversible job before the server gives it up"
        );
    }
}
