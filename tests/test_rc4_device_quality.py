import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import rc4_collection_probe as pilot
from scripts import verify_device as device


class Rc4QualityTests(unittest.TestCase):
    def test_bounded_real_driver_stops_at_first_dns_failure(self):
        from chiron.collectors.network import PublicHTTPS
        from chiron.core import ChironError

        with patch.object(
            PublicHTTPS, "_request", side_effect=ChironError("DNS_ERROR", "fixture")
        ) as request:
            actual = pilot.run(device.ROOT)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(actual["first_failure"]["cause"], "DNS_ERROR")
        self.assertEqual(actual["status"], "BLOCKED")
        self.assertIsNone(actual["stages"]["listing"]["rows"])
        self.assertEqual(actual["stages"]["mcp_stdio"]["status"], "NOT_ATTEMPTED")

    def test_duplicate_page_or_partial_field_cannot_open_the_next_panel(self):
        ev = SimpleNamespace(status="VERIFIED", quote="text", locator="detail", content_sha256="h")
        record = SimpleNamespace(key="one", evidence={"eligibility": ev, "deadline_at": ev})
        scan = SimpleNamespace(
            source=SimpleNamespace(id="board", listing_url="https://example.org"),
            observed_at="time",
        )
        stats = {
            "listing_pages": [
                {"url_sha256": "a", "novel_records": 5},
                {"url_sha256": "b", "novel_records": 2},
            ],
            "failures": [],
            "details_attempted": 1,
            "attachments_discovered": 1,
            "attachments_attempted": 1,
            "attachments_parsed": 1,
        }
        fetcher = SimpleNamespace(events=[], decisions=[], request_limit=10, remaining=5)
        readback = {"sqlite": "PASSED", "verified_records": 1, "mcp": {"status": "PASSED"}}

        def assess():
            return pilot.summarize(
                scan,
                stats,
                fetcher,
                [record],
                readback,
                lambda *_: {k: {"status": "PASSED"} for k in ("dns", "tls", "robots")},
            )

        self.assertIsNone(device.panel_prerequisite({"registered_pilot": assess()}, True))
        self.assertEqual(
            device.panel_prerequisite({"registered_pilot": assess()}, False)["status"], "NOT_TESTED"
        )
        stats.update(attachments_discovered=2, attachments_attempted=1, attachments_parsed=1)
        self.assertEqual(assess()["stages"]["attachment"]["status"], "PARTIAL")
        stats.update(attachments_discovered=0, attachments_attempted=0, attachments_parsed=0)
        observed_empty = assess()
        self.assertEqual(observed_empty["status"], "PASSED")
        self.assertEqual(observed_empty["stages"]["attachment"]["status"], "NONE_OBSERVED")
        self.assertEqual(observed_empty["stages"]["attachment"]["parsed"], 0)
        stats["details_attempted"] = 2
        self.assertNotEqual(assess()["status"], "PASSED")
        stats["details_attempted"] = 1
        stats["listing_pages"][1]["novel_records"] = 0
        self.assertEqual(assess()["status"], "PARTIAL")
        stats["listing_pages"][1]["novel_records"] = 2
        record.evidence["eligibility"] = SimpleNamespace(**(vars(ev) | {"status": "PARTIAL"}))
        actual = assess()
        self.assertEqual(actual["stages"]["field_extraction"]["verified_same_record_ids"], [])
        self.assertEqual(
            device.panel_prerequisite({"registered_pilot": actual}, True)["status"], "BLOCKED"
        )

    def test_offline_requires_a_matching_interpreter_and_attested_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            house = Path(folder)
            (house / "requirements.lock").write_text("test")
            lock = device.sha(house / "requirements.lock")
            with self.assertRaisesRegex(device.CheckError, "NATIVE_WHEELHOUSE_TARGET_MISMATCH"):
                device.check_native_lock(house, lock)
            metadata = {
                "lock_sha256": lock,
                "os": device.platform.system(),
                "architecture": device.platform.machine(),
                "python": device.platform.python_version(),
            }
            target = house / "target.json"
            target.write_text(json.dumps(metadata))
            device.check_native_lock(house, lock)
            target.write_text(json.dumps(metadata | {"python": "9.9.9"}))
            with self.assertRaisesRegex(device.CheckError, "NATIVE_WHEELHOUSE_TARGET_MISMATCH"):
                device.check_native_lock(house, lock)
