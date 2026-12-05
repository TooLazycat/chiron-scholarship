from copy import deepcopy
from datetime import UTC, datetime

from chiron.collectors.extraction import extract_detail
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal
from chiron.notice_semantics import condition_rule
from chiron.readiness import assess_readiness, source_revision

from .support import WorkspaceTest, notice, scan, source

CLOCK = datetime(2030, 1, 2, tzinfo=UTC)
DECLARATION = "신청 요건은 상기 두 개가 전부이며 추가 조건 및 제외 대상과 첨부 파일은 없음."


class ReadinessTest(WorkspaceTest):
    def opportunity(self, requirement="학과 추천 필수", *, extra=()):
        n = notice(title="합성 전력 인재 모집")
        body = "\n".join(
            [n.title, "지원 자격: 재학생", "필수 조건: " + requirement, DECLARATION, *extra]
        )
        capture = extract_detail(n, body, source=source(), content_type="text/plain").record
        self.store.apply([scan(capture)])
        return self.store.get(capture.key)

    def assess(self, item, tracking=None, **facts):
        return assess_readiness(item, {"enrollment": "enrolled"} | facts, tracking, clock=CLOCK)

    def test_valid_proposal_shape_does_not_create_nomination_or_training_evidence(self):
        item = self.opportunity("ADsP 소지자")
        task = extraction_task(item)
        for kind, value in [("nomination", "학과"), ("training", "전력안전 직무교육")]:
            proposal = {
                "schema": PROPOSAL,
                **{key: task[key] for key in ("notice_id", "official_url", "task_sha256")},
                "claims": [
                    {
                        key: segment[key]
                        for key in ("segment_id", "role", "program", "locator", "quote")
                    }
                    | {"rule": {"kind": kind, "value": value}}
                    for segment in task["segments"]
                ],
            }
            self.assertTrue(proposal["claims"])
            reviewed = review_proposal(item, proposal)
            self.assertNotEqual(reviewed["status"], "CORROBORATED")
            self.assertIsNone(reviewed["required_rule"])
            self.assertNotIn("reviewed_at", self.store.get(item["id"])["notice_analysis"])

    def test_original_quote_and_current_revision_must_support_nomination(self):
        item = self.opportunity()
        result = self.assess(item)
        self.assertEqual(
            (result["decision"], result["status"]), ("NEEDS_VERIFICATION", "CONDITIONAL")
        )
        row = next(row for row in result["requirements"] if row["kind"] == "nomination")
        self.assertEqual(row["evidence"]["quote"], "필수 조건: 학과 추천 필수")
        self.assertTrue(row["can_resolve_eligibility"])
        self.assertEqual(result["clarification"]["user_questions"], [])
        confirmed = {
            row["id"]: {"state": "user_confirmed", "source_revision": source_revision(item)}
        }
        self.assertEqual(self.assess(item, confirmed)["status"], "ELIGIBLE")
        changed = deepcopy(item)
        changed["evidence"]["required_conditions"]["quote"] += (
            "가 아니며, 학과 추천은 우대 조건입니다."
        )
        self.assertEqual(self.assess(changed, confirmed)["status"], "NEEDS_VERIFICATION")
        self.assertEqual(
            self.assess(item, confirmed, enrollment=None)["status"], "NEEDS_VERIFICATION"
        )
        rejected = {row["id"]: {"state": "rejected"}}
        self.assertEqual(self.assess(item, rejected)["status"], "NEEDS_VERIFICATION")

    def test_legacy_partial_rule_cannot_silently_discard_a_new_mandatory_action(self):
        item = self.opportunity()
        item["evidence"] = {
            k: v
            for k, v in item["evidence"].items()
            if k not in {"required_rule", "required_conditions", "requirements_attestation"}
        }
        item["evidence"]["eligibility"].update(
            value="재학생 및 학과 추천 필수", quote="지원 자격: 재학생 및 학과 추천 필수"
        )
        item["requirements"] = [{"kind": "enrollment", "value": "enrolled"}]
        result = self.assess(item)
        self.assertEqual(result["decision"], "ELIGIBLE")
        self.assertEqual(result["status"], "NEEDS_VERIFICATION")
        self.assertTrue(result["clarification"]["source_checks"])

    def test_required_letter_requires_evidence_scoped_to_this_notice(self):
        item = self.opportunity("학과장 추천서 필수")
        old_global = {"references": {"학과장": True}}
        result = self.assess(item, eligibility_context=old_global)
        row = next(row for row in result["requirements"] if row["kind"] == "reference")
        self.assertEqual(row["required_document"], "학과장 추천서")
        for record, expected in [
            ({"state": "user_confirmed"}, "CONDITIONAL"),
            ({"state": "evidence_verified", "opportunity_id": "other"}, "CONDITIONAL"),
            ({"state": "evidence_verified", "source_revision": "old"}, "CONDITIONAL"),
            ({"state": "evidence_verified"}, "ELIGIBLE"),
        ]:
            with self.subTest(record=record):
                self.assertEqual(self.assess(item, {row["id"]: record})["status"], expected)

    def test_department_and_school_recommendations_and_unresolved_exceptions(self):
        item = self.opportunity("학교장 추천 필수")
        result = self.assess(item)
        school_row = next(r for r in result["requirements"] if r["kind"] == "nomination")
        department = self.opportunity()
        department_id = next(
            r["id"] for r in self.assess(department)["requirements"] if r["kind"] == "nomination"
        )
        self.assertNotEqual(school_row["id"], department_id)
        self.assertEqual(
            self.assess(item, {department_id: {"state": "user_confirmed"}})["status"], "CONDITIONAL"
        )
        item["evidence"]["exception_conditions"] = item["evidence"]["eligibility"] | {
            "value": "예외는 별도로 심사",
            "quote": "예외 조건: 예외는 별도로 심사",
        }
        uncertain = self.assess(item, {school_row["id"]: {"state": "user_confirmed"}})
        self.assertEqual(uncertain["status"], "NEEDS_VERIFICATION")
        self.assertFalse(any(r["can_resolve_eligibility"] for r in uncertain["requirements"]))

    def test_requested_later_document_is_not_automatically_mandatory(self):
        item = self.opportunity()
        text = "추후 요청 시 추천서 제출 가능"
        item["evidence"]["documents"] = item["evidence"]["eligibility"] | {
            "value": text,
            "quote": text,
        }
        document = next(r for r in self.assess(item)["requirements"] if r["kind"] == "document")
        self.assertIsNone(document["mandatory"])
        self.assertFalse(document["trackable"])
        item["evidence"]["documents"].update(value="추천서 1부", quote="제출 서류: 추천서 1부")
        document = next(r for r in self.assess(item)["requirements"] if r["kind"] == "document")
        result = self.assess(item, {document["id"]: {"state": "user_confirmed"}})
        prepared = next(r for r in result["requirements"] if r["kind"] == "document")
        self.assertEqual(
            (prepared["status"], prepared["tracking_state"]), ("met", "user_confirmed")
        )
        self.assertEqual(result["status"], "CONDITIONAL")

    def test_closed_opportunity_preserves_factual_readiness_without_open_action_claim(self):
        item = self.opportunity()
        item["evidence"]["deadline_at"] = item["evidence"]["title"] | {
            "value": "2030-01-01",
            "quote": "지원 마감일 2030-01-01",
            "precision": "date",
        }
        result = self.assess(item)
        self.assertEqual(result["availability"], "expired")
        self.assertEqual(result["status"], "NEEDS_VERIFICATION")
        item["evidence"]["deadline_at"].update(value="2030-01-02", quote="지원 마감일 2030-01-02")
        same_day = self.assess(item)
        self.assertEqual(
            (same_day["availability"], same_day["status"]),
            ("deadline_time_unknown", "NEEDS_VERIFICATION"),
        )

    def test_course_source_rejects_hour_threshold_and_extraction_does_not_drop_a_preference(self):
        for clause in ["전력안전 직무교육 이수자", "전력안전 직무교육 수료자"]:
            self.assertEqual(
                condition_rule(clause), {"kind": "training", "value": "전력안전 직무교육"}
            )
        for clause in ["전력안전 직무교육 12시간 이수자", "전력안전 직무교육 이수자 우대"]:
            self.assertEqual(condition_rule(clause)["kind"], "unparsed")
        item = self.opportunity(
            "ADsP 소지자", extra=["선발 절차: 면접", "선발 후 의무: 활동보고서 제출"]
        )
        result = self.assess(item, certifications=["ADsP"])
        stages = {r["stage"]: r for r in result["requirements"] if r["stage"] != "eligibility"}
        self.assertEqual(stages["selection"]["description"], "면접")
        self.assertEqual(stages["post_selection"]["description"], "활동보고서 제출")
        self.assertFalse(any(r["can_resolve_eligibility"] for r in stages.values()))
