CREATE TABLE local_copilot_access (
    user_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    scope TEXT NOT NULL CHECK (scope IN ('prepare','writing')),
    PRIMARY KEY (user_id, client_id),
    FOREIGN KEY (user_id, client_id) REFERENCES local_client_grants(user_id, client_id) ON DELETE CASCADE
);

CREATE TRIGGER clear_rotated_copilot_access
AFTER UPDATE OF permission, token_digest ON local_client_grants
BEGIN
    DELETE FROM local_copilot_access WHERE user_id = OLD.user_id AND client_id = OLD.client_id;
END;
