CREATE TABLE qualification_records (
    user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version > 0),
    updated_at TEXT NOT NULL,
    fields TEXT NOT NULL,
    PRIMARY KEY (user_id, id, version)
);

CREATE TABLE local_qualification_access (
    user_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    token_digest TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN ('read','write')),
    PRIMARY KEY(user_id, client_id),
    FOREIGN KEY(user_id, client_id) REFERENCES local_client_grants(user_id, client_id) ON DELETE CASCADE
);
