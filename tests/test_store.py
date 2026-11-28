from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from chiron.core import ChironError, Evidence, EvidenceStatus, Health, Record, Scan, Source
from chiron.service import Chiron

from .support import BASE_TIME, HOME, LATER, WorkspaceTest, notice, scan, source


class StoreTests(WorkspaceTest):
    def test_idempotent_replay_and_same_title_distinct_notices(self):
        a, b = notice("101"), notice("102")
        first = self.store.apply([scan(a, b)])
        replay = self.store.apply([scan(a, b)])
        self.assertEqual(first, replay)
        self.assertEqual(len(Chiron(self.location).public.search()["items"]), 2)
        self.assertEqual(len(self.store.get(a.key, history=True)["versions"]), 1)

    def test_two_sources_share_same_official_url(self):
        original = notice()
        upstream = Source(
            "other", "다른 출처", "external", "https://other.example.org/", "legacy-radar"
        )
        other = Record("another-id", f"{original.url}?utm_campaign=foo", original.title, ("job",))
        self.store.apply([scan(original), scan(other, publisher=upstream)])
        [row] = self.store.search()["items"]
        self.assertEqual(row["source_ids"], ["campus", "other"])
        self.assertEqual(row["categories"], ["general", "job"])

    def test_untrusted_official_claim_rejected_atomically(self):
        bogus = Source(
            "bogus", "다른 출처", "external", "https://other.example.org/", "legacy-radar"
        )
        with self.assertRaises(ValueError):
            self.store.apply([scan(notice()), scan(notice("102"), publisher=bogus)])
        self.assertEqual(self.store.search()["items"], [])
        self.assertEqual(self.store.coverage()["registered_sources"], 0)

    def test_correction_and_same_repeated_value_are_distinct_versions(self):
        first = notice(deadline="2026-12-10")
        self.store.apply([scan(first)])
        self.store.apply([scan(notice(deadline="2026-12-11"), observed=LATER)])
        self.store.apply(
            [scan(notice(deadline="2026-12-10"), observed="2026-11-29T06:00:00+00:00")]
        )
        row = self.store.get(first.key, history=True)
        self.assertEqual(row["evidence"]["deadline_at"]["value"], "2026-12-10")
        self.assertEqual([x["version"] for x in row["versions"]], [1, 2, 3])
        self.assertEqual(
            row["versions"][1]["fields"]["record"]["evidence"]["deadline_at"]["value"], "2026-12-11"
        )

    def test_shallow_retry_does_not_refresh_detail_evidence(self):
        first = notice(deadline="2026-12-10")
        self.store.apply([scan(first)])
        self.store.apply([scan(notice(), observed=LATER)])
        evidence = self.store.get(first.key)["evidence"]["deadline_at"]
        self.assertEqual(evidence["status"], EvidenceStatus.VERIFIED)
        self.assertEqual(evidence["observed_at"], BASE_TIME)

    def test_older_update_does_not_override_new_observation(self):
        first = notice(deadline="2026-12-10")
        self.store.apply([scan(first, observed=LATER)])
        self.store.apply([scan(notice(deadline="2026-12-11"))])
        self.assertEqual(
            self.store.get(first.key)["evidence"]["deadline_at"]["value"], "2026-12-10"
        )

    def test_verified_conflicting_deadlines_preserved(self):
        first = notice(deadline="2026-12-10")
        self.store.apply([scan(first)])
        self.store.apply(
            [scan(notice(deadline="2026-12-11"), publisher=source("mirrored"), observed=LATER)]
        )
        fields = self.store.get(first.key)["evidence"]
        self.assertEqual(fields["deadline_at"]["status"], "CONFLICT")
        self.assertEqual(len(fields["deadline_at"]["alternatives"]), 1)
        self.assertEqual(fields["eligibility"], {"status": "UNVERIFIED", "value": None})

    def test_false_empty_and_coverage_persists_old_data(self):
        first = notice()
        self.store.apply([scan(first, mode="live_snapshot")])
        self.store.apply(
            [
                Scan(source(), Health.BLOCKED, LATER, failure_code="ROBOTS_DISALLOWED"),
                Scan(
                    source("empty"),
                    Health.EMPTY_VERIFIED,
                    LATER,
                    window="one exact page",
                    pages_scanned=1,
                    items_seen=0,
                    listing_parsed=True,
                ),
                Scan(source("limited"), Health.PARTIAL, LATER, window="output cap", truncated=True),
            ]
        )
        response = self.store.search()
        self.assertEqual([first.key], [item["id"] for item in response["items"]])
        self.assertEqual(
            response["coverage"]["statuses"], {"BLOCKED": 1, "EMPTY_VERIFIED": 1, "PARTIAL": 1}
        )
        blocked = next(s for s in response["coverage"]["sources"] if s["id"] == "campus")
        self.assertEqual(blocked["last_listing_success_at"], BASE_TIME)
        self.assertEqual(blocked["failure_code"], "ROBOTS_DISALLOWED")

    def test_empty_invalid_without_proof(self):
        for modification in (
            {"truncated": True},
            {"failure_code": "TIMEOUT"},
            {"items_seen": None},
            {"listing_parsed": False},
            {"window": None},
            {"pages_scanned": 0},
        ):
            state = dict(
                source=source(),
                status=Health.EMPTY_VERIFIED,
                observed_at=LATER,
                window="one page",
                pages_scanned=1,
                items_seen=0,
                listing_parsed=True,
            )
            with self.subTest(modification=modification), self.assertRaises(ValueError):
                Scan(**(state | modification))

    def test_parallel_replays_share_one_observation_version(self):
        record = notice()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.store.apply([scan(record)]), range(8)))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(len(self.store.get(record.key, history=True)["versions"]), 1)

    def test_limit_and_keyword_filters(self):
        A = notice("101", title="인턴 모집")
        B = notice("102", title="공모전")
        self.store.apply([scan(A, B)])
        self.assertEqual(len(self.store.search(limit=1)["items"]), 1)
        self.assertEqual(self.store.search(limit=1)["next_offset"], 1)
        self.assertEqual(self.store.search(keyword="공모")["items"][0]["id"], B.key)
        self.assertEqual(self.store.search(keyword="' OR 1=1")["items"], [])

    def test_public_and_private_data_files_are_distinct(self):
        self.chiron.memory.create_account()
        self.assertNotEqual(self.store.db.path, self.chiron.memory.db.path)
        with self.store.db.transaction() as connection:
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master")}
        self.assertNotIn("accounts", tables)

    def test_unknown_rule_and_rejected_rule_cannot_activate(self):
        self.store.save_rule(source(), "v1", {}, {"passed": False})
        with self.assertRaisesRegex(ChironError, "Only independently validated"):
            self.store.activate_rule("campus", "v1")
        with self.assertRaisesRegex(ChironError, "not found"):
            self.store.rule("campus")

    def test_rechecked_copy_with_explicit_verified_title(self):
        original = notice(title="목록 제목")
        detail = replace(
            original,
            evidence={
                "title": Evidence(
                    "상세 제목", original.url, "상세", "fixture", EvidenceStatus.VERIFIED
                ),
            },
        )
        self.store.apply([scan(detail)])
        self.assertEqual(self.store.get(original.key)["title"], "상세 제목")
        self.assertEqual(self.store.get(original.key)["official_url"], f"{HOME}/101")
