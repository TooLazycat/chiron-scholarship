"""Published CMS pagination, using synthetic notices on an isolated example host."""

from dataclasses import asdict, replace
from html import escape

from chiron.collectors.discovery import auto_develop, independent_labels
from chiron.collectors.factory import Rule, parse, post_identity
from chiron.collectors.network import Page
from chiron.collectors.runtime import run_collection
from chiron.core import ChironError, Health

from .support import HOST, WorkspaceTest, source
from .test_runtime_collection import MemoryFetch, table


class CollectionPagination(WorkspaceTest):
    board = f"https://{HOST}/board.es?bid=0010&mid=catalog"
    hosts = frozenset({HOST})
    rule = Rule(HOST, "/board.es", query_key="list_no")

    def page(self, number, ids, next_number=None, extra=""):
        url = self.board if number == 1 else f"{self.board}&nPage={number}"
        rows = [(f"{self.board}&act=view&list_no={i}&nPage={number}", f"공고 {i}") for i in ids]
        html = table(rows)
        if next_number:
            href = escape(f"{self.board}&nPage={next_number}{extra}", quote=True)
            html += f'<div class="paging"><a href="{href}">{next_number}</a></div>'
        return Page(url, html)

    def test_explicit_subject_grids_reject_conflicted_rows(self):
        headers = '<ul class="board_header"><li><div class="inner"><span>Number</span><span class="subject">Title</span></div></li></ul>'

        def row(i):
            return f'<li><div class="inner"><span>{i}</span><div class="subject"><a href="?mod=document&amp;uid={i}">공고 {i}</a></div></div></li>'

        body = (
            f'<div class="board-list">{headers}<ul class="board_body">{row(1)}{row(2)}</ul></div>'
        )
        page = Page(self.board, body)
        self.assertEqual(len(independent_labels(page, self.hosts)), 2)
        for change in [
            body.replace("Title", "Views"),
            body.replace('class="subject"><a', 'class="user"><a', 1),
            body.replace("</a>", '</a><a href="/other">다른 공고</a>', 1),
            body.replace('class="board_body"', 'class="other"'),
            body.replace("<span>1</span>", ""),
        ]:
            with self.subTest(change=change), self.assertRaises(ChironError):
                independent_labels(Page(self.board, change), self.hosts)

    def test_published_page_can_drop_one_empty_post_selector_only(self):
        first = self.page(1, (101, 102), 2)
        for suffix, expected in (
            ("&list_no=", self.board + "&nPage=2"),
            ("&list_no=5", None),
            ("&list_no=&list_no=", None),
            ("&other_filter=", None),
            ("&bid=", None),
        ):
            with self.subTest(suffix=suffix):
                page = Page(first.url + suffix, first.html)
                _, next_url = parse(page, self.rule, self.hosts)
                self.assertEqual(next_url, expected)

    def test_follow_published_npage_and_corroborate_distinct_posts(self):
        p1 = self.page(1, (101, 102, 103), 2)
        p2 = self.page(2, (101, 104, 105), 3)
        fetch = MemoryFetch({p.url: p for p in [p1, p2]})
        board = replace(source(), listing_url=p1.url)
        result = auto_develop(self.store, board, fetch, mode="fixture")
        self.assertTrue(result["validated"])
        winner = next(item for item in result["attempts"] if item["passed"])
        self.assertEqual((winner["expected"], winner["novel_holdout_rows"]), (3, 2))
        self.assertEqual(fetch.calls, [p1.url, p2.url])
        scan, report = run_collection(
            board, winner["rule"], fetch, mode="fixture", max_pages=2, max_details=0
        )
        self.assertEqual([r["novel_records"] for r in report["listing_pages"]], [3, 2])
        self.assertEqual((len(scan.records), report["duplicate_rows"]), (5, 1))

    def test_cms_page_keys_do_not_authorize_cross_board_or_skipped_pages(self):
        for target, extra in [(3, ""), (2, "&topic=other"), (2, "&bid=0150")]:
            with self.subTest(target=target, extra=extra):
                p = self.page(1, (101, 102), target, extra)
                self.assertIsNone(parse(p, self.rule, self.hosts)[1])
        base = self.board + "&act=view&list_no=105"
        self.assertEqual(
            post_identity(base + "&nPage=1", self.rule), post_identity(base + "&nPage=2", self.rule)
        )
        self.assertNotEqual(
            post_identity(base, self.rule), post_identity(base.replace("0010", "1007"), self.rule)
        )
        self.assertNotEqual(
            post_identity(base, self.rule), post_identity(base + "&nPage=archived", self.rule)
        )

    def test_new_url_with_only_repeated_ids_records_unknown_coverage(self):
        p1 = self.page(1, (100, 105, 106), 2)
        p2 = self.page(2, (106, 100, 105), 3)
        fetch = MemoryFetch({p.url: p for p in [p1, p2]})
        scan, result = run_collection(
            replace(source(), listing_url=p1.url),
            {"format": "html", "rule": asdict(self.rule)},
            fetch,
            mode="fixture",
            max_pages=4,
            max_details=0,
        )
        self.assertEqual((scan.status, result["failure_code"]), (Health.PARTIAL, "PAGINATION_LOOP"))
        self.assertFalse(result["listing_complete"])
        self.assertEqual(result["duplicate_rows"], 3)
        self.assertEqual(fetch.calls, [p1.url, p2.url])

    def test_repair_requires_fresh_post_ids_and_a_separately_validated_replacement(self):
        board = replace(source(), listing_url=self.board)
        normal = [self.page(1, (11, 12), 2), self.page(2, (13, 14))]

        def capture(pages):
            return MemoryFetch({p.url: p for p in pages})

        first = auto_develop(self.store, board, capture(normal), mode="fixture")
        active = next(a for a in first["attempts"] if a["passed"])
        self.store.activate_rule(board.id, active["version"])
        repeated = [normal[0], self.page(2, (11, 12))]
        status = auto_develop(
            self.store, board, capture(repeated), repair=True, frozen=True, mode="fixture"
        )
        self.assertEqual(status["diagnosis"], "STRUCTURE_CHANGED")
        self.assertFalse(status["validated"])
        changed = [Page(p.url, p.html.replace("list_no=", "articleId=")) for p in normal]
        attempt = capture(changed)
        repaired = auto_develop(self.store, board, attempt, repair=True, mode="fixture")
        self.assertTrue(repaired["validated"])
        self.assertEqual(attempt.calls, [p.url for p in changed])
        self.assertLessEqual(len(repaired["attempts"]), 3)
        self.assertEqual(self.store.rule(board.id)["version"], active["version"])
        winner = next(a for a in repaired["attempts"] if a["passed"])
        self.store.activate_rule(board.id, winner["version"])
        reused = auto_develop(
            self.store, board, capture(changed), repair=True, frozen=True, mode="fixture"
        )
        self.assertEqual((reused["diagnosis"], reused["attempts"]), ("RULE_WORKING", []))

    def test_scoped_start_page_uses_the_published_number_and_keeps_document_ranges(self):
        rule = Rule(HOST, "/view", query_key="dataSid")
        row = f"https://{HOST}/view?dataSid=940"
        board = f"https://{HOST}/list?boardId=major&paging=ok"

        def candidate(start, target, label):
            markup = f'<a href="{row}">공지 제목</a><a href="{escape(target)}">{label}</a>'
            return parse(Page(start, markup), rule, self.hosts)[1]

        first, second = board + "&startPage=1", board + "&startPage=2"
        self.assertEqual(candidate(first, second, "2"), second)
        for start, target, label in (
            (first, second, "3"),
            (first, second, "다음"),
            (first, board + "&startPage=3", "3"),
            (first, second.replace("major", "other"), "2"),
            (first, second + "&keyword=changing", "2"),
            (first, second + "&startPage=3", "2"),
            (first, second.replace("paging=ok", "paging=off"), "2"),
            (
                first.replace("startPage", "startpage"),
                second.replace("startPage", "startpage"),
                "2",
            ),
            (board + "&startPage=0", first, "1"),
        ):
            with self.subTest(start=start, target=target, label=label):
                self.assertIsNone(candidate(start, target, label))

        for scope, equal in (
            ("&paging=ok&boardId=major", True),
            ("&paging=off&boardId=major", False),
            ("&paging=ok", False),
            ("&paging=ok&boardId=one&boardId=two", False),
        ):
            with self.subTest(scope=scope):
                identities = [
                    post_identity(f"{row}{scope}&startPage={page}", rule) for page in (1, 2)
                ]
                self.assertEqual(identities[0] == identities[1], equal)

    def test_independent_columns_for_a_published_list_and_pinned_post(self):
        # Native browser projection of the two public Joongbu pages. Notice IDs,
        # header/row ancestry, badge and numbered link structure were observed.
        # Labels below are synthetic. The saved pages are not live HTTP responses.
        ids = [
            (
                355956,
                359797,
                359796,
                359649,
                359648,
                359619,
                359589,
                359549,
                359548,
                359540,
                359531,
            ),
            (
                355956,
                359521,
                359408,
                359407,
                359326,
                359290,
                359289,
                359288,
                359286,
                359284,
                359283,
            ),
        ]
        pages = []
        for page, numbers in enumerate(ids, 1):
            address = self.board if page == 1 else self.board + "&nPage=2"
            header = "<li>번호</li><li>분류</li><li class='title'>제목</li><li>작성부서</li><li>등록일</li><li>첨부파일</li><li>조회수</li>"
            rows = []
            for i in numbers:
                href = escape(f"{self.board}&act=view&list_no={i}&tag=&nPage={page}")
                text = f"공고 {i}"
                icon = (
                    '<i class="xi-new"><span class="sr-only">새글</span></i>' if page == 1 else ""
                )
                anchor = f'<a href="{href}" title="{text}">{icon}{text}</a>'
                if i == 355956:
                    anchor = f"<strong>{anchor}</strong>"
                rows.append(
                    f'<ul><li>{i}</li><li>전체</li><li class="title">{anchor}</li><li></li><li></li><li></li><li></li></ul>'
                )
            html = f'<div class="tstyle_list"><div class="dhead"><ul>{header}</ul></div><div class="dbody">{"".join(rows)}</div></div>'
            if page == 1:
                html += f'<a href="{escape(self.board)}&amp;nPage=2" onclick="goPage(2); return false;">2</a>'
            pages.append(Page(address, html))
        board = replace(source(), listing_url=pages[0].url)
        fetch = MemoryFetch({p.url: p for p in pages})
        result = auto_develop(self.store, board, fetch, mode="fixture", frozen=True)
        winner = next(a for a in result["attempts"] if a["passed"])
        self.assertEqual(
            (winner["expected"], winner["precision_hits"], winner["novel_holdout_rows"]),
            (11, 11, 10),
        )
        scan, report = run_collection(
            board, winner["rule"], fetch, mode="fixture", max_pages=2, max_details=0
        )
        self.assertEqual((len(scan.records), report["duplicate_rows"]), (21, 1))
        self.assertEqual([r["novel_records"] for r in report["listing_pages"]], [11, 10])
        self.assertEqual(next(r.title for r in scan.records if "359796" in r.url), "공고 359796")
        # No fallback to unqualified page links when the column or its container conflicts.
        for markup in [
            pages[1].html.replace(">제목</li>", ">설명</li>"),
            pages[1].html.replace('<div class="dbody">', '</div><div><div class="dbody">'),
            pages[1].html.replace("</a>", '</a><a href="/extra">기타</a>', 1),
            pages[1].html.replace("<li>전체</li>", "", 1),
        ]:
            with self.subTest(markup=markup[:100]), self.assertRaises(ChironError):
                independent_labels(Page(pages[1].url, markup), self.hosts)
