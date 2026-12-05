"""Bounded review excerpts from a publisher detail whose identity was already checked."""

import re
from dataclasses import replace

from ..core import Evidence, EvidenceStatus, digest, json_text
from ..notice_semantics import application_section, common_section

# Headings outside the labelled-field extractor. Only an explicit subject heading
# can later be adjudicated; a footnote or selection description remains context.
HEADING = re.compile(
    r"^(?P<label>(?:이\s*(?:사업|장학금)에\s*)?(?:지원|신청)할\s*수\s*있는\s*(?:사람|학생)"
    r"|누가\s*(?:신청|지원)할\s*수\s*있나요\??|선발\s*기준|자격\s*관련\s*유의사항|각주|단서)"
    r"\s*[:：]\s*(?P<text>.+)$"
)
CONTACT = re.compile(r"[\w.+-]+@[\w.-]+|\b0\d{1,2}[- )]+\d{3,4}[- ]+\d{4}\b|\d{6}[- ]?[1-4]\d{6}")


def candidate(line):
    match = HEADING.fullmatch(line.strip(" \t※○●■□-*"))
    if not match or len(line) > 320 or CONTACT.search(line):
        return None
    review_only = re.match(r"선발|자격\s*관련|각주|단서", match["label"])
    return ("context" if review_only else "required", match["text"])


def capture_excerpts(record, lines, url, sha):
    fields = {
        k: v
        for k, v in record.evidence.items()
        if not (k.startswith("eligibility_excerpt_") and v.url == url)
    }
    scope = None
    count = 0
    for index, line in enumerate(lines):
        if line.table or line.review:
            continue
        wording = line.text
        if (common := common_section(wording)) is not None:
            scope, wording = None, common
        if section := application_section(wording):
            scope, wording = section
        item = candidate(wording)
        # Preserve a connective as context only between two captured audience
        # headings. Nearby text alone cannot certify the scope of a whole rule.
        if wording in {"또는", "혹은", "및", "그리고"} and 0 < index < len(lines) - 1:
            neighbours = (lines[index - 1], lines[index + 1])
            if all(
                not other.table
                and not other.review
                and (clause := candidate(other.text))
                and clause[0] == "required"
                for other in neighbours
            ):
                item = ("context", wording)
        if not item:
            if HEADING.fullmatch(wording.strip(" \t※○●■□-*")):
                fields["eligibility_excerpt_limit_" + digest(url)[:16]] = Evidence(
                    "unavailable_excerpt",
                    url,
                    line.locator[:160],
                    "public-clause-capture",
                    EvidenceStatus.PARTIAL,
                    content_sha256=sha,
                )
            continue
        if count == 6:
            fields["eligibility_excerpt_limit_" + digest(url)[:16]] = Evidence(
                "excerpt_limit",
                url,
                line.locator[:160],
                "public-clause-capture",
                EvidenceStatus.PARTIAL,
                content_sha256=sha,
            )
            break
        key = "eligibility_excerpt_" + digest(json_text([url, line.locator, wording]))[:24]
        fields[key] = Evidence(
            json_text({"role": item[0], "program": scope, "text": item[1]}),
            url,
            line.locator[:160],
            "public-clause-capture",
            EvidenceStatus.PARTIAL,
            quote=wording,
            content_sha256=sha,
        )
        count += 1
    return replace(record, evidence=fields)
