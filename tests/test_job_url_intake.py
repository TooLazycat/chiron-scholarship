from unittest.mock import patch

from chiron.application_copilot import ApplicationCopilot
from chiron.collectors.network import Page
from chiron.core import ChironError, digest
from chiron.job_intake import _page_text

from .support import WorkspaceTest, notice, scan


class JobURLIntakeTests(WorkspaceTest):
    url = "https://careers.example.org/jobs/test-17"
    html = """<html><nav>기업명: 다른 공고</nav><main><article>
        <p>기업명: 합성회사</p><p>모집 직무: 설비 분석</p><p>필수 지원 자격: 재학생</p>
        <p>우대 조건: Python</p><p hidden>필수 지원 자격: 졸업생</p>
        <form><label>연락처</label><input name="phone"></form>
        <script>필수 지원 자격: 다른 조건</script></article></main></html>"""

    def setUp(self):
        super().setUp()
        self.token = self.chiron.memory.create_account()["token"]
        self.app = ApplicationCopilot(self.chiron, self.token)

    def test_public_get_writes_only_owner_snapshot_preserves_exact_source_and_refreshes(self):
        with patch("chiron.job_intake.PublicHTTPS") as https:
            get = https.return_value.get
            get.return_value = Page(self.url, self.html)
            result = self.app.start("url-only", source_url=self.url)
            https.assert_called_once_with(
                frozenset({"careers.example.org"}), seconds=25, requests=5
            )
            get.assert_called_once_with(self.url)
            self.assertFalse(result["synthetic"])
            self.assertIsNone(result["opportunity_id"])
            capture = result["notice_capture"]
            self.assertEqual(capture["decoded_html_sha256"], digest(self.html))
            self.assertEqual(capture["text_sha256"], digest(result["notice_text"]))
            job = self.app.analyze("url-only")["job"]
            self.assertEqual((job["company"], job["role"]), ("합성회사", "설비 분석"))
            self.assertEqual(job["required"], ["재학생"])
            self.assertEqual(job["preferred"], ["Python"])
            self.assertIsNone(job["official_url"])
            self.assertIsNone(self.store.find_by_url(self.url))
            current = self.app.status("url-only")
            get.side_effect = ChironError("ROBOTS_DISALLOWED", "Public source denied this path")
            with self.assertRaises(ChironError) as err:
                self.app.update_notice("url-only")
            self.assertEqual(err.exception.code, "ROBOTS_DISALLOWED")
            self.assertEqual(self.app.status("url-only")["version"], current["version"])
            get.side_effect = None
            get.return_value = Page(self.url, self.html.replace("재학생", "졸업생"))
            refreshed = self.app.update_notice("url-only")
            self.assertNotEqual(refreshed["notice_capture"]["text_sha256"], capture["text_sha256"])
            self.assertEqual(self.app.analyze("url-only")["job"]["required"], ["졸업생"])

    def test_cached_canonical_url_respects_fixture_and_rejects_different_identity(self):
        record = notice("known")
        self.store.apply([scan(record)])
        with patch("chiron.job_intake.PublicHTTPS") as https:
            result = self.app.start("stored", source_url=record.url + "?utm_source=test")
            self.assertEqual(result["opportunity_id"], record.key)
            self.assertTrue(result["synthetic"])
            self.assertEqual(self.app.analyze("stored")["job"]["data_origin"], "synthetic_example")
            with self.assertRaises(ChironError) as err:
                self.app.start(
                    "wrong", "기업명: 다른 기관", opportunity_id=record.key, source_url=self.url
                )
            self.assertEqual(err.exception.code, "NOTICE_IDENTITY_MISMATCH")
            with self.assertRaises(ChironError) as err:
                self.app.update_notice("stored", "모집 직무: 다른 직무", source_url=self.url)
            self.assertEqual(err.exception.code, "NOTICE_IDENTITY_MISMATCH")
            https.assert_not_called()

    def test_ambiguous_index_fragment_credentials_nonowner_and_synthetic_do_not_trigger_a_fetch(
        self,
    ):
        with patch("chiron.job_intake.PublicHTTPS") as https:
            for key, url, synthetic in (
                ("fragment", self.url + "#/other-job", False),
                ("credential", self.url + "?access_token=", False),
                ("fixture", self.url, True),
            ):
                with self.subTest(key=key), self.assertRaises(ChironError):
                    self.app.start(key, source_url=url, synthetic=synthetic)
            with self.assertRaises(ChironError):
                ApplicationCopilot(self.chiron, "wrong").start("no-owner", source_url=self.url)
            https.assert_not_called()
        for html in (
            "<script>loadJob()</script>",
            "<main><article>첫 공고</article><article>둘째 공고</article></main>",
        ):
            with self.subTest(html=html), self.assertRaises(ChironError):
                _page_text(Page(self.url, html), self.url)
        with self.assertRaises(ChironError) as caught:
            _page_text(Page(self.url + "-other", self.html), self.url)
        self.assertEqual(caught.exception.code, "NOTICE_IDENTITY_MISMATCH")

    def test_missing_attachment_keeps_matched_visible_rule_open_after_reanalysis(self):
        html = """<article><p>기업명: 합성회사</p><p>모집 직무: 시스템 분석</p>
            <p>필수 지원 자격: 재학생</p><a href="/terms.pdf">첨부</a></article>"""
        self.chiron.memory.put_profile(self.token, {"enrollment": "enrolled"}, expected_version=0)
        with patch("chiron.job_intake.PublicHTTPS") as https:
            https.return_value.get.return_value = Page(self.url, html)
            self.app.start("attached", source_url=self.url)
            self.app.analyze("attached")
            data = self.app.analyze("attached")
            self.assertEqual(data["eligibility"]["status"], "NEEDS_VERIFICATION")
            self.assertIn("notice_attachments_unread", data["job"]["review"])
            self.assertEqual(data["notice_capture"]["decoded_html_sha256"], digest(html))
            https.return_value.get.assert_called_once_with(self.url)

    def test_visible_corroboration_for_job_metadata_and_disclosure_of_linked_terms(self):
        html = (
            '<script type="application/ld+json">{"@graph":[{"@type":"JobPosting",'
            '"title":"시스템 분석","hiringOrganization":{"name":"숨겨진 이름"}}]}</script>'
            "<article><h1>시스템 분석</h1><p>필수 지원 자격: 재학생</p>"
            '<a href="/docs/terms.pdf">자격 제한 안내 PDF</a></article>'
        )
        text, capture = _page_text(Page(self.url, html), self.url)
        self.assertIn("모집 직무: 시스템 분석", text)
        self.assertNotIn("숨겨진 이름", text)
        self.assertIn("notice_attachments_unread", capture["review"])
        other = html.replace(
            '"title":', '"url":"https://careers.example.org/jobs/another","title":'
        )
        with self.assertRaises(ChironError) as caught:
            _page_text(Page(self.url, other), self.url)
        self.assertEqual(caught.exception.code, "NOTICE_IDENTITY_MISMATCH")
