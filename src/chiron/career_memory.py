import json
import os
import secrets
import uuid
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from .applications import validate_claims
from .core import ChironError, cleaned, digest, identifier, iso, json_text, now
from .credentials import new_token_file
from .infrastructure import KINDS, Database, installed_schema_version

PROFILE_TEXT = {"institution", "institution_id", "major", "enrollment", "graduation_date"}
PROFILE_LISTS = {"interests", "skills", "preferred_categories"}
EXPERIENCE_TEXT = {
    "title",
    "context",
    "task",
    "action",
    "individual_result",
    "team_result",
    "evidence_ref",
}
EXPERIENCE_STATES = {"proposed", "user_confirmed"}
APPLICATION_STATES = (
    "interested",
    "drafting",
    "review",
    "submitted",
    "interview",
    "accepted",
    "rejected",
    "withdrawn",
)
EVENT_KINDS = {"interview", "result", "reminder", "deadline"}


def _string_list(values: list, max_items: int = 30) -> list[str]:
    if not isinstance(values, list) or len(values) > max_items:
        raise ValueError("Invalid list of text values")
    return list(dict.fromkeys(cleaned(value, 100) for value in values))


def _profile(data: dict) -> dict:
    if not isinstance(data, dict) or data.keys() - (PROFILE_TEXT | PROFILE_LISTS | {"year"}):
        raise ValueError("Invalid profile fields")
    result = {key: cleaned(data[key], 200) for key in PROFILE_TEXT if key in data}
    result |= {key: _string_list(data[key]) for key in PROFILE_LISTS if key in data}
    if "enrollment" in result and result["enrollment"] not in {"enrolled", "leave", "graduated"}:
        raise ValueError("Invalid enrollment")
    if "institution_id" in result:
        identifier(result["institution_id"])
    if "graduation_date" in result and (
        len(result["graduation_date"]) != 10 or not iso(result["graduation_date"], "date")
    ):
        raise ValueError("Graduation date must use YYYY-MM-DD")
    if "year" in data:
        if type(data["year"]) is not int or not 1 <= data["year"] <= 8:
            raise ValueError("Year must be between 1 and 8")
        result["year"] = data["year"]
    return result


def _experience(data: dict) -> dict:
    if not isinstance(data, dict) or data.keys() - (EXPERIENCE_TEXT | {"tags", "status"}):
        raise ValueError("Invalid experience fields")
    result = {key: cleaned(data[key], 1000) for key in EXPERIENCE_TEXT if key in data}
    if "title" not in result or "action" not in result:
        raise ValueError("Experience title and individual action are required")
    result["tags"] = _string_list(data.get("tags", []))
    result["status"] = data.get("status", "proposed")
    if result["status"] not in EXPERIENCE_STATES:
        raise ValueError("Invalid experience confirmation status")
    return result


def _version_check(expected_version, current: int) -> None:
    if expected_version is not None and (
        type(expected_version) is not int or expected_version != current
    ):
        raise ChironError("VERSION_CONFLICT", "The stored revision has changed")


def _fields(row) -> dict:
    return json.loads(row["fields"]) | {"version": row["version"]} if row else {"version": 0}


@dataclass(frozen=True, slots=True, repr=False)
class LinkedCareerAccount:
    """An account resolved by trusted in-process authorization; never an input field."""

    account_id: str


class CareerMemory:
    def __init__(self, data_dir: Path, *, existing_only: bool = False):
        self.db = Database(
            data_dir,
            "private",
            existing_only=existing_only,
            local_private_bootstrap=not existing_only,
        )

    def create_account(self, token_file: Path | None = None) -> dict[str, str]:
        account_id = uuid.uuid4().hex
        token = secrets.token_urlsafe(32)
        destination = new_token_file(token_file, token) if token_file is not None else nullcontext()
        with destination, self.db.transaction(write=True) as connection:
            connection.execute("INSERT INTO accounts VALUES (?, ?)", (account_id, digest(token)))
        if token_file is not None:
            return {"account_id": account_id, "credential": "saved_to_new_file"}
        return {"account_id": account_id, "token": token}

    def _attach_grants(self, connection):
        path = self.db.path.parent / "remote_grants.sqlite3"
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ChironError("GRANT_UNAVAILABLE", "Invalid authorization database")
        if not path.is_file():
            return False
        connection.execute("ATTACH DATABASE ? AS linked_grants", (str(path.resolve()),))
        if connection.execute("PRAGMA linked_grants.application_id").fetchone()[0] != KINDS[
            "remote_grants"
        ] or connection.execute("PRAGMA linked_grants.user_version").fetchone()[
            0
        ] != installed_schema_version("remote_grants"):
            raise ChironError("GRANT_UNAVAILABLE", "The authorization database is incompatible")
        connection.execute("PRAGMA linked_grants.secure_delete=ON")
        return True

    def manage_remote_link(self, local_token, subject_key, scopes):
        """Create or update a local owner's keyed grant, or remove it when scopes is None."""
        if not isinstance(local_token, str):
            raise ChironError("UNAUTHORIZED", "Linking requires a local session")
        if os.environ.get("CHIRON_FREEZE") == "1":
            raise ChironError("FROZEN", "Remote grant changes are disabled during review")
        with self.db.transaction(write=True) as conn:
            owner = self._actor(conn, local_token)
            if scopes is not None:
                Database(self.db.path.parent, "remote_grants")
            if not self._attach_grants(conn):
                return False
            if scopes is None:
                changed = bool(
                    conn.execute(
                        "DELETE FROM linked_grants.grants WHERE subject_key=? AND account_id=?",
                        (subject_key, owner),
                    ).rowcount
                )
                if os.environ.get("CHIRON_FREEZE") == "1":
                    raise ChironError("FROZEN", "Remote grant changes are disabled during review")
                return changed
            previous = conn.execute(
                "SELECT account_id FROM linked_grants.grants WHERE subject_key=?", (subject_key,)
            ).fetchone()
            if previous and previous[0] != owner:
                raise ChironError(
                    "ACCESS_DENIED", "This identity binding belongs to another account"
                )
            conn.execute(
                "INSERT INTO linked_grants.grants VALUES(?,?,?) ON CONFLICT(subject_key) DO UPDATE SET scopes=excluded.scopes",
                (subject_key, owner, scopes),
            )
            if os.environ.get("CHIRON_FREEZE") == "1":
                raise ChironError("FROZEN", "Remote grant changes are disabled during review")
            return True

    @staticmethod
    def _actor(connection, token: str | LinkedCareerAccount) -> str:
        if isinstance(token, LinkedCareerAccount):
            row = connection.execute(
                "SELECT id FROM accounts WHERE id=?", (token.account_id,)
            ).fetchone()
        elif isinstance(token, str) and len(token) == 43 and token.isascii():
            row = connection.execute(
                "SELECT id FROM accounts WHERE token_digest=?", (digest(token),)
            ).fetchone()
        else:
            row = None
        if row is None:
            raise ChironError("UNAUTHORIZED", "A valid session token is required")
        return row["id"]

    @staticmethod
    def _current_profile(connection, actor: str):
        return connection.execute(
            "SELECT version, fields FROM profiles WHERE user_id=? ORDER BY version DESC LIMIT 1",
            (actor,),
        ).fetchone()

    @staticmethod
    def _current_experience(connection, actor: str, key: str):
        return connection.execute(
            "SELECT id, version, fields FROM experiences WHERE user_id=? AND id=? "
            "ORDER BY version DESC LIMIT 1",
            (actor, key),
        ).fetchone()

    @staticmethod
    def _experiences(connection, actor: str) -> list[dict]:
        rows = connection.execute(
            "SELECT id, version, fields FROM experiences e WHERE user_id=? AND version=("
            "SELECT MAX(version) FROM experiences WHERE user_id=e.user_id AND id=e.id) ORDER BY id",
            (actor,),
        )
        return [_fields(row) | {"id": row["id"]} for row in rows]

    def profile(self, account: LinkedCareerAccount) -> dict:
        with self.db.transaction() as connection:
            owner = self._actor(connection, account)
            return {"profile": _fields(self._current_profile(connection, owner))}

    def experiences(self, account: LinkedCareerAccount) -> dict:
        with self.db.transaction() as connection:
            return {"experiences": self._experiences(connection, self._actor(connection, account))}

    def read(self, token: str) -> dict:
        with self.db.transaction() as connection:
            actor = self._actor(connection, token)
            return {
                "profile": _fields(self._current_profile(connection, actor)),
                "experiences": self._experiences(connection, actor),
            }

    def put_profile(self, token: str, data: dict, expected_version: int | None = None) -> dict:
        fields = _profile(data)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token)
            current = _fields(self._current_profile(connection, actor))
            version = current.pop("version")
            _version_check(expected_version, version)
            if current != fields:
                version += 1
                connection.execute(
                    "INSERT INTO profiles VALUES (?, ?, ?)", (actor, version, json_text(fields))
                )
            return fields | {"version": version}

    def put_experience(
        self, token: str, data: dict, *, key: str | None = None, expected_version: int | None = None
    ) -> dict:
        fields = _experience(data)
        if key is not None:
            identifier(key)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token)
            row = self._current_experience(connection, actor, key) if key else None
            if key and row is None:
                raise ChironError("NOT_FOUND", "Experience not found")
            current = _fields(row)
            version = current.pop("version")
            _version_check(expected_version, version)
            key = key or uuid.uuid4().hex
            if current != fields:
                version += 1
                connection.execute(
                    "INSERT INTO experiences VALUES (?, ?, ?, ?)",
                    (actor, key, version, json_text(fields)),
                )
            return fields | {"id": key, "version": version}

    def delete_experience(self, token: str, key: str) -> dict:
        identifier(key)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token)
            if self._current_experience(connection, actor, key) is None:
                raise ChironError("NOT_FOUND", "Experience not found")
            drafts = connection.execute(
                "DELETE FROM drafts WHERE user_id=? AND EXISTS (SELECT 1 FROM draft_experiences "
                "WHERE user_id=drafts.user_id AND opportunity_id=drafts.opportunity_id "
                "AND draft_id=drafts.id AND experience_id=?)",
                (actor, key),
            ).rowcount
            connection.execute("DELETE FROM experiences WHERE user_id=? AND id=?", (actor, key))
            return {"deleted": key, "drafts_removed": drafts}

    def delete_account(self, token: str) -> dict:
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token)
            if self._attach_grants(connection):
                connection.execute("DELETE FROM linked_grants.grants WHERE account_id=?", (actor,))
            connection.execute("DELETE FROM accounts WHERE id=?", (actor,))
        return {"deleted": True}

    def export(self, token: str) -> dict:
        with self.db.transaction() as connection:
            actor = self._actor(connection, token)
            result = {"profile_versions": [], "experience_versions": [], "applications": []}
            for row in connection.execute(
                "SELECT version, fields FROM profiles WHERE user_id=? ORDER BY version",
                (actor,),
            ):
                result["profile_versions"].append(_fields(row))
            for row in connection.execute(
                "SELECT id, version, fields FROM experiences WHERE user_id=? ORDER BY id,version",
                (actor,),
            ):
                result["experience_versions"].append(_fields(row) | {"id": row["id"]})
            for row in connection.execute(
                "SELECT opportunity_id FROM applications WHERE user_id=? ORDER BY opportunity_id",
                (actor,),
            ):
                result["applications"].append(self._application(connection, actor, row[0]))
            return result

    @staticmethod
    def _application(connection, actor: str, key: str) -> dict | None:
        row = connection.execute(
            "SELECT status, updated_at FROM applications WHERE user_id=? AND opportunity_id=?",
            (actor, key),
        ).fetchone()
        if row is None:
            return None
        events = connection.execute(
            "SELECT fields FROM events WHERE user_id=? AND opportunity_id=? ORDER BY id",
            (actor, key),
        )
        drafts = connection.execute(
            "SELECT fields, review_status, reviewed_at FROM drafts "
            "WHERE user_id=? AND opportunity_id=? ORDER BY id",
            (actor, key),
        )
        return {
            "opportunity_id": key,
            **dict(row),
            "events": [json.loads(item["fields"]) for item in events],
            "drafts": [
                json.loads(item["fields"])
                | {
                    "review_status": item["review_status"],
                    "reviewed_at": item["reviewed_at"],
                }
                for item in drafts
            ],
        }

    def application(self, token: str, key: str) -> dict | None:
        identifier(key)
        with self.db.transaction() as connection:
            return self._application(connection, self._actor(connection, token), key)

    def mark_application(
        self, token: str, key: str, status: str, *, confirmed: bool = False
    ) -> dict:
        identifier(key)
        if status not in APPLICATION_STATES:
            raise ValueError("Unknown application state")
        if (
            status in {"submitted", "interview", "accepted", "rejected", "withdrawn"}
            and confirmed is not True
        ):
            raise ChironError("CONFIRMATION_REQUIRED", "Confirm the real application status")
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token)
            connection.execute(
                "INSERT INTO applications VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, opportunity_id) DO UPDATE SET "
                "status=excluded.status, updated_at=excluded.updated_at "
                "WHERE applications.status != excluded.status",
                (actor, key, status, now()),
            )
            return self._application(connection, actor, key)

    def put_event(self, token: str, key: str, data: dict) -> dict:
        identifier(key)
        if not isinstance(data, dict) or data.keys() - {"id", "kind", "value", "precision"}:
            raise ValueError("Invalid event fields")
        event_id = identifier(data.get("id", data.get("kind")))
        kind, precision = data.get("kind"), data.get("precision")
        if kind not in EVENT_KINDS or precision not in {"date", "datetime"}:
            raise ValueError("Invalid event kind or precision")
        raw_value = data.get("value")
        if precision == "date" and (not isinstance(raw_value, str) or len(raw_value) != 10):
            raise ValueError("Date-only event must use YYYY-MM-DD")
        value = iso(raw_value, precision)
        if value is None:
            raise ValueError("Event needs an ISO date or an offset-aware timestamp")
        event = {
            "id": event_id,
            "kind": kind,
            "value": value,
            "precision": precision,
            "source": "user_confirmed",
        }
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token)
            connection.execute(
                "INSERT OR IGNORE INTO applications VALUES (?, ?, ?, ?)",
                (actor, key, "interested", now()),
            )
            connection.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?) ON CONFLICT(user_id, opportunity_id, id) "
                "DO UPDATE SET fields=excluded.fields",
                (actor, key, event_id, json_text(event)),
            )
        return event

    def save_draft(self, token: str, key: str, draft: dict) -> dict:
        identifier(key)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token)
            latest = {
                experience["id"]: experience for experience in self._experiences(connection, actor)
            }
            if not validate_claims(draft["claims"], latest) or (
                draft["text"] != "\n".join(claim["sentence"] for claim in draft["claims"])
            ):
                raise ChironError(
                    "DRAFT_CONFLICT", "Draft claims changed or lack confirmed evidence"
                )
            connection.execute(
                "INSERT OR IGNORE INTO applications VALUES (?, ?, ?, ?)",
                (actor, key, "drafting", now()),
            )
            connection.execute(
                "INSERT OR IGNORE INTO drafts VALUES (?, ?, ?, ?, 'pending', NULL)",
                (actor, key, draft["id"], json_text(draft)),
            )
            for exp_id in {claim["experience_id"] for claim in draft["claims"]}:
                connection.execute(
                    "INSERT OR IGNORE INTO draft_experiences VALUES (?, ?, ?, ?)",
                    (actor, key, draft["id"], exp_id),
                )
            row = connection.execute(
                "SELECT review_status, reviewed_at FROM drafts "
                "WHERE user_id=? AND opportunity_id=? AND id=?",
                (actor, key, draft["id"]),
            ).fetchone()
            return draft | dict(row)

    def approve_draft(self, token: str, key: str, draft_id: str) -> dict:
        identifier(key)
        identifier(draft_id)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token)
            row = connection.execute(
                "SELECT fields, review_status, reviewed_at FROM drafts "
                "WHERE user_id=? AND opportunity_id=? AND id=?",
                (actor, key, draft_id),
            ).fetchone()
            if not row:
                raise ChironError("NOT_FOUND", "Draft not found")
            draft = json.loads(row["fields"])
            latest = {
                experience["id"]: experience for experience in self._experiences(connection, actor)
            }
            if not validate_claims(draft["claims"], latest) or draft["state"] != "ready_for_review":
                raise ChironError("DRAFT_CONFLICT", "Review the current evidence and length first")
            reviewed_at = row["reviewed_at"] or now()
            connection.execute(
                "UPDATE drafts SET review_status='approved',reviewed_at=? "
                "WHERE user_id=? AND opportunity_id=? AND id=?",
                (reviewed_at, actor, key, draft_id),
            )
            return draft | {"review_status": "approved", "reviewed_at": reviewed_at}
