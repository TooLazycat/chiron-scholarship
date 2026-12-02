"""Data-only board discovery, rule inference, validation, and bounded collection."""

import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from ..core import (
    ChironError,
    Evidence,
    EvidenceStatus,
    Health,
    Record,
    Scan,
    Source,
    canonical_url,
    digest,
    now,
)
from .network import Page, validate_destination

QUERY_IDS = {
    "bbsidx",
    "articleid",
    "artclno",
    "nttno",
    "nttid",
    "nttseq",
    "boardno",
    "seq",
    "article_no",
    "board_idx",
    "wr_id",
    "id",
}
# Match numeric post IDs only. Page, menu, category and sorting keys select a view.
POST_KEYS = {key.replace("_", "") for key in QUERY_IDS} | {
    "idx",
    "no",
    "num",
    "sn",
    "srl",
    "documentsrl",
}
POST_KEY = re.compile(
    r"(?:article|artcl|post|pst|notice|ntce|ntt|write|wr|board|bbsctt|bbs|content|contents|cntnts|item|news|data)(?:id|idx|no|num|sn|seq|number|srl)\Z"
)
NUMBER_KEY = re.compile(r"[a-z][a-z0-9]{0,25}(?:id|idx|no|num|sn|seq|srl)\Z")
NON_POST = (
    "page",
    "menu",
    "sort",
    "order",
    "viewcount",
    "readcount",
    "hit",
    "offset",
    "limit",
    "size",
    "lang",
    "category",
    "ctgry",
    "class",
    "search",
    "filter",
    "campus",
    "dept",
    "group",
    "attach",
    "file",
    "row",
    "year",
    "month",
    "start",
    "end",
    "site",
    "layout",
    "display",
)
PATH_ID = re.compile(r"/([0-9]{1,18}|[a-zA-Z0-9_]{1,16}-[0-9]{1,18})(?=/|\.|$)")
PAGING_PATHS = {
    "page",
    "pages",
    "menu",
    "menus",
    "category",
    "categories",
    "year",
    "archive",
    "offset",
    "list",
    "p",
}
DETAIL_ACTIONS = {"view", "read", "detail", "show", "display", "v", "r"}
DETAIL_PATH = re.compile(r"(?:read|view|detail|show)(?:\.[a-z0-9]+)?/?$", re.I)


def _id_key(key):
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", key):
        return 0
    folded = key.casefold().replace("_", "").replace("-", "")
    if folded.startswith(NON_POST):
        return 0
    if folded in POST_KEYS or POST_KEY.fullmatch(folded):
        return 2
    return 1 if NUMBER_KEY.fullmatch(folded) else 0


MENU_WORDS = (
    "공지",
    "장학",
    "취업",
    "채용",
    "공모",
    "학사",
    "현장실습",
    "비교과",
    "국제교류",
    "창업",
    "산학협력",
    "notice",
    "scholarship",
    "recruit",
)
MENU_CANDIDATE_LIMIT = 6
CATEGORIES = {
    "scholarship": ("장학", "scholarship"),
    "internship": ("인턴", "현장실습", "internship"),
    "competition": ("공모전", "경진대회", "해커톤"),
    "supporter": ("서포터즈", "홍보대사"),
    "job": ("채용", "recruitment"),
}
BLOCK_MARKERS = ("verify you are human", "access denied", "captcha", "로그인이 필요합니다")
FAILURE_STATUS = {
    "ROBOTS_DISALLOWED": Health.BLOCKED,
    "BLOCKED": Health.BLOCKED,
    "LOGIN_REQUIRED": Health.LOGIN_REQUIRED,
    "RATE_LIMITED": Health.RATE_LIMITED,
    "PARSER_BROKEN": Health.PARSER_FAILED,
    "UNSUPPORTED": Health.UNSUPPORTED,
}


@dataclass(slots=True)
class Anchor:
    url: str
    title: str
    rel: str
    label: str = ""
    current: bool = False
    navigation: bool = False
    heading: str = ""


HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
MORE_LABELS = {"more", "view more", "view all", "더보기", "더 보기", "전체보기", "전체 보기", "+"}


VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


class AnchorReader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors: list[Anchor] = []
        self.document_text: list[str] = []
        self.current: tuple[str, str, list[str]] | None = None
        self.skip: list[str] = []
        self.feed_links: list[Anchor] = []
        self.password_input = False
        self.nav_stack: list[str] = []
        self.heading_tag = ""
        self.heading_text: list[str] = []
        self.heading_first = 0
        self.heading_links = 0
        self.anchor_elements: list[tuple[str, bool]] = []
        self.badge_image_indices: set[int] = set()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        style = (attributes.get("style") or "").lower().replace(" ", "")
        concealed = (
            tag in {"script", "style", "template", "noscript"}
            or "hidden" in attributes
            or "inert" in attributes
            or attributes.get("aria-hidden") == "true"
            or "display:none" in style
            or "visibility:hidden" in style
        )
        if self.skip or concealed:
            if tag not in VOID:
                self.skip.append(tag)
            return
        if tag in HEADINGS:
            self.heading_tag = tag
            self.heading_text = []
            self.heading_first = len(self.anchors)
            self.heading_links = 0
        if tag == "a" and self.heading_tag:
            self.heading_links += 1
        classes = (attributes.get("class") or "").casefold().split()
        navigation = (
            tag in {"nav", "header", "footer", "aside"}
            or attributes.get("role") in {"navigation", "menubar", "menu"}
            or any(
                token in {"pagination", "paging", "pager", "gnb", "lnb", "breadcrumb"}
                for token in classes
            )
        )
        if tag not in VOID and (navigation or self.nav_stack):
            self.nav_stack.append(tag)
        if tag == "input" and (attributes.get("type") or "").lower() == "password":
            self.password_input = True
        if tag == "link":
            media = (attributes.get("type") or "").casefold()
            relations = (attributes.get("rel") or "").casefold().split()
            if "next" in relations and attributes.get("href"):
                self.anchors.append(Anchor(attributes["href"], "", "next", navigation=True))
            if (
                media in {"application/rss+xml", "application/atom+xml", "application/feed+json"}
                and "alternate" in relations
                and attributes.get("href")
            ):
                self.feed_links.append(
                    Anchor(attributes["href"], attributes.get("title") or "공지 feed", media)
                )
        elif tag == "a":
            self.current = (attributes.get("href") or "", attributes.get("rel") or "", [])
            self.anchor_elements = []
            self.badge_image_indices = set()
            self.current_label = attributes.get("aria-label") or attributes.get("title") or ""
            self.current_page = str(attributes.get("aria-current", "")).casefold() in {
                "true",
                "page",
            } or any(token in {"current", "selected", "active", "on"} for token in classes)
            self.current_nav = bool(self.nav_stack)
        elif tag == "img" and self.current:
            alternative = dict(attrs).get("alt")
            if alternative:
                if alternative.strip() == "새글" and any(flag for _, flag in self.anchor_elements):
                    self.badge_image_indices.add(len(self.current[2]))
                self.current[2].append(alternative)
        elif self.current and tag not in VOID:
            self.anchor_elements.append((tag, "new" in classes))

    def handle_data(self, data):
        if not self.skip:
            self.document_text.append(data)
            if self.current:
                self.current[2].append(data)
            elif self.heading_tag:
                self.heading_text.append(data)

    def handle_endtag(self, tag):
        if self.skip:
            if tag in self.skip:
                last = len(self.skip) - 1 - self.skip[::-1].index(tag)
                del self.skip[last:]
            return
        elif tag == "a" and self.current:
            href, rel, name = self.current
            if href:
                without_badges = [
                    part for i, part in enumerate(name) if i not in self.badge_image_indices
                ]
                if any(part.strip() for part in without_badges):
                    name = without_badges
                title = _title(" ".join(name))
                label = _title(self.current_label)
                # Some boards put an accessibility badge inside the link and the
                # unadorned heading in its title. Require both representations to agree.
                if label and title in {f"새글 {label}", f"{label} 새글"}:
                    title = label
                self.anchors.append(
                    Anchor(
                        href,
                        title or label,
                        rel,
                        label,
                        self.current_page,
                        self.current_nav,
                    )
                )
            self.current = None
            self.anchor_elements = []
            self.badge_image_indices = set()
        elif self.current and self.anchor_elements:
            matching = [i for i, (element, _) in enumerate(self.anchor_elements) if element == tag]
            if matching:
                del self.anchor_elements[matching[-1] :]
        if tag == self.heading_tag:
            if self.heading_links == 1 and len(self.anchors) == self.heading_first + 1:
                self.anchors[-1].heading = _title(" ".join(self.heading_text))
            self.heading_tag = ""
            self.heading_text = []
        if not self.skip and tag in self.nav_stack:
            last = len(self.nav_stack) - 1 - self.nav_stack[::-1].index(tag)
            del self.nav_stack[last:]


def _title(value: str) -> str:
    return " ".join(value.split())


def _read(page: Page) -> AnchorReader:
    if len(page.html.encode("utf-8")) > 1_000_000:
        raise ChironError("BODY_TOO_LARGE", "Page exceeds the parser limit")
    parser = AnchorReader()
    try:
        parser.feed(page.html)
        parser.close()
    except (ValueError, AssertionError) as exc:
        raise ChironError("INVALID_RESPONSE", "Invalid HTML document") from exc
    text = _title(" ".join(parser.document_text)).casefold()
    if len(text) < 2000 and any(marker in text for marker in BLOCK_MARKERS):
        raise ChironError("BLOCKED", "The page resembles an access restriction")
    if len(text) < 300 and any(
        marker in text
        for marker in ("enable javascript", "javascript is required", "자바스크립트를 활성화")
    ):
        raise ChironError("JS_REQUIRED", "The page requires rendering")
    return parser


def _links(page: Page, reader: AnchorReader, hosts: frozenset[str]):
    for anchor in reader.anchors:
        if anchor.url.startswith("#"):
            continue
        try:
            url = validate_destination(urljoin(page.url, anchor.url), hosts)
        except (ValueError, ChironError):
            continue
        if url != page.url:
            yield Anchor(
                url,
                anchor.title,
                anchor.rel,
                anchor.label,
                anchor.current,
                anchor.navigation,
                anchor.heading,
            )


def _ranked_menus(page: Page, links) -> list[dict]:
    result = {}
    for link in links:
        label = link.title
        if label.casefold() in MORE_LABELS:
            # Resolve a generic action only from its own accessible label or
            # its single-link heading. A preceding or neighbouring card is ambiguous.
            label = (
                link.label
                if link.label and link.label.casefold() not in MORE_LABELS
                else link.heading
            )
        title = label.casefold()
        if not title or len(title) > 60 or _signature(link.url):
            continue
        score = sum(word in title for word in MENU_WORDS)
        if score:
            key = canonical_url(link.url)
            if key not in result or result[key]["score"] < score:
                result[key] = {
                    "url": link.url,
                    "label": label,
                    "score": score,
                    "discovered_on": page.url,
                }
    return sorted(result.values(), key=lambda row: (-row["score"], row["url"]))


def discover(page: Page, hosts: frozenset[str]) -> list[dict]:
    """Return only same-policy public navigation links, ranked by their labels."""
    validate_destination(page.url, hosts)
    return _ranked_menus(page, _links(page, _read(page), hosts))[:MENU_CANDIDATE_LIMIT]


def _identifiers(url):
    split = urlsplit(url)
    try:
        query = parse_qs(split.query, max_num_fields=50)
    except ValueError:
        return
    detail = bool(DETAIL_PATH.search(split.path)) or any(
        key.casefold() in {"mode", "cmd", "action", "act", "md", "type", "viewtype"}
        and len(values) == 1
        and values[0].casefold() in DETAIL_ACTIONS
        for key, values in query.items()
    )
    # This CMS also uses uid outside document views. Accept its narrowly
    # identified read path, excluding any extra action or execution parameter.
    document_view = query.get("mod") == ["document"] and query.keys() <= {"mod", "uid", "pageid"}
    for key, values in query.items():
        tier = _id_key(key)
        if (
            tier
            and (tier == 2 or detail or (key == "uid" and document_view))
            and len(values) == 1
            and re.fullmatch(r"[0-9]{1,18}", values[0])
        ):
            yield (split.hostname, split.path, None, key), values[0]
    if re.search(r"(?:list|index)(?:\.[a-z0-9]+)?/?$", split.path, re.I):
        return
    matches = list(PATH_ID.finditer(split.path))
    if matches:
        match = matches[-1]
        prefix = split.path[: match.start(1)]
        if prefix.rstrip("/").rsplit("/", 1)[-1].casefold() not in PAGING_PATHS:
            yield (split.hostname, prefix, split.path[match.end(1) :], None), match[1]


def _signature(url: str) -> tuple[str, str, str | None, str | None] | None:
    return next((schema for schema, _ in _identifiers(url)), None)


def matches_rule(url, rule):
    return any(schema == rule.signature for schema, _ in _identifiers(url))


@dataclass(frozen=True, slots=True)
class Rule:
    host: str
    prefix: str
    suffix: str | None = None
    query_key: str | None = None

    def __post_init__(self):
        validate_destination(f"https://{self.host}/", frozenset({self.host}))
        if not self.prefix.startswith("/") or len(self.prefix) > 512:
            raise ValueError("Invalid path matcher")
        if self.suffix is not None and (not isinstance(self.suffix, str) or len(self.suffix) > 512):
            raise ValueError("Invalid permalink suffix")
        if self.query_key is not None and (not _id_key(self.query_key)):
            raise ValueError("Unsupported query identifier")
        if (self.suffix is None) == (self.query_key is None):
            raise ValueError("Exactly one path or query identifier matcher is required")

    @property
    def signature(self) -> tuple:
        return self.host, self.prefix, self.suffix, self.query_key


PAGE_KEYS = {
    "page",
    "npage",
    "pageindex",
    "pageno",
    "currentpage",
    "curpage",
    "pagenum",
    "paged",
    "pagecurrent",
    "cpage",
    "nowpage",
    "currentpageno",
}
OFFSET_KEYS = {
    "offset",
    "articleoffset",
    "startindex",
    "startrow",
    "firstindex",
    "start",
    "startrownum",
}
SIZE_KEYS = {
    "limit",
    "articlelimit",
    "pagesize",
    "rowcount",
    "rowsperpage",
    "recordcountperpage",
    "perpage",
    "pageunit",
    "listsize",
}
PRESENTATION_KEYS = {
    "lang",
    "language",
    "locale",
    "sort",
    "sortfield",
    "sortorder",
    "order",
    "orderby",
    "direction",
    "ordercolumn",
}
NEXT_LABELS = {
    "다음",
    "다음 페이지",
    "다음페이지",
    "다음 쪽",
    "next",
    "next page",
    "다음 페이지로 이동",
}
NAV_LABELS = NEXT_LABELS | {
    "처음",
    "마지막",
    "이전",
    "이전 페이지",
    "처음 페이지",
    "마지막 페이지",
    "메뉴",
    "홈",
    "홈으로",
    "목록",
    "목록으로",
    "로그인",
    "회원가입",
    "사이트맵",
    "next",
    "previous",
    "뒤로",
    "앞으로",
}
PAGE_LABEL = re.compile(
    r"(?:제\s*)?([0-9]{1,6})(?:\s*(?:페이지|쪽)(?:로)?(?:\s*이동)?)?|(?:page|페이지|쪽)\s*([0-9]{1,6})",
    re.I,
)


def _page_number(link):
    for value in (link.title, link.label):
        label = value.strip()
        # A visible numeral and an accessibility label can be adjacent in extracted text.
        repeated = re.fullmatch(r"([0-9]{1,6})\s+(.+)", label)
        if match := PAGE_LABEL.fullmatch(label):
            return int(match[1] or match[2])
        if repeated and (match := PAGE_LABEL.fullmatch(repeated[2])):
            number = int(match[1] or match[2])
            if int(repeated[1]) == number:
                return number
    return None


def _row_anchor(link):
    return (
        not link.navigation
        and bool(link.title)
        and len(link.title) <= 500
        and link.title.casefold() not in NAV_LABELS
        and _page_number(link) is None
        and any(ch.isalnum() for ch in link.title)
    )


def propose(page: Page, hosts: frozenset[str]) -> list[Rule]:
    validate_destination(page.url, hosts)
    groups = defaultdict(set)
    for link in _links(page, _read(page), hosts):
        if _row_anchor(link):
            for signature, post_id in _identifiers(link.url):
                groups[signature].add(post_id)
    grouped = sorted(groups.items(), key=lambda item: (-len(item[1]), repr(item[0])))
    return [Rule(*signature) for signature, ids in grouped if len(ids) >= 2][:3]


def _key(key):
    return key.lower().replace("_", "").replace("-", "").replace(".", "")


CURSOR_KEYS = {"cursor", "nextcursor", "after", "pagetoken", "nexttoken"}


DEFAULT_LIST_KEYS = {"mode", "md", "action", "cmd"}
BOARD_SCOPE_KEYS = {"menucode", "menuid", "menuno", "boardcode", "boardid", "bbscode", "bbsid"}


def _default_document(left_path: str, right_path: str) -> bool:
    directory, named = (
        (left_path, right_path) if left_path.endswith("/") else (right_path, left_path)
    )
    parent, _, name = named.rpartition("/")
    return (
        directory == parent + "/"
        and re.fullmatch(r"index(?:\.[a-zA-Z0-9]{1,12})?", name, re.I) is not None
    )


def _page_keys(query):
    # Some boards publish startPage as a page number only in their paged board view.
    # Elsewhere it can select a document range; keep it in the fixed URL context.
    board = query.get("boardId")
    if (
        "startPage" in query
        and query.get("paging") == ["ok"]
        and board
        and len(board) == 1
        and board[0]
        and all(key == "startPage" or _key(key) != "startpage" for key in query)
    ):
        return PAGE_KEYS | {"startpage"}
    return PAGE_KEYS


def same_listing_context(first: str, second: str) -> bool:
    def fixed(url):
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True, max_num_fields=50)
        dynamic_keys = _page_keys(query) | OFFSET_KEYS | SIZE_KEYS | CURSOR_KEYS | PRESENTATION_KEYS
        document_list = "list" in query.get("mod", [])
        return (
            (parts.scheme, parts.netloc),
            parts.path,
            sorted(
                (key, value)
                for key, values in query.items()
                for value in values
                if value
                and _key(key) not in dynamic_keys
                and not (document_list and (key == "pageid" or (key, value) == ("mod", "list")))
                and not (_key(key) in DEFAULT_LIST_KEYS and value.casefold() in {"list", "l"})
            ),
        )

    try:
        origin, path, filters = fixed(first)
        target_origin, target_path, target_filters = fixed(second)
        if origin != target_origin or filters != target_filters:
            return False
        if path == target_path:
            return True
        return _default_document(path, target_path) and any(
            _key(key) in BOARD_SCOPE_KEYS for key, _ in filters
        )
    except ValueError:
        return False


def dropped_presentation(first: str, second: str) -> bool:
    try:
        old = parse_qs(urlsplit(first).query, max_num_fields=50)
        updated = parse_qs(urlsplit(second).query, max_num_fields=50)
    except ValueError:
        return True
    return any(
        _key(key) in PRESENTATION_KEYS and updated.get(key) != value for key, value in old.items()
    )


def _number(values):
    if values and len(values) == 1 and re.fullmatch(r"[0-9]{1,7}", values[0]):
        return int(values[0])
    return None


def _adjacent(current, following, label, post_key):
    """Prove numeric adjacency without changing board, keyword, category or institution filters."""
    try:
        old = parse_qs(current.query, keep_blank_values=True, max_num_fields=50)
        new = parse_qs(following.query, keep_blank_values=True, max_num_fields=50)
    except ValueError:
        return False
    changes = [key for key in old.keys() | new.keys() if old.get(key) != new.get(key)]
    page_keys = _page_keys(new) | OFFSET_KEYS
    if post_key == "uid" and new.get("mod") == ["list"]:
        page_keys = page_keys | {"pageid"}
    steps = [key for key in changes if _key(key) in page_keys]
    if not steps:
        if any(_key(key) in page_keys for key in old.keys() | new.keys()):
            return False
        cursors = [key for key in changes if _key(key) in CURSOR_KEYS and new.get(key)]
        consistent = all(
            key in cursors or (key not in new and _key(key) in PRESENTATION_KEYS) for key in changes
        )
        return None if len(cursors) == 1 and consistent else False
    if len(steps) != 1:
        return False
    key = steps[0]
    for other in changes:
        if other == key:
            continue
        if other == post_key and old.get(other) == [""] and other not in new:
            # Some boards publish the first list with an empty detail selector.
            continue
        if other not in new and _key(other) in PRESENTATION_KEYS:
            continue
        if (
            other not in old
            and (_key(other) in DEFAULT_LIST_KEYS or (other == "mod" and post_key == "uid"))
            and new[other] in (["list"], ["l"])
        ):
            continue
        if _key(other) in SIZE_KEYS and (other not in old or other not in new):
            continue
        return False
    target = _number(new.get(key))
    previous = _number(old.get(key))
    if target is None or (key in old and previous is None):
        return False
    if _key(key) == "startpage":
        # The observed scheme is one-based and publishes a visible page number.
        position = previous if previous is not None else 1
        return position >= 1 and target == position + 1 and label == target
    if _key(key) in OFFSET_KEYS:
        sizes = {
            _number(value)
            for obj in (old, new)
            for name, value in obj.items()
            if _key(name) in SIZE_KEYS
        }
        if len(sizes) != 1:
            return False
        span = sizes.pop()
        if not span or span > 1000:
            return False
        position = previous or 0
        if target != position + span:
            return False
        return label is None or label == position // span + 2
    if previous is None:
        return target in {1, 2} and label in {None, 2}
    return target == previous + 1 and (label is None or label in {target, target + 1})


def board_parts(page: Page, rule: Rule, hosts: frozenset[str], reader: AnchorReader):
    rows, raw_count = {}, 0
    published, numbered = set(), set()
    origin = urlsplit(page.url)
    for link in _links(page, reader, hosts):
        if _row_anchor(link) and matches_rule(link.url, rule):
            raw_count += 1
            rows.setdefault(link.url, link.title)
        other = urlsplit(link.url)
        if link.current:
            continue
        number = _page_number(link)
        explicit = (
            "next" in link.rel.casefold().split()
            or link.title.casefold() in NEXT_LABELS
            or link.label.casefold() in NEXT_LABELS
        )
        if not explicit and number is None:
            continue
        if not same_listing_context(page.url, link.url):
            continue
        adjacent = _adjacent(origin, other, number, rule.query_key)
        if number is not None and adjacent is True:
            numbered.add(link.url)
        elif explicit and (
            adjacent is True or (adjacent is None and "next" in link.rel.casefold().split())
        ):
            published.add(link.url)
    options = numbered or published
    if len(options) > 1:
        return rows, None, raw_count, "PAGINATION_FAILED"
    return rows, next(iter(options), None), raw_count, None


def post_identity(url, rule, source=None):
    if rule is None or not matches_rule(url, rule):
        return canonical_url(url)
    parsed = urlsplit(url)
    try:
        pairs = parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=50)
    except ValueError:
        return canonical_url(url)
    navigation = set(source.navigation_query_keys if source else ())
    paging = defaultdict(list)
    for key, value in pairs:
        paging[key].append(value)
    page_keys = _page_keys(paging) | OFFSET_KEYS | SIZE_KEYS
    if rule.query_key == "uid" and ("mod", "document") in pairs:
        page_keys = page_keys | {"pageid"}
    navigation.update(
        key
        for key, values in paging.items()
        if _key(key) in page_keys and _number(values) is not None
    )
    query = [(key, value) for key, value in pairs if key == rule.query_key or key not in navigation]
    return canonical_url(urlunsplit(parsed._replace(query=urlencode(query), fragment="")))


def parse(page: Page, rule: Rule, hosts: frozenset[str]) -> tuple[dict[str, str], str | None]:
    validate_destination(page.url, hosts)
    rows, next_page, _, issue = board_parts(page, rule, hosts, _read(page))
    if issue:
        raise ChironError(issue, "The listing has conflicting published next pages")
    if not rows:
        raise ChironError("PARSER_BROKEN", "No rows matched the validated board pattern")
    return rows, next_page


class Fetcher(Protocol):
    def get(self, url: str) -> Page: ...


def validate(
    rule: Rule, training: Page, holdout: Page, hosts: frozenset[str], expected: dict[str, str]
) -> dict:
    train_hash = digest(training.html)
    evaluation_hash = digest(holdout.html)
    evaluation = {
        validate_destination(url, hosts): _title(title) for url, title in expected.items()
    }
    if (
        canonical_url(training.url).partition("#")[0]
        == canonical_url(holdout.url).partition("#")[0]
        or train_hash == evaluation_hash
        or len(evaluation) < 2
    ):
        raise ChironError(
            "HOLDOUT_REQUIRED", "Independent page and at least two labeled rows required"
        )
    try:
        train_rows, published_next = parse(training, rule, hosts)
        if not same_listing_context(training.url, holdout.url) or (
            urlsplit(training.url).path != urlsplit(holdout.url).path
            and (not published_next or canonical_url(published_next) != canonical_url(holdout.url))
        ):
            raise ChironError("HOLDOUT_REQUIRED", "Holdout lacks a same-board listing reference")
        found, _ = parse(holdout, rule, hosts)
    except ChironError as exc:
        return {
            "passed": False,
            "code": exc.code,
            "expected": len(evaluation),
            "precision_hits": 0,
            "returned": 0,
            "training_sha256": train_hash,
            "holdout_sha256": evaluation_hash,
        }
    correctly_labeled = sum(found.get(url) == title for url, title in evaluation.items())
    fresh = {post_identity(url, rule) for url in evaluation} - {
        post_identity(url, rule) for url in train_rows
    }
    return {
        "passed": found == evaluation and bool(fresh),
        "novel_holdout_rows": len(fresh),
        "expected": len(evaluation),
        "returned": len(found),
        "precision_hits": correctly_labeled,
        "training_sha256": train_hash,
        "holdout_sha256": evaluation_hash,
        "holdout_url": holdout.url,
    }


def develop(
    store,
    source: Source,
    training: Page,
    holdout: Page,
    expected: dict[str, str],
    *,
    mode: str,
    frozen: bool = False,
    previous: str | None = None,
) -> dict:
    hosts = board_hosts(source)
    rules = propose(training, hosts)
    attempts = []
    for rule in rules:
        report = validate(rule, training, holdout, hosts, expected) | {
            "mode": mode,
            "training_url": training.url,
            "checked_at": now(),
        }
        config = asdict(rule)
        version = digest(
            str((source.id, config, report.get("training_sha256"), report.get("holdout_sha256")))
        )[:20]
        if not frozen:
            store.save_rule(source, version, config, report, previous)
        attempts.append({"version": version, "rule": config, **report})
        if report["passed"]:
            break
    return {
        "source_id": source.id,
        "attempts": attempts,
        "validated": any(item["passed"] for item in attempts),
        "frozen": frozen,
    }


def repair(
    store,
    source: Source,
    training: Page,
    holdout: Page,
    expected: dict[str, str],
    *,
    mode: str,
    frozen: bool = False,
) -> dict:
    active = store.rule(source.id)
    active_rule = Rule(**active["config"])
    try:
        parse(training, active_rule, board_hosts(source))
    except ChironError as exc:
        diagnosis = exc.code
    else:
        diagnosis = "RULE_WORKING"
    if diagnosis != "PARSER_BROKEN":
        return {"source_id": source.id, "diagnosis": diagnosis, "validated": False, "attempts": []}
    failed = Scan(
        source,
        Health.PARSER_FAILED,
        now(),
        window="repair training page",
        page_limit=1,
        pages_scanned=0,
        truncated=True,
        failure_code=diagnosis,
        mode=mode,
    )
    if not frozen:
        store.apply([failed])
    result = develop(
        store,
        source,
        training,
        holdout,
        expected,
        mode=mode,
        frozen=frozen,
        previous=active["version"],
    )
    return {"diagnosis": diagnosis, "previous": active["version"], **result}


def board_hosts(source: Source) -> frozenset[str]:
    return frozenset({urlsplit(source.listing_url).hostname, *source.approved_hosts})


def _record(source: Source, rule: Rule | None, url: str, title: str) -> Record:
    parsed = urlsplit(url)
    if rule is not None and rule.query_key and parsed.path == urlsplit(source.listing_url).path:
        query = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key not in source.navigation_query_keys
        ]
        permalink = urlunsplit(parsed._replace(query=urlencode(query)))
    else:
        permalink = url
    categories = ("university_notice",) if source.institution_id else ("other",)
    categories += tuple(
        category
        for category, labels in CATEGORIES.items()
        if any(label in title.casefold() for label in labels)
    )
    return Record(
        digest(permalink)[:24],
        url,
        title,
        categories,
        permalink if source.owns(permalink) else None,
        {"title": Evidence(title, url, "listing anchor", "board-rule", EvidenceStatus.PARTIAL)},
    )


def collect(
    source: Source, rule: Rule, fetcher: Fetcher, *, max_pages: int = 1, mode: str = "live"
) -> Scan:
    if not source.enabled:
        raise ChironError("SOURCE_DISABLED", "Source is disabled")
    if not 1 <= max_pages <= 5:
        raise ValueError("Page limit must be 1–5")
    started = now()
    by_url = {}
    url = source.listing_url
    visited = set()
    failure = None
    parsed = 0
    try:
        while len(visited) < max_pages and url:
            if url in visited:
                raise ChironError("PAGINATION_LOOP", "Revisited a queued page")
            visited.add(url)
            page = fetcher.get(url)
            rows, url = parse(page, rule, board_hosts(source))
            by_url.update(rows)
            parsed += 1
    except ChironError as exc:
        failure = exc.code
    truncated = True  # Inferred rules have no independent board-wide completeness proof.
    records = tuple(
        _record(source, rule, link, title)
        for link, title in by_url.items()
        if 0 < len(title) <= 500
    )
    status = Health.PARTIAL if records else FAILURE_STATUS.get(failure, Health.UNVERIFIED)
    return Scan(
        source,
        status,
        now(),
        records,
        started,
        "board pages reached by validated rule",
        max_pages,
        parsed,
        len(by_url) if parsed else None,
        truncated,
        failure,
        listing_parsed=bool(parsed),
        warnings=("No independent completeness proof.",),
        mode=mode,
    )
