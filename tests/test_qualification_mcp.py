import asyncio
from importlib.util import find_spec
from unittest import skipUnless

from chiron.collectors.extraction import extract_detail
from chiron.core import ChironError
from chiron.qualification_access import principal, set_qualification_access

from .support import LATER, WorkspaceTest, notice, scan, source


class QualificationWorkflow(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.owner = self.chiron.memory.create_account()["token"]
        self.guest = self.chiron.memory.create_account()["token"]

    def client(self, name, permission, file=None):
        path = self.location / (file or name)
        self.chiron.memory.grant_client(self.owner, name, permission, path)
        return path.read_text().strip()

    def capture(self, item, condition="학과 추천 필수", observed=None):
        initial = notice(item, title="합성 학업 지원")
        text = (
            f"{initial.title}\n지원 자격: 재학생\n필수 조건: {condition}\n"
            "신청 요건은 상기 두 개가 전부이며 추가 조건 및 제외 대상과 첨부 파일은 없음."
        )
        record = extract_detail(initial, text, source=source(), content_type="text/plain").record
        self.store.apply([scan(record, **({"observed": observed} if observed else {}))])
        return record.key

    def test_scope_rotation_and_revocation(self):
        memory = self.chiron.memory
        reader = self.client("reader", "read_only")
        writer = self.client("writer", "read_write")
        with self.assertRaises(ChironError):
            set_qualification_access(memory, self.owner, "reader", "write")
        with self.assertRaises(ChironError):
            set_qualification_access(memory, writer, "writer", "write")
        with self.assertRaises(ChironError):
            set_qualification_access(memory, self.guest, "writer", "write")
        set_qualification_access(memory, self.owner, "reader", "read")
        set_qualification_access(memory, self.owner, "writer", "write")
        with memory.db.transaction() as conn:
            self.assertEqual(principal(conn, reader), principal(conn, writer, write=True))
            with self.assertRaises(ChironError):
                principal(conn, reader, write=True)
            with self.assertRaises(ChironError):
                principal(conn, writer, sensitive=True)
        fresh = self.client("writer", "read_write", "rotated")
        with memory.db.transaction() as conn:
            for token in [writer, fresh]:
                with self.assertRaises(ChironError):
                    principal(conn, token)
        set_qualification_access(memory, self.owner, "writer", "write")
        memory.revoke_client(self.owner, "writer")
        fresh = self.client("writer", "read_write", "regranted")
        with memory.db.transaction() as conn, self.assertRaises(ChironError):
            principal(conn, fresh)

    @skipUnless(find_spec("mcp"), "MCP SDK가 필요합니다.")
    def test_authorized_local_tools_record_nomination_and_reassess(self):
        from mcp.server.fastmcp.exceptions import ToolError

        from chiron.integrations.mcp_server import create_mcp
        from chiron.integrations.qualification_mcp import TOOLS

        self.chiron.memory.put_profile(self.owner, {"enrollment": "enrolled"})
        key = self.capture("nomination-one")
        other = self.capture("nomination-two")
        writer = self.client("assistant", "read_write")

        async def scenario():
            public = create_mcp(self.chiron, collection=True)
            local = create_mcp(self.chiron, writer)
            self.assertFalse(TOOLS.intersection(t.name for t in await public.list_tools()))
            self.assertFalse(TOOLS.intersection(t.name for t in await local.list_tools()))
            with self.assertRaisesRegex(ToolError, "ACCESS_DENIED"):
                await local.call_tool("list_qualification_records", {})
            set_qualification_access(self.chiron.memory, self.owner, "assistant", "write")
            self.assertTrue(TOOLS.issubset(t.name for t in await local.list_tools()))

            async def call(tool_name, **args):
                _, structured = await local.call_tool(tool_name, args)
                return structured

            with self.assertRaisesRegex(ToolError, "INVALID_TOOL_ARGUMENTS"):
                await call("list_qualification_records", account=self.guest)
            args = dict(
                key="training-1",
                kind="training",
                name="데이터 직무교육",
                expected_version=0,
                confirmed=False,
                details={"provider": "합성교육원", "completion_date": "2025-03-01", "hours": 8},
            )
            with self.assertRaisesRegex(ToolError, "CONFIRMATION_REQUIRED"):
                await call("record_qualification", **args)
            args["confirmed"] = True
            training = await call("record_qualification", **args)
            self.assertEqual(training["version"], 1)
            rows = await call("list_qualification_records", kind="training")
            self.assertEqual(rows["records"][0]["details"]["hours"], 8)
            self.assertEqual(self.chiron.memory.qualification_records(self.guest)["records"], [])
            await call(
                "record_qualification",
                key="support-1",
                kind="scholarship",
                name="합성 학업 지원금",
                expected_version=0,
                confirmed=True,
                details={
                    "term": "2026-1",
                    "award_status": "received",
                    "category": "생활비",
                    "amount": 100000,
                },
            )
            self.assertEqual(
                (await call("list_qualification_records", kind="scholarship"))["total"], 1
            )
            study = await call("assess_opportunity_readiness", opportunity_id=key)
            self.assertEqual(study["status"], "CONDITIONAL")
            row = next(r for r in study["requirements"] if r["trackable"])
            self.assertTrue(row["evidence"]["quote"])
            self.assertEqual(row["tracking_version"], 0)
            self.assertIn("schedule", study)
            ranked = await call("find_opportunities_by_readiness", group="CONDITIONAL")
            self.assertEqual(ranked["matching_counts"]["CONDITIONAL"], 2)
            update = dict(
                opportunity_id=key,
                requirement_id=row["id"],
                state="user_confirmed",
                expected_source_revision=study["source_revision"],
                expected_version=row["tracking_version"],
                confirmed=True,
            )
            with self.assertRaisesRegex(ToolError, "REQUIREMENT_UNKNOWN"):
                await call(
                    "update_opportunity_requirement", **(update | {"requirement_id": "invalid"})
                )
            result = await call("update_opportunity_requirement", **update)
            self.assertEqual(result["assessment"]["status"], "ELIGIBLE")
            self.assertEqual(
                (await call("assess_opportunity_readiness", opportunity_id=other))["status"],
                "CONDITIONAL",
            )
            with self.assertRaisesRegex(ToolError, "VERSION_CONFLICT"):
                await call("update_opportunity_requirement", **update)
            self.capture("nomination-one", "학과장 추천 필수", LATER)
            with self.assertRaisesRegex(ToolError, "SOURCE_CHANGED"):
                await call("update_opportunity_requirement", **(update | {"expected_version": 1}))
            changed = await call("assess_opportunity_readiness", opportunity_id=key)
            self.assertNotEqual(changed["status"], "ELIGIBLE")
            set_qualification_access(self.chiron.memory, self.owner, "assistant", "read")
            self.assertNotIn("record_qualification", {t.name for t in await local.list_tools()})
            with self.assertRaisesRegex(ToolError, "ACCESS_DENIED"):
                await call("update_opportunity_requirement", **update)
            set_qualification_access(self.chiron.memory, self.owner, "assistant", "off")
            with self.assertRaisesRegex(ToolError, "ACCESS_DENIED"):
                await call("list_qualification_records")

        asyncio.run(scenario())

    @skipUnless(find_spec("mcp"), "MCP SDK가 필요합니다.")
    def test_stdio_reopens_the_granted_local_profile(self):
        import sys
        from pathlib import Path

        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        from chiron.scholarship_demo import seed_scholarship_demo

        opportunities = seed_scholarship_demo(self.chiron)
        self.chiron.memory.put_financial_context(
            self.owner, {"prior_awards": []}, expected_version=0, confirmed=True
        )
        writer = self.client("writing-client", "read_write")
        set_qualification_access(self.chiron.memory, self.owner, "writing-client", "write")
        root = Path(__file__).resolve().parents[1]
        command = StdioServerParameters(
            command=sys.executable,
            args=[
                str(root / "run_chiron.py"),
                "--data-dir",
                str(self.location),
                "mcp",
                "--personal",
            ],
            cwd=root,
            env={"CHIRON_TOKEN": writer, "PYTHONDONTWRITEBYTECODE": "1"},
        )

        async def scenario():
            async with asyncio.timeout(15):
                async with stdio_client(command) as (r, w), ClientSession(r, w) as client:
                    await client.initialize()
                    catalog = {t.name: t for t in (await client.list_tools()).tools}
                    kinds = catalog["record_qualification"].inputSchema["properties"]["kind"][
                        "enum"
                    ]
                    self.assertIn("training", kinds)
                    result = await client.call_tool(
                        "record_qualification",
                        {
                            "key": "iso",
                            "kind": "training",
                            "name": "공정 직무교육",
                            "confirmed": True,
                            "expected_version": 0,
                            "details": {"hours": 4},
                        },
                    )
                    self.assertFalse(result.isError)
                    self.assertEqual(result.structuredContent["version"], 1)
                    ids = [opportunities["living"], opportunities["work"]]
                    tool = "find_opportunities_by_readiness"
                    listing = await client.call_tool(tool, {"category": "scholarship"})
                    self.assertNotIn("portfolios", listing.structuredContent)
                    before = await client.call_tool(tool, {"compare_funding_ids": ids})
                    self.assertFalse(
                        before.structuredContent["portfolios"]["existing_award_terms_need_review"]
                    )
                    result = await client.call_tool(
                        "record_qualification",
                        {
                            "key": "paid-award",
                            "kind": "scholarship",
                            "name": "합성 비공개 수혜명",
                            "confirmed": True,
                            "expected_version": 0,
                            "details": {
                                "term": "2026-1",
                                "award_status": "received",
                                "amount": 12345,
                            },
                        },
                    )
                    self.assertFalse(result.isError)
                    compared = await client.call_tool(tool, {"compare_funding_ids": ids})
                    rows = compared.structuredContent["portfolios"]
                    self.assertTrue(rows["existing_award_terms_need_review"])
                    self.assertEqual(set(rows["combinations"][0]["ids"]), set(ids))
                    self.assertNotIn("합성 비공개 수혜명", str(rows))
                    self.assertNotIn("12345", str(rows))
                async with stdio_client(command) as (r, w), ClientSession(r, w) as client:
                    await client.initialize()
                    result = await client.call_tool(
                        "list_qualification_records", {"kind": "training"}
                    )
                    self.assertFalse(result.isError)
                    self.assertEqual(result.structuredContent["records"][0]["details"]["hours"], 4)

        asyncio.run(scenario())
