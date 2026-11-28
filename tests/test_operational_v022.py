import asyncio
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks.operational import natural_language as language
from benchmarks.operational import soak


class OperationalTests(unittest.TestCase):
    def test_bounded_workload_and_committed_restart(self):
        self.assertRaises(ValueError, soak.run, 86401)
        record = soak.run(0.35, 0.02)
        self.assertTrue(record["ok"], record)
        self.assertFalse(record["completed_24h"])
        self.assertEqual(set(record["operations"]), set(soak.ROLES))
        checks = record["crash_recovery"]["checks"]
        self.assertTrue(checks["transaction_rolled_back"])
        self.assertTrue(checks["private_transaction_rolled_back"])
        self.assertTrue(checks["private_foreign_keys_intact"])
        self.assertEqual(
            checks["committed_public_scans"], record["operations"]["public_write"]["n"]
        )

    def test_import_metrics_reject_nonfinite_or_negative_measurement(self):
        self.assertEqual(
            language.reported_measurements({"A": {"latency_ms": 5}}), {"A": {"latency_ms": 5}}
        )
        for inp in (
            {"G": {"input_tokens": True}},
            {"A": {"metered_api_cost_usd": float("nan")}},
            {"A": {"output_tokens": 1.5}},
            {"B": {"latency_ms": -1}},
            {"Z": {}},
        ):
            self.assertRaises(ValueError, language.reported_measurements, inp)

    def test_citation_requires_the_entire_returned_url(self):
        source = "https://university.example.org/notice/1001"
        self.assertEqual(language.evidence_urls({"outer": [{"source_url": source}]}), {source})
        self.assertNotIn(source[:-1], language.evidence_urls([source]))

    def test_synthetic_recommendations_use_the_frozen_scenario_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = language.Fixture(Path(tmp), "C")
            service = language.ScenarioService(Path(tmp))
            with patch("chiron.service.Chiron.recommendations", return_value={}) as recommend:
                service.recommendations(fixture.token)
            self.assertEqual(recommend.call_args.kwargs["clock"].isoformat(), language.DEMO_NOW)


@unittest.skipUnless(
    importlib.util.find_spec("mcp") and importlib.util.find_spec("jsonschema"),
    "MCP test dependencies are optional",
)
class LanguageTests(unittest.TestCase):
    def test_oracle_checks_all_tools_without_model_credit(self):
        result = asyncio.run(language.evaluate())
        self.assertEqual(result["cases_with_all_checks_passed"], 7)
        self.assertEqual(result["model_trials_with_tool_choice"], 0)
        self.assertEqual(result["api_fee_usd"], 0)

    def test_replay_rejects_wrong_parameters_and_ungrounded_citation(self):
        case = language.suite()[1]
        steps = {
            "B": [
                [
                    {"tool": "get_opportunity_evidence", "args": {"wrong_id": "$energy"}},
                    {
                        "answer": case["reference_answer"],
                        "citations": ["https://unrelated.example.org/item"],
                    },
                ]
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            result = asyncio.run(language.evaluate_case(case, Path(tmp), "trace", None, steps))
        metrics = result["metrics"]
        self.assertFalse(metrics["passed"])
        self.assertEqual(metrics["invalid_or_wrong_arguments"], 1)
        self.assertEqual(metrics["unsupported_citations"], 1)
        self.assertEqual(metrics["grounded_required_sources"], 0)
        self.assertNotIn("args", result["turns"][0]["calls"][0])
        self.assertNotIn("answer", result["turns"][0])

    def test_cross_client_answer_must_retrieve_registered_profile(self):
        case = language.suite()[-1]
        steps = {
            "G": [
                [
                    {
                        "tool": "update_profile",
                        "args": {"profile": {"major": "신호처리", "skills": ["Python"]}},
                    },
                    {"answer": case["reference_answer"]},
                ],
                [{"tool": "get_profile", "args": {}}, {"answer": "비어 있습니다."}],
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            result = asyncio.run(language.evaluate_case(case, Path(tmp), "trace", None, steps))
        self.assertTrue(result["metrics"]["expected_persistence_and_claims"])
        self.assertEqual(result["metrics"]["matched_fact_groups"], 0)
        self.assertFalse(result["metrics"]["passed"])

    def test_model_failure_is_distinct_from_a_measured_tool_choice(self):
        with patch.object(language, "apple_binary", return_value=None):
            result = asyncio.run(language.evaluate("apple"))
        self.assertEqual(result["model_trials_with_tool_choice"], 0)
        self.assertEqual(result["cases_with_answers"], 0)
        self.assertTrue(all(row["provider_errors"] for row in result["cases"]))
