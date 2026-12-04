CREATE TABLE portfolio_sources (
    user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    format TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    source BLOB NOT NULL,
    lines TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    extraction_issue TEXT,
    PRIMARY KEY (user_id, id, version)
);
CREATE TABLE portfolio_facts (
    user_id TEXT NOT NULL,
    id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_version INTEGER NOT NULL,
    subject TEXT NOT NULL,
    field TEXT NOT NULL,
    locator TEXT NOT NULL,
    quote TEXT NOT NULL,
    value TEXT NOT NULL,
    origin TEXT NOT NULL CHECK (origin IN ('extracted','inferred')),
    PRIMARY KEY (user_id, id),
    FOREIGN KEY (user_id, source_id, source_version)
        REFERENCES portfolio_sources(user_id, id, version) ON DELETE CASCADE
);
CREATE INDEX portfolio_facts_by_source ON portfolio_facts(user_id, source_id, source_version);
CREATE TABLE portfolio_fact_reviews (
    user_id TEXT NOT NULL,
    fact_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    status TEXT NOT NULL CHECK (status IN ('proposed','user_confirmed','revoked')),
    reviewed_at TEXT NOT NULL,
    PRIMARY KEY (user_id, fact_id, version),
    FOREIGN KEY (user_id, fact_id) REFERENCES portfolio_facts(user_id, id) ON DELETE CASCADE
);
