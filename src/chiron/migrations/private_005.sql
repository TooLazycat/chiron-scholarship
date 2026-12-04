CREATE TABLE copilot_applications (
    user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    id TEXT NOT NULL,
    version INTEGER NOT NULL,
    state TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    fields TEXT NOT NULL,
    PRIMARY KEY (user_id, id)
);
CREATE TABLE copilot_events (
    user_id TEXT NOT NULL,
    application_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    state TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, application_id, version),
    FOREIGN KEY (user_id, application_id) REFERENCES copilot_applications(user_id, id) ON DELETE CASCADE
);
