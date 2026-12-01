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
