ALTER TABLE collection_schedules ADD COLUMN repair_policy TEXT NOT NULL DEFAULT 'manual'
    CHECK(repair_policy IN ('manual','propose','activate_validated'));
CREATE TABLE collection_repairs (
    job_id TEXT PRIMARY KEY REFERENCES collection_jobs(id),
    source_id TEXT NOT NULL REFERENCES sources(id),
    original_version TEXT NOT NULL,
    original_event INTEGER NOT NULL,
    mode TEXT NOT NULL,
    policy TEXT NOT NULL CHECK(policy IN ('propose','activate_validated')),
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    state TEXT NOT NULL CHECK(state IN ('running','proposed','activated','failed','interrupted','cancelled')),
    diagnostic TEXT NOT NULL,
    candidate_version TEXT,
    report TEXT NOT NULL DEFAULT '{}',
    followup_state TEXT NOT NULL DEFAULT 'none' CHECK(followup_state IN ('none','pending','recollected','failed')),
    followup_scan_id TEXT REFERENCES scans(id),
    UNIQUE(source_id,original_version,mode)
);
CREATE INDEX collection_repairs_followup ON collection_repairs(source_id,mode,candidate_version,followup_state);
