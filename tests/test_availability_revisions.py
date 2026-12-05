from dataclasses import replace
from datetime import UTC, datetime

from chiron.matching import deadline_state
from chiron.notice_semantics import application_tracks
from chiron.scholarship import application_window

from .support import LATER, WorkspaceTest, scan
from .test_eligibility_revisions import capture


class AvailabilityRevisionTests(WorkspaceTest):
    def test_corrected_window_keeps_dates_in_history_and_retracts_current_decision(self):
        old = capture("접수 기간: 2027.3.1 ~ 2027.3.15")
        new = capture("접수 일정: 추후 공지")
        clock = datetime(2027, 3, 7, tzinfo=UTC)
        self.store.apply([scan(old)])
        self.assertEqual(application_window(self.store.get(old.key), clock), "published_window")
        self.store.apply([scan(new, observed=LATER)])
        current = self.store.get(old.key, history=True)
        for key in ("starts_at", "deadline_at"):
            self.assertEqual(current["evidence"][key]["status"], "PARTIAL")
            self.assertEqual(current["evidence"][key]["value"], old.evidence[key].value)
            self.assertIn(key, current["freshness"]["fields_requiring_review"])
        self.assertEqual(deadline_state(current, clock), "unknown")
        self.assertEqual(application_window(current, clock), "not_confirmed")
        self.assertEqual(len(current["versions"]), 2)

    def test_closure_in_one_program_does_not_hide_other_programs(self):
        text = "프로그램 A\n지원 자격: 재학생\n모집 상태: 마감\n프로그램 B\n지원 자격: 휴학생"
        captured = capture(text)
        self.store.apply([scan(captured)])
        current = self.store.get(captured.key)
        self.assertEqual(deadline_state(current), "unknown")
        tracks = {t["label"]: t["fields"] for t in application_tracks(current["evidence"])}
        self.assertEqual(tracks["프로그램 A"]["opportunity_status"]["value"], "closed")
        self.assertEqual(tracks["프로그램 A"]["closure_reason"]["value"], "ended")
        self.assertNotIn("opportunity_status", tracks["프로그램 B"])

    def test_common_closure_retains_its_scope_and_old_ambiguous_closure_needs_review(self):
        text = "프로그램 A\n지원 자격: 재학생\n공통\n모집 상태: 마감"
        new = capture(text)
        # Old direct collectors stored the same raw status for scoped and common labels.
        old = replace(
            new,
            evidence=new.evidence
            | {
                key: replace(new.evidence[key], method="detail-labelled-text")
                for key in ("opportunity_status", "closure_reason")
            },
        )
        self.store.apply([scan(old)])
        self.assertEqual(deadline_state(self.store.get(old.key)), "unknown")
        self.store.apply([scan(new, observed=LATER)])
        self.assertEqual(deadline_state(self.store.get(old.key)), "closed")

    def test_reversed_dates_require_review_until_corrected(self):
        from chiron.qualification_service import evaluate_opportunity_readiness
        from chiron.scheduler import schedule

        owner = self.chiron.memory.create_account()["token"]
        clock = datetime.fromisoformat("2031-04-16T12:00:00+09:00")
        old = capture("접수 시작일: 2031.4.18\n접수 마감일: 2031.4.14")
        self.store.apply([scan(old)])
        view = self.store.get(old.key)
        for key in ("starts_at", "deadline_at"):
            self.assertEqual(view["evidence"][key]["review_reason"], "application_end_before_start")
            self.assertIn(key, view["freshness"]["fields_requiring_review"])
        self.assertEqual(view["evidence"]["deadline_at"]["value"], "2031-04-14")
        self.assertEqual(deadline_state(view, clock), "unknown")
        self.assertEqual(application_window(view, clock), "not_confirmed")
        self.assertIsNone(schedule(old.storage(), None, clock=clock)["official_deadline"])
        readiness = evaluate_opportunity_readiness(self.chiron, owner, old.key, as_of=clock)
        self.assertIsNone(readiness["application_deadline"])

        corrected = capture("접수 시작일: 2031.4.12\n접수 마감일: 2031.4.24")
        self.store.apply([scan(corrected, observed=LATER)])
        new = self.store.get(old.key, history=True)
        self.assertEqual(application_window(new, clock), "published_window")
        self.assertEqual(len(new["versions"]), 2)

    def test_cross_zone_order_and_date_only_overlap(self):
        from chiron.core import EvidenceStatus
        from chiron.notice_semantics import review_application_dates

        def compare(start, end):
            fields = {
                key: {
                    "value": value,
                    "precision": "datetime" if "T" in value else "date",
                    "status": EvidenceStatus.VERIFIED,
                }
                for key, value in (("starts_at", start), ("deadline_at", end))
            }
            return review_application_dates(fields)["deadline_at"]["status"]

        self.assertEqual(
            compare("2031-04-11T23:00:00+00:00", "2031-04-11"), EvidenceStatus.CONFLICT
        )
        self.assertEqual(
            compare("2031-04-12", "2031-04-11T23:00:00+00:00"), EvidenceStatus.VERIFIED
        )
        self.assertEqual(
            compare("2031-04-12T06:00:00+00:00", "2031-04-12T11:00:00+09:00"),
            EvidenceStatus.CONFLICT,
        )
        self.assertEqual(
            compare("2031-04-12T06:00:00+00:00", "2031-04-12T15:00:00+09:00"),
            EvidenceStatus.VERIFIED,
        )

    def test_inverted_track_does_not_close_another_or_cancel_withdrawal(self):
        captured = capture(
            "프로그램 A\n접수 기간: 2031.4.18 ~ 2031.4.14\n"
            "프로그램 B\n접수 기간: 2031.4.12 ~ 2031.4.24"
        )
        self.store.apply([scan(captured)])
        tracks = {
            t["label"]: t["fields"]
            for t in application_tracks(self.store.get(captured.key)["evidence"])
        }
        day = datetime.fromisoformat("2031-04-16T12:00:00+09:00")
        self.assertEqual(deadline_state({"evidence": tracks["프로그램 A"]}, day), "unknown")
        self.assertEqual(
            application_window({"evidence": tracks["프로그램 B"]}, day), "published_window"
        )
        cancelled = capture("접수 기간: 2031.4.18 ~ 2031.4.14\n모집 상태: 취소")
        self.assertEqual(deadline_state(cancelled.storage(), day), "closed")
