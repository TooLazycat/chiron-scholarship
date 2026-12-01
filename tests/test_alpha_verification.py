"""Checks for the public-alpha experiment and device product pins."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks.scholarship import rc6_gate
from scripts import verify_device


class PublicAlphaVerificationTests(unittest.TestCase):
    def test_release_product_is_selected_from_verified_manifest_not_path_name(self):
        commit = "b" * 40
        receipt = {"version": "0.3.1", "product_commit": commit}
        with patch.object(rc6_gate.evaluate, "read", return_value=receipt):
            self.assertEqual(rc6_gate.target_from_lock({"release": "0.3.1"}), commit)
            self.assertEqual(rc6_gate.target_from_lock({}), rc6_gate.RC6)
            receipt["version"] = "0.3.0rc6"
            with self.assertRaisesRegex(ValueError, "Invalid Public Alpha"):
                rc6_gate.target_from_lock({"release": "0.3.1"})

    def test_alpha_device_requires_frozen_qa_hash_and_test_count(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / verify_device.ALPHA_PIN
            path.parent.mkdir(parents=True)
            pin = {
                "version": "0.3.1",
                "product_commit": "a" * 40,
                "qa_zip_sha256": "b" * 64,
                "qa_wheel_sha256": "c" * 64,
                "product_tests": 500,
            }
            path.write_text(json.dumps(pin))
            with patch.object(verify_device, "ROOT", root):
                self.assertEqual(
                    verify_device.frozen_profile("run-031"),
                    (verify_device.ALPHA_SCHEMA, "a" * 40, "c" * 64, 500),
                )
                pin["qa_wheel_sha256"] = "unknown"
                path.write_text(json.dumps(pin))
                with self.assertRaisesRegex(verify_device.CheckError, "INVALID_ALPHA_PIN"):
                    verify_device.frozen_profile("run-031")
