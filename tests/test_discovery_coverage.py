from unittest import TestCase
from unittest.mock import Mock

from chiron.collectors.discovery import discover_boards
from chiron.collectors.factory import board_hosts, discover
from chiron.collectors.network import Page

from .support import HOST, source


HOME = f"https://{HOST}/"


def menu(letters):
    return "".join(f'<a href="/menu-{letter}">공지사항 {letter}</a>' for letter in letters)


class DiscoveryCoverageTests(TestCase):
    def report(self, body, media_type="text/html"):
        page = Page(HOME, body, media_type)
        fetch = Mock(spec=["get"])
        fetch.get.return_value = page
        report = discover_boards(source(), HOME, fetch)
        fetch.get.assert_called_once_with(HOME)
        return page, report

    def test_ranked_menu_truncation_is_reported(self):
        page, report = self.report(menu("gfedcba"))
        expected = [f"{HOME}menu-{letter}" for letter in "abcdef"]
        self.assertEqual([item["url"] for item in report["candidates"]], expected)
        self.assertEqual([item["url"] for item in discover(page, board_hosts(source()))], expected)
        self.assertTrue(report["limited"])
        self.assertEqual(report["status"], "PARTIAL")

    def test_campaign_aliases_do_not_displace_other_menus(self):
        duplicate = '<a href="/menu-a?utm_source=footer">공지사항</a>'
        _, report = self.report(menu("abcdef") + duplicate)
        self.assertEqual(len(report["candidates"]), 6)
        self.assertFalse(report["limited"])
        self.assertEqual(report["status"], "SCANNED")

    def test_omitted_menu_still_discovered_as_an_alternate_feed(self):
        feed = '<link rel="alternate" type="application/rss+xml" href="/menu-g"/>'
        _, report = self.report(menu("abcdefg") + feed)
        self.assertEqual(len(report["candidates"]), 7)
        self.assertFalse(report["limited"])
        self.assertEqual(report["candidates"][0]["format"], "rss")

    def test_omitted_menu_recovered_from_another_page(self):
        hub = HOME + "campus"
        pages = {
            HOME: Page(HOME, menu("abcdefg") + '<a href="/campus">대학생활</a>'),
            hub: Page(hub, menu("g")),
        }
        fetch = Mock(spec=["get"])
        fetch.get.side_effect = pages.__getitem__
        report = discover_boards(source(), HOME, fetch)
        self.assertEqual(report["pages"], [HOME, hub])
        self.assertEqual(len(report["candidates"]), 7)
        self.assertFalse(report["limited"])

    def test_sitemap_limit_counts_distinct_board_urls(self):
        def sitemap(urls):
            entries = "".join(f"<url><loc>{url}</loc></url>" for url in urls)
            return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</urlset>'

        urls = [f"{HOME}notice/area-{chr(i // 26 + 97)}{chr(i % 26 + 97)}" for i in range(41)]
        _, full = self.report(sitemap([urls[0] + "?utm_medium=a"] + urls[:40]), "application/xml")
        self.assertEqual(len(full["candidates"]), 40)
        self.assertFalse(full["limited"])
        _, partial = self.report(sitemap(urls), "application/xml")
        self.assertEqual(len(partial["candidates"]), 40)
        self.assertTrue(partial["limited"])
