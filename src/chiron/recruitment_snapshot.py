"""Import the dated, reviewed public recruitment excerpt bundle once, by explicit operator request."""

import argparse
import hashlib
import json
import os
import re
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .collectors.extraction import extract_detail
from .collectors.network import validate_destination
from .core import (
    ChironError,
    Evidence,
    EvidenceStatus,
    Health,
    Record,
    Scan,
    Source,
    canonical_url,
    digest,
    json_text,
    timestamp,
)
from .directory import config_path
from .opportunities import OpportunityStore


def snapshot_file():
    return (
        config_path("universities.csv").parent.parent
        / "benchmarks"
        / "recruitment_022"
        / "notices.json"
    )


# Updated only after the version's frozen bundle has passed the independent replay.
BUNDLE_SHA256 = "db00de7b4cd0a6dbe71fcf39f08da6e3af8df45f0c543d11bf412b27072668cb"
ELIGIBILITY_HEADER = re.compile(
    r"^(?:응시\s*(?:자격|요건)|지원\s*(?:자격|요건|대상)|자격\s*(?:요건|기준)|학력\s*(?:요건|정보)|신청\s*(?:자격|대상)|참가\s*(?:자격|대상)|교육\s*대상|모집\s*대상)\s*[:：>\]\-]*\s*"
)
AMBIGUOUS_DATE = re.compile(
    r"예정|전형별|채용\s*시|충원\s*시|선착순|소진\s*시|수시|상시|추후|연장\s*예정|조기\s*마감"
)
PRIVATE = re.compile(
    r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|\b0\d{1,2}[- )]+\d{3,4}[- ]+\d{4}\b|\d{6}[- ]?[1-4]\d{6}"
)
DATE_START = re.compile(r"(?:19|20)\d{2}\s*[.년/\-]\s*\d{1,2}")
DATE_FIELD = re.compile(
    r"(?:원서\s*접수\s*(?:마감일?|기간|기한|일정)?|(?:접수|모집|신청|제출|지원서?)\s*"
    r"(?:기간|기한|마감일?|일정)|마감일시?)(?:\s*(?:및\s*(?:방법|접수처)|[\s○□:：\-]))*"
)
INELIGIBLE_TEXT = re.compile(
    r"우대|권장|파일|상세내용입니다|[.]hwp|[.]pdf|참고|참조|붙임|상세\s*보기|담당자|개인정보"
)
QUALIFIER = re.compile(
    r"학력\s*무관|재학|대학생|대학원|대학\(원\)|졸업|청년|전공|경력|소지|거주|재직|"
    r"이상|이하|미만|연령|자격증|제한\s*없|가능한\s*자|장애인|학위|근무\s*가능|무관"
)

# Only known publisher detail paths may ignore presentation/navigation arguments.
POST_IDS = {
    ("www.gojobs.go.kr", "/apmView.do"): "empmnsn",
    ("www.koenergy.kr", "/kosep/fr/ov/jo/ovjo01/view.do"): "seqNo",
    ("www.kwater.or.kr", "/recr/sub02/notiView.do"): "seq",
    ("www.ewp.co.kr", "/kor/subpage/content.html"): "idx",
    ("www.k-startup.go.kr", "/web/contents/bizpbanc-ongoing.do"): "pbancSn",
    ("sesac.seoul.kr", "/sesac/course/offline/courseDetail.do"): "crsSn",
    ("career.doosan.com", "/dsp/sa/RecList.jsp"): "REC_ID",
    ("recruit.navercorp.com", "/rcrt/view.do"): "annoId",
    ("youth.seoul.go.kr", "/infoData/plcyInfo/view.do"): "plcyBizId",
    ("startup.inha.ac.kr", "/board/view.htm"): "id",
}


def publisher_identity(url):
    parsed = urlsplit(canonical_url(url))
    base = (parsed.hostname, parsed.path)
    query = parse_qs(parsed.query)
    alio = {
        ("job.alio.go.kr", "/recruitview.do"): "idx",
        ("www.alio.go.kr", "/information/informationRecruitDtl.do"): "seq",
    }
    key = alio.get(base) or POST_IDS.get(base)
    if key and len(query.get(key, [])) == 1 and re.fullmatch(r"[\w-]{1,64}", query[key][0]):
        prefix = "alio-recruit" if base in alio else str(base)
        return prefix + ":" + query[key][0]
    if parsed.hostname == "ctlt.inha.ac.kr" and re.fullmatch(
        r"/ko/ctl_news/news/view/\d+", parsed.path
    ):
        return str(base)
    return canonical_url(url)


def deadline_evidence(item, source, raw):
    years = set(re.findall(r"(?<!\d)(20\d{2})(?!\d)", item.title))
    if len(years) == 1:
        year = years.pop()
        raw = re.sub(rf"['’]{year[2:]}(?=[.]\s*\d{{1,2}}[.])", year, raw)
    date = DATE_START.search(raw)
    if not date or AMBIGUOUS_DATE.search(raw):
        return None
    # Multiple date labels can precede a range in a structured page. Explanatory prose between
    # a label and a date (for example a statutory cutoff for disqualification) is not a deadline.
    prefix = raw[: date.start()].strip()
    while prefix:
        field = DATE_FIELD.match(prefix)
        if not field:
            return None
        prefix = prefix[field.end() :].strip()
    if not date.start():
        return None
    value = raw[date.start() :]
    if re.search(r"결격|운영기간|근무기간|전형별|면접|결과\s*발표|자정", value):
        return None
    value = re.split(r"\s+(?:[■□]|신청방식|붙임|첨부)", value)[0].rstrip()
    if re.search(r"[~∼～–－-]\s*$|\(\s*$|\d:\s*$", value):
        return None
    # Parentheses surrounding a clock are typography. Keep the official quote verbatim.
    value = re.sub(r"\(\s*(\d{1,2}:\d{2})\s*\)", r"\1", value)
    separator = re.search(r"[~∼～–－]|\s-\s", value)
    if separator:
        end = value[separator.end() :].strip()
        if not re.match(
            r"(?:\d{4}\s*[.년/\-]\s*)?\d{1,2}\s*[.월/\-]\s*\d{1,2}|\d{1,2}\s*[:시]", end
        ):
            return None
    label = (
        "접수 마감일"
        if "마감" in raw[: date.start()] or "기한" in raw[: date.start()]
        else "접수기간"
    )
    article = f"<article><h1>{escape(item.title)}</h1><p>{label} {escape(value)}</p></article>"
    claim = extract_detail(item, article, source=source).record.evidence.get("deadline_at")
    if not claim or claim.status != EvidenceStatus.VERIFIED:
        return None
    last_date = max(
        (m.end() for m in re.finditer(r"(?:[.년/\-]\s*\d{1,2}|\d{1,2}\s*일)", value)), default=0
    )
    if (
        re.search(r"\d{1,2}\s*[:시]\s*\d*", (value[max(0, last_date - 1) :]))
        and claim.precision != "datetime"
    ):
        return None
    return claim


def excerpt(row, kind):
    span = row.get(kind)
    if span is None:
        return None
    if not isinstance(span, dict) or set(span) != {"text", "first_line", "last_line"}:
        raise ValueError("Invalid captured excerpt")
    first, last, text = span["first_line"], span["last_line"], span["text"]
    if (
        type(first) is not int
        or type(last) is not int
        or not 1 <= first <= last <= 100000
        or last - first > 3
        or not isinstance(text, str)
        or not 2 <= len(text) <= 160
        or PRIVATE.search(text)
    ):
        raise ValueError("Invalid excerpt limits or personal contact information")
    return text, f"public detail lines {first}-{last}"


def project_record(row, source):
    """Produce conservative fields from the saved visible excerpts. No network or model calls."""
    official = validate_destination(
        row["url"], frozenset({urlsplit(source.listing_url).hostname, *source.approved_hosts})
    )
    origin = validate_destination(
        row["source_detail_url"],
        frozenset({urlsplit(source.listing_url).hostname, *source.approved_hosts}),
    )
    if canonical_url(official) != canonical_url(origin) or not source.owns(official):
        raise ValueError("Source URL and official detail identity differ")
    if PRIVATE.search(row["title"]):
        raise ValueError("Unexpected personal contact information in title")
    status = EvidenceStatus
    method = row["portal"]
    if method not in {"inha_public_notice_mcp", "opportunity_radar_mcp", "official_web_reader"}:
        raise ValueError("Unrecognized public retrieval route")
    spans = {k: excerpt(row, k) for k in ("recruitment_span", "deadline_span", "eligibility_span")}
    if not any(spans.values()):
        raise ValueError("An observation needs an independently readable detail excerpt")
    projection_hash = digest(
        json_text(
            {
                "title": row["title"],
                "url": official,
                "spans": {k: row[k] for k in spans if row.get(k) is not None},
            }
        )
    )
    fields = {
        "title": Evidence(
            row["title"],
            origin,
            row["identity_basis"],
            method + "-detail-projection",
            status.VERIFIED,
            quote=row["title"],
            content_sha256=projection_hash,
        )
    }
    if spans["recruitment_span"]:
        text, loc = spans["recruitment_span"]
        fields["recruitment_excerpt"] = Evidence(
            text,
            origin,
            loc,
            method + "-detail-projection",
            status.PARTIAL,
            quote=text,
            content_sha256=projection_hash,
        )
    category = row["category"]
    if category not in {
        "job",
        "internship",
        "scholarship",
        "competition",
        "supporter",
        "external_activity",
        "education",
        "startup",
    }:
        raise ValueError("Unrecognized recruitment category")
    item = Record(digest(official)[:32], official, row["title"], (category,), official, fields)
    if spans["eligibility_span"]:
        text, loc = spans["eligibility_span"]
        value = ELIGIBILITY_HEADER.sub("", text).strip()
        if (
            value
            and value != text
            and not INELIGIBLE_TEXT.search(value)
            and QUALIFIER.search(value)
        ):
            fields["eligibility"] = Evidence(
                value,
                origin,
                loc,
                method + "-detail-projection",
                status.PARTIAL,
                quote=text,
                content_sha256=projection_hash,
            )
    if spans["deadline_span"]:
        text, loc = spans["deadline_span"]
        # Only use an explicit year and a displayed submission field. General publication, work and
        # education periods are excluded during projection. A projected field may still be ambiguous.
        claim = deadline_evidence(item, source, text)
        if claim:
            fields["deadline_at"] = Evidence(
                claim.value,
                origin,
                loc,
                method + "-detail-projection",
                status.VERIFIED,
                claim.precision,
                quote=text,
                content_sha256=projection_hash,
            )
    return Record(item.external_id, official, item.title, item.categories, official, fields)


def scans_from_bundle(bundle):
    if bundle.get("schema_version") != 1 or not 1 <= len(bundle["records"]) <= 500:
        raise ValueError("Invalid frozen recruitment bundle")
    sources = {}
    for config in bundle["sources"]:
        source = Source(**config)
        if (
            source.id in sources
            or not source.id.startswith("recruit022:")
            or not source.official
            or not source.enabled
        ):
            raise ValueError("Invalid or duplicate bundle publisher")
        sources[source.id] = source
    seen = set()
    scans = []
    for row in bundle["records"]:
        source = sources["recruit022:" + row["source_id"]]
        item = project_record(row, source)
        identity = publisher_identity(item.url)
        if identity in seen:
            raise ValueError("Duplicate official detail identity in bundle")
        seen.add(identity)
        scans.append(
            Scan(
                source,
                Health.PARTIAL,
                timestamp(row["checked_at"]),
                (item,),
                window="one official detail received through a public read-only gateway",
                page_limit=1,
                pages_scanned=0,
                items_seen=1,
                listing_parsed=False,
                truncated=True,
                details_checked=1,
                mode="live_snapshot",
                stages={
                    "observation_method": row["portal"],
                    "direct_chiron_https": False,
                    "saved_projection": "short_public_excerpts",
                    "freshness_at_install_checked": False,
                },
            )
        )
    return scans


def import_snapshot(data_dir):
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Public recruitment import is disabled during freeze")
    raw = snapshot_file().read_bytes()
    if len(raw) > 3_000_000 or hashlib.sha256(raw).hexdigest() != BUNDLE_SHA256:
        raise ValueError("Bundled recruitment observations differ from the pinned digest")
    candidates = scans_from_bundle(json.loads(raw))
    store = OpportunityStore(Path(data_dir))
    with store.db.transaction(write=True) as connection:
        before = connection.execute("SELECT count(*) FROM opportunities").fetchone()[0]
        present = {
            publisher_identity(row[0])
            for row in connection.execute("SELECT canonical_url FROM opportunities")
        }
        existing = 0
        new = []
        for scan in candidates:
            item = scan.records[0]
            if publisher_identity(item.url) in present:
                existing += 1
                continue
            config = connection.execute(
                "SELECT config FROM sources WHERE id=?", (scan.source.id,)
            ).fetchone()
            if config and Source(**json.loads(config[0])) != scan.source:
                raise ChironError(
                    "SOURCE_CONFIG_CHANGED", "An existing publisher has another trust scope"
                )
            new.append(scan)
        store.apply_in_transaction(connection, new)
        after = connection.execute("SELECT count(*) FROM opportunities").fetchone()[0]
        if after != before + len(new):
            raise ValueError("Distinct official records did not reconcile")
    return {
        "mode": "live_snapshot",
        "input_sha256": BUNDLE_SHA256,
        "bundle_records": len(candidates),
        "existing_preserved": existing,
        "inserted": len(new),
        "public_opportunities_before": before,
        "public_opportunities_after": after,
        "network_requests": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        required=True,
        type=Path,
        help="Explicit local CHIRON public database directory",
    )
    args = parser.parse_args()
    print(json.dumps(import_snapshot(args.data_dir), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
