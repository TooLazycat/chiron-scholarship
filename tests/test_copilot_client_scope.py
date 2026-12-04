"""Regressions for local preparation scope, live revocation and the protocol boundary."""

import asyncio
from importlib.util import find_spec
from unittest import skipUnless

from chiron.copilot_access import LocalApplicationSession, client_scope, set_client_access
from chiron.core import ChironError

from .support import WorkspaceTest


class CopilotAccessTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.memory = self.chiron.memory
        self.owner = self.memory.create_account()["token"]
        self.other = self.memory.create_account()["token"]
        self.writer = self.grant("client", "read_write")
        self.reader = self.grant("reader", "read_only")

    def grant(self, client, permission, filename=None):
        path = self.location / (filename or client)
        self.memory.grant_client(self.owner, client, permission, path)
        return path.read_text().strip()

    def test_legacy_keys_do_not_delegate_and_rotating_or_revoking_removes_approval(self):
        for token in [self.owner, self.other, self.reader, self.writer]:
            self.assertIsNone(client_scope(self.memory, token))
        for token, client in [
            (self.reader, "client"),
            (self.writer, "client"),
            (self.other, "client"),
            (self.owner, "reader"),
        ]:
            with self.assertRaises(ChironError):
                set_client_access(self.memory, token, client, "writing")
        set_client_access(self.memory, self.owner, "client", "prepare")
        session = LocalApplicationSession(self.chiron, self.writer)
        editor = LocalApplicationSession(self.chiron, self.writer, writing=True)
        session.start("scope-test", "기업명: 합성 시험\n모집 직무: 설계", synthetic=True)
        with self.assertRaisesRegex(ChironError, "permission"):
            editor.status("scope-test")
        set_client_access(self.memory, self.owner, "client", "writing")
        self.assertEqual(editor.status("scope-test")["state"], "DISCOVERED")
        set_client_access(self.memory, self.owner, "client", "off")
        with self.assertRaises(ChironError):
            editor.status("scope-test")
        set_client_access(self.memory, self.owner, "client", "writing")
        new_key = self.grant("client", "read_write", "rotated")
        self.assertIsNone(client_scope(self.memory, new_key))
        with self.assertRaises(ChironError):
            session.status("scope-test")
        set_client_access(self.memory, self.owner, "client", "prepare")
        self.memory.revoke_client(self.owner, "client")
        self.assertIsNone(client_scope(self.memory, new_key))
        self.assertIsNone(
            client_scope(self.memory, self.grant("client", "read_write", "regranted"))
        )

    @skipUnless(find_spec("mcp"), "Optional MCP SDK is required")
    def test_live_tool_catalog_and_call_share_the_client_scope(self):
        from mcp.server.fastmcp.exceptions import ToolError

        from chiron.integrations.copilot_mcp import SCOPES
        from chiron.integrations.mcp_server import create_mcp

        async def exercise():
            public = create_mcp(self.chiron, collection=True)
            personal = create_mcp(self.chiron, self.writer)
            admin = create_mcp(self.chiron, self.owner)

            async def names(server):
                return {tool.name for tool in await server.list_tools()}.intersection(SCOPES)

            self.assertFalse(await names(public))
            self.assertFalse(await names(admin))
            self.assertFalse(await names(personal))
            set_client_access(self.memory, self.owner, "client", "prepare")
            self.assertEqual(await names(personal), {"prepare_application_packet"})
            with self.assertRaisesRegex(ToolError, "ACCESS_DENIED"):
                await personal.call_tool("request_application_writing", {})
            set_client_access(self.memory, self.owner, "client", "writing")
            self.assertEqual(await names(personal), set(SCOPES))
            catalog = {tool.name: tool for tool in await personal.list_tools()}
            review = catalog["review_application_writing"]
            proposal = review.inputSchema["properties"]["proposal"]
            self.assertEqual(set(proposal["required"]), {"schema", "base_sha256", "scope", "edits"})
            item = proposal["properties"]["edits"]["items"]
            self.assertEqual(set(item["required"]), {"id", "text"})
            self.assertFalse(item["additionalProperties"])
            with self.assertRaisesRegex(ToolError, "INVALID_TOOL_ARGUMENTS"):
                await personal.call_tool("prepare_application_packet", {"template": "from-host"})
            with self.assertRaisesRegex(ToolError, "WRITING_CONSENT"):
                await personal.call_tool(
                    "request_application_writing",
                    {"key": "x", "kinds": ["resume"], "available_skills": [], "confirmed": False},
                )
            set_client_access(self.memory, self.owner, "client", "off")
            self.assertFalse(await names(personal))
            with self.assertRaisesRegex(ToolError, "ACCESS_DENIED"):
                await personal.call_tool("prepare_application_packet", {"key": "x"})

        asyncio.run(exercise())
