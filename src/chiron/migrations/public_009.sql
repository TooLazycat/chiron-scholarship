-- Backfill historical collection diagnostics and queue later scans in their ingest transaction.
CREATE VIEW skill_failed_scans AS
SELECT id, json_extract(report,'$.mode') AS mode FROM scans
WHERE CASE WHEN json_valid(report) THEN
    length(id)=32 AND id NOT GLOB '*[^a-f0-9]*'
    AND json_extract(report,'$.mode') IN ('live','live_snapshot','fixture')
    AND json_extract(report,'$.status') IN
        ('PARTIAL','DEGRADED','BLOCKED','LOGIN_REQUIRED','RATE_LIMITED','PARSER_FAILED','UNSUPPORTED','UNVERIFIED')
    AND (json_type(report,'$.failure_code')='text' OR json_type(report,'$.stages.failures')='array')
END;
CREATE TABLE skill_scan_queue (
    scan_id TEXT PRIMARY KEY REFERENCES scans(id) ON DELETE CASCADE,
    mode TEXT NOT NULL
);
CREATE INDEX skill_scan_queue_mode ON skill_scan_queue(mode);
INSERT INTO skill_scan_queue SELECT id,mode FROM skill_failed_scans;
CREATE TRIGGER queue_skill_diagnostic AFTER INSERT ON scans BEGIN
    INSERT INTO skill_scan_queue SELECT id,mode FROM skill_failed_scans WHERE id=NEW.id;
END;
CREATE TABLE skill_observed_needs (
    mode TEXT NOT NULL, code TEXT NOT NULL, observations INTEGER NOT NULL,
    scan_id TEXT NOT NULL REFERENCES scans(id),
    PRIMARY KEY(mode,code)
);
CREATE TABLE skill_monitor_runs (
    id INTEGER PRIMARY KEY, mode TEXT NOT NULL, name TEXT NOT NULL,
    revision_key TEXT NOT NULL, suite_key TEXT NOT NULL, scan_id TEXT NOT NULL REFERENCES scans(id),
    code TEXT NOT NULL, started_at TEXT NOT NULL, lease_until INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('RUNNING','FINISHED','INTERRUPTED','SUPERSEDED')),
    finished_at TEXT, result TEXT, next_action TEXT
);
CREATE INDEX skill_monitor_history ON skill_monitor_runs(name,id DESC);
CREATE INDEX skill_monitor_cache ON skill_monitor_runs(mode,name,revision_key,suite_key,id DESC);
CREATE UNIQUE INDEX skill_monitor_running ON skill_monitor_runs(mode,name,revision_key,suite_key)
    WHERE state='RUNNING';
