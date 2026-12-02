"""Bounded detail collection, independent rule validation and repair."""

import time
from collections.abc import Callable, Iterable
from dataclasses import replace
from urllib.parse import urlsplit

from ..core import ChironError, Health, Record, Scan, Source, canonical_url, digest, json_text, now
from .factory import (
    FAILURE_STATUS,
    Fetcher,
    Rule,
    _read,
    _record,
    board_hosts,
    dropped_presentation,
    post_identity,
    same_listing_context,
)
from .formats import MAX_ROWS, _listing, _proposals, validate_config
from .network import Page, PublicHTTPS, validate_destination

TRANSIENT = {"DNS_ERROR", "CONNECTION_ERROR", "TIMEOUT", "SERVER_ERROR"}
STOP = {
    "BLOCKED",
    "CAPTCHA",
    "LOGIN_REQUIRED",
    "ROBOTS_DISALLOWED",
    "ROBOTS_UNVERIFIED",
    "RATE_LIMITED",
    "BUDGET",
    "BUDGET_EXHAUSTED",
    "DESTINATION_DENIED",
}


def _diagnostic(code: str, stage: str, url: str, cause: str | None = None) -> dict:
    """A public resource may carry signed query parameters; logs expose only its fingerprint."""
    info = {"stage": stage, "code": code, "resource": digest(url)[:24]}
    if cause:
        info["cause"] = cause
    return info


class _Session:
    def __init__(self, fetcher: Fetcher, retries: int, mode: str, hosts: frozenset[str]):
        self.fetcher, self.retries, self.mode, self.hosts = fetcher, retries, mode, hosts
        self.stopped = False
        self.requests = 0
        self.recovery = []

    def read(self, url: str, stage: str):
        url = validate_destination(url, self.hosts)
        method = (
            self.fetcher.get
            if stage != "attachment"
            else getattr(self.fetcher, "get_document", None)
        )
        if method is None:
            raise ChironError("ATTACHMENT_UNSUPPORTED", "No bounded binary fetcher is available")
        for attempt in range(self.retries + 1):
            if self.requests >= 40:
                self.stopped = True
                raise ChironError("BUDGET_EXHAUSTED", "Logical request limit reached")
            self.requests += 1
            try:
                body = method(url)
                validate_destination(body.url, self.hosts)
                return body
            except ChironError as exc:
                if exc.code in STOP:
                    self.stopped = True
                if exc.code not in TRANSIENT or attempt == self.retries:
                    raise
                self.recovery.append(_diagnostic(exc.code, stage, url) | {"attempt": attempt + 1})
                if self.mode == "live":
                    time.sleep(0.25 * 2**attempt)


def run_collection(
    source: Source,
    config: dict,
    fetcher: Fetcher,
    *,
    max_pages: int = 2,
    max_details: int = 3,
    mode: str = "live",
    retries: int = 2,
    max_attachments: int | None = None,
    select_details: Callable[[tuple[Record, ...], int], Iterable[Record]] | None = None,
) -> tuple[Scan, dict]:
    """Collect one source within explicit budgets. This function cannot mutate storage or register rules."""
    if not source.enabled:
        raise ChironError("SOURCE_DISABLED", "Source is disabled")
    config = validate_config(config)
    if max_attachments is None:
        max_attachments = config.get("attachment_limit", 0)
    for value, low, high in (
        (max_pages, 1, 5),
        (max_details, 0, 20),
        (retries, 0, 2),
        (max_attachments, 0, 2),
    ):
        if type(value) is not int or not low <= value <= high:
            raise ValueError("Collection limit outside supported range")
    if mode not in {"live", "live_snapshot", "fixture"}:
        raise ValueError("Unknown scan mode")

    hosts = board_hosts(source)
    job = _Session(fetcher, retries, mode, hosts)
    started = now()
    initial_requests = fetcher.remaining if isinstance(fetcher, PublicHTTPS) else 0
    records, observed, failures = {}, set(), []
    parsed_pages = []
    seen_posts = set()
    cursor = source.listing_url
    parsed = raw_items = duplicates = invalid = 0
    scope_complete = empty_proof = False
    total = None
    rule = Rule(**config["rule"]) if config["format"] == "html" else None
    while cursor and len(observed) < max_pages:
        key = canonical_url(cursor).partition("#")[0]
        if key in observed:
            failures.append(_diagnostic("PAGINATION_LOOP", "listing", cursor))
            break
        observed.add(key)
        try:
            page = job.read(cursor, "listing")
            # A redirect to a homepage or sign-in page cannot establish listing identity.
            if (urlsplit(page.url).netloc, urlsplit(page.url).path) != (
                urlsplit(cursor).netloc,
                urlsplit(cursor).path,
            ) and not (config.get("board_marker") and config["format"] == "html"):
                raise ChironError("LISTING_REDIRECT", "Redirected listing identity is unknown")
            batch = _listing(page, config, hosts)
        except ChironError as exc:
            failures.append(
                _diagnostic(
                    exc.code,
                    "listing",
                    cursor,
                    exc.diagnostic_cause or getattr(exc.__cause__, "code", None),
                )
            )
            break
        parsed += 1
        previous_records = len(records)
        raw_items += batch.raw_count
        duplicates += batch.duplicates
        invalid += batch.skipped
        for url, title in batch.rows.items():
            record = _record(source, rule, url, title)
            identity = post_identity(url, rule, source)
            if identity in seen_posts or record.key in records:
                duplicates += 1
            else:
                seen_posts.add(identity)
                records[record.key] = record
        parsed_pages.append(
            {
                "url_sha256": digest(canonical_url(page.url)),
                "novel_records": len(records) - previous_records,
            }
        )
        if batch.total is not None:
            if total is not None and total != batch.total:
                failures.append(_diagnostic("EVIDENCE_CONFLICT", "pagination", page.url))
            total = batch.total
        cursor = batch.next_url
        if parsed > 1 and batch.rows and len(records) == previous_records:
            # Different page URLs can serve the same pinned or stale entries. Do not
            # spend the remaining budget on that chain or certify a terminal page.
            code = "PAGINATION_LOOP" if cursor else "FOLLOWUP_NOVEL_ROWS_UNCONFIRMED"
            failures.append(_diagnostic(code, "pagination", page.url))
            break
        if cursor and dropped_presentation(page.url, cursor):
            failures.append(_diagnostic("PAGINATION_CONTEXT_CHANGED", "pagination", page.url))
        if batch.page_issue:
            failures.append(_diagnostic(batch.page_issue, "pagination", page.url))
        if not cursor:
            scope_complete = batch.terminal or (total is not None and len(records) == total)
            empty_proof = batch.empty_proof and not records and parsed == 1
            if total is not None and len(records) != total:
                scope_complete = False
                failures.append(_diagnostic("COVERAGE_INCOMPLETE", "pagination", page.url))
    if invalid:
        failures.append(_diagnostic("INVALID_LIST_ROWS", "listing", source.listing_url))
    if not records and parsed and not empty_proof and not failures:
        failures.append(_diagnostic("EMPTY_UNVERIFIED", "listing", source.listing_url))
    if failures:
        scope_complete = False
    scope_complete = scope_complete and not cursor

    detail_ok, attachment_seen, attachment_parsed = [], set(), 0
    attachment_discovered = set()
    detail_attempts = 0
    submitted_rows = tuple(records.values())
    if select_details is None:
        selected = submitted_rows[:max_details]
    else:
        selected = select_details(submitted_rows, max_details)
    selected_ids = set()
    for proposed in selected:
        if job.stopped or detail_attempts >= max_details:
            break
        key = proposed.key
        if key not in records or key in selected_ids:
            continue
        selected_ids.add(key)
        record = records[key]
        detail_attempts += 1
        try:
            from .extraction import extract_detail

            page = job.read(record.url, "detail")
            if page.media_type in {"text/html", "application/xhtml+xml"}:
                _read(page)
            detail = extract_detail(
                record,
                page.html,
                source=source,
                page_url=page.url,
                content_type=page.media_type,
                body_selector=config.get("body_selector"),
            )
            if not (detail.parsed and detail.identity_confirmed):
                reason = detail.warnings[0] if detail.warnings else "DETAIL_UNCONFIRMED"
                raise ChironError(
                    "DETAIL_PARSE_FAILED", "Detail body or notice identity is unconfirmed"
                ) from ChironError(reason, "Detail evidence unavailable")
            record = detail.record
            detail_ok.append(record.url)
            attachment_discovered.update(canonical_url(link.url) for link in detail.attachments)
            for link in detail.attachments:
                if job.stopped or len(attachment_seen) >= max_attachments:
                    break
                address = canonical_url(link.url)
                if address in attachment_seen:
                    continue
                attachment_seen.add(address)
                try:
                    from .attachments import parse_attachment
                    from .extraction import extract_attachment

                    document = job.read(link.url, "attachment")
                    text = parse_attachment(
                        document.data, filename=link.name, content_type=document.media_type
                    )
                    enriched = extract_attachment(record, text, url=document.url, source=source)
                    if not enriched.parsed:
                        raise ChironError(
                            "ATTACHMENT_FAILED", "Attachment did not yield verified text"
                        )
                    record = enriched.record
                    attachment_parsed += 1
                except (ChironError, ValueError) as exc:
                    failures.append(
                        _diagnostic(
                            getattr(exc, "code", "ATTACHMENT_FAILED"),
                            "attachment",
                            address,
                            getattr(exc, "diagnostic_cause", None),
                        )
                    )
            records[key] = record
        except ChironError as exc:
            if exc.code in STOP:
                job.stopped = True
            failures.append(
                _diagnostic(exc.code, "detail", record.url, getattr(exc.__cause__, "code", None))
            )

    code = failures[0]["code"] if failures else None
    if records:
        complete = (
            scope_complete
            and len(detail_ok) == len(records)
            and not failures
            and attachment_parsed == len(attachment_discovered)
        )
        status = Health.WORKING if complete else Health.PARTIAL
    elif empty_proof and scope_complete and not failures:
        status = Health.EMPTY_VERIFIED
    else:
        status = FAILURE_STATUS.get(
            code,
            Health.PARSER_FAILED
            if code in {"STRUCTURE_CHANGED", "INVALID_RESPONSE"}
            else Health.UNVERIFIED,
        )
    warnings = []
    if not scope_complete:
        warnings.append("The listing boundary was not independently established.")
    if len(detail_ok) < len(records):
        warnings.append("Some posted notices still need detail verification.")
    scan = Scan(
        source,
        status,
        now(),
        tuple(records.values()),
        started,
        f"{config['format']} source listing (feed document when applicable), up to {max_pages} pages",
        max_pages,
        parsed,
        raw_items if parsed else None,
        not scope_complete,
        code,
        listing_parsed=bool(parsed),
        details_checked=len(detail_ok),
        warnings=tuple(warnings),
        mode=mode,
    )
    report = {
        "pages_attempted": len(observed),
        "pages_parsed": parsed,
        "listing_pages": parsed_pages,
        "listing_complete": scope_complete,
        "items_seen": raw_items if parsed else None,
        "unique_records": len(records),
        "duplicate_rows": duplicates,
        "invalid_rows": invalid,
        "expected_total": total,
        "details_attempted": detail_attempts,
        "details_parsed": len(detail_ok),
        "detail_ok_urls": detail_ok,
        "details_unattempted": len(records) - detail_attempts,
        "attachments_discovered": len(attachment_discovered),
        "attachments_unattempted": len(attachment_discovered) - len(attachment_seen),
        "attachments_attempted": len(attachment_seen),
        "attachments_parsed": attachment_parsed,
        "failures": failures,
        "failure_code": code,
        "recovery_attempts": job.recovery,
        "requests": initial_requests - fetcher.remaining
        if isinstance(fetcher, PublicHTTPS)
        else job.requests,
        "request_count_kind": "transport" if isinstance(fetcher, PublicHTTPS) else "logical",
        "scope": scan.window,
        "mode": mode,
    }
    field_states = {}
    for name in ("deadline_at", "eligibility", "published_at"):
        counts = {}
        for record in records.values():
            evidence = record.evidence.get(name)
            status_value = str(evidence.status) if evidence else "UNVERIFIED"
            counts[status_value] = counts.get(status_value, 0) + 1
        field_states[name] = counts
    report["field_states"] = field_states
    report["end_reason"] = (
        code
        if code
        else ("scope_end" if scope_complete else ("page_limit" if cursor else "terminal_unproven"))
    )
    stages = {key: value for key, value in report.items() if key != "detail_ok_urls"}
    return replace(scan, stages=stages), report


def _checked_labels(source, training, holdout, expected):
    hosts = board_hosts(source)
    train_url = validate_destination(training.url, hosts)
    test_url = validate_destination(holdout.url, hosts)
    train_hash, test_hash = digest(training.html), digest(holdout.html)
    if len(expected) > MAX_ROWS or any(not isinstance(title, str) for title in expected.values()):
        raise ValueError("Invalid evaluation labels")
    labels = {
        validate_destination(url, hosts): " ".join(title.split()) for url, title in expected.items()
    }
    if (
        len(labels) < 2
        or train_hash == test_hash
        or canonical_url(train_url).partition("#")[0] == canonical_url(test_url).partition("#")[0]
    ):
        raise ChironError(
            "HOLDOUT_REQUIRED", "Independent pages and at least two holdout labels are required"
        )
    if not (
        same_listing_context(source.listing_url, train_url)
        and same_listing_context(train_url, test_url)
    ):
        raise ChironError(
            "HOLDOUT_REQUIRED", "Holdout and training pages must belong to the same declared board"
        )
    return train_url, test_url, train_hash, test_hash, labels


def _novel_rows(training, holdout, config, source):
    rule = Rule(**config["rule"]) if config["format"] == "html" else None
    seen = {post_identity(url, rule, source) for url in training}
    return len({post_identity(url, rule, source) for url in holdout} - seen)


def develop_rule(
    store,
    source: Source,
    training: Page,
    holdout: Page,
    expected: dict[str, str],
    *,
    mode: str,
    frozen: bool = False,
    previous: str | None = None,
    require_published_holdout: bool = False,
) -> dict:
    if mode not in {"live", "live_snapshot", "fixture"} or not source.enabled:
        raise ValueError("Invalid mode or disabled source")
    hosts = board_hosts(source)
    train_url, test_url, train_hash, test_hash, labels = _checked_labels(
        source, training, holdout, expected
    )
    attempts = []
    proposals = _proposals(training, hosts)
    previous_config = None
    try:
        active = store.rule(source.id)
        if previous and active["version"] != previous:
            raise ChironError(
                "VERSION_CONFLICT", "Active rule changed before replacement validation"
            )
        previous_config = validate_config(active["config"])
    except ChironError as exc:
        if exc.code != "NOT_FOUND":
            raise
    else:
        proposals.insert(0, previous_config)
    unique = {}
    for candidate in proposals:
        if previous is not None and previous_config:
            # A different permalink matcher cannot authorize a broader body or board scope.
            controls = ("body_selector", "attachment_limit")
            if candidate["format"] == previous_config["format"] == "html":
                controls += ("board_marker", "end_marker", "empty_marker")
            elif candidate["format"] == previous_config["format"] == "json":
                controls += ("next", "total")
            candidate = {
                k: previous_config[k] for k in controls if k in previous_config
            } | candidate
        config = validate_config(candidate)
        unique.setdefault(json_text(config), config)
    for config in list(unique.values())[:3]:
        trust_scope = source.collection_scope()
        seed = [
            source.id,
            trust_scope,
            mode,
            config,
            train_url,
            test_url,
            train_hash,
            test_hash,
            labels,
            previous,
        ]
        if require_published_holdout:
            seed.append("published-holdout-v1")
        version = digest(json_text(seed))[:20]
        if not frozen:
            store.start_rule(source, version, config, previous)
        report = {
            "mode": mode,
            "scope": trust_scope,
            "training_url": train_url,
            "holdout_url": test_url,
            "training_sha256": train_hash,
            "holdout_sha256": test_hash,
            "labels_sha256": digest(json_text(labels)),
            "expected": len(labels),
            "checked_at": now(),
            "passed": False,
            "precision_hits": 0,
            "returned": 0,
        }
        try:
            if (
                previous
                and previous_config
                and (
                    ("board_marker" in previous_config and config["format"] != "html")
                    or ("total" in previous_config and config["format"] != "json")
                )
            ):
                raise ChironError(
                    "REPAIR_SCOPE_UNCONFIRMED", "Source coverage guard requires operator review"
                )
            train = _listing(training, config, hosts)
            published = bool(
                train.next_url and canonical_url(train.next_url) == canonical_url(test_url)
            )
            report["published_holdout"] = published
            if (
                require_published_holdout or urlsplit(train_url).path != urlsplit(test_url).path
            ) and not published:
                raise ChironError(
                    "HOLDOUT_REQUIRED", "The listing did not publish that next document"
                )
            result = _listing(holdout, config, hosts)
            if (
                previous
                and previous_config
                and "total" in previous_config
                and (train.total is None or result.total is None or train.total != result.total)
            ):
                raise ChironError(
                    "REPAIR_SCOPE_UNCONFIRMED",
                    "The original total cannot be corroborated on both pages",
                )
            hits = sum(result.rows.get(url) == title for url, title in labels.items())
            novel = _novel_rows(train.rows, labels, config, source)
            report.update(
                returned=len(result.rows),
                precision_hits=hits,
                novel_holdout_rows=novel,
                passed=novel >= (2 if require_published_holdout else 1)
                and result.rows == labels
                and not result.skipped
                and not train.skipped
                and not result.page_issue
                and not train.page_issue,
            )
            if not report["passed"]:
                report["code"] = "HOLDOUT_MISMATCH"
        except ChironError as exc:
            report["code"] = exc.code
        if not frozen:
            store.save_rule(source, version, config, report, previous)
        attempts.append({"version": version, "rule": config, **report})
        if report["passed"]:
            break
    return {
        "source_id": source.id,
        "attempts": attempts,
        "validated": any(row["passed"] for row in attempts),
        "frozen": frozen,
    }


def repair_rule(
    store,
    source: Source,
    training: Page,
    holdout: Page,
    expected: dict[str, str],
    *,
    mode: str,
    frozen: bool = False,
    require_published_holdout: bool = False,
) -> dict:
    if mode not in {"live", "live_snapshot", "fixture"} or not source.enabled:
        raise ValueError("Invalid mode or disabled source")
    *_, labels = _checked_labels(source, training, holdout, expected)
    active = store.rule(source.id)
    if (
        not frozen
        and mode == "fixture"
        and active["report"].get("mode") in {"live", "live_snapshot"}
    ):
        raise ChironError("RULE_VALIDATION_MODE", "A fixture cannot degrade a live rule")
    try:
        config = validate_config(active["config"])
        training_result = _listing(training, config, board_hosts(source))
        if not training_result.rows and not training_result.empty_proof:
            raise ChironError("STRUCTURE_CHANGED", "Active rule matched no confirmed entries")
        if (
            require_published_holdout or urlsplit(training.url).path != urlsplit(holdout.url).path
        ) and (
            not training_result.next_url
            or canonical_url(training_result.next_url) != canonical_url(holdout.url)
        ):
            # Another representation of this same source may publish the validated next page.
            raise ChironError(
                "STRUCTURE_CHANGED" if require_published_holdout else "HOLDOUT_REQUIRED",
                "The active rule could not navigate to the subsequent document",
            )
        holdout_result = _listing(holdout, config, board_hosts(source))
        if (
            holdout_result.rows != labels
            or holdout_result.skipped
            or holdout_result.page_issue
            or _novel_rows(training_result.rows, labels, config, source)
            < (2 if require_published_holdout else 1)
        ):
            raise ChironError(
                "STRUCTURE_CHANGED", "Active rule disagrees with independent holdout entries"
            )
    except ChironError as exc:
        code = exc.code
    else:
        code = "RULE_WORKING"
    if code not in {"PARSER_BROKEN", "STRUCTURE_CHANGED", "INVALID_RESPONSE"}:
        return {
            "source_id": source.id,
            "diagnosis": code,
            "validated": False,
            "attempts": [],
            "frozen": frozen,
        }
    if not frozen:
        store.mark_rule(source.id, active["version"], "DEGRADED")
        store.apply(
            [
                Scan(
                    source,
                    Health.PARSER_FAILED,
                    now(),
                    window="rule repair observation",
                    page_limit=1,
                    pages_scanned=0,
                    truncated=True,
                    failure_code=code,
                    mode=mode,
                )
            ]
        )
    result = develop_rule(
        store,
        source,
        training,
        holdout,
        expected,
        mode=mode,
        frozen=frozen,
        previous=active["version"],
        require_published_holdout=require_published_holdout,
    )
    return {"diagnosis": code, "previous": active["version"], **result}
