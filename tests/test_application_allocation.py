from dataclasses import replace
from itertools import permutations
from unittest import TestCase

from chiron.applications import _allocate
from chiron.core import Question

from .support import WorkspaceTest, notice, scan


class ApplicationAllocationTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.mem = self.chiron.memory
        self.owner = self.mem.create_account()["token"]
        self.other = self.mem.create_account()["token"]
        prompts = ("기록 관리 역량을 소개하세요.", "C++ 개발 역량을 설명하세요.")
        questions = tuple(
            Question(f"q{i}", prompt, basis="fixture") for i, prompt in enumerate(prompts)
        )
        item = replace(notice("209", title="합성 모집"), questions=questions)
        self.store.apply([scan(item)])
        self.key = item.key
        self.base = {
            "title": "자료 보관",
            "project": "색인 정리",
            "role": "자료 담당",
            "action": "원본을 분류했습니다.",
            "individual_result": "원본 7개를 정리했습니다.",
            "team_result": "팀이 Swift 실습을 마쳤습니다.",
            "competencies": ["기록 관리", "C++"],
            "inferred_competencies": ["번역"],
            "status": "user_confirmed",
        }
        self.a = self.mem.put_experience(self.owner, self.base)["id"]
        self.b = self.mem.put_experience(
            self.owner,
            self.base
            | {
                "title": "기록 분류",
                "competencies": ["기록관리", "C#"],
            },
        )["id"]

    def test_competency_relations_are_owned_versioned_and_distinguish_team_facts(self):
        self.mem.put_experience(self.other, self.base | {"competencies": ["외국어"]})
        self.mem.put_experience(
            self.owner, self.base | {"competencies": ["전기"], "status": "proposed"}
        )
        groups = self.mem.material_index(self.owner)["competency_index"]
        group = next(r for r in groups if r["competency"].replace(" ", "") == "기록관리")
        self.assertEqual(len(groups), 3)
        self.assertEqual({r["experience_id"] for r in group["examples"]}, {self.a, self.b})
        for example in group["examples"]:
            key = example["experience_id"]
            self.assertFalse(example["document_quote_available"])
            self.assertEqual(example["competency_fact_id"], f"{key}@1:competencies")
            for field in ("project", "role", "action", "individual_result", "team_result"):
                self.assertEqual(example["related_facts"][field], f"{key}@1:{field}")

    def test_context_and_draft_share_plan_and_recheck_after_correction(self):
        plan = self.chiron.application_context(self.owner, self.key)["question_plan"]
        self.assertEqual([r["experience_id"] for r in plan], [self.b, self.a])
        self.assertEqual([r["reused"] for r in plan], [False, False])
        draft = self.chiron.prepare(self.owner, self.key, question_id="q1")
        self.assertEqual({r["experience_id"] for r in draft["claims"]}, {self.a})
        self.chiron.approve_draft(self.owner, self.key, draft["id"])
        self.mem.put_experience(
            self.owner, self.base | {"competencies": ["기록 관리"]}, key=self.a, expected_version=1
        )
        updated = self.chiron.application_context(self.owner, self.key, question_id="q1")
        self.assertIsNone(updated["question_plan"][1]["experience_id"])
        self.assertFalse(updated["facts"])
        saved = self.chiron.application(self.owner, self.key)["application"]["drafts"][0]
        self.assertEqual(saved["review_status"], "needs_review")
        index = self.mem.material_index(self.owner)["competency_index"]
        self.assertNotIn("C++", {r["competency"] for r in index})
        group = next(r for r in index if r["competency"].replace(" ", "") == "기록관리")
        self.assertEqual(
            {r["experience_id"]: r["source_version"] for r in group["examples"]},
            {self.a: 2, self.b: 1},
        )
        self.assertTrue(
            all(
                r["experience_id"] is None
                for r in self.chiron.application_context(self.other, self.key)["question_plan"]
            )
        )

    def test_explicit_choices_and_unrelated_custom_questions(self):
        context = self.chiron.application_context(
            self.owner, self.key, question_id="q0", experience_ids=[self.a, self.b]
        )
        self.assertEqual(context["question_plan"], [])
        self.assertEqual(
            [r["experience_id"] for r in context["experience_links"]], [self.a, self.b]
        )
        for prompt in (
            "Swift 역량을 설명하세요.",
            "R 개발 역량을 설명하세요.",
            "기술사를 소개하세요.",
            "C 역량을 설명하세요.",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(
                    self.chiron.prepare(self.owner, self.key, question={"prompt": prompt})[
                        "claims"
                    ],
                    [],
                )

    def test_exact_source_quote_requires_original_competency_field(self):
        data = {"title": "기구 제작", "action": "케이스를 제작했습니다.", "competencies": ["조립"]}
        text = "기구 제작\n케이스를 제작했습니다.\n조립"
        doc = self.mem.import_document(
            self.owner,
            "portfolio",
            "합성 인용",
            text,
            experiences=[
                {
                    k: {"value": v, "quote": v if isinstance(v, str) else v[0]}
                    for k, v in data.items()
                }
            ],
        )
        self.mem.confirm_document(self.owner, doc["id"], expected_version=1, confirmed=True)
        group = next(
            r
            for r in self.mem.material_index(self.owner)["competency_index"]
            if r["competency"] == "조립"
        )
        self.assertTrue(group["examples"][0]["document_quote_available"])


class SmallMatchingOracleTests(TestCase):
    def test_all_three_by_three_forms_against_exhaustive_assignments(self):
        questions = range(3)
        examples = range(3)
        for mask in range(1 << 9):
            edges = {q: [(1, e) for e in examples if mask & (1 << (3 * q + e))] for q in questions}
            actual = _allocate(edges)
            optimum = max(
                sum((1, e) in edges[q] for q, e in enumerate(order))
                for order in permutations(examples)
            )
            self.assertEqual(len(set(actual.values())), optimum, mask)
            self.assertTrue(all((1, e) in edges[q] for q, e in actual.items()))
