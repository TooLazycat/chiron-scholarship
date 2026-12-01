from chiron.core import ChironError
from chiron.scholarship_demo import seed_scholarship_demo

from .support import WorkspaceTest


class PersonalEvidenceTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.memory = self.chiron.memory
        self.owner = self.memory.create_account()["token"]
        self.key = seed_scholarship_demo(self.chiron)["living"]
        self.action = "도면을 검토했습니다."
        self.result = "배선 오류를 발견했습니다."
        self.team = "점검 시간이 20% 줄었습니다."
        self.experience = self.memory.put_experience(
            self.owner,
            {
                "title": "기록",
                "action": self.action,
                "task": "배터리 점검",
                "project": "전력수급 분석",
                "individual_result": self.result,
                "team_result": self.team,
                "inferred_competencies": ["오페라"],
                "status": "user_confirmed",
            },
        )

    def review(self, text, *, question=None, save=False):
        return self.chiron.review_application(
            self.owner, self.key, text, question=question or {"prompt": "설명하세요."}, save=save
        )

    def test_confirmed_project_task_and_outcome_match_the_question(self):
        proposed = self.memory.put_experience(
            self.owner, {"title": "전력수급 분석에 관해", "action": "점검했습니다."}
        )
        for prompt in (
            "전력수급 분석에 관해 쓰세요.",
            "배터리 점검을 설명하세요.",
            "배선 오류를 설명하세요.",
        ):
            with self.subTest(prompt=prompt):
                context = self.chiron.application_context(
                    self.owner, self.key, question={"prompt": prompt}
                )
                ids = {fact["experience_id"] for fact in context["facts"]}
                self.assertEqual(ids, {self.experience["id"]})
                self.assertNotIn(proposed["id"], ids)
                self.assertEqual(
                    self.chiron.prepare(self.owner, self.key, question={"prompt": prompt})["state"],
                    "ready_for_review",
                )
        context = self.chiron.application_context(
            self.owner, self.key, question={"prompt": "오페라 안무를 소개하세요."}
        )
        self.assertEqual(context["facts"], [])
        self.assertNotIn(
            "오페라", self.memory.read(self.owner)["profile"].get("certifications", [])
        )
        self.assertEqual(self.experience["inferred_competencies"], ["오페라"])

    def test_an_inferred_label_does_not_duplicate_a_confirmed_experience(self):
        fields = {"title": "작성", "action": "초안을 작성했습니다."}
        old = self.memory.put_experience(
            self.owner, fields | {"status": "user_confirmed", "inferred_competencies": ["기획"]}
        )
        candidate = self.memory.import_document(
            self.owner,
            "portfolio",
            "합성",
            "작성\n초안을 작성했습니다.",
            experiences=[
                {name: {"value": value, "quote": value} for name, value in fields.items()}
            ],
        )
        receipt = self.memory.confirm_document(
            self.owner, candidate["id"], confirmed=True, expected_version=1
        )
        applied = receipt["approved"]["experiences"][0]
        self.assertEqual((applied["id"], applied["status"]), (old["id"], "duplicate"))
        self.assertEqual(len(self.memory.read(self.owner)["experiences"]), 2)

    def test_credential_candidate_requires_owner_and_acquisition_evidence(self):
        def propose(source, quote="전기기사"):
            return self.memory.import_document(
                self.owner,
                "credentials",
                "합성 자격 자료",
                source,
                profile={"certifications": {"value": ["전기기사"], "quote": quote}},
            )

        for source in (
            "전기기사 자격증을 취득할 예정입니다.",
            "전기기사 자격증을 취득하지 않았습니다.",
            "동료가 전기기사 자격증을 취득했습니다.",
            "자격증: 기계기사, 전기기사(만료)",
            "자격증: 전기기사보조, 기계기사",
        ):
            with (
                self.subTest(source=source),
                self.assertRaisesRegex(ValueError, "credential|Credential"),
            ):
                propose(source)
        for source in ("저는 전기기사 자격증을 취득했습니다.", "보유 자격증: 전기기사, SQLD"):
            with self.subTest(source=source):
                self.assertEqual(propose(source)["status"], "proposed")
        self.assertNotIn("certifications", self.memory.read(self.owner)["profile"])

    def test_personal_attribution_keeps_the_whole_proposition(self):
        for original, quoted in (
            ("우리 조가 보고서를 완성했습니다.", "보고서를 완성했습니다."),
            ("저는 도면을 검토하지 않았습니다.", "도면을 검토"),
            ("제가 아니라 동료가 도면을 검토했습니다.", "도면을 검토했습니다."),
        ):
            with self.subTest(original=original), self.assertRaisesRegex(ValueError, "attribution"):
                self.memory.import_document(
                    self.owner,
                    "portfolio",
                    "합성",
                    "기록\n" + original,
                    experiences=[
                        {
                            "title": {"value": "기록", "quote": "기록"},
                            "action": {"value": quoted, "quote": quoted},
                        }
                    ],
                )

    def test_sentence_level_review_preserves_edits_fact_ids_and_official_units(self):
        text = self.action + "  " + self.result
        question = {
            "prompt": "행동과 성과를 쓰세요.",
            "limit": len(text.encode()),
            "unit": "utf8_bytes",
        }
        saved = self.review(text, question=question, save=True)
        self.assertTrue(saved["saved"])
        self.assertEqual(saved["text"], text)
        self.assertEqual(saved["length"], len(text.encode()))
        for review, expected in zip(
            saved["claim_reviews"], (self.action, self.result), strict=True
        ):
            self.assertEqual(text[review["column"] - 1 : review["end_column"] - 1], expected)
            self.assertEqual(review["source_version"], 1)
            self.assertTrue(review["fact_id"].startswith(self.experience["id"] + "@1:"))
        too_short = self.review(
            text, question=question | {"limit": question["limit"] - 1}, save=True
        )
        self.assertFalse(too_short["saved"])
        self.assertTrue(self.chiron.approve_draft(self.owner, self.key, saved["id"])["reviewed_at"])
        self.assertFalse(self.review(self.action + " " + self.action, save=True)["saved"])
        self.memory.put_experience(
            self.owner,
            {"title": "기록", "action": "수정했습니다.", "status": "user_confirmed"},
            key=self.experience["id"],
            expected_version=1,
        )
        with self.assertRaisesRegex(ChironError, "current evidence"):
            self.chiron.approve_draft(self.owner, self.key, saved["id"])

    def test_claim_ownership_units_credentials_and_causality_remain_unverified(self):
        for unsupported in (
            "제가 점검 시간을 20% 줄였습니다.",
            "점검 시간이 20시간 줄었습니다.",
            "그 결과 팀의 매출을 높였습니다.",
            "전기기사 자격증을 취득했습니다.",
        ):
            with self.subTest(unsupported=unsupported):
                result = self.review(self.action + " " + unsupported, save=True)
                self.assertFalse(result["saved"])
                self.assertEqual(
                    [row["status"] for row in result["claim_reviews"]],
                    ["matched", "unverified_text"],
                )
        raw_team = self.review(self.action + " " + self.team)
        self.assertEqual(raw_team["uncovered_lines"][0]["reason"], "team_attribution_required")
        labelled_team = self.action + " 팀 전체 성과는 다음과 같습니다. " + self.team
        self.assertTrue(self.review(labelled_team, save=True)["saved"])
