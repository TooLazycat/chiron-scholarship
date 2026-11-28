import asyncio
import importlib.util
import io
import json
import sys
from dataclasses import replace
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from benchmarks.fieldwork.replay import replay
from chiron.cli import execute, parser
from chiron.core import ChironError, Evidence, EvidenceStatus, digest
from chiron.engine_demo import run
from chiron.integrations.rest import create_app

from .support import LATER, WorkspaceTest, notice, scan, source


class GatewayTests(WorkspaceTest):
    def call(self, *args):
        return execute(parser().parse_args(["--data-dir", str(self.location), *args]))

    def test_public_observations_are_searchable_idempotent_and_keep_evidence_mode(self):
        result = replay(self.location)
        self.assertEqual((result["boards"], result["boards_with_details"]), (25, 22))
        self.assertEqual(result["stored_unique_opportunities"], 112)
        self.assertEqual(replay(self.location), result)
        with self.store.db.transaction() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM scans").fetchone()[0], 25)
        item = self.store.search(limit=1)["items"][0]
        self.assertEqual(item["modes"], ["live_snapshot"])
        self.assertTrue(item["evidence"]["published_at"]["url"])
        status = self.store.coverage()
        self.assertEqual(status["universities_with_direct_engine_details"], 0)
        self.assertEqual(status["statuses"], {"PARTIAL": 23, "UNVERIFIED": 2})
        with patch.dict("os.environ", {"CHIRON_FREEZE": "1"}), self.assertRaises(ChironError):
            replay(self.location)

    def test_historical_sample_restores_same_public_ids_and_keeps_failed_sources(self):
        replay(self.location)
        result = replay(self.location, include_legacy=True)
        self.assertEqual(
            (result["legacy_public_notice_urls"], result["stored_unique_opportunities"]), (106, 218)
        )
        self.assertEqual(replay(self.location, include_legacy=True), result)
        with self.store.db.transaction() as connection:
            ids = [row[0] for row in connection.execute("SELECT id FROM opportunities ORDER BY id")]
            self.assertEqual(connection.execute("SELECT count(*) FROM scans").fetchone()[0], 40)
        self.assertEqual(
            digest("\n".join(ids) + "\n"),
            "1b188120a88ac1c4dd6263c3adac728c1ae5db21343f0f7780127a5ae1e4d67f",
        )
        status = self.store.coverage()
        self.assertEqual(status["registered_sources"], 194)
        self.assertEqual(
            status["statuses"], {"PARTIAL": 30, "DEGRADED": 5, "BLOCKED": 2, "UNVERIFIED": 157}
        )
        self.assertEqual(
            (
                status["universities_with_direct_engine_details"],
                status["universities_with_validated_rules"],
            ),
            (0, 0),
        )

    def test_archived_sample_cannot_change_an_existing_source_configuration(self):
        custom = source("radar:nia")
        self.store.register([custom])
        with self.assertRaisesRegex(ChironError, "conflicts with registered"):
            replay(self.location, include_legacy=True)
        self.assertEqual(self.store.source(custom.id), custom)
        self.assertEqual(self.store.coverage()["registered_sources"], 1)
        self.assertEqual(self.store.coverage()["attempted_sources"], 0)

    def test_new_university_to_recommendation_and_repair(self):
        result = run(self.location)
        self.assertEqual(result["independent_matches"], 2)
        self.assertIn("전력 계통 연구 인턴 모집", result["recommended_titles"])
        self.assertEqual(result["deadline"]["value"], "2026-12-11T08:00:00+00:00")
        self.assertEqual(result["scheduled_scan"]["details_checked"], 2)
        self.assertEqual(result["failed_scan"]["status"], "PARSER_FAILED")
        self.assertEqual(result["repair"]["reused_records"], 4)
        self.assertEqual(result["repair"]["followup_state"], "recollected")
        self.assertEqual(result["repair"]["policy"], "activate_validated")
        self.assertTrue(result["rollback_restored"])
        self.assertEqual(self.store.coverage()["universities_with_direct_engine_details"], 0)

    def test_catalog_is_idempotent_and_does_not_inflate_coverage(self):
        first = self.call("university-import")
        self.assertGreaterEqual(first["imported"], 100)
        self.assertEqual(first, self.call("university-import"))
        coverage = self.call("coverage")
        self.assertEqual(coverage["catalog_candidates"], first["total_candidates"])
        self.assertEqual(coverage["registered_sources"], 0)

    def test_legacy_inventory_registers_definitions_without_claiming_live_health(self):
        self.assertEqual(self.call("inventory-import")["inserted"], 168)
        self.assertEqual(self.call("inventory-import")["already_present"], 168)
        coverage = self.call("coverage")
        self.assertEqual(coverage["attempted_sources"], 0)
        self.assertEqual(coverage["statuses"], {"UNVERIFIED": 168})

    def test_scope_change_requires_independent_rule_revalidation(self):
        original = source()
        self.store.save_rule(original, "v1", {}, {"passed": True, "mode": "live_snapshot"})
        self.store.activate_rule(original.id, "v1")
        self.assertEqual(self.store.coverage()["universities_with_validated_rules"], 1)
        self.store.register([replace(original, listing_url="https://new.example.org/notices")])
        self.assertEqual(self.store.rule(original.id)["lifecycle_state"], "DEGRADED")
        self.assertEqual(self.store.coverage()["universities_with_validated_rules"], 0)
        with self.assertRaisesRegex(ChironError, "current source"):
            self.store.activate_rule(original.id, "v1")

    def test_fixture_cannot_reconfigure_real_source_or_replace_active_rule(self):
        src = source()
        self.store.save_rule(src, "actual", {}, {"passed": True, "mode": "live_snapshot"})
        self.store.activate_rule(src.id, "actual")
        self.store.save_rule(src, "sample", {}, {"passed": True, "mode": "fixture"})
        with self.assertRaisesRegex(ChironError, "replace a real"):
            self.store.activate_rule(src.id, "sample")
        altered = replace(src, enabled=False)
        with self.assertRaisesRegex(ChironError, "real source settings"):
            self.store.apply([scan(notice(), publisher=altered)])
        self.store.start_rule(altered, "draft", {})
        with self.assertRaisesRegex(ChironError, "real source settings"):
            self.store.save_rule(altered, "draft", {}, {"passed": True, "mode": "fixture"})
        self.assertEqual(self.store.rule(src.id)["version"], "actual")
        self.assertEqual(self.store.source(src.id), src)

    def test_schedule_cli_retains_mode_and_repair_policy_on_update(self):
        src = source()
        self.store.register([src])
        self.call("schedule-collection", src.id, "--mode", "fixture", "--repair-policy", "propose")
        updated = self.call("schedule-collection", src.id)
        self.assertEqual((updated["mode"], updated["repair_policy"]), ("fixture", "propose"))

    def test_rollback_requires_matching_active_and_prior_activation(self):
        src = source()
        for v in ("v1", "v2", "v3"):
            self.store.save_rule(src, v, {}, {"passed": True})
        self.store.activate_rule(src.id, "v1")
        self.store.activate_rule(src.id, "v2")
        with self.assertRaisesRegex(ChironError, "previously active"):
            self.store.rollback_rule(src.id, "v3", expected_active="v2")
        with self.assertRaisesRegex(ChironError, "differs"):
            self.store.rollback_rule(src.id, "v1", expected_active="v3")
        self.assertEqual(
            self.store.rollback_rule(src.id, "v1", expected_active="v2")["version"], "v1"
        )
        self.assertIn(
            "ROLLED_BACK", [ev["state"] for ev in self.call("board-history", src.id)["events"]]
        )

    def test_fresh_official_conditional_deadline_retires_superseded_fixed_date(self):
        first = notice(deadline="2026-12-11")
        self.store.apply([scan(first)])
        updated = replace(
            first,
            evidence={
                "deadline_mode": Evidence(
                    "until_filled",
                    first.url,
                    "본문",
                    "detail-labelled-text",
                    EvidenceStatus.VERIFIED,
                    quote="채용 시 마감",
                )
            },
        )
        self.store.apply([scan(updated, observed=LATER)])
        result = self.store.get(first.key, history=True)
        self.assertIsNone(result["evidence"]["deadline_at"]["value"])
        self.assertEqual(
            result["versions"][0]["fields"]["record"]["evidence"]["deadline_at"]["value"],
            "2026-12-11",
        )

    def test_newer_official_conflict_is_visible_and_never_scheduled(self):
        first = notice(deadline="2026-12-11")
        self.store.apply([scan(first)])
        unclear = replace(
            first,
            evidence={
                "deadline_at": replace(
                    first.evidence["deadline_at"], status=EvidenceStatus.CONFLICT
                )
            },
        )
        self.store.apply([scan(unclear, observed=LATER)])
        self.assertEqual(self.store.get(first.key)["evidence"]["deadline_at"]["status"], "CONFLICT")

    def test_public_gateway_exposes_observations_and_no_operator_controls(self):
        first = notice()
        self.store.apply([scan(first)])

        def request(path, method="GET"):
            statuses = []
            payload = create_app(self.chiron)(
                {
                    "REQUEST_METHOD": method,
                    "PATH_INFO": path,
                    "HTTP_HOST": "localhost",
                    "wsgi.input": io.BytesIO(),
                },
                lambda status, _headers: statuses.append(status),
            )
            return statuses[0], json.loads(b"".join(payload))

        self.assertEqual(request("/v1/sources")[1]["sources"][0]["id"], "campus")
        self.assertEqual(request("/v1/sources/campus")[1]["recent_scans"][0]["mode"], "fixture")
        self.assertEqual(
            request(f"/v1/opportunities/{first.key}/history")[1]["versions"][0]["version"], 1
        )
        self.assertIn("title", request(f"/v1/opportunities/{first.key}/evidence")[1]["evidence"])
        self.assertTrue(request("/v1/worker", method="POST")[0].startswith("404"))
        with patch.dict("os.environ", {"CHIRON_FREEZE": "1"}):
            self.assertEqual(request("/v1/sources")[0], "200 OK")
            with self.assertRaisesRegex(ChironError, "frozen|freeze|disabled"):
                self.call("university-import")

    @skipUnless(importlib.util.find_spec("mcp"), "Optional MCP SDK is required")
    def test_collection_mcp_stdio_does_not_publish_mutators(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self.store.apply([scan(notice())])

        async def call():
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    str(Path(__file__).resolve().parents[1] / "run_chiron.py"),
                    "--data-dir",
                    str(self.location),
                    "mcp",
                    "--collection",
                ],
            )
            async with (
                asyncio.timeout(10),
                stdio_client(params) as (r, w),
                ClientSession(r, w) as session,
            ):
                await session.initialize()
                names = {tool.name for tool in (await session.list_tools()).tools}
                self.assertEqual(len(names), 7)
                self.assertFalse(
                    names & {"run_collection", "register_collector", "rollback_collector"}
                )
                status = await session.call_tool("get_source_status", {"source_id": "campus"})
                self.assertEqual(status.structuredContent["source"]["id"], "campus")

        asyncio.run(call())
