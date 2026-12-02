from chiron.collectors.legacy import normalize_snapshot
from chiron.core import ChironError, Health

from .support import BASE_TIME, WorkspaceTest

URL = "https://official.example.org/bbs/board/31"
INHA = "inha-academic"
RADAR = "job-alio"


def inha_snapshot():
    item = {
        "id": "inha-academic:31",
        "source": INHA,
        "category": "COMPETITION",
        "url": URL,
        "title": "교내 공모전",
        "published_at": "2026-11-27T00:00:00+09:00",
    }
    date_raw = "2026. 12. 11. 오후 5시까지 접수"
    midnight = "2026-12-11T00:00:00+09:00"
    detail = {
        "notice": item
        | {
            "deadline_at": midnight,
            "date_evidence": [
                {
                    "date_role": "deadline_at",
                    "precision": "date",
                    "source": "detail_body",
                    "raw_date_text": date_raw,
                    "value": midnight,
                    "year_source": "explicit",
                },
            ],
        }
    }
    return {
        "registry": {"sources": [{"id": INHA, "official_url": URL, "name": "대학교"}]},
        "recent": {"notices": [item], "checked_sources": [INHA], "source_failures": []},
        "details": [detail],
        "observed_at": BASE_TIME,
    }


def radar_snapshot():
    listing = {
        "source_id": RADAR,
        "status": "EMPTY_VERIFIED",
        "listing_parse_status": "SUCCESS",
        "listing_fetch_status": "SUCCESS",
        "pages_scanned": 1,
        "items_detected": 0,
    }
    return {
        "registry": {
            "sources": [
                {"source_id": RADAR, "canonical_name": "공공 채용", "listing_url": URL},
            ]
        },
        "recent": {"opportunities": [], "requested_sources": [RADAR], "source_results": [listing]},
        "observed_at": BASE_TIME,
    }


class LegacyContractTests(WorkspaceTest):
    def test_inha_source_category_kept_and_explicit_clock_recovered(self):
        data = inha_snapshot()
        self.chiron.ingest("inha", data, mode="fixture")
        [opportunity] = self.store.search()["items"]
        self.assertEqual(opportunity["categories"], ["competition"])
        deadline = opportunity["evidence"]["deadline_at"]
        self.assertEqual(deadline["value"], "2026-12-11T08:00:00+00:00")
        self.assertEqual(deadline["precision"], "datetime")
        self.assertEqual(deadline["status"], "VERIFIED")
        self.assertEqual(opportunity["evidence"]["published_at"]["precision"], "date")

    def test_ambiguous_clock_makes_no_precise_claim(self):
        data = inha_snapshot()
        dates = data["details"][0]["notice"]["date_evidence"]
        dates[0]["raw_date_text"] += " 오전 9시부터 업무"
        _, [scan] = normalize_snapshot("inha", data, mode="fixture")
        deadline = scan.records[0].evidence["deadline_at"]
        self.assertEqual((deadline.value, deadline.precision), ("2026-12-11", "date"))

    def test_bare_single_digit_hour_remains_date_only(self):
        data = inha_snapshot()
        evidence = data["details"][0]["notice"]["date_evidence"][0]
        evidence["raw_date_text"] = "접수 마감일 2026. 12. 11. 5시"
        _, [scan] = normalize_snapshot("inha", data, mode="fixture")
        self.assertEqual(scan.records[0].evidence["deadline_at"].precision, "date")

    def test_inha_detail_different_url_cannot_supply_verified_deadline(self):
        data = inha_snapshot()
        data["details"][0]["notice"]["url"] = URL + "/different"
        _, [scan] = normalize_snapshot("inha", data, mode="fixture")
        self.assertNotIn("deadline_at", scan.records[0].evidence)
        self.assertEqual(scan.details_checked, 0)

    def test_conflicting_or_failed_detail_cannot_supply_any_field(self):
        for edits in ({"title": "다른 공고"}, {"detail_failure": "HTTP_ERROR"}):
            with self.subTest(edits=edits):
                data = inha_snapshot()
                data["details"][0]["notice"].update(edits)
                _, [scan] = normalize_snapshot("inha", data, mode="fixture")
                [record] = scan.records
                self.assertEqual(record.title, data["recent"]["notices"][0]["title"])
                self.assertEqual(record.evidence["title"].status, "PARTIAL")
                self.assertNotIn("deadline_at", record.evidence)
                self.assertEqual(scan.details_checked, 0)
                self.assertEqual(scan.failure_code, "DETAIL_UNCONFIRMED")

    def test_known_listing_badge_accepts_exact_title_but_truncation_does_not(self):
        data = inha_snapshot()
        data["recent"]["notices"][0]["title"] += " 새글"
        _, [scan] = normalize_snapshot("inha", data, mode="fixture")
        self.assertEqual(scan.details_checked, 1)
        self.assertEqual(scan.records[0].evidence["title"].value, "교내 공모전")
        data["details"][0]["notice"]["title"] += " 수상작 전시"
        _, [scan] = normalize_snapshot("inha", data, mode="fixture")
        self.assertEqual(scan.details_checked, 0)
        self.assertNotIn("deadline_at", scan.records[0].evidence)

    def test_duplicate_detail_replies_leave_one_unconfirmed_listing(self):
        data = inha_snapshot()
        data["details"].append({"notice": data["details"][0]["notice"] | {"title": "다른 답변"}})
        _, [scan] = normalize_snapshot("inha", data, mode="fixture")
        self.assertEqual((len(scan.records), scan.details_checked), (1, 0))
        self.assertEqual(scan.failure_code, "DETAIL_UNCONFIRMED")
        self.assertNotIn("deadline_at", scan.records[0].evidence)

    def test_radar_conflicting_title_drops_enrichment_and_preserves_listing_scope(self):
        data = radar_snapshot()
        [status] = data["recent"]["source_results"]
        status.update(status="WORKING", items_detected=1, pages_scanned=1)
        row = {
            "source_id": RADAR,
            "opportunity_id": "radar-31",
            "url": URL,
            "title": "인턴 모집",
            "categories": ["internships"],
        }
        data["recent"]["opportunities"].append(row)
        data["details"] = [
            {"opportunity": row | {"title": "타 공고", "eligibility_text": "졸업자"}}
        ]
        _, [scan] = normalize_snapshot("radar", data, mode="fixture")
        self.assertEqual((scan.status, scan.details_checked), (Health.PARTIAL, 0))
        self.assertEqual(scan.records[0].title, "인턴 모집")
        self.assertNotIn("eligibility", scan.records[0].evidence)

    def test_conflicting_replay_retires_old_wrong_article_and_keeps_history(self):
        data = inha_snapshot()
        # This materializes the observation rc1 stored from an unrelated detail.
        data["recent"]["notices"][0]["title"] = "다른 글"
        data["details"][0]["notice"]["title"] = "다른 글"
        self.chiron.ingest("inha", data, mode="live_snapshot")
        [before] = self.store.search()["items"]
        self.assertEqual(before["evidence"]["deadline_at"]["status"], "VERIFIED")
        data["recent"]["notices"][0]["title"] = "교내 공모전"
        self.chiron.ingest("inha", data, mode="live_snapshot")
        [after] = self.store.search()["items"]
        self.assertEqual(after["id"], before["id"])
        self.assertEqual(after["evidence"]["title"]["value"], "교내 공모전")
        self.assertEqual(after["evidence"]["deadline_at"]["status"], "UNVERIFIED")
        with self.store.db.transaction() as connection:
            versions = connection.execute("SELECT count(*) FROM observation_versions").fetchone()[0]
        self.assertEqual(versions, 2)

    def test_no_inha_rows_is_not_proof_of_empty_board(self):
        snapshot = inha_snapshot()
        snapshot["recent"]["notices"].clear()
        _, [scan] = normalize_snapshot("inha", snapshot, mode="fixture")
        self.assertEqual(scan.status, Health.UNVERIFIED)

    def test_radar_empty_requires_all_markers(self):
        snapshot = radar_snapshot()
        _, [scan] = normalize_snapshot("radar", snapshot, mode="fixture")
        self.assertEqual(scan.status, Health.EMPTY_VERIFIED)
        snapshot["recent"]["result_truncated"] = True
        _, [scan] = normalize_snapshot("radar", snapshot, mode="fixture")
        self.assertEqual(scan.status, Health.UNVERIFIED)

    def test_radar_missing_structured_label_can_keep_a_partial_body_excerpt(self):
        snapshot = radar_snapshot()
        row = {
            "source_id": RADAR,
            "opportunity_id": "radar-31",
            "url": URL,
            "title": "공공 데이터 인턴십",
            "categories": ["internships"],
        }
        snapshot["recent"]["opportunities"].append(row)
        detail = {"opportunity": row.copy(), "detail_text": "■ 지원 자격\n학부 3,4학년 재학생"}
        snapshot["details"] = [detail]
        _, [scan] = normalize_snapshot("radar", snapshot, mode="fixture")
        [record] = scan.records
        field = record.evidence["eligibility"]
        self.assertEqual((field.value, field.status), ("학부 3,4학년 재학생", "PARTIAL"))
        self.assertTrue(field.content_sha256)
        self.assertFalse(record.requirements_complete)
        detail["opportunity"]["url"] += "/other"
        _, [scan] = normalize_snapshot("radar", snapshot, mode="fixture")
        self.assertNotIn("eligibility", scan.records[0].evidence)

    def test_pass_through_of_failure_status(self):
        snapshot = radar_snapshot()
        result = snapshot["recent"]["source_results"][0]
        result.update(
            status="BLOCKED",
            listing_parse_status="NOT_CHECKED",
            listing_fetch_status="FAILED",
            failure={"failure_code": "ROBOTS_DISALLOWED"},
        )
        _, [scan] = normalize_snapshot("radar", snapshot, mode="fixture")
        self.assertEqual(scan.status, Health.BLOCKED)
        self.assertEqual(scan.failure_code, "ROBOTS_DISALLOWED")

    def test_malformed_row_isolated_from_valid_rows(self):
        snapshot = inha_snapshot()
        snapshot["recent"]["notices"].append({"source": INHA, "id": "bad"})
        _, [scan] = normalize_snapshot("inha", snapshot, mode="fixture")
        self.assertEqual(len(scan.records), 1)
        self.assertEqual(scan.failure_code, "INVALID_RECORD")

    def test_scope_mismatch_cannot_be_silently_dropped(self):
        snapshot = inha_snapshot()
        snapshot["recent"]["checked_sources"] = []
        with self.assertRaises(ChironError) as error:
            normalize_snapshot("inha", snapshot, mode="fixture")
        self.assertEqual(error.exception.code, "LEGACY_SCOPE")
