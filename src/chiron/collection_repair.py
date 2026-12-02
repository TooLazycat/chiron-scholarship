"""Opt-in, single-attempt structural repair inside the collection worker's lease."""

import json
import sqlite3
from dataclasses import asdict

from .collectors.discovery import auto_develop
from .collectors.network import PublicHTTPS
from .core import ChironError, EvidenceStatus, canonical_url, digest, json_text

POLICIES = {"manual", "propose", "activate_validated"}
STRUCTURAL = {"PARSER_BROKEN", "STRUCTURE_CHANGED"}


class _TwoPages:
    def __init__(self, fetcher, check):
        self.fetcher, self.check = fetcher, check
        self.reads = 0
        self.remaining = fetcher.remaining if isinstance(fetcher, PublicHTTPS) else None

    def usage(self):
        if self.remaining is not None:
            return {
                "page_reads": self.reads,
                "requests": self.remaining - self.fetcher.remaining,
                "request_count_kind": "transport",
            }
        return {"page_reads": self.reads, "requests": self.reads, "request_count_kind": "logical"}

    def get(self, url):
        if self.reads >= 2:
            raise ChironError("BUDGET_EXHAUSTED", "Repair is limited to training and holdout")
        self.check()
        self.reads += 1
        return self.fetcher.get(url)


def _reserve(store, job, source, diagnostic, at):
    with store.db.transaction(write=True) as c:
        state = c.execute(
            """SELECT j.state,j.lease_token,j.lease_until,j.failure_code,s.repair_policy,s.mode,
                      s.enabled,a.version,src.config
               FROM collection_jobs j JOIN collection_schedules s USING(source_id)
               JOIN sources src ON src.id=j.source_id LEFT JOIN active_rules a USING(source_id)
               WHERE j.id=?""",
            (job["id"],),
        ).fetchone()
        if (
            not state
            or state["state"] != "running"
            or state["lease_token"] != job["lease_token"]
            or state["lease_until"] <= at
            or state["failure_code"]
            or not state["enabled"]
            or state["mode"] != job["mode"]
            or state["repair_policy"] != job["repair_policy"]
            or state["version"] != job["rule_version"]
            or json.loads(state["config"]) != json.loads(json_text(asdict(source)))
        ):
            return False
        # A repaired rule must collect successfully before opening another automatic incident.
        pending = c.execute(
            """SELECT 1 FROM collection_repairs WHERE source_id=? AND mode=? AND
               candidate_version=? AND state='activated' AND followup_state<>'recollected'""",
            (source.id, job["mode"], job["rule_version"]),
        ).fetchone()
        if pending:
            return False
        event = c.execute(
            "SELECT max(id) FROM rule_events WHERE source_id=? AND version=?",
            (source.id, job["rule_version"]),
        ).fetchone()[0]
        if event is None or event != job["active_event"]:
            return False
        return bool(
            c.execute(
                """INSERT INTO collection_repairs(job_id,source_id,original_version,original_event,mode,policy,
                   started_at,state,diagnostic) VALUES(?,?,?,?,?,?,?,'running',?)
               ON CONFLICT DO NOTHING""",
                (
                    job["id"],
                    source.id,
                    job["rule_version"],
                    event,
                    job["mode"],
                    job["repair_policy"],
                    at,
                    diagnostic,
                ),
            ).rowcount
        )


def investigate(store, job, scan, fetcher, source, clock, mutable):
    if (
        job["repair_policy"] == "manual"
        or scan.failure_code not in STRUCTURAL
        or scan.listing_parsed
        or scan.records
    ):
        return None
    if any(
        item.get("code") not in STRUCTURAL or item.get("stage") != "listing"
        for item in (scan.stages or {}).get("failures", ())
    ):
        return None
    active = store.rule(source.id, job["rule_version"])
    if job["mode"] != "live" and active["report"].get("mode") != job["mode"]:
        return None
    if not _reserve(store, job, source, scan.failure_code, clock()):
        return None

    def check():
        mutable()
        with store.db.transaction() as c:
            allowed = c.execute(
                """SELECT 1 FROM collection_repairs r JOIN collection_jobs j ON j.id=r.job_id
                   JOIN collection_schedules s ON s.source_id=r.source_id
                   JOIN active_rules a ON a.source_id=r.source_id AND a.version=r.original_version
                   WHERE r.job_id=? AND r.state='running' AND j.state='running' AND j.failure_code IS NULL
                   AND j.lease_token=? AND j.lease_until>? AND s.enabled=1 AND s.mode=r.mode
                   AND s.repair_policy=r.policy AND r.original_event=(SELECT max(id) FROM rule_events
                       WHERE source_id=r.source_id AND version=r.original_version)""",
                (job["id"], job["lease_token"], clock()),
            ).fetchone()
        if not allowed:
            raise ChironError(
                "REPAIR_AUTHORITY_CHANGED", "Repair is no longer authorized for this lease"
            )

    pages = _TwoPages(fetcher, check)
    try:
        result = auto_develop(store, source, pages, mode=job["mode"], repair=True, frozen=True)
    except sqlite3.DatabaseError:
        raise
    except Exception as exc:
        if isinstance(exc, ChironError) and exc.code == "FROZEN":
            raise
        cause = exc.__cause__
        return {
            "code": exc.code if isinstance(exc, ChironError) else "REPAIR_ERROR",
            "cause": cause.code if isinstance(cause, ChironError) else None,
            **pages.usage(),
            "attempts": (),
        }
    return {
        "code": result.get("diagnosis", "REPAIR_UNRESOLVED"),
        **pages.usage(),
        "label_basis": result.get("label_basis"),
        "previous": result.get("previous"),
        "attempts": result.get("attempts", ())[:3],
    }


def interrupt(c, job_id, at, state, diagnostic):
    c.execute(
        """UPDATE collection_repairs SET finished_at=?,state=?,
           report=json_set(report,'$.trigger',diagnostic,'$.next_action','operator_review',
                           '$.unconfirmed','replacement_rule_and_recollection'),diagnostic=?
           WHERE job_id=? AND state='running'""",
        (at, state, diagnostic, job_id),
    )


def finish(c, store, job, source, result, at):
    """Caller already owns a current lease and checked source identity in this write transaction."""
    if result is None:
        return
    record = c.execute("SELECT * FROM collection_repairs WHERE job_id=?", (job["id"],)).fetchone()
    if not record or record["state"] != "running":
        return
    policy = c.execute(
        "SELECT enabled,mode,repair_policy FROM collection_schedules WHERE source_id=?",
        (source.id,),
    ).fetchone()
    if (
        not policy["enabled"]
        or policy["mode"] != job["mode"]
        or policy["repair_policy"] != record["policy"]
    ):
        interrupt(c, job["id"], at, "cancelled", "SCHEDULE_CHANGED")
        return
    last_event = c.execute(
        "SELECT max(id) FROM rule_events WHERE source_id=? AND version=?",
        (source.id, job["rule_version"]),
    ).fetchone()[0]
    if last_event != record["original_event"]:
        interrupt(c, job["id"], at, "cancelled", "VERSION_CONFLICT")
        return
    attempts = result["attempts"]
    evidence = [
        {
            key: attempt[key]
            for key in (
                "version",
                "passed",
                "code",
                "expected",
                "returned",
                "precision_hits",
                "novel_holdout_rows",
                "published_holdout",
                "training_sha256",
                "holdout_sha256",
                "labels_sha256",
            )
            if key in attempt
        }
        for attempt in attempts
    ]
    validation = {
        "trigger": record["diagnostic"],
        "additional_pages": result["page_reads"],
        "additional_requests": result["requests"],
        "request_count_kind": result["request_count_kind"],
        "attempts": evidence,
        "label_basis": result.get("label_basis"),
        "next_action": "operator_review",
        "unconfirmed": "replacement_rule_and_recollection",
    }
    if result.get("cause") in {"HOLDOUT_TITLE_COLUMN_UNCONFIRMED", "NEXT_PAGE_UNCONFIRMED"}:
        validation["cause"] = result["cause"]
    candidate = next((entry for entry in attempts if entry.get("passed")), None)
    state, code, version, followup = "failed", result["code"], None, "none"
    if (
        candidate
        and result.get("previous") == job["rule_version"]
        and result.get("label_basis") == "semantic_title_column"
        and candidate.get("mode") == job["mode"]
        and candidate.get("published_holdout") is True
        and candidate.get("novel_holdout_rows", 0) >= 2
    ):
        activate = record["policy"] == "activate_validated"
        try:
            version = store.commit_repair_candidate(
                c,
                source,
                expected_active=job["rule_version"],
                candidate=candidate,
                activate=activate,
            )
        except ChironError as exc:
            if exc.code not in {"VERSION_CONFLICT", "RULE_SCOPE_CHANGED", "RULE_UNVALIDATED"}:
                raise
            code = exc.code
        else:
            state, code = ("activated" if activate else "proposed"), "HOLDOUT_VALIDATED"
            if activate:
                # The source's live request interval and host cooldown still apply on the next claim.
                c.execute(
                    "UPDATE collection_schedules SET suspended_reason=NULL,next_due_at=? WHERE source_id=?",
                    (at, source.id),
                )
                followup = "pending"
                validation["activation_event"] = c.execute(
                    "SELECT max(id) FROM rule_events WHERE source_id=? AND version=?",
                    (source.id, version),
                ).fetchone()[0]
            validation.update(
                next_action="scheduled_recollection" if activate else "operator_activation",
                unconfirmed="recollection",
            )
    c.execute(
        """UPDATE collection_repairs SET state=?,finished_at=?,diagnostic=?,candidate_version=?,
           report=?,followup_state=? WHERE job_id=? AND state='running'""",
        (state, at, code, version, json_text(validation), followup, job["id"]),
    )


def inspect_followup(c, job, scan, detail_urls):
    """Compare newly read fields before the public store merges in historical evidence."""
    pending = c.execute(
        """SELECT json_extract(v.report,'$.holdout_url') AS holdout_url, r.job_id
           FROM collection_repairs r JOIN rules v
           ON (v.source_id,v.version)=(r.source_id,r.candidate_version)
           WHERE r.source_id=? AND r.mode=? AND r.candidate_version=? AND r.followup_state='pending'
           ORDER BY r.original_event DESC LIMIT 1""",
        (job["source_id"], job["mode"], job["rule_version"]),
    ).fetchone()
    if not pending:
        return None
    stages = scan.stages or {}
    target = digest(canonical_url(pending["holdout_url"])) if pending["holdout_url"] else None
    holdout = next(
        (page for page in stages.get("listing_pages", ())[1:] if page["url_sha256"] == target), None
    )
    checked = set(detail_urls)
    unconfirmed = {}
    field_groups = (
        ("published_at",),
        ("deadline_at", "deadline_mode", "application_schedule"),
        ("eligibility",),
    )
    for record in scan.records:
        if record.url not in checked:
            continue
        row = c.execute(
            """SELECT fields FROM observations WHERE opportunity_id=? AND source_id=?
               AND external_id=? AND observed_at<=?""",
            (record.key, job["source_id"], record.external_id, scan.observed_at),
        ).fetchone()
        if not row:
            continue
        previous = json.loads(row[0])
        if previous.get("mode") != job["mode"]:
            continue
        old_fields = previous["record"]["evidence"]
        for alternatives in field_groups:
            if any(
                (value := record.evidence.get(field)) and value.status == EvidenceStatus.VERIFIED
                for field in alternatives
            ):
                continue
            # A rolling deadline can precede a fixed deadline or follow one. Report the
            # previously witnessed form, once per notice, when all alternatives disappear.
            for field in alternatives:
                prior = old_fields.get(field, {})
                if (
                    prior.get("status") == EvidenceStatus.VERIFIED
                    and prior.get("method", "").startswith("detail-labelled-text")
                    and prior.get("url") == record.url
                ):
                    unconfirmed[field] = unconfirmed.get(field, 0) + 1
                    break
    code = scan.failure_code
    if not code:
        if holdout is None:
            code = "FOLLOWUP_HOLDOUT_UNOBSERVED"
        elif holdout["novel_records"] < 2:
            code = "FOLLOWUP_NOVEL_ROWS_UNCONFIRMED"
        elif not checked:
            code = "FOLLOWUP_DETAIL_UNOBSERVED"
        elif unconfirmed:
            code = "FOLLOWUP_FIELDS_UNCONFIRMED"
    return {
        "repair_job_id": pending["job_id"],
        "stage_failure_codes": sorted({problem["code"] for problem in stages.get("failures", ())}),
        "code": code,
        "holdout_reached": holdout is not None,
        "novel_holdout_rows": holdout["novel_records"] if holdout else None,
        "details_verified": len(checked),
        "unconfirmed_prior_fields": unconfirmed,
        "verified_fields": {
            field: statuses.get("VERIFIED", 0)
            for field, statuses in stages.get("field_states", {}).items()
        },
    }


def _restore_after_regression(c, store, job, inspection):
    """Roll back only the automatic activation that authorized this probe."""
    if (
        inspection["code"] not in STRUCTURAL | {"FOLLOWUP_FIELDS_UNCONFIRMED"}
        or set(inspection["stage_failure_codes"]) - STRUCTURAL
    ):
        return None
    row = c.execute(
        """SELECT r.original_version FROM collection_repairs r
           JOIN collection_schedules s USING(source_id)
           JOIN active_rules a ON a.source_id=r.source_id AND a.version=r.candidate_version
           JOIN rule_events e ON e.id=json_extract(r.report,'$.activation_event')
               AND e.source_id=r.source_id AND e.version=a.version AND e.state='ACTIVE'
           WHERE r.job_id=? AND r.followup_state='pending' AND r.state='activated'
               AND s.enabled=1 AND s.mode=r.mode AND s.repair_policy=r.policy
               AND r.policy='activate_validated' AND e.id=?
               AND e.id=(SELECT max(id) FROM rule_events WHERE source_id=r.source_id
                         AND version IN (r.original_version,r.candidate_version))""",
        (inspection["repair_job_id"], job["active_event"]),
    ).fetchone()
    if row is None:
        return None
    try:
        store._switch_rule_in_transaction(c, job["source_id"], row[0], job["rule_version"])
    except ChironError as exc:
        if exc.code not in {
            "RULE_UNVALIDATED",
            "RULE_SCOPE_CHANGED",
            "RULE_VALIDATION_MODE",
            "VERSION_CONFLICT",
        }:
            raise
        return None
    return row[0]


def followup(c, store, job, inspection, scan_id):
    """Record one terminal probe while preserving an in-progress transient retry."""
    if (
        inspection is None
        or c.execute("SELECT state FROM collection_jobs WHERE id=?", (job["id"],)).fetchone()[0]
        == "retry"
    ):
        return
    success = inspection["code"] is None
    action = "resume_schedule" if success else "operator_review"
    restored = _restore_after_regression(c, store, job, inspection)
    if restored is not None:
        inspection["restored_version"] = restored
        action = "review_restored_rule"
    c.execute(
        """UPDATE collection_repairs SET followup_state=?,followup_scan_id=?,
           report=json_set(report,'$.next_action',?,'$.unconfirmed',?,'$.followup',json(?)) WHERE
           job_id=? AND followup_state='pending'""",
        (
            "recollected" if success else "failed",
            scan_id,
            action,
            "outside_observed_scope" if success else "recollection",
            json_text(inspection),
            inspection["repair_job_id"],
        ),
    )
    if not success:
        c.execute(
            "UPDATE collection_schedules SET suspended_reason=COALESCE(suspended_reason,?) WHERE source_id=?",
            (inspection["code"], job["source_id"]),
        )


def recent(c, source_id, limit):
    where = " WHERE source_id=?" if source_id else ""
    args = (source_id, limit) if source_id else (limit,)
    rows = c.execute(
        "SELECT * FROM collection_repairs" + where + " ORDER BY started_at DESC,rowid DESC LIMIT ?",
        args,
    )
    return [dict(row) | {"report": json.loads(row["report"])} for row in rows]


def result_for(c, job_id):
    repair = c.execute("SELECT * FROM collection_repairs WHERE job_id=?", (job_id,)).fetchone()
    return dict(repair) | {"report": json.loads(repair["report"])} if repair else None
