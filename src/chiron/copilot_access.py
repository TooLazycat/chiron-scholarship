"""Optional, revocable access to application preparation for a named local stdio client."""

import os

from .application_copilot import ApplicationCopilot
from .core import ChironError, digest, identifier


def set_client_access(memory, token, client_id, scope):
    identifier(client_id)
    if scope not in ("off", "prepare", "writing"):
        raise ValueError("Unknown application preparation scope")
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Local client grants are frozen")
    with memory.db.transaction(write=True) as conn:
        owner = memory._actor(conn, token, admin=True)
        if scope == "off":
            conn.execute(
                "DELETE FROM local_copilot_access WHERE user_id=? AND client_id=?",
                (owner, client_id),
            )
        else:
            active = conn.execute(
                "SELECT permission FROM local_client_grants WHERE user_id=? AND client_id=?",
                (owner, client_id),
            ).fetchone()
            if not active or active["permission"] != "read_write":
                raise ChironError("ACCESS_DENIED", "Use an active local read-write client")
            conn.execute(
                "INSERT INTO local_copilot_access VALUES(?,?,?) ON CONFLICT(user_id,client_id) "
                "DO UPDATE SET scope=excluded.scope",
                (owner, client_id, scope),
            )
    return {"client_id": client_id, "copilot_access": scope}


def active_scope(conn, token):
    if not isinstance(token, str):
        return None
    return conn.execute(
        "SELECT a.user_id, a.scope FROM local_copilot_access a JOIN local_client_grants g "
        "ON a.user_id=g.user_id AND a.client_id=g.client_id "
        "WHERE g.token_digest=? AND g.permission='read_write'",
        (digest(token),),
    ).fetchone()


def client_scope(memory, token):
    with memory.db.transaction() as conn:
        grant = active_scope(conn, token)
        return grant["scope"] if grant else None


class LocalApplicationSession(ApplicationCopilot):
    """Internal session for the three local tools. Every transaction rechecks the grant."""

    def __init__(self, chiron, token, *, writing=False):
        super().__init__(chiron, token)
        self.writing = writing

    def _owner(self, conn):
        grant = active_scope(conn, self.token)
        if not grant or self.writing and grant["scope"] != "writing":
            raise ChironError("ACCESS_DENIED", "Local application permission required")
        return grant["user_id"]
