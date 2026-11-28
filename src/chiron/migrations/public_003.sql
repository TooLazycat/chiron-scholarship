CREATE TABLE rule_events (
    id INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(id),
    version TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('DRAFT','TESTING','REJECTED','VALIDATED','ACTIVE','DEGRADED','DEPRECATED','ROLLED_BACK')),
    recorded_at TEXT,
    detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX rule_events_by_version ON rule_events(source_id,version,id);
INSERT INTO rule_events(source_id,version,state,recorded_at,detail)
SELECT source_id,version,upper(state),json_extract(report,'$.checked_at'),'{"origin":"v0.1 migration"}' FROM rules;
INSERT INTO rule_events(source_id,version,state,detail)
SELECT source_id,version,'ACTIVE','{"origin":"v0.1 active pointer"}' FROM active_rules;
CREATE TABLE skill_reviews (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, revision_key TEXT NOT NULL,
    state TEXT NOT NULL, reason TEXT NOT NULL, evidence TEXT NOT NULL,
    reviewed_at TEXT NOT NULL, previous TEXT NOT NULL
);
CREATE INDEX skill_reviews_lookup ON skill_reviews(name,revision_key,id);
CREATE TABLE university_candidates (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, metadata TEXT NOT NULL
);
CREATE INDEX university_candidate_names ON university_candidates(name);
