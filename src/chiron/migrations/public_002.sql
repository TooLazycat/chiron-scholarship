CREATE TABLE collection_schedules (
    source_id TEXT PRIMARY KEY REFERENCES sources(id),
    interval_seconds INTEGER NOT NULL CHECK (interval_seconds >= 60),
    priority INTEGER NOT NULL,
    max_pages INTEGER NOT NULL CHECK (max_pages > 0),
    max_details INTEGER NOT NULL CHECK (max_details >= 0),
    next_due_at INTEGER NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    suspended_reason TEXT
);
CREATE TABLE collection_schedule_hosts (
    source_id TEXT NOT NULL REFERENCES collection_schedules(source_id),
    host TEXT NOT NULL,
    PRIMARY KEY (source_id, host)
);
CREATE TABLE collection_host_limits (
    host TEXT PRIMARY KEY,
    next_allowed_at INTEGER NOT NULL
);
CREATE TABLE collection_jobs (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES collection_schedules(source_id),
    scheduled_at INTEGER NOT NULL,
    available_at INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('queued','running','retry','succeeded','partial','failed','cancelled')),
    mode TEXT,
    rule_version TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    lease_token TEXT,
    lease_until INTEGER,
    finished_at INTEGER,
    failure_code TEXT,
    scan_id TEXT REFERENCES scans(id)
);
CREATE UNIQUE INDEX collection_one_open_source ON collection_jobs(source_id)
    WHERE state IN ('queued','running','retry');
CREATE UNIQUE INDEX collection_one_worker ON collection_jobs((1)) WHERE state='running';
CREATE INDEX collection_jobs_source ON collection_jobs(source_id, scheduled_at DESC);
CREATE TABLE collection_attempts (
    job_id TEXT NOT NULL REFERENCES collection_jobs(id),
    number INTEGER NOT NULL,
    rule_version TEXT,
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    outcome TEXT NOT NULL,
    failure_code TEXT,
    stats TEXT,
    scan_id TEXT REFERENCES scans(id),
    PRIMARY KEY (job_id, number)
);
CREATE TABLE collection_checkpoints (
    source_id TEXT NOT NULL REFERENCES sources(id),
    mode TEXT NOT NULL,
    item_id TEXT NOT NULL,
    listing_hash TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    last_seen_at INTEGER NOT NULL,
    last_selected_at INTEGER,
    last_detail_ok_at INTEGER,
    PRIMARY KEY (source_id, mode, item_id)
);
