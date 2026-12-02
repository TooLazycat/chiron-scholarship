import asyncio
import importlib.util
import json
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import combinations
from pathlib import Path
from unittest import skipUnless

from chiron.financial_portfolios import portfolio_member
from chiron.scholarship import assess_support
from chiron.scholarship_demo import CLOCK

from .support import WorkspaceTest, notice, scan
from .test_extraction import detail

# Independently stated oracle. A,B,C can apply together; D prohibits other applications.
# E does not specify an application rule. B and C are both for living costs; C explicitly
# prohibits receiving awards for the same purpose. D prohibits concurrent receipt.
SCENARIOS = {
    "A": ("중복 신청: 가능", "중복 수혜: 가능", "등록금", "1회 10만원"),
    "B": ("중복 신청: 가능", "중복 수혜: 가능", "생활비", "1회 20만원"),
    "C": (
        "중복 신청: 가능",
        "중복 수혜: 가능 (단, 동일 목적 중복 수혜 불가)",
        "생활비",
        "1회 30만원",
    ),
    "D": ("중복 신청: 불가", "중복 수혜: 불가", "등록금", "1회 40만원"),
    "E": (None, "중복 수혜: 가능", "등록금", "월 최대 50만원"),
}


def seed(store, *, clock=CLOCK):
    records = []
    day = clock.date()
    for key, (application, award, purpose, amount) in SCENARIOS.items():
        item = replace(notice(key, title=f"합성 {key} 장학금"), categories=("scholarship",))
        lines = [
            f"신청기간: {day - timedelta(days=1)} ~ {day + timedelta(days=4)}",
            "지원 자격: 재학생",
            f"지원 용도: {purpose}",
            f"지원 금액: {amount}",
            award,
        ]
        if application:
            lines.append(application)
        data = detail(*lines, item=item).record
        records.append(replace(data, requirements_complete=True))
    store.apply([scan(*records, observed=clock.isoformat())])
    return {key: record.key for key, record in zip(SCENARIOS, records, strict=True)}


def grade(rows, keys):
    expected = {}
    for size in range(2, 6):
        for group in combinations(SCENARIOS, size):
            subset = set(group)
            receipt = "incompatible" if "D" in subset or {"B", "C"} <= subset else "compatible"
            if "D" in subset:
                application = "incompatible"
            elif "E" in subset:
                application = "needs_verification"
            else:
                application = "compatible"
            total = None
            if application == receipt == "compatible":
                total = sum({"A": 100000, "B": 200000, "C": 300000}[key] for key in group)
            expected[tuple(sorted(keys[key] for key in group))] = (application, receipt, total)
    actual = {
        tuple(row["ids"]): (
            row["simultaneous_applications"],
            row["simultaneous_awards_if_selected"],
            row["stated_one_off_total_krw_if_all_awarded"],
        )
        for row in rows
    }
    return expected, actual


class FinancialPortfolioTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.owner = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_financial_context(
            self.owner,
            {"prior_awards": []},
            confirmed=True,
            expected_version=0,
            profile_patch={"enrollment": "enrolled"},
        )
        self.keys = seed(self.store)

    def test_all_subsets_against_independent_synthetic_oracle(self):
        report = self.chiron.scholarships(
            self.owner, clock=CLOCK, limit=1, compare_ids=list(self.keys.values())
        )
        portfolios = report["portfolios"]
        # A separate application label must not hide an explicit receipt prohibition.
        all_rows = self.chiron.scholarships(self.owner, clock=CLOCK)
        observed = {
            r["id"]: r["financial"]["overlap"]["status"]
            for k in ("eligible", "needs_verification")
            for r in all_rows[k]
        }
        self.assertEqual(observed[self.keys["D"]], "restricted")
        self.assertEqual(observed[self.keys["A"]], "explicitly_allowed")
        expected, actual = grade(portfolios["combinations"], self.keys)
        self.assertEqual(len(expected), 26)
        self.assertEqual(actual, expected)
        self.assertEqual(len(portfolios["combinations"]), 26)
        self.assertIsNone(report["payout_total"])
        self.assertNotIn("portfolios", self.chiron.scholarships(self.owner, clock=CLOCK))

    def test_existing_awards_and_missing_history_require_review_without_leaking_names(self):
        for history in ({}, {"prior_awards": [{"name": "PRIVATE-HELD", "term": "2026-2"}]}):
            user = self.chiron.memory.create_account()["token"]
            self.chiron.memory.put_financial_context(
                user,
                history,
                confirmed=True,
                expected_version=0,
                profile_patch={"enrollment": "enrolled"},
            )
            result = self.chiron.scholarships(
                user, clock=CLOCK, compare_ids=[self.keys["A"], self.keys["B"]]
            )["portfolios"]
            row = result["combinations"][0]
            self.assertEqual(row["simultaneous_applications"], "compatible")
            self.assertEqual(row["simultaneous_awards_if_selected"], "needs_verification")
            self.assertIsNone(row["stated_one_off_total_krw_if_all_awarded"])
            self.assertNotIn("PRIVATE-HELD", json.dumps(result))

    def test_unknown_or_mismatched_evidence_abstains_and_no_period_does_not_become_one_off(self):
        item = self.store.get(self.keys["A"])
        original = item["evidence"]
        for field, change in (
            ("joint_award_policy", {"url": "https://public.example.org/board/other"}),
            ("joint_award_policy", {"status": "CONFLICT"}),
            ("joint_award_policy", {"quote": "중복 수혜: 가능하나 별도 기준 적용"}),
            ("joint_award_policy", {"content_sha256": "1" * 64}),
            ("support_amount", {"value": "1000원", "quote": "지원 금액: 1000원"}),
            ("support_amount", {"value": "1회 10만원", "quote": "지원 금액: 최대 1회 10만원"}),
        ):
            item = item | {"evidence": original | {field: original[field] | change}}
            summary = assess_support(item, {"enrollment": "enrolled"}, CLOCK)
            member = portfolio_member(item, summary)
            if field == "support_amount":
                self.assertIsNone(member["one_off_amount_krw"])
            else:
                self.assertEqual(member["awards"]["rule"], "unknown")

    def test_conditions_after_the_label_and_conflicting_declarations_survive_ingestion(self):
        for key, lines, stage in (
            ("scope", ["중복 신청: 가능", "단, 일부 사업은 별도 기준 적용"], "applications"),
            ("conflict", ["중복 수혜: 가능", "중복 수혜: 불가"], "awards"),
            ("ambiguity", ["중복 신청: 기관 승인 시 가능"], "applications"),
        ):
            item = replace(notice(key, title=f"합성 {key} 장학금"), categories=("scholarship",))
            record = detail("지원 자격: 재학생", *lines, item=item).record
            self.store.apply([scan(record)])
            opportunity = self.store.get(item.key)
            member = portfolio_member(opportunity, assess_support(opportunity, {}, CLOCK))
            self.assertEqual(member[stage]["rule"], "unknown")

    def test_revised_body_supersedes_old_application_window_for_rank_and_portfolio(self):
        old = self.store.get(self.keys["A"])
        first_hash = old["evidence"]["starts_at"]["content_sha256"]
        item = replace(notice("A", title="합성 A 장학금"), categories=("scholarship",))
        updated = detail(
            "접수 일정: 추후 공지",
            "지원 자격: 재학생",
            "지원 용도: 등록금",
            "지원 금액: 1회 10만원",
            "중복 수혜: 가능",
            "중복 신청: 가능",
            item=item,
        ).record
        self.store.apply(
            [
                scan(
                    replace(updated, requirements_complete=True),
                    observed=(CLOCK + timedelta(hours=1)).isoformat(),
                )
            ]
        )
        refreshed = self.store.get(item.key)
        self.assertNotEqual(first_hash, refreshed["evidence"]["title"]["content_sha256"])
        report = self.chiron.scholarships(
            self.owner, clock=CLOCK + timedelta(hours=2), compare_ids=[item.key, self.keys["B"]]
        )
        self.assertIn(item.key, [r["id"] for r in report["needs_verification"]])
        row = report["portfolios"]["combinations"][0]
        self.assertEqual(row["simultaneous_applications"], "needs_verification")
        self.assertEqual(row["simultaneous_awards_if_selected"], "needs_verification")
        self.assertIsNone(row["stated_one_off_total_krw_if_all_awarded"])

    def test_bound_and_missing_ids(self):
        for ids in (
            [self.keys["A"]],
            [self.keys["A"]] * 2,
            list(self.keys.values()) + ["f" * 32],
            [self.keys["A"], "f" * 32],
            ["x", 2],
        ):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.chiron.scholarships(self.owner, clock=CLOCK, compare_ids=ids)

    @skipUnless(importlib.util.find_spec("mcp"), "Optional MCP SDK is required")
    def test_native_stdio_shortlist(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        keys = seed(self.store, clock=datetime.now(UTC))
        path = self.location / "read.token"
        self.chiron.memory.grant_client(self.owner, "codex", "read_only", path)
        root = Path(__file__).resolve().parents[1]
        params = StdioServerParameters(
            command=sys.executable,
            cwd=str(root),
            args=[
                str(root / "run_chiron.py"),
                "--data-dir",
                str(self.location),
                "mcp",
                "--personal",
                "--collection",
            ],
            env={"CHIRON_TOKEN_FILE": str(path)},
        )

        async def exercise():
            async with (
                stdio_client(params) as (reader, writer),
                ClientSession(reader, writer) as client,
            ):
                await client.initialize()
                response = await client.call_tool(
                    "find_scholarships", {"compare_ids": [keys["B"], keys["C"]]}
                )
                self.assertFalse(response.isError, response.content)
                row = response.structuredContent["portfolios"]["combinations"][0]
                self.assertEqual(row["simultaneous_applications"], "compatible")
                self.assertEqual(row["simultaneous_awards_if_selected"], "incompatible")

        asyncio.run(exercise())
