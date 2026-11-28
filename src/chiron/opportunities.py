import json
import logging
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from .core import (
    ChironError,
    Evidence,
    EvidenceStatus,
    Record,
    Scan,
    Source,
    canonical_url,
    digest,
    identifier,
    json_text,
)
from .infrastructure import Database

LOG = logging.getLogger("chiron.opportunities")
EVIDENCE_RANK = {
    EvidenceStatus.VERIFIED: 3,
    EvidenceStatus.CONFLICT: 2,
    EvidenceStatus.PARTIAL: 1,
    EvidenceStatus.UNVERIFIED: 0,
}


class OpportunityStore:
    def __init__(self, data_dir: Path):
        self.db = Database(data_dir, "public")

    @staticmethod
    def _register(connection, source: Source) -> None:
        connection.execute(
            "INSERT INTO sources VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET config=excluded.config",
            (source.id, json_text(asdict(source))),
        )

    def register(self, sources: list[Source]) -> None:
        with self.db.transaction(write=True) as connection:
            for source in sources:
                self._register(connection, source)

    def source(self, source_id: str) -> Source:
        with self.db.transaction() as connection:
            row = connection.execute(
                "SELECT config FROM sources WHERE id=?", (source_id,)
            ).fetchone()
        if row is None:
            raise ChironError("NOT_FOUND", "Source not registered")
        return Source(**json.loads(row["config"]))

    def apply(self, scans: list[Scan]) -> list[dict]:
        results = []
        with self.db.transaction(write=True) as connection:
            for scan in scans:
                self._register(connection, scan.source)
                coverage = scan.coverage()
                run_id = digest(
                    json_text(
                        [scan.source.id, coverage, [asdict(record) for record in scan.records]]
                    )
                )[:32]
                inserted = connection.execute(
                    "INSERT OR IGNORE INTO scans VALUES (?, ?, ?, ?)",
                    (run_id, scan.source.id, scan.observed_at, json_text(coverage)),
                ).rowcount
                if inserted:
                    for record in scan.records:
                        self._upsert(connection, scan, record)
                results.append({"run_id": run_id, "source_id": scan.source.id, **coverage})
        for result in results:
            LOG.info(
                "scan=%s source=%s status=%s",
                result["run_id"],
                result["source_id"],
                result["status"],
            )
        return results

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
        old = json.loads(previous["fields"]) if previous else None
        if previous and (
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
        if old:
            prior = Record.load(old["record"])
            for field, evidence in prior.evidence.items():
                incoming = current.get(field)
                if not incoming or EVIDENCE_RANK[incoming.status] < EVIDENCE_RANK[evidence.status]:
                    current[field] = evidence
                    field_times[field] = old["field_times"][field]
            if (
                prior.requirements_complete
                and not record.requirements_complete
                and current.get("eligibility") == prior.evidence.get("eligibility")
            ):
                record = replace(
                    record, requirements=prior.requirements, requirements_complete=True
                )
            if not record.questions:
                record = replace(record, questions=prior.questions)
        record_data = asdict(replace(record, evidence=current))
        changed = old is None or json_text(old["record"]) != json_text(record_data)
        version = (previous["version"] if previous else 0) + int(changed)
        observation = json_text(
            {
                "record": record_data,
                "field_times": field_times,
                "mode": scan.mode,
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
            "AND json_extract(report,'$.listing_parsed') = 1) AS last_listing_success_at "
            "FROM sources s LEFT JOIN scans r ON r.id=(SELECT id FROM scans "
            "WHERE source_id=s.id ORDER BY observed_at DESC, rowid DESC LIMIT 1) ORDER BY s.id"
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
                "AND json_extract(s.config,'$.enabled') = 1"
            )
            if row[0]
        }
        return {
            "universities_with_validated_rules": len(validated),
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

    def search(
        self,
        *,
        keyword: str = "",
        category: str = "",
        source_id: str = "",
        limit: int = 25,
        offset: int = 0,
        include_coverage: bool = True,
    ) -> dict:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Limit must be 1–100")
        if type(offset) is not int or not 0 <= offset <= 100000:
            raise ValueError("Offset must be 0–100000")
        if len(keyword) > 200 or len(category) > 100:
            raise ValueError("Search filter is too long")
        if source_id:
            identifier(source_id)
        with self.db.transaction() as connection:
            rows = connection.execute(
                """
                SELECT opportunity_id, MAX(observed_at) AS latest
                FROM observations
                WHERE (? = '' OR source_id = ?)
                  AND (? = '' OR instr(lower(json_extract(fields,'$.record.title')),lower(?)) > 0)
                  AND (? = '' OR EXISTS (
                    SELECT 1 FROM json_each(fields,'$.record.categories') WHERE value = ?
                  ))
                GROUP BY opportunity_id ORDER BY latest DESC, opportunity_id
                LIMIT ? OFFSET ?
                """,
                (source_id, source_id, keyword, keyword, category, category, limit + 1, offset),
            ).fetchall()
            response = {
                "items": [self._get(connection, row["opportunity_id"]) for row in rows[:limit]],
                "next_offset": offset + limit if len(rows) > limit else None,
                "scope": "stored_observations",
            }
            if include_coverage:
                response["coverage"] = self._coverage(connection)
            return response

    @staticmethod
    def _get(connection, key: str) -> dict:
        rows = connection.execute(
            "SELECT o.*, s.config, p.canonical_url FROM observations o "
            "JOIN sources s ON s.id=o.source_id JOIN opportunities p ON p.id=o.opportunity_id "
            "WHERE o.opportunity_id=? ORDER BY o.observed_at DESC, o.source_id, o.external_id",
            (key,),
        ).fetchall()
        if not rows:
            raise ChironError("NOT_FOUND", "Opportunity not found")
        records = []
        for row in rows:
            stored = json.loads(row["fields"])
            record = Record.load(stored["record"])
            source = Source(**json.loads(row["config"]))
            records.append((row, stored, record, source.owns(record.url)))
        records.sort(key=lambda item: (item[1]["mode"] != "fixture", item[3]), reverse=True)
        main = records[0][2]
        fields = {}
        for field in sorted({field for _, _, record, _ in records for field in record.evidence}):
            choices = []
            for row, stored, record, official in records:
                evidence = record.evidence.get(field)
                if evidence:
                    rank = (stored["mode"] != "fixture", EVIDENCE_RANK[evidence.status], official)
                    choices.append((rank, stored["field_times"][field], row["source_id"], evidence))
            choices.sort(key=lambda item: (item[0], item[1]), reverse=True)
            rank, observed_at, _, evidence = choices[0]
            same_rank = [
                item[3].export(item[1]) | {"source_id": item[2]}
                for item in choices[1:]
                if item[0] == rank and item[3].value != evidence.value
            ]
            fields[field] = evidence.export(observed_at)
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
        return {
            "id": key,
            "canonical_url": rows[0]["canonical_url"],
            "official_url": next(
                (record.official_url for _, _, record, _ in records if record.official_url), None
            ),
            "title": fields["title"]["value"],
            "categories": sorted(
                {category for _, _, record, _ in records for category in record.categories}
            ),
            "last_observed_at": rows[0]["observed_at"],
            "source_ids": sorted({row["source_id"] for row in rows}),
            "modes": sorted({record[1]["mode"] for record in records}),
            "evidence": fields,
            "requirements": [asdict(item) for item in main.requirements],
            "requirements_complete": main.requirements_complete
            and fields.get("eligibility", {}).get("status") == EvidenceStatus.VERIFIED,
            "questions": [asdict(item) for item in main.questions],
        }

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
                    dict(row) | {"fields": json.loads(row["fields"])} for row in rows
                ]
            return result

    def save_rule(
        self, source: Source, version: str, rule: dict, report: dict, parent: str | None = None
    ) -> None:
        with self.db.transaction(write=True) as connection:
            self._register(connection, source)
            connection.execute(
                "INSERT OR IGNORE INTO rules VALUES (?, ?, ?, ?, ?, ?)",
                (
                    source.id,
                    version,
                    json_text(rule),
                    json_text(report),
                    parent,
                    "validated" if report["passed"] else "rejected",
                ),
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
        if not row:
            raise ChironError("NOT_FOUND", "Rule version not found")
        return dict(row) | {
            "config": json.loads(row["config"]),
            "report": json.loads(row["report"]),
        }

    def activate_rule(self, source_id: str, version: str, *, frozen: bool = False) -> dict:
        if frozen:
            raise ChironError("FROZEN", "Rule changes are disabled in freeze mode")
        with self.db.transaction(write=True) as connection:
            row = connection.execute(
                "SELECT state FROM rules WHERE source_id=? AND version=?",
                (source_id, version),
            ).fetchone()
            if not row or row["state"] != "validated":
                raise ChironError("RULE_UNVALIDATED", "Only independently validated rules may run")
            connection.execute(
                "INSERT INTO active_rules VALUES (?, ?) ON CONFLICT(source_id) DO UPDATE "
                "SET version=excluded.version",
                (source_id, version),
            )
        return self.rule(source_id)
