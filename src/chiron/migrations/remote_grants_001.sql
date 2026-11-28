CREATE TABLE grants (
    subject_key TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    scopes TEXT NOT NULL
);
