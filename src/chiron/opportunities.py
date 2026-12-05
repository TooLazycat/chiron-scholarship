import json
import logging
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, replace
from itertools import groupby
from pathlib import Path

from .completeness import attests_reviewed_rule, requirement_completeness
from .core import (
    ChironError,
    Evidence,
    EvidenceStatus,
    Record,
    Scan,
    Source,
    canonical_url,
    digest,
    hangul_spacing_key,
    identifier,
    json_text,
    now,
)
from .directory import PUBLIC_REFRESH_BOARD
from .document_certificate import MARKER, NODE_PREFIX
from .hybrid_extraction import (
    check_decision_sources,
    extraction_task,
    review_for_storage,
)
from .infrastructure import Database
from .notice_semantics import application_tracks, review_application_dates, structured_evidence
from .proposal_scope import REVISION_WITNESS, WITNESS, WITNESS_FOR_METHOD
from .section_requirements import METHOD as SECTION_METHOD

LOG = logging.getLogger("chiron.opportunities")
EVIDENCE_RANK = {
    EvidenceStatus.VERIFIED: 3,
    EvidenceStatus.CONFLICT: 2,
    EvidenceStatus.PARTIAL: 1,
    EvidenceStatus.UNVERIFIED: 0,
}


class OpportunityStore:
    def __init__(self, data_dir: Path, *, read_only: bool = False):
        self.db = Database(data_dir, "public", read_only=read_only)

    @staticmethod
    def _source_scope(source: Source) -> tuple:
        return (
            source.listing_url,
            source.official,
            frozenset(source.approved_hosts),
            source.kind,
            source.institution_id,
            source.adapter,
            tuple(source.navigation_query_keys),
        )

    @staticmethod
    def _register(connection, source: Source, *, fixture: bool = False) -> None:
        config = json_text(asdict(source))
        old = connection.execute("SELECT config FROM sources WHERE id=?", (source.id,)).fetchone()
        if old and old[0] == config:
            return
        if old:
            before = Source(**json.loads(old[0]))
            if (
                fixture
                and before != source
                and connection.execute(
                    "SELECT 1 FROM scans WHERE source_id=? AND json_extract(report,'$.mode') IN ('live','live_snapshot') "
                    "UNION ALL SELECT 1 FROM rules WHERE source_id=? AND json_extract(report,'$.mode') IN ('live','live_snapshot') LIMIT 1",
                    (source.id, source.id),
                ).fetchone()
            ):
                raise ChironError(
                    "RULE_VALIDATION_MODE", "A fixture cannot change real source settings"
                )
            if OpportunityStore._source_scope(before) != OpportunityStore._source_scope(source):
                active = connection.execute(
                    "SELECT version FROM active_rules WHERE source_id=?", (source.id,)
                ).fetchone()
                if active:
                    OpportunityStore._rule_event(
                        connection,
                        source.id,
                        active[0],
                        "DEGRADED",
                        {"reason": "SOURCE_SCOPE_CHANGED"},
                    )
        connection.execute(
            "INSERT INTO sources VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET config=excluded.config",
            (source.id, config),
        )

    def register(self, sources: list[Source]) -> None:
        with self.db.transaction(write=True) as connection:
            for source in sources:
                self._register(connection, source)

    def register_missing(self, sources: list[Source]) -> dict:
        with self.db.transaction(write=True) as connection:
            return self.register_missing_in_transaction(connection, sources)

    @staticmethod
    def register_missing_in_transaction(connection, sources: list[Source]) -> dict:
        count = connection.executemany(
            "INSERT OR IGNORE INTO sources VALUES(?,?)",
            [(source.id, json_text(asdict(source))) for source in sources],
        ).rowcount
        return {
            "registry_rows": len(sources),
            "inserted": count,
            "already_present": len(sources) - count,
        }

    def source(self, source_id: str) -> Source:
        with self.db.transaction() as connection:
            row = connection.execute(
                "SELECT config FROM sources WHERE id=?", (source_id,)
            ).fetchone()
        if row is None:
            raise ChironError("NOT_FOUND", "Source not registered")
        return Source(**json.loads(row["config"]))

    def apply(self, scans: list[Scan]) -> list[dict]:
        with self.db.transaction(write=True) as connection:
            results = self.apply_in_transaction(connection, scans)
        for result in results:
            LOG.info(
                "scan=%s source=%s status=%s",
                result["run_id"],
                result["source_id"],
                result["status"],
            )
        return results

    def apply_in_transaction(self, connection, scans: list[Scan]) -> list[dict]:
        """Store scans using the caller's public write transaction."""
        results = []
        for scan in scans:
            self._register(connection, scan.source, fixture=scan.mode == "fixture")
            coverage = scan.coverage()
            run_id = digest(
                json_text([scan.source.id, coverage, [record.storage() for record in scan.records]])
            )[:32]
            inserted = connection.execute(
                "INSERT OR IGNORE INTO scans VALUES (?, ?, ?, ?)",
                (run_id, scan.source.id, scan.observed_at, json_text(coverage)),
            ).rowcount
            if inserted:
                for record in scan.records:
                    self._upsert(connection, scan, record)
            results.append({"run_id": run_id, "source_id": scan.source.id, **coverage})
        return results

    @staticmethod
    def _stored_view(connection, ref, row):
        """Quarantine fields that pre-rc4 merges could inherit from a fixture."""
        stored = json.loads(row["fields"])
        if stored["mode"] == "fixture" or stored.get("origin_isolated") is True:
            return stored
        fixture_history = connection.execute(
            "SELECT 1 FROM observation_versions WHERE opportunity_id=? AND source_id=? "
            "AND external_id=? AND version<=? AND json_extract(fields,'$.mode')='fixture' LIMIT 1",
            (*ref, row["version"]),
        ).fetchone()
        if fixture_history:
            # rc3 could carry the entire fixture evidence/requirements/questions into a
            # real observation. Only identity and the listing's own title are recoverable.
            record = Record.load(stored["record"])
            title = Evidence(
                record.title, record.url, "listing title", "stored listing", EvidenceStatus.PARTIAL
            )
            stored["record"] = replace(
                record,
                evidence={"title": title},
                questions=(),
                requirements=(),
                requirements_complete=False,
            ).storage()
            stored["field_times"] = {"title": row["observed_at"]}
            stored["legacy_fixture_conflict"] = True
        return stored

    @staticmethod
    def _upsert(connection, scan: Scan, record: Record) -> None:
        source = scan.source
        if record.official_url and not source.owns(record.official_url):
            raise ValueError("Official URL must belong to an approved publishing source")
        if any(
            item.status == EvidenceStatus.VERIFIED and not source.owns(item.url)
            for item in record.evidence.values()
        ) or any(
            question.basis == "official" and not source.owns(question.url)
            for question in record.questions
        ):
            raise ValueError("Verified evidence must belong to an approved publishing source")
        key = record.key
        connection.execute(
            "INSERT OR IGNORE INTO opportunities VALUES (?, ?)",
            (key, canonical_url(record.official_url or record.url)),
        )
        ref = (key, source.id, record.external_id)
        previous = connection.execute(
            "SELECT version, observed_at, fields FROM observations "
            "WHERE opportunity_id=? AND source_id=? AND external_id=?",
            ref,
        ).fetchone()
        old = OpportunityStore._stored_view(connection, ref, previous) if previous else None
        if old and old["mode"] == "fixture" and scan.mode != "fixture":
            old = None  # Start a fresh real revision, preserving the synthetic version in history.
        if old and (
            previous["observed_at"] > scan.observed_at
            or (old["mode"] != "fixture" and scan.mode == "fixture")
        ):
            return
        current = dict(record.evidence)
        current.setdefault(
            "title",
            Evidence(
                record.title, record.url, "listing title", source.adapter, EvidenceStatus.PARTIAL
            ),
        )
        field_times = {field: scan.observed_at for field in current}
        if old and current["title"].method == "legacy-unconfirmed-detail":
            # rc1 could mark the heading of a different article as verified at this URL.
            # Keep its historical version, but do not inherit its fields on a conflicting replay.
            old_title = old["record"].get("evidence", {}).get("title", {})
            if (
                source.adapter in {"legacy-inha", "legacy-radar"}
                and old_title.get("method") == source.adapter
                and old_title.get("locator") == "detail title"
                and old_title.get("value") != record.title
                and not (
                    source.adapter == "legacy-inha"
                    and record.title.removesuffix(" 새글") == old_title.get("value")
                )
            ):
                old = None
        if old:
            prior = Record.load(old["record"])
            official_dates = {
                name
                for name in ("deadline_at", "deadline_mode", "application_schedule")
                if (claim := current.get(name))
                and claim.status == EvidenceStatus.VERIFIED
                and source.owns(claim.url)
            }
            mandatory_changed = any(
                current[name] != prior.evidence.get(name)
                for name in (
                    "eligibility",
                    "required_conditions",
                    "excluded_conditions",
                    "exception_conditions",
                )
                if name in current
            )
            old_attestation = prior.evidence.get("requirements_attestation")
            detail = current.get("title")
            refreshed_document = (
                detail.method == "listing-detail-title-match"
                and detail.status == EvidenceStatus.VERIFIED
                and source.owns(detail.url)
                and detail.content_sha256
            )
            reviewed_scope_changed = bool(
                (old_attestation or MARKER in prior.evidence)
                and (
                    mandatory_changed
                    or detail.method == "listing-detail-title-match"
                    and detail.status == EvidenceStatus.VERIFIED
                    or any(
                        name.startswith(
                            ("attachment_", "application_scope_", "eligibility_excerpt_")
                        )
                        or name in {"overlap_policy", "detail_table_review"}
                        for name in current
                    )
                )
            )
            for field, evidence in prior.evidence.items():
                incoming = current.get(field)
                # A new official detail replaces the whole node set. Older snapshots
                # remain in history; a stronger status on the old row is not transferable.
                if refreshed_document and (
                    evidence.method == SECTION_METHOD
                    or field == "required_rule"
                    and incoming is not None
                    and incoming.method == SECTION_METHOD
                    and evidence.url == detail.url
                    or field in {MARKER, WITNESS, REVISION_WITNESS}
                    or field.startswith(NODE_PREFIX)
                    or MARKER in current
                    and field.startswith("eligibility_excerpt_")
                    and evidence.method == "public-clause-capture"
                    and evidence.url == detail.url
                ):
                    continue
                if field == "requirements_attestation" and not incoming and reviewed_scope_changed:
                    continue
                if (
                    mandatory_changed
                    and field in {"required_rule", "eligibility_logic"}
                    and not incoming
                ):
                    continue
                if not incoming and (
                    (
                        field in {"deadline_at", "starts_at"}
                        and official_dates & {"deadline_mode", "application_schedule"}
                    )
                    or (
                        field in {"deadline_mode", "application_schedule"}
                        and "deadline_at" in official_dates
                    )
                    or (
                        field.startswith("deadline_at_alternative_")
                        and "deadline_at" in official_dates
                    )
                ):
                    continue
                if (
                    incoming
                    and incoming.status == EvidenceStatus.CONFLICT
                    and source.owns(incoming.url)
                ):
                    continue
                if not incoming or EVIDENCE_RANK[incoming.status] < EVIDENCE_RANK[evidence.status]:
                    current[field] = evidence
                    field_times[field] = old["field_times"][field]
            if (
                prior.requirements_complete
                and not record.requirements_complete
                and not mandatory_changed
                and not reviewed_scope_changed
                and current.get("eligibility") == prior.evidence.get("eligibility")
            ):
                record = replace(
                    record, requirements=prior.requirements, requirements_complete=True
                )
            if not record.questions:
                record = replace(record, questions=prior.questions)
        record_data = replace(record, evidence=current).storage()
        # Older records predate optional evidence members. Compare their current domain form.
        changed = (
            old is None
            or bool(old.get("legacy_fixture_conflict"))
            or json_text(prior.storage()) != json_text(record_data)
        )
        version = (previous["version"] if previous else 0) + int(changed)
        observation = json_text(
            {
                "record": record_data,
                "field_times": field_times,
                "mode": scan.mode,
                "origin_isolated": True,
            }
        )
        values = (*ref, version, scan.observed_at, observation)
        if changed:
            connection.execute("INSERT INTO observation_versions VALUES (?, ?, ?, ?, ?, ?)", values)
        connection.execute(
            "INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(opportunity_id, source_id, external_id) DO UPDATE SET "
            "version=excluded.version, observed_at=excluded.observed_at, fields=excluded.fields",
            values,
        )

    @staticmethod
    def _coverage(connection) -> dict:
        rows = connection.execute(
            "SELECT s.config, r.id AS run_id, r.report, "
            "(SELECT MAX(observed_at) FROM scans WHERE source_id=s.id "
            "AND json_extract(report,'$.listing_parsed') = 1 AND "
            "(json_extract(report,'$.mode')='fixture')=(json_extract(r.report,'$.mode')='fixture')) AS last_listing_success_at "
            "FROM sources s LEFT JOIN scans r ON r.id=(SELECT id FROM scans "
            "WHERE source_id=s.id ORDER BY (json_extract(report,'$.mode')='fixture'), "
            "observed_at DESC, rowid DESC LIMIT 1) ORDER BY s.id"
        )
        sources = []
        for row in rows:
            source = json.loads(row["config"])
            source["run_id"] = row["run_id"]
            source["last_listing_success_at"] = row["last_listing_success_at"]
            report = json.loads(row["report"]) if row["report"] else {"status": "UNVERIFIED"}
            sources.append({**source, **report})
        registered = {source["institution_id"] for source in sources if source["institution_id"]}
        with_listings = {
            source["institution_id"]
            for source in sources
            if source["institution_id"]
            and source["enabled"]
            and source.get("listing_parsed")
            and source.get("items_stored", 0) > 0
            and source.get("mode") != "fixture"
        }
        validated = {
            row[0]
            for row in connection.execute(
                "SELECT json_extract(s.config,'$.institution_id') FROM sources s "
                "JOIN active_rules a ON a.source_id=s.id JOIN rules r ON r.source_id=a.source_id AND r.version=a.version "
                "WHERE json_extract(r.report,'$.mode') IN ('live','live_snapshot') "
                "AND (SELECT state FROM rule_events e WHERE e.source_id=a.source_id AND e.version=a.version "
                "ORDER BY e.id DESC LIMIT 1)='ACTIVE' "
                "AND json_extract(s.config,'$.enabled') = 1"
            )
            if row[0]
        }
        publisher_count = connection.execute(
            "SELECT count(DISTINCT opportunity_id) FROM observations "
            "WHERE json_extract(fields,'$.mode') IN ('live','live_snapshot')"
        ).fetchone()[0]
        return {
            "publisher_observations": publisher_count,
            "publisher_observation_status": (
                "stored_publisher_observations" if publisher_count else "no_publisher_observations"
            ),
            "publisher_sources_with_scan": sum(
                src.get("mode") in {"live", "live_snapshot"} for src in sources
            ),
            "public_refresh_board": {
                "source_id": PUBLIC_REFRESH_BOARD.id,
                "listing_url": PUBLIC_REFRESH_BOARD.listing_url,
            },
            "universities_with_validated_rules": len(validated),
            "catalog_candidates": connection.execute(
                "SELECT count(*) FROM university_candidates"
            ).fetchone()[0],
            "stored_unique_opportunities": connection.execute(
                "SELECT count(*) FROM opportunities"
            ).fetchone()[0],
            "universities_with_direct_engine_details": len(
                {
                    row[0]
                    for row in connection.execute(
                        "SELECT DISTINCT json_extract(s.config,'$.institution_id') FROM scans r "
                        "JOIN sources s ON s.id=r.source_id "
                        "WHERE json_extract(r.report,'$.mode')='live' AND json_type(r.report,'$.stages')='object' "
                        "AND json_extract(r.report,'$.listing_parsed')=1 "
                        "AND json_extract(r.report,'$.details_checked')>0 "
                        "AND json_extract(s.config,'$.official')=1"
                    )
                    if row[0]
                }
            ),
            "registered_sources": len(sources),
            "enabled_sources": sum(source["enabled"] for source in sources),
            "attempted_sources": sum(bool(source["run_id"]) for source in sources),
            "statuses": dict(Counter(source["status"] for source in sources)),
            "registered_universities": len(registered),
            "universities_with_live_listings": len(with_listings),
            "sources": sources,
        }

    def coverage(self) -> dict:
        with self.db.transaction() as connection:
            return self._coverage(connection)

    def source_status(self, source_id: str, *, limit: int = 10) -> dict:
        source = self.source(identifier(source_id))
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("Limit must be 1–50")
        with self.db.transaction() as connection:
            rows = connection.execute(
                "SELECT id,report FROM scans WHERE source_id=? ORDER BY observed_at DESC,rowid DESC LIMIT ?",
                (source_id, limit + 1),
            ).fetchall()
        runs = [{"run_id": row["id"], **json.loads(row["report"])} for row in rows[:limit]]
        return {
            "source": asdict(source),
            "latest_status": runs[0]["status"] if runs else "UNVERIFIED",
            "recent_scans": runs,
            "history_truncated": len(rows) > limit,
        }

    def list_sources(self, *, limit: int = 50, offset: int = 0) -> dict:
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or type(offset) is not int
            or not 0 <= offset <= 100000
        ):
            raise ValueError("Invalid source list bounds")
        with self.db.transaction() as connection:
            rows = connection.execute(
                "SELECT config FROM sources ORDER BY id LIMIT ? OFFSET ?", (limit + 1, offset)
            ).fetchall()
        return {
            "sources": [json.loads(row[0]) for row in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None,
        }

    @staticmethod
    def _real_partition(connection, requested_source):
        # An explicit source may be a demo. Otherwise prefer publisher observations
        # across the database, including for searches with zero matching real titles.
        return (
            connection.execute(
                "SELECT 1 FROM observations WHERE (?='' OR source_id=?) "
                "AND json_extract(fields,'$.mode')<>'fixture' LIMIT 1",
                (requested_source, requested_source),
            ).fetchone()
            is not None
        )

    def search(
        self,
        *,
        keyword: str = "",
        category: str = "",
        source_id: str = "",
        limit: int = 25,
        offset: int = 0,
        include_coverage: bool = True,
        title_match: str = "literal",
    ) -> dict:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Limit must be 1–100")
        if type(offset) is not int or not 0 <= offset <= 100000:
            raise ValueError("Offset must be 0–100000")
        if len(keyword) > 200 or len(category) > 100:
            raise ValueError("Search filter is too long")
        if title_match not in {"literal", "hangul_spacing"}:
            raise ValueError("Invalid title match mode")
        if source_id:
            identifier(source_id)
        with self.db.transaction() as connection:
            real_partition = self._real_partition(connection, source_id)
            normalizer = "lower"
            if title_match == "hangul_spacing":
                normalizer = "chiron_hangul"
                connection.create_function(normalizer, 1, hangul_spacing_key, deterministic=True)
            rows = connection.execute(
                f"""
                SELECT opportunity_id, MAX(observed_at) AS latest
                FROM observations
                WHERE (json_extract(fields,'$.mode')<>'fixture') = ? AND (? = '' OR source_id = ?)
                  AND (? = '' OR instr({normalizer}(json_extract(fields,'$.record.title')),{normalizer}(?)) > 0)
                  AND (? = '' OR EXISTS (
                    SELECT 1 FROM json_each(fields,'$.record.categories') WHERE value = ?
                  ))
                GROUP BY opportunity_id ORDER BY latest DESC, opportunity_id
                LIMIT ? OFFSET ?
                """,
                (
                    real_partition,
                    source_id,
                    source_id,
                    keyword,
                    keyword,
                    category,
                    category,
                    limit + 1,
                    offset,
                ),
            ).fetchall()
            response = {
                "items": [
                    self._get(connection, row["opportunity_id"], fixture_view=not real_partition)
                    for row in rows[:limit]
                ],
                "next_offset": offset + limit if len(rows) > limit else None,
                "scope": "stored_observations",
            }
            if include_coverage:
                response["coverage"] = self._coverage(connection)
            return response

    @contextmanager
    def recommendation_pool(
        self,
        matches=None,
        *,
        evidence_fields=(),
        field_presence=(),
        include_ids=(),
        after_id="",
        requested_source="",
        reselect=False,
    ):
        """Read one snapshot in ID order. Preference scores are never required for admission."""
        with self.db.transaction() as connection:
            real_partition = self._real_partition(connection, requested_source)
            partition = "(json_extract(fields,'$.mode')<>'fixture') = ?"
            if not real_partition and not requested_source:
                # Disabled synthetic sources serve installation checks. An explicitly
                # seeded, enabled demo can still exercise the full recommendation flow.
                partition += (
                    " AND source_id IN (SELECT id FROM sources "
                    "WHERE json_extract(config,'$.enabled')=1)"
                )
            total = connection.execute(
                f"SELECT count(DISTINCT opportunity_id) FROM observations WHERE {partition}",
                (real_partition,),
            ).fetchone()[0]
            if matches is None:

                def read_items():
                    rows = connection.execute(
                        f"SELECT DISTINCT opportunity_id FROM observations WHERE {partition} "
                        "AND opportunity_id > ? ORDER BY opportunity_id",
                        (real_partition, after_id),
                    )
                    for row in rows:
                        yield self._get(connection, row[0], fixture_view=not real_partition)

                yield (read_items if reselect else read_items(), total)
                return
            rows = connection.execute(
                "SELECT opportunity_id, source_id, external_id, version, observed_at, fields FROM observations "
                f"WHERE {partition} AND opportunity_id > ? ORDER BY opportunity_id",
                (real_partition, after_id),
            )

            def relevant(records):
                for row in records:
                    ref = (row["opportunity_id"], row["source_id"], row["external_id"])
                    record = self._stored_view(connection, ref, row)["record"]
                    evidence = record["evidence"]
                    if any(key in evidence for key in field_presence):
                        return True
                    details = [
                        value
                        for key in ("title", *evidence_fields)
                        if (value := evidence.get(key, {}).get("value"))
                    ]
                    if matches(record["title"], record["categories"], details):
                        return True
                return False

            candidates = (
                self._get(connection, key, fixture_view=not real_partition)
                for key, records in groupby(rows, lambda row: row["opportunity_id"])
                if key in include_ids or relevant(records)
            )
            yield candidates, total

    @staticmethod
    def _get(connection, key: str, *, with_supplement=True, fixture_view=False) -> dict:
        rows = connection.execute(
            "SELECT o.*, s.config, p.canonical_url, q.observed_at AS scan_at, "
            "json_extract(q.report,'$.mode') AS scan_mode, "
            "json_extract(q.report,'$.status') AS scan_status, "
            "json_extract(q.report,'$.failure_code') AS scan_error FROM observations o "
            "JOIN sources s ON s.id=o.source_id JOIN opportunities p ON p.id=o.opportunity_id "
            "LEFT JOIN scans q ON q.rowid=(SELECT rowid FROM scans WHERE source_id=o.source_id "
            "AND (json_extract(report,'$.mode')='fixture')=(json_extract(o.fields,'$.mode')='fixture') "
            "ORDER BY observed_at DESC,rowid DESC LIMIT 1) "
            "WHERE o.opportunity_id=? ORDER BY o.observed_at DESC, o.source_id, o.external_id",
            (key,),
        ).fetchall()
        if not rows:
            raise ChironError("NOT_FOUND", "Opportunity not found")
        records = []
        for row in rows:
            stored = OpportunityStore._stored_view(
                connection, (key, row["source_id"], row["external_id"]), row
            )
            record = Record.load(stored["record"])
            source = Source(**json.loads(row["config"]))
            records.append((row, stored, record, source.owns(record.url)))
        real = [entry for entry in records if entry[1]["mode"] != "fixture"]
        if fixture_view:
            records = [entry for entry in records if entry[1]["mode"] == "fixture"]
        elif real:
            records = real
        rows = [entry[0] for entry in records]
        records.sort(key=lambda item: item[3], reverse=True)
        main = records[0][2]
        fields = {}
        qualification_sources = {}
        for field in sorted({field for _, _, record, _ in records for field in record.evidence}):
            choices = []
            for row, stored, record, official in records:
                evidence = record.evidence.get(field)
                if evidence:
                    rank = (stored["mode"] != "fixture", EVIDENCE_RANK[evidence.status], official)
                    choices.append((rank, stored["field_times"][field], row["source_id"], evidence))
            choices.sort(key=lambda item: (item[0], item[1]), reverse=True)
            rank, observed_at, source_id, evidence = choices[0]
            same_rank = [
                item[3].export(item[1]) | {"source_id": item[2]}
                for item in choices[1:]
                if item[0] == rank and item[3].value != evidence.value
            ]
            fields[field] = evidence.export(observed_at)
            if field.startswith(NODE_PREFIX) or field in {
                MARKER,
                "eligibility",
                "required_rule",
                "required_conditions",
                "excluded_conditions",
                "requirements_attestation",
                "requirements_declaration",
                "exception_conditions",
            }:
                qualification_sources[field] = source_id
            if same_rank:
                fields[field].update(status=EvidenceStatus.CONFLICT, alternatives=same_rank)
        for field in (
            "published_at",
            "starts_at",
            "deadline_at",
            "eligibility",
            "organizer",
            "opportunity_status",
        ):
            fields.setdefault(field, {"value": None, "status": EvidenceStatus.UNVERIFIED})
        official_url = next(
            (record.official_url for _, _, record, _ in records if record.official_url), None
        )
        check_decision_sources(
            fields, main.title, official_url or (main.url if records[0][3] else None)
        )
        fields = review_application_dates(fields)
        modes = sorted({item[1]["mode"] for item in records})
        # A stored field keeps its own evidence timestamp even after a later failed scan.
        latest_by_source = {
            row["source_id"]: {
                "checked_at": row["scan_at"],
                "mode": row["scan_mode"],
                "status": row["scan_status"],
                "failure_code": row["scan_error"],
            }
            for row in rows
        }
        result = {
            "id": key,
            "canonical_url": rows[0]["canonical_url"],
            "official_url": official_url,
            "title": fields["title"]["value"],
            "categories": sorted(
                {category for _, _, record, _ in records for category in record.categories}
            ),
            "last_observed_at": rows[0]["observed_at"],
            "source_ids": sorted({row["source_id"] for row in rows}),
            "modes": modes,
            "freshness": {
                "read_from": "stored_observations",
                "data_origin": "synthetic_example"
                if modes == ["fixture"]
                else "publisher_observation",
                "checked_live_for_this_request": False,
                "current_recruitment_status_confirmed": False,
                "latest_source_scans": latest_by_source,
                "qualification_sources": qualification_sources,
                "fields_requiring_review": sorted(
                    name
                    for name, field in fields.items()
                    if field["status"] != EvidenceStatus.VERIFIED
                ),
            },
            "evidence": fields,
            "requirements": [asdict(item) for item in main.requirements],
            "requirements_complete": main.requirements_complete
            and fields.get("eligibility", {}).get("status") == EvidenceStatus.VERIFIED,
            "questions": [asdict(item) for item in main.questions],
        }
        if any(stored.get("legacy_fixture_conflict") for _, stored, _, _ in records):
            result["freshness"]["legacy_fixture_conflict"] = True
        if result["requirements_complete"] and "requirements_attestation" in main.evidence:
            proof = fields.get("requirements_attestation", {})
            source_fields = [
                fields.get(name, {}) for name in ("title", "eligibility", "required_rule")
            ]
            if "required_conditions" in fields:
                source_fields.append(fields["required_conditions"])
            result["requirements_complete"] = bool(
                proof.get("status") == EvidenceStatus.VERIFIED
                and proof.get("content_sha256")
                and all(
                    ev.get("status") == EvidenceStatus.VERIFIED
                    and ev.get("url") == proof.get("url")
                    and ev.get("content_sha256") == proof["content_sha256"]
                    for ev in source_fields
                )
                and not any(
                    name.startswith(("attachment_", "application_scope_", "eligibility_excerpt_"))
                    or name
                    in {
                        "exception_conditions",
                        "excluded_conditions",
                        "overlap_policy",
                        "detail_table_review",
                    }
                    for name in fields
                )
            )
        if (
            MARKER in fields
            or "requirements_review_structure" in fields
            or fields.get("required_rule", {}).get("method") == "document-composed-rule"
        ):
            result["requirements_complete"] = requirement_completeness(result)["complete"]
        tracks = application_tracks(fields)
        rule = structured_evidence(fields.get("required_rule", {}), verified=True)
        if any(
            track["fields"].keys()
            & {"eligibility", "required_conditions", "excluded_conditions", "exception_conditions"}
            for track in tracks
        ):
            result["requirements_complete"] = False
        if tracks or rule is not None:
            result["notice_analysis"] = {
                "tracks": tracks,
                "required_rule": rule,
                "preferred_conditions": fields.get("preferred_conditions"),
            }
        if (
            with_supplement
            and connection.execute(
                "SELECT 1 FROM eligibility_supplements WHERE opportunity_id=? LIMIT 1", (key,)
            ).fetchone()
        ):
            snapshot = extraction_task(result, include_schema=False)["task_sha256"]
            stored = connection.execute(
                "SELECT evidence,reviewed_at FROM eligibility_supplements "
                "WHERE opportunity_id=? AND task_sha256=?",
                (key, snapshot),
            ).fetchone()
            if stored:
                reviewed_row = json.loads(stored["evidence"])
                if witness := WITNESS_FOR_METHOD.get(reviewed_row.get("method")):
                    base = fields.get("eligibility", {})
                    spans = fields.get(witness, {}).get("value")
                    if not isinstance(spans, str) or reviewed_row.get("witness_sha256") != digest(
                        spans
                    ):
                        return result
                    if not all(
                        reviewed_row.get(k) == base.get(k)
                        for k in ("quote", "locator", "content_sha256", "url")
                    ) or not attests_reviewed_rule(
                        result, structured_evidence(reviewed_row, verified=True)
                    ):
                        return result
                if MARKER in fields or reviewed_row.get("method") == "reviewed-document-nodes":
                    if reviewed_row.get("method") != "reviewed-document-nodes":
                        return result
                    preview = result | {"evidence": fields | {"required_rule": reviewed_row}}
                    if not requirement_completeness(preview)["complete"]:
                        return result
                analysis = result.setdefault("notice_analysis", {"tracks": tracks})
                analysis["original_required_rule"] = fields.get("required_rule")
                fields["required_rule"] = reviewed_row
                analysis["required_rule"] = structured_evidence(fields["required_rule"])
                analysis["reviewed_at"] = stored["reviewed_at"]
                before = result["requirements_complete"]
                if fields["required_rule"].get("method") == "reviewed-document-nodes":
                    # Recheck every stored citation against the current observed node.
                    result["requirements_complete"] = True
                else:
                    result["requirements_complete"] = attests_reviewed_rule(
                        result, analysis["required_rule"]
                    )
                analysis["supplement_review"] = {
                    "task_sha256": snapshot,
                    "reviewed_at": stored["reviewed_at"],
                    "action": "REUSED_CORROBORATED_RULE",
                    "original_rule_field": "notice_analysis.original_required_rule",
                    "reviewed_rule_field": "evidence.required_rule",
                    "requirements_complete_before": before,
                    "requirements_complete_after": result["requirements_complete"],
                }
        return result

    def apply_eligibility_proposal(self, key: str, proposal: dict) -> dict:
        """Local operator only. Recheck against the current public capture while holding its lock."""
        identifier(key)
        with self.db.transaction(write=True) as connection:
            source = self._get(connection, key, with_supplement=False)
            task, review, field = review_for_storage(source, proposal)
            inserted = connection.execute(
                "INSERT OR IGNORE INTO eligibility_supplements VALUES(?,?,?,?)",
                (key, task["task_sha256"], json_text(field), now()),
            ).rowcount
            return {
                "opportunity_id": key,
                "task_sha256": task["task_sha256"],
                "status": "stored" if inserted else "already_stored",
                "decision_trace": review["decision_trace"] | {"action": "OPERATOR_STORAGE"},
            }

    def find_by_url(self, url: str) -> dict | None:
        """Look up a single notice using its existing canonical identity."""
        with self.db.transaction() as connection:
            row = connection.execute(
                "SELECT id FROM opportunities WHERE canonical_url=?", (canonical_url(url),)
            ).fetchone()
            return self._get(connection, row["id"]) if row else None

    def get(self, key: str, *, history: bool = False) -> dict:
        identifier(key)
        with self.db.transaction() as connection:
            result = self._get(connection, key)
            if history:
                rows = connection.execute(
                    "SELECT source_id, external_id, version, observed_at, fields "
                    "FROM observation_versions WHERE opportunity_id=? "
                    "ORDER BY observed_at, source_id, version",
                    (key,),
                )
                result["versions"] = [
                    dict(row)
                    | {
                        "fields": self._stored_view(
                            connection, (key, row["source_id"], row["external_id"]), row
                        )
                    }
                    for row in rows
                ]
            return result

    def save_rule(
        self, source: Source, version: str, rule: dict, report: dict, parent: str | None = None
    ) -> None:
        with self.db.transaction(write=True) as connection:
            self._register(connection, source, fixture=report.get("mode") == "fixture")
            self._save_rule(connection, source, version, rule, report, parent)

    def _save_rule(self, connection, source, version, rule, report, parent):
        inserted = connection.execute(
            "INSERT OR IGNORE INTO rules VALUES (?, ?, ?, ?, ?, ?)",
            (
                source.id,
                version,
                json_text(rule),
                json_text(report),
                parent,
                "validated" if report["passed"] else "rejected",
            ),
        ).rowcount
        if inserted:
            connection.execute(
                "INSERT INTO rule_source_scopes VALUES(?,?,?)",
                (source.id, version, json_text(asdict(source))),
            )
            self._rule_event(
                connection, source.id, version, "VALIDATED" if report["passed"] else "REJECTED"
            )

    def commit_repair_candidate(
        self, connection, source, *, expected_active, candidate, activate
    ) -> str:
        """Commit a worker-validated replacement on its existing lease transaction."""
        version = identifier(candidate["version"])
        current = connection.execute(
            "SELECT s.config,r.report,b.source_config FROM active_rules a JOIN sources s ON s.id=a.source_id "
            "JOIN rules r ON (r.source_id,r.version)=(a.source_id,a.version) "
            "JOIN rule_source_scopes b ON (b.source_id,b.version)=(r.source_id,r.version) "
            "WHERE a.source_id=? AND a.version=?",
            (source.id, expected_active),
        ).fetchone()
        if not current or self._source_scope(source) != self._source_scope(
            Source(**json.loads(current["config"]))
        ):
            raise ChironError(
                "VERSION_CONFLICT", "Source settings or active version changed during repair"
            )
        if self._source_scope(source) != self._source_scope(
            Source(**json.loads(current["source_config"]))
        ):
            raise ChironError(
                "RULE_SCOPE_CHANGED", "Revalidate the changed source outside automatic repair"
            )
        count = candidate.get("expected")
        if (
            type(activate) is not bool
            or candidate.get("passed") is not True
            or type(count) is not int
            or count < 2
            or count != candidate.get("returned")
            or count != candidate.get("precision_hits")
            or not candidate.get("novel_holdout_rows")
            or candidate.get("scope") != source.collection_scope()
            or not candidate.get("training_sha256")
            or not candidate.get("holdout_sha256")
            or candidate["training_sha256"] == candidate["holdout_sha256"]
            or candidate.get("training_url") == candidate.get("holdout_url")
            or expected_active == version
        ):
            raise ChironError(
                "RULE_UNVALIDATED", "Replacement lacks an independent passing validation"
            )
        if candidate.get("mode") not in {"live", "live_snapshot", "fixture"} or (
            json.loads(current["report"]).get("mode") in {"live", "live_snapshot"}
            and candidate.get("mode") == "fixture"
        ):
            raise ChironError(
                "RULE_UNVALIDATED", "Synthetic repair cannot change a real source rule"
            )
        existing = connection.execute(
            "SELECT state,config FROM rules WHERE source_id=? AND version=?", (source.id, version)
        ).fetchone()
        if existing and (
            existing["state"] != "validated" or existing["config"] != json_text(candidate["rule"])
        ):
            raise ChironError("VERSION_CONFLICT", "A different rule already uses this revision")
        if not existing:
            self._rule_event(connection, source.id, version, "DRAFT", {"parent": expected_active})
            self._rule_event(connection, source.id, version, "TESTING")
            self._save_rule(
                connection,
                source,
                version,
                candidate["rule"],
                {k: v for k, v in candidate.items() if k not in {"rule", "version"}},
                expected_active,
            )
        if activate:
            self._rule_event(connection, source.id, expected_active, "DEPRECATED")
            connection.execute(
                "UPDATE active_rules SET version=? WHERE source_id=? AND version=?",
                (version, source.id, expected_active),
            )
            self._rule_event(
                connection,
                source.id,
                version,
                "ACTIVE",
                {"previous": expected_active, "policy": "activate_validated"},
            )
        return version

    @staticmethod
    def _rule_event(connection, source_id, version, state, detail=None) -> None:
        connection.execute(
            "INSERT INTO rule_events(source_id,version,state,recorded_at,detail) VALUES(?,?,?,?,?)",
            (source_id, version, state, now(), json_text(detail or {})),
        )

    def start_rule(
        self, source: Source, version: str, config: dict, parent: str | None = None
    ) -> None:
        identifier(version)
        with self.db.transaction(write=True) as connection:
            connection.execute(
                "INSERT OR IGNORE INTO sources VALUES(?,?)", (source.id, json_text(asdict(source)))
            )
            exists = connection.execute(
                "SELECT 1 FROM rule_events WHERE source_id=? AND version=? LIMIT 1",
                (source.id, version),
            ).fetchone()
            if not exists:
                self._rule_event(
                    connection, source.id, version, "DRAFT", {"config": config, "parent": parent}
                )
                self._rule_event(connection, source.id, version, "TESTING")

    def rule_history(self, source_id: str, *, limit: int = 100) -> dict:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("Limit must be 1–200")
        self.source(source_id)
        with self.db.transaction() as connection:
            rows = connection.execute(
                "SELECT version,state,recorded_at,detail FROM rule_events WHERE source_id=? ORDER BY id DESC LIMIT ?",
                (source_id, limit + 1),
            ).fetchall()
        return {
            "source_id": source_id,
            "truncated": len(rows) > limit,
            "events": [dict(row) | {"detail": json.loads(row["detail"])} for row in rows[:limit]],
        }

    def mark_rule(self, source_id: str, version: str, state: str) -> None:
        if state not in {"DEGRADED", "DEPRECATED"}:
            raise ValueError("Expected a degraded or deprecated rule")
        with self.db.transaction(write=True) as connection:
            active = connection.execute(
                "SELECT version FROM active_rules WHERE source_id=?", (source_id,)
            ).fetchone()
            if not active or active["version"] != version:
                raise ChironError("VERSION_CONFLICT", "Active rule changed during diagnosis")
            last = connection.execute(
                "SELECT state FROM rule_events WHERE source_id=? AND version=? ORDER BY id DESC LIMIT 1",
                (source_id, version),
            ).fetchone()
            if not last or last["state"] != state:
                self._rule_event(connection, source_id, version, state)
            if state == "DEPRECATED":
                connection.execute(
                    "DELETE FROM active_rules WHERE source_id=? AND version=?", (source_id, version)
                )

    def rule(self, source_id: str, version: str | None = None) -> dict:
        with self.db.transaction() as connection:
            if version is None:
                row = connection.execute(
                    "SELECT r.* FROM active_rules a JOIN rules r USING (source_id, version) "
                    "WHERE a.source_id=?",
                    (source_id,),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT * FROM rules WHERE source_id=? AND version=?",
                    (source_id, version),
                ).fetchone()
            last = (
                None
                if not row
                else connection.execute(
                    "SELECT state FROM rule_events WHERE source_id=? AND version=? ORDER BY id DESC LIMIT 1",
                    (source_id, row["version"]),
                ).fetchone()
            )
        if not row:
            raise ChironError("NOT_FOUND", "Rule version not found")
        return dict(row) | {
            "config": json.loads(row["config"]),
            "report": json.loads(row["report"]),
            "lifecycle_state": last["state"] if last else row["state"].upper(),
        }

    def activate_rule(self, source_id: str, version: str, *, frozen: bool = False) -> dict:
        return self._switch_rule(source_id, version, frozen=frozen, rollback_from=None)

    def rollback_rule(
        self, source_id: str, version: str, *, expected_active: str, frozen: bool = False
    ) -> dict:
        identifier(expected_active)
        return self._switch_rule(source_id, version, frozen=frozen, rollback_from=expected_active)

    def _switch_rule(
        self, source_id: str, version: str, *, frozen: bool, rollback_from: str | None
    ) -> dict:
        if frozen:
            raise ChironError("FROZEN", "Rule changes are disabled in freeze mode")
        with self.db.transaction(write=True) as connection:
            self._switch_rule_in_transaction(connection, source_id, version, rollback_from)
        return self.rule(source_id)

    def _switch_rule_in_transaction(self, connection, source_id, version, rollback_from=None):
        row = connection.execute(
            "SELECT r.state,r.report,b.source_config,s.config FROM rules r JOIN sources s ON s.id=r.source_id "
            "JOIN rule_source_scopes b USING(source_id,version) WHERE r.source_id=? AND r.version=?",
            (source_id, version),
        ).fetchone()
        if not row or row["state"] != "validated":
            raise ChironError("RULE_UNVALIDATED", "Only independently validated rules may run")
        if self._source_scope(Source(**json.loads(row["source_config"]))) != self._source_scope(
            Source(**json.loads(row["config"]))
        ):
            raise ChironError(
                "RULE_SCOPE_CHANGED", "Revalidate the rule against the current source settings"
            )
        current = connection.execute(
            "SELECT a.version,r.report FROM active_rules a JOIN rules r USING(source_id,version) "
            "WHERE a.source_id=?",
            (source_id,),
        ).fetchone()
        old = current["version"] if current else None
        if (
            current
            and json.loads(current["report"]).get("mode") in {"live", "live_snapshot"}
            and json.loads(row["report"]).get("mode") == "fixture"
        ):
            raise ChironError("RULE_VALIDATION_MODE", "A fixture cannot replace a real source rule")
        if rollback_from is not None:
            if old != rollback_from or old == version:
                raise ChironError(
                    "VERSION_CONFLICT",
                    "Current active version differs from the rollback request",
                )
            if not connection.execute(
                "SELECT 1 FROM rule_events WHERE source_id=? AND version=? AND state='ACTIVE' LIMIT 1",
                (source_id, version),
            ).fetchone():
                raise ChironError(
                    "RULE_UNVALIDATED", "Rollback requires a previously active version"
                )
        if old != version:
            if old:
                self._rule_event(
                    connection, source_id, old, "ROLLED_BACK" if rollback_from else "DEPRECATED"
                )
            connection.execute(
                "INSERT INTO active_rules VALUES (?, ?) ON CONFLICT(source_id) DO UPDATE SET version=excluded.version",
                (source_id, version),
            )
            self._rule_event(connection, source_id, version, "ACTIVE", {"previous": old})
