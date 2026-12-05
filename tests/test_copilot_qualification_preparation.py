from datetime import datetime

from chiron.application_copilot import ApplicationCopilot
from chiron.collectors.extraction import extract_detail
from chiron.copilot_access import LocalApplicationSession, set_client_access
from chiron.core import ChironError
from chiron.qualification_service import (
    evaluate_opportunity_readiness,
    update_opportunity_requirement,
)
from chiron.readiness_recommendations import recommend_by_readiness
from chiron.scheduler import schedule

from .support import WorkspaceTest, notice, scan, source


class PreparationTests(WorkspaceTest):
    def captured(self, key, condition):
        item = notice(key, title="합성 연구 지원")
        text = f"{item.title}\n지원 자격: 재학생\n필수 조건: {condition}\n신청 요건은 상기 두 개가 전부이며 추가 조건 및 제외 대상과 첨부 파일은 없음."
        self.store.apply(
            [scan(extract_detail(item, text, source=source(), content_type="text/plain").record)]
        )
        return item.key

    def test_nomination_reassessed_in_copilot_without_sharing_the_qualification_grant(self):
        owner = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(owner, {"enrollment": "enrolled"})
        key = self.captured("department", "학과 추천 필수")
        app = ApplicationCopilot(self.chiron, owner)
        app.start("scholarship", opportunity_id=key, synthetic=True)
        app.analyze("scholarship")
        before = app.status("scholarship")
        self.assertEqual(before["readiness"]["status"], "CONDITIONAL")
        self.assertFalse(before["stale_reasons"])
        detail = evaluate_opportunity_readiness(self.chiron, owner, key)
        req = next(r for r in detail["requirements"] if r["kind"] == "nomination")
        update_opportunity_requirement(
            self.chiron,
            owner,
            key,
            req["id"],
            "user_confirmed",
            expected_source_revision=detail["source_revision"],
            expected_version=0,
            confirmed=True,
        )
        after = app.status("scholarship")
        self.assertEqual(after["readiness"]["status"], "ELIGIBLE")
        self.assertIn("qualification_changed", after["stale_reasons"])
        app.analyze("scholarship")
        self.assertFalse(app.status("scholarship")["stale_reasons"])
        path = self.location / "client.token"
        self.chiron.memory.grant_client(owner, "copilot-only", "read_write", path)
        set_client_access(self.chiron.memory, owner, "copilot-only", "prepare")
        guest = LocalApplicationSession(self.chiron, path.read_text().strip())
        self.assertIsNone(guest.status("scholarship")["readiness"])
        with self.assertRaises(ChironError):
            guest.analyze("scholarship")

    def test_empty_profile_and_negative_results_visible_with_independent_group_limits(self):
        owner = self.chiron.memory.create_account()["token"]
        a = self.captured("nomination", "학과 추천 필수")
        b = self.captured("training", "전력안전 직무교육 이수 필수")
        data = recommend_by_readiness(self.chiron, owner, limit=1)
        self.assertGreaterEqual(data["matching_counts"]["NEEDS_VERIFICATION"], 2)
        self.assertEqual(len(data["groups"]["NEEDS_VERIFICATION"]), 1)
        self.chiron.memory.put_profile(owner, {"enrollment": "leave"})
        data = recommend_by_readiness(self.chiron, owner, group="INELIGIBLE")
        self.assertEqual({r["id"] for r in data["groups"]["INELIGIBLE"]}, {a, b})

    def test_title_identifies_scholarship_outside_catalog_category(self):
        owner = self.chiron.memory.create_account()["token"]
        scholarship = notice("aid", title="푸른학업 장학생 모집")
        loan = notice("loan", title="학자금 대출 신청 안내")
        self.store.apply([scan(scholarship, loan)])
        result = recommend_by_readiness(self.chiron, owner, category="scholarship")
        found = [row["id"] for bucket in result["groups"].values() for row in bucket]
        self.assertEqual(found, [scholarship.key])

    def test_schedule_observes_earlier_verified_document_deadline(self):
        item = {
            "id": "one",
            "evidence": {
                "deadline_at": {"status": "VERIFIED", "precision": "date", "value": "2030-02-09"}
            },
        }
        action = {
            "id": "letter",
            "description": "추천서 준비",
            "action": "추천서를 준비하세요.",
            "mandatory": True,
            "stage": "application",
            "status": "unknown",
            "deadline": "2030-02-03",
        }
        readiness = {
            "opportunity_id": "one",
            "application_deadline": "2030-02-09",
            "requirements": [action],
        }
        clock = datetime.fromisoformat("2030-02-01T00:00:00+09:00")
        inputs = {
            "minutes_by_requirement": {"letter": 30},
            "availability": [
                {"start": "2030-02-04T09:00:00+09:00", "end": "2030-02-04T10:00:00+09:00"}
            ],
        }

        def plan():
            return schedule(
                item, None, clock=clock, readiness=readiness, requirement_preparation=inputs
            )["preparation"]

        self.assertEqual(plan()["status"], "insufficient_time")
        inputs["availability"].append(
            {"start": "2030-02-02T09:00:00+09:00", "end": "2030-02-02T10:00:00+09:00"}
        )
        self.assertEqual(plan()["proposals"][0]["requirement_id"], "letter")
        inputs["minutes_by_requirement"] = {"other": 20}
        with self.assertRaises(ValueError):
            plan()
