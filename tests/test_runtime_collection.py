import io
import json
import zipfile
from dataclasses import replace
from unittest.mock import patch

from chiron.collectors.discovery import auto_develop, discover_boards, independent_labels
from chiron.collectors.factory import board_hosts
from chiron.collectors.network import Document, Page, PublicHTTPS
from chiron.collectors.runtime import develop_rule, repair_rule, run_collection, validate_config
from chiron.core import ChironError, Health

from .support import HOME, HOST, WorkspaceTest, source

RULE = {"format": "html", "rule": {"host": HOST, "prefix": "/board/", "suffix": ""}}
JSON_RULE = {
    "format": "json",
    "items": "data.items",
    "title": "title",
    "url": "url",
    "next": "next",
    "total": "total",
}
P2 = HOME + "?page=2"
R1, R2, R3, R4 = (f"{HOME}/{n}" for n in range(101, 105))
A = "채용 인턴 모집"
B = "학부 장학생 모집"
C = "전력 시스템 경진대회"
D = "연구실 인턴 모집"


def table(rows, following=None):
    body = "<h1>공식 공지사항</h1><table><thead><tr><th>구분</th><th>제목</th></tr></thead><tbody>"
    for link, title in rows:
        body += f'<tr><td>공지</td><td><a href="{link}">{title}</a></td></tr>'
    body += "</tbody></table>"
    return body + (f'<a rel="next" href="{following}">다음 페이지</a>' if following else "")


def api(url, items, **extra):
    return Page(
        url,
        json.dumps(
            {"data": {"items": [{"url": link, "title": title} for link, title in items]}, **extra}
        ),
        "application/json",
    )


def detail(url, title, body="접수 마감일: 2026년 12월 11일 오후 5시"):
    return Page(url, f"<article><h1>{title}</h1><p>{body}</p></article>")


class MemoryFetch:
    def __init__(self, pages):
        self.pages = dict(pages)
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        entry = self.pages.get(url, ChironError("NOT_FOUND", "Absent from test input"))
        if isinstance(entry, list):
            entry = entry.pop(0)
        if isinstance(entry, Exception):
            raise entry
        return entry

    get_document = get


class RuntimeTests(WorkspaceTest):
    def run_board(self, pages, config=RULE, **options):
        fetch = MemoryFetch(pages)
        scan, report = run_collection(source(), config, fetch, mode="fixture", **options)
        self.assertEqual(scan.stages["unique_records"], len(scan.records))
        return scan, report, fetch

    def test_pagination_hydration_and_database(self):
        pages = {
            HOME: api(HOME, [(R1, A), (R2, B)], next=P2, total=3),
            P2: api(P2, [(R2, B), (R3, C)], next=None, total=3),
            R1: detail(R1, A),
            R2: detail(R2, B),
            R3: detail(R3, C),
        }
        scan, report, fetch = self.run_board(pages, JSON_RULE)
        self.assertEqual(scan.status, Health.WORKING)
        self.assertEqual(scan.details_checked, 3)
        self.assertEqual(report["items_seen"], 4)
        self.assertEqual(report["duplicate_rows"], 1)
        self.assertEqual(report["detail_ok_urls"], [R1, R2, R3])
        self.assertEqual(fetch.calls, [HOME, P2, R1, R2, R3])
        self.store.apply([scan])
        self.assertEqual(
            self.store.get(scan.records[0].key)["evidence"]["deadline_at"]["value"][:10],
            "2026-12-11",
        )
        self.assertEqual(scan.coverage()["stages"]["listing_complete"], True)

    def test_partial_detail_budget_and_redirected_post_identity(self):
        pages = {HOME: api(HOME, [(R1, A), (R2, B)], next=None, total=2), R2: detail(R2, A)}
        scan, report, fetch = self.run_board(
            pages, JSON_RULE, max_details=1, select_details=lambda rows, n: [rows[-1], rows[0]]
        )
        self.assertEqual(scan.status, Health.PARTIAL)
        self.assertEqual(report["details_unattempted"], 1)
        self.assertEqual(report["failure_code"], "DETAIL_PARSE_FAILED")
        self.assertEqual(scan.details_checked, 0)
        self.assertEqual(fetch.calls, [HOME, R2])

    def test_max_pages_is_incomplete_and_pagination_loop_not_empty(self):
        page = api(HOME, [(R1, A)], next=P2, total=2)
        scan, report, _ = self.run_board({HOME: page}, JSON_RULE, max_pages=1, max_details=0)
        self.assertTrue(scan.truncated)
        self.assertEqual(report["end_reason"], "page_limit")
        scan, report, _ = self.run_board(
            {HOME: page, P2: api(P2, [(R1, A)], next=P2, total=2)},
            JSON_RULE,
            max_pages=3,
            max_details=0,
        )
        self.assertEqual(report["failure_code"], "PAGINATION_LOOP")
        self.assertEqual(scan.status, Health.PARTIAL)

    def test_inconsistent_total_missing_rows_and_skipped_bad_row(self):
        scan, report, _ = self.run_board(
            {HOME: api(HOME, [(R1, A), ("http://else.example.net/post", B)], next=None, total=2)},
            JSON_RULE,
            max_details=0,
        )
        self.assertTrue(scan.truncated)
        self.assertEqual(report["invalid_rows"], 1)
        self.assertEqual(report["unique_records"], 1)
        self.assertIn("COVERAGE_INCOMPLETE", [x["code"] for x in report["failures"]])

    def test_only_confirmed_empty_can_return_verified(self):
        valid = api(HOME, [], next=None, total=0)
        scan, _, _ = self.run_board({HOME: valid}, JSON_RULE)
        self.assertEqual(scan.status, Health.EMPTY_VERIFIED)
        for content in (
            api(HOME, [], next=None),
            api(HOME, [], next=P2, total=0),
            Page(HOME, '{"error": "unavailable"}'),
        ):
            scan, _, _ = self.run_board({HOME: content}, JSON_RULE, max_pages=1)
            self.assertNotEqual(scan.status, Health.EMPTY_VERIFIED)

    def test_html_empty_requires_board_identity_and_visible_empty_message(self):
        config = RULE | {"board_marker": "공지사항", "empty_marker": "게시물이 없습니다"}
        base = "<h1>공지사항</h1>"
        scan, _, _ = self.run_board({HOME: Page(HOME, base + "<p>게시물이 없습니다</p>")}, config)
        self.assertEqual(scan.status, Health.EMPTY_VERIFIED)
        for page in (
            base + "<div hidden><p>게시물이 없습니다</p></div>",
            base + "<p>게시물이 없습니다</p><a rel='next' href='?page=2'>다음</a>",
            "<h1>다른 게시판</h1><p>게시물이 없습니다</p>",
            base + "<p>게시물이 없습니다</p><input type='password'>",
            base
            + "<p>게시물이 없습니다</p><a href='/board/101?api_key=private'>학부 채용 공고</a>",
        ):
            scan, _, _ = self.run_board({HOME: Page(HOME, page)}, config)
            self.assertNotEqual(scan.status, Health.EMPTY_VERIFIED)

    def test_duplicate_and_numeric_page_navigation(self):
        page = Page(HOME, table([(R1, A), (R1, A)]) + '<a href="?page=2">2</a>')
        scan, report, fetch = self.run_board(
            {HOME: page, P2: Page(P2, table([(R2, B)]))}, max_details=0
        )
        self.assertEqual(report["duplicate_rows"], 1)
        self.assertEqual(report["items_seen"], 3)
        self.assertEqual(fetch.calls, [HOME, P2])
        self.assertTrue(scan.truncated)

    def test_transient_retry_but_no_retry_or_further_reads_after_access_limits(self):
        pages = {
            HOME: [
                ChironError("TIMEOUT", "timeout"),
                api(HOME, [(R1, A), (R2, B)], next=None, total=2),
            ],
            R1: ChironError("RATE_LIMITED", "slow down"),
            R2: detail(R2, B),
        }
        scan, report, fetch = self.run_board(pages, JSON_RULE)
        self.assertEqual(fetch.calls, [HOME, HOME, R1])
        self.assertEqual(len(report["recovery_attempts"]), 1)
        self.assertEqual(scan.failure_code, "RATE_LIMITED")
        self.assertEqual(scan.status, Health.PARTIAL)
        for failure in ("ROBOTS_UNVERIFIED", "ROBOTS_DISALLOWED", "LOGIN_REQUIRED", "BLOCKED"):
            scan, _, fetch = self.run_board({HOME: ChironError(failure, "denied")}, JSON_RULE)
            self.assertEqual(fetch.calls, [HOME])
            self.assertNotEqual(scan.status, Health.EMPTY_VERIFIED)

    def test_rss_and_atom_parse_feed_scope_and_preserve_unchecked_fields(self):
        rss = f"<rss><channel><title>대학 공지</title><item><link>{R1}</link><title>{A}</title></item></channel></rss>"
        atom = f'<feed xmlns="http://www.w3.org/2005/Atom"><title>공고</title><entry><title>{A}</title><link href="{R1}"/></entry></feed>'
        for doc in (rss, atom):
            scan, report, _ = self.run_board(
                {HOME: Page(HOME, doc, "application/xml")}, {"format": "rss"}, max_details=0
            )
            self.assertEqual(scan.records[0].url, R1)
            self.assertTrue(report["listing_complete"])
            self.assertEqual(scan.status, Health.PARTIAL)
        empty = "<rss><channel><title>공고</title></channel></rss>"
        scan, _, _ = self.run_board({HOME: Page(HOME, empty)}, {"format": "rss"})
        self.assertNotEqual(scan.status, Health.EMPTY_VERIFIED)
        scan, _, _ = self.run_board({HOME: Page(HOME, "<!DOCTYPE rss><rss/>")}, {"format": "rss"})
        self.assertEqual(scan.failure_code, "INVALID_RESPONSE")

    def test_unsupported_rules_and_invalid_payloads(self):
        cases = (
            {"format": "shell"},
            {"format": "html", "script": "anything"},
            {"format": "json", "items": "data[*]"},
            {"format": "html", "rule": RULE["rule"], "empty_marker": "empty"},
        )
        for config in cases:
            with self.assertRaises(ValueError):
                validate_config(config)
        source_page = Page(HOME, "{")
        scan, _, _ = self.run_board({HOME: source_page}, JSON_RULE)
        self.assertEqual(scan.failure_code, "INVALID_RESPONSE")

    def test_validation_evidence_lifecycle_repair_and_rollback(self):
        train = Page(HOME, table([(R1, A), (R2, B)], P2))
        hold = Page(P2, table([(R3, C), (R4, D)]))
        result = auto_develop(
            self.store, source(), MemoryFetch({HOME: train, P2: hold}), mode="fixture"
        )
        self.assertTrue(result["validated"])
        self.assertEqual(result["label_basis"], "semantic_title_column")
        first = result["attempts"][0]["version"]
        self.store.activate_rule(source().id, first)
        states = [r["state"] for r in self.store.rule_history(source().id)["events"]]
        self.assertEqual(states[:4], ["ACTIVE", "VALIDATED", "TESTING", "DRAFT"])
        train2 = api(HOME, [(R1, A), (R2, B)], next=P2, total=4)
        hold2 = api(P2, [(R3, C), (R4, D)], next=None, total=4)
        result = repair_rule(self.store, source(), train2, hold2, {R3: C, R4: D}, mode="fixture")
        self.assertTrue(result["validated"])
        self.assertEqual(self.store.rule(source().id)["version"], first)
        self.assertIn(
            "DEGRADED", [r["state"] for r in self.store.rule_history(source().id)["events"]]
        )
        self.store.activate_rule(source().id, result["attempts"][-1]["version"])
        self.store.rollback_rule(
            source().id, first, expected_active=result["attempts"][-1]["version"]
        )
        self.assertEqual(self.store.rule(source().id)["version"], first)

    def test_holdout_guard_for_scope_identity_unknown_labels_and_unseen_rows(self):
        training = Page(HOME, table([(R1, A), (R2, B)], P2))
        for hold in (
            replace(training, url=HOME),
            replace(training, url=HOME + "#tampered"),
            Page(f"https://{HOST}/anotherboard", table([(R3, C), (R4, D)])),
        ):
            with self.assertRaises(ChironError):
                develop_rule(self.store, source(), training, hold, {R3: C, R4: D}, mode="fixture")
        repeated = Page(P2, table([(R1, A), (R2, B)]) + "<footer>2페이지</footer>")
        result = develop_rule(
            self.store, source(), training, repeated, {R1: A, R2: B}, mode="fixture"
        )
        self.assertFalse(result["validated"])
        with self.assertRaisesRegex(ChironError, "independently"):
            independent_labels(
                Page(P2, "<nav><a href='/board/2'>공지</a></nav>"), board_hosts(source())
            )

    def test_public_menu_discovery_is_bounded_and_excludes_other_hosts(self):
        homepage = f"https://{HOST}/"
        hub = f"https://{HOST}/campus"
        pages = {
            homepage: Page(
                homepage,
                '<a href="/campus">대학생활</a><a href="https://outsider.example.org/board">학사 공지</a>',
            ),
            hub: Page(
                hub,
                '<a href="/board">공지사항</a><link rel="alternate" type="application/rss+xml" href="/feed"/>',
            ),
        }
        result = discover_boards(source(), homepage, MemoryFetch(pages))
        self.assertEqual(result["pages_attempted"], 2)
        self.assertEqual({r["url"] for r in result["candidates"]}, {HOME, f"https://{HOST}/feed"})
        self.assertTrue(
            discover_boards(source(), homepage, MemoryFetch(pages), max_pages=1)["limited"]
        )

    def test_attachment_from_linked_detail_is_parsed_and_optional_budget_reported(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>접수 마감일: 2026년 12월 11일 오후 5시</w:t></w:r></w:p></w:body></w:document>',
            )
        attached = f"https://{HOST}/forms/plan.docx"
        pages = {
            HOME: api(HOME, [(R1, A)], next=None, total=1),
            R1: detail(
                R1, A, '공고 세부내용을 확인하세요. <a href="/forms/plan.docx">모집요강.docx</a>'
            ),
            attached: Document(
                attached,
                archive.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
        }
        scan, report, _ = self.run_board(pages, JSON_RULE, max_attachments=0)
        self.assertEqual(scan.status, Health.PARTIAL)
        self.assertEqual(report["attachments_unattempted"], 1)
        scan, report, _ = self.run_board(pages, JSON_RULE, max_attachments=1)
        self.assertEqual(report["attachments_parsed"], 1)
        self.assertEqual(scan.records[0].evidence["deadline_at"].url, attached)

    def test_media_uses_existing_robots_gate_and_reports_source_delay(self):
        fetch = PublicHTTPS(board_hosts(source()))
        replies = [
            (200, {"content-type": "text/plain"}, b"User-agent: *\nCrawl-delay: 5"),
            (200, {"content-type": "application/json"}, b'{"items":[]}'),
        ]
        with patch.object(fetch, "_request", side_effect=replies):
            page = fetch.get(HOME)
            self.assertEqual(page.media_type, "application/json")
            self.assertEqual(fetch.host_delays(), {HOST: 5.0})
        with (
            patch.object(
                fetch,
                "_request",
                return_value=(200, {"content-type": "text/html"}, b"<html></html>"),
            ),
            self.assertRaises(ChironError),
        ):
            fetch.get_document(HOME)

    def test_published_sitemap_candidates_respect_depth_hosts_and_detail_identity(self):
        homepage = f"https://{HOST}/"
        mapurl = f"https://{HOST}/sitemap.xml"
        feed = f"https://{HOST}/news/notice"
        xml = (
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{feed}</loc></url>'
            f"<url><loc>{feed}/105</loc></url><url><loc>https://blocked.example.org/recruit</loc></url></urlset>"
        )
        result = discover_boards(
            source(),
            homepage,
            MemoryFetch(
                {
                    homepage: Page(homepage, f'<a href="{mapurl}">사이트맵</a>'),
                    mapurl: Page(mapurl, xml, "application/xml"),
                }
            ),
        )
        self.assertEqual([entry["url"] for entry in result["candidates"]], [feed])
        self.assertEqual(result["pages_attempted"], 2)

    def test_rule_fingerprint_binds_source_trust_and_fixture_vs_capture(self):
        train = Page(HOME, table([(R1, A), (R2, B)], P2))
        hold = Page(P2, table([(R3, C), (R4, D)]))
        versions = set()
        for publisher, mode in [
            (source(), "fixture"),
            (source(), "live_snapshot"),
            (replace(source(), official=False), "fixture"),
        ]:
            res = develop_rule(
                self.store, publisher, train, hold, {R3: C, R4: D}, mode=mode, frozen=True
            )
            versions.add(res["attempts"][0]["version"])
        self.assertEqual(len(versions), 3)

    def test_published_jsonld_itemlist_keeps_scope_and_only_reads_declared_data(self):
        def marked(link1, title1, link2, title2):
            doc = {
                "@context": "https://schema.org",
                "@graph": [
                    {
                        "@type": "CollectionPage",
                        "mainEntity": {
                            "@type": "ItemList",
                            "numberOfItems": 2,
                            "itemListElement": [
                                {
                                    "@type": "ListItem",
                                    "position": 1,
                                    "item": {"name": title1, "url": link1},
                                },
                                {
                                    "@type": "ListItem",
                                    "position": 2,
                                    "item": {"name": title2, "url": link2},
                                },
                            ],
                        },
                    }
                ],
            }
            return '<script type="application/ld+json">' + json.dumps(doc) + "</script>"

        train = Page(HOME, marked(R1, A, R2, B))
        hold = Page(P2, marked(R3, C, R4, D))
        result = develop_rule(
            self.store, source(), train, hold, {R3: C, R4: D}, mode="fixture", frozen=True
        )
        self.assertTrue(result["validated"])
        self.assertEqual(result["attempts"][0]["rule"], {"format": "jsonld"})
        scan, report, fetch = self.run_board({HOME: train}, {"format": "jsonld"}, max_details=0)
        self.assertTrue(report["listing_complete"])
        self.assertEqual(scan.items_seen, 2)
        self.assertEqual(fetch.calls, [HOME])
        wrong = Page(
            HOME,
            '<script type="text/javascript">'
            + json.dumps(
                {
                    "@context": "https://schema.org",
                    "@type": "ItemList",
                    "numberOfItems": 0,
                    "itemListElement": [],
                }
            )
            + "</script>",
        )
        scan, _, _ = self.run_board({HOME: wrong}, {"format": "jsonld"})
        self.assertNotEqual(scan.status, Health.EMPTY_VERIFIED)

    def test_public_fetch_excludes_credential_parameters_before_transport_and_reporting(self):
        for query in (
            "access_token=t",
            "api%5Fkey=t",
            "Authorization=t",
            "X-Amz-Signature=t",
            "sv=1&sig=t",
        ):
            fetch = PublicHTTPS(board_hosts(source()))
            with (
                patch.object(fetch, "_request") as actual,
                self.assertRaisesRegex(ChironError, "Credential"),
            ):
                fetch.get(HOME + "?" + query)
            actual.assert_not_called()
        unsafe = R1 + "?access_token=SHOULD_NOT_BE_REPORTED"
        api_data = api(HOME, [(unsafe, A), (R2 + "?key=1&enc=x", B)], next=None, total=2)
        scan, report, fetch = self.run_board({HOME: api_data}, JSON_RULE, max_details=0)
        self.assertEqual(fetch.calls, [HOME])
        self.assertEqual(scan.records[0].url, R2 + "?key=1&enc=x")
        self.assertEqual(report["invalid_rows"], 1)
        self.assertNotIn("SHOULD_NOT_BE_REPORTED", json.dumps(report))

    def test_malformed_pagination_keeps_observed_rows_and_marks_scope_partial(self):
        pages = {HOME: api(HOME, [(R1, A)], next="https://[invalid", total=2)}
        scan, report, fetch = self.run_board(pages, JSON_RULE, max_details=0)
        self.assertEqual([row.url for row in scan.records], [R1])
        self.assertFalse(report["listing_complete"])
        self.assertEqual(scan.failure_code, "PAGINATION_FAILED")
        self.assertEqual(fetch.calls, [HOME])

    def test_semantic_numeric_post_id_one_digit_and_short_titles_not_menu(self):
        base = f"https://{HOST}/news/read.do?boardNo=77&paperSerialNo="
        nav = f'<nav><a href="{base}90">대학교 소개</a><a href="{base}91">생활 안내</a></nav>'
        training = Page(HOME, nav + table([(base + "1", "봄"), (base + "2", "가을")], P2))
        hold = Page(P2, nav + table([(base + "3", "모집"), (base + "4", "공모")]))
        result = auto_develop(
            self.store, source(), MemoryFetch({HOME: training, P2: hold}), mode="fixture"
        )
        accepted = next(row for row in result["attempts"] if row["passed"])
        self.assertEqual(accepted["rule"]["rule"]["query_key"], "paperSerialNo")
        scan, report, _ = self.run_board(
            {HOME: training, P2: hold}, accepted["rule"], max_details=0
        )
        self.assertEqual([row.title for row in scan.records], ["봄", "가을", "모집", "공모"])
        self.assertEqual(report["pages_parsed"], 2)
        nonspecific = Page(
            HOME, table([(f"https://{HOST}/menu?paperSerialNo={i}", "학사") for i in (1, 2)])
        )
        from chiron.collectors.factory import propose

        self.assertEqual(propose(nonspecific, board_hosts(source())), [])
        for wrong in ("menuNo", "sortId", "pageNo", "hitCount", "offset", "rowSize"):
            with self.subTest(wrong=wrong):
                page = Page(
                    HOME, table([(f"https://{HOST}/read.do?{wrong}={i}", "안내") for i in (1, 2)])
                )
                self.assertEqual(propose(page, board_hosts(source())), [])

    def test_korean_pager_accessible_name_and_current_page_exclusion(self):
        origin = HOME + "?lang=ko&sort=recent"
        nxt = HOME + "?page=2"
        html = table([(R1, A), (R2, B)]) + (
            '<nav aria-label="쪽수"><a aria-current="page" href="?page=1" aria-label="1페이지">현재</a>'
            '<a href="?page=2" aria-label="2페이지로 이동">이동</a>'
            '<a href="?page=3">3 페이지</a><a href="?page=11">다음 페이지</a></nav>'
        )
        publisher = replace(source(), listing_url=origin)
        pages = MemoryFetch({origin: Page(origin, html), nxt: Page(nxt, table([(R3, C), (R4, D)]))})
        scan, report = run_collection(publisher, RULE, pages, max_details=0, mode="fixture")
        self.assertEqual(pages.calls, [origin, nxt])
        self.assertEqual(scan.pages_scanned, 2)
        self.assertIn("PAGINATION_CONTEXT_CHANGED", [msg["code"] for msg in report["failures"]])
        self.assertTrue(scan.truncated)

    def test_offset_step_preserves_board_filter_and_deduplicates_repeated_pins(self):
        initial = HOME + "?section=42&articleLimit=10&article.offset=0"
        nextpage = HOME + "?section=42&articleLimit=10&article.offset=10"
        post = f"https://{HOST}/read.do?articleNo=1"
        other = f"https://{HOST}/read.do?articleNo=2"
        train = Page(
            initial,
            table([(post + "&article.offset=0", "안내"), (other + "&article.offset=0", "모집")])
            + f'<a href="{nextpage}">2 페이지</a><a href="?section=43&articleLimit=10&article.offset=10">2페이지</a>',
        )
        repeat = Page(
            nextpage,
            table([(post + "&article.offset=10", "안내"), (other + "&article.offset=10", "모집")]),
        )
        publisher = replace(source(), listing_url=initial)
        config = {"host": HOST, "prefix": "/read.do", "query_key": "articleNo"}
        fetch = MemoryFetch({initial: train, nextpage: repeat})
        scan, report = run_collection(publisher, config, fetch, max_details=0, mode="fixture")
        self.assertEqual(fetch.calls, [initial, nextpage])
        self.assertEqual(len(scan.records), 2)
        self.assertEqual(report["duplicate_rows"], 2)
        labels = {post + "&article.offset=10": "안내", other + "&article.offset=10": "모집"}
        result = develop_rule(
            self.store, publisher, train, repeat, labels, mode="fixture", frozen=True
        )
        self.assertFalse(result["validated"])
        self.assertEqual(result["attempts"][0]["novel_holdout_rows"], 0)
        wrong = replace(repeat, url=nextpage.replace("section=42", "section=43"))
        with self.assertRaises(ChironError):
            develop_rule(self.store, publisher, train, wrong, labels, mode="fixture", frozen=True)
