"""Replay rc1 incident classes with local controls; archived runner HTML was not retained."""

import hashlib
import json
from pathlib import Path

from chiron.collectors.discovery import auto_develop, discover_boards
from chiron.collectors.network import Page
from chiron.core import ChironError

from .support import HOME, WorkspaceTest, source
from .test_runtime_collection import P2, R1, R2, MemoryFetch, table

ARCHIVE = Path(__file__).resolve().parents[1] / "benchmarks/hardening_022/rc1-run-46162002022.json"


class ArchivedSearchIncidents(WorkspaceTest):
    def test_all_ten_original_incidents_retain_the_first_unverified_stage(self):
        raw = ARCHIVE.read_bytes()
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(),
            "75c8bfc4fb9fd1b551d5ac04815c03dbcb302b82608101a2de64b8c010b494b3",
        )
        rows = json.loads(raw)["jobs"]["Live HTML / 10 preregistered universities"]
        attempts = [item for item in rows if item["stage"] == "discovery"]
        self.assertEqual(len({item["school"] for item in attempts}), 10)
        for event in attempts:
            with self.subTest(school=event["school"], stage=event["stopped_at"]):
                reason = event["reason"]
                if event["stopped_at"] == "homepage":
                    # A successful HTML fetch with no board links is just as unverified.
                    reply = (
                        Page(HOME, "<main>학교 소개</main>")
                        if event["homepage_decoded"]
                        else ChironError(reason, "Archived transport outcome")
                    )
                    found = discover_boards(source(), HOME, MemoryFetch({HOME: reply}))
                    self.assertEqual(found["status"], "UNVERIFIED")
                    self.assertFalse(found["candidates"])
                    self.assertEqual(
                        [f["code"] for f in found["failures"]],
                        [] if event["homepage_decoded"] else [reason],
                    )
                else:
                    # The rc1 log retained the failure stage and code, not the board URL.
                    cursor = None if reason == "HOLDOUT_REQUIRED" else P2
                    first = Page(HOME, table([(R1, "공고 하나"), (R2, "공고 둘")], cursor))
                    fetch = MemoryFetch(
                        {
                            HOME: first,
                            P2: ChironError("CONNECTION_ERROR", "Recorded connection failure"),
                        }
                    )
                    with self.assertRaises(ChironError) as error:
                        auto_develop(self.store, source(), fetch, mode="fixture")
                    self.assertEqual(error.exception.code, reason)
                    self.assertEqual(fetch.calls, [HOME] if cursor is None else [HOME, P2])
