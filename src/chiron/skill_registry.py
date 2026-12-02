"""Operator-owned technology inventory and revision-scoped review history."""

import json
import math
import os
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from .core import ChironError, cleaned, digest, json_text, now, public_url
from .infrastructure import Database
from .skill_advisories import latest as latest_advisory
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
OPTIONAL_FIELDS = {
    "capabilities",
    "permissions",
    "documentation",
    "verification_sources",
    "artifact_sha256s",
    "experiment_records",
}
TRANSITIONS = {
    "DISCOVERED": {"REVIEWED", "REJECTED"},
    "REVIEWED": {"EVALUATED", "REJECTED"},
    "EVALUATED": {"REVIEWED", "APPROVED", "REJECTED", "DISABLED"},
    "APPROVED": {"EVALUATED", "TESTED", "ACTIVE", "REJECTED", "DISABLED"},
    "TESTED": {"EVALUATED", "ACTIVE", "REJECTED", "DISABLED"},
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
        "experiment_records",
    ):
        values = row.get(field, [])
        if not isinstance(values, list) or len(values) > 64:
            raise ValueError(f"Invalid skill field: {field}")
        for value in values:
            cleaned(value, 500)
            if field == "experiment_records" and (
                not value.startswith("verification/") or _evidence_reference(value) != value
            ):
                raise ValueError("Research records require a project verification path")
            if field in {"documentation", "verification_sources"}:
                public_url(value, https_only=True)
    hashes = row.get("artifact_sha256s", [])
    if (
        not isinstance(hashes, list)
        or len(hashes) > 100
        or any(not isinstance(val, str) or not re.fullmatch("[0-9a-f]{64}", val) for val in hashes)
    ):
        raise ValueError("Expected pinned artifact SHA-256 hashes")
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


# Exact operator decisions shipped in v0.3.1. An edited catalog label cannot
# substitute for a new evaluation and activation event.
RELEASED_ACTIVE = frozenset(
    {
        "341476d7e7b3b0fb842574e8752f78da3798bbe5c6309a84ee25f579b63ef1fe",
        "d2f29640adc994ecf6d44f31d116256e56a49cd1e44a7dc4e1b6b489fceeead0",
        "ebe405160c9eb8d1d528b68cb123023ec150b6084ad96d3f248772e52f363e10",
        "6627e54c84d069568d37b4e874c71a4bc78c40f4c874e716a00d1aa6e0493d3f",
    }
)


# These two catalog reviews permit unattended execution of CHIRON's compiled-in probes.
RELEASED_PROBE_REVIEWS = {
    "pypdf": "fd840089bf8b42871c3cb2a5e902bafd48fd2b937bfd46a3ba328f22d31c8e1b",
    "defusedxml": "649e8cf0b54924886410cff02943879a9d49a4be1fea223374ba58e8e9527c0f",
}


def _catalog_state(row, revision):
    state = _state(row["state"])
    if (
        state == "REVIEWED"
        and row["name"] in RELEASED_PROBE_REVIEWS
        and revision != RELEASED_PROBE_REVIEWS[row["name"]]
    ):
        return "DISCOVERED"
    if state in {"EVALUATED", "TESTED", "APPROVED", "ACTIVE"} and not (
        state == "ACTIVE" and revision in RELEASED_ACTIVE
    ):
        return "DISCOVERED"
    return state


def _decision(row: dict, revision: str, connection) -> tuple[str, dict | None]:
    latest = connection.execute(
        "SELECT * FROM skill_reviews WHERE name=? AND revision_key=? ORDER BY id DESC LIMIT 1",
        (row["name"], revision),
    ).fetchone()
    advisory = latest_advisory(connection, row["name"], row["version"])
    if advisory and advisory["blockers"]:
        return "DISABLED", dict(latest) if latest else None
    if latest:
        return latest["state"], dict(latest)
    older_revision = connection.execute(
        "SELECT 1 FROM skill_reviews WHERE name=? LIMIT 1", (row["name"],)
    ).fetchone()
    return ("DISCOVERED" if older_revision else _catalog_state(row, revision)), None


def _require_public(db: Database) -> None:
    if db.kind != "public":
        raise ValueError("A public governance database is required")


def _review_event(row):
    event = dict(row)
    if event.get("comparison"):
        event["comparison"] = json.loads(event["comparison"])
    return event


def inspect_skill(registry: Path, name: str, *, db: Database | None = None) -> dict:
    row = _lookup(registry, name)
    revision = _revision(row)
    state = _catalog_state(row, revision)
    history = []
    runs = []
    advisory = None
    if db is not None:
        from .skill_monitor import monitor_history

        _require_public(db)
        with db.transaction() as connection:
            state, _ = _decision(row, revision, connection)
            advisory = latest_advisory(connection, row["name"], row["version"])
            runs = monitor_history(connection, row["name"])
            history = [
                _review_event(event)
                for event in connection.execute(
                    "SELECT id,revision_key,previous,state,reason,evidence,reviewed_at,comparison "
                    "FROM skill_reviews WHERE name=? ORDER BY id DESC LIMIT 30",
                    (row["name"],),
                )
            ]
    return {
        **row,
        "catalog_state": row["state"],
        "advisory_review": advisory,
        "state": state,
        "revision_key": revision,
        "recent_reviews": history,
        "recent_monitor_runs": runs,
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


def _comparison(receipt, revision):
    """An operator submits aggregate results only. Verify the totals before retaining them."""
    keys = {
        "revision_key",
        "artifact_sha256",
        "panel_sha256",
        "metric",
        "direction",
        "baseline",
        "candidate",
        "samples",
        "regressions_passed",
        "security_review_passed",
        "new_panel_sha256",
        "new_baseline",
        "new_candidate",
        "new_samples",
    }
    if not isinstance(receipt, dict) or receipt.keys() != keys:
        raise ValueError("Supply both paired evaluation panels and their test results")
    if receipt["revision_key"] != revision:
        raise ChironError("SKILL_CONFLICT", "Comparison belongs to another catalog revision")
    if any(
        not isinstance(receipt[k], str) or not re.fullmatch(r"[0-9a-f]{64}", receipt[k])
        for k in ("artifact_sha256", "panel_sha256", "new_panel_sha256")
    ):
        raise ValueError("Expected SHA-256 fingerprints")
    if receipt["new_panel_sha256"] == receipt["panel_sha256"]:
        raise ValueError("Check a separate new sample")
    if (
        not isinstance(receipt["metric"], str)
        or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_@.-]{0,63}", receipt["metric"])
        or receipt["direction"] not in ("higher", "lower")
        or any(
            type(receipt[k]) is not int or not 1 <= receipt[k] <= 1_000_000
            for k in ("samples", "new_samples")
        )
        or any(
            type(receipt[k]) not in (int, float)
            or abs(receipt[k]) > 1e18
            or not math.isfinite(receipt[k])
            for k in ("baseline", "candidate", "new_baseline", "new_candidate")
        )
        or any(
            type(receipt[k]) is not bool for k in ("regressions_passed", "security_review_passed")
        )
    ):
        raise ValueError("Invalid comparison measurement or check result")
    sign = 1 if receipt["direction"] == "higher" else -1
    improved = all(
        receipt[first] * sign > receipt[other] * sign
        for first, other in (("candidate", "baseline"), ("new_candidate", "new_baseline"))
    )
    return dict(
        receipt,
        qualifies=improved and receipt["regressions_passed"] and receipt["security_review_passed"],
    )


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
    comparison: dict | None = None,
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
    if target in {"EVALUATED", "APPROVED", "TESTED", "ACTIVE"} and not all(
        row.get(field) for field in APPROVAL_FIELDS
    ):
        raise ChironError(
            "SKILL_EVIDENCE_REQUIRED",
            "Approval requires a source, version, SHA, license, permission scope and verification sources",
        )
    if target != "EVALUATED" and comparison is not None:
        raise ValueError("Submit comparison evidence at the evaluation stage")
    observed = None
    if target == "EVALUATED":
        checked = _comparison(comparison, revision)
        if checked["artifact_sha256"] not in row.get("artifact_sha256s", []):
            raise ChironError(
                "SKILL_EVIDENCE_REQUIRED",
                "Evaluated artifact must match the pinned catalog fingerprint",
            )
        observed = json_text(checked)
    reason, evidence = cleaned(reason, 500), _evidence_reference(evidence)
    with db.transaction(write=True) as connection:
        advisory = latest_advisory(connection, row["name"], row["version"])
        if advisory and advisory["blockers"] and target not in {"DISABLED", "REJECTED"}:
            raise ChironError(
                "ADVISORY_REVIEW_REQUIRED", "Resolve the pinned version advisory first"
            )
        actual, last = _decision(row, revision, connection)
        if last and (
            last["previous"],
            actual,
            last["reason"],
            last["evidence"],
            last["comparison"],
        ) == (expected, target, reason, evidence, observed):
            return _review_event(last)
        if actual != expected:
            raise ChironError("SKILL_CONFLICT", "Skill state changed since the review started")
        if target in {"ACTIVE", "APPROVED"}:
            # Only evidence from the current review cycle counts. A copied legacy status
            # or a decision before the last disable/rejection cannot authorize activation.
            assessed = connection.execute(
                "SELECT comparison FROM skill_reviews WHERE name=? AND revision_key=? AND id>"
                "(SELECT coalesce(max(id),0) FROM skill_reviews WHERE name=? AND revision_key=? "
                "AND state IN ('DISABLED','REJECTED','REVIEWED')) AND state='EVALUATED' "
                "ORDER BY id DESC LIMIT 1",
                (row["name"], revision, row["name"], revision),
            ).fetchone()
            if not assessed or not assessed[0] or not json.loads(assessed[0])["qualifies"]:
                raise ChironError(
                    "SKILL_EVIDENCE_REQUIRED", "Passing measured gains and review are required"
                )
        event = {
            "name": row["name"],
            "revision_key": revision,
            "previous": expected,
            "state": target,
            "reason": reason,
            "evidence": evidence,
            "reviewed_at": now(),
            "comparison": observed,
        }
        event["id"] = connection.execute(
            "INSERT INTO skill_reviews(name,revision_key,state,reason,evidence,reviewed_at,previous,comparison) "
            "VALUES(:name,:revision_key,:state,:reason,:evidence,:reviewed_at,:previous,:comparison)",
            event,
        ).lastrowid
        return _review_event(event)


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
        rows = [{**row, "state": _catalog_state(row, _revision(row))} for row in rows]
    else:
        _require_public(db)
        with db.transaction() as connection:
            rows = [{**row, "state": _decision(row, _revision(row), connection)[0]} for row in rows]
    report = propose_candidates(failure_code, rows, github=github, provider=provider)
    if evaluate:
        from .skill_evaluation import evaluate_candidates

        report["evaluation"] = evaluate_candidates(report)
    return report
