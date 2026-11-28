import importlib.util
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from benchmarks.hardening_022 import verify_collection as study
from benchmarks.operational.measure_universities import one, sha
from chiron.collectors.extraction import extract_detail
from chiron.collectors.network import Page
from chiron.core import Source
from chiron.engine_demo import HOLDOUT, HOME, LISTING, TITLES, _bundle
from tests.support import notice

SDK_AVAILABLE = importlib.util.find_spec("mcp") is not None


class HardeningBenchmarkTests(TestCase):
    def test_panels_frozen_and_disjoint(self):
        a, b = study.load_panel("regression"), study.load_panel("independent")
        self.assertEqual((len(a), len(b)), (10, 5))
        self.assertFalse({r["school"] for r in a} & {r["school"] for r in b})
        self.assertEqual([sum(bool(r.get(k)) for r in b) for k in study.FIELDS], [4, 4])
        self.assertEqual(
            study.summarize_fields([study.field_scores(r) for r in b])["deadline"],
            {
                "provision": study.ratio(0, 4),
                "accuracy": study.ratio(0, 0),
                "absent_but_returned": 0,
                "ungraded_returns": 0,
            },
        )

    def test_homepage_arm_cannot_pass_sentinel_to_factory(self):
        row = dict(
            homepage_decoded=False,
            board_candidate=None,
            validated_rule=False,
            usable_collector=False,
            failures=[],
        )
        with patch.object(study, "one", return_value=row) as measure:
            study.homepage_arm("학교", HOME, "a" * 64)
        self.assertEqual(set(measure.call_args.args[0]), {"name", "homepage", "rank_sha256"})
        self.assertFalse(measure.call_args.kwargs["retain_capture"])

    def test_supplied_identity_is_not_a_duplicate_title_on_a_different_record(self):
        source = Source("test", "test", "university", LISTING, "html", "test", True)
        page = Page(LISTING, _bundle().pages[LISTING])
        hosts = frozenset({"campus.example.org"})
        self.assertIsNone(study.listing_target(page, source, hosts, HOME + "notice/208", TITLES[0]))
        self.assertIsNotNone(
            study.listing_target(page, source, hosts, HOME + "notice/201", TITLES[0])
        )

    def test_score_preserves_precision_scope_and_excerpt_provenance(self):
        src = Source("test", "test", "university", LISTING, "html", "test", True)
        url = HOME + "notice/201"
        page = Page(url, _bundle().pages[url])
        r = replace(notice(), url=url, official_url=url, title=TITLES[0])
        extracted = extract_detail(r, page.html, source=src, page_url=url)
        gold = {"deadline": "2026-12-11T17:00:00+09:00", "eligibility": ["재학생"]}
        correct = study.field_scores(gold, extracted.record, page)
        self.assertTrue(correct["deadline"]["correct"])
        self.assertTrue(correct["eligibility"]["correct"])
        self.assertFalse(
            study.field_scores(dict(gold, deadline="2026-12-11"), extracted.record, page)[
                "deadline"
            ]["correct"]
        )
        incomplete = dict(
            gold,
            eligibility=["선정 프로그램 이수 재학생"],
            eligibility_required_groups=[["선정 프로그램 이수"], ["재학생"]],
        )
        self.assertFalse(
            study.field_scores(incomplete, extracted.record, page)["eligibility"]["correct"]
        )
        changed = study.field_scores(gold, extracted.record, Page(url, page.html + "<br>"))
        self.assertFalse(changed["deadline"]["correct"])
        negative = study.field_scores(
            dict(gold, field_status={"deadline": "absent_from_visible_html"}),
            extracted.record,
            page,
        )
        stats = study.summarize_fields([correct, negative, study.field_scores(gold)])
        self.assertEqual(stats["deadline"]["accuracy"], study.ratio(1, 2))
        self.assertEqual(stats["deadline"]["provision"], study.ratio(1, 2))
        self.assertEqual(stats["deadline"]["absent_but_returned"], 1)

    @skipUnless(SDK_AVAILABLE, "Install optional MCP requirements for stdio protocol tests")
    def test_two_novel_detail_records_roundtrip_over_actual_stdio(self):
        pages = _bundle().pages
        capture = {
            "started_at": "2026-11-29T00:00:00+00:00",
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
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "aaaaaaaaaaaaaaaa.json").write_text(json.dumps(capture), encoding="utf-8")
            row = one(
                {"homepage": HOME, "name": "합성", "rank_sha256": "a" * 64},
                folder,
                False,
                inspect_scan=study.home_readback,
                inspect_listings=study.observed_bulletins,
            )
        self.assertTrue(row["usable_collector"])
        self.assertEqual(row["holdout_url"], HOLDOUT)
        self.assertIn(
            study.bulletin_signature(HOME + "notice/203", TITLES[2]), row["published_links"]
        )
        self.assertNotIn(
            study.bulletin_signature(HOME + "notice/202", TITLES[2]), row["published_links"]
        )
        checked = row["readback"]
        self.assertEqual(checked["verified_records"], 2, checked)
        self.assertEqual(checked["same_detail_with_both_field_excerpts"], 2)
        self.assertEqual(checked["field_counts"]["deadline_at"], 2)
        self.assertEqual(checked["mcp"]["status"], "PASSED", checked)
        self.assertTrue(
            all(r["search"] and r["detail"] and r["evidence"] for r in checked["mcp"]["records"])
        )

    def test_early_closure_requires_same_document_and_visible_condition(self):
        src = Source("test", "test", "university", LISTING, "html", "test", True)
        url = HOME + "notice/201"
        page = Page(url, _bundle().pages[url].replace("</article>", "<p>선착순 접수</p></article>"))
        base = replace(notice(), url=url, official_url=url, title=TITLES[0])
        record = extract_detail(base, page.html, source=src, page_url=url).record
        evidence = record.evidence.copy()
        deadline = evidence["deadline_at"]
        evidence["deadline_mode"] = replace(
            deadline, value="first_come", precision=None, locator="p[3]", quote="선착순 접수"
        )
        gold = {"deadline": "2026-12-11T17:00:00+09:00", "early_close": True}
        scored = study.field_scores(gold, replace(record, evidence=evidence), page)["deadline"]
        self.assertTrue(scored["correct"])
        self.assertTrue(scored["capacity_caveat_in_evidence"])
        evidence["deadline_mode"] = replace(evidence["deadline_mode"], url=HOME + "notice/202")
        self.assertFalse(
            study.field_scores(gold, replace(record, evidence=evidence), page)["deadline"][
                "capacity_caveat_in_evidence"
            ]
        )

    def test_denied_listing_retains_its_school_and_applicable_fields(self):
        from chiron.core import ChironError

        class Denied:
            remaining = 9
            request_limit = 10
            events = [{"stage": "robots", "code": "DNS_ERROR"}]
            decisions = [{"stage": "listing", "code": "ROBOTS_UNVERIFIED", "cause": "DNS_ERROR"}]

            def get(self, url):
                if url != LISTING:
                    raise AssertionError("Retried after a failed same-host policy lookup")
                raise ChironError("ROBOTS_UNVERIFIED", "No policy") from ChironError(
                    "DNS_ERROR", "DNS"
                )

        row = {
            "school": "합성",
            "listing_url": LISTING,
            "detail_url": HOME + "notice/201",
            "sample_title": TITLES[0],
            "deadline": "2026-12-11",
        }
        with patch.object(study, "ObservedHTTPS", return_value=Denied()):
            outcome = study.seeded_arm(row)
        self.assertEqual(outcome["detail_failure"]["code"], "PRIOR_HOST_FAILURE")
        self.assertEqual(outcome["fields"]["deadline"]["outcome"], "SOURCE_UNVERIFIED")
        home = {
            "homepage_decoded": False,
            "board_discovered": False,
            "validated_rule": False,
            "usable_collector": False,
            "status": "UNVERIFIED",
        }
        summary = study.summarize([{"homepage": home, "seeded": outcome}])
        self.assertEqual(summary["unavailable_home_reported_empty"], study.ratio(0, 1))
        self.assertEqual(summary["home_full_pipeline"], study.ratio(0, 1))
        self.assertEqual(summary["fixed_list_sentinel_recall"], study.ratio(0, 1))
        self.assertEqual(summary["known_detail_reach"], study.ratio(0, 1))
        self.assertEqual(summary["deadline"]["provision"], study.ratio(0, 1))
        self.assertIsNone(summary["deadline"]["accuracy"]["ratio"])
