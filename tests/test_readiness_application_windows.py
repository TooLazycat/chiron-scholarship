from datetime import datetime

from chiron.collectors.extraction import extract_detail
from chiron.qualification_service import evaluate_opportunity_readiness
from chiron.readiness_recommendations import recommend_by_readiness
from chiron.scholarship import application_window

from .support import WorkspaceTest, notice, scan, source


class ReadinessApplicationWindows(WorkspaceTest):
    def test_window_filter_precedes_page_limit_and_preserves_unverified_opportunities(self):
        owner = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(owner, {"enrollment": "enrolled"})
        clock = datetime.fromisoformat("2030-03-04T19:00:00+09:00")
        schedules = {
            "open": "접수 기간: 2030.3.1 ~ 2030.3.8",
            "start_today": "접수 기간: 2030.3.4 ~ 2030.3.8",
            "future": "접수 기간: 2030.3.7 ~ 2030.3.8",
            "end_only": "접수 마감: 2030.3.9",
            "end_today": "접수 기간: 2030.3.1 ~ 2030.3.4",
            "expired": "접수 기간: 2030.2.1 ~ 2030.2.2",
        }
        ids = {}
        for key, schedule in schedules.items():
            item = notice(key, title="합성 장학 공고 " + key)
            text = f"{item.title}\n지원 자격: 재학생\n신청 요건은 상기 한 개가 전부이며 추가 조건 및 제외 대상과 첨부 파일은 없음.\n{schedule}"
            ids[key] = item.key
            self.store.apply(
                [
                    scan(
                        extract_detail(
                            item, text, source=source(), content_type="text/plain"
                        ).record
                    )
                ]
            )
        result = recommend_by_readiness(
            self.chiron, owner, as_of=clock, group="ELIGIBLE", published_window_only=True, limit=1
        )
        visible = [row for rows in result["groups"].values() for row in rows]
        self.assertEqual([row["id"] for row in visible], [ids["open"]])
        self.assertEqual(visible[0]["application_window"], "published_window")
        self.assertEqual(
            result["window_counts"],
            {
                "published_window": 1,
                "not_confirmed": 2,
                "not_open_yet": 1,
                "deadline_time_unknown": 1,
                "expired": 1,
            },
        )
        plain = recommend_by_readiness(self.chiron, owner, as_of=clock, group="ELIGIBLE")
        self.assertEqual(plain["groups"]["ELIGIBLE"][0]["id"], ids["open"])
        self.assertEqual(len(plain["groups"]["ELIGIBLE"]), 5)
        for key in ("end_only", "start_today"):
            view = evaluate_opportunity_readiness(self.chiron, owner, ids[key], as_of=clock)
            self.assertEqual(view["application_window"], "not_confirmed")

    def test_published_hours_and_conflicting_mode(self):
        clock = datetime.fromisoformat("2030-03-04T10:00:00+09:00")

        def field(date):
            return {"value": date, "precision": "datetime", "status": "VERIFIED"}

        evidence = {
            "starts_at": field("2030-03-04T10:00:00+09:00"),
            "deadline_at": field("2030-03-05T18:00:00+09:00"),
        }
        self.assertEqual(application_window({"evidence": evidence}, clock), "published_window")
        for key in ("deadline_mode", "opportunity_status"):
            conflicted = {**evidence, key: {"status": "CONFLICT"}}
            self.assertEqual(application_window({"evidence": conflicted}, clock), "not_confirmed")
