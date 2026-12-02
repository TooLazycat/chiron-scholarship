import socket
from dataclasses import replace
from unittest.mock import patch

from chiron.collectors.factory import (
    Rule,
    board_hosts,
    collect,
    develop,
    discover,
    parse,
    post_identity,
    propose,
    repair,
    same_listing_context,
    validate,
)
from chiron.collectors.network import (
    Page,
    PublicHTTPS,
    Robots,
    resolve_public,
    validate_destination,
)
from chiron.core import ChironError, Health

from .support import HOME, HOST, F, WorkspaceTest, source


def page(filename, url=HOME):
    return Page(url, (F / filename).read_text(encoding="utf-8"))


class FakeFetcher:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        if isinstance(self.payload, Exception):
            raise self.payload
        if isinstance(self.payload, dict):
            return self.payload[url]
        return self.payload


class FactoryTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.source = source()
        self.hosts = board_hosts(self.source)
        self.training = page("board_first.html")
        self.holdout = page("board_holdout.html", HOME + "?page=2")
        self.labels = {
            f"{HOME}/103": "학부 인턴 안내",
            f"{HOME}/104": "학생 프로젝트 모집",
        }

    def test_discovers_same_authority_board_only(self):
        navigation = replace(self.training, url=f"https://{HOST}/")
        [suggested] = discover(navigation, self.hosts)
        self.assertEqual(suggested["url"], HOME)

    def test_new_badge_image_does_not_contaminate_title_or_erase_image_only_link(self):
        rule = Rule(HOST, "/list/", query_key="articleId")
        listing = Page(
            f"https://{HOST}/list/",
            '<a href="?articleId=1">장학 안내<em class="new"><img alt="새글"></em></a>'
            '<a href="?articleId=2"><em class="new"><img alt="새글"></em>채용 안내</a>'
            '<a href="?articleId=3"><em class="new"><img alt="새글"></em></a>'
            '<a href="?articleId=4">진짜 <img alt="새글"> 모집</a>'
            '<a href="?articleId=5">장학 <em class="new">새글</em> 안내</a>',
        )
        rows, _ = parse(listing, rule, self.hosts)
        self.assertEqual(
            list(rows.values()),
            ["장학 안내", "채용 안내", "새글", "진짜 새글 모집", "장학 새글 안내"],
        )

    def test_generic_action_uses_only_its_own_visible_or_accessible_context(self):
        home = f"https://{HOST}/"
        html = """
        <h2>공지사항<a href="/notices">more</a></h2>
        <a href="/grants" aria-label="장학 안내 더보기">더보기</a>
        <h2>공지사항</h2><a href="/sibling">more</a>
        <h2>공지사항<a href="/multiple">more</a><a href="/other">more</a></h2>
        <h2><span hidden>공지사항</span><a href="/empty">more</a></h2>
        <h2>공지사항<a href="/contradict" aria-label="사진">more</a></h2>
        <h2>공지사항<a href="/detail?articleId=48">more</a></h2>
        <h2>공지사항<a href="https://outside.example.org/news">more</a></h2>
        """
        found = discover(Page(home, html), self.hosts)
        self.assertEqual({row["url"] for row in found}, {home + "notices", home + "grants"})

    def test_document_uid_and_pageid_require_published_board_actions(self):
        home = f"https://{HOST}/list/"
        links = [
            ("?mod=document&uid=2", "장학 A"),
            ("?mod=document&uid=3", "장학 B"),
            ("?mod=editor&uid=8", "편집"),
            ("?uid=4", "회원"),
            ("?mod=document&uid=5&action=delete", "관리"),
            ("?mod=document&uid=6&execute_uid=6", "실행"),
            ("?mod=document&uid=7&uid=10", "중복"),
            ("?mod=list&pageid=2", "2"),
        ]
        body = "".join(f'<a href="{url}">{title}</a>' for url, title in links)
        page = Page(home, body)
        [rule] = propose(page, self.hosts)
        rows, next_page = parse(page, rule, self.hosts)
        self.assertEqual(set(rows.values()), {"장학 A", "장학 B"})
        self.assertEqual(next_page, home + "?mod=list&pageid=2")
        self.assertFalse(same_listing_context(home + "?pageid=20", home + "?pageid=21"))
        article = Rule(HOST, "/list/", query_key="articleId")
        first = post_identity(home + "?articleId=2&pageid=30", article)
        other = post_identity(home + "?articleId=2&pageid=31", article)
        self.assertNotEqual(first, other)

    def test_repair_validation_activation_reuse_and_rollback(self):
        first = develop(
            self.store, self.source, self.training, self.holdout, self.labels, mode="fixture"
        )
        old = first["attempts"][0]["version"]
        self.assertTrue(first["validated"])
        self.store.activate_rule(self.source.id, old)
        [old_rule] = propose(self.training, self.hosts)
        changed = page("board_changed.html")
        failed = collect(self.source, old_rule, FakeFetcher(changed), mode="fixture")
        self.store.apply([failed])
        self.assertEqual(failed.status, Health.PARSER_FAILED)
        expected = {
            f"https://{HOST}/news/view?articleId=107": "활동 서포터즈 모집",
            f"https://{HOST}/news/view?articleId=108": "설계 공모전 접수",
        }
        repaired = repair(
            self.store,
            self.source,
            changed,
            page("board_changed_holdout.html", HOME + "?page=2"),
            expected,
            mode="fixture",
        )
        self.assertEqual(repaired["diagnosis"], "PARSER_BROKEN")
        self.assertTrue(repaired["validated"])
        new = repaired["attempts"][0]["version"]
        self.assertEqual(self.store.rule(self.source.id)["version"], old)
        self.store.activate_rule(self.source.id, new)
        [new_rule] = propose(changed, self.hosts)
        next_run = collect(self.source, new_rule, FakeFetcher(changed), mode="fixture")
        self.assertEqual(len(next_run.records), 2)
        self.assertEqual(next_run.status, Health.PARTIAL)
        self.assertEqual(self.store.rule(self.source.id, new)["parent"], old)
        self.store.activate_rule(self.source.id, old)
        self.assertEqual(self.store.rule(self.source.id)["version"], old)

    def test_holdout_must_be_distinct_and_include_all_rows(self):
        [rule] = propose(self.training, self.hosts)
        with self.assertRaisesRegex(ChironError, "Independent"):
            validate(rule, self.training, self.training, self.hosts, self.labels)
        bad = self.labels | {f"{HOME}/200": "누락된 데이터"}
        self.assertFalse(validate(rule, self.training, self.holdout, self.hosts, bad)["passed"])

    def test_freeze_does_not_save_rule(self):
        result = develop(
            self.store,
            self.source,
            self.training,
            self.holdout,
            self.labels,
            mode="fixture",
            frozen=True,
        )
        self.assertTrue(result["validated"])
        result_id = result["attempts"][0]["version"]
        with self.assertRaisesRegex(ChironError, "not found"):
            self.store.rule(self.source.id, result_id)
        with self.assertRaisesRegex(ChironError, "freeze"):
            self.store.activate_rule(self.source.id, result_id, frozen=True)

    def test_zero_anchors_or_login_shell_are_never_empty_verified(self):
        [rule] = propose(self.training, self.hosts)
        blank = collect(self.source, rule, FakeFetcher(Page(HOME, "<main></main>")))
        login = collect(self.source, rule, FakeFetcher(Page(HOME, "<h1>Access denied</h1>")))
        self.assertEqual(blank.status, Health.PARSER_FAILED)
        self.assertEqual(login.status, Health.BLOCKED)

    def test_access_limits_stop_after_one_call(self):
        [rule] = propose(self.training, self.hosts)
        for code, state in (
            ("RATE_LIMITED", Health.RATE_LIMITED),
            ("ROBOTS_DISALLOWED", Health.BLOCKED),
        ):
            fetch = FakeFetcher(ChironError(code, "access restriction"))
            result = collect(self.source, rule, fetch, max_pages=5)
            self.assertEqual(result.status, state)
            self.assertEqual(fetch.calls, [HOME])

    def test_pagination_bound_and_no_hidden_script_links(self):
        [rule] = propose(self.training, self.hosts)
        p2 = HOME + "?page=2"
        training = replace(
            self.training,
            html=self.training.html + '<a rel="next" href="?page=2">다음</a>'
            '<script><a href="/board/333">Unknown command</a></script>',
        )
        fetch = FakeFetcher({HOME: training, p2: self.holdout})
        result = collect(self.source, rule, fetch, max_pages=2)
        self.assertEqual(result.pages_scanned, 2)
        self.assertEqual(len(result.records), 4)
        self.assertTrue(result.truncated)
        self.assertNotIn(f"{HOME}/333", parse(training, rule, self.hosts)[0])


class NetworkTests(WorkspaceTest):
    def test_https_host_policy_blocks_ambiguous_destinations(self):
        for unsafe in (
            "file:///private/data",
            "https://127.0.0.1/",
            "https://[::1]/",
            "https://10.2.3.4/",
            f"https://{HOST}.invalid/",
            f"https://{HOST}@else.example.net/",
            f"http://{HOST}/",
            f"https://{HOST}:8787/",
        ):
            with self.subTest(url=unsafe), self.assertRaises(ChironError):
                validate_destination(unsafe, frozenset({HOST}))

    def test_dns_denies_mixed_public_and_private_answers(self):
        values = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443)),
        ]
        with (
            patch.object(socket, "getaddrinfo", return_value=values),
            self.assertRaisesRegex(ChironError, "non-public"),
        ):
            resolve_public(HOST, 0.5)

    def test_robots_longest_rule_wildcard_and_delay(self):
        policy = Robots("User-agent: *\nDisallow: /secret*\nAllow: /secret/public$\nCrawl-delay: 5")
        self.assertEqual(policy.allow(f"https://{HOST}/secret/personal"), (False, 5.0))
        self.assertEqual(policy.allow(f"https://{HOST}/secret/public"), (True, 5.0))
        self.assertEqual(policy.allow(f"https://{HOST}/secret/public?other=1"), (False, 5.0))

    def test_robots_denial_prevents_listing_request(self):
        fetch = PublicHTTPS(frozenset({HOST}))
        headers = {"content-type": "text/plain"}
        with (
            patch.object(
                fetch, "_request", return_value=(200, headers, b"User-agent: *\nDisallow: /")
            ) as request,
            self.assertRaisesRegex(ChironError, "disallows"),
        ):
            fetch.get(HOME)
        request.assert_called_once_with(f"https://{HOST}/robots.txt", 0)

    def test_redirect_to_unapproved_host_stops_before_connect(self):
        fetch = PublicHTTPS(frozenset({HOST}))
        responses = [
            (404, {}, b""),
            (302, {"location": "https://else.example.net/"}, b""),
        ]
        with (
            patch.object(fetch, "_request", side_effect=responses) as request,
            self.assertRaisesRegex(ChironError, "approved hosts"),
        ):
            fetch.get(HOME)
        self.assertEqual(request.call_count, 2)
