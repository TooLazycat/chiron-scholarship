"""Exercise the normal scheduler with a verified pre-drift observation of the same notice."""

import json
import tempfile
import unittest
from html import escape
from pathlib import Path

from chiron.collection_jobs import CollectionJobs
from chiron.collectors.discovery import auto_develop
from chiron.collectors.runtime import run_collection
from chiron.core import Source
from chiron.engine_demo import HOME, LISTING, TITLES, _bundle
from chiron.opportunities import OpportunityStore

PANEL = (
    Path(__file__).resolve().parents[1] / "verification/033/collection/repair-deadlines/panel.json"
)
DETAIL = HOME + "new/view?articleId=201"


def capture_with_deadline(value):
    capture = _bundle(changed=True)
    lines = value if isinstance(value, list) else ([] if value is None else ["접수 마감: " + value])
    field = "".join(f"<p>{escape(line)}</p>" for line in lines)
    capture.pages[DETAIL] = (
        f"<article><h1>{TITLES[0]}</h1><p>지원 자격: 재학생</p>{field}</article>"
    )
    return capture


def exercise(case):
    with tempfile.TemporaryDirectory() as folder:
        store = OpportunityStore(Path(folder))
        source = Source("test:drift", "합성대학", "university", LISTING, "board-rule", "test", True)
        at = 1_800_000_000
        queue = CollectionJobs(store, clock=lambda: at)
        base = auto_develop(store, source, _bundle(), mode="fixture")
        original = next(row["version"] for row in base["attempts"] if row["passed"])
        store.activate_rule(source.id, original)
        prior = capture_with_deadline(case["prior"])
        validated = auto_develop(store, source, prior, mode="fixture")
        rule = next(row["rule"] for row in validated["attempts"] if row["passed"])
        scan, _ = run_collection(source, rule, prior, max_pages=2, max_details=2, mode="fixture")
        record = next(r for r in scan.records if r.url == DETAIL)
        previous_fields = {
            field: value.value
            for field, value in record.evidence.items()
            if field in {"deadline_at", "deadline_mode", "application_schedule"}
            and value.status == "VERIFIED"
        }
        store.apply([scan])
        queue.schedule(
            source.id,
            mode="fixture",
            max_pages=2,
            max_details=2,
            repair_policy="activate_validated",
        )
        incident = queue.run_one(mode="fixture", fetcher_factory=lambda _: prior)["repair"]
        if incident["state"] != "activated":
            raise ValueError("Missing validated listing repair before the detail probe")
        at += 2
        after = capture_with_deadline(case["next"])
        queue.run_one(mode="fixture", fetcher_factory=lambda _: after)
        event = queue.status(source.id)["repairs"][0]
        followup = event["report"]["followup"]
        return {
            "id": case["id"],
            "prior_verified": previous_fields,
            "followup": event["followup_state"],
            "reason": followup["code"],
            "lost_fields": followup["unconfirmed_prior_fields"],
            "restored": store.rule(source.id)["version"] == original,
            "candidate_retained": bool(store.rule(source.id, incident["candidate_version"])),
        }


class DeadlineRepairTests(unittest.TestCase):
    def test_loss_and_explicit_replacements_on_activated_rules(self):
        for case in json.loads(PANEL.read_bytes()):
            with self.subTest(case=case["id"]):
                result = exercise(case)
                self.assertEqual(bool(result["prior_verified"]), bool(case["prior"]))
                self.assertEqual(result["restored"], case["restored"])
                self.assertEqual(
                    result["followup"], "failed" if case["restored"] else "recollected"
                )
                self.assertEqual(
                    result["reason"], "FOLLOWUP_FIELDS_UNCONFIRMED" if case["restored"] else None
                )
                self.assertEqual(sum(result["lost_fields"].values()), int(case["restored"]))
                self.assertTrue(result["candidate_retained"])


if __name__ == "__main__":
    print(json.dumps([exercise(case) for case in json.loads(PANEL.read_bytes())], indent=2))
