from dataclasses import replace
from datetime import timedelta

from chiron.core import Evidence, EvidenceStatus, Requirement
from chiron.matching import eligibility
from chiron.scholarship import assess_support
from chiron.scholarship_demo import CLOCK, FINANCIAL, PROFILE, seed_scholarship_demo

from .support import WorkspaceTest, notice, scan


def field(item, name, text, *, status=EvidenceStatus.VERIFIED, precision=None):
    return Evidence(text, item.url, name, "synthetic", status, precision=precision, quote=text)


class RecommendationRegressionTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.token = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_financial_context(
            self.token, FINANCIAL, confirmed=True, expected_version=0, profile_patch=PROFILE
        )
        self.keys = seed_scholarship_demo(self.chiron)

    def test_required_major_excludes_applicant_even_with_high_relevance(self):
        import json

        job = notice("major-only", title="산업공학 연구 참여자 모집")
        condition = field(job, "필수 전공", "간호학")
        tree = replace(
            condition, value=json.dumps({"kind": "major", "value": "간호학"}, ensure_ascii=False)
        )
        job = replace(
            job,
            categories=("internship",),
            evidence={"eligibility": condition, "required_rule": tree},
            requirements_complete=True,
        )
        self.store.apply([scan(job)])
        self.assertEqual(
            self.chiron.verify_eligibility(self.token, job.key)["eligibility"]["decision"],
            "INELIGIBLE",
        )
        for mode in ("ranked", "eligibility"):
            self.assertEqual(
                self.chiron.recommendations(
                    self.token, category="internship", mode=mode, clock=CLOCK
                )["items"],
                [],
            )

    def test_korean_spacing_search_is_optional_and_preserves_scope_and_token_boundaries(self):
        import unicodedata

        compact = notice("compact", title="국가장학금 신청")
        spaced = notice("spaced", title="국가 장학금 공고")
        latin = notice("latin", title="AI Data 지원금")
        punct = notice("punctuation", title="국가-장학금 모집")
        self.store.apply([scan(compact, spaced, latin, punct)])
        strict = self.chiron.search_opportunities(keyword="국가 장학금")
        self.assertEqual([row["id"] for row in strict["items"]], [spaced.key])
        query = unicodedata.normalize("NFD", "국가 장학금")
        first = self.chiron.search_opportunities(
            keyword=query, title_match="hangul_spacing", limit=1
        )
        rest = self.chiron.search_opportunities(
            keyword=query, title_match="hangul_spacing", limit=1, offset=first["next_offset"]
        )
        self.assertCountEqual(
            [r["id"] for page in (first, rest) for r in page["items"]], [compact.key, spaced.key]
        )
        self.assertIsNone(rest["next_offset"])
        financial = self.chiron.search_opportunities(
            keyword=query, mode="scholarship", title_match="hangul_spacing", source_id="campus"
        )
        self.assertCountEqual([row["id"] for row in financial["items"]], [compact.key, spaced.key])
        self.assertEqual(
            self.chiron.search_opportunities(keyword="AIData", title_match="hangul_spacing")[
                "items"
            ],
            [],
        )
        self.assertEqual(
            self.chiron.search_opportunities(
                keyword=query, category="internship", title_match="hangul_spacing"
            )["items"],
            [],
        )

    def test_neutral_living_support_survives_pool_scope_and_ranking(self):
        results = self.chiron.recommendations(self.token, clock=CLOCK, category="financial_support")
        self.assertEqual(results["eligible"], [self.keys["living"]])
        item = results["items"][0]
        self.assertEqual(item["relevance_score"], 0)
        self.assertEqual(sum(item["relevance_components"].values()), item["relevance_score"])
        self.assertEqual(item["included_by"], "financial_support")
        self.assertEqual(results["needs_verification"], [])
        self.assertEqual(
            self.chiron.recommendations(self.token, keyword="존재하지않음")["items"], []
        )
        self.assertNotIn(
            self.keys["excluded"],
            [
                row["opportunity"]["id"]
                for row in self.chiron.recommendations(self.token, clock=CLOCK)["items"]
            ],
        )

    def test_eligibility_cursor_retains_zero_score_jobs_and_separates_unknowns(self):
        known = notice("zz", title="일반 실습 일자리")
        e = field(known, "본문", "재학생")
        known = replace(
            known,
            evidence={"eligibility": e},
            requirements=(Requirement("enrollment", "enrolled"),),
            requirements_complete=True,
        )
        unknown = notice("partial", title="일반 실습 안내")
        self.store.apply([scan(known, unknown)])
        self.assertEqual(
            self.chiron.recommendations(self.token, category="general", clock=CLOCK)["items"], []
        )
        cursor, found, groups = "", [], {}
        for _ in range(3):
            result = self.chiron.recommendations(
                self.token,
                limit=1,
                category="general",
                keyword="실습",
                mode="eligibility",
                after_id=cursor,
                clock=CLOCK,
            )
            found.extend(row["opportunity"]["id"] for row in result["items"])
            for name in ("eligible", "needs_verification"):
                groups.update({key: name for key in result[name]})
            cursor = result["next_after_id"]
            if cursor is None:
                break
        self.assertIsNone(cursor)
        self.assertEqual(found, sorted([known.key, unknown.key]))
        self.assertEqual(groups, {known.key: "eligible", unknown.key: "needs_verification"})

    def test_funding_discovery_preserves_partial_types_no_false_official_url(self):
        mixed = replace(notice("ambiguous", title="지역사회 미래 디딤돌"), official_url=None)
        partial = replace(
            mixed,
            evidence={
                "funding_type": field(mixed, "본문", "생활비 보조", status=EvidenceStatus.PARTIAL)
            },
        )
        work = notice("work", title="학생 근로 모집")
        grant = notice("grant", title="청년 주거비 지원사업")
        loan = replace(notice("loan", title="학자금 대출"), categories=("financial_support",))
        interest = notice("interest", title="대학생 학자금 대출 이자 지원 공고")
        title_hint = notice("hint", title="학자금 지원구간 안내")
        self.store.apply([scan(partial, work, grant, loan, interest, title_hint)])
        seen = {i["id"]: i for i in self.chiron.search_opportunities(mode="scholarship")["items"]}
        self.assertEqual(
            seen[title_hint.key]["financial"]["classification"]["status"], "needs_verification"
        )
        self.assertEqual(seen[interest.key]["financial"]["kind"], "grant")
        self.assertEqual(seen[work.key]["financial"]["kind"], "work")
        self.assertEqual(seen[grant.key]["financial"]["kind"], "grant")
        self.assertEqual(
            seen[loan.key]["financial"]["classification"]["status"], "conflicting_evidence"
        )
        s = self.chiron.scholarships(self.token, clock=CLOCK)
        review = next(i for i in s["needs_verification"] if i["id"] == partial.key)
        self.assertEqual(review["reason"], "funding_classification_needs_verification")
        self.assertIsNone(review["financial"]["kind"])
        self.assertIsNone(review["official_url"])
        self.assertEqual(review["canonical_url"], partial.url)
        check = self.chiron.verify_eligibility(self.token, partial.key)
        self.assertIsNone(check["official_url"])
        self.assertEqual(check["financial"]["classification"]["status"], "needs_verification")
        self.assertIn("financial", self.chiron.application_context(self.token, partial.key))

    def test_scholarship_group_rank_and_current_window_pages(self):
        first = self.chiron.scholarships(self.token, limit=1, urgent=True, clock=CLOCK)
        cursor = first["next_after_id"]["eligible"]
        self.assertEqual(cursor, self.keys["living"])
        second = self.chiron.scholarships(
            self.token, limit=1, urgent=True, group="eligible", after_id=cursor, clock=CLOCK
        )
        self.assertEqual(second["eligible"][0]["id"], self.keys["work"])
        self.assertIsNone(second["next_after_id"]["eligible"])
        self.assertEqual(first["counts"], second["counts"])
        closed = self.chiron.scholarships(self.token, clock=CLOCK + timedelta(days=30))
        self.assertEqual(closed["eligible"], [])
        next_term = self.chiron.scholarships(self.token, clock=CLOCK - timedelta(days=45))
        self.assertTrue(all(i["window"] == "not_open_yet" for i in next_term["needs_verification"]))

    def test_scoped_unresolved_documents_and_exclusions_cannot_confirm_eligibility(self):
        item = self.store.get(self.keys["work"])
        profile = PROFILE | {"financial_context": FINANCIAL}
        self.assertEqual(eligibility(item, profile)["decision"], "ELIGIBLE")
        fields = item["evidence"] | {
            "attachment_table_review": {"value": "프로그램별 조건", "status": "PARTIAL"}
        }
        self.assertEqual(
            eligibility(item | {"evidence": fields}, profile)["decision"], "NEEDS_VERIFICATION"
        )
        fields = item["evidence"] | {
            "detail_table_review": {"value": "프로그램별 조건", "status": "PARTIAL"}
        }
        self.assertEqual(
            eligibility(item | {"evidence": fields}, profile)["decision"], "NEEDS_VERIFICATION"
        )
        fields = dict(item["evidence"])
        fields.pop("required_rule")
        fields["excluded_conditions"] = {"value": "타 장학금 수혜자", "status": "PARTIAL"}
        self.assertEqual(
            eligibility(item | {"evidence": fields}, profile)["decision"], "NEEDS_VERIFICATION"
        )
        fields["excluded_conditions"]["status"] = "CONFLICT"
        self.assertEqual(
            eligibility(item | {"evidence": fields}, profile)["decision"], "CONFLICTING_EVIDENCE"
        )

    def test_multiple_programs_and_conflicting_amount_period_do_not_count_as_a_grant(self):
        from chiron.financial_opportunities import money_range

        mixed = notice("multiple", title="학자금 대출 및 생활비 지원금")
        qualified = notice("paid", title="청년 주거비 지원")
        unresolved = notice("type", title="학생 지원")
        unresolved = replace(
            unresolved,
            evidence={
                "funding_type": field(
                    unresolved, "지원 유형", "생활비 보조", status=EvidenceStatus.PARTIAL
                ),
                "support_amount": field(unresolved, "지원 금액", "월 최대 70만원"),
            },
        )
        out_of_date = notice("expired", title=mixed.title, deadline="2026-01-01")
        qualified = replace(
            qualified,
            evidence={
                "support_amount": field(qualified, "지원 금액", "월 최대 70만원"),
                "payment_cycle": field(qualified, "지급 주기", "1회"),
            },
        )
        self.store.apply([scan(mixed, qualified, unresolved, out_of_date)])
        report = self.chiron.scholarships(self.token, clock=CLOCK)
        unresolved_rows = {r["id"]: r for r in report["needs_verification"]}
        self.assertEqual(
            unresolved_rows[mixed.key]["financial"]["classification"]["basis"],
            "multiple_program_kinds",
        )
        self.assertIn(out_of_date.key, [r["id"] for r in report["excluded"]])
        conflicted = unresolved_rows[qualified.key]["financial"]
        self.assertIsNone(conflicted["amount"])
        self.assertEqual(conflicted["amount_status"], "conflicting_payment_period")
        self.assertEqual(conflicted["amount_evidence"]["value"], "월 최대 70만원")
        self.assertEqual(report["value_summary"]["unclassified_amount_observations"], 1)
        self.assertEqual(
            report["value_summary"]["observed_award_amounts"], 2
        )  # Two original seed awards.
        self.assertIsNone(report["payout_total"])
        self.assertEqual(
            money_range("월 최대 70만원"),
            {"min": None, "max": 700000, "currency": "KRW", "period": "month"},
        )
        self.assertIsNone(money_range("0원~3만원"))

    def test_permission_to_apply_twice_does_not_allow_receiving_two_awards(self):
        from chiron.financial_opportunities import financial_view
        from tests.test_extraction import detail

        item = self.store.get(self.keys["living"])
        held = PROFILE | {
            "financial_context": FINANCIAL
            | {"prior_awards": [{"name": "합성 지원금", "term": "2027-1"}]}
        }
        for line, expected in (
            ("중복 지원: 가능", "unknown"),
            ("중복 수혜: 가능", "explicitly_allowed"),
            ("중복 수혜 제한: 없음", "explicitly_allowed"),
            ("중복 수혜: 제한 없음", "explicitly_allowed"),
            ("중복 지원: 가능하나 중복 수혜 불가", "restricted"),
        ):
            with self.subTest(line=line):
                fact = detail(line).record.evidence["overlap_policy"]
                fields = item["evidence"] | {
                    "overlap_policy": {
                        "value": fact.value,
                        "quote": fact.quote,
                        "status": fact.status,
                    }
                }
                candidate = item | {"evidence": fields}
                self.assertEqual(financial_view(candidate)["overlap"]["status"], expected)
                result = assess_support(candidate, held, CLOCK)
                group = "eligible" if expected == "explicitly_allowed" else "needs_verification"
                self.assertEqual(result["group"], group)

    def test_rolling_first_come_and_held_awards_are_not_assured(self):
        work = self.store.get(self.keys["work"])
        for mode, window in (
            ("rolling", "rolling_unconfirmed"),
            ("first_come", "capacity_unconfirmed"),
        ):
            fields = work["evidence"] | {"deadline_mode": {"value": mode, "status": "VERIFIED"}}
            out = assess_support(
                work | {"evidence": fields}, PROFILE | {"financial_context": FINANCIAL}, CLOCK
            )
            self.assertEqual((out["window"], out["group"]), (window, "needs_verification"))
        profile = PROFILE | {
            "financial_context": FINANCIAL
            | {"prior_awards": [{"name": "합성 지원금", "term": "2027-1"}]}
        }
        self.assertEqual(
            assess_support(work, profile, CLOCK)["reason"], "overlap_requires_confirmation"
        )
