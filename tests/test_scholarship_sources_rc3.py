import json
import tempfile
import unittest
from pathlib import Path

from chiron.core import canonical_url, digest
from chiron.opportunities import OpportunityStore
from scripts.prepare_scholarship_data import (
    DEVELOPMENT,
    OBSERVATIONS,
    import_official,
    overlap_report,
    validate_observations,
)


class DevelopmentObservationsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(DEVELOPMENT.read_text(encoding="utf-8"))

    def test_import_preserves_source_provenance_and_is_idempotent(self):
        original = json.loads(OBSERVATIONS.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            first = import_official(path, original)
            self.assertEqual(first["records"], 4)
            report = import_official(path, self.data)
            self.assertEqual(report, import_official(path, self.data))
            store = OpportunityStore(path, read_only=True)
            rows = store.search(limit=100)["items"]
            self.assertEqual(len(rows), len(self.data["notices"]) + first["records"])
            self.assertFalse((path / "private.sqlite3").exists())
            for source, scan in zip(self.data["notices"], report["scans"], strict=True):
                record = store.get(digest(canonical_url(source["url"]))[:32], history=True)
                self.assertEqual(len(record["versions"]), 1)
                self.assertFalse(record["freshness"]["current_recruitment_status_confirmed"])
                self.assertFalse(record["requirements_complete"])
                self.assertEqual(scan["stages"]["source_record_id"], source["id"])
                for key, value in source["fields"].items():
                    stored = record["evidence"][key]
                    self.assertEqual(stored["value"], value["value"])
                    self.assertEqual(stored["quote"], value["quote"])
                    self.assertEqual(
                        stored["content_sha256"], source["provenance"]["source_text_sha256"]
                    )
                    self.assertEqual(
                        stored["method"],
                        "reviewed-" + source["provenance"]["method"].replace("_", "-"),
                    )

    def test_duplicate_and_wrong_partition_refused(self):
        with self.assertRaises(ValueError):
            validate_observations(dict(self.data, partition="independent"))
        duplicate = dict(self.data["notices"][0], id="second-id")
        with self.assertRaises(ValueError):
            validate_observations(dict(self.data, notices=[self.data["notices"][0], duplicate]))
        with self.assertRaises(ValueError):
            validate_observations(
                dict(
                    self.data,
                    notices=[
                        dict(
                            duplicate,
                            provenance={**duplicate["provenance"], "representation": "raw-html"},
                        )
                    ],
                )
            )

    def test_overlap_checks_public_inventory_and_flags_mirrors_for_review(self):
        notice = self.data["notices"][0]
        public = {key: notice[key] for key in ("id", "url", "title")}
        partner = dict(public, id="partner-1", url="https://example.org/other")
        result = overlap_report([public, partner], [notice])
        self.assertEqual(
            result["matches"][0]["reasons"], ["official_url", "id", "similar_title_review"]
        )
        self.assertEqual(result["matches"][1]["reasons"], ["similar_title_review"])
        with self.assertRaises(ValueError):
            overlap_report([dict(public, decisions=[])], [notice])
