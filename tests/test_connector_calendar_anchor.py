from datetime import date
from unittest import TestCase

from chiron.collectors.connector_sections import numbered_sections
from chiron.collectors.legacy import normalize_snapshot
from chiron.collectors.office_rows import DocumentLine

from .test_legacy import inha_snapshot


def range_record(end_time="24:00", extra=None):
    snapshot = inha_snapshot()
    detail = snapshot["details"][0]["notice"]
    raw = f"2. 접수기한 : 2028년 12월 28일 ~ 12월 31일 {end_time}"
    detail["content"] = f"1. 지원 자격 : 재학생 {raw} ※ 우편 소인 유효 3. 문의처 : 학교"
    detail["deadline_at"] = initial = "2028-12-28T00:00:00+09:00"
    entry = {
        "date_role": "deadline_at",
        "source": "detail_body",
        "raw_date_text": raw,
        "year_source": "explicit",
        "precision": "date",
        "value": initial,
    }
    detail["date_evidence"] = [
        entry,
        entry | {"year_source": "same_range", "precision": "minute", "value": None},
    ]
    if extra:
        detail["date_evidence"].append(entry | {"raw_date_text": extra})
    _, [scan] = normalize_snapshot("inha", snapshot, mode="fixture")
    return scan.records[0].evidence


class AnchoredCalendarTests(TestCase):
    def test_two_digit_year_requires_nearby_verified_date_and_matching_weekday(self):
        text = DocumentLine(
            "line",
            "1. 지원 자격 : 학생 2. 신청 기한 : ~ 31. 1. 2. (목) 16:00 3. 제출 서류 : 신청서",
        )
        dates = [s for s in numbered_sections(text, date(2030, 12, 26)) if s.role == "deadline_at"]
        self.assertEqual(len(dates), 1)
        self.assertIn("2031. 1. 2.", dates[0].raw)
        self.assertIn("31. 1. 2.", dates[0].line.text)
        self.assertNotIn("2031", dates[0].line.text)
        for year, weekday in ((None, "목"), (date(1930, 12, 26), "목"), (date(2030, 12, 26), "수")):
            with self.subTest(year=year, weekday=weekday):
                line = DocumentLine("line", text.text.replace("목", weekday))
                self.assertNotIn("deadline_at", {s.role for s in numbered_sections(line, year)})

    def test_transposed_range_endpoint_and_civil_midnight_at_year_boundary(self):
        for clock, end in (
            ("24:00", "2028-12-31T15:00:00+00:00"),
            ("00:00", "2028-12-30T15:00:00+00:00"),
            ("18:00", "2028-12-31T09:00:00+00:00"),
        ):
            with self.subTest(clock=clock):
                fields = range_record(clock)
                self.assertEqual(fields["starts_at"].value, "2028-12-28")
                self.assertEqual(
                    (fields["deadline_at"].value, fields["deadline_at"].status), (end, "PARTIAL")
                )
                old = fields["upstream_range_start_as_deadline"]
                self.assertEqual((old.value, old.status), ("2028-12-28", "CONFLICT"))

    def test_single_day_metadata_matches_its_written_civil_date(self):
        for day, clock, expected, status in (
            ("31", "24:00", "2030-12-31T15:00:00+00:00", "VERIFIED"),
            ("31", "00:00", "2030-12-30T15:00:00+00:00", "VERIFIED"),
            ("30", "09:00", "2030-12-31", "PARTIAL"),
        ):
            with self.subTest(day=day, clock=clock):
                snapshot = inha_snapshot()
                detail = snapshot["details"][0]["notice"]
                detail["deadline_at"] = value = "2030-12-31T00:00:00+09:00"
                detail["date_evidence"][0].update(
                    value=value, raw_date_text=f"2030. 12. {day}. {clock}"
                )
                _, [scan] = normalize_snapshot("inha", snapshot, mode="fixture")
                ev = scan.records[0].evidence["deadline_at"]
                self.assertEqual((ev.value, ev.status), (expected, status))

    def test_independent_deadline_source_prevents_endpoint_recovery(self):
        fields = range_record(extra="정정 공고 마감일 2028년 12월 28일")
        self.assertNotIn("upstream_range_start_as_deadline", fields)
        self.assertEqual(fields["deadline_at"].status, "CONFLICT")
        self.assertEqual(fields["deadline_at_alternative_2"].value, "2028-12-31T15:00:00+00:00")
