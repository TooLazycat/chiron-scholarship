import asyncio
from importlib.util import find_spec
from unittest import skipUnless
from unittest.mock import patch

from chiron.cli import execute, parser
from chiron.core import ChironError
from chiron.integrations.builder import CONTRACT, BuilderAdapter
from chiron.integrations.public_api import PUBLIC_TOOLS

from .support import WorkspaceTest, notice, scan


@skipUnless(find_spec("mcp"), "Optional MCP SDK is required")
class BuilderTests(WorkspaceTest):
    def test_public_operations_round_trip_matches_existing_store(self):
        record = notice(title="전력 장학금 모집", deadline="2027-01-12")
        self.store.apply([scan(record)])
        adapter = BuilderAdapter(self.location)

        def call(name, **fields):
            reply = adapter.call({"contract": CONTRACT, "operation": name, "arguments": fields})
            self.assertEqual(reply["operation"], name)
            return reply["result"]

        found = call("search_opportunities", keyword="장학", source_id="campus")
        item = found["items"][0]
        self.assertEqual(item, call("get_opportunity", opportunity_id=record.key))
        self.assertEqual(
            call("get_opportunity_evidence", opportunity_id=record.key)["evidence"],
            item["evidence"],
        )
        self.assertEqual(
            call("get_opportunity_history", opportunity_id=record.key)["versions"],
            self.store.get(record.key, history=True)["versions"],
        )
        self.assertEqual(call("list_sources"), self.store.list_sources())
        self.assertEqual(
            call("get_source_status", source_id="campus"), self.store.source_status("campus")
        )
        self.assertEqual(call("get_coverage"), self.store.coverage())
        self.assertFalse((self.location / "private.sqlite3").exists())

    def test_versioned_manifest_without_side_effects_and_invalid_calls(self):
        root = self.location / "absent"
        operations = execute(parser().parse_args(["--data-dir", str(root), "builder-contract"]))
        self.assertEqual(operations["contract"], CONTRACT)
        self.assertEqual({row["name"] for row in operations["operations"]}, PUBLIC_TOOLS)
        self.assertTrue(
            all(
                row["input_schema"]["additionalProperties"] is False
                for row in operations["operations"]
            )
        )
        adapter = BuilderAdapter(root)
        request = {"contract": CONTRACT, "operation": "search_opportunities", "arguments": {}}
        for change, code in (
            ({"contract": "future"}, "UNSUPPORTED_CONTRACT"),
            ({"operation": "get_profile"}, "UNKNOWN_OPERATION"),
            ({"arguments": {"limit": True}}, "INVALID_ARGUMENTS"),
            ({"arguments": {"token": "invalid"}}, "INVALID_ARGUMENTS"),
            ({"arguments": []}, "INVALID_ARGUMENTS"),
            ({"unexpected": 123}, "INVALID_REQUEST"),
        ):
            with self.subTest(change=change), self.assertRaises(ChironError) as error:
                adapter.call(request | change)
            self.assertEqual(error.exception.code, code)
        self.assertFalse(root.exists())

    def test_whole_rehearsal_has_one_deadline(self):
        from chiron.integrations import builder_check

        async def blocked(*_):
            await asyncio.Event().wait()

        with (
            patch.object(builder_check, "_compare", blocked),
            patch.object(builder_check, "PREFLIGHT_TIMEOUT", 0),
            self.assertRaises(ChironError) as exc,
        ):
            builder_check.preflight()
        self.assertEqual(exc.exception.code, "MCP_TIMEOUT")
