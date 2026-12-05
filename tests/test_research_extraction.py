from dataclasses import replace
from unittest import TestCase

from chiron.collectors.attachments import AttachmentDocument
from chiron.collectors.extraction import extract_attachment, extract_detail
from chiron.collectors.office_rows import DocumentLine, TableCell
from chiron.core import ChironError, digest
from chiron.research_extraction import PROPOSAL, review_scoped_proposal, scoped_extraction_task

from .support import notice, source

ENROLLED = {"kind": "enrollment", "value": "enrolled"}
LEAVE = {"kind": "enrollment", "value": "leave"}


def capture(body, *, html=True, title="합성 장학 모집"):
    record = notice("research-group", title=title)
    text = f"<article><h1>{title}</h1>{body}</article>" if html else title + "\n" + body
    return extract_detail(
        record, text, source=source(), content_type="text/html" if html else "text/plain"
    )


def grid(rows):
    return (
        "<table>"
        + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows)
        + "</table>"
    )


def answer(task, rules):
    return {
        "schema": PROPOSAL,
        "task_sha256": task["task_sha256"],
        "claims": [
            {"segment_id": s["segment_id"], "rule": rule}
            for s, rule in zip(task["segments"], rules, strict=False)
        ],
    }


class ScopedExtraction(TestCase):
    def test_group_and_role_bind_to_four_intersections_without_a_global_rule(self):
        detail = capture(
            grid(
                [
                    ("지원 자격", "지원 유형", "우대 조건"),
                    ("재학생", "일반", "대한민국 국적자"),
                    ("휴학생", "특별", "재학생"),
                ]
            )
        )
        task = scoped_extraction_task(detail)
        self.assertEqual([s["role"] for s in task["segments"]], ["qualification", "preferred"] * 2)
        wrong = {"operator": "all", "conditions": [ENROLLED, LEAVE]}
        result = review_scoped_proposal(detail, answer(task, [ENROLLED, None, wrong]))
        good, absent, bad = result["observations"]
        self.assertEqual(good["local_rule"], ENROLLED)
        self.assertEqual(
            [(k, v["cell"]) for k, v in good["citations"].items()],
            [
                ("group_header", "R1C2"),
                ("role_header", "R1C1"),
                ("group", "R2C2"),
                ("entry", "R2C1"),
            ],
        )
        self.assertEqual(absent["status"], "NEEDS_VERIFICATION")
        self.assertEqual(bad["status"], "CONFLICTING_EVIDENCE")
        self.assertEqual(len(result["missing_segment_ids"]), 1)
        self.assertIsNone(result["required_rule"])
        self.assertFalse(result["requirements_complete"])

    def test_section_local_meaning_survives_omitted_exemption_and_has_a_source_boundary(self):
        body = "1. 신청 자격\n가. 재학생\n나. 휴학생\n※ 특별 추천자는 위 조건을 면제\n2. 제출서류\n졸업생"
        detail = capture(body, html=False)
        task = scoped_extraction_task(detail)
        self.assertEqual([s["text"] for s in task["segments"]], ["재학생", "휴학생"])
        self.assertIn("FOOTNOTE_SCOPE_UNRESOLVED", task["blockers"])
        self.assertEqual(
            task["unassigned_section_notes"][0]["quote"], "※ 특별 추천자는 위 조건을 면제"
        )
        result = review_scoped_proposal(detail, answer(task, [ENROLLED, LEAVE]))
        self.assertEqual([x["local_rule"] for x in result["observations"]], [ENROLLED, LEAVE])
        self.assertEqual(result["observations"][0]["citations"]["boundary"]["quote"], "2. 제출서류")
        self.assertIsNone(result["required_rule"])
        alt = capture(body.replace("나. 휴학생", "또는\n나. 휴학생"), html=False)
        self.assertEqual(scoped_extraction_task(alt)["segments"], [])

    def test_explicit_alternative_common_row_and_scales_stay_local(self):
        detail = capture(
            grid(
                [
                    ("지원 유형", "지원 자격"),
                    ("공통", "재학생 또는 휴학생"),
                    ("일반", "직전학기 평점 3.2/4.3 이상"),
                    ("특별", "자격증 소지 추천자"),
                ]
            )
        )
        task = scoped_extraction_task(detail)
        alternative = {"operator": "any", "conditions": [ENROLLED, LEAVE]}
        grade = {
            "kind": "gpa",
            "period": "previous_term",
            "op": "gte",
            "scale": "4.3",
            "value": "3.2",
        }
        good = review_scoped_proposal(detail, answer(task, [alternative, grade, ENROLLED]))
        self.assertEqual(
            [r["local_rule"] for r in good["observations"]], [alternative, grade, None]
        )
        self.assertEqual(
            [r["citations"]["group"]["quote"] for r in good["observations"]],
            ["공통", "일반", "특별"],
        )
        bad = review_scoped_proposal(
            detail, answer(task, [alternative | {"operator": "all"}, grade | {"scale": "4.5"}])
        )
        self.assertEqual([r["status"] for r in bad["observations"]], ["CONFLICTING_EVIDENCE"] * 2)
        self.assertIsNone(good["required_rule"])

    def test_merged_ragged_duplicate_group_and_unknown_headers_defer_the_grid(self):
        rows = [("지원 유형", "지원 자격"), ("일반", "재학생"), ("특별", "휴학생")]
        for table in (
            grid(rows).replace("<td>일반", "<td rowspan='2'>일반"),
            grid([*rows[:-1], ("특별",)]),
            grid([*rows[:-1], ("일반", "휴학생")]),
            grid([("지원 유형", "해설"), *rows[1:]]),
        ):
            task = scoped_extraction_task(capture(table))
            self.assertEqual(task["segments"], [])
            self.assertIn("TABLE_SCOPE_UNRESOLVED", task["blockers"])

    def test_changed_revision_or_cross_document_response_cannot_be_replayed(self):
        body = grid([("지원 유형", "지원 자격"), ("일반", "재학생")])
        source_doc = capture(body)
        p = answer(scoped_extraction_task(source_doc), [ENROLLED])
        for fresh in [capture(body + "<p>정정 후 기준</p>"), capture(body.replace("일반", "공통"))]:
            with self.assertRaises(ChironError) as e:
                review_scoped_proposal(fresh, p)
            self.assertEqual(e.exception.code, "VERSION_CONFLICT")
        task = scoped_extraction_task(capture(body + "<p>정정 후 기준</p>"))
        self.assertIn("REVISION_SCOPE_UNCONFIRMED", task["blockers"])
        raw = p | {"claims": p["claims"] * 2}
        with self.assertRaisesRegex(ChironError, "repeated"):
            review_scoped_proposal(source_doc, raw)

    def test_linked_attachment_has_its_own_hash_and_requires_current_parent(self):
        url = notice("research-group").official_url + "/guide.pdf"
        main = capture(f'<p>붙임 참조</p><a href="{url}">공식 안내.pdf</a>')
        rows = [("지원 유형", "지원 자격"), ("일반", "재학생")]
        lines = tuple(
            DocumentLine(
                f"page 1 row {r}",
                " ".join(row),
                "office table",
                tuple(TableCell(f"R{r}C{c}", v) for c, v in enumerate(row, 1)),
            )
            for r, row in enumerate(rows, 1)
        )
        document = AttachmentDocument("pdf", lines, digest("attachment"))
        attached = extract_attachment(main.record, document, url=url, source=source())
        task = scoped_extraction_task(attached)
        self.assertEqual(task["source_sha256"], document.content_sha256)
        self.assertNotEqual(task["source_sha256"], task["notice_sha256"])
        review = review_scoped_proposal(attached, answer(task, [ENROLLED]))
        self.assertEqual(review["observations"][0]["local_rule"], ENROLLED)
        self.assertIn("CROSS_DOCUMENT_APPLICABILITY_UNCONFIRMED", task["blockers"])
        with self.assertRaisesRegex(ChironError, "unbound"):
            scoped_extraction_task(replace(attached, record=main.record))

    def test_model_material_omits_external_links_and_official_url_query(self):
        record = notice("public?contact=qa%40example.org", title="합성 자격")
        body = (
            record.title
            + "\n1. 신청 자격\n가. 재학생\n나. 안내 https://example.org/read?ref=private-value"
            "\n※ 원문 ＷＷＷ．example.org\n2. 제출서류"
        )
        detail = extract_detail(record, body, source=source(), content_type="text/plain")
        task = scoped_extraction_task(detail)
        result = review_scoped_proposal(detail, answer(task, [ENROLLED]))
        for public_output in (task, result):
            self.assertEqual(public_output["source_url_sha256"], digest(record.url))
            self.assertNotIn("qa%40", str(public_output))
            self.assertNotIn("private-value", str(public_output))
            self.assertNotIn("example.org", str(public_output))
        self.assertEqual(task["unassigned_section_notes"], [])
        self.assertEqual(result["observations"][0]["local_rule"], ENROLLED)

    def test_invalid_rule_rejected_and_null_claim_stays_local(self):
        detail = capture(grid([("지원 유형", "지원 자격"), ("일반", "재학생"), ("특별", "휴학생")]))
        task = scoped_extraction_task(detail)
        for rule in (
            {"operator": "xor", "conditions": [ENROLLED]},
            {"operator": "all"},
            {"kind": "custom", "value": True},
            {"kind": [], "value": True},
        ):
            with self.assertRaises(ChironError) as failed:
                review_scoped_proposal(detail, answer(task, [rule, LEAVE]))
            self.assertEqual(failed.exception.code, "INVALID_PROPOSAL")
        for unresolved in (None, {"kind": "unparsed", "value": "제안에만 존재하는 문자열"}):
            result = review_scoped_proposal(detail, answer(task, [unresolved, LEAVE]))
            self.assertEqual([row["local_rule"] for row in result["observations"]], [None, LEAVE])
            self.assertIsNone(result["required_rule"])
            self.assertFalse(result["requirements_complete"])
            self.assertNotIn("제안에만 존재하는 문자열", str(result))

    def test_contact_and_unstructured_layout_are_omitted(self):
        body = grid([("지원 유형", "지원 자격"), ("공식 test@example.org", "재학생")])
        task = scoped_extraction_task(capture(body))
        self.assertEqual(task["segments"], [])
        self.assertNotIn("test@example.org", str(task))
        self.assertEqual(
            scoped_extraction_task(capture("| 일반 | 재학생 |", html=False))["segments"], []
        )
