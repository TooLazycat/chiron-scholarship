CREATE TABLE requirement_progress (
    user_id TEXT NOT NULL,
    opportunity_id TEXT NOT NULL,
    application_id TEXT NOT NULL,
    requirement_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK(version > 0),
    source_revision TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN (
        'not_started', 'in_progress', 'user_confirmed', 'evidence_verified',
        'rejected', 'expired', 'requires_reverification'
    )),
    valid_until TEXT,
    evidence_fact_id TEXT,
    evidence_fact_version INTEGER,
    updated_at TEXT NOT NULL,
    opportunity_nomination INTEGER NOT NULL CHECK(opportunity_nomination IN (0,1)),
    PRIMARY KEY (user_id, opportunity_id, application_id, requirement_id, version),
    FOREIGN KEY (user_id, opportunity_id) REFERENCES applications(user_id, opportunity_id)
        ON DELETE CASCADE,
    CHECK ((state = 'evidence_verified' AND evidence_fact_id IS NOT NULL
            AND evidence_fact_version IS NOT NULL AND evidence_fact_version > 0)
        OR (state <> 'evidence_verified' AND evidence_fact_id IS NULL AND evidence_fact_version IS NULL))
);
