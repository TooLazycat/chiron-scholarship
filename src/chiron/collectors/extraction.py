"""Extract labelled Korean notice fields and retain the document, location and exact excerpt."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta, timezone
from html.parser import HTMLParser
from time import monotonic
from urllib.parse import unquote, urljoin, urlsplit

from ..core import (
    KST,
    ChironError,
    Evidence,
    EvidenceStatus,
    Question,
    Record,
    Requirement,
    Source,
    canonical_url,
    digest,
    json_text,
    public_url,
    timestamp,
)
from ..notice_semantics import (
    application_section,
    common_section,
    condition_rule,
    conjunction,
    scoped_field,
)
from .attachments import AttachmentDocument, DocumentLine

MAX_HTML = 1_000_000
SKIP = {
    "script",
    "style",
    "svg",
    "iframe",
    "noscript",
    "template",
    "footer",
    "nav",
    "aside",
    "button",
    "select",
    "textarea",
    "label",
    "fieldset",
}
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
BREAK = {
    "p",
    "li",
    "tr",
    "dt",
    "dd",
    "div",
    "section",
    "article",
    "main",
    "br",
    "h1",
    "h2",
    "h3",
    "h4",
    "title",
}
HEADING = {"h1", "h2", "h3", "h4", "title"}
TITLE_CLASS = {
    "artcltitle",
    "artcl-title",
    "tit",
    "viewtitle",
    "view-title",
    "view_title",
    "subject",
    "bbs-view-title",
    "board-title",
}
ARTICLE_CLASS = {
    "artclview",
    "artclcn",
    "article-body",
    "articlebody",
    "article-content",
    "view-content",
    "view-cont",
    "view_content",
    "view-con",
    "viewcon",
    "board-content",
    "board_content",
    "boardviewcontent",
    "board-view-content",
    "bbs-view-content",
    "bbs-contents",
    "bbs_contents",
    "view-detail-data",
    "fr-view",
    "se-main-container",
}
IGNORE_CLASS = {
    "pagination",
    "breadcrumb",
    "breadcrumbs",
    "prev-next",
    "prevnext",
    "post-navigation",
    "related-posts",
}
ATTACH_FILE = re.compile(
    r"\.(?:pdf|hwpx?|docx|xlsx|txt|jpe?g|png|gif|webp|tiff?)(?:$|[\s?#)\]])", re.I
)
TRIM = r"[\s※■◆◇□○●◎▷▶★♣☞\-*•ㆍ:：|]"
LABEL_PREFIX = re.compile(r"^(?:(?:\d{1,2}|[가-하])\s*[.)]\s*|[①-⑳]\s*)")
DATE_TOKEN = re.compile(
    r"(?<![\d./])(?:(?P<year>(?:19|20)\d{2})\s*(?:년|[./-])\s*)?"
    r"(?P<month>0?[1-9]|1[0-2])\s*(?:월\s*|[./-]\s*)(?P<day>0?[1-9]|[12]\d|3[01])"
    r"(?![\d:])(?:\s*일|\.)?"
)
DAY_OF_WEEK = r"(?:\s*(?:[\(（]\s*[월화수목금토일](?:요일)?\s*[\)）]|[월화수목금토일]요일))?"
DAY_ONLY = re.compile(
    r"^"
    + DAY_OF_WEEK
    + r"\s*(?:~|～|∼|–|—|부터|-)\s*(\d{1,2})(?:\s*일|\.(?!\d)|(?=\s*[(（][월화수목금토일]))"
)
RANGE = re.compile(r"[~～∼–—]|부터|\s-\s|^\s*-\s*$")
TIME_TOKEN = re.compile(
    r"^\s*" + DAY_OF_WEEK + r"\s*[,，]?\s*(?:[Tt]\s*)?(?:(?P<word>정오|자정)|"
    r"(?:(?P<ampm>오전|오후|AM|PM)\s*)?(?P<hour>\d{1,2})"
    r"(?:(?P<colon>:)\s*(?P<minute>\d{2})(?::(?P<second>\d{2}))?"
    r"|시(?:\s*(?P<kminute>\d{1,2})분)?)"
    r"(?:\s*(?P<tailampm>AM|PM)\b)?)",
    re.I,
)
TZ = re.compile(
    r"(?:[\[(]\s*)?(UTC|GMT|KST|한국\s*표준시|한국\s*시간|대한민국\s*시간|한국시각|서울\s*시간)(?:\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?)?",
    re.I,
)
FOREIGN_TZ = re.compile(
    r"\b(?:EST|PST|PDT|EDT|CST|CDT|CET|CEST|BST|ET|PT)\b|현지\s*시[각간]|미국\s*(?:동부|서부)", re.I
)
OFFSET = re.compile(r"^\s*([+-])(\d{2}):(\d{2})\b")
ROLES = [
    ("notice_state", r"(?:모집|공고|지원|접수|진행)\s*(?:상태|현황)"),
    ("overlap_policy", r"(?:중복\s*(?:수혜|지원|선발|지급))(?:\s*(?:여부|제한|조건))?"),
    ("exception_conditions", r"예외\s*(?:조건|대상|사항)"),
    ("excluded_conditions", r"(?:지원\s*제외|제외\s*대상|지원\s*불가(?:\s*대상)?)"),
    ("preferred_conditions", r"우대\s*(?:사항|조건|요건|자격|대상|자격증)?"),
    ("required_conditions", r"필수\s*(?:조건|요건|자격(?:증)?|사항)"),
    (
        "eligibility",
        r"(?:(?:지원|응시|신청|참가|선발|모집|접수)\s*(?:대\s*상|자격(?:\s*요건)?|요건|조건)|자격\s*요건|대\s*상(?=\s*[:：]))",
    ),
    ("starts_at", r"(?:접수|신청|지원)\s*(?:개시|시작|오픈)(?:일(?:시)?)?"),
    (
        "deadline_at",
        r"(?:(?:(?:원서|온라인|서류|작품|지원서|접수|신청|응모|공모|지원|제출)\s*){0,3}(?:마감(?:일(?:시|자)?)?|기한)|(?:원서\s*)?(?:접수|신청|제출)\s*(?:종료일(?:시)?))",
    ),
    (
        "result_at",
        r"(?:(?:최종|선정|선발|심사|합격자|합격|서류)\s*)*(?:결과\s*)?발표(?:\s*(?:일시|일자|예정일|일|일정))?",
    ),
    (
        "work_window",
        r"(?:(?:프로그램|비교과(?:\s*프로그램)?|행사|교육|사업)\s*)?(?:운영|진행|근무|인턴|활동|실습|연수|교육|사업|행사|연구\s*참여)\s*(?:기간|일시|일정)",
    ),
    (
        "published_at",
        r"(?:작성\s*(?:날짜|일자|일)|게시\s*일(?:자)?|공고\s*게시일|등록\s*일(?:자)?)",
    ),
    ("documents", r"(?:제출|구비)\s*(?:서류|자료)"),
    ("funding_type", r"(?:지원|장학금)\s*(?:유형|종류)"),
    ("support_purpose", r"(?:지원|장학금|사업)\s*(?:목적|용도)"),
    (
        "support_amount",
        r"(?:장학금액|지원금액|장학금\s*금액|장학금\s*지급액|지급\s*금액|지원\s*금액)",
    ),
    ("first_payday", r"(?:첫\s*(?:급여|지급)(?:\s*(?:일|예정일))?)"),
    ("payment_date", r"(?:지급|입금)\s*(?:예정일|예정\s*일자|일자|일시|일)"),
    ("payment_cycle", r"(?:지급|입금)\s*(?:주기|횟수)"),
    ("hourly_wage", r"(?:근로\s*)?(?:시급|시간당\s*(?:단가|급여|근로장학금))"),
    ("work_hours", r"(?:최대\s*)?근로\s*(?:가능\s*)?시간"),
    ("repayment_conditions", r"(?:반환|환수|상환)\s*(?:조건|의무|기준)"),
    ("application_method", r"(?:신청|접수|지원)\s*(?:방법|절차)"),
    ("application_url", r"(?:신청|접수|지원)\s*(?:URL|링크|주소)"),
    ("organizer", r"주최(?:\s*기관)?"),
    ("operator", r"주관(?:\s*기관)?"),
    ("location", r"(?:근무지(?:역)?|활동\s*지역|근무\s*장소|장\s*소)"),
    ("compensation", r"(?:급여|월급|활동비|상금)"),
    ("headcount", r"(?:모집|선발|채용)\s*(?:인원|인수)"),
    ("fee", r"(?:참가비|응시료)"),
    ("selection", r"(?:전형|선발)\s*(?:절차|방법)"),
    (
        "question",
        r"(?:(?:자기소개서|지원서|자소서|서술형)\s*(?:문항|질문)|문항\s*(?=\d))(?:\s*\d+)?",
    ),
    (
        "window",
        r"(?:(?:원서|서류|참가|사전|온라인|작품)\s*)?(?:접수|신청|지원|모집|응모|공모|제출)(?:\s*(?:기간|일정|일시|일자))?",
    ),
]
LABELS = [
    (k, re.compile(r"^(?:" + pattern + r")(?:은|는|이|가)?(?=$|[\s:：\-()\[\]~∼～]|\d)", re.I))
    for k, pattern in ROLES
]
CONDITIONAL = [
    ("until_filled", r"(?:채용|충원|모집\s*인원\s*충족)\s*(?:시|완료\s*시)\s*(?:마감|까지|종료)"),
    ("first_come", r"선착순(?:\s*(?:마감|접수|모집))?|예산\s*소진\s*시"),
    ("rolling", r"상시(?:\s*(?:접수|모집|채용))?|수시\s*(?:접수|모집)"),
]
STATUS = EvidenceStatus


@dataclass(frozen=True, slots=True)
class AttachmentLink:
    url: str
    name: str


@dataclass(frozen=True, slots=True)
class DetailResult:
    record: Record
    identity_confirmed: bool
    parsed: bool
    attachments: tuple[AttachmentLink, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(slots=True)
class _FormTable:
    caption_matches: bool = False
    confirmed: bool = False


@dataclass(slots=True)
class _Tag:
    name: str
    scope: int
    skipped: bool
    heading: bool
    anchor: tuple[str, str, list[str]] | None = None
    in_form: bool = False
    form_table: _FormTable | None = None
    view_header: bool = False
    pending_title: str | None = None

    def visible(self):
        return not self.skipped and (
            not self.in_form or (self.form_table is not None and self.form_table.confirmed)
        )


def _norm(value):
    return " ".join(value.split())


def _key(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    # Ignore layout whitespace and zero-width typography, keep meaning-bearing signs (C++ / C#).
    return re.sub(r"[\s\u200b\ufeff]+", "", text)


def _same_title(value, expected):
    expected_key = _key(expected)
    return bool(expected_key) and any(
        _key(part) == expected_key for part in [value, *re.split(r"\s+[|›»]\s+", value)]
    )


class _Reader(HTMLParser):
    def __init__(self, selector, expected_title):
        super().__init__(convert_charrefs=True)
        if selector and not re.fullmatch(r"[.#]?[A-Za-z_][-\w]{0,79}", selector):
            raise ChironError(
                "DETAIL_SELECTOR_INVALID", "Only a simple tag, class or ID is accepted"
            )
        self.selector = selector
        self.expected_title = expected_title
        self.document_titles = []
        self.headings = []
        self.stack = [_Tag("", 0, False, False)]
        self.lines = []
        self.titles = []
        self.links = []
        self.fragments = []
        self.line_no = 1
        self.scope = 0
        self.regions = defaultdict(int)
        self.elements = 0
        self.deadline = monotonic() + 3

    def _flush(self):
        text = _norm("".join(self.fragments))
        if text:
            self.lines.append((self.scope, DocumentLine(f"HTML line {self.line_no}", text)))
        self.fragments = []

    def _rank(self, tag, attrs, classes):
        if self.selector:
            match = (
                self.selector == tag
                or self.selector == "#" + (attrs.get("id") or "")
                or any(self.selector == "." + value for value in classes)
            )
            return 4 if match else 0
        if classes & ARTICLE_CLASS or (attrs.get("id") or "").casefold() in ARTICLE_CLASS:
            return 3
        if tag == "article":
            return 2
        return int(tag == "main")

    def handle_starttag(self, tag, attrs):
        self.elements += 1
        if self.elements > 36_000 or (self.elements % 128 == 0 and monotonic() > self.deadline):
            raise ChironError("DETAIL_PARSE_FAILED", "Detail HTML exceeds its processing limit")
        parent = self.stack[-1]
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").casefold().split())
        skipped = (
            parent.skipped
            or tag in SKIP
            or bool(classes & IGNORE_CLASS)
            or "hidden" in attrs
            or attrs.get("aria-hidden") == "true"
            or bool(
                re.search(
                    r"display\s*:\s*none|visibility\s*:\s*hidden", attrs.get("style") or "", re.I
                )
            )
        )
        in_form = parent.in_form or tag == "form"
        table = parent.form_table
        if tag == "form":
            table = None
        elif in_form and tag == "table":
            table = _FormTable()
        form_readable = not in_form or (table is not None and table.confirmed)
        rank = self._rank(tag, attrs, classes) if form_readable else 0
        scope = max(parent.scope, rank) if form_readable else 0
        if not skipped and rank >= 2 and parent.pending_title:
            # A free-standing "view-thead" elsewhere on the page is not the article header.
            self.titles.append(parent.pending_title)
            self.headings.append(parent.pending_title)
            parent.pending_title = None
        if not skipped and scope > parent.scope:
            self.regions[scope] += 1
        heading = (
            tag in HEADING or bool(classes & TITLE_CLASS) or (tag == "p" and parent.view_header)
        )
        # A form can wrap a public read-only notice. Until its caption and header both
        # identify the requested article, only collect these two candidate labels.
        form_label = in_form and table is not None and (tag == "caption" or tag == "th")
        if (
            not skipped
            and form_readable
            and tag == "meta"
            and (attrs.get("property") or "").casefold() == "og:title"
        ):
            self.titles.append(attrs.get("content") or "")
        if tag in BREAK or scope != parent.scope or heading:
            self._flush()
        elif tag in {"td", "th"} and self.fragments:
            self.fragments.append(" ")
        anchor = None
        if not skipped and (form_label or (form_readable and (tag == "a" or heading))):
            label = attrs.get("download") or attrs.get("title") or ""
            anchor = ((attrs.get("href") or "") if tag == "a" else "", label, [])
        if tag not in VOID:
            if len(self.stack) > 160:
                raise ChironError("DETAIL_PARSE_FAILED", "Detail HTML exceeds nesting limit")
            self.stack.append(
                _Tag(tag, scope, skipped, heading, anchor, in_form, table, "view-thead" in classes)
            )

    def _form_title(self, node, index, label):
        table = node.form_table
        if node.name == "caption":
            suffix = re.search(r"(?:에\s*대한|의)\s*상세\s*(?:정보|내용)\s*$", label)
            table.caption_matches = bool(
                suffix and _key(label[: suffix.start()]) == _key(self.expected_title)
            )
        elif (
            node.name == "th" and table.caption_matches and _key(label) == _key(self.expected_title)
        ):
            table.confirmed = True
            self.titles.append(label)
            self.headings.append(label)
            if not self.selector:
                self.regions[3] += 1
                for ancestor in self.stack[:index]:
                    if ancestor.form_table is table:
                        ancestor.scope = 3

    def _finish_label(self, node, index):
        if not node.anchor or node.skipped:
            return
        href, fallback, parts = node.anchor
        label = _norm("".join(parts)) or fallback
        if node.in_form and node.form_table is not None and not node.form_table.confirmed:
            self._form_title(node, index, label)
        elif node.heading and label and node.visible():
            if node.name == "p" and index >= 2 and self.stack[index - 1].view_header:
                container = self.stack[index - 2]
                # Several paragraphs in one header do not offer a unique title.
                container.pending_title = label if container.pending_title is None else ""
            else:
                self.titles.append(label)
                if node.name == "title":
                    self.document_titles.append(label)
                else:
                    self.headings.append(label)
        if node.visible() and node.name == "a" and href:
            self.links.append((node.scope, href, label, fallback))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].name == tag:
                if (
                    tag in BREAK
                    or self.stack[i].heading
                    or self.stack[i].scope != self.stack[i - 1].scope
                ):
                    self._flush()
                for index in range(i, len(self.stack)):
                    self._finish_label(self.stack[index], index)
                del self.stack[i:]
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        state = self.stack[-1]
        if state.skipped:
            return
        if state.visible():
            if not self.fragments:
                self.line_no = self.getpos()[0]
                self.scope = state.scope
            self.fragments.append(data)
        for tag in reversed(self.stack):
            if tag.anchor is not None and (
                state.visible()
                or (state.form_table is not None and tag.form_table is state.form_table)
            ):
                tag.anchor[2].append(data)

    def finish(self):
        self.close()
        self.handle_endtag("html")
        self._flush()


def _confirmed_title(reader, expected):
    for value in reader.titles:
        if _same_title(value, expected):
            return value
    # For a board that prepends a category in the heading, require a second,
    # separately published title component as well as the checked response URL.
    expected_key = _key(expected)
    breadcrumb = any(
        _key(title.split(" - ", 1)[0]) == expected_key and " - " in title
        for title in reader.document_titles
    )
    if breadcrumb:
        for heading in reader.headings:
            category = re.fullmatch(r"\[([^\[\]]{1,24})\]\s*(.+)", heading)
            if (
                category
                and _key(category[2]) == expected_key
                and not re.search(r"취소|철회|정정|수정|연장|종료|마감", category[1])
            ):
                return heading
    return None


def _label(line):
    text = re.sub("^" + TRIM + "+", "", line).strip()
    text = LABEL_PREFIX.sub("", text)
    text = re.sub(r"^[ㅇᄋ](?=\s|[（(])\s*", "", text)
    text = re.sub(r"^[oO]\s+(?=[가-힣])", "", text)
    # Korean administrative PDFs often enclose the field name itself in parentheses.
    bracket = re.match(r"^[（(]([^()（）]{1,32})[)）]\s*[:：]?\s*", text)
    if bracket:
        for field, pattern in LABELS:
            if pattern.fullmatch(bracket[1].strip()):
                return field, text[bracket.end() :]
    for field, pattern in LABELS:
        if m := pattern.match(text):
            return field, text[m.end() :].lstrip(" \t:：-~～∼")
    return None, text


def _calendar_text(text):
    # Repair visibly spaced year digits in date positions while storing the original string.
    return re.sub(
        r"(?<![\d.])(?:2[ \t]+0[ \t]*\d[ \t]*\d|20[ \t]*\d[ \t]+\d|20[ \t]+\d{2})"
        r"(?=\s*(?:년|[./-])\s*(?:0?[1-9]|1[0-2])\b)",
        lambda match: "".join(match[0].split()),
        unicodedata.normalize("NFKC", text),
    )


def _event_date(s, year):
    try:
        return date(int(s["year"] or year), int(s["month"]), int(s["day"]))
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True, slots=True)
class _Moment:
    value: str
    precision: str
    inferred: bool


def _moment(day, rest, inferred):
    if not day:
        return None
    partial = _Moment(day.isoformat(), "date", inferred)
    t = TIME_TOKEN.match(rest)
    if not t:
        return partial
    uncertain = _Moment(day.isoformat(), "date", True)
    if t["word"] == "자정" or FOREIGN_TZ.search(rest):
        return uncertain
    if t["word"] == "정오":
        h, m, s = 12, 0, 0
    else:
        h, m, s = int(t["hour"]), int(t["minute"] or t["kminute"] or 0), int(t["second"] or 0)
        am = t["ampm"] or t["tailampm"]
        if am:
            if not 1 <= h <= 12:
                return uncertain
            h = h % 12 + (12 if am.casefold() in {"pm", "오후"} else 0)
        elif not t["colon"] and 1 <= h <= 12:
            return uncertain
    if h > 24 or m >= 60 or s >= 60 or (h == 24 and (m or s)):
        return uncertain
    zone = KST
    tail = rest[t.end() :]
    z = TZ.search(tail)
    offset = OFFSET.match(tail)
    if z or offset:
        if z and z[1].upper() not in {"UTC", "GMT"}:
            if z[2]:
                return uncertain
        else:
            sign, hh, mm = (z[2], z[3], z[4]) if z else offset.groups()
            if int(hh or 0) > 14 or int(mm or 0) > 59:
                return uncertain
            delta = timedelta(hours=int(hh or 0), minutes=int(mm or 0))
            zone = timezone(-delta if sign == "-" else delta)
    elif re.match(r"^\s*Z\b", tail, re.I):
        zone = UTC
    moment = datetime(day.year, day.month, day.day, h % 24, m, s, tzinfo=zone)
    if h == 24:
        moment += timedelta(days=1)
    return _Moment(timestamp(moment.isoformat()), "datetime", inferred)


def _dates(text, reference):
    matches = list(DATE_TOKEN.finditer(text))
    if not matches:
        return [], False
    refyear = reference.year if reference else None
    explicit = next((int(m["year"]) for m in matches if m["year"]), None)
    output = []
    previous = None
    between = [text[a.end() : b.start()] for a, b in zip(matches, matches[1:], strict=False)]
    is_range = len(matches) == 2 and bool(RANGE.search(between[0]))
    for i, m in enumerate(matches):
        target_year = int(m["year"]) if m["year"] else (explicit if is_range else None) or refyear
        if is_range and not m["year"] and target_year:
            if i == 1 and previous and int(m["month"]) < previous.month:
                target_year = previous.year + 1
            if i == 0 and matches[1]["year"] and int(m["month"]) > int(matches[1]["month"]):
                target_year -= 1
        if (
            not m["year"]
            and not explicit
            and reference
            and reference.month >= 11
            and int(m["month"]) <= 2
        ):
            target_year = reference.year + 1
        day = _event_date(m, target_year)
        stop = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        output.append(
            _moment(day, text[m.end() : stop], not m["year"] and not (is_range and explicit))
        )
        previous = day
    if len(matches) == 1 and previous:
        rest = text[matches[0].end() :]
        first_clock = TIME_TOKEN.match(rest)
        if first_clock:
            remainder = rest[first_clock.end() :]
            sep = re.match(r"^\s*(?:[~～∼–—-]|부터)\s*", remainder)
            if sep and TIME_TOKEN.match(remainder[sep.end() :]):
                end = _moment(previous, remainder[sep.end() :], not bool(matches[0]["year"]))
                if (
                    output[0]
                    and end
                    and end.precision == "datetime"
                    and end.value >= output[0].value
                ):
                    return [output[0], end], True
                return [], False
        if second := DAY_ONLY.match(rest):
            try:
                last = previous.replace(day=int(second[1]))
            except ValueError:
                last = None
            if last and last >= previous:
                output.append(_moment(last, rest[second.end() :], not bool(matches[0]["year"])))
                is_range = True
    return output, is_range


@dataclass(frozen=True, slots=True)
class _Claim:
    field: str
    evidence: Evidence
    revision: str = ""


@dataclass(frozen=True, slots=True)
class _Label:
    role: str
    raw: str
    line: DocumentLine
    scope: str | None


SCOPED = re.compile(
    r"(?:\d+\s*차|[1-9]\s*단계|일반\s*전형|특별\s*전형|전형별|[가나다]군|[가-힣A-Za-z]{1,12}\s*(?:전형|부문|트랙|캠퍼스)|(?:내국인|외국인|학부생|대학원생|개인|단체)\s*(?:전형|접수|신청)|[AB]\s*전형)"
)
APPLICATION = re.compile(r"모집|응모|공모|접수|신청|제출|마감|원서|전형")
SUBMISSION_END = re.compile(
    r"까지\s*(?:(?:온라인|원서|방문|이메일)\s*)?(?:접수|제출|신청)"
    r"(?:합니다|(?:[을를]\s*)?받습니다|해\s*주세요|하여\s*주십시오|하시기\s*바랍니다|하세요|(?=$|[\s.!]))"
)
SECONDARY_DEADLINE = re.compile(
    r"취소|철회|환불|이의|정정|보완|보충|문의|의견|민원|결과\s*보고|참가\s*불가|"
    r"(?:접수|신청|제출)[을를]?\s*(?:하지\s*않|받지\s*않|할\s*수\s*없|불가|금지|종료\s*후)"
)
PRECEDES_END = re.compile(r"^\s*(?:[~～∼–—]|부터)|[~～∼–—]\s*(?:선착순|채용|소진|상시|충원)")


def _labelled(lines):
    # Distinct labelled fields can share a table row or one paragraph. Only split when
    # the next phrase actually starts a field. A slash inside a calendar date is retained.
    cells = []
    boundary = re.compile(
        r"\s+[|/]\s+|[;；]\s*|\s+(?=(?:(?:접수|신청|응모)\s*(?:기간|시작|마감(?:일)?)|결과\s*발표(?:일)?|(?:활동|근무|운영|진행|교육)\s*(?:기간|일시|일정))\s*[:：])"
    )
    marker = re.compile(
        r"\s+(?=(?:[1-9]\d?|[가-하])[.)]\s*(?:(?:접수|신청|응모)\s*(?:기간|대상|방법|마감)"
        r"|(?:지원|모집)\s*(?:조건|대상|자격|기간)|대\s*상)"
        r"\s*(?:[:：]|및\s*방법))"
    )
    for line in lines:
        for fragment in marker.split(line.text):
            if common_section(fragment) is not None or (
                (section := application_section(fragment)) and section[1]
            ):
                cells.append(DocumentLine(line.locator, fragment))
                continue
            parts = boundary.split(fragment)
            if len(parts) > 1 and all(_label(part)[0] for part in parts[1:]):
                cells.extend(DocumentLine(line.locator, part) for part in parts if part)
            else:
                cells.append(DocumentLine(line.locator, fragment))
    lines = cells
    labelled = []
    scope = None
    i = 0
    while i < len(lines):
        current = lines[i]
        i += 1
        statement = current.text
        if (common := common_section(statement)) is not None:
            scope, statement = None, common
        if section := application_section(statement):
            scope, statement = section
            if not statement and not DATE_TOKEN.search(_calendar_text(current.text)):
                continue
        role, raw = _label(statement)
        shared_window = re.match(
            r"^(?:공고|모집)\s*(?:및|[와·ㆍ/])\s*(?:원서\s*)?(?:접수|신청)\s*기간\s*[:：]?\s*",
            statement,
        )
        if shared_window:
            role, raw = "window", statement[shared_window.end() :]
        elif re.match(r"^지원\s*기간\s*[:：]", statement) and not re.search(
            r"(?:접수|신청|응시)", raw
        ):
            role = "support_window"
        scoped = SCOPED.search(statement)
        if scoped and (APPLICATION.search(statement) or len(statement) <= 35):
            scope = scope or scoped[0]
        elif role and (common := common_section(raw)) is not None:
            scope, raw = None, common
        if role == "window" and re.fullmatch(r"및\s*방법[.!]?", raw):
            continue
        if (
            not role
            and DATE_TOKEN.search(_calendar_text(raw))
            and SUBMISSION_END.search(raw)
            and not SECONDARY_DEADLINE.search(raw)
        ):
            role = "deadline_at"
        if not role and re.fullmatch(r"(?:채용\s*시\s*마감|선착순\s*마감|상시\s*모집)[.!]?", raw):
            role = "window"
        if scope and not role and DATE_TOKEN.search(_calendar_text(current.text)):
            role, raw = "application_schedule", current.text
        if not role:
            continue
        if role in {"window", "deadline_at", "starts_at"} and not DATE_TOKEN.search(
            _calendar_text(raw)
        ):
            # A column header may precede several independent deadlines. Keep all dated
            # rows together until an explicit field boundary, without inventing a common date.
            dated = []
            j = i
            while (
                j < len(lines)
                and len(dated) < 12
                and not _label(lines[j].text)[0]
                and not application_section(lines[j].text)
                and DATE_TOKEN.search(_calendar_text(lines[j].text))
            ):
                dated.append(lines[j])
                j += 1
            if len(dated) > 1:
                for part in dated:
                    first = DATE_TOKEN.search(_calendar_text(part.text))
                    title = _calendar_text(part.text)[: first.start()].strip(" \t:：-")
                    labelled.append(_Label("application_schedule", part.text, part, title or scope))
                i = j
                continue
        parts = [raw] if raw else []
        note = [current.text]
        multi = role in {
            "eligibility",
            "required_conditions",
            "excluded_conditions",
            "exception_conditions",
            "preferred_conditions",
            "documents",
        }
        while i < len(lines) and (not parts or multi) and not _label(lines[i].text)[0]:
            if application_section(lines[i].text) or common_section(lines[i].text) is not None:
                break
            if parts and SCOPED.search(lines[i].text) and DATE_TOKEN.search(lines[i].text):
                break
            note.append(lines[i].text)
            parts.append(lines[i].text)
            i += 1
            if len(parts) == 16:
                # Mark the captured fragment so an incomplete list never becomes a closed predicate.
                if i < len(lines) and not _label(lines[i].text)[0]:
                    parts.append("…")
                break
        labelled.append(
            _Label(role, " ".join(parts), DocumentLine(current.locator, " ".join(note)), scope)
        )
    return labelled


def _claims(record, lines, *, url, owned, content_hash, method, reference):
    labelled = _labelled(lines)
    if reference is None:
        prior = record.evidence.get("published_at")
        if prior and prior.status == STATUS.VERIFIED:
            reference = date.fromisoformat(prior.value[:10])
        for label in labelled:
            if (
                label.role == "published_at"
                and (m := DATE_TOKEN.search(_calendar_text(label.raw)))
                and m["year"]
            ):
                reference = _event_date(m, None)
                break
    claims = []
    for label in labelled:
        role, raw, line, active_scope = label.role, label.raw, label.line, label.scope
        if not raw:
            continue
        raw = _calendar_text(raw)
        normal_status = STATUS.VERIFIED if owned else STATUS.PARTIAL
        revision = ""
        if role in {"deadline_at", "starts_at", "window", "application_schedule"}:
            # Only an explicit before/after clause establishes which date was superseded.
            if changed := re.search(r"(?:변경|정정|연장)\s*후\s*[:：)]?", raw):
                raw = raw[changed.end() :]
                revision = "new"
            elif re.search(r"(?:변경|정정|연장)\s*전|종전|당초", raw):
                revision = "old"

        def add(
            field,
            value,
            *,
            precision=None,
            uncertain=False,
            quote=None,
            line=line,
            normal_status=normal_status,
            revision=revision,
            scope=active_scope,
        ):
            if not value:
                return
            limited = len(value) > 1000 or len(line.text) > 1000
            if scope and field in {
                "starts_at",
                "deadline_at",
                "deadline_mode",
                "eligibility",
                "required_conditions",
                "preferred_conditions",
                "required_rule",
            }:
                encoded = json_text(
                    {"scope": scope, "field": field, "value": value, "precision": precision}
                )
                if len(encoded) > 1000:
                    return
                field, value, precision = scoped_field(scope, field), encoded, None
            evidence = Evidence(
                value[:1000],
                url,
                line.locator[:160],
                method
                + (
                    "-source-zone"
                    if TZ.search(line.text)
                    or OFFSET.search(line.text)
                    or re.search(r"(?:[+-]\d{2}:\d{2}|Z)\s*$", line.text)
                    else "-KST"
                )
                if precision == "datetime"
                else method,
                STATUS.PARTIAL if uncertain or limited else normal_status,
                precision,
                quote=(quote or line.text)[:1000],
                content_sha256=content_hash,
            )
            claims.append(_Claim(field, evidence, revision))

        def add_date(field, moment):
            if moment is not None:
                add(field, moment.value, precision=moment.precision, uncertain=moment.inferred)

        if role == "notice_state":
            status = re.fullmatch(
                r"(?:(?:공고|모집|접수|신청|지원|채용)\s*)?(철회|취소|종료|마감|접수\s*중|진행\s*중|모집\s*중)(?:\s*완료)?[.!]?",
                raw,
            )
            if status:
                value = status[1]
                reasons = {
                    "철회": "withdrawn",
                    "취소": "cancelled",
                    "종료": "ended",
                    "마감": "ended",
                }
                add("opportunity_status", "closed" if value in reasons else "open")
                if value in reasons:
                    add("closure_reason", reasons[value])
            continue
        if role in {
            "window",
            "application_schedule",
            "deadline_at",
            "starts_at",
            "work_window",
            "support_window",
            "result_at",
            "published_at",
            "payment_date",
            "first_payday",
        }:
            moments, is_range = _dates(raw, reference)
            if active_scope and role in {
                "window",
                "deadline_at",
                "starts_at",
                "application_schedule",
            }:
                add("application_schedule", line.text)
            if role in {"window", "deadline_at", "application_schedule"}:
                for kind, pattern in CONDITIONAL:
                    if re.search(pattern, raw):
                        add("deadline_mode", kind)
                        break
            if not moments:
                continue
            if role in {"window", "application_schedule"} and is_range:
                add_date("starts_at", moments[0])
                add_date("deadline_at", moments[-1])
            elif role == "window" and len(moments) == 1:
                statement = _calendar_text(line.text)
                match = DATE_TOKEN.search(statement)
                before, after = statement[: match.start()], statement[match.end() :]
                clock = TIME_TOKEN.match(after)
                tail = after[clock.end() :] if clock else after
                if PRECEDES_END.search(tail) or re.search(r"부터", tail):
                    add_date("starts_at", moments[0])
                elif re.search(r"하루(?:만|간|동안)?|당일만|1일간", tail):
                    add_date("starts_at", moments[0])
                    add_date("deadline_at", moments[0])
                elif re.search(r"[~～∼–—]\s*$", before) or re.match(
                    r"^" + DAY_OF_WEEK + r"\s*(?:까지|마감)", tail
                ):
                    add_date("deadline_at", moments[0])
            elif role == "support_window" and is_range:
                add_date("support_starts_at", moments[0])
                add_date("support_ends_at", moments[-1])
            elif role == "work_window" and is_range:
                add_date("activity_starts_at", moments[0])
                add_date("activity_ends_at", moments[-1])
            elif role in {
                "published_at",
                "result_at",
                "starts_at",
                "deadline_at",
                "payment_date",
                "first_payday",
            }:
                if role == "deadline_at" and is_range:
                    add_date(role, moments[-1])
                else:
                    for moment in moments:
                        add_date(role, moment)
            continue
        if role == "eligibility":
            # A term-wide cohort can precede a clipped or parenthesized track note in one cell.
            cohort = re.match(
                r"^(20\d{2})\s*학년도\s*([12])\s*학기\s+(재학생|휴학생|대학생)\s*전체"
                r"(?=\s*(?:\.{3}|\((?=[^)]*(?:선착순|예비\s*신청|마감))))",
                raw,
            )
            if cohort:
                add(role, f"{cohort[1]}학년도 {cohort[2]}학기 {cohort[3]} 전체", uncertain=True)
                continue
        add(role, raw)
        if role == "support_amount" and re.match(r"^\s*장학금\s*(?:금액|액)", line.text):
            add("compensation", raw)
    return claims


_ENROLLMENT = {"재학생": "enrolled", "휴학생": "leave", "졸업생": "graduated"}


def _conditions(raw):
    value = re.sub(r"^(?:대학(?:교)?\s*)?", "", raw).strip().rstrip(".")
    value = re.sub(r"(?:에\s*한함|만\s*(?:신청|지원)?\s*(?:가능)?)$", "", value).strip()
    tokens = re.split(
        r"\s*(\s또는\s|\s혹은\s|\s및\s|\s그리고\s|\sOR\s|\sAND\s|/)\s*", value, flags=re.I
    )
    checks = []
    for part in tokens[::2]:
        part = part.strip()
        if part in _ENROLLMENT:
            checks.append(Requirement("enrollment", _ENROLLMENT[part]))
        elif match := re.fullmatch(
            r"(?:자격증\s*[:：]?\s*)?([a-zA-Z][\w+.-]{1,29}|[가-힣]{2,15}(?:기사|기능사))\s*(?:자격증\s*)?(?:보유(?:자)?|소지(?:자)?|필수)",
            part,
        ):
            checks.append(Requirement("skill", match[1]))
        else:
            return None, ()
    operators = {v.strip().casefold() for v in tokens[1::2]}
    if not operators or operators <= {"및", "그리고", "and"}:
        return "all", tuple(checks)
    if operators <= {"또는", "혹은", "or", "/"}:
        return "any", tuple(checks)
    return None, ()


def _same_day(date_ev, timed_ev):
    if date_ev.precision != "date" or timed_ev.precision != "datetime":
        return False
    # Only refine a date from a visibly identical day, including the usual Korean time zone.
    return (
        datetime.fromisoformat(timed_ev.value).astimezone(KST).date().isoformat() == date_ev.value
    )


def _priority(e):
    return {STATUS.VERIFIED: 3, STATUS.CONFLICT: 2, STATUS.PARTIAL: 1, STATUS.UNVERIFIED: 0}.get(
        e.status, 0
    )


def _apply(record, claims):
    fields = dict(record.evidence)
    grouped = defaultdict(list)
    warnings = []
    questions = list(record.questions)
    requirements = record.requirements
    complete = record.requirements_complete
    for claim in claims:
        grouped[claim.field].append(claim)
    for key, items in grouped.items():
        if key == "question":
            for item in items:
                ev = item.evidence
                if ev.status != STATUS.VERIFIED:
                    continue
                prompt = ev.value.strip()
                if len(prompt) < 6 or not re.search(
                    r"\?|서술|기술|작성|설명|적어|말해|주세요", prompt
                ):
                    continue
                cap = re.search(
                    r"(?:\(|\[)?\s*(?:(공백\s*(?:제외|포함))\s*)?([1-9]\d{0,3})\s*(자|바이트|bytes?)\s*(?:이내|이하|미만)?",
                    prompt,
                    re.I,
                )
                if cap and (
                    "미만" in cap[0]
                    or cap[3].lower() != "자"
                    and not re.search(r"utf[- ]?8", prompt, re.I)
                ):
                    cap = None
                unit = None
                if cap:
                    unit = (
                        "utf8_bytes"
                        if cap[3].lower() != "자"
                        else "no_spaces"
                        if cap[1] and "제외" in cap[1]
                        else "characters"
                    )
                question_id = "q-" + digest(prompt)[:16]
                if all(q.id != question_id for q in questions):
                    questions.append(
                        Question(
                            question_id,
                            prompt,
                            int(cap[2]) if cap else None,
                            unit,
                            "official",
                            ev.url,
                        )
                    )
            continue
        if any(item.revision == "new" for item in items):
            items = [item for item in items if item.revision != "old"]
        elif all(item.revision == "old" for item in items):
            warnings.append("SUPERSEDED_VALUE_ONLY")
            continue
        choices = [item.evidence for item in items]
        if key in {
            "eligibility",
            "required_conditions",
            "preferred_conditions",
            "excluded_conditions",
            "exception_conditions",
            "documents",
            "application_schedule",
        }:
            values = list(dict.fromkeys(item.value for item in choices))
            if len(values) > 1:
                joined = "\n".join(values)
                choices = [
                    replace(
                        choices[0],
                        value=joined[:1000],
                        quote="\n".join(dict.fromkeys(item.quote for item in choices))[:1000],
                        status=STATUS.PARTIAL if len(joined) > 1000 else choices[0].status,
                    )
                ]
        if key in fields and not any(item.revision == "new" for item in items):
            old = fields[key]
            # Preserve prior high-quality observations and detect incompatible evidence from
            # a referenced attachment versus the notice. Do not treat a weaker index as authority.
            if old.status == STATUS.VERIFIED or (old.url != choices[0].url and old.quote):
                choices.insert(0, old)
        unique = {}
        for item in choices:
            if item.value not in unique or _priority(item) > _priority(unique[item.value]):
                unique[item.value] = item
        candidates = [
            ev
            for ev in unique.values()
            if not any(
                _same_day(ev, other) and _priority(other) >= _priority(ev)
                for other in unique.values()
            )
        ]
        candidates.sort(key=_priority, reverse=True)
        winner = candidates[0]
        if len(candidates) > 1:
            fields[key] = replace(winner, status=STATUS.CONFLICT)
            for i, other in enumerate(candidates[1:5], 2):
                fields[f"{key}_alternative_{i}"] = other
            warnings.append("EVIDENCE_CONFLICT")
        else:
            fields[key] = winner
    for field in ("deadline_at", "starts_at", "deadline_mode"):
        prior = fields.get(field)
        if (
            field not in grouped
            and prior
            and fields.get("application_schedule")
            and fields["application_schedule"].status == STATUS.VERIFIED
            and any(
                name.startswith("application_scope_")
                and name.endswith(f"_{field}")
                and candidate.evidence.url == prior.url
                and candidate.evidence.method.startswith("detail-")
                for name, candidates in grouped.items()
                for candidate in candidates
            )
        ):
            fields.pop(field)
            for name in tuple(fields):
                if name.startswith(f"{field}_alternative_"):
                    fields.pop(name)
    condition = fields.get("eligibility") or fields.get("required_conditions")
    if condition and (
        {"eligibility", "required_conditions", "excluded_conditions"} & grouped.keys()
    ):
        if "eligibility" not in fields:
            fields["eligibility"] = condition
        combined = condition.value
        if "required_conditions" in fields and fields["required_conditions"] != condition:
            combined += " 및 " + fields["required_conditions"].value
        op, recognized = _conditions(combined)
        mandatory = fields.get("required_conditions")
        mandatory_trusted = not mandatory or mandatory.status == STATUS.VERIFIED
        requirements = recognized if op == "all" and mandatory_trusted else ()
        # A labelled condition alone cannot certify that the notice and all attachments list
        # every exclusion. Preserve its logic for review and only reject on explicit conjunctions.
        complete = False
        if op and condition.status != STATUS.CONFLICT:
            logic = json_text(
                {
                    "operator": op,
                    "conditions": [{"kind": c.kind, "value": c.value} for c in recognized],
                }
            )
            if len(logic) <= 1000:
                fields["eligibility_logic"] = replace(condition, value=logic)
        else:
            fields.pop("eligibility_logic", None)
        mandatory_fields = [condition]
        if mandatory and mandatory != condition:
            mandatory_fields.append(mandatory)
        rules = [condition_rule(item.value) for item in mandatory_fields]
        if excluded := fields.get("excluded_conditions"):
            mandatory_fields.append(excluded)
            rules.append({"operator": "not", "conditions": [condition_rule(excluded.value)]})
        tree = json_text(conjunction(rules))
        if (
            len(tree) <= 1000
            and all(item.status == STATUS.VERIFIED for item in mandatory_fields)
            and len({(item.url, item.content_sha256) for item in mandatory_fields}) == 1
        ):
            quote = "\n".join(dict.fromkeys(item.quote for item in mandatory_fields if item.quote))
            if quote and len(quote) <= 1000:
                fields["required_rule"] = replace(condition, value=tree, quote=quote)
        else:
            fields.pop("required_rule", None)
    return replace(
        record,
        evidence=fields,
        requirements=requirements,
        requirements_complete=complete,
        questions=tuple(questions),
    ), tuple(dict.fromkeys(warnings))


def _attachment_links(reader, record_url, rank):
    links = {}
    for scope, raw, name, fallback in reader.links:
        if scope < rank or not name and not fallback or raw.startswith("#"):
            continue
        try:
            address = public_url(urljoin(record_url, raw), https_only=True)
        except (ValueError, UnicodeError):
            continue
        path = unquote(urlsplit(address).path)
        if not (
            ATTACH_FILE.search(path)
            or ATTACH_FILE.search(name)
            or ATTACH_FILE.search(fallback)
            or (("첨부" in name or "다운로드" in name) and re.search(r"down|file", path, re.I))
        ):
            continue
        label = next(
            (v for v in (fallback, name, path.rsplit("/", 1)[-1]) if ATTACH_FILE.search(v)),
            name or fallback,
        )
        links.setdefault(address, AttachmentLink(address, label[:200]))
    return tuple(links.values())[:30]


def extract_detail(
    record: Record,
    body: str | bytes,
    *,
    source: Source,
    page_url: str | None = None,
    content_type: str = "text/html",
    reference_date: date | None = None,
    body_selector: str | None = None,
) -> DetailResult:
    """Verify listing/detail identity before populating fields. Dates without a clock stay dates."""
    url = page_url or record.url
    if canonical_url(url) not in {
        canonical_url(record.url),
        canonical_url(record.official_url or record.url),
    }:
        return DetailResult(record, False, False, warnings=("DETAIL_IDENTITY_MISMATCH",))
    mime = content_type.lower().split(";", 1)[0].strip()
    raw = body if isinstance(body, bytes) else body.encode("utf-8")
    if len(raw) > MAX_HTML:
        return DetailResult(record, False, False, warnings=("BODY_TOO_LARGE",))
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return DetailResult(record, False, False, warnings=("DETAIL_ENCODING_UNSUPPORTED",))
    if "\x00" in text:
        return DetailResult(record, False, False, warnings=("INVALID_RESPONSE",))
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    if mime in {"text/html", "application/xhtml+xml"}:
        reader = _Reader(body_selector, record.title)
        reader.feed(text)
        reader.finish()
        matched_title = _confirmed_title(reader, record.title)
        if not matched_title:
            return DetailResult(record, False, False, warnings=("DETAIL_IDENTITY_UNCONFIRMED",))
        rank = 4 if body_selector else max((r for r, _ in reader.lines), default=0)
        if reader.regions[rank] > 1:
            return DetailResult(record, False, False, warnings=("DETAIL_BODY_AMBIGUOUS",))
        title_keys = {_key(title) for title in reader.titles}
        lines = [
            line for r, line in reader.lines if r == rank and _key(line.text) not in title_keys
        ]
        links = _attachment_links(reader, url, rank)
    elif mime == "text/plain":
        extracted = [
            DocumentLine(f"text line {n}", _norm(t))
            for n, t in enumerate(text.splitlines(), 1)
            if t.strip()
        ]
        if not extracted or not _same_title(extracted[0].text, record.title):
            return DetailResult(record, False, False, warnings=("DETAIL_IDENTITY_UNCONFIRMED",))
        matched_title = extracted[0].text
        lines, links = extracted[1:], ()
    else:
        return DetailResult(record, False, False, warnings=("DETAIL_TYPE_UNSUPPORTED",))
    if any(len(line.text) > 24_000 for line in lines):
        return DetailResult(record, True, False, warnings=("DETAIL_TEXT_LIMIT",))
    if not lines:
        return DetailResult(record, True, False, warnings=("DETAIL_BODY_MISSING",))
    owned = source.owns(url)
    sha = digest(raw)
    claims = _claims(
        record,
        lines,
        url=url,
        owned=owned,
        content_hash=sha,
        method="detail-labelled-text",
        reference=reference_date,
    )
    fields = dict(record.evidence)
    fields["title"] = Evidence(
        record.title,
        url,
        "detail title",
        "listing-detail-title-match",
        STATUS.VERIFIED if owned else STATUS.PARTIAL,
        quote=matched_title[:1000],
        content_sha256=sha,
    )
    for index, link in enumerate(links, 1):
        if len(link.url) <= 1000:
            fields[f"attachment_{index}"] = Evidence(
                link.url,
                url,
                "detail attachment link",
                "visible-link",
                STATUS.VERIFIED if owned else STATUS.PARTIAL,
                quote=link.name,
                content_sha256=sha,
            )
    updated, warnings = _apply(replace(record, evidence=fields), claims)
    return DetailResult(updated, True, True, links, warnings)


def extract_attachment(
    record: Record,
    document: AttachmentDocument,
    *,
    url: str,
    source: Source,
    reference_date: date | None = None,
) -> DetailResult:
    """An attachment inherits its connection to a notice only through an observed detail link."""
    observed = [
        v for k, v in record.evidence.items() if k.startswith("attachment_") and v.value == url
    ]
    if not observed or not document.lines:
        return DetailResult(record, False, False, warnings=("ATTACHMENT_IDENTITY_UNCONFIRMED",))
    owned = source.owns(url) and any(
        v.status == STATUS.VERIFIED and source.owns(v.url) for v in observed
    )
    claims = _claims(
        record,
        document.lines,
        url=url,
        owned=owned,
        content_hash=document.content_sha256,
        method=f"attachment-{document.format}-text"
        + (f"-{document.parser}" if document.parser else ""),
        reference=reference_date,
    )
    updated, warnings = _apply(record, claims)
    return DetailResult(updated, True, True, warnings=warnings)
