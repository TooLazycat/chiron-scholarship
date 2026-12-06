import json
import os
import re
import secrets
import uuid
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .applications import competency_index, experience_links, reviewed_draft, verify_draft
from .career_documents import document_fields, duplicate_candidates
from .core import ChironError, cleaned, digest, identifier, iso, json_text, now
from .credentials import new_token_file
from .eligibility import private_financial_profile
from .eligibility_context import SENSITIVE_FIELDS, private_eligibility_context
from .infrastructure import KINDS, Database, installed_schema_version
from .qualifications import known_at, qualification_fields, record_views, reference_day

PROFILE_TEXT = {
    "institution",
    "institution_id",
    "campus",
    "major",
    "enrollment",
    "graduation_date",
    "education_level",
}
PROFILE_LISTS = {
    "interests",
    "skills",
    "preferred_categories",
    "certifications",
    "career_goals",
    "competencies",
}
EXPERIENCE_TEXT = {
    "title",
    "context",
    "task",
    "action",
    "individual_result",
    "team_result",
    "evidence_ref",
    "project",
    "role",
}
_DOCUMENT_EXPERIENCE = re.compile(
    r"career-doc:([a-zA-Z0-9_.:-]{1,128})@([1-9][0-9]{0,17})#experience:([1-9][0-9]?)"
)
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
    if "enrollment" in result and result["enrollment"] not in {
        "enrolled",
        "leave",
        "graduated",
        "expected_graduate",
        "completed",
    }:
        raise ValueError("Invalid enrollment")
    if "education_level" in result and result["education_level"] not in {
        "undergraduate",
        "graduate",
    }:
        raise ValueError("Invalid education level")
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
    if not isinstance(data, dict) or data.keys() - (
        EXPERIENCE_TEXT | {"tags", "competencies", "inferred_competencies", "status"}
    ):
        raise ValueError("Invalid experience fields")
    result = {key: cleaned(data[key], 1000) for key in EXPERIENCE_TEXT if key in data}
    if "title" not in result or "action" not in result:
        raise ValueError("Experience title and individual action are required")
    result["tags"] = _string_list(data.get("tags", []))
    for name in ("competencies", "inferred_competencies"):
        if name in data:
            result[name] = _string_list(data[name])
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

    def create_account(
        self, token_file: Path | None = None, *, only_if_empty=False
    ) -> dict[str, str]:
        account_id = uuid.uuid4().hex
        token = secrets.token_urlsafe(32)
        destination = new_token_file(token_file, token) if token_file is not None else nullcontext()
        with destination, self.db.transaction(write=True) as connection:
            if only_if_empty and connection.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
                raise ChironError(
                    "LOCAL_OWNER_EXISTS", "Use the previously created local owner credential"
                )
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
            owner = self._actor(conn, local_token, admin=True)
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
    def _local_principal(connection, token):
        if not isinstance(token, str) or len(token) != 43 or not token.isascii():
            raise ChironError("UNAUTHORIZED", "A valid session token is required")
        key = digest(token)
        owner = connection.execute(
            "SELECT id FROM accounts WHERE token_digest=?", (key,)
        ).fetchone()
        if owner:
            return owner["id"], "owner"
        grant = connection.execute(
            "SELECT user_id, permission FROM local_client_grants WHERE token_digest=?", (key,)
        ).fetchone()
        if grant:
            return grant["user_id"], grant["permission"]
        raise ChironError("UNAUTHORIZED", "A valid session token is required")

    @staticmethod
    def _actor(
        connection,
        token: str | LinkedCareerAccount,
        *,
        write=False,
        admin=False,
        revision_missing=False,
    ) -> str:
        if isinstance(token, LinkedCareerAccount):
            if admin:
                raise ChironError("ACCESS_DENIED", "Owner permission is required")
            row = connection.execute(
                "SELECT id FROM accounts WHERE id=?", (token.account_id,)
            ).fetchone()
            if row:
                return row["id"]
            raise ChironError("UNAUTHORIZED", "A valid session token is required")
        owner, permission = CareerMemory._local_principal(connection, token)
        if (admin and permission != "owner") or (write and permission == "read_only"):
            raise ChironError("ACCESS_DENIED", "This operation needs additional local permission")
        if permission == "read_write" and revision_missing:
            raise ChironError(
                "VERSION_REQUIRED", "Read the current revision before writing this record"
            )
        return owner

    def local_access(self, token) -> str:
        with self.db.transaction() as connection:
            _, permission = self._local_principal(connection, token)
            return permission

    def client_access(self, token, client_id) -> str:
        identifier(client_id)
        with self.db.transaction() as connection:
            owner, permission = self._local_principal(connection, token)
            matched = connection.execute(
                "SELECT 1 FROM local_client_grants WHERE user_id=? AND client_id=? AND token_digest=?",
                (owner, client_id, digest(token)),
            ).fetchone()
            if not matched:
                raise ChironError("ACCESS_DENIED", "Use this client's own scoped credential")
            return permission

    def grant_client(self, token, client_id, permission, token_file: Path) -> dict:
        identifier(client_id)
        if permission not in ("read_only", "read_write"):
            raise ValueError("Unsupported local client permission")
        if os.environ.get("CHIRON_FREEZE") == "1":
            raise ChironError("FROZEN", "Client grants are frozen")
        raw = secrets.token_urlsafe(32)
        with new_token_file(token_file, raw), self.db.transaction(write=True) as connection:
            owner = self._actor(connection, token, admin=True)
            connection.execute(
                "INSERT INTO local_client_grants VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, client_id) DO UPDATE SET "
                "permission=excluded.permission, token_digest=excluded.token_digest",
                (owner, client_id, permission, digest(raw)),
            )
        return {"client_id": client_id, "permission": permission, "credential": "saved_to_new_file"}

    def revoke_client(self, token, client_id) -> dict:
        identifier(client_id)
        if os.environ.get("CHIRON_FREEZE") == "1":
            raise ChironError("FROZEN", "Client grants are frozen")
        with self.db.transaction(write=True) as connection:
            owner = self._actor(connection, token, admin=True)
            changed = connection.execute(
                "DELETE FROM local_client_grants WHERE user_id=? AND client_id=?",
                (owner, client_id),
            ).rowcount
        return {"client_id": client_id, "revoked": bool(changed)}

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
    def _experiences(connection, actor: str, *, for_application: str | None = None) -> list[dict]:
        sql = "SELECT id, version, fields FROM experiences e WHERE user_id=?"
        params = [actor]
        if for_application is not None:
            sql += " AND id IN (SELECT experience_id FROM draft_experiences WHERE user_id=? AND opportunity_id=?)"
            params.extend([actor, for_application])
        rows = connection.execute(
            sql + " AND version=(SELECT MAX(version) FROM experiences "
            "WHERE user_id=e.user_id AND id=e.id) ORDER BY id",
            params,
        )
        return [_fields(row) | {"id": row["id"]} for row in rows]

    def profile(
        self, account: str | LinkedCareerAccount, *, include_financial: bool = False
    ) -> dict:
        with self.db.transaction() as connection:
            owner = self._actor(connection, account)
            profile = _fields(self._current_profile(connection, owner))
            if not include_financial or isinstance(account, LinkedCareerAccount):
                profile.pop("financial_context", None)
            return {"profile": profile}

    def experiences(self, account: LinkedCareerAccount) -> dict:
        with self.db.transaction() as connection:
            return {"experiences": self._experiences(connection, self._actor(connection, account))}

    def read(self, token: str) -> dict:
        with self.db.transaction() as connection:
            actor = self._actor(connection, token)
            profile = _fields(self._current_profile(connection, actor))
            if isinstance(token, LinkedCareerAccount):
                profile.pop("financial_context", None)
            return {
                "profile": profile,
                "experiences": self._experiences(connection, actor),
            }

    def put_profile(self, token: str, data: dict, expected_version: int | None = None) -> dict:
        fields = _profile(data)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(
                connection, token, write=True, revision_missing=expected_version is None
            )
            current = _fields(self._current_profile(connection, actor))
            version = current.pop("version")
            _version_check(expected_version, version)
            if "financial_context" in current:
                fields["financial_context"] = current["financial_context"]
            if current != fields:
                version += 1
                connection.execute(
                    "INSERT INTO profiles VALUES (?, ?, ?)", (actor, version, json_text(fields))
                )
            result = fields | {"version": version}
            if isinstance(token, LinkedCareerAccount):
                result.pop("financial_context", None)
            return result

    @staticmethod
    def _eligibility_row(connection, owner):
        return connection.execute(
            "SELECT version,fields,consent_fields FROM eligibility_contexts WHERE user_id=?",
            (owner,),
        ).fetchone()

    @staticmethod
    def _eligibility_summary(row):
        if not row:
            return {"version": 0, "provided_fields": [], "consented_fields": []}
        return {
            "version": row["version"],
            "provided_fields": sorted(json.loads(row["fields"])),
            "consented_fields": json.loads(row["consent_fields"]),
        }

    def eligibility_context(self, token):
        """Read the owner's revision and field names without disclosing the declarations."""
        with self.db.transaction() as connection:
            owner = self._actor(connection, token, admin=True)
            return self._eligibility_summary(self._eligibility_row(connection, owner))

    def put_eligibility_context(
        self, token, data, *, expected_version, confirmed=False, consent_fields=()
    ):
        """Explicit replacement. Omitted fields are removed, including withdrawn consent."""
        if confirmed is not True or type(expected_version) is not int:
            raise ChironError(
                "CONFIRMATION_REQUIRED", "Confirm eligibility details and the observed revision"
            )
        with self.db.transaction(write=True) as connection:
            owner = self._actor(connection, token, admin=True)
            values = private_eligibility_context(data, consent_fields)
            row = self._eligibility_row(connection, owner)
            version = row["version"] if row else 0
            _version_check(expected_version, version)
            fields, consent = json_text(values), json_text(sorted(set(consent_fields)))
            if (
                row
                and (row["fields"], row["consent_fields"]) == (fields, consent)
                or not row
                and not values
            ):
                return self._eligibility_summary(row)
            connection.execute(
                "INSERT INTO eligibility_contexts VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET "
                "version=excluded.version, fields=excluded.fields, consent_fields=excluded.consent_fields",
                (owner, version + 1, fields, consent),
            )
            return self._eligibility_summary(self._eligibility_row(connection, owner))

    def _qualification_records(self, connection, owner, *, as_of=None, include_sensitive=False):
        from .master_portfolio import MasterPortfolio

        rows = connection.execute(
            "SELECT id,version,fields,updated_at FROM qualification_records q WHERE user_id=? "
            "AND version=(SELECT MAX(version) FROM qualification_records "
            "WHERE user_id=q.user_id AND id=q.id) ORDER BY id",
            (owner,),
        )
        rows = rows.fetchall()
        if isinstance(as_of, datetime):
            # Inventory queries retain their date-only validity semantics. Decisions
            # additionally need the last version that existed at the requested time.
            rows = [
                selected
                for row in rows
                if (selected := self._record_at(connection, owner, row, as_of)) is not None
            ]
        facts = {}
        if any("evidence_fact" in json.loads(row["fields"]) for row in rows):
            inventory = MasterPortfolio(self).inventory_for_owner(connection, owner)
            facts = {f["id"]: f["version"] for f in inventory["facts"] if f.get("usable")}
        records = record_views(rows, as_of=as_of, portfolio_facts=facts)
        return [
            r
            for r in records
            if include_sensitive is True
            or not (r["kind"] == "declaration" and r["name"] in SENSITIVE_FIELDS)
        ]

    @staticmethod
    def _record_at(connection, owner, latest, clock):
        if known_at(latest["updated_at"], clock):
            return latest
        versions = connection.execute(
            "SELECT id,version,fields,updated_at FROM qualification_records "
            "WHERE user_id=? AND id=? ORDER BY version DESC",
            (owner, latest["id"]),
        )
        for row in versions:
            # Never cross a withdrawal, even if re-confirmed after the requested instant.
            if json.loads(row["fields"])["status"] in {"withdrawn", "unknown"}:
                return None
            if not iso(row["updated_at"], None):
                return None
            if known_at(row["updated_at"], clock):
                return row
        return None

    def qualification_records(self, token, *, as_of=None):
        from .qualification_access import principal

        with self.db.transaction() as connection:
            owner = principal(connection, token)
            _, permission = self._local_principal(connection, token)
            return {
                "records": self._qualification_records(
                    connection, owner, as_of=as_of, include_sensitive=permission == "owner"
                )
            }

    def put_qualification_record(
        self, token, key, data, *, expected_version, confirmed=False, consent_fields=()
    ):
        from .qualification_access import principal

        identifier(key)
        if confirmed is not True or type(expected_version) is not int or expected_version < 0:
            raise ChironError("CONFIRMATION_REQUIRED", "기록 내용과 현재 버전을 확인하세요.")
        with self.db.transaction(write=True) as connection:
            owner = principal(connection, token, write=True)
            fields = qualification_fields(data, consent_fields)
            sensitive = fields["kind"] == "declaration" and fields["name"] in SENSITIVE_FIELDS
            if sensitive or "evidence_fact" in fields:
                principal(connection, token, write=True, sensitive=True)
            current = connection.execute(
                "SELECT id,version,updated_at,fields FROM qualification_records WHERE user_id=? AND id=? "
                "ORDER BY version DESC LIMIT 1",
                (owner, key),
            ).fetchone()
            version = current["version"] if current else 0
            if current:
                previous = json.loads(current["fields"])
                if "evidence_fact" in previous or (
                    previous["kind"] == "declaration" and previous["name"] in SENSITIVE_FIELDS
                ):
                    principal(connection, token, write=True, sensitive=True)
                if (previous["kind"], previous["name"]) != (fields["kind"], fields["name"]):
                    raise ValueError("기록의 종류와 이름이 바뀌면 새 식별자를 사용하세요.")
            _version_check(expected_version, version)
            serialized = json_text(fields)

            def result():
                rows = self._qualification_records(connection, owner, include_sensitive=sensitive)
                return next(r for r in rows if r["id"] == key)

            if current and serialized == current["fields"]:
                return result()
            updated = now()
            if sensitive and fields["status"] in ("withdrawn", "unknown"):
                # Withdrawal retains audit revisions but removes previously consented payloads.
                connection.execute(
                    "UPDATE qualification_records SET fields=? WHERE user_id=? AND id=?",
                    (
                        json_text(
                            {
                                "kind": fields["kind"],
                                "name": fields["name"],
                                "details": {},
                                "status": "withdrawn",
                                "lifecycle": "periodic",
                            }
                        ),
                        owner,
                        key,
                    ),
                )
            connection.execute(
                "INSERT INTO qualification_records VALUES(?,?,?,?,?)",
                (owner, key, version + 1, updated, serialized),
            )
            saved = result()
            if saved.get("evidence_current") is False:
                raise ChironError(
                    "REVIEW_REQUIRED", "현재 소유자가 확인한 포트폴리오 근거가 필요합니다."
                )
            return saved

    def decision_profile(self, connection, token, *, include_sensitive=False, as_of=None):
        """Internal comparison only. Never put this dictionary in connector or export output."""
        owner = self._actor(connection, token)
        if isinstance(token, LinkedCareerAccount):
            profile = _fields(self._current_profile(connection, owner))
            profile.pop("financial_context", None)
            return profile
        _, permission = self._local_principal(connection, token)
        if permission == "owner":
            return self._owner_decision_profile(
                connection, owner, include_sensitive=include_sensitive, as_of=as_of
            )
        return _fields(self._current_profile(connection, owner))

    def _owner_decision_profile(
        self, connection, owner, *, include_sensitive, include_qualifications=True, as_of=None
    ):
        profile = _fields(self._current_profile(connection, owner))
        row = self._eligibility_row(connection, owner)
        if row:
            values = json.loads(row["fields"])
            if include_sensitive is not True:
                values = {
                    key: value for key, value in values.items() if key not in SENSITIVE_FIELDS
                }
            profile["eligibility_context"] = values
            profile["eligibility_context_version"] = row["version"]
        if include_qualifications:
            records = self._qualification_records(
                connection, owner, as_of=as_of, include_sensitive=include_sensitive
            )
            if records:
                profile["qualification_records"] = records
                profile["qualification_versions"] = {r["id"]: r["version"] for r in records}
                profile["qualification_as_of"] = reference_day(as_of)
        return profile

    def decision_profile_for(self, token, *, include_sensitive=False, as_of=None):
        with self.db.transaction() as connection:
            return self.decision_profile(
                connection, token, include_sensitive=include_sensitive, as_of=as_of
            )

    def put_financial_context(
        self,
        token,
        data,
        *,
        expected_version,
        confirmed=False,
        profile_patch=None,
    ) -> dict:
        if not isinstance(token, str):
            raise ChironError("UNAUTHORIZED", "Financial profile updates require a local owner")
        if confirmed is not True or type(expected_version) is not int:
            raise ChironError("CONFIRMATION_REQUIRED", "Confirm the financial facts and revision")
        values = private_financial_profile(data)
        general = _profile(profile_patch if profile_patch is not None else {})
        with self.db.transaction(write=True) as connection:
            owner = self._actor(connection, token, write=True)
            current = _fields(self._current_profile(connection, owner))
            revision = current.pop("version")
            _version_check(expected_version, revision)
            changed = current | general | {"financial_context": values}
            if changed != current:
                revision += 1
                connection.execute(
                    "INSERT INTO profiles VALUES (?, ?, ?)", (owner, revision, json_text(changed))
                )
            return {"profile": changed | {"version": revision}}

    def put_experience(
        self, token: str, data: dict, *, key: str | None = None, expected_version: int | None = None
    ) -> dict:
        fields = _experience(data)
        if key is not None:
            identifier(key)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(
                connection,
                token,
                write=True,
                revision_missing=bool(key) and expected_version is None,
            )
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

    @staticmethod
    def _document_row(connection, owner, key, version=None):
        return connection.execute(
            "SELECT id, version, fields FROM career_documents WHERE user_id=? AND id=? "
            "AND (? IS NULL OR version=?) ORDER BY version DESC LIMIT 1",
            (owner, key, version, version),
        ).fetchone()

    @staticmethod
    def _document_view(row, *, include_source=False):
        fields = _fields(row) | {"id": row["id"]}
        if not include_source:
            fields.pop("source_text", None)
        return fields

    def import_document(
        self,
        token,
        kind,
        title,
        source_text,
        *,
        profile=None,
        experiences=None,
        retain_source=False,
        document_id=None,
        expected_version=None,
    ) -> dict:
        # This interface accepts text and exact quotes, never local paths, URLs, or instructions.
        fields = document_fields(
            kind,
            title,
            source_text,
            profile,
            experiences,
            retain_source,
            validate_profile=_profile,
            validate_exp=_experience,
        )
        key = (
            document_id if document_id is not None else digest(kind + fields["source_sha256"])[:32]
        )
        identifier(key)
        with self.db.transaction(write=True) as connection:
            owner = self._actor(connection, token, write=True)
            row = self._document_row(connection, owner, key)
            if document_id is not None and row is None:
                raise ChironError("NOT_FOUND", "Career document not found")
            current = json.loads(row["fields"]) if row else None
            version = row["version"] if row else 0
            _version_check(expected_version, version)
            if current:
                if current["kind"] != kind:
                    raise ValueError("Document kind cannot change across revisions")
                same = all(
                    current.get(key) == fields.get(key)
                    for key in (set(current) | set(fields)) - {"status", "approved"}
                )
                if same:
                    return self._document_view(row)
                if expected_version is None:
                    raise ChironError("VERSION_CONFLICT", "Supply the current document revision")
            connection.execute(
                "INSERT INTO career_documents VALUES (?, ?, ?, ?)",
                (owner, key, version + 1, json_text(fields)),
            )
            return self._document_view(self._document_row(connection, owner, key))

    def confirm_document(
        self,
        token,
        key,
        *,
        expected_version,
        confirmed=False,
        expected_profile_version=None,
    ) -> dict:
        identifier(key)
        if confirmed is not True or type(expected_version) is not int:
            raise ChironError("CONFIRMATION_REQUIRED", "Confirm the reviewed document revision")
        with self.db.transaction(write=True) as connection:
            owner = self._actor(connection, token, write=True)
            row = self._document_row(connection, owner, key)
            if row is None:
                raise ChironError("NOT_FOUND", "Career document not found")
            _version_check(expected_version, row["version"])
            fields = json.loads(row["fields"])
            if fields["status"] == "user_confirmed":
                return self._document_view(row)
            profile = _fields(self._current_profile(connection, owner))
            profile_version = profile.pop("version")
            incoming = fields["profile"]["fields"]
            if incoming:
                if type(expected_profile_version) is not int:
                    raise ChironError(
                        "VERSION_CONFLICT", "Supply the profile revision you reviewed"
                    )
                _version_check(expected_profile_version, profile_version)
                if profile | incoming != profile:
                    profile_version += 1
                    connection.execute(
                        "INSERT INTO profiles VALUES (?, ?, ?)",
                        (owner, profile_version, json_text(profile | incoming)),
                    )
            existing = self._experiences(connection, owner)
            applied = []
            next_revision = row["version"] + 1
            for index, entry in enumerate(fields["experiences"], 1):
                values = entry["fields"]
                same, possible = duplicate_candidates(values, existing)
                previous = next((item for item in existing if item["id"] == same), None)
                if previous and previous["status"] == "user_confirmed":
                    applied.append(
                        {"index": index, "id": same, "status": "duplicate", "possible": possible}
                    )
                    continue
                exp_id = same or uuid.uuid4().hex
                revision = previous["version"] + 1 if previous else 1
                experience = values | {
                    "status": "user_confirmed",
                    "evidence_ref": f"career-doc:{key}@{next_revision}#experience:{index}",
                }
                connection.execute(
                    "INSERT INTO experiences VALUES (?, ?, ?, ?)",
                    (owner, exp_id, revision, json_text(experience)),
                )
                existing = [item for item in existing if item["id"] != exp_id]
                existing.append(experience | {"id": exp_id, "version": revision})
                applied.append(
                    {"index": index, "id": exp_id, "status": "confirmed", "possible": possible}
                )
            fields |= {
                "status": "user_confirmed",
                "approved": {
                    "at": now(),
                    "profile_version": profile_version,
                    "experiences": applied,
                },
            }
            connection.execute(
                "INSERT INTO career_documents VALUES (?, ?, ?, ?)",
                (owner, key, next_revision, json_text(fields)),
            )
            return self._document_view(self._document_row(connection, owner, key))

    def document(self, token, key, *, include_source=False, include_history=False) -> dict:
        identifier(key)
        with self.db.transaction() as connection:
            owner = self._actor(connection, token)
            row = self._document_row(connection, owner, key)
            if row is None:
                raise ChironError("NOT_FOUND", "Career document not found")
            result = self._document_view(row, include_source=include_source)
            if include_history:
                result["history"] = [
                    {
                        "version": prior["version"],
                        "source_sha256": prior["source_sha256"],
                        "status": prior["status"],
                    }
                    for prior in connection.execute(
                        "SELECT version, json_extract(fields,'$.source_sha256') AS source_sha256, "
                        "json_extract(fields,'$.status') AS status FROM career_documents "
                        "WHERE user_id=? AND id=? ORDER BY version",
                        (owner, key),
                    )
                ]
            return result

    def _material_links(self, connection, owner, experiences):
        links = experience_links(experiences)
        for link in links:
            match = _DOCUMENT_EXPERIENCE.fullmatch(link["evidence_ref"] or "")
            if not match:
                continue
            key, revision, entry_number = match.groups()
            row = self._document_row(connection, owner, key, int(revision))
            if row is None:
                continue
            document = json.loads(row["fields"])
            index = int(entry_number) - 1
            approved = document.get("approved", {}).get("experiences", [])
            if index >= len(approved):
                continue
            binding = approved[index]
            if binding["id"] != link["experience_id"] or binding["status"] != "confirmed":
                continue
            entry = document["experiences"][index]
            for field, fact in link["facts"].items():
                if entry["fields"].get(field) == fact["value"] and field in entry["evidence"]:
                    fact["source_span"] = entry["evidence"][field]
            link["source_document"] = {
                "id": key,
                "version": row["version"],
                "source_sha256": document["source_sha256"],
            }
        return links

    def material_index(self, token, *, limit=30, offset=0) -> dict:
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise ValueError("Invalid pagination")
        with self.db.transaction() as connection:
            owner = self._actor(connection, token)
            docs = connection.execute(
                "SELECT d.id, d.version, json_extract(fields,'$.kind') AS kind, "
                "json_extract(fields,'$.title') AS title, json_extract(fields,'$.status') AS status "
                "FROM career_documents d WHERE user_id=? AND version=(SELECT max(version) "
                "FROM career_documents WHERE user_id=d.user_id AND id=d.id) ORDER BY id LIMIT ? OFFSET ?",
                (owner, limit + 1, offset),
            ).fetchall()
            experiences = self._experiences(connection, owner)
            links = self._material_links(connection, owner, experiences)
            return {
                "profile": _fields(self._current_profile(connection, owner)),
                "experiences": experiences,
                "experience_links": links,
                "competency_index": competency_index(links),
                "documents": [dict(row) for row in docs[:limit]],
                "next_offset": offset + limit if len(docs) > limit else None,
            }

    def experience_history(self, token, key) -> dict:
        identifier(key)
        with self.db.transaction() as connection:
            owner = self._actor(connection, token)
            rows = connection.execute(
                "SELECT id, version, fields FROM experiences WHERE user_id=? AND id=? ORDER BY version",
                (owner, key),
            ).fetchall()
            if not rows:
                raise ChironError("NOT_FOUND", "Experience not found")
            return {"id": key, "versions": [_fields(row) for row in rows]}

    def work_state(self, token, key="current") -> dict:
        identifier(key)
        with self.db.transaction() as connection:
            owner = self._actor(connection, token)
            row = connection.execute(
                "SELECT version, updated_at, fields FROM work_states "
                "WHERE user_id=? AND id=? ORDER BY version DESC LIMIT 1",
                (owner, key),
            ).fetchone()
            return _fields(row) | {"id": key, "updated_at": row["updated_at"] if row else None}

    def put_work_state(self, token, key, state, *, expected_version) -> dict:
        identifier(key)
        if type(expected_version) is not int or expected_version < 0:
            raise ValueError("Supply the state revision you read")
        if not isinstance(state, dict) or state.keys() - {
            "task",
            "status",
            "handoff",
            "related_ids",
        }:
            raise ValueError("Unsupported state fields")
        if state.get("status") not in ("planned", "in_progress", "blocked", "done"):
            raise ValueError("Unknown work status")
        fields = {
            "task": cleaned(state.get("task"), 300),
            "status": state["status"],
            "handoff": cleaned(state.get("handoff", ""), 5_000, required=False),
            "related_ids": [
                identifier(value) for value in _string_list(state.get("related_ids", []), 20)
            ],
        }
        with self.db.transaction(write=True) as connection:
            owner = self._actor(connection, token, write=True)
            row = connection.execute(
                "SELECT version, updated_at, fields FROM work_states "
                "WHERE user_id=? AND id=? ORDER BY version DESC LIMIT 1",
                (owner, key),
            ).fetchone()
            current = _fields(row)
            version = current.pop("version")
            _version_check(expected_version, version)
            if current == fields:
                return fields | {"id": key, "version": version, "updated_at": row["updated_at"]}
            moment = now()
            connection.execute(
                "INSERT INTO work_states VALUES (?, ?, ?, ?, ?)",
                (owner, key, version + 1, moment, json_text(fields)),
            )
            return fields | {"id": key, "version": version + 1, "updated_at": moment}

    def delete_experience(self, token: str, key: str) -> dict:
        identifier(key)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token, write=True)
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
            actor = self._actor(connection, token, admin=True)
            if self._attach_grants(connection):
                connection.execute("DELETE FROM linked_grants.grants WHERE account_id=?", (actor,))
            connection.execute("DELETE FROM accounts WHERE id=?", (actor,))
        return {"deleted": True}

    def export(self, token: str) -> dict:
        with self.db.transaction() as connection:
            actor = self._actor(connection, token, admin=True)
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
            documents = [
                self._document_view(row, include_source=True)
                for row in connection.execute(
                    "SELECT id, version, fields FROM career_documents WHERE user_id=? ORDER BY id,version",
                    (actor,),
                )
            ]
            if documents:
                result["career_document_versions"] = documents
            states = [
                _fields(row) | {"id": row["id"], "updated_at": row["updated_at"]}
                for row in connection.execute(
                    "SELECT id, version, updated_at, fields FROM work_states WHERE user_id=? ORDER BY id,version",
                    (actor,),
                )
            ]
            if states:
                result["work_state_versions"] = states
            for row in connection.execute(
                "SELECT opportunity_id FROM applications WHERE user_id=? ORDER BY opportunity_id",
                (actor,),
            ):
                result["applications"].append(self._application(connection, actor, row[0]))
            from .requirement_tracking import history_for_owner

            progress = history_for_owner(connection, actor)
            if progress:
                result["requirement_progress_versions"] = progress
            return result

    @staticmethod
    def _application(connection, actor: str, key: str) -> dict | None:
        row = connection.execute(
            "SELECT status, updated_at, version FROM applications WHERE user_id=? AND opportunity_id=?",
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
        ).fetchall()
        latest = (
            {
                exp["id"]: exp
                for exp in CareerMemory._experiences(connection, actor, for_application=key)
            }
            if drafts
            else {}
        )
        return {
            "opportunity_id": key,
            **dict(row),
            "events": [json.loads(item["fields"]) for item in events],
            "drafts": [
                reviewed_draft(
                    json.loads(item["fields"]), item["review_status"], item["reviewed_at"], latest
                )
                for item in drafts
            ],
        }

    def application(self, token: str, key: str) -> dict | None:
        identifier(key)
        with self.db.transaction() as connection:
            return self._application(connection, self._actor(connection, token), key)

    def mark_application(
        self,
        token: str,
        key: str,
        status: str,
        *,
        confirmed: bool = False,
        expected_version=None,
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
            actor = self._actor(
                connection, token, write=True, revision_missing=expected_version is None
            )
            current = connection.execute(
                "SELECT version FROM applications WHERE user_id=? AND opportunity_id=?",
                (actor, key),
            ).fetchone()
            _version_check(expected_version, current["version"] if current else 0)
            connection.execute(
                "INSERT INTO applications (user_id, opportunity_id, status, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, opportunity_id) DO UPDATE SET "
                "status=excluded.status, updated_at=excluded.updated_at, version=applications.version+1 "
                "WHERE applications.status != excluded.status",
                (actor, key, status, now()),
            )
            return self._application(connection, actor, key)

    def put_event(self, token: str, key: str, data: dict, *, expected_version=None) -> dict:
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
            actor = self._actor(
                connection, token, write=True, revision_missing=expected_version is None
            )
            current = connection.execute(
                "SELECT version FROM applications WHERE user_id=? AND opportunity_id=?",
                (actor, key),
            ).fetchone()
            _version_check(expected_version, current["version"] if current else 0)
            connection.execute(
                "INSERT OR IGNORE INTO applications (user_id, opportunity_id, status, updated_at) VALUES (?, ?, ?, ?)",
                (actor, key, "interested", now()),
            )
            changed = connection.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?) ON CONFLICT(user_id, opportunity_id, id) "
                "DO UPDATE SET fields=excluded.fields WHERE events.fields<>excluded.fields",
                (actor, key, event_id, json_text(event)),
            ).rowcount
            if current and changed:
                connection.execute(
                    "UPDATE applications SET version=version+1, updated_at=? WHERE user_id=? AND opportunity_id=?",
                    (now(), actor, key),
                )
        return event

    def save_draft(self, token: str, key: str, draft: dict) -> dict:
        identifier(key)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token, write=True)
            latest = {
                experience["id"]: experience for experience in self._experiences(connection, actor)
            }
            if not verify_draft(draft, latest):
                raise ChironError(
                    "DRAFT_CONFLICT", "Draft claims changed or lack confirmed evidence"
                )
            connection.execute(
                "INSERT OR IGNORE INTO applications (user_id, opportunity_id, status, updated_at) VALUES (?, ?, ?, ?)",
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
            return reviewed_draft(draft, row["review_status"], row["reviewed_at"], latest)

    def approve_draft(self, token: str, key: str, draft_id: str) -> dict:
        identifier(key)
        identifier(draft_id)
        with self.db.transaction(write=True) as connection:
            actor = self._actor(connection, token, write=True)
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
            if not verify_draft(draft, latest) or draft["state"] != "ready_for_review":
                raise ChironError("DRAFT_CONFLICT", "Review the current evidence and length first")
            reviewed_at = row["reviewed_at"] or now()
            connection.execute(
                "UPDATE drafts SET review_status='approved',reviewed_at=? "
                "WHERE user_id=? AND opportunity_id=? AND id=?",
                (reviewed_at, actor, key, draft_id),
            )
            return reviewed_draft(draft, "approved", reviewed_at, latest)
