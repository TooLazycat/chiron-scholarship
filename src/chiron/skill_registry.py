"""Operator-owned technology inventory and revision-scoped review history."""

import json
import os
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from .core import ChironError, cleaned, digest, json_text, now, public_url
from .infrastructure import Database
from .skill_discovery import CandidateProvider, propose_candidates

FIELDS = {
    "name",
    "origin",
    "maintainer",
    "version",
    "commit",
    "license",
    "purpose",
    "modules",
    "dependencies",
    "tests",
    "security_review",
    "state",
    "replacement",
    "verified_on",
}
OPTIONAL_FIELDS = {"capabilities", "permissions", "documentation", "verification_sources"}
TRANSITIONS = {
    "DISCOVERED": {"REVIEWED", "REJECTED"},
    "REVIEWED": {"APPROVED", "REJECTED"},
    "APPROVED": {"TESTED", "REJECTED", "DISABLED"},
    "TESTED": {"ACTIVE", "REJECTED", "DISABLED"},
    "ACTIVE": {"DISABLED"},
    "DISABLED": {"REVIEWED"},
    "REJECTED": {"REVIEWED"},
}
LEGACY_STATES = {"active": "ACTIVE", "candidate": "DISCOVERED", "disabled": "DISABLED"}
APPROVAL_FIELDS = ("origin", "version", "commit", "license", "permissions", "verification_sources")


def _state(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid skill registry state")
    value = LEGACY_STATES.get(value, value)
    if value not in TRANSITIONS:
        raise ValueError("Invalid skill registry state")
    return value


def _check_row(row: dict) -> None:
    if not isinstance(row, dict) or not FIELDS <= row.keys() <= FIELDS | OPTIONAL_FIELDS:
        raise ValueError("Invalid skill registry record")
    for field in ("name", "maintainer", "purpose", "tests", "security_review", "replacement"):
        cleaned(row[field], 1200)
    if row["commit"] is not None and (
        not isinstance(row["commit"], str) or not re.fullmatch(r"[0-9a-f]{40}", row["commit"])
    ):
        raise ValueError("Skill commit must be a full Git SHA")
    if row["version"] is not None and (
        not isinstance(row["version"], str)
        or not re.fullmatch(r"v?\d[A-Za-z0-9_.+-]{0,79}", row["version"])
    ):
        raise ValueError("Skill version must be exact")
    if row["origin"] is not None:
        public_url(row["origin"], https_only=True)
    if row["verified_on"] is not None:
        date.fromisoformat(cleaned(row["verified_on"], 10))
    if row["license"] is not None:
        cleaned(row["license"], 200)
    for field in (
        "modules",
        "dependencies",
        "capabilities",
        "permissions",
        "documentation",
        "verification_sources",
    ):
        values = row.get(field, [])
        if not isinstance(values, list) or len(values) > 64:
            raise ValueError(f"Invalid skill field: {field}")
        for value in values:
            cleaned(value, 500)
            if field in {"documentation", "verification_sources"}:
                public_url(value, https_only=True)
    state = _state(row["state"])
    if row["state"] in {"APPROVED", "TESTED", "ACTIVE"} and not all(
        row.get(key) for key in APPROVAL_FIELDS
    ):
        raise ValueError("An approved catalog entry requires a pinned revision and review metadata")
    if state == "ACTIVE" and not (row["version"] or row["commit"]):
        raise ValueError("An active external component requires a pinned version or commit")


def read_registry(path: Path, module: str | None = None) -> list[dict]:
    """Read the original v0.1 list layout, retaining its original state spellings."""
    if path.stat().st_size > 1_000_000:
        raise ValueError("Registry exceeded one megabyte")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or len(data) > 1000:
        raise ValueError("Invalid registry array")
    seen = set()
    for row in data:
        _check_row(row)
        name = row["name"].casefold()
        if name in seen:
            raise ValueError("Duplicate skill name")
        seen.add(name)
    return [row for row in data if module is None or module in row["modules"]]


def _lookup(registry: Path, name: str) -> dict:
    name = cleaned(name, 200).casefold()
    for row in read_registry(registry):
        if row["name"].casefold() == name:
            return row
    raise ChironError("NOT_FOUND", "Skill not present in the operator registry")


def _revision(row: dict) -> str:
    # A decision applies to one set of source, dependency, permission and integration facts.
    return digest(json_text({k: v for k, v in row.items() if k not in {"state", "verified_on"}}))


def _decision(row: dict, revision: str, connection) -> tuple[str, dict | None]:
    latest = connection.execute(
        "SELECT * FROM skill_reviews WHERE name=? AND revision_key=? ORDER BY id DESC LIMIT 1",
        (row["name"], revision),
    ).fetchone()
    if latest:
        return latest["state"], dict(latest)
    older_revision = connection.execute(
        "SELECT 1 FROM skill_reviews WHERE name=? LIMIT 1", (row["name"],)
    ).fetchone()
    return ("DISCOVERED" if older_revision else _state(row["state"])), None


def _require_public(db: Database) -> None:
    if db.kind != "public":
        raise ValueError("A public governance database is required")


def inspect_skill(registry: Path, name: str, *, db: Database | None = None) -> dict:
    row = _lookup(registry, name)
    revision = _revision(row)
    state = _state(row["state"])
    history = []
    if db is not None:
        _require_public(db)
        with db.transaction() as connection:
            state, _ = _decision(row, revision, connection)
            history = [
                dict(event)
                for event in connection.execute(
                    "SELECT id,revision_key,previous,state,reason,evidence,reviewed_at "
                    "FROM skill_reviews WHERE name=? ORDER BY id DESC LIMIT 30",
                    (row["name"],),
                )
            ]
    return {
        **row,
        "catalog_state": row["state"],
        "state": state,
        "revision_key": revision,
        "recent_reviews": history,
        "review_history_limit": 30,
    }


def _evidence_reference(evidence: str) -> str:
    evidence = cleaned(evidence, 500)
    if evidence.startswith("https://"):
        reference = public_url(evidence, https_only=True)
        keys = (key.casefold().replace("-", "_") for key, _ in parse_qsl(urlsplit(reference).query))
        if any(
            key in {"token", "key", "password", "signature", "authorization", "sig"}
            or key.endswith(("_token", "_key", "_signature", "_credential"))
            for key in keys
        ):
            raise ValueError("Evidence must be a public permalink without credential parameters")
        return reference
    if not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)+(?:[#:][\w:./#-]+)?", evidence):
        raise ValueError(
            "Evidence requires a public HTTPS URL or project-relative artifact reference"
        )
    if any(part in {".", ".."} for part in re.split(r"[/#:]", evidence)):
        raise ValueError("Evidence must refer to a project-relative artifact")
    return evidence


def review_skill(
    registry: Path,
    name: str,
    *,
    db: Database,
    expected: str,
    target: str,
    reason: str,
    evidence: str,
    frozen: bool = False,
    expected_revision: str | None = None,
) -> dict:
    """Record an operator decision. Changing metadata never installs or starts software."""
    if frozen or os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Skill review changes are frozen")
    _require_public(db)
    row = _lookup(registry, name)
    revision = _revision(row)
    if expected_revision is not None and expected_revision != revision:
        raise ChironError("SKILL_CONFLICT", "Skill source or reviewed permissions have changed")
    expected, target = _state(expected), _state(target)
    if target not in TRANSITIONS[expected]:
        raise ChironError("SKILL_TRANSITION", "Review stages cannot be skipped")
    if target in {"APPROVED", "TESTED", "ACTIVE"} and not all(
        row.get(field) for field in APPROVAL_FIELDS
    ):
        raise ChironError(
            "SKILL_EVIDENCE_REQUIRED",
            "Approval requires a source, version, SHA, license, permission scope and verification sources",
        )
    reason, evidence = cleaned(reason, 500), _evidence_reference(evidence)
    with db.transaction(write=True) as connection:
        actual, last = _decision(row, revision, connection)
        if actual != expected:
            if last and (last["previous"], actual, last["reason"], last["evidence"]) == (
                expected,
                target,
                reason,
                evidence,
            ):
                return last
            raise ChironError("SKILL_CONFLICT", "Skill state changed since the review started")
        event = {
            "name": row["name"],
            "revision_key": revision,
            "previous": expected,
            "state": target,
            "reason": reason,
            "evidence": evidence,
            "reviewed_at": now(),
        }
        event["id"] = connection.execute(
            "INSERT INTO skill_reviews(name,revision_key,state,reason,evidence,reviewed_at,previous) "
            "VALUES(:name,:revision_key,:state,:reason,:evidence,:reviewed_at,:previous)",
            event,
        ).lastrowid
        return event


def discover_skills(
    registry: Path,
    failure_code: str,
    *,
    github: bool = False,
    evaluate: bool = False,
    provider: CandidateProvider | None = None,
    db: Database | None = None,
) -> dict:
    rows = read_registry(registry)
    if db is None:
        rows = [{**row, "state": _state(row["state"])} for row in rows]
    else:
        _require_public(db)
        with db.transaction() as connection:
            rows = [{**row, "state": _decision(row, _revision(row), connection)[0]} for row in rows]
    report = propose_candidates(failure_code, rows, github=github, provider=provider)
    if evaluate:
        from .skill_evaluation import evaluate_candidates

        report["evaluation"] = evaluate_candidates(report)
    return report
