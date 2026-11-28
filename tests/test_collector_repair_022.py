import json
from dataclasses import replace
from unittest.mock import patch

from chiron.collection_jobs import CollectionJobs
from chiron.collectors.discovery import auto_develop
from chiron.collectors.runtime import run_collection
from chiron.core import ChironError
from chiron.engine_demo import HOLDOUT, HOME, LISTING, TITLES, _bundle

from .support import WorkspaceTest, source


class CollectorRepairTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.source = replace(source(), listing_url=LISTING)
        self.at = 1_800_000_000
        self.queue = CollectionJobs(self.store, clock=lambda: self.at)

    def develop(self, capture):
        return auto_develop(self.store, self.source, capture, mode="fixture")

    def prepare(self, *, changes=None, compare_fields=False, max_details=2):
        base = _bundle()
        winner = next(a for a in self.develop(base)["attempts"] if a["passed"])
        version = winner["version"]
        if changes:
            version = "operator-configured"
            self.store.save_rule(self.source, version, winner["rule"] | changes, winner)
        self.store.activate_rule(self.source.id, version)
        self.queue.schedule(
            self.source.id,
            mode="fixture",
            max_pages=2,
            max_details=max_details,
            repair_policy="activate_validated",
        )
        if compare_fields:
            # These same-identity public detail observations predate the listing break.
            capture = _bundle(True)
            validated = next(a for a in self.develop(capture)["attempts"] if a["passed"])
            scan, _ = run_collection(
                self.source, validated["rule"], capture, mode="fixture", max_pages=2, max_details=2
            )
            self.store.apply([scan])
        return version

    def work(self, capture):
        return self.queue.run_one(mode="fixture", fetcher_factory=lambda _source: capture)

    def repaired(self, **options):
        self.prepare(**options)
        incident = self.work(_bundle(True))["repair"]
        self.assertEqual(incident["state"], "activated")
        self.at += 2
        return incident

    def followup(self, capture):
        self.work(capture)
        return self.queue.status()["repairs"][0]

    def test_html_link_next_and_original_page_pair(self):
        capture = _bundle()
        capture.pages[LISTING] = capture.pages[LISTING].split('<a rel="next"')[0] + "</main>"
        capture.pages[LISTING] = (
            f'<head><link rel="next" href="{HOLDOUT}"></head>' + capture.pages[LISTING]
        )
        winner = next(a for a in self.develop(capture)["attempts"] if a["passed"])
        scan, _ = run_collection(
            self.source, winner["rule"], capture, mode="fixture", max_details=0
        )
        self.assertEqual((scan.pages_scanned, len(scan.records)), (2, 4))

    def test_off_board_link_next_cannot_expand_scope(self):
        capture = _bundle()
        capture.pages[LISTING] = (
            '<head><link rel="next" href="https://different.example/board?page=2"></head>'
            + capture.pages[LISTING].split('<a rel="next"')[0]
            + "</main>"
        )
        with (
            patch.object(capture, "get", wraps=capture.get) as get,
            self.assertRaises(ChironError) as caught,
        ):
            self.develop(capture)
        self.assertEqual(caught.exception.code, "HOLDOUT_REQUIRED")
        self.assertEqual([entry.args[0] for entry in get.call_args_list], [LISTING])

    def test_selected_representation_itself_must_reach_holdout(self):
        capture = _bundle()
        for url, start in ((LISTING, 0), (HOLDOUT, 2)):
            doc = {
                "@context": "https://schema.org",
                "@type": "ItemList",
                "itemListElement": [
                    {"name": TITLES[n], "url": HOME + f"notice/{201 + n}"}
                    for n in (start, start + 1)
                ],
            }
            capture.pages[url] += (
                '<script type="application/ld+json">' + json.dumps(doc) + "</script>"
            )
        winner = next(a for a in self.develop(capture)["attempts"] if a["passed"])
        scan, _ = run_collection(
            self.source, winner["rule"], capture, mode="fixture", max_details=0
        )
        self.assertEqual((scan.pages_scanned, len(scan.records)), (2, 4))

    def test_repair_preserves_explicit_detail_and_attachment_boundaries(self):
        incident = self.repaired(changes={"body_selector": "#notice", "attachment_limit": 0})
        config = self.store.rule(self.source.id, incident["candidate_version"])["config"]
        self.assertEqual(
            (config.get("body_selector"), config.get("attachment_limit")), ("#notice", 0)
        )
        event = self.followup(_bundle(True))
        self.assertEqual(event["followup_state"], "failed")

    def test_missing_board_marker_leaves_previous_rule_active(self):
        original = self.prepare(
            changes={"board_marker": "공식 게시판", "empty_marker": "공고 없음"}
        )
        event = self.work(_bundle(True))["repair"]
        self.assertEqual(event["state"], "failed")
        self.assertEqual(self.store.rule(self.source.id)["version"], original)
        self.assertIsNone(event["candidate_version"])

    def test_recollection_detects_disappearing_pagination(self):
        self.repaired()
        changed = _bundle(True)
        changed.pages[LISTING] = changed.pages[LISTING].split('<a rel="next"')[0] + "</main>"
        event = self.followup(changed)
        self.assertEqual(event["followup_state"], "failed")
        self.assertEqual(event["report"]["followup"]["code"], "FOLLOWUP_HOLDOUT_UNOBSERVED")
        self.assertEqual(len(self.store.search()["items"]), 2)
        self.at += 120
        self.assertIsNone(self.work(changed))

    def test_zero_detail_budget_cannot_prove_recollection(self):
        self.repaired(max_details=0)
        event = self.followup(_bundle(True))
        self.assertEqual(event["followup_state"], "failed")
        self.assertEqual(event["report"]["followup"]["code"], "FOLLOWUP_DETAIL_UNOBSERVED")

    def test_recollection_rejects_stale_pinned_rows_on_second_page(self):
        self.repaired()
        changed = _bundle(True)
        changed.pages[HOLDOUT] = changed.pages[LISTING].split('<a rel="next"')[0] + "</main>"
        event = self.followup(changed)
        self.assertEqual(event["followup_state"], "failed")
        self.assertEqual(event["report"]["followup"]["code"], "FOLLOWUP_NOVEL_ROWS_UNCONFIRMED")
        self.assertEqual(event["report"]["followup"]["novel_holdout_rows"], 0)

    def test_lone_novel_row_cannot_approve_unattended_rule(self):
        capture = _bundle()
        capture.pages[HOLDOUT] = (
            capture.pages[HOLDOUT].replace("notice/203", "notice/201").replace(TITLES[2], TITLES[0])
        )
        result = self.develop(capture)
        self.assertFalse(result["validated"])
        self.assertEqual(result["attempts"][0]["novel_holdout_rows"], 1)

    def test_source_field_loss_on_same_checked_notice_stays_unconfirmed(self):
        self.repaired(compare_fields=True)
        changed = _bundle(True)
        url = HOME + "new/view?articleId=201"
        changed.pages[url] = f"<article><h1>{TITLES[0]}</h1><p>세부 사항 업데이트</p></article>"
        event = self.followup(changed)
        self.assertEqual(event["followup_state"], "failed")
        probe = event["report"]["followup"]
        self.assertEqual(probe["code"], "FOLLOWUP_FIELDS_UNCONFIRMED")
        self.assertEqual(probe["unconfirmed_prior_fields"], {"deadline_at": 1, "eligibility": 1})
        self.assertEqual(probe["details_verified"], 2)

    def test_genuinely_unpublished_fields_are_not_required(self):
        self.repaired()
        changed = _bundle(True)
        for index in range(4):
            url = HOME + f"new/view?articleId={201 + index}"
            changed.pages[url] = (
                f"<article><h1>{TITLES[index]}</h1><p>세부 일정은 추후 공지합니다.</p></article>"
            )
        self.assertEqual(self.followup(changed)["followup_state"], "recollected")

    def test_explicit_rolling_deadline_replaces_former_fixed_deadline(self):
        self.repaired(compare_fields=True)
        changed = _bundle(True)
        url = HOME + "new/view?articleId=201"
        changed.pages[url] = (
            f"<article><h1>{TITLES[0]}</h1><p>접수 마감: 채용 시 마감</p><p>지원 자격: 재학생</p></article>"
        )
        self.assertEqual(self.followup(changed)["followup_state"], "recollected")
