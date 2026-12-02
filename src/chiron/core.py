from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from enum import StrEnum
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

KST = timezone(timedelta(hours=9))
IDENTIFIER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}\Z")
HOST_NAME = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+\Z")


class ChironError(Exception):
    def __init__(self, code: str, message: str, *, diagnostic_cause: str | None = None):
        super().__init__(message)
        self.code = code
        self.diagnostic_cause = diagnostic_cause


def now() -> str:
    return datetime.now(UTC).isoformat()


def timestamp(value: str) -> str:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError("Timestamp requires an explicit offset")
    return moment.astimezone(UTC).isoformat()


def iso(value: str | None, precision: str | None) -> str | None:
    if not value:
        return None
    try:
        if precision == "date":
            return date.fromisoformat(value[:10]).isoformat()
        return timestamp(value)
    except (TypeError, ValueError, AttributeError):
        return None


def identifier(value: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid identifier")
    return value


def cleaned(value: str, maximum: int = 500, *, required: bool = True) -> str:
    if not isinstance(value, str):
        raise ValueError("Expected text")
    value = value.strip()
    if len(value) > maximum or (required and not value):
        raise ValueError(f"Text length must be {'1' if required else '0'}–{maximum}")
    if any(ord(char) < 32 and char not in "\t\n\r" for char in value):
        raise ValueError("Text contains unsupported control characters")
    return value


_HANGUL_GAP = re.compile(r"(?<=[가-힣])\s+(?=[가-힣])")


def hangul_spacing_key(text: str) -> str:
    """Case-fold an NFC title and remove only whitespace between Korean syllables."""
    return _HANGUL_GAP.sub("", unicodedata.normalize("NFC", text).casefold())


def terms(value: str) -> set[str]:
    text = unicodedata.normalize("NFKC", value).casefold()
    return {word for word in re.findall(r"[^\W_]+", text) if len(word) >= 2}


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: str | bytes) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def public_address(ip: str) -> bool:
    address = ipaddress.ip_address(ip)
    return (
        address.is_global
        and not address.is_multicast
        and not address.is_reserved
        and not getattr(address, "scope_id", None)
    )


def public_url(value: str, *, https_only: bool = False) -> str:
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise ValueError("Invalid public URL")
    if any(char.isspace() or ord(char) < 32 or char == "\\" for char in value):
        raise ValueError("Invalid public URL")
    url = urlsplit(value)
    if url.scheme not in (("https",) if https_only else ("https", "http")):
        raise ValueError("Invalid public URL scheme")
    if not url.hostname or url.username is not None or url.password is not None:
        raise ValueError("Invalid public URL authority")
    if url.port not in (None, 443 if url.scheme == "https" else 80):
        raise ValueError("Only default ports are allowed")
    host = url.hostname.encode("idna").decode("ascii").removesuffix(".").lower()
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not HOST_NAME.fullmatch(host) or host.endswith((".localhost", ".local", ".internal")):
            raise ValueError("Invalid public hostname") from None
    else:
        if not public_address(host):
            raise ValueError("Non-public IP address")
        if ":" in host:
            host = f"[{host}]"
    return urlunsplit((url.scheme, host, url.path or "/", url.query, url.fragment))


def canonical_url(value: str) -> str:
    url = urlsplit(public_url(value))
    removed = {"fbclid", "gclid", "mc_cid", "mc_eid"}
    query = [
        (k, v)
        for k, v in parse_qsl(url.query, keep_blank_values=True)
        if k.lower() not in removed and not k.lower().startswith("utm_")
    ]
    # Preserve repeated parameter order and deep links for applications with hash navigation.
    if len({k for k, _ in query}) == len(query):
        query.sort()
    return urlunsplit(url._replace(query=urlencode(query)))


class Health(StrEnum):
    WORKING = "WORKING"
    EMPTY_VERIFIED = "EMPTY_VERIFIED"
    PARTIAL = "PARTIAL"
    DEGRADED = "DEGRADED"
    BLOCKED = "BLOCKED"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    RATE_LIMITED = "RATE_LIMITED"
    PARSER_FAILED = "PARSER_FAILED"
    UNSUPPORTED = "UNSUPPORTED"
    UNVERIFIED = "UNVERIFIED"


class EvidenceStatus(StrEnum):
    VERIFIED = "VERIFIED"
    PARTIAL = "PARTIAL"
    UNVERIFIED = "UNVERIFIED"
    CONFLICT = "CONFLICT"


@dataclass(frozen=True, slots=True)
class Source:
    id: str
    name: str
    kind: str
    listing_url: str
    adapter: str
    institution_id: str | None = None
    official: bool = False
    enabled: bool = True
    approved_hosts: tuple[str, ...] = ()
    navigation_query_keys: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        identifier(self.id)
        cleaned(self.name, 160)
        identifier(self.adapter)
        object.__setattr__(self, "listing_url", public_url(self.listing_url))
        if self.kind not in {"university", "external"}:
            raise ValueError("Unknown source kind")
        if self.kind == "university":
            identifier(self.institution_id)
        if type(self.enabled) is not bool or type(self.official) is not bool:
            raise ValueError("Source flags must be Boolean")
        for field_name in ("approved_hosts", "navigation_query_keys"):
            values = getattr(self, field_name)
            if not isinstance(values, (list, tuple)):
                raise ValueError(f"{field_name} must be a list or tuple")
            object.__setattr__(self, field_name, tuple(values))
        for key in self.navigation_query_keys:
            identifier(key)
        for host in self.approved_hosts:
            if urlsplit(public_url(f"https://{host}/")).netloc != host:
                raise ValueError("Approved hosts must be normalized exact hostnames")

    def owns(self, url: str) -> bool:
        host = urlsplit(url).hostname
        return self.official and host in {
            urlsplit(self.listing_url).hostname,
            *self.approved_hosts,
        }

    def collection_scope(self) -> dict:
        return {
            "listing_url": self.listing_url,
            "official": self.official,
            "approved_hosts": sorted(self.approved_hosts),
            "institution_id": self.institution_id,
            "navigation_query_keys": sorted(self.navigation_query_keys),
        }


@dataclass(frozen=True, slots=True)
class Evidence:
    value: str
    url: str
    locator: str
    method: str
    status: EvidenceStatus = EvidenceStatus.PARTIAL
    precision: str | None = None
    quote: str | None = None
    content_sha256: str | None = None

    def __post_init__(self) -> None:
        cleaned(self.value, 1000)
        public_url(self.url)
        cleaned(self.locator, 160)
        cleaned(self.method, 100)
        EvidenceStatus(self.status)
        if self.precision not in {None, "date", "datetime"}:
            raise ValueError("Invalid date precision")
        if self.quote is not None:
            cleaned(self.quote, 1000)
        if self.content_sha256 is not None and not re.fullmatch(
            r"[0-9a-f]{64}", self.content_sha256
        ):
            raise ValueError("Invalid evidence content digest")

    def export(self, observed_at: str) -> dict:
        data = asdict(self)
        for key in ("quote", "content_sha256"):
            if data[key] is None:
                del data[key]
        return {**data, "observed_at": observed_at}


@dataclass(frozen=True, slots=True)
class Requirement:
    kind: str
    value: str

    def __post_init__(self) -> None:
        if self.kind not in {"enrollment", "graduation_by", "skill", "institution"}:
            raise ValueError("Unsupported requirement")
        cleaned(self.value, 120)
        if self.kind == "graduation_by":
            date.fromisoformat(self.value)


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    prompt: str
    limit: int | None = None
    unit: str | None = None
    basis: str = "user"
    url: str | None = None

    def __post_init__(self) -> None:
        identifier(self.id)
        cleaned(self.prompt, 1000)
        if self.limit is not None and (type(self.limit) is not int or not 1 <= self.limit <= 10000):
            raise ValueError("Length limit must be 1–10000")
        if self.unit not in {None, "characters", "no_spaces", "utf8_bytes"}:
            raise ValueError("Unknown length unit")
        if self.basis not in {"official", "user", "fixture"}:
            raise ValueError("Unknown question provenance")
        if self.basis == "official" and not self.url:
            raise ValueError("An official question requires a source URL")
        if self.url:
            public_url(self.url)


@dataclass(frozen=True, slots=True)
class Record:
    external_id: str
    url: str
    title: str
    categories: tuple[str, ...] = ()
    official_url: str | None = None
    evidence: dict[str, Evidence] = field(default_factory=dict)
    requirements: tuple[Requirement, ...] = ()
    requirements_complete: bool = False
    questions: tuple[Question, ...] = ()

    def __post_init__(self) -> None:
        cleaned(self.external_id, 4096)
        object.__setattr__(self, "url", public_url(self.url))
        object.__setattr__(self, "title", cleaned(self.title, 500))
        if self.official_url:
            object.__setattr__(self, "official_url", public_url(self.official_url))
        if len(self.categories) > 30:
            raise ValueError("Too many categories")
        for category in self.categories:
            cleaned(category, 100)
        for key in self.evidence:
            identifier(key)
        for key in ("published_at", "deadline_at", "starts_at"):
            if key in self.evidence:
                evidence = self.evidence[key]
                if not evidence.precision or iso(evidence.value, evidence.precision) is None:
                    raise ValueError("Invalid date evidence")
        if self.requirements_complete and (
            "eligibility" not in self.evidence
            or self.evidence["eligibility"].status != EvidenceStatus.VERIFIED
        ):
            raise ValueError("Complete requirements need verified evidence")
        if len({question.id for question in self.questions}) != len(self.questions):
            raise ValueError("Question IDs must be unique")

    @property
    def key(self) -> str:
        return digest(canonical_url(self.official_url or self.url))[:32]

    def storage(self) -> dict:
        result = asdict(self)
        # Keep v0.1 signatures and on-disk records stable on a replay.
        for fields in result["evidence"].values():
            for key in ("quote", "content_sha256"):
                if fields[key] is None:
                    del fields[key]
        return result

    @classmethod
    def load(cls, row: dict) -> Record:
        return cls(
            **{
                **row,
                "categories": tuple(row.get("categories", ())),
                "evidence": {
                    key: Evidence(**value) for key, value in row.get("evidence", {}).items()
                },
                "requirements": tuple(
                    Requirement(**value) for value in row.get("requirements", ())
                ),
                "questions": tuple(Question(**value) for value in row.get("questions", ())),
            }
        )


@dataclass(frozen=True, slots=True)
class Scan:
    source: Source
    status: Health
    observed_at: str
    records: tuple[Record, ...] = ()
    started_at: str | None = None
    window: str | None = None
    page_limit: int | None = None
    pages_scanned: int | None = None
    items_seen: int | None = None
    truncated: bool = False
    failure_code: str | None = None
    upstream_status: str | None = None
    listing_parsed: bool = False
    details_checked: int = 0
    warnings: tuple[str, ...] = ()
    mode: str = "live"
    stages: dict | None = None

    def __post_init__(self) -> None:
        Health(self.status)
        object.__setattr__(self, "observed_at", timestamp(self.observed_at))
        if self.started_at and timestamp(self.started_at) > self.observed_at:
            raise ValueError("Scan start cannot follow completion")
        if self.mode not in {"live", "live_snapshot", "fixture"}:
            raise ValueError("Unknown scan mode")
        if self.stages is not None and (
            not isinstance(self.stages, dict) or len(json_text(self.stages).encode()) > 160_000
        ):
            raise ValueError("Invalid collection stage report")
        if any(
            v is not None and (type(v) is not int or v < 0)
            for v in (self.page_limit, self.pages_scanned, self.items_seen, self.details_checked)
        ):
            raise ValueError("Scan counts must be nonnegative")
        if self.status == Health.EMPTY_VERIFIED and (
            self.records
            or self.truncated
            or self.failure_code
            or not self.listing_parsed
            or self.items_seen != 0
            or not self.pages_scanned
            or not self.window
        ):
            raise ValueError("Verified empty requires a bounded, parsed, untruncated empty listing")
        if self.status == Health.WORKING and (
            not self.records or self.truncated or self.failure_code or not self.listing_parsed
        ):
            raise ValueError("Working requires a parsed, untruncated listing with records")

    def coverage(self) -> dict:
        return (
            {
                name: getattr(self, name)
                for name in (
                    "status",
                    "observed_at",
                    "started_at",
                    "window",
                    "page_limit",
                    "pages_scanned",
                    "items_seen",
                    "truncated",
                    "failure_code",
                    "upstream_status",
                    "listing_parsed",
                    "details_checked",
                    "warnings",
                    "mode",
                )
            }
            | {"items_stored": len(self.records)}
            | ({"stages": self.stages} if self.stages is not None else {})
        )
