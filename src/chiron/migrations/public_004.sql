ALTER TABLE collection_schedules ADD COLUMN mode TEXT NOT NULL DEFAULT 'live'
    CHECK(mode IN ('live','live_snapshot','fixture'));
UPDATE collection_schedules
    SET mode=COALESCE((SELECT j.mode FROM collection_jobs j
        WHERE j.source_id=collection_schedules.source_id AND j.mode IS NOT NULL
        ORDER BY j.scheduled_at DESC,j.rowid DESC LIMIT 1), 'live');
UPDATE collection_jobs SET mode=(SELECT s.mode FROM collection_schedules s
    WHERE s.source_id=collection_jobs.source_id) WHERE mode IS NULL;
DROP INDEX collection_one_worker;
CREATE UNIQUE INDEX collection_worker_per_mode ON collection_jobs(mode) WHERE state='running';
ALTER TABLE collection_host_limits RENAME TO collection_previous_limits;
CREATE TABLE collection_host_limits (
    host TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('live','live_snapshot','fixture')),
    next_allowed_at INTEGER NOT NULL,
    PRIMARY KEY(host,mode)
);
INSERT INTO collection_host_limits(host,mode,next_allowed_at)
    SELECT host,'live',next_allowed_at FROM collection_previous_limits;
DROP TABLE collection_previous_limits;
