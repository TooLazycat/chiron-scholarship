"""Check selector relocation after a class change and after the target disappears."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import installation  # noqa: E402

SELECTOR = "article a.notice-link"
EXPECTED = "/notice?id=7"
TRAIN = '<article><a class="notice-link" href="/notice?id=7">장학금 신청</a></article>'
OTHER = '<article><a class="entry" href="/notice?id=9">동아리 신청</a></article>'
CHANGED = OTHER + TRAIN.replace("notice-link", "entry")
CASES = {"renamed_among_distractor": CHANGED, "target_removed": OTHER}


def main():
    for name in ("scrapling", "Scrapy"):
        assert installation(name)["status"] == "LOCALLY_VERIFIED"
    from scrapling import Selector
    from scrapy.http import HtmlResponse

    url = "https://campus.example.org/board"
    with TemporaryDirectory() as folder:
        options = {
            "url": url,
            "adaptive": True,
            "huge_tree": False,
            "storage_args": {"url": url, "storage_file": str(Path(folder) / "selectors.sqlite3")},
        }
        saved = Selector(TRAIN, **options).css(SELECTOR, identifier="link", auto_save=True)
        assert [n.attrib.get("href") for n in saved] == [EXPECTED]
        rows = {}
        for case, html in CASES.items():
            current = Selector(html, **options)
            fixed = HtmlResponse(url, body=html.encode(), encoding="utf-8")
            urls = {
                "scrapy_static": fixed.css(SELECTOR + "::attr(href)").getall(),
                "scrapling_static": [n.attrib.get("href") for n in current.css(SELECTOR)],
                "scrapling_adaptive_default": [
                    n.attrib.get("href")
                    for n in current.css(SELECTOR, identifier="link", adaptive=True)
                ],
            }
            rows[case] = {
                "expected": [EXPECTED] if case == "renamed_among_distractor" else [],
                "returned": urls,
            }
    print(json.dumps({"synthetic_cases": rows}, indent=2))


if __name__ == "__main__":
    main()
