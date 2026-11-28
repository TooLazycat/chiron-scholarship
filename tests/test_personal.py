import io
import json
from datetime import datetime

from chiron.applications import validate_claims
from chiron.core import ChironError
from chiron.demo import DEMO_NOW, seed
from chiron.integrations.rest import create_app
from chiron.matching import deadline_state, eligibility
from chiron.service import Chiron

from .support import WorkspaceTest

CLOCK = datetime.fromisoformat(DEMO_NOW)


class PersonalBase(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.keys = seed(self.chiron)
        self.a, self.b = [self.chiron.memory.create_account()["token"] for _ in range(2)]
        self.profile = {"enrollment": "enrolled", "year": 3, "major": "전력"}
        self.chiron.memory.put_profile(self.a, self.profile)
        self.chiron.memory.put_profile(self.b, {"major": "디자인", "enrollment": "graduated"})
        self.fields = {
            "title": "전력 프로젝트",
            "action": "Python으로 자료 120건을 검증했습니다.",
            "team_result": "팀이 대시보드 1개를 제작했습니다.",
            "status": "user_confirmed",
            "tags": ["전력"],
        }
        self.exp = self.chiron.memory.put_experience(self.a, self.fields)

    def _draft(self, **kwargs):
        options = kwargs or {"question_id": "demo-1"}
        return self.chiron.prepare(self.a, self.keys["energy"], **options)


class PersonalWorkflowTests(PersonalBase):
    def test_reopened_database_matches_each_user_and_keeps_all_public_data(self):
        service = Chiron(self.location)
        self.assertEqual(service.memory.read(self.a)["profile"]["year"], 3)
        result_a = service.recommendations(self.a, clock=CLOCK)["items"]
        result_b = service.recommendations(self.b, clock=CLOCK)["items"]
        self.assertEqual([item["opportunity"]["id"] for item in result_a], [self.keys["energy"]])
        self.assertEqual([item["opportunity"]["id"] for item in result_b], [self.keys["media"]])
        self.assertEqual(len(service.public.search()["items"]), 2)

    def test_missing_or_unmet_eligibility_is_distinct(self):
        energy = self.store.get(self.keys["energy"])
        self.assertEqual(eligibility(energy, self.profile)["status"], "eligible")
        self.assertEqual(eligibility(energy, {})["status"], "needs_review")
        self.assertEqual(eligibility(energy, {"enrollment": "graduated"})["status"], "ineligible")

    def test_date_only_deadline_does_not_assume_a_time(self):
        media = self.store.get(self.keys["media"])
        date_only = datetime.fromisoformat("2026-12-11T14:59:59+00:00")
        next_day = datetime.fromisoformat("2026-12-11T15:00:00+00:00")
        self.assertEqual(deadline_state(media, date_only), "deadline_time_unknown")
        self.assertEqual(deadline_state(media, next_day), "expired")

    def test_prepare_uses_facts_and_refuses_a_false_or_reassigned_claim(self):
        draft = self._draft()
        self.assertIn("120건", draft["text"])
        self.assertIn("팀 전체 성과", draft["text"])
        self.assertEqual(draft["review_status"], "pending")
        original = draft["claims"]
        self.assertTrue(validate_claims(original, {self.exp["id"]: self.exp}))
        fabricated = [original[0] | {"value": "9999건을 검증했습니다."}]
        self.assertFalse(validate_claims(fabricated, {self.exp["id"]: self.exp}))
        with self.assertRaisesRegex(ChironError, "lack confirmed evidence"):
            self.chiron.memory.save_draft(
                self.a,
                self.keys["energy"],
                draft
                | {
                    "text": draft["text"] + " 전국대회 수상.",
                },
            )

    def test_user_question_length_and_unknown_unit(self):
        text = {"prompt": "전력 프로젝트를 설명해 주세요.", "limit": 100, "unit": "utf8_bytes"}
        draft = self._draft(question=text, experience_ids=[self.exp["id"]])
        self.assertLessEqual(draft["length"], 100)
        self.assertEqual(draft["length"], len(draft["text"].encode()))
        uncertain = self._draft(question={"prompt": text["prompt"], "limit": 500})
        self.assertEqual(uncertain["state"], "needs_review")

    def test_cross_account_experience_draft_and_export_are_isolated(self):
        draft = self._draft()
        self.assertIsNone(self.chiron.memory.application(self.b, self.keys["energy"]))
        with self.assertRaisesRegex(ChironError, "Experience not found"):
            self.chiron.memory.put_experience(self.b, self.fields, key=self.exp["id"])
        with self.assertRaisesRegex(ChironError, "Draft not found"):
            self.chiron.approve_draft(self.b, self.keys["energy"], draft["id"])
        self.assertNotIn("120건", json.dumps(self.chiron.memory.export(self.b), ensure_ascii=False))

    def test_approved_draft_does_not_claim_submission(self):
        draft = self._draft()
        approved = self.chiron.approve_draft(self.a, self.keys["energy"], draft["id"])
        self.assertEqual(approved["review_status"], "approved")
        self.assertEqual(
            self.chiron.memory.application(self.a, self.keys["energy"])["status"], "drafting"
        )
        with self.assertRaises(ChironError):
            self.chiron.mark_application(self.a, self.keys["energy"], "submitted")
        result = self.chiron.mark_application(
            self.a, self.keys["energy"], "submitted", confirmed=True
        )
        self.assertEqual(result["status"], "submitted")

    def test_stale_draft_rejected_and_deleted_with_experience(self):
        draft = self._draft()
        self.chiron.memory.put_experience(
            self.a,
            self.fields | {"action": "수정한 경험입니다."},
            key=self.exp["id"],
            expected_version=1,
        )
        with self.assertRaisesRegex(ChironError, "current evidence"):
            self.chiron.approve_draft(self.a, self.keys["energy"], draft["id"])
        deletion = self.chiron.memory.delete_experience(self.a, self.exp["id"])
        self.assertEqual(deletion["drafts_removed"], 1)
        self.assertEqual(self.chiron.memory.export(self.a)["experience_versions"], [])

    def test_explicit_events_are_idempotent_and_owner_only(self):
        fields = {"kind": "interview", "value": "2026-12-12", "precision": "date"}
        self.chiron.put_event(self.a, self.keys["energy"], fields)
        self.chiron.put_event(self.a, self.keys["energy"], fields)
        events = self.chiron.application(self.a, self.keys["energy"])["schedule"][
            "confirmed_events"
        ]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["value"], "2026-12-12")
        self.assertEqual(
            self.chiron.application(self.b, self.keys["energy"])["schedule"]["confirmed_events"], []
        )

    def test_revision_conflict_export_and_account_deletion(self):
        with self.assertRaises(ChironError):
            self.chiron.memory.put_profile(self.a, {"year": 4}, expected_version=0)
        self.chiron.memory.put_profile(self.a, {"year": 4}, expected_version=1)
        self.assertEqual(len(self.chiron.memory.export(self.a)["profile_versions"]), 2)
        self.chiron.memory.delete_account(self.a)
        with self.assertRaisesRegex(ChironError, "valid session token"):
            self.chiron.memory.export(self.a)
        self.assertEqual(self.chiron.memory.read(self.b)["profile"]["major"], "디자인")

    def test_bearer_storage_contains_only_digest(self):
        self.assertNotIn(self.a.encode(), self.chiron.memory.db.path.read_bytes())


class RESTContractTests(PersonalBase):
    def request(self, path, *, method="GET", token=None, body=None, host="127.0.0.1:8787"):
        payload = json.dumps(body).encode("utf-8") if body is not None else b""
        env = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "HTTP_HOST": host,
            "CONTENT_LENGTH": str(len(payload)),
            "CONTENT_TYPE": "application/json",
            "wsgi.input": io.BytesIO(payload),
        }
        if token:
            env["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        start = []
        parts = create_app(self.chiron)(
            env, lambda status, headers: start.append((status, headers))
        )
        return start[0][0], json.loads(b"".join(parts)), dict(start[0][1])

    def test_public_and_private_routes_use_different_authorization(self):
        self.assertEqual(self.request("/v1/opportunities")[0], "200 OK")
        self.assertEqual(self.request("/v1/profile")[0], "401 Unauthorized")
        response = self.request("/v1/profile", token=self.b)
        self.assertEqual(response[1]["profile"]["major"], "디자인")
        self.assertEqual(response[2]["Cache-Control"], "no-store")
        self.assertEqual(self.request("/v1/coverage", host="evil.example")[0], "403 Forbidden")

    def test_forged_user_and_cross_tenant_write_are_rejected(self):
        fields = self.fields | {"user_id": "forged"}
        self.assertEqual(
            self.request("/v1/profile", method="PUT", token=self.b, body=fields)[0],
            "400 Bad Request",
        )
        path = f"/v1/experiences/{self.exp['id']}"
        self.assertEqual(
            self.request(path, method="PUT", token=self.b, body=self.fields)[0], "404 Not Found"
        )
        self.assertEqual(
            self.chiron.memory.read(self.a)["experiences"][0]["action"], self.fields["action"]
        )

    def test_approval_requires_literal_true(self):
        draft = self._draft()
        path = f"/v1/drafts/{self.keys['energy']}/{draft['id']}"
        self.assertEqual(
            self.request(path, method="POST", token=self.a, body={"approve": 1})[0], "409 Conflict"
        )
        self.assertEqual(
            self.request(path, method="POST", token=self.a, body={"approve": True})[0], "200 OK"
        )
