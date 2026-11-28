import asyncio
import importlib.util
import sys
from pathlib import Path
from unittest import skipUnless

from chiron.demo import seed

from .support import WorkspaceTest

ROOT = Path(__file__).resolve().parents[1]
SDK_AVAILABLE = importlib.util.find_spec("mcp") is not None


@skipUnless(SDK_AVAILABLE, "Install optional MCP requirements for stdio protocol tests")
class MCPContractTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.keys = seed(self.chiron)

    async def _session(self, callback, *, token=None):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        options = [str(ROOT / "run_chiron.py"), "--data-dir", str(self.location), "mcp"]
        if token:
            options.append("--personal")
        params = StdioServerParameters(
            command=sys.executable,
            args=options,
            cwd=ROOT,
            env={"PYTHONDONTWRITEBYTECODE": "1"} | ({"CHIRON_TOKEN": token} if token else {}),
        )
        async with (
            asyncio.timeout(10),
            stdio_client(params) as (
                reader,
                writer,
            ),
            ClientSession(reader, writer) as client,
        ):
            await client.initialize()
            await callback(client)

    def test_public_stdio_tools_schema_and_validated_call(self):
        async def scenario(client):
            tools = await client.list_tools()
            self.assertEqual(
                {tool.name for tool in tools.tools},
                {"search_opportunities", "get_opportunity", "get_coverage"},
            )
            results = await client.call_tool("search_opportunities", {"limit": 1})
            self.assertFalse(results.isError)
            self.assertEqual(len(results.structuredContent["items"]), 1)
            self.assertEqual(results.structuredContent["next_offset"], 1)
            invalid = await client.call_tool("search_opportunities", {"limit": 999})
            self.assertTrue(invalid.isError)

        asyncio.run(self._session(scenario))

    def test_opt_in_personal_token_is_bound_to_one_account(self):
        owner = self.chiron.memory.create_account()["token"]
        guest = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(owner, {"major": "전력"})
        self.chiron.memory.put_profile(guest, {"major": "디자인"})

        async def scenario(client):
            tools = {tool.name for tool in (await client.list_tools()).tools}
            self.assertIn("get_profile", tools)
            self.assertNotIn("activate_rule", tools)
            response = await client.call_tool("get_profile", {})
            self.assertEqual(response.structuredContent["profile"]["major"], "전력")

        asyncio.run(self._session(scenario, token=owner))
