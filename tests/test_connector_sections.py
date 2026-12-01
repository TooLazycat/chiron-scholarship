import re
from unittest import TestCase

from chiron.collectors.connector_sections import numbered_sections
from chiron.collectors.extraction import extract_detail
from chiron.collectors.legacy import normalize_snapshot
from chiron.collectors.office_rows import DocumentLine

from .support import notice, source
from .test_legacy import inha_snapshot

PARAGRAPH = (
    "공식 모집 안내 1. 자격 기준 : 재학생 또는 휴학생 "
    "2. 접수기한 : 2027년 3월 1일 ~ 3월 8일 16:00 "
    "3. 선발 일정 : 2027년 3월 18일 면접 "
    "4. 장학금액 : 1인 100만원 5. 제출서류 : 신청서"
)


class NumberedTranscriptTests(TestCase):
    def test_application_range_and_qualification_have_separate_partial_excerpts(self):
        item = notice(title="학생 모집")
        result = extract_detail(
            item, item.title + "\n" + PARAGRAPH, source=source(), content_type="text/plain"
        )
        fields = result.record.evidence
        self.assertEqual(fields["eligibility"].value, "재학생 또는 휴학생")
        self.assertEqual(fields["starts_at"].value, "2027-03-01")
        self.assertEqual(fields["deadline_at"].value, "2027-03-08T07:00:00+00:00")
        self.assertEqual(fields["support_amount"].value, "1인 100만원")
        for key in ("eligibility", "starts_at", "deadline_at", "support_amount"):
            ev = fields[key]
            span = re.fullmatch(r"text line 2, normalized chars (\d+):(\d+)", ev.locator)
            self.assertIsNotNone(span)
            self.assertEqual(PARAGRAPH[int(span[1]) : int(span[2])], ev.quote)
            self.assertEqual(ev.status, "PARTIAL")
            self.assertNotIn("면접", ev.quote)
            self.assertIsNotNone(ev.content_sha256)
        self.assertFalse(result.record.requirements_complete)
        self.assertEqual(result.record.requirements, ())
        self.assertNotIn("required_rule", fields)

    def test_no_guessing_unbounded_role_contact_program_or_short_year(self):
        def line(text):
            return DocumentLine("text line 2", text)

        for text in (
            "1. 자격 기준 : 일반 2. 제출서류 : 신청서",
            "1. 자격 기준 : 학생 1. 지원 자격 : 기업 2. 접수처 : 학교",
            "트랙별 조건 " + PARAGRAPH,
        ):
            with self.subTest(text=text):
                self.assertFalse(numbered_sections(line(text)))
        self.assertFalse(numbered_sections(DocumentLine("row", PARAGRAPH, table="table 1")))
        for role, replaced in (
            (
                "eligibility",
                PARAGRAPH.replace("재학생 또는 휴학생", "재학생 문의 help@example.org"),
            ),
            ("eligibility", PARAGRAPH.replace("2. 접수기한", "3. 접수기한")),
            ("deadline_at", PARAGRAPH.replace("2027년 3월 1일 ~ 3월 8일", "27. 3. 8.")),
            ("deadline_at", PARAGRAPH.replace("접수기한", "제출기한")),
            ("deadline_at", PARAGRAPH.replace("16:00", "16:00, 면접 3월 15일")),
            ("support_amount", PARAGRAPH.replace("1인 100만원", "학부 100만원, 대학원 200만원")),
        ):
            with self.subTest(role=role, data=replaced):
                self.assertNotIn(role, [x.role for x in numbered_sections(line(replaced)) or ()])

    def test_normal_legacy_keeps_both_conflicting_dates_and_marks_window_unknown(self):
        snapshot = inha_snapshot()
        detail = snapshot["details"][0]["notice"]
        detail["content"] = PARAGRAPH
        _, [scan] = normalize_snapshot("inha", snapshot, mode="fixture")
        [record] = scan.records
        self.assertEqual(record.evidence["eligibility"].value, "재학생 또는 휴학생")
        self.assertEqual(record.evidence["eligibility"].method, "legacy-inha-numbered-text-excerpt")
        self.assertEqual(record.evidence["starts_at"].value, "2027-03-01")
        self.assertEqual(record.evidence["deadline_at"].value, "2026-12-11T08:00:00+00:00")
        self.assertEqual(record.evidence["deadline_at"].status, "CONFLICT")
        self.assertEqual(record.evidence["starts_at"].status, "CONFLICT")
        alternative = record.evidence["deadline_at_alternative_2"]
        self.assertEqual(alternative.value, "2027-03-08T07:00:00+00:00")
        self.assertIn("3월 8일 16:00", alternative.quote)
        self.assertFalse(record.requirements_complete)
        for change in (
            {"title": "다른 제목"},
            {"detail_failure": "partial"},
            {"content_truncated": True},
        ):
            with self.subTest(change=change):
                snapshot["details"][0]["notice"] = detail | change
                _, [scan] = normalize_snapshot("inha", snapshot, mode="fixture")
                self.assertNotIn("eligibility", scan.records[0].evidence)

    def test_agreement_across_timezone_and_date_precision_keeps_stronger_observation(self):
        for end, source_value, expected in (
            ("2026년 12월 11일 17:00", "2026-12-11T00:00:00+09:00", "2026-12-11T08:00:00+00:00"),
            ("2026년 12월 11일", "2026-12-11T00:00:00+09:00", "2026-12-11T08:00:00+00:00"),
        ):
            with self.subTest(end=end):
                snapshot = inha_snapshot()
                detail = snapshot["details"][0]["notice"]
                detail["deadline_at"] = source_value
                detail["content"] = PARAGRAPH.replace("2027년 3월 1일 ~ 3월 8일 16:00", end)
                _, [scan] = normalize_snapshot("inha", snapshot, mode="fixture")
                ev = scan.records[0].evidence
                self.assertEqual(
                    (ev["deadline_at"].value, ev["deadline_at"].status), (expected, "VERIFIED")
                )
                self.assertNotIn("deadline_at_alternative_2", ev)

    def test_distinct_clocks_on_same_day_conflict_even_if_original_partial(self):
        snapshot = inha_snapshot()
        detail = snapshot["details"][0]["notice"]
        detail["deadline_at"] = "2026-12-11T08:00:00+00:00"
        detail["date_evidence"] = []
        detail["content"] = PARAGRAPH.replace(
            "2027년 3월 1일 ~ 3월 8일 16:00", "2026년 12월 11일 16:00"
        )
        _, [scan] = normalize_snapshot("inha", snapshot, mode="fixture")
        ev = scan.records[0].evidence
        self.assertEqual(ev["deadline_at"].status, "CONFLICT")
        self.assertEqual(ev["deadline_at_alternative_2"].value, "2026-12-11T07:00:00+00:00")
