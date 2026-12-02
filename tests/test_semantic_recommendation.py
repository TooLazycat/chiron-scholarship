import json
from dataclasses import replace

from chiron.scholarship_demo import CLOCK
from chiron.semantic_retrieval import score_titles

from .support import WorkspaceTest, notice, scan
from .test_recommendation_rc3 import field


class SemanticRecommendationTests(WorkspaceTest):
    def test_corpus_learns_cooccurrence_without_shared_word_or_reference_synonym(self):
        pairs = [("target", "자오선"), ("bridge", "자오선 아스트롤라베"), ("noise", "치즈")]
        scores = score_titles(pairs, "아스트롤라베")
        self.assertEqual(scores["target"]["word_bm25"], 0)
        self.assertEqual(scores["target"]["korean_bm25"], 0)
        self.assertGreater(scores["target"]["context_embedding"], 0)
        self.assertEqual(scores["noise"]["fusion"], 0)
        self.assertEqual(score_titles([pairs[0], pairs[2]], "아스트롤라베")["target"]["fusion"], 0)

    def test_actual_service_applies_keyword_scope_and_exclusions_before_delivery(self):
        token = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(token, {"major": "전자공학", "interests": ["로봇"]})
        good = notice("good", title="Robot Control Engineer")
        unrelated = notice("other", title="서양 미술사")
        expired = notice("expired", title="로봇 개발자", deadline="2024-02-01")
        blocked = notice("blocked", title="로봇 제어 엔지니어")
        fact = field(blocked, "필수 전공", "간호학")
        rule = replace(
            fact, value=json.dumps({"kind": "major", "value": "간호학"}, ensure_ascii=False)
        )
        blocked = replace(
            blocked,
            requirements_complete=True,
            evidence={"eligibility": fact, "required_rule": rule},
        )
        self.store.apply([scan(good, unrelated, expired, blocked)])

        def ranked(**kwargs):
            return self.chiron.recommendations(token, mode="semantic", clock=CLOCK, **kwargs)

        explicit = ranked(keyword="로봇")
        self.assertEqual(explicit["opportunities_considered"], 4)
        self.assertEqual(explicit["candidate_selection"], "all")
        self.assertEqual([v["opportunity"]["id"] for v in explicit["items"]], [good.key])
        selected = explicit["items"][0]
        self.assertEqual(selected["retrieval"]["word_bm25"], 0)
        self.assertGreater(selected["retrieval"]["context_embedding"], 0)
        self.assertEqual(selected["eligibility"]["decision"], "NEEDS_VERIFICATION")
        self.assertEqual([r["opportunity"]["id"] for r in ranked()["items"]], [good.key])
        self.assertEqual(ranked(category="scholarship", keyword="로봇")["items"], [])
        self.assertEqual(ranked(keyword="망원경")["items"], [])

    def test_boilerplate_does_not_turn_an_unrelated_explicit_query_into_a_match(self):
        token = self.chiron.memory.create_account()["token"]
        self.store.apply([scan(notice("intern", title="하반기 제빵 인턴 모집 공고"))])
        for query in ("심해 측량 모집 공고", "모집 안내"):
            with self.subTest(query=query):
                report = self.chiron.recommendations(
                    token, mode="semantic", keyword=query, clock=CLOCK
                )
                self.assertEqual(report["items"], [])
        period = self.chiron.recommendations(token, mode="semantic", keyword="하반기", clock=CLOCK)
        self.assertEqual(len(period["items"]), 1)
        matching = self.chiron.recommendations(
            token, mode="semantic", keyword="제빵 모집 안내", clock=CLOCK
        )
        self.assertEqual(
            [r["opportunity"]["title"] for r in matching["items"]], ["하반기 제빵 인턴 모집 공고"]
        )

    def test_eligibility_and_literal_modes_keep_their_original_contracts(self):
        token = self.chiron.memory.create_account()["token"]
        item = notice("intern", title="Global Internship")
        self.store.apply([scan(item)])
        for mode in ("ranked", "eligibility"):
            report = self.chiron.recommendations(token, mode=mode, keyword="인턴", clock=CLOCK)
            self.assertEqual(report["items"], [])
        result = self.chiron.recommendations(token, mode="semantic", keyword="인턴", clock=CLOCK)
        self.assertEqual(result["items"][0]["opportunity"]["id"], item.key)
        with self.assertRaises(ValueError):
            self.chiron.recommendations(token, mode="semantic", after_id=item.key)

    def test_profile_of_other_account_cannot_supply_query_terms(self):
        first = self.chiron.memory.create_account()["token"]
        second = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(first, {"interests": ["음악"]})
        item = notice("concert", title="콘서트")
        self.store.apply([scan(item)])
        self.assertEqual(len(self.chiron.recommendations(first, mode="semantic")["items"]), 1)
        self.assertEqual(self.chiron.recommendations(second, mode="semantic")["items"], [])
