from dataclasses import replace

from chiron.financial_portfolios import portfolio_member
from chiron.scholarship import assess_support
from chiron.scholarship_demo import CLOCK

from .support import WorkspaceTest, notice, scan
from .test_extraction import detail


class MixedPortfolioTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.owner = self.chiron.memory.create_account()["token"]
        self.profile = {"enrollment": "enrolled"}
        self.chiron.memory.put_financial_context(
            self.owner,
            {"prior_awards": []},
            confirmed=True,
            expected_version=0,
            profile_patch=self.profile,
        )

    def add(self, key, kind, *lines):
        item = replace(notice(key, title=f"합성 {key} {kind}"), categories=(kind,))
        record = detail(
            "신청기간: 2026-11-30 ~ 2026-12-04",
            "지원 자격: 재학생",
            "중복 신청: 가능",
            "중복 수혜: 가능",
            *lines,
            item=item,
        ).record
        self.store.apply(
            [scan(replace(record, requirements_complete=True), observed=CLOCK.isoformat())]
        )
        return item.key

    def compare(self, *ids):
        return self.chiron.scholarships(self.owner, clock=CLOCK, compare_ids=list(ids))

    def test_mixed_types_terms_and_conditional_clash_with_missing_third(self):
        grant = self.add(
            "a", "scholarship", "면접 일시: 2027-01-01 10:00 ~ 11:00", "지원 금액: 1회 10만원"
        )
        job = self.add(
            "b",
            "student_work",
            "근무 일시: 2027-01-01 09:00 ~ 12:00",
            "시급: 12000원",
            "근로 시간: 주 10시간",
        )
        internship = self.add(
            "c",
            "internship",
            "면접 일시: 추후 공지",
            "급여: 월 200만원",
            "반환 조건: 중도 포기 시 반환",
        )
        result = self.compare(grant, job, internship)
        self.assertEqual(
            result["counts"], self.chiron.scholarships(self.owner, clock=CLOCK)["counts"]
        )
        portfolio = result["portfolios"]
        members = {item["id"]: item for item in portfolio["members"]}
        self.assertEqual(members[job]["published_terms"]["hourly_wage"]["value"], "12000원")
        self.assertEqual(
            members[internship]["published_terms"]["repayment_conditions"]["value"],
            "중도 포기 시 반환",
        )
        self.assertEqual(members[internship]["kind"], "internship")
        row = portfolio["combinations"][-1]
        self.assertEqual(row["simultaneous_awards_if_selected"], "not_applicable")
        self.assertEqual(row["simultaneous_applications"], "needs_verification")
        self.assertIsNone(row["stated_one_off_total_krw_if_all_awarded"])
        self.assertEqual(row["attendance"]["status"], "overlap")
        self.assertEqual(row["attendance"]["unresolved_ids"], [internship])
        self.assertEqual(len(row["attendance"]["conflicts"]), 1)
        self.assertTrue(
            {"quote", "locator", "content_sha256"}
            <= members[job]["attendance"]["intervals"][0]["evidence"].keys()
        )

    def test_student_work_requires_award_scheme_evidence_before_combining_policies(self):
        grant = self.add("a", "scholarship")
        shift = self.add("b", "student_work", "근로 시간: 주 8시간")
        work_award = self.add("c", "student_work", "지원 유형: 근로장학금")
        ordinary = self.compare(grant, shift)["portfolios"]["combinations"][0]
        supported = self.compare(grant, work_award)["portfolios"]["combinations"][0]
        self.assertEqual(ordinary["simultaneous_awards_if_selected"], "needs_verification")
        self.assertEqual(supported["simultaneous_awards_if_selected"], "compatible")
        self.assertIsNone(supported["stated_one_off_total_krw_if_all_awarded"])

    def test_stale_or_tampered_endpoints_and_unscoped_boundary_require_review(self):
        key = self.add("a", "scholarship", "면접 일시: 2027-01-01 09:00 ~ 10:30")
        opportunity = self.store.get(key)
        fields = opportunity["evidence"]
        assessment = assess_support(opportunity, self.profile, CLOCK)
        for name, changes in (
            ("interview_starts_at", {"value": "2027-01-01T09:00:00+00:00"}),
            ("interview_starts_at", {"content_sha256": "a" * 64}),
            ("interview_ends_at", {"status": "PARTIAL"}),
            ("interview_ends_at", {"locator": "another row"}),
            ("interview_statement", {"quote": "면접 일시: 2027-01-01 09:00 ~ 10:30 (예정)"}),
        ):
            altered = fields | {name: fields[name] | changes}
            with self.subTest(field=name, changed=changes):
                member = portfolio_member(opportunity | {"evidence": altered}, assessment)
                self.assertEqual(
                    member["attendance"], {"intervals": [], "unresolved": ["interview"]}
                )
        legacy = {k: v for k, v in fields.items() if k != "interview_statement"}
        self.assertFalse(
            portfolio_member(opportunity | {"evidence": legacy}, assessment)["attendance"][
                "intervals"
            ]
        )
        scoped = fields | {
            "application_scope_123_interview_statement": fields["interview_statement"]
        }
        self.assertFalse(
            portfolio_member(opportunity | {"evidence": scoped}, assessment)["attendance"][
                "intervals"
            ]
        )

    def test_overlap_does_not_block_applying_but_withholds_conditional_total(self):
        first = self.add(
            "a", "scholarship", "면접 일시: 2027-01-01 10:00 ~ 10:45", "지원 금액: 1회 10만원"
        )
        second = self.add(
            "b", "financial_support", "면접 일시: 2027-01-01 10:44 ~ 11:00", "지원 금액: 1회 20만원"
        )
        row = self.compare(first, second)["portfolios"]["combinations"][0]
        self.assertEqual(row["simultaneous_applications"], "compatible")
        self.assertEqual(row["simultaneous_awards_if_selected"], "compatible")
        self.assertEqual(row["attendance"]["status"], "overlap")
        self.assertIsNone(row["stated_one_off_total_krw_if_all_awarded"])

    def test_conditional_living_award_dates_require_current_exact_payment_and_no_prior_awards(self):
        from chiron.financial_portfolios import compare_portfolios

        a = self.add(
            "a",
            "scholarship",
            "면접 일시: 2026-12-10 10:00 ~ 11:00",
            "지원 용도: 생활비",
            "지원 금액: 1회 10만원",
            "지급일: 2027-01-03",
        )
        b = self.add(
            "b",
            "scholarship",
            "면접 일시: 2026-12-10 11:00 ~ 12:00",
            "지원 용도: 생활비",
            "지원 금액: 1회 20만원",
            "지급일: 2027-01-05",
        )
        portfolios = self.compare(a, b)["portfolios"]
        self.assertEqual(
            portfolios["conditional_living_award_maxima"],
            [
                {"by_kst_date": "2027-01-03", "conditional_amount_krw": 100000, "options": [[a]]},
                {
                    "by_kst_date": "2027-01-05",
                    "conditional_amount_krw": 300000,
                    "options": [sorted([a, b])],
                },
            ],
        )
        members = {item["id"]: item for item in portfolios["members"]}
        for facts in ({}, {"financial_context": {"prior_awards": [{"name": "기존 장학금"}]}}):
            self.assertEqual(
                compare_portfolios(members, {a, b}, facts)["conditional_living_award_maxima"], []
            )
        opportunity = self.store.get(a)
        assessment = assess_support(opportunity, self.profile, CLOCK)
        fields = opportunity["evidence"]
        base = fields["payment_date"]
        for alternate in (
            {"payment_date": base | {"content_sha256": "0" * 64}},
            {"payment_date": base | {"value": "2027-01-04"}},
            {"payment_date": base | {"quote": "지급일: 2027-01-03 이후"}},
            {"payment_date": base | {"value": "2026-11-10", "quote": "지급일: 2026-11-10"}},
            {"result_at": base | {"value": "2027-01-04", "quote": "결과 발표일: 2027-01-04"}},
            {"application_scope_example_payment_date": base},
        ):
            with self.subTest(alternate=alternate):
                member = portfolio_member(
                    opportunity | {"evidence": fields | alternate}, assessment
                )
                self.assertIsNone(member["fixed_payment_day"])

    def test_payout_before_verified_interview_and_internal_overlap_do_not_rank(self):
        living = ("지원 용도: 생활비", "지원 금액: 1회 10만원")
        before = self.add(
            "a", "scholarship", *living, "지급일: 2027-01-05", "면접 일시: 2027-01-12 10:00 ~ 11:00"
        )
        clash = self.add(
            "b",
            "scholarship",
            *living,
            "지급일: 2027-01-20",
            "면접 일시: 2027-01-12 15:00 ~ 16:00",
            "활동 일시: 2027-01-12 15:30 ~ 17:00",
        )
        report = self.compare(before, clash)["portfolios"]
        self.assertEqual(report["conditional_living_award_maxima"], [])
        self.assertEqual(report["combinations"][0]["attendance"]["status"], "overlap")
        [collision] = report["combinations"][0]["attendance"]["conflicts"]
        self.assertEqual((collision["first_id"], collision["second_id"]), (clash, clash))
        members = {item["id"]: item for item in report["members"]}
        self.assertEqual(members[before]["published_terms"]["payment_date"]["value"], "2027-01-05")
        self.assertEqual(len(members[clash]["attendance"]["intervals"]), 2)

    def test_local_day_touching_events_and_later_work_keep_conditional_awards(self):
        living = ("지원 용도: 생활비", "지원 금액: 1회 10만원")
        touching = self.add(
            "a",
            "scholarship",
            *living,
            "지급일: 2027-01-12",
            "면접 일시: 2027-01-12 00:15 ~ 01:00",
            "근무 일시: 2027-01-12 01:00 ~ 02:00",
        )
        later_work = self.add(
            "b", "scholarship", *living, "지급일: 2027-01-10", "활동 일시: 2027-01-15 10:00 ~ 11:00"
        )
        local_next_day = self.add(
            "c", "scholarship", *living, "지급일: 2027-01-11", "면접 일시: 2027-01-12 00:05 ~ 00:15"
        )
        result = self.compare(touching, later_work, local_next_day)["portfolios"][
            "conditional_living_award_maxima"
        ]
        self.assertEqual(
            result,
            [
                {
                    "by_kst_date": "2027-01-10",
                    "conditional_amount_krw": 100000,
                    "options": [[later_work]],
                },
                {
                    "by_kst_date": "2027-01-12",
                    "conditional_amount_krw": 200000,
                    "options": [sorted([touching, later_work])],
                },
            ],
        )
