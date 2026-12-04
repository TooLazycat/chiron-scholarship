import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from benchmarks.scholarship import evaluate as bench

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "benchmarks" / "scholarship"
URL = "https://example.org/grant"
LEAVE = {"kind": "enrollment", "value": "leave"}
ENROLLED = {"kind": "enrollment", "value": "enrolled"}


class ScholarshipScoring(unittest.TestCase):
    def setUp(self):
        self.rule = {"operator": "any", "conditions": [LEAVE, ENROLLED]}
        gold_field = {"value": self.rule, "quote": "재학생 또는 휴학생", "locator": "row 1"}
        self.gold = {
            "partition": "synthetic",
            "cases": [
                {
                    "id": "x",
                    "official_url": URL,
                    "fields": {"required_rule": gold_field, "hourly_wage": None},
                    "decisions": {"sample": "NEEDS_VERIFICATION"},
                }
            ],
        }
        prediction = {
            "official_url": URL,
            "fields": {
                "required_rule": {
                    **gold_field,
                    "url": URL,
                    "value": {"operator": "any", "conditions": [ENROLLED, LEAVE]},
                },
                "hourly_wage": {"value": "1"},
            },
            "decisions": {"sample": "ELIGIBLE"},
        }
        self.pred = {
            "mode": "captured_body_replay",
            "records": {"x": prediction},
            "input_sha256": "test",
        }
        self.input = {
            "cases": [{"id": "x", "official_url": URL, "title": "grant", "body": "body"}],
            "synthetic_profiles": {"sample": {}},
        }

    def test_native_task_identity_preserves_case_join_and_historical_replay(self):
        from chiron.core import Record

        case = self.input["cases"][0]
        case["body"] = "grant\n지원 자격: 다음 중 하나 충족: ① 재학생 ② 휴학생"
        legacy = bench.predict(self.input, ROOT, emit_tasks=True)
        native = bench.predict(self.input, ROOT, emit_tasks=True, product_notice_identity=True)
        stable_id = Record("x", URL, "grant", ("scholarship",), URL).key
        self.assertEqual(set(native["records"]), {"x"})
        for actual, expected in ((legacy, "x"), (native, stable_id)):
            proposal_task = actual["records"]["x"]["extraction_task"]
            self.assertEqual(proposal_task["notice_id"], expected)
        self.assertNotEqual(
            legacy["records"]["x"]["extraction_task"]["task_sha256"],
            native["records"]["x"]["extraction_task"]["task_sha256"],
        )

    def test_exact_normalized_logical_scope_and_abstentions(self):
        score = bench.score(self.pred, self.gold)
        self.assertEqual(score["fields"]["required_rule"]["correct"], 0)
        extra = score["diagnostics_rc3"]
        self.assertEqual(extra["fields"]["required_rule"]["normalized_correct"], 1)
        self.assertEqual(extra["fields"]["hourly_wage"]["not_applicable_but_returned"], 1)
        self.assertEqual(extra["decisions"]["unknown_marked_eligible"], 1)
        self.pred["records"]["x"]["fields"]["required_rule"]["value"]["operator"] = "all"
        rule = bench.score(self.pred, self.gold)["diagnostics_rc3"]["fields"]["required_rule"]
        self.assertEqual(rule["logical_leaves_matching_path"], 0)
        self.assertEqual(rule["normalized_correct"], 0)

    def test_same_instant_and_nested_quote_are_separate_from_strict_scoring(self):
        self.gold["cases"][0]["fields"] = {
            "deadline_at": {
                "value": "2027-01-02T18:00:00+09:00",
                "quote": "신청 마감 1월 2일 18시",
                "locator": "row 1",
            }
        }
        field = {
            "value": "2027-01-02T09:00:00Z",
            "quote": "1월 2일 18시",
            "locator": "row 1",
            "url": URL,
        }
        self.pred["records"]["x"]["fields"] = {"deadline_at": field}
        score = bench.score(self.pred, self.gold)
        self.assertEqual(score["fields"]["deadline_at"]["matching_evidence"], 0)
        extra = score["diagnostics_rc3"]["fields"]["deadline_at"]
        self.assertEqual((extra["normalized_correct"], extra["quote_nested_same_location"]), (1, 1))
        field.update({"value": "2027-01-02", "locator": "row 2"})
        extra = bench.score(self.pred, self.gold)["diagnostics_rc3"]["fields"]["deadline_at"]
        self.assertEqual((extra["normalized_correct"], extra["quote_nested_same_location"]), (0, 0))

    def test_digest_notice_profile_and_answer_boundary(self):
        bench.verified_inputs(self.input, "test", self.pred, self.gold, "test")
        for doc_digest, pred_digest in [("wrong", "test"), ("test", "wrong")]:
            with self.assertRaises(ValueError):
                bench.verified_inputs(
                    self.input,
                    "test",
                    dict(self.pred, input_sha256=pred_digest),
                    self.gold,
                    doc_digest,
                )
        extra = copy.deepcopy(self.input)
        extra["cases"][0]["fields"] = {}
        with self.assertRaises(ValueError):
            bench.metrics.validate_input(extra)
        forged = copy.deepcopy(self.pred)
        forged["records"]["x"]["attachments"] = {"https://example.org/other": "same.pdf"}
        with self.assertRaises(ValueError):
            bench.verified_inputs(self.input, "test", forged, self.gold, "test")
        self.gold["cases"] *= 2
        with self.assertRaises(ValueError):
            bench.score(self.pred, self.gold)

    def test_prediction_hash_describes_bytes_read_before_capture_replacement(self):
        with tempfile.TemporaryDirectory() as temp:
            raw, updated, prediction = (Path(temp) / name for name in ("input", "new", "output"))
            original = json.dumps(self.input).encode()
            raw.write_bytes(original)
            updated.write_text(json.dumps({"cases": [dict(self.input["cases"][0], id="new")]}))
            open_path = Path.open
            reads = []

            @contextmanager
            def open_and_replace(path, *args, **kwargs):
                with open_path(path, *args, **kwargs) as stream:
                    yield stream
                if path == raw:
                    reads.append(path)
                    if len(reads) == 1:
                        updated.replace(raw)

            arguments = ["evaluate", "predict", "--input", str(raw), "--output", str(prediction)]
            with patch.object(Path, "open", open_and_replace), patch.object(sys, "argv", arguments):
                bench.main()
            report = bench.read(prediction)
            self.assertEqual(set(report["records"]), {"x"})
            self.assertEqual(report["input_sha256"], hashlib.sha256(original).hexdigest())
            self.assertEqual(len(reads), 1)

    def test_comparison_model_receipt_and_unrun_arms(self):
        path = BASE / "inputs.example.json"
        data = bench.read(path)
        case = data["cases"][0]
        digest = bench.sha(path)
        recording = {
            "schema": "chiron.scholarship-recording/1",
            "input_sha256": digest,
            "provenance": "synthetic_response",
            "model": "test fixture",
            "prompt_sha256": hashlib.sha256(b"fixture only").hexdigest(),
            "settings": {},
            "usage": {"model_calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0},
            "records": {
                case["id"]: {
                    "official_url": case["official_url"],
                    "fields": {},
                    "decisions": dict.fromkeys(data["synthetic_profiles"], "NEEDS_VERIFICATION"),
                }
            },
        }
        bench.validate_recording(data, digest, recording)
        with self.assertRaises(ValueError):
            bench.validate_recording(data, "other", recording)
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            (tmp / "response.json").write_text(json.dumps(recording))
            cmd = [sys.executable, str(BASE / "evaluate.py")]
            subprocess.run(
                [
                    *cmd,
                    "predict",
                    "--input",
                    str(path),
                    "--method",
                    "llm",
                    "--recording",
                    str(tmp / "response.json"),
                    "--output",
                    str(tmp / "pred.json"),
                ],
                check=True,
            )
            self.assertEqual(
                bench.read(tmp / "pred.json")["model_recording"]["provenance"], "synthetic_response"
            )
            if find_spec("jsonschema") is None:
                # The core profile can make predictions. Scoring requires the schema validator.
                with self.assertRaisesRegex(ModuleNotFoundError, "jsonschema"):
                    bench.load_gold(BASE / "gold.example.json")
                return
            subprocess.run(
                [
                    *cmd,
                    "compare",
                    "--input",
                    str(path),
                    "--gold",
                    str(BASE / "gold.example.json"),
                    "--llm",
                    str(tmp / "pred.json"),
                    "--output",
                    str(tmp / "result.json"),
                ],
                check=True,
            )
            arms = bench.read(tmp / "result.json")["arms"]
            self.assertEqual(arms["llm"]["recording"]["provenance"], "synthetic_response")
            self.assertEqual(arms["hybrid"]["status"], "NOT_TESTED")

    def test_synthetic_hybrid_changes_only_source_corroborated_rule(self):
        case = self.input["cases"][0]
        case["body"] = "grant\n지원 자격: 다음 중 하나 충족: ① 재학생 ② 휴학생"

        def run(*args):
            subprocess.run([sys.executable, str(BASE / "evaluate.py"), *map(str, args)], check=True)

        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            raw = tmp / "inputs.json"
            raw.write_text(json.dumps(self.input))
            run("predict", "--emit-tasks", "--input", raw, "--output", tmp / "task.json")
            task = bench.read(tmp / "task.json")["records"]["x"]["extraction_task"]
            seg = task["segments"][0]
            claim = {k: seg[k] for k in ("segment_id", "quote", "locator", "role", "program")}
            claim["rule"] = self.rule
            proposal = {
                "schema": task["proposal_schema"],
                "notice_id": "x",
                "official_url": URL,
                "task_sha256": task["task_sha256"],
                "claims": [claim],
            }
            recording = bench.read(BASE / "recording.example.json")
            recording.update(
                {
                    "input_sha256": bench.sha(raw),
                    "records": {"x": {"official_url": URL, "proposal": proposal}},
                }
            )
            for index, expected in enumerate(
                ("CORROBORATED", "CONFLICTING_EVIDENCE", "REVIEW_REQUIRED")
            ):
                if index == 1:
                    claim["rule"] = {"operator": "all", "conditions": [LEAVE, ENROLLED]}
                if index == 2:
                    claim["locator"] = "unrelated row"
                model, out = tmp / f"m{index}.json", tmp / f"p{index}.json"
                model.write_text(json.dumps(recording))
                run(
                    "predict",
                    "--input",
                    raw,
                    "--method",
                    "hybrid",
                    "--recording",
                    model,
                    "--output",
                    out,
                )
                record = bench.read(out)["records"]["x"]
                self.assertEqual(record["proposal_review"], expected)
                if index == 0:
                    self.assertEqual(
                        record["fields"]["required_rule"]["method"], "reviewed-public-clause"
                    )
                elif index == 1:
                    self.assertEqual(record["decisions"]["sample"], "CONFLICTING_EVIDENCE")
                else:
                    self.assertNotEqual(
                        record["fields"]["required_rule"]["method"], "reviewed-public-clause"
                    )

    def test_official_replay_keeps_capture_and_reference_separate(self):
        from benchmarks.scholarship.prepare_observation_replay import prepare

        case = {"id": "x", "official_url": URL, "title": "제목", "body": "한 줄로 반환한 본문"}
        field = {"value": "생활비", "quote": "생활비", "locator": "공식 본문", "precision": None}
        ref = {
            "notices": [
                {
                    "id": "x",
                    "url": URL,
                    "title": "제목",
                    "fields": {"support_purpose": field},
                    "provenance": {"method": "inha_mcp_detail"},
                }
            ]
        }
        inputs, gold = prepare([case], ref)
        self.assertEqual(inputs["cases"][0]["body"], "제목\n한 줄로 반환한 본문")
        self.assertNotIn("fields", inputs["cases"][0])
        self.assertEqual(gold["partition"], "development")
        self.assertNotIn("precision", gold["cases"][0]["fields"]["support_purpose"])
        for bad in ([], [case, case], [dict(case, official_url=URL + "/else")]):
            with self.assertRaises(ValueError):
                prepare(bad, ref)
