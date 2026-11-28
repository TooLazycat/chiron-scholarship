"""Bounded discovery from an operator-registered university homepage."""

import re
from collections import deque
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from ..core import ChironError, Source, canonical_url
from .factory import (
    Anchor,
    Fetcher,
    _links,
    _read,
    _signature,
    board_hosts,
    discover,
    same_listing_context,
)
from .network import validate_destination

HUBS = (
    "대학생활",
    "대학소식",
    "대학광장",
    "정보광장",
    "학교소식",
    "알림마당",
    "소식",
    "사이트맵",
    "sitemap",
    "campus life",
    "news",
)


def _navigation(page, hosts):
    from .formats import _xml

    text = page.html.lstrip()
    if page.media_type in {"text/xml", "application/xml"} or re.match(
        r"^(?:<\?xml[^>]*>\s*)?<(?:urlset|sitemapindex)\b", text, re.I
    ):
        root = _xml(page)
        namespace = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        if root.tag not in {namespace + "urlset", namespace + "sitemapindex"}:
            raise ChironError("UNSUPPORTED", "Expected a published sitemap")
        is_index = root.tag == namespace + "sitemapindex"
        candidates, hubs = [], []
        entries = root.findall(namespace + ("sitemap" if is_index else "url"))
        for item in entries[:500]:
            loc = item.findtext(namespace + "loc")
            if not loc:
                continue
            try:
                url = validate_destination(loc.strip(), hosts)
            except ChironError:
                continue
            path = urlsplit(url).path
            if is_index:
                hubs.append(Anchor(url, "sitemap", ""))
            elif not _signature(url) and re.search(
                r"(?:notice|scholarship|recruit|internship|artcllist|취업|장학|공지)", path, re.I
            ):
                candidates.append(
                    {"url": url, "label": path, "score": 1, "discovered_on": page.url}
                )
        return candidates[:40], hubs, len(entries) > 500 or len(candidates) > 40
    reader = _read(page)
    links = list(_links(page, reader, hosts))
    ranked = discover(page, hosts)
    for alt in reader.feed_links:
        try:
            target = validate_destination(urljoin(page.url, alt.url), hosts)
        except (ValueError, ChironError):
            continue
        ranked.append(
            {
                "url": target,
                "label": alt.title,
                "score": 2,
                "discovered_on": page.url,
                "format": "json" if "json" in alt.rel else "rss",
            }
        )
    return ranked, links, False


def discover_boards(
    source: Source, homepage: str, fetcher: Fetcher, *, max_pages: int = 3, max_depth: int = 2
) -> dict:
    if not source.enabled:
        raise ChironError("SOURCE_DISABLED", "Source is disabled")
    if (
        type(max_pages) is not int
        or not 1 <= max_pages <= 5
        or type(max_depth) is not int
        or not 0 <= max_depth <= 3
    ):
        raise ValueError("Discovery needs a 1–5 page budget and depth 0–3")
    hosts = board_hosts(source)
    start = validate_destination(homepage, hosts)
    seen = {canonical_url(start).partition("#")[0]}
    queue = deque([(start, 0)])
    found, errors, pages = {}, [], []
    limited = False
    while queue and len(pages) < max_pages:
        url, depth = queue.popleft()
        pages.append(url)
        try:
            page = fetcher.get(url)
            validate_destination(page.url, hosts)
            # Registered sites sometimes redirect a removed URL to their sign-in portal.
            # Such a response cannot establish board identity.
            ranked, links, page_limited = _navigation(page, hosts)
            limited = limited or page_limited
            sitemaps = getattr(fetcher, "sitemaps_for", None)
            if depth == 0 and sitemaps:
                links.extend(Anchor(item, "sitemap", "") for item in sitemaps(page.url))
            for candidate in ranked:
                candidate["status"] = "BOARD_CANDIDATE"
                found.setdefault(canonical_url(candidate["url"]), candidate)
            for link in links:
                label = link.title.casefold()
                if not (0 < len(label) <= 36 and any(word in label for word in HUBS)):
                    continue
                identity = canonical_url(link.url).partition("#")[0]
                if identity in seen or identity in found:
                    continue
                if depth >= max_depth or len(seen) >= max_pages * 8:
                    limited = True
                    continue
                seen.add(identity)
                queue.append((link.url, depth + 1))
        except ChironError as exc:
            errors.append({"url": url, "code": exc.code})
            if exc.code in {
                "ROBOTS_DISALLOWED",
                "ROBOTS_UNVERIFIED",
                "LOGIN_REQUIRED",
                "BLOCKED",
                "CAPTCHA",
                "RATE_LIMITED",
                "BUDGET",
                "BUDGET_EXHAUSTED",
            }:
                limited = True
                break
    return {
        "source_id": source.id,
        "homepage": start,
        "candidates": sorted(found.values(), key=lambda row: (-row["score"], row["url"])),
        "pages_attempted": len(pages),
        "pages": pages,
        "failures": errors,
        "limited": limited or bool(queue),
        "max_pages": max_pages,
        "max_depth": max_depth,
        "status": (
            "UNVERIFIED" if not found else "PARTIAL" if errors or queue or limited else "SCANNED"
        ),
    }


class _TitleTables(HTMLParser):
    """Read table semantics without generating or consulting a permalink matcher."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = self.row = self.cell = self.anchor = None
        self.level = 0
        self.invalid = False
        self.skip = []

    def handle_starttag(self, tag, attrs):
        from .factory import VOID

        attributes = dict(attrs)
        style = (attributes.get("style") or "").lower().replace(" ", "")
        if (
            self.skip
            or tag in {"script", "style", "template", "noscript"}
            or "hidden" in attributes
            or "inert" in attributes
            or attributes.get("aria-hidden") == "true"
            or "display:none" in style
        ):
            if tag not in VOID:
                self.skip.append(tag)
            return
        if tag == "table":
            self.level += 1
            if self.level == 1:
                self.table = []
                self.invalid = False
            else:
                self.invalid = True
        elif self.level == 1:
            if tag == "tr":
                self.row = []
                self.table.append(self.row)
                self.cell = self.anchor = None
            elif tag in {"td", "th"} and self.row is not None:
                self.cell = {"tag": tag, "text": [], "links": []}
                self.row.append(self.cell)
                self.anchor = None
            elif tag == "a" and self.cell is not None and attributes.get("href"):
                self.anchor = (attributes["href"], [])
                self.cell["links"].append(self.anchor)

    def handle_endtag(self, tag):
        if self.skip:
            if tag in self.skip:
                last = len(self.skip) - 1 - self.skip[::-1].index(tag)
                del self.skip[last:]
            return
        if tag == "table" and self.level:
            if self.level == 1:
                if not self.invalid:
                    self.tables.append(self.table)
                self.table = self.row = self.cell = self.anchor = None
            self.level -= 1
        elif self.level == 1:
            if tag == "tr":
                self.row = self.cell = self.anchor = None
            elif tag in {"td", "th"}:
                self.cell = self.anchor = None
            elif tag == "a":
                self.anchor = None

    def handle_data(self, data):
        if not self.skip and self.level == 1 and self.cell is not None:
            self.cell["text"].append(data)
            if self.anchor is not None:
                self.anchor[1].append(data)


def independent_labels(page, hosts) -> dict[str, str]:
    validate_destination(page.url, hosts)
    if len(page.html.encode()) > 1_000_000:
        raise ChironError("BODY_TOO_LARGE", "Holdout exceeds parser allowance")
    parser = _TitleTables()
    parser.feed(page.html)
    parser.close()
    candidates = []
    for table in parser.tables:
        column = None
        rows = {}
        for row in table:
            columns = [
                i
                for i, cell in enumerate(row)
                if cell["tag"] == "th"
                and "".join(cell["text"]).strip().casefold()
                in {"제목", "공고명", "게시물 제목", "title", "subject"}
            ]
            if len(columns) == 1:
                column = columns[0]
                continue
            if column is None or not row:
                continue
            if len(row) <= column or len(row[column]["links"]) != 1:
                rows.clear()
                break
            relative, chunks = row[column]["links"][0]
            label = " ".join(" ".join(chunks).split())
            try:
                link = validate_destination(urljoin(page.url, relative), hosts)
            except (ValueError, ChironError):
                rows.clear()
                break
            if (
                not 1 <= len(label) <= 500
                or link in rows
                or not relative
                or relative.startswith("#")
                or len(rows) >= 500
            ):
                rows.clear()
                break
            rows[link] = label
        if len(rows) >= 2:
            candidates.append(rows)
    if len(candidates) != 1:
        raise ChironError(
            "HOLDOUT_REQUIRED",
            "Need an independently readable board title column or operator labels",
        )
    return candidates[0]


def auto_develop(
    store,
    source: Source,
    fetcher: Fetcher,
    *,
    holdout_url: str | None = None,
    expected: dict[str, str] | None = None,
    mode: str = "live",
    frozen: bool = False,
    repair: bool = False,
) -> dict:
    """A second page and independent titles are mandatory. Activation remains a separate step."""
    from .formats import _listing, _proposals, validate_config
    from .runtime import develop_rule, repair_rule

    if not source.enabled:
        raise ChironError("SOURCE_DISABLED", "Source is disabled")
    hosts = board_hosts(source)
    start = validate_destination(source.listing_url, hosts)
    training = fetcher.get(start)
    validate_destination(training.url, hosts)
    requested = (
        validate_destination(urljoin(training.url, holdout_url), hosts) if holdout_url else None
    )
    changes_path = requested is not None and urlsplit(requested).path != urlsplit(training.url).path
    if requested is None or changes_path:
        for candidate in _proposals(training, hosts):
            try:
                parsed = _listing(training, validate_config(candidate), hosts)
            except ChironError:
                continue
            if parsed.next_url and (
                requested is None or canonical_url(parsed.next_url) == canonical_url(requested)
            ):
                requested = parsed.next_url
                break
        else:
            requested = None
    if not requested:
        raise ChironError(
            "HOLDOUT_REQUIRED",
            "A distinct published next page or operator-provided holdout is required",
        )
    target = validate_destination(requested, hosts)
    # The fetched board and labeled page must share a listing; two different boards cannot establish reuse.
    if not same_listing_context(training.url, target):
        raise ChironError("HOLDOUT_REQUIRED", "Holdout page is outside the declared board")
    holdout = fetcher.get(target)
    validate_destination(holdout.url, hosts)
    basis = "operator_labels" if expected is not None else "semantic_title_column"
    labels = expected if expected is not None else independent_labels(holdout, hosts)
    method = repair_rule if repair else develop_rule
    result = method(
        store,
        source,
        training,
        holdout,
        labels,
        mode=mode,
        frozen=frozen,
        require_published_holdout=holdout_url is None,
    )
    return {
        **result,
        "label_basis": basis,
        "training_url": training.url,
        "holdout_url": holdout.url,
    }
