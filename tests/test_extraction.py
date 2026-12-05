import io
import json
import sys
import unittest
import zipfile
from dataclasses import replace
from datetime import date
from html import escape
from unittest.mock import patch

from chiron.collectors.attachments import parse_attachment
from chiron.collectors.extraction import extract_attachment, extract_detail
from chiron.core import ChironError, EvidenceStatus, Record

from .support import notice, source


def detail(*lines, item=None, official=None, **kwargs):
    item = item or notice(title="장학 신청 안내")
    body = (
        "<article><h1>"
        + escape(item.title)
        + "</h1>"
        + "".join("<p>" + escape(v) + "</p>" for v in lines)
        + "</article>"
    )
    return extract_detail(item, body, source=official or source(), **kwargs)


def pack(parts):
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)
    return content.getvalue()


def text_pdf():
    stream = b"BT /F1 18 Tf 25 700 Td (Career information) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    raw = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, ob in enumerate(objects, 1):
        offsets.append(len(raw))
        raw.extend(f"{i} 0 obj\n".encode() + ob + b"\nendobj\n")
    start = len(raw)
    raw.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        raw.extend(f"{offset:010} 00000 n \n".encode())
    raw.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode())
    return bytes(raw)


class DetailFields(unittest.TestCase):
    def test_date_roles_precision_and_source(self):
        outcome = detail(
            "접수 기간: 2026.11.27(금) 09:00 ~ 12월 11일(금) 오후 5시",
            "결과 발표일: 2026-12-21",
            "근무 기간: 2026-12-28 ~ 2027-03-31",
        )
        self.assertTrue(outcome.identity_confirmed)
        fields = outcome.record.evidence
        e = fields["deadline_at"]
        self.assertEqual(
            (e.value, e.precision, e.status), ("2026-12-11T08:00:00+00:00", "datetime", "VERIFIED")
        )
        self.assertIn("오후 5시", e.quote)
        self.assertEqual(len(e.content_sha256), 64)
        self.assertEqual(fields["starts_at"].value, "2026-11-27T00:00:00+00:00")
        self.assertEqual(fields["result_at"].value, "2026-12-21")
        self.assertEqual(fields["activity_ends_at"].value, "2027-03-31")

    def test_no_deadline_from_unrelated_dates(self):
        for text in (
            "근무 기간: 2026-12-01 ~ 12-20",
            "결과 발표: 2026-12-11 18:00",
            "작성일: 2026-12-08",
        ):
            with self.subTest(text=text):
                self.assertNotIn("deadline_at", detail(text).record.evidence)

    def test_unknown_year_never_assumes_current_year(self):
        self.assertNotIn("deadline_at", detail("신청마감: 12월 11일").record.evidence)
        e = detail("신청마감: 12월 11일", reference_date=date(2026, 11, 20)).record.evidence[
            "deadline_at"
        ]
        self.assertEqual((e.value, e.status), ("2026-12-11", "PARTIAL"))

    def test_date_only_24h_midnight_am_noon_and_unresolved_clock(self):
        for raw, expected, prec, status in [
            ("", "2026-12-11", "date", "VERIFIED"),
            ("24:00", "2026-12-11T15:00:00+00:00", "datetime", "VERIFIED"),
            ("오전 12시", "2026-12-10T15:00:00+00:00", "datetime", "VERIFIED"),
            ("정오", "2026-12-11T03:00:00+00:00", "datetime", "VERIFIED"),
            ("오후 12시", "2026-12-11T03:00:00+00:00", "datetime", "VERIFIED"),
            ("18:00 UTC", "2026-12-11T18:00:00+00:00", "datetime", "VERIFIED"),
            ("18:00 +08:00", "2026-12-11T10:00:00+00:00", "datetime", "VERIFIED"),
            ("5시", "2026-12-11", "date", "VERIFIED"),
            ("자정", "2026-12-11", "date", "PARTIAL"),
            ("12:30 EST", "2026-12-11", "date", "PARTIAL"),
            ("24:01", "2026-12-11", "date", "PARTIAL"),
        ]:
            with self.subTest(raw=raw):
                e = detail("접수 마감: 2026년 12월 11일 " + raw).record.evidence["deadline_at"]
                self.assertEqual((e.value, e.precision, e.status), (expected, prec, status))

    def test_rollover_and_end_day_without_month(self):
        self.assertEqual(
            detail("접수기간: 2026.12.21 ~ 1.4").record.evidence["deadline_at"].value, "2027-01-04"
        )
        self.assertEqual(
            detail("접수기간: 12.21 ~ 2027.1.4").record.evidence["starts_at"].value, "2026-12-21"
        )
        self.assertEqual(
            detail("접수기간: 2026년 12월 2일부터 5일 오후 1시")
            .record.evidence["deadline_at"]
            .value,
            "2026-12-05T04:00:00+00:00",
        )

    def test_compact_range_and_short_day_end(self):
        self.assertEqual(
            detail("공고 및 접수기간: 2029.04.06.-04.19.").record.evidence["deadline_at"].value,
            "2029-04-19",
        )
        self.assertEqual(
            detail("응모 기간: 2029년 4월 6일 ~ 17.(화), 16:30")
            .record.evidence["deadline_at"]
            .value,
            "2029-04-17T07:30:00+00:00",
        )

    def test_fullwidth_source_and_date_role_on_same_line(self):
        evidence = detail(
            "신청 마감: ２０２９．０４．０６．(금), １８：３０ / 결과 발표: 2029. 5. 4."
        ).record.evidence
        self.assertEqual(evidence["deadline_at"].value, "2029-04-06T09:30:00+00:00")
        self.assertIn("１８：３０", evidence["deadline_at"].quote)
        self.assertEqual(evidence["result_at"].value, "2029-05-04")
        self.assertTrue(evidence["deadline_at"].method.endswith("KST"))

    def test_single_day_explicit_day_and_grant_period(self):
        e = detail(
            "모집기간: 2029.04.19. 하루만", "지원 기간: 2029.5.1 ~ 2029.8.31"
        ).record.evidence
        self.assertEqual(e["deadline_at"].value, "2029-04-19")
        self.assertEqual(e["support_ends_at"].value, "2029-08-31")
        self.assertNotIn("deadline_at", detail("지원 기간: 2029.5.1 ~ 2029.8.31").record.evidence)

    def test_narrative_cutoff_and_new_year_inference(self):
        self.assertNotIn(
            "deadline_at", detail("접수기간: 2029.04.19. 기준 인원 충족 시 마감").record.evidence
        )
        e = detail("원서접수 마감: 1월 3일", reference_date=date(2028, 12, 10)).record.evidence[
            "deadline_at"
        ]
        self.assertEqual((e.value, e.status), ("2029-01-03", "PARTIAL"))

    def test_conditional_deadline_preserves_reason(self):
        for line, tag in [
            ("채용 시 마감", "until_filled"),
            ("선착순 마감", "first_come"),
            ("접수기간: 상시 모집", "rolling"),
        ]:
            self.assertEqual(detail(line).record.evidence["deadline_mode"].value, tag)
            self.assertNotIn("deadline_at", detail(line).record.evidence)
        fields = detail("접수 마감: 2026.12.11 (선착순 마감)").record.evidence
        self.assertIn("deadline_mode", fields)
        self.assertIn("deadline_at", fields)

    def test_finite_start_with_conditional_end(self):
        e = detail("응모 기간: 2028.03.08(수) 13:00 ~ 선착순 마감").record.evidence
        self.assertEqual(e["starts_at"].value, "2028-03-08T04:00:00+00:00")
        self.assertEqual(e["deadline_mode"].value, "first_come")
        self.assertNotIn("deadline_at", e)

    def test_same_day_clock_window(self):
        e = detail("공모기간: 2028년 3월 8일(수) 11:00부터 17:30까지").record.evidence
        self.assertEqual(e["starts_at"].value, "2028-03-08T02:00:00+00:00")
        self.assertEqual(e["deadline_at"].value, "2028-03-08T08:30:00+00:00")

    def test_multiple_tracks_need_audience_choice(self):
        e = detail(
            "1차 전형 접수 마감: 2028년 3월 8일", "2차 전형 접수 마감: 2028년 3월 15일"
        ).record.evidence
        self.assertNotIn("deadline_at", e)
        self.assertIn("3월 15일", e["application_schedule"].value)
        self.assertIn("3월 8일", e["application_schedule"].value)
        e = detail("특별 전형", "접수 기간: 2028.02.03 ~ 2028.03.15").record.evidence
        self.assertNotIn("deadline_at", e)

    def test_registration_and_program_schedule_card(self):
        for rows in [
            ["신청기간 2030.02.12 ~ 2030.02.16", "운영기간 2030.03.02 ~ 2030.04.03"],
            ["신청기간 2030.02.12 ~ 2030.02.16 / 운영기간 2030.03.02 ~ 2030.04.03"],
            [
                "신청기간",
                "2030.02.12 ~ 2030.02.16",
                "프로그램 운영 기간",
                "2030.03.02 ~ 2030.04.03",
            ],
            ["신청기간: 2030.02.12 ~ 2030.02.16 운영기간: 2030.03.02 ~ 2030.04.03"],
        ]:
            with self.subTest(rows=rows):
                e = detail(*rows).record.evidence
                self.assertEqual(e["deadline_at"].value, "2030-02-16")
                self.assertEqual(e["starts_at"].value, "2030-02-12")
                self.assertEqual(e["activity_starts_at"].value, "2030-03-02")
                self.assertEqual(e["activity_ends_at"].value, "2030-04-03")
                self.assertEqual(e["deadline_at"].status, "VERIFIED")
                self.assertNotIn("application_schedule", e)

    def test_unrelated_dated_note_after_explicit_label_does_not_erase_deadline(self):
        e = detail("접수 기한: 2030.02.16", "시설 정비 안내 2030.03.12").record.evidence
        self.assertEqual(e["deadline_at"].value, "2030-02-16")
        self.assertNotIn("application_schedule", e)

    def test_multiple_unlabelled_ranges_under_one_period_heading(self):
        e = detail(
            "접수기간", "항공운항 2029.4.1 ~ 2029.4.7", "지상근무 2029.4.9 ~ 2029.4.19"
        ).record.evidence
        self.assertNotIn("deadline_at", e)
        self.assertIn("항공운항", e["application_schedule"].value)
        self.assertIn("지상근무", e["application_schedule"].value)
        e = detail(
            "가군",
            "모집 대상: 대학원생",
            "신청 마감: 2029.4.7",
            "나군",
            "모집 대상: 학부생",
            "신청 마감: 2029.4.19",
        ).record.evidence
        self.assertNotIn("deadline_at", e)
        self.assertIn("2029.4.19", e["application_schedule"].value)

    def test_korean_subject_particle_and_eligibility_continuation(self):
        fields = detail("작품 접수 마감일은 2028. 3. 8.(수) 오후 5시까지 입니다.").record.evidence
        self.assertEqual(fields["deadline_at"].value, "2028-03-08T08:00:00+00:00")
        rec = detail(
            "지원 자격: 재학생",
            "단, 졸업생도 관련 경력이 있으면 지원 가능",
            "우대 조건: 공인 자격증",
        ).record
        self.assertIn("졸업생", rec.evidence["eligibility"].value)
        self.assertEqual(rec.requirements, ())

    def test_dates_without_role_have_no_deadline(self):
        self.assertNotIn("deadline_at", detail("행사일: 2026년 12월 15일").record.evidence)

    def test_conflicting_periods_not_silently_selected(self):
        out = detail("접수 마감: 2026.11.29", "접수 마감: 2026.12.1")
        self.assertIn("EVIDENCE_CONFLICT", out.warnings)
        self.assertEqual(out.record.evidence["deadline_at"].status, "CONFLICT")
        self.assertEqual(out.record.evidence["deadline_at_alternative_2"].value, "2026-12-01")

    def test_explicit_correction_only(self):
        fields = detail(
            "접수 마감(변경 전): 2026.11.29", "접수 마감(변경 후): 2026.12.1"
        ).record.evidence
        self.assertEqual(
            (fields["deadline_at"].value, fields["deadline_at"].status), ("2026-12-01", "VERIFIED")
        )
        self.assertNotIn("deadline_at", detail("접수 마감(변경 전): 2026.11.28").record.evidence)

    def test_required_preferred_and_disjunction_remain_separate(self):
        out = detail("지원 자격: 재학생 또는 휴학생", "우대 조건: 전기기사 소지자").record
        self.assertEqual(out.requirements, ())
        self.assertEqual(json.loads(out.evidence["eligibility_logic"].value)["operator"], "any")
        self.assertEqual(out.evidence["preferred_conditions"].value, "전기기사 소지자")
        self.assertFalse(out.requirements_complete)
        out = detail("지원 자격: 재학생 및 ADsP 보유자").record
        self.assertEqual(
            [(r.kind, r.value) for r in out.requirements],
            [("enrollment", "enrolled"), ("skill", "ADsP")],
        )
        self.assertFalse(out.requirements_complete)
        out = detail("지원 자격: 졸업 예정 또는 TOEIC 800점 이상이며 만 25세 이하").record
        self.assertEqual(out.requirements, ())
        self.assertIn("만 25세", out.evidence["eligibility"].quote)

    def test_explicit_application_question(self):
        record = detail(
            "자기소개서 문항 1: 본인의 경험을 기술해 주세요. (공백 제외 500자 이내)"
        ).record
        self.assertEqual(len(record.questions), 1)
        self.assertEqual(
            (record.questions[0].basis, record.questions[0].limit, record.questions[0].unit),
            ("official", 500, "no_spaces"),
        )

    def test_only_explicit_notice_state_can_close(self):
        for line, reason in [
            ("공고 상태: 철회", "withdrawn"),
            ("모집 상태: 채용 취소", "cancelled"),
            ("접수 상태: 접수 종료", "ended"),
            ("모집 현황: 모집 취소", "cancelled"),
        ]:
            fields = detail(line).record.evidence
            if reason:
                self.assertEqual(
                    (fields["opportunity_status"].value, fields["closure_reason"].value),
                    ("closed", reason),
                )
            else:
                self.assertNotIn("opportunity_status", fields)
        for line in [
            "모집 상태: 취소될 수 있습니다",
            "모집 상태: 철회 예정",
            "접수 마감일: 2028.03.01",
            "작성자 요청으로 취소될 수 있음",
        ]:
            self.assertNotIn("opportunity_status", detail(line).record.evidence)

    def test_distinct_articles_are_not_silently_combined(self):
        item = notice(title="A 단과대 공지")
        body = "<article><h2>A 단과대 공지</h2><p>공지 본문</p></article><article><h2>B 대학 공지</h2><p>접수 마감: 2028.03.03</p></article>"
        result = extract_detail(item, body, source=source())
        self.assertFalse(result.parsed)
        self.assertNotIn("deadline_at", result.record.evidence)

    def test_nonofficial_and_wrong_identity(self):
        s = replace(source(), official=False)
        self.assertEqual(
            detail("신청 마감: 2026-12-01", official=s).record.evidence["deadline_at"].status,
            "PARTIAL",
        )
        item = notice(title="장학 신청 안내")
        for html in (
            "<h1>다른 공고</h1><p>접수 마감: 2026-12-07</p>",
            "<nav><h1>장학 신청 안내</h1></nav><p>접수 마감: 2026.12.11</p>",
        ):
            out = extract_detail(item, html, source=source())
            self.assertFalse(out.parsed)
            self.assertNotIn("deadline_at", out.record.evidence)
        self.assertFalse(
            detail("접수마감: 2026-12-01", page_url="https://public.example.org/other").parsed
        )

    def test_visible_body_and_semantic_tables(self):
        item = notice(title="장학 신청 안내")
        html = "<h1>장학 신청 안내</h1><aside>신청 마감: 2026.11.5</aside><div id='article'><table><tr><th>신청 마감</th><td>2026.12.11</td></tr></table><div hidden>접수 마감: 2026.12.7</div></div><footer>접수 마감: 2026.12.22</footer>"
        out = extract_detail(item, html, source=source(), body_selector="#article")
        self.assertEqual(out.record.evidence["deadline_at"].value, "2026-12-11")

    def test_attachment_provenance_and_explicit_cross_source_conflict(self):
        item = notice(title="장학 신청 안내")
        html = "<article><h1>장학 신청 안내</h1><p>접수 마감: 2026.12.10</p><a href='/doc/notice.hwpx'>세부 안내.hwpx</a></article>"
        out = extract_detail(item, html, source=source())
        self.assertEqual(len(out.attachments), 1)
        data = pack({"Contents/section0.xml": "<sec><p><t>접수 마감: 2026.12.12</t></p></sec>"})
        doc = parse_attachment(data, filename="안내.hwpx")
        out = extract_attachment(out.record, doc, url=out.attachments[0].url, source=source())
        self.assertEqual(out.record.evidence["deadline_at"].status, EvidenceStatus.CONFLICT)
        self.assertEqual(
            out.record.evidence["deadline_at_alternative_2"].locator, "Contents/section0.xml p1"
        )
        self.assertFalse(
            extract_attachment(
                item, doc, url="https://public.example.org/foreign.hwpx", source=source()
            ).parsed
        )

    def test_public_department_post_excerpt(self):
        # Public text excerpt reconstructed from https://cse.snu.ac.kr/ko/community/notice/25921
        title = "2026 비 마이 에이전트(Be My Agent) 공모전"
        url = "https://cse.snu.ac.kr/ko/community/notice/25921"
        s = replace(source(), listing_url="https://cse.snu.ac.kr/ko/community/notice")
        row = Record("25921", url, title)
        out = extract_detail(
            row,
            title + "\n작품 제출 마감: 12월 11일(금) 15:00",
            content_type="text/plain",
            source=s,
            reference_date=date(2026, 11, 27),
        )
        self.assertEqual(out.record.evidence["deadline_at"].value, "2026-12-11T06:00:00+00:00")
        self.assertEqual(out.record.evidence["deadline_at"].status, "PARTIAL")


class AttachmentFields(unittest.TestCase):
    def test_ordinary_office_and_hancom_text(self):
        doc = parse_attachment(
            pack(
                {
                    "word/document.xml": "<w:document xmlns:w='u'><w:p><w:r><w:t>접수</w:t></w:r><w:r><w:t> 기간</w:t></w:r></w:p></w:document>"
                }
            ),
            filename="안내.docx",
        )
        self.assertEqual(doc.lines[0].text, "접수 기간")
        doc = parse_attachment(
            pack({"Contents/section0.xml": "<x><p><t>접수 마감: 2026.12.06</t></p></x>"}),
            filename="안내.hwpx",
        )
        self.assertEqual(doc.format, "hwpx")
        self.assertIn("section0.xml", doc.lines[0].locator)

    def test_xlsx_shared_and_inline_strings_formula_omitted(self):
        doc = parse_attachment(
            pack(
                {
                    "xl/sharedStrings.xml": "<sst><si><t>접수 마감</t></si></sst>",
                    "xl/worksheets/sheet1.xml": "<worksheet><row><c t='s'><v>0</v></c><c t='inlineStr'><is><t>2026.12.01</t></is></c><c><f>internal expression</f><v>9</v></c></row></worksheet>",
                }
            ),
            filename="안내.xlsx",
        )
        self.assertEqual(doc.lines[0].text, "접수 마감 2026.12.01")

    def test_unsupported_encoding_limit_format_and_empty(self):
        for data, filename, code in [
            (b"x", "old.hwp", "ATTACHMENT_UNSUPPORTED"),
            (b"img", "poster.png", "ATTACHMENT_OCR_REQUIRED"),
            (b"text", "notice.pdf", "ATTACHMENT_INVALID"),
            (b"\0", "read.txt", "ATTACHMENT_INVALID"),
            (b"a" * 2_000_001, "big.txt", "ATTACHMENT_LIMIT"),
            (b"  ", "empty.txt", "ATTACHMENT_NO_TEXT"),
            (pack({"word/document.xml": "<doc/>"}), "mismatch.xlsx", "ATTACHMENT_INVALID"),
            (pack({"word/document.xml": "<!DOCTYPE x><doc/>"}), "input.docx", "ATTACHMENT_UNSAFE"),
        ]:
            with self.subTest(filename=filename), self.assertRaises(ChironError) as raised:
                parse_attachment(data, filename=filename)
            self.assertEqual(raised.exception.code, code)

    @unittest.skipUnless(sys.platform == "darwin", "PDFKit on macOS")
    def test_native_pdf_page_text(self):
        doc = parse_attachment(text_pdf(), filename="notice.pdf", pdf_backend="pdfkit")
        self.assertEqual(doc.lines[0].text, "Career information")
        self.assertEqual(doc.lines[0].locator, "PDF p1 line 1")

    @patch("chiron.collectors.attachments.pdf_worker.installed_version", return_value=None)
    @patch("chiron.collectors.attachments.sys.platform", "linux")
    def test_pdf_without_reader_has_explicit_status(self, missing_dependency):
        with self.assertRaises(ChironError) as raised:
            parse_attachment(text_pdf(), filename="notice.pdf")
        self.assertEqual(raised.exception.code, "ATTACHMENT_UNSUPPORTED")
