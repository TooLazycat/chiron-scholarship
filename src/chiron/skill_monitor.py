"""Consume public scan diagnostics and journal fixed offline technology comparisons."""

import json
import re
from pathlib import Path

from .core import ChironError, digest, json_text, now
from .infrastructure import Database
from .skill_advisories import latest as latest_advisory
from .skill_discovery import NEEDS, POLICY_STOP, RETRY, propose_candidates
from .skill_evaluation import evaluate_candidates, pin_reviewed, probe_available, probe_revision
from .skill_registry import _decision, _require_public, _revision, read_registry

MODES = ("live", "live_snapshot", "fixture")
ACTIONS = {
    "IMPROVED_ON_SAMPLE": "VERIFY_ON_NEW_PANEL",
    "NO_MEASURED_GAIN": "KEEP_BASELINE",
    "REGRESSION": "KEEP_BASELINE",
}
LEASE_SECONDS = 120
SPECIFIC_CAUSES = {
    "FEED_PARSE_FAILED": ("listing", "INVALID_RESPONSE"),
    "HWP_UNSUPPORTED": ("attachment", "ATTACHMENT_UNSUPPORTED"),
}


def _codes(report, mode):
    if not isinstance(report, dict) or report.get("mode") != mode:
        return set()
    if report.get("status") in {"BLOCKED", "LOGIN_REQUIRED"}:
        barrier = report.get("failure_code")
        if isinstance(barrier, str) and NEEDS.get(barrier) == POLICY_STOP:
            return {barrier}
        return {report["status"]}
    code = report.get("failure_code")
    codes = set()
    specialized = set()
    stages = report.get("stages")
    if isinstance(stages, dict) and stages.get("mode") == mode:
        failures = stages.get("failures")
        if isinstance(failures, list):
            for item in failures[:256]:
                if not isinstance(item, dict) or item.get("stage") not in (
                    "listing",
                    "pagination",
                    "detail",
                    "attachment",
                ):
                    continue
                resource = item.get("resource")
                if not isinstance(resource, str) or not re.fullmatch(r"[0-9a-f]{24}", resource):
                    continue
                parent, cause = item.get("code"), item.get("cause")
                if isinstance(cause, str) and cause in SPECIFIC_CAUSES:
                    if (item["stage"], parent) == SPECIFIC_CAUSES[cause]:
                        specialized.add(parent)
                        codes.add(cause)
                        continue
                    cause = None
                for value in (parent, cause):
                    if isinstance(value, str) and value in NEEDS:
                        codes.add(value)
    if isinstance(code, str) and code in NEEDS and code not in specialized:
        codes.add(code)
    barriers = {c for c in codes if NEEDS[c] == POLICY_STOP}
    if barriers:
        return barriers
    if isinstance(code, str) and NEEDS.get(code) == RETRY:
        return {code}
    return codes


def _consume(db, mode, limit):
    with db.transaction(write=True) as conn:
        rows = conn.execute(
            """SELECT q.scan_id, CASE WHEN length(s.report)<=262144 THEN s.report END AS report
               FROM skill_scan_queue q JOIN scans s ON s.id=q.scan_id
               WHERE q.mode=? ORDER BY q.rowid LIMIT ?""",
            (mode, limit),
        ).fetchall()
        for row in rows:
            try:
                report = json.loads(row["report"]) if row["report"] else {}
            except (ValueError, RecursionError):
                report = {}
            for code in sorted(_codes(report, mode)):
                conn.execute(
                    """INSERT INTO skill_observed_needs VALUES (?,?,1,?)
                       ON CONFLICT(mode,code) DO UPDATE SET observations=observations+1,
                       scan_id=excluded.scan_id""",
                    (mode, code, row["scan_id"]),
                )
            conn.execute("DELETE FROM skill_scan_queue WHERE scan_id=?", (row["scan_id"],))
        more = bool(
            conn.execute("SELECT 1 FROM skill_scan_queue WHERE mode=? LIMIT 1", (mode,)).fetchone()
        )
    return len(rows), more


def _suite_key(conn, row, revision, suite):
    advisory = latest_advisory(conn, row["name"], row["version"])
    if advisory is not None:
        suite = digest(json_text([suite, advisory["source_revision"], advisory["records_sha256"]]))
    # An operator can withdraw and reopen the same package without changing its pin.
    # Keep the original cache key for reviews shipped in the catalog.
    cycle = conn.execute(
        "SELECT id FROM skill_reviews WHERE name=? AND revision_key=? AND state='REVIEWED' "
        "ORDER BY id DESC LIMIT 1",
        (row["name"], revision),
    ).fetchone()
    return digest(json_text([suite, "operator_review", cycle[0]])) if cycle else suite


def _claim(db, row, key, signal, retry):
    revision = key[2]
    with db.transaction(write=True) as conn:
        state = _decision(row, revision, conn)[0]
        if not pin_reviewed(dict(row, state=state)):
            return {"state": "REVIEW_REQUIRED"}
        key = (*key[:3], _suite_key(conn, row, revision, key[3]))
        last = conn.execute(
            """SELECT *, lease_until>CAST(strftime('%s','now') AS INTEGER) AS leased FROM skill_monitor_runs
               WHERE mode=? AND name=? AND revision_key=? AND suite_key=? ORDER BY id DESC LIMIT 1""",
            key,
        ).fetchone()
        if last:
            if last["state"] == "RUNNING":
                if last["leased"]:
                    return {"state": "IN_PROGRESS", "run_id": last["id"]}
                conn.execute(
                    "UPDATE skill_monitor_runs SET state='INTERRUPTED', finished_at=? WHERE id=?",
                    (now(), last["id"]),
                )
            if last["state"] == "FINISHED" and (
                not retry or last["next_action"] != "CHECK_PROBE_ENVIRONMENT"
            ):
                return {
                    "state": "CACHED",
                    "run_id": last["id"],
                    "next_action": last["next_action"],
                    "status": json.loads(last["result"])["status"],
                }
        run = conn.execute(
            """INSERT INTO skill_monitor_runs(mode,name,revision_key,suite_key,code,scan_id,
                   state,started_at,lease_until) VALUES(?,?,?,?,?,?,'RUNNING',?,CAST(strftime('%s','now') AS INTEGER)+?)""",
            (*key, signal["code"], signal["scan_id"], now(), LEASE_SECONDS),
        ).lastrowid
    return {"state": "CLAIMED", "run_id": run}


def _finish(db, registry, name, revision, run, result, suite):
    catalog = read_registry(registry)
    row = next((r for r in catalog if r["name"] == name), None)
    with db.transaction(write=True) as conn:
        current = row is not None and revision == _revision(row)
        if current:
            claim_suite = conn.execute(
                "SELECT suite_key FROM skill_monitor_runs WHERE id=?", (run,)
            ).fetchone()
            current = (
                bool(claim_suite)
                and claim_suite[0] == _suite_key(conn, row, revision, suite)
                and pin_reviewed(dict(row, state=_decision(row, revision, conn)[0]))
            )
        state = "FINISHED" if current else "SUPERSEDED"
        action = (
            ACTIONS.get(result["status"], "CHECK_PROBE_ENVIRONMENT")
            if current
            else "REVIEW_REQUIRED"
        )
        if (
            current
            and result["status"] == "IMPROVED_ON_SAMPLE"
            and (
                result.get("candidate_backend")
                and result["candidate_backend"]
                == result.get("product_default_with_candidate_installed")
            )
        ):
            action = "KEEP_EXISTING_ADAPTER"
        updated = conn.execute(
            """UPDATE skill_monitor_runs SET state=?,finished_at=?,result=?,next_action=?
               WHERE id=? AND state='RUNNING' AND lease_until>CAST(strftime('%s','now') AS INTEGER)""",
            (state, now(), json_text(result), action, run),
        ).rowcount
    return (
        {"status": result["status"], "next_action": action, "state": state}
        if updated
        else {"state": "LEASE_LOST"}
    )


def monitor_skills(
    registry: Path,
    db: Database,
    *,
    mode="live",
    max_scans=64,
    max_evaluations=2,
    retry_incomplete=False,
):
    _require_public(db)
    if mode not in MODES or type(retry_incomplete) is not bool:
        raise ValueError("Unknown observation mode or invalid retry option")
    for value, maximum in ((max_scans, 200), (max_evaluations, 5)):
        if type(value) is not int or not 1 <= value <= maximum:
            raise ValueError(f"Budget must be between 1 and {maximum}")
    catalog = read_registry(registry)
    consumed, more = _consume(db, mode, max_scans)
    with db.transaction() as conn:
        signals = [
            dict(row)
            for row in conn.execute(
                "SELECT code,observations,scan_id FROM skill_observed_needs WHERE mode=? ORDER BY observations DESC, code",
                (mode,),
            )
            if row["code"] in NEEDS
        ]
        rows = []
        for row in catalog:
            revision = _revision(row)
            rows.append(dict(row, state=_decision(row, revision, conn)[0], revision_key=revision))
    scheduled = {}
    for signal in signals:
        plan = propose_candidates(signal["code"], rows, github=False, provider=None)
        capability = plan["capability"]
        signal.update(capability=capability, internal_action=plan["internal_action"], candidates=[])
        for candidate in plan["candidates"]:
            name = candidate["name"]
            action = "REVIEW_CANDIDATE"
            if probe_available(candidate, capability) and pin_reviewed(candidate):
                scheduled.setdefault(name, (candidate, signal))
                action = "COMPARE_PINNED_PROBE"
            signal["candidates"].append(
                {
                    "name": name,
                    "revision_key": candidate["revision_key"],
                    "action": action,
                    "origin": candidate["origin"],
                    "version": candidate["version"],
                    "license": candidate["license"],
                    "replacement": candidate["replacement"],
                    "evaluation_inputs": "fixed_public_fixtures"
                    if action == "COMPARE_PINNED_PROBE"
                    else None,
                }
            )
    results = []
    pending_retries = []
    executed = 0

    def compare(candidate, signal, entry, suite):
        try:
            report = evaluate_candidates(
                {"capability": signal["capability"], "candidates": [candidate]}
            )
            result = report["results"][0]
        except (OSError, ChironError):
            result = {"name": candidate["name"], "status": "PROBE_FAILED"}
        entry.update(
            _finish(
                db,
                registry,
                candidate["name"],
                candidate["revision_key"],
                entry["run_id"],
                result,
                suite,
            )
        )

    for name, (candidate, signal) in scheduled.items():
        revision = candidate["revision_key"]
        key = (mode, name, revision, probe_revision(name))
        entry = {"name": name, "revision_key": revision}
        if executed >= max_evaluations:
            entry["state"] = "BUDGET_DEFERRED"
        else:
            entry.update(_claim(db, candidate, key, signal, retry=False))
            if entry["state"] == "CLAIMED":
                executed += 1
                compare(candidate, signal, entry, key[3])
            elif retry_incomplete and entry.get("next_action") == "CHECK_PROBE_ENVIRONMENT":
                pending_retries.append((candidate, signal, key, entry))
        results.append(entry)
    for candidate, signal, key, entry in pending_retries:
        if executed >= max_evaluations:
            break
        entry.update(_claim(db, candidate, key, signal, retry=True))
        if entry["state"] == "CLAIMED":
            executed += 1
            compare(candidate, signal, entry, key[3])
    return {
        "mode": mode,
        "scans_processed": consumed,
        "more_scans": more,
        "signals": signals,
        "evaluations_started": executed,
        "runs": results,
    }


def monitor_history(conn, name):
    history = []
    for row in conn.execute(
        """SELECT id,mode,revision_key,suite_key,scan_id,code,state,started_at,finished_at,result,next_action
           FROM skill_monitor_runs WHERE name=? ORDER BY id DESC LIMIT 30""",
        (name,),
    ):
        event = dict(row)
        event["result"] = json.loads(event["result"]) if event["result"] else None
        history.append(event)
    return history
