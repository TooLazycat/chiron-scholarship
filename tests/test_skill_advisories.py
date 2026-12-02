import json
from unittest.mock import patch

from chiron import skill_monitor
from chiron.cli import execute, parser
from chiron.core import ChironError, Health, Scan
from chiron.skill_advisories import DATABASE
from chiron.skill_registry import inspect_skill, review_skill

from .support import BASE_TIME, WorkspaceTest, source
from .test_skill_v02 import CATALOG


class AdvisoryTests(WorkspaceTest):
    def apply(self, revision, outcome, previous=None):
        report = {
            "database": DATABASE,
            "revision": revision,
            "packages": [
                {
                    "name": "pypdf",
                    "version": "7.2.0",
                    "directory_present": True,
                    "records": {"PYSEC-2099-1": outcome},
                }
            ],
        }
        file = self.location / "review.json"
        file.write_text(json.dumps(report))
        args = [
            "--data-dir",
            str(self.location),
            "skill-advisory",
            "pypdf",
            str(file),
            "--registry",
            str(CATALOG),
        ]
        if previous:
            args.extend(["--previous", previous])
        return execute(parser().parse_args(args))

    def test_snapshot_cache_replacement_and_explicit_reapproval(self):
        self.store.apply(
            [
                Scan(
                    source(),
                    Health.PARTIAL,
                    BASE_TIME,
                    failure_code="ATTACHMENT_FAILED",
                    mode="fixture",
                )
            ]
        )

        def monitor():
            return skill_monitor.monitor_skills(CATALOG, self.store.db, mode="fixture")

        result = {"results": [{"status": "NO_MEASURED_GAIN"}]}
        with patch.object(skill_monitor, "evaluate_candidates", return_value=result) as probe:
            self.assertEqual(monitor()["runs"][0]["state"], "FINISHED")
            self.assertEqual(monitor()["runs"][0]["state"], "CACHED")
            self.apply("a" * 40, "OUTSIDE_RANGES")
            self.assertEqual(monitor()["runs"][0]["state"], "FINISHED")
            self.assertEqual(self.apply("a" * 40, "OUTSIDE_RANGES")["blockers"], [])
            self.assertEqual(monitor()["runs"][0]["state"], "CACHED")
            self.apply("b" * 40, "AFFECTED", "a" * 40)
            self.assertEqual(monitor()["runs"], [])
            with self.assertRaises(ChironError):
                self.apply("a" * 40, "OUTSIDE_RANGES", "b" * 40)
            options = dict(
                db=self.store.db,
                expected="DISABLED",
                target="REVIEWED",
                reason="operator review",
                evidence="tests/test_skill_advisories.py",
            )
            with self.assertRaises(ChironError):
                review_skill(CATALOG, "pypdf", **options)
            self.apply("c" * 40, "WITHDRAWN", "b" * 40)
            self.assertEqual(inspect_skill(CATALOG, "pypdf", db=self.store.db)["state"], "DISABLED")
            review_skill(CATALOG, "pypdf", **options)
            self.assertEqual(monitor()["runs"][0]["state"], "FINISHED")
            self.assertEqual(probe.call_count, 3)

    def test_changed_review_during_probe_supersedes_old_result(self):
        self.store.apply(
            [
                Scan(
                    source(),
                    Health.PARTIAL,
                    BASE_TIME,
                    failure_code="ATTACHMENT_FAILED",
                    mode="fixture",
                )
            ]
        )

        def changing(_):
            self.apply("f" * 40, "UNRESOLVED")
            return {"results": [{"status": "IMPROVED_ON_SAMPLE"}]}

        with patch.object(skill_monitor, "evaluate_candidates", side_effect=changing):
            run = skill_monitor.monitor_skills(CATALOG, self.store.db, mode="fixture")["runs"][0]
        self.assertEqual(run["state"], "SUPERSEDED")
        self.assertEqual(run["next_action"], "REVIEW_REQUIRED")
