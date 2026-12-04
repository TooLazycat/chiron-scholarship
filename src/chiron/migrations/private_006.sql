CREATE TABLE eligibility_contexts (
    user_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK(version > 0),
    fields TEXT NOT NULL,
    consent_fields TEXT NOT NULL
);
