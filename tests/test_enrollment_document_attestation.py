from chiron.application_copilot import ApplicationCopilot
from chiron.collectors.extraction import extract_detail
from chiron.qualification_service import (
    evaluate_opportunity_readiness,
    update_opportunity_requirement,
)

from .support import WorkspaceTest, notice, scan, source


class EnrollmentDocumentAttestation(WorkspaceTest):
    def capture(self, key, document, *, audience="재학생", closure=True):
        item = notice(key, title="합성 정밀실험 인재 모집")
        lines = [item.title, f"지원 자격: {audience}", "필수 조건: 학과 추천 필수"]
        if closure:
            lines.append(
                "신청 요건은 상기 두 개가 전부이며 추가 조건 및 제외 대상과 첨부 파일은 없음."
            )
        lines.append("제출 서류: " + document)
        record = extract_detail(
            item, "\n".join(lines), source=source(), content_type="text/plain"
        ).record
        self.store.apply([scan(record)])
        return record

    def test_closed_enrollment_list_carries_separate_document_preparation(self):
        owner = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(owner, {"enrollment": "enrolled"})
        for i, text in enumerate(("재학증명서 원본 1부", "성적증명서 사본")):
            with self.subTest(text=text):
                record = self.capture(f"simple-{i}", text)
                self.assertTrue(record.requirements_complete)
                result = evaluate_opportunity_readiness(self.chiron, owner, record.key)
                self.assertEqual(result["status"], "CONDITIONAL")
                doc = next(r for r in result["requirements"] if r["stage"] == "application")
                self.assertTrue(doc["mandatory"])
                self.assertNotEqual(doc["status"], "met")
                self.assertFalse(doc["can_resolve_eligibility"])
                self.assertEqual(doc["evidence"]["quote"], "제출 서류: " + text)

    def test_document_with_conditions_and_uncertain_coverage_stays_under_review(self):
        for i, (doc, audience, closure) in enumerate(
            (
                ("성적증명서 1부 (평균 85점 이상)", "재학생", True),
                ("재학증명서 사본 또는 학과장 추천서", "재학생", True),
                ("학과장 추천서 1부", "재학생", True),
                ("재학증명서 사본\n추가 자격은 붙임 참고", "재학생", True),
                ("성적증명서 1부\n단, 휴학생은 예외", "재학생", True),
                ("교외 실습이수 확인서", "재학생", True),
                ("재학증명서 원본 1부", "졸업생 또는 재학생", True),
                ("성적증명서 1부", "재학생", False),
            )
        ):
            with self.subTest(doc=doc, audience=audience, closure=closure):
                record = self.capture(f"limited-{i}", doc, audience=audience, closure=closure)
                self.assertFalse(record.requirements_complete)
                self.assertNotIn("requirements_attestation", record.evidence)

    def test_confirmed_nomination_does_not_clear_the_missing_application_document(self):
        owner = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(owner, {"enrollment": "enrolled"})
        record = self.capture("missing-document", "재학증명서 원본 1부")
        before = evaluate_opportunity_readiness(self.chiron, owner, record.key)
        req = next(r for r in before["requirements"] if r["kind"] == "nomination")
        result = update_opportunity_requirement(
            self.chiron,
            owner,
            record.key,
            req["id"],
            "user_confirmed",
            expected_source_revision=before["source_revision"],
            expected_version=0,
            confirmed=True,
        )
        self.assertEqual(result["assessment"]["status"], "ELIGIBLE")
        app = ApplicationCopilot(self.chiron, owner)
        app.start("packet", opportunity_id=record.key, synthetic=True)
        app.analyze("packet")
        # 합성 양식의 직전 상태를 고정해 최종 검토 게이트만 검사한다.
        with self.chiron.memory.db.transaction(write=True) as conn:
            actor = app._owner(conn)
            app._save(conn, actor, app._read(conn, actor, "packet"), "FORM_FILLED")
        final = app.ready("packet")
        self.assertEqual(final["state"], "VERIFICATION_REQUIRED")
        self.assertIn("application_requirement_pending", final["issues"])
