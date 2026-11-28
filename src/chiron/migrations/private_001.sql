CREATE TABLE accounts (
    id TEXT PRIMARY KEY,
    token_digest TEXT NOT NULL UNIQUE
);
CREATE TABLE profiles (
    user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    fields TEXT NOT NULL,
    PRIMARY KEY (user_id, version)
);
CREATE TABLE experiences (
    user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    version INTEGER NOT NULL,
    fields TEXT NOT NULL,
    PRIMARY KEY (user_id, id, version)
);
CREATE TABLE applications (
    user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    opportunity_id TEXT NOT NULL,
    status TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, opportunity_id)
);
CREATE TABLE events (
    user_id TEXT NOT NULL,
    opportunity_id TEXT NOT NULL,
    id TEXT NOT NULL,
    fields TEXT NOT NULL,
    PRIMARY KEY (user_id, opportunity_id, id),
    FOREIGN KEY (user_id, opportunity_id)
        REFERENCES applications(user_id, opportunity_id) ON DELETE CASCADE
);
CREATE TABLE drafts (
    user_id TEXT NOT NULL,
    opportunity_id TEXT NOT NULL,
    id TEXT NOT NULL,
    fields TEXT NOT NULL,
    review_status TEXT NOT NULL,
    reviewed_at TEXT,
    PRIMARY KEY (user_id, opportunity_id, id),
    FOREIGN KEY (user_id, opportunity_id)
        REFERENCES applications(user_id, opportunity_id) ON DELETE CASCADE
);
CREATE TABLE draft_experiences (
    user_id TEXT NOT NULL,
    opportunity_id TEXT NOT NULL,
    draft_id TEXT NOT NULL,
    experience_id TEXT NOT NULL,
    PRIMARY KEY (user_id, opportunity_id, draft_id, experience_id),
    FOREIGN KEY (user_id, opportunity_id, draft_id)
        REFERENCES drafts(user_id, opportunity_id, id) ON DELETE CASCADE
);
