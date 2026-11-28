"""Offline interoperability cases and independent guards for official-source pagination."""

import io
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from time import monotonic
from unittest.mock import patch

from chiron.collectors import pdf_worker
from chiron.collectors.attachments import _run_pdf, parse_attachment
from chiron.collectors.discovery import auto_develop
from chiron.collectors.extraction import extract_attachment, extract_detail
from chiron.collectors.factory import parse, propose, same_listing_context
from chiron.collectors.network import Page
from chiron.collectors.runtime import develop_rule
from chiron.core import ChironError

from .support import HOME, HOST, F, WorkspaceTest, notice, source
from .test_extraction import detail
from .test_factory import FakeFetcher

KOREAN = F / "portable-korean-notice.pdf"
KOREAN_HASH = "62ed3453654f283c7b7928a68b293c56b78009a914154bc9256217f110e051d8"
HAS_PORTABLE = pdf_worker.installed_version() == pdf_worker.PDF_VERSION
HOSTS = frozenset({HOST})


class DocumentPortability(unittest.TestCase):
    def assert_code(self, blob, name, expected, **options):
        with self.assertRaises(ChironError) as raised:
            parse_attachment(blob, filename=name, **options)
        self.assertEqual(raised.exception.code, expected)

    def check_korean(self, backend):
        doc = parse_attachment(KOREAN.read_bytes(), filename="공고.pdf", pdf_backend=backend)
        self.assertEqual(doc.content_sha256, KOREAN_HASH)
        self.assertTrue(doc.parser.startswith(backend))
        self.assertEqual(
            [(line.locator, line.text) for line in doc.lines],
            [("PDF p1 line 1", "공고 안내"), ("PDF p1 line 2", "접수 마감: 2027년 1월 15일 17:00")],
        )
        item = notice(title="독립 문서 근거 시험")
        attachment_url = f"{HOME}/files/notice.pdf"
        html = f'<article><h1>{item.title}</h1><p><a href="{attachment_url}">공고.pdf</a></p></article>'
        linked = extract_detail(item, html, source=source()).record
        field = extract_attachment(
            linked, doc, url=attachment_url, source=source()
        ).record.evidence["deadline_at"]
        self.assertEqual(
            (field.value, field.status, field.precision),
            ("2027-01-15T08:00:00+00:00", "VERIFIED", "datetime"),
        )
        self.assertIn(f"attachment-pdf-text-{doc.parser}", field.method)
        self.assertEqual(
            (field.content_sha256, field.locator, field.quote, field.url),
            (KOREAN_HASH, "PDF p1 line 2", doc.lines[1].text, attachment_url),
        )

    @unittest.skipUnless(HAS_PORTABLE, "Install the pinned pdf extra")
    def test_portable_korean_text_and_field_evidence(self):
        self.check_korean("pypdf")

    @unittest.skipUnless(sys.platform == "darwin", "macOS PDFKit")
    def test_native_same_korean_text_and_field_evidence(self):
        self.check_korean("pdfkit")

    @unittest.skipUnless(HAS_PORTABLE, "Install the pinned pdf extra")
    def test_scan_blank_corrupt_encrypted_and_page_limit(self):
        from pypdf import PdfWriter

        def document(pages, password=None):
            writer = PdfWriter()
            for _ in range(pages):
                writer.add_blank_page(width=48, height=48)
            if password:
                writer.encrypt(password, algorithm="RC4-40")
            stream = io.BytesIO()
            writer.write(stream)
            return stream.getvalue()

        for data, code in [
            ((F / "portable-image-only.pdf").read_bytes(), "ATTACHMENT_OCR_REQUIRED"),
            (document(1), "ATTACHMENT_NO_TEXT"),
            (document(1, "sample-only"), "ATTACHMENT_LOCKED"),
            (document(pdf_worker.MAX_PAGES + 1), "ATTACHMENT_LIMIT"),
            (b"%PDF-1.4\nshort invalid fixture", "ATTACHMENT_INVALID"),
        ]:
            with self.subTest(code=code):
                self.assert_code(data, "input.pdf", code, pdf_backend="pypdf")

    def test_missing_unreviewed_version_and_hwp_are_explicit(self):
        self.assert_code(b"sample", "old.hwp", "ATTACHMENT_UNSUPPORTED")
        for version, code in [
            (None, "ATTACHMENT_UNSUPPORTED"),
            ("0.0.1", "ATTACHMENT_DEPENDENCY_VERSION"),
        ]:
            with patch.object(pdf_worker, "installed_version", return_value=version):
                self.assert_code(KOREAN.read_bytes(), "input.pdf", code, pdf_backend="pypdf")

    @unittest.skipUnless(sys.platform == "darwin", "macOS parent resident memory supervision")
    def test_memory_threshold_is_enforced_before_text_is_used(self):
        with patch.object(
            pdf_worker, "mac_resident_bytes", return_value=pdf_worker.MEMORY_BYTES + 1
        ):
            self.assert_code(
                KOREAN.read_bytes(), "input.pdf", "ATTACHMENT_LIMIT", pdf_backend="pdfkit"
            )

    def test_worker_deadline_ends_a_sleeping_process(self):
        with self.assertRaises(ChironError) as raised:
            _run_pdf(
                [sys.executable, "-I", "-c", "import time; time.sleep(3)"], b"", monotonic() + 0.12
            )
        self.assertEqual(raised.exception.code, "ATTACHMENT_LIMIT")

    def test_portable_reader_rejects_unrelated_files_and_socket_creation(self):
        # Use a fresh interpreter: an audit hook lives for the lifetime of its process.
        program = """
import runpy, socket, sys
from pathlib import Path
worker, fixture = sys.argv[1:]
policy = runpy.run_path(worker)["_disable_external_io"]
policy(Path(worker).parent)
checks = [lambda: Path(fixture).read_bytes(), socket.socket]
for check in checks:
    try:
        check()
    except PermissionError:
        continue
    raise AssertionError("Unexpected access")
"""
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-c",
                program,
                str(Path(pdf_worker.__file__).resolve()),
                str(KOREAN),
            ],
            check=True,
            timeout=4,
            capture_output=True,
        )

    def test_plain_text_encoding_and_offline_attachment_location(self):
        doc = parse_attachment(
            "장학 공고\n접수 기간: 2027년 1월 4일".encode("utf-8-sig"), filename="모집.txt"
        )
        self.assertEqual(doc.lines[-1].text, "접수 기간: 2027년 1월 4일")
        self.assertIn("2", doc.lines[-1].locator)
        self.assert_code("장학 공고".encode("cp949"), "자료.txt", "ATTACHMENT_INVALID")

    def test_parenthesized_official_labels_and_day_only_range_after_weekday(self):
        fields = detail(
            "ㅇ (신청기간) 2027. 2. 1.(월) ~ 4.(목), 16:30까지",
            "○ (지원 자격) 재학생",
            "○ (운영기간) 2027. 4. 1. ~ 9.",
        ).record.evidence
        self.assertEqual(fields["deadline_at"].value, "2027-02-04T07:30:00+00:00")
        self.assertEqual(fields["eligibility"].value, "재학생")
        self.assertIn("(신청기간)", fields["deadline_at"].quote)
        self.assertNotIn("deadline_at", detail("ㅇ (이의기간) 2027. 2. 2. ~ 4.").record.evidence)

    def test_formal_submission_statement_and_secondary_windows(self):
        for positive in [
            "2027년 1월 15일 오후 5시까지 원서 접수합니다.",
            "2027년 1월 15일 17:00까지 온라인 신청을 받습니다.",
        ]:
            with self.subTest(positive=positive):
                self.assertEqual(
                    detail(positive).record.evidence["deadline_at"].value,
                    "2027-01-15T08:00:00+00:00",
                )
        for secondary in [
            "이의 신청은 2027년 1월 15일까지 접수합니다.",
            "2027년 1월 15일까지 접수하지 않습니다.",
            "환불 요청은 2027년 1월 15일까지 신청 받습니다.",
        ]:
            with self.subTest(secondary=secondary):
                self.assertNotIn("deadline_at", detail(secondary).record.evidence)


class PublishedPagination(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.start = f"https://{HOST}/news/?boardId=juniors&year=2027&page=1"
        self.target = f"https://{HOST}/news/index.portal?boardId=juniors&year=2027&page=2"
        self.training = self.page(self.start, (100, 101), self.target, "2 2 페이지로 이동")
        self.holdout = self.page(self.target, (105, 106))
        self.labels = {f"{HOME}/{idx}": f"장학 공고 {idx}" for idx in (105, 106)}
        self.source = replace(source(), listing_url=self.start)

    @staticmethod
    def page(url, ids, link=None, name="2"):
        items = "".join(f'<a href="{HOME}/{idx}">장학 공고 {idx}</a>' for idx in ids)
        nav = f'<a href="{link.replace("&", "&amp;")}">{name}</a>' if link else ""
        return Page(url, f"<main>{items}{nav}</main>")

    def test_published_index_requires_same_board_filters_and_agreeing_labels(self):
        [rule] = propose(self.training, HOSTS)
        rows, cursor = parse(self.training, rule, HOSTS)
        self.assertEqual(len(rows), 2)
        self.assertEqual(cursor, self.target)
        for bad in [
            self.target.replace("juniors", "other"),
            self.target.replace("2027", "2028"),
            self.target.replace("/news/index", "/jobs/index"),
            self.target.replace(HOST, "another.example.org"),
        ]:
            with self.subTest(bad=bad):
                page = self.page(self.start, (100, 101), bad)
                self.assertIsNone(parse(page, rule, HOSTS)[1])
                self.assertFalse(same_listing_context(self.start, bad))
        mismatch = self.page(self.start, (100, 101), self.target, "2 3 페이지로 이동")
        self.assertIsNone(parse(mismatch, rule, HOSTS)[1])
        self.assertFalse(same_listing_context(self.start.split("?")[0], self.target.split("?")[0]))

    def test_unpublished_index_is_rejected_before_fetch_or_rule_activation(self):
        changed = self.page(self.start, (100, 101))
        fetcher = FakeFetcher({self.start: changed})
        with self.assertRaises(ChironError) as raised:
            auto_develop(
                self.store,
                self.source,
                fetcher,
                holdout_url=self.target,
                expected=self.labels,
                frozen=True,
                mode="fixture",
            )
        self.assertEqual((raised.exception.code, fetcher.calls), ("HOLDOUT_REQUIRED", [self.start]))
        result = develop_rule(
            self.store, self.source, changed, self.holdout, self.labels, frozen=True, mode="fixture"
        )
        self.assertFalse(result["validated"])
        self.assertEqual(result["attempts"][0]["code"], "HOLDOUT_REQUIRED")

    def test_dot_offset_requires_published_span_and_benign_default_list_mode(self):
        for extra, expected in [
            ("article.offset=12&articleLimit=12&mode=list", True),
            ("article.offset=24&articleLimit=12&mode=list", False),
            ("article.offset=12&articleLimit=12&mode=edit", False),
            ("article.offset=12&articleLimit=12&mode=list&topic=other", False),
        ]:
            target = f"{HOME}?{extra}"
            page = self.page(HOME, (101, 102), target)
            [rule] = propose(page, HOSTS)
            with self.subTest(target=target):
                self.assertEqual(parse(page, rule, HOSTS)[1], target if expected else None)
