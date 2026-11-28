"""Data-only board discovery, rule inference, validation, and bounded collection."""

import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from ..core import ChironError, Evidence, EvidenceStatus, Health, Record, Scan, Source, digest, now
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
PATH_ID = re.compile(r"/(\d{2,}|\w{1,16}-\d{2,})(?=/|\.|$)")
MENU_WORDS = ("공지", "장학", "취업", "채용", "공모", "notice", "scholarship", "recruit")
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


class AnchorReader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors: list[Anchor] = []
        self.document_text: list[str] = []
        self.current: tuple[str, str, list[str]] | None = None
        self.skip = None

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in {"script", "style", "template", "noscript"}:
            self.skip = tag
        elif tag == "a":
            attributes = dict(attrs)
            self.current = (attributes.get("href") or "", attributes.get("rel") or "", [])

    def handle_data(self, data):
        if not self.skip:
            self.document_text.append(data)
            if self.current:
                self.current[2].append(data)

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip == tag:
                self.skip = None
        elif tag == "a" and self.current:
            href, rel, name = self.current
            if href:
                self.anchors.append(Anchor(href, _title(" ".join(name)), rel))
            self.current = None


def _title(value: str) -> str:
    return " ".join(value.split())


def _read(page: Page) -> AnchorReader:
    if len(page.html.encode("utf-8")) > 1_000_000:
        raise ChironError("BODY_TOO_LARGE", "Page exceeds the parser limit")
    parser = AnchorReader()
    parser.feed(page.html)
    parser.close()
    text = _title(" ".join(parser.document_text)).casefold()
    if len(text) < 2000 and any(marker in text for marker in BLOCK_MARKERS):
        raise ChironError("BLOCKED", "The page resembles an access restriction")
    return parser


def _links(page: Page, reader: AnchorReader, hosts: frozenset[str]):
    for anchor in reader.anchors:
        if anchor.url.startswith("#"):
            continue
        try:
            url = validate_destination(urljoin(page.url, anchor.url), hosts)
        except ChironError:
            continue
        if url != page.url:
            yield Anchor(url, anchor.title, anchor.rel)


def discover(page: Page, hosts: frozenset[str]) -> list[dict]:
    """Return only same-policy public navigation links, ranked by their labels."""
    validate_destination(page.url, hosts)
    result = {}
    for link in _links(page, _read(page), hosts):
        title = link.title.casefold()
        if not title or len(title) > 60 or _signature(link.url):
            continue
        score = sum(word in title for word in MENU_WORDS)
        if score:
            result.setdefault(
                link.url,
                {"url": link.url, "label": link.title, "score": score, "discovered_on": page.url},
            )
    return sorted(result.values(), key=lambda row: (-row["score"], row["url"]))[:6]


def _signature(url: str) -> tuple[str, str, str | None, str | None] | None:
    split = urlsplit(url)
    try:
        query = parse_qs(split.query, max_num_fields=50)
    except ValueError:
        return None
    for key, values in query.items():
        if key.casefold() in QUERY_IDS and len(values) == 1 and re.fullmatch(r"\d{2,}", values[0]):
            return split.hostname, split.path, None, key
    matches = list(PATH_ID.finditer(split.path))
    if matches:
        item = matches[-1]
        return split.hostname, split.path[: item.start(1)], split.path[item.end(1) :], None
    return None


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
        if self.query_key and self.query_key.casefold() not in QUERY_IDS:
            raise ValueError("Unsupported query identifier")
        if (self.suffix is None) == (self.query_key is None):
            raise ValueError("Exactly one path or query identifier matcher is required")

    @property
    def signature(self) -> tuple:
        return self.host, self.prefix, self.suffix, self.query_key


def propose(page: Page, hosts: frozenset[str]) -> list[Rule]:
    validate_destination(page.url, hosts)
    groups = defaultdict(set)
    for link in _links(page, _read(page), hosts):
        signature = _signature(link.url)
        if signature and len(link.title) >= 5:
            groups[signature].add(link.url)
    grouped = sorted(groups.items(), key=lambda item: (-len(item[1]), repr(item[0])))
    return [Rule(*signature) for signature, links in grouped if len(links) >= 2][:3]


def parse(page: Page, rule: Rule, hosts: frozenset[str]) -> tuple[dict[str, str], str | None]:
    validate_destination(page.url, hosts)
    rows, next_page = {}, None
    for link in _links(page, _read(page), hosts):
        if link.title and _signature(link.url) == rule.signature:
            rows.setdefault(link.url, link.title)
        if "next" in link.rel.lower().split():
            target, following = urlsplit(page.url), urlsplit(link.url)
            if (target.hostname, target.path) == (following.hostname, following.path):
                next_page = link.url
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
    if train_hash == evaluation_hash or len(evaluation) < 2:
        raise ChironError(
            "HOLDOUT_REQUIRED", "Independent page and at least two labeled rows required"
        )
    try:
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
    return {
        "passed": found == evaluation,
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


def _record(source: Source, rule: Rule, url: str, title: str) -> Record:
    parsed = urlsplit(url)
    if rule.query_key and parsed.path == urlsplit(source.listing_url).path:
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
