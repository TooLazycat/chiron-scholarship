import base64
import copy
import unittest

from benchmarks.scholarship import rc6_score

URL = "https://example.edu/notice/score"
ATTACHMENT = URL + "/document.txt"
QUOTE = "지원 자격: 재학생"
CAPTURE = {
    "cases": [
        {
            "id": "score",
            "official_url": URL,
            "title": "공고",
            "body": "[합성] 공고\n" + QUOTE,
            "attachments": [
                {
                    "url": ATTACHMENT,
                    "filename": "document.txt",
                    "bytes_b64": base64.b64encode((QUOTE + "\n").encode()).decode(),
                }
            ],
        }
    ],
    "synthetic_profiles": {p: {} for p in ("yes", "no", "unknown", "conflict", "na")},
}
TRUTH = {
    "schema": "chiron.scholarship-gold/1",
    "partition": "synthetic",
    "cases": [
        {
            "id": "score",
            "official_url": URL,
            "fields": {
                "eligibility": {"value": "재학생", "quote": QUOTE, "locator": "text line 2"},
                "support_amount": None,
                "requirements_complete": {"value": False, "quote": QUOTE, "locator": "text line 2"},
            },
            "decisions": dict(
                zip(
                    ("yes", "no", "unknown", "conflict", "na"),
                    (
                        "ELIGIBLE",
                        "INELIGIBLE",
                        "NEEDS_VERIFICATION",
                        "CONFLICTING_EVIDENCE",
                        "NOT_APPLICABLE",
                    ),
                    strict=True,
                )
            ),
        }
    ],
}


def prediction(**kwargs):
    return {
        "records": {
            "score": {
                "official_url": URL,
                "fields": {
                    "eligibility": {**TRUTH["cases"][0]["fields"]["eligibility"], "url": URL}
                },
                "decisions": TRUTH["cases"][0]["decisions"].copy(),
                "requirements_complete": False,
                **kwargs,
            }
        }
    }


class FrozenScoreTests(unittest.TestCase):
    def assert_rate(self, result, name, numerator, denominator):
        self.assertEqual(
            result[name],
            {
                "numerator": numerator,
                "denominator": denominator,
                "value": numerator / denominator if denominator else None,
            },
        )

    def test_cohort_includes_unknown_and_na_and_counts_missing_separately(self):
        pred = prediction(
            decisions={
                "yes": "INELIGIBLE",
                "no": "NEEDS_VERIFICATION",
                "unknown": "ELIGIBLE",
                "na": "INELIGIBLE",
            },
            requirements_complete=None,
        )
        metrics = rc6_score.score(pred, CAPTURE, TRUTH)
        for name, counts in {
            "false_eligible": (1, 4),
            "false_ineligible": (2, 4),
            "abstention": (1, 5),
            "missing_decisions": (1, 5),
            "eligible_recall": (0, 1),
            "decision_accuracy": (0, 5),
            "completeness_accuracy": (0, 1),
            "completeness_provided": (0, 1),
            "false_complete": (0, 1),
        }.items():
            self.assert_rate(metrics, name, *counts)
        missing = rc6_score.score({"records": {}}, CAPTURE, TRUTH)
        self.assert_rate(missing, "missing_decisions", 5, 5)
        self.assert_rate(missing, "completeness_accuracy", 0, 1)
        self.assert_rate(missing, "source_quote_locator_coverage", 0, 1)
        self.assert_rate(missing, "source_quote_locator_precision", 0, 0)

    def test_source_match_requires_frozen_document_location_and_literal_quote(self):
        pred = prediction()
        self.assert_rate(
            rc6_score.score(pred, CAPTURE, TRUTH), "source_quote_locator_precision", 1, 1
        )
        # Same words appear in a separate attachment, but the gold points to the body.
        row = pred["records"]["score"]["fields"]["eligibility"]
        row["url"] = ATTACHMENT
        self.assert_rate(
            rc6_score.score(pred, CAPTURE, TRUTH), "source_quote_locator_precision", 0, 1
        )
        row["url"] = URL
        gold = copy.deepcopy(TRUTH)
        gold["cases"][0]["fields"]["eligibility"]["quote"] = row["quote"] = "실재하지 않는 구절"
        self.assert_rate(
            rc6_score.score(pred, CAPTURE, gold), "source_quote_locator_coverage", 0, 1
        )
        gold = copy.deepcopy(TRUTH)
        row.update(quote=QUOTE, url=ATTACHMENT, locator="text line 1")
        gold["cases"][0]["fields"]["eligibility"].update(
            attachment="document.txt", locator="text line 1"
        )
        self.assert_rate(
            rc6_score.score(pred, CAPTURE, gold), "source_quote_locator_coverage", 1, 1
        )
        row["locator"] = "text line 2"
        self.assert_rate(
            rc6_score.score(pred, CAPTURE, gold), "source_quote_locator_precision", 0, 1
        )

    def test_completeness_is_independent_of_tree_and_declared_field_evidence(self):
        pred = prediction(requirements_complete=True)
        pred["records"]["score"]["fields"]["support_amount"] = {"value": "10만원"}
        metrics = rc6_score.score(pred, CAPTURE, TRUTH)
        self.assert_rate(metrics, "false_complete", 1, 1)
        self.assert_rate(metrics, "source_quote_locator_precision", 1, 2)
        self.assert_rate(metrics, "source_quote_locator_coverage", 1, 1)
        gold = copy.deepcopy(TRUTH)
        del gold["cases"][0]["fields"]["requirements_complete"]
        self.assert_rate(rc6_score.score(pred, CAPTURE, gold), "completeness_accuracy", 0, 0)
        self.assert_rate(
            rc6_score.score(pred, CAPTURE, gold), "completeness_annotation_coverage", 0, 1
        )
        with self.assertRaises(ValueError):
            rc6_score.score(prediction(requirements_complete=0), CAPTURE, TRUTH)
        with self.assertRaises(ValueError):
            rc6_score.score(prediction(decisions={"new": "ELIGIBLE"}), CAPTURE, TRUTH)

    def test_rule_only_or_simulated_arms_do_not_count_as_model_measurements(self):
        self.assertEqual(
            rc6_score.arm_status("D", "no_supplement_requested", "independent"),
            "RULES_ONLY_NO_REQUEST",
        )
        self.assertEqual(rc6_score.arm_status("C", "host_model", "independent"), "MEASURED")
        self.assertEqual(rc6_score.arm_status("D", "synthetic_response", "synthetic"), "SIMULATED")
        for arm, provenance in (
            ("C", "synthetic_response"),
            ("C", "no_supplement_requested"),
            ("A", "host_model"),
        ):
            with self.assertRaises(ValueError):
                rc6_score.arm_status(arm, provenance, "independent")

    def test_custodian_requires_partition_and_exact_notice_profile_population(self):
        self.assertEqual(rc6_score.validate_reference(CAPTURE, TRUTH, "synthetic")["ELIGIBLE"], 1)
        for kind in ("partition", "identity", "profile", "coverage", "citation", "twenty"):
            g = copy.deepcopy(TRUTH)
            partition = "synthetic"
            if kind == "partition":
                partition = "development"
            elif kind == "identity":
                g["cases"][0]["official_url"] += "/copy"
            elif kind == "profile":
                del g["cases"][0]["decisions"]["na"]
            elif kind == "coverage":
                g["cases"][0]["fields"]["requirements_complete"]["value"] = "false"
            elif kind == "citation":
                g["cases"][0]["fields"]["requirements_complete"]["locator"] = "text line 999"
            else:
                partition = g["partition"] = "independent"
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                rc6_score.validate_reference(CAPTURE, g, partition)
