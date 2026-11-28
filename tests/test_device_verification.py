import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import verify_device as device


class DeviceValidation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="chiron-device-test-")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def repository(self):
        tree = self.work / "git"
        tree.mkdir()
        device.git(tree, "init", "--quiet", "--template=")
        for path in device.INPUTS:
            file = tree / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"[]\n")
        (tree / ".gitignore").write_text("local-only/\n", encoding="utf-8")
        device.git(tree, "add", ".")
        device.git(
            tree,
            "-c",
            "user.name=CHIRON test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "synthetic input",
        )
        return tree, device.git(tree, "rev-parse", "HEAD").decode()

    def test_pin_and_local_snapshot_exclude_untracked_ignored_code_and_refuse_code_drift(self):
        tree, commit = self.repository()
        checked = device.pin(tree, commit)
        (tree / "local-only").mkdir()
        (tree / "local-only" / "sample.py").write_text("ignored", encoding="utf-8")
        restored = device.isolated_tree(tree, self.work, commit)
        self.assertEqual(device.pin(restored, commit), checked)
        self.assertFalse((restored / "local-only").exists())
        with self.assertRaisesRegex(device.CheckError, "COMMIT_MISMATCH"):
            device.pin(tree, "a" * 40)
        (tree / "untracked-module.py").write_text("new", encoding="utf-8")
        with self.assertRaisesRegex(device.CheckError, "LOCAL_CHANGES"):
            device.pin(tree, commit)
        (tree / "untracked-module.py").unlink()
        (tree / device.INPUTS[0]).write_bytes(b"altered")
        with self.assertRaisesRegex(device.CheckError, "LOCAL_CHANGES"):
            device.pin(tree, commit)

    def test_verified_script_can_import_its_sibling_in_isolated_profile(self):
        scripts = self.work / "scripts"
        scripts.mkdir()
        (scripts / "sibling.py").write_text("result = 218", encoding="utf-8")
        (scripts / "entry.py").write_text(
            "import json,sibling; print(json.dumps({'records':sibling.result}))", encoding="utf-8"
        )
        env = device.environment(self.work / "home", self.work / "data")
        code, result = device.execute(sys.executable, "scripts/entry.py", [], self.work, env)
        self.assertEqual((code, result), (0, {"records": 218}))

    def test_freeze_prevents_any_source_or_network_action(self):
        args = SimpleNamespace(role="desktop", commit="f" * 40)
        path = self.work / "device.json"
        with (
            patch.dict(os.environ, {"CHIRON_FREEZE": "1"}),
            patch.object(device, "pin", return_value={}),
            patch.object(device, "isolated_tree") as snapshot,
        ):
            status = device.verify(args, device.ReportFile(path))
        self.assertEqual(status, "BLOCKED")
        snapshot.assert_not_called()
        report = json.loads(path.read_bytes())
        self.assertEqual(report["reason"], "VERIFICATION_FROZEN")
        self.assertTrue(all(s["status"] == "NOT_TESTED" for s in report["stages"].values()))

    def test_windows_guest_cannot_be_classed_as_the_native_ryzen(self):
        with (
            patch.dict(os.environ, {"GITHUB_ACTIONS": "", "CI": ""}),
            patch("platform.system", return_value="Windows"),
            patch("platform.machine", return_value="AMD64"),
            patch("platform.release", return_value="11"),
            patch("platform.version", return_value="10.0.26100"),
            patch.object(
                sys,
                "getwindowsversion",
                return_value=SimpleNamespace(major=10, build=26100, product_type=1),
                create=True,
            ),
            patch(
                "subprocess.check_output",
                return_value=b'{"ryzen":true,"ps63":false,"win11":true,"guest":true}',
            ),
        ):
            measured = device.machine("desktop")
        self.assertFalse(measured["os_matches"])
        self.assertEqual(measured["kind"], "windows_vm")

    def test_ci_and_wsl_cannot_claim_native_hardware(self):
        with patch.dict(os.environ, {"CI": "true"}):
            self.assertEqual(device.machine("mac")["kind"], "ci")
        with (
            patch.dict(os.environ, {"CI": "", "GITHUB_ACTIONS": "", "WSL_INTEROP": "synthetic"}),
            patch("platform.system", return_value="Linux"),
            patch("platform.freedesktop_os_release", return_value={"ID": "ubuntu"}),
        ):
            report = device.machine("ubuntu-vm")
        self.assertFalse(report["os_matches"])
        self.assertEqual(report["kind"], "wsl")

    def test_doctor_requires_seven_calls_reconnect_and_seeded_database(self):
        valid = {
            "ok": True,
            "transport": "stdio",
            "called_tools": sorted(device.TOOLS),
            "initialized_sessions": 2,
            "same_notice_after_reconnect": True,
            "stored_unique_opportunities": 218,
            "protocol_version": "test",
        }
        self.assertEqual(device.check_protocol(valid, "stdio")["status"], "PASSED")
        for key, value in (
            ("initialized_sessions", 1),
            ("called_tools", []),
            ("same_notice_after_reconnect", False),
            ("stored_unique_opportunities", 0),
        ):
            with self.subTest(key=key), self.assertRaises(device.CheckError):
                device.check_protocol(valid | {key: value}, "stdio")

    def test_reports_are_exclusive_and_children_receive_only_temporary_profiles(self):
        path = self.work / "report.json"
        writer = device.ReportFile(path)
        writer.save({"status": "PASSED"})
        with self.assertRaises(FileExistsError):
            device.ReportFile(path)
        with patch.dict(
            os.environ, {"CHIRON_PERSONAL_TOKEN": "synthetic", "SECRET_API_KEY": "synthetic"}
        ):
            env = device.environment(self.work / "home", self.work / "data")
        self.assertNotIn("CHIRON_PERSONAL_TOKEN", env)
        self.assertNotIn("SECRET_API_KEY", env)
        self.assertEqual(env["CHIRON_DATA_DIR"], str(self.work / "data"))
        self.assertTrue(Path(env["HOME"]).is_relative_to(self.work))

    def report(self, role, commit="a" * 40):
        obj = {
            "schema": device.SCHEMA,
            "role": role,
            "commit": commit,
            "inputs": {path: "f" * 64 for path in device.INPUTS},
            "finished_at": "fixed",
            "host": {"os_matches": True, "hardware_match": "MATCH"},
            "status": "PASSED",
            "stages": {stage: {"status": "PASSED"} for stage in device.plan(role)},
        }
        obj["stages"]["install"]["sha256"] = "c" * 64
        path = self.work / (role + ".json")
        path.write_text(json.dumps(obj), encoding="utf-8")
        return path, obj

    def test_compare_rejects_mixed_commits_inputs_duplicates_and_unearned_passes(self):
        mac, _ = self.report("mac")
        desk, obj = self.report("desktop")
        compared = device.compare((mac, desk))
        self.assertEqual(compared["devices"]["laptop"]["status"], "NOT_TESTED")
        self.assertEqual(compared["status"], "PARTIAL")
        for modified, code in (
            (obj | {"commit": "b" * 40}, "DIFFERENT_COMMIT"),
            (obj | {"inputs": {p: "e" * 64 for p in device.INPUTS}}, "DIFFERENT_COMMIT"),
            (obj | {"role": "mac"}, "INVALID_OR_DUPLICATE"),
            (obj | {"host": {"os_matches": False}}, "UNSUPPORTED_PASS"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(device.CheckError, code):
                desk.write_text(json.dumps(modified), encoding="utf-8")
                device.compare((mac, desk))
