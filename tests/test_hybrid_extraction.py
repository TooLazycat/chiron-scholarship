import asyncio
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chiron.cli import execute, parser
from chiron.collectors.attachments import AttachmentDocument, DocumentLine
from chiron.collectors.extraction import extract_attachment, extract_detail
from chiron.core import ChironError, Health, Record, Scan, Source, digest
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal
from chiron.integrations.mcp_server import PUBLIC_TOOLS, create_mcp
from chiron.matching import eligibility
from chiron.service import Chiron


class HybridExtractionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.chiron = Chiron(self.path)
        self.url = "https://example.edu/test/17"
        self.source = Source(
            "dev:hybrid", "합성 기관", "external", "https://example.edu/", "test", official=True
        )
        self.record = Record("17", self.url, "합성 생활비 모집", ("scholarship",), self.url)
        self.clause = "지원 자격: 다음 중 하나 충족: ① 재학생 ② 휴학생"
        self.rule = {
            "operator": "any",
            "conditions": [
                {"kind": "enrollment", "value": "leave"},
                {"kind": "enrollment", "value": "enrolled"},
            ],
        }
        self.key = self.record.key
        self.capture(self.clause)

    def capture(self, content, observed="2026-11-30T00:00:00Z"):
        record = extract_detail(
            self.record,
            self.record.title + "\n" + content,
            source=self.source,
            content_type="text/plain",
        ).record
        self.chiron.public.apply(
            [
                Scan(
                    self.source,
                    Health.WORKING,
                    observed,
                    (record,),
                    listing_parsed=True,
                    mode="fixture",
                )
            ]
        )
        return self.chiron.public.get(self.key)

    def proposal(self, task, items=None):
        return {
            "schema": PROPOSAL,
            "notice_id": task["notice_id"],
            "official_url": task["official_url"],
            "task_sha256": task["task_sha256"],
            "claims": [
                {k: s[k] for k in ("segment_id", "role", "program", "quote", "locator")}
                | {"rule": r}
                for s, r in (items if items is not None else [(task["segments"][0], self.rule)])
            ],
        }

    def test_single_clause_operator_review_is_repeatable_and_bound_to_source_revision(self):
        prior = self.chiron.public.get(self.key)
        self.assertEqual(
            eligibility(prior, {"enrollment": "graduated"})["decision"], "NEEDS_VERIFICATION"
        )
        task = extraction_task(prior)
        self.assertTrue(task["supplement_requested"])
        proposal = self.proposal(task)
        decision = review_proposal(prior, proposal)
        self.assertEqual(decision["status"], "CORROBORATED")
        self.assertFalse(decision["requirements_complete"])
        file = self.path / "proposal.json"
        file.write_text(json.dumps(proposal), encoding="utf-8")
        command = parser().parse_args(
            [
                "--data-dir",
                str(self.path),
                "apply-eligibility-proposal",
                self.key,
                str(file),
                "--confirm",
            ]
        )
        self.assertEqual(execute(command)["status"], "stored")
        self.assertEqual(execute(command)["status"], "already_stored")
        restored = Chiron(self.path).public.get(self.key)
        self.assertEqual(
            eligibility(restored, {"enrollment": "graduated"})["decision"], "INELIGIBLE"
        )
        self.assertEqual(
            eligibility(restored, {"enrollment": "enrolled"})["decision"], "NEEDS_VERIFICATION"
        )
        self.assertEqual(extraction_task(restored)["task_sha256"], task["task_sha256"])
        self.assertEqual(
            restored["notice_analysis"]["original_required_rule"],
            prior["evidence"]["required_rule"],
        )
        newer = self.capture("지원 자격: 휴학생", "2026-12-01T00:00:00Z")
        self.assertNotIn("reviewed_at", newer.get("notice_analysis", {}))
        with self.assertRaisesRegex(ChironError, "Regenerate"):
            execute(command)
        # Same title, source and clause at another official URL is a different notice.
        other = Record(
            "19", self.url + "-other", self.record.title, official_url=self.url + "-other"
        )
        second = extract_detail(
            other,
            self.record.title + "\n" + self.clause,
            source=self.source,
            content_type="text/plain",
        ).record
        self.chiron.public.apply(
            [
                Scan(
                    self.source,
                    Health.WORKING,
                    "2026-12-02T00:00:00Z",
                    (second,),
                    listing_parsed=True,
                    mode="fixture",
                )
            ]
        )
        self.assertNotIn("reviewed_at", self.chiron.public.get(other.key)["notice_analysis"])
        with self.assertRaisesRegex(ChironError, "Regenerate"):
            self.chiron.public.apply_eligibility_proposal(other.key, proposal)
        self.assertFalse((self.path / "private.sqlite3").exists())

    def test_mismatched_quotes_targets_and_schema_are_rejected_before_storage(self):
        value = self.chiron.public.get(self.key)
        task = extraction_task(value)
        for field, wrong in (
            ("program", "A"),
            ("quote", "재학생"),
            ("locator", "table row 2"),
            ("segment_id", "wrong"),
            ("role", "preferred"),
        ):
            p = self.proposal(task)
            p["claims"][0][field] = wrong
            with self.subTest(field=field), self.assertRaises(ChironError):
                self.chiron.public.apply_eligibility_proposal(self.key, p)
        p = self.proposal(task)
        p["official_url"] = "https://example.edu/test/18"
        with self.assertRaises(ChironError):
            review_proposal(value, p)
        p = self.proposal(task)
        p["claims"][0]["rule"] = {"operator": "not", "conditions": []}
        with self.assertRaises(ChironError):
            review_proposal(value, p)
        p = self.proposal(task)
        p["user_id"] = "private"
        with self.assertRaises(ChironError):
            review_proposal(value, p)
        with self.chiron.public.db.transaction() as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM eligibility_supplements").fetchone()[0], 0
            )

    def test_real_quote_does_not_validate_omitted_alternative_or_unparsed_exception(self):
        value = self.chiron.public.get(self.key)
        proposal = self.proposal(extraction_task(value))
        proposal["claims"][0]["rule"] = {"kind": "enrollment", "value": "enrolled"}
        review = review_proposal(value, proposal)
        self.assertEqual(review["status"], "CONFLICTING_EVIDENCE")
        self.assertIsNone(review["required_rule"])
        value = self.capture(
            self.clause + "\n예외 조건: 세부 기준은 선발위원회에서 정한다", "2026-12-01T00:00:00Z"
        )
        task = extraction_task(value)
        segment = next(s for s in task["segments"] if s["role"] == "required")
        review = review_proposal(value, self.proposal(task, [(segment, self.rule)]))
        self.assertEqual(review["status"], "NEEDS_VERIFICATION")
        self.assertIsNone(review["required_rule"])

    def test_attachment_and_program_are_bound_independently(self):
        value = self.capture(
            "프로그램 A\n지원 자격: 재학생\n프로그램 B\n지원 자격: 휴학생", "2026-12-01T00:00:00Z"
        )
        task = extraction_task(value)
        self.assertEqual({x["program"] for x in task["segments"]}, {"프로그램 A", "프로그램 B"})
        a, b = task["segments"]
        p = self.proposal(task, [(a, {"kind": "enrollment", "value": "enrolled"})])
        p["claims"][0]["program"] = b["program"]
        with self.assertRaises(ChironError):
            review_proposal(value, p)
        # A different document must have been linked by *this version* of the detail.
        bad = copy.deepcopy(value)
        key = next(k for k in bad["evidence"] if k.startswith("application_scope_"))
        bad["evidence"][key]["url"] = "https://example.edu/unlinked.pdf"
        self.assertIn("UNBOUND_SOURCE_SEGMENT", extraction_task(bad)["blockers"])

    def test_missing_required_segment_is_offered_and_ambiguous_context_cannot_be_applied(self):
        row = "신청할 수 있는 학생: 휴학생"
        detail = extract_detail(
            self.record,
            self.record.title + "\n" + row,
            source=self.source,
            content_type="text/plain",
        )
        self.assertNotIn("required_rule", detail.record.evidence)

        def make_value(record):
            return {
                "id": self.key,
                "title": record.title,
                "official_url": self.url,
                "evidence": record.storage()["evidence"],
            }

        task = extraction_task(make_value(detail.record))
        self.assertTrue(task["supplement_requested"])
        [segment] = task["segments"]
        self.assertEqual(
            (segment["basis"], segment["text"], segment["quote"]), ("candidate", "휴학생", row)
        )
        p = self.proposal(task, [(segment, {"kind": "enrollment", "value": "leave"})])
        self.assertEqual(review_proposal(make_value(detail.record), p)["status"], "CORROBORATED")
        # An adjacent selection note is readable by the host but cannot become a mandatory criterion.
        content = row + "\n선발 기준: 재학생 및 휴학생, 세부 사항은 별표"
        data = self.capture(content, "2026-12-01T00:00:00Z")
        task = extraction_task(data)
        self.assertIn("context", {s["role"] for s in task["segments"]})
        segment = next(
            s for s in task["segments"] if s["basis"] == "candidate" and s["role"] == "required"
        )
        p = self.proposal(task, [(segment, {"kind": "enrollment", "value": "leave"})])
        self.assertEqual(review_proposal(data, p)["status"], "NEEDS_VERIFICATION")
        with self.assertRaises(ChironError):
            self.chiron.public.apply_eligibility_proposal(self.key, p)

    def test_linked_attachment_hash_and_review_only_table(self):
        url = "https://example.edu/notice/form.pdf"
        html = f'<article><h1>{self.record.title}</h1><a href="{url}">form.pdf</a></article>'
        base = extract_detail(self.record, html, source=self.source).record

        def capture(lines, version):
            doc = AttachmentDocument("pdf", tuple(lines), digest(version))
            record = extract_attachment(base, doc, url=url, source=self.source).record
            return {
                "id": self.key,
                "title": record.title,
                "official_url": self.url,
                "evidence": record.storage()["evidence"],
            }

        a = capture([DocumentLine("page 1 line 1", self.clause)], "first")
        task = extraction_task(a)
        self.assertEqual(task["segments"][0]["attachment"], "form.pdf")
        prop = self.proposal(task)
        self.assertEqual(review_proposal(a, prop)["status"], "CORROBORATED")
        b = capture(
            [DocumentLine("page 1 table row 1", "선발 기준  1학년", "table 1", (), True)],
            "corrected",
        )
        new_task = extraction_task(b)
        self.assertTrue(new_task["supplement_requested"])
        self.assertEqual(new_task["segments"][0]["basis"], "table_review")
        with self.assertRaisesRegex(ChironError, "Regenerate"):
            review_proposal(b, prop)
        p = self.proposal(new_task, [(new_task["segments"][0], {"kind": "year_in", "value": [1]})])
        self.assertEqual(review_proposal(b, p)["status"], "NEEDS_VERIFICATION")

    def test_revised_detail_cannot_reuse_old_file_observation_at_same_address(self):
        url = "https://example.edu/file/form.pdf"
        html = f'<article><h1>{self.record.title}</h1><a href="{url}">form.pdf</a></article>'
        base = extract_detail(self.record, html, source=self.source).record
        doc = AttachmentDocument("pdf", (DocumentLine("page 1", self.clause),), digest("old"))
        old = extract_attachment(base, doc, url=url, source=self.source).record
        new = extract_detail(self.record, html + " ", source=self.source).record
        for record, day in ((old, "01"), (new, "02")):
            self.chiron.public.apply(
                [
                    Scan(
                        self.source,
                        Health.WORKING,
                        f"2026-12-{day}T00:00:00Z",
                        (record,),
                        listing_parsed=True,
                        mode="fixture",
                    )
                ]
            )
        actual = extraction_task(self.chiron.public.get(self.key))
        self.assertIn("ATTACHMENT_REVIEW_REQUIRED", actual["blockers"])
        self.assertFalse(any(s["url"] == url for s in actual["segments"]))

    def test_new_heading_reaches_public_record_and_does_not_certify_eligibility(self):
        r = Record("18", self.url + "b", self.record.title, official_url=self.url + "b")
        checked = extract_detail(
            r,
            self.record.title + "\n신청할 수 있는 학생: 휴학생",
            source=self.source,
            content_type="text/plain",
        ).record
        self.chiron.public.apply(
            [
                Scan(
                    self.source,
                    Health.WORKING,
                    "2026-12-01T00:00:00Z",
                    (checked,),
                    listing_parsed=True,
                    mode="fixture",
                )
            ]
        )
        task = extraction_task(self.chiron.public.get(r.key))
        p = self.proposal(task, [(task["segments"][0], {"kind": "enrollment", "value": "leave"})])
        self.chiron.public.apply_eligibility_proposal(r.key, p)
        stored = self.chiron.public.get(r.key)
        self.assertIsNone(stored["evidence"]["eligibility"]["value"])
        self.assertEqual(eligibility(stored, {"enrollment": "graduated"})["decision"], "INELIGIBLE")
        self.assertEqual(
            eligibility(stored, {"enrollment": "leave"})["decision"], "NEEDS_VERIFICATION"
        )
        stored["evidence"]["eligibility"]["status"] = "CONFLICT"
        self.assertEqual(
            eligibility(stored, {"enrollment": "graduated"})["decision"], "CONFLICTING_EVIDENCE"
        )

    def test_attachment_version_change_without_qualification_and_privacy_omission(self):
        url = "https://example.edu/file/form.pdf"
        html = f'<article><h1>{self.record.title}</h1><p>{self.clause}</p><a href="{url}">form.pdf</a></article>'
        base = extract_detail(self.record, html, source=self.source).record

        def task_for(version):
            doc = AttachmentDocument("pdf", (DocumentLine("page 1", "신청 양식"),), digest(version))
            row = extract_attachment(base, doc, url=url, source=self.source).record
            return extraction_task(
                {
                    "id": self.key,
                    "title": row.title,
                    "official_url": self.url,
                    "evidence": row.storage()["evidence"],
                }
            )

        self.assertNotEqual(task_for("a")["task_sha256"], task_for("b")["task_sha256"])
        self.assertIn("ATTACHMENT_REVIEW_REQUIRED", task_for("a")["blockers"])
        value = self.capture("지원 자격: 재학생, 문의 demo@example.edu", "2026-12-02T00:00:00Z")
        task = extraction_task(value)
        self.assertIn("PUBLIC_CONTACT_OMITTED", task["blockers"])
        self.assertNotIn("demo@example.edu", json.dumps(task))

    def test_exclusion_negation_and_prompt_schema_stay_consistent(self):
        from chiron.hybrid_extraction import proposal_schema

        schema_path = (
            Path(__file__).resolve().parents[1] / "benchmarks/scholarship/proposal.schema.json"
        )
        self.assertEqual(json.loads(schema_path.read_text(encoding="utf-8")), proposal_schema())
        value = self.capture(
            "지원 자격: 재학생 또는 휴학생\n제외 대상: 휴학생 제외", "2026-12-01T00:00:00Z"
        )
        task = extraction_task(value)
        p = self.proposal(
            task,
            [
                (
                    s,
                    {"kind": "enrollment", "value": "leave"}
                    if s["role"] == "excluded"
                    else self.rule,
                )
                for s in task["segments"]
            ],
        )
        result = review_proposal(value, p)
        self.assertIsNone(result["required_rule"])
        self.assertEqual(result["status"], "NEEDS_VERIFICATION")

    def test_freeze_and_readonly_and_missing_official_identity(self):
        value = self.chiron.public.get(self.key)
        p = self.proposal(extraction_task(value))
        with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}), self.assertRaises(ChironError):
            self.chiron.public.apply_eligibility_proposal(self.key, p)
        with self.assertRaises(ChironError):
            Chiron(self.path, public_read_only=True).public.apply_eligibility_proposal(self.key, p)
        value["official_url"] = None
        task = extraction_task(value)
        self.assertFalse(task["segments"])
        self.assertFalse(task["supplement_requested"])

    def test_mcp_review_default_and_task_are_read_only(self):
        try:
            import mcp  # noqa: F401
        except ImportError:
            self.skipTest("Optional MCP SDK is required")

        async def run():
            server = create_mcp(self.chiron, collection=True)
            self.assertEqual({t.name for t in await server.list_tools()}, PUBLIC_TOOLS)

            async def call(**kwargs):
                _, obj = await server.call_tool(
                    "get_opportunity_evidence", {"opportunity_id": self.key, **kwargs}
                )
                return obj

            self.assertEqual(set(await call()), {"id", "evidence"})
            task = await call(action="extraction_task")
            result = await call(action="review_proposal", proposal=self.proposal(task))
            self.assertEqual(result["status"], "CORROBORATED")
            self.assertNotIn("reviewed_at", self.chiron.public.get(self.key)["notice_analysis"])

        asyncio.run(run())
