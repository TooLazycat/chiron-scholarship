from chiron.core import ChironError
from chiron.scholarship_demo import seed_scholarship_demo

from .support import WorkspaceTest


class CareerQuestionEvidenceTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.mem = self.chiron.memory
        self.owner = self.mem.create_account()["token"]
        self.other = self.mem.create_account()["token"]
        self.key = seed_scholarship_demo(self.chiron)["living"]
        self.values = {
            "title": "신호 점검",
            "project": "전력계통",
            "role": "측정 담당자",
            "action": "파형 12개를 확인했습니다.",
            "individual_result": "배선 문제를 찾았습니다.",
            "team_result": "검수 시간을 단축했습니다.",
            "competencies": ["측정", "자료 분석"],
        }
        text = "\n".join(v if isinstance(v, str) else ", ".join(v) for v in self.values.values())
        proposed = self.mem.import_document(
            self.owner,
            "portfolio",
            "검증용 원본",
            text,
            experiences=[
                {
                    k: {"value": v, "quote": v if isinstance(v, str) else ", ".join(v)}
                    for k, v in self.values.items()
                }
            ],
        )
        approved = self.mem.confirm_document(
            self.owner, proposed["id"], expected_version=1, confirmed=True
        )
        self.doc = approved["id"]
        self.exp = approved["approved"]["experiences"][0]["id"]

    def test_materials_link_confirmed_project_role_skill_and_results_by_source_revision(self):
        self.mem.put_experience(self.owner, {"title": "미확인", "action": "검사했습니다."})
        self.assertEqual(self.mem.material_index(self.other)["experience_links"], [])
        links = self.mem.material_index(self.owner)["experience_links"]
        self.assertEqual(len(links), 1)
        row = links[0]
        self.assertEqual(row["experience_id"], self.exp)
        self.assertEqual(row["evidence_ref"], f"career-doc:{self.doc}@2#experience:1")
        self.assertEqual(row["facts"]["competencies"]["value"], ["측정", "자료 분석"])
        self.assertEqual(row["facts"]["team_result"]["ownership"], "team")
        self.assertEqual(row["facts"]["role"]["fact_id"], f"{self.exp}@1:role")
        self.assertNotIn("inferred_competencies", row["facts"])

    def test_questions_select_distinct_evidence_and_budget_keeps_the_action(self):
        other = self.mem.put_experience(
            self.owner,
            {
                "title": "전시 경험",
                "project": "사진전",
                "action": "인화를 맡았습니다.",
                "role": "사진 편집자",
                "status": "user_confirmed",
            },
        )
        for question, expected, first in (
            ("사진전에서 맡은 역할을 설명하세요.", other["id"], "role"),
            ("전력계통에서 발휘한 역량을 소개하세요.", self.exp, "competencies"),
            ("본인의 성과를 소개하세요.", self.exp, "individual_result"),
        ):
            with self.subTest(question=question):
                result = self.chiron.prepare(self.owner, self.key, question={"prompt": question})
                self.assertEqual({c["experience_id"] for c in result["claims"]}, {expected})
                self.assertEqual(result["claims"][0]["field"], first)
                self.assertEqual(result["claims"][0]["fact_id"], f"{expected}@1:{first}")
                self.assertEqual(result["state"], "ready_for_review")
        self.assertFalse(
            self.chiron.application_context(
                self.owner, self.key, question={"prompt": "항해술을 설명하세요."}
            )["facts"]
        )
        result = self.chiron.prepare(
            self.owner,
            self.key,
            question={
                "prompt": "성과를 소개하세요.",
                "limit": len("제가 한 일은 다음과 같습니다. " + self.values["action"]),
                "unit": "characters",
            },
        )
        self.assertEqual([c["field"] for c in result["claims"]], ["action"])
        self.assertEqual(result["state"], "ready_for_review")

    def test_instrumental_question_preserves_a_project_name_ending_in_ro(self):
        ids = {}
        for name in ("항만지도", "광학회로", "광학회"):
            exp = self.mem.put_experience(
                self.owner,
                {
                    "title": name,
                    "role": "담당자",
                    "action": "확인했습니다.",
                    "status": "user_confirmed",
                },
            )
            ids[name] = exp["id"]
        for label, name in (
            ("항만지도로", "항만지도"),
            ("광학회로", "광학회로"),
            ("광학회", "광학회"),
        ):
            with self.subTest(label=label):
                result = self.chiron.prepare(
                    self.owner, self.key, question={"prompt": f"{label} 역할을 설명하세요."}
                )
                self.assertEqual(result["claims"][0]["experience_id"], ids[name])

    def test_specific_question_cannot_select_experience_solely_from_notice_title(self):
        title = self.store.get(self.key)["title"]
        matching_notice = self.mem.put_experience(
            self.owner, {"title": title, "action": "확인했습니다.", "status": "user_confirmed"}
        )
        generic = self.chiron.prepare(self.owner, self.key, question={"prompt": "소개하세요."})
        self.assertEqual(generic["claims"][0]["experience_id"], matching_notice["id"])
        specific = self.chiron.prepare(
            self.owner, self.key, question={"prompt": "원양 항해술을 소개하세요."}
        )
        self.assertEqual(specific["claims"], [])
        self.assertEqual(specific["state"], "needs_review")
        foreign = self.chiron.application_context(
            self.other, self.key, question={"prompt": "소개하세요."}
        )
        self.assertEqual(foreign["experience_links"], [])

    def test_role_word_alone_cannot_ground_a_different_project(self):
        exp = self.mem.put_experience(
            self.owner,
            {
                "title": "수질",
                "role": "현장 담당 역할",
                "action": "탁도를 기록했습니다.",
                "status": "user_confirmed",
            },
        )
        for topic, expected in (("항해", set()), ("수질", {exp["id"]})):
            with self.subTest(topic=topic):
                question = {"prompt": f"{topic}에서 맡은 역할을 설명하세요."}
                context = self.chiron.application_context(self.owner, self.key, question=question)
                proposal = self.chiron.prepare(self.owner, self.key, question=question)
                self.assertEqual({fact["experience_id"] for fact in context["facts"]}, expected)
                self.assertEqual({claim["experience_id"] for claim in proposal["claims"]}, expected)

    def test_general_role_questions_keep_confirmed_evidence(self):
        exp = self.mem.put_experience(
            self.owner,
            {
                "title": "음향",
                "role": "담당 역할",
                "action": "트랙을 확인했습니다.",
                "status": "user_confirmed",
            },
        )
        for prompt in (
            "본인이 맡았던 역할을 설명하세요.",
            "어떤 역할을 맡았나요?",
            "조직에서 맡았던 역할을 소개하세요.",
            "음향에 관한 역할을 소개하세요.",
        ):
            with self.subTest(prompt=prompt):
                result = self.chiron.prepare(self.owner, self.key, question={"prompt": prompt})
                self.assertEqual(
                    {claim["experience_id"] for claim in result["claims"]}, {exp["id"]}
                )

    def test_contradictory_quantity_points_to_source_and_never_saves(self):
        review = self.chiron.review_application(
            self.owner, self.key, "파형 120개를 확인했습니다.", question_id="study", save=True
        )
        self.assertFalse(review["saved"])
        self.assertIsNone(review["claim_reviews"][0]["fact_id"])
        self.assertEqual(
            review["claim_reviews"][0]["conflicting_quantity_fact_ids"], [f"{self.exp}@1:action"]
        )
        self.assertEqual(review["unverified_numbers"], ["120개"])
        self.assertNotIn(
            "conflicting_quantity_fact_ids",
            self.chiron.review_application(
                self.other, self.key, "파형 120개를 확인했습니다.", question_id="study"
            )["claim_reviews"][0],
        )
        selected = self.chiron.prepare(
            self.owner, self.key, question={"prompt": "담당 역할을 소개하세요."}
        )
        self.assertIn(":role", selected["claims"][0]["fact_id"])
        self.mem.put_experience(
            self.owner,
            self.values | {"status": "user_confirmed", "role": "기록 담당"},
            key=self.exp,
            expected_version=1,
        )
        with self.assertRaisesRegex(ChironError, "current evidence"):
            self.chiron.approve_draft(self.owner, self.key, selected["id"])
