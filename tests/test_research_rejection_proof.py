from copy import deepcopy
from datetime import datetime

from chiron.collectors.extraction import extract_detail
from chiron.core import digest, json_text
from chiron.matching import eligibility
from chiron.readiness import assess_readiness
from chiron.rejection_proof import _fact_reference

from .support import BASE_TIME, LATER, WorkspaceTest, notice, scan, source
from .test_scoped_section_requirements import BASE, LOW

ALL = "지원 자격: 다음 두 가지 조건을 모두 충족"
ANY = "지원 자격: 다음 두 가지 조건 중 하나 충족"
NONE = "지원 자격: 다음 두 가지 조건 중 하나도 해당하지 않아야"
END = "별도의 요건 및 예외는 없습니다."
DAY = "2026-11-28"
DOC = "② 활동 확인서 제출 필수"


def profile(value="graduated"):
    return {
        "qualification_as_of": DAY,
        "qualification_records": [
            {
                "id": "private-record",
                "version": 3,
                "kind": "enrollment",
                "name": "private-name",
                "details": {"value": value, "term": "2026-2"},
                "status": "confirmed",
                "valid_from": "2026-09-01",
                "valid_until": "2026-12-31",
                "updated_at": "2026-11-27T10:00:00+00:00",
            },
            {
                "id": "private-period",
                "version": 1,
                "kind": "academic_term",
                "name": "학기",
                "details": {"term": "2026-2"},
                "status": "confirmed",
                "valid_from": "2026-09-01",
                "valid_until": "2026-12-31",
                "updated_at": "2026-11-27T10:00:00+00:00",
            },
        ],
    }


class RejectionProofTest(WorkspaceTest):
    def capture(self, *lines, title="장학금 선발 공고", observed=BASE_TIME):
        body = "\n".join([title, *lines])
        record = notice(digest(body)[:10], title=title)
        record = extract_detail(record, body, source=source(), content_type="text/plain").record
        self.store.apply([scan(record, observed=observed)])
        return self.store.get(record.key)

    def research(self, opp, p):
        return eligibility(
            opp, p, rejection_policy="publisher_proof", clock=datetime.fromisoformat(BASE_TIME)
        )

    def test_missing_document_fact_does_not_reverse_a_sourced_conjunction(self):
        opp = self.capture(ALL, "① 재학생", DOC, END)
        person = profile()
        self.assertEqual(eligibility(opp, person)["decision"], "NEEDS_VERIFICATION")
        result = self.research(opp, person)
        self.assertEqual(result["decision"], "INELIGIBLE")
        proof = result["rejection_proof"]
        self.assertEqual(proof["publisher_closure"]["quote"], END)
        self.assertEqual(proof["content_sha256"], opp["evidence"]["title"]["content_sha256"])
        self.assertEqual(proof["unassessed_document_paths"], ["required.conditions[1]"])
        (check,) = proof["witness"]["children"]
        self.assertEqual(check["fact_reference"]["version"], 3)
        self.assertEqual(check["quote"], "① 재학생")
        for private in ("private-name", "private-record", "graduated"):
            self.assertNotIn(private, json_text(proof))
        readiness = assess_readiness(
            opp, person, clock=datetime.fromisoformat(BASE_TIME), rejection_policy="publisher_proof"
        )
        self.assertEqual(readiness["rejection_proof"], proof)

    def test_disjunction_requires_every_alternative_and_negation_reverses_the_witness(self):
        either = self.capture(ANY, "① 재학생", "② 휴학생", END)
        missing = self.capture(ANY, "① 재학생", DOC, END)
        neither = self.capture(NONE, "① 재학생", "② 휴학생", END)
        self.assertEqual(self.research(either, profile("leave"))["decision"], "ELIGIBLE")
        proof = self.research(either, profile())["rejection_proof"]["witness"]
        self.assertEqual([c["quote"] for c in proof["children"]], ["① 재학생", "② 휴학생"])
        self.assertEqual(self.research(missing, profile())["decision"], "NEEDS_VERIFICATION")
        proof = self.research(neither, profile("enrolled"))["rejection_proof"]["witness"]
        self.assertEqual((proof["op"], proof["children"][0]["result"]), ("not", "met"))

    def test_exemptions_unknown_siblings_titles_and_partial_lists_cannot_prove_scope(self):
        for lines in (
            (ALL, "① 재학생", DOC, "다른 자격은 없습니다."),
            (ALL, "① 재학생", "② 다만 학교장 추천자는 학적 요건을 면제", END),
            (ALL, "① 재학생", "② 그 밖에 위원회가 정하는 자", END),
            (ALL, "① 재학생", DOC, END, "※ 휴학생도 특별 심사를 신청할 수 있음"),
            (ALL, "① 재학생", END),
            (ALL.replace("두 가지 ", ""), "① 재학생", DOC, END),
            ("지원 자격", "① 재학생", DOC, END),
        ):
            with self.subTest(lines=lines):
                self.assertEqual(
                    self.research(self.capture(*lines), profile())["decision"], "NEEDS_VERIFICATION"
                )
        for title in (
            "2027학년도 1학기 모집",
            "휴학생도 지원 가능한 합성 장학금",
            "복학 전형과 재학 전형 장학금",
        ):
            with self.subTest(title=title):
                opp = self.capture(ALL, "① 재학생", DOC, END, title=title)
                self.assertEqual(
                    self.research(opp, profile("leave"))["decision"], "NEEDS_VERIFICATION"
                )
        partial = self.capture(BASE)
        self.assertEqual(eligibility(partial, LOW)["decision"], "INELIGIBLE")
        self.assertEqual(self.research(partial, LOW)["decision"], "NEEDS_VERIFICATION")

    def test_academic_evidence_must_cover_the_observed_date_and_survive_withdrawal(self):
        opp = self.capture(ALL, "① 재학생", DOC, END)
        for change in (
            {"status": "withdrawn"},
            {"valid_until": "2026-04-01"},
            {"valid_from": "2027-01-01"},
            {"updated_at": LATER},
            {"evidence_current": False},
            {"version": 0},
        ):
            with self.subTest(change=change):
                person = profile("leave")
                person["qualification_records"][0].update(change)
                self.assertEqual(self.research(opp, person)["decision"], "NEEDS_VERIFICATION")
        # A review in November does not certify the applicant's April declaration.
        for previous_day in (None, "2026-04-01"):
            person = {"enrollment": "leave"}
            if previous_day:
                person["qualification_as_of"] = previous_day
            result = assess_readiness(
                opp,
                person,
                clock=datetime.fromisoformat(BASE_TIME),
                rejection_policy="publisher_proof",
            )
            self.assertEqual(result["decision"], "NEEDS_VERIFICATION")
            self.assertNotIn("rejection_proof", result)

    def test_revision_attachment_track_and_conflicts_revoke_a_previous_proof(self):
        opp = self.capture(ALL, "① 재학생", DOC, END)
        for mod in ("source", "refresh", "attachment", "track", "document", "conflict"):
            with self.subTest(mod=mod):
                current = deepcopy(opp)
                data = current["evidence"]
                if mod == "source":
                    current["freshness"]["latest_source_scans"].clear()
                if mod == "refresh":
                    current["freshness"]["latest_source_scans"]["campus"].update(
                        checked_at=LATER, failure_code="TLS"
                    )
                if mod == "attachment":
                    data["attachment_0"] = data["title"] | {
                        "value": "https://public.example.org/conditions.pdf"
                    }
                if mod == "document":
                    data["required_rule"]["content_sha256"] = "0" * 64
                if mod == "track":
                    current["notice_analysis"]["tracks"] = [{"label": "특별전형", "fields": {}}]
                if mod == "conflict":
                    data["required_rule"]["status"] = "CONFLICT"
                expected = "CONFLICTING_EVIDENCE" if mod == "conflict" else "NEEDS_VERIFICATION"
                result = self.research(current, profile())
                self.assertEqual(result["decision"], expected)
                self.assertNotIn("rejection_proof", result)

    def test_a_different_academic_term_cannot_establish_ineligibility(self):
        opp = self.capture(ALL, "① 2026년 2학기 학자금 지원구간 3구간 이하", DOC, END)

        def financial(term):
            person = profile()
            person["qualification_records"][0].update(
                kind="aid_bracket",
                details={"term": term, "value": 5},
            )
            return person

        self.assertEqual(self.research(opp, financial("2026-1"))["decision"], "NEEDS_VERIFICATION")
        proof = self.research(opp, financial("2026-2"))["rejection_proof"]
        self.assertEqual(proof["witness"]["children"][0]["fact_reference"]["term"], "2026-2")

    def test_later_financial_observations_do_not_backdate_historical_results(self):
        for term in ("2026-2", "2029-2"):
            with self.subTest(term=term):
                clause = f"① ({term}학기 기준) 학자금 지원구간 2~7구간"
                opp = self.capture(ALL, clause, DOC, END)
                person = {
                    "qualification_as_of": "2030-01-01",
                    "financial_context": {"aid_bracket": {"term": term, "value": 9}},
                }
                for mode in ("flat", "historical_replay", "later_record"):
                    if mode == "historical_replay":
                        person["qualification_as_of"] = DAY
                    if mode == "later_record":
                        record = profile()["qualification_records"][0]
                        record.update(
                            kind="aid_bracket",
                            details={"term": term, "value": 9},
                            updated_at="2029-10-01T05:00:00+00:00",
                        )
                        person["qualification_records"] = [record]
                    self.assertEqual(self.research(opp, person)["decision"], "NEEDS_VERIFICATION")

    def test_html_article_cannot_hide_a_sibling_correction(self):
        title = "장학생 모집 공고"
        record = notice(title=title)
        html = (
            f"<main><article><h1>{title}</h1><p>지원 자격: 다음 한 가지 조건을 모두 충족</p>"
            f"<ol><li>재학생</li></ol><p>{END}</p></article><p>정정 공지: 휴학생도 지원 가능</p></main>"
        )
        detail = extract_detail(record, html, source=source(), content_type="text/html")
        self.store.apply([scan(detail.record)])
        result = self.research(self.store.get(record.key), profile("leave"))
        self.assertEqual(result["decision"], "NEEDS_VERIFICATION")
        self.assertNotIn("rejection_proof", result)

    def test_intraday_future_evidence_and_unknown_time_zones_cannot_issue_a_proof(self):
        opp = self.capture(ALL, "① 재학생", DOC, END)
        for clock in (
            None,
            datetime(2026, 11, 28, 6),
            datetime.fromisoformat("2026-11-28T05:59:59+00:00"),
        ):
            result = eligibility(opp, profile(), rejection_policy="publisher_proof", clock=clock)
            self.assertEqual(result["decision"], "NEEDS_VERIFICATION")
        self.assertTrue(self.research(opp, profile())["rejection_proof"])

    def test_listing_title_must_account_for_the_entire_detail_title(self):
        record = notice(title="장학생 모집 공고")
        body = "\n".join([record.title + " | 휴학생도 지원 가능", ALL, "① 재학생", DOC, END])
        detail = extract_detail(record, body, source=source(), content_type="text/plain")
        self.store.apply([scan(detail.record)])
        result = self.research(self.store.get(record.key), profile("leave"))
        self.assertEqual(result["decision"], "NEEDS_VERIFICATION")

    def test_withdrawn_revisions_and_mismatched_enrollment_terms_are_ambiguous(self):
        opp = self.capture(ALL, "① 재학생", DOC, END)
        for case in (
            "duplicate",
            "different_period",
            "future",
            "missing_period",
            "different_current_periods",
        ):
            person = profile("leave")
            records = person["qualification_records"]
            if case == "duplicate":
                records.append(records[0] | {"status": "withdrawn", "version": 4})
            elif case == "missing_period":
                records.pop()
            elif case == "different_current_periods":
                records.append(records[1] | {"id": "other-term", "details": {"term": "2026-1"}})
            else:
                records[0]["details"]["term"] = "2029-2" if case == "future" else "2026-1"
            with self.subTest(case=case):
                self.assertEqual(self.research(opp, person)["decision"], "NEEDS_VERIFICATION")

    def test_same_year_future_semester_measurements_cannot_reject(self):
        observed = "2026-05-15T06:00:00+00:00"
        clock = datetime.fromisoformat(observed)
        opp = self.capture(
            ALL, "① 2026년 2학기 학자금 지원구간 3구간 이하", DOC, END, observed=observed
        )
        person = profile()
        person["qualification_as_of"] = observed[:10]
        for row in person["qualification_records"]:
            row.update(
                valid_from="2026-03-01",
                valid_until="2026-06-30",
                updated_at="2026-05-14T06:00:00+00:00",
            )
        measure, calendar = person["qualification_records"]
        calendar["details"]["term"] = "2026-1"
        measure.update(kind="aid_bracket", details={"term": "2026-2", "value": 5})
        result = assess_readiness(opp, person, clock=clock, rejection_policy="publisher_proof")
        self.assertEqual(result["decision"], "NEEDS_VERIFICATION")
        self.assertNotIn("rejection_proof", result)
        measure.update(
            kind="gpa",
            details={"term": "2026-2", "period": "cumulative", "value": "2.1", "scale": "4.5"},
        )
        criterion = {
            "kind": "gpa",
            "term": "2026-2",
            "period": "cumulative",
            "scale": "4.5",
            "op": "gte",
            "value": "3.0",
        }
        self.assertIsNone(_fact_reference(criterion, person, "unmet", clock))
