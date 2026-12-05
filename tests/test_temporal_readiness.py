from datetime import datetime
from unittest import TestCase

from chiron.core import KST
from chiron.matching import deadline_state
from chiron.notice_semantics import application_tracks

from .support import notice
from .test_extraction import detail


class ApplicationDeadlineTests(TestCase):
    def test_title_round_and_selection_schedule(self):
        item = notice(title="2028년 2차 현장 실습생 모집")
        current = detail(
            "2028년 현장 실습생 2차 모집을 안내합니다.",
            "※ 1차 합격자는 지원할 수 없습니다.",
            "가. 신청기간: 2028.6.2 ~ 6.9(금) 16:30",
            "나. 면접심사: 2028.6.14 ~ 6.16",
            "다. 근로기간: 2028.7.1 ~ 8.31",
            item=item,
        ).record
        deadline = current.evidence["deadline_at"]
        self.assertEqual(
            (deadline.value, deadline.status), ("2028-06-09T07:30:00+00:00", "VERIFIED")
        )
        self.assertIn("신청기간", deadline.quote)
        self.assertNotIn("면접심사", deadline.quote)

    def test_subtracks_stay_scoped_and_secondary_dates_do_not_conflict(self):
        item = notice(title="2028년도 사업 2차 모집")
        current = detail(
            "프로그램 A",
            "학생 신청 기한: 2028.6.9",
            "면접심사: 2028.6.15 ~ 2028.6.16",
            "프로그램 B",
            "학생 신청 기한: 2028.6.21",
            item=item,
        ).record.storage()
        self.assertNotIn("deadline_at", current["evidence"])
        self.assertEqual(deadline_state(current, datetime(2028, 6, 10, tzinfo=KST)), "unknown")
        tracks = {
            track["label"]: track["fields"]["deadline_at"]
            for track in application_tracks(current["evidence"])
        }
        self.assertEqual(tracks["프로그램 A"]["value"], "2028-06-09")
        self.assertEqual(tracks["프로그램 B"]["value"], "2028-06-21")
        self.assertTrue(all(ev["status"] == "VERIFIED" for ev in tracks.values()))

    def test_other_round_in_notice_and_labeled_multiline_range(self):
        current = detail(
            "현장 직무 실습 2차 모집을 시작합니다.",
            "접수기간",
            "2028.6.2 ~ 2028.6.9",
            "3차 모집",
            "접수기간",
            "2028.6.15 ~ 2028.6.21",
            "면접기간",
            "2028.6.22 ~ 2028.6.23",
            item=notice(title="2028학년도 현장 실습 2차 모집"),
        ).record.storage()
        self.assertNotIn("deadline_at", current["evidence"])
        tracks = {
            track["label"]: track["fields"] for track in application_tracks(current["evidence"])
        }
        self.assertEqual(tracks["2차"]["deadline_at"]["value"], "2028-06-09")
        self.assertEqual(tracks["3차 모집"]["deadline_at"]["value"], "2028-06-21")
        self.assertEqual(tracks["3차 모집"]["interview_ends_at"]["value"], "2028-06-23")

    def test_local_ambiguous_clock_confirms_only_explicit_civil_day(self):
        current = detail("학생신청기한: 2028.6.9(금) 12시까지").record.storage()
        deadline = current["evidence"]["deadline_at"]
        self.assertEqual((deadline["value"], deadline["precision"]), ("2028-06-09", "date"))
        for d, expected in [(8, "upcoming"), (9, "deadline_time_unknown"), (10, "expired")]:
            self.assertEqual(deadline_state(current, datetime(2028, 6, d, tzinfo=KST)), expected)
        for clock in ("12시 UTC", "12시 +08:00", "12시 Z", "12시 75분", "자정", "24:60"):
            with self.subTest(clock=clock):
                unsafe = detail("학생신청기한: 2028.6.9(금) " + clock).record.storage()
                self.assertEqual(
                    deadline_state(unsafe, datetime(2028, 6, 11, tzinfo=KST)), "unknown"
                )

    def test_short_year_needs_matching_title_year_and_weekday(self):
        for title, written, verified in [
            ("2028학년도 교육생 모집", "28. 6. 9. (금) 17:00", True),
            ("2028학년도 교육생 모집", "28. 6. 9. (월) 17:00", False),
            ("2028학년도 교육생 모집", "6월 9일(금) 17:00", False),
            ("2028학년도 교육생 모집", "27. 6. 9. (수) 17:00", False),
            ("실습 2028시간 장학생 모집", "28. 6. 9. (금) 17:00", False),
            ("교육생 모집", "28. 6. 9. (금) 17:00", False),
        ]:
            with self.subTest(title=title, written=written):
                current = detail("접수 기한: " + written, item=notice(title=title)).record.storage()
                state = deadline_state(current, datetime(2028, 6, 10, tzinfo=KST))
                self.assertEqual(state, "expired" if verified else "unknown")
                if verified:
                    deadline = current["evidence"]["deadline_at"]
                    self.assertEqual(deadline["value"], "2028-06-09T08:00:00+00:00")
                    self.assertIn(written, deadline["quote"])

    def test_unresolved_short_year_does_not_inherit_other_endpoint_year(self):
        item = notice(title="2028학년도 실습생 모집")
        for end in ("27. 6. 9. (수)", "28. 6. 9. (월)", "27. 6. 9."):
            with self.subTest(end=end):
                current = detail("접수기간: 2028.6.1 ~ " + end, item=item).record.storage()
                self.assertEqual(
                    deadline_state(current, datetime(2028, 6, 21, tzinfo=KST)), "unknown"
                )

    def test_old_corrected_and_conflicting_deadlines(self):
        clock = datetime(2028, 6, 10, tzinfo=KST)
        before = "학생 신청 기한: 변경 전 2028.6.9(금) 12시"
        after = "학생 신청 기한: 변경 후 2028.6.14(수) 16:00"
        for lines, expected in [
            ((before,), "unknown"),
            ((before, after), "upcoming"),
            (("학생 신청 기한: 2028.6.9(금) 12시", "학생 신청 기한: 2028.6.14"), "unknown"),
            (("학과 추천 기한: 2028.6.9", "면접심사: 2028.6.12"), "unknown"),
        ]:
            with self.subTest(lines=lines):
                self.assertEqual(deadline_state(detail(*lines).record.storage(), clock), expected)
