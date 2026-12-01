from unittest.mock import patch

from chiron.career_memory import LinkedCareerAccount
from chiron.core import ChironError
from chiron.scholarship import assess_support
from chiron.scholarship_demo import CLOCK, FINANCIAL, PROFILE, seed_scholarship_demo

from .support import WorkspaceTest


class DecisionRetrievalTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.owner = self.chiron.memory.create_account()
        self.token = self.owner["token"]
        self.chiron.memory.put_financial_context(
            self.token, FINANCIAL, confirmed=True, expected_version=0, profile_patch=PROFILE
        )
        self.keys = seed_scholarship_demo(self.chiron)

    def test_ineligible_is_excluded_even_when_funding_type_is_ambiguous(self):
        opportunity = self.store.get(self.keys["living"]) | {
            "title": "학자금 대출 및 생활비 지원금"
        }
        result = assess_support(opportunity, {"enrollment": "graduated"}, CLOCK)
        self.assertEqual(result["decision"], "INELIGIBLE")
        self.assertEqual(result["financial"]["classification"]["status"], "needs_verification")
        self.assertEqual(result["group"], "excluded")

    def test_decision_and_funding_search_only_read_the_authorized_profile(self):
        grant_file = self.location / "readonly.token"
        self.chiron.memory.grant_client(self.token, "review", "read_only", grant_file)
        delegated = grant_file.read_text().strip()
        with patch.object(
            self.chiron.memory,
            "_experiences",
            side_effect=AssertionError("unnecessary experience retrieval"),
        ):
            decision = self.chiron.verify_eligibility(delegated, self.keys["living"], clock=CLOCK)
            self.assertEqual(decision["eligibility"]["decision"], "ELIGIBLE")
            found = self.chiron.scholarships(delegated, clock=CLOCK)
            self.assertIn(self.keys["living"], [row["id"] for row in found["eligible"]])
        self.chiron.memory.revoke_client(self.token, "review")
        with self.assertRaises(ChironError):
            self.chiron.verify_eligibility(delegated, self.keys["living"], clock=CLOCK)

    def test_remote_principal_cannot_read_financial_context(self):
        remote = LinkedCareerAccount(self.owner["account_id"])
        self.assertNotIn("financial_context", self.chiron.memory.profile(remote)["profile"])
        report = self.chiron.verify_eligibility(remote, self.keys["living"], clock=CLOCK)
        self.assertEqual(report["eligibility"]["decision"], "NEEDS_VERIFICATION")
