"""Check a three-link projection of the official department navigation and its list redirect."""

import json
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from chiron.collectors.discovery import auto_develop, discover_boards
from chiron.collectors.factory import same_listing_context
from chiron.collectors.network import Page
from chiron.core import ChironError, Source
from chiron.service import Chiron

HOME = "https://www.kunsan.ac.kr/electrical/index.kunsan"
MENU = "https://www.kunsan.ac.kr/index.kunsan?menuCd=DOM_000007904"
UNDERGRAD, GRAD, GALLERY = (MENU + n for n in ("001000000", "008000000", "003000000"))
BOARD = "https://www.kunsan.ac.kr/electrical/board/"
SCOPE = "boardId=BBS_0000325&menuCd=DOM_000007904001000000"
LANDING = f"{BOARD}list.kunsan?{SCOPE}&contentsSid=2605&cpath=/electrical"
NUMBERED = f"{BOARD}list.kunsan?{SCOPE}&orderBy=REGISTER_DATE+DESC&paging=ok&startPage="
GRAD_2 = (
    f"{BOARD}list.kunsan?boardId=BBS_0000331&menuCd=DOM_000007904008000000&paging=ok&startPage=2"
)


def link(url, text):
    return f'<a href="{escape(url)}">{text}</a>'


class PublishedLinks:
    def __init__(self):
        nav = [
            (UNDERGRAD, "학부 공지사항 Notice"),
            (GRAD, "대학원 공지사항Graduate school notice"),
            (GALLERY, "포토갤러리Photo Gallery"),
        ]
        self.pages = {HOME: Page(HOME, "<nav>" + "".join(link(u, t) for u, t in nav) + "</nav>")}
        self.calls = []
        rows = []
        for sid in (1386448, 1385954):
            detail = f"{BOARD}view.kunsan?boardId=BBS_0000325&dataSid={sid}&menuCd=DOM_000007904001000000&orderBy=REGISTER_DATE+DESC&paging=ok&startPage=1"
            rows.append("<tr><td>" + link(detail, f"공고 {sid}") + "</td></tr>")
        listing = "<table><tr><th>제목</th></tr>" + "".join(rows) + "</table><nav>"
        listing += link(NUMBERED + "1", "1") + link(NUMBERED + "2", "2") + "</nav>"
        self.pages[UNDERGRAD] = Page(LANDING, listing)

    def get(self, url):
        self.calls.append(url)
        return self.pages[url]


if __name__ == "__main__":

    def source(url):
        return Source(
            "landing-study",
            "국립군산대 전기공학과",
            "external",
            url,
            "collection-engine",
            official=True,
        )

    pages = PublishedLinks()
    found = discover_boards(source(HOME), HOME, pages, max_pages=1, max_depth=0)
    selected = [item["url"] for item in found["candidates"]]
    with TemporaryDirectory() as tmp:
        store = Chiron(Path(tmp)).public
        target = next(url for url in selected if url == UNDERGRAD)
        try:
            result = auto_develop(store, source(target), pages, frozen=True, mode="fixture")
        except ChironError as exc:
            development = {"validated": False, "reason": getattr(exc.__cause__, "code", exc.code)}
        else:
            development = {"validated": result["validated"]}
    print(
        json.dumps(
            {
                "official_homepage": HOME,
                "selected_menus": selected,
                "gallery_selected": GALLERY in selected,
                "requests": pages.calls,
                "landing_to_own_page_2_same_context": same_listing_context(LANDING, NUMBERED + "2"),
                "landing_to_graduate_page_2_same_context": same_listing_context(LANDING, GRAD_2),
                "numbered_to_own_page_2_same_context": same_listing_context(
                    NUMBERED + "1", NUMBERED + "2"
                ),
                "numbered_to_graduate_page_2_same_context": same_listing_context(
                    NUMBERED + "1", GRAD_2
                ),
                "onboarding_from_discovered_menu": development,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
