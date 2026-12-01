import json
import unittest
from datetime import UTC, datetime

from chiron.scheduler import schedule
from tests.test_extraction import detail


class TemporalRoles(unittest.TestCase):
    def test_seven_dates_keep_role_precision_and_local_time(self):
        rows = (
            ("신청 마감: 2026-12-11 18:00", "deadline_at", "2026-12-11T09:00:00+00:00"),
            ("증빙 서류 제출 마감일: 2026-12-12", "document_deadline", "2026-12-12"),
            ("면접 일시: 2026-12-14 오전 9시", "interview_at", "2026-12-14T00:00:00+00:00"),
            ("활동 시작일: 2026-12-20", "activity_starts_at", "2026-12-20"),
            ("활동 종료일: 2027-01-20", "activity_ends_at", "2027-01-20"),
            ("첫 근로 급여일: 2027-01-15", "first_payday", "2027-01-15"),
            ("지급 예정일: 2027-02-01", "payment_date", "2027-02-01"),
        )
        fields = detail(*(line for line, _, _ in rows)).record.evidence
        for line, field, value in rows:
            with self.subTest(field=field):
                evidence = fields[field]
                self.assertEqual((evidence.value, evidence.quote), (value, line))
                self.assertEqual(evidence.precision, "datetime" if "T" in value else "date")

    def test_interview_range_keeps_two_bounds(self):
        fields = detail("면접 일정: 2026-12-03부터 2026-12-05까지").record.evidence
        self.assertNotIn("interview_at", fields)
        self.assertEqual(
            (fields["interview_starts_at"].value, fields["interview_ends_at"].value),
            ("2026-12-03", "2026-12-05"),
        )

    def test_first_grant_payment_and_separate_programs(self):
        fields = detail(
            "프로그램 A", "첫 지급일: 2027-02-11", "프로그램 B", "지급 예정일: 2027-03-11"
        ).record.evidence
        self.assertNotIn("payment_date", fields)
        scoped = [
            json.loads(v.value) for f, v in fields.items() if f.startswith("application_scope_")
        ]
        self.assertEqual(
            [(v["field"], v["scope"], v["value"]) for v in scoped],
            [
                ("payment_date", "프로그램 A", "2027-02-11"),
                ("payment_date", "프로그램 B", "2027-03-11"),
            ],
        )


class LocalPlanning(unittest.TestCase):
    now = datetime(2026, 12, 1, tzinfo=UTC)
    request = {
        "tasks": [
            {"name": "서류", "minutes": 30, "basis": "confirmed"},
            {"name": "검토", "minutes": 20, "basis": "estimate"},
        ],
        "availability": [
            {"start": "2026-12-02T10:00:00+09:00", "end": "2026-12-02T12:00:00+09:00"}
        ],
    }

    def get(self, field, request=None):
        return schedule(
            {"evidence": {"deadline_at": field}},
            None,
            clock=self.now,
            preparation=request or self.request,
        )

    def test_deadline_clip_order_and_no_calendar_write(self):
        out = self.get(
            {"value": "2026-12-02T11:00:00+09:00", "precision": "datetime", "status": "VERIFIED"}
        )
        plan = out["preparation"]
        self.assertEqual(plan["status"], "planned")
        self.assertEqual(plan["proposals"][0]["start"], "2026-12-02T01:10:00+00:00")
        self.assertEqual(plan["proposals"][-1]["end"], "2026-12-02T02:00:00+00:00")
        self.assertEqual([x["basis"] for x in plan["proposals"]], ["confirmed", "estimate"])
        self.assertEqual(out["confirmed_events"], [])

    def test_date_only_never_invents_a_time_and_inadequate_budget_reported(self):
        out = self.get({"value": "2026-12-02", "precision": "date", "status": "VERIFIED"})
        self.assertEqual(out["official_deadline"]["value"], "2026-12-02")
        plan = out["preparation"]
        self.assertEqual(plan["boundary_basis"], "prepare_before_deadline_day_kst")
        self.assertEqual((plan["status"], len(plan["unscheduled"])), ("insufficient_time", 2))

    def test_cannot_schedule_submission_with_an_unmet_prerequisite(self):
        request = {
            **self.request,
            "availability": [
                {"start": "2026-12-02T10:00:00+09:00", "end": "2026-12-02T10:25:00+09:00"}
            ],
        }
        plan = self.get(
            {"value": "2026-12-02T12:00:00+09:00", "precision": "datetime", "status": "VERIFIED"},
            request,
        )["preparation"]
        self.assertEqual(
            (plan["status"], plan["proposals"], len(plan["unscheduled"])),
            ("insufficient_time", [], 2),
        )

    def test_overlap_offset_missing_or_unverified(self):
        field = {"value": "2026-12-02", "precision": "date", "status": "PARTIAL"}
        self.assertEqual(self.get(field)["preparation"]["status"], "deadline_unverified")
        for availability in (
            self.request["availability"] * 2,
            [{"start": "2026-12-01", "end": "2026-12-02"}],
        ):
            with self.assertRaises(ValueError):
                self.get(field, {**self.request, "availability": availability})
