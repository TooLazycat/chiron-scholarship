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
