import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from chiron.core import ChironError, digest
from chiron.opportunities import OpportunityStore
from chiron.sample import SAMPLE_IDENTITY, identity, initialize


class InstalledSnapshotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "한글 자료"

    def test_competing_clients_publish_the_same_complete_snapshot(self):
        with ThreadPoolExecutor(max_workers=3) as executor:
            results = list(executor.map(initialize, [self.data] * 3))
        self.assertEqual(sum(item["created"] for item in results), 1)
        self.assertEqual(identity(self.data / "public.sqlite3"), SAMPLE_IDENTITY)
        self.assertFalse((self.data / "private.sqlite3").exists())
        self.assertTrue(OpportunityStore(self.data).search(keyword="장학")["items"])

    def test_field_check_keeps_the_original_publication_time_and_eligibility_uncertainty(self):
        initialize(self.data)
        url = "https://geo.cnu.ac.kr/notice/?vid=1267"
        entry = OpportunityStore(self.data).get(digest(url)[:32], history=True)
        fields = entry["evidence"]
        self.assertEqual(fields["deadline_at"]["value"], "2026-11-30T11:00:00+09:00")
        self.assertEqual(fields["eligibility"]["status"], "PARTIAL")
        self.assertNotEqual(
            fields["deadline_at"]["observed_at"], fields["published_at"]["observed_at"]
        )
        self.assertEqual(entry["modes"], ["live_snapshot"])
        self.assertFalse(entry["requirements_complete"])
        self.assertEqual(len(entry["versions"]), 2)

    def test_existing_empty_public_database_is_preserved(self):
        store = OpportunityStore(self.data)
        before = store.db.path.read_bytes()
        result = initialize(self.data)
        self.assertFalse(result["created"])
        self.assertEqual(result["stored_unique_opportunities"], 0)
        self.assertEqual(before, store.db.path.read_bytes())

    def test_frozen_sample_does_not_create_directories(self):
        with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}), self.assertRaises(ChironError):
            initialize(self.data)
        self.assertFalse(self.data.exists())
