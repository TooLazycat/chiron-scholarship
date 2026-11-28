CREATE TABLE sources (
    id TEXT PRIMARY KEY,
    config TEXT NOT NULL
);
CREATE TABLE scans (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(id),
    observed_at TEXT NOT NULL,
    report TEXT NOT NULL
);
CREATE INDEX scans_at ON scans(source_id, observed_at, id);
CREATE TABLE opportunities (
    id TEXT PRIMARY KEY,
    canonical_url TEXT NOT NULL UNIQUE
);
CREATE TABLE observations (
    opportunity_id TEXT NOT NULL REFERENCES opportunities(id),
    source_id TEXT NOT NULL REFERENCES sources(id),
    external_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    observed_at TEXT NOT NULL,
    fields TEXT NOT NULL,
    PRIMARY KEY (opportunity_id, source_id, external_id)
);
CREATE TABLE observation_versions (
    opportunity_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    observed_at TEXT NOT NULL,
    fields TEXT NOT NULL,
    PRIMARY KEY (opportunity_id, source_id, external_id, version)
);
CREATE TABLE rules (
    source_id TEXT NOT NULL REFERENCES sources(id),
    version TEXT NOT NULL,
    config TEXT NOT NULL,
    report TEXT NOT NULL,
    parent TEXT,
    state TEXT NOT NULL CHECK (state IN ('validated','rejected')),
    PRIMARY KEY (source_id, version)
);
CREATE TABLE active_rules (
    source_id TEXT PRIMARY KEY REFERENCES sources(id),
    version TEXT NOT NULL,
    FOREIGN KEY (source_id,version) REFERENCES rules(source_id,version)
);
