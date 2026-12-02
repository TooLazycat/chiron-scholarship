CREATE TABLE skill_advisory_reviews (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    source_revision TEXT NOT NULL,
    records_sha256 TEXT NOT NULL,
    blockers TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    UNIQUE(name, version, source_revision)
);
CREATE INDEX skill_current_advisory ON skill_advisory_reviews(name, version, id DESC);
