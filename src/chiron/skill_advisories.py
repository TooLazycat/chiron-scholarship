"""Apply an operator's version-specific PyPA advisory comparison to local M16 probes."""

import json
import os
import re

from .core import ChironError, digest, json_text, now

DATABASE = "https://github.com/pypa/advisory-database"
OUTCOMES = {"AFFECTED", "UNRESOLVED", "WITHDRAWN", "OUTSIDE_RANGES"}


def latest(connection, name, version):
    row = connection.execute(
        "SELECT source_revision,records_sha256,blockers,reviewed_at FROM skill_advisory_reviews "
        "WHERE name=? AND version=? ORDER BY id DESC LIMIT 1",
        (name, version),
    ).fetchone()
    return dict(row, blockers=json.loads(row["blockers"])) if row else None


def apply_report(registry, db, name, report, previous):
    from .skill_evaluation import PINS
    from .skill_registry import _decision, _lookup, _require_public, _revision

    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Advisory updates are frozen")
    _require_public(db)
    candidate = _lookup(registry, name)
    name, version = candidate["name"], candidate["version"]
    if PINS.get(name) != (candidate["origin"], version, candidate["commit"]):
        raise ChironError("REVISION_NOT_REVIEWED", "Select a registered pinned PyPI probe")
    if not isinstance(report, dict) or report.get("database") != DATABASE:
        raise ValueError("Expected a PyPA advisory comparison from scripts/review_advisories.py")
    revision = report.get("revision")
    if not isinstance(revision, str) or not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("Expected an exact advisory database revision")
    packages = report.get("packages")
    if not isinstance(packages, list) or len(packages) > 1000:
        raise ValueError("Invalid advisory inventory")
    matching = [
        p
        for p in packages
        if isinstance(p, dict) and (p.get("name"), p.get("version")) == (name, version)
    ]
    if len(matching) != 1 or type(matching[0].get("directory_present")) is not bool:
        raise ValueError("Expected one exact package and version in the advisory report")
    records = matching[0].get("records")
    if (
        not isinstance(records, dict)
        or len(records) > 2048
        or (records and not matching[0]["directory_present"])
        or any(
            not re.fullmatch(r"PYSEC-[0-9]{4}-[0-9]{1,8}", key)
            or not isinstance(value, str)
            or value not in OUTCOMES
            for key, value in records.items()
        )
    ):
        raise ValueError("Invalid advisory record")
    fingerprint = digest(json_text([matching[0]["directory_present"], records]))
    blockers = sorted(k for k, v in records.items() if v in {"AFFECTED", "UNRESOLVED"})
    with db.transaction(write=True) as conn:
        current = latest(conn, name, version)
        if current and (current["source_revision"], current["records_sha256"]) == (
            revision,
            fingerprint,
        ):
            return current
        if (
            previous != (current["source_revision"] if current else None)
            or conn.execute(
                "SELECT 1 FROM skill_advisory_reviews WHERE name=? AND version=? AND source_revision=?",
                (name, version, revision),
            ).fetchone()
        ):
            raise ChironError("SKILL_CONFLICT", "Review the current snapshot before replacing it")
        key = _revision(candidate)
        state = _decision(candidate, key, conn)[0]
        checked = now()
        conn.execute(
            "INSERT INTO skill_advisory_reviews(name,version,source_revision,records_sha256,blockers,reviewed_at) VALUES(?,?,?,?,?,?)",
            (name, version, revision, fingerprint, json_text(blockers), checked),
        )
        if blockers and state not in {"DISABLED", "REJECTED"}:
            conn.execute(
                "INSERT INTO skill_reviews(name,revision_key,previous,state,reason,evidence,reviewed_at) VALUES(?,?,?,'DISABLED',?,?,?)",
                (
                    name,
                    key,
                    state,
                    "Pinned package requires advisory review",
                    f"{DATABASE}/tree/{revision}/vulns/{name}",
                    checked,
                ),
            )
        return latest(conn, name, version)
