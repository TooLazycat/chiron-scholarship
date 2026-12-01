import json
from dataclasses import replace

from chiron.collectors.extraction import extract_detail
from chiron.core import ChironError, Evidence, EvidenceStatus, Requirement, digest
from chiron.eligibility import evaluate_rule, private_financial_profile
from chiron.notice_semantics import condition_rule
from chiron.scholarship_demo import ACADEMICS, CLOCK, FINANCIAL, PROFILE, seed_scholarship_demo

from .support import LATER, WorkspaceTest, notice, scan, source


class NoticeIntelligenceTests(WorkspaceTest):
    def test_program_and_common_dates_survive_as_distinct_fields(self):
        record = notice(title="두 프로그램 참가자 모집")
        body = (
            "두 프로그램 참가자 모집\n"
            "■ 프로그램 ② 전력 실습 ※ 접수 마감: 2026.12.05 18:00\n"
            "대상: 재학생\n"
            "■ 프로그램 ③ 품질 분석\n"
            "신청기간: 2026.12.03 ~ 2026.12.18\n"
            "대상: 휴학생\n"
            "공통 신청 마감: 2026.12.20 18:00\n"
            "우대 조건: ADsP 소지자"
        )
        found = extract_detail(record, body, source=source(), content_type="text/plain").record
        self.store.apply([scan(found)])
        output = self.store.get(found.key)
        self.assertEqual(output["evidence"]["deadline_at"]["value"], "2026-12-20T09:00:00+00:00")
        tracks = {v["label"]: v["fields"] for v in output["notice_analysis"]["tracks"]}
        self.assertEqual(
            tracks["프로그램 ② 전력 실습"]["deadline_at"]["value"], "2026-12-05T09:00:00+00:00"
        )
        self.assertEqual(tracks["프로그램 ③ 품질 분석"]["eligibility"]["value"], "휴학생")
        self.assertEqual(
            tracks["프로그램 ③ 품질 분석"]["deadline_at"]["content_sha256"], digest(body)
        )
        self.assertEqual(output["evidence"]["preferred_conditions"]["value"], "ADsP 소지자")
        self.assertIsNone(output["evidence"]["eligibility"]["value"])

    def test_scoped_reparse_clears_saved_false_common_deadline(self):
        record = notice(title="겨울 프로그램 참가자 모집", deadline="2026-12-05")
        self.store.apply([scan(record)])
        body = "겨울 프로그램 참가자 모집\n프로그램 ① 수리 접수 마감: 2026.12.05\n프로그램 ② 정비\n선착순 마감"
        fixed = extract_detail(record, body, source=source(), content_type="text/plain").record
        self.store.apply([scan(fixed, observed=LATER)])
        output = self.store.get(record.key, history=True)
        self.assertIsNone(output["evidence"]["deadline_at"]["value"])
        self.assertEqual(len(output["versions"]), 2)
        self.assertIn("선착순", json.dumps(output["notice_analysis"], ensure_ascii=False))

    def test_ambiguous_scope_or_source_does_not_reject_applicants(self):
        unknown = condition_rule("재학생 및 휴학생 또는 졸업생")
        self.assertEqual(unknown["kind"], "unparsed")
        rule = condition_rule("(재학생 또는 휴학생) 및 ADsP 보유자")
        self.assertEqual(
            evaluate_rule(rule, {"enrollment": "leave", "certifications": ["ADsP"]})[0], "met"
        )
        self.assertEqual(
            evaluate_rule(rule, {"enrollment": "leave", "skills": ["ADsP"]})[0], "unknown"
        )

    def test_bounded_profiles_and_academic_context(self):
        rule = condition_rule(ACADEMICS)
        self.assertEqual(rule["operator"], "all")
        self.assertIn("any", [item.get("operator") for item in rule["conditions"]])
        profiles = {
            "qualified": (PROFILE, FINANCIAL, "met"),
            "alternative": (
                PROFILE,
                FINANCIAL | {"aid_bracket": {"term": "2027-1", "value": 8}, "multichild": True},
                "met",
            ),
            "known_no": (
                PROFILE,
                FINANCIAL | {"aid_bracket": {"term": "2027-1", "value": 8}, "multichild": False},
                "unmet",
            ),
            "wrong_term": (
                PROFILE,
                FINANCIAL | {"aid_bracket": {"term": "2026-2", "value": 1}},
                "unknown",
            ),
            "wrong_scale": (
                PROFILE,
                FINANCIAL | {"gpa": {"previous_term": {"scale": "4.3", "value": "3.6"}}},
                "unknown",
            ),
            "leave": (PROFILE | {"enrollment": "leave"}, FINANCIAL, "unmet"),
        }
        for name, (profile, financial, expected) in profiles.items():
            with self.subTest(name=name):
                self.assertEqual(
                    evaluate_rule(
                        rule, profile | {"financial_context": private_financial_profile(financial)}
                    )[0],
                    expected,
                )

    def test_not_overlap_requires_same_term_and_uses_unknown_truth_table(self):
        predicate = {
            "operator": "not",
            "conditions": [{"kind": "prior_award", "value": "등록금 보조", "term": "2027-1"}],
        }
        for history, expected in (
            (None, "unknown"),
            ([], "met"),
            ([{"name": "등록금 보조", "term": "2027-1"}], "unmet"),
            ([{"name": "등록금 보조", "term": "2026-2"}], "met"),
        ):
            context = {"prior_awards": history} if history is not None else {}
            self.assertEqual(evaluate_rule(predicate, {"financial_context": context})[0], expected)

    def test_out_of_scale_and_context_numeric_inputs_are_rejected(self):
        for wrong in (
            {"gpa": {"previous_term": {"value": 4.8, "scale": "4.5"}}},
            {"aid_bracket": {"term": "2027-3", "value": 4}},
            {"credits": {"previous_term": True}},
            {"personal_id": "protected"},
        ):
            with self.subTest(field=next(iter(wrong))), self.assertRaises(ValueError):
                private_financial_profile(wrong)

    def test_material_conflict_stays_review_even_when_one_side_qualifies(self):
        base = notice(title="교내 활동")
        left = extract_detail(
            base, "교내 활동\n지원 자격: 재학생", source=source(), content_type="text/plain"
        )
        right_source = source("mirror")
        right = extract_detail(
            base, "교내 활동\n지원 자격: 휴학생", source=right_source, content_type="text/plain"
        )
        self.store.apply(
            [scan(left.record), scan(right.record, publisher=right_source, observed=LATER)]
        )
        token = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(token, {"enrollment": "enrolled"})
        result = self.chiron.verify_eligibility(token, base.key)
        self.assertEqual(result["eligibility"]["decision"], "CONFLICTING_EVIDENCE")


class PersonalIntelligenceTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.owner, self.other = [self.chiron.memory.create_account()["token"] for _ in range(2)]

    def _import(self, title="합성 포트폴리오"):
        text = (
            "물류 시뮬레이션\n산업공학\n병목 구간 12건을 찾아냈습니다.\n팀이 보고서 1건을 냈습니다."
        )
        facts = {
            "title": {"value": "물류 시뮬레이션", "quote": "물류 시뮬레이션"},
            "action": {
                "value": "병목 구간 12건을 찾아냈습니다.",
                "quote": "병목 구간 12건을 찾아냈습니다.",
            },
            "team_result": {
                "value": "팀이 보고서 1건을 냈습니다.",
                "quote": "팀이 보고서 1건을 냈습니다.",
            },
        }
        return self.chiron.memory.import_document(
            self.owner,
            "portfolio",
            title,
            text,
            experiences=[facts],
            profile={"major": {"value": "산업공학", "quote": "산업공학"}},
        )

    def test_document_needs_confirmation_and_isolated_read_version_and_duplicate(self):
        proposed = self._import()
        self.assertEqual(self._import(), proposed)
        self.assertEqual(self.chiron.memory.read(self.owner)["experiences"], [])
        self.assertNotIn("source_text", proposed)
        with self.assertRaisesRegex(ChironError, "not found"):
            self.chiron.memory.document(self.other, proposed["id"])
        with self.assertRaisesRegex(ChironError, "Confirm"):
            self.chiron.memory.confirm_document(self.owner, proposed["id"], expected_version=1)
        confirmed = self.chiron.memory.confirm_document(
            self.owner,
            proposed["id"],
            expected_version=1,
            expected_profile_version=0,
            confirmed=True,
        )
        memory = self.chiron.memory.material_index(self.owner)
        self.assertEqual(memory["profile"]["major"], "산업공학")
        self.assertEqual(len(memory["experiences"]), 1)
        self.assertEqual(confirmed["status"], "user_confirmed")
        self.assertEqual(
            len(
                self.chiron.memory.document(self.owner, proposed["id"], include_history=True)[
                    "history"
                ]
            ),
            2,
        )
        self.assertNotIn(
            "12건", json.dumps(self.chiron.memory.export(self.other), ensure_ascii=False)
        )

    def test_document_rejects_refabricated_numbers(self):
        with self.assertRaisesRegex(ValueError, "traced"):
            self.chiron.memory.import_document(
                self.owner,
                "resume",
                "합성",
                "실험 120건",
                profile={"interests": {"value": ["실험 12건"], "quote": "실험 120건"}},
            )

    def test_scholarship_groups_and_work_amounts_have_no_payout_total(self):
        keys = seed_scholarship_demo(self.chiron)
        self.chiron.memory.put_financial_context(
            self.owner, FINANCIAL, expected_version=0, confirmed=True, profile_patch=PROFILE
        )
        result = self.chiron.scholarships(self.owner, clock=CLOCK, urgent=True)
        self.assertEqual(
            result["counts"], {"eligible": 2, "needs_verification": 1, "excluded": 1, "loans": 1}
        )
        self.assertEqual(result["eligible"][0]["id"], keys["living"])
        self.assertEqual(result["eligible"][0]["financial"]["amount"]["max"], 700_000)
        work = next(item for item in result["eligible"] if item["id"] == keys["work"])
        self.assertEqual(
            work["financial"]["earnings_estimate"]["gross_ceiling_krw_if_all_hours_worked"], 144_000
        )
        self.assertIsNone(result["payout_total"])
        self.assertEqual(result["needs_verification"][0]["id"], keys["missing"])
        self.assertEqual(result["loans"][0]["id"], keys["loan"])
        outsider = self.chiron.scholarships(self.other, clock=CLOCK)
        self.assertEqual(outsider["counts"]["eligible"], 0)

    def test_draft_revision_preserves_team_ownership_and_numeric_claims(self):
        keys = seed_scholarship_demo(self.chiron)
        exp = self.chiron.memory.put_experience(
            self.owner,
            {
                "title": "학업 계획 시뮬레이션",
                "action": "실험 12건을 비교했습니다.",
                "team_result": "팀은 보고서 2개를 냈습니다.",
                "status": "user_confirmed",
            },
        )
        context = self.chiron.application_context(
            self.owner, keys["living"], experience_ids=[exp["id"]]
        )
        self.assertIn("study_plan", context["question_focus"])
        action, team = (
            next(item for item in context["facts"] if item["field"] == field)
            for field in ("action", "team_result")
        )
        clean = action["value"] + "\n" + team["sentence"]
        saved = self.chiron.review_application(
            self.owner, keys["living"], clean, question_id="study", save=True
        )
        self.assertTrue(saved["saved"])
        bogus = clean.replace("12건", "120건").replace("팀 전체 성과는 다음과 같습니다. ", "")
        review = self.chiron.review_application(
            self.owner, keys["living"], bogus, revises=saved["id"], save=True
        )
        self.assertFalse(review["saved"])
        self.assertEqual(review["unverified_numbers"], ["120건"])
        self.assertEqual(len(review["uncovered_lines"]), 2)
        chosen = self.chiron.review_application(
            self.owner, keys["living"], action["value"], revises=saved["id"], save=True
        )
        self.assertTrue(chosen["saved"])
        self.assertEqual(chosen["revises"], saved["id"])
        self.assertEqual(
            len(self.chiron.memory.application(self.owner, keys["living"])["drafts"]), 2
        )

    def test_all_candidates_evaluated_even_when_top_thousand_have_similar_titles(self):
        records = []
        for index in range(1001):
            item = notice(str(index), title="산업공학 연계 인턴십")
            evidence = Evidence("졸업생", item.url, "detail", "fixture", EvidenceStatus.VERIFIED)
            records.append(
                replace(
                    item,
                    evidence={"eligibility": evidence},
                    requirements=(Requirement("enrollment", "graduated"),),
                    requirements_complete=True,
                )
            )
        best = notice("qualified", title="산업공학 실습")
        self.store.apply([scan(best), scan(*records, observed=LATER)])
        self.chiron.memory.put_profile(self.owner, PROFILE)
        result = self.chiron.recommendations(self.owner, clock=CLOCK)
        self.assertEqual(result["items"][0]["opportunity"]["id"], best.key)
        self.assertEqual(result["opportunities_considered"], 1002)
        self.assertFalse(result["input_truncated"])
