from copy import deepcopy
from datetime import datetime, timedelta
from unittest.mock import patch

from chiron.collectors.extraction import extract_detail
from chiron.core import KST, ChironError
from chiron.eligibility import check_condition
from chiron.matching import eligibility
from chiron.qualification_service import evaluate_opportunity_readiness
from chiron.readiness import assess_readiness
from chiron.readiness_recommendations import recommend_by_readiness

from .support import LATER, WorkspaceTest, notice, scan, source
from .test_qualification_readiness import DECLARATION
from .test_research_rejection_proof import END, profile

CLOCK = datetime.fromisoformat(LATER)
FUTURE = CLOCK + timedelta(microseconds=1)


class QualificationSnapshotTest(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.owner = self.chiron.memory.create_account()["token"]
        record = notice(title="장학생 모집 공고")
        source_text = "\n".join(
            [record.title, "지원 자격: 다음 한 가지 조건을 모두 충족", "① 재학생", END]
        )
        detail = extract_detail(record, source_text, source=source(), content_type="text/plain")
        self.store.apply([scan(detail.record)])
        self.item = self.store.get(record.key)

    def put(self, value, instant, previous, *, status="confirmed"):
        entry = {
            "kind": "enrollment",
            "name": "합성 학적",
            "status": status,
            "details": {"term": "2026-2", "value": value} if status == "confirmed" else {},
            "valid_from": "2026-09-01",
            "valid_until": "2026-12-31",
        }
        with patch("chiron.career_memory.now", return_value=instant.isoformat()):
            self.chiron.memory.put_qualification_record(
                self.owner, "academic", entry, expected_version=previous, confirmed=True
            )

    def test_only_observed_records_can_resolve_or_conflict(self):
        for observed in (FUTURE.isoformat(), FUTURE.astimezone(KST).isoformat(), "missing", None):
            person = profile("leave")
            person["qualification_records"][0]["updated_at"] = observed
            original = deepcopy(person)
            with self.subTest(observed=observed):
                direct = eligibility(self.item, person, clock=CLOCK)
                view = assess_readiness(self.item, person, clock=CLOCK)
                self.assertEqual(direct["decision"], "NEEDS_VERIFICATION")
                self.assertEqual(view["status"], "NEEDS_VERIFICATION")
                self.assertEqual(person, original)
        person = profile("enrolled")
        person["qualification_records"].append(
            profile("leave")["qualification_records"][0]
            | {"id": "other", "updated_at": FUTURE.isoformat()}
        )
        self.assertEqual(assess_readiness(self.item, person, clock=CLOCK)["status"], "ELIGIBLE")
        conflict = assess_readiness(self.item, person, clock=FUTURE)
        self.assertEqual(conflict["status"], "CONFLICTING_EVIDENCE")

    def test_evaluation_clock_does_not_certify_the_source_date(self):
        person = profile("leave")
        person.pop("qualification_as_of")
        for policy in ("publisher_proof", "scoped_necessity"):
            verdict = eligibility(self.item, person, clock=CLOCK, rejection_policy=policy)
            self.assertEqual(verdict["decision"], "NEEDS_VERIFICATION")
            self.assertNotIn("rejection_proof", verdict)
            for fields in (person, person | {"qualification_as_of": "2026-11-27"}):
                view = assess_readiness(self.item, fields, clock=CLOCK, rejection_policy=policy)
                self.assertEqual(view["decision"], "NEEDS_VERIFICATION")
                self.assertNotIn("rejection_proof", view)

    def test_historical_selection_permissions_and_withdrawal(self):
        self.put("enrolled", CLOCK.astimezone(KST), 0)
        self.put("leave", FUTURE, 1)

        def at(instant):
            return evaluate_opportunity_readiness(
                self.chiron, self.owner, self.item["id"], as_of=instant
            )["status"]

        self.assertEqual(at(CLOCK), "ELIGIBLE")
        self.assertEqual(at(FUTURE), "INELIGIBLE")
        verdict = self.chiron.verify_eligibility(
            self.owner, self.item["id"], clock=CLOCK, use_owner_context=True
        )
        self.assertEqual(verdict["eligibility"]["decision"], "ELIGIBLE")
        result = self.chiron.recommendations(
            self.owner, clock=CLOCK, mode="eligibility", use_owner_context=True
        )
        self.assertIn(self.item["id"], result["eligible"])
        grouped = recommend_by_readiness(self.chiron, self.owner, as_of=CLOCK)
        self.assertEqual([r["id"] for r in grouped["groups"]["ELIGIBLE"]], [self.item["id"]])
        guest = self.chiron.memory.create_account()["token"]
        view = evaluate_opportunity_readiness(self.chiron, guest, self.item["id"], as_of=CLOCK)
        self.assertEqual(view["status"], "NEEDS_VERIFICATION")
        reader = self.location / "reader"
        self.chiron.memory.grant_client(self.owner, "reader", "read_only", reader)
        with self.assertRaises(ChironError):
            evaluate_opportunity_readiness(
                self.chiron, reader.read_text().strip(), self.item["id"], as_of=CLOCK
            )
        self.put(None, FUTURE + timedelta(seconds=1), 2, status="withdrawn")
        self.assertEqual(at(CLOCK), "NEEDS_VERIFICATION")
        self.put("leave", FUTURE + timedelta(seconds=2), 3)
        self.assertEqual(at(CLOCK), "NEEDS_VERIFICATION")

    def test_period_and_future_validity_do_not_change_the_as_of_date(self):
        self.put("leave", CLOCK, 0)
        person = self.chiron.memory.decision_profile_for(self.owner, as_of=CLOCK)
        self.assertEqual(
            check_condition({"kind": "enrollment", "value": "enrolled", "term": "2026-1"}, person),
            "unknown",
        )
        person["qualification_records"][0]["valid_from"] = "2026-11-29"
        midnight = datetime(2026, 11, 29, tzinfo=KST)
        early = eligibility(self.item, person, clock=midnight - timedelta(microseconds=1))
        self.assertEqual(early["decision"], "NEEDS_VERIFICATION")
        self.assertEqual(eligibility(self.item, person, clock=midnight)["decision"], "INELIGIBLE")

    def test_nomination_observed_after_evaluation_does_not_clear_the_requirement(self):
        record = notice("tracked", title="합성 장학생 선발")
        raw = "\n".join(
            [record.title, "지원 자격: 재학생", "필수 조건: 학과 추천 필수", DECLARATION]
        )
        detail = extract_detail(record, raw, source=source(), content_type="text/plain")
        self.store.apply([scan(detail.record)])
        item = self.store.get(record.key)
        person = {"enrollment": "enrolled"}
        initial = assess_readiness(item, person, clock=CLOCK)
        key = next(r["id"] for r in initial["requirements"] if r["kind"] == "nomination")
        state = {key: {"state": "user_confirmed", "updated_at": FUTURE.isoformat()}}
        self.assertEqual(assess_readiness(item, person, state, clock=CLOCK), initial)
        self.assertEqual(assess_readiness(item, person, state, clock=FUTURE)["status"], "ELIGIBLE")

    def test_unchecked_linked_evidence_cannot_confirm_or_reject(self):
        for value in ("leave", "enrolled"):
            person = profile(value)
            person["qualification_records"][0]["evidence_fact"] = {"id": "unknown", "version": 77}
            for call in (assess_readiness, eligibility):
                self.assertEqual(
                    call(self.item, person, clock=CLOCK)["decision"], "NEEDS_VERIFICATION"
                )
