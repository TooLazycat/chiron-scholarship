CREATE TABLE local_client_grants (
    user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    client_id TEXT NOT NULL,
    permission TEXT NOT NULL CHECK (permission IN ('read_only','read_write')),
    token_digest TEXT NOT NULL UNIQUE,
    PRIMARY KEY (user_id, client_id)
);

CREATE TABLE work_states (
    user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    version INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    fields TEXT NOT NULL,
    PRIMARY KEY (user_id, id, version)
);
ALTER TABLE applications ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
