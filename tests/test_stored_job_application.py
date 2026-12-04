from dataclasses import replace

from chiron.core import Evidence, EvidenceStatus, Question
from chiron.job_application import analyze_opportunity, eligibility_for_job
from chiron.matching import eligibility
from chiron.scholarship_demo import FINANCIAL, PROFILE, seed_scholarship_demo

from .support import LATER, WorkspaceTest, notice, scan


class StoredJobApplicationTests(WorkspaceTest):
    def test_native_fixture_preserves_questions_and_closed_rule(self):
        item = self.store.get(seed_scholarship_demo(self.chiron)["living"])
        job = analyze_opportunity(item)
        self.assertIsNone(job["company"])
        self.assertIsNone(job["role"])
        self.assertIsNone(job["official_url"])
        self.assertEqual(job["data_origin"], "synthetic_example")
        question = job["questions"][0]
        self.assertEqual(
            (question["id"], question["basis"], question["limits"]),
            ("study", "fixture", {"characters": 500}),
        )
        self.assertEqual(job["source_url"], item["official_url"])
        for profile in [{}, PROFILE | {"financial_context": FINANCIAL}]:
            verdict = eligibility_for_job(job, profile, opportunity=item)
            native = eligibility(item, profile)
            self.assertEqual(verdict["status"], native["decision"])
            self.assertEqual(verdict["checks"], native["checks"])
        self.assertEqual(verdict["status"], "ELIGIBLE")

    def test_publisher_snapshot_preserves_verified_fields_and_explicit_application_route(self):
        record = notice("job-links")

        def fact(value):
            return Evidence(
                value, record.url, "row 2", "official-labelled-text", EvidenceStatus.VERIFIED
            )

        prompt = "시험 기록을 검산한 경험을 설명하세요."
        record = replace(
            record,
            questions=(Question("technical", prompt, 500, "characters", "official", record.url),),
            evidence={
                "documents": fact("이력서 (PDF, 2 MB 이하)"),
                "organizer": fact("합성 공고 주최 기관"),
                "application_url": fact("https://jobs.example.org/apply"),
            },
        )
        self.store.apply([scan(record, mode="live_snapshot")])
        item = self.store.get(record.key)
        job = analyze_opportunity(item, form_text="문항 1: " + prompt)
        self.assertEqual(job["questions"][0]["id"], "technical")
        self.assertEqual(job["questions"][0]["url"], record.url)
        self.assertEqual(len(job["questions"]), 1)
        self.assertFalse(job["review"])
        self.assertIsNone(job["company"])
        self.assertEqual(job["official_url"], "https://jobs.example.org/apply")
        self.assertEqual(job["attachment_rules"][0]["max_bytes"], 2_000_000)
        stored = next(r for r in job["evidence"] if r["field"] == "attachments")
        self.assertEqual(stored["locator"], "row 2")
        changed = replace(
            record,
            questions=(
                Question(
                    "technical",
                    "수정 문항을 설명하세요.",
                    100,
                    "utf8_bytes",
                    "official",
                    record.url,
                ),
            ),
        )
        self.store.apply([scan(changed, mode="live_snapshot", observed=LATER)])
        job = analyze_opportunity(self.store.get(record.key), form_text="문항 1: " + prompt)
        self.assertIn("stored_form_questions_differ", job["review"])
        self.assertEqual(job["questions"][0]["limits"], {"utf8_bytes": 100})
        self.assertEqual(job["questions"][0]["prompt"], "수정 문항을 설명하세요.")

    def test_conflicting_requirements_and_missing_scope_stay_in_review(self):
        item = self.store.get(seed_scholarship_demo(self.chiron)["loan"])
        job = analyze_opportunity(item, "지원 자격: 졸업생")
        self.assertIn("stored_required_differs", job["review"])
        self.assertEqual(
            eligibility_for_job(job, PROFILE, opportunity=item)["status"], "NEEDS_VERIFICATION"
        )
        with self.assertRaises(ValueError):
            eligibility_for_job(job, PROFILE)
        record = notice("fixture-question-in-real-item")
        self.store.apply(
            [
                scan(
                    replace(
                        record,
                        questions=(Question("q1", "개인 감상을 설명하세요.", basis="fixture"),),
                    ),
                    mode="live_snapshot",
                )
            ]
        )
        mixed = analyze_opportunity(self.store.get(record.key))
        self.assertIn("unscoped_stored_question", mixed["review"])
        self.assertFalse(mixed["questions"])

    def test_same_publisher_other_article_cannot_supply_question_and_empty_record_keeps_user_form(
        self,
    ):
        record = notice("article")
        q = Question(
            "foreign",
            "다른 기사에 기재한 경험을 설명하세요.",
            basis="official",
            url=record.url + "-other",
        )
        self.store.apply([scan(replace(record, questions=(q,)), mode="live_snapshot")])
        job = analyze_opportunity(
            self.store.get(record.key),
            form_text="문항 1: 자료를 설명하세요.\n문항 2: 활동을 설명하세요.",
        )
        self.assertIn("unscoped_stored_question", job["review"])
        self.assertNotIn("stored_form_questions_differ", job["review"])
        self.assertEqual([q["id"] for q in job["questions"]], ["q1", "q2"])
