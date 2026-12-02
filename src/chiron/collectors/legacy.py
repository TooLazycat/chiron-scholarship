import re
from collections import Counter, defaultdict
from contextlib import suppress
from dataclasses import replace
from datetime import date, datetime, time

from ..core import (
    KST,
    ChironError,
    Evidence,
    EvidenceStatus,
    Health,
    Record,
    Scan,
    Source,
    iso,
    now,
)
from .extraction import extract_detail, single_calendar_observation

NAMESPACES = {"inha", "radar"}
FIRST_PARTY_RADAR = {
    "nia",
    "job-alio",
    "alio",
    "work24",
    "k-startup",
    "data-go-kr",
    "incheon-youth",
    "seoul-youth",
    "ai-hub",
    "gojobs",
    "cleaneye-job",
    "job-apply",
    "youth-work-experience",
}
CATEGORY = {
    "competitions": "competition",
    "jobs": "job",
    "career": "job",
    "internships": "internship",
    "scholarships": "scholarship",
    "external": "activity",
    "activities": "activity",
    "supporters": "supporter",
    "education-training": "education",
}
INHA_FAILURE = {
    "PARSER_ERROR": (Health.PARSER_FAILED, "PARSER_BROKEN"),
    "TIMEOUT": (Health.UNVERIFIED, "TIMEOUT"),
    "HTTP_ERROR": (Health.UNVERIFIED, "HTTP_ERROR"),
    "BLOCKED": (Health.BLOCKED, "BLOCKED"),
}
KOREAN_CLOCK = re.compile(
    r"(?:(오전|오후)\s*)?(?<!\d)(\d{1,2})\s*(?:시(?:\s*(\d{1,2})\s*분)?|:(\d{2})(?::(\d{2}))?)"
)


def _clock(text: str) -> tuple[int, int, int] | None:
    clocks = set()
    for meridiem, raw_h, raw_m, colon_m, raw_s in KOREAN_CLOCK.findall(text):
        hour, minute, second = int(raw_h), int(raw_m or colon_m or 0), int(raw_s or 0)
        if meridiem:
            if hour < 1 or hour > 12:
                continue
            hour = hour % 12 + (12 if meridiem == "오후" else 0)
        if not meridiem and not colon_m and len(raw_h) == 1 and 1 <= hour <= 9:
            continue
        if minute < 60 and second < 60 and (hour < 24 or (hour, minute, second) == (24, 0, 0)):
            clocks.add((hour, minute, second))
    return next(iter(clocks)) if len(clocks) == 1 else None


def _inha_date(value: str | None, role: str, entries: list, official: bool) -> tuple:
    if not value:
        return None, None, None, False
    related = [
        entry for entry in entries if entry.get("date_role") == role and entry.get("value") == value
    ]
    body = [
        entry["raw_date_text"]
        for entry in related
        if entry.get("source") == "detail_body"
        and entry.get("raw_date_text")
        and entry.get("year_source") in {"explicit", "same_range"}
    ]
    dates = [single_calendar_observation(span) for span in body]
    upstream_day = iso(value, "date")
    corroborated = bool(dates) and all(
        pair
        and (
            pair[0].isoformat() == upstream_day
            or (pair[1].precision == "datetime" and pair[1].value == iso(value, "datetime"))
        )
        for pair in dates
    )
    if role == "deadline_at" and corroborated:
        moments = {pair[1] for pair in dates}
        if len(moments) == 1 and all(_clock(span) is not None for span in body):
            moment = next(iter(moments))
            if moment.precision == "datetime":
                return moment.value, "datetime", body[0], official
    precise = any(entry.get("precision") == "datetime" for entry in related)
    if not precise:
        # Upstream uses a midnight timestamp for date-only values.
        with suppress(ValueError):
            precise = (
                "T" in value and datetime.fromisoformat(value).time().isoformat() != "00:00:00"
            )
    precision = "datetime" if precise else "date"
    verified = official and (
        corroborated
        or (role == "published_at" and any(e.get("source") == "structured_field" for e in related))
    )
    return iso(value, precision), precision, body[0] if body else f"upstream {role}", verified


def inventory(provider: str, data: dict) -> dict[str, Source]:
    if provider not in NAMESPACES or not isinstance(data.get("sources"), list):
        raise ValueError("Unrecognized legacy registry")
    sources = {}
    for entry in data["sources"]:
        if provider == "inha":
            key = entry["id"]
            home = entry.get("list_url") or entry["official_url"]
            name, kind, official = entry["name"], "university", True
        else:
            key = entry["source_id"]
            home = entry["listing_url"]
            name, kind, official = entry["canonical_name"], "external", key in FIRST_PARTY_RADAR
        sources[key] = Source(
            f"{provider}:{key}",
            name,
            kind,
            home,
            f"legacy-{provider}",
            "inha" if provider == "inha" else None,
            official,
            entry.get("enabled", True),
        )
    return sources


def _add_date(
    fields: dict,
    key: str,
    value: str | None,
    url: str,
    locator: str | None,
    method: str,
    precision: str | None,
    verified: bool = False,
) -> None:
    if value and precision:
        fields[key] = Evidence(
            value,
            url,
            (locator or key)[:160],
            method,
            EvidenceStatus.VERIFIED if verified else EvidenceStatus.PARTIAL,
            precision,
        )


def _date_bounds(observation):
    if observation.precision == "datetime":
        moment = datetime.fromisoformat(observation.value)
        return moment, moment
    day = date.fromisoformat(observation.value)
    return datetime.combine(day, time.min, KST), datetime.combine(day, time.max, KST)


def _upstream_selected_range_start(entries, previous, start, end):
    # Recover a role error only when the feed itself identifies the same source span
    # for both endpoints and explicitly leaves the second endpoint unresolved.
    if not start or start.quote != end.quote or previous.precision != "date":
        return False
    if start.precision != "date" or start.value != previous.value:
        return False
    matches = [e for e in entries if e.get("date_role") == "deadline_at"]
    if len(matches) != 2 or not all(e.get("source") == "detail_body" for e in matches):
        return False
    raw = matches[0].get("raw_date_text")
    if not raw or raw != matches[1].get("raw_date_text"):
        return False
    if raw not in {end.quote, end.quote.partition("※")[0].rstrip()}:
        return False
    return any(
        e.get("year_source") == "explicit"
        and e.get("precision") == "date"
        and iso(e.get("value"), "date") == start.value
        for e in matches
    ) and any(e.get("year_source") == "same_range" and e.get("value") is None for e in matches)


def _with_inha_excerpt(record, body, source, entries):
    # Parse before reconciling. A structured field must not suppress the second observation.
    dates = ("starts_at", "deadline_at")
    context = {k: v for k, v in record.evidence.items() if k not in dates}
    result = extract_detail(
        replace(record, evidence=context),
        record.title + "\n" + body,
        source=source,
        content_type="text/plain",
    )
    fields = dict(record.evidence)
    conflict = False
    has_window_excerpt = False
    for key in (*dates, "eligibility", "support_amount"):
        hint = result.record.evidence.get(key)
        if (
            not hint
            or hint.status != EvidenceStatus.PARTIAL
            or not hint.method.startswith("numbered-text-excerpt")
        ):
            continue
        hint = replace(hint, method="legacy-inha-" + hint.method)
        if key in dates:
            has_window_excerpt = True
        previous = fields.get(key)
        if previous is None:
            fields[key] = hint
        elif key in dates:
            old_low, old_high = _date_bounds(previous)
            new_low, new_high = _date_bounds(hint)
            if old_high < new_low or new_high < old_low:
                if key == "deadline_at" and _upstream_selected_range_start(
                    entries, previous, result.record.evidence.get("starts_at"), hint
                ):
                    fields["upstream_range_start_as_deadline"] = replace(
                        previous, status=EvidenceStatus.CONFLICT
                    )
                    fields[key] = hint
                    continue
                # The original value and locator remain visible alongside the conflicting excerpt.
                fields[key + "_alternative_2"] = hint
                conflict = True
    if has_window_excerpt and all(k in fields for k in dates):
        conflict |= _date_bounds(fields["starts_at"])[0] > _date_bounds(fields["deadline_at"])[1]
    if conflict:
        # Endpoints describe one application window. Neither endpoint should assert that it is open.
        for key in dates:
            if key in fields:
                fields[key] = replace(fields[key], status=EvidenceStatus.CONFLICT)
    return replace(record, evidence=fields)


def _matching_detail(provider, raw, detail, source):
    if (
        not detail
        or detail.get("detail_failure")
        or not isinstance(detail.get("url"), str)
        or detail["url"] != raw.get("url")
    ):
        return False
    title = raw.get("title")
    heading = detail.get("title")
    if not isinstance(title, str) or not isinstance(heading, str) or not heading.strip():
        return False
    if provider == "inha":
        # The university listing appends its new-post badge to some complete headings.
        return source.owns(detail["url"]) and (title == heading or title == heading + " 새글")
    return title == heading


def _record(provider: str, raw: dict, detail: dict, source: Source, body=None) -> Record:
    own = source.owns(raw["url"])
    full = raw | detail
    fields = {}
    url = full["url"]
    if detail and (own or provider == "radar"):
        fields["title"] = Evidence(
            full["title"],
            url,
            "detail title",
            source.adapter,
            EvidenceStatus.VERIFIED if own else EvidenceStatus.PARTIAL,
        )
    if provider == "inha":
        for key, role in (
            ("published_at", "published_at"),
            ("starts_at", "application_start_at"),
            ("deadline_at", "deadline_at"),
        ):
            value, precision, locator, verified = _inha_date(
                full.get(role) or raw.get(role),
                role,
                full.get("date_evidence", []),
                own and bool(detail),
            )
            _add_date(fields, key, value, url, locator, source.adapter, precision, verified)
        categories = [full["category"]]
        external_id = full["id"]
    else:
        for key, upstream in (("published_at", "posted_at"), ("deadline_at", "deadline_at")):
            value = full.get(upstream)
            precision = "datetime" if value and "T" in value else "date"
            _add_date(
                fields,
                key,
                iso(value, precision),
                url,
                f"upstream {upstream}",
                source.adapter,
                precision,
            )
        for key, upstream in (
            ("organizer", "organizer"),
            ("eligibility", "eligibility_text"),
            ("opportunity_status", "status"),
            ("location", "location"),
        ):
            value = full.get(upstream)
            if value and value != "unknown":
                fields[key] = Evidence(value[:480], url, f"upstream {upstream}", source.adapter)
        if full.get("official_url") and full["official_url"] != url:
            fields["publisher_link_hint"] = Evidence(
                full["official_url"],
                url,
                "upstream link (independent verification pending)",
                source.adapter,
            )
        categories = full["categories"]
        external_id = full["opportunity_id"]
    record = Record(
        external_id,
        url,
        full["title"],
        tuple(dict.fromkeys(CATEGORY.get(value.lower(), value.lower()) for value in categories)),
        url if own else None,
        fields,
    )
    if provider == "inha" and detail and own and isinstance(body, str) and 0 < len(body) <= 24_000:
        return _with_inha_excerpt(record, body, source, full.get("date_evidence", []))
    if (
        provider == "radar"
        and detail
        and "eligibility" not in fields
        and isinstance(body, str)
        and 0 < len(body) <= 32_000
    ):
        result = extract_detail(
            record,
            full["title"] + "\n" + body,
            source=source,
            content_type="text/plain",
        )
        if result.identity_confirmed and (hint := result.record.evidence.get("eligibility")):
            # An upstream transcript can reveal missing labels, but cannot confirm the publisher.
            return replace(
                record,
                evidence=fields
                | {
                    "eligibility": replace(
                        hint, status=EvidenceStatus.PARTIAL, method="legacy-radar-body"
                    ),
                },
            )
    return record


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _scope(recent: dict, window: str | None) -> str:
    limits = recent.get("result_limit") or recent.get("global_limit")
    return window or f"legacy configured listing pages; response limit={limits or 'upstream'}"


def _radar_scan(source, key, recent, status, records, rejected, observed, mode, window, details):
    try:
        health = Health(status.get("status"))
    except (ValueError, TypeError):
        health = Health.UNVERIFIED
    parsed = status.get("listing_parse_status") == "SUCCESS" and (
        status.get("listing_fetch_status") == "SUCCESS"
    )
    failure = status.get("failure_code") or (status.get("failure") or {}).get("failure_code")
    truncated = bool(
        status.get("result_truncated")
        or key in (recent.get("partial_sources") or [])
        or key in (recent.get("output_limited_sources") or [])
        or (not records and (recent.get("truncated") or recent.get("result_truncated")))
    )
    pages = _count(status.get("pages_scanned"))
    seen = _count(status.get("items_detected"))
    if health == Health.EMPTY_VERIFIED and not (
        parsed and pages and seen == 0 and not records and not failure and not truncated
    ):
        health = Health.UNVERIFIED
    if health == Health.WORKING and (not parsed or not records or failure or truncated):
        health = Health.PARTIAL if records else Health.UNVERIFIED
    if rejected:
        health = Health.PARTIAL if records else Health.UNVERIFIED
    return Scan(
        source,
        health,
        observed,
        tuple(records),
        recent.get("query_started_at"),
        _scope(recent, window),
        _count(status.get("per_source_page_limit")),
        pages,
        seen,
        truncated,
        failure or ("INVALID_RECORD" if rejected else None),
        status.get("status"),
        parsed,
        details,
        tuple(str(warning)[:160] for warning in status.get("warnings", [])[:6])
        + ((f"Rejected records: {rejected}",) if rejected else ()),
        mode,
    )


def _inha_scan(source, recent, failure, records, rejected, observed, mode, window, details):
    raw_status = failure.get("status")
    health, code = (
        INHA_FAILURE.get(raw_status, (Health.DEGRADED, raw_status))
        if raw_status
        else ((Health.PARTIAL, None) if records else (Health.UNVERIFIED, None))
    )
    return Scan(
        source=source,
        status=health,
        observed_at=observed,
        records=tuple(records),
        window=_scope(recent, window),
        truncated=True,
        failure_code=code or ("INVALID_RECORD" if rejected else None),
        upstream_status=raw_status,
        listing_parsed=bool(records and not raw_status),
        details_checked=details,
        mode=mode,
        warnings=("Upstream response lacks per-source page counts and complete absence proof.",)
        + ((f"Rejected records: {rejected}",) if rejected else ()),
    )


def normalize_snapshot(
    provider: str, snapshot: dict, *, mode: str
) -> tuple[list[Source], list[Scan]]:
    sources = inventory(provider, snapshot["registry"])
    recent = snapshot["recent"]
    observed = snapshot.get("observed_at") or recent.get("fetched_at") or now()
    window = snapshot.get("window")
    data_key, source_key, id_key, details_key = (
        ("notices", "source", "id", "notice")
        if provider == "inha"
        else ("opportunities", "source_id", "opportunity_id", "opportunity")
    )
    if not isinstance(recent.get(data_key), list):
        raise ValueError("Legacy response contained no listing array")
    states = {status.get("source_id"): status for status in recent.get("source_results", [])}
    failures = {failure.get(source_key): failure for failure in recent.get("source_failures", [])}
    details = {}
    for result in snapshot.get("details", []):
        detail = result.get(details_key, {})
        if detail.get(id_key):
            body = None
            if not result.get("detail_truncated") and not detail.get("content_truncated"):
                body = detail.get("content") if provider == "inha" else result.get("detail_text")
            ref = (detail.get(source_key), detail[id_key])
            details[ref] = ({}, None) if ref in details else (detail, body)
    grouped = defaultdict(list)
    rejected: Counter = Counter()
    checked_details: Counter = Counter()
    unconfirmed_details: Counter = Counter()
    declared = recent.get("requested_sources", recent.get("checked_sources", []))
    if not isinstance(declared, list) or any(key not in sources for key in declared):
        raise ChironError("LEGACY_SCOPE", "Legacy response has an unknown or missing source scope")
    for raw in recent[data_key]:
        key = raw.get(source_key)
        if key not in sources or key not in declared:
            raise ChironError("LEGACY_SCOPE", "Legacy record is outside the requested source set")
        ref = (key, raw.get(id_key))
        detail, body = details.get(ref, ({}, None))
        try:
            mismatch = ref in details and not _matching_detail(provider, raw, detail, sources[key])
            if mismatch:
                unconfirmed_details[key] += 1
                detail, body = {}, None
            record = _record(provider, raw, detail, sources[key], body)
            if mismatch:
                title = Evidence(
                    record.title, record.url, "listing title", "legacy-unconfirmed-detail"
                )
                record = replace(record, evidence=record.evidence | {"title": title})
            grouped[key].append(record)
            checked_details[key] += bool(detail)
        except (KeyError, TypeError, ValueError):
            rejected[key] += 1
            if detail:
                try:
                    grouped[key].append(_record(provider, raw, {}, sources[key]))
                except (KeyError, TypeError, ValueError):
                    continue
    scans = []
    for key in dict.fromkeys(declared):
        args = (grouped[key], rejected[key], observed, mode, window, checked_details[key])
        if provider == "inha":
            scan = _inha_scan(sources[key], recent, failures.get(key, {}), *args)
        else:
            state = states.get(key, {})
            if key in failures and not (state.get("failure") or state.get("failure_code")):
                state = {**state, "failure": failures[key]}
            scan = _radar_scan(sources[key], key, recent, state, *args)
        if unconfirmed_details[key]:
            scan = replace(
                scan,
                status=Health.PARTIAL if scan.status == Health.WORKING else scan.status,
                failure_code=scan.failure_code or "DETAIL_UNCONFIRMED",
                warnings=(
                    *scan.warnings,
                    f"Unconfirmed listing/detail pairs: {unconfirmed_details[key]}",
                ),
            )
        scans.append(scan)
    return list(sources.values()), scans
