import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks.compatibility import gate
from scripts import verify_environment as probe


class CompatibilityGateTests(unittest.TestCase):
    def test_incomplete_or_changing_sources_fail_the_strict_gate(self):
        report = gate.read_json(gate.FROZEN_REPORT)
        for sources in ({}, {"before": {"sha": "a"}, "after": {"sha": "b"}}):
            with self.subTest(sources=sources):
                report["measured_sources"] = sources
                self.assertEqual(
                    gate.local_gates(report)["sources_unchanged_during_measurement"], "FAILED"
                )

    def test_identity_diff_covers_each_mismeasurement(self):
        old = [
            ["a", "https://a.example/1", None],
            ["b", "https://b.example/1", "https://b.example/1"],
        ]
        new = [
            ["a", "https://a.example/1", "https://a.example/1"],
            ["c", "https://c.example/1", None],
        ]
        self.assertEqual(
            gate.difference(old, new),
            {
                "missing_ids": ["b"],
                "unexpected_ids": ["c"],
                "changed_urls": [{"id": "a", "baseline": old[0][1:], "candidate": new[0][1:]}],
            },
        )
        self.assertNotEqual(
            gate.identity_summary(old)["id_canonical_official_sha256"],
            gate.identity_summary(new)["id_canonical_official_sha256"],
        )

    def test_transport_only_credits_actual_protocol_evidence(self):
        denied = probe.transport_stages(
            [{"stage": "robots", "code": "DNS_ERROR"}],
            [{"stage": "listing", "code": "ROBOTS_UNVERIFIED", "cause": "DNS_ERROR"}],
        )
        self.assertEqual(denied["dns"]["status"], "FAILED")
        self.assertEqual(denied["tls"]["status"], "NOT_VERIFIED")
        self.assertEqual(denied["robots"]["status"], "ROBOTS_UNVERIFIED")
        allowed = probe.transport_stages(
            [{"stage": "robots", "http_status": 200}], [{"stage": "listing", "allowed": False}]
        )
        self.assertEqual(allowed["tls"]["status"], "PASSED")
        self.assertEqual(allowed["robots"]["status"], "ROBOTS_DISALLOWED")

    def test_frozen_live_probe_performs_no_collection_or_socket_request(self):
        src = gate.ROOT / "benchmarks/fieldwork/snu/source.json"
        cmd = [
            sys.executable,
            str(gate.ROOT / "scripts/verify_environment.py"),
            "--source",
            str(src),
            "--strict-chain",
        ]
        run = subprocess.run(
            cmd, env={**os.environ, "CHIRON_FREEZE": "1"}, capture_output=True, timeout=15
        )
        self.assertEqual(run.returncode, 1)
        report = json.loads(run.stdout)
        for section in report.values():
            self.assertEqual(section["status"], "NOT_ATTEMPTED")
            self.assertEqual(section["reason"], "FROZEN")

    def test_fixture_path_requires_same_detail_identity_in_db(self):
        from chiron.collectors.network import PublicHTTPS
        from chiron.core import Source

        home = "https://board.example.org/notices"
        row = home + "/123"
        title = "합성 판정용 테스트 공고"
        source = Source(
            "probe-test", "테스트", "university", home, "board-rule", "test-school", True
        )
        rule = {
            "version": "fixture-only",
            "config": {
                "format": "html",
                "rule": {"host": "board.example.org", "prefix": "/notices/", "suffix": ""},
            },
        }
        payload = {
            "https://board.example.org/robots.txt": ("text/plain", b"User-agent: *\nAllow: /"),
            home: ("text/html", f'<a href="{row}">{title}</a>'.encode()),
            row: (
                "text/html",
                f"<article><h1>{title}</h1><p>접수 마감일 2026년 12월 12일</p></article>".encode(),
            ),
        }

        def canned_fetch(transport, url, delay):
            media, body = payload[url]
            transport.remaining -= 1
            return 200, {"content-type": media + "; charset=utf-8"}, body

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(PublicHTTPS, "_request", canned_fetch),
            patch.object(probe, "probe_mcp", return_value={"status": "TEST_DOUBLE"}) as sdk,
        ):
            report, notice_id = probe.live_probe(Path(tmp), source, rule)
        self.assertEqual(report["stages"]["detail"]["parsed"], 1)
        self.assertEqual(report["stages"]["sqlite"]["detail_row_id"], notice_id)
        self.assertIsNotNone(notice_id)
        sdk.assert_called_once_with(Path(tmp), notice_id, None)
        self.assertEqual(report["stages"]["attachment"]["status"], "NOT_ATTEMPTED")
        self.assertEqual(report["requests"], 3)
