from copy import deepcopy
from datetime import datetime

from chiron.collectors.extraction import extract_detail
from chiron.core import digest
from chiron.matching import eligibility
from chiron.readiness import assess_readiness, source_revision
from chiron.scoped_necessity import SCOPE

from .support import BASE_TIME, LATER, WorkspaceTest, notice, scan, source
from .test_research_rejection_proof import ANY, END, profile

HEAD = "공통 지원 자격"
DECLARATION = "위 각 공통 요건은 모든 신청자에게 적용되며 면제 또는 대체할 수 없습니다."
SIBLING = "② 직전 학기 GPA 3.0 이상"
BODY = [HEAD, "① 재학생", SIBLING, DECLARATION, "제출 서류", "신청서 1부"]
CLOCK = datetime.fromisoformat(BASE_TIME)


class ScopedNecessityTest(WorkspaceTest):
    def capture(self, lines=BODY, *, copied=True, title="대학교 프로그램 모집 공고"):
        raw = "\n".join([title, *lines])
        record = notice(digest(raw)[:12], title=title)
        capture = extract_detail(
            record, raw, source=source(), content_type="text/plain", capture_necessity=copied
        )
        self.store.apply([scan(capture.record)])
        return self.store.get(record.key)

    def assess(self, opp, person=None, policy="scoped_necessity"):
        return assess_readiness(
            opp, person if person is not None else profile(), clock=CLOCK, rejection_policy=policy
        )

    def test_necessary_failure_survives_unresolved_measurement_without_closing_other_conditions(
        self,
    ):
        opp = self.capture()
        self.assertEqual(self.assess(opp, policy="off")["status"], "NEEDS_VERIFICATION")
        self.assertEqual(self.assess(opp, policy="publisher_proof")["status"], "NEEDS_VERIFICATION")
        result = self.assess(opp)
        self.assertEqual(result["status"], "INELIGIBLE")
        proof = result["rejection_proof"]
        self.assertEqual(proof["policy"], "scoped_necessity")
        self.assertEqual(proof["heading"]["quote"], HEAD)
        self.assertEqual(proof["applicability"]["quote"], DECLARATION)
        self.assertEqual(proof["witness"]["predicate"], {"kind": "enrollment", "value": "enrolled"})
        self.assertEqual(proof["deferred_fields"], ["scoped_necessity_item_01"])
        self.assertEqual(self.assess(opp, profile("enrolled"))["status"], "NEEDS_VERIFICATION")
        self.assertEqual(self.assess(opp, {})["status"], "NEEDS_VERIFICATION")

    def test_old_capture_profile_tracking_and_publisher_disjunction_are_preserved(self):
        original = self.capture(copied=False)
        research = self.capture()
        self.assertNotIn(SCOPE, original["evidence"])
        self.assertIn(SCOPE, research["evidence"])
        self.assertEqual(source_revision(original), source_revision(research))
        self.assertEqual(self.assess(original, policy="off"), self.assess(research, policy="off"))
        self.assertEqual(self.assess(original)["status"], "NEEDS_VERIFICATION")
        either = self.capture([ANY, "① 재학생", "② 휴학생", END], title="장학금 모집 공고")
        old, new = self.assess(either, policy="publisher_proof"), self.assess(either)
        self.assertEqual(old["status"], "INELIGIBLE")
        self.assertEqual(new["rejection_proof"], old["rejection_proof"])

    def test_missing_exemption_alternative_and_unassigned_scope_are_reversible(self):
        for lines in (
            [HEAD, "① 재학생", SIBLING, "제출 서류", "신청서 1부"],
            [HEAD, "① 재학생", SIBLING, DECLARATION.replace("각 ", "")],
            [HEAD, "① 재학생", SIBLING, DECLARATION.replace("모든 신청자", "일반전형 신청자")],
            [HEAD, "① 재학생", SIBLING, DECLARATION.replace("또는 대체", "")],
            [HEAD, "① 재학생 또는 특별 추천자", SIBLING, DECLARATION],
            [HEAD, "① 재학생", "② 총장이 달리 정하는 자", DECLARATION],
            [*BODY, "※ 별도 전형은 휴학생도 지원 가능"],
            [*BODY, "다른 인정 조건은 첨부파일 참조"],
            [HEAD, "① 재학생", "③ 직전 학기 GPA 3.0 이상", DECLARATION],
            ["일반 전형", *BODY],
        ):
            with self.subTest(lines=lines):
                opp = self.capture(lines)
                self.assertNotIn(SCOPE, opp["evidence"])
                self.assertNotEqual(self.assess(opp)["status"], "INELIGIBLE")

    def test_otherwise_valid_withdrawal_staleness_revision_and_missing_metadata_block_a_proof(self):
        opp = self.capture()
        for change in (
            "withdrawn",
            "conflict",
            "future",
            "attachment",
            "escaped_rule",
            "changed_text",
            "missing_marker",
            "different_title",
        ):
            current, p = deepcopy(opp), profile()
            field = current["evidence"]
            if change == "withdrawn":
                p["qualification_records"][0]["status"] = "withdrawn"
            if change == "conflict":
                p["enrollment"] = "enrolled"
            if change == "future":
                p["qualification_records"][0]["updated_at"] = LATER
            if change == "attachment":
                field["attachment_1"] = field["title"] | {
                    "value": "https://public.example.org/extra.pdf"
                }
            if change == "escaped_rule":
                field["required_rule"]["value"] = '{"kind":"enrollment","value":"leave"}'
            if change == "changed_text":
                field["scoped_necessity_item_00"]["quote"] = "① 휴학생"
            if change == "missing_marker":
                del field[SCOPE]
            if change == "different_title":
                field["title"]["value"] += " 휴학생 포함"
            with self.subTest(change=change):
                self.assertNotEqual(self.assess(current, p)["status"], "INELIGIBLE")
        old = deepcopy(opp)
        old["freshness"]["latest_source_scans"]["campus"].update(
            checked_at=LATER, failure_code="TLS"
        )
        self.assertNotEqual(self.assess(old)["status"], "INELIGIBLE")
        self.assertNotIn(
            "rejection_proof", eligibility(opp, profile(), rejection_policy="scoped_necessity")
        )

    def test_failed_recapture_and_html_sibling_correction_have_no_scope_witness(self):
        title = "프로그램 모집 공고"
        record = notice(title=title)
        old = extract_detail(
            record,
            "\n".join([title, *BODY]),
            source=source(),
            content_type="text/plain",
            capture_necessity=True,
        )
        self.assertIn(SCOPE, old.record.evidence)
        for body, mime in (
            ("다른 공고\n" + BODY[0], "text/plain"),
            (
                f"<main><article><h1>{title}</h1>"
                + "".join(f"<p>{line}</p>" for line in BODY)
                + "</article><p>정정 안내. 휴학생도 지원 가능</p></main>",
                "text/html",
            ),
        ):
            current = extract_detail(
                old.record, body, source=source(), content_type=mime, capture_necessity=True
            )
            self.assertNotIn(SCOPE, current.record.evidence)
