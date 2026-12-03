CREATE TABLE jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  preset TEXT NOT NULL,
  inputs_json TEXT NOT NULL,
  key TEXT NOT NULL,
  concurrency_group TEXT,
  source_json TEXT NOT NULL,
  requester_name TEXT NOT NULL,
  requester_label TEXT NOT NULL,
  state TEXT NOT NULL,
  created_at REAL NOT NULL,
  queued_at REAL,
  started_at REAL,
  finished_at REAL,
  exit_code INTEGER,
  summary TEXT,
  failed_step TEXT,
  failed_step_guessed INTEGER,
  lane INTEGER,
  tree_hash TEXT,
  sha TEXT,
  timeout_seconds INTEGER,
  cancel_requested_at REAL,
  cancel_by TEXT,
  cancel_kill_at REAL,
  cancelled_by TEXT,
  phase TEXT,
  last_output_at REAL,
  join_key TEXT,
  received_bytes INTEGER,
  last_received_at REAL,
  artifacts_purged_at REAL,
  priority INTEGER NOT NULL DEFAULT 0,
  pool TEXT NOT NULL DEFAULT 'default',
  worker_name TEXT,
  summary_code TEXT,
  summary_args TEXT,
  join_count INTEGER NOT NULL DEFAULT 0,
  -- 시작할 때 그 풀에서 돌고 있던 잡 수(자기 포함). 옛 잡은 NULL = 모른다 (M5f)
  concurrent_at_start INTEGER,
  -- 마지막으로 시작한 스텝. `failed_step` 과 달리 인과를 주장하지 않는다 (M5h)
  last_step TEXT,
  -- 실패 이름이 상한(100)을 넘어 버려진 것이 있다 (M5h)
  fail_truncated INTEGER NOT NULL DEFAULT 0,
  -- v22: 호출자가 붙인 링크(예: PR). 옛 잡은 NULL. 마이그레이션이 뒤에 붙이므로 여기서도 맨 끝이다
  link_url TEXT,
  link_label TEXT,
  -- v23(M5n): 어디서 돌 수 있나와 어디서 돌았나. 마이그레이션과 같은 차례로 맨 끝이다
  placement TEXT NOT NULL DEFAULT 'pool',
  display_pool TEXT,
  target_worker TEXT,
  concurrency_scope TEXT NOT NULL DEFAULT 'pool',
  host_key TEXT,
  fingerprint_hash TEXT,
  sample INTEGER NOT NULL DEFAULT 1,
  -- v24(M5p): 끝나면 보관함에 넣나. 제출 때 얼린다. 마이그레이션이 뒤에 붙이므로 여기서도 맨 끝이다
  keep INTEGER NOT NULL DEFAULT 0,
  -- v25(M5s): 예약(승격 시각 · 시작 마감) · 얼린 supersede 끄기 · 반복 사슬과 얼린 반복 정책.
  -- 마이그레이션과 같은 차례로 맨 끝이다
  not_before REAL,
  start_deadline REAL,
  no_supersede INTEGER NOT NULL DEFAULT 0,
  chain_id INTEGER,
  retry_of INTEGER,
  attempt INTEGER NOT NULL DEFAULT 1,
  retry_on_exit INTEGER,
  retry_interval_seconds INTEGER,
  retry_max_attempts INTEGER,
  retry_disabled INTEGER NOT NULL DEFAULT 0,
  -- v26(M5t-b §4.9): claim 한 워커 세션 · claim 때 얼린 표식과 유예 · 워커의 claim 순번 · 로그
  -- 오프셋(PR2 가 쓴다). 마이그레이션과 같은 차례로 맨 끝이다. 옛 행은 NULL = 로컬 또는 레거시
  worker_session_id TEXT,
  irreversible INTEGER,
  disconnect_grace_seconds INTEGER,
  claim_seq INTEGER,
  log_offset INTEGER,
  log_file_bytes INTEGER,
  log_complete INTEGER
);
CREATE INDEX jobs_state ON jobs(state, id);
CREATE INDEX jobs_worker ON jobs(worker_name, state);
CREATE INDEX jobs_pool ON jobs(pool);
CREATE INDEX jobs_claim ON jobs(state, pool, priority DESC, id);
CREATE INDEX jobs_recent ON jobs(state, finished_at DESC, id DESC);
CREATE INDEX jobs_join ON jobs(join_key, state);
CREATE INDEX jobs_finished ON jobs(finished_at);
CREATE INDEX jobs_key_finished ON jobs(key, finished_at DESC);
CREATE INDEX jobs_chain ON jobs(chain_id);
CREATE TABLE job_failures (
  job_id INTEGER NOT NULL,
  name   TEXT    NOT NULL,
  seq    INTEGER NOT NULL,
  PRIMARY KEY (job_id, name)
);
CREATE INDEX job_failures_name ON job_failures(name);
CREATE TABLE job_artifacts (
  job_id INTEGER PRIMARY KEY,
  state TEXT NOT NULL,
  policy_json TEXT,
  manifest_json TEXT,
  bundle_sha256 TEXT,
  file_count INTEGER,
  total_bytes INTEGER,
  bundle_bytes INTEGER,
  reserved_bytes INTEGER NOT NULL DEFAULT 0,
  skipped_count INTEGER,
  collected_at REAL,
  ready_at REAL,
  expires_at REAL,
  acked_at REAL,
  purged_at REAL,
  reason_code TEXT,
  reason_args TEXT,
  detail_json TEXT
);
CREATE INDEX job_artifacts_expiry ON job_artifacts(state, expires_at);
CREATE TABLE joiners (
  job_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  label TEXT NOT NULL,
  joined_at REAL NOT NULL,
  PRIMARY KEY (job_id, name)
);
CREATE TABLE submissions (
  job_id INTEGER NOT NULL,
  submission_id TEXT PRIMARY KEY,
  role TEXT NOT NULL,
  capability_hash TEXT NOT NULL,
  created_at REAL NOT NULL,
  participant TEXT NOT NULL
);
CREATE INDEX submissions_job ON submissions(job_id);
CREATE TABLE events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL,
  at REAL NOT NULL,
  kind TEXT NOT NULL,
  payload TEXT
);
CREATE INDEX events_job ON events(job_id, id);
CREATE TABLE tokens (
  name TEXT PRIMARY KEY,
  sha256 TEXT NOT NULL UNIQUE,
  admin INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL,
  revoked_at REAL,
  kind TEXT NOT NULL DEFAULT 'client',
  pool TEXT,
  pair_id TEXT,
  paired_host TEXT,
  paired_addr TEXT
);
CREATE UNIQUE INDEX tokens_pair_id ON tokens(pair_id);
CREATE TABLE server_state (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE blobs (
  sha256 TEXT PRIMARY KEY,
  size INTEGER NOT NULL,
  created_at REAL NOT NULL,
  last_used_at REAL NOT NULL
);
CREATE TABLE notifications (
  job_id INTEGER NOT NULL,
  notify_name TEXT NOT NULL,
  claimed_at REAL NOT NULL,
  delivered_at REAL,
  failed INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (job_id, notify_name)
);
CREATE TABLE workers (
  name TEXT PRIMARY KEY,
  pool TEXT NOT NULL,
  lanes INTEGER NOT NULL,
  host_name TEXT,
  version TEXT,
  registered_at REAL NOT NULL,
  last_seen_at REAL NOT NULL
);
CREATE TABLE releases (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  repo TEXT NOT NULL,
  build_name TEXT NOT NULL,
  kind TEXT NOT NULL,
  started_by TEXT NOT NULL,
  started_at REAL NOT NULL,
  pid INTEGER,
  log_path TEXT NOT NULL,
  exit_code INTEGER,
  finished_at REAL,
  confirmed_n INTEGER,
  confirmed_by TEXT,
  android_track TEXT,
  dry_run INTEGER NOT NULL DEFAULT 0,
  token_name TEXT,
  auto_n INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX releases_repo ON releases(repo, id DESC);
CREATE TABLE versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  repo TEXT NOT NULL,
  ios_version TEXT,
  android_version TEXT,
  state TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at REAL NOT NULL,
  last_edit_at REAL,
  expires_at REAL NOT NULL,
  asc_version_id TEXT,
  prefill_json TEXT,
  edited_json TEXT,
  error TEXT,
  create_job_id INTEGER,
  delete_job_id INTEGER,
  release_id INTEGER,
  review_job_id INTEGER,
  expiry_warned INTEGER NOT NULL DEFAULT 0,
  -- v21: `mode=upload` 잡 — 올리는 동안 행은 `running` 이다(마이그레이션이 뒤에 붙이므로 여기서도
  -- 맨 끝이다. 새 DB 와 올라온 DB 의 열 차례가 같아야 한다)
  upload_job_id INTEGER
);
CREATE INDEX versions_repo ON versions(repo, id DESC);
CREATE TABLE machines (
  worker TEXT PRIMARY KEY,
  host_key TEXT,
  display_name TEXT,
  accept_any INTEGER NOT NULL DEFAULT 1,
  fingerprint_hash TEXT,
  fingerprint_json TEXT,
  previous_json TEXT,
  changed_at REAL,
  measured_at REAL,
  generation TEXT,
  report_json TEXT
);
CREATE TABLE fingerprints (
  hash TEXT PRIMARY KEY,
  json TEXT NOT NULL,
  first_seen_at REAL NOT NULL
);
CREATE TABLE machine_checks (
  worker TEXT NOT NULL,
  preset TEXT NOT NULL,
  fingerprint_hash TEXT NOT NULL,
  job_id INTEGER,
  submitted_at REAL NOT NULL,
  auto INTEGER NOT NULL
);
CREATE INDEX machine_checks_key ON machine_checks(worker, preset, fingerprint_hash);
CREATE INDEX jobs_check ON jobs(worker_name, preset, fingerprint_hash, id);
CREATE TABLE shelf_items (job_id INTEGER PRIMARY KEY, state TEXT NOT NULL, preset TEXT NOT NULL, inputs_json TEXT, repo TEXT, branch TEXT, sha TEXT, source_mode TEXT, requester TEXT, job_state TEXT, job_finished_at REAL, requested_at REAL NOT NULL, shelved_at REAL, last_used_at REAL, stale_since REAL, deleted_at REAL, file_count INTEGER, total_bytes INTEGER, reason_code TEXT, reason_args TEXT, error_code TEXT, failed_at REAL);
CREATE INDEX shelf_items_state ON shelf_items(state, last_used_at);
CREATE INDEX shelf_items_latest ON shelf_items(preset, branch, shelved_at);
CREATE TABLE worker_sessions (id TEXT PRIMARY KEY, worker_name TEXT NOT NULL, registered_at REAL NOT NULL, fenced_at REAL, fenced_by TEXT, orphan_unverified INTEGER NOT NULL DEFAULT 0);
CREATE INDEX worker_sessions_name ON worker_sessions(worker_name, fenced_at);
CREATE TABLE irreversible_holds (job_id INTEGER PRIMARY KEY, concurrency_group TEXT NOT NULL, concurrency_scope TEXT NOT NULL, pool TEXT NOT NULL, host_key TEXT, worker_name TEXT, cause TEXT NOT NULL, created_at REAL NOT NULL, released_at REAL, release_kind TEXT, released_by TEXT, release_reason TEXT);
CREATE INDEX irreversible_holds_open ON irreversible_holds(concurrency_group) WHERE released_at IS NULL;
