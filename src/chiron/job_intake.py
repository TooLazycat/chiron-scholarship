"""Read one owner-supplied public job detail without sending any owner data."""

import json
from urllib.parse import urlsplit

from .collectors.extraction import MAX_HTML, _attachment_links, _Reader
from .collectors.network import PublicHTTPS, validate_destination
from .core import ChironError, canonical_url, cleaned, digest, public_url


def _destination(url):
    safe = public_url(url, https_only=True)
    hosts = frozenset({urlsplit(safe).hostname})
    return validate_destination(safe, hosts), hosts


class _JobReader(_Reader):
    """Use the collector's visible article scope and retain declarative job metadata only."""

    def __init__(self):
        super().__init__(None, "", False)
        self.metadata = []
        self.script = None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            mime = (dict(attrs).get("type") or "").split(";")[0].lower().strip()
            self.script = [] if mime == "application/ld+json" else None
        super().handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        super().handle_data(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            try:
                obj = json.loads("".join(self.script))
            except (ValueError, RecursionError):
                obj = None
            self.script = None
            # Read common JSON-LD containers, without dereferencing external contexts.
            pending = [obj]
            while pending:
                obj = pending.pop()
                if isinstance(obj, list):
                    pending.extend(obj)
                elif isinstance(obj, dict):
                    kinds = obj.get("@type")
                    if isinstance(kinds, str):
                        kinds = [kinds]
                    if isinstance(kinds, list) and "JobPosting" in kinds:
                        self.metadata.append(obj)
                    if "@graph" in obj:
                        pending.append(obj["@graph"])
        super().handle_endtag(tag)


def _page_text(page, requested):
    if canonical_url(page.url) != canonical_url(requested):
        raise ChironError("NOTICE_IDENTITY_MISMATCH", "Open the destination detail URL separately")
    if page.media_type not in ("text/html", "application/xhtml+xml"):
        raise ChironError(
            "NOTICE_TYPE_UNSUPPORTED", "Supply the HTML detail URL or local notice text"
        )
    if len(page.html.encode("utf-8")) > MAX_HTML:
        raise ChironError("NOTICE_TOO_LARGE", "The job detail exceeds the collector size limit")
    reader = _JobReader()
    reader.feed(page.html)
    reader.finish()
    rank = max((r for r, _ in reader.lines), default=0)
    if not rank or any(count > 1 for count in reader.regions.values()) or len(reader.metadata) > 1:
        raise ChironError(
            "NOTICE_SCOPE_UNRESOLVED", "Use a single notice detail URL or supply its source text"
        )
    lines = [line for scope, line in reader.lines if scope == rank]
    review = set(reader.scope_issues.get(rank, ()))
    if any(scope > 0 and scope != rank for scope, _line in reader.lines):
        review.add("notice_other_content_outside_detail")
    if _attachment_links(reader, page.url, rank):
        review.add("notice_attachments_unread")
    text = "\n".join(line.text for line in lines)
    if not text.strip():
        raise ChironError("NOTICE_BODY_UNAVAILABLE", "No visible notice body was available")
    generated = []
    if reader.metadata:
        job = reader.metadata[0]
        url = job.get("url")
        if url is not None:
            try:
                same_page = canonical_url(url) == canonical_url(page.url)
            except (TypeError, ValueError):
                same_page = False
            if not same_page:
                raise ChironError(
                    "NOTICE_IDENTITY_MISMATCH", "Job metadata identifies another page"
                )
        org = job.get("hiringOrganization")
        visible = {line.text for line in lines}
        for label, value in (
            ("기업명", org.get("name") if isinstance(org, dict) else None),
            ("모집 직무", job.get("title")),
        ):
            if not isinstance(value, str) or not (0 < len(value) <= 200) or value not in visible:
                continue
            generated.append(f"{label}: {value}")
    text = "\n".join([*generated, text])
    return text, {
        "kind": "user_supplied_public_page",
        "requested_url": requested,
        "resolved_url": page.url,
        "decoded_html_sha256": digest(page.html),
        "text_sha256": digest(text),
        "review": sorted(review),
    }


def resolve_notice_input(store, notice_text, source_url, opportunity_id, synthetic):
    """Resolve an explicitly selected store record, owner text, or URL-only preparation."""
    text = cleaned(notice_text, 1_000_000, required=False)
    safe, hosts = _destination(source_url) if source_url else (None, None)
    item = store.get(opportunity_id) if opportunity_id else None
    if item and safe and canonical_url(safe) != item["canonical_url"]:
        raise ChironError(
            "NOTICE_IDENTITY_MISMATCH", "The notice URL and stored opportunity differ"
        )
    if not item and safe and not text:
        item = store.find_by_url(safe)
    if item or text or not safe:
        return item, text, safe, None
    if synthetic:
        raise ChironError("SYNTHETIC_INPUT_REQUIRED", "Supply local text for a synthetic notice")
    if urlsplit(safe).fragment:
        raise ChironError("NOTICE_SCOPE_UNRESOLVED", "Supply a static job detail URL or local text")
    page = PublicHTTPS(hosts, seconds=25, requests=5).get(safe)
    text, capture = _page_text(page, safe)
    return None, text, page.url, capture
