"""Persistent, single-worker collection jobs for the public opportunity store."""

import json
import math
import os
import re
import sqlite3
import time
from dataclasses import asdict, replace
from datetime import UTC, datetime
from uuid import uuid4

from . import collection_repair
from .collectors.factory import board_hosts
from .collectors.network import PublicHTTPS
from .core import ChironError, Health, Scan, digest, identifier, json_text, timestamp

LEASE_SECONDS = 300
MAX_ATTEMPTS = 3
RECHECK_SECONDS = 86_400
TRANSIENT = {"DNS_ERROR", "TIMEOUT", "CONNECTION_ERROR", "SERVER_ERROR", "LEASE_EXPIRED"}
QUARANTINE = {
    "ROBOTS_DISALLOWED",
    "ROBOTS_UNVERIFIED",
    "BLOCKED",
    "CAPTCHA",
    "LOGIN_REQUIRED",
    "RATE_LIMITED",
    "DESTINATION_DENIED",
    "RULE_UNVALIDATED",
    "RULE_DEGRADED",
    "SOURCE_DISABLED",
    "TLS_ERROR",
    "STRUCTURE_CHANGED",
    "PARSER_BROKEN",
}
COUNTERS = {
    "requests",
    "details_attempted",
    "pages_attempted",
    "pages_parsed",
    "details_parsed",
    "attachments_parsed",
    "recovery_attempts",
}
JOB_SELECT = """SELECT id,source_id,scheduled_at,available_at,state,mode,rule_version,
                       attempt_count,lease_until,finished_at,failure_code,scan_id FROM collection_jobs"""


def _bounded(name, value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}")
    return value


def _epoch(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(timestamp(value)).timestamp()
    if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value < 253402300800:
        raise ValueError("Expected a valid UTC timestamp or epoch seconds")
    return int(value)


def _time(epoch):
    return datetime.fromtimestamp(epoch, UTC).isoformat()


def _code(value):
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", value)
        else "COLLECTOR_ERROR"
    )


def _failure_scan(source, code, job, finished):
    health = {
        "ROBOTS_DISALLOWED": Health.BLOCKED,
        "BLOCKED": Health.BLOCKED,
        "CAPTCHA": Health.BLOCKED,
        "LOGIN_REQUIRED": Health.LOGIN_REQUIRED,
        "RATE_LIMITED": Health.RATE_LIMITED,
        "PARSER_BROKEN": Health.PARSER_FAILED,
        "STRUCTURE_CHANGED": Health.PARSER_FAILED,
    }.get(code, Health.UNVERIFIED)
    return Scan(
        source,
        health,
        _time(max(finished, job["started_at"])),
        started_at=_time(job["started_at"]),
        failure_code=code,
        truncated=True,
        window="scheduled source",
        mode=job["mode"],
    )


def _stats(report):
    result = {
        key: report[key] for key in COUNTERS if type(report.get(key)) is int and report[key] >= 0
    }
    kind = report.get("request_count_kind")
    if isinstance(kind, str) and re.fullmatch("[a-zA-Z0-9_-]{1,64}", kind):
        result["request_count_kind"] = kind
    if isinstance(report.get("recovery_attempts"), list):
        result["recovery_attempts"] = len(report["recovery_attempts"])
    if report.get("failures"):
        result["failures"] = [
            {"code": _code(row.get("code")), "stage": row["stage"]}
            | ({"cause": _code(row["cause"])} if row.get("cause") else {})
            for row in report["failures"][:32]
            if row.get("stage") in {"listing", "pagination", "detail", "attachment"}
        ]
    return result


class _DetailSelection:
    """Checkpoint only listing fingerprints and independently matched detail reads."""

    def __init__(self, store, job, at):
        self.store, self.job, self.at = store, job, at
        self.entries = {}
        self.selected = set()
        self.counts = {"new": 0, "changed": 0, "fresh": 0, "pending_or_stale": 0}

    def __call__(self, records, limit):
        keys = [record.key for record in records]
        previous = {}
        with self.store.db.transaction() as c:
            for offset in range(0, len(keys), 200):
                batch = keys[offset : offset + 200]
                placeholders = ",".join("?" for _ in batch)
                rows = c.execute(
                    f"SELECT * FROM collection_checkpoints WHERE source_id=? AND mode=? "
                    f"AND item_id IN ({placeholders})",
                    (self.job["source_id"], self.job["mode"], *batch),
                )
                previous.update((row["item_id"], row) for row in rows)
        due = []
        for index, record in enumerate(records):
            fingerprint = digest(json_text(record.storage()))
            old = previous.get(record.key)
            same = (
                old is not None
                and fingerprint == old["listing_hash"]
                and self.job["rule_version"] == old["rule_version"]
            )
            last_ok = old["last_detail_ok_at"] if same else None
            last_selected = old["last_selected_at"] if same else None
            self.entries[record.key] = (record.url, fingerprint, last_selected, last_ok)
            if old is None:
                self.counts["new"] += 1
            elif not same:
                self.counts["changed"] += 1
            elif last_ok is not None and self.at - last_ok < RECHECK_SECONDS:
                self.counts["fresh"] += 1
                continue
            else:
                self.counts["pending_or_stale"] += 1
            due.append((last_selected if last_selected is not None else -1, index, record))
        selected = [item[2] for item in sorted(due, key=lambda item: item[:2])[:limit]]
        self.selected = {record.key for record in selected}
        return selected

    def save(self, c, successful_urls, at):
        rows = []
        for key, (url, fingerprint, last_selected, last_ok) in self.entries.items():
            chosen = key in self.selected
            rows.append(
                (
                    self.job["source_id"],
                    self.job["mode"],
                    key,
                    fingerprint,
                    self.job["rule_version"],
                    at,
                    at if chosen else last_selected,
                    at if chosen and url in successful_urls else last_ok,
                )
            )
        c.executemany(
            """INSERT INTO collection_checkpoints VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(source_id,mode,item_id) DO UPDATE SET
               listing_hash=excluded.listing_hash,rule_version=excluded.rule_version,
               last_seen_at=excluded.last_seen_at,last_selected_at=excluded.last_selected_at,
               last_detail_ok_at=excluded.last_detail_ok_at""",
            rows,
        )


class CollectionJobs:
    def __init__(self, store, *, clock=time.time, frozen=False):
        self.store = store
        self.clock = clock
        self.frozen = frozen

    def _mutable(self):
        if self.frozen or os.environ.get("CHIRON_FREEZE") == "1":
            raise ChironError("FROZEN", "Collection jobs are disabled during freeze")

    def schedule(
        self,
        source_id,
        *,
        interval_seconds=3600,
        priority=0,
        max_pages=2,
        max_details=3,
        due_at=None,
        enabled=True,
        mode=None,
        repair_policy=None,
    ):
        """Create or update one source schedule. A repeated identical call preserves its due time."""
        self._mutable()
        identifier(source_id)
        _bounded("interval_seconds", interval_seconds, 60, 31_536_000)
        _bounded("priority", priority, -100, 100)
        _bounded("max_pages", max_pages, 1, 5)
        _bounded("max_details", max_details, 0, 20)
        if mode is not None and (
            not isinstance(mode, str) or mode not in {"live", "live_snapshot", "fixture"}
        ):
            raise ValueError("Unknown schedule mode")
        if type(enabled) is not bool:
            raise ValueError("enabled must be Boolean")
        if repair_policy is not None and (
            not isinstance(repair_policy, str) or repair_policy not in collection_repair.POLICIES
        ):
            raise ValueError("Unknown repair policy")
        source = self.store.source(source_id)
        now = _epoch(self.clock())
        with self.store.db.transaction(write=True) as c:
            old = c.execute(
                "SELECT * FROM collection_schedules WHERE source_id=?", (source_id,)
            ).fetchone()
            if due_at is None:
                due = (
                    old["next_due_at"]
                    if old and old["enabled"] and not old["suspended_reason"]
                    else now
                )
            else:
                due = _epoch(due_at)
            mode = mode if mode is not None else (old["mode"] if old else "live")
            repair_policy = (
                repair_policy
                if repair_policy is not None
                else (old["repair_policy"] if old else "manual")
            )
            settings = (
                interval_seconds,
                priority,
                max_pages,
                max_details,
                due,
                int(enabled),
                mode,
                repair_policy,
            )
            if old:
                keys = (
                    "interval_seconds",
                    "priority",
                    "max_pages",
                    "max_details",
                    "next_due_at",
                    "enabled",
                    "mode",
                    "repair_policy",
                )
                if tuple(old[key] for key in keys) != settings or old["suspended_reason"]:
                    self._cancel_open(c, source_id, now)
            c.execute(
                """INSERT INTO collection_schedules(source_id,interval_seconds,priority,max_pages,max_details,next_due_at,enabled,mode,repair_policy)
                   VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(source_id) DO UPDATE SET interval_seconds=excluded.interval_seconds,
                   priority=excluded.priority,max_pages=excluded.max_pages,max_details=excluded.max_details,
                   next_due_at=excluded.next_due_at,enabled=excluded.enabled,mode=excluded.mode,repair_policy=excluded.repair_policy,suspended_reason=NULL""",
                (source_id, *settings),
            )
            c.execute("DELETE FROM collection_schedule_hosts WHERE source_id=?", (source_id,))
            c.executemany(
                "INSERT INTO collection_schedule_hosts VALUES(?,?)",
                [(source_id, host) for host in sorted(board_hosts(source))],
            )
            row = c.execute(
                "SELECT * FROM collection_schedules WHERE source_id=?", (source_id,)
            ).fetchone()
        return dict(row)

    @staticmethod
    def _cancel_open(c, source_id, at):
        # A job already performing I/O keeps its lease until it returns or expires.
        # This prevents a reschedule from starting a second simultaneous fetch.
        c.execute(
            "UPDATE collection_jobs SET failure_code='SCHEDULE_CHANGED' WHERE source_id=? AND state='running'",
            (source_id,),
        )
        c.execute(
            """UPDATE collection_jobs SET state='cancelled',finished_at=?,failure_code='SCHEDULE_CHANGED'
               WHERE source_id=? AND state IN ('queued','retry')""",
            (at, source_id),
        )

    def _claim(self, mode):
        self._mutable()
        at = _epoch(self.clock())
        with self.store.db.transaction(write=True) as c:
            # An explicit schedule-mode change may have cancelled an abandoned attempt
            # belonging to the old worker. Its lease still protects the in-flight read.
            abandoned = c.execute(
                """SELECT j.* FROM collection_jobs j JOIN collection_schedules s USING(source_id)
                   WHERE j.state='running' AND j.mode<>s.mode AND s.mode=?
                   AND j.failure_code='SCHEDULE_CHANGED' AND j.lease_until<=?""",
                (mode, at),
            ).fetchall()
            for cancelled in abandoned:
                self._close(c, cancelled, at, "cancelled", "SCHEDULE_CHANGED", {}, None)
            old = c.execute(
                "SELECT * FROM collection_jobs WHERE state='running' AND mode=?", (mode,)
            ).fetchone()
            if old:
                if old["lease_until"] > at:
                    return None
                if old["failure_code"] == "SCHEDULE_CHANGED":
                    self._close(c, old, at, "cancelled", "SCHEDULE_CHANGED", {}, None)
                else:
                    self._close(c, old, at, "failed", "LEASE_EXPIRED", {}, None)
            c.execute(
                """INSERT INTO collection_jobs(id,source_id,scheduled_at,available_at,state,mode)
                   SELECT lower(hex(randomblob(16))),s.source_id,s.next_due_at,s.next_due_at,'queued',s.mode
                   FROM collection_schedules s JOIN sources src ON src.id=s.source_id
                   WHERE s.enabled=1 AND s.suspended_reason IS NULL AND s.mode=? AND s.next_due_at<=?
                   AND json_extract(src.config,'$.enabled')=1 AND NOT EXISTS (
                       SELECT 1 FROM collection_jobs j WHERE j.source_id=s.source_id
                        AND j.state IN ('queued','running','retry'))""",
                (mode, at),
            )
            row = c.execute(
                """SELECT j.*,s.max_pages,s.max_details,s.repair_policy,a.version AS active_version,
                      (SELECT max(id) FROM rule_events e WHERE e.source_id=j.source_id
                       AND e.version=a.version) AS active_event
                   FROM collection_jobs j JOIN collection_schedules s USING(source_id)
                   JOIN sources src ON src.id=j.source_id LEFT JOIN active_rules a USING(source_id)
                   WHERE j.state IN ('queued','retry') AND j.available_at<=? AND j.mode=? AND s.mode=j.mode
                   AND s.enabled=1 AND s.suspended_reason IS NULL AND json_extract(src.config,'$.enabled')=1
                   AND NOT EXISTS (SELECT 1 FROM collection_schedule_hosts h JOIN collection_host_limits l
                     ON h.host=l.host AND l.mode=s.mode WHERE h.source_id=s.source_id AND l.next_allowed_at>?)
                   ORDER BY s.priority DESC,j.available_at,j.scheduled_at,j.source_id LIMIT 1""",
                (at, mode, at),
            ).fetchone()
            if not row:
                return None
            job = dict(row)
            job.update(
                lease_token=uuid4().hex,
                lease_until=at + LEASE_SECONDS,
                attempt_count=row["attempt_count"] + 1,
                rule_version=row["active_version"],
                mode=mode,
                started_at=at,
            )
            c.execute(
                """UPDATE collection_jobs SET state='running',mode=:mode,rule_version=:rule_version,
                   lease_token=:lease_token,lease_until=:lease_until,attempt_count=:attempt_count,failure_code=NULL
                   WHERE id=:id""",
                job,
            )
            c.execute(
                """INSERT INTO collection_attempts(job_id,number,rule_version,started_at,outcome)
                   VALUES(:id,:attempt_count,:rule_version,:started_at,'running')""",
                job,
            )
        return job

    @staticmethod
    def _close(c, job, at, outcome, failure, stats, scan_id):
        source_id = job["source_id"]
        if failure == "LEASE_EXPIRED" or outcome == "cancelled" or failure == "RULE_DEGRADED":
            collection_repair.interrupt(
                c,
                job["id"],
                at,
                "interrupted" if failure == "LEASE_EXPIRED" else "cancelled",
                failure,
            )
        c.execute(
            """UPDATE collection_attempts SET finished_at=?,outcome=?,failure_code=?,stats=?,scan_id=?
               WHERE job_id=? AND number=? AND outcome='running'""",
            (
                at,
                "interrupted" if failure == "LEASE_EXPIRED" else outcome,
                failure,
                json_text(stats),
                scan_id,
                job["id"],
                job["attempt_count"],
            ),
        )
        retry = failure in TRANSIENT and job["attempt_count"] < MAX_ATTEMPTS
        if retry:
            state = "retry"
            available = at + 30 * (2 ** (job["attempt_count"] - 1))
        else:
            state, available = outcome, at
            if failure != "SCHEDULE_CHANGED":
                c.execute(
                    """UPDATE collection_schedules SET next_due_at=? + interval_seconds,suspended_reason=?
                       WHERE source_id=?""",
                    (at, failure if failure in QUARANTINE else None, source_id),
                )
        c.execute(
            """UPDATE collection_jobs SET state=?,failure_code=?,available_at=?,finished_at=?,
               scan_id=?,lease_token=NULL,lease_until=NULL WHERE id=?""",
            (state, failure, available, None if retry else at, scan_id, job["id"]),
        )

    def _finish(self, job, scan, report, selector, delays, repair=None):
        self._mutable()
        at = _epoch(self.clock())
        failure = _code(scan.failure_code) if scan.failure_code else None
        for problem in report.get("failures", ()):
            if problem.get("code") in QUARANTINE:
                failure = problem["code"]
                break
        stats = _stats(report) | {"incremental": selector.counts}
        if repair is not None:
            stats["collection_requests"] = stats.get("requests", 0)
            stats["repair_requests"] = repair["requests"]
            stats["requests"] = stats["collection_requests"] + stats["repair_requests"]
        stats["duration_seconds"] = max(0, at - job["started_at"])
        scan = replace(scan, stages={**(scan.stages or {}), "incremental": selector.counts})
        with self.store.db.transaction(write=True) as c:
            row = c.execute("SELECT * FROM collection_jobs WHERE id=?", (job["id"],)).fetchone()
            if (
                row["state"] != "running"
                or row["lease_token"] != job["lease_token"]
                or row["lease_until"] <= at
            ):
                raise ChironError("LEASE_LOST", "Job ownership changed before results committed")
            active = c.execute(
                "SELECT version FROM active_rules WHERE source_id=?", (job["source_id"],)
            ).fetchone()
            source_config = c.execute(
                "SELECT config FROM sources WHERE id=?", (job["source_id"],)
            ).fetchone()
            if row["failure_code"] == "SCHEDULE_CHANGED":
                self._close(c, job, at, "cancelled", "SCHEDULE_CHANGED", stats, None)
            elif (active[0] if active else None) != job["rule_version"] or json.loads(
                source_config[0]
            ) != json.loads(json_text(asdict(scan.source))):
                self._close(c, job, at, "cancelled", "CONFIG_CHANGED", stats, None)
            elif (
                job["rule_version"]
                and failure != "RULE_DEGRADED"
                and self.store.rule(job["source_id"], job["rule_version"]).get("lifecycle_state")
                == "DEGRADED"
            ):
                self._close(c, job, at, "failed", "RULE_DEGRADED", stats, None)
            else:
                inspection = collection_repair.inspect_followup(
                    c, job, scan, report.get("detail_ok_urls", ())
                )
                [run] = self.store.apply_in_transaction(c, [scan])
                selector.save(c, set(report.get("detail_ok_urls", ())), at)
                outcome = (
                    "succeeded"
                    if scan.status in (Health.WORKING, Health.EMPTY_VERIFIED)
                    else ("partial" if scan.listing_parsed else "failed")
                )
                self._close(c, job, at, outcome, failure, stats, run["run_id"])
                collection_repair.followup(c, self.store, job, inspection, run["run_id"])
                if repair is None:
                    collection_repair.interrupt(c, job["id"], at, "failed", "REPAIR_INCOMPLETE")
                else:
                    collection_repair.finish(c, self.store, job, scan.source, repair, at)
            hosts = c.execute(
                "SELECT host FROM collection_schedule_hosts WHERE source_id=?", (job["source_id"],)
            )
            for (host,) in hosts:
                delay = delays.get(host, 2)
                if type(delay) not in (int, float) or not math.isfinite(delay) or delay < 0:
                    delay = 86_400 * 365
                c.execute(
                    """INSERT INTO collection_host_limits VALUES(?,?,?) ON CONFLICT(host,mode)
                       DO UPDATE SET next_allowed_at=max(next_allowed_at,excluded.next_allowed_at)""",
                    (host, job["mode"], min(253402300799, at + max(2, math.ceil(delay)))),
                )
            completed = dict(c.execute(JOB_SELECT + " WHERE id=?", (job["id"],)).fetchone())
            recovery = collection_repair.result_for(c, job["id"])
            if recovery:
                completed["repair"] = recovery
            return completed

    def run_one(self, *, fetcher_factory=None, mode="live"):
        """Run at most one due job; a supplied fetcher factory receives the registered Source."""
        self._mutable()
        if (
            not isinstance(mode, str)
            or mode not in {"live", "live_snapshot", "fixture"}
            or (mode != "live" and fetcher_factory is None)
        ):
            raise ValueError("Replay requires an explicit fetcher and valid mode")
        job = self._claim(mode)
        if job is None:
            return None
        source = self.store.source(job["source_id"])
        selector = _DetailSelection(self.store, job, _epoch(self.clock()))
        report, delays = {}, {}
        repair = None
        try:
            if not job["rule_version"]:
                raise ChironError("RULE_UNVALIDATED", "A validated active rule is required")
            active = self.store.rule(source.id, job["rule_version"])
            if active.get("lifecycle_state") == "DEGRADED":
                raise ChironError("RULE_DEGRADED", "Repair the degraded rule before collection")
            if active["state"] != "validated" or (
                mode != "fixture" and active["report"].get("mode") not in {"live", "live_snapshot"}
            ):
                raise ChironError(
                    "RULE_UNVALIDATED", "Live collection requires a rule validated on real pages"
                )
            if not source.enabled:
                raise ChironError("SOURCE_DISABLED", "The source is disabled")
            from .collectors.runtime import run_collection

            fetcher = (
                fetcher_factory(source) if fetcher_factory else PublicHTTPS(board_hosts(source))
            )
            try:
                scan, report = run_collection(
                    source,
                    active["config"],
                    fetcher,
                    max_pages=job["max_pages"],
                    max_details=job["max_details"],
                    mode=mode,
                    retries=0,
                    select_details=selector,
                )
                repair = collection_repair.investigate(
                    self.store,
                    job,
                    scan,
                    fetcher,
                    source,
                    lambda: _epoch(self.clock()),
                    self._mutable,
                )
            finally:
                if isinstance(fetcher, PublicHTTPS):
                    delays = fetcher.host_delays()
        except sqlite3.DatabaseError:
            # The database itself may be unavailable. Keep the lease for safe crash recovery.
            raise
        except Exception as exc:
            if isinstance(exc, ChironError):
                if exc.code == "FROZEN":
                    raise
                code = _code(exc.code)
            elif isinstance(exc, OSError):
                code = "CONNECTION_ERROR"
            elif isinstance(exc, ValueError):
                code = "INVALID_RESPONSE"
            else:
                # A broken adapter must not stop the other source schedules or log raw input.
                code = "COLLECTOR_ERROR"
            scan = _failure_scan(source, code, job, _epoch(self.clock()))
        try:
            return self._finish(job, scan, report, selector, delays, repair)
        except ValueError:
            # The entire scan transaction has already rolled back if persisted evidence was invalid.
            invalid = _failure_scan(source, "INVALID_COLLECTED_DATA", job, _epoch(self.clock()))
            clean = _DetailSelection(self.store, job, job["started_at"])
            return self._finish(job, invalid, {}, clean, delays)

    def status(self, source_id=None, *, failed_only=False, limit=50):
        """Report public schedules, job traces and attempts. Epoch timestamps are UTC seconds."""
        _bounded("limit", limit, 1, 200)
        if source_id is not None:
            identifier(source_id)
        clause = " WHERE source_id=?" if source_id is not None else ""
        args = (source_id,) if source_id is not None else ()
        if type(failed_only) is not bool:
            raise ValueError("failed_only must be Boolean")
        jobs_clause = clause
        if failed_only:
            jobs_clause += (" AND " if clause else " WHERE ") + "failure_code IS NOT NULL"
        with self.store.db.transaction() as c:
            schedules = [
                dict(row)
                for row in c.execute(
                    "SELECT * FROM collection_schedules"
                    + clause
                    + " ORDER BY priority DESC,next_due_at,source_id LIMIT ?",
                    (*args, limit),
                )
            ]
            jobs = [
                dict(row)
                for row in c.execute(
                    JOB_SELECT + jobs_clause + " ORDER BY scheduled_at DESC,rowid DESC LIMIT ?",
                    (*args, limit),
                )
            ]
            totals = {
                "schedules": c.execute(
                    "SELECT count(*) FROM collection_schedules" + clause, args
                ).fetchone()[0],
                "jobs": c.execute(
                    "SELECT count(*) FROM collection_jobs" + jobs_clause, args
                ).fetchone()[0],
            }
            repairs = collection_repair.recent(c, source_id, limit)
            attempts = []
            if jobs:
                job_ids = [job["id"] for job in jobs]
                placeholders = ",".join("?" for _ in job_ids)
                attempts = [
                    dict(row) | {"stats": json.loads(row["stats"] or "{}")}
                    for row in c.execute(
                        f"SELECT * FROM collection_attempts WHERE job_id IN ({placeholders}) "
                        "ORDER BY started_at DESC,job_id,number DESC",
                        job_ids,
                    )
                ]
        return {
            "schedules": schedules,
            "jobs": jobs,
            "attempts": attempts,
            "repairs": repairs,
            "limit": limit,
            "totals": totals,
            "truncated": any(count > limit for count in totals.values()),
        }
