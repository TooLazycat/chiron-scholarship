import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts import research_tuning as tuning

SAMPLE = tuning.ROOT / "verification/scoped-eligibility/tuning/synthetic"


class TuningGateTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((SAMPLE / "manifest.json").read_bytes())
        self.inputs = json.loads((SAMPLE / "inputs.json").read_bytes())
        self.profiles = json.loads((SAMPLE / "profiles.json").read_bytes())

    def load(self, mode="synthetic"):
        with tempfile.TemporaryDirectory() as tmp:
            ip = Path(tmp) / "inputs.json"
            pp = Path(tmp) / "profiles.json"
            ip.write_text(json.dumps(self.inputs))
            pp.write_text(json.dumps(self.profiles))
            self.manifest.update(
                inputs_sha256=tuning.sha(ip.read_bytes()),
                profiles_sha256=tuning.sha(pp.read_bytes()),
            )
            return tuning.register(self.manifest, ip, pp, mode)

    def test_later_profile_and_source(self):
        case = self.inputs["notices"][0]
        first = self.profiles["profiles"][case["id"]]["student"]
        first["fields"]["qualification_records"] = [{"updated_at": "2027-01-01T09:00:00+09:00"}]
        with self.assertRaises(ValueError):
            self.load()
        first["fields"]["qualification_records"] = []
        case["source"]["scan"]["url"] += "/new"
        with self.assertRaises(ValueError):
            self.load()

    def test_missing_and_wrong_binding(self):
        row = json.loads((SAMPLE / "gold.json").read_bytes())["records"]["and-exemption"]
        self.assertEqual(tuning.score_case(row, {})["eligibility_missing"], (3, 3))
        altered = copy.deepcopy(row)
        altered["exceptions"][0]["target_path"] = "required.conditions[0]"
        scored = tuning.score_case(row, altered)
        self.assertEqual(scored["exact_tree"], (1, 1))
        self.assertEqual(scored["exception_recall"], (0, 1))
        altered["expression"]["operator"] = "any"
        self.assertEqual(tuning.score_case(row, altered)["exact_tree"], (0, 1))
        self.assertEqual(tuning.score_case(row, altered)["condition_precision"], (3, 3))

    def test_wrong_split_or_count(self):
        with self.assertRaises(ValueError):
            self.load("tuning")
        for item in (self.manifest, self.inputs, self.profiles):
            item["partition"] = "historical_independent"
        with self.assertRaises(ValueError):
            self.load("historical_independent")
        for item in (self.manifest, self.inputs, self.profiles):
            item["partition"] = "tuning"
        self.manifest["custodian_family_check"] = {
            "custodian": "tester",
            "receipt_sha256": "a" * 64,
            "overlap_count": 0,
            "disjoint_from": sorted(tuning.EXPECTED_SPLITS),
        }
        with self.assertRaises(ValueError):
            self.load("tuning")

    def test_tuning_intake_requires_20_and_disjoint_families(self):
        for item in (self.manifest, self.inputs, self.profiles):
            item["partition"] = "tuning"
        families = {f"unit-{i}": f"family-{i}" for i in range(20)}
        seed = self.inputs["notices"][0]
        self.inputs["notices"] = [
            seed | {"id": k, "source_family_id": v} for k, v in families.items()
        ]
        for case in self.inputs["notices"]:
            case["url"] += "/" + case["id"]
            case["body"] += "\n" + case["id"]
            case["body_sha256"] = tuning.sha(case["body"].encode())
            case["source"] = dict(case["source"], scan=None)
        self.profiles["profiles"] = {k: self.profiles["profiles"][seed["id"]] for k in families}
        self.manifest["families"] = families
        self.manifest["custodian_family_check"] = {
            "custodian": "합성 계약 시험",
            "disjoint_from": sorted(tuning.EXPECTED_SPLITS),
            "overlap_count": 0,
            "receipt_sha256": "a" * 64,
        }
        self.assertEqual(len(self.load("tuning")[0]), 20)
        self.manifest["custodian_family_check"]["overlap_count"] = 1
        with self.assertRaises(ValueError):
            self.load("tuning")

    def test_input_guard_prevents_labels_and_stale_attachments(self):
        self.inputs["notices"][0]["decisions"] = {}
        with self.assertRaises(ValueError):
            self.load()
        del self.inputs["notices"][0]["decisions"]
        self.inputs["notices"][-1]["attachments"][0]["observed_at"] = "2027-01-01T00:00:00Z"
        with self.assertRaises(ValueError):
            self.load()

    def test_product_keeps_local_tree_separate(self):
        cases, panels = self.load()
        for policy in ("off", "publisher_proof", "scoped_necessity"):
            with self.subTest(policy=policy):
                record = tuning.execute(cases[0], panels[cases[0]["id"]], "synthetic", policy)
                self.assertEqual(record["relation_status"], "CORROBORATED")
                self.assertEqual(record["decisions"]["unknown"], "NEEDS_VERIFICATION")
                self.assertEqual(record["proof_policies"], {})

    def test_document_review_binds_parsed_attachment_to_parent(self):
        case = self.inputs["notices"][0]
        case["source"].pop("scan")
        url = case["url"] + "/guide.txt"
        case["content_type"] = "text/html"
        case["body"] = (
            f'<article><h1>{case["title"]}</h1><p>지원 자격</p><p>재학생</p><a href="{url}">공식 안내.txt</a></article>'
        )
        case["body_sha256"] = tuning.sha(case["body"].encode())
        revisions = []
        for text in ("일반 안내", "수정 안내"):
            data = text.encode()
            case["attachments"] = [
                {
                    "url": url,
                    "status": "captured",
                    "observed_at": case["observed_at"],
                    "filename": "guide.txt",
                    "sha256": tuning.sha(data),
                    "bytes_b64": base64.b64encode(data).decode(),
                }
            ]
            cases, panels = self.load()
            review = tuning.execute(
                cases[0], panels[case["id"]], "synthetic", "off", document_review=True
            )["document_review"]
            self.assertNotIn("MISSING_ATTACHMENT", review["blockers"])
            self.assertNotIn("ATTACHMENT_UNVERIFIED", review["blockers"])
            self.assertIn("CROSS_DOCUMENT_APPLICABILITY_UNCONFIRMED", review["blockers"])
            revisions.append(review["task_sha256"])
        self.assertNotEqual(*revisions)
