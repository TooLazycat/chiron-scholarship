"""Native-client receipts cannot be replaced with config files or a stale known-good report."""

import asyncio
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import verify_client_session as proof  # noqa: E402
from client_wire_receipt import result_record  # noqa: E402

KEY = "37" * 16
URL = "https://example.ac.kr/notice/1"
KNOWN = {KEY: (URL, URL)}


def receipt(method, **payload):
    return {"session": "A", "tool": method, "ids": [KEY], **payload}


class TestClientReceipts(unittest.TestCase):
    def test_wrong_id_or_failed_or_unrelated_search_cannot_supply_receipt(self):
        item = {"id": KEY, "canonical_url": URL, "title": "장학"}
        result = {"result": {"structuredContent": item}}
        self.assertIsNone(
            result_record("get_opportunity", {"opportunity_id": "another"}, result, KNOWN)
        )
        result["result"]["isError"] = True
        self.assertIsNone(result_record("get_opportunity", {"opportunity_id": KEY}, result, KNOWN))
        reply = {"result": {"structuredContent": {"items": [item]}}}
        self.assertIsNone(result_record("search_opportunities", {"keyword": "채용"}, reply, KNOWN))
        self.assertEqual(
            result_record("search_opportunities", {"keyword": "장학"}, reply, KNOWN)["ids"], [KEY]
        )

    def test_search_detail_evidence_and_grounded_answer_must_match_in_one_session(self):
        listing = {"session": "A", "method": "tools/list", "tools": sorted(proof.PUBLIC_TOOLS)}
        trace = [
            listing,
            receipt("search_opportunities"),
            receipt("get_opportunity"),
            receipt("get_opportunity_evidence"),
        ]
        answer = f"공고 {KEY} [원문]({URL})"
        self.assertFalse(proof.score(trace[:1], KNOWN, answer)["successful_public_call"])
        self.assertEqual(proof.score(trace, KNOWN, answer)["grounded_ids"], [KEY])
        self.assertFalse(proof.score(trace, KNOWN, f"{KEY} {URL}0")["grounded_ids"])
        self.assertFalse(proof.score(trace, KNOWN, f"{KEY} {URL}.elsewhere")["grounded_ids"])
        trace[-1]["session"] = "B"
        self.assertFalse(proof.score(trace, KNOWN, answer)["linked_ids"])

    def test_matrix_rejects_foreign_inputs_or_pass_without_real_evidence(self):
        row = {
            "schema": proof.SCHEMA,
            "commit": "b",
            "device": {
                "os": "Darwin",
                "ci": False,
                "operator_device_matches_os": True,
                "device": "macbook-m1",
            },
            "client": {"name": "claude", "version": "1.2.3"},
            "l3": {"status": "PASSED", "reason": "claimed"},
            "evidence": {},
        }
        with self.assertRaises(ValueError):
            proof.matrix({"commit": "a"}, [row])
        with self.assertRaises(ValueError):
            proof.matrix({"commit": "b"}, [row])
        row["device"]["ci"] = True
        matrix = proof.matrix({"commit": "b"}, [row])
        self.assertEqual((matrix["l3_passed"], len(matrix["cells"])), (0, 9))

    def test_dedicated_profiles_are_exclusive_and_client_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "isolated"
            self.assertFalse(proof.dedicated_profile(target.parent, "codex"))
            proof.prepare_profile(target, "codex")
            self.assertTrue(proof.dedicated_profile(target, "codex"))
            self.assertFalse(proof.dedicated_profile(target, "gemini"))
            with self.assertRaises(FileExistsError):
                proof.prepare_profile(target, "codex")

    @unittest.skipUnless(
        importlib.util.find_spec("mcp"),
        "Install the optional MCP SDK for subprocess protocol checks",
    )
    def test_observer_forwards_an_actual_stdio_session_and_records_only_public_ids(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def run(root):
            data, trace = root / "data", root / "trace"
            proof.initialize(data)
            server = StdioServerParameters(
                command=sys.executable,
                args=["-I", str(ROOT / "scripts/client_wire_receipt.py"), str(data), str(trace)],
            )
            async with (
                asyncio.timeout(20),
                stdio_client(server) as (reader, writer),
                ClientSession(reader, writer) as client,
            ):
                await client.initialize()
                self.assertEqual(
                    {item.name for item in (await client.list_tools()).tools}, proof.PUBLIC_TOOLS
                )
                page = await client.call_tool(
                    "search_opportunities", {"keyword": "장학", "limit": 1}
                )
                key = page.structuredContent["items"][0]["id"]
                for name in ("get_opportunity", "get_opportunity_evidence"):
                    response = await client.call_tool(name, {"opportunity_id": key})
                    self.assertEqual(response.structuredContent["id"], key)
            observations = [json.loads(line) for line in trace.read_bytes().splitlines()]
            known = {k: (u, o) for k, u, o in json.loads((ROOT / proof.IDENTITY).read_bytes())}
            score = proof.score(observations, known, "")
            self.assertTrue(score["contract"])
            self.assertEqual(score["linked_ids"], [key])
            self.assertEqual(score["grounded_ids"], [])
            self.assertTrue(
                all(
                    set(record) <= {"session", "method", "tools", "tool", "ids"}
                    for record in observations
                )
            )

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(run(Path(tmp)))
