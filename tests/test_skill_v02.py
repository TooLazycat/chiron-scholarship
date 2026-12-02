import json
import os
from dataclasses import dataclass
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from chiron.core import ChironError
from chiron.skill_discovery import GitHubRepositorySearch
from chiron.skill_registry import discover_skills, inspect_skill, read_registry, review_skill

from .support import WorkspaceTest

CATALOG = Path(__file__).resolve().parents[1] / "configs" / "skill_registry.json"


@dataclass
class Reply:
    url: str
    html: str
    media_type: str = "application/json"


class Directory:
    def __init__(self, payload, *, error=None):
        self.payload = payload
        self.error = error
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        if self.error:
            raise ChironError(self.error, "public fixture")
        return Reply(url, json.dumps(self.payload))


def repository(name):
    return {
        "full_name": name,
        "html_url": f"https://github.com/{name}",
        "private": False,
        "archived": False,
        "license": {"spdx_id": "BSD-2-Clause"},
    }


class DiscoveryTests(TestCase):
    def test_default_is_local_and_records_separate_verification_and_installation(self):
        with patch("chiron.skill_discovery.PublicHTTPS", side_effect=AssertionError):
            report = discover_skills(CATALOG, "ATTACHMENT_FAILED")
        self.assertFalse(report["remote"]["attempted"])
        self.assertEqual(report["installed_count"], 0)
        candidate = next(row for row in report["candidates"] if row["name"] == "pypdf")
        self.assertEqual(len(candidate["commit"]), 40)
        self.assertEqual(candidate["state"], "REVIEWED")
        self.assertTrue(candidate["needs_operator_review"])

    def test_unsupported_inputs_are_matched_to_appropriate_technology(self):
        cases = {
            "ATTACHMENT_OCR_REQUIRED": {"Tesseract"},
            "HWP_UNSUPPORTED": {"pyhwp"},
            "ATTACHMENT_UNSUPPORTED": {"pyhwp", "pypdf"},
        }
        for code, expected in cases.items():
            with self.subTest(code=code):
                result = discover_skills(CATALOG, code)
                self.assertEqual({item["name"] for item in result["candidates"]}, expected)

    def test_repository_search_is_bounded_omits_untrusted_content_and_deduplicates(self):
        payload = {
            "incomplete_results": True,
            "items": [
                repository("py-pdf/pypdf"),
                repository("Other/Reader")
                | {"description": "unused instructions", "install": "unused"},
                repository("Other/Reader"),
                repository("Expired/Repo") | {"archived": True},
                repository("Private/Repo") | {"private": True},
            ],
        }
        directory = Directory(payload)
        report = discover_skills(
            CATALOG, "ATTACHMENT_FAILED", github=True, provider=GitHubRepositorySearch(directory)
        )
        self.assertEqual(len(directory.urls), 1)
        url = urlsplit(directory.urls[0])
        self.assertEqual(
            (url.scheme, url.hostname, url.path),
            ("https", "api.github.com", "/search/repositories"),
        )
        self.assertEqual(
            parse_qs(url.query),
            {"q": ["pdf text extraction language:Python"], "per_page": ["5"], "page": ["1"]},
        )
        self.assertEqual(report["remote"]["status"], "PARTIAL")
        self.assertEqual([r["name"] for r in report["candidates"]], ["pypdf", "Other/Reader"])
        new = report["candidates"][-1]
        self.assertNotIn("description", new)
        self.assertNotIn("install", new)
        self.assertIsNone(new["version"])
        self.assertEqual(new["state"], "DISCOVERED")

    def test_evaluation_does_not_execute_provider_candidates_and_changed_installations(self):
        from chiron import skill_evaluation as ev

        row = next(
            r
            for r in discover_skills(CATALOG, "ATTACHMENT_FAILED")["candidates"]
            if r["name"] == "pypdf"
        )
        with patch.object(ev, "distribution", side_effect=AssertionError):
            self.assertEqual(
                ev._evaluate(dict(row, source="github"), "attachment-text")["status"],
                "NO_LOCAL_EVALUATOR",
            )
            self.assertEqual(
                ev._evaluate(dict(row, commit="0" * 40), "attachment-text")["status"],
                "REVISION_NOT_REVIEWED",
            )
        with (
            patch.object(ev, "distribution") as dist,
            patch.object(ev, "_package_tree", return_value="0" * 64),
            patch.object(ev, "_pdf_comparison", side_effect=AssertionError),
        ):
            dist.return_value.version = row["version"]
            dist.return_value.locate_file.return_value = "/tmp"
            self.assertEqual(ev._evaluate(row, "attachment-text")["status"], "ARTIFACT_MISMATCH")
        report = discover_skills(CATALOG, "ROBOTS_DISALLOWED", evaluate=True)
        self.assertEqual(report["evaluation"]["results"], [])
        self.assertEqual(report["installed_count"], 0)

    def test_recommended_research_candidates_have_pins_and_replacement_paths(self):
        names = {
            "Scrapling",
            "Scrapy",
            "trafilatura",
            "Docling",
            "playwright",
            "kiwipiepy",
            "FlagEmbedding",
            "Tesseract",
            "pyhwp",
        }
        rows = {r["name"]: r for r in read_registry(CATALOG)}
        self.assertTrue(names <= rows.keys())
        research = json.loads(
            (
                CATALOG.parents[1] / "verification/prebuilder-oss/catalog/candidates.json"
            ).read_bytes()
        )
        by_id = {r["id"]: r for r in research["candidates"]}
        for name in names:
            with self.subTest(name=name):
                row = rows[name]
                entry = by_id[name.casefold()]
                self.assertEqual(
                    (row["version"], row["commit"], row["license"]),
                    (entry["version"], entry["commit"], entry["license"]),
                )
                self.assertTrue(
                    set(row["artifact_sha256s"])
                    <= {a["sha256"] for a in entry["release_artifacts"]}
                )
                self.assertEqual(len(row["commit"]), 40)
                self.assertTrue(
                    row["artifact_sha256s"] and row["verification_sources"] and row["replacement"]
                )
                self.assertTrue(
                    all((CATALOG.parents[1] / ref).is_file() for ref in row["experiment_records"])
                )
                self.assertNotEqual(inspect_skill(CATALOG, name)["state"], "ACTIVE")

    def test_local_recommendations_survive_failed_provider(self):
        for directory, code in [
            (Directory({}, error="ROBOTS_UNVERIFIED"), "ROBOTS_UNVERIFIED"),
            (Directory({"items": [], "incomplete_results": "unknown"}), "INVALID_RESPONSE"),
        ]:
            with self.subTest(code=code):
                result = discover_skills(
                    CATALOG,
                    "PAGINATION_FAILED",
                    github=True,
                    provider=GitHubRepositorySearch(directory),
                )
                self.assertEqual(result["remote"]["status"], "FAILED")
                self.assertEqual(result["remote"]["error_code"], code)
                self.assertIn("Scrapy", [r["name"] for r in result["candidates"]])

    def test_policy_failures_and_unknown_inputs_never_trigger_remote_requests(self):
        directory = Directory({})
        provider = GitHubRepositorySearch(directory)
        for code in ("ROBOTS_DISALLOWED", "CAPTCHA", "LOGIN_REQUIRED", "RATE_LIMITED"):
            self.assertEqual(
                discover_skills(CATALOG, code, github=True, provider=provider)["remote"]["status"],
                "INTERNAL_ACTION",
            )
        with self.assertRaises(ValueError):
            discover_skills(
                CATALOG, "example of private profile text", github=True, provider=provider
            )
        self.assertEqual(directory.urls, [])

    def test_unverified_origin_or_license_is_not_trusted(self):
        directory = Directory(
            {
                "incomplete_results": False,
                "items": [
                    repository("Other/Mismatch") | {"html_url": "https://www.example.org/"},
                    repository("Other/Candidate") | {"license": {"spdx_id": "NOASSERTION"}},
                ],
            }
        )
        report = discover_skills(
            CATALOG, "ATTACHMENT_FAILED", github=True, provider=GitHubRepositorySearch(directory)
        )
        self.assertEqual([r["name"] for r in report["candidates"]], ["pypdf", "Other/Candidate"])
        self.assertIsNone(report["candidates"][-1]["license"])


class GovernanceTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.path = self.location / "registry.json"
        self.rows = read_registry(CATALOG)
        self.path.write_text(json.dumps(self.rows), encoding="utf-8")

    def review(self, name, expected, target, reason="reviewed", comparison=None):
        return review_skill(
            self.path,
            name,
            db=self.store.db,
            expected=expected,
            target=target,
            reason=reason,
            comparison=comparison,
            evidence="tests/test_skill_v02.py",
            frozen=False,
        )

    def comparison(self, name, **changes):
        row = inspect_skill(self.path, name)
        return (
            dict(
                revision_key=row["revision_key"],
                artifact_sha256=row["artifact_sha256s"][0],
                metric="Recall@5",
                direction="higher",
                panel_sha256="1" * 64,
                new_panel_sha256="2" * 64,
                baseline=0.2,
                candidate=0.4,
                samples=5,
                new_baseline=0.7,
                new_candidate=0.8,
                new_samples=10,
                regressions_passed=True,
                security_review_passed=True,
            )
            | changes
        )

    def test_compatibility_and_revision_scoped_decisions(self):
        self.assertEqual(
            next(r for r in read_registry(self.path) if r["name"] == "Scrapy")["state"], "candidate"
        )
        event = self.review("Scrapy", "DISCOVERED", "REVIEWED")
        self.assertEqual(self.review("Scrapy", "DISCOVERED", "REVIEWED")["id"], event["id"])
        receipt = self.comparison("Scrapy")
        assessed = self.review("Scrapy", "REVIEWED", "EVALUATED", comparison=receipt)
        self.assertEqual(
            self.review("Scrapy", "REVIEWED", "EVALUATED", comparison=receipt)["id"], assessed["id"]
        )
        for expected, target in (
            ("EVALUATED", "APPROVED"),
            ("APPROVED", "TESTED"),
            ("TESTED", "ACTIVE"),
            ("ACTIVE", "DISABLED"),
        ):
            self.review("Scrapy", expected, target)
        found = inspect_skill(self.path, "scrapy", db=self.store.db)
        self.assertEqual(found["state"], "DISABLED")
        self.assertEqual(len(found["recent_reviews"]), 6)
        self.assertEqual(
            discover_skills(self.path, "PAGINATION_FAILED", db=self.store.db)["candidates"], []
        )
        row = next(r for r in self.rows if r["name"] == "Scrapy")
        row["permissions"].append("new fixture permission")
        self.path.write_text(json.dumps(self.rows), encoding="utf-8")
        modified = inspect_skill(self.path, "Scrapy", db=self.store.db)
        self.assertEqual(modified["state"], "DISCOVERED")
        self.assertNotEqual(found["revision_key"], modified["revision_key"])
        self.assertEqual(len(modified["recent_reviews"]), 6)

    def test_review_requires_evidence_correct_state_and_operator_records(self):
        with self.assertRaises(ChironError) as ctx:
            self.review("im-poet", "DISCOVERED", "ACTIVE")
        self.assertEqual(ctx.exception.code, "SKILL_TRANSITION")
        self.review("im-poet", "DISCOVERED", "REVIEWED")
        with self.assertRaises(ChironError) as ctx:
            self.review("im-poet", "REVIEWED", "APPROVED")
        self.assertEqual(ctx.exception.code, "SKILL_TRANSITION")
        with self.assertRaises(ChironError) as ctx:
            self.review("im-poet", "DISCOVERED", "REJECTED", "stale decision")
        self.assertEqual(ctx.exception.code, "SKILL_CONFLICT")
        with self.assertRaises(ValueError):
            review_skill(
                self.path,
                "im-poet",
                db=self.store.db,
                expected="REVIEWED",
                target="REJECTED",
                reason="missing evidence",
                evidence="../../local-artifact",
            )

    def test_cli_compares_then_approves_and_public_backup_restores_the_evidence(self):
        from chiron.cli import execute, parser
        from chiron.infrastructure import Database
        from chiron.operations import backup, restore_backup

        receipt = self.comparison("pypdf")
        path = self.location / "receipt.json"
        path.write_text(json.dumps(receipt))
        args = [
            "--data-dir",
            str(self.location),
            "skill-review",
            "pypdf",
            "--registry",
            str(self.path),
            "--expected-revision",
            receipt["revision_key"],
            "--reason",
            "synthetic test",
            "--evidence",
            "tests/test_skill_v02.py",
        ]
        for expected, target in (
            ("REVIEWED", "EVALUATED"),
            ("EVALUATED", "APPROVED"),
            ("APPROVED", "ACTIVE"),
        ):
            options = args + ["--expected", expected, "--target", target]
            if target == "EVALUATED":
                options += ["--comparison", str(path)]
            event = execute(parser().parse_args(options))
            self.assertEqual(event["state"], target)
        backup(self.location, self.location / "backup")
        restore_backup(self.location / "backup", self.location / "restored")
        copied = Database(self.location / "restored", "public")
        state = inspect_skill(self.path, "pypdf", db=copied)
        self.assertEqual(state["state"], "ACTIVE")
        self.assertTrue(state["recent_reviews"][-1]["comparison"]["qualifies"])
        self.assertFalse((self.location / "restored" / "private.sqlite3").exists())

    def test_evaluation_cannot_promote_unchanged_or_unsafe_results(self):
        for changes in (
            {"new_candidate": 0.7},
            {"security_review_passed": False},
            {"regressions_passed": False},
            {"candidate": 0.2},
        ):
            with self.subTest(changes=changes):
                self.review(
                    "pypdf", "REVIEWED", "EVALUATED", comparison=self.comparison("pypdf", **changes)
                )
                self.assertFalse(
                    inspect_skill(self.path, "pypdf", db=self.store.db)["recent_reviews"][0][
                        "comparison"
                    ]["qualifies"]
                )
                with self.assertRaises(ChironError) as err:
                    self.review("pypdf", "EVALUATED", "APPROVED")
                self.assertEqual(err.exception.code, "SKILL_EVIDENCE_REQUIRED")
                self.review("pypdf", "EVALUATED", "REVIEWED")

    def test_stale_fingerprint_receipt_and_reused_panel_rejected(self):
        for changes, error in (
            ({"artifact_sha256": "9" * 64}, ChironError),
            ({"revision_key": "old"}, ChironError),
            ({"panel_sha256": "2" * 64}, ValueError),
            ({"new_samples": False}, ValueError),
            ({"candidate": float("nan")}, ValueError),
        ):
            with self.subTest(changes=changes), self.assertRaises(error):
                self.review(
                    "pypdf", "REVIEWED", "EVALUATED", comparison=self.comparison("pypdf", **changes)
                )
        self.assertEqual(inspect_skill(self.path, "pypdf", db=self.store.db)["state"], "REVIEWED")

    def test_upgrade_keeps_decisions_and_requires_new_evidence_for_activation(self):
        from chiron import infrastructure
        from chiron.infrastructure import Database

        old_dir = self.location / "old-public"
        old_files = infrastructure._migration_files("public")[:7]
        with patch.object(infrastructure, "_migration_files", return_value=old_files):
            self.store.db = Database(old_dir, "public")
        row = inspect_skill(self.path, "Scrapy")
        with self.store.db.transaction(write=True) as c:
            c.execute(
                "INSERT INTO skill_reviews(name,revision_key,previous,state,reason,evidence,reviewed_at) VALUES(?,?,?,?,?,?,?)",
                (
                    "Scrapy",
                    row["revision_key"],
                    "APPROVED",
                    "TESTED",
                    "operator benchmark",
                    "tests/example.json",
                    "2026-01-01",
                ),
            )
        self.store.db = Database(old_dir, "public")
        old = inspect_skill(self.path, "Scrapy", db=self.store.db)
        self.assertEqual(old["state"], "TESTED")
        self.assertIsNone(old["recent_reviews"][0]["comparison"])
        with self.assertRaises(ChironError) as err:
            self.review("Scrapy", "TESTED", "ACTIVE")
        self.assertEqual(err.exception.code, "SKILL_EVIDENCE_REQUIRED")
        self.review("Scrapy", "TESTED", "EVALUATED", comparison=self.comparison("Scrapy"))
        self.review("Scrapy", "EVALUATED", "APPROVED")
        self.review("Scrapy", "APPROVED", "ACTIVE")

    def test_catalog_label_cannot_activate_unreviewed_software(self):
        row = next(r for r in self.rows if r["name"] == "Scrapy")
        row["state"] = "ACTIVE"
        self.path.write_text(json.dumps(self.rows), encoding="utf-8")
        for db in (None, self.store.db):
            state = inspect_skill(self.path, "Scrapy", db=db)
            self.assertEqual((state["catalog_state"], state["state"]), ("ACTIVE", "DISCOVERED"))
            self.assertTrue(
                discover_skills(self.path, "PAGINATION_FAILED", db=db)["candidates"][0][
                    "needs_operator_review"
                ]
            )
        self.assertEqual(inspect_skill(self.path, "MCP Python SDK")["state"], "ACTIVE")

    def test_freeze_preserves_reading_and_remote_cannot_resurface_rejection(self):
        self.review("pypdf", "REVIEWED", "REJECTED")
        directory = Directory({"incomplete_results": False, "items": [repository("py-pdf/pypdf")]})
        result = discover_skills(
            self.path,
            "ATTACHMENT_FAILED",
            github=True,
            provider=GitHubRepositorySearch(directory),
            db=self.store.db,
        )
        self.assertEqual(result["candidates"], [])
        with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}):
            with self.assertRaises(ChironError) as ctx:
                self.review("pypdf", "REJECTED", "REVIEWED")
            self.assertEqual(ctx.exception.code, "FROZEN")
            self.assertEqual(
                inspect_skill(self.path, "pypdf", db=self.store.db)["state"], "REJECTED"
            )

    def test_observed_revision_and_public_evidence_permalink(self):
        current = inspect_skill(self.path, "Scrapy", db=self.store.db)
        options = {
            "db": self.store.db,
            "expected": "DISCOVERED",
            "target": "REVIEWED",
            "reason": "fixture release review",
            "evidence": "https://public.example.org/review?id=42",
        }
        with self.assertRaises(ChironError) as ctx:
            review_skill(self.path, "Scrapy", **options, expected_revision="stale")
        self.assertEqual(ctx.exception.code, "SKILL_CONFLICT")
        with self.assertRaises(ValueError):
            review_skill(
                self.path,
                "Scrapy",
                **{**options, "evidence": "https://public.example.org/review?access_token=fixture"},
            )
        accepted = review_skill(
            self.path, "Scrapy", **options, expected_revision=current["revision_key"]
        )
        self.assertEqual(accepted["evidence"], options["evidence"])

    def test_registry_rejects_an_executable_field(self):
        self.rows[0]["command"] = "unused"
        self.path.write_text(json.dumps(self.rows), encoding="utf-8")
        with self.assertRaises(ValueError):
            read_registry(self.path)
