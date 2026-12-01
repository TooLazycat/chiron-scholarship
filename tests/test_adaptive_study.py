"""RC5 synthetic study receipts bind a host answer to the documents it actually received."""

import unittest
from pathlib import Path

from benchmarks.scholarship import evaluate, neutral_packet

PANEL = Path(__file__).resolve().parents[1] / "verification/v030rc5/experiment"


class AdaptiveStudyReceipts(unittest.TestCase):
    def test_blinded_response_matches_the_receipt_and_public_source_scope(self):
        docs = {
            row["id"]: row
            for inputs in ("development.inputs.json", "review-control.inputs.json")
            for row in neutral_packet.prepare(PANEL / inputs)["notices"]
        }
        requests = evaluate.read(PANEL / "hybrid.request.json")
        responses = evaluate.read(PANEL / "hybrid.response.json")
        receipt = evaluate.read(PANEL / "hybrid.batch.json")
        self.assertEqual(set(requests), set(responses))
        for kind in ("request", "response"):
            self.assertEqual(receipt[kind + "_sha256"], evaluate.sha(PANEL / f"hybrid.{kind}.json"))
        self.assertEqual(receipt["prompt_sha256"], evaluate.sha(PANEL / "proposal-prompt.md"))
        for key, req in requests.items():
            public = docs[key]
            self.assertEqual(
                req.keys() - public.keys(),
                {"notice_id", "task_sha256", "segments", "request_reasons"},
            )
            self.assertEqual({k: req[k] for k in public}, public)
            self.assertEqual(responses[key]["task_sha256"], req["task_sha256"])
        for scope in ("development", "control"):
            projected = evaluate.read(PANEL / f"{scope}.proposals.json")
            self.assertEqual(projected, {key: responses[key] for key in projected})

    def test_development_and_standalone_model_records_match_the_original_bytes(self):
        freeze = evaluate.read(PANEL / "development.freeze.json")
        for name, fingerprint in freeze["files"].items():
            self.assertEqual(evaluate.sha(PANEL / name), fingerprint)
        neutral = evaluate.read(PANEL / "neutral.recording.json")
        self.assertEqual(neutral["records"], evaluate.read(PANEL / "neutral.response.json"))
        self.assertEqual(neutral["provenance"], "host_model")
        self.assertEqual(neutral["input_sha256"], freeze["files"]["development.inputs.json"])
        self.assertEqual(neutral["prompt_sha256"], freeze["neutral_prompt_sha256"])
        self.assertEqual(
            evaluate.read(PANEL / "neutral.request.json"),
            neutral_packet.prepare(PANEL / "development.inputs.json"),
        )
