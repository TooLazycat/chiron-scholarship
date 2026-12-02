"""Bounded parsers and candidate configurations for public listing formats."""

import io
import json
import re
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from ..core import ChironError
from .factory import Rule, _read, board_parts, matches_rule, propose
from .network import Page, validate_destination

FIELD_PATH = re.compile(r"[A-Za-z_가-힣][\w-]{0,63}(?:\.[A-Za-z_가-힣][\w-]{0,63}){0,5}\Z")
LITERAL = re.compile(r"[^\x00-\x1f<>]{1,100}\Z")
SELECTOR = re.compile(r"[#.]?[A-Za-z_][A-Za-z0-9_-]{0,63}\Z")
MAX_ROWS = 500
MISSING = object()


def validate_config(config: dict) -> dict:
    """Reject unknown operators, excessive input and arbitrary execution expressions."""
    if not isinstance(config, dict) or len(config) > 12:
        raise ValueError("Expected a small declarative rule object")
    if "format" not in config:
        config = {"format": "html", "rule": config}
    fmt = config.get("format")
    allowed = {
        "html": {"rule", "board_marker", "empty_marker", "end_marker"},
        "json": {"items", "title", "url", "next", "total"},
        "jsonld": set(),
        "rss": set(),
        "atom": set(),
    }
    if not isinstance(fmt, str) or fmt not in allowed:
        raise ValueError("Unsupported listing format")
    if config.keys() - (allowed[fmt] | {"format", "body_selector", "attachment_limit"}):
        raise ValueError("Unknown declarative rule property")
    result = dict(config)
    if "body_selector" in result and (
        not isinstance(result["body_selector"], str)
        or not SELECTOR.fullmatch(result["body_selector"])
    ):
        raise ValueError("Detail body supports a tag, an exact class or an exact ID")
    if "attachment_limit" in result and (
        type(result["attachment_limit"]) is not int or not 0 <= result["attachment_limit"] <= 2
    ):
        raise ValueError("Attachment limit must be 0–2")
    if fmt == "html":
        rule = result.get("rule")
        if not isinstance(rule, dict) or rule.keys() - {"host", "prefix", "suffix", "query_key"}:
            raise ValueError("Invalid HTML permalink matcher")
        try:
            result["rule"] = asdict(Rule(**rule))
        except (TypeError, AttributeError, KeyError) as exc:
            raise ValueError("Invalid HTML permalink matcher") from exc
        for field in ("board_marker", "empty_marker", "end_marker"):
            if field in result and (
                not isinstance(result[field], str) or not LITERAL.fullmatch(result[field])
            ):
                raise ValueError("Board markers must be short visible literals")
        if ("empty_marker" in result or "end_marker" in result) and "board_marker" not in result:
            raise ValueError("A verified terminal or empty marker also requires board identity")
        markers = [result[k] for k in ("board_marker", "empty_marker", "end_marker") if k in result]
        if len(set(markers)) != len(markers):
            raise ValueError("Board and scope markers must be distinct")
    elif fmt == "json":
        for key, default in (("items", "items"), ("title", "title"), ("url", "url")):
            result.setdefault(key, default)
        for key in ("items", "title", "url", "next", "total"):
            if key in result:
                path = result[key]
                if not isinstance(path, str) or not (
                    FIELD_PATH.fullmatch(path) or (key == "items" and path == "$")
                ):
                    raise ValueError("Only named JSON fields are supported")
    return result


@dataclass
class Listing:
    rows: dict[str, str]
    raw_count: int
    next_url: str | None
    terminal: bool
    empty_proof: bool = False
    total: int | None = None
    skipped: int = 0
    duplicates: int = 0
    page_issue: str | None = None


def _value(data, path: str):
    if path != "$":
        for key in path.split("."):
            if not isinstance(data, dict) or key not in data:
                return MISSING
            data = data[key]
    return data


def _safe_row(page: Page, url, title, hosts) -> tuple[str, str] | None:
    if not isinstance(url, str) or not url or url.startswith("#") or not isinstance(title, str):
        return None
    title = " ".join(title.split())
    if not 1 <= len(title) <= 500 or any(ord(ch) < 32 for ch in title):
        return None
    try:
        target = validate_destination(urljoin(page.url, url), hosts)
    except (ChironError, ValueError):
        return None
    return (target, title) if target != page.url else None


def _next(page, raw, hosts):
    if not isinstance(raw, str) or not raw.strip():
        raise ChironError("PAGINATION_FAILED", "Next-page URL has invalid type or value")
    target = validate_destination(urljoin(page.url, raw), hosts)
    first, other = urlsplit(page.url), urlsplit(target)
    if (first.hostname, first.path) != (other.hostname, other.path):
        raise ChironError("PAGINATION_FAILED", "Next-page URL leaves the registered listing path")
    return target


def _json_page(page: Page):
    try:
        return json.loads(page.html)
    except (ValueError, RecursionError) as exc:
        raise ChironError("INVALID_RESPONSE", "Listing is not valid bounded JSON") from exc


def _json_listing(page, config, hosts):
    data = _json_page(page)
    items = _value(data, config["items"])
    if not isinstance(items, list):
        raise ChironError("STRUCTURE_CHANGED", "Configured items array is missing")
    rows, skipped, duplicates = {}, max(0, len(items) - MAX_ROWS), 0
    for item in items[:MAX_ROWS]:
        row = _safe_row(page, _value(item, config["url"]), _value(item, config["title"]), hosts)
        if row is None:
            skipped += 1
        elif row[0] in rows:
            duplicates += 1
        else:
            rows[row[0]] = row[1]
    total = _value(data, config["total"]) if "total" in config else MISSING
    issue = None
    if total is not MISSING and (type(total) is not int or total < 0):
        total = MISSING
        issue = "INVALID_TOTAL"
    next_value = _value(data, config["next"]) if "next" in config else MISSING
    next_url = None
    if next_value is not MISSING and next_value not in (None, ""):
        try:
            next_url = _next(page, next_value, hosts)
        except (ValueError, ChironError):
            issue = "PAGINATION_FAILED"
    return Listing(
        rows,
        len(items),
        next_url,
        next_value is not MISSING and not next_url,
        total == 0 and not items,
        total if type(total) is int else None,
        skipped,
        duplicates,
        issue,
    )


def _started_feed(html):
    # Confirm a feed root before attributing broken markup to RSS/Atom. A login page
    # or an HTML error returned at a feed endpoint is not evidence about an XML feed.
    try:
        with io.StringIO(html) as stream:
            _, root = next(ElementTree.iterparse(stream, events=("start",)))
    except (ElementTree.ParseError, ValueError, RecursionError, StopIteration):
        return False
    return root.tag.rpartition("}")[2] == "rss" or root.tag == "{http://www.w3.org/2005/Atom}feed"


def _xml(page, *, feed_listing=False):
    if re.search(r"<!\s*(?:ENTITY|DOCTYPE)", page.html, re.I):
        raise ChironError("INVALID_RESPONSE", "External declarations are not accepted")
    try:
        return ElementTree.fromstring(page.html)
    except (ElementTree.ParseError, ValueError, RecursionError) as exc:
        cause = None
        if feed_listing and isinstance(exc, ElementTree.ParseError) and _started_feed(page.html):
            cause = "FEED_PARSE_FAILED"
        raise ChironError(
            "INVALID_RESPONSE", "Unrecognized feed document", diagnostic_cause=cause
        ) from exc


def _elements(node, name):
    return [child for child in node if child.tag.rpartition("}")[2] == name]


def _feed_listing(page, hosts):
    root = _xml(page, feed_listing=True)
    kind = root.tag.rpartition("}")[2]
    if kind == "rss":
        channels = _elements(root, "channel")
        if len(channels) != 1:
            raise ChironError("STRUCTURE_CHANGED", "RSS should contain one channel")
        parent = channels[0]
        items = _elements(parent, "item")
    elif root.tag == "{http://www.w3.org/2005/Atom}feed":
        parent, items = root, _elements(root, "entry")
    else:
        raise ChironError("STRUCTURE_CHANGED", "Recognized RSS or Atom feed required")
    if not any("".join(title.itertext()).strip() for title in _elements(parent, "title")):
        raise ChironError("STRUCTURE_CHANGED", "Feed identification is missing")
    rows, skipped, duplicates = {}, max(0, len(items) - MAX_ROWS), 0
    for item in items[:MAX_ROWS]:
        title = next(("".join(node.itertext()) for node in _elements(item, "title")), "")
        link = next(
            (
                node.get("href") or node.text
                for node in _elements(item, "link")
                if node.get("rel", "alternate") == "alternate"
            ),
            "",
        )
        row = _safe_row(page, link, title, hosts)
        if row is None:
            skipped += 1
        elif row[0] in rows:
            duplicates += 1
        else:
            rows[row[0]] = row[1]
    following = [
        node.get("href") for node in _elements(parent, "link") if node.get("rel") == "next"
    ]
    next_url, issue = None, None
    if len(following) > 1:
        issue = "PAGINATION_FAILED"
    elif following:
        try:
            next_url = _next(page, following[0], hosts)
        except (ValueError, ChironError):
            issue = "PAGINATION_FAILED"
    total_text = next((node.text or "" for node in _elements(parent, "totalResults")), "")
    total = int(total_text) if re.fullmatch(r"\d{1,9}", total_text) else None
    # A feed describes its published entries at this time, never the site's whole archive.
    return Listing(
        rows,
        len(items),
        next_url,
        not following,
        not items and total == 0,
        total,
        skipped,
        duplicates,
        issue,
    )


class _LinkedBlocks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if (
            tag == "script"
            and (dict(attrs).get("type") or "").lower().split(";", 1)[0].strip()
            == "application/ld+json"
            and len(self.blocks) < 20
        ):
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.current is not None:
            self.blocks.append("".join(self.current))
            self.current = None


def _linked_list(page, hosts):
    if page.html.lstrip().startswith(("{", "[")):
        documents = [_json_page(page)]
    else:
        reader = _LinkedBlocks()
        reader.feed(page.html)
        reader.close()
        documents = []
        for text in reader.blocks:
            try:
                documents.append(json.loads(text))
            except (ValueError, RecursionError):
                continue
    queue = [(node, False, 0) for node in documents]
    lists = []
    inspected = 0
    while queue:
        node, inherited, depth = queue.pop()
        inspected += 1
        if inspected > 500 or depth > 12:
            raise ChironError("INVALID_RESPONSE", "Structured document exceeds traversal allowance")
        if isinstance(node, list):
            queue.extend((item, inherited, depth + 1) for item in node[:501])
            continue
        if not isinstance(node, dict):
            continue
        ctx = node.get("@context")
        local = (
            ctx
            in (
                "https://schema.org",
                "http://schema.org",
                "https://schema.org/",
                "http://schema.org/",
            )
            if ctx is not None
            else inherited
        )
        kinds = node.get("@type", [])
        if isinstance(kinds, str):
            kinds = [kinds]
        if not isinstance(kinds, list):
            continue
        if "https://schema.org/ItemList" in kinds or ("ItemList" in kinds and local):
            lists.append(node)
            continue
        for key in ("@graph", "mainEntity"):
            if key in node:
                queue.append((node[key], local, depth + 1))
    if len(lists) != 1 or not isinstance(lists[0].get("itemListElement"), list):
        raise ChironError("STRUCTURE_CHANGED", "One explicit Schema.org ItemList is required")
    data = lists[0]
    rows, duplicates, skipped = {}, 0, 0
    items = data["itemListElement"]
    for entry in items[:MAX_ROWS]:
        item = entry.get("item", entry) if isinstance(entry, dict) else {}
        if not isinstance(item, dict):
            item = {"url": item}
        row = _safe_row(
            page,
            item.get("url")
            or item.get("@id")
            or (entry.get("url") if isinstance(entry, dict) else None),
            item.get("name") or (entry.get("name") if isinstance(entry, dict) else None),
            hosts,
        )
        if row is None:
            skipped += 1
        elif row[0] in rows:
            duplicates += 1
        else:
            rows[row[0]] = row[1]
    total = data.get("numberOfItems")
    if total is not None and (type(total) is not int or total < 0):
        raise ChironError("INVALID_RESPONSE", "Structured list total must be a nonnegative integer")
    return Listing(
        rows,
        len(items),
        None,
        False,
        total == 0 and not items,
        total,
        skipped + max(0, len(items) - MAX_ROWS),
        duplicates,
    )


def _html_listing(page, config, hosts):
    rule = Rule(**config["rule"])
    if rule.host not in hosts:
        raise ChironError("DESTINATION_DENIED", "Rule host is outside the source")
    reader = _read(page)
    markers = (
        {s.strip() for s in reader.document_text if s.strip()}
        if "board_marker" in config
        else set()
    )
    if "board_marker" in config and config["board_marker"] not in markers:
        raise ChironError("STRUCTURE_CHANGED", "Registered board identity marker is missing")
    empty = config.get("empty_marker") in markers
    rows, next_url, raw, issue = board_parts(page, rule, hosts, reader)
    if empty:
        if reader.password_input:
            raise ChironError(
                "LOGIN_REQUIRED", "An authentication form makes the empty state unconfirmed"
            )
        for link in reader.anchors:
            try:
                matched = matches_rule(urljoin(page.url, link.url), rule)
            except ValueError:
                continue
            if link.title and matched and not rows:
                raise ChironError(
                    "COVERAGE_INCOMPLETE", "A visible record link conflicts with empty evidence"
                )
        if rows or next_url or issue:
            raise ChironError(
                "EVIDENCE_CONFLICT", "The published empty marker conflicts with rows or navigation"
            )
        return Listing({}, 0, None, True, True)
    if not rows:
        raise ChironError("PARSER_BROKEN", "No records matched the active board pattern")
    accepted = {
        url: title
        for url, title in list(rows.items())[:MAX_ROWS]
        if _safe_row(page, url, title, hosts)
    }
    return Listing(
        accepted,
        raw,
        next_url,
        config.get("end_marker") in markers and not next_url,
        skipped=len(rows) - len(accepted),
        duplicates=raw - len(rows),
        page_issue=issue,
    )


def _listing(page: Page, config: dict, hosts: frozenset[str]) -> Listing:
    validate_destination(page.url, hosts)
    if len(page.html.encode("utf-8")) > 1_000_000:
        raise ChironError("BODY_TOO_LARGE", "Listing exceeds the one-megabyte parser allowance")
    if config["format"] == "html":
        return _html_listing(page, config, hosts)
    if config["format"] == "jsonld":
        return _linked_list(page, hosts)
    if config["format"] == "json":
        return _json_listing(page, config, hosts)
    return _feed_listing(page, hosts)


def _proposals(page: Page, hosts: frozenset[str]) -> list[dict]:
    content = page.html.lstrip("\ufeff \n\t\r")
    if len(page.html.encode()) > 1_000_000:
        raise ChironError("BODY_TOO_LARGE", "Training page exceeds the parser allowance")
    linked = []
    if (
        "application/ld+json" in content.lower()
        or page.media_type == "application/ld+json"
        or (content.startswith(("{", "[")) and '"@context"' in content)
    ):
        try:
            linked_rows = _linked_list(page, hosts)
        except ChironError:
            pass
        else:
            if len(linked_rows.rows) >= 2:
                linked = [{"format": "jsonld"}]
    if content.startswith(("{", "[")):
        data = _json_page(page)
        queue = [(data, "$")]
        proposals = list(linked)
        for node, path in queue:
            if isinstance(node, dict) and len(queue) < 35 and len(path.split(".")) <= 4:
                for key, value in list(node.items())[:32]:
                    child = key if path == "$" else f"{path}.{key}"
                    if FIELD_PATH.fullmatch(child):
                        queue.append((value, child))
            if not isinstance(node, list) or len(node) < 2 or not isinstance(node[0], dict):
                continue
            for title in ("title", "name", "subject", "nttSj", "artclSj", "제목"):
                for url in ("url", "link", "detailUrl", "href", "상세URL"):
                    spec = {"format": "json", "items": path, "title": title, "url": url}
                    for optional in ("next", "total"):
                        if isinstance(data, dict) and optional in data:
                            spec[optional] = optional
                    if all(
                        isinstance(row, dict)
                        and _safe_row(page, row.get(url), row.get(title), hosts)
                        for row in node[:2]
                    ):
                        proposals.append(spec)
                        if len(proposals) == 3:
                            return proposals
        return proposals
    if re.match(r"^(?:<\?xml[^>]*>\s*)?<(?:rss|feed)\b", content, re.I):
        listing = _feed_listing(page, hosts)
        return [{"format": "rss"}] if len(listing.rows) >= 2 else []
    return (linked + [{"format": "html", "rule": asdict(rule)} for rule in propose(page, hosts)])[
        :3
    ]
