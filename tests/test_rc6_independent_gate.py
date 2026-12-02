import copy
import tempfile
import unittest
from pathlib import Path

from benchmarks.scholarship import evaluate, rc6_gate


class IndependentGateTests(unittest.TestCase):
    def test_modified_sql_migration_and_extra_python_file_change_engine_fingerprint(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "src/chiron"
            package.mkdir(parents=True)
            migration = package / "public.sql"
            migration.write_text("SELECT 1;")
            initial = rc6_gate.source_fingerprint(root)
            migration.write_text("SELECT 2;")
            self.assertNotEqual(initial, rc6_gate.source_fingerprint(root))
            migration.write_text("SELECT 1;")
            self.assertEqual(initial, rc6_gate.source_fingerprint(root))
            (package / "untracked.py").write_text("pass")
            self.assertNotEqual(initial, rc6_gate.source_fingerprint(root))

    def test_only_observed_models_can_participate_in_independent_arm(self):
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            request, response = run / "C-request.json", run / "answer.json"
            rc6_gate.write(request, {"synthetic_profiles": {}})
            rc6_gate.write(response, {})
            control = {"model": "model-id", "settings": {"external_tools": False, "repetitions": 1}}
            lock = {"partition": "independent", "model_control": control, "prompts": {"C": "abc"}}
            receipt = {
                **control,
                "session_id": "first",
                "provenance": "synthetic_response",
                "request_sha256": evaluate.sha(request),
                "response_sha256": evaluate.sha(response),
                "prompt_sha256": "abc",
                "usage": {
                    "model_calls": 0,
                    "input_tokens": None,
                    "output_tokens": None,
                    "cost_usd": None,
                },
                "elapsed_seconds": None,
            }
            with self.assertRaisesRegex(ValueError, "cannot be an independent model"):
                rc6_gate.receipt_ok(receipt, "C", lock, run, response)
            receipt["provenance"] = "host_model"
            with self.assertRaisesRegex(ValueError, "call count"):
                rc6_gate.receipt_ok(receipt, "C", lock, run, response)
            receipt["usage"]["model_calls"] = None
            rc6_gate.receipt_ok(receipt, "C", lock, run, response)
            rc6_gate.write(run / "D-receipt.json", {"session_id": "first"})
            with self.assertRaisesRegex(ValueError, "separate model sessions"):
                rc6_gate.receipt_ok(receipt, "C", lock, run, response)

    def test_public_preflight_accepts_exactly_twenty_distinct_sources_and_no_notice_labels(self):
        notice = {"title": "합성 공고", "body": "합성 평가 자료"}
        cases = [
            {**notice, "id": str(i), "official_url": f"https://example.edu/synthetic/{i}"}
            for i in range(21)
        ]
        data = {"cases": cases[:20], "synthetic_profiles": {"synthetic-student": {}}}
        self.assertEqual(rc6_gate.check_inputs(data, "independent")["notices"], 20)
        for count in (19, 21):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "all 20"):
                rc6_gate.check_inputs({**data, "cases": cases[:count]}, "independent")
        for field, value, message in (
            ("official_url", cases[1]["official_url"], "Duplicate"),
            ("id", cases[1]["id"], "Duplicate"),
            ("decisions", {"synthetic-student": "ELIGIBLE"}, "answer fields"),
            (
                "attachments",
                [{"url": "https://example.edu/a", "filename": "a", "bytes_b64": "$"}],
                "base64",
            ),
        ):
            packet = copy.deepcopy(data)
            packet["cases"][0][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, message):
                rc6_gate.check_inputs(packet, "independent")

    def test_frozen_rc1_uses_public_alpha_baseline_and_rules_only_rejects_model_receipts(self):
        self.assertEqual(rc6_gate.baseline_revision("0.3.2rc1"), rc6_gate.target_revision("0.3.1"))
        self.assertEqual(
            rc6_gate.target_revision("0.3.2rc1"), "4766e2651990b545e2f86dfc4ce0f5f84f72d6ec"
        )
        self.assertIsNone(rc6_gate.model_control(None, "independent"))
        with self.assertRaisesRegex(ValueError, "not preregistered"):
            rc6_gate.receipt_ok({}, "D", {"model_control": None}, None, None)

    def test_032_product_and_rc1_comparisons_freeze_distinct_sources_against_public_alpha(self):
        dev = "7a23d3e95772a2e22136f342083484d20dd66a17"
        self.assertEqual(rc6_gate.target_from_lock({"release": "0.3.2"}), dev)
        self.assertNotEqual(rc6_gate.target_from_lock({"release": "0.3.2rc1"}), dev)
        self.assertEqual(rc6_gate.baseline_revision("0.3.2"), rc6_gate.target_revision("0.3.1"))
