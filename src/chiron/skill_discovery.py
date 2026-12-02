"""Capability lookup and read-only, opt-in discovery of public repository metadata."""

import json
import re
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode

from .collectors.network import PublicHTTPS
from .core import ChironError


@dataclass(frozen=True)
class Need:
    capability: str
    internal_action: str
    public_search: str | None


ATTACHMENT = Need(
    "attachment-text",
    "파일 형식과 텍스트 추출 결과를 확인하고 첨부 어댑터를 재검토합니다.",
    "pdf text extraction language:Python",
)
ATTACHMENT_FORMAT = Need(
    "attachment-format-review",
    "본문에서 첨부의 실제 형식을 확인하고 형식별 어댑터를 대조합니다.",
    "document format text extraction language:Python",
)
OCR = Need(
    "image-ocr",
    "원본 텍스트층 유무와 언어를 확인하고 원문 대조가 가능한 OCR 후보를 검토합니다.",
    "optical character recognition Korean",
)
HWP = Need(
    "hwp-parsing",
    "HWP 바이너리 버전과 HWPX를 구분하고 공식 텍스트 대체 자료를 확인합니다.",
    "hwp5 parser language:Python",
)
MARKUP = Need(
    "markup-parsing",
    "목록 및 상세 원문을 구분하고 별도 페이지에서 선언형 규칙을 재검증합니다.",
    "html extraction parser language:Python",
)
FEED = Need(
    "feed-parsing",
    "공개 피드의 MIME, 문서 구조와 공식 항목 링크를 확인합니다.",
    "atom rss parser language:Python",
)
PAGING = Need(
    "pagination",
    "공식 다음 페이지 링크와 절단 사유를 확인하고 수집 범위를 다시 계산합니다.",
    "pagination web scraping language:Python",
)
RENDERING = Need(
    "permitted-rendering",
    "공개 API와 피드를 먼저 확인한 뒤 허용된 렌더링 후보를 검토합니다.",
    "browser automation playwright language:Python",
)
DEPENDENCY = Need(
    "dependency-review",
    "기존 고정 버전과 라이선스, 지원 종료 또는 호환성 기록을 확인합니다.",
    "python dependency metadata license language:Python",
)
POLICY_STOP = Need(
    "access-policy", "해당 정보원 접근을 중단하고 공식 공개 대체 정보원을 확인합니다.", None
)
RETRY = Need(
    "bounded-retry", "작업 예산과 사이트 정책을 확인한 뒤 허용된 범위에서 재시도합니다.", None
)
FIELD = Need(
    "evidence-review",
    "공식 상세 본문, 첨부 및 정정 공고에서 같은 필드의 근거를 다시 대조합니다.",
    None,
)
AUTH = Need(
    "remote-authorization",
    "운영자가 설정한 발급자, 보호 리소스와 로컬 동의 범위를 확인합니다. 인증 자료는 외부로 전송하지 않습니다.",
    None,
)
TRANSPORT = Need(
    "mcp-transport",
    "공개 DB 준비 상태를 확인하고 같은 호스트에서 stdio와 HTTP 프로토콜 검사를 따로 실행합니다.",
    None,
)
NEEDS = {
    "INVALID_TOKEN": AUTH,
    "INSUFFICIENT_SCOPE": AUTH,
    "GRANT_UNAVAILABLE": AUTH,
    "REMOTE_CONFIGURATION": TRANSPORT,
    "NOT_READY": TRANSPORT,
    "BACKUP_INTEGRITY": Need(
        "storage-integrity",
        "원본을 유지하고 별도 경로에서 SQLite 무결성과 여유 공간을 확인합니다.",
        None,
    ),
    "PARSER_BROKEN": MARKUP,
    "PARSER_FAILED": MARKUP,
    "STRUCTURE_CHANGED": MARKUP,
    "DETAIL_PARSE_FAILED": MARKUP,
    "DOCUMENT_STRUCTURE_REQUIRED": Need(
        "document-structure", "원문 표, 목록과 쪽 위치를 같은 자료에서 비교합니다.", None
    ),
    "APPLICATION_CLAIM_REVIEW": Need(
        "grounded-writing", "확인한 문장과 경험 출처를 로컬에서 대조합니다.", None
    ),
    "KOREAN_TOKENIZATION": Need(
        "korean-tokenization", "같은 검색어에서 한국어 토큰과 BM25 순위를 비교합니다.", None
    ),
    "SEMANTIC_RETRIEVAL": Need(
        "semantic-retrieval", "로컬 공개 공고로 검색 품질과 모델 자원 사용량을 확인합니다.", None
    ),
    "INVALID_RESPONSE": MARKUP,
    "ATTACHMENT_FAILED": ATTACHMENT,
    "UNSUPPORTED_ATTACHMENT": ATTACHMENT_FORMAT,
    "ATTACHMENT_UNSUPPORTED": ATTACHMENT_FORMAT,
    "UNSUPPORTED": ATTACHMENT_FORMAT,
    "ATTACHMENT_OCR_REQUIRED": OCR,
    "HWP_UNSUPPORTED": HWP,
    "UNSUPPORTED_FEED": FEED,
    "FEED_PARSE_FAILED": FEED,
    "PAGINATION_FAILED": PAGING,
    "COVERAGE_INCOMPLETE": PAGING,
    "JS_REQUIRED": RENDERING,
    "DEPENDENCY_UNSUPPORTED": DEPENDENCY,
    "ROBOTS_DISALLOWED": POLICY_STOP,
    "ROBOTS_UNVERIFIED": POLICY_STOP,
    "BLOCKED": POLICY_STOP,
    "CAPTCHA": POLICY_STOP,
    "LOGIN_REQUIRED": POLICY_STOP,
    "DESTINATION_DENIED": POLICY_STOP,
    "DNS_ERROR": RETRY,
    "TIMEOUT": RETRY,
    "RATE_LIMITED": RETRY,
    "HTTP_ERROR": RETRY,
    "CONNECTION_ERROR": RETRY,
    "BUDGET": RETRY,
    "BUDGET_EXHAUSTED": RETRY,
    "EVIDENCE_CONFLICT": FIELD,
    "MISSING_REQUIRED_FIELD": FIELD,
    "DETAIL_FETCH_FAILED": RETRY,
}


class CandidateProvider(Protocol):
    """Supplied by trusted application code; takes only a fixed public technical capability."""

    name: str

    def search(self, need: Need) -> tuple[list[dict], bool]: ...


class GitHubRepositorySearch:
    name = "github-public-repository-search"
    endpoint = "https://api.github.com/search/repositories"

    def __init__(self, fetcher=None):
        self.fetcher = (
            fetcher
            if fetcher is not None
            else PublicHTTPS(frozenset({"api.github.com"}), seconds=15, requests=3)
        )

    def search(self, need: Need) -> tuple[list[dict], bool]:
        if need not in NEEDS.values() or not need.public_search:
            raise ValueError("A fixed public search plan is required")
        query = urlencode({"q": need.public_search, "per_page": 5, "page": 1})
        url = f"{self.endpoint}?{query}"
        page = self.fetcher.get(url)
        if page.url != url or getattr(page, "media_type", "") not in {
            "application/json",
            "application/vnd.github+json",
        }:
            raise ChironError(
                "INVALID_RESPONSE", "Unexpected response from the repository directory"
            )
        try:
            data = json.loads(page.html)
        except (ValueError, RecursionError) as exc:
            raise ChironError(
                "INVALID_RESPONSE", "Repository directory returned invalid JSON"
            ) from exc
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("items"), list)
            or type(data.get("incomplete_results")) is not bool
            or len(data["items"]) > 5
        ):
            raise ChironError("INVALID_RESPONSE", "Repository search returned an unexpected schema")
        results = []
        for item in data["items"]:
            if (
                not isinstance(item, dict)
                or item.get("private") is not False
                or item.get("archived") is True
            ):
                continue
            slug = item.get("full_name")
            if not isinstance(slug, str) or not re.fullmatch(
                r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}", slug
            ):
                continue
            if slug.split("/")[1] in {".", ".."}:
                continue
            origin = f"https://github.com/{slug}"
            if item.get("html_url") != origin:
                continue
            license_info = item.get("license")
            license_id = license_info.get("spdx_id") if isinstance(license_info, dict) else None
            if (
                not isinstance(license_id, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]{0,49}", license_id)
                or license_id in {"NOASSERTION", "NONE"}
            ):
                license_id = None
            # Only return structural metadata; upstream descriptions, README and executable fields are excluded.
            results.append(
                {
                    "name": slug,
                    "origin": origin,
                    "maintainer": slug.split("/")[0],
                    "license": license_id,
                    "license_evidence": "provider-metadata" if license_id else None,
                    "version": None,
                    "commit": None,
                    "state": "DISCOVERED",
                    "documentation": [],
                    "capabilities": [need.capability],
                    "fit": "검색어에 일치한 후보. 기능 시험 필요",
                    "security_review": "미검토",
                    "tests": "미실행",
                    "needs_operator_review": True,
                    "integration": "공식 문서, 릴리스, 권한, 라이선스를 확인하고 격리된 표본으로 비교합니다.",
                }
            )
        return results, data["incomplete_results"]


def propose_candidates(
    failure_code: str,
    rows: list[dict],
    *,
    github: bool,
    provider: CandidateProvider | None,
) -> dict:
    if type(github) is not bool or (provider is not None and not github):
        raise ValueError("Remote discovery needs explicit opt-in")
    need = NEEDS.get(failure_code) if isinstance(failure_code, str) else None
    if need is None:
        raise ValueError(
            "Unknown diagnostic code; free-text or private search input is not accepted"
        )
    matches = [row for row in rows if need.capability in row.get("capabilities", [])]
    items = [
        {**row, "source": "registry", "needs_operator_review": row["state"] != "ACTIVE"}
        for row in matches
        if row["state"] not in {"REJECTED", "DISABLED"}
    ]
    remote = {"attempted": False, "provider": None, "status": "NOT_REQUESTED"}
    if github and not need.public_search:
        remote["status"] = "INTERNAL_ACTION"
    elif github:
        client = provider if provider is not None else GitHubRepositorySearch()
        remote = {
            "attempted": True,
            "provider": client.name,
            "status": "OK",
            "result_limit": 5,
            "pages_requested": 1,
        }
        try:
            found, incomplete = client.search(need)
            if incomplete:
                remote["status"] = "PARTIAL"
            # The entire operator inventory is authoritative, including disabled/declined decisions.
            known_origins = {row["origin"].casefold() for row in rows if row.get("origin")}
            for row in found[:5]:
                if row["origin"].casefold() not in known_origins:
                    items.append({**row, "source": client.name})
                    known_origins.add(row["origin"].casefold())
        except ChironError as exc:
            remote.update(status="FAILED", error_code=exc.code)
    return {
        "failure_code": failure_code,
        "capability": need.capability,
        "internal_action": need.internal_action,
        "catalog_matches": len(matches),
        "remote": remote,
        "candidates": items,
        "installed_count": 0,
    }
