"""Local operator commands and bounded captures for reproducible collection."""

import base64
import json
import os
import time
from dataclasses import asdict
from pathlib import Path

from .collectors.discovery import auto_develop, discover_boards
from .collectors.factory import board_hosts
from .collectors.network import Document, Page, PublicHTTPS, validate_destination
from .collectors.runtime import STOP
from .core import ChironError, Source
from .directory import UniversityDirectory, config_path

COMMANDS = {
    "sources",
    "source-status",
    "board-history",
    "board-rollback",
    "board-diagnose",
    "university-import",
    "university-discover",
    "university-onboard",
    "source-onboard",
    "inventory-import",
    "jobs",
    "schedule-collection",
    "worker",
    "skill-discover",
    "skill-review",
    "skill-inspect",
    "skill-advisory",
    "skill-monitor",
}


def read_json(path: Path, limit: int = 4_000_000):
    if path.stat().st_size > limit:
        raise ChironError("INPUT_TOO_LARGE", "Local input exceeds the size allowance")
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Capture:
    def __init__(self, pages: dict, documents: dict | None = None):
        if not isinstance(pages, dict) or len(pages) > 200 or not isinstance(documents or {}, dict):
            raise ValueError("Invalid replay bundle")
        self.pages = pages
        self.documents = documents or {}

    @classmethod
    def open(cls, path: Path):
        data = read_json(path, 8_000_000)
        return cls(data["pages"], data.get("documents"))

    def get(self, url: str) -> Page:
        if url not in self.pages:
            raise ChironError("MISSING_SNAPSHOT", "No captured page is available for this URL")
        data = self.pages[url]
        if isinstance(data, str):
            data = {"body": data}
        return Page(url, data["body"], data.get("media_type", "text/html"))

    def get_document(self, url: str) -> Document:
        if url not in self.documents:
            raise ChironError(
                "MISSING_SNAPSHOT", "No captured attachment is available for this URL"
            )
        row = self.documents[url]
        data = base64.b64decode(row["base64"], validate=True)
        if len(data) > 1_000_000:
            raise ChironError("BODY_TOO_LARGE", "Attachment exceeds the network allowance")
        return Document(url, data, row["media_type"])


def _input_options(item) -> None:
    inputs = item.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--live", action="store_true")
    inputs.add_argument("--bundle", type=Path)
    item.add_argument("--from-live-capture", action="store_true")


def add_commands(commands) -> None:
    commands.add_parser("inventory-import", help="Seed missing public legacy source definitions")
    sources = commands.add_parser("sources")
    sources.add_argument("--limit", type=int, default=50)
    sources.add_argument("--offset", type=int, default=0)
    for command in ("source-status", "board-history", "board-diagnose"):
        item = commands.add_parser(command)
        item.add_argument("source_id")
    rollback = commands.add_parser("board-rollback")
    rollback.add_argument("source_id")
    rollback.add_argument("version")
    rollback.add_argument("--expected-active", required=True)
    rollback.add_argument("--approve", action="store_true", required=True)
    catalog = commands.add_parser("university-import")
    catalog.add_argument("csv", nargs="?", type=Path)
    catalog.add_argument("--encoding", choices=["utf-8-sig", "cp949"], default="utf-8-sig")
    for command in ("university-discover", "university-onboard", "source-onboard"):
        item = commands.add_parser(command)
        if command == "source-onboard":
            item.add_argument("source_id")
            item.add_argument("--homepage", help="Official homepage on a registered host")
        else:
            item.add_argument("school")
        item.add_argument("--discovery-pages", type=int, default=3)
        _input_options(item)
        if command.endswith("-onboard"):
            item.add_argument("--board-url", help="Validate only this discovered candidate")
            item.add_argument("--max-candidates", type=int, choices=range(1, 6), default=3)
            item.add_argument("--holdout-url")
            item.add_argument("--labels", type=Path)
            item.add_argument("--activate", action="store_true")
    schedule = commands.add_parser("schedule-collection")
    schedule.add_argument("source_id")
    schedule.add_argument("--interval", type=int, default=3600)
    schedule.add_argument("--priority", type=int, default=0)
    schedule.add_argument("--pages", type=int, default=2)
    schedule.add_argument("--details", type=int, default=3)
    schedule.add_argument("--due-at")
    schedule.add_argument("--disable", action="store_true")
    schedule.add_argument("--mode", choices=("live", "live_snapshot", "fixture"))
    schedule.add_argument(
        "--repair-policy",
        choices=("manual", "propose", "activate_validated"),
        help="Change the source's repair policy; a new schedule defaults to manual",
    )
    jobs = commands.add_parser("jobs")
    jobs.add_argument("--source-id")
    jobs.add_argument("--failures", action="store_true")
    jobs.add_argument("--limit", type=int, default=50)
    worker = commands.add_parser("worker")
    _input_options(worker)
    worker.add_argument(
        "--evaluate-skills",
        action="store_true",
        help="Process queued diagnostics and run up to two reviewed offline comparisons after this worker batch",
    )
    worker.add_argument("--max-jobs", type=int, default=1)
    worker.add_argument(
        "--seconds", type=int, default=0, help="Poll for due jobs during this many seconds"
    )
    monitor = commands.add_parser(
        "skill-monitor", help="Evaluate reviewed candidates for recorded public scan failures"
    )
    monitor.add_argument("--registry", type=Path)
    monitor.add_argument("--mode", choices=("live", "live_snapshot", "fixture"), default="live")
    monitor.add_argument("--max-scans", type=int, default=64)
    monitor.add_argument("--max-evaluations", type=int, default=2)
    monitor.add_argument(
        "--retry-incomplete",
        action="store_true",
        help="Retry an inconclusive probe in the same environment",
    )
    advisory = commands.add_parser(
        "skill-advisory", help="Apply a reviewed PyPA report to a pinned probe"
    )
    advisory.add_argument("name")
    advisory.add_argument("report", type=Path)
    advisory.add_argument("--previous", help="Current advisory revision for this package")
    advisory.add_argument("--registry", type=Path)
    for command in ("skill-discover", "skill-inspect", "skill-review"):
        item = commands.add_parser(command)
        item.add_argument("name")
        item.add_argument("--registry", type=Path)
        if command == "skill-discover":
            item.add_argument("--github", action="store_true")
            item.add_argument(
                "--evaluate",
                action="store_true",
                help="Compare available local candidates on fixed cases",
            )
        if command == "skill-review":
            item.add_argument(
                "--comparison", type=Path, help="Paired benchmark receipt for EVALUATED"
            )
            item.add_argument("--expected-revision", help="Catalog revision seen by the operator")
            for flag in ("--expected", "--target", "--reason", "--evidence"):
                item.add_argument(flag, required=True)


def input_mode(options) -> str:
    if options.live and options.from_live_capture:
        raise ValueError("A live network run cannot also be a replay")
    return "live" if options.live else ("live_snapshot" if options.from_live_capture else "fixture")


def _universities(store, options) -> dict:
    directory = UniversityDirectory(store)
    if options.command == "university-import":
        return directory.import_catalog(
            options.csv or config_path("universities.csv"), encoding=options.encoding
        )
    mode = input_mode(options)
    registered = options.command == "source-onboard"
    if registered:
        home = store.source(options.source_id)
        homepage = directory.registered_homepage(home, options.homepage)
    else:
        candidate = directory.lookup(options.school)
        home = directory.homepage(candidate)
        homepage = home.listing_url
    if (
        options.command.endswith("-onboard")
        and not options.board_url
        and (options.holdout_url or options.labels)
    ):
        raise ValueError("Operator-supplied holdout or labels require --board-url")
    fetcher = PublicHTTPS(board_hosts(home)) if options.live else Capture.open(options.bundle)
    discovery = discover_boards(home, homepage, fetcher, max_pages=options.discovery_pages)
    if options.command == "university-discover":
        return {"mode": mode, "university": candidate, **discovery}
    if not options.board_url or registered:
        return _onboard_candidates(directory, home, discovery, fetcher, options, mode, registered)
    if not discovery["candidates"]:
        return {"mode": mode, "discovery": discovery, "validated": False, "active": False}
    source = directory.discovered_source(home, discovery, options.board_url)
    holdout_url = (
        validate_destination(options.holdout_url, board_hosts(source))
        if options.holdout_url
        else None
    )
    labels = read_json(options.labels, 65536) if options.labels else None
    try:
        result = auto_develop(
            store, source, fetcher, holdout_url=holdout_url, expected=labels, mode=mode
        )
    except ChironError as exc:
        return {
            "mode": mode,
            "discovery": discovery,
            "source": asdict(source),
            "validated": False,
            "active": False,
            "failure_code": exc.code,
        }
    if options.activate and result["validated"]:
        version = next(attempt["version"] for attempt in result["attempts"] if attempt["passed"])
        store.activate_rule(source.id, version)
    return {
        **result,
        "discovery": discovery,
        "source": asdict(source),
        "mode": mode,
        "active": bool(options.activate and result["validated"]),
    }


def _onboard_candidates(directory, home, discovery, fetcher, options, mode, registered):
    candidates = discovery["candidates"]
    urls = [row["url"] for row in candidates[: options.max_candidates]]
    if options.board_url:
        urls = [options.board_url]
    probes = []
    policy_stop = next((row["code"] for row in discovery["failures"] if row["code"] in STOP), None)
    base = {
        "mode": mode,
        "discovery": discovery,
        "candidate_attempts": probes,
        "validated": False,
        "active": False,
    }
    if policy_stop or not candidates:
        discovery_error = next(
            (row["code"] for row in discovery["failures"]), "NO_BOARD_CANDIDATES"
        )
        return {
            **base,
            "failure_code": policy_stop or discovery_error,
            "unattempted_candidates": len(candidates),
        }
    labels = read_json(options.labels, 65536) if options.labels else None
    for url in urls:
        board = directory.discovered_source(home, discovery, url)
        probe = {"source_id": board.id, "url": board.listing_url, "validated": False}
        probes.append(probe)
        try:
            result = auto_develop(
                directory.store,
                board,
                fetcher,
                mode=mode,
                frozen=True,
                holdout_url=options.holdout_url,
                expected=labels,
            )
            passing = next((item for item in result["attempts"] if item["passed"]), None)
            if passing is None:
                probe["failure_code"] = next(
                    (item["code"] for item in result["attempts"] if item.get("code")),
                    "RULE_UNVALIDATED",
                )
                if probe["failure_code"] in STOP:
                    break
                continue
            directory.admit(home, board, passing, registered=registered, activate=options.activate)
        except ChironError as exc:
            probe["failure_code"] = exc.code
            if exc.code in STOP or exc.code in {"FROZEN", "VERSION_CONFLICT", "RULE_SCOPE_CHANGED"}:
                break
            continue
        probe.update(validated=True, version=passing["version"])
        return {
            **base,
            **result,
            "frozen": False,
            "active": options.activate,
            "source": asdict(board),
            "unattempted_candidates": len(candidates) - len(probes),
        }
    return {
        **base,
        "failure_code": probes[-1]["failure_code"],
        "unattempted_candidates": len(candidates) - len(probes),
    }


def _worker(jobs, options) -> dict:
    mode = input_mode(options)
    if not 1 <= options.max_jobs <= 1000 or not 0 <= options.seconds <= 86400:
        raise ValueError("Use an explicit worker bound of 1–1000 jobs and 0–86400 seconds")
    capture = None if options.live else Capture.open(options.bundle)
    until = time.monotonic() + options.seconds
    results = []
    while len(results) < options.max_jobs:
        job = jobs.run_one(fetcher_factory=(lambda source: capture) if capture else None, mode=mode)
        if job is not None:
            results.append(job)
        if options.seconds == 0:
            if job is None:
                break
        elif time.monotonic() >= until:
            break
        elif job is None:
            time.sleep(min(1, max(0, until - time.monotonic())))
    return {"mode": mode, "executed": len(results), "jobs": results}


def execute(store, options) -> dict:
    from .collection_jobs import CollectionJobs
    from .skill_registry import discover_skills, inspect_skill, review_skill

    command = options.command
    if command == "inventory-import":
        rows = read_json(config_path("legacy_sources.json"))["sources"]
        return store.register_missing([Source(**row) for row in rows])
    if command == "sources":
        return store.list_sources(limit=options.limit, offset=options.offset)
    if command == "source-status":
        return store.source_status(options.source_id)
    if command == "board-history":
        return store.rule_history(options.source_id)
    if command == "board-diagnose":
        state = store.source_status(options.source_id, limit=1)
        latest = next(iter(state["recent_scans"]), {})
        code = latest.get("failure_code")
        return {
            "source_id": options.source_id,
            "status": state["latest_status"],
            "failure_code": code,
            "stage_report": latest.get("stages"),
            "candidates": discover_skills(config_path("skill_registry.json"), code, db=store.db)
            if code
            else None,
        }
    frozen = os.environ.get("CHIRON_FREEZE") == "1"
    if command == "board-rollback":
        return store.rollback_rule(
            options.source_id,
            options.version,
            expected_active=options.expected_active,
            frozen=frozen,
        )
    if command.startswith("university-") or command == "source-onboard":
        if frozen and command in {"university-import", "university-onboard", "source-onboard"}:
            raise ChironError("FROZEN", "Catalog and rule changes are frozen")
        return _universities(store, options)
    if command.startswith("skill-"):
        path = options.registry or config_path("skill_registry.json")
        if command == "skill-advisory":
            from .skill_advisories import apply_report

            return apply_report(
                path, store.db, options.name, read_json(options.report), options.previous
            )
        if command == "skill-monitor":
            from .skill_monitor import monitor_skills

            return monitor_skills(
                path,
                store.db,
                mode=options.mode,
                max_scans=options.max_scans,
                max_evaluations=options.max_evaluations,
                retry_incomplete=options.retry_incomplete,
            )
        if command == "skill-discover":
            return discover_skills(
                path, options.name, github=options.github, evaluate=options.evaluate, db=store.db
            )
        if command == "skill-inspect":
            return inspect_skill(path, options.name, db=store.db)
        return review_skill(
            path,
            options.name,
            db=store.db,
            expected=options.expected,
            target=options.target,
            reason=options.reason,
            evidence=options.evidence,
            expected_revision=options.expected_revision,
            comparison=read_json(options.comparison, 8192) if options.comparison else None,
            frozen=frozen,
        )
    jobs = CollectionJobs(store, frozen=frozen)
    if command == "jobs":
        return jobs.status(options.source_id, failed_only=options.failures, limit=options.limit)
    if command == "schedule-collection":
        return jobs.schedule(
            options.source_id,
            interval_seconds=options.interval,
            priority=options.priority,
            max_pages=options.pages,
            max_details=options.details,
            due_at=options.due_at,
            enabled=not options.disable,
            mode=options.mode,
            repair_policy=options.repair_policy,
        )
    result = _worker(jobs, options)
    if options.evaluate_skills:
        from .skill_monitor import monitor_skills

        result["skill_monitor"] = monitor_skills(
            config_path("skill_registry.json"), store.db, mode=result["mode"]
        )
    return result
