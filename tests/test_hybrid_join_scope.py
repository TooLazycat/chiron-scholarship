from unittest import TestCase

from chiron.collectors.attachments import AttachmentDocument
from chiron.collectors.extraction import extract_attachment, extract_detail
from chiron.collectors.office_rows import DocumentLine
from chiron.core import ChironError, digest
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_for_storage, review_proposal
from chiron.notice_semantics import condition_rule

from .support import notice, source

FIRST = "신청할 수 있는 학생: 재학생"
SECOND = "신청할 수 있는 학생: 휴학생"
DOCUMENT_CHOICE = "지원 자격: 다음 중 하나를 충족하는 사람\n① 재학생\n② 휴학 중인 사람\n신청 기간: 2028.3.1 ~ 2028.3.7."


def capture(body, *, attachment=None, list_attachment=False):
    item = notice("scope", title="합성 과학 인재 모집")
    official = source()
    if attachment or list_attachment:
        url = item.official_url + "/guide.pdf"
        html = (
            f"<article><h1>{item.title}</h1><p>{body}</p>"
            f'<a href="{url}">신청 안내.pdf</a></article>'
        )
        item = extract_detail(item, html, source=official).record
        if attachment:
            document = AttachmentDocument(
                "pdf", (DocumentLine("page 1 line 1", attachment),), digest(attachment)
            )
            item = extract_attachment(item, document, url=url, source=official).record
    else:
        item = extract_detail(
            item, item.title + "\n" + body, source=official, content_type="text/plain"
        ).record
    return {
        "id": item.key,
        "title": item.title,
        "official_url": item.official_url,
        "evidence": item.storage()["evidence"],
    }


def proposal(item):
    task = extraction_task(item)
    claims = []
    for segment in task["segments"]:
        claim = {k: segment[k] for k in ("segment_id", "locator", "quote", "role", "program")}
        wording = segment["text"]
        # Simulate only a cited student's status for the two numbered items.
        if segment["basis"] == "document_node":
            rule = {"kind": "enrollment", "value": "leave" if "휴학" in wording else "enrolled"}
        else:
            rule = None if segment["role"] == "context" else condition_rule(wording)
        claims.append(claim | {"rule": rule})
    return {k: task[k] for k in ("notice_id", "official_url", "task_sha256")} | {
        "schema": PROPOSAL,
        "claims": claims,
    }


class HybridJoinScope(TestCase):
    def test_missing_connective_between_captured_headings(self):
        for connector in ("또는", "및", "그 외의 지원 유형", ""):
            with self.subTest(connector=connector):
                item = capture("\n".join((FIRST, connector, SECOND)))
                answer = proposal(item)
                answer["claims"].reverse()
                result = review_proposal(item, answer)
                self.assertEqual(result["status"], "NEEDS_VERIFICATION")
                self.assertIsNone(result["required_rule"])
                self.assertIn("JOINT_LOGIC_UNCONFIRMED", result["blockers"])
                task = extraction_task(item)
                contexts = [s for s in task["segments"] if s["role"] == "context"]
                if connector in {"또는", "및"}:
                    self.assertEqual(
                        [(s["quote"], s["locator"]) for s in contexts], [(connector, "text line 3")]
                    )
                else:
                    self.assertFalse(contexts)
                statuses = {r["segment_id"]: r["status"] for r in result["claims"]}
                self.assertEqual(
                    [
                        statuses[s["segment_id"]]
                        for s in task["segments"]
                        if s["role"] == "required"
                    ],
                    ["CORROBORATED", "CORROBORATED"],
                )
                with self.assertRaises(ChironError):
                    review_for_storage(item, answer)

    def test_distinct_publisher_documents_need_a_link_between_rules(self):
        item = capture("지원 자격: 재학생", attachment="필수 조건: 대한민국 국적자")
        answer = proposal(item)
        result = review_proposal(item, answer)
        self.assertTrue(all(r["status"] == "CORROBORATED" for r in result["claims"]))
        self.assertIn("CROSS_DOCUMENT_SCOPE_UNCONFIRMED", result["blockers"])
        self.assertEqual(result["status"], "NEEDS_VERIFICATION")
        self.assertIsNone(result["required_rule"])
        with self.assertRaises(ChironError):
            review_for_storage(item, answer)
        missing = capture("지원 자격: 재학생", list_attachment=True)
        self.assertIn("ATTACHMENT_REVIEW_REQUIRED", extraction_task(missing)["blockers"])
        with self.assertRaisesRegex(ChironError, "Regenerate"):
            review_proposal(missing, answer)

    def test_proven_choice_and_same_source_mandatory_labels_survive(self):
        choice = capture(DOCUMENT_CHOICE)
        offered = proposal(choice)
        offered["claims"].reverse()
        reviewed = review_proposal(choice, offered)
        self.assertTrue(reviewed["requirements_complete"])
        self.assertEqual(reviewed["required_rule"]["operator"], "any")
        self.assertIsNone(
            review_proposal(choice, offered | {"claims": offered["claims"][:1]})["required_rule"]
        )
        single = capture(FIRST)
        reviewed = review_proposal(single, proposal(single))
        self.assertEqual(reviewed["status"], "CORROBORATED")
        self.assertFalse(reviewed["requirements_complete"])
        both = capture("지원 자격: 재학생\n필수 조건: 대한민국 국적자")
        reviewed = review_proposal(both, proposal(both))
        self.assertEqual(reviewed["required_rule"]["operator"], "all")

    def test_unrelated_exception_program_and_unsupported_claim_stay_unverified(self):
        for document in (
            FIRST + "\n단서: 지도자의 면담 결과에 따라 달라짐",
            "프로그램 A\n" + FIRST + "\n프로그램 B\n" + SECOND,
            "신청할 수 있는 학생: 지역 대표의 참여도 심사를 통과한 자",
        ):
            with self.subTest(document=document):
                item = capture(document)
                self.assertIsNone(review_proposal(item, proposal(item))["required_rule"])
