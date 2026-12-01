from chiron.core import ChironError
from chiron.scholarship_demo import seed_scholarship_demo

from .support import WorkspaceTest


class ApplicationProvenanceTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.token = self.chiron.memory.create_account()["token"]
        self.key = seed_scholarship_demo(self.chiron)["living"]
        self.title = "합성 연구"
        self.action = "자료를 확인했습니다."
        self.result = "보고서 12건을 냈습니다."

    def _import(self, source, field, value, quote):
        return self.chiron.memory.import_document(
            self.token,
            "portfolio",
            self.title,
            source,
            experiences=[
                {
                    "title": {"value": self.title, "quote": self.title},
                    "action": {"value": self.action, "quote": self.action},
                    field: {"value": value, "quote": quote},
                }
            ],
        )

    def test_document_checks_attribution_in_original_sentence_and_duplicate_spans(self):
        base = f"{self.title}\n{self.action}\n"
        for field in ("action", "individual_result"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "attribution"):
                self._import(base + "팀이 " + self.result, field, self.result, self.result)
        ambiguous = "제가 " + self.result + "\n팀이 " + self.result
        with self.assertRaisesRegex(ValueError, "attribution"):
            self._import(base + ambiguous, "individual_result", self.result, self.result)
        marked = "제가 " + self.result
        valid = self._import(
            base + "팀이 양식을 정했습니다. " + marked, "individual_result", marked, marked
        )
        self.assertEqual(valid["status"], "proposed")

    def test_numeric_value_and_quote_cannot_clip_units_or_decimal_precision(self):
        for source, value, quote in (
            ("증가폭 3%p", "증가폭 3%", "증가폭 3%"),
            ("증가폭 3%p", "증가폭 3%", "증가폭 3%p"),
            ("평균 3.25점", "평균 3", "평균 3.25점"),
            ("장비 12개", "2개", "장비 12개"),
        ):
            with (
                self.subTest(value=value, quote=quote),
                self.assertRaisesRegex(ValueError, "traced"),
            ):
                self._import(f"{self.title}\n{self.action}\n{source}", "team_result", value, quote)

    def test_line_reviews_bind_numbers_and_ownership_to_a_versioned_fact(self):
        fields = {
            "title": self.title,
            "action": self.action,
            "context": "팀이 출품할 자료를 정리하는 기간이었습니다.",
            "team_result": "팀이 " + self.result,
            "status": "user_confirmed",
        }
        exp = self.chiron.memory.put_experience(self.token, fields)
        context = self.chiron.application_context(self.token, self.key, experience_ids=[exp["id"]])
        self.assertEqual(
            {fact["field"]: fact["ownership"] for fact in context["facts"]},
            {"context": "context", "action": "individual", "team_result": "team"},
        )
        wrong = self.chiron.review_application(
            self.token,
            self.key,
            self.action + "\n제가 신청서 12건을 승인했습니다.",
            question_id="study",
            save=True,
        )
        self.assertFalse(wrong["saved"])
        self.assertEqual(wrong["unverified_numbers"], ["12건"])
        self.assertEqual(
            wrong["claim_reviews"][0],
            {
                "line": 1,
                "status": "matched",
                "fact_id": f"{exp['id']}@1:action",
                "source_version": 1,
                "field": "action",
            },
        )
        self.assertIsNone(wrong["claim_reviews"][1]["fact_id"])
        unlabeled = self.chiron.review_application(
            self.token, self.key, self.action + "\n" + fields["team_result"], question_id="study"
        )
        self.assertEqual(unlabeled["uncovered_lines"][0]["reason"], "team_attribution_required")
        saved = self.chiron.review_application(
            self.token, self.key, self.action, question_id="study", save=True
        )
        self.chiron.memory.put_experience(
            self.token,
            fields | {"action": "자료를 다시 확인했습니다."},
            key=exp["id"],
            expected_version=1,
        )
        with self.assertRaisesRegex(ChironError, "current evidence"):
            self.chiron.approve_draft(self.token, self.key, saved["id"])

    def test_pre_rc3_saved_claims_remain_verifiable_and_edits_are_conserved(self):
        self.chiron.memory.put_experience(
            self.token,
            {
                "title": self.title,
                "action": self.action,
                "status": "user_confirmed",
            },
        )
        result = self.chiron.review_application(
            self.token, self.key, self.action, question_id="study"
        )
        for version in (2, True):
            with (
                self.subTest(version=version),
                self.assertRaisesRegex(ChironError, "lack confirmed"),
            ):
                self.chiron.memory.save_draft(
                    self.token,
                    self.key,
                    result | {"claims": [result["claims"][0] | {"source_version": version}]},
                )
        legacy = {key: val for key, val in result.items() if key not in {"claim_reviews", "saved"}}
        legacy["claims"] = [
            {key: val for key, val in claim.items() if key != "source_version"}
            for claim in legacy["claims"]
        ]
        saved = self.chiron.memory.save_draft(self.token, self.key, legacy)
        self.assertEqual(
            self.chiron.approve_draft(self.token, self.key, saved["id"])["text"], self.action
        )
        edit = "자료를 함께 검토했습니다."
        reviewed = self.chiron.review_application(self.token, self.key, edit, revises=saved["id"])
        self.assertEqual(reviewed["text"], edit)
        self.assertFalse(reviewed["saved"])
