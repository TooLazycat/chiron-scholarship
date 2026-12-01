import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import verify_device as device


class Rc6DeviceQuality(unittest.TestCase):
    def test_frozen_command_requires_recorded_qa_wheel_and_separates_snapshots(self):
        manifest = json.loads((device.ROOT / "verification/v030rc6/distribution.json").read_bytes())
        qa = manifest["kits"]["qa"]
        wheel = "project_chiron-0.3.0rc6-py3-none-any.whl"
        with tempfile.TemporaryDirectory() as folder:
            cli = [
                "run-rc6",
                "--role",
                "desktop",
                "--wheel",
                str(Path(folder) / wheel),
                "--expand",
                "--output",
                str(Path(folder) / "desktop.json"),
            ]
            with patch.object(device, "verify", return_value="PARTIAL") as dispatched:
                self.assertEqual(device.main(cli), 1)
            args, _ = dispatched.call_args.args
        self.assertEqual(
            (args.commit, args.wheel_sha256), (qa["git_commit"], qa["files"][wheel]["sha256"])
        )
        self.assertNotEqual(args.wheel_sha256, manifest["kits"]["public"]["files"][wheel]["sha256"])
        self.assertTrue(args.expand)
        for role in device.ROLES:
            self.assertEqual(
                "registered_pilot" in device.plan(role, device.RC6_SCHEMA),
                role in ("desktop", "mac"),
            )

    def test_comparison_refuses_public_wheel_replayed_source_and_mixed_runner(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "mac.json"
            stages = {
                stage: {"status": "PASSED"} for stage in device.plan("mac", device.RC6_SCHEMA)
            }
            stages["install"]["sha256"] = device.RC6_WHEEL
            stages["regression_suite"]["ran"] = 540
            for key in ("sample", "stdio", "rest", "http"):
                stages[key]["data_source"] = "stored_qa_snapshot"
            stages["registered_pilot"].update(mode="direct_https")
            report = {
                "schema": device.RC6_SCHEMA,
                "role": "mac",
                "finished_at": "now",
                "status": "PASSED",
                "commit": device.RC6_PRODUCT,
                "quality_tools": {
                    p: "a" * 64 for p in ("verify_device.py", "rc4_collection_probe.py")
                },
                "inputs": {p: "b" * 64 for p in device.INPUTS},
                "stages": stages,
                "host": {"os_matches": True, "hardware_match": "MATCH"},
            }
            file.write_text(json.dumps(report))
            self.assertEqual(device.compare([file])["devices"]["desktop"]["status"], "NOT_TESTED")
            for stage, key, value, reason in (
                ("install", "sha256", "f" * 64, "RC6_QA_WHEEL_REQUIRED"),
                ("registered_pilot", "mode", "stored_qa_snapshot", "UNIDENTIFIED_DIRECT_CAPTURE"),
                ("sample", "data_source", "direct_https", "UNIDENTIFIED_SNAPSHOT"),
                ("regression_suite", "ran", 471, "RC6_SUITE_COUNT_MISMATCH"),
            ):
                with self.subTest(stage=stage), self.assertRaisesRegex(device.CheckError, reason):
                    changes = stages | {stage: stages[stage] | {key: value}}
                    file.write_text(json.dumps(report | {"stages": changes}))
                    device.compare([file])
            with self.assertRaisesRegex(device.CheckError, "DIFFERENT_QUALITY_TOOLS"):
                file.write_text(json.dumps(report | {"commit": device.RC4_PRODUCT}))
                device.compare([file])
