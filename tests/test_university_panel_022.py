import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from benchmarks.operational.measure_universities import PrimaryTitles, one, saved_failure, sha
from chiron.core import canonical_url
from chiron.engine_demo import HOME, _bundle


class PanelMeasurementTests(TestCase):
    def test_primary_source_excludes_navigation_and_hidden_headings(self):
        reader = PrimaryTitles()
        reader.feed(
            "<nav><h1>비공개</h1></nav><h3>다른 공고</h3><main><h2>공개 <span hidden>비공개</span>제목</h2></main>"
        )
        reader.close()
        self.assertEqual(reader.titles, [("h2", "공개 제목")])

    def test_published_failure_trace_can_be_replayed_without_network(self):
        report = (
            Path(__file__).resolve().parents[1]
            / "benchmarks/operational/university_native_baseline.json"
        )
        for row in json.loads(report.read_bytes())["universities"]:
            capture, fingerprint = saved_failure(row)
            self.assertEqual(fingerprint, row["capture_file_sha256"])
            self.assertEqual(
                capture["errors"][canonical_url(row["homepage"])]["cause"], "DNS_ERROR"
            )

    def test_positive_full_scoring_path_uses_two_distinct_heldout_details(self):
        pages = _bundle().pages
        trace = {
            "started_at": "2026-11-28T00:00:00+00:00",
            "transport_requests": 0,
            "errors": {},
            "sitemaps": {},
            "pages": {
                url: {
                    "page": {"url": url, "html": body, "media_type": "text/html"},
                    "decoded_sha256": sha(body.encode()),
                }
                for url, body in pages.items()
            },
        }
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "aaaaaaaaaaaaaaaa.json").write_text(json.dumps(trace), encoding="utf-8")
            row = one({"homepage": HOME, "name": "합성", "rank_sha256": "a" * 64}, folder, False)
        self.assertTrue(row["usable_collector"])
        self.assertTrue(row["followup_reached"])
        self.assertEqual(row["detail_titles_matched"], 2)
        self.assertEqual(row["transport_requests"], 0)
