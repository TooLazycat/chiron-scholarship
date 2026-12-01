import unicodedata
from dataclasses import replace

from chiron.core import Evidence, EvidenceStatus, Requirement
from chiron.scholarship_demo import CLOCK, FINANCIAL, PROFILE

from .support import WorkspaceTest, notice, scan


class FundingCandidateTests(WorkspaceTest):
    def test_canonical_hangul_variants_keep_zero_score_eligible_funding_candidates(self):
        token = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_financial_context(
            token, FINANCIAL, confirmed=True, expected_version=0, profile_patch=PROFILE
        )
        records = []
        for form in ("NFC", "NFD"):
            item = notice(
                form, title=unicodedata.normalize(form, "생활비 지원사업"), deadline="2026-12-20"
            )
            condition = Evidence(
                "재학생", item.url, "본문", "synthetic", EvidenceStatus.VERIFIED, quote="재학생"
            )
            records.append(
                replace(
                    item,
                    evidence=item.evidence | {"eligibility": condition},
                    requirements=(Requirement("enrollment", "enrolled"),),
                    requirements_complete=True,
                )
            )
        self.store.apply([scan(*records)])
        expected = {r.key for r in records}
        for mode in ("all", "scholarship"):
            page = self.chiron.search_opportunities(
                keyword="생활비", title_match="hangul_spacing", mode=mode
            )
            self.assertEqual({r["id"] for r in page["items"]}, expected)
        for mode in ("ranked", "eligibility"):
            page = self.chiron.recommendations(token, clock=CLOCK, mode=mode)
            self.assertEqual(set(page["eligible"]), expected)
            self.assertEqual([r["relevance_score"] for r in page["items"]], [0, 0])
        self.assertEqual(self.store.get(records[1].key)["title"], records[1].title)
