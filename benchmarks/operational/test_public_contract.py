import copy
import unittest

from benchmarks.operational.public_contract import compare


class PublicContractTests(unittest.TestCase):
    def setUp(self):
        self.prior = {
            "records": {
                "sample": {
                    "canonical_url": "https://example.org/notice/1",
                    "official_url": None,
                    "evidence": {"title": {"value": "예시", "locator": "h1"}},
                    "versions": [{"version": 1, "fields": {"name": "예시"}}],
                }
            }
        }
        self.current = copy.deepcopy(self.prior)

    def test_additive_keys_do_not_erase_the_prior_contract(self):
        current = self.current["records"]["sample"]
        current["freshness"] = {"directly_observed": False}
        current["evidence"]["title"]["precision"] = "text"
        changes = compare(self.prior, self.current)
        self.assertEqual(
            changes["additive_key_counts"], {"freshness": 1, "evidence.title.precision": 1}
        )
        self.assertEqual(changes["whole_records_differ"], 1)
        self.assertFalse(any(changes["regressions"].values()))

    def test_changed_claim_and_ordered_history_do_fail_independently(self):
        current = self.current["records"]["sample"]
        current["evidence"]["title"]["value"] = "다른 값"
        current["versions"].clear()
        changes = compare(self.prior, self.current)["regressions"]
        self.assertEqual(changes["modified_preexisting_nonempty_evidence"], [["sample", "title"]])
        self.assertEqual(changes["lost_historical_versions"], [["sample", 0]])
        self.assertEqual(
            changes["modified_old_field_paths"]["sample"], ["evidence.title.value", "versions"]
        )


if __name__ == "__main__":
    unittest.main()
