import asyncio
import importlib.util
import sys
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit

from chiron.collectors.extraction import extract_detail
from chiron.collectors.network import Page
from chiron.collectors.runtime import run_collection
from chiron.core import Record, Source, canonical_url, digest

from .support import F, WorkspaceTest, notice, source

SCNU = (
    "scnu",
    "https://www.scnu.ac.kr/SCNU/na/ntt/selectNttInfo.do?nttSn=281325130",
    "SCNU 그린스마트팜 해커톤 경진대회 개최",
)
SNU = (
    "snu",
    "https://sees.snu.ac.kr/community/notice?bbsidx=18704&md=v&page=1",
    "2027학년도 1학기 국가장학금 1차 신청 안내",
)
KMU = (
    "kookmin",
    "https://biz.kookmin.ac.kr/community/kookmin/scholarship/12540?pn=0",
    "2026학년도 2학기 가온누리장학금 신청 안내",
)
ELIGIBILITY = "(대학부) 국립순천대학교 대학(원)생/ (중고등부) 전남광주 중고등학생"


def projection(target):
    key, url, title = target
    html = (F / "notice_details" / (key + ".html")).read_text(encoding="utf-8")
    src = Source(key, key, "university", url, "board-rule", key, True)
    return html, src, Record(key, url, title, ("university_notice",), url)


class PublishedNoticeDetails(unittest.TestCase):
    def test_scnu_capacity_and_application_end_survive_the_read_only_table(self):
        html, src, record = projection(SCNU)
        fields = extract_detail(record, html, source=src).record.evidence
        self.assertEqual(fields["deadline_at"].value, "2026-12-01T09:00:00+00:00")
        self.assertEqual(fields["deadline_at"].precision, "datetime")
        self.assertEqual(fields["deadline_mode"].value, "first_come")
        self.assertEqual(fields["eligibility"].value, ELIGIBILITY)
        self.assertNotIn("opportunity_status", fields)
        for key in ("eligibility", "deadline_at", "deadline_mode"):
            self.assertEqual(fields[key].content_sha256, digest(html))
            self.assertTrue(fields[key].locator)
            self.assertEqual(fields[key].url, record.url)
            self.assertEqual(fields[key].status, "VERIFIED")

    def test_snu_category_and_document_breadcrumb_confirm_the_same_id(self):
        html, src, record = projection(SNU)
        result = extract_detail(record, html, source=src, page_url=canonical_url(record.url))
        self.assertTrue(result.identity_confirmed)
        self.assertEqual(result.record.evidence["deadline_at"].value, "2028-09-17")
        other = record.url.replace("18704", "18714")
        self.assertFalse(extract_detail(record, html, source=src, page_url=other).parsed)

    def test_kookmin_body_metadata_and_static_title(self):
        html, src, record = projection(KMU)
        result = extract_detail(record, html, source=src)
        self.assertTrue(result.identity_confirmed)
        self.assertEqual(result.record.evidence["deadline_at"].value, "2026-11-10T08:00:00+00:00")
        wrong = html.replace(f"<p>{record.title}</p>", "<p>다른 장학금</p>", 1)
        self.assertFalse(extract_detail(record, wrong, source=src).parsed)
        unrelated_header = f'<section><div class="view-thead"><p>{record.title}</p></div></section>'
        self.assertFalse(extract_detail(record, unrelated_header + wrong, source=src).parsed)

    def test_changed_date_and_unicode_heading_require_no_school_mapping(self):
        item = notice(title="공학 Café & C++ 워크숍")
        printed = "공학&nbsp;Cafe&#x301; &amp; C++ 워크숍"
        html = (
            f"<form><table><caption>{printed}에 대한 상세정보</caption>"
            f"<tr><th>{printed}</th></tr><tr><td><p>- 참가대상: 학부생</p>"
            "<p>- 장 소: 강당</p><p>- 공모 및 접수기간: 2031.03.01 ~ 04.06. 15:45</p>"
            "<p>- 행사일시: 2031-04-22</p></td></tr></table></form>"
        )
        fields = extract_detail(item, html, source=source()).record.evidence
        self.assertEqual(fields["eligibility"].value, "학부생")
        self.assertEqual(fields["deadline_at"].value, "2031-04-06T06:45:00+00:00")
        self.assertNotIn("deadline_mode", fields)

    def test_unrelated_forms_hidden_data_and_secondary_dates_cannot_supply_claims(self):
        html, src, record = projection(SCNU)
        for bad in (
            html.replace("에 대한 상세정보</caption>", " 신청 양식</caption>"),
            html.replace('class="title">' + record.title, 'class="title">다른 모집'),
            html.replace('<div class="BD_table">', "<div hidden>"),
        ):
            self.assertNotIn("deadline_at", extract_detail(record, bad, source=src).record.evidence)
        inputs = (
            "<textarea>지원 마감: 2035-02-03</textarea><select><option>접수 마감: 2034-02-03</option></select>"
            "<button>접수 마감: 2033-02-03</button><input value='지원 마감: 2032-02-03'>"
        )
        html = html.replace("</td>", inputs + "</td>")
        self.assertEqual(
            extract_detail(record, html, source=src).record.evidence["deadline_at"].status,
            "VERIFIED",
        )

    def test_publisher_board_table_requires_one_matching_read_only_header(self):
        record, publisher = notice(title="지역 장학금"), source()
        row = '<tr><th class="board-title" scope="col" colspan="4">지역 장학금</th></tr>'
        page = (
            "<form><table><caption>게시판 상세</caption>"
            f"<thead>{row}</thead><tbody><tr><td colspan='4'>본문 공고 안내</td></tr>"
            "</tbody></table></form>"
        )
        result = extract_detail(record, page, source=publisher)
        self.assertTrue(result.identity_confirmed)
        self.assertTrue(result.parsed)
        self.assertEqual(result.document.content_sha256, digest(page))
        for bad in (
            page.replace("게시판 상세", "접수 등록"),
            page.replace("지역 장학금", "변경된 선발 공고"),
            "<title>지역 장학금</title>" + page.replace("지역 장학금", "변경된 선발 공고"),
            page.replace('scope="col"', 'scope="row"'),
            page.replace('class="board-title"', 'class="row-label"'),
            page.replace("thead", "tbody"),
            page.replace("지역 장학금", '<a href="/other">지역 장학금</a>'),
            page.replace(row, row + row),
            page.replace("</th>", "</th><th>열</th>"),
            page.replace("<thead>", "<thead hidden>"),
            page.replace("</tbody>", "<tr><td><textarea>입력</textarea></td></tr></tbody>"),
            page + page.replace("지역 장학금", "다른 모집"),
            page.replace("지역 장학금", "다른 모집").replace("본문 공고 안내", "지역 장학금"),
        ):
            with self.subTest(bad=bad):
                self.assertFalse(extract_detail(record, bad, source=publisher).identity_confirmed)
        other = replace(publisher, listing_url="https://other.example.org/list")
        self.assertFalse(extract_detail(record, page, source=other).identity_confirmed)
        self.assertFalse(
            extract_detail(record, page, source=publisher, page_url=record.url + "2").parsed
        )

    def test_close_titles_and_an_arbitrary_dash_suffix_do_not_establish_identity(self):
        item = notice(title="C++ 장학 신청")
        for title, heading in (
            ("C++ 장학 신청 - 공지", "[장학] C# 장학 신청"),
            ("C++ 장학 신청 - 취소 공지", "다른 공고"),
            ("C# 장학 신청", "C# 장학 신청"),
            ("다른 대학 공고", "[장학] C++ 장학 신청"),
        ):
            html = f"<title>{title}</title><article><h1>{heading}</h1><p>신청 마감: 2032-03-03</p></article>"
            self.assertFalse(extract_detail(item, html, source=source()).parsed, msg=heading)


class StoredNoticeDetails(WorkspaceTest):
    @unittest.skipUnless(importlib.util.find_spec("mcp"), "Optional MCP SDK is required")
    def test_public_stdio_returns_the_stored_field_quote_hash_and_observation_time(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        html, src, record = projection(SCNU)
        listing = "https://www.scnu.ac.kr/SCNU/na/ntt/selectNttList.do?bbsId=1040&mi=1131"
        publisher = replace(src, listing_url=listing)
        static_list = f'<table><tr><td><a href="{record.url}">{record.title}</a></td></tr></table>'
        pages = {
            canonical_url(listing): Page(listing, static_list),
            canonical_url(record.url): Page(record.url, html),
        }
        transport = Mock()
        transport.get.side_effect = lambda url: pages[canonical_url(url)]
        address = urlsplit(record.url)
        rule = {"host": address.hostname, "prefix": address.path, "query_key": "nttSn"}
        outcome, report = run_collection(
            publisher,
            {"format": "html", "rule": rule},
            transport,
            mode="fixture",
            max_pages=1,
            max_details=1,
        )
        self.assertEqual(report["detail_ok_urls"], [record.url])
        self.assertEqual(transport.get.call_count, 2)
        self.store.apply([outcome])
        hydrated = outcome.records[0]

        async def verify():
            args = [
                str(Path(__file__).resolve().parents[1] / "run_chiron.py"),
                "--data-dir",
                str(self.location),
                "mcp",
                "--collection",
            ]
            async with (
                asyncio.timeout(12),
                stdio_client(StdioServerParameters(command=sys.executable, args=args)) as (r, w),
                ClientSession(r, w) as session,
            ):
                await session.initialize()
                search = await session.call_tool("search_opportunities", {"keyword": "스마트팜"})
                key = search.structuredContent["items"][0]["id"]
                result = await session.call_tool(
                    "get_opportunity_evidence", {"opportunity_id": key}
                )
                detail = await session.call_tool("get_opportunity", {"opportunity_id": key})
                self.assertEqual(detail.structuredContent["title"], record.title)
                fields = result.structuredContent["evidence"]
                for name in ("deadline_at", "deadline_mode", "eligibility"):
                    self.assertEqual(fields[name]["content_sha256"], digest(html))
                    self.assertEqual(fields[name]["observed_at"], outcome.observed_at)
                    self.assertEqual(fields[name]["value"], hydrated.evidence[name].value)
                    self.assertTrue(fields[name]["quote"])
                self.assertEqual(datetime.fromisoformat(fields["deadline_at"]["value"]).hour, 9)

        asyncio.run(verify())
