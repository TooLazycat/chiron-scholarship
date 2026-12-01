import copy
import tempfile
import unittest
from pathlib import Path

from chiron.collectors.extraction import extract_detail
from chiron.core import ChironError, Health, Record, Scan, Source
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal, supplement_policy
from chiron.matching import eligibility
from chiron.service import Chiron

CLAUSE = "지원 자격: 다음 중 하나 충족: ① 재학생 ② 휴학생"
CLOSURE = "지원 자격은 위 한 가지가 전부이며 추가 요건, 제외 기준, 첨부 서류는 없습니다."
EITHER = {
    "operator": "any",
    "conditions": [
        {"kind": "enrollment", "value": "enrolled"},
        {"kind": "enrollment", "value": "leave"},
    ],
}


class AdaptiveSourceReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.public = Chiron(self.data).public
        self.record = Record(
            "5",
            "https://example.edu/notice/5",
            "합성 모집",
            ("scholarship",),
            "https://example.edu/notice/5",
        )
        self.source = Source(
            "dev:scope", "합성 출처", "external", "https://example.edu/", "fixture", official=True
        )

    def capture(self, body, day=1):
        record = extract_detail(
            self.record,
            self.record.title + "\n" + body,
            source=self.source,
            content_type="text/plain",
        ).record
        self.public.apply(
            [
                Scan(
                    self.source,
                    Health.WORKING,
                    f"2026-12-{day:02d}T00:00:00Z",
                    (record,),
                    listing_parsed=True,
                    mode="fixture",
                )
            ]
        )
        return self.public.get(self.record.key)

    def proposal(self, task, rule):
        (segment,) = task["segments"]
        return {
            "schema": PROPOSAL,
            **{k: task[k] for k in ("notice_id", "official_url", "task_sha256")},
            "claims": [
                {k: segment[k] for k in ("segment_id", "locator", "quote", "role", "program")}
                | {"rule": rule}
            ],
        }

    def test_closed_but_unparsed_list_requires_verification_before_decision(self):
        source = self.capture(CLAUSE + "\n" + CLOSURE)
        task = extraction_task(source)
        self.assertTrue(task["supplement_requested"])
        self.assertIn("CLOSED_LIST_NOT_ATTESTED", task["reasons"])
        self.assertEqual(supplement_policy(source)["next_action"], "ANALYZE_BOUND_EXCERPTS")
        profile = {"enrollment": "leave"}
        self.assertEqual(eligibility(source, profile)["decision"], "NEEDS_VERIFICATION")
        bad = self.proposal(task, EITHER["conditions"][0])
        self.assertEqual(review_proposal(source, bad)["status"], "CONFLICTING_EVIDENCE")
        with self.assertRaises(ChironError):
            self.public.apply_eligibility_proposal(self.record.key, bad)
        self.assertNotIn("supplement_review", self.public.get(self.record.key)["notice_analysis"])
        good = self.proposal(task, EITHER)
        preview = review_proposal(source, good)
        self.assertTrue(preview["requirements_complete"])
        self.assertEqual(preview["decision_trace"]["source_completeness_after"], "COMPLETE")
        self.assertFalse(self.public.get(self.record.key)["requirements_complete"])
        receipt = self.public.apply_eligibility_proposal(self.record.key, good)
        self.assertEqual(receipt["status"], "stored")
        stored = self.public.get(self.record.key)
        matched = eligibility(stored, profile)
        unknown = eligibility(stored, {})
        self.assertEqual(matched["decision"], "ELIGIBLE")
        self.assertEqual(unknown["decision"], "NEEDS_VERIFICATION")
        comparison = matched["decision_trace"]["supplement_comparison"]
        self.assertEqual(
            (comparison["before"], comparison["after"], comparison["changed"]),
            ("NEEDS_VERIFICATION", "ELIGIBLE", True),
        )
        self.assertFalse(unknown["decision_trace"]["supplement_comparison"]["changed"])
        self.assertFalse(supplement_policy(stored)["supplement_requested"])
        self.assertEqual(supplement_policy(stored)["next_action"], "REUSE_REVIEWED_RULE")
        self.assertEqual(
            stored["notice_analysis"]["supplement_review"]["task_sha256"], task["task_sha256"]
        )
        self.assertFalse((self.data / "private.sqlite3").exists())
        changed = self.capture(CLAUSE, day=2)
        self.assertFalse(changed["requirements_complete"])
        self.assertNotIn("supplement_review", changed["notice_analysis"])
        with self.assertRaisesRegex(ChironError, "Regenerate"):
            self.public.apply_eligibility_proposal(self.record.key, good)

    def test_source_scope_and_profile_gaps_do_not_trigger_futile_model_calls(self):
        source = self.capture("지원 자격: 재학생 또는 휴학생")
        self.assertFalse(supplement_policy(source)["supplement_requested"])
        self.assertEqual(supplement_policy(source)["next_action"], "CHECK_REQUIREMENT_SCOPE")
        source = self.capture("지원 자격: 재학생 또는 휴학생\n" + CLOSURE, day=2)
        self.assertTrue(source["requirements_complete"])
        self.assertEqual(eligibility(source, {})["decision"], "NEEDS_VERIFICATION")
        self.assertFalse(extraction_task(source)["supplement_requested"])

    def test_unavailable_attachment_and_failed_refresh_need_original_source(self):
        url = self.record.official_url
        html = f"<article><h1>{self.record.title}</h1><p>{CLAUSE}</p><a href='/file.pdf'>공식 요강.pdf</a></article>"
        record = extract_detail(self.record, html, source=self.source).record
        source = {
            "id": record.key,
            "title": record.title,
            "official_url": url,
            "evidence": record.storage()["evidence"],
        }
        self.assertFalse(extraction_task(source)["supplement_requested"])
        self.assertEqual(supplement_policy(source)["next_action"], "OBTAIN_ATTACHMENT")
        # A reference without an attached file is also a source retrieval task.
        referenced = self.capture(CLAUSE + "\n※ 추가 요건은 첨부 문서 참조")
        task = extraction_task(referenced)
        self.assertFalse(task["supplement_requested"])
        self.assertEqual(task["next_action"], "OBTAIN_ATTACHMENT")
        self.assertIsNone(review_proposal(referenced, self.proposal(task, EITHER))["required_rule"])
        fresh = self.capture(CLAUSE + "\n" + CLOSURE, day=2)
        pending = self.proposal(extraction_task(fresh), EITHER)
        stale = copy.deepcopy(fresh)
        source_id = stale["freshness"]["qualification_sources"]["eligibility"]
        stale["freshness"]["latest_source_scans"][source_id]["failure_code"] = "DNS_ERROR"
        task = extraction_task(stale)
        self.assertFalse(task["supplement_requested"])
        self.assertIn("SOURCE_STALE", task["blockers"])
        with self.assertRaisesRegex(ChironError, "Regenerate"):
            review_proposal(stale, pending)
        review = review_proposal(stale, self.proposal(task, EITHER))
        self.assertIsNone(review["required_rule"])
        self.assertFalse(review["requirements_complete"])
