import unittest
from copy import deepcopy
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmarks.evaluation.paired import compare, fingerprint


class PairedEvaluations(unittest.TestCase):
    def setUp(self):
        self.inputs = {"cases": {key: {"scope": "synthetic"} for key in ("a", "b", "c")}}
        self.gold = {"a": True, "b": 0, "c": False}
        self.before = {
            "inputs_sha256": fingerprint(self.inputs),
            "harness_sha256": "1" * 64,
            "product_commit": "2" * 40,
            "environment": ["machine"],
            "model_mode": "none",
            "settings": {},
            "cases": {
                "a": {"status": "observed", "value": 1},
                "b": {"status": "observed", "value": 0},
                "c": {"status": "not_run"},
            },
        }

    def test_changed_case_and_unavailable_case_have_separate_denominators(self):
        after = deepcopy(self.before)
        after["cases"]["a"]["value"] = True
        after["cases"]["b"]["value"] = 1
        after["cases"]["c"] = {"status": "observed", "value": False}
        result = compare(self.inputs, self.gold, self.before, after)
        self.assertEqual(result["changes"]["fixed"], ["a"])
        self.assertEqual(result["changes"]["regressed"], ["b"])
        self.assertEqual(result["changes"]["not_compared"], ["c"])
        self.assertEqual(result["by_scope"]["synthetic"]["pairs"], 2)

    def test_incompatible_inputs_mode_and_settings_refused(self):
        for key, other in (
            ("inputs_sha256", "3" * 64),
            ("model_mode", "live"),
            ("settings", {"limit": 2}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(self.inputs, self.gold, self.before, self.before | {key: other})

    def test_regression_gate_flags_offsetting_changes_and_lost_observations(self):
        self.inputs["cases"]["a"]["algorithm"] = "retrieval"
        self.inputs["cases"]["b"]["algorithm"] = "eligibility"
        self.before["inputs_sha256"] = fingerprint(self.inputs)
        after = deepcopy(self.before)
        after["cases"]["a"]["value"] = True
        after["cases"]["b"]["value"] = 1
        check = compare(self.inputs, self.gold, self.before, after, check_regressions=True)[
            "regression_check"
        ]
        self.assertFalse(check["passed"])
        self.assertEqual(check["by_algorithm"]["retrieval"]["fixed"], ["a"])
        self.assertEqual(check["by_algorithm"]["eligibility"]["regressed"], ["b"])
        self.assertEqual(check["unattributed"], ["c"])
        after["cases"]["b"] = {"status": "not_run"}
        check = compare(self.inputs, self.gold, self.before, after, check_regressions=True)[
            "regression_check"
        ]
        self.assertFalse(check["passed"])
        self.assertEqual(check["coverage_lost"], ["b"])
        self.assertEqual(check["by_algorithm"]["eligibility"]["paired"], 0)
        unchanged = compare(
            self.inputs, self.gold, self.before, self.before, check_regressions=True
        )
        self.assertTrue(unchanged["regression_check"]["passed"])
        unobserved = self.before | {"cases": dict.fromkeys(self.gold, {"status": "not_run"})}
        empty = compare(self.inputs, self.gold, unobserved, unobserved, check_regressions=True)
        self.assertFalse(empty["regression_check"]["passed"])
        partial = self.before | {"cases": self.before["cases"] | {"b": {"status": "not_run"}}}
        missing = compare(self.inputs, self.gold, partial, partial, check_regressions=True)
        self.assertFalse(missing["regression_check"]["passed"])
        self.assertEqual(missing["regression_check"]["unmeasured_algorithms"], ["eligibility"])

    def test_metadata_pairs_preserve_json_scalar_types(self):
        before = self.before | {"settings": {"variant": False}}
        with self.assertRaisesRegex(ValueError, "Unpaired settings"):
            compare(self.inputs, self.gold, before, before | {"settings": {"variant": 0}})

    def test_live_and_replay_require_bound_model_metadata(self):
        for mode in ("live", "replay"):
            run = self.before | {"model_mode": mode}
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                compare(self.inputs, self.gold, run, deepcopy(run))

    def test_observer_checks_actions_and_isolates_repeated_cases(self):
        observer = import_module("verification.033.continuous.observe")
        item = {"action": "replace_clean", "scope": "synthetic_operator"}
        for invalid in (
            item | {"action": "replace_cleen"},
            item | {"scope": "external"},
            item | {"algorithm": "builder contract"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                observer.panel_actions({"cases": {"case": invalid}})
        with TemporaryDirectory() as tmp:
            _, observed = observer.observe(
                observer.ROOT, Path(tmp), {"cases": {"first": item, "second": item}}
            )
        self.assertEqual(observed["first"], {"status": "observed", "value": 1})
        self.assertEqual(observed["second"], observed["first"])

    def test_model_or_replay_evidence_cannot_be_silently_mismatched(self):
        metadata = {"model": "example", "version": "1", "parameters": {"temperature": 0}}
        live = self.before | {"model_mode": "live", "model_metadata": metadata}
        compare(self.inputs, self.gold, live, deepcopy(live))
        changed = deepcopy(live)
        changed["model_metadata"]["version"] = "2"
        with self.assertRaises(ValueError):
            compare(self.inputs, self.gold, live, changed)
        replay = live | {"model_mode": "replay"}
        with self.assertRaises(ValueError):
            compare(self.inputs, self.gold, replay, deepcopy(replay))
        replay = replay | {"replay_sha256": "a" * 64}
        result = compare(self.inputs, self.gold, replay, deepcopy(replay))
        self.assertEqual(result["runs"][0]["replay_sha256"], "a" * 64)
        other_replay = replay | {"replay_sha256": "b" * 64}
        compare(self.inputs, self.gold, replay, other_replay)
        with self.assertRaisesRegex(ValueError, "identical recorded responses"):
            compare(self.inputs, self.gold, replay, other_replay, check_regressions=True)
