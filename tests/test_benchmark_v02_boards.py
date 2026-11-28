import unittest
from html.parser import HTMLParser

from benchmarks.evaluation import board_rules as benchmark


class Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []
        self.labels = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.hrefs.append(dict(attrs))

    def handle_data(self, text):
        if text.strip():
            self.labels.append(text)


class BoardEvaluationTests(unittest.TestCase):
    def test_projection_interleaves_actual_links_without_hidden_ground_truth(self):
        posts = [
            {"title": "A & FAQ", "url": "https://board.example/1?id=1&view=yes"},
            {"title": "B", "url": "https://board.example/2"},
            {"title": "C", "url": "https://board.example/3"},
        ]
        other = [
            {"title": " 2 ", "url": "https://board.example/?page=2"},
            {"title": "<menu>", "url": "https://board.example/menu"},
        ]
        snapshot = {"posts": posts, "other_links": other}
        expected = [other[0], posts[0], other[1], posts[1], posts[2]]
        parsed = Anchors()
        parsed.feed(benchmark.page_html(snapshot))
        self.assertEqual(parsed.hrefs, [{"href": row["url"]} for row in expected])
        self.assertEqual(parsed.labels, [row["title"] for row in expected])

    def test_query_pagination_only_affects_article_novelty(self):
        first = "https://board.example/list?articleNo=1&article.offset=0&bo_table=a"
        repeated = "https://board.example/list?bo_table=a&article.offset=10&articleNo=1"
        different = repeated.replace("bo_table=a", "bo_table=b")
        self.assertNotEqual(benchmark.url_key(first), benchmark.url_key(repeated))
        self.assertEqual(
            benchmark.url_key(first, item=True), benchmark.url_key(repeated, item=True)
        )
        self.assertNotEqual(
            benchmark.url_key(repeated, item=True), benchmark.url_key(different, item=True)
        )

    def test_score_counts_title_mismatch_and_keeps_empty_return_denominator(self):
        self.assertEqual(
            benchmark.measure({"a": "wrong", "b": "ok"}, {"a": "right", "b": "ok"})["hits"], 1
        )
        empty = benchmark.measure({}, {"a": "right"})
        self.assertIsNone(empty["precision"])
        self.assertEqual((empty["recall"], empty["expected"]), (0.0, 1))

    def test_all_captured_rows_and_repeat_memberships_are_accounted_for(self):
        panel = benchmark.load_corpus(benchmark.CORPUS, benchmark.INPUT_SHA)
        inventory = [benchmark.board_inventory(board) for board in panel["boards"]]
        self.assertEqual(sum(i["pages"]["holdout"]["displayed_posts"] for i in inventory), 62)
        self.assertEqual(sum(i["holdout_new_publication_ids"] for i in inventory), 59)
        self.assertTrue(all(i["holdout_link_in_training_projection"] for i in inventory))
        for i in inventory:
            self.assertEqual(
                i["pages"]["holdout"]["displayed_posts"],
                i["holdout_new_publication_ids"] + i["holdout_repeated_publication_ids"],
            )

    def test_unobserved_preregistered_school_is_outside_parser_denominator(self):
        panel = {
            "boards": [{"school": "Observed"}],
            "unobserved": [{"school": "Missing", "reason": "Second listing not visible"}],
        }
        coverage = benchmark.acquisition(panel)
        self.assertEqual(coverage["preregistered_universities"], 2)
        self.assertEqual(coverage["observed_board_pairs"], 1)
        self.assertEqual(coverage["unobserved"], panel["unobserved"])
        panel["unobserved"][0]["school"] = "Observed"
        with self.assertRaisesRegex(ValueError, "conflicting"):
            benchmark.acquisition(panel)
