CREATE TABLE eligibility_supplements (
    opportunity_id TEXT NOT NULL REFERENCES opportunities(id),
    task_sha256 TEXT NOT NULL,
    evidence TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    PRIMARY KEY (opportunity_id, task_sha256)
);
