import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from chiron import sample
from chiron.cli import execute, parser
from chiron.collectors.network import Page
from chiron.collectors.public_refresh import BOARD, REVIEWED_RULE
from chiron.core import ChironError
from chiron.opportunities import OpportunityStore
from chiron.scholarship_demo import seed_scholarship_demo
from chiron.service import Chiron

from .support import BASE_TIME, LATER, notice, scan, source
from .test_extraction import detail as parsed_detail
from .test_runtime_collection import MemoryFetch, detail, table


class PublicRefreshTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        sample._seed_public_kit(self.root)
        self.options = parser().parse_args(["--data-dir", str(self.root), "refresh-public"])
        self.store = OpportunityStore(self.root)
        self.service = Chiron(self.root)

    def test_installation_fixture_is_searchable_but_never_a_scholarship_candidate(self):
        owner = self.service.memory.create_account()["token"]
        sample_page = self.service.search_opportunities(keyword="장학")
        self.assertEqual(len(sample_page["items"]), 1)
        self.assertEqual(sample_page["items"][0]["freshness"]["data_origin"], "synthetic_example")
        self.assertEqual(sample_page["coverage"]["publisher_observations"], 0)
        self.assertEqual(sample_page["coverage"]["publisher_sources_with_scan"], 0)
        self.assertEqual(
            sample_page["coverage"]["public_refresh_board"]["listing_url"], BOARD.listing_url
        )
        self.assertFalse(self.service.search_opportunities(mode="scholarship")["items"])
        self.assertEqual(
            len(
                self.service.search_opportunities(mode="scholarship", source_id="fixture:install")[
                    "items"
                ]
            ),
            1,
        )
        for mode in ("ranked", "eligibility"):
            result = self.service.recommendations(owner, mode=mode)
            self.assertEqual(result["items"], [])
            self.assertEqual(result["opportunities_considered"], 0)
        self.assertFalse(any(self.service.scholarships(owner)["counts"].values()))
        with patch(
            "chiron.collectors.public_refresh.PublicHTTPS",
            return_value=MemoryFetch({BOARD.listing_url: ChironError("DNS_ERROR", "test network")}),
        ):
            execute(self.options)
        failed = self.service.search_opportunities(mode="scholarship")
        self.assertFalse(failed["items"])
        scope = failed["coverage"]
        self.assertEqual(scope["publisher_sources_with_scan"], 1)
        self.assertEqual(scope["publisher_observation_status"], "no_publisher_observations")
        board = next(src for src in scope["sources"] if src["id"] == BOARD.id)
        self.assertEqual(board["failure_code"], "DNS_ERROR")
        self.assertIsNotNone(board["observed_at"])

    def test_official_refresh_twice_then_outage_preserves_scope_and_fixture(self):
        item = "https://sees.snu.ac.kr/community/notice?bbsidx=12345"
        title = "합성 검증용 장학 지원 안내"
        self.assertEqual(self.store.search()["items"][0]["source_ids"], ["fixture:install"])
        pages = {
            BOARD.listing_url: Page(BOARD.listing_url, table([(item, title)])),
            item: detail(item, title),
        }
        fake = MemoryFetch(pages)
        with patch("chiron.collectors.public_refresh.PublicHTTPS", return_value=fake) as transport:
            first, repeat = execute(self.options), execute(self.options)
        transport.assert_called_with(frozenset({"sees.snu.ac.kr"}), seconds=45, requests=8)
        self.assertTrue(first["ok"] and repeat["ok"])
        self.assertEqual(first["diagnostics"]["details_parsed"], 1)
        self.assertEqual(fake.calls, [BOARD.listing_url, item] * 2)
        self.assertFalse((self.root / "private.sqlite3").exists())
        for mode in ("all", "scholarship"):
            got = self.service.search_opportunities(keyword="장학", mode=mode)
            self.assertEqual([it["source_ids"] for it in got["items"]], [[BOARD.id]])
            example = self.service.search_opportunities(
                keyword="장학", mode=mode, source_id="fixture:install"
            )
            self.assertEqual([it["modes"] for it in example["items"]], [["fixture"]])
        key = got["items"][0]["id"]
        with patch(
            "chiron.collectors.public_refresh.PublicHTTPS",
            return_value=MemoryFetch(
                {BOARD.listing_url: ChironError("ROBOTS_DISALLOWED", "test policy")}
            ),
        ):
            failed = execute(self.options)
        self.assertFalse(failed["ok"])
        self.assertEqual(failed["records_observed"], 0)
        self.assertEqual(failed["diagnostics"]["failure_code"], "ROBOTS_DISALLOWED")
        self.assertIsNone(failed["diagnostics"]["items_seen"])
        saved = self.store.get(key)
        self.assertEqual(saved["title"], title)
        self.assertFalse(saved["freshness"]["current_recruitment_status_confirmed"])
        self.assertEqual(self.store.search()["next_offset"], None)

    def test_fixture_money_cannot_become_real_across_same_or_different_publishers(self):
        seed_scholarship_demo(self.service)
        for same_source, number in ((True, "302"), (False, "303")):
            with self.subTest(same_source=same_source):
                base = notice(number, title="일반 모집")
                synthetic = parsed_detail(
                    "지원 자격: 재학생", "지원 금액: 1회 80만원", item=base
                ).record
                self.assertIn("support_amount", synthetic.evidence)
                mock_source = source() if same_source else source("additional-publisher")
                self.store.apply([scan(synthetic, publisher=mock_source, observed=LATER)])
                self.store.apply([scan(base, mode="live_snapshot", observed=BASE_TIME)])
                current = self.store.get(base.key, history=True)
                self.assertEqual(current["modes"], ["live_snapshot"])
                self.assertIsNone(current["evidence"]["eligibility"]["value"])
                self.assertNotIn("support_amount", current["evidence"])
                self.assertFalse(current["requirements_complete"])
                self.assertEqual(
                    {v["fields"]["mode"] for v in current["versions"]}, {"fixture", "live_snapshot"}
                )
                self.assertEqual(
                    current["freshness"]["latest_source_scans"]["campus"]["mode"], "live_snapshot"
                )
        self.assertEqual({it["modes"][0] for it in self.store.search()["items"]}, {"live_snapshot"})
        self.assertEqual(
            self.service.search_opportunities(
                mode="scholarship", source_id="fixture:campus-support"
            )["items"][0]["modes"],
            ["fixture"],
        )
        with self.store.recommendation_pool() as (items, total):
            self.assertEqual(total, 2)
            self.assertEqual({it["modes"][0] for it in items}, {"live_snapshot"})

    def test_rc3_promoted_fixture_fields_are_quarantined_until_reobserved(self):
        base = notice("304", title="일반 모집")
        synthetic = parsed_detail("지원 자격: 재학생", "지원 금액: 1회 80만원", item=base).record
        self.store.apply([scan(synthetic)])
        # Construct the persisted rc3 layout: the current mode flipped with higher-ranked
        # fixture fields and their original timestamps. The original fixture revision survives.
        with self.store.db.transaction(write=True) as db:
            row = db.execute(
                "SELECT fields FROM observations WHERE opportunity_id=?", (base.key,)
            ).fetchone()
            old = json.loads(row[0])
            old.pop("origin_isolated")
            old["mode"] = "live"
            db.execute(
                "UPDATE observations SET fields=?,observed_at=? WHERE opportunity_id=?",
                (json.dumps(old), LATER, base.key),
            )
        current = self.store.get(base.key)
        self.assertTrue(current["freshness"]["legacy_fixture_conflict"])
        self.assertIsNone(current["evidence"]["eligibility"]["value"])
        self.assertNotIn("support_amount", current["evidence"])
        checked = parsed_detail("지원 자격: 휴학생", item=base).record
        self.store.apply([scan(checked, mode="live", observed=LATER)])
        refreshed = self.store.get(base.key)
        self.assertNotIn("legacy_fixture_conflict", refreshed["freshness"])
        self.assertIn("휴학생", refreshed["evidence"]["eligibility"]["value"])

    def test_concurrent_source_change_is_preserved_before_public_commit(self):
        item = "https://sees.snu.ac.kr/community/notice?bbsidx=12345"
        title = "합성 검증 장학 공고"
        fetch = MemoryFetch({BOARD.listing_url: Page(BOARD.listing_url, table([(item, title)]))})
        original_get = fetch.get

        def read(url):
            if url == item:
                self.store.register([replace(BOARD, enabled=False)])
                return detail(item, title)
            return original_get(url)

        with (
            patch.object(fetch, "get", side_effect=read),
            patch("chiron.collectors.public_refresh.PublicHTTPS", return_value=fetch),
            self.assertRaises(ChironError) as err,
        ):
            execute(self.options)
        self.assertEqual(err.exception.code, "SOURCE_DISABLED")
        self.assertFalse(self.store.source(BOARD.id).enabled)
        self.assertEqual(self.store.search(source_id=BOARD.id)["items"], [])

    def test_freeze_and_disabled_or_retired_rule_do_not_fetch(self):
        with patch("chiron.collectors.public_refresh.PublicHTTPS") as fetch:
            with patch.dict("os.environ", CHIRON_FREEZE="1"), self.assertRaises(ChironError) as err:
                execute(self.options)
            self.assertEqual(err.exception.code, "FROZEN")
            self.store.register([replace(BOARD, enabled=False)])
            with self.assertRaises(ChironError) as err:
                execute(self.options)
            self.assertEqual(err.exception.code, "SOURCE_DISABLED")
            self.store.register([BOARD])
            self.store.start_rule(BOARD, "local-draft", REVIEWED_RULE)
            with self.assertRaises(ChironError) as err:
                execute(self.options)
            self.assertEqual(err.exception.code, "RULE_UNVALIDATED")
            fetch.assert_not_called()
