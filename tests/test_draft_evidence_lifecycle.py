"""Synthetic service scenarios for experience revisions after a draft has been approved."""

from chiron.core import ChironError
from chiron.scholarship_demo import seed_scholarship_demo

from .support import WorkspaceTest


class DraftEvidenceLifecycleTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.memory = self.chiron.memory
        self.key = seed_scholarship_demo(self.chiron)["living"]
        self.owner = self.memory.create_account()["token"]
        self.other = self.memory.create_account()["token"]
        self.values = {
            "title": "합성 파형 연구",
            "action": "합성 신호를 검토했습니다.",
            "team_result": "팀은 기록을 보관했습니다.",
            "status": "user_confirmed",
        }
        self.exp = self.memory.put_experience(self.owner, self.values)
        self.saved = self.chiron.prepare(
            self.owner, self.key, question_id="study", experience_ids=[self.exp["id"]]
        )
        self.approved = self.chiron.approve_draft(self.owner, self.key, self.saved["id"])

    def current(self):
        return self.chiron.application(self.owner, self.key)["application"]["drafts"][0]

    def test_current_approval_survives_unrelated_profile_and_other_account_changes(self):
        self.memory.put_profile(self.owner, {"major": "합성 전공"})
        self.memory.put_experience(self.owner, self.values | {"title": "별개 경험"})
        self.memory.put_experience(self.other, self.values | {"action": "다른 소유자의 행동"})
        draft = self.current()
        self.assertEqual(draft["review_status"], "approved")
        self.assertEqual(draft["evidence_review"], {"status": "current", "affected_claims": []})
        self.assertIsNone(self.chiron.application(self.other, self.key)["application"])
        self.assertEqual(self.memory.export(self.other)["applications"], [])

    def test_edit_marks_previous_approval_and_identifies_each_stale_claim(self):
        revised = self.values | {"action": "다른 합성 신호를 검토했습니다."}
        self.memory.put_experience(self.owner, revised, key=self.exp["id"], expected_version=1)
        draft = self.current()
        self.assertEqual(draft["review_status"], "needs_review")
        self.assertEqual(draft["recorded_review_status"], "approved")
        self.assertEqual(draft["reviewed_at"], self.approved["reviewed_at"])
        self.assertEqual(draft["text"], self.saved["text"])
        review = draft["evidence_review"]
        self.assertEqual(review["status"], "stale")
        self.assertEqual(
            {
                row["fact_id"]: (row["reason"], row["current_version"])
                for row in review["affected_claims"]
            },
            {claim["fact_id"]: ("revision_changed", 2) for claim in self.saved["claims"]},
        )
        self.assertEqual(self.memory.export(self.owner)["applications"][0]["drafts"][0], draft)
        with self.assertRaisesRegex(ChironError, "current evidence"):
            self.chiron.approve_draft(self.owner, self.key, draft["id"])
        new = self.chiron.review_application(
            self.owner, self.key, revised["action"], revises=draft["id"], save=True
        )
        self.assertTrue(new["saved"])
        self.assertEqual(new["claims"][0]["source_version"], 2)
        self.assertEqual(
            self.chiron.approve_draft(self.owner, self.key, new["id"])["review_status"], "approved"
        )

    def test_withdrawal_has_its_own_reason_and_reconfirmation_needs_a_new_draft(self):
        self.memory.put_experience(
            self.owner, self.values | {"status": "proposed"}, key=self.exp["id"], expected_version=1
        )
        draft = self.current()
        self.assertEqual(draft["review_status"], "needs_review")
        self.assertEqual(
            {c["reason"] for c in draft["evidence_review"]["affected_claims"]}, {"unconfirmed"}
        )
        with self.assertRaisesRegex(ChironError, "current evidence"):
            self.chiron.approve_draft(self.owner, self.key, draft["id"])
        self.memory.put_experience(self.owner, self.values, key=self.exp["id"], expected_version=2)
        self.assertEqual(self.current()["review_status"], "needs_review")
        fresh = self.chiron.prepare(
            self.owner, self.key, question_id="study", experience_ids=[self.exp["id"]]
        )
        self.assertEqual({c["source_version"] for c in fresh["claims"]}, {3})
        self.assertEqual(
            self.chiron.approve_draft(self.owner, self.key, fresh["id"])["review_status"],
            "approved",
        )

    def test_multi_experience_review_only_marks_claims_from_revised_source(self):
        second = self.memory.put_experience(
            self.owner, self.values | {"action": "기록을 합성했습니다."}
        )
        combined = self.chiron.review_application(
            self.owner,
            self.key,
            self.values["action"] + "\n" + second["action"],
            question_id="study",
            save=True,
        )
        self.assertTrue(combined["saved"])
        self.memory.put_experience(
            self.owner,
            self.values | {"action": "새 합성 행동"},
            key=self.exp["id"],
            expected_version=1,
        )
        drafts = self.chiron.application(self.owner, self.key)["application"]["drafts"]
        pending = next(d for d in drafts if d["id"] == combined["id"])
        self.assertEqual(pending["review_status"], "pending")
        self.assertEqual(
            [row["fact_id"] for row in pending["evidence_review"]["affected_claims"]],
            [combined["claims"][0]["fact_id"]],
        )

    def test_deleting_experience_removes_its_drafts_and_preserves_other_owner(self):
        other_exp = self.memory.put_experience(self.other, self.values)
        other_draft = self.chiron.prepare(
            self.other, self.key, question_id="study", experience_ids=[other_exp["id"]]
        )
        self.assertEqual(
            self.memory.delete_experience(self.owner, self.exp["id"])["drafts_removed"], 1
        )
        self.assertEqual(self.chiron.application(self.owner, self.key)["application"]["drafts"], [])
        self.assertEqual(
            self.chiron.approve_draft(self.other, self.key, other_draft["id"])["review_status"],
            "approved",
        )

    def test_legacy_claims_resolve_embedded_revision(self):
        legacy = dict(self.saved)
        legacy["id"] = "old-draft"
        legacy["claims"] = [
            {k: v for k, v in claim.items() if k != "source_version"} for claim in legacy["claims"]
        ]
        self.memory.save_draft(self.owner, self.key, legacy)
        self.assertEqual(
            self.chiron.approve_draft(self.owner, self.key, legacy["id"])["review_status"],
            "approved",
        )
        self.memory.put_experience(
            self.owner, self.values | {"title": "이름 변경"}, key=self.exp["id"], expected_version=1
        )
        records = self.chiron.application(self.owner, self.key)["application"]["drafts"]
        historical = next(d for d in records if d["id"] == legacy["id"])
        self.assertEqual(historical["review_status"], "needs_review")
        self.assertEqual(
            {c["reason"] for c in historical["evidence_review"]["affected_claims"]},
            {"revision_changed"},
        )


class CareerDocumentAnchorTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.memory = self.chiron.memory
        self.owner = self.memory.create_account()["token"]
        self.other = self.memory.create_account()["token"]
        self.fields = {
            "title": "합성 회로",
            "action": "신호를 확인했습니다.",
            "role": "합성 담당자",
        }
        self.source = "\n".join(self.fields.values()) + "\n원문 전용 표지"
        self.facts = {k: {"value": v, "quote": v} for k, v in self.fields.items()}
        proposed = self.memory.import_document(
            self.owner, "portfolio", "합성 자료", self.source, experiences=[self.facts]
        )
        self.doc = self.memory.confirm_document(
            self.owner, proposed["id"], expected_version=1, confirmed=True
        )
        self.exp_id = self.doc["approved"]["experiences"][0]["id"]

    def test_available_fields_point_to_historical_document_after_source_revision(self):
        second = self.memory.import_document(
            self.owner,
            "portfolio",
            "수정된 합성 자료",
            "다른 머리말\n" + self.source,
            experiences=[self.facts],
            document_id=self.doc["id"],
            expected_version=2,
        )
        self.assertEqual(second["version"], 3)
        link = self.memory.material_index(self.owner)["experience_links"][0]
        self.assertEqual(
            link["source_document"],
            {"id": self.doc["id"], "version": 2, "source_sha256": self.doc["source_sha256"]},
        )
        for field in ("action", "role"):
            span = link["facts"][field]["source_span"]
            self.assertEqual(self.source[span["start"] : span["end"]], self.fields[field])
            self.assertEqual(span["quote"], self.fields[field])
        self.assertNotIn("원문 전용 표지", str(link))

    def test_manual_changes_remove_only_unsupported_spans_and_foreign_reference_is_opaque(self):
        evidence_ref = f"career-doc:{self.doc['id']}@2#experience:1"
        edited = self.fields | {
            "action": "합성 자료를 수정했습니다.",
            "status": "user_confirmed",
            "evidence_ref": evidence_ref,
        }
        self.memory.put_experience(self.owner, edited, key=self.exp_id, expected_version=1)
        link = self.memory.material_index(self.owner)["experience_links"][0]
        self.assertNotIn("source_span", link["facts"]["action"])
        self.assertEqual(link["facts"]["role"]["source_span"]["quote"], self.fields["role"])
        # Same text and reference, but neither the other account nor another experience owns the binding.
        self.memory.put_experience(self.other, edited)
        impostor = self.memory.put_experience(self.owner, edited)
        for owner, identity in ((self.other, None), (self.owner, impostor["id"])):
            links = self.memory.material_index(owner)["experience_links"]
            row = next(r for r in links if identity is None or r["experience_id"] == identity)
            self.assertNotIn("source_document", row)
            self.assertFalse(any("source_span" in fact for fact in row["facts"].values()))
