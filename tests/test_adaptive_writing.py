import unittest
from unittest.mock import Mock

from chiron.adaptive_writing import review_writing, writing_plan, writing_request
from chiron.core import ChironError


def stored_record(maximum=1000):
    a, b = "12건을 검토했습니다.", "팀은 검토했습니다."
    return {
        "application_version": 4,
        "base_sha256": "f" * 64,
        "scope": {"kinds": ["cover_letter"], "question_ids": ["q1"]},
        "target_role": "합성 점검 담당",
        "questions": {"q1": "검토 과정을 서술하세요."},
        "question_budgets": {
            "q1": {
                "minimum": {},
                "maximum": {"characters": maximum},
                "current": {"characters": len(a + "\n" + b)},
                "review": [],
            }
        },
        "phrases": [
            {
                "id": k,
                "text": text,
                "field": field,
                "kind": "cover_letter",
                "question_id": "q1",
                "sources": [{"source_id": "private-internal-id", "locator": "private-position"}],
            }
            for k, text, field in [("a", a, "action"), ("b", b, "team_result")]
        ],
    }


class AdaptiveWriting(unittest.TestCase):
    def test_same_confirmed_action_remains_retrievable_across_polite_endings(self):
        from chiron.career_matching import _hits

        for text in ("안내문을 교정했습니다", "안내문을 교정하였습니다", "안내문을 교정하였고"):
            self.assertEqual(_hits({"교정"}, text, set()), {"교정"})
        self.assertEqual(_hits({"교정"}, "안내문을 교정하지 않았습니다", set()), set())

    def setUp(self):
        self.record = stored_record()
        self.proposal = {
            "scope": self.record["scope"],
            "schema": "chiron.polish-proposal/1",
            "base_sha256": self.record["base_sha256"],
            "edits": [],
        }
        self.record["proposal_template"] = self.proposal
        self.app = Mock()
        self.app.polish_handoff.return_value = self.record

    def test_disclosure_and_role_specific_routing(self):
        kinds = ["resume", "portfolio", "experience", "cover_letter"]
        selection = writing_plan(kinds, ["humanize-korean", "im-poet", "k-humanizer", "other"])
        routes = {r["kind"]: r["skill"] for r in selection["routes"]}
        self.assertEqual(
            routes,
            {
                "resume": "k-humanizer",
                "experience": "k-humanizer",
                "cover_letter": "im-poet",
                "portfolio": "im-poet",
            },
        )
        self.assertEqual(len({r["instruction"] for r in selection["routes"]}), 4)
        self.assertEqual(writing_plan(kinds)["mode"], "manual_handoff")
        self.assertTrue(
            all(
                r["skill"] == "humanize-korean"
                for r in writing_plan(kinds, ["humanize-korean"])["routes"]
            )
        )
        with self.assertRaises(ChironError):
            writing_request(self.app, "x", kinds=["cover_letter"])
        self.app.polish_handoff.assert_not_called()
        payload = writing_request(
            self.app,
            "x",
            kinds=["cover_letter"],
            question_ids=["q1"],
            available_skills=["im-poet"],
            confirmed=True,
        )
        self.assertEqual(payload["tasks"][0]["questions"][0]["maximum"], {"characters": 1000})
        self.assertNotIn("private-internal-id", str(payload))
        self.assertNotIn("private-position", str(payload))

    def test_host_catalog_names_preserve_scope_and_document_intensity(self):
        catalog = ["im-poet:im-poet", "K-Humanizer", "humanize-korean"]
        kinds = ["resume", "experience", "cover_letter", "portfolio"]
        by_kind = {r["kind"]: r for r in writing_plan(kinds, catalog)["routes"]}
        for kind in ("cover_letter", "portfolio"):
            self.assertEqual(by_kind[kind]["catalog_name"], "im-poet:im-poet")
            self.assertEqual(by_kind[kind]["skill"], "im-poet")
            self.assertEqual(by_kind[kind]["intensity"], "targeted")
        self.assertIn("지원동기", by_kind["cover_letter"]["instruction"])
        for kind in ("resume", "experience"):
            self.assertEqual(by_kind[kind]["catalog_name"], "K-Humanizer")
            self.assertEqual(by_kind[kind]["intensity"], "light")
        impostors = [
            "unrelated:im-poet",
            "im-poetry",
            "/tmp/im-poet",
            "https://example.org/im-poet",
        ]
        result = writing_plan(kinds, impostors)
        self.assertEqual(result["mode"], "manual_handoff")
        self.assertTrue(all(r["catalog_name"] is None for r in result["routes"]))
        direct = writing_plan(["cover_letter"], [*catalog, "im-poet"])["routes"][0]
        self.assertEqual(direct["catalog_name"], "im-poet")

    def test_request_describes_edits_that_can_be_sent_for_review(self):
        payload = writing_request(self.app, "x", kinds=["cover_letter"], confirmed=True)
        schema = payload["edit_item_schema"]
        self.assertEqual(set(schema["properties"]), {"id", "text"})
        self.assertEqual(set(schema["required"]), {"id", "text"})
        self.assertFalse(schema["additionalProperties"])
        template = payload["proposal_template"]
        self.assertEqual(template["edits"], [])
        phrase = payload["tasks"][0]["phrases"][0]
        edit = {key: phrase[key] for key in schema["required"]}
        edit["text"] = "12건을 검토하였습니다."
        result = review_writing(self.app, "x", template | {"edits": [edit]})
        self.assertEqual(result["edits"][0]["disposition"], "verified")
        self.assertFalse(result["applied"])

    def test_mixed_batch_never_commits_and_unknown_scope_is_rejected(self):
        proposal = self.proposal | {
            "edits": [
                {"id": "a", "text": "18건을 검토했습니다."},
                {"id": "b", "text": "팀은 점검을 끝냈습니다."},
            ]
        }
        report = review_writing(self.app, "x", proposal, apply_verified=True, confirmed=True)
        self.assertEqual([r["disposition"] for r in report["edits"]], ["rejected", "owner_review"])
        self.assertFalse(report["applied"])
        self.app.apply_polish.assert_not_called()
        for extra in ({"id": "c", "text": "새 사실"}, proposal["edits"][0]):
            with self.assertRaises(ChironError):
                review_writing(self.app, "x", proposal | {"edits": [*proposal["edits"], extra]})
        with self.assertRaises(ChironError):
            review_writing(self.app, "x", proposal | {"base_sha256": "e" * 64})

    def test_confirm_rechecks_version_and_empty_edits_keep_baseline(self):
        report = review_writing(self.app, "x", self.proposal, apply_verified=True, confirmed=True)
        self.assertFalse(report["applied"])
        proposal = self.proposal | {"edits": [{"id": "a", "text": "12건을 검토하였습니다."}]}
        with self.assertRaises(ChironError):
            review_writing(self.app, "x", proposal, apply_verified=True)
        self.app.apply_polish.assert_not_called()
        self.app.apply_polish.return_value = {"version": 5, "state": "DOCUMENTS_GENERATED"}
        report = review_writing(self.app, "x", proposal, apply_verified=True, confirmed=True)
        self.assertTrue(report["applied"])
        self.app.apply_polish.assert_called_once_with(
            "x", proposal, confirmed=True, expected_version=4
        )

    def test_total_answer_limit_changes_across_two_individually_safe_edits(self):
        sizes = self.record["question_budgets"]["q1"]
        sizes["maximum"]["characters"] = sizes["current"]["characters"] + 1
        edits = [
            {"id": r["id"], "text": r["text"].replace("했습니다", "하였습니다")}
            for r in self.record["phrases"]
        ]
        for edit in edits:
            report = review_writing(self.app, "x", self.proposal | {"edits": [edit]})
            self.assertEqual(report["edits"][0]["disposition"], "verified")
        report = review_writing(
            self.app, "x", self.proposal | {"edits": edits}, apply_verified=True, confirmed=True
        )
        self.assertEqual([r["reason"] for r in report["edits"]], ["question_length_violation"] * 2)
        self.assertFalse(report["applied"])
        self.app.apply_polish.assert_not_called()
