"""독립적으로 승인한 로컬 클라이언트에만 자격 기록 권한을 부여한다."""

import os

from .career_memory import CareerMemory
from .core import ChironError, digest, identifier


def _grant_scope(conn, token, permission):
    row = conn.execute(
        "SELECT scope FROM local_qualification_access WHERE token_digest=?",
        (digest(token),),
    ).fetchone()
    if not row:
        return None
    return "read" if permission == "read_only" else row["scope"]


def local_scope(memory, token):
    with memory.db.transaction() as conn:
        try:
            _, permission = CareerMemory._local_principal(conn, token)
        except ChironError as error:
            if error.code == "UNAUTHORIZED":
                return None
            raise
        return "owner" if permission == "owner" else _grant_scope(conn, token, permission)


def principal(conn, token, *, write=False, sensitive=False):
    owner, permission = CareerMemory._local_principal(conn, token)
    if permission == "owner":
        return owner
    scope = _grant_scope(conn, token, permission)
    if not scope or sensitive or (write and scope != "write"):
        raise ChironError("ACCESS_DENIED", "이 작업에 필요한 로컬 자격 기록 권한이 없습니다.")
    return owner


def set_qualification_access(memory, token, client_id, scope):
    identifier(client_id)
    if scope not in ("off", "read", "write"):
        raise ValueError("자격 기록 권한은 off, read, write 중 하나여야 합니다.")
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "검토 기간에는 권한을 변경할 수 없습니다.")
    with memory.db.transaction(write=True) as conn:
        owner = memory._actor(conn, token, admin=True)
        if scope == "off":
            conn.execute(
                "DELETE FROM local_qualification_access WHERE user_id=? AND client_id=?",
                (owner, client_id),
            )
        else:
            grant = conn.execute(
                "SELECT permission,token_digest FROM local_client_grants "
                "WHERE user_id=? AND client_id=?",
                (owner, client_id),
            ).fetchone()
            if not grant or scope == "write" and grant["permission"] != "read_write":
                raise ChironError("ACCESS_DENIED", "기존 클라이언트 키의 권한을 확인하세요.")
            conn.execute(
                "INSERT INTO local_qualification_access(user_id,client_id,token_digest,scope) "
                "VALUES(?,?,?,?) ON CONFLICT(user_id,client_id) DO UPDATE SET "
                "token_digest=excluded.token_digest,scope=excluded.scope",
                (owner, client_id, grant["token_digest"], scope),
            )
    return {"client_id": client_id, "qualification_access": scope}
